"""System health from real signals: recent requests, local stores and optional active probes.

Passive checks read telemetry of real chat and speech requests. Active probes
call free provider metadata endpoints (Pinecone describe-index, OpenAI model
list) only when an admin asks, with rate limiting and a short cache. No check
reports healthy without evidence; missing evidence is reported as unknown.
"""

from contextlib import closing
from datetime import timedelta
import logging
import sqlite3
from threading import Lock
from time import monotonic

from backend.app.adapters.storage.sqlite_util import iso, utc_now

logger = logging.getLogger(__name__)
PROBE_CACHE_SECONDS = 600


def check(id_, name, status, detail, checked_at=None, **extra):
    return {'id': id_, 'name': name, 'status': status, 'detail': detail,
            'checked_at': checked_at or iso(), **extra}


def pinecone_probe():
    from scripts.publish_snapshot import pinecone_settings
    try:
        pinecone_settings()
        return 'ok', 'Index is ready with the multilingual-e5-large text field.'
    except ValueError:
        return 'down', 'Configuration or index check failed. Verify PINECONE_INDEX_HOST and the index model.'
    except Exception:
        return 'down', 'Pinecone could not be reached or rejected the API key.'


def openai_probe(settings):
    import httpx2 as httpx
    try:
        response = httpx.get('https://api.openai.com/v1/models', headers={'Authorization': f'Bearer {settings.key}'},
                             timeout=httpx.Timeout(8, connect=4), follow_redirects=False)
    except Exception:
        return 'down', 'OpenAI could not be reached.'
    if response.status_code == 200:
        return 'ok', 'The API key was accepted by the model list endpoint.'
    if response.status_code in (401, 403):
        return 'down', 'OpenAI rejected the configured API key.'
    return 'degraded', f'OpenAI returned HTTP {response.status_code}.'


def corpus_records(database, snapshot_id):
    """Read-only lookups in the crawl database: publication count and last completed crawl."""
    result = {'published_records': None, 'published_at': None, 'last_ingestion_at': None,
              'last_ingestion_source': None}
    if database is None or not database.is_file():
        return result
    try:
        with closing(sqlite3.connect(database.resolve().as_uri() + '?mode=ro', uri=True, timeout=5)) as db:
            tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
            if 'snapshot_publications' in tables:
                row = db.execute('SELECT record_count, indexed_at FROM snapshot_publications WHERE snapshot_id = ? '
                                 'ORDER BY indexed_at DESC LIMIT 1', (snapshot_id,)).fetchone()
                if row:
                    result['published_records'], result['published_at'] = row
            if 'crawl_runs' in tables:
                row = db.execute("SELECT finished_at, source FROM crawl_runs WHERE status = 'completed' "
                                 'AND finished_at IS NOT NULL ORDER BY finished_at DESC LIMIT 1').fetchone()
                if row:
                    result['last_ingestion_at'], result['last_ingestion_source'] = row
    except sqlite3.Error:
        logger.warning('Corpus database health read failed')
    return result


class HealthChecker:
    def __init__(self, *, describe, snapshot, telemetry, crawl_database, speech_enabled, probes):
        self.describe = describe
        self.snapshot = snapshot
        self.telemetry = telemetry
        self.crawl_database = crawl_database
        self.speech_enabled = speech_enabled
        self.probes = probes            # {'pinecone': callable, 'openai': callable}
        self.started_at = iso()
        self._started = monotonic()
        self._results = {}
        self._lock = Lock()

    def run_probes(self):
        results = {}
        for name, probe in self.probes.items():
            try:
                status, detail = probe()
            except Exception:
                status, detail = 'down', 'The probe failed unexpectedly.'
            results[name] = {'status': status, 'detail': detail, 'checked_at': iso(), 'at': monotonic()}
        with self._lock:
            self._results.update(results)
        return results

    def _probe(self, name):
        with self._lock:
            result = self._results.get(name)
        if result and monotonic() - result['at'] <= PROBE_CACHE_SECONDS:
            return result
        return None

    def _provider_check(self, id_, name, rows, *, configured, passive_failure, unconfigured_detail):
        if not configured:
            return check(id_, name, 'not_configured', unconfigured_detail)
        probe = self._probe(id_)
        relevant = [row for row in rows if passive_failure(row) is not None]
        failures = sum(1 for row in relevant if passive_failure(row))
        successes = len(relevant) - failures
        passive = (f'{successes} successful and {failures} failed requests in the last hour.'
                   if relevant else 'No requests in the last hour.')
        if probe:
            return check(id_, name, probe['status'], f'{probe["detail"]} {passive}', probe['checked_at'],
                         source='active_probe')
        if not relevant:
            return check(id_, name, 'unknown', passive + ' Run a connectivity check to probe it.', source='passive')
        status = 'ok' if failures == 0 else 'degraded' if successes else 'down'
        return check(id_, name, status, passive, source='passive')

    def report(self):
        info = self.describe()
        hour_ago = iso(utc_now() - timedelta(hours=1))
        rows = self.telemetry.chat_rows(hour_ago) if self.telemetry else []
        http = self.telemetry.http_rows(hour_ago) if self.telemetry else []
        corpus = corpus_records(self.crawl_database, info['snapshot_id'])
        uptime = round(monotonic() - self._started)
        checks = [check('backend', 'Backend API', 'ok', 'Serving requests.',
                        source='self')]
        checks.append(self._provider_check(
            'pinecone', 'Pinecone retrieval', rows, configured=info['retrieval'] == 'pinecone',
            passive_failure=lambda row: (row['search_failures'] > 0) if row['search_count'] else None,
            unconfigured_detail='This server retrieves from a local snapshot, not Pinecone.'))
        checks.append(self._provider_check(
            'openai', 'OpenAI answer provider', rows, configured=info['provider'] == 'openai',
            passive_failure=lambda row: (row['error_code'] == 'answer_unavailable')
            if row['verification'] not in ('guard', 'conversational') else None,
            unconfigured_detail='This server uses the extractive answer path, not OpenAI.'))
        speech = [row for row in http if row['route'] == '/v1/speech/transcriptions']
        if not self.speech_enabled:
            checks.append(check('voice', 'Voice transcription', 'not_configured',
                                'Speech input is disabled on this server.'))
        elif not speech:
            checks.append(check('voice', 'Voice transcription', 'unknown',
                                'Enabled. No transcriptions in the last hour; no free probe exists.', source='passive'))
        else:
            failed = sum(1 for row in speech if row['status'] >= 500)
            checks.append(check('voice', 'Voice transcription', 'ok' if not failed else 'degraded',
                                f'{len(speech) - failed} successful and {failed} failed transcriptions in the last hour.',
                                source='passive'))
        expected = len(self.snapshot.chunks)
        published = corpus['published_records']
        if published is None:
            corpus_status, corpus_detail = 'unknown', 'No publication record was found in the corpus database.'
        elif published == expected:
            corpus_status, corpus_detail = 'ok', 'The publication record matches the pinned snapshot.'
        else:
            corpus_status, corpus_detail = 'degraded', 'The publication record count differs from the pinned snapshot.'
        checks.append(check('corpus', 'Published corpus', corpus_status, corpus_detail, source='database'))
        public = [row for row in http if row['route'] != '/v1/health']
        server_errors = sum(1 for row in public if row['status'] >= 500)
        error_rate = round(server_errors / len(public) * 100, 2) if public else None
        degraded = any(item['status'] in ('down', 'degraded') for item in checks) or (error_rate or 0) >= 5
        return {
            'status': 'degraded' if degraded else 'operational',
            'started_at': self.started_at, 'uptime_seconds': uptime,
            'checks': checks,
            'snapshot': {'id': info['snapshot_id'], 'embedding_model': info['embedding_model'],
                         'chunk_count': expected, 'created_at': self.snapshot.manifest.get('created_at'),
                         'published_records': published, 'published_at': corpus['published_at']},
            'ingestion': {'last_success_at': corpus['last_ingestion_at'],
                          'source': corpus['last_ingestion_source']},
            'last_hour': {'api_requests': len(public), 'server_errors': server_errors, 'error_rate': error_rate},
        }
