import json
from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app import main
from app.db import Base, Item, PrivateClue
from app.supabase_client import SupabaseError


ADMIN = {
    "id": "admin-user-id",
    "email": "admin@example.test",
    "app_metadata": {"role": "admin"},
}


class FakeDescription:
    async def run(self, title, category, description):
        return {
            "status": "ok",
            "attributes": {"category": category},
            "embedding": [1.0, 0.0] + [0.0] * 382,
            "provider_status": {"extraction": "ok", "embedding": "ok"},
            "error": None,
        }


class FakeImage:
    available = False

    async def run(self, data, mime):
        return {
            "status": "ok",
            "embedding": [1.0, 0.0] + [0.0] * 510,
            "attributes": {
                "dominant_color": {"label": "blue", "rgb": [1, 2, 200]},
                "objects": [{"label": "a backpack", "similarity": 0.9}],
            },
            "error": None,
        }


class FakeVerification:
    async def generate(self, clues):
        return {"status": "ok", "questions": ["Describe the private mark"], "error": None}

    async def evaluate(self, clues, answers):
        return {
            "status": "ok",
            "evaluation": {
                "evidence": ["Answer reviewed"],
                "contradictions": [],
                "suspicious": False,
                "evidence_strength": "medium",
                "human_review_required": True,
                "recommendation": "strong_for_human_review",
            },
            "error": None,
        }


class FakeMaps:
    available = False

    async def geocode(self, location):
        return {
            "status": "unavailable",
            "coordinates": None,
            "error": "GOOGLE_MAPS_API_KEY is not configured",
        }


@pytest.fixture
def client(monkeypatch):
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    test_session = sessionmaker(bind=engine, autoflush=False, autocommit=False)

    def override_session():
        db = test_session()
        try:
            yield db
        finally:
            db.close()

    team = main.Team()
    team.description = FakeDescription()
    team.image = FakeImage()
    team.verify = FakeVerification()
    team.maps = FakeMaps()
    monkeypatch.setattr(main, "team", team)
    monkeypatch.setattr(main, "DEMO_MODE_ENABLED", True)

    async def fake_user(token):
        if token == "regular-token":
            return {"id": "regular-user-id", "email": "user@example.test", "app_metadata": {}}
        if token != "test-supabase-token":
            raise SupabaseError("Invalid Supabase token", 401)
        return ADMIN

    async def fake_sign_up(email, password):
        return {
            "access_token": "test-supabase-token",
            "refresh_token": "test-refresh-token-value-123456",
            "user": ADMIN,
        }

    async def fake_sign_in(email, password):
        return await fake_sign_up(email, password)

    async def fake_google_sign_in(provider, id_token):
        assert provider == "google"
        assert len(id_token) >= 100
        return await fake_sign_up(ADMIN["email"], "not-returned")

    async def fake_refresh(refresh_token):
        return await fake_sign_up(ADMIN["email"], "not-returned")

    async def fake_sign_out(access_token):
        assert access_token == "test-supabase-token"

    monkeypatch.setattr(main.supabase_auth, "user", fake_user)
    monkeypatch.setattr(main.supabase_auth, "sign_up", fake_sign_up)
    monkeypatch.setattr(main.supabase_auth, "sign_in", fake_sign_in)
    monkeypatch.setattr(main.supabase_auth, "sign_in_with_id_token", fake_google_sign_in)
    monkeypatch.setattr(main.supabase_auth, "refresh", fake_refresh)
    monkeypatch.setattr(main.supabase_auth, "sign_out", fake_sign_out)
    main.app.dependency_overrides[main.session] = override_session
    with TestClient(main.app) as test_client:
        test_client.app.state.test_session = test_session
        test_client.headers.update({"Authorization": "Bearer test-supabase-token"})
        yield test_client
    main.app.dependency_overrides.clear()
    engine.dispose()


def test_root_returns_api_status_and_discovery_links(client):
    response = client.get("/")
    assert response.status_code == 200
    assert response.json() == {
        "name": "Lost & Found Detective API",
        "status": "ok",
        "health": "/health",
        "docs": "/docs",
    }


def report(kind, title, private_attributes=None):
    return {
        "type": kind,
        "title": title,
        "category": "Bags",
        "description": "Blue canvas backpack with a silver zipper",
        "location": "Central library",
        "occurred_at": datetime.now(timezone.utc).isoformat(),
        "private_attributes": private_attributes or [],
    }


def test_report_to_match_verification_and_human_recovery_flow(client):
    lost = client.post("/api/items", json=report("lost", "Blue backpack", ["silver zipper mark"]))
    found = client.post("/api/items", json=report("found", "Blue backpack"))
    assert lost.status_code == found.status_code == 200
    match = found.json()["matches_created"][0]
    match_id = match["id"]
    assert match["components"]["description"] == 1.0
    assert client.get("/api/matches").json()[0]["components"]["description"] == 1.0

    question_response = client.post(f"/api/matches/{match_id}/verify")
    assert question_response.status_code == 200
    assert question_response.json()["human_review_required"] is True
    answers = client.post(
        f"/api/matches/{match_id}/verification-answers",
        json={"answers": ["silver zipper mark"]},
    )
    assert answers.status_code == 200
    assert answers.json()["ownership_approved"] is False
    assert answers.json()["status"] == "verification_pending"

    update = {"reason": "Manual confirmation"}
    reviewed = client.patch(
        f"/api/matches/{match_id}/status",
        json={**update, "status": "verified_pending_handover"},
    )
    assert reviewed.status_code == 200
    recovered = client.patch(
        f"/api/matches/{match_id}/status",
        json={**update, "status": "recovered"},
    )
    assert recovered.status_code == 200
    assert recovered.json()["human_confirmation_required"] is True
    assert client.get("/api/dashboard").json()["recovered"] == 1


def test_match_map_locations_are_private_and_approximate(client):
    lost_payload = report("lost", "Blue backpack")
    lost_payload.update(latitude=37.42197, longitude=-122.08408)
    found_payload = report("found", "Blue backpack")
    found_payload.update(latitude=37.42305, longitude=-122.08343)
    client.post("/api/items", json=lost_payload)
    found_response = client.post("/api/items", json=found_payload)
    match_id = found_response.json()["matches_created"][0]["id"]

    locations = client.get(f"/api/matches/{match_id}/location")
    assert locations.status_code == 200
    assert locations.json()["coordinates_are_approximate"] is True
    assert locations.json()["locations"] == [
        {"label": "lost", "latitude": 37.422, "longitude": -122.084},
        {"label": "found", "latitude": 37.423, "longitude": -122.083},
    ]

    client.headers.update({"Authorization": "Bearer regular-token"})
    assert client.get(f"/api/matches/{match_id}/location").status_code == 404


def test_match_map_endpoint_requires_authentication(client):
    lost_payload = report("lost", "Blue backpack")
    lost_payload.update(latitude=37.42197, longitude=-122.08408)
    found_payload = report("found", "Blue backpack")
    found_payload.update(latitude=37.42305, longitude=-122.08343)
    client.post("/api/items", json=lost_payload)
    found_response = client.post("/api/items", json=found_payload)
    match_id = found_response.json()["matches_created"][0]["id"]

    client.headers.pop("Authorization", None)
    assert client.get(f"/api/matches/{match_id}/location").status_code == 401


def test_notification_is_idempotent_and_reports_delivery_configuration(client):
    client.post("/api/items", json=report("lost", "Blue backpack", ["private mark"]))
    found = client.post("/api/items", json=report("found", "Blue backpack"))
    match_id = found.json()["matches_created"][0]["id"]
    first = client.post(f"/api/matches/{match_id}/notify")
    second = client.post(f"/api/matches/{match_id}/notify")
    assert first.status_code == second.status_code == 200
    assert first.json()["status"] == "not_configured"
    assert second.json()["status"] == "suppressed_duplicate"


def test_item_public_response_never_returns_private_clues(client):
    response = client.post("/api/items", json=report("lost", "Blue backpack", ["secret engraving"]))
    assert response.status_code == 200
    assert "private_attributes" not in response.json()["item"]
    assert "secret engraving" not in json.dumps(response.json()["item"])


def test_guided_demo_runs_agents_without_persisting_or_exposing_private_clues(client):
    with client.app.state.test_session() as db:
        before = db.query(Item).count()

    analysis = client.post("/api/demo/run")
    assert analysis.status_code == 200
    data = analysis.json()
    assert data["simulated_data"] is True
    assert data["persistent"] is False
    assert len(data["reports"]) == 2
    assert all(report["image_data_url"].startswith("data:image/png;base64,") for report in data["reports"])
    assert all("Generated demo illustration" in report["image_label"] for report in data["reports"])
    assert {stage["name"] for stage in data["stages"]} >= {
        "OpenCLIP image intelligence",
        "Hybrid match detection",
        "Notification Agent",
        "Ownership verification",
        "Recovery Coordination Agent",
    }
    assert data["notification_event"]["delivery_attempted"] is False
    assert data["recovery_preflight"]["persistent"] is False
    assert "A small silver crescent charm" not in json.dumps(data)

    questions = client.post("/api/demo/questions")
    assert questions.status_code == 200
    assert questions.json()["private_clue_returned"] is False
    evaluated = client.post("/api/demo/evaluate", json={"answers": ["A silver charm"]})
    assert evaluated.status_code == 200
    assert evaluated.json()["ownership_approved"] is False
    assert evaluated.json()["human_review_required"] is True

    with client.app.state.test_session() as db:
        assert db.query(Item).count() == before


def test_guided_demo_does_not_claim_questions_when_gemini_is_unavailable(client, monkeypatch):
    async def unavailable(clues):
        return {"status": "unavailable", "questions": [], "error": "GEMINI_API_KEY is not configured"}

    monkeypatch.setattr(main.team.verify, "generate", unavailable)
    response = client.post("/api/demo/questions")
    assert response.status_code == 503
    assert "unavailable" in response.json()["detail"]


def test_guided_demo_preserves_unavailable_image_and_semantic_states(client, monkeypatch):
    async def unavailable_description(title, category, description):
        return {
            "status": "partial",
            "attributes": {},
            "embedding": None,
            "provider_status": {"extraction": "unavailable", "embedding": "unavailable"},
            "error": "AI providers are not configured",
        }

    async def unavailable_image(data, mime):
        return {"status": "error", "embedding": None, "attributes": {}, "error": "OpenCLIP unavailable"}

    monkeypatch.setattr(main.team.description, "run", unavailable_description)
    monkeypatch.setattr(main.team.image, "run", unavailable_image)
    response = client.post("/api/demo/run")
    assert response.status_code == 200
    data = response.json()
    stage_status = {stage["name"]: stage["status"] for stage in data["stages"]}
    assert stage_status["Gemini description extraction"] == "unavailable"
    assert stage_status["Sentence Transformer embeddings"] == "unavailable"
    assert stage_status["OpenCLIP image intelligence"] == "unavailable"
    assert data["match"]["components"]["visual"] is None
    assert data["match"]["components"]["semantic_description"] is None
    assert data["reports"][0]["image_analysis"]["error"] == "OpenCLIP unavailable"


def test_private_clue_storage_is_separate_and_owned(client):
    response = client.post("/api/items", json=report("lost", "Blue backpack", ["secret engraving"]))
    item_id = response.json()["item"]["id"]
    private = client.get("/api/items").json()[0]
    assert "secret engraving" not in json.dumps(private)
    with client.app.state.test_session() as db:
        clue = db.get(PrivateClue, item_id)
        assert json.loads(clue.clues_json) == ["secret engraving"]
        assert clue.owner_id == ADMIN["id"]


def test_invalid_supabase_token_and_non_admin_verification_are_denied(client):
    client.headers.update({"Authorization": "Bearer invalid"})
    assert client.get("/api/matches").status_code == 401
    client.headers.update({"Authorization": "Bearer regular-token"})
    assert client.post("/api/matches/missing/verify").status_code == 403


def test_identical_reports_are_rejected_for_authenticated_owner(client):
    payload = report("lost", "Blue backpack")
    assert client.post("/api/items", json=payload).status_code == 200
    duplicate = client.post("/api/items", json=payload)
    assert duplicate.status_code == 409
    assert "identical report" in duplicate.json()["detail"]


def test_admin_dashboards_return_real_database_metrics(client):
    assert client.get("/api/auth/me").json()["role"] == "admin"
    admin = client.get("/api/admin/dashboard")
    assert admin.status_code == 200
    assert admin.json()["open_reports"] == 0
    analytics = client.get("/api/analytics")
    assert analytics.status_code == 200
    assert "reports_by_category" in analytics.json()


def test_agent_status_reports_optional_maps_configuration(client):
    response = client.get("/api/agents")
    assert response.status_code == 200
    status = {agent["name"]: agent["status"] for agent in response.json()["agents"]}
    expected_image_status = "provider_ready" if main.team.llm.enabled else "not_configured"
    assert status["Image reasoning"] == expected_image_status
    assert status["Location enrichment"] == "not_configured"


def test_supabase_auth_endpoints_return_provider_tokens(client):
    registration = client.post(
        "/api/auth/register",
        json={"email": "new@example.test", "password": "VeryStrongPassword123!"},
    )
    login = client.post(
        "/api/auth/login",
        json={"email": "new@example.test", "password": "VeryStrongPassword123!"},
    )
    assert registration.status_code == login.status_code == 200
    assert registration.json()["token_type"] == "bearer"
    assert registration.json()["refresh_token"] == "test-refresh-token-value-123456"


def test_google_auth_returns_supabase_session_tokens(client):
    response = client.post("/api/auth/google", json={"id_token": "g" * 100})
    assert response.status_code == 200
    assert response.json()["access_token"] == "test-supabase-token"
    assert response.json()["refresh_token"] == "test-refresh-token-value-123456"
    assert response.json()["user"]["email"] == ADMIN["email"]


def test_google_auth_rejects_short_identity_tokens(client):
    response = client.post("/api/auth/google", json={"id_token": "not-a-token"})
    assert response.status_code == 422


def test_auth_validation_does_not_echo_submitted_password(client):
    password = "short-pass"
    response = client.post(
        "/api/auth/login",
        json={"email": "user@example.test", "password": password},
    )
    assert response.status_code == 422
    assert password not in response.text
    assert response.json()["detail"][0]["msg"] == "String should have at least 12 characters"


def test_logout_revokes_supabase_session(client):
    response = client.post("/api/auth/logout")
    assert response.status_code == 200
    assert response.json() == {"status": "signed_out"}


def test_image_upload_recomputes_match_and_keeps_storage_private(client):
    created = client.post("/api/items", json=report("lost", "Blue backpack"))
    item_id = created.json()["item"]["id"]
    response = client.post(
        f"/api/items/{item_id}/image",
        files={"file": ("backpack.png", b"png bytes", "image/png")},
    )
    assert response.status_code == 200
    assert response.json()["matches_updated"] == 0
    assert response.json()["stored_privately"] is False
    assert "embedding" not in response.json()


def test_authentication_is_required_for_private_routes(client):
    client.headers.pop("Authorization", None)
    assert client.get("/api/matches").status_code == 401
    assert client.get("/api/me/dashboard").status_code == 401


def test_report_text_is_normalized_and_coordinates_must_be_a_pair(client):
    invalid = report("lost", "Blue backpack")
    invalid["latitude"] = 37
    assert client.post("/api/items", json=invalid).status_code == 422
    valid = report("lost", "  Blue\u0000 backpack  ")
    response = client.post("/api/items", json=valid)
    assert response.status_code == 200
    assert response.json()["item"]["title"] == "Blue backpack"
    blank = report("lost", "   ")
    assert client.post("/api/items", json=blank).status_code == 422


def test_report_uses_google_maps_coordinates_when_configured(client, monkeypatch):
    class ConfiguredMaps:
        async def geocode(self, location):
            assert location == "Central library"
            return {
                "status": "ok",
                "coordinates": {"latitude": 37.422, "longitude": -122.084},
                "error": None,
            }

    monkeypatch.setattr(main.team, "maps", ConfiguredMaps())
    response = client.post("/api/items", json=report("lost", "Blue backpack"))
    assert response.status_code == 200
    assert response.json()["location_enrichment"]["status"] == "ok"
    item_id = response.json()["item"]["id"]
    with client.app.state.test_session() as db:
        item = db.get(Item, item_id)
        assert item.latitude == 37.422
        assert item.longitude == -122.084
