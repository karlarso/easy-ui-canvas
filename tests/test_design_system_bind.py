#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Phase 2 design-system binding: new defaults, host injection, theme sync hooks,
snapshot freeze, offline export, and /ds/summary.md.
Run: python3 tests/test_design_system_bind.py"""
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = str(ROOT / 'scripts' / 'canvas.py')
UIC = str(ROOT / 'scripts' / 'uic.py')
SAMPLE = ROOT / 'examples' / 'design-system-sample'
sys.path.insert(0, str(ROOT / 'scripts'))
sys.path.insert(0, str(ROOT / 'tests'))
import canvas as canvas_mod  # noqa: E402
import test_server  # noqa: E402

_EXPORT_SPEC = importlib.util.spec_from_file_location('ui_export', ROOT / 'scripts' / 'export_ui.py')
export_ui = importlib.util.module_from_spec(_EXPORT_SPEC)
_EXPORT_SPEC.loader.exec_module(export_ui)

TOKEN = 'design-system-bind-token'


def request(url, method='GET', body=None, headers=None, raw=False):
    payload = body
    hdrs = dict(headers or {})
    if isinstance(body, (dict, list)):
        payload = json.dumps(body).encode('utf-8')
        hdrs.setdefault('Content-Type', 'application/json')
    req = urllib.request.Request(url, data=payload, method=method, headers=hdrs)
    try:
        with urllib.request.urlopen(req, timeout=20) as response:
            data = response.read()
            if raw:
                return response.status, data, dict(response.headers)
            text = data.decode('utf-8', 'replace')
            try:
                return response.status, json.loads(text)
            except ValueError:
                return response.status, text
    except urllib.error.HTTPError as error:
        data = error.read()
        if raw:
            return error.code, data, dict(error.headers)
        text = data.decode('utf-8', 'replace')
        try:
            return error.code, json.loads(text)
        except ValueError:
            return error.code, text


class ListFixture:
    def start(self, extra_env=None):
        self.tmp = tempfile.mkdtemp(prefix='uic-ds-bind-')
        self.port = test_server.free_block(2)
        self.env = dict(os.environ, UI_CANVAS_RUNTIME=self.tmp, UI_CANVAS_LIST_PORT=str(self.port),
                        UI_CANVAS_LANG='en', LC_ALL='C', LANG='C',
                        UI_CANVAS_DISABLE_UPDATE_CHECK='1',
                        UI_CANVAS_ENV_FILE=str(Path(self.tmp) / 'missing.env'))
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
            health = json.loads(urllib.request.urlopen(self.base + '/healthz', timeout=10).read().decode())
            os.kill(health['pid'], 15)
        except Exception:
            pass
        shutil.rmtree(self.tmp, ignore_errors=True)

    def canvas(self, *args):
        return subprocess.run([sys.executable, SCRIPT] + list(args), env=self.env,
                              capture_output=True, text=True, timeout=40)

    def install_mirror(self):
        pushed = self.canvas('ds', 'push', str(SAMPLE))
        if pushed.returncode != 0:
            raise RuntimeError(pushed.stdout + pushed.stderr)


class ScopeAndSummaryTest(unittest.TestCase):
    def test_phone_scope_keeps_host_selectors_out(self):
        css = (SAMPLE / 'tokens.css').read_text(encoding='utf-8') + '\n' + (SAMPLE / 'components.css').read_text(encoding='utf-8')
        scoped = canvas_mod.scope_ds_css_for_phone(css)
        self.assertNotIn(':root', scoped)
        self.assertNotIn('html, body', scoped)
        self.assertIn('.phone[data-theme="dark"]', scoped)
        self.assertIn('.phone .btn', scoped)
        self.assertIn('.phone{', scoped.replace(' ', ''))

    def test_summary_lists_tokens_and_usage_rules(self):
        runtime = Path(tempfile.mkdtemp(prefix='uic-ds-sum-'))
        self.addCleanup(shutil.rmtree, runtime, True)
        files, errors = canvas_mod.read_design_system_dir(SAMPLE)
        self.assertEqual(errors, [])
        canvas_mod.install_design_system(runtime, files)
        text = canvas_mod.render_ds_summary_markdown(runtime)
        self.assertIn('# Harbor', text)
        self.assertIn('`--color-accent`', text)
        self.assertIn('btn-primary', text)
        self.assertIn('design_system', text)
        self.assertIn('data-theme="dark"', text)
        self.assertIsNone(canvas_mod.render_ds_summary_markdown(runtime / 'missing'))


class BindHttpTest(unittest.TestCase):
    def test_new_defaults_and_opt_out(self):
        bare = ListFixture().start()
        self.addCleanup(bare.stop)
        created = bare.canvas('new', '--name', 'Plain')
        self.assertEqual(created.returncode, 0, created.stderr)
        cid = json.loads(created.stdout)['id']
        project = json.loads((Path(bare.tmp) / 'canvases' / cid / 'project.json').read_text(encoding='utf-8'))
        self.assertNotEqual(project.get('design_system'), True)

        bound = ListFixture().start()
        self.addCleanup(bound.stop)
        bound.install_mirror()
        created = bound.canvas('new', '--name', 'Bound')
        self.assertEqual(created.returncode, 0, created.stderr)
        cid = json.loads(created.stdout)['id']
        project = json.loads((Path(bound.tmp) / 'canvases' / cid / 'project.json').read_text(encoding='utf-8'))
        self.assertIs(project.get('design_system'), True)

        opted = bound.canvas('new', '--name', 'OptOut', '--no-design-system')
        self.assertEqual(opted.returncode, 0, opted.stderr)
        cid = json.loads(opted.stdout)['id']
        project = json.loads((Path(bound.tmp) / 'canvases' / cid / 'project.json').read_text(encoding='utf-8'))
        self.assertIs(project.get('design_system'), False)

        forced = bare.canvas('new', '--name', 'Forced', '--design-system')
        self.assertEqual(forced.returncode, 0, forced.stderr)
        cid = json.loads(forced.stdout)['id']
        project = json.loads((Path(bare.tmp) / 'canvases' / cid / 'project.json').read_text(encoding='utf-8'))
        self.assertIs(project.get('design_system'), True)

    def test_host_pages_inject_live_assets_and_skip_unbound(self):
        fixture = ListFixture().start()
        self.addCleanup(fixture.stop)
        fixture.install_mirror()
        created = fixture.canvas('new', '--name', 'Inject')
        cid = json.loads(created.stdout)['id']
        canvas = fixture.base + '/c/%s/' % cid
        status, html = request(canvas)
        self.assertEqual(status, 200)
        self.assertIn('/ds/tokens.css', html)
        self.assertIn('/ds/components.css', html)
        self.assertIn('/ds/components.js', html)
        status, mobile = request(canvas + 'm/')
        self.assertEqual(status, 200)
        self.assertIn('/ds/tokens.css', mobile)
        self.assertIn('/ds/components.css', mobile)
        self.assertIn('id="m-theme"', mobile)
        status, scoped = request(fixture.base + '/ds/tokens.css?scope=phone')
        self.assertEqual(status, 200)
        self.assertIn('.phone', scoped)
        self.assertNotIn(':root', scoped)
        status, raw = request(fixture.base + '/ds/tokens.css')
        self.assertEqual(status, 200)
        self.assertIn(':root', raw)

        plain = fixture.canvas('new', '--name', 'Plain', '--no-design-system')
        pid = json.loads(plain.stdout)['id']
        status, html = request(fixture.base + '/c/%s/' % pid)
        self.assertEqual(status, 200)
        self.assertNotIn('/ds/tokens.css', html)
        status, mobile = request(fixture.base + '/c/%s/m/' % pid)
        self.assertEqual(status, 200)
        self.assertNotIn('/ds/tokens.css', mobile)

    def test_theme_sync_hooks_are_in_canvas_js(self):
        source = (ROOT / 'assets' / 'canvas.js').read_text(encoding='utf-8')
        self.assertIn('function syncPhoneThemes()', source)
        self.assertIn("phone.setAttribute('data-theme',theme)", source)
        self.assertIn('syncPhoneThemes()', source)
        self.assertIn("setAttribute('data-theme',dsPhoneTheme())", source)

    def test_snapshot_freeze_is_immune_to_live_token_changes(self):
        fixture = ListFixture().start()
        self.addCleanup(fixture.stop)
        fixture.install_mirror()
        created = fixture.canvas('new', '--name', 'Snap')
        cid = json.loads(created.stdout)['id']
        snap = fixture.canvas('snapshot', '--canvas', cid)
        self.assertEqual(snap.returncode, 0, snap.stderr)
        rev = json.loads((Path(fixture.tmp) / 'canvases' / cid / 'project.json').read_text(encoding='utf-8'))['revision']
        frozen = Path(fixture.tmp) / 'canvases' / cid / 'snapshots' / rev / '_ds' / 'tokens.css'
        self.assertTrue(frozen.is_file())
        before = frozen.read_text(encoding='utf-8')
        live = Path(fixture.tmp) / 'design-system' / 'tokens.css'
        live.write_text(before.replace('#1f6feb', '#ff00aa'), encoding='utf-8')
        status, frozen_http = request(fixture.base + '/c/%s/api/snapshots/%s/_ds/tokens.css' % (cid, rev))
        self.assertEqual(status, 200)
        self.assertIn('#1f6feb', frozen_http)
        self.assertNotIn('#ff00aa', frozen_http)
        status, live_http = request(fixture.base + '/ds/tokens.css')
        self.assertEqual(status, 200)
        self.assertIn('#ff00aa', live_http)
        status, hist = request(fixture.base + '/c/%s/?rev=%s' % (cid, rev))
        self.assertEqual(status, 200)
        self.assertIn('/api/snapshots/%s/_ds/tokens.css' % rev, hist)
        self.assertNotIn('href="/ds/tokens.css', hist)
        status, mobile = request(fixture.base + '/c/%s/m/?rev=%s' % (cid, rev))
        self.assertEqual(status, 200)
        self.assertIn('/api/snapshots/%s/_ds/tokens.css' % rev, mobile)

    def test_summary_http_and_cli(self):
        empty = ListFixture().start()
        self.addCleanup(empty.stop)
        status, _body = request(empty.base + '/ds/summary.md')
        self.assertEqual(status, 404)
        missing = empty.canvas('ds', 'summary')
        self.assertNotEqual(missing.returncode, 0)

        fixture = ListFixture().start()
        self.addCleanup(fixture.stop)
        fixture.install_mirror()
        status, text = request(fixture.base + '/ds/summary.md')
        self.assertEqual(status, 200)
        self.assertIn('Harbor', text)
        self.assertIn('--color-bg', text)
        self.assertIn('Do not repeat', text)
        printed = fixture.canvas('ds', 'summary')
        self.assertEqual(printed.returncode, 0, printed.stderr)
        self.assertIn('Harbor', printed.stdout)
        remote = subprocess.run([sys.executable, UIC, 'ds', 'summary', '--server', fixture.base],
                                capture_output=True, timeout=20)
        self.assertEqual(remote.returncode, 0, remote.stderr.decode())
        self.assertIn(b'Harbor', remote.stdout)

    def test_offline_export_bundles_relative_ds(self):
        tmp = Path(tempfile.mkdtemp(prefix='uic-ds-export-'))
        self.addCleanup(shutil.rmtree, tmp, True)
        runtime = tmp / 'runtime'
        project = runtime / 'canvases' / '1'
        (project / 'frames').mkdir(parents=True)
        (project / 'frames' / 'home.html').write_text(
            '<main><button class="btn btn-primary" type="button">Save</button></main>', encoding='utf-8')
        (project / 'project.json').write_text(json.dumps({
            'id': 'export-ds', 'name': 'Export DS', 'revision': 'v1', 'design_system': True,
            'frames': [{'id': 'home', 'title': 'Home', 'width': 390, 'height': 844, 'path': 'frames/home.html'}],
        }), encoding='utf-8')
        files, errors = canvas_mod.read_design_system_dir(SAMPLE)
        self.assertEqual(errors, [])
        canvas_mod.install_design_system(runtime, files)
        stage = tmp / 'stage'
        stage.mkdir()
        source = export_ui.export_ds_source(project, ROOT)
        self.assertIsNotNone(source)
        copied = export_ui.copy_export_design_system(stage, source)
        self.assertIn('tokens.css', copied)
        self.assertIn('components.css', copied)
        scoped = (stage / '_ds' / 'tokens.css').read_text(encoding='utf-8')
        self.assertIn('.phone', scoped)
        self.assertNotIn(':root', scoped)
        index = export_ui.inject_export_ds('<html><head></head><body></body></html>', './', 'components.js' in copied)
        self.assertIn('./_ds/tokens.css', index)
        self.assertIn('./_ds/components.css', index)
        pages_html = export_ui.inject_export_ds(
            '<html><head><base href="../"></head><body><div class="phone"></div></body></html>', './', False)
        self.assertIn('./_ds/tokens.css', pages_html)
        mobile_stage = tmp / 'mobile'
        (mobile_stage / 'assets').mkdir(parents=True)
        shutil.copy(ROOT / 'assets' / 'canvas.css', mobile_stage / 'assets' / 'canvas.css')
        config = json.loads((project / 'project.json').read_text(encoding='utf-8'))
        export_ui.write_mobile_preview(mobile_stage, config, {'home': '<main></main>'}, ROOT,
                                       lambda key, **params: key, 'en', ds_js=True, bind_ds=True)
        mobile = (mobile_stage / 'm' / 'index.html').read_text(encoding='utf-8')
        self.assertIn('./_ds/tokens.css', mobile)
        self.assertIn('./_ds/components.css', mobile)

        snap = project / 'snapshots' / 'v1'
        snap.mkdir(parents=True)
        shutil.copytree(SAMPLE, snap / '_ds')
        frozen = export_ui.export_ds_source(snap, ROOT)
        self.assertEqual(frozen, snap / '_ds')


class RemoteCreateBindTest(unittest.TestCase):
    def test_remote_create_defaults_when_mirror_installed(self):
        fixture = ListFixture().start({'UI_CANVAS_TOKEN': TOKEN})
        self.addCleanup(fixture.stop)
        fixture.install_mirror()
        status, body = request(fixture.base + '/api/canvases', 'POST', {'name': 'Remote'},
                               {'Authorization': 'Bearer ' + TOKEN})
        self.assertEqual(status, 201, body)
        project = json.loads((Path(fixture.tmp) / 'canvases' / body['id'] / 'project.json').read_text(encoding='utf-8'))
        self.assertIs(project.get('design_system'), True)
        status, body = request(fixture.base + '/api/canvases', 'POST',
                               {'name': 'RemoteOff', 'design_system': False},
                               {'Authorization': 'Bearer ' + TOKEN})
        self.assertEqual(status, 201, body)
        project = json.loads((Path(fixture.tmp) / 'canvases' / body['id'] / 'project.json').read_text(encoding='utf-8'))
        self.assertIs(project.get('design_system'), False)


if __name__ == '__main__':
    unittest.main(verbosity=2)
