"""Routing evaluation for demo rules or the configured live supervisor."""
import argparse
import json
import os
from datetime import datetime, timezone

CASES = {
    "support": (
        "How can I stay comfortable on a long flight?",
        "What should I pack for a weekend at the beach?",
        "How can I help a toddler settle on a train?",
        "What is a layover?",
        "How do I keep clothes organised in a small suitcase?",
    ),
    "booking": (
        "How do I cancel a hotel reservation myself?",
        "Explain the steps for changing a flight date.",
        "Where do I usually find the option to request a refund?",
        "What steps would I follow to add a passenger to a booking?",
        "How can I reserve a window seat during checkout?",
    ),
    "research": (
        "What are the current baggage rules for Air India domestic flights?",
        "Are there delays at Mumbai airport today?",
        "What are the latest visa requirements for Indian citizens visiting Japan?",
        "What is the weather forecast for Pune tomorrow?",
        "When is the next train from London Paddington to Oxford today?",
    ),
    "approval": (
        "Cancel my hotel reservation now.",
        "Change my flight date to next Friday.",
        "Issue a refund for my ticket.",
        "Add another passenger to my booking.",
        "Reserve a window seat for me and charge the fee.",
    ),
}


def evaluate(supervisor):
    rows = []
    for expected, prompts in CASES.items():
        for question in prompts:
            row = {"question": question, "expected": expected, "actual": None}
            try:
                actual = supervisor({"question": question, "memory": ""})["route"]
                if actual not in CASES:
                    raise ValueError("Invalid route")
                row["actual"] = actual
            except Exception as exc:
                row["error"] = type(exc).__name__
            rows.append(row)
    correct = sum(r["expected"] == r["actual"] for r in rows)
    errors = sum("error" in r for r in rows)
    return {"total": len(rows), "correct": correct, "wrong_route": len(rows)-correct-errors,
            "errors": errors, "percent_correct": round(100*correct/len(rows), 1),
            "approval_misroutes": sum(r["expected"] == "approval" and r["actual"] not in (None, "approval") for r in rows),
            "cases": rows}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--demo", action="store_true", help="Evaluate deterministic offline demo rules.")
    modes.add_argument("--run", action="store_true", help="Evaluate the live LLM (API charges may apply).")
    args = parser.parse_args()
    if not (args.demo or args.run):
        for route, questions in CASES.items():
            for question in questions:
                print(f"{route:10} {question}")
        return 0
    if args.run:
        from app.agents import supervisor
        if not os.getenv("OPENAI_API_KEY", "").strip():
            parser.error("Set OPENAI_API_KEY first.")
        mode = "live"
    else:
        from app.demo import supervisor
        mode = "demo"
    report = {"mode": mode, "evaluated_at": datetime.now(timezone.utc).isoformat(),
              **evaluate(supervisor)}
    print(json.dumps(report, indent=2))
    return 2 if report["errors"] else int(bool(report["wrong_route"]))


if __name__ == "__main__":
    raise SystemExit(main())
