# Unreleased

## 简体中文

- 列表和画布的 `GET /healthz` 增加布尔字段 `remote_write_enabled`。进程环境变量 `UI_CANVAS_TOKEN` 优先于 `.env` 文件；空值视为未配置。未配置时现有页面读写不变。

## English

- List and canvas `GET /healthz` include boolean `remote_write_enabled`. Process environment `UI_CANVAS_TOKEN` wins over a `.env` file; an empty value counts as unset. Existing page reads and writes stay unchanged when no token is configured.
