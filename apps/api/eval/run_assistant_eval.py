"""How often the assistant reads a question right. No database needed.

    cd apps/api
    python -m eval.run_assistant_eval --split dev                       # the model; needs Ollama
    python -m eval.run_assistant_eval --split test --model qwen2.5:3b
    python -m eval.run_assistant_eval --split dev --reader rules        # the fallback rules

A reading is right when everything that changes the answer is right: the intent, and for
that intent the fields in the question's `expect`. Both sides are compared after the defaults
the assistant itself applies (no sport means football, football means male), so a reading is
not marked wrong for saying what would have been assumed anyway. Names are compared ignoring
case, spacing and order.

The prompt is written against `dev`. `test` is held out: run it to report, never to tune.

Questions about teams and matches (`team_dev`, `team_test`) are read wholly by rule
(app/services/team_reader.py) whichever reader runs, so the model and the rules score the same
on them.
"""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

from app.services import assistant

QUESTIONS = Path(__file__).with_name("assistant_questions.json")


def _effective(field: str, value, reading: dict):
    sport = reading.get("sport") or "football"
    if field == "sport":
        return value or "football"
    if field == "gender" and sport == "football":
        return "male"
    if field in ("players", "teams"):
        return sorted(" ".join(p.lower().split()) for p in value or [])
    return value


def score(expect: dict, got: dict) -> list[str]:
    """The fields that were read wrong; empty when the reading is right."""
    if expect["intent"] == "not_team":
        # A question about a player that names a club: right when it is not read as a team question.
        return ["intent"] if got["intent"] in assistant.TEAM_INTENTS or got.get("missing") else []
    if got["intent"] != expect["intent"]:
        return ["intent"]
    wrong = []
    for field, want in expect.items():
        if field == "intent":
            continue
        if _effective(field, want, expect) != _effective(field, got.get(field), got):
            wrong.append(field)
    return wrong


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--split", choices=("dev", "test", "test2", "test3", "team_dev", "team_test", "team_test2", "team_test3"), default="dev")
    parser.add_argument("--model", default=None)
    parser.add_argument("--url", default="http://localhost:11434")
    parser.add_argument(
        "--reader", choices=("model", "rules"), default="model",
        help="rules: score the fallback reader in app/services/rule_reader.py instead of the model",
    )
    args = parser.parse_args()

    questions = json.loads(QUESTIONS.read_text(encoding="utf-8"))[args.split]
    if args.reader == "rules":
        def read(question):
            return assistant.read_by_rule(question)
        label = "rules"
    else:
        def read(question):
            return assistant.read_question(question, model=args.model, url=args.url)
        label = args.model or "default model"
        # One untimed call first, so loading the model from disk is not counted against question 1.
        read("warm up")
    right, by_field, seconds = 0, {}, []
    # Academy (youth) questions and professional league season questions, scored separately.
    by_tier: dict[str, list[int]] = {}
    for item in questions:
        started = time.monotonic()
        reading = read(item["q"]).__dict__
        seconds.append(time.monotonic() - started)
        wrong = score(item["expect"], reading)
        right += not wrong
        tally = by_tier.setdefault(item.get("tier", "youth"), [0, 0])
        tally[0] += not wrong
        tally[1] += 1
        for field in wrong:
            by_field[field] = by_field.get(field, 0) + 1
        if wrong:
            shown = {k: reading[k] for k in ("intent", *item["expect"]) if k in reading}
            print(f"WRONG {wrong}: {item['q']}\n      got {shown}")

    seconds.sort()
    print(
        f"\n{args.split}, {label}: {right} of {len(questions)} read right "
        f"({right / len(questions):.0%}). Wrong by field: {by_field or 'none'}. "
        f"Seconds per question: median {seconds[len(seconds) // 2]:.1f}, slowest {seconds[-1]:.1f}."
    )
    print("By tier: " + ", ".join(f"{tier} {r} of {n}" for tier, (r, n) in sorted(by_tier.items(), reverse=True)))


if __name__ == "__main__":
    main()
