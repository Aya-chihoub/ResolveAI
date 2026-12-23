import json
import os
import secrets
import sqlite3
import time
from contextlib import asynccontextmanager, closing
from pathlib import Path
from typing import Literal

from fastapi import BackgroundTasks, Depends, FastAPI, Header, HTTPException
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field

from .agent import decide, event, initial, investigate, now
from .lab import CASES, title

ROOT = Path(__file__).resolve().parent
DB = os.getenv("RESOLVE_DB", "resolve.sqlite")


def query(sql, *args):
    with closing(sqlite3.connect(DB, timeout=10)) as db, db:
        cur = db.execute(sql, args)
        return cur.fetchall() if cur.description else cur.rowcount


@asynccontextmanager
async def lifespan(app):
    query(
        "CREATE TABLE IF NOT EXISTS runs(id TEXT PRIMARY KEY, lab TEXT, status TEXT, body TEXT)"
    )
    for _id, body in query(
        "SELECT id,body FROM runs WHERE status in ('Investigating','Verifying')"
    ):
        r = json.loads(body)
        r["status"] = "Interrupted"
        event(r, "Recovery", "Worker restarted · run again")
        save(r)
    yield


app = FastAPI(title="ResolveAI", lifespan=lifespan)


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")
    case: str
    report: str = Field(default="", max_length=800)


class Decision(BaseModel):
    model_config = ConfigDict(extra="forbid")
    decision: Literal["approve", "reject"]


def guard(x_resolve: str = Header()):
    if x_resolve != "operator":
        raise HTTPException(403)


def save(r):
    query(
        "UPDATE runs SET body=?,status=? WHERE id=?",
        json.dumps(r),
        r["status"],
        r["id"],
    )


def load(id):
    rows = query("SELECT lab,body FROM runs WHERE id=?", id)
    if not rows:
        raise HTTPException(404)
    return rows[0][0], json.loads(rows[0][1])


def worker(r, case):
    def publish(state):
        if state["status"] == "Investigating":
            save(state)
            time.sleep(float(os.getenv("TRACE_DELAY", "0.16")))

    try:
        investigate(
            r,
            case,
            publish,
            bool(os.getenv("RESOLVE_API_KEY") and os.getenv("RESOLVE_MODEL")),
        )
    except Exception as exc:
        r["status"] = "Interrupted"
        event(r, "Failure", type(exc).__name__)
    save(r)


@app.get("/api/lab")
def lab():
    path = ROOT.parent / "docs" / "results.json"
    return dict(
        cases=[dict(id=k, title=title(k), variant=v) for k, (_, v) in CASES.items()],
        model=os.getenv("RESOLVE_MODEL") if os.getenv("RESOLVE_API_KEY") else None,
        mode="HTTP" if os.getenv("CHECKOUT_URL") else "Local",
        benchmark=json.loads(path.read_text())["summary"] if path.exists() else {},
    )


@app.get("/api/incidents")
def listing():
    return [
        {k: r[k] for k in ("id", "report", "severity", "status", "created")}
        for (body,) in query("SELECT body FROM runs ORDER BY rowid DESC LIMIT 100")
        for r in [json.loads(body)]
    ]


@app.get("/api/incidents/{id}")
def report(id: str):
    return load(id)[1]


@app.post("/api/incidents", status_code=202, dependencies=[Depends(guard)])
def start(data: Input, tasks: BackgroundTasks):
    if data.case not in CASES:
        raise HTTPException(422, "Unknown case")
    r = initial(
        "INC-" + secrets.token_hex(4).upper(), data.report.strip() or title(data.case)
    )
    r.update(created=now(), case=data.case)
    query(
        "INSERT INTO runs VALUES (?,?,?,?)",
        r["id"],
        data.case,
        r["status"],
        json.dumps(r),
    )
    tasks.add_task(worker, r, data.case)
    return {"id": r["id"]}


@app.post("/api/incidents/{id}/decision", dependencies=[Depends(guard)])
def decision(id: str, data: Decision):
    case, r = load(id)
    if r["status"] != "Awaiting approval":
        raise HTTPException(409)
    busy = dict(r, status="Verifying")
    if (
        query(
            "UPDATE runs SET status='Verifying',body=? WHERE id=? AND status='Awaiting approval'",
            json.dumps(busy),
            id,
        )
        != 1
    ):
        raise HTTPException(409)
    try:
        decide(r, case, data.decision == "approve")
    except Exception as exc:
        r["status"] = "Interrupted"
        event(r, "Failure", type(exc).__name__)
    save(r)
    return r


app.mount("/", StaticFiles(directory=ROOT / "static", html=True), name="ui")
