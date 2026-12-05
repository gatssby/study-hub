#!/usr/bin/env python3
"""Observador local: somente projeção escalar allowlisted, sem persistência."""
from __future__ import annotations

from datetime import datetime, timezone
import math
import json
import sys
import time
import threading
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


def fetch_snapshot():
    # Reutiliza exclusivamente a coleta já existente; nunca imprime o bruto.
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    from fo_monitor import fetch
    return fetch('oracle-vps', timeout=25)


class Unavailable(Exception):
    pass


class SnapshotCache:
    def __init__(self, fetch=fetch_snapshot, clock=time.monotonic):
        self.fetch = fetch
        self.clock = clock
        self.next_poll = float('-inf')
        self.snapshot = None
        self.lock = threading.Lock()

    def get(self):
        with self.lock:
            if self.clock() >= self.next_poll:
                self.snapshot = None
                try:
                    raw = self.fetch()
                    if not isinstance(raw, dict) or not raw:
                        raise Unavailable()
                    self.snapshot = project(raw)
                except Exception:
                    # Não registra stderr, URLs, nomes ou exceções da coleta.
                    self.snapshot = None
                finally:
                    self.next_poll = self.clock() + 20
            if self.snapshot is None:
                raise Unavailable() from None
            return self.snapshot


HOSTS = frozenset(('127.0.0.1:3401', 'localhost:3401'))
ORIGINS = frozenset('http://' + host + ':' + str(port)
                    for host in ('127.0.0.1', 'localhost') for port in (3400, 3401))


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def parse_request(self):
        valid = super().parse_request()
        if valid:
            # BaseHTTPRequestHandler normaliza //; preservar o alvo original.
            self.path = self.requestline.split()[1]
        return valid

    def respond(self, code, payload):
        body = json.dumps(payload, allow_nan=False, separators=(',', ':')).encode()
        self.send_response(code)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.end_headers()
        if self.command != 'HEAD':
            self.wfile.write(body)

    def do_GET(self):
        hosts = self.headers.get_all('Host', [])
        origins = self.headers.get_all('Origin', [])
        if (len(hosts) != 1 or hosts[0] not in HOSTS or len(origins) > 1
                or (origins and origins[0] not in ORIGINS)
                or self.headers.get('Sec-Fetch-Site') == 'cross-site'):
            return self.respond(403, {'error': 'forbidden'})
        if self.path != '/api/dashboard':
            return self.respond(404, {'error': 'not_found'})
        if self.headers.get('Transfer-Encoding') or self.headers.get('Content-Length', '0') != '0':
            return self.respond(400, {'error': 'invalid_request'})
        try:
            payload = self.server.cache.get()
        except Unavailable:
            return self.respond(503, {'error': 'observation_unavailable'})
        self.respond(200, payload)

    def __getattr__(self, name):
        if name.startswith('do_'):
            return lambda: self.respond(405, {'error': 'method_not_allowed'})
        raise AttributeError(name)


def make_server(cache=None, port=3401):
    server = ThreadingHTTPServer(('127.0.0.1', port), Handler)
    server.cache = cache if cache is not None else SnapshotCache()
    return server


def main():
    server = make_server()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


SERVICES = ('transcription', 'catalog', 'materials', 'videos', 'index', 'onedrive', 'ocr')
STATES = frozenset(('active', 'inactive', 'failed', 'activating', 'deactivating', 'reloading', 'scheduled', 'unknown'))


def mapping(value):
    return value if isinstance(value, dict) else {}


def count(value):
    if type(value) is int and 0 <= value <= 9007199254740991:
        return value
    if type(value) is float and math.isfinite(value) and 0 <= value <= 9007199254740991 and value.is_integer():
        return int(value)
    return None


def state(value):
    return value if isinstance(value, str) and value in STATES else 'unknown'


def storage_projection(raw):
    receipt = mapping(raw.get('storage_receipt'))
    stamp = finite(receipt.get('observed_at'))
    # Storage telemetry is sampled hourly; allow one interval plus 15 minutes.
    fresh = stamp is not None and 0 <= time.time() - stamp <= 4500
    if not fresh:
        receipt = {}
    growth = receipt.get('growth_bytes_per_day')
    valid_growth = type(growth) in (int, float) and math.isfinite(growth) and abs(growth) <= 9007199254740991
    warning = receipt.get('warning')
    return {'free_bytes': count(raw.get('disk_free')), 'total_bytes': count(raw.get('disk_total')),
            **{key: count(receipt.get(key)) for key in
               ('available_bytes', 'study_hub_bytes', 'temp_bytes', 'whisper_reserve_bytes')},
            'growth_bytes_per_day': growth if valid_growth else None,
            'sample_observed_at': stamp if fresh else None,
            'warning': warning if isinstance(warning, str) and warning in ('low_reserve', 'growth_risk') else None}


PACE_KEYS = ('comparable_samples', 'median_processing_per_audio', 'remaining_active_audio_s',
             'unknown_duration_jobs', 'ignored_jobs', 'eta_seconds', 'eta_low_seconds',
             'eta_high_seconds', 'completed_24h', 'audio_24h_s')
DOWNLOAD_KEYS = ('verified', 'error', 'unavailable', 'other', 'verified_bytes')
SYNC = ('verified', 'failed', 'absent')


def finite(value):
    return value if type(value) in (int, float) and math.isfinite(value) and 0 <= value <= 9007199254740991 else None


def short_text(value, limit=40):
    return value[:limit] if isinstance(value, str) and value.isprintable() else None


def excluded_projection(transcription):
    '''Owner-excluded discipline names, printable and bounded (no other data).'''
    names = transcription.get('excluded_disciplines')
    return [n for n in map(short_text, names[:12] if isinstance(names, list) else []) if n]


def review_projection(item):
    item = mapping(item)
    reasons = {}
    for key, value in list(mapping(item.get('reasons')).items())[:8]:
        if short_text(key) and count(value) is not None:
            reasons[short_text(key)] = count(value)
    intervals = []
    for pair in item.get('intervals') if isinstance(item.get('intervals'), list) else []:
        if isinstance(pair, list) and len(pair) == 2 and all(finite(x) is not None for x in pair):
            intervals.append([pair[0], pair[1]])
    return {'discipline': short_text(item.get('discipline')) or 'Outros',
            'severity': item.get('severity') if item.get('severity') in ('grave', 'leve', 'desconhecida') else 'desconhecida',
            'reasons': reasons, 'intervals': intervals[:8], 'state': 'review'}

HEALTH_ALERTS = frozenset(('transcription_failed', 'transcription_stopped', 'breaker_open',
                           'transcription_stalled', 'transcription_not_progressing', 'materials_failed',
                           'onedrive_stale', 'onedrive_sync_failed', 'low_reserve', 'growth_risk',
                           'source_deferrals_persistent'))
HEALTH_NUMBER_KEYS = ('phase_age_s', 'last_finished_age_s', 'onedrive_age_s')
HEALTH_COUNT_KEYS = ('leased', 'eligible_queued', 'materials_fail_streak', 'active_deferrals', 'persistent_deferrals')

def health_projection(raw):
    receipt = mapping(raw.get('health_receipt'))
    stamp = finite(receipt.get('observed_at'))
    # Hourly producer; allow one interval plus 15 minutes, like storage telemetry.
    fresh = stamp is not None and 0 <= time.time() - stamp <= 4500
    if not fresh:
        return {'observed_at': None, 'alerts': None, 'breaker_open': None,
                **{key: None for key in HEALTH_NUMBER_KEYS + HEALTH_COUNT_KEYS}}
    alerts = receipt.get('alerts')
    alerts = [a for a in alerts if isinstance(a, str) and a in HEALTH_ALERTS][:12] if isinstance(alerts, list) else None
    breaker = receipt.get('breaker_open')
    return {'observed_at': stamp, 'alerts': alerts,
            'breaker_open': breaker if type(breaker) is bool else None,
            **{key: finite(receipt.get(key)) for key in HEALTH_NUMBER_KEYS},
            **{key: count(receipt.get(key)) for key in HEALTH_COUNT_KEYS}}


THROUGHPUT_KEYS = ('inferred_24h_s', 'inferred_7d_s', 'approved_24h', 'approved_7d', 'recovered_24h',
                   'recovered_7d', 'republished_24h', 'republished_7d', 'review_24h', 'review_7d',
                   'comparable_samples', 'window_s',
                   'median_wall_per_audio', 'audio_per_day_s', 'eta_seconds')
INTEGRATIONS = ('catalog', 'downloads', 'onedrive', 'whisper', 'api_fo', 'mcp_anki', 'tunnel', 'disk')
INTEGRATION_STATES = frozenset(('ok', 'warn', 'fail', 'unknown'))
NEXT_PRIORITIES = frozenset(('resume', 'reuse', 'starvation', 'lowest_progress'))


def discipline_projection(item):
    item = mapping(item)
    return {'discipline': short_text(item.get('discipline'), 60) or 'Outros',
            **{key: count(item.get(key)) for key in ('total', 'done', 'review', 'pending', 'ready', 'unavailable')},
            'last_done_at': finite(item.get('last_done_at')),
            'last_title': short_text(item.get('last_title'), 120)}


def processing_projection(item):
    item = mapping(item)
    if not item:
        return None
    progress = finite(item.get('progress'))
    return {'title': short_text(item.get('title'), 160), 'discipline': short_text(item.get('discipline'), 60),
            'progress': progress if progress is not None and progress <= 1 else None,
            'checkpoints_done': count(item.get('checkpoints_done')),
            'checkpoints_total': count(item.get('checkpoints_total')),
            'next_discipline': short_text(item.get('next_discipline'), 60),
            'next_priority': item.get('next_priority') if item.get('next_priority') in NEXT_PRIORITIES else None}


def project(raw):
    raw = mapping(raw)
    pipeline = mapping(raw.get('pipeline'))
    receipt = mapping(pipeline.get('onedrive')) or mapping(raw.get('onedrive_receipt'))
    status = mapping(raw.get('status'))
    jobs = mapping(status.get('transcription_jobs'))
    pdf = mapping(status.get('pdf_privacy'))
    components = mapping(status.get('components'))
    index = mapping(mapping(components.get('index')).get('summary'))
    units = mapping(raw.get('units'))
    progress = None
    active = raw.get('active')
    if isinstance(active, list):
        for item in active:
            value = mapping(item).get('progress')
            if type(value) in (int, float) and math.isfinite(value) and 0 <= value <= 1:
                progress = value
                break
    return {
        'observed_at': datetime.now(timezone.utc).isoformat(),
        'transcription': {**{key: count(jobs.get(key)) for key in ('done', 'queued', 'review')},
                          'processing': count(jobs.get('leased', jobs.get('processing'))),
                          'last_validated_at': count(raw.get('last_validated_at')),
                          'current_progress': progress, 'eta_seconds': None},
        'queue_scope': {key: count(mapping(raw.get('queue_scope')).get(key))
                        for key in ('active', 'archived', 'ignored')},
        'pdf': {'materials': count(status.get('materials_total')), 'pages': count(status.get('pdf_pages_total')),
                'released': count(pdf.get('released_pages')), 'blocked': count(pdf.get('blocked_pages'))},
        'video': {'available_sources': count(raw.get('available_sources')),
                  'indexed_objects': count(index.get('source_videos')),
                  'pending_sources': count(mapping(status.get('sources')).get('pending'))},
        'services': {name: state(units.get(name)) for name in SERVICES},
        'storage': storage_projection(raw),
        'onedrive': {'state': state(units.get('onedrive')),
                     'last_observed_at': finite(mapping(pipeline.get('onedrive')).get('updated_at')),
                     'pdf_sync': receipt.get('pdf_sync') if receipt.get('pdf_sync') in SYNC else 'unknown',
                     **{key: count(receipt.get(key)) for key in ('remote_videos', 'remote_video_bytes')}},
        'pace': {**{key: finite(mapping(pipeline.get('transcription')).get(key)) for key in PACE_KEYS},
                 'excluded_disciplines': excluded_projection(mapping(pipeline.get('transcription')))},
        'downloads': {key: count(mapping(pipeline.get('videos')).get(key)) for key in DOWNLOAD_KEYS},
        'reviews': [review_projection(item) for item in
                    (pipeline.get('reviews') if isinstance(pipeline.get('reviews'), list) else [])[:20]],
        'review_counts': {key: count(mapping(pipeline.get('review_counts')).get(key))
                          for key in ('total', 'grave', 'leve', 'desconhecida')},
        'reassessment': ({key: count(mapping(pipeline.get('reassessment')).get(key))
                          for key in ('validated', 'review', 'error')}
                         if isinstance(pipeline.get('reassessment'), dict) else None),
        'health': health_projection(raw),
        'catalog': {'lessons': count(raw.get('catalog_lessons'))},
        'disciplines': [discipline_projection(item) for item in
                        (raw.get('disciplines') if isinstance(raw.get('disciplines'), list) else [])[:40]],
        'processing': processing_projection(raw.get('processing')),
        'throughput': ({key: finite(mapping(pipeline.get('throughput')).get(key)) for key in THROUGHPUT_KEYS}
                       if isinstance(pipeline.get('throughput'), dict) else None),
        'integrations': {key: value if value in INTEGRATION_STATES else 'unknown'
                         for key in INTEGRATIONS
                         for value in [mapping(raw.get('integrations')).get(key)]},
        'transfer': {'state': 'not_instrumented'},
    }


if __name__ == '__main__':
    main()
