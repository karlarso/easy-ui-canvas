# Design System Mirror specification

This list keeps **one** design-system mirror under `<runtime>/design-system/`. People open the auto-rendered showcase at `/ds/`. Agents generate a compliant directory and push it. Do not edit existing canvases, `canvas.json`, `project.json`, snapshots, or ZIP export to install a mirror.

`?lang=en` or `?lang=zh` on `/ds/spec.md` forces the language of this document. Without it, the spec follows the list language, same as `/agent.md`.

## Files

A mirror directory contains:

| File | Required | Role |
| --- | --- | --- |
| `design-system.json` | yes | Manifest: name, themes, tokens, components |
| `tokens.css` | yes | Light tokens in `:root`; dark overrides in `[data-theme="dark"]` |
| `components.css` | yes | Component classes used by state HTML |
| `components.js` | no | Optional behaviour for previews |

No other file is installed. Do not load fonts, CSS, or scripts from a CDN.

## `design-system.json`

```json
{
  "schema_version": 1,
  "name": "Harbor",
  "version": "1.0.0",
  "source": "optional origin note",
  "updated_at": "2026-12-30T00:00:00+00:00",
  "themes": ["light", "dark"],
  "tokens": [
    {
      "name": "--color-accent",
      "category": "color",
      "value": "#1f6feb",
      "dark_value": "#6ea8ff",
      "description": "Accent"
    }
  ],
  "components": [
    {
      "id": "button",
      "name": "Button",
      "category": "Actions",
      "description": "Primary action",
      "states": [
        {"name": "Primary", "description": "Main call to action", "html": "<button class=\"btn btn-primary\" type=\"button\">Save</button>"}
      ]
    }
  ]
}
```

- `schema_version` (int, required): must be `1`.
- `name` (string, required): non-empty.
- `version` (string, optional).
- `source` (string, optional).
- `updated_at` (string, optional): ISO 8601 UTC. The server fills this on push when it is omitted.
- `themes` (list of strings, required, non-empty): each value is `"light"` or `"dark"`. `"light"` must be present.
- `tokens` (list, required). Each item:
  - `name` (string, required, unique, must start with `--`)
  - `category` (required): `"color"` | `"typography"` | `"spacing"` | `"radius"` | `"shadow"` | `"other"`
  - `value` (string, required, non-empty): light / default value
  - `dark_value` (string, optional)
  - `description` (string, optional)
- `components` (list, required). Each item:
  - `id` (string, required, unique, `^[a-z0-9-]+$`)
  - `name` (string, required, non-empty)
  - `category` (string, optional)
  - `description` (string, optional)
  - `states` (list, required, at least one). Each state:
    - `name` (string, required, non-empty)
    - `description` (string, optional)
    - `html` (string, required, non-empty): a pure HTML snippet that uses `components.css` classes

## CSS rules

- Put light / default custom properties in a `:root { ... }` block in `tokens.css`.
- When `"dark"` is in `themes`, `tokens.css` must contain a `[data-theme="dark"] { ... }` block.
- Every `tokens[].name` must be declared in `tokens.css`.
- Every token that sets `dark_value` must be declared inside the `[data-theme="dark"]` block.
- Component previews load `/ds/tokens.css`, `/ds/components.css`, and `/ds/components.js` when that file is installed. The preview document sets `data-theme` to `light` or `dark`.

## Validation (hard gates)

`uic ds validate <dir>`, `canvas.py ds validate <dir>`, and `PUT /api/design-system` run the same checks:

1. Required files exist and required JSON fields have the types above.
2. Token names are unique and start with `--`. Component ids are unique and match `^[a-z0-9-]+$`. Every component has at least one state with non-empty `html`.
3. Token–CSS parity for light and, when declared, dark.
4. Reject external CDN URLs: `http://` or `https://` in `@import`, `url(...)`, `<link>`, or `<script src=...>` across `tokens.css`, `components.css`, `components.js`, and every state `html`. Intranet and offline use must keep working.

A failed push never replaces an existing mirror. The server validates first, writes a temporary directory, then swaps `<runtime>/design-system/`.

## HTTP

Reads need no token.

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

`GET /ds` redirects to `/ds/`. Mirror files return 404 when no mirror is installed. `/ds/` still opens and explains how to push one.

Write:

```text
PUT <origin>/api/design-system
Authorization: Bearer <UI_CANVAS_TOKEN>
Content-Type: application/json
```

Body:

```json
{
  "design-system.json": { "...manifest object or JSON text..." },
  "tokens.css": ":root { ... }",
  "components.css": ".btn { ... }",
  "components.js": "optional"
}
```

Same remote-write token as the other `uic` writes. When the request sends `Origin` or `Sec-Fetch-Site`, the same-origin rule used by list writes also applies. Missing token configuration is 403. A missing or wrong Bearer token is 401. Validation failure is 400 with `{"error":"...","errors":["..."]}`. A successful install returns the stored manifest summary.

## CLI

Client-only (`uic`, downloaded from `<origin>/uic.py`):

```bash
uic ds spec --server <origin>
uic ds validate ./my-design-system
uic ds push ./my-design-system --server <origin>
```

On the machine that holds the runtime:

```bash
python3 "<runtime>/app/scripts/canvas.py" ds spec --runtime-dir "<runtime>" --list-port <port>
python3 "<runtime>/app/scripts/canvas.py" ds validate ./my-design-system --runtime-dir "<runtime>" --list-port <port>
python3 "<runtime>/app/scripts/canvas.py" ds push ./my-design-system --runtime-dir "<runtime>" --list-port <port>
```

`canvas.py ds push` validates the directory and installs it into `<runtime>/design-system/`. `uic ds push` validates locally, then `PUT`s the files.

A sample that passes validation ships at `examples/design-system-sample/` in the app copy.

## Showcase

`/ds/` renders the installed name, version, source, and updated time, with a link back to `/`. When `"dark"` is in `themes`, a Light / Dark control switches preview `data-theme` and the token values on screen. Tokens are grouped by category with automatic previews. Each component state renders in an isolated iframe so component CSS stays out of the showcase chrome. Each state also has a copyable HTML snippet.

When no mirror is installed, `/ds/` tells you to read this spec and run `uic ds push <dir>`.
