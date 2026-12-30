"""Pinecone over Fly's in-VM gateway. No provider credentials or public API URLs."""

import json
import logging
import random
import re
import socket
import subprocess
import time
from contextlib import contextmanager
from contextvars import ContextVar
from functools import lru_cache
from http.client import HTTPConnection as _HTTPConnection
from http.client import HTTPException
from queue import Empty, SimpleQueue
from threading import BoundedSemaphore, Thread

INDEX = "knitpick-v1"
NAMESPACE = "repairs"
QUERY = f"/indexes/{INDEX}/query"
QUERY_BUDGET = 10.0
DISCOVERY_TIMEOUT = 3
ADMIN_TIMEOUT = 20
UNAVAILABLE = "Pinecone is temporarily unavailable. Try again."
LOG = logging.getLogger("uvicorn.error")
_query_deadline: ContextVar[float | None] = ContextVar("query_deadline", default=None)
_hedge_permits = BoundedSemaphore(12)


class ConnectorError(RuntimeError):
    """A safe failure to show without the provider's response body."""


class _UnexpectedResponse(ConnectorError):
    """A successful HTTP response with an unusable body."""


@contextmanager
def query_deadline(deadline):
    """Limit all queries in one worker without changing the three-argument query API."""
    token = _query_deadline.set(deadline)
    try:
        yield
    finally:
        _query_deadline.reset(token)


def _remaining(deadline):
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise TimeoutError
    return remaining


class _DeadlineSocket(socket.socket):
    def __init__(self, family, kind, protocol, deadline):
        super().__init__(family, kind, protocol)
        self.deadline = deadline

    def sendall(self, data, flags=0):
        self.settimeout(_remaining(self.deadline))
        super().sendall(data, flags)

    def recv_into(self, buffer, nbytes=0, flags=0):
        # HTTPResponse reads through socket.makefile(), which calls recv_into.
        self.settimeout(_remaining(self.deadline))
        return super().recv_into(buffer, nbytes, flags)


class HTTPConnection(_HTTPConnection):
    """Apply one deadline to address attempts, writes, headers and body reads."""

    deadline: float

    def connect(self):
        error = OSError("Gateway has no address.")
        for family, kind, protocol, _, address in socket.getaddrinfo(
            self.host, self.port, type=socket.SOCK_STREAM
        ):
            timeout = _remaining(self.deadline)
            sock = _DeadlineSocket(family, kind, protocol, self.deadline)
            try:
                sock.settimeout(timeout)
                sock.connect(address)
                sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            except OSError as exc:
                sock.close()
                error = exc
            else:
                self.sock = sock
                return
        raise error


@lru_cache(maxsize=1)
def _prefix():
    try:
        deadline = _query_deadline.get()
        output = subprocess.check_output(
            ["sprite-env", "connectors", "find", "pinecone"],
            timeout=DISCOVERY_TIMEOUT
            if deadline is None
            else min(DISCOVERY_TIMEOUT, _remaining(deadline)),
            stderr=subprocess.DEVNULL,
        )
        result = json.loads(output)
        url = result["connector"]["gateway_base_url"]
        match = re.fullmatch(r"http://sprite\.internal(/v1/gateway/pinecone/[\w-]+)/?", url)
        if result["match"] == "connected" and match:
            return match[1]
    except (TimeoutError, subprocess.TimeoutExpired):
        raise TimeoutError from None
    except (KeyError, TypeError, ValueError, OSError, RecursionError, subprocess.SubprocessError):
        pass
    raise ConnectorError("Check the Pinecone connector and this Sprite's access policy.")


def _attempt(target, body, timeout, deadline, attempt):
    start = time.monotonic()
    client = HTTPConnection("sprite.internal", timeout=timeout)
    client.deadline = min(start + timeout, deadline)
    response = None
    stage, outcome = "connect_write", "error"
    try:
        client.request(
            "POST" if body else "GET",
            target,
            body,
            {
                "Content-Type": "application/json",
                "X-Pinecone-Api-Version": "2025-10",
            },
        )
        stage = "headers"
        response = client.getresponse()
        status = response.status
        if status == 429 or status >= 500:
            outcome = "retryable_status"
            return None
        if not 200 <= status < 300:
            outcome = "refused"
            raise ConnectorError(f"Pinecone refused the request (HTTP {status}).")
        stage = "body"
        raw = response.read(131073)
        _remaining(client.deadline)
        stage = "decode"
        if len(raw) <= 131072:
            # A truncated upstream body can appear as malformed JSON. The caller's
            # bounded query retry also covers this failure.
            data = json.loads(raw)
            _remaining(client.deadline)
            if isinstance(data, dict):
                outcome = "ok"
                return data
        raise _UnexpectedResponse("Unexpected Pinecone response.")
    except TimeoutError:
        outcome = "timeout"
    except (OSError, HTTPException, ValueError, RecursionError):
        pass
    finally:
        if response is not None:
            response.close()
        client.close()
        LOG.info(
            "Pinecone gateway stage=%s attempt=%d outcome=%s elapsed_ms=%d",
            stage,
            attempt,
            outcome,
            round((time.monotonic() - start) * 1000),
        )


def _discover(path, start):
    discovery = "error"
    try:
        target = _prefix() + path
        discovery = "ok"
        return target
    except TimeoutError:
        discovery = "timeout"
        raise
    finally:
        LOG.info(
            "Pinecone gateway stage=discovery outcome=%s elapsed_ms=%d",
            discovery,
            round((time.monotonic() - start) * 1000),
        )


def request(path, payload=None):
    """Call a fixed internal host. Never follow redirects or log response bodies."""
    start = time.monotonic()
    is_query = path == QUERY
    shared_deadline = _query_deadline.get() if is_query else None
    deadline = (
        shared_deadline
        if shared_deadline is not None
        else start + (QUERY_BUDGET if is_query else DISCOVERY_TIMEOUT + ADMIN_TIMEOUT)
    )
    if deadline <= start:
        raise TimeoutError
    target = _discover(path, start)
    body = None if payload is None else json.dumps(payload, allow_nan=False)
    # Context-scoped queries use short bounded retries. Keep the standalone
    # query policy for v1 and never retry administrative writes.
    scoped_query = is_query and shared_deadline is not None
    timeouts: tuple[int, ...]
    if scoped_query:
        timeouts = (3, 3, 3)
    elif is_query:
        timeouts = (4, 9)
    else:
        timeouts = (ADMIN_TIMEOUT,)
    for attempt, timeout in enumerate(timeouts, start=1):
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            break
        result = _attempt(target, body, min(timeout, remaining), deadline, attempt)
        if result is not None:
            if shared_deadline is not None:
                _remaining(shared_deadline)
            return result
        if attempt < len(timeouts):
            if scoped_query and deadline - time.monotonic() <= 0:
                break
            pause = random.uniform(0.10, 0.25) if scoped_query else 0.25
            if deadline - time.monotonic() <= pause:
                break
            time.sleep(pause)
    raise ConnectorError(UNAVAILABLE)


def query(vector, filters, k):
    """Only the agent creates the query. The browser cannot choose the index or filters."""
    result = request(QUERY, _query_payload(vector, filters, k))
    return _parse_matches(result, k)


def _query_payload(vector, filters, k):
    return {
        "namespace": NAMESPACE,
        "vector": vector,
        "topK": k,
        "filter": {key: {"$eq": value} for key, value in filters.items()},
        "includeMetadata": False,
        "includeValues": False,
    }


def _parse_matches(result, k):
    matches = result.get("matches")
    if (
        isinstance(matches, list)
        and len(matches) == k
        and all(isinstance(m, dict) and isinstance(m.get("id"), str) for m in matches)
    ):
        ids = [m["id"] for m in matches]
        if len(set(ids)) == k:
            return ids
    raise ConnectorError("Pinecone returned an incomplete match set. Check the index.")


def hedged_query(vector, filters, k, *, deadline, validate, search):
    """Race three bounded physical attempts, returning the first locally valid result."""
    started = time.monotonic()
    if deadline <= started:
        raise TimeoutError
    body = json.dumps(_query_payload(vector, filters, k), allow_nan=False)
    with query_deadline(deadline):
        target = _discover(QUERY, time.monotonic())
    discovered = time.monotonic()
    launches = (discovered, discovered + 0.5, discovered + 1.5)
    completed: SimpleQueue[tuple[int, str, list[str] | None]] = SimpleQueue()
    permits = _hedge_permits
    pending = 0
    next_launch = 0

    def log(attempt, event):
        LOG.info(
            "hedge search=%d attempt=%d event=%s elapsed_ms=%d",
            search,
            attempt,
            event,
            round((time.monotonic() - started) * 1000),
        )

    def physical(attempt):
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return "expired", None
        try:
            result = _attempt(target, body, min(3, remaining), deadline, attempt)
        except _UnexpectedResponse:
            return "invalid", None
        except ConnectorError:
            return "refused", None
        except (OSError, HTTPException, json.JSONDecodeError, UnicodeDecodeError, RecursionError):
            return "retryable", None
        if result is None:
            return "retryable", None
        try:
            ids = _parse_matches(result, k)
        except ConnectorError:
            return "invalid", None
        try:
            return ("valid", ids) if validate(ids, filters) else ("invalid", None)
        except (ConnectorError, ValueError):
            return "retryable", None

    def run(attempt):
        event = "retryable"
        ids: list[str] | None = None
        try:
            log(attempt, "start")
            event, ids = physical(attempt)
            if time.monotonic() >= deadline:
                event, ids = "expired", None
            log(attempt, event)
        finally:
            permits.release()
            completed.put((attempt, event, ids))

    while pending or next_launch < len(launches):
        now = time.monotonic()
        if now >= deadline:
            raise TimeoutError
        wake = min(deadline, launches[next_launch]) if next_launch < len(launches) else deadline
        try:
            # A zero timeout still consumes a ready result before a scheduled launch.
            attempt, event, ids = completed.get(timeout=max(0, wake - now))
        except Empty:
            if next_launch == len(launches) or time.monotonic() >= deadline:
                raise TimeoutError from None
            attempt = next_launch + 1
            next_launch += 1
            if permits.acquire(blocking=False):
                try:
                    Thread(target=run, args=(attempt,), name="pinecone-hedge").start()
                except (RuntimeError, OSError):
                    permits.release()
                else:
                    pending += 1
        else:
            pending -= 1
            if event == "refused":
                break
            if event == "valid":
                _remaining(deadline)
                log(attempt, "winner")
                return ids
    _remaining(deadline)
    raise ConnectorError(UNAVAILABLE)
