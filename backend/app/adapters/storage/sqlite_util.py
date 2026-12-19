"""Small SQLite helpers shared by the admin, telemetry and evaluation stores."""

from contextlib import closing, contextmanager
from datetime import datetime, timezone
from pathlib import Path
import sqlite3


def utc_now():
    return datetime.now(timezone.utc)


def iso(moment=None):
    """One timestamp format everywhere, so ISO strings sort and compare correctly."""
    return (moment or utc_now()).astimezone(timezone.utc).isoformat(timespec='milliseconds')


@contextmanager
def connect(path: Path, *, readonly=False):
    uri = path.resolve().as_uri() + ('?mode=ro' if readonly else '')
    with closing(sqlite3.connect(uri, uri=True, timeout=10)) as db:
        db.row_factory = sqlite3.Row
        db.execute('PRAGMA foreign_keys=ON')
        db.execute('PRAGMA busy_timeout=10000')
        with db:
            yield db


def migrate(path: Path, migrations):
    """Apply numbered migrations once each, tracked with PRAGMA user_version."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(path, timeout=10)) as db:
        db.execute('PRAGMA journal_mode=WAL')
        current = db.execute('PRAGMA user_version').fetchone()[0]
        for version, statements in migrations:
            if version <= current:
                continue
            with db:
                db.execute('BEGIN IMMEDIATE')
                for statement in statements:
                    db.execute(statement)
                db.execute(f'PRAGMA user_version={int(version)}')
        if db.execute('PRAGMA foreign_key_check').fetchone():
            raise ValueError('Database foreign key validation failed')
