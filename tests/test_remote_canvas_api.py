#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Remote canvas HTTP API on the list service: Bearer writes, open reads, path allowlist.
Run: python3 tests/test_remote_canvas_api.py"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = str(ROOT / 'scripts' / 'canvas.py')
sys.path.insert(0, str(ROOT / 'scripts'))
sys.path.insert(0, str(ROOT / 'tests'))
import canvas as canvas_mod  # noqa: E402
import test_server  # noqa: E402

TOKEN = 'remote-canvas-token'
PIXEL_PNG = (
    b'\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01'
    b'\x08\x02\x00\x00\x00\x90wS\xde\x00\x00\x00\x0cIDATx\x9cc\xf8\xcf\xc0'
    b'\x00\x00\x00\x03\x00\x01\x18\xdd\x8d\xb4\x00\x00\x00\x00IEND\xaeB`\x82'
)


def http_json(url):
    with urllib.request.urlopen(url, timeout=10) as response:
        return json.loads(response.read().decode('utf-8'))


def request(url, method='GET', body=None, headers=None, raw=False):
    payload = body
    hdrs = dict(headers or {})
    if isinstance(body, (dict, list)):
        payload = json.dumps(body).encode('utf-8')
        hdrs.setdefault('Content-Type', 'application/json')
    elif isinstance(body, str):
        payload = body.encode('utf-8')
    req = urllib.request.Request(url, data=payload, method=method, headers=hdrs)
    try:
        with urllib.request.urlopen(req, timeout=15) as response:
            data = response.read()
            if raw:
                return response.status, data, dict(response.headers)
            text = data.decode('utf-8', 'replace')
            try:
                return response.status, json.loads(text)
            except ValueError:
                return response.status, text
    except urllib.error.HTTPError as error:
        data = error.read()
        if raw:
            return error.code, data, dict(error.headers)
        text = data.decode('utf-8', 'replace')
        try:
            return error.code, json.loads(text)
        except ValueError:
            return error.code, text


class RelpathTest(unittest.TestCase):
    def test_allowlist_and_rejects(self):
        self.assertEqual(canvas_mod.normalize_remote_relpath('project.json'), 'project.json')
        self.assertEqual(canvas_mod.normalize_remote_relpath('DESIGN.md'), 'DESIGN.md')
        self.assertEqual(canvas_mod.normalize_remote_relpath('frames/home.html'), 'frames/home.html')
        self.assertEqual(canvas_mod.normalize_remote_relpath('media/pixel.png'), 'media/pixel.png')
        for bad, status in (
            ('../project.json', 400),
            ('/project.json', 400),
            ('frames/../canvas.json', 400),
            ('frames\\home.html', 400),
            ('frames/\x00home.html', 400),
            ('frames/.hidden', 400),
            ('canvas.json', 403),
            ('comments.json', 403),
            ('snapshots/v1/project.json', 403),
            ('.env', 400),
        ):
            with self.assertRaises(canvas_mod.CanvasError) as caught:
                canvas_mod.normalize_remote_relpath(bad)
            self.assertEqual(caught.exception.status, status, bad)


class ListFixture:
    def start(self, extra_env):
        self.tmp = tempfile.mkdtemp(prefix='uic-remote-api-')
        self.port = test_server.free_block(2)
        self.env = dict(os.environ, UI_CANVAS_RUNTIME=self.tmp, UI_CANVAS_LIST_PORT=str(self.port),
                        UI_CANVAS_LANG='en', LC_ALL='C', LANG='C',
                        UI_CANVAS_DISABLE_UPDATE_CHECK='1',
                        UI_CANVAS_ENV_FILE=str(Path(self.tmp) / 'missing.env'))
        self.env.pop('UI_CANVAS_BIND', None)
        self.env.pop('UI_CANVAS_TOKEN', None)
        self.env.update(extra_env)
        result = subprocess.run([sys.executable, SCRIPT, 'ensure-list'], env=self.env,
                                capture_output=True, text=True, timeout=60)
        if result.returncode != 0:
            raise RuntimeError(result.stdout + result.stderr)
        self.base = 'http://127.0.0.1:%d' % self.port
        return self

    def stop(self):
        try:
            health = http_json(self.base + '/healthz')
            os.kill(health['pid'], 15)
        except Exception:
            pass
        shutil.rmtree(self.tmp, ignore_errors=True)

    def bearer(self, token=TOKEN):
        return {'Authorization': 'Bearer ' + token}

    def origin(self):
        return {'Origin': self.base, 'Content-Type': 'application/json'}


class AuthGateTest(unittest.TestCase):
    def test_writes_are_403_without_token_configured(self):
        fixture = ListFixture().start({})
        self.addCleanup(fixture.stop)
        status, body = request(fixture.base + '/api/canvases', 'POST', {'name': 'Nope'})
        self.assertEqual(status, 403, body)
        self.assertEqual(body['error'], 'Remote write is disabled because no token is configured')
        created = json.loads(subprocess.run(
            [sys.executable, SCRIPT, 'new', '--name', 'Gate canvas'],
            env=fixture.env, capture_output=True, text=True, timeout=60, check=True).stdout)
        cid = created['id']
        status, body = request(fixture.base + '/api/canvases/%s/files/DESIGN.md' % cid, 'PUT',
                               '# notes\n', fixture.bearer())
        self.assertEqual(status, 403, body)
        status, body = request(fixture.base + '/api/canvases/%s/files' % cid)
        self.assertEqual(status, 200, body)
        self.assertTrue(any(item['path'] == 'project.json' for item in body['files']))

    def test_writes_are_401_on_missing_or_wrong_bearer(self):
        fixture = ListFixture().start({'UI_CANVAS_TOKEN': TOKEN})
        self.addCleanup(fixture.stop)
        for headers in ({}, {'Authorization': 'Bearer wrong-token'}, {'Authorization': TOKEN}):
            status, body = request(fixture.base + '/api/canvases', 'POST', {'name': 'Nope'}, headers)
            self.assertEqual(status, 401, (headers, body))
            self.assertEqual(body['error'], 'Remote write requires a valid Bearer token')
            dumped = json.dumps(body)
            self.assertNotIn(TOKEN, dumped)
            self.assertNotIn('wrong-token', dumped)

    def test_valid_bearer_creates_without_origin(self):
        fixture = ListFixture().start({'UI_CANVAS_TOKEN': TOKEN})
        self.addCleanup(fixture.stop)
        status, body = request(fixture.base + '/api/canvases', 'POST', {'name': 'Remote canvas'},
                               fixture.bearer())
        self.assertEqual(status, 201, body)
        self.assertEqual(body['name'], 'Remote canvas')
        self.assertIn('id', body)
        self.assertIn('display_id', body)
        self.assertIn('path', body)
        listing = http_json(fixture.base + '/api/canvases')
        self.assertIn(body['id'], [item['id'] for item in listing['canvases']])


class RemoteCanvasFlowTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.fx = ListFixture().start({'UI_CANVAS_TOKEN': TOKEN})
        status, created = request(cls.fx.base + '/api/canvases', 'POST', {'name': 'Flow canvas'},
                                  cls.fx.bearer())
        if status != 201:
            cls.fx.stop()
            raise RuntimeError('create failed: %s %s' % (status, created))
        cls.created = created
        cls.cid = created['id']
        cls.root = Path(cls.fx.tmp) / 'canvases' / cls.cid

    @classmethod
    def tearDownClass(cls):
        cls.fx.stop()

    def files_url(self, rel=None):
        base = self.fx.base + '/api/canvases/%s/files' % self.cid
        return base if rel is None else base + '/' + rel

    def test_end_to_end_files_reply_snapshot_and_rejects(self):
        status, listing = request(self.files_url())
        self.assertEqual(status, 200, listing)
        paths = [item['path'] for item in listing['files']]
        self.assertIn('project.json', paths)
        self.assertIn('frames/home.html', paths)
        self.assertNotIn('canvas.json', paths)
        for item in listing['files']:
            self.assertIn('size', item)
            self.assertIn('mtime', item)

        status, raw, headers = request(self.files_url('project.json'), raw=True)
        self.assertEqual(status, 200)
        project = json.loads(raw.decode('utf-8'))
        self.assertEqual(project['name'], 'Flow canvas')
        self.assertIn('json', headers.get('Content-Type', ''))

        design = '# Remote notes\n\nHello.\n'
        status, body = request(self.files_url('DESIGN.md'), 'PUT', design, self.fx.bearer())
        self.assertEqual(status, 200, body)
        status, raw, headers = request(self.files_url('DESIGN.md'), raw=True)
        self.assertEqual(status, 200)
        self.assertEqual(raw.decode('utf-8'), design)
        self.assertIn('markdown', headers.get('Content-Type', ''))

        frame = '<main data-ui-id="hero">Remote home</main>\n'
        status, body = request(self.files_url('frames/home.html'), 'PUT', frame, self.fx.bearer())
        self.assertEqual(status, 200, body)
        status, raw, _ = request(self.files_url('frames/home.html'), raw=True)
        self.assertEqual(raw.decode('utf-8'), frame)

        status, body = request(self.files_url('media/pixel.png'), 'PUT', PIXEL_PNG,
                               dict(self.fx.bearer(), **{'Content-Type': 'image/png'}))
        self.assertEqual(status, 200, body)
        status, raw, headers = request(self.files_url('media/pixel.png'), raw=True)
        self.assertEqual(status, 200)
        self.assertEqual(raw, PIXEL_PNG)
        self.assertIn('png', headers.get('Content-Type', '').lower())

        project['name'] = 'Renamed remotely'
        status, body = request(self.files_url('project.json'), 'PUT',
                               json.dumps(project, ensure_ascii=False, indent=2) + '\n',
                               self.fx.bearer())
        self.assertEqual(status, 200, body)
        canvas_meta = json.loads((self.root / 'canvas.json').read_text(encoding='utf-8'))
        live_project = json.loads((self.root / 'project.json').read_text(encoding='utf-8'))
        self.assertEqual(canvas_meta['name'], 'Renamed remotely')
        self.assertEqual(live_project['name'], 'Renamed remotely')

        status, body = request(self.files_url('project.json'), 'PUT', '{not json', self.fx.bearer())
        self.assertEqual(status, 400, body)
        self.assertEqual(json.loads((self.root / 'project.json').read_text(encoding='utf-8'))['name'],
                         'Renamed remotely')

        status, body = request(self.files_url('DESIGN.md'), 'DELETE', headers=self.fx.bearer())
        self.assertEqual(status, 200, body)
        self.assertFalse((self.root / 'DESIGN.md').exists())
        status, body = request(self.files_url('DESIGN.md'))
        self.assertEqual(status, 404, body)

        status, body = request(self.files_url('project.json'), 'DELETE', headers=self.fx.bearer())
        self.assertEqual(status, 409, body)
        self.assertTrue((self.root / 'project.json').is_file())

        for rel, expect in (
            ('%2e%2e/canvas.json', 400),
            ('frames/%2e%2e/%2e%2e/canvas.json', 400),
            ('canvas.json', 403),
            ('comments.json', 403),
            ('.env', 400),
            ('snapshots/v1/project.json', 403),
        ):
            status, body = request(self.files_url(rel))
            self.assertEqual(status, expect, (rel, status, body))
            status, body = request(self.files_url(rel), 'PUT', 'nope', self.fx.bearer())
            self.assertEqual(status, expect, (rel, status, body))

        escape = self.root / 'frames' / 'escape.html'
        if escape.exists() or escape.is_symlink():
            escape.unlink()
        os.symlink('/etc/passwd', str(escape))
        try:
            status, body = request(self.files_url('frames/escape.html'))
            self.assertEqual(status, 400, body)
            status, body = request(self.files_url('frames/escape.html'), 'PUT', 'x', self.fx.bearer())
            self.assertEqual(status, 400, body)
        finally:
            if escape.is_symlink() or escape.exists():
                escape.unlink()

        origin = self.fx.origin()
        live = http_json(self.fx.base + '/c/%s/api/project' % self.cid)
        comment_body = {
            'client_id': 'remote-reply-1',
            'project_id': live['id'],
            'revision': live['revision'],
            'target': 'home--screen',
            'text': 'Please tighten the header',
        }
        status, posted = request(self.fx.base + '/c/%s/api/comments' % self.cid, 'POST',
                                 comment_body, origin)
        self.assertEqual(status, 201, posted)
        comment_id = posted['comment']['id']
        status, replied = request(
            self.fx.base + '/api/canvases/%s/comments/%s/reply' % (self.cid, comment_id),
            'POST', {'text': 'Header spacing updated'}, self.fx.bearer())
        self.assertEqual(status, 200, replied)
        self.assertEqual(replied['comment']['status'], 'changed')
        self.assertEqual(replied['comment']['replies'][-1]['text'], 'Header spacing updated')
        self.assertEqual(replied['comment']['replies'][-1]['status'], 'changed')

        status, snap = request(self.fx.base + '/api/canvases/%s/snapshots' % self.cid, 'POST',
                               {}, self.fx.bearer())
        self.assertEqual(status, 201, snap)
        self.assertEqual(snap['rev'], live['revision'])
        self.assertTrue((self.root / 'snapshots' / live['revision'] / 'project.json').is_file())
        status, again = request(self.fx.base + '/api/canvases/%s/snapshots' % self.cid, 'POST',
                                {'revision': live['revision']}, self.fx.bearer())
        self.assertEqual(status, 409, again)

        status, archived = request(self.fx.base + '/api/canvases/%s' % self.cid, 'DELETE', {}, origin)
        self.assertEqual(status, 200, archived)
        status, denied = request(self.files_url('frames/home.html'), 'PUT', frame, self.fx.bearer())
        self.assertEqual(status, 409, denied)
        status, denied = request(
            self.fx.base + '/api/canvases/%s/comments/%s/reply' % (self.cid, comment_id),
            'POST', {'text': 'too late'}, self.fx.bearer())
        self.assertEqual(status, 409, denied)
        status, still, _ = request(self.files_url('frames/home.html'), raw=True)
        self.assertEqual(status, 200)
        self.assertEqual(still, frame.encode('utf-8'))


class BrowserWritesStayOpenTest(unittest.TestCase):
    def test_same_origin_rename_needs_no_token_even_when_configured(self):
        fixture = ListFixture().start({'UI_CANVAS_TOKEN': TOKEN})
        self.addCleanup(fixture.stop)
        created = json.loads(subprocess.run(
            [sys.executable, SCRIPT, 'new', '--name', 'Browser canvas'],
            env=fixture.env, capture_output=True, text=True, timeout=60, check=True).stdout)
        cid = created['id']
        status, body = request(fixture.base + '/api/canvases/%s/rename' % cid, 'POST',
                               {'name': 'Still open'}, fixture.origin())
        self.assertEqual(status, 200, body)
        self.assertEqual(body['name'], 'Still open')
        status, body = request(fixture.base + '/api/canvases/%s/lock' % cid, 'POST', {}, fixture.origin())
        self.assertEqual(status, 200, body)
        status, body = request(fixture.base + '/c/%s/api/comments' % cid, 'POST', {
            'client_id': 'browser-1',
            'project_id': http_json(fixture.base + '/c/%s/api/project' % cid)['id'],
            'revision': http_json(fixture.base + '/c/%s/api/project' % cid)['revision'],
            'target': 'home--screen',
            'text': 'from the page',
        }, fixture.origin())
        self.assertEqual(status, 201, body)

    def test_same_origin_writes_need_no_token_when_unconfigured(self):
        fixture = ListFixture().start({})
        self.addCleanup(fixture.stop)
        created = json.loads(subprocess.run(
            [sys.executable, SCRIPT, 'new', '--name', 'Open canvas'],
            env=fixture.env, capture_output=True, text=True, timeout=60, check=True).stdout)
        status, body = request(fixture.base + '/api/canvases/%s/rename' % created['id'], 'POST',
                               {'name': 'Renamed open'}, fixture.origin())
        self.assertEqual(status, 200, body)


if __name__ == '__main__':
    unittest.main(verbosity=2)
