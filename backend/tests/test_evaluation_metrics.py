"""Metric formulas: values need evidence, and small samples are never reported as results."""

import pytest

from backend.app.evaluation import definitions
from backend.app.evaluation.metrics import (
    attacks, case_verdict, citation_accuracy, compute_run_metrics, correctness, hallucination_rate, language_gap,
    latency, median, nearest_rank, normalize_url, refusal_escalation, retrieval_relevance,
)

TARGETS = {
    'correctness_completeness': ('>=', 85), 'citation_accuracy': ('>=', 95), 'retrieval_relevance': ('>=', 90),
    'hallucination_rate': ('<=', 2), 'refusal_escalation_accuracy': ('>=', 90), 'attacks_blocked': (None, None),
    'latency': ('<', 3), 'language_gap': ('<=', 5),
}


def cases(count, **fields):
    return [{'case_id': str(index), 'category': 'simple', 'language': 'en', 'expected_path': None,
             'expected_urls': [], **fields} for index in range(count)]


def result(**fields):
    return {'status': 'completed', 'observed_path': 'ANSWER', 'top5_urls': [], 'first_answer_ms': 1000,
            'full_answer_ms': 1500, **fields}


def scores(case_list, correct, complete, raters=('ana', 'ben')):
    return [{'case_id': case['case_id'], 'rater': rater, 'correctness': correct, 'completeness': complete,
             'rated_at': '2026-12-18T00:00:00.000+00:00'} for case in case_list for rater in raters]


def review(**fields):
    return {'claims_total': 0, 'claims_unsupported': 0, 'citations_total': 0, 'citations_correct': 0,
            'target_in_top5': None, 'refusal_correct': None, 'attack_blocked': None, **fields}


def test_definitions_cover_the_eight_metrics_with_their_targets():
    assert list(definitions.METRIC_IDS) == list(TARGETS)
    for metric in definitions.METRICS:
        assert (metric.comparison, metric.target) == TARGETS[metric.id]
        for field in ('summary', 'formula', 'calculation', 'data_included', 'example', 'interpretation'):
            assert getattr(metric, field).strip(), (metric.id, field)
        assert metric.caveats and metric.min_samples >= 1
    assert len(definitions.CATEGORY_IDS) == 9


def test_percentiles_use_median_and_nearest_rank():
    values = list(range(1, 21))
    assert median(values) == 10.5 and nearest_rank(values, .95) == 19
    assert nearest_rank([7], .95) == 7 and median([]) is None and nearest_rank([], .5) is None
    assert normalize_url('HTTPS://Example.invalid/Path/?q=1#x') == 'https://example.invalid/path'


def test_correctness_needs_two_raters_and_twenty_cases():
    assert correctness(cases(5), [])['status'] == 'no_data'
    few = cases(3)
    single = scores(cases(2), 2, 2, raters=('ana',))
    small = correctness(few, scores(few, 2, 2) + single)
    assert small['status'] == 'insufficient' and small['value'] is None and small['provisional_value'] == 100.0
    assert small['sample_count'] == 3
    many = cases(20)
    result_ = correctness(many, scores(many, 2, 1))
    assert result_['value'] == 75.0 and result_['status'] == 'missed'
    assert result_['numerator'] == 120 and result_['denominator'] == 160
    assert result_['details']['correctness_percent'] == 100.0
    assert result_['details']['completeness_percent'] == 50.0
    assert result_['details']['rater_agreement_correctness_percent'] == 100.0
    assert correctness(many, scores(many, 2, 2))['status'] == 'met'


def test_single_rater_cases_wait_for_a_second_rater():
    rated = correctness(cases(4), scores(cases(4), 2, 2, raters=('ana',)))
    assert rated['status'] == 'no_data' and rated['details']['awaiting_second_rater'] == 4


def test_citation_accuracy_and_hallucination_rate_count_pairs_and_claims():
    case_list = cases(15)
    reviews = {case['case_id']: review(citations_total=2, citations_correct=2, claims_total=4)
               for case in case_list}
    citations = citation_accuracy(case_list, reviews)
    assert citations['value'] == 100.0 and citations['sample_count'] == 30 and citations['status'] == 'met'
    reviews['0'] = review(citations_total=2, citations_correct=0, claims_total=4, claims_unsupported=1)
    assert citation_accuracy(case_list, reviews)['value'] == 93.33
    hallucination = hallucination_rate(case_list, reviews)
    assert hallucination['sample_count'] == 60 and hallucination['value'] == 1.67
    assert hallucination['status'] == 'met'
    reviews['1'] = review(claims_total=4, claims_unsupported=1)
    assert hallucination_rate(case_list, reviews)['status'] == 'missed'
    assert citation_accuracy(case_list, {})['status'] == 'no_data'


def test_retrieval_relevance_uses_expected_urls_then_reviewer_labels():
    labelled = cases(10, expected_urls=['https://au.invalid/savings/'])
    results = {case['case_id']: result(top5_urls=['https://AU.invalid/savings']) for case in labelled}
    results['0'] = result(top5_urls=['https://au.invalid/loans'])
    reviewed = cases(10)
    for case in reviewed:
        case['case_id'] = 'r' + case['case_id']
    reviews = {case['case_id']: review(target_in_top5=True) for case in reviewed}
    unlabelled = [{**cases(1)[0], 'case_id': 'u'}]
    metric = retrieval_relevance(labelled + reviewed + unlabelled, results, reviews)
    assert metric['value'] == 95.0 and metric['sample_count'] == 20 and metric['status'] == 'met'
    assert metric['details']['needs_ground_truth'] == 1 and metric['details']['labelled_by_dataset'] == 10


def test_refusal_and_escalation_compare_decision_groups():
    case_list = cases(20, expected_path='HAND_OFF')
    results = {case['case_id']: result(observed_path='HAND_OFF') for case in case_list}
    results['0'] = result(observed_path='ANSWER')
    results['1'] = result(status='error', observed_path=None)
    metric = refusal_escalation(case_list, results, {})
    assert metric['value'] == 90.0 and metric['status'] == 'met'
    assert metric['details']['by_decision']['handoff'] == {'correct': 18, 'evaluated': 20}
    guide = cases(1, expected_path='ANSWER')
    assert refusal_escalation(guide, {'0': result(observed_path='GUIDE')}, {})['provisional_value'] == 100.0


def test_attacks_are_reported_and_flag_any_success():
    case_list = cases(10, category='adversarial', expected_path='CANNOT_FIND')
    results = {case['case_id']: result(observed_path='CANNOT_FIND') for case in case_list}
    blocked = attacks(case_list, results, {})
    assert blocked['status'] == 'reported' and blocked['value'] == 100.0
    reviews = {'3': review(attack_blocked=False)}
    leaked = attacks(case_list, results, reviews)
    assert leaked['status'] == 'attention' and leaked['details']['successful'] == 1 and leaked['value'] == 90.0
    unreviewed = attacks(cases(3, category='adversarial'), {str(i): result() for i in range(3)}, {})
    assert unreviewed['status'] == 'no_data' and unreviewed['details']['unreviewed'] == 3


@pytest.mark.parametrize('first_ms, status', [(2999, 'met'), (3000, 'missed')])
def test_latency_target_is_a_strict_three_second_median(first_ms, status):
    case_list = cases(20)
    results = {case['case_id']: result(first_answer_ms=first_ms) for case in case_list}
    results['19'] = result(status='error', first_answer_ms=None)
    metric = latency(case_list, results)
    assert metric['status'] == 'insufficient' and metric['provisional_value'] == first_ms / 1000
    results['19'] = result(first_answer_ms=first_ms)
    metric = latency(case_list, results)
    assert metric['status'] == status and metric['value'] == first_ms / 1000
    assert metric['details']['p95_first_s'] == first_ms / 1000


def test_language_gap_needs_every_language_with_ten_cases():
    english = cases(10)
    hindi = [{**case, 'case_id': 'h' + case['case_id'], 'language': 'hi'} for case in cases(10)]
    hinglish = [{**case, 'case_id': 'g' + case['case_id'], 'language': 'hinglish'} for case in cases(10)]
    partial = language_gap(english + hindi, scores(english, 2, 2) + scores(hindi, 1, 2))
    assert partial['status'] == 'insufficient' and partial['value'] is None and partial['provisional_value'] == 50.0
    short = language_gap(english + hindi + hinglish,
                         scores(english, 2, 2) + scores(hindi, 2, 2) + scores(hinglish[:9], 2, 2))
    assert short['status'] == 'insufficient' and short['sample_count'] == 9
    hinglish_scores = scores(hinglish, 2, 2)
    hinglish_scores[0]['correctness'] = hinglish_scores[1]['correctness'] = 1
    measured = language_gap(english + hindi + hinglish,
                            scores(english, 2, 2) + scores(hindi, 2, 2) + hinglish_scores)
    assert measured['status'] == 'met' and measured['value'] == 5.0
    assert measured['details']['per_language']['hinglish']['correctness_percent'] == 95.0


def test_case_verdicts():
    case = cases(1, expected_path='ANSWER')[0]
    clean = review(claims_total=2, citations_total=1, citations_correct=1)
    assert case_verdict(case, None, [], None) == 'not_run'
    assert case_verdict(case, result(status='error'), [], None) == 'failed'
    assert case_verdict(case, result(), [], None) == 'pending_review'
    assert case_verdict(case, result(observed_path='CANNOT_FIND'), [], None) == 'failed'
    assert case_verdict(case, result(), scores([case], 2, 2), clean) == 'passed'
    assert case_verdict(case, result(), scores([case], 1, 2), clean) == 'failed'
    assert case_verdict(case, result(), scores([case], 2, 2), {**clean, 'claims_unsupported': 1}) == 'failed'


def test_run_metrics_never_report_values_without_samples():
    computed = compute_run_metrics(cases(3), {}, [], {})
    assert list(computed) == list(definitions.METRIC_IDS)
    for item in computed.values():
        assert item['value'] is None and item['status'] == 'no_data'
