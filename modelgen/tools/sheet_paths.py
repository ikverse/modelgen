"""What every sheet path's build shares (OBJECTS_PLAN.md, Stage 0): the version's files written from
a cleaned sheet, the custom parts the team builds placed into it, the one Blender run's steps, the
report a path's assembly leaves, and the words a version's review gives the designer.

The order of a build is in pipeline._run_sheet: designer, clean, these files, one Blender run, the
path's checks, renders and game files, the critic, and further rounds from the critic's changes.
Nothing here runs an agent or Blender.
"""

import json
import re
from pathlib import Path

from .. import paths
from . import blender

REPORT_FILE = "path_report.json"   # what a path's assembly measured for its checks, beside the assembly
PATH_ASSEMBLY = "path_assembly.py"  # the path's own assembly, when custom parts are placed after it
build = paths.build                 # the call one path makes for another's model (a scene's buildings)

NAME = re.compile(r"^[a-z][a-z0-9_]{0,39}$")


def spec_of(path, sheet, request=None):
    """The version's spec: what it is, its family, and its size when the path gives one."""
    what = path.describe(sheet)
    spec = {"object": what, "category": path.name, "family": path.family, "use": "game", "request": request,
            "summary": what, "sheet_path": path.name}
    size = path.size(sheet) if path.size else None
    if size:
        w, d, h = (round(float(v), 4) for v in size)
        spec["dimensions"] = {"width": w, "depth": d, "height": h}
    return spec


def clean_custom(raw):
    """The designer's custom parts (pieces the path's code does not make: a gable ornament, a
    figurehead), each {name, description, size [w, d, h] m, at [x, y, z] m, rotation_deg}. Raises
    paths.SheetError naming the part."""
    out, seen = [], set()
    for i, c in enumerate(raw or []):
        if not isinstance(c, dict):
            raise paths.SheetError(f"custom part {i + 1} must be an object")
        name = str(c.get("name") or "").strip().lower().replace(" ", "_")
        if not NAME.match(name) or name in seen:
            raise paths.SheetError(f"custom part {i + 1}: give a short unique name in lowercase letters, digits and _")
        seen.add(name)
        about = " ".join(str(c.get("description") or "").split())
        if not about:
            raise paths.SheetError(f"custom part {name}: say what it is in `description`")
        try:
            size = [float(v) for v in c.get("size") or []]
            at = [float(v) for v in c.get("at") or [0, 0, 0]]
            turn = float(c.get("rotation_deg") or 0)
        except (TypeError, ValueError):
            raise paths.SheetError(f"custom part {name}: size, at and rotation_deg are numbers (metres, degrees)")
        if len(size) != 3 or not all(0.005 <= v <= 200 for v in size):
            raise paths.SheetError(f"custom part {name}: size is [width, depth, height] in metres, 0.005 to 200")
        if len(at) != 3:
            raise paths.SheetError(f"custom part {name}: at is [x, y, z] in metres, where its base centre sits")
        out.append({"name": name, "description": about, "size": size, "at": at, "rotation_deg": turn})
    if len(out) > 4:
        raise paths.SheetError("at most 4 custom parts: the path's code makes the rest")
    return out


def custom_entries(custom, budget):
    """Plan entries for the custom parts, as the team's builders read them."""
    share = max(300, int(budget) // 12)
    return [{"name": c["name"], "description": c["description"] + " Build it with its base centre at the origin; "
             "ModelGen places it on the model.",
             "dimensions": {"width": c["size"][0], "depth": c["size"][1], "height": c["size"][2]},
             "triangles": share, "custom": True} for c in custom]


WRAPPER = '''"""The {noun} path's assembly, then the custom parts the team built, each placed where the sheet says."""
import importlib.util
import math
import os

PLACES = {places}

_spec = importlib.util.spec_from_file_location("mg_path_assembly", os.path.join(os.path.dirname(__file__),
                                                                                 "{own}"))
_own = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_own)


def assemble(parts):
    _own.assemble({{k: v for k, v in parts.items() if k not in PLACES}})
    for name, p in PLACES.items():
        obj = parts.get(name)
        if obj is None:
            continue
        obj.location = p["at"]
        obj.rotation_euler = (0.0, 0.0, math.radians(p["rotation_deg"]))
'''


def version_code(path, sheet, custom_built=()):
    """{relative path: code} for the version's folder: the path's own scripts and, when custom parts
    were built, an assembly that runs the path's and then places them."""
    code = dict(path.scripts(sheet, "full"))
    if custom_built:
        places = {c["name"]: {"at": c["at"], "rotation_deg": c["rotation_deg"]} for c in custom_built}
        code[PATH_ASSEMBLY] = code.pop("assembly.py", "def assemble(parts):\n    pass\n")
        code["assembly.py"] = WRAPPER.format(noun=path.noun, places=json.dumps(places, indent=1), own=PATH_ASSEMBLY)
    return code


def part_names(code):
    return [Path(rel).stem for rel in sorted(code) if rel.startswith("parts/") and rel.endswith(".py")]


def steps(folder, names, basename):
    """The one Blender run: every part, the assembly, the materials, then save, measure, export."""
    folder = Path(folder)
    out = [blender.part_step(n, folder / "parts" / f"{n}.py") for n in names]
    out += [blender.assembly_step(folder / "assembly.py"), blender.materials_step(folder / "materials.py"),
            {"kind": "save", "path": str(folder / "model.blend"), "label": "save the .blend"}, blender.measure_step(),
            {"kind": "export", "dir": str(folder / "exports"), "basename": basename, "label": "export"}]
    return out


def read_report(folder):
    """What the path's assembly measured (path_report.json), or {}."""
    f = Path(folder) / REPORT_FILE
    try:
        return json.loads(f.read_text(encoding="utf-8")) if f.is_file() else {}
    except ValueError:
        return {}


def changes_text(review, noun):
    """The critic's changes on a version as the words the designer acts on; "" when there are none."""
    lines = []
    for c in (review or {}).get("changes") or []:
        text = " ".join(str(c.get(k) or "").strip() for k in ("parameter", "change")).strip()
        if text:
            about = str(c.get("target") or "").strip()
            lines.append(f"- {about}: {text}" if about else f"- {text}")
    return (f"The critic reviewed the {noun} and asks for these changes:\n" + "\n".join(lines)) if lines else ""


def summary(path, sheet, found, missing=(), notes=""):
    what = path.describe(sheet)
    failing = [k for k, g in (found.get("gates") or {}).items() if not g.get("pass")]
    return (f"{what[0].upper()}{what[1:]}, built from its sheet by the {path.noun} path: "
            f"{found.get('triangles')} triangles in the game file"
            + (". Every check passed." if not failing else f". Checks that failed: {', '.join(failing)}.")
            + (f" Not built (left out): {', '.join(missing)}." if missing else "")
            + (f" {notes}" if notes else ""))
