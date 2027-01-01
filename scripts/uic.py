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
import re
import shutil
import sqlite3
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlparse
from urllib.request import Request, urlopen

CONFIG_ENV = 'UI_CANVAS_CONFIG'
TOKEN_ENV = 'UI_CANVAS_TOKEN'
RUNTIME_ENV = 'UI_CANVAS_RUNTIME'
DEFAULT_CONFIG = Path.home() / '.config' / 'easy-ui-canvas' / 'config.json'
FILE_LIMIT = 8 * 1024 * 1024
NAME_MAX = 100
ROOT_FILES = ('project.json', 'DESIGN.md')
CONTENT_DIRS = ('frames', 'media')
FORBIDDEN_NAMES = ('canvas.json', 'comments.json', 'snapshots', 'runtime', 'logs', '.env')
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
        token = entry.get('token')
        cleaned[name] = {
            'url': url if isinstance(url, str) else '',
            'token': token if isinstance(token, str) else '',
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
        token = (matched or {}).get('token') if matched else ''
        return {'name': matched_name, 'origin': origin, 'token': token or ''}
    servers = config.get('servers') or {}
    if text not in servers:
        raise UicError('Unknown server %r. Use uic config set first.' % text)
    entry = servers[text]
    origin = origin_of_server_url(entry.get('url') or '')
    return {'name': text, 'origin': origin, 'token': entry.get('token') or ''}


def explicit_token(args):
    value = getattr(args, 'token', None)
    if value is not None:
        text = str(value).strip()
        return text or None
    return None


def env_token():
    if TOKEN_ENV not in os.environ:
        return None
    text = str(os.environ.get(TOKEN_ENV) or '').strip()
    return text or None


def token_for_origin(config, origin, args):
    """Pick a token for this origin. Never send another server's token.

    --token wins when passed. Otherwise the config entry whose URL origin matches
    is used. UI_CANVAS_TOKEN is a last-resort override and is not taken from a
    different configured origin.
    """
    override = explicit_token(args)
    if override is not None:
        return override
    _name, entry = match_server(config, origin)
    if entry and entry.get('token'):
        return entry.get('token')
    return env_token()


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
        return Target('remote', origin=origin, canvas_id=cid, token=token, url=url)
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
        token = explicit_token(args)
        if token is None:
            token = remote.get('token') or token_for_origin(config, remote['origin'], args)
        url = remote['origin'] + '/c/%s/' % cid
        return Target('remote', origin=remote['origin'], canvas_id=cid, token=token, url=url)
    raise UicError('Unrecognized canvas target: %s' % text)


def http_request(method, url, token=None, body=None, content_type=None, raw=False):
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
    freeze_local_design_system(cdir, dest)
    return {'snapshot': str(dest), 'rev': revision}


def runtime_design_system_dir():
    runtime = os.environ.get(RUNTIME_ENV, '').strip()
    if runtime:
        return Path(runtime) / 'design-system'
    return Path.home() / 'ui-canvas-runtime' / 'design-system'


def freeze_local_design_system(cdir, dest):
    try:
        project = read_json_file(Path(cdir) / 'project.json')
    except Exception:
        return
    if not isinstance(project, dict) or project.get('design_system') is not True:
        return
    source = runtime_design_system_dir()
    if not (source / 'tokens.css').is_file() or not (source / 'components.css').is_file():
        return
    target = Path(dest) / '_ds'
    target.mkdir(parents=True, exist_ok=True)
    for name in ('tokens.css', 'components.css', 'components.js'):
        src = source / name
        if src.is_file() and not src.is_symlink():
            shutil.copy2(src, target / name)


def local_create_canvas(dest, name, design_system=None):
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
    if design_system is True:
        project['design_system'] = True
    elif design_system is False:
        project['design_system'] = False
    elif (runtime_design_system_dir() / 'tokens.css').is_file():
        project['design_system'] = True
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



# Design-system mirror validation. Kept in this standalone file so a copied uic.py
# can validate and push without importing canvas.py.
DS_REQUIRED_FILES = ('design-system.json', 'tokens.css', 'components.css')
DS_OPTIONAL_FILES = ('components.js',)
DS_TOKEN_CATEGORIES = ('color', 'typography', 'spacing', 'radius', 'shadow', 'other')
DS_THEMES = ('light', 'dark')
DS_COMPONENT_ID_RE = __import__('re').compile(r'^[a-z0-9-]+$')
DS_TOKEN_NAME_RE = __import__('re').compile(r'^--[A-Za-z0-9_-]+$')
DS_FILE_LIMIT = 8 * 1024 * 1024
_DS_RE = __import__('re')
_DS_CSS_COMMENT_RE = _DS_RE.compile(r'/\*.*?\*/', _DS_RE.S)
_DS_TOKEN_DECL_RE = _DS_RE.compile(r'(--[A-Za-z0-9_-]+)\s*:')
_DS_CDN_RES = (
    _DS_RE.compile(r'@import\s+(?:url\()?["\']?\s*https?://', _DS_RE.I),
    _DS_RE.compile(r'url\(\s*["\']?\s*https?://', _DS_RE.I),
    _DS_RE.compile(r'<link\b[^>]*https?://', _DS_RE.I),
    _DS_RE.compile(r'<script\b[^>]*\bsrc\s*=\s*["\']?\s*https?://', _DS_RE.I),
)


def _ds_is_int(value):
    return isinstance(value, int) and not isinstance(value, bool)


def _ds_nonempty_str(value):
    return isinstance(value, str) and bool(value.strip())


def _ds_optional_str(value):
    return value is None or isinstance(value, str)


def _ds_strip_css_comments(text):
    return _DS_CSS_COMMENT_RE.sub('', text or '')


def _ds_extract_blocks(css, opener):
    text = _ds_strip_css_comments(css)
    blocks = []
    for match in opener.finditer(text):
        start = match.end() - 1
        depth = 0
        for index in range(start, len(text)):
            char = text[index]
            if char == '{':
                depth += 1
            elif char == '}':
                depth -= 1
                if depth == 0:
                    blocks.append(text[start + 1:index])
                    break
    return blocks


def _ds_declared_tokens(css_fragment):
    return set(_DS_TOKEN_DECL_RE.findall(css_fragment or ''))


def _ds_root_tokens(css):
    found = set()
    for block in _ds_extract_blocks(css, _DS_RE.compile(r':root\s*\{')):
        found.update(_ds_declared_tokens(block))
    return found


def _ds_dark_tokens(css):
    opener = _DS_RE.compile(r'\[data-theme\s*=\s*["\']dark["\']\]\s*\{')
    blocks = _ds_extract_blocks(css, opener)
    found = set()
    for block in blocks:
        found.update(_ds_declared_tokens(block))
    return found, bool(blocks)


def _ds_cdn_hits(label, text):
    blob = text or ''
    for pattern in _DS_CDN_RES:
        if pattern.search(blob):
            return ['%s contains an external http(s) URL' % label]
    return []


def read_design_system_dir(path):
    root = Path(path)
    errors = []
    files = {}
    if not root.is_dir():
        return {}, ['mirror directory not found: %s' % root]
    for name in DS_REQUIRED_FILES:
        target = root / name
        if target.is_symlink() or not target.is_file():
            errors.append('missing required file: %s' % name)
            continue
        try:
            data = target.read_bytes()
        except OSError as error:
            errors.append('cannot read %s: %s' % (name, error))
            continue
        if len(data) > DS_FILE_LIMIT:
            errors.append('%s is larger than %d bytes' % (name, DS_FILE_LIMIT))
            continue
        try:
            files[name] = data.decode('utf-8')
        except UnicodeDecodeError:
            errors.append('%s is not valid UTF-8' % name)
    optional = root / 'components.js'
    if optional.exists():
        if optional.is_symlink() or not optional.is_file():
            errors.append('components.js must be a regular file')
        else:
            try:
                data = optional.read_bytes()
            except OSError as error:
                errors.append('cannot read components.js: %s' % error)
            else:
                if len(data) > DS_FILE_LIMIT:
                    errors.append('components.js is larger than %d bytes' % DS_FILE_LIMIT)
                else:
                    try:
                        files['components.js'] = data.decode('utf-8')
                    except UnicodeDecodeError:
                        errors.append('components.js is not valid UTF-8')
    return files, errors


def validate_design_system_files(files):
    errors = []
    for name in DS_REQUIRED_FILES:
        if name not in files or not isinstance(files.get(name), str):
            errors.append('missing required file: %s' % name)
    if errors:
        return errors
    try:
        manifest = json.loads(files['design-system.json'])
    except ValueError:
        return ['design-system.json is not valid JSON']
    if not isinstance(manifest, dict):
        return ['design-system.json must be a JSON object']

    if not _ds_is_int(manifest.get('schema_version')) or manifest.get('schema_version') != 1:
        errors.append('schema_version must be the integer 1')
    if not _ds_nonempty_str(manifest.get('name')):
        errors.append('name must be a non-empty string')
    for key in ('version', 'source', 'updated_at'):
        if key in manifest and manifest.get(key) is not None and not isinstance(manifest.get(key), str):
            errors.append('%s must be a string' % key)

    themes = manifest.get('themes')
    if not isinstance(themes, list) or not themes:
        errors.append('themes must be a non-empty list')
        themes = []
    else:
        cleaned = []
        for item in themes:
            if item not in DS_THEMES:
                errors.append('themes values must be "light" or "dark"')
            else:
                cleaned.append(item)
        if 'light' not in cleaned:
            errors.append('themes must include "light"')
        themes = cleaned

    tokens = manifest.get('tokens')
    token_names = []
    if not isinstance(tokens, list):
        errors.append('tokens must be a list')
        tokens = []
    for index, token in enumerate(tokens):
        prefix = 'tokens[%d]' % index
        if not isinstance(token, dict):
            errors.append('%s must be an object' % prefix)
            continue
        name = token.get('name')
        if not isinstance(name, str) or not DS_TOKEN_NAME_RE.match(name):
            errors.append('%s.name must start with --' % prefix)
        else:
            if name in token_names:
                errors.append('duplicate token name: %s' % name)
            token_names.append(name)
        if token.get('category') not in DS_TOKEN_CATEGORIES:
            errors.append('%s.category must be one of %s' % (prefix, ', '.join(DS_TOKEN_CATEGORIES)))
        if not _ds_nonempty_str(token.get('value')):
            errors.append('%s.value must be a non-empty string' % prefix)
        if 'dark_value' in token and token.get('dark_value') is not None and not _ds_nonempty_str(token.get('dark_value')):
            errors.append('%s.dark_value must be a non-empty string when present' % prefix)
        if not _ds_optional_str(token.get('description')):
            errors.append('%s.description must be a string' % prefix)

    components = manifest.get('components')
    component_ids = []
    if not isinstance(components, list):
        errors.append('components must be a list')
        components = []
    for index, component in enumerate(components):
        prefix = 'components[%d]' % index
        if not isinstance(component, dict):
            errors.append('%s must be an object' % prefix)
            continue
        cid = component.get('id')
        if not isinstance(cid, str) or not DS_COMPONENT_ID_RE.match(cid):
            errors.append('%s.id must match ^[a-z0-9-]+$' % prefix)
        else:
            if cid in component_ids:
                errors.append('duplicate component id: %s' % cid)
            component_ids.append(cid)
        if not _ds_nonempty_str(component.get('name')):
            errors.append('%s.name must be a non-empty string' % prefix)
        if not _ds_optional_str(component.get('category')):
            errors.append('%s.category must be a string' % prefix)
        if not _ds_optional_str(component.get('description')):
            errors.append('%s.description must be a string' % prefix)
        states = component.get('states')
        if not isinstance(states, list) or not states:
            errors.append('%s.states must be a non-empty list' % prefix)
            continue
        for sindex, state in enumerate(states):
            sp = '%s.states[%d]' % (prefix, sindex)
            if not isinstance(state, dict):
                errors.append('%s must be an object' % sp)
                continue
            if not _ds_nonempty_str(state.get('name')):
                errors.append('%s.name must be a non-empty string' % sp)
            if not _ds_optional_str(state.get('description')):
                errors.append('%s.description must be a string' % sp)
            if not _ds_nonempty_str(state.get('html')):
                errors.append('%s.html must be a non-empty string' % sp)
            else:
                errors.extend(_ds_cdn_hits('%s.html' % sp, state.get('html')))

    tokens_css = files.get('tokens.css') or ''
    root_tokens = _ds_root_tokens(tokens_css)
    if not root_tokens and ':root' not in _ds_strip_css_comments(tokens_css):
        errors.append('tokens.css must declare light tokens in a :root block')
    dark_tokens, has_dark = _ds_dark_tokens(tokens_css)
    if 'dark' in themes and not has_dark:
        errors.append('tokens.css must contain a [data-theme="dark"] block when themes includes dark')
    declared = _ds_declared_tokens(_ds_strip_css_comments(tokens_css))
    for token in tokens:
        if not isinstance(token, dict):
            continue
        name = token.get('name')
        if not isinstance(name, str) or not DS_TOKEN_NAME_RE.match(name):
            continue
        if name not in root_tokens and name not in declared:
            errors.append('token %s is declared in design-system.json but missing from tokens.css' % name)
        elif name not in root_tokens:
            errors.append('token %s must be defined in the :root block of tokens.css' % name)
        if token.get('dark_value') and name not in dark_tokens:
            errors.append('token %s has dark_value but is not defined in the [data-theme="dark"] block' % name)

    errors.extend(_ds_cdn_hits('tokens.css', files.get('tokens.css')))
    errors.extend(_ds_cdn_hits('components.css', files.get('components.css')))
    if 'components.js' in files:
        errors.extend(_ds_cdn_hits('components.js', files.get('components.js')))
    seen = set()
    unique = []
    for item in errors:
        if item not in seen:
            seen.add(item)
            unique.append(item)
    return unique


def validate_design_system_dir(path):
    files, errors = read_design_system_dir(path)
    if errors:
        return files, errors
    return files, validate_design_system_files(files)


def ds_payload_from_files(files):
    payload = {
        'design-system.json': files['design-system.json'],
        'tokens.css': files['tokens.css'],
        'components.css': files['components.css'],
    }
    if 'components.js' in files:
        payload['components.js'] = files['components.js']
    return payload


def report_ds_errors(errors):
    for item in errors:
        sys.stderr.write(item + '\n')
    raise UicError('design system validation failed')


def cmd_ds_spec(args, config):
    remote = default_remote(config, args)
    if remote is None:
        raise UicError('Pass --server or set a default server')
    url = remote['origin'] + '/ds/spec.md'
    lang = getattr(args, 'lang', None)
    if lang:
        url += '?lang=' + lang
    _status, body, _headers = http_request('GET', url, raw=True)
    sys.stdout.buffer.write(body)
    if body and not body.endswith(b'\n'):
        sys.stdout.buffer.write(b'\n')


def cmd_ds_validate(args):
    source = Path(args.mirror_dir).expanduser()
    files, errors = validate_design_system_dir(source)
    if errors:
        report_ds_errors(errors)
    emit({'ok': True, 'dir': str(source.resolve()), 'files': sorted(files)})


def local_ds_summary_markdown():
    source = runtime_design_system_dir()
    path = source / 'design-system.json'
    if path.is_symlink() or not path.is_file():
        return None
    try:
        manifest = json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return None
    if not isinstance(manifest, dict):
        return None
    name = manifest.get('name') or 'Design system'
    version = manifest.get('version') or '(none)'
    themes = manifest.get('themes') if isinstance(manifest.get('themes'), list) else []
    lines = [
        '# %s' % name, '',
        '- Version: %s' % version,
        '- Themes: %s' % (', '.join(str(item) for item in themes) or 'light'),
        '', '## Tokens', '',
        '| Token | Light | Dark | Description |',
        '| --- | --- | --- | --- |',
    ]
    for token in manifest.get('tokens') or []:
        if not isinstance(token, dict):
            continue
        lines.append('| `%s` | %s | %s | %s |' % (
            token.get('name') or '', token.get('value') or '',
            token.get('dark_value') or '', token.get('description') or ''))
    lines.extend(['', '## Components', ''])
    for component in manifest.get('components') or []:
        if not isinstance(component, dict):
            continue
        lines.append('### %s (`%s`)' % (component.get('name') or component.get('id') or '', component.get('id') or ''))
        if component.get('description'):
            lines.extend(['', str(component.get('description')).strip()])
        for state in component.get('states') or []:
            if not isinstance(state, dict):
                continue
            lines.extend(['', '**%s**' % (state.get('name') or 'State'), '', '```html',
                          str(state.get('html') or '').strip(), '```'])
        lines.append('')
    lines.extend([
        '## Usage', '',
        '- Bound canvases (`project.json` `"design_system": true`) auto-inject `/ds/tokens.css` and `/ds/components.css`. Do not repeat those `<link>` tags in `frames/*.html`.',
        '- Reuse the token variables and component classes / HTML skeletons above. Do not hardcode colours, spacing, or radii.',
        '- Dark mode is `data-theme="dark"` on each `.phone`. The host sets that from `body.dark`; do not invent a separate dark-mode frame.',
        '',
    ])
    return '\n'.join(lines)


def cmd_ds_summary(args, config):
    remote = default_remote(config, args)
    if remote is None:
        text = local_ds_summary_markdown()
        if text is None:
            raise UicError('No design system mirror is installed')
        sys.stdout.write(text)
        if not text.endswith('\n'):
            sys.stdout.write('\n')
        return
    url = remote['origin'] + '/ds/summary.md'
    _status, body, _headers = http_request('GET', url, raw=True)
    sys.stdout.buffer.write(body)
    if body and not body.endswith(b'\n'):
        sys.stdout.buffer.write(b'\n')


def cmd_ds_push(args, config):
    source = Path(args.mirror_dir).expanduser()
    files, errors = validate_design_system_dir(source)
    if errors:
        report_ds_errors(errors)
    remote = default_remote(config, args)
    if remote is None:
        raise UicError('Pass --server or set a default server')
    token = explicit_token(args)
    if token is None:
        token = remote.get('token') or token_for_origin(config, remote['origin'], args)
    try:
        _status, body, _headers = http_request(
            'PUT', remote['origin'] + '/api/design-system', token=token, body=ds_payload_from_files(files))
    except UicError as error:
        raise error
    emit(body if isinstance(body, dict) else {'installed': True})


def cmd_config(args):
    path = config_path(args.config)
    data = load_config(path)
    action = args.config_command
    if action == 'set':
        name = args.name.strip()
        if not name:
            raise UicError('Server name is required')
        origin = normalize_origin(args.url)
        token = args.token_value
        if token is None:
            raise UicError('Pass --token')
        servers = dict(data.get('servers') or {})
        servers[name] = {'url': origin, 'token': token}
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
                'token': mask_token(entry.get('token') or ''),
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
        'remote_write_enabled': bool(body.get('remote_write_enabled')),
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
    _status, body, _headers = http_request('GET', url)
    emit(body)


def cmd_create(args, config):
    name = normalize_display_name(args.name)
    flag = getattr(args, 'design_system', None)
    if getattr(args, 'dir', None) and not getattr(args, 'server', None):
        emit(local_create_canvas(args.dir, name, flag))
        return
    remote = default_remote(config, args)
    if remote is None:
        if getattr(args, 'dir', None):
            emit(local_create_canvas(args.dir, name, flag))
            return
        raise UicError('Pass --server for a remote create, or --dir for a local canvas directory')
    token = explicit_token(args)
    if token is None:
        token = remote.get('token') or token_for_origin(config, remote['origin'], args)
    payload = {'name': name}
    if flag is True or flag is False:
        payload['design_system'] = flag
    _status, body, _headers = http_request(
        'POST', remote['origin'] + '/api/canvases', token=token, body=payload)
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
    _status, body, _headers = http_request('GET', _files_url(target))
    emit(body)


def cmd_get(args, config):
    target = resolve_target(args.target, config, args)
    relpath = normalize_relpath(args.relpath)
    if target.kind == 'local':
        _rel, data = local_read_file(target.path, relpath)
    else:
        _status, data, _headers = http_request('GET', _files_url(target, relpath), raw=True)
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
        'PUT', _files_url(target, relpath), token=target.token, body=data, content_type=content_type)
    emit(body if body is not None else {'path': relpath, 'written': True})


def cmd_rm(args, config):
    target = resolve_target(args.target, config, args)
    relpath = normalize_relpath(args.relpath)
    if target.kind == 'local':
        emit(local_delete_file(target.path, relpath))
        return
    _status, body, _headers = http_request(
        'DELETE', _files_url(target, relpath), token=target.token)
    emit(body if body is not None else {'path': relpath, 'deleted': True})


def cmd_comments(args, config):
    target = resolve_target(args.target, config, args)
    if target.kind == 'local':
        emit(local_comments(target.path))
        return
    url = target.origin + '/c/%s/api/comments' % quote(target.canvas_id, safe='')
    _status, body, _headers = http_request('GET', url)
    emit(body)


def cmd_reply(args, config):
    target = resolve_target(args.target, config, args)
    if target.kind == 'local':
        emit({'comment': local_reply(target.path, args.comment_id, args.text)})
        return
    url = target.origin + '/api/canvases/%s/comments/%s/reply' % (
        quote(target.canvas_id, safe=''), quote(args.comment_id, safe=''))
    _status, body, _headers = http_request(
        'POST', url, token=target.token, body={'text': args.text})
    emit(body)


def cmd_snapshot(args, config):
    target = resolve_target(args.target, config, args)
    if target.kind == 'local':
        emit(local_snapshot(target.path, args.label))
        return
    payload = {}
    if args.label:
        payload['label'] = args.label
    url = target.origin + '/api/canvases/%s/snapshots' % quote(target.canvas_id, safe='')
    _status, body, _headers = http_request('POST', url, token=target.token, body=payload)
    emit(body)


def add_common(parser, suppress=False):
    default = argparse.SUPPRESS if suppress else None
    parser.add_argument('--config', default=default,
                        help='client config path (default ~/.config/easy-ui-canvas/config.json)')
    parser.add_argument('--token', default=default, help='Bearer token override for this call')
    parser.add_argument('--server', default=default, help='configured server name or list origin URL')
    parser.add_argument('--dir', default=default, help='local runtime or canvas directory')


def fill_common(args):
    for name in ('config', 'token', 'server', 'dir'):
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
    setter = config_sub.add_parser('set', help='save a server URL and token')
    setter.add_argument('--config', default=argparse.SUPPRESS,
                        help='client config path (default ~/.config/easy-ui-canvas/config.json)')
    setter.add_argument('name')
    setter.add_argument('--url', required=True)
    setter.add_argument('--token', dest='token_value', required=True)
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

    ping = sub.add_parser('ping', help='read /healthz on a list server')
    add_common(ping, suppress=True)

    listing = sub.add_parser('list', help='list canvases')
    add_common(listing, suppress=True)
    listing.add_argument('--archived', action='store_true')

    create = sub.add_parser('create', help='create a canvas')
    add_common(create, suppress=True)
    create.add_argument('name')
    ds_create = create.add_mutually_exclusive_group()
    ds_create.add_argument('--design-system', dest='design_system', action='store_true', default=None)
    ds_create.add_argument('--no-design-system', dest='design_system', action='store_false')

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

    ds = sub.add_parser('ds', help='design system mirror commands')
    add_common(ds, suppress=True)
    ds_sub = ds.add_subparsers(dest='ds_command')
    ds_spec = ds_sub.add_parser('spec', help='print the design system mirror specification')
    add_common(ds_spec, suppress=True)
    ds_spec.add_argument('--lang', choices=['zh', 'en'])
    ds_validate = ds_sub.add_parser('validate', help='validate a local design system directory')
    add_common(ds_validate, suppress=True)
    ds_validate.add_argument('mirror_dir')
    ds_push = ds_sub.add_parser('push', help='validate and push a design system mirror')
    add_common(ds_push, suppress=True)
    ds_push.add_argument('mirror_dir')
    ds_summary = ds_sub.add_parser('summary', help='print the installed design system cheat sheet')
    add_common(ds_summary, suppress=True)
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
        if args.command == 'ping':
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
        elif args.command == 'ds':
            if not getattr(args, 'ds_command', None):
                raise UicError('Pass ds spec, validate, push, or summary')
            if args.ds_command == 'spec':
                cmd_ds_spec(args, config)
            elif args.ds_command == 'validate':
                cmd_ds_validate(args)
            elif args.ds_command == 'push':
                cmd_ds_push(args, config)
            elif args.ds_command == 'summary':
                cmd_ds_summary(args, config)
            else:
                raise UicError('Unknown ds command')
        else:
            raise UicError('Unknown command')
        return 0
    except UicError as error:
        fail(str(error), 1)
    except BrokenPipeError:
        return 0


if __name__ == '__main__':
    sys.exit(main())
