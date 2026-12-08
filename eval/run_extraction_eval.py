"""Check how well the real LLM pulls answers out of what people say.

Unit tests use a fake LLM. This script calls the real one (Groq) with
realistic sentences and compares the result with what we expect.

    python -m eval.run_extraction_eval            # all cases
    python -m eval.run_extraction_eval --only 9   # one case

Needs GROQ_API_KEY in .env. Each case is one API call.

For every case we check:
- each expected field: correct, missing, or wrong value
- "must_not_have" fields: these must NOT appear (for example a child's age
  must not be taken as the user's age)
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

from app.chat.extract import extract_profile
from app.eligibility.engine import load_fields

CASES = Path(__file__).with_name("extraction_cases.json")
PASS_MARK = 0.85


def same(expected, got) -> bool:
    if isinstance(expected, float) or isinstance(got, float):
        return got is not None and abs(float(expected) - float(got)) <= 0.05
    return expected == got


def score_case(case: dict, got: dict) -> dict:
    correct, missing, wrong, unwanted = [], [], [], []
    for field, value in case["expect"].items():
        if field not in got:
            missing.append(field)
        elif same(value, got[field]):
            correct.append(field)
        else:
            wrong.append(f"{field}={got[field]!r} (want {value!r})")
    for field in case["must_not_have"]:
        if field in got:
            unwanted.append(f"{field}={got[field]!r}")
    return {"correct": correct, "missing": missing, "wrong": wrong, "unwanted": unwanted}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--only", type=int, help="run a single case by id")
    parser.add_argument("--pause", type=float, default=4.0,
                        help="seconds between calls (Groq free plan: 8,000 tokens per minute)")
    args = parser.parse_args()

    from app.llm.client import GroqClient

    client = GroqClient()
    fields = load_fields()
    cases = json.loads(CASES.read_text(encoding="utf-8"))
    if args.only:
        cases = [c for c in cases if c["id"] == args.only]

    total = right = 0
    unwanted_total = 0
    errors = 0
    print(f"Model: {client.model}\n")
    for case in cases:
        try:
            got = extract_profile(case["text"], client, fields)
        except RuntimeError as err:
            errors += 1
            print(f"#{case['id']:>2} [{case['lang']}] ERROR {err}")
            continue
        s = score_case(case, got)
        total += len(case["expect"])
        right += len(s["correct"])
        unwanted_total += len(s["unwanted"])
        ok = not (s["missing"] or s["wrong"] or s["unwanted"])
        mark = "PASS" if ok else "FAIL"
        print(f"#{case['id']:>2} [{case['lang']}] {mark}  {case['text']}")
        if not ok:
            print(f"      got: {json.dumps(got, ensure_ascii=False)}")
            for key in ("missing", "wrong", "unwanted"):
                if s[key]:
                    print(f"      {key}: {', '.join(s[key])}")
        time.sleep(args.pause)

    accuracy = right / total if total else 1.0
    print(f"\nField accuracy: {right}/{total} = {accuracy:.0%}")
    print(f"Unwanted fields (made up / wrong person): {unwanted_total}")
    print(f"API errors: {errors}")
    passed = accuracy >= PASS_MARK and unwanted_total == 0 and errors == 0
    print("RESULT:", "PASS" if passed else f"NEEDS WORK (pass mark {PASS_MARK:.0%}, no unwanted fields, no errors)")
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
