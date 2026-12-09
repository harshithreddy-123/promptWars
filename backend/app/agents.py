import asyncio
import importlib.util
import json
import logging
import re
import smtplib
import threading
from email.message import EmailMessage
from io import BytesIO
from colorsys import rgb_to_hsv
from datetime import datetime, timezone
from math import asin, cos, radians, sin, sqrt
from typing import Any

from .config import (
    KEY,
    LOCATION_RADIUS_KM,
    MATCH_WEIGHTS,
    MODEL,
    OPENCLIP_MODEL,
    OPENCLIP_PRETRAINED,
    SMTP_FROM,
    SMTP_HOST,
    SMTP_PASSWORD,
    SMTP_PORT,
    SMTP_USERNAME,
    SENTENCE_TRANSFORMER_MODEL,
)
from .maps import GoogleMapsAgent

logger = logging.getLogger(__name__)


def cosine(a: list[float] | None, b: list[float] | None) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    norm_a = sum(x * x for x in a) ** 0.5
    norm_b = sum(y * y for y in b) ** 0.5
    return dot / (norm_a * norm_b) if norm_a and norm_b else 0.0


def json_object(text: str | None) -> dict[str, Any]:
    if not text:
        return {}
    text = text.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    try:
        value = json.loads(text)
        return value if isinstance(value, dict) else {}
    except json.JSONDecodeError:
        return {}


class GeminiAgent:
    def __init__(self) -> None:
        self.enabled = bool(KEY)

    @staticmethod
    def _model() -> Any:
        import google.generativeai as genai

        genai.configure(api_key=KEY)
        return genai.GenerativeModel(MODEL)

    async def ask(self, prompt: str) -> dict[str, Any]:
        if not self.enabled:
            return {"status": "unavailable", "text": None, "error": "GEMINI_API_KEY is not configured"}
        try:
            response = await self._model().generate_content_async(prompt)
            return {"status": "ok", "text": (response.text or "").strip(), "error": None}
        except Exception:
            logger.exception("Gemini text generation failed")
            return {"status": "error", "text": None, "error": "Gemini request failed"}

    async def analyze_image(self, prompt: str, data: bytes) -> dict[str, Any]:
        if not self.enabled:
            return {"status": "unavailable", "text": None, "error": "GEMINI_API_KEY is not configured"}
        try:
            from PIL import Image

            with Image.open(BytesIO(data)) as source:
                image = source.convert("RGB")
            try:
                response = await self._model().generate_content_async([prompt, image])
                return {"status": "ok", "text": (response.text or "").strip(), "error": None}
            finally:
                image.close()
        except Exception:
            logger.exception("Gemini image analysis failed")
            return {"status": "error", "text": None, "error": "Gemini image analysis failed"}


class ImageIntelligenceAgent:
    def __init__(self, vision: GeminiAgent | None = None) -> None:
        self.vision = vision
        self._model = None
        self._preprocess = None
        self._tokenizer = None
        self._load_lock = threading.Lock()

    def _load(self) -> None:
        if self._model is not None:
            return
        with self._load_lock:
            if self._model is not None:
                return
            import open_clip
            import torch

            model, _, preprocess = open_clip.create_model_and_transforms(
                OPENCLIP_MODEL, pretrained=OPENCLIP_PRETRAINED
            )
            model.eval()
            self._model = model
            self._preprocess = preprocess
            self._tokenizer = open_clip.get_tokenizer(OPENCLIP_MODEL)
            self._torch = torch

    def _infer(self, image: Any) -> tuple[list[float], list[tuple[str, float]]]:
        self._load()
        tensor = self._preprocess(image).unsqueeze(0)
        with self._torch.inference_mode():
            embedding = self._model.encode_image(tensor)
            embedding = embedding / embedding.norm(dim=-1, keepdim=True)
            vector = embedding[0].cpu().tolist()
        if len(vector) != 512:
            raise ValueError(f"OpenCLIP model must return 512 dimensions, got {len(vector)}")

        labels = [
            "a bag", "a backpack", "a phone", "a laptop", "keys", "wallet",
            "passport", "eyeglasses", "headphones", "watch", "jacket",
            "bottle", "umbrella", "book", "camera", "bike", "card",
        ]
        text_tokens = self._tokenizer(labels)
        with self._torch.inference_mode():
            text_features = self._model.encode_text(text_tokens)
            text_features = text_features / text_features.norm(dim=-1, keepdim=True)
            similarities = (embedding @ text_features.T)[0]
        scores = similarities.cpu().tolist()
        ranked = sorted(zip(labels, scores), key=lambda pair: pair[1], reverse=True)[:5]
        return vector, ranked

    async def run(self, data: bytes, mime: str) -> dict[str, Any]:
        try:
            from PIL import Image

            stream = BytesIO(data)
            source = Image.open(stream)
            expected_formats = {
                "image/jpeg": "JPEG",
                "image/png": "PNG",
                "image/webp": "WEBP",
            }
            if source.format != expected_formats.get(mime):
                return {"status": "invalid_image", "embedding": None, "attributes": {}, "error": "Image bytes do not match the declared content type"}
            if source.width * source.height > 20_000_000:
                return {"status": "invalid_image", "embedding": None, "attributes": {}, "error": "Image dimensions exceed the supported limit"}
            source.verify()
            stream.seek(0)
            with Image.open(stream) as decoded:
                image = decoded.convert("RGB")
        except Exception:
            return {"status": "invalid_image", "embedding": None, "attributes": {}, "error": "Invalid image data"}

        try:
            vector, ranked = await asyncio.to_thread(self._infer, image)
            quantized = image.resize((32, 32)).quantize(colors=5)
            dominant_index = max(quantized.getcolors(32 * 32), key=lambda entry: entry[0])[1]
            palette = quantized.getpalette()
            red, green, blue = palette[dominant_index * 3:dominant_index * 3 + 3]
            hue, saturation, value = rgb_to_hsv(red / 255, green / 255, blue / 255)
            if value < 0.18:
                color = "black"
            elif saturation < 0.12:
                color = "white" if value > 0.85 else "gray"
            else:
                color = (
                    "red" if hue < 0.04 or hue >= 0.96 else
                    "orange" if hue < 0.12 else
                    "yellow" if hue < 0.18 else
                    "green" if hue < 0.43 else
                    "blue" if hue < 0.72 else
                    "purple" if hue < 0.84 else
                    "pink"
                )
            width, height = image.size
            shape = "square" if abs(width - height) <= 0.15 * max(width, height) else ("tall" if height > width else "wide")
            attributes = {
                "objects": [{"label": label, "similarity": round(score, 4)} for label, score in ranked],
                "dominant_color": {"label": color, "rgb": [red, green, blue]},
                "shape": shape,
                "mime": mime,
            }
            vision_status = "not_configured"
            vision_error = None
            if self.vision is not None:
                prompt = (
                    "Analyze only visible properties of this lost-and-found item. Do not infer identity, "
                    "ownership, location, or hidden contents. Return strict JSON with keys: colors "
                    "(array of short strings), material (string or null), shape (string or null), "
                    "distinguishing_features (array of short strings). Do not include guesses as facts."
                )
                vision_result = await self.vision.analyze_image(prompt, data)
                vision_status = vision_result["status"]
                vision_error = vision_result.get("error")
                if vision_status == "ok":
                    visible = json_object(vision_result.get("text"))
                    valid = (
                        isinstance(visible.get("colors"), list)
                        and len(visible["colors"]) <= 8
                        and all(isinstance(value, str) and len(value) <= 80 for value in visible["colors"])
                        and (
                            visible.get("material") is None
                            or isinstance(visible.get("material"), str) and len(visible["material"]) <= 80
                        )
                        and (
                            visible.get("shape") is None
                            or isinstance(visible.get("shape"), str) and len(visible["shape"]) <= 80
                        )
                        and isinstance(visible.get("distinguishing_features"), list)
                        and len(visible["distinguishing_features"]) <= 10
                        and all(
                            isinstance(value, str) and len(value) <= 120
                            for value in visible["distinguishing_features"]
                        )
                    )
                    if valid:
                        if visible["colors"]:
                            attributes["colors"] = visible["colors"]
                        if visible.get("material"):
                            attributes["material"] = visible["material"]
                        if visible.get("shape"):
                            attributes["shape"] = visible["shape"]
                        if visible["distinguishing_features"]:
                            attributes["distinguishing_features"] = visible["distinguishing_features"]
                    else:
                        vision_status = "invalid_response"
                        vision_error = "Gemini returned invalid visual attributes"
            attributes["provider_status"] = {"openclip": "ok", "gemini_vision": vision_status}
            return {
                "status": "ok",
                "embedding": vector,
                "attributes": attributes,
                "provider_status": attributes["provider_status"],
                "error": vision_error,
            }
        except Exception:
            logger.exception("OpenCLIP image analysis failed")
            return {"status": "error", "embedding": None, "attributes": {}, "error": "OpenCLIP analysis failed"}

    @property
    def available(self) -> bool:
        return importlib.util.find_spec("open_clip") is not None and importlib.util.find_spec("torch") is not None


class DescriptionIntelligenceAgent:
    def __init__(self, llm: GeminiAgent, semantic: "SentenceTransformerAgent") -> None:
        self.llm = llm
        self.semantic = semantic

    async def run(self, title: str, category: str, description: str) -> dict[str, Any]:
        prompt = (
            "Extract lost/found item attributes. Return strict JSON with keys: "
            "normalized_description, category, brand, colors, material, shape, "
            "distinguishing_features. Do not infer ownership.\n"
            f"Title: {title}\nCategory: {category}\nDescription: {description}"
        )
        extraction = await self.llm.ask(prompt)
        attributes = json_object(extraction["text"]) if extraction["status"] == "ok" else {}
        extraction_status = extraction["status"]
        if extraction_status == "ok":
            required_strings = ("normalized_description", "category", "material", "shape")
            valid = (
                all(isinstance(attributes.get(key), str) and len(attributes[key]) <= 200 for key in required_strings)
                and (
                    attributes.get("brand") is None
                    or isinstance(attributes.get("brand"), str) and len(attributes["brand"]) <= 100
                )
                and isinstance(attributes.get("colors"), list)
                and len(attributes["colors"]) <= 10
                and all(isinstance(value, str) and len(value) <= 80 for value in attributes["colors"])
                and isinstance(attributes.get("distinguishing_features"), list)
                and len(attributes["distinguishing_features"]) <= 10
                and all(isinstance(value, str) and len(value) <= 120 for value in attributes["distinguishing_features"])
            )
            if not valid:
                attributes = {}
                extraction_status = "invalid_response"
        text = " ".join(x for x in [title, category, description] if x)
        embedding = await self.semantic.embed(text)
        return {
            "status": "ok" if extraction_status == "ok" and embedding["status"] == "ok" else "partial",
            "attributes": attributes,
            "embedding": embedding.get("embedding"),
            "provider_status": {"extraction": extraction_status, "embedding": embedding["status"]},
            "error": extraction.get("error") or embedding.get("error"),
        }


class SentenceTransformerAgent:
    def __init__(self) -> None:
        self._model = None
        self._lock = threading.Lock()

    def _load(self) -> None:
        if self._model is not None:
            return
        with self._lock:
            if self._model is not None:
                return
            from sentence_transformers import SentenceTransformer

            model = SentenceTransformer(SENTENCE_TRANSFORMER_MODEL)
            dimensions = model.get_sentence_embedding_dimension()
            if dimensions != 384:
                raise ValueError(f"Sentence Transformer must return 384 dimensions, got {dimensions}")
            self._model = model

    def _encode(self, text: str) -> list[float]:
        self._load()
        vector = self._model.encode(text, normalize_embeddings=True)
        return vector.tolist()

    async def embed(self, text: str) -> dict[str, Any]:
        try:
            vector = await asyncio.to_thread(self._encode, text)
            return {"status": "ok", "embedding": vector, "error": None}
        except Exception:
            logger.exception("Sentence Transformer embedding failed")
            return {"status": "error", "embedding": None, "error": "Sentence Transformer is unavailable"}

    @property
    def available(self) -> bool:
        return importlib.util.find_spec("sentence_transformers") is not None


class MatchDetectionAgent:
    attribute_fields = ("brand", "material", "shape", "colors", "dominant_color", "objects", "distinguishing_features")
    category_groups = (
        {"bag", "bags", "backpack", "backpacks", "purse", "purses"},
        {"phone", "phones", "mobile", "mobiles", "smartphone", "smartphones"},
        {"laptop", "laptops", "computer", "computers"},
        {"wallet", "wallets", "purse", "purses"},
        {"keys", "key", "keychain", "keychains"},
    )

    def __init__(self, weights: dict[str, float] | None = None, location_radius_km: float | None = None):
        self.weights = weights or MATCH_WEIGHTS
        self.location_radius_km = location_radius_km or LOCATION_RADIUS_KM

    @staticmethod
    def _normal(value: Any) -> set[str]:
        if isinstance(value, (list, tuple, set)):
            text = " ".join(str(part) for part in value)
        else:
            text = str(value or "")
        return set(re.findall(r"\w+", text.lower()))

    @classmethod
    def _attribute_similarity(cls, lost: dict[str, Any], found: dict[str, Any]) -> tuple[float | None, list[str]]:
        shared = 0
        matched = 0
        conflicts = []
        lost_attributes = lost.get("attributes") or {}
        found_attributes = found.get("attributes") or {}
        for field in cls.attribute_fields:
            a = cls._normal(lost_attributes.get(field))
            b = cls._normal(found_attributes.get(field))
            if not a or not b:
                continue
            shared += 1
            overlap = a & b
            if overlap:
                matched += len(overlap) / max(len(a), len(b))
            else:
                conflicts.append(f"{field}: {', '.join(sorted(a))} conflicts with {', '.join(sorted(b))}")
        return (matched / shared if shared else None), conflicts

    @classmethod
    def _category_similarity(cls, a: str, b: str) -> float:
        left, right = cls._normal(a), cls._normal(b)
        if left & right:
            return 1.0
        for group in cls.category_groups:
            if left & group and right & group:
                return 0.8
        return 0.0

    @staticmethod
    def _time_hours(a: datetime, b: datetime) -> float:
        if a.tzinfo is None:
            a = a.replace(tzinfo=timezone.utc)
        if b.tzinfo is None:
            b = b.replace(tzinfo=timezone.utc)
        return abs((a - b).total_seconds()) / 3600

    def _location_similarity(self, lost: dict[str, Any], found: dict[str, Any]) -> tuple[float | None, float | None]:
        coords = (lost.get("latitude"), lost.get("longitude"), found.get("latitude"), found.get("longitude"))
        if all(value is not None for value in coords):
            lat1, lon1, lat2, lon2 = map(float, coords)
            delta_lat, delta_lon = radians(lat2 - lat1), radians(lon2 - lon1)
            haversine = sin(delta_lat / 2) ** 2 + cos(radians(lat1)) * cos(radians(lat2)) * sin(delta_lon / 2) ** 2
            distance_km = 6371.0 * 2 * asin(sqrt(min(1.0, haversine)))
            return max(0.0, 1.0 - distance_km / self.location_radius_km), distance_km
        left = self._normal(lost.get("location"))
        right = self._normal(found.get("location"))
        similarity = len(left & right) / max(1, len(left | right))
        return similarity, None

    def run(
        self,
        lost: dict[str, Any],
        found: dict[str, Any],
        lost_text_embedding: list[float] | None = None,
        found_text_embedding: list[float] | None = None,
        lost_visual_embedding: list[float] | None = None,
        found_visual_embedding: list[float] | None = None,
    ) -> dict[str, Any]:
        lost_text = " ".join([lost["title"], lost["description"]]).lower()
        found_text = " ".join([found["title"], found["description"]]).lower()
        lexical = len(self._normal(lost_text) & self._normal(found_text)) / max(
            1, len(self._normal(lost_text) | self._normal(found_text))
        )
        semantic = cosine(lost_text_embedding, found_text_embedding) if lost_text_embedding and found_text_embedding else None
        if semantic is not None:
            semantic = max(0.0, min(1.0, semantic))
        attribute_similarity, conflicts = self._attribute_similarity(lost, found)
        description_similarity = semantic if semantic is not None else lexical
        if semantic is not None and attribute_similarity is not None:
            description_similarity = 0.75 * semantic + 0.25 * attribute_similarity
        visual = cosine(lost_visual_embedding, found_visual_embedding) if lost_visual_embedding and found_visual_embedding else None
        if visual is not None:
            visual = max(0.0, min(1.0, visual))
        location, distance_km = self._location_similarity(lost, found)
        hours = self._time_hours(lost["occurred_at"], found["occurred_at"])
        time_similarity = max(0.0, 1.0 - hours / (24 * 14))
        category = self._category_similarity(lost["category"], found["category"])

        signals = {
            "visual": visual,
            "description": description_similarity,
            "location": location,
            "time": time_similarity,
            "category": category,
        }
        available_weights = {key: self.weights[key] for key, value in signals.items() if value is not None}
        weight_total = sum(available_weights.values())
        score = round(100 * sum(signals[key] * weight for key, weight in available_weights.items()) / weight_total, 1)
        reasons = []
        if description_similarity >= 0.45:
            reasons.append("Descriptions are semantically similar" if semantic is not None else "Descriptions share lexical terms (semantic model unavailable)")
        if visual is not None and visual >= 0.70:
            reasons.append("OpenCLIP image embeddings are similar")
        if distance_km is not None:
            reasons.append(f"Reports are approximately {distance_km:.1f} km apart")
        elif location is not None and location >= 0.4:
            reasons.append("Location descriptions overlap")
        if time_similarity >= 0.5:
            reasons.append("Report times are reasonably close")
        if category >= 0.8:
            reasons.append("Categories match or are compatible")
        if attribute_similarity is not None and attribute_similarity >= 0.5:
            reasons.append("Distinguishing attributes agree")
        if attribute_similarity == 0:
            reasons.append("Reported distinguishing attributes conflict")

        components = {
            "visual": round(visual, 4) if visual is not None else None,
            "description": round(description_similarity, 4),
            "semantic_description": round(semantic, 4) if semantic is not None else None,
            "lexical_description": round(lexical, 4) if semantic is None else None,
            "distinguishing_attributes": round(attribute_similarity, 4) if attribute_similarity is not None else None,
            "location": round(location, 4) if location is not None else None,
            "distance_km": round(distance_km, 3) if distance_km is not None else None,
            "time": round(time_similarity, 4),
            "category": round(category, 4),
            "weights_used": {key: round(value / weight_total, 4) for key, value in available_weights.items()},
            "available_signals": [key for key, value in signals.items() if value is not None],
        }
        evidence = len(components["available_signals"])
        confidence = "high" if score >= 80 and evidence >= 4 else "medium" if score >= 55 and evidence >= 3 else "low"
        if semantic is None and confidence == "high":
            confidence = "medium"
        return {
            "score": score,
            "reasons": reasons,
            "components": components,
            "conflicting_attributes": conflicts,
            "confidence_level": confidence,
            "verification_status": "not_started",
            "ambiguous": False,
        }

    @staticmethod
    def mark_ambiguous(candidates: list[dict[str, Any]], margin: float = 5.0) -> None:
        ranked = sorted(candidates, key=lambda candidate: candidate["score"], reverse=True)
        if len(ranked) < 2:
            return
        top_score = ranked[0]["score"]
        for candidate in ranked:
            if top_score - candidate["score"] <= margin:
                candidate["ambiguous"] = True
                candidate["confidence_level"] = "ambiguous"


class OwnershipVerificationAgent:
    def __init__(self, llm: GeminiAgent) -> None:
        self.llm = llm

    async def generate(self, private_clues: list[str]) -> dict[str, Any]:
        prompt = (
            "Create exactly 3 non-leading owner-verification questions using only these private clues. "
            "Do not reveal answers or ask for sensitive identifiers. Return strict JSON "
            'with key "questions" as a string array.\n'
            f"Private clues: {json.dumps(private_clues)}"
        )
        result = await self.llm.ask(prompt)
        if result["status"] != "ok":
            return {"status": result["status"], "questions": [], "error": result["error"]}
        questions = json_object(result["text"]).get("questions")
        if not isinstance(questions, list) or len(questions) < 3 or not all(isinstance(q, str) for q in questions):
            return {"status": "error", "questions": [], "error": "Gemini returned invalid verification questions"}
        return {"status": "ok", "questions": questions[:3], "error": None}

    async def evaluate(self, private_clues: list[str], answers: list[str]) -> dict[str, Any]:
        prompt = (
            "Evaluate owner answers against private clues. Never approve ownership automatically. "
            "Detect contradictions, copying, vagueness, and suspicious similarity. "
            'Return strict JSON with keys: "evidence", "contradictions", "suspicious", '
            '"evidence_strength", "human_review_required", "recommendation". '
            '"evidence_strength" must be low, medium, or high. '
            "Recommendation must be one of: insufficient, inconclusive, strong_for_human_review.\n"
            f"Private clues: {json.dumps(private_clues)}\nAnswers: {json.dumps(answers)}"
        )
        result = await self.llm.ask(prompt)
        if result["status"] != "ok":
            return {"status": result["status"], "evaluation": {}, "error": result["error"]}
        evaluation = json_object(result["text"])
        valid = (
            isinstance(evaluation.get("evidence"), list)
            and all(isinstance(value, str) for value in evaluation["evidence"])
            and isinstance(evaluation.get("contradictions"), list)
            and all(isinstance(value, str) for value in evaluation["contradictions"])
            and isinstance(evaluation.get("suspicious"), bool)
            and isinstance(evaluation.get("human_review_required"), bool)
            and evaluation.get("evidence_strength") in {"low", "medium", "high"}
            and evaluation.get("recommendation") in {"insufficient", "inconclusive", "strong_for_human_review"}
        )
        if not valid:
            return {"status": "error", "evaluation": {}, "error": "Gemini returned invalid verification evaluation"}
        evaluation["human_review_required"] = True
        return {"status": "ok", "evaluation": evaluation, "error": None}


class NotificationAgent:
    async def deliver(self, recipient: str, subject: str, body: str) -> dict[str, Any]:
        if not SMTP_HOST or not SMTP_FROM:
            return {"status": "not_configured", "error": "SMTP settings are not configured"}
        return await asyncio.to_thread(self._deliver_sync, recipient, subject, body)

    @staticmethod
    def _deliver_sync(recipient: str, subject: str, body: str) -> dict[str, Any]:
        message = EmailMessage()
        message["From"] = SMTP_FROM
        message["To"] = recipient
        message["Subject"] = subject
        message.set_content(body)
        try:
            with smtplib.SMTP(SMTP_HOST, SMTP_PORT, timeout=15) as smtp:
                if SMTP_USERNAME:
                    smtp.starttls()
                    smtp.login(SMTP_USERNAME, SMTP_PASSWORD)
                smtp.send_message(message)
            return {"status": "sent", "error": None}
        except Exception:
            logger.exception("Notification delivery failed")
            return {"status": "failed", "error": "SMTP delivery failed"}

    @property
    def available(self) -> bool:
        return bool(SMTP_HOST and SMTP_FROM)

    def event(self, match_id: str, score: float) -> dict[str, Any]:
        return {"event": "potential_match", "match_id": match_id, "score": score}


class RecoveryCoordinationAgent:
    graph = {
        "potential": {"verification_pending", "rejected"},
        "verification_pending": {"verified_pending_handover", "rejected"},
        "verified_pending_handover": {"recovered", "rejected"},
        "recovered": set(),
        "rejected": set(),
    }

    def transition(self, current: str, target: str) -> str:
        if target not in self.graph.get(current, set()):
            raise ValueError("Invalid state transition")
        return target


class Team:
    def __init__(self) -> None:
        self.llm = GeminiAgent()
        self.image = ImageIntelligenceAgent(self.llm)
        self.semantic = SentenceTransformerAgent()
        self.description = DescriptionIntelligenceAgent(self.llm, self.semantic)
        self.match = MatchDetectionAgent()
        self.verify = OwnershipVerificationAgent(self.llm)
        self.notify = NotificationAgent()
        self.recovery = RecoveryCoordinationAgent()
        self.maps = GoogleMapsAgent()

    @property
    def mode(self) -> str:
        if self.llm.enabled:
            return "gemini_key_configured"
        return "provider_not_configured"
