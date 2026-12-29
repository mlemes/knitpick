"""Pinecone over Fly's in-VM gateway. No provider credentials or public API URLs."""

import json
import re
import subprocess
import time
from functools import lru_cache
from http.client import HTTPConnection, HTTPException

INDEX = "knitpick-v1"
NAMESPACE = "repairs"
QUERY = f"/indexes/{INDEX}/query"


class ConnectorError(RuntimeError):
    """A safe failure to show without the provider's response body."""


@lru_cache(maxsize=1)
def _prefix():
    try:
        output = subprocess.check_output(
            ["sprite-env", "connectors", "find", "pinecone"],
            timeout=3,
            stderr=subprocess.DEVNULL,
        )
        result = json.loads(output)
        url = result["connector"]["gateway_base_url"]
        match = re.fullmatch(r"http://sprite\.internal(/v1/gateway/pinecone/[\w-]+)/?", url)
        if result["match"] == "connected" and match:
            return match[1]
    except (KeyError, TypeError, ValueError, OSError, subprocess.SubprocessError):
        pass
    raise ConnectorError("Check the Pinecone connector and this Sprite's access policy.")


def request(path, payload=None):
    """Call a fixed internal host. Never follow redirects or log response bodies."""
    target = _prefix() + path
    body = None if payload is None else json.dumps(payload, allow_nan=False)
    # Allow a cold query more time on retry. Never retry administrative writes.
    timeouts = (4, 9) if path == QUERY else (20,)
    for attempt, timeout in enumerate(timeouts):
        client = HTTPConnection("sprite.internal", timeout=timeout)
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
            response = client.getresponse()
            status = response.status
            if 200 <= status < 300:
                raw = response.read(131073)
                if len(raw) <= 131072:
                    data = json.loads(raw)
                    if isinstance(data, dict):
                        return data
                raise ConnectorError("Unexpected Pinecone response.")
            if status != 429 and status < 500:
                raise ConnectorError(f"Pinecone refused the request (HTTP {status}).")
        except (OSError, HTTPException, ValueError):
            pass
        finally:
            client.close()
        if attempt + 1 < len(timeouts):
            time.sleep(0.25)
    raise ConnectorError("Pinecone is temporarily unavailable. Try again.")


def query(vector, filters, k):
    """Only the agent creates the query. The browser cannot choose the index or filters."""
    result = request(
        QUERY,
        {
            "namespace": NAMESPACE,
            "vector": vector,
            "topK": k,
            "filter": {key: {"$eq": value} for key, value in filters.items()},
            "includeMetadata": False,
            "includeValues": False,
        },
    )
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
