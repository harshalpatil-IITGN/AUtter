"""Shared helpers for admin dashboard tests: a synthetic snapshot and test-only admin accounts.

Everything is written below pytest's tmp_path. Nothing here touches data/.
"""

import json
from pathlib import Path

from fastapi.testclient import TestClient

from backend.app.adapters.storage.sqlite_crawl import CrawlStore
from backend.app.admin.auth import hash_password
from backend.app.domain.live_snapshot import LiveSnapshot, build_snapshot
from backend.app.index_contract import chunk_prefix
from backend.app.main import create_app

HOST = 'au-example.invalid'
URL = f'https://{HOST}/savings'
EXCERPT = 'The synthetic account comes with a fixture debit card for imaginary purchases.'
QUESTION = 'What does AU say about debit card?'
# A test-only credential for synthetic accounts created under tmp_path.
PASSWORD = 'fixture-admin-passphrase'
WRITE = {'X-AUttar-Admin': '1'}
SCHEMA = Path(__file__).resolve().parents[1] / 'app' / 'admin' / 'admin-api.schema.json'


def synthetic_snapshot(tmp_path):
    file = tmp_path / 'fixture.db'
    with CrawlStore(file) as store:
        store.save(URL, URL, {}, EXCERPT, [{
            'id': chunk_prefix(URL) + '1', 'url': URL, 'title': 'Synthetic savings account',
            'section_anchor': 'fixture-card', 'text': EXCERPT, 'product': 'savings',
            'page_type': 'product', 'tier': 1, 'lang': 'en',
            'content_hash': '0' * 64, 'effective_date': None, 'crawled_at': '2026-12-13T00:00:00Z',
        }])
    return LiveSnapshot(build_snapshot(file, URL, approved_host=HOST), approved_host=HOST)


def admin_app(tmp_path, snapshot=None, **kwargs):
    snapshot = snapshot or synthetic_snapshot(tmp_path)
    return create_app(snapshot, admin_data_dir=tmp_path / 'admin', **kwargs)


def add_admin(app, username='admin', password=PASSWORD):
    # A cheaper scrypt cost keeps tests fast; production accounts use the CLI default.
    app.state.admin['admin_store'].create_user(username, hash_password(password, n=2 ** 12))


def login(client, username='admin', password=PASSWORD, headers=WRITE):
    return client.post('/v1/admin/auth/login', json={'username': username, 'password': password}, headers=headers)


def signed_in(app, username='admin'):
    add_admin(app, username)
    client = TestClient(app)
    assert login(client, username).status_code == 204
    return client


def schema_validator(definition):
    from jsonschema import Draft202012Validator
    schema = json.loads(SCHEMA.read_text(encoding='utf-8'))
    return Draft202012Validator({'$ref': f'#/$defs/{definition}', '$defs': schema['$defs']})


def assert_matches(payload, definition):
    errors = sorted(schema_validator(definition).iter_errors(payload), key=lambda error: list(error.path))
    assert not errors, [f'{list(error.path)}: {error.message}' for error in errors[:5]]
