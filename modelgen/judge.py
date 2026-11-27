"""The one critic, run: the acceptance list written before a build, matched to what the sheet
builds, and every finished version reviewed by three independent critics whose reviews are made
one by tools/review.py (OBJECTS_PLAN.md, "One critic").

Every kind of model goes through here: the sheet paths, the forms and container paths, cars,
people, mechanisms, scenes and ready-made models. The pipeline calls:

- ensure_acceptance(project, text, research): the project's list, written once (acceptance agent);
- map_acceptance(project, listing, rows, what): each listed feature matched to the inventory;
- version_rows(...): what a version built, by feature (tools/inventory.py);
- review_version(rnd, ...): the three reviews and the one verdict, as review.json.
"""

import asyncio
import json
from pathlib import Path

from . import config, db, families, runner
from . import paths as path_registry
from .tools import acceptance as acc
from .tools import agent_tools as at
from .tools import blender, character, inventory, render, review

FEATURES_FILE = "features.json"   # in a version's folder: what it built, the mapping and the measured tables
RETRY_S = (30, 120)               # waits before asking a critic again after a run that stopped without an answer


class JudgeError(RuntimeError):
    pass


def project_dir(project):
    return config.projects_dir() / project


def _json(obj):
    return json.dumps(obj, indent=1, ensure_ascii=False, default=str)


def _caps(agent):
    """An agent's turns: as many as it needs (config.yaml caps), with no dollar cap."""
    return {"max_turns": max(30, config.caps(agent)["max_turns"]), "max_budget_usd": config.NO_CAP_USD}


# --- the acceptance list ---------------------------------------------------------------------

def saved_acceptance(project):
    return acc.load(project_dir(project))


async def ensure_acceptance(project, text, research=None, kind_name="object", extra=None):
    """The project's acceptance list: the saved one, or one the acceptance agent writes now from the
    request (and the research) and saves with the project. extra: the person's own added items."""
    have = saved_acceptance(project)
    if have is not None:
        if extra:
            have = acc.add_items(have, extra)
            acc.save(project_dir(project), have)
        return have
    sink = {}
    what = review.kind(kind_name).get("what") or "a 3D model"
    prompt = ["Job 1: write the acceptance list for this request.", "", "## Request", str(text or ""), "",
              f"It will be built as {what}."]
    if research:
        prompt += ["", "## Research: the real thing, looked up", _json(research),
                   "Its `unverified` list holds guesses: never give one of them as a size's source; look the number "
                   "up, or give the usual range of real ones as `typical`."]
    res = None
    for _ in range(3):
        res = await runner.run_agent("acceptance", "\n".join(prompt), at.acceptance_tools(sink), project=project,
                                     doing="writing what the model must show", step=True, caps=_caps("acceptance"))
        if sink.get("acceptance"):
            listing = sink["acceptance"]
            acc.save(project_dir(project), listing)
            db.add_event("acceptance", project=project, agent="acceptance",
                         data={"features": [f["name"] for f in listing["features"]],
                               "sizes": len(listing["sizes"]), "colours": len(listing["colours"])})
            return listing
        if res is not None and runner.account_limit(getattr(res, "error", None) or ""):
            break
        prompt.append("\nYou must call submit_acceptance." + (f" Last error: {res.error}" if res and res.error else ""))
    raise JudgeError("the acceptance list could not be written" + (f": {res.error}" if res and res.error else ""))


def inventory_lines(rows):
    out = []
    for r in inventory.merged(rows):
        size = "x".join(f"{v:.3f}" for v in r["size"]) + " m" if r.get("size") else "size not measured"
        bits = [f"{r['pieces']} piece{'s' if r['pieces'] != 1 else ''}" if r["pieces"] else "a shape in a piece",
                size, "colour " + "/".join(r["colours"]) if r.get("colours") else ""]
        if r.get("numbers"):
            bits.append(json.dumps(r["numbers"], ensure_ascii=False)[:160])
        if not r.get("reads", True):
            bits.append(f"MAY NOT READ: {r.get('why')}")
        out.append(f"- {r['name']}: " + ", ".join(b for b in bits if b))
    return out


async def map_acceptance(project, listing, rows, what):
    """Each listed feature matched to the inventory rows that make it (or cannot), by the acceptance
    agent; every name checked against the inventory."""
    if not rows:
        return [{"feature": f["id"], "how": "built", "makes": [], "note": "no inventory: judged by eye"}
                for f in listing["features"]]
    sink = {}
    prompt = ["Job 2: match your acceptance list to what will be built.", "", "## The acceptance list",
              *acc.lines(listing), "", f"## The inventory: what the sheet of {what} builds", *inventory_lines(rows)]
    res = None
    for _ in range(3):
        res = await runner.run_agent("acceptance", "\n".join(prompt), at.mapping_tools(sink, listing, rows),
                                     project=project, doing="matching the list to what will be built", step=True,
                                     caps=_caps("acceptance"))
        if sink.get("mapping"):
            return sink["mapping"]
        if res is not None and runner.account_limit(getattr(res, "error", None) or ""):
            break
        prompt.append("\nYou must call submit_mapping." + (f" Last error: {res.error}" if res and res.error else ""))
    raise JudgeError("the acceptance list could not be matched to the inventory"
                     + (f": {res.error}" if res and res.error else ""))


# --- what a version built ---------------------------------------------------------------------

def _read(folder, name):
    f = Path(folder) / name
    try:
        return json.loads(f.read_text(encoding="utf-8")) if f.is_file() else None
    except ValueError:
        return None


def rows_of_plan(plan, spec=None):
    """The inventory rows a version's plan and sheet build, with no Blender (boxes from the numbers)."""
    plan, spec = plan or {}, spec or {}
    kind = plan.get("kind")
    if kind == "sheet":
        path = path_registry.get(plan.get("path"))
        rows = path.inventory_of(plan.get("sheet") or {}) if path else []
        for c in plan.get("custom") or []:
            rows.append(inventory.plain(c["name"].replace("_", " "), part=c["name"], size=c.get("size"),
                                        numbers={"custom": True, "about": c.get("description")}))
        return rows
    if kind == "character":
        return inventory.person(plan.get("character") or spec.get("character") or {})
    if kind == "parts":
        return inventory.mechanism(plan.get("mechanism") or spec.get("mechanism") or {})
    if at.shell_template(plan=plan):
        from .bpy_lib.shells import car_sheet
        sheet = plan.get("sheet") or {}
        try:
            feats = car_sheet.features(car_sheet.resolve(sheet))
        except Exception:
            feats = []
        return inventory.car(sheet, feats)
    return []


def version_rows(folder, plan, spec, measure=None):
    """What a version built, by feature: the plan's rows with each feature's box as Blender measured
    it (measure.json's `features`) when it was."""
    rows = rows_of_plan(plan, spec)
    measure = measure if measure is not None else (_read(folder, "measure.json") or {})
    return inventory.with_measured(rows, measure.get("features")) if measure.get("features") else inventory.finish(rows)


def whole_size(measure, spec=None):
    size = ((measure or {}).get("bbox") or {}).get("size")
    if size:
        return [float(v) for v in size]
    d = (spec or {}).get("dimensions") or {}
    return [float(d.get(k) or 0) for k in ("width", "depth", "height")]


def surface_colours(folder):
    """{slot: #RRGGBB} from the version's material report, when the build saved one."""
    report = _read(folder, "material_report.json") or {}
    out = {}
    for slot, v in report.items():
        hexa = inventory.hexa(str((v or {}).get("base_colour") or "")[-7:])
        if hexa:
            out[slot] = hexa
    return out


def feature_boxes(listing, mapping, rows):
    """One box per listed feature that is built and measured, for its close-up: [{label, lo, hi}]."""
    merged = {r["name"]: r for r in inventory.merged(rows)}
    out = []
    for f in listing["features"]:
        made = [merged[n] for m in mapping or [] if m["feature"] == f["id"] for n in m["makes"] if n in merged]
        boxed = [r for r in made if r.get("lo") and r.get("hi")]
        if not boxed:
            continue
        lo = [min(r["lo"][i] for r in boxed) for i in range(3)]
        hi = [max(r["hi"][i] for r in boxed) for i in range(3)]
        out.append({"label": f"F{f['id']} {f['name']}", "lo": lo, "hi": hi, "feature": f["id"]})
    return out


def save_features(folder, rows, mapping, tab, listing):
    Path(folder).mkdir(parents=True, exist_ok=True)
    (Path(folder) / FEATURES_FILE).write_text(_json({"rows": rows, "mapping": mapping, "table": tab,
                                                     "gaps": acc.gaps(listing, mapping)}), encoding="utf-8")
    acc.save(folder, listing)


def saved_features(folder):
    return _read(folder, FEATURES_FILE)


# --- the review ------------------------------------------------------------------------------

def task_lines(rnd, kind_name, listing, rows, tab, checks):
    """What every reviewer is told about the version: the same words for all three."""
    k = review.kind(kind_name)
    spec = rnd.spec or {}
    lines = [f"Review version {rnd.number}: {spec.get('object') or spec.get('summary') or 'the model'}.",
             f"It is {k.get('what')}.", ""]
    if spec.get("request"):
        lines += ["## The request", str(spec["request"]), ""]
    lines += ["## The acceptance list (fixed before the build; every version is judged against it)",
              *acc.lines(listing), "",
              "## What was built (by feature, measured)", *(inventory_lines(rows) or ["- (no inventory: a "
                                                                                       "ready-made model)"]), ""]
    if tab:
        lines.append("## Measured against the list")
        for p in tab.get("presence") or []:
            lines.append(f"- F{p['feature']} {p['name']}: " + (("built by " + ", ".join(p["rows"]))
                                                               if p["built"] else "NOT BUILT")
                         + ("" if p.get("reads", True) or not p["built"] else f" (may not read: {p.get('why')})"))
        for s in tab.get("sizes") or []:
            got = f"{s['built']:.3f} m" if s["built"] is not None else "-"
            lines.append(f"- S{s['id']}: {got} against {s['min']:g} to {s['max']:g} m "
                         + ("(inside)" if s["credit"] == 1.0 else f"({s['off']})"))
        for c in tab.get("colours") or []:
            lines.append(f"- C{c['id']}: wears {c['built'] or '-'} against {c['hex']}"
                         + ("" if c["credit"] in (None, 1.0) else f" (off by {c['distance']})"))
        lines.append("")
    gates = (checks or {}).get("gates") or {}
    failed = {g: v for g, v in gates.items() if not v.get("pass", True)}
    lines += ["## Checks", *(f"- FAILED {g}: {v.get('detail')}" for g, v in failed.items()),
              f"- {len(gates) - len(failed)} of {len(gates)} checks passed",
              *(f"- warning: {w}" for w in (checks or {}).get("warnings") or []), ""]
    lines += ["## Judged criteria and their anchors", *review.anchor_lines(kind_name), ""]
    if k.get("areas"):
        lines += [f"Also score every area of the car in `areas`: {', '.join(k['areas'])}.", ""]
    lines += ["## Pictures", f"`view_renders` shows {str(k.get('pictures') or '').strip()}", ""]
    path = path_registry.get(spec.get("sheet_path"))
    if path:
        lines += [f"## What the {path.noun} sheet takes (a change must be something one of these fields makes)",
                  _json(path.schema()), ""]
    lines.append("Mark every feature, score the judged criteria, then call submit_review.")
    return lines


async def _one_review(rnd, i, lines, sheets, task, refs):
    """One critic's review: (review, None), or (None, the last error) when it gave none."""
    sink = {}
    waits = list(RETRY_S)
    prompt = list(lines)
    error = None
    for _ in range(4):
        tools = at.critic_tools(rnd, sheets, task, sink) + refs
        res = await runner.run_agent("critic", "\n".join(prompt), tools, project=rnd.project, version=rnd.number,
                                     doing=f"reviewing v{rnd.number} ({i} of {review.REVIEWERS})", step=True,
                                     caps=_caps("critic"))
        if sink.get("review"):
            return sink["review"], None
        error = getattr(res, "error", None)
        if error and runner.account_limit(error):
            return None, error  # out of usage: trying again before the reset fails the same way
        if error and not getattr(res, "turns", None):
            # the run stopped before the critic said anything (Claude Code crashed): wait, then ask again
            if not waits:
                return None, error
            await asyncio.sleep(waits.pop(0))
            continue
        prompt.append("\nYou must look with view_renders and then call submit_review.")
    return None, error


def not_reviewed(error=None):
    why = runner.account_limit(error) if error else None
    return {"scores": {}, "changes": [], "score": None, "reviewed": False,
            "summary": "The critic could not review this version" + (f" ({why})" if why else "") + "."}


async def review_version(rnd, outcome, last_review=None, text=None):
    """The one review of a finished version: its acceptance list (written now when the project has
    none), what it built, the measured tables, a close-up per listed feature, three independent
    reviews, and their one verdict. Returns the review.json dict (not_reviewed() when no critic
    answered)."""
    kind_name = review.kind_of(rnd.spec, rnd.plan)
    folder = Path(rnd.dir)
    saved = saved_features(folder) or {}
    listing = acc.load(folder) or saved_acceptance(rnd.project)
    if listing is None:
        listing = await ensure_acceptance(rnd.project, text or (rnd.spec or {}).get("request")
                                          or (rnd.spec or {}).get("object"), (rnd.spec or {}).get("research"),
                                          kind_name)
    measure = _read(folder, "measure.json") or (outcome or {}).get("measure") or {}
    rows = saved.get("rows") or version_rows(folder, rnd.plan, rnd.spec, measure)
    mapping = saved.get("mapping")
    if mapping is None or len(mapping) != len(listing["features"]):
        mapping = await map_acceptance(rnd.project, listing, rows, (rnd.spec or {}).get("object") or "the model")
    tab = acc.table(listing, mapping, rows, whole_size(measure, rnd.spec), surface_colours(folder))
    if not rows:  # a ready-made model: nothing known about its pieces, the eye decides every feature
        tab["presence"] = []
    save_features(folder, rows, mapping, tab, listing)
    sheets = dict((outcome or {}).get("sheets") or {})
    boxes = feature_boxes(listing, mapping, rows)
    if boxes and not sheets.get("features") and (folder / "model.blend").is_file():
        shots = await blender.run_job_async(render.feature_steps(folder / "renders", boxes,
                                                                 studio=families.studio(families.of(rnd.spec))),
                                            open_blend=folder / "model.blend")
        paths = ((shots.outputs or {}).get("renders") or {}).get("features") or [] if shots.ok else []
        if paths:
            sheets["features"] = render.feature_sheet(paths, folder / "renders", boxes)
    checks = (outcome or {}).get("checks") or _read(folder, "checks.json") or {}
    lines = task_lines(rnd, kind_name, listing, rows, tab, checks)
    task = {"kind": kind_name, "listing": listing, "presence": tab.get("presence") or None}
    refs = at.reference_tools(rnd.project)
    got = await asyncio.gather(*(_one_review(rnd, i, lines, sheets, task, refs)
                                 for i in range(1, review.REVIEWERS + 1)))
    reviews = [r for r, _ in got if r]
    if not reviews:
        return not_reviewed(next((e for _, e in got if e), None))
    pass_score = float(config.get("loop", "pass_score", 80))
    one = review.combine(reviews, kind_name, listing, tab, checks, pass_score)
    out = review.review_json(one, reviews, listing, tab, mapping, kind_name, acc.measured_score(tab))
    out["reviewed"] = True
    out["reviewers"] = len(reviews)
    if last_review and last_review.get("acceptance"):
        out["landed"] = review.landed(last_review, out)
    return out
