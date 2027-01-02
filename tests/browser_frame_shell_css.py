#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Headless browser: frame CSS on [data-frame-id] must not stretch or paint the outer .frame.
Tile (light and dark), Flow, and /m/ keep .phone as the screen. --* still inherit into .phone.
Needs playwright and Chromium/Chrome (env UIC_CHROME=/path/to/chrome); skips otherwise.
Run: python3 tests/browser_frame_shell_css.py"""
import json
import os
import shutil
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from lazy_helpers import show_all  # noqa: E402
from test_server import ServerTest  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
HOSTILE = (
    '<style>[data-frame-id="x"]{--test-accent:rgb(18, 52, 86);height:100%;min-height:9999px;'
    'background:red;padding:24px;color:red}'
    '[data-frame-id="x"] .probe{color:var(--test-accent);height:100%;background:#eef}'
    '[data-frame-id="y"] .probe{height:100%;background:#efe}'
    '[data-frame-id="z"] .probe{height:100%;background:#fee}</style>'
)
FRAME_X = HOSTILE + '<div class="probe" data-ui-id="probe" data-ui-label="Probe">Accent</div>'
FRAME_PLAIN = '<style>[data-frame-id="%s"] .probe{height:100%%;background:%s}</style><div class="probe">%s</div>'
NOTE = '<p data-ui-id="note-text" data-ui-label="Note">Board note</p>'
TRANSPARENT = ('rgba(0, 0, 0, 0)', 'transparent')
RED = 'rgb(255, 0, 0)'
ACCENT = 'rgb(18, 52, 86)'
TOL = 2.0

try:
    from playwright.sync_api import sync_playwright
except ImportError:
    print('SKIP: playwright is not installed (optional)')
    sys.exit(0)

MEASURE = '''() => {
  const box = (el) => {
    if (!el) return null;
    const cs = getComputedStyle(el);
    const r = el.getBoundingClientRect();
    return {
      height: el.offsetHeight, width: el.offsetWidth,
      top: el.offsetTop, left: el.offsetLeft,
      padT: cs.paddingTop, padR: cs.paddingRight, padB: cs.paddingBottom, padL: cs.paddingLeft,
      bg: cs.backgroundColor, bgImage: cs.backgroundImage, color: cs.color,
      overflow: cs.overflow, minHeight: cs.minHeight, maxHeight: cs.maxHeight,
      boxShadow: cs.boxShadow, borderTop: cs.borderTopWidth,
      viewH: r.height, viewW: r.width, viewTop: r.top, viewBottom: r.bottom,
    };
  };
  const frame = (id) => {
    const art = document.querySelector('#board>.frame[data-frame-id="' + id + '"]');
    if (!art) return null;
    const title = art.querySelector(':scope>.frame-title');
    const phone = art.querySelector(':scope>.phone');
    const probe = art.querySelector('.probe');
    return {article: box(art), title: box(title), phone: box(phone), probe: box(probe),
            titleColor: title ? getComputedStyle(title).color : null,
            h2Color: title && title.querySelector('h2') ? getComputedStyle(title.querySelector('h2')).color : null,
            accent: probe ? getComputedStyle(probe).color : (phone ? getComputedStyle(phone).getPropertyValue('--test-accent').trim() : '')};
  };
  const note = document.querySelector('#board>.board-note');
  return {
    boardH: document.getElementById('board') ? document.getElementById('board').offsetHeight : 0,
    x: frame('x'), y: frame('y'), z: frame('z'),
    note: box(note),
    flow: document.body.classList.contains('flow-mode'),
    dark: document.body.classList.contains('dark'),
  };
}'''

MOBILE = '''() => {
  const art = document.getElementById('m-frame');
  const phone = document.getElementById('m-phone');
  const probe = phone && phone.querySelector('.probe');
  const cs = getComputedStyle(art);
  const pcs = getComputedStyle(phone);
  return {
    padT: cs.paddingTop, padL: cs.paddingLeft, bg: cs.backgroundColor, bgImage: cs.backgroundImage,
    color: cs.color, minHeight: cs.minHeight, overflow: cs.overflow,
    frameH: art.offsetHeight, frameW: art.offsetWidth,
    phoneH: phone.offsetHeight, phoneW: phone.offsetWidth,
    phoneBg: pcs.backgroundColor,
    accent: probe ? getComputedStyle(probe).color : pcs.getPropertyValue('--test-accent').trim(),
    probeBg: probe ? getComputedStyle(probe).backgroundColor : null,
  };
}'''


def chrome_launch():
    launch = {'args': ['--no-sandbox']}
    chrome = os.environ.get('UIC_CHROME') or '/usr/local/bin/google-chrome'
    if Path(chrome).exists():
        launch['executable_path'] = chrome
    return launch


class FrameShellCssBrowser(ServerTest):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.pw = sync_playwright().start()
        cls.addClassCleanup(cls.pw.stop)
        try:
            cls.browser = cls.pw.chromium.launch(**chrome_launch())
        except Exception as error:
            raise unittest.SkipTest('no usable Chromium/Chrome (set UIC_CHROME): %s' % str(error).splitlines()[0])
        cls.addClassCleanup(cls.browser.close)
        created = json.loads(cls.cli('new', '--name', 'Frame shell'))
        cls.shell_id = created['id']
        cls.shell_url = cls.list_url + '/c/' + cls.shell_id
        cdir = Path(cls.tmp) / 'canvases' / cls.shell_id
        project = json.loads((cdir / 'project.json').read_text())
        project['columns'] = 1
        project['flow_start'] = 'x'
        project['frames'] = [
            {'id': 'x', 'title': 'Hostile', 'width': 390, 'height': 844, 'path': 'frames/x.html'},
            {'id': 'y', 'title': 'Lower', 'width': 390, 'height': 844, 'path': 'frames/y.html'},
            {'id': 'z', 'title': 'Third', 'width': 390, 'height': 844, 'path': 'frames/z.html'},
        ]
        project['notes'] = [{'id': 'n1', 'path': 'frames/note.html', 'x': 420, 'y': 980, 'width': 240}]
        project.pop('groupColumns', None)
        (cdir / 'project.json').write_text(json.dumps(project), encoding='utf-8')
        shutil.rmtree(cdir / 'frames', ignore_errors=True)
        (cdir / 'frames').mkdir()
        (cdir / 'frames' / 'x.html').write_text(FRAME_X, encoding='utf-8')
        (cdir / 'frames' / 'y.html').write_text(FRAME_PLAIN % ('y', '#efe', 'Lower'), encoding='utf-8')
        (cdir / 'frames' / 'z.html').write_text(FRAME_PLAIN % ('z', '#fee', 'Third'), encoding='utf-8')
        (cdir / 'frames' / 'note.html').write_text(NOTE, encoding='utf-8')

    def page(self, width=1280, height=900):
        context = self.browser.new_context(viewport={'width': width, 'height': height})
        page = context.new_page()
        page.errors = []
        page.on('pageerror', lambda error: page.errors.append(str(error)))
        page.on('console', lambda msg: page.errors.append(msg.text) if msg.type == 'error' and 'favicon.ico' not in str(msg.location) else None)
        return context, page

    def open_tile(self):
        context, page = self.page()
        page.goto(self.shell_url + '/?load=all')
        page.wait_for_selector('#board>.frame[data-frame-id="x"] .probe')
        show_all(page)
        page.wait_for_timeout(200)
        return context, page

    def assert_shell_clean(self, measured, where, flow=False):
        self.assertIsNotNone(measured['x'], where)
        art, title, phone = measured['x']['article'], measured['x']['title'], measured['x']['phone']
        self.assertIn(art['bg'], TRANSPARENT, where + ' frame background')
        self.assertEqual(art['bgImage'], 'none', where + ' frame background-image')
        self.assertEqual((art['padT'], art['padR'], art['padB'], art['padL']), ('0px', '0px', '0px', '0px'), where + ' padding')
        self.assertEqual(art['borderTop'], '0px', where + ' border')
        self.assertEqual(art['boxShadow'], 'none', where + ' box-shadow')
        if flow:
            self.assertLessEqual(abs(art['height'] - phone['height']), TOL, where + ' flow height %s vs phone %s' % (art['height'], phone['height']))
        else:
            expect = title['height'] + phone['height']
            self.assertLessEqual(abs(art['height'] - expect), TOL, where + ' tile height %s vs title+phone %s' % (art['height'], expect))
            self.assertNotEqual(measured['x']['titleColor'], RED, where + ' title color')
            self.assertNotEqual(measured['x']['h2Color'], RED, where + ' h2 color')
            self.assertIn(title['bg'], TRANSPARENT, where + ' title background')
        self.assertLess(art['height'], 2000, where + ' frame stretched')
        self.assertEqual(measured['x']['accent'], ACCENT, where + ' --test-accent')

    def assert_no_occlusion(self, page, measured, where):
        hostile, lower, note = measured['x']['article'], measured['y']['article'], measured['note']
        self.assertLessEqual(hostile['top'] + hostile['height'], lower['top'] + TOL, where + ' hostile overlaps lower frame')
        self.assertGreater(measured['boardH'], hostile['height'] + 100, where + ' board not taller than one frame')
        hit = page.evaluate('''() => {
          const lower = document.querySelector('#board>.frame[data-frame-id="y"] .phone');
          const note = document.querySelector('#board>.board-note');
          const sample = (el) => {
            const r = el.getBoundingClientRect();
            const x = r.left + r.width / 2, y = r.top + Math.min(24, r.height / 2);
            const top = document.elementFromPoint(x, y);
            return top ? (top.closest('#board>.frame') && top.closest('#board>.frame').dataset.frameId) || (top.closest('.board-note') ? 'note' : top.className) : null;
          };
          return {lower: sample(lower), note: sample(note)};
        }''')
        self.assertEqual(hit['lower'], 'y', where + ' lower frame occluded: ' + str(hit))
        self.assertEqual(hit['note'], 'note', where + ' board-note occluded: ' + str(hit))
        self.assertIsNotNone(note, where + ' note missing')

    def test_tile_flow_mobile_light_and_dark(self):
        context, page = self.open_tile()
        light = page.evaluate(MEASURE)
        self.assert_shell_clean(light, 'tile light')
        self.assert_no_occlusion(page, light, 'tile light')
        page.click('#theme')
        page.wait_for_function('document.body.classList.contains("dark")')
        dark = page.evaluate(MEASURE)
        self.assert_shell_clean(dark, 'tile dark')
        self.assert_no_occlusion(page, dark, 'tile dark')
        page.click('#view-flow')
        page.wait_for_selector('body.flow-mode .frame.flow-current[data-frame-id="x"] .probe')
        flow_dark = page.evaluate(MEASURE)
        self.assertTrue(flow_dark['flow'])
        self.assert_shell_clean(flow_dark, 'flow dark', flow=True)
        page.click('#theme')
        page.wait_for_function('!document.body.classList.contains("dark")')
        flow_light = page.evaluate(MEASURE)
        self.assert_shell_clean(flow_light, 'flow light', flow=True)
        self.assertEqual(page.evaluate('getComputedStyle(document.querySelector("#board>.frame.flow-current")).position'), 'static')
        self.assertEqual(page.errors, [])
        context.close()

        context, page = self.page(390, 844)
        page.goto(self.shell_url + '/m/?start=x')
        page.wait_for_selector('#m-phone .probe')
        mobile = page.evaluate(MOBILE)
        self.assertEqual((mobile['padT'], mobile['padL']), ('0px', '0px'))
        self.assertIn(mobile['bg'], TRANSPARENT)
        self.assertEqual(mobile['bgImage'], 'none')
        self.assertEqual(mobile['accent'], ACCENT)
        self.assertLessEqual(abs(mobile['phoneH'] - mobile['frameH']), TOL)
        self.assertLessEqual(abs(mobile['phoneW'] - mobile['frameW']), TOL)
        self.assertNotEqual(mobile['probeBg'], RED)
        page.evaluate('document.body.classList.add("dark")')
        mobile_dark = page.evaluate(MOBILE)
        self.assertIn(mobile_dark['bg'], TRANSPARENT)
        self.assertEqual((mobile_dark['padT'], mobile_dark['padL']), ('0px', '0px'))
        self.assertEqual(mobile_dark['accent'], ACCENT)
        self.assertEqual(page.errors, [])
        context.close()


for _name in dir(ServerTest):  # the inherited server tests are not ours to repeat
    if _name.startswith('test_'):
        setattr(FrameShellCssBrowser, _name, None)


if __name__ == '__main__':
    unittest.main(verbosity=2, defaultTest='FrameShellCssBrowser')
