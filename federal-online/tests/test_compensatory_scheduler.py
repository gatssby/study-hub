"""Sprint 3A: the least-advanced discipline (approved / current collection) goes first,
with a size-proportional guard so advanced disciplines are never abandoned."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fo_hub import transcription as tr  # noqa: E402
from fo_hub.store import lesson_id_for  # noqa: E402

from test_round_robin import lesson, make_store  # noqa: E402


def queue_with(tmp_path, rows):
    store = make_store(tmp_path, rows)
    q = tr.TranscriptionQueue(store)
    q.reconcile()
    return store, q


def lid(row):
    return lesson_id_for(row['course_id'], row['media_id'], None)


def mark_done(store, rows):
    with store.conn:
        for row in rows:
            store.conn.execute("UPDATE transcription_jobs SET state='done' WHERE lesson_id=?", (lid(row),))


def approve(q, job):
    q.finish(job, job['lease_owner'], [{'start': 0, 'end': 1, 'text': 'aula'}],
             {'passed': True, 'blockers': []}, job)


def picks(q, n, *, finish=True):
    out = []
    for i in range(n):
        job = q.lease(f'w{i}')
        if job is None:
            out.append(None)
            continue
        out.append(job['discipline'])
        if finish:
            approve(q, job)
    return out


def test_least_advanced_discipline_goes_first_even_with_more_lessons_done_elsewhere(tmp_path):
    hist = [lesson('História', n) for n in range(1, 5)]
    chem = [lesson('Química', n) for n in range(1, 5)]
    store, q = queue_with(tmp_path, hist + chem)
    mark_done(store, hist[:2])
    job = q.lease('w')
    assert (job['discipline'], job['title'], job['priority']) == ('Química', 'Aula 01', 'lowest_progress')


def test_progress_is_relative_to_each_collection_size(tmp_path):
    # Big: 5/100 approved (5 %). Small: 1/4 approved (25 %) despite fewer lessons done.
    big = [lesson('Matemática', n) for n in range(1, 101)]
    small = [lesson('Redação', n) for n in range(1, 5)]
    store, q = queue_with(tmp_path, big + small)
    mark_done(store, big[:5] + small[:1])
    counts = tr.preview(store.conn)['disciplines']
    assert (counts['Matemática']['done'], counts['Matemática']['total']) == (5, 100)
    assert (counts['Redação']['done'], counts['Redação']['total']) == (1, 4)
    assert q.lease('w')['discipline'] == 'Matemática'


def test_ties_go_to_the_discipline_longest_without_service_then_name(tmp_path):
    rows = [lesson(s, n) for s in ('Biologia', 'Física', 'Química') for n in (1, 2)]
    store, q = queue_with(tmp_path, rows)
    # All at 0 %: name order. Then Química is the only one at 0 %. Then all at 50 %:
    # Biologia was served longest ago.
    assert picks(q, 4) == ['Biologia', 'Física', 'Química', 'Biologia']


def test_starvation_guard_serves_an_advanced_discipline_at_its_proportional_bound(tmp_path):
    # História 5/10 (50 %) vs Química 0/20. Scope = 30 lessons, guard pace = 3:
    # História is due once (selections since served) x 10 >= 3 x 30, i.e. after 9 misses.
    hist = [lesson('História', n) for n in range(1, 11)]
    chem = [lesson('Química', n) for n in range(1, 21)]
    store, q = queue_with(tmp_path, hist + chem)
    mark_done(store, hist[:5])
    jobs = []
    for i in range(10):
        job = q.lease(f'w{i}')
        jobs.append((job['discipline'], job['priority']))
        approve(q, job)
    assert jobs[:9] == [('Química', 'lowest_progress')] * 9  # 9/20 = 45 % < 50 %
    assert jobs[9] == ('História', 'starvation')
    assert q.lease('w10')['discipline'] == 'Química'


def test_small_collections_get_a_proportionally_longer_guard(tmp_path):
    # Same 50 % lead, but a 2-lesson collection: guard after 3 x 22 / 2 = 33 misses, not 9.
    small = [lesson('Redação', n) for n in range(1, 3)]
    chem = [lesson('Química', n) for n in range(1, 21)]
    store, q = queue_with(tmp_path, small + chem)
    mark_done(store, small[:1])
    assert set(picks(q, 9)) == {'Química'}


def test_completed_discipline_is_skipped_and_queue_drains(tmp_path):
    rows = [lesson('Biologia', 1), lesson('Física', 1), lesson('Física', 2)]
    store, q = queue_with(tmp_path, rows)
    mark_done(store, rows[:1])
    assert picks(q, 3) == ['Física', 'Física', None]
    counts = tr.preview(store.conn)['disciplines']
    assert counts['Biologia'] == {**counts['Biologia'], 'total': 1, 'done': 1, 'ready': 0}


def test_discipline_without_executable_source_keeps_its_denominator_and_does_not_block(tmp_path):
    rows = [lesson('Química', 1), lesson('Química', 2), lesson('Biologia', 1), lesson('Biologia', 2)]
    store, q = queue_with(tmp_path, rows)
    mark_done(store, rows[2:3])
    with store.conn:
        store.conn.execute('UPDATE lesson_video_sources SET available=0 WHERE lesson_id IN (?,?)',
                           (lid(rows[0]), lid(rows[1])))
    job = q.lease('w')
    assert job['discipline'] == 'Biologia'
    counts = tr.preview(store.conn)['disciplines']['Química']
    # Temporarily unavailable, not excluded: the percentage must not jump.
    assert (counts['total'], counts['done'], counts['unavailable'], counts['ready']) == (2, 0, 2, 0)
    with store.conn:
        store.conn.execute('UPDATE lesson_video_sources SET available=1')
    approve(q, job)
    assert q.lease('w2')['discipline'] == 'Química'


def test_new_lessons_enter_the_denominator_and_shift_priority(tmp_path):
    bio = [lesson('Biologia', n) for n in (1, 2)]
    chem = [lesson('Química', n) for n in (1, 2)]
    store, q = queue_with(tmp_path, bio + chem)
    mark_done(store, bio[:1] + chem[:1])  # both at 50 %
    more = [lesson('Química', n, media=f'new-{n}') for n in (3, 4, 5, 6)]
    store.sync_lessons(bio + chem + more)
    with store.conn:
        for row in more:
            store.conn.execute('INSERT INTO lesson_video_sources VALUES(?,?,?,?,?)',
                               (lid(row), '1', f'onedrive:Federal Online/{row["media_id"]}.mp4', 100, 1))
    job = q.lease('w')
    assert tr.preview(store.conn)['disciplines']['Química']['total'] == 6
    assert job['discipline'] == 'Química'  # 1/6 < 1/2


def test_version_change_counts_only_the_current_version(tmp_path):
    bio = [lesson('Biologia', n) for n in (1, 2)]
    chem = [lesson('Química', n) for n in (1, 2, 3)]
    store, q = queue_with(tmp_path, bio + chem)
    mark_done(store, bio[:1] + chem[:1])  # 50 % vs 33 %
    # Biologia 1 gets a new catalog version: its approval belonged to the old one.
    store.sync_lessons([dict(bio[0], duration_s=61)] + bio[1:] + chem)
    version = store.get_lesson(lid(bio[0]))['version']
    with store.conn:
        store.conn.execute('UPDATE lesson_video_sources SET revision=? WHERE lesson_id=?', (str(version), lid(bio[0])))
    job = q.lease('w')
    counts = tr.preview(store.conn)['disciplines']['Biologia']
    assert (counts['total'], counts['done']) == (2, 0)
    assert job['discipline'] == 'Biologia'


def test_review_is_not_an_approval(tmp_path):
    bio = [lesson('Biologia', n) for n in (1, 2)]
    chem = [lesson('Química', n) for n in (1, 2, 3)]
    store, q = queue_with(tmp_path, bio + chem)
    mark_done(store, chem[:1])
    job = q.lease('w')
    assert job['discipline'] == 'Biologia'
    q.review(job, 'w', {'passed': False, 'blockers': [{'kind': 'loop'}]})
    counts = tr.preview(store.conn)['disciplines']['Biologia']
    assert (counts['done'], counts['review'], counts['total']) == (0, 1, 2)
    assert q.lease('w2')['discipline'] == 'Biologia'  # still 0 % < 33 %


def test_selection_history_survives_restart(tmp_path):
    rows = [lesson(s, n) for s in ('Biologia', 'Física') for n in (1, 2)]
    store, q = queue_with(tmp_path, rows)
    assert picks(q, 2) == ['Biologia', 'Física']
    restarted = tr.TranscriptionQueue(store)
    # Both at 50 %: Biologia was served first, so it is the one waiting longest.
    assert restarted.lease('w9')['discipline'] == 'Biologia'
    served = dict(store.conn.execute('SELECT discipline,last_selection FROM transcription_rr_disciplines'))
    assert served == {'Biologia': 3, 'Física': 2}


def test_resume_and_reuse_do_not_count_as_a_selection(tmp_path):
    rows = [lesson('Biologia', 1), lesson('Física', 1), lesson('Química', 1)]
    store, q = queue_with(tmp_path, rows)
    job = q.lease('w1')
    assert job['priority'] == 'lowest_progress'
    restarted = tr.TranscriptionQueue(store)
    restarted.recover()
    resumed = restarted.lease('w2')
    assert (resumed['lesson_id'], resumed['priority']) == (job['lesson_id'], 'resume')
    assert dict(store.conn.execute('SELECT discipline,last_selection FROM transcription_rr_disciplines')) == {
        'Biologia': 1}


def test_excluded_disciplines_are_neither_counted_nor_selected(tmp_path):
    rows = [lesson('Inglês', 1), lesson('Espanhol', 1), lesson('Química', 1)]
    store = make_store(tmp_path, rows)
    with store.conn:
        store.conn.execute('CREATE TABLE transcription_discipline_exclusions(discipline TEXT PRIMARY KEY)')
        store.conn.execute("INSERT INTO transcription_discipline_exclusions VALUES('Inglês'),('Espanhol')")
    q = tr.TranscriptionQueue(store)
    assert set(tr.preview(store.conn)['disciplines']) == {'Química'}
    assert picks(q, 2) == ['Química', None]


def test_pedagogical_order_inside_the_selected_discipline(tmp_path):
    rows = [lesson('Química', n) for n in (3, 1, 2)]
    store, q = queue_with(tmp_path, rows)
    titles = []
    for i in range(3):
        job = q.lease(f'w{i}')
        titles.append(job['title'])
        approve(q, job)
    assert titles == ['Aula 01', 'Aula 02', 'Aula 03']


def test_no_duplicate_leases_and_one_job_per_lesson(tmp_path):
    rows = [lesson('Química', 1), lesson('Biologia', 1)]
    store, q = queue_with(tmp_path, rows)
    first, second, third = q.lease('a'), q.lease('b'), q.lease('c')
    assert {first['lesson_id'], second['lesson_id']} == {lid(r) for r in rows} and third is None
    q.reconcile()
    assert tuple(store.conn.execute('SELECT COUNT(*), COUNT(DISTINCT lesson_id) FROM transcription_jobs')
                 .fetchone()) == (2, 2)


def test_preview_predicts_exactly_what_the_next_lease_selects(tmp_path):
    # The dashboard calls preview(); it must never diverge from lease().
    hist = [lesson('História', n) for n in range(1, 7)]
    rows = hist + [lesson(s, n) for s in ('Biologia', 'Química', 'Redação') for n in (1, 2, 3)]
    store, q = queue_with(tmp_path, rows)
    mark_done(store, hist[:3])
    for i in range(12):
        predicted = tr.preview(store.conn)['next']
        job = q.lease(f'w{i}')
        assert predicted == {'discipline': job['discipline'], 'priority': job['priority']}
        approve(q, job)
    assert tr.preview(store.conn)['next'] is None


def test_preview_while_leased_counts_the_running_lesson(tmp_path):
    # Biologia 0/2 is running its first lesson; once it is approved Biologia is at 50 %,
    # so the next turn is Química (1/4 = 25 %), not Biologia again.
    chem = [lesson('Química', n) for n in range(1, 5)]
    bio = [lesson('Biologia', n) for n in (1, 2)]
    store, q = queue_with(tmp_path, chem + bio)
    mark_done(store, chem[:1])
    assert q.lease('w')['discipline'] == 'Biologia'
    assert tr.preview(store.conn)['next'] == {'discipline': 'Química', 'priority': 'lowest_progress'}
