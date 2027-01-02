#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Headless-browser check for archived canvas read-only viewing.
Archived list titles open /c/<id>/, Mobile preview works, the canvas banner and hidden write
controls appear, C/V are blocked, ?rev= merges the banner, and restore brings writes back.
Needs playwright and Chromium/Chrome; skips otherwise.
Run: python3 tests/browser_archived.py"""
import json
import os
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_server import ServerTest, http  # noqa: E402
from lazy_helpers import show_all  # noqa: E402

try:
    from playwright.sync_api import sync_playwright
except ImportError:
    print('SKIP: playwright is not installed (optional)')
    sys.exit(0)


class ArchivedBrowser(ServerTest):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.cli('lang', 'en')
        cls.archived = json.loads(cls.cli('new', '--name', 'Archived Board'))
        cls.archived_id = cls.archived['id']
        cls.archived_url = cls.list_url + '/c/' + cls.archived_id
        origin = {'Origin': cls.list_url}
        status, body = http(cls.archived_url + '/api/comments', 'POST', {
            'project_id': json.loads(http(cls.archived_url + '/api/project')[1])['id'],
            'revision': 'v1',
            'client_id': 'archived-e2e-1',
            'target': 'home--screen',
            'text': 'Keep this comment',
        }, origin)
        if status not in (200, 201):
            # example projects may use a different first frame id
            project = json.loads(http(cls.archived_url + '/api/project')[1])
            frame = project['frames'][0]['id']
            status, body = http(cls.archived_url + '/api/comments', 'POST', {
                'project_id': project['id'],
                'revision': project['revision'],
                'client_id': 'archived-e2e-1',
                'target': frame + '--screen',
                'text': 'Keep this comment',
            }, origin)
        if status not in (200, 201):
            raise RuntimeError('could not seed comment: %s %s' % (status, body))
        cls.cli('snapshot', '--canvas', cls.archived_id)
        cls.cli('remove', '--canvas', cls.archived_id, '--yes')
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

    def page(self, width=1280, height=800):
        context = self.browser.new_context(locale='en-US', viewport={'width': width, 'height': height})
        page = context.new_page()
        page.errors = []
        page.on('pageerror', lambda error: page.errors.append(str(error)))
        page.on('console', lambda msg: page.errors.append(msg.text) if msg.type == 'error' else None)
        self.addCleanup(context.close)
        return page

    def test_archived_list_and_readonly_canvas(self):
        page = self.page()
        page.goto(self.list_url + '/')
        page.locator('#view-archived').click()
        page.wait_for_selector('#rows tr[data-id="%s"]' % self.archived_id)
        row = page.locator('#rows tr[data-id="%s"]' % self.archived_id)
        self.assertTrue(row.locator('.name a').get_attribute('href').endswith('/c/%s/' % self.archived_id))
        preview = row.locator('a.mlink', has_text='Mobile preview')
        self.assertEqual(preview.count(), 1)
        self.assertTrue(preview.get_attribute('href').endswith('/c/%s/m/' % self.archived_id))
        self.assertEqual(row.locator('.rlink', has_text='Rename').count(), 0)
        self.assertEqual(row.locator('button', has_text='Restore').count(), 1)
        self.assertEqual(row.locator('.more-btn').count(), 0)
        self.assertEqual(row.locator('button', has_text='Rename').count(), 0)

        page.goto(self.archived_url + '/?load=all')
        page.wait_for_selector('#history-banner:not([hidden])')
        self.assertIn('Archived (read-only)', page.locator('#history-banner').inner_text())
        self.assertEqual(page.locator('#history-banner button', has_text='Restore').count(), 0)
        show_all(page)
        for selector in ('#brand-rename', '#annotate', '#annotate-point', '#annotate-box',
                         '#copy-feedback', '#export', '#bulk-all', '#bulk-clear',
                         '#bulk-delete'):
            self.assertTrue(page.locator(selector).is_hidden(), selector)
        page.keyboard.press('c')
        self.assertFalse(page.evaluate('() => document.body.classList.contains("comment-mode")'))
        page.keyboard.press('v')
        self.assertFalse(page.evaluate('() => document.body.classList.contains("box-select")'))
        page.locator('#open-comments').click()
        page.wait_for_selector('#comment-list .comment-card')
        self.assertEqual(page.locator('#comment-list .comment-check').count(), 0)
        self.assertEqual(page.locator('#comment-list select').count(), 0)
        self.assertEqual(page.locator('#comment-list button', has_text='Edit').count(), 0)
        self.assertEqual(page.locator('#comment-list button', has_text='Delete').count(), 0)
        self.assertGreater(page.locator('#comment-list button.copy-comment', has_text='Copy').count(), 0)
        self.assertGreater(page.locator('#comment-list .locate').count(), 0)
        self.assertEqual(page.locator('#comment-filter').count(), 0)
        self.assertEqual(page.locator('#comment-list select').count(), 0)
        self.assertTrue(page.locator('#history').is_visible())
        page.locator('#canvas-more').click()
        self.assertTrue(page.locator('#export-ui').is_visible())
        page.keyboard.press('Escape')
        self.assertTrue(page.locator('#phone-preview').is_visible())

        page.goto(self.archived_url + '/?rev=v1&load=all')
        page.wait_for_function('() => document.getElementById("history-banner") && document.getElementById("history-banner").innerText.includes("History version")')
        banner = page.locator('#history-banner').inner_text()
        self.assertIn('Archived', banner)
        self.assertIn('History version', banner)
        self.assertIn('read-only', banner)
        self.assertIn('Back to archived latest', page.locator('#history-back').inner_text())
        page.locator('#history-back').click()
        page.wait_for_function('() => !new URLSearchParams(location.search).has("rev")')
        self.assertIn('Archived (read-only)', page.locator('#history-banner').inner_text())
        self.assertTrue(page.locator('#annotate').is_hidden())

        mobile = self.page(390, 844)
        mobile.goto(self.archived_url + '/m/')
        mobile.wait_for_selector('body')
        self.assertEqual(mobile.errors, [])

        self.cli('restore', '--canvas', self.archived_id)
        page.goto(self.archived_url + '/?load=all')
        page.wait_for_selector('#annotate')
        self.assertTrue(page.locator('#annotate').is_visible())
        self.assertTrue(page.locator('#brand-rename').is_hidden())
        page.locator('#canvas-more').click()
        self.assertTrue(page.locator('#more-rename').is_visible())
        self.assertTrue(page.locator('#history-banner').is_hidden())
        self.assertEqual(page.errors, [])


if __name__ == '__main__':
    unittest.main(verbosity=2)
