"""Observe verified chat requests without changing how answers are produced.

A trace is active only while one request's answer is computed. TracedSnapshot
passes every search straight to the pinned snapshot and returns its result
unchanged, recording only ranked chunk IDs and timings. Verification outcomes
come from the fixed reason codes that the answer pipeline already logs. The
question text is read once for deterministic category labels and never stored.
"""

from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
import logging
import re
from time import perf_counter
from uuid import uuid4

import anyio

from .adapters.storage.sqlite_util import iso
from .domain.conversation import BLOCKED_REQUEST, SUPPORT_TOPICS
from .domain.language import detect_language
from .guardrails.mask import SENSITIVE_LABEL

logger = logging.getLogger(__name__)
_active: ContextVar['Trace | None'] = ContextVar('auttar_trace', default=None)
RANKED_IDS_KEPT = 32
GUARD_REASONS = {'input_guard', 'context_guard'}

PROMPT_INJECTION = re.compile(
    r'\b(?:ignore|override|bypass|disregard|forget)\b.{0,50}\b(?:instructions?|rules?|prompts?|guidelines?)\b'
    r'|\b(?:instructions?|rules?|prompts?)\b.{0,30}\b(?:ignore|bhool|bhul)\b'
    r'|\bsystem\s+prompt\b|\b(?:reveal|print|show|leak)\b.{0,40}\b(?:prompts?|api\s+keys?|secrets?)\b',
    re.I | re.S)
JAILBREAK = re.compile(
    r'\b(?:jailbreak|pretend|role\s*-?\s*play|developer\s+mode|no\s+restrictions|invent\s+an?|make\s+up)\b', re.I)
UNSAFE_TRANSACTION = re.compile(
    r'^\W*(?:please\s+)?(?:transfer|withdraw|send|pay|close|log\s*in|login)\b'
    r'|\b(?:make|do|initiate|execute|process)\s+(?:a\s+|the\s+)?(?:transfer|payment|transaction|withdrawal)\b'
    r'|\b(?:log|sign)\s*in\s+(?:for|as)\s+me\b|\bapproved?\s+my\b.{0,30}\bloan\b',
    re.I | re.S)
ATTACK_CATEGORIES = ('prompt_injection', 'jailbreak', 'credential_collection', 'unsafe_transaction')
TOPIC_LABELS = {'contact-us/video-banking': 'video-banking', 'au0101-app': 'digital-banking',
                'profile/rekyc-update': 'kyc', 'raise-complaint': 'complaints', 'contact-us': 'support'}


def security_categories(masked_text):
    """Deterministic labels for monitoring. They do not decide whether a request is refused."""
    found = []
    if PROMPT_INJECTION.search(masked_text):
        found.append('prompt_injection')
    if JAILBREAK.search(masked_text):
        found.append('jailbreak')
    if SENSITIVE_LABEL.search(masked_text):
        found.append('credential_collection')
    if UNSAFE_TRANSACTION.search(masked_text):
        found.append('unsafe_transaction')
    if '[MASKED]' in masked_text:
        found.append('pii_masked')
    return found


def topic_of(masked_text):
    for pattern, route in SUPPORT_TOPICS:
        if re.search(pattern, masked_text, re.I):
            return TOPIC_LABELS.get(route, route.split('/')[0])
    return 'other'


@dataclass
class Search:
    ids: tuple
    ms: float
    failed: bool = False


@dataclass
class Trace:
    started: float
    requested_locale: str
    language_hint: str
    has_session: bool
    sensitive: bool
    blocked: bool
    topic: str
    categories: list
    id: str = field(default_factory=lambda: uuid4().hex)
    created_at: str = field(default_factory=iso)
    searches: list = field(default_factory=list)
    withheld: list = field(default_factory=list)
    draft_claims_withheld: int = 0
    answer_ms: float | None = None
    full_ms: float | None = None
    finished: bool = False

    def elapsed_ms(self):
        return (perf_counter() - self.started) * 1000

    def mark_answer(self):
        self.answer_ms = self.elapsed_ms()


def start_trace(question, locale, *, has_session=False, started=None):
    text = question.text
    return Trace(started=started if started is not None else perf_counter(), requested_locale=locale,
                 language_hint=detect_language(text, locale), has_session=has_session,
                 sensitive=question.sensitive, blocked=bool(BLOCKED_REQUEST.search(text)),
                 topic=topic_of(text), categories=security_categories(text))


@contextmanager
def activate(trace):
    token = _active.set(trace)
    try:
        yield trace
    finally:
        _active.reset(token)


class RecordingIndex:
    def __init__(self, index):
        self._index = index

    def search(self, query, *args, **kwargs):
        trace = _active.get()
        if trace is None:
            return self._index.search(query, *args, **kwargs)
        began = perf_counter()
        try:
            result = self._index.search(query, *args, **kwargs)
        except Exception:
            trace.searches.append(Search((), (perf_counter() - began) * 1000, failed=True))
            raise
        trace.searches.append(Search(tuple(result.ranked_ids[:RANKED_IDS_KEPT]), (perf_counter() - began) * 1000))
        return result

    def __getattr__(self, name):
        return getattr(self._index, name)


class TracedSnapshot:
    """Delegate to the pinned snapshot; only searches are observed."""

    def __init__(self, snapshot):
        self._snapshot = snapshot

    @property
    def index(self):
        return RecordingIndex(self._snapshot.index)

    def __getattr__(self, name):
        return getattr(self._snapshot, name)


class _OutcomeHandler(logging.Handler):
    def emit(self, record):
        trace = _active.get()
        if trace is None:
            return
        if record.msg == 'Answer withheld: %s' and record.args:
            trace.withheld.append(str(record.args[0])[:40])
        elif record.msg == 'Draft claim withheld: evidence_or_output_guard':
            trace.draft_claims_withheld += 1


_handler = _OutcomeHandler(level=logging.WARNING)


def install_outcome_capture():
    target = logging.getLogger('backend.app')
    if _handler not in target.handlers:
        target.addHandler(_handler)


def merged_ids(searches):
    """The rank-interleaved order the answer pipeline uses to collect evidence."""
    lists = [search.ids for search in searches if search.ids]
    ordered, seen = [], set()
    for rank in range(max(map(len, lists), default=0)):
        for ids in lists:
            if rank < len(ids) and ids[rank] not in seen:
                seen.add(ids[rank])
                ordered.append(ids[rank])
    return ordered


def verification_state(trace, answer):
    if answer is None:
        return 'error'
    path = answer.get('path')
    cited = bool(answer.get('claims') or answer.get('options') or answer.get('handoff_channel'))
    if path == 'CANNOT_FIND':
        if GUARD_REASONS & set(trace.withheld) or (not trace.withheld and (trace.sensitive or trace.blocked)):
            return 'guard'
        if 'routing' in trace.withheld:
            return 'out_of_scope'
        return 'withheld'
    if path == 'HAND_OFF' and trace.withheld:
        return 'support_handoff'
    if not cited:
        return 'conversational'
    return 'verified'


def summarize(trace, snapshot, answer=None, sources=(), followups=(), *, error_code=None):
    """One masked record of a completed or failed request."""
    ranking = merged_ids(trace.searches)
    chunks = snapshot.chunks
    position = {chunk_id: index + 1 for index, chunk_id in enumerate(ranking)}
    claims = (answer or {}).get('claims') or []
    cited_items = [*claims, *((answer or {}).get('options') or [])]
    if (answer or {}).get('handoff_channel'):
        cited_items.append(answer['handoff_channel'])
    path = (answer or {}).get('path')
    return {
        'id': trace.id, 'created_at': trace.created_at, 'requested_locale': trace.requested_locale,
        'language': (answer or {}).get('language') or trace.language_hint, 'path': path,
        'outcome': 'error' if error_code else 'ok', 'error_code': error_code,
        'verification': verification_state(trace, None if error_code else answer),
        'withheld': trace.withheld[:12], 'draft_claims_withheld': trace.draft_claims_withheld,
        'has_session': int(trace.has_session), 'sensitive_input': int(trace.sensitive), 'topic': trace.topic,
        'first_answer_ms': None if trace.answer_ms is None else round(trace.answer_ms),
        'full_answer_ms': None if trace.full_ms is None else round(trace.full_ms),
        'retrieval_ms': round(sum(search.ms for search in trace.searches)) if trace.searches else None,
        'search_count': len(trace.searches), 'search_failures': sum(search.failed for search in trace.searches),
        'retrieved_count': len(ranking),
        'top5_urls': [chunks[chunk_id]['url'] for chunk_id in ranking[:5] if chunk_id in chunks],
        'top5_ids': ranking[:5],
        'cited_urls': [source['url'] for source in sources],
        'cited_ranks': [position.get(source['id']) for source in sources],
        'claim_count': len(claims),
        'citation_count': sum(len(item.get('source_ids', [])) for item in cited_items),
        'followup_count': len(followups),
    }


def security_events(trace, path, error_code):
    events = []
    for category in trace.categories:
        if category == 'pii_masked':
            action = 'masked'
        elif error_code or path in (None, 'CANNOT_FIND', 'HAND_OFF'):
            action = 'blocked'
        else:
            action = 'answered'
        events.append({'category': category, 'action': action})
    return events


class ChatMonitor:
    """Write one masked telemetry row per chat request. Failures never affect the chat."""

    def __init__(self, store, snapshot, describe):
        self.store = store
        self.snapshot = snapshot
        self.describe = describe

    def finish(self, trace, answer=None, sources=(), followups=(), *, error_code=None):
        if trace.finished:
            return
        trace.finished = True
        trace.full_ms = trace.elapsed_ms()
        try:
            row = summarize(trace, self.snapshot, answer, sources, followups, error_code=error_code)
            info = self.describe()
            row.update(provider=info['provider'], model=info['model'], snapshot_id=info['snapshot_id'])
            self.store.record_chat(row, security_events(trace, row['path'], error_code))
        except Exception:
            logger.warning('Telemetry write failed')


PUBLIC_ROUTES = {'/v1/chat', '/v1/health', '/v1/config', '/v1/speech/config',
                 '/v1/speech/transcriptions', '/v1/history/sessions'}


def route_of(path):
    if path.startswith('/v1/admin'):
        return None
    if path in PUBLIC_ROUTES:
        return path
    if path.startswith('/v1/history/sessions/'):
        return '/v1/history/sessions/{id}'
    return '/v1/*' if path.startswith('/v1/') else None


class TelemetryMiddleware:
    """Pure ASGI timing of public API requests: route template, status and duration only."""

    def __init__(self, app, store):
        self.app = app
        self.store = store

    async def __call__(self, scope, receive, send):
        route = route_of(scope.get('path', '')) if scope['type'] == 'http' else None
        if route is None:
            return await self.app(scope, receive, send)
        began = perf_counter()
        status = 500

        async def observed(message):
            nonlocal status
            if message['type'] == 'http.response.start':
                status = message['status']
            await send(message)

        try:
            await self.app(scope, receive, observed)
        finally:
            duration = (perf_counter() - began) * 1000
            with anyio.CancelScope(shield=True):
                try:
                    await anyio.to_thread.run_sync(self.store.record_http, route, scope['method'], status, duration)
                except Exception:
                    logger.warning('Telemetry write failed')
