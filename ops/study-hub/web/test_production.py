import io
import json
import sqlite3
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import observer
import production


class ProductionTests(unittest.TestCase):
    def test_optional_telemetry_timeout_preserves_core_observation(self):
        raw = {'queue_scope': {'active': 4, 'ignored': 1},
               'status': {'transcription_jobs': {'queued': 3}}}
        with patch('production.OPTIONAL_TELEMETRY_TIMEOUT', .01), \
             patch('production.pipeline_telemetry._queue', return_value=(0, 2, 0, {}, {}, [])), \
             patch('production.pipeline_telemetry.build', side_effect=lambda *a, **k: time.sleep(1)):
            production.collect_pipeline(raw, Path('.'))
        self.assertEqual(raw['queue_scope'], {'active': 2, 'ignored': 3})
        self.assertEqual(raw['status']['transcription_jobs']['queued'], 1)
        self.assertEqual(raw['pipeline'], {})

    def test_materials_health_uses_service_result_before_timer(self):
        timer = {'ActiveState': 'active', 'UnitFileState': 'enabled'}
        for active, result, schedule, expected in [
            ('failed', 'exit-code', timer, 'failed'),
            ('inactive', 'exit-code', timer, 'failed'),
            ('activating', 'success', timer, 'activating'),
            ('inactive', 'success', timer, 'scheduled'),
            ('inactive', 'success', {**timer, 'UnitFileState': 'disabled'}, 'inactive'),
            ('inactive', 'success', {}, 'unknown'),
        ]:
            self.assertEqual(production.materials_state({'ActiveState': active, 'Result': result}, schedule), expected)

    def test_wsgi_production_origin_and_exact_route_fail_closed(self):
        calls = []
        app = production.DashboardApplication(observer.SnapshotCache(lambda: calls.append(1) or {'disk_free': 4}))
        def request(**changes):
            env = {'REQUEST_METHOD': 'GET', 'PATH_INFO': '/api/dashboard', 'RAW_URI': '/api/dashboard',
                   'QUERY_STRING': '', 'HTTP_HOST': 'localhost', 'HTTP_ORIGIN': 'https://study.gatssby.com.br',
                   'wsgi.input': io.BytesIO()}
            env.update(changes)
            status = []
            body = b''.join(app(env, lambda s, h: status.append((s, dict(h)))))
            return status[0], body
        for changes, code in [({'HTTP_HOST': 'study.gatssby.com.br'}, '403'),
                              ({'HTTP_ORIGIN': 'https://gatssby.com.br'}, '403'),
                              ({'QUERY_STRING': 'x=1'}, '400'),
                              ({'RAW_URI': '//api/dashboard'}, '404'),
                              ({'REQUEST_METHOD': 'POST'}, '405'),
                              ({'CONTENT_LENGTH': '1'}, '400')]:
            self.assertTrue(request(**changes)[0][0].startswith(code))
        self.assertEqual(calls, [])
        (status, headers), body = request()
        self.assertTrue(status.startswith('200'))
        self.assertEqual(headers['Cache-Control'], 'private, no-store')
        self.assertEqual(json.loads(body)['storage']['free_bytes'], 4)
        self.assertLess(len(body), 16384)

    def test_database_counts_current_archive_and_ignored_without_selecting_text(self):
        with tempfile.TemporaryDirectory() as d:
            db = Path(d) / 'hub.sqlite3'
            c = sqlite3.connect(db)
            c.executescript('CREATE TABLE lessons(lesson_id TEXT, version INT, present INT, subject TEXT,'
                            ' front TEXT, module TEXT, title TEXT, duration_s REAL);'
                            'CREATE TABLE transcription_jobs(lesson_id TEXT,version INT,state TEXT,progress REAL,'
                            ' updated_at TEXT, last_error TEXT);'
                            'CREATE TABLE lesson_video_sources(lesson_id TEXT,available INT,revision TEXT,remote_path TEXT);'
                            'CREATE TABLE transcripts(lesson_id TEXT,version INT,corpus TEXT,qa_json TEXT,created_at TEXT);')
            c.executemany('INSERT INTO lessons(lesson_id,version,present) VALUES(?,?,?)',
                          [('a', 2, 1), ('b', 1, 0), ('c', 1, 1)])
            c.executemany('INSERT INTO transcription_jobs(lesson_id,version,state,progress) VALUES(?,?,?,?)',
                          [('a', 1, 'done', 1), ('a', 2, 'leased', .3), ('b', 1, 'queued', 0), ('c', 1, 'ignored', 0)])
            c.execute('INSERT INTO lesson_video_sources VALUES(?,?,?,?)', ('a', 1, '2', 'private'))
            c.executemany('INSERT INTO transcripts VALUES(?,?,?,?,?)', [
                ('a', 2, 'generated_v2', '{"passed":true}', '2026-11-07T18:00:00Z'),
                ('a', 1, 'generated_v2', '{"passed":true}', '2026-11-08T18:00:00Z'),
                ('a', 2, 'generated_v2', 'invalid', '2026-11-09T18:00:00Z'),
                ('a', 2, 'other', '{"passed":true}', '2026-11-10T18:00:00Z'),
            ])
            c.commit(); c.close()
            before = db.read_bytes()
            result = production.read_database(db)
            self.assertEqual(result['queue_scope'], {'active': 1, 'archived': 2, 'ignored': 1})
            self.assertEqual(result['active'], [{'progress': .3}])
            self.assertEqual(result['available_sources'], 1)
            self.assertEqual(result['last_validated_at'], 1794074400)
            self.assertEqual(result['catalog_lessons'], 2)
            self.assertEqual(db.read_bytes(), before)
            self.assertFalse((Path(d) / 'missing.db').exists())
            with self.assertRaises(sqlite3.Error):
                production.read_database(Path(d) / 'missing.db')

    def test_discipline_progress_uses_the_scheduler_preview(self):
        from fo_hub import transcription as tr
        from fo_hub.store import FOStore

        def lesson(subject, title, n, duration=60):
            return {'course_id': 'C', 'media_id': f'{subject}-{n}', 'subject': subject,
                    'module': f'Aulas > {subject}', 'title': title, 'media_type': 'video', 'duration_s': duration}

        with tempfile.TemporaryDirectory() as d:
            rows = [lesson('Biologia', 'Citologia', 1), lesson('Biologia', 'Genética', 2),
                    lesson('Física', 'Cinemática', 1, 1800), lesson('História', 'Brasil Colônia', 1),
                    lesson('História', 'Brasil Império', 2), lesson('Inglês', 'Reading', 1),
                    lesson('Química', 'Estequiometria', 1), lesson('Química', 'Soluções', 2)]
            store = FOStore(Path(d) / 'hub.sqlite3')
            store.sync_lessons(rows)
            c = store.conn
            c.execute('CREATE TABLE lesson_video_sources(lesson_id TEXT PRIMARY KEY, revision TEXT, '
                      'remote_path TEXT, size INTEGER, available INTEGER)')
            c.execute('CREATE TABLE transcription_discipline_exclusions(discipline TEXT PRIMARY KEY)')
            ids = {}
            with c:
                c.execute("INSERT INTO transcription_discipline_exclusions VALUES('Inglês')")
                for i, (lid, title, ver) in enumerate(c.execute('SELECT lesson_id,title,version FROM lessons').fetchall()):
                    ids[title] = lid
                    c.execute('INSERT INTO lesson_video_sources VALUES(?,?,?,?,1)',
                              (lid, str(ver), f'onedrive:Federal Online/{i}.mp4', 100))
            q = tr.TranscriptionQueue(store)
            q.reconcile()
            with c:
                c.execute("UPDATE transcription_jobs SET state='done',updated_at='2026-12-04T20:00:00Z' "
                          "WHERE lesson_id IN (?,?)", (ids['Citologia'], ids['Brasil Colônia']))
                c.execute("UPDATE transcription_jobs SET state='review' WHERE lesson_id=?", (ids['Estequiometria'],))
                c.execute('UPDATE lesson_video_sources SET available=0 WHERE lesson_id=?', (ids['Soluções'],))
            job = q.lease('w')
            self.assertEqual(job['discipline'], 'Física')  # 0/1, idle longest by name order
            digest = production._job_digest(job['lesson_id'], job['version'])
            (Path(d) / digest).mkdir()
            for name in ('0.json', '1.json', 'raw.tmp'):
                (Path(d) / digest / name).write_text('{}')
            result, current = production.discipline_progress(c, Path(d))
            by = {r['discipline']: r for r in result}
            self.assertEqual(list(by), ['Biologia', 'Física', 'História', 'Química'])  # Inglês excluded
            self.assertEqual({k: by['Biologia'][k] for k in ('total', 'done', 'pending', 'ready', 'unavailable')},
                             {'total': 2, 'done': 1, 'pending': 1, 'ready': 1, 'unavailable': 0})
            self.assertEqual(by['Biologia']['last_title'], 'Citologia')
            # Review is not an approval; a missing original stays in the denominator.
            self.assertEqual({k: by['Química'][k] for k in ('total', 'done', 'review', 'unavailable', 'ready')},
                             {'total': 2, 'done': 0, 'review': 1, 'unavailable': 1, 'ready': 0})
            self.assertEqual(current, {'title': 'Cinemática', 'discipline': 'Física', 'progress': 0,
                                       'checkpoints_done': 2, 'checkpoints_total': 4,
                                       'next_discipline': 'Biologia', 'next_priority': 'lowest_progress'})
            # Whatever the panel predicts is what the scheduler leases next.
            nxt = q.lease('w2')
            self.assertEqual((nxt['discipline'], nxt['priority']), ('Biologia', 'lowest_progress'))
            with c:
                c.execute("UPDATE transcription_jobs SET state='queued',lease_owner=NULL,last_error='interrupted' "
                          "WHERE lesson_id=?", (job['lesson_id'],))
            self.assertEqual(production.discipline_progress(c, Path(d))[1]['next_priority'], 'resume')

    def test_integration_health_needs_functional_tunnel_signals(self):
        active = {'ActiveState': 'active', 'Result': 'success'}
        units = {name: active for name in ('study-hub-fo-transcription.service', 'study-hub-fo-catalog.timer',
                                            'study-hub-fo-videos.timer', 'study-hub-fo-onedrive.timer',
                                            'anki-vnext-mcp.service', 'anki-vnext-mcp-tunnel.service')}
        raw = {'status': {'ok': 1}, 'disk_free': 5}
        health = production.integration_health(units, raw, {'ready': True, 'mcp': True})
        self.assertEqual(set(health.values()), {'ok'})
        degraded = production.integration_health(units, raw, {'ready': False, 'mcp': None})
        self.assertEqual((degraded['tunnel'], degraded['mcp_anki']), ('fail', 'warn'))
        failed = {**units, 'study-hub-fo-catalog.service': {'ActiveState': 'failed', 'Result': 'exit-code'}}
        self.assertEqual(production.integration_health(failed, raw, {})['catalog'], 'fail')
        self.assertEqual(production.integration_health({}, {}, {})['tunnel'], 'unknown')

    def test_tunnel_probe_returns_only_booleans(self):
        class Response(io.BytesIO):
            status = 200
            def __enter__(self): return self
            def __exit__(self, *a): return False
        def opener(url, timeout):
            if url.endswith('/readyz'):
                return Response(b'ready')
            return Response(json.dumps({'mcp_server_url': 'https://secret', 'channels': [
                {'name': 'main', 'probe_status': 'ok', 'details': [{'value': 'x'}]}]}).encode())
        self.assertEqual(production.tunnel_probe(opener), {'ready': True, 'mcp': True})
        def down(url, timeout):
            raise OSError('refused')
        self.assertEqual(production.tunnel_probe(down), {'ready': False, 'mcp': None})

    def test_storage_receipt_is_fresh_bounded_and_scalar_allowlisted(self):
        with patch('observer.time.time', return_value=10000):
            receipt = {'observed_at': 9990, 'available_bytes': 123, 'study_hub_bytes': 42,
                       'temp_bytes': 3, 'whisper_reserve_bytes': 99, 'growth_bytes_per_day': None,
                       'warning': 'low_reserve', 'private': 'token'}
            result = observer.project({'storage_receipt': receipt})['storage']
            self.assertEqual(result['study_hub_bytes'], 42)
            self.assertEqual(result['warning'], 'low_reserve')
            self.assertEqual(result['sample_observed_at'], 9990)
            self.assertNotIn('token', json.dumps(result))
            receipt['observed_at'] = 6400.25
            self.assertEqual(observer.project({'storage_receipt': receipt})['storage']['study_hub_bytes'], 42)
            for timestamp in (0, 10001, float('nan'), '9990'):
                receipt['observed_at'] = timestamp
                stale = observer.project({'storage_receipt': receipt})['storage']
                self.assertIsNone(stale['study_hub_bytes'])
                self.assertIsNone(stale['warning'])
                self.assertIsNone(stale['sample_observed_at'])

    def test_receipt_projection_never_turns_timer_or_start_timestamp_into_success(self):
        raw = {'units': {'onedrive': 'active'}, 'onedrive_receipt': {'updated_at': 123,
               'pdf_sync': 'verified', 'transcript_sync': 'failed', 'error_type': 'private-token'}}
        projected = observer.project(raw)
        self.assertEqual(projected['onedrive']['pdf_sync'], 'verified')
        self.assertNotIn('transcript_sync', projected['onedrive'])
        self.assertIsNone(projected['onedrive']['last_observed_at'])
        self.assertNotIn('private-token', json.dumps(projected))
        self.assertIsNone(projected['transcription']['eta_seconds'])


    def test_health_receipt_is_collected_and_survives_the_cache_envelope(self):
        from types import SimpleNamespace
        with tempfile.TemporaryDirectory() as d:
            state = Path(d)
            (state / 'telemetry').mkdir()
            receipt = {'observed_at': time.time(), 'alerts': ['onedrive_stale'], 'breaker_open': False,
                       'leased': 1, 'phase_age_s': 60.0, 'last_finished_age_s': 3600.0, 'eligible_queued': 2700,
                       'materials_fail_streak': 0, 'onedrive_age_s': 12000.0, 'active_deferrals': 13,
                       'persistent_deferrals': 0}
            (state / 'telemetry/health.json').write_text(json.dumps(receipt))
            response = Mock()
            response.read.return_value = b'{}'
            response.__enter__ = Mock(return_value=response)
            response.__exit__ = Mock(return_value=False)
            with patch('production.urlopen', return_value=response), \
                 patch('production.read_database', return_value={'queue_scope': {'active': 0, 'archived': 0, 'ignored': 0},
                        'active': [], 'available_sources': 0, 'current_jobs': {}, 'last_validated_at': None}), \
                 patch('production.subprocess.run', return_value=SimpleNamespace(stdout='')), \
                 patch('production.collect_pipeline'), \
                 patch('production.shutil.disk_usage', return_value=SimpleNamespace(free=10, total=20)):
                raw = production.collect_local(state)
            self.assertEqual(raw['health_receipt']['alerts'], ['onedrive_stale'])
            projected = observer.project(raw)
            self.assertEqual(projected['health']['alerts'], ['onedrive_stale'])
            cache = production.ProjectedCache()
            with patch('production.fetch_local', return_value=projected):
                again = cache.get()
            self.assertEqual(again['health'], projected['health'])
            self.assertLess(len(json.dumps(again)), 16384)

    def test_review_aggregates_survive_the_cache_envelope(self):
        pipeline = {'transcription': {}, 'review_counts': {'total': 46, 'grave': 45, 'leve': 0, 'desconhecida': 1},
                    'reassessment': {'validated': 2, 'review': 40, 'error': 1}}
        projected = observer.project({'pipeline': pipeline})
        self.assertEqual(projected['review_counts'], pipeline['review_counts'])
        self.assertEqual(projected['reassessment'], pipeline['reassessment'])
        cache = production.ProjectedCache()
        with patch('production.fetch_local', return_value=projected):
            again = cache.get()
        self.assertEqual(again['review_counts'], pipeline['review_counts'])
        self.assertEqual(again['reassessment'], pipeline['reassessment'])
        self.assertIsNone(observer.project({})['reassessment'])
        self.assertIsNone(observer.project({})['review_counts']['total'])

    def test_pipeline_projection_is_allowlisted_and_survives_cache_envelope(self):
        pipeline = {'observed_at': 1, 'transcription': {'comparable_samples': 15, 'median_processing_per_audio': 2.6,
                    'remaining_active_audio_s': 100, 'unknown_duration_jobs': 4, 'ignored_jobs': 178,
                    'eta_seconds': 260, 'eta_low_seconds': 250, 'eta_high_seconds': 270, 'completed_24h': 8,
                    'audio_24h_s': 12801, 'lesson_id': 'fo_secret',
                    'excluded_disciplines': ['Ciências Básicas', 'Inglês', 7, 'a\nb', 'x' * 60]},
                    'videos': {'verified': 2997, 'error': 5, 'unavailable': 3, 'other': 0, 'verified_bytes': 9, 'path': 'x'},
                    'onedrive': {'pdf_sync': 'verified', 'transcript_sync': 'failed', 'updated_at': 99.5,
                                 'transcript_files': 12, 'remote_videos': 2253, 'remote_video_bytes': 7, 'inventory_sha256': 'h'},
                    'reviews': [{'discipline': 'Química', 'severity': 'grave', 'reasons': {'bad_timestamp': 2},
                                 'intervals': [[2091.0, 2121.0]], 'state': 'review', 'text': 'SECRET'}] * 30}
        projected = observer.project({'pipeline': pipeline, 'last_validated_at': 123,
                                      'units': {'materials': 'scheduled'}})
        text = json.dumps(projected)
        for leaked in ('fo_secret', 'SECRET', 'inventory_sha256', '"path"'):
            self.assertNotIn(leaked, text)
        self.assertEqual(projected['pace']['eta_seconds'], 260)
        self.assertEqual(projected['pace']['ignored_jobs'], 178)
        # Owner exclusions are shown from data: printable names only, bounded.
        self.assertEqual(projected['pace']['excluded_disciplines'], ['Ciências Básicas', 'Inglês', 'x' * 40])
        self.assertEqual(observer.project({})['pace']['excluded_disciplines'], [])
        self.assertEqual(projected['downloads']['verified'], 2997)
        self.assertEqual(projected['onedrive']['pdf_sync'], 'verified')
        self.assertEqual(projected['onedrive']['remote_videos'], 2253)
        self.assertEqual(projected['onedrive']['remote_video_bytes'], 7)
        self.assertNotIn('transcript_sync', projected['onedrive'])
        self.assertNotIn('transcript_files', projected['onedrive'])
        self.assertEqual(projected['onedrive']['last_observed_at'], 99.5)
        self.assertEqual(len(projected['reviews']), 20)
        self.assertEqual(projected['reviews'][0]['reasons'], {'bad_timestamp': 2})
        cache = production.ProjectedCache()
        with patch('production.fetch_local', return_value=projected):
            again = cache.get()
        self.assertEqual(again['pace'], projected['pace'])
        self.assertEqual(again['transcription']['last_validated_at'], 123)
        self.assertEqual(again['services']['materials'], 'scheduled')
        self.assertEqual(again['onedrive'], projected['onedrive'])
        self.assertEqual(again['reviews'], projected['reviews'])
        self.assertLess(len(json.dumps(again)), 16384)
        self.assertIsNone(observer.project({})['pace']['eta_seconds'])


    def test_dashboard_additions_are_allowlisted_bounded_and_survive_envelope(self):
        disciplines = [{'discipline': f'Disciplina {i}', 'total': 100, 'done': 10, 'review': 1, 'pending': 89,
                        'ready': 80, 'last_done_at': 1796418532.5, 'last_title': 'T' * 300, 'lesson_id': 'fo_secret'}
                       for i in range(45)]
        raw = {'catalog_lessons': 3322, 'disciplines': disciplines,
               'processing': {'title': 'Análise Combinatória', 'discipline': 'Matemática', 'progress': .62,
                              'checkpoints_done': 2, 'checkpoints_total': 4, 'next_discipline': 'Português',
                              'remote_path': 'onedrive:private'},
               'integrations': {'tunnel': 'ok', 'mcp_anki': 'warn', 'disk': 'bogus', 'token': 'x'},
               'pipeline': {'throughput': {'inferred_24h_s': 25856, 'eta_seconds': 12342728, 'republished_7d': 6,
                                           'lesson_id': 'fo_x'}}}
        projected = observer.project(raw)
        text = json.dumps(projected)
        for leaked in ('fo_secret', 'remote_path', 'onedrive:private', 'token', 'fo_x'):
            self.assertNotIn(leaked, text)
        self.assertEqual(len(projected['disciplines']), 40)
        self.assertEqual(len(projected['disciplines'][0]['last_title']), 120)
        self.assertEqual(projected['integrations']['disk'], 'unknown')
        self.assertEqual(projected['integrations']['api_fo'], 'unknown')
        self.assertEqual(projected['throughput']['eta_seconds'], 12342728)
        self.assertIsNone(projected['throughput']['approved_7d'])
        self.assertEqual(projected['throughput']['republished_7d'], 6)
        with patch('production.fetch_local', return_value=projected):
            again = production.ProjectedCache().get()
        for key in ('catalog', 'disciplines', 'processing', 'throughput', 'integrations'):
            self.assertEqual(again[key], projected[key])
        self.assertLess(len(json.dumps(again, ensure_ascii=False).encode()), production.MAX_PAYLOAD)
        empty = observer.project({})
        self.assertIsNone(empty['processing'])
        self.assertIsNone(empty['throughput'])
        self.assertEqual(empty['disciplines'], [])


if __name__ == '__main__':
    unittest.main()
