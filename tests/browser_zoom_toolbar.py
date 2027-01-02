#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Optional headless-browser test: canvas zoom must not scale the toolbar.
Checks zoom buttons, the zoom menu, and Ctrl+wheel on the stage, an artboard, and the toolbar.
The toolbar box stays the same, the canvas scale changes, and Ctrl+wheel is defaultPrevented
in both Tile and Flow. Needs Playwright and Chromium/Chrome; skips itself otherwise.
Run: python3 tests/browser_zoom_toolbar.py"""
import json
import os
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_server  # noqa: E402

try:
    from playwright.sync_api import sync_playwright
except ImportError:
    print('SKIP: playwright is not installed (optional)')
    sys.exit(0)


class ZoomToolbar(test_server.ServerTest):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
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
        created = json.loads(cls.cli('new', '--name', 'Zoom toolbar'))
        cls.url = created['url'].rstrip('/')

    def setUp(self):
        super().setUp()
        self.context = self.browser.new_context(locale='en-US', viewport={'width': 1280, 'height': 800})
        self.addCleanup(self.context.close)
        self.page = self.context.new_page()
        self.page.errors = []
        self.page.on('pageerror', lambda error: self.page.errors.append(str(error)))
        self.page.on('console', lambda msg: self.page.errors.append(msg.text) if msg.type == 'error' else None)

    def open_canvas(self, width=1280, height=800):
        if self.page.viewport_size != {'width': width, 'height': height}:
            self.context.close()
            self.context = self.browser.new_context(locale='en-US', viewport={'width': width, 'height': height})
            self.addCleanup(self.context.close)
            self.page = self.context.new_page()
            self.page.errors = []
            self.page.on('pageerror', lambda error: self.page.errors.append(str(error)))
            self.page.on('console', lambda msg: self.page.errors.append(msg.text) if msg.type == 'error' else None)
        self.page.goto(self.url + '/?load=all')
        self.page.wait_for_selector('#board>.frame')
        self.page.wait_for_function("document.getElementById('zoom-value').textContent !== ''")

    def chrome(self):
        return self.page.evaluate("""()=>{
          const tb=document.querySelector('.toolbar').getBoundingClientRect();
          const foot=document.getElementById('canvas-foot');
          const pill=document.getElementById('canvas-pill');
          return {
            tbH: tb.height, tbW: tb.width, tbTop: tb.top,
            zoom: document.getElementById('zoom-value').textContent,
            scale: visualViewport ? visualViewport.scale : 1,
            footH: foot && !foot.hidden ? foot.getBoundingClientRect().height : null,
            pillH: pill && !pill.hidden ? pill.getBoundingClientRect().height : null
          };
        }""")

    def ctrl_wheel(self, x, y):
        return self.page.evaluate("""([x,y])=>{
          const target=document.elementFromPoint(x,y) || document.getElementById('viewport');
          const ev=new WheelEvent('wheel',{bubbles:true,cancelable:true,ctrlKey:true,deltaY:-80,clientX:x,clientY:y});
          target.dispatchEvent(ev);
          return ev.defaultPrevented;
        }""", [x, y])

    def assert_toolbar_locked(self, before, after, label):
        self.assertAlmostEqual(before['tbH'], after['tbH'], places=1, msg=label + ' toolbar height')
        self.assertAlmostEqual(before['tbW'], after['tbW'], places=1, msg=label + ' toolbar width')
        self.assertAlmostEqual(before['tbTop'], after['tbTop'], places=1, msg=label + ' toolbar top')
        self.assertEqual(after['scale'], 1, label + ' page scale')
        if before['footH'] is not None:
            self.assertAlmostEqual(before['footH'], after['footH'], places=1, msg=label + ' bottom bar')
        if before['pillH'] is not None:
            self.assertAlmostEqual(before['pillH'], after['pillH'], places=1, msg=label + ' pill')

    def test_zoom_controls_and_ctrl_wheel_keep_the_toolbar_locked(self):
        self.open_canvas()
        before = self.chrome()
        self.page.click('#zoom-in')
        self.page.wait_for_timeout(100)
        after_btn = self.chrome()
        self.assertNotEqual(before['zoom'], after_btn['zoom'])
        self.assert_toolbar_locked(before, after_btn, 'zoom in')

        self.page.click('#zoom-trigger')
        self.page.click('#zoom-menu [data-zoom="actual"]')
        self.page.wait_for_function("document.getElementById('zoom-value').textContent==='100%'")
        self.assert_toolbar_locked(before, self.chrome(), 'zoom menu 100%')

        stage = self.page.evaluate("""()=>{const r=document.getElementById('viewport').getBoundingClientRect();return [r.left+r.width/2, r.top+40]}""")
        zoom_before = self.chrome()['zoom']
        self.assertTrue(self.ctrl_wheel(stage[0], stage[1]), 'Ctrl+wheel on the stage must be cancelled')
        self.page.wait_for_timeout(50)
        after_stage = self.chrome()
        self.assertNotEqual(zoom_before, after_stage['zoom'])
        self.assert_toolbar_locked(before, after_stage, 'ctrl wheel stage')

        phone = self.page.locator('#board>.frame .phone').first.bounding_box()
        zoom_before = self.chrome()['zoom']
        self.assertTrue(self.ctrl_wheel(phone['x'] + phone['width'] / 2, phone['y'] + 24), 'Ctrl+wheel on an artboard must be cancelled')
        self.page.wait_for_timeout(50)
        after_phone = self.chrome()
        self.assertNotEqual(zoom_before, after_phone['zoom'])
        self.assert_toolbar_locked(before, after_phone, 'ctrl wheel artboard')

        zoom_before = self.chrome()['zoom']
        self.assertTrue(self.ctrl_wheel(180, 24), 'Ctrl+wheel on the toolbar must be cancelled')
        self.page.wait_for_timeout(50)
        after_bar = self.chrome()
        self.assertNotEqual(zoom_before, after_bar['zoom'])
        self.assert_toolbar_locked(before, after_bar, 'ctrl wheel toolbar')
        self.assertEqual(self.page.errors, [])

    def test_flow_ctrl_wheel_is_cancelled_and_narrow_chrome_stays_put(self):
        self.open_canvas()
        self.page.click('#view-flow')
        self.page.wait_for_selector('body.flow-mode')
        before = self.chrome()
        self.assertTrue(self.ctrl_wheel(400, 360), 'Flow Ctrl+wheel must be cancelled so the page does not zoom')
        self.page.wait_for_timeout(50)
        after = self.chrome()
        self.assertEqual(before['zoom'], after['zoom'])
        self.assert_toolbar_locked(before, after, 'flow ctrl wheel')

        self.open_canvas(390, 844)
        before = self.chrome()
        self.assertTrue(before['footH'] and before['pillH'], before)
        stage = self.page.evaluate("""()=>{const r=document.getElementById('viewport').getBoundingClientRect();return [r.left+r.width/2, r.top+80]}""")
        zoom_before = before['zoom']
        self.assertTrue(self.ctrl_wheel(stage[0], stage[1]))
        self.page.wait_for_timeout(50)
        after = self.chrome()
        self.assertNotEqual(zoom_before, after['zoom'])
        self.assert_toolbar_locked(before, after, 'narrow ctrl wheel')
        self.assertEqual(self.page.errors, [])

    def test_comments_panel_keeps_phones_clear_of_the_minimap(self):
        self.open_canvas()
        self.page.click('#open-comments')
        self.page.wait_for_timeout(200)
        overlap = self.page.evaluate("""()=>{
          const mm=document.getElementById('minimap').getBoundingClientRect();
          const panel=document.getElementById('comments').getBoundingClientRect();
          return [...document.querySelectorAll('#board>.frame .phone')].filter(ph=>{
            const r=ph.getBoundingClientRect();
            const hitMap=!(r.right<mm.left||r.left>mm.right||r.bottom<mm.top||r.top>mm.bottom);
            const hitPanel=r.right>panel.left+2&&r.left<panel.right;
            return hitMap||hitPanel;
          }).map(ph=>ph.closest('.frame').dataset.frameId);
        }""")
        self.assertEqual(overlap, [], overlap)
        titles = self.page.evaluate("""()=>[...document.querySelectorAll('#board>.frame .frame-title')].filter(t=>{
          const r=t.getBoundingClientRect(), v=document.getElementById('viewport').getBoundingClientRect();
          return r.bottom>v.top+2 && r.top<v.top-1;
        }).length""")
        self.assertEqual(titles, 0, 'frame titles must stay inside the canvas after the comments panel opens')
        self.page.click('#close-comments')
        self.page.wait_for_timeout(150)
        self.assertEqual(self.page.errors, [])


if __name__ == '__main__':
    unittest.main()
