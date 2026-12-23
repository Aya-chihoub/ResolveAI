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
