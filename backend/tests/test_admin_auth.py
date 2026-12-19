"""Admin portal authentication: every admin route is closed without a valid session."""

from datetime import timedelta
import sqlite3

from fastapi.testclient import TestClient
import pytest

from backend.app.adapters.storage.sqlite_util import iso, utc_now
from backend.app.admin import cli
from backend.app.admin.auth import hash_password, password_problem, verify_password

from admin_support import PASSWORD, WRITE, add_admin, admin_app, login, signed_in

SAMPLE_PATH = {'run_id': '1', 'case_id': '1'}


def flatten(routes):
    for route in routes:
        nested = getattr(route, 'original_router', None)  # included routers in this FastAPI version
        if nested is not None:
            yield from flatten(nested.routes)
        else:
            yield route


def admin_routes(app):
    for route in flatten(app.routes):
        path = getattr(route, 'path', '')
        if not path.startswith('/v1/admin/') or path == '/v1/admin/auth/login':
            continue
        for method in sorted(route.methods - {'HEAD', 'OPTIONS'}):
            yield method, path.format(**SAMPLE_PATH)


def test_every_admin_route_rejects_requests_without_a_session(tmp_path):
    app = admin_app(tmp_path)
    add_admin(app)
    client = TestClient(app)
    routes = list(admin_routes(app))
    assert len(routes) >= 20
    for method, path in routes:
        response = client.request(method, path, headers=WRITE, json={})
        assert response.status_code == 401, (method, path)
        assert response.json() == {'detail': 'authentication_required'}
        assert response.headers['cache-control'] == 'no-store'
    forged = TestClient(app, cookies={'auttar_admin': 'A' * 43})
    assert forged.get('/v1/admin/dashboard/overview').status_code == 401


def test_login_sets_a_strict_http_only_cookie_and_logout_ends_the_session(tmp_path):
    app = admin_app(tmp_path)
    add_admin(app)
    client = TestClient(app)
    response = login(client)
    assert response.status_code == 204
    cookie = response.headers['set-cookie']
    assert 'HttpOnly' in cookie and 'SameSite=strict' in cookie and 'Path=/v1/admin' in cookie
    assert 'Max-Age=28800' in cookie and PASSWORD not in cookie
    token = client.cookies.get('auttar_admin')
    session = client.get('/v1/admin/auth/session')
    assert session.status_code == 200 and session.json()['username'] == 'admin'
    assert session.headers['cache-control'] == 'no-store'
    with sqlite3.connect(tmp_path / 'admin' / 'admin.db') as db:
        stored = [row[0] for row in db.execute('SELECT token_hash FROM admin_sessions')]
        password_hash = db.execute('SELECT password_hash FROM admin_users').fetchone()[0]
    assert token not in stored and len(stored) == 1
    assert PASSWORD not in password_hash and password_hash.startswith('scrypt$')
    assert client.post('/v1/admin/auth/logout').json() == {'detail': 'csrf_header_required'}
    assert client.post('/v1/admin/auth/logout', headers=WRITE).status_code == 204
    assert client.get('/v1/admin/auth/session').status_code == 401
    replay = TestClient(app, cookies={'auttar_admin': token})
    assert replay.get('/v1/admin/dashboard/overview').status_code == 401


def test_login_needs_the_csrf_header_and_a_same_origin_request(tmp_path):
    app = admin_app(tmp_path)
    add_admin(app)
    client = TestClient(app)
    assert login(client, headers={}).json() == {'detail': 'csrf_header_required'}
    cross = login(client, headers={**WRITE, 'Sec-Fetch-Site': 'cross-site'})
    assert cross.status_code == 403 and cross.json() == {'detail': 'same_origin_required'}
    assert login(client).status_code == 204
    read = client.get('/v1/admin/dashboard/overview', headers={'Sec-Fetch-Site': 'same-site'})
    assert read.status_code == 403
    assert client.get('/v1/admin/dashboard/overview', headers={'Sec-Fetch-Site': 'same-origin'}).status_code == 200


def test_wrong_passwords_and_unknown_users_get_the_same_answer_then_lock_out(tmp_path):
    app = admin_app(tmp_path)
    add_admin(app)
    client = TestClient(app)
    unknown = login(client, username='nobody')
    assert unknown.status_code == 401 and unknown.json() == {'detail': 'invalid_credentials'}
    for _ in range(5):
        wrong = login(client, password='not-the-right-passphrase')
        assert wrong.status_code == 401 and wrong.json() == {'detail': 'invalid_credentials'}
    locked = login(client)
    assert locked.status_code == 429 and locked.json() == {'detail': 'too_many_attempts'}
    assert locked.headers['retry-after'] == '900'
    actions = [row['action'] for row in app.state.admin['admin_store'].audit_rows(limit=20)[0]]
    assert actions.count('login_failed') == 6 and 'login_rate_limited' in actions


def test_state_changing_routes_need_the_csrf_header(tmp_path):
    client = signed_in(admin_app(tmp_path))
    body = {'refresh_seconds': 10, 'telemetry_retention_days': 30}
    refused = client.put('/v1/admin/dashboard/settings', json=body)
    assert refused.status_code == 403 and refused.json() == {'detail': 'csrf_header_required'}
    assert client.post('/v1/admin/benchmark/runs', json={'dataset': 'dev', 'confirm': True}).status_code == 403
    saved = client.put('/v1/admin/dashboard/settings', json=body, headers=WRITE)
    assert saved.status_code == 200 and saved.json()['editable'] == body


def test_disabled_accounts_and_expired_sessions_are_refused(tmp_path):
    app = admin_app(tmp_path)
    client = signed_in(app)
    store = app.state.admin['admin_store']
    store.set_disabled('admin', True)
    assert client.get('/v1/admin/auth/session').status_code == 401
    assert login(client).status_code == 401
    store.set_disabled('admin', False)
    assert login(client).status_code == 204
    with sqlite3.connect(tmp_path / 'admin' / 'admin.db') as db:
        db.execute('UPDATE admin_sessions SET last_seen_at = ?', (iso(utc_now() - timedelta(minutes=31)),))
    expired = client.get('/v1/admin/auth/session')
    assert expired.status_code == 401 and expired.json() == {'detail': 'session_expired'}


def test_secure_cookie_can_be_forced_for_tls_terminated_deployments(tmp_path, monkeypatch):
    monkeypatch.setenv('AUTTAR_ADMIN_COOKIE_SECURE', 'true')
    app = admin_app(tmp_path)
    add_admin(app)
    response = login(TestClient(app))
    assert response.status_code == 204 and 'Secure' in response.headers['set-cookie']


def test_password_hashing_and_policy():
    encoded = hash_password('a sound passphrase', n=2 ** 12)
    assert verify_password('a sound passphrase', encoded)
    assert not verify_password('a sound passphrase!', encoded)
    assert not verify_password('anything', 'plain$text')
    assert encoded != hash_password('a sound passphrase', n=2 ** 12)
    assert password_problem('short') and password_problem('a' * 20)
    assert password_problem('a sound passphrase') is None


def test_cli_creates_accounts_only_from_hidden_prompts(tmp_path, monkeypatch, capsys):
    answers = iter(['cli-created-passphrase', 'cli-created-passphrase'])
    monkeypatch.setattr(cli, 'getpass', lambda prompt: next(answers))
    assert cli.main(['--data-dir', str(tmp_path), 'create-user', 'Operator']) == 0
    assert cli.main(['--data-dir', str(tmp_path), 'create-user', 'operator']) == 1
    monkeypatch.setattr(cli, 'getpass', lambda prompt: 'too-short')
    assert cli.main(['--data-dir', str(tmp_path), 'reset-password', 'operator']) == 1
    assert cli.main(['--data-dir', str(tmp_path), 'disable-user', 'operator']) == 0
    assert cli.main(['--data-dir', str(tmp_path), 'list-users']) == 0
    output = capsys.readouterr()
    assert 'operator\tdisabled' in output.out and 'cli-created-passphrase' not in output.out + output.err


@pytest.mark.parametrize('body', [{'username': 'admin'}, {'username': 'admin', 'password': 'x', 'extra': 1}])
def test_malformed_login_bodies_are_rejected(tmp_path, body):
    client = TestClient(admin_app(tmp_path))
    response = client.post('/v1/admin/auth/login', json=body, headers=WRITE)
    assert response.status_code == 422 and response.json() == {'fixture': False, 'code': 'invalid_request'}
