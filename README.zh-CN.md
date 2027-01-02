# Easy UI Canvas

作者：karlarso · Apache-2.0

[English](README.md) | 简体中文

![一句话提示词，在画板元素上点评论，agent 读取评论、改文件并回复](docs/images/hero.gif)

[在线 demo](https://karlarso.github.io/easy-ui-canvas/demo/)

> **⚠️ 无登录验证：仅限本机或可信网络使用。**

> **要部署？把 [DEPLOY.zh-CN.md](DEPLOY.zh-CN.md) 交给你的 AI 助手。**

### 产品定位与取舍

Easy UI Canvas 不打算像 Claude Design 或其他独立设计工具那样，把自己做成一个独立的 AI 协作入口。一旦设计工具自己成了入口，UI 设计与功能方案、技术讨论就容易被割裂在两套上下文里，来回同步直接拖慢整个开发节奏。

我的取舍是：**不做入口，只做其他 AI 可调用的画布工具**。把它直接嵌进你已有的全栈工作流——方案设计、评审讨论、改稿、编码交付都在同一条链路里完成。也因为做了这样的取舍，Easy UI Canvas 有可能保持足够轻量：接近开箱即用，部署和维护负担压到最低。

## 🚀 一键部署

用哪一句？Easy UI Canvas 还没装到这台机器上，用第一句。已经在运行（列表页开着），想让一个助手直接用这个实例，用第二句。助手去读列表上的 Agent 说明（`/agent.md`），不用安装使用 skill。

**还没安装。** 把下面这句话交给你的 AI 助手（Claude Code、Cursor、Codex 等）。它会读取 [DEPLOY.zh-CN.md](DEPLOY.zh-CN.md)，就绑定地址、是否开机自启、端口、数据位置、是否导出等细节向你逐项确认，并在你确认计划后才部署。

```text
读取 https://raw.githubusercontent.com/karlarso/easy-ui-canvas/main/DEPLOY.zh-CN.md ，并按它部署 Easy UI Canvas。改动任何东西之前，先问我绑定地址和是否开机自启。
```

默认只在本机使用（`127.0.0.1`）；助手在向你的网络开放任何访问之前必须先提醒你，因为本工具没有登录验证。English: [DEPLOY.md](DEPLOY.md)。

**已经在运行。** 把下面这句话交给助手。它会找到你已经打开的列表，从该列表的源站读取 `/agent.md`（Tailscale 地址和局域网地址是同一个列表），并按它操作。它不会安装 skill，也不会改绑定地址、开机自启、端口、数据位置或已有画布。English: [README.md](README.md)。

```text
Easy UI Canvas 已经在运行。不要重新部署，也不要改绑定地址、开机自启、端口或数据位置。不要安装 skill。
找到正在运行的列表（我打开的列表页，或我给你的列表地址）。请读取 <列表源站>/agent.md 并按它操作。保留列表地址里的主机（Tailscale、局域网或本机），不要改写成 127.0.0.1，除非我给你的就是这个主机。需要指定语言时加上 ?lang=zh 或 ?lang=en。读完后告诉我可以使用了。
```

## 🎨 简介

一个本地运行的 **UI 设计探索画布**：把多个 HTML 界面（帧）并排放在可缩放、可拖动的画布上，按元素评论，在手机上点着走流程，并让 AI 编程助手在下一次会话里读取并回复评论。它只依赖 Python 3 标准库。列表在运行时会提供 Agent 说明（`/agent.md`）。日常使用就是去读取那个页面。部署只看 [DEPLOY.zh-CN.md](DEPLOY.zh-CN.md)。

## ✨ 为什么用它

- 🔌 **不绑定任何一家 AI。** 任何能读文件、能运行命令的 AI 编程工具（Claude Code、Cursor、Codex 等）都能用，换工具、换模型不用换画布。
- 🏠 **免注册、无云服务，数据都在自己机器上。** 只用 Python 标准库、无构建步骤；一句话就能让 AI 帮你部署。共享范围完全由你控制；网页端没有登录验证，共享请只在可信网络内进行（见下文「安全」一节）。
- ⚡ **反馈快而精确。** 评论直接锚定到具体元素，AI 一读就知道你指的是哪里；部署完成后，从提需求、出界面到逐元素反馈，整个循环很顺畅。
- 🧱 **设计稿就是真实的 HTML/CSS，不是图片。** 可以直接复用成代码，没有“设计转开发”这一步。

## 💬 使用示例

Easy UI Canvas 跑起来之后，默认从列表页开始：点「Agent 指令」旁边的「复制」，选一个地址，需要的话改一下指令，再把指令和设计需求一起贴给 AI。也可以直接把导出的 UI 稿 ZIP 丢给助手。四个典型场景：

### 1. 从空白开始

在列表页点「Agent 指令」旁边的「复制」，选地址，把指令贴给助手，再写上你要设计什么。

```text
请先读取 <URL> 中的 Easy UI Canvas 操作指令并严格按其规范操作画布，再完成我的需求。

帮我设计一套记账 APP 的组件库：按钮、输入框、卡片、列表项。
```

> 后续：AI 会先读 `/agent.md`，建好画布并把链接给你。你在上面点选元素写评论，AI 读取评论后继续改。

### 2. 改进自己项目里已有的页面

还是列表页这一套复制流程。让 AI 先把当前页面画下来，再给出改进方案。把占位符换成你仓库里的页面。

```text
请先读取 <URL> 中的 Easy UI Canvas 操作指令并严格按其规范操作画布，再完成我的需求。

把我这个仓库里的 <某个页面，如 pricing 页面> 现状画下来，
再给我两个改进版本放在旁边对比。
```

> 后续：AI 会把当前页面画到画布上，旁边放改进稿。你点选要改的元素写评论即可。

### 3. 交接已有画布给别人 / 另一个 Agent 接着改

在画布页打开「历史版本」，点「复制 `{rev}` 链接」，选地址。要接着改，就复制当前版本的指令；只给对方看、或按 `DESIGN.md` 实现，就复制只读快照的指令。

```text
请先读取 <origin>/agent.md 中的 Easy UI Canvas 操作指令，再接手这个画布继续修改（先看里面的帧、评论和设计说明）：<canvas-url>
```

> 后续：AI 会先读说明，再读这块画布的帧、评论和设计说明，然后在同一块画布上继续改。如果给的是快照，它只读帧和 `DESIGN.md`，不会改那一版。

### 4. 把别人导出的 UI 稿 ZIP 丢给 Agent 接着改

把画布「更多」菜单里「导出 UI 稿」得到的 ZIP 直接丢给助手。ZIP 里的 `HANDOFF.md` 已经带了默认交接指令。

```text
接着处理这份导出的 UI 稿 ZIP <ZIP 的路径>。
先读 HANDOFF.md，然后可以在 Easy UI Canvas 里继续设计，
也可以直接按这份交接包实现。
```

> 后续：AI 会解压 ZIP，阅读 `HANDOFF.md`、`project.json`、`frames/`，以及 `DESIGN.md`（如果有），然后新建画布继续设计，或直接按包实现。ZIP 里没有评论。

帧结构、元素 id、点击跳转、手机预览、如何回复评论都在列表上的 `/agent.md` 里；人可以从列表页打开 `/agent`。手机预览要求手机能访问画布地址，这需要非本机的绑定（见 [DEPLOY.zh-CN.md](DEPLOY.zh-CN.md)）。

## 🖼️ 截图

以下均为真实运行实例的截图，使用仓库自带的示例项目（三个界面的 App 设计）。截图中的画布界面为英文；切换语言后工具栏和提示会变成中文。

**画布列表页**：同一个列表服务在 `/c/<编号>/` 提供每块画布，列表页负责锁定、归档和恢复。

![画布列表页，含一个英文示例和一个中文示例](docs/images/list-page.png)

**画布平铺视图**：App 主界面、详情页、设置页并排展示。

![画布页：主界面、详情页、设置页三帧](docs/images/canvas-app-home.png)

**添加评论**：打开评论模式，点中某个元素（高亮）后写下意见。

![评论模式：选中主按钮并弹出评论框](docs/images/canvas-add-comment.png)

**评论面板**：所有意见集中在一处，可复制给 AI。

![右侧评论面板，含两条评论](docs/images/canvas-comments-panel.png)

**手机预览**：扫码即可在手机上打开只读预览页。

![手机预览弹窗：二维码和预览链接](docs/images/canvas-qr.png)

## 🧩 功能

- 🗂️ **多帧画布**：平铺视图，支持缩放、平移、小地图和适合窗口；帧是你或 agent 编写的普通 HTML/CSS 片段。
- 💬 **元素评论**：点选任意元素（或整个 frame、frame 的标题和副标题、分组标题栏，以及画布上独立的批注块 note）写意见，可「复制给 AI」，也可在命令行回复。
- 📱 **流程视图与手机预览**：给按钮加 `data-goto`，原型可在画布内和手机上的 `/m/` 页面点着走（带二维码）。画布内的流程视图里也能开启评论模式，对当前这一帧点选元素写意见（评论模式下点击只选元素、不跳转）；`/m/` 仍是只读预览。同一页面的多个状态 frame 里，给滚动容器加相同的 `data-keep-scroll="组名"`，跳转时就保留滚动位置。
- ⚡ **大画布也打开得快**：只加载视野附近的 frame（少量并发、离视野中心近的先加载），HTML/JS/CSS/JSON 用 gzip 压缩传输；打开时用可读的缩放比例，不再把整块画布缩到很小。frame 的 CSS 务必写在 `[data-frame-id="<frame id>"]` 作用域下，否则未加载和已加载的 frame 会互相影响样式。
- 📝 **设计说明**：在 `project.json` 旁放一个 `DESIGN.md`。桌面画布顶栏始终有「设计说明」按钮，可只读查看（历史版本也会显示当时快照里的那份）。没有这份文件时，点击会给出提示。
- 🔗 **复制画面引用**：点 frame 标题栏右上角的按钮（流程视图里在帧 ID 旁边），即可复制画布地址、快照号、画面 ID 与标题和直达链接，方便贴到聊天或 AI 对话里。
- 🕘 **快照**：保留旧版本及其评论，只读回看。
- 📋 **多个画布，一个列表页**：一个进程在同一端口提供列表和所有画布。
- 🤖 **列表上的 Agent 说明**：「Agent 指令」打开 `/agent`。「复制」先选已绑定地址，再复制 `/agent.md` 链接或一段可直接粘贴的交接指令。同一份正文的纯 Markdown 在 `/agent.md`。路径相对于列表源站（Tailscale 和局域网都适用）。
- 📤 **UI 稿交接导出**：一个 ZIP，含离线页面、截图、资源和 `HANDOFF.md`（需要可选的外部工具，见下）。
- 🌐 **中英文界面**，在列表页切换；服务器错误信息和命令行输出同样支持。
- 🪶 **无需构建、不依赖 CDN、不需要第三方 Python 包。**
- 📁 **纯文件，可放进 git**：画布就是目录里的普通文件（HTML、JSON、资源），可以直接放进 git 仓库。
- 📄 **开源**：Apache-2.0。

评论不限于界面内部：frame 的标题和副标题、分组（group）的标题栏开箱即可点选；画布（board）上独立的批注块 note（在 `project.json` 的 `notes` 里声明，每块一个 HTML 片段）可以放在任意位置，对批注块和分组标题栏的评论都归在「画布」这个 frame 名下。详见 [docs/project-format.md](docs/project-format.md)（英文）。

## 🛠️ 手动安装（不用 AI 部署时）

<details>
<summary>展开手动安装步骤</summary>

要求：Python 3.9 及以上；macOS 或 Linux（Windows 请使用 WSL）。

```bash
git clone https://github.com/karlarso/easy-ui-canvas.git easy-ui-canvas
cd easy-ui-canvas
python3 scripts/canvas.py ensure-list                  # 在 http://127.0.0.1:4042/ 启动列表服务
python3 scripts/canvas.py new --name "我的第一个画布"    # 用示例创建画布 #1，打开 /c/1/
```

项目格式见 [docs/project-format.md](docs/project-format.md)（英文）。

</details>

## 📦 依赖

- **运行时只需要 Python 3 标准库**，无需 `pip install`。
- **「导出 UI 稿」（可选）** 需要整页截图，因此需要你自行安装 Node.js、[Playwright](https://playwright.dev/) 以及 Chromium 或 Google Chrome（例如 `npm install playwright`、`npx playwright install chromium`）。它们是可选的外部工具，不随本仓库分发，也不会被自动安装。找不到 Playwright 时可设置 `UI_CANVAS_PLAYWRIGHT_MODULE`。不用导出时无需这些。
- **测试**只用标准库和 Node.js；浏览器冒烟测试和二维码交叉验证另用其文件头注明的可选包，缺少时会自动跳过。

## 💻 平台

支持 macOS 和 Linux；Windows 请使用 WSL。开机自启是可选项，见 [DEPLOY.zh-CN.md](DEPLOY.zh-CN.md)（交给 AI 助手的部署指南）和 [docs/autostart.md](docs/autostart.md)（macOS LaunchAgent、Linux systemd、WSL）。

## 🔒 安全

**没有任何登录验证。** 能访问端口的人都可以查看并修改你的画布和评论。

- 默认所有服务只监听 `127.0.0.1`，并拒绝 `Host` 头不是回环地址的请求（防 DNS 重绑定）。写接口只接受同源请求。
- 要让其他设备（例如同一 Wi-Fi 下的手机）访问，必须显式指定：`--host 0.0.0.0`、`--host <地址>`、`--host auto`（检测到的局域网/VPN 地址）或环境变量 `UI_CANVAS_BIND`。请只在可信网络中这样做。命令输出会标明每个 URL 是否仅限本机。
- 可选配置非空的 `UI_CANVAS_TOKEN`（进程环境变量优先于 `.env`；空值视为未配置）。配置后，`uic` 的远程写入须带匹配的 `Authorization: Bearer`；未配置时这些写入被拒绝。网页端仍无登录验证。客户端可用 `uic config set … --token` 保存 token，单次调用也可用 `--token`。
- 帧的 HTML 由你或 agent 编写；不要把不可信的第三方页面当作帧导入（片段里的脚本不会执行，但 CSS 和标记会生效）。

## 🌐 语言

在列表页选定语言之前，界面跟随浏览器语言（`zh*` 为中文，其余为英文）；选择会保存在服务端，所以所有画布、手机预览和命令行保持一致。详见 [docs/i18n.md](docs/i18n.md)。

## 📁 目录结构

```text
scripts/canvas.py        命令行与服务（Python 标准库）
scripts/export_ui.py, export-ui.cjs   UI 稿交接导出
assets/                  前端（canvas.html/js/css、list.html、agent.html、agent.en.md、agent.zh.md、mobile.html、i18n.js、i18n.json）
examples/en, examples/zh 示例项目
docs/                    格式、行为、i18n、自启动、Pages 站点
DEPLOY.md, DEPLOY.zh-CN.md   交给 AI 助手的部署指南
tests/                   测试
```

运行测试请见 [CONTRIBUTING.md](CONTRIBUTING.md) 中的 [Running the tests](CONTRIBUTING.md#running-the-tests)。

## 📄 许可证

版权所有 2026 karlarso，采用 Apache-2.0 许可，第三方声明见 [NOTICE](NOTICE)。完整条款见 [LICENSE](LICENSE)。

第三方说明：`assets/canvas.js` 中的二维码编码器改编自 Project Nayuki 的 QR Code generator（MIT 许可），详见 [NOTICE](NOTICE)。
