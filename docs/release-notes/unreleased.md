# Unreleased

## 简体中文

- 设置 `UI_CANVAS_ADMIN_SECRET`（至少 16 个字符）后进入共享模式：列表需要登录，画布链接仍可不登录阅读。未设置时保持原来的个人模式，页面无登录。
- 退役 `UI_CANVAS_TOKEN`。`/healthz` 改为报告 `shared_mode`。
- 新增用户登录、刷新令牌轮换、修改密码、`/admin` 管理用户和画布所有者，以及 `uic login` / `uic logout` 设备码登录。
- `canvas.json` 增加 `owner_id`。共享模式下普通用户只能看到自己的画布和全部已锁定画布。

## English

- Setting `UI_CANVAS_ADMIN_SECRET` (at least 16 characters) turns on shared mode: the list requires login, and a canvas URL stays readable without login. When the secret is unset, personal mode stays as before, with no login.
- `UI_CANVAS_TOKEN` is retired. `/healthz` now reports `shared_mode`.
- Adds user login, refresh-token rotation, password change, the `/admin` panel for users and canvas owners, and `uic login` / `uic logout` device-code sign-in.
- `canvas.json` gains `owner_id`. In shared mode a regular user sees only their own canvases plus every locked canvas.

