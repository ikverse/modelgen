"""The prop path (OBJECTS_PLAN.md, Stage 5): swords, axes, bows, shields, staffs, crates, barrels,
chests, oil drums, pallets, signs, traffic cones and hydrants, built whole by code from a sheet of
choices and real sizes.

The sheet, its cleaning, the layout and the checks are in modelgen/tools/prop.py; the Blender side is
bpy_lib/prop.py. The path makes its own family, `prop`: anything else a game asks for stays with the
team under the `general` family's rules.
"""

from . import SheetPath
from ..tools import prop as tp

GUIDE = """\
- Pick `type` and its `kind` from the request; give only the numbers the request or the research
  gives (a named sword type, a stated size). Everything else is filled in from real objects of that
  kind, and a number outside the real range is brought back inside it.
- `style`: realistic for a true-to-life asset, stylised for a cartoon game (chunkier, flat colours).
- Colours as #rrggbb per surface (each type lists its surfaces). No lettering, logos or emblems: a
  road sign gets its shape and colours, never words or a symbol.
- A weapon stands on its butt, point or head up, the flat of the blade toward the front. A shield
  stands on its rim.
- A piece the sheet cannot make (a gem in a pommel, a carved emblem on a shield) is a custom part.
"""

REVIEW = """\
- Judge the proportions against real ones of the kind: a sword's blade, guard, grip and pommel; an
  axe's head against its haft; a barrel's bulge; a crate's boards. Fat or stubby parts read as a toy
  unless the style is stylised.
- Metal reads as metal, wood as wood with its grain along the piece; edges are rounded, not razor
  sharp boxes.
- Name a change as a sheet change (a length, a kind, a colour), never as geometry to model by hand.
"""

WORDS = "|".join(tp.WORDS.values())

PATH = SheetPath(
    name="prop",
    family="prop",
    clean=tp.clean,
    scripts=tp.scripts,
    describe=tp.describe,
    schema=tp.schema,
    guide=GUIDE,
    review=REVIEW,
    plan_entries=tp.plan_entries,
    checks=tp.checks,
    size=tp.size,
    kinds=tp.kinds,
    family_entry={
        "what": "a game prop: sword, axe, bow, shield, staff, crate, barrel, chest, oil drum, pallet, sign, "
                "traffic cone, hydrant",
        "words": WORDS,
        "budget": tp.TRIANGLES,
        "kit": [],
        "build": ("- A custom part for a prop is one ornament the sheet cannot make (a gem, an emblem, a carved "
                  "figure): real size, its base centre at the origin, a closed solid, within its triangle share."),
    },
)
