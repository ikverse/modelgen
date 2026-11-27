"""The container path: mugs, cups, glasses, bowls, plates, vases, bottles, jars, jugs, teapots,
kettles, cooking pots, buckets and flowerpots, built whole by code from a sheet on the tested
container kit (modelgen/tools/container.py). It is the `container` family's path."""

from . import SheetPath
from ..tools import container as tc
from ..tools import inventory

GUIDE = """\
- Pick `type` from the request; give only the sizes the request or the research gives. Every number is
  kept to the type's real range; leave out what the request does not say.
- `features` are the type's own (a mug's handle, a teapot's handle, spout and lid); change them only when
  the request asks (a mug with no handle, a jar with no lid).
- `material` and `colours` {outside, inside, accent} from the request: a glaze inside of its own colour,
  a lid's knob or a cap in the accent.
- Never a maker's logo, lettering or signature shape. A piece the sheet cannot make (a decal, a
  sculpted handle) is a custom part.
"""

def _accepts(text):
    """True for a vessel the words name; False for a thing with cups that holds nothing (headphones'
    ear cups), which then goes to the forms path; None: the family decides."""
    import re
    if re.search(rf"\b({tc.NOT_CONTAINERS})\b", str(text or ""), re.IGNORECASE):
        return False
    return True if tc.type_of(text) else None


PATH = SheetPath(
    name="container",
    family="container",
    clean=tc.clean,
    scripts=tc.scripts,
    describe=tc.describe,
    schema=tc.schema,
    guide=GUIDE,
    plan_entries=tc.plan_entries,
    checks=tc.checks,
    size=tc.size,
    kinds=tc.kinds,
    inventory=lambda sheet: inventory.of_layout(tc.layout(sheet)),
    can_make=lambda: inventory.vocabulary("container", [{"type": t} for t in tc.TYPES]),
    accepts=_accepts,
    family_entry={"budget": tc.TRIANGLES, "words": "|".join(tc.WORDS.values())},
)
