"""The building path (OBJECTS_PLAN.md, Stage 1): houses, shops, towers, churches, mosques, castles,
lighthouses, windmills and pagodas, built whole by code from a sheet of choices and real numbers.

The sheet, its cleaning against real ranges, the layout and the checks are in modelgen\\tools\\building.py;
the pieces are made in Blender by bpy_lib\\building.py and coloured by bpy_lib\\building_materials.py.
Exteriors only: glass is dark and opaque, nothing is built inside.
"""

import re

from . import SheetPath
from ..tools import building as tb

GUIDE = """\
- Pick `type` and `style` from the request; leave out what it does not say and the code chooses it from
  the style and the seed. For a plain request give type, style, width, depth, storeys and plan (rect, L,
  T, U, courtyard) and let the code lay out the masses; give `masses` only for a shape the shortcuts
  cannot make (a tower on a podium, a wing lower than the main block, set-backs).
- Real sizes: storeys 2.7 to 3.2 m in a house, 3.6 to 4.2 m in an office, a shop's ground floor 4 to 5
  m, warehouse eaves 6 to 12 m; windows about 1 x 1.5 m; bays 2.4 to 3.6 m. A row house is 5 to 8 m
  wide; its side walls are party walls (no windows).
- The front faces -Y. Masses that touch share no wall: the code removes walls where one mass meets
  another and lets their roofs meet in valleys.
- Every wall gets windows from its bays and floors; give `facades` only to change a side: a shopfront
  or arcade ground floor, a garage, loading docks, balconies, a party wall, the window kind per floor.
- Landmarks: a mosque's dome (on its hall) and minaret, a lighthouse's lantern, a windmill's sails; a
  church's tower is a mass with role tower, its spire that mass's roof. The code adds a type's must-haves
  when you leave them out.
- Colours as #rrggbb per surface (wall, trim, roof, frame, door, plinth...). Glass is always dark.
- Never copy a famous building or a brand's signature shapes: a request naming one gets a building
  of the same type, style and size, designed fresh.
"""

REVIEW = """\
- Walk round it on the flat views: every side has its windows (unless a party wall), glass dark and set
  back in a reveal, frames and sills, windows lined up floor over floor.
- Judge the proportions against real buildings of the type and style: storey heights, window size and
  spacing, roof pitch and overhang, the height of a tower, a spire, a dome or a minaret against its body.
- Materials read at a distance: brick as brick, slate as slate; trim lighter or darker than the wall.
- Name a change as a sheet change (a storey height, a roof kind, a window size, a colour), never as
  geometry to model by hand.
"""


def _research(text):
    """Look the real thing up when the request names a place, a period or a named style."""
    rest = str(text or "")[1:]
    return bool(re.search(r"\b[A-Z][a-z]{3,}", rest) or re.search(
        r"\b(mamluk|ottoman|tudor|georgian|victorian|edwardian|art deco|bauhaus|brutalist|gothic|romanesque|"
        r"baroque|amsterdam|kyoto|cairo|istanbul|tuscan|andalusian)\b", str(text or ""), re.IGNORECASE))


PATH = SheetPath(
    name="building",
    family="building",
    clean=tb.clean,
    scripts=tb.scripts,
    describe=tb.describe,
    schema=tb.schema,
    guide=GUIDE,
    review=REVIEW,
    rubric="rubric_building.yaml",
    plan_entries=tb.plan_entries,
    checks=tb.checks,
    size=tb.size,
    kinds=tb.kinds,
    research=_research,
    family_entry={
        "what": "a building: house, townhouse, shop, apartment block, office tower, warehouse, barn, church, "
                "mosque, castle, lighthouse, windmill, pagoda",
        "words": r"canal ?houses?|corner shops?|row ?houses?|brownstones?|tenements?|minarets?|masjids?|chapels?|"
                 r"cathedrals?|forts?|fortress(es)?|keeps?|bell ?towers?|townhouses?|high-?rises?",
        "budget": tb.TRIANGLES,
        "views": ["front_flat", "side", "rear_flat", "left_flat"],
        "build": ("- A custom part for a building is one ornament or fitting the sheet cannot make (a gable "
                  "sculpture, a clock face, a weather vane): real size, its base centre at the origin, closed "
                  "solids, within its triangle share."),
    },
)
