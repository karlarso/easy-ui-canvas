#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Headless-browser check for the canvas list: a table when wide, cards at 390 and 320.
Needs `pip install playwright` and a Chromium/Chrome (env UIC_CHROME=/path/to/chrome); skips itself otherwise.
Run: python3 tests/browser_list_layout.py"""
import json
import os
import re
import sys
import tempfile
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


class ListLayoutBrowser(ServerTest):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.cli('lang', 'en')
        cls.paused = json.loads(cls.cli('new', '--name', 'Paused'))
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

    def open_list(self, width, height):
        context = self.browser.new_context(locale='en-US', viewport={'width': width, 'height': height})
        page = context.new_page()
        page.errors = []
        page.on('pageerror', lambda error: page.errors.append(str(error)))
        page.on('console', lambda msg: page.errors.append(msg.text) if msg.type == 'error' else None)
        self.addCleanup(context.close)
        page.goto(self.list_url + '/', wait_until='networkidle')
        page.wait_for_selector('#rows tr[data-id]', state='attached')
        if width <= 700:
            page.wait_for_selector('.card')
        else:
            page.wait_for_selector('#table')
        return page

    def assert_no_overflow(self, page):
        overflow = page.evaluate('''() => {
          const doc = document.documentElement, body = document.body;
          return doc.scrollWidth <= doc.clientWidth + 1 && body.scrollWidth <= body.clientWidth + 1;
        }''')
        self.assertTrue(overflow, 'page is wider than the viewport')

    def assert_header_clear(self, page):
        overlap = page.evaluate('''() => {
          const h1 = document.querySelector('h1').getBoundingClientRect();
          const lang = document.querySelector('.lang').getBoundingClientRect();
          const repo = document.querySelector('#github-repo').getBoundingClientRect();
          const tools = document.querySelector('.head-tools').getBoundingClientRect();
          const overlaps = (a, b) => !(a.bottom <= b.top + 0.5 || b.bottom <= a.top + 0.5 || a.right <= b.left + 0.5 || b.right <= a.left + 0.5);
          return overlaps(h1, lang) || overlaps(h1, repo) || overlaps(lang, repo)
            || repo.left < tools.left - 1 || repo.right > tools.right + 1
            || Math.abs((lang.top + lang.height / 2) - (repo.top + repo.height / 2)) > 8;
        }''')
        self.assertFalse(overlap, 'header title, language control and GitHub link overlap or wrap')
        self.assert_github_link(page)

    def assert_github_link(self, page):
        link = page.locator('#github-repo')
        self.assertEqual(link.get_attribute('href'), 'https://github.com/karlarso/easy-ui-canvas')
        self.assertEqual(link.get_attribute('target'), '_blank')
        self.assertEqual(link.get_attribute('rel'), 'noopener noreferrer')
        self.assertEqual(link.locator('svg').count(), 1)
        label = DICT['zh' if page.evaluate('() => document.documentElement.lang') == 'zh-CN' else 'en']['l.githubRepo']
        self.assertEqual(link.get_attribute('aria-label'), label)
        self.assertEqual(link.get_attribute('title'), label)
        layout = page.evaluate('''() => {
          const repo = document.querySelector('#github-repo').getBoundingClientRect();
          const lang = document.querySelector('.lang').getBoundingClientRect();
          const select = document.querySelector('#lang-select').getBoundingClientRect();
          const bar = document.querySelector('.head-bar').getBoundingClientRect();
          const version = document.querySelector('#app-version');
          const update = document.querySelector('#app-update');
          const versionBox = version && !version.hidden ? version.getBoundingClientRect() : null;
          const updateBox = update && !update.hidden ? update.getBoundingClientRect() : null;
          const overlaps = (a, b) => !(a.bottom <= b.top + 0.5 || b.bottom <= a.top + 0.5 || a.right <= b.left + 0.5 || b.right <= a.left + 0.5);
          return {
            afterLang: repo.left >= lang.right - 1,
            sameRow: Math.abs((select.top + select.height / 2) - (repo.top + repo.height / 2)) < 8,
            heightMatch: Math.abs(repo.height - select.height) < 6,
            insideBar: repo.right <= bar.right + 1 && repo.left >= bar.left - 1,
            clearVersion: !versionBox || !overlaps(repo, versionBox),
            clearUpdate: !updateBox || !overlaps(repo, updateBox)
          };
        }''')
        self.assertTrue(layout['afterLang'], layout)
        self.assertTrue(layout['sameRow'], layout)
        self.assertTrue(layout['heightMatch'], layout)
        self.assertTrue(layout['insideBar'], layout)
        self.assertTrue(layout['clearVersion'], layout)
        self.assertTrue(layout['clearUpdate'], layout)

    def assert_app_version(self, page):
        page.wait_for_selector('#app-version:not([hidden])')
        self.assertEqual(page.locator('#app-version').inner_text().strip(), 'v1.3.0')
        layout = page.evaluate('''() => {
          const brand = document.querySelector('.brand').getBoundingClientRect();
          const title = document.querySelector('h1').getBoundingClientRect();
          const badge = document.querySelector('#app-version').getBoundingClientRect();
          const lang = document.querySelector('.lang').getBoundingClientRect();
          const sameLine = Math.abs((title.top + title.height / 2) - (badge.top + badge.height / 2)) < 8;
          const afterTitle = badge.left >= title.right - 1;
          const insideBrand = badge.right <= brand.right + 1 && badge.left >= brand.left - 1;
          const clearOfLang = badge.bottom <= lang.top + 0.5 || lang.bottom <= badge.top + 0.5
            || badge.right <= lang.left + 0.5 || lang.right <= badge.left + 0.5;
          const noWrap = badge.height <= title.height + 6;
          return {sameLine, afterTitle, insideBrand, clearOfLang, noWrap, text: document.querySelector('#app-version').textContent};
        }''')
        self.assertTrue(layout['sameLine'], 'version badge should stay on the title line')
        self.assertTrue(layout['afterTitle'], 'version badge should sit beside the title')
        self.assertTrue(layout['insideBrand'], 'version badge should stay inside the brand cluster')
        self.assertTrue(layout['clearOfLang'], 'version badge overlaps the language control')
        self.assertTrue(layout['noWrap'], 'version badge wrapped')
        self.assert_no_overflow(page)

    def test_wide_table_narrow_cards(self):
        page = self.open_list(1100, 800)
        self.assertEqual(page.evaluate('() => getComputedStyle(document.querySelector("#table")).display'), 'table')
        self.assertEqual(page.evaluate('() => getComputedStyle(document.querySelector("#cards")).display'), 'none')
        self.assertTrue(page.evaluate('''() => {
          const title = document.querySelector('h1').getBoundingClientRect();
          const guide = document.querySelector('a.for-agents').getBoundingClientRect();
          const views = document.querySelector('.views').getBoundingClientRect();
          const sameRow = Math.abs((views.top + views.height / 2) - (title.top + title.height / 2)) < 16;
          return sameRow && guide.left >= title.right - 1 && views.left > guide.right;
        }'''), 'Agent guide sits after the title and Canvases / Archived sits on the right')
        self.assertEqual(page.evaluate('() => getComputedStyle(document.querySelector(".head-bar")).flexDirection'), 'row')
        self.assertNotEqual(page.evaluate('() => getComputedStyle(document.querySelector("#table th:nth-child(4)")).display'), 'none')
        self.assertGreater(page.locator('#rows .actions button, #rows .actions .mlink').count(), 0)
        self.assertGreater(page.locator('#rows a.mlink', has_text='Mobile preview').count(), 0)
        self.assertIn('/m/', page.locator('#rows a.mlink', has_text='Mobile preview').first.get_attribute('href'))
        smoke_row = page.locator('#rows tr', has_text='Smoke')
        paused_row = page.locator('#rows tr', has_text='Paused')
        self.assertEqual(smoke_row.locator('.row-actions > *').count(), 3)
        self.assertEqual(smoke_row.locator('.row-actions > *').nth(0).inner_text().strip(), 'Rename')
        self.assertEqual(smoke_row.locator('.row-actions > *').nth(1).inner_text().strip(), 'Mobile preview')
        self.assertEqual(smoke_row.locator('.row-actions > *').nth(2).get_attribute('aria-label'), 'More')
        self.assertTrue(smoke_row.locator('.menu').is_hidden())
        self.assertEqual(smoke_row.locator('.lock').count(), 0)
        first_row = page.locator('#rows tr[data-id]').first
        before_rows = self.row_boxes(page)
        first_row.locator('.more-btn').click()
        first_menu = self.menu_for(page, first_row)
        self.assertTrue(first_menu.is_visible())
        self.assertEqual(self.row_boxes(page), before_rows)
        floated = page.evaluate('''() => {
          const menu = document.querySelector('.menu-float');
          const rows = [...document.querySelectorAll('#rows tr[data-id]')];
          const host = rows.find(row => row.querySelector('.more-btn[aria-expanded="true"]'));
          const next = rows[rows.indexOf(host) + 1];
          const menuBox = menu.getBoundingClientRect();
          const hostBox = host.getBoundingClientRect();
          const nextBox = next.getBoundingClientRect();
          return {
            position: getComputedStyle(menu).position,
            extendsBelow: menuBox.bottom > hostBox.bottom + 8,
            coversNext: menuBox.top < nextBox.bottom - 1 && menuBox.bottom > nextBox.top + 1
          };
        }''')
        self.assertEqual(floated['position'], 'fixed')
        self.assertTrue(floated['extendsBelow'], floated)
        self.assertTrue(floated['coversNext'], floated)
        self._shot(page, 'list-desktop-menu-float')
        page.keyboard.press('Escape')
        smoke_row.locator('.more-btn').click()
        smoke_menu = self.menu_for(page, smoke_row)
        self.assertTrue(smoke_menu.is_visible())
        self.assertEqual(smoke_menu.get_by_text('Mobile preview', exact=True).count(), 0)
        self.assertEqual(self._menu_labels(smoke_menu), ['Lock', 'Archive'])
        self.assertEqual(smoke_menu.get_by_text('Open', exact=True).count(), 0)
        self.assertEqual(smoke_menu.get_by_text('Rename', exact=True).count(), 0)
        paused_row.locator('.more-btn').click()
        paused_menu = self.menu_for(page, paused_row)
        self.assertEqual(self._menu_labels(paused_menu), ['Lock', 'Archive'])
        page.keyboard.press('Escape')
        self.assertTrue(smoke_row.locator('.menu').is_hidden())
        self.assert_no_overflow(page)
        self.assert_app_version(page)
        self.assert_github_link(page)
        self.assertEqual(page.errors, [])

        page.set_viewport_size({'width': 390, 'height': 844})
        page.wait_for_selector('.card')
        self.assertTrue(page.evaluate('''() => {
          const views = document.querySelector('.views').getBoundingClientRect();
          const guide = document.querySelector('a.for-agents').getBoundingClientRect();
          return views.height >= 26 && guide.height >= 20 && views.top >= guide.top;
        }'''), 'the narrow header keeps the view switch and agent actions visible')
        self.assertEqual(page.evaluate('() => getComputedStyle(document.querySelector("#table")).display'), 'none')
        self.assertEqual(page.evaluate('() => getComputedStyle(document.querySelector("#cards")).display'), 'flex')
        self.assertEqual(page.evaluate('() => getComputedStyle(document.querySelector(".head-bar")).flexDirection'), 'row')
        self.assertEqual(page.locator('.card').count(), page.locator('#rows tr[data-id]').count())
        self.assert_no_overflow(page)
        self.assert_header_clear(page)
        self.assert_app_version(page)
        self.assertTrue(page.locator('#footer-mobile').is_visible())
        self.assertIn('canvases', page.locator('#footer-mobile').inner_text())

        running = page.locator('.card', has_text='Smoke')
        stopped = page.locator('.card', has_text='Paused')
        self.assertEqual(running.locator('a.primary').inner_text().strip(), 'Mobile preview')
        self.assertTrue(running.locator('a.primary').get_attribute('href').endswith('/m/'))
        self.assertIn('/c/' + self.canvas_id + '/m/', running.locator('a.primary').get_attribute('href'))
        self.assertIn(self.created['display_id'], running.locator('.meta').inner_text())
        self.assertEqual([text.strip() for text in running.locator('.card-actions > :not(.menu)').all_inner_texts()[:2]], ['Rename', 'Mobile preview'])
        self.assertEqual(running.locator('.more-btn').get_attribute('aria-label'), 'More')
        self.assertGreaterEqual(running.locator('a.primary').bounding_box()['height'], 40)
        self.assertEqual(running.locator('.card-actions .rlink').inner_text().strip(), 'Rename')
        self.assertGreaterEqual(running.locator('.card-actions .rlink').bounding_box()['height'], 40)
        self.assertGreaterEqual(running.locator('.more-btn').bounding_box()['height'], 40)
        self.assertEqual(stopped.locator('a.primary').inner_text().strip(), 'Mobile preview')
        self.assertTrue(stopped.locator('a.primary').get_attribute('href').endswith('/m/'))
        self.assertGreaterEqual(stopped.locator('a.primary').bounding_box()['height'], 40)
        self.assertEqual(stopped.locator('.card-actions .rlink').inner_text().strip(), 'Rename')

        card_before = running.bounding_box()['height']
        running.locator('.more-btn').click()
        self.assertGreater(running.bounding_box()['height'], card_before + 40)
        self.assertNotEqual(page.evaluate('''() => getComputedStyle(document.querySelector('.card .menu:not([hidden])')).position'''), 'fixed')
        self._shot(page, 'list-mobile-menu-inline')
        self.assertTrue(running.locator('.menu').is_visible())
        self.assertEqual(self._menu_labels(running.locator('.menu')), ['Lock', 'Archive'])
        self.assertEqual(running.locator('.menu a.item').count(), 0)
        self.assertEqual(running.locator('.menu').get_by_text('Mobile preview', exact=True).count(), 0)
        self.assertEqual(running.locator('.menu').get_by_text('Open', exact=True).count(), 0)
        self.assertEqual(running.locator('.menu').get_by_text('Rename', exact=True).count(), 0)
        self.assertEqual(running.locator('.menu button', has_text='Start').count(), 0)
        self.assertTrue(running.locator('.card-actions .rlink').is_enabled())
        self.assertTrue(running.locator('.menu button.danger').is_enabled())
        gap = page.evaluate('''() => {
          const card = [...document.querySelectorAll('.card')].find(node => node.textContent.includes('Smoke'));
          const lock = [...card.querySelectorAll('.menu button')].find(node => node.textContent.trim() === 'Lock');
          const remove = card.querySelector('.menu button.danger');
          return remove.getBoundingClientRect().top - lock.getBoundingClientRect().bottom;
        }''')
        self.assertGreaterEqual(gap, 8)
        self.assertGreaterEqual(running.locator('.menu button.danger').bounding_box()['height'], 40)
        self.assertGreaterEqual(running.locator('.menu button', has_text='Lock').bounding_box()['height'], 40)
        self.assert_no_overflow(page)
        page.keyboard.press('Escape')
        self.assertTrue(running.locator('.menu').is_hidden())

        stopped.locator('.more-btn').click()
        self.assertEqual(self._menu_labels(stopped.locator('.menu')), ['Lock', 'Archive'])
        self.assertTrue(stopped.locator('.menu button.danger').is_enabled())
        self.assertGreaterEqual(stopped.locator('.card-actions .rlink').bounding_box()['height'], 40)
        page.keyboard.press('Escape')
        stopped.locator('.card-actions .rlink').click()
        page.locator('#rename-dialog').wait_for(state='visible')
        page.locator('#rename-input').fill('Held')
        page.locator('#rename-save').click()
        page.wait_for_function('''() => [...document.querySelectorAll('.card-title')].some(node => node.textContent.trim() === 'Held')''')
        held = page.locator('.card', has_text='Held')
        held.locator('.card-actions .rlink').click()
        page.locator('#rename-dialog').wait_for(state='visible')
        page.locator('#rename-input').fill('Paused')
        page.locator('#rename-save').click()
        page.wait_for_function('''() => [...document.querySelectorAll('.card-title')].some(node => node.textContent.trim() === 'Paused')''')
        stopped = page.locator('.card', has_text='Paused')
        stopped.locator('.more-btn').click()
        with page.expect_event('dialog') as dialog_info:
            stopped.locator('.menu button.danger').click(no_wait_after=True)
        dialog = dialog_info.value
        self.assertIn('Paused', dialog.message)
        dialog.dismiss()
        page.wait_for_timeout(300)
        self.assertEqual(stopped.count(), 1)

        page.set_viewport_size({'width': 320, 'height': 700})
        self.assert_no_overflow(page)
        self.assert_header_clear(page)
        self.assert_app_version(page)
        self.assertTrue(page.locator('.views').first.is_visible())
        self.assertTrue(page.locator('a.for-agents').first.is_visible())
        self.assertGreaterEqual(page.locator('.card .primary').first.bounding_box()['height'], 40)
        self.assertEqual(page.errors, [])

    def test_desktop_mobile_preview_opens_the_qr_dialog(self):
        page = self.open_list(1100, 800)
        row = page.locator('#rows tr', has_text='Smoke')
        row.locator('a.mlink', has_text='Mobile preview').click()
        page.wait_for_selector('#phone-preview-dialog[open] #pp-url')
        self.assertIn('/c/%s/m/' % self.canvas_id, page.locator('#pp-url').input_value())
        self.assertEqual(page.locator('#pp-qr svg').count(), 1)
        self.assertTrue(page.url.rstrip('/').endswith(self.list_url.rstrip('/')) or page.url.startswith(self.list_url))
        self.assertEqual(page.locator('#phone-preview-dialog').get_by_text('Copy preview link', exact=True).count(), 1)
        page.locator('#pp-close').click()
        page.wait_for_function('() => !document.getElementById("phone-preview-dialog").open')
        self.assertEqual(page.errors, [])

    def test_narrow_mobile_preview_opens_the_phone_page(self):
        page = self.open_list(390, 844)
        card = page.locator('.card', has_text='Smoke')
        with page.expect_popup() as popup_info:
            card.locator('a.primary', has_text='Mobile preview').click()
        preview = popup_info.value
        preview.wait_for_load_state('domcontentloaded')
        self.assertIn('/c/%s/m/' % self.canvas_id, preview.url)
        self.assertFalse(page.locator('#phone-preview-dialog').evaluate('node => node.open'))
        self.assertEqual(page.errors, [])

    def test_mobile_preview_stays_available_without_start_or_stop(self):
        page = self.open_list(390, 844)
        paused = page.locator('.card', has_text='Paused')
        self.assertEqual(paused.locator('a.primary').inner_text().strip(), 'Mobile preview')
        self.assertTrue(paused.locator('a.primary').get_attribute('href').endswith('/c/%s/m/' % self.paused['id']))
        paused.locator('.more-btn').click()
        self.assertEqual(paused.locator('.menu button', has_text='Start').count(), 0)
        self.assertEqual(paused.locator('.menu button', has_text='Stop').count(), 0)
        self.assertEqual(self._menu_labels(paused.locator('.menu')), ['Lock', 'Archive'])
        self.assertEqual(paused.locator('.card-actions .rlink').inner_text().strip(), 'Rename')
        self.assertEqual(page.errors, [])

    def test_more_label_follows_language(self):
        self.set_lang('zh')
        try:
            page = self.open_list(390, 844)
            more = DICT['zh']['l.more']
            page.wait_for_function('(text) => document.querySelector(".more-btn").getAttribute("aria-label") === text', arg=more)
            literal = re.sub(r'\{[^}]+\}', '', DICT['zh']['l.cardMeta']).strip(' ·')
            self.assertIn(literal, page.locator('.card .meta').first.inner_text())
            self.assertEqual(page.errors, [])
        finally:
            self.set_lang('en')

    def test_for_agents_opens_the_guide(self):
        page = self.open_list(1100, 800)
        link = page.locator('a.for-agents')
        self.assertEqual(link.inner_text().strip(), 'Agent Guide')
        self.assertEqual(page.locator('#agent-copy').inner_text().strip(), 'Copy')
        self.assertTrue(link.is_visible())
        group = page.locator('.agent-actions')
        self.assertEqual(group.locator('a,button').count(), 2)
        link.click()
        page.wait_for_url('**/agent')
        self.assertIn('/agent.md', page.locator('#agent-raw').get_attribute('href'))
        guide = page.locator('#doc').inner_text()
        self.assertIn('POST <origin>/api/canvases/<id>/rename', guide)
        self.assertIn('/m/', guide)
        page.set_viewport_size({'width': 390, 'height': 844})
        self.assert_no_overflow(page)
        page.goto(self.list_url + '/', wait_until='networkidle')
        page.wait_for_selector('.card')
        self.assert_no_overflow(page)
        self.assert_header_clear(page)
        self.assertGreaterEqual(page.locator('a.for-agents').bounding_box()['height'], 30)
        self.assertGreaterEqual(page.locator('#agent-copy').bounding_box()['height'], 30)
        running = page.locator('.card', has_text='Smoke')
        self.assertEqual(running.locator('a.primary').inner_text().strip(), 'Mobile preview')
        self.assertTrue(running.locator('a.primary').get_attribute('href').endswith('/m/'))
        self.assertEqual(running.locator('.menu').get_by_text('Mobile preview', exact=True).count(), 0)
        running.locator('.more-btn').click()
        self.assertEqual(self._menu_labels(running.locator('.menu')), ['Lock', 'Archive'])
        self.assertEqual(running.locator('.card-actions .rlink').inner_text().strip(), 'Rename')
        self.assertEqual(page.errors, [])

    def test_copy_opens_agent_md_address_dialog(self):
        context = self.browser.new_context(locale='en-US', viewport={'width': 1100, 'height': 800})
        context.grant_permissions(['clipboard-read', 'clipboard-write'])
        page = context.new_page()
        page.errors = []
        page.on('pageerror', lambda error: page.errors.append(str(error)))
        page.on('console', lambda msg: page.errors.append(msg.text) if msg.type == 'error' else None)
        self.addCleanup(context.close)
        page.goto(self.list_url + '/', wait_until='networkidle')
        page.wait_for_selector('#rows tr[data-id]', state='attached')
        page.locator('#agent-copy').click()
        dialog = page.locator('#agent-copy-dialog')
        dialog.wait_for(state='visible')
        page.wait_for_function('() => document.querySelectorAll("#agent-copy-list button").length > 0')
        first = page.locator('#agent-copy-list button').first
        url = first.locator('.agent-copy-url').inner_text().strip()
        self.assertTrue(url.endswith('/agent.md'), url)
        self.assertTrue(url.startswith(self.list_url), url)
        self.assertIn(first.locator('.agent-copy-kind').inner_text().strip(), ('This page', 'LAN', 'Tailscale', 'This computer only', 'Bound address', 'LAN · This page', 'Tailscale · This page', 'This computer only · This page', 'Bound address · This page'))
        first.click()
        page.wait_for_function('() => !document.getElementById("agent-copy-dialog").open && document.getElementById("agent-handoff-dialog").open')
        self.assertEqual(page.locator('#agent-handoff-url').inner_text().strip(), url)
        self.assertEqual(page.locator('#agent-handoff-text').input_value(), DICT['en']['l.agentCopyPrompt'].replace('{url}', url))
        page.locator('#agent-handoff-copy-link').click()
        copied_link = page.evaluate('() => navigator.clipboard.readText()')
        self.assertEqual(copied_link, url)
        self.assertEqual(page.locator('#msg').count(), 0)
        self.assertNotIn('Copied the link', page.locator('header').inner_text())
        page.wait_for_function("() => document.getElementById('agent-copy').textContent.trim() === 'Copied'")
        page.wait_for_function("() => document.getElementById('agent-handoff-copy-link').textContent.trim() === 'Copied'")
        self.assertEqual(page.locator('#agent-handoff-status').inner_text().strip(), '')
        edited = 'Please follow the edited handoff for ' + url
        page.locator('#agent-handoff-text').fill(edited)
        page.locator('#agent-handoff-copy-instruction').click()
        copied = page.evaluate('() => navigator.clipboard.readText()')
        self.assertEqual(copied, edited)
        page.locator('#agent-handoff-back').click()
        page.locator('#agent-copy-dialog').wait_for(state='visible')
        page.wait_for_function('() => document.querySelectorAll("#agent-copy-list button").length > 0')
        page.locator('#agent-copy-list button').first.click()
        page.locator('#agent-handoff-dialog').wait_for(state='visible')
        page.locator('#agent-handoff-copy-instruction').click()
        default_copied = page.evaluate('() => navigator.clipboard.readText()')
        self.assertEqual(default_copied, DICT['en']['l.agentCopyPrompt'].replace('{url}', url))
        page.locator('#agent-handoff-close').click()
        page.wait_for_function('() => !document.getElementById("agent-handoff-dialog").open')
        page.set_viewport_size({'width': 390, 'height': 844})
        self.assert_no_overflow(page)
        page.locator('#agent-copy').click()
        page.locator('#agent-copy-dialog').wait_for(state='visible')
        page.locator('#agent-copy-close').click()
        page.wait_for_function('() => !document.getElementById("agent-copy-dialog").open')
        self.assertEqual(page.errors, [])

        self.set_lang('zh')
        self.addCleanup(self.set_lang, 'en')
        zh_context = self.browser.new_context(locale='zh-CN', viewport={'width': 1100, 'height': 800})
        zh_context.grant_permissions(['clipboard-read', 'clipboard-write'])
        zh_page = zh_context.new_page()
        zh_page.errors = []
        zh_page.on('pageerror', lambda error: zh_page.errors.append(str(error)))
        zh_page.on('console', lambda msg: zh_page.errors.append(msg.text) if msg.type == 'error' else None)
        self.addCleanup(zh_context.close)
        zh_page.goto(self.list_url + '/', wait_until='networkidle')
        zh_page.wait_for_selector('#rows tr[data-id]', state='attached')
        zh_page.locator('#agent-copy').click()
        zh_page.locator('#agent-copy-dialog').wait_for(state='visible')
        zh_page.wait_for_function('() => document.querySelectorAll("#agent-copy-list button").length > 0')
        zh_first = zh_page.locator('#agent-copy-list button').first
        zh_url = zh_first.locator('.agent-copy-url').inner_text().strip()
        self.assertTrue(zh_url.endswith('/agent.md'), zh_url)
        zh_first.click()
        zh_page.locator('#agent-handoff-dialog').wait_for(state='visible')
        self.assertEqual(zh_page.locator('#agent-handoff-url').inner_text().strip(), zh_url)
        self.assertEqual(zh_page.locator('#agent-handoff-copy-link').inner_text().strip(), DICT['zh']['h.copyLink'])
        self.assertEqual(zh_page.locator('#agent-handoff-copy-instruction').inner_text().strip(), DICT['zh']['h.copyInstruction'])
        self.assertEqual(zh_page.locator('#agent-handoff-back').inner_text().strip(), DICT['zh']['h.changeAddress'])
        zh_page.locator('#agent-handoff-copy-link').click()
        self.assertEqual(zh_page.evaluate('() => navigator.clipboard.readText()'), zh_url)
        self.assertEqual(zh_page.locator('#msg').count(), 0)
        zh_page.wait_for_function('(label) => document.getElementById("agent-copy").textContent.trim() === label', arg=DICT['zh']['c.copied1'])
        zh_edited = DICT['zh']['l.agentCopyPrompt'].replace('{url}', zh_url) + ' edited'
        zh_page.locator('#agent-handoff-text').fill(zh_edited)
        zh_page.locator('#agent-handoff-copy-instruction').click()
        self.assertEqual(zh_page.evaluate('() => navigator.clipboard.readText()'), zh_edited)
        zh_page.locator('#agent-handoff-back').click()
        zh_page.locator('#agent-copy-dialog').wait_for(state='visible')
        zh_page.locator('#agent-copy-list button').first.click()
        zh_page.locator('#agent-handoff-dialog').wait_for(state='visible')
        zh_page.locator('#agent-handoff-copy-instruction').click()
        self.assertEqual(zh_page.evaluate('() => navigator.clipboard.readText()'), DICT['zh']['l.agentCopyPrompt'].replace('{url}', zh_url))
        zh_page.locator('#agent-handoff-close').click()
        self.assertEqual(zh_page.errors, [])

    def test_additional_instructions_editor(self):
        note = 'Ship the review button on the first screen.'
        def clear_custom():
            import urllib.request
            req = urllib.request.Request(self.list_url + '/api/agent-custom', data=b'{"markdown":""}', method='POST',
                                         headers={'Content-Type': 'application/json', 'Origin': self.list_url})
            urllib.request.urlopen(req, timeout=10).read()
        self.addCleanup(clear_custom)
        page = self.open_list(1100, 800)
        self.assertEqual(page.locator('#agent-custom-open').count(), 0)
        page.goto(self.list_url + '/agent?lang=en', wait_until='networkidle')
        page.locator('#agent-custom-open').wait_for(state='visible')
        self.assertTrue(page.locator('#agent-custom').is_hidden())
        self.assertEqual(page.locator('a.ag-back').get_attribute('href'), '/')
        self.assertEqual(page.locator('.ag-btns a[href="/"]').count(), 0)
        page.locator('#agent-custom-open').click()
        page.wait_for_function('() => document.getElementById("agent-custom-meta").textContent.includes("bytes left")')
        page.locator('#agent-custom-text').fill(note)
        page.locator('#agent-custom-save').click()
        page.wait_for_function('() => document.getElementById("agent-custom-save").textContent.trim() === "Saved"')
        self.assertEqual(page.locator('#agent-custom-msg').inner_text().strip(), '')
        page.wait_for_function('(note) => document.getElementById("doc-view").innerText.includes(note)', arg=note)
        marker = '\n## Additional instructions\n\n'
        sections = {}
        for lang in ('en', 'zh'):
            response = page.request.get(self.list_url + '/agent.md?lang=' + lang)
            self.assertEqual(response.status, 200)
            body = response.text()
            self.assertEqual(body.count(marker), 1)
            sections[lang] = body.split(marker, 1)[1]
            self.assertEqual(sections[lang], note + '\n')
        self.assertEqual(sections['en'], sections['zh'])
        guide = page.locator('#doc').inner_text()
        self.assertEqual(guide.count('## Additional instructions'), 2)  # mentioned in the guide, then the section
        self.assertIn(note, guide)
        self.assertTrue(guide.strip().endswith(note))
        page.locator('#agent-custom-close').click()
        page.wait_for_function('() => !document.getElementById("agent-custom").open')
        page.set_viewport_size({'width': 390, 'height': 844})
        self.assert_no_overflow(page)
        self.assertGreaterEqual(page.locator('#agent-custom-open').bounding_box()['height'], 30)
        self.assertGreaterEqual(page.locator('a.ag-back').bounding_box()['height'], 30)
        page.locator('#agent-custom-open').click()
        page.wait_for_function('''(note) => {
          const box = document.getElementById('agent-custom-text');
          const save = document.getElementById('agent-custom-save');
          return box && box.value === note && !save.disabled;
        }''', arg=note)
        self.assert_no_overflow(page)
        page.set_viewport_size({'width': 320, 'height': 700})
        self.assert_no_overflow(page)
        page.locator('#agent-custom-text').fill('   ')
        page.locator('#agent-custom-save').click()
        page.wait_for_function('() => document.getElementById("agent-custom-save").textContent.trim() === "Cleared"')
        cleared = page.request.get(self.list_url + '/agent.md?lang=en')
        self.assertNotIn(marker, cleared.text())
        page.evaluate('() => { const box = document.getElementById("agent-custom-text"); box.value = "x".repeat(65537); box.dispatchEvent(new Event("input")); }')
        self.assertTrue(page.locator('#agent-custom-save').is_disabled())
        self.assertIn('64 KiB', page.locator('#agent-custom-meta').inner_text())
        self.assertEqual(page.errors, [])

    def test_canvas_links_open_in_the_same_tab(self):
        page = self.open_list(1100, 800)
        name = page.locator('#rows tr[data-id="%s"] .name a' % self.canvas_id)
        self.assertIsNone(name.get_attribute('target'))
        name.click()
        page.wait_for_url('**/c/%s/' % self.canvas_id)
        self.assertEqual(len(page.context.pages), 1)
        page.wait_for_selector('#brand-title')
        self.assertEqual(page.errors, [])

        page.goto(self.list_url + '/', wait_until='networkidle')
        page.set_viewport_size({'width': 390, 'height': 844})
        page.wait_for_selector('.card')
        card_link = page.locator('.card[data-id="%s"] .card-title a' % self.canvas_id)
        self.assertIsNone(card_link.get_attribute('target'))
        card_link.click()
        page.wait_for_url('**/c/%s/' % self.canvas_id)
        self.assertEqual(len(page.context.pages), 1)
        self.assertEqual(page.errors, [])

    def test_archived_view_and_restore(self):
        paused_id = self.paused['id']

        def put_back():
            try:
                live = json.loads(self.cli('list'))['canvases']
            except Exception:
                return
            if any(item['id'] == paused_id for item in live):
                return
            self.cli('restore', '--canvas', paused_id, check=False)

        self.addCleanup(put_back)
        listed = json.loads(self.cli('list'))['canvases']
        paused = next(item for item in listed if item['id'] == paused_id)
        root = Path(self.tmp) / 'canvases' / paused['dir']
        project_before = (root / 'project.json').read_bytes()
        frame = next((root / 'frames').glob('*.html'))
        frame_before = frame.read_bytes()
        frame_name = frame.name

        page = self.open_list(1100, 800)
        running = page.locator('#rows tr', has_text='Smoke')
        self.assertGreater(running.locator('a.mlink', has_text='Mobile preview').count(), 0)
        row = page.locator('#rows tr', has_text='Paused')
        row.locator('.more-btn').click()
        page.once('dialog', lambda dialog: dialog.accept())
        self.menu_for(page, row).locator('button.danger').click(no_wait_after=True)
        page.wait_for_function('''(id) => ![...document.querySelectorAll('#rows tr[data-id]')].some(node => node.dataset.id === id)''', arg=paused_id)
        self.assertEqual(page.locator('#view-active').get_attribute('aria-pressed'), 'true')
        page.locator('#view-archived').click()
        page.wait_for_function('''(id) => {
          const row = [...document.querySelectorAll('#rows tr[data-id]')].find(node => node.dataset.id === id);
          return row && [...row.querySelectorAll('button')].some(button => button.textContent.trim() === 'Restore');
        }''', arg=paused_id)
        self.assertEqual(page.locator('#view-archived').get_attribute('aria-pressed'), 'true')
        archived_row = page.locator('#rows tr', has_text='Paused')
        self.assertEqual(archived_row.locator('button', has_text='Restore').count(), 1)
        self.assertEqual(archived_row.locator('.row-actions .rlink').count(), 1)
        self.assertEqual(archived_row.locator('.row-actions .rlink').inner_text().strip(), 'Open')
        self.assertEqual(archived_row.locator('a.mlink', has_text='Mobile preview').count(), 1)
        self.assertTrue(archived_row.locator('.name a').get_attribute('href').endswith('/c/%s/' % paused_id))
        self.assertIsNone(archived_row.locator('.name a').get_attribute('target'))
        self.assertIsNone(archived_row.locator('.row-actions .rlink').get_attribute('target'))
        self.assertTrue(archived_row.locator('a.mlink', has_text='Mobile preview').get_attribute('href').endswith('/c/%s/m/' % paused_id))

        page.set_viewport_size({'width': 390, 'height': 844})
        page.wait_for_selector('.card')
        card = page.locator('.card', has_text='Paused')
        self.assertEqual(card.locator('a.primary').count(), 1)
        self.assertEqual(card.locator('.primary').inner_text().strip(), 'Mobile preview')
        self.assertTrue(card.locator('a.primary').get_attribute('href').endswith('/c/%s/m/' % paused_id))
        self.assertGreaterEqual(card.locator('.primary').bounding_box()['height'], 40)
        self.assertEqual(card.locator('.primary', has_text='Restore').count(), 0)
        self.assertEqual(card.locator('.card-actions .rlink', has_text='Open').count(), 1)
        self.assertTrue(card.locator('.card-title a').get_attribute('href').endswith('/c/%s/' % paused_id))
        self.assertIsNone(card.locator('.card-title a').get_attribute('target'))
        self.assertIsNone(card.locator('.card-actions .rlink', has_text='Open').get_attribute('target'))
        self.assertEqual(card.locator('.menu button', has_text='Start').count(), 0)
        self.assertEqual(card.locator('.menu button', has_text='Archive').count(), 0)
        self.assertEqual(card.locator('button', has_text='Restore').count(), 1)
        self.assert_no_overflow(page)
        self.assertGreaterEqual(card.locator('button', has_text='Restore').bounding_box()['height'], 40)
        page.once('dialog', lambda dialog: dialog.accept())
        card.locator('button', has_text='Restore').click()
        page.wait_for_function('''(id) => {
          const active = document.getElementById('view-active').getAttribute('aria-pressed') === 'true';
          const card = [...document.querySelectorAll('.card')].find(node => node.dataset.id === id);
          return active && card && card.querySelector('a.primary');
        }''', arg=paused_id, timeout=20000)
        smoke = page.locator('.card', has_text='Smoke')
        self.assertEqual(smoke.locator('a.primary').inner_text().strip(), 'Mobile preview')
        self.assertTrue(smoke.locator('a.primary').get_attribute('href').endswith('/m/'))
        paused_card = page.locator('.card', has_text='Paused')
        paused_card.locator('.more-btn').click()
        self.assertEqual(paused_card.locator('.menu button', has_text='Lock').count(), 1)
        self.assertEqual(paused_card.locator('.menu button.danger').count(), 1)
        self.assertEqual(page.errors, [])

        restored = json.loads(self.cli('list'))['canvases']
        again = next(item for item in restored if item['id'] == paused_id)
        restored_root = Path(self.tmp) / 'canvases' / again['dir']
        self.assertEqual((restored_root / 'project.json').read_bytes(), project_before)
        self.assertEqual((restored_root / 'frames' / frame_name).read_bytes(), frame_before)
        self.assertEqual(again['path'], '/c/%s/' % paused_id)
        archived = json.loads(self.cli('list', '--archived'))
        self.assertTrue(archived.get('archived'))
        self.assertFalse(any(item['id'] == paused_id for item in archived['canvases']))

    def _shot(self, page, name):
        dest = Path('/opt/cursor/artifacts')
        try:
            dest.mkdir(parents=True, exist_ok=True)
        except OSError:
            dest = Path(tempfile.gettempdir()) / 'uic-artifacts'
            dest.mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(dest / (name + '.png')), full_page=True)

    def menu_for(self, page, scope):
        """The menu controlled by this row or card. On a wide screen it is moved onto document.body."""
        menu_id = scope.locator('.more-btn').first.get_attribute('aria-controls')
        return page.locator('[id="%s"]' % menu_id)

    def row_boxes(self, page):
        return page.evaluate('''() => [...document.querySelectorAll('#rows tr[data-id]')].map(row => {
          const box = row.getBoundingClientRect();
          return {id: row.dataset.id, top: Math.round(box.top), height: Math.round(box.height)};
        })''')

    def _menu_labels(self, menu):
        return [text.strip() for text in menu.locator('.item').all_inner_texts()]

    def test_rows_stay_on_one_line_without_sideways_scroll(self):
        """Wide and narrow desktops keep every list cell on one line and truncate instead of scrolling."""
        long_name = 'WideName ' + ('M' * 90)
        self.assertLessEqual(len(long_name), 100)
        long_path = '/Users/example/workspaces/' + ('segment-' * 16) + 'workdir/project'
        created = json.loads(self.cli('new', '--name', long_name, '--project-path', long_path))
        self.addCleanup(lambda: self.cli('remove', '--canvas', created['id'], '--yes', check=False))
        self.addCleanup(lambda: self.set_lang('en'))

        def check(page, width, lang):
            report = page.evaluate('''(width) => {
              function lines(el) {
                const text = [...el.childNodes].find(node => node.nodeType === 3);
                const range = document.createRange();
                range.selectNodeContents(text || el);
                return new Set([...range.getClientRects()].map(rect => Math.round(rect.top))).size;
              }
              const doc = document.documentElement;
              const table = document.querySelector('#table');
              const shown = getComputedStyle(table).display !== 'none';
              const header = [...document.querySelectorAll('#table thead th')].map(cell => ({
                text: cell.textContent,
                lines: lines(cell),
                clipped: cell.scrollWidth > cell.clientWidth + 1,
                w: Math.round(cell.getBoundingClientRect().width),
                nowrap: getComputedStyle(cell).whiteSpace === 'nowrap'
              }));
              const row = [...document.querySelectorAll('#rows tr[data-id]')].find(node => node.querySelector('.name') && node.querySelector('.name').textContent.includes('WideName'));
              let data = null;
              if (row) {
                const link = row.querySelector('.name a, .name .plain');
                const sub = row.querySelector('.name .sub');
                const createdCell = row.cells[3];
                const projectCell = row.cells[2];
                const actions = row.querySelector('td.actions');
                const buttons = [...row.querySelectorAll('.row-actions > *')].map(el => {
                  const box = el.getBoundingClientRect();
                  const cell = actions.getBoundingClientRect();
                  return {
                    text: el.textContent.trim(),
                    aria: el.getAttribute('aria-label') || '',
                    top: Math.round(box.top),
                    clipped: box.right > cell.right + 1 || box.left < cell.left - 1,
                    textClipped: el.scrollWidth > el.clientWidth + 1
                  };
                });
                data = {
                  lines: [...row.cells].map(lines),
                  nowrap: [...row.cells].every(cell => getComputedStyle(cell).whiteSpace === 'nowrap'),
                  nameLines: lines(link),
                  nameTitle: link.getAttribute('title'),
                  nameClipped: link.scrollWidth > link.clientWidth + 1,
                  subLines: sub ? lines(sub) : 0,
                  subTitle: sub ? sub.getAttribute('title') : '',
                  subClipped: sub ? sub.scrollWidth > sub.clientWidth + 1 : false,
                  createdTitle: createdCell.getAttribute('title'),
                  createdText: createdCell.textContent,
                  createdClipped: createdCell.scrollWidth > createdCell.clientWidth + 1,
                  idTitle: row.cells[0].getAttribute('title'),
                  nameW: Math.round(row.cells[1].getBoundingClientRect().width),
                  buttons
                };
              }
              const card = [...document.querySelectorAll('.card')].find(node => node.textContent.includes('WideName'));
              let narrow = null;
              if (card) {
                const link = card.querySelector('.card-title a, .card-title .plain');
                const sub = card.querySelector('.meta-text');
                const primary = card.querySelector('.primary');
                narrow = {
                  nameLines: lines(link),
                  nameTitle: link.getAttribute('title'),
                  nameClipped: link.scrollWidth > link.clientWidth + 1,
                  subLines: sub ? lines(sub) : 0,
                  subClipped: sub ? sub.scrollWidth > sub.clientWidth + 1 : false,
                  subTitle: sub ? sub.getAttribute('title') : '',
                  primaryClipped: primary.scrollWidth > primary.clientWidth + 1,
                  primaryH: Math.round(primary.getBoundingClientRect().height)
                };
              }
              return {
                width,
                overflow: doc.scrollWidth > doc.clientWidth + 1,
                shown,
                header,
                data,
                narrow
              };
            }''', width)
            self.assertFalse(report['overflow'], report)
            if width > 700:
                self.assertTrue(report['shown'], report)
                self.assertEqual([cell['lines'] for cell in report['header']], [1, 1, 1, 1, 1], report)
                self.assertTrue(all(cell['nowrap'] for cell in report['header']), report)
                self.assertTrue(all(not cell['clipped'] or cell['text'] in (DICT[lang]['l.colName'],) for cell in report['header']), report)
                data = report['data']
                self.assertIsNotNone(data, report)
                self.assertEqual(data['nameLines'], 1, report)
                self.assertEqual(data['subLines'], 0, report)
                self.assertTrue(data['nowrap'], report)
                self.assertEqual(data['nameTitle'], long_name, report)
                self.assertTrue(data['nameClipped'], report)
                self.assertGreater(data['nameW'], 24, report)
                self.assertEqual(data['createdTitle'], data['createdText'], report)
                self.assertTrue(data['idTitle'], report)
                buttons = data['buttons']
                self.assertEqual(len(buttons), 3, report)
                self.assertLess(abs(buttons[0]['top'] - buttons[1]['top']), 3, report)
                self.assertLess(abs(buttons[1]['top'] - buttons[2]['top']), 3, report)
                self.assertTrue(all(not button['clipped'] and not button['textClipped'] for button in buttons), report)
                preview = DICT[lang]['h.mobile_preview']
                self.assertEqual(buttons[0]['text'], DICT[lang]['l.rename'], report)
                self.assertEqual(buttons[1]['text'], preview, report)
                self.assertEqual(buttons[2]['aria'] or buttons[2]['text'], DICT[lang]['l.more'], report)
                if width >= 1024:
                    self.assertFalse(data['createdClipped'], report)
                    self.assertGreater(data['nameW'], report['header'][3]['w'], report)
            else:
                self.assertFalse(report['shown'], report)
                narrow = report['narrow']
                self.assertIsNotNone(narrow, report)
                self.assertEqual(narrow['nameLines'], 1, report)
                self.assertEqual(narrow['subLines'], 1, report)
                self.assertEqual(narrow['nameTitle'], long_name, report)
                self.assertIn(long_path, narrow['subTitle'], report)
                self.assertTrue(narrow['nameClipped'], report)
                self.assertFalse(narrow['primaryClipped'], report)
                self.assertGreaterEqual(narrow['primaryH'], 40, report)
                wide = page.locator('.card', has_text='WideName')
                self.assertEqual(wide.locator('.card-actions .rlink').inner_text().strip(), DICT[lang]['l.rename'])
                self.assertGreaterEqual(wide.locator('.card-actions .rlink').bounding_box()['height'], 40)

        for lang in ('en', 'zh'):
            self.set_lang(lang)
            page = self.open_list(1440, 900)
            page.wait_for_function('''(name) => [...document.querySelectorAll("#rows .name")].some(node => node.textContent.includes(name))''', arg='WideName')
            for width in (1440, 1280, 1024, 720):
                page.set_viewport_size({'width': width, 'height': 900})
                page.wait_for_timeout(50)
                check(page, width, lang)
            page.set_viewport_size({'width': 390, 'height': 844})
            page.wait_for_selector('.card')
            check(page, 390, lang)
            page.set_viewport_size({'width': 1280, 'height': 900})
            page.locator('#view-archived').click()
            page.wait_for_function('''() => document.querySelector('#view-archived').getAttribute('aria-pressed') === 'true' ''')
            check_headers = page.evaluate('''() => {
              function lines(el) {
                const text = [...el.childNodes].find(node => node.nodeType === 3);
                const range = document.createRange();
                range.selectNodeContents(text || el);
                return new Set([...range.getClientRects()].map(rect => Math.round(rect.top))).size;
              }
              const doc = document.documentElement;
              return {
                overflow: doc.scrollWidth > doc.clientWidth + 1,
                lines: [...document.querySelectorAll('#table thead th')].map(lines)
              };
            }''')
            self.assertFalse(check_headers['overflow'], check_headers)
            self.assertEqual(check_headers['lines'], [1, 1, 1, 1, 1], check_headers)
            self.assertEqual(page.errors, [])

    def test_lock_from_more_on_wide_and_narrow(self):
        """Lock pins a running canvas and drops Stop and Archive until unlock, on both widths."""
        smoke_id = self.created['id']
        self.addCleanup(lambda: self.cli('unlock', '--canvas', smoke_id, check=False))
        page = self.open_list(1100, 800)
        self.assertEqual(page.locator('#rows tr[data-id]').first.get_attribute('data-id'), self.paused['id'])
        self._shot(page, 'list-desktop-unlocked')
        row = page.locator('#rows tr', has_text='Smoke')
        row.locator('.more-btn').click()
        desktop_menu = self.menu_for(page, row)
        self.assertEqual(self._menu_labels(desktop_menu), ['Lock', 'Archive'])
        self.assertEqual(row.locator('.row-actions .rlink').inner_text().strip(), 'Rename')
        self._shot(page, 'list-desktop-more')
        desktop_menu.locator('button', has_text=re.compile(r'^Lock$')).click()
        page.wait_for_function('''(id) => {
          const rows = [...document.querySelectorAll('#rows tr[data-id]')];
          return rows[0] && rows[0].dataset.id === id && rows[0].querySelector('.lock');
        }''', arg=smoke_id)
        self.assertTrue(row.locator('.menu').is_hidden())
        self._shot(page, 'list-desktop-locked')
        row.locator('.more-btn').click()
        desktop_menu = self.menu_for(page, row)
        self.assertEqual(self._menu_labels(desktop_menu), ['Unlock'])
        self.assertEqual(desktop_menu.get_by_text('Mobile preview', exact=True).count(), 0)
        self.assertTrue(row.locator('a.mlink', has_text='Mobile preview').is_visible())
        self._shot(page, 'list-desktop-more-locked')
        # page.request, not fetch: a 409 from the page is a console error and would fail the test.
        origin = self.list_url
        response = page.request.fetch(origin + '/api/canvases/' + smoke_id + '/lock', method='POST')
        body = response.json()
        self.assertEqual(response.status, 200, body)
        self.assertTrue(body.get('locked'))
        archived = page.request.fetch(origin + '/api/canvases/' + smoke_id, method='DELETE')
        archived_body = archived.json()
        self.assertEqual(archived.status, 409, archived_body)
        self.assertIn('Unlock', archived_body.get('error', ''))
        page.keyboard.press('Escape')

        page.set_viewport_size({'width': 390, 'height': 844})
        page.wait_for_selector('.card')
        self._shot(page, 'list-mobile-locked')
        card = page.locator('.card', has_text='Smoke')
        self.assertEqual(page.locator('.card').first.get_attribute('data-id'), smoke_id)
        self.assertEqual(card.locator('.lock').count(), 1)
        self.assertEqual(card.locator('a.primary').inner_text().strip(), 'Mobile preview')
        paused = page.locator('.card', has_text='Paused')
        paused.locator('.more-btn').click()
        self.assertEqual(self._menu_labels(self.menu_for(page, paused)), ['Lock', 'Archive'])
        page.keyboard.press('Escape')
        card.locator('.more-btn').click()
        self.assertEqual(self._menu_labels(self.menu_for(page, card)), ['Unlock'])
        self.assertGreaterEqual(card.locator('.menu button', has_text='Unlock').bounding_box()['height'], 40)
        self.assertEqual(card.locator('.menu').get_by_text('Mobile preview', exact=True).count(), 0)
        self._shot(page, 'list-mobile-more-locked')
        card.locator('.menu button', has_text='Unlock').click()
        page.wait_for_function('''(pausedId) => {
          const cards = [...document.querySelectorAll('.card')];
          const smoke = cards.find(node => node.textContent.includes('Smoke'));
          return cards[0] && cards[0].dataset.id === pausedId && smoke && !smoke.querySelector('.lock');
        }''', arg=self.paused['id'])
        self._shot(page, 'list-mobile-unlocked')
        card = page.locator('.card', has_text='Smoke')
        card.locator('.more-btn').click()
        self.assertEqual(self._menu_labels(self.menu_for(page, card)), ['Lock', 'Archive'])
        self._shot(page, 'list-mobile-more')
        page.keyboard.press('Escape')
        self.assert_no_overflow(page)
        self.assertEqual(page.errors, [])


if __name__ == '__main__':
    unittest.main(verbosity=2, defaultTest='ListLayoutBrowser')
