"""The decluttered page: every file index.html loads is served, and app.js starts and draws with
the old elements (chat, tabs, status bar) gone and without the chat panel."""

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from modelgen import server

MAP = Path(__file__).resolve().parent.parent / "map"


def test_every_file_index_html_loads_is_served():
    html = (MAP / "index.html").read_text(encoding="utf-8")
    refs = set(re.findall(r'(?:href|src)="((?:css|js|fonts)/[\w./-]+)', html))
    refs |= {f"js/{n}.js" for n in re.findall(r"\? '(\w+)' : '(\w+)'\) \+ '\.js", html)[0]}  # live.js / demo.js
    assert {"css/app.css", "css/chat.css", "js/app.js", "js/chat.js", "js/live.js", "js/demo.js", "fonts/InterVariable.woff2"} <= refs
    with TestClient(server.app) as c:
        for ref in sorted(refs):
            assert c.get(f"/map/{ref}").status_code == 200, ref
        css = c.get("/map/css/app.css").text
        for font in re.findall(r'url\("\.\./(fonts/[^"]+)"\)', css):
            assert c.get(f"/map/{font}").status_code == 200, font


def test_app_js_starts_and_draws_without_the_removed_elements():
    node = shutil.which("node")
    if not node:
        pytest.skip("Node.js is not installed")
    out = subprocess.run([node, str(Path(__file__).with_name("page_shell.js"))], capture_output=True, text=True,
                         timeout=60, encoding="utf-8")
    r = json.loads(out.stdout or "{}")
    assert r.get("ok"), r.get("error") or out.stderr
    assert r["started"] and r["noChat"] and r["mode"] == "review"
    assert r["reviewDrawn"]  # the plain review and "Build v3 with 1 fix"
    assert str(r["inboxDot"]) == "1" and r["healthGrey"]  # the question waits; ClaudeIn not checked yet
    assert r["toast"] and r["pick"] and r["compare"] and r["errors"] == []
    assert r["popOpen"] and r["popNext"] and r["popClosed"]  # the shot popup opens, steps and closes from outside
    # the right panel: squeezed to 320 in a small window, back to 420 when it grows (your width was not lost),
    # 420 + a 100px drag, then stopped where the 3D view keeps 420px (1600 - 92 - 420), and kept
    assert r["sideSmall"] == "320px" and r["sideBack"] == "420px"
    assert r["sideW"] == "520px" and r["sideMax"] == "1088px" and r["sideKept"] == 1088
