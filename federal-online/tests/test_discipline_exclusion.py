"""Owner-authorized permanent exclusion of whole disciplines from transcription."""
import fcntl
import os
import sqlite3
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fo_hub import discipline_exclusion as de  # noqa: E402
from fo_hub import transcription as tr  # noqa: E402
from fo_hub.worker import digest  # noqa: E402

from test_compensatory_scheduler import approve, lid  # noqa: E402
from test_round_robin import lesson, make_store  # noqa: E402

TARGET = ('Métodos de Estudo', 'Simulados', 'Ciências Básicas')


def rows():
    return [lesson('Química', 1), lesson('Química', 2),
            lesson('Curso de Ciências Básica', 1), lesson('Curso de Ciências Básica', 2),
            lesson('Métodos de Estudo', 1), lesson('Mini Simulados - Medicina UFPR', 1),
            # Imprecise text must not exclude academic lessons: the canonical mapper decides.
            {**lesson('Física', 1), 'module': 'Simulados > Física'},
            {**lesson('Química', 3), 'front': 'Ciências básicas da vida'},
            lesson('Inglês', 1)]


def checkpoint(state, key):
    path = state / 'transcription-mvp/checkpoints' / digest({'lesson_id': key[0], 'version': key[1]})
    path.mkdir(parents=True)
    (path / '0.json').write_text('{}')
    return path


@pytest.fixture
def world(tmp_path):
    data = rows()
    store = make_store(tmp_path, data)
    with store.conn:
        store.conn.execute('CREATE TABLE transcription_discipline_exclusions('
                           'discipline TEXT PRIMARY KEY, reason TEXT, created_at REAL)')
        store.conn.executemany('INSERT INTO transcription_discipline_exclusions VALUES(?,?,?)',
                               [('Inglês', 'owner_authorized_exact_exclusion', 1.0),
                                ('Espanhol', 'owner_authorized_exact_exclusion', 1.0)])
    q = tr.TranscriptionQueue(store)
    with store.conn:  # production runs the post-reset MVP queue
        store.conn.execute("INSERT INTO transcription_mvp_reset VALUES(1, '2026-11-23T01:26:11Z')")
    q.reconcile()
    by_subject = {(r['subject'], r['title'], r.get('front')): lid(r) for r in data}
    study = by_subject[('Métodos de Estudo', 'Aula 01', None)]
    chem = by_subject[('Química', 'Aula 01', None)]
    basic = by_subject[('Curso de Ciências Básica', 'Aula 01', None)]
    for lesson_id in (study, chem):
        approve(q, q.lease('w', lesson_id=lesson_id))
    running = q.lease('w', lesson_id=basic)  # the interrupted in-flight lesson
    state = tmp_path / 'state'
    kept = checkpoint(state, (chem, 1))
    dropped = checkpoint(state, (basic, running['version']))
    store.conn.commit()
    return {'db': tmp_path / 'fo.db', 'state': state, 'store': store, 'q': q, 'study': study,
            'chem': chem, 'basic': basic, 'kept': kept, 'dropped': dropped,
            'academic': [by_subject[('Física', 'Aula 01', None)],
                         by_subject[('Química', 'Aula 03', 'Ciências básicas da vida')]],
            'targets': {v for (s, _, _), v in by_subject.items()
                        if s in ('Curso de Ciências Básica', 'Métodos de Estudo',
                                 'Mini Simulados - Medicina UFPR')}}


def count(db, table, ids):
    marks = ','.join('?' * len(ids))
    return db.execute(f'SELECT count(*) FROM {table} WHERE lesson_id IN ({marks})', list(ids)).fetchone()[0]


def test_apply_removes_only_derived_data_of_the_canonical_disciplines(world, tmp_path):
    db = sqlite3.connect(world['db'])
    lessons_before = db.execute('SELECT * FROM lessons ORDER BY lesson_id').fetchall()
    sources_before = db.execute('SELECT * FROM lesson_video_sources ORDER BY lesson_id').fetchall()
    assert count(db, 'transcripts', world['targets']) == 1
    served = 'SELECT discipline, last_selection FROM transcription_rr_disciplines'
    served_before = dict(db.execute(served))
    assert served_before['Ciências Básicas'] == max(served_before.values())
    report = de.apply(world['db'], world['state'], TARGET, backup_root=tmp_path / 'backups')

    assert report['lessons'] == len(world['targets']) == 4
    assert report['deleted']['transcripts'] == 1 and report['deleted']['transcript_segments'] == 1
    assert report['deleted']['transcription_jobs'] == 4 and report['checkpoints_removed'] == 1
    for table in ('transcripts', 'transcript_segments', 'transcript_source_bindings',
                  'transcription_jobs', 'transcription_job_bindings'):
        assert count(db, table, world['targets']) == 0, table
    # Catalog, sources and every other discipline are untouched.
    assert db.execute('SELECT * FROM lessons ORDER BY lesson_id').fetchall() == lessons_before
    assert db.execute('SELECT * FROM lesson_video_sources ORDER BY lesson_id').fetchall() == sources_before
    assert count(db, 'transcripts', [world['chem']]) == 1
    assert count(db, 'transcription_jobs', world['academic']) == 2
    assert world['kept'].is_dir() and not world['dropped'].exists()
    # Prior exclusions keep their original rows; the new ones are added.
    assert dict(db.execute('SELECT discipline, reason FROM transcription_discipline_exclusions')) == {
        'Inglês': 'owner_authorized_exact_exclusion', 'Espanhol': 'owner_authorized_exact_exclusion',
        **{name: 'owner_authorized_exact_exclusion' for name in TARGET}}
    # Excluded disciplines leave the starvation clock; the others keep their history.
    assert dict(db.execute(served)) == {k: v for k, v in served_before.items() if k not in TARGET}
    db.close()
    picked = world['q'].lease('w2')
    assert picked['discipline'] not in TARGET
    db = sqlite3.connect(world['db'])

    # The protected backup holds the pre-change rows and the removed checkpoint.
    backup = Path(report['backup'])
    assert oct(backup.stat().st_mode & 0o777) == '0o700'
    snapshot = sqlite3.connect(backup / 'hub.sqlite3')
    assert count(snapshot, 'transcripts', world['targets']) == 1
    assert oct((backup / 'hub.sqlite3').stat().st_mode & 0o777) == '0o600'
    assert (backup / 'checkpoints' / world['dropped'].name / '0.json').is_file()


def test_transcripts_are_unreachable_and_never_scheduled_again(world, tmp_path):
    store = world['store']
    assert store.get_transcript(world['study']) is not None
    de.apply(world['db'], world['state'], TARGET, backup_root=tmp_path / 'backups')
    assert store.get_transcript(world['study']) is None
    assert store.search_transcripts('aula') and all(
        r['lesson_id'] not in world['targets'] for r in store.search_transcripts('aula'))
    assert set(tr.preview(store.conn)['disciplines']) == {'Química', 'Física'}

    # Restart, then a new catalog collection that re-observes and adds lessons.
    restarted = tr.TranscriptionQueue(store)
    restarted.recover()
    store.sync_lessons(rows() + [lesson('Curso de Ciências Básica', 3),
                                 lesson('Simulado 9: 27 a 29 de set', 9)])
    with store.conn:
        for i, (lesson_id, ver) in enumerate(store.conn.execute(
                'SELECT lesson_id,version FROM lessons WHERE lesson_id NOT IN '
                '(SELECT lesson_id FROM lesson_video_sources)').fetchall()):
            store.conn.execute('INSERT INTO lesson_video_sources VALUES(?,?,?,?,?)',
                               (lesson_id, str(ver), f'onedrive:Federal Online/new{i}.mp4', 100, 1))
    for lesson_id, ver in store.conn.execute('SELECT lesson_id,version FROM lessons').fetchall():
        restarted.enqueue(lesson_id, ver)
    picked = set()
    while (job := restarted.lease('w2')) is not None:
        picked.add(job['discipline'])
        approve(restarted, job)
    assert picked == {'Química', 'Física'}
    every_target = {lesson_id for lesson_id, s, f, m in store.conn.execute(
        'SELECT lesson_id,subject,front,module FROM lessons') if tr.discipline_for(s, f, m) in TARGET}
    assert len(every_target) == 6
    assert count(store.conn, 'transcription_jobs', every_target) == 0


def test_dry_run_changes_nothing(world, tmp_path):
    before = world['db'].read_bytes()
    plan = de.apply(world['db'], world['state'], TARGET, backup_root=tmp_path / 'backups', dry_run=True)
    assert plan['lessons'] == 4 and plan['deleted']['transcripts'] == 1 and plan['checkpoints_removed'] == 1
    assert world['db'].read_bytes() == before and world['dropped'].is_dir()
    assert not (tmp_path / 'backups').exists()


def test_unknown_names_and_a_running_worker_fail_closed(world, tmp_path):
    with pytest.raises(ValueError, match='not a canonical discipline'):
        de.apply(world['db'], world['state'], ('Ciencias Basicas',), backup_root=tmp_path / 'b')
    fd = os.open(str(world['db']) + '.transcription.lock', os.O_RDWR | os.O_CREAT, 0o600)
    fcntl.flock(fd, fcntl.LOCK_EX)
    try:
        with pytest.raises(BlockingIOError):
            de.apply(world['db'], world['state'], TARGET, backup_root=tmp_path / 'b')
    finally:
        os.close(fd)
    assert not (tmp_path / 'b').exists() and world['dropped'].is_dir()
    assert count(sqlite3.connect(world['db']), 'transcripts', world['targets']) == 1
