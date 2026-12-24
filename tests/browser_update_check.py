#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Headless-browser check for the list-page update badge.
Needs playwright and Chromium/Chrome; skips itself otherwise.
Run: python3 tests/browser_update_check.py"""
import json
import os
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_server import ServerTest  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
DICT = json.loads((ROOT / 'assets' / 'i18n.json').read_text(encoding='utf-8'))

try:
    from playwright.sync_api import sync_playwright
except ImportError:
    print('SKIP: playwright is not installed (optional)')
    sys.exit(0)

UPDATE = {
    'current': '1.0.0',
    'latest': '1.1.0',
    'has_update': True,
    'release_url': 'https://github.com/karlarso/easy-ui-canvas/releases/tag/v1.1.0',
    'checked_at': '2026-12-23T00:00:00+00:00',
}
NO_UPDATE = {
    'current': '1.0.0',
    'latest': '1.0.0',
    'has_update': False,
    'release_url': None,
    'checked_at': '2026-12-23T00:00:00+00:00',
}


class UpdateCheckBrowser(ServerTest):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.cli('lang', 'en')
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

    def open_list(self, width, height, handler, locale='en-US'):
        context = self.browser.new_context(locale=locale, viewport={'width': width, 'height': height})
        page = context.new_page()
        page.errors = []
        page.on('pageerror', lambda error: page.errors.append(str(error)))
        self.addCleanup(context.close)
        page.route('**/api/update-check', handler)
        page.goto(self.list_url + '/', wait_until='networkidle')
        page.wait_for_selector('#rows tr[data-id]', state='attached')
        page.wait_for_selector('#app-version:not([hidden])')
        return page

    def fulfill(self, payload):
        body = json.dumps(payload)

        def handler(route):
            route.fulfill(status=200, content_type='application/json', body=body)

        return handler

    def assert_no_overflow(self, page):
        overflow = page.evaluate('''() => {
          const doc = document.documentElement, body = document.body;
          return doc.scrollWidth <= doc.clientWidth + 1 && body.scrollWidth <= body.clientWidth + 1;
        }''')
        self.assertTrue(overflow, 'page is wider than the viewport')

    def assert_badge_layout(self, page):
        layout = page.evaluate('''() => {
          const badge = document.querySelector('#app-update');
          const version = document.querySelector('#app-version').getBoundingClientRect();
          const update = badge.getBoundingClientRect();
          const lang = document.querySelector('.lang').getBoundingClientRect();
          const repo = document.querySelector('#github-repo').getBoundingClientRect();
          const sameLine = Math.abs((version.top + version.height / 2) - (update.top + update.height / 2)) < 10;
          const afterVersion = update.left >= version.right - 1;
          const clearOfLang = update.bottom <= lang.top + 0.5 || lang.bottom <= update.top + 0.5
            || update.right <= lang.left + 0.5 || lang.right <= update.left + 0.5;
          const clearOfRepo = update.bottom <= repo.top + 0.5 || repo.bottom <= update.top + 0.5
            || update.right <= repo.left + 0.5 || repo.right <= update.left + 0.5;
          return {sameLine, afterVersion, clearOfLang, clearOfRepo, hidden: badge.hidden,
                  target: badge.getAttribute('target'), rel: badge.getAttribute('rel'),
                  href: badge.getAttribute('href'), text: badge.innerText.trim()};
        }''')
        self.assertFalse(layout['hidden'])
        self.assertTrue(layout['sameLine'], 'update badge should stay on the version line')
        self.assertTrue(layout['afterVersion'], 'update badge should sit beside the version')
        self.assertTrue(layout['clearOfLang'], 'update badge overlaps the language control')
        self.assertTrue(layout['clearOfRepo'], 'update badge overlaps the GitHub link')
        self.assertEqual(layout['target'], '_blank')
        self.assertIn('noopener', layout['rel'])
        self.assertIn('noreferrer', layout['rel'])
        self.assertEqual(layout['href'], UPDATE['release_url'])
        self.assert_no_overflow(page)
        return layout

    def test_desktop_badge_opens_release_in_a_new_tab(self):
        page = self.open_list(1100, 800, self.fulfill(UPDATE))
        page.wait_for_selector('#app-update:not([hidden])')
        layout = self.assert_badge_layout(page)
        self.assertEqual(layout['text'], 'Update v1.1.0 ↗')
        self.assertEqual(page.errors, [])

    def test_narrow_badge_uses_compact_label(self):
        for width, height in ((390, 844), (320, 700)):
            page = self.open_list(width, height, self.fulfill(UPDATE))
            page.wait_for_selector('#app-update:not([hidden])')
            layout = self.assert_badge_layout(page)
            self.assertEqual(layout['text'], 'Update ↗')
            self.assertEqual(page.errors, [])

    def test_chinese_badge_text(self):
        self.cli('lang', 'zh')
        self.addCleanup(self.cli, 'lang', 'en')
        page = self.open_list(1100, 800, self.fulfill(UPDATE), locale='zh-CN')
        page.wait_for_selector('#app-update:not([hidden])')
        self.assertEqual(page.locator('#app-update').inner_text().strip(),
                         DICT['zh']['l.update'].replace('{version}', '1.1.0'))
        page = self.open_list(390, 844, self.fulfill(UPDATE), locale='zh-CN')
        page.wait_for_selector('#app-update:not([hidden])')
        self.assertEqual(page.locator('#app-update').inner_text().strip(), DICT['zh']['l.updateShort'])

    def test_no_badge_when_current_or_check_fails(self):
        page = self.open_list(1100, 800, self.fulfill(NO_UPDATE))
        page.wait_for_timeout(300)
        self.assertTrue(page.locator('#app-update').is_hidden())
        self.assertEqual(page.locator('#msg').inner_text().strip(), '')

        def fail_500(route):
            route.fulfill(status=500, content_type='text/plain', body='nope')

        page = self.open_list(1100, 800, fail_500)
        page.wait_for_timeout(300)
        self.assertTrue(page.locator('#app-update').is_hidden())
        self.assertEqual(page.locator('#msg').inner_text().strip(), '')

        def abort(route):
            route.abort()

        page = self.open_list(390, 844, abort)
        page.wait_for_timeout(300)
        self.assertTrue(page.locator('#app-update').is_hidden())
        self.assertEqual(page.locator('#msg').inner_text().strip(), '')
        self.assert_no_overflow(page)


if __name__ == '__main__':
    unittest.main(verbosity=2)
