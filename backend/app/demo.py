import asyncio
import base64
import io
import time
from datetime import datetime, timedelta, timezone
from typing import Any

from PIL import Image, ImageDraw, ImageFont

from .agents import Team

DEMO_PRIVATE_CLUE = "A small silver crescent charm is sewn inside the inner pocket."


def _report_seed(now: datetime) -> tuple[dict[str, Any], dict[str, Any]]:
    lost_time = now - timedelta(minutes=38)
    found_time = now - timedelta(minutes=14)
    lost = {
        "id": "simulated-lost-report",
        "type": "lost",
        "title": "Black commuter backpack",
        "category": "Backpacks",
        "description": "Black canvas backpack with a frayed left shoulder strap and a small red compass patch. Last seen outside the north entrance of the college library.",
        "location": "North entrance, College Library",
        "latitude": 37.42197,
        "longitude": -122.08408,
        "occurred_at": lost_time,
    }
    found = {
        "id": "simulated-found-report",
        "type": "found",
        "title": "Black backpack found near library",
        "category": "Bags",
        "description": "Dark canvas backpack with a worn left strap and a red round patch on the front. Picked up by the library steps shortly after lunch.",
        "location": "College Library front steps",
        "latitude": 37.42305,
        "longitude": -122.08343,
        "occurred_at": found_time,
    }
    return lost, found


def _illustration(view: str) -> bytes:
    image = Image.new("RGB", (640, 420), "#151b27")
    draw = ImageDraw.Draw(image)
    draw.rectangle((0, 0, 640, 235), fill="#202a38")
    draw.rectangle((0, 235, 640, 420), fill="#303744")
    draw.rectangle((60, 35, 205, 190), fill="#283548")
    draw.rectangle((76, 52, 189, 176), fill="#172333")
    draw.rectangle((92, 72, 174, 87), fill="#7793a9")
    draw.text((96, 101), "LIBRARY", fill="#c6d3dd", font=ImageFont.load_default())
    draw.line((0, 236, 640, 236), fill="#89909b", width=5)
    draw.ellipse((140, 342, 520, 397), fill="#222831")

    shift = 0 if view == "lost" else 24
    left, top, right, bottom = 205 + shift, 112, 446 + shift, 358
    draw.rounded_rectangle((left, top, right, bottom), radius=42, fill="#080a0e", outline="#555d66", width=5)
    draw.rounded_rectangle((left + 24, top + 36, right - 24, top + 120), radius=30, fill="#11151b", outline="#343b44", width=4)
    draw.arc((left + 40, top - 48, right - 40, top + 104), 180, 360, fill="#777e86", width=13)
    draw.line((left + 28, top + 142, right - 28, top + 142), fill="#7f8790", width=5)
    draw.line((left + 52, top + 151, left + 52, bottom - 25), fill="#4a515b", width=4)
    draw.line((right - 52, top + 151, right - 52, bottom - 25), fill="#4a515b", width=4)
    draw.rounded_rectangle((left + 52, top + 171, right - 52, bottom - 20), radius=20, fill="#0d1117", outline="#414852", width=3)
    draw.line((left + 107, top + 178, left + 107, bottom - 31), fill="#a5a9ae", width=3)
    draw.ellipse((left + 157, top + 183, left + 198, top + 224), fill="#8f302a", outline="#d28b68", width=3)
    draw.ellipse((left + 170, top + 196, left + 185, top + 211), fill="#d7b76b")
    if view == "lost":
        draw.line((left + 14, top + 104, left + 2, top + 147), fill="#9ea4aa", width=5)
        draw.line((left + 1, top + 148, left + 18, top + 153), fill="#9ea4aa", width=3)
    else:
        draw.line((left + 12, top + 102, left + 4, top + 145), fill="#9ea4aa", width=5)
        draw.line((left + 2, top + 147, left + 21, top + 154), fill="#9ea4aa", width=3)
    draw.rounded_rectangle((18, 376, 310, 402), radius=7, fill="#101620")
    draw.text((29, 383), "SIMULATED DEMO ILLUSTRATION", fill="#c5ceda", font=ImageFont.load_default())
    output = io.BytesIO()
    image.save(output, format="PNG", optimize=True)
    return output.getvalue()


def _json_report(report: dict[str, Any]) -> dict[str, Any]:
    return {**report, "occurred_at": report["occurred_at"].isoformat()}


async def run_guided_demo(team: Team) -> dict[str, Any]:
    started = time.perf_counter()
    now = datetime.now(timezone.utc)
    lost, found = _report_seed(now)
    lost_image, found_image = _illustration("lost"), _illustration("found")

    lost_description, found_description = await asyncio.gather(
        team.description.run(lost["title"], lost["category"], lost["description"]),
        team.description.run(found["title"], found["category"], found["description"]),
    )

    image_started = time.perf_counter()
    lost_visual, found_visual = await asyncio.gather(
        team.image.run(lost_image, "image/png"),
        team.image.run(found_image, "image/png"),
    )
    image_ms = round((time.perf_counter() - image_started) * 1000, 1)

    lost_attributes = {**(lost_description["attributes"] or {}), **(lost_visual["attributes"] or {})}
    found_attributes = {**(found_description["attributes"] or {}), **(found_visual["attributes"] or {})}
    lost_data = {**lost, "attributes": lost_attributes}
    found_data = {**found, "attributes": found_attributes}

    matching_started = time.perf_counter()
    match = team.match.run(
        lost_data,
        found_data,
        lost_description.get("embedding"),
        found_description.get("embedding"),
        lost_visual.get("embedding"),
        found_visual.get("embedding"),
    )
    matching_ms = round((time.perf_counter() - matching_started) * 1000, 1)
    notification_event = team.notify.event("simulated-demo-match", match["score"])
    recovery_preflight = team.recovery.transition("potential", "verification_pending")

    description_status = lost_description["provider_status"]
    found_description_status = found_description["provider_status"]
    visual_available = lost_visual["status"] == "ok" and found_visual["status"] == "ok"
    semantic_available = bool(lost_description.get("embedding") and found_description.get("embedding"))
    gemini_vision_available = (
        lost_visual.get("provider_status", {}).get("gemini_vision") == "ok"
        and found_visual.get("provider_status", {}).get("gemini_vision") == "ok"
    )
    stages = [
        {"name": "Lost + found reports", "status": "simulated", "detail": "Both sample reports were prepared in memory; neither was written to a real account or database."},
        {
            "name": "Gemini description extraction",
            "status": "completed" if description_status["extraction"] == "ok" and found_description_status["extraction"] == "ok" else "unavailable",
            "detail": f"Lost: {description_status['extraction']} · Found: {found_description_status['extraction']}",
        },
        {
            "name": "Sentence Transformer embeddings",
            "status": "completed" if semantic_available else "unavailable",
            "detail": "Semantic vectors generated." if semantic_available else "Semantic provider unavailable; lexical fallback is explicit.",
        },
        {
            "name": "OpenCLIP image intelligence",
            "status": "completed" if visual_available else "unavailable",
            "detail": "Both generated illustrations were analyzed." if visual_available else "No visual similarity was generated because OpenCLIP analysis was unavailable.",
            "elapsed_ms": image_ms,
        },
        {
            "name": "Gemini multimodal image reasoning",
            "status": "completed" if gemini_vision_available else "unavailable",
            "detail": "Gemini returned visible-attribute analysis for both illustrations." if gemini_vision_available else "Gemini image analysis is unavailable; no visual reasoning was fabricated.",
        },
        {
            "name": "Hybrid match detection",
            "status": "completed",
            "detail": f"Compared available signals: {', '.join(match['components']['available_signals'])}.",
            "elapsed_ms": matching_ms,
        },
        {
            "name": "Notification Agent",
            "status": "completed",
            "detail": "A candidate-match event was prepared. There are no real recipients, so no email was attempted.",
        },
        {"name": "Ownership verification", "status": "not_started", "detail": "Private clues remain server-side until a reviewer requests questions."},
        {
            "name": "Recovery Coordination Agent",
            "status": "completed",
            "detail": f"Validated the in-memory next step to {recovery_preflight}; no case was created or recovered.",
        },
        {"name": "Human recovery decision", "status": "not_started", "detail": "No recovery is recorded by the seeded scenario."},
    ]
    return {
        "scenario_id": "college-library-backpack",
        "simulated_data": True,
        "persistent": False,
        "notice": "Sample reports and generated illustrations only. No user report or real recovery is created.",
        "reports": [
            {
                **_json_report(lost),
                "image_data_url": "data:image/png;base64," + base64.b64encode(lost_image).decode("ascii"),
                "image_label": "Generated demo illustration — not a student photo",
                "description_analysis": {
                    "status": lost_description["status"],
                    "attributes": lost_description["attributes"],
                    "provider_status": lost_description["provider_status"],
                },
                "image_analysis": {
                    "status": lost_visual["status"],
                    "attributes": lost_visual["attributes"],
                    "provider_status": lost_visual.get("provider_status", {}),
                    "error": lost_visual.get("error"),
                },
            },
            {
                **_json_report(found),
                "image_data_url": "data:image/png;base64," + base64.b64encode(found_image).decode("ascii"),
                "image_label": "Generated demo illustration — not a student photo",
                "description_analysis": {
                    "status": found_description["status"],
                    "attributes": found_description["attributes"],
                    "provider_status": found_description["provider_status"],
                },
                "image_analysis": {
                    "status": found_visual["status"],
                    "attributes": found_visual["attributes"],
                    "provider_status": found_visual.get("provider_status", {}),
                    "error": found_visual.get("error"),
                },
            },
        ],
        "match": {
            "score": match["score"],
            "reasons": match["reasons"],
            "components": match["components"],
            "conflicting_attributes": match["conflicting_attributes"],
            "confidence_level": match["confidence_level"],
            "confidence_label": "qualitative ranking label, not a probability",
            "verification_status": "not_started",
        },
        "notification_event": {**notification_event, "delivery_attempted": False},
        "recovery_preflight": {
            "next_state": recovery_preflight,
            "human_review_required": True,
            "persistent": False,
        },
        "stages": stages,
        "elapsed_ms": round((time.perf_counter() - started) * 1000, 1),
    }
