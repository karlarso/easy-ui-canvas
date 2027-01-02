# Unreleased

## 简体中文

- 平铺画板上，帧自己的 `[data-frame-id]` 样式不能再把外层 `<article class="frame">` 拉高或涂上背景、内边距，标题栏也不再被这些画面级样式污染。`--*` 自定义属性仍会传到 `.phone` 里。流程视图和 `/m/` 手机预览同样保持外层透明、由 `.phone` 作为屏幕容器。
- Agent 说明写明：`[data-frame-id]` 在外层 article 上，只用于限定范围和定义 `--*`；画面背景、颜色、内边距、高度和溢出写在 `.phone` 或内部根容器。改完画布后要检查整块平铺画板，不能只看单帧导出预览。

## English

- On the Tile board, a frame's own `[data-frame-id]` CSS can no longer stretch the outer `<article class="frame">` or paint it with a background or padding, and those screen-level rules no longer restyle the title bar. `--*` custom properties still inherit into `.phone`. Flow view and the `/m/` phone preview keep the outer shell transparent, with `.phone` as the screen container.
- The agent guide states that `[data-frame-id]` sits on the outer article and is only for scoping and `--*` definitions; screen background, color, padding, height and overflow belong on `.phone` or an inner root. After editing a canvas, check the full Tile board, not only a single-frame export preview.
