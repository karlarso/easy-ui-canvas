# Project format and element protocol

## Runtime layout

One fixed runtime directory, `~/ui-canvas-runtime/` (override with `UI_CANVAS_RUNTIME`):

```text
~/ui-canvas-runtime/
  app/                     synced copy of scripts/, assets/, examples/ (+ VERSION = content hash); background processes run from here
  config/lang.json         UI language shared by every process (see i18n.md)
  AGENT.custom.md          optional. One Markdown blob for the whole list, appended to /agent and /agent.md
  run/                     list.lock, create.lock, canvas.seq.lock, canvas.seq (last canvas number issued here)
  run/app-pin/             private copy of the code the list service started with (sync_app does not touch it)
  logs/list.log            list service log
  canvases/<id>/           one directory per canvas. <id> is a decimal number (1, 2, 3, …) or a legacy 6-character id. The name never contains '#'. Existing canvases/<port>-<id>/ directories are still read.
    canvas.json            {schema, id, id_scheme, name, project_path, created_at, created_by, owner_id, locked, locked_at, archived_at}; no port or pid inside. id is the digits ("1"), not "#1". id_scheme is "number" for a numbered canvas (absent on legacy canvases). owner_id is the shared-mode user id, or null on a personal-mode or legacy canvas. locked is a boolean (missing means unlocked). locked_at is the lock time, written on lock and set to null on unlock (absent or null when unlocked). archived_at is the archive time (UTC ISO, same shape as locked_at); active canvases omit it, and restore removes it. locked_at and archived_at are mutually exclusive
  auth.sqlite, auth_secret  shared mode only: user store and HMAC signing key, both mode 0600
    project.json, DESIGN.md  DESIGN.md is optional: design notes (Markdown), shown read-only by "Design notes"
    frames/*.html
    media/                 optional: the project's own images and other assets
    runtime/feedback.sqlite3
    snapshots/<revision>/  explicitly created version snapshots (project.json, DESIGN.md if any, frames, media, comments.json)
    logs/serve.log
  trash/<time>-<dir>/      legacy archives from older `remove`. Still listed and served read-only. `restore` moves one back under canvases/ and clears archived_at. New archives stay in canvases/<id>/
```

The canvas directory is the data root: `project.json`, the comment database and snapshots all live in it. `canvas.json.project_path` is only a note pointing at the repository the design is based on; nothing depends on it at run time. New canvases live at `canvases/<id>/`. Existing `canvases/<port>-<id>/` directories are still read; when both exist for the same id, `canvases/<id>/` wins. `project.json.id` (the project id) is unrelated to the canvas id; keep it when copying a canvas. `canvas.json`, `runtime/`, `snapshots/`, `logs/` and `DESIGN.md` are never served as static files; `DESIGN.md` is readable only through `GET /api/design` (below). The tool front end always comes from `app/assets/`. The runtime needs only the Python standard library (3.9+) and the front end has no CDN dependency.

### Canvas id

New canvases are numbered like GitHub pull requests: #1, #2, #3. The counter belongs to one runtime directory (the workspace that holds `canvases/`), not to one design project and not to the whole machine. Two runtimes each start again at #1. `project.json` `id` is still the project id.

- **Stored form** (directory name, `canvas.json` `id`, `/healthz` `id`, `list` `id`, `/api/canvases/<id>`, `--canvas`) is the digits only: `1`. `#` is not used in paths or URLs. In a URL, `#` starts the fragment and is never sent to the server; in a shell it starts a comment.
- **Shown to people** (`display_id`, the list page, the copied frame reference) as `#1`. Pass that to a person. Pass `1` or `'#1'` to a command.
- **CLI**: `--canvas 1`, `--canvas=#1`, or `--canvas '#1'`. The equals form needs no quotes: `#` starts a shell comment only at the beginning of a word, so `--canvas=#1` reaches the program. zsh with `EXTENDED_GLOB` treats `#` as a glob and can report `bad pattern`; quote it (`--canvas '#1'`) or pass `--canvas=1`. A bare `#1` as its own word never reaches the program.
- **Counter**: `run/canvas.seq` is the last number issued. Allocation holds `run/canvas.seq.lock` (`flock`), and `new` also holds `run/create.lock`, so two processes creating canvases at the same time cannot get the same number. The number is written and synced before the lock is released and before the directory is published. A crash after that skips the number instead of repeating it.
- **No reuse**: `remove` archives the canvas in place and does not recycle the number. Legacy `trash/` entries still reserve their ids. The next `new` keeps counting up. Emptying `trash/` does not recycle numbers while `canvas.seq` remains. If that file is missing or behind, numbers still present under `canvases/` (including a half-created `.tmp-<id>/`) or `trash/` are skipped. A missing counter file counts as 0; any other read error (permissions, undecodable bytes) fails the allocation instead of looking like a fresh counter. If `canvas.seq` is present and `trash/` or `canvases/` cannot be listed, allocation still succeeds and trusts the counter. If `canvas.seq` is missing, that listing error fails the allocation instead of reissuing a number.
- **Legacy ids**: a canvas created before numbering keeps its 6-character id (`^[a-z0-9]{6}$`) and its directory name. It still opens, locks, archives and restores with `--canvas <that id>`. It is not renamed. A legacy id is not a sequence number, even when it is six digits (the old alphabet included digits). `id_scheme: "number"` in `canvas.json` is how a real numbered canvas is recognized, including once numbers themselves reach six digits; without it, a six-digit id does not move the counter. If the counter later lands on a taken id, that id is skipped.
- **Scope**: deleting a canvas in this runtime does not affect another runtime's counter. Copying a canvas directory by hand into `canvases/` keeps the id in its directory name; `new` will not issue that id again.
- **Not a canvas**: a directory under `canvases/` whose name matches the pattern but which has neither `canvas.json` nor `project.json` (a hand-made `2024-10`, for example) is omitted from the list, is not opened by `--canvas`, and does not advance the counter. `.tmp-<id>` and entries in `trash/` still reserve their ids. `project.json` without `canvas.json` is listed as metadata missing and does reserve its id. A trash entry whose name matches `<time>-<port>-<id>` but which has neither file (a moved LaunchAgent plist, an empty directory) is not shown as an archived canvas; it still reserves its id.
- **List order**: locked canvases first, newest `canvas.json` `locked_at` first (CLI `list` and `GET /api/canvases`; the list page renders that order). A locked canvas whose `locked_at` is missing or unreadable stays in that pinned group, after the ones with a readable time. Unlocked canvases follow: newest `created_at` first. A missing or unreadable `created_at` — legacy canvases that never recorded one, or metadata missing — sorts last. Ties keep a stable id order: numbered ids ascending (`1`, `2`, `10`), then legacy ids by stored id. Not by directory name, and not by directory mtime. `locked` missing or not boolean true is unlocked. The archived list (`GET /api/canvases?archived=1`, `list --archived`) is separate and does not pin locks: newest trash timestamp first, then the same id order. A trash name whose timestamp cannot be read sorts last. The lock is `locked` and `locked_at` on that canvas's `canvas.json`, so it moves with the directory.
- **Upgrading a running list**: `GET /healthz` on the list service includes `id_schemes: ["legacy", "number"]` and `routing: "path"`. A process started before numbering has no `id_schemes` field, still matches only 6-character ids, and cannot serve `/c/<id>/`. A process started before path routing has no `routing` field. `ensure-list` restarts that process once without `--restart-if-outdated`, keeping the bind from healthz. The JSON then has `restarted: true` and `restarted_reason` of `id_schemes` or `routing` (plus a `note`); that is not written to stderr. `new` does the same check before it allocates a number and copies `restarted_reason` onto its own JSON when it restarted the list. Concurrent `new` / `ensure-list` share `run/list.lock` for that restart. A list that already reports `number` and `path` is not restarted merely because its version hash differs; pass `--restart-if-outdated` for an ordinary code update. If the process that comes back still lacks the required field (autostart launches an older copy), the command exits with an error instead of reporting success. After upgrading from a multi-port version, stop leftover `canvas.py serve` processes.
- **Older copy, same runtime**: `sync_app` only replaces `app/`. On startup the list service copies itself to `run/app-pin/` (the whole tree, replacing the previous pin). After upgrading, do not keep using an older installed copy against the same runtime: its directory scan does not see `canvases/<id>/`, and it still expects per-canvas ports.

## `project.json`

See `examples/en/project.json` (or `examples/zh/`):

- `id`: stable project id; use a new id for a new project.
- `name`: display name of the canvas. The list reads `canvas.json` `name`; the canvas page reads this field. A rename writes both in one operation so they stay the same. The name is trimmed; empty is rejected; the limit is 1–100 characters (the same rule as `new --name`). Rename does not change this `id` or `revision`, the canvas id, the directory, or the port, and it does not create or rewrite a snapshot.
- `revision`: design revision. Snapshot before a substantial change, then bump it.
- `columns`: number of grid columns in the tile view (frames fill rows first; a column is as wide as its widest frame). Positive integer, default 3, capped by the number of frames in each section (see `group`).
- `groupColumns`: optional object, group name to column count, for example `{"Onboarding": 2, "Settings": 5}`. Overrides `columns` for that group's sections; each value is a positive integer, capped by the number of frames in the section. Groups not listed use `columns`.
- `flow_start`: optional frame id; the start page of the tap-through flow (Flow view and `/m/`). Falls back to the first frame when missing or unknown.
- `frames`: non-empty array. Each frame has `id`, `title`, `width`, `height`, `path`; optional `group` and `state` are shown under the title. In the tile view `group` also splits the board into sections: consecutive frames with the same `group` form one section with a title bar, starting on a new row, with its own columns and column widths (the widest frame per column within the section). Frames are never reordered, so keep the frames of a group next to each other; a group that appears again later is a separate section. Frames without `group` form sections without a title bar. When no frame has a `group`, the board is one grid, as before.
- `notes`: optional array of free-standing HTML blocks on the board, outside every frame (see Comments outside the phone: titles and notes). Each note has `id`, `path` (an `.html` file inside `frames/`), `x` and `y` (0–20000); optional `title`, `width` (40–4000, default 320) and `anchor` (a frame id: `x` and `y` are then measured from that frame's top-left corner, title included, instead of from the board's).
- Frame ids and element ids use letters, digits, underscores and hyphens; frame ids are unique in the project.
- Width and height are CSS px, 100–4000. `path` must be an `.html` file inside `frames/`.

## HTML content

A frame is a declarative HTML fragment loaded into the frame container. Mark elements that need stable review targets:

```html
<button data-ui-id="health-entry" data-ui-label="Health log entry">Health log</button>
```

The tool builds the host element id `<frame id>--<element id>` and comments use it. The add-comment box can copy that id with the canvas and the revision on screen (see canvas-behavior.md). `screen` is reserved for the whole frame. Element ids must be unique inside a frame; different frames may reuse the same id because of the prefix. The whole frame is automatically commentable. Unmarked HTML/SVG elements get automatic targets from the server; the comment box lets you pick a child level or the parent. Automatic ids stay stable while the frame source is unchanged; when the source changes they are invalidated (old comments are kept and show "element removed"). For anything you need to track across revisions, write an explicit `data-ui-id`.

CSS must be scoped to the frame, for example `[data-frame-id="mobile"] .card`. This matters more since frames load lazily: a frame's fragment arrives only when it comes near the view, so unscoped CSS would restyle the board, and other frames, at an unpredictable moment. Do not override `body`, `button` or `:root` globally and do not reference elements by global ids. Scripts in injected fragments do not run, and neither do production app scripts, React apps or cross-origin iframes. Frame content is written by the project author; never import an untrusted third-party page as a frame.

Frames do not draw phone system UI (clock, battery, signal, notch, status bar, home indicator). The outer `.phone` element is just a size container.

Images use `/project/media/<file>`. Fragments may use the host variables `--bg`, `--fg`, `--card`, `--muted`, `--border`, `--primary`, or their own colours. The frame's `[data-frame-id]` scope covers the whole `<article>`, including the canvas title above the phone; redefining `--muted` etc. inside it affects only the frame, because the canvas title uses the dedicated `--canvas-fg` and `--canvas-muted`, which frame authors must not define.

## Comments outside the phone: titles, group bars and notes

Everything on the board can be commented on, not only what is inside a frame:

- The **title** and the **subtitle** (`group` / `state`) above every frame are targets automatically; there is nothing to write. Their ids are `<frame id>~title` and `<frame id>~subtitle` (a frame without `group` and `state` has no subtitle). The comment keeps the frame, and its stored `position` is relative to the frame.
- The **group title bar** of a section (see `group` above) is a target automatically too. A group has no id of its own, its name is the identifier: the target id is `group~<group>~title`, for example `group~Onboarding~title`. `~` and `%` in the name are written `%7E` and `%25`, so the name part never contains `~`. A group that comes back later is another section with its own bar, and its id has the number of the section: `group~Onboarding~2~title`, `group~Onboarding~3~title`. Frames without a group have no bar and so no target. Because the id contains the name, renaming a group (or moving frames so that sections change) makes the old comments say "element removed", like any removed element; they stay in the list. A comment on a group bar is filed like a comment on a note: frame "Canvas", empty `frame_id`, `position` relative to the board with `position_ref` `board`. The element label is `Group: <group>` (`分组：<group>` in Chinese).
- **Notes** are for text that belongs to no frame: a reading order, a remark between two screens, an annotation block. Declare them in `project.json` and write each one as a fragment in `frames/`, with the same `data-ui-id` / `data-ui-label` convention as a frame:

```json
"notes": [
  { "id": "reading-order", "title": "Reading notes", "path": "frames/note-reading-order.html", "x": 900, "y": 12, "width": 320 },
  { "id": "empty-state", "path": "frames/note-empty-state.html", "anchor": "home", "x": 0, "y": 780 }
]
```

```html
<h3 data-ui-id="heading" data-ui-label="Note heading">Reading order</h3>
<p data-ui-id="start">Start at the first screen.</p>
```

- The host element ids are `~note~<note id>` (the whole note) and `~note~<note id>~<element id>`. A `~` never occurs in frame or element ids, so these cannot collide with `<frame id>--<element id>`. Unmarked elements get automatic targets, as in a frame. Scope a note's CSS with `[data-note-id="<note id>"]`.
- A comment on a note has the frame "Canvas" (`frame`; `frame_id` is empty), so copy for AI and the exported JSON show `Canvas / <element>`. Its stored `position` is relative to the board, and `position_ref` says which reference applies (`board` for group bars and notes, `frame` for frame titles and subtitles). Comments inside a phone are stored exactly as before, without `position`.
- Notes are not part of the tile layout: they never move a frame and the layout does not avoid them, so pick `x` / `y` where no frame is (beside or below the grid), or use `anchor`. The board and the minimap grow to include them. Notes are hidden in the Flow view, absent from `/m/` and from the UI handoff export, and included in snapshots (they live in `frames/`).
- A note removed from `project.json` leaves its comments in place; they show "element removed", like any removed element.

## Tap-through flow: `data-goto`

Put `data-goto="<target frame id>"` next to `data-ui-id` on a button:

```html
<button data-ui-id="continue" data-ui-label="Continue" data-goto="today-actions">Continue</button>
```

- It is ignored in the tile view; it is read only by the Flow view and the phone page `/m/`, which share the same frame HTML.
- Flow view and phone page intercept clicks on `a`, `button`, `[role=button]` and anything with `data-goto`. If the clicked element or an ancestor has `data-goto` and the target frame exists, it jumps; any other intercepted element (including missing or empty targets) shows an "End of demo" hint for 1.5 s. Inputs, text selection and `label` are not intercepted; form submission is blocked.
- Back buttons also name a concrete frame id (no `back` keyword). The Flow view has "Back" (history stack) and "Back to start" (`flow_start`); the phone page uses the browser/system back.
- A wrong target is not an error; walk the flow in `/m/` to check it.

## Keep the scroll position between frames: `data-keep-scroll`

Normally a jump to another frame starts at the top of that frame. For several states of one page (a list and its "selected" variants, tabs, an expanded card) put the same group name on the scrolling element of each frame:

```html
<main class="content" data-keep-scroll="goal-list"> … </main>
```

- Scope: Flow view and phone page `/m/` (also "Back"). Ignored in the tile view.
- When a frame is shown, every `data-keep-scroll="<name>"` element in it takes the scroll position (`scrollTop` and `scrollLeft`) of the element with the same name in the frame just left. Names are matched exactly; a frame without the attribute, or with another name, starts at the top as before. An attribute without a value is the group named `""`.
- Put it on the element that scrolls (`overflow:auto`/`scroll`). On a non-scrolling element the nearest scrolling ancestor is used, at most the outer `.phone` (frames whose whole page scrolls).
- Only the frame being left hands over, so it is "the same place on the next screen", not a per-frame memory. "Back to start" and a reload carry nothing over. A shorter page is clamped to its own end.
- If the new frame cannot scroll that far yet (images, fonts or late layout), the position is applied again for up to 1.5 s, unless you scroll in the meantime. Give images fixed sizes or keep the states the same height for exact results.
- Use the same layout in the frames of a group (same header and padding), otherwise the same pixel offset shows different content.

## Phone preview `/m/`

- `GET /m/`: full-screen, read-only, one frame at a time (`/m` redirects). Frames are injected into `div.phone` (not an iframe), so scoped CSS keeps working. The design width (390) is scaled down on narrower screens; on screens ≤ 560 px wide the frame fills the width at 1×; wider screens (tablet, landscape) centre it at 390; height fills the screen; `viewport-fit=cover` and `env(safe-area-inset-*)` handle notched phones.
- Start frame (the browse entry): `?start=<frame id>` > `project.json.flow_start` > first frame (an invalid id falls back to the next level). A load or refresh always opens that entry. The screen that was open before the refresh is not restored: a `history.state` replay and a frame hash (`#frame=` or `#view=flow&frame=`) are ignored, and the hash is removed so the address matches the entry. `?start=` stays, because it is the entry for that URL, not a resumed screen. In-page Back still walks screens opened after the page loaded. The canvas Flow view is different: a reload there stays on the hashed frame.
- `?rev=rXX` reads `snapshots/<rev>/` through `/api/snapshots/<rev>/…` (404 if missing). A faint "History rXX" label is shown. Without `rev` it shows the latest.
- Read-only: only GET requests; the server answers any POST/PUT/PATCH/DELETE on `/m` and below with 405. Paths below `/m/` other than `/m/` itself (including `..`, `%2e%2e`, encoded slashes) return 404. `/tool/` serves only `canvas.js` and `canvas.css`.
- No floating buttons; use the browser's refresh and back.
- The phone cannot open a loopback address. Bind the list with `--host <LAN_IP>` (a specific address on a trusted network; no authentication, see [DEPLOY.md](../DEPLOY.md)) and open `/c/<id>/m/` through the LAN address; the "Mobile preview" dialog shows a QR code and link.

## HTTP API (canvas)

On the list process these paths are under `/c/<id>/`. `serve --project-dir` still serves the same paths at `/`.

- `GET /api/project`: validated configuration. `GET /api/comments`: comments stored for one revision. With no query string, that is the live `project.revision`. `?revision=<rev>` returns comments stored for that revision (the open canvas asks for the revision it loaded). A revision that has none returns an empty list. A blank `revision` is rejected.
- `GET /?rev=<snapshot id>`: the canvas page. The response is the same HTML as `GET /`. The page reads `rev` and opens that snapshot read-only (`snapshots/<snapshot id>/`, the directory name, the same id as History and `/m/?rev=`). It does not switch to the live `project.revision`. An unknown or unreadable id opens the current version. In the Flow view a copied link also has `#view=flow&frame=<frame id>&rev=<snapshot id>`. A Flow hash without `?rev=` still opens that snapshot. When both name a rev, `?rev=` wins.
- `GET /api/snapshots`: snapshot list (direct children of `snapshots/`, newest revision first): `{snapshots:[{rev,revision,name,created_at,frames,comments,valid,current}],current_revision}`.
- `GET /api/design`: `{markdown: "<DESIGN.md text>"}`, or `{markdown: null}` when the canvas has no `DESIGN.md`. Fixed file name (no path parameter); a symlink or non-regular file counts as missing, bytes that are not UTF-8 are replaced, and a file over 1 MB answers 413. `GET /api/snapshots/<rev>/design` is the same for a snapshot. Read-only: other methods are refused.
- `GET /api/snapshots/<rev>/project|comments|design|frames/<file>|media/<file>`: read-only view of a snapshot. `<rev>` must match `[A-Za-z0-9._-]+`, must not start with `.`, and must be a real non-symlink directory under `snapshots/`; file paths may not contain `..` or symlinks. Any POST/PUT/PATCH/DELETE on `/api/snapshots*` returns 405.
- `POST /api/comments`: submit a comment with `project_id`, `revision`, `client_id`, `target`, `text` (optional `excerpt`). `project_id` must be this canvas. `revision` is the revision the client has open: it is stored as sent and does not have to equal the live `project.revision`, so a tab left open keeps saving onto the revision it loaded instead of the one an agent just bumped. The target must exist in that revision's manifest: the live files when `revision` is current; otherwise `snapshots/<revision>/` when that snapshot belongs to this project; otherwise the live files (nothing was snapshotted). `client_id` is the idempotency key for retries. Text is 1–4000 characters. `PATCH` and `DELETE`, including `/api/comments/batch`, select rows with the same `project_id` and `revision`. Write endpoints require same origin.
- A box-selection comment also sends `kind: "region"`, `target: "~board~region"`, `region: {x,y,w,h}` in unscaled board CSS pixels (`w > 0`, `h > 0`, finite numbers) and `targets` (0–50 `{target, frame_id, frame, element}` objects whose `target` exists in that revision's manifest). Point-select comments keep the previous shape and do not store `kind`, `region` or `targets`. If the box sits inside one frame, `frame_id` / `frame` are that frame; otherwise `frame_id` is empty and `frame` is `Canvas area`. `element` is `Selection` or `Selection (N elements)`.
- Responses: HTML, JS, CSS and JSON bodies of 512 bytes or more are gzip-compressed when the request's `Accept-Encoding` allows it (`Content-Encoding: gzip`, `Content-Length` of the compressed body, `Vary: Accept-Encoding`). Images, the export ZIP and `HEAD` replies are sent as they are. Every reply keeps `Cache-Control: no-store`.
- `GET /api/lang`, `POST /api/lang {"lang": "zh"|"en"|"auto"}`: UI language (see i18n.md).
- `GET /healthz`: `{service:"ui-canvas", id, display_id, name, port, pid, started_at, version, app_version, list_port, archived, shared_mode}`; answered before `project.json` is read, so it works with a broken project, and not logged. `id` is the stored form (`"1"` or a legacy id). `display_id` is `"#1"` for a numbered canvas. `name` is read from `canvas.json` on each request. `archived` is true for an in-place archive or a legacy `trash/` canvas. `version` is the 12-character content hash. `app_version` is the SemVer (`1.0.0`). `shared_mode` is true when a non-empty `UI_CANVAS_ADMIN_SECRET` is configured.
- `GET /api/project`: the live `project.json` plus boolean `archived`.
- `GET /agent` and `GET /agent.md`: the same agent guide as the list (HTML and plain Markdown). `?lang=en` or `?lang=zh` forces that response; otherwise the stored language, the same rule as the list. The text matches the list for that language, including `<runtime>/AGENT.custom.md` when that file has text. The file is not copied onto the canvas. `GET` and `POST /api/agent-custom` are not served here (404). Answered before `project.json` is read.
- `POST /api/rename` with `{"name": "<display name>"}`: sets `project.json` `name` and `canvas.json` `name` together. The name is trimmed; empty is rejected; length is 1–100 characters. The response is `{id, display_id, name, dir, path, project_id, revision}` and those identity fields are the values already stored (`dir` is the directory name). Nothing else in either file changes. `revision` is not bumped. Snapshots are not created or rewritten. Same-origin only, like other writes. The write holds `run/create.lock`, the same lock used by list and CLI mutations. A missing or unreadable `project.json`, or a `canvas.json` whose `id` does not match the directory, is rejected and neither file is left half-updated.

## HTTP API (list service)

`GET /`, `GET /agent` (the agent guide as simple HTML), `GET /agent.md` (the same guide as plain Markdown; `?lang=en` or `?lang=zh` selects the language for that request), `GET /api/canvases`, `GET /api/canvases?archived=1`, `GET /api/canvases/<id>` (with comment/snapshot/size statistics; `?archived=1` reads an archived canvas, in place or in legacy `trash/`, and `&trash=<directory name>` picks one legacy trash directory when several share the id), `POST /api/canvases/<id>/rename|restore|lock|unlock`, `DELETE /api/canvases/<id>`, `GET /healthz` (`{service:"ui-canvas-list", pid, runtime, version, app_version, port, started_at, bind, id_schemes, routing:"path", shared_mode}`). `shared_mode` is true when a non-empty `UI_CANVAS_ADMIN_SECRET` is configured (process environment, otherwise `.env`). `GET /api/canvases` and `GET /api/canvases?archived=1` include the same top-level `version` (content hash) and `app_version` (SemVer). `GET /api/update-check` returns `{current, latest, has_update, release_url, checked_at}` and never blocks list rendering; a failed or disabled check has `has_update: false`. Each live canvas is also served on this same port at `/c/<id>/`. `POST /api/canvases/<id>/rename` with `{"name": "<display name>"}` is the list-page rename: the same write as `POST /api/rename` on that canvas (both JSON names, no id/port/directory/revision/snapshot change). The list row reads `canvas.json` `name`, so it updates on the next `GET /api/canvases` (the handler drops its scan cache before replying). `id_schemes` is `["legacy", "number"]` on a list that understands numbered canvases; a process started before that has neither the field nor the ability to see `canvases/<port>-1`. Writes accept same-origin requests only (Origin == Host). `<id>` is the stored form: a number (`1`) or a legacy `^[a-z0-9]{6}$`. `%231` is accepted as `#1`. The list page calls the API with the digits, never with a raw `#`, because a browser would treat `#` as the fragment and drop it. List records include `display_id` (`"#1"`) and `locked` (boolean; true only when `canvas.json` `locked` is boolean true). Order is locked canvases first (newest `locked_at`), then newest `created_at`. Canvases with no readable `created_at` come last among the unlocked ones; equal timestamps and that fallback group are ordered by number, then legacy id. `POST .../lock` is accepted for any non-archived canvas and writes `locked: true` plus `locked_at`. `POST .../unlock` sets `locked` false and `locked_at` null. `DELETE` (archive) answers 409 while locked, from the list API and from the CLI, until unlock. An unlocked canvas can be archived directly. Rename still writes both JSON names and leaves `locked` and `locked_at` in `canvas.json`. List records include `path` (`"/c/<id>/"`) and do not include `port`, `status` or `status_note`. Archived canvases are served read-only on `/c/<id>/` and `/c/<id>/m/`. Lookup checks `canvases/` first, then the newest legacy `trash/` directory for that id.

`GET /api/agent-custom` returns `{"markdown":"<text>"}`, or `{"markdown":""}` when `<runtime>/AGENT.custom.md` is missing, empty after trimming, a symlink, or not a regular file. The name is fixed (a different case such as `agent.custom.md` is not read). A file larger than 64 KiB (65536 bytes) answers 413. `POST /api/agent-custom` with `{"markdown":"<text>"}` writes that file as UTF-8. The same same-origin rule as the other list writes applies (`Origin` host equals `Host` when `Origin` is sent; `Sec-Fetch-Site`, when sent, is `same-origin` or `none`). Markdown over 64 KiB, or a raw body over the request cap, is 413 and leaves the file unchanged. Empty or whitespace-only Markdown deletes the file. `GET /agent.md` and `GET /agent` append the trimmed text once, after the built-in guide, under the heading `## Additional instructions`, for both `?lang=en` and `?lang=zh` (one blob, not a translation). A missing or blank file does not add that heading. The file lives in the runtime directory, outside `app/`, so `ensure-list` and an app upgrade do not remove it. It is list-wide. It is not a canvas `DESIGN.md`. A canvas serves the same `GET /agent` and `GET /agent.md` text from this file and does not serve `/api/agent-custom`.

### Remote canvas HTTP API

These routes live on the list service, next to the other `/api/canvases` paths. In personal mode, reads and writes stay open. In shared mode, list reads and writes need a session (`Authorization: Bearer <access_token>` or the `uic_access` cookie). Cookie writes also need same-origin. A canvas page stays readable without login.

- `POST /api/canvases` with an optional JSON body `{"name":"<display name>"}` creates a canvas with the same `new` / `run/create.lock` path as the CLI. A missing name becomes `Untitled canvas`. The reply is the new canvas metadata (`id`, `display_id`, `name`, `path`, `dir`, `url`, …), status 201.
- `GET /api/canvases/<id>/files` lists allowed content files: `{id, files:[{path, size, mtime}]}`. `mtime` is UTC ISO. Allowed files are `project.json`, `DESIGN.md`, `frames/<subpath>`, and `media/<subpath>`. Hidden names, `canvas.json`, `comments.json`, `snapshots/`, `runtime/`, `logs/`, and `.env` are omitted.
- `GET /api/canvases/<id>/files/<relpath>` returns the raw bytes with a matching `Content-Type`.
- `PUT /api/canvases/<id>/files/<relpath>` writes the raw body atomically (temp file, then replace), creating `frames/` or `media/` parents as needed. Text (`project.json`, `DESIGN.md`, `frames/*.html`) and binary (`media/*`) are both accepted. The body cap is 8 MiB. `PUT` of `project.json` must be valid UTF-8 JSON with `id`, `name`, and `revision`; a write that would leave the live project unreadable is rolled back. If `name` changes, `canvas.json` `name` is updated in the same operation.
- `DELETE /api/canvases/<id>/files/<relpath>` removes an allowed file. `DESIGN.md`, `frames/*`, and `media/*` can be deleted. Deleting `project.json` is refused with 409.
- Path rules for `<relpath>`: no `..`, no leading `/`, no backslashes, no NUL bytes, no hidden dot names, and no symlink on the way or at the target. A path outside the allowlist is 400 or 403. Writes and deletes on an archived canvas are 409.
- `POST /api/canvases/<id>/comments/<comment_id>/reply` with `{"text":"<reply>"}` (optional `status`: `pending`, `changed`, or `discussion`; default `changed`) appends a reply using the same comment record as `canvas.py reply`.
- `POST /api/canvases/<id>/snapshots` with an optional JSON body `{"revision":"<live revision>"}` or `{"label":"<live revision>"}` creates `snapshots/<revision>/` the same way as `canvas.py snapshot`. The revision, when sent, must be the live `project.revision`. The reply is `{snapshot, rev}`, status 201. An existing snapshot for that revision is 409.

`GET /api/canvases?archived=1` lists canvases in `canvases/` whose `canvas.json` has `archived_at`, plus legacy canvases under `trash/` whose directory name is `<YYYYMMDD-HHMMSS>-<id>` or the legacy `<YYYYMMDD-HHMMSS>-<port>-<id>`, with an optional `-<n>` suffix. The response adds `"archived": true`. Each item has `archived: true` and `archived_at`. `trash` (that directory name) is present only for a legacy `trash/` directory. The default `GET /api/canvases` is unchanged and does not include these items. `POST /api/canvases/<id>/restore` clears `archived_at`. For a legacy trash directory it also moves that directory back to `canvases/<id>/`. The body may be empty, or `{"trash":"<directory name>"}` when several legacy trash directories share the id. Same-origin, like the other list writes. `dir` in that response is an absolute path. A live (not archived) canvas with the same id is 409 and is left in place. Canvas `GET /healthz` and `GET /api/project` include boolean `archived`. On an archived canvas, `POST /api/comments`, `POST /api/rename`, `PATCH`/`DELETE /api/comments/<cid>` and `PATCH`/`DELETE /api/comments/batch` return 405. `POST /api/lang` still works.

## Process model

- The list service serves the list at `/` and every live canvas at `/c/<id>/`. `new` only creates `canvases/<id>/`. `serve --project-dir [--port 8765]` still previews one project directory at `/`.
- Bind addresses: default `127.0.0.1` only. `--host 0.0.0.0` opens all interfaces; `--host auto` binds detected LAN/VPN addresses plus loopback; or give a comma-separated list. Loopback is always bound in addition to explicit addresses (the list service uses it for probes). Addresses that fail to bind are skipped and reported in `bind_errors`. The output `urls` lists every reachable URL and marks whether it is local-only.
- When bound to loopback only, requests whose `Host` header is not a loopback name are rejected with 403 (DNS-rebinding guard).
- `ensure-list` holds `run/list.lock` so only one list service runs. When the list port is taken by something that is not this service, it only reports the error; it never kills a process or changes the port.
- `remove` writes `archived_at` and leaves the directory in `canvases/` (page button and CLI `--yes` share the implementation). Any unlocked canvas can be archived. A canvas with `canvas.json` `locked: true` is refused by `remove` until `unlock` (list API and CLI). Lock is accepted for any non-archived canvas. `restore` clears `archived_at`, and for a legacy `trash/` directory also moves it back to `canvases/<id>/` (page button and CLI `restore` share the implementation). The server does not auto-migrate `trash/` on startup.
- After a reboot, start the list again with `ensure-list`. Every live canvas is then available at `/c/<id>/` on that same port.
