"""The prop path (OBJECTS_PLAN.md, Stage 5): the types' real sizes, the cleaner keeping numbers to
them, the words that route a request here, the scripts it writes, its checks, and (with Blender) an
arming sword built for real."""

import json
from pathlib import Path

import pytest

from modelgen import families
from modelgen import paths as path_registry
from modelgen.paths import SheetError
from modelgen.tools import kit_samples
from modelgen.tools import prop as tp

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "sheets"


def path():
    found = path_registry.get("prop")
    assert found is not None
    return found


def test_the_path_makes_its_own_family_and_its_words_route_to_it():
    p = path()
    assert p.family == "prop" and p.sheet_key == "prop" and not p.before_library
    assert families.budget("prop") == tp.TRIANGLES
    for text in ("a knight's sword", "a battle axe", "a longbow", "a round shield", "a wizard staff", "a wooden crate",
                 "a treasure chest", "an oil drum", "a euro pallet", "a street sign", "a shop sign", "a traffic cone",
                 "a fire hydrant", "a sword for the knight"):
        assert path_registry.for_text(text, early=False) is p, text


def test_words_that_only_look_like_a_prop_stay_out():
    for text, family in (("a bow tie", "general"), ("a chest of drawers", "furniture"), ("a park bench", "general"),
                         ("a street lamp", "general"), ("an ice cream cone", "general"), ("a tree trunk", "general")):
        assert families.guess(text) == family, text
    assert families.guess("a barrel") == "prop" and families.guess("a wine bottle") == "container"
    assert path_registry.for_text("an oak barrel", early=False) is path_registry.get("prop")


def test_words_name_the_type():
    assert tp.type_of("a knight's sword") == "sword"
    assert tp.type_of("fire hydrant") == "hydrant"
    assert tp.type_of("oil_drum") == "oil_drum"
    assert tp.type_of("a teapot") is None


def test_every_usual_number_lies_inside_its_real_range():
    for typ, row in tp.TYPES.items():
        for kind, nums in row["kinds"].items():
            for key, (lo, mid, hi) in nums.items():
                assert lo <= mid <= hi, (typ, kind, key)


def test_an_arming_sword_has_its_real_sizes():
    nums = tp.TYPES["sword"]["kinds"]["arming"]
    assert nums["length"][1] == 0.91 and nums["blade"][1] == 0.74 and nums["guard"][1] == 0.20
    assert tp.TYPES["oil_drum"]["kinds"]["200_litre"]["diameter"][1] == 0.585
    assert tp.TYPES["pallet"]["kinds"]["euro"]["height"] == (0.144, 0.144, 0.144)


def test_a_number_outside_the_real_range_is_kept_to_it_and_said():
    sheet, assumed = tp.clean({"type": "sword", "kind": "arming", "length": 3})
    assert sheet["length"] == 0.98
    assert any("outside the real range" in a for a in assumed)


def test_missing_numbers_are_filled_and_the_seed_varies_them():
    a, assumed = tp.clean({"type": "barrel", "seed": 1})
    b, _ = tp.clean({"type": "barrel", "seed": 2})
    assert any(x.startswith("height") for x in assumed)
    assert a != b and a == tp.clean({"type": "barrel", "seed": 1})[0]


def test_a_bad_sheet_names_its_field():
    with pytest.raises(SheetError, match="type"):
        tp.clean({"type": "spaceship"})
    with pytest.raises(SheetError, match="kind"):
        tp.clean({"type": "sword", "kind": "lightsaber"})
    with pytest.raises(SheetError, match="colours.blade"):
        tp.clean({"type": "sword", "colours": {"blade": "silver"}})
    with pytest.raises(SheetError, match="length"):
        tp.clean({"type": "axe", "length": "long"})
    with pytest.raises(SheetError, match="style"):
        tp.clean({"type": "axe", "style": "steampunk"})


def test_every_type_lays_out_on_the_floor_and_writes_scripts_that_compile():
    for typ, row in tp.TYPES.items():
        for kind in row["kinds"]:
            for style in tp.STYLES:
                sheet, _ = tp.clean({"type": typ, "kind": kind, "style": style})
                lay = tp.layout(sheet)
                assert lay["roles"].get("foot"), (typ, kind)
                lo, hi = tp.extent(lay)
                assert abs(lo[2]) < 0.003, (typ, kind, lo)
                code = tp.scripts(sheet)
                assert {"assembly.py", "materials.py"} <= set(code)
                for rel, text in code.items():
                    compile(text, rel, "exec")
                used = {pc["slot"] for p in lay["parts"].values() for pc in p["pieces"]}
                assert used <= set(lay["paint"]), (typ, kind, used - set(lay["paint"]))


def test_a_euro_pallet_has_its_boards_and_nine_blocks():
    sheet, _ = tp.clean({"type": "pallet", "kind": "euro"})
    pieces = tp.layout(sheet)["parts"]["pallet"]["pieces"]
    assert sum(1 for p in pieces if p["slot"] == "block") == 9
    assert sum(1 for p in pieces if p["slot"] == "wood") == 11  # five deck boards, three cross boards, three runners
    assert tp.size(sheet) == pytest.approx((1.2, 0.8, 0.144), abs=1e-6)


def _report(lay):
    lo, hi = tp.extent(lay)
    parts = {}
    for name in lay["parts"]:
        plo, phi = tp.extent({"parts": {name: lay["parts"][name]}})
        parts[name] = {"lo": plo, "hi": phi, "slots": [], "volume": 1e-4, "triangles": 100,
                       "centroid": [(a + b) / 2 for a, b in zip(plo, phi)]}
    return {"parts": parts}, {"bbox": {"size": [h - l for l, h in zip(lo, hi)]}}


def test_the_checks_pass_a_true_build_and_name_what_is_wrong():
    sheet, _ = tp.clean({"type": "chest", "kind": "treasure"})
    lay = tp.layout(sheet)
    report, measure = _report(lay)
    found = tp.checks(sheet, measure, report)
    assert all(g["pass"] for k, g in found.items() if k != "warnings"), found
    report["parts"]["chest"]["lo"][2] = 0.05  # lifted off the floor
    assert not tp.checks(sheet, measure, report)["on_floor"]["pass"]
    report["parts"]["chest"]["triangles"] = 9000
    assert not tp.checks(sheet, measure, report)["triangles"]["pass"]


def test_a_sword_that_balances_at_the_tip_fails_its_balance_check():
    sheet, _ = tp.clean({"type": "sword", "kind": "arming"})
    lay = tp.layout(sheet)
    report, measure = _report(lay)
    for name, p in report["parts"].items():
        p["volume"] = 1e-4 if name == "blade" else 1e-9
    top = report["parts"]["blade"]["hi"][2]
    report["parts"]["blade"]["centroid"] = [0, 0, top - 0.05]
    found = tp.checks(sheet, measure, report)
    assert not found["balance"]["pass"] and "cm in front of the guard" in found["balance"]["detail"]


def test_a_fuller_is_cut_two_thirds_through_each_flat():
    ring = tp._blade_ring(0.5, 0.025, 0.003, 0.0055)
    plain = tp._blade_ring(0.5, 0.025, 0.003, 0.0)
    assert len(ring) == len(plain) == 12
    depth = 0.003 * 0.92 - min(abs(y) for x, y, z in ring if x == 0.0)
    assert depth == pytest.approx(0.003 * 0.59, rel=0.01)  # about 1.8 mm on a 6 mm blade: it shows
    assert min(abs(y) for x, y, z in plain if x == 0.0) == 0.003


def test_the_fixture_sheets_clean():
    files = sorted(FIXTURES.glob("prop_*.json"))
    assert {f.stem for f in files} >= {"prop_arming_sword", "prop_treasure_chest"}
    for f in files:
        tp.clean(json.loads(f.read_text()))


@pytest.mark.blender
def test_an_arming_sword_is_built_closed_balanced_and_checked(tmp_path):
    raw = json.loads((FIXTURES / "prop_arming_sword.json").read_text())
    out = kit_samples.run_sheet(path(), raw, tmp_path / "sword", "sword")
    assert out["ok"], out.get("error") or {k: g["detail"] for k, g in out["checks"]["gates"].items() if not g["pass"]}
