"""A motion in words: made by the text-to-motion model, or the closest library clip (tools/text_motion.py)."""

import json
import math

import pytest

from modelgen import config
from modelgen.tools import clips as clip_lib
from modelgen.tools import text_motion as tm

CLIPS = ["Idle_Loop", "Walk_Loop", "Jog_Fwd_Loop", "Sprint_Loop", "Jump_Start", "Punch_Jab", "Kick_Spin",
         "Wave_Hello", "Sit_Chair_Idle", "Death_Back"]
MODEL = config.ROOT / "data" / "text_motion" / "qtmesh_t2m"  # the real install (tests run in an empty work folder)
needs_model = pytest.mark.skipif(not all((MODEL / f).is_file() for f in tm.FILES),
                                 reason="the text-to-motion model is not in data/text_motion")


def test_words_pick_the_clip_that_fits():
    assert tm.closest_clip("does a spinning kick", CLIPS) == "Kick_Spin"
    assert tm.closest_clip("waves hello to a friend", CLIPS) == "Wave_Hello"
    assert tm.closest_clip("running fast", CLIPS) in ("Jog_Fwd_Loop", "Sprint_Loop")
    assert tm.closest_clip("sits down", CLIPS) == "Sit_Chair_Idle"
    assert tm.closest_clip("falls over dead", CLIPS) == "Death_Back"


def test_nothing_that_fits_gives_none():
    assert tm.closest_clip("plays the violin", CLIPS) is None


def test_without_the_model_a_request_takes_the_closest_clip_and_says_why():
    assert tm.switched_on() and not tm.installed() and not tm.enabled()  # the test work folder has no model
    got = tm.motion_for("a punch", CLIPS)
    assert got["clip"] == "Punch_Jab" and got["file"] is None and "not in" in got["how"]


def test_a_sheet_clip_in_words_falls_back_to_a_library_clip_or_is_refused():
    names = ["Idle_Loop", "Punch_Jab", "Walk_Loop"]
    assert clip_lib.from_words("throws a punch", names) == "Punch_Jab"
    assert clip_lib.from_words("text:walks slowly", names) == "Walk_Loop"
    with pytest.raises(clip_lib.ClipError):
        clip_lib.from_words("plays the violin", names)


def test_a_clip_in_words_is_named_after_its_words():
    assert tm.slug("Does a spinning kick!") == "does_a_spinning_kick"
    assert clip_lib.nice("text:does a spinning kick") == "does_a_spinning_kick"
    assert tm.is_request("text:waves") and tm.prompt_of("text: waves ") == "waves" and not tm.is_request("Walk_Loop")


def test_the_models_frame_turns_into_blenders():
    np = pytest.importorskip("numpy")
    # a quarter turn about the model's up (Y) is a quarter turn about Blender's up (Z)
    s = math.sqrt(0.5)
    w, x, y, z = tm.to_blender(np.array([0.0, s, 0.0, s]))
    assert (round(w, 6), round(x, 6), round(y, 6), round(z, 6)) == (round(s, 6), 0.0, 0.0, round(s, 6))
    # a turn about the model's forward (+Z) is a turn about Blender's forward (-Y)
    w, x, y, z = tm.to_blender(np.array([0.0, 0.0, s, s]))
    assert (round(x, 6), round(y, 6), round(z, 6)) == (0.0, round(-s, 6), 0.0)


def test_a_still_start_is_trimmed_and_the_liveliest_motion_wins():
    np = pytest.importorskip("numpy")
    still = np.tile([0.0, 0.0, 0.0, 1.0], (10, 22, 1))
    turn = np.array([[0.0, math.sin(a / 2), 0.0, math.cos(a / 2)] for a in np.linspace(0, 1.5, 20)])
    moving = np.repeat(turn[:, None, :], 22, axis=1)
    q = np.concatenate([still, moving])
    assert tm.lead_in(q, 30) == 10 and tm.lead_in(q, 4) == 4
    assert tm.liveliness(moving) > tm.liveliness(still) == 0.0


@needs_model
def test_the_model_makes_a_wave_with_the_right_hand(monkeypatch, tmp_path):
    # the real model (about 740 MB, on the processor): "waves with the right hand" raises the right
    # forearm (the upper arm out to the side, the hand up) while the left arm hangs
    np = pytest.importorskip("numpy")
    pytest.importorskip("onnxruntime")
    pytest.importorskip("llama_cpp")
    monkeypatch.setattr(tm, "model_dir", lambda: MODEL)  # the made clip still goes to the test's work folder
    assert tm.enabled()
    path = tm.make_clip("a person waves with the right hand", seconds=2.0, variations=1)
    clip = json.loads(path.read_text(encoding="utf-8"))
    assert clip["frames"] == 60 and clip["fps"] == 30 and clip["name"] == "a_person_waves_with_the_right_hand"
    assert {"pelvis", "thigh_l", "foot_r", "upperarm_r", "hand_l"} <= set(clip["bones"])

    def height(bone, f):  # how far up the bone points at frame f (Blender: Z up)
        w, x, y, z = clip["bones"][bone][f]
        d = np.array(clip["rest_dir"][bone])
        u = np.array([x, y, z])
        v = d + 2 * w * np.cross(u, d) + 2 * np.cross(u, np.cross(u, d))
        return v[2]

    right = max(height("lowerarm_r", f) for f in range(clip["frames"]))
    left = max(height("lowerarm_l", f) for f in range(clip["frames"]))
    assert right > 0.5 and left < -0.5, (right, left)
    assert tm.make_clip("a person waves with the right hand") == path  # made once, found after
