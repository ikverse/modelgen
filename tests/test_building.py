"""The building path (OBJECTS_PLAN.md, Stage 1), without Blender: the sheet cleaned against real
ranges, the type's must-haves added, the layout's pieces all closed solids once welded, the scripts
written, and the checks judging made-up reports."""

import json
from pathlib import Path

import pytest

from modelgen import families, paths
from modelgen.bpy_lib import building as geo
from modelgen.paths import SheetError
from modelgen.tools import building as tb

SHEETS = Path(__file__).parent / "fixtures" / "sheets"
FIXTURES = sorted(SHEETS.glob("building_*.json"))


def built(raw, detail="full"):
    sheet, assumed = tb.clean(raw)
    parts, facts = tb.layout(sheet, detail)
    return sheet, assumed, parts, facts


def welded_open_edges(parts):
    return {name: geo.open_edges(geo.geometry(items)) for name, items in parts.items()}


@pytest.mark.parametrize("file", FIXTURES, ids=lambda f: f.stem)
def test_the_hardest_cases_are_closed_solids_within_the_limit(file):
    sheet, _, parts, facts = built(json.loads(file.read_text(encoding="utf-8")))
    assert welded_open_edges(parts) == {n: 0 for n in parts}
    assert sum(facts["triangles"].values()) <= tb.TRIANGLES
    assert abs(facts["min_z"]) < 1e-4
    found = tb.checks(sheet, {"bbox": {"size": facts["size"]}, "parts": []}, facts)
    failing = {k: g["detail"] for k, g in found.items() if k != "warnings" and not g["pass"]}
    assert failing == {}


def test_the_path_is_registered_and_found_by_its_words():
    path = paths.get("building")
    assert path is not None and path.family == "building" and not hasattr(path, "rubric")  # judged by the one critic
    assert families.guess("a Mamluk mosque with a dome and one minaret") == "building"
    assert families.guess("an Amsterdam canal house") == "building"
    kinds = path.catalogue()
    assert "mosque" in kinds["types"] and "dutch_canal" in kinds["styles"]


@pytest.mark.parametrize("kind,need", [
    ("mosque", {"dome", "minaret"}), ("lighthouse", {"lantern"}), ("windmill", {"sails"}),
    ("pagoda", {"finial"}),
])
def test_a_type_gets_its_landmarks_when_the_sheet_leaves_them_out(kind, need):
    sheet, assumed, parts, facts = built({"type": kind, "seed": 4})
    assert need <= {lm["kind"] for lm in sheet["landmarks"]}
    assert need <= set(facts["landmarks"])


def test_a_church_gets_its_tower_and_spire_and_a_castle_its_corner_towers():
    church, _, _, facts = built({"type": "church", "style": "victorian", "seed": 2})
    tower = next(m for m in church["masses"] if m["role"] == "tower")
    nave = next(m for m in church["masses"] if m["role"] == "main")
    assert tower["roof"]["kind"] == "spire"
    t_h, n_h = tb._height(tower), tb._height(nave)
    assert 2.0 * n_h - 1e-6 <= t_h <= 3.0 * n_h + 1e-6
    assert 1.0 * t_h - 1e-6 <= tower["roof"]["height"] <= 1.5 * t_h + 1e-6
    castle, _, _, facts = built({"type": "castle", "seed": 2})
    assert sum(1 for m in castle["masses"] if m["shape"] == "circle") == 4
    assert castle["features"]["battlements"]


def test_the_cleaner_holds_numbers_to_real_ranges_and_says_so():
    raw = {"type": "house", "style": "georgian", "seed": 1,
           "masses": [{"name": "main", "size": [10, 8], "storeys": 2, "storey_height": 5.0,
                       "roof": {"kind": "gable", "pitch": 80}}],
           "materials": {"glass": "#e0e0e0"}}
    sheet, assumed = tb.clean(raw)
    m = sheet["masses"][0]
    assert m["storey_height"] == 3.2
    assert m["roof"]["pitch"] == 40
    assert tb._luma(sheet["materials"]["glass"]["color"]) < 0.12
    assert any("storey height" in a for a in assumed) and any("glass" in a for a in assumed)


def test_ratios_of_the_round_landmarks():
    sheet, _ = tb.clean({"type": "mosque", "seed": 3, "landmarks": [
        {"kind": "minaret", "width": 3.0, "height": 60}, {"kind": "dome", "width": 10, "drum": 9}]})
    minaret = next(lm for lm in sheet["landmarks"] if lm["kind"] == "minaret")
    dome = next(lm for lm in sheet["landmarks"] if lm["kind"] == "dome")
    assert minaret["height"] == 24.0          # 8 times its width at most
    assert dome["drum"] == pytest.approx(0.4 * dome["width"])
    light, _ = tb.clean({"type": "lighthouse", "seed": 1, "width": 6})
    shaft = light["masses"][0]
    assert 24 - 1e-6 <= tb._height(shaft) <= 36 + 1e-6 and 0.5 <= shaft["taper"] <= 0.65
    pagoda, _ = tb.clean({"type": "pagoda", "seed": 1, "storeys": 4})
    tiers = [m for m in pagoda["masses"] if m["role"] == "tier"]
    assert len(tiers) in (3, 5, 7)
    for a, b in zip(tiers, tiers[1:]):
        assert 0.8 - 1e-6 <= b["size"][0] / a["size"][0] <= 0.9 + 1e-6
        assert b["base"] > a["base"] + tb._height(a)


@pytest.mark.parametrize("raw,field", [
    ({"type": "spaceship"}, "type"), ({"type": "house", "style": "klingon"}, "style"),
    ({"type": "house", "plan": "zigzag"}, "plan"), ({"type": "house", "masses": "big"}, "masses"),
    ({"type": "house", "facades": {"main": {"front": {"ground": "moat"}}}}, "ground"),
    ({"type": "house", "materials": {"wall": {"color": "red"}}}, "color"),
    ({"type": "house", "features": {"helipad": True}}, "features"),
])
def test_a_bad_sheet_names_its_field(raw, field):
    with pytest.raises(SheetError, match=field):
        tb.clean(raw)


def test_wings_that_meet_share_no_wall():
    sheet, _, parts, facts = built(json.loads((SHEETS / "building_corner_shop.json").read_text(encoding="utf-8")))
    main = next(m for m in sheet["masses"] if m["name"] == "main")
    wing = next(m for m in sheet["masses"] if m["name"] == "wing")
    back = [w for w in facts["walls"] if w["mass"] == "main" and w["side"] == "back"]
    assert back and back[0]["length"] == pytest.approx(main["size"][0] - wing["size"][0])
    assert not [w for w in facts["walls"] if w["mass"] == "wing" and w["side"] == "front"]
    shop = [w for w in facts["windows"] if w["kind"] == "shop"]
    assert {w["side"] for w in shop} == {"front", "right"}   # the corner shop's two street sides


def test_windows_line_up_and_sit_in_reveals():
    _, _, _, facts = built({"type": "apartment_block", "style": "georgian", "seed": 5})
    cols = {}
    for w in facts["windows"]:
        cols.setdefault((w["mass"], w["side"], w["run"], w["bay"]), set()).add(round(w["uc"], 4))
        assert w["reveal"] >= 0.08 and w["setback"] > 0.05
    assert all(len(v) == 1 for v in cols.values())


def test_two_seeds_give_two_buildings_and_the_same_seed_the_same():
    a, _ = tb.clean({"type": "house", "seed": 1})
    b, _ = tb.clean({"type": "house", "seed": 2})
    c, _ = tb.clean({"type": "house", "seed": 1})
    assert a != b and a == c


def test_the_scripts_compile_and_name_every_part():
    sheet, _ = tb.clean(json.loads((SHEETS / "building_mosque.json").read_text(encoding="utf-8")))
    code = tb.scripts(sheet)
    assert {"assembly.py", "materials.py"} <= set(code)
    assert {"parts/walls.py", "parts/windows.py", "parts/landmarks.py", "parts/roof.py"} <= set(code)
    for rel, text in code.items():
        compile(text, rel, "exec")
    names = [e["name"] for e in tb.plan_entries(sheet)]
    assert sorted(names) == sorted(rel[len("parts/"):-3] for rel in code if rel.startswith("parts/"))


def test_a_background_building_is_cheaper_and_still_closed():
    raw = json.loads((SHEETS / "building_corner_shop.json").read_text(encoding="utf-8"))
    _, _, full, ff = built(raw)
    _, _, far, fb = built(raw, "background")
    assert sum(fb["triangles"].values()) < sum(ff["triangles"].values())
    assert welded_open_edges(far) == {n: 0 for n in far}
    code = paths.build("building", raw, "background")
    assert "assembly.py" in code and any(k.startswith("parts/") for k in code)


def test_a_far_building_for_a_scene_is_a_fraction_of_the_triangles_and_still_closed():
    """One of many in a scene: plain walls, flat dark panels for windows and doors."""
    raw = json.loads((SHEETS / "building_corner_shop.json").read_text(encoding="utf-8"))
    _, _, back, fb = built(raw, "background")
    _, _, far, ff = built(raw, "far")
    assert sum(ff["triangles"].values()) < 0.4 * sum(fb["triangles"].values())
    assert welded_open_edges(far) == {n: 0 for n in far}
    assert ff["triangles"]["windows"] > 0 and ff["triangles"]["doors"] > 0  # still has its openings
    assert abs(ff["size"][0] - fb["size"][0]) < 0.5 and abs(ff["size"][2] - fb["size"][2]) < 1.5


def test_the_checks_fail_a_blank_wall_and_a_missing_door():
    sheet, _, _, facts = built({"type": "house", "style": "georgian", "seed": 3})
    bad = json.loads(json.dumps(facts))
    bad["walls"][0]["openings"] = 0
    bad["doors"] = []
    found = tb.checks(sheet, {"bbox": {"size": facts["size"]}, "parts": []}, bad)
    assert not found["openings_on_walls"]["pass"] and not found["front_door"]["pass"]
    assert not tb.checks(sheet, {}, {})["building_report"]["pass"]


def test_a_slab_with_a_diagonal_pinch_is_filled_and_closed():
    mesh = geo.Mesh()
    geo.add_slab(mesh, {"f": {"o": [0, 0, 0], "u": [1, 0], "n": [0, -1]}, "us": [0, 1, 2], "zs": [0, 1, 2],
                        "cells": ["w.", ".w"], "din": 0.3, "dout": 0.0})
    assert geo.open_edges(mesh) == 0


def test_arched_outlines_keep_their_point_count():
    for shape in ("round", "pointed", "segmental"):
        outer = tb.outline(shape, 0.0, 1.2, 0.0, 2.0, 8)
        inner = tb.outline(shape, 0.07, 1.13, 0.07, 1.93, 8)
        assert len(outer) == len(inner) == 11
        assert max(z for _, z in outer) == pytest.approx(2.0, abs=1e-6)


# --- second pass: bay windows, cut corners, surrounds and cornices, the triangle budget by side ---

def test_a_cut_corner_gets_its_own_wall_and_the_corner_shop_its_door_there():
    sheet, assumed, parts, facts = built(json.loads((SHEETS / "building_corner_shop.json").read_text(encoding="utf-8")))
    main = next(m for m in sheet["masses"] if m["name"] == "main")
    assert main["cut_corners"] == {"front_right": 2.0}
    assert main["roof"]["kind"] != "gable"          # a gable cannot turn over a cut corner
    assert any(d["side"] == "cut_front_right" for d in facts["doors"])
    assert welded_open_edges(parts) == {n: 0 for n in parts}
    lay = tb.Layout(sheet).run()
    m = lay.by["main"]
    # the cut corner is outside the mass, its wall's middle inside
    assert not m.contains(m.cx + m.w / 2 - 0.3, m.cy - m.d / 2 + 0.3)
    assert m.contains(m.cx + m.w / 2 - 1.5, m.cy - m.d / 2 + 1.5)


def test_cut_corners_on_any_corner_stay_closed():
    for corners in (["front_left"], ["back_right", "back_left"], ["front_left", "front_right", "back_left", "back_right"]):
        for roof in ("flat", "hip", "mansard"):
            sheet, _, parts, facts = built({"type": "house", "style": "georgian", "seed": 3, "masses": [
                {"name": "main", "size": [12, 10], "storeys": 2, "roof": {"kind": roof}, "cut_corners": corners}]})
            assert welded_open_edges(parts) == {n: 0 for n in parts}, (corners, roof)
            assert {f"cut_{c}" for c in corners} <= {w["side"] for w in facts["walls"]}


def test_a_victorian_front_gets_a_bay_window_and_a_shop_an_oriel_above_its_front():
    terrace, _, parts, facts = built(json.loads((SHEETS / "building_victorian_terrace.json").read_text(encoding="utf-8")))
    spec = terrace["facades"]["main"]["front"]["bay_windows"]
    assert spec and spec[0]["floors"][0] == 0 and facts["bay_windows"] == 1
    assert terrace["masses"][0]["roof"]["ridge"] == "x"        # a terrace's ridge runs along the street
    shop, _ = tb.clean(json.loads((SHEETS / "building_corner_shop.json").read_text(encoding="utf-8")))
    assert shop["facades"]["main"]["front"]["bay_windows"][0]["floors"][0] >= 1
    assert welded_open_edges(parts) == {n: 0 for n in parts}
    with pytest.raises(SheetError, match="bay window"):
        tb.clean({"type": "house", "facades": {"main": {"front": {"bay_windows": [{"shape": "round"}]}}}})


def test_surrounds_and_moulded_cornices_by_style():
    georgian, _, gparts, _ = built({"type": "house", "style": "georgian", "seed": 4, "masses": [
        {"name": "main", "size": [12, 9], "storeys": 3, "roof": {"kind": "flat", "parapet": 0.6}}]})
    trims = gparts["trim"]
    assert any(it["k"] == "prism" and it.get("m0") == 1.0 for it in trims)       # the cornice, mitred round the corner
    assert sum(1 for it in gparts["windows"] if it["k"] == "ring" and it["slot"] == "trim") > 5   # architraves
    modern, _, mparts, _ = built({"type": "house", "style": "modern", "seed": 4})
    assert not any(it["k"] == "ring" and it["slot"] == "trim" for it in mparts["windows"])
    assert welded_open_edges(gparts) == {n: 0 for n in gparts}


def test_the_budget_cuts_the_back_before_the_street_front():
    sheet, _, parts, facts = built(json.loads((SHEETS / "building_mosque.json").read_text(encoding="utf-8")))
    assert sum(facts["triangles"].values()) <= tb.TRIANGLES
    cut = " ".join(facts["simplified"])
    assert "hall back" in cut and "hall front" not in cut
    front_lattice = [w for w in parts["windows"] if w["k"] == "box"]
    assert front_lattice                                  # the front keeps its glazing bars in the mesh
