#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Optional headless-browser test for "Copy frame reference": the icon button in each frame title bar (a sibling of the h2, never a comment target) and the
button next to the frame id in the Flow view copy a short plain-text reference (canvas address and id, snapshot rev, frame id and title, Flow link). The rev is the
newest snapshot (not the live project revision), the history rev while a history version is shown, and is left out when the canvas has no snapshot. The LAN-http
path (no async clipboard) goes through the textarea fallback; the secure-context path uses navigator.clipboard. Comment mode, both languages, small zoom and
/m/ are checked too. The history banner's "Copy link to this version" copies origin/?rev=<snapshot> (Flow also adds the hash); opening that URL stays on that snapshot, read-only, and a rejected id falls back to the live revision. "Back to latest" on the banner and the first History-menu item return to the editable live canvas with no confirmation. A snapshot whose name matches the live revision stays a read-only row. Throw-away canvases in a temporary runtime. Needs `pip install playwright` and a Chromium/Chrome (env UIC_CHROME=/path/to/chrome); skips itself
otherwise. Run: python3 tests/browser_frame_ref.py"""
import json
import os
import re
import shutil
import sys
import unittest
from pathlib import Path
from urllib.parse import urlparse

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_server  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
DICT = json.loads((ROOT / 'assets' / 'i18n.json').read_text(encoding='utf-8'))

try:
    from playwright.sync_api import sync_playwright
except ImportError:
    print('SKIP: playwright is not installed (optional)')
    sys.exit(0)

F01 = '<div style="padding:16px"><h1 data-ui-id="hello" data-ui-label="Hello">Hello</h1><button data-goto="f02">Next</button></div>'
F02 = '<div style="padding:16px"><p data-ui-id="two" data-ui-label="Two">Two</p></div>'
# Simulate a canvas opened over LAN http (not a secure context: no async clipboard) and record what execCommand('copy') copies.
NO_CLIPBOARD = """
Object.defineProperty(Navigator.prototype, 'clipboard', {get: () => undefined, configurable: true});
window.__copied = [];
document.addEventListener('copy', e => {
  const t = e.target;
  window.__copied.push(t && typeof t.value === 'string' ? t.value.slice(t.selectionStart, t.selectionEnd) : String(getSelection()));
}, true);
"""


def shown_canvas_id(cid):
    """Frame-reference text for a canvas created by new: display_id is # plus the digits."""
    if re.fullmatch(r'[1-9]\d*', cid or ''):
        return '#' + cid
    return cid


def setup_canvas(cli, tmp, name, frames, revs):
    created = json.loads(cli('new', '--name', name))
    cdir = Path(tmp) / 'canvases' / created['id']
    project = json.loads((cdir / 'project.json').read_text())
    project['frames'] = frames
    project.pop('groupColumns', None)
    project.pop('notes', None)
    project.pop('flow_start', None)
    shutil.rmtree(cdir / 'frames', ignore_errors=True)
    (cdir / 'frames').mkdir()
    (cdir / 'frames' / 'f01.html').write_text(F01)
    (cdir / 'frames' / 'f02.html').write_text(F02)
    for rev in revs:  # each revision listed is snapshotted; the last one stays live
        project['revision'] = rev
        (cdir / 'project.json').write_text(json.dumps(project, indent=2))
        if rev != revs[-1]:
            cli('snapshot', '--canvas', created['id'])
    return created, cdir


class FrameRef(test_server.ServerTest):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        frames = [{'id': 'f01', 'title': '01 Start', 'width': 390, 'height': 700, 'path': 'frames/f01.html'},
                  {'id': 'f02', 'title': '02 Next', 'width': 390, 'height': 700, 'path': 'frames/f02.html'},
                  {'id': 'f03', 'title': '03 A very long frame title that needs more than one line in the title bar', 'width': 390, 'height': 700, 'path': 'frames/f02.html'}]
        created, cls.cdir = setup_canvas(cls.cli, cls.tmp, 'Frame ref', frames, ['r1', 'r2', 'r3'])  # snapshots r1, r2; live r3
        cls.cid, cls.url = created['id'], created['url'].rstrip('/')
        bare, _ = setup_canvas(cls.cli, cls.tmp, 'No snapshots', frames, ['r1'])
        cls.bare_id, cls.bare_url = bare['id'], bare['url'].rstrip('/')
        cls.pw = sync_playwright().start()
        cls.addClassCleanup(cls.pw.stop)
        launch = {'args': ['--no-sandbox']}
        if os.environ.get('UIC_CHROME'):
            launch['executable_path'] = os.environ['UIC_CHROME']
        try:
            cls.browser = cls.pw.chromium.launch(**launch)
        except Exception as error:
            raise unittest.SkipTest('no usable Chromium/Chrome (set UIC_CHROME): %s' % str(error).splitlines()[0])
        cls.addClassCleanup(cls.browser.close)

    def open(self, url=None, width=1440, height=900, locale='en-US', lan=True, **options):
        context = self.browser.new_context(locale=locale, viewport={'width': width, 'height': height}, **options)
        if lan:
            context.add_init_script(NO_CLIPBOARD)
        page = context.new_page()
        page.errors = []
        page.on('pageerror', lambda error: page.errors.append(str(error)))
        page.on('console', lambda msg: page.errors.append(msg.text) if msg.type == 'error' else None)
        self.addCleanup(context.close)
        page.goto(url or self.url)
        page.wait_for_selector('#board>.frame .frame-ref', state='attached')
        page.wait_for_function("fetch((location.pathname.match(/^\\/c\\/[^/]+/)||[''])[0]+'/api/snapshots').then(()=>true)")
        page.wait_for_timeout(400)  # /healthz and /api/snapshots answered
        return page

    def copied(self, page, count=1):
        page.wait_for_function('window.__copied.length >= %d' % count)
        return page.evaluate('window.__copied[%d]' % (count - 1))

    def pick_history_link(self, page, row):
        """Open History, click a row's copy button, pick the first address, then copy the bare link."""
        row.locator('.hm-copy').click()
        page.wait_for_selector('#hist-link-dialog[open] #hist-link-list[data-ready="1"] button')
        page.locator('#hist-link-list .hl-opt').first.click()
        page.wait_for_selector('#hist-handoff-dialog[open]')
        page.locator('#hist-handoff-copy-link').click()
        page.locator('#hist-handoff-close').click()
        page.wait_for_function("!document.getElementById('hist-handoff-dialog').open")

    def expected(self, url, cid, rev, frame, title, history=False):
        # the snapshot line is always there when there is a snapshot; the link carries &rev only for a history version
        lines = ['UI Canvas frame reference', 'Canvas: %s/ (canvas id: %s)' % (url, shown_canvas_id(cid))]
        if rev:
            lines.append('Snapshot: %s' % rev)
        lines += ['Frame: %s (%s)' % (frame, title), 'Link: %s/#view=flow&frame=%s%s' % (url, frame, '&rev=' + rev if rev and history else '')]
        return '\n'.join(lines)

    def title_button(self, page, frame):
        return page.locator('#board>.frame[data-frame-id="%s"] > header.frame-title button.frame-ref' % frame)

    def preview_button(self, page, frame):
        return page.locator('#board>.frame[data-frame-id="%s"] > header.frame-title button.frame-preview' % frame)

    # --- tile view -----------------------------------------------------------------------------------------------------
    def test_title_bar_button_copies_the_reference_with_the_newest_snapshot(self):
        page = self.open()
        self.assertIsNone(page.evaluate("document.getElementById('frame-menu')"))
        self.assertEqual(page.locator('#board>.frame header.frame-title .frame-actions > button').count(), 6)
        self.assertEqual(page.locator('#board>.frame header.frame-title button.frame-ref').count(), 3)
        self.assertEqual(page.locator('#board>.frame header.frame-title button.frame-preview').count(), 3)
        self.assertEqual(page.locator('[data-comment] .frame-actions, .frame-actions [data-comment]').count(), 0)  # never inside a comment target
        copy_btn = self.title_button(page, 'f02')
        prev_btn = self.preview_button(page, 'f02')
        self.assertEqual(copy_btn.get_attribute('title'), 'Copy frame reference')
        self.assertEqual(copy_btn.get_attribute('aria-label'), 'Copy frame reference')
        self.assertEqual(prev_btn.get_attribute('title'), 'Mobile preview')
        self.assertEqual(prev_btn.get_attribute('aria-label'), 'Mobile preview')
        copy_btn.click()
        self.assertEqual(self.copied(page), self.expected(self.url, self.cid, 'r2', 'f02', '02 Next'))  # r2 = newest snapshot, not the live r3
        self.assertEqual(page.inner_text('#toast'), 'Frame reference copied')
        self.assertEqual(page.locator('textarea:not(#comment-text):not(#hist-handoff-text)').count(), 0)  # helper textarea removed
        self.assertEqual(page.errors, [])

    def test_comment_mode_ignores_the_button(self):
        page = self.open()
        page.click('#annotate')
        self.assertTrue(page.evaluate("document.body.classList.contains('comment-mode')"))
        self.title_button(page, 'f01').click()
        self.assertIn('Frame: f01 (01 Start)', self.copied(page))
        self.assertFalse(page.evaluate("document.getElementById('editor').open"))
        self.assertEqual(page.locator('.comment-selected').count(), 0)
        self.assertEqual(page.inner_text('#toast'), 'Frame reference copied')
        self.preview_button(page, 'f01').click()
        page.wait_for_selector('#phone-preview-dialog[open] #pp-url')
        self.assertFalse(page.evaluate("document.getElementById('editor').open"))
        page.click('#pp-close')
        page.click('#annotate')  # comment mode off: the button still copies instead of showing the demo hint
        self.title_button(page, 'f01').click()
        self.copied(page, 2)
        self.assertEqual(page.inner_text('#toast'), 'Frame reference copied')

    def test_button_stays_inside_the_title_bar_at_any_zoom(self):
        page = self.open()
        seen = set()
        for zoom in ('actual', 'half'):  # 100% then 50%
            page.click('#zoom-trigger')
            page.evaluate("(z)=>document.querySelector('#zoom-menu [data-zoom=\"'+z+'\"]').click()", zoom)
        for _ in range(5):
            page.click('#zoom-out')
            page.wait_for_timeout(100)
            seen.add(page.inner_text('#zoom-value'))
            inside = page.evaluate("""() => [...document.querySelectorAll('#board>.frame>header.frame-title')].every(h => {
              const btns = [...h.querySelectorAll('.frame-actions button')].map(el => el.getBoundingClientRect()), r = h.getBoundingClientRect(), range = document.createRange();
              const leftMost = Math.min(...btns.map(b => b.left));
              range.selectNodeContents(h.querySelector('h2'));
              const text = [...range.getClientRects()].every(t => t.right <= leftMost + .5);  // the title (also a long, wrapped one) never runs under either button
              return btns.length === 2 && btns.every(b => b.width > 0 && b.left >= r.left - .5 && b.right <= r.right + .5 && b.top >= r.top - .5 && b.bottom <= r.bottom + .5) && text;
            })""")
            self.assertTrue(inside, page.inner_text('#zoom-value'))
        self.assertGreaterEqual(len(seen), 4, seen)

    def opacities(self, page, frame):
        return page.evaluate("(id)=>[...document.querySelectorAll('#board>.frame[data-frame-id=\"'+id+'\"] .frame-actions button')].map(b=>getComputedStyle(b).opacity)", frame)

    def test_button_shows_on_hover_and_keyboard_focus(self):
        page = self.open()
        page.mouse.move(2, 120)  # blank canvas
        self.assertEqual([self.opacities(page, f) for f in ('f01', 'f02')], [['0', '0'], ['0', '0']])
        for part in ('.phone', 'header.frame-title h2'):  # the frame tile or its title bar
            box = page.locator('#board>.frame[data-frame-id="f02"] %s' % part).bounding_box()
            page.mouse.move(box['x'] + box['width'] / 2, box['y'] + min(box['height'] / 2, 10))
            self.assertEqual(self.opacities(page, 'f02'), ['1', '1'], part)
            self.assertEqual(self.opacities(page, 'f01'), ['0', '0'], part)  # only the frame under the pointer
        page.mouse.move(2, 120)
        self.assertEqual(self.opacities(page, 'f02'), ['0', '0'])
        page.keyboard.press('Shift')  # keyboard modality, then focus either button
        self.title_button(page, 'f01').evaluate('b => b.focus()')
        self.assertTrue(self.title_button(page, 'f01').evaluate("b => b.matches(':focus-visible')"))
        self.assertEqual(self.opacities(page, 'f01'), ['1', '1'])
        self.assertEqual(page.locator('#board>.frame[data-frame-id="f01"] .frame-ref').count(), 1)

    def test_button_is_always_shown_without_hover(self):
        page = self.open(width=1024, height=768, is_mobile=True, has_touch=True)  # a touch tablet: (hover: none)
        self.assertTrue(page.evaluate("matchMedia('(hover: none)').matches"))
        self.assertEqual([self.opacities(page, f) for f in ('f01', 'f02', 'f03')], [['1', '1'], ['1', '1'], ['1', '1']])

    def test_a_snapshot_taken_after_opening_is_picked_up(self):
        page = self.open()
        project = json.loads((self.cdir / 'project.json').read_text())
        try:
            self.cli('snapshot', '--canvas', self.cid)  # snapshots/r3
            page.evaluate("window.dispatchEvent(new Event('focus'))")
            page.wait_for_timeout(500)
            self.title_button(page, 'f01').click()
            self.assertIn('Snapshot: r3', self.copied(page))
        finally:
            shutil.rmtree(self.cdir / 'snapshots' / 'r3', ignore_errors=True)
            (self.cdir / 'project.json').write_text(json.dumps(project, indent=2))

    def test_tile_preview_button_opens_frame_dialog(self):
        page = self.open()
        # Mobile preview button opens the shared dialog directly with ?start=<frameId> and the screen title.
        self.preview_button(page, 'f02').click()
        page.wait_for_selector('#phone-preview-dialog[open] #pp-url')
        self.assertEqual(page.locator('#pp-url').input_value(), self.url + '/m/?start=f02')
        self.assertIn('02 Next', page.inner_text('#pp-sub'))
        self.assertEqual(page.locator('#pp-qr svg').count(), 1)
        page.click('#pp-close')
        # Toolbar mobile preview still opens the root /m/ entry without ?start=.
        page.click('#phone-preview')
        page.wait_for_selector('#phone-preview-dialog[open] #pp-url')
        self.assertEqual(page.locator('#pp-url').input_value(), self.url + '/m/')
        page.click('#pp-close')
        # History mode preserves both rev= and start=.
        page.click('#history')
        page.locator('#history-menu .hm-item', has_text='r1').first.click()
        page.wait_for_function("document.body.classList.contains('history-mode')")
        self.preview_button(page, 'f02').click()
        page.wait_for_selector('#phone-preview-dialog[open] #pp-url')
        self.assertEqual(page.locator('#pp-url').input_value(), self.url + '/m/?rev=r1&start=f02')
        self.assertIn('r1', page.inner_text('#pp-sub'))
        self.assertIn('02 Next', page.inner_text('#pp-sub'))
        self.assertEqual(page.errors, [])

    # --- history and Flow view -----------------------------------------------------------------------------------------
    def test_history_uses_the_rev_being_viewed(self):
        page = self.open()
        page.click('#history')
        page.locator('#history-menu .hm-item', has_text='r1').first.click()
        page.wait_for_function("document.body.classList.contains('history-mode')")
        self.title_button(page, 'f01').click()
        self.assertEqual(self.copied(page), self.expected(self.url, self.cid, 'r1', 'f01', '01 Start', history=True))
        page.click('#history-back')
        page.wait_for_function("!document.body.classList.contains('history-mode')")
        self.title_button(page, 'f01').click()
        self.assertEqual(self.copied(page, 2), self.expected(self.url, self.cid, 'r2', 'f01', '01 Start'))  # back on the latest: no &rev
        self.assertEqual(page.errors, [])

    def test_flow_view_button_copies_the_screen_on_show(self):
        page = self.open()
        page.click('#view-flow')
        page.wait_for_function("document.getElementById('flow-frame-id').textContent==='f01'")
        self.assertTrue(page.locator('#flow-copy-ref').is_visible())
        self.assertEqual(page.inner_text('#flow-copy-ref'), 'Copy frame reference')
        page.click('#flow-copy-ref')
        self.assertEqual(self.copied(page), self.expected(self.url, self.cid, 'r2', 'f01', '01 Start'))
        page.locator('#board>.frame.flow-current .phone [data-goto="f02"]').click()
        page.wait_for_function("document.getElementById('flow-frame-id').textContent==='f02'")
        page.click('#flow-copy-ref')
        self.assertIn('Frame: f02 (02 Next)', self.copied(page, 2))
        self.assertEqual(page.errors, [])

    def test_flow_deep_link_into_history(self):
        page = self.open(self.url + '/#view=flow&frame=f02&rev=r1')
        page.wait_for_function("document.body.classList.contains('history-mode')&&document.getElementById('flow-frame-id').textContent==='f02'")
        page.click('#flow-copy-ref')
        self.assertEqual(self.copied(page), self.expected(self.url, self.cid, 'r1', 'f02', '02 Next', history=True))

    # --- no snapshot, secure context, language, phone page -------------------------------------------------------------
    def test_canvas_without_snapshots_has_no_rev(self):
        page = self.open(self.bare_url)
        self.title_button(page, 'f01').click()
        self.assertEqual(self.copied(page), self.expected(self.bare_url, self.bare_id, '', 'f01', '01 Start'))

    def test_secure_context_uses_the_async_clipboard(self):
        page = self.open(lan=False)
        page.context.grant_permissions(['clipboard-read', 'clipboard-write'], origin=self.url)
        self.title_button(page, 'f02').click()
        page.wait_for_function("document.getElementById('toast').style.display==='block'")
        self.assertEqual(page.evaluate('navigator.clipboard.readText()'), self.expected(self.url, self.cid, 'r2', 'f02', '02 Next'))

    def test_chinese_text(self):
        self.cli('lang', 'auto')
        page = self.open(locale='zh-CN')
        self.assertEqual(self.title_button(page, 'f01').get_attribute('title'), '\u590d\u5236\u5f15\u7528\u540d\u79f0')
        self.assertEqual(self.preview_button(page, 'f01').get_attribute('title'), '\u624b\u673a\u9884\u89c8')
        self.preview_button(page, 'f01').click()
        page.wait_for_selector('#phone-preview-dialog[open] #pp-url')
        self.assertEqual(page.inner_text('#pp-sub'), '\u7528\u624b\u673a\u626b\u7801\uff0c\u6253\u5f00\u300c01 Start\u300d\u7684\u53ea\u8bfb\u624b\u673a\u9884\u89c8\u9875\u3002')
        page.click('#pp-close')
        self.title_button(page, 'f01').click()
        self.assertEqual(self.copied(page), '\n'.join([
            'UI Canvas \u753b\u9762\u5f15\u7528',
            '\u753b\u5e03\uff1a%s/\uff08canvas id: %s\uff09' % (self.url, shown_canvas_id(self.cid)),
            '\u5feb\u7167\uff1ar2',
            '\u753b\u9762\uff1af01\uff0801 Start\uff09',
            '\u94fe\u63a5\uff1a%s/#view=flow&frame=f01' % self.url]))
        self.assertEqual(page.inner_text('#toast'), '\u5df2\u590d\u5236\u753b\u9762\u5f15\u7528')
        page.click('#history')
        page.locator('#history-menu .hm-item', has_text='r1').first.click()
        page.wait_for_function("document.body.classList.contains('history-mode')")
        self.assertEqual(page.inner_text('#history-back'), '\u56de\u5230\u6700\u65b0\u7248\u672c')
        page.click('#history')
        page.wait_for_selector('#history-live')
        self.assertEqual(page.locator('#history-live .hm-rev').inner_text(), '\u5f53\u524d')
        page.locator('#history-live').click()
        page.wait_for_function("!document.body.classList.contains('history-mode')")
        self.assertNotIn('rev=', page.evaluate('location.search'))
        self.assertIsNone(page.evaluate("document.getElementById('history-leave')"))

    def test_history_copy_link_opens_that_revision(self):
        self.cli('lang', 'en')
        try:
            page = self.open()
            self.assertTrue(page.locator('#history-banner').is_hidden())
            page.click('#history')
            page.locator('#history-menu .hm-item', has_text='r1').first.click()
            page.wait_for_function("document.body.classList.contains('history-mode')")
            self.assertEqual(page.inner_text('#history-banner-rev').strip(), 'r1')
            self.assertEqual(page.inner_text('#history-copy'), 'Copy link to this version')
            self.assertIn('r1 (history, read-only)', page.evaluate("document.querySelector('.brand p').textContent"))
            self.assertTrue(page.locator('#annotate').is_disabled())
            self.assertEqual(page.evaluate('location.href'), self.url + '/?rev=r1')
            self.assertTrue(page.evaluate("performance.getEntriesByType('resource').some(e=>e.name.includes('/api/snapshots/r1/project'))"))
            live = page.evaluate("fetch((location.pathname.match(/^\\/c\\/[^/]+/)||[''])[0]+'/api/project').then(r=>r.json()).then(p=>p.revision)")
            self.assertEqual(live, 'r3')  # the page is showing r1, not the live revision
            page.click('#history-copy')
            page.wait_for_function("document.getElementById('history-copy').textContent==='Copied'")
            link = self.copied(page)
            self.assertEqual(link, self.url + '/?rev=r1')
            opened = self.open(link)
            opened.wait_for_function("document.body.classList.contains('history-mode')&&document.getElementById('history-banner-rev').textContent==='r1'")
            self.assertIn('r1 (history, read-only)', opened.evaluate("document.querySelector('.brand p').textContent"))
            self.assertNotIn('r3', opened.evaluate("document.querySelector('.brand p').textContent"))
            self.assertTrue(opened.locator('#annotate').is_disabled())
            opened.reload()
            opened.wait_for_selector('#board>.frame .frame-ref', state='attached')
            opened.wait_for_function("document.body.classList.contains('history-mode')&&document.getElementById('history-banner-rev').textContent==='r1'")
            self.assertEqual(opened.inner_text('#history-back'), 'Back to latest')
            self.assertIsNone(opened.evaluate("document.getElementById('history-leave')"))
            opened.click('#history-back')
            opened.wait_for_function("!document.body.classList.contains('history-mode')")
            self.assertEqual(opened.evaluate('location.search'), '')
            self.assertIn('r3', opened.evaluate("document.querySelector('.brand p').textContent"))
            # Flow: the copied link names the frame on screen and still pins r1.
            page.click('#view-flow')
            page.wait_for_function("document.querySelector('.frame.flow-current')&&document.querySelector('.frame.flow-current').dataset.frameId==='f01'")
            page.click('#history-copy')
            page.wait_for_function("window.__copied.length>=2")
            flow_link = self.url + '/?rev=r1#view=flow&frame=f01&rev=r1'
            self.assertEqual(self.copied(page, 2), flow_link)
            self.assertEqual(page.evaluate('location.href'), flow_link)
            flow = self.open(flow_link)
            flow.wait_for_function("document.body.classList.contains('history-mode')&&document.body.classList.contains('flow-mode')&&document.querySelector('.frame.flow-current')&&document.querySelector('.frame.flow-current').dataset.frameId==='f01'")
            self.assertEqual(flow.inner_text('#history-banner-rev').strip(), 'r1')
            self.assertEqual(flow.errors, [])
            self.assertEqual(page.errors, [])
        finally:
            self.cli('lang', 'auto')

    def test_rev_query_wins_and_a_bad_id_opens_the_current_version(self):
        self.cli('lang', 'en')
        try:
            pinned = self.open(self.url + '/?rev=r1#view=flow&frame=f02&rev=r2')
            pinned.wait_for_function("document.body.classList.contains('history-mode')&&document.querySelector('.frame.flow-current')&&document.querySelector('.frame.flow-current').dataset.frameId==='f02'")
            self.assertEqual(pinned.inner_text('#history-banner-rev').strip(), 'r1')
            self.assertIn('rev=r1', pinned.evaluate('location.search'))
            self.assertIn('rev=r1', pinned.evaluate('location.hash'))
            bad = self.open(self.url + '/?rev=.hidden')
            bad.wait_for_function("!location.search.includes('rev=')")
            self.assertFalse(bad.evaluate("document.body.classList.contains('history-mode')"))
            self.assertIn('r3', bad.evaluate("document.querySelector('.brand p').textContent"))
            self.assertNotIn('history', bad.evaluate("document.querySelector('.brand p').textContent"))
            self.assertEqual(pinned.errors, [])
        finally:
            self.cli('lang', 'auto')

    def test_history_menu_back_to_latest_skips_confirm_and_same_rev_stays_a_snapshot(self):
        self.cli('lang', 'en')
        snap = self.cdir / 'snapshots' / 'r3'
        try:
            page = self.open()
            page.click('#history')
            page.wait_for_selector('#history-live')
            live = page.locator('#history-live')
            self.assertEqual(live.locator('.hm-rev').inner_text(), 'Current')
            self.assertIn('r3', live.locator('.hm-meta').inner_text())
            self.assertEqual(live.get_attribute('aria-current'), 'true')
            self.assertEqual(page.locator('#history-menu .hm-tag').count(), 0)
            live.click()
            page.wait_for_function("document.getElementById('history-menu').hidden")
            self.assertFalse(page.evaluate("document.body.classList.contains('history-mode')"))
            self.assertEqual(page.evaluate('location.search'), '')
            self.assertIsNone(page.evaluate("document.getElementById('history-leave')"))
            page.click('#history')
            page.locator('#history-menu .hm-item', has_text='r1').first.click()
            page.wait_for_function("document.body.classList.contains('history-mode')")
            self.assertEqual(page.inner_text('#history-back'), 'Back to latest')
            page.click('#history')
            page.wait_for_selector('#history-live')
            self.assertIsNone(page.locator('#history-live').get_attribute('aria-current'))
            self.assertEqual(page.locator('#history-menu .hm-item', has_text='r1').first.get_attribute('aria-current'), 'true')
            page.locator('#history-live').click()
            page.wait_for_function("!document.body.classList.contains('history-mode')")
            self.assertEqual(page.evaluate('location.search'), '')
            self.assertTrue(page.locator('#history-banner').is_hidden())
            self.assertFalse(page.locator('#annotate').is_disabled())
            self.cli('snapshot', '--canvas', self.cid)
            self.assertTrue(snap.is_dir())
            page.click('#history')
            page.wait_for_selector('#history-menu .hm-tag')
            row = page.locator('#history-menu .hm-item', has_text='r3')
            self.assertEqual(row.locator('.hm-tag').inner_text(), 'Read-only snapshot, same revision number')
            row.click()
            page.wait_for_function("document.body.classList.contains('history-mode')")
            self.assertEqual(page.inner_text('#history-banner-rev').strip(), 'r3')
            self.assertIn('rev=r3', page.evaluate('location.search'))
            self.assertTrue(page.locator('#annotate').is_disabled())
            self.assertTrue(page.evaluate("performance.getEntriesByType('resource').some(e=>e.name.includes('/api/snapshots/r3/project'))"))
            page.click('#history')
            page.wait_for_selector('#history-live')
            page.locator('#history-live').click()
            page.wait_for_function("!document.body.classList.contains('history-mode')")
            self.assertEqual(page.evaluate('location.search'), '')
            self.assertFalse(page.locator('#annotate').is_disabled())
            self.assertEqual(page.errors, [])
        finally:
            shutil.rmtree(snap, ignore_errors=True)
            self.cli('lang', 'auto')

    def test_history_menu_every_row_copies_link_and_live_rev_fallback(self):
        self.cli('lang', 'en')
        project_path = self.cdir / 'project.json'
        original = project_path.read_text(encoding='utf-8')
        snap = self.cdir / 'snapshots' / 'r3'
        try:
            page = self.open()
            page.click('#history')
            page.wait_for_selector('#history-menu .hm-row .hm-copy')
            self.assertEqual(page.locator('#history-menu .hm-row-live').count(), 0)
            rows = page.locator('#history-menu .hm-row')
            self.assertEqual(rows.count(), 4)  # Current + live r3 (no snapshot yet) + snapshots r2, r1
            self.assertEqual(page.locator('#history-menu .hm-copy').count(), 4)
            self.assertEqual(page.evaluate("document.getElementById('history-live').closest('#history-menu').id"), 'history-menu')

            # Copy a snapshot row link without closing the menu or leaving the live canvas.
            r1_row = page.locator('#history-menu .hm-row', has_text='r1')
            self.pick_history_link(page, r1_row)
            self.assertEqual(self.copied(page), self.url + '/?rev=r1')
            self.assertFalse(page.evaluate("document.getElementById('history-menu').hidden"))
            self.assertFalse(page.evaluate("document.body.classList.contains('history-mode')"))
            self.assertEqual(page.inner_text('#toast'), 'Copied link for r1')
            self.assertTrue(r1_row.locator('.hm-copy').evaluate("el => el.classList.contains('copied')"))

            # Copy the current live revision (r3) row link without leaving the live canvas.
            r3_row = page.locator('#history-menu .hm-row').filter(has=page.locator('#history-live'))
            self.pick_history_link(page, r3_row)
            live_link = self.copied(page, 2)
            self.assertEqual(live_link, self.url + '/')
            self.assertEqual(page.inner_text('#toast'), 'Copied link for r3')
            self.assertFalse(page.evaluate("document.getElementById('history-menu').hidden"))
            page.keyboard.press('Escape')
            page.wait_for_function("document.getElementById('history-menu').hidden")

            # The live-version copy opens the editable canvas, not a read-only ?rev= pin.
            opened_live = self.open(live_link)
            opened_live.wait_for_selector('#board>.frame .frame-ref', state='attached')
            self.assertFalse(opened_live.evaluate("document.body.classList.contains('history-mode')"))
            self.assertFalse(opened_live.locator('#annotate').is_disabled())
            self.assertEqual(opened_live.evaluate('location.search'), '')

            # Opening ?rev=r3 before snapshots/r3 exists still loads r3 read-only from live files.
            pinned_live = self.open(self.url + '/?rev=r3')
            pinned_live.wait_for_function("document.body.classList.contains('history-mode')&&document.getElementById('history-banner-rev').textContent==='r3'")
            self.assertTrue(pinned_live.locator('#annotate').is_disabled())

            # Phone preview /m/?rev=r3 also opens r3 read-only without 404 when un-snapshotted, and jumps work.
            mctx = self.browser.new_context(locale='en-US', viewport={'width': 390, 'height': 800})
            self.addCleanup(mctx.close)
            mpage = mctx.new_page()
            mpage.goto(self.url + '/m/?rev=r3')
            mpage.wait_for_selector('#m-phone')
            self.assertFalse(mpage.locator('#m-rev').is_hidden())
            self.assertIn('r3', mpage.inner_text('#m-rev'))
            mpage.locator('#m-phone [data-goto="f02"]').click()
            mpage.wait_for_function("document.getElementById('m-frame').dataset.frameId==='f02'")

            # In Flow view, copying a row includes the current frame in the hash.
            page.click('#view-flow')
            page.wait_for_function("document.querySelector('.frame.flow-current')&&document.querySelector('.frame.flow-current').dataset.frameId==='f01'")
            page.locator('#board>.frame.flow-current .phone [data-goto="f02"]').click()
            page.wait_for_function("document.querySelector('.frame.flow-current')&&document.querySelector('.frame.flow-current').dataset.frameId==='f02'")
            page.click('#history')
            page.wait_for_selector('#history-menu .hm-row .hm-copy')
            self.pick_history_link(page, page.locator('#history-menu .hm-row').filter(has=page.locator('#history-live')))
            flow_live_link = self.copied(page, 3)
            self.assertEqual(flow_live_link, self.url + '/')
            opened_flow = self.open(flow_live_link)
            opened_flow.wait_for_selector('#board>.frame .frame-ref', state='attached')
            self.assertFalse(opened_flow.evaluate("document.body.classList.contains('history-mode')"))

            # Single-version canvas (0 snapshots): still shows r1 read-only row and copy-link button.
            bare = self.open(self.bare_url)
            bare.click('#history')
            bare.wait_for_selector('#history-menu .hm-row .hm-copy')
            self.assertEqual(bare.locator('#history-menu .hm-row').count(), 2)
            bare_row = bare.locator('#history-menu .hm-row').filter(has=bare.locator('.hm-item', has_text='r1'))
            self.pick_history_link(bare, bare_row)
            self.assertEqual(self.copied(bare), self.bare_url + '/')
            bare_row.locator('.hm-item').click()
            bare.wait_for_function("document.body.classList.contains('history-mode')&&document.getElementById('history-banner-rev').textContent==='r1'")
            bare.click('#history-back')
            bare.wait_for_function("!document.body.classList.contains('history-mode')")

            # Snapshot r3 and bump live to r4: older tab sees Newer + clicking #history-live reloads to r4;
            # meanwhile ?rev=r3 now resolves to the read-only r3 snapshot.
            self.cli('snapshot', '--canvas', self.cid)
            bumped = json.loads(original)
            bumped['revision'] = 'r4'
            project_path.write_text(json.dumps(bumped, indent=2), encoding='utf-8')

            page.click('#view-tile')
            page.click('#history')
            page.wait_for_selector('#history-live .hm-tag-new')
            self.assertEqual(page.locator('#history-live .hm-tag-new').inner_text(), 'Newer')
            self.assertIn('r4', page.locator('#history-live .hm-meta').inner_text())
            page.locator('#history-live').click()
            page.wait_for_function("document.querySelector('.brand p').textContent.includes('r4')")

            pinned = self.open(self.url + '/?rev=r3')
            pinned.wait_for_function("document.body.classList.contains('history-mode')&&document.getElementById('history-banner-rev').textContent==='r3'")
            self.assertTrue(pinned.locator('#annotate').is_disabled())

            for p in (page, opened_live, pinned_live, opened_flow, bare, pinned):
                self.assertEqual(p.errors, [])
        finally:
            shutil.rmtree(snap, ignore_errors=True)
            project_path.write_text(original, encoding='utf-8')
            self.cli('lang', 'auto')

    def test_history_copy_picks_a_bound_address(self):
        self.cli('lang', 'en')
        page = self.open()
        port = urlparse(self.url).port
        mode = {'name': 'many'}

        def fulfill(route):
            if mode['name'] == 'empty':
                body = {'port': port, 'discovery': 'ok', 'addresses': []}
            elif mode['name'] == 'failed':
                body = {'port': port, 'discovery': 'failed', 'addresses': []}
            else:
                body = {'port': port, 'discovery': 'ok', 'addresses': [
                    {'address': '192.168.1.20', 'access': 'lan'},
                    {'address': '100.64.8.8', 'access': 'tailscale'},
                    {'address': '127.0.0.1', 'access': 'local-only'},
                    {'address': '0.0.0.0', 'access': 'explicit'},
                    {'address': '::', 'access': 'explicit'},
                ]}
            route.fulfill(status=200, content_type='application/json', body=json.dumps(body))

        page.route('**/api/preview-hosts', fulfill)
        try:
            page.click('#history')
            page.wait_for_selector('#history-menu .hm-row .hm-copy')
            row = page.locator('#history-menu .hm-row', has_text='r1')
            row.locator('.hm-copy').click()
            page.wait_for_selector('#hist-link-dialog[open] #hist-link-list[data-ready="1"] button')
            self.assertEqual(page.inner_text('#hist-link-title'), 'Copy link for r1')
            self.assertIn('version r1', page.inner_text('#hist-link-sub'))
            urls = page.locator('#hist-link-list .hl-opt').evaluate_all('els => els.map(el => el.dataset.url)')
            origin = self.url + '/?rev=r1'
            lan = 'http://192.168.1.20:%d/c/%s/?rev=r1' % (port, self.cid)
            tail = 'http://100.64.8.8:%d/c/%s/?rev=r1' % (port, self.cid)
            self.assertEqual(urls[0], origin)
            self.assertEqual(urls.count(origin), 1)
            self.assertIn(lan, urls)
            self.assertIn(tail, urls)
            self.assertTrue(all('0.0.0.0' not in url and '://::' not in url and '://[::]' not in url for url in urls))
            text = page.inner_text('#hist-link-list')
            self.assertIn('This computer only', text)
            self.assertIn('This page', text)
            self.assertIn('LAN', text)
            self.assertIn('Tailscale', text)
            self.assertFalse(page.evaluate("document.body.classList.contains('history-mode')"))
            self.assertFalse(page.evaluate("document.getElementById('history-menu').hidden"))

            page.keyboard.press('Escape')
            page.wait_for_function("!document.getElementById('hist-link-dialog').open")
            self.assertFalse(page.evaluate("document.getElementById('history-menu').hidden"))
            self.assertEqual(page.evaluate('window.__copied.length'), 0)

            row.locator('.hm-copy').click()
            page.wait_for_selector('#hist-link-dialog[open] #hist-link-list[data-ready="1"] button')
            page.click('#hist-link-close')
            page.wait_for_function("!document.getElementById('hist-link-dialog').open")
            self.assertFalse(page.evaluate("document.getElementById('history-menu').hidden"))
            self.assertEqual(page.evaluate('window.__copied.length'), 0)

            row.locator('.hm-copy').click()
            page.wait_for_selector('#hist-link-dialog[open] #hist-link-list[data-ready="1"] button')
            box = page.locator('#hist-link-dialog').bounding_box()
            self.assertIsNotNone(box)
            self.assertGreater(box['x'], 20)
            page.mouse.click(8, 8)
            page.wait_for_function("!document.getElementById('hist-link-dialog').open")
            self.assertFalse(page.evaluate("document.getElementById('history-menu').hidden"))
            self.assertEqual(page.evaluate('window.__copied.length'), 0)

            row.locator('.hm-copy').click()
            page.wait_for_selector('#hist-link-dialog[open] #hist-link-list[data-ready="1"] button')
            page.locator('#hist-link-list .hl-opt[data-url="%s"]' % lan).click()
            page.wait_for_selector('#hist-handoff-dialog[open]')
            page.locator('#hist-handoff-copy-link').click()
            self.assertEqual(self.copied(page), lan)
            page.locator('#hist-handoff-close').click()
            page.wait_for_function("!document.getElementById('hist-handoff-dialog').open")
            self.assertEqual(page.inner_text('#toast'), 'Copied link for r1')
            self.assertFalse(page.evaluate("document.getElementById('history-menu').hidden"))
            self.assertFalse(page.evaluate("document.body.classList.contains('history-mode')"))
            self.assertTrue(row.locator('.hm-copy').evaluate('el => el.classList.contains("copied")'))
            page.keyboard.press('Escape')
            page.wait_for_function("document.getElementById('history-menu').hidden")

            page.click('#view-flow')
            page.wait_for_function("document.querySelector('.frame.flow-current')&&document.querySelector('.frame.flow-current').dataset.frameId==='f01'")
            page.locator('#board>.frame.flow-current .phone [data-goto="f02"]').click()
            page.wait_for_function("document.querySelector('.frame.flow-current')&&document.querySelector('.frame.flow-current').dataset.frameId==='f02'")
            page.click('#history')
            page.wait_for_selector('#history-menu .hm-row .hm-copy')
            page.locator('#history-menu .hm-row', has_text='r1').locator('.hm-copy').click()
            page.wait_for_selector('#hist-link-dialog[open] #hist-link-list[data-ready="1"] button')
            flow_tail = 'http://100.64.8.8:%d/c/%s/?rev=r1#view=flow&frame=f02&rev=r1' % (port, self.cid)
            page.locator('#hist-link-list .hl-opt[data-url="%s"]' % flow_tail).click()
            page.wait_for_selector('#hist-handoff-dialog[open]')
            page.locator('#hist-handoff-copy-link').click()
            self.assertEqual(self.copied(page, 2), flow_tail)
            page.locator('#hist-handoff-close').click()
            page.wait_for_function("!document.getElementById('hist-handoff-dialog').open")
            page.keyboard.press('Escape')
            page.wait_for_function("document.getElementById('history-menu').hidden")

            page.click('#view-tile')
            mode['name'] = 'empty'
            page.click('#history')
            page.wait_for_selector('#history-menu .hm-row .hm-copy')
            page.locator('#history-menu .hm-row', has_text='r1').locator('.hm-copy').click()
            page.wait_for_selector('#hist-link-dialog[open] #hist-link-list[data-ready="1"] button')
            self.assertEqual(page.locator('#hist-link-list .hl-opt').count(), 1)
            self.assertEqual(page.locator('#hist-link-list .hl-opt').get_attribute('data-url'), origin)
            page.locator('#hist-link-list .hl-opt').click()
            page.wait_for_selector('#hist-handoff-dialog[open]')
            page.locator('#hist-handoff-copy-link').click()
            self.assertEqual(self.copied(page, 3), origin)
            page.locator('#hist-handoff-close').click()
            page.wait_for_function("!document.getElementById('hist-handoff-dialog').open")
            page.keyboard.press('Escape')
            page.wait_for_function("document.getElementById('history-menu').hidden")

            mode['name'] = 'failed'
            page.click('#history')
            page.wait_for_selector('#history-menu .hm-row .hm-copy')
            page.locator('#history-menu .hm-row', has_text='r1').locator('.hm-copy').click()
            page.wait_for_selector('#hist-link-dialog[open] #hist-link-list[data-ready="1"] button')
            self.assertEqual(page.locator('#hist-link-list .hl-opt').count(), 1)
            self.assertIn('could not be listed', page.inner_text('#hist-link-status'))
            page.keyboard.press('Escape')
            page.wait_for_function("!document.getElementById('hist-link-dialog').open")

            self.cli('lang', 'zh')
            page.reload()
            page.wait_for_selector('#board>.frame .frame-ref', state='attached')
            page.wait_for_function("fetch((location.pathname.match(/^\\/c\\/[^/]+/)||[''])[0]+'/api/snapshots').then(()=>true)")
            page.wait_for_timeout(400)
            mode['name'] = 'many'
            page.click('#history')
            page.wait_for_selector('#history-menu .hm-row .hm-copy')
            page.locator('#history-menu .hm-row', has_text='r1').locator('.hm-copy').click()
            page.wait_for_selector('#hist-link-dialog[open] #hist-link-list[data-ready="1"] button')
            zh = page.inner_text('#hist-link-dialog')
            shown = page.evaluate("""() => ({
              sub: tr('c.histLinkSub', {rev:'r1'}),
              lan: tr('c.ppLan'),
              local: tr('c.ppLocal'),
              current: tr('c.ppThisPage'),
              tail: tr('c.ppTailscale'),
              copied: tr('c.histLinkCopied', {rev:'r1'})
            })""")
            self.assertIn(shown['sub'], zh)
            self.assertIn(shown['lan'], zh)
            self.assertIn(shown['local'], zh)
            self.assertIn(shown['current'], zh)
            self.assertIn(shown['tail'], zh)
            self.assertNotEqual(shown['lan'], 'LAN')
            page.locator('#hist-link-list .hl-opt[data-url="%s"]' % lan).click()
            page.wait_for_selector('#hist-handoff-dialog[open]')
            page.locator('#hist-handoff-copy-link').click()
            self.assertEqual(self.copied(page), lan)
            self.assertEqual(page.inner_text('#toast'), shown['copied'])
            self.assertNotIn('/agent.md', page.locator('#hist-handoff-text').input_value())
            self.assertIn('DESIGN.md', page.locator('#hist-handoff-text').input_value())
            self.assertEqual(page.errors, [])
        finally:
            self.cli('lang', 'auto')

    def test_history_handoff_modal_live_and_snapshot(self):
        self.cli('lang', 'en')
        page = self.open()
        page.click('#history')
        page.wait_for_selector('#history-menu .hm-row .hm-copy')
        page.locator('#history-menu .hm-row').filter(has=page.locator('#history-live')).locator('.hm-copy').click()
        page.wait_for_selector('#hist-link-dialog[open] #hist-link-list[data-ready="1"] button')
        live_url = page.locator('#hist-link-list .hl-opt').first.get_attribute('data-url')
        self.assertEqual(live_url, self.url + '/')
        page.locator('#hist-link-list .hl-opt').first.click()
        page.wait_for_selector('#hist-handoff-dialog[open]')
        self.assertEqual(page.locator('#hist-handoff-url').inner_text().strip(), live_url)
        live_text = page.locator('#hist-handoff-text').input_value()
        origin = self.url.split('/c/')[0]
        self.assertIn(origin + '/agent.md', live_text)
        self.assertIn(live_url, live_text)
        page.locator('#hist-handoff-copy-link').click()
        self.assertEqual(self.copied(page), live_url)
        edited = 'Edited live handoff ' + live_url
        page.locator('#hist-handoff-text').fill(edited)
        page.locator('#hist-handoff-copy-instruction').click()
        self.assertEqual(self.copied(page, 2), edited)
        page.locator('#hist-handoff-back').click()
        page.wait_for_selector('#hist-link-dialog[open] #hist-link-list .hl-opt')
        page.locator('#hist-link-close').click()
        page.wait_for_function("!document.getElementById('hist-link-dialog').open")
        page.keyboard.press('Escape')
        page.wait_for_function("document.getElementById('history-menu').hidden")
        page.click('#history')
        page.wait_for_selector('#history-menu .hm-row .hm-copy')
        page.locator('#history-menu .hm-row', has_text='r1').locator('.hm-copy').click()
        page.wait_for_selector('#hist-link-dialog[open] #hist-link-list[data-ready="1"] button')
        snap_url = page.locator('#hist-link-list .hl-opt').first.get_attribute('data-url')
        self.assertEqual(snap_url, self.url + '/?rev=r1')
        page.locator('#hist-link-list .hl-opt').first.click()
        page.wait_for_selector('#hist-handoff-dialog[open]')
        snap_text = page.locator('#hist-handoff-text').input_value()
        self.assertNotIn('/agent.md', snap_text)
        self.assertIn('DESIGN.md', snap_text)
        self.assertIn(snap_url, snap_text)
        page.locator('#hist-handoff-copy-instruction').click()
        self.assertEqual(self.copied(page, 3), snap_text)
        page.locator('#hist-handoff-close').click()
        self.assertEqual(page.errors, [])

        self.cli('lang', 'zh')
        self.addCleanup(self.cli, 'lang', 'en')
        zh = self.open(locale='zh-CN')
        zh.click('#history')
        zh.wait_for_selector('#history-menu .hm-row .hm-copy')
        zh.locator('#history-menu .hm-row').filter(has=zh.locator('#history-live')).locator('.hm-copy').click()
        zh.wait_for_selector('#hist-link-dialog[open] #hist-link-list[data-ready="1"] button')
        zh.locator('#hist-link-list .hl-opt').first.click()
        zh.wait_for_selector('#hist-handoff-dialog[open]')
        zh_live = zh.locator('#hist-handoff-text').input_value()
        self.assertIn('/agent.md', zh_live)
        zh_live_url = zh.locator('#hist-handoff-url').inner_text().strip()
        zh_origin = self.url.split('/c/')[0]
        self.assertEqual(zh_live, DICT['zh']['c.handoffLive'].replace('{agent}', zh_origin + '/agent.md').replace('{url}', zh_live_url))
        zh.locator('#hist-handoff-close').click()
        zh.wait_for_function("!document.getElementById('hist-handoff-dialog').open")
        zh.keyboard.press('Escape')
        zh.wait_for_function("document.getElementById('history-menu').hidden")
        zh.click('#history')
        zh.wait_for_selector('#history-menu .hm-row .hm-copy')
        zh.locator('#history-menu .hm-row', has_text='r1').locator('.hm-copy').click()
        zh.wait_for_selector('#hist-link-dialog[open] #hist-link-list[data-ready="1"] button')
        zh.locator('#hist-link-list .hl-opt').first.click()
        zh.wait_for_selector('#hist-handoff-dialog[open]')
        zh_snap = zh.locator('#hist-handoff-text').input_value()
        self.assertNotIn('/agent.md', zh_snap)
        self.assertIn('DESIGN.md', zh_snap)
        self.assertEqual(zh.errors, [])

    def test_phone_page_is_unchanged(self):
        context = self.browser.new_context(locale='en-US', viewport={'width': 390, 'height': 800})
        self.addCleanup(context.close)
        m = context.new_page()
        m.goto(self.url + '/m/')
        m.wait_for_selector('#m-phone')
        self.assertEqual(m.locator('.frame-ref, .frame-preview, .frame-actions, #flow-copy-ref').count(), 0)


if __name__ == '__main__':
    unittest.main(verbosity=2)
