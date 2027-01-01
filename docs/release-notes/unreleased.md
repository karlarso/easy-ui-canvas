# Unreleased

## 简体中文

- 列表可以保存一份设计系统镜像（`<runtime>/design-system/`）。`/ds/` 自动渲染浅色 / 深色展示页：按分类预览 token，并在隔离 iframe 中展示每个组件状态。尚未安装时显示空状态，并指向 `/ds/spec.md` 与 `uic ds push <dir>`。
- `/ds/` 改为全屏模拟器工作台：左侧目录可在组件和 Token 之间切换并搜索，右侧用手机 / 平板 / 桌面尺寸预览当前组件的全部状态，浅色 / 深色会同时切换工作台外壳和预览，且不重载 iframe。
- `GET /ds/spec.md` 提供中英文规范。`PUT /api/design-system` 使用与其他远程写入相同的 token，校验失败返回结构化错误，并且不会破坏已安装的镜像。
- 命令行新增 `uic ds spec|validate|push` 和 `canvas.py ds spec|validate|push`。列表示例见 `examples/design-system-sample/`。列表页「设计系统」入口在右侧，紧挨「画布 / 已归档」左侧。

## English

- A list can store one design-system mirror under `<runtime>/design-system/`. `/ds/` auto-renders a light/dark showcase: tokens grouped by category, and each component state in an isolated iframe. When nothing is installed, the page explains `/ds/spec.md` and `uic ds push <dir>`.
- `/ds/` is now a full-screen simulator workbench: the catalog switches between Components and Tokens with live search, and the stage previews every state of the selected component at phone, tablet, or desktop size. Light/Dark updates both the shell and the preview without remounting the iframe.
- `GET /ds/spec.md` serves the English and Chinese specification. `PUT /api/design-system` uses the same remote-write token as the other writes, returns a structured error list on validation failure, and leaves an existing mirror unchanged.
- The CLI adds `uic ds spec|validate|push` and `canvas.py ds spec|validate|push`. A sample lives at `examples/design-system-sample/`. The list page puts the Design System link on the right, immediately left of Canvases / Archived.
