import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fo_hub import transcription as tr  # noqa: E402
from fo_hub.store import FOStore, lesson_id_for  # noqa: E402

URL = 'https://a.map.azionedge.net/{u}/dlx/{asset}/master.m3u8'
UUIDS = ('11111111-1111-1111-1111-111111111111', '22222222-2222-2222-2222-222222222222')


def lesson(subject, n, course='C', media=None, asset=None):
    media = media or f'{subject}-{n}'
    return {'course_id': course, 'media_id': media, 'subject': subject, 'module': f'Aulas > {subject}',
            'title': f'Aula {n:02d}', 'media_type': 'video', 'duration_s': 60,
            'video_url': URL.format(u=UUIDS[0], asset=asset or media)}


def make_store(tmp_path, rows):
    s = FOStore(tmp_path / 'fo.db')
    s.sync_lessons(rows)
    s.conn.execute('CREATE TABLE lesson_video_sources(lesson_id TEXT PRIMARY KEY, revision TEXT, '
                   'remote_path TEXT, size INTEGER, available INTEGER)')
    with s.conn:
        for i, (lid, ver) in enumerate(s.conn.execute('SELECT lesson_id,version FROM lessons').fetchall()):
            s.conn.execute('INSERT INTO lesson_video_sources VALUES(?,?,?,?,?)',
                           (lid, str(ver), f'onedrive:Federal Online/{i}.mp4', 100, 1))
    return s


def lease_all(q, n):
    out = []
    for i in range(n):
        job = q.lease(f'w{i}')
        out.append(None if job is None else (job['subject'], job['title']))
    return out


def test_least_advanced_discipline_first_in_pedagogical_order(tmp_path):
    # História is catalogued first and in reverse order: FIFO would starve the others.
    # Leased lessons count as their discipline's turn: after one lesson each, História
    # (1/3) trails Biologia (1/2) and Física (1/1, finished).
    rows = [lesson('História', n) for n in (3, 2, 1)] + [lesson('Biologia', n) for n in (2, 1)] \
        + [lesson('Física', 1)]
    q = tr.TranscriptionQueue(make_store(tmp_path, rows))
    for row in rows:
        q.enqueue(lesson_id_for('C', row['media_id'], None), 1)
    assert lease_all(q, 7) == [
        ('Biologia', 'Aula 01'), ('Física', 'Aula 01'), ('História', 'Aula 01'),
        ('História', 'Aula 02'), ('Biologia', 'Aula 02'), ('História', 'Aula 03'), None]


def test_cursor_survives_restart_and_empty_disciplines_do_not_block(tmp_path):
    rows = [lesson('Biologia', 1), lesson('Biologia', 2), lesson('Física', 1), lesson('Química', 1)]
    store = make_store(tmp_path, rows)
    q = tr.TranscriptionQueue(store)
    for row in rows:
        q.enqueue(lesson_id_for('C', row['media_id'], None), 1)
    assert q.lease('w1')['subject'] == 'Biologia'
    # Física's only source disappears: it must be skipped, not stall the rotation.
    with store.conn:
        store.conn.execute('UPDATE lesson_video_sources SET available=0 WHERE lesson_id=?',
                           (lesson_id_for('C', 'Física-1', None),))
    restarted = tr.TranscriptionQueue(store)
    assert restarted.lease('w2')['subject'] == 'Química'
    assert restarted.lease('w3')['subject'] == 'Biologia'
    assert store.conn.execute('SELECT last_discipline FROM transcription_rr_cursor').fetchone()[0] == 'Biologia'


def test_stream_first_seen_on_another_media_is_never_transcribed(tmp_path):
    a, b = lesson('Biologia', 1), lesson('Biologia', 2)
    store = make_store(tmp_path, [a, b])
    # Catalog race: B now carries A's stream (rotated auth prefix, same asset).
    stolen = dict(b, video_url=URL.format(u=UUIDS[1], asset=a['media_id']))
    store.sync_lessons([a, stolen])
    lid_b = lesson_id_for('C', b['media_id'], None)
    with store.conn:
        store.conn.execute("UPDATE lesson_video_sources SET revision='2' WHERE lesson_id=?", (lid_b,))
    assert (lid_b, 2) not in tr._eligible_sources(store.conn)
    assert (lesson_id_for('C', a['media_id'], None), 1) in tr._eligible_sources(store.conn)
    # Back to its own stream: eligible again.
    store.sync_lessons([a, b])
    with store.conn:
        store.conn.execute("UPDATE lesson_video_sources SET revision='3' WHERE lesson_id=?", (lid_b,))
    assert (lid_b, 3) in tr._eligible_sources(store.conn)


def test_interrupted_lesson_resumes_first_once_without_moving_the_cursor(tmp_path):
    rows = [lesson(s, n) for s in ('Biologia', 'Física', 'Química') for n in (1, 2)]
    store = make_store(tmp_path, rows)
    q = tr.TranscriptionQueue(store)
    for row in rows:
        q.enqueue(lesson_id_for('C', row['media_id'], None), 1)
    assert q.lease('w1')['subject'] == 'Biologia'
    interrupted = q.lease('w2')
    assert (interrupted['subject'], interrupted['title']) == ('Física', 'Aula 01')
    # Maintenance restart: the new worker recovers the lease and resumes it first.
    restarted = tr.TranscriptionQueue(store)
    assert restarted.recover() == 2
    resumed = restarted.lease('w3')
    assert (resumed['subject'], resumed['title']) in {('Biologia', 'Aula 01'), ('Física', 'Aula 01')}
    other = restarted.lease('w4')
    assert {(resumed['subject'], resumed['title']), (other['subject'], other['title'])} == {
        ('Biologia', 'Aula 01'), ('Física', 'Aula 01')}
    # Rotation continues after Física, the discipline the cursor already reached.
    assert restarted.lease('w5')['subject'] == 'Química'
    # Interrupted again: no second priority, it waits for its discipline's turn.
    assert restarted.recover() == 3
    state = dict(store.conn.execute('SELECT lesson_id,last_error FROM transcription_jobs WHERE last_error IS NOT NULL'))
    assert sorted(state.values()) == ['interrupted', 'interrupted_again', 'interrupted_again']
    first = restarted.lease('w6')
    assert first['last_error'] == 'interrupted' and first['subject'] == 'Química'
    assert restarted.lease('w7')['subject'] == 'Biologia'


def test_lesson_back_on_an_approved_original_jumps_the_rotation(tmp_path):
    rows = [lesson('Biologia', 1), lesson('Física', 1), lesson('Química', 1)]
    store = make_store(tmp_path, rows)
    q = tr.TranscriptionQueue(store)
    for row in rows:
        q.enqueue(lesson_id_for('C', row['media_id'], None), 1)
    lid = lesson_id_for('C', 'Química-1', None)
    path, size = store.conn.execute('SELECT remote_path,size FROM lesson_video_sources WHERE lesson_id=?',
                                    (lid,)).fetchone()
    with store.conn:
        # An approved transcript of an older version, bound to this same original.
        store.conn.execute("INSERT INTO transcripts VALUES(?,0,'whisper-large-v3','whisper_mvp_v1',?,'now')",
                           (lid, '{"passed": true, "source_sha256": "' + 'a' * 64 + '"}'))
        store.conn.execute("INSERT INTO transcript_source_bindings(lesson_id,version,revision,remote_path,size) "
                           "VALUES(?,0,'0',?,?)", (lid, path, size))
    assert q.lease('w1')['subject'] == 'Química'
    assert store.conn.execute('SELECT last_discipline FROM transcription_rr_cursor').fetchone()[0] is None
    assert q.lease('w2')['subject'] == 'Biologia'


def test_same_media_in_another_course_may_share_its_stream(tmp_path):
    a = lesson('Biologia', 1)
    twin = lesson('Biologia', 1, course='C2', media=a['media_id'])
    store = make_store(tmp_path, [a, twin])
    eligible = tr._eligible_sources(store.conn)
    assert (lesson_id_for('C2', a['media_id'], None), 1) in eligible
    assert (lesson_id_for('C', a['media_id'], None), 1) in eligible
