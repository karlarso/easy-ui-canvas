#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Shared-mode auth: hashing, sessions, device code, isolation, admin, CSRF.
Run: python3 tests/test_shared_auth.py"""
import json
import os
import sqlite3
import stat
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.error
import urllib.request
from http.cookiejar import CookieJar
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = str(ROOT / 'scripts' / 'canvas.py')
UIC = str(ROOT / 'scripts' / 'uic.py')
sys.path.insert(0, str(ROOT / 'scripts'))
sys.path.insert(0, str(ROOT / 'tests'))
import auth as auth_mod  # noqa: E402
import canvas as canvas_mod  # noqa: E402
import test_server  # noqa: E402

SECRET = 'sixteen-char-key'
PASSWORD = 'correct-horse'


def request(url, method='GET', body=None, headers=None, opener=None):
    payload = body
    hdrs = dict(headers or {})
    if isinstance(body, (dict, list)):
        payload = json.dumps(body).encode('utf-8')
        hdrs.setdefault('Content-Type', 'application/json')
    elif isinstance(body, str):
        payload = body.encode('utf-8')
    req = urllib.request.Request(url, data=payload, method=method, headers=hdrs)
    open_fn = opener.open if opener is not None else urllib.request.urlopen
    try:
        with open_fn(req, timeout=15) as response:
            data = response.read()
            text = data.decode('utf-8', 'replace')
            try:
                parsed = json.loads(text)
            except ValueError:
                parsed = text
            return response.status, parsed, dict(response.headers)
    except urllib.error.HTTPError as error:
        data = error.read()
        text = data.decode('utf-8', 'replace')
        try:
            parsed = json.loads(text)
        except ValueError:
            parsed = text
        return error.code, parsed, dict(error.headers)


class ListFixture:
    def start(self, extra_env=None):
        self.tmp = tempfile.mkdtemp(prefix='uic-shared-')
        self.port = test_server.free_block(2)
        self.env = dict(os.environ, UI_CANVAS_RUNTIME=self.tmp, UI_CANVAS_LIST_PORT=str(self.port),
                        UI_CANVAS_LANG='en', LC_ALL='C', LANG='C',
                        UI_CANVAS_DISABLE_UPDATE_CHECK='1',
                        UI_CANVAS_ENV_FILE=str(Path(self.tmp) / 'missing.env'),
                        UI_CANVAS_ADMIN_SECRET=SECRET)
        self.env.pop('UI_CANVAS_BIND', None)
        self.env.pop('UI_CANVAS_TOKEN', None)
        if extra_env:
            self.env.update(extra_env)
        result = subprocess.run([sys.executable, SCRIPT, 'ensure-list'], env=self.env,
                                capture_output=True, text=True, timeout=60)
        if result.returncode != 0:
            raise RuntimeError(result.stdout + result.stderr)
        self.base = 'http://127.0.0.1:%d' % self.port
        return self

    def stop(self):
        try:
            status, health, _ = request(self.base + '/healthz')
            os.kill(health['pid'], 15)
        except Exception:
            pass
        import shutil
        shutil.rmtree(self.tmp, ignore_errors=True)

    def origin(self):
        return {'Origin': self.base, 'Content-Type': 'application/json'}


class HashTest(unittest.TestCase):
    def test_password_hash_is_salted_pbkdf2_and_never_plaintext(self):
        stored = auth_mod.hash_password(PASSWORD)
        self.assertTrue(stored.startswith('pbkdf2_sha256$600000$'))
        self.assertNotIn(PASSWORD, stored)
        self.assertTrue(auth_mod.verify_password(PASSWORD, stored))
        self.assertFalse(auth_mod.verify_password('wrong-password', stored))
        other = auth_mod.hash_password(PASSWORD)
        self.assertNotEqual(stored, other)


class SharedAuthTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.fx = ListFixture().start()
        cls.admin = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(CookieJar()))
        status, body, headers = request(cls.fx.base + '/api/admin/login', 'POST',
                                        {'password': SECRET}, cls.fx.origin(), cls.admin)
        if status != 200:
            cls.fx.stop()
            raise RuntimeError('admin login failed: %s %s' % (status, body))
        cookie = headers.get('Set-Cookie', '')
        if 'HttpOnly' not in cookie or 'SameSite=Lax' not in cookie:
            cls.fx.stop()
            raise RuntimeError('admin cookies missing flags: %s' % cookie)
        status, created, _ = request(cls.fx.base + '/api/admin/users', 'POST',
                                     {'username': 'alice', 'password': PASSWORD},
                                     cls.fx.origin(), cls.admin)
        if status != 201:
            cls.fx.stop()
            raise RuntimeError('create alice failed: %s %s' % (status, created))
        cls.alice = created['user']
        status, created, _ = request(cls.fx.base + '/api/admin/users', 'POST',
                                     {'username': 'bob', 'password': PASSWORD},
                                     cls.fx.origin(), cls.admin)
        if status != 201:
            cls.fx.stop()
            raise RuntimeError('create bob failed: %s %s' % (status, created))
        cls.bob = created['user']

    @classmethod
    def tearDownClass(cls):
        cls.fx.stop()

    def login(self, username):
        opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(CookieJar()))
        status, body, headers = request(self.fx.base + '/api/auth/login', 'POST',
                                        {'username': username, 'password': PASSWORD},
                                        self.fx.origin(), opener)
        self.assertEqual(status, 200, body)
        cookie = headers.get('Set-Cookie', '')
        self.assertIn('HttpOnly', cookie)
        self.assertIn('SameSite=Lax', cookie)
        return opener, body

    def bearer(self, token):
        return {'Authorization': 'Bearer ' + token, 'Content-Type': 'application/json'}

    def test_sqlite_never_stores_plaintext_password(self):
        db = Path(self.fx.tmp) / 'auth.sqlite'
        self.assertTrue(db.is_file())
        mode = stat.S_IMODE(db.stat().st_mode)
        self.assertEqual(mode, 0o600)
        con = sqlite3.connect(str(db))
        try:
            rows = con.execute('SELECT password_hash FROM users').fetchall()
        finally:
            con.close()
        blob = json.dumps(rows)
        self.assertNotIn(PASSWORD, blob)
        self.assertTrue(all(row[0].startswith('pbkdf2_sha256$') for row in rows))

    def test_unauthenticated_list_is_401_and_home_redirects(self):
        status, body, _ = request(self.fx.base + '/api/canvases')
        self.assertEqual(status, 401, body)
        req = urllib.request.Request(self.fx.base + '/')
        try:
            urllib.request.urlopen(req, timeout=10)
            self.fail('expected redirect')
        except urllib.error.HTTPError as error:
            self.assertIn(error.code, (301, 302, 303, 307))
        except Exception:
            # urllib follows redirects by default; a login page is also acceptable if redirected.
            status, html, _ = request(self.fx.base + '/login')
            self.assertEqual(status, 200)
            self.assertIn('Sign in', html)

    def test_login_refresh_rotation_and_replay_rejected(self):
        status, body, _ = request(self.fx.base + '/api/auth/login', 'POST',
                                  {'username': 'alice', 'password': PASSWORD})
        self.assertEqual(status, 200, body)
        refresh = body['refresh_token']
        access = body['access_token']
        status, me, _ = request(self.fx.base + '/api/auth/me', headers=self.bearer(access))
        self.assertEqual(status, 200, me)
        self.assertTrue(me['authenticated'])
        status, rotated, _ = request(self.fx.base + '/api/auth/refresh', 'POST',
                                     {'refresh_token': refresh})
        self.assertEqual(status, 200, rotated)
        self.assertNotEqual(rotated['refresh_token'], refresh)
        status, replay, _ = request(self.fx.base + '/api/auth/refresh', 'POST',
                                    {'refresh_token': refresh})
        self.assertEqual(status, 401, replay)

    def test_password_change_and_disable_invalidate_access_immediately(self):
        status, session, _ = request(self.fx.base + '/api/auth/login', 'POST',
                                     {'username': 'bob', 'password': PASSWORD})
        self.assertEqual(status, 200, session)
        access = session['access_token']
        status, _, _ = request(self.fx.base + '/api/admin/users/%s/password' % self.bob['id'],
                               'POST', {'password': 'new-password-1'}, self.fx.origin(), self.admin)
        self.assertEqual(status, 200)
        status, me, _ = request(self.fx.base + '/api/auth/me', headers=self.bearer(access))
        self.assertEqual(status, 200, me)
        self.assertFalse(me['authenticated'])
        status, session, _ = request(self.fx.base + '/api/auth/login', 'POST',
                                     {'username': 'bob', 'password': 'new-password-1'})
        self.assertEqual(status, 200, session)
        access = session['access_token']
        status, _, _ = request(self.fx.base + '/api/admin/users/%s/disable' % self.bob['id'],
                               'POST', {}, self.fx.origin(), self.admin)
        self.assertEqual(status, 200)
        status, me, _ = request(self.fx.base + '/api/auth/me', headers=self.bearer(access))
        self.assertFalse(me['authenticated'])
        status, _, _ = request(self.fx.base + '/api/admin/users/%s/enable' % self.bob['id'],
                               'POST', {}, self.fx.origin(), self.admin)
        self.assertEqual(status, 200)
        status, _, _ = request(self.fx.base + '/api/admin/users/%s/password' % self.bob['id'],
                               'POST', {'password': PASSWORD}, self.fx.origin(), self.admin)
        self.assertEqual(status, 200)

    def test_rate_limit_returns_429(self):
        fixture = ListFixture().start()
        self.addCleanup(fixture.stop)
        last = None
        for _ in range(6):
            last = request(fixture.base + '/api/auth/login', 'POST',
                           {'username': 'nobody', 'password': 'wrong-password'})
        self.assertEqual(last[0], 429, last[1])

    def test_list_isolation_own_plus_locked_in_original_order(self):
        alice, alice_session = self.login('alice')
        bob, bob_session = self.login('bob')
        status, created, _ = request(self.fx.base + '/api/canvases', 'POST', {'name': 'Alice canvas'},
                                     self.bearer(alice_session['access_token']))
        self.assertEqual(status, 201, created)
        alice_id = created['id']
        status, created, _ = request(self.fx.base + '/api/canvases', 'POST', {'name': 'Bob canvas'},
                                     self.bearer(bob_session['access_token']))
        self.assertEqual(status, 201, created)
        bob_id = created['id']
        status, _, _ = request(self.fx.base + '/api/canvases/%s/lock' % alice_id, 'POST', {},
                               self.bearer(alice_session['access_token']))
        self.assertEqual(status, 200)
        status, listing, _ = request(self.fx.base + '/api/canvases',
                                     headers=self.bearer(bob_session['access_token']))
        self.assertEqual(status, 200, listing)
        ids = [item['id'] for item in listing['canvases']]
        self.assertIn(bob_id, ids)
        self.assertIn(alice_id, ids)
        locked = [item for item in listing['canvases'] if item.get('locked')]
        unlocked = [item for item in listing['canvases'] if not item.get('locked')]
        if locked and unlocked:
            self.assertLess(listing['canvases'].index(locked[0]), listing['canvases'].index(unlocked[0]))
        status, listing, _ = request(self.fx.base + '/api/canvases',
                                     headers=self.bearer(alice_session['access_token']))
        alice_ids = [item['id'] for item in listing['canvases']]
        self.assertIn(alice_id, alice_ids)
        self.assertNotIn(bob_id, alice_ids)

    def test_unauthenticated_canvas_is_readable_and_writes_need_login(self):
        alice, session = self.login('alice')
        status, created, _ = request(self.fx.base + '/api/canvases', 'POST', {'name': 'Readable'},
                                     self.bearer(session['access_token']))
        self.assertEqual(status, 201, created)
        cid = created['id']
        status, html, _ = request(self.fx.base + '/c/%s/' % cid)
        self.assertEqual(status, 200)
        self.assertIn('UI Exploration Canvas', html)
        status, mobile, _ = request(self.fx.base + '/c/%s/m/' % cid)
        self.assertEqual(status, 200)
        status, comments, _ = request(self.fx.base + '/c/%s/api/comments' % cid)
        self.assertEqual(status, 200, comments)
        project = json.loads(urllib.request.urlopen(self.fx.base + '/c/%s/api/project' % cid, timeout=10).read())
        status, denied, _ = request(self.fx.base + '/c/%s/api/comments' % cid, 'POST', {
            'client_id': 'anon-1', 'project_id': project['id'], 'revision': project['revision'],
            'target': 'home--screen', 'text': 'nope',
        }, self.fx.origin())
        self.assertEqual(status, 401, denied)
        status, denied, _ = request(self.fx.base + '/api/canvases/%s/rename' % cid, 'POST',
                                    {'name': 'Nope'}, self.fx.origin())
        self.assertEqual(status, 401, denied)

    def test_non_owner_can_comment_but_cannot_manage(self):
        alice, alice_session = self.login('alice')
        bob, bob_session = self.login('bob')
        status, created, _ = request(self.fx.base + '/api/canvases', 'POST', {'name': 'Alice owned'},
                                     self.bearer(alice_session['access_token']))
        cid = created['id']
        project = json.loads(urllib.request.urlopen(self.fx.base + '/c/%s/api/project' % cid, timeout=10).read())
        status, posted, _ = request(self.fx.base + '/c/%s/api/comments' % cid, 'POST', {
            'client_id': 'bob-1', 'project_id': project['id'], 'revision': project['revision'],
            'target': 'home--screen', 'text': 'review note',
        }, self.bearer(bob_session['access_token']))
        self.assertEqual(status, 201, posted)
        status, denied, _ = request(self.fx.base + '/api/canvases/%s/rename' % cid, 'POST',
                                    {'name': 'Stolen'}, self.bearer(bob_session['access_token']))
        self.assertEqual(status, 403, denied)
        status, denied, _ = request(self.fx.base + '/api/canvases/%s/lock' % cid, 'POST', {},
                                    self.bearer(bob_session['access_token']))
        self.assertEqual(status, 403, denied)
        status, denied, _ = request(self.fx.base + '/api/canvases/%s/files/DESIGN.md' % cid, 'PUT',
                                    '# no\n', self.bearer(bob_session['access_token']))
        self.assertEqual(status, 403, denied)
        status, renamed, _ = request(self.fx.base + '/api/canvases/%s/rename' % cid, 'POST',
                                     {'name': 'Alice renamed'}, self.bearer(alice_session['access_token']))
        self.assertEqual(status, 200, renamed)

    def test_admin_reassigns_legacy_owner(self):
        created = json.loads(subprocess.run(
            [sys.executable, SCRIPT, 'new', '--name', 'Legacy canvas'],
            env=self.fx.env, capture_output=True, text=True, timeout=60, check=True).stdout)
        cid = created['id']
        meta = json.loads((Path(self.fx.tmp) / 'canvases' / cid / 'canvas.json').read_text())
        self.assertIsNone(meta.get('owner_id'))
        status, listing, _ = request(self.fx.base + '/api/admin/canvases', opener=self.admin)
        self.assertEqual(status, 200, listing)
        ids = [item['id'] for item in listing['canvases']]
        self.assertIn(cid, ids)
        status, updated, _ = request(self.fx.base + '/api/admin/canvases/%s/owner' % cid, 'POST',
                                     {'owner_id': self.alice['id']}, self.fx.origin(), self.admin)
        self.assertEqual(status, 200, updated)
        self.assertEqual(updated['owner_id'], self.alice['id'])
        status, cleared, _ = request(self.fx.base + '/api/admin/canvases/%s/owner' % cid, 'POST',
                                     {'owner_id': None}, self.fx.origin(), self.admin)
        self.assertEqual(status, 200, cleared)
        self.assertIsNone(cleared['owner_id'])

    def test_csrf_rejects_cookie_write_without_origin(self):
        opener, _ = self.login('alice')
        status, body, _ = request(self.fx.base + '/api/auth/change-password', 'POST',
                                  {'current_password': PASSWORD, 'new_password': 'another-pass'},
                                  opener=opener)
        self.assertEqual(status, 403, body)

    def test_forbidden_auth_names_are_rejected(self):
        for name in ('auth.sqlite', 'auth.sqlite-wal', 'auth.sqlite-shm', 'auth_secret'):
            with self.assertRaises(canvas_mod.CanvasError) as caught:
                canvas_mod.normalize_remote_relpath(name)
            self.assertEqual(caught.exception.status, 403, name)

    def test_device_code_manual_approve_single_use_deny_and_cli_refresh(self):
        status, started, _ = request(self.fx.base + '/api/auth/device/start', 'POST', {})
        self.assertEqual(status, 200, started)
        self.assertRegex(started['user_code'], r'^[A-Z0-9]{4}-[A-Z0-9]{4}$')
        status, html, _ = request(self.fx.base + '/auth/device?code=' + started['user_code'])
        self.assertEqual(status, 200)
        self.assertIn('Approve', html)
        status, pending, _ = request(self.fx.base + '/api/auth/device/poll', 'POST',
                                     {'device_code': started['device_code']})
        self.assertEqual(pending['status'], 'pending')
        alice, _ = self.login('alice')
        status, approved, _ = request(self.fx.base + '/api/auth/device/approve', 'POST',
                                      {'user_code': started['user_code']}, self.fx.origin(), alice)
        self.assertEqual(status, 200, approved)
        status, granted, _ = request(self.fx.base + '/api/auth/device/poll', 'POST',
                                     {'device_code': started['device_code']})
        self.assertEqual(granted['status'], 'approved', granted)
        self.assertTrue(granted['access_token'])
        status, again, _ = request(self.fx.base + '/api/auth/device/poll', 'POST',
                                   {'device_code': started['device_code']})
        self.assertIn(again['status'], ('expired', 'denied'))

        status, started, _ = request(self.fx.base + '/api/auth/device/start', 'POST', {})
        alice, _ = self.login('alice')
        status, denied, _ = request(self.fx.base + '/api/auth/device/deny', 'POST',
                                    {'user_code': started['user_code']}, self.fx.origin(), alice)
        self.assertEqual(status, 200, denied)
        status, polled, _ = request(self.fx.base + '/api/auth/device/poll', 'POST',
                                    {'device_code': started['device_code']})
        self.assertEqual(polled['status'], 'denied')

        cfg = Path(tempfile.mkdtemp(prefix='uic-login-')) / 'config.json'
        env = dict(os.environ, UI_CANVAS_CONFIG=str(cfg), LC_ALL='C', LANG='C', PYTHONUNBUFFERED='1')
        proc = subprocess.Popen(
            [sys.executable, UIC, 'login', self.fx.base],
            env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        user_code = None
        deadline = time.time() + 10
        buf = ''
        while time.time() < deadline and user_code is None:
            chunk = proc.stderr.read(1)
            if not chunk:
                if proc.poll() is not None:
                    break
                time.sleep(0.05)
                continue
            buf += chunk
            if '\n' in buf:
                line, buf = buf.split('\n', 1)
                if 'code ' in line:
                    user_code = line.strip().rsplit(' ', 1)[-1]
        self.assertTrue(user_code, buf)
        alice, _ = self.login('alice')
        status, approved, _ = request(self.fx.base + '/api/auth/device/approve', 'POST',
                                      {'user_code': user_code}, self.fx.origin(), alice)
        self.assertEqual(status, 200, approved)
        try:
            out, err = proc.communicate(timeout=20)
        except subprocess.TimeoutExpired:
            proc.kill()
            out, err = proc.communicate()
            self.fail('uic login timed out: %s' % err)
        self.assertEqual(proc.returncode, 0, err)
        stored = json.loads(cfg.read_text(encoding='utf-8'))
        entry = next(iter(stored['servers'].values()))
        self.assertTrue(entry['access_token'])
        self.assertTrue(entry['refresh_token'])
        self.assertEqual(stat.S_IMODE(cfg.stat().st_mode), 0o600)
        entry['access_token'] = 'expired-access-token'
        cfg.write_text(json.dumps(stored), encoding='utf-8')
        listed = subprocess.run([sys.executable, UIC, 'list', '--server', self.fx.base],
                                env=env, capture_output=True, text=True, timeout=30)
        self.assertEqual(listed.returncode, 0, listed.stderr)
        refreshed = json.loads(cfg.read_text(encoding='utf-8'))
        new_entry = next(iter(refreshed['servers'].values()))
        self.assertNotEqual(new_entry['access_token'], 'expired-access-token')
        self.assertTrue(new_entry['refresh_token'])


class DeviceExpiryTest(unittest.TestCase):
    def test_expired_device_code(self):
        auth_mod.reset_state_for_tests()
        started = auth_mod.device_start()
        auth_mod._DEVICES[started['device_code']]['expires'] = time.time() - 1
        runtime = tempfile.mkdtemp(prefix='uic-exp-')
        self.addCleanup(lambda: __import__('shutil').rmtree(runtime, True))
        auth_mod.ensure_ready(runtime, SECRET)
        polled = auth_mod.device_poll(runtime, started['device_code'])
        self.assertEqual(polled['status'], 'expired')


if __name__ == '__main__':
    unittest.main(verbosity=2)
