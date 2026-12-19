"""Masked operational telemetry for the admin dashboard.

Rows hold metadata only: no question text, answer text, session or browser
identifiers. Public AU source URLs and chunk IDs are kept for retrieval analytics.
Benchmark runs never write here; they use the evaluation store.
"""

from datetime import timedelta
import json
from pathlib import Path
from threading import Lock

from .sqlite_util import connect, iso, migrate, utc_now

MIGRATIONS = [
    (1, (
        """CREATE TABLE chat_requests (
            id TEXT PRIMARY KEY NOT NULL,
            created_at TEXT NOT NULL,
            provider TEXT NOT NULL,
            model TEXT NOT NULL,
            snapshot_id TEXT NOT NULL,
            requested_locale TEXT NOT NULL,
            language TEXT,
            path TEXT,
            outcome TEXT NOT NULL CHECK (outcome IN ('ok', 'error')),
            error_code TEXT,
            verification TEXT NOT NULL,
            withheld_json TEXT NOT NULL,
            draft_claims_withheld INTEGER NOT NULL,
            has_session INTEGER NOT NULL,
            sensitive_input INTEGER NOT NULL,
            topic TEXT NOT NULL,
            first_answer_ms INTEGER,
            full_answer_ms INTEGER,
            retrieval_ms INTEGER,
            search_count INTEGER NOT NULL,
            search_failures INTEGER NOT NULL,
            retrieved_count INTEGER NOT NULL,
            top5_urls_json TEXT NOT NULL,
            cited_urls_json TEXT NOT NULL,
            cited_ranks_json TEXT NOT NULL,
            claim_count INTEGER NOT NULL,
            citation_count INTEGER NOT NULL,
            followup_count INTEGER NOT NULL
        )""",
        'CREATE INDEX chat_requests_created ON chat_requests(created_at)',
        'CREATE INDEX chat_requests_language_created ON chat_requests(language, created_at)',
        """CREATE TABLE security_events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            created_at TEXT NOT NULL,
            request_id TEXT NOT NULL,
            category TEXT NOT NULL,
            action TEXT NOT NULL CHECK (action IN ('blocked', 'answered', 'masked')),
            path TEXT,
            language TEXT
        )""",
        'CREATE INDEX security_events_created ON security_events(created_at)',
        'CREATE INDEX security_events_category_created ON security_events(category, created_at)',
        """CREATE TABLE http_requests (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            created_at TEXT NOT NULL,
            route TEXT NOT NULL,
            method TEXT NOT NULL,
            status INTEGER NOT NULL,
            duration_ms INTEGER NOT NULL
        )""",
        'CREATE INDEX http_requests_created ON http_requests(created_at)',
    )),
]

CHAT_COLUMNS = (
    'id', 'created_at', 'provider', 'model', 'snapshot_id', 'requested_locale', 'language', 'path',
    'outcome', 'error_code', 'verification', 'withheld_json', 'draft_claims_withheld', 'has_session',
    'sensitive_input', 'topic', 'first_answer_ms', 'full_answer_ms', 'retrieval_ms', 'search_count',
    'search_failures', 'retrieved_count', 'top5_urls_json', 'cited_urls_json', 'cited_ranks_json',
    'claim_count', 'citation_count', 'followup_count',
)
MAX_ROWS = 200_000


class TelemetryStore:
    def __init__(self, path: Path, *, retention_days=90):
        migrate(path, MIGRATIONS)
        self.path = path
        self.retention_days = retention_days
        self._writes = 0
        self._lock = Lock()

    def record_chat(self, row: dict, security_events=()):
        values = {**row}
        for key in ('withheld', 'top5_urls', 'cited_urls', 'cited_ranks'):
            values[key + '_json'] = json.dumps(values.pop(key, []))
        with connect(self.path) as db:
            db.execute(f'INSERT INTO chat_requests ({",".join(CHAT_COLUMNS)}) VALUES '
                       f'({",".join("?" * len(CHAT_COLUMNS))})', [values[key] for key in CHAT_COLUMNS])
            db.executemany(
                'INSERT INTO security_events (created_at, request_id, category, action, path, language) '
                'VALUES (?, ?, ?, ?, ?, ?)',
                [(values['created_at'], values['id'], event['category'], event['action'],
                  values['path'], values['language']) for event in security_events])
        self._maybe_prune()

    def record_http(self, route, method, status, duration_ms):
        with connect(self.path) as db:
            db.execute('INSERT INTO http_requests (created_at, route, method, status, duration_ms) '
                       'VALUES (?, ?, ?, ?, ?)', (iso(), route, method, int(status), int(duration_ms)))
        self._maybe_prune()

    def _maybe_prune(self):
        with self._lock:
            self._writes += 1
            if self._writes % 200 != 1:
                return
        self.prune()

    def prune(self):
        cutoff = iso(utc_now() - timedelta(days=self.retention_days))
        with connect(self.path) as db:
            for table in ('chat_requests', 'security_events', 'http_requests'):
                db.execute(f'DELETE FROM {table} WHERE created_at < ?', (cutoff,))

    def chat_rows(self, since: str | None):
        query = f'SELECT {",".join(CHAT_COLUMNS)} FROM chat_requests'
        params = ()
        if since:
            query += ' WHERE created_at >= ?'
            params = (since,)
        query += ' ORDER BY created_at DESC LIMIT ?'
        with connect(self.path) as db:
            rows = db.execute(query, (*params, MAX_ROWS)).fetchall()
        result = []
        for row in rows:
            item = dict(row)
            for key in ('withheld', 'top5_urls', 'cited_urls', 'cited_ranks'):
                item[key] = json.loads(item.pop(key + '_json'))
            result.append(item)
        return result

    def security_rows(self, since: str | None, *, limit=None, offset=0):
        query = 'SELECT id, request_id, created_at, category, action, path, language FROM security_events'
        params = []
        if since:
            query += ' WHERE created_at >= ?'
            params.append(since)
        query += ' ORDER BY created_at DESC, id DESC'
        if limit is not None:
            query += ' LIMIT ? OFFSET ?'
            params += [limit, offset]
        with connect(self.path) as db:
            return [dict(row) for row in db.execute(query, params)]

    def security_count(self, since: str | None):
        query = 'SELECT COUNT(*) FROM security_events' + (' WHERE created_at >= ?' if since else '')
        with connect(self.path) as db:
            return db.execute(query, (since,) if since else ()).fetchone()[0]

    def http_rows(self, since: str):
        with connect(self.path) as db:
            return [dict(row) for row in db.execute(
                'SELECT created_at, route, method, status, duration_ms FROM http_requests '
                'WHERE created_at >= ? ORDER BY created_at DESC LIMIT ?', (since, MAX_ROWS))]

    def last_request_at(self):
        with connect(self.path) as db:
            row = db.execute('SELECT MAX(created_at) FROM chat_requests').fetchone()
        return row[0]
