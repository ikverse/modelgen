"""The one critic's calibration set: saved real-job versions reviewed again, and the rules the
critic must hold before it is trusted (OBJECTS_PLAN.md, "One critic").

    .venv\\Scripts\\python.exe -m modelgen.calibrate --source "C:\\...\\ModelGen\\projects"
    .venv\\Scripts\\python.exe -m modelgen.calibrate --source ... --only sofa-real1-v1,sofa-real1-v2

Each case of tests\\calibration\\cases.json copies a saved version (its renders, measurements, checks,
plan and model) into a working folder of its own (data\\calibration\\work, never the real projects),
gives it the object's fixed acceptance list (tests\\calibration\\lists.json) and what that version
built, feature by feature, then runs the one critic on it exactly as a build does: a close-up of each
listed feature, three independent reviews, their median and the verdict. The rules (the same version
twice within two points, identical models alike, the broken excavator low, the right order, no
"missing" for what was built) are checked and the whole table is written to
data\\calibration\\<date>.json. The pass mark is proposed from the scores.
"""

import argparse
import asyncio
import json
import os
import shutil
import statistics
from datetime import datetime
from pathlib import Path

from . import config

CAL_DIR = config.ROOT / "tests" / "calibration"
KEEP = ("measure.json", "checks.json", "spec.json", "plan.json", "sheet.json", "materials.py", "model.blend",
        "path_report.json")


def load():
    lists = json.loads((CAL_DIR / "lists.json").read_text(encoding="utf-8"))
    cases = json.loads((CAL_DIR / "cases.json").read_text(encoding="utf-8"))
    return lists, cases


def slot_colours(materials_py):
    """{slot: #RRGGBB} from a version's materials.py (its PAINT table)."""
    from .tools import inventory
    text = Path(materials_py).read_text(encoding="utf-8") if Path(materials_py).is_file() else ""
    start = text.find("json.loads(r'''")
    if start < 0:
        return {}
    body = text[start + len("json.loads(r'''"):text.index("''')", start)]
    try:
        paint = json.loads(body)
    except ValueError:
        return {}
    return {k: inventory.hexa(v.get("color")) for k, v in paint.items()
            if isinstance(v, dict) and inventory.hexa(v.get("color"))}


def case_rows(obj, case, listing, measure, colours):
    """What the case's version built, one row per listed feature it built: its box the union of the
    saved parts that make it, the colour of its surface, readable or not as checked."""
    from .tools import inventory
    boxes = {}
    for p in (measure or {}).get("parts") or []:
        if p.get("min") and p.get("max"):
            old = boxes.get(p["part"])
            boxes[p["part"]] = ((p["min"], p["max"]) if old is None else
                                ([min(a, b) for a, b in zip(old[0], p["min"])], [max(a, b) for a, b in zip(old[1], p["max"])]))
    rows, mapping, checked = [], [], {}
    for f, info in zip(listing["features"], obj["features"]):
        built = info.get("built", True) and f["id"] not in case.get("not_built", [])
        if not built:
            mapping.append({"feature": f["id"], "how": "cannot", "makes": [], "note": "not built by this version"})
            continue
        have = [boxes[p] for p in info["parts"] if p in boxes]
        row = {"name": f["name"], "part": info["parts"][0], "surface": info.get("slot"), "pieces": 1, "named": True}
        if have:
            row["lo"] = [min(b[0][i] for b in have) for i in range(3)]
            row["hi"] = [max(b[1][i] for b in have) for i in range(3)]
            row["size"] = [round(row["hi"][i] - row["lo"][i], 4) for i in range(3)]
        if colours.get(info.get("slot")):
            row["colour"] = colours[info["slot"]]
        rows.append(row)
        checked[f["name"]] = info
        mapping.append({"feature": f["id"], "how": "built", "makes": [f["name"]], "note": ""})
    for f in listing["features"][len(obj["features"]):]:  # the requested pose: judged by eye, built by no row
        mapping.append({"feature": f["id"], "how": "built", "makes": [], "note": "judged by eye"})
    rows = inventory.finish(rows)
    for r in rows:  # readable as checked on the version's own pieces, not from the coarse parts' boxes
        info = checked[r["name"]]
        r["reads"] = info.get("reads", True)
        r.pop("why", None)
        if not r["reads"]:
            r["why"] = info.get("why") or "too small or faint to read"
    return rows, mapping


async def review_case(case, lists, objects, source):
    from . import db, judge, pipeline
    from .tools import acceptance as acc
    from .tools import checks as checks_tool
    from .tools.files import ProjectFiles
    listing = acc.clean(lists[case["object"]])
    src = Path(source) / case["folder"]
    proj = db.create_project(f"cal {case['id']}", listing["object"])
    name = proj["name"]
    folder = pipeline.version_dir(name, 1)
    folder.mkdir(parents=True, exist_ok=True)
    for f in KEEP:
        if (src / f).is_file():
            shutil.copy2(src / f, folder / f)
    shutil.copytree(src / "renders", folder / "renders", dirs_exist_ok=True)
    for stale in (folder / "renders").glob("feature_*.png"):
        stale.unlink()
    measure = json.loads((folder / "measure.json").read_text(encoding="utf-8"))
    found = json.loads((folder / "checks.json").read_text(encoding="utf-8"))
    plan = json.loads((folder / "plan.json").read_text(encoding="utf-8"))
    spec = json.loads((folder / "spec.json").read_text(encoding="utf-8"))
    spec["request"] = spec.get("request") or listing["object"]
    fits = checks_tool.custom_parts_gate([c["name"] for c in plan.get("custom") or []], measure)
    if fits:  # the gate a version with loose add-on parts fails today
        found["gates"]["custom_parts_fit"] = fits
        found["passed"] = all(g["pass"] for g in found["gates"].values())
    rows, mapping = case_rows(objects[case["object"]], case, listing, measure, slot_colours(folder / "materials.py"))
    tab = acc.table(listing, mapping, rows, judge.whole_size(measure, spec), {})
    judge.save_features(folder, rows, mapping, tab, listing)
    acc.save(judge.project_dir(name), listing)
    db.add_version(name, 1, note=f"calibration: {case['folder']}")
    db.update_version(name, 1, status="done", checks=found)
    rnd = pipeline.Round(project=name, number=1, dir=folder, files=ProjectFiles(folder), spec=spec, plan=plan)
    outcome = {"ok": True, "checks": found, "sheets": pipeline._saved_sheets(folder / "renders"), "measure": measure}
    review = await judge.review_version(rnd, outcome)
    (folder / "review.json").write_text(json.dumps(review, indent=1, default=str), encoding="utf-8")
    return {"id": case["id"], "score": review.get("score"), "scores": review.get("scores"),
            "spread": review.get("spread"), "passed": (review.get("verdict") or {}).get("passed"),
            "why": (review.get("verdict") or {}).get("why"), "marks": (review.get("acceptance") or {}).get("marks"),
            "measured": review.get("measured_score"), "kit_gaps": (review.get("verdict") or {}).get("kit_gaps"),
            "changes": [c.get("change") for c in (review.get("verdict") or {}).get("sheet_changes") or []],
            "corrected": review.get("corrected"), "reviewers": review.get("reviewers"), "folder": str(folder)}


def check_rules(rules, results):
    by = {r["id"]: r for r in results}
    out = []
    for rule in rules:
        a, b = by.get(rule["a"]), by.get(rule.get("b"))
        if a is None or (rule.get("b") and b is None) or a.get("score") is None or (b is not None and b.get("score") is None):
            out.append({**rule, "held": None, "note": "not reviewed in this run"})
            continue
        k = rule["kind"]
        if k == "within":
            held, note = abs(a["score"] - b["score"]) <= rule["points"], f"{a['score']} vs {b['score']}"
        elif k == "at_most":
            held, note = a["score"] <= rule["score"], f"{a['score']}"
        elif k == "fails":
            held, note = not a["passed"], f"passed={a['passed']}"
        elif k == "below":
            held, note = a["score"] <= b["score"] - rule["points"], f"{a['score']} vs {b['score']}"
        elif k == "above":
            held, note = a["score"] > b["score"], f"{a['score']} vs {b['score']}"
        elif k in ("mark_not", "mark_is"):
            mark = (a.get("marks") or {}).get(str(rule["feature"])) or (a.get("marks") or {}).get(rule["feature"])
            held = (mark != rule["mark"]) if k == "mark_not" else (mark == rule["mark"])
            note = f"F{rule['feature']} marked {mark}"
        else:
            held, note = None, "unknown rule"
        out.append({**rule, "held": held, "note": note})
    return out


def propose_pass_mark(results):
    """A pass mark from the calibration scores: above every version the audit judged not good enough
    (all of them but the phone) and at or under the best one, rounded to whole points."""
    scores = {r["id"]: r["score"] for r in results if r.get("score") is not None}
    not_good = [s for i, s in scores.items() if not i.startswith("phone")]
    best_bad = max(not_good) if not_good else None
    phone = scores.get("phone-v1")
    return {"highest_not_good_enough": best_bad, "phone": phone,
            "proposed": round(max(best_bad + 2, 75)) if best_bad is not None else None}


def one_blender_at_a_time(blender_module):
    """Wrap the Blender job runner so that however many cases are reviewed at once, only one Blender
    job runs at a time (this PC: 15 GB of memory, an 8 GB graphics card). Returns the lock."""
    lock = asyncio.Lock()
    run = blender_module.run_job_async

    async def serial(*args, **kwargs):
        async with lock:
            return await run(*args, **kwargs)

    blender_module.run_job_async = serial
    return lock


async def main(source, only=None, label="calibration", parallel=1):
    from .tools import blender
    lists, cases = load()
    chosen = [c for c in cases["cases"] if not only or c["id"] in only]
    one_blender_at_a_time(blender)
    gate = asyncio.Semaphore(max(1, int(parallel)))  # cases at once: their critics work side by side

    async def one(case):
        async with gate:
            print(f"reviewing {case['id']} ...", flush=True)
            try:
                r = await review_case(case, lists, cases["objects"], source)
            except Exception as exc:
                r = {"id": case["id"], "score": None, "error": f"{type(exc).__name__}: {exc}"}
            print(f"  {r['id']}: {r.get('score')} " + (f"(spread {r.get('spread')}) passed={r.get('passed')}"
                                                     if r.get("score") is not None else r.get("error", "")), flush=True)
            return r

    results = list(await asyncio.gather(*(one(c) for c in chosen)))
    rules = check_rules(cases["rules"], results)
    report = {"label": label, "date": datetime.now().isoformat(timespec="seconds"), "results": results,
              "rules": rules, "pass_mark": propose_pass_mark(results),
              "held": sum(1 for r in rules if r["held"]), "broken": sum(1 for r in rules if r["held"] is False)}
    out = config.ROOT / "data" / "calibration" / f"{datetime.now():%Y-%m-%d-%H%M}-{label}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=1, default=str), encoding="utf-8")
    print("\nrules:")
    for r in rules:
        print(f"  {'HELD ' if r['held'] else 'BROKEN' if r['held'] is False else 'n/a  '} {r['kind']} {r['a']}"
              + (f" / {r.get('b')}" if r.get("b") else "") + f": {r['note']} ({r['why']})")
    print(f"\nproposed pass mark: {report['pass_mark']}\nreport: {out}")
    return report


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Review the calibration set with the one critic and check its rules.")
    ap.add_argument("--source", default=str(config.ROOT / "projects"), help="the folder the saved bench projects are in")
    ap.add_argument("--only", default="", help="comma-separated case ids (default: all)")
    ap.add_argument("--label", default="calibration")
    ap.add_argument("--parallel", type=int, default=1, help="cases reviewed at once (Blender stays one job at a time)")
    a = ap.parse_args()
    os.environ["MODELGEN_WORKDIR"] = str(config.ROOT / "data" / "calibration" / "work")
    asyncio.run(main(a.source, {s.strip() for s in a.only.split(",") if s.strip()} or None, a.label, a.parallel))
