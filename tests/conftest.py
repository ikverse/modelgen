"""Shared test setup: every test gets its own empty working folder (data, projects, library), and
tests marked `blender` skip with the install command when Blender is not on this PC."""

import os
import sys
import tempfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("MODELGEN_WORKDIR", tempfile.mkdtemp(prefix="modelgen-tests-"))

from modelgen import config as mg_config, db  # noqa: E402

SKIP_BLENDER = f"Blender not installed — run: {mg_config.INSTALL_HINT}"
FIXTURES = Path(__file__).resolve().parent / "fixtures"


def pytest_configure(config):
    config.addinivalue_line("markers", "blender: needs Blender installed (skipped when it is not)")
    config.addinivalue_line("markers", "real_judge: run the acceptance agent's steps as they are (not the plain fake)")


def pytest_collection_modifyitems(config, items):
    if mg_config.blender_path():
        return
    skip = pytest.mark.skip(reason=SKIP_BLENDER)
    for item in items:
        if "blender" in item.keywords:
            item.add_marker(skip)


PLAIN_LIST = {"object": "the model", "pose": "",
              "features": [{"id": 1, "name": "the whole model", "what": "the object asked for", "must": True}],
              "sizes": [{"id": 1, "feature": "whole", "axis": "largest", "min": 0.001, "max": 1000.0,
                         "source": "typical", "note": ""}],
              "colours": []}


@pytest.fixture(autouse=True)
def plain_acceptance(request, monkeypatch):
    """The acceptance agent's two steps answered plainly, so a test of anything else runs no extra
    agent: one feature (the whole model), any size, no colours, built by every inventory row. A test
    marked real_judge gets the real steps (with its own faked agents)."""
    if request.node.get_closest_marker("real_judge"):
        yield
        return
    from modelgen import judge

    async def ensure(project, text, research=None, kind_name="object", extra=None):
        have = judge.saved_acceptance(project)
        if have is None:
            import json
            have = json.loads(json.dumps(PLAIN_LIST))
            judge.acc.save(judge.project_dir(project), have)
        return have

    async def mapping(project, listing, rows, what):
        names = judge.inventory.names(rows)
        return [{"feature": f["id"], "how": "built", "makes": names, "note": ""} for f in listing["features"]]

    monkeypatch.setattr(judge, "ensure_acceptance", ensure)
    monkeypatch.setattr(judge, "map_acceptance", mapping)
    yield


@pytest.fixture(autouse=True)
def workdir(tmp_path, monkeypatch):
    monkeypatch.setenv("MODELGEN_WORKDIR", str(tmp_path))
    db.close()
    yield tmp_path
    db.close()
