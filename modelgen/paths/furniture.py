"""The furniture path (OBJECTS_PLAN.md, Stage 5): chairs, armchairs, stools, tables, desks, beds,
sofas, shelves, cabinets, wardrobes and kitchen units in six styles, built whole by code from a
sheet.

The sheet, its cleaning, the layout and the checks are in modelgen/tools/furniture.py; the Blender
side is bpy_lib/furniture.py (upholstery) on bpy_lib/prop.py (the wooden pieces). An ordinary chair
or table is still tried in the ready-made catalogue first: this path comes after it. It joins the
`furniture` family, whose own rules stay for the team's custom parts.
"""

from . import SheetPath
from ..tools import furniture as tf

GUIDE = """\
- Pick `type` (a couch is a sofa, a bookcase a shelf, a dresser, sideboard, nightstand or cupboard a
  cabinet of that `kind`) and `style`: scandinavian, industrial, victorian, rustic, modern, japanese.
- Give only the sizes the request or the research gives. Real sizes are enforced: seats 0.43 to
  0.48 m (sofas 0.40 to 0.46), dining tables 0.72 to 0.78 m, desks 0.72 to 0.76 m, boards 16 to 28 mm,
  kitchen units in whole 0.6 m modules with the worktop at 0.9 m.
- `upholstery`: none, pad, cushions or buttoned (diamond buttoning, as on a Victorian sofa);
  `legs` and `castors` follow the style unless the request says otherwise.
- Colours as #rrggbb: wood, fabric, metal, accent (painted fronts, bedding).
- Never a maker's signature design: a request naming one gets a piece of the same type and style.
- A piece the sheet cannot make (a carved crest, a lamp on a desk) is a custom part.
"""

REVIEW = """\
- Judge it against real furniture: seat and table heights, leg and top thicknesses, an apron set in
  from the legs, rounded edges. Legs or tops that are too fat read as a toy.
- Upholstery must look filled: swollen cushions, piping on their edges, buttons pulled into deep
  tufts with pleats between them.
- Name a change as a sheet change (a style, a size, a leg kind, a colour), never as geometry.
"""

def _accepts(text):
    """A lamp is no piece of furniture this sheet makes: "a table lamp" or "a desk lamp" would come out
    as a table or a desk with no lamp, so it is handed on to the team (paths.for_text)."""
    import re
    if re.search(r"\b(with|and|plus|under|beside|next to)\b[^,.;]*\blamps?\b", str(text or ""), re.IGNORECASE):
        return None  # "a desk with a lamp on it" is a desk: the lamp is a custom part
    return False if re.search(r"\b(lamps?|lanterns?|lampshades?|light fixtures?|chandeliers?)\b", str(text or ""),
                              re.IGNORECASE) else None


PATH = SheetPath(
    name="furniture",
    family="furniture",
    clean=tf.clean,
    scripts=tf.scripts,
    describe=tf.describe,
    schema=tf.schema,
    guide=GUIDE,
    review=REVIEW,
    plan_entries=tf.plan_entries,
    checks=tf.checks,
    size=tf.size,
    kinds=tf.kinds,
    accepts=_accepts,
    family_entry={"budget": tf.TRIANGLES,
                  "words": r"settees?|loveseats?|chests? of drawers|bedside tables?|kitchen units?|kitchen cabinets?|"
                           r"bookshel(f|ves)"},
)
