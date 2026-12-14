#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Archived canvases are the directories remove moved into trash/.

They stay out of the live list. list --archived and GET /api/canvases?archived=1
show them. restore moves that same directory back under canvases/ (frames, snapshot
and project bytes unchanged). A taken port is replaced. A sibling canvas is left
as it was. Run: python3 tests/test_archive.py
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
from http.server import ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = str(ROOT / 'scripts' / 'canvas.py')
os.environ.setdefault('UI_CANVAS_LANG', 'en')
sys.path.insert(0, str(ROOT / 'scripts'))
import canvas as canvas_mod  # noqa: E402

canvas_mod.ListHandler.log_message = lambda self, *args: None

LIVE_KEYS = {
    'id', 'display_id', 'name', 'port', 'status', 'status_note', 'dir',
    'created_at', 'project_path', 'metadata_missing', 'locked',
}


def free_port():
    """An ephemeral loopback port. Closed before return so a stopped canvas can keep the name."""
    sock = socket.socket()
    sock.bind(('127.0.0.1', 0))
    port = sock.getsockname()[1]
    sock.close()
    return port


def tree_bytes(root):
    """Regular files that must survive archive and restore. Logs are not part of the design."""
    found = {}
    for rel in ('project.json', 'canvas.json'):
        path = root / rel
        if path.is_file() and not path.is_symlink():
            found[rel] = path.read_bytes()
    for folder in ('frames', 'snapshots', 'runtime'):
        base = root / folder
        if not base.is_dir():
            continue
        for path in base.rglob('*'):
            if path.is_file() and not path.is_symlink():
                found[path.relative_to(root).as_posix()] = path.read_bytes()
    return found


class ArchiveRestoreTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix='uic-archive-'))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        canvas_mod.ensure_runtime(self.tmp)

    def publish(self, cid, port, name='Kept', scheme='number', created_at='2026-03-01T00:00:00+00:00', marker='frame-body'):
        entry = self.tmp / 'canvases' / ('%s-%s' % (port, cid))
        entry.mkdir(parents=True)
        meta = {'schema': 1, 'id': cid, 'name': name, 'created_at': created_at}
        if scheme:
            meta['id_scheme'] = scheme
        (entry / 'canvas.json').write_text(json.dumps(meta), encoding='utf-8')
        project = {
            'id': 'project-' + cid, 'name': name, 'revision': 'v3',
            'frames': [{'id': 'home', 'title': 'Home', 'width': 390, 'height': 844, 'path': 'frames/home.html'}],
        }
        (entry / 'project.json').write_text(json.dumps(project), encoding='utf-8')
        frame = entry / 'frames' / 'home.html'
        frame.parent.mkdir()
        frame.write_text(marker, encoding='utf-8')
        snap = entry / 'snapshots' / 'v1'
        snap.mkdir(parents=True)
        (snap / 'project.json').write_text(json.dumps({'id': 'project-' + cid, 'revision': 'v1', 'name': name}), encoding='utf-8')
        (snap / 'frames').mkdir()
        (snap / 'frames' / 'home.html').write_text('snap-' + marker, encoding='utf-8')
        (entry / 'runtime').mkdir()
        (entry / 'runtime' / 'feedback.sqlite3').write_bytes(b'comments-stay')
        return entry

    def test_archive_hides_from_live_list_and_restore_keeps_bytes(self):
        runtime = self.tmp
        kept_port = free_port()
        old_port = free_port()
        kept = self.publish('1', kept_port, name='Kept', marker='kept-frame')
        kept_before = tree_bytes(kept)
        kept_inode = (kept / 'frames' / 'home.html').stat().st_ino
        archived = self.publish('2', old_port, name='Old', marker='old-frame')
        before = tree_bytes(archived)
        inode = (archived / 'frames' / 'home.html').stat().st_ino
        snap_inode = (archived / 'snapshots' / 'v1' / 'project.json').stat().st_ino

        removed = canvas_mod.remove_canvas(runtime, '#2')
        self.assertTrue(removed['removed'])
        self.assertFalse(archived.exists())
        trash = Path(removed['trash'])
        self.assertTrue(trash.is_dir())
        self.assertEqual(tree_bytes(trash), before)
        self.assertEqual((trash / 'frames' / 'home.html').stat().st_ino, inode)

        live = canvas_mod.scan_canvases(runtime)
        self.assertEqual([item['id'] for item in live], ['1'])
        self.assertNotIn('archived', live[0])
        self.assertEqual(tree_bytes(kept), kept_before)
        self.assertEqual((kept / 'frames' / 'home.html').stat().st_ino, kept_inode)

        listed = canvas_mod.scan_archived(runtime)
        self.assertEqual([item['id'] for item in listed], ['2'])
        self.assertEqual(listed[0]['status'], 'archived')
        self.assertEqual(listed[0]['name'], 'Old')
        self.assertEqual(listed[0]['display_id'], '#2')
        self.assertEqual(listed[0]['port'], old_port)
        self.assertEqual(listed[0]['dir'], '%d-2' % old_port)
        self.assertEqual(listed[0]['trash'], trash.name)
        self.assertTrue(listed[0]['archived_at'])

        restored = canvas_mod.restore_canvas(runtime, '2', bind='127.0.0.1')
        self.assertTrue(restored['restored'])
        self.assertFalse(restored['port_changed'])
        self.assertEqual(restored['port'], old_port)
        self.assertEqual(restored['trash'], trash.name)
        dest = Path(restored['dir'])
        self.assertEqual(dest, runtime / 'canvases' / ('%d-2' % old_port))
        self.assertFalse(trash.exists())
        self.assertEqual(tree_bytes(dest), before)
        self.assertEqual((dest / 'frames' / 'home.html').stat().st_ino, inode)
        self.assertEqual((dest / 'snapshots' / 'v1' / 'project.json').stat().st_ino, snap_inode)
        self.assertEqual((dest / 'runtime' / 'feedback.sqlite3').read_bytes(), b'comments-stay')

        live = canvas_mod.scan_canvases(runtime)
        self.assertEqual(sorted(item['id'] for item in live), ['1', '2'])
        brought = next(item for item in live if item['id'] == '2')
        self.assertEqual(brought['name'], 'Old')
        self.assertEqual(brought['status'], 'stopped')
        self.assertNotIn('archived', brought)
        self.assertEqual(canvas_mod.scan_archived(runtime), [])
        self.assertEqual(tree_bytes(kept), kept_before)

    def test_restore_picks_a_new_port_when_the_old_one_is_taken(self):
        runtime = self.tmp
        port = free_port()
        entry = self.publish('4', port, name='Moved', marker='moved-frame')
        before = tree_bytes(entry)
        removed = canvas_mod.remove_canvas(runtime, '4')
        occupant = self.publish('7', port, name='Occupant', marker='occupant-frame')
        restored = canvas_mod.restore_canvas(runtime, '#4', bind='127.0.0.1')
        self.assertTrue(restored['port_changed'])
        self.assertNotEqual(restored['port'], port)
        dest = Path(restored['dir'])
        self.assertEqual(dest.name, '%d-4' % restored['port'])
        self.assertEqual(tree_bytes(dest), before)
        self.assertEqual(tree_bytes(occupant)['frames/home.html'], b'occupant-frame')
        self.assertFalse(Path(removed['trash']).exists())
        self.assertEqual(canvas_mod.scan_archived(runtime), [])
        live_ids = {item['id'] for item in canvas_mod.scan_canvases(runtime)}
        self.assertEqual(live_ids, {'4', '7'})

    def test_ambiguous_trash_and_live_id_are_refused(self):
        runtime = self.tmp
        entry = self.publish('5', free_port(), name='Twice')
        removed = canvas_mod.remove_canvas(runtime, '5')
        trash = Path(removed['trash'])
        copy_name = '20270101-000000-' + entry.name
        shutil.copytree(trash, runtime / 'trash' / copy_name)
        listed = canvas_mod.scan_archived(runtime)
        self.assertEqual([item['trash'] for item in listed], [copy_name, trash.name])
        with self.assertRaises(canvas_mod.CanvasError) as ambiguous:
            canvas_mod.restore_canvas(runtime, '5', bind='127.0.0.1')
        self.assertEqual(ambiguous.exception.status, 409)
        self.assertTrue(trash.is_dir())
        self.assertTrue((runtime / 'trash' / copy_name).is_dir())

        restored = canvas_mod.restore_canvas(runtime, '5', trash_name=copy_name, bind='127.0.0.1')
        self.assertEqual(restored['trash'], copy_name)
        self.assertTrue(trash.is_dir())
        with self.assertRaises(canvas_mod.CanvasError) as exists:
            canvas_mod.restore_canvas(runtime, '5', trash_name=trash.name, bind='127.0.0.1')
        self.assertEqual(exists.exception.status, 409)
        self.assertTrue(trash.is_dir())
        self.assertTrue((runtime / 'canvases' / restored['dir'].split('/')[-1]).is_dir())

    def test_non_canvas_trash_is_not_listed(self):
        runtime = self.tmp
        (runtime / 'trash' / '20260101-000000-com.easy-ui-canvas.list.plist').write_text('plist', encoding='utf-8')
        empty = runtime / 'trash' / '20260101-000000-4100-9'
        empty.mkdir()
        link_target = self.publish('6', free_port(), name='Linked')
        os.symlink(link_target, runtime / 'trash' / '20260101-000000-4400-8')
        self.assertEqual(canvas_mod.scan_archived(runtime), [])
        with self.assertRaises(canvas_mod.CanvasError) as missing:
            canvas_mod.restore_canvas(runtime, '8', bind='127.0.0.1')
        self.assertEqual(missing.exception.status, 404)
        with self.assertRaises(canvas_mod.CanvasError) as bad:
            canvas_mod.restore_canvas(runtime, '6', trash_name='../canvases', bind='127.0.0.1')
        self.assertEqual(bad.exception.status, 400)
        self.assertTrue(link_target.is_dir())

    def test_legacy_id_restores(self):
        runtime = self.tmp
        port = free_port()
        self.publish('abc123', port, name='Legacy', scheme=None, marker='legacy-frame')
        canvas_mod.remove_canvas(runtime, 'abc123')
        listed = canvas_mod.scan_archived(runtime)
        self.assertEqual(listed[0]['display_id'], 'abc123')
        restored = canvas_mod.restore_canvas(runtime, 'abc123', bind='127.0.0.1')
        self.assertEqual(restored['id'], 'abc123')
        self.assertEqual(restored['display_id'], 'abc123')
        self.assertFalse(restored['port_changed'])
        self.assertEqual(canvas_mod.find_canvas(runtime, 'abc123').name, '%d-abc123' % port)

    def test_cli_list_and_restore(self):
        runtime = self.tmp
        self.publish('3', free_port(), name='Cli', marker='cli-frame')
        env = dict(os.environ, UI_CANVAS_LANG='en', UI_CANVAS_RUNTIME=str(runtime))

        def cli(*args):
            result = subprocess.run([sys.executable, SCRIPT, *args, '--runtime-dir', str(runtime)],
                                    env=env, capture_output=True, text=True, timeout=60)
            self.assertEqual(result.returncode, 0, result.stderr)
            return json.loads(result.stdout)

        self.assertEqual(cli('remove', '--canvas', '3', '--yes')['removed'], True)
        live = cli('list')
        self.assertNotIn('archived', live)
        self.assertEqual(live['canvases'], [])
        services = cli('services')
        self.assertNotIn('archived', services)
        self.assertEqual(services['canvases'], [])
        archived = cli('list', '--archived')
        self.assertTrue(archived['archived'])
        self.assertEqual(archived['canvases'][0]['id'], '3')
        self.assertEqual(archived['canvases'][0]['name'], 'Cli')
        restored = cli('restore', '--canvas', '#3')
        self.assertTrue(restored['restored'])
        self.assertFalse(restored['port_changed'])
        again = cli('list')
        self.assertEqual(again['canvases'][0]['id'], '3')
        self.assertEqual(again['canvases'][0]['status'], 'stopped')
        self.assertNotIn('archived', again['canvases'][0])
        self.assertEqual(cli('list', '--archived')['canvases'], [])


class ArchiveHttpTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix='uic-archive-http-'))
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

    def request(self, method, path, body=None, headers=None):
        conn = http.client.HTTPConnection('127.0.0.1', self.ctx['port'], timeout=10)
        try:
            data = None if body is None else json.dumps(body).encode('utf-8')
            sent = dict(headers or {})
            if data is not None:
                sent.setdefault('Content-Type', 'application/json')
            conn.request(method, path, body=data, headers=sent)
            response = conn.getresponse()
            raw = response.read()
            return response.status, json.loads(raw.decode('utf-8'))
        finally:
            conn.close()

    def publish(self, cid, port, name):
        entry = self.tmp / 'canvases' / ('%d-%s' % (port, cid))
        entry.mkdir(parents=True)
        (entry / 'canvas.json').write_text(json.dumps({
            'schema': 1, 'id': cid, 'id_scheme': 'number', 'name': name,
            'created_at': '2026-04-01T00:00:00+00:00',
        }), encoding='utf-8')
        (entry / 'project.json').write_text(json.dumps({
            'id': 'p-' + cid, 'name': name, 'revision': 'v1',
            'frames': [{'id': 'home', 'title': 'Home', 'width': 390, 'height': 844, 'path': 'frames/home.html'}],
        }), encoding='utf-8')
        (entry / 'frames').mkdir()
        (entry / 'frames' / 'home.html').write_text('http-' + cid, encoding='utf-8')
        (entry / 'snapshots' / 'v1').mkdir(parents=True)
        (entry / 'snapshots' / 'v1' / 'project.json').write_text('{"revision":"v1"}', encoding='utf-8')
        return entry

    def test_http_list_restore_leaves_the_live_list_shape(self):
        self.live_port = free_port()
        self.old_port = free_port()
        self.publish('1', self.live_port, 'Live')
        old = self.publish('2', self.old_port, 'Gone')
        before = (old / 'frames' / 'home.html').read_bytes()
        canvas_mod.remove_canvas(self.tmp, '2')
        self.ctx['cache'].invalidate()

        status, live = self.request('GET', '/api/canvases')
        self.assertEqual(status, 200)
        self.assertNotIn('archived', live)
        self.assertEqual([item['id'] for item in live['canvases']], ['1'])
        self.assertEqual(set(live['canvases'][0]), LIVE_KEYS)
        self.assertEqual(live['canvases'][0]['name'], 'Live')
        self.assertEqual(live['canvases'][0]['status'], 'stopped')

        status, archived = self.request('GET', '/api/canvases?archived=1')
        self.assertEqual(status, 200)
        self.assertTrue(archived['archived'])
        self.assertEqual([item['id'] for item in archived['canvases']], ['2'])
        item = archived['canvases'][0]
        self.assertEqual(item['status'], 'archived')
        self.assertTrue(item['archived'])
        self.assertEqual(item['name'], 'Gone')
        self.assertEqual(item['dir'], '%d-2' % self.old_port)
        self.assertNotIn('1', [row['id'] for row in archived['canvases']])

        status, detail = self.request('GET', '/api/canvases/2?archived=1&trash=' + item['trash'])
        self.assertEqual(status, 200)
        self.assertEqual(detail['stats']['snapshots'], 1)
        self.assertEqual(detail['trash'], item['trash'])

        status, missing = self.request('GET', '/api/canvases/2')
        self.assertEqual(status, 404)

        status, denied = self.request('POST', '/api/canvases/2/restore', {'trash': item['trash']},
                                      {'Origin': 'http://evil.example'})
        self.assertEqual(status, 403)
        self.assertTrue(denied.get('error'))

        status, restored = self.request('POST', '/api/canvases/2/restore', {'trash': item['trash']})
        self.assertEqual(status, 200, restored)
        self.assertTrue(restored['restored'])
        self.assertFalse(restored['port_changed'])
        self.assertEqual(restored['port'], self.old_port)
        dest = Path(restored['dir'])
        self.assertEqual((dest / 'frames' / 'home.html').read_bytes(), before)
        self.assertEqual((dest / 'snapshots' / 'v1' / 'project.json').read_text(encoding='utf-8'), '{"revision":"v1"}')

        status, live = self.request('GET', '/api/canvases')
        self.assertEqual(status, 200)
        self.assertNotIn('archived', live)
        self.assertEqual(sorted(item['id'] for item in live['canvases']), ['1', '2'])
        self.assertEqual(next(item for item in live['canvases'] if item['id'] == '1')['name'], 'Live')
        brought = next(item for item in live['canvases'] if item['id'] == '2')
        self.assertEqual(set(brought), LIVE_KEYS)
        self.assertEqual(brought['status'], 'stopped')
        self.assertEqual(brought['name'], 'Gone')

        status, archived = self.request('GET', '/api/canvases?archived=true')
        self.assertEqual(archived['canvases'], [])


if __name__ == '__main__':
    unittest.main(verbosity=2)
