import json
import os
import secrets
import sqlite3
import time
from contextlib import asynccontextmanager, closing
from pathlib import Path
from typing import Literal

from fastapi import (
    BackgroundTasks,
    Depends,
    FastAPI,
    Header,
    HTTPException,
    Request,
)
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field

from .agent import decide, event, initial, investigate, now
from .lab import CASES, title

ROOT = Path(__file__).resolve().parent
DB = os.getenv("RESOLVE_DB", "resolve.sqlite")
PUBLIC = os.getenv("PUBLIC_DEMO") == "1"


def query(sql, *args):
    with closing(sqlite3.connect(DB, timeout=10)) as db, db:
        cur = db.execute(sql, args)
        return cur.fetchall() if cur.description else cur.rowcount


@asynccontextmanager
async def lifespan(app):
    query(
        "CREATE TABLE IF NOT EXISTS runs(id TEXT PRIMARY KEY, lab TEXT, status TEXT, body TEXT)"
    )
    if "owner" not in {row[1] for row in query("PRAGMA table_info(runs)")}:
        query("ALTER TABLE runs ADD COLUMN owner TEXT NOT NULL DEFAULT ''")
    for _id, body in query(
        "SELECT id,body FROM runs WHERE status in ('Investigating','Verifying')"
    ):
        r = json.loads(body)
        r["status"] = "Interrupted"
        event(r, "Recovery", "Worker restarted · run again")
        save(r)
    yield


app = FastAPI(title="ResolveAI", lifespan=lifespan)


@app.middleware("http")
async def session(request: Request, call_next):
    request.state.owner = ""
    if not PUBLIC:
        return await call_next(request)
    if request.method == "POST":
        length = request.headers.get("content-length", "")
        if not length.isdecimal() or len(length) > 5 or int(length) > 4096:
            return JSONResponse({"detail": "Invalid request size"}, 413)
    cookie = request.cookies.get("__Host-resolve")
    request.state.owner = cookie or secrets.token_urlsafe(32)
    response = await call_next(request)
    if not cookie and request.url.path == "/api/lab":
        response.set_cookie(
            "__Host-resolve",
            request.state.owner,
            secure=True,
            httponly=True,
            samesite="strict",
        )
    response.headers["Cache-Control"] = "private, no-store"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'"
    )
    return response


@app.get("/healthz")
def health():
    query("SELECT id FROM runs LIMIT 1")
    return {"ok": True}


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


def load(id, owner):
    rows = query("SELECT lab,body FROM runs WHERE id=? AND owner=?", id, owner)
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
            not PUBLIC
            and bool(os.getenv("RESOLVE_API_KEY") and os.getenv("RESOLVE_MODEL")),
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
        model=os.getenv("RESOLVE_MODEL")
        if not PUBLIC and os.getenv("RESOLVE_API_KEY")
        else None,
        public=PUBLIC,
        mode="Demo" if PUBLIC else "HTTP" if os.getenv("CHECKOUT_URL") else "Local",
        benchmark=json.loads(path.read_text())["summary"] if path.exists() else {},
    )


@app.get("/api/incidents")
def listing(request: Request):
    return [
        {k: r[k] for k in ("id", "report", "severity", "status", "created")}
        for (body,) in query(
            "SELECT body FROM runs WHERE owner=? ORDER BY rowid DESC LIMIT 100",
            request.state.owner,
        )
        for r in [json.loads(body)]
    ]


@app.get("/api/incidents/{id}")
def report(id: str, request: Request):
    return load(id, request.state.owner)[1]


@app.post("/api/incidents", status_code=202, dependencies=[Depends(guard)])
def start(data: Input, tasks: BackgroundTasks, request: Request):
    if data.case not in CASES:
        raise HTTPException(422, "Unknown case")
    if PUBLIC:
        if not request.cookies.get("__Host-resolve"):
            raise HTTPException(403, "Open the demo first")
        if data.report and data.report != title(data.case):
            raise HTTPException(422, "Only sample reports are supported")
        query(
            "DELETE FROM runs WHERE rowid IN (SELECT rowid FROM runs ORDER BY rowid DESC LIMIT -1 OFFSET 499) AND status NOT IN ('Investigating','Verifying')"
        )
    r = initial(
        "INC-" + secrets.token_hex(6).upper(), data.report.strip() or title(data.case)
    )
    r.update(created=now(), case=data.case)
    inserted = query(
        """INSERT INTO runs (id,lab,status,body,owner) SELECT ?,?,?,?,?
        WHERE ?=0 OR ((SELECT COUNT(*) FROM runs WHERE status='Investigating')<8
        AND NOT EXISTS(SELECT 1 FROM runs WHERE owner=? AND status='Investigating'))""",
        r["id"],
        data.case,
        r["status"],
        json.dumps(r),
        request.state.owner,
        int(PUBLIC),
        request.state.owner,
    )
    if not inserted:
        raise HTTPException(429, "Lab busy, try again shortly")
    tasks.add_task(worker, r, data.case)
    return {"id": r["id"]}


@app.post("/api/incidents/{id}/decision", dependencies=[Depends(guard)])
def decision(id: str, data: Decision, request: Request):
    case, r = load(id, request.state.owner)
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
