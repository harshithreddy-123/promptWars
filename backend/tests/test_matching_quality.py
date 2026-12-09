import json
from pathlib import Path

from app.agents import MatchDetectionAgent
from app.evaluation import evaluate_dataset


def test_hybrid_benchmark_precision_recall_f1_and_ambiguity():
    dataset_path = Path(__file__).parent / "datasets" / "hybrid_matches.json"
    cases = json.loads(dataset_path.read_text(encoding="utf-8"))
    report = evaluate_dataset(MatchDetectionAgent(), cases, threshold=60)

    assert report["evaluated_clear_cases"] == 6
    assert report["excluded_ambiguous_cases"] == 2
    assert report["ambiguous_cases_detected"] == 2
    assert report["precision"] >= 0.9
    assert report["recall"] >= 0.9
    assert report["f1"] >= 0.9
