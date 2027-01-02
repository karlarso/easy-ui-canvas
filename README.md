# Easy UI Canvas

Author: karlarso · Apache-2.0

English | [简体中文](README.zh-CN.md)

![One prompt, a comment on a canvas element, then the agent edits the file and replies](docs/images/hero.gif)

[Online demo](https://karlarso.github.io/easy-ui-canvas/demo/)

> **⚠️ No authentication: use it on this machine or on a network you trust only.**

> **Deploying? Hand [DEPLOY.md](DEPLOY.md) to your AI assistant.**

### Positioning & Trade-offs

Easy UI Canvas isn't meant to be another standalone AI collaboration entry point like Claude Design or other dedicated design tools. Once a design tool becomes its own entry point, UI design easily splits off from feature specs and technical discussions into two separate contexts, and syncing back and forth slows the whole development cycle down.

My trade-off is: **no entry point of its own—just a canvas tool any AI can call**. Plug it straight into your existing full-stack workflow so design, review, iteration, and implementation stay in one continuous loop. Making that trade-off is also what makes it possible for Easy UI Canvas to stay lightweight: close to out-of-the-box, with minimal deployment and maintenance overhead.

## 🚀 Deploy in one step

Which prompt do you need? Use the first if Easy UI Canvas is not on this machine yet. Use the second if it is already running — the list page is up — and you want an assistant to use that instance. The assistant reads the Agent guide on the list (`/agent.md`). It does not install a usage skill.

**Not installed yet.** Give your AI assistant (Claude Code, Cursor, Codex, ...) this sentence. It will read [DEPLOY.md](DEPLOY.md), interview you about the details (bind address, autostart, ports, data location, optional export) and deploy it only after you confirm the plan.

```text
Read https://raw.githubusercontent.com/karlarso/easy-ui-canvas/main/DEPLOY.md and deploy Easy UI Canvas by following it. Ask me about the bind address and autostart before you change anything.
```

The default is local-only (`127.0.0.1`); the assistant must warn you before it opens anything to your network, because the tool has no login. Chinese version: [DEPLOY.zh-CN.md](DEPLOY.zh-CN.md).

**Already running.** Give the assistant this sentence. It finds the list you already have open, fetches `/agent.md` from that list's origin (a Tailscale address and a LAN address are the same list), and follows it. It does not install a skill, and it does not change the bind address, autostart, ports, data location or existing canvases. Chinese version: [README.zh-CN.md](README.zh-CN.md).

```text
Easy UI Canvas is already running. Do not redeploy it, and do not change its bind address, autostart, ports or data location. Do not install a skill.
Find the running list (the page I have open, or the list URL I give you). Fetch <list-origin>/agent.md and follow it. Keep the list's host (Tailscale, LAN or loopback); do not rewrite it to 127.0.0.1 unless that is the host I gave you. Add ?lang=en or ?lang=zh to force the language. Then tell me you can use this list.
```

## 🎨 What it is

A small local web canvas for **exploring UI designs**: put several HTML screens (frames) side by side on a zoomable, pannable board, comment on individual elements, click through flows on a phone, and let an AI coding agent read and answer the comments in the next session. It runs on your machine and needs only the Python 3 standard library. A running list serves an Agent guide at `/agent.md`. Everyday use is to fetch that page. Deploy stays [DEPLOY.md](DEPLOY.md).

## ✨ Why use it

- 🔌 **Works with any AI coding tool.** Any assistant that can read files and run commands (Claude Code, Cursor, Codex and others) can use it, so you can switch tools or models without switching canvas.
- 🏠 **No sign-up, no cloud service, your data stays on your machine.** It needs only the Python standard library and no build step; one sentence is enough for your AI to deploy it. You decide who can reach it; the web UI has no login, so share it only on a network you trust (see the Security section below).
- ⚡ **Fast, precise feedback.** A comment is anchored to a specific element, so your AI knows exactly what you mean when it reads it. Once deployed, the whole loop from asking for a screen to commenting on individual elements runs smoothly.
- 🧱 **The design is real HTML/CSS, not an image.** You can reuse it directly as code, so there is no separate design-to-development step.

## 💬 Usage examples

Once Easy UI Canvas is running, start from the list page: click **Copy** beside **Agent Guide**, pick an address, optionally edit the instruction, then paste it into your AI assistant with the design request. You can also drop an exported UI handoff ZIP on the assistant. Four typical situations:

### 1. Start from scratch

On the list page, click **Copy** beside **Agent Guide**, choose an address, and paste the instruction into your assistant. Add what you want designed.

```text
First fetch and follow the Easy UI Canvas instructions at <URL>, then complete my request.

Design a component library for a bookkeeping app: buttons, inputs, cards and list items.
```

> What happens next: the assistant reads `/agent.md`, creates a canvas and gives you the link. Click elements to comment; the assistant reads them and keeps revising.

### 2. Improve a page already in your project

Same list-page copy flow. Ask the assistant to draw the current page and propose alternatives. Replace the placeholder with a page from your repository.

```text
First fetch and follow the Easy UI Canvas instructions at <URL>, then complete my request.

Draw the current state of <a page in my repo, e.g. the pricing page>,
then give me two improved versions next to it to compare.
```

> What happens next: the assistant draws the current page on a canvas and puts alternatives beside it. Comment on the elements you want changed.

### 3. Hand an existing canvas to someone else, or to another agent

On the canvas, open History and use **Copy `{rev}` link**. Pick an address, then copy the live-version instruction to keep editing, or copy a read-only snapshot instruction when the other person should read the frames and `DESIGN.md`.

```text
First fetch and follow the Easy UI Canvas instructions at <origin>/agent.md, then take over this canvas (read its frames, comments, and design doc first): <canvas-url>
```

> What happens next: the assistant reads the guide, then the live canvas frames, comments and design notes, and continues on that same canvas. For a snapshot, it reads the read-only frames and `DESIGN.md` instead of editing.

### 4. Continue from someone else's exported UI handoff ZIP

Drop the ZIP from **Export UI handoff** in the canvas More menu on the assistant. `HANDOFF.md` inside the ZIP already includes a default handoff instruction.

```text
Continue from this exported UI handoff ZIP <path to the zip>.
Read HANDOFF.md first, then either keep designing in Easy UI Canvas
or implement from the package.
```

> What happens next: the assistant unpacks the ZIP, reads `HANDOFF.md`, `project.json`, `frames/` and `DESIGN.md` if present, then either builds a new canvas from those files or implements from the package. The ZIP does not contain comments.

Frame structure, element ids, tap-through links, the phone preview and how to answer comments are in `/agent.md` on the list; people can open `/agent` from the list page. The phone preview needs a phone that can reach the canvas address, which needs a non-local bind (see [DEPLOY.md](DEPLOY.md)).

## 🖼️ Screenshots

Real captures from a running instance, using the bundled example project (a three-screen app design).

**Canvas list**: one list service serves every canvas at `/c/<id>/`; the list page locks, archives and restores them.

![Canvas list page with an English and a Chinese example canvas](docs/images/list-page.png)

**Canvas, tile view**: app home, detail page and settings side by side.

![Canvas page showing three app screens: home, detail and settings](docs/images/canvas-app-home.png)

**Add a comment**: turn on comment mode, click an element (highlighted) and write the feedback.

![Comment mode: the primary button is selected and the comment box is open](docs/images/canvas-add-comment.png)

**Comments panel**: all feedback in one place, with "copy for AI".

![Comments panel with two comments](docs/images/canvas-comments-panel.png)

**Mobile preview**: scan the QR code to open the read-only phone page.

![Mobile preview dialog with QR code and link](docs/images/canvas-qr.png)

## 🧩 Features

- 🗂️ **Multi-frame canvas**: tile view with zoom, pan, minimap and fit-to-window; frames are plain HTML/CSS fragments you or an agent write.
- 💬 **Element comments**: click any element (or the whole frame, a frame title, a group title bar, or a free-standing note on the board), write feedback, copy it for an AI, and reply from the command line.
- 📱 **Flow view and phone preview**: mark buttons with `data-goto` to make a prototype clickable inside the canvas and at `/m/` on a phone (QR code included). In the canvas Flow view you can also turn on comment mode and comment on the screen you are looking at (clicks select instead of jumping); `/m/` stays read-only. Give the scrolling element of several states of one page the same `data-keep-scroll="name"` to keep the scroll position when jumping between them.
- ⚡ **Large canvases open fast**: only the frames near the view are fetched (a few at a time, nearest first) and HTML/JS/CSS/JSON are gzip-compressed; the board starts at a readable zoom instead of shrinking everything to fit.
- 📝 **Design notes**: put a `DESIGN.md` next to `project.json`. The Design notes button is always on the desktop canvas bar and shows the file read-only (also the copy kept in a history version). If the file is missing, the click shows a short notice.
- 🔗 **Copy frame reference**: one click on a frame's title bar (or in the Flow view) copies its canvas address, snapshot, frame id and title and a direct link, ready to paste into a chat or an AI conversation.
- 🕘 **Snapshots**: keep earlier revisions with their comments and look back at them read-only.
- 📋 **Many canvases, one list page**: one process serves the list and every canvas on the same port.
- 🤖 **Agent guide on the list**: “Agent Guide” opens `/agent`. “Copy” lets you pick a bound address, then copy the `/agent.md` link or a ready-to-paste handoff instruction. The same guide is plain Markdown at `/agent.md`. Paths are relative to the list origin (Tailscale and LAN both work).
- 📤 **UI hand-off export**: one ZIP with offline pages, screenshots, assets and a `HANDOFF.md` (needs optional tools, see below).
- 🌐 **English and Chinese UI**, switchable on the list page; also for server errors and CLI output.
- 🪶 **No build step, no CDN, no third-party Python packages.**
- 📁 **Plain files, git-friendly**: a canvas is just files in a directory (HTML, JSON, assets), so it can live in a git repository.
- 📄 **Open source**: Apache-2.0.

Comments reach beyond the screens: frame titles and subtitles and the title bars of group sections can be selected out of the box, and free-standing notes (`notes` in `project.json`, one HTML fragment each) can sit anywhere on the board. Comments on a note or a group bar are filed under the frame "Canvas". See [docs/project-format.md](docs/project-format.md).

## 🛠️ Manual setup (without AI-assisted deployment)

<details>
<summary>Show the manual steps</summary>

Requirements: Python 3.9 or newer, macOS or Linux (Windows through WSL).

```bash
git clone https://github.com/karlarso/easy-ui-canvas.git easy-ui-canvas
cd easy-ui-canvas
python3 scripts/canvas.py ensure-list                 # starts the list service on http://127.0.0.1:4042/
python3 scripts/canvas.py new --name "My first canvas" # creates canvas #1 from the example; open /c/1/
```

Project format: [docs/project-format.md](docs/project-format.md).

</details>

## 📦 Dependencies

- **Runtime: the Python 3 standard library only.** Nothing to `pip install`.
- **"Export UI handoff" (optional)** takes full-page screenshots, so you must install Node.js, [Playwright](https://playwright.dev/) and Chromium or Google Chrome yourself (for example `npm install playwright` and `npx playwright install chromium`). They are optional external tools, are not bundled or distributed with this repository, and are never installed automatically. Set `UI_CANVAS_PLAYWRIGHT_MODULE` if Playwright is not found. Everything else works without them.
- **Tests** use only the standard library and Node.js; the browser smoke test and QR cross-check additionally use the optional packages named in their headers and skip themselves when those are missing.

## 💻 Platforms

macOS and Linux are supported. On Windows use WSL. Autostart is optional; see [DEPLOY.md](DEPLOY.md) (guided deployment for your AI assistant) and [docs/autostart.md](docs/autostart.md) (macOS LaunchAgent, Linux systemd, WSL).

## 🔒 Security

**There is no authentication.** Anyone who can reach a port can read and change your canvases and comments.

- By default every server listens on `127.0.0.1` only, and requests with a non-loopback `Host` header are refused (protection against DNS rebinding). Write endpoints accept same-origin requests only.
- To open the canvas to other devices (for example a phone on your Wi-Fi) you must ask for it: `--host 0.0.0.0`, `--host <address>`, `--host auto` (detected LAN/VPN addresses) or `UI_CANVAS_BIND`. Do this only on networks you trust. The command output states whether each URL is local-only.
- Optional non-empty `UI_CANVAS_TOKEN` (the process environment wins over a `.env` file; an empty value counts as unset). When it is set, `uic` remote writes must send a matching `Authorization: Bearer` header; when it is unset, those writes are refused. The web UI still has no login. Clients can store the token with `uic config set … --token`, or pass `--token` on a single call.
- Frame HTML is written by you or your agent; never import untrusted third-party pages as frames (scripts in fragments do not run, but CSS and markup do).

## 🌐 Language

The UI follows your browser language (Chinese for `zh*`, English otherwise) until you choose one on the list page; the choice is stored on the server so every canvas, the phone preview and the CLI agree. Details: [docs/i18n.md](docs/i18n.md).

## 📁 Project layout

```text
scripts/canvas.py        CLI and servers (Python stdlib)
scripts/export_ui.py, export-ui.cjs   UI hand-off export
assets/                  front end (canvas.html/js/css, list.html, agent.html, agent.en.md, agent.zh.md, mobile.html, i18n.js, i18n.json)
examples/en, examples/zh example projects
docs/                    format, behaviour, i18n, autostart, Pages site
DEPLOY.md, DEPLOY.zh-CN.md   deployment guide to hand to your AI assistant
tests/                   tests
```

To run the tests, see [Running the tests](CONTRIBUTING.md#running-the-tests) in [CONTRIBUTING.md](CONTRIBUTING.md).

## 📄 License

Copyright 2026 karlarso, licensed under Apache-2.0, third-party notice see NOTICE. See [LICENSE](LICENSE) and [NOTICE](NOTICE).

Third-party: the QR encoder in `assets/canvas.js` is adapted from Project Nayuki's QR Code generator (MIT License); see [NOTICE](NOTICE).
