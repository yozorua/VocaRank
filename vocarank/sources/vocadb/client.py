"""A polite VocaDB API client.

VocaDB blocked this server in October 2026 for sending ~99k requests a day in bursts, with no
User-Agent, and for continuing after the 403s. This client is built so that cannot happen again:

  * Off unless VOCADB_API_ENABLED is set (vocarank.config).
  * One request at a time, at least VOCADB_MIN_INTERVAL_S apart (default 1 s), with an
    identifying User-Agent.
  * Budgets: VOCADB_RUN_BUDGET per run (150; with one run an hour this also keeps the requests
    spread over the day). Every request is counted per UTC day in sync_state ('vocadb_budget'),
    shared by all processes; VOCADB_DAILY_BUDGET caps that count if set (default 0 = no cap).
  * 403 or 429 stops everything: the client records 'vocadb_blocked' in sync_state (until
    Retry-After, or 24 h) and refuses all requests until then, in every process.
  * Each URL is requested at most once per client (a run): repeated calls use the cached answer.
  * 404 is an answer (the entry was deleted), not an error. Timeouts and 5xx are retried at most
    twice, with backoff, and count against the budget.
"""
import json
import time
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Optional
from urllib.parse import urlencode

import requests

from vocarank import config


class VocaDBUnavailable(Exception):
    """The client must not (or can no longer) send requests in this run."""


class VocaDBBlocked(VocaDBUnavailable):
    """VocaDB answered 403/429: stop now, and stay stopped until `until`."""


class BudgetExhausted(VocaDBUnavailable):
    pass


NOT_FOUND = object()   # cached marker for 404 answers


class VocaDBClient:
    def __init__(self, conn, session: Optional[requests.Session] = None, *, enabled: Optional[bool] = None,
                 run_budget: Optional[int] = None, daily_budget: Optional[int] = None,
                 min_interval_s: Optional[float] = None, log=print):
        self.conn = conn
        self.enabled = config.VOCADB_API_ENABLED if enabled is None else enabled
        self.run_budget = config.VOCADB_RUN_BUDGET if run_budget is None else run_budget
        self.daily_budget = config.VOCADB_DAILY_BUDGET if daily_budget is None else daily_budget
        self.min_interval_s = config.VOCADB_MIN_INTERVAL_S if min_interval_s is None else min_interval_s
        self.session = session or requests.Session()
        self.session.headers.update({'User-Agent': config.VOCADB_USER_AGENT, 'Accept': 'application/json'})
        self.log = log
        self.requests_sent = 0
        self._cache: Dict[str, Any] = {}
        self._last_request = 0.0

    # ---- shared state in sync_state ---------------------------------------------------------

    def _state(self, key: str) -> Optional[dict]:
        with self.conn.cursor() as cur:
            cur.execute("SELECT value FROM sync_state WHERE key = %s", (key,))
            row = cur.fetchone()
        self.conn.commit()
        return row[0] if row else None

    def _set_state(self, key: str, value: dict):
        with self.conn.cursor() as cur:
            cur.execute("""INSERT INTO sync_state (key, value, updated_at) VALUES (%s, %s, now())
                           ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value, updated_at = now()""",
                        (key, json.dumps(value)))
        self.conn.commit()

    def blocked_until(self) -> Optional[datetime]:
        state = self._state('vocadb_blocked')
        if not state:
            return None
        until = datetime.fromisoformat(state['until'])
        return until if until > datetime.now(timezone.utc) else None

    def _count_request(self):
        """Count one request for today (shared by all processes); raises if a daily cap is set and used."""
        today = datetime.now(timezone.utc).date().isoformat()
        with self.conn.cursor() as cur:
            cur.execute("""
                INSERT INTO sync_state (key, value, updated_at) VALUES ('vocadb_budget', %s, now())
                ON CONFLICT (key) DO UPDATE SET
                    value = CASE WHEN sync_state.value->>'day' = %s
                                 THEN jsonb_set(sync_state.value, '{count}', to_jsonb((sync_state.value->>'count')::int + 1))
                                 ELSE EXCLUDED.value END,
                    updated_at = now()
                RETURNING (value->>'count')::int
            """, (json.dumps({'day': today, 'count': 1}), today))
            count = cur.fetchone()[0]
        self.conn.commit()
        if self.daily_budget and count > self.daily_budget:
            raise BudgetExhausted(f"daily budget of {self.daily_budget} VocaDB requests used")

    # ---- requests ---------------------------------------------------------------------------

    def check_available(self):
        if not self.enabled:
            raise VocaDBUnavailable("VocaDB API disabled (VOCADB_API_ENABLED is off)")
        until = self.blocked_until()
        if until:
            raise VocaDBBlocked(f"VocaDB blocked us; not sending requests until {until.isoformat()}")

    def get(self, path: str, params: Optional[dict] = None):
        """GET {base}/{path}?params. Returns the JSON answer, or NOT_FOUND for a 404."""
        url = f"{config.VOCADB_API_BASE}/{path.lstrip('/')}"
        if params:
            url += '?' + urlencode(params)
        if url in self._cache:
            return self._cache[url]
        self.check_available()
        for attempt in range(3):
            if self.requests_sent >= self.run_budget:
                raise BudgetExhausted(f"run budget of {self.run_budget} VocaDB requests used")
            self._count_request()
            wait = self._last_request + self.min_interval_s - time.monotonic()
            if wait > 0:
                time.sleep(wait)
            self._last_request = time.monotonic()
            self.requests_sent += 1
            try:
                r = self.session.get(url, timeout=30)
            except requests.RequestException as e:
                self.log(f"VocaDB request failed ({e.__class__.__name__}): {url}")
                time.sleep(5 * (attempt + 1))
                continue
            if r.status_code == 200:
                self._cache[url] = r.json()
                return self._cache[url]
            if r.status_code == 404:
                self._cache[url] = NOT_FOUND
                return NOT_FOUND
            if r.status_code in (403, 429):
                retry_after = r.headers.get('Retry-After')
                seconds = int(retry_after) if retry_after and retry_after.isdigit() else 24 * 3600
                until = datetime.now(timezone.utc) + timedelta(seconds=seconds)
                self._set_state('vocadb_blocked', {'until': until.isoformat(), 'status': r.status_code,
                                                   'at': datetime.now(timezone.utc).isoformat(), 'url': url})
                self.log(f"VocaDB answered {r.status_code}: stopping all requests until {until.isoformat()}")
                raise VocaDBBlocked(f"HTTP {r.status_code}")
            self.log(f"VocaDB HTTP {r.status_code} (attempt {attempt + 1}): {url}")
            time.sleep(5 * (attempt + 1))
        raise VocaDBUnavailable(f"VocaDB did not answer after 3 attempts: {url}")
