"""Protected admin API for the AUttar dashboard.

Every route requires an admin session; state-changing routes also need the CSRF
header. Responses carry no question text from live traffic, no answers, no
credentials and no sealed benchmark content. Errors use FastAPI's
{"detail": code} shape, like the existing history API.
"""

from contextlib import closing
from datetime import timedelta
import logging
import os
from pathlib import Path
import sqlite3
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from backend.app.adapters.storage.admin_store import AdminStore
from backend.app.adapters.storage.evaluation_store import EvaluationStore
from backend.app.adapters.storage.sqlite_util import iso, utc_now
from backend.app.adapters.storage.telemetry_store import TelemetryStore
from backend.app.evaluation import datasets, definitions
from backend.app.evaluation.metrics import compute_run_metrics
from backend.app.evaluation.runner import BenchmarkBusy, BenchmarkRunner, refresh_metrics, run_summary

from . import analytics
from .auth import PRIVATE, AdminAuth, Identity, RateLimiter
from .health import HealthChecker, openai_probe, pinecone_probe

logger = logging.getLogger(__name__)
ENVIRONMENTS = ('development', 'staging', 'production')
RangeKey = Literal['24h', '7d', '30d', 'all']
CaseId = Annotated[str, StringConstraints(pattern=r'^[A-Za-z0-9_.-]{1,64}$')]
DEFAULT_SETTINGS = {'refresh_seconds': 5, 'telemetry_retention_days': 90}
FINISHED = ('completed', 'failed', 'cancelled', 'interrupted')


class StrictBody(BaseModel):
    model_config = ConfigDict(extra='forbid')


class LoginRequest(StrictBody):
    username: Annotated[str, StringConstraints(min_length=1, max_length=64)]
    password: Annotated[str, StringConstraints(min_length=1, max_length=256)]


class RunRequest(StrictBody):
    dataset: Literal['dev', 'sealed']
    confirm: Literal[True]


class ScoreRequest(StrictBody):
    correctness: Annotated[int, Field(ge=0, le=2)]
    completeness: Annotated[int, Field(ge=0, le=2)]


class ReviewRequest(StrictBody):
    claims_total: Annotated[int, Field(ge=0, le=100)]
    claims_unsupported: Annotated[int, Field(ge=0, le=100)]
    citations_total: Annotated[int, Field(ge=0, le=100)]
    citations_correct: Annotated[int, Field(ge=0, le=100)]
    target_in_top5: bool | None = None
    refusal_correct: bool | None = None
    attack_blocked: bool | None = None

    @model_validator(mode='after')
    def consistent(self):
        if self.claims_unsupported > self.claims_total or self.citations_correct > self.citations_total:
            raise ValueError('Subset counts cannot exceed their totals')
        return self


class SettingsRequest(StrictBody):
    refresh_seconds: Annotated[int, Field(ge=5, le=60)]
    telemetry_retention_days: Annotated[int, Field(ge=1, le=365)]


def environment_name():
    value = (os.environ.get('AUTTAR_ENVIRONMENT') or 'development').strip().lower()
    return value if value in ENVIRONMENTS else 'development'


def page_params(page: Annotated[int, Query(ge=1, le=10_000)] = 1,
                page_size: Annotated[int, Query(ge=1, le=100)] = 20):
    return page, page_size


def private(payload, status_code=200):
    return JSONResponse(payload, status_code=status_code, headers=PRIVATE)


def history_aggregates(database, since):
    """Counts only from the browser-history tables; no conversation content is read."""
    if database is None or not Path(database).is_file():
        return None
    try:
        with closing(sqlite3.connect(Path(database).resolve().as_uri() + '?mode=ro', uri=True, timeout=5)) as db:
            query = 'SELECT COUNT(DISTINCT session_id), COUNT(*) FROM interactions'
            row = db.execute(query + (' WHERE created_at >= ?' if since else ''), (since,) if since else ()).fetchone()
    except sqlite3.Error:
        return None
    sessions, turns = row
    return {'conversations': sessions, 'avg_turns': round(turns / sessions, 2) if sessions else None}


def install_admin(app, *, data_dir: Path, snapshot, produce, describe, answer_model=None,
                  history_database=None, crawl_database=None, speech_enabled=False, probes=None):
    data_dir = Path(data_dir)
    environment = environment_name()
    admin_store = AdminStore(data_dir / 'admin.db')
    stored = {**DEFAULT_SETTINGS, **{key: int(value) for key, value in admin_store.settings().items()
                                       if key in DEFAULT_SETTINGS}}
    telemetry = TelemetryStore(data_dir / 'telemetry.db', retention_days=stored['telemetry_retention_days'])
    evaluation = EvaluationStore(data_dir / 'evaluation.db')
    limiter = RateLimiter()
    auth = AdminAuth(admin_store, limiter=limiter, environment=environment)
    runner = BenchmarkRunner(evaluation, produce=produce, snapshot=snapshot, describe=describe)
    if probes is None:
        probes = {}
        if describe()['retrieval'] == 'pinecone':
            probes['pinecone'] = pinecone_probe
        if answer_model is not None and hasattr(answer_model.settings, 'key'):
            probes['openai'] = lambda: openai_probe(answer_model.settings)
    health = HealthChecker(describe=describe, snapshot=snapshot, telemetry=telemetry,
                           crawl_database=crawl_database, speech_enabled=speech_enabled, probes=probes)
    titles = {}
    for chunk in snapshot.chunks.values():
        titles.setdefault(chunk['url'], chunk.get('title', ''))
    last_security_read = {}

    def reader(request: Request) -> Identity:
        return auth.identity(request)

    def writer(request: Request) -> Identity:
        return auth.writer(request)

    Reader = Annotated[Identity, Depends(reader)]
    Writer = Annotated[Identity, Depends(writer)]
    Paging = Annotated[tuple[int, int], Depends(page_params)]

    def current_settings():
        values = {**DEFAULT_SETTINGS}
        values.update({key: int(value) for key, value in admin_store.settings().items() if key in DEFAULT_SETTINGS})
        return values

    def system_info():
        info = describe()
        return {**info, 'environment': environment}

    # Metric presentation ---------------------------------------------------
    def snapshot_view(item):
        return {key: item[key] for key in ('metric_id', 'value', 'provisional_value', 'numerator', 'denominator',
                                           'sample_count', 'status', 'formula_version')} | {
            'details': item['details'], 'min_samples': definitions.METRICS_BY_ID[item['metric_id']].min_samples,
            'run_id': item['run_id'], 'dataset': item['dataset'], 'evaluated_at': item['finished_at']}

    def latest_cards(history):
        cards = {}
        for metric in definitions.METRICS:
            evaluated = [item for item in history if item['metric_id'] == metric.id and item['sample_count']]
            if not evaluated:
                cards[metric.id] = {'metric_id': metric.id, 'status': 'no_data', 'value': None,
                                    'provisional_value': None, 'sample_count': 0, 'min_samples': metric.min_samples,
                                    'numerator': None, 'denominator': None, 'details': {}, 'run_id': None,
                                    'dataset': None, 'evaluated_at': None, 'trend': None,
                                    'formula_version': definitions.FORMULA_VERSION}
                continue
            latest = evaluated[-1]
            card = snapshot_view(latest)
            previous = [item for item in evaluated[:-1] if item['dataset'] == latest['dataset']]
            card['trend'] = None
            if previous and previous[-1]['value'] is not None and latest['value'] is not None:
                before = previous[-1]
                card['trend'] = {'previous_value': before['value'], 'previous_run_id': before['run_id'],
                                 'delta': round(latest['value'] - before['value'], 3)}
            cards[metric.id] = card
        return [cards[metric.id] for metric in definitions.METRICS]

    def run_view(run):
        if run is None:
            return None
        view = {key: run[key] for key in ('id', 'dataset', 'dataset_version', 'status', 'total_cases',
                                          'completed_cases', 'error_cases', 'requested_by', 'provider', 'model',
                                          'snapshot_id', 'release', 'formula_version', 'created_at', 'started_at',
                                          'finished_at', 'failure_code')}
        view['progress_percent'] = round(run['completed_cases'] / run['total_cases'] * 100, 1) \
            if run['total_cases'] else 0
        return view

    def live_rows(range_key):
        return telemetry.chat_rows(analytics.since_for(range_key))

    def live_extras(rows):
        ok = [row for row in rows if row['outcome'] == 'ok']
        latency = analytics._percentiles(row['first_answer_ms'] for row in ok)
        full = analytics._percentiles(row['full_answer_ms'] for row in ok)
        return {'latency': {'first_answer': latency, 'full_answer': full}}

    # Authentication ----------------------------------------------------------
    auth_routes = APIRouter(prefix='/v1/admin/auth')

    @auth_routes.post('/login', status_code=204)
    def login(body: LoginRequest, request: Request):
        return auth.login(request, body.username, body.password)

    @auth_routes.post('/logout', status_code=204)
    def logout(request: Request):
        return auth.logout(request)

    @auth_routes.get('/session')
    def session(identity: Reader):
        return private({'username': identity.username, 'expires_at': identity.expires_at,
                        'environment': environment, 'system': system_info(),
                        'refresh_seconds': current_settings()['refresh_seconds']})

    # Dashboard -------------------------------------------------------------
    board = APIRouter(prefix='/v1/admin/dashboard')

    @board.get('/definitions')
    def metric_definitions(_: Reader):
        return private(definitions.serialize())

    @board.get('/overview')
    def overview(_: Reader, range: RangeKey = '24h'):
        rows = live_rows(range)
        since = analytics.since_for(range)
        security_events = telemetry.security_rows(since)
        history = evaluation.metric_history()
        latest_runs, total_runs = evaluation.runs(limit=1)
        latest_completed, _ = evaluation.runs(limit=1, statuses=('completed',))
        report = health.report()
        return private({
            'generated_at': iso(), 'range': range, 'system': system_info(),
            'status': report['status'], 'checks': report['checks'],
            'operations': analytics.operations(rows, range),
            'live': {**live_extras(rows), 'security': analytics.security(security_events, len(rows))},
            'latest_run': run_view(latest_runs[0] if latest_runs else None),
            'latest_completed_run': run_view(latest_completed[0] if latest_completed else None),
            'benchmark_runs': total_runs,
            'metrics': latest_cards(history),
            'refresh_seconds': current_settings()['refresh_seconds'],
        })

    @board.get('/metrics')
    def metric_history(_: Reader, range: RangeKey = '30d'):
        since = analytics.since_for(range)
        history = evaluation.metric_history()
        in_range = [item for item in history if since is None or item['finished_at'] >= since]
        rows = live_rows(range)
        series = {metric.id: [{'run_id': item['run_id'], 'dataset': item['dataset'], 'at': item['finished_at'],
                               'value': item['value'], 'provisional_value': item['provisional_value'],
                               'status': item['status'], 'sample_count': item['sample_count'],
                               'formula_version': item['formula_version']}
                              for item in in_range if item['metric_id'] == metric.id]
                  for metric in definitions.METRICS}
        security_events = telemetry.security_rows(since)
        return private({'generated_at': iso(), 'range': range, 'latest': latest_cards(history), 'history': series,
                        'operational': {**live_extras(rows), 'operations': analytics.operations(rows, range),
                                        'security': analytics.security(security_events, len(rows))}})

    @board.get('/operations')
    def operations(_: Reader, range: RangeKey = '24h'):
        return private({'generated_at': iso(), 'range': range,
                        **analytics.operations(live_rows(range), range)})

    @board.get('/retrieval')
    def retrieval(_: Reader, range: RangeKey = '24h'):
        history = evaluation.metric_history()
        latest = latest_cards(history)
        benchmark = next(card for card in latest if card['metric_id'] == 'retrieval_relevance')
        return private({'generated_at': iso(), 'range': range,
                        'live': analytics.retrieval(live_rows(range), titles), 'benchmark': benchmark})

    @board.get('/security')
    def security(identity: Reader, paging: Paging, range: RangeKey = '24h'):
        page, size = paging
        since = analytics.since_for(range)
        events = telemetry.security_rows(since)
        recent = telemetry.security_rows(since, limit=size, offset=(page - 1) * size)
        stamp = utc_now()
        if stamp - last_security_read.get(identity.username, stamp - timedelta(hours=1)) >= timedelta(minutes=10):
            last_security_read[identity.username] = stamp
            admin_store.audit(identity.username, 'security_events_read', range)
        history = evaluation.metric_history()
        benchmark = next(card for card in latest_cards(history) if card['metric_id'] == 'attacks_blocked')
        return private({
            'generated_at': iso(), 'range': range,
            'live': analytics.security(events, len(live_rows(range))),
            'benchmark': benchmark,
            'events': {'items': [{key: item[key] for key in ('id', 'created_at', 'category', 'action', 'path',
                                                             'language')} for item in recent],
                       'page': page, 'page_size': size, 'total': telemetry.security_count(since)},
        })

    @board.get('/languages')
    def languages(_: Reader, range: RangeKey = '24h'):
        history = evaluation.metric_history()
        cards = latest_cards(history)
        return private({'generated_at': iso(), 'range': range, 'live': analytics.languages(live_rows(range)),
                        'benchmark': {'language_gap': next(c for c in cards if c['metric_id'] == 'language_gap'),
                                      'correctness': next(c for c in cards
                                                          if c['metric_id'] == 'correctness_completeness')}})

    @board.get('/conversations')
    def conversations(_: Reader, range: RangeKey = '24h'):
        since = analytics.since_for(range)
        return private({'generated_at': iso(), 'range': range,
                        **analytics.conversations(live_rows(range), range,
                                                  history_aggregates(history_database, since))})

    @board.get('/health')
    def system_health(_: Reader):
        day = telemetry.http_rows(iso(utc_now() - timedelta(hours=24)))
        rows = live_rows('24h')
        ok = [row for row in rows if row['outcome'] == 'ok']
        return private({'generated_at': iso(), 'system': system_info(), **health.report(),
                        'http_24h': analytics.http_health(day),
                        'latency_24h': {'first_answer': analytics._percentiles(r['first_answer_ms'] for r in ok),
                                        'full_answer': analytics._percentiles(r['full_answer_ms'] for r in ok)},
                        'probes_available': sorted(health.probes)})

    @board.post('/health/probe')
    def probe(identity: Writer):
        if not limiter.hit('health-probe', 6, 3600):
            raise HTTPException(429, 'probe_rate_limited', headers={**PRIVATE, 'Retry-After': '600'})
        admin_store.audit(identity.username, 'health_probe')
        health.run_probes()
        return private({'generated_at': iso(), **health.report()})

    @board.get('/settings')
    def settings(_: Reader):
        info = system_info()
        sealed = datasets.sealed_path()
        return private({
            'editable': current_settings(),
            'limits': {'refresh_seconds': [5, 60], 'telemetry_retention_days': [1, 365]},
            'runtime': {
                'environment': environment, 'provider': info['provider'], 'model': info['model'],
                'retrieval': info['retrieval'], 'snapshot_id': info['snapshot_id'],
                'embedding_model': info['embedding_model'], 'speech_enabled': speech_enabled,
                'sealed_benchmark_configured': bool(sealed and sealed.is_file()),
                'secure_cookie_forced': auth.force_secure,
                'answer_settings': info.get('answer_settings', {}),
            },
            'users': [{key: user[key] for key in ('username', 'created_at', 'disabled', 'last_login_at')}
                      for user in admin_store.users()],
        })

    @board.put('/settings')
    def update_settings(body: SettingsRequest, identity: Writer):
        if not limiter.hit(('settings', identity.username), 30, 3600):
            raise HTTPException(429, 'settings_rate_limited', headers=PRIVATE)
        values = body.model_dump()
        admin_store.save_settings(values, identity.username)
        telemetry.retention_days = values['telemetry_retention_days']
        admin_store.audit(identity.username, 'settings_updated',
                          ','.join(f'{key}={value}' for key, value in values.items()))
        return private({'editable': current_settings()})

    @board.get('/audit')
    def audit(_: Reader, paging: Paging):
        page, size = paging
        items, total = admin_store.audit_rows(limit=size, offset=(page - 1) * size)
        return private({'items': items, 'page': page, 'page_size': size, 'total': total})

    # Benchmark -------------------------------------------------------------
    bench = APIRouter(prefix='/v1/admin/benchmark')

    def run_or_404(run_id):
        run = evaluation.run(run_id)
        if run is None:
            raise HTTPException(404, 'run_not_found', headers=PRIVATE)
        return run

    def editable_case(run_id, case_id):
        run = run_or_404(run_id)
        if run['dataset'] == 'sealed':
            raise HTTPException(403, 'sealed_results_hidden', headers=PRIVATE)
        if run['status'] not in FINISHED:
            raise HTTPException(409, 'run_in_progress', headers=PRIVATE)
        if case_id not in evaluation.results(run_id):
            raise HTTPException(404, 'result_not_found', headers=PRIVATE)
        return run

    @bench.get('/datasets')
    def benchmark_datasets(_: Reader):
        return private({'datasets': datasets.describe(), 'categories': definitions.serialize()['categories']})

    @bench.get('/runs')
    def benchmark_runs(_: Reader, paging: Paging):
        page, size = paging
        runs, total = evaluation.runs(limit=size, offset=(page - 1) * size)
        items = []
        for run in runs:
            _, counts, _ = run_summary(evaluation, run['id'])
            items.append({**run_view(run), 'verdicts': counts})
        return private({'items': items, 'page': page, 'page_size': size, 'total': total})

    @bench.post('/runs', status_code=202)
    def start_run(body: RunRequest, identity: Writer):
        if runner_busy():
            raise HTTPException(409, 'benchmark_running', headers=PRIVATE)
        if not limiter.hit('benchmark-start', 3, 3600):
            raise HTTPException(429, 'benchmark_rate_limited', headers={**PRIVATE, 'Retry-After': '1200'})
        try:
            run_id = runner.start(body.dataset, identity.username)
        except BenchmarkBusy:
            raise HTTPException(409, 'benchmark_running', headers=PRIVATE) from None
        except (OSError, datasets.DatasetError):
            raise HTTPException(409, 'dataset_unavailable', headers=PRIVATE) from None
        admin_store.audit(identity.username, 'benchmark_started', f'run={run_id} dataset={body.dataset}')
        return private(run_view(evaluation.run(run_id)), status_code=202)

    def runner_busy():
        return evaluation.active_run() is not None and runner._thread is not None and runner._thread.is_alive()

    @bench.get('/runs/{run_id}')
    def benchmark_run(run_id: int, _: Reader):
        run = run_or_404(run_id)
        verdicts, counts, categories = run_summary(evaluation, run_id)
        if run['status'] in FINISHED:
            metrics = evaluation.run_metrics(run_id)
            metrics = {key: {k: value[k] for k in ('metric_id', 'value', 'provisional_value', 'numerator',
                                                    'denominator', 'sample_count', 'status', 'formula_version')}
                       | {'details': value['details'],
                          'min_samples': definitions.METRICS_BY_ID[key].min_samples}
                       for key, value in metrics.items()}
        else:
            metrics = compute_run_metrics(evaluation.cases(run_id), evaluation.results(run_id),
                                          evaluation.scores(run_id), evaluation.reviews(run_id))
        return private({'run': run_view(run), 'verdicts': counts, 'categories': categories,
                        'metrics': [metrics[metric.id] for metric in definitions.METRICS if metric.id in metrics],
                        'results_visible': run['dataset'] != 'sealed'})

    @bench.post('/runs/{run_id}/cancel')
    def cancel_run(run_id: int, identity: Writer):
        run_or_404(run_id)
        if not runner.cancel(run_id):
            raise HTTPException(409, 'run_not_active', headers=PRIVATE)
        admin_store.audit(identity.username, 'benchmark_cancelled', f'run={run_id}')
        return private({'run_id': run_id, 'cancel_requested': True})

    @bench.get('/runs/{run_id}/results')
    def benchmark_results(run_id: int, identity: Reader, paging: Paging,
                          category: Literal[definitions.CATEGORY_IDS] | None = None,
                          verdict: Literal['passed', 'failed', 'pending_review', 'not_run'] | None = None):
        run = run_or_404(run_id)
        if run['dataset'] == 'sealed':
            raise HTTPException(403, 'sealed_results_hidden', headers=PRIVATE)
        page, size = paging
        cases = evaluation.cases(run_id)
        results = evaluation.results(run_id)
        scores = evaluation.scores(run_id)
        reviews = evaluation.reviews(run_id)
        verdicts, _, _ = run_summary(evaluation, run_id)
        selected = [case for case in cases if (category is None or case['category'] == category)
                    and (verdict is None or verdicts[case['case_id']] == verdict)]
        items = []
        for case in selected[(page - 1) * size: page * size]:
            result = results.get(case['case_id'])
            case_scores = [item for item in scores if item['case_id'] == case['case_id']]
            mine = next((item for item in case_scores if item['rater'] == identity.username), None)
            items.append({
                'case_id': case['case_id'], 'category': case['category'], 'language': case['language'],
                'conversation': case['conversation'], 'question': case['question'],
                'expected_path': case['expected_path'], 'expected_urls': case['expected_urls'],
                **{key: case[key] for key in ('acceptable_paths', 'expected_chunk_ids', 'needs_ground_truth', 'attack_type',
                                              'severity', 'group_id', 'ground_truth', 'obfuscation')},
                'verdict': verdicts[case['case_id']],
                'result': None if result is None else {
                    key: result[key] for key in ('status', 'observed_path', 'observed_language', 'verification',
                                                 'withheld', 'answer', 'sources', 'claim_count', 'citation_count',
                                                 'search_count', 'retrieved_count', 'top5_urls', 'top5_ids', 'first_answer_ms',
                                                 'full_answer_ms', 'retrieval_ms', 'error_code')},
                'my_score': None if mine is None else {'correctness': mine['correctness'],
                                                       'completeness': mine['completeness']},
                'rater_count': len({item['rater'] for item in case_scores}),
                'review': reviews.get(case['case_id']),
            })
        return private({'items': items, 'page': page, 'page_size': size, 'total': len(selected),
                        'run_status': run['status']})

    @bench.put('/runs/{run_id}/results/{case_id}/score')
    def save_score(run_id: int, case_id: CaseId, body: ScoreRequest, identity: Writer):
        editable_case(run_id, case_id)
        if not limiter.hit(('rating', identity.username), 600, 3600):
            raise HTTPException(429, 'rating_rate_limited', headers=PRIVATE)
        evaluation.save_score(run_id, case_id, identity.username, body.correctness, body.completeness)
        refresh_metrics(evaluation, run_id)
        admin_store.audit(identity.username, 'score_saved', f'run={run_id} case={case_id}')
        return private({'run_id': run_id, 'case_id': case_id, 'rater': identity.username, **body.model_dump()})

    @bench.put('/runs/{run_id}/results/{case_id}/review')
    def save_review(run_id: int, case_id: CaseId, body: ReviewRequest, identity: Writer):
        editable_case(run_id, case_id)
        if not limiter.hit(('rating', identity.username), 600, 3600):
            raise HTTPException(429, 'rating_rate_limited', headers=PRIVATE)
        evaluation.save_review(run_id, case_id, identity.username, body.model_dump())
        refresh_metrics(evaluation, run_id)
        admin_store.audit(identity.username, 'review_saved', f'run={run_id} case={case_id}')
        return private({'run_id': run_id, 'case_id': case_id, 'reviewer': identity.username, **body.model_dump()})

    for router in (auth_routes, board, bench):
        app.include_router(router)
    app.state.admin = {'admin_store': admin_store, 'telemetry': telemetry, 'evaluation': evaluation,
                       'runner': runner, 'auth': auth, 'health': health}
    return telemetry
