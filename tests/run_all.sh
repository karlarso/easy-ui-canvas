#!/bin/sh
# SPDX-License-Identifier: Apache-2.0
# Run every test; optional ones skip themselves when their dependencies are missing.
cd "$(dirname "$0")/.." || exit 1
# Keep the suite off live GitHub. Update-check unit tests override this and mock the fetch seam.
export UI_CANVAS_DISABLE_UPDATE_CHECK=1
status=0
run() { echo "== $*"; "$@" || status=1; }
run python3 tests/test_i18n.py
run python3 tests/test_list_layout.py
run python3 tests/test_app_version.py
run python3 tests/test_update_check.py
run python3 tests/test_agent_guide.py
run python3 tests/test_canvas_id.py
run python3 tests/test_archive.py
run python3 tests/test_server.py
run python3 tests/test_path_routing.py
run python3 tests/test_lock.py
run python3 tests/test_rename.py
run python3 tests/test_snapshots_api.py
run python3 tests/test_board_comments.py
run python3 tests/test_gzip.py
run python3 tests/test_design_api.py
run python3 tests/test_preview_hosts.py
run python3 tests/test_remote_write_token.py
run python3 tests/test_remote_canvas_api.py
run python3 tests/test_uic_cli.py
run python3 tests/test_export_mobile.py
run python3 tests/test_export_version.py
run python3 tests/test_host_css_isolation.py
run python3 tests/test_frame_shell_css.py
if command -v node >/dev/null 2>&1; then run node tests/wheel_router.test.js; else echo "SKIP: node not found"; fi
if command -v node >/dev/null 2>&1; then run node tests/tile_layout.test.js; fi
if command -v node >/dev/null 2>&1; then run node tests/board_notes.test.js; fi
if command -v node >/dev/null 2>&1; then run node tests/comment_click.test.js; fi
if command -v node >/dev/null 2>&1; then run node tests/comment_copy.test.js; fi
if command -v node >/dev/null 2>&1; then run node tests/mobile_entry.test.js; fi
if command -v node >/dev/null 2>&1; then run node tests/lazy_frames.test.js; fi
if command -v node >/dev/null 2>&1; then run node tests/design_md.test.js; fi
if command -v node >/dev/null 2>&1; then run node tests/frame_ref.test.js; fi
if command -v node >/dev/null 2>&1; then run node tests/element_address.test.js; fi
if command -v node >/dev/null 2>&1; then run node tests/history_link.test.js; fi
if command -v node >/dev/null 2>&1; then run node tests/preview_hosts.test.js; fi
if command -v node >/dev/null 2>&1; then run node tests/export_version.test.js; fi
if command -v node >/dev/null 2>&1; then run python3 tests/qr_verify.py; fi
run python3 tests/browser_mobile_entry.py
run python3 tests/browser_smoke.py
run python3 tests/browser_list_layout.py
run python3 tests/browser_update_check.py
run python3 tests/browser_keep_scroll.py
run python3 tests/browser_tile_layout.py
run python3 tests/browser_board_comments.py
run python3 tests/browser_flow_comments.py
run python3 tests/browser_lazy_frames.py
run python3 tests/browser_design_notes.py
run python3 tests/browser_frame_ref.py
run python3 tests/browser_clipboard_fallback.py
run python3 tests/browser_archived.py
run python3 tests/browser_host_css_isolation.py
run python3 tests/browser_frame_shell_css.py
run python3 tests/browser_zoom_toolbar.py
exit $status
