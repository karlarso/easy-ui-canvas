#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Host canvas.css must not style bare elements inside .phone or board notes.
Run: python3 tests/test_host_css_isolation.py"""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CSS = (ROOT / 'assets' / 'canvas.css').read_text(encoding='utf-8')
LEAK_ELEMENTS = ('svg', 'button', 'label', 'textarea', 'aside', 'dialog', 'input', 'select')
HOST_SCOPES = (
    '.toolbar', '#history-banner', '#history-menu', '#zoom-menu', '.frame-title',
    '.frame-actions', '#flow-bar', '#comments', 'body>dialog', '#pp-addr-menu',
    '.panel-top', '.tools', '.brand-rename', '.comment-tools', '.comment-toolbar',
    '.comment-card', '.comment-actions', '.comment-inline-editor', '.comment-more-menu',
    '.bulk-tools', '.bulk-check', '.layer-row', '.editor-actions', '.feedback-actions',
    '.delete-confirmation', '#view-switch', '#pp-qr', '#hist-handoff-dialog', '#export-dialog',
    '#phone-preview-dialog', '#design-dialog', '#shortcuts-dialog', '#editor',
    '#bulk-confirm', '#hist-link-dialog', '#hist-link-list', '#canvas-more-menu', '#canvas-drawer', '.m-nav', '.m-bar',
    '.canvas-pill', '.canvas-foot', '#rename-dialog', '#export-versions',
)


def strip_comments(css):
    return re.sub(r'/\*.*?\*/', '', css, flags=re.S)


def iter_rules(css):
    """Yield (selector_text, body) for every style rule, including those inside @media."""
    css = strip_comments(css)
    i, n = 0, len(css)
    while i < n:
        while i < n and css[i].isspace():
            i += 1
        if i >= n:
            break
        if css[i] == '@':
            brace = css.find('{', i)
            if brace < 0:
                break
            prelude = css[i:brace].strip()
            if prelude.startswith('@media') or prelude.startswith('@supports'):
                depth, j = 1, brace + 1
                while j < n and depth:
                    if css[j] == '{':
                        depth += 1
                    elif css[j] == '}':
                        depth -= 1
                    j += 1
                yield from iter_rules(css[brace + 1:j - 1])
                i = j
                continue
            depth, j = 1, brace + 1
            while j < n and depth:
                if css[j] == '{':
                    depth += 1
                elif css[j] == '}':
                    depth -= 1
                j += 1
            i = j
            continue
        brace = css.find('{', i)
        if brace < 0:
            break
        selector = css[i:brace].strip()
        depth, j = 1, brace + 1
        while j < n and depth:
            if css[j] == '{':
                depth += 1
            elif css[j] == '}':
                depth -= 1
            j += 1
        yield selector, css[brace + 1:j - 1]
        i = j


def split_selectors(selector_text):
    parts, buf, depth = [], [], 0
    for ch in selector_text:
        if ch in '([':
            depth += 1
        elif ch in ')]':
            depth = max(0, depth - 1)
        if ch == ',' and depth == 0:
            parts.append(''.join(buf).strip())
            buf = []
        else:
            buf.append(ch)
    if buf:
        parts.append(''.join(buf).strip())
    return [p for p in parts if p]


def subject(selector):
    """Rightmost compound selector, ignoring :where() / :is() / :not() innards for the split."""
    depth, last = 0, 0
    for i, ch in enumerate(selector):
        if ch in '([':
            depth += 1
        elif ch in ')]':
            depth = max(0, depth - 1)
        elif depth == 0 and ch in '>+~ ':
            last = i + 1
    return selector[last:].strip()


def is_scoped_to_host(selector):
    compact = selector.replace(' ', '')
    if '.phone' in compact or '.board-note' in compact:
        return True
    return any(token.replace(' ', '') in compact for token in HOST_SCOPES)


def bare_leak_element(selector):
    sub = subject(selector)
    sub = re.sub(r'::?[a-zA-Z-]+(\([^)]*\))?', '', sub)
    sub = re.sub(r'\[[^\]]*\]', '', sub)
    name = sub.strip().lower()
    if name in LEAK_ELEMENTS and not is_scoped_to_host(selector):
        return name
    return None


class HostCssIsolationTest(unittest.TestCase):
    def test_no_bare_host_element_selectors(self):
        leaks = []
        for selector_text, _body in iter_rules(CSS):
            for selector in split_selectors(selector_text):
                hit = bare_leak_element(selector)
                if hit:
                    leaks.append(selector)
        self.assertEqual(leaks, [], 'bare host element selectors leak into frames: %s' % leaks)

    def test_no_reverse_phone_overrides(self):
        compact = re.sub(r'\s+', '', strip_comments(CSS))
        for needle in ('.phonesvg{', '.phonebutton{', '.phonelabel{', '.phonetextarea{',
                       '.phoneaside{', '.phonedialog{'):
            self.assertNotIn(needle, compact, needle)
        self.assertNotRegex(compact, r'\.phone[^{]*svg\{[^}]*width:auto')
        self.assertNotRegex(compact, r'\.phone[^{]*svg\{[^}]*height:auto')

    def test_host_svg_and_button_rules_are_scoped(self):
        compact = re.sub(r'\s+', '', strip_comments(CSS))
        self.assertIn(':where(.toolbar,#history-banner,#history-menu,#zoom-menu,.frame-title,#flow-bar,#comments,body>dialog,#pp-addr-menu)svg{width:15px;height:15px;flex-shrink:0}', compact)
        self.assertIn(':where(.toolbar,#history-banner,#history-menu,#zoom-menu,.frame-title,#flow-bar,#comments,body>dialog,#pp-addr-menu)button{border:1pxsolidvar(--euc-line,var(--border));background:var(--euc-surface,var(--card));border-radius:6px;padding:010px;height:30px}', compact)
        self.assertIn('#comments{position:fixed;', compact)
        self.assertIn('body>dialog{border:1pxsolidvar(--euc-line,var(--border));', compact)
        self.assertIn(':where(body>dialog,#comments)label{font-size:13px;display:block;margin-bottom:10px}', compact)
        self.assertIn(':where(body>dialog,#comments)textarea{', compact)

    def test_theme_and_comment_mode_rules_remain(self):
        self.assertIn('body.dark{', CSS)
        self.assertIn('.comment-mode [data-comment]', CSS)
        self.assertIn('.comment-selected{', CSS)
        self.assertIn('--canvas:', CSS)


if __name__ == '__main__':
    unittest.main(verbosity=2)
