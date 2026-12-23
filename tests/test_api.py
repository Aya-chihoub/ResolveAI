from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient

from resolveai import api


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(api, "DB", str(tmp_path / "lab.sqlite"))
    monkeypatch.setenv("TRACE_DELAY", "0")
    for key in ("CHECKOUT_URL", "RESOLVE_API_KEY"):
        monkeypatch.delenv(key, raising=False)
    with TestClient(api.app) as c:
        yield c


H = {"X-Resolve": "operator"}
P = "/api/incidents"


def test_controls(client):
    assert client.get("/").status_code == 200
    assert len(client.get("/api/lab").json()["cases"]) == 48
    assert client.post(P, json={"case": "LAB-101"}).status_code == 422
    assert client.post(P, headers=H, json={"case": "bad"}).status_code == 422
    url = P + "/" + client.post(P, headers=H, json={"case": "LAB-101"}).json()["id"]
    assert client.get(url).json()["status"] == "Awaiting approval"

    def send(_):
        return client.post(
            url + "/decision", headers=H, json={"decision": "approve"}
        ).status_code

    assert (
        client.post(
            url + "/decision",
            headers=H,
            json={"decision": "approve", "action": "shell"},
        ).status_code
        == 422
    )
    with ThreadPoolExecutor(2) as pool:
        assert sorted(pool.map(send, range(2))) == [200, 409]
    assert client.get(url).json()["verification"]["passed"]


def test_blind(client):
    url = P + "/" + client.post(P, headers=H, json={"case": "LAB-106"}).json()["id"]
    assert (
        client.post(
            url + "/decision", headers=H, json={"decision": "approve"}
        ).status_code
        == 409
    )
    assert client.get(url).json()["status"] == "Escalated"


def test_public_demo(client, monkeypatch):
    monkeypatch.setattr(api, "PUBLIC", True)
    monkeypatch.setenv("RESOLVE_MODEL", "unused")
    monkeypatch.setenv("RESOLVE_API_KEY", "unused")
    a = TestClient(api.app, base_url="https://testserver")
    b = TestClient(api.app, base_url="https://testserver")
    assert a.get("/healthz").json() == {"ok": True}
    assert a.post(P, headers=H, json={"case": "LAB-103"}).status_code == 403
    for visitor in (a, b):
        lab = visitor.get("/api/lab")
        assert lab.json()["public"] and lab.json()["model"] is None
        assert "HttpOnly" in lab.headers["set-cookie"]
    assert (
        a.post(P, headers=H, json={"case": "LAB-103", "report": "private"}).status_code
        == 422
    )
    url = P + "/" + a.post(P, headers=H, json={"case": "LAB-103"}).json()["id"]
    assert b.get(P).json() == [] and b.get(url).status_code == 404
    assert (
        b.post(url + "/decision", headers=H, json={"decision": "approve"}).status_code
        == 404
    )
    assert (
        a.post(url + "/decision", headers=H, json={"decision": "approve"}).json()[
            "status"
        ]
        == "Resolved"
    )
    assert a.get(url).json()["cost"] == 0
