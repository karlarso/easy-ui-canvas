# Unreleased

## 简体中文

- 列表和画布的 `GET /healthz` 增加布尔字段 `remote_write_enabled`。进程环境变量 `UI_CANVAS_TOKEN` 优先于 `.env` 文件；空值视为未配置。未配置时现有页面读写不变。
- 列表服务增加远程画布接口：`POST /api/canvases` 创建画布；`GET/PUT/DELETE /api/canvases/<id>/files[/<path>]` 读写允许的内容文件；`POST /api/canvases/<id>/comments/<comment_id>/reply` 回复评论；`POST /api/canvases/<id>/snapshots` 创建快照。写入需要 `Authorization: Bearer` 与已配置的 `UI_CANVAS_TOKEN`，不要求浏览器 Origin。现有页面读写不变。
- 新增独立命令行 `scripts/uic.py`：客户端配置写在 `~/.config/easy-ui-canvas/config.json`（可用 `--config` 或 `UI_CANVAS_CONFIG` 覆盖），文件权限 `0600`。同一套命令可操作远程画布 URL 或本地目录。按源站匹配 token，不会把服务器 A 的 token 发给服务器 B。`uic config show` 只显示遮盖后的 token。`/healthz` 的 `remote_write_enabled` 为 true 时，「复制」交接指令会附上 `uic` 远程用法（含画布地址，不含 token）。
- 列表和画布提供只读 `GET /uic.py`，返回当前运行副本里的 `scripts/uic.py`，局域网或 Tailscale 同事可同源下载客户端，不必访问 GitHub。

## English

- List and canvas `GET /healthz` include boolean `remote_write_enabled`. Process environment `UI_CANVAS_TOKEN` wins over a `.env` file; an empty value counts as unset. Existing page reads and writes stay unchanged when no token is configured.
- The list service adds a remote canvas API: `POST /api/canvases` creates a canvas; `GET/PUT/DELETE /api/canvases/<id>/files[/<path>]` reads and writes allowed content files; `POST /api/canvases/<id>/comments/<comment_id>/reply` replies to a comment; `POST /api/canvases/<id>/snapshots` creates a snapshot. Writes need `Authorization: Bearer` and a configured `UI_CANVAS_TOKEN`, and do not require a browser Origin. Existing page reads and writes stay unchanged.
- New standalone CLI `scripts/uic.py`: client config lives in `~/.config/easy-ui-canvas/config.json` (override with `--config` or `UI_CANVAS_CONFIG`) and is written with `0600` permissions. The same commands work on a remote canvas URL or a local directory. Tokens are matched by origin, so server A's token is never sent to server B. `uic config show` prints masked tokens only. When `/healthz` reports `remote_write_enabled: true`, the Copy handoff instruction adds a `uic` remote hint with the canvas URL and no token.
- The list and each canvas serve read-only `GET /uic.py` with the running copy of `scripts/uic.py`, so LAN or Tailscale teammates can download the CLI from the same origin without GitHub access.
