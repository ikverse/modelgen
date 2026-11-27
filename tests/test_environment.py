"""The environment path (OBJECTS_PLAN.md, Stage 2): cleaning, layout and checks, all without Blender.
The hardest cases are built and judged with `python -m modelgen.tools.kit_samples --path environment`."""

import json
from pathlib import Path

import numpy as np
import pytest

from modelgen import paths
from modelgen.bpy_lib import nature, terrain
from modelgen.paths import SheetError
from modelgen.paths import environment as env

SHEETS = Path(__file__).parent / "fixtures" / "sheets"


def _fixture(name):
    return json.loads((SHEETS / f"environment_{name}.json").read_text(encoding="utf-8"))


def _layout(raw):
    sheet, assumed = env.clean(raw)
    return sheet, assumed, terrain.layout(dict(sheet, detail="full"))


def test_path_is_registered_for_scene_words():
    path = paths.get("environment")
    assert path is not None and path.family == "scene" and path.sheet_key == "scene"
    from modelgen import families
    assert families.guess("a forest with a river") == "scene"


def test_clean_keeps_numbers_in_real_ranges():
    sheet, assumed = env.clean({"size": [1000, 5], "terrain": {"kind": "hills", "relief": 500},
                                "routes": [{"kind": "street", "points": [[-5, 0], [5, 0]], "width": 20}]})
    assert sheet["size"] == [400.0, 20.0]
    assert sheet["terrain"]["relief"] == 60.0
    assert sheet["routes"][0]["width"] == 7.4
    assert any("kept to" in a for a in assumed)


@pytest.mark.parametrize("raw, field", [
    ({"style": "oil painting"}, "style"),
    ({"routes": [{"kind": "street", "points": [[0, 0]]}]}, "route 1"),
    ({"zones": [{"kind": "lawn"}]}, "zone 1"),
    ({"items": [{"kind": "rollercoaster", "at": [0, 0]}]}, "item 1"),
    ({"zones": [{"kind": "woodland", "at": [0, 0], "size": [10, 10], "scatter": [{"what": "baobab"}]}]}, "scatter"),
])
def test_clean_names_the_field_it_cannot_build(raw, field):
    with pytest.raises(SheetError, match=field):
        env.clean(raw)


def test_a_route_over_a_river_gets_a_bridge_and_the_river_runs_downhill():
    sheet, assumed, L = _layout(_fixture("hillside_village"))
    bridges = [it for it in sheet["items"] if it["kind"] == "bridge"]
    assert len(bridges) == 1 and bridges[0]["style"] == "stone_arch"
    for r in L.rivers:
        assert np.all(np.diff(r["level"]) <= 1e-9)
        d = terrain.nearest_on_line(L.X, L.Y, r["points"], r["s"])[0]
        channel = d <= r["width"] / 2 - 0.5
        lv = L.water_level_at(L.X[channel], L.Y[channel])
        assert np.all(L.H[channel] <= lv - 0.3 + 1e-6)  # the bed is at least 0.3 m under the water
    span = L.routes[0]["spans"][0]
    assert span["deck"] >= span["water"] + terrain.BRIDGE_CLEAR


def test_a_playground_gets_its_pieces_its_surface_and_its_railing():
    sheet, assumed, L = _layout(_fixture("playground"))
    kinds = {it["kind"] for it in sheet["items"]}
    assert set(env.PLAY) <= kinds
    assert any(f["style"] == "railing" for f in sheet["fences"])
    assert any(z["kind"] == "playground" and z["level"] is not None for z in L.zones)


def test_nothing_is_placed_on_a_route_or_in_water_or_too_close():
    sheet, _, L = _layout(_fixture("hillside_village"))
    F = nature._Fields(L)
    for p in L.placements:
        if p["kind"] in ("tree", "bush", "rock", "grass", "flower"):
            x, y = p["at"]
            assert F.at(F.route, x, y) > 0.0, p
            assert F.at(F.water, x, y) > 0.0, p
            assert F.at(F.build, x, y) > 0.0, p
    trees = np.array([p["at"] for p in L.placements if p["kind"] == "tree"])
    d = np.sqrt(((trees[:, None] - trees[None]) ** 2).sum(-1))
    np.fill_diagonal(d, np.inf)
    nn = d.min(axis=1)
    assert nn.min() >= 3.9  # big trees keep 4 m or more apart
    assert nn.std() / nn.mean() > 0.15  # and are not on a grid


def test_trees_grow_a_branched_crown_of_many_leaf_masses():
    spec = env._species()["oak"]
    tree = nature.grow_tree(spec, 15.0, 3)
    chains, keep = nature.chains(tree, 60)
    assert len(chains) >= 5
    cl = nature.clusters(tree, spec, keep, np.random.default_rng(1), 34, 12)
    assert len(cl) >= 12
    top = tree["nodes"][:, 2].max()
    assert 0.85 * 15 <= top <= 1.05 * 15
    assert tree["radius"][0] * 2 == pytest.approx(spec["trunk"] * (15 / 16) ** 0.8, rel=0.01)


def test_scripts_are_python_and_name_every_piece_once():
    sheet, _ = env.clean(_fixture("hillside_village"))
    code = env.scripts(sheet)
    for rel, text in code.items():
        compile(text, rel, "exec")
    parts = [r for r in code if r.startswith("parts/")]
    assert "parts/ground.py" in parts and "parts/water.py" in parts and "parts/bridges.py" in parts
    # every building and every other path's model: its own parts under its slot, its own assembly and materials
    assert [b["path"] for b in sheet["buildings"]] == ["building"] * 8 + ["vehicle", "prop"]
    for i, b in enumerate(sheet["buildings"]):
        own = [r for r in parts if r.startswith(f"parts/building_{i}_")]
        assert len(own) >= 1 and f"placed/building_{i}/assembly.py" in code and f"placed/building_{i}/materials.py" in code
    assert "parts/building_0_walls.py" in code and "parts/building_0_roof.py" in code
    assert any(r.startswith("parts/building_8_wheel") for r in parts)  # the tractor's wheels
    assert len(parts) == len(set(parts))


def test_checks_catch_a_floating_bench_and_a_lake_too_high():
    sheet, _ = env.clean(_fixture("playground"))
    row = {"name": "b", "mesh": "prop_bench", "kind": "prop", "what": "bench", "at": [0, -10], "rotation_deg": 0,
           "scale": 1.0, "radius": 0.9, "height": 0.82, "base_z": 1.1, "ground_centre": 1.0, "ground_spread": 0.0,
           "gap": 0.1, "sink_share": 0.0}
    report = {"placed": [row], "buildings": [], "trees": {}, "pieces": {}, "route_gaps": [0.005], "rivers": [],
              "lakes": [{"at": [0, 0], "level": 2.0, "highest_ground_inside": 2.4}], "coverage": 0.2,
              "ground": {"closed_sides": True}, "styles": ["realistic"], "unique_triangles": 1000, "objects": 3,
              "meshes": 3}
    g = env.checks(sheet, {}, report)
    assert not g["on_the_ground"]["pass"]
    assert not g["water_runs_down"]["pass"]
    assert not g["layers_apart"]["pass"]
    assert g["closed_edges"]["pass"]


def test_height_image_is_16_bit_at_513():
    sheet, _ = env.clean(_fixture("playground"))
    h, c, step = terrain.height_image(dict(sheet, detail="full"))
    assert h.dtype == np.uint16 and h.shape == (513, 513) and c.shape == (513, 513, 3) and step > 0


def test_a_scene_is_lit_by_the_rigs_outdoor_studio_not_by_stand_in_objects():
    from modelgen import families
    assert families.studio("scene") == "outdoor"
    source = Path(terrain.__file__).read_text(encoding="utf-8")
    assert "_mg_backdrop" not in source and "_mg_key" not in source  # the rig owns the sun and has no backdrop outdoors


@pytest.mark.blender
def test_the_village_builds_with_real_houses_a_tractor_and_a_crate_and_passes_every_check(tmp_path):
    from modelgen.tools import kit_samples
    made = kit_samples.run_sheet(env.PATH, _fixture("hillside_village"), tmp_path / "village")
    assert made["error"] is None and made["ok"], made.get("error") or made["failing"]
    report = json.loads((tmp_path / "village" / "path_report.json").read_text(encoding="utf-8"))
    assert report["unique_triangles"] <= env.TRIANGLES

    slots = json.loads((tmp_path / "village" / "placed" / "building_0" / "path_report.json").read_text(encoding="utf-8"))
    assert slots  # the house's own assembly ran and left its own report beside its scripts
    # every house stands level on its pad, the tractor on the lane
    assert len(report["buildings"]) == 10 and all(b["spread"] < 0.3 for b in report["buildings"])
    # the game files: written well inside one Blender step's time limit (copies are baked once per
    # mesh), within the scene's triangle limit, the copies still sharing their meshes, the ground's
    # colours kept
    import struct
    import time
    from modelgen import config
    from modelgen.tools import blender
    started = time.monotonic()
    result = blender.run_job([blender.game_step(tmp_path / "game", "village", env.TRIANGLES, (0.5,))],
                             open_blend=tmp_path / "village" / "model.blend", timeout=600)
    assert result.ok, result.traceback or result.stdout[-2000:]
    assert time.monotonic() - started < 0.6 * float(config.get("blender", "timeout_s", 600))
    game = result.outputs["game"]
    assert game["triangles"]["game"] <= env.TRIANGLES
    raw = Path(game["files"]["game"]).read_bytes()
    doc = json.loads(raw[20:20 + struct.unpack("<I", raw[12:16])[0]])
    nodes = [n for n in doc["nodes"] if "mesh" in n]
    assert len(nodes) > 500 and len(doc["meshes"]) < 100 and len(raw) < 40e6
    ground = doc["meshes"][next(n["mesh"] for n in nodes if n["name"] == "ground")]
    assert "COLOR_0" in ground["primitives"][0]["attributes"]


@pytest.mark.blender
def test_the_playground_builds_and_passes_every_check_in_daylight(tmp_path):
    from modelgen.tools import kit_samples
    made = kit_samples.run_sheet(env.PATH, _fixture("playground"), tmp_path / "playground")
    assert made["error"] is None and made["ok"], made.get("error") or made["failing"]
    assert made["images"] and all(Path(p).is_file() for p in made["images"])


def test_a_building_with_only_a_size_is_a_house_in_the_scenes_one_style():
    sheet, assumed = env.clean(_fixture("hillside_village"))
    houses = [b for b in sheet["buildings"] if b["path"] == "building"]
    assert {b["sheet"]["type"] for b in houses} == {"house"} and len({b["sheet"]["style"] for b in houses}) == 1
    assert sheet["building_style"] == houses[0]["sheet"]["style"] and any("one style" in a for a in assumed)
    assert len({json.dumps(b["sheet"], sort_keys=True) for b in houses}) > 1  # not eight copies of one house
    for b, raw in zip(houses, _fixture("hillside_village")["buildings"]):
        assert abs(b["size"][0] - raw["size"][0]) <= 2.5 and abs(b["size"][1] - raw["size"][1]) <= 2.5  # eaves and steps
    assert env.clean(sheet)[0] == sheet  # a cleaned sheet cleans to itself
    church = dict(_fixture("playground"), buildings=[{"at": [0, 0], "sheet": {"type": "church", "style": "georgian"}}])
    made = env.clean(church)[0]["buildings"][0]
    assert made["sheet"]["type"] == "church" and made["size"][2] > 10


@pytest.mark.parametrize("item, field", [
    ({"path": "spaceship", "sheet": {"type": "x"}, "at": [0, 0]}, "path must be one of"),
    ({"path": "vehicle", "at": [0, 0]}, "own sheet"),
    ({"path": "vehicle", "sheet": {"type": "no_such_vehicle"}, "at": [0, 0]}, "vehicle sheet"),
])
def test_an_item_from_another_path_is_cleaned_by_that_path(item, field):
    raw = _fixture("playground")
    with pytest.raises(SheetError) as err:
        env.clean(dict(raw, items=list(raw.get("items") or []) + [item]))
    assert field in str(err.value)
    crates = [{"path": "prop", "sheet": {"type": "crate"}, "at": [i, 0]} for i in range(7)]
    with pytest.raises(SheetError) as err:
        env.clean(dict(raw, items=crates))
    assert "at most 6" in str(err.value)
