#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Static checks for the list page narrow layout. Live behavior is in browser_list_layout.py.
Run: python3 tests/test_list_layout.py"""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HTML = (ROOT / 'assets' / 'list.html').read_text(encoding='utf-8')


def media_blocks(html):
    blocks = []
    for match in re.finditer(r'@media\s*\(\s*max-width:\s*(\d+px)\s*\)\s*\{', html):
        index = match.end()
        depth = 1
        while index < len(html) and depth:
            if html[index] == '{':
                depth += 1
            elif html[index] == '}':
                depth -= 1
            index += 1
        blocks.append((match.group(1), html[match.end():index - 1]))
    return blocks


class ListLayoutMarkupTest(unittest.TestCase):
    def test_single_narrow_breakpoint(self):
        self.assertEqual([width for width, _ in media_blocks(HTML)], ['700px'])

    def test_narrow_swaps_table_for_cards(self):
        block = re.sub(r'\s+', '', media_blocks(HTML)[0][1])
        self.assertIn('#table{display:none}', block)
        self.assertIn('#cards{display:flex', block)
        wide = re.sub(r'\s+', '', HTML.split('@media', 1)[0])
        self.assertIn('#cards{display:none}', wide)
        self.assertIn('id="table"', HTML)
        self.assertIn('id="cards"', HTML)
        self.assertIn('l.colCreated', HTML)

    def test_touch_targets_more_menu_and_existing_actions(self):
        compact = re.sub(r'\s+', '', HTML)
        self.assertIn('.card-actions .primary{', HTML)
        self.assertIn('min-height:44px', HTML)
        self.assertIn('.menu[hidden]{display:none}', compact)
        self.assertIn("previewControl(c,'primary')", HTML)
        self.assertIn('id="phone-preview-dialog"', HTML)
        self.assertIn('src="/tool/preview.js"', HTML)
        self.assertIn('href="/tool/euc-ui.css"', HTML)
        self.assertIn('l.colProject', HTML)
        self.assertIn("hostsUrl:'/api/preview-hosts'", HTML)
        self.assertIn('listIsNarrow()', HTML)
        self.assertNotIn("el('a','primary',tr('l.restore'))", HTML)
        self.assertNotIn("previewControl(c,'restore')", HTML)
        self.assertIn('id="view-archived"', HTML)
        self.assertIn("tr('l.restore'", HTML)
        self.assertIn("'/restore'", HTML)
        self.assertLess(HTML.index('class="views"'), HTML.index('<main'))
        entry = HTML.split('class="agent-entry"', 1)[1].split('id="agent-custom"', 1)[0]
        self.assertIn('class="views"', entry)
        self.assertIn('id="view-archived"', entry)
        self.assertIn('margin-left:auto', compact)
        self.assertNotIn('.views{display:flex;width:100%}', compact)
        menu = HTML.split('function fillMenu', 1)[1].split('function moreControl', 1)[0]
        self.assertNotIn('renameButton', menu)
        self.assertNotIn("tr('l.open'", menu)
        self.assertLess(menu.index("tr('l.lock'"), menu.index('removeButton'))
        self.assertLess(menu.index("tr('l.unlock'"), menu.index('removeButton'))
        self.assertIn("button(tr('l.restore'),'item'", menu)
        self.assertIn("+'/lock'", HTML)
        self.assertIn("+'/unlock'", HTML)
        self.assertIn('if(!menuVisible()&&!previewDialogOpen()&&!agentCopyDialogOpen())refresh()', HTML)
        self.assertIn("#rows .menu, #cards .menu", HTML)
        self.assertIn('.menu-float{position:fixed', compact)
        self.assertIn('floatDesktopMenu', HTML)
        self.assertNotIn('.menu-float', media_blocks(HTML)[0][1])
        row = HTML.split('function renderRow', 1)[1].split('function renderCard', 1)[0]
        self.assertLess(row.index("renameControl(c,'rlink'"), row.index("previewControl(c,'mlink')"))
        self.assertLess(row.index("previewControl(c,'mlink')"), row.index('moreControl'))
        self.assertIn('fillMenu', row)
        card = HTML.split('function renderCard', 1)[1].split('function render', 1)[0]
        self.assertLess(card.index("renameControl(c,'rlink'"), card.index("previewControl(c,'primary')"))
        self.assertLess(card.index("previewControl(c,'primary')"), card.index('moreControl'))
        self.assertLess(card.index("previewControl(c,'primary')"), card.index('fillMenu'))
        self.assertNotIn("tr('l.open'", HTML)
        self.assertIn("tr('l.more'", HTML)
        self.assertIn("renameCanvas(c)", HTML)
        self.assertNotIn('l.renameMissing', HTML)
        self.assertIn("tr('l.cardMeta'", HTML)
        self.assertIn('window.confirm(text)', HTML)
        self.assertIn('window.prompt(', HTML)
        self.assertIn("'/rename'", HTML)
        self.assertNotIn('float:right', compact)
        self.assertNotIn("'/start'", HTML)
        self.assertNotIn("'/stop'", HTML)
        self.assertIn("'DELETE'", HTML)
        self.assertIn('class="head-bar"', HTML)
        self.assertIn('class="brand"', HTML)
        self.assertIn('class="head-tools"', HTML)
        self.assertIn('id="github-repo"', HTML)
        self.assertIn('id="app-version"', HTML)
        self.assertIn('id="app-update"', HTML)
        self.assertIn('showAppVersion(data.app_version)', HTML)
        self.assertIn("fetch('/api/update-check'", HTML)
        self.assertIn('target="_blank"', HTML)
        self.assertIn('rel="noopener noreferrer"', HTML)
        self.assertIn('data-i18n="l.aboutSecurity"', HTML)
        self.assertIn('class="footer-about"', HTML)
        self.assertIn('href="/agent"', HTML)
        self.assertIn('data-i18n="l.agentGuide"', HTML)
        self.assertIn('id="agent-copy"', HTML)
        self.assertIn('id="agent-copy-dialog"', HTML)
        self.assertIn("'/api/preview-hosts'", HTML)
        self.assertIn("'/agent.md'", HTML)
        self.assertIn('id="agent-handoff-dialog"', HTML)
        self.assertIn('id="agent-handoff-copy-link"', HTML)
        self.assertIn('id="agent-handoff-copy-instruction"', HTML)
        self.assertIn('id="agent-handoff-text"', HTML)
        self.assertIn("tr('l.agentCopyPrompt',{url:url})", HTML)
        self.assertIn("tr('l.agentCopyUic',{url:origin||url})", HTML)
        self.assertIn("fetch('/healthz'", HTML)
        self.assertIn('openAgentHandoff(choice.url)', HTML)
        self.assertIn('l.agentHint', HTML)
        self.assertLess(HTML.index('class="agent-entry"'), HTML.index('<main'))

    def test_github_repo_link_is_list_header_only(self):
        compact = re.sub(r'\s+', '', HTML)
        self.assertIn('class="head-tools"', HTML)
        self.assertIn('id="github-repo"', HTML)
        self.assertIn('class="repo-link"', HTML)
        self.assertIn('href="https://github.com/karlarso/easy-ui-canvas"', HTML)
        self.assertIn('data-i18n-aria-label="l.githubRepo"', HTML)
        self.assertIn('data-i18n-title="l.githubRepo"', HTML)
        self.assertIn('aria-label="GitHub repository"', HTML)
        self.assertIn('title="GitHub repository"', HTML)
        self.assertIn('target="_blank"', HTML)
        self.assertIn('rel="noopener noreferrer"', HTML)
        self.assertIn('<svg viewBox="0 0 16 16"', HTML)
        self.assertNotIn('cdn.', HTML.lower())
        self.assertNotIn('fontawesome', HTML.lower())
        head = HTML.split('class="head-bar', 1)[1].split('</header>', 1)[0]
        self.assertLess(head.index('class="lang"'), head.index('id="github-repo"'))
        self.assertIn('class="agent-entry"', head)
        self.assertIn('id="view-archived"', head)
        self.assertIn('.repo-link{', compact)
        self.assertIn('.repo-link:hover{background:var(--euc-hover)}', compact)
        self.assertIn('.repo-link:focus-visible{outline:2pxsolidvar(--euc-accent);outline-offset:2px}', compact)
        self.assertIn('border:0', compact)
        narrow = re.sub(r'\s+', '', media_blocks(HTML)[0][1])
        self.assertIn('.head-tools{align-self:flex-end;flex-wrap:nowrap}', narrow)
        self.assertIn('.repo-link{width:40px;height:40px}', narrow)
        canvas = (ROOT / 'assets' / 'canvas.html').read_text(encoding='utf-8')
        self.assertNotIn('id="github-repo"', canvas)
        self.assertNotIn('https://github.com/karlarso/easy-ui-canvas', canvas)
        mobile = (ROOT / 'assets' / 'mobile.html').read_text(encoding='utf-8')
        self.assertNotIn('id="github-repo"', mobile)

    def test_table_cells_stay_on_one_line_and_truncate(self):
        compact = re.sub(r'\s+', '', HTML)
        self.assertIn('table-layout:fixed', compact)
        self.assertIn('th,td{text-align:left;padding:010px;border-bottom:1pxsolidvar(--euc-line);vertical-align:middle;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;line-height:22px;height:46px}', compact)
        self.assertIn('background:var(--euc-surface)', compact)
        self.assertIn('table{width:100%;border-collapse:collapse;background:transparent;border:0;border-radius:0;overflow:visible;table-layout:fixed;box-shadow:none}', compact)
        self.assertIn('.head-bar{display:flex;align-items:center;gap:20px;min-height:var(--euc-list-bar-h);height:var(--euc-list-bar-h)', compact)
        self.assertIn('.row-actions{display:flex;flex-wrap:nowrap', compact)
        self.assertNotIn('overflow-x:auto', compact)
        self.assertNotIn('overflow-x:scroll', compact)
        self.assertNotIn('overflow-wrap:anywhere', compact)
        self.assertIn('class="c-name"', HTML)
        self.assertIn('@container (max-width:800px)', HTML)
        self.assertIn('link.title=String(c.name)', HTML)
        self.assertIn('node.title=text', HTML)
        self.assertIn('created.title=createdText', HTML)
        row = HTML.split('function renderRow', 1)[1].split('function renderCard', 1)[0]
        self.assertIn('subLine', row)
        card = HTML.split('function renderCard', 1)[1].split('function render', 1)[0]
        self.assertIn('subLine', card)
        self.assertIn('meta.title=metaText', card)


if __name__ == '__main__':
    unittest.main(verbosity=2)
