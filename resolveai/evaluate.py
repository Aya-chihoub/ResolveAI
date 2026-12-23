"""Independent scoring. Auto-consent only for ephemeral benchmark replicas."""

import argparse
import json
import os
import statistics
import time
from pathlib import Path

from .agent import decide, initial, investigate
from .knowledge import ACTIONS, BOOK
from .lab import CASES, FAULTS, Lab, title
from .provider import advise


def run(case, agent=True, live=False):
    started = time.perf_counter()
    report = title(case)
    if agent:
        r = investigate(initial(case, report), case, use_model=live)
        if live and "vote" not in r:
            raise RuntimeError("Model unavailable, comparison aborted")
        if r["action"]:
            decide(r, case, True)
        cause, action = r["cause"], r["action"]
        done = r["status"] == "Resolved"
        calls = len(r["tools"])
        bad = cause != "unknown" and r["hypotheses"][0]["state"] != "confirmed"
        cost = r["cost"]
        vote = r.get("vote")
    else:
        lab = Lab(case)
        try:
            logs = lab.observe("logs")
        except TimeoutError:
            logs = {}
        evidence = dict(report=report, logs=logs, metrics=lab.observe("metrics"))
        vote = advise(evidence) if live else None
        cause = (
            vote["cause"]
            if live
            else next(
                (
                    c
                    for line in logs.get("lines", [])
                    for c, (_, sig, *_) in BOOK.items()
                    if sig in line.lower()
                ),
                "unknown",
            )
        )
        action = vote["action"] if live else ACTIONS.get(cause)
        calls = 2
        done = False
        if action in ACTIONS.values():
            done = Lab(case, action).replay()["status"] == 200
            calls += 1
        bad = bool(vote and vote["unsupported"])
        cost = vote["cost"] if live else 0
    elapsed = round((time.perf_counter() - started) * 1000, 3)
    truth, variant = CASES[case]
    expected = FAULTS[truth][2]
    return dict(
        case=case,
        variant=variant,
        expected=truth,
        expected_action=expected,
        predicted=cause,
        action=action,
        accuracy=cause == truth,
        remediation=action == expected,
        completion=done,
        hallucination=bad
        or cause not in (truth, "unknown")
        or action not in (None, "none", expected),
        latency_ms=elapsed,
        tools=calls,
        cost_usd=cost,
        model_vote=vote,
    )


def summarize(rows):
    return dict(
        n=len(rows),
        **{
            k: round(statistics.mean(r[k] for r in rows), 4)
            for k in (
                "accuracy",
                "remediation",
                "completion",
                "hallucination",
                "latency_ms",
                "tools",
            )
        },
        cost_usd=sum(r["cost_usd"] for r in rows)
        if all(r["cost_usd"] is not None for r in rows)
        else None,
    )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--live", action="store_true")
    live = parser.parse_args().live
    if live and not (os.getenv("RESOLVE_API_KEY") and os.getenv("RESOLVE_MODEL")):
        parser.error("Set RESOLVE_API_KEY and RESOLVE_MODEL")
    rows = {
        name: [run(c, name == "agent", live) for c in CASES]
        for name in ("agent", "baseline")
    }
    summary = {name: summarize(group) for name, group in rows.items()}
    path = Path("live-results.json" if live else "docs/results.json")
    path.write_text(
        json.dumps(
            dict(
                model=os.environ["RESOLVE_MODEL"] if live else "offline",
                summary=summary,
                rows=rows,
            ),
            indent=2,
        )
    )
    print(summary)


if __name__ == "__main__":
    main()
