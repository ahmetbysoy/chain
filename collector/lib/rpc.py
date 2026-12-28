"""Multi-endpoint JSON-RPC + adaptif getLogs (public RPC limitlerine dayanıklı)."""
import time

from ..config import RPC_URLS, log
from .http import HttpError, fetch_json


class Rpc:
    def __init__(self, urls=None):
        self.urls = list(urls or RPC_URLS)
        if not self.urls:
            raise RuntimeError("RPC endpoint yok (assets.json chain.rpc)")
        self.i = 0
        self._id = 0

    # ---------- core ----------
    def _next_id(self):
        self._id += 1
        return self._id

    def _rotate(self):
        self.i = (self.i + 1) % len(self.urls)

    def call(self, method, params, retries=None):
        retries = retries if retries is not None else max(3, len(self.urls) * 2)
        err = None
        for attempt in range(retries):
            url = self.urls[self.i]
            try:
                res = fetch_json(
                    url,
                    payload={"jsonrpc": "2.0", "id": self._next_id(), "method": method, "params": params},
                    retries=1,
                )
                if isinstance(res, dict) and res.get("error"):
                    err = res["error"]
                    raise RuntimeError(f"{url} :: {err}")
                return res.get("result") if isinstance(res, dict) else res
            except (HttpError, RuntimeError, Exception) as exc:  # endpoint degistir
                err = exc
                self._rotate()
                time.sleep(0.35 * (attempt + 1))
        raise RuntimeError(f"RPC {method} başarısız: {err}")

    def batch(self, calls):
        """[(method, params), ...] -> [result, ...]; batch desteklenmezse sırayla."""
        payload = [
            {"jsonrpc": "2.0", "id": self._next_id(), "method": m, "params": p} for m, p in calls
        ]
        try:
            res = fetch_json(self.urls[self.i], payload=payload, retries=2)
            if isinstance(res, list):
                out = {}
                for item in res:
                    if isinstance(item, dict):
                        out[item.get("id")] = item.get("result")
                return [out.get(p["id"]) for p in payload]
        except Exception:
            pass
        return [self.call(m, p) for m, p in calls]

    # ---------- convenience ----------
    def head(self):
        return int(self.call("eth_blockNumber", []), 16)

    def eth_call(self, to, data):
        return self.call("eth_call", [{"to": to, "data": data}, "latest"])

    def block_timestamps(self, numbers):
        """{block: unix_ts}. Batch + fallback."""
        numbers = sorted(set(numbers))
        out = {}
        for i in range(0, len(numbers), 40):
            chunk = numbers[i : i + 40]
            res = self.batch([("eth_getBlockByNumber", [hex(n), False]) for n in chunk])
            for n, block in zip(chunk, res):
                if isinstance(block, dict) and block.get("timestamp"):
                    out[n] = int(block["timestamp"], 16)
        missing = [n for n in numbers if n not in out]
        for n in missing:
            block = self.call("eth_getBlockByNumber", [hex(n), False])
            if isinstance(block, dict) and block.get("timestamp"):
                out[n] = int(block["timestamp"], 16)
        return out

    def get_logs(self, address, topics, start_block, end_block, chunk=800):
        """Adaptif aralık: hata gelirse chunk'ı yarıya indirir. [(log, ...), ...]"""
        logs = []
        cur = start_block
        while cur <= end_block:
            stop = min(cur + chunk - 1, end_block)
            for attempt in range(7):
                try:
                    res = self.call(
                        "eth_getLogs",
                        [{"address": address, "topics": topics, "fromBlock": hex(cur), "toBlock": hex(stop)}],
                    )
                    logs.extend(res or [])
                    break
                except Exception as exc:
                    if attempt >= 6:
                        raise
                    # aralık çok büyük / limit -> küçült
                    chunk = max(100, chunk // 2)
                    stop = min(cur + chunk - 1, end_block)
                    log(f"    getLogs daraltıldı -> chunk={chunk} ({str(exc)[:80]})")
                    time.sleep(0.3)
            cur = stop + 1
        return logs
