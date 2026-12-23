"""Reads the sample PDFs and reports the accuracy.

    python -m invoice_check.evaluate data/samples data/readings/MODEL.json --read MODEL

Answers are saved, so a run that stops at the free limit goes on where it ended.
Without --read it only scores the saved answers and needs no key.
"""

import argparse
import json
import os
import sys
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

from .models import DeliveryNote, Invoice, PurchaseOrder
from .reader import (
    DailyLimit,
    Document,
    Gemini,
    ReadError,
    question,
    request_id,
    to_document,
)
from .rules import check_invoice
from .samples import Case, load_cases

FILES = {"order": PurchaseOrder, "delivery": DeliveryNote, "invoice": Invoice}


@dataclass
class Score:
    cases: int = 0
    correct: int = 0
    unread: int = 0
    wrong: int = 0
    wrong_fields: Counter = field(default_factory=Counter)
    bad: int = 0
    caught: int = 0
    bad_passed: list[str] = field(default_factory=list)
    clean: int = 0
    false_alarms: list[str] = field(default_factory=list)

    @property
    def fields(self) -> int:
        return self.correct + self.unread + self.wrong


def compare(score: Score, truth: Document, read: Document) -> None:
    """Count every field. A missing or extra line counts all its fields."""

    def count(name: str, right, got) -> None:
        if got == right:
            score.correct += 1
            return
        score.wrong_fields[name] += 1
        if got is None:
            score.unread += 1
        else:
            score.wrong += 1

    kind = type(truth).__name__
    for name in type(truth).model_fields:
        if name != "lines":
            count(f"{kind}.{name}", getattr(truth, name), getattr(read, name))
    for index in range(max(len(truth.lines), len(read.lines))):
        right = truth.lines[index] if index < len(truth.lines) else None
        got = read.lines[index] if index < len(read.lines) else None
        for name in type(right or got).model_fields:
            # An extra line has no right value, so it always counts as wrong.
            expected = getattr(right, name) if right else object()
            count(f"{kind}.lines.{name}", expected, getattr(got, name, None))


def score_cases(cases: list[Case], read: dict[str, dict[str, Document]]) -> Score:
    score = Score()
    earlier: list[Invoice] = []
    for case in cases:
        if case.id not in read:
            continue
        documents = read[case.id]
        score.cases += 1
        for name in FILES:
            compare(score, getattr(case, name), documents[name])
        result = check_invoice(
            documents["invoice"], documents["order"], documents["delivery"], earlier
        )
        earlier.append(documents["invoice"])
        if case.expected:
            score.bad += 1
            score.caught += set(case.expected) <= result.codes
            if result.passed:
                score.bad_passed.append(case.id)
        else:
            score.clean += 1
            if not result.passed:
                score.false_alarms.append(case.id)
    return score


def report(score: Score, total: int, saved: dict) -> str:
    def share(part: int, whole: int) -> str:
        return f"{part} of {whole} ({100 * part / whole:.1f}%)" if whole else "0 of 0"

    tokens = [sum(entry[name] for entry in saved.values()) for name in TOKENS]
    lines = [
        "| Measure | Result |",
        "|---|---|",
        f"| Cases read | {score.cases} of {total} |",
        f"| Fields read correctly | {share(score.correct, score.fields)} |",
        f"| Fields left empty (go to review) | {score.unread} |",
        f"| Fields read wrongly | {score.wrong} |",
        f"| Mistakes caught with the right reason | {share(score.caught, score.bad)} |",
        f"| Bad invoices passed | {len(score.bad_passed)} |",
        f"| Clean invoices sent to review | {share(len(score.false_alarms), score.clean)} |",
        f"| Tokens used | {tokens[0]} in, {tokens[1]} out |",
        "",
    ]
    if score.wrong_fields:
        lines.append(f"Fields with errors: {dict(score.wrong_fields.most_common(10))}")
    if score.bad_passed:
        lines.append(f"Bad invoices passed: {', '.join(score.bad_passed)}")
    if score.false_alarms:
        lines.append(f"Clean invoices sent to review: {', '.join(score.false_alarms)}")
    return "\n".join(lines)


TOKENS = ("input_tokens", "output_tokens")
TARGET = 0.95


def failures(score: Score, needed: int) -> list[str]:
    """What stops this version from being released."""
    checks = [
        (score.cases >= needed, f"only {score.cases} of {needed} cases have saved answers"),
        (score.correct >= TARGET * score.fields, "too many fields are wrong"),
        (score.caught >= TARGET * score.bad, "too many mistakes are missed"),
        (not score.bad_passed, "a bad invoice passed"),
    ]
    return [message for good, message in checks if not good]


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("samples", type=Path)
    parser.add_argument("readings", type=Path)
    parser.add_argument("--read", metavar="MODEL", help="ask this model for missing answers")
    parser.add_argument("--limit", type=int, help="only use the first N cases")
    parser.add_argument(
        "--gate", type=int, metavar="N", help="fail below the targets, or with fewer than N cases"
    )
    options = parser.parse_args()

    cases = load_cases(options.samples)[: options.limit]
    saved = json.loads(options.readings.read_text()) if options.readings.exists() else {}
    # Nobody is waiting here, so a busy server gets about 20 minutes to recover.
    ask = Gemini(os.environ["GEMINI_API_KEY"], options.read, attempts=9) if options.read else None
    used, read, stopped = {}, {}, ""

    for case in cases:
        documents = {}
        for name, kind in FILES.items():
            path = options.samples / case.id / f"{name}.pdf"
            body, text = question(kind, path.read_bytes())
            key = request_id(body)
            if key not in saved and ask:
                try:
                    saved[key] = ask(body)
                except DailyLimit as error:
                    ask, stopped = None, f"Stopped at the daily limit. {error}"
                except ReadError as error:
                    # Stop, because the next request would most likely fail the same way.
                    ask, stopped = None, f"Stopped at {case.id} {name}. {error}"
                else:
                    options.readings.parent.mkdir(parents=True, exist_ok=True)
                    options.readings.write_text(
                        json.dumps(saved, indent=1, sort_keys=True, ensure_ascii=False) + "\n"
                    )
            if key in saved:
                used[key] = saved[key]
                documents[name] = to_document(kind, saved[key]["answer"], text)
        if len(documents) == len(FILES):
            read[case.id] = documents

    score = score_cases(cases, read)
    print(report(score, len(cases), used))
    if options.gate and (reasons := failures(score, options.gate)):
        print(f"\nFailed: {'; '.join(reasons)}.")
        sys.exit(1)
    if stopped:
        print(stopped, file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
