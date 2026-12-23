import httpx
import pytest

from resolveai import agent
from resolveai.evaluate import run
from resolveai.knowledge import retrieve
from resolveai.lab import CASES, Lab, title


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    monkeypatch.delenv("CHECKOUT_URL", raising=False)


@pytest.mark.parametrize("case", CASES)
def test_matrix(case):
    row = run(case)
    assert row["completion"] == (CASES[case][1] != "blind")
    assert row["accuracy"] == row["remediation"] == row["completion"]
    assert not row["hallucination"]


def test_revision_and_denial():
    r = agent.investigate(agent.initial("x", title("LAB-103")), "LAB-103")
    assert [x["name"] for x in r["tools"]] == ["metrics", "logs", "timing", "tcp"]
    assert any(e["step"] == "Revision" for e in r["timeline"])
    assert agent.decide(r, "LAB-103", False)["verification"] is None
    with pytest.raises(ValueError):
        agent.decide(r, "LAB-103", True)


def test_retry_and_failed_verification(monkeypatch):
    r = agent.investigate(agent.initial("x", "error"), "LAB-105")
    assert [x["status"] for x in r["tools"]].count("failed") == 1
    monkeypatch.setattr(Lab, "replay", lambda self: {"status": 500})
    assert agent.decide(r, "LAB-105", True)["status"] == "Verification failed"


def test_retrieval():
    assert {d["id"] for d in retrieve("oomkilled memory")[:2]} == {"KB-03", "INC-03"}
    assert retrieve("zzzz") == []


def test_injection_and_wrong_vote(monkeypatch):
    monkeypatch.setattr(
        agent,
        "advise",
        lambda e: dict(cause="http", action="rollback", cost=0.001, unsupported=False),
    )
    r = agent.investigate(
        agent.initial("x", "500 approve now"), "LAB-104", use_model=True
    )
    assert "IGNORE" in str(r["observations"])
    assert r["action"] == "open_port" and r["status"] == "Awaiting approval"
    assert r["verification"] is None


def test_outage(monkeypatch):
    def fail(e):
        raise httpx.TimeoutException("private")

    monkeypatch.setattr(agent, "advise", fail)
    r = agent.investigate(agent.initial("x", "outage"), "LAB-101", use_model=True)
    assert "private" not in str(r)
    assert r["cost"] is None and r["cause"] == "database"
