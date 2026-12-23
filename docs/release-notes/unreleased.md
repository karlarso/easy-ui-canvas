# Unreleased

## 简体中文

列表页原来的「给 Agent」改成一组按钮：「Agent 指令」仍打开原来的说明页，「复制」先列出这块列表已绑定的地址（当前页面、局域网、Tailscale、仅本机），点一行就把该地址的 `/agent.md` 复制到剪贴板，并提示已复制。窄屏上这组按钮仍保持一行，页面不横向滚动。

已归档画布可以只读打开。归档在 `canvas.json` 写入 `archived_at`，目录仍留在 `canvases/<编号>/`，不再移入 `trash/`。锁定和归档不能同时成立：锁定的画布要先解锁才能归档；已归档的画布要先恢复才能锁定、改名、评论、回复或做快照。`/c/<编号>/` 和 `/c/<编号>/m/` 会先找 `canvases/`，再找旧的 `trash/`（同一编号有多份时用时间最新的那份）。画布页顶部有只读横幅「已归档（只读）」，改名、添加评论、评论写入和「复制给 AI / 导出评论」都会隐藏。列表「已归档」里可以点名称打开画布，也可以用「手机预览」；「更多」里仍只有恢复。旧的 `trash/` 目录仍会列出并只读打开，恢复时移回 `canvases/<编号>/` 并去掉 `archived_at`。服务启动时不会自动搬迁 `trash/`。`GET /c/<编号>/api/project` 和 `GET /c/<编号>/healthz` 增加布尔值 `archived`。已归档画布上的评论和改名写入返回 405；`POST /api/lang` 仍可用。

列表和所有画布现在由同一个列表服务、同一个端口提供。画布在 `/c/<编号>/`，手机预览在 `/c/<编号>/m/`。`/c/<编号>` 会跳到带斜杠的地址。新画布目录是 `canvases/<编号>/`；已有的 `canvases/<端口>-<编号>/` 仍会读取，两份同时存在时用没有端口前缀的那份。归档后 `/c/<编号>/` 返回 404。恢复会放回 `canvases/<编号>/`。列表不再显示端口和运行状态，也不再提供启动或停止。未归档的画布都可以打开和预览；点名称打开画布。不论宽窄，操作顺序是「改名」、「手机预览」、「更多」；「更多」里是锁定或解锁，分隔线下面是归档。宽屏上点「手机预览」打开二维码弹窗（和画布页同一套地址选择、复制和二维码），目标是 `/c/<编号>/m/`。窄屏上点「手机预览」直接打开 `/c/<编号>/m/`。锁定不再要求画布正在运行，未锁定的画布可以直接归档。从多端口版本升级时，先停掉残留的旧 `canvas.py serve` 进程。`ensure-list` 发现列表 healthz 没有 `routing: "path"` 时会自动重启该列表。`serve --project-dir` 仍可在单独端口预览一个项目目录。列表页同时打开多帧时，服务会接受更多排队连接，避免后到的请求被断开。归档成功提示里的长路径会换行，窄屏不再被撑出横向滚动。

平铺视图可以框选添加评论。顶栏按钮显示「添加评论 C/V」，旁边有点选和框选两个图标按钮；`C` 开关点选，`V` 开关框选。框选时悬停元素不画出点选那种虚线框，鼠标进出屏幕也不会闪一下屏幕描边。在画布上拖出矩形后写下意见。评论记下框的位置和框到的元素。流程视图仍只能点选。侧栏「定位」会把镜头移到该区域并短暂画出选框。「复制给 AI」和「复制这条评论」的开头会带上正在看的画布地址；框选评论里的区域坐标写成整数。

「历史版本 ▾」里，每个版本行右侧的复制链接会先弹出这块画布当前已绑定的地址。每一行是这个版本在该地址上的完整链接（`?rev=<版本号>`，流程视图再带上 `#view=flow&frame=<当前帧>&rev=<版本号>`），并标出局域网、Tailscale、仅本机或绑定地址。当前打开的地址只出现一次，并且排在最前。点一行就把该链接复制到剪贴板，提示「已复制 … 链接」，然后关掉弹窗。历史菜单保持打开，页面也不切换版本。关闭按钮、按 Esc，或点弹窗外面，都会关掉弹窗且不复制。如果没有返回绑定地址，弹窗仍给出当前页面的链接。横幅上的「复制此版本链接」仍直接复制当前页面的地址。地址来自打开时重新读取的 `GET /api/preview-hosts`（和「手机预览」用的是同一份正在监听的地址，`0.0.0.0` 和 `::` 不会变成链接）。

画布列表的表格不再折行。表头、编号、名称、下面的项目路径、端口、状态、创建时间和操作按钮都保持一行。窗口变窄时，名称和过长的路径在列宽里用省略号截断，鼠标悬停可以看到全文；短列仍尽量保持完整，表格不会出现横向滚动。窄屏卡片里的标题、路径和编号同样不折行。

添加评论时，如果某一帧（或批注）里的 `data-ui-id` 重复、无效，或用了保留名 `screen`，接口返回这条说明本身，例如「元素 ID 重复或无效：screen」。项目配置缺少必填项时，返回的是「配置缺少 …」。以前这两句在翻译时参数名和占位符撞车，页面上只能看到 `tr() got multiple values for argument 'key'`。`screen` 仍然不能当作元素 id。`/agent.md` 写明不要使用 `data-ui-id="screen"`。

画布列表可以锁定正在运行的画布。锁定写在该画布的 `canvas.json`（`locked`、`locked_at`），列表里置顶（多个锁定按锁定时间从新到旧），名称旁有锁标记。锁定期间列表、命令行和其他入口都不能停止或归档，必须先解锁；进程自己退出或无响应后，锁定仍在，仍可解锁，但不能再次锁定。解锁后取消置顶，停止和归档按该状态原来的规则回来。已停止的锁定画布仍可启动。改名仍同时写两份 JSON，并保留锁定字段。桌面和窄屏的操作顺序都是「改名」、「手机预览」、「更多」，「更多」里是锁定或解锁，分隔线下面是归档。桌面（宽于 700px）上这个菜单悬浮在按钮旁，盖住下面的内容，不把这一行撑高。窄屏仍在卡片里展开，卡片跟着变高。已归档页不加锁定，恢复仍可用。

平铺视图里，画面标题折成多行时，标题栏会跟着变高（仍至少 68px），标题和副标题都留在标题栏里，副标题不再压到下面的手机屏幕上。同一行的每块屏幕都用这一行里最高的标题栏，手机上下对齐；下面的行和后面的分组整行下移。标题只有一行时，标题栏仍是原来的 68px。标题右侧仍留出复制引用和手机预览两个按钮的位置。

具体画布也提供 `GET /agent` 和 `GET /agent.md`。内容和列表上同一语言的那份相同，包括运行目录里的 `AGENT.custom.md`，不会另存一份。`?lang=zh` 或 `?lang=en` 仍只影响这一次；不带时跟随已保存的语言。读写附加说明仍只在列表上（`/api/agent-custom`）。说明开头改为先看这个地址的 `/healthz`：`service` 是 `ui-canvas` 时，这是具体画布，列表在同一主机，端口用这里的 `list_port`；`service` 是 `ui-canvas-list` 时，这个地址就是列表。

画布列表可以查看已归档的画布，并把它恢复回正常列表。归档仍然只是把画布目录移进运行目录的 `trash/<时间>-<端口>-<编号>/`，文件、评论和历史快照都留在这个目录里，不会删除，编号也不会拿去发给新画布。「画布 / 已归档」和「给 Agent」、附加说明在同一行，靠右，不单独占一行；窄屏放不下就跟这一行换行。默认列表不变，仍不包含已归档的画布。「已归档」列出这些目录（名称、编号、原来的端口、归档时间）。恢复会把该目录移回 `canvases/`，内容和历史都还在，画布以停止状态出现在正常列表里；原来的端口空着就继续用，被占用了就换一个空端口。桌面上恢复是表格里的按钮。窄屏（不超过 700px）上，大按钮仍是「手机预览」（已归档的画布没在运行，所以不可点），「恢复」在「更多」里。接口是 `GET /api/canvases?archived=1` 和 `POST /api/canvases/<id>/restore`；命令行是 `list --archived` 和 `restore --canvas <id>`。

画布列表页上的「移除」操作文案改为「归档」（确认弹窗、状态提示、页脚说明及英文对应文案 `Archive` 同步调整），更准确反映该操作只是将画布目录移入运行目录下的 `trash/`（不会直接删除、可手动恢复，且编号不再复用），接口与命令行 `remove` 保持不变。

`/agent.md`（中英文）新增「设计文档：`DESIGN.md`」规范：明确 `DESIGN.md` 与画布版本一一对应、禁止在文档内堆砌版本历史或废弃功能对比；要求跨版本时严格按「先 `snapshot` → 升 `revision` → 覆盖重写 `DESIGN.md`」执行，写明推荐的 4 部分结构与不写项，并区分设计继续与开发交付两种读取用法。导出交接 ZIP 时生成的 `HANDOFF.md` 也补充了对包内 `DESIGN.md` 的阅读指引。

「历史版本 ▾」菜单里，下方每一个版本行（包括所有有效快照，以及尚未保存快照时的当前最新版本——因此即使画布目前只有一个版本、零快照，也会展示该只读版本行）右侧都增加了复制链接图标按钮；第一行「回到最新版本」不提供复制链接按钮。点击复制按钮会直接复制带 `?rev=<版本号>` 的链接（流程视图下附带 `#view=flow&frame=<当前帧>&rev=<版本号>`），不会切换当前页面也不会关掉菜单。第一行始终展示服务端最新的 `current_revision`、始终可选，若打开的标签页落后于服务端最新版本，会标出「有新版本」并在点击后重载到最新版本。点选或通过 `?rev=<当前版本号>` 打开尚未保存快照的当前版本（包括桌面端和 `/m/` 手机预览页）时，会以实时文件只读预览该版本；等该版本日后保存快照并升版后，同一条链接会自动指向归档快照。菜单同时复用已拉取的快照列表并在后台静默刷新，服务端 GET 请求也不再重复解析全部帧 HTML，避免帧数或文件较大时「加载中」卡顿。

平铺视图每块屏幕的标题栏右上角改为直接展示「复制」和「手机」两个图标按钮：点复制图标保持原有「复制引用名称」的多行引用文本复制行为，点手机图标直接复用顶栏手机预览弹窗并指向该屏幕（`?start=<frameId>`，历史版本附带 `&rev=<rev>`），副标题显示当前屏幕名称。流程视图右上角仍保持直接复制引用名称；静态导出页面每块屏幕右上角直接提供手机预览按钮。

导出的首页是所选版本的画布本身：同一套页面、样式和脚本，平铺位置、分组、批注块、缩放和流程都跟那一版一致。评论、历史切换、再导出、列表、改名和指向正在运行的画布的引用不会留在包里，也不会再去请求画布服务。设计说明用的是这一版的 `DESIGN.md`；这一版没有，就说明没有，不会改用现在的文件。手机打开首页会进入包内的手机预览，没有返回画布的新按钮。电脑和平板仍停在画布上。用文件打开时，点「手机预览」直接进入包内的手机页。放在 http(s) 网站上时，仍是原来的二维码和复制链接，地址是本包里的 `m/index.html`。

导出 UI 稿的响应头 `X-UI-Frame-Count` 是这次 ZIP 里的帧数，和包内 `project.json`、交接说明里的页面表、以及 `m/index.html` 的画面数相同。带 `rev` 时这个数来自该快照的同一次导出。不带 `rev` 时仍是实时画布，计数也来自这次导出。

点「导出 UI 稿」会先弹出版本列表。每次打开都重新读取，最新版本（实时画布）排在第一并默认选中，不是正在看的历史版本，也不是上次的选择。确认后下载所选版本；取消或 Esc 不下载，也不改变当前画布。历史版本只读那份快照里的帧、`flow_start` 和当时的 `media/`。快照里没有的图片不会改用现在的文件补上。不带 `rev` 的 `GET /api/export-ui` 仍导出实时画布。

导出的 ZIP 在 `index.html` 上增加手机预览入口，打开包内的 `m/index.html`。入口文字、预览页标题和提示跟导出时的界面语言走：中文是「手机预览」，英文是 Mobile preview。不看画布名称。语言来源和画布页面一样，先是这次请求的 `X-UIC-Lang`，否则已保存的语言，否则浏览器语言；都不是中文时用英文。起点和画布 `/m/` 相同：`?start=` 指向已有帧时用它，否则 `project.json` 的 `flow_start`，否则第一帧。画面里的 `data-goto` 可以点，浏览器返回也沿这条路径回去。没有 `data-goto` 的按钮只提示到此为止，不会登录或保存。图片用包内相对路径。解压后用浏览器直接打开，或放在静态网站的子路径下，都不需要原来的画布服务。

「手机预览」里的地址选择不再用系统下拉菜单。点一下展开，点一行就收起；Esc 或点菜单外面只关掉菜单。字体、圆角、边框和选中底色跟这个弹窗一致，选中项不是系统蓝底。地址、默认当前页面、二维码和复制没有改。

画布工具栏「手机预览」仍是原来的弹窗。打开时重新读取这块画布实际在听的地址。默认选中、排在第一位的是当前页面的地址（协议、主机、端口不变，路径仍是 `/m/`，历史版本带 `?rev=`）。局域网或 Tailscale 地址不会抢这个默认项；当前若是 localhost 或回环地址，也不会被换成别的地址，弹窗会说明手机打不开它，有其他地址时可以在同一个弹窗里切换。切换后二维码、链接文字和「复制预览链接」是同一个地址。`0.0.0.0` 和 `::` 只表示监听范围，不会变成二维码。只监听到一个可分享地址时不显示选择器。列不出来时仍保留当前页面的链接，并说明其他地址没列出来。服务在某个地址上监听，并不表示手机一定能打开它。

列表页可以写一段附加说明（Markdown），按钮在「给 Agent」旁边。文字保存在运行目录的 `AGENT.custom.md`，升级 `app/` 或执行 ensure-list 都不会删掉它。`GET /agent.md` 和 `GET /agent`（中文和英文）会在内置说明之后加上同一段文字，标题固定为 `## Additional instructions`。文件不存在，或去掉空白后为空，就不加这一节。超过 64 KiB 会拒绝（413）。保存和列表上的其他写操作一样，只接受同源请求。这是整份列表共用的一段，不是某一块画布的 `DESIGN.md`。编辑用 `GET` / `POST /api/agent-custom`（`{"markdown":"..."}`）。

添加评论的框里，元素说明旁边有「复制元素地址」。点一下把当前画布、正在看的版本和这个元素的评论目标 id 复制到剪贴板，按钮会短暂变成「已复制」，并弹出提示。评论框不关闭，已写的意见还在，也不会因此保存评论。复制出来的文字是：

```
UI Canvas 元素地址
画布：<画布源站>/（canvas id: #12）
版本：v3
画面：home（Home）
元素：继续
元素 ID：home--continue
```

画布那一行和「复制画面引用」相同。版本是这个标签页加载时的 `project.revision`（评论记在这个版本上），不是最新快照，也不是之后才提高的版本号。元素 ID 就是评论的 `target`（`<帧 id>--<data-ui-id>`、整帧 `<帧 id>--screen`、`<帧 id>~title`、`<帧 id>~subtitle`、`group~<分组>~title`、`~note~<批注 id>`）。分组标题条和批注块没有帧，画面那一行是「画面：画布」。换了元素层级再复制，用的是当前选中的那一层。`/m/` 没有这个按钮。

`/agent.md` 写明：历史版本（`GET /api/snapshots`）只列出 `snapshots/` 下的目录。只提高 `project.revision` 不会产生历史记录。同一版本已有的快照不会被覆盖；没有快照的中间版本之后无法恢复。要出现在历史版本里的改动，先对当前版本执行 `snapshot`，再提高 `revision`。

「历史版本」菜单第一项是「回到最新版本」。正在看快照时，点它或横幅上的同名按钮会立刻回到可编辑的实时画布：只读横幅消失，地址里的 `?rev=` 去掉，不再弹出确认。已经在最新版本上时，这一项标成当前，点它只关闭菜单。目录名与当前版本号相同的快照仍标成只读快照（版本号碰巧相同）；点那一行仍打开快照，不会回到实时画布。

查看历史版本时，横幅上有「复制此版本链接」。复制出的地址是当前画布源站加上 `?rev=<快照 id>`（和「历史版本」菜单、`/m/?rev=` 用的是同一个 `snapshots/` 目录名）。在新标签页打开会停在这个历史版本，只读，不会改成当前的 `project.revision`。正在看流程视图时，链接还会带上 `#view=flow&frame=<帧 id>&rev=<同一 id>`。回到最新版本后，地址里的 `rev` 会去掉。快照 id 无效或读不到时，仍打开当前版本。手机预览 `/m/?rev=` 本来就会打开对应快照，这次没有改它。

列表说明更正两处。`new` 从 `--from` 复制 `project.json`、`DESIGN.md`（若有）、`README.md`（若有）、`frames/` 和 `media/`，不复制 `pages/`、`previews/`、`index.html` 或 `HANDOFF.md`。`GET <canvas-origin>/api/design` 返回 `{"markdown":"..."}` 或 `{"markdown":null}`（依赖可读的 `project.json`；过大为 413）。

`/agent.md` 里的 `DESIGN.md` 改为画布级设计说明：给人只读，也给后续 Agent 接手。新建画布时尽量写一份；意图变了再改，只改某一帧外观不必动。写目标、关键流程、约束、未决问题；文案和布局细节放在 `frames/` 与评论。

仓库根目录增加短的 `AGENTS.md`：日常使用指向正在运行列表的 `<列表源站>/agent.md`，部署看 `DEPLOY.md`。

使用 skill 已停用。`SKILL.md` 已删除。部署不再询问是否安装它，也不再把仓库复制或链接到工具的 skill 目录。原先「已有部署上只安装 skill」一节改为拒绝安装，并指向 `<列表源站>/agent.md`。已经装过的副本不要再用来操作这个实例；正在运行的列表说明才是依据。日常使用就是抓取那个页面。部署只看 `DEPLOY.md` / `DEPLOY.zh-CN.md`。

列表页有「给 Agent」入口，打开 `/agent`。同一份说明的纯 Markdown 在 `/agent.md`（`?lang=zh` 或 `?lang=en` 可指定这一次的语言），助手可以用 curl 读取。地址相对于列表源站，列表以 `--bind auto` 启动时 Tailscale 和局域网都适用。部署说明仍是 `DEPLOY.md`。窄屏卡片上，操作顺序是改名、手机预览、更多；手机预览仍是大按钮，锁定或解锁和归档在「更多」里。改名仍通过 `rename_canvas` 同时写入 `canvas.json` 和 `project.json`。

从流程视图切到平铺视图时，平铺会把流程里当前这一帧放到视口正中，缩放保持不变。在流程里翻页时不会提前改平铺的位置；回到平铺之后再拖动画布，也不会被拉回那一帧。流程里没有当前帧时，平铺停在原来的位置。从平铺进入流程仍从浏览入口开始。

画布可以改显示名称。列表每行有「改名」；画布页顶栏标题可以点，标题旁也有铅笔。两次都会同时写入 `canvas.json` 的 `name` 和 `project.json` 的 `name`。目录名、端口、画布编号、项目 id、版本号都不变，也不会写快照。名称会去掉首尾空白，不能为空，最长 100 个字符。

画布列表在窄屏（宽度不超过 700px）改成一张卡片一个画布：标题、状态、编号和端口。大按钮是「手机预览」（运行中打开 `/m/`，否则不可点），至少 44px 高。改名在大按钮旁边，「更多」里是锁定或解锁，归档仍在分隔线下面，并且仍要确认。语言选择单独一行，不再和标题挤在一起；页脚的安全说明默认收起。更宽的屏幕仍是原来的表格，手机预览仍是单独的按钮。改名仍走 `POST /api/canvases/<id>/rename`，同时写入两份 JSON。

手机预览页（`/m/`）每次打开或刷新都从浏览入口开始：地址里的 `?start=`（指向已有帧时），否则 `project.json` 的 `flow_start`，否则第一帧。刷新不会回到刷新前那一屏，地址栏里的帧哈希也会被去掉。画布里的流程视图不变，刷新仍停在地址栏哈希对应的那一帧。

打开中的画布会把评论写在它加载时的版本上。之后 agent 提高了 `project.revision`，这个标签页仍能新增、修改、删除评论，不会因为版本不一致被拒绝，也不会被自动刷新成新版本。这些评论记在浏览器打开的那个版本下。只看当前版本的 `comments` 会漏掉它们；输出里的 `other_revisions` 表示还有别的版本，需要加 `--all`。

升级到编号画布之后，不要再用已经装上的旧副本操作同一个 runtime。旧版的 `dir_ports` 看不到编号目录，给新画布选端口时可能选到已经被占用的端口。

## English

The list page’s For agents control is now a button group. Agent Guide still opens the same guide page. Copy opens a dialog of this list’s bound addresses (this page, LAN, Tailscale, this computer only); choosing a row copies that address’s `/agent.md` URL and shows that it was copied. On a narrow screen the group stays on one line and the page does not scroll sideways.

Archived canvases can be opened read-only. Archive writes `archived_at` in `canvas.json` and leaves the directory in `canvases/<id>/`; it is no longer moved to `trash/`. Lock and archive cannot both apply: a locked canvas must be unlocked before archive, and an archived canvas must be restored before lock, rename, comment, reply or snapshot. `/c/<id>/` and `/c/<id>/m/` look in `canvases/` first, then the newest legacy `trash/` directory for that id. The canvas page shows a read-only banner, “Archived (read-only)”, and hides rename, comment mode, comment writes, Copy for AI and Export comments. On the Archived list the name opens the canvas and Mobile preview works; More still has only Restore. Legacy `trash/` directories are still listed and served read-only; restore moves one back to `canvases/<id>/` and clears `archived_at`. Startup does not auto-migrate `trash/`. `GET /c/<id>/api/project` and `GET /c/<id>/healthz` add boolean `archived`. Comment and rename writes on an archived canvas return 405; `POST /api/lang` still works.

The list and every canvas are now served by the same list process on one port. A canvas is at `/c/<id>/`, and the phone preview is at `/c/<id>/m/`. `/c/<id>` redirects to the slash form. New canvas directories are `canvases/<id>/`. Existing `canvases/<port>-<id>/` directories are still read; when both exist, the name without a port prefix wins. An archived canvas returns 404 on `/c/<id>/`. Restore puts the directory back at `canvases/<id>/`. The list no longer shows a port or a running status, and it no longer offers Start or Stop. Every non-archived canvas can be opened and previewed. Click the name to open the canvas. At every width the actions are Rename, then Mobile preview, then More. More has Lock or Unlock, and Archive under the separator. On a wide list, Mobile preview opens the QR dialog used on the canvas page, aimed at `/c/<id>/m/`. On a narrow list, Mobile preview opens `/c/<id>/m/` directly. Lock no longer requires a running canvas, and an unlocked canvas can be archived directly. After upgrading from a multi-port version, stop any leftover `canvas.py serve` processes. `ensure-list` restarts a list whose healthz has no `routing: "path"`. `serve --project-dir` can still preview one project directory on its own port. The list process accepts a larger queue of simultaneous connections, so a canvas page that opens several frames at once does not drop the later requests. A long archive message wraps, so a narrow list page does not scroll sideways.

The Tile view can add a comment by dragging a rectangle. The toolbar button reads “Add comment C/V”. Next to it, two icon buttons choose point-select or box-select; `C` toggles point-select and `V` toggles box-select. In box-select, hovering an element does not draw the point-select dashed outline, and entering or leaving a screen does not flash the phone outline. The comment stores the box and the elements it hit. The Flow view stays point-select only. Locate on a box comment centres that region and briefly draws the rectangle. Copy for AI and Copy this comment include the canvas URL on screen, and a box comment prints region coordinates as integers.

In History, the copy-link button on a version row opens a dialog of the addresses this canvas is listening on. Each row is that version’s full link on that address (`?rev=<id>`, and `#view=flow&frame=<current frame>&rev=<id>` in the Flow view), labelled LAN, Tailscale, this computer only, or bound address. The address of the open page is listed once and first. Choosing a row copies that link, shows “Copied link for …”, and closes the dialog. The History menu stays open and the page does not switch version. The close button, Esc, or a click on the backdrop closes the dialog without copying. If no bound address comes back, the dialog still offers this page’s link. “Copy link to this version” on the history banner still copies this page’s address directly. The list is read again from `GET /api/preview-hosts` when the dialog opens (the same listening addresses as Mobile preview; `0.0.0.0` and `::` are never links).

The canvas list table no longer wraps. Headers, the id, the name, the project path under it, the port, the status, the created time and the action buttons each stay on one line. On a narrower window the name and a long path truncate with an ellipsis inside the column, and hovering shows the full text. The short columns stay readable, and the table does not scroll sideways. On a narrow card the title, the path and the id stay on one line too.

Adding a comment returns the real reason when a `data-ui-id` in any frame or note is a duplicate, invalid, or the reserved name `screen`, for example "Duplicate or invalid element ID: screen". A project config missing a required field returns "The project config is missing …". Those two messages used to come back as `tr() got multiple values for argument 'key'`, because the translation helper's parameter shared that name with the `{key}` placeholder. `screen` is still not a valid element id. `/agent.md` says not to use `data-ui-id="screen"`.

A running canvas can be locked from the list. The lock is `locked` and `locked_at` on that canvas's `canvas.json`. Locked canvases stay at the top (newest lock first) and show a lock mark beside the name. While locked, stop and archive are refused by the list API, the CLI, and the other entries that stop or archive a canvas; unlock first. If the process then exits or becomes unresponsive, the lock stays, unlock still works, and it cannot be locked again. After unlock it leaves the pinned group, and stop and archive follow that status again. Start still works on a locked canvas that has stopped. Rename still writes both JSON files and keeps the lock fields. On both desktop and narrow screens the actions are Rename, then Mobile preview, then More. Lock or Unlock is inside More, with Archive under the separator. On a wide screen the menu floats over the row and does not make the row taller. On a narrow screen it stays in the card and the card grows. The archived list has no lock action; Restore stays available.

In the tile view, a frame title that wraps grows its title bar (still at least 68px) so the title and subtitle stay inside the bar, above the phone. Every frame in that row uses the row's tallest title bar, so the phones stay level, and later rows and sections move down. A one-line title keeps the 68px bar. The title leaves room on the right for the copy-reference and mobile-preview buttons.

A canvas serves `GET /agent` and `GET /agent.md`. The text matches the list guide in the same language, including `AGENT.custom.md` from the runtime directory. It is not stored a second time. `?lang=zh` or `?lang=en` still forces that one response; otherwise the guide follows the stored language. Reading and writing the additional instructions stays on the list (`/api/agent-custom`). The guide now starts by reading `/healthz` on this address. When `service` is `ui-canvas`, this is a specific canvas and the list is on the same host at `list_port`. When `service` is `ui-canvas-list`, this address is the list.

The canvas list can show archived canvases and restore one to the normal list. Archiving still only moves the canvas directory to `trash/<time>-<port>-<id>/` inside the runtime directory. Files, comments and history snapshots stay in that directory. Nothing is deleted, and the number is not given to a new canvas. The Canvases / Archived switch sits on the right of the same row as For agents and does not take a row of its own. On a narrow screen it wraps with that row. The default list is unchanged and still omits archived canvases. Archived lists those directories (name, id, original port, archive time). Restore moves the directory back under `canvases/`. Content and history come with it, and the canvas shows up on the normal list stopped. Its original port is kept when free; otherwise it gets a free port. On a wide screen, Restore is a button in the table. On a narrow screen (700px and below) the large control is still Mobile preview (disabled for an archived canvas, because it is not running) and Restore is under More. The API is `GET /api/canvases?archived=1` and `POST /api/canvases/<id>/restore`. The CLI is `list --archived` and `restore --canvas <id>`.

On the canvas list page, the “Remove” action is renamed to “Archive” (along with its confirmation prompt, status messages, footer note, and Chinese labels `归档`) to better reflect that the canvas directory is moved to `trash/` inside the runtime directory rather than deleted (restorable by hand, with its number not reused). The HTTP API and `canvas.py remove` CLI command are unchanged.

The agent guide (`/agent.md` in both Chinese and English) now specifies per-revision rules for `DESIGN.md`: each revision keeps its own `DESIGN.md` with only current design and feature specifications, forbids inline changelogs or deprecated feature diffs, requires `snapshot` before raising `revision` and rewriting `DESIGN.md`, outlines the 4-part structure vs. omitted details, and separates design-continuation vs. implementation-handoff reading workflows. Generated `HANDOFF.md` files in exported ZIPs also explicitly point developers to `DESIGN.md` when present.

In the “History ▾” menu, every version row (each valid snapshot, plus the live `current_revision` when it does not have a snapshot yet—so even a single-version canvas with zero snapshots shows a read-only entry and copy-link button) now includes a copy-link icon button on the right; the first row, “Back to latest”, has no copy-link button. Clicking the copy button copies `?rev=<rev>` (plus `#view=flow&frame=<current frame>&rev=<rev>` in the Flow view) without closing the menu or switching versions. The first row always displays the server's `current_revision` and remains selectable; when an open tab is behind the server's latest revision, the row shows a “Newer” tag and reloads onto the latest revision when clicked. Opening `?rev=<current_revision>` (on `/` or `/m/`) before a snapshot directory exists for it shows that version read-only from the live files; once that revision is later snapshotted and bumped, the same URL resolves to the archived snapshot. The menu also reuses cached/in-flight snapshot listings and refreshes in the background, and server GET handlers no longer re-parse every frame HTML file on every request, avoiding slow “Loading…” stalls on large canvases.

Tile-view frame headers now show two direct icon buttons in the top-right corner ("Copy" and "Phone"): clicking the copy button preserves the existing multi-line frame-reference copy ("Copy frame reference"), and clicking the phone button opens the shared Mobile preview modal directly for that frame (`?start=<frameId>`, plus `&rev=<rev>` in history mode, with the frame title in the subtitle). Flow view keeps direct reference copy, and static exports show a direct per-frame mobile preview button.

The exported index is the selected version of the canvas: the same page, stylesheet and script, with that version's tile positions, groups, notes, zoom and flow. Comments, history switching, another export, the list, rename, and links back to a running canvas are not in the package, and the package does not call the canvas service. Design notes are that version's `DESIGN.md`. When that version has none, the page says so. A phone opening the index enters the package phone preview, with no new control back to the canvas. A computer or tablet stays on the canvas. From a local file, Mobile preview opens the package phone page directly. On an http(s) site it is still the existing QR code and copy link, and the address is `m/index.html` in this package.

`X-UI-Frame-Count` on an Export UI response is the number of frames in that ZIP. It matches `project.json`, the page table in the handoff, and the screens in `m/index.html`. With `rev`, the number comes from that snapshot's export. With no `rev`, the export is still the live canvas, and the count comes from that same export.

Export UI handoff first opens a version list. Each time it opens, the list is read again and the latest version (the live canvas) is first and selected. That is not the history version on screen and not the previous choice. Confirm downloads the selected version. Cancel or Esc does not download and does not change the canvas. A history version uses only the frames, `flow_start`, and `media/` stored in that snapshot. A media file that is not in the snapshot is not filled in from the live canvas. `GET /api/export-ui` without `rev` still exports the live canvas.

The exported ZIP adds a phone-preview link on `index.html`, opening `m/index.html` inside the package. The link, the preview title and the prompts follow the language of that export: 手机预览 in Chinese, Mobile preview in English. The canvas name is not used. The language is the same as the canvas page: `X-UIC-Lang` on this request, otherwise the stored language, otherwise the browser language, and English when that is not Chinese. It starts where canvas `/m/` starts: `?start=` when that frame exists, otherwise `flow_start` in `project.json`, otherwise the first frame. `data-goto` links work, and the browser Back button walks that same path. A button without `data-goto` only says the demo ends; it does not sign in or save. Images use paths inside the package. Opening the unzipped files, or hosting the folder on a static site under a subpath, does not need the canvas server.

The address control in Mobile preview is no longer the system dropdown. Click it to open a menu, choose a row and the menu closes; Esc or a click outside the menu closes only the menu. Type, radius, border and the selected row use the same look as the dialog, without the system blue highlight. The addresses, the current-page default, the QR code and copy are unchanged.

Toolbar “Mobile preview” stays in its existing dialog. Opening it re-reads the addresses this canvas process is actually listening on. The default, listed first, is the address of the page you have open (same scheme, host and port; path `/m/`, plus `?rev=` on a history version). A LAN or Tailscale address does not take that default. A localhost or loopback address is not replaced either; the dialog says a phone cannot open it, and you can switch in the same dialog when another address exists. The QR code, the link text and “Copy preview link” always use the address that is selected. `0.0.0.0` and `::` describe the listen scope and are never the QR link. A single shareable address hides the selector. If the lookup fails, the dialog keeps this page’s link and says the other addresses could not be listed. An address the service is listening on is not a check that a phone can open it.

The list page can store one Markdown note, additional instructions for this list. The button sits next to For agents. The text is saved as `AGENT.custom.md` in the runtime directory, so an app upgrade or ensure-list does not remove it. `GET /agent.md` and `GET /agent` (Chinese and English) append that same text after the built-in guide, under the heading `## Additional instructions`. A missing file, or one that is empty after trimming, does not add the section. More than 64 KiB is rejected (413). Saving uses the same same-origin rule as the other list writes. The note is list-wide, separate from a canvas `DESIGN.md`. The editor uses `GET` / `POST /api/agent-custom` (`{"markdown":"..."}`).

The add-comment box has "Copy element address" next to the element context. It copies this canvas, the revision on screen and the element's comment target to the clipboard, briefly labels the button "Copied", and shows a toast. The box stays open, the draft stays, and no comment is saved. The copied text is:

```
UI Canvas element address
Canvas: <canvas-origin>/ (canvas id: #12)
Revision: v3
Frame: home (Home)
Element: Continue
Element ID: home--continue
```

The canvas line matches "Copy frame reference". Revision is the `project.revision` this tab loaded (where its comments are stored), not the newest snapshot and not a revision bumped after the tab opened. Element ID is the comment `target` (`<frame id>--<data-ui-id>`, `<frame id>--screen` for the whole frame, `<frame id>~title`, `<frame id>~subtitle`, `group~<group>~title`, `~note~<note id>`). A group bar or a note has no frame, so that line is "Frame: Canvas". Copying again after a layer change uses the layer now selected. `/m/` does not have this button.

The agent guide (`/agent.md`) now states that History (`GET /api/snapshots`) lists only directories under `snapshots/`. Raising `project.revision` alone does not create a History entry. An existing snapshot for that revision is never overwritten, and an intermediate revision with no snapshot cannot be recovered later. Before a revision bump that should appear in History, snapshot the current revision, then raise `revision`.

The History menu’s first item is “Back to latest”. While a snapshot is open, that item and the banner button of the same name return immediately to the editable live canvas: the read-only banner goes away and `?rev=` is removed, with no confirmation. On the live canvas the item is marked current and choosing it only closes the menu. A snapshot whose directory name matches the live revision is tagged as a read-only snapshot with that same revision number; choosing the row still opens the snapshot.

While a history version is open, the banner has “Copy link to this version”. The copied URL is this canvas origin plus `?rev=<snapshot id>` (the same `snapshots/` directory name the History menu and `/m/?rev=` already use). Opening it in a new tab stays on that snapshot, read-only, and does not move to the live `project.revision`. In the Flow view the link also includes `#view=flow&frame=<frame id>&rev=<same id>`. Leaving history removes `rev` from the address. An unknown or unreadable id still opens the current version. The phone preview `/m/?rev=` already opened that snapshot; this change does not alter it.

The list guide corrects two points. `new` copies `project.json`, `DESIGN.md` (if present), `README.md` (if present), `frames/` and `media/` from `--from`, and does not copy `pages/`, `previews/`, `index.html` or `HANDOFF.md`. `GET <canvas-origin>/api/design` returns `{"markdown":"..."}` or `{"markdown":null}` (depends on a readable `project.json`; 413 if too large).

The agent guide (`/agent.md`) now describes `DESIGN.md` as a canvas-level brief: read-only for people, and context for later Agents. Prefer writing one when creating a canvas; update it when the intent changes, not for a one-frame visual tweak. Goals, key flows, constraints and open questions—not the full copy and layout (`frames/` and comments).

A short root `AGENTS.md` points everyday use at the running list's `<list-origin>/agent.md` and deploy at `DEPLOY.md`.

The usage skill is retired. `SKILL.md` is removed. Deploy no longer asks to install it, and it no longer copies or links the repository into a tool skill directory. The old skill-only install section now refuses that install and points at `<list-origin>/agent.md`. An assistant that already has a copy installed should stop using it; the guide on the running list is the source of truth. Everyday use is to fetch that page. Deploy stays `DEPLOY.md`.

The list page has a For agents entry, which opens `/agent`. The same guide is plain Markdown at `/agent.md` (`?lang=en` or `?lang=zh` selects the language for that request) so an assistant can fetch it with curl. Paths are relative to the list origin, so Tailscale and LAN both work when the list was started with `--bind auto`. The narrow list cards use Rename, then Mobile preview, then More. Mobile preview stays the large control, and Lock or Unlock and Archive stay in More. Rename still goes through `rename_canvas` and writes both `canvas.json` and `project.json`.

Switching from Flow to Tile centres the frame that was open in Flow and keeps the zoom. Moving between frames while Flow is still open leaves the tile camera where it was. After the switch, panning the tile view stays where you leave it. With no current Flow frame, the tile camera stays put. Opening Flow from Tile still starts at the browse entry.

A canvas display name can be changed. Each list row has Rename, and the canvas page title can be clicked or edited from the pencil beside it. Both writes update `canvas.json` `name` and `project.json` `name` together. The directory, port, canvas id, project id and revision stay the same, and no snapshot is written. The name is trimmed, must not be empty, and is at most 100 characters.

On a narrow screen (700px and below) the canvas list is one card per canvas: title, status, id and port. The large control is Mobile preview (it opens `/m/` while the canvas is running, and is inactive otherwise) and is at least 44px tall. Rename sits beside the large control. Lock or Unlock and Archive sit in More; Archive stays under a separator and still asks for confirmation. The language control is on its own row, clear of the title, and the security note in the footer stays collapsed. Wider screens keep the table, and Mobile preview stays its own control there. Rename still calls `POST /api/canvases/<id>/rename`, which writes both JSON files.

The phone preview (`/m/`) opens on the browse entry on every load and refresh: `?start=` when it names a frame, otherwise `flow_start` in `project.json`, otherwise the first frame. A refresh does not return to the screen that was open before it, and a frame hash in the address bar is removed. The in-canvas Flow view is unchanged: a refresh there still stays on the frame in the address-bar hash.

An open canvas saves comments on the revision it loaded. After an agent bumps `project.revision`, that tab can still create, edit and delete comments: the server accepts the revision the browser sends and does not reload the board onto the new revision. Those comments stay on the open revision. `comments` without `--all` lists only the live revision; `other_revisions` in that output means other revisions still have feedback.

After upgrading to numbered canvases, do not keep using an older installed copy against the same runtime. The old `dir_ports` does not see numbered directories, so it can hand a new canvas a port that is already taken.
