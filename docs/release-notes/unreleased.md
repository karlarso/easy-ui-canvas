# Unreleased

## 简体中文

- 列表、画布、评论、弹窗、`/agent` 和 `/m/` 共用 `--euc-*` 设计规范：64px 列表顶栏、48px 画布工具栏、30px 控件、12px 弹窗圆角，以及 Lucide 画笔品牌图标。
- 列表在桌面和窄屏都使用连续表面与细分隔行。窄屏的「手机预览」仍是直接打开的大按钮，「重命名」留在「更多」之外。
- 评论面板去掉处理状态：不再显示状态筛选、状态标签、每条评论的状态下拉框和批量标记。已有 `comments.json` 里的 `status` 字段仍可读取。
- 画布舞台使用 16×16 点阵。窄屏平铺改为两列，页面本身不出现横向滚动。
- 列表顶栏改为一行：Agent 指南和复制紧挨标题，画布/已归档在右侧。表格增加项目列，时间显示为 YYYY/MM/DD HH:mm。重命名改为弹窗。已归档行直接提供打开、手机预览和恢复。
- 画布顶栏改为侧栏图标、标题旁的版本按钮和右侧更多菜单。评论卡片显示编号，画板上有对应编号标记。流程视图保持一次一帧的点按跳转和右侧状态栏。`/agent` 渲染 Markdown，`/m/` 增加画面导航。
- 画布缩放只改变画板。工具栏、评论面板和窄屏底栏保持原来的大小；流程视图里 Ctrl/⌘ 加滚轮或加减键也不会把整页放大。
- 打开评论面板后，画板会上移，避免小地图挡住画面。
- 画布顶栏不再单独放「导出」。桌面和窄屏都从右侧「更多」菜单打开导出。
- 桌面画布顶栏在「更多」前始终显示「设计说明」。窄屏仍从「更多」打开。没有 `DESIGN.md` 时，点击会提示「当前画布还没有设计说明（DESIGN.md）」。画布和列表的「更多」菜单项都带图标。
- 桌面画布顶栏的「手机预览」改成和「设计说明」一样的边框按钮。「导出」和「导出评论」改用下载图标。
- 桌面列表的「画布」和「已归档」里，「手机预览」也改成同样的边框按钮。窄屏列表仍是原来的大按钮。
- 桌面画布顶栏的「手机预览」移到「添加评论」左边，「设计说明」放在「手机预览」和「添加评论」之间。
- 缩放加减号、评论编号、列表「操作」列和小地图视口框都按控件中心对齐。
- 画布左上角改为侧栏按钮，打开当前列表里的画布。`/agent` 左上角返回列表，附加说明也改在这一页编辑。列表顶栏只留「Agent 指南」和「复制」。
- 列表里点画布名称，以及已归档的「打开」，都在当前标签页打开画布。
- 画板上的评论编号和评论列表里的编号改成彩色圆底、白色数字。同一条评论在两处颜色相同。
- 界面主色改为灰阶：浅色用 `#18181b`，深色用 `#f4f4f5`，主色上的文字和图标保持对比。评论编号仍用原来的彩色。
- 列表页复制 Agent 链接或指令后，不再在顶栏下方显示「已复制链接」。复制按钮会短暂变成「已复制」。锁定、重命名、归档这类结果改在底部浮层提示，不再把列表往下推。`/agent` 的复制和保存也改在按钮上反馈。

## English

- The list, canvas, comments, dialogs, `/agent`, and `/m/` share the `--euc-*` design tokens: a 64px list bar, a 48px canvas toolbar, 30px controls, 12px dialog radius, and the Lucide paintbrush brand mark.
- The list uses one continuous surface and hairline rows on desktop and narrow screens. On a narrow screen, Mobile preview stays the large direct-open control, and Rename stays outside More.
- The comments panel no longer shows processing status: the status filter, status labels, per-comment status menu, and bulk mark controls are gone. Existing `comments.json` files may still contain a `status` key.
- The canvas stage uses a 16×16 dot grid. Narrow tile view uses two columns and does not overflow the page horizontally.
- The list bar is one row: Agent guide and Copy sit beside the title, and Canvases / Archived sits on the right. The table adds a Project column, and times use YYYY/MM/DD HH:mm. Rename opens a dialog. An archived row offers Open, Mobile preview, and Restore directly.
- The canvas bar uses a sidebar icon, a version button beside the title, and a More menu. Comment cards and artboards share the same numbers. Flow view keeps one-frame click-through and the side status panel. `/agent` renders Markdown, and `/m/` adds frame navigation.
- Canvas zoom changes only the board. The toolbar, comments panel, and narrow bottom bar keep their size. In Flow view, Ctrl/⌘ with the wheel or with plus and minus no longer zooms the whole page.
- Opening the comments panel shifts the board so the minimap does not cover a phone.
- The canvas bar no longer has a separate Export button. Desktop and narrow screens open Export from the More menu.
- The desktop bar always shows Design notes before More. A narrow canvas still opens Design notes from More. If the canvas has no `DESIGN.md`, the click shows a toast. Canvas and list More menu items include icons.
- Desktop Mobile preview is a bordered button like Design notes. Export and Export comments use a download icon.
- On the desktop list, Mobile preview is the same bordered button on both Canvases and Archived. The narrow list keeps the large button.
- On the desktop canvas bar, Mobile preview sits left of Design notes, and Design notes sits immediately left of Add comment.
- Zoom plus and minus, comment number badges, the list Actions header, and the minimap viewport box are centered in their controls.
- The canvas bar opens a canvas list drawer from the top-left. `/agent` returns to the list from the top-left, and Additional instructions are edited on that page. The list bar keeps Agent guide and Copy.
- On the list, the canvas name and the archived Open link open the canvas in the same tab.
- Comment numbers on the artboard and in the comments list use a colored circle and a white digit. The same comment uses the same color in both places.
- The host accent is grayscale: `#18181b` in light theme and `#f4f4f5` in dark theme, with contrasting text and icons on primary controls. Comment number colors stay chromatic.
- After copying an Agent link or instruction on the list page, the page no longer shows “Copied the link” under the header. The Copy button briefly reads Copied. Lock, rename, and archive results use a floating notice instead of pushing the list down. Copy and save on `/agent` also confirm on the button.
