import asyncio
import io
import json
from datetime import datetime, timezone
from types import SimpleNamespace

from PIL import Image

from app import agents
from app.agents import (
    DescriptionIntelligenceAgent,
    GeminiAgent,
    ImageIntelligenceAgent,
    MatchDetectionAgent,
    NotificationAgent,
    OwnershipVerificationAgent,
    RecoveryCoordinationAgent,
    SentenceTransformerAgent,
    Team,
)


class FakeGemini:
    enabled = True

    def __init__(self):
        self.prompts = []

    async def ask(self, prompt):
        self.prompts.append(prompt)
        if "verification questions" in prompt:
            text = json.dumps({"questions": ["What mark is on it?", "What is inside?", "What color is its strap?"]})
        elif "Evaluate owner answers" in prompt:
            text = json.dumps({
                "evidence": ["Answer aligns with one clue"],
                "contradictions": [],
                "suspicious": False,
                "evidence_strength": "medium",
                "human_review_required": False,
                "recommendation": "strong_for_human_review",
            })
        else:
            text = json.dumps({
                "normalized_description": "blue canvas backpack",
                "category": "bag",
                "brand": None,
                "colors": ["blue"],
                "material": "canvas",
                "shape": "backpack",
                "distinguishing_features": ["silver zipper"],
            })
        return {"status": "ok", "text": text, "error": None}

    async def embed(self, text):
        return {"status": "ok", "embedding": [1.0, 0.0], "error": None}

    async def analyze_image(self, prompt, data):
        return {
            "status": "ok",
            "text": json.dumps({
                "colors": ["blue"],
                "material": "canvas",
                "shape": "backpack",
                "distinguishing_features": ["silver zipper"],
            }),
            "error": None,
        }


class FakeSemantic:
    async def embed(self, text):
        return {"status": "ok", "embedding": [1.0, 0.0] + [0.0] * 382, "error": None}


def image_bytes(color=(20, 90, 220), size=(100, 70)):
    file = io.BytesIO()
    Image.new("RGB", size, color).save(file, format="PNG")
    return file.getvalue()


def test_gemini_agent_reports_missing_configuration(monkeypatch):
    agent = GeminiAgent()
    monkeypatch.setattr(agent, "enabled", False)
    result = asyncio.run(agent.ask("extract attributes"))
    assert result["status"] == "unavailable"
    assert result["text"] is None


def test_gemini_agent_sends_decoded_image_to_multimodal_model(monkeypatch):
    class FakeModel:
        async def generate_content_async(self, content):
            assert content[0] == "Inspect the backpack"
            assert content[1].size == (100, 70)
            return SimpleNamespace(text='{"colors":["blue"]}')

    agent = GeminiAgent()
    monkeypatch.setattr(agent, "enabled", True)
    monkeypatch.setattr(agent, "_model", lambda: FakeModel())

    result = asyncio.run(agent.analyze_image("Inspect the backpack", image_bytes()))

    assert result == {"status": "ok", "text": '{"colors":["blue"]}', "error": None}


def test_image_agent_uses_visual_encoder_and_pixel_attributes():
    agent = ImageIntelligenceAgent()
    agent._infer = lambda image: ([0.8, 0.6], [("a backpack", 0.82), ("a bag", 0.11)])
    result = asyncio.run(agent.run(image_bytes(), "image/png"))
    assert result["status"] == "ok"
    assert result["embedding"] == [0.8, 0.6]
    assert result["attributes"]["objects"][0]["label"] == "a backpack"
    assert result["attributes"]["objects"][0]["similarity"] == 0.82
    assert result["attributes"]["dominant_color"]["label"] == "blue"
    assert result["attributes"]["shape"] == "wide"


def test_image_agent_uses_gemini_multimodal_attributes():
    agent = ImageIntelligenceAgent(FakeGemini())
    agent._infer = lambda image: ([0.8, 0.6], [("a backpack", 0.82)])
    result = asyncio.run(agent.run(image_bytes(), "image/png"))
    assert result["provider_status"] == {"openclip": "ok", "gemini_vision": "ok"}
    assert result["attributes"]["colors"] == ["blue"]
    assert result["attributes"]["material"] == "canvas"
    assert result["attributes"]["distinguishing_features"] == ["silver zipper"]


def test_image_agent_rejects_invalid_image():
    result = asyncio.run(ImageIntelligenceAgent().run(b"not an image", "image/png"))
    assert result["status"] == "invalid_image"
    assert "Invalid image" in result["error"]


def test_description_agent_extracts_attributes_and_embedding():
    result = asyncio.run(
        DescriptionIntelligenceAgent(FakeGemini(), FakeSemantic()).run(
            "Backpack", "Bags", "Blue canvas bag with silver zipper"
        )
    )
    assert result["status"] == "ok"
    assert result["attributes"]["material"] == "canvas"
    assert len(result["embedding"]) == 384
    assert result["provider_status"] == {"extraction": "ok", "embedding": "ok"}


def test_description_agent_rejects_unstructured_provider_output():
    llm = FakeGemini()

    async def invalid_response(prompt):
        return {"status": "ok", "text": "not structured data", "error": None}

    llm.ask = invalid_response
    result = asyncio.run(DescriptionIntelligenceAgent(llm, FakeSemantic()).run("Bag", "Bags", "Blue bag"))
    assert result["status"] == "partial"
    assert result["attributes"] == {}
    assert result["provider_status"]["extraction"] == "invalid_response"


def test_sentence_transformer_agent_returns_explicit_embedding():
    agent = SentenceTransformerAgent()
    agent._encode = lambda text: [0.5] + [0.0] * 383
    result = asyncio.run(agent.embed("blue canvas backpack"))
    assert result["status"] == "ok"
    assert result["embedding"][0] == 0.5


def test_match_agent_uses_embeddings_and_explainable_components():
    now = datetime.now(timezone.utc)
    lost = {
        "title": "blue bag", "description": "canvas backpack", "category": "bags",
        "location": "library", "occurred_at": now,
    }
    found = {**lost, "title": "blue backpack", "location": "library"}
    result = MatchDetectionAgent().run(
        lost, found, [1.0, 0.0], [1.0, 0.0], [1.0, 0.0], [1.0, 0.0]
    )
    assert result["score"] == 100.0
    reasons = result["reasons"]
    components = result["components"]
    assert components["description"] == 1.0 and components["visual"] == 1.0
    assert "OpenCLIP image embeddings are similar" in reasons


def test_match_agent_renormalizes_when_image_is_missing():
    now = datetime.now(timezone.utc)
    item = {
        "title": "blue bag", "description": "blue backpack", "category": "bags",
        "location": "library", "occurred_at": now,
    }
    result = MatchDetectionAgent().run(item, item, [1.0, 0.0], [1.0, 0.0])
    assert result["components"]["visual"] is None
    assert result["components"]["weights_used"]["description"] > 0.30


def test_match_agent_compares_coordinates_and_distinguishing_attributes():
    now = datetime.now(timezone.utc)
    lost = {
        "title": "watch", "description": "silver wrist watch", "category": "Accessories",
        "location": "campus", "latitude": 12.9716, "longitude": 77.5946, "occurred_at": now,
        "attributes": {"brand": "Acme", "colors": ["silver"]},
    }
    found = {
        **lost, "latitude": 13.0827, "longitude": 80.2707,
        "attributes": {"brand": "Other", "colors": ["gold"]},
    }
    result = MatchDetectionAgent().run(lost, found)
    assert result["components"]["distance_km"] > 100
    assert result["conflicting_attributes"]


def test_ambiguous_candidates_are_marked_not_misrepresented():
    candidates = [
        {"score": 81.0, "confidence_level": "high", "ambiguous": False},
        {"score": 78.5, "confidence_level": "medium", "ambiguous": False},
        {"score": 50.0, "confidence_level": "low", "ambiguous": False},
    ]
    MatchDetectionAgent.mark_ambiguous(candidates, 5)
    assert candidates[0]["confidence_level"] == "ambiguous"
    assert candidates[1]["ambiguous"] is True
    assert candidates[2]["ambiguous"] is False


def test_ownership_agent_generates_and_evaluates_but_requires_human_review():
    agent = OwnershipVerificationAgent(FakeGemini())
    questions = asyncio.run(agent.generate(["silver zipper", "blue keychain"]))
    evaluation = asyncio.run(agent.evaluate(["silver zipper"], ["silver zipper"]))
    assert len(questions["questions"]) == 3
    assert evaluation["evaluation"]["human_review_required"] is True
    assert evaluation["evaluation"]["evidence_strength"] == "medium"
    assert evaluation["evaluation"]["recommendation"] == "strong_for_human_review"


def test_ownership_agent_rejects_unstructured_evaluation():
    llm = FakeGemini()

    async def invalid_response(prompt):
        return {"status": "ok", "text": '{"ownership_approved": true}', "error": None}

    llm.ask = invalid_response
    result = asyncio.run(OwnershipVerificationAgent(llm).evaluate(["private mark"], ["guess"]))
    assert result["status"] == "error"
    assert result["evaluation"] == {}


def test_notification_agent_reports_unconfigured_delivery(monkeypatch):
    monkeypatch.setattr(agents, "SMTP_HOST", "")
    monkeypatch.setattr(agents, "SMTP_FROM", "")
    result = asyncio.run(NotificationAgent().deliver("user@example.test", "Match", "Review"))
    assert result["status"] == "not_configured"
    assert result["error"]


def test_notification_agent_tracks_configured_delivery(monkeypatch):
    monkeypatch.setattr(agents, "SMTP_HOST", "smtp.example.test")
    monkeypatch.setattr(agents, "SMTP_FROM", "noreply@example.test")
    monkeypatch.setattr(
        NotificationAgent,
        "_deliver_sync",
        staticmethod(lambda recipient, subject, body: {"status": "sent", "error": None}),
    )
    result = asyncio.run(NotificationAgent().deliver("user@example.test", "Match", "Review"))
    assert result["status"] == "sent"


def test_recovery_agent_requires_valid_transitions():
    agent = RecoveryCoordinationAgent()
    assert agent.transition("potential", "verification_pending") == "verification_pending"
    try:
        agent.transition("potential", "recovered")
    except ValueError as exc:
        assert "Invalid state transition" in str(exc)
    else:
        raise AssertionError("Invalid transition unexpectedly succeeded")


def test_all_agents_work_together_without_automatic_ownership_approval():
    team = Team()
    fake_gemini = FakeGemini()
    team.llm = fake_gemini
    team.semantic = FakeSemantic()
    team.image.vision = fake_gemini
    team.description = DescriptionIntelligenceAgent(fake_gemini, team.semantic)
    team.verify = OwnershipVerificationAgent(fake_gemini)
    team.image._infer = lambda image: ([1.0, 0.0], [("a backpack", 0.91)])
    team.notify.deliver = lambda *args: asyncio.sleep(
        0, result={"status": "sent", "error": None}
    )
    timestamp = datetime.now(timezone.utc)

    async def workflow():
        lost_desc = await team.description.run("Blue bag", "Bags", "Canvas with silver zipper")
        found_desc = await team.description.run("Backpack", "Bags", "Blue canvas near library")
        image_result = await team.image.run(image_bytes(), "image/png")
        lost = {
            "title": "Blue bag", "description": "Canvas with silver zipper",
            "category": "Bags", "location": "library", "occurred_at": timestamp,
        }
        found = {
            "title": "Backpack", "description": "Blue canvas near library",
            "category": "Bags", "location": "library", "occurred_at": timestamp,
        }
        match = team.match.run(
            lost, found,
            lost_desc["embedding"], found_desc["embedding"],
            image_result["embedding"], image_result["embedding"],
        )
        questions = await team.verify.generate(["silver zipper"])
        evaluation = await team.verify.evaluate(["silver zipper"], ["silver zipper"])
        notification = await team.notify.deliver("user@example.test", "Match", "Review")
        next_status = team.recovery.transition("potential", "verification_pending")
        return match, questions, evaluation, notification, next_status

    match, questions, evaluation, notification, next_status = asyncio.run(workflow())
    assert match["score"] > 0 and match["reasons"]
    assert questions["status"] == "ok"
    assert evaluation["evaluation"]["human_review_required"] is True
    assert notification["status"] == "sent"
    assert next_status == "verification_pending"
    assert evaluation["evaluation"].get("ownership_approved") is not True
