"""Approved transcripts survive a catalog revision only for byte-identical originals."""
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace
import wave

import pytest

from fo_hub import transcription as tr
from fo_hub.store import lesson_id_for

from test_round_robin import lesson, make_store

SOURCE = 'onedrive:Federal Online/a.mp4'


def fake_runner(case_ref, content, decoded):
    def run(cmd, **kwargs):
        case = case_ref[0]
        if cmd[:2] == ['rclone', 'copyto']:
            Path(cmd[3]).write_bytes(content[0])
        elif cmd[:2] == ['rclone', 'hashsum']:
            return SimpleNamespace(stdout=f'{case.source_quickxor}  {Path(cmd[3]).name}\n', stderr='')
        elif cmd[:2] == ['rclone', 'lsjson']:
            return SimpleNamespace(stdout=json.dumps({'IsDir': False, 'Size': 9,
                                                       'Hashes': {'quickxor': case.source_quickxor}}), stderr='')
        elif cmd[0] == 'ffprobe':
            return SimpleNamespace(stdout=json.dumps({'streams': [{'index': 0}],
                                                       'format': {'duration': 60}}), stderr='')
        elif cmd[0] == 'ffmpeg':
            filters = cmd[cmd.index('-af') + 1]
            samples = int(filters.split('atrim=end_sample=', 1)[1].split(',', 1)[0])
            with wave.open(cmd[-1], 'wb') as handle:
                handle.setparams((1, 2, 16000, 0, 'NONE', 'not compressed'))
                handle.writeframes(b'\xff\x7f' * samples)
            return SimpleNamespace(stdout='', stderr=f'[Parsed_ashowinfo_3 @ 0x1] n:0 pts:0 '
                                                      f'rate:16000 nb_samples:{samples}\n')
        elif cmd[0] == str(case.cfg.binary):
            decoded.append(content[0])
            rows = [{'offsets': {'from': 0, 'to': 59000},
                     'text': 'A função renal controla água ' + content[0].decode()}]
            Path(cmd[cmd.index('-of') + 1] + '.json').write_text(json.dumps({'transcription': rows}))
        else:
            raise AssertionError(f'unexpected command: {cmd!r}')
        return SimpleNamespace(stdout='', stderr='')
    return run


def new_revision(case, duration):
    """Catalog revision of the same lesson still mapped to the same OneDrive original."""
    case.store.sync_lessons([{'course_id': 'portal', 'media_id': 'video', 'subject': 'Biologia',
                              'title': 'Aula de biologia', 'media_type': 'video', 'duration_s': duration}])
    version = case.store.get_lesson(case.lesson_id)['version']
    with case.store.conn:
        case.store.conn.execute("UPDATE lesson_video_sources SET revision=?", (str(version),))
        case.store.conn.execute('UPDATE lesson_source_observations SET version=?', (version,))
    return version


@pytest.fixture
def approved_then_revised(mvp_case):
    ref, content, decoded = [None], [b'fakevideo'], []
    case = mvp_case(duration=60, runner=fake_runner(ref, content, decoded))
    ref[0] = case
    first = case.worker.run_once()
    assert first['state'] == 'done' and decoded == [b'fakevideo']
    v2 = new_revision(case, 61)
    assert case.store.get_transcript(case.lesson_id) is None  # old version is never published
    decoded.clear()
    return SimpleNamespace(case=case, content=content, decoded=decoded, v2=v2)


def binding(case, version):
    return case.store.conn.execute('''SELECT quickxor,source_sha256 FROM transcript_source_bindings
        WHERE lesson_id=? AND version=?''', (case.lesson_id, version)).fetchone()


def test_identical_original_reuses_approved_transcript_without_inference(approved_then_revised):
    t = approved_then_revised
    case = t.case
    sha = hashlib.sha256(b'fakevideo').hexdigest()
    assert tuple(binding(case, 1)) == (case.source_quickxor, sha)
    result = case.worker.run_once()
    assert result['state'] == 'done' and result['reused_version'] == 1
    assert t.decoded == []  # no Whisper call
    published = case.store.get_transcript(case.lesson_id)
    assert published['version'] == t.v2
    assert published['segments'][0]['text'].startswith('A função renal')
    qa = json.loads(case.store.conn.execute('SELECT qa_json FROM transcripts WHERE lesson_id=? AND version=?',
                                            (case.lesson_id, t.v2)).fetchone()[0])
    assert qa['reused_from'] == {'version': 1, 'source_sha256': sha} and qa['source_sha256'] == sha
    assert tuple(binding(case, t.v2)) == (case.source_quickxor, sha)
    # Idempotent: nothing left to lease, history kept.
    assert case.worker.run_once()['state'] == 'idle'
    assert case.store.conn.execute('SELECT COUNT(*) FROM transcripts').fetchone()[0] == 2


def test_different_bytes_are_transcribed_again(approved_then_revised):
    t = approved_then_revised
    t.content[0] = b'othervide'  # same size and QuickXor metadata, different bytes
    result = t.case.worker.run_once()
    assert result['state'] == 'done' and 'reused_version' not in result
    assert t.decoded == [b'othervide']
    assert t.case.store.get_transcript(t.case.lesson_id)['segments'][0]['text'].endswith('othervide')


@pytest.mark.parametrize('evidence', ['missing_sha', 'inconsistent_quickxor', 'inconsistent_sha', 'review_only'])
def test_missing_or_inconsistent_evidence_never_reuses(approved_then_revised, evidence):
    t = approved_then_revised
    c = t.case.store.conn
    with c:
        if evidence == 'missing_sha':
            c.execute("UPDATE transcripts SET qa_json=json_remove(qa_json,'$.source_sha256')")
            c.execute('UPDATE transcript_source_bindings SET source_sha256=NULL')
        elif evidence == 'inconsistent_quickxor':
            c.execute("UPDATE transcript_source_bindings SET quickxor=?", ('0' * 40,))
        elif evidence == 'inconsistent_sha':
            c.execute("UPDATE transcript_source_bindings SET source_sha256=?", ('0' * 64,))
        else:
            c.execute("UPDATE transcripts SET qa_json=json_set(qa_json,'$.passed',json('false'))")
    result = t.case.worker.run_once()
    assert result['state'] == 'done' and 'reused_version' not in result
    assert t.decoded == [b'fakevideo']


def test_legacy_bindings_gain_recorded_sha_but_no_invented_quickxor(tmp_path):
    store = make_store(tmp_path, [lesson('Biologia', 1)])
    lid = lesson_id_for('C', 'Biologia-1', None)
    c = store.conn
    with c:
        c.execute('DROP TABLE IF EXISTS transcript_source_bindings')
        c.execute('''CREATE TABLE transcript_source_bindings(lesson_id TEXT NOT NULL, version INTEGER NOT NULL,
            revision TEXT NOT NULL, remote_path TEXT NOT NULL, size INTEGER NOT NULL, PRIMARY KEY(lesson_id,version))''')
        c.execute("INSERT INTO transcripts VALUES(?,1,'whisper-large-v3','whisper_mvp_v1',?,'now')",
                  (lid, json.dumps({'passed': True, 'source_sha256': 'a' * 64})))
        c.execute("INSERT INTO transcript_source_bindings VALUES(?,1,'1',?,100)", (lid, SOURCE))
    tr.TranscriptionQueue(store)
    tr.TranscriptionQueue(store)  # migration is idempotent
    assert tuple(c.execute('SELECT quickxor,source_sha256 FROM transcript_source_bindings').fetchone()) \
        == (None, 'a' * 64)
