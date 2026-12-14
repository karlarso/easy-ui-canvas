#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Canvas lock: only a running canvas can be locked, locked rows pin by locked_at,
stop and archive are refused until unlock, and rename keeps the new fields.
Run: python3 tests/test_lock.py
"""
import http.client
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import unittest
from functools import partial
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = str(ROOT / 'scripts' / 'canvas.py')
os.environ.setdefault('UI_CANVAS_LANG', 'en')
sys.path.insert(0, str(ROOT / 'scripts'))
import canvas as canvas_mod  # noqa: E402

canvas_mod.ListHandler.log_message = lambda *args: None

EN = json.loads((ROOT / 'assets' / 'i18n.json').read_text(encoding='utf-8'))['en']


def free_port():
    sock = socket.socket()
    sock.bind(('127.0.0.1', 0))
    port = sock.getsockname()[1]
    sock.close()
    return port


class _HealthHandler(BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'

    def do_GET(self):
        mode = getattr(self.server, 'mode', 'running')
        if mode == 'bad':
            body = b'not-json'
            self.send_response(200)
            self.send_header('Content-Type', 'text/plain')
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        if mode == 'other':
            payload = {'service': 'other', 'id': self.server.cid}
        else:
            payload = {'service': 'ui-canvas', 'id': self.server.cid, 'pid': os.getpid()}
        body = json.dumps(payload).encode()
        self.send_response(200)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, fmt, *args):
        return


class LockTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix='uic-lock-'))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        canvas_mod.ensure_runtime(self.tmp)
        self.servers = []

    def tearDown(self):
        for server in self.servers:
            server.shutdown()
            server.server_close()

    def publish(self, cid, port, name='Canvas', created_at='2026-01-01T00:00:00+00:00', **extra):
        entry = self.tmp / 'canvases' / ('%d-%s' % (port, cid))
        entry.mkdir(parents=True)
        meta = {'schema': 1, 'id': cid, 'id_scheme': 'number', 'name': name, 'created_at': created_at}
        meta.update(extra)
        (entry / 'canvas.json').write_text(json.dumps(meta) + '\n', encoding='utf-8')
        project = {
            'id': 'project-' + cid, 'name': name, 'revision': 'v1',
            'frames': [{'id': 'home', 'title': 'Home', 'width': 390, 'height': 844, 'path': 'frames/home.html'}],
        }
        (entry / 'project.json').write_text(json.dumps(project) + '\n', encoding='utf-8')
        return entry

    def meta(self, entry):
        return json.loads((entry / 'canvas.json').read_text(encoding='utf-8'))

    def listen(self, cid, mode='running'):
        port = free_port()
        server = ThreadingHTTPServer(('127.0.0.1', port), _HealthHandler)
        server.cid = cid
        server.mode = mode
        self.servers.append(server)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        return port, server

    def cli(self, *args):
        env = dict(os.environ, UI_CANVAS_LANG='en', UI_CANVAS_RUNTIME=str(self.tmp))
        return subprocess.run([sys.executable, SCRIPT, *args, '--runtime-dir', str(self.tmp)],
                              env=env, capture_output=True, text=True, timeout=60)

    def test_only_running_can_lock_and_a_second_lock_keeps_the_time(self):
        port, server = self.listen('1')
        entry = self.publish('1', port, name='Live')
        before = (entry / 'project.json').read_bytes()
        with mock.patch.object(canvas_mod, 'now', return_value='2026-06-01T00:00:00+00:00'):
            locked = canvas_mod.set_canvas_lock(self.tmp, '#1', True)
        self.assertTrue(locked['locked'])
        self.assertEqual(locked['locked_at'], '2026-06-01T00:00:00+00:00')
        stored = self.meta(entry)
        self.assertTrue(stored['locked'])
        self.assertEqual(stored['locked_at'], '2026-06-01T00:00:00+00:00')
        self.assertEqual(stored['name'], 'Live')
        self.assertEqual(stored['id'], '1')
        self.assertEqual((entry / 'project.json').read_bytes(), before)
        with mock.patch.object(canvas_mod, 'now', return_value='2026-07-01T00:00:00+00:00'):
            again = canvas_mod.set_canvas_lock(self.tmp, '1', True)
        self.assertEqual(again['locked_at'], '2026-06-01T00:00:00+00:00')

        stopped_port = free_port()
        stopped = self.publish('2', stopped_port, name='Down')
        with self.assertRaises(canvas_mod.CanvasError) as not_running:
            canvas_mod.set_canvas_lock(self.tmp, '2', True)
        self.assertEqual(not_running.exception.status, 409)
        self.assertEqual(str(not_running.exception), EN['s.lockNotRunning'])
        self.assertNotIn('locked', self.meta(stopped))

        server.mode = 'bad'
        with self.assertRaises(canvas_mod.CanvasError) as unresponsive:
            canvas_mod.set_canvas_lock(self.tmp, '1', True)
        self.assertEqual(str(unresponsive.exception), EN['s.lockNotRunning'])
        self.assertEqual(self.meta(entry)['locked_at'], '2026-06-01T00:00:00+00:00')
        server.mode = 'other'
        with self.assertRaises(canvas_mod.CanvasError):
            canvas_mod.set_canvas_lock(self.tmp, '1', True)
        server.mode = 'running'

        missing = self.tmp / 'canvases' / ('%d-3' % free_port())
        missing.mkdir()
        (missing / 'project.json').write_text('{"id":"p","name":"x","revision":"v1","frames":[]}\n', encoding='utf-8')
        with self.assertRaises(canvas_mod.CanvasError) as no_meta:
            canvas_mod.set_canvas_lock(self.tmp, '3', True)
        self.assertEqual(str(no_meta.exception), EN['s.lockNotRunning'])

        canvas_mod.remove_canvas(self.tmp, '2')
        with self.assertRaises(canvas_mod.CanvasError) as archived:
            canvas_mod.set_canvas_lock(self.tmp, '2', True)
        self.assertEqual(archived.exception.status, 409)
        self.assertEqual(str(archived.exception), EN['s.lockNotRunning'])

    def test_pinned_order_is_newest_lock_then_the_old_created_at_order(self):
        same_lock = '2026-06-01T00:00:00+00:00'
        self.publish('10', free_port(), created_at='2020-01-01T00:00:00+00:00', locked=True, locked_at='2026-06-02T00:00:00+00:00')
        self.publish('2', free_port(), created_at='2026-08-01T00:00:00+00:00', locked=True, locked_at=same_lock)
        self.publish('3', free_port(), created_at='2026-01-01T00:00:00+00:00', locked=True, locked_at=same_lock)
        self.publish('4', free_port(), created_at='2026-09-01T00:00:00+00:00', locked=True)
        self.publish('8', free_port(), created_at='2026-08-01T00:00:00+00:00')
        self.publish('7', free_port(), created_at='2026-07-01T00:00:00+00:00', locked=False)
        self.publish('1', free_port(), created_at='2026-01-01T00:00:00+00:00')
        self.publish('9', free_port(), name='No time')
        self.publish('abc123', free_port(), name='Legacy', id_scheme=None)
        # id_scheme=None was passed via extra and overwrites. publish uses meta.update(extra).
        # A legacy id should not carry id_scheme number. Fix the file.
        legacy = self.tmp / 'canvases'
        for entry in legacy.iterdir():
            if entry.name.endswith('-abc123'):
                data = json.loads((entry / 'canvas.json').read_text(encoding='utf-8'))
                data.pop('id_scheme', None)
                data.pop('created_at', None)
                (entry / 'canvas.json').write_text(json.dumps(data) + '\n', encoding='utf-8')
            if entry.name.endswith('-9'):
                data = json.loads((entry / 'canvas.json').read_text(encoding='utf-8'))
                data.pop('created_at', None)
                (entry / 'canvas.json').write_text(json.dumps(data) + '\n', encoding='utf-8')
        stringy = self.publish('5', free_port(), created_at='2026-12-01T00:00:00+00:00', locked='true', locked_at='2026-12-01T00:00:00+00:00')
        order = [item['id'] for item in canvas_mod.scan_canvases(self.tmp)]
        self.assertEqual(order, ['10', '2', '3', '4', '5', '8', '7', '1', '9', 'abc123'])
        pinned = {item['id']: item for item in canvas_mod.scan_canvases(self.tmp)}
        self.assertTrue(pinned['4']['locked'])
        self.assertIsNone(pinned['4']['locked_at'])
        self.assertFalse(pinned['5']['locked'])
        self.assertFalse(pinned['7']['locked'])
        self.assertEqual(self.meta(stringy)['locked'], 'true')

    def test_stop_and_archive_are_refused_until_unlock_on_the_function_and_the_cli(self):
        port, server = self.listen('1')
        entry = self.publish('1', port, name='Held', created_at='2026-01-01T00:00:00+00:00')
        canvas_mod.set_canvas_lock(self.tmp, '1', True)
        for call in (
            lambda: canvas_mod.stop_canvas(self.tmp, '1'),
            lambda: canvas_mod.remove_canvas(self.tmp, '1'),
        ):
            with self.assertRaises(canvas_mod.CanvasError) as refused:
                call()
            self.assertEqual(refused.exception.status, 409)
        with self.assertRaises(canvas_mod.CanvasError) as stop_error:
            canvas_mod.stop_canvas(self.tmp, '1')
        self.assertEqual(str(stop_error.exception), EN['s.lockedStop'])
        with self.assertRaises(canvas_mod.CanvasError) as archive_error:
            canvas_mod.remove_canvas(self.tmp, '1')
        self.assertEqual(str(archive_error.exception), EN['s.lockedArchive'])
        self.assertTrue(entry.is_dir())
        self.assertTrue(self.meta(entry)['locked'])

        server.shutdown()
        server.server_close()
        self.servers.remove(server)
        records = canvas_mod.scan_canvases(self.tmp)
        self.assertEqual(records[0]['id'], '1')
        self.assertEqual(records[0]['status'], 'stopped')
        self.assertTrue(records[0]['locked'])
        with self.assertRaises(canvas_mod.CanvasError) as still:
            canvas_mod.stop_canvas(self.tmp, '1')
        self.assertEqual(str(still.exception), EN['s.lockedStop'])
        with self.assertRaises(canvas_mod.CanvasError):
            canvas_mod.set_canvas_lock(self.tmp, '1', True)
        with mock.patch.object(canvas_mod, 'launch_canvas', return_value=(entry, 4242)):
            started = canvas_mod.start_canvas(self.tmp, '1', bind='127.0.0.1', list_port=9)
        self.assertEqual(started['pid'], 4242)
        self.assertTrue(self.meta(entry)['locked'])

        stopped = self.cli('stop', '--canvas', '1')
        self.assertEqual(stopped.returncode, 3, stopped.stderr)
        self.assertEqual(json.loads(stopped.stderr)['error'], EN['s.lockedStop'])
        removed = self.cli('remove', '--canvas', '1', '--yes')
        self.assertEqual(removed.returncode, 3, removed.stderr)
        self.assertEqual(json.loads(removed.stderr)['error'], EN['s.lockedArchive'])
        self.assertTrue(entry.is_dir())

        unlocked = canvas_mod.set_canvas_lock(self.tmp, '1', False)
        self.assertFalse(unlocked['locked'])
        self.assertIsNone(unlocked['locked_at'])
        self.assertIs(self.meta(entry)['locked'], False)
        self.assertIsNone(self.meta(entry)['locked_at'])
        listed = canvas_mod.scan_canvases(self.tmp)
        self.assertFalse(listed[0]['locked'])
        self.assertEqual(canvas_mod.stop_canvas(self.tmp, '1')['already_stopped'], True)
        self.assertTrue(canvas_mod.remove_canvas(self.tmp, '1')['removed'])
        self.assertFalse(entry.exists())

    def test_unresponsive_lock_is_kept_and_blocks_stop_and_archive(self):
        port, server = self.listen('6')
        entry = self.publish('6', port, name='Stuck', created_at='2026-02-01T00:00:00+00:00')
        newer = self.publish('7', free_port(), name='Newer', created_at='2026-03-01T00:00:00+00:00')
        canvas_mod.set_canvas_lock(self.tmp, '6', True)
        server.mode = 'bad'
        records = canvas_mod.scan_canvases(self.tmp)
        self.assertEqual([item['id'] for item in records], ['6', '7'])
        self.assertEqual(records[0]['status'], 'unresponsive')
        self.assertTrue(records[0]['locked'])
        with self.assertRaises(canvas_mod.CanvasError) as stop_error:
            canvas_mod.stop_canvas(self.tmp, '6')
        self.assertEqual(str(stop_error.exception), EN['s.lockedStop'])
        with self.assertRaises(canvas_mod.CanvasError) as archive_error:
            canvas_mod.remove_canvas(self.tmp, '6')
        self.assertEqual(str(archive_error.exception), EN['s.lockedArchive'])
        with self.assertRaises(canvas_mod.CanvasError):
            canvas_mod.set_canvas_lock(self.tmp, '6', True)
        canvas_mod.set_canvas_lock(self.tmp, '6', False)
        again = canvas_mod.scan_canvases(self.tmp)
        self.assertEqual([item['id'] for item in again], ['7', '6'])
        self.assertFalse(next(item for item in again if item['id'] == '6')['locked'])
        self.assertTrue(newer.is_dir())
        self.assertTrue(entry.is_dir())

    def test_rename_keeps_locked_and_locked_at(self):
        entry = self.publish('1', free_port(), name='Old', locked=True, locked_at='2026-06-01T00:00:01+00:00')
        project_before = json.loads((entry / 'project.json').read_text(encoding='utf-8'))
        result = canvas_mod.rename_canvas(self.tmp, '1', '  New  ')
        self.assertEqual(result['name'], 'New')
        stored = self.meta(entry)
        self.assertEqual(stored['name'], 'New')
        self.assertIs(stored['locked'], True)
        self.assertEqual(stored['locked_at'], '2026-06-01T00:00:01+00:00')
        self.assertEqual(stored['created_at'], '2026-01-01T00:00:00+00:00')
        project = json.loads((entry / 'project.json').read_text(encoding='utf-8'))
        self.assertEqual(project['name'], 'New')
        self.assertNotIn('locked', project)
        self.assertNotIn('locked_at', project)
        self.assertEqual(project['id'], project_before['id'])
        self.assertEqual(project['revision'], project_before['revision'])

    def test_lock_state_moves_with_the_directory(self):
        port = free_port()
        entry = self.publish('8', port, name='Moved', locked=True, locked_at='2026-04-01T00:00:00+00:00',
                             created_at='2020-01-01T00:00:00+00:00')
        later = self.publish('9', free_port(), name='Later', created_at='2026-05-01T00:00:00+00:00')
        trash = self.tmp / 'trash' / ('20260601-120000-%d-8' % port)
        trash.parent.mkdir(exist_ok=True)
        os.rename(entry, trash)
        archived = canvas_mod.scan_archived(self.tmp)
        self.assertEqual(archived[0]['id'], '8')
        self.assertTrue(archived[0]['locked'])
        self.assertEqual(archived[0]['locked_at'], '2026-04-01T00:00:00+00:00')
        restored = canvas_mod.restore_canvas(self.tmp, '8', bind='127.0.0.1')
        self.assertFalse(restored['port_changed'])
        live = canvas_mod.scan_canvases(self.tmp)
        self.assertEqual([item['id'] for item in live], ['8', '9'])
        self.assertEqual(live[0]['status'], 'stopped')
        self.assertTrue(live[0]['locked'])
        self.assertTrue(later.is_dir())
        with self.assertRaises(canvas_mod.CanvasError):
            canvas_mod.set_canvas_lock(self.tmp, '8', True)
        canvas_mod.set_canvas_lock(self.tmp, '8', False)
        self.assertEqual([item['id'] for item in canvas_mod.scan_canvases(self.tmp)], ['9', '8'])


class LockHttpTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix='uic-lock-http-'))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        canvas_mod.ensure_runtime(self.tmp)
        self.ctx = {
            'runtime': self.tmp, 'version': 'test', 'port': 0, 'started_at': 'now',
            'bind': '127.0.0.1', 'cache': canvas_mod.ScanCache(self.tmp),
        }
        self.server = ThreadingHTTPServer(('127.0.0.1', 0), partial(canvas_mod.ListHandler, ctx=self.ctx))
        self.ctx['port'] = self.server.server_address[1]
        self.addCleanup(self.server.shutdown)
        self.addCleanup(self.server.server_close)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.health = []

    def tearDown(self):
        for server in self.health:
            server.shutdown()
            server.server_close()

    def request(self, method, path, body=None):
        conn = http.client.HTTPConnection('127.0.0.1', self.ctx['port'], timeout=10)
        try:
            data = None if body is None else json.dumps(body).encode('utf-8')
            headers = {}
            if data is not None:
                headers['Content-Type'] = 'application/json'
            conn.request(method, path, body=data, headers=headers)
            response = conn.getresponse()
            raw = response.read()
            return response.status, json.loads(raw.decode('utf-8'))
        finally:
            conn.close()

    def publish(self, cid, port, name, created_at):
        entry = self.tmp / 'canvases' / ('%d-%s' % (port, cid))
        entry.mkdir(parents=True)
        (entry / 'canvas.json').write_text(json.dumps({
            'schema': 1, 'id': cid, 'id_scheme': 'number', 'name': name, 'created_at': created_at,
        }) + '\n', encoding='utf-8')
        (entry / 'project.json').write_text(json.dumps({
            'id': 'p-' + cid, 'name': name, 'revision': 'v1',
            'frames': [{'id': 'home', 'title': 'Home', 'width': 390, 'height': 844, 'path': 'frames/home.html'}],
        }) + '\n', encoding='utf-8')
        return entry

    def listen(self, cid):
        port = free_port()
        server = ThreadingHTTPServer(('127.0.0.1', port), _HealthHandler)
        server.cid = cid
        server.mode = 'running'
        self.health.append(server)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        return port, server

    def test_list_api_sorts_locks_and_refuses_stop_and_archive(self):
        older = free_port()
        self.publish('1', older, 'Older', '2026-05-01T00:00:00+00:00')
        port, server = self.listen('2')
        entry = self.publish('2', port, 'Live', '2026-01-01T00:00:00+00:00')
        self.ctx['cache'].invalidate()

        status, denied = self.request('POST', '/api/canvases/1/lock')
        self.assertEqual(status, 409)
        self.assertEqual(denied['error'], EN['s.lockNotRunning'])

        status, locked = self.request('POST', '/api/canvases/2/lock')
        self.assertEqual(status, 200, locked)
        self.assertTrue(locked['locked'])
        self.assertTrue(locked['locked_at'])
        stamp = locked['locked_at']
        status, again = self.request('POST', '/api/canvases/2/lock')
        self.assertEqual(status, 200, again)
        self.assertEqual(again['locked_at'], stamp)

        status, listed = self.request('GET', '/api/canvases')
        self.assertEqual(status, 200)
        self.assertEqual([item['id'] for item in listed['canvases']], ['2', '1'])
        self.assertTrue(listed['canvases'][0]['locked'])
        self.assertFalse(listed['canvases'][1]['locked'])
        self.assertNotIn('locked_at', listed['canvases'][0])

        status, stopped = self.request('POST', '/api/canvases/2/stop')
        self.assertEqual(status, 409)
        self.assertEqual(stopped['error'], EN['s.lockedStop'])
        status, archived = self.request('DELETE', '/api/canvases/2')
        self.assertEqual(status, 409)
        self.assertEqual(archived['error'], EN['s.lockedArchive'])
        self.assertTrue(entry.is_dir())
        self.assertTrue(json.loads((entry / 'canvas.json').read_text(encoding='utf-8'))['locked'])

        server.mode = 'bad'
        self.ctx['cache'].invalidate()
        status, listed = self.request('GET', '/api/canvases')
        row = listed['canvases'][0]
        self.assertEqual(row['id'], '2')
        self.assertEqual(row['status'], 'unresponsive')
        self.assertTrue(row['locked'])
        status, relock = self.request('POST', '/api/canvases/2/lock')
        self.assertEqual(status, 409)
        self.assertEqual(relock['error'], EN['s.lockNotRunning'])

        renamed = self.request('POST', '/api/canvases/2/rename', {'name': 'Renamed'})
        self.assertEqual(renamed[0], 200, renamed[1])
        stored = json.loads((entry / 'canvas.json').read_text(encoding='utf-8'))
        self.assertEqual(stored['name'], 'Renamed')
        self.assertTrue(stored['locked'])
        self.assertEqual(stored['locked_at'], stamp)
        project = json.loads((entry / 'project.json').read_text(encoding='utf-8'))
        self.assertEqual(project['name'], 'Renamed')
        self.assertNotIn('locked', project)

        status, unlocked = self.request('POST', '/api/canvases/2/unlock')
        self.assertEqual(status, 200, unlocked)
        self.assertFalse(unlocked['locked'])
        self.assertIsNone(unlocked['locked_at'])
        self.ctx['cache'].invalidate()
        status, listed = self.request('GET', '/api/canvases')
        self.assertEqual([item['id'] for item in listed['canvases']], ['1', '2'])
        self.assertFalse(listed['canvases'][1]['locked'])


if __name__ == '__main__':
    unittest.main(verbosity=2)
