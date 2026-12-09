from datetime import datetime
from typing import Any

from .agents import MatchDetectionAgent


def evaluate_dataset(
    agent: MatchDetectionAgent,
    cases: list[dict[str, Any]],
    threshold: float = 60.0,
) -> dict[str, Any]:
    evaluated = []
    for case in cases:
        lost = dict(case["lost"])
        found = dict(case["found"])
        lost["occurred_at"] = datetime.fromisoformat(lost["occurred_at"])
        found["occurred_at"] = datetime.fromisoformat(found["occurred_at"])
        result = agent.run(
            lost,
            found,
            case.get("lost_text_embedding"),
            case.get("found_text_embedding"),
            case.get("lost_visual_embedding"),
            case.get("found_visual_embedding"),
        )
        evaluated.append({"id": case["id"], "group": case.get("group"), "label": case["label"], **result})

    groups: dict[str, list[dict[str, Any]]] = {}
    for candidate in evaluated:
        if candidate["label"] == "ambiguous" and candidate["group"]:
            groups.setdefault(candidate["group"], []).append(candidate)
    for group in groups.values():
        agent.mark_ambiguous(group)

    clear_cases = [case for case in evaluated if case["label"] in {"positive", "negative"}]
    true_positive = sum(case["label"] == "positive" and case["score"] >= threshold for case in clear_cases)
    false_positive = sum(case["label"] == "negative" and case["score"] >= threshold for case in clear_cases)
    false_negative = sum(case["label"] == "positive" and case["score"] < threshold for case in clear_cases)
    precision = true_positive / (true_positive + false_positive) if true_positive + false_positive else 0.0
    recall = true_positive / (true_positive + false_negative) if true_positive + false_negative else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    return {
        "threshold": threshold,
        "precision": round(precision, 4),
        "recall": round(recall, 4),
        "f1": round(f1, 4),
        "true_positive": true_positive,
        "false_positive": false_positive,
        "false_negative": false_negative,
        "evaluated_clear_cases": len(clear_cases),
        "excluded_ambiguous_cases": len(evaluated) - len(clear_cases),
        "ambiguous_cases_detected": sum(candidate["ambiguous"] for group in groups.values() for candidate in group),
        "results": evaluated,
    }
