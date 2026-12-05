"""Owner-authorized permanent exclusion of whole disciplines from transcription.

Adds rows to transcription_discipline_exclusions (the scheduler, dashboard,
library and telemetry already honour it) and selectively deletes the
transcription-derived data of the affected lessons: transcripts of every version,
segments, source bindings, jobs, job bindings, review/phase/deferral rows and
checkpoints. Lessons, sources, materials and originals are never touched.

Runs only while no transcription worker holds the DB lock, inside one IMMEDIATE
transaction, after a verified online backup kept in a private directory.
Reports aggregate counts only, never titles or transcript text.
"""
from __future__ import annotations

import argparse
from contextlib import closing
import json
import os
from pathlib import Path
import shutil
import sqlite3
import sys
import time
from typing import Iterable, Sequence

from .disciplines import discipline_for
from .store import table_names
from .transcription import db_worker_lock
from .worker import digest

REASON = 'owner_authorized_exact_exclusion'
# Children first: every table here is transcription output or processing state.
DERIVED = ('transcript_segments', 'transcript_source_bindings', 'transcripts', 'focused_reviews',
           'transcription_review_log', 'transcription_job_phases', 'transcription_source_deferrals',
           'transcription_job_bindings', 'transcription_jobs')


def _targets(conn, names):
    lessons, known = {}, set()
    for lesson_id, subject, front, module, version in conn.execute(
            'SELECT lesson_id,subject,front,module,version FROM lessons'):
        name = discipline_for(subject, front, module)
        known.add(name)
        if name in names:
            lessons[lesson_id] = version
    unknown = sorted(set(names) - known)
    if unknown:
        raise ValueError(f'not a canonical discipline: {unknown}')
    return lessons


def _counts(conn, tables, ids):
    out = {}
    for table in DERIVED:
        if table not in tables:
            continue
        out[table] = 0
        for i in range(0, len(ids), 500):
            part = ids[i:i + 500]
            out[table] += conn.execute(f'SELECT count(*) FROM {table} WHERE lesson_id IN '
                                       f'({",".join("?" * len(part))})', part).fetchone()[0]
    return out


def _checkpoints(conn, state, lessons, tables):
    '''Checkpoint dirs of every known version of the target lessons (orphans included).'''
    versions = {(lid, v) for lid, current in lessons.items() for v in range(1, (current or 1) + 1)}
    for table in ('transcription_jobs', 'transcripts'):
        if table in tables:
            versions |= {(lid, v) for lid, v in conn.execute(f'SELECT lesson_id,version FROM {table}')
                         if lid in lessons}
    root = state / 'transcription-mvp' / 'checkpoints'
    return sorted(p for lid, v in versions
                  if (p := root / digest({'lesson_id': lid, 'version': v})).is_dir() and not p.is_symlink())


def apply(db: Path, state: Path, names: Iterable[str], *, backup_root: Path,
          reason: str = REASON, dry_run: bool = False) -> dict:
    names = tuple(dict.fromkeys(names))
    db, state = Path(db), Path(state)
    with db_worker_lock(db), closing(sqlite3.connect(db, timeout=60, isolation_level=None)) as conn:
        if dry_run:
            conn.execute('BEGIN')
            try:
                tables = table_names(conn)
                lessons = _targets(conn, names)
                return {'disciplines': list(names), 'lessons': len(lessons),
                        'deleted': _counts(conn, tables, sorted(lessons)),
                        'checkpoints_removed': len(_checkpoints(conn, state, lessons, tables)),
                        'dry_run': True}
            finally:
                conn.execute('ROLLBACK')
        _targets(conn, names)  # fail closed on unknown names before creating anything
        backup = backup_root / time.strftime('discipline-exclusion-%Y%m%dT%H%M%SZ', time.gmtime())
        backup_root.mkdir(mode=0o700, parents=True, exist_ok=True)
        backup.mkdir(mode=0o700)
        os.chmod(backup, 0o700)
        snapshot = backup / 'hub.sqlite3'
        os.close(os.open(snapshot, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600))
        # SQLite refuses to back up from a connection holding a write transaction:
        # snapshot through a second connection, then require the locked rows to match.
        with closing(sqlite3.connect(db, timeout=60)) as source, closing(sqlite3.connect(snapshot)) as target:
            source.backup(target)
            if target.execute('PRAGMA quick_check').fetchone()[0] != 'ok':
                raise RuntimeError('backup failed quick_check')
            snapshot_lessons = _targets(target, names)
            snapshot_counts = _counts(target, table_names(target), sorted(snapshot_lessons))
        conn.execute('BEGIN IMMEDIATE')
        try:
            tables = table_names(conn)
            lessons = _targets(conn, names)
            ids = sorted(lessons)
            before = _counts(conn, tables, ids)
            if lessons != snapshot_lessons or before != snapshot_counts:
                raise RuntimeError('database changed after the backup; rerun')
            checkpoints = _checkpoints(conn, state, lessons, tables)
            report = {'disciplines': list(names), 'lessons': len(ids), 'deleted': before,
                      'checkpoints_removed': len(checkpoints), 'dry_run': False}
            for path in checkpoints:
                shutil.copytree(path, backup / 'checkpoints' / path.name, symlinks=True)

            conn.execute('CREATE TABLE IF NOT EXISTS transcription_discipline_exclusions('
                         'discipline TEXT PRIMARY KEY, reason TEXT, created_at REAL)')
            now = time.time()
            conn.executemany('INSERT OR IGNORE INTO transcription_discipline_exclusions VALUES(?,?,?)',
                             [(name, reason, now) for name in names])
            for table in before:
                for i in range(0, len(ids), 500):
                    part = ids[i:i + 500]
                    conn.execute(f'DELETE FROM {table} WHERE lesson_id IN ({",".join("?" * len(part))})', part)
            if 'transcription_rr_disciplines' in tables:
                conn.executemany('DELETE FROM transcription_rr_disciplines WHERE discipline=?',
                                 [(name,) for name in names])
            if any(_counts(conn, tables, ids).values()):
                raise RuntimeError('derived rows survived the deletion')
            if conn.execute('PRAGMA foreign_key_check').fetchall():
                raise RuntimeError('foreign key violation')
            conn.execute('COMMIT')
        except BaseException:
            if conn.in_transaction:
                conn.execute('ROLLBACK')
            raise
        # The rows are gone and the backup holds the checkpoints: drop the originals.
        for path in checkpoints:
            shutil.rmtree(path)
        report['backup'] = str(backup)
        (backup / 'manifest.json').write_text(json.dumps({**report, 'applied_at': now}, indent=1))
        os.chmod(backup / 'manifest.json', 0o600)
        return report


def main(argv: Sequence[str] | None = None) -> int:
    p = argparse.ArgumentParser(description='Permanently exclude disciplines from transcription.')
    p.add_argument('--db', type=Path, required=True)
    p.add_argument('--state', type=Path, required=True)
    p.add_argument('--backup-root', type=Path, required=True)
    p.add_argument('--discipline', action='append', required=True)
    p.add_argument('--apply', action='store_true', help='default is a read-only dry run')
    args = p.parse_args(argv)
    report = apply(args.db, args.state, args.discipline, backup_root=args.backup_root,
                   dry_run=not args.apply)
    print(json.dumps(report, ensure_ascii=False))
    return 0


if __name__ == '__main__':
    sys.exit(main())
