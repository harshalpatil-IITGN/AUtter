"""Add history tables without changing existing crawl or publication data."""

from contextlib import closing, contextmanager
from hashlib import sha256
import json
from pathlib import Path
from secrets import token_urlsafe
from uuid import uuid4
import sqlite3
from datetime import datetime, timedelta, timezone

from backend.app.domain.live_snapshot import DATABASE

SCHEMA = (
    """CREATE TABLE IF NOT EXISTS users (
        id TEXT PRIMARY KEY NOT NULL,
        created_at TEXT NOT NULL
    )""",
    """CREATE TABLE IF NOT EXISTS sessions (
        id TEXT PRIMARY KEY NOT NULL,
        user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        title TEXT NOT NULL,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL,
        expires_at TEXT NOT NULL
    )""",
    """CREATE TABLE IF NOT EXISTS interactions (
        id TEXT PRIMARY KEY NOT NULL,
        session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
        request_id TEXT NOT NULL UNIQUE,
        masked_question TEXT NOT NULL,
        verified_answer_json TEXT NOT NULL,
        sources_json TEXT NOT NULL,
        followups_json TEXT NOT NULL,
        created_at TEXT NOT NULL,
        expires_at TEXT NOT NULL
    )""",
    'CREATE INDEX IF NOT EXISTS sessions_user_updated ON sessions(user_id, updated_at)',
    'CREATE INDEX IF NOT EXISTS interactions_session_created ON interactions(session_id, created_at)',
    'CREATE INDEX IF NOT EXISTS sessions_expiry ON sessions(expires_at)',
)


def migrate_history(database: Path):
    with sqlite3.connect(database) as connection:
        connection.execute('PRAGMA foreign_keys=ON')
        connection.execute('BEGIN IMMEDIATE')
        for statement in SCHEMA:
            connection.execute(statement)
        if connection.execute('PRAGMA foreign_key_check').fetchone():
            raise ValueError('Database foreign key validation failed')


RETENTION_DAYS = 90


def context_turn(saved_question, answer):
    """One bounded reference turn from a saved question and its verified answer."""
    from backend.app.domain.request_policy import early_reason
    from backend.app.guardrails.mask import mask_question

    question = mask_question(saved_question)
    if question.sensitive or early_reason(question) or saved_question == '[Sensitive question omitted]':
        return None
    claims = []
    for claim in answer.get('claims', [])[:4]:
        masked = mask_question(claim['text'])
        if not masked.sensitive:
            claims.append(masked.text[:350])
    return {'question': question.text[:600], 'claims': claims}


def now_utc():
    return datetime.now(timezone.utc)


def owner_id(token):
    return sha256(token.encode()).hexdigest() if token and len(token) == 43 else ''


class ChatHistory:
    def __init__(self, database: Path):
        database.parent.mkdir(parents=True, exist_ok=True)
        migrate_history(database)
        self.database = database

    @contextmanager
    def connection(self):
        with closing(sqlite3.connect(self.database)) as db, db:
            db.row_factory = sqlite3.Row
            db.execute('PRAGMA foreign_keys=ON')
            # Expired rows disappear on the next history operation.
            now = now_utc().isoformat()
            db.execute('DELETE FROM interactions WHERE expires_at <= ?', (now,))
            db.execute('DELETE FROM sessions WHERE expires_at <= ?', (now,))
            db.execute("""DELETE FROM users WHERE created_at <= ? AND NOT EXISTS
                        (SELECT 1 FROM sessions WHERE user_id = users.id)""",
                       ((now_utc() - timedelta(days=RETENTION_DAYS)).isoformat(),))
            yield db

    def create(self, token):
        session_id = uuid4().hex
        now = now_utc()
        with self.connection() as db:
            owner = owner_id(token)
            if not db.execute('SELECT id FROM users WHERE id = ?', (owner,)).fetchone():
                token = token_urlsafe(32)
                owner = owner_id(token)
                db.execute('INSERT INTO users VALUES (?, ?)', (owner, now.isoformat()))
            db.execute('INSERT INTO sessions VALUES (?, ?, ?, ?, ?, ?)',
                       (session_id, owner, 'New chat', now.isoformat(), now.isoformat(),
                        (now + timedelta(days=RETENTION_DAYS)).isoformat()))
        return session_id, token

    def list(self, owner):
        with self.connection() as db:
            return [dict(row) for row in db.execute(
                'SELECT id, title, updated_at FROM sessions WHERE user_id = ? ORDER BY updated_at DESC',
                (owner,))]

    def read(self, owner, session_id):
        with self.connection() as db:
            session = db.execute('SELECT id, title, updated_at FROM sessions WHERE user_id = ? AND id = ?',
                                 (owner, session_id)).fetchone()
            if session is None:
                return None
            rows = db.execute('SELECT * FROM interactions WHERE session_id = ? ORDER BY created_at, id',
                              (session_id,))
            return {**dict(session), 'turns': [
                {'question': row['masked_question'], 'answer': json.loads(row['verified_answer_json']),
                 'sources': json.loads(row['sources_json']), 'followups': json.loads(row['followups_json'])}
                for row in rows]}

    def owns(self, owner, session_id):
        with self.connection() as db:
            return db.execute('SELECT 1 FROM sessions WHERE user_id = ? AND id = ?',
                              (owner, session_id)).fetchone() is not None

    def recent_context(self, owner, session_id):
        """Return bounded, browser-owned context for reference resolution."""
        cutoff = (now_utc() - timedelta(minutes=30)).isoformat()
        with self.connection() as db:
            rows = db.execute(
                """SELECT i.masked_question, i.verified_answer_json
                   FROM interactions i JOIN sessions s ON s.id = i.session_id
                   WHERE s.user_id = ? AND s.id = ? AND i.created_at >= ?
                   ORDER BY i.created_at DESC, i.id DESC LIMIT 4""",
                (owner, session_id, cutoff)).fetchall()
        context = []
        for row in reversed(rows):
            turn = context_turn(row['masked_question'], json.loads(row['verified_answer_json']))
            if turn is not None:
                context.append(turn)
        return context

    def delete(self, owner, session_id):
        with self.connection() as db:
            return db.execute('DELETE FROM sessions WHERE user_id = ? AND id = ?',
                              (owner, session_id)).rowcount == 1

    def save(self, owner, session_id, question, answer, sources, followups):
        now = now_utc().isoformat()
        with self.connection() as db:
            session = db.execute('SELECT expires_at FROM sessions WHERE user_id = ? AND id = ?',
                                 (owner, session_id)).fetchone()
            if session is None or session['expires_at'] <= now:
                return False
            interaction_id = uuid4().hex
            db.execute('INSERT INTO interactions VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)',
                       (interaction_id, session_id, interaction_id, question,
                        json.dumps(answer), json.dumps(sources), json.dumps(followups),
                        now, session['expires_at']))
            db.execute("""UPDATE sessions SET updated_at = ?,
                        title = CASE WHEN title = 'New chat' THEN ? ELSE title END WHERE id = ?""",
                       (now, question[:72], session_id))
            return True


if __name__ == '__main__':
    # Preserve a recoverable copy before altering the real corpus database.
    backup = DATABASE.with_name('auttar.before-history-' + datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S') + '.db')
    with sqlite3.connect(DATABASE) as source, sqlite3.connect(backup) as target:
        source.backup(target)
    migrate_history(DATABASE)
    print('History tables created and foreign keys validated. Existing data retained.')
