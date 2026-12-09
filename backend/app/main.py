import json
from contextlib import asynccontextmanager
from datetime import datetime
import hashlib
import unicodedata
import logging
import re
from uuid import uuid4

from fastapi import Depends, FastAPI, File, HTTPException, Request, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field, ValidationInfo, field_validator, model_validator
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from fastapi.responses import JSONResponse
from sqlalchemy import func, text
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session as DbSession

from .agents import Team
from .config import (
    AMBIGUOUS_SCORE_MARGIN,
    DEMO_MODE_ENABLED,
    ORIGINS,
    REDIS_URL,
    SUPABASE_RLS_ENABLED,
)
from .db import (
    AuditEvent,
    Item,
    Match,
    Notification,
    PrivateClue,
    RecoveryEvent,
    Session,
    Verification,
    engine,
    init,
)
from .supabase_client import SupabaseAuth, SupabaseError, SupabaseStorage
from .rate_limit import register_rate_limit
from .demo import DEMO_PRIVATE_CLUE, run_guided_demo

@asynccontextmanager
async def lifespan(_: FastAPI):
    if engine.dialect.name == "postgresql" and not SUPABASE_RLS_ENABLED:
        raise RuntimeError("SUPABASE_RLS_ENABLED must be true for PostgreSQL deployments")
    init()
    yield


app = FastAPI(title="Lost & Found Detective", version="2.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=ORIGINS,
    allow_methods=["GET", "POST", "PATCH"],
    allow_headers=["*"],
)
register_rate_limit(app, REDIS_URL)
team = Team()
bearer = HTTPBearer(auto_error=False)
supabase_auth = SupabaseAuth()
supabase_storage = SupabaseStorage()
logger = logging.getLogger(__name__)


class AuthPayload(BaseModel):
    email: str = Field(min_length=6, max_length=320)
    password: str = Field(min_length=12, max_length=256)

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        normalized = value.strip().lower()
        if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", normalized):
            raise ValueError("A valid email address is required")
        return normalized


class RefreshPayload(BaseModel):
    refresh_token: str = Field(min_length=20, max_length=4096)


class GoogleIdentityPayload(BaseModel):
    id_token: str = Field(min_length=100, max_length=8192)


class Report(BaseModel):
    type: str = Field(pattern="^(lost|found)$")
    title: str = Field(min_length=2, max_length=100)
    category: str = Field(min_length=1, max_length=50)
    description: str = Field(min_length=8, max_length=2000)
    location: str = Field(min_length=1, max_length=180)
    occurred_at: datetime
    private_attributes: list[str] = Field(default_factory=list, max_length=30)
    latitude: float | None = Field(default=None, ge=-90, le=90)
    longitude: float | None = Field(default=None, ge=-180, le=180)

    @model_validator(mode="after")
    def coordinates_are_a_pair(self):
        if (self.latitude is None) != (self.longitude is None):
            raise ValueError("latitude and longitude must be provided together")
        return self

    @field_validator("title", "category", "description", "location")
    @classmethod
    def sanitize_public_text(cls, value: str, info: ValidationInfo) -> str:
        cleaned = clean_text(value)
        minimums = {"title": 2, "category": 1, "description": 8, "location": 1}
        field_name = info.field_name
        if field_name is None or field_name not in minimums:
            raise ValueError("Unexpected report text field")
        minimum = minimums[field_name]
        if len(cleaned) < minimum:
            raise ValueError(f"{field_name} must contain at least {minimum} non-whitespace characters")
        return cleaned

    @field_validator("private_attributes")
    @classmethod
    def sanitize_private_clues(cls, value: list[str]) -> list[str]:
        cleaned = [clean_text(clue) for clue in value]
        if any(len(clue) > 500 for clue in cleaned):
            raise ValueError("Each private clue must be 500 characters or fewer")
        return [clue for clue in cleaned if clue]


class VerificationAnswers(BaseModel):
    answers: list[str] = Field(min_length=1, max_length=10)

    @field_validator("answers")
    @classmethod
    def sanitize_answers(cls, value: list[str]) -> list[str]:
        return [clean_text(answer)[:1000] for answer in value]


class StatusChange(BaseModel):
    status: str
    reason: str | None = Field(default=None, max_length=1000)

    @field_validator("reason")
    @classmethod
    def sanitize_reason(cls, value: str | None) -> str | None:
        return clean_text(value) if value is not None else None


def session():
    db = Session()
    try:
        yield db
    finally:
        db.close()


def clean_text(value: str) -> str:
    normalized = unicodedata.normalize("NFC", value)
    safe = "".join(
        character if character in "\n\t" or unicodedata.category(character)[0] != "C" else " "
        for character in normalized
    )
    return re.sub(r"\s+", " ", safe).strip()


def set_rls_context(db: DbSession, user: dict) -> None:
    if not SUPABASE_RLS_ENABLED or not db.bind or db.bind.dialect.name != "postgresql":
        return
    # This marker is transaction-local and is added only after the API validates the bearer token.
    claims = {
        "sub": user["id"],
        "role": "authenticated",
        "email": user["email"],
        "app_metadata": user.get("app_metadata") or {},
        "casefile_internal": True,
    }
    db.execute(text("SET LOCAL ROLE authenticated"))
    db.execute(text("SELECT set_config('request.jwt.claim.sub', :subject, true)"), {"subject": user["id"]})
    db.execute(
        text("SELECT set_config('request.jwt.claims', :claims, true)"),
        {"claims": json.dumps(claims)},
    )


async def current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer),
    db: DbSession = Depends(session),
) -> dict:
    if not credentials or credentials.scheme.lower() != "bearer":
        raise HTTPException(401, "Valid bearer authentication is required")
    try:
        user = await supabase_auth.user(credentials.credentials)
        if not user.get("id") or not user.get("email"):
            raise SupabaseError("Supabase returned an invalid user", 401)
        user["_access_token"] = credentials.credentials
        user["role"] = (user.get("app_metadata") or {}).get("role", "user")
        set_rls_context(db, user)
        return user
    except SupabaseError as exc:
        raise HTTPException(exc.status_code, str(exc)) from exc


def require_admin(user: dict = Depends(current_user)) -> dict:
    if user.get("role") != "admin":
        raise HTTPException(403, "Administrator access is required")
    return user


def audit(
    db: DbSession,
    user: dict,
    action: str,
    resource_type: str,
    resource_id: str,
    metadata: dict | None = None,
) -> None:
    db.add(AuditEvent(
        id=str(uuid4()),
        actor_id=user["id"],
        action=action,
        resource_type=resource_type,
        resource_id=resource_id,
        metadata_json=json.dumps(metadata or {}),
    ))


@app.exception_handler(SQLAlchemyError)
async def database_exception_handler(request: Request, exc: SQLAlchemyError):
    logger.exception("Database request failure on %s %s", request.method, request.url.path)
    return JSONResponse(status_code=500, content={"detail": "A database operation failed"})


@app.exception_handler(RequestValidationError)
async def request_validation_exception_handler(request: Request, exc: RequestValidationError):
    details = [
        {
            "loc": error.get("loc", ()),
            "msg": error.get("msg", "Invalid input"),
            "type": error.get("type", "value_error"),
        }
        for error in exc.errors()
    ]
    return JSONResponse(status_code=422, content={"detail": details})


@app.exception_handler(SupabaseError)
async def supabase_exception_handler(request: Request, exc: SupabaseError):
    logger.warning("Supabase request failure on %s %s: %s", request.method, request.url.path, exc)
    return JSONResponse(status_code=exc.status_code, content={"detail": str(exc)})


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception):
    logger.exception("Unhandled request error on %s %s", request.method, request.url.path)
    return JSONResponse(status_code=500, content={"detail": "An internal server error occurred"})


@app.post("/api/auth/register")
async def register(payload: AuthPayload):
    try:
        result = await supabase_auth.sign_up(payload.email, payload.password)
    except SupabaseError as exc:
        raise HTTPException(exc.status_code, str(exc)) from exc
    if not result.get("access_token"):
        return {"confirmation_required": True, "message": "Check your email to confirm the account, then sign in."}
    profile = result.get("user") or {}
    return {
        "access_token": result["access_token"],
        "refresh_token": result.get("refresh_token"),
        "token_type": "bearer",
        "user": {"id": profile.get("id"), "email": profile.get("email"), "role": "user"},
    }


@app.post("/api/auth/login")
async def login(payload: AuthPayload):
    try:
        result = await supabase_auth.sign_in(payload.email, payload.password)
    except SupabaseError as exc:
        raise HTTPException(exc.status_code, "Email or password is incorrect" if exc.status_code == 401 else str(exc)) from exc
    profile = result.get("user") or {}
    role = (profile.get("app_metadata") or {}).get("role", "user")
    return {
        "access_token": result["access_token"],
        "refresh_token": result.get("refresh_token"),
        "token_type": "bearer",
        "user": {"id": profile.get("id"), "email": profile.get("email"), "role": role},
    }


@app.post("/api/auth/google")
async def google_login(payload: GoogleIdentityPayload):
    try:
        result = await supabase_auth.sign_in_with_id_token("google", payload.id_token)
    except SupabaseError as exc:
        raise HTTPException(exc.status_code, str(exc)) from exc
    profile = result.get("user") or {}
    return {
        "access_token": result["access_token"],
        "refresh_token": result.get("refresh_token"),
        "token_type": "bearer",
        "user": {
            "id": profile.get("id"),
            "email": profile.get("email"),
            "role": (profile.get("app_metadata") or {}).get("role", "user"),
        },
    }


@app.get("/api/auth/me")
async def auth_me(user: dict = Depends(current_user)):
    return {"id": user["id"], "email": user["email"], "role": user["role"]}


@app.post("/api/auth/refresh")
async def refresh(payload: RefreshPayload):
    try:
        result = await supabase_auth.refresh(payload.refresh_token)
    except SupabaseError as exc:
        raise HTTPException(exc.status_code, "Refresh token is invalid or expired") from exc
    profile = result.get("user") or {}
    return {
        "access_token": result["access_token"],
        "refresh_token": result.get("refresh_token"),
        "token_type": "bearer",
        "user": {
            "id": profile.get("id"),
            "email": profile.get("email"),
            "role": (profile.get("app_metadata") or {}).get("role", "user"),
        },
    }


@app.post("/api/auth/logout")
async def logout(user: dict = Depends(current_user)):
    try:
        await supabase_auth.sign_out(user["_access_token"])
    except SupabaseError as exc:
        raise HTTPException(exc.status_code, str(exc)) from exc
    logger.info("Supabase authentication ended user_id=%s", user["id"])
    return {"status": "signed_out"}


def public(item: Item) -> dict:
    return {
        "id": item.id,
        "type": item.kind,
        "title": item.title,
        "category": item.category,
        "description": item.description,
        "location": item.location,
        "occurred_at": item.occurred_at.isoformat(),
    }


def parse_embedding(value: str | None) -> list[float] | None:
    if not value:
        return None
    try:
        result = json.loads(value)
        return result if isinstance(result, list) else None
    except json.JSONDecodeError:
        return None


def stored_embedding(value: list[float] | None, fallback: str | None) -> list[float] | None:
    if value is not None:
        return [float(component) for component in value]
    return parse_embedding(fallback)


def report_fingerprint(report: Report) -> str:
    parts = (
        report.type,
        report.title,
        report.category,
        report.description,
        report.location,
        report.occurred_at.isoformat(),
        json.dumps(report.private_attributes, sort_keys=True),
    )
    normalized = "\x1f".join(re.sub(r"\s+", " ", part.strip().casefold()) for part in parts)
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


def match_candidates(db: DbSession, kind: str, text_vector: list[float] | None, visual_vector: list[float] | None) -> list[Item]:
    if db.bind and db.bind.dialect.name == "postgresql" and (text_vector or visual_vector):
        candidates: dict[str, Item] = {}
        if text_vector:
            for candidate in (
                db.query(Item)
                .filter(Item.kind == kind, Item.description_vector.isnot(None))
                .order_by(Item.description_vector.cosine_distance(text_vector))
                .limit(100)
                .all()
            ):
                candidates[candidate.id] = candidate
        if visual_vector:
            for candidate in (
                db.query(Item)
                .filter(Item.kind == kind, Item.visual_vector.isnot(None))
                .order_by(Item.visual_vector.cosine_distance(visual_vector))
                .limit(100)
                .all()
            ):
                candidates[candidate.id] = candidate
        recent = db.query(Item).filter(Item.kind == kind).order_by(Item.created_at.desc()).limit(100).all()
        for candidate in recent:
            candidates.setdefault(candidate.id, candidate)
        return list(candidates.values())
    return db.query(Item).filter(Item.kind == kind).order_by(Item.created_at.desc()).limit(200).all()


def consider_match(db: DbSession, lost: Item, found: Item) -> dict | None:
    lost_data = {
        "title": lost.title,
        "description": lost.description,
        "category": lost.category,
        "location": lost.location,
        "occurred_at": lost.occurred_at,
        "latitude": lost.latitude,
        "longitude": lost.longitude,
        "attributes": json.loads(lost.visual_attributes_json or "{}"),
    }
    found_data = {
        "title": found.title,
        "description": found.description,
        "category": found.category,
        "location": found.location,
        "occurred_at": found.occurred_at,
        "latitude": found.latitude,
        "longitude": found.longitude,
        "attributes": json.loads(found.visual_attributes_json or "{}"),
    }
    result = team.match.run(
        lost_data,
        found_data,
        stored_embedding(lost.description_vector, lost.text_embedding_json),
        stored_embedding(found.description_vector, found.text_embedding_json),
        stored_embedding(lost.visual_vector, lost.image_embedding_json),
        stored_embedding(found.visual_vector, found.image_embedding_json),
    )
    existing = db.query(Match).filter(
        Match.lost_id == lost.id,
        Match.found_id == found.id,
    ).first()
    if result["score"] < 35:
        if existing:
            db.delete(existing)
        return None
    if existing:
        existing.score = result["score"]
        existing.reasons = json.dumps(result["reasons"])
        existing.components_json = json.dumps(result["components"])
        existing.conflicts_json = json.dumps(result["conflicting_attributes"])
        existing.confidence_level = result["confidence_level"]
        existing.ambiguous = result["ambiguous"]
        result["verification_status"] = existing.status
        return {"id": existing.id, **result}
    match = Match(
        id=str(uuid4()),
        lost_id=lost.id,
        found_id=found.id,
        score=result["score"],
        reasons=json.dumps(result["reasons"]),
        components_json=json.dumps(result["components"]),
        conflicts_json=json.dumps(result["conflicting_attributes"]),
        confidence_level=result["confidence_level"],
        ambiguous=result["ambiguous"],
    )
    db.add(match)
    result["verification_status"] = match.status
    return {"id": match.id, **result}


@app.get("/health")
def health():
    return {
        "status": "ok",
        "ai_mode": team.mode,
        "image_clip": "dependencies_installed" if team.image.available else "not_installed",
        "gemini": "configured" if team.llm.enabled else "not_configured",
        "sentence_transformers": "dependencies_installed" if team.semantic.available else "not_installed",
        "match_weights": team.match.weights,
        "supabase_auth": "configured" if supabase_auth.configured else "not_configured",
        "postgres_rls": bool(SUPABASE_RLS_ENABLED and engine.dialect.name == "postgresql"),
    }


@app.get("/")
def root():
    return {
        "name": "Lost & Found Detective API",
        "status": "ok",
        "health": "/health",
        "docs": "/docs",
    }


@app.get("/api/demo/status")
def demo_status():
    return {
        "enabled": DEMO_MODE_ENABLED,
        "simulated_data": True,
        "persistent": False,
        "providers": {
            "gemini": "configured" if team.llm.enabled else "not_configured",
            "open_clip": "dependencies_installed" if team.image.available else "not_installed",
            "sentence_transformers": "dependencies_installed" if team.semantic.available else "not_installed",
        },
    }


@app.post("/api/demo/run")
async def run_demo():
    if not DEMO_MODE_ENABLED:
        raise HTTPException(404, "Guided demo is disabled")
    return await run_guided_demo(team)


@app.post("/api/demo/questions")
async def demo_questions():
    if not DEMO_MODE_ENABLED:
        raise HTTPException(404, "Guided demo is disabled")
    result = await team.verify.generate([DEMO_PRIVATE_CLUE])
    if result["status"] != "ok":
        raise HTTPException(503, f"Real verification-question generation unavailable: {result['error']}")
    return {
        "questions": result["questions"],
        "simulated_data": True,
        "private_clue_returned": False,
        "human_review_required": True,
    }


@app.post("/api/demo/evaluate")
async def demo_evaluate(payload: VerificationAnswers):
    if not DEMO_MODE_ENABLED:
        raise HTTPException(404, "Guided demo is disabled")
    result = await team.verify.evaluate([DEMO_PRIVATE_CLUE], payload.answers)
    if result["status"] != "ok":
        raise HTTPException(503, f"Real answer evaluation unavailable: {result['error']}")
    return {
        "evaluation": result["evaluation"],
        "simulated_data": True,
        "human_review_required": True,
        "ownership_approved": False,
    }


@app.get("/api/agents")
def agents():
    return {
        "mode": team.mode,
        "agents": [
            {"name": "Image Intelligence", "status": "dependencies_installed" if team.image.available else "not_installed", "provider": "OpenCLIP zero-shot"},
            {"name": "Image reasoning", "status": "provider_ready" if team.llm.enabled else "not_configured", "provider": "Gemini multimodal"},
            {"name": "Description Intelligence", "status": "provider_ready" if team.llm.enabled else "not_configured", "provider": "Gemini"},
            {"name": "Semantic Embeddings", "status": "dependencies_installed" if team.semantic.available else "not_installed", "provider": "Sentence Transformers"},
            {"name": "Location enrichment", "status": "ready" if team.maps.available else "not_configured", "provider": "Google Maps Geocoding"},
            {"name": "Match Detection", "status": "ready", "provider": "OpenCLIP, Sentence Transformers, pgvector"},
            {"name": "Ownership Verification", "status": "provider_ready" if team.llm.enabled else "not_configured", "provider": "Gemini, Supabase-authenticated admin"},
            {"name": "Notification", "status": "ready" if team.notify.available else "not_configured", "provider": "SMTP"},
            {"name": "Recovery Coordination", "status": "ready", "provider": "Persisted state machine"},
        ],
    }


@app.get("/api/items")
def items(db: DbSession = Depends(session)):
    return [public(item) for item in db.query(Item).order_by(Item.created_at.desc()).limit(100)]


@app.get("/api/matches")
def matches(user: dict = Depends(current_user), db: DbSession = Depends(session)):
    result = []
    item_ids = db.query(Item.id).filter_by(owner_id=user["id"])
    query = db.query(Match).filter(
        (Match.lost_id.in_(item_ids)) | (Match.found_id.in_(item_ids))
    )
    if user.get("role") == "admin":
        query = db.query(Match)
    for match in query.order_by(Match.score.desc()).all():
        result.append({
            "id": match.id,
            "lost_item_id": match.lost_id,
            "found_item_id": match.found_id,
            "score": match.score,
            "reasons": json.loads(match.reasons),
            "status": match.status,
            "verification_status": match.status,
            "confidence_level": match.confidence_level,
            "ambiguous": match.ambiguous,
            "confidence_label": "similarity score, not probability",
            "components": json.loads(match.components_json or "{}"),
            "conflicting_attributes": json.loads(match.conflicts_json or "[]"),
        })
    return result


@app.get("/api/matches/{match_id}/location")
def match_location(
    match_id: str,
    user: dict = Depends(current_user),
    db: DbSession = Depends(session),
):
    match = db.get(Match, match_id)
    if not match:
        raise HTTPException(404, "Match not found")
    lost = db.get(Item, match.lost_id)
    found = db.get(Item, match.found_id)
    if not lost or not found:
        raise HTTPException(404, "Match not found")
    if user.get("role") != "admin" and user["id"] not in {lost.owner_id, found.owner_id}:
        raise HTTPException(404, "Match not found")

    locations = []
    for label, item in (("lost", lost), ("found", found)):
        if item.latitude is not None and item.longitude is not None:
            locations.append({
                "label": label,
                "latitude": round(item.latitude, 3),
                "longitude": round(item.longitude, 3),
            })
    return {
        "status": "available" if locations else "coordinates_unavailable",
        "locations": locations,
        "coordinates_are_approximate": True,
    }


@app.get("/api/dashboard")
def dashboard(db: DbSession = Depends(session)):
    return {
        "lost": db.query(Item).filter_by(kind="lost").count(),
        "found": db.query(Item).filter_by(kind="found").count(),
        "potential_matches": db.query(Match).count(),
        "recovered": db.query(Match).filter_by(status="recovered").count(),
        "ai_mode": team.mode,
    }


@app.get("/api/me/items")
def user_items(user: dict = Depends(current_user), db: DbSession = Depends(session)):
    query = db.query(Item)
    if user.get("role") != "admin":
        query = query.filter_by(owner_id=user["id"])
    return [public(item) for item in query.order_by(Item.created_at.desc()).limit(100)]


@app.get("/api/me/dashboard")
def user_dashboard(user: dict = Depends(current_user), db: DbSession = Depends(session)):
    lost_count = db.query(Item).filter_by(owner_id=user["id"], kind="lost").count()
    found_count = db.query(Item).filter_by(owner_id=user["id"], kind="found").count()
    item_ids = db.query(Item.id).filter_by(owner_id=user["id"])
    match_count = db.query(Match).filter(
        (Match.lost_id.in_(item_ids)) | (Match.found_id.in_(item_ids))
    ).count()
    recovered_count = db.query(Match).filter(
        Match.status == "recovered",
        ((Match.lost_id.in_(item_ids)) | (Match.found_id.in_(item_ids))),
    ).count()
    return {"lost": lost_count, "found": found_count, "matches": match_count, "recovered": recovered_count}


@app.get("/api/me/notifications")
def user_notifications(user: dict = Depends(current_user), db: DbSession = Depends(session)):
    return [
        {"id": entry.id, "match_id": entry.match_id, "channel": entry.channel, "status": entry.status, "attempts": entry.attempts}
        for entry in db.query(Notification).filter_by(recipient=user["email"]).order_by(Notification.created_at.desc()).limit(100)
    ]


@app.get("/api/admin/dashboard")
def admin_dashboard(user: dict = Depends(require_admin), db: DbSession = Depends(session)):
    return {
        "lost_reports": db.query(Item).filter_by(kind="lost").count(),
        "found_reports": db.query(Item).filter_by(kind="found").count(),
        "open_reports": db.query(Item).count(),
        "matches": db.query(Match).count(),
        "recovered": db.query(Match).filter_by(status="recovered").count(),
        "pending_verification": db.query(Match).filter_by(status="verification_pending").count(),
    }


@app.get("/api/analytics")
def analytics(user: dict = Depends(require_admin), db: DbSession = Depends(session)):
    return {
        "reports_by_category": [
            {"category": category, "count": count}
            for category, count in db.query(Item.category, func.count(Item.id))
            .group_by(Item.category).order_by(func.count(Item.id).desc()).limit(20)
        ],
        "matches_by_status": [
            {"status": status_name, "count": count}
            for status_name, count in db.query(Match.status, func.count(Match.id))
            .group_by(Match.status).order_by(Match.status)
        ],
        "agent_providers": {
            "image": "OpenCLIP",
            "description": "Gemini and Sentence Transformers",
            "vector_search": "pgvector" if db.bind and db.bind.dialect.name == "postgresql" else "disabled (development database)",
        },
    }


@app.post("/api/items")
async def create(report: Report, user: dict = Depends(current_user), db: DbSession = Depends(session)):
    fingerprint = report_fingerprint(report)
    fingerprint = hashlib.sha256(f"{user['id']}:{fingerprint}".encode()).hexdigest()
    duplicate = db.query(Item).filter_by(fingerprint=fingerprint).first()
    if duplicate:
        raise HTTPException(409, "An identical report already exists in your account")
    latitude, longitude = report.latitude, report.longitude
    location_enrichment = {"status": "coordinates_provided", "error": None}
    if latitude is None:
        location_enrichment = await team.maps.geocode(report.location)
        coordinates = location_enrichment.get("coordinates")
        if location_enrichment["status"] == "ok" and coordinates:
            latitude = coordinates["latitude"]
            longitude = coordinates["longitude"]
    item = Item(
        id=str(uuid4()),
        owner_id=user["id"],
        kind=report.type,
        title=report.title,
        category=report.category,
        description=report.description,
        location=report.location,
        occurred_at=report.occurred_at,
        latitude=latitude,
        longitude=longitude,
        fingerprint=fingerprint,
    )
    description = await team.description.run(report.title, report.category, report.description)
    item.text_embedding_json = json.dumps(description["embedding"]) if description["embedding"] else None
    item.description_vector = description["embedding"]
    item.visual_attributes_json = json.dumps(description["attributes"])
    db.add(item)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(409, "An identical report already exists in your account") from exc
    if report.private_attributes:
        db.add(PrivateClue(
            item_id=item.id,
            owner_id=user["id"],
            clues_json=json.dumps(report.private_attributes),
        ))

    made = []
    opposite_kind = "found" if report.type == "lost" else "lost"
    candidates = match_candidates(db, opposite_kind, item.description_vector, item.visual_vector)
    for candidate in candidates:
        lost = item if report.type == "lost" else candidate
        found = candidate if report.type == "lost" else item
        made_result = consider_match(db, lost, found)
        if made_result:
            made.append(made_result)
    team.match.mark_ambiguous(made, AMBIGUOUS_SCORE_MARGIN)
    for candidate in made:
        stored = db.get(Match, candidate["id"])
        if stored:
            stored.ambiguous = candidate["ambiguous"]
            stored.confidence_level = candidate["confidence_level"]
    audit(db, user, "report.created", "item", item.id, {"kind": report.type})
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(409, "A concurrent request created a duplicate report or match") from exc
    return {
        "item": public(item),
        "matches_created": made,
        "ai_mode": team.mode,
        "description_provider": description["provider_status"],
        "description_status": description["status"],
        "location_enrichment": location_enrichment,
    }


@app.post("/api/items/{item_id}/image")
async def image(
    item_id: str,
    file: UploadFile = File(...),
    user: dict = Depends(current_user),
    db: DbSession = Depends(session),
):
    item = db.get(Item, item_id)
    if not item:
        raise HTTPException(404, "Item not found")
    if item.owner_id != user["id"] and user.get("role") != "admin":
        raise HTTPException(403, "Only the report owner may upload an image")
    if file.content_type not in {"image/jpeg", "image/png", "image/webp"}:
        raise HTTPException(415, "JPEG, PNG or WebP only")
    data = await file.read(5 * 1024 * 1024 + 1)
    if len(data) > 5 * 1024 * 1024:
        raise HTTPException(413, "Maximum image size is 5 MB")
    result = await team.image.run(data, file.content_type)
    if result["status"] != "ok":
        if result["status"] == "invalid_image":
            raise HTTPException(415, result["error"])
        raise HTTPException(503, f"Image analysis unavailable: {result['error']}")
    safe_filename = f"{uuid4()}.{file.content_type.split('/')[-1]}"
    storage_path = await supabase_storage.upload_private(
        user["_access_token"],
        user["id"],
        item.id,
        safe_filename,
        file.content_type,
        data,
    )
    item.image_embedding_json = json.dumps(result["embedding"])
    item.visual_vector = result["embedding"]
    description_attributes = json.loads(item.visual_attributes_json or "{}")
    description_attributes.update({
        "dominant_color": result["attributes"]["dominant_color"]["label"],
        "objects": [candidate["label"] for candidate in result["attributes"]["objects"]],
    })
    for attribute in ("colors", "material", "shape", "distinguishing_features"):
        if attribute in result["attributes"]:
            description_attributes[attribute] = result["attributes"][attribute]
    item.visual_attributes_json = json.dumps(description_attributes)
    item.image_storage_path = storage_path
    db.flush()
    opposite_kind = "found" if item.kind == "lost" else "lost"
    candidates = match_candidates(db, opposite_kind, item.description_vector, item.visual_vector)
    made = []
    for candidate in candidates:
        lost, found = (item, candidate) if item.kind == "lost" else (candidate, item)
        match = consider_match(db, lost, found)
        if match:
            made.append(match)
    team.match.mark_ambiguous(made, AMBIGUOUS_SCORE_MARGIN)
    for candidate in made:
        stored = db.get(Match, candidate["id"])
        if stored:
            stored.ambiguous = candidate["ambiguous"]
            stored.confidence_level = candidate["confidence_level"]
    audit(db, user, "image.analyzed", "item", item.id, {"stored_privately": storage_path is not None})
    try:
        db.commit()
    except SQLAlchemyError:
        db.rollback()
        if storage_path:
            await supabase_storage.delete_private(user["_access_token"], storage_path)
        raise
    return {
        "item_id": item_id,
        "status": result["status"],
        "attributes": result["attributes"],
        "provider_status": result.get("provider_status", {}),
        "matches_updated": len(made),
        "stored_privately": storage_path is not None,
    }


@app.post("/api/matches/{match_id}/verify")
async def verify(
    match_id: str,
    user: dict = Depends(require_admin),
    db: DbSession = Depends(session),
):
    match = db.get(Match, match_id)
    if not match:
        raise HTTPException(404, "Match not found")
    lost = db.get(Item, match.lost_id)
    private_entry = db.get(PrivateClue, lost.id) if lost else None
    private_clues = json.loads(private_entry.clues_json) if private_entry else []
    if not private_clues:
        raise HTTPException(422, "Private clues are required for ownership verification")
    generated = await team.verify.generate(private_clues)
    if generated["status"] != "ok":
        raise HTTPException(503, f"Verification provider unavailable: {generated['error']}")
    verification = db.query(Verification).filter_by(match_id=match_id).first()
    if not verification:
        verification = Verification(
            id=str(uuid4()),
            match_id=match_id,
            questions=json.dumps(generated["questions"]),
        )
        db.add(verification)
    else:
        verification.questions = json.dumps(generated["questions"])
    match.status = "verification_pending"
    audit(db, user, "verification.questions_generated", "match", match_id, {"question_count": len(generated["questions"])})
    db.commit()
    return {
        "mode": "gemini" if team.llm.enabled else "provider_not_configured",
        "questions": generated["questions"],
        "status": match.status,
        "human_review_required": True,
    }


@app.post("/api/matches/{match_id}/verification-answers")
async def verification_answers(
    match_id: str,
    payload: VerificationAnswers,
    user: dict = Depends(require_admin),
    db: DbSession = Depends(session),
):
    match = db.get(Match, match_id)
    if not match:
        raise HTTPException(404, "Match not found")
    lost = db.get(Item, match.lost_id)
    private_entry = db.get(PrivateClue, lost.id) if lost else None
    private_clues = json.loads(private_entry.clues_json) if private_entry else []
    verification = db.query(Verification).filter_by(match_id=match_id).first()
    if not verification:
        raise HTTPException(409, "Generate verification questions before submitting answers")
    result = await team.verify.evaluate(private_clues, payload.answers)
    if result["status"] != "ok":
        raise HTTPException(503, f"Verification provider unavailable: {result['error']}")
    verification.answers = json.dumps(payload.answers)
    verification.evaluation = json.dumps(result["evaluation"])
    verification.status = "evaluated"
    audit(db, user, "verification.answers_evaluated", "match", match_id, {"human_review_required": True})
    db.commit()
    return {
        "evaluation": result["evaluation"],
        "status": match.status,
        "human_review_required": True,
        "ownership_approved": False,
    }


@app.patch("/api/matches/{match_id}/status")
def status(
    match_id: str,
    payload: StatusChange,
    user: dict = Depends(require_admin),
    db: DbSession = Depends(session),
):
    match = db.get(Match, match_id)
    if not match:
        raise HTTPException(404, "Match not found")
    try:
        target = team.recovery.transition(match.status, payload.status)
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    if target == "recovered" and not db.query(Verification).filter_by(match_id=match_id, status="evaluated").first():
        raise HTTPException(409, "Human recovery requires an evaluated verification")
    if target == "verified_pending_handover" and not db.query(Verification).filter_by(match_id=match_id, status="evaluated").first():
        raise HTTPException(409, "Human review requires evaluated verification answers")
    previous = match.status
    match.status = target
    db.add(RecoveryEvent(
        id=str(uuid4()),
        match_id=match_id,
        actor=user["email"],
        from_status=previous,
        to_status=target,
        reason=payload.reason,
    ))
    audit(db, user, "recovery.status_changed", "match", match_id, {"from": previous, "to": target})
    db.commit()
    return {
        "status": match.status,
        "human_confirmation_required": target == "recovered",
        "ownership_approved": False,
    }


@app.post("/api/matches/{match_id}/notify")
async def notify(match_id: str, user: dict = Depends(current_user), db: DbSession = Depends(session)):
    match = db.get(Match, match_id)
    if not match:
        raise HTTPException(404, "Match not found")
    existing = db.query(Notification).filter_by(
        recipient=user["email"],
        match_id=match_id,
        channel="email",
    ).first()
    if existing:
        return {"notification_id": existing.id, "status": "suppressed_duplicate", "attempts": existing.attempts}
    notification = Notification(
        id=str(uuid4()),
        recipient=user["email"],
        match_id=match_id,
        channel="email",
        status="queued",
        attempts=0,
    )
    db.add(notification)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        set_rls_context(db, user)
        duplicate = db.query(Notification).filter_by(
            recipient=user["email"],
            match_id=match_id,
            channel="email",
        ).first()
        if duplicate:
            return {"notification_id": duplicate.id, "status": "suppressed_duplicate", "attempts": duplicate.attempts}
        raise
    notification_id = notification.id
    audit(db, user, "notification.queued", "notification", notification_id)
    db.commit()
    set_rls_context(db, user)
    notification = db.get(Notification, notification_id)
    if not notification:
        raise HTTPException(500, "Notification record could not be reloaded")
    notification.attempts += 1
    result = await team.notify.deliver(
        user["email"],
        "A potential lost/found match was identified",
        f"Match {match_id} has a similarity score of {match.score}/100. Review by human staff before ownership or recovery decisions.",
    )
    notification.status = result["status"]
    notification.error = result["error"]
    audit(db, user, "notification.delivery_attempted", "notification", notification.id, {"status": result["status"]})
    db.commit()
    return {"notification_id": notification.id, "status": notification.status, "attempts": notification.attempts}
