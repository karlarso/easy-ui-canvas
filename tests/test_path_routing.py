#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Single-port path routing: /c/<id>/, legacy directories, restore, lock/archive, fillFrame rewrite.
Run: python3 tests/test_path_routing.py"""
import concurrent.futures
import http.client
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = str(ROOT / 'scripts' / 'canvas.py')
os.environ.setdefault('UI_CANVAS_LANG', 'en')
sys.path.insert(0, str(ROOT / 'scripts'))
sys.path.insert(0, str(ROOT / 'tests'))
import canvas as canvas_mod  # noqa: E402
import test_server  # noqa: E402


def request(url, method='GET', body=None, headers=None, redirect=True):
    conn_headers = dict(headers or {})
    parsed = urlparse(url)
    conn = http.client.HTTPConnection(parsed.hostname, parsed.port, timeout=10)
    try:
        data = None if body is None else json.dumps(body).encode()
        if data is not None:
            conn_headers.setdefault('Content-Type', 'application/json')
        conn.request(method, parsed.path + (('?' + parsed.query) if parsed.query else ''), body=data, headers=conn_headers)
        response = conn.getresponse()
        raw = response.read()
        return response.status, raw.decode('utf-8', 'replace'), dict(response.getheaders())
    finally:
        conn.close()


class PathRoutingTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix='uic-path-')
        cls.port = test_server.free_block(1)
        cls.env = dict(os.environ, UI_CANVAS_RUNTIME=cls.tmp, UI_CANVAS_LIST_PORT=str(cls.port),
                       UI_CANVAS_LANG='en', UI_CANVAS_DISABLE_UPDATE_CHECK='1', LC_ALL='C', LANG='C')
        cls.env.pop('UI_CANVAS_BIND', None)
        cls.cli('ensure-list')
        cls.created = json.loads(cls.cli('new', '--name', 'Path canvas'))
        cls.base = 'http://127.0.0.1:%d' % cls.port

    @classmethod
    def tearDownClass(cls):
        try:
            health = json.loads(request(cls.base + '/healthz')[1])
            os.kill(health['pid'], 15)
        except Exception:
            pass
        shutil.rmtree(cls.tmp, ignore_errors=True)

    @classmethod
    def cli(cls, *args):
        result = subprocess.run([sys.executable, SCRIPT, *args], env=cls.env, capture_output=True, text=True, timeout=60)
        if result.returncode != 0:
            raise RuntimeError(result.stdout + result.stderr)
        return result.stdout

    def test_list_healthz_and_canvas_routes(self):
        status, body, _ = request(self.base + '/healthz')
        self.assertEqual(status, 200)
        health = json.loads(body)
        self.assertEqual(health['routing'], 'path')
        cid = self.created['id']
        self.assertEqual(self.created['url'], self.base + '/c/%s/' % cid)
        self.assertNotIn('port', self.created)
        status, _, headers = request(self.base + '/c/' + cid)
        self.assertEqual(status, 302)
        self.assertEqual(headers.get('Location'), '/c/%s/' % cid)
        status, page, _ = request(self.base + '/c/%s/' % cid)
        self.assertEqual(status, 200)
        self.assertIn('/tool/canvas.js', page)
        self.assertIn('/tool/preview.js', page)
        status, canvas_health, _ = request(self.base + '/c/%s/healthz' % cid)
        self.assertEqual(status, 200)
        payload = json.loads(canvas_health)
        self.assertEqual(payload['service'], 'ui-canvas')
        self.assertEqual(payload['id'], cid)
        self.assertEqual(payload['port'], self.port)
        self.assertEqual(payload['list_port'], self.port)
        self.assertEqual(request(self.base + '/c/%s/api/project' % cid)[0], 200)
        self.assertEqual(request(self.base + '/tool/canvas.js')[0], 200)
        self.assertEqual(request(self.base + '/tool/preview.js')[0], 200)
        self.assertEqual(request(self.base + '/tool/euc-ui.css')[0], 200)
        status, hosts, _ = request(self.base + '/api/preview-hosts')
        self.assertEqual(status, 200)
        self.assertIn('addresses', json.loads(hosts))
        self.assertEqual(request(self.base + '/c/%s/m/' % cid)[0], 200)
        self.assertEqual(request(self.base + '/c/%s/m/' % cid, 'POST', {})[0], 405)
        paths = [
            '/c/%s/project/frames/home.html' % cid,
            '/c/%s/project/frames/detail.html' % cid,
            '/c/%s/project/frames/settings.html' % cid,
            '/c/%s/api/comments?revision=v1' % cid,
            '/c/%s/api/project' % cid,
            '/c/%s/api/snapshots' % cid,
            '/tool/canvas.js',
            '/c/%s/healthz' % cid,
        ]
        with concurrent.futures.ThreadPoolExecutor(16) as pool:
            results = list(pool.map(lambda path: request(self.base + path)[0], paths * 3))
        self.assertEqual(results, [200] * len(results))

    def test_archived_canvas_is_read_only(self):
        created = json.loads(self.cli('new', '--name', 'Soon archived'))
        cid = created['id']
        self.cli('remove', '--canvas', cid, '--yes')
        self.assertEqual(request(self.base + '/c/%s/' % cid)[0], 200)
        status, body, _ = request(self.base + '/c/%s/api/project' % cid)
        self.assertEqual(status, 200)
        self.assertTrue(json.loads(body)['archived'])
        self.cli('restore', '--canvas', cid)
        self.assertEqual(request(self.base + '/c/%s/' % cid)[0], 200)
        self.assertFalse(json.loads(request(self.base + '/c/%s/api/project' % cid)[1])['archived'])

    def test_legacy_directory_and_duplicate_preference(self):
        runtime = Path(self.tmp)
        # Stored ids are a number or exactly 6 lowercase letters/digits.
        legacy = runtime / 'canvases' / '4123-legacy'
        if not legacy.exists():
            shutil.copytree(runtime / 'canvases' / self.created['id'], legacy)
            meta = json.loads((legacy / 'canvas.json').read_text())
            meta['id'] = 'legacy'
            meta.pop('id_scheme', None)
            (legacy / 'canvas.json').write_text(json.dumps(meta))
            project = json.loads((legacy / 'project.json').read_text())
            project['name'] = 'Legacy'
            (legacy / 'project.json').write_text(json.dumps(project))
        listed = {}
        deadline = time.time() + 4
        while time.time() < deadline:
            listed = {item['id']: item for item in json.loads(request(self.base + '/api/canvases')[1])['canvases']}
            if 'legacy' in listed:
                break
            time.sleep(0.2)
        self.assertIn('legacy', listed)
        self.assertEqual(listed['legacy']['dir'], '4123-legacy')
        self.assertEqual(request(self.base + '/c/legacy/')[0], 200)

        plain = runtime / 'canvases' / 'duplex'
        shutil.copytree(runtime / 'canvases' / self.created['id'], plain)
        for folder in (plain,):
            meta = json.loads((folder / 'canvas.json').read_text())
            meta['id'] = 'duplex'
            meta.pop('id_scheme', None)
            meta['name'] = 'Plain wins'
            (folder / 'canvas.json').write_text(json.dumps(meta))
        legacy_dup = runtime / 'canvases' / '4124-duplex'
        shutil.copytree(plain, legacy_dup)
        meta = json.loads((legacy_dup / 'canvas.json').read_text())
        meta['name'] = 'Legacy loses'
        (legacy_dup / 'canvas.json').write_text(json.dumps(meta))
        found = canvas_mod.find_canvas(runtime, 'duplex')
        self.assertEqual(found.name, 'duplex')
        listed = {item['id']: item for item in canvas_mod.scan_canvases(runtime)}
        self.assertEqual(listed['duplex']['name'], 'Plain wins')

    def test_restore_legacy_trash_to_plain_dir(self):
        runtime = Path(self.tmp)
        created = json.loads(self.cli('new', '--name', 'Restore me'))
        cid = created['id']
        src = runtime / 'canvases' / cid
        legacy = runtime / 'canvases' / ('4125-' + cid)
        os.rename(src, legacy)
        trash = runtime / 'trash' / ('20260101-000000-' + legacy.name)
        trash.parent.mkdir(parents=True, exist_ok=True)
        os.rename(legacy, trash)
        restored = canvas_mod.restore_canvas(runtime, cid)
        self.assertEqual(Path(restored['dir']).name, cid)
        self.assertTrue((runtime / 'canvases' / cid).is_dir())

    def test_lock_and_archive_without_start_stop(self):
        created = json.loads(self.cli('new', '--name', 'Lock me'))
        cid = created['id']
        locked = json.loads(self.cli('lock', '--canvas', cid))
        self.assertTrue(locked['locked'])
        refused = subprocess.run([sys.executable, SCRIPT, 'remove', '--canvas', cid, '--yes'],
                                 env=self.env, capture_output=True, text=True, timeout=30)
        self.assertNotEqual(refused.returncode, 0)
        self.cli('unlock', '--canvas', cid)
        removed = json.loads(self.cli('remove', '--canvas', cid, '--yes'))
        self.assertTrue(removed['removed'])

    def test_rename_uses_create_lock(self):
        created = json.loads(self.cli('new', '--name', 'Rename lock'))
        cid = created['id']
        status, body, _ = request(self.base + '/c/%s/api/rename' % cid, 'POST', {'name': 'Locked rename'},
                               {'Origin': self.base})
        self.assertEqual(status, 200, body)
        canvas = json.loads((Path(self.tmp) / 'canvases' / cid / 'canvas.json').read_text())
        project = json.loads((Path(self.tmp) / 'canvases' / cid / 'project.json').read_text())
        self.assertEqual(canvas['name'], 'Locked rename')
        self.assertEqual(project['name'], 'Locked rename')

    def test_fillframe_rewrites_legacy_project_urls(self):
        src = (ROOT / 'assets' / 'canvas.js').read_text(encoding='utf-8')
        self.assertIn('function rewriteProjectUrls', src)
        self.assertIn("rewriteProjectUrls(fragment,canvasBasePath(location.pathname))", src)
        node = shutil.which('node')
        if not node:
            self.skipTest('node not found')
        script = r'''
const src = require('fs').readFileSync(process.argv[1], 'utf8');
const start = src.indexOf('function canvasBasePath');
const end = src.indexOf('function flowFrameUrl');
const api = new Function(src.slice(start, end) + ';return {canvasBasePath,rewriteProjectUrls}')();
if (api.canvasBasePath('/c/60/') !== '/c/60') throw new Error('base');
if (api.canvasBasePath('/') !== '') throw new Error('root');
const html = '<img src="/project/media/a.png"><a href="/project/media/b.png">';
const out = api.rewriteProjectUrls(html, '/c/60');
if (!out.includes('src="/c/60/project/media/a.png"')) throw new Error(out);
if (!out.includes('href="/c/60/project/media/b.png"')) throw new Error(out);
if (api.rewriteProjectUrls(html, '') !== html) throw new Error('noop');
'''
        result = subprocess.run([node, '-e', script, str(ROOT / 'assets' / 'canvas.js')],
                                capture_output=True, text=True, timeout=20)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


if __name__ == '__main__':
    unittest.main(verbosity=2)
