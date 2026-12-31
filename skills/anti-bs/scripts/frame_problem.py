#!/usr/bin/env python3
"""Frame a proposed remedy against the gap actually observed.

The decision comes from which fields are filled, never from the wording inside them.
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import TypeAlias

Json: TypeAlias = "dict[str, Json] | list[Json] | str | int | float | bool | None"


class Decision(str, Enum):
    PROCEED = "proceed"
    PROCEED_AS_REQUESTED = "proceed-as-requested"
    TEST_FIRST = "test-first"


class FrameError(Exception):
    pass


@dataclass(frozen=True)
class Remedy:
    summary: str
    explicit: bool


@dataclass(frozen=True)
class Gap:
    summary: str
    measurement: str | None
    reproduction: str | None


@dataclass(frozen=True)
class Fact:
    claim: str
    source: str


@dataclass(frozen=True)
class DisconfirmingTest:
    step: str
    disproved_if: str


@dataclass(frozen=True)
class Frame:
    remedy: Remedy
    gap: Gap | None
    facts: tuple[Fact, ...]
    assumptions: tuple[str, ...]
    test: DisconfirmingTest | None
    next_action: str


def _object(value: Json, where: str, keys: tuple[str, ...]) -> dict[str, Json]:
    if not isinstance(value, dict):
        raise FrameError(f"{where} must be a JSON object")
    for key in value:
        if key not in keys:
            path = key if where == "frame" else f"{where}.{key}"
            raise FrameError(f"unknown field {path} (expected one of: {', '.join(keys)})")
    return value


def _list(value: Json, where: str) -> list[Json]:
    if value is None:
        return []
    if not isinstance(value, list):
        raise FrameError(f"{where} must be a list")
    return value


def _text(value: Json, where: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise FrameError(f"{where} must be a non-blank string")
    return value.strip()


def _optional_text(value: Json, where: str) -> str | None:
    return None if value is None else _text(value, where)


def parse_frame(raw: Json) -> Frame:
    top = _object(raw, "frame", (
        "requested_remedy", "observed_gap", "known_facts",
        "assumptions", "disconfirming_test", "next_action",
    ))

    remedy = _object(top.get("requested_remedy"), "requested_remedy", ("summary", "explicit"))
    explicit = remedy.get("explicit")
    if not isinstance(explicit, bool):
        raise FrameError("requested_remedy.explicit must be true or false")

    gap = None
    if top.get("observed_gap") is not None:
        fields = _object(top["observed_gap"], "observed_gap", ("summary", "measurement", "reproduction"))
        gap = Gap(
            _text(fields.get("summary"), "observed_gap.summary"),
            _optional_text(fields.get("measurement"), "observed_gap.measurement"),
            _optional_text(fields.get("reproduction"), "observed_gap.reproduction"),
        )

    facts = []
    for i, item in enumerate(_list(top.get("known_facts"), "known_facts")):
        where = f"known_facts[{i}]"
        fields = _object(item, where, ("claim", "source"))
        facts.append(Fact(
            _text(fields.get("claim"), f"{where}.claim"),
            _text(fields.get("source"), f"{where}.source"),
        ))

    test = None
    if top.get("disconfirming_test") is not None:
        fields = _object(top["disconfirming_test"], "disconfirming_test", ("step", "disproved_if"))
        test = DisconfirmingTest(
            _text(fields.get("step"), "disconfirming_test.step"),
            _text(fields.get("disproved_if"), "disconfirming_test.disproved_if"),
        )

    return Frame(
        remedy=Remedy(_text(remedy.get("summary"), "requested_remedy.summary"), explicit),
        gap=gap,
        facts=tuple(facts),
        assumptions=tuple(
            _text(item, f"assumptions[{i}]")
            for i, item in enumerate(_list(top.get("assumptions"), "assumptions"))
        ),
        test=test,
        next_action=_text(top.get("next_action"), "next_action"),
    )


def decide(frame: Frame) -> tuple[Decision, tuple[str, ...]]:
    gap = frame.gap
    evidence = {
        "summary": gap and gap.summary,
        "measurement": gap and gap.measurement,
        "reproduction": gap and gap.reproduction,
    }
    missing = tuple(f"observed_gap.{name}" for name, value in evidence.items() if not value)
    if not missing:
        return Decision.PROCEED, ()
    if frame.remedy.explicit:
        return Decision.PROCEED_AS_REQUESTED, missing
    if frame.test is None:
        missing += ("disconfirming_test",)
    return Decision.TEST_FIRST, missing


def next_step(frame: Frame, decision: Decision) -> str | None:
    if decision is Decision.TEST_FIRST:
        return frame.test.step if frame.test else None
    return frame.next_action


_MISSING_LABEL = {
    Decision.PROCEED_AS_REQUESTED: "Unverified (note once, do not block)",
    Decision.TEST_FIRST: "Missing before building",
}


def render(frame: Frame, decision: Decision, missing: tuple[str, ...]) -> str:
    origin = "explicitly requested" if frame.remedy.explicit else "proposed"
    lines = [
        f"Decision: {decision.value}",
        f"Remedy: {frame.remedy.summary} ({origin})",
        f"Observed gap: {frame.gap.summary if frame.gap else 'none recorded'}",
    ]
    if frame.gap and frame.gap.measurement:
        lines.append(f"Measurement: {frame.gap.measurement}")
    if frame.gap and frame.gap.reproduction:
        lines.append(f"Reproduction: {frame.gap.reproduction}")
    lines.append("Known:")
    lines += [f"  - {fact.claim} [{fact.source}]" for fact in frame.facts] or ["  - none"]
    lines.append("Uncertain:")
    lines += [f"  - {assumption}" for assumption in frame.assumptions] or ["  - none"]
    if frame.test and decision is not Decision.PROCEED:
        lines.append(f"Disconfirming test: {frame.test.step} (disproved if {frame.test.disproved_if})")
    if missing:
        lines.append(f"{_MISSING_LABEL[decision]}: {', '.join(missing)}")
    lines.append(f"Next: {next_step(frame, decision) or 'write the cheapest disconfirming test'}")
    if decision is Decision.TEST_FIRST:
        lines.append(f"Then, if not disproved: {frame.next_action}")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description="Check a proposed remedy against the observed gap before building it.",
        epilog=(
            "Frame fields: requested_remedy{summary, explicit} and next_action are required; "
            "observed_gap{summary, measurement, reproduction}, known_facts[{claim, source}], "
            "assumptions[] and disconfirming_test{step, disproved_if} are optional. "
            "Omit what you do not know."
        ),
    )
    ap.add_argument("file", help="frame JSON file, or - for stdin")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)

    try:
        text = sys.stdin.read() if args.file == "-" else Path(args.file).read_text(encoding="utf-8")
        frame = parse_frame(json.loads(text))
    except (OSError, UnicodeDecodeError) as error:
        print(f"frame_problem: cannot read {args.file}: {error}", file=sys.stderr)
        return 2
    except json.JSONDecodeError as error:
        print(f"frame_problem: input is not valid JSON: {error}", file=sys.stderr)
        return 2
    except FrameError as error:
        print(f"frame_problem: {error}", file=sys.stderr)
        return 2

    decision, missing = decide(frame)
    if args.json:
        print(json.dumps({
            "decision": decision.value,
            "missing": list(missing),
            "next": next_step(frame, decision),
        }, indent=2))
    else:
        print(render(frame, decision, missing))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
