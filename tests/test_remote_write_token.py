#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Optional remote-write token: .env parsing, env-var precedence, /healthz flag, Bearer helper.
Run: python3 tests/test_remote_write_token.py"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import urllib.request
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = str(ROOT / 'scripts' / 'canvas.py')
sys.path.insert(0, str(ROOT / 'scripts'))
sys.path.insert(0, str(ROOT / 'tests'))
import canvas as canvas_mod  # noqa: E402
import test_server  # noqa: E402

TOKEN_KEYS = ('UI_CANVAS_TOKEN', 'UI_CANVAS_ENV_FILE', 'UI_CANVAS_RUNTIME')


def http_json(url):
    with urllib.request.urlopen(url, timeout=10) as response:
        return json.loads(response.read().decode('utf-8'))


class EnvParseTest(unittest.TestCase):
    def test_comments_blank_lines_export_quotes_and_trim(self):
        text = '\n'.join([
            '# full-line comment',
            '',
            '   ',
            '  UI_CANVAS_TOKEN = plain-token  ',
            'export OTHER=from-export',
            'SINGLE=\'quoted value\'',
            'DOUBLE="quoted value"',
            'SPACED="  keep inner  "',
            'UNQUOTED=bare # trailing comment',
            'EMPTY=',
            'NOVALUE',
            'export\tTABBED=ok',
        ])
        parsed = canvas_mod.parse_env_text(text)
        self.assertEqual(parsed['UI_CANVAS_TOKEN'], 'plain-token')
        self.assertEqual(parsed['OTHER'], 'from-export')
        self.assertEqual(parsed['SINGLE'], 'quoted value')
        self.assertEqual(parsed['DOUBLE'], 'quoted value')
        self.assertEqual(parsed['SPACED'], '  keep inner  ')
        self.assertEqual(parsed['UNQUOTED'], 'bare')
        self.assertEqual(parsed['EMPTY'], '')
        self.assertEqual(parsed['TABBED'], 'ok')
        self.assertNotIn('NOVALUE', parsed)

    def test_bom_and_quoted_hash_are_kept(self):
        parsed = canvas_mod.parse_env_text('\ufeffUI_CANVAS_TOKEN="abc#def"\n')
        self.assertEqual(parsed['UI_CANVAS_TOKEN'], 'abc#def')


class TokenConfigTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='uic-token-')
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self._saved = {key: os.environ.get(key) for key in TOKEN_KEYS}
        for key in TOKEN_KEYS:
            os.environ.pop(key, None)
        os.environ['UI_CANVAS_RUNTIME'] = self.tmp
        self._cwd = os.getcwd()
        os.chdir(self.tmp)
        self.addCleanup(self._restore)

    def _restore(self):
        os.chdir(self._cwd)
        for key, value in self._saved.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value

    def write_env(self, text, name='.env'):
        path = Path(self.tmp) / name
        path.write_text(text, encoding='utf-8')
        return path

    def test_missing_token_is_unconfigured(self):
        self.assertIsNone(canvas_mod.configured_write_token())
        self.assertFalse(canvas_mod.remote_write_enabled())

    def test_whitespace_only_token_is_unconfigured(self):
        os.environ['UI_CANVAS_TOKEN'] = '   \t  '
        self.assertIsNone(canvas_mod.configured_write_token())
        self.assertFalse(canvas_mod.remote_write_enabled())
        os.environ.pop('UI_CANVAS_TOKEN')
        self.write_env('UI_CANVAS_TOKEN="   "\n')
        self.assertIsNone(canvas_mod.configured_write_token())

    def test_env_file_supplies_token_when_process_env_is_unset(self):
        self.write_env('# comment\nexport UI_CANVAS_TOKEN="file-token"\n')
        self.assertEqual(canvas_mod.configured_write_token(), 'file-token')
        self.assertTrue(canvas_mod.remote_write_enabled())

    def test_process_env_wins_over_env_file(self):
        self.write_env('UI_CANVAS_TOKEN=file-token\n')
        os.environ['UI_CANVAS_TOKEN'] = 'env-token'
        self.assertEqual(canvas_mod.configured_write_token(), 'env-token')

    def test_empty_process_env_does_not_fall_back_to_env_file(self):
        self.write_env('UI_CANVAS_TOKEN=file-token\n')
        os.environ['UI_CANVAS_TOKEN'] = ''
        self.assertIsNone(canvas_mod.configured_write_token())

    def test_explicit_env_file_path(self):
        path = self.write_env('UI_CANVAS_TOKEN=explicit-token\n', name='custom.env')
        os.environ['UI_CANVAS_ENV_FILE'] = str(path)
        self.assertEqual(canvas_mod.configured_write_token(), 'explicit-token')

    def test_runtime_env_file_when_cwd_has_none(self):
        empty = tempfile.mkdtemp(prefix='uic-token-cwd-')
        self.addCleanup(shutil.rmtree, empty, True)
        os.chdir(empty)
        self.write_env('UI_CANVAS_TOKEN=runtime-token\n')
        self.assertEqual(canvas_mod.configured_write_token(), 'runtime-token')


class RemoteWriteAuthTest(unittest.TestCase):
    def setUp(self):
        self._saved = os.environ.get('UI_CANVAS_TOKEN')
        os.environ.pop('UI_CANVAS_TOKEN', None)
        self.addCleanup(self._restore)
        self.lang = mock.patch.object(canvas_mod, 'current_lang', return_value='en')
        self.lang.start()
        self.addCleanup(self.lang.stop)

    def _restore(self):
        if self._saved is None:
            os.environ.pop('UI_CANVAS_TOKEN', None)
        else:
            os.environ['UI_CANVAS_TOKEN'] = self._saved

    def test_disabled_without_token_is_403(self):
        status, payload = canvas_mod.remote_write_auth_failure({'Authorization': 'Bearer anything'})
        self.assertEqual(status, 403)
        self.assertEqual(payload, {'error': 'Remote write is disabled because no token is configured'})
        self.assertNotIn('anything', json.dumps(payload))

    def test_missing_malformed_and_wrong_bearer_are_401(self):
        os.environ['UI_CANVAS_TOKEN'] = 'correct-token'
        cases = [
            {},
            {'Authorization': ''},
            {'Authorization': 'correct-token'},
            {'Authorization': 'Basic correct-token'},
            {'Authorization': 'Bearer'},
            {'Authorization': 'Bearer '},
            {'Authorization': 'Bearer wrong-token'},
            {'Authorization': 'Bearer correct-token extra'},
        ]
        for headers in cases:
            failure = canvas_mod.remote_write_auth_failure(headers)
            self.assertIsNotNone(failure, headers)
            status, payload = failure
            self.assertEqual(status, 401, headers)
            self.assertEqual(payload, {'error': 'Remote write requires a valid Bearer token'})
            dumped = json.dumps(payload)
            self.assertNotIn('correct-token', dumped)
            self.assertNotIn('wrong-token', dumped)

    def test_valid_bearer_passes(self):
        os.environ['UI_CANVAS_TOKEN'] = 'correct-token'
        self.assertIsNone(canvas_mod.remote_write_auth_failure({'Authorization': 'Bearer correct-token'}))
        self.assertIsNone(canvas_mod.remote_write_auth_failure({'Authorization': 'bearer correct-token'}))

    def test_compare_uses_hmac_compare_digest(self):
        os.environ['UI_CANVAS_TOKEN'] = 'correct-token'
        with mock.patch.object(canvas_mod.hmac, 'compare_digest', wraps=canvas_mod.hmac.compare_digest) as compared:
            self.assertIsNone(canvas_mod.remote_write_auth_failure({'Authorization': 'Bearer correct-token'}))
            compared.assert_called()


class HealthzRemoteWriteTest(unittest.TestCase):
    def start_list(self, extra_env):
        tmp = tempfile.mkdtemp(prefix='uic-token-health-')
        self.addCleanup(shutil.rmtree, tmp, True)
        port = test_server.free_block(2)
        env = dict(os.environ, UI_CANVAS_RUNTIME=tmp, UI_CANVAS_LIST_PORT=str(port),
                   UI_CANVAS_LANG='en', LC_ALL='C', LANG='C',
                   UI_CANVAS_DISABLE_UPDATE_CHECK='1',
                   UI_CANVAS_ENV_FILE=str(Path(tmp) / 'missing.env'))
        env.pop('UI_CANVAS_BIND', None)
        env.pop('UI_CANVAS_TOKEN', None)
        env.update(extra_env)
        result = subprocess.run([sys.executable, SCRIPT, 'ensure-list'], env=env,
                                capture_output=True, text=True, timeout=60)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.addCleanup(self._stop, port, tmp)
        return 'http://127.0.0.1:%d' % port, env

    def _stop(self, port, tmp):
        try:
            health = http_json('http://127.0.0.1:%d/healthz' % port)
            os.kill(health['pid'], 15)
        except Exception:
            pass
        shutil.rmtree(tmp, ignore_errors=True)

    def test_healthz_false_without_token(self):
        base, _ = self.start_list({})
        listing = http_json(base + '/healthz')
        self.assertEqual(listing['service'], 'ui-canvas-list')
        self.assertIs(listing['remote_write_enabled'], False)
        self.assertEqual(listing['routing'], 'path')
        self.assertNotIn('UI_CANVAS_TOKEN', json.dumps(listing))
        created = json.loads(subprocess.run(
            [sys.executable, SCRIPT, 'new', '--name', 'Token canvas'],
            env=dict(os.environ, UI_CANVAS_RUNTIME=listing['runtime'],
                     UI_CANVAS_LIST_PORT=str(listing['port']),
                     UI_CANVAS_DISABLE_UPDATE_CHECK='1', UI_CANVAS_LANG='en'),
            capture_output=True, text=True, timeout=60, check=True).stdout)
        canvas = http_json(base + '/c/%s/healthz' % created['id'])
        self.assertEqual(canvas['service'], 'ui-canvas')
        self.assertIs(canvas['remote_write_enabled'], False)
        self.assertIn('archived', canvas)

    def test_healthz_true_with_process_env_token(self):
        secret = 'healthz-secret-token'
        base, _ = self.start_list({'UI_CANVAS_TOKEN': secret})
        listing = http_json(base + '/healthz')
        self.assertIs(listing['remote_write_enabled'], True)
        dumped = json.dumps(listing)
        self.assertNotIn(secret, dumped)
        self.assertNotIn('UI_CANVAS_TOKEN', dumped)

    def test_healthz_true_with_env_file_token(self):
        tmp = tempfile.mkdtemp(prefix='uic-token-file-')
        self.addCleanup(shutil.rmtree, tmp, True)
        env_path = Path(tmp) / 'canvas.env'
        env_path.write_text('export UI_CANVAS_TOKEN="file-health-token"\n', encoding='utf-8')
        port = test_server.free_block(2)
        env = dict(os.environ, UI_CANVAS_RUNTIME=tmp, UI_CANVAS_LIST_PORT=str(port),
                   UI_CANVAS_LANG='en', LC_ALL='C', LANG='C',
                   UI_CANVAS_DISABLE_UPDATE_CHECK='1',
                   UI_CANVAS_ENV_FILE=str(env_path))
        env.pop('UI_CANVAS_BIND', None)
        env.pop('UI_CANVAS_TOKEN', None)
        result = subprocess.run([sys.executable, SCRIPT, 'ensure-list'], env=env,
                                capture_output=True, text=True, timeout=60)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.addCleanup(self._stop, port, tmp)
        listing = http_json('http://127.0.0.1:%d/healthz' % port)
        self.assertIs(listing['remote_write_enabled'], True)
        self.assertNotIn('file-health-token', json.dumps(listing))
        self.assertNotIn('file-health-token', result.stdout)
        self.assertNotIn('file-health-token', result.stderr)


class BrowserWritesStayOpenTest(unittest.TestCase):
    """Existing same-origin browser writes still work with no token configured."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix='uic-token-ui-')
        cls.port = test_server.free_block(2)
        cls.env = dict(os.environ, UI_CANVAS_RUNTIME=cls.tmp, UI_CANVAS_LIST_PORT=str(cls.port),
                       UI_CANVAS_LANG='en', LC_ALL='C', LANG='C',
                       UI_CANVAS_DISABLE_UPDATE_CHECK='1',
                       UI_CANVAS_ENV_FILE=str(Path(cls.tmp) / 'missing.env'))
        cls.env.pop('UI_CANVAS_TOKEN', None)
        cls.env.pop('UI_CANVAS_BIND', None)
        subprocess.run([sys.executable, SCRIPT, 'ensure-list'], env=cls.env,
                       capture_output=True, text=True, timeout=60, check=True)
        created = json.loads(subprocess.run(
            [sys.executable, SCRIPT, 'new', '--name', 'Open canvas'],
            env=cls.env, capture_output=True, text=True, timeout=60, check=True).stdout)
        cls.cid = created['id']
        cls.base = 'http://127.0.0.1:%d' % cls.port

    @classmethod
    def tearDownClass(cls):
        try:
            health = http_json(cls.base + '/healthz')
            os.kill(health['pid'], 15)
        except Exception:
            pass
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_rename_lock_and_list_need_no_token(self):
        origin = {'Origin': self.base, 'Content-Type': 'application/json'}
        status, body = test_server.http(self.base + '/api/canvases/%s/rename' % self.cid, 'POST',
                                        {'name': 'Renamed open'}, origin)
        self.assertEqual(status, 200, body)
        status, body = test_server.http(self.base + '/api/canvases/%s/lock' % self.cid, 'POST', {}, origin)
        self.assertEqual(status, 200, body)
        status, body = test_server.http(self.base + '/api/canvases/%s/unlock' % self.cid, 'POST', {}, origin)
        self.assertEqual(status, 200, body)
        listing = http_json(self.base + '/healthz')
        self.assertIs(listing['remote_write_enabled'], False)


if __name__ == '__main__':
    unittest.main(verbosity=2)
