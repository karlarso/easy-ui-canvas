#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Shared euc-ui.css tokens, serving, list/canvas links, export bundling, and host isolation.
Run: python3 tests/test_euc_ui.py"""
import io
import json
import os
import re
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
import canvas as canvas_mod  # noqa: E402
import export_ui  # noqa: E402

CSS = (ROOT / 'assets' / 'euc-ui.css').read_text(encoding='utf-8')
CANVAS_CSS = (ROOT / 'assets' / 'canvas.css').read_text(encoding='utf-8')
LIST = (ROOT / 'assets' / 'list.html').read_text(encoding='utf-8')
CANVAS_HTML = (ROOT / 'assets' / 'canvas.html').read_text(encoding='utf-8')
MOBILE = (ROOT / 'assets' / 'mobile.html').read_text(encoding='utf-8')
AGENT = (ROOT / 'assets' / 'agent.html').read_text(encoding='utf-8')

TOKENS = {
    '--euc-bg': ('#f6f7f9', '#191d21'),
    '--euc-surface': ('#ffffff', '#21262b'),
    '--euc-surface2': ('#f0f2f4', '#272d32'),
    '--euc-hover': ('#f0f2f4', '#272d32'),
    '--euc-line': ('#e4e7eb', '#2e353b'),
    '--euc-line2': ('#d5d9de', '#3b444c'),
    '--euc-fg': ('#2c3a45', '#c9d1d8'),
    '--euc-muted': ('#56626c', '#b4bdc5'),
    '--euc-accent': ('#1385d8', '#4a96ce'),
    '--euc-accent-fg': ('#ffffff', '#0d1216'),
    '--euc-link': ('#0f72bd', '#6fb5e3'),
    '--euc-stage': ('#e7eaee', '#15191d'),
    '--euc-dot': ('#d1d6dc', '#2e353b'),
}


def block(css, selector):
    match = re.search(re.escape(selector) + r'\s*\{([^}]+)\}', css)
    return match.group(1) if match else ''


class EucUiTokenTest(unittest.TestCase):
    def test_light_and_dark_tokens(self):
        light, dark = block(CSS, ':root'), block(CSS, 'body.dark')
        self.assertTrue(light)
        self.assertTrue(dark)
        for name, (light_value, dark_value) in TOKENS.items():
            self.assertIn('%s: %s' % (name, light_value), light, name)
            self.assertIn('%s: %s' % (name, dark_value), dark, name)
        self.assertIn('--euc-green: #17894b', light)
        self.assertIn('--euc-amber: #b36b00', light)
        self.assertIn('--euc-red: #ce6355', light)
        self.assertIn('--euc-comment: #a25ad7', light)
        self.assertIn('--euc-toolbar-h: 48px', light)
        self.assertIn('--euc-control-h: 30px', light)
        self.assertIn('--euc-radius: 6px', light)
        self.assertNotIn('indigo', CSS.lower())
        self.assertNotIn('#4f46e5', CSS.lower())

    def test_host_primitives_are_scoped(self):
        compact = re.sub(r'\s+', '', CSS)
        self.assertNotRegex(compact, r'(^|})button\{')
        self.assertNotRegex(compact, r'(^|})svg\{')
        self.assertNotRegex(compact, r'(^|})input\{')
        self.assertIn('.euc-seg', CSS)
        self.assertIn('--euc-accent-fg', CSS)

    def test_pages_link_the_shared_stylesheet(self):
        self.assertIn('href="/tool/euc-ui.css"', LIST)
        self.assertIn('href="/tool/euc-ui.css"', CANVAS_HTML)
        self.assertIn('href="/tool/euc-ui.css"', MOBILE)
        self.assertIn('href="/tool/euc-ui.css"', AGENT)
        self.assertIn('m14.622 17.897-10.68-2.913', AGENT)
        self.assertLess(CANVAS_HTML.index('/tool/euc-ui.css'), CANVAS_HTML.index('/tool/canvas.css'))
        self.assertIn('--bg:var(--euc-bg', CANVAS_CSS)
        self.assertIn('--muted:var(--euc-muted', CANVAS_CSS)
        self.assertIn('--canvas-fg:#2c3a45', CANVAS_CSS)
        self.assertIn('--canvas-muted:#56626c', CANVAS_CSS)
        self.assertIn('body.dark{', CANVAS_CSS)
        self.assertIn('--euc-toolbar-h,48px', CANVAS_CSS)
        self.assertIn('euc-ui.css', canvas_mod.TOOL_ASSETS)
        self.assertIn('favicon.svg', canvas_mod.TOOL_ASSETS)

    def test_product_icon_is_lucide_paintbrush(self):
        icon = (ROOT / 'assets' / 'favicon.svg').read_text(encoding='utf-8')
        for needle in (
            'm14.622 17.897-10.68-2.913',
            'M18.376 2.622a1 1 0 1 1 3.002 3.002L17.36 9.643a.5.5 0 0 0 0 .707l.944.944a2.41 2.41 0 0 1 0 3.408l-.944.944a.5.5 0 0 1-.707 0L8.354 7.348a.5.5 0 0 1 0-.707l.944-.944a2.41 2.41 0 0 1 3.408 0l.944.944a.5.5 0 0 0 .707 0z',
            'M9 8c-1.804 2.71-3.97 3.46-6.583 3.948a.507.507 0 0 0-.302.819l7.32 8.883a1 1 0 0 0 1.185.204C12.735 20.405 16 16.792 16 15',
            '#1385d8',
        ):
            self.assertIn(needle, icon)
        self.assertNotIn('Ⅱ', CANVAS_HTML)
        self.assertIn('m14.622 17.897-10.68-2.913', CANVAS_HTML)
        self.assertIn('m14.622 17.897-10.68-2.913', LIST)
        self.assertIn('m14.622 17.897-10.68-2.913', AGENT)
        self.assertIn('data:image/svg+xml', LIST)
        self.assertIn('data:image/svg+xml', AGENT)
        self.assertIn('data:image/svg+xml', CANVAS_HTML)
        self.assertNotIn('href="data:,"', LIST)
        self.assertNotIn('href="data:,"', CANVAS_HTML)

    def test_export_rewrites_and_bundles_euc_ui(self):
        html = export_ui.canvas_shell_html(
            ROOT,
            {'id': 'demo', 'name': 'Demo', 'revision': 'r1', 'frames': []},
            {},
            None,
            'en',
        )
        self.assertIn('href="assets/euc-ui.css"', html)
        self.assertIn('href="assets/canvas.css"', html)
        self.assertNotIn('/tool/', html)


class EucUiServeAndExportTest(unittest.TestCase):
    def test_list_and_canvas_serve_euc_ui_css(self):
        sys.path.insert(0, str(ROOT / 'tests'))
        from test_server import ServerTest, http_bytes  # noqa: E402

        class Probe(ServerTest):
            def runTest(self):
                pass

        Probe.setUpClass()
        try:
            status, body = http_bytes(Probe.list_url + '/tool/euc-ui.css')
            self.assertEqual(status, 200)
            self.assertIn(b'--euc-accent', body)
            canvas_status, canvas_body = http_bytes(Probe.canvas_url + '/tool/euc-ui.css')
            self.assertEqual(canvas_status, 200)
            self.assertIn(b'--euc-bg', canvas_body)
            page_status, page = http_bytes(Probe.canvas_url + '/')
            self.assertEqual(page_status, 200)
            self.assertIn(b'/tool/euc-ui.css', page)
            list_status, listing = http_bytes(Probe.list_url + '/')
            self.assertEqual(list_status, 200)
            self.assertIn(b'/tool/euc-ui.css', listing)
        finally:
            Probe._shutdown()

    def test_export_zip_contains_euc_ui_css(self):
        tmp = Path(tempfile.mkdtemp(prefix='uic-euc-export-'))
        try:
            root = tmp / 'canvas'
            (root / 'frames').mkdir(parents=True)
            (root / 'project.json').write_text(json.dumps({
                'id': 'euc', 'name': 'Euc', 'revision': 'r1',
                'frames': [{'id': 'home', 'title': 'Home', 'width': 390, 'height': 600, 'path': 'frames/home.html'}],
            }), encoding='utf-8')
            (root / 'frames' / 'home.html').write_text('<main><p>Home</p></main>', encoding='utf-8')
            playwright_mod = Path('/tmp/pw-mod/node_modules/playwright')
            if playwright_mod.is_dir():
                os.environ['UI_CANVAS_PLAYWRIGHT_MODULE'] = str(playwright_mod)
            try:
                blob, _name, count = export_ui.build_export(root, ROOT, lang='en')
            except ValueError as error:
                if 'Node' in str(error) or 'Playwright' in str(error) or 'shot' in str(error).lower() or str(error).startswith('x.'):
                    self.skipTest(str(error))
                raise
            self.assertEqual(count, 1)
            archive = zipfile.ZipFile(io.BytesIO(blob))
            names = archive.namelist()
            self.assertIn('assets/euc-ui.css', names)
            self.assertIn(b'--euc-bg', archive.read('assets/euc-ui.css'))
            index = archive.read('index.html').decode('utf-8')
            self.assertIn('assets/euc-ui.css', index)
            self.assertNotIn('/tool/', index)
            mobile = archive.read('m/index.html').decode('utf-8')
            self.assertIn('assets/euc-ui.css', mobile)
            page = archive.read('pages/home.html').decode('utf-8')
            self.assertIn('assets/euc-ui.css', page)
        finally:
            import shutil
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == '__main__':
    unittest.main(verbosity=2)
