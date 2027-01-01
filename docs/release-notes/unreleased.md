# Unreleased

## 简体中文

- 列表、画布、评论、弹窗、`/agent` 和 `/m/` 共用 `--euc-*` 设计规范：64px 列表顶栏、48px 画布工具栏、30px 控件、12px 弹窗圆角，以及 Lucide 画笔品牌图标。
- 列表在桌面和窄屏都使用连续表面与细分隔行。窄屏的「手机预览」仍是直接打开的大按钮，「重命名」留在「更多」之外。
- 评论面板去掉处理状态：不再显示状态筛选、状态标签、每条评论的状态下拉框和批量标记。已有 `comments.json` 里的 `status` 字段仍可读取。
- 画布舞台使用 16×16 点阵。窄屏平铺改为两列，页面本身不出现横向滚动。

## English

- The list, canvas, comments, dialogs, `/agent`, and `/m/` share the `--euc-*` design tokens: a 64px list bar, a 48px canvas toolbar, 30px controls, 12px dialog radius, and the Lucide paintbrush brand mark.
- The list uses one continuous surface and hairline rows on desktop and narrow screens. On a narrow screen, Mobile preview stays the large direct-open control, and Rename stays outside More.
- The comments panel no longer shows processing status: the status filter, status labels, per-comment status menu, and bulk mark controls are gone. Existing `comments.json` files may still contain a `status` key.
- The canvas stage uses a 16×16 dot grid. Narrow tile view uses two columns and does not overflow the page horizontally.
