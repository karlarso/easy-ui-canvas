#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Easy UI Canvas: a local, multi-frame web canvas for UI exploration. Python standard library only (Python 3.9+).

Fixed runtime directory (~/ui-canvas-runtime or $UI_CANVAS_RUNTIME):
  canvases/<id>/          one canvas per directory (canvas.json + project data).
                          New ids are 1, 2, 3, … (shown to people as #1, #2, #3). The '#' is display-only.
                          Older canvases keep their 6-character id.
                          Existing canvases/<port>-<id>/ directories are still read.
  app/                    synced copy of this program, used by background processes
  run/ logs/ trash/ config/
  run/canvas.seq          last canvas number issued in this runtime (not reused after remove)
  run/app-pin/            copy of the code this list service started with; serve falls back to it
                          if an older copy overwrites app/
  AGENT.custom.md         optional list-wide Markdown appended to /agent and /agent.md.
                          Outside app/, so ensure-list and an app upgrade do not remove it.
  design-system/          optional single design-system mirror (design-system.json, tokens.css,
                          components.css, optional components.js). Served at /ds/.
A single list service (default port 4042) serves the list at / and every canvas at /c/<id>/.
`remove` writes canvas.json `archived_at` and leaves the directory in canvases/
(it is not deleted). A canvas with canvas.json `locked: true` cannot be archived
until `unlock`. `list --archived` and the list page show in-place archives and
legacy trash/<time>-<dirname>/ directories; `restore` clears `archived_at`, and
for a legacy trash directory also moves it back into canvases/<id>/.
The list and each canvas serve the same agent guide at /agent (HTML) and /agent.md
(plain Markdown). A non-empty AGENT.custom.md in the runtime root is appended to both
languages under "## Additional instructions". A canvas does not write that file.
The list and each canvas also serve the standalone CLI at /uic.py (read-only, no token).
The list's /healthz advertises id_schemes and routing "path". A list that lacks either
is an older process: ensure-list (and new, before it allocates) restarts it once.
Servers listen on 127.0.0.1 only unless --bind/--host or $UI_CANVAS_BIND says otherwise (there is no authentication).
"""
import argparse
import errno
import gzip
import hashlib
import hmac
import http.client
import ipaddress
import json
import math
import os
import plistlib
import random
import re
import secrets
import shutil
import signal
import socket
import sqlite3
import subprocess
import sys
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import datetime, timezone
from functools import partial
from html import escape
from html.parser import HTMLParser
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse
from urllib.request import Request, urlopen
from xml.sax.saxutils import escape as xml_escape

try:
    import fcntl
except ImportError:  # pragma: no cover - non-POSIX platforms are not supported for locking
    fcntl = None


def now():
    return datetime.now(timezone.utc).isoformat()

def inside(root, value):
    path = (root / value).resolve()
    if not path.is_relative_to(root.resolve()):
        raise ValueError(tr('s.pathOutside'))
    return path

def cgnat_address(value):
    """100.64.0.0/10 is the shared range Tailscale hands out, never a normal LAN."""
    try:
        return ipaddress.IPv4Address(value) in ipaddress.ip_network('100.64.0.0/10')
    except ipaddress.AddressValueError:
        return False

def lan_address(value):
    try:
        address = ipaddress.IPv4Address(value)
        return address.is_private and not address.is_loopback and not address.is_link_local and not address.is_unspecified and not cgnat_address(value)
    except ipaddress.AddressValueError:
        return False

def _tailscale_status_ips():
    """TailscaleIPs when this node is online.

    None when the CLI is missing or the probe failed (caller may fall back).
    [] when Tailscale is installed but not online. Does not contact other hosts.
    """
    executable = shutil.which('tailscale')
    if not executable:
        return None
    try:
        result = subprocess.run([executable, 'status', '--json'], capture_output=True, text=True, timeout=3, check=True)
        status = json.loads(result.stdout)
    except (OSError, ValueError, subprocess.SubprocessError):
        return None
    if status.get('BackendState') != 'Running' or not (status.get('Self') or {}).get('Online'):
        return []
    found = []
    for value in status.get('TailscaleIPs') or []:
        try:
            ipaddress.ip_address(value)
        except (TypeError, ValueError):
            continue
        found.append(value)
    return dedupe(found)

def _tailscale_v4(ips):
    """IPv4 Tailscale addresses from an already-fetched status, else CGNAT on local interfaces."""
    found = []
    if ips:
        for value in ips:
            try:
                if isinstance(ipaddress.ip_address(value), ipaddress.IPv4Address):
                    found.append(value)
            except ValueError:
                continue
    if found:
        return dedupe(found)
    # CLI missing from PATH (e.g. a launchd job) or Tailscale not running: any
    # 100.64.0.0/10 address bound to an interface is this node's Tailscale IP.
    return dedupe([value for _, value in interface_addresses() if cgnat_address(value)])

def tailscale_addresses():
    """Actual IPv4 addresses of an online Tailscale interface, in reported order."""
    return _tailscale_v4(_tailscale_status_ips())

# Interfaces that carry tunnels, overlays or host-only plumbing, never a LAN the user browses.
NON_LAN_PREFIXES = ('lo', 'gif', 'stf', 'awdl', 'llw', 'utun', 'tun', 'tap', 'wg', 'docker', 'veth', 'br-', 'bridge', 'ap', 'anpi')

def interface_addresses():
    """(interface, IPv4) pairs from up interfaces, cross-platform."""
    pairs = []
    executable = shutil.which('ip')
    if executable:
        try:
            result = subprocess.run([executable, '-j', '-4', 'address', 'show', 'up'], capture_output=True, text=True, timeout=2)
            for interface in json.loads(result.stdout):
                name = interface.get('ifname', '')
                for item in interface.get('addr_info', []):
                    if item.get('local'):
                        pairs.append((name, item['local']))
            if pairs:
                return pairs
        except (OSError, ValueError, subprocess.SubprocessError):
            pass
    executable = shutil.which('ifconfig')
    if not executable:
        return pairs
    try:
        result = subprocess.run([executable, '-a'], capture_output=True, text=True, timeout=2)
    except (OSError, subprocess.SubprocessError):
        return pairs
    name = ''
    for line in result.stdout.splitlines():
        if line and not line[0].isspace():
            name = line.split(':', 1)[0].strip()
            continue
        fields = line.split()
        if len(fields) >= 2 and fields[0] == 'inet':
            pairs.append((name, fields[1]))
    return pairs

def interface_ipv6_addresses():
    """IPv6 addresses on local interfaces. No route lookup and no remote scan.

    Link-local lines are left in the list; callers drop them. Empty when the
    platform tools are missing.
    """
    executable = shutil.which('ip')
    if executable:
        try:
            result = subprocess.run([executable, '-j', '-6', 'address', 'show', 'up'], capture_output=True, text=True, timeout=2)
            rows = []
            for interface in json.loads(result.stdout or '[]'):
                for item in interface.get('addr_info') or []:
                    local = item.get('local')
                    if not local or str(item.get('scope', '')).lower() == 'link':
                        continue
                    rows.append(local)
            if rows or result.returncode == 0:
                return rows
        except (OSError, ValueError, subprocess.SubprocessError):
            pass
    executable = shutil.which('ifconfig')
    if not executable:
        return []
    try:
        result = subprocess.run([executable, '-a'], capture_output=True, text=True, timeout=2)
    except (OSError, subprocess.SubprocessError):
        return []
    rows = []
    for line in result.stdout.splitlines():
        fields = line.split()
        if len(fields) >= 2 and fields[0] == 'inet6' and '<link>' not in line.lower():
            rows.append(fields[1].split('%', 1)[0])
    return rows

def dedupe(values):
    seen = set()
    result = []
    for value in values:
        if value in seen:
            continue
        seen.add(value)
        result.append(value)
    return result

def lan_addresses():
    """LAN IPv4 addresses on non-tunnel interfaces, with a route-probe fallback."""
    usable = [
        value
        for name, value in interface_addresses()
        if not name.startswith(NON_LAN_PREFIXES) and lan_address(value)
    ]
    if usable:
        return dedupe(usable)
    # No interface enumeration available: fall back to the default route and hostname.
    candidates = []
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
            # Route lookup only; no UDP payload is sent.
            probe.connect(('8.8.8.8', 80))
            candidates.append(probe.getsockname()[0])
    except OSError:
        pass
    try:
        candidates.extend(item[4][0] for item in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET))
    except OSError:
        pass
    return dedupe([value for value in candidates if lan_address(value)])

def _access_addresses_uncached():
    """Online Tailscale IPv4 addresses first, then actual LAN addresses; deduplicated."""
    ordered = [(value, 'tailscale') for value in tailscale_addresses()]
    ordered.extend((value, 'lan') for value in lan_addresses())
    seen = set()
    result = []
    for value, kind in ordered:
        if value in seen:
            continue
        seen.add(value)
        result.append((value, kind))
    return result

class Targets(HTMLParser):
    def __init__(self):
        super().__init__()
        self.items = {}
    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        key = attrs.get('data-ui-id')
        if key:
            if key == 'screen' or key in self.items or not key.replace('-', '').replace('_', '').isalnum():
                raise ValueError(tr('s.dupElement', key=key))
            self.items[key] = attrs.get('data-ui-label', key)

class AutoTargets(HTMLParser):
    """Inject targets into served fragments; never rewrite the design source."""
    def __init__(self, source):
        super().__init__()
        self.source = source
        self.digest = hashlib.sha256(source.encode()).hexdigest()
        self.offsets = [0]
        for line in source.splitlines(keepends=True):
            self.offsets.append(self.offsets[-1] + len(line))
        self.inserts = []
        self.index = 0

    def handle_starttag(self, tag, attrs):
        self.index += 1
        attrs = dict(attrs)
        if tag in ('style', 'script', 'link', 'meta', 'title', 'template') or attrs.get('data-ui-id'):
            return
        key = '__auto-' + self.digest[:24] + '-' + str(self.index)
        label = tag + ''.join('.' + value for value in attrs.get('class', '').split())
        line, column = self.getpos()
        start = self.offsets[line - 1] + column
        raw = self.get_starttag_text()
        end = start + len(raw) - (2 if raw.endswith('/>') else 1)
        self.inserts.append((end, ' data-ui-id="' + key + '" data-ui-label="' + escape(label, quote=True) + '"'))

    handle_startendtag = handle_starttag

    def annotated(self):
        self.feed(self.source)
        self.close()
        result = self.source
        for offset, value in reversed(self.inserts):
            result = result[:offset] + value + result[offset:]
        return result

def annotated_html(source):
    return AutoTargets(source).annotated()

NOTE_ORIGIN_MAX = 20000
NOTE_DEFAULT_WIDTH = 320

def frame_subtitle(frame):
    """The text under a frame title on the canvas (group / state); mirrors buildFrames() in canvas.js."""
    return ' / '.join(str(value) for value in (frame.get('group'), frame.get('state')) if value)

def frame_group(frame):
    """The group of a frame as the tile layout sees it: a non-blank string, else '' (mirrors tileGroupOf() in canvas.js)."""
    group = frame.get('group') if isinstance(frame, dict) else None
    return group if isinstance(group, str) and group.strip() else ''

def group_title_targets(frames):
    """[(target id, group name)] for every group title bar of the tile view: one per run of consecutive frames with the same group.
    A group has no id of its own, its name is the identifier: 'group~<name>~title', '~' and '%' in the name percent-escaped; a name that starts a later section again gets
    'group~<name>~<n>~title' (n = 2, 3, ...). Mirrors groupTitleIds() in canvas.js."""
    result = []
    seen = {}
    previous = ''
    for frame in frames:
        group = frame_group(frame)
        if group and group != previous:
            seen[group] = seen.get(group, 0) + 1
            escaped = group.replace('%', '%25').replace('~', '%7E')
            result.append(('group~' + escaped + ('~%d' % seen[group] if seen[group] > 1 else '') + '~title', group))
        previous = group
    return result

def number_in_range(value, high):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and 0 <= value <= high

def board_notes(root, config, frame_ids):
    """Validated project.notes: free-standing HTML blocks on the board, outside every frame. Returns [(note, source path)]."""
    raw = config.get('notes', [])
    if not isinstance(raw, list):
        raise ValueError(tr('s.notesFormat'))
    seen = set()
    result = []
    for note in raw:
        if (not isinstance(note, dict) or not valid_frame_id(note.get('id')) or note['id'] in seen or not isinstance(note.get('path'), str)
                or not number_in_range(note.get('x'), NOTE_ORIGIN_MAX) or not number_in_range(note.get('y'), NOTE_ORIGIN_MAX)
                or not (note.get('title') is None or isinstance(note['title'], str))):
            raise ValueError(tr('s.notesFormat'))
        width = note.get('width', NOTE_DEFAULT_WIDTH)
        if not isinstance(width, int) or isinstance(width, bool) or not 40 <= width <= 4000:
            raise ValueError(tr('s.notesFormat'))
        if note.get('anchor') is not None and note['anchor'] not in frame_ids:
            raise ValueError(tr('s.noteAnchor', id=note['id']))
        seen.add(note['id'])
        source = inside(root, note['path'])
        if note['path'].split('/')[0] != 'frames' or source.suffix != '.html' or not source.is_file():
            raise ValueError(tr('s.noteEntry', id=note['id']))
        result.append((note, source))
    return result

def fragment_paths(project):
    """Every HTML fragment a project serves with automatic targets: frames and notes (tolerant of odd snapshot data)."""
    paths = set()
    if isinstance(project, dict):
        for key in ('frames', 'notes'):
            items = project.get(key)
            for item in items if isinstance(items, list) else []:
                if isinstance(item, dict) and isinstance(item.get('path'), str):
                    paths.add(item['path'])
    return paths

def read_project_config(root):
    config = json.loads((root / 'project.json').read_text())
    for key in ('id', 'name', 'revision'):
        if not isinstance(config.get(key), str) or not config[key].strip():
            raise ValueError(tr('s.cfgMissing', key=key))
    if 'design_system' in config and not isinstance(config.get('design_system'), bool):
        raise ValueError(tr('s.designSystemFlag'))
    if not isinstance(config.get('columns', 3), int) or config.get('columns', 3) < 1:
        raise ValueError(tr('s.columns'))
    group_columns = config.get('groupColumns', {})
    if not isinstance(group_columns, dict) or any(
            not isinstance(value, int) or isinstance(value, bool) or value < 1 for value in group_columns.values()):
        raise ValueError(tr('s.groupColumns'))
    frames = config.get('frames', [])
    if not frames:
        raise ValueError(tr('s.oneFrame'))
    ids = set()
    frame_sources = []
    for frame in frames:
        fid = frame['id']
        if not isinstance(fid, str) or not fid.replace('-', '').replace('_', '').isalnum() or fid in ids:
            raise ValueError(tr('s.frameId'))
        ids.add(fid)
        for dim in ('width', 'height'):
            if not isinstance(frame[dim], int) or not 100 <= frame[dim] <= 4000:
                raise ValueError(tr('s.frameSize'))
        source = inside(root, frame['path'])
        if frame['path'].split('/')[0] != 'frames' or source.suffix != '.html' or not source.is_file():
            raise ValueError(tr('s.frameEntry'))
        frame_sources.append((frame, source))
    return config, frame_sources, board_notes(root, config, ids)

def manifest(root):
    config, frame_sources, note_sources = read_project_config(root)
    targets = {}
    for frame, source in frame_sources:
        fid = frame['id']
        html = source.read_text()
        parser = Targets()
        parser.feed(annotated_html(html))
        digest = hashlib.sha256(html.encode()).hexdigest()
        # targets[id] = (frame or None, label, source hash, position reference); the reference is only set for targets outside the phone
        targets[fid + '--screen'] = (frame, tr('c.wholeLayout', title=frame['title']), digest, None)
        # '~' cannot occur in frame or element ids, so these never collide with <frame id>--<element id>
        targets[fid + '~title'] = (frame, tr('c.frameTitle', title=frame['title']), digest, 'frame')
        subtitle = frame_subtitle(frame)
        if subtitle:
            targets[fid + '~subtitle'] = (frame, tr('c.frameSubtitle', text=subtitle), digest, 'frame')
        for key, label in parser.items.items():
            targets[fid + '--' + key] = (frame, label, digest, None)
    # Group title bars belong to the canvas, like notes: no frame, position relative to the board. A group is not a file, so the hash is that of its name.
    for target, group in group_title_targets(config['frames']):
        targets[target] = (None, tr('c.groupTitle', title=group), hashlib.sha256(group.encode()).hexdigest(), 'board')
    for note, source in note_sources:
        html = source.read_text()
        parser = Targets()
        parser.feed(annotated_html(html))
        digest = hashlib.sha256(html.encode()).hexdigest()
        base = '~note~' + note['id']
        targets[base] = (None, tr('c.noteWhole', title=note.get('title') or note['id']), digest, 'board')
        for key, label in parser.items.items():
            targets[base + '~' + key] = (None, label, digest, 'board')
    return config, targets

def database(root):
    runtime = root / 'runtime'
    runtime.mkdir(exist_ok=True)
    con = sqlite3.connect(runtime / 'feedback.sqlite3', timeout=5)
    con.execute('CREATE TABLE IF NOT EXISTS comments (id TEXT PRIMARY KEY, project TEXT NOT NULL, revision TEXT NOT NULL, client_id TEXT UNIQUE NOT NULL, payload TEXT NOT NULL)')
    return con

def read_comments(root, revision=None):
    con = database(root)
    try:
        query = 'SELECT payload FROM comments'
        params = ()
        if revision is not None:
            query += ' WHERE revision=?'
            params = (revision,)
        return [item for row in con.execute(query + ' ORDER BY rowid', params) if not (item := json.loads(row[0])).get('deleted_at')]
    finally:
        con.close()

def valid_comment_revision(revision):
    """A revision a client may address: the non-blank string it has open, not necessarily the live one."""
    return isinstance(revision, str) and bool(revision.strip())

def comment_revision(data, config):
    """Revision a comment write is stored under.

    project_id must be this canvas. revision is whatever the open page loaded; it is not
    compared to the live project.revision and it is not rewritten to the live one.
    """
    revision = data.get('revision') if isinstance(data, dict) else None
    if not isinstance(data, dict) or data.get('project_id') != config['id'] or not valid_comment_revision(revision):
        raise ValueError(tr('s.projectMismatch'))
    return revision

def comment_list_revision(query, live):
    """GET /api/comments revision: the query value, or the live revision when the query is omitted."""
    chosen = parse_qs(query).get('revision', [None])[0]
    if chosen is None:
        return live
    if not valid_comment_revision(chosen):
        raise ValueError(tr('s.projectMismatch'))
    return chosen

def targets_for_revision(root, config, live_targets, revision):
    """Manifest a new comment's target must exist in.

    The live revision uses the live manifest (the files an open page loads). An older
    revision uses snapshots/<revision>/ when that directory is a snapshot of this same
    project — the copy `snapshot` keeps before a bump. With no usable snapshot, the live
    files are the only manifest still on disk, so the target has to exist there.
    """
    if revision == config['revision']:
        return live_targets
    snap = snapshot_dir(root, revision)
    if snap is None:
        return live_targets
    try:
        snap_config, snap_targets = manifest(snap)
    except (OSError, ValueError, KeyError, TypeError):
        return live_targets
    if not isinstance(snap_config, dict) or snap_config.get('id') != config['id']:
        return live_targets
    return snap_targets

REGION_TARGET = '~board~region'
REGION_TARGET_MAX = 50


def finite_number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def parse_region(raw):
    if not isinstance(raw, dict):
        raise ValueError(tr('s.badRegion'))
    region = {}
    for axis in ('x', 'y', 'w', 'h'):
        value = raw.get(axis)
        if not finite_number(value):
            raise ValueError(tr('s.badRegion'))
        region[axis] = round(float(value), 6)
    if not (region['w'] > 0 and region['h'] > 0):
        raise ValueError(tr('s.badRegion'))
    return region


def parse_region_targets(raw, manifest_targets):
    if not isinstance(raw, list):
        raise ValueError(tr('s.badTargets'))
    if len(raw) > REGION_TARGET_MAX:
        raise ValueError(tr('s.tooManyTargets'))
    parsed = []
    for item in raw:
        if not isinstance(item, dict):
            raise ValueError(tr('s.badTargets'))
        target = item.get('target')
        if not isinstance(target, str) or target not in manifest_targets:
            raise ValueError(tr('s.noElement'))
        frame, label, _digest, _ref = manifest_targets[target]
        parsed.append({'target': target, 'frame_id': frame['id'] if frame else '', 'frame': frame['title'] if frame else tr('c.canvas'), 'element': label})
    return parsed


def region_comment(data, config, revision, manifest_targets, text, cid):
    if data.get('target') != REGION_TARGET:
        raise ValueError(tr('s.noElement'))
    region = parse_region(data.get('region'))
    hits = parse_region_targets(data.get('targets'), manifest_targets)
    frame_id = data.get('frame_id') if isinstance(data.get('frame_id'), str) else ''
    if frame_id:
        frame_title = None
        for frame, _label, _digest, _ref in manifest_targets.values():
            if frame and frame.get('id') == frame_id:
                frame_title = frame.get('title') or frame_id
                break
        if frame_title is None:
            raise ValueError(tr('s.badRegion'))
    else:
        frame_id, frame_title = '', tr('c.canvasArea')
    element = tr('c.regionN', n=len(hits)) if hits else tr('c.regionEmpty')
    digest = hashlib.sha256(json.dumps({'region': region, 'targets': [item['target'] for item in hits]}, sort_keys=True, separators=(',', ':')).encode()).hexdigest()
    return {'id': str(uuid.uuid4()), 'project_id': config['id'], 'revision': revision, 'frame_id': frame_id, 'frame': frame_title, 'target': REGION_TARGET, 'element': element, 'text': text, 'created_at': now(), 'status': 'pending', 'replies': [], 'source_hash': digest, 'excerpt': str(data.get('excerpt', element))[:500], 'kind': 'region', 'region': region, 'targets': hits}


def comments_report(root, config, all_revisions):
    """CLI `comments` payload. The default list is the live revision only.

    Comments saved by a tab that is still showing an older revision are omitted from that
    list. other_revisions (revision → count) is set when any such comments exist, so a
    reader of the current revision does not miss them. --all returns every revision and
    leaves the key off.
    """
    current = config['revision']
    comments = read_comments(root, None if all_revisions else current)
    payload = {'project_id': config['id'], 'comments': comments}
    if not all_revisions:
        others = {}
        for item in read_comments(root, None):
            rev = item.get('revision')
            if isinstance(rev, str) and rev != current:
                others[rev] = others.get(rev, 0) + 1
        if others:
            payload['other_revisions'] = {rev: others[rev] for rev in sorted(others)}
    return payload

# ---------------------------------------------------------------------------
# Read-only access to version snapshots (snapshots/<rev>/)
# ---------------------------------------------------------------------------
SNAPSHOT_REV_RE = re.compile(r'[A-Za-z0-9._-]+')
SNAPSHOT_JSON_LIMIT = 8 * 1024 * 1024

def snapshot_dir(root, rev):
    """Directory of snapshot `rev`, or None. Only a real (non-symlink) direct child of snapshots/ qualifies."""
    if not isinstance(rev, str) or not 0 < len(rev) <= 120 or rev.startswith('.') or not SNAPSHOT_REV_RE.fullmatch(rev):
        return None
    base = Path(root) / 'snapshots'
    if base.is_symlink() or not base.is_dir():
        return None
    snap = base / rev
    if snap.is_symlink() or not snap.is_dir() or snap.resolve().parent != base.resolve():
        return None
    try:
        if rev not in os.listdir(str(base)):  # exact name only: case-insensitive filesystems (macOS) would alias R9 to r9
            return None
    except OSError:
        return None
    return snap

def snapshot_json(snap, name):
    """Parsed snapshots/<rev>/<name>; None when missing, a symlink, oversized or not valid JSON."""
    path = snap / name
    try:
        if path.is_symlink() or not path.is_file() or path.stat().st_size > SNAPSHOT_JSON_LIMIT:
            return None
        return json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return None

def snapshot_file(snap, relative):
    """A regular file inside snap/frames or snap/media (no '..', no symlink anywhere on the way), else None."""
    parts = relative.split('/')
    if len(parts) < 2 or parts[0] not in ('frames', 'media') or any(part in ('', '.', '..') for part in parts) or '\x00' in relative or '\\' in relative:
        return None
    folder = snap / parts[0]
    if folder.is_symlink() or not folder.is_dir():
        return None
    current = folder
    for part in parts[1:]:
        current = current / part
        if current.is_symlink():
            return None
    target = current.resolve()
    if not target.is_relative_to(folder.resolve()) or not target.is_file():
        return None
    return target

DESIGN_NAME = 'DESIGN.md'
DESIGN_LIMIT = 1024 * 1024

def read_design(folder):
    """DESIGN.md of a canvas root or a snapshot directory, by this fixed name only (never a caller-supplied path).
    Returns (status, text): ('ok', str), ('missing', None) or ('toobig', None). A symlink or non-regular file counts as missing."""
    folder = Path(folder)
    try:
        if DESIGN_NAME not in os.listdir(str(folder)):  # exact name only (case-insensitive filesystems would alias design.md)
            return 'missing', None
        path = folder / DESIGN_NAME
        if path.is_symlink() or not path.is_file():
            return 'missing', None
        if path.stat().st_size > DESIGN_LIMIT:
            return 'toobig', None
        return 'ok', path.read_bytes().decode('utf-8', errors='replace')
    except OSError:
        return 'missing', None

def snapshot_sort_key(rev):
    return [(1, int(piece), '') if piece.isdigit() else (0, 0, piece.lower()) for piece in re.split(r'(\d+)', rev) if piece]

def snapshot_comments(snap):
    data = snapshot_json(snap, 'comments.json')
    return [item for item in data if isinstance(item, dict)] if isinstance(data, list) else []

# ---------------------------------------------------------------------------
# Phone preview (/m/): read-only, one frame at a time. Start frame resolution lives here so it is
# decided on the server (and is testable with curl); navigation (data-goto) is client side.
# ---------------------------------------------------------------------------
def uic_device_class(user_agent):
    """Same classes as uicDeviceClass in canvas.js, without touch points (a request has no pointer). Macintosh is not a phone."""
    ua = user_agent or ''
    if re.search(r'iPad', ua, re.I):
        return 'tablet'
    if re.search(r'iPhone|iPod|Windows Phone|IEMobile|BlackBerry|Opera Mini|Opera Mobi', ua, re.I):
        return 'phone'
    if re.search(r'Android', ua, re.I):
        return 'phone' if re.search(r'Mobile', ua, re.I) else 'tablet'
    if re.search(r'webOS|Kindle|Silk|PlayBook|Tablet', ua, re.I):
        return 'tablet'
    return 'desktop'

def phone_canvas_redirect(user_agent, query, base=''):
    """A phone opening the canvas shell goes to /m/ with the same query. A tablet or a desktop stays, whatever the window width."""
    if uic_device_class(user_agent) != 'phone':
        return None
    prefix = base if isinstance(base, str) else ''
    return prefix + '/m/' + (('?' + query) if query else '')

def is_mobile_path(path):
    return path == '/m' or path.startswith('/m/')

def valid_frame_id(value):
    return isinstance(value, str) and bool(value) and len(value) <= 120 and value.replace('-', '').replace('_', '').isalnum()

def pick_flow_start(ids, flow_start, want):
    """?start= wins, then project.flow_start, then the first frame; unknown ids fall through to the next choice."""
    for candidate in (want, flow_start):
        if isinstance(candidate, str) and candidate in ids:
            return candidate
    return ids[0]

def mobile_boot(root, config, rev, want):
    """Everything /m/ needs to start, as a JSON-able dict. CanvasError(404) for an unknown or unreadable rev."""
    root = Path(root)
    snap = snapshot_dir(root, rev) if rev else None  # same rev rules as /api/snapshots
    snap_project = snapshot_json(snap, 'project.json') if snap is not None else None
    live_fallback = False
    if rev and (not isinstance(snap_project, dict) or not isinstance(snap_project.get('frames'), list)):
        if snap is None and rev == config.get('revision'):
            live_fallback = True
        else:
            raise CanvasError(tr('s.noHistory'), 404)
    if rev and not live_fallback:
        project = snap_project
        def read(path):
            target = snapshot_file(snap, path)
            return target.read_text(encoding='utf-8') if target is not None and target.suffix == '.html' else None
    else:
        project = config
        def read(path):
            target = inside(root, path)
            return target.read_text(encoding='utf-8') if path.split('/')[0] == 'frames' and target.suffix == '.html' and target.is_file() else None
    frames = []
    seen = set()
    for item in project['frames']:
        if not isinstance(item, dict) or not valid_frame_id(item.get('id')) or item['id'] in seen or not isinstance(item.get('path'), str):
            continue
        seen.add(item['id'])
        size = [item.get(key) if isinstance(item.get(key), int) and 100 <= item[key] <= 4000 else default for key, default in (('width', 390), ('height', 820))]
        frames.append({'id': item['id'], 'title': str(item.get('title') or item['id']), 'width': size[0], 'height': size[1], 'path': item['path']})
    if not frames:
        raise CanvasError(tr('s.noHistoryFrames'), 404)
    flow_start = project.get('flow_start') if isinstance(project.get('flow_start'), str) else None
    start = pick_flow_start([frame['id'] for frame in frames], flow_start, want)
    html = None
    try:
        text = read(next(frame['path'] for frame in frames if frame['id'] == start))
        html = annotated_html(text) if text is not None else None
    except (ValueError, OSError):
        html = None
    return {'rev': rev or None, 'snapshot': bool(rev and not live_fallback),
            'name': project.get('name') if isinstance(project.get('name'), str) else '',
            'revision': project.get('revision') if isinstance(project.get('revision'), str) else '',
            'flow_start': flow_start, 'start': start, 'frames': frames, 'html': html}

def render_mobile_page(boot, runtime=None, root=None, canvas_base=''):
    template = (BUNDLE / 'assets' / 'mobile.html').read_text(encoding='utf-8')
    blob = json.dumps(boot, ensure_ascii=False)
    for raw, safe in (('<', '\\u003c'), ('>', '\\u003e'), ('&', '\\u0026'), ('\u2028', '\\u2028'), ('\u2029', '\\u2029')):
        blob = blob.replace(raw, safe)  # keeps the JSON inert inside <script type="application/json">
    title = escape(boot['name'] or tr('m.defaultName'), quote=True)
    page = template.replace('<!--M-TITLE-->', title)
    page = page.replace('<!--M-BOOT-->', '<script type="application/json" id="m-boot">' + blob + '</script>')
    page = inject_i18n(page, runtime) if runtime is not None else page
    if root is not None:
        rev = boot.get('rev') if boot.get('snapshot') else None
        page = inject_host_design_system(page, root, runtime, rev, canvas_base)
    return page

def mobile_missing_page():
    return ('<!doctype html><html lang="' + current_lang() + '"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">'
            '<title>' + escape(tr('s.mobileMissingTitle')) + '</title></head><body style="font:15px/1.6 -apple-system,sans-serif;padding:32px 24px;color:#2c3a45">'
            '<p>' + escape(tr('s.mobileMissingBody')) + '</p><p><a href="/m/">' + escape(tr('s.mobileOpenLatest')) + '</a></p></body></html>')

def list_snapshots(root, current_revision=None):
    """Cheap summaries (two small JSON reads per snapshot), newest version number first."""
    base = Path(root) / 'snapshots'
    if base.is_symlink() or not base.is_dir():
        return []
    items = []
    for entry in base.iterdir():
        snap = snapshot_dir(root, entry.name)
        if snap is None:
            continue
        project = snapshot_json(snap, 'project.json')
        comments = snapshot_json(snap, 'comments.json')
        valid = isinstance(project, dict) and isinstance(project.get('frames'), list)
        try:
            marker = snap / 'comments.json'
            stamp = (marker if marker.is_file() and not marker.is_symlink() else snap).stat().st_mtime
            created = datetime.fromtimestamp(stamp, timezone.utc).isoformat()
        except OSError:
            created = None
        items.append({'rev': entry.name, 'revision': project.get('revision') if valid else None,
                      'name': project.get('name') if valid else None, 'created_at': created, 'valid': valid,
                      'frames': len(project['frames']) if valid else None,
                      'comments': len([c for c in comments if isinstance(c, dict)]) if isinstance(comments, list) else 0,
                      'current': entry.name == current_revision})
    items.sort(key=lambda item: snapshot_sort_key(item['rev']), reverse=True)
    return items

_ADDRESS_CACHE = {'at': 0.0, 'value': None}

def access_addresses():
    """Cached for 30 s: the Tailscale CLI probe can be slow when tailscaled is down."""
    if _ADDRESS_CACHE['value'] is None or time.time() - _ADDRESS_CACHE['at'] > 30:
        _ADDRESS_CACHE['value'] = _access_addresses_uncached()
        _ADDRESS_CACHE['at'] = time.time()
    return list(_ADDRESS_CACHE['value'])

# ---------------------------------------------------------------------------
# i18n (zh / en). One dictionary, assets/i18n.json, shared with the browser code.
# The language is stored once per runtime directory (config/lang.json), so every
# canvas process, the list service and the CLI agree. Unset: follow the browser/locale.
# ---------------------------------------------------------------------------
LANGS = ('zh', 'en')
_I18N = {'data': None, 'cli': None}
_REQUEST = threading.local()
LOOPBACK_HOSTS = ('127.0.0.1', '::1', 'localhost')

def i18n_dict():
    if _I18N['data'] is None:
        try:
            _I18N['data'] = json.loads((BUNDLE / 'assets' / 'i18n.json').read_text(encoding='utf-8'))
        except (OSError, ValueError):
            _I18N['data'] = {'zh': {}, 'en': {}}
    return _I18N['data']

def lang_from_locale(value):
    """'zh-CN,zh;q=0.9' / 'zh_CN.UTF-8' -> 'zh'; anything else -> 'en'."""
    first = re.split(r'[,;]', value or '')[0].strip().lower()
    return 'zh' if first.startswith('zh') else 'en'

def lang_config_path(runtime):
    return Path(runtime) / 'config' / 'lang.json'

def stored_lang(runtime):
    """'zh' | 'en' | None (never chosen: follow the browser)."""
    try:
        value = json.loads(lang_config_path(runtime).read_text(encoding='utf-8')).get('lang')
    except (OSError, ValueError, AttributeError):
        return None
    return value if value in LANGS else None

def save_lang(runtime, value):
    if value not in LANGS and value is not None:
        raise CanvasError(tr('s.badLang'), 400)
    path = lang_config_path(runtime)
    path.parent.mkdir(parents=True, exist_ok=True)
    write_json_atomic(path, {'lang': value})

def lang_state(runtime, accept=None):
    stored = stored_lang(runtime)
    return {'lang': stored, 'effective': stored or lang_from_locale(accept), 'supported': list(LANGS)}

def request_lang(headers, runtime):
    """Per request: X-UIC-Lang (what the page shows) > stored choice > Accept-Language."""
    explicit = (headers.get('X-UIC-Lang') or '').strip().lower()
    if explicit in LANGS:
        return explicit
    return stored_lang(runtime) or lang_from_locale(headers.get('Accept-Language'))

def _argv_runtime():
    argv = sys.argv[1:]
    for index, item in enumerate(argv):
        if item == '--runtime-dir' and index + 1 < len(argv):
            return argv[index + 1]
        if item.startswith('--runtime-dir='):
            return item.split('=', 1)[1]
    return None

def cli_lang():
    """Command line: $UI_CANVAS_LANG > stored choice > locale ($LC_ALL, $LC_MESSAGES, $LANG) > en."""
    forced = os.environ.get('UI_CANVAS_LANG', '').strip().lower()
    if forced in LANGS:
        return forced
    stored = stored_lang(runtime_dir(_argv_runtime()))
    if stored:
        return stored
    for name in ('LC_ALL', 'LC_MESSAGES', 'LANG'):
        if os.environ.get(name):
            return lang_from_locale(os.environ[name])
    return 'en'

def current_lang():
    lang = getattr(_REQUEST, 'lang', None)
    if lang:
        return lang
    if _I18N['cli'] is None:
        _I18N['cli'] = cli_lang()
    return _I18N['cli']

def tr(message_id, **params):
    # Named message_id so key= can fill the {key} placeholder (s.dupElement, s.cfgMissing).
    table = i18n_dict()
    text = table.get(current_lang(), {}).get(message_id)
    if text is None:
        text = table.get('en', {}).get(message_id, message_id)
    return re.sub(r'\{(\w+)\}', lambda m: str(params.get(m.group(1), m.group(0))), text)

def inject_i18n(page, runtime):
    """Put the dictionary and the stored language choice into an HTML page (<!--UIC-I18N--> placeholder)."""
    blob = json.dumps(i18n_dict(), ensure_ascii=False, separators=(',', ':'))
    for raw, safe in (('<', '\\u003c'), ('>', '\\u003e'), ('&', '\\u0026'), ('\u2028', '\\u2028'), ('\u2029', '\\u2029')):
        blob = blob.replace(raw, safe)
    script = '<script>window.UIC_LANG=%s;window.UIC_DICT=%s;</script><script src="/tool/i18n.js"></script>' % (json.dumps(stored_lang(runtime)), blob)
    return page.replace('<!--UIC-I18N-->', script, 1)

def default_bind():
    """Loopback unless the user opts in (--bind/--host or $UI_CANVAS_BIND). There is no authentication."""
    return os.environ.get('UI_CANVAS_BIND', '').strip() or '127.0.0.1'

def bind_is_loopback(bind):
    values = [value.strip() for value in (bind or '').split(',') if value.strip()]
    return bool(values) and all(value in LOOPBACK_HOSTS for value in values)

# gzip for text responses (HTML, CSS, JS, JSON, Markdown) when the client accepts it. Nothing is cached: Cache-Control stays as each caller sets it.
GZIP_TYPES = ('text/html', 'text/css', 'text/javascript', 'application/javascript', 'application/json', 'text/markdown')
GZIP_MIN = 512

def accepts_gzip(header):
    """True when an Accept-Encoding header allows gzip (explicitly, or through '*'), honouring q=0."""
    codings = {}
    for part in (header or '').split(','):
        name, _, params = part.partition(';')
        name = name.strip().lower()
        if not name:
            continue
        q = 1.0
        for param in params.split(';'):
            key, _, value = param.partition('=')
            if key.strip().lower() == 'q':
                try:
                    q = float(value.strip())
                except ValueError:
                    q = 0.0
        codings[name] = q
    if 'gzip' in codings:
        return codings['gzip'] > 0
    return codings.get('*', 0) > 0

class RequestMixin:
    """Per-request language and, for loopback-only servers, a Host header allowlist (DNS-rebinding guard)."""
    def lang_runtime(self):
        raise NotImplementedError
    def parse_request(self):
        if not super().parse_request():
            return False
        _REQUEST.lang = request_lang(self.headers, self.lang_runtime())
        if self.ctx.get('loopback_only'):
            try:
                name = urlparse('//' + (self.headers.get('Host') or '')).hostname
            except ValueError:
                name = None
            if name not in LOOPBACK_HOSTS:
                self.send_error(403, 'Host header not allowed')
                return False
        return True
    def send_body(self, status, data, content_type, *headers):
        """Send a complete response. Text types are gzip-compressed when the request accepts it (Content-Length is the
        compressed size; Vary: Accept-Encoding on every compressible response). Extra headers are (name, value) pairs."""
        compressible = content_type.split(';')[0].strip().lower() in GZIP_TYPES
        encoded = compressible and len(data) >= GZIP_MIN and accepts_gzip(self.headers.get('Accept-Encoding'))
        if encoded:
            data = gzip.compress(data, compresslevel=6, mtime=0)
        self.send_response(status)
        self.send_header('Content-Type', content_type)
        if encoded:
            self.send_header('Content-Encoding', 'gzip')
        if compressible:
            self.send_header('Vary', 'Accept-Encoding')
        self.send_header('Content-Length', str(len(data)))
        for name, value in headers:
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(data)
    def lang_get(self):
        return self.reply_json(200, lang_state(self.lang_runtime(), self.headers.get('Accept-Language')))
    def lang_post(self):
        origin = self.headers.get('Origin')
        if origin and urlparse(origin).netloc != self.headers.get('Host'):
            return self.reply_json(403, {'error': tr('s.originMismatch')})
        site = self.headers.get('Sec-Fetch-Site')
        if site and site not in ('same-origin', 'none'):
            return self.reply_json(403, {'error': tr('s.originMismatch')})
        try:
            length = int(self.headers.get('Content-Length', '0'))
            if not 0 < length <= 2000:
                raise ValueError(tr('s.badSize'))
            body = json.loads(self.rfile.read(length))
            value = body.get('lang') if isinstance(body, dict) else None
            if value in ('auto', ''):
                value = None
            if value is not None and value not in LANGS:
                raise ValueError(tr('s.badLang'))
        except (ValueError, TypeError) as error:
            return self.reply_json(400, {'error': str(error)})
        save_lang(self.lang_runtime(), value)
        _REQUEST.lang = request_lang(self.headers, self.lang_runtime())
        if hasattr(self, 'lang_changed'):
            self.lang_changed()
        return self.reply_json(200, lang_state(self.lang_runtime(), self.headers.get('Accept-Language')))
    def agent_doc_lang(self):
        """Language for /agent and /agent.md. ?lang=zh|en wins; otherwise the request language."""
        want = (parse_qs(urlparse(self.path).query).get('lang') or [''])[0].strip().lower()
        if want in LANGS:
            return want, True
        return current_lang(), False
    def agent_markdown(self):
        lang, forced = self.agent_doc_lang()
        path = BUNDLE / 'assets' / ('agent.%s.md' % lang)
        if not path.is_file():
            path = BUNDLE / 'assets' / 'agent.en.md'
            lang, forced = 'en', forced
        if not path.is_file():
            return None, lang, forced
        text = path.read_text(encoding='utf-8')
        status, custom = read_agent_custom(self.lang_runtime())
        if status == 'ok':
            text = compose_agent_markdown(text, custom)
        return text, lang, forced
    def send_agent_md(self):
        """GET /agent.md: the agent guide as plain Markdown. Same text on the list and on a canvas."""
        text, lang, _forced = self.agent_markdown()
        if text is None:
            return self.send_error(404)
        self.send_body(200, text.encode('utf-8'), 'text/markdown; charset=utf-8',
                       ('Cache-Control', 'no-store'), ('Content-Language', lang),
                       ('X-Content-Type-Options', 'nosniff'))
    def send_agent_page(self):
        """GET /agent: the same guide in a simple page. The raw file stays at /agent.md."""
        text, lang, forced = self.agent_markdown()
        template = BUNDLE / 'assets' / 'agent.html'
        if text is None or not template.is_file():
            return self.send_error(404)
        page = template.read_text(encoding='utf-8')
        raw = '/agent.md' + ('?lang=%s' % lang if forced else '')
        page = page.replace('href="/agent.md"', 'href="%s"' % raw)
        page = page.replace('<!--AGENT-MD-->', escape(text), 1)
        if lang == 'zh':
            page = page.replace('<html lang="en">', '<html lang="zh-CN">', 1)
        page = inject_i18n(page, self.lang_runtime())
        self.send_body(200, page.encode('utf-8'), 'text/html; charset=utf-8',
                       ('Cache-Control', 'no-store'), ('Content-Language', lang))
    def send_uic_py(self):
        """GET /uic.py: the standalone CLI from this running app copy. Read-only, no token."""
        path = BUNDLE / 'scripts' / 'uic.py'
        if not path.is_file():
            return self.send_error(404)
        self.send_body(200, path.read_bytes(), 'text/x-python; charset=utf-8',
                       ('Cache-Control', 'no-store'),
                       ('X-Content-Type-Options', 'nosniff'))

# ---------------------------------------------------------------------------
# Runtime layout, configuration
# ---------------------------------------------------------------------------
BUNDLE = Path(__file__).resolve().parent.parent
STATES = ('pending', 'changed', 'discussion')
SERVE_MARKER = 'ui-canvas-serve'
DEFAULT_LIST_PORT = 4042
# SemVer 2.0.0 of this program. Distinct from bundle_version() (the 12-char content hash
# stored in runtime/app/VERSION). Copied with this file by sync_app and pin_app.
APP_VERSION = '1.2.1'
SEMVER_RE = re.compile(
    r'^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)'
    r'(?:-((?:0|[1-9]\d*|\d*[a-zA-Z-][0-9a-zA-Z-]*)(?:\.(?:0|[1-9]\d*|\d*[a-zA-Z-][0-9a-zA-Z-]*))*))?'
    r'(?:\+([0-9a-zA-Z-]+(?:\.[0-9a-zA-Z-]+)*))?$'
)
UPDATE_CHECK_URL = 'https://api.github.com/repos/karlarso/easy-ui-canvas/releases/latest'
UPDATE_CHECK_TTL = 6 * 3600
UPDATE_CHECK_FAIL_TTL = 15 * 60
UPDATE_CHECK_TIMEOUT = 3
_UPDATE_LOCK = threading.Lock()
_UPDATE_CACHE = {'latest': None, 'release_url': None, 'checked_at': None, 'checked_mono': 0.0,
                 'failed': False, 'inflight': False}
# New canvases are numbered 1, 2, 3, … like GitHub pull requests. The stored id is the decimal
# text ("1"), never "#1": '#' is a URL fragment and a shell comment, so it stays out of directory
# names, canvas.json, healthz.id and API paths. People see display_id ("#1") instead.
# Canvases created before numbering keep a legacy id of exactly 6 lowercase letters or digits.
# A legacy id can be 6 digits (the old alphabet included 2-9). Those are not sequence numbers;
# canvas.json id_scheme "number" marks a numbered canvas so a 6-digit legacy id cannot move the counter.
NUMERIC_ID_RE = re.compile(r'^[1-9]\d*$')
CANVAS_ID_RE = re.compile(r'^(?:[1-9]\d*|[a-z0-9]{6})$')
# A hand-made name such as canvases/2024-10 matches this pattern (port 2024, id 10) but is not a
# canvas. scan_canvases and the counter ignore it unless canvas.json or project.json is present.
DIR_RE = re.compile(r'^(\d{2,5})-([1-9]\d*|[a-z0-9]{6})$')
PLAIN_DIR_RE = re.compile(r'^([1-9]\d*|[a-z0-9]{6})$')
# Display name shared by canvas.json and project.json. `new` and `rename` use the same limit.
NAME_MAX = 100
TRASH_CANVAS_RE = re.compile(r'^\d{8}-\d{6}-(\d{2,5})-([1-9]\d*|[a-z0-9]{6})(?:-\d+)?$')
TRASH_PLAIN_RE = re.compile(r'^\d{8}-\d{6}-([1-9]\d*|[a-z0-9]{6})(?:-\d+)?$')
TMP_CANVAS_RE = re.compile(r'^\.tmp-([1-9]\d*|[a-z0-9]{6})$')
CANVAS_ROUTE_RE = re.compile(r'^/c/([^/]+)(/.*)?$')
ROUTING_MARKER = 'ui-canvas-routing:path'
SEQ_FILE = 'canvas.seq'
SEQ_LOCK = 'canvas.seq.lock'
# Capability advertised by list /healthz. The marker is a source literal so a downgraded
# canvas.py (an older copy's sync_app overwrote runtime/app) can be told apart from this one.
# Keep this exact line in every future version that can serve numbered canvases.
# script_supports_numbered_ids reads the file text; it does not import the module.
# Do not build the string by concatenation, and do not delete the line when adding a scheme:
# extend this literal and ID_SCHEMES together.
ID_SCHEMES = ('legacy', 'number')
ID_SCHEMES_MARKER = 'ui-canvas-id-schemes:legacy,number'
APP_PIN = 'app-pin'
MAX_CANVAS_NUMBER = 10**15 - 1  # 15 digits; keeps directory names short even if the counter file is corrupt
EXIT_PORT_IN_USE = 98
LAUNCH_LABEL = 'com.easy-ui-canvas.list'
APP_FILES = ('scripts/canvas.py', 'scripts/uic.py', 'scripts/export_ui.py', 'scripts/export-ui.cjs', 'scripts/ui-canvas-list.plist.template')
APP_DIRS = ('assets', 'examples')
# List-wide notes appended to /agent and /agent.md on the list and on each canvas.
# One file, both languages, fixed name in the runtime root (never a caller-supplied path).
# app/ sync and ensure-list do not touch it. A canvas reads it and does not write it.
AGENT_CUSTOM_NAME = 'AGENT.custom.md'
AGENT_CUSTOM_LIMIT = 64 * 1024  # 64 KiB of UTF-8
AGENT_CUSTOM_HEADING = '## Additional instructions'
# JSON quoting can grow a 64 KiB document. Refuse a raw body well above that before parsing it.
AGENT_CUSTOM_BODY_LIMIT = AGENT_CUSTOM_LIMIT * 6 + 1024


class CanvasError(Exception):
    """Expected failure with an HTTP-like status (404 missing, 409 conflict, 400 bad input ...)."""
    def __init__(self, message, status=400, code=None):
        super().__init__(message)
        self.status = status
        self.code = code


def runtime_dir(value=None):
    raw = value or os.environ.get('UI_CANVAS_RUNTIME') or '~/ui-canvas-runtime'
    return Path(raw).expanduser().resolve()

def list_port_value(value=None):
    raw = value if value else os.environ.get('UI_CANVAS_LIST_PORT')
    try:
        port = int(raw) if raw else DEFAULT_LIST_PORT
    except ValueError:
        raise CanvasError(tr('s.listPortInt'))
    if not 1 <= port <= 65535:
        raise CanvasError(tr('s.listPortBad'))
    return port

# Optional remote-write token. Process env UI_CANVAS_TOKEN wins over a .env file.
# Empty or whitespace-only values count as unconfigured. The raw token is never logged.
WRITE_TOKEN_ENV = 'UI_CANVAS_TOKEN'
ENV_FILE_ENV = 'UI_CANVAS_ENV_FILE'
_ENV_ASSIGN_RE = re.compile(r'^(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*)$')


def parse_env_text(text):
    """Parse a minimal .env document. Comments, blank lines, export, and quotes."""
    values = {}
    if text.startswith('\ufeff'):
        text = text[1:]
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith('#'):
            continue
        match = _ENV_ASSIGN_RE.match(line)
        if not match:
            continue
        key, rest = match.group(1), match.group(2).strip()
        values[key] = _env_value(rest)
    return values


def _env_value(rest):
    if not rest:
        return ''
    quote = rest[0]
    if quote in ('"', "'"):
        end = rest.find(quote, 1)
        return rest[1:] if end == -1 else rest[1:end]
    if ' #' in rest:
        rest = rest.split(' #', 1)[0].rstrip()
    return rest


def env_file_paths():
    """Lookup order: $UI_CANVAS_ENV_FILE, then cwd, runtime dir, and the install root."""
    explicit = os.environ.get(ENV_FILE_ENV, '').strip()
    if explicit:
        return [Path(explicit).expanduser()]
    found = []
    for path in (Path.cwd() / '.env', runtime_dir() / '.env', BUNDLE / '.env'):
        if path not in found:
            found.append(path)
    return found


def load_env_file():
    """Read the first existing .env candidate. Missing or unreadable files yield {}."""
    for path in env_file_paths():
        try:
            if path.is_file():
                return parse_env_text(path.read_text(encoding='utf-8'))
        except OSError:
            continue
    return {}


def _normalize_write_token(value):
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def configured_write_token():
    """Non-empty write token, or None. Process env wins over .env, including an empty env value."""
    if WRITE_TOKEN_ENV in os.environ:
        return _normalize_write_token(os.environ.get(WRITE_TOKEN_ENV))
    return _normalize_write_token(load_env_file().get(WRITE_TOKEN_ENV))


def remote_write_enabled():
    return configured_write_token() is not None


def _write_tokens_equal(provided, expected):
    """Constant-time compare. Hash first so unequal lengths stay safe on Python 3.9."""
    left = hashlib.sha256(provided.encode('utf-8')).digest()
    right = hashlib.sha256(expected.encode('utf-8')).digest()
    return hmac.compare_digest(left, right)


def bearer_token_from_headers(headers):
    """Return the Bearer credential, or None when the header is missing or malformed."""
    raw = headers.get('Authorization') if headers is not None else None
    if not isinstance(raw, str):
        return None
    parts = raw.split(None, 1)
    if len(parts) != 2 or parts[0].lower() != 'bearer':
        return None
    token = parts[1].strip()
    return token or None


def remote_write_auth_failure(headers):
    """None when the remote-write request is authorized.

    Otherwise (status, payload) for a JSON error reply. 403 when no token is
    configured; 401 when the Bearer credential is missing, malformed, or wrong.
    The payload never includes the configured token.
    """
    expected = configured_write_token()
    if expected is None:
        return 403, {'error': tr('s.remoteWriteDisabled')}
    provided = bearer_token_from_headers(headers)
    if provided is None or not _write_tokens_equal(provided, expected):
        return 401, {'error': tr('s.remoteWriteUnauthorized')}
    return None

# Remote canvas content API. Reads stay open like the other list/canvas GETs.
# Writes require remote_write_auth_failure() and never use the browser Origin check.
REMOTE_FILE_LIMIT = 8 * 1024 * 1024
REMOTE_JSON_LIMIT = 8000
REMOTE_ROOT_FILES = ('project.json', 'DESIGN.md')
REMOTE_CONTENT_DIRS = ('frames', 'media')
REMOTE_FORBIDDEN_NAMES = ('canvas.json', 'comments.json', 'snapshots', 'runtime', 'logs', '.env')
REMOTE_DEFAULT_NAME = 'Untitled canvas'
REMOTE_FILES_RE = re.compile(r'^/api/canvases/([^/]+)/files(?:/(.*))?$')
REMOTE_REPLY_RE = re.compile(r'^/api/canvases/([^/]+)/comments/([^/]+)/reply/?$')
REMOTE_SNAPSHOT_RE = re.compile(r'^/api/canvases/([^/]+)/snapshots/?$')


def read_optional_json_body(handler, limit):
    """JSON object from a request body. An empty body is {}."""
    try:
        length = int(handler.headers.get('Content-Length', '0'))
    except ValueError:
        raise CanvasError(tr('s.badSize'))
    if length < 0:
        raise CanvasError(tr('s.badSize'))
    if length == 0:
        return {}
    if length > limit:
        drain_request_body(handler, length)
        raise CanvasError(tr('s.badSize'), 413)
    try:
        data = json.loads(handler.rfile.read(length))
    except ValueError:
        raise CanvasError(tr('s.bodyObject'))
    if not isinstance(data, dict):
        raise CanvasError(tr('s.bodyObject'))
    return data


def read_raw_body(handler, limit):
    """Raw request bytes. Empty is allowed. Over `limit` is 413."""
    try:
        length = int(handler.headers.get('Content-Length', '0'))
    except ValueError:
        raise CanvasError(tr('s.badSize'))
    if length < 0:
        raise CanvasError(tr('s.badSize'))
    if length > limit:
        drain_request_body(handler, length)
        raise CanvasError(tr('s.fileTooBig'), 413)
    if length == 0:
        return b''
    data = handler.rfile.read(length)
    if len(data) != length:
        raise CanvasError(tr('s.badSize'))
    return data


def write_bytes_atomic(path, data):
    """Write bytes through a sibling temp file, then replace."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name('.' + path.name + '.tmp-' + str(os.getpid()) + '-' + secrets.token_hex(3))
    try:
        tmp.write_bytes(data)
        os.replace(str(tmp), str(path))
    except Exception:
        try:
            tmp.unlink()
        except OSError:
            pass
        raise


def normalize_remote_relpath(raw):
    """Allow only project.json, DESIGN.md, frames/<subpath>, and media/<subpath>."""
    if not isinstance(raw, str) or not raw:
        raise CanvasError(tr('s.remotePathDenied'), 400)
    if '\x00' in raw or '\\' in raw or raw.startswith('/') or raw.startswith('\\'):
        raise CanvasError(tr('s.remotePathDenied'), 400)
    parts = raw.split('/')
    if any((not part) or part in ('.', '..') or part.startswith('.') for part in parts):
        raise CanvasError(tr('s.remotePathDenied'), 400)
    if raw in REMOTE_ROOT_FILES:
        return raw
    if parts[0] in REMOTE_CONTENT_DIRS and len(parts) >= 2:
        return '/'.join(parts)
    if parts[0] in REMOTE_FORBIDDEN_NAMES or raw in REMOTE_FORBIDDEN_NAMES:
        raise CanvasError(tr('s.remotePathDenied'), 403)
    raise CanvasError(tr('s.remotePathDenied'), 403)


def _remote_mtime(path):
    stamp = datetime.fromtimestamp(path.stat().st_mtime, timezone.utc).isoformat()
    return stamp


def _remote_walk_ok(path):
    try:
        return (not path.is_symlink()) and path.is_file()
    except OSError:
        return False


def list_remote_files(cdir):
    """Allowed content files under a canvas: relative path, size, and mtime."""
    cdir = Path(cdir)
    found = []
    for name in REMOTE_ROOT_FILES:
        path = cdir / name
        if _remote_walk_ok(path):
            found.append({'path': name, 'size': path.stat().st_size, 'mtime': _remote_mtime(path)})
    for folder in REMOTE_CONTENT_DIRS:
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
                if not _remote_walk_ok(path):
                    continue
                rel = path.relative_to(cdir).as_posix()
                try:
                    normalize_remote_relpath(rel)
                except CanvasError:
                    continue
                found.append({'path': rel, 'size': path.stat().st_size, 'mtime': _remote_mtime(path)})
    found.sort(key=lambda item: item['path'])
    return found


def remote_content_path(cdir, relpath, create_parents=False):
    """Resolved path for an allowed content file. Symlinks on the way are refused."""
    relpath = normalize_remote_relpath(relpath)
    cdir = Path(cdir)
    if cdir.is_symlink() or not cdir.is_dir():
        raise CanvasError(tr('s.badCanvasDir', name=cdir.name), 400)
    current = cdir
    parts = relpath.split('/')
    for index, part in enumerate(parts):
        current = current / part
        last = index == len(parts) - 1
        if current.is_symlink():
            raise CanvasError(tr('s.remotePathDenied'), 400)
        if last:
            break
        if current.exists():
            if not current.is_dir() or current.is_symlink():
                raise CanvasError(tr('s.remotePathDenied'), 400)
        elif create_parents:
            current.mkdir(parents=False, exist_ok=False)
        else:
            raise CanvasError(tr('s.noFile'), 404)
    try:
        resolved_root = cdir.resolve()
        resolved = current.resolve() if current.exists() else (current.parent.resolve() / current.name)
    except OSError:
        raise CanvasError(tr('s.remotePathDenied'), 400)
    if not resolved.is_relative_to(resolved_root):
        raise CanvasError(tr('s.pathOutside'), 400)
    return current, relpath


def read_remote_file(cdir, relpath):
    target, relpath = remote_content_path(cdir, relpath, create_parents=False)
    if target.is_symlink() or not target.is_file():
        raise CanvasError(tr('s.noFile'), 404)
    if target.stat().st_size > REMOTE_FILE_LIMIT:
        raise CanvasError(tr('s.fileTooBig'), 413)
    return relpath, target.read_bytes()


def _validate_remote_project_bytes(data):
    try:
        text = data.decode('utf-8')
        project = json.loads(text)
    except (UnicodeDecodeError, ValueError):
        raise CanvasError(tr('s.projectJsonInvalid'), 400)
    if not isinstance(project, dict):
        raise CanvasError(tr('s.projectJsonInvalid'), 400)
    for key in ('id', 'name', 'revision'):
        if not isinstance(project.get(key), str) or not project[key].strip():
            raise CanvasError(tr('s.cfgMissing', key=key), 400)
    normalize_display_name(project['name'])
    return project


def write_remote_file(cdir, relpath, data):
    """Atomically write an allowed content file. project.json name stays dual-written."""
    refuse_if_archived(cdir)
    if not isinstance(data, (bytes, bytearray)):
        raise CanvasError(tr('s.badSize'))
    if len(data) > REMOTE_FILE_LIMIT:
        raise CanvasError(tr('s.fileTooBig'), 413)
    target, relpath = remote_content_path(cdir, relpath, create_parents=True)
    if target.exists() and (target.is_symlink() or not target.is_file()):
        raise CanvasError(tr('s.remotePathDenied'), 400)
    if relpath == 'project.json':
        return _write_remote_project(cdir, target, bytes(data))
    write_bytes_atomic(target, bytes(data))
    return {'path': relpath, 'size': len(data), 'written': True}


def _write_remote_project(cdir, target, data):
    project = _validate_remote_project_bytes(data)
    name = normalize_display_name(project['name'])
    canvas_path = Path(cdir) / 'canvas.json'
    try:
        meta = _read_json_file(canvas_path)
    except (OSError, ValueError):
        raise CanvasError(tr('s.canvasJsonBad'), 409)
    if not isinstance(meta, dict):
        raise CanvasError(tr('s.canvasJsonBad'), 409)
    previous = target.read_bytes() if target.is_file() and not target.is_symlink() else None
    previous_meta = canvas_path.read_bytes() if canvas_path.is_file() and not canvas_path.is_symlink() else None
    write_bytes_atomic(target, data)
    try:
        read_project_config(cdir)
    except (ValueError, KeyError, OSError, TypeError) as error:
        if previous is None:
            try:
                target.unlink()
            except OSError:
                pass
        else:
            write_bytes_atomic(target, previous)
        raise CanvasError(tr('s.projectJsonInvalid') + ': ' + str(error), 400)
    if meta.get('name') != name:
        updated = dict(meta)
        updated['name'] = name
        try:
            write_json_atomic(canvas_path, updated)
        except OSError:
            if previous is not None:
                write_bytes_atomic(target, previous)
            if previous_meta is not None:
                try:
                    canvas_path.write_bytes(previous_meta)
                except OSError:
                    pass
            raise CanvasError(tr('s.canvasJsonBad'), 500)
    return {'path': 'project.json', 'size': len(data), 'written': True, 'name': name}


def delete_remote_file(cdir, relpath):
    refuse_if_archived(cdir)
    target, relpath = remote_content_path(cdir, relpath, create_parents=False)
    if relpath == 'project.json':
        raise CanvasError(tr('s.keepProjectJson'), 409)
    if target.is_symlink() or not target.is_file():
        raise CanvasError(tr('s.noFile'), 404)
    target.unlink()
    return {'path': relpath, 'deleted': True}


def reply_to_comment(root, comment_id, text, status='changed'):
    """Append a reply the same way `canvas.py reply` does. Schema stays unchanged."""
    if not isinstance(comment_id, str) or not comment_id.strip():
        raise CanvasError(tr('s.noComment'), 404)
    if status not in STATES:
        raise CanvasError(tr('s.badStatus'))
    if not isinstance(text, str):
        raise CanvasError(tr('s.commentLen'))
    con = database(root)
    try:
        with con:
            row = con.execute('SELECT payload FROM comments WHERE id=?', (comment_id,)).fetchone()
            if not row:
                raise CanvasError(tr('s.noComment'), 404)
            comment = json.loads(row[0])
            replies = comment.get('replies')
            if not isinstance(replies, list):
                replies = []
                comment['replies'] = replies
            replies.append({'text': text, 'created_at': now(), 'status': status})
            comment['status'] = status
            con.execute('UPDATE comments SET payload=? WHERE id=?', (json.dumps(comment, ensure_ascii=False), comment_id))
    finally:
        con.close()
    return comment


def create_canvas_snapshot(root, revision=None):
    """Copy the live canvas into snapshots/<revision>/, matching `canvas.py snapshot`."""
    root = Path(root)
    refuse_if_archived(root)
    config, _ = manifest(root)
    live = config['revision']
    if revision is None or revision == '':
        revision = live
    if not isinstance(revision, str) or not revision.strip():
        raise CanvasError(tr('s.projectMismatch'), 400)
    revision = revision.strip()
    if revision != live:
        raise CanvasError(tr('s.projectMismatch'), 409)
    dest = inside(root / 'snapshots', revision)
    if dest.exists():
        raise CanvasError(tr('s.snapExists'), 409)
    dest.mkdir(parents=True)
    shutil.copy2(root / 'project.json', dest / 'project.json')
    for folder in ('frames', 'media'):
        if (root / folder).exists():
            shutil.copytree(root / folder, dest / folder)
    if read_design(root)[0] != 'missing':
        shutil.copy2(root / DESIGN_NAME, dest / DESIGN_NAME)
    (dest / 'comments.json').write_text(json.dumps(read_comments(root, config['revision']), ensure_ascii=False, indent=2))
    freeze_snapshot_design_system(root, dest)
    return {'snapshot': str(dest), 'rev': revision}


def canvases_dir(runtime):
    return runtime / 'canvases'

def ensure_runtime(runtime):
    for name in ('canvases', 'run', 'logs', 'trash'):
        (runtime / name).mkdir(parents=True, exist_ok=True)

def display_canvas_id(cid, scheme=None):
    """Human form. Numbered canvases gain a leading '#'; legacy ids are unchanged.

    Six digits are ambiguous (a legacy random id can be all digits). Only id_scheme "number"
    earns a '#' in that case. Shorter and longer numbers are unambiguous.
    """
    if not isinstance(cid, str) or not NUMERIC_ID_RE.fullmatch(cid):
        return cid if isinstance(cid, str) else ''
    if len(cid) == 6 and scheme != 'number':
        return cid
    return '#' + cid

def normalize_canvas_id(value):
    """Accept '1', '#1' and a legacy 6-character id. Return the stored form (no '#').

    The whole token is stripped, then a leading '#' must be followed immediately by the digits.
    '# 1' is rejected. '  #12  ' is still '#12'.
    """
    if not isinstance(value, str):
        raise CanvasError(tr('s.idInvalid'), 400)
    text = value.strip()
    if text.startswith('#'):
        body = text[1:]
        if not NUMERIC_ID_RE.fullmatch(body):
            raise CanvasError(tr('s.idInvalid'), 400)
        return body
    if CANVAS_ID_RE.fullmatch(text):
        return text
    raise CanvasError(tr('s.idInvalid'), 400)

def _read_seq(path):
    """Last issued number, or 0 when the file is missing or not a plausible counter.

    Only a missing file is an empty counter. Permission errors and other IO or decode
    failures propagate: treating them as 0 would reissue a number (for example after
    trash was emptied and the counter file could not be read).
    """
    try:
        text = path.read_text(encoding='ascii')
    except FileNotFoundError:
        return 0
    text = text.strip()
    if re.fullmatch(r'0|[1-9]\d{0,14}', text):
        return int(text)
    return 0

def _fsync_file(fd):
    """Flush a file (or directory) fd. On macOS, also ask the disk to flush its cache."""
    os.fsync(fd)
    if sys.platform != 'darwin' or fcntl is None:
        return
    full = getattr(fcntl, 'F_FULLFSYNC', None)
    if full is None:
        return
    try:
        fcntl.fcntl(fd, full)
    except OSError:
        pass

def _write_all(fd, payload):
    view = memoryview(payload)
    while len(view):
        written = os.write(fd, view)
        if not written:
            raise OSError(errno.EIO, 'short write to ' + SEQ_FILE)
        view = view[written:]

def _cleanup_stale_seq_tmps(directory):
    """Drop .canvas.seq.tmp-<pid> left by a crash. Leave a tmp whose pid is still running."""
    try:
        entries = list(directory.iterdir())
    except OSError:
        return
    prefix = '.' + SEQ_FILE + '.tmp-'
    me = os.getpid()
    for entry in entries:
        if not entry.name.startswith(prefix):
            continue
        tail = entry.name[len(prefix):]
        if not tail.isdigit():
            continue
        pid = int(tail)
        if pid != me and pid_alive(pid):
            continue
        try:
            entry.unlink()
        except OSError:
            pass

def _write_seq(path, number):
    """Atomically publish the last issued number and flush it before returning."""
    path.parent.mkdir(parents=True, exist_ok=True)
    _cleanup_stale_seq_tmps(path.parent)
    payload = (str(number) + '\n').encode('ascii')
    tmp = path.with_name('.' + SEQ_FILE + '.tmp-' + str(os.getpid()))
    fd = os.open(str(tmp), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o644)
    try:
        _write_all(fd, payload)
        _fsync_file(fd)
    except BaseException:
        os.close(fd)
        try:
            os.unlink(str(tmp))
        except OSError:
            pass
        raise
    os.close(fd)
    os.replace(tmp, path)
    dirfd = os.open(str(path.parent), os.O_RDONLY)
    try:
        _fsync_file(dirfd)
    finally:
        os.close(dirfd)

def _sequence_value(cid, entry):
    """How far this id pushes the counter. Legacy ids, including 6-digit ones, push it by 0."""
    if not isinstance(cid, str) or not NUMERIC_ID_RE.fullmatch(cid) or len(cid) > 15:
        return 0
    if len(cid) == 6:
        meta = read_canvas_json(entry)
        if not isinstance(meta, dict) or meta.get('id_scheme') != 'number':
            return 0
    return int(cid)

def _is_canvas_dir(entry):
    """True when this directory is a canvas, or when we cannot tell (do not reuse its number).

    An empty name that merely matches DIR_RE, such as canvases/2024-10, is not a canvas.
    canvas.json or project.json makes it one (project.json alone is metadata_missing).
    """
    try:
        return (entry / 'canvas.json').is_file() or (entry / 'project.json').is_file()
    except OSError:
        return True

def parse_live_dir(name):
    """(cid, legacy) for canvases/<id>/ or canvases/<port>-<id>/, else None."""
    if not isinstance(name, str):
        return None
    if PLAIN_DIR_RE.fullmatch(name):
        return name, False
    match = DIR_RE.fullmatch(name)
    if match:
        return match.group(2), True
    return None

def parse_trash_name(name):
    """(cid, live_dir_name) for trash/<ts>-<id>/ or trash/<ts>-<port>-<id>/, else None.

    Legacy names are tried first: `<ts>-4123-1` is port 4123 canvas 1, not canvas 4123
    with a collision suffix.
    """
    if not isinstance(name, str):
        return None
    match = TRASH_CANVAS_RE.fullmatch(name)
    if match:
        return match.group(2), '%s-%s' % (match.group(1), match.group(2))
    match = TRASH_PLAIN_RE.fullmatch(name)
    if match:
        return match.group(1), match.group(1)
    return None

def canvas_url_path(cid):
    return '/c/%s/' % cid

def iter_issued_ids(runtime, strict=False):
    """(stored id, directory) for live canvases, half-created temps and trashed canvases.

    A directory listing that fails is skipped when the counter file is the high-water mark.
    strict is set when canvas.seq is missing: swallowing the error then would look like an
    empty runtime and reuse a number that is still on disk.
    """
    root = canvases_dir(runtime)
    try:
        entries = list(root.iterdir()) if root.is_dir() else []
    except OSError:
        if strict:
            raise
        entries = []
    for entry in entries:
        parsed = parse_live_dir(entry.name)
        if parsed:
            if _is_canvas_dir(entry):
                yield parsed[0], entry
            continue
        match = TMP_CANVAS_RE.match(entry.name)
        if match:
            yield match.group(1), entry
    trash = runtime / 'trash'
    try:
        trashed = list(trash.iterdir()) if trash.is_dir() else []
    except OSError:
        if strict:
            raise
        trashed = []
    for entry in trashed:
        parsed = parse_trash_name(entry.name)
        if parsed:
            yield parsed[0], entry

def allocate_canvas_id(runtime):
    """Next canvas number for this runtime. Monotonic: remove never hands a number out again.

    Serialized with flock on run/canvas.seq.lock, so two processes creating canvases at once
    cannot take the same number. The counter is one runtime directory (the workspace), not one
    design project and not one machine. The number is synced to disk before the lock is released,
    which is before the canvas directory is published, so a crash skips a number instead of
    repeating it. Caller may also hold run/create.lock; this lock is the one that protects the counter.
    """
    ensure_runtime(runtime)
    with file_lock(runtime / 'run' / SEQ_LOCK, 180):
        seq_path = runtime / 'run' / SEQ_FILE
        known = set()
        # Missing counter file: a failed directory listing must not look like "nothing issued".
        strict = not seq_path.is_file()
        floor = _read_seq(seq_path)
        for cid, entry in iter_issued_ids(runtime, strict=strict):
            known.add(cid)
            floor = max(floor, _sequence_value(cid, entry))
        nxt = floor + 1
        while str(nxt) in known:
            nxt += 1
            if nxt > MAX_CANVAS_NUMBER:
                raise CanvasError(tr('s.idExhausted'), 503)
        if nxt > MAX_CANVAS_NUMBER:
            raise CanvasError(tr('s.idExhausted'), 503)
        _write_seq(seq_path, nxt)
        return str(nxt)

def timestamp():
    return datetime.now().strftime('%Y%m%d-%H%M%S')

def emit(value):
    print(json.dumps(value, ensure_ascii=False, indent=2), flush=True)

def fail(message, code=1, **extra):
    data = {'error': message}
    data.update(extra)
    print(json.dumps(data, ensure_ascii=False), file=sys.stderr, flush=True)
    sys.exit(code)


# ---------------------------------------------------------------------------
# Locks
# ---------------------------------------------------------------------------
@contextmanager
def file_lock(path, timeout):
    """flock(2) based lock; the kernel releases it when the process exits (no stale locks)."""
    if fcntl is None:
        raise CanvasError(tr('s.noFlock'), 500)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(str(path), os.O_RDWR | os.O_CREAT, 0o644)
    try:
        deadline = time.time() + timeout
        while True:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except OSError as error:
                if error.errno not in (errno.EAGAIN, errno.EACCES, errno.EWOULDBLOCK):
                    raise
                if time.time() > deadline:
                    raise CanvasError(tr('s.lockTimeout', name=path.name), 503)
                time.sleep(0.05)
        yield
    finally:
        os.close(fd)

def create_lock(runtime, timeout=180):
    return file_lock(runtime / 'run' / 'create.lock', timeout)


# ---------------------------------------------------------------------------
# App sync (code copy that background processes run from)
# ---------------------------------------------------------------------------
def _bundle_files(base):
    found = []
    for rel in APP_FILES:
        if (base / rel).is_file():
            found.append(rel)
    for folder in APP_DIRS:
        root = base / folder
        if root.is_dir():
            for path in sorted(root.rglob('*')):
                if path.is_file() and '__pycache__' not in path.parts and not path.name.startswith('.'):
                    found.append(path.relative_to(base).as_posix())
    return sorted(found)

def bundle_version(base=None):
    """Content hash of the app files. An app copy carries it in VERSION."""
    base = Path(base) if base else BUNDLE
    marker = base / 'VERSION'
    if marker.is_file():
        try:
            return marker.read_text().strip()
        except OSError:
            pass
    digest = hashlib.sha256()
    for rel in _bundle_files(base):
        digest.update(rel.encode() + b'\0')
        digest.update((base / rel).read_bytes() + b'\0')
    return digest.hexdigest()[:12]

def parse_stable_semver(value):
    """Return (major, minor, patch) for a stable SemVer tag, or None."""
    if not isinstance(value, str):
        return None
    text = value.strip()
    if text[:1] in 'vV':
        text = text[1:]
    if not text or '-' in text:
        return None
    if '+' in text:
        text = text.split('+', 1)[0]
    match = SEMVER_RE.fullmatch(text)
    if not match or match.group(4):
        return None
    return int(match.group(1)), int(match.group(2)), int(match.group(3))

def semver_newer(remote, current):
    """True when remote is a stable SemVer strictly greater than current."""
    left, right = parse_stable_semver(remote), parse_stable_semver(current)
    return bool(left and right and left > right)

def update_check_disabled():
    return os.environ.get('UI_CANVAS_DISABLE_UPDATE_CHECK') == '1'

def fetch_latest_release():
    """GET GitHub releases/latest. Tests replace this seam. Raises on any failure."""
    request = Request(UPDATE_CHECK_URL, headers={
        'Accept': 'application/vnd.github+json',
        'User-Agent': 'easy-ui-canvas/%s' % APP_VERSION,
    })
    with urlopen(request, timeout=UPDATE_CHECK_TIMEOUT) as response:
        payload = json.loads(response.read().decode('utf-8'))
    if not isinstance(payload, dict) or payload.get('draft') or payload.get('prerelease'):
        raise ValueError('not a stable release')
    tag = payload.get('tag_name')
    parsed = parse_stable_semver(tag)
    if not parsed:
        raise ValueError('unstable tag')
    latest = '%d.%d.%d' % parsed
    url = payload.get('html_url')
    if not isinstance(url, str) or not url.startswith('https://'):
        raise ValueError('missing release url')
    return latest, url

def reset_update_check_cache():
    """Clear the in-memory update-check cache. Tests use this between cases."""
    with _UPDATE_LOCK:
        _UPDATE_CACHE.update({'latest': None, 'release_url': None, 'checked_at': None,
                              'checked_mono': 0.0, 'failed': False, 'inflight': False})

def _update_cache_fresh(now):
    checked = _UPDATE_CACHE['checked_mono']
    if not checked:
        return False
    ttl = UPDATE_CHECK_FAIL_TTL if _UPDATE_CACHE['failed'] else UPDATE_CHECK_TTL
    return (now - checked) < ttl

def _store_update_result(latest, release_url, failed):
    with _UPDATE_LOCK:
        _UPDATE_CACHE['latest'] = latest
        _UPDATE_CACHE['release_url'] = release_url
        _UPDATE_CACHE['checked_at'] = now()
        _UPDATE_CACHE['checked_mono'] = time.monotonic()
        _UPDATE_CACHE['failed'] = failed
        _UPDATE_CACHE['inflight'] = False

def _run_update_check():
    try:
        latest, release_url = fetch_latest_release()
        _store_update_result(latest, release_url, False)
    except Exception:
        _store_update_result(None, None, True)

def _schedule_update_check():
    with _UPDATE_LOCK:
        if _UPDATE_CACHE['inflight'] or _update_cache_fresh(time.monotonic()):
            return
        _UPDATE_CACHE['inflight'] = True
    thread = threading.Thread(target=_run_update_check, name='ui-canvas-update-check', daemon=True)
    thread.start()

def update_check_payload():
    """Read-only update status. Never blocks on the network."""
    current = APP_VERSION
    empty = {'current': current, 'latest': None, 'has_update': False, 'release_url': None, 'checked_at': None}
    if update_check_disabled():
        return empty
    _schedule_update_check()
    with _UPDATE_LOCK:
        latest = _UPDATE_CACHE['latest']
        release_url = _UPDATE_CACHE['release_url']
        checked_at = _UPDATE_CACHE['checked_at']
        failed = _UPDATE_CACHE['failed']
    if failed or not latest:
        return {'current': current, 'latest': None, 'has_update': False, 'release_url': None, 'checked_at': checked_at}
    has_update = bool(release_url) and semver_newer(latest, current)
    return {'current': current, 'latest': latest, 'has_update': has_update,
            'release_url': release_url if has_update else None, 'checked_at': checked_at}

def sync_app(runtime):
    """Copy this program into runtime/app (atomic per file, VERSION last). Returns the version."""
    dest = runtime / 'app'
    if dest.resolve() == BUNDLE.resolve():
        return bundle_version()
    version = bundle_version(BUNDLE)
    files = _bundle_files(BUNDLE)
    marker = dest / 'VERSION'
    try:
        current = marker.read_text().strip()
    except OSError:
        current = None
    if current == version and all((dest / rel).is_file() for rel in files):
        return version
    for rel in files:
        target = dest / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp = target.with_name('.' + target.name + '.tmp-' + str(os.getpid()) + '-' + secrets.token_hex(3))
        shutil.copy2(BUNDLE / rel, tmp)
        os.replace(tmp, target)
    tmp = marker.with_name('.VERSION.tmp-' + str(os.getpid()) + '-' + secrets.token_hex(3))
    tmp.write_text(version + '\n')
    os.replace(tmp, marker)
    return version

def script_supports_numbered_ids(path):
    """True when this canvas.py advertises numbered ids (the source contains the marker)."""
    try:
        text = Path(path).read_text(encoding='utf-8', errors='replace')
    except OSError:
        return False
    return ID_SCHEMES_MARKER in text

def _pin_is_current(dest, version, files):
    """True when dest is exactly this bundle: right VERSION, no files left from another version."""
    script = dest / 'scripts' / 'canvas.py'
    try:
        current = (dest / 'VERSION').read_text().strip()
    except OSError:
        return False
    if current != version or not script.is_file() or not script_supports_numbered_ids(script):
        return False
    if not all((dest / rel).is_file() for rel in files):
        return False
    expected = set(files)
    expected.add('VERSION')
    try:
        found = {path.relative_to(dest).as_posix() for path in dest.rglob('*') if path.is_file() and not path.name.startswith('.')}
    except OSError:
        return False
    return found == expected

def _replace_tree(staging, dest):
    """Publish staging as dest. A previous dest is removed only after the new tree is in place."""
    if not dest.exists():
        os.rename(staging, dest)
        return
    backup = dest.with_name('.' + dest.name + '.old-' + str(os.getpid()) + '-' + secrets.token_hex(3))
    os.rename(dest, backup)
    try:
        os.rename(staging, dest)
    except OSError:
        os.rename(backup, dest)
        raise
    shutil.rmtree(backup, ignore_errors=True)

def pin_app(runtime):
    """Copy the running bundle to runtime/run/app-pin.

    An older copy's sync_app overwrites runtime/app only. The pin lives under run/, which
    that sync does not touch, so a list that already speaks numbered ids can still spawn
    `serve` after a downgrade. The copy replaces the whole tree, so two versions starting
    at once cannot leave a mix of files. No-op when this process is already running from the pin.
    """
    dest = runtime / 'run' / APP_PIN
    with file_lock(runtime / 'run' / 'app-pin.lock', 30):
        try:
            if dest.exists() and dest.resolve() == BUNDLE.resolve():
                return dest
        except OSError:
            pass
        version = bundle_version(BUNDLE)
        files = _bundle_files(BUNDLE)
        if _pin_is_current(dest, version, files):
            return dest
        staging = runtime / 'run' / ('.' + APP_PIN + '.tmp-' + str(os.getpid()) + '-' + secrets.token_hex(3))
        shutil.rmtree(staging, ignore_errors=True)
        try:
            for rel in files:
                target = staging / rel
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(BUNDLE / rel, target)
            (staging / 'VERSION').parent.mkdir(parents=True, exist_ok=True)
            (staging / 'VERSION').write_text(version + '\n')
            _replace_tree(staging, dest)
        except BaseException:
            shutil.rmtree(staging, ignore_errors=True)
            raise
    return dest

def try_pin_app(runtime):
    """Pin the running bundle. A failure is logged and ignored: list-serve must still start."""
    try:
        return pin_app(runtime)
    except (OSError, CanvasError) as error:
        line = '%s pin_app failed: %s\n' % (now(), error)
        try:
            log = runtime / 'logs' / 'list.log'
            log.parent.mkdir(parents=True, exist_ok=True)
            with log.open('a', encoding='utf-8') as handle:
                handle.write(line)
        except OSError:
            print(line, file=sys.stderr, flush=True)
        return None

def app_script(runtime):
    """Script used to spawn serve and list-serve.

    Prefer runtime/app while it still understands numbered ids. After an older copy
    overwrites that file, use run/app-pin. Last resort is this file.
    """
    for script in (runtime / 'app' / 'scripts' / 'canvas.py',
                   runtime / 'run' / APP_PIN / 'scripts' / 'canvas.py'):
        if script.is_file() and script_supports_numbered_ids(script):
            return script
    return Path(__file__).resolve()


# ---------------------------------------------------------------------------
# Network helpers
# ---------------------------------------------------------------------------
def url_for(address, port, path='/'):
    host = '[' + address + ']' if ':' in address else address
    suffix = path if isinstance(path, str) and path.startswith('/') else '/'
    return f'http://{host}:{port}{suffix}'

def advertised_for(bind):
    """[(address, kind)] a service started with this bind setting can be reached on (loopback is always bound)."""
    bind = bind or default_bind()
    values = [value.strip() for value in bind.split(',') if value.strip()]
    wildcard = any(value in ('0.0.0.0', '::') for value in values)
    discovered = access_addresses() if bind == 'auto' or wildcard or not bind_is_loopback(bind) else []
    known = dict(discovered)
    if bind == 'auto' or wildcard:
        items = list(discovered)
    else:
        items = [(value, known.get(value, 'local-only' if value in LOOPBACK_HOSTS else 'explicit')) for value in values]
    if '127.0.0.1' not in [value for value, _ in items]:
        items.append(('127.0.0.1', 'local-only'))
    return items

def advertised_urls(port, bind=None, path='/'):
    """Concrete URLs for a service bound with `bind` (default: loopback only)."""
    return [{'url': url_for(value, port, path), 'access': kind, 'bind': value} for value, kind in advertised_for(bind)]

TAILSCALE_V6 = ipaddress.ip_network('fd7a:115c:a1e0::/48')

def parse_host_ip(value):
    """An IP from a bind address or URL host, or None. Brackets and a zone id are stripped."""
    text = str(value or '').strip()
    if text.startswith('[') and text.endswith(']'):
        text = text[1:-1]
    text = text.split('%', 1)[0].strip()
    if not text:
        return None
    try:
        return ipaddress.ip_address(text)
    except ValueError:
        return None

def _as_listener(item):
    if isinstance(item, str):
        return {'address': item.strip(), 'covers_v4': False}
    if isinstance(item, dict):
        return {'address': str(item.get('address') or '').strip(), 'covers_v4': bool(item.get('covers_v4'))}
    return {'address': '', 'covers_v4': False}

def listener_cover(listeners):
    """(covers every IPv4, covers every IPv6) from sockets that were actually bound.

    0.0.0.0 covers IPv4. :: covers IPv6, and IPv4 only when that socket is not IPV6_V6ONLY.
    """
    cover_v4 = False
    cover_v6 = False
    for item in listeners or []:
        spec = _as_listener(item)
        ip = parse_host_ip(spec['address'])
        if ip is None or not ip.is_unspecified:
            continue
        if ip.version == 4:
            cover_v4 = True
        else:
            cover_v6 = True
            if spec['covers_v4']:
                cover_v4 = True
    return cover_v4, cover_v6

def _ipv6_access_kind(ip):
    if ip.is_loopback:
        return 'local-only'
    if ip in TAILSCALE_V6:
        return 'tailscale'
    if ip.is_private:
        return 'lan'
    return 'explicit'

def _share_kind(ip, known):
    if ip in known:
        return known[ip]
    if ip.is_loopback:
        return 'local-only'
    if isinstance(ip, ipaddress.IPv4Address) and cgnat_address(str(ip)):
        return 'tailscale'
    if isinstance(ip, ipaddress.IPv4Address) and lan_address(str(ip)):
        return 'lan'
    if isinstance(ip, ipaddress.IPv6Address):
        return _ipv6_access_kind(ip)
    return 'explicit'

def _share_text(ip):
    return ip.compressed if isinstance(ip, ipaddress.IPv6Address) else str(ip)

def concrete_preview_addresses(listeners, v4_rows, v6_rows):
    """Shareable addresses inside the sockets this process actually bound.

    Wildcards stay listen-scope only: 0.0.0.0 and :: are never returned. A specific
    bind does not gain other interfaces. A wildcard is expanded with the addresses
    the caller already discovered locally (not with a remote scan). Link-local and
    multicast addresses are dropped. v4_rows / v6_rows are (address, kind) pairs.
    """
    specs = []
    cover_v4, cover_v6 = listener_cover(listeners)
    for item in listeners or []:
        ip = parse_host_ip(_as_listener(item)['address'])
        if ip is None or ip.is_unspecified:
            continue
        specs.append(ip)
    known = {}
    for rows in (v4_rows or [], v6_rows or []):
        for address, kind in rows:
            ip = parse_host_ip(address)
            if ip is not None and not ip.is_unspecified:
                known.setdefault(ip, kind)
    result = []
    seen = set()

    def add(ip, kind=None):
        if (ip is None or ip.is_unspecified or ip.is_link_local or ip.is_multicast
                or (isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None)):
            return
        in_spec = any(ip == spec for spec in specs)
        in_wild = (ip.version == 4 and cover_v4) or (ip.version == 6 and cover_v6)
        if not in_spec and not in_wild:
            return
        if ip in seen:
            return
        seen.add(ip)
        result.append({'address': _share_text(ip), 'access': kind or _share_kind(ip, known)})

    for ip in specs:
        add(ip)
    if cover_v4 or cover_v6:
        for address, kind in v4_rows or []:
            add(parse_host_ip(address), kind)
        for address, kind in v6_rows or []:
            add(parse_host_ip(address), kind)
        if cover_v4:
            add(ipaddress.ip_address('127.0.0.1'), 'local-only')
        if cover_v6:
            add(ipaddress.ip_address('::1'), 'local-only')
    return result

def _ipv6_share_rows(ips):
    """Concrete IPv6 addresses from a Tailscale status plus local interfaces."""
    rows = []
    for value in ips or []:
        ip = parse_host_ip(value)
        if isinstance(ip, ipaddress.IPv6Address):
            rows.append((_share_text(ip), _ipv6_access_kind(ip)))
    for value in interface_ipv6_addresses():
        ip = parse_host_ip(value)
        if isinstance(ip, ipaddress.IPv6Address):
            rows.append((_share_text(ip), _ipv6_access_kind(ip)))
    seen = set()
    result = []
    for address, kind in rows:
        if address in seen:
            continue
        seen.add(address)
        result.append((address, kind))
    return result

def _merge_access(tail_v4, lan):
    ordered = [(value, 'tailscale') for value in tail_v4]
    ordered.extend((value, 'lan') for value in lan)
    seen = set()
    result = []
    for value, kind in ordered:
        if value in seen:
            continue
        seen.add(value)
        result.append((value, kind))
    return result

def discover_for_preview(listeners):
    """Local addresses a wildcard listener can be shared as. Specific binds need none of this.

    Uses the Tailscale CLI and local interface tables only. The IPv4 route-lookup
    fallback inside lan_addresses (no payload is sent) runs only when a wildcard
    covers IPv4 and interface enumeration found no LAN address. No port scan.
    """
    cover_v4, cover_v6 = listener_cover(listeners)
    if not cover_v4 and not cover_v6:
        return [], []
    ips = _tailscale_status_ips()
    v4 = _merge_access(_tailscale_v4(ips), lan_addresses()) if cover_v4 else []
    v6 = _ipv6_share_rows(ips) if cover_v6 else []
    return v4, v6

def preview_hosts_payload(listeners, port, discover=None):
    """JSON for GET /api/preview-hosts. `discovery` is `failed` when the lookup itself raises."""
    listeners = [_as_listener(item) for item in (listeners or [])]
    listeners = [item for item in listeners if item['address']]
    discover = discover or discover_for_preview
    try:
        v4, v6 = discover(listeners)
        status = 'ok'
    except Exception:
        v4, v6, status = [], [], 'failed'
    return {
        'port': port,
        'listeners': [{'address': item['address'], 'covers_v4': bool(item['covers_v4'] or parse_host_ip(item['address']) == ipaddress.ip_address('0.0.0.0'))} for item in listeners],
        'addresses': concrete_preview_addresses(listeners, v4 or [], v6 or []),
        'discovery': status,
    }

def listener_record(address, server):
    """What one bound socket actually covers. :: includes IPv4 only when IPV6_V6ONLY is off."""
    covers_v4 = False
    ip = parse_host_ip(address)
    if ip is not None and ip.version == 4 and ip.is_unspecified:
        covers_v4 = True
    elif ip is not None and ip.version == 6 and ip.is_unspecified:
        try:
            covers_v4 = server.socket.getsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY) == 0
        except (OSError, AttributeError):
            covers_v4 = False
    return {'address': address, 'covers_v4': covers_v4}

def probe_json(port, path='/healthz', timeout=1.5, host='127.0.0.1'):
    """('ok', data) | ('refused', None) | ('bad', reason)."""
    conn = http.client.HTTPConnection(host, port, timeout=timeout)
    try:
        conn.request('GET', path)
        response = conn.getresponse()
        body = response.read(65536)
        if response.status != 200:
            return 'bad', 'HTTP ' + str(response.status)
        try:
            data = json.loads(body.decode('utf-8'))
        except ValueError:
            return 'bad', tr('s.notJson')
        if not isinstance(data, dict):
            return 'bad', tr('s.notObject')
        return 'ok', data
    except ConnectionRefusedError:
        return 'refused', None
    except socket.timeout:
        return 'bad', tr('s.timeout')
    except (OSError, http.client.HTTPException) as error:
        return 'bad', error.__class__.__name__
    finally:
        conn.close()

def bind_targets(bind):
    """Addresses a canvas with this --bind would listen on (loopback always included)."""
    if bind == 'auto':
        values = [value for value, _ in access_addresses()]
    else:
        values = [value.strip() for value in bind.split(',') if value.strip()]
    if '0.0.0.0' in values or '::' in values:
        return ['0.0.0.0' if '0.0.0.0' in values else '::']
    if '127.0.0.1' not in values:
        values.append('127.0.0.1')
    return values

def port_free(port, addresses):
    """True when every address can bind the port and nothing answers on loopback."""
    for address in addresses:
        family = socket.AF_INET6 if ':' in address else socket.AF_INET
        sock = socket.socket(family, socket.SOCK_STREAM)
        try:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            sock.bind((address, port))
        except OSError as error:
            if error.errno in (errno.EADDRINUSE, errno.EACCES):
                return False
        finally:
            sock.close()
    probe = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    probe.settimeout(0.5)
    try:
        probe.connect(('127.0.0.1', port))
        return False
    except ConnectionRefusedError:
        return True
    except OSError:
        return False
    finally:
        probe.close()

# ---------------------------------------------------------------------------
# Processes
# ---------------------------------------------------------------------------
def pid_alive(pid):
    if not isinstance(pid, int) or pid <= 0:
        return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True

def process_args(pid):
    if sys.platform == 'darwin':
        try:
            out = subprocess.run(['ps', '-p', str(pid), '-o', 'args='], capture_output=True, text=True, timeout=3, check=False)
            return out.stdout.strip()
        except (OSError, subprocess.SubprocessError):
            return ''
    try:
        return Path(f'/proc/{pid}/cmdline').read_bytes().replace(b'\x00', b' ').decode(errors='replace').strip()
    except OSError:
        return ''

def _proc_listening_pid(port):
    inodes = set()
    for name in ('/proc/net/tcp', '/proc/net/tcp6'):
        try:
            lines = Path(name).read_text().splitlines()[1:]
        except OSError:
            continue
        for line in lines:
            parts = line.split()
            if len(parts) > 9 and parts[3] == '0A' and int(parts[1].rsplit(':', 1)[1], 16) == port:
                inodes.add(parts[9])
    if not inodes:
        return None
    targets = {'socket:[' + inode + ']' for inode in inodes}
    for entry in Path('/proc').iterdir():
        if not entry.name.isdigit():
            continue
        try:
            for fd in (entry / 'fd').iterdir():
                try:
                    if os.readlink(str(fd)) in targets:
                        return int(entry.name)
                except OSError:
                    continue
        except OSError:
            continue
    return None

def listening_pid(port):
    """pid owning a LISTEN socket on this port (lsof, /proc, ss), or None."""
    lsof = shutil.which('lsof')
    if lsof:
        try:
            out = subprocess.run([lsof, '-nP', f'-iTCP:{port}', '-sTCP:LISTEN', '-t'], capture_output=True, text=True, timeout=5, check=False)
            for line in out.stdout.split():
                if line.isdigit():
                    return int(line)
        except (OSError, subprocess.SubprocessError, ValueError):
            pass
    if sys.platform.startswith('linux'):
        found = _proc_listening_pid(port)
        if found:
            return found
        ss = shutil.which('ss')
        if ss:
            try:
                out = subprocess.run([ss, '-ltnp'], capture_output=True, text=True, timeout=5, check=False)
                for line in out.stdout.splitlines():
                    fields = line.split()
                    if len(fields) < 5 or not fields[3].endswith(':' + str(port)) or 'pid=' not in line:
                        continue
                    match = re.search(r'pid=(\d+)', line)
                    if match:
                        return int(match.group(1))
            except (OSError, subprocess.SubprocessError):
                pass
    return None

def terminate_pid(pid, grace=5.0):
    """SIGTERM, then SIGKILL after the grace period. True when the process is gone."""
    try:
        os.kill(pid, signal.SIGTERM)
    except ProcessLookupError:
        return True
    deadline = time.time() + grace
    while time.time() < deadline:
        if not pid_alive(pid) or _is_zombie(pid):
            return True
        time.sleep(0.1)
    try:
        os.kill(pid, signal.SIGKILL)
    except ProcessLookupError:
        return True
    time.sleep(0.2)
    return not pid_alive(pid) or _is_zombie(pid)

def _is_zombie(pid):
    try:
        text = Path(f'/proc/{pid}/stat').read_text()
        return text.rsplit(')', 1)[1].split()[0] == 'Z'
    except (OSError, IndexError):
        return False

def tail_text(path, limit=1200):
    try:
        data = Path(path).read_bytes()[-limit:]
        return data.decode('utf-8', errors='replace')
    except OSError:
        return ''


# ---------------------------------------------------------------------------
# Canvas directories
# ---------------------------------------------------------------------------
def read_canvas_json(path):
    try:
        data = json.loads((path / 'canvas.json').read_text())
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None

def write_json_atomic(path, data):
    tmp = path.with_name('.' + path.name + '.tmp-' + str(os.getpid()) + '-' + secrets.token_hex(3))
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n')
    os.replace(tmp, path)

def normalize_display_name(name):
    """Trim a canvas display name. Empty and over-long names are rejected.

    The limit matches `new --name` (1–NAME_MAX characters after trimming).
    """
    if not isinstance(name, str):
        raise CanvasError(tr('s.nameLen'))
    name = name.strip()
    if not name or len(name) > NAME_MAX:
        raise CanvasError(tr('s.nameLen'))
    return name

def drain_request_body(handler, length, cap=4 * 1024 * 1024):
    """Discard up to `cap` bytes of an oversized request body so closing does not RST the client."""
    todo = min(max(length, 0), cap)
    if not todo:
        return
    conn = getattr(handler, 'connection', None)
    prev = conn.gettimeout() if conn is not None else None
    try:
        if conn is not None:
            conn.settimeout(0.2)
        while todo > 0:
            chunk = handler.rfile.read(min(todo, 65536))
            if not chunk:
                break
            todo -= len(chunk)
    except (OSError, ValueError):
        pass
    finally:
        if conn is not None:
            try:
                conn.settimeout(prev)
            except OSError:
                pass

def read_json_body(handler, limit):
    """Read a JSON object from a POST body. Raises CanvasError on a bad request."""
    try:
        length = int(handler.headers.get('Content-Length', '0'))
    except ValueError:
        raise CanvasError(tr('s.badSize'))
    if length <= 0:
        raise CanvasError(tr('s.badSize'))
    if length > limit:
        drain_request_body(handler, length)
        raise CanvasError(tr('s.badSize'))
    try:
        data = json.loads(handler.rfile.read(length))
    except ValueError:
        raise CanvasError(tr('s.bodyObject'))
    if not isinstance(data, dict):
        raise CanvasError(tr('s.bodyObject'))
    return data

def read_restore_trash(handler):
    """Optional trash directory name from POST /restore. No body means the only match."""
    try:
        length = int(handler.headers.get('Content-Length', '0'))
    except ValueError:
        raise CanvasError(tr('s.badSize'))
    if length <= 0:
        return None
    trash_name = read_json_body(handler, 8000).get('trash')
    if trash_name is None or trash_name == '':
        return None
    if not isinstance(trash_name, str):
        raise CanvasError(tr('s.badTrash'), 400)
    return trash_name

def archived_stamp(meta):
    """archived_at from canvas.json when it is a non-empty string, else None."""
    if not isinstance(meta, dict):
        return None
    stamp = meta.get('archived_at')
    if isinstance(stamp, str) and stamp.strip():
        return stamp
    return None

def canvas_archived(root):
    """True when this canvas directory is archived in place or is a legacy trash/ entry."""
    root = Path(root)
    if root.parent.name == 'trash':
        return True
    return archived_stamp(read_canvas_json(root)) is not None

def refuse_if_archived(cdir):
    """Writes refuse an archived canvas until it is restored."""
    if canvas_archived(cdir):
        raise CanvasError(tr('s.archivedRestore'), 409)

def find_canvas(runtime, cid):
    """Resolve a canvas id to its directory (direct child of canvases/, never a symlink).

    Accepts the stored form ('1', 'abc123') and the human form ('#1'). A leading '#'
    requires id_scheme "number", so '#234567' does not open a legacy 6-digit id.
    Includes canvases that are archived in place (archived_at set).
    """
    raw = cid.strip() if isinstance(cid, str) else ''
    hashed = raw.startswith('#')
    cid = normalize_canvas_id(cid)
    label = display_canvas_id(cid, 'number' if hashed else None)
    root = canvases_dir(runtime)
    if not root.is_dir():
        raise CanvasError(tr('s.noCanvas', id=label), 404)
    plain = None
    legacy = None
    for entry in root.iterdir():
        parsed = parse_live_dir(entry.name)
        if not parsed or parsed[0] != cid or not _is_canvas_dir(entry):
            continue
        if entry.is_symlink() or not entry.is_dir() or entry.parent.resolve() != root.resolve():
            raise CanvasError(tr('s.badCanvasDir', name=entry.name), 400)
        if hashed:
            meta = read_canvas_json(entry)
            scheme = meta.get('id_scheme') if isinstance(meta, dict) else None
            if scheme != 'number':
                raise CanvasError(tr('s.idInvalid'), 400)
        if parsed[1]:
            legacy = entry
        else:
            plain = entry
    if plain is not None and legacy is not None:
        print('warning: canvases/%s and canvases/%s both exist for id %s; using canvases/%s' % (
            cid, legacy.name, cid, cid), file=sys.stderr, flush=True)
        return plain
    if plain is not None:
        return plain
    if legacy is not None:
        return legacy
    raise CanvasError(tr('s.noCanvas', id=label), 404)

def lock_state(meta, cid):
    """(locked, locked_at) from canvas.json.

    Only boolean true counts. A missing field, false, or any other JSON value is
    unlocked, and a file whose id does not match the directory is not a lock.
    locked_at is kept only while locked, and only when it is a non-empty string.
    """
    if not isinstance(meta, dict) or meta.get('id') != cid or meta.get('locked') is not True:
        return False, None
    stamp = meta.get('locked_at')
    if not isinstance(stamp, str) or not stamp.strip():
        return True, None
    return True, stamp

def refuse_if_locked(cdir, cid, kind):
    """Archive refuses while canvas.json says this canvas is locked."""
    if lock_state(read_canvas_json(cdir), cid)[0]:
        raise CanvasError(tr('s.lockedArchive'), 409)

def canvas_record(entry):
    """Cheap description of one canvas dir (no network)."""
    parsed = parse_live_dir(entry.name)
    cid = parsed[0]
    meta = read_canvas_json(entry)
    scheme = meta.get('id_scheme') if isinstance(meta, dict) else None
    record = {'id': cid, 'display_id': display_canvas_id(cid, scheme), 'dir': entry.name,
              'path': canvas_url_path(cid), 'fs_path': str(entry), 'name': None, 'created_at': None,
              'project_path': None, 'metadata_missing': False, 'locked': False, 'locked_at': None}
    if meta is None or meta.get('id') != cid:
        record['metadata_missing'] = True
        record['name'] = tr('s.metaMissingName')
    else:
        record['name'] = str(meta.get('name') or display_canvas_id(cid, scheme))
        record['created_at'] = meta.get('created_at')
        record['project_path'] = meta.get('project_path') or None
        record['locked'], record['locked_at'] = lock_state(meta, cid)
    return record

def scan_canvases(runtime):
    root = canvases_dir(runtime)
    chosen = {}
    if root.is_dir():
        try:
            entries = sorted(root.iterdir(), key=lambda item: item.name)
        except OSError:
            entries = []
        plains = {}
        legacies = {}
        for entry in entries:
            parsed = parse_live_dir(entry.name)
            if not parsed:
                continue
            try:
                if entry.is_symlink() or not entry.is_dir() or not _is_canvas_dir(entry):
                    continue
            except OSError:
                continue  # renamed/removed while scanning
            cid, legacy = parsed
            if legacy:
                if cid in legacies:
                    continue
                legacies[cid] = entry
            else:
                plains[cid] = entry
        for cid, entry in plains.items():
            if cid in legacies:
                print('warning: canvases/%s and canvases/%s both exist for id %s; using canvases/%s' % (
                    cid, legacies[cid].name, cid, cid), file=sys.stderr, flush=True)
            chosen[cid] = entry
        for cid, entry in legacies.items():
            if cid not in chosen:
                chosen[cid] = entry
    records = []
    for entry in chosen.values():
        try:
            if archived_stamp(read_canvas_json(entry)):
                continue
            records.append(canvas_record(entry))
        except OSError:
            continue
    records.sort(key=_canvas_sort_key)
    return records

def archived_timestamp(name):
    """ISO time from a trash directory's YYYYMMDD-HHMMSS prefix, or None.

    timestamp() records local time and does not store an offset. The offset attached
    here is the machine's current one, so the list page can format the moment.
    """
    if not isinstance(name, str) or len(name) < 15:
        return None
    try:
        parsed = datetime.strptime(name[:15], '%Y%m%d-%H%M%S')
    except ValueError:
        return None
    return parsed.replace(tzinfo=datetime.now().astimezone().tzinfo).isoformat()

def iter_trash_entries(runtime):
    """Direct children of trash/ that are archived canvases, never symlinks.

    A name that matches the trash pattern but has neither canvas.json nor project.json
    (a moved LaunchAgent plist, an empty directory) is not a canvas. It still reserves
    its id via iter_issued_ids; it is just not listed or restored.
    """
    root = runtime / 'trash'
    try:
        entries = list(root.iterdir()) if root.is_dir() else []
    except OSError:
        return
    for entry in entries:
        parsed = parse_trash_name(entry.name)
        if not parsed:
            continue
        try:
            if entry.is_symlink() or not entry.is_dir() or not _is_canvas_dir(entry):
                continue
            if entry.parent.resolve() != root.resolve():
                continue
        except OSError:
            continue
        yield entry, parsed

def in_place_archived_record(entry):
    """One canvas archived in canvases/ by archived_at."""
    record = canvas_record(entry)
    record['archived'] = True
    record['archived_at'] = archived_stamp(read_canvas_json(entry))
    return record

def archived_record(entry):
    """One trashed canvas."""
    parsed = parse_trash_name(entry.name)
    cid, live_dir = parsed
    meta = read_canvas_json(entry)
    scheme = meta.get('id_scheme') if isinstance(meta, dict) else None
    record = {'id': cid, 'display_id': display_canvas_id(cid, scheme),
              'dir': live_dir, 'path': canvas_url_path(cid), 'fs_path': str(entry), 'name': None, 'created_at': None,
              'project_path': None, 'metadata_missing': False,
              'archived': True, 'trash': entry.name, 'archived_at': archived_timestamp(entry.name),
              'locked': False, 'locked_at': None}
    if meta is None or meta.get('id') != cid:
        record['metadata_missing'] = True
        record['name'] = tr('s.metaMissingName')
    else:
        record['name'] = str(meta.get('name') or display_canvas_id(cid, scheme))
        record['created_at'] = meta.get('created_at')
        record['project_path'] = meta.get('project_path') or None
        record['locked'], record['locked_at'] = lock_state(meta, cid)
    return record

class _NewestFirst:
    """Sort key: a later timestamp comes first. Equal values compare equal, so the next key can break ties."""
    def __init__(self, value):
        self.value = value
    def __lt__(self, other):
        return self.value > other.value

def _archived_sort_key(item):
    """Newest trash timestamp first. Missing timestamps last. Ties use the live id order."""
    stamp = item.get('archived_at')
    ident = _canvas_id_sort_key(item)
    if not isinstance(stamp, str) or not stamp:
        return (1, _NewestFirst(''), ident)
    return (0, _NewestFirst(stamp), ident)

def iter_in_place_archived(runtime):
    """Direct children of canvases/ whose canvas.json has archived_at."""
    root = canvases_dir(runtime)
    try:
        entries = list(root.iterdir()) if root.is_dir() else []
    except OSError:
        return
    chosen = {}
    for entry in entries:
        parsed = parse_live_dir(entry.name)
        if not parsed:
            continue
        try:
            if entry.is_symlink() or not entry.is_dir() or not _is_canvas_dir(entry):
                continue
            if not archived_stamp(read_canvas_json(entry)):
                continue
        except OSError:
            continue
        cid, legacy = parsed
        previous = chosen.get(cid)
        if previous is None or (previous[1] and not legacy):
            chosen[cid] = (entry, legacy)
    for entry, _legacy in chosen.values():
        yield entry

def scan_archived(runtime):
    """Archived canvases: in-place archived_at plus legacy trash/. Newest archive first."""
    records = []
    for entry in iter_in_place_archived(runtime):
        try:
            records.append(in_place_archived_record(entry))
        except OSError:
            continue
    for entry, _match in iter_trash_entries(runtime):
        try:
            records.append(archived_record(entry))
        except OSError:
            continue
    records.sort(key=_archived_sort_key)
    return records

def _created_at_timestamp(value):
    """UTC unix time for canvas.json created_at, or None when it cannot be read.

    Accepts datetime.isoformat() (including a trailing Z). A timestamp with no
    timezone is read as UTC. Anything else is unknown.
    """
    if not isinstance(value, str):
        return None
    text = value.strip()
    if not text:
        return None
    if text.endswith(('Z', 'z')):
        text = text[:-1] + '+00:00'
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    try:
        return parsed.timestamp()
    except (OverflowError, OSError, ValueError):
        return None

def _canvas_id_sort_key(item):
    """Numbered canvases by numeric id (1, 2, 10), then legacy ids by stored id.

    Directory order is lexicographic ('1', '10', '2'). Six digits without a leading '#'
    on display_id stay with the legacy ids.
    """
    cid = item.get('id') or ''
    display = item.get('display_id') or ''
    if not isinstance(cid, str) or not NUMERIC_ID_RE.fullmatch(cid):
        return (1, cid)
    numbered = (isinstance(display, str) and display.startswith('#')) or len(cid) != 6
    if numbered:
        return (0, int(cid))
    return (1, cid)

def _canvas_sort_key(item):
    """Locked canvases first (newest locked_at), then newest created_at.

    A locked canvas with no readable locked_at stays in the locked group, after
    those that have one. Unlocked canvases keep the previous order: a missing or
    unreadable created_at (legacy canvases, metadata missing) sorts after every
    unlocked canvas that has one. Ties use id order: numbered ids ascending, then
    legacy ids by stored id. Directory mtime is not used. The archived list does
    not use this key.
    """
    ident = _canvas_id_sort_key(item)
    if item.get('locked') is True:
        stamp = _created_at_timestamp(item.get('locked_at'))
        if stamp is None:
            return (0, 1, 0.0, ident)
        return (0, 0, -stamp, ident)
    stamp = _created_at_timestamp(item.get('created_at'))
    if stamp is None:
        return (1, 1, 0.0, ident)
    return (1, 0, -stamp, ident)

def canvas_stats(entry):
    """Numbers shown in the removal confirmation."""
    stats = {'comments_total': 0, 'comments_active': 0, 'snapshots': 0, 'size_bytes': 0}
    db = entry / 'runtime' / 'feedback.sqlite3'
    if db.is_file():
        try:
            con = sqlite3.connect(db.resolve().as_uri() + '?mode=ro', uri=True, timeout=2)
            try:
                for (payload,) in con.execute('SELECT payload FROM comments'):
                    stats['comments_total'] += 1
                    try:
                        if not json.loads(payload).get('deleted_at'):
                            stats['comments_active'] += 1
                    except ValueError:
                        stats['comments_active'] += 1
            finally:
                con.close()
        except sqlite3.Error:
            pass
    snaps = entry / 'snapshots'
    if snaps.is_dir():
        stats['snapshots'] = sum(1 for item in snaps.iterdir() if item.is_dir() and not item.is_symlink())
    total = 0
    for base, dirs, files in os.walk(str(entry), followlinks=False):
        for name in files:
            try:
                total += os.lstat(os.path.join(base, name)).st_size
            except OSError:
                pass
    stats['size_bytes'] = total
    return stats

def _read_json_file(path):
    """Load a regular file as JSON. Symlinks are refused so a rename cannot write outside the canvas."""
    if path.is_symlink() or not path.is_file():
        raise OSError(path.name)
    return json.loads(path.read_text(encoding='utf-8'))

def rename_canvas_files(cdir, name):
    """Set the display name on canvas.json and project.json together.

    Does not rename the directory, change the port, or touch the canvas id,
    display id, project id, or revision. Does not create or edit a snapshot.
    Neither file is left updated when the other cannot be written.
    """
    name = normalize_display_name(name)
    cdir = Path(cdir)
    parsed = parse_live_dir(cdir.name)
    if parsed is None or cdir.is_symlink() or not cdir.is_dir():
        raise CanvasError(tr('s.badCanvasDir', name=cdir.name), 400)
    cid = parsed[0]
    canvas_path = cdir / 'canvas.json'
    project_path = cdir / 'project.json'
    try:
        meta = _read_json_file(canvas_path)
    except (OSError, ValueError):
        raise CanvasError(tr('s.canvasJsonBad'), 409)
    if not isinstance(meta, dict) or meta.get('id') != cid:
        raise CanvasError(tr('s.canvasJsonBad'), 409)
    try:
        project = _read_json_file(project_path)
    except (OSError, ValueError):
        raise CanvasError(tr('s.renameProject'), 409)
    if not isinstance(project, dict):
        raise CanvasError(tr('s.renameProject'), 409)
    project_id = project.get('id')
    revision = project.get('revision')
    updated_meta = dict(meta)
    updated_meta['name'] = name
    updated_project = dict(project)
    updated_project['name'] = name
    project_bytes = project_path.read_bytes()
    try:
        write_json_atomic(project_path, updated_project)
    except OSError:
        raise CanvasError(tr('s.renameProject'), 500)
    try:
        write_json_atomic(canvas_path, updated_meta)
    except OSError:
        try:
            project_path.write_bytes(project_bytes)
        except OSError:
            pass
        raise CanvasError(tr('s.canvasJsonBad'), 500)
    return {'id': cid, 'display_id': display_canvas_id(cid, updated_meta.get('id_scheme')), 'name': name,
            'dir': cdir.name, 'path': canvas_url_path(cid), 'project_id': project_id, 'revision': revision}

def rename_canvas(runtime, cid, name):
    """Rename one canvas by id. The directory name and port stay as they are."""
    ensure_runtime(runtime)
    with create_lock(runtime):
        cdir = find_canvas(runtime, cid)
        refuse_if_archived(cdir)
        return rename_canvas_files(cdir, name)


# ---------------------------------------------------------------------------
# Spawning canvases / list service
# ---------------------------------------------------------------------------
def spawn_detached(command, log_path, cwd):
    log_path.parent.mkdir(parents=True, exist_ok=True)
    log = open(str(log_path), 'ab')
    try:
        return subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
                                start_new_session=True, close_fds=True, cwd=str(cwd))
    finally:
        log.close()

def keep_reaping(proc):
    """Long-lived callers (the list service) must wait() children or they linger as zombies."""
    threading.Thread(target=proc.wait, daemon=True).start()

def canvas_result(cdir, bind=None, list_port=None, **extra):
    parsed = parse_live_dir(cdir.name)
    cid = parsed[0]
    meta = read_canvas_json(cdir) or {}
    port = list_port or list_port_value()
    path = canvas_url_path(cid)
    urls = advertised_urls(port, bind, path)
    result = {'id': cid, 'display_id': display_canvas_id(cid, meta.get('id_scheme')), 'name': meta.get('name'),
              'dir': str(cdir), 'url': urls[0]['url'], 'urls': urls, 'path': path}
    if any(item['access'] != 'local-only' for item in urls):
        result['warning'] = tr('s.lanWarning')
    result.update(extra)
    return result

def copy_design_source(source, dest, name):
    """Populate dest (an empty temp dir) from the bundled example or an existing project directory."""
    if source in (None, '', 'example', 'sample', 'default', 'example-en', 'example-zh'):
        variant = source[len('example-'):] if source in ('example-en', 'example-zh') else current_lang()
        shutil.copytree(BUNDLE / 'examples' / variant, dest, dirs_exist_ok=True)
        config_path = dest / 'project.json'
        config = json.loads(config_path.read_text())
        config['name'] = name
        config_path.write_text(json.dumps(config, ensure_ascii=False, indent=2) + '\n')
        return
    origin = Path(source).expanduser().resolve()
    if not (origin / 'project.json').is_file():
        raise CanvasError(tr('s.fromBad'))
    for item in ('project.json', 'DESIGN.md', 'README.md'):
        if (origin / item).is_file():
            shutil.copy2(origin / item, dest / item)
    for folder in ('frames', 'media'):
        if (origin / folder).is_dir():
            shutil.copytree(origin / folder, dest / folder, symlinks=False)

def new_canvas(runtime, name, project_path=None, source=None, created_by=None, bind=None, list_port=None, design_system=None):
    bind = bind or default_bind()
    name = normalize_display_name(name)
    if project_path is not None and len(str(project_path)) > 1000:
        raise CanvasError(tr('s.pathLong'))
    list_port = list_port or list_port_value()
    ensure_runtime(runtime)
    sync_app(runtime)
    # Before a number is reserved: an old list still running on this port cannot see canvases/<id>/.
    upgraded = ensure_path_list(runtime, list_port, bind)
    with create_lock(runtime):
        # The number is reserved (and synced) before the directory exists, so a crash cannot reuse it.
        cid = allocate_canvas_id(runtime)
        tmp = canvases_dir(runtime) / ('.tmp-' + cid)
        tmp.mkdir()  # atomic reservation; hidden from scans until renamed
        try:
            copy_design_source(source, tmp, name)
            apply_new_design_system_flag(tmp, runtime, design_system)
            manifest(tmp)
            write_json_atomic(tmp / 'canvas.json', {
                'schema': 1, 'id': cid, 'id_scheme': 'number', 'name': name, 'project_path': project_path or None,
                'created_at': now(), 'created_by': created_by or None})
            (tmp / 'logs').mkdir(exist_ok=True)
        except Exception:
            shutil.rmtree(str(tmp), ignore_errors=True)
            raise
        cdir = canvases_dir(runtime) / cid
        if cdir.exists():
            shutil.rmtree(str(tmp), ignore_errors=True)
            raise CanvasError(tr('s.targetExists', name=cdir.name), 409)
        os.rename(str(tmp), str(cdir))
    extra = {}
    if isinstance(upgraded, dict) and upgraded.get('restarted_reason'):
        extra['restarted_reason'] = upgraded['restarted_reason']
        if upgraded.get('note'):
            extra['note'] = upgraded['note']
    return canvas_result(cdir, bind, list_port, created=True, **extra)

def remove_canvas(runtime, cid):
    """Archive in place by writing canvas.json archived_at. Locked canvases are refused."""
    ensure_runtime(runtime)
    with create_lock(runtime):
        cdir = find_canvas(runtime, cid)
        parsed = parse_live_dir(cdir.name)
        cid = parsed[0]
        refuse_if_locked(cdir, cid, 'archive')
        meta = read_canvas_json(cdir)
        if not isinstance(meta, dict) or meta.get('id') != cid:
            raise CanvasError(tr('s.canvasJsonBad'), 409)
        if archived_stamp(meta):
            raise CanvasError(tr('s.alreadyArchived'), 409)
        stats = canvas_stats(cdir)
        updated = dict(meta)
        updated['archived_at'] = now()
        write_json_atomic(cdir / 'canvas.json', updated)
    return {'id': cid, 'display_id': display_canvas_id(cid, updated.get('id_scheme')),
            'removed': True, 'archived_at': updated['archived_at'], 'stats': stats}

def _id_in_trash(runtime, cid):
    """True when some trash directory carries this canvas id. Does not raise on an ambiguous id."""
    try:
        stored = normalize_canvas_id(cid)
    except CanvasError:
        return False
    for _entry, parsed in iter_trash_entries(runtime):
        if parsed[0] == stored:
            return True
    return False

def _lock_payload(cid, meta, locked, locked_at):
    scheme = meta.get('id_scheme') if isinstance(meta, dict) else None
    name = meta.get('name') if isinstance(meta, dict) else None
    return {'id': cid, 'display_id': display_canvas_id(cid, scheme), 'name': name,
            'locked': locked, 'locked_at': locked_at}

def set_canvas_lock(runtime, cid, locked):
    """Write canvas.json locked and locked_at. Other fields stay as they are.

    Any non-archived canvas can be locked. Locking again keeps the existing
    locked_at. Unlock clears locked_at. An archived canvas cannot be newly locked.
    """
    ensure_runtime(runtime)
    with create_lock(runtime):
        try:
            cdir = find_canvas(runtime, cid)
        except CanvasError as error:
            if locked and error.status == 404 and _id_in_trash(runtime, cid):
                raise CanvasError(tr('s.lockArchived'), 409)
            raise
        parsed = parse_live_dir(cdir.name)
        stored = parsed[0]
        meta = read_canvas_json(cdir)
        if not isinstance(meta, dict) or meta.get('id') != stored:
            raise CanvasError(tr('s.lockMeta'), 409)
        if archived_stamp(meta):
            raise CanvasError(tr('s.lockArchived' if locked else 's.archivedRestore'), 409)
        if locked:
            current = meta.get('locked_at')
            if meta.get('locked') is True and isinstance(current, str) and current.strip():
                return _lock_payload(stored, meta, True, current)
            updated = dict(meta)
            updated['locked'] = True
            updated['locked_at'] = now()
            write_json_atomic(cdir / 'canvas.json', updated)
            return _lock_payload(stored, updated, True, updated['locked_at'])
        if meta.get('locked') is not True and meta.get('locked_at') is None:
            return _lock_payload(stored, meta, False, None)
        updated = dict(meta)
        updated['locked'] = False
        updated['locked_at'] = None
        write_json_atomic(cdir / 'canvas.json', updated)
        return _lock_payload(stored, updated, False, None)

def find_archived(runtime, cid, trash_name=None):
    """Resolve an archived canvas to its directory.

    In-place archives live under canvases/ with archived_at. Legacy archives live
    under trash/. trash_name selects one legacy trash directory when several share
    the id. Accepts the same id forms as find_canvas.
    """
    raw = cid.strip() if isinstance(cid, str) else ''
    hashed = raw.startswith('#')
    cid = normalize_canvas_id(cid)
    label = display_canvas_id(cid, 'number' if hashed else None)
    if trash_name is not None:
        if not isinstance(trash_name, str) or parse_trash_name(trash_name) is None:
            raise CanvasError(tr('s.badTrash'), 400)
    else:
        try:
            live = find_canvas(runtime, raw if hashed else cid)
        except CanvasError as error:
            if error.status != 404:
                raise
            live = None
        if live is not None and archived_stamp(read_canvas_json(live)):
            if hashed:
                meta = read_canvas_json(live)
                scheme = meta.get('id_scheme') if isinstance(meta, dict) else None
                if scheme != 'number':
                    raise CanvasError(tr('s.idInvalid'), 400)
            return live
    matches = []
    for entry, parsed in iter_trash_entries(runtime):
        if parsed[0] != cid:
            continue
        if trash_name is not None and entry.name != trash_name:
            continue
        matches.append(entry)
    if not matches:
        raise CanvasError(tr('s.noArchived', id=label), 404)
    if len(matches) > 1:
        raise CanvasError(tr('s.archivedAmbiguous', id=label), 409)
    entry = matches[0]
    if hashed:
        meta = read_canvas_json(entry)
        scheme = meta.get('id_scheme') if isinstance(meta, dict) else None
        if scheme != 'number':
            raise CanvasError(tr('s.idInvalid'), 400)
    return entry

def find_newest_trash(runtime, cid):
    """Newest legacy trash directory for this id, or None. Multiple copies do not 409."""
    raw = cid.strip() if isinstance(cid, str) else ''
    hashed = raw.startswith('#')
    cid = normalize_canvas_id(cid)
    matches = []
    for entry, parsed in iter_trash_entries(runtime):
        if parsed[0] != cid:
            continue
        matches.append(entry)
    if not matches:
        return None
    matches.sort(key=lambda entry: archived_timestamp(entry.name) or '', reverse=True)
    entry = matches[0]
    if hashed:
        meta = read_canvas_json(entry)
        scheme = meta.get('id_scheme') if isinstance(meta, dict) else None
        if scheme != 'number':
            raise CanvasError(tr('s.idInvalid'), 400)
    return entry

def find_served_canvas(runtime, cid):
    """Directory served at /c/<id>/: canvases/ first (active or archived in place), then newest legacy trash/."""
    try:
        return find_canvas(runtime, cid)
    except CanvasError as error:
        if error.status != 404:
            raise
    entry = find_newest_trash(runtime, cid)
    if entry is None:
        raw = cid.strip() if isinstance(cid, str) else ''
        hashed = raw.startswith('#')
        stored = normalize_canvas_id(cid)
        raise CanvasError(tr('s.noCanvas', id=display_canvas_id(stored, 'number' if hashed else None)), 404)
    return entry

def clear_archived_at(cdir):
    """Drop archived_at from canvas.json when it is present."""
    meta = read_canvas_json(cdir)
    if not isinstance(meta, dict) or 'archived_at' not in meta:
        return meta
    updated = dict(meta)
    updated.pop('archived_at', None)
    write_json_atomic(Path(cdir) / 'canvas.json', updated)
    return updated

def restore_canvas(runtime, cid, trash_name=None, bind=None):
    """Restore an archived canvas.

    An in-place archive stays in canvases/<id>/ and loses archived_at. A legacy
    trash directory is moved back to canvases/<id>/ and archived_at is cleared.
    A live (not archived) canvas with this id is left as it is.
    """
    ensure_runtime(runtime)
    trash_moved = None
    with create_lock(runtime):
        if trash_name is not None:
            if not isinstance(trash_name, str) or parse_trash_name(trash_name) is None:
                raise CanvasError(tr('s.badTrash'), 400)
        live = None
        try:
            live = find_canvas(runtime, cid)
        except CanvasError as error:
            if error.status != 404:
                raise
        if live is not None and trash_name is None and archived_stamp(read_canvas_json(live)):
            dest = live
            parsed = parse_live_dir(dest.name)
            cid = parsed[0]
            meta = clear_archived_at(dest) or {}
        else:
            if live is not None and not archived_stamp(read_canvas_json(live)):
                meta = read_canvas_json(live) or {}
                stored = parse_live_dir(live.name)[0]
                raise CanvasError(tr('s.restoreExists', id=display_canvas_id(stored, meta.get('id_scheme'))), 409)
            entry = find_archived(runtime, cid, trash_name)
            if entry.parent.name != 'trash':
                dest = entry
                parsed = parse_live_dir(dest.name)
                cid = parsed[0]
                meta = clear_archived_at(dest) or {}
            else:
                parsed = parse_trash_name(entry.name)
                cid = parsed[0]
                if live is not None:
                    meta = read_canvas_json(entry) or {}
                    raise CanvasError(tr('s.restoreExists', id=display_canvas_id(cid, meta.get('id_scheme'))), 409)
                root = canvases_dir(runtime)
                root.mkdir(parents=True, exist_ok=True)
                dest = root / cid
                if dest.exists():
                    raise CanvasError(tr('s.targetExists', name=dest.name), 409)
                os.rename(str(entry), str(dest))
                trash_moved = entry.name
                meta = clear_archived_at(dest) or {}
    scheme = meta.get('id_scheme') if isinstance(meta, dict) else None
    if not isinstance(meta, dict) or meta.get('id') != cid:
        name = tr('s.metaMissingName')
    else:
        name = str(meta.get('name') or display_canvas_id(cid, scheme))
    result = {'id': cid, 'display_id': display_canvas_id(cid, scheme), 'name': name,
              'dir': str(dest), 'path': canvas_url_path(cid), 'restored': True}
    if trash_moved:
        result['trash'] = trash_moved
    return result

class Handler(RequestMixin, SimpleHTTPRequestHandler):
    def __init__(self, *args, root, ctx=None, **kwargs):
        self.root = root
        self.ctx = ctx or {}
        super().__init__(*args, directory=str(BUNDLE / 'assets'), **kwargs)
    def lang_runtime(self):
        return canvas_runtime_of(self.root)
    def reply_json(self, status, value):
        return self.response(status, value)
    def send_page(self, path):
        if not path.is_file():
            self.send_error(404)
            return
        page = inject_i18n(path.read_text(encoding='utf-8'), self.lang_runtime())
        if path.name == 'canvas.html':
            rev = (parse_qs(urlparse(self.path).query).get('rev') or [''])[0]
            page = inject_host_design_system(page, self.root, self.lang_runtime(), rev or None, self.canvas_base())
        data = page.encode('utf-8')
        self.send_body(200, data, 'text/html; charset=utf-8', ('Cache-Control', 'no-store'))
    def log_message(self, format, *args):
        # The list service polls /healthz for every canvas every few seconds; keep it out of the log.
        if getattr(self, 'path', '').startswith('/healthz'):
            return
        super().log_message(format, *args)
    def canvas_base(self):
        base = (self.ctx or {}).get('base')
        return base if isinstance(base, str) else ''
    def healthz(self):
        ctx = self.ctx
        meta = read_canvas_json(self.root) or {}
        cid = ctx.get('id')
        return {'service': 'ui-canvas', 'id': cid,
                'display_id': display_canvas_id(cid, meta.get('id_scheme')) if cid else None,
                'name': meta.get('name') or ctx.get('name'),
                'port': ctx.get('port'), 'pid': os.getpid(), 'started_at': ctx.get('started_at'),
                'version': ctx.get('version'), 'app_version': APP_VERSION,
                'list_port': ctx.get('list_port'), 'bind': ctx.get('bind'),
                'archived': canvas_archived(self.root),
                'remote_write_enabled': remote_write_enabled()}
    def response(self, status, value):
        data = json.dumps(value, ensure_ascii=False).encode()
        self.send_body(status, data, 'application/json; charset=utf-8', ('Cache-Control', 'no-store'))
    def send_file(self, path):
        if not path.is_file():
            self.send_error(404)
            return
        data = path.read_bytes()
        self.send_body(200, data, self.guess_type(str(path)), ('Cache-Control', 'no-store'))
    def do_GET(self):
        path = urlparse(self.path).path
        if path == '/healthz':
            # Answered before manifest(): a broken project.json must not hide a live process.
            return self.response(200, self.healthz())
        if path in ('/agent', '/agent/'):
            # Same guide as the list, including <runtime>/AGENT.custom.md. Not a second copy.
            return self.send_agent_page()
        if path == '/agent.md':
            return self.send_agent_md()
        if path == '/uic.py':
            return self.send_uic_py()
        if path == '/api/preview-hosts':
            # Fresh on each click. Concrete addresses only; wildcards stay in `listeners`.
            return self.response(200, preview_hosts_payload(self.ctx.get('listeners') or [], self.ctx.get('port')))
        if path == '/api/lang':
            return self.lang_get()
        if path == '/':
            # A phone goes straight to /m/ with the same query (rev, start). /m/ does not send them back.
            target = phone_canvas_redirect(self.headers.get('User-Agent'), urlparse(self.path).query, self.canvas_base())
            if target:
                self.send_response(302)
                self.send_header('Location', target)
                self.send_header('Cache-Control', 'no-store')
                self.send_header('Content-Length', '0')
                self.end_headers()
                return
            return self.send_page(BUNDLE / 'assets/canvas.html')
        if path.startswith('/tool/'):
            name = path.removeprefix('/tool/')
            if name not in ('canvas.js', 'canvas.css', 'i18n.js', 'preview.js'):
                return self.send_error(404)
            return self.send_file(BUNDLE / 'assets' / name)
        if path in ('/ds/tokens.css', '/ds/components.css', '/ds/components.js'):
            return self.send_runtime_ds_file(path.rsplit('/', 1)[-1])
        try:
            config = read_project_config(self.root)[0]
            if path == '/api/project':
                payload = dict(config)
                payload['archived'] = canvas_archived(self.root)
                return self.response(200, payload)
            if path == '/api/export-ui':
                import importlib.util
                spec = importlib.util.spec_from_file_location('ui_export', BUNDLE / 'scripts/export_ui.py')
                exporter = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(exporter)
                rev = (parse_qs(urlparse(self.path).query).get('rev') or [''])[0]
                source = self.root
                if rev:
                    # A named rev is only that snapshot. A missing or unreadable one is an error, never the live files.
                    snap = snapshot_dir(self.root, rev)
                    project = snapshot_json(snap, 'project.json') if snap is not None else None
                    frames = project.get('frames') if isinstance(project, dict) else None
                    if not isinstance(frames, list) or not frames:
                        return self.response(404, {'error': tr('s.noHistory')})
                    source = snap
                else:
                    manifest(self.root)
                body, filename, frame_count = exporter.build_export(source, BUNDLE, tr, current_lang())
                # Count from the project this export just wrote. A second read of the live canvas can be a different revision.
                self.send_body(200, body, 'application/zip', ('Content-Disposition', 'attachment; filename="' + filename + '"'), ('X-UI-Frame-Count', str(frame_count)), ('Cache-Control', 'no-store'))
                return
            if path == '/api/comments':
                # No query: the live revision, as before. ?revision= is the revision an open tab
                # loaded, so its panel keeps listing that revision after project.revision moves.
                revision = comment_list_revision(urlparse(self.path).query, config['revision'])
                return self.response(200, {'comments': read_comments(self.root, revision)})
            if path == '/api/design':
                return self.design_response(self.root)
            if path == '/api/snapshots' or path.startswith('/api/snapshots/'):
                return self.snapshot_get(path, config)
            if is_mobile_path(path):
                return self.mobile_get(path, config)
            if path.startswith('/project/'):
                from urllib.parse import unquote
                relative = unquote(path.removeprefix('/project/'))
                target = inside(self.root, relative)
                # Only design content directories are published, never runtime or snapshots.
                if relative.split('/')[0] not in ('frames', 'media'):
                    return self.send_error(403)
                if relative in fragment_paths(config):
                    body = annotated_html(target.read_text()).encode('utf-8')
                    self.send_body(200, body, 'text/html; charset=utf-8', ('Cache-Control', 'no-store'))
                    return
                return self.send_file(target)
            self.send_error(404)
        except (ValueError, KeyError, OSError, subprocess.SubprocessError) as error:
            self.response(400, {'error': str(error)})
    def mobile_get(self, path, config):
        """GET /m/ : read-only phone preview. Only the exact path /m/ is served (/m redirects); anything else under /m/ is 404."""
        query = urlparse(self.path).query
        if path == '/m':
            self.send_response(301)
            self.send_header('Location', self.canvas_base() + '/m/' + ('?' + query if query else ''))
            self.send_header('Content-Length', '0')
            self.end_headers()
            return
        if path != '/m/':
            return self.send_error(404)
        params = parse_qs(query, keep_blank_values=True)
        rev = (params.get('rev') or [''])[0]
        want = (params.get('start') or [''])[0]
        try:
            body = render_mobile_page(mobile_boot(self.root, config, rev, want), self.lang_runtime(),
                                      self.root, self.canvas_base()).encode('utf-8')
            status = 200
        except CanvasError as error:
            body, status = mobile_missing_page().encode('utf-8'), error.status
        self.send_body(status, body, 'text/html; charset=utf-8', ('Cache-Control', 'no-store'), ('X-Content-Type-Options', 'nosniff'), ('Referrer-Policy', 'no-referrer'))

    def reject_mobile_write(self):
        """The phone preview is read-only: every non-GET request on /m and /m/* is 405."""
        path = urlparse(self.path).path
        if not is_mobile_path(path):
            return False
        data = json.dumps({'error': tr('s.mobileReadonly')}, ensure_ascii=False).encode()
        self.send_body(405, data, 'application/json; charset=utf-8', ('Allow', 'GET'), ('Cache-Control', 'no-store'))
        return True

    def do_HEAD(self):
        if self.reject_mobile_write():
            return
        super().do_HEAD()

    def design_response(self, folder):
        """GET /api/design and /api/snapshots/<rev>/design: {markdown: <text>}, or {markdown: null} when there is no DESIGN.md
        (200, so a canvas without one does not log a failed request in the browser). Read-only, fixed file name."""
        status, text = read_design(folder)
        if status == 'toobig':
            return self.response(413, {'error': tr('s.designTooBig')})
        return self.response(200, {'markdown': text})

    def snapshot_get(self, path, config):
        """Read-only snapshot API: list, project, comments, frames/<file>, media/<file>."""
        rest = path[len('/api/snapshots'):].strip('/')
        if not rest:
            return self.response(200, {'snapshots': list_snapshots(self.root, config['revision']), 'current_revision': config['revision']})
        head, _, tail = rest.partition('/')
        snap = snapshot_dir(self.root, unquote(head))
        if snap is None:
            return self.response(404, {'error': tr('s.noSnapshot')})
        sub = unquote(tail)
        if sub == 'project':
            project = snapshot_json(snap, 'project.json')
            if not isinstance(project, dict):
                return self.response(404, {'error': tr('s.snapNoProject')})
            return self.response(200, project)
        if sub == 'comments':
            return self.response(200, {'comments': snapshot_comments(snap)})
        if sub == 'design':
            return self.design_response(snap)
        if sub.startswith('_ds/'):
            return self.send_snapshot_ds_file(snap, sub.split('/', 1)[-1])
        target = snapshot_file(snap, sub)
        if target is None:
            return self.response(404, {'error': tr('s.noFile')})
        project = snapshot_json(snap, 'project.json')
        frame_paths = fragment_paths(project)
        if sub in frame_paths and target.suffix == '.html':
            body = annotated_html(target.read_text(encoding='utf-8')).encode('utf-8')
            self.send_body(200, body, 'text/html; charset=utf-8', ('Cache-Control', 'no-store'))
            return
        return self.send_file(target)

    def send_runtime_ds_file(self, name):
        runtime = self.lang_runtime()
        data = read_installed_ds_file(runtime, name)
        if data is None:
            return self.send_error(404)
        if name.endswith('.css') and ds_wants_phone_scope(urlparse(self.path).query):
            data = scope_ds_css_for_phone(data.decode('utf-8')).encode('utf-8')
        types = {
            'tokens.css': 'text/css; charset=utf-8',
            'components.css': 'text/css; charset=utf-8',
            'components.js': 'text/javascript; charset=utf-8',
        }
        self.send_body(200, data, types.get(name, 'application/octet-stream'), ('Cache-Control', 'no-store'))

    def send_snapshot_ds_file(self, snap, name):
        target = snapshot_ds_file(snap, name)
        if target is None:
            return self.response(404, {'error': tr('s.noFile')})
        data = target.read_bytes()
        if name.endswith('.css') and ds_wants_phone_scope(urlparse(self.path).query):
            data = scope_ds_css_for_phone(data.decode('utf-8')).encode('utf-8')
        types = {
            'tokens.css': 'text/css; charset=utf-8',
            'components.css': 'text/css; charset=utf-8',
            'components.js': 'text/javascript; charset=utf-8',
        }
        self.send_body(200, data, types.get(name, 'application/octet-stream'), ('Cache-Control', 'no-store'))

    def reject_snapshot_write(self):
        """Snapshots are history: every non-GET request on /api/snapshots* is refused."""
        path = urlparse(self.path).path
        if path != '/api/snapshots' and not path.startswith('/api/snapshots/'):
            return False
        data = json.dumps({'error': tr('s.snapReadonly')}, ensure_ascii=False).encode()
        self.send_body(405, data, 'application/json; charset=utf-8', ('Allow', 'GET'), ('Cache-Control', 'no-store'))
        return True

    def reject_archived_write(self):
        """Archived canvases are read-only for the six canvas write endpoints."""
        if not canvas_archived(self.root):
            return False
        path = urlparse(self.path).path
        method = self.command
        blocked = (
            (method == 'POST' and path in ('/api/comments', '/api/rename'))
            or (method in ('PATCH', 'DELETE') and (path == '/api/comments/batch' or path.startswith('/api/comments/')))
        )
        if not blocked:
            return False
        data = json.dumps({'error': tr('s.archivedReadonly')}, ensure_ascii=False).encode()
        self.send_body(405, data, 'application/json; charset=utf-8', ('Allow', 'GET'), ('Cache-Control', 'no-store'))
        return True

    def do_PATCH(self):
        if self.reject_mobile_write() or self.reject_snapshot_write() or self.reject_archived_write():
            return
        self.manage_comment(False)

    def do_DELETE(self):
        if self.reject_mobile_write() or self.reject_snapshot_write() or self.reject_archived_write():
            return
        self.manage_comment(True)

    def do_PUT(self):
        if not (self.reject_mobile_write() or self.reject_snapshot_write() or self.reject_archived_write()):
            self.send_error(501)

    def manage_comment(self, deleting):
        path = urlparse(self.path).path
        if path == '/api/comments/batch':
            return self.manage_batch(deleting)
        if not path.startswith('/api/comments/'):
            return self.response(404, {'error': tr('s.noEndpoint')})
        origin = self.headers.get('Origin')
        if origin and urlparse(origin).netloc != self.headers.get('Host'):
            return self.response(403, {'error': tr('s.originMismatch')})
        try:
            length = int(self.headers.get('Content-Length', '0'))
            if not 0 < length <= 24000:
                raise ValueError(tr('s.badSize'))
            data = json.loads(self.rfile.read(length))
            if not isinstance(data, dict):
                raise ValueError(tr('s.bodyObject'))
            config, _ = manifest(self.root)
            revision = comment_revision(data, config)
            cid = path.removeprefix('/api/comments/')
            con = database(self.root)
            try:
                with con:
                    row = con.execute('SELECT payload FROM comments WHERE id=? AND project=? AND revision=?', (cid, config['id'], revision)).fetchone()
                    if row is None:
                        return self.response(404, {'error': tr('s.noComment')})
                    comment = json.loads(row[0])
                    if deleting:
                        # Keep a recovery record, but exclude it from all normal lists/exports.
                        comment['deleted_at'] = now()
                    else:
                        if comment.get('deleted_at'):
                            return self.response(404, {'error': tr('s.commentDeleted')})
                        if 'text' in data:
                            text = data['text']
                            if not isinstance(text, str) or not 0 < len(text.strip()) <= 4000:
                                raise ValueError(tr('s.commentLen'))
                            comment['text'] = text.strip()
                        if 'status' in data:
                            if data['status'] not in STATES:
                                raise ValueError(tr('s.badStatus'))
                            comment['status'] = data['status']
                        if not any(key in data for key in ('text', 'status')):
                            raise ValueError(tr('s.nothingToUpdate'))
                        comment['updated_at'] = now()
                    con.execute('UPDATE comments SET payload=? WHERE id=?', (json.dumps(comment, ensure_ascii=False), cid))
            finally:
                con.close()
            self.response(200, {'comment': comment})
        except (ValueError, TypeError, KeyError, OSError) as error:
            self.response(400, {'error': str(error)})

    def manage_batch(self, deleting):
        origin = self.headers.get('Origin')
        if origin and urlparse(origin).netloc != self.headers.get('Host'):
            return self.response(403, {'error': tr('s.originMismatch')})
        try:
            length = int(self.headers.get('Content-Length', '0'))
            if not 0 < length <= 24000:
                raise ValueError(tr('s.badSize'))
            data = json.loads(self.rfile.read(length))
            if not isinstance(data, dict):
                raise ValueError(tr('s.bodyObject'))
            config, _ = manifest(self.root)
            revision = comment_revision(data, config)
            ids = data.get('ids')
            if not isinstance(ids, list) or not 0 < len(ids) <= 300 or any(not isinstance(cid, str) for cid in ids) or len(set(ids)) != len(ids):
                raise ValueError(tr('s.pickCount'))
            if not deleting and data.get('status') not in STATES:
                raise ValueError(tr('s.badStatus'))
            updated = []
            con = database(self.root)
            try:
                with con:
                    for cid in ids:
                        row = con.execute('SELECT payload FROM comments WHERE id=? AND project=? AND revision=?', (cid, config['id'], revision)).fetchone()
                        if row is None:
                            raise ValueError(tr('s.someMissing'))
                        comment = json.loads(row[0])
                        if comment.get('deleted_at'):
                            raise ValueError(tr('s.someDeleted'))
                        if deleting:
                            comment['deleted_at'] = now()
                        else:
                            comment['status'] = data['status']
                            comment['updated_at'] = now()
                        con.execute('UPDATE comments SET payload=? WHERE id=?', (json.dumps(comment, ensure_ascii=False), cid))
                        updated.append(comment)
            finally:
                con.close()
            self.response(200, {'comments': updated})
        except (ValueError, TypeError, KeyError, OSError) as error:
            self.response(400, {'error': str(error)})

    def rename_post(self):
        """POST /api/rename {"name"}: display name on this canvas. Ids, revision and snapshots stay."""
        if not same_origin(self):
            return self.response(403, {'error': tr('s.originMismatch')})
        try:
            payload = read_json_body(self, 8000)
            refuse_if_archived(self.root)
            with create_lock(canvas_runtime_of(self.root)):
                result = rename_canvas_files(self.root, payload.get('name'))
        except CanvasError as error:
            return self.response(error.status, {'error': str(error)})
        return self.response(200, result)
    def do_POST(self):
        if self.reject_mobile_write() or self.reject_snapshot_write() or self.reject_archived_write():
            return
        if urlparse(self.path).path == '/api/lang':
            return self.lang_post()
        if urlparse(self.path).path == '/api/rename':
            return self.rename_post()
        if self.path != '/api/comments':
            return self.response(404, {'error': tr('s.noEndpoint')})
        origin = self.headers.get('Origin')
        if origin and urlparse(origin).netloc != self.headers.get('Host'):
            return self.response(403, {'error': tr('s.originMismatch')})
        try:
            length = int(self.headers.get('Content-Length', '0'))
            if not 0 < length <= 64000:
                raise ValueError(tr('s.badSize'))
            data = json.loads(self.rfile.read(length))
            config, targets = manifest(self.root)
            revision = comment_revision(data, config)
            targets = targets_for_revision(self.root, config, targets, revision)
            text = data.get('text')
            if not isinstance(text, str) or not 0 < len(text.strip()) <= 4000:
                raise ValueError(tr('s.commentLen'))
            cid = data.get('client_id')
            if not isinstance(cid, str) or not 1 <= len(cid) <= 100:
                raise ValueError(tr('s.badClientId'))
            if data.get('kind') == 'region':
                comment = region_comment(data, config, revision, targets, text.strip(), cid)
            else:
                target = data.get('target')
                if target not in targets:
                    raise ValueError(tr('s.noElement'))
                frame, label, digest, ref = targets[target]
                # Targets outside every frame belong to the canvas: no frame id, and the frame column says "Canvas".
                comment = {'id': str(uuid.uuid4()), 'project_id': config['id'], 'revision': revision, 'frame_id': frame['id'] if frame else '', 'frame': frame['title'] if frame else tr('c.canvas'), 'target': target, 'element': label, 'text': text.strip(), 'created_at': now(), 'status': 'pending', 'replies': [], 'source_hash': digest, 'excerpt': str(data.get('excerpt', label))[:500]}
                # Targets outside the phone also keep the click position, relative to the frame (title, subtitle) or the board (notes). Targets inside the phone are stored exactly as before.
                position = data.get('position')
                if ref and isinstance(position, dict) and all(isinstance(position.get(axis), (int, float)) and not isinstance(position.get(axis), bool) and abs(position[axis]) <= 1000 for axis in ('x', 'y')):
                    comment['position'] = {'x': round(float(position['x']), 6), 'y': round(float(position['y']), 6)}
                    comment['position_ref'] = ref
            con = database(self.root)
            try:
                with con:
                    con.execute('INSERT OR IGNORE INTO comments VALUES (?,?,?,?,?)', (comment['id'], config['id'], revision, cid, json.dumps(comment, ensure_ascii=False)))
                    saved = json.loads(con.execute('SELECT payload FROM comments WHERE client_id=?', (cid,)).fetchone()[0])
            finally:
                con.close()
            self.response(201, {'comment': saved})
        except (ValueError, TypeError, KeyError) as error:
            self.response(400, {'error': str(error)})


def canvas_runtime_of(root):
    root = Path(root)
    if root.parent.name in ('canvases', 'trash'):
        return root.parent.parent
    return runtime_dir()

class CanvasHTTPServer(ThreadingHTTPServer):
    """ThreadingHTTPServer that uses AF_INET6 when the bind address is IPv6.

    The stdlib server is AF_INET, so `::` and other IPv6 binds would fail before
    any request. IPv4 addresses, including 0.0.0.0, stay on AF_INET.
    """
    # A canvas page opens CSS, JS, project, comments, design and several frames together.
    # The stdlib default backlog of 5 resets the extra connections.
    request_queue_size = 128
    def __init__(self, server_address, RequestHandlerClass, bind_and_activate=True):
        host = server_address[0] if server_address else ''
        if isinstance(host, str) and ':' in host:
            self.address_family = socket.AF_INET6
        super().__init__(server_address, RequestHandlerClass, bind_and_activate)

def bind_servers(bind, port, handler, always_local=True):
    """Bind one handler on every requested address. Returns (servers, advertised, errors, port).

    Loopback is always added (unless a wildcard covers it) and is required: if it cannot be bound
    everything is released and OSError is raised, so callers can retry on another port."""
    discovered = access_addresses() if bind == 'auto' or not bind_is_loopback(bind) else []
    known = {value: kind for value, kind in discovered}
    local_covered = False
    if bind == 'auto':
        advertised = list(discovered)
        listeners = [value for value, _ in advertised]
    else:
        listeners = [value.strip() for value in bind.split(',') if value.strip()]
        if not listeners:
            raise ValueError(tr('s.bindNeedsOne'))
        if '0.0.0.0' in listeners or '::' in listeners:
            # A wildcard already covers every interface (loopback too); advertise the concrete ones.
            wildcard = '0.0.0.0' if '0.0.0.0' in listeners else '::'
            listeners = [wildcard]
            advertised = discovered + [('127.0.0.1', 'local-only')]
            local_covered = True
        else:
            advertised = [(value, known.get(value, 'local-only' if value in LOOPBACK_HOSTS else 'explicit')) for value in listeners]
    if always_local and not local_covered and '127.0.0.1' not in listeners:
        listeners.append('127.0.0.1')
        advertised = list(advertised) + [('127.0.0.1', 'local-only')]
    servers = []
    errors = []
    for address in listeners:
        try:
            server = CanvasHTTPServer((address, port), handler)
        except OSError as error:
            errors.append({'bind': address, 'error': str(error), 'errno': error.errno})
            continue
        servers.append((address, server))
        if port == 0:
            port = server.server_port
    if not servers:
        raise OSError(errors[0]['errno'] if errors else errno.EADDRNOTAVAIL,
                      tr('s.bindNone') + '; '.join(f"{item['bind']}: {item['error']}" for item in errors))
    if always_local and not local_covered:
        failed = [item for item in errors if item['bind'] == '127.0.0.1']
        if failed:
            for _, server in servers:
                server.server_close()
            raise OSError(failed[0]['errno'] or errno.EADDRINUSE, tr('s.bindLoopback') + failed[0]['error'])
    # Drop advertised entries that failed to bind
    failed_binds = {item['bind'] for item in errors}
    advertised = [item for item in advertised if item[0] not in failed_binds]
    return servers, advertised, errors, port

def serve_all(servers, advertised, port, on_ready):
    """Serve servers[0] on this thread, the rest in daemons. Calls on_ready(urls, port) first."""
    workers = []
    for _, server in servers[1:]:
        worker = threading.Thread(target=server.serve_forever, name=SERVE_MARKER, daemon=True)
        worker.start()
        workers.append(worker)
    urls = [{'url': url_for(address, port), 'access': kind, 'bind': address} for address, kind in advertised]
    on_ready(urls, port)
    def _stop(signum, frame):
        raise KeyboardInterrupt
    signal.signal(signal.SIGTERM, _stop)
    try:
        servers[0][1].serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        for (_, server), worker in zip(servers[1:], workers):
            if worker.is_alive():
                server.shutdown()
        for _, server in servers:
            server.server_close()


# ---------------------------------------------------------------------------
# List service
# ---------------------------------------------------------------------------
def same_origin(handler):
    """Writes accept only same-origin browser requests (Origin == Host; cross-site Sec-Fetch-Site refused)."""
    origin = handler.headers.get('Origin')
    if origin and urlparse(origin).netloc != handler.headers.get('Host'):
        return False
    site = handler.headers.get('Sec-Fetch-Site')
    if site and site not in ('same-origin', 'none'):
        return False
    return True

def read_agent_custom(runtime):
    """AGENT.custom.md in the runtime root, by this fixed name only.

    Returns (status, text): ('ok', str), ('missing', None) or ('toobig', None).
    A symlink, a non-regular file, or a different case (agent.custom.md) counts as missing.
    """
    runtime = Path(runtime)
    try:
        if AGENT_CUSTOM_NAME not in os.listdir(str(runtime)):
            return 'missing', None
        path = runtime / AGENT_CUSTOM_NAME
        if path.is_symlink() or not path.is_file():
            return 'missing', None
        if path.stat().st_size > AGENT_CUSTOM_LIMIT:
            return 'toobig', None
        return 'ok', path.read_bytes().decode('utf-8', errors='replace')
    except OSError:
        return 'missing', None

def compose_agent_markdown(builtin, custom):
    """Built-in guide plus the custom section, or the built-in text unchanged when custom is blank.

    The built-in bytes stay a prefix. The heading is English on both languages. Empty after trim
    does not add the heading.
    """
    body = custom.strip() if isinstance(custom, str) else ''
    if not body:
        return builtin
    if builtin.endswith('\n\n'):
        gap = ''
    elif builtin.endswith('\n'):
        gap = '\n'
    else:
        gap = '\n\n'
    return builtin + gap + AGENT_CUSTOM_HEADING + '\n\n' + body + '\n'

def write_agent_custom(runtime, text):
    """Store stripped Markdown, or remove the file when it is empty. Returns the stored text.

    The limit is the UTF-8 size of the request text, before trimming. A larger value is 413 and
    the file is left as it was. The write replaces a symlink; it does not follow it.
    """
    if not isinstance(text, str):
        raise CanvasError(tr('s.bodyObject'))
    try:
        raw = text.encode('utf-8')
    except UnicodeEncodeError:
        raise CanvasError(tr('s.bodyObject'))
    if len(raw) > AGENT_CUSTOM_LIMIT:
        raise CanvasError(tr('s.agentCustomTooBig'), 413)
    runtime = Path(runtime)
    path = runtime / AGENT_CUSTOM_NAME
    body = text.strip()
    if not body:
        try:
            if path.is_symlink() or path.exists():
                path.unlink()
        except FileNotFoundError:
            pass
        except OSError:
            raise CanvasError(tr('s.agentCustomWrite'), 500)
        return ''
    tmp = path.with_name('.' + path.name + '.tmp-' + str(os.getpid()) + '-' + secrets.token_hex(3))
    try:
        tmp.write_bytes(body.encode('utf-8'))
        os.replace(tmp, path)
    except OSError:
        try:
            tmp.unlink()
        except OSError:
            pass
        raise CanvasError(tr('s.agentCustomWrite'), 500)
    return body

def read_agent_custom_payload(handler):
    """Markdown string from POST /api/agent-custom. 400 on a bad body, 413 when the raw body is over the cap."""
    try:
        length = int(handler.headers.get('Content-Length', '0'))
    except ValueError:
        raise CanvasError(tr('s.badSize'))
    if length <= 0:
        raise CanvasError(tr('s.badSize'))
    if length > AGENT_CUSTOM_BODY_LIMIT:
        drain_request_body(handler, length)
        raise CanvasError(tr('s.agentCustomTooBig'), 413)
    try:
        data = json.loads(handler.rfile.read(length))
    except ValueError:
        raise CanvasError(tr('s.bodyObject'))
    if not isinstance(data, dict) or not isinstance(data.get('markdown'), str):
        raise CanvasError(tr('s.bodyObject'))
    return data['markdown']

def agent_custom_visible(status, text):
    """Text the editor shows. Blank after trim is an empty string. 'toobig' is refused by the caller."""
    if status != 'ok' or not isinstance(text, str):
        return ''
    return text.strip()

class ScanCache:
    def __init__(self, runtime, ttl=2.0):
        self.runtime = runtime
        self.ttl = ttl
        self.lock = threading.Lock()
        self.at = 0.0
        self.value = []
    def get(self):
        with self.lock:
            if time.time() - self.at > self.ttl:
                self.value = scan_canvases(self.runtime)
                self.at = time.time()
            return list(self.value)
    def invalidate(self):
        with self.lock:
            self.at = 0.0

def public_record(record):
    keep = ('id', 'display_id', 'name', 'dir', 'path', 'created_at', 'project_path', 'metadata_missing')
    shown = {key: record.get(key) for key in keep}
    shown['locked'] = record.get('locked') is True
    # Live rows stay the previous shape. Archived rows add archived_at; trash is only for legacy trash/ directories.
    if record.get('archived'):
        shown['archived'] = True
        shown['archived_at'] = record.get('archived_at')
        if record.get('trash'):
            shown['trash'] = record.get('trash')
    return shown

def wants_archived(handler):
    """True when the query asks for trash/ instead of canvases/."""
    raw = (parse_qs(urlparse(handler.path).query).get('archived') or [''])[0]
    return isinstance(raw, str) and raw.strip().lower() in ('1', 'true', 'yes')

def query_trash_name(handler):
    raw = (parse_qs(urlparse(handler.path).query).get('trash') or [None])[0]
    if raw is None or raw == '':
        return None
    return raw if isinstance(raw, str) else None


# ---------------------------------------------------------------------------
# Design system mirror (one per runtime, served at /ds/)
# ---------------------------------------------------------------------------
DS_DIR_NAME = 'design-system'
DS_REQUIRED_FILES = ('design-system.json', 'tokens.css', 'components.css')
DS_OPTIONAL_FILES = ('components.js',)
DS_FILE_NAMES = DS_REQUIRED_FILES + DS_OPTIONAL_FILES
DS_TOKEN_CATEGORIES = ('color', 'typography', 'spacing', 'radius', 'shadow', 'other')
DS_THEMES = ('light', 'dark')
DS_COMPONENT_ID_RE = re.compile(r'^[a-z0-9-]+$')
DS_TOKEN_NAME_RE = re.compile(r'^--[A-Za-z0-9_-]+$')
DS_FILE_LIMIT = 8 * 1024 * 1024
DS_BODY_LIMIT = 16 * 1024 * 1024
DS_PREVIEW_RE = re.compile(r'^/ds/preview/([^/]+)/(\d+)/?$')
DS_COMPONENT_PREVIEW_RE = re.compile(r'^/ds/preview/([^/]+)/?$')
_DS_CSS_COMMENT_RE = re.compile(r'/\*.*?\*/', re.S)
_DS_TOKEN_DECL_RE = re.compile(r'(--[A-Za-z0-9_-]+)\s*:')
_DS_CDN_RES = (
    re.compile(r'@import\s+(?:url\()?["\']?\s*https?://', re.I),
    re.compile(r'url\(\s*["\']?\s*https?://', re.I),
    re.compile(r'<link\b[^>]*https?://', re.I),
    re.compile(r'<script\b[^>]*\bsrc\s*=\s*["\']?\s*https?://', re.I),
)


def design_system_dir(runtime):
    return Path(runtime) / DS_DIR_NAME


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
    for block in _ds_extract_blocks(css, re.compile(r':root\s*\{')):
        found.update(_ds_declared_tokens(block))
    return found


def _ds_dark_tokens(css):
    found = set()
    opener = re.compile(r'\[data-theme\s*=\s*["\']dark["\']\]\s*\{')
    for block in _ds_extract_blocks(css, opener):
        found.update(_ds_declared_tokens(block))
    return found, bool(_ds_extract_blocks(css, opener) or opener.search(_ds_strip_css_comments(css)))


def _ds_cdn_hits(label, text):
    errors = []
    blob = text or ''
    for pattern in _DS_CDN_RES:
        if pattern.search(blob):
            errors.append('%s contains an external http(s) URL' % label)
            break
    return errors


def read_design_system_dir(path):
    """Load a mirror directory. Returns (files, errors). files maps names to text."""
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


def normalize_design_system_payload(payload):
    """Turn a PUT body into the same file map used by directory validation."""
    errors = []
    files = {}
    if not isinstance(payload, dict):
        return {}, ['payload must be a JSON object']
    raw_manifest = payload.get('design-system.json')
    if raw_manifest is None:
        errors.append('missing required file: design-system.json')
    elif isinstance(raw_manifest, dict):
        files['design-system.json'] = json.dumps(raw_manifest, ensure_ascii=False, indent=2) + '\n'
    elif isinstance(raw_manifest, str):
        files['design-system.json'] = raw_manifest
    else:
        errors.append('design-system.json must be an object or a JSON string')
    for name in ('tokens.css', 'components.css'):
        value = payload.get(name)
        if value is None:
            errors.append('missing required file: %s' % name)
        elif not isinstance(value, str):
            errors.append('%s must be a string' % name)
        else:
            files[name] = value
    if 'components.js' in payload and payload.get('components.js') is not None:
        value = payload.get('components.js')
        if not isinstance(value, str):
            errors.append('components.js must be a string')
        else:
            files['components.js'] = value
    for name, text in files.items():
        if len(text.encode('utf-8')) > DS_FILE_LIMIT:
            errors.append('%s is larger than %d bytes' % (name, DS_FILE_LIMIT))
    return files, errors


def validate_design_system_files(files):
    """Hard validation gates shared by CLI and PUT /api/design-system. Returns a list of errors."""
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
    for token in tokens:
        if not isinstance(token, dict):
            continue
        name = token.get('name')
        if not isinstance(name, str) or not DS_TOKEN_NAME_RE.match(name):
            continue
        if name not in root_tokens and name not in _ds_declared_tokens(_ds_strip_css_comments(tokens_css)):
            errors.append('token %s is declared in design-system.json but missing from tokens.css' % name)
        elif name not in root_tokens:
            errors.append('token %s must be defined in the :root block of tokens.css' % name)
        if token.get('dark_value') and name not in dark_tokens:
            errors.append('token %s has dark_value but is not defined in the [data-theme="dark"] block' % name)

    errors.extend(_ds_cdn_hits('tokens.css', files.get('tokens.css')))
    errors.extend(_ds_cdn_hits('components.css', files.get('components.css')))
    if 'components.js' in files:
        errors.extend(_ds_cdn_hits('components.js', files.get('components.js')))
    # Preserve order, drop duplicates.
    seen = set()
    unique = []
    for item in errors:
        if item not in seen:
            seen.add(item)
            unique.append(item)
    return unique


def populate_design_system_manifest(files):
    """Return a copy of files with updated_at filled when omitted."""
    out = dict(files)
    manifest = json.loads(out['design-system.json'])
    if not isinstance(manifest.get('updated_at'), str) or not manifest.get('updated_at').strip():
        manifest['updated_at'] = now()
        out['design-system.json'] = json.dumps(manifest, ensure_ascii=False, indent=2) + '\n'
    return out, manifest


def install_design_system(runtime, files):
    """Validate, stage, then atomically replace <runtime>/design-system/."""
    errors = validate_design_system_files(files)
    if errors:
        raise CanvasError(tr('s.dsInvalid'), 400, code='dsInvalid')
    staged_files, manifest = populate_design_system_manifest(files)
    runtime = Path(runtime)
    dest = design_system_dir(runtime)
    staging = runtime / ('.' + DS_DIR_NAME + '.tmp-' + str(os.getpid()) + '-' + secrets.token_hex(3))
    shutil.rmtree(staging, ignore_errors=True)
    try:
        staging.mkdir(parents=True, exist_ok=False)
        for name in DS_FILE_NAMES:
            if name not in staged_files:
                continue
            (staging / name).write_text(staged_files[name], encoding='utf-8')
        _replace_tree(staging, dest)
    except Exception:
        shutil.rmtree(staging, ignore_errors=True)
        raise
    return {
        'installed': True,
        'dir': str(dest),
        'name': manifest.get('name'),
        'version': manifest.get('version'),
        'updated_at': manifest.get('updated_at'),
        'themes': manifest.get('themes'),
    }


def load_installed_design_system(runtime):
    dest = design_system_dir(runtime)
    path = dest / 'design-system.json'
    if path.is_symlink() or not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def read_installed_ds_file(runtime, name):
    if name not in DS_FILE_NAMES:
        return None
    path = design_system_dir(runtime) / name
    if path.is_symlink() or not path.is_file():
        return None
    return path.read_bytes()


def _ds_preview_theme(runtime, theme):
    manifest = load_installed_design_system(runtime) or {}
    themes = manifest.get('themes') or []
    if theme != 'dark' or 'dark' not in themes:
        return 'light'
    return 'dark'


def _ds_preview_script(runtime):
    js_path = design_system_dir(runtime) / 'components.js'
    script = ''
    if js_path.is_file() and not js_path.is_symlink():
        script = '<script src="/ds/components.js"></script>'
    script += (
        '<script>window.addEventListener("message",function(e){'
        'var d=e.data||{};if(d.type==="ds-theme"&&(d.theme==="light"||d.theme==="dark"))'
        'document.documentElement.setAttribute("data-theme",d.theme);});</script>'
    )
    return script


def render_ds_component_preview(runtime, component_id, theme):
    manifest = load_installed_design_system(runtime)
    if not manifest:
        return None
    component = None
    for item in manifest.get('components') or []:
        if isinstance(item, dict) and item.get('id') == component_id:
            component = item
            break
    if component is None:
        return None
    theme = _ds_preview_theme(runtime, theme)
    title = escape(str(component.get('name') or component_id))
    desc = component.get('description')
    desc_html = '<p class="sim-desc">%s</p>' % escape(desc) if isinstance(desc, str) and desc.strip() else ''
    blocks = []
    for state in component.get('states') or []:
        if not isinstance(state, dict) or not isinstance(state.get('html'), str):
            continue
        label = escape(str(state.get('name') or ''))
        note = state.get('description')
        note_html = '<p class="sim-note">%s</p>' % escape(note) if isinstance(note, str) and note.strip() else ''
        blocks.append('<section class="sim-state"><h2>%s</h2>%s<div class="sim-live">%s</div></section>' % (label, note_html, state.get('html')))
    style = (
        '<style>'
        'html{--euc-sim-title:#0f172a;--euc-sim-label:#475569;--euc-sim-divider:rgba(15,23,42,.12);'
        '--euc-sim-canvas:var(--background,var(--color-background,var(--color-bg,#ffffff)))}'
        'html[data-theme="dark"]{--euc-sim-title:#f8fafc;--euc-sim-label:#94a3b8;--euc-sim-divider:rgba(248,250,252,.16);'
        '--euc-sim-canvas:var(--background,var(--color-background,var(--color-bg,#0a0a0a)))}'
        'html,body{margin:0;min-height:100%;background:var(--euc-sim-canvas);color:var(--euc-sim-title);'
        'font:15px/1.5 -apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif}'
        '.sim-doc{padding:24px}'
        '.sim-doc h1{margin:0 0 8px;font-size:22px;line-height:1.25;color:var(--euc-sim-title)}'
        '.sim-desc,.sim-note{margin:0 0 12px;color:var(--euc-sim-label);font-size:13px}'
        '.sim-doc hr{border:0;border-top:1px solid var(--euc-sim-divider);margin:0 0 20px}'
        '.sim-states{display:flex;flex-wrap:wrap;gap:20px 24px}'
        '.sim-state{min-width:min(100%,220px);flex:1 1 220px}'
        '.sim-state h2{margin:0 0 8px;font-size:12px;font-weight:600;letter-spacing:.04em;text-transform:uppercase;color:var(--euc-sim-label)}'
        '</style>'
    )
    return (
        '<!doctype html><html lang="en" data-theme="%s"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        '<title>%s</title>'
        '<link rel="stylesheet" href="/ds/tokens.css">'
        '<link rel="stylesheet" href="/ds/components.css">'
        '%s</head><body><div class="sim-doc"><h1>%s</h1>%s<hr><div class="sim-states">%s</div></div>%s</body></html>'
        % (theme, title, style, title, desc_html, ''.join(blocks), _ds_preview_script(runtime))
    )


def render_ds_preview(runtime, component_id, state_index, theme):
    manifest = load_installed_design_system(runtime)
    if not manifest:
        return None
    component = None
    for item in manifest.get('components') or []:
        if isinstance(item, dict) and item.get('id') == component_id:
            component = item
            break
    if component is None:
        return None
    states = component.get('states') or []
    if state_index < 0 or state_index >= len(states) or not isinstance(states[state_index], dict):
        return None
    snippet = states[state_index].get('html')
    if not isinstance(snippet, str):
        return None
    theme = _ds_preview_theme(runtime, theme)
    script = _ds_preview_script(runtime)
    title = escape('%s · %s' % (component.get('name') or component_id, states[state_index].get('name') or ''))
    return (
        '<!doctype html><html lang="en" data-theme="%s"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        '<title>%s</title>'
        '<link rel="stylesheet" href="/ds/tokens.css">'
        '<link rel="stylesheet" href="/ds/components.css">'
        '</head><body><div class="preview-root">%s</div>%s</body></html>'
        % (theme, title, snippet, script)
    )


def ds_spec_markdown(lang):
    name = 'ds-spec.zh.md' if lang == 'zh' else 'ds-spec.en.md'
    path = BUNDLE / 'assets' / name
    if not path.is_file():
        path = BUNDLE / 'assets' / 'ds-spec.en.md'
    return path.read_text(encoding='utf-8')


def validate_design_system_dir(path):
    files, errors = read_design_system_dir(path)
    if errors:
        return files, errors
    return files, validate_design_system_files(files)


# ---------------------------------------------------------------------------
# Phase 2: bind a canvas to the mirror (project.json design_system), inject
# host assets, freeze snapshots, and print an agent cheat sheet.
# ---------------------------------------------------------------------------
DS_ASSET_FILES = ('tokens.css', 'components.css', 'components.js')
DS_PHONE_SCOPE = 'phone'


def project_wants_design_system(config):
    return isinstance(config, dict) and config.get('design_system') is True


def design_system_installed(runtime):
    dest = design_system_dir(runtime)
    return all((dest / name).is_file() and not (dest / name).is_symlink() for name in DS_REQUIRED_FILES)


def apply_new_design_system_flag(project_dir, runtime, explicit=None):
    """Write project.json design_system for a newly created canvas.

    explicit True/False comes from --design-system / --no-design-system.
    When omitted, bind when a mirror is installed; otherwise leave the field off.
    """
    path = Path(project_dir) / 'project.json'
    config = json.loads(path.read_text(encoding='utf-8'))
    if explicit is True:
        wanted = True
    elif explicit is False:
        wanted = False
    elif design_system_installed(runtime):
        wanted = True
    else:
        if 'design_system' in config:
            config.pop('design_system', None)
            path.write_text(json.dumps(config, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
        return False
    config['design_system'] = wanted
    path.write_text(json.dumps(config, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    return wanted


def snapshot_ds_dir(snap):
    folder = Path(snap) / '_ds'
    if folder.is_symlink() or not folder.is_dir():
        return None
    tokens = folder / 'tokens.css'
    components = folder / 'components.css'
    if tokens.is_symlink() or not tokens.is_file() or components.is_symlink() or not components.is_file():
        return None
    return folder


def copy_design_system_assets(source, dest, scope_phone=False):
    """Copy tokens.css, components.css, and optional components.js into dest."""
    source, dest = Path(source), Path(dest)
    dest.mkdir(parents=True, exist_ok=True)
    copied = []
    for name in DS_ASSET_FILES:
        src = source / name
        if src.is_symlink() or not src.is_file():
            continue
        data = src.read_bytes()
        if scope_phone and name.endswith('.css'):
            data = scope_ds_css_for_phone(data.decode('utf-8')).encode('utf-8')
        (dest / name).write_bytes(data)
        copied.append(name)
    return copied


def freeze_snapshot_design_system(root, dest):
    """Copy the live mirror into snapshots/<rev>/_ds/ when the canvas is bound."""
    root, dest = Path(root), Path(dest)
    try:
        config = json.loads((root / 'project.json').read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return False
    if not project_wants_design_system(config):
        return False
    runtime = canvas_runtime_of(root)
    source = design_system_dir(runtime)
    if not design_system_installed(runtime):
        return False
    copy_design_system_assets(source, dest / '_ds', scope_phone=False)
    return True


def _css_skip_ws_comments(text, index):
    n = len(text)
    while index < n:
        if text[index].isspace():
            index += 1
            continue
        if text.startswith('/*', index):
            end = text.find('*/', index + 2)
            index = n if end < 0 else end + 2
            continue
        break
    return index


def _css_read_until(text, index, stop):
    n = len(text)
    quote = None
    while index < n:
        char = text[index]
        if quote:
            if char == '\\' and index + 1 < n:
                index += 2
                continue
            if char == quote:
                quote = None
            index += 1
            continue
        if char in ('"', "'"):
            quote = char
            index += 1
            continue
        if text.startswith('/*', index):
            end = text.find('*/', index + 2)
            index = n if end < 0 else end + 2
            continue
        if char in stop:
            return index
        index += 1
    return n


def _css_matching_brace(text, open_index):
    n = len(text)
    depth = 0
    index = open_index
    quote = None
    while index < n:
        char = text[index]
        if quote:
            if char == '\\' and index + 1 < n:
                index += 2
                continue
            if char == quote:
                quote = None
            index += 1
            continue
        if char in ('"', "'"):
            quote = char
            index += 1
            continue
        if text.startswith('/*', index):
            end = text.find('*/', index + 2)
            index = n if end < 0 else end + 2
            continue
        if char == '{':
            depth += 1
        elif char == '}':
            depth -= 1
            if depth == 0:
                return index
        index += 1
    return n - 1


def _scope_one_selector(selector):
    raw = selector.strip()
    if not raw:
        return raw
    lowered = raw.lower()
    if lowered in (':root', 'html', 'body', ':root body', 'html body'):
        return '.phone'
    if lowered.startswith(':root'):
        return '.phone' + raw[5:]
    if lowered.startswith('html'):
        rest = raw[4:]
        if not rest or rest[0] in '[:.# ':
            return '.phone' + rest
    if lowered.startswith('body'):
        rest = raw[4:]
        if not rest or rest[0] in '[:.# ':
            return '.phone' + rest
    if raw.startswith('[data-theme'):
        return '.phone' + raw
    if raw.startswith('.phone'):
        return raw
    return '.phone ' + raw


def _scope_selector_list(selectors):
    parts = []
    current = []
    depth = 0
    quote = None
    for char in selectors:
        if quote:
            current.append(char)
            if char == quote:
                quote = None
            continue
        if char in ('"', "'"):
            quote = char
            current.append(char)
            continue
        if char in '([':
            depth += 1
        elif char in ')]':
            depth = max(0, depth - 1)
        if char == ',' and depth == 0:
            parts.append(_scope_one_selector(''.join(current)))
            current = []
            continue
        current.append(char)
    if current:
        parts.append(_scope_one_selector(''.join(current)))
    return ', '.join(part for part in parts if part)


def scope_ds_css_for_phone(css):
    """Rewrite design-system CSS so it applies inside .phone and not host chrome."""
    text = css or ''
    out = []
    index = 0
    n = len(text)
    while index < n:
        start = index
        index = _css_skip_ws_comments(text, index)
        if index > start:
            out.append(text[start:index])
        if index >= n:
            break
        if text[index] == '@':
            prelude_end = _css_read_until(text, index, '{;')
            prelude = text[index:prelude_end]
            at_name = prelude.split(None, 1)[0].lower()
            if prelude_end < n and text[prelude_end] == ';':
                out.append(text[index:prelude_end + 1])
                index = prelude_end + 1
                continue
            if prelude_end >= n or text[prelude_end] != '{':
                out.append(text[index:])
                break
            close = _css_matching_brace(text, prelude_end)
            inner = text[prelude_end + 1:close]
            if at_name in ('@media', '@supports', '@layer', '@container'):
                out.append(prelude + '{' + scope_ds_css_for_phone(inner) + '}')
            else:
                out.append(text[index:close + 1])
            index = close + 1
            continue
        sel_end = _css_read_until(text, index, '{')
        if sel_end >= n or text[sel_end] != '{':
            out.append(text[index:])
            break
        close = _css_matching_brace(text, sel_end)
        out.append(_scope_selector_list(text[index:sel_end]))
        out.append(text[sel_end:close + 1])
        index = close + 1
    return ''.join(out)


def ds_wants_phone_scope(query):
    values = parse_qs(query or '').get('scope') or []
    return any(item == DS_PHONE_SCOPE for item in values)


def ds_asset_href(path, scope_phone=True):
    if scope_phone and path.endswith('.css'):
        return path + ('&' if '?' in path else '?') + 'scope=phone'
    return path


def design_system_head_tags(tokens_href, components_href, js_href=None):
    tags = [
        '<link rel="stylesheet" href="%s" data-ui-ds="tokens">' % escape(tokens_href, quote=True),
        '<link rel="stylesheet" href="%s" data-ui-ds="components">' % escape(components_href, quote=True),
    ]
    if js_href:
        tags.append('<script src="%s" data-ui-ds="script"></script>' % escape(js_href, quote=True))
    return ''.join(tags)


def live_design_system_hrefs(runtime, canvas_base=''):
    if not design_system_installed(runtime):
        return None
    prefix = '/ds/'
    hrefs = {
        'tokens': ds_asset_href(prefix + 'tokens.css'),
        'components': ds_asset_href(prefix + 'components.css'),
        'script': None,
    }
    js_path = design_system_dir(runtime) / 'components.js'
    if js_path.is_file() and not js_path.is_symlink():
        hrefs['script'] = prefix + 'components.js'
    return hrefs


def snapshot_design_system_hrefs(root, rev, canvas_base=''):
    snap = snapshot_dir(root, rev)
    folder = snapshot_ds_dir(snap) if snap is not None else None
    if folder is None:
        return None
    base = canvas_base if isinstance(canvas_base, str) else ''
    prefix = '%s/api/snapshots/%s/_ds/' % (base, rev)
    hrefs = {
        'tokens': ds_asset_href(prefix + 'tokens.css'),
        'components': ds_asset_href(prefix + 'components.css'),
        'script': None,
    }
    js_path = folder / 'components.js'
    if js_path.is_file() and not js_path.is_symlink():
        hrefs['script'] = prefix + 'components.js'
    return hrefs


def design_system_hrefs_for_page(root, runtime, rev=None, canvas_base=''):
    root = Path(root)
    if rev:
        snap = snapshot_dir(root, rev)
        project = snapshot_json(snap, 'project.json') if snap is not None else None
        if not project_wants_design_system(project):
            return None
        return snapshot_design_system_hrefs(root, rev, canvas_base)
    try:
        config = json.loads((root / 'project.json').read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return None
    if not project_wants_design_system(config):
        return None
    return live_design_system_hrefs(runtime, canvas_base)


def inject_design_system_assets(page, hrefs):
    if not hrefs or not isinstance(page, str):
        return page
    tags = design_system_head_tags(hrefs['tokens'], hrefs['components'], None)
    if '</head>' in page:
        page = page.replace('</head>', tags + '</head>', 1)
    else:
        page = tags + page
    script = hrefs.get('script')
    if script:
        tag = '<script src="%s" data-ui-ds="script"></script>' % escape(script, quote=True)
        if '</body>' in page:
            page = page.replace('</body>', tag + '</body>', 1)
        else:
            page += tag
    return page


def inject_host_design_system(page, root, runtime, rev=None, canvas_base=''):
    hrefs = design_system_hrefs_for_page(root, runtime, rev, canvas_base)
    return inject_design_system_assets(page, hrefs)


def snapshot_ds_file(snap, name):
    if name not in DS_ASSET_FILES:
        return None
    folder = snapshot_ds_dir(snap)
    if folder is None:
        return None
    path = folder / name
    if path.is_symlink() or not path.is_file():
        return None
    return path


def _md_cell(value):
    text = '' if value is None else str(value)
    return text.replace('|', '\\|').replace('\n', ' ').strip()


def render_ds_summary_markdown(runtime):
    manifest = load_installed_design_system(runtime)
    if not manifest:
        return None
    name = manifest.get('name') or 'Design system'
    version = manifest.get('version') or ''
    themes = manifest.get('themes') if isinstance(manifest.get('themes'), list) else []
    lines = [
        '# %s' % name,
        '',
        '- Version: %s' % (version or '(none)'),
        '- Themes: %s' % (', '.join(str(item) for item in themes) or 'light'),
        '',
        '## Tokens',
        '',
        '| Token | Light | Dark | Description |',
        '| --- | --- | --- | --- |',
    ]
    grouped = {}
    for token in manifest.get('tokens') or []:
        if not isinstance(token, dict) or not isinstance(token.get('name'), str):
            continue
        grouped.setdefault(token.get('category') or 'other', []).append(token)
    for category in DS_TOKEN_CATEGORIES:
        items = grouped.get(category) or []
        if not items:
            continue
        lines.append('| **%s** | | | |' % category)
        for token in items:
            lines.append('| `%s` | %s | %s | %s |' % (
                _md_cell(token.get('name')),
                _md_cell(token.get('value')),
                _md_cell(token.get('dark_value') or ''),
                _md_cell(token.get('description') or ''),
            ))
    lines.extend(['', '## Components', ''])
    for component in manifest.get('components') or []:
        if not isinstance(component, dict):
            continue
        cid = component.get('id') or ''
        title = component.get('name') or cid
        desc = component.get('description') or ''
        lines.append('### %s (`%s`)' % (title, cid))
        if desc:
            lines.append('')
            lines.append(str(desc).strip())
        for state in component.get('states') or []:
            if not isinstance(state, dict):
                continue
            lines.append('')
            lines.append('**%s**' % (state.get('name') or 'State'))
            if state.get('description'):
                lines.append('')
                lines.append(str(state.get('description')).strip())
            html = state.get('html')
            if isinstance(html, str) and html.strip():
                lines.append('')
                lines.append('```html')
                lines.append(html.strip())
                lines.append('```')
        lines.append('')
    lines.extend([
        '## Usage',
        '',
        '- Bound canvases (`project.json` `"design_system": true`) auto-inject `/ds/tokens.css` and `/ds/components.css`. Do not repeat those `<link>` tags in `frames/*.html`.',
        '- Reuse the token variables and component classes / HTML skeletons above. Do not hardcode colours, spacing, or radii.',
        '- Dark mode is `data-theme="dark"` on each `.phone`. The host sets that from `body.dark`; do not invent a separate dark-mode frame.',
        '- Historical snapshots keep a frozen `_ds/` copy. Live mirror updates do not restyle old snapshots.',
        '',
    ])
    return '\n'.join(lines)


class ListHandler(Handler):
    """List page, list API, and every canvas under /c/<id>/. One process, one port."""
    def __init__(self, *args, ctx, **kwargs):
        self._list_ctx = ctx
        self._canvas_bound = False
        Handler.__init__(self, *args, root=Path('.'), ctx=ctx, **kwargs)
    def lang_runtime(self):
        if self._canvas_bound:
            return canvas_runtime_of(self.root)
        return self._list_ctx['runtime']
    def lang_changed(self):
        self._list_ctx['cache'].invalidate()
    def reply_json(self, status, value):
        return self.reply(status, value)
    def log_message(self, format, *args):
        path = getattr(self, 'path', '')
        if path.startswith('/healthz') or path.endswith('/healthz'):
            return
        super().log_message(format, *args)
    def reply(self, status, value):
        data = json.dumps(value, ensure_ascii=False).encode()
        self.send_body(status, data, 'application/json; charset=utf-8', ('Cache-Control', 'no-store'))
    def page(self):
        target = BUNDLE / 'assets' / 'list.html'
        if not target.is_file():
            return self.send_error(404)
        data = inject_i18n(target.read_text(encoding='utf-8'), self._list_ctx['runtime']).encode('utf-8')
        self.send_body(200, data, 'text/html; charset=utf-8', ('Cache-Control', 'no-store'))
    def agent_custom_get(self):
        """GET /api/agent-custom: the list-wide note, or an empty string when there is nothing to append."""
        status, text = read_agent_custom(self._list_ctx['runtime'])
        if status == 'toobig':
            return self.reply(413, {'error': tr('s.agentCustomTooBig')})
        return self.reply(200, {'markdown': agent_custom_visible(status, text)})
    def agent_custom_post(self):
        """POST /api/agent-custom {"markdown": "..."} writes <runtime>/AGENT.custom.md. Same-origin, 64 KiB."""
        if not same_origin(self):
            return self.reply(403, {'error': tr('s.originMismatch')})
        try:
            stored = write_agent_custom(self._list_ctx['runtime'], read_agent_custom_payload(self))
        except CanvasError as error:
            return self.reply(error.status, {'error': str(error)})
        return self.reply(200, {'markdown': stored})
    def redirect_ds(self):
        query = urlparse(self.path).query
        location = '/ds/' + (('?' + query) if query else '')
        self.send_response(302)
        self.send_header('Location', location)
        self.send_header('Cache-Control', 'no-store')
        self.send_header('Content-Length', '0')
        self.end_headers()
    def send_ds_page(self):
        target = BUNDLE / 'assets' / 'ds.html'
        if not target.is_file():
            return self.send_error(404)
        data = inject_i18n(target.read_text(encoding='utf-8'), self._list_ctx['runtime']).encode('utf-8')
        self.send_body(200, data, 'text/html; charset=utf-8', ('Cache-Control', 'no-store'))
    def send_ds_spec(self):
        lang, _forced = self.agent_doc_lang()
        text = ds_spec_markdown(lang)
        self.send_body(200, text.encode('utf-8'), 'text/markdown; charset=utf-8',
                       ('Cache-Control', 'no-store'), ('Content-Language', lang),
                       ('X-Content-Type-Options', 'nosniff'))
    def send_ds_file(self, name):
        data = read_installed_ds_file(self._list_ctx['runtime'], name)
        if data is None:
            return self.send_error(404)
        if name.endswith('.css') and ds_wants_phone_scope(urlparse(self.path).query):
            data = scope_ds_css_for_phone(data.decode('utf-8')).encode('utf-8')
        types = {
            'design-system.json': 'application/json; charset=utf-8',
            'tokens.css': 'text/css; charset=utf-8',
            'components.css': 'text/css; charset=utf-8',
            'components.js': 'text/javascript; charset=utf-8',
        }
        self.send_body(200, data, types.get(name, 'application/octet-stream'), ('Cache-Control', 'no-store'))
    def send_ds_summary(self):
        text = render_ds_summary_markdown(self._list_ctx['runtime'])
        if text is None:
            return self.send_error(404)
        self.send_body(200, text.encode('utf-8'), 'text/markdown; charset=utf-8',
                       ('Cache-Control', 'no-store'), ('X-Content-Type-Options', 'nosniff'))
    def send_ds_preview(self, component_id, state_index):
        query = parse_qs(urlparse(self.path).query)
        theme = (query.get('theme') or ['light'])[0]
        html = render_ds_preview(self._list_ctx['runtime'], component_id, state_index, theme)
        if html is None:
            return self.send_error(404)
        self.send_body(200, html.encode('utf-8'), 'text/html; charset=utf-8', ('Cache-Control', 'no-store'))
    def send_ds_component_preview(self, component_id):
        query = parse_qs(urlparse(self.path).query)
        theme = (query.get('theme') or ['light'])[0]
        html = render_ds_component_preview(self._list_ctx['runtime'], component_id, theme)
        if html is None:
            return self.send_error(404)
        self.send_body(200, html.encode('utf-8'), 'text/html; charset=utf-8', ('Cache-Control', 'no-store'))
    def put_design_system(self):
        if not same_origin(self):
            return self.reply(403, {'error': tr('s.originMismatch')})
        if not self.require_remote_write():
            return
        try:
            payload = read_json_body(self, DS_BODY_LIMIT)
            files, errors = normalize_design_system_payload(payload)
            if not errors:
                errors = validate_design_system_files(files)
            if errors:
                return self.reply(400, {'error': tr('s.dsInvalid'), 'errors': errors})
            with create_lock(self._list_ctx['runtime']):
                result = install_design_system(self._list_ctx['runtime'], files)
        except CanvasError as error:
            body = {'error': str(error)}
            return self.reply(error.status, body)
        return self.reply(200, result)
    def list_healthz(self):
        ctx = self._list_ctx
        return {'service': 'ui-canvas-list', 'pid': os.getpid(), 'runtime': str(ctx['runtime']), 'version': ctx['version'],
                'app_version': APP_VERSION, 'port': ctx['port'], 'started_at': ctx['started_at'], 'bind': ctx.get('bind'),
                'id_schemes': list(ID_SCHEMES), 'routing': 'path',
                'remote_write_enabled': remote_write_enabled()}
    def route(self):
        path = urlparse(self.path).path
        match = re.match(r'^/api/canvases/([^/]+)(?:/(rename|restore|lock|unlock))?/?$', path)
        if not match:
            return path, None, None
        return path, unquote(match.group(1)), match.group(2)
    def bind_canvas(self):
        """If this request is /c/<id>..., bind that canvas and rewrite the path.

        Returns True when the canvas handler should run, False when this method already
        answered (redirect or 404), and None when the path is not a canvas route.
        canvases/ is checked first (active or archived in place), then the newest
        legacy trash/ directory for that id.
        """
        parsed = urlparse(self.path)
        match = CANVAS_ROUTE_RE.match(parsed.path)
        if not match:
            return None
        raw_id = unquote(match.group(1))
        rest = match.group(2)
        try:
            cid = normalize_canvas_id(raw_id)
        except CanvasError:
            self.send_error(404)
            return False
        query = ('?' + parsed.query) if parsed.query else ''
        if rest is None:
            self.send_response(302)
            self.send_header('Location', '/c/%s/%s' % (cid, query))
            self.send_header('Cache-Control', 'no-store')
            self.send_header('Content-Length', '0')
            self.end_headers()
            return False
        try:
            cdir = find_served_canvas(self._list_ctx['runtime'], raw_id)
        except CanvasError as error:
            if error.status == 404:
                self.send_error(404)
            else:
                self.reply(error.status, {'error': str(error)})
            return False
        if cdir.parent.name == 'trash':
            record = archived_record(cdir)
        else:
            record = canvas_record(cdir)
        self.root = cdir
        self._canvas_bound = True
        self.ctx = {
            'id': record['id'], 'name': record.get('name'), 'port': self._list_ctx['port'],
            'list_port': self._list_ctx['port'], 'started_at': self._list_ctx['started_at'],
            'version': self._list_ctx['version'], 'bind': self._list_ctx.get('bind'),
            'loopback_only': self._list_ctx.get('loopback_only'),
            'listeners': self._list_ctx.get('listeners') or [],
            'base': '/c/%s' % record['id'], 'runtime': self._list_ctx['runtime'],
            'archived': canvas_archived(cdir),
        }
        self.path = rest + query
        return True
    def do_GET(self):
        bound = self.bind_canvas()
        if bound is False:
            return
        if bound:
            return Handler.do_GET(self)
        if self.handle_remote_api('GET'):
            return
        path, cid, action = self.route()
        try:
            if path == '/healthz':
                return self.reply(200, self.list_healthz())
            if path in ('/', '/index.html'):
                return self.page()
            if path in ('/agent', '/agent/'):
                return self.send_agent_page()
            if path == '/agent.md':
                return self.send_agent_md()
            if path == '/uic.py':
                return self.send_uic_py()
            if path == '/api/lang':
                return self.lang_get()
            if path == '/api/agent-custom':
                return self.agent_custom_get()
            if path == '/api/design-system':
                return self.reply(405, {'error': tr('s.methodNotAllowed')})
            if path == '/api/preview-hosts':
                return self.reply(200, preview_hosts_payload(self._list_ctx.get('listeners') or [], self._list_ctx.get('port')))
            if path == '/api/update-check':
                return self.reply(200, update_check_payload())
            if path.startswith('/tool/'):
                name = path.removeprefix('/tool/')
                if name not in ('canvas.js', 'canvas.css', 'i18n.js', 'preview.js', 'ds.js', 'ds.css'):
                    return self.send_error(404)
                return self.send_file(BUNDLE / 'assets' / name)
            if path == '/ds':
                return self.redirect_ds()
            if path == '/ds/' or path == '/ds/index.html':
                return self.send_ds_page()
            if path == '/ds/spec.md':
                return self.send_ds_spec()
            if path == '/ds/summary.md':
                return self.send_ds_summary()
            if path in ('/ds/design-system.json', '/ds/tokens.css', '/ds/components.css', '/ds/components.js'):
                return self.send_ds_file(path.rsplit('/', 1)[-1])
            preview = DS_PREVIEW_RE.match(path)
            if preview:
                return self.send_ds_preview(unquote(preview.group(1)), int(preview.group(2)))
            component_preview = DS_COMPONENT_PREVIEW_RE.match(path)
            if component_preview:
                return self.send_ds_component_preview(unquote(component_preview.group(1)))
            if path == '/api/canvases':
                if wants_archived(self):
                    items = [public_record(item) for item in scan_archived(self._list_ctx['runtime'])]
                    return self.reply(200, {'canvases': items, 'archived': True, 'list_port': self._list_ctx['port'],
                                            'version': self._list_ctx['version'], 'app_version': APP_VERSION})
                items = [public_record(item) for item in self._list_ctx['cache'].get()]
                return self.reply(200, {'canvases': items, 'list_port': self._list_ctx['port'],
                                        'version': self._list_ctx['version'], 'app_version': APP_VERSION})
            if cid is not None and action is None:
                if wants_archived(self):
                    entry = find_archived(self._list_ctx['runtime'], cid, query_trash_name(self))
                    record = public_record(archived_record(entry) if entry.parent.name == 'trash' else in_place_archived_record(entry))
                    record['stats'] = canvas_stats(entry)
                    return self.reply(200, record)
                entry = find_canvas(self._list_ctx['runtime'], cid)
                if archived_stamp(read_canvas_json(entry)):
                    raise CanvasError(tr('s.noCanvas', id=display_canvas_id(parse_live_dir(entry.name)[0])), 404)
                record = public_record(canvas_record(entry))
                record['stats'] = canvas_stats(entry)
                return self.reply(200, record)
            self.send_error(404)
        except CanvasError as error:
            self.reply(error.status, {'error': str(error)})
    def mutate(self, method):
        path, cid, action = self.route()
        if cid is None:
            return self.reply(404, {'error': tr('s.noEndpoint')})
        if not same_origin(self):
            return self.reply(403, {'error': tr('s.originMismatch')})
        runtime = self._list_ctx['runtime']
        try:
            if method == 'POST' and action == 'lock':
                result = set_canvas_lock(runtime, cid, True)
            elif method == 'POST' and action == 'unlock':
                result = set_canvas_lock(runtime, cid, False)
            elif method == 'POST' and action == 'rename':
                payload = read_json_body(self, 8000)
                result = rename_canvas(runtime, cid, payload.get('name'))
            elif method == 'POST' and action == 'restore':
                result = restore_canvas(runtime, cid, read_restore_trash(self), self._list_ctx.get('bind'))
            elif method == 'DELETE' and action is None:
                result = remove_canvas(runtime, cid)
            else:
                return self.reply(405, {'error': tr('s.methodNotAllowed')})
        except CanvasError as error:
            return self.reply(error.status, {'error': str(error)})
        finally:
            self._list_ctx['cache'].invalidate()
        self.reply(200, result)
    def tool_file(self, name):
        target = BUNDLE / 'assets' / name
        data = target.read_bytes()
        self.send_body(200, data, 'text/javascript; charset=utf-8', ('Cache-Control', 'no-store'))
    def do_HEAD(self):
        bound = self.bind_canvas()
        if bound is False:
            return
        if bound:
            return Handler.do_HEAD(self)
        self.send_error(405)
    def do_POST(self):
        bound = self.bind_canvas()
        if bound is False:
            return
        if bound:
            return Handler.do_POST(self)
        path = urlparse(self.path).path
        if path == '/api/lang':
            return self.lang_post()
        if path == '/api/agent-custom':
            return self.agent_custom_post()
        if path == '/api/design-system':
            return self.reply(405, {'error': tr('s.methodNotAllowed')})
        if self.handle_remote_api('POST'):
            return
        self.mutate('POST')
    def do_PATCH(self):
        bound = self.bind_canvas()
        if bound is False:
            return
        if bound:
            return Handler.do_PATCH(self)
        self.send_error(405)
    def do_PUT(self):
        bound = self.bind_canvas()
        if bound is False:
            return
        if bound:
            return Handler.do_PUT(self)
        path = urlparse(self.path).path
        if path == '/api/design-system':
            return self.put_design_system()
        if self.handle_remote_api('PUT'):
            return
        self.send_error(405)
    def do_DELETE(self):
        bound = self.bind_canvas()
        if bound is False:
            return
        if bound:
            return Handler.do_DELETE(self)
        if self.handle_remote_api('DELETE'):
            return
        self.mutate('DELETE')
    def require_remote_write(self):
        """Bearer auth for remote writes. Browser Origin is not required."""
        failure = remote_write_auth_failure(self.headers)
        if failure is None:
            return True
        status, payload = failure
        self.reply(status, payload)
        return False
    def handle_remote_api(self, method):
        """List-service remote canvas API. True when this method answered the request."""
        path = urlparse(self.path).path
        if method == 'POST' and path in ('/api/canvases', '/api/canvases/'):
            self.remote_create()
            return True
        files = REMOTE_FILES_RE.match(path)
        if files:
            self.remote_files(method, unquote(files.group(1)), files.group(2))
            return True
        reply = REMOTE_REPLY_RE.match(path)
        if reply:
            if method != 'POST':
                self.reply(405, {'error': tr('s.methodNotAllowed')})
            else:
                self.remote_reply(unquote(reply.group(1)), unquote(reply.group(2)))
            return True
        snap = REMOTE_SNAPSHOT_RE.match(path)
        if snap:
            if method != 'POST':
                self.reply(405, {'error': tr('s.methodNotAllowed')})
            else:
                self.remote_snapshot(unquote(snap.group(1)))
            return True
        return False
    def remote_canvas_dir(self, cid):
        return find_canvas(self._list_ctx['runtime'], cid)
    def remote_create(self):
        if not self.require_remote_write():
            return
        try:
            payload = read_optional_json_body(self, REMOTE_JSON_LIMIT)
            name = payload.get('name')
            if name is None:
                name = REMOTE_DEFAULT_NAME
            flag = payload.get('design_system') if isinstance(payload, dict) else None
            if flag is not None and not isinstance(flag, bool):
                raise CanvasError(tr('s.designSystemFlag'), 400)
            result = new_canvas(self._list_ctx['runtime'], name, bind=self._list_ctx.get('bind'),
                                list_port=self._list_ctx.get('port'), design_system=flag)
        except CanvasError as error:
            return self.reply(error.status, {'error': str(error)})
        finally:
            self._list_ctx['cache'].invalidate()
        self.reply(201, result)
    def remote_files(self, method, cid, raw_relpath):
        relpath = None if raw_relpath in (None, '') else unquote(raw_relpath)
        if method == 'GET':
            try:
                cdir = self.remote_canvas_dir(cid)
                if relpath is None:
                    return self.reply(200, {'id': parse_live_dir(cdir.name)[0], 'files': list_remote_files(cdir)})
                path, data = read_remote_file(cdir, relpath)
            except CanvasError as error:
                return self.reply(error.status, {'error': str(error)})
            content_type = self.guess_type(path)
            if path.endswith('.json'):
                content_type = 'application/json; charset=utf-8'
            elif path.endswith('.md'):
                content_type = 'text/markdown; charset=utf-8'
            elif path.endswith('.html'):
                content_type = 'text/html; charset=utf-8'
            return self.send_body(200, data, content_type, ('Cache-Control', 'no-store'))
        if method not in ('PUT', 'DELETE'):
            return self.reply(405, {'error': tr('s.methodNotAllowed')})
        if relpath is None:
            return self.reply(405, {'error': tr('s.methodNotAllowed')})
        if not self.require_remote_write():
            return
        runtime = self._list_ctx['runtime']
        try:
            with create_lock(runtime):
                cdir = self.remote_canvas_dir(cid)
                if method == 'PUT':
                    result = write_remote_file(cdir, relpath, read_raw_body(self, REMOTE_FILE_LIMIT))
                else:
                    result = delete_remote_file(cdir, relpath)
        except CanvasError as error:
            return self.reply(error.status, {'error': str(error)})
        finally:
            self._list_ctx['cache'].invalidate()
        self.reply(200, result)
    def remote_reply(self, cid, comment_id):
        if not self.require_remote_write():
            return
        try:
            payload = read_json_body(self, 24000)
            text = payload.get('text')
            if not isinstance(text, str) or not 0 < len(text.strip()) <= 4000:
                raise CanvasError(tr('s.commentLen'))
            status = payload.get('status', 'changed')
            cdir = self.remote_canvas_dir(cid)
            refuse_if_archived(cdir)
            comment = reply_to_comment(cdir, comment_id, text.strip(), status)
        except CanvasError as error:
            return self.reply(error.status, {'error': str(error)})
        self.reply(200, {'comment': comment})
    def remote_snapshot(self, cid):
        if not self.require_remote_write():
            return
        try:
            payload = read_optional_json_body(self, REMOTE_JSON_LIMIT)
            revision = payload.get('revision')
            if revision is None:
                revision = payload.get('label')
            cdir = self.remote_canvas_dir(cid)
            with create_lock(self._list_ctx['runtime']):
                result = create_canvas_snapshot(cdir, revision)
        except CanvasError as error:
            return self.reply(error.status, {'error': str(error)})
        self.reply(201, result)

def probe_list(port):
    state, data = probe_json(port)
    if state == 'ok' and data.get('service') == 'ui-canvas-list':
        return 'ok', data
    if state == 'refused':
        return 'refused', None
    return 'foreign', data

def run_list_serve(args):
    runtime = runtime_dir(args.runtime_dir)
    ensure_runtime(runtime)
    try_pin_app(runtime)
    port = list_port_value(args.list_port)
    ctx = {'runtime': runtime, 'version': bundle_version(), 'port': port, 'started_at': now(), 'bind': args.bind,
           'loopback_only': bind_is_loopback(args.bind), 'cache': ScanCache(runtime)}
    try:
        servers, advertised, bind_errors, port = bind_servers(args.bind, port, partial(ListHandler, ctx=ctx))
    except OSError as error:
        if error.errno in (errno.EADDRINUSE, 48, 98):
            state, data = probe_list(port)
            if state == 'ok':
                print(json.dumps({'note': tr('s.listRunning'), 'pid': data.get('pid')}, ensure_ascii=False), flush=True)
                sys.exit(0)
            print(json.dumps({'error': tr('s.portBusy', port=port)}, ensure_ascii=False), file=sys.stderr, flush=True)
            sys.exit(EXIT_PORT_IN_USE)
        raise
    ctx['port'] = port
    ctx['listeners'] = [listener_record(address, server) for address, server in servers]
    binds = [value for value, _ in servers]
    def _ready(urls, port):
        print(json.dumps({'service': 'ui-canvas-list', 'url': urls[0]['url'], 'urls': urls, 'binds': binds, 'port': port,
                          'bind_errors': bind_errors, 'pid': os.getpid(), 'runtime': str(runtime),
                          'version': ctx['version'], 'app_version': APP_VERSION}, ensure_ascii=False), flush=True)
    serve_all(servers, advertised, port, _ready)

def launchctl_target(label):
    return 'gui/%d/%s' % (os.getuid(), label)

def launchd_loaded(label):
    launchctl = shutil.which('launchctl')
    if not launchctl:
        return False
    try:
        return subprocess.run([launchctl, 'print', launchctl_target(label)], capture_output=True, timeout=10).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False

def kickstart_and_wait(port, wait):
    """Ask launchd to start the (loaded) list-service job and wait for its /healthz. False when it did not come up."""
    label = os.environ.get('UI_CANVAS_LAUNCH_LABEL', LAUNCH_LABEL)
    try:
        subprocess.run([shutil.which('launchctl'), 'kickstart', launchctl_target(label)], capture_output=True, timeout=30)
    except (OSError, subprocess.SubprocessError, TypeError):
        return False
    deadline = time.time() + wait
    while time.time() < deadline:
        if probe_list(port)[0] == 'ok':
            return True
        time.sleep(0.2)
    return False

def list_has_numbered_ids(data):
    """True when this list process can see canvases/<port>-1, not only 6-character ids."""
    schemes = data.get('id_schemes') if isinstance(data, dict) else None
    return isinstance(schemes, (list, tuple)) and 'number' in schemes

def list_has_path_routing(data):
    """True when this list process serves canvases at /c/<id>/ on the list port."""
    return isinstance(data, dict) and data.get('routing') == 'path'

def _describe_list(runtime, port, bind, data, started, restarted, for_ids, for_routing=False):
    """ensure-list JSON. URLs are built by the caller, outside list.lock (Tailscale can be slow)."""
    urls = advertised_urls(port, data.get('bind') or bind)
    result = {'ok': True, 'started': started, 'restarted': restarted, 'url': urls[0]['url'], 'urls': urls,
              'local_url': url_for('127.0.0.1', port), 'port': port, 'pid': data.get('pid'), 'bind': data.get('bind') or bind,
              'runtime': data.get('runtime'), 'version': data.get('version'), 'app_version': data.get('app_version'),
              'id_schemes': data.get('id_schemes'),
              'routing': data.get('routing'), 'log': str(runtime / 'logs' / 'list.log')}
    # On stdout, not stderr: a stderr line is easy to treat as a failure when the restart worked.
    if restarted and for_ids:
        result['restarted_reason'] = 'id_schemes'
        result['note'] = tr('s.listRestartedForIds')
    elif restarted and for_routing:
        result['restarted_reason'] = 'routing'
        result['note'] = tr('s.listRestartedForRouting')
    return result

def ensure_list(runtime, port, bind=None, restart_if_outdated=False, wait=15.0):
    bind = bind or default_bind()
    ensure_runtime(runtime)

    def check_runtime(data):
        if data.get('runtime') and str(data['runtime']) != str(runtime):
            raise CanvasError(tr('s.listOtherRuntime', port=port, runtime=data['runtime']), 409)

    def already_good(data):
        # A version-hash mismatch restarts only with --restart-if-outdated (an older copy must
        # not be able to downgrade a newer list). Missing id_schemes is different: that process
        # still has the pre-numbering directory pattern in memory and cannot see or stop canvas 1.
        if not list_has_numbered_ids(data):
            return False
        if not list_has_path_routing(data):
            return False
        if restart_if_outdated and data.get('version') != bundle_version(BUNDLE):
            return False
        return True

    state, data = probe_list(port)
    if state == 'foreign':
        raise CanvasError(tr('s.portForeign', port=port), 409)
    if state == 'ok':
        check_runtime(data)
        if already_good(data):
            return _describe_list(runtime, port, bind, data, False, False, False)

    started = False
    restarted = False
    for_ids = False
    for_routing = False
    # Probe, decide and terminate under one lock. Two `new`s must not both try to kill the old list.
    with file_lock(runtime / 'run' / 'list.lock', max(30.0, float(wait) + 20.0)):
        state, data = probe_list(port)
        if state == 'foreign':
            raise CanvasError(tr('s.portBusy', port=port), 409)
        if state == 'ok':
            check_runtime(data)
            if already_good(data):
                state = 'ok'  # the process ahead of us already restarted it
            else:
                for_ids = not list_has_numbered_ids(data)
                for_routing = not list_has_path_routing(data)
                sync_app(runtime)
                want = bundle_version(runtime / 'app')
                label = os.environ.get('UI_CANVAS_LAUNCH_LABEL', LAUNCH_LABEL)
                managed = launchd_loaded(label)
                if managed:
                    subprocess.run([shutil.which('launchctl'), 'kickstart', '-k', launchctl_target(label)], capture_output=True, timeout=30)
                else:
                    pid = data.get('pid')
                    owner = listening_pid(port)
                    if not (isinstance(pid, int) and owner == pid and 'canvas.py' in process_args(pid) and 'list-serve' in process_args(pid)):
                        raise CanvasError(tr('s.listOldUnknown'), 409, code='listOldUnknown')
                    if not terminate_pid(pid):
                        raise CanvasError(tr('s.listOldStop'), 500)
                restarted = True
                deadline = time.time() + wait
                while time.time() < deadline:
                    state, data = probe_list(port)
                    if state == 'ok' and data.get('version') == want and (not for_ids or list_has_numbered_ids(data)) and (not for_routing or list_has_path_routing(data)):
                        break
                    if state == 'refused' and not managed:
                        break
                    time.sleep(0.2)
                # launchd (or anything else) brought the old binary back. Do not report success
                # and do not let the next `new` spend another 15s repeating it in silence.
                if state == 'ok' and for_ids and not list_has_numbered_ids(data):
                    raise CanvasError(tr('s.listStillUnnumbered'), 409, code='listStillUnnumbered')
                if state == 'ok' and for_routing and not list_has_path_routing(data):
                    raise CanvasError(tr('s.listStillUnrouted'), 409, code='listStillUnrouted')
        if state != 'ok':
            sync_app(runtime)
            if launchd_loaded(os.environ.get('UI_CANVAS_LAUNCH_LABEL', LAUNCH_LABEL)) and kickstart_and_wait(port, min(wait, 8.0)):
                # a loaded LaunchAgent owns the list service: let launchd start it (stays supervised) instead of a stray Popen
                state, data = probe_list(port)
                started = True
            else:
                command = [sys.executable, str(app_script(runtime)), 'list-serve', '--runtime-dir', str(runtime), '--list-port', str(port), '--bind', bind]
                log = runtime / 'logs' / 'list.log'
                proc = spawn_detached(command, log, runtime)
                deadline = time.time() + wait
                data = None
                while time.time() < deadline:
                    code = proc.poll()
                    state, found = probe_list(port)
                    if state == 'ok' and found.get('pid') == proc.pid:
                        keep_reaping(proc)
                        data, started = found, True
                        break
                    if code is not None:
                        if state == 'ok':  # another instance won the race
                            data = found
                            break
                        raise CanvasError(tr('s.listStartFailed', code=code, detail=tail_text(log).strip()[-600:]), 500)
                    time.sleep(0.1)
                if data is None:
                    try:
                        proc.terminate()
                    except OSError:
                        pass
                    raise CanvasError(tr('s.listStartTimeout', detail=tail_text(log).strip()[-600:]), 500)
            if for_ids and not list_has_numbered_ids(data):
                raise CanvasError(tr('s.listStillUnnumbered'), 409, code='listStillUnnumbered')
            if for_routing and not list_has_path_routing(data):
                raise CanvasError(tr('s.listStillUnrouted'), 409, code='listStillUnrouted')
    # URLs may probe Tailscale (slow when it is down): build them outside the lock
    return _describe_list(runtime, port, bind, data, started, restarted, for_ids, for_routing)

def ensure_path_list(runtime, port, bind=None):
    """Restart this runtime's list when it cannot see numbered canvases or path routing.

    Called by `new` before a number is allocated, and the same check lives in ensure-list
    so the usual first step does it too. A list that is down, foreign, or bound to another
    runtime is left alone: `new` must still work when the list port belongs to someone else.
    The restart keeps the bind the running list reported. listOldUnknown is retried once:
    another `new` may have finished the restart while this one was deciding.
    """
    state, data = probe_list(port)
    if state != 'ok' or not isinstance(data, dict):
        return None
    reported = data.get('runtime')
    if reported and str(reported) != str(runtime):
        return None
    if list_has_numbered_ids(data) and list_has_path_routing(data):
        return None
    try:
        return ensure_list(runtime, port, data.get('bind') or bind, restart_if_outdated=False)
    except CanvasError as error:
        if error.code != 'listOldUnknown':
            raise
        state, again = probe_list(port)
        if (state == 'ok' and isinstance(again, dict) and list_has_numbered_ids(again) and list_has_path_routing(again)
                and (not again.get('runtime') or str(again.get('runtime')) == str(runtime))):
            return ensure_list(runtime, port, again.get('bind') or data.get('bind') or bind, restart_if_outdated=False)
        raise

def ensure_numbered_list(runtime, port, bind=None):
    return ensure_path_list(runtime, port, bind)

def render_plist(label, python, script, runtime, port, log_dir):
    template = (BUNDLE / 'scripts' / 'ui-canvas-list.plist.template').read_text()
    values = {'@LABEL@': label, '@PYTHON@': python, '@SCRIPT@': script, '@RUNTIME@': str(runtime), '@PORT@': str(port),
              '@LOG@': str(log_dir / 'list.log'), '@HOME@': str(Path.home())}
    for key, value in values.items():
        template = template.replace(key, xml_escape(value))
    plistlib.loads(template.encode('utf-8'))  # must be valid
    return template

def plist_path_for(label, plist_dir=None):
    base = Path(plist_dir).expanduser() if plist_dir else Path.home() / 'Library' / 'LaunchAgents'
    return base / (label + '.plist')

def run_install_list_agent(args):
    runtime = runtime_dir(args.runtime_dir)
    port = list_port_value(args.list_port)
    label = args.label
    target = plist_path_for(label, args.plist_dir)
    plan = {'label': label, 'plist': str(target), 'runtime': str(runtime), 'port': port, 'load': not args.no_load}
    if not args.yes:
        plan['dry_run'] = True
        plan['note'] = tr('s.planNoYes1')
        plan['plist_content'] = render_plist(label, sys.executable, str(runtime / 'app' / 'scripts' / 'canvas.py'), runtime, port, runtime / 'logs')
        return emit(plan)
    if not args.no_load and not shutil.which('launchctl'):
        fail(tr('s.noLaunchctl'), 2)
    ensure_runtime(runtime)
    sync_app(runtime)
    content = render_plist(label, sys.executable, str(runtime / 'app' / 'scripts' / 'canvas.py'), runtime, port, runtime / 'logs')
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content)
    plan['written'] = True
    if not args.no_load:
        launchctl = shutil.which('launchctl')
        subprocess.run([launchctl, 'bootout', launchctl_target(label)], capture_output=True, timeout=30)
        result = subprocess.run([launchctl, 'bootstrap', 'gui/%d' % os.getuid(), str(target)], capture_output=True, text=True, timeout=30)
        plan['bootstrap_returncode'] = result.returncode
        if result.returncode != 0:
            plan['bootstrap_error'] = result.stderr.strip()
    emit(plan)

def run_uninstall_list_agent(args):
    runtime = runtime_dir(args.runtime_dir)
    label = args.label
    target = plist_path_for(label, args.plist_dir)
    plan = {'label': label, 'plist': str(target), 'exists': target.is_file(), 'unload': not args.no_load}
    if not args.yes:
        plan['dry_run'] = True
        plan['note'] = tr('s.planNoYes2')
        return emit(plan)
    if not args.no_load:
        launchctl = shutil.which('launchctl')
        if launchctl:
            subprocess.run([launchctl, 'bootout', launchctl_target(label)], capture_output=True, timeout=30)
    if target.is_file():
        trash = runtime / 'trash'
        trash.mkdir(parents=True, exist_ok=True)
        moved = trash / (timestamp() + '-' + target.name)
        shutil.move(str(target), str(moved))  # keep a copy; never delete
        plan['moved_to'] = str(moved)
    emit(plan)


def resolve_root(args, parser):
    if getattr(args, 'canvas', None):
        runtime = runtime_dir(args.runtime_dir)
        try:
            root = find_canvas(runtime, args.canvas)
        except CanvasError as error:
            if error.status != 404:
                raise
            root = find_newest_trash(runtime, args.canvas)
            if root is None:
                raise
        refuse_if_archived(root)
        return root
    if getattr(args, 'project_dir', None):
        return args.project_dir.expanduser().resolve()
    parser.error(tr('s.needCanvas'))

def run_serve(args, parser):
    list_port = list_port_value(args.list_port)
    # Compatibility mode: serve any project directory on --port (no id/healthz identity).
    root = args.project_dir.expanduser().resolve()
    port, cid, name, meta = args.port or 8765, None, None, None
    try:
        manifest(root)
    except (OSError, ValueError, KeyError) as error:
        print(json.dumps({'warning': tr('s.projectUnavailable', error=error)}, ensure_ascii=False), file=sys.stderr, flush=True)
    ctx = {'id': cid, 'name': name, 'port': port, 'started_at': now(), 'version': bundle_version(), 'list_port': list_port,
           'bind': args.bind, 'loopback_only': bind_is_loopback(args.bind), 'base': ''}
    try:
        servers, advertised, bind_errors, port = bind_servers(args.bind, port, partial(Handler, root=root, ctx=ctx))
    except ValueError as error:
        parser.error(str(error))
    except OSError as error:
        print(json.dumps({'error': str(error)}, ensure_ascii=False), file=sys.stderr, flush=True)
        sys.exit(EXIT_PORT_IN_USE if error.errno in (errno.EADDRINUSE, 48, 98) else 1)
    ctx['port'] = port
    ctx['listeners'] = [listener_record(address, server) for address, server in servers]
    binds = [address for address, _ in servers]
    def _ready(urls, port):
        print(json.dumps({'service': 'ui-canvas', 'id': cid, 'display_id': display_canvas_id(cid, (meta or {}).get('id_scheme')) if cid else None,
                          'url': urls[0]['url'], 'urls': urls, 'bind': binds[0], 'binds': binds,
                          'port': port, 'bind_errors': bind_errors, 'project_dir': str(root), 'pid': os.getpid(),
                          'version': ctx['version'], 'app_version': APP_VERSION, 'serve_marker': SERVE_MARKER}, ensure_ascii=False), flush=True)
    serve_all(servers, advertised, port, _ready)

def build_parser():
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument('--runtime-dir', help=tr('cli.runtimeDir'))
    common.add_argument('--list-port', type=int, default=None, help=tr('cli.listPort'))
    root = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    root.add_argument('--version', action='version',
                      version='easy-ui-canvas %s (%s)' % (APP_VERSION, bundle_version()))
    sub = root.add_subparsers(dest='command', required=True)
    def add(name, help_text, **kwargs):
        return sub.add_parser(name, parents=[common], help=help_text, **kwargs)
    def canvas_arg(p, required=False):
        p.add_argument('--canvas', help=tr('cli.canvasId'), required=required)
    def bind_arg(p):
        p.add_argument('--bind', '--host', dest='bind', default=default_bind(), help=tr('cli.bind'))
    p = add('ensure-list', tr('cli.ensureList'))
    bind_arg(p)
    p.add_argument('--restart-if-outdated', action='store_true', help=tr('cli.restartOutdated'))
    p = add('list-serve', tr('cli.listServe'))
    bind_arg(p)
    p = add('new', tr('cli.new'))
    p.add_argument('--name', required=True)
    p.add_argument('--project-path', help=tr('cli.projectPath'))
    p.add_argument('--from', dest='source', help=tr('cli.from'))
    p.add_argument('--created-by')
    ds_group = p.add_mutually_exclusive_group()
    ds_group.add_argument('--design-system', dest='design_system', action='store_true', default=None, help=tr('cli.designSystem'))
    ds_group.add_argument('--no-design-system', dest='design_system', action='store_false', help=tr('cli.noDesignSystem'))
    bind_arg(p)
    p = add('serve', tr('cli.serve'))
    p.add_argument('--project-dir', type=Path, required=True, help=tr('cli.projectDir'))
    p.add_argument('--port', type=int, default=None)
    bind_arg(p)
    p = add('lock', tr('cli.lock'))
    canvas_arg(p, True)
    p = add('unlock', tr('cli.unlock'))
    canvas_arg(p, True)
    p = add('list', tr('cli.list'))
    p.add_argument('--archived', action='store_true', help=tr('cli.archived'))
    p = add('services', tr('cli.services'))
    p = add('rename', tr('cli.rename'))
    canvas_arg(p, True)
    p.add_argument('--name', required=True)
    p = add('remove', tr('cli.remove'))
    canvas_arg(p, True)
    p.add_argument('--yes', action='store_true')
    p = add('restore', tr('cli.restore'))
    canvas_arg(p, True)
    p.add_argument('--trash', default=None, help=tr('cli.trash'))
    p = add('install-list-agent', tr('cli.installAgent'))
    p.add_argument('--label', default=LAUNCH_LABEL)
    p.add_argument('--plist-dir', help=tr('cli.plistDir'))
    p.add_argument('--no-load', action='store_true', help=tr('cli.noLoad'))
    p.add_argument('--yes', action='store_true')
    p = add('uninstall-list-agent', tr('cli.uninstallAgent'))
    p.add_argument('--label', default=LAUNCH_LABEL)
    p.add_argument('--plist-dir')
    p.add_argument('--no-load', action='store_true')
    p.add_argument('--yes', action='store_true')
    p = add('lang', tr('cli.lang'))
    p.add_argument('value', nargs='?', choices=['zh', 'en', 'auto'], help=tr('cli.langValue'))
    p = add('ds', tr('cli.ds'))
    ds_sub = p.add_subparsers(dest='ds_command', required=True)
    ds_spec = ds_sub.add_parser('spec', parents=[common], help=tr('cli.dsSpec'))
    ds_spec.add_argument('--lang', choices=['zh', 'en'], help=tr('cli.langValue'))
    ds_validate = ds_sub.add_parser('validate', parents=[common], help=tr('cli.dsValidate'))
    ds_validate.add_argument('dir', type=Path, help=tr('cli.dsDir'))
    ds_push = ds_sub.add_parser('push', parents=[common], help=tr('cli.dsPush'))
    ds_push.add_argument('dir', type=Path, help=tr('cli.dsDir'))
    ds_summary = ds_sub.add_parser('summary', parents=[common], help=tr('cli.dsSummary'))
    p = add('init', tr('cli.init'))
    p.add_argument('--project-dir', type=Path, required=True)
    for name, help_text in (('comments', tr('cli.comments')), ('reply', tr('cli.reply')), ('snapshot', tr('cli.snapshot'))):
        p = add(name, help_text)
        canvas_arg(p)
        p.add_argument('--project-dir', type=Path)
        if name == 'comments':
            p.add_argument('--all', action='store_true', help=tr('cli.commentsAll'))
        if name == 'reply':
            p.add_argument('--comment-id')
            p.add_argument('--text')
            p.add_argument('--status', choices=STATES, default='changed')
    return root

def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return dispatch(args, parser)
    except CanvasError as error:
        fail(str(error), 3 if error.status == 409 else 1, status=error.status)

def dispatch_ds(args, runtime):
    action = args.ds_command
    if action == 'spec':
        lang = args.lang or current_lang()
        sys.stdout.write(ds_spec_markdown(lang))
        if not ds_spec_markdown(lang).endswith('\n'):
            sys.stdout.write('\n')
        return
    if action == 'summary':
        text = render_ds_summary_markdown(runtime)
        if text is None:
            fail(tr('s.dsMissing'), 1)
        sys.stdout.write(text)
        if not text.endswith('\n'):
            sys.stdout.write('\n')
        return
    source = args.dir.expanduser().resolve()
    files, errors = validate_design_system_dir(source)
    if action == 'validate':
        if errors:
            fail(tr('s.dsInvalid'), 1, errors=errors)
        return emit({'ok': True, 'dir': str(source), 'files': sorted(files)})
    if action == 'push':
        if errors:
            fail(tr('s.dsInvalid'), 1, errors=errors)
        ensure_runtime(runtime)
        with create_lock(runtime):
            result = install_design_system(runtime, files)
        return emit(result)
    fail(tr('s.dsInvalid'), 1)


def dispatch(args, parser):
    command = args.command
    if command == 'list-serve':
        return run_list_serve(args)
    if command == 'serve':
        return run_serve(args, parser)
    if command == 'install-list-agent':
        return run_install_list_agent(args)
    if command == 'uninstall-list-agent':
        return run_uninstall_list_agent(args)
    runtime = runtime_dir(args.runtime_dir)
    list_port = list_port_value(args.list_port)
    if command == 'lang':
        if args.value:
            save_lang(runtime, None if args.value == 'auto' else args.value)
        state = lang_state(runtime)
        state['effective'] = cli_lang()
        return emit(state)
    if command == 'ds':
        return dispatch_ds(args, runtime)
    if command == 'ensure-list':
        return emit(ensure_list(runtime, list_port, args.bind, args.restart_if_outdated))
    if command == 'new':
        return emit(new_canvas(runtime, args.name, args.project_path, args.source, args.created_by, args.bind, list_port,
                               getattr(args, 'design_system', None)))
    if command == 'lock':
        return emit(set_canvas_lock(runtime, args.canvas, True))
    if command == 'unlock':
        return emit(set_canvas_lock(runtime, args.canvas, False))
    if command == 'rename':
        return emit(rename_canvas(runtime, args.canvas, args.name))
    if command in ('list', 'services'):
        archived = command == 'list' and args.archived
        items = scan_archived(runtime) if archived else scan_canvases(runtime)
        payload = {'runtime': str(runtime), 'list_port': list_port, 'canvases': items}
        if archived:
            payload['archived'] = True
        return emit(payload)
    if command == 'remove':
        if not args.yes:
            parser.error(tr('s.removeNeedsYes'))
        return emit(remove_canvas(runtime, args.canvas))
    if command == 'restore':
        return emit(restore_canvas(runtime, args.canvas, args.trash))
    if command == 'init':
        root = args.project_dir.expanduser().resolve()
        if (root / 'project.json').exists():
            parser.error(tr('s.projectExists'))
        shutil.copytree(BUNDLE / 'examples' / current_lang(), root, dirs_exist_ok=True)
        config, _ = manifest(root)
        return print(json.dumps({'project_dir': str(root), 'project_id': config['id']}, ensure_ascii=False))
    root = resolve_root(args, parser)
    config, _ = manifest(root)
    if command == 'comments':
        print(json.dumps(comments_report(root, config, args.all), ensure_ascii=False, indent=2))
    elif command == 'reply':
        if not args.comment_id or not args.text:
            parser.error(tr('s.replyNeeds'))
        try:
            comment = reply_to_comment(root, args.comment_id, args.text, args.status)
        except CanvasError as error:
            parser.error(str(error))
        print(json.dumps(comment, ensure_ascii=False))
    elif command == 'snapshot':
        try:
            result = create_canvas_snapshot(root)
        except CanvasError as error:
            parser.error(str(error))
        print(json.dumps({'snapshot': result['snapshot']}, ensure_ascii=False))

if __name__ == '__main__':
    main()
