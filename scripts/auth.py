#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Shared-mode authentication for the Easy UI Canvas list service.

Python 3.9+ standard library only. Personal mode (UI_CANVAS_ADMIN_SECRET unset)
never opens this store. Secrets, cookies, and tokens are never logged.
"""
from __future__ import print_function

import base64
import hashlib
import hmac
import json
import os
import re
import secrets
import sqlite3
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import parse_qs, urlparse

ADMIN_SECRET_ENV = 'UI_CANVAS_ADMIN_SECRET'
ADMIN_SECRET_MIN = 16
PBKDF2_ITERATIONS = 600000
PBKDF2_SALT_BYTES = 16
ACCESS_TTL = 3600
REFRESH_TTL = 30 * 24 * 3600
DEVICE_TTL = 300
DEVICE_INTERVAL = 2
ACCESS_COOKIE = 'uic_access'
REFRESH_COOKIE = 'uic_refresh'
RATE_LIMIT_FAILS = 5
RATE_LIMIT_WINDOW = 60
USERNAME_RE = re.compile(r'^[^\x00-\x1f\x7f]{1,32}$')
USER_CODE_ALPHABET = 'ABCDEFGHJKLMNPQRSTUVWXYZ23456789'

_LOCK = threading.RLock()
_STATE = {
    'runtime': None,
    'secret': None,
    'hmac_key': None,
    'ready': False,
}
_RATE = {}
_DEVICES = {}


class AuthError(Exception):
    def __init__(self, message, status=400):
        super(AuthError, self).__init__(message)
        self.status = status
        self.message = message


def utcnow():
    return datetime.now(timezone.utc)


def iso(dt=None):
    value = dt or utcnow()
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc).isoformat()


def parse_iso(value):
    if not isinstance(value, str) or not value:
        return None
    text = value.replace('Z', '+00:00')
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def b64url(data):
    return base64.urlsafe_b64encode(data).decode('ascii').rstrip('=')


def b64url_decode(text):
    raw = str(text or '')
    pad = '=' * ((4 - len(raw) % 4) % 4)
    return base64.urlsafe_b64decode(raw + pad)


def sha256_hex(value):
    if isinstance(value, str):
        value = value.encode('utf-8')
    return hashlib.sha256(value).hexdigest()


def constant_equal(left, right):
    """Constant-time compare. Hash first so unequal lengths stay safe on Python 3.9."""
    a = hashlib.sha256(str(left).encode('utf-8')).digest()
    b = hashlib.sha256(str(right).encode('utf-8')).digest()
    return hmac.compare_digest(a, b)


def chmod_private(path):
    try:
        os.chmod(str(path), 0o600)
    except OSError:
        pass


def db_paths(runtime):
    root = Path(runtime)
    return (
        root / 'auth.sqlite',
        root / 'auth.sqlite-wal',
        root / 'auth.sqlite-shm',
        root / 'auth_secret',
    )


def enforce_db_mode(runtime):
    for path in db_paths(runtime):
        if path.exists():
            chmod_private(path)


def connect(runtime):
    path = Path(runtime) / 'auth.sqlite'
    con = sqlite3.connect(str(path), timeout=10, isolation_level=None)
    con.row_factory = sqlite3.Row
    con.execute('PRAGMA journal_mode=WAL')
    con.execute('PRAGMA foreign_keys=ON')
    con.execute('PRAGMA busy_timeout=5000')
    enforce_db_mode(runtime)
    return con


def init_schema(con):
    con.execute(
        'CREATE TABLE IF NOT EXISTS users ('
        'id TEXT PRIMARY KEY,'
        'username TEXT UNIQUE NOT NULL COLLATE NOCASE,'
        'password_hash TEXT NOT NULL,'
        'disabled INTEGER NOT NULL DEFAULT 0,'
        'token_version INTEGER NOT NULL DEFAULT 1,'
        'created_at TEXT NOT NULL)'
    )
    con.execute(
        'CREATE TABLE IF NOT EXISTS refresh_tokens ('
        'id TEXT PRIMARY KEY,'
        'token_hash TEXT UNIQUE NOT NULL,'
        'role TEXT NOT NULL,'
        'user_id TEXT,'
        'client_label TEXT NOT NULL DEFAULT \'\','
        'created_at TEXT NOT NULL,'
        'expires_at TEXT NOT NULL)'
    )


def load_or_create_hmac_key(runtime):
    path = Path(runtime) / 'auth_secret'
    if path.is_file():
        data = path.read_bytes()
        if len(data) >= 32:
            chmod_private(path)
            return data
    key = secrets.token_bytes(32)
    tmp = path.with_name('.auth_secret.tmp-' + str(os.getpid()))
    flags = os.O_WRONLY | os.O_CREAT | os.O_TRUNC
    fd = os.open(str(tmp), flags, 0o600)
    try:
        with os.fdopen(fd, 'wb') as handle:
            handle.write(key)
        os.replace(str(tmp), str(path))
    except Exception:
        try:
            tmp.unlink()
        except OSError:
            pass
        raise
    chmod_private(path)
    return key


def configured_admin_secret(env_lookup):
    """Non-empty admin secret, or None. env_lookup() returns the resolved string or None."""
    value = env_lookup()
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def shared_mode_enabled(env_lookup):
    return configured_admin_secret(env_lookup) is not None


def require_secret_length(secret):
    if secret is None:
        return
    if len(secret) < ADMIN_SECRET_MIN:
        raise AuthError(
            'UI_CANVAS_ADMIN_SECRET must be at least %d characters' % ADMIN_SECRET_MIN,
            500,
        )


def ensure_ready(runtime, secret):
    """Open the auth store for shared mode. Refuses a short admin secret."""
    require_secret_length(secret)
    runtime = Path(runtime)
    with _LOCK:
        if _STATE['ready'] and _STATE['runtime'] == str(runtime) and _STATE['secret'] == secret:
            enforce_db_mode(runtime)
            return
        runtime.mkdir(parents=True, exist_ok=True)
        key = load_or_create_hmac_key(runtime)
        con = connect(runtime)
        try:
            init_schema(con)
        finally:
            con.close()
        enforce_db_mode(runtime)
        _STATE['runtime'] = str(runtime)
        _STATE['secret'] = secret
        _STATE['hmac_key'] = key
        _STATE['ready'] = True


def reset_state_for_tests():
    with _LOCK:
        _STATE['runtime'] = None
        _STATE['secret'] = None
        _STATE['hmac_key'] = None
        _STATE['ready'] = False
        _RATE.clear()
        _DEVICES.clear()


def hmac_key():
    key = _STATE.get('hmac_key')
    if not key:
        raise AuthError('Shared-mode auth is not initialized', 500)
    return key


def hash_password(password, salt=None, iterations=PBKDF2_ITERATIONS):
    if not isinstance(password, str) or not password:
        raise AuthError('Password is required')
    if salt is None:
        salt = secrets.token_bytes(PBKDF2_SALT_BYTES)
    digest = hashlib.pbkdf2_hmac('sha256', password.encode('utf-8'), salt, iterations)
    return 'pbkdf2_sha256$%d$%s$%s' % (iterations, salt.hex(), digest.hex())


def verify_password(password, stored):
    if not isinstance(password, str) or not isinstance(stored, str):
        return False
    parts = stored.split('$')
    if len(parts) != 4 or parts[0] != 'pbkdf2_sha256':
        return False
    try:
        iterations = int(parts[1])
        salt = bytes.fromhex(parts[2])
        expected = bytes.fromhex(parts[3])
    except (TypeError, ValueError):
        return False
    if iterations < 1 or not salt or not expected:
        return False
    digest = hashlib.pbkdf2_hmac('sha256', password.encode('utf-8'), salt, iterations)
    return hmac.compare_digest(digest, expected)


def normalize_username(value):
    if not isinstance(value, str):
        raise AuthError('Username is required')
    name = value.strip()
    if not USERNAME_RE.fullmatch(name):
        raise AuthError('Username must be 1-32 characters with no control characters')
    return name


def public_user(row):
    if row is None:
        return None
    return {
        'id': row['id'],
        'username': row['username'],
        'disabled': bool(row['disabled']),
        'created_at': row['created_at'],
    }


def get_user_by_id(runtime, user_id):
    if not user_id:
        return None
    con = connect(runtime)
    try:
        return con.execute('SELECT * FROM users WHERE id=?', (user_id,)).fetchone()
    finally:
        con.close()


def get_user_by_name(runtime, username):
    con = connect(runtime)
    try:
        return con.execute('SELECT * FROM users WHERE username=?', (username,)).fetchone()
    finally:
        con.close()


def list_users(runtime):
    con = connect(runtime)
    try:
        rows = con.execute('SELECT * FROM users ORDER BY username COLLATE NOCASE').fetchall()
        return [public_user(row) for row in rows]
    finally:
        con.close()


def username_map(runtime):
    con = connect(runtime)
    try:
        rows = con.execute('SELECT id, username FROM users').fetchall()
        return {row['id']: row['username'] for row in rows}
    finally:
        con.close()


def create_user(runtime, username, password):
    name = normalize_username(username)
    if not isinstance(password, str) or not password:
        raise AuthError('Password is required')
    user_id = secrets.token_hex(16)
    stored = hash_password(password)
    created = iso()
    con = connect(runtime)
    try:
        try:
            con.execute(
                'INSERT INTO users (id, username, password_hash, disabled, token_version, created_at) '
                'VALUES (?, ?, ?, 0, 1, ?)',
                (user_id, name, stored, created),
            )
        except sqlite3.IntegrityError:
            raise AuthError('Username is already taken', 409)
        row = con.execute('SELECT * FROM users WHERE id=?', (user_id,)).fetchone()
        return public_user(row)
    finally:
        con.close()
        enforce_db_mode(runtime)


def set_user_password(runtime, user_id, password):
    if not isinstance(password, str) or not password:
        raise AuthError('Password is required')
    stored = hash_password(password)
    con = connect(runtime)
    try:
        row = con.execute('SELECT * FROM users WHERE id=?', (user_id,)).fetchone()
        if row is None:
            raise AuthError('User not found', 404)
        con.execute(
            'UPDATE users SET password_hash=?, token_version=token_version+1 WHERE id=?',
            (stored, user_id),
        )
        con.execute('DELETE FROM refresh_tokens WHERE user_id=?', (user_id,))
        return public_user(con.execute('SELECT * FROM users WHERE id=?', (user_id,)).fetchone())
    finally:
        con.close()
        enforce_db_mode(runtime)


def set_user_disabled(runtime, user_id, disabled):
    flag = 1 if disabled else 0
    con = connect(runtime)
    try:
        row = con.execute('SELECT * FROM users WHERE id=?', (user_id,)).fetchone()
        if row is None:
            raise AuthError('User not found', 404)
        if flag:
            con.execute(
                'UPDATE users SET disabled=1, token_version=token_version+1 WHERE id=?',
                (user_id,),
            )
            con.execute('DELETE FROM refresh_tokens WHERE user_id=?', (user_id,))
        else:
            con.execute('UPDATE users SET disabled=0 WHERE id=?', (user_id,))
        return public_user(con.execute('SELECT * FROM users WHERE id=?', (user_id,)).fetchone())
    finally:
        con.close()
        enforce_db_mode(runtime)


def issue_access_token(role, user_id, token_version):
    now = int(time.time())
    payload = {
        'role': role,
        'uid': user_id,
        'tv': int(token_version or 0),
        'exp': now + ACCESS_TTL,
        'iat': now,
        'jti': secrets.token_hex(8),
    }
    body = b64url(json.dumps(payload, separators=(',', ':'), sort_keys=True).encode('utf-8'))
    sig = b64url(hmac.new(hmac_key(), body.encode('ascii'), hashlib.sha256).digest())
    return 'v1.%s.%s' % (body, sig)


def parse_access_token(token):
    if not isinstance(token, str):
        return None
    parts = token.split('.')
    if len(parts) != 3 or parts[0] != 'v1':
        return None
    body, sig = parts[1], parts[2]
    expected = b64url(hmac.new(hmac_key(), body.encode('ascii'), hashlib.sha256).digest())
    if not hmac.compare_digest(sig, expected):
        return None
    try:
        payload = json.loads(b64url_decode(body).decode('utf-8'))
    except (ValueError, UnicodeDecodeError):
        return None
    if not isinstance(payload, dict):
        return None
    exp = payload.get('exp')
    if not isinstance(exp, int) or exp < int(time.time()):
        return None
    role = payload.get('role')
    if role not in ('user', 'admin'):
        return None
    return payload


def new_refresh_token():
    return secrets.token_urlsafe(32)


def store_refresh(runtime, raw, role, user_id, client_label):
    token_id = secrets.token_hex(16)
    created = utcnow()
    expires = created + timedelta(seconds=REFRESH_TTL)
    con = connect(runtime)
    try:
        con.execute(
            'INSERT INTO refresh_tokens (id, token_hash, role, user_id, client_label, created_at, expires_at) '
            'VALUES (?, ?, ?, ?, ?, ?, ?)',
            (token_id, sha256_hex(raw), role, user_id, client_label or '', iso(created), iso(expires)),
        )
    finally:
        con.close()
        enforce_db_mode(runtime)
    return token_id


def lookup_refresh(runtime, raw):
    if not raw:
        return None
    digest = sha256_hex(raw)
    con = connect(runtime)
    try:
        row = con.execute('SELECT * FROM refresh_tokens WHERE token_hash=?', (digest,)).fetchone()
        return row
    finally:
        con.close()


def delete_refresh_hash(runtime, digest):
    con = connect(runtime)
    try:
        con.execute('DELETE FROM refresh_tokens WHERE token_hash=?', (digest,))
    finally:
        con.close()
        enforce_db_mode(runtime)


def revoke_refresh(runtime, raw):
    if raw:
        delete_refresh_hash(runtime, sha256_hex(raw))


def revoke_user_refresh(runtime, user_id):
    con = connect(runtime)
    try:
        con.execute('DELETE FROM refresh_tokens WHERE user_id=?', (user_id,))
    finally:
        con.close()
        enforce_db_mode(runtime)


def issue_session(runtime, role, user_id, token_version, client_label):
    access = issue_access_token(role, user_id, token_version)
    refresh = new_refresh_token()
    store_refresh(runtime, refresh, role, user_id, client_label)
    return access, refresh


def cookie_header(name, value, max_age):
    parts = [
        '%s=%s' % (name, value),
        'HttpOnly',
        'SameSite=Lax',
        'Path=/',
        'Max-Age=%d' % int(max_age),
    ]
    return '; '.join(parts)


def clear_cookie_header(name):
    return '%s=; HttpOnly; SameSite=Lax; Path=/; Max-Age=0' % name


def session_cookies(access, refresh):
    return [
        cookie_header(ACCESS_COOKIE, access, ACCESS_TTL),
        cookie_header(REFRESH_COOKIE, refresh, REFRESH_TTL),
    ]


def cleared_cookies():
    return [clear_cookie_header(ACCESS_COOKIE), clear_cookie_header(REFRESH_COOKIE)]


def parse_cookies(header):
    found = {}
    if not header:
        return found
    for part in str(header).split(';'):
        if '=' not in part:
            continue
        name, value = part.split('=', 1)
        found[name.strip()] = value.strip()
    return found


def bearer_from_headers(headers):
    raw = headers.get('Authorization') if headers is not None else None
    if not isinstance(raw, str):
        return None
    bits = raw.split(None, 1)
    if len(bits) != 2 or bits[0].lower() != 'bearer':
        return None
    token = bits[1].strip()
    return token or None


def client_ip(handler):
    try:
        return handler.client_address[0]
    except Exception:
        return 'unknown'


def rate_limited(keys):
    now = time.time()
    with _LOCK:
        for key in keys:
            item = _RATE.get(key)
            if not item:
                continue
            fails, until = item
            if until and now < until:
                return True
            if until and now >= until:
                _RATE.pop(key, None)
        return False


def rate_fail(keys):
    now = time.time()
    with _LOCK:
        blocked = False
        for key in keys:
            fails, until = _RATE.get(key, (0, 0))
            if until and now < until:
                blocked = True
                continue
            fails += 1
            if fails >= RATE_LIMIT_FAILS:
                _RATE[key] = (fails, now + RATE_LIMIT_WINDOW)
                blocked = True
            else:
                _RATE[key] = (fails, 0)
        return blocked


def rate_ok(keys):
    with _LOCK:
        for key in keys:
            _RATE.pop(key, None)


def request_origin_ok(handler, require_present=False):
    """Same-origin check. Cookie writes require Origin or Referer matching Host."""
    host = handler.headers.get('Host') or ''
    origin = handler.headers.get('Origin')
    referer = handler.headers.get('Referer')
    site = handler.headers.get('Sec-Fetch-Site')
    if site and site not in ('same-origin', 'none'):
        return False
    source = origin or referer
    if not source:
        return not require_present
    try:
        parsed = urlparse(source)
    except ValueError:
        return False
    return parsed.netloc == host


def resolve_access(runtime, handler):
    """Return auth dict or None. Checks disabled + token_version for users."""
    token = bearer_from_headers(handler.headers)
    cookies = parse_cookies(handler.headers.get('Cookie'))
    from_cookie = False
    if not token:
        token = cookies.get(ACCESS_COOKIE)
        from_cookie = bool(token)
    if not token:
        return None
    payload = parse_access_token(token)
    if payload is None:
        return None
    role = payload.get('role')
    user_id = payload.get('uid')
    if role == 'admin':
        return {
            'authenticated': True,
            'role': 'admin',
            'user': None,
            'user_id': None,
            'token_version': payload.get('tv') or 0,
            'from_cookie': from_cookie and not bearer_from_headers(handler.headers),
            'access_token': token,
        }
    row = get_user_by_id(runtime, user_id)
    if row is None or int(row['disabled'] or 0) != 0:
        return None
    if int(row['token_version'] or 0) != int(payload.get('tv') or 0):
        return None
    return {
        'authenticated': True,
        'role': 'user',
        'user': public_user(row),
        'user_id': row['id'],
        'token_version': int(row['token_version']),
        'from_cookie': from_cookie and not bearer_from_headers(handler.headers),
        'access_token': token,
    }


def me_payload(shared, auth):
    if not shared:
        return {
            'shared_mode': False,
            'authenticated': False,
            'role': None,
            'user': None,
        }
    if not auth:
        return {
            'shared_mode': True,
            'authenticated': False,
            'role': None,
            'user': None,
        }
    return {
        'shared_mode': True,
        'authenticated': True,
        'role': auth['role'],
        'user': auth.get('user'),
    }


def login_user(runtime, username, password, client_label):
    name = normalize_username(username)
    row = get_user_by_name(runtime, name)
    dummy = 'pbkdf2_sha256$%d$%s$%s' % (PBKDF2_ITERATIONS, '00' * PBKDF2_SALT_BYTES, '00' * 32)
    stored = row['password_hash'] if row is not None else dummy
    ok = verify_password(password if isinstance(password, str) else '', stored)
    if row is None or not ok or int(row['disabled'] or 0) != 0:
        raise AuthError('Invalid username or password', 401)
    access, refresh = issue_session(runtime, 'user', row['id'], int(row['token_version']), client_label)
    return {
        'access_token': access,
        'refresh_token': refresh,
        'username': row['username'],
        'role': 'user',
        'user': public_user(row),
        'expires_in': ACCESS_TTL,
    }


def login_admin(runtime, secret, provided, client_label):
    if not constant_equal(provided or '', secret or ''):
        raise AuthError('Invalid admin secret', 401)
    access, refresh = issue_session(runtime, 'admin', None, 0, client_label)
    return {
        'access_token': access,
        'refresh_token': refresh,
        'username': 'admin',
        'role': 'admin',
        'user': None,
        'expires_in': ACCESS_TTL,
    }


def refresh_session(runtime, raw, client_label):
    row = lookup_refresh(runtime, raw)
    if row is None:
        raise AuthError('Invalid refresh token', 401)
    expires = parse_iso(row['expires_at'])
    delete_refresh_hash(runtime, row['token_hash'])
    if expires is None or expires <= utcnow():
        raise AuthError('Invalid refresh token', 401)
    role = row['role']
    user_id = row['user_id']
    token_version = 0
    username = 'admin'
    user = None
    if role == 'user':
        user_row = get_user_by_id(runtime, user_id)
        if user_row is None or int(user_row['disabled'] or 0) != 0:
            raise AuthError('Invalid refresh token', 401)
        token_version = int(user_row['token_version'])
        username = user_row['username']
        user = public_user(user_row)
    elif role != 'admin':
        raise AuthError('Invalid refresh token', 401)
    access, refresh = issue_session(runtime, role, user_id, token_version, client_label or row['client_label'])
    return {
        'access_token': access,
        'refresh_token': refresh,
        'username': username,
        'role': role,
        'user': user,
        'expires_in': ACCESS_TTL,
    }


def change_password(runtime, auth, current, new_password):
    if not auth or auth.get('role') != 'user' or not auth.get('user_id'):
        raise AuthError('Login required', 401)
    row = get_user_by_id(runtime, auth['user_id'])
    if row is None or int(row['disabled'] or 0) != 0:
        raise AuthError('Login required', 401)
    if not verify_password(current if isinstance(current, str) else '', row['password_hash']):
        raise AuthError('Current password is incorrect', 401)
    if not isinstance(new_password, str) or not new_password:
        raise AuthError('Password is required')
    set_user_password(runtime, row['id'], new_password)
    fresh = get_user_by_id(runtime, row['id'])
    access, refresh = issue_session(runtime, 'user', fresh['id'], int(fresh['token_version']), 'browser')
    return {
        'access_token': access,
        'refresh_token': refresh,
        'username': fresh['username'],
        'role': 'user',
        'user': public_user(fresh),
        'expires_in': ACCESS_TTL,
    }


def _purge_devices():
    now = time.time()
    dead = [key for key, item in _DEVICES.items() if item['expires'] <= now or item.get('consumed')]
    for key in dead:
        item = _DEVICES.get(key)
        if item and item['expires'] <= now - 30:
            _DEVICES.pop(key, None)
            code = item.get('user_code')
            if code:
                _DEVICES.pop('code:' + code, None)


def _new_user_code():
    chars = [secrets.choice(USER_CODE_ALPHABET) for _ in range(8)]
    return ''.join(chars[:4]) + '-' + ''.join(chars[4:])


def normalize_user_code(value):
    text = str(value or '').strip().upper().replace(' ', '')
    if '-' not in text and len(text) == 8:
        text = text[:4] + '-' + text[4:]
    return text


def device_start():
    with _LOCK:
        _purge_devices()
        device_code = secrets.token_urlsafe(32)
        user_code = _new_user_code()
        while ('code:' + user_code) in _DEVICES:
            user_code = _new_user_code()
        item = {
            'device_code': device_code,
            'user_code': user_code,
            'status': 'pending',
            'expires': time.time() + DEVICE_TTL,
            'user_id': None,
            'username': None,
            'consumed': False,
        }
        _DEVICES[device_code] = item
        _DEVICES['code:' + user_code] = item
        return {
            'device_code': device_code,
            'user_code': user_code,
            'verification_url': '/auth/device?code=' + user_code,
            'expires_in': DEVICE_TTL,
            'interval': DEVICE_INTERVAL,
        }


def device_lookup_user_code(user_code):
    code = normalize_user_code(user_code)
    with _LOCK:
        _purge_devices()
        item = _DEVICES.get('code:' + code)
        if item is None:
            return None
        if item['expires'] <= time.time():
            item['status'] = 'expired'
        return dict(item)


def device_decide(user_code, auth, approve):
    if not auth or auth.get('role') != 'user' or not auth.get('user_id'):
        raise AuthError('Login required', 401)
    code = normalize_user_code(user_code)
    with _LOCK:
        _purge_devices()
        item = _DEVICES.get('code:' + code)
        if item is None:
            raise AuthError('Unknown or expired code', 404)
        if item['expires'] <= time.time():
            item['status'] = 'expired'
            raise AuthError('Unknown or expired code', 404)
        if item['status'] != 'pending':
            raise AuthError('This code was already used', 409)
        if approve:
            item['status'] = 'approved'
            item['user_id'] = auth['user_id']
            item['username'] = (auth.get('user') or {}).get('username')
        else:
            item['status'] = 'denied'
        return {'status': item['status'], 'user_code': item['user_code']}


def device_poll(runtime, device_code):
    if not isinstance(device_code, str) or not device_code:
        raise AuthError('device_code is required')
    with _LOCK:
        _purge_devices()
        item = _DEVICES.get(device_code)
        if item is None:
            return {'status': 'expired'}
        if item['expires'] <= time.time() and item['status'] == 'pending':
            item['status'] = 'expired'
        status = item['status']
        if status == 'pending':
            return {'status': 'pending'}
        if status == 'denied':
            item['consumed'] = True
            return {'status': 'denied'}
        if status == 'expired':
            item['consumed'] = True
            return {'status': 'expired'}
        if status != 'approved' or item.get('consumed'):
            return {'status': 'expired'}
        user_id = item['user_id']
        username = item['username']
        item['consumed'] = True
        item['status'] = 'consumed'
    row = get_user_by_id(runtime, user_id)
    if row is None or int(row['disabled'] or 0) != 0:
        return {'status': 'denied'}
    access, refresh = issue_session(runtime, 'user', row['id'], int(row['token_version']), 'cli')
    return {
        'status': 'approved',
        'access_token': access,
        'refresh_token': refresh,
        'username': username or row['username'],
        'expires_in': ACCESS_TTL,
    }


def canvas_owner_id(meta):
    if not isinstance(meta, dict):
        return None
    value = meta.get('owner_id')
    if value is None or value == '':
        return None
    return str(value)


def can_see_canvas(auth, owner_id, locked):
    if not auth:
        return False
    if auth.get('role') == 'admin':
        return True
    if locked:
        return True
    return bool(auth.get('user_id') and owner_id == auth.get('user_id'))


def can_comment(auth):
    return bool(auth and auth.get('authenticated'))


def can_manage_canvas(auth, owner_id):
    if not auth:
        return False
    if auth.get('role') == 'admin':
        return True
    return bool(auth.get('user_id') and owner_id and owner_id == auth.get('user_id'))


def filter_records(records, auth, owner_of):
    shown = []
    for record in records:
        owner_id = owner_of(record)
        locked = record.get('locked') is True
        if can_see_canvas(auth, owner_id, locked):
            shown.append(record)
    return shown


def redact_log_text(text):
    if not isinstance(text, str):
        return text
    redacted = text
    for needle in ('Authorization:', 'Cookie:', 'password', 'access_token', 'refresh_token',
                   'UI_CANVAS_ADMIN_SECRET', 'uic_access', 'uic_refresh'):
        if needle.lower() in redacted.lower():
            return '[redacted request]'
    return redacted
