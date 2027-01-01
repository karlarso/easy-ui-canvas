#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Headless browser: host canvas.css must not restyle .phone or board-note descendants.
Checks tile, Flow, /m/, export index + pages, light and dark. Host chrome sizes stay put.
Needs playwright and Chromium/Chrome (env UIC_CHROME=/path/to/chrome); skips otherwise.
Run: python3 tests/browser_host_css_isolation.py"""
import json
import os
import shutil
import sys
import tempfile
import threading
import unittest
import zipfile
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.request import urlopen

sys.path.insert(0, str(Path(__file__).resolve().parent))
from lazy_helpers import show_all  # noqa: E402
from test_server import ServerTest, http_bytes  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]

try:
    from playwright.sync_api import sync_playwright
except ImportError:
    print('SKIP: playwright is not installed (optional)')
    sys.exit(0)

PROBE = '''<div class="probe">
<svg id="probe-svg" width="16" height="16" viewBox="0 0 16 16" data-ui-id="probe-svg" data-ui-label="Probe icon"><rect width="16" height="16" fill="#333"/></svg>
<button id="probe-btn" type="button" data-ui-id="probe-btn" data-ui-label="Probe button">Go</button>
<label id="probe-label" data-ui-id="probe-label" data-ui-label="Probe label">Name</label>
<textarea id="probe-ta" data-ui-id="probe-ta" data-ui-label="Probe textarea"></textarea>
<aside id="probe-aside" data-ui-id="probe-aside" data-ui-label="Probe aside">Side</aside>
<dialog id="probe-dialog" open data-ui-id="probe-dialog" data-ui-label="Probe dialog">Dlg</dialog>
</div>'''

NOTE = '''<div>
<svg id="note-svg" width="16" height="16" viewBox="0 0 16 16" data-ui-id="note-svg" data-ui-label="Note icon"><rect width="16" height="16" fill="#333"/></svg>
<button id="note-btn" type="button" data-ui-id="note-btn" data-ui-label="Note button">Note</button>
</div>'''

# Live canvas rewrites ids to <frame>--<data-ui-id>; export pages keep the original ids.
PROBE_SVG = '[data-ui-id="probe-svg"], #probe-svg'

MEASURE = '''(sel) => {
  const root = document.querySelector(sel);
  if (!root) return null;
  const svg = root.querySelector('[data-ui-id="probe-svg"], [data-ui-id="note-svg"], #probe-svg, #note-svg');
  const btn = root.querySelector('[data-ui-id="probe-btn"], [data-ui-id="note-btn"], #probe-btn, #note-btn');
  const label = root.querySelector('[data-ui-id="probe-label"], #probe-label');
  const ta = root.querySelector('[data-ui-id="probe-ta"], #probe-ta');
  const aside = root.querySelector('[data-ui-id="probe-aside"], #probe-aside');
  const dialog = root.querySelector('[data-ui-id="probe-dialog"], #probe-dialog');
  const box = (el) => {
    if (!el) return null;
    const cs = getComputedStyle(el);
    const r = el.getBoundingClientRect();
    return {
      width: cs.width, height: cs.height, boxW: r.width, boxH: r.height,
      padding: cs.padding, paddingTop: cs.paddingTop, paddingLeft: cs.paddingLeft,
      borderTopWidth: cs.borderTopWidth, borderTopStyle: cs.borderTopStyle,
      borderTopColor: cs.borderTopColor, borderRadius: cs.borderRadius,
      backgroundColor: cs.backgroundColor, display: cs.display,
      marginBottom: cs.marginBottom, fontSize: cs.fontSize,
      minHeight: cs.minHeight, position: cs.position, outline: cs.outlineStyle,
    };
  };
  return {svg: box(svg), btn: box(btn), label: box(label), ta: box(ta), aside: box(aside), dialog: box(dialog)};
}'''

HOST_BUTTON = '''() => {
  const btn = document.querySelector('#theme');
  const rename = document.querySelector('.brand-rename svg');
  const point = document.querySelector('#annotate-point svg');
  const action = document.querySelector('.frame-actions svg');
  const cs = (el) => el ? getComputedStyle(el) : null;
  const b = cs(btn), r = cs(rename), p = cs(point), a = cs(action);
  return {
    themeBorder: b && b.borderTopWidth,
    themePad: b && b.paddingTop,
    rename: r && [r.width, r.height],
    point: p && [p.width, p.height],
    action: a && [a.width, a.height],
  };
}'''


def assert_isolated(test, measured, where):
    test.assertIsNotNone(measured, where)
    svg = measured['svg']
    test.assertEqual(svg['width'], '16px', where + ' svg width')
    test.assertEqual(svg['height'], '16px', where + ' svg height')
    btn = measured['btn']
    test.assertNotEqual((btn['paddingTop'], btn['paddingLeft']), ('8px', '12px'), where + ' button padding')
    test.assertNotEqual(btn['borderRadius'], '9px', where + ' button radius')
    test.assertNotEqual(btn['backgroundColor'], 'rgb(255, 255, 255)', where + ' button background')
    if measured['label']:
        test.assertNotEqual(measured['label']['display'], 'block', where + ' label display')
        test.assertNotEqual(measured['label']['marginBottom'], '10px', where + ' label margin')
        test.assertNotEqual(measured['label']['fontSize'], '13px', where + ' label font')
    if measured['ta']:
        test.assertNotEqual(measured['ta']['minHeight'], '120px', where + ' textarea min-height')
        test.assertNotEqual(measured['ta']['paddingTop'], '12px', where + ' textarea padding')
        test.assertNotEqual(measured['ta']['borderRadius'], '10px', where + ' textarea radius')
    if measured['aside']:
        test.assertNotEqual(measured['aside']['position'], 'fixed', where + ' aside position')
    if measured['dialog']:
        test.assertNotEqual(measured['dialog']['borderRadius'], '20px', where + ' dialog radius')
        test.assertNotEqual(measured['dialog']['paddingTop'], '24px', where + ' dialog padding')


class HostCssIsolationBrowser(ServerTest):
    @classmethod
    def setUpClass(cls):
        playwright_mod = Path('/tmp/pw-mod/node_modules/playwright')
        if playwright_mod.is_dir():
            os.environ['UI_CANVAS_PLAYWRIGHT_MODULE'] = str(playwright_mod)
        super().setUpClass()
        cls.pw = sync_playwright().start()
        cls.addClassCleanup(cls.pw.stop)
        launch = {'args': ['--no-sandbox']}
        chrome = os.environ.get('UIC_CHROME') or '/usr/local/bin/google-chrome'
        if Path(chrome).exists():
            launch['executable_path'] = chrome
        try:
            cls.browser = cls.pw.chromium.launch(**launch)
        except Exception as error:
            raise unittest.SkipTest('no usable Chromium/Chrome (set UIC_CHROME): %s' % str(error).splitlines()[0])
        cls.addClassCleanup(cls.browser.close)
        created = json.loads(cls.cli('new', '--name', 'CSS isolation'))
        cls.iso_id = created['id']
        cls.iso_url = cls.list_url + '/c/' + cls.iso_id
        cdir = Path(cls.tmp) / 'canvases' / cls.iso_id
        project = json.loads((cdir / 'project.json').read_text())
        project['frames'] = [
            {'id': 'home', 'title': 'Home', 'width': 390, 'height': 844, 'path': 'frames/home.html'},
            {'id': 'detail', 'title': 'Detail', 'width': 390, 'height': 844, 'path': 'frames/detail.html'},
        ]
        project['notes'] = [{'id': 'n1', 'path': 'frames/note.html', 'x': 900, 'y': 40, 'width': 240}]
        project['flow_start'] = 'home'
        project.pop('groupColumns', None)
        (cdir / 'project.json').write_text(json.dumps(project), encoding='utf-8')
        shutil.rmtree(cdir / 'frames', ignore_errors=True)
        (cdir / 'frames').mkdir()
        (cdir / 'frames' / 'home.html').write_text(PROBE, encoding='utf-8')
        (cdir / 'frames' / 'detail.html').write_text('<p>Detail</p><button data-goto="home">Back</button>', encoding='utf-8')
        (cdir / 'frames' / 'note.html').write_text(NOTE, encoding='utf-8')
        example = json.loads(cls.cli('new', '--name', 'Example isolation', '--from', 'example-en'))
        cls.example_url = cls.list_url + '/c/' + example['id']

    def page(self, width=1280, height=800):
        context = self.browser.new_context(viewport={'width': width, 'height': height})
        page = context.new_page()
        page.errors = []
        page.on('pageerror', lambda error: page.errors.append(str(error)))
        page.on('console', lambda msg: page.errors.append(msg.text) if msg.type == 'error' and 'favicon.ico' not in str(msg.location) else None)
        return context, page

    def open_tile(self, url):
        context, page = self.page()
        page.goto(url + '/?load=all')
        page.wait_for_selector('.phone [data-ui-id="probe-svg"], .phone #probe-svg, .phone svg')
        show_all(page)
        return context, page

    def test_tile_flow_mobile_light_and_dark(self):
        context, page = self.open_tile(self.iso_url)
        page.wait_for_selector('.phone [data-ui-id="probe-svg"]')
        assert_isolated(self, page.evaluate(MEASURE, '.phone'), 'tile light')
        note = page.evaluate(MEASURE, '.board-note')
        self.assertEqual(note['svg']['width'], '16px')
        self.assertNotEqual(note['btn']['borderRadius'], '9px')
        host = page.evaluate(HOST_BUTTON)
        self.assertEqual(host['rename'], ['14px', '14px'])
        self.assertEqual(host['point'], ['15px', '15px'])
        self.assertEqual(host['action'], ['16px', '16px'])
        self.assertEqual(host['themeBorder'], '1px')
        page.click('#theme')
        page.wait_for_function('document.body.classList.contains("dark")')
        assert_isolated(self, page.evaluate(MEASURE, '.phone'), 'tile dark')
        page.click('#annotate')
        page.click('.phone [data-ui-id="probe-btn"]')
        page.wait_for_selector('.comment-selected')
        page.keyboard.press('Escape')
        page.click('#view-flow')
        page.wait_for_selector('body.flow-mode .phone [data-ui-id="probe-svg"]')
        assert_isolated(self, page.evaluate(MEASURE, '.phone'), 'flow dark')
        page.click('#theme')
        page.wait_for_function('!document.body.classList.contains("dark")')
        assert_isolated(self, page.evaluate(MEASURE, '.phone'), 'flow light')
        page.click('#open-comments')
        page.wait_for_selector('#comments:not([hidden])')
        self.assertEqual(page.evaluate('getComputedStyle(document.querySelector("#comments")).position'), 'fixed')
        page.click('#annotate')
        page.click('#open-comments')
        self.assertEqual(page.errors, [])
        context.close()

        context, page = self.page(390, 844)
        page.goto(self.iso_url + '/m/?start=home')
        page.wait_for_selector('.phone [data-ui-id="probe-svg"]')
        assert_isolated(self, page.evaluate(MEASURE, '.phone'), 'mobile light')
        page.evaluate('document.body.classList.add("dark")')
        assert_isolated(self, page.evaluate(MEASURE, '.phone'), 'mobile dark')
        self.assertEqual(page.errors, [])
        context.close()

    def test_example_icons_keep_scoped_sizes(self):
        context, page = self.open_tile(self.example_url)
        page.wait_for_selector('[data-frame-id="home"] .phone svg')
        size = page.evaluate('''() => {
          const svg = document.querySelector('[data-frame-id="home"] .tile svg');
          const cs = getComputedStyle(svg);
          const btn = document.querySelector('[data-frame-id="home"] .tile');
          const b = getComputedStyle(btn);
          return {w: cs.width, h: cs.height, radius: b.borderRadius, pad: b.paddingTop};
        }''')
        self.assertEqual(size['w'], '22px')
        self.assertEqual(size['h'], '22px')
        self.assertNotEqual(size['radius'], '9px')
        self.assertEqual(page.errors, [])
        context.close()

    def test_export_index_and_pages(self):
        status, blob = http_bytes(self.iso_url + '/api/export-ui')
        self.assertEqual(status, 200)
        stage = Path(tempfile.mkdtemp(prefix='uic-iso-export-'))
        self.addCleanup(shutil.rmtree, stage, True)
        zpath = stage / 'handoff.zip'
        zpath.write_bytes(blob)
        with zipfile.ZipFile(zpath) as zf:
            zf.extractall(stage / 'pkg')
        pkg = stage / 'pkg'

        class Quiet(SimpleHTTPRequestHandler):
            def __init__(self, *args, **kwargs):
                super().__init__(*args, directory=str(pkg), **kwargs)

            def log_message(self, *args):
                pass

        server = ThreadingHTTPServer(('127.0.0.1', 0), Quiet)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(server.shutdown)
        origin = 'http://127.0.0.1:%d' % server.server_address[1]
        urlopen(origin + '/pages/home.html').read()

        context, page = self.page()
        page.goto(origin + '/pages/home.html')
        page.wait_for_selector('.phone #probe-svg, .phone [data-ui-id="probe-svg"]')
        assert_isolated(self, page.evaluate(MEASURE, '.phone'), 'export page light')
        page.evaluate('document.body.classList.add("dark")')
        assert_isolated(self, page.evaluate(MEASURE, '.phone'), 'export page dark')
        page.goto(origin + '/index.html?load=all')
        page.wait_for_selector('.phone #probe-svg, .phone [data-ui-id="probe-svg"]')
        show_all(page)
        assert_isolated(self, page.evaluate(MEASURE, '.phone'), 'export index light')
        page.click('#theme')
        page.wait_for_function('document.body.classList.contains("dark")')
        assert_isolated(self, page.evaluate(MEASURE, '.phone'), 'export index dark')
        host = page.evaluate(HOST_BUTTON)
        self.assertEqual(host['action'], ['16px', '16px'])
        self.assertEqual(host['themeBorder'], '1px')
        self.assertEqual(page.errors, [])
        context.close()


if __name__ == '__main__':
    unittest.main(verbosity=2, defaultTest='HostCssIsolationBrowser')
