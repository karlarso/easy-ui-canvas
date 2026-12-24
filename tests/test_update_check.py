#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Update check: SemVer compare, cache TTL, failure backoff, disable flag, silent failure, endpoint schema.
Run: python3 tests/test_update_check.py"""
import json
import os
import sys
import time
import unittest
import urllib.request
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
sys.path.insert(0, str(ROOT / 'tests'))
import canvas as canvas_mod  # noqa: E402
import test_server  # noqa: E402


def wait_payload(timeout=2.0):
    deadline = time.time() + timeout
    payload = canvas_mod.update_check_payload()
    while time.time() < deadline and not payload.get('checked_at'):
        time.sleep(0.02)
        payload = canvas_mod.update_check_payload()
    return payload


class UpdateCheckUnitTest(unittest.TestCase):
    def setUp(self):
        self._disabled = os.environ.pop('UI_CANVAS_DISABLE_UPDATE_CHECK', None)
        canvas_mod.reset_update_check_cache()

    def tearDown(self):
        canvas_mod.reset_update_check_cache()
        if self._disabled is not None:
            os.environ['UI_CANVAS_DISABLE_UPDATE_CHECK'] = self._disabled
        else:
            os.environ.pop('UI_CANVAS_DISABLE_UPDATE_CHECK', None)

    def test_semver_compare_stable_only(self):
        self.assertEqual(canvas_mod.parse_stable_semver('v1.2.3'), (1, 2, 3))
        self.assertEqual(canvas_mod.parse_stable_semver('1.0.0'), (1, 0, 0))
        self.assertIsNone(canvas_mod.parse_stable_semver('1.2.3-rc.1'))
        self.assertIsNone(canvas_mod.parse_stable_semver('v2.0.0-beta'))
        self.assertTrue(canvas_mod.semver_newer('1.0.1', '1.0.0'))
        self.assertTrue(canvas_mod.semver_newer('v1.1.0', '1.0.9'))
        self.assertTrue(canvas_mod.semver_newer('2.0.0', '1.9.9'))
        self.assertFalse(canvas_mod.semver_newer('1.0.0', '1.0.0'))
        self.assertFalse(canvas_mod.semver_newer('1.0.0', '1.0.1'))
        self.assertFalse(canvas_mod.semver_newer('1.1.0-rc.1', '1.0.0'))

    def test_disable_skips_outbound_fetch(self):
        os.environ['UI_CANVAS_DISABLE_UPDATE_CHECK'] = '1'
        with mock.patch.object(canvas_mod, 'fetch_latest_release') as fetch:
            payload = canvas_mod.update_check_payload()
        fetch.assert_not_called()
        self.assertEqual(payload, {
            'current': '1.0.1', 'latest': None, 'has_update': False,
            'release_url': None, 'checked_at': None,
        })

    def test_success_sets_has_update_and_caches_for_six_hours(self):
        clock = {'now': 1000.0}
        calls = {'n': 0}

        def fake_fetch():
            calls['n'] += 1
            return '1.1.0', 'https://github.com/karlarso/easy-ui-canvas/releases/tag/v1.1.0'

        with mock.patch.object(canvas_mod.time, 'monotonic', lambda: clock['now']), \
                mock.patch.object(canvas_mod, 'fetch_latest_release', fake_fetch):
            first = wait_payload()
            self.assertEqual(first['current'], '1.0.1')
            self.assertEqual(first['latest'], '1.1.0')
            self.assertTrue(first['has_update'])
            self.assertEqual(first['release_url'], 'https://github.com/karlarso/easy-ui-canvas/releases/tag/v1.1.0')
            self.assertTrue(first['checked_at'])
            self.assertEqual(calls['n'], 1)
            clock['now'] += canvas_mod.UPDATE_CHECK_TTL - 1
            cached = canvas_mod.update_check_payload()
            self.assertEqual(cached['latest'], '1.1.0')
            self.assertEqual(calls['n'], 1)
            clock['now'] += 2
            canvas_mod.update_check_payload()
            refreshed = wait_payload()
            self.assertEqual(calls['n'], 2)
            self.assertTrue(refreshed['has_update'])

    def test_failure_is_silent_and_backs_off_fifteen_minutes(self):
        clock = {'now': 5000.0}
        calls = {'n': 0}

        def boom():
            calls['n'] += 1
            raise OSError('offline')

        with mock.patch.object(canvas_mod.time, 'monotonic', lambda: clock['now']), \
                mock.patch.object(canvas_mod, 'fetch_latest_release', boom):
            failed = wait_payload()
            self.assertEqual(failed['has_update'], False)
            self.assertIsNone(failed['latest'])
            self.assertIsNone(failed['release_url'])
            self.assertTrue(failed['checked_at'])
            self.assertEqual(calls['n'], 1)
            clock['now'] += canvas_mod.UPDATE_CHECK_FAIL_TTL - 1
            canvas_mod.update_check_payload()
            time.sleep(0.05)
            self.assertEqual(calls['n'], 1)
            clock['now'] += 2
            canvas_mod.update_check_payload()
            wait_payload()
            self.assertEqual(calls['n'], 2)

    def test_same_version_is_not_an_update(self):
        with mock.patch.object(canvas_mod, 'fetch_latest_release',
                               return_value=('1.0.1', 'https://github.com/karlarso/easy-ui-canvas/releases/tag/v1.0.1')):
            payload = wait_payload()
        self.assertEqual(payload['latest'], '1.0.1')
        self.assertFalse(payload['has_update'])
        self.assertIsNone(payload['release_url'])


class UpdateCheckEndpointTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = __import__('tempfile').mkdtemp(prefix='uic-update-')
        cls.port = test_server.free_block(1)
        cls.env = dict(os.environ, UI_CANVAS_RUNTIME=cls.tmp, UI_CANVAS_LIST_PORT=str(cls.port),
                       UI_CANVAS_LANG='en', UI_CANVAS_DISABLE_UPDATE_CHECK='1',
                       UI_CANVAS_LAUNCH_LABEL='com.easy-ui-canvas.update-test',
                       LC_ALL='C', LANG='C')
        cls.env.pop('UI_CANVAS_BIND', None)
        script = str(ROOT / 'scripts' / 'canvas.py')
        result = __import__('subprocess').run(
            [sys.executable, script, 'ensure-list'], env=cls.env, capture_output=True, text=True, timeout=60)
        if result.returncode != 0:
            raise RuntimeError(result.stdout + result.stderr)
        cls.base = 'http://127.0.0.1:%d' % cls.port

    @classmethod
    def tearDownClass(cls):
        try:
            health = json.loads(urllib.request.urlopen(cls.base + '/healthz', timeout=5).read().decode())
            os.kill(health['pid'], 15)
        except Exception:
            pass
        __import__('shutil').rmtree(cls.tmp, ignore_errors=True)

    def test_schema_when_disabled(self):
        with urllib.request.urlopen(self.base + '/api/update-check', timeout=5) as response:
            payload = json.loads(response.read().decode())
        self.assertEqual(sorted(payload), ['checked_at', 'current', 'has_update', 'latest', 'release_url'])
        self.assertEqual(payload['current'], '1.0.1')
        self.assertIsNone(payload['latest'])
        self.assertFalse(payload['has_update'])
        self.assertIsNone(payload['release_url'])
        self.assertIsNone(payload['checked_at'])
        health = json.loads(urllib.request.urlopen(self.base + '/healthz', timeout=5).read().decode())
        self.assertNotIn('has_update', health)
        listing = json.loads(urllib.request.urlopen(self.base + '/api/canvases', timeout=5).read().decode())
        self.assertNotIn('has_update', listing)


if __name__ == '__main__':
    unittest.main(verbosity=2)
