"""One service, one bounded receipt store, no remote code or model uploads."""

import argparse
import asyncio
import hashlib
import ipaddress
import json
import logging
import math
import re
import secrets
import sqlite3
import time
from collections import deque
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

import uvicorn
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.concurrency import run_in_threadpool
from starlette.requests import ClientDisconnect

from . import engine, gateway, suite

MAX_RECEIPTS = 2000
MAX_PER_SESSION = 12
MAX_PER_SOURCE = 30
MAX_SESSION_FAILURES = 24
MAX_SOURCE_FAILURES = 60
MAX_SUITE_GETS_PER_SOURCE = 60
MAX_SUITE_GETS = 240
SUITE_GET_WINDOW = 60
REVIEW_SAVE_RESERVE = 0.25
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

    def put(self, rid, session, body, *, existing_cookie=False):
        with closing(sqlite3.connect(self.path, timeout=2)) as db, db:
            if existing_cookie:
                suite.SuiteStore.protect_legacy_enrollment(db, session)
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


def error(status, message, *, retry_after=5):
    headers = {"Retry-After": str(retry_after)} if status in (429, 503) else {}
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


def review_origin(request):
    headers = request.headers
    hosts = headers.getlist("host")
    if len(hosts) != 1 or not re.fullmatch(
        r"(?:[A-Za-z0-9.-]{1,253}|\[[0-9A-Fa-f:]{2,45}\])(?::[0-9]{1,5})?", hosts[0]
    ):
        raise ValueError
    host = hosts[0].lower()
    hostname = host.split("]")[0] + "]" if host.startswith("[") else host.split(":")[0]
    local = hostname in ("localhost", "127.0.0.1", "[::1]")
    secure = not local or request.scope.get("scheme") == "https"
    origin = ("https://" if secure else "http://") + host
    if headers.getlist("origin") not in ([], [origin]) or headers.getlist("sec-fetch-site") not in (
        [],
        ["same-origin"],
    ):
        raise ValueError
    return secure


def review_cookie(request):
    values = request.headers.getlist("cookie")
    if len(values) > 1 or (values and len(values[0]) > 4096):
        raise ValueError
    tokens = []
    for item in values[0].split(";") if values else ():
        name, _, value = item.strip().partition("=")
        if name == COOKIE:
            tokens.append(value)
    if len(tokens) > 1:
        raise ValueError
    return tokens[0] if tokens and re.fullmatch(r"[A-Za-z0-9_-]{43}", tokens[0]) else ""


def suite_response(revision, receipt, token, secure):
    response = JSONResponse({"revision": revision, "receipt": receipt})
    response.set_cookie(
        COOKIE, token, max_age=suite.RETENTION_SECONDS, httponly=True, secure=secure, samesite="lax"
    )
    return response


async def review_fields(request, length):
    raw = bytearray()
    async with asyncio.timeout(3):
        async for chunk in request.stream():
            if len(raw) + len(chunk) > length:
                raise ValueError
            raw.extend(chunk)
    if len(raw) != length:
        raise ValueError
    pairs = json.loads(raw.decode("utf-8"), object_pairs_hook=list)
    if type(pairs) is not list or len(pairs) != 3 or any(type(item) is not tuple for item in pairs):
        raise ValueError
    fields = dict(pairs)
    if fields.keys() != {"sample", "revision", "action"}:
        raise ValueError
    sample, revision, action = fields["sample"], fields["revision"], fields["action"]
    if (
        type(sample) is not int
        or not 0 <= sample <= 3
        or type(revision) is not int
        or not 0 <= revision <= suite.MAX_REVISION
        or type(action) is not str
        or action not in ("compare", "shape-only", "reset")
    ):
        raise ValueError
    return sample, revision, action


def build_app(db_path, offline=False, *, hedge=False):
    app = FastAPI(openapi_url=None)
    store = ReceiptStore(db_path)
    suites = suite.SuiteStore(db_path)
    suite_gets: deque[tuple[float, bytes]] = deque()
    starts: deque[float] = deque()
    outcomes: deque[tuple[float, str, bytes, bool]] = deque()
    pending: dict[object, tuple[str, bytes]] = {}

    def admit_suite_get(request: Request) -> int:
        # Only the event loop touches this queue, before dispatching any storage work.
        now = time.monotonic()
        while suite_gets and now - suite_gets[0][0] >= SUITE_GET_WINDOW:
            suite_gets.popleft()
        retry_after = 0
        if len(suite_gets) >= MAX_SUITE_GETS:
            retry_after = math.ceil(SUITE_GET_WINDOW - (now - suite_gets[0][0]))
        source = source_bucket(request)
        recent = [start for start, addr in suite_gets if addr == source]
        if len(recent) >= MAX_SUITE_GETS_PER_SOURCE:
            retry_after = max(retry_after, math.ceil(SUITE_GET_WINDOW - (now - recent[0])))
        if not retry_after:
            suite_gets.append((now, source))
        return retry_after

    def reserve(request, session, start):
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
        return reservation

    def release(reservation, job, saving):
        # Only the event loop touches pending. Keep a slot until the worker actually exits.
        exc = None if job.cancelled() else job.exception()
        session, source = pending.pop(reservation)
        saved = saving and not job.cancelled() and exc is None
        outcomes.append((time.monotonic(), session, source, saved))

    def release_when_done(reservation, job, saving):
        if job.done():
            release(reservation, job, saving)
        else:
            job.add_done_callback(lambda done: release(reservation, done, saving))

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

    @app.get("/api/v2/suite")
    async def load_suite(request: Request):
        try:
            secure = review_origin(request)
        except ValueError:
            return error(403, "Open the suite from this site only.")
        try:
            token = review_cookie(request)
        except ValueError:
            return error(400, "Invalid session cookie.")
        if request.scope.get("query_string"):
            return error(400, "The suite takes no query parameters.")
        retry_after = admit_suite_get(request)
        if retry_after:
            return error(
                429, "Too many suite requests. Try again shortly.", retry_after=retry_after
            )
        fresh = secrets.token_urlsafe(32)
        try:
            created, (revision, receipt) = await run_in_threadpool(
                suites.open, session_id(token) if token else None, session_id(fresh)
            )
        except suite.SuiteFull:
            return error(503, "The suite store is full. Reopen a saved suite or try again later.")
        except (sqlite3.Error, ValueError):
            return error(503, "Could not load the suite. Try again.")
        return suite_response(revision, receipt, fresh if created else token, secure)

    @app.post("/api/v2/reviews")
    async def run_review(request: Request):
        try:
            secure = review_origin(request)
        except ValueError:
            return error(403, "Review from this site only.")
        try:
            token = review_cookie(request)
        except ValueError:
            return error(400, "Invalid session cookie.")
        if not token:
            return error(404, "Open the suite in this browser first.")
        if request.scope.get("query_string"):
            return error(400, "Send review parameters in the JSON body.")
        headers = request.headers
        kinds = headers.getlist("content-type")
        if len(kinds) != 1 or not re.fullmatch(
            r"application/json(?:;[ \t]*charset=utf-8)?", kinds[0], re.IGNORECASE
        ):
            return error(415, "Use application/json.")
        lengths = headers.getlist("content-length")
        if (
            len(lengths) != 1
            or not re.fullmatch("[0-9]{1,4}", lengths[0])
            or int(lengths[0]) > 1024
            or "transfer-encoding" in headers
        ):
            return error(413, "Send only the sample, suite revision and action.")
        if "content-encoding" in headers:
            return error(415, "Send uncompressed JSON.")
        try:
            sample, expected, action = await review_fields(request, int(lengths[0]))
        except (TimeoutError, ValueError, RecursionError, ClientDisconnect):
            return error(400, "Choose a valid sample, suite revision and action.")

        session = session_id(token)
        start = time.monotonic()
        deadline = start + gateway.QUERY_BUDGET
        stale = "Reload the suite and check its saved reference before trying again."
        try:
            async with asyncio.timeout(deadline - time.monotonic()):
                previous = await run_in_threadpool(suites.read, session, expected, deadline)
        except suite.SuiteUnavailable:
            return error(404, "Open the suite in this browser first.")
        except suite.StaleRevision:
            return error(409, stale)
        except (sqlite3.Error, ValueError, TimeoutError):
            return error(503, "Could not load the suite. Try again.")
        if action == "shape-only" and previous is None:
            return error(409, stale)
        if expected == suite.MAX_REVISION:
            return error(409, "The suite has reached its revision limit.")

        reservation = reserve(request, session, time.monotonic())
        if isinstance(reservation, JSONResponse):
            return reservation

        def compute():
            if action == "reset":
                return None
            from . import review

            query_limit = deadline - min(REVIEW_SAVE_RESERVE, gateway.QUERY_BUDGET / 4)
            logical_queries = 0

            def query(vector, filters, k):
                nonlocal logical_queries
                suite.check_deadline(query_limit)
                if logical_queries >= 2:
                    raise gateway.ConnectorError("Review query limit exceeded")
                logical_queries += 1
                if hedge and not offline:
                    ids = gateway.hedged_query(
                        vector,
                        filters,
                        k,
                        deadline=query_limit,
                        validate=engine.valid_matches,
                        search=logical_queries,
                    )
                else:
                    ids = gateway.query(vector, filters, k)
                suite.check_deadline(query_limit)
                return ids

            suite.check_deadline(query_limit)
            with gateway.query_deadline(query_limit):
                return review.compare(sample, action, previous, query=None if offline else query)

        saving = False
        job = asyncio.create_task(run_in_threadpool(compute))
        try:
            receipt = await asyncio.wait_for(asyncio.shield(job), deadline - time.monotonic())
            suite.check_deadline(deadline)
            if action != "reset":
                if not isinstance(receipt, dict):
                    raise ValueError("Invalid review receipt")
                version = receipt.get("version")
                if type(version) is not int:
                    raise ValueError("Invalid receipt version")
                if version == 1 and receipt.get("status") in (
                    "baseline_error",
                    "no_flip",
                    "reject",
                ):
                    # Refresh the revision check for a concurrent reset or successful review.
                    job = asyncio.create_task(
                        run_in_threadpool(suites.read, session, expected, deadline)
                    )
                    await asyncio.wait_for(asyncio.shield(job), deadline - time.monotonic())
                    suite.check_deadline(deadline)
                    saving = True
                    return suite_response(expected, receipt, token, secure)
                if version != 2:
                    raise ValueError("Invalid review receipt")
                receipt = dict(receipt, saved_at=datetime.now(UTC).isoformat())
            job = asyncio.create_task(
                run_in_threadpool(suites.save, session, expected, receipt, deadline)
            )
            saving = True
            await asyncio.shield(job)
        except suite.SuiteUnavailable:
            return error(404, "Open the suite in this browser first.")
        except suite.StaleRevision:
            return error(409, stale)
        except (
            ValueError,
            TypeError,
            RecursionError,
            TimeoutError,
            gateway.ConnectorError,
            sqlite3.Error,
        ) as exc:
            LOG.info(
                "Review outcome=error kind=%s elapsed_ms=%d",
                type(exc).__name__,
                round((time.monotonic() - start) * 1000),
            )
            return error(503, "Could not complete this review. Try again.")
        finally:
            release_when_done(reservation, job, saving)
        return suite_response(expected + 1, receipt, token, secure)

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
        existing_cookie = bool(re.fullmatch(r"[A-Za-z0-9_-]{43}", token))
        if not existing_cookie:
            token = secrets.token_urlsafe(32)
        session = session_id(token)
        start = time.monotonic()
        reservation = reserve(request, session, start)
        if isinstance(reservation, JSONResponse):
            return reservation
        saving = False
        deadline = start + gateway.QUERY_BUDGET

        def compute():
            if not offline and time.monotonic() >= deadline:
                raise TimeoutError
            return engine.run(sample, None if offline else gateway.query)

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
            job = asyncio.create_task(
                run_in_threadpool(
                    store.put, result["id"], session, result, existing_cookie=existing_cookie
                )
            )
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
            release_when_done(reservation, job, saving)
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
    parser.add_argument("--hedge", action="store_true")
    parser.add_argument("--db", default="knitpick.sqlite3")
    args = parser.parse_args()
    uvicorn.run(
        build_app(args.db, args.offline, hedge=args.hedge),
        host=args.host,
        port=args.port,
        access_log=False,
        limit_concurrency=64,
        timeout_keep_alive=5,
    )
