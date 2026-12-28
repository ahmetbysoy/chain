"""Minimal HTTP (stdlib) + retry/backoff. 429/5xx'te bekleyip tekrar dener."""
import json
import socket
import time
import urllib.error
import urllib.request


class HttpError(RuntimeError):
    def __init__(self, status: int, url: str, body: str):
        super().__init__(f"HTTP {status} {url} :: {body[:300]}")
        self.status = status
        self.body = body


def fetch_json(url, payload=None, headers=None, timeout=30, retries=4, backoff=1.6):
    h = {"accept": "application/json", "user-agent": "wfi-collector/1.0"}
    data = None
    if payload is not None:
        data = json.dumps(payload).encode()
        h["content-type"] = "application/json"
    if headers:
        h.update(headers)

    last_exc = None
    for attempt in range(retries):
        try:
            req = urllib.request.Request(url, data=data, headers=h, method="POST" if data else "GET")
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                raw = resp.read()
                return json.loads(raw) if raw else None
        except urllib.error.HTTPError as exc:
            body = exc.read().decode("utf-8", "replace")
            if exc.code in (429, 500, 502, 503, 504) and attempt < retries - 1:
                time.sleep(backoff ** attempt)
                last_exc = HttpError(exc.code, url, body)
                continue
            raise HttpError(exc.code, url, body)
        except (urllib.error.URLError, socket.timeout, TimeoutError, ConnectionError) as exc:
            last_exc = exc
            if attempt < retries - 1:
                time.sleep(backoff ** attempt)
                continue
            raise
    raise last_exc  # pragma: no cover
