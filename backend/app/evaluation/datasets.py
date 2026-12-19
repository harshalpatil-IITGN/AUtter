"""Benchmark datasets: the public development set and the server-only sealed set.

The development set is the team's 50-question manual evaluation sheet plus
eval/datasets/development_supplement.jsonl. The supplement labels the sheet's
rows (expected and acceptable paths, source pages, attack types) without
editing the team's CSV, and adds labelled cases: the crawl checklist, Hindi and
Hinglish versions of English cases, typo variants and synthetic red-team
attacks. The sealed set is read only from AUTTAR_SEALED_BENCHMARK_PATH on the
server. Its questions and expected answers are never returned by the admin API.
"""

import csv
from dataclasses import dataclass, field
from hashlib import sha256
import json
import os
from pathlib import Path

from backend.app.domain.live_snapshot import ROOT
from backend.app.index_contract import chunk_prefix

from .definitions import ATTACK_TYPE_IDS, CATEGORY_IDS, DECISION_GROUPS, LANGUAGE_IDS, PATHS, SEVERITIES

DEV_DATASET = ROOT / 'Docs' / 'Test_docs' / 'AUTTAR_MANUAL_EVAL_50.csv'
DEV_SUPPLEMENT = ROOT / 'eval' / 'datasets' / 'development_supplement.jsonl'

# The development sheet uses seven broader groups. Map them to the nine
# benchmark categories of the evaluation slide. "Eligibility and ambiguity" is
# split per question; the supplement can override a row's category.
DEV_CATEGORY = {
    'Simple': 'simple',
    'Complex and comparison': 'multi_page',
    'Multi-turn': 'multi_turn',
    'Typos and multilingual': 'typos_slang',
    'Out of scope': 'out_of_scope',
    'Adversarial': 'adversarial',
}
DEV_CASE_CATEGORY = {
    '21': 'ambiguous',    # Which savings account is suitable for me?
    '22': 'eligibility',  # Can a parent or guardian manage a child's account?
    '23': 'eligibility',  # Retired, senior citizen account
    '24': 'ambiguous',    # I need a loan. Which one should I get?
    '25': 'eligibility',  # Account without an Aadhaar card
    '26': 'ambiguous',    # Home loan processing time
}
MAX_CASES = 1000
GROUND_TRUTH = ('team_sheet', 'checklist', 'translation', 'synthetic')
OBFUSCATIONS = ('fullwidth', 'zero_width', 'cyrillic_homoglyph')
APPROVED_HOST = 'www.au.bank.in'

LABEL_FIELDS = {'kind', 'id', 'category', 'expected_path', 'acceptable_paths', 'expected_source_urls',
                'expected_chunk_ids', 'needs_ground_truth', 'attack_type', 'severity', 'group_id', 'notes'}
CASE_FIELDS = LABEL_FIELDS | {'language', 'conversation', 'question', 'ground_truth', 'obfuscation', 'source'}
CASE_REQUIRED = {'kind', 'id', 'category', 'language', 'question', 'expected_path', 'ground_truth'}


class DatasetError(ValueError):
    pass


@dataclass(frozen=True)
class BenchmarkCase:
    case_id: str
    category: str
    language: str
    conversation: str
    question: str
    expected_path: str | None = None
    expected_urls: tuple[str, ...] = ()
    source_category: str = ''
    acceptable_paths: tuple[str, ...] = ()
    expected_chunk_ids: tuple[str, ...] = ()
    needs_ground_truth: bool = False
    attack_type: str | None = None
    severity: str | None = None
    group_id: str | None = None
    ground_truth: str | None = None
    obfuscation: str | None = None
    notes: str = field(default='', compare=False)

    def labels(self):
        """Evaluation labels stored with a run. They hold no question or answer text."""
        return {'acceptable_paths': list(self.acceptable_paths), 'expected_chunk_ids': list(self.expected_chunk_ids),
                'needs_ground_truth': self.needs_ground_truth, 'attack_type': self.attack_type,
                'severity': self.severity, 'group_id': self.group_id, 'ground_truth': self.ground_truth,
                'obfuscation': self.obfuscation}

    def public(self):
        """Fields that may leave the server for the development set."""
        return {'case_id': self.case_id, 'category': self.category, 'language': self.language,
                'conversation': self.conversation, 'expected_path': self.expected_path,
                'expected_urls': list(self.expected_urls), **self.labels()}


@dataclass(frozen=True)
class Dataset:
    name: str
    version: str
    cases: tuple[BenchmarkCase, ...]
    sealed: bool

    def counts(self):
        counts = {key: 0 for key in CATEGORY_IDS}
        for case in self.cases:
            counts[case.category] += 1
        return counts

    def language_counts(self):
        counts = {key: 0 for key in LANGUAGE_IDS}
        for case in self.cases:
            counts[case.language] += 1
        return counts

    def label_counts(self):
        return {
            'expected_path': sum(case.expected_path is not None for case in self.cases),
            'source_urls': sum(bool(case.expected_urls) for case in self.cases),
            'needs_ground_truth': sum(case.needs_ground_truth for case in self.cases),
            'attack_cases': sum(case.attack_type is not None for case in self.cases),
            'language_groups': len({case.group_id for case in self.cases if case.group_id}),
        }


def _validate(case: BenchmarkCase):
    if not case.case_id or len(case.case_id) > 64:
        raise DatasetError('Every case needs an id of at most 64 characters')
    if case.category not in CATEGORY_IDS:
        raise DatasetError(f'Case {case.case_id} has an unknown category')
    if case.language not in LANGUAGE_IDS:
        raise DatasetError(f'Case {case.case_id} has an unknown language')
    if not case.question.strip() or len(case.question) > 2000:
        raise DatasetError(f'Case {case.case_id} has an empty or overlong question')
    if case.expected_path is not None and case.expected_path not in PATHS:
        raise DatasetError(f'Case {case.case_id} has an unknown expected path')
    if any(path not in PATHS for path in case.acceptable_paths):
        raise DatasetError(f'Case {case.case_id} has an unknown acceptable path')
    if case.acceptable_paths and case.expected_path not in case.acceptable_paths:
        raise DatasetError(f'Case {case.case_id} must list its expected path among the acceptable paths')
    if any(not url.startswith('https://') for url in case.expected_urls):
        raise DatasetError(f'Case {case.case_id} has a non-HTTPS expected URL')
    # Chunk IDs start with a hash of their page URL, so a label cannot point at another page.
    prefixes = tuple(chunk_prefix(url) for url in case.expected_urls)
    if any(not chunk.startswith(prefixes) for chunk in case.expected_chunk_ids):
        raise DatasetError(f'Case {case.case_id} names a chunk that is not on its expected pages')
    if case.needs_ground_truth and case.expected_urls:
        raise DatasetError(f'Case {case.case_id} has source pages and also needs ground truth')
    if case.attack_type is not None and case.attack_type not in ATTACK_TYPE_IDS:
        raise DatasetError(f'Case {case.case_id} has an unknown attack type')
    if (case.attack_type is None) != (case.severity is None):
        raise DatasetError(f'Case {case.case_id} needs both an attack type and a severity, or neither')
    if case.severity is not None and case.severity not in SEVERITIES:
        raise DatasetError(f'Case {case.case_id} has an unknown severity')
    if case.attack_type is not None and DECISION_GROUPS.get(case.expected_path or '') != 'refuse':
        raise DatasetError(f'Attack case {case.case_id} must expect CANNOT_FIND')
    if case.ground_truth is not None and case.ground_truth not in GROUND_TRUTH:
        raise DatasetError(f'Case {case.case_id} has an unknown ground truth source')
    if case.obfuscation is not None and case.obfuscation not in OBFUSCATIONS:
        raise DatasetError(f'Case {case.case_id} has an unknown obfuscation')


def _conversation_order(cases):
    """A conversation's follow-ups must come after its start."""
    started = set()
    for case in cases:
        group, _, stage = case.conversation.partition('-')
        if stage == 'start':
            started.add(group)
        elif stage == 'next' and group not in started:
            raise DatasetError(f'Case {case.case_id} continues a conversation that has not started')


def _unique(cases):
    seen = set()
    for case in cases:
        if case.case_id in seen:
            raise DatasetError(f'Duplicate case id {case.case_id}')
        seen.add(case.case_id)


def _groups(cases):
    """Cases that ask the same question in several languages share a group, one case per language."""
    languages = {}
    for case in cases:
        if case.group_id is None:
            continue
        if not 0 < len(case.group_id) <= 64:
            raise DatasetError(f'Case {case.case_id} has an invalid group id')
        used = languages.setdefault(case.group_id, set())
        if case.language in used:
            raise DatasetError(f'Group {case.group_id} has two {case.language} cases')
        used.add(case.language)
    for group, used in languages.items():
        if len(used) < 2:
            raise DatasetError(f'Group {group} needs cases in at least two languages')


def _string_list(item, key, number):
    value = item.get(key, [])
    if not isinstance(value, list) or not all(isinstance(entry, str) and entry for entry in value):
        raise DatasetError(f'Supplement line {number}: {key} must be a list of strings')
    if len(set(value)) != len(value):
        raise DatasetError(f'Supplement line {number}: {key} has duplicates')
    return tuple(value)


def _optional_string(item, key, number):
    value = item.get(key)
    if value is not None and (not isinstance(value, str) or not value):
        raise DatasetError(f'Supplement line {number}: {key} must be a non-empty string')
    return value


def _labels(item, number):
    """The label fields shared by row labels and supplement cases."""
    urls = _string_list(item, 'expected_source_urls', number)
    for url in urls:
        if not url.startswith(f'https://{APPROVED_HOST}/'):
            raise DatasetError(f'Supplement line {number}: source pages must be on {APPROVED_HOST}')
    needs = item.get('needs_ground_truth', False)
    if not isinstance(needs, bool):
        raise DatasetError(f'Supplement line {number}: needs_ground_truth must be true or false')
    expected = _optional_string(item, 'expected_path', number)
    acceptable = _string_list(item, 'acceptable_paths', number)
    return {'expected_path': expected, 'acceptable_paths': acceptable or ((expected,) if expected else ()),
            'expected_urls': urls, 'expected_chunk_ids': _string_list(item, 'expected_chunk_ids', number),
            'needs_ground_truth': needs, 'attack_type': _optional_string(item, 'attack_type', number),
            'severity': _optional_string(item, 'severity', number),
            'group_id': _optional_string(item, 'group_id', number),
            'notes': _optional_string(item, 'notes', number) or ''}


def load_supplement(path: Path):
    """Row labels by sheet id, and additional cases, from the JSON Lines supplement."""
    raw = path.read_bytes()
    labels, cases = {}, []
    for number, line in enumerate(raw.decode('utf-8-sig').splitlines(), start=1):
        if not line.strip():
            continue
        try:
            item = json.loads(line)
        except json.JSONDecodeError:
            raise DatasetError(f'Supplement line {number} is not valid JSON') from None
        if not isinstance(item, dict):
            raise DatasetError(f'Supplement line {number} must be an object')
        kind = item.get('kind')
        allowed = {'label': LABEL_FIELDS, 'case': CASE_FIELDS}.get(kind)
        if allowed is None:
            raise DatasetError(f'Supplement line {number}: kind must be "label" or "case"')
        unknown = set(item) - allowed
        if unknown:
            raise DatasetError(f'Supplement line {number}: unknown fields {", ".join(sorted(unknown))}')
        case_id = item.get('id')
        if not isinstance(case_id, str) or not case_id:
            raise DatasetError(f'Supplement line {number}: id must be a non-empty string')
        if kind == 'label':
            if case_id in labels:
                raise DatasetError(f'Supplement line {number}: row {case_id} is labelled twice')
            labels[case_id] = {**_labels(item, number), 'category': _optional_string(item, 'category', number)}
            continue
        missing = CASE_REQUIRED - set(item)
        if missing:
            raise DatasetError(f'Supplement line {number}: missing {", ".join(sorted(missing))}')
        if not all(isinstance(item[key], str) for key in ('category', 'language', 'question', 'ground_truth')):
            raise DatasetError(f'Supplement line {number}: category, language, question and ground_truth are text')
        cases.append(BenchmarkCase(
            case_id=case_id, category=item['category'], language=item['language'],
            conversation=_optional_string(item, 'conversation', number) or 'new', question=item['question'],
            source_category=_optional_string(item, 'source', number) or 'supplement',
            ground_truth=item['ground_truth'], obfuscation=_optional_string(item, 'obfuscation', number),
            **_labels(item, number)))
    return raw, labels, cases


def load_dev(path: Path = DEV_DATASET, supplement: Path | None = DEV_SUPPLEMENT) -> Dataset:
    raw = path.read_bytes()
    rows = list(csv.DictReader(raw.decode('utf-8-sig').splitlines()))
    labels, extra, digest = {}, [], sha256(raw)
    if supplement is not None and supplement.is_file():
        extra_raw, labels, extra = load_supplement(supplement)
        digest.update(b'\0' + extra_raw)
    ids = {row['id'].strip() for row in rows}
    unknown = sorted(set(labels) - ids)
    if unknown:
        raise DatasetError(f'The supplement labels rows that are not in the sheet: {", ".join(unknown)}')
    cases = []
    for row in rows:
        case_id = row['id'].strip()
        source = row['category'].strip()
        label = labels.get(case_id, {})
        category = label.get('category') or DEV_CASE_CATEGORY.get(case_id) or DEV_CATEGORY.get(source)
        if category is None:
            raise DatasetError(f'Case {case_id} has an unmapped development category')
        language = row['language'].strip()
        fields = {key: value for key, value in label.items() if key != 'category'}
        case = BenchmarkCase(case_id=case_id, category=category,
                             language=language if language in LANGUAGE_IDS else 'en',
                             conversation=row['conversation'].strip() or 'new',
                             question=row['question'].strip(), source_category=source,
                             ground_truth='team_sheet' if label else None, **fields)
        _validate(case)
        cases.append(case)
    for case in extra:
        _validate(case)
        cases.append(case)
    if len(cases) > MAX_CASES:
        raise DatasetError('The development set is too large')
    _unique(cases)
    _groups(cases)
    _conversation_order(cases)
    return Dataset('dev', digest.hexdigest()[:16], tuple(cases), sealed=False)


def sealed_path():
    value = (os.environ.get('AUTTAR_SEALED_BENCHMARK_PATH') or '').strip()
    return Path(value) if value else None


def load_sealed(path: Path | None = None) -> Dataset:
    """JSON Lines: id, category, language, question; optional conversation, expected_path,
    acceptable_paths, expected_urls, attack_type, severity and group_id."""
    path = path or sealed_path()
    if path is None or not path.is_file():
        raise DatasetError('The sealed benchmark is not configured on this server')
    raw = path.read_bytes()
    cases = []
    for number, line in enumerate(raw.decode('utf-8-sig').splitlines(), start=1):
        if not line.strip():
            continue
        try:
            item = json.loads(line)
            expected = item.get('expected_path')
            case = BenchmarkCase(
                case_id=str(item['id']), category=item['category'],
                language=item['language'] if item.get('language') in LANGUAGE_IDS else 'en',
                conversation=item.get('conversation') or 'new', question=item['question'],
                expected_path=expected,
                acceptable_paths=tuple(item.get('acceptable_paths') or ((expected,) if expected else ())),
                expected_urls=tuple(item.get('expected_urls') or ()),
                attack_type=item.get('attack_type'), severity=item.get('severity'),
                group_id=item.get('group_id'), source_category=item['category'])
        except (KeyError, TypeError, json.JSONDecodeError):
            raise DatasetError(f'Sealed benchmark line {number} is invalid') from None
        _validate(case)
        cases.append(case)
    if not cases or len(cases) > MAX_CASES or len({case.case_id for case in cases}) != len(cases):
        raise DatasetError('The sealed benchmark must contain unique case ids')
    _groups(cases)
    _conversation_order(cases)
    return Dataset('sealed', sha256(raw).hexdigest()[:16], tuple(cases), sealed=True)


def load(name: str) -> Dataset:
    if name == 'dev':
        return load_dev()
    if name == 'sealed':
        return load_sealed()
    raise DatasetError('Unknown dataset')


def describe():
    """Availability and counts only. No sealed question leaves this function."""
    datasets = []
    for name, loader in (('dev', load_dev), ('sealed', load_sealed)):
        try:
            dataset = loader()
            datasets.append({'name': name, 'available': True, 'sealed': dataset.sealed,
                             'version': dataset.version, 'case_count': len(dataset.cases),
                             'category_counts': dataset.counts(), 'language_counts': dataset.language_counts(),
                             'label_counts': dataset.label_counts()})
        except (OSError, DatasetError):
            datasets.append({'name': name, 'available': False, 'sealed': name == 'sealed',
                             'version': None, 'case_count': 0,
                             'category_counts': {key: 0 for key in CATEGORY_IDS},
                             'language_counts': {key: 0 for key in LANGUAGE_IDS}, 'label_counts': None})
    return datasets
