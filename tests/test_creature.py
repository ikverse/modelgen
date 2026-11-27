"""The creature path (OBJECTS_PLAN.md, Stage 4): its sheet and cleaner, the bone graph and designed
forms, its checks, the routing between the people, animal and creature paths, and the people path's
creature species. One Blender test builds the dragon (marked `blender`)."""

import json
from pathlib import Path

import pytest

from modelgen import families, paths
from modelgen.tools import character, creature
from modelgen.tools import creature_forms as cf

SHEETS = Path(__file__).resolve().parent / "fixtures" / "sheets"


def test_path_is_registered_before_the_library():
    p = paths.get("creature")
    assert p is not None and p.before_library and p.family == "creature"
    assert p.sheet_key == "creature" and p.source == "creature"


@pytest.mark.parametrize("kind", creature.TYPES)
def test_every_type_cleans_and_lays_out(kind):
    sheet, assumed = creature.clean({"type": kind})
    again, _ = creature.clean(sheet)
    assert again["measures"] == sheet["measures"] and again["plan"] == sheet["plan"]
    lay = creature.layout(sheet)
    names = [b["name"] for b in lay["bones"]]
    assert len(names) == len(set(names)) and "root" in names
    by = {b["name"]: b for b in lay["bones"]}
    for b in lay["bones"]:                       # parents come first, every deforming bone has a thickness
        assert b["parent"] is None or names.index(b["parent"]) < names.index(b["name"])
        assert not b["deform"] or (b["r0"] > 0 and b["r1"] > 0)
    assert "body" in lay["parts"] and "eyes" in lay["parts"]
    for p in lay["prims"]:
        assert all(n in by for n in ([p["bone"]] if p.get("bone") else []) + list(p.get("bones") or [])), p
    code = creature.scripts(sheet)
    assert {"assembly.py", "materials.py", "parts/body.py"} <= set(code)
    for text in code.values():
        compile(text, "creature_script", "exec")


def test_sheet_errors_name_the_field():
    with pytest.raises(paths.SheetError, match="creature.plan"):
        creature.clean({"plan": "hexapod"})
    with pytest.raises(paths.SheetError, match="creature.measures"):
        creature.clean({"type": "dragon", "measures": {"arms": 0.4}})
    with pytest.raises(paths.SheetError, match="creature.colours.main"):
        creature.clean({"type": "dragon", "colours": {"main": "red"}})


def test_numbers_are_brought_inside_their_ranges():
    sheet, assumed = creature.clean({"type": "dragon", "size": 500, "measures": {"neck": 9}})
    assert sheet["size"] == creature.SIZE["quadruped"][1][2]
    assert sheet["measures"]["neck"] == creature.MEASURES["quadruped"]["neck"][0][2]
    assert any("neck" in a for a in assumed)


def test_dragon_has_a_designed_head_and_body():
    sheet, _ = creature.clean(json.loads((SHEETS / "creature_dragon.json").read_text()))
    lay = creature.layout(sheet)
    kinds = [p["kind"] for p in lay["prims"]]
    assert kinds.count("loft") >= 5            # skull, jaw, trunk, neck, tail: designed sections, not tubes
    assert kinds.count("cut") == 4             # two eye sockets, two nostrils
    assert {"teeth", "mouth", "wings", "horns"} <= set(lay["parts"])
    roles = {b["role"] for b in lay["bones"]}
    assert {"jaw", "head", "tail", "wing_upper", "wing_fore", "wing_finger", "leg_upper", "leg_lower", "foot"} <= roles
    toes = [p for p in lay["prims"] if p["kind"] == "tube" and p.get("ring") == 8 and p["part"] == "body"]
    assert len(toes) == 16                     # four toes on each of four feet
    for row in lay["prims"][0]["rings"] if lay["prims"][0]["kind"] == "loft" else []:
        assert len(row) == cf.RING
    assert sheet["clips"] == ["Idle", "Walk", "Fly"]


def test_a_section_ring_is_shaped():
    r = cf.ring([0, 0, 0], [1, 0, 0], [0, 0, 1], 1.0, 0.5, 0.8, keel=0.2)
    xs, zs = [p[0] for p in r], [p[2] for p in r]
    assert max(xs) == pytest.approx(1.0) and min(xs) == pytest.approx(-1.0)
    assert max(zs) == pytest.approx(0.5) and min(zs) == pytest.approx(-1.0)   # the keel adds to the bottom


def test_statue_has_a_plinth_and_no_clips():
    sheet, _ = creature.clean({"type": "beast", "finish": "bronze"})
    lay = creature.layout(sheet)
    assert sheet["clips"] == [] and "plinth" in lay["parts"] and lay["plinth"] > 0
    assert "statue" in creature.describe(sheet)


def test_checks_read_the_report():
    sheet, _ = creature.clean({"type": "dragon"})
    good = {"ref": 3.0, "outline": {"side": 0.3, "front": 0.2}, "symmetry": 0.01, "body_islands": 1, "bones": 41,
            "unweighted": {"body": 0}, "bends": {"calf_l": {"ok": True}}, "clips": [{"name": n} for n in sheet["clips"]],
            "stretch": {"Walk": 2.0}, "key": {"what": "shoulder height", "built": sheet["size"] * 1.02}, "feet_gap": 0.01,
            "triangles": 13000}
    found = creature.checks(sheet, {}, good)
    assert all(g["pass"] for k, g in found.items() if k != "warnings")
    bad = {**good, "body_islands": 3, "triangles": 20000, "bends": {"calf_l": {"ok": False, "why": "stretches 5.0x"}}}
    found = creature.checks(sheet, {}, bad)
    assert not found["no_gap_at_joints"]["pass"] and not found["triangles"]["pass"]
    assert not found["limbs_bend_at_joints"]["pass"]


@pytest.mark.parametrize("text,want", [
    ("a horse", "animal"), ("a rhino", "animal"), ("a knight", "person"), ("a goblin", "person"),
    ("a dwarf warrior", "person"), ("a troll", "person"), ("an ogre", "person"), ("a vampire", "person"),
    ("a dragon", "creature"), ("a fire dragon", "creature"), ("a robot", "creature"), ("a bronze dragon", "creature"),
    # a likeness of a beast is the creature path's (its accepts hook); a vague figure or a likeness of a
    # person is not: the pipeline gives it to the forms path (None here: no path claims its words)
    ("a horse statue", "creature"), ("a robot dog", "creature"), ("a dragon statue", "creature"),
    ("a bronze statue of a lion", "creature"), ("a dinosaur-like monster", "creature"),
    ("a statue of a man", None), ("a statue", None), ("a toy car", "forms"), ("a teddy bear", None),
    ("a dancing figure for my game", None), ("a hero", None),
    ("a skeleton warrior", "person"), ("a mummy", "person"), ("a werewolf", "person"), ("a red wyvern", "creature"),
    ("a farm tractor", "vehicle"), ("a dwarf planet", "forms"), ("a garden gnome", "forms")])
def test_routes(text, want):
    """The order the pipeline asks in: a person, then a real animal, then the creature path."""
    if families.person_word(text):
        got = "person"
    elif families.animal_word(text):
        got = "animal"
    else:
        early = paths.for_text(text, True)
        late = paths.for_text(text, False)
        got = early.name if early else (late.name if late else None)
    assert got == want


@pytest.mark.parametrize("species", ["goblin", "dwarf", "gnome", "troll", "ogre", "vampire", "mummy", "skeleton"])
def test_people_creature_species(species):
    sheet, assumed = character.clean({"species": species})
    lo, hi = character.height_range(species)
    assert lo <= sheet["height_cm"] <= hi
    body = character.body(sheet)
    sliders = set(character.face_sliders())
    assert set(character.SPECIES[species].get("face", {})) <= sliders
    assert set(body["over"]) <= sliders
    for k, v in body["style_proportions"].items():
        a, b = character.PROPORTION_RANGE[k]
        assert a <= v <= b
    with pytest.raises(character.CharacterError):
        character.clean({"species": species, "height_cm": hi + 50})


def test_goblin_is_a_creature_of_the_people_body():
    sheet, _ = character.clean({"species": "goblin"})
    body, look = character.body(sheet), character.look(sheet)
    assert body["features"]["ears"]["length"] > 0 and body["over"]["nose-hump-decr-incr"] > 1
    assert look["skin_look"]["creature"] and look["tusks"]
    assert 60 <= sheet["height_cm"] <= 140 and body["style_proportions"]["head"] > 1.5
    human, _ = character.clean({"species": "human"})
    assert character.body(human)["over"] == {} and character.body(human)["features"] == {}


@pytest.mark.blender
def test_dragon_builds_and_passes_its_checks(tmp_path):
    from modelgen.tools import kit_samples
    raw = json.loads((SHEETS / "creature_dragon.json").read_text())
    found = kit_samples.run_sheet(paths.get("creature"), raw, tmp_path / "dragon", "creature_dragon")
    assert found["error"] is None, found["error"]
    assert found["ok"], found["failing"]


# --- route C: robots and golems by designed pieces ----------------------------------------------

@pytest.mark.parametrize("kind, finish, parts", [("robot", "hard", {"body", "frame", "accent", "core", "eyes"}),
                                                 ("golem", "rock", {"body", "core", "eyes"})])
def test_a_robot_and_a_golem_are_designed_pieces_each_on_one_bone(kind, finish, parts):
    sheet, _ = creature.clean({"type": kind})
    assert sheet["finish"] == finish and sheet["measures"]["tail"] == 0
    lay = creature.layout(sheet)
    assert set(lay["parts"]) == parts
    bones = {b["name"] for b in lay["bones"] if b["deform"]}
    assert all(p["bone"] in bones for p in lay["prims"])
    assert not any(p["kind"] == "box" for p in lay["prims"])
    assert abs(lay["facts"]["crown"][2] - sheet["size"]) < 1e-3          # the crown is the standing height
    tris = sum(creature.prim_triangles(p, lay["ring"], lay["facts"]["ref"]) for p in lay["prims"])
    assert tris < lay["budget"]


def test_a_golem_is_the_same_on_both_sides():
    sheet, _ = creature.clean({"type": "golem", "seed": 9})
    lay = creature.layout(sheet)
    left = [p for p in lay["prims"] if p["bone"].endswith("_l")]
    right = [p for p in lay["prims"] if p["bone"].endswith("_r")]
    assert left and len(left) == len(right)
    for a, b in zip(left, right):
        assert a.get("seed") == b.get("seed")
        pa, pb = (a.get("pts") or [a["at"]]), (b.get("pts") or [b["at"]])
        assert all(abs(x[0] + y[0]) < 1e-6 and abs(x[1] - y[1]) < 1e-6 for x, y in zip(pa, pb))
    assert all(p.get("sym") for p in lay["prims"] if p["kind"] == "rock" and not p["bone"].endswith(("_l", "_r")))


def test_the_same_golem_sheet_gives_the_same_golem():
    sheet, _ = creature.clean({"type": "golem", "seed": 9})
    assert creature.layout(sheet) == creature.layout(sheet)


def test_a_werewolf_is_a_species_of_the_people_path_with_a_wolfs_head():
    assert creature.type_of("a werewolf") is None and "werewolf" not in creature.PRESETS
    sheet, _ = character.clean({"species": "werewolf"})
    look = character.look(sheet)
    beast = look["beast"]
    assert look["skin_look"] == {"fur": 1.0}
    # a wolf's head: skin, eyes, teeth, a tongue, and the dark of the nose, the lips and the ears' insides
    assert {p["part"] for p in beast["prims"]} == {"body", "eyes", "teeth", "mouth", "dark"}
    assert sum(p["part"] == "teeth" for p in beast["prims"]) == 14          # four canines, six cheek teeth, four front teeth
    assert abs(sum(v * v for v in beast["forward"]) - 1) < 1e-9 and beast["forward"][1] < 0
    assert "beast" not in character.look(character.clean({"species": "goblin"})[0])
