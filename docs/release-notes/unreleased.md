# Unreleased

## 简体中文

### 界面
- 新增共用样式 `assets/euc-ui.css`，用 `--euc-*` 变量统一列表页和画布的蓝灰浅色 / 深色配色。列表页和画布都会加载这份样式；导出包也会带上它。
- 列表页收成一层：顶部合成一条 64px 栏，整页使用同一块表面，表格不再套白卡片。行操作改为右侧文字按钮。窄屏仍用卡片，手机预览仍是大按钮，重命名仍在「更多」外面，锁定和归档仍在「更多」里。
- 画布工具栏高度改为 48px，常用控件高度 30px、圆角 6px。宿主样式仍只作用在画布自己的界面上，不会进演示帧。
- 产品图标改为 Lucide paintbrush，列表页和画布顶栏以及网站图标都使用它。
- 画布「添加评论」按钮组保持同一条 30px 外边框，各段高度一致，分隔线对齐，浅色和深色模式都如此。
- 评论侧栏、写评论弹窗和其他宿主对话框改用同一套间距、圆角和边框。评论状态改成路径旁的小标签，行内操作改为文字按钮。
- Agent 指南页 `/agent` 和手机预览 `/m/` 也加载共用样式，并使用同一套产品图标。
- 列表页按确认稿收紧：强调色用湖蓝色 `#1385d8`，顶栏只有「Agent 指南」、画布名称和「手机预览」用链接色。刷新状态和说明移到页脚。画布舞台点阵改为 16px。

## English

### Interface
- Added shared `assets/euc-ui.css` with `--euc-*` tokens for the existing blue-gray light and dark palette. The list page and canvas load it, and exported packages include it.
- The list page is one flat surface: a single 64px top bar, no nested white table card, and right-aligned text row actions. Narrow screens still use cards. Mobile preview stays the large button, Rename stays outside More, and Lock and Archive stay in More.
- The canvas toolbar is 48px tall. Standard controls are 30px tall with a 6px radius. Host chrome styles still stay out of demo frames.
- The product icon is the Lucide paintbrush, shown in the list and canvas headers and as the favicon.
- The canvas Add comment group keeps one 30px outer border, even segment heights, and aligned dividers in light and dark mode.
- The comments panel, comment composer, and other host dialogs share the same spacing, radius, and borders. Comment status is a compact pill beside the element path, and row actions are text buttons.
- The Agent guide at `/agent` and the phone preview at `/m/` load the shared stylesheet and use the same product icon.
- The list page follows the approved mockup: the accent is the lake blue `#1385d8`, and only Agent Guide, the canvas name, and Mobile preview use the link color. Refresh status and notes move to the footer. The canvas stage dots use a 16px grid.
