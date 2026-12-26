#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Unified Easy UI Canvas CLI for local directories and remote list servers.

Python 3.9+ standard library only. This file has no import dependency on other
repository files, so a client-only teammate can copy it and run it alone.
"""
from __future__ import print_function

import argparse
import json
import os
import shutil
import sqlite3
import sys
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlparse
from urllib.request import Request, urlopen

CONFIG_ENV = 'UI_CANVAS_CONFIG'
RUNTIME_ENV = 'UI_CANVAS_RUNTIME'
DEFAULT_CONFIG = Path.home() / '.config' / 'easy-ui-canvas' / 'config.json'
FILE_LIMIT = 8 * 1024 * 1024
NAME_MAX = 100
ROOT_FILES = ('project.json', 'DESIGN.md')
CONTENT_DIRS = ('frames', 'media')
FORBIDDEN_NAMES = (
    'canvas.json', 'comments.json', 'snapshots', 'runtime', 'logs', '.env',
    'auth.sqlite', 'auth.sqlite-wal', 'auth.sqlite-shm', 'auth_secret',
)
DEFAULT_HOME_HTML = (
    '<main data-ui-id="hero" data-ui-label="Home">Untitled canvas</main>\n'
)
STATES = ('pending', 'changed', 'discussion')


class UicError(Exception):
    def __init__(self, message, status=1):
        super(UicError, self).__init__(message)
        self.status = status


def now():
    return datetime.now(timezone.utc).isoformat()


def emit(value):
    sys.stdout.write(json.dumps(value, ensure_ascii=False, indent=2) + '\n')


def fail(message, code=1):
    sys.stderr.write(str(message) + '\n')
    raise SystemExit(code)


def config_path(override=None):
    raw = override or os.environ.get(CONFIG_ENV) or str(DEFAULT_CONFIG)
    return Path(raw).expanduser()


def empty_config():
    return {'default_server': None, 'servers': {}}


def load_config(path):
    path = Path(path)
    if not path.is_file():
        return empty_config()
    try:
        data = json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError) as error:
        raise UicError('Cannot read config %s: %s' % (path, error))
    if not isinstance(data, dict):
        raise UicError('Config must be a JSON object')
    servers = data.get('servers')
    if servers is None:
        servers = {}
    if not isinstance(servers, dict):
        raise UicError('Config servers must be an object')
    cleaned = {}
    for name, entry in servers.items():
        if not isinstance(name, str) or not name.strip():
            continue
        if not isinstance(entry, dict):
            continue
        url = entry.get('url')
        access = entry.get('access_token')
        refresh = entry.get('refresh_token')
        username = entry.get('username')
        cleaned[name] = {
            'url': url if isinstance(url, str) else '',
            'access_token': access if isinstance(access, str) else '',
            'refresh_token': refresh if isinstance(refresh, str) else '',
            'username': username if isinstance(username, str) else '',
        }
    default = data.get('default_server')
    if default is not None and not isinstance(default, str):
        default = None
    return {'default_server': default, 'servers': cleaned}


def save_config(path, data):
    path = Path(path)
    parent = path.parent
    parent.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(str(parent), 0o700)
    except OSError:
        pass
    payload = {
        'default_server': data.get('default_server'),
        'servers': data.get('servers') or {},
    }
    tmp = path.with_name('.' + path.name + '.tmp-' + str(os.getpid()))
    flags = os.O_WRONLY | os.O_CREAT | os.O_TRUNC
    fd = os.open(str(tmp), flags, 0o600)
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as handle:
            json.dump(payload, handle, ensure_ascii=False, indent=2)
            handle.write('\n')
        os.replace(str(tmp), str(path))
    except Exception:
        try:
            tmp.unlink()
        except OSError:
            pass
        raise
    os.chmod(str(path), 0o600)
    try:
        os.chmod(str(parent), 0o700)
    except OSError:
        pass


def mask_token(token):
    if not token:
        return ''
    text = str(token)
    if len(text) <= 4:
        return '****'
    return text[:2] + '…' + text[-2:]


def server_entry(url='', access_token='', refresh_token='', username=''):
    return {
        'url': url or '',
        'access_token': access_token or '',
        'refresh_token': refresh_token or '',
        'username': username or '',
    }


def normalize_origin(url):
    """Return scheme://host[:port] with a lowercased scheme and host.

    Default ports (80 for http, 443 for https) are omitted so equivalent URLs match.
    """
    if not isinstance(url, str) or not url.strip():
        raise UicError('Missing server URL')
    parsed = urlparse(url.strip())
    scheme = (parsed.scheme or '').lower()
    if scheme not in ('http', 'https'):
        raise UicError('Server URL must start with http:// or https://')
    host = parsed.hostname
    if not host:
        raise UicError('Server URL is missing a host')
    host = host.lower()
    if ':' in host and not host.startswith('['):
        host = '[' + host + ']'
    port = parsed.port
    default_port = 443 if scheme == 'https' else 80
    if port and port != default_port:
        return '%s://%s:%d' % (scheme, host, port)
    return '%s://%s' % (scheme, host)


def origin_of_server_url(url):
    return normalize_origin(url)


def match_server(config, origin):
    """Return (name, entry) whose stored URL origin equals `origin`, or (None, None)."""
    wanted = normalize_origin(origin)
    for name, entry in (config.get('servers') or {}).items():
        stored = entry.get('url') or ''
        if not stored:
            continue
        try:
            if origin_of_server_url(stored) == wanted:
                return name, entry
        except UicError:
            continue
    return None, None


def resolve_named_server(config, name_or_url):
    if not name_or_url:
        return None
    text = str(name_or_url).strip()
    if text.startswith('http://') or text.startswith('https://'):
        origin = normalize_origin(text)
        matched_name, matched = match_server(config, origin)
        token = (matched or {}).get('access_token') if matched else ''
        return {'name': matched_name, 'origin': origin, 'token': token or '',
                'refresh_token': (matched or {}).get('refresh_token') or '',
                'username': (matched or {}).get('username') or ''}
    servers = config.get('servers') or {}
    if text not in servers:
        raise UicError('Unknown server %r. Use uic config set first.' % text)
    entry = servers[text]
    origin = origin_of_server_url(entry.get('url') or '')
    return {'name': text, 'origin': origin, 'token': entry.get('access_token') or '',
            'refresh_token': entry.get('refresh_token') or '',
            'username': entry.get('username') or ''}


def token_for_origin(config, origin, args=None):
    """Pick an access token for this origin. Never send another server's token."""
    _name, entry = match_server(config, origin)
    if entry and entry.get('access_token'):
        return entry.get('access_token')
    return None


def default_remote(config, args):
    server = getattr(args, 'server', None)
    if server:
        return resolve_named_server(config, server)
    default = config.get('default_server')
    if default:
        return resolve_named_server(config, default)
    return None


def looks_like_url(value):
    text = str(value or '')
    return text.startswith('http://') or text.startswith('https://')


def parse_canvas_url(url):
    parsed = urlparse(url.strip())
    origin = normalize_origin(url)
    parts = [part for part in (parsed.path or '').split('/') if part]
    cid = None
    if len(parts) >= 2 and parts[0] == 'c':
        cid = parts[1]
    elif len(parts) == 1 and parts[0] not in ('api', 'healthz', 'agent', 'agent.md'):
        cid = parts[0]
    if cid and cid.startswith('#'):
        cid = cid[1:]
    return origin, cid


def looks_like_canvas_id(value):
    text = str(value or '').strip()
    if text.startswith('#'):
        text = text[1:]
    if not text:
        return False
    if text.isdigit():
        return True
    if len(text) == 6 and all(ch.isalnum() and ch.islower() or ch.isdigit() for ch in text):
        return True
    return False


def local_runtime_dir(args):
    raw = getattr(args, 'dir', None) or os.environ.get(RUNTIME_ENV) or '~/ui-canvas-runtime'
    return Path(raw).expanduser()


def is_canvas_dir(path):
    path = Path(path)
    return path.is_dir() and ((path / 'project.json').is_file() or (path / 'canvas.json').is_file())


def is_runtime_dir(path):
    path = Path(path)
    return path.is_dir() and (path / 'canvases').is_dir()


class Target(object):
    def __init__(self, kind, origin=None, canvas_id=None, path=None, token=None, url=None):
        self.kind = kind
        self.origin = origin
        self.canvas_id = canvas_id
        self.path = Path(path) if path is not None else None
        self.token = token
        self.url = url


def resolve_target(raw, config, args, need_canvas=True):
    text = str(raw or '').strip()
    if not text:
        raise UicError('Missing canvas target')
    if looks_like_url(text):
        origin, cid = parse_canvas_url(text)
        if need_canvas and not cid:
            raise UicError('Remote canvas URL must include /c/<id>')
        token = token_for_origin(config, origin, args)
        url = origin + ('/c/%s/' % cid if cid else '/')
        target = Target('remote', origin=origin, canvas_id=cid, token=token, url=url)
        target.config = config
        target.args = args
        return target
    path = Path(text).expanduser()
    if path.exists() or (not looks_like_canvas_id(text) and ('/' in text or text in ('.', '..'))):
        resolved = path.resolve() if path.exists() else path
        if is_canvas_dir(resolved) or resolved.is_dir():
            return Target('local', path=resolved)
        raise UicError('Local canvas directory not found: %s' % text)
    if looks_like_canvas_id(text):
        cid = text[1:] if text.startswith('#') else text
        remote = default_remote(config, args)
        if remote is None:
            local = local_runtime_dir(args)
            candidate = local / 'canvases' / cid
            if is_canvas_dir(candidate):
                return Target('local', path=candidate.resolve())
            raise UicError('Pass a canvas URL, a local directory, or --server with a canvas id')
        token = remote.get('token') or token_for_origin(config, remote['origin'], args)
        url = remote['origin'] + '/c/%s/' % cid
        target = Target('remote', origin=remote['origin'], canvas_id=cid, token=token, url=url)
        target.config = config
        target.args = args
        return target
    raise UicError('Unrecognized canvas target: %s' % text)


def persist_tokens(config, args, origin, access_token, refresh_token, username):
    path = config_path(getattr(args, 'config', None) if args is not None else None)
    data = load_config(path)
    name, entry = match_server(data, origin)
    servers = dict(data.get('servers') or {})
    if name is None:
        name = origin
        entry = server_entry(url=origin)
    updated = server_entry(
        url=(entry or {}).get('url') or origin,
        access_token=access_token or '',
        refresh_token=refresh_token or '',
        username=username or '',
    )
    servers[name] = updated
    data['servers'] = servers
    if not data.get('default_server'):
        data['default_server'] = name
    save_config(path, data)
    config['servers'] = servers
    config['default_server'] = data.get('default_server')
    return updated


def refresh_access(origin, config, args):
    _name, entry = match_server(config, origin)
    refresh = (entry or {}).get('refresh_token') or ''
    if not refresh:
        raise UicError('Login required. Run uic login %s' % origin, 401)
    status, body, _headers = http_request(
        'POST', origin + '/api/auth/refresh', body={'refresh_token': refresh})
    if not isinstance(body, dict) or not body.get('access_token'):
        raise UicError('Login required. Run uic login %s' % origin, 401)
    persist_tokens(config, args, origin, body.get('access_token'), body.get('refresh_token'),
                   body.get('username') or (entry or {}).get('username'))
    return body.get('access_token')


def origin_of_url(url):
    return normalize_origin(url)


def http_request(method, url, token=None, body=None, content_type=None, raw=False,
                 config=None, args=None, retried=False):
    headers = {'Accept-Encoding': 'identity', 'User-Agent': 'uic/1'}
    data = body
    if isinstance(body, (dict, list)):
        data = json.dumps(body).encode('utf-8')
        headers['Content-Type'] = 'application/json'
    elif isinstance(body, str):
        data = body.encode('utf-8')
        headers['Content-Type'] = content_type or 'text/plain; charset=utf-8'
    elif isinstance(body, (bytes, bytearray)):
        data = bytes(body)
        if content_type:
            headers['Content-Type'] = content_type
    if token:
        headers['Authorization'] = 'Bearer ' + token
    request = Request(url, data=data, method=method, headers=headers)
    try:
        with urlopen(request, timeout=30) as response:
            payload = response.read()
            status = response.status
            resp_headers = dict(response.headers)
    except HTTPError as error:
        payload = error.read()
        status = error.code
        resp_headers = dict(error.headers or {})
        if status == 401 and not retried and config is not None:
            try:
                origin = origin_of_url(url)
                new_token = refresh_access(origin, config, args)
            except UicError:
                message = _error_message(payload, status)
                raise UicError(message, status)
            return http_request(method, url, token=new_token, body=body, content_type=content_type,
                                raw=raw, config=config, args=args, retried=True)
        message = _error_message(payload, status)
        raise UicError(message, status)
    except URLError as error:
        raise UicError('Request failed: %s' % error.reason)
    if raw:
        return status, payload, resp_headers
    if not payload:
        return status, None, resp_headers
    text = payload.decode('utf-8', 'replace')
    try:
        return status, json.loads(text), resp_headers
    except ValueError:
        return status, text, resp_headers


def _error_message(payload, status):
    text = payload.decode('utf-8', 'replace') if payload else ''
    try:
        data = json.loads(text)
        if isinstance(data, dict) and data.get('error'):
            return 'HTTP %s: %s' % (status, data.get('error'))
    except ValueError:
        pass
    if text.strip():
        return 'HTTP %s: %s' % (status, text.strip()[:300])
    return 'HTTP %s' % status


def normalize_relpath(raw):
    if not isinstance(raw, str) or not raw:
        raise UicError('Missing file path')
    if '\x00' in raw or '\\' in raw or raw.startswith('/') or raw.startswith('\\'):
        raise UicError('Path is not allowed')
    parts = raw.split('/')
    if any((not part) or part in ('.', '..') or part.startswith('.') for part in parts):
        raise UicError('Path is not allowed')
    if raw in ROOT_FILES:
        return raw
    if parts[0] in CONTENT_DIRS and len(parts) >= 2:
        return '/'.join(parts)
    if parts[0] in FORBIDDEN_NAMES or raw in FORBIDDEN_NAMES:
        raise UicError('Path is not allowed')
    raise UicError('Path is not allowed')


def local_content_path(cdir, relpath, create_parents=False):
    relpath = normalize_relpath(relpath)
    cdir = Path(cdir)
    if cdir.is_symlink() or not cdir.is_dir():
        raise UicError('Not a canvas directory: %s' % cdir)
    current = cdir
    parts = relpath.split('/')
    for index, part in enumerate(parts):
        current = current / part
        last = index == len(parts) - 1
        if current.is_symlink():
            raise UicError('Path is not allowed')
        if last:
            break
        if current.exists():
            if not current.is_dir() or current.is_symlink():
                raise UicError('Path is not allowed')
        elif create_parents:
            current.mkdir(parents=False, exist_ok=False)
        else:
            raise UicError('File not found: %s' % relpath)
    try:
        resolved_root = cdir.resolve()
        resolved = current.resolve() if current.exists() else (current.parent.resolve() / current.name)
    except OSError:
        raise UicError('Path is not allowed')
    try:
        inside = resolved.is_relative_to(resolved_root)
    except AttributeError:
        inside = str(resolved).startswith(str(resolved_root) + os.sep) or resolved == resolved_root
    if not inside:
        raise UicError('Path is not allowed')
    return current, relpath


def write_bytes_atomic(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name('.' + path.name + '.tmp-' + str(os.getpid()))
    try:
        tmp.write_bytes(data)
        os.replace(str(tmp), str(path))
    except Exception:
        try:
            tmp.unlink()
        except OSError:
            pass
        raise


def write_json_atomic(path, data):
    write_bytes_atomic(path, (json.dumps(data, ensure_ascii=False, indent=2) + '\n').encode('utf-8'))


def read_json_file(path):
    return json.loads(Path(path).read_text(encoding='utf-8'))


def normalize_display_name(name):
    if not isinstance(name, str):
        raise UicError('Canvas name must be 1–%d characters' % NAME_MAX)
    name = name.strip()
    if not name or len(name) > NAME_MAX:
        raise UicError('Canvas name must be 1–%d characters' % NAME_MAX)
    return name


def canvas_archived(cdir):
    meta_path = Path(cdir) / 'canvas.json'
    if not meta_path.is_file() or meta_path.is_symlink():
        return False
    try:
        meta = read_json_file(meta_path)
    except (OSError, ValueError):
        return False
    return isinstance(meta, dict) and bool(meta.get('archived_at'))


def refuse_if_archived(cdir):
    if canvas_archived(cdir):
        raise UicError('Canvas is archived', 409)


def validate_project_bytes(data):
    try:
        project = json.loads(data.decode('utf-8'))
    except (UnicodeDecodeError, ValueError):
        raise UicError('project.json must be valid UTF-8 JSON')
    if not isinstance(project, dict):
        raise UicError('project.json must be a JSON object')
    for key in ('id', 'name', 'revision'):
        if not isinstance(project.get(key), str) or not project[key].strip():
            raise UicError('project.json is missing %s' % key)
    normalize_display_name(project['name'])
    return project


def local_list_files(cdir):
    cdir = Path(cdir)
    found = []
    for name in ROOT_FILES:
        path = cdir / name
        if path.is_file() and not path.is_symlink():
            found.append(_file_record(path, name))
    for folder in CONTENT_DIRS:
        base = cdir / folder
        if base.is_symlink() or not base.is_dir():
            continue
        for dirpath, dirnames, filenames in os.walk(str(base), followlinks=False):
            dirnames[:] = [name for name in dirnames
                           if name and not name.startswith('.') and not (Path(dirpath) / name).is_symlink()]
            for name in filenames:
                if not name or name.startswith('.'):
                    continue
                path = Path(dirpath) / name
                if path.is_symlink() or not path.is_file():
                    continue
                rel = path.relative_to(cdir).as_posix()
                try:
                    normalize_relpath(rel)
                except UicError:
                    continue
                found.append(_file_record(path, rel))
    found.sort(key=lambda item: item['path'])
    return found


def _file_record(path, rel):
    stamp = datetime.fromtimestamp(path.stat().st_mtime, timezone.utc).isoformat()
    return {'path': rel, 'size': path.stat().st_size, 'mtime': stamp}


def local_read_file(cdir, relpath):
    target, relpath = local_content_path(cdir, relpath, create_parents=False)
    if target.is_symlink() or not target.is_file():
        raise UicError('File not found: %s' % relpath)
    if target.stat().st_size > FILE_LIMIT:
        raise UicError('File is too large')
    return relpath, target.read_bytes()


def local_write_file(cdir, relpath, data):
    refuse_if_archived(cdir)
    if len(data) > FILE_LIMIT:
        raise UicError('File is too large')
    target, relpath = local_content_path(cdir, relpath, create_parents=True)
    if target.exists() and (target.is_symlink() or not target.is_file()):
        raise UicError('Path is not allowed')
    if relpath == 'project.json':
        return local_write_project(cdir, target, data)
    write_bytes_atomic(target, data)
    return {'path': relpath, 'size': len(data), 'written': True}


def local_write_project(cdir, target, data):
    project = validate_project_bytes(data)
    name = normalize_display_name(project['name'])
    previous = target.read_bytes() if target.is_file() and not target.is_symlink() else None
    write_bytes_atomic(target, data)
    canvas_path = Path(cdir) / 'canvas.json'
    if canvas_path.is_file() and not canvas_path.is_symlink():
        try:
            meta = read_json_file(canvas_path)
        except (OSError, ValueError):
            if previous is None:
                try:
                    target.unlink()
                except OSError:
                    pass
            else:
                write_bytes_atomic(target, previous)
            raise UicError('canvas.json is unreadable')
        if isinstance(meta, dict) and meta.get('name') != name:
            updated = dict(meta)
            updated['name'] = name
            try:
                write_json_atomic(canvas_path, updated)
            except OSError:
                if previous is not None:
                    write_bytes_atomic(target, previous)
                raise UicError('Could not update canvas.json name')
    return {'path': 'project.json', 'size': len(data), 'written': True, 'name': name}


def local_delete_file(cdir, relpath):
    refuse_if_archived(cdir)
    target, relpath = local_content_path(cdir, relpath, create_parents=False)
    if relpath == 'project.json':
        raise UicError('project.json cannot be deleted', 409)
    if target.is_symlink() or not target.is_file():
        raise UicError('File not found: %s' % relpath)
    target.unlink()
    return {'path': relpath, 'deleted': True}


def local_database(root):
    runtime = Path(root) / 'runtime'
    runtime.mkdir(exist_ok=True)
    con = sqlite3.connect(str(runtime / 'feedback.sqlite3'), timeout=5)
    con.execute(
        'CREATE TABLE IF NOT EXISTS comments ('
        'id TEXT PRIMARY KEY, project TEXT NOT NULL, revision TEXT NOT NULL, '
        'client_id TEXT UNIQUE NOT NULL, payload TEXT NOT NULL)'
    )
    return con


def local_read_comments(root, revision=None):
    db_path = Path(root) / 'runtime' / 'feedback.sqlite3'
    if not db_path.is_file():
        return []
    con = sqlite3.connect(str(db_path), timeout=5)
    try:
        query = 'SELECT payload FROM comments'
        params = ()
        if revision is not None:
            query += ' WHERE revision=?'
            params = (revision,)
        rows = con.execute(query + ' ORDER BY rowid', params)
        comments = []
        for row in rows:
            item = json.loads(row[0])
            if not item.get('deleted_at'):
                comments.append(item)
        return comments
    finally:
        con.close()


def local_comments(cdir):
    project = read_json_file(Path(cdir) / 'project.json')
    revision = project.get('revision')
    comments = local_read_comments(cdir, revision)
    payload = {'project_id': project.get('id'), 'comments': comments}
    others = {}
    for item in local_read_comments(cdir, None):
        rev = item.get('revision')
        if isinstance(rev, str) and rev != revision:
            others[rev] = others.get(rev, 0) + 1
    if others:
        payload['other_revisions'] = {rev: others[rev] for rev in sorted(others)}
    return payload


def local_reply(cdir, comment_id, text, status='changed'):
    refuse_if_archived(cdir)
    if status not in STATES:
        raise UicError('Invalid reply status')
    text = (text or '').strip()
    if not text or len(text) > 4000:
        raise UicError('Reply text must be 1–4000 characters')
    con = local_database(cdir)
    try:
        with con:
            row = con.execute('SELECT payload FROM comments WHERE id=?', (comment_id,)).fetchone()
            if not row:
                raise UicError('Comment not found', 404)
            comment = json.loads(row[0])
            replies = comment.get('replies')
            if not isinstance(replies, list):
                replies = []
                comment['replies'] = replies
            replies.append({'text': text, 'created_at': now(), 'status': status})
            comment['status'] = status
            con.execute('UPDATE comments SET payload=? WHERE id=?',
                        (json.dumps(comment, ensure_ascii=False), comment_id))
    finally:
        con.close()
    return comment


def local_read_design(root):
    path = Path(root) / 'DESIGN.md'
    if path.is_symlink() or not path.is_file():
        return 'missing'
    return 'ok'


def local_snapshot(cdir, label=None):
    refuse_if_archived(cdir)
    cdir = Path(cdir)
    project = read_json_file(cdir / 'project.json')
    live = project.get('revision')
    revision = live if not label else str(label).strip()
    if not revision:
        raise UicError('Missing snapshot revision')
    if revision != live:
        raise UicError('Snapshot revision must match the live project.revision', 409)
    dest = cdir / 'snapshots' / revision
    if dest.exists():
        raise UicError('Snapshot already exists', 409)
    dest.mkdir(parents=True)
    shutil.copy2(cdir / 'project.json', dest / 'project.json')
    for folder in ('frames', 'media'):
        if (cdir / folder).exists():
            shutil.copytree(cdir / folder, dest / folder)
    if local_read_design(cdir) != 'missing':
        shutil.copy2(cdir / 'DESIGN.md', dest / 'DESIGN.md')
    comments = local_read_comments(cdir, live)
    (dest / 'comments.json').write_text(json.dumps(comments, ensure_ascii=False, indent=2), encoding='utf-8')
    return {'snapshot': str(dest), 'rev': revision}


def local_create_canvas(dest, name):
    dest = Path(dest).expanduser()
    name = normalize_display_name(name)
    if dest.exists():
        if dest.is_dir() and not any(dest.iterdir()):
            pass
        else:
            raise UicError('Target already exists: %s' % dest)
    dest.mkdir(parents=True, exist_ok=True)
    project_id = 'uic-' + uuid.uuid4().hex[:12]
    project = {
        'id': project_id,
        'name': name,
        'revision': 'v1',
        'columns': 3,
        'flow_start': 'home',
        'frames': [{
            'id': 'home',
            'title': 'Home',
            'width': 390,
            'height': 844,
            'path': 'frames/home.html',
        }],
    }
    (dest / 'frames').mkdir(exist_ok=True)
    (dest / 'media').mkdir(exist_ok=True)
    (dest / 'logs').mkdir(exist_ok=True)
    write_json_atomic(dest / 'project.json', project)
    (dest / 'frames' / 'home.html').write_text(DEFAULT_HOME_HTML, encoding='utf-8')
    write_json_atomic(dest / 'canvas.json', {
        'schema': 1,
        'id': dest.name,
        'name': name,
        'project_path': None,
        'created_at': now(),
        'created_by': None,
    })
    local_database(dest).close()
    return {
        'name': name,
        'dir': str(dest.resolve()),
        'project_id': project_id,
        'revision': 'v1',
    }


def local_list_canvases(path, archived=False):
    path = Path(path).expanduser()
    items = []
    if is_canvas_dir(path) and not is_runtime_dir(path):
        items.append(_local_canvas_item(path))
        return {'dir': str(path.resolve()), 'canvases': items}
    runtime = path
    root = runtime / 'canvases' if (runtime / 'canvases').is_dir() else runtime
    if not root.is_dir():
        raise UicError('Local runtime not found: %s' % path)
    for entry in sorted(root.iterdir(), key=lambda item: item.name):
        if entry.name.startswith('.') or entry.is_symlink() or not entry.is_dir():
            continue
        if not is_canvas_dir(entry):
            continue
        item = _local_canvas_item(entry)
        is_archived = bool(item.get('archived'))
        if archived and is_archived:
            items.append(item)
        elif not archived and not is_archived:
            items.append(item)
    payload = {'dir': str(path.resolve()), 'canvases': items}
    if archived:
        payload['archived'] = True
    return payload


def _local_canvas_item(cdir):
    meta = {}
    canvas_path = cdir / 'canvas.json'
    if canvas_path.is_file() and not canvas_path.is_symlink():
        try:
            loaded = read_json_file(canvas_path)
            if isinstance(loaded, dict):
                meta = loaded
        except (OSError, ValueError):
            meta = {}
    project_name = None
    project_path = cdir / 'project.json'
    if project_path.is_file():
        try:
            project_name = read_json_file(project_path).get('name')
        except (OSError, ValueError):
            project_name = None
    cid = meta.get('id') or cdir.name
    return {
        'id': cid,
        'name': meta.get('name') or project_name,
        'dir': str(cdir.resolve()),
        'archived': bool(meta.get('archived_at')),
        'locked': meta.get('locked') is True,
    }


def read_put_bytes(args):
    marker = getattr(args, 'stdin_marker', None)
    source = getattr(args, 'file', None)
    if marker and marker != '-':
        raise UicError('Unexpected argument %r; pass --file or -' % marker)
    if source and source != '-' and marker == '-':
        raise UicError('Pass either --file or -, not both')
    if source and source != '-':
        path = Path(source).expanduser()
        data = path.read_bytes()
    else:
        data = sys.stdin.buffer.read()
    if len(data) > FILE_LIMIT:
        raise UicError('File is too large')
    return data


def cmd_config(args):
    path = config_path(args.config)
    data = load_config(path)
    action = args.config_command
    if action == 'set':
        name = args.name.strip()
        if not name:
            raise UicError('Server name is required')
        origin = normalize_origin(args.url)
        servers = dict(data.get('servers') or {})
        previous = servers.get(name) or {}
        servers[name] = server_entry(
            url=origin,
            access_token=previous.get('access_token') or '',
            refresh_token=previous.get('refresh_token') or '',
            username=previous.get('username') or '',
        )
        data['servers'] = servers
        if args.default or not data.get('default_server'):
            data['default_server'] = name
        save_config(path, data)
        emit({'saved': name, 'url': origin, 'default_server': data.get('default_server'),
              'config': str(path)})
        return
    if action == 'default':
        name = args.name.strip()
        if name not in (data.get('servers') or {}):
            raise UicError('Unknown server %r' % name)
        data['default_server'] = name
        save_config(path, data)
        emit({'default_server': name, 'config': str(path)})
        return
    if action == 'remove':
        name = args.name.strip()
        servers = dict(data.get('servers') or {})
        if name not in servers:
            raise UicError('Unknown server %r' % name)
        servers.pop(name)
        data['servers'] = servers
        if data.get('default_server') == name:
            data['default_server'] = next(iter(servers), None)
        save_config(path, data)
        emit({'removed': name, 'default_server': data.get('default_server'), 'config': str(path)})
        return
    if action == 'show':
        shown = {'default_server': data.get('default_server'), 'servers': {}, 'config': str(path)}
        for name, entry in (data.get('servers') or {}).items():
            shown['servers'][name] = {
                'url': entry.get('url') or '',
                'username': entry.get('username') or '',
                'access_token': mask_token(entry.get('access_token') or ''),
                'refresh_token': mask_token(entry.get('refresh_token') or ''),
            }
        emit(shown)
        return
    raise UicError('Unknown config command')


def cmd_ping(args, config):
    remote = default_remote(config, args)
    if remote is None:
        raise UicError('Pass --server or set a default server')
    status, body, _headers = http_request('GET', remote['origin'] + '/healthz')
    if not isinstance(body, dict):
        raise UicError('healthz did not return JSON')
    emit({
        'origin': remote['origin'],
        'service': body.get('service'),
        'version': body.get('version'),
        'app_version': body.get('app_version'),
        'shared_mode': bool(body.get('shared_mode')),
        'status': status,
    })


def cmd_list(args, config):
    if getattr(args, 'dir', None) and not getattr(args, 'server', None):
        emit(local_list_canvases(local_runtime_dir(args), archived=args.archived))
        return
    remote = default_remote(config, args)
    if remote is None:
        emit(local_list_canvases(local_runtime_dir(args), archived=args.archived))
        return
    url = remote['origin'] + '/api/canvases'
    if args.archived:
        url += '?archived=1'
    _status, body, _headers = http_request(
        'GET', url, token=remote.get('token'), config=config, args=args)
    emit(body)


def cmd_create(args, config):
    name = normalize_display_name(args.name)
    if getattr(args, 'dir', None) and not getattr(args, 'server', None):
        emit(local_create_canvas(args.dir, name))
        return
    remote = default_remote(config, args)
    if remote is None:
        if getattr(args, 'dir', None):
            emit(local_create_canvas(args.dir, name))
            return
        raise UicError('Pass --server for a remote create, or --dir for a local canvas directory')
    token = remote.get('token') or token_for_origin(config, remote['origin'], args)
    _status, body, _headers = http_request(
        'POST', remote['origin'] + '/api/canvases', token=token, body={'name': name},
        config=config, args=args)
    if isinstance(body, dict):
        cid = body.get('id')
        path = body.get('path') or (('/c/%s/' % cid) if cid else '')
        body = dict(body)
        body['url'] = remote['origin'] + path
    emit(body)


def _files_url(target, relpath=None):
    base = target.origin + '/api/canvases/%s/files' % quote(target.canvas_id, safe='')
    if relpath is None:
        return base
    return base + '/' + '/'.join(quote(part, safe='') for part in relpath.split('/'))


def cmd_files(args, config):
    target = resolve_target(args.target, config, args)
    if target.kind == 'local':
        emit({'dir': str(target.path), 'files': local_list_files(target.path)})
        return
    _status, body, _headers = http_request(
        'GET', _files_url(target), token=target.token,
        config=getattr(target, 'config', config), args=getattr(target, 'args', args))
    emit(body)


def cmd_get(args, config):
    target = resolve_target(args.target, config, args)
    relpath = normalize_relpath(args.relpath)
    if target.kind == 'local':
        _rel, data = local_read_file(target.path, relpath)
    else:
        _status, data, _headers = http_request(
            'GET', _files_url(target, relpath), token=target.token, raw=True,
            config=getattr(target, 'config', config), args=getattr(target, 'args', args))
    if args.out:
        Path(args.out).expanduser().write_bytes(data)
        return
    sys.stdout.buffer.write(data)


def cmd_put(args, config):
    target = resolve_target(args.target, config, args)
    relpath = normalize_relpath(args.relpath)
    data = read_put_bytes(args)
    if target.kind == 'local':
        emit(local_write_file(target.path, relpath, data))
        return
    content_type = 'application/octet-stream'
    if relpath.endswith('.json'):
        content_type = 'application/json'
    elif relpath.endswith('.md'):
        content_type = 'text/markdown; charset=utf-8'
    elif relpath.endswith('.html'):
        content_type = 'text/html; charset=utf-8'
    _status, body, _headers = http_request(
        'PUT', _files_url(target, relpath), token=target.token, body=data, content_type=content_type,
        config=getattr(target, 'config', config), args=getattr(target, 'args', args))
    emit(body if body is not None else {'path': relpath, 'written': True})


def cmd_rm(args, config):
    target = resolve_target(args.target, config, args)
    relpath = normalize_relpath(args.relpath)
    if target.kind == 'local':
        emit(local_delete_file(target.path, relpath))
        return
    _status, body, _headers = http_request(
        'DELETE', _files_url(target, relpath), token=target.token,
        config=getattr(target, 'config', config), args=getattr(target, 'args', args))
    emit(body if body is not None else {'path': relpath, 'deleted': True})


def cmd_comments(args, config):
    target = resolve_target(args.target, config, args)
    if target.kind == 'local':
        emit(local_comments(target.path))
        return
    url = target.origin + '/c/%s/api/comments' % quote(target.canvas_id, safe='')
    _status, body, _headers = http_request(
        'GET', url, token=target.token,
        config=getattr(target, 'config', config), args=getattr(target, 'args', args))
    emit(body)


def cmd_reply(args, config):
    target = resolve_target(args.target, config, args)
    if target.kind == 'local':
        emit({'comment': local_reply(target.path, args.comment_id, args.text)})
        return
    url = target.origin + '/api/canvases/%s/comments/%s/reply' % (
        quote(target.canvas_id, safe=''), quote(args.comment_id, safe=''))
    _status, body, _headers = http_request(
        'POST', url, token=target.token, body={'text': args.text},
        config=getattr(target, 'config', config), args=getattr(target, 'args', args))
    emit(body)


def resolve_login_origin(config, name_or_url):
    text = str(name_or_url or '').strip()
    if looks_like_url(text):
        return normalize_origin(text), None
    return resolve_named_server(config, text)['origin'], text


def cmd_login(args, config):
    origin, name = resolve_login_origin(config, args.server_or_url)
    _status, health, _headers = http_request('GET', origin + '/healthz')
    if not isinstance(health, dict) or not health.get('shared_mode'):
        raise UicError('This list is not in shared mode; login is not required')
    _status, started, _headers = http_request('POST', origin + '/api/auth/device/start', body={})
    if not isinstance(started, dict) or not started.get('device_code'):
        raise UicError('Device login did not start')
    verify = started.get('verification_url') or '/auth/device'
    if verify.startswith('/'):
        verify = origin + verify
    sys.stderr.write('Open %s and approve code %s\n' % (verify, started.get('user_code')))
    sys.stderr.flush()
    interval = started.get('interval') or 2
    deadline = time.time() + float(started.get('expires_in') or 300)
    while time.time() < deadline:
        time.sleep(float(interval))
        _status, polled, _headers = http_request(
            'POST', origin + '/api/auth/device/poll', body={'device_code': started['device_code']})
        status = (polled or {}).get('status') if isinstance(polled, dict) else None
        if status == 'pending':
            continue
        if status == 'approved':
            persist_tokens(config, args, origin, polled.get('access_token'), polled.get('refresh_token'),
                           polled.get('username'))
            if name:
                path = config_path(args.config)
                data = load_config(path)
                if not data.get('default_server'):
                    data['default_server'] = name
                    save_config(path, data)
            emit({'ok': True, 'origin': origin, 'username': polled.get('username')})
            return
        if status == 'denied':
            raise UicError('Login was denied')
        raise UicError('Login expired or failed')
    raise UicError('Login expired or failed')


def cmd_logout(args, config):
    origin, _name = resolve_login_origin(config, args.server_or_url)
    _matched, entry = match_server(config, origin)
    refresh = (entry or {}).get('refresh_token') or ''
    access = (entry or {}).get('access_token') or ''
    if refresh or access:
        try:
            http_request('POST', origin + '/api/auth/logout', token=access or None,
                         body={'refresh_token': refresh} if refresh else {},
                         config=config, args=args)
        except UicError:
            pass
    persist_tokens(config, args, origin, '', '', '')
    emit({'ok': True, 'origin': origin})


def cmd_snapshot(args, config):
    target = resolve_target(args.target, config, args)
    if target.kind == 'local':
        emit(local_snapshot(target.path, args.label))
        return
    payload = {}
    if args.label:
        payload['label'] = args.label
    url = target.origin + '/api/canvases/%s/snapshots' % quote(target.canvas_id, safe='')
    _status, body, _headers = http_request(
        'POST', url, token=target.token, body=payload,
        config=getattr(target, 'config', config), args=getattr(target, 'args', args))
    emit(body)


def add_common(parser, suppress=False):
    default = argparse.SUPPRESS if suppress else None
    parser.add_argument('--config', default=default,
                        help='client config path (default ~/.config/easy-ui-canvas/config.json)')
    parser.add_argument('--server', default=default, help='configured server name or list origin URL')
    parser.add_argument('--dir', default=default, help='local runtime or canvas directory')


def fill_common(args):
    for name in ('config', 'server', 'dir'):
        if not hasattr(args, name):
            setattr(args, name, None)
    return args


def build_parser():
    parser = argparse.ArgumentParser(prog='uic', description='Easy UI Canvas unified local and remote CLI')
    add_common(parser)
    sub = parser.add_subparsers(dest='command')

    config = sub.add_parser('config', help='manage client server config')
    config.add_argument('--config', default=argparse.SUPPRESS,
                        help='client config path (default ~/.config/easy-ui-canvas/config.json)')
    config_sub = config.add_subparsers(dest='config_command')
    setter = config_sub.add_parser('set', help='save a server URL')
    setter.add_argument('--config', default=argparse.SUPPRESS,
                        help='client config path (default ~/.config/easy-ui-canvas/config.json)')
    setter.add_argument('name')
    setter.add_argument('--url', required=True)
    setter.add_argument('--default', action='store_true')
    default = config_sub.add_parser('default', help='set the default server')
    default.add_argument('--config', default=argparse.SUPPRESS,
                         help='client config path (default ~/.config/easy-ui-canvas/config.json)')
    default.add_argument('name')
    remove = config_sub.add_parser('remove', help='remove a saved server')
    remove.add_argument('--config', default=argparse.SUPPRESS,
                        help='client config path (default ~/.config/easy-ui-canvas/config.json)')
    remove.add_argument('name')
    show = config_sub.add_parser('show', help='show saved servers with masked tokens')
    show.add_argument('--config', default=argparse.SUPPRESS,
                      help='client config path (default ~/.config/easy-ui-canvas/config.json)')

    login = sub.add_parser('login', help='sign in to a shared-mode list with a device code')
    add_common(login, suppress=True)
    login.add_argument('server_or_url', help='configured server name or list origin URL')

    logout = sub.add_parser('logout', help='revoke the saved session for a list server')
    add_common(logout, suppress=True)
    logout.add_argument('server_or_url', help='configured server name or list origin URL')

    ping = sub.add_parser('ping', help='read /healthz on a list server')
    add_common(ping, suppress=True)

    listing = sub.add_parser('list', help='list canvases')
    add_common(listing, suppress=True)
    listing.add_argument('--archived', action='store_true')

    create = sub.add_parser('create', help='create a canvas')
    add_common(create, suppress=True)
    create.add_argument('name')

    files = sub.add_parser('files', help='list allowed content files')
    add_common(files, suppress=True)
    files.add_argument('target')

    getter = sub.add_parser('get', help='read a content file')
    add_common(getter, suppress=True)
    getter.add_argument('target')
    getter.add_argument('relpath')
    getter.add_argument('-o', '--out', dest='out')

    putter = sub.add_parser('put', help='write a content file')
    add_common(putter, suppress=True)
    putter.add_argument('target')
    putter.add_argument('relpath')
    putter.add_argument('stdin_marker', nargs='?', help='pass - to read stdin')
    putter.add_argument('--file', help='local file to upload; omit or pass - to read stdin')

    remover = sub.add_parser('rm', help='delete a content file')
    add_common(remover, suppress=True)
    remover.add_argument('target')
    remover.add_argument('relpath')

    comments = sub.add_parser('comments', help='read comments')
    add_common(comments, suppress=True)
    comments.add_argument('target')

    reply = sub.add_parser('reply', help='reply to a comment')
    add_common(reply, suppress=True)
    reply.add_argument('target')
    reply.add_argument('comment_id')
    reply.add_argument('text')

    snap = sub.add_parser('snapshot', help='create a snapshot of the live revision')
    add_common(snap, suppress=True)
    snap.add_argument('target')
    snap.add_argument('--label')
    return parser


def merge_common(args):
    """Subparser defaults should not wipe flags given before the command."""
    return args


def main(argv=None):
    parser = build_parser()
    args = fill_common(parser.parse_args(argv))
    if not args.command:
        parser.print_help()
        return 2
    try:
        if args.command == 'config':
            if not getattr(args, 'config_command', None):
                raise UicError('Pass config set, default, remove, or show')
            cmd_config(args)
            return 0
        config = load_config(config_path(args.config))
        if args.command == 'login':
            cmd_login(args, config)
        elif args.command == 'logout':
            cmd_logout(args, config)
        elif args.command == 'ping':
            cmd_ping(args, config)
        elif args.command == 'list':
            cmd_list(args, config)
        elif args.command == 'create':
            cmd_create(args, config)
        elif args.command == 'files':
            cmd_files(args, config)
        elif args.command == 'get':
            cmd_get(args, config)
        elif args.command == 'put':
            cmd_put(args, config)
        elif args.command == 'rm':
            cmd_rm(args, config)
        elif args.command == 'comments':
            cmd_comments(args, config)
        elif args.command == 'reply':
            cmd_reply(args, config)
        elif args.command == 'snapshot':
            cmd_snapshot(args, config)
        else:
            raise UicError('Unknown command')
        return 0
    except UicError as error:
        fail(str(error), 1)
    except BrokenPipeError:
        return 0


if __name__ == '__main__':
    sys.exit(main())
