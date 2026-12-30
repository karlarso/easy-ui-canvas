# 设计系统镜像规范

这份列表只保存**一份**设计系统镜像，目录是 `<runtime>/design-system/`。人们在 `/ds/` 打开自动渲染的展示页。Agent 生成符合规范的目录并推送。安装镜像时不要改已有画布、`canvas.json`、`project.json`、快照或 ZIP 导出。

`/ds/spec.md` 加上 `?lang=en` 或 `?lang=zh` 可以强制这一次响应的语言。不加时，说明跟随列表语言，规则与 `/agent.md` 相同。

## 文件

镜像目录包含：

| 文件 | 是否必需 | 作用 |
| --- | --- | --- |
| `design-system.json` | 是 | 清单：名称、主题、token、组件 |
| `tokens.css` | 是 | 浅色 token 写在 `:root`；深色覆盖写在 `[data-theme="dark"]` |
| `components.css` | 是 | 状态 HTML 使用的组件 class |
| `components.js` | 否 | 预览用的可选行为 |

不会安装其他文件。不要从 CDN 加载字体、CSS 或脚本。

## `design-system.json`

```json
{
  "schema_version": 1,
  "name": "Harbor",
  "version": "1.0.0",
  "source": "可选来源说明",
  "updated_at": "2026-12-30T00:00:00+00:00",
  "themes": ["light", "dark"],
  "tokens": [
    {
      "name": "--color-accent",
      "category": "color",
      "value": "#1f6feb",
      "dark_value": "#6ea8ff",
      "description": "强调色"
    }
  ],
  "components": [
    {
      "id": "button",
      "name": "Button",
      "category": "Actions",
      "description": "主操作",
      "states": [
        {"name": "Primary", "description": "主行动", "html": "<button class=\"btn btn-primary\" type=\"button\">Save</button>"}
      ]
    }
  ]
}
```

- `schema_version`（整数，必需）：必须是 `1`。
- `name`（字符串，必需）：不能为空。
- `version`（字符串，可选）。
- `source`（字符串，可选）。
- `updated_at`（字符串，可选）：ISO 8601 UTC。推送时若省略，由服务器填写。
- `themes`（字符串列表，必需，不能为空）：每项只能是 `"light"` 或 `"dark"`，并且必须包含 `"light"`。
- `tokens`（列表，必需）。每项：
  - `name`（字符串，必需，唯一，必须以 `--` 开头）
  - `category`（必需）：`"color"` | `"typography"` | `"spacing"` | `"radius"` | `"shadow"` | `"other"`
  - `value`（字符串，必需，不能为空）：浅色 / 默认值
  - `dark_value`（字符串，可选）
  - `description`（字符串，可选）
- `components`（列表，必需）。每项：
  - `id`（字符串，必需，唯一，匹配 `^[a-z0-9-]+$`）
  - `name`（字符串，必需，不能为空）
  - `category`（字符串，可选）
  - `description`（字符串，可选）
  - `states`（列表，必需，至少一项）。每个状态：
    - `name`（字符串，必需，不能为空）
    - `description`（字符串，可选）
    - `html`（字符串，必需，不能为空）：使用 `components.css` class 的纯 HTML 片段

## CSS 规则

- 浅色 / 默认自定义属性写在 `tokens.css` 的 `:root { ... }` 里。
- `themes` 含 `"dark"` 时，`tokens.css` 必须有 `[data-theme="dark"] { ... }` 块。
- `tokens[].name` 里的每一个名字都必须在 `tokens.css` 中声明。
- 写了 `dark_value` 的 token，必须在 `[data-theme="dark"]` 块里声明。
- 组件预览加载 `/ds/tokens.css`、`/ds/components.css`，若已安装还会加载 `/ds/components.js`。预览文档把 `data-theme` 设为 `light` 或 `dark`。

## 校验（硬性门槛）

`uic ds validate <dir>`、`canvas.py ds validate <dir>` 和 `PUT /api/design-system` 使用同一套检查：

1. 必需文件存在，JSON 必需字段类型符合上文。
2. Token 名唯一且以 `--` 开头。组件 id 唯一且匹配 `^[a-z0-9-]+$`。每个组件至少有一个 `html` 非空的状态。
3. 浅色以及（若声明了）深色的 Token 与 CSS 一致。
4. 拒绝外部 CDN 地址：`tokens.css`、`components.css`、`components.js` 和每个状态的 `html` 中，`@import`、`url(...)`、`<link>`、`<script src=...>` 不得出现 `http://` 或 `https://`。内网和离线使用必须仍然可用。

失败的推送不会替换已有镜像。服务器先完整校验，写入临时目录，再替换 `<runtime>/design-system/`。

## HTTP

读取不需要 token。

```text
GET <origin>/ds
GET <origin>/ds/
GET <origin>/ds/spec.md
GET <origin>/ds/spec.md?lang=zh
GET <origin>/ds/design-system.json
GET <origin>/ds/tokens.css
GET <origin>/ds/components.css
GET <origin>/ds/components.js
```

`GET /ds` 会重定向到 `/ds/`。尚未安装镜像时，镜像文件返回 404。`/ds/` 仍可打开，并说明如何推送。

写入：

```text
PUT <origin>/api/design-system
Authorization: Bearer <UI_CANVAS_TOKEN>
Content-Type: application/json
```

正文：

```json
{
  "design-system.json": { "...清单对象或 JSON 文本..." },
  "tokens.css": ":root { ... }",
  "components.css": ".btn { ... }",
  "components.js": "可选"
}
```

远程写入 token 与其他 `uic` 写入相同。请求若带了 `Origin` 或 `Sec-Fetch-Site`，还要遵守列表写接口的同源规则。未配置 token 时返回 403。缺少或错误的 Bearer token 返回 401。校验失败返回 400，正文为 `{"error":"...","errors":["..."]}`。安装成功则返回已保存清单的摘要。

## 命令行

只用客户端时（从 `<origin>/uic.py` 下载的 `uic`）：

```bash
uic ds spec --server <origin>
uic ds validate ./my-design-system
uic ds push ./my-design-system --server <origin>
```

在存放 runtime 的机器上：

```bash
python3 "<runtime>/app/scripts/canvas.py" ds spec --runtime-dir "<runtime>" --list-port <port>
python3 "<runtime>/app/scripts/canvas.py" ds validate ./my-design-system --runtime-dir "<runtime>" --list-port <port>
python3 "<runtime>/app/scripts/canvas.py" ds push ./my-design-system --runtime-dir "<runtime>" --list-port <port>
```

`canvas.py ds push` 校验目录并安装到 `<runtime>/design-system/`。`uic ds push` 先在本地校验，再 `PUT` 这些文件。

应用副本里有一份能通过校验的示例：`examples/design-system-sample/`。

## 展示页

`/ds/` 显示已安装的名称、版本、来源和更新时间，并提供回到 `/` 的链接。`themes` 含 `"dark"` 时，浅色 / 深色开关会同时切换预览的 `data-theme` 和页面上的 token 值。Token 按分类分组，并自动给出预览。每个组件状态在隔离的 iframe 中渲染，组件 CSS 不会漏进展示页外壳。每个状态还有可复制的 HTML 片段。

尚未安装镜像时，`/ds/` 会提示阅读本规范并运行 `uic ds push <dir>`。
