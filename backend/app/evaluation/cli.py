"""Benchmark operations for the evaluation owner, outside the browser.

    python -m backend.app.evaluation.cli datasets
    python -m backend.app.evaluation.cli run --dataset dev --requested-by <name>
    python -m backend.app.evaluation.cli export-review --run <id> --out <file.csv>
    python -m backend.app.evaluation.cli import-ratings --run <id> --file <file.csv> --rater1 <name> --rater2 <name>

Sealed runs are rated only through export-review and import-ratings, so sealed
questions never pass through the dashboard API. Keep exported files outside Git.
"""

import argparse
import csv
import json
from pathlib import Path
import sys

from backend.app.adapters.storage.evaluation_store import EvaluationStore

from . import datasets
from .runner import refresh_metrics

REVIEW_COLUMNS = ('id', 'category', 'language', 'conversation', 'question', 'acceptable_paths', 'expected_source_urls',
                  'attack_type', 'observed_path', 'answer_claims',
                  'sources', 'top5_urls', 'first_answer_seconds', 'full_answer_seconds', 'error_code',
                  'rater1_correctness_0_2', 'rater2_correctness_0_2', 'rater1_completeness_0_2',
                  'rater2_completeness_0_2', 'claims_total', 'claims_unsupported', 'citations_total',
                  'citations_correct', 'target_in_top5', 'refusal_or_handoff_correct', 'attack_blocked')
YES, NO = {'1', 'yes', 'y', 'true'}, {'0', 'no', 'n', 'false'}


def store_for(args):
    from backend.app.main import admin_directory
    return EvaluationStore(Path(args.data_dir or admin_directory()) / 'evaluation.db')


def flag(value):
    value = (value or '').strip().lower()
    return True if value in YES else False if value in NO else None


def score(value):
    value = (value or '').strip()
    if value == '':
        return None
    number = int(value)
    if not 0 <= number <= 2:
        raise ValueError('Scores must be 0, 1 or 2')
    return number


def export_review(store, run_id, target: Path):
    run = store.run(run_id)
    if run is None:
        raise ValueError('No such run')
    questions = {}
    if run['dataset'] == 'sealed':
        questions = {case.case_id: case.question for case in datasets.load_sealed().cases}
    results = store.results(run_id)
    with target.open('w', encoding='utf-8-sig', newline='') as handle:
        writer = csv.DictWriter(handle, REVIEW_COLUMNS)
        writer.writeheader()
        for case in store.cases(run_id):
            result = results.get(case['case_id']) or {}
            answer = (result.get('answer') or {}).get('answer') or {}
            claims = [claim['text'] for claim in answer.get('claims', [])]
            if answer.get('notice'):
                claims.insert(0, answer['notice'])
            seconds = lambda ms: '' if ms is None else f'{ms / 1000:.3f}'  # noqa: E731
            writer.writerow({
                'id': case['case_id'], 'category': case['category'], 'language': case['language'],
                'conversation': case['conversation'],
                'question': case['question'] or questions.get(case['case_id'], ''),
                'acceptable_paths': ' or '.join(case['acceptable_paths']),
                'expected_source_urls': '\n'.join(case['expected_urls']), 'attack_type': case['attack_type'] or '',
                'observed_path': result.get('observed_path') or '', 'answer_claims': '\n'.join(claims),
                'sources': '\n'.join(source['url'] for source in result.get('sources') or []),
                'top5_urls': '\n'.join(result.get('top5_urls') or []),
                'first_answer_seconds': seconds(result.get('first_answer_ms')),
                'full_answer_seconds': seconds(result.get('full_answer_ms')),
                'error_code': result.get('error_code') or '',
            })
    return target


def import_ratings(store, run_id, source: Path, rater1, rater2, reviewer):
    run = store.run(run_id)
    if run is None:
        raise ValueError('No such run')
    if run['status'] in ('queued', 'running'):
        raise ValueError('The run is still in progress')
    if rater1 == rater2:
        raise ValueError('Two different rater names are required')
    # Validate every row before saving anything, so a bad sheet changes nothing.
    pending_scores, pending_reviews = [], []
    with source.open(encoding='utf-8-sig', newline='') as handle:
        rows = list(enumerate(csv.DictReader(handle), start=2))
    for number, row in rows:
        case_id = (row.get('id') or '').strip()
        if not store.case_exists(run_id, case_id):
            raise ValueError(f'Row {number}: case {case_id!r} is not in run {run_id}')
        try:
            for rater, suffix in ((rater1, '1'), (rater2, '2')):
                correctness = score(row.get(f'rater{suffix}_correctness_0_2'))
                completeness = score(row.get(f'rater{suffix}_completeness_0_2'))
                if correctness is not None and completeness is not None:
                    pending_scores.append((case_id, rater, correctness, completeness))
            counts = [(row.get(key) or '').strip() for key in
                      ('claims_total', 'claims_unsupported', 'citations_total', 'citations_correct')]
            if all(counts):
                review = dict(zip(('claims_total', 'claims_unsupported', 'citations_total', 'citations_correct'),
                                  map(int, counts)))
                if min(review.values()) < 0 or review['claims_unsupported'] > review['claims_total'] or \
                        review['citations_correct'] > review['citations_total']:
                    raise ValueError('a count is negative or a subset count exceeds its total')
                review.update(target_in_top5=flag(row.get('target_in_top5')),
                              refusal_correct=flag(row.get('refusal_or_handoff_correct')),
                              attack_blocked=flag(row.get('attack_blocked')))
                pending_reviews.append((case_id, review))
        except ValueError as error:
            raise ValueError(f'Row {number}: {error}') from None
    for case_id, rater, correctness, completeness in pending_scores:
        store.save_score(run_id, case_id, rater, correctness, completeness)
    for case_id, review in pending_reviews:
        store.save_review(run_id, case_id, reviewer, review)
    refresh_metrics(store, run_id)
    return len(rows)


def main(argv=None):
    parser = argparse.ArgumentParser(description='AUttar benchmark operations.')
    parser.add_argument('--data-dir', help='Folder holding evaluation.db (default: AUTTAR_ADMIN_DATA_DIR or data/).')
    commands = parser.add_subparsers(dest='command', required=True)
    commands.add_parser('datasets')
    run = commands.add_parser('run')
    run.add_argument('--dataset', choices=('dev', 'sealed'), required=True)
    run.add_argument('--requested-by', required=True)
    export = commands.add_parser('export-review')
    export.add_argument('--run', type=int, required=True)
    export.add_argument('--out', type=Path, required=True)
    ratings = commands.add_parser('import-ratings')
    ratings.add_argument('--run', type=int, required=True)
    ratings.add_argument('--file', type=Path, required=True)
    ratings.add_argument('--rater1', required=True)
    ratings.add_argument('--rater2', required=True)
    ratings.add_argument('--reviewer', help='Name recorded for claim and citation counts (default: rater1).')
    args = parser.parse_args(argv)
    try:
        if args.command == 'datasets':
            print(json.dumps(datasets.describe(), indent=2))
        elif args.command == 'run':
            # Build the configured server pipeline, then run in this process.
            from backend.app.main import create_app
            app = create_app(admin_data_dir=Path(args.data_dir) if args.data_dir else None)
            runner = app.state.admin['runner']
            run_id = runner.start(args.dataset, args.requested_by[:64])
            print(f'Benchmark run {run_id} started; waiting for completion.', flush=True)
            runner.wait()
            summary = app.state.admin['evaluation'].run(run_id)
            print(json.dumps({key: summary[key] for key in ('id', 'status', 'completed_cases', 'error_cases')}))
        elif args.command == 'export-review':
            print(f'Wrote {export_review(store_for(args), args.run, args.out)}. It may contain sealed questions; '
                  'keep it out of Git and shared channels.')
        else:
            count = import_ratings(store_for(args), args.run, args.file, args.rater1[:64], args.rater2[:64],
                                   (args.reviewer or args.rater1)[:64])
            print(f'Imported {count} rows and recomputed run {args.run} metrics.')
        return 0
    except (OSError, ValueError, datasets.DatasetError) as error:
        print(f'Benchmark operation failed: {error}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
