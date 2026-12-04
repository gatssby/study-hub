"""Read-only VPS dashboard and library; run under the dedicated Gunicorn unit.

No SSH, FO producers, credentials, review artifacts, media or producer commands.
"""
from __future__ import annotations

from contextlib import closing
import hashlib
from http import HTTPStatus
import json
import math
import os
from pathlib import Path
import re
import shutil
import signal
import sqlite3
import subprocess
import sys
import time
import unicodedata
from urllib.request import urlopen

import observer

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import pipeline_telemetry  # noqa: E402  (pure reader; no FO producer imports)
from storage_telemetry import storage_warning  # noqa: E402
import library  # noqa: E402  (after the FO discipline mapper sets the import path)

STATE = Path('/home/ubuntu/study-hub-state/federal-online')
MAX_INPUT = 1024 * 1024
MAX_PAYLOAD = 16384
COLLECTION_TIMEOUT = 12
OPTIONAL_TELEMETRY_TIMEOUT = 5


def read_database(path):
    deadline = time.monotonic() + 2
    with closing(sqlite3.connect(Path(path).resolve().as_uri() + '?mode=ro', uri=True, timeout=.25)) as db:
        db.execute('PRAGMA query_only=ON')
        db.set_progress_handler(lambda: int(time.monotonic() >= deadline), 1000)
        db.execute('BEGIN')
        rows = db.execute('''SELECT CASE
            WHEN l.lesson_id IS NULL OR l.present != 1 OR j.version != l.version
                 OR j.state IN ('stale','superseded') THEN 'archived'
            WHEN j.state = 'ignored' THEN 'ignored' ELSE 'active' END AS scope,
            j.state, COUNT(*) FROM transcription_jobs j
            LEFT JOIN lessons l ON j.lesson_id=l.lesson_id GROUP BY scope,j.state''').fetchall()
        scopes = dict.fromkeys(('active', 'archived', 'ignored'), 0)
        jobs = dict.fromkeys(('done', 'queued', 'review', 'leased', 'failed'), 0)
        for scope, state, n in rows:
            scopes[scope] += n
            if scope == 'active' and state in jobs:
                jobs[state] += n
        active = [{'progress': row[0]} for row in db.execute('''SELECT j.progress
            FROM transcription_jobs j JOIN lessons l ON j.lesson_id=l.lesson_id
            WHERE l.present=1 AND j.version=l.version AND j.state='leased' LIMIT 2''')]
        sources = db.execute('''SELECT COUNT(*) FROM lesson_video_sources s
            JOIN lessons l ON s.lesson_id=l.lesson_id WHERE s.available=1 AND l.present=1''').fetchone()[0]
        current = library.transcript_current_join(db)
        last_validated_at = db.execute(
            "SELECT MAX(unixepoch(t.created_at)) FROM transcripts t " + current).fetchone()[0]
        catalog_lessons = db.execute('SELECT COUNT(*) FROM lessons WHERE present=1').fetchone()[0]
        by_discipline, processing = discipline_progress(db)

    return {'queue_scope': scopes, 'active': active, 'available_sources': sources,
            'current_jobs': jobs, 'last_validated_at': last_validated_at,
            'catalog_lessons': catalog_lessons, 'disciplines': by_discipline, 'processing': processing}


CHECKPOINTS = STATE / 'transcription-mvp/checkpoints'


def discipline_progress(db, checkpoints=CHECKPOINTS):
    """Current-version jobs per discipline plus the leased lesson; superseded,
    stale and owner-excluded work never enters the active denominators."""
    tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    excluded = ({r[0] for r in db.execute('SELECT discipline FROM transcription_discipline_exclusions')}
                if 'transcription_discipline_exclusions' in tables else set())
    cursor = (db.execute('SELECT last_discipline FROM transcription_rr_cursor WHERE id=1').fetchone()
              if 'transcription_rr_cursor' in tables else None)
    rows = db.execute('''SELECT l.lesson_id, l.version, l.subject, l.front, l.module,
            substr(l.title,1,1025), l.duration_s, j.state, unixepoch(j.updated_at), j.progress, j.last_error,
            (s.available=1 AND s.revision=CAST(l.version AS TEXT) AND s.remote_path IS NOT NULL)
        FROM transcription_jobs j JOIN lessons l ON l.lesson_id=j.lesson_id AND j.version=l.version
        LEFT JOIN lesson_video_sources s ON s.lesson_id=l.lesson_id
        WHERE l.present=1 AND j.state IN ('done','queued','leased','review')''').fetchall()
    groups, processing, resume = {}, None, None
    for lesson, version, subject, front, module, title, duration, state, updated, progress, error, source in rows:
        name = library.discipline_for(subject, front, module)
        if name in excluded:
            continue
        g = groups.setdefault(name, {'discipline': name, 'total': 0, 'done': 0, 'review': 0, 'pending': 0,
                                     'ready': 0, 'last_done_at': None, 'last_title': None})
        g['total'] += 1
        if state == 'done':
            g['done'] += 1
            if updated and (g['last_done_at'] is None or updated > g['last_done_at']):
                g['last_done_at'] = updated
                g['last_title'] = library._label(title, None, allow_slash=True)
        elif state == 'review':
            g['review'] += 1
        else:
            g['pending'] += 1
            g['ready'] += bool(source) and state == 'queued'
        if state == 'leased':
            total = _chunk_total(duration)
            try:
                done = sum(1 for p in (checkpoints / _job_digest(lesson, version)).iterdir()
                           if re.fullmatch(r'\d+\.json', p.name))
            except OSError:
                done = None
            processing = {'title': library._label(title, 'Aula sem título', allow_slash=True), 'discipline': name,
                          'progress': progress, 'checkpoints_done': done, 'checkpoints_total': total}
        elif state == 'queued' and error == 'interrupted' and source:
            resume = name
    order = sorted(groups, key=_discipline_order)
    ready = [n for n in order if groups[n]['ready']]
    last = cursor[0] if cursor else None
    after = [n for n in ready if last is None or _discipline_order(n) > _discipline_order(last)]
    upcoming = resume or (after or ready or [None])[0]
    if processing is not None or upcoming is not None:
        processing = {**(processing or {}), 'next_discipline': upcoming}
    return [groups[n] for n in order], processing


def _discipline_order(name):
    # Same ordering as fo_hub.transcription's Round Robin cursor.
    return unicodedata.normalize('NFKD', name or '').encode('ascii', 'ignore').decode().casefold(), name or ''


def _job_digest(lesson, version):
    # fo_hub.worker.digest({'lesson_id', 'version'}): checkpoint directory name.
    key = json.dumps({'lesson_id': lesson, 'version': version}, ensure_ascii=False, sort_keys=True,
                     separators=(',', ':'), allow_nan=False)
    return hashlib.sha256(key.encode()).hexdigest()


def _chunk_total(duration, chunk=600, overlap=2):
    if not isinstance(duration, (int, float)) or not math.isfinite(duration) or duration <= 0:
        return None
    return 1 if duration <= chunk else 1 + math.ceil((duration - chunk) / (chunk - overlap))


def materials_state(service, timer):
    active = observer.state(service.get('ActiveState'))
    result = service.get('Result')
    if active == 'failed' or (active == 'inactive' and result not in (None, '', 'success')):
        return 'failed'
    if active != 'inactive':
        return active
    if result != 'success' or not timer.get('ActiveState') or not timer.get('UnitFileState'):
        return 'unknown'
    if timer['ActiveState'] == 'failed':
        return 'failed'
    return 'scheduled' if timer['ActiveState'] == 'active' and timer['UnitFileState'] == 'enabled' else 'inactive'


def collect_local(state=STATE):
    # Adapted from fo_monitor.REMOTE_SCRIPT: fixed loopback API + read-only SQL.
    # The remote snippet itself selects titles; this collector deliberately does not.
    raw = {}
    with urlopen('http://127.0.0.1:8780/fo/sync-status', timeout=3) as response:
        body = response.read(MAX_INPUT + 1)
        if len(body) > MAX_INPUT:
            raise observer.Unavailable()
        raw['status'] = json.loads(body)
    raw.update(read_database(state / 'hub.sqlite3'))
    raw['status'] = {**observer.mapping(raw['status']), 'transcription_jobs': raw.pop('current_jobs')}
    units = ['study-hub-fo-' + name + ('.service' if name == 'transcription' else '.timer')
             for name in observer.SERVICES]
    materials_unit = 'study-hub-fo-materials.service'
    result = subprocess.run(['systemctl', 'show', '--property=Id,ActiveState,Result,UnitFileState',
                             *units, materials_unit, *INTEGRATION_UNITS],
                            capture_output=True, text=True, timeout=3, check=False)
    by_id = {}
    for block in result.stdout.split('\n\n'):
        fields = dict(line.split('=', 1) for line in block.splitlines() if '=' in line)
        if 'Id' in fields:
            by_id[fields['Id']] = fields
    raw['units'] = {name: by_id.get(unit, {}).get('ActiveState')
                    for name, unit in zip(observer.SERVICES, units)}
    raw['units']['materials'] = materials_state(by_id.get(materials_unit, {}),
                                               by_id.get('study-hub-fo-materials.timer', {}))
    for key, receipt in (('onedrive_receipt', state / 'onedrive-status.json'),
                         ('storage_receipt', state / 'telemetry/storage.json'),
                         ('health_receipt', state / 'telemetry/health.json')):
        try:
            with receipt.open('rb') as handle:
                body = handle.read(65537)
            if len(body) <= 65536:
                raw[key] = json.loads(body)
        except (OSError, ValueError):
            pass
    collect_pipeline(raw, state)
    usage = shutil.disk_usage(state)
    raw.update(disk_free=usage.free, disk_total=usage.total)
    receipt = observer.mapping(raw.get('storage_receipt'))
    reserve = observer.count(receipt.get('whisper_reserve_bytes'))
    if reserve is not None:
        receipt['warning'] = storage_warning(usage.free, reserve, observer.finite(receipt.get('growth_bytes_per_day')))
    raw['integrations'] = integration_health(by_id, raw, tunnel_probe())
    return raw


INTEGRATION_UNITS = ('study-hub-fo-catalog.service', 'study-hub-fo-videos.service',
                     'study-hub-fo-onedrive.service', 'anki-vnext-mcp.service', 'anki-vnext-mcp-tunnel.service')
TUNNEL = 'http://127.0.0.1:8080'


def tunnel_probe(opener=urlopen):
    # The tunnel client's own loopback readiness and its MCP channel probe.
    # Only two booleans leave this function; IDs, URLs and credentials never do.
    probe = {'ready': None, 'mcp': None}
    try:
        with opener(TUNNEL + '/readyz', timeout=2) as response:
            probe['ready'] = response.status == 200 and response.read(16).strip() == b'ready'
    except OSError:
        probe['ready'] = False
    try:
        with opener(TUNNEL + '/api/status', timeout=2) as response:
            body = json.loads(response.read(MAX_INPUT))
        main = [c for c in body.get('channels', []) if isinstance(c, dict) and c.get('name') == 'main']
        probe['mcp'] = bool(main) and main[0].get('probe_status') == 'ok'
    except (OSError, ValueError, AttributeError):
        pass
    return probe


def integration_health(units, raw, probe):
    """ok / warn / fail / unknown per MVP integration. An active unit alone is
    never 'ok' for the tunnel or MCP: both need the tunnel's functional probes."""
    def unit(name):
        return units.get(name, {})

    def scheduled(service, timer):
        job, clock = unit(service), unit(timer)
        if not job and not clock:
            return 'unknown'
        if job.get('ActiveState') == 'failed' or job.get('Result') not in (None, '', 'success'):
            return 'fail'
        return 'ok' if clock.get('ActiveState') == 'active' else 'warn'

    alerts = set(observer.health_projection(raw)['alerts'] or ())
    whisper = unit('study-hub-fo-transcription.service').get('ActiveState')
    if whisper != 'active' or alerts & {'transcription_failed', 'transcription_stopped', 'breaker_open'}:
        whisper = 'fail' if whisper else 'unknown'
    else:
        whisper = 'warn' if alerts & {'transcription_stalled', 'transcription_not_progressing'} else 'ok'
    onedrive = scheduled('study-hub-fo-onedrive.service', 'study-hub-fo-onedrive.timer')
    if 'onedrive_sync_failed' in alerts:
        onedrive = 'fail'
    elif 'onedrive_stale' in alerts and onedrive == 'ok':
        onedrive = 'warn'
    downloads = scheduled('study-hub-fo-videos.service', 'study-hub-fo-videos.timer')
    if downloads == 'ok' and 'source_deferrals_persistent' in alerts:
        downloads = 'warn'
    mcp = unit('anki-vnext-mcp.service').get('ActiveState')
    tunnel = unit('anki-vnext-mcp-tunnel.service').get('ActiveState')
    storage = observer.mapping(raw.get('storage_receipt')).get('warning')
    return {'catalog': scheduled('study-hub-fo-catalog.service', 'study-hub-fo-catalog.timer'),
            'downloads': downloads, 'onedrive': onedrive, 'whisper': whisper,
            'api_fo': 'ok' if isinstance(raw.get('status'), dict) and raw['status'] else 'fail',
            'mcp_anki': ('unknown' if mcp is None else 'fail' if mcp != 'active'
                         else 'ok' if probe.get('mcp') else 'warn'),
            'tunnel': ('unknown' if tunnel is None else 'fail' if tunnel != 'active' or probe.get('ready') is False
                       else 'ok' if probe.get('ready') else 'unknown'),
            'disk': 'warn' if storage else 'ok' if raw.get('disk_free') else 'unknown'}


def collect_pipeline(raw, state):
    # Only called in the single-threaded --collect child. Keep the essential
    # dashboard available if historical artifact decoding outgrows its budget.
    def deadline(_signum, _frame):
        raise RuntimeError('optional telemetry deadline')

    db = state / 'hub.sqlite3'
    handler = signal.signal(signal.SIGALRM, deadline)
    try:
        signal.setitimer(signal.ITIMER_REAL, OPTIONAL_TELEMETRY_TIMEOUT)
        raw['pipeline'] = pipeline_telemetry.build(state)
    except Exception:
        raw['pipeline'] = {}  # unknown stays null; never fabricated
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, handler)
    try:
        if raw['pipeline']:
            ignored = raw['pipeline']['transcription']['ignored_jobs']
        else:
            _, ignored, *_ = pipeline_telemetry._queue(db, None)
        scope = raw['queue_scope']
        # Ignored = queued/leased jobs of owner-excluded disciplines (preserved, not done).
        scope['active'], scope['ignored'] = scope['active'] - ignored, scope['ignored'] + ignored
        raw['status']['transcription_jobs']['queued'] -= ignored
    except Exception:
        # Without the exclusion count, don't label all queued jobs eligible.
        raw['queue_scope'].update(active=None, ignored=None)
        raw['status']['transcription_jobs']['queued'] = None


def fetch_local():
    # Dedicated child: hard wall-clock cutoff, no unbounded API/SQLite work in a
    # request worker, only already-projected scalar output crosses this boundary.
    result = subprocess.run([sys.executable, str(Path(__file__).resolve()), '--collect'],
                            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                            timeout=COLLECTION_TIMEOUT, check=False)
    if result.returncode or len(result.stdout) > MAX_PAYLOAD:
        raise observer.Unavailable()
    return json.loads(result.stdout)


class ProjectedCache(observer.SnapshotCache):
    def __init__(self):
        # Child already projects. SnapshotCache still validates/projects a new
        # object via this explicit inverse scalar envelope, never passthrough.
        super().__init__(fetch=self._fetch)

    @staticmethod
    def _fetch():
        p = fetch_local()
        return {'status': {'transcription_jobs': {**p['transcription'], 'leased': p['transcription']['processing']},
                           'materials_total': p['pdf']['materials'], 'pdf_pages_total': p['pdf']['pages'],
                           'pdf_privacy': {'released_pages': p['pdf']['released'], 'blocked_pages': p['pdf']['blocked']},
                           'components': {'index': {'summary': {'source_videos': p['video']['indexed_objects']}}},
                           'sources': {'pending': p['video']['pending_sources']}},
                'active': [{'progress': p['transcription']['current_progress']}],
                'last_validated_at': p['transcription'].get('last_validated_at'),
                'queue_scope': p['queue_scope'], 'units': p['services'],
                'storage_receipt': {**p['storage'], 'observed_at': p['storage']['sample_observed_at']},
                'health_receipt': p['health'],
                'onedrive_receipt': p['onedrive'],
                'catalog_lessons': p['catalog']['lessons'], 'disciplines': p['disciplines'],
                'processing': p['processing'], 'integrations': p['integrations'],
                'pipeline': {'transcription': p['pace'], 'videos': p['downloads'], 'reviews': p['reviews'],
                             'throughput': p['throughput'],
                             'review_counts': p['review_counts'], 'reassessment': p['reassessment'],
                             'onedrive': {**p['onedrive'], 'updated_at': p['onedrive']['last_observed_at']}},
                'available_sources': p['video']['available_sources'],
                'disk_free': p['storage']['free_bytes'], 'disk_total': p['storage']['total_bytes']}


class DashboardApplication:
    def __init__(self, cache=None, *, state=STATE):
        self.cache = cache if cache is not None else ProjectedCache()
        self.state = state

    def __call__(self, environ, start_response):
        code, body = 200, b''
        limit = MAX_PAYLOAD
        path = environ.get('PATH_INFO', '')
        lesson_id = path.removeprefix('/api/lessons/') if path.startswith('/api/lessons/') else ''
        is_detail = bool(library.LESSON_ID.fullmatch(lesson_id))
        origin = environ.get('HTTP_ORIGIN')
        if (environ.get('HTTP_HOST') != 'localhost'
                or (origin is not None and origin != 'https://study.gatssby.com.br')
                or environ.get('HTTP_SEC_FETCH_SITE') == 'cross-site'):
            code = 403
        elif environ.get('REQUEST_METHOD') != 'GET':
            code = 405
        elif ((path not in ('/api/dashboard', '/api/library') and not is_detail)
              or environ.get('RAW_URI', path).split('?', 1)[0] != path):
            code = 404
        elif (environ.get('QUERY_STRING') or environ.get('CONTENT_LENGTH', '') not in ('', '0')
              or environ.get('HTTP_TRANSFER_ENCODING')):
            code = 400
        else:
            try:
                if path == '/api/dashboard':
                    payload = self.cache.get()
                else:
                    limit = 2 * library.MAX_TRANSCRIPT_BYTES if is_detail else library.MAX_CATALOG_BYTES
                    payload = library.read(self.state, lesson_id if is_detail else None)
                    if payload is None:
                        code = 404
                if payload is not None:
                    body = json.dumps(payload, allow_nan=False, ensure_ascii=False, separators=(',', ':')).encode()
                    if len(body) > limit:
                        code = 503
            except Exception:
                code = 503
        if code != 200:
            error = 'observation_unavailable' if code == 503 else HTTPStatus(code).phrase.lower().replace(' ', '_')
            body = json.dumps({'error': error}, separators=(',', ':')).encode()
        start_response(f'{code} {HTTPStatus(code).phrase}', [
            ('Content-Type', 'application/json; charset=utf-8'), ('Content-Length', str(len(body))),
            ('Cache-Control', 'private, no-store'), ('X-Content-Type-Options', 'nosniff')])
        return [body if environ.get('REQUEST_METHOD') != 'HEAD' else b'']


application = DashboardApplication()

if __name__ == '__main__':
    if sys.argv[1:] != ['--collect']:
        raise SystemExit(2)
    try:
        print(json.dumps(observer.project(collect_local()), allow_nan=False, separators=(',', ':')))
    except Exception:
        # No traceback, request targets, producer stderr, credentials or text.
        raise SystemExit(1) from None
