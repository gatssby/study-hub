"""Scalar pipeline telemetry from existing receipts/artifacts; never infers or writes.

Pace uses persisted ``elapsed_s`` (total job wall time) over ``duration_s``. Short
pilots (<5 min) and cache-assisted runs are excluded from comparable samples.
No transcript text, lesson IDs, paths, URLs or errors leave this module.
"""
from __future__ import annotations

import gzip
import json
import math
import os
from pathlib import Path
import sqlite3
import re
import statistics
import subprocess
import sys
import time
import zlib

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'federal-online'))
from fo_hub.disciplines import discipline_for  # noqa: E402

MIN_SAMPLES = 5
MIN_DURATION_S = 300
MAX_ARTIFACT_BYTES = 8 * 1024 * 1024
MAX_ARTIFACTS = 4000
SYNC_STATES = ('verified', 'failed', 'absent')
CACHE_PATH = 'telemetry/pipeline-artifacts.json'
CACHE_MAX_AGE_S = 4500  # hourly producer plus margin, like storage/health receipts


def _number(value):
    return value if type(value) in (int, float) and math.isfinite(value) and value >= 0 else None


def _artifact_paths(state):
    for folder in ('private', 'review'):
        root = state / 'transcripts' / folder
        if not root.is_dir():
            continue
        for path in sorted(root.glob('*/v*.json.gz'))[:MAX_ARTIFACTS]:
            if '.qa-v' in path.name or path.is_symlink():
                continue
            yield folder, path


def _cache_key(folder, path):
    return f'{folder}/{path.parent.name}/{path.name}'


def _summary(body):
    chunks = body.get('chunks') if isinstance(body.get('chunks'), list) else []
    return {'lesson_id': body.get('lesson_id'), 'version': body.get('version'), 'duration': _number(body.get('duration_s')),
            'elapsed': _number(body.get('elapsed_s')), 'created': _number(body.get('created_at')),
            'chunks': len(chunks), 'reused': sum(1 for c in chunks if isinstance(c, dict) and c.get('reused') is True),
            'blockers': (body.get('qa') or {}).get('blockers') if isinstance(body.get('qa'), dict) else None}


def refresh_artifact_cache(state, *, now=None):
    """Producer-side summary cache (hourly unit). Artifacts are immutable once
    published; size+mtime identity lets readers skip gunzip of unchanged bytes.
    The cache is private state; only aggregate projections are ever published.
    """
    now = time.time() if now is None else now
    entries = {}
    for folder, path in _artifact_paths(state):
        try:
            stat = path.stat()
        except OSError:
            continue
        if stat.st_size > MAX_ARTIFACT_BYTES:
            continue
        try:
            body = json.loads(gzip.decompress(path.read_bytes()))
        except (OSError, EOFError, ValueError, zlib.error):
            continue
        if isinstance(body, dict):
            entries[_cache_key(folder, path)] = {'size': stat.st_size, 'mtime_ns': stat.st_mtime_ns,
                                                 'summary': _summary(body)}
    destination = state / 'telemetry'
    destination.mkdir(mode=0o700, exist_ok=True)
    payload = json.dumps({'observed_at': now, 'entries': entries}, allow_nan=False).encode()
    temporary = destination / 'pipeline-artifacts.json.tmp'
    fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, 'wb') as stream:
        stream.write(payload)
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temporary, destination / 'pipeline-artifacts.json')
    return len(entries)


def _load_cache(state, now):
    try:
        data = json.loads((state / CACHE_PATH).read_bytes()[:16 * 1024 * 1024])
    except (OSError, ValueError):
        return {}
    if not isinstance(data, dict) or _number(data.get('observed_at')) is None or now - data['observed_at'] > CACHE_MAX_AGE_S:
        return {}
    entries = data.get('entries')
    return entries if isinstance(entries, dict) else {}


def _artifacts(state, now):
    cache = _load_cache(state, now)
    for folder, path in _artifact_paths(state):
        try:
            stat = path.stat()
        except OSError:
            continue
        if stat.st_size > MAX_ARTIFACT_BYTES:
            continue
        entry = cache.get(_cache_key(folder, path))
        if (isinstance(entry, dict) and entry.get('size') == stat.st_size
                and entry.get('mtime_ns') == stat.st_mtime_ns and isinstance(entry.get('summary'), dict)
                and 'version' in entry['summary']):
            yield folder, entry['summary']
            continue
        try:
            body = json.loads(gzip.decompress(path.read_bytes()))
        except (OSError, EOFError, ValueError, zlib.error):
            continue
        if isinstance(body, dict):
            yield folder, _summary(body)


def _comparable(item):
    return (item['duration'] and item['elapsed'] and item['duration'] >= MIN_DURATION_S and item['reused'] == 0)


def _quantile(values, q):
    ordered = sorted(values)
    position = (len(ordered) - 1) * q
    low, high = math.floor(position), math.ceil(position)
    return ordered[low] + (ordered[high] - ordered[low]) * (position - low)


def _queue(db: Path, excluded):
    deadline = time.monotonic() + 3
    connection = sqlite3.connect(f'file:{db}?mode=ro', uri=True, timeout=.5)
    try:
        connection.execute('PRAGMA query_only=ON')
        connection.set_progress_handler(lambda: int(time.monotonic() > deadline), 1000)
        tables = {r[0] for r in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if excluded is None:
            excluded = frozenset(r[0] for r in connection.execute(
                'SELECT discipline FROM transcription_discipline_exclusions')) if 'transcription_discipline_exclusions' in tables else frozenset()
        rows = connection.execute('''SELECT j.state, l.subject, l.front, l.module, l.duration_s, l.lesson_id, l.version
            FROM transcription_jobs j JOIN lessons l ON l.lesson_id=j.lesson_id
            WHERE l.present=1 AND j.version=l.version''').fetchall()
    finally:
        connection.close()
    remaining = ignored = 0
    unknown_duration = 0
    disciplines, states = {}, {}
    for state, subject, front, module, duration, lesson, version in rows:
        name = discipline_for(subject, front, module)
        disciplines[lesson, version], states[lesson, version] = name, state
        if state not in ('queued', 'leased'):
            continue
        if name in excluded and state == 'queued':
            ignored += 1  # an already-leased lesson finishes and still counts as active work
        elif _number(duration):
            remaining += duration
        else:
            unknown_duration += 1
    return remaining, ignored, unknown_duration, disciplines, states, sorted(excluded)


WORKER_UNIT = 'study-hub-fo-transcription.service'
# Controlled requalifications (ACTIVATION.md) run the same worker code in transient units.
REQUALIFY_UNITS = 'study-hub-fo-requalify*.service'
WEEK_S = 7 * 86400
CHUNK_S, OVERLAP_S = 600, 2  # fo_hub.worker CHUNK_SECONDS / OVERLAP_SECONDS
_RECEIPT = re.compile(r'^(\d+(?:\.\d+)?) [^{]*?(\{.*\})\s*$')


def journal_records(now, runner=subprocess.run):
    """Per-job receipts the worker already prints (one JSON line per job).

    Returns None when the journal is unreadable, so callers report unknown.
    """
    try:
        result = runner(['journalctl', '-u', WORKER_UNIT, '-u', REQUALIFY_UNITS, '--since', f'@{int(now - WEEK_S)}',
                         '-o', 'short-unix', '--no-pager', '-q'],
                        capture_output=True, text=True, timeout=3, check=False)
    except (OSError, subprocess.SubprocessError):
        return None
    if result.returncode or len(result.stdout) > 8 * 1024 * 1024:
        return None
    records = []
    for line in result.stdout.splitlines():
        match = _RECEIPT.match(line)
        if not match or '"audio_s"' not in match[2]:
            continue
        try:
            body = json.loads(match[2])
        except ValueError:
            continue
        if isinstance(body, dict):
            records.append((float(match[1]), body))
    return records


def _chunks(audio):
    return 1 if audio <= CHUNK_S else 1 + math.ceil((audio - CHUNK_S) / (CHUNK_S - OVERLAP_S))


def throughput(records, remaining_audio_s, now):
    """Inference, approval and no-inference recovery kept apart.

    Inferred audio counts only chunks actually decoded; a reused approved
    transcript or a fully checkpointed requalification approves without
    inference and never inflates throughput. ETA = pending audio / audio
    inferred per wall-clock second over the observed window (downtime included).
    """
    if records is None:
        return None
    out = {key: 0 for key in ('inferred_24h_s', 'inferred_7d_s', 'approved_24h', 'approved_7d',
                              'recovered_24h', 'recovered_7d', 'republished_24h', 'republished_7d',
                              'review_24h', 'review_7d')}
    ratios, first = [], None
    for stamp, rec in records:
        age = now - stamp
        audio = _number(rec.get('audio_s'))
        if not 0 <= age <= WEEK_S or not audio:
            continue
        windows = ('24h', '7d') if age <= 86400 else ('7d',)
        state = rec.get('state')
        reused = rec.get('reused_chunks') if type(rec.get('reused_chunks')) is int else 0
        total = _chunks(audio)
        decoded = 0 if 'reused_version' in rec else max(0, total - reused)
        wall = sum(_number(rec.get(k)) or 0 for k in ('download_s', 'processing_s', 'qa_s', 'publication_s'))
        first = min(first, stamp - wall) if first is not None else stamp - wall
        for w in windows:
            out[f'inferred_{w}_s'] += audio * decoded / total
            if state == 'done':
                out[f'approved_{w}'] += 1
                out[f'recovered_{w}'] += decoded == 0
                out[f'republished_{w}'] += 'reused_version' in rec
            elif state == 'review':
                out[f'review_{w}'] += 1
        if decoded == total and reused == 0 and audio >= MIN_DURATION_S and wall > 0:
            ratios.append(wall / audio)
    window = min(WEEK_S, now - first) if first is not None else 0
    rate = out['inferred_7d_s'] / window if window >= 6 * 3600 else 0
    enough = rate > 0 and len(ratios) >= MIN_SAMPLES
    result: dict[str, float | int | None] = {k: round(v) for k, v in out.items()}
    result.update(comparable_samples=len(ratios), window_s=round(window),
                  median_wall_per_audio=round(statistics.median(ratios), 3) if enough else None,
                  audio_per_day_s=round(rate * 86400) if enough else None,
                  eta_seconds=round(remaining_audio_s / rate) if enough else None)
    return result


def build(state: Path, *, now: float | None = None, excluded=None, records=None) -> dict:
    """``excluded=None`` reads the scheduler's persisted exclusion preference;
    ``records=None`` reads the worker's job receipts from the journal."""
    now = time.time() if now is None else now
    excluded = None if excluded is None else frozenset(excluded)
    remaining, ignored, unknown_duration, disciplines, states, excluded = _queue(state / 'hub.sqlite3', excluded)
    approved, reviewed = [], []
    for folder, summary in _artifacts(state, now):
        (approved if folder == 'private' else reviewed).append(summary)
    ratios = [i['elapsed'] / i['duration'] for i in approved + reviewed if _comparable(i)]
    recent = [i for i in approved if i['created'] and now - 86400 <= i['created'] <= now]
    median = eta = low = high = None
    if len(ratios) >= MIN_SAMPLES:
        median = round(statistics.median(ratios), 4)
        # Jobs without catalog duration are reported separately, not guessed.
        eta = round(remaining * median)
        low, high = round(remaining * _quantile(ratios, .25)), round(remaining * _quantile(ratios, .75))
    reviews = []
    for item in reviewed:
        identity = item['lesson_id'], item['version']
        if states.get(identity) != 'review':
            continue  # historical artifact superseded by publication/new version
        blockers = item['blockers'] if isinstance(item['blockers'], list) else None
        kinds, intervals = {}, []
        for flag in blockers or ():
            if isinstance(flag, dict) and isinstance(flag.get('kind'), str):
                kinds[flag['kind'][:40]] = kinds.get(flag['kind'][:40], 0) + 1
                start, end = _number(flag.get('start')), _number(flag.get('end'))
                if start is not None and end is not None and len(intervals) < 8:
                    intervals.append([round(start, 1), round(end, 1)])
        reviews.append({'discipline': disciplines.get(identity, 'Outros'),
                        'severity': 'grave' if kinds else ('desconhecida' if blockers is None else 'leve'),
                        'reasons': kinds, 'intervals': intervals, 'state': 'review'})
    # Aggregate over ALL current reviews, not the truncated display list.
    review_counts = {'total': len(reviews),
                     **{level: sum(1 for r in reviews if r['severity'] == level)
                        for level in ('grave', 'leve', 'desconhecida')}}
    reassessment = None
    try:
        connection = sqlite3.connect(f'file:{state / "hub.sqlite3"}?mode=ro', uri=True, timeout=.5)
        try:
            connection.execute('PRAGMA query_only=ON')
            if connection.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='transcription_review_log'").fetchone():
                reassessment = {k: 0 for k in ('validated', 'review', 'error')}
                for outcome, n in connection.execute('SELECT outcome, COUNT(*) FROM transcription_review_log GROUP BY outcome'):
                    if outcome in reassessment:
                        reassessment[outcome] += n
        finally:
            connection.close()
    except sqlite3.Error:
        pass
    videos = {'verified': 0, 'error': 0, 'unavailable': 0, 'other': 0, 'verified_bytes': 0}
    try:
        items = json.loads((state / 'videos.json').read_bytes()[:16 * 1024 * 1024]).get('items', {})
    except (OSError, ValueError, AttributeError):
        items = None
    if isinstance(items, dict):
        for entry in items.values():
            status = entry.get('status') if isinstance(entry, dict) else None
            key = 'verified' if status in ('verified', 'existing_remote_verified') else status if status in ('error', 'unavailable') else 'other'
            videos[key] += 1
            if key == 'verified' and type(entry.get('size')) is int:
                videos['verified_bytes'] += entry['size']
    else:
        videos = None
    try:
        receipt = json.loads((state / 'onedrive-status.json').read_bytes()[:65536])
    except (OSError, ValueError):
        receipt = {}
    receipt = receipt if isinstance(receipt, dict) else {}
    pdf_sync = receipt.get('pdf_sync')
    onedrive = {'pdf_sync': pdf_sync if pdf_sync in SYNC_STATES else 'unknown',
                **{key: _number(receipt.get(key)) for key in ('updated_at', 'remote_videos', 'remote_video_bytes')}}
    return {'observed_at': now,
            'transcription': {'comparable_samples': len(ratios), 'median_processing_per_audio': median,
                              'remaining_active_audio_s': round(remaining), 'unknown_duration_jobs': unknown_duration,
                              'ignored_jobs': ignored, 'excluded_disciplines': excluded, 'eta_seconds': eta, 'eta_low_seconds': low, 'eta_high_seconds': high,
                              'completed_24h': len(recent), 'audio_24h_s': round(sum(i['duration'] or 0 for i in recent))},
            'throughput': throughput(journal_records(now) if records is None else records, remaining, now),
            'videos': videos, 'onedrive': onedrive, 'reviews': reviews[:20],
            'review_counts': review_counts, 'reassessment': reassessment}


if __name__ == '__main__':
    if sys.argv[1:2] == ['--refresh-cache']:
        print(json.dumps({'cached_artifacts': refresh_artifact_cache(Path(sys.argv[2]))}, allow_nan=False))
    else:
        print(json.dumps(build(Path(sys.argv[1])), allow_nan=False))
