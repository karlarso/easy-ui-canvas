#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""SemVer app_version is separate from the content-hash version used by sync_app and ensure-list.
Run: python3 tests/test_app_version.py"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = str(ROOT / 'scripts' / 'canvas.py')
sys.path.insert(0, str(ROOT / 'scripts'))
sys.path.insert(0, str(ROOT / 'tests'))
import canvas as canvas_mod  # noqa: E402
import test_server  # noqa: E402

HASH_RE = re.compile(r'^[0-9a-f]{12}$')


def http_json(url):
    with urllib.request.urlopen(url, timeout=10) as response:
        return json.loads(response.read().decode('utf-8'))


class AppVersionTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix='uic-semver-')
        cls.port = test_server.free_block(2)
        cls.serve_port = cls.port + 1
        cls.env = dict(os.environ, UI_CANVAS_RUNTIME=cls.tmp, UI_CANVAS_LIST_PORT=str(cls.port),
                       UI_CANVAS_LANG='en', LC_ALL='C', LANG='C',
                       UI_CANVAS_LAUNCH_LABEL='com.easy-ui-canvas.semver-test',
                       UI_CANVAS_DISABLE_UPDATE_CHECK='1')
        cls.env.pop('UI_CANVAS_BIND', None)
        cls.cli('ensure-list')
        cls.created = json.loads(cls.cli('new', '--name', 'SemVer canvas'))
        cls.base = 'http://127.0.0.1:%d' % cls.port
        cls.serve_proc = None

    @classmethod
    def tearDownClass(cls):
        if cls.serve_proc and cls.serve_proc.poll() is None:
            cls.serve_proc.terminate()
            try:
                cls.serve_proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                cls.serve_proc.kill()
        try:
            health = http_json(cls.base + '/healthz')
            os.kill(health['pid'], 15)
        except Exception:
            pass
        shutil.rmtree(cls.tmp, ignore_errors=True)

    @classmethod
    def cli(cls, *args, script=SCRIPT):
        result = subprocess.run([sys.executable, script, *args], env=cls.env,
                                capture_output=True, text=True, timeout=60)
        if result.returncode != 0:
            raise RuntimeError(result.stdout + result.stderr)
        return result.stdout

    def test_semver_is_the_single_source_and_hash_is_unchanged(self):
        self.assertEqual(canvas_mod.APP_VERSION, '1.2.0')
        self.assertTrue(canvas_mod.SEMVER_RE.fullmatch(canvas_mod.APP_VERSION))
        self.assertFalse((ROOT / 'VERSION').exists())
        hashed = canvas_mod.bundle_version()
        self.assertRegex(hashed, HASH_RE)
        self.assertNotEqual(hashed, canvas_mod.APP_VERSION)
        marker = Path(self.tmp) / 'app' / 'VERSION'
        self.assertEqual(marker.read_text(encoding='utf-8').strip(), hashed)
        copied = (Path(self.tmp) / 'app' / 'scripts' / 'canvas.py').read_text(encoding='utf-8')
        self.assertIn("APP_VERSION = '1.2.0'", copied)
        pin = Path(self.tmp) / 'run' / 'app-pin' / 'scripts' / 'canvas.py'
        if pin.is_file():
            self.assertIn("APP_VERSION = '1.2.0'", pin.read_text(encoding='utf-8'))
            self.assertEqual((Path(self.tmp) / 'run' / 'app-pin' / 'VERSION').read_text(encoding='utf-8').strip(), hashed)

    def test_cli_version_flag(self):
        hashed = canvas_mod.bundle_version()
        result = subprocess.run([sys.executable, SCRIPT, '--version'], capture_output=True, text=True, timeout=20)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), 'easy-ui-canvas 1.2.0 (%s)' % hashed)
        synced = str(Path(self.tmp) / 'app' / 'scripts' / 'canvas.py')
        copied = subprocess.run([sys.executable, synced, '--version'], capture_output=True, text=True, timeout=20)
        self.assertEqual(copied.returncode, 0, copied.stderr)
        self.assertEqual(copied.stdout.strip(), 'easy-ui-canvas 1.2.0 (%s)' % hashed)

    def test_healthz_and_list_api_expose_app_version(self):
        hashed = canvas_mod.bundle_version()
        listing = http_json(self.base + '/healthz')
        self.assertEqual(listing['version'], hashed)
        self.assertEqual(listing['app_version'], '1.2.0')
        cid = self.created['id']
        canvas = http_json(self.base + '/c/%s/healthz' % cid)
        self.assertEqual(canvas['version'], hashed)
        self.assertEqual(canvas['app_version'], '1.2.0')
        live = http_json(self.base + '/api/canvases')
        self.assertEqual(live['version'], hashed)
        self.assertEqual(live['app_version'], '1.2.0')
        archived = http_json(self.base + '/api/canvases?archived=1')
        self.assertEqual(archived['version'], hashed)
        self.assertEqual(archived['app_version'], '1.2.0')
        self.assertTrue(archived.get('archived'))

    def test_ensure_list_json_keeps_hash_and_adds_app_version(self):
        hashed = canvas_mod.bundle_version()
        before = http_json(self.base + '/healthz')
        reported = json.loads(self.cli('ensure-list'))
        self.assertEqual(reported['version'], hashed)
        self.assertEqual(reported['app_version'], '1.2.0')
        self.assertFalse(reported['restarted'])
        after = http_json(self.base + '/healthz')
        self.assertEqual(after['pid'], before['pid'])
        again = json.loads(self.cli('ensure-list', '--restart-if-outdated'))
        self.assertEqual(again['version'], hashed)
        self.assertEqual(again['app_version'], '1.2.0')
        self.assertFalse(again['restarted'])
        self.assertEqual(http_json(self.base + '/healthz')['pid'], before['pid'])
        log = (Path(self.tmp) / 'logs' / 'list.log').read_text(encoding='utf-8')
        self.assertIn('"app_version": "1.2.0"', log)

    def test_restart_if_outdated_still_uses_the_content_hash(self):
        src = Path(tempfile.mkdtemp(prefix='uic-semver-src-'))
        runtime = Path(tempfile.mkdtemp(prefix='uic-semver-rt-'))
        self.addCleanup(shutil.rmtree, src, True)
        self.addCleanup(shutil.rmtree, runtime, True)
        shutil.copytree(ROOT / 'scripts', src / 'scripts')
        shutil.copytree(ROOT / 'assets', src / 'assets')
        shutil.copytree(ROOT / 'examples', src / 'examples')
        script = str(src / 'scripts' / 'canvas.py')
        port = test_server.free_block(1)
        env = dict(self.env, UI_CANVAS_RUNTIME=str(runtime), UI_CANVAS_LIST_PORT=str(port),
                   UI_CANVAS_LAUNCH_LABEL='com.easy-ui-canvas.semver-test')

        def run(*args):
            result = subprocess.run([sys.executable, script, *args], env=env,
                                    capture_output=True, text=True, timeout=60)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            return json.loads(result.stdout)

        first = run('ensure-list', '--runtime-dir', str(runtime), '--list-port', str(port))

        def stop_list():
            try:
                os.kill(http_json('http://127.0.0.1:%d/healthz' % port)['pid'], 15)
            except Exception:
                pass

        self.addCleanup(stop_list)
        old_hash = first['version']
        self.assertRegex(old_hash, HASH_RE)
        marker = src / 'assets' / 'list.html'
        marker.write_text(marker.read_text(encoding='utf-8') + '\n<!-- semver-outdated -->\n', encoding='utf-8')
        new_hash = None
        probe = subprocess.run([sys.executable, script, '--version'], capture_output=True, text=True, timeout=20)
        self.assertEqual(probe.returncode, 0, probe.stderr)
        match = re.search(r'\(([0-9a-f]{12})\)', probe.stdout)
        self.assertIsNotNone(match)
        new_hash = match.group(1)
        self.assertNotEqual(new_hash, old_hash)
        same = run('ensure-list', '--runtime-dir', str(runtime), '--list-port', str(port))
        self.assertFalse(same['restarted'])
        self.assertEqual(same['pid'], first['pid'])
        restarted = run('ensure-list', '--runtime-dir', str(runtime), '--list-port', str(port),
                        '--restart-if-outdated')
        self.assertTrue(restarted['restarted'])
        self.assertNotEqual(restarted['pid'], first['pid'])
        self.assertEqual(restarted['version'], new_hash)
        self.assertEqual(restarted['app_version'], '1.2.0')
        health = http_json('http://127.0.0.1:%d/healthz' % port)
        self.assertEqual(health['version'], new_hash)
        self.assertEqual(health['app_version'], '1.2.0')

    def test_serve_project_dir_healthz_includes_app_version(self):
        project = Path(self.tmp) / 'solo-project'
        shutil.copytree(ROOT / 'examples' / 'en', project)
        log = Path(self.tmp) / 'serve.log'
        handle = log.open('w', encoding='utf-8')
        self.addCleanup(handle.close)
        proc = subprocess.Popen(
            [sys.executable, SCRIPT, 'serve', '--project-dir', str(project),
             '--port', str(self.serve_port), '--bind', '127.0.0.1'],
            env=self.env, stdout=handle, stderr=subprocess.STDOUT)
        type(self).serve_proc = proc
        deadline = time.time() + 10
        health = None
        while time.time() < deadline:
            try:
                health = http_json('http://127.0.0.1:%d/healthz' % self.serve_port)
                break
            except Exception:
                time.sleep(0.1)
        self.assertIsNotNone(health, log.read_text(encoding='utf-8'))
        self.assertEqual(health['app_version'], '1.2.0')
        self.assertRegex(health['version'], HASH_RE)
        self.assertEqual(health['service'], 'ui-canvas')
        proc.terminate()
        proc.wait(timeout=5)
        started = log.read_text(encoding='utf-8')
        self.assertIn('"app_version": "1.2.0"', started)


if __name__ == '__main__':
    unittest.main(verbosity=2)
