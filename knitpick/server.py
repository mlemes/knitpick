"""One service, one bounded receipt store, no remote code or model uploads."""

import argparse
import asyncio
import hashlib
import ipaddress
import json
import logging
import re
import secrets
import sqlite3
import time
from collections import deque
from contextlib import closing
from pathlib import Path

import uvicorn
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.concurrency import run_in_threadpool

from . import engine, gateway

MAX_RECEIPTS = 2000
MAX_PER_SESSION = 12
MAX_PER_SOURCE = 30
MAX_SESSION_FAILURES = 24
MAX_SOURCE_FAILURES = 60
COOKIE = "knitpick_session"
STATIC = Path(__file__).with_name("static")
LOG = logging.getLogger("uvicorn.error")


class ReceiptStore:
    def __init__(self, path):
        self.path = str(path)
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(self.path)) as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.execute(
                "CREATE TABLE IF NOT EXISTS receipts "
                "(id TEXT PRIMARY KEY, session TEXT NOT NULL, body TEXT NOT NULL)"
            )
            db.execute("CREATE INDEX IF NOT EXISTS receipt_owner ON receipts(session)")
            db.commit()

    def put(self, rid, session, body):
        with closing(sqlite3.connect(self.path, timeout=2)) as db, db:
            db.execute(
                "INSERT INTO receipts VALUES (?, ?, ?)",
                (rid, session, json.dumps(body, allow_nan=False)),
            )
            db.execute(
                "DELETE FROM receipts WHERE session=? AND rowid <= "
                "(SELECT rowid FROM receipts WHERE session=? ORDER BY rowid DESC LIMIT 1 OFFSET ?)",
                (session, session, MAX_PER_SESSION),
            )
            db.execute(
                "DELETE FROM receipts WHERE rowid <= "
                "(SELECT rowid FROM receipts ORDER BY rowid DESC LIMIT 1 OFFSET ?)",
                (MAX_RECEIPTS,),
            )

    def get(self, rid, session):
        with closing(sqlite3.connect(self.path, timeout=2)) as db:
            row = db.execute(
                "SELECT body FROM receipts WHERE id=? AND session=?", (rid, session)
            ).fetchone()
        return json.loads(row[0]) if row else None


def error(status, message):
    headers = {"Retry-After": "5"} if status in (429, 503) else {}
    return JSONResponse({"error": message}, status_code=status, headers=headers)


def session_id(token):
    return hashlib.sha256(token.encode()).hexdigest()


def source_bucket(request):
    # A fairness hint only. Missing or ambiguous proxy headers share one budget.
    values = request.headers.getlist("fly-client-ip")
    if len(values) == 1 and len(values[0]) <= 45 and "%" not in values[0]:
        try:
            return hashlib.sha256(ipaddress.ip_address(values[0]).packed).digest()
        except ValueError:
            pass
    return b""


def build_app(db_path, offline=False):
    app = FastAPI(openapi_url=None)
    store = ReceiptStore(db_path)
    starts: deque[float] = deque()
    outcomes: deque[tuple[float, str, bytes, bool]] = deque()
    pending: dict[object, tuple[str, bytes]] = {}

    @app.middleware("http")
    async def protect(request: Request, call_next):
        response = await call_next(request)
        response.headers.update(
            {
                "X-Content-Type-Options": "nosniff",
                "X-Frame-Options": "DENY",
                "Referrer-Policy": "no-referrer",
                "Cache-Control": "no-store",
                "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
                "Content-Security-Policy": "default-src 'self'; script-src 'self'; "
                "style-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'",
            }
        )
        return response

    @app.get("/api/preview")
    def preview(request: Request):
        args = request.query_params.multi_items()
        if len(args) != 1 or args[0][0] != "sample" or not re.fullmatch("[0-3]", args[0][1]):
            return error(400, "Choose a sample from 0 to 3.")
        return {
            "mode": "offline" if offline else "live",
            **engine.preview(int(args[0][1])),
        }

    @app.get("/api/runs/{rid}")
    def load_receipt(rid: str, request: Request):
        token = request.cookies.get(COOKIE, "")
        if token and re.fullmatch(r"[\w-]{32}", rid):
            try:
                saved = store.get(rid, session_id(token))
            except sqlite3.Error:
                return error(503, "Could not load this run. Try again.")
            if saved:
                return saved
        return error(404, "This receipt is unavailable in this browser.")

    @app.post("/api/runs")
    async def run(request: Request):
        headers = request.headers
        # Sprite URLs terminate TLS upstream. Cleartext is only for local preview or a private tunnel.
        host = headers.get("host", "").lower()
        local = request.url.hostname in ("localhost", "127.0.0.1", "::1")
        secure = not local or request.url.scheme == "https"
        origin = ("https://" if secure else "http://") + host
        if (
            headers.get("sec-fetch-site", "same-origin") != "same-origin"
            or headers.get("origin", origin) != origin
        ):
            return error(403, "Run from this site only.")
        if headers.get("content-type", "").split(";")[0].strip().lower() != "application/json":
            return error(415, "Use application/json.")
        length = headers.get("content-length", "")
        if (
            not re.fullmatch("[0-9]{1,4}", length)
            or int(length) > 1024
            or "transfer-encoding" in headers
        ):
            return error(413, "Send only the selected sample.")
        try:
            raw = await asyncio.wait_for(request.body(), timeout=3)
            fields = json.loads(raw.decode("utf-8"), object_pairs_hook=list)
            # Accept exactly one JSON object field, including rejecting duplicate keys.
            if not isinstance(fields, list) or len(fields) != 1 or not isinstance(fields[0], tuple):
                raise ValueError
            key, sample = fields[0]
            if key != "sample" or type(sample) is not int or not 0 <= sample <= 3:
                raise ValueError
        except (TimeoutError, ValueError, RecursionError):
            return error(400, "Choose a sample from 0 to 3.")

        token = request.cookies.get(COOKIE, "")
        if not re.fullmatch(r"[A-Za-z0-9_-]{43}", token):
            token = secrets.token_urlsafe(32)
        session = session_id(token)
        start = time.monotonic()
        source = source_bucket(request)
        while starts and start - starts[0] >= 60:
            starts.popleft()
        while outcomes and start - outcomes[0][0] >= 60:
            outcomes.popleft()
        if len(starts) >= 120:
            return error(429, "The lab is at capacity. Try again in a minute.")
        # Reserve room for either outcome until the run completes.
        session_pending = sum(s == session for s, _ in pending.values())
        source_pending = sum(addr == source for _, addr in pending.values())
        session_successes = sum(saved for _, s, _, saved in outcomes if s == session)
        source_successes = sum(saved for _, _, addr, saved in outcomes if addr == source)
        if session_successes + session_pending >= MAX_PER_SESSION:
            return error(429, "Too many runs in this browser. Wait a minute.")
        if source_successes + source_pending >= MAX_PER_SOURCE:
            return error(429, "Too many runs from this network. Try again in a minute.")
        session_failures = sum(not saved for _, s, _, saved in outcomes if s == session)
        source_failures = sum(not saved for _, _, addr, saved in outcomes if addr == source)
        if session_failures + session_pending >= MAX_SESSION_FAILURES:
            return error(429, "Too many failed runs in this browser. Wait a minute.")
        if source_failures + source_pending >= MAX_SOURCE_FAILURES:
            return error(429, "Too many failed runs from this network. Try again in a minute.")
        if len(pending) >= 4:
            return error(503, "All four needles are busy. Try again in a few seconds.")
        starts.append(start)
        reservation = object()
        pending[reservation] = (session, source)
        saving = False
        deadline = start + gateway.QUERY_BUDGET

        def compute():
            if not offline and time.monotonic() >= deadline:
                raise TimeoutError
            return engine.run(sample, None if offline else gateway.query)

        def finish(job):
            # Only the event loop touches pending. Keep a slot while a timed-out worker exits.
            exc = None if job.cancelled() else job.exception()
            saved = saving and not job.cancelled() and exc is None
            del pending[reservation]
            outcomes.append((time.monotonic(), session, source, saved))

        job = asyncio.create_task(run_in_threadpool(compute))
        try:
            if offline:
                result = await asyncio.shield(job)
            else:
                result = await asyncio.wait_for(asyncio.shield(job), deadline - time.monotonic())
                if time.monotonic() >= deadline:
                    raise TimeoutError
            result = dict(
                result,
                id=secrets.token_urlsafe(24),
                elapsed_ms=round((time.monotonic() - start) * 1000),
            )
            job = asyncio.create_task(run_in_threadpool(store.put, result["id"], session, result))
            saving = True
            await asyncio.shield(job)
        except (TimeoutError, gateway.ConnectorError, engine.InvalidMatch) as exc:
            stage = "deadline" if isinstance(exc, TimeoutError) else "retrieval"
            if isinstance(exc, engine.InvalidMatch):
                stage = "match_verification"
            LOG.info(
                "Run stage=%s outcome=error elapsed_ms=%d",
                stage,
                round((time.monotonic() - start) * 1000),
            )
            if offline:
                return error(503, "The offline sample could not be verified.")
            return error(503, "I couldn’t verify the Pinecone results. Please try again.")
        except sqlite3.Error:
            LOG.info(
                "Run stage=storage outcome=error elapsed_ms=%d",
                round((time.monotonic() - start) * 1000),
            )
            return error(503, "Could not save this run. Try again.")
        finally:
            if job.done():
                finish(job)
            else:
                # A timed out engine result cannot reach storage. Retain its slot until it exits.
                job.add_done_callback(finish)
        response = JSONResponse(result)
        response.set_cookie(
            COOKIE,
            token,
            max_age=2592000,
            httponly=True,
            secure=secure,
            samesite="lax",
        )
        return response

    app.mount("/", StaticFiles(directory=STATIC, html=True))
    return app


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8080)
    parser.add_argument("--offline", action="store_true")
    parser.add_argument("--db", default="knitpick.sqlite3")
    args = parser.parse_args()
    uvicorn.run(
        build_app(args.db, args.offline),
        host=args.host,
        port=args.port,
        access_log=False,
        limit_concurrency=64,
        timeout_keep_alive=5,
    )
