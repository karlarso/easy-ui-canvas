# Unreleased

## 简体中文

- 列表可以保存一份设计系统镜像（`<runtime>/design-system/`）。`/ds/` 自动渲染浅色 / 深色展示页：按分类预览 token，并在隔离 iframe 中展示每个组件状态。尚未安装时显示空状态，并指向 `/ds/spec.md` 与 `uic ds push <dir>`。
- `/ds/` 改为全屏模拟器工作台：左侧目录可在组件和 Token 之间切换并搜索，右侧用手机 / 平板 / 桌面尺寸预览当前组件的全部状态，浅色 / 深色会同时切换工作台外壳和预览，且不重载 iframe。
- 展示页和工作台预览的自有颜色全部改用 `--euc-ds-*` / `--euc-sim-*`，不再读取设计系统里可能表示浅色表面的 `--muted`、`--border` 等变量。组件说明和状态标签在浅色、深色下都保持清晰对比。
- Tokens 页的字体预览同时给出中英句子和一小段中英段落，并按该 token 应用字体、字号、字重或行高。
- `GET /ds/spec.md` 提供中英文规范。`PUT /api/design-system` 使用与其他远程写入相同的 token，校验失败返回结构化错误，并且不会破坏已安装的镜像。
- 命令行新增 `uic ds spec|validate|push` 和 `canvas.py ds spec|validate|push`。列表示例见 `examples/design-system-sample/`。列表页「设计系统」入口在右侧，紧挨「画布 / 已归档」左侧。
- 画布可在 `project.json` 设置 `"design_system": true`。绑定后，平铺、流程和 `/m/` 会自动注入镜像的 token / 组件样式，并把 `body.dark` 同步为每个 `.phone` 上的 `data-theme`。已安装镜像时，`new` 默认绑定；`--no-design-system` 可关闭。
- 绑定画布的快照会冻结 `_ds/`。之后更新线上镜像不会改变旧快照。离线 ZIP 会带上 `_ds/` 和相对路径，断网也能切换浅色 / 深色。
- `GET /ds/summary.md` 以及 `uic ds summary` / `canvas.py ds summary` 提供给 Agent 的 token 与组件速查表。

## English

- A list can store one design-system mirror under `<runtime>/design-system/`. `/ds/` auto-renders a light/dark showcase: tokens grouped by category, and each component state in an isolated iframe. When nothing is installed, the page explains `/ds/spec.md` and `uic ds push <dir>`.
- `/ds/` is now a full-screen simulator workbench: the catalog switches between Components and Tokens with live search, and the stage previews every state of the selected component at phone, tablet, or desktop size. Light/Dark updates both the shell and the preview without remounting the iframe.
- Showcase chrome and simulator labels now use only `--euc-ds-*` / `--euc-sim-*` colors, so imported tokens such as `--muted` or `--border` cannot wash out descriptions, state labels, or catalog text. Component descriptions and state labels keep WCAG AA contrast in both light and dark modes.
- Typography tokens now preview both a Chinese-and-English sentence and a short bilingual paragraph, using that token’s family, size, weight, or line height.
- `GET /ds/spec.md` serves the English and Chinese specification. `PUT /api/design-system` uses the same remote-write token as the other writes, returns a structured error list on validation failure, and leaves an existing mirror unchanged.
- The CLI adds `uic ds spec|validate|push` and `canvas.py ds spec|validate|push`. A sample lives at `examples/design-system-sample/`. The list page puts the Design System link on the right, immediately left of Canvases / Archived.
- A canvas can set `"design_system": true` in `project.json`. Bound tile, flow, and `/m/` pages auto-inject the mirror tokens and components, and sync `body.dark` onto `data-theme` on every `.phone`. When a mirror is installed, `new` binds by default; `--no-design-system` opts out.
- Snapshots of a bound canvas freeze `_ds/`. Later live mirror updates do not restyle old snapshots. Offline ZIP export bundles `_ds/` with relative links so Light/Dark still works with no network.
- `GET /ds/summary.md` and `uic ds summary` / `canvas.py ds summary` print an agent cheat sheet of tokens and components.
