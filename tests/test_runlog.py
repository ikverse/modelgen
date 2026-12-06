"""The per-model run log (logs\\<model>.log), fed fake events: no build, no Blender."""

import json

import pytest

from modelgen import config, db, runlog
from modelgen.tools.blender import BlenderResult


@pytest.fixture
def logged():
    project = db.create_project("Log Test Lamp", "a desk lamp")["name"]
    runlog.path_for(project).unlink(missing_ok=True)
    runlog.start()
    yield project
    runlog.stop()


def text(project):
    return runlog.path_for(project).read_text(encoding="utf-8")


def test_a_run_gets_header_lines_and_summary(logged):
    db.add_event("build_started", project=logged, data={"kind": "new", "text": "a desk lamp"})
    db.add_event("run", project=logged, agent="critic", data={
        "doing": "review v1", "ok": True, "error": None, "cost_usd": 0.5, "turns": 3, "seconds": 12.0,
        "model": "claude-opus-5-5", "answer": "x" * 2000})
    for _ in range(4):
        db.add_event("warning", project=logged, data={"text": "same warning"})
    db.add_event("error", project=logged, data={"text": "boom", "traceback": "\n".join(f"line {i}" for i in range(100))})
    db.add_event("finished", project=logged, data={"ok": False, "error": "boom"})
    out = text(logged)
    assert out.startswith(runlog.RUN_MARK) and "asked      a desk lamp" in out and "settings   render.engine=" in out
    assert out.count("same warning") == 1 and "came 3 more times" in out
    assert "answer: " + "x" * runlog.ANSWER_CHARS + "..." in out
    assert "line 99" in out and "line 10\n" not in out and "earlier lines cut" in out
    assert "END   FAILED: boom" in out and "$0.50" in out and "1 agent runs" in out


def test_blender_job_logs_its_failure_only_inside_a_build(logged):
    failed = BlenderResult(ok=False, failed_step="build part 'arm'", traceback="Traceback\nValueError: bad", seconds=2.0)
    runlog.blender_job([{"label": "build part 'arm'"}], failed)
    assert not runlog.path_for(logged).exists()  # no build running here
    token = runlog.current.set(logged)
    try:
        runlog.blender_job([{"label": "build part 'arm'"}], failed)
    finally:
        runlog.current.reset(token)
    out = text(logged)
    assert "FAILED at build part 'arm'" in out and "ValueError: bad" in out


def test_version_done_adds_failed_gates_and_critic_changes(logged):
    folder = config.projects_dir() / logged / "v1"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "checks.json").write_text(json.dumps({"passed": False, "gates": {
        "on_floor": {"pass": True, "detail": "ok"}, "watertight": {"pass": False, "detail": "open edges in arm"}}}))
    (folder / "review.json").write_text(json.dumps({"score": 44, "scores": {"parts": 3},
                                                    "changes": [{"target": "arm", "change": "close the edges"}]}))
    db.add_event("version_done", project=logged, data={"version": 1, "score": 44, "passed": False})
    out = text(logged)
    assert "gate FAILED watertight: open edges in arm" in out and "change -> arm: close the edges" in out


def test_a_big_file_drops_its_oldest_runs(logged):
    path = runlog.path_for(logged)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(f"{runlog.RUN_MARK}run {i}\n" + "y" * 1000 + "\n" for i in range(5)), encoding="utf-8")
    runlog.trim(logged, max_bytes=2500)
    out = text(logged)
    assert "run 0" not in out and "run 4" in out and "oldest run(s) were dropped" in out
