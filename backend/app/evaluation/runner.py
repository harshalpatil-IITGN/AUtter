"""Run a benchmark dataset through the same verified answer function as /v1/chat.

Runs execute one case at a time in a background thread so a dashboard request
returns immediately. Results go to the evaluation store, never to operational
telemetry. Every case is masked exactly like a chat message before it reaches
the pipeline, and multi-turn cases carry the same bounded context the
full-page chat would supply.
"""

import logging
import os
from pathlib import Path
from threading import Event, Lock, Thread

from backend.app.adapters.storage.chat_history import context_turn
from backend.app.domain.live_snapshot import ROOT
from backend.app.guardrails.mask import mask_question
from backend.app.telemetry import activate, start_trace, summarize

from . import datasets
from .definitions import CATEGORY_IDS, FORMULA_VERSION
from .metrics import category_summary, case_verdicts, compute_run_metrics

logger = logging.getLogger(__name__)


class BenchmarkBusy(RuntimeError):
    pass


def release_id(root: Path = ROOT):
    """Code provenance for a run: AUTTAR_RELEASE, else the checked-out Git commit."""
    configured = (os.environ.get('AUTTAR_RELEASE') or '').strip()
    if configured:
        return configured[:64]
    try:
        head = (root / '.git' / 'HEAD').read_text(encoding='utf-8').strip()
        if not head.startswith('ref: '):
            return head[:40]
        ref = head[5:]
        loose = root / '.git' / ref
        if loose.is_file():
            return loose.read_text(encoding='utf-8').strip()[:40]
        for line in (root / '.git' / 'packed-refs').read_text(encoding='utf-8').splitlines():
            if line.endswith(' ' + ref):
                return line.split()[0][:40]
    except OSError:
        pass
    return 'unknown'


def refresh_metrics(store, run_id):
    """Recompute and store a run's metric snapshot from its current evidence."""
    cases, results = store.cases(run_id), store.results(run_id)
    scores, reviews = store.scores(run_id), store.reviews(run_id)
    metrics = compute_run_metrics(cases, results, scores, reviews)
    store.save_metrics(run_id, metrics)
    return metrics


def run_summary(store, run_id):
    cases, results = store.cases(run_id), store.results(run_id)
    scores, reviews = store.scores(run_id), store.reviews(run_id)
    verdicts = case_verdicts(cases, results, scores, reviews)
    counts = {key: sum(1 for value in verdicts.values() if value == key)
              for key in ('passed', 'failed', 'pending_review', 'not_run')}
    return verdicts, counts, category_summary(cases, verdicts, CATEGORY_IDS)


class BenchmarkRunner:
    def __init__(self, store, *, produce, snapshot, describe):
        self.store = store
        self.produce = produce
        self.snapshot = snapshot
        self.describe = describe
        self._lock = Lock()
        self._thread = None
        self._cancel = Event()
        self._run_id = None
        store.interrupt_unfinished()

    def start(self, dataset_name, requested_by):
        dataset = datasets.load(dataset_name)
        with self._lock:
            if self._thread is not None and self._thread.is_alive():
                raise BenchmarkBusy()
            info = self.describe()
            provenance = {'provider': info['provider'], 'model': info['model'],
                          'snapshot_id': info['snapshot_id'], 'release': release_id()}
            run_id = self.store.create_run(dataset, dataset.cases, requested_by=requested_by,
                                           provenance=provenance, formula_version=FORMULA_VERSION)
            self._cancel = Event()
            self._run_id = run_id
            self._thread = Thread(target=self._execute, args=(run_id, dataset, self._cancel),
                                  name=f'auttar-benchmark-{run_id}', daemon=True)
            self._thread.start()
        return run_id

    def cancel(self, run_id):
        with self._lock:
            if self._run_id != run_id or self._thread is None or not self._thread.is_alive():
                return False
            self._cancel.set()
            return True

    def wait(self, timeout=None):
        thread = self._thread
        if thread is not None:
            thread.join(timeout)

    def run_case(self, case, contexts):
        question = mask_question(case.question)
        group, _, stage = case.conversation.partition('-')
        context = list(contexts.get(group, [])) if stage == 'next' else []
        trace = start_trace(question, case.language)
        answer, sources, followups, error = None, [], [], None
        try:
            with activate(trace):
                answer, sources, followups = self.produce(question, case.language, context)
            trace.mark_answer()
        except Exception:
            # Provider exceptions can carry passage text; keep a fixed code only.
            error = 'answer_unavailable'
        trace.full_ms = trace.elapsed_ms()
        if stage in ('start', 'next') and answer is not None:
            saved = '[Sensitive question omitted]' if question.sensitive else question.text
            turn = context_turn(saved, answer)
            if turn is not None:
                contexts[group] = (contexts.get(group, []) + [turn])[-4:]
        row = summarize(trace, self.snapshot, answer, sources, followups, error_code=error)
        return {
            'status': 'error' if error else 'completed', 'observed_path': row['path'],
            'observed_language': row['language'], 'verification': row['verification'],
            'withheld': row['withheld'],
            'answer': None if answer is None else {'answer': answer, 'followups': list(followups)},
            'sources': [{key: source.get(key, '') for key in ('id', 'url', 'title')} for source in sources],
            'claim_count': row['claim_count'], 'citation_count': row['citation_count'],
            'search_count': row['search_count'], 'retrieved_count': row['retrieved_count'],
            'top5_urls': row['top5_urls'], 'top5_ids': row['top5_ids'], 'first_answer_ms': row['first_answer_ms'],
            'full_answer_ms': row['full_answer_ms'], 'retrieval_ms': row['retrieval_ms'], 'error_code': error,
        }

    def _execute(self, run_id, dataset, cancel):
        status, failure, errors, completed = 'completed', None, 0, 0
        try:
            self.store.mark_running(run_id)
            contexts = {}
            for case in dataset.cases:
                if cancel.is_set():
                    status = 'cancelled'
                    break
                result = self.run_case(case, contexts)
                self.store.record_result(run_id, case.case_id, result)
                completed += 1
                errors += result['status'] == 'error'
            if status == 'completed' and completed and errors == completed:
                status, failure = 'failed', 'all_cases_failed'
        except Exception:
            status, failure = 'failed', 'runner_error'
            logger.warning('Benchmark run failed')
        finally:
            try:
                self.store.finish_run(run_id, status, failure)
                refresh_metrics(self.store, run_id)
            except Exception:
                logger.warning('Benchmark run could not be finalized')
