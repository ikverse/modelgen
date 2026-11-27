"""Characters (tools\\character.py, bpy_lib\\character_body.py and the character path): the sheet
checks, the family words, the designer's tool, the checks, the /v1 API's character jobs. Tests
marked blender build real bodies and run a real job."""

import asyncio
import inspect
import json

import pytest
from fastapi.testclient import TestClient

from modelgen import config, db, families, jobs, pipeline, runner, server
from modelgen.tools import agent_tools as at
from modelgen.tools import blender, checks
from modelgen.tools import character as ch

GUY = {"name": "cool guy", "age": 26, "sex": "male", "build": "athletic"}


@pytest.fixture(autouse=True)
def no_critic(monkeypatch):
    """No test has the critic review a character (a real agent run): the review is off unless a test
    turns it on with its own stand-in."""
    real = config.get
    monkeypatch.setattr(config, "get", lambda section, key, default=None:
                        False if (section, key) == ("characters", "review") else real(section, key, default))


# --- the sheet --------------------------------------------------------------------------------------

def test_a_sheet_is_filled_in_and_every_default_is_listed():
    sheet, assumed = ch.clean({"age": 8, "sex": "girl"})
    assert sheet["female"] == 1.0 and sheet["sex"] == "female" and sheet["build"] == "average"
    assert sheet["height_cm"] == round(ch.typical_height_cm(8, 1.0), 1) == 127.0
    assert any(a.startswith("height: 127") for a in assumed) and any("ancestry" in a for a in assumed)
    assert abs(sum(sheet["ancestry"].values()) - 1) < 0.002 and sheet["style"] == "realistic"
    assert ch.who(sheet) == "an 8-year-old girl"


@pytest.mark.parametrize("raw, words", [({"age": 0.5}, "a 6-month-old baby"), ({"age": 80, "sex": "male"},
                                         "an 80-year-old man"), ({"age": 15, "sex": "female"},
                                         "a 15-year-old teenage girl"), ({"age": 30}, "a 30-year-old person")])
def test_who_names_the_person(raw, words):
    assert ch.who(ch.clean(raw)[0]) == words


@pytest.mark.parametrize("raw, field", [({"age": 130}, "age"), ({"sex": "robot"}, "sex"), ({"build": "huge"}, "build"),
                                        ({"height_cm": 10}, "height_cm"), ({"skin": "brown"}, "skin"),
                                        ({"ancestry": "martian"}, "ancestry"), ({"style": "anime"}, "style"),
                                        ({"age": 1, "build": "muscular"}, "build")])
def test_a_bad_sheet_is_refused_by_name(raw, field):
    with pytest.raises(ch.CharacterError) as exc:
        ch.clean(raw)
    assert field in str(exc.value)


def test_build_sets_the_sliders_and_explicit_numbers_win():
    sheet = ch.clean({"build": "heavy", "muscle": 0.9, "ancestry": {"asian": 3, "caucasian": 1}})[0]
    assert sheet["weight"] == ch.BUILDS["heavy"][1] and sheet["muscle"] == 0.9
    assert sheet["ancestry"] == {"african": 0.0, "asian": 0.75, "caucasian": 0.25} and sheet["skin"] in ch.SKIN_RANGE["asian"]
    body = ch.body(sheet)
    assert body["asian"] == 0.75 and body["height_cm"] == sheet["height_cm"] and body["age"] == 30


@pytest.mark.parametrize("raw", [GUY, {"age": 0.5}, {"age": 70, "ancestry": {"african": 1, "asian": 2}}])
def test_cleaning_a_clean_sheet_changes_nothing(raw):
    sheet = ch.clean(raw)[0]
    assert ch.clean(sheet)[0] == sheet


def test_the_same_sheet_gives_the_same_key_and_the_name_does_not_count():
    a = ch.clean(GUY)[0]
    assert ch.key(a) == ch.key(ch.clean({**GUY, "name": "other"})[0]) != ch.key(ch.clean({**GUY, "age": 27})[0])


# --- stage 2: the look, styles ------------------------------------------------------------------------

def _bpy_dict_keys(path, name):
    """The keys of a dict literal assigned at the top of a bpy_lib file (read without Blender)."""
    import ast
    from pathlib import Path
    tree = ast.parse(Path(path).read_text(encoding="utf-8"))
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(getattr(t, "id", None) == name for t in node.targets):
            return [ast.literal_eval(k) for k in node.value.keys] if isinstance(node.value, ast.Dict) else \
                list(ast.literal_eval(node.value))
    raise AssertionError(f"{name} not found")


def test_the_host_lists_match_what_the_blender_tools_make():
    parts = config.PACKAGE / "bpy_lib" / "character_parts.py"
    assert set(_bpy_dict_keys(parts, "GARMENTS")) == set(ch.GARMENT_TYPES)
    assert tuple(_bpy_dict_keys(parts, "HAIR_STYLES")) == ch.HAIR_STYLES
    kinds = {}
    for t in ch.GARMENT_TYPES:
        kinds[t] = ch.GARMENT_KIND[t]
    assert set(kinds) == set(ch.GARMENT_TYPES)


def test_every_named_face_slider_exists_in_the_body_model():
    names = set(ch.face_sliders())
    assert len(names) > 150 and set(ch.FACE_SLIDERS) <= names
    for st in ch.STYLES:
        assert set(ch.style(st)["face"]) <= names, st


def test_a_plain_look_is_filled_in_for_the_age_and_listed():
    baby, assumed = ch.clean({"age": 0.5})
    assert [g["type"] for g in baby["outfit"]] == ["onesie"] and baby["hair"]["style"] == "buzz"
    assert baby["brows"]["thickness"] == 0.05 and any(a.startswith("outfit:") for a in assumed)
    old = ch.clean({"age": 80, "sex": "female"})[0]
    assert old["hair"]["colour"] == "#d8d6d2" and old["hair"]["style"] == "bob"


def test_layers_are_ordered_inner_to_outer():
    sheet = ch.clean({**GUY, "outfit": [{"type": "leather_jacket", "colour": "#111111"},
                                        {"type": "sneakers", "colour": "#ffffff"},
                                        {"type": "tshirt", "colour": "#eeeeee"}, {"type": "jeans", "colour": "#223344"}]})[0]
    assert [g["type"] for g in sheet["outfit"]] == ["tshirt", "jeans", "sneakers", "leather_jacket"]


@pytest.mark.parametrize("outfit, words", [
    ([{"type": "tshirt"}, {"type": "sweater"}], "two top garments"),
    ([{"type": "dress"}, {"type": "jeans"}], "a dress takes no other"),
    ([{"type": "onesie"}, {"type": "jeans"}, {"type": "flats"}], "onesie is worn alone"),
    ([{"type": "kilt"}], "outfit[0].type"),
    ([{"type": "skirt", "length": "ankle"}], "length must be one of"),
    ([{"type": "jeans", "colour": "blue"}], "outfit[0].colour")])
def test_an_outfit_that_cannot_be_worn_is_refused_by_name(outfit, words):
    with pytest.raises(ch.CharacterError) as exc:
        ch.clean({**GUY, "outfit": outfit})
    assert words in str(exc.value)


def test_bad_hair_face_and_glasses_are_refused_by_name():
    for raw, words in [({"hair": {"style": "mohawk"}}, "hair.style"), ({"face": {"nose-length": 0.5}}, "no slider"),
                       ({"face": {"chin-width-decr-incr": 3}}, "chin-width-decr-incr"),
                       ({"accessories": [{"type": "glasses", "shape": "heart"}]}, "shape round or square")]:
        with pytest.raises(ch.CharacterError) as exc:
            ch.clean({**GUY, **raw})
        assert words in str(exc.value), raw


def test_a_style_sets_proportions_face_shading_and_colours():
    sheet = ch.clean({**GUY, "style": "shonen_anime", "face": {"chin-width-decr-incr": 0.8}})[0]
    body = ch.body(sheet)
    assert body["style_proportions"]["head"] > 1 and body["style_proportions"]["eyes"] > 1
    assert body["local"]["eye-scale-decr-incr"] == 0.9
    assert body["local"]["chin-width-decr-incr"] == pytest.approx(0.3)  # the style's -0.5 plus the sheet's 0.8
    look = ch.look(sheet)
    assert look["shading"] == "toon" and look["outline"] > 0 and look["glint"] and look["hair"]["volume"] > 1
    real = ch.look(ch.clean(GUY)[0])
    assert real["shading"] == "pbr" and real["outline"] == 0 and not real["glint"]
    gritty = ch.look(ch.clean({**GUY, "style": "gritty_anime", "hair": {"style": "short", "colour": "#6e3b22"}})[0])
    plain = ch.look(ch.clean({**GUY, "hair": {"style": "short", "colour": "#6e3b22"}})[0])
    assert gritty["hair"]["colour"] != plain["hair"]["colour"]  # muted colours
    assert gritty["skin"] == plain["skin"]                      # but the skin keeps its true tone


def test_the_tailor_and_hair_tools_check_against_the_sheet():
    sheet = ch.clean(GUY)[0]
    sink = {}
    tailor = at.character_tailor_tools(sink, sheet)[0]
    assert tailor.fn({"outfit": [{"type": "dress", "colour": "#ff0000"}, {"type": "jeans", "colour": "#000000"}]})[
        "ok"] is False and not sink
    assert tailor.fn({"outfit": [{"type": "hoodie", "colour": "#ff0000"}]})["ok"] and sink["outfit"][0]["type"] == "hoodie"
    hair_sink = {}
    hair = at.character_hair_tools(hair_sink, sheet)[0]
    assert hair.fn({"hair": {"style": "mullet", "colour": "#000000"}})["ok"] is False
    assert hair.fn({"hair": {"style": "spiky", "colour": "#000000"}, "brows": {"thickness": 0.9}})["ok"]
    assert hair_sink["brows"]["thickness"] == 0.9
    # the new fields: how a garment is worn, a beard and a moustache
    assert tailor.fn({"outfit": [{"type": "tshirt", "colour": "#f2f2f2", "length": "tucked"},
                                 {"type": "leather_jacket", "colour": "#1c1c1e", "closure": "half", "details": "plain"}]})["ok"]
    assert [g.get("closure") for g in sink["outfit"]] == [None, "half"]
    assert tailor.fn({"outfit": [{"type": "tshirt", "colour": "#f2f2f2", "closure": "half"}]})["ok"] is False
    assert hair.fn({"hair": {"style": "quiff", "colour": "#3b2a1e", "beard": "goatee", "moustache": "thin"}})["ok"]
    assert hair_sink["hair"]["beard"] == "goatee" and hair_sink["hair"]["moustache"] == "thin"
    props = tailor.schema["properties"]["outfit"]["items"]["properties"]
    assert {"closure", "details"} <= set(props) and "tucked" in props["length"]["enum"]
    assert "beard" in hair.schema["properties"]["hair"]["properties"]


def test_a_person_is_scored_by_the_one_critic_with_its_face_and_rig():
    from modelgen.tools import review
    rubric = at.load_rubric(None, {"family": "person"})
    assert rubric["kind"] == "person"
    assert [c["id"] for c in rubric["criteria"]] == ["silhouette", "proportions", "parts", "surface", "materials",
                                                     "face", "rig"]
    assert {"clothes_cover", "skinned", "feet_planted", "stance"} <= set(review.criteria("person")[-1]["caps"])



def test_skin_through_the_clothes_fails_the_cover_gate():
    sheet = ch.clean(GUY)[0]
    made = {"height": sheet["height_cm"] / 100, "ground": 0.0, "parts": {}}
    good = checks.character_checks(made, _rig(poke={"rest": {"checked": 60, "through": 1, "share": 0.017}}), sheet)
    assert good["gates"]["clothes_cover"]["pass"]
    bad = checks.character_checks(made, _rig(poke={"arms_up": {"checked": 60, "through": 12, "share": 0.2}}), sheet)
    assert not bad["gates"]["clothes_cover"]["pass"] and "arms_up" in bad["gates"]["clothes_cover"]["detail"]


# --- stage 3: clips ---------------------------------------------------------------------------------

from modelgen.tools import clips as clip_lib  # noqa: E402

needs_library = pytest.mark.skipif(not clip_lib.available(), reason="the animation library is not on this PC")


@needs_library
def test_the_library_lists_its_clips_and_the_everyday_set_is_in_it():
    names = clip_lib.available()
    assert len(names) >= 40 and "A_TPose" not in names
    assert set(clip_lib.DEFAULT) <= set(names)


@needs_library
def test_a_sheet_takes_default_all_or_named_clips():
    assert ch.clean(GUY)[0]["clips"] == list(clip_lib.DEFAULT)
    assert len(ch.clean({**GUY, "clips": "all"})[0]["clips"]) == len(clip_lib.available())
    assert ch.clean({**GUY, "clips": ["walk_loop", "PUNCH_JAB", "Walk_Loop"]})[0]["clips"] == ["Walk_Loop", "Punch_Jab"]
    with pytest.raises(ch.CharacterError) as exc:
        ch.clean({**GUY, "clips": ["moonwalk"]})
    assert "no clip 'moonwalk'" in str(exc.value)


@needs_library
def test_the_build_step_moves_library_clips_instead_of_the_test_clip():
    step = ch.build_step(ch.clean({**GUY, "clips": ["Walk_Loop"]})[0])
    assert step["library_clips"] == ["Walk_Loop"] and step["library"].endswith("UAL1_Standard.glb")
    assert step["clips"] == []
    assert clip_lib.nice("Armature|Walk_Loop") == "walk_loop"


@pytest.mark.blender
@needs_library
def test_a_character_job_carries_its_library_clips_in_every_file():
    sheet, assumed = ch.clean({**GUY, "clips": ["Idle_Loop", "Walk_Loop", "Punch_Jab"]})
    proj = db.create_project("clips", "a cool guy", options={"character": sheet, "assumed": assumed})
    out = asyncio.run(pipeline._run_character(proj["name"], sheet, assumed))
    folder = pipeline.version_dir(proj["name"], out["version"])
    assert out["ok"] and out["passed"], json.loads((folder / "checks.json").read_text(encoding="utf-8"))["gates"]
    for path in [folder / "exports" / f"{proj['name']}.glb", folder / "game" / f"{proj['name']}_LOD2.glb"]:
        data = path.read_bytes()
        gltf = json.loads(data[20:20 + int.from_bytes(data[12:16], "little")])
        assert sorted(a["name"] for a in gltf["animations"]) == ["idle_loop", "punch_jab", "walk_loop"], path.name
    record = json.loads((folder / "clips.json").read_text(encoding="utf-8"))
    assert [c["name"] for c in record["clips"]] == ["idle_loop", "punch_jab", "walk_loop"]
    assert (folder / "renders" / "sheet_clips.jpg").is_file()


MOTION_PROBE = '''
import json
import bpy
OUT = {out!r}


def assemble(parts):
    arm = next(o for o in bpy.data.objects if o.type == "ARMATURE" and o.get("mg_rig"))
    def at(name):
        return arm.matrix_world @ arm.pose.bones[name].head
    rest = {{f: (arm.matrix_world @ arm.data.bones[f].head_local) for f in ("foot_l", "foot_r", "thigh_l", "thigh_r")}}
    found = {{"hips": rest["thigh_l"].x - rest["thigh_r"].x, "ankle": rest["foot_l"].z, "clips": {{}}, "keys": {{}}}}
    for name in ("idle_loop", "punch_jab"):
        arm.animation_data.action = bpy.data.actions[name]
        a, b = (int(v) for v in bpy.data.actions[name].frame_range)
        rows = []
        for f in (a, (a + b) // 2, b):
            bpy.context.scene.frame_set(f)
            rows.append([at("foot_l").x - at("foot_r").x, min(at("foot_l").z, at("foot_r").z)])
        found["clips"][name] = rows
    for o in bpy.data.objects:
        keys = o.data.shape_keys if o.type == "MESH" else None
        if keys:
            basis = keys.key_blocks[0].data
            found["keys"][o.name] = {{kb.name: [min(kb.data[i].co.z - basis[i].co.z for i in range(len(basis))),
                                               max((kb.data[i].co - basis[i].co).length for i in range(len(basis)))]
                                     for kb in keys.key_blocks[1:]}}
    json.dump(found, open(OUT, "w"))
'''


@pytest.mark.blender
@needs_library
def test_library_stances_stand_like_the_library_and_the_face_has_its_shape_keys_in_every_game_file(tmp_path):
    # the hardest case: the leather-jacket guy (wide hips, legs splayed at rest) in Idle and Punch Jab.
    # The library's own stance has the ankles 0.36 m apart over hips 0.18 m apart; before the legs'
    # rest directions were matched this body stood 0.58 m wide with bowed knees.
    sheet = ch.clean({**GUY, "clips": ["Idle_Loop", "Punch_Jab"], "hair": {"style": "undercut", "colour": "#3b2a1e"},
                      "outfit": [{"type": "tshirt", "colour": "#f2f2f2"}, {"type": "jeans", "colour": "#2f3e5c"},
                                 {"type": "boots", "colour": "#1c1c1e"}, {"type": "leather_jacket", "colour": "#1c1c1e"}]})[0]
    probe = tmp_path / "probe.py"
    probe.write_text(MOTION_PROBE.format(out=str(tmp_path / "probe.json")), encoding="utf-8")
    blend = tmp_path / "guy.blend"
    steps = [ch.build_step(sheet), {"kind": "assembly", "file": str(probe), "label": "probe the clips"},
             {"kind": "save", "path": str(blend), "label": "save"}]
    result = blender.run_job(steps, timeout=900)
    assert result.ok, result.traceback
    made = result.outputs["character"]
    assert made["expressions"][:3] == ["blink_l", "blink_r", "blink"] and "mouth_open" in made["expressions"]
    assert {"teeth", "tongue"} <= set(made["parts"])
    found = json.loads((tmp_path / "probe.json").read_text(encoding="utf-8"))
    for name, rows in found["clips"].items():
        for wide, low in rows:
            assert wide < found["hips"] + 0.26, (name, wide)              # the library's 0.18 of stance, and a little
            assert abs(low - found["ankle"]) < 0.015, (name, low)         # the planted foot on the floor
    keys = found["keys"]
    assert keys["body"]["blink"][0] < -0.004                             # the upper lids come down
    assert keys["body"]["mouth_open"][1] > 0.008 and keys["teeth"]["mouth_open"][1] > 0.004  # the jaw takes the teeth
    assert keys["teeth"]["blink"][1] < 1e-6 and "smile" in keys["eyelashes"] and "angry" in keys["brows"]
    result = blender.run_job([blender.game_step(tmp_path / "game", "guy", 20000, [0.5, 0.2])], open_blend=blend,
                             timeout=900)
    assert result.ok, result.traceback
    for name in ("guy_game.glb", "guy_LOD2.glb"):
        data = (tmp_path / "game" / name).read_bytes()
        gltf = json.loads(data[20:20 + int.from_bytes(data[12:16], "little")])
        meshes = {m["name"].split(".")[0]: m for m in gltf["meshes"]}
        for part in ("body", "teeth", "tongue"):
            assert "blink" in (meshes[part].get("extras") or {}).get("targetNames", []), (name, part)
            assert len(meshes[part]["primitives"][0]["targets"]) == len(made["expressions"]), (name, part)


DRESS_PROBE = '''
import json
import bpy
OUT = {out!r}


def assemble(parts):
    arm = next(o for o in bpy.data.objects if o.type == "ARMATURE" and o.get("mg_rig"))
    skirt = next(o for o in bpy.data.objects if o.type == "MESH" and o.name.startswith("dress_skirt")
                 and not o.get("mg_outline"))
    shell = next((o for o in bpy.data.objects if o.get("mg_outline") == skirt.name), None)
    legs = {{b: arm.data.bones[b]["mg_collider"] for b in ("thigh_l", "thigh_r", "calf_l", "calf_r")}}
    def into_legs(p):
        for b, r in legs.items():
            pb = arm.pose.bones[b]
            h, t = arm.matrix_world @ pb.head, arm.matrix_world @ pb.tail
            ab = t - h
            s = max(0.0, min(1.0, (p - h).dot(ab) / ab.length_squared))
            if (p - (h + ab * s)).length < 0.8 * r:
                return True
        return False
    act = bpy.data.actions["walk_loop"]
    arm.animation_data.action = act
    a, b = (int(v) for v in act.frame_range)
    worst = 0
    for f in range(a, b + 1, 2):
        bpy.context.scene.frame_set(f)
        dg = bpy.context.evaluated_depsgraph_get()
        me = skirt.evaluated_get(dg).to_mesh()
        worst = max(worst, sum(1 for v in me.vertices if into_legs(skirt.matrix_world @ v.co)))
        skirt.evaluated_get(dg).to_mesh_clear()
    hems = [json.loads(bn["mg_spring"]).get("hem") for bn in arm.data.bones if bn.get("mg_spring")
            and bn.name.startswith("spring_dress_skirt")]
    json.dump({{"worst": worst, "verts": len(skirt.data.vertices),
               "shell_groups": sorted({{g.name.split("_")[0] for g in shell.vertex_groups}}) if shell else None,
               "hems": hems}}, open(OUT, "w"))
'''


@pytest.mark.blender
@needs_library
def test_a_knee_dress_walks_without_the_legs_coming_through_or_its_inside_showing(tmp_path):
    # the hardest case of stage 4's known issue: a drawn girl's knee dress in Walk. Its chains are
    # one hem (neighbours may part 5%, links between joints are kept out of the legs too), and the
    # black ink outline follows the dress onto its chains (it stood still and showed through)
    sheet = ch.clean({"name": "anime girl", "age": 17, "sex": "female", "build": "slim", "style": "shonen_anime",
                      "hair": {"style": "long", "colour": "#e0457b"}, "clips": ["Walk_Loop"],
                      "outfit": [{"type": "dress", "colour": "#2b4c9a", "length": "knee"},
                                 {"type": "flats", "colour": "#f2f2f2"}]})[0]
    probe = tmp_path / "probe.py"
    probe.write_text(DRESS_PROBE.format(out=str(tmp_path / "probe.json")), encoding="utf-8")
    result = blender.run_job([ch.build_step(sheet), ch.report_step(),
                              {"kind": "assembly", "file": str(probe), "label": "probe the dress"}], timeout=900)
    assert result.ok, result.traceback
    found = json.loads((tmp_path / "probe.json").read_text(encoding="utf-8"))
    assert found["shell_groups"] and "spring" in found["shell_groups"]       # the outline swings with the dress
    assert len(found["hems"]) == 12 and all(h and h["closed"] for h in found["hems"])
    assert all(0.03 <= r <= 0.06 for h in found["hems"] for r in h["radii"])
    assert found["worst"] <= 0.01 * found["verts"], found                    # no leg through the dress
    cover = result.outputs["character"]["springs"]["cover"]
    assert set(cover) == {"walk_loop"}
    gates = checks.character_checks(result.outputs["character"], result.outputs["rig_report"], sheet)["gates"]
    assert gates["clothes_cover"]["pass"], gates["clothes_cover"]


# --- words: who is a person ------------------------------------------------------------------------

@pytest.mark.parametrize("text", ["a cool guy", "old woman with a cane", "baby girl", "a nerd", "teenage boy",
                                  "an anime character", "dragon ball style character", "grandpa",
                                  "a soldier", "a realistic character for my game"])
def test_a_person_word_picks_the_person_family(text):
    assert families.guess(text) == "person" and families.person_word(text)


DIRECTOR_REWRITE = ("A cool guy in a leather jacket. Realistic style game character. Defaults: adult man, around "
                    "1.80 m tall, confident relaxed look, black leather biker jacket over a plain white or dark "
                    "t-shirt, dark slim jeans, black boots, short styled dark hair, light stubble. For game use with "
                    "a game skeleton, rendered in a neutral standing pose. Original person, not copying any named "
                    "character.")


@pytest.mark.parametrize("text", [DIRECTOR_REWRITE, "a woman, rigged with a game skeleton, for animation",
                                  "a teenage girl in a T-pose, rigged for animation",
                                  "an old man with a skeleton rig for Unity"])
def test_a_person_described_for_a_game_rig_is_still_a_person(text):
    assert families.guess(text) == "person"


@pytest.mark.parametrize("text", ["a human skeleton", "a spooky skeleton man", "a skeleton warrior with a sword"])
def test_a_skeleton_is_a_species_of_the_people_path(text):
    # since Stage 4 of OBJECTS_PLAN.md: a bare skeleton is built on the people rig (species "skeleton")
    assert families.person_word(text) and families.guess(text) == "person"


@pytest.mark.parametrize("text", ["a skeleton key", "chef's knife", "a woman's handbag", "a soldier helmet", "boy's bicycle",
                                  "a baby's crib", "a firefighter helmet with a visor"])
def test_a_skeleton_or_a_thing_a_person_owns_is_not_a_person(text):
    assert not families.person_word(text) and families.guess(text) != "person"


@pytest.mark.parametrize("text", ["a chef holding a knife", "a soldier in a helmet", "a woman with a handbag",
                                  "a girl's older brother, a teenage boy"])
def test_a_person_with_a_thing_is_still_a_person(text):
    assert families.guess(text) == "person"


def test_the_title_finds_a_person_when_the_request_buries_it():
    assert pipeline.asks_for_person("a figure for my game, standing", "cool leather jacket guy")
    assert not pipeline.asks_for_person("a red mug", "red mug")


def test_a_figure_that_is_a_person_goes_to_the_character_path_not_the_forms_path(monkeypatch):
    proj = db.create_project("dancer", "a dancing figure for my game")
    monkeypatch.setattr(pipeline, "_try_library", lambda *a, **k: _none())
    monkeypatch.setattr(config, "blender_path", lambda: "blender.exe")
    called = {}

    async def try_character(project, request, changes, next_version, force=False):
        called["force"] = force
        return {"ok": True, "character": True, "version": 1} if force else None

    async def sort(project, text, title=None):
        return "person"

    monkeypatch.setattr(pipeline, "_try_character", try_character)
    monkeypatch.setattr(pipeline, "_sort_request", sort)
    monkeypatch.setattr(pipeline, "_design_and_build", lambda *a, **k: pytest.fail("a person is never built as forms"))
    monkeypatch.setattr(ch, "available", lambda: True)
    out = asyncio.run(pipeline._run(proj["name"], "a dancing figure for my game", None))
    assert out["character"] and called["force"] is True



async def _none():
    return None


@pytest.mark.parametrize("text, family", [("a robot man", "creature"), ("a cartoon dog", "character"),
                                          ("a dragon", "creature"), ("statue of a woman", "character"),
                                          ("a park with people", "scene"), ("car engine piston", "mechanical")])
def test_robots_animals_statues_scenes_and_parts_are_not_people(text, family):
    assert families.guess(text) == family
    assert family == "scene" or not families.person_word(text)


def test_a_person_skips_the_ready_made_catalogue(monkeypatch):
    proj = db.create_project("guy", "a cool guy")
    monkeypatch.setattr(pipeline, "_library_on", lambda: True)
    monkeypatch.setattr(pipeline.asset_catalog, "search", lambda *a, **k: pytest.fail("no catalogue search"))
    monkeypatch.setattr(pipeline.asset_catalog, "load", lambda: [])
    assert asyncio.run(pipeline._try_library(proj["name"], "a cool guy", None, False)) is None


def test_a_person_has_its_own_triangle_limit():
    assert families.budget("person") == 20000


# --- the designer's tool ------------------------------------------------------------------------------

def test_the_designer_tool_checks_the_sheet_and_names_the_field():
    sink = {}
    submit = at.character_designer_tools(sink)[0]
    bad = submit.fn({"character": {"age": 200}})
    assert bad["ok"] is False and "age" in bad["error"] and not sink
    good = submit.fn({"character": GUY, "notes": "an original character"})
    assert good["ok"] and sink["character"]["build"] == "athletic" and good["character"].startswith("a 26-year-old man")


def test_the_designer_writes_the_sheet_for_a_request_in_words(monkeypatch):
    proj = db.create_project("nerd", "a nerd")
    seen = {}

    async def agent(name, prompt, tools, **kw):
        seen.setdefault("order", []).append(name)
        if name == "character_designer":
            seen["name"], seen["prompt"] = name, prompt
            tools[0].fn({"character": {"name": "nerd", "age": 22, "sex": "male", "build": "slim",
                                       "look": "glasses, a hoodie"}})
        elif name == "character_tailor":
            assert "hoodie" in prompt and "cardigan" in prompt  # the look and the garment list
            tools[0].fn({"outfit": [{"type": "hoodie", "colour": "#445566"}, {"type": "chinos", "colour": "#c2b08a"},
                                    {"type": "sneakers", "colour": "#333333"}],
                         "accessories": [{"type": "glasses", "shape": "square"}]})
        elif name == "character_hair":
            assert "spiky" in prompt and "chin-width-decr-incr" in prompt
            tools[0].fn({"hair": {"style": "short", "colour": "#3b2a1e"}, "face": {"chin-width-decr-incr": -0.3}})
        return None

    built = {}

    async def run_character(project, sheet, assumed, notes=""):
        built.update(sheet=sheet, assumed=assumed)
        return {"ok": True, "character": True, "version": 1}

    monkeypatch.setattr(runner, "run_agent", agent)
    monkeypatch.setattr(pipeline, "_run_character", run_character)
    monkeypatch.setattr(ch, "available", lambda: True)
    out = asyncio.run(pipeline._try_character(proj["name"], "a nerd", None, False))
    assert out["character"] and seen["name"] == "character_designer" and '"build"' in seen["prompt"]
    assert seen["order"][0] == "character_designer" and set(seen["order"][1:]) == {"character_tailor", "character_hair"}
    sheet = built["sheet"]
    assert sheet["build"] == "slim" and sheet["look"] == "glasses, a hoodie"
    assert [g["type"] for g in sheet["outfit"]] == ["hoodie", "chinos", "sneakers"]
    assert sheet["accessories"][0]["shape"] == "square" and sheet["face"] == {"chin-width-decr-incr": -0.3}
    assert not any(a.startswith(("outfit:", "hair:")) for a in built["assumed"])  # chosen, not defaulted


def test_a_request_that_is_not_a_person_is_left_to_the_other_paths(monkeypatch):
    proj = db.create_project("lantern", "brass lantern")
    called = []

    async def agent(name, prompt, tools, **kw):
        called.append(name)
        assert name == "sorter", "no designer for a lantern"
        tools[0].fn({"kind": "thing"})

    monkeypatch.setattr(runner, "run_agent", agent)
    monkeypatch.setattr(ch, "available", lambda: True)
    assert asyncio.run(pipeline._try_character(proj["name"], "brass lantern", None, False)) is None
    assert called == ["sorter"]


# --- routing: which requests the character path builds ----------------------------------------------

# True: the words say a person (the character path); False: the words say it is not one; None: the
# words cannot tell and the short AI check decides.
ROUTES = [
    # roles
    ("a wizard", True), ("a knight", True), ("a pirate", True), ("a ninja", True), ("a king", True),
    ("a queen", True), ("a samurai", True), ("a prince", True), ("a princess", True),
    ("a superhero with a cape", True), ("a viking warrior", True), ("a cowboy", True), ("a sailor", True),
    ("a fighter pilot", True), ("a detective with a magnifying glass", True), ("a monk in robes", True),
    ("an archer", True), ("a hunter", True), ("a samurai with a katana", True),
    ("a knight in shining armour", True), ("a witch on a broom", True), ("a medieval blacksmith", True),
    ("a game character, a knight", True), ("a cool guy", True), ("an anime character", True),
    # Arabic-speaking users' typical English
    ("a old man sitting", True), ("an egyptian farmer in galabeya", True), ("a girl wearing hijab", True),
    ("a belly dancer", True), ("a pharaoh", True), ("a bride in white dress", True),
    ("a mother holding a baby", True), ("a taxi driver", True), ("a man on a bicycle", True),
    # a thing a person owns, wears or uses
    ("a knight's sword", False), ("a pirate hat", None), ("a samurai helmet", None), ("a wizard staff", False),
    ("a ninja star", None), ("a crown for a queen", None), ("a sword for the knight", False),
    ("a pirate ship", None), ("a witch broom", None), ("a princess dress", None), ("a pilot helmet", None),
    ("a pirate chest", False), ("a king size bed", False), ("a chess king", False), ("a king chess piece", False),
    ("a queen bee", False),
    # robots, statues and toys
    ("a robot knight", False), ("a ninja robot", False), ("a knight statue", False), ("a pharaoh statue", False),
    ("a wizard figurine", False), ("a knight action figure", False), ("a cowboy doll", False),
    # species on the same body (tools.character.SPECIES); other creatures are not people
    ("an elf archer", True), ("an orc warrior", True), ("a zombie", True), ("an alien soldier", True),
    ("a humanoid robot", True), ("an android", True), ("a robot dog", False), ("an alien spaceship", False),
    ("an alien creature with tentacles", False), ("elf ears", None),
    ("a skeleton warrior", True), ("a vampire", True), ("a dragon", False), ("a goblin", True),
    # scenes with people
    ("a market with merchants", False), ("a street with people walking", False),
    ("a park with a knight statue", False),
    # unclear words
    ("a figure for my game", None), ("a barista", None), ("a football player", None), ("a hero", None),
    ("a sword", False), ("a lantern", None), ("stylised hero figure", None), ("a red mug", False),
]


@pytest.mark.parametrize("text, person", ROUTES)
def test_each_request_routes_as_intended(text, person):
    assert pipeline.asks_for_person(text) is person
    assert (families.guess(text) == "person") is (person is True)


def test_a_human_role_is_no_longer_the_old_stylised_family():
    rx = dict(families._GUESS)["character"]
    for word in ("knight", "soldier", "people", "human", "person"):
        assert not rx.search(word), word


def _sorting(monkeypatch, answer=None, delay=0.0, error=None):
    """The sorter faked: it answers `answer` (or nothing) after `delay` seconds; the designer's steps
    are faked too, and what ran is listed."""
    calls = []

    async def agent(name, prompt, tools, **kw):
        calls.append(name)
        if name != "sorter":
            pytest.fail(f"only the sorter runs here, not {name}")
        await asyncio.sleep(delay)
        if answer:
            tools[0].fn({"kind": answer})
        return type("R", (), {"error": error})()

    async def designer(project, text, before=None):
        calls.append("designer")
        return {"sheet": dict(GUY), "assumed": [], "notes": ""}

    async def dress(project, text, sheet):
        return sheet, ""

    async def run_character(project, sheet, assumed, notes=""):
        return {"ok": True, "character": True, "version": 1}

    monkeypatch.setattr(runner, "run_agent", agent)
    monkeypatch.setattr(pipeline, "_designer", designer)
    monkeypatch.setattr(pipeline, "_dress", dress)
    monkeypatch.setattr(pipeline, "_run_character", run_character)
    monkeypatch.setattr(ch, "available", lambda: True)
    return calls


@pytest.mark.parametrize("text", ["a wizard", "a red mug", "a knight statue"])
def test_clear_words_never_ask_the_sorter(monkeypatch, text):
    calls = _sorting(monkeypatch, "thing")
    proj = db.create_project("clear", text)
    asyncio.run(pipeline._try_character(proj["name"], text, None, False))
    assert "sorter" not in calls


def test_the_sorter_sends_an_unclear_person_to_the_character_path(monkeypatch):
    calls = _sorting(monkeypatch, "person")
    proj = db.create_project("barista", "a barista")
    out = asyncio.run(pipeline._try_character(proj["name"], "a barista", None, False))
    assert out["character"] and calls == ["sorter", "designer"]


@pytest.mark.parametrize("answer", ["thing", "humanoid_creature", "non_humanoid"])
def test_anything_else_the_sorter_says_leaves_it_to_the_other_paths(monkeypatch, answer):
    calls = _sorting(monkeypatch, answer)
    proj = db.create_project("lantern", "a lantern")
    assert asyncio.run(pipeline._try_character(proj["name"], "a lantern", None, False)) is None
    assert calls == ["sorter"]


def test_a_slow_or_failed_sorter_falls_back_to_not_a_person(monkeypatch):
    real = config.get
    monkeypatch.setattr(config, "get", lambda section, key, default=None:
                        0.05 if (section, key) == ("characters", "sort_timeout_s") else real(section, key, default))
    _sorting(monkeypatch, "person", delay=1.0)
    proj = db.create_project("slow", "a barista")
    assert asyncio.run(pipeline._try_character(proj["name"], "a barista", None, False)) is None
    _sorting(monkeypatch, None, error="limit hit: error_max_turns")
    proj = db.create_project("failed", "a barista")
    assert asyncio.run(pipeline._try_character(proj["name"], "a barista", None, False)) is None


def test_no_sorter_runs_when_the_body_data_is_missing(monkeypatch):
    calls = _sorting(monkeypatch, "person")
    monkeypatch.setattr(ch, "available", lambda: False)
    proj = db.create_project("nobody", "a barista")
    assert asyncio.run(pipeline._try_character(proj["name"], "a barista", None, False)) is None
    assert calls == []


def test_the_sorter_tool_takes_only_its_kinds():
    sink = {}
    classify = at.sorter_tools(sink)[0]
    assert classify.fn({"kind": "wizard"})["ok"] is False and not sink
    assert classify.fn({"kind": "Person"})["ok"] and sink["kind"] == "person"


def test_a_next_version_with_no_changes_is_refused(monkeypatch):
    proj = db.create_project("guy", "a cool guy")
    folder = pipeline.version_dir(proj["name"], 1)
    folder.mkdir(parents=True)
    (folder / "plan.json").write_text(json.dumps({"kind": "character", "character": ch.clean(GUY)[0]}), encoding="utf-8")
    db.add_version(proj["name"], 1)
    db.update_version(proj["name"], 1, status="done", passed=1)
    out = asyncio.run(pipeline._try_character(proj["name"], None, None, True))
    assert out["ok"] is False and "say what to change" in out["error"]


def _reviewed_guy(monkeypatch, changes):
    proj = db.create_project("guy", "a cool guy")
    folder = pipeline.version_dir(proj["name"], 1)
    folder.mkdir(parents=True)
    (folder / "plan.json").write_text(json.dumps({"kind": "character", "character": ch.clean(GUY)[0]}), encoding="utf-8")
    db.add_version(proj["name"], 1)
    db.update_version(proj["name"], 1, status="done", passed=0, score=62,
                      review={"score": 62, "summary": "plain", "changes": changes})
    db.update_project(proj["name"], base_version=1)
    seen = {}

    async def designer(project, text, before=None):
        seen["text"] = text
        return {"sheet": ch.clean({**before, "age": 40})[0], "assumed": [], "notes": ""}

    async def build(project, sheet, assumed, notes=""):
        seen["age"] = sheet["age"]
        return {"ok": True, "character": True, "version": 2}

    monkeypatch.setattr(pipeline, "_designer", designer)
    monkeypatch.setattr(pipeline, "_run_character", build)
    return proj, seen


def test_a_next_version_with_no_words_makes_the_critics_changes(monkeypatch):
    proj, seen = _reviewed_guy(monkeypatch, [{"target": "character", "parameter": "age", "change": "ten years older"},
                                              {"target": "character", "change": "a red jacket instead of the black"}])
    assert pipeline.open_changes(proj["name"]) == 2
    out = asyncio.run(pipeline._try_character(proj["name"], None, None, True))
    assert out["version"] == 2 and seen["age"] == 40
    assert "ten years older" in seen["text"] and "a red jacket" in seen["text"] and "critic" in seen["text"]


def test_a_reviewed_character_that_needs_nothing_is_still_refused_without_words(monkeypatch):
    proj, _ = _reviewed_guy(monkeypatch, [])
    out = asyncio.run(pipeline._try_character(proj["name"], None, None, True))
    assert out["ok"] is False and "say what to change" in out["error"]


def test_the_persons_own_words_are_not_mixed_with_the_critics_changes(monkeypatch):
    proj, seen = _reviewed_guy(monkeypatch, [{"target": "character", "change": "a red jacket"}])
    monkeypatch.setattr(pipeline.change_router, "direct_character", lambda *a, **k: None)
    asyncio.run(pipeline._try_character(proj["name"], None, "give him glasses", True))
    assert seen["text"] == "give him glasses"


def test_the_report_of_a_reviewed_character_gives_its_score_and_first_changes(monkeypatch):
    proj = db.create_project("guy", "a cool guy")
    monkeypatch.setattr("modelgen.director.version_card", lambda *a, **k: None)
    pipeline._report_character(proj["name"], {"version": 1, "summary": "A man.", "score": 71.0, "review": "Good clothes.",
                                              "changes": [{"change": "a darker jacket"}], "assumed": []})
    text = db.messages()[-1]["text"]
    assert "71/100" in text and "a darker jacket" in text and "Build next version" in text


# --- the look the tools build -------------------------------------------------------------------------

def test_every_garment_says_how_it_hangs_and_every_shoe_how_it_is_made():
    import ast
    source = (config.PACKAGE / "bpy_lib" / "character_parts.py").read_text(encoding="utf-8")
    node = next(n for n in ast.parse(source).body if isinstance(n, ast.Assign)
                and any(getattr(t, "id", None) == "GARMENTS" for t in n.targets))
    table = ast.literal_eval(node.value)
    for name, g in table.items():
        if g["kind"] == "shoes":
            assert {"height", "sole", "heel", "toe"} <= set(g), name
        elif g["kind"] in ("top", "bottom", "dress", "onesie"):
            assert 0.0 <= g["fit"] <= 1.0, name
    assert table["boots"]["height"] > table["sneakers"]["height"] > table["flats"]["height"]
    assert table["leggings"]["fit"] == 0 and table["leather_jacket"]["collar"] > 0 and table["leather_jacket"]["zip"]
    # ankle boots: a shaft ending about 9 cm above the ankle bone, a blunt toe, a thick sole, a pull tab
    boots = table["boots"]
    assert 0.07 <= boots["height"] <= 0.12 and boots["shaft"] > 0.008 and boots["sole"] >= 0.025
    assert boots["toe_shape"] == "round" and boots["tab"] and table["shoes"]["toe_shape"] == "almond"
    # every shoe says its toe's shape and its sole's kind; the kinds differ in outline, not only colour
    shoes = {k: g for k, g in table.items() if g["kind"] == "shoes"}
    assert set(shoes) == set(ch.SHOE_TYPES)
    assert all(g["toe_shape"] in ch.TOE_SHAPES and g["sole_kind"] in ("cup", "wedge", "heeled", "lug", "flat")
               for g in shoes.values())
    assert shoes["tall_boots"]["height"] > shoes["work_boots"]["height"] > shoes["boots"]["height"]
    assert shoes["chelsea_boots"]["gore"] and not shoes["chelsea_boots"].get("laces") and shoes["loafers"]["strap"]
    assert shoes["sneakers"]["sole_kind"] == "cup" and shoes["runners"]["sole_kind"] == "wedge"
    # a coat has lapels, a closed front with buttons and pockets; a onesie covers the feet
    assert table["coat"]["lapel"] > 0 and table["coat"]["buttons"] and table["coat"]["pockets"]
    assert table["onesie"]["feet"] and table["onesie"]["fit"] <= 0.3 and table["dress"]["flare"] > 0.18
    # an open front is a V: narrow at the hem, wider at the chest; a leather jacket is a biker's
    for name in ("jacket", "leather_jacket", "cardigan", "coat"):
        assert 0 < table[name]["open_hem"] < table[name]["open"], name
    biker = table["leather_jacket"]
    assert biker["belt"] and biker["epaulettes"] and biker["biker"] and biker["lapel"] > 0.2
    looks = ast.literal_eval(next(n for n in ast.parse(source).body if isinstance(n, ast.Assign)
                                  and any(getattr(t, "id", None) == "HAIR_LOOK" for t in n.targets)).value)
    assert set(looks) == set(ch.HAIR_STYLES) - {"bald"}
    for style in ("undercut", "quiff", "fade"):  # short sides of real hair down to the ears, not shaved
        assert looks[style]["sides"]["length"] > 0, style
        assert looks[style]["sides"].get("fade", 0) == 0, style
    assert looks["quiff"]["quiff"] > looks["undercut"]["quiff"] > 0
    # one front hairline for every style (hair starts on it: no style has its own, higher one)
    assert source.count("HAIRLINE") >= 2 and "hairline = eye_z + HAIRLINE * (m.top - eye_z)" in source


def test_garment_fields_say_how_it_is_worn_and_are_refused_by_name():
    outfit = [{"type": "tshirt", "colour": "#f2f2f2", "length": "tucked"}, {"type": "jeans", "colour": "#2f3e5c"},
              {"type": "boots", "colour": "#1c1c1e"},
              {"type": "leather_jacket", "colour": "#1c1c1e", "closure": "half", "details": "biker"}]
    sheet = ch.clean({**GUY, "outfit": outfit})[0]
    worn = {g["type"]: g for g in sheet["outfit"]}
    assert worn["tshirt"]["length"] == "tucked" and worn["leather_jacket"]["closure"] == "half"
    assert worn["leather_jacket"]["details"] == "biker" and "closure" not in worn["tshirt"]
    plain = ch.clean({**GUY, "outfit": [{"type": "tshirt", "colour": "#f2f2f2"}, {"type": "coat", "colour": "#4a3a2c"},
                                        {"type": "jeans", "colour": "#2f3e5c"}]})[0]
    kinds = {g["type"]: g for g in plain["outfit"]}
    assert kinds["tshirt"]["length"] == "normal" and kinds["coat"]["closure"] == "closed"
    for bad, words in (({"type": "tshirt", "colour": "#ffffff", "closure": "half"}, "closure"),
                       ({"type": "jacket", "colour": "#222222", "details": "biker"}, "details"),
                       ({"type": "leather_jacket", "colour": "#222222", "closure": "zipped"}, "closure"),
                       ({"type": "tshirt", "colour": "#ffffff", "length": "midi"}, "length"),
                       ({"type": "jeans", "colour": "#222222", "length": "tucked"}, "length")):
        with pytest.raises(ch.CharacterError, match=words):
            ch.clean({**GUY, "outfit": [bad]})


def test_a_beard_and_a_moustache_on_a_man_and_never_on_a_child():
    man = ch.clean({**GUY, "hair": {"style": "quiff", "colour": "#3b2a1e", "beard": "short", "moustache": "full"}})[0]
    assert man["hair"]["beard"] == "short" and man["hair"]["moustache"] == "full"
    shadow = ch.clean({**GUY, "hair": {"style": "fade", "colour": "#3b2a1e", "beard": "stubble"}})[0]
    assert shadow["hair"]["stubble"] == 0.6
    child = ch.clean({"age": 9, "sex": "male", "hair": {"style": "short", "colour": "#3b2a1e", "beard": "full",
                                                        "moustache": "thin"}})[0]
    assert "beard" not in child["hair"] and "moustache" not in child["hair"]
    with pytest.raises(ch.CharacterError, match="beard"):
        ch.clean({**GUY, "hair": {"style": "short", "colour": "#3b2a1e", "beard": "huge"}})


def test_an_unstated_face_skin_and_ancestry_differ_by_person_and_are_fixed_by_the_sheet():
    people = [ch.clean({"age": a, "sex": s, "look": w}) for a, s, w in
              ((26, "male", "a cool guy"), (17, "female", "an anime girl"), (75, "female", "a grandma"),
               (45, "male", "a heavy man"), (0.8, "neutral", ""))]
    assert len({p[0]["skin"] for p in people}) >= 3                      # not one skin for everyone
    assert all(any(a.startswith("ancestry") for a in p[1]) for p in people)
    assert all(p[0]["face"] for p in people)                              # never the average head
    again = ch.clean({"age": 26, "sex": "male", "look": "a cool guy"})[0]
    assert again == people[0][0] and ch.clean(again)[0] == again          # fixed, and cleaning again keeps it
    man, woman = people[0][0]["face"], people[1][0]["face"]
    assert man != woman and ch.face_defaults(people[0][0]) == man
    own = ch.clean({"age": 26, "sex": "male", "face": {"nose-hump-decr-incr": 0.7}})[0]
    assert own["face"] == {"nose-hump-decr-incr": 0.7}                     # a sheet's own face wins whole
    for skin, ancestry in ((p[0]["skin"], p[0]["ancestry"]) for p in people):
        main = ch._main_ancestry(ancestry)
        assert skin in ch.SKIN_RANGE[main]


def test_stubble_is_kept_on_a_man_and_never_on_a_child():
    hair = {"style": "short", "colour": "#1a1a1a", "stubble": 0.6}
    assert ch.clean({**GUY, "hair": hair})[0]["hair"]["stubble"] == 0.6
    assert ch.clean({"age": 8, "sex": "male", "hair": hair})[0]["hair"]["stubble"] == 0.0
    assert "stubble" not in ch.clean({**GUY, "hair": {"style": "short", "colour": "#1a1a1a"}})[0]["hair"]
    with pytest.raises(ch.CharacterError):
        ch.clean({**GUY, "hair": {**hair, "stubble": 3}})
    assert ch.look(ch.clean({**GUY, "hair": hair})[0])["hair"]["stubble"] == 0.6


def test_a_grown_mans_face_starts_leaner_with_thinner_lips_and_the_sheet_still_decides():
    man = ch.body(ch.clean(GUY)[0])["local"]
    assert man["mouth-upperlip-volume-decr-incr"] < 0 and man["mouth-lowerlip-volume-decr-incr"] < 0
    assert man["cheek-bones-decr-incr"] > 0 and set(ch.MALE_FACE) <= set(ch.face_sliders() or ch.MALE_FACE)
    woman = ch.body(ch.clean({**GUY, "sex": "female"})[0])["local"]
    boy = ch.body(ch.clean({"age": 9, "sex": "male"})[0])["local"]
    assert woman["mouth-lowerlip-volume-decr-incr"] > 0 and boy.get("chin-bones-decr-incr", 0) == 0
    # a slider the sheet sets is the sheet's alone; a drawn style keeps its own face
    full = ch.body(ch.clean({**GUY, "face": {"mouth-lowerlip-volume-decr-incr": 0.5}})[0])["local"]
    assert full["mouth-lowerlip-volume-decr-incr"] == 0.5 and full["mouth-upperlip-volume-decr-incr"] < 0
    drawn = ch.body(ch.clean({**GUY, "style": "shonen_anime"})[0])["local"]
    assert "mouth-upperlip-volume-decr-incr" not in drawn


def test_the_face_sliders_offered_cover_the_whole_face_and_all_exist():
    known = set(ch.face_sliders())
    assert len(ch.FACE_SLIDERS) >= 40 and (not known or set(ch.FACE_SLIDERS) <= known)
    for part in ("chin", "cheek", "eye", "nose", "mouth", "forehead", "ear"):
        assert sum(n.startswith(part) for n in ch.FACE_SLIDERS) >= 1, part


# --- the checks ---------------------------------------------------------------------------------------

def _rig(**over):
    return {"rig": True, "bones": 53, "skinned": ["body", "eyes"], "unweighted": {"body": 0, "eyes": 0},
            "max_influences": 4, "stretch": {"arms_up": 1.7, "knee_up": 2.6}, **over}


def test_the_character_checks_pass_a_good_build_and_name_what_fails():
    sheet = ch.clean(GUY)[0]
    made = {"height": sheet["height_cm"] / 100, "ground": 0.0, "parts": {"body": {"faces": 13346}}}
    ok = checks.character_checks(made, _rig(), sheet)
    assert ok["passed"], ok["gates"]
    short = checks.character_checks({**made, "height": 1.5}, _rig(), sheet)
    assert not short["gates"]["correct_size"]["pass"]
    loose = checks.character_checks(made, _rig(unweighted={"body": 12}), sheet)
    assert not loose["gates"]["skinned"]["pass"] and "body (12)" in loose["gates"]["skinned"]["detail"]
    torn = checks.character_checks(made, _rig(stretch={"knee_up": 9.0}), sheet)
    assert not torn["gates"]["skin_follows"]["pass"] and "knee_up" in torn["gates"]["skin_follows"]["detail"]
    bare = checks.character_checks(made, {"rig": False}, sheet)
    assert not bare["gates"]["skeleton"]["pass"]


# --- the /v1 API --------------------------------------------------------------------------------------

@pytest.fixture
def api(monkeypatch):
    monkeypatch.setattr(server.app.state, "run_jobs", False)
    with TestClient(server.app) as c:
        c.headers["X-ModelGen-Key"] = jobs.api_key()
        yield c


def test_get_characters_lists_the_sheet_fields(api):
    out = api.get("/v1/characters").json()
    assert out["fields"]["age"]["unit"] == "years" and "athletic" in out["fields"]["build"]["choices"]
    assert "53-bone" in out["skeleton"]
    assert api.get("/v1/characters", headers={"X-ModelGen-Key": "wrong"}).status_code == 401


def test_a_character_job_is_checked_and_refused_by_name(api):
    bad = api.post("/v1/jobs", json={"client": "village", "character": {"age": -3}})
    assert bad.status_code == 400 and "character.age" in bad.json()["detail"]
    ok = api.post("/v1/jobs", json={"client": "village", "character": GUY, "outputs": ["game"]}).json()
    assert ok["status"] == "queued" and ok["object"] == "a 26-year-old man"
    assert ok["request"]["character"]["build"] == "athletic" and any("height" in a for a in ok["assumed"])


def test_a_character_job_builds_with_no_agent(api, monkeypatch):
    calls = []

    async def build(project, sheet, assumed, notes=""):
        calls.append(project)
        n = db.highest_version_number(project) + 1
        folder = pipeline.version_dir(project, n)
        (folder / "game").mkdir(parents=True)
        (folder / "game" / f"{project}_game.glb").write_bytes(b"glb")
        (folder / "plan.json").write_text(json.dumps({"kind": "character", "character": sheet}), encoding="utf-8")
        (folder / "character.json").write_text(json.dumps({"sheet": sheet, "assumed": assumed, "key": ch.key(sheet)}),
                                               encoding="utf-8")
        db.add_version(project, n)
        db.update_version(project, n, status="done", passed=1)
        return {"ok": True, "character": True, "version": n, "score": None, "passed": True}

    monkeypatch.setattr(pipeline, "_run_character", build)
    monkeypatch.setattr(config, "blender_path", lambda: "blender.exe")

    async def no_agent(*a, **k):
        pytest.fail("no agent may run for a character sent as a sheet")

    monkeypatch.setattr(runner, "run_agent", no_agent)
    first = api.post("/v1/jobs", json={"client": "village", "character": GUY, "outputs": ["game"],
                                       "reuse": False}).json()
    asyncio.run(jobs.run(db.get_job(first["id"])))
    out = jobs.public(db.get_job(first["id"]))
    assert out["status"] == "done" and out["source"] == "character" and out["passed"] and len(calls) == 1
    assert out["cost_usd"] == 0.0 and out["character"]["key"] == ch.key(ch.clean(GUY)[0])
    assert out["main"]["game"].endswith("_game.glb")


# --- judging: the pictures, the critic's prompt, tool faults, rounds, research, the API's review --------

def test_the_new_gates_measure_the_scalp_the_feet_and_the_stance():
    sheet = ch.clean({**GUY, "hair": {"style": "short", "colour": "#222222"}})[0]
    made = {"height": sheet["height_cm"] / 100, "ground": 0.0, "parts": {"body": {"faces": 100}}}
    good = _rig(scalp={"checked": 100, "covered": 95, "share": 0.95},
                feet={"idle_loop": {"seam_m": 0.0, "slide_m": 0.004}, "walk_loop": {"seam_m": 0.0, "slide_m": 0.01},
                      "dance_loop": {"seam_m": 0.0, "slide_m": 0.09, "free": True}},
                stance={"spread": 1.3, "pelvis_off_m": 0.02, "from": "idle_loop"})
    ok = checks.character_checks(made, good, sheet)
    assert ok["passed"], ok["gates"]
    assert {"hair_covers", "feet_planted", "stance"} <= set(ok["gates"])
    assert any("dance" in w for w in ok["warnings"])  # a dance's slide is shown, not held to
    bald_patch = checks.character_checks(made, {**good, "scalp": {"share": 0.55}}, sheet)
    assert not bald_patch["gates"]["hair_covers"]["pass"] and "55%" in bald_patch["gates"]["hair_covers"]["detail"]
    buzz = ch.clean({**GUY, "hair": {"style": "buzz", "colour": "#222222"}})[0]
    assert "hair_covers" not in checks.character_checks(made, {**good, "scalp": {"share": 0.1}}, buzz)["gates"]
    sliding = checks.character_checks(made, {**good, "feet": {"jog_fwd_loop": {"seam_m": 0.05, "slide_m": 0.0},
                                                              "idle_loop": {"seam_m": 0.0, "slide_m": 0.06}}}, sheet)
    detail = sliding["gates"]["feet_planted"]["detail"]
    assert not sliding["gates"]["feet_planted"]["pass"] and "jog fwd loop jumps 5.0 cm" in detail and "idle loop" in detail
    wide = checks.character_checks(made, {**good, "stance": {"spread": 2.56, "pelvis_off_m": 0.03, "from": "idle_loop"}},
                                   sheet)
    assert not wide["gates"]["stance"]["pass"] and "too wide" in wide["gates"]["stance"]["detail"]
    leaning = checks.character_checks(made, {**good, "stance": {"spread": 1.2, "pelvis_off_m": 0.15,
                                                                "from": "idle_loop"}}, sheet)
    assert not leaning["gates"]["stance"]["pass"]
    rest = checks.character_checks(made, {**good, "stance": {"spread": 2.5, "pelvis_off_m": 0.0, "from": "rest"}}, sheet)
    assert "stance" not in rest["gates"]  # no idle clip: the build's A-pose is not a stance
    assert set(checks.character_checks(made, _rig(), sheet)["gates"]).isdisjoint({"hair_covers", "feet_planted",
                                                                                  "stance"})  # not measured: no gate


def test_every_failed_gate_of_a_character_fails_its_verdict():
    from modelgen.tools import acceptance, review
    listing = {"object": "a man", "pose": "", "features": [{"id": 1, "name": "body", "what": "a man", "must": True}],
               "sizes": [], "colours": []}
    tab = acceptance.table(listing, [{"feature": 1, "how": "built", "makes": [], "note": ""}], [], [0.5, 0.3, 1.8])
    raw = {"scores": {"silhouette": 9, "surface": 9, "face": 9, "rig": 9}, "summary": "",
           "features": [{"feature": 1, "mark": "present", "seen": "turntable"}]}
    got, _ = review.clean_review(raw, "person", listing, None, set())
    for gate in ("hair_covers", "feet_planted", "stance", "clothes_cover"):
        one = review.combine([got, got, got], "person", listing, tab,
                             {"gates": {gate: {"pass": False, "detail": "x"}}}, pass_score=50)
        assert not one["verdict"]["passed"] and gate in one["verdict"]["why"], gate
    assert review.combine([got] * 3, "person", listing, tab, {"gates": {"feet_planted": {"pass": False}}})["scores"]["rig"] == 4



def test_a_character_gets_its_face_pose_and_hands_rendered_and_the_critic_sees_them(tmp_path):
    from modelgen.tools import render
    plain = render.final_steps(tmp_path)
    assert not any(s["set"] == "character_views" for s in plain)
    own = [s for s in render.final_steps(tmp_path, character=True) if s["set"] == "character_views"]
    assert len(own) == 1 and own[0]["key"] == "character"
    renders = tmp_path / "renders"
    renders.mkdir()
    for name in ("turntable", "character", "clips"):
        (renders / f"sheet_{name}.jpg").write_bytes(b"jpg")
    assert {"turntable", "character", "clips"} <= set(pipeline._saved_sheets(renders))
    order = at.SHEET_ORDER
    assert order.index("character") < order.index("wireframe") and order[-1] == "clips"



def _person_round(name="guy"):
    proj = db.create_project(name, "a cool guy")
    folder = pipeline.version_dir(proj["name"], 1)
    folder.mkdir(parents=True)
    sheet = ch.clean(GUY)[0]
    spec = {"object": "a 26-year-old man", "category": "character", "family": "person", "use": "game",
            "character": sheet, "motion": {"clips": ["idle_loop"]}}
    plan = {"kind": "character", "parts": [{"name": "body"}, {"name": "eyes"}], "character": sheet}
    return pipeline.Round(project=proj["name"], number=1, dir=folder, files=pipeline.ProjectFiles(folder),
                          spec=spec, plan=plan)


def test_a_person_is_reviewed_by_the_one_critic_on_its_face_and_rig(monkeypatch):
    rnd = _person_round()
    seen = {}

    async def agent(name, prompt, tools, **kw):
        if name != "critic":
            return None
        seen.update(prompt=prompt, tools={t.name: t for t in tools})
        submit = seen["tools"]["submit_review"]
        seen["wrong"] = submit.fn({"scores": {"silhouette": 6, "surface": 6}, "summary": "s", "features": []})
        submit.fn({"scores": {"silhouette": 6, "surface": 6, "face": 5, "rig": 7}, "summary": "a plain man",
                   "kit_gaps": ["the boots garment makes low shoes"],
                   "features": [{"feature": 1, "mark": "present", "seen": "turntable: a man"}],
                   "changes": [{"item": "F1", "change": "spikier hair", "short": "spikier hair"}]})
        return None

    monkeypatch.setattr(runner, "run_agent", agent)
    outcome = {"checks": {"passed": True, "gates": {}}, "sheets": {"turntable": "t.jpg"}}
    review = asyncio.run(pipeline._critic(rnd, outcome, None))
    prompt = seen["prompt"]
    assert "a person, a rigged game character" in prompt and "`face`" in prompt and "`rig`" in prompt
    assert "clip strips" in prompt and set(seen["tools"]) == {"view_renders", "submit_review"}
    assert not seen["wrong"]["ok"] and "face" in seen["wrong"]["error"]
    assert review["scores"]["face"] == 5 and review["scores"]["rig"] == 7
    assert "the boots garment makes low shoes" in review["tool_faults"]



def test_the_tools_faults_are_told_to_the_person_as_could_not_be_made(monkeypatch):
    proj = db.create_project("guy", "a cool guy")
    monkeypatch.setattr("modelgen.director.version_card", lambda *a, **k: None)
    pipeline._report_character(proj["name"], {
        "version": 3, "summary": "A man.", "score": 72.0, "review": "Better.", "changes": [], "assumed": [],
        "tool_faults": ["the boots garment makes low shoes."], "best": 2,
        "rounds": [{"version": 1, "score": 60}, {"version": 2, "score": 74}, {"version": 3, "score": 72}]})
    text = db.messages()[-1]["text"]
    assert "Could not be made with the current tools: the boots garment makes low shoes." in text
    assert "v1 60 → v2 74 → v3 72" in text and "v2 scored best" in text


class _Made:
    def __init__(self, sheet):
        self.ok = True
        self.outputs = {"character": {"height": sheet["height_cm"] / 100, "ground": 0.0, "bones": 53, "clips": [],
                                      "parts": {"body": {"faces": 100}}},
                        "rig_report": _rig()}

    def summary(self):
        return {}


def _stand_in_builds(monkeypatch, scores, client=None, review=False):
    """_run_character with Blender, the renders and the critic replaced: each review scores the next
    of `scores`; the designer makes each version a year older."""
    options = {"api": {"client": client}} if client else {}
    if review:
        options["review"] = True
    proj = db.create_project("guy", "a cool guy", options=options)
    seen = {"reviews": 0, "designs": 0, "research": 0}

    async def run_job(steps, open_blend=None, **kw):
        return _Made(seen["sheet"])

    async def render(project, number, blend, out_dir, **options):
        seen["character_pictures"] = options.get("character")
        return _Made(seen["sheet"]), {}, {"turntable": "t.jpg"}

    async def review_again(project, number, **kw):
        score = scores[seen["reviews"]]
        seen["reviews"] += 1
        passed = score >= 80
        db.update_version(project, number, score=score, passed=int(passed),
                          review={"score": score, "summary": "ok", "changes": [{"change": "a year older"}]})
        return {"ok": True, "version": number, "score": score, "passed": passed, "summary": "ok",
                "changes": [{"change": "a year older"}], "tool_faults": []}

    async def designer(project, text, before=None):
        seen["designs"] += 1
        return {"sheet": ch.clean({**before, "age": before["age"] + 1})[0], "assumed": [], "notes": ""}

    async def research(project, sheet):
        seen["research"] += 1

    real_build = pipeline._run_character

    async def build(project, sheet, assumed, notes="", rounds=None):
        seen["sheet"] = sheet
        return await real_build(project, sheet, assumed, notes, rounds)

    async def nothing(*a, **k):
        return None

    monkeypatch.setattr(ch, "build_step", lambda sheet: {"kind": "character"})
    monkeypatch.setattr(blender, "run_job_async", run_job)
    monkeypatch.setattr(pipeline, "_render", render)
    monkeypatch.setattr(pipeline, "_game_export", nothing)
    monkeypatch.setattr(pipeline, "_clip_sheet", nothing)
    monkeypatch.setattr(pipeline, "_review_again", review_again)
    monkeypatch.setattr(pipeline, "_designer", designer)
    monkeypatch.setattr(pipeline, "_character_research", research)
    monkeypatch.setattr(pipeline, "_run_character", build)
    real = config.get
    monkeypatch.setattr(config, "get", lambda section, key, default=None:
                        True if (section, key) == ("characters", "review") else
                        3 if (section, key) == ("characters", "max_rounds") else real(section, key, default))
    out = asyncio.run(pipeline._run_character(proj["name"], ch.clean(GUY)[0], []))
    return proj["name"], out, seen


def test_a_character_improves_over_rounds_until_the_limit(monkeypatch):
    project, out, seen = _stand_in_builds(monkeypatch, [60, 66, 71])
    assert [r["version"] for r in out["rounds"]] == [1, 2, 3] and out["version"] == 3 and seen["designs"] == 2
    assert seen["character_pictures"] is True and seen["research"] >= 1  # (once per project: its own test)
    assert db.get_project(project)["base_version"] == 3 and "best" not in out


def test_the_rounds_stop_when_one_passes(monkeypatch):
    _, out, seen = _stand_in_builds(monkeypatch, [70, 85, 90])
    assert out["version"] == 2 and out["passed"] and seen["designs"] == 1


def test_the_rounds_stop_when_one_is_no_better_and_the_best_is_kept(monkeypatch):
    project, out, seen = _stand_in_builds(monkeypatch, [64, 61, 99])
    assert out["version"] == 2 and seen["designs"] == 1 and out["best"] == 1
    assert db.get_project(project)["base_version"] == 1


def test_a_character_for_a_program_gets_no_rounds_and_a_review_only_when_asked(monkeypatch):
    _, out, seen = _stand_in_builds(monkeypatch, [50, 60], client="village")
    assert out["version"] == 1 and seen["reviews"] == 0 and seen["designs"] == 0 and seen["research"] == 0
    _, out, seen = _stand_in_builds(monkeypatch, [50, 60], client="village", review=True)
    assert out["version"] == 1 and out["score"] == 50 and seen["designs"] == 0 and seen["research"] == 0


def test_a_character_job_may_ask_for_a_review(api, monkeypatch):
    assert jobs.clean_request({"client": "village", "character": GUY})[2]["review"] is False
    req = jobs.clean_request({"client": "village", "character": GUY, "review": True})[2]
    assert req["review"] is True
    with pytest.raises(jobs.JobError):
        jobs.clean_request({"client": "village", "character": GUY, "review": "yes"})
    with pytest.raises(jobs.JobError):
        jobs.clean_request({"client": "village", "object": "fire hydrant", "review": True})
    posted = api.post("/v1/jobs", json={"client": "village", "character": GUY, "review": True}).json()
    job = db.get_job(posted["id"])
    project = jobs._new_project(job)
    assert db.get_project(project)["options"]["review"] is True
    folder = pipeline.version_dir(project, 1)
    folder.mkdir(parents=True)
    (folder / "character.json").write_text(json.dumps({"sheet": ch.clean(GUY)[0], "key": "k"}), encoding="utf-8")
    db.add_version(project, 1)
    db.update_version(project, 1, status="done", score=64, review={"score": 64, "summary": "plain",
                                                                   "tool_faults": ["low boots"]})
    db.update_job(job["id"], status="done", project=project, version=1)
    out = jobs.public(db.get_job(job["id"]))
    assert out["character"]["review"] == {"score": 64, "summary": "plain", "tool_faults": ["low boots"]}


def test_the_designer_tailor_and_hair_artist_can_see_the_reference_photos(tmp_path, monkeypatch):
    sheet = ch.clean(GUY)[0]
    photo = tmp_path / "ref.png"
    photo.write_bytes(b"png")
    monkeypatch.setattr(at, "reference_paths", lambda project: [photo] if project else [])
    for tools in (at.character_designer_tools({}, "guy"), at.character_tailor_tools({}, sheet, "guy"),
                  at.character_hair_tools({}, sheet, "guy")):
        viewer = next(t for t in tools if t.name == "view_reference")
        assert viewer.fn({})["_images"] == [str(photo)]
    assert all(t.name != "view_reference" for t in at.character_designer_tools({}))


def test_the_character_research_keeps_photos_and_runs_once(monkeypatch):
    proj = db.create_project("guy", "a cool guy")
    tools = at.character_researcher_tools({}, proj["name"])
    assert [t.name for t in tools] == ["save_reference_image", "submit_references"]
    sink = {}
    submit = at.character_researcher_tools(sink, proj["name"])[1]
    assert not submit.fn({"photos": []})["ok"]  # asked once to keep a photo
    assert submit.fn({"photos": [], "notes": "none found"})["ok"] and sink["research"]["kept"] == 0
    calls = []

    async def agent(name, prompt, tools, **kw):
        calls.append((name, prompt))
        next(t for t in tools if t.name == "submit_references").fn({"photos": ["a man"], "notes": "n"})
        next(t for t in tools if t.name == "submit_references").fn({"photos": ["a man"], "notes": "n"})

    monkeypatch.setattr(runner, "run_agent", agent)
    sheet = ch.clean({**GUY, "outfit": [{"type": "leather_jacket", "colour": "#111111"}]})[0]
    asyncio.run(pipeline._character_research(proj["name"], sheet))
    asyncio.run(pipeline._character_research(proj["name"], sheet))
    assert len(calls) == 1 and calls[0][0] == "researcher"
    assert "REAL PEOPLE" in calls[0][1] and "leather jacket" in calls[0][1] and "never a named character" in calls[0][1]
    assert "api.openverse.org/v1/images" in calls[0][1]  # Wikimedia refuses most downloads: Openverse first
    assert db.get_project(proj["name"])["options"]["character_research"]["kept"] == 0


# --- Blender: real bodies ---------------------------------------------------------------------------------

AGES = [("baby", {"age": 0.5}), ("girl", {"age": 8, "sex": "female"}), ("woman", {"age": 30, "sex": "female"}),
        ("old man", {"age": 80, "sex": "male"}), ("heavy", {"age": 45, "sex": "male", "build": "heavy"})]


@pytest.mark.blender
def test_a_character_is_rendered_face_on_at_ease_and_by_the_hands_and_measured(tmp_path):
    sheet = ch.clean({**GUY, "clips": [], "hair": {"style": "short", "colour": "#2a1e16"}})[0]
    step = {"kind": "render", "set": "character_views", "key": "character", "dir": str(tmp_path), "size": 128,
            "samples": 4}
    result = blender.run_job([ch.build_step(sheet), ch.report_step(), step], timeout=900)
    assert result.ok, result.traceback
    shots = result.outputs["renders"]["character"]
    assert [p.split("\\")[-1].split("/")[-1] for p in shots] == [
        "character_face.png", "character_relaxed_front.png", "character_relaxed_three_quarter.png",
        "character_hand_left.png", "character_hand_right.png"]
    rig = result.outputs["rig_report"]
    assert rig["scalp"]["checked"] > 20 and rig["stance"]["from"] == "rest" and rig["feet"] == {}


@pytest.mark.blender
def test_every_age_builds_a_skinned_body_at_its_height_on_the_floor():
    sheets = [ch.clean({**raw, "clips": []})[0] for _, raw in AGES]  # clips are tested on their own
    results = []
    for sheet in sheets:
        result = blender.run_job([ch.build_step(sheet), ch.report_step()], timeout=600)
        assert result.ok, result.traceback
        results.append((sheet, result.outputs))
    for sheet, out in results:
        found = checks.character_checks(out["character"], out["rig_report"], sheet)
        assert found["passed"], (ch.who(sheet), {k: g for k, g in found["gates"].items() if not g["pass"]})
        names = out["rig_report"]["bone_names"]
        assert len([n for n in names if not n.startswith("spring_")]) == 53  # the game skeleton, plus any springs
        assert {"body", "eyes", "brows"} <= set(out["character"]["parts"])
    heights = [out["character"]["height"] for _, out in results]
    assert heights[0] < heights[1] < heights[2] and 0.55 < heights[0] < 0.75


@pytest.mark.blender
@pytest.mark.parametrize("style", ch.STYLES)
def test_every_style_builds_a_dressed_character_that_passes_every_check(style):
    raw = {**GUY, "clips": [], "style": style, "hair": {"style": "spiky" if "anime" in style else "short", "colour": "#1a1a22"},
           "outfit": [{"type": "tshirt", "colour": "#eeeeee"}, {"type": "jeans", "colour": "#2f3e5c"},
                      {"type": "sneakers", "colour": "#f0f0f0"}, {"type": "leather_jacket", "colour": "#1c1c1e"}],
           "accessories": [{"type": "glasses"}]}
    sheet = ch.clean(raw)[0]
    result = blender.run_job([ch.build_step(sheet), ch.report_step()], timeout=600)
    assert result.ok, result.traceback
    made, rig = result.outputs["character"], result.outputs["rig_report"]
    found = checks.character_checks(made, rig, sheet)
    assert found["passed"], {k: g for k, g in found["gates"].items() if not g["pass"]}
    assert "clothes_cover" in found["gates"]
    names = {n.split(".")[0] for n in made["parts"]}
    assert {"body", "tshirt", "jeans", "sneakers", "leather_jacket", "hair", "brows", "glasses"} <= names
    assert ("hair_spikes" in names) == ("anime" in style)


@pytest.mark.blender
def test_a_real_character_job_exports_a_skinned_animated_game_file(monkeypatch):
    # with no library clips: the rig_test loop. The hardest look to carry into a game file: a half
    # closed biker jacket over a tucked-in tee, denim, ankle boots, a quiff and a short beard.
    sheet, assumed = ch.clean({**GUY, "clips": [], "hair": {"style": "quiff", "colour": "#3b2a1e", "stubble": 0.5,
                                                            "beard": "short"},
                               "outfit": [{"type": "tshirt", "colour": "#f2f2f2", "length": "tucked"},
                                          {"type": "jeans", "colour": "#2f3e5c"},
                                          {"type": "boots", "colour": "#1c1c1e"},
                                          {"type": "leather_jacket", "colour": "#1c1c1e", "closure": "half",
                                           "details": "biker"}]})
    proj = db.create_project("cool guy", "a cool guy", options={"character": sheet, "assumed": assumed})
    real = config.get
    monkeypatch.setattr(config, "get", lambda section, key, default=None:
                        True if (section, key) == ("characters", "review") else real(section, key, default))
    asked = []

    async def review(project, number, **kw):  # the critic's stand-in: the build asks for a review of what it made
        asked.append(number)
        assert (pipeline.version_dir(project, number) / "renders" / "sheet_turntable.jpg").is_file()
        return {"ok": True, "version": number, "score": 74.0, "passed": False, "summary": "A cool guy.",
                "changes": [{"target": "character", "change": "a darker jacket"}]}

    monkeypatch.setattr(pipeline, "_review_again", review)
    out = asyncio.run(pipeline._run_character(proj["name"], sheet, assumed))
    folder = pipeline.version_dir(proj["name"], out["version"])
    found = json.loads((folder / "checks.json").read_text(encoding="utf-8"))
    assert out["ok"] and found["passed"], found["gates"]
    assert asked == [out["version"]] and out["score"] == 74.0 and out["changes"][0]["change"] == "a darker jacket"
    assert found["game"]["triangles"]["game"] <= 20000
    game = folder / "game" / f"{proj['name']}_game.glb"
    data = game.read_bytes()
    gltf = json.loads(data[20:20 + int.from_bytes(data[12:16], "little")])
    meshes = {m["name"].split(".")[0]: m for m in gltf["meshes"]}
    assert {"boots", "hair_locks", "jeans", "leather_jacket", "tshirt"} <= set(meshes)
    assert len(meshes["boots"]["primitives"]) >= 4                       # upper, sole, laces and sewn-on panels
    assert "hair_sides" in meshes and "brows" in meshes                  # a quiff's short sides
    assert "hair_beard" in meshes                                        # the beard
    assert len(meshes["leather_jacket"]["primitives"]) == 2              # leather and the zip
    drawn = {m["name"] for m in gltf["materials"] if "baseColorTexture" in m.get("pbrMetallicRoughness", {})}
    assert {"jeans", "leather_jacket", "tshirt", "boots", "skin", "eye", "hair"} <= drawn  # cloth, skin, eyes: pictures
    assert all("normalTexture" in m for m in gltf["materials"] if m["name"] in ("jeans", "leather_jacket", "skin"))
    assert len(data) < 14e6, f"{len(data) / 1e6:.1f} MB"                  # ten parts' pictures, kept small
    for path in [folder / "exports" / f"{proj['name']}.glb", folder / "game" / f"{proj['name']}_game.glb"]:
        data = path.read_bytes()
        size = int.from_bytes(data[12:16], "little")
        gltf = json.loads(data[20:20 + size])
        assert [len(s["joints"]) for s in gltf["skins"]] == [53], path.name
        assert [a["name"] for a in gltf["animations"]] == ["rig_test"], path.name
    assert jobs.source_of(proj["name"], out["version"]) == "character"


@pytest.mark.blender
def test_a_skirt_coat_and_ponytail_swing_on_baked_spring_chains():
    raw = {**GUY, "clips": [], "sex": "female", "hair": {"style": "ponytail", "colour": "#5a3d2b"},
           "outfit": [{"type": "blouse", "colour": "#efe6d6"}, {"type": "skirt", "length": "long", "colour": "#7a2e3a"},
                      {"type": "boots", "colour": "#2b2018"}, {"type": "coat", "colour": "#55606e"}]}
    sheet, assumed = ch.clean(raw)
    proj = db.create_project("coat", "a woman in a coat", options={"character": sheet, "assumed": assumed})
    out = asyncio.run(pipeline._run_character(proj["name"], sheet, assumed))
    folder = pipeline.version_dir(proj["name"], out["version"])
    assert out["ok"] and out["passed"], json.loads((folder / "checks.json").read_text(encoding="utf-8"))["gates"]
    data = (folder / "exports" / f"{proj['name']}.glb").read_bytes()
    gltf = json.loads(data[20:20 + int.from_bytes(data[12:16], "little")])
    nodes = {n.get("name"): n for n in gltf["nodes"]}
    roots = [n for n in nodes if n.startswith("spring_") and n.endswith("_0") and "mg_spring" in (nodes[n].get("extras") or {})]
    assert any(n.startswith("spring_ponytail") for n in roots) and any(n.startswith("spring_coat_tails") for n in roots)
    assert not any(n.startswith("spring_skirt") for n in nodes)  # the skirt under the coat hangs from the coat's chains
    assert "mg_collider" in (nodes["thigh_l"].get("extras") or {})
    joints = {gltf["nodes"][j]["name"] for j in gltf["skins"][0]["joints"]}
    anim = gltf["animations"][0]
    animated = {gltf["nodes"][c["target"]["node"]]["name"] for c in anim["channels"]}
    assert {n for n in joints if n.startswith("spring_")} <= animated  # every chain bone carries baked keys


@pytest.mark.blender
def test_a_drawn_character_exports_cel_bands_and_outline_widths_on_every_material():
    sheet, assumed = ch.clean({**GUY, "clips": [], "style": "shonen_anime", "hair": {"style": "spiky", "colour": "#1a1a22"}})
    proj = db.create_project("hero", "an anime hero", options={"character": sheet, "assumed": assumed})
    out = asyncio.run(pipeline._run_character(proj["name"], sheet, assumed))
    assert out["ok"] and out["passed"]
    data = (pipeline.version_dir(proj["name"], out["version"]) / "game" / f"{proj['name']}_game.glb").read_bytes()
    gltf = json.loads(data[20:20 + int.from_bytes(data[12:16], "little")])
    for mat in gltf["materials"]:
        extras = mat.get("extras") or {}
        assert "mg_toon_colors" in extras and extras.get("mg_outline", 0) > 0, mat["name"]
    assert not any("outline" in m["name"] for m in gltf["meshes"])  # the render-only ink shells stay out


# --- a change that sets one plain value needs no designer --------------------------------------

def test_a_plain_height_or_build_is_set_on_the_sheet_and_anything_else_goes_to_the_designer():
    from modelgen import change_router
    sheet, _ = ch.clean({"age": 30, "sex": "female", "build": "slim"})
    builds = list(ch.BUILDS)

    def direct(text):
        return change_router.direct_character(text, sheet, builds, ch.HEIGHT_RANGE)

    assert direct("make her 180 cm tall") == {"height_cm": 180.0} and direct("height 172 cm") == {"height_cm": 172.0}
    assert direct("make her muscular") == {"build": "muscular", "muscle": None, "weight": None}
    for other in ("make her 5 cm taller", "make her more muscular", "make her slim", "give her a red coat",
                  "make her taller and muscular", "make her 900 cm tall", "make her ten years older",
                  "she should look like a tired detective who has not slept in three days at all"):
        assert direct(other) is None, other
    changed, _ = ch.clean({**sheet, **direct("make her muscular")})
    assert changed["build"] == "muscular" and changed["muscle"] > sheet["muscle"]
    assert {k: v for k, v in changed.items() if k not in ("build", "muscle", "weight")} == \
        {k: v for k, v in sheet.items() if k not in ("build", "muscle", "weight")}
    assert ch.clean(sheet)[0] == sheet  # a sheet reads back as written, so the rest cannot shift


def test_only_the_driving_speed_of_a_mechanism_is_set_without_the_engineer():
    from modelgen import change_router
    sheet = {"parts": [{"name": "pinion", "teeth": 12}], "driver": "pinion", "rpm": 30.0, "direction": "clockwise"}
    assert change_router.direct_mechanism("run it at 120 rpm", sheet)["rpm"] == 120.0
    assert change_router.direct_mechanism("run it at 120 rpm", sheet)["parts"] == sheet["parts"]
    for other in ("make it 20 rpm faster", "make the pinion 14 teeth", "use a bigger gear", "120 rpm and 14 teeth"):
        assert change_router.direct_mechanism(other, sheet) is None, other


# --- Wave 2: species, the bigger wardrobe, pieces built to a bone --------------------------------------

def test_each_species_reshapes_the_same_body_with_real_sliders_and_its_own_skin():
    names = set(ch.face_sliders())
    for name, kind in ch.SPECIES.items():
        assert set(kind.get("face") or {}) <= names, name
    human = ch.clean({**GUY})[0]
    assert human["species"] == "human" and ch.who(human) == "a 26-year-old man"
    elf = ch.clean({"age": 30, "sex": "female", "species": "elf"})[0]
    assert ch.body(elf)["local"]["ear-shape-pointed-triangle"] == 1.0  # pointed ears on the same body
    assert elf["height_cm"] == pytest.approx(ch.typical_height_cm(30, 1.0) + 5.0, abs=0.2)
    assert elf["build"] == "slim" and ch.who(elf) == "a 30-year-old elf woman"
    orc = ch.clean({"age": 40, "sex": "male", "species": "orc"})[0]
    assert orc["skin"] in ch.SPECIES["orc"]["skin"] and orc["build"] == "muscular"
    look = ch.look(orc)
    assert look["tusks"] and look["skin_look"]["pores"] > 0.5 and not look["hide_body"]
    assert ch.look(ch.clean({"species": "zombie"})[0])["skin_look"]["mottle"] == 1.0
    # what the sheet says wins over the species' defaults
    green = ch.clean({"species": "orc", "skin": "#335533", "build": "chubby", "height_cm": 160})[0]
    assert (green["skin"], green["build"], green["height_cm"]) == ("#335533", "chubby", 160)
    with pytest.raises(ch.CharacterError, match="species must be one of"):
        ch.clean({"species": "dragon"})


def test_a_robot_has_no_hair_and_a_plate_for_every_main_bone():
    robot = ch.clean({"age": 30, "sex": "male", "species": "robot",
                      "hair": {"style": "long", "colour": "#222222", "beard": "full"}})[0]
    assert robot["hair"]["style"] == "bald" and "beard" not in robot["hair"]
    assert {p["bone"] for p in robot["pieces"]} >= {"head", "spine_03", "pelvis", "thigh_r", "hand_r"}
    assert all(not p["held"] for p in robot["pieces"]) and ch.look(robot)["hide_body"]
    assert ch.who(robot) == "a 30-year-old male robot"


def test_a_knight_wears_plate_over_a_tunic_and_the_layers_are_in_order():
    sheet = ch.clean({**GUY, "outfit": [
        {"type": "helmet", "details": "closed"}, {"type": "cape", "colour": "#7a1c1c", "length": "long"},
        {"type": "cuirass"}, {"type": "greaves"}, {"type": "gauntlets"}, {"type": "pauldrons"},
        {"type": "boots", "colour": "#2a1e16"}, {"type": "pants", "colour": "#333333"},
        {"type": "tunic", "colour": "#6b5a43"}]})[0]
    order = [g["type"] for g in sheet["outfit"]]
    assert order[:3] == ["tunic", "pants", "boots"] and order[-1] == "helmet"
    assert order.index("cuirass") < order.index("pauldrons") < order.index("cape")
    plate = {g["type"]: g for g in sheet["outfit"]}
    assert plate["cuirass"]["material"] == "plate" and plate["cuirass"]["colour"] == "#9a9ea3"
    assert plate["helmet"]["details"] == "closed" and plate["cape"]["length"] == "long"


@pytest.mark.parametrize("outfit, words", [
    ([{"type": "cuirass"}, {"type": "coat"}], "not with a coat"),
    ([{"type": "robe"}, {"type": "jeans"}], "a robe takes no other"),
    ([{"type": "helmet"}, {"type": "cap"}], "two head garments"),
    ([{"type": "gloves"}, {"type": "gauntlets"}], "two hands garments"),
    ([{"type": "cuirass", "material": "cloth"}], "material of a cuirass"),
    ([{"type": "jeans", "material": "plate"}], "take a material"),
    ([{"type": "helmet", "details": "visor"}], "details of a helmet"),
    ([{"type": "cape", "length": "mini"}], "length of a cape")])
def test_armour_and_new_garments_that_cannot_be_worn_are_refused_by_name(outfit, words):
    with pytest.raises(ch.CharacterError, match=words):
        ch.clean({**GUY, "outfit": outfit})


def test_pieces_are_checked_and_kept_to_their_triangle_share():
    sword = {"name": "Long Sword", "about": "a one-handed arming sword, 92 cm, steel", "bone": "hand_r"}
    got = ch.clean({**GUY, "pieces": [sword]})[0]["pieces"][0]
    assert got["name"] == "long_sword" and got["held"] and got["triangles"] == 1500
    worn = ch.clean({**GUY, "pieces": [{"name": "crest", "about": "a tall plume crest on top", "bone": "head"}]})[0]
    assert not worn["pieces"][0]["held"] and worn["pieces"][0]["triangles"] == 900
    for bad, words in ((dict(sword, bone="tail"), "bone must be one of"), (dict(sword, about="a"), "about must say"),
                       (dict(sword, bone="head", held=True), "only a hand bone"),
                       (dict(sword, mirror=True, bone="hand_l"), "mirror copies"),
                       (dict(sword, name="boots"), "already taken"),
                       (dict(sword, size_m=[0.2, 0.03]), "size_m must be")):
        with pytest.raises(ch.CharacterError, match=words):
            ch.clean({**GUY, "pieces": [bad]})
    with pytest.raises(ch.CharacterError, match="at most 16000"):
        ch.clean({**GUY, "pieces": [dict(sword, name=f"s{i}", triangles=3000) for i in range(6)]})


def test_a_piece_plan_entry_carries_its_frame_its_size_and_its_share():
    frames = {"hand_r": {"to": [-0.08, 0.0, -0.02]}, "height_m": 1.77,
              "spine_03": {"to": [0, 0, 0.12], "x": [-0.16, 0.16], "y": [-0.1, 0.12], "z": [-0.05, 0.2]}}
    held = pipeline._piece_entry({"name": "sword", "about": "a sword", "bone": "hand_r", "held": True,
                                  "mirror": False, "triangles": 1200, "size_m": [0.2, 0.035, 0.92]}, frames)
    assert "grip at the origin" in held["description"] and held["triangles"] == 1200
    assert held["dimensions"] == {"width": 0.2, "depth": 0.035, "height": 0.92} and "1.77 m" in held["description"]
    plate = pipeline._piece_entry({"name": "robot_chest", "about": "an armoured torso shell", "bone": "spine_03",
                                   "held": False, "mirror": False, "triangles": 900}, frames)
    assert "joint at the origin" in plate["description"] and plate["dimensions"]["width"] == pytest.approx(0.35)


def test_the_host_and_the_blender_tools_agree_on_the_wardrobe_kinds():
    import ast
    source = (config.PACKAGE / "bpy_lib" / "character_parts.py").read_text(encoding="utf-8")
    node = next(n for n in ast.parse(source).body if isinstance(n, ast.Assign)
                and any(getattr(t, "id", None) == "GARMENTS" for t in n.targets))
    table = ast.literal_eval(node.value)
    gear = {"cuirass", "pauldrons", "greaves", "hands", "back", "bag", "head"}
    for t in ch.GARMENT_TYPES:
        if ch.GARMENT_KIND[t] in gear:
            assert table[t]["kind"] == ch.GARMENT_KIND[t], t
    assert set(checks.HEAD_WEAR) == {t for t in ch.GARMENT_TYPES if ch.GARMENT_KIND[t] == "head"}


def test_a_hat_or_a_helmet_covers_the_head_in_place_of_the_hair():
    sheet = ch.clean({**GUY, "hair": {"style": "long", "colour": "#222222"},
                      "outfit": [{"type": "tshirt"}, {"type": "brimmed_hat", "colour": "#3a2a1e"}]})[0]
    rig = {"rig": True, "bones": 53, "skinned": True, "max_influences": 4, "stretch": {"rest": 1.0},
           "scalp": {"share": 0.1}}
    found = checks.character_checks({"height": sheet["height_cm"] / 100, "ground": 0.0}, rig, sheet)
    assert found["gates"]["hair_covers"]["pass"]
    bare = dict(sheet, outfit=[g for g in sheet["outfit"] if g["type"] != "brimmed_hat"])
    assert not checks.character_checks({"height": sheet["height_cm"] / 100, "ground": 0.0}, rig, bare)["gates"][
        "hair_covers"]["pass"]


def test_a_shoe_takes_its_own_material_toe_and_colours_and_nothing_else_does():
    base = {"name": "a", "age": 30, "sex": "male"}
    sheet = ch.clean({**base, "outfit": [
        {"type": "tshirt", "colour": "#ffffff"}, {"type": "jeans", "colour": "#223355"},
        {"type": "sneakers", "colour": "#ffffff", "accent": "#c0392b", "sole_colour": "#F0F0F0", "lace_colour": "#111111",
         "toe_shape": "almond", "material": "suede"}]})[0]
    shoe = next(g for g in sheet["outfit"] if g["type"] == "sneakers")
    assert shoe == {"type": "sneakers", "colour": "#ffffff", "material": "suede", "toe_shape": "almond",
                    "sole_colour": "#f0f0f0", "accent": "#c0392b", "lace_colour": "#111111"}
    plain = ch.clean({**base, "outfit": [{"type": "tshirt", "colour": "#ffffff"}, {"type": "jeans", "colour": "#223355"},
                                         {"type": "work_boots", "colour": "#5a3a22"}]})[0]
    assert next(g for g in plain["outfit"] if g["type"] == "work_boots") == {"type": "work_boots", "colour": "#5a3a22"}
    for bad, word in (({"type": "oxfords", "colour": "#000000", "toe_shape": "spiky"}, "toe_shape"),
                      ({"type": "oxfords", "colour": "#000000", "material": "plate"}, "material"),
                      ({"type": "oxfords", "colour": "#000000", "accent": "red"}, "accent"),
                      ({"type": "tshirt", "colour": "#000000", "accent": "#ff0000"}, "only shoes")):
        with pytest.raises(ch.CharacterError) as err:
            ch.clean({**base, "outfit": [bad]})
        assert word in str(err.value)
    cat = ch.catalogue()["outfit"]["shoes"]
    assert set(cat["of"]) == set(ch.SHOE_TYPES) and "suede" in cat["material"] and "pointed" in cat["toe_shape"]


# --- the armoured knight's fixes: piece materials and sizes, plate gauntlets, tall boots -------------

def _blender_side(name):
    """A bpy_lib module imported with Blender's modules stubbed, for its plain-numpy helpers."""
    import importlib
    import sys
    from unittest import mock
    stubs = {n: mock.MagicMock() for n in ("bpy", "bmesh", "mathutils", "mathutils.bvhtree", "mathutils.kdtree",
                                           "bpy_extras")}
    path = str(config.PACKAGE)
    added = [n for n in stubs if n not in sys.modules]  # only Blender's own names come and go
    sys.modules.update({n: stubs[n] for n in added})
    try:
        with mock.patch.object(sys, "path", [path, *sys.path]):
            return importlib.import_module(f"bpy_lib.{name}")
    finally:
        for n in added:
            sys.modules.pop(n, None)


def test_a_piece_keeps_a_long_description_its_material_and_its_grip_colour():
    long_words = "a closed great helm, " + "riveted cross on the front, dark eye slit, breath holes; " * 10
    helm = {"name": "great_helm", "about": long_words, "bone": "head", "material": "plate"}
    sword = {"name": "longsword", "about": "an arming sword, 100 cm, steel blade", "bone": "hand_r",
             "grip_colour": "#2a1a10"}
    got = ch.clean({**GUY, "pieces": [helm, sword]})[0]["pieces"]
    assert len(got[0]["about"]) == min(len(long_words.strip()), ch.PIECE_ABOUT_MAX) > 400
    assert got[0]["material"] == "plate" and got[1]["grip_colour"] == "#2a1a10"
    with pytest.raises(ch.CharacterError, match="material must be one of"):
        ch.clean({**GUY, "pieces": [dict(helm, material="gold")]})
    with pytest.raises(ch.CharacterError, match="only a held piece has a grip"):
        ch.clean({**GUY, "pieces": [dict(helm, grip_colour="#000000")]})
    # unsaid, the material comes from the piece's words
    assert ch.piece_material(got[1]) == "plate"
    assert ch.piece_material({"name": "staff", "about": "a gnarled walking staff"}) == "wood"
    assert ch.piece_material({"name": "lantern", "about": "a glowing paper lantern"}) == "plain"


def test_a_worn_piece_is_held_to_the_body_round_its_bone():
    head = {"to": [0, 0, 0.155], "x": [-0.0876, 0.0876], "y": [-0.1268, 0.092], "z": [-0.0953, 0.1449]}
    most = ch.piece_bounds(head)
    assert most == pytest.approx([0.1752 + 0.05, 0.2188 + 0.05, 0.2402 + 0.04], abs=1e-3)
    assert ch.piece_bounds({"to": [0, 0, 0.1]}) is None
    frames = {"head": head}
    drum = pipeline._piece_entry({"name": "great_helm", "about": "a great helm", "bone": "head", "held": False,
                                  "mirror": False, "triangles": 1200, "size_m": [0.32, 0.34, 0.36]}, frames)
    d = drum["dimensions"]
    assert [d["width"], d["depth"], d["height"]] == pytest.approx(most)  # the designer's drum, cut to the head
    assert "ModelGen shrinks a bigger one" in drum["description"]
    robot = pipeline._piece_entry({"name": "robot_head", "about": "a head shell", "bone": "head", "held": False,
                                   "mirror": False, "triangles": 900, "size_m": [0.32, 0.34, 0.36]}, frames,
                                  bounded=False)
    assert robot["dimensions"]["width"] == 0.32
    parts = _blender_side("character_parts")
    assert parts.fit_scale([0.32, 0.3, 0.3], most) == pytest.approx(most[0] / 0.32)
    assert parts.fit_scale([0.2, 0.2, 0.2], most) == 1.0


def test_a_built_piece_gets_a_leather_grip_and_a_dark_inside():
    parts = _blender_side("character_parts")
    import numpy as np
    # a sword: grip faces near the Z axis inside the fist; the guard (wide) and the blade (high) are not
    centres = [(0.0, 0.015, 0.0), (0.0, 0.0, 0.05), (0.1, 0.0, 0.06), (0.0, 0.004, 0.5), (0.0, 0.0, -0.09)]
    assert list(parts.grip_faces(centres)) == [True, True, False, False, False]
    # a helm: a ring of outer faces looking out and an inner ring looking in
    ang = np.linspace(0, 2 * np.pi, 12, endpoint=False)
    out_c = np.stack([0.11 * np.cos(ang), 0.13 * np.sin(ang), np.zeros(12)], 1)
    in_c = out_c * 0.95
    normals = np.stack([np.cos(ang), np.sin(ang), np.zeros(12)], 1)
    got = parts.inside_faces(np.vstack([out_c, in_c]), np.vstack([normals, -normals]))
    assert not got[:12].any() and got[12:].all()


def test_plate_gauntlets_are_steel_but_on_the_palm_and_boots_come_tall():
    parts = _blender_side("character_parts")
    palm = (0.0, 0.0, -1.0)
    got = parts.palm_faces([(0, 0, -1), (0, 0, 1), (1, 0, 0), (0, 0.3, -0.95)], palm)
    assert list(got) == [True, False, False, True]  # leather under the palm, steel on the back and fingers
    sheet = ch.clean({**GUY, "outfit": [{"type": "tunic"}, {"type": "pants"},
                                        {"type": "boots", "colour": "#2a1a10", "length": "knee"}]})[0]
    boots = next(g for g in sheet["outfit"] if g["type"] == "boots")
    assert boots["length"] == "knee" and parts.worn(boots)["height"] == parts.BOOT_HEIGHT["knee"]
    plain = next(g for g in ch.clean({**GUY, "outfit": [{"type": "tunic"}, {"type": "pants"},
                                                        {"type": "boots"}]})[0]["outfit"] if g["type"] == "boots")
    assert "length" not in plain and parts.worn(plain)["height"] == parts.GARMENTS["boots"]["height"]
    with pytest.raises(ch.CharacterError, match="length of boots"):
        ch.clean({**GUY, "outfit": [{"type": "boots", "length": "thigh"}]})
    assert set(ch.BOOT_LENGTHS) == set(parts.BOOT_HEIGHT)


def test_plates_are_thinned_on_one_surface_before_they_get_their_thickness():
    """The root of the torn gauntlet fingers and crumpled plate edges: a shell given its thickness
    and then thinned has its two sides collapsed into each other. Every armour and hat builder now
    leaves its thickness until it is thinned (_thicken_later, given in _to_share)."""
    import ast
    source = (config.PACKAGE / "bpy_lib" / "character_parts.py").read_text(encoding="utf-8")
    tree = ast.parse(source)
    builders = {"_shell", "_pauldrons", "_greaves", "_helmet", "_hat", "_gauntlets"}
    for node in tree.body:
        if isinstance(node, ast.FunctionDef) and node.name in builders:
            calls = {c.func.id for c in ast.walk(node) if isinstance(c, ast.Call) and isinstance(c.func, ast.Name)}
            assert "_thicken" not in calls, node.name
    parts = _blender_side("character_parts")
    assert parts.surface_share(700) == 336 and parts.surface_share(10) == 40
    assert parts.GAUNTLET_GLOVE >= 600  # steel fingers need the triangles of the hand they replace


def test_greaves_run_to_the_ankle_and_the_new_helmets_and_mail_are_on_the_sheet():
    parts = _blender_side("character_parts")
    assert parts.GREAVE_ANKLE <= 0.03  # down to the ankle, over the boot
    src = inspect.getsource(parts._greaves)
    assert "m.ankle + GREAVE_ANKLE" in src and "top_of_boot" not in src
    assert set(parts.HELMET_ABOVE_BROWS) == set(ch.HELMET_DETAILS) - {"open", "closed"}
    for front, side, back in parts.HELMET_ABOVE_BROWS.values():
        assert front >= 0.045  # above the brows
    sheet = ch.clean({**GUY, "outfit": [{"type": "tunic", "colour": "#50545a", "material": "mail"},
                                        {"type": "pants", "material": "mail"}, {"type": "boots"},
                                        {"type": "helmet", "details": "kettle"}]})[0]
    got = {g["type"]: g for g in sheet["outfit"]}
    assert got["tunic"]["material"] == "mail" and got["pants"]["material"] == "mail"
    assert got["helmet"]["details"] == "kettle"
    plain = {g["type"]: g for g in ch.clean({**GUY, "outfit": [{"type": "tunic"}, {"type": "pants"}]})[0]["outfit"]}
    assert "material" not in plain["tunic"] and "material" not in plain["pants"]  # cloth unless asked
    with pytest.raises(ch.CharacterError, match="material of a tunic"):
        ch.clean({**GUY, "outfit": [{"type": "tunic", "material": "plate"}]})
    with pytest.raises(ch.CharacterError, match="take a material"):
        ch.clean({**GUY, "outfit": [{"type": "jeans", "material": "mail"}]})
    with pytest.raises(ch.CharacterError, match="details of a helmet"):
        ch.clean({**GUY, "outfit": [{"type": "helmet", "details": "visor"}]})
