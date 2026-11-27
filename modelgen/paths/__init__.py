"""Sheet paths: kinds of object that code builds whole from a sheet of numbers (OBJECTS_PLAN.md).

A designer agent fills the path's sheet (a small JSON of choices and numbers), the path's `clean`
corrects it against real ranges, and the path's `scripts` write the part, assembly and materials
files one Blender run builds. Nothing else about a path lives outside its own files: each path is
one module in this folder that defines `PATH = SheetPath(...)`, and every part of ModelGen that
needs to know about paths (families, the pipeline, the jobs API, the critic, the sample command)
asks this registry.

A path module must not use `modelgen.families` while it is being imported: families reads this
registry while it is itself being imported.
"""

import hashlib
import importlib
import importlib.util
import json
import pkgutil
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Optional

FOLDER = Path(__file__).resolve().parent
TARGETS = ("shape", "proportions", "details", "materials")  # what a critic's change to a sheet path is about


class SheetError(ValueError):
    """A sheet that cannot be built: the message names the field, for the designer to fix."""


@dataclass
class SheetPath:
    """One kind of object built from a sheet.

    name: the path's name ("building"); also its sheet's key in a /v1 job, its jobs `source` and the
        plan kind's `path`, unless sheet_key / source say otherwise.
    family: the object family its models belong to (families.py): their triangle limit, flat views,
        studio light and the team's rules for custom parts. `family_entry` adds to or creates it:
        {what, words, budget, views, studio, plan, build, materials, kit}. Its `words` are
        how a request in plain words finds the path (families.guess). Every path's models are judged by
        the one critic (tools/review.py): a path has no rubric or critic words of its own.
    clean(raw) -> (sheet, assumed): the sheet checked and filled in; raises SheetError naming the
        field. `assumed` lists what was filled in, in plain words.
    scripts(sheet, detail) -> {relative path: code}: "parts/<name>.py" (each with build()),
        "assembly.py" (assemble(parts)) and "materials.py" (apply(parts)). detail is "full" or
        "background" (a far, cheaper version for a scene). The assembly may write a JSON report
        of anything the path's checks need measured, as path_report.json beside itself.
    describe(sheet) -> a few words for the person ("a red-brick Georgian house, three storeys").
    schema() -> what the designer is shown: the sheet's fields with units, ranges and choices.
    """
    name: str
    family: str
    clean: Callable
    scripts: Callable
    describe: Callable
    schema: Callable
    family_entry: dict = field(default_factory=dict)
    designer: str = "sheet_designer"        # agent file in modelgen/agents; sheet_designer when it is missing
    guide: str = ""                         # the path's own rules for the designer, added to its prompt
    noun: Optional[str] = None              # what one is called in messages ("building"); name by default
    sheet_key: Optional[str] = None
    source: Optional[str] = None
    before_library: bool = False            # tried before the ready-made catalogue (a creature) or after it
    plan_entries: Optional[Callable] = None  # sheet -> the plan's part entries; else one per part script
    checks: Optional[Callable] = None       # (sheet, measure, report) -> {gate: {pass, detail}, "warnings": [...]}
    targets: tuple = TARGETS                # what a sheet change may be about (words for the designer)
    size: Optional[Callable] = None         # sheet -> (width, depth, height) in metres, for the size gate
    key: Optional[Callable] = None          # sheet -> a key that is the same for the same model
    kinds: Optional[Callable] = None        # () -> what GET /v1/kinds shows (types, styles); else the schema
    research: Optional[Callable] = None     # text -> whether to look the real thing up first
    # text -> True: the request is this path's although its family word points elsewhere ("a robot
    # dog" is the creature path's, not the team's); False: its family word is ours but the path cannot
    # make it ("a table lamp" is no table), so it is handed on to the team; None: the family decides
    accepts: Optional[Callable] = None
    # sheet -> the inventory rows of what the code builds from it (tools/inventory.py): every named
    # feature with its pieces, box, surface and colour. The acceptance list is checked against it, and
    # the critic may only call a feature missing when no row makes it.
    inventory: Optional[Callable] = None
    # () -> the features this path's code can build at all, in plain words (what the designer may
    # promise); the acceptance list's items no word here covers are gaps, known before any build
    can_make: Optional[Callable] = None

    def __post_init__(self):
        self.noun = self.noun or self.name.replace("_", " ")
        self.sheet_key = self.sheet_key or self.name
        self.source = self.source or self.name

    def entries(self, sheet, code=None):
        """The plan's part entries for a sheet: the path's own, or one per part script."""
        if self.plan_entries:
            return list(self.plan_entries(sheet))
        code = code if code is not None else self.scripts(sheet, "full")
        return [{"name": Path(rel).stem, "description": f"built by the {self.noun} path from its sheet"}
                for rel in sorted(code) if rel.startswith("parts/")]

    def inventory_of(self, sheet):
        """What the code builds from this sheet, by feature; [] when the path cannot say."""
        if self.inventory is None:
            return []
        try:
            return list(self.inventory(sheet) or [])
        except Exception:
            return []

    def sheet_key_of(self, sheet):
        if self.key:
            return self.key(sheet)
        text = json.dumps(sheet, sort_keys=True, ensure_ascii=False, default=str)
        return f"{self.name}-" + hashlib.sha1(text.encode("utf-8")).hexdigest()[:16]

    def catalogue(self):
        """What GET /v1/kinds shows for this path."""
        own = self.kinds() if self.kinds else {}
        return {"family": self.family, "sheet_key": self.sheet_key, "source": self.source,
                "what": self.family_entry.get("what") or self.noun, **own, "fields": self.schema()}


_REGISTRY = {}   # name -> SheetPath
_LOADED = False


def _load_module(module):
    found = getattr(module, "PATH", None)
    if isinstance(found, SheetPath):
        _REGISTRY[found.name] = found
    return found


def _load():
    """Import every module in this folder once and keep its PATH."""
    global _LOADED
    if _LOADED:
        return
    _LOADED = True
    for info in pkgutil.iter_modules([str(FOLDER)]):
        if info.name.startswith("_"):
            continue
        _load_module(importlib.import_module(f"{__name__}.{info.name}"))


def discover(folder):
    """The paths in another folder of path modules (tests, the sample command's --paths-dir),
    loaded exactly as this folder's are, without registering them."""
    out = []
    for file in sorted(Path(folder).glob("*.py")):
        if file.name.startswith("_"):
            continue
        spec = importlib.util.spec_from_file_location(f"mg_extra_path_{file.stem}", file)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        found = getattr(module, "PATH", None)
        if isinstance(found, SheetPath):
            out.append(found)
    return out


def all_paths():
    """Every registered path, in name order."""
    _load()
    return [_REGISTRY[n] for n in sorted(_REGISTRY)]


def get(name):
    """The path of that name, or None."""
    _load()
    return _REGISTRY.get(str(name or ""))


def by_sheet_key(key):
    return next((p for p in all_paths() if p.sheet_key == key), None)


def sheet_keys():
    return [p.sheet_key for p in all_paths()]


def register(path):
    """Add a path at run time (tests, the sample command) and give families its words and limit."""
    _load()
    _REGISTRY[path.name] = path
    from .. import families
    families.add_path(path)
    return path


def unregister(name):
    """Take a path added with register() away again, and its family entry with it."""
    path = _REGISTRY.pop(name, None)
    if path is not None:
        from .. import families
        families.remove_path(path)


ALWAYS_ON = ("forms",)  # where every object no kit makes is built: never off, so nothing falls to an old build


def enabled(path):
    """A path can be turned off in config.yaml: `paths: {<name>: false}` (its requests then go to the
    ready-made catalogue and then the forms path). The forms path is always on."""
    from .. import config
    return path.name in ALWAYS_ON or bool(config.get("paths", path.name, True))


def for_text(text, early):
    """The path a request in plain words belongs to, or None. A path that claims the request
    (its `accepts` says True) gets it; otherwise the path whose family the words point to
    (families.guess, so the last family word wins as everywhere else), unless that path hands it on
    (its `accepts` says False). early: only the paths tried before the ready-made catalogue;
    otherwise only those tried after it."""
    from .. import families
    stage = [p for p in all_paths() if bool(p.before_library) == bool(early) and enabled(p)]
    said = {p.name: _accepts(p, text) for p in stage}
    for path in stage:
        if said[path.name] is True:
            return path
    family = families.guess(text)
    for path in stage:
        if path.family == family and said[path.name] is not False:
            return path
    return None


def _accepts(path, text):
    """What a path's `accepts` says of a request: True, False or None (no say). A hook that fails
    has no say: routing must never stop a build."""
    if not path.accepts:
        return None
    try:
        said = path.accepts(str(text or ""))
    except Exception:
        return None
    return said if said in (True, False) else None


# --- the call every path offers the others (a scene placing a building, Phase 3) ---------------

STUB_BOX = '''from bpy_lib import helpers as h


def build():
    """A stand-in for a {noun} until its path is installed: a box of its size, on the floor."""
    return h.box(({w!r}, {d!r}, {h_!r}), anchor="bottom", name={name!r})
'''

STUB_ASSEMBLY = '''def assemble(parts):
    pass
'''

STUB_MATERIALS = '''from bpy_lib import materials as m


def apply(parts):
    for objs in parts.values():
        for obj in objs:
            m.assign(obj, m.matte(color=(0.72, 0.7, 0.66), roughness=0.8, name="stand_in"))
'''


def _stub_size(sheet):
    """(width, depth, height) from a sheet's `size` (a list or a dict) or its dimensions, else 1 m."""
    raw = (sheet or {}).get("size") or (sheet or {}).get("dimensions") or {}
    if isinstance(raw, (list, tuple)) and len(raw) == 3:
        vals = raw
    elif isinstance(raw, dict):
        vals = [raw.get("width"), raw.get("depth"), raw.get("height")]
    else:
        vals = []
    try:
        out = [max(0.01, float(v)) for v in vals]
    except (TypeError, ValueError):
        out = []
    return tuple(out) if len(out) == 3 else (1.0, 1.0, 1.0)


def build(name, sheet, detail="full", part="body"):
    """Another path's model as part files another path can place: {relative path: code}. While the
    named path is not installed (or cannot build this sheet), a box of the sheet's size stands in
    for it, so a scene can be laid out before the buildings path exists."""
    path = get(name)
    if path is not None:
        try:
            cleaned, _ = path.clean(sheet)
            return path.scripts(cleaned, detail)
        except SheetError:
            pass
    w, d, h = _stub_size(sheet)
    return {f"parts/{part}.py": STUB_BOX.format(noun=name.replace("_", " "), w=w, d=d, h_=h, name=part),
            "assembly.py": STUB_ASSEMBLY, "materials.py": STUB_MATERIALS}
