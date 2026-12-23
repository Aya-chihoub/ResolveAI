"""Bounded investigation graph. All effects are typed lab operations."""

import json
import logging
import time
from datetime import datetime, timezone
from typing import TypedDict

import httpx
from langgraph.graph import END, START, StateGraph

from .knowledge import ACTIONS, BOOK, retrieve
from .lab import Lab
from .provider import advise

logger = logging.getLogger("uvicorn.error")


def now():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def event(r, step, detail):
    item = dict(time=now(), step=step, detail=detail)
    r["timeline"].append(item)
    logger.info(json.dumps({"trace": r["id"], **item}))


class State(TypedDict):
    r: dict
    lab: Lab
    publish: object
    use_model: bool


def emit(s, step, detail):
    r = s["r"]
    event(r, step, detail)
    s["publish"](r)
    return {"r": r}


def initial(trace, report):
    return dict(
        id=trace,
        report=report,
        status="Investigating",
        severity="P2",
        category="Unclassified",
        timeline=[],
        tools=[],
        docs=[],
        hypotheses=[],
        observations={},
        cost=0,
        action=None,
        verification=None,
        plan=[],
        cause="unknown",
    )


def intake(s):
    r = s["r"]
    t = r["report"].lower()
    r["category"] = (
        "Latency"
        if any(k in t for k in ("timeout", "deadline", "slow"))
        else "Availability"
    )
    r["severity"] = (
        "P1" if any(k in t for k in ("outage", "all users", "unavailable")) else "P2"
    )
    r["plan"] = [
        "Measure checkout impact",
        "Correlate logs with runbooks",
        "Test "
        + ("upstream timing" if r["category"] == "Latency" else "leading hypothesis"),
        "Replay a sandbox order",
    ]
    return emit(s, "Triage", r["category"] + " · " + r["severity"])


def run_tool(s, tool, fn):
    r = s["r"]
    for _attempt in range(2):
        start = time.perf_counter()
        try:
            result = fn()
            status = "ok" if result else "empty"
        except (TimeoutError, httpx.HTTPError):
            result = {}
            status = "failed"
        r["tools"].append(
            dict(
                name=tool,
                status=status,
                result=result,
                ms=round((time.perf_counter() - start) * 1000, 2),
            )
        )
        emit(s, "Diagnostic", tool + " · " + status)
        if status != "failed":
            break
    return result


def collect(s):
    r = s["r"]
    for name in ("metrics", "logs"):
        r["observations"][name] = run_tool(
            s, name, lambda name=name: s["lab"].observe(name)
        )
    m = r["observations"]["metrics"]
    if m.get("http") in (502, 503):
        r["severity"] = "P1"
    if m.get("http") == 504:
        r["category"] = "Latency"
    lines = r["observations"]["logs"].get("lines", [])
    r["signals"] = [
        c
        for c, (_, sig, *_) in BOOK.items()
        if any(
            sig in line.lower() and not line.startswith("previous window")
            for line in lines
        )
    ]
    return emit(
        s, "Analysis", f"{len(lines)} lines · {len(r['signals'])} current signatures"
    )


def research(s):
    r = s["r"]
    evidence = {"report": r["report"], **r["observations"]}
    r["docs"] = retrieve(
        r["report"]
        + " "
        + " ".join(r["signals"] + r["observations"]["logs"].get("lines", []))
    )
    if s["use_model"]:
        r["cost"] = None
        try:
            vote = advise(dict(evidence, docs=r["docs"]))
            r["vote"] = vote
            r["cost"] = vote["cost"]
            emit(s, "Model", "Advisory vote · " + vote["cause"])
        except (httpx.HTTPError, ValueError, KeyError, TypeError):
            emit(s, "Model", "Unavailable · local fallback")
    return emit(
        s, "Retrieval", ", ".join(d["id"] for d in r["docs"]) or "No relevant notes"
    )


CHECKS = {
    "tcp": lambda x: not x["connected"],
    "timing": lambda x: x["upstream_ms"] > x["deadline_ms"],
    "runtime": lambda x: x["heap_pct"] > 90,
    "config": lambda x: x["region"] != "eu",
    "replicas": lambda x: x["ready"] == 0,
    "build": lambda x: x["version"] == 18,
    "circuit": lambda x: not x["closed"],
    "leases": lambda x: x["free"] == 0,
}


def rank(s):
    r = s["r"]
    obs = r["observations"]
    candidates = []
    for c, (probe, _, terms, *_) in BOOK.items():
        score = 0
        refs = []
        if any(t in r["report"].lower() for t in terms.split()):
            score += 4
            refs.append("report")
        if c in r["signals"]:
            score += 3
            refs.append("logs")
        if c == "memory" and obs["metrics"].get("heap_pct", 0) > 90:
            score += 2
            refs.append("metrics")
        for d in r["docs"]:
            if c == d["cause"]:
                score += d["score"]
                refs.append(d["id"])
        if r.get("vote", {}).get("cause") == c and not r["vote"]["unsupported"]:
            score += 3
            refs.append("advisory")
        state = "pending"
        if probe in obs:
            refs.append(probe)
            state = (
                ("confirmed" if CHECKS[probe](obs[probe]) else "ruled out")
                if obs[probe]
                else "unavailable"
            )
            score = 12 if state == "confirmed" else -1
        candidates.append(
            dict(
                cause=c,
                probe=probe,
                state=state,
                confidence=round(min(0.98, max(0, score / 12)), 2),
                refs=refs,
            )
        )
    ranked = sorted(candidates, key=lambda x: -x["confidence"])
    best = ranked[0]
    r["hypotheses"] = ranked
    if best["state"] == "confirmed":
        r["cause"] = best["cause"]
    return emit(
        s,
        "Diagnosis",
        best["cause"] + " · " + best["state"]
        if best["confidence"]
        else "Insufficient evidence",
    )


def route(s):
    r = s["r"]
    if r["cause"] != "unknown":
        return "plan"
    if len(r["observations"]) >= 6 or not any(r["observations"].values()):
        return "escalate"
    return "probe"


def probe(s):
    r = s["r"]
    item = next(h for h in r["hypotheses"] if h["state"] == "pending")
    name = item["probe"]
    result = run_tool(s, name, lambda name=name: s["lab"].observe(name))
    r["observations"][name] = result
    if not result or not CHECKS[name](result):
        r["plan"].append("Reconsider " + item["cause"] + " after " + name)
        return emit(
            s,
            "Revision",
            item["cause"] + (" contradicted" if result else " unconfirmed"),
        )
    return emit(s, "Evidence", name + " confirms " + item["cause"])


def plan(s):
    r = s["r"]
    cause = r["cause"]
    if not any(d["cause"] == cause and d["id"].startswith("KB") for d in r["docs"]):
        r["docs"] += retrieve(cause + " " + BOOK[cause][1])[:2]
    kb = next(d for d in r["docs"] if d["cause"] == cause and d["id"].startswith("KB"))
    r["action"] = ACTIONS[cause]
    r["recommendation"] = [
        kb["text"].split(". ", 1)[1],
        "Replay checkout and require HTTP 200 within 500 ms.",
        "Discard the trial if any dependency fails.",
    ]
    r["status"] = "Awaiting approval"
    return emit(s, "Approval", r["action"] + " requires operator consent")


def escalate(s):
    r = s["r"]
    r.update(
        status="Escalated",
        recommendation=["Restore telemetry and request manual triage."],
    )
    return emit(s, "Escalation", "No verified cause · changes blocked")


def compile_graph():
    g = StateGraph(State)
    for f in (intake, collect, research, rank, probe, plan, escalate):
        g.add_node(f.__name__, f)
    for a, b in [
        (START, "intake"),
        ("intake", "collect"),
        ("collect", "research"),
        ("research", "rank"),
        ("probe", "rank"),
        ("plan", END),
        ("escalate", END),
    ]:
        g.add_edge(a, b)
    g.add_conditional_edges("rank", route, ["probe", "plan", "escalate"])
    return g.compile()


graph = compile_graph()


def investigate(r, case, publish=lambda r: None, use_model=False):
    return graph.invoke(dict(r=r, lab=Lab(case), publish=publish, use_model=use_model))[
        "r"
    ]


def decide(r, case, approve):
    if r["status"] != "Awaiting approval" or r["action"] != ACTIONS.get(r["cause"]):
        raise ValueError
    if not approve:
        r["status"] = "Rejected"
        event(r, "Operator", "Change declined")
        return r
    event(r, "Operator", "Approved " + r["action"])
    trial = Lab(case, r["action"])
    after = run_tool(dict(r=r, publish=lambda r: None), "replay", trial.replay)
    passed = (
        after.get("status") == 200
        and after["ms"] <= 500
        and all(
            after["health"].get(k) == 200 for k in ("checkout", "inventory", "database")
        )
    )
    r.update(
        status="Resolved" if passed else "Verification failed",
        verification=dict(passed=passed, after=after),
    )
    event(r, "Verification", "Checkout recovered" if passed else "Trial discarded")
    return r
