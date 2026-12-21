"""Runs the cases in data/eval_cases.json and counts under-triage and over-triage."""
import json
from pathlib import Path

import extract
from triage import ZONES, assess

ROOT = Path(__file__).parent
CASES = json.loads((ROOT / "data" / "eval_cases.json").read_text())
HISTORY = json.loads((ROOT / "data" / "patient.json").read_text())["weights_lb"]


def run(case, reader):
    """Runs one case using the given reader. Returns (zone, questions asked)."""
    findings, concerns = reader(case["text"])
    weight = case.get("weight", 184.0)
    result = assess(case["text"], weight, HISTORY, findings, concerns)
    asked = 0
    if result["status"] == "needs_answers":
        # answer questions from the case's truth labels
        asked = len(result["questions"])
        answers = {q["id"]: case.get("truth", {}).get(q["id"], False) for q in result["questions"]}
        result = assess(case["text"], weight, HISTORY, findings, concerns, answers)
    return result["zone"], asked


def evaluate(name, reader):
    """Runs every case with a reader and prints the results."""
    under, over, questions = [], [], 0
    print(f"\n{name}\n{'case':<26}{'expected':<11}{'got':<11}asked")
    for case in CASES:
        zone, asked = run(case, reader)
        questions += asked
        gap = ZONES.index(zone) - ZONES.index(case["expected"])
        if gap < 0:
            under.append(case["id"])
        if gap > 0:
            over.append(case["id"])
        flag = "  <-- UNDER-TRIAGE" if gap < 0 else ("  (over)" if gap > 0 else "")
        print(f"{case['id']:<26}{case['expected']:<11}{zone:<11}{asked}{flag}")
    print(f"=> {len(CASES)} cases | under-triage {len(under)} | over-triage {len(over)} | follow-up questions {questions}")
    return under


if __name__ == "__main__":
    evaluate("KEYWORD BASELINE (rules + keyword reader)", extract.read_with_keywords)
    evaluate("AI READER DOWN (rules only, fail-safe path)", lambda text: (None, []))
    if extract.API_KEY:
        evaluate(f"FULL SYSTEM (rules + {extract.MODEL})", extract.read_with_llm)
    else:
        print("\nSet LLM_API_KEY in .env to evaluate the full system with the AI reader.")
