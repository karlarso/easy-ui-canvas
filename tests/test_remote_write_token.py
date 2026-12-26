#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Shared-mode secret resolution: .env parsing, env-var precedence, /healthz shared_mode.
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

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = str(ROOT / 'scripts' / 'canvas.py')
sys.path.insert(0, str(ROOT / 'scripts'))
sys.path.insert(0, str(ROOT / 'tests'))
import canvas as canvas_mod  # noqa: E402
import test_server  # noqa: E402

SECRET_KEYS = ('UI_CANVAS_ADMIN_SECRET', 'UI_CANVAS_ENV_FILE', 'UI_CANVAS_RUNTIME')
SECRET = 'sixteen-char-key'


def http_json(url):
    with urllib.request.urlopen(url, timeout=10) as response:
        return json.loads(response.read().decode('utf-8'))


class EnvParseTest(unittest.TestCase):
    def test_comments_blank_lines_export_quotes_and_trim(self):
        text = '\n'.join([
            '# full-line comment',
            '',
            '   ',
            '  UI_CANVAS_ADMIN_SECRET = plain-secret-value  ',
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
        self.assertEqual(parsed['UI_CANVAS_ADMIN_SECRET'], 'plain-secret-value')
        self.assertEqual(parsed['OTHER'], 'from-export')
        self.assertEqual(parsed['SINGLE'], 'quoted value')
        self.assertEqual(parsed['DOUBLE'], 'quoted value')
        self.assertEqual(parsed['SPACED'], '  keep inner  ')
        self.assertEqual(parsed['UNQUOTED'], 'bare')
        self.assertEqual(parsed['EMPTY'], '')
        self.assertNotIn('NOVALUE', parsed)

    def test_bom_and_quoted_hash_are_kept(self):
        parsed = canvas_mod.parse_env_text('\ufeffUI_CANVAS_ADMIN_SECRET="abc#def-012345"\n')
        self.assertEqual(parsed['UI_CANVAS_ADMIN_SECRET'], 'abc#def-012345')


class SecretConfigTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='uic-secret-')
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self._saved = {key: os.environ.get(key) for key in SECRET_KEYS}
        for key in SECRET_KEYS:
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

    def test_missing_secret_is_personal_mode(self):
        self.assertIsNone(canvas_mod.configured_admin_secret())
        self.assertFalse(canvas_mod.shared_mode_enabled())

    def test_whitespace_only_secret_is_unconfigured(self):
        os.environ['UI_CANVAS_ADMIN_SECRET'] = '   \t  '
        self.assertIsNone(canvas_mod.configured_admin_secret())
        self.assertFalse(canvas_mod.shared_mode_enabled())
        os.environ.pop('UI_CANVAS_ADMIN_SECRET')
        self.write_env('UI_CANVAS_ADMIN_SECRET="   "\n')
        self.assertIsNone(canvas_mod.configured_admin_secret())

    def test_env_file_supplies_secret_when_process_env_is_unset(self):
        self.write_env('# comment\nexport UI_CANVAS_ADMIN_SECRET="file-secret-value"\n')
        self.assertEqual(canvas_mod.configured_admin_secret(), 'file-secret-value')
        self.assertTrue(canvas_mod.shared_mode_enabled())

    def test_process_env_wins_over_env_file(self):
        self.write_env('UI_CANVAS_ADMIN_SECRET=file-secret-value\n')
        os.environ['UI_CANVAS_ADMIN_SECRET'] = 'env-secret-value!'
        self.assertEqual(canvas_mod.configured_admin_secret(), 'env-secret-value!')

    def test_empty_process_env_does_not_fall_back_to_env_file(self):
        self.write_env('UI_CANVAS_ADMIN_SECRET=file-secret-value\n')
        os.environ['UI_CANVAS_ADMIN_SECRET'] = ''
        self.assertIsNone(canvas_mod.configured_admin_secret())

    def test_explicit_env_file_path(self):
        path = self.write_env('UI_CANVAS_ADMIN_SECRET=explicit-secret\n', name='custom.env')
        os.environ['UI_CANVAS_ENV_FILE'] = str(path)
        self.assertEqual(canvas_mod.configured_admin_secret(), 'explicit-secret')

    def test_runtime_env_file_when_cwd_has_none(self):
        empty = tempfile.mkdtemp(prefix='uic-secret-cwd-')
        self.addCleanup(shutil.rmtree, empty, True)
        os.chdir(empty)
        self.write_env('UI_CANVAS_ADMIN_SECRET=runtime-secret\n')
        self.assertEqual(canvas_mod.configured_admin_secret(), 'runtime-secret')

    def test_retired_write_token_is_ignored(self):
        os.environ['UI_CANVAS_TOKEN'] = 'legacy-token-value'
        self.addCleanup(os.environ.pop, 'UI_CANVAS_TOKEN', None)
        self.assertFalse(canvas_mod.shared_mode_enabled())
        self.assertFalse(hasattr(canvas_mod, 'configured_write_token'))


class HealthzModeTest(unittest.TestCase):
    def start_list(self, extra_env):
        tmp = tempfile.mkdtemp(prefix='uic-health-mode-')
        self.addCleanup(shutil.rmtree, tmp, True)
        port = test_server.free_block(2)
        env = dict(os.environ, UI_CANVAS_RUNTIME=tmp, UI_CANVAS_LIST_PORT=str(port),
                   UI_CANVAS_LANG='en', LC_ALL='C', LANG='C',
                   UI_CANVAS_DISABLE_UPDATE_CHECK='1',
                   UI_CANVAS_ENV_FILE=str(Path(tmp) / 'missing.env'))
        env.pop('UI_CANVAS_ADMIN_SECRET', None)
        env.pop('UI_CANVAS_TOKEN', None)
        env.update(extra_env)
        result = subprocess.run([sys.executable, SCRIPT, 'ensure-list'], env=env,
                                capture_output=True, text=True, timeout=60)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        base = 'http://127.0.0.1:%d' % port
        self.addCleanup(self._stop, base, tmp)
        return base, tmp

    def _stop(self, base, tmp):
        try:
            health = http_json(base + '/healthz')
            os.kill(health['pid'], 15)
        except Exception:
            pass

    def test_personal_mode_healthz(self):
        base, _ = self.start_list({})
        listing = http_json(base + '/healthz')
        self.assertIs(listing['shared_mode'], False)
        self.assertNotIn('remote_write_enabled', listing)
        self.assertNotIn('UI_CANVAS_ADMIN_SECRET', json.dumps(listing))

    def test_shared_mode_healthz(self):
        base, tmp = self.start_list({'UI_CANVAS_ADMIN_SECRET': SECRET})
        listing = http_json(base + '/healthz')
        self.assertIs(listing['shared_mode'], True)
        self.assertNotIn(SECRET, json.dumps(listing))
        self.assertTrue((Path(tmp) / 'auth.sqlite').is_file())
        self.assertTrue((Path(tmp) / 'auth_secret').is_file())

    def test_short_secret_refuses_to_start(self):
        tmp = tempfile.mkdtemp(prefix='uic-short-secret-')
        self.addCleanup(shutil.rmtree, tmp, True)
        port = test_server.free_block(2)
        env = dict(os.environ, UI_CANVAS_RUNTIME=tmp, UI_CANVAS_LIST_PORT=str(port),
                   UI_CANVAS_LANG='en', UI_CANVAS_ADMIN_SECRET='too-short',
                   UI_CANVAS_DISABLE_UPDATE_CHECK='1',
                   UI_CANVAS_ENV_FILE=str(Path(tmp) / 'missing.env'))
        result = subprocess.run([sys.executable, SCRIPT, 'list-serve', '--runtime-dir', tmp,
                                 '--list-port', str(port)],
                                env=env, capture_output=True, text=True, timeout=20)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('16', result.stderr + result.stdout)


if __name__ == '__main__':
    unittest.main(verbosity=2)
