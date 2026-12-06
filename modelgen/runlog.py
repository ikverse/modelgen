"""One plain-text log per model, logs\\<model>.log, with a block for every run: what was asked,
the settings that shape the result, every step, agent run, Blender job and critic result, and a
closing summary. Made to be pasted into a troubleshooting chat, so every value is cut short,
repeated lines are folded, and a file over MAX_BYTES drops its oldest runs.

It listens to the database's event stream (db.subscribe), so most of what it writes needs no
extra code where it happens. Blender jobs report here directly (blender.run_job), knowing their
model from the `current` context variable that pipeline.run sets.
"""

import contextvars
import json
import threading
import time
from pathlib import Path

from . import config, db

MAX_BYTES = 2_000_000   # a file over this drops its oldest runs
FIELD_CHARS = 300       # longest value written on one line
ANSWER_CHARS = 600      # longest agent answer
TRACE_LINES = 40        # last lines of a traceback or of Blender's output
RUN_MARK = "===== RUN "

current = contextvars.ContextVar("runlog_project", default=None)

_lock = threading.RLock()
_runs = {}    # project: this run's totals (started, cost, agent runs, Blender jobs, versions)
_last = {}    # project: [last line written, times it came again since]
SKIP = {"tool_call"}  # its tool_done line says the same, with the result


def logs_dir():
    return config.workdir() / "logs"


def path_for(project):
    return logs_dir() / f"{project}.log"


def start():
    db.subscribe(on_event)


def stop():
    db.unsubscribe(on_event)


# --- cutting values short ---------------------------------------------------------------

def cut(value, chars=FIELD_CHARS):
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, default=str)
    text = " ".join(text.split())
    return text if len(text) <= chars else text[:chars] + f"... (+{len(text) - chars} chars)"


def tail(text, lines=TRACE_LINES):
    parts = (text or "").rstrip().splitlines()
    if len(parts) > lines:
        parts = [f"... ({len(parts) - lines} earlier lines cut)"] + parts[-lines:]
    return "\n".join("      | " + p for p in parts)


def _clock(created=None):
    return (created or db.now())[11:19]


# --- writing ----------------------------------------------------------------------------

def _write(project, text, fold=True):
    """Add text to the model's log. A line equal to the one before is counted, not written again."""
    with _lock:
        last = _last.setdefault(project, ["", 0])
        if fold and text == last[0]:
            last[1] += 1
            return
        out = ""
        if last[1]:
            out += f"         (the line above came {last[1]} more times)\n"
        last[0], last[1] = (text, 0) if fold else ("", 0)
        out += text + "\n"
        path = path_for(project)
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as f:
            f.write(out)


def trim(project, max_bytes=MAX_BYTES):
    """Drop the oldest runs until the file is under max_bytes; the newest run always stays whole."""
    path = path_for(project)
    with _lock:
        if not path.is_file() or path.stat().st_size <= max_bytes:
            return
        text = path.read_text(encoding="utf-8")
        blocks = [b for b in text.split(RUN_MARK) if b]
        blocks = [RUN_MARK + b if not b.startswith(RUN_MARK) else b for b in blocks]
        dropped = 0
        while len(blocks) > 1 and sum(len(b.encode("utf-8")) for b in blocks) > max_bytes:
            blocks.pop(0)
            dropped += 1
        note = f"(the {dropped} oldest run(s) were dropped to keep this file small)\n\n" if dropped else ""
        path.write_text(note + "".join(blocks), encoding="utf-8")


# --- the run header and summary ---------------------------------------------------------

SETTINGS = [("render", "engine"), ("render", "device"), ("render", "size"), ("render", "samples"),
            ("loop", "pass_score"), ("loop", "max_rounds"), ("loop", "parallel_builders"),
            ("loop", "lead_builder_model"), ("objects", "generator"), ("blender", "timeout_s"),
            ("blender", "concurrent")]


def _header(project, event):
    from . import __version__, runner
    data = event["data"] or {}
    proj = db.get_project(project) or {}
    lines = [f"{RUN_MARK}{event['created']} =====",
             f"app        ModelGen {__version__}",
             f"model      {project}  (title: {cut(proj.get('title') or '', 120)})",
             f"run kind   {data.get('kind')}" + (f", measured against v{data['base']}" if data.get("base") else "")
             + (f", {data['only']} selected changes" if data.get("only") else ""),
             f"asked      {cut(data.get('text') or '', 800)}"]
    if proj.get("request") and proj.get("request") != data.get("text"):
        lines.append(f"first ask  {cut(proj['request'], 800)}")
    if proj.get("options"):
        lines.append(f"options    {cut(proj['options'], 500)}")
    spec = proj.get("spec") or {}
    if isinstance(spec, dict) and spec:
        kind = {k: spec[k] for k in ("type", "kind", "category", "path", "object") if spec.get(k)}
        if kind:
            lines.append(f"type       {cut(kind, 200)}")
    versions = db.versions(project)
    if versions:
        lines.append("versions   " + ", ".join(f"v{v['number']} {v.get('status')}"
                                              + (f" {v['score']:g}" if v.get("score") is not None else "")
                                              for v in versions[-8:]))
    lines.append("settings   " + ", ".join(f"{s}.{k}={config.get(s, k)}" for s, k in SETTINGS))
    try:
        models = {}
        for a in runner.list_agents():
            models.setdefault(a.model, []).append(a.name)
        lines.append("agents     " + "; ".join(f"{m}: {', '.join(n)}" for m, n in models.items()))
    except Exception as exc:
        lines.append(f"agents     (not read: {exc})")
    lines.append(f"blender    {config.blender_path() or 'not found'}")
    lines.append("")
    return "\n".join(lines)


def _summary(project, event, totals):
    data = event["data"] or {}
    seconds = time.monotonic() - totals["clock"]
    bits = ["ok" if data.get("ok") else f"FAILED: {cut(data.get('error') or '', 200)}"]
    if data.get("reason"):
        bits.append(f"reason: {cut(data['reason'], 200)}")
    if data.get("version") is not None:
        bits.append(f"final v{data['version']}")
    if data.get("score") is not None:
        bits.append(f"score {data['score']}")
    if "passed" in data:
        bits.append("passed" if data["passed"] else "not passed")
    bits += [f"{seconds / 60:.1f} min", f"${totals['cost']:.2f}", f"{totals['agents']} agent runs",
             f"{totals['blender']} Blender jobs ({totals['blender_failed']} failed)",
             f"versions built: {', '.join('v' + str(v) for v in totals['versions']) or 'none'}"]
    return "\n" + f"{_clock(event['created'])} END   " + " | ".join(bits) + "\n\n"


# --- events -----------------------------------------------------------------------------

def _version_result(project, number):
    """The critic's result and the checks of a finished version, read from its folder."""
    from .pipeline import version_dir
    folder = version_dir(project, number)
    lines = []
    for name in ("checks.json", "review.json"):
        try:
            found = json.loads((folder / name).read_text(encoding="utf-8"))
        except Exception:
            continue
        if name == "checks.json":
            gates = found.get("gates") or {}
            failed = {k: g.get("detail") for k, g in gates.items() if isinstance(g, dict) and not g.get("pass")}
            passed = [k for k, g in gates.items() if isinstance(g, dict) and g.get("pass")]
            lines.append(f"         checks {'pass' if found.get('passed') else 'FAIL'}; passed: {', '.join(passed) or '-'}")
            for k, detail in failed.items():
                lines.append(f"         gate FAILED {k}: {cut(detail or '', 250)}")
            for w in (found.get("warnings") or [])[:5]:
                lines.append(f"         check warning: {cut(w, 200)}")
        else:
            if found.get("scores"):
                lines.append(f"         critic scores {cut(found['scores'], 250)}")
            for key in ("verdict", "measured_score"):
                if found.get(key) is not None:
                    lines.append(f"         {key}: {cut(found[key], 250)}")
            for key in ("features", "must_show", "missing"):
                if found.get(key):
                    lines.append(f"         {key}: {cut(found[key], 400)}")
            for c in (found.get("changes") or [])[:6]:
                if isinstance(c, dict):
                    lines.append(f"         change -> {c.get('target', '?')}: {cut(c.get('change') or c, 200)}")
            if found.get("tool_faults"):
                lines.append(f"         tool faults: {cut(found['tool_faults'], 300)}")
    return lines


def _line(event):
    kind, data, agent = event["kind"], event["data"] or {}, event.get("agent")
    who = f" [{agent}]" if agent else ""
    head = f"{_clock(event['created'])} {kind:<15}{who} "
    if kind == "run":
        state = "ok" if data.get("ok") else f"FAILED: {cut(data.get('error') or '', 400)}"
        text = (f"{head}{cut(data.get('doing') or '', 120)} | {data.get('model')} | {data.get('turns')} turns | "
                f"{data.get('seconds')}s | ${float(data.get('cost_usd') or 0):.3f} | {state}")
        if data.get("answer"):
            text += f"\n         answer: {cut(data['answer'], ANSWER_CHARS)}"
        return text
    if kind == "tool_done":
        return f"{head}{data.get('tool')} {'ok' if data.get('ok') else 'FAILED'}: {cut(data.get('text') or '', 200)}"
    trace = data.get("traceback")
    rest = {k: v for k, v in data.items() if k != "traceback"}
    if list(rest) == ["text"]:
        text = head + cut(rest["text"])
    else:
        text = head + cut(rest) if rest else head.rstrip()
    if trace:
        text += "\n" + tail(trace)
    return text


def on_event(event):
    project = event.get("project")
    if not project or event["kind"] in SKIP:
        return
    try:
        with _lock:
            kind, data = event["kind"], event["data"] or {}
            if kind == "build_started":
                trim(project)
                _last.pop(project, None)
                _runs[project] = {"clock": time.monotonic(), "cost": 0.0, "agents": 0, "blender": 0,
                                  "blender_failed": 0, "versions": []}
                _write(project, _header(project, event), fold=False)
                return
            totals = _runs.get(project)
            if kind == "finished":
                if totals is None:
                    totals = {"clock": time.monotonic(), "cost": 0.0, "agents": 0, "blender": 0,
                              "blender_failed": 0, "versions": []}
                _write(project, _summary(project, event, totals), fold=False)
                _runs.pop(project, None)
                _last.pop(project, None)
                trim(project)
                return
            if totals is not None:
                if kind == "run":
                    totals["agents"] += 1
                    totals["cost"] += float(data.get("cost_usd") or 0)
                elif kind == "version_started" and data.get("version") is not None:
                    totals["versions"].append(data["version"])
            _write(project, _line(event))
            if kind == "version_done" and data.get("version") is not None:
                extra = _version_result(project, data["version"])
                if extra:
                    _write(project, "\n".join(extra), fold=False)
    except Exception:  # the log must never stop a build
        pass


# --- Blender jobs -----------------------------------------------------------------------

def blender_job(steps, result):
    """One headless Blender run finished: which steps, how long, and on failure the end of its output."""
    project = current.get()
    if not project:
        return
    try:
        labels = [s.get("label") or s.get("name") or s.get("kind") or "?" for s in steps or []]
        shown = ", ".join(labels[:8]) + (f" (+{len(labels) - 8} more)" if len(labels) > 8 else "")
        if result.missing:
            state = "FAILED: Blender not found"
        elif result.timed_out:
            state = "FAILED: timed out"
        else:
            state = "ok" if result.ok else "FAILED" + (f" at {result.failed_step}" if result.failed_step else "")
        text = f"{_clock()} blender         {len(labels)} steps: {cut(shown, 250)} | {result.seconds:.1f}s | {state}"
        if not result.ok and not result.missing:
            text += "\n" + tail(result.traceback or result.stdout)
        with _lock:
            totals = _runs.get(project)
            if totals is not None:
                totals["blender"] += 1
                totals["blender_failed"] += 0 if result.ok else 1
            _write(project, text, fold=False)
    except Exception:
        pass
