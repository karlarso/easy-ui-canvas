#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Design-system mirror: schema, token-CSS parity, CDN rejection, atomic replace,
HTTP showcase/spec/auth, and CLI ds validate / push / spec.
Run: python3 tests/test_design_system.py"""
import http.client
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
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = str(ROOT / 'scripts' / 'canvas.py')
UIC = str(ROOT / 'scripts' / 'uic.py')
SAMPLE = ROOT / 'examples' / 'design-system-sample'
sys.path.insert(0, str(ROOT / 'scripts'))
sys.path.insert(0, str(ROOT / 'tests'))
import canvas as canvas_mod  # noqa: E402
import uic as uic_mod  # noqa: E402
import test_server  # noqa: E402

TOKEN = 'design-system-token'


def request(url, method='GET', body=None, headers=None, raw=False):
    payload = body
    hdrs = dict(headers or {})
    if isinstance(body, (dict, list)):
        payload = json.dumps(body).encode('utf-8')
        hdrs.setdefault('Content-Type', 'application/json')
    elif isinstance(body, str):
        payload = body.encode('utf-8')
    req = urllib.request.Request(url, data=payload, method=method, headers=hdrs)
    try:
        with urllib.request.urlopen(req, timeout=15) as response:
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


def copy_sample(dest):
    dest = Path(dest)
    if dest.exists():
        shutil.rmtree(dest)
    shutil.copytree(SAMPLE, dest)
    return dest


def sample_files():
    files, errors = canvas_mod.read_design_system_dir(SAMPLE)
    if errors:
        raise AssertionError(errors)
    return files


def payload_from_dir(path):
    files, errors = canvas_mod.read_design_system_dir(path)
    if errors:
        raise AssertionError(errors)
    payload = {
        'design-system.json': json.loads(files['design-system.json']),
        'tokens.css': files['tokens.css'],
        'components.css': files['components.css'],
    }
    if 'components.js' in files:
        payload['components.js'] = files['components.js']
    return payload


class ListFixture:
    def start(self, extra_env):
        self.tmp = tempfile.mkdtemp(prefix='uic-ds-')
        self.port = test_server.free_block(2)
        self.env = dict(os.environ, UI_CANVAS_RUNTIME=self.tmp, UI_CANVAS_LIST_PORT=str(self.port),
                        UI_CANVAS_LANG='en', LC_ALL='C', LANG='C',
                        UI_CANVAS_DISABLE_UPDATE_CHECK='1',
                        UI_CANVAS_ENV_FILE=str(Path(self.tmp) / 'missing.env'))
        self.env.pop('UI_CANVAS_BIND', None)
        self.env.pop('UI_CANVAS_TOKEN', None)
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

    def bearer(self, token=TOKEN):
        return {'Authorization': 'Bearer ' + token}


class SampleAndSchemaTest(unittest.TestCase):
    def test_typography_specimen_is_bilingual(self):
        source = (ROOT / 'assets' / 'ds.js').read_text(encoding='utf-8')
        self.assertIn('The quick brown fox jumps over the lazy dog 0123456789', source)
        self.assertIn('Good typography balances Chinese and English rhythm', source)
        self.assertIn('ds-type-sentence', source)
        self.assertIn('ds-type-paragraph', source)
        css = (ROOT / 'assets' / 'ds.css').read_text(encoding='utf-8')
        self.assertIn('.ds-type-sentence', css)
        self.assertIn('color:var(--euc-ds-fg)', css.replace(' ', ''))

    def test_sample_passes_both_validators(self):
        files, errors = canvas_mod.validate_design_system_dir(SAMPLE)
        self.assertEqual(errors, [])
        self.assertIn('components.js', files)
        u_files, u_errors = uic_mod.validate_design_system_dir(SAMPLE)
        self.assertEqual(u_errors, [])
        self.assertEqual(sorted(u_files), sorted(files))

    def test_schema_rejects_bad_fields(self):
        files = sample_files()
        manifest = json.loads(files['design-system.json'])
        manifest['schema_version'] = 2
        files['design-system.json'] = json.dumps(manifest)
        errors = canvas_mod.validate_design_system_files(files)
        self.assertTrue(any('schema_version' in item for item in errors), errors)

        files = sample_files()
        manifest = json.loads(files['design-system.json'])
        manifest['themes'] = ['dark']
        files['design-system.json'] = json.dumps(manifest)
        errors = canvas_mod.validate_design_system_files(files)
        self.assertTrue(any('light' in item for item in errors), errors)

        files = sample_files()
        manifest = json.loads(files['design-system.json'])
        manifest['tokens'][0]['name'] = 'color-bg'
        files['design-system.json'] = json.dumps(manifest)
        errors = canvas_mod.validate_design_system_files(files)
        self.assertTrue(any('must start with --' in item for item in errors), errors)

        files = sample_files()
        manifest = json.loads(files['design-system.json'])
        manifest['tokens'][1]['name'] = manifest['tokens'][0]['name']
        files['design-system.json'] = json.dumps(manifest)
        errors = canvas_mod.validate_design_system_files(files)
        self.assertTrue(any('duplicate token name' in item for item in errors), errors)

        files = sample_files()
        manifest = json.loads(files['design-system.json'])
        manifest['components'][0]['id'] = 'Button'
        files['design-system.json'] = json.dumps(manifest)
        errors = canvas_mod.validate_design_system_files(files)
        self.assertTrue(any('^[a-z0-9-]+$' in item for item in errors), errors)

        files = sample_files()
        manifest = json.loads(files['design-system.json'])
        manifest['components'][0]['states'] = []
        files['design-system.json'] = json.dumps(manifest)
        errors = canvas_mod.validate_design_system_files(files)
        self.assertTrue(any('states must be a non-empty list' in item for item in errors), errors)

        files = sample_files()
        manifest = json.loads(files['design-system.json'])
        manifest['tokens'][0]['category'] = 'motion'
        files['design-system.json'] = json.dumps(manifest)
        errors = canvas_mod.validate_design_system_files(files)
        self.assertTrue(any('category' in item for item in errors), errors)

    def test_token_css_parity_light_and_dark(self):
        files = sample_files()
        files['tokens.css'] = files['tokens.css'].replace('--color-accent:', '--color-accent-x:')
        errors = canvas_mod.validate_design_system_files(files)
        self.assertTrue(any('--color-accent' in item for item in errors), errors)

        files = sample_files()
        files['tokens.css'] = files['tokens.css'].replace('[data-theme="dark"]', '[data-theme="night"]')
        errors = canvas_mod.validate_design_system_files(files)
        self.assertTrue(any('[data-theme="dark"]' in item for item in errors), errors)

        files = sample_files()
        dark = files['tokens.css'].split('[data-theme="dark"]', 1)[1]
        files['tokens.css'] = files['tokens.css'].replace(dark, dark.replace('--color-bg:', '--color-bg-x:'))
        errors = canvas_mod.validate_design_system_files(files)
        self.assertTrue(any('dark_value' in item and '--color-bg' in item for item in errors), errors)

    def test_cdn_urls_are_rejected(self):
        files = sample_files()
        files['tokens.css'] += '\n@import url("https://cdn.example/x.css");\n'
        errors = canvas_mod.validate_design_system_files(files)
        self.assertTrue(any('tokens.css' in item and 'http' in item for item in errors), errors)

        files = sample_files()
        files['components.css'] += '\n.x{background:url(http://cdn.example/a.png)}\n'
        errors = canvas_mod.validate_design_system_files(files)
        self.assertTrue(any('components.css' in item for item in errors), errors)

        files = sample_files()
        files['components.js'] = 'var s=document.createElement("script");\n'
        manifest = json.loads(files['design-system.json'])
        manifest['components'][0]['states'][0]['html'] = '<script src="https://cdn.example/x.js"></script>'
        files['design-system.json'] = json.dumps(manifest)
        errors = canvas_mod.validate_design_system_files(files)
        self.assertTrue(any('html' in item for item in errors), errors)

        files = sample_files()
        manifest = json.loads(files['design-system.json'])
        manifest['components'][0]['states'][0]['html'] = '<link rel="stylesheet" href="https://cdn.example/x.css">'
        files['design-system.json'] = json.dumps(manifest)
        errors = canvas_mod.validate_design_system_files(files)
        self.assertTrue(any('html' in item for item in errors), errors)


COLLIDING_VARS = (
    '--muted', '--secondary', '--accent', '--card', '--popover', '--border',
    '--fg', '--bg', '--primary', '--surface', '--background', '--color-muted',
    '--color-border', '--color-fg',
)


def colliding_var_uses(text):
    hits = []
    for name in COLLIDING_VARS:
        needle = 'var(' + name
        if needle in text:
            hits.append(needle)
    return hits


class InstallAndHttpTest(unittest.TestCase):
    def assert_showcase_css_is_namespaced(self, base, light_preview):
        status, shell = request(base + '/tool/ds.css')
        self.assertEqual(status, 200)
        self.assertEqual(colliding_var_uses(shell), [], shell)
        self.assertIn('--euc-ds-muted:', shell)
        self.assertIn('--euc-ds-fg:', shell)
        disk = (ROOT / 'assets' / 'ds.css').read_text(encoding='utf-8')
        self.assertEqual(colliding_var_uses(disk), [], disk)
        self.assertNotIn('var(--muted', light_preview)
        self.assertNotIn('var(--color-muted', light_preview)
        self.assertNotIn('var(--border', light_preview)
        self.assertNotIn('var(--color-border', light_preview)
        self.assertIn('--euc-sim-title:#0f172a', light_preview)
        self.assertIn('--euc-sim-label:#475569', light_preview)
        self.assertIn('--euc-sim-divider:rgba(15,23,42,.12)', light_preview)
        status, dark_preview = request(base + '/ds/preview/button?theme=dark')
        self.assertEqual(status, 200)
        self.assertIn('--euc-sim-title:#f8fafc', dark_preview)
        self.assertIn('--euc-sim-label:#94a3b8', dark_preview)
        self.assertIn('--euc-sim-divider:rgba(248,250,252,.16)', dark_preview)
        self.assertEqual(colliding_var_uses(dark_preview.replace('var(--background', '').replace('var(--color-background', '').replace('var(--color-bg', '')), [])

    def test_empty_showcase_spec_and_missing_files(self):
        fixture = ListFixture().start({})
        self.addCleanup(fixture.stop)
        parsed = urlparse(fixture.base)
        conn = http.client.HTTPConnection(parsed.hostname, parsed.port, timeout=10)
        conn.request('GET', '/ds')
        redirected = conn.getresponse()
        self.assertEqual(redirected.status, 302)
        self.assertEqual(redirected.getheader('Location'), '/ds/')
        redirected.read()
        conn.close()
        status, html = request(fixture.base + '/ds/')
        self.assertEqual(status, 200)
        self.assertIn('Design System', html)
        self.assertIn('href="/"', html)
        self.assertIn('/ds/spec.md', html)
        self.assertIn('uic ds push', html)
        status, spec = request(fixture.base + '/ds/spec.md?lang=en')
        self.assertEqual(status, 200)
        self.assertIn('schema_version', spec)
        self.assertIn('[data-theme="dark"]', spec)
        self.assertIn('uic ds push', spec)
        status, zh = request(fixture.base + '/ds/spec.md?lang=zh')
        self.assertEqual(status, 200)
        self.assertIn('schema_version', zh)
        self.assertIn('themes', zh)
        self.assertNotEqual(zh, spec)
        for path in ('/ds/design-system.json', '/ds/tokens.css', '/ds/components.css', '/ds/components.js'):
            status, _body = request(fixture.base + path)
            self.assertEqual(status, 404, path)
        status, listing = request(fixture.base + '/')
        self.assertEqual(status, 200)
        self.assertIn('href="/ds/"', listing)
        self.assertIn('Design System', listing)

    def test_put_auth_validation_install_and_atomic_replace(self):
        fixture = ListFixture().start({'UI_CANVAS_TOKEN': TOKEN})
        self.addCleanup(fixture.stop)
        payload = payload_from_dir(SAMPLE)

        status, body = request(fixture.base + '/api/design-system', 'PUT', payload)
        self.assertEqual(status, 401, body)

        bare = ListFixture().start({})
        self.addCleanup(bare.stop)
        status, body = request(bare.base + '/api/design-system', 'PUT', payload, {'Authorization': 'Bearer ' + TOKEN})
        self.assertEqual(status, 403, body)

        status, body = request(fixture.base + '/api/design-system', 'PUT', payload,
                               {'Authorization': 'Bearer ' + TOKEN, 'Origin': 'http://evil.example'})
        self.assertEqual(status, 403, body)

        bad = dict(payload)
        bad['tokens.css'] = payload['tokens.css'] + '\n@import url("https://cdn.example/x.css");\n'
        status, body = request(fixture.base + '/api/design-system', 'PUT', bad, fixture.bearer())
        self.assertEqual(status, 400, body)
        self.assertIn('errors', body)
        self.assertTrue(body['errors'])
        self.assertFalse((Path(fixture.tmp) / 'design-system').exists())

        omitted = dict(payload)
        manifest = dict(omitted['design-system.json'])
        manifest.pop('updated_at', None)
        omitted['design-system.json'] = manifest
        status, body = request(fixture.base + '/api/design-system', 'PUT', omitted, fixture.bearer())
        self.assertEqual(status, 200, body)
        self.assertTrue(body.get('updated_at'))
        installed = Path(fixture.tmp) / 'design-system'
        self.assertTrue((installed / 'design-system.json').is_file())
        stored = json.loads((installed / 'design-system.json').read_text(encoding='utf-8'))
        self.assertEqual(stored['name'], 'Harbor')
        self.assertTrue(stored.get('updated_at'))

        status, html = request(fixture.base + '/ds/')
        self.assertEqual(status, 200)
        self.assertIn('/tool/ds.js', html)
        self.assertIn('id="ds-token-groups"', html)
        status, live = request(fixture.base + '/ds/design-system.json')
        self.assertEqual(status, 200)
        self.assertEqual(live['name'], 'Harbor')
        status, css = request(fixture.base + '/ds/tokens.css')
        self.assertEqual(status, 200)
        self.assertIn('--color-accent', css)
        status, preview = request(fixture.base + '/ds/preview/button/0?theme=dark')
        self.assertEqual(status, 200)
        self.assertIn('data-theme="dark"', preview)
        self.assertIn('/ds/tokens.css', preview)
        self.assertIn('btn-primary', preview)
        status, board = request(fixture.base + '/ds/preview/button?theme=light')
        self.assertEqual(status, 200)
        self.assertIn('sim-states', board)
        self.assertIn('btn-primary', board)
        self.assertIn('btn-secondary', board)
        self.assert_showcase_css_is_namespaced(fixture.base, board)

        before = (installed / 'tokens.css').read_text(encoding='utf-8')
        status, body = request(fixture.base + '/api/design-system', 'PUT', bad, fixture.bearer())
        self.assertEqual(status, 400, body)
        self.assertEqual((installed / 'tokens.css').read_text(encoding='utf-8'), before)
        self.assertEqual(json.loads((installed / 'design-system.json').read_text(encoding='utf-8'))['name'], 'Harbor')


class CliTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix='uic-ds-cli-'))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.runtime = self.tmp / 'runtime'
        self.runtime.mkdir()
        self.env = dict(os.environ, UI_CANVAS_RUNTIME=str(self.runtime), UI_CANVAS_LANG='en',
                        LC_ALL='C', LANG='C', UI_CANVAS_DISABLE_UPDATE_CHECK='1')
        self.env.pop('UI_CANVAS_TOKEN', None)

    def canvas(self, *args):
        return subprocess.run([sys.executable, SCRIPT] + list(args), env=self.env,
                              capture_output=True, text=True, timeout=30)

    def uic(self, *args, extra=None):
        env = dict(self.env)
        if extra:
            env.update(extra)
        return subprocess.run([sys.executable, UIC] + list(args), env=env,
                              capture_output=True, timeout=30)

    def test_canvas_validate_push_spec(self):
        spec = self.canvas('ds', 'spec', '--lang', 'en')
        self.assertEqual(spec.returncode, 0, spec.stderr)
        self.assertIn('schema_version', spec.stdout)
        ok = self.canvas('ds', 'validate', str(SAMPLE))
        self.assertEqual(ok.returncode, 0, ok.stderr)
        self.assertTrue(json.loads(ok.stdout)['ok'])
        bad = copy_sample(self.tmp / 'bad')
        (bad / 'tokens.css').write_text(':root{}\n', encoding='utf-8')
        failed = self.canvas('ds', 'validate', str(bad))
        self.assertNotEqual(failed.returncode, 0)
        pushed = self.canvas('ds', 'push', str(SAMPLE))
        self.assertEqual(pushed.returncode, 0, pushed.stderr)
        self.assertTrue((self.runtime / 'design-system' / 'design-system.json').is_file())
        broken = self.canvas('ds', 'push', str(bad))
        self.assertNotEqual(broken.returncode, 0)
        stored = json.loads((self.runtime / 'design-system' / 'design-system.json').read_text(encoding='utf-8'))
        self.assertEqual(stored['name'], 'Harbor')

    def test_uic_validate_spec_push(self):
        ok = self.uic('ds', 'validate', str(SAMPLE))
        self.assertEqual(ok.returncode, 0, ok.stderr.decode())
        fixture = ListFixture().start({'UI_CANVAS_TOKEN': TOKEN})
        self.addCleanup(fixture.stop)
        spec = self.uic('ds', 'spec', '--server', fixture.base, '--lang', 'en')
        self.assertEqual(spec.returncode, 0, spec.stderr.decode())
        self.assertIn(b'schema_version', spec.stdout)
        pushed = self.uic('ds', 'push', str(SAMPLE), '--server', fixture.base, '--token', TOKEN)
        self.assertEqual(pushed.returncode, 0, pushed.stderr.decode())
        status, live = request(fixture.base + '/ds/design-system.json')
        self.assertEqual(status, 200)
        self.assertEqual(live['name'], 'Harbor')
        status, html = request(fixture.base + '/ds/')
        self.assertEqual(status, 200)
        self.assertIn('ds-token-groups', html)


if __name__ == '__main__':
    unittest.main(verbosity=2)
