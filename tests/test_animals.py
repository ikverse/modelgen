"""Animals: the routing words, picking the closest pack animal, the four-legged sheet, the animal
checks, the animal step in the pipeline, and (with Blender) the two hardest builds: a recoloured
horse from the pack and a rhino on the experimental four-legged skeleton."""

import asyncio
import json

import pytest

from modelgen import config, db, families, pipeline
from modelgen.tools import animals, checks

RHINO = {"species": "white rhinoceros", "shoulder_height": 1.75, "body_length": 2.6, "body_depth": 1.05,
         "body_width": 1.2, "hip_height": 1.65, "neck_length": 0.4, "neck_raise_deg": 5, "neck_thickness": 0.8,
         "head_length": 0.85, "head_depth": 0.5, "head_width": 0.45, "snout": 0.45, "snout_taper": 0.8,
         "head_drop_deg": 35, "legs": {"type": "pillar", "upper_thickness": 0.19, "lower_thickness": 0.11,
                                       "foot_size": 0.14},
         "tail": {"length": 0.6, "thickness": 0.04, "tuft": True}, "ears": {"length": 0.2, "width": 0.12},
         "horns": [{"place": "nose", "length": 0.6, "base": 0.12, "curve_deg": 25, "forward": 0.92},
                   {"place": "nose", "length": 0.25, "base": 0.09, "curve_deg": 10, "forward": 0.6}],
         "colours": {"body": "#8d8478", "horns": "#8a7f6e", "feet": "#6b645a", "eyes": "#111111"}}


def _glb(path):
    data = path.read_bytes()
    return json.loads(data[20:20 + int.from_bytes(data[12:16], "little")])


@pytest.mark.parametrize("text, animal", [
    ("a horse", True), ("a black cat", True), ("a rhino", True), ("a cartoon dog", True), ("a T-Rex", True),
    ("a horse statue", False), ("a toy dog", False), ("a robot dog", False), ("a dog bed", False),
    ("a fish tank", False), ("a man riding a horse", False), ("a farm with cows", False), ("a cowboy", False),
    ("a horseshoe", False), ("a baseball bat", False), ("a computer mouse", False), ("a kid", False)])
def test_animal_words_find_real_animals_only(text, animal):
    assert families.animal_word(text) is animal


def test_four_legged_is_the_last_animal_named_and_guess_is_unchanged():
    assert families.four_legged("a rhino") and families.four_legged("a black cat")
    assert not families.four_legged("a bald eagle") and not families.four_legged("a shark")
    assert families.guess("a cartoon dog") == "character" and families.budget("animal") == 20000


def test_pick_takes_the_closest_pack_animal():
    assert animals.pick("a white horse")["entry"]["id"] == "quaternius_animals/White_Horse"
    assert animals.pick("a dog chasing a fox")["entry"]["id"] == "quaternius_animals/Fox"   # the last word wins
    pony = animals.pick("a little pony")
    assert pony["entry"]["id"] == "quaternius_animals/Horse" and pony["height"] == 1.45
    got = animals.pick("a reindeer")
    assert got["entry"]["id"] == "quaternius_animals/Stag" and "quaternius_animals/Deer" in got["candidates"]
    assert animals.pick("a rhino") is None and animals.pick("a cat") is None


def test_every_pack_animal_is_here_with_its_clips():
    rows = {r["id"]: r for r in json.loads(animals.CATALOG.read_text(encoding="utf-8"))}
    for a in animals.ANIMALS:
        assert animals.available(a), a["id"]
        assert rows[a["id"]]["clips"], a["id"]
    assert {"Walk", "Gallop", "Idle"} <= set(rows["quaternius_animals/Horse"]["clips"])
    assert "Walk" in rows["quaternius_dinosaurs/T_Rex"]["clips"]   # "TRex_Walk" named plainly


def test_plan_recolours_unless_the_animal_already_is_that_colour():
    black = animals.plan("a black horse", animals.by_id("quaternius_animals/Horse"))
    assert black["colour_name"] == "black" and black["size"] == {"height": 2.1}
    white = animals.plan("a white horse", animals.by_id("quaternius_animals/White_Horse"))
    assert white["colour"] is None
    assert animals.plan("a horse 1.8 m tall", animals.by_id("quaternius_animals/Horse"))["size"] == {"height": 1.8}
    whale = animals.plan("a whale", animals.by_id("quaternius_fish/Whale"))
    assert whale["size"] == {"length": 14.0} and "14 m long" in animals.describe(whale)
    bigger = animals.changed(black, "make it bigger and red")
    assert bigger["size"] == {"height": 2.625} and bigger["colour_name"] == "red"


def test_the_four_legged_sheet_is_checked_and_completed():
    sheet, assumed = animals.clean_sheet(RHINO)
    assert sheet["legs"]["type"] == "pillar" and len(sheet["horns"]) == 2 and sheet["clips"] == ["Idle", "Walk"]
    assert any(a.startswith("hump") for a in assumed) and sheet["colours"]["belly"] is None
    for bad, field in [({**RHINO, "species": ""}, "species"), ({**RHINO, "shoulder_height": 9}, "shoulder_height"),
                       ({**RHINO, "body_length": 0.2}, "body_length"),
                       ({**RHINO, "horns": [{"place": "tail", "length": 0.3}]}, "horns[0].place"),
                       ({**RHINO, "legs": {"type": "wings"}}, "legs.type")]:
        with pytest.raises(animals.SheetError, match=field.replace("[", r"\[").replace("]", r"\]")):
            animals.clean_sheet(bad)


def test_the_trunk_must_be_wide_enough_for_the_weight():
    sheet, _ = animals.clean_sheet({**RHINO, "weight_kg": 2200})
    assert sheet["weight_kg"] == 2200 and animals.clean_sheet(RHINO)[0]["weight_kg"] is None
    narrow = {**RHINO, "weight_kg": 2200, "body_width": 0.8, "body_depth": 0.85}   # a lanky rhino
    with pytest.raises(animals.SheetError, match=r"body_width 0.8 m and body_depth 0.85 m are too thin") as err:
        animals.clean_sheet(narrow)
    assert "about body_width 1.0" in str(err.value)
    with pytest.raises(animals.SheetError, match="too thick"):
        animals.clean_sheet({**RHINO, "weight_kg": 900})
    assert "weight_kg" in animals.sheet_schema()


def test_animal_checks_hold_size_floor_skin_and_feet():
    made = {"height": 2.1, "width": 0.6, "length": 2.5, "ground": 0.0, "bones": 50, "clips": [{"name": "Walk"}],
            "unweighted": {"horse": 0}, "max_influences": 4, "triangles": 2182}
    assert checks.animal_checks(made, {"height": 2.1}, 20000)["passed"]
    out = checks.animal_checks({**made, "height": 2.4, "stretch": {"Walk": 3.9}, "feet": {"front_L": 0.08}},
                               {"height": 2.1}, 20000)
    failing = {k for k, g in out["gates"].items() if not g["pass"]}
    assert failing == {"correct_size", "skin_follows", "feet_planted"}


def test_the_pipeline_routes_animals(monkeypatch):
    made = []

    async def run_animal(project, plan, candidates):
        made.append(("pack", plan["asset"], candidates))
        return {"ok": True}

    async def run_quadruped(project, sheet, assumed, notes=""):
        made.append(("legs", sheet["species"], None))
        return {"ok": True}

    async def designer(project, text, before=None):
        return {"sheet": animals.clean_sheet(RHINO)[0], "assumed": [], "notes": ""}

    async def cast(project, text, hits):
        assert all("entry" in h for h in hits)
        return []

    monkeypatch.setattr(pipeline, "_run_animal", run_animal)
    monkeypatch.setattr(pipeline, "_run_quadruped", run_quadruped)
    monkeypatch.setattr(pipeline, "_animal_designer", designer)
    monkeypatch.setattr(pipeline, "_cast", cast)
    for text in ("a white horse", "a dog bed", "a rhino", "a horse made from scratch"):
        proj = db.create_project(text, text)
        asyncio.run(pipeline._try_animal(proj["name"], text, None, False))
    assert [m[:2] for m in made] == [("pack", "quaternius_animals/White_Horse")]   # rhino: four_legged is off
    real = config.get
    monkeypatch.setattr(config, "get", lambda s, k, d=None: True if (s, k) == ("animals", "four_legged")
                        else real(s, k, d))
    proj = db.create_project("a rhino 2", "a rhino")
    asyncio.run(pipeline._try_animal(proj["name"], "a rhino", None, False))
    assert made[-1][:2] == ("legs", "white rhinoceros")


@pytest.mark.blender
def test_a_black_horse_from_the_pack_exports_its_clips():
    proj = db.create_project("a black horse", "a black horse")
    out = asyncio.run(pipeline._try_animal(proj["name"], "a black horse", None, False))
    folder = pipeline.version_dir(proj["name"], out["version"])
    found = json.loads((folder / "checks.json").read_text(encoding="utf-8"))
    assert out["ok"] and out["animal"] and found["passed"], found["gates"]
    made = json.loads((folder / "animal.json").read_text(encoding="utf-8"))
    assert made["recoloured"] and made["height"] == pytest.approx(2.1, abs=0.01) and made["turned_deg"] == 0
    for path in (folder / "game" / f"{proj['name']}_game.glb", folder / "exports" / f"{proj['name']}.glb"):
        gltf = _glb(path)
        names = {a["name"] for a in gltf["animations"]}
        assert {"Walk", "Gallop", "Idle", "Eating"} <= names and len(names) == 13, names
        assert gltf["skins"]
    assert (folder / "exports" / f"{proj['name']}.fbx").is_file()
    assert (folder / "renders" / "sheet_clips.jpg").is_file() and (folder / "renders" / "sheet_turntable.jpg").is_file()
    assert pipeline.ready_made(proj["name"], out["version"])


@pytest.mark.blender
def test_a_rhino_on_the_four_legged_skeleton_walks_with_planted_feet():
    sheet, assumed = animals.clean_sheet(RHINO)
    proj = db.create_project("a rhino", "a rhino")
    out = asyncio.run(pipeline._run_quadruped(proj["name"], sheet, assumed))
    folder = pipeline.version_dir(proj["name"], out["version"])
    found = json.loads((folder / "checks.json").read_text(encoding="utf-8"))
    gates = found["gates"]
    for gate in ("correct_size", "on_floor", "skeleton", "skinned", "triangles", "feet_planted", "skin_follows"):
        assert gates[gate]["pass"], (gate, gates[gate])
    made = json.loads((folder / "animal.json").read_text(encoding="utf-8"))
    assert max(made["stretch"].values()) < 2.0, made["stretch"]
    gltf = _glb(folder / "game" / f"{proj['name']}_game.glb")
    assert {a["name"] for a in gltf["animations"]} == {"Idle", "Walk"} and len(gltf["skins"][0]["joints"]) >= 30
    assert found["game"]["triangles"]["game"] <= 20000
    assert (folder / "renders" / "sheet_clips.jpg").is_file()
