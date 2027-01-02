#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Outer .frame stays immune to frame-authored [data-frame-id] paint and stretch rules.
Custom properties still inherit. Agent guides name the outer article and the Tile-board check.
Run: python3 tests/test_frame_shell_css.py"""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CSS = (ROOT / 'assets' / 'canvas.css').read_text(encoding='utf-8')
EN = (ROOT / 'assets' / 'agent.en.md').read_text(encoding='utf-8')
ZH = (ROOT / 'assets' / 'agent.zh.md').read_text(encoding='utf-8')

SHELL_PROPS = (
    'height:auto!important',
    'min-height:0!important',
    'max-height:none!important',
    'padding:0!important',
    'border:0!important',
    'background:transparent!important',
    'background-color:transparent!important',
    'background-image:none!important',
    'box-shadow:none!important',
    'overflow:visible!important',
    'color:var(--canvas-fg)!important',
)
MOBILE_PROPS = (
    'min-height:0!important',
    'max-height:none!important',
    'padding:0!important',
    'border:0!important',
    'background:transparent!important',
    'background-color:transparent!important',
    'background-image:none!important',
    'box-shadow:none!important',
    'overflow:visible!important',
)


def compact(css):
    return re.sub(r'\s+', '', re.sub(r'/\*.*?\*/', '', css, flags=re.S))


def rule_body(css, selector_fragment):
    """Return the concatenated bodies of rules whose selector list contains selector_fragment."""
    text = compact(css)
    bodies = []
    i, n = 0, len(text)
    while i < n:
        brace = text.find('{', i)
        if brace < 0:
            break
        selector = text[i:brace]
        depth, j = 1, brace + 1
        while j < n and depth:
            if text[j] == '{':
                depth += 1
            elif text[j] == '}':
                depth -= 1
            j += 1
        if selector_fragment in selector:
            bodies.append(text[brace + 1:j - 1])
        i = j
    return ''.join(bodies)


class FrameShellCssTest(unittest.TestCase):
    def test_tile_flow_and_dark_lock_the_outer_frame(self):
        body = rule_body(CSS, '#board>article.frame')
        self.assertTrue(body, 'missing #board>article.frame immunity rule')
        for token in (
            '#board>.frame',
            'body.dark#board>article.frame',
            'body.flow-mode#board>article.frame',
            'article.design-frame',
        ):
            self.assertIn(token, compact(CSS), token)
        for prop in SHELL_PROPS:
            self.assertIn(prop, body, prop)
        self.assertNotIn('position:', body)
        self.assertNotIn('display:', body)
        self.assertNotIn('transform:', body)
        self.assertNotIn('all:', body)

    def test_title_bar_keeps_host_colors(self):
        body = rule_body(CSS, '#board>article.frame>.frame-title')
        self.assertIn('color:var(--canvas-fg)!important', body)
        self.assertIn('background:transparent!important', body)
        h2 = rule_body(CSS, '#board>article.frame>.frame-titleh2')
        self.assertIn('color:var(--canvas-fg)!important', h2)
        sub = rule_body(CSS, '#board>article.frame>.frame-titlep')
        self.assertIn('color:var(--canvas-muted)!important', sub)

    def test_mobile_frame_keeps_layout_height(self):
        text = compact(CSS)
        self.assertIn('#m-frame{position:absolute;left:0;top:0;transform-origin:00;width:390px;height:100%}', text)
        body = rule_body(CSS, 'body.dark#m-frame.frame')
        self.assertTrue(body, 'missing #m-frame immunity rule')
        for prop in MOBILE_PROPS:
            self.assertIn(prop, body, prop)
        self.assertNotIn('height:auto', body)
        self.assertIn('#m-frame.phone{width:100%;height:100%;border:0;border-radius:0;outline:0}', text)

    def test_flow_mode_position_rules_remain(self):
        text = compact(CSS)
        self.assertIn('body.flow-mode#board>.frame{position:static}', text)
        self.assertIn('#board>.frame,#board>.group-bar{position:absolute;left:var(--x,0);top:var(--y,0)}', text)

    def test_agent_guides_scope_the_outer_article(self):
        self.assertIn('[data-frame-id="<frame id>"]', EN)
        self.assertIn('<article class="frame">', EN)
        self.assertIn('only to scope selectors and to define `--*` CSS custom properties', EN)
        self.assertIn('[data-frame-id="<frame id>"] .phone', EN)
        self.assertIn('full Tile board', EN)
        self.assertIn('previews/<id>.png', EN)
        self.assertIn('board-note', EN)
        self.assertIn('[data-frame-id="<\u5e27 id>"]', ZH)
        self.assertIn('<article class="frame">', ZH)
        self.assertIn('\u53ea\u7528\u6765\u9650\u5b9a\u9009\u62e9\u5668\uff0c\u4ee5\u53ca\u5b9a\u4e49 `--*` CSS \u81ea\u5b9a\u4e49\u5c5e\u6027', ZH)
        self.assertIn('[data-frame-id="<\u5e27 id>"] .phone', ZH)
        self.assertIn('\u6574\u5757\u5e73\u94fa\u753b\u677f', ZH)
        self.assertIn('previews/<id>.png', ZH)
        self.assertIn('board-note', ZH)


if __name__ == '__main__':
    unittest.main(verbosity=2)
