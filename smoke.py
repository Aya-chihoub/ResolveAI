"""Exercise four HTTP processes using Compose or ephemeral loopback ports."""

import contextlib
import os
import socket
import subprocess
import sys
import tempfile
import time

import httpx


def wait_ready(client, url, proc):
    for _ in range(120):
        if proc.poll() is not None:
            raise RuntimeError("Service stopped")
        try:
            if client.get(url + "/openapi.json").is_success:
                return
        except httpx.HTTPError:
            pass
        time.sleep(0.15)
    raise RuntimeError("Startup timeout")


def start(role, client, stack, **config):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    url = f"http://127.0.0.1:{port}"
    module = "resolveai.api:app" if role == "console" else "resolveai.lab:service"
    env = dict(os.environ, ROLE=role, TRACE_DELAY="0", RESOLVE_API_KEY="", **config)
    proc = stack.enter_context(
        subprocess.Popen(
            [
                sys.executable,
                "-m",
                "uvicorn",
                module,
                "--port",
                str(port),
                "--log-level",
                "warning",
            ],
            env=env,
        )
    )
    stack.callback(proc.terminate)
    wait_ready(client, url, proc)
    return url


def smoke(client, url):
    assert client.get(url + "/api/lab").json()["mode"] == "HTTP"
    headers = {"X-Resolve": "operator"}
    for case in ("LAB-103", "LAB-111", "LAB-161"):
        path = url + "/api/incidents"
        id = (
            client.post(path, headers=headers, json={"case": case})
            .raise_for_status()
            .json()["id"]
        )
        path += "/" + id
        for _ in range(150):
            r = client.get(path).raise_for_status().json()
            if r["status"] != "Investigating":
                break
            time.sleep(0.15)
        assert r["status"] == "Awaiting approval", r
        result = (
            client.post(
                path + "/decision", headers=headers, json={"decision": "approve"}
            )
            .raise_for_status()
            .json()
        )
        assert result["status"] == "Resolved", result
        print(case, result["cause"], result["verification"]["after"]["health"])


if __name__ == "__main__":
    with (
        httpx.Client(timeout=8, trust_env=False) as client,
        contextlib.ExitStack() as stack,
    ):
        if len(sys.argv) > 1:
            url = sys.argv[1]
        else:
            db = start("database", client, stack)
            inv = start("inventory", client, stack)
            checkout = start(
                "checkout", client, stack, DATABASE_URL=db, INVENTORY_URL=inv
            )
            tmp = stack.enter_context(tempfile.TemporaryDirectory())
            url = start(
                "console",
                client,
                stack,
                CHECKOUT_URL=checkout,
                RESOLVE_DB=tmp + "/smoke.sqlite",
            )
        smoke(client, url)
