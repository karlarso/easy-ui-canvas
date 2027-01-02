#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Headless-browser check for clipboard copy on a non-secure origin (plain HTTP, not localhost).
The page is opened on loopback, then window.isSecureContext is forced to false so the UI takes the
textarea + execCommand('copy') fallback. Copy link / Copy instruction in the two-step handoff modal
must update the real clipboard, including while the first address dialog is closed. Comment copy and
Mobile preview copy are checked on the same fallback path. Needs playwright and Chromium/Chrome;
skips itself otherwise. Run: python3 tests/browser_clipboard_fallback.py"""
import json
import os
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_server  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
DICT = json.loads((ROOT / 'assets' / 'i18n.json').read_text(encoding='utf-8'))

try:
    from playwright.sync_api import sync_playwright
except ImportError:
    print('SKIP: playwright is not installed (optional)')
    sys.exit(0)

INSECURE = r'''
Object.defineProperty(window, 'isSecureContext', {configurable: true, get: () => false});
window.__copied = [];
document.addEventListener('copy', e => {
  const t = e.target;
  window.__copied.push({
    text: t && typeof t.value === 'string' ? t.value.slice(t.selectionStart, t.selectionEnd) : String(getSelection()),
    inOpenDialog: !!(t && t.closest && t.closest('dialog[open]')),
    parent: t && t.parentElement ? (t.parentElement.id || t.parentElement.tagName) : ''
  });
}, true);
'''
SENTINEL = 'SENTINEL-CLIPBOARD-BEFORE-COPY'


class ClipboardFallbackBrowser(test_server.ServerTest):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.cli('lang', 'en')
        cls.created_canvas = json.loads(cls.cli('new', '--name', 'Clipboard fallback', '--from', 'example-en'))
        cls.cid = cls.created_canvas['id']
        cls.canvas_page = cls.list_url + '/c/' + cls.cid + '/'
        cls.cli('snapshot', '--canvas', cls.cid)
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

    def open_insecure(self, url, width=1100, height=800):
        context = self.browser.new_context(locale='en-US', viewport={'width': width, 'height': height})
        context.grant_permissions(['clipboard-read', 'clipboard-write'])
        context.add_init_script(INSECURE)
        page = context.new_page()
        page.errors = []
        page.on('pageerror', lambda error: page.errors.append(str(error)))
        page.on('console', lambda msg: page.errors.append(msg.text) if msg.type == 'error' else None)
        self.addCleanup(context.close)
        page.goto(url, wait_until='networkidle')
        self.assertFalse(page.evaluate('window.isSecureContext'))
        return page

    def seed_clipboard(self, page):
        page.evaluate('text => navigator.clipboard.writeText(text)', SENTINEL)
        self.assertEqual(page.evaluate('() => navigator.clipboard.readText()'), SENTINEL)
        page.evaluate('window.__copied = []')

    def assert_copied(self, page, expected, dialog_id=None):
        page.wait_for_function('() => window.__copied.length > 0')
        last = page.evaluate('window.__copied[window.__copied.length - 1]')
        self.assertEqual(last['text'], expected, last)
        if dialog_id:
            self.assertTrue(last['inOpenDialog'], last)
            self.assertEqual(last['parent'], dialog_id, last)
        self.assertEqual(page.evaluate('() => navigator.clipboard.readText()'), expected)
        self.assertNotEqual(expected, SENTINEL)

    def test_list_handoff_copy_updates_clipboard_when_insecure(self):
        page = self.open_insecure(self.list_url + '/')
        page.wait_for_selector('#rows tr[data-id]', state='attached')
        page.locator('#agent-copy').click()
        page.locator('#agent-copy-dialog').wait_for(state='visible')
        page.wait_for_function('() => document.querySelectorAll("#agent-copy-list button").length > 0')
        url = page.locator('#agent-copy-list button').first.locator('.agent-copy-url').inner_text().strip()
        page.locator('#agent-copy-list button').first.click()
        page.wait_for_function('() => !document.getElementById("agent-copy-dialog").open && document.getElementById("agent-handoff-dialog").open')
        self.assertFalse(page.evaluate('document.getElementById("agent-copy-dialog").open'))
        self.seed_clipboard(page)
        page.locator('#agent-handoff-copy-link').click()
        page.wait_for_function('() => document.getElementById("agent-handoff-copy-link").textContent.trim() === %s' % json.dumps(DICT['en']['c.copied1']))
        self.assertEqual(page.locator('#agent-handoff-status').inner_text().strip(), '')
        self.assert_copied(page, url, 'agent-handoff-dialog')
        edited = 'Please follow the edited handoff for ' + url
        page.locator('#agent-handoff-text').fill(edited)
        self.seed_clipboard(page)
        page.locator('#agent-handoff-copy-instruction').click()
        page.wait_for_function('() => document.getElementById("agent-handoff-copy-instruction").textContent.trim() === %s' % json.dumps(DICT['en']['c.copied1']))
        self.assertEqual(page.locator('#agent-handoff-status').inner_text().strip(), '')
        self.assert_copied(page, edited, 'agent-handoff-dialog')
        self.assertEqual(page.errors, [])

    def test_canvas_handoff_comment_and_preview_copy_when_insecure(self):
        page = self.open_insecure(self.canvas_page, width=1440, height=900)
        page.wait_for_selector('#board>.frame', state='attached')
        page.click('#history')
        page.wait_for_selector('#history-menu .hm-copy')
        page.locator('#history-menu .hm-copy').first.click()
        page.wait_for_selector('#hist-link-dialog[open] #hist-link-list .hl-opt')
        link = page.locator('#hist-link-list .hl-opt').first.get_attribute('data-url')
        page.locator('#hist-link-list .hl-opt').first.click()
        page.wait_for_selector('#hist-handoff-dialog[open]')
        self.assertFalse(page.evaluate('document.getElementById("hist-link-dialog").open'))
        self.seed_clipboard(page)
        page.locator('#hist-handoff-copy-link').click()
        page.wait_for_function('() => document.getElementById("hist-handoff-copy-link").textContent.trim() === "Copied"')
        self.assertEqual(page.locator('#hist-handoff-status').inner_text().strip(), '')
        self.assert_copied(page, link, 'hist-handoff-dialog')
        instruction = page.locator('#hist-handoff-text').input_value()
        self.seed_clipboard(page)
        page.locator('#hist-handoff-copy-instruction').click()
        page.wait_for_function('() => document.getElementById("toast").textContent.length > 0')
        self.assert_copied(page, instruction, 'hist-handoff-dialog')
        page.locator('#hist-handoff-close').click()
        page.wait_for_function('() => !document.getElementById("hist-handoff-dialog").open')
        page.keyboard.press('Escape')

        page.click('#annotate')
        target = page.locator('#board [data-comment]').first
        target.click()
        page.wait_for_selector('#comment-text')
        page.fill('#comment-text', 'clipboard fallback comment')
        page.click('#save')
        page.click('#open-comments')
        page.wait_for_selector('.copy-comment', state='visible')
        self.seed_clipboard(page)
        page.locator('.copy-comment').first.click()
        page.wait_for_function('() => window.__copied.length > 0')
        copied_comment = page.evaluate('() => navigator.clipboard.readText()')
        self.assertIn('clipboard fallback comment', copied_comment)
        self.assertNotEqual(copied_comment, SENTINEL)
        self.assertEqual(page.evaluate('window.__copied[window.__copied.length-1].text'), copied_comment)

        page.click('#phone-preview')
        page.wait_for_selector('#phone-preview-dialog[open] #pp-url')
        preview = page.locator('#pp-url').input_value()
        self.seed_clipboard(page)
        page.click('#pp-copy')
        page.wait_for_function('() => document.getElementById("pp-copy").textContent === %s' % json.dumps(DICT['en']['c.copied1']))
        self.assert_copied(page, preview, 'phone-preview-dialog')
        self.assertEqual(page.errors, [])


if __name__ == '__main__':
    unittest.main(verbosity=2)
