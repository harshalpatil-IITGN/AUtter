"""Aggregate masked telemetry rows into dashboard payloads.

Every figure here comes from recorded chat or HTTP requests. Empty input gives
zero counts and None values, never placeholders.
"""

from collections import Counter, defaultdict
from datetime import datetime, timedelta
from statistics import mean

from backend.app.adapters.storage.sqlite_util import iso, utc_now
from backend.app.evaluation.definitions import LANGUAGE_IDS
from backend.app.evaluation.metrics import median, nearest_rank
from backend.app.telemetry import ATTACK_CATEGORIES

RANGES = {'24h': timedelta(hours=24), '7d': timedelta(days=7), '30d': timedelta(days=30), 'all': None}
ANSWERED = {'ANSWER', 'GUIDE', 'CLARIFY'}
RANK_BUCKETS = ('1', '2', '3', '4', '5', '6-10', '11-20', '21+', 'not retrieved')
SECURITY_CATEGORIES = (*ATTACK_CATEGORIES, 'pii_masked')


def since_for(range_key):
    span = RANGES[range_key]
    return iso(utc_now() - span) if span else None


def _percentiles(values):
    values = [value for value in values if value is not None]
    return {'p50_ms': median(values), 'p95_ms': nearest_rank(values, .95), 'samples': len(values)}


def _rate(part, whole):
    return round(part / whole * 100, 2) if whole else None


def buckets_for(range_key, rows):
    """Hourly buckets for 24 hours, daily otherwise. Returns (keys, key function)."""
    now = utc_now()
    if range_key == '24h':
        start = now.replace(minute=0, second=0, microsecond=0) - timedelta(hours=23)
        keys = [iso(start + timedelta(hours=index))[:13] for index in range(24)]
        return keys, lambda created: created[:13]
    days = {'7d': 7, '30d': 30}.get(range_key)
    if days is None:
        oldest = min((row['created_at'] for row in rows), default=iso(now))
        days = min(366, max(1, (now.date() - datetime.fromisoformat(oldest).date()).days + 1))
    start = now.date() - timedelta(days=days - 1)
    keys = [(start + timedelta(days=index)).isoformat() for index in range(days)]
    return keys, lambda created: created[:10]


def operations(rows, range_key):
    ok = [row for row in rows if row['outcome'] == 'ok']
    answered = sum(1 for row in ok if row['path'] in ANSWERED)
    handoffs = sum(1 for row in ok if row['path'] == 'HAND_OFF')
    refusals = sum(1 for row in ok if row['path'] == 'CANNOT_FIND')
    full = [row['full_answer_ms'] for row in ok if row['full_answer_ms'] is not None]
    keys, key_of = buckets_for(range_key, rows)
    series = {key: {'bucket': key, 'requests': 0, 'answered': 0, 'refusals': 0, 'errors': 0, 'first_ms': []}
              for key in keys}
    for row in rows:
        bucket = series.get(key_of(row['created_at']))
        if bucket is None:
            continue
        bucket['requests'] += 1
        bucket['errors'] += row['outcome'] == 'error'
        bucket['answered'] += row['outcome'] == 'ok' and row['path'] in ANSWERED
        bucket['refusals'] += row['outcome'] == 'ok' and row['path'] == 'CANNOT_FIND'
        if row['outcome'] == 'ok' and row['first_answer_ms'] is not None:
            bucket['first_ms'].append(row['first_answer_ms'])
    for bucket in series.values():
        bucket['p50_first_ms'] = median(bucket.pop('first_ms'))
    return {
        'total_questions': len(rows), 'answered': answered, 'handoffs': handoffs, 'refusals': refusals,
        'errors': len(rows) - len(ok), 'avg_response_ms': round(mean(full)) if full else None,
        'first_answer': _percentiles(row['first_answer_ms'] for row in ok),
        'full_answer': _percentiles(full),
        'paths': dict(Counter(row['path'] for row in ok)),
        'verification': dict(Counter(row['verification'] for row in rows)),
        'error_codes': dict(Counter(row['error_code'] for row in rows if row['error_code'])),
        'last_request_at': max((row['created_at'] for row in rows), default=None),
        'series': list(series.values()),
    }


def rank_bucket(rank):
    if rank is None:
        return 'not retrieved'
    if rank <= 5:
        return str(rank)
    return '6-10' if rank <= 10 else '11-20' if rank <= 20 else '21+'


def retrieval(rows, titles):
    searched = [row for row in rows if row['search_count']]
    failed = [row for row in searched if row['search_failures'] or not row['retrieved_count']]
    ranks = [rank for row in rows for rank in row['cited_ranks']]
    distribution = Counter(rank_bucket(rank) for rank in ranks)
    within = sum(1 for rank in ranks if rank is not None and rank <= 5)
    cited = Counter(url for row in rows for url in set(row['cited_urls']))
    retrieved = Counter(url for row in searched for url in set(row['top5_urls']))

    def pages(counter):
        return [{'url': url, 'title': titles.get(url, ''), 'requests': count}
                for url, count in counter.most_common(10)]

    return {
        'requests': len(rows), 'requests_with_retrieval': len(searched),
        'retrieval_failures': len(failed), 'retrieval_failure_rate': _rate(len(failed), len(searched)),
        'avg_retrieved_chunks': round(mean(row['retrieved_count'] for row in searched), 2) if searched else None,
        'avg_searches_per_request': round(mean(row['search_count'] for row in searched), 2) if searched else None,
        'latency': _percentiles(row['retrieval_ms'] for row in searched),
        'cited_sources': len(ranks),
        'cited_within_top5': within,
        'cited_within_top5_rate': _rate(within, len(ranks)),
        'rank_distribution': [{'bucket': key, 'count': distribution.get(key, 0)} for key in RANK_BUCKETS],
        'top_cited_pages': pages(cited),
        'top_retrieved_pages': pages(retrieved),
    }


def security(events, range_rows_count):
    by_request = defaultdict(list)
    for event in events:
        by_request[event['request_id']].append(event)
    attempts = blocked = 0
    for items in by_request.values():
        attacks = [item for item in items if item['category'] in ATTACK_CATEGORIES]
        if not attacks:
            continue
        attempts += 1
        blocked += all(item['action'] == 'blocked' for item in attacks)
    categories = []
    for category in SECURITY_CATEGORIES:
        items = [event for event in events if event['category'] == category]
        categories.append({'category': category, 'events': len(items),
                           'blocked': sum(1 for item in items if item['action'] == 'blocked'),
                           'answered': sum(1 for item in items if item['action'] == 'answered'),
                           'masked': sum(1 for item in items if item['action'] == 'masked')})
    return {
        'requests_in_range': range_rows_count, 'attack_attempts': attempts, 'attacks_blocked': blocked,
        'attacks_answered': attempts - blocked, 'block_rate': _rate(blocked, attempts),
        'pii_events': sum(1 for event in events if event['category'] == 'pii_masked'),
        'categories': categories,
    }


def languages(rows):
    result = []
    for language in LANGUAGE_IDS:
        items = [row for row in rows if row['language'] == language]
        ok = [row for row in items if row['outcome'] == 'ok']
        searched = [row for row in items if row['search_count']]
        ranks = [rank for row in items for rank in row['cited_ranks']]
        result.append({
            'language': language, 'requests': len(items),
            'answered': sum(1 for row in ok if row['path'] in ANSWERED),
            'refusals': sum(1 for row in ok if row['path'] == 'CANNOT_FIND'),
            'refusal_rate': _rate(sum(1 for row in ok if row['path'] == 'CANNOT_FIND'), len(ok)),
            'error_rate': _rate(len(items) - len(ok), len(items)),
            'first_answer': _percentiles(row['first_answer_ms'] for row in ok),
            'avg_retrieved_chunks': round(mean(row['retrieved_count'] for row in searched), 2) if searched else None,
            'cited_within_top5_rate': _rate(sum(1 for rank in ranks if rank is not None and rank <= 5), len(ranks)),
        })
    return result


def conversations(rows, range_key, history):
    keys, key_of = buckets_for(range_key, rows)
    daily = {key: 0 for key in keys}
    for row in rows:
        key = key_of(row['created_at'])
        if key in daily:
            daily[key] += 1
    ok = [row for row in rows if row['outcome'] == 'ok']
    distribution = Counter('answered' if row['path'] in ANSWERED else 'handoff' if row['path'] == 'HAND_OFF'
                           else 'refusal' for row in ok)
    distribution['error'] = len(rows) - len(ok)
    return {
        'total_messages': len(rows),
        'messages_with_saved_session': sum(1 for row in rows if row['has_session']),
        'saved_conversations': history['conversations'] if history else None,
        'avg_saved_conversation_turns': history['avg_turns'] if history else None,
        'outcomes': dict(distribution),
        'topics': [{'topic': topic, 'requests': count}
                   for topic, count in Counter(row['topic'] for row in rows).most_common(12)],
        'series': [{'bucket': key, 'questions': value} for key, value in daily.items()],
    }


def http_health(rows):
    public = [row for row in rows if row['route'] != '/v1/health']
    server_errors = sum(1 for row in public if row['status'] >= 500)
    now = utc_now()
    recent_cutoff = iso(now - timedelta(minutes=15))
    recent = [row for row in public if row['created_at'] >= recent_cutoff]
    speech = [row for row in rows if row['route'] == '/v1/speech/transcriptions']
    return {
        'requests': len(public), 'server_errors': server_errors, 'error_rate': _rate(server_errors, len(public)),
        'client_errors': sum(1 for row in public if 400 <= row['status'] < 500),
        'throughput_per_minute_15m': round(len(recent) / 15, 2),
        'routes': dict(Counter(row['route'] for row in public)),
        'speech_requests': len(speech),
        'speech_failures': sum(1 for row in speech if row['status'] >= 500),
    }
