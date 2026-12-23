# AGENTS.md

Maintain this repo. Everyday use of a running list or canvas → that origin's `/agent.md`. Deploy → `DEPLOY.md`.

- Stdlib only; no build.
- Merge `main` with a **merge commit** (no squash).
- SemVer 2.0.0 (`APP_VERSION` in `scripts/canvas.py`). Every PR merged to `main` cuts a release unless explicitly opted out: bump SemVer, move notes to `docs/release-notes/vX.Y.Z.md`, reset `unreleased.md`, push tag `vX.Y.Z` after merge.
- Log user-facing changes in `docs/release-notes/unreleased.md`.
- Rename must dual-write `canvas.json` + `project.json`.
- List UI: Mobile preview stays outside More at every width (the large control at ≤700px). Rename also stays outside More. Lock and Archive stay in More.
- If how Agents use a running list or canvas changes, update `assets/agent.*.md` (served as `/agent.md` on both).
