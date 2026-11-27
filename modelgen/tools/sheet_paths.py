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
PATH_MATERIALS = "path_materials.py"  # the path's own materials, when custom parts are painted after them
GAPS_FILE = "sheet_gaps.jsonl"      # in the data folder: what a sheet could not change, one line each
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
    figurehead), each {name, description, size [w, d, h] m, at [x, y, z] m, rotation_deg (one number
    about the vertical, or [x, y, z]), surface (the path surface whose material it takes), replaces
    (the path part it stands in for)}. Raises paths.SheetError naming the part."""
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
            turn = c.get("rotation_deg") or 0
            turn = [float(v) for v in turn] if isinstance(turn, (list, tuple)) else float(turn)
        except (TypeError, ValueError):
            raise paths.SheetError(f"custom part {name}: size, at and rotation_deg are numbers (metres, degrees)")
        if len(size) != 3 or not all(0.005 <= v <= 200 for v in size):
            raise paths.SheetError(f"custom part {name}: size is [width, depth, height] in metres, 0.005 to 200")
        if len(at) != 3:
            raise paths.SheetError(f"custom part {name}: at is [x, y, z] in metres, where its base centre sits")
        if isinstance(turn, list) and len(turn) != 3:
            raise paths.SheetError(f"custom part {name}: rotation_deg is one number (about the vertical) or "
                                   "[x, y, z] in degrees")
        row = {"name": name, "description": about, "size": size, "at": at, "rotation_deg": turn}
        for key in ("surface", "replaces"):  # the path surface whose material it takes; the path part it stands in for
            word = str(c.get(key) or "").strip().lower().replace(" ", "_")
            if word:
                row[key] = word
        out.append(row)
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


WRAPPER = '''"""The {noun} path's assembly, then the custom parts the team built, each placed where the sheet says.
A custom part that replaces one of the path's parts takes its place: that part is removed."""
import importlib.util
import math
import os

import bpy

PLACES = {places}

_spec = importlib.util.spec_from_file_location("mg_path_assembly", os.path.join(os.path.dirname(__file__),
                                                                                 "{own}"))
_own = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_own)


def assemble(parts):
    _own.assemble({{k: v for k, v in parts.items() if k not in PLACES}})
    gone = {{p["replaces"] for p in PLACES.values() if p.get("replaces")}} - set(PLACES)
    for obj in [o for o in bpy.data.objects if o.get("mg_part") in gone]:
        bpy.data.objects.remove(obj, do_unlink=True)
    for name, p in PLACES.items():
        obj = parts.get(name)
        if obj is None:
            continue
        turn = p["rotation_deg"]
        turn = turn if isinstance(turn, list) else [0.0, 0.0, turn]
        obj.location = p["at"]
        obj.rotation_euler = tuple(math.radians(v) for v in turn)
'''

PAINTER = '''"""The {noun} path's materials, then each custom part given the material of the path surface it
names; a part that came with its own colours (a forms piece) keeps them when the model has no such
surface, and a bare one takes the material most of the model wears, so no part is ever left bare."""
import importlib.util
import os

SURFACES = {surfaces}

_spec = importlib.util.spec_from_file_location("mg_path_materials", os.path.join(os.path.dirname(__file__),
                                                                                  "{own}"))
_own = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_own)


def _named(surface, worn):
    for mat in worn:
        if mat.name == surface or mat.get("mg_slot") == surface:
            return mat
    for mat in worn:
        if mat.name.split(".")[0] == surface:
            return mat
    return None


def apply(parts):
    _own.apply({{k: v for k, v in parts.items() if k not in SURFACES}})
    worn = {{}}  # material: faces wearing it, over the path's own parts
    for name, objs in parts.items():
        if name in SURFACES:
            continue
        for obj in objs:
            mats = getattr(obj.data, "materials", None)
            if not mats:
                continue
            for poly in obj.data.polygons:
                mat = mats[poly.material_index] if poly.material_index < len(mats) else None
                if mat is not None:
                    worn[mat] = worn.get(mat, 0) + 1
    if not worn:
        return
    usual = max(worn, key=worn.get)
    for name, surface in SURFACES.items():
        mat = _named(surface, worn) if surface else None
        for obj in parts.get(name) or []:
            if getattr(obj.data, "materials", None) is None:
                continue
            own = [m for m in obj.data.materials if m is not None and not m.name.startswith("slot_")]
            if mat is None and own:
                continue  # a piece that came with its own colours (a forms piece) keeps them
            obj.data.materials.clear()
            obj.data.materials.append(mat or usual)
'''


def version_code(path, sheet, custom_built=()):
    """{relative path: code} for the version's folder: the path's own scripts and, when custom parts
    were built, an assembly that runs the path's and then places them, and materials that run the
    path's and then paint them."""
    code = dict(path.scripts(sheet, "full"))
    if custom_built:
        places = {c["name"]: {"at": c["at"], "rotation_deg": c["rotation_deg"],
                              **({"replaces": c["replaces"]} if c.get("replaces") else {})} for c in custom_built}
        code[PATH_ASSEMBLY] = code.pop("assembly.py", "def assemble(parts):\n    pass\n")
        code["assembly.py"] = WRAPPER.format(noun=path.noun, places=json.dumps(places, indent=1), own=PATH_ASSEMBLY)
        surfaces = {c["name"]: c.get("surface") or "" for c in custom_built}
        code[PATH_MATERIALS] = code.pop("materials.py", "def apply(parts):\n    pass\n")
        code["materials.py"] = PAINTER.format(noun=path.noun, surfaces=json.dumps(surfaces, indent=1),
                                              own=PATH_MATERIALS)
    return code


def part_names(code):
    return [Path(rel).stem for rel in sorted(code) if rel.startswith("parts/") and rel.endswith(".py")]


def steps(folder, names, basename):
    """The one Blender run: every part, the assembly, the materials, then save, measure, export."""
    folder = Path(folder)
    out = [blender.part_step(n, folder / "parts" / f"{n}.py") for n in names]
    out += [blender.assembly_step(folder / "assembly.py"), blender.materials_step(folder / "materials.py"),
            {"kind": "save", "path": str(folder / "model.blend"), "label": "save the .blend"}, blender.measure_step(),
            blender.material_report_step(),
            {"kind": "export", "dir": str(folder / "exports"), "basename": basename, "label": "export"}]
    return out


def read_report(folder):
    """What the path's assembly measured (path_report.json), or {}."""
    f = Path(folder) / REPORT_FILE
    try:
        return json.loads(f.read_text(encoding="utf-8")) if f.is_file() else {}
    except ValueError:
        return {}


def changes(review):
    """The critic's changes on a version, each as one line of words; [] when there are none."""
    lines = []
    for c in (review or {}).get("changes") or []:
        text = " ".join(str(c.get(k) or "").strip() for k in ("parameter", "change")).strip()
        if text:
            about = str(c.get("target") or "").strip()
            lines.append(f"{about}: {text}" if about else text)
    return lines


def changes_text(review, noun):
    """The critic's changes on a version as the words the designer acts on, numbered so the
    designer can answer each; "" when there are none."""
    lines = changes(review)
    return (f"The critic reviewed the {noun} and asks for these changes:\n"
            + "\n".join(f"{i}. {line}" for i, line in enumerate(lines, 1))) if lines else ""


def part_boxes(measure):
    """Where each built part is, for a designer placing or replacing one: a line per part with its
    box's centre and size in metres. "" when nothing was measured."""
    boxes = {}
    for p in (measure or {}).get("parts") or []:
        lo, hi = p.get("min"), p.get("max")
        if not (p.get("part") and lo and hi):
            continue
        old = boxes.get(p["part"])
        boxes[p["part"]] = ([min(a, b) for a, b in zip(old[0], lo)], [max(a, b) for a, b in zip(old[1], hi)]) \
            if old else (list(lo), list(hi))
    lines = []
    for name in sorted(boxes):
        lo, hi = boxes[name]
        centre = [round((a + b) / 2, 3) for a, b in zip(lo, hi)]
        size = [round(b - a, 3) for a, b in zip(lo, hi)]
        lines.append(f"- {name}: centre {centre}, size {size}, base at z {round(lo[2], 3)}")
    return "\n".join(lines)


HOWS = ("field", "custom_part", "cannot")


def clean_answers(raw, count):
    """The designer's answer to each numbered change: [{change, how, note}], how one of HOWS. Answers
    to numbers that are not in the list are dropped; a wrong `how` raises paths.SheetError."""
    out, seen = [], set()
    for a in raw or []:
        if not isinstance(a, dict):
            continue
        try:
            number = int(a.get("change"))
        except (TypeError, ValueError):
            continue
        how = str(a.get("how") or "").strip().lower().replace(" ", "_")
        if how not in HOWS:
            raise paths.SheetError(f"answers: change {number} needs `how`, one of {', '.join(HOWS)}")
        if 1 <= number <= count and number not in seen:
            seen.add(number)
            out.append({"change": number, "how": how, "note": " ".join(str(a.get("note") or "").split())})
    return sorted(out, key=lambda a: a["change"])


def can_help(answers, count):
    """Whether another round is worth building: with every change answered, at least half must be
    made by a field or a custom part. A designer that did not answer them all is given the round."""
    if not count or len(answers or []) < count:
        return True
    return 2 * sum(1 for a in answers if a["how"] != "cannot") >= count


def log_gaps(folder, path, project, version, rows):
    """Append what a path's kit could not make to the data folder's sheet_gaps.jsonl: one line per
    row {"source": "acceptance" | "designer" | "critic", "text", "feature"?}, with the path as the
    kind. A gap already logged for the same project and the same words is not logged again, so
    the file counts gaps, not versions. Never raises."""
    rows = [r for r in rows or [] if str(r.get("text") or "").strip()]
    if not rows:
        return 0
    try:
        folder = Path(folder)
        folder.mkdir(parents=True, exist_ok=True)
        file = folder / GAPS_FILE
        seen = set()
        if file.is_file():
            for line in file.read_text(encoding="utf-8").splitlines():
                try:
                    old = json.loads(line)
                except ValueError:
                    continue
                seen.add((old.get("project"), " ".join(str(old.get("text") or "").split()).lower()))
        written = 0
        with file.open("a", encoding="utf-8") as f:
            for r in rows:
                text = " ".join(str(r["text"]).split())
                if (project, text.lower()) in seen:
                    continue
                seen.add((project, text.lower()))
                row = {"path": path, "kind": r.get("kind") or path, "project": project, "version": version,
                       "source": r.get("source"), "text": text}
                if r.get("feature"):
                    row["feature"] = r["feature"]
                f.write(json.dumps(row, ensure_ascii=False) + "\n")
                written += 1
    except OSError:
        return 0
    return written


def summary(path, sheet, found, missing=(), notes=""):
    what = path.describe(sheet)
    failing = [k for k, g in (found.get("gates") or {}).items() if not g.get("pass")]
    return (f"{what[0].upper()}{what[1:]}, built from its sheet by the {path.noun} path: "
            f"{found.get('triangles')} triangles in the game file"
            + (". Every check passed." if not failing else f". Checks that failed: {', '.join(failing)}.")
            + (f" Not built (left out): {', '.join(missing)}." if missing else "")
            + (f" {notes}" if notes else ""))
