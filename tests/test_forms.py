"""The forms path and the container path (OBJECTS_PLAN.md, "One critic, and no old build for
objects"): every object no other kit makes is described as tested forms and built by code, and no
object request can reach the builder agents."""

import asyncio
import json
from pathlib import Path

import pytest

from modelgen import config, db, families, paths, pipeline, runner
from modelgen.tools import blender
from modelgen.tools import container as tc
from modelgen.tools import forms_sheet as fs
from modelgen.tools import inventory as inv
from modelgen.tools import sheet_paths

HEADPHONES = {
    "object": "over-ear headphones",
    "surfaces": {"shell": {"finish": "plastic", "colour": "#222222"}, "pad": {"finish": "leather", "colour": "#111111"},
                 "metal": {"finish": "metal", "colour": "#8a8f96"}},
    "parts": [
        {"name": "band", "feature": "headband", "surface": "shell",
         "form": {"kind": "tube", "points": [[0.085, 0, 0.1], [0.07, 0, 0.17], [0, 0, 0.2], [-0.07, 0, 0.17],
                                              [-0.085, 0, 0.1]], "radius": 0.009}},
        {"name": "slider", "feature": "sliders", "surface": "metal", "mirror": True, "at": [0.086, 0, 0.09],
         "form": {"kind": "box", "size": [0.008, 0.018, 0.05], "round": 0.002}},
        {"name": "cup", "feature": "ear cups", "surface": "shell", "mirror": True, "at": [0.09, 0, 0.06],
         "turn": [0, 90, 0], "form": {"kind": "turned", "profile": [[0.0, 0.0], [0.045, 0.0], [0.047, 0.025],
                                                                     [0.0, 0.03]]}},
        {"name": "pad", "feature": "ear pads", "surface": "pad", "mirror": True, "at": [0.072, 0, 0.06],
         "turn": [0, 90, 0], "form": {"kind": "ring", "radius": 0.034, "thickness": 0.011}}]}


def test_a_forms_sheet_is_checked_and_names_what_is_wrong():
    sheet, _ = fs.clean(HEADPHONES)
    assert [p["name"] for p in sheet["parts"]] == ["band", "slider", "cup", "pad"]
    with pytest.raises(paths.SheetError, match="form kind is one of"):
        fs.clean({**HEADPHONES, "parts": [{"name": "x", "form": {"kind": "blob"}}]})
    with pytest.raises(paths.SheetError, match="surface 'gold'"):
        fs.clean({**HEADPHONES, "parts": [{"name": "x", "surface": "gold", "form": {"kind": "ball", "radius": 0.01}}]})
    with pytest.raises(paths.SheetError, match="heights go up"):
        fs.clean({**HEADPHONES, "parts": [{"name": "x", "form": {"kind": "turned", "profile": [[0.01, 0.1], [0.02, 0.0]]}}]})
    with pytest.raises(paths.SheetError, match="unique"):
        fs.clean({**HEADPHONES, "parts": [HEADPHONES["parts"][0], HEADPHONES["parts"][0]]})


def test_a_pair_is_one_part_mirrored_and_every_part_names_its_feature():
    sheet, _ = fs.clean(HEADPHONES)
    lay = fs.layout(sheet)
    assert set(lay["parts"]) == {"band", "slider", "slider_mirror", "cup", "cup_mirror", "pad", "pad_mirror"}
    mirror = lay["parts"]["cup_mirror"]["pieces"][0]["place"]
    assert mirror[-1] == {"mirror": "x"} and {"turn": 90, "axis": "y", "about": [0, 0, 0]} in mirror
    names = inv.names(inv.of_layout(lay))
    assert names == ["ear cups", "ear pads", "headband", "sliders"]
    assert lay["floor"] and lay["paint"]["pad"]["kind"] == "leather"
    code = fs.scripts(sheet)
    assert set(sheet_paths.part_names(code)) == set(lay["parts"]) and "assembly.py" in code


def test_a_custom_piece_is_one_file_with_its_base_centre_at_the_origin():
    sheet, _ = fs.clean({"object": "a gem", "parts": [{"name": "gem", "form": {"kind": "ball", "radius": 0.012}}]})
    code = fs.one_file(sheet)
    assert "def build():" in code and "RECENTRE = True" in code and fs.piece_size(sheet) == (0.024, 0.024, 0.024)
    assert "RECENTRE = False" in fs.one_file(sheet, recentre=False)


def test_every_container_type_builds_its_own_features_inside_real_sizes():
    for typ, row in tc.TYPES.items():
        sheet, _ = tc.clean({"type": typ})
        assert row["height"][0] <= sheet["height"] <= row["height"][2], typ
        names = inv.names(inv.of_layout(tc.layout(sheet)))
        assert f"{typ.replace('_', ' ')} body" in names, typ
        for f in row["features"]:
            assert tc.FEATURE_WORDS[f] in names, (typ, f)
    sheet, assumed = tc.clean({"type": "mug", "height": 0.5})
    assert sheet["height"] == 0.105 and any("outside the real range" in a for a in assumed)
    with pytest.raises(paths.SheetError, match="type is one of"):
        tc.clean({"type": "spaceship"})


def test_containers_and_everything_without_a_kit_find_their_path():
    assert paths.for_text("a white ceramic mug", early=False).name == "container"
    assert paths.for_text("a blue teapot", early=False).name == "container"
    for words in ("a pair of over-ear headphones", "a game controller", "a wristwatch", "a hammer"):
        assert families.guess(words) == "general" and paths.for_text(words, early=False).name == "forms", words


def test_the_forms_path_cannot_be_switched_off(monkeypatch):
    monkeypatch.setitem(config.settings(), "paths", {**(config.settings().get("paths") or {}), "forms": False,
                                                     "furniture": False})
    assert paths.enabled(paths.get("forms")) and not paths.enabled(paths.get("furniture"))


# --- no object request reaches the builder agents ---------------------------------------------------

OLD_BUILD = {"architect", "builder", "assembler", "materials", "brief", "shell_architect", "shell_builder"}


@pytest.fixture
def no_team(monkeypatch):
    """Every agent faked: the designers submit a plain sheet of their path, nothing else answers.
    Blender, the renders and the game files faked. Returns the agents that ran."""
    ran = []
    gem = {"object": "a thing", "parts": [{"name": "body", "feature": "body", "form": {"kind": "box",
                                                                                         "size": [0.1, 0.1, 0.1]}}]}
    sheets = {"forms": gem, "container": {"type": "mug"}, "furniture": {"type": "chair", "style": "modern"},
              "creature": {"type": "monster"}}

    async def agent(name, prompt, tools, **kw):
        ran.append(name)
        by = {t.name: t for t in tools}
        if "submit_sheet" in by:
            path = next((p for p in paths.all_paths() if f"the {p.noun} sheet" in by["submit_sheet"].description
                         .lower() or p.noun in prompt.split("\n")[0]), None)
            raw = sheets.get(path.name if path else "forms", gem)
            by["submit_sheet"].fn({"sheet": raw})
        return runner.RunResult(agent=name)

    async def job(steps, open_blend=None, **kw):
        for s in steps:
            if s["kind"] == "assembly":
                Path(s["file"]).parent.joinpath(sheet_paths.REPORT_FILE).write_text("{}", encoding="utf-8")
        return blender.BlenderResult(ok=True, outputs={"measure": {"bbox": {"size": [0.1, 0.1, 0.1]}, "parts": [],
                                                                   "floaters": [], "overlaps": [], "min_z": 0.0}})

    async def render_version(blend, out_dir, **kw):
        return blender.BlenderResult(ok=True), {}, {"turntable": "t.jpg"}

    async def game(folder, project, spec):
        return None

    async def review(project, number, **kw):
        return {"ok": True, "not_reviewed": True, "version": number}

    monkeypatch.setattr(pipeline.runner, "run_agent", agent)
    monkeypatch.setattr(pipeline.blender, "run_job_async", job)
    monkeypatch.setattr(pipeline.blender, "available", lambda: True)
    monkeypatch.setattr(pipeline.render, "render_version", render_version)
    monkeypatch.setattr(pipeline, "_game_export", game)
    monkeypatch.setattr(pipeline, "_review_again", review)
    monkeypatch.setattr(pipeline, "_research", lambda *a, **k: asyncio.sleep(0, result=None))
    monkeypatch.setattr(pipeline.asset_catalog, "search", lambda *a, **k: [])
    return ran


@pytest.mark.parametrize("words", ["a pair of over-ear headphones", "a game controller", "a wristwatch",
                                   "a desk lamp", "a statue of a man", "a white mug", "a rhino",
                                   "build it from scratch: a wooden stool"])
def test_no_object_request_reaches_the_builder_agents(no_team, words):
    name = db.create_project(words, words)["name"]
    out = asyncio.run(pipeline.run(name, request=words))
    assert out.get("ok"), out
    assert not OLD_BUILD & set(no_team), (words, no_team)
    plan = pipeline.sheet_made(name, out["version"])
    assert plan and plan["path"] in ("forms", "container", "creature", "furniture", "prop"), plan


def test_a_switched_off_path_goes_to_the_forms_path_not_the_team(no_team, monkeypatch):
    monkeypatch.setitem(config.settings(), "paths", {**(config.settings().get("paths") or {}), "furniture": False})
    name = db.create_project("a chair", "a wooden chair")["name"]
    out = asyncio.run(pipeline.run(name, request="a wooden chair"))
    assert out.get("ok") and pipeline.sheet_made(name, out["version"])["path"] == "forms"
    assert not OLD_BUILD & set(no_team)


def test_a_car_still_goes_to_the_car_builder():
    name = db.create_project("car", "a red sports car")["name"]
    assert pipeline.is_car_build(name, "a red sports car")
    assert not pipeline.is_car_build(db.create_project("lamp", "a desk lamp")["name"], "a desk lamp")


# --- built in Blender ------------------------------------------------------------------------------

@pytest.mark.blender
@pytest.mark.parametrize("name,raw", [("forms", HEADPHONES), ("container", {"type": "teapot"}),
                                      ("container", {"type": "mug"})])
def test_a_forms_model_and_containers_build_closed_on_the_floor_with_their_features(tmp_path, name, raw):
    from modelgen.tools import kit_samples
    path = paths.get(name)
    out = kit_samples.run_sheet(path, raw, tmp_path / name, name)
    assert out["ok"], out.get("error") or {k: g["detail"] for k, g in out["checks"]["gates"].items() if not g["pass"]}
    gates = out["checks"]["gates"]
    assert gates["watertight"]["pass"] and gates["no_floaters"]["pass"] and gates["on_floor"]["pass"]
    assert out["images"]
