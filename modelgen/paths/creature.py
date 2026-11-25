"""The creature path (OBJECTS_PLAN.md, Stage 4): a dragon, a monster, a mummy, a skeleton, a robot dog,
a statue of a beast, built whole from a sheet with its skeleton, skin weights and clips.

The rules live in modelgen/tools/creature.py, the Blender side in bpy_lib/creature.py. This module only
declares the path. It is tried before the ready-made catalogue (before_library), after the people path
(a goblin, a troll, an elf: tools/character.py) and the animal path (a horse, a rhino: tools/animals.py),
so it only ever gets what those two do not take. It has its own family, `creature`, with the creature
words: a vague "figure", a "character" or a statue stays in the `character` family, where the brief and
the team decide as before (a figure may turn out to be a person).
"""

from ..paths import SheetPath
from ..tools import creature as c

GUIDE = """- Pick the `type` closest to the request (dragon, wyvern, werewolf, mummy, skeleton, robot_dog, slime...): it
  sets the body plan and the usual looks. Then change only what the request asks for: a fire dragon gets red
  colours, a skeleton knight keeps the skeleton type, a horse statue is `plan: quadruped` with `finish: bronze`.
- `size` is one number in metres: the standing height on two legs, the shoulder height on four, the length of a
  serpent, the height of a blob. Keep it to what the request says or what the type usually is.
- `measures` are shares of that size, each with its range; leave out what the request gives no reason to set.
  A short snout, small wings or a thick neck are measures, not custom parts.
- A finish of `hard` is for robots, golems and toys made of plates; `bone` for skeletons; `wrapped` for mummies;
  `stone` and `bronze` make a statue on a plinth, with no skeleton.
- No faces or marks of a known character or brand: an original creature in the type's general look.
- A piece the sheet cannot make (a saddle, a rider, armour plates, a held weapon) is a custom part."""

REVIEW = """- Judge the outline first: from the side the body plan must read at once (four legs and wings for a dragon,
  the neck, the tail), from the front both sides must match.
- Check the proportions against the type's usual ones: head size, neck and tail length, wingspan, leg thickness.
  Ask for a change with the measure's name and the share you see ("measures.neck 0.6").
- Every joint must be closed (no gap where a leg, a wing or the tail meets the body) and the feet on the ground."""

WORDS = (r"dragons?(?! ?ball)|monsters?|creatures?|(?<!humanoid )robots?|mechs?|wyverns?|gr[iy]ff?[io]ns?|gryphons?|hippogriffs?|hydras?|krakens?|basilisks?|chimeras?|manticores?|"
         r"beasts?|werewol(f|ves)|minotaurs?|demons?|devils?|imps?|fiends?|golems?|mumm(y|ies)|liches?|"
         r"skeletons?(?![ -](rigs?|rigged|for|of))|slimes?|oozes?|drakes?|wyrms?|sea serpents?|serpents?|"
         r"leviathans?|yetis?|cyclops(es)?|gargoyles?|hellhounds?|behemoths?|nagas?")

PATH = SheetPath(
    name="creature", family="creature", clean=c.clean, scripts=c.scripts, describe=c.describe, schema=c.schema,
    family_entry={"what": "a creature that is not a person or a real animal: dragon, monster, mummy, skeleton, robot "
                          "beast, golem", "words": WORDS, "budget": 15000, "kit": []},
    guide=GUIDE, review=REVIEW, checks=c.checks, kinds=c.kinds,
    plan_entries=c.plan_entries, before_library=True, targets=("shape", "proportions", "details", "materials"))
