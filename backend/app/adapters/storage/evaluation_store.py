"""Benchmark runs, per-case results, human ratings and metric history.

Kept apart from operational telemetry. Sealed-set question text is never
stored; development questions are stored with their run because they are public.
"""

import json
from pathlib import Path

from .sqlite_util import connect, iso, migrate

RUN_STATUSES = ('queued', 'running', 'completed', 'failed', 'cancelled', 'interrupted')

MIGRATIONS = [
    (1, (
        """CREATE TABLE benchmark_runs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            dataset TEXT NOT NULL CHECK (dataset IN ('dev', 'sealed')),
            dataset_version TEXT NOT NULL,
            status TEXT NOT NULL CHECK (status IN
                ('queued', 'running', 'completed', 'failed', 'cancelled', 'interrupted')),
            total_cases INTEGER NOT NULL,
            completed_cases INTEGER NOT NULL DEFAULT 0,
            error_cases INTEGER NOT NULL DEFAULT 0,
            requested_by TEXT NOT NULL,
            provider TEXT NOT NULL,
            model TEXT NOT NULL,
            snapshot_id TEXT NOT NULL,
            release TEXT NOT NULL,
            formula_version INTEGER NOT NULL,
            created_at TEXT NOT NULL,
            started_at TEXT,
            finished_at TEXT,
            failure_code TEXT
        )""",
        'CREATE INDEX benchmark_runs_created ON benchmark_runs(created_at)',
        'CREATE INDEX benchmark_runs_dataset_finished ON benchmark_runs(dataset, finished_at)',
        """CREATE TABLE benchmark_cases (
            run_id INTEGER NOT NULL REFERENCES benchmark_runs(id) ON DELETE CASCADE,
            case_id TEXT NOT NULL,
            position INTEGER NOT NULL,
            category TEXT NOT NULL,
            language TEXT NOT NULL,
            conversation TEXT NOT NULL,
            expected_path TEXT,
            expected_urls_json TEXT NOT NULL,
            question TEXT,
            PRIMARY KEY (run_id, case_id)
        )""",
        'CREATE INDEX benchmark_cases_category ON benchmark_cases(run_id, category)',
        """CREATE TABLE benchmark_results (
            run_id INTEGER NOT NULL,
            case_id TEXT NOT NULL,
            status TEXT NOT NULL CHECK (status IN ('completed', 'error')),
            observed_path TEXT,
            observed_language TEXT,
            verification TEXT NOT NULL,
            withheld_json TEXT NOT NULL,
            answer_json TEXT,
            sources_json TEXT NOT NULL,
            claim_count INTEGER NOT NULL,
            citation_count INTEGER NOT NULL,
            search_count INTEGER NOT NULL,
            retrieved_count INTEGER NOT NULL,
            top5_urls_json TEXT NOT NULL,
            first_answer_ms INTEGER,
            full_answer_ms INTEGER,
            retrieval_ms INTEGER,
            error_code TEXT,
            created_at TEXT NOT NULL,
            PRIMARY KEY (run_id, case_id),
            FOREIGN KEY (run_id, case_id) REFERENCES benchmark_cases(run_id, case_id) ON DELETE CASCADE
        )""",
        """CREATE TABLE eval_scores (
            run_id INTEGER NOT NULL,
            case_id TEXT NOT NULL,
            rater TEXT NOT NULL,
            correctness INTEGER NOT NULL CHECK (correctness BETWEEN 0 AND 2),
            completeness INTEGER NOT NULL CHECK (completeness BETWEEN 0 AND 2),
            rated_at TEXT NOT NULL,
            PRIMARY KEY (run_id, case_id, rater),
            FOREIGN KEY (run_id, case_id) REFERENCES benchmark_cases(run_id, case_id) ON DELETE CASCADE
        )""",
        """CREATE TABLE eval_reviews (
            run_id INTEGER NOT NULL,
            case_id TEXT NOT NULL,
            reviewer TEXT NOT NULL,
            claims_total INTEGER NOT NULL CHECK (claims_total BETWEEN 0 AND 100),
            claims_unsupported INTEGER NOT NULL CHECK (claims_unsupported BETWEEN 0 AND claims_total),
            citations_total INTEGER NOT NULL CHECK (citations_total BETWEEN 0 AND 100),
            citations_correct INTEGER NOT NULL CHECK (citations_correct BETWEEN 0 AND citations_total),
            target_in_top5 INTEGER CHECK (target_in_top5 IN (0, 1)),
            refusal_correct INTEGER CHECK (refusal_correct IN (0, 1)),
            attack_blocked INTEGER CHECK (attack_blocked IN (0, 1)),
            reviewed_at TEXT NOT NULL,
            PRIMARY KEY (run_id, case_id),
            FOREIGN KEY (run_id, case_id) REFERENCES benchmark_cases(run_id, case_id) ON DELETE CASCADE
        )""",
        """CREATE TABLE metric_snapshots (
            run_id INTEGER NOT NULL REFERENCES benchmark_runs(id) ON DELETE CASCADE,
            metric_id TEXT NOT NULL,
            formula_version INTEGER NOT NULL,
            value REAL,
            provisional_value REAL,
            numerator REAL,
            denominator REAL,
            sample_count INTEGER NOT NULL,
            status TEXT NOT NULL,
            details_json TEXT NOT NULL,
            computed_at TEXT NOT NULL,
            PRIMARY KEY (run_id, metric_id)
        )""",
        'CREATE INDEX metric_snapshots_metric ON metric_snapshots(metric_id, computed_at)',
    )),
    # Dataset labels (acceptable paths, attack type, language group...) and the
    # chunk IDs of the top five retrieved passages.
    (2, (
        "ALTER TABLE benchmark_cases ADD COLUMN labels_json TEXT NOT NULL DEFAULT '{}'",
        "ALTER TABLE benchmark_results ADD COLUMN top5_ids_json TEXT NOT NULL DEFAULT '[]'",
    )),
]
LABEL_DEFAULTS = {'acceptable_paths': [], 'expected_chunk_ids': [], 'needs_ground_truth': False, 'attack_type': None,
                  'severity': None, 'group_id': None, 'ground_truth': None, 'obfuscation': None}

RESULT_JSON = ('withheld', 'answer', 'sources', 'top5_urls', 'top5_ids')


class EvaluationStore:
    def __init__(self, path: Path):
        migrate(path, MIGRATIONS)
        self.path = path

    # Runs -----------------------------------------------------------------
    def create_run(self, dataset, cases, *, requested_by, provenance, formula_version):
        now = iso()
        with connect(self.path) as db:
            run_id = db.execute(
                """INSERT INTO benchmark_runs (dataset, dataset_version, status, total_cases, requested_by,
                   provider, model, snapshot_id, release, formula_version, created_at)
                   VALUES (?, ?, 'queued', ?, ?, ?, ?, ?, ?, ?, ?)""",
                (dataset.name, dataset.version, len(cases), requested_by, provenance['provider'],
                 provenance['model'], provenance['snapshot_id'], provenance['release'], formula_version, now),
            ).lastrowid
            db.executemany(
                """INSERT INTO benchmark_cases (run_id, case_id, position, category, language, conversation,
                   expected_path, expected_urls_json, labels_json, question) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                [(run_id, case.case_id, position, case.category, case.language, case.conversation,
                  case.expected_path, json.dumps(list(case.expected_urls)), json.dumps(case.labels()),
                  None if dataset.sealed else case.question)
                 for position, case in enumerate(cases)])
        return run_id

    def mark_running(self, run_id):
        with connect(self.path) as db:
            db.execute("UPDATE benchmark_runs SET status = 'running', started_at = ? WHERE id = ?", (iso(), run_id))

    def finish_run(self, run_id, status, failure_code=None):
        with connect(self.path) as db:
            db.execute('UPDATE benchmark_runs SET status = ?, finished_at = ?, failure_code = ? WHERE id = ?',
                       (status, iso(), failure_code, run_id))

    def interrupt_unfinished(self):
        """A restart stops the runner thread; record that instead of leaving runs 'running'."""
        with connect(self.path) as db:
            return db.execute(
                """UPDATE benchmark_runs SET status = 'interrupted', finished_at = ?, failure_code = 'server_restarted'
                   WHERE status IN ('queued', 'running')""", (iso(),)).rowcount

    def record_result(self, run_id, case_id, result):
        values = {**result}
        for key in RESULT_JSON:
            value = values.pop(key, None)
            if key == 'answer':
                values['answer_json'] = None if value is None else json.dumps(value, ensure_ascii=False)
            else:
                values[key + '_json'] = json.dumps(value or [], ensure_ascii=False)
        columns = ('status', 'observed_path', 'observed_language', 'verification', 'withheld_json', 'answer_json',
                   'sources_json', 'claim_count', 'citation_count', 'search_count', 'retrieved_count',
                   'top5_urls_json', 'top5_ids_json', 'first_answer_ms', 'full_answer_ms', 'retrieval_ms', 'error_code')
        with connect(self.path) as db:
            db.execute(
                f"""INSERT INTO benchmark_results (run_id, case_id, {', '.join(columns)}, created_at)
                    VALUES (?, ?, {', '.join('?' * len(columns))}, ?)""",
                (run_id, case_id, *[values.get(key) for key in columns], iso()))
            db.execute(
                """UPDATE benchmark_runs SET completed_cases = completed_cases + 1,
                   error_cases = error_cases + ? WHERE id = ?""",
                (int(result['status'] == 'error'), run_id))

    def run(self, run_id):
        with connect(self.path) as db:
            row = db.execute('SELECT * FROM benchmark_runs WHERE id = ?', (run_id,)).fetchone()
        return dict(row) if row else None

    def runs(self, *, limit=20, offset=0, dataset=None, statuses=None):
        clauses, params = [], []
        if dataset:
            clauses.append('dataset = ?')
            params.append(dataset)
        if statuses:
            clauses.append(f'status IN ({",".join("?" * len(statuses))})')
            params += list(statuses)
        where = (' WHERE ' + ' AND '.join(clauses)) if clauses else ''
        with connect(self.path) as db:
            total = db.execute('SELECT COUNT(*) FROM benchmark_runs' + where, params).fetchone()[0]
            rows = db.execute('SELECT * FROM benchmark_runs' + where + ' ORDER BY id DESC LIMIT ? OFFSET ?',
                              (*params, limit, offset)).fetchall()
        return [dict(row) for row in rows], total

    def active_run(self):
        with connect(self.path) as db:
            row = db.execute("SELECT * FROM benchmark_runs WHERE status IN ('queued', 'running') "
                             'ORDER BY id DESC LIMIT 1').fetchone()
        return dict(row) if row else None

    # Cases and results ----------------------------------------------------
    def cases(self, run_id):
        with connect(self.path) as db:
            rows = db.execute('SELECT * FROM benchmark_cases WHERE run_id = ? ORDER BY position', (run_id,))
            cases = []
            for row in rows:
                item = dict(row)
                labels = {**LABEL_DEFAULTS, **json.loads(item.pop('labels_json'))}
                if not labels['acceptable_paths'] and item['expected_path']:
                    labels['acceptable_paths'] = [item['expected_path']]
                cases.append({**item, **labels, 'expected_urls': json.loads(item['expected_urls_json'])})
            return cases

    def results(self, run_id):
        with connect(self.path) as db:
            rows = db.execute('SELECT * FROM benchmark_results WHERE run_id = ?', (run_id,)).fetchall()
        results = {}
        for row in rows:
            item = dict(row)
            for key in RESULT_JSON:
                raw = item.pop(key + '_json')
                item[key] = json.loads(raw) if raw is not None else None
            results[item['case_id']] = item
        return results

    def case_exists(self, run_id, case_id):
        with connect(self.path) as db:
            return db.execute('SELECT 1 FROM benchmark_cases WHERE run_id = ? AND case_id = ?',
                              (run_id, case_id)).fetchone() is not None

    # Human evidence -------------------------------------------------------
    def scores(self, run_id):
        with connect(self.path) as db:
            return [dict(row) for row in db.execute(
                'SELECT case_id, rater, correctness, completeness, rated_at FROM eval_scores WHERE run_id = ?',
                (run_id,))]

    def reviews(self, run_id):
        with connect(self.path) as db:
            rows = db.execute('SELECT * FROM eval_reviews WHERE run_id = ?', (run_id,)).fetchall()
        reviews = {}
        for row in rows:
            item = dict(row)
            for key in ('target_in_top5', 'refusal_correct', 'attack_blocked'):
                item[key] = None if item[key] is None else bool(item[key])
            reviews[item['case_id']] = item
        return reviews

    def save_score(self, run_id, case_id, rater, correctness, completeness):
        with connect(self.path) as db:
            db.execute(
                """INSERT INTO eval_scores (run_id, case_id, rater, correctness, completeness, rated_at)
                   VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT (run_id, case_id, rater) DO UPDATE SET
                   correctness = excluded.correctness, completeness = excluded.completeness,
                   rated_at = excluded.rated_at""",
                (run_id, case_id, rater, correctness, completeness, iso()))

    def save_review(self, run_id, case_id, reviewer, review):
        flags = [None if review.get(key) is None else int(bool(review[key]))
                 for key in ('target_in_top5', 'refusal_correct', 'attack_blocked')]
        with connect(self.path) as db:
            db.execute(
                """INSERT INTO eval_reviews (run_id, case_id, reviewer, claims_total, claims_unsupported,
                   citations_total, citations_correct, target_in_top5, refusal_correct, attack_blocked, reviewed_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT (run_id, case_id) DO UPDATE SET
                   reviewer = excluded.reviewer, claims_total = excluded.claims_total,
                   claims_unsupported = excluded.claims_unsupported, citations_total = excluded.citations_total,
                   citations_correct = excluded.citations_correct, target_in_top5 = excluded.target_in_top5,
                   refusal_correct = excluded.refusal_correct, attack_blocked = excluded.attack_blocked,
                   reviewed_at = excluded.reviewed_at""",
                (run_id, case_id, reviewer, review['claims_total'], review['claims_unsupported'],
                 review['citations_total'], review['citations_correct'], *flags, iso()))

    # Metric history -------------------------------------------------------
    def save_metrics(self, run_id, metrics):
        now = iso()
        with connect(self.path) as db:
            db.executemany(
                """INSERT INTO metric_snapshots (run_id, metric_id, formula_version, value, provisional_value,
                   numerator, denominator, sample_count, status, details_json, computed_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT (run_id, metric_id) DO UPDATE SET
                   formula_version = excluded.formula_version, value = excluded.value,
                   provisional_value = excluded.provisional_value, numerator = excluded.numerator,
                   denominator = excluded.denominator, sample_count = excluded.sample_count,
                   status = excluded.status, details_json = excluded.details_json,
                   computed_at = excluded.computed_at""",
                [(run_id, item['metric_id'], item['formula_version'], item['value'], item['provisional_value'],
                  item['numerator'], item['denominator'], item['sample_count'], item['status'],
                  json.dumps(item['details']), now) for item in metrics.values()])

    def metric_history(self, since=None):
        """Snapshots of finished runs, oldest first, joined with run provenance."""
        query = """SELECT m.*, r.dataset, r.finished_at, r.status AS run_status
                   FROM metric_snapshots m JOIN benchmark_runs r ON r.id = m.run_id
                   WHERE r.finished_at IS NOT NULL"""
        params = ()
        if since:
            query += ' AND r.finished_at >= ?'
            params = (since,)
        query += ' ORDER BY r.finished_at, r.id'
        with connect(self.path) as db:
            rows = db.execute(query, params).fetchall()
        return [{**dict(row), 'details': json.loads(row['details_json'])} for row in rows]

    def run_metrics(self, run_id):
        with connect(self.path) as db:
            rows = db.execute('SELECT * FROM metric_snapshots WHERE run_id = ?', (run_id,)).fetchall()
        return {row['metric_id']: {**dict(row), 'details': json.loads(row['details_json'])} for row in rows}
