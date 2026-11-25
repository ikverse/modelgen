"""The vehicle path (OBJECTS_PLAN.md, Stage 3): vehicles that are not cars, built whole from a sheet.

The rules and the layout live in modelgen/tools/vehicle.py, the real sizes in vehicle_types.yaml and
the Blender side in bpy_lib/vehicle_kit.py. This module only declares the path to the registry. It
joins the existing `vehicle` family: the family's own rules stay for the team's custom parts, and
this entry adds only the words of the new types.
"""

from ..paths import SheetPath
from ..tools import vehicle as v

GUIDE = """- Pick the `type` from the list; it sets the body plan and the real-size table. Then give only the numbers the
  request or the research gives you (a named class of locomotive, a stated length): everything else is filled in
  from real vehicles of that type, and a number outside the real range is brought back inside it.
- Keep noses and hoods short. A bonneted bus or truck's `hood` and every type's `front_overhang` are measured on a
  side view of the real vehicle (bumper face to the first axle); never lengthen them to look sleek.
- A steam locomotive: give its `arrangement` (4-6-2 is a Pacific, 0-6-0 a shunter, 2-8-0 a freight engine), whether
  it has a `tender`, and its `style` (british, continental, american). The driving wheels follow its work: express
  engines 1.9 to 2.05 m, freight 1.4 to 1.55 m.
- An excavator: give `operating_tonnes` (13 to 36) and `pose` (working or folded); its tracks, house, boom, stick
  and bucket are scaled from a 20-tonne machine.
- `seed` gives another vehicle of the same type; `colours` sets the paint. No logos, lettering or brand shapes.
- A piece the vehicle needs and the sheet cannot make (a crane on a truck, a snow plough) is a custom part."""

REVIEW = """- Judge the side view first: wheelbase, front and rear overhang, wheel size and the nose against the real
  vehicle. A nose or hood that is too long is the first change to ask for, with the length you see on the photo.
- Wheels stand on the ground and sit in their arches; both sides match; the glass is dark and sunk into the body.
- On a steam locomotive check the wheel arrangement, the driving wheels' size, the boiler's height and the
  smokebox standing over the leading wheels; on an excavator the boom, stick and bucket proportions and the tail."""

WORDS = (r"coach(es)? bus|motor coach|tour bus|vans?|minibus(es)?|tippers?|dump trucks?|dumper trucks?|"
         r"semi[- ]trucks?|tractor units?|18-wheelers?|wheel loaders?|front loaders?|diggers?|dozers?|"
         r"dirt ?bikes?|mountain bikes?|mopeds?|steam engines?|diesel locomotives?|electric locomotives?|"
         r"streetcars?|railway (coach|carriage)e?s?|boats?|motor ?boats?|speedboats?|fishing boats?|"
         r"aircraft|airplanes?|aeroplanes?|biplanes?|light aircraft")

PATH = SheetPath(
    name="vehicle", family="vehicle", clean=v.clean, scripts=v.scripts, describe=v.describe, schema=v.schema,
    family_entry={"words": WORDS},  # no studio: a long vehicle washes out in the car studio (tests/test_objects.py)
    guide=GUIDE, review=REVIEW, checks=v.checks, size=v.size, kinds=v.kinds, plan_entries=v.plan_entries,
    targets=("shape", "proportions", "details", "materials"))
