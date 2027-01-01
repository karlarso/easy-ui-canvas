# Unreleased

## 简体中文

### 界面
- 新增共用样式 `assets/euc-ui.css`，用 `--euc-*` 变量统一列表页和画布的蓝灰浅色 / 深色配色。列表页和画布都会加载这份样式；导出包也会带上它。
- 列表页收成一层：顶部合成一条 64px 栏，整页使用同一块表面，表格不再套白卡片。行操作改为右侧文字按钮。窄屏仍用卡片，手机预览仍是大按钮，重命名仍在「更多」外面，锁定和归档仍在「更多」里。
- 画布工具栏高度改为 48px，常用控件高度 30px、圆角 6px。宿主样式仍只作用在画布自己的界面上，不会进演示帧。
- 产品图标改为 Lucide paintbrush，列表页和画布顶栏以及网站图标都使用它。

## English

### Interface
- Added shared `assets/euc-ui.css` with `--euc-*` tokens for the existing blue-gray light and dark palette. The list page and canvas load it, and exported packages include it.
- The list page is one flat surface: a single 64px top bar, no nested white table card, and right-aligned text row actions. Narrow screens still use cards. Mobile preview stays the large button, Rename stays outside More, and Lock and Archive stay in More.
- The canvas toolbar is 48px tall. Standard controls are 30px tall with a 6px radius. Host chrome styles still stay out of demo frames.
- The product icon is the Lucide paintbrush, shown in the list and canvas headers and as the favicon.
