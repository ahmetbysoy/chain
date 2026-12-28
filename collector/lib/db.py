"""Supabase PostgREST istemcisi (stdlib). psycopg/asyncpg YOK.

Yazma: service_role key (sadece Actions secret'ında, tarayıcıya asla gitmez).
Okuma: RLS + anon key.
DRY_RUN modunda hiçbir istek gitmez, sadece sayım/sample basar.
"""
import urllib.parse

from ..config import DRY_RUN, SUPABASE_KEY, SUPABASE_URL, log
from .http import fetch_json


class Db:
    def __init__(self, url=None, key=None, dry_run=None):
        self.url = (url or SUPABASE_URL).rstrip("/")
        self.key = key or SUPABASE_KEY
        self.dry_run = DRY_RUN if dry_run is None else dry_run
        self.stats = {}

    # ---------- internal ----------
    def _headers(self, extra=None):
        h = {"apikey": self.key, "authorization": f"Bearer {self.key}"}
        if extra:
            h.update(extra)
        return h

    def _rest(self, path):
        return f"{self.url}/rest/v1/{path}"

    def _count(self, name, n=1, sample=None):
        self.stats[name] = self.stats.get(name, 0) + n
        if sample is not None:
            log(f"  [dry-run] {name} +{n} sample={str(sample)[:180]}")

    # ---------- read ----------
    def select(self, table, params=None, limit=None):
        if self.dry_run:
            self._count(f"select:{table}")
            return []
        q = dict(params or {})
        if limit:
            q["limit"] = str(limit)
        url = self._rest(table) + ("?" + urllib.parse.urlencode(q) if q else "")
        return fetch_json(url, headers=self._headers()) or []

    # ---------- write ----------
    def upsert(self, table, rows, on_conflict=None, chunk=400, label=None):
        rows = [r for r in rows if r]
        if not rows:
            return 0
        name = label or f"upsert:{table}"
        if self.dry_run:
            self._count(name, len(rows), rows[0])
            return len(rows)
        q = {"on_conflict": on_conflict} if on_conflict else {}
        url = self._rest(table) + ("?" + urllib.parse.urlencode(q) if q else "")
        headers = self._headers({"prefer": "resolution=merge-duplicates,return=minimal"})
        sent = 0
        for i in range(0, len(rows), chunk):
            part = rows[i : i + chunk]
            fetch_json(url, payload=part, headers=headers)
            sent += len(part)
        self.stats[name] = self.stats.get(name, 0) + sent
        return sent

    def insert_ignore(self, table, rows, on_conflict=None, chunk=400, label=None):
        """Conflict'te sessizce yoksay (ingest_ledger için). Gerçekten eklenen satır sayısını döner."""
        rows = [r for r in rows if r]
        if not rows:
            return 0
        name = label or f"insert:{table}"
        if self.dry_run:
            self._count(name, len(rows), rows[0])
            return len(rows)
        q = {"on_conflict": on_conflict, "select": "*"} if on_conflict else {"select": "*"}
        url = self._rest(table) + "?" + urllib.parse.urlencode(q)
        headers = self._headers({"prefer": "resolution=ignore-duplicates,return=representation"})
        added = 0
        for i in range(0, len(rows), chunk):
            res = fetch_json(url, payload=rows[i : i + chunk], headers=headers) or []
            added += len(res)
        self.stats[name] = self.stats.get(name, 0) + added
        return added

    def rpc(self, fn, args, chunk=None, chunk_key=None):
        if self.dry_run:
            self._count(f"rpc:{fn}", 1, args)
            return None
        return fetch_json(self._rest(f"rpc/{fn}"), payload=args, headers=self._headers({"prefer": "return=minimal"}))

    def summary(self):
        return dict(sorted(self.stats.items()))
