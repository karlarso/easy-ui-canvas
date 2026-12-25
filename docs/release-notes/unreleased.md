# Unreleased

## 简体中文

- 列表和画布的 `GET /healthz` 增加布尔字段 `remote_write_enabled`。进程环境变量 `UI_CANVAS_TOKEN` 优先于 `.env` 文件；空值视为未配置。未配置时现有页面读写不变。
- 列表服务增加远程画布接口：`POST /api/canvases` 创建画布；`GET/PUT/DELETE /api/canvases/<id>/files[/<path>]` 读写允许的内容文件；`POST /api/canvases/<id>/comments/<comment_id>/reply` 回复评论；`POST /api/canvases/<id>/snapshots` 创建快照。写入需要 `Authorization: Bearer` 与已配置的 `UI_CANVAS_TOKEN`，不要求浏览器 Origin。现有页面读写不变。

## English

- List and canvas `GET /healthz` include boolean `remote_write_enabled`. Process environment `UI_CANVAS_TOKEN` wins over a `.env` file; an empty value counts as unset. Existing page reads and writes stay unchanged when no token is configured.
- The list service adds a remote canvas API: `POST /api/canvases` creates a canvas; `GET/PUT/DELETE /api/canvases/<id>/files[/<path>]` reads and writes allowed content files; `POST /api/canvases/<id>/comments/<comment_id>/reply` replies to a comment; `POST /api/canvases/<id>/snapshots` creates a snapshot. Writes need `Authorization: Bearer` and a configured `UI_CANVAS_TOKEN`, and do not require a browser Origin. Existing page reads and writes stay unchanged.
