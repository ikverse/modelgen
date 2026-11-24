"""Sample renders of a sheet path or a kit, with no agent and no Claude cost (OBJECTS_PLAN.md, Stage 0).

A path's fixed hardest-case sheets (tests\\fixtures\\sheets\\<path>_*.json) are cleaned, written to
scripts by the path's own code, built in Blender, checked with the path's checks and rendered from
three sides at preview size; one contact sheet shows them all, each labelled with what failed. This
is where a path's code is judged and fixed before any real job runs.

    .venv\\Scripts\\python.exe -m modelgen.tools.kit_samples --path building
    .venv\\Scripts\\python.exe -m modelgen.tools.kit_samples --path building --sheet my_house.json
    .venv\\Scripts\\python.exe -m modelgen.tools.kit_samples --kit scene      (tests\\fixtures\\kit_scene.py)

The sheet is written to samples_<name>.jpg in ModelGen's folder (ignored by git) unless --out says
otherwise; the scripts, measurements and checks of each sample are kept in data\\samples\\<name>.
"""

import argparse
import ast
import json
import shutil
import sys
from pathlib import Path

from .. import config
from .. import paths as path_registry
from . import blender, checks, render, sheet_paths

ROOT = config.PACKAGE.parent
SHEETS = ROOT / "tests" / "fixtures" / "sheets"
VIEWS = ["three_quarter", "back_three_quarter", "front"]


def work_dir(name):
    return config.data_dir() / "samples" / name


def sheet_files(path):
    return sorted(SHEETS.glob(f"{path.name}_*.json"))


def run_sheet(path, raw, folder, label=None):
    """Build one sheet of a path in Blender, check it and render it. Returns {"label", "ok",
    "failing", "warnings", "checks", "images", "error"}."""
    folder = Path(folder)
    shutil.rmtree(folder, ignore_errors=True)
    (folder / "parts").mkdir(parents=True, exist_ok=True)
    label = label or folder.name
    try:
        sheet, assumed = path.clean(raw)
        code = sheet_paths.version_code(path, sheet)
    except Exception as exc:
        return {"label": label, "ok": False, "error": f"{type(exc).__name__}: {exc}", "images": [], "failing": []}
    for rel, text in code.items():
        f = folder / rel
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(text, encoding="utf-8")
    steps = sheet_paths.steps(folder, sheet_paths.part_names(code), label)
    steps = [s for s in steps if s["kind"] != "export"]  # a sample needs no exports
    steps.append(render.preview_step(folder / "renders", views=VIEWS, prefix="sample"))
    result = blender.run_job(steps)
    if not result.ok:
        info = result.summary()
        return {"label": label, "ok": False, "images": [], "failing": [],
                "error": (info.get("traceback") or info.get("error") or "Blender failed")[-2000:]}
    spec = sheet_paths.spec_of(path, sheet)
    found = checks.path_checks(path, sheet, result.outputs.get("measure") or {}, sheet_paths.read_report(folder), spec)
    (folder / "checks.json").write_text(json.dumps({"assumed": assumed, **found}, indent=1, default=str),
                                        encoding="utf-8")
    images = (result.outputs.get("renders") or {}).get("sample") or []
    failing = [k for k, g in found["gates"].items() if not g["pass"]]
    return {"label": label, "ok": not failing, "failing": failing, "warnings": found.get("warnings") or [],
            "checks": found, "images": images, "error": None}


def _kit_parts(file):
    tree = ast.parse(Path(file).read_text(encoding="utf-8"))
    return [n.name[len("build_"):] for n in tree.body if isinstance(n, ast.FunctionDef) and n.name.startswith("build_")]


def run_kit(name, folder):
    """Build a kit fixture (tests\\fixtures\\kit_<name>.py) and render it, as run_sheet does."""
    file = ROOT / "tests" / "fixtures" / f"kit_{name}.py"
    if not file.is_file():
        raise SystemExit(f"no kit fixture {file}")
    folder = Path(folder)
    shutil.rmtree(folder, ignore_errors=True)
    folder.mkdir(parents=True, exist_ok=True)
    steps = [blender.part_step(p, file, func=f"build_{p}") for p in _kit_parts(file)]
    steps += [blender.assembly_step(file), blender.materials_step(file), blender.measure_step(),
              render.preview_step(folder / "renders", views=VIEWS, prefix="sample")]
    result = blender.run_job(steps)
    if not result.ok:
        info = result.summary()
        return {"label": name, "ok": False, "images": [], "failing": [],
                "error": (info.get("traceback") or info.get("error") or "Blender failed")[-2000:]}
    found = checks.evaluate(result.outputs.get("measure") or {}, {})
    failing = [k for k, g in found["gates"].items() if not g["pass"]]
    return {"label": f"kit {name}", "ok": not failing, "failing": failing, "warnings": found.get("warnings") or [],
            "checks": found, "images": (result.outputs.get("renders") or {}).get("sample") or [], "error": None}


def contact(results, out):
    """One sheet: a row of three views per sample, the first labelled with its result."""
    paths, labels = [], []
    for r in results:
        shots = list(r["images"])[:len(VIEWS)]
        if not shots:
            continue
        verdict = "every check passed" if r["ok"] else "failed: " + ", ".join(r["failing"])
        paths += shots
        labels += [f"{r['label']}: {verdict}"] + [""] * (len(shots) - 1)
    return render.contact_sheet(paths, out, columns=len(VIEWS), tile=384, labels=labels)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    what = ap.add_mutually_exclusive_group(required=True)
    what.add_argument("--path", help="a sheet path's name (modelgen\\paths)")
    what.add_argument("--kit", help="a kit fixture's name (tests\\fixtures\\kit_<name>.py)")
    ap.add_argument("--sheet", action="append", help="a sheet file to build instead of the path's fixtures")
    ap.add_argument("--paths-dir", help="also load the path modules in this folder")
    ap.add_argument("--out", help="the contact sheet's file (default samples_<name>.jpg in ModelGen's folder)")
    args = ap.parse_args(argv)
    if not blender.available():
        raise SystemExit(f"Blender is not installed ({config.INSTALL_HINT})")
    for extra in path_registry.discover(args.paths_dir) if args.paths_dir else []:
        path_registry.register(extra)
    results = []
    if args.kit:
        name = f"kit_{args.kit}"
        results.append(run_kit(args.kit, work_dir(name)))
    else:
        path = path_registry.get(args.path)
        if path is None:
            raise SystemExit(f"no sheet path {args.path!r}; installed: {', '.join(p.name for p in path_registry.all_paths()) or 'none'}")
        name = path.name
        files = [Path(s) for s in args.sheet] if args.sheet else sheet_files(path)
        if not files:
            raise SystemExit(f"no sheets: give --sheet, or put {path.name}_<case>.json in {SHEETS}")
        for f in files:
            raw = json.loads(f.read_text(encoding="utf-8"))
            results.append(run_sheet(path, raw, work_dir(name) / f.stem, f.stem))
    out = Path(args.out) if args.out else ROOT / f"samples_{name}.jpg"
    sheet = contact(results, out)
    for r in results:
        line = "ok" if r["ok"] else ("error: " + r["error"].splitlines()[-1] if r.get("error") else
                                     "failed: " + ", ".join(r["failing"]))
        print(f"{r['label']}: {line}")
        for w in r.get("warnings") or []:
            print(f"    warning: {w}")
    print(f"sheet: {sheet or 'none (nothing rendered)'}")
    return 0 if all(r["ok"] for r in results) else 1


if __name__ == "__main__":
    sys.exit(main())
