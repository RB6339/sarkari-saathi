"""Make sure the real-LLM test cases themselves are valid (no LLM call here)."""

import json
from pathlib import Path

from app.chat.extract import clean
from app.eligibility.engine import load_fields
from eval.run_extraction_eval import score_case

CASES = json.loads((Path(__file__).parents[1] / "eval" / "extraction_cases.json").read_text(encoding="utf-8"))
FIELDS = load_fields()


def test_ids_are_unique():
    ids = [c["id"] for c in CASES]
    assert len(ids) == len(set(ids))


def test_expected_values_are_valid():
    for c in CASES:
        for field in list(c["expect"]) + c["must_not_have"]:
            assert field in FIELDS, f"case {c['id']}: unknown field {field}"
        assert clean(c["expect"], FIELDS) == c["expect"], f"case {c['id']}: invalid expected value"


def test_scoring():
    case = {"expect": {"age": 45, "land_hectares": 0.81}, "must_not_have": ["gender"]}
    s = score_case(case, {"age": 45, "land_hectares": 0.8, "gender": "male"})
    assert s["correct"] == ["age", "land_hectares"]
    assert s["unwanted"] == ["gender='male'"]
    s = score_case(case, {"age": 40})
    assert s["wrong"] and s["missing"] == ["land_hectares"]
