"""The API, and the page that uses it.

Five endpoints, which is the whole slice:

    POST /api/items             something arrives
    POST /api/items/{id}/triage the model classifies it and drafts a reply
    POST /api/items/{id}/decide a human approves or rejects that draft
    GET  /api/items             the queue
    GET  /api/items/{id}        one item, with its full event history

Deliberately NOT here: authentication, a job queue, websockets, an LLM call in
the request path you cannot see. Add them if the problem on the day needs them;
do not carry them in just in case.
"""

from __future__ import annotations

import sqlite3
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import db, llm

STATIC_DIR = Path(__file__).resolve().parent.parent / "static"

TERMINAL_STATUSES = {"APPROVED", "REJECTED"}


@asynccontextmanager
async def lifespan(_: FastAPI):
    db.init_db()
    yield


app = FastAPI(title="Triage pilot", lifespan=lifespan)


# --- request bodies -------------------------------------------------------

class NewItem(BaseModel):
    body: str = Field(min_length=1)
    source: str = "manual"


class Decision(BaseModel):
    approve: bool
    actor: str = "team-lead"
    # Lets the reviewer edit the draft before approving it, which is what a
    # real approver does. Absent means "send the draft as written".
    final_text: str | None = None


# --- helpers --------------------------------------------------------------

def _row_to_item(row: sqlite3.Row) -> dict:
    item = dict(row)
    item["allowedActions"] = _allowed_actions(item["status"])
    return item


def _allowed_actions(status: str) -> list[str]:
    """The server says what may happen next; the page renders those buttons and
    does not re-implement the rule. One definition of the lifecycle."""
    if status == "NEW":
        return ["triage"]
    if status == "DRAFTED":
        return ["decide", "triage"]  # re-triage is allowed: drafts can be bad
    return []


def _load(conn: sqlite3.Connection, item_id: int) -> sqlite3.Row:
    row = conn.execute("select * from item where id = ?", (item_id,)).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="No such item")
    return row


# --- endpoints ------------------------------------------------------------

@app.post("/api/items", status_code=201)
def create_item(payload: NewItem) -> dict:
    with db.session() as conn:
        cur = conn.execute(
            "insert into item (received_at, source, body, status)"
            " values (?, ?, ?, 'NEW')",
            (db.now(), payload.source, payload.body),
        )
        item_id = int(cur.lastrowid)
        db.record_event(conn, item_id, "RECEIVED", payload.source)
        return _row_to_item(_load(conn, item_id))


@app.post("/api/items/{item_id}/triage")
def triage_item(item_id: int) -> dict:
    with db.session() as conn:
        row = _load(conn, item_id)
        if row["status"] in TERMINAL_STATUSES:
            raise HTTPException(
                status_code=409,
                detail={
                    "message": f"Item is already {row['status']}",
                    "allowedActions": _allowed_actions(row["status"]),
                },
            )

        result = llm.classify_and_draft(row["body"])

        conn.execute(
            "update item set status = 'DRAFTED', category = ?, confidence = ?,"
            " draft = ?, reasoning = ?, model = ? where id = ?",
            (result.category, result.confidence, result.draft,
             result.reasoning, result.model, item_id),
        )
        db.record_event(
            conn, item_id, "TRIAGED", f"model:{result.model}",
            f"{result.category} ({result.confidence:.2f})",
        )
        return _row_to_item(_load(conn, item_id))


@app.post("/api/items/{item_id}/decide")
def decide_item(item_id: int, payload: Decision) -> dict:
    with db.session() as conn:
        row = _load(conn, item_id)
        if row["status"] != "DRAFTED":
            raise HTTPException(
                status_code=409,
                detail={
                    "message": "Only a drafted item can be decided, and this "
                               f"one is {row['status']}",
                    "allowedActions": _allowed_actions(row["status"]),
                },
            )

        status = "APPROVED" if payload.approve else "REJECTED"
        final_text = payload.final_text if payload.approve else None
        if payload.approve and not final_text:
            final_text = row["draft"]

        conn.execute(
            "update item set status = ?, decided_at = ?, decided_by = ?,"
            " final_text = ? where id = ?",
            (status, db.now(), payload.actor, final_text, item_id),
        )
        db.record_event(
            conn, item_id, status, payload.actor,
            "edited the draft before approving"
            if payload.approve and payload.final_text else None,
        )
        return _row_to_item(_load(conn, item_id))


@app.get("/api/items")
def list_items(status: str | None = None) -> dict:
    with db.session() as conn:
        if status:
            rows = conn.execute(
                "select * from item where status = ? order by id desc",
                (status.upper(),),
            ).fetchall()
        else:
            rows = conn.execute(
                "select * from item order by id desc"
            ).fetchall()

        counts = {
            r["status"]: r["n"] for r in conn.execute(
                "select status, count(*) as n from item group by status"
            ).fetchall()
        }
        return {
            "asOf": db.now(),
            "counts": counts,
            "items": [_row_to_item(r) for r in rows],
        }


@app.get("/api/items/{item_id}")
def get_item(item_id: int) -> dict:
    with db.session() as conn:
        item = _row_to_item(_load(conn, item_id))
        item["events"] = [
            dict(r) for r in conn.execute(
                "select * from item_event where item_id = ? order by id",
                (item_id,),
            ).fetchall()
        ]
        return item


@app.get("/api/health")
def health() -> dict:
    """What the header in the interface reads. Worth having: "which model am I
    actually talking to" is the first question when a demo misbehaves."""
    provider = llm.active_provider()
    return {
        "ok": True,
        "llm": "stub" if provider == "stub" else "live",
        "provider": provider,
        "model": llm.active_model(),
    }


# --- the page -------------------------------------------------------------
# Mounted last so the API routes above win.

@app.get("/")
def index() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")


app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
