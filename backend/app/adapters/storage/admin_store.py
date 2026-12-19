"""Admin accounts, server-side sessions, the admin audit log and dashboard settings.

Only password hashes and SHA-256 digests of session tokens are stored.
"""

from pathlib import Path

from .sqlite_util import connect, iso, migrate

MIGRATIONS = [
    (1, (
        """CREATE TABLE admin_users (
            username TEXT PRIMARY KEY NOT NULL CHECK (length(username) BETWEEN 3 AND 64),
            password_hash TEXT NOT NULL,
            created_at TEXT NOT NULL,
            disabled INTEGER NOT NULL DEFAULT 0 CHECK (disabled IN (0, 1)),
            last_login_at TEXT
        )""",
        """CREATE TABLE admin_sessions (
            token_hash TEXT PRIMARY KEY NOT NULL,
            username TEXT NOT NULL REFERENCES admin_users(username) ON DELETE CASCADE,
            created_at TEXT NOT NULL,
            last_seen_at TEXT NOT NULL
        )""",
        'CREATE INDEX admin_sessions_user ON admin_sessions(username)',
        'CREATE INDEX admin_sessions_seen ON admin_sessions(last_seen_at)',
        """CREATE TABLE admin_audit (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            at TEXT NOT NULL,
            username TEXT NOT NULL,
            action TEXT NOT NULL,
            detail TEXT NOT NULL
        )""",
        'CREATE INDEX admin_audit_at ON admin_audit(at)',
        """CREATE TABLE admin_settings (
            key TEXT PRIMARY KEY NOT NULL,
            value TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            updated_by TEXT NOT NULL
        )""",
    )),
]


class AdminStore:
    def __init__(self, path: Path):
        migrate(path, MIGRATIONS)
        self.path = path

    # Users ----------------------------------------------------------------
    def create_user(self, username, password_hash):
        with connect(self.path) as db:
            db.execute('INSERT INTO admin_users (username, password_hash, created_at) VALUES (?, ?, ?)',
                       (username, password_hash, iso()))

    def set_password(self, username, password_hash):
        with connect(self.path) as db:
            changed = db.execute('UPDATE admin_users SET password_hash = ? WHERE username = ?',
                                 (password_hash, username)).rowcount
            db.execute('DELETE FROM admin_sessions WHERE username = ?', (username,))
        return changed == 1

    def set_disabled(self, username, disabled):
        with connect(self.path) as db:
            changed = db.execute('UPDATE admin_users SET disabled = ? WHERE username = ?',
                                 (int(disabled), username)).rowcount
            if disabled:
                db.execute('DELETE FROM admin_sessions WHERE username = ?', (username,))
        return changed == 1

    def user(self, username):
        with connect(self.path) as db:
            row = db.execute('SELECT * FROM admin_users WHERE username = ?', (username,)).fetchone()
        return dict(row) if row else None

    def users(self):
        with connect(self.path) as db:
            return [dict(row) for row in db.execute(
                'SELECT username, created_at, disabled, last_login_at FROM admin_users ORDER BY username')]

    def user_count(self):
        with connect(self.path) as db:
            return db.execute('SELECT COUNT(*) FROM admin_users WHERE disabled = 0').fetchone()[0]

    # Sessions -------------------------------------------------------------
    def create_session(self, token_hash, username):
        now = iso()
        with connect(self.path) as db:
            db.execute('INSERT INTO admin_sessions VALUES (?, ?, ?, ?)', (token_hash, username, now, now))
            db.execute('UPDATE admin_users SET last_login_at = ? WHERE username = ?', (now, username))

    def session(self, token_hash):
        with connect(self.path) as db:
            row = db.execute(
                """SELECT s.token_hash, s.username, s.created_at, s.last_seen_at FROM admin_sessions s
                   JOIN admin_users u ON u.username = s.username
                   WHERE s.token_hash = ? AND u.disabled = 0""", (token_hash,)).fetchone()
        return dict(row) if row else None

    def touch_session(self, token_hash):
        with connect(self.path) as db:
            db.execute('UPDATE admin_sessions SET last_seen_at = ? WHERE token_hash = ?', (iso(), token_hash))

    def delete_session(self, token_hash):
        with connect(self.path) as db:
            db.execute('DELETE FROM admin_sessions WHERE token_hash = ?', (token_hash,))

    def prune_sessions(self, created_before, seen_before):
        with connect(self.path) as db:
            db.execute('DELETE FROM admin_sessions WHERE created_at < ? OR last_seen_at < ?',
                       (created_before, seen_before))

    # Audit ----------------------------------------------------------------
    def audit(self, username, action, detail=''):
        with connect(self.path) as db:
            db.execute('INSERT INTO admin_audit (at, username, action, detail) VALUES (?, ?, ?, ?)',
                       (iso(), username[:64], action[:64], detail[:200]))

    def audit_rows(self, *, limit=50, offset=0):
        with connect(self.path) as db:
            total = db.execute('SELECT COUNT(*) FROM admin_audit').fetchone()[0]
            rows = db.execute('SELECT id, at, username, action, detail FROM admin_audit '
                              'ORDER BY id DESC LIMIT ? OFFSET ?', (limit, offset)).fetchall()
        return [dict(row) for row in rows], total

    # Settings -------------------------------------------------------------
    def settings(self):
        with connect(self.path) as db:
            return {row['key']: row['value'] for row in db.execute('SELECT key, value FROM admin_settings')}

    def save_settings(self, values, username):
        now = iso()
        with connect(self.path) as db:
            db.executemany(
                """INSERT INTO admin_settings (key, value, updated_at, updated_by) VALUES (?, ?, ?, ?)
                   ON CONFLICT (key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at,
                   updated_by = excluded.updated_by""",
                [(key, str(value), now, username) for key, value in values.items()])
