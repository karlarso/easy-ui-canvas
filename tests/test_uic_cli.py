#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Unified uic CLI: client config, origin-isolated tokens, remote and local canvas commands.
Run: python3 tests/test_uic_cli.py"""
import json
import os
import shutil
import sqlite3
import stat
import subprocess
import sys
import tempfile
import threading
import unittest
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
UIC = str(ROOT / 'scripts' / 'uic.py')
SCRIPT = str(ROOT / 'scripts' / 'canvas.py')
sys.path.insert(0, str(ROOT / 'tests'))
import test_server  # noqa: E402

TOKEN_A = 'token-aaa-1111'
TOKEN_B = 'token-bbb-2222'
PIXEL_PNG = (
    b'\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01'
    b'\x08\x02\x00\x00\x00\x90wS\xde\x00\x00\x00\x0cIDATx\x9cc\xf8\xcf\xc0'
    b'\x00\x00\x00\x03\x00\x01\x18\xdd\x8d\xb4\x00\x00\x00\x00IEND\xaeB`\x82'
)


def http_json(url):
    with urllib.request.urlopen(url, timeout=10) as response:
        return json.loads(response.read().decode('utf-8'))


def run_uic(args, env, input_bytes=None, cwd=None):
    return subprocess.run(
        [sys.executable, UIC] + list(args),
        env=env, cwd=cwd, input=input_bytes, capture_output=True, timeout=60)


class RecordingHandler(BaseHTTPRequestHandler):
    records = None
    label = ''

    def log_message(self, format, *args):
        return

    def do_GET(self):
        self._record()
        body = json.dumps({'service': 'ui-canvas-list', 'ok': True, 'label': self.label}).encode('utf-8')
        self.send_response(200)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        length = int(self.headers.get('Content-Length', '0') or 0)
        if length:
            self.rfile.read(length)
        self._record()
        body = json.dumps({'id': '1', 'path': '/c/1/', 'name': 'x'}).encode('utf-8')
        self.send_response(201)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _record(self):
        self.records.append({
            'label': self.label,
            'path': self.path,
            'authorization': self.headers.get('Authorization'),
        })


def start_recorder(label, records):
    handler = type('H' + label, (RecordingHandler,), {'records': records, 'label': label})
    server = ThreadingHTTPServer(('127.0.0.1', 0), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    host, port = server.server_address[:2]
    return server, 'http://%s:%d' % (host, port)


class ConfigTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix='uic-config-'))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.config = self.tmp / 'cfg' / 'config.json'
        self.env = dict(os.environ, LC_ALL='C', LANG='C')
        self.env.pop('UI_CANVAS_TOKEN', None)
        self.env['UI_CANVAS_CONFIG'] = str(self.config)

    def uic(self, *args):
        result = run_uic(args, self.env)
        return result

    def test_set_show_default_remove_permissions_and_mask(self):
        result = self.uic('config', 'set', 'company', '--url', 'http://192.168.1.10:4042',
                          '--token', TOKEN_A, '--default')
        self.assertEqual(result.returncode, 0, result.stderr)
        result = self.uic('config', 'set', 'm6', '--url', 'http://100.117.11.125:4042',
                          '--token', TOKEN_B)
        self.assertEqual(result.returncode, 0, result.stderr)
        mode = stat.S_IMODE(self.config.stat().st_mode)
        self.assertEqual(mode, 0o600)
        parent_mode = stat.S_IMODE(self.config.parent.stat().st_mode)
        self.assertEqual(parent_mode, 0o700)
        stored = json.loads(self.config.read_text(encoding='utf-8'))
        self.assertEqual(stored['default_server'], 'company')
        self.assertEqual(stored['servers']['company']['token'], TOKEN_A)

        shown = self.uic('config', 'show')
        self.assertEqual(shown.returncode, 0, shown.stderr)
        shown_text = shown.stdout.decode('utf-8')
        self.assertNotIn(TOKEN_A, shown_text)
        self.assertNotIn(TOKEN_B, shown_text)
        payload = json.loads(shown_text)
        self.assertEqual(payload['default_server'], 'company')
        self.assertNotEqual(payload['servers']['company']['token'], TOKEN_A)
        self.assertTrue(payload['servers']['company']['token'])

        result = self.uic('config', 'default', 'm6')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(self.config.read_text(encoding='utf-8'))['default_server'], 'm6')

        result = self.uic('config', 'remove', 'company')
        self.assertEqual(result.returncode, 0, result.stderr)
        stored = json.loads(self.config.read_text(encoding='utf-8'))
        self.assertNotIn('company', stored['servers'])
        self.assertEqual(stored['default_server'], 'm6')

    def test_origin_isolation_does_not_send_server_a_token_to_server_b(self):
        records = []
        server_a, origin_a = start_recorder('A', records)
        server_b, origin_b = start_recorder('B', records)
        def stop_recorder(server):
            server.shutdown()
            server.server_close()
        self.addCleanup(stop_recorder, server_a)
        self.addCleanup(stop_recorder, server_b)
        self.assertEqual(self.uic('config', 'set', 'alpha', '--url', origin_a, '--token', TOKEN_A,
                                  '--default').returncode, 0)
        self.assertEqual(self.uic('config', 'set', 'beta', '--url', origin_b, '--token', TOKEN_B).returncode, 0)

        ping_b = self.uic('ping', '--server', origin_b + '/')
        self.assertEqual(ping_b.returncode, 0, ping_b.stderr)
        ping_a = self.uic('ping', '--server', 'alpha')
        self.assertEqual(ping_a.returncode, 0, ping_a.stderr)
        create_b = self.uic('create', 'From B', '--server', origin_b)
        self.assertEqual(create_b.returncode, 0, create_b.stderr)

        auths_a = [item['authorization'] for item in records if item['label'] == 'A']
        auths_b = [item['authorization'] for item in records if item['label'] == 'B']
        self.assertTrue(auths_b)
        for header in auths_b:
            if header:
                self.assertEqual(header, 'Bearer ' + TOKEN_B)
                self.assertNotIn(TOKEN_A, header)
        self.assertTrue(any(header == 'Bearer ' + TOKEN_B for header in auths_b if header))
        for header in auths_a:
            if header:
                self.assertNotEqual(header, 'Bearer ' + TOKEN_B)

        before = len(records)
        unknown = self.uic('create', 'Nope', '--server', 'http://127.0.0.1:1')
        self.assertNotEqual(unknown.returncode, 0)
        leaked = [item for item in records[before:] if item.get('authorization')]
        self.assertEqual(leaked, [])


class ListFixture:
    def start(self, extra_env):
        self.tmp = tempfile.mkdtemp(prefix='uic-cli-remote-')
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


class RemoteCliTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.fx = ListFixture().start({'UI_CANVAS_TOKEN': TOKEN_A})
        cls.cfg_dir = Path(tempfile.mkdtemp(prefix='uic-cli-cfg-'))
        cls.config = cls.cfg_dir / 'config.json'
        cls.env = dict(os.environ, LC_ALL='C', LANG='C', UI_CANVAS_CONFIG=str(cls.config))
        cls.env.pop('UI_CANVAS_TOKEN', None)
        setup = run_uic(['config', 'set', 'live', '--url', cls.fx.base, '--token', TOKEN_A, '--default'],
                        cls.env)
        if setup.returncode != 0:
            cls.fx.stop()
            raise RuntimeError(setup.stderr.decode() if isinstance(setup.stderr, bytes) else setup.stderr)

    @classmethod
    def tearDownClass(cls):
        cls.fx.stop()
        shutil.rmtree(cls.cfg_dir, ignore_errors=True)

    def uic(self, *args, **kwargs):
        return run_uic(args, self.env, **kwargs)

    def test_remote_end_to_end(self):
        ping = self.uic('ping')
        self.assertEqual(ping.returncode, 0, ping.stderr)
        health = json.loads(ping.stdout)
        self.assertEqual(health['service'], 'ui-canvas-list')
        self.assertTrue(health['remote_write_enabled'])
        self.assertTrue(health['version'])

        created = self.uic('create', 'Remote CLI canvas')
        self.assertEqual(created.returncode, 0, created.stderr)
        info = json.loads(created.stdout)
        cid = info['id']
        canvas_url = info['url']
        self.assertTrue(canvas_url.endswith('/c/%s/' % cid))

        listing = self.uic('list')
        self.assertEqual(listing.returncode, 0, listing.stderr)
        ids = [item['id'] for item in json.loads(listing.stdout)['canvases']]
        self.assertIn(cid, ids)

        files = self.uic('files', canvas_url)
        self.assertEqual(files.returncode, 0, files.stderr)
        paths = [item['path'] for item in json.loads(files.stdout)['files']]
        self.assertIn('project.json', paths)
        self.assertIn('frames/home.html', paths)
        self.assertNotIn('canvas.json', paths)

        design = '# CLI notes\n\nHello UTF-8 café\n'.encode('utf-8')
        put = self.uic('put', canvas_url, 'DESIGN.md', '--file', '-', input_bytes=design)
        self.assertEqual(put.returncode, 0, put.stderr)
        got = self.uic('get', canvas_url, 'DESIGN.md')
        self.assertEqual(got.returncode, 0, got.stderr)
        self.assertEqual(got.stdout, design)

        png_path = self.cfg_dir / 'pixel.png'
        png_path.write_bytes(PIXEL_PNG)
        put_png = self.uic('put', cid, 'media/pixel.png', '--file', str(png_path), '--server', 'live')
        self.assertEqual(put_png.returncode, 0, put_png.stderr)
        out_png = self.cfg_dir / 'out.png'
        got_png = self.uic('get', canvas_url, 'media/pixel.png', '-o', str(out_png))
        self.assertEqual(got_png.returncode, 0, got_png.stderr)
        self.assertEqual(out_png.read_bytes(), PIXEL_PNG)

        frame = b'<main data-ui-id="hero">Remote home</main>\n'
        put_frame = self.uic('put', canvas_url, 'frames/home.html', input_bytes=frame)
        self.assertEqual(put_frame.returncode, 0, put_frame.stderr)

        rm = self.uic('rm', canvas_url, 'DESIGN.md')
        self.assertEqual(rm.returncode, 0, rm.stderr)
        missing = self.uic('get', canvas_url, 'DESIGN.md')
        self.assertNotEqual(missing.returncode, 0)

        live = http_json(self.fx.base + '/c/%s/api/project' % cid)
        comment_body = json.dumps({
            'client_id': 'uic-cli-1',
            'project_id': live['id'],
            'revision': live['revision'],
            'target': 'home--screen',
            'text': 'Please tighten the header',
        }).encode('utf-8')
        request = urllib.request.Request(
            self.fx.base + '/c/%s/api/comments' % cid, data=comment_body, method='POST',
            headers={'Origin': self.fx.base, 'Content-Type': 'application/json'})
        with urllib.request.urlopen(request, timeout=15) as response:
            posted = json.loads(response.read().decode('utf-8'))
        comment_id = posted['comment']['id']

        comments = self.uic('comments', canvas_url)
        self.assertEqual(comments.returncode, 0, comments.stderr)
        listed = json.loads(comments.stdout)['comments']
        self.assertTrue(any(item['id'] == comment_id for item in listed))

        replied = self.uic('reply', canvas_url, comment_id, 'Header spacing updated')
        self.assertEqual(replied.returncode, 0, replied.stderr)
        reply_body = json.loads(replied.stdout)
        comment = reply_body.get('comment') or reply_body
        self.assertEqual(comment['replies'][-1]['text'], 'Header spacing updated')

        snap = self.uic('snapshot', canvas_url, '--label', live['revision'])
        self.assertEqual(snap.returncode, 0, snap.stderr)
        self.assertEqual(json.loads(snap.stdout)['rev'], live['revision'])

    def test_nonzero_exit_on_401_and_403(self):
        no_token_env = dict(self.env)
        empty_cfg = self.cfg_dir / 'empty.json'
        no_token_env['UI_CANVAS_CONFIG'] = str(empty_cfg)
        denied = run_uic(['create', 'No token', '--server', self.fx.base], no_token_env)
        self.assertNotEqual(denied.returncode, 0)
        self.assertIn('401', denied.stderr.decode('utf-8', 'replace'))

        disabled = ListFixture().start({})
        self.addCleanup(disabled.stop)
        cfg = self.cfg_dir / 'disabled.json'
        env = dict(self.env, UI_CANVAS_CONFIG=str(cfg))
        run_uic(['config', 'set', 'off', '--url', disabled.base, '--token', TOKEN_A, '--default'], env)
        forbidden = run_uic(['create', 'Disabled', '--server', 'off'], env)
        self.assertNotEqual(forbidden.returncode, 0)
        self.assertIn('403', forbidden.stderr.decode('utf-8', 'replace'))


class LocalCliTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix='uic-cli-local-'))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.env = dict(os.environ, LC_ALL='C', LANG='C')
        self.env.pop('UI_CANVAS_TOKEN', None)
        self.canvas = self.tmp / 'canvas'

    def uic(self, *args, **kwargs):
        return run_uic(args, self.env, **kwargs)

    def test_local_end_to_end(self):
        created = self.uic('create', 'Local CLI canvas', '--dir', str(self.canvas))
        self.assertEqual(created.returncode, 0, created.stderr)
        info = json.loads(created.stdout)
        self.assertEqual(info['name'], 'Local CLI canvas')
        self.assertTrue((self.canvas / 'project.json').is_file())
        self.assertTrue((self.canvas / 'canvas.json').is_file())
        self.assertTrue((self.canvas / 'frames' / 'home.html').is_file())

        listing = self.uic('list', '--dir', str(self.canvas))
        self.assertEqual(listing.returncode, 0, listing.stderr)
        names = [item['name'] for item in json.loads(listing.stdout)['canvases']]
        self.assertIn('Local CLI canvas', names)

        files = self.uic('files', str(self.canvas))
        self.assertEqual(files.returncode, 0, files.stderr)
        paths = [item['path'] for item in json.loads(files.stdout)['files']]
        self.assertIn('project.json', paths)
        self.assertNotIn('canvas.json', paths)

        design = '# Local notes\n\nUTF-8 café\n'.encode('utf-8')
        design_file = self.tmp / 'DESIGN.md'
        design_file.write_bytes(design)
        put = self.uic('put', str(self.canvas), 'DESIGN.md', '--file', str(design_file))
        self.assertEqual(put.returncode, 0, put.stderr)
        got = self.uic('get', str(self.canvas), 'DESIGN.md')
        self.assertEqual(got.stdout, design)

        png_path = self.tmp / 'pixel.png'
        png_path.write_bytes(PIXEL_PNG)
        self.assertEqual(self.uic('put', str(self.canvas), 'media/pixel.png', '--file', str(png_path)).returncode, 0)
        out_png = self.tmp / 'out.png'
        self.assertEqual(self.uic('get', str(self.canvas), 'media/pixel.png', '-o', str(out_png)).returncode, 0)
        self.assertEqual(out_png.read_bytes(), PIXEL_PNG)

        project = json.loads((self.canvas / 'project.json').read_text(encoding='utf-8'))
        project['name'] = 'Renamed locally'
        project_bytes = (json.dumps(project, ensure_ascii=False, indent=2) + '\n').encode('utf-8')
        put_project = self.uic('put', str(self.canvas), 'project.json', input_bytes=project_bytes)
        self.assertEqual(put_project.returncode, 0, put_project.stderr)
        canvas_meta = json.loads((self.canvas / 'canvas.json').read_text(encoding='utf-8'))
        self.assertEqual(canvas_meta['name'], 'Renamed locally')

        denied = self.uic('put', str(self.canvas), 'canvas.json', '--file', str(self.canvas / 'canvas.json'))
        self.assertNotEqual(denied.returncode, 0)
        traversal = self.uic('get', str(self.canvas), '../canvas.json')
        self.assertNotEqual(traversal.returncode, 0)

        rm = self.uic('rm', str(self.canvas), 'DESIGN.md')
        self.assertEqual(rm.returncode, 0, rm.stderr)
        self.assertFalse((self.canvas / 'DESIGN.md').exists())
        keep = self.uic('rm', str(self.canvas), 'project.json')
        self.assertNotEqual(keep.returncode, 0)

        comment_id = 'local-comment-1'
        payload = {
            'id': comment_id, 'project_id': project['id'], 'revision': project['revision'],
            'target': 'home--screen', 'text': 'Local feedback', 'status': 'pending', 'replies': [],
        }
        db = self.canvas / 'runtime' / 'feedback.sqlite3'
        db.parent.mkdir(exist_ok=True)
        con = sqlite3.connect(str(db))
        con.execute('CREATE TABLE IF NOT EXISTS comments (id TEXT PRIMARY KEY, project TEXT NOT NULL, revision TEXT NOT NULL, client_id TEXT UNIQUE NOT NULL, payload TEXT NOT NULL)')
        con.execute('INSERT INTO comments VALUES (?,?,?,?,?)',
                    (comment_id, project['id'], project['revision'], 'local-1', json.dumps(payload)))
        con.commit()
        con.close()

        comments = self.uic('comments', str(self.canvas))
        self.assertEqual(comments.returncode, 0, comments.stderr)
        listed = json.loads(comments.stdout)['comments']
        self.assertTrue(any(item['id'] == comment_id for item in listed))

        replied = self.uic('reply', str(self.canvas), comment_id, 'Updated locally')
        self.assertEqual(replied.returncode, 0, replied.stderr)
        comment = json.loads(replied.stdout)['comment']
        self.assertEqual(comment['replies'][-1]['text'], 'Updated locally')

        snap = self.uic('snapshot', str(self.canvas), '--label', project['revision'])
        self.assertEqual(snap.returncode, 0, snap.stderr)
        self.assertTrue((self.canvas / 'snapshots' / project['revision'] / 'project.json').is_file())


class DownloadUicTest(unittest.TestCase):
    """GET /uic.py is the running scripts/uic.py, open like /agent.md, and runs alone."""

    @classmethod
    def setUpClass(cls):
        cls.fx = ListFixture().start({})

    @classmethod
    def tearDownClass(cls):
        cls.fx.stop()

    def fetch(self, url):
        request = urllib.request.Request(url, method='GET')
        with urllib.request.urlopen(request, timeout=10) as response:
            return response.status, response.headers, response.read()

    def test_list_serves_exact_uic_bytes_and_download_runs(self):
        expected = Path(UIC).read_bytes()
        synced = Path(self.fx.tmp) / 'app' / 'scripts' / 'uic.py'
        self.assertTrue(synced.is_file(), 'sync_app must copy scripts/uic.py into runtime/app')
        self.assertEqual(synced.read_bytes(), expected)

        status, headers, body = self.fetch(self.fx.base + '/uic.py')
        self.assertEqual(status, 200)
        self.assertEqual(body, expected)
        content_type = headers.get('Content-Type', '')
        self.assertTrue(
            content_type.startswith('text/x-python') or content_type.startswith('text/plain'),
            content_type)
        self.assertIn('charset=utf-8', content_type.replace(' ', '').lower())
        self.assertEqual(headers.get('Cache-Control'), 'no-store')

        created = json.loads(subprocess.run(
            [sys.executable, SCRIPT, 'new', '--name', 'Download canvas'],
            env=self.fx.env, capture_output=True, text=True, timeout=60, check=True).stdout)
        canvas_status, canvas_headers, canvas_body = self.fetch(
            self.fx.base + '/c/%s/uic.py' % created['id'])
        self.assertEqual(canvas_status, 200)
        self.assertEqual(canvas_body, expected)
        self.assertEqual(canvas_headers.get('Cache-Control'), 'no-store')

        tmp = Path(tempfile.mkdtemp(prefix='uic-download-'))
        self.addCleanup(shutil.rmtree, tmp, True)
        downloaded = tmp / 'uic.py'
        downloaded.write_bytes(body)
        env = dict(os.environ, LC_ALL='C', LANG='C')
        env.pop('UI_CANVAS_TOKEN', None)
        env['UI_CANVAS_CONFIG'] = str(tmp / 'config.json')
        help_run = subprocess.run([sys.executable, str(downloaded), '--help'], cwd=str(tmp), env=env,
                                  capture_output=True, timeout=30)
        self.assertEqual(help_run.returncode, 0, help_run.stderr)
        ping = subprocess.run(
            [sys.executable, str(downloaded), 'ping', '--server', self.fx.base],
            cwd=str(tmp), env=env, capture_output=True, timeout=30)
        self.assertEqual(ping.returncode, 0, ping.stderr)
        health = json.loads(ping.stdout)
        self.assertEqual(health['service'], 'ui-canvas-list')
        self.assertEqual(list(tmp.glob('canvas.py')), [])


class StandaloneTest(unittest.TestCase):
    def test_copied_uic_runs_without_the_repository(self):
        tmp = Path(tempfile.mkdtemp(prefix='uic-standalone-'))
        self.addCleanup(shutil.rmtree, tmp, True)
        copied = tmp / 'uic.py'
        shutil.copy2(UIC, copied)
        env = dict(os.environ, LC_ALL='C', LANG='C')
        env.pop('UI_CANVAS_TOKEN', None)
        config = tmp / 'config.json'
        env['UI_CANVAS_CONFIG'] = str(config)
        help_run = subprocess.run([sys.executable, str(copied), '--help'], cwd=str(tmp), env=env,
                                  capture_output=True, timeout=30)
        self.assertEqual(help_run.returncode, 0, help_run.stderr)
        setter = subprocess.run(
            [sys.executable, str(copied), 'config', 'set', 'solo', '--url', 'http://127.0.0.1:9',
             '--token', 'solo-token-value', '--default'],
            cwd=str(tmp), env=env, capture_output=True, timeout=30)
        self.assertEqual(setter.returncode, 0, setter.stderr)
        shown = subprocess.run([sys.executable, str(copied), 'config', 'show'], cwd=str(tmp), env=env,
                               capture_output=True, timeout=30)
        self.assertEqual(shown.returncode, 0, shown.stderr)
        self.assertNotIn(b'solo-token-value', shown.stdout)
        source = copied.read_text(encoding='utf-8')
        self.assertNotIn('import canvas', source)
        self.assertNotIn('from canvas', source)
        self.assertEqual(list(tmp.glob('canvas.py')), [])


if __name__ == '__main__':
    unittest.main(verbosity=2)
