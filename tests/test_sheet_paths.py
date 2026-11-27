"""The frame every sheet path plugs into (OBJECTS_PLAN.md, Stage 0): the registry, families taking a
path's words, the shared run in the pipeline with the designer, Blender, the renderer and the critic
faked, the jobs API carrying a sheet, the critic's targets, the shared shape maths, the stand-in a
scene places for a path that is not installed, and (with Blender) the stub path built for real."""

import asyncio
import json
from pathlib import Path

import pytest

from modelgen import db, families, jobs, pipeline, runner
from modelgen import paths as path_registry
from modelgen.bpy_lib import forms
from modelgen.tools import agent_tools as at
from modelgen.tools import blender, checks, kit_samples, render, sheet_paths

FIXTURES = Path(__file__).resolve().parent / "fixtures"
SHEET = {"width": 1.2, "depth": 0.8, "height": 0.6, "colour": "#3a6ea5"}


@pytest.fixture
def stub():
    """The stub path from tests\\fixtures\\paths, registered for one test."""
    (path,) = path_registry.discover(FIXTURES / "paths")
    path_registry.register(path)
    yield path
    path_registry.unregister(path.name)


# --- the registry and families ------------------------------------------------------------

def test_a_path_module_is_found_and_its_family_takes_its_words(stub):
    assert stub.name == "stub_box" and stub.sheet_key == "stub_box" and stub.source == "stub_box"
    assert path_registry.get("stub_box") is stub and "stub_box" in path_registry.sheet_keys()
    assert families.guess("a big stub box") == "stub_box" and families.budget("stub_box") == 2000
    assert path_registry.for_text("a stub box please", early=False) is stub
    assert path_registry.for_text("a stub box please", early=True) is None  # tried after the catalogue
    assert path_registry.for_text("a coffee mug", early=False).name == "container"
    assert path_registry.for_text("a tall knight", early=False) is None  # a person: the character path's


def test_a_path_can_claim_a_request_or_hand_one_on(stub):
    """accepts(text): True takes a request whose family word points elsewhere, False hands on one the
    family word gave it, None (or a hook that fails) leaves it to the family."""
    try:
        stub.accepts = lambda text: True if "crate thing" in text else (False if "lamp" in text else None)
        assert path_registry.for_text("a crate thing for a wizard's shelf", early=False) is stub
        assert path_registry.for_text("a crate thing", early=True) is None  # still tried after the catalogue
        assert path_registry.for_text("a stub box lamp", early=False) is None
        assert path_registry.for_text("a stub box please", early=False) is stub

        def broken(text):
            raise RuntimeError("no")
        stub.accepts = broken
        assert path_registry.for_text("a stub box please", early=False) is stub
    finally:
        stub.accepts = None


def test_taking_a_path_away_puts_the_families_back():
    (path,) = path_registry.discover(FIXTURES / "paths")
    before = dict(families.FAMILIES)
    path_registry.register(path)
    path_registry.unregister(path.name)
    assert families.FAMILIES == before and families.guess("a stub box") == "general"
    assert families.guess("Amsterdam canal house") == "building"  # the old guesses are untouched


def test_a_path_adding_to_an_existing_family_keeps_its_words_and_rules():
    (path,) = path_registry.discover(FIXTURES / "paths")
    path.family = "building"
    try:
        path_registry.register(path)
        assert families.guess("a stub box") == "building" and families.guess("a church") == "building"
        assert "k.walls" in families.rules("building", "plan") and families.budget("building") == 2000
    finally:
        path_registry.unregister(path.name)
    assert families.budget("building") == 20000 and families.guess("a stub box") == "general"


@pytest.mark.parametrize("text, family", [
    ("a farm tractor", "vehicle"), ("a garden shed", "building"), ("a garden chair", "furniture"),
    ("a park bench", "general"), ("a street lamp", "general"), ("a market stall", "general"),
    ("a playground slide", "general"), ("a car park", "scene"), ("a street with shops", "scene"),
    ("a park with a church", "scene"), ("small kids playground park", "scene"), ("a farm, at dusk", "scene"),
    ("a park with people", "scene"), ("a bus station", "building"), ("a yellow school bus", "vehicle"),
])
def test_a_scene_word_counts_only_when_it_names_the_place(text, family):
    assert families.guess(text) == family


def test_a_scene_word_in_front_of_an_animal_does_not_hide_it():
    assert families.animal_word("a farm horse") and not families.animal_word("a farm with cows")


def test_a_car_like_request_stays_with_the_car_builder(monkeypatch):
    (path,) = path_registry.discover(FIXTURES / "paths")
    path.family = "vehicle"  # a path that would take "van" by its family's words
    path_registry.register(path)
    try:
        assert path_registry.for_text("a white van", early=False) is path
        name = db.create_project("van", "a white van")["name"]
        assert asyncio.run(pipeline._try_sheet_path(name, "a white van", None, False, early=False)) is None
    finally:
        path_registry.unregister(path.name)


def test_a_sheet_is_cleaned_and_a_bad_one_names_its_field(stub):
    sheet, assumed = stub.clean({"width": 2})
    assert sheet["width"] == 2.0 and "depth 1.0 m" in assumed
    with pytest.raises(path_registry.SheetError, match="height"):
        stub.clean({"height": 99})
    assert stub.entries(sheet) == [{"name": "box", "description": "built by the stub box path from its sheet"}]
    assert stub.sheet_key_of(sheet) == stub.sheet_key_of(dict(sheet)) != stub.sheet_key_of({**sheet, "width": 3})


# --- the shared run, faked ----------------------------------------------------------------

MEASURE = {"bbox": {"size": [1.2, 0.8, 0.6]}, "min_z": 0.0, "floaters": [], "overlaps": [],
           "parts": [{"object": "box", "part": "box", "triangles": 12, "non_manifold_edges": 0}]}


@pytest.fixture
def faked(stub, monkeypatch):
    """The designer, Blender, the renderer, the game export and the critic faked. Returns what was
    seen: the designer's prompts, the Blender steps, and the reviews to give, in order."""
    seen = {"prompts": [], "steps": [], "reviews": [], "sheets": [dict(SHEET), {**SHEET, "height": 0.9}]}

    async def fake_agent(agent, prompt, tools, **kw):
        seen["prompts"].append((agent, prompt))
        by = {t.name: t for t in tools}
        seen["said"] = by["submit_sheet"].fn({"sheet": seen["sheets"].pop(0), "notes": "a plain box",
                                              **seen.get("extra", {})})
        return runner.RunResult(agent=agent)

    async def fake_job(steps, open_blend=None, **kw):
        seen["steps"].append(steps)
        assembly = next(Path(s["file"]) for s in steps if s["kind"] == "assembly")
        (assembly.parent / sheet_paths.REPORT_FILE).write_text(json.dumps({"made": ["box"]}), encoding="utf-8")
        return blender.BlenderResult(ok=True, outputs={"measure": MEASURE})

    async def fake_render(blend, out_dir, **kw):
        seen["render"] = kw
        return blender.BlenderResult(ok=True), {}, {"turntable": "t.jpg"}

    async def fake_game(folder, project, spec):
        return {"triangles": {"built": 12, "game": 12}, "budget": families.budget(families.of(spec))}

    async def fake_review(project, number, **kw):
        review = seen["reviews"].pop(0) if seen["reviews"] else None
        if review is None:
            return {"ok": True, "not_reviewed": True, "version": number}
        db.update_version(project, number, score=review["score"], passed=int(review["score"] >= 80), review=review)
        return {"ok": True, "version": number, "score": review["score"], "passed": review["score"] >= 80,
                "summary": "reviewed", "changes": review.get("changes") or []}

    monkeypatch.setattr(pipeline.runner, "run_agent", fake_agent)
    monkeypatch.setattr(pipeline.blender, "run_job_async", fake_job)
    monkeypatch.setattr(pipeline.blender, "available", lambda: True)
    monkeypatch.setattr(pipeline.render, "render_version", fake_render)
    monkeypatch.setattr(pipeline, "_game_export", fake_game)
    monkeypatch.setattr(pipeline, "_review_again", fake_review)
    monkeypatch.setattr(pipeline.asset_catalog, "search", lambda *a, **k: [])  # the catalogue has no such thing
    return seen


def test_a_request_for_a_paths_kind_is_built_from_its_sheet_with_no_team(faked):
    name = db.create_project("box", "a blue stub box")["name"]
    faked["reviews"] = [{"score": 88, "changes": []}]
    out = asyncio.run(pipeline.run(name, request="a blue stub box"))
    assert out["ok"] and out["sheet_path"] == "stub_box" and out["version"] == 1 and out["passed"]
    assert [a for a, _ in faked["prompts"]] == ["sheet_designer"]  # no agent file of its own: the base designer
    assert "What the stub box sheet takes" in faked["prompts"][0][1]
    plan = pipeline.sheet_made(name, 1)
    assert plan["path"] == "stub_box" and plan["sheet"] == SHEET and plan["parts"][0]["name"] == "box"
    folder = pipeline.version_dir(name, 1)
    assert (folder / "parts" / "box.py").is_file() and (folder / "sheet.json").is_file()
    found = json.loads((folder / "checks.json").read_text(encoding="utf-8"))
    assert found["passed"] and found["gates"]["report_written"]["pass"] and found["gates"]["correct_size"]["pass"]
    assert faked["render"]["views"] == families.views("stub_box")
    assert jobs.source_of(name, 1) == "stub_box"
    assert "built from its sheet by the stub box path" in db.messages()[-1]["text"]
    assert not [r for r in db.runs() if r["agent"] in ("brief", "architect", "builder")]


def test_the_critics_changes_go_back_to_the_designer_for_another_round(faked):
    name = db.create_project("box", "a stub box")["name"]
    faked["reviews"] = [{"score": 60, "changes": [{"target": "proportions", "change": "half again as tall"}]},
                        {"score": 74, "changes": []}]
    out = asyncio.run(pipeline.run(name, request="a stub box"))
    assert out["version"] == 2 and [r["score"] for r in out["rounds"]] == [60, 74]
    assert "half again as tall" in faked["prompts"][1][1] and "The sheet as it is now" in faked["prompts"][1][1]
    assert pipeline.sheet_made(name, 2)["sheet"]["height"] == 0.9


def test_a_change_the_person_types_goes_to_the_designer_with_the_sheet(faked):
    name = db.create_project("box", "a stub box")["name"]
    asyncio.run(pipeline.run(name, request="a stub box"))
    out = asyncio.run(pipeline.run(name, changes="make it taller"))
    assert out["sheet_path"] == "stub_box" and out["version"] == 2
    assert "make it taller" in faked["prompts"][-1][1] and '"height": 0.6' in faked["prompts"][-1][1]


def test_a_sheet_carried_by_a_job_is_built_without_the_designer(faked):
    name = db.create_project("box", "a box", options={"stub_box": SHEET})["name"]
    out = asyncio.run(pipeline.run(name, request="a box"))
    assert out["sheet_path"] == "stub_box" and not faked["prompts"]


def test_a_request_for_another_kind_is_left_to_the_rest_of_the_pipeline(faked):
    name = db.create_project("knight", "a tall knight")["name"]
    assert asyncio.run(pipeline._try_sheet_path(name, "a tall knight", None, False, early=False)) is None
    assert asyncio.run(pipeline._try_sheet_path(name, "a stub box", None, False, early=True)) is None


def test_custom_parts_are_cleaned_and_placed_after_the_paths_own_assembly(stub):
    custom = sheet_paths.clean_custom([{"name": "Flag Pole", "description": "a thin pole", "size": [0.05, 0.05, 1],
                                        "at": [0, 0, 0.6], "rotation_deg": 30}])
    assert custom[0]["name"] == "flag_pole"
    with pytest.raises(path_registry.SheetError, match="size"):
        sheet_paths.clean_custom([{"name": "x", "description": "y", "size": [1, 1], "at": [0, 0, 0]}])
    code = sheet_paths.version_code(stub, SHEET, custom)
    assert sheet_paths.PATH_ASSEMBLY in code and '"flag_pole"' in code["assembly.py"]
    assert "def assemble(parts):" in code[sheet_paths.PATH_ASSEMBLY]
    compile(code["assembly.py"], "assembly.py", "exec")


def test_a_custom_part_takes_a_surface_turns_on_three_axes_and_can_replace_a_built_part(stub):
    custom = sheet_paths.clean_custom([{"name": "lid", "description": "a lid", "size": [1, 1, 0.1], "at": [0, 0, 0.6],
                                        "rotation_deg": [90, 0, 15], "surface": "Box", "replaces": "box"}])
    assert custom[0]["rotation_deg"] == [90.0, 0.0, 15.0] and custom[0]["surface"] == "box"
    with pytest.raises(path_registry.SheetError, match="rotation_deg"):
        sheet_paths.clean_custom([{"name": "x", "description": "y", "size": [1, 1, 1], "rotation_deg": [1, 2]}])
    code = sheet_paths.version_code(stub, SHEET, custom)
    assert '"replaces": "box"' in code["assembly.py"] and '"lid": "box"' in code["materials.py"]
    assert "def apply(parts):" in code[sheet_paths.PATH_MATERIALS]
    compile(code["materials.py"], "materials.py", "exec")
    # the designer's tool turns away a part that replaces one the path does not build
    tool = at.sheet_designer_tools({}, stub)[0]
    bad = tool.fn({"sheet": SHEET, "custom_parts": [{**custom[0], "replaces": "roof"}]})
    assert not bad["ok"] and "its parts are box" in bad["error"]
    assert tool.fn({"sheet": SHEET, "custom_parts": custom})["ok"]


def test_the_designer_is_shown_where_the_built_parts_are():
    text = sheet_paths.part_boxes({"parts": [
        {"part": "boom", "min": [-0.2, -7.0, 1.75], "max": [0.5, -1.0, 4.8]},
        {"part": "boom", "min": [-0.4, -6.0, 2.0], "max": [0.3, -0.5, 4.0]},
        {"part": "house", "min": [-1.4, -1.0, 1.0], "max": [1.4, 2.9, 3.0]}, {"part": "odd"}]})
    assert text.splitlines() == ["- boom: centre [0.05, -3.75, 3.275], size [0.9, 6.5, 3.05], base at z 1.75",
                                 "- house: centre [0.0, 0.95, 2.0], size [2.8, 3.9, 2.0], base at z 1.0"]
    assert sheet_paths.part_boxes({}) == ""


def test_the_designer_answers_each_numbered_change(stub):
    sink = {}
    tool = at.sheet_designer_tools(sink, stub, changes=2)[0]
    first = tool.fn({"sheet": SHEET})
    assert not first["ok"] and "missing 1, 2" in first["error"] and sink["sheet"]  # asked once, the sheet kept
    with pytest.raises(path_registry.SheetError, match="how"):
        sheet_paths.clean_answers([{"change": 1, "how": "maybe"}], 2)
    ok = tool.fn({"sheet": SHEET, "answers": [{"change": 2, "how": "cannot", "note": "no lid field"},
                                              {"change": 1, "how": "field", "note": "height"}, {"change": 9, "how": "field"}]})
    assert ok["ok"] and [a["how"] for a in sink["answers"]] == ["field", "cannot"]
    assert sheet_paths.can_help(sink["answers"], 2) and sheet_paths.can_help([], 2)
    assert not sheet_paths.can_help([{"change": n, "how": "cannot"} for n in (1, 2)] + [{"change": 3, "how": "field"}], 3)


def test_no_round_is_built_when_the_sheet_cannot_make_most_of_the_changes(faked):
    from modelgen import config
    name = db.create_project("box", "a stub box")["name"]
    faked["reviews"] = [{"score": 60, "tool_faults": ["the box has no lid"],
                         "changes": [{"target": "shape", "change": "round the corners"},
                                     {"target": "details", "change": "add a lid"},
                                     {"target": "proportions", "change": "half again as tall"}]}]
    faked["extra"] = {"answers": [{"change": 1, "how": "cannot", "note": "no corner field"},
                                  {"change": 2, "how": "cannot", "note": "no lid"},
                                  {"change": 3, "how": "field", "note": "height"}]}
    out = asyncio.run(pipeline.run(name, request="a stub box"))
    assert out["version"] == 1 and len(db.versions(name)) == 1  # the second version was not built
    assert "can make 1 of the critic's 3 changes" in out["no_round"]
    asked = faked["prompts"][1][1]
    assert "1. shape: round the corners" in asked and "Answer each of the 3 numbered changes" in asked
    assert "I stopped there" in db.messages()[-1]["text"]
    rows = [json.loads(line) for line in (config.data_dir() / sheet_paths.GAPS_FILE).read_text("utf-8").splitlines()]
    assert [(r["path"], r["source"]) for r in rows] == [("stub_box", "designer")] * 2
    assert rows[0]["text"] == "shape: round the corners (no corner field)" and rows[0]["version"] == 1


def test_a_round_is_built_when_the_sheet_can_make_the_changes(faked):
    name = db.create_project("box", "a stub box")["name"]
    faked["reviews"] = [{"score": 60, "changes": [{"target": "proportions", "change": "half again as tall"}]},
                        {"score": 74, "changes": []}]
    faked["extra"] = {"answers": [{"change": 1, "how": "field", "note": "height"}]}
    out = asyncio.run(pipeline.run(name, request="a stub box"))
    assert out["version"] == 2 and not out.get("no_round")


# --- the critic, the checks, the jobs API ------------------------------------------------------

def test_the_critic_is_told_the_list_what_was_built_and_what_the_sheet_takes(stub, tmp_path):
    from modelgen import judge
    from modelgen.tools import acceptance, inventory, review
    from modelgen.tools.files import ProjectFiles
    files = ProjectFiles(tmp_path / "v1")
    spec = sheet_paths.spec_of(stub, SHEET)
    rnd = pipeline.Round(project="box", number=1, dir=files.root, files=files, spec=spec,
                         plan={"kind": "sheet", "path": "stub_box", "parts": [{"name": "box"}]})
    listing = {"object": "a box", "pose": "", "features": [{"id": 1, "name": "lid", "what": "a lid", "must": True}],
               "sizes": [{"id": 1, "feature": "whole", "axis": "height", "min": 0.5, "max": 0.7, "source": "request",
                          "note": ""}], "colours": []}
    rows = [inventory.plain("lid", part="box")]
    mapping = [{"feature": 1, "how": "built", "makes": ["lid"], "note": ""}]
    tab = acceptance.table(listing, mapping, rows, [1.2, 0.8, 0.6])
    told = "\n".join(judge.task_lines(rnd, "object", listing, rows, tab, {"gates": {}}))
    assert "1. lid: a lid" in told and "What the stub box sheet takes" in told and "metres, 0.1 to 20" in told
    assert "S1: 0.600 m against 0.5 to 0.7 m (inside)" in told and "`silhouette`" in told
    sink = {}
    tools = {t.name: t for t in at.critic_tools(rnd, {"turntable": "t.jpg"},
                                                 {"kind": "object", "listing": listing,
                                                  "presence": tab["presence"]}, sink)}
    said = {"scores": {"silhouette": 7, "surface": 6}, "summary": "a box",
            "features": [{"feature": 1, "mark": "missing", "seen": "turntable: no lid"}],
            "changes": [{"item": "F1", "change": "give the lid a rim"}]}
    first = tools["submit_review"].fn(said)
    assert not first["ok"] and "is built" in first["error"]  # a built feature is never missing
    again = tools["submit_review"].fn(said)
    assert again["ok"] and sink["review"]["marks"][1]["mark"] == "faint" and sink["review"]["corrected"]
    assert review.judged_ids("object") == ["silhouette", "surface"]


def test_a_paths_checks_join_the_four_gates_and_a_crash_is_only_a_warning(stub):
    spec = sheet_paths.spec_of(stub, SHEET)
    found = checks.path_checks(stub, SHEET, MEASURE, {"made": ["box"]}, spec)
    assert found["passed"] and set(found["gates"]) == {"watertight", "no_floaters", "correct_size", "on_floor",
                                                       "report_written"}
    assert not checks.path_checks(stub, SHEET, MEASURE, {}, spec)["passed"]
    stub.checks, saved = (lambda *a: 1 / 0), stub.checks
    try:
        found = checks.path_checks(stub, SHEET, MEASURE, {}, spec)
    finally:
        stub.checks = saved
    assert found["passed"] and "could not run" in found["warnings"][0]


def test_a_job_can_carry_a_paths_sheet(stub):
    client, key, req = jobs.clean_request({"client": "village", "stub_box": {"width": 2}, "review": True})
    assert req["stub_box"]["width"] == 2.0 and req["object"] == "a 2 x 1 x 1 m test box" and req["review"]
    assert "depth 1.0 m" in req["assumed"]
    with pytest.raises(jobs.JobError, match="stub_box: height"):
        jobs.clean_request({"client": "village", "stub_box": {"height": 99}})
    with pytest.raises(jobs.JobError, match="give one sheet"):
        jobs.clean_request({"client": "village", "stub_box": {"width": 2},
                            "character": {"age": 30, "sex": "female"}})
    with pytest.raises(jobs.JobError, match="custom_parts go with a sheet"):
        jobs.clean_request({"client": "village", "object": "a mug", "custom_parts": [{"name": "x"}]})
    assert not jobs._same(req, {**req, "stub_box": {**req["stub_box"], "width": 3.0}})
    kinds = jobs.kinds_catalogue()["kinds"]
    assert kinds["stub_box"]["sheet_key"] == "stub_box" and kinds["stub_box"]["types"] == ["box"]
    options = {}
    job = {"id": "j_test", "client": "village", "request": req}
    db.add_job("j_test", "village", req["object"], req, None)
    project = jobs._new_project(job)
    options = db.get_project(project)["options"]
    assert options["stub_box"] == req["stub_box"] and options["review"] is True


# --- shapes, the stand-in, the renders' labels ----------------------------------------------

def test_loft_stations_all_have_the_same_point_count():
    sections = forms.station_sections([{"at": 0, "width": 2, "height": 1}, {"at": 3, "width": 1, "height": 0.5,
                                                                              "exponent": 4, "lift": 0.2}], count=16)
    assert [len(s) for s in sections] == [16, 16] and all(p[1] == 3 for p in sections[1])
    assert max(p[0] for p in sections[0]) == pytest.approx(1.0) and max(p[2] for p in sections[1]) == pytest.approx(0.45)


def test_a_tube_keeps_its_thickness_through_a_bend():
    rings = forms.tube_rings([(0, 0, 0), (1, 0, 0), (1, 1, 0)], radius=0.1, sides=8)
    assert len(rings) == 3 and all(len(r) == 8 for r in rings)
    # at the right-angle joint the ring is stretched along the bend by 1/cos(45 deg)
    widest = max(((p[0] - 1) ** 2 + p[1] ** 2) ** 0.5 for p in rings[1])
    assert widest == pytest.approx(0.1 * 2 ** 0.5, rel=0.02)
    assert all(abs(((p[1]) ** 2 + p[2] ** 2) ** 0.5 - 0.1) < 1e-9 for p in rings[0])


def test_a_wall_splits_into_bays_and_floors_and_a_lathe_profile_closes_on_its_axis():
    tiles = forms.tile_grid(10.0, [3.0, 2.8], bays=3, pier=0.6, corner=1.0)
    assert len(tiles) == 6 and tiles[0]["u0"] == 1.0 and tiles[2]["u1"] == 9.0 and tiles[-1]["z1"] == pytest.approx(5.8)
    with pytest.raises(ValueError):
        forms.tile_grid(1.0, [3.0], bays=2, corner=0.6)
    profile = forms.close_profile([(1, 0), (1, 2)])
    assert profile[0] == (0.0, 0.0) and profile[-1] == (0.0, 2.0)
    assert forms.dome_profile(2, kind="onion")[-1][0] == 0.0
    assert forms.ground_under([(0, 0), (1, 0)], lambda x, y: x * 0.5) == 0.0


def test_a_path_that_is_not_installed_is_stood_in_for_by_a_box_of_its_size():
    code = path_registry.build("no_such_path", {"size": {"width": 6, "depth": 8, "height": 15}}, "background")
    assert "(6.0, 8.0, 15.0)" in code["parts/body.py"] and set(code) == {"parts/body.py", "assembly.py", "materials.py"}
    assert sheet_paths.build is path_registry.build


def test_the_flat_views_sheet_gets_its_labels(monkeypatch, tmp_path):
    shots = []
    for name in ("front_flat", "side"):
        f = tmp_path / f"{name}.png"
        from PIL import Image
        Image.new("RGB", (8, 8)).save(f)
        shots.append(str(f))

    async def fake_job(steps, open_blend=None, **kw):
        return blender.BlenderResult(ok=True, outputs={"renders": {"turntable": shots, "family_views": shots}})

    labelled = {}
    real = render.contact_sheet

    def spy(paths, out, columns=None, tile=384, labels=None):
        labelled[Path(out).name] = labels
        return real(paths, out, columns, tile, labels)

    monkeypatch.setattr(render.blender, "run_job_async", fake_job)
    monkeypatch.setattr(render, "contact_sheet", spy)
    asyncio.run(render.render_version(tmp_path / "m.blend", tmp_path / "out", views=["front_flat", "side"]))
    assert labelled["sheet_family_views.jpg"] == ["front_flat", "side"]


# --- with Blender: the stub path built for real, the shapes, the collision boxes --------------

@pytest.mark.blender
def test_the_stub_path_builds_checks_and_renders_with_the_sample_command(stub, tmp_path):
    out = kit_samples.run_sheet(stub, SHEET, tmp_path / "plain", "plain")
    assert out["ok"], out.get("error") or out["failing"]
    assert len(out["images"]) == len(kit_samples.VIEWS)
    assert kit_samples.contact([out], tmp_path / "sheet.jpg")


@pytest.mark.blender
def test_the_shapes_are_closed_solids(tmp_path):
    code = '''from bpy_lib import forms


def build_tube():
    return forms.tube([(0, 0, 0.1), (0.5, 0, 0.1), (0.5, 0.5, 0.4)], 0.03, sides=10)


def build_hull():
    return forms.loft_stations([{"at": -1, "width": 0.6, "height": 0.4}, {"at": 0, "width": 1, "height": 0.6},
                                {"at": 1, "width": 0.4, "height": 0.3, "exponent": 4}])


def build_dome():
    return forms.lathe(forms.dome_profile(0.5, kind="onion"))
'''
    file = tmp_path / "shapes.py"
    file.write_text(code, encoding="utf-8")
    steps = [blender.part_step(n, file, func=f"build_{n}") for n in ("tube", "hull", "dome")]
    result = blender.run_job(steps + [blender.measure_step()], timeout=300)
    assert result.ok, result.traceback or result.stdout[-2000:]
    for part in result.outputs["measure"]["parts"]:
        assert part["non_manifold_edges"] == 0 and part["islands"] == 1, part


@pytest.mark.blender
def test_the_game_export_writes_a_box_per_large_part(tmp_path):
    file = FIXTURES / "kit_container.py"
    blend = tmp_path / "model.blend"
    steps = [blender.part_step(p, file, func=f"build_{p}") for p in ("mug", "bowl", "vase")]
    steps += [blender.assembly_step(file), {"kind": "save", "path": str(blend)}]
    assert blender.run_job(steps, timeout=300).ok
    result = blender.run_job([blender.game_step(tmp_path / "game", "cups", 3000)], open_blend=blend)
    assert result.ok, result.traceback or result.stdout[-2000:]
    files = result.outputs["game"]["files"]
    assert Path(files["collision"]).is_file() and Path(files["collision_parts"]).stat().st_size > 500


@pytest.mark.blender
def test_a_custom_part_is_painted_laid_over_and_takes_the_place_of_a_built_part(tmp_path):
    """Built for real: a two-part model whose custom part replaces one part, lies on its side and
    wears the named surface's material, where before it was bare, upright and laid over the old one."""
    import struct
    from types import SimpleNamespace
    part = ("from bpy_lib import helpers as h\n\n\ndef build():\n"
            "    return h.box(({w}, {d}, {h}), anchor=\"bottom\", name=\"{n}\")\n")
    paint = ("from bpy_lib import materials as m\n\n\ndef apply(parts):\n"
             "    for name, rgb in ((\"base\", (0.8, 0.1, 0.1)), (\"post\", (0.1, 0.1, 0.8))):\n"
             "        for obj in parts.get(name, []):\n"
             "            m.assign(obj, m.matte(color=rgb, name=name))\n")
    path = SimpleNamespace(noun="thing", scripts=lambda sheet, detail: {
        "parts/base.py": part.format(w=2, d=2, h=0.2, n="base"), "parts/post.py": part.format(w=0.2, d=0.2, h=1, n="post"),
        "assembly.py": "def assemble(parts):\n    parts[\"post\"].location = (0, 0, 0.2)\n", "materials.py": paint})
    custom = sheet_paths.clean_custom([{"name": "beam", "description": "a beam", "size": [0.2, 0.2, 1.6],
                                        "at": [0, 0, 0.4], "rotation_deg": [0, 90, 0], "surface": "base",
                                        "replaces": "post"}])
    folder = tmp_path / "v1"
    (folder / "parts").mkdir(parents=True)
    for rel, text in sheet_paths.version_code(path, {}, custom).items():
        (folder / rel).write_text(text, encoding="utf-8")
    (folder / "parts" / "beam.py").write_text(part.format(w=0.2, d=0.2, h=1.6, n="beam"), encoding="utf-8")
    result = blender.run_job(sheet_paths.steps(folder, ["base", "beam", "post"], "thing"), timeout=300)
    assert result.ok, result.traceback or result.stdout[-2000:]
    parts = {p["part"]: p for p in result.outputs["measure"]["parts"]}
    assert set(parts) == {"base", "beam"}  # the post it replaces is gone
    beam = parts["beam"]["size"]
    assert beam[0] == pytest.approx(1.6, abs=0.02) and beam[2] == pytest.approx(0.2, abs=0.02)  # lying over
    glb = (folder / "exports" / "thing.glb").read_bytes()
    size = struct.unpack("<I", glb[12:16])[0]
    doc = json.loads(glb[20:20 + size])
    assert [m["name"].split(".")[0] for m in doc["materials"]] == ["base"]  # one material: the beam wears it too
    assert all("material" in prim for mesh in doc["meshes"] for prim in mesh["primitives"])
