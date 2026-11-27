"""The forms path: every object no other path makes (headphones, game controllers, watches, lamps,
tools, instruments, figures, the `general` family), described as tested forms with real sizes and
built by code (modelgen/tools/forms_sheet.py). It is where a request goes when no kit fits, and how
a custom part of any other path is built. It cannot be switched off: no object ever falls back to
an agent writing Blender code by hand."""

from . import SheetPath
from ..tools import forms_sheet as fs
from ..tools import inventory

GUIDE = """\
- Describe the real object as parts, each ONE form: `turned` (a lathe profile: knobs, cups, lenses,
  bottles, posts; `hollow` for an open vessel), `lofted` (sections along an axis: a handle, a grip, a
  shell that changes shape), `box` (rounded boxes: cases, plates, buttons), `tube` (a swept round bar
  through points: a headband, a cable, a frame), `cylinder` (a straight round piece, tapered with
  `radius_end`), `ball`, `slab` (an outline extruded: a flat shape, a blade, a bracket) and `ring`.
- Real sizes in metres, from the request, the research and the acceptance list. Build the object round
  the origin, standing up (+z), its front towards -y; `floor` sets it down on the floor.
- A left and right pair is one part with `mirror: true`: build the right one (+x) and the left is made.
- Every part names the `feature` it makes, in plain words: the acceptance list is matched to these, so
  use the list's own words where a part makes one of its features.
- Parts must touch or sink a little into what they join: nothing floats beside the model.
- Surfaces: a finish and a #rrggbb colour each, from the request; game assets carry colour, roughness and
  metal-or-not only.
- Say plainly in `notes` what forms cannot make well (a soft draped cloth, lettering, a double-curved
  shell with openings): never fake it with a crude stand-in that reads wrong.
"""

PATH = SheetPath(
    name="forms",
    family="general",
    clean=fs.clean,
    scripts=fs.scripts,
    describe=fs.describe,
    schema=fs.schema,
    designer="forms_designer",
    guide=GUIDE,
    plan_entries=fs.plan_entries,
    checks=fs.checks,
    kinds=fs.kinds,
    inventory=lambda sheet: inventory.of_layout(fs.layout(sheet)),
    can_make=lambda: [f"{k} forms" for k in fs.FORMS] + ["mirrored pairs", "any surface finish: " + ", ".join(fs.FINISHES)],
    research=lambda text: True,
    family_entry={"budget": fs.TRIANGLES},
)
