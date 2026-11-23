"""Clips from a free animation library onto a character's game skeleton. Runs inside Blender only.

A library (a GLB or FBX with an armature and its actions) is imported beside the character. Its
bones are matched to the character's by name (`match`: Quaternius, Mixamo and Unreal-style names
all read as the same body parts), and every clip is transferred bone by bone in world space:

    target_world = source_delta * rest_fix * target_rest_world

where source_delta is how far the source bone has turned from its own rest this frame and rest_fix
turns the target bone's rest direction onto the source bone's rest direction (a library made in a
T-pose drives a character built in an A-pose without the arms ending up in the body). The hips'
travel is scaled by the ratio of the two hip heights, so a short character takes shorter steps.
The result is one action per clip on the character's skeleton, named after the clip.
"""

import math
import re

import bpy
from mathutils import Matrix, Quaternion, Vector

# the game skeleton's bones and the words a library's names use for each
PARTS = {
    "pelvis": ["pelvis", "hips", "hip"], "spine_01": ["spine", "spine_01", "spine1", "spine01"],
    "spine_02": ["spine_02", "spine2", "spine02", "chest"], "spine_03": ["spine_03", "spine3", "spine03", "upperchest",
                                                                         "upper_chest"],
    "neck_01": ["neck", "neck_01", "neck1"], "head": ["head"],
    "clavicle": ["clavicle", "shoulder", "collar"], "upperarm": ["upperarm", "upper_arm", "arm", "uparm"],
    "lowerarm": ["lowerarm", "lower_arm", "forearm", "elbow"], "hand": ["hand", "wrist"],
    "thigh": ["thigh", "upperleg", "upper_leg", "upleg"], "calf": ["calf", "lowerleg", "lower_leg", "shin", "leg", "knee"],
    "foot": ["foot", "ankle"], "ball": ["ball", "toe", "toes", "toebase"],
    "thumb": ["thumb"], "index": ["index"], "middle": ["middle"], "ring": ["ring"], "pinky": ["pinky", "little"],
}
SIDED = ("clavicle", "upperarm", "lowerarm", "hand", "thigh", "calf", "foot", "ball", "thumb", "index", "middle",
         "ring", "pinky")
FINGERS = ("thumb", "index", "middle", "ring", "pinky")
LEGS = ("thigh", "calf", "foot", "ball")
# bones whose rest directions are matched: the arms (a T-pose library, an A-pose character) and the
# legs (a character's legs splay further at rest than the library's; left alone, every stance widens
# and the knees bow out)
REST_FIXED = ("clavicle", "upperarm", "lowerarm", "hand") + FINGERS + LEGS


def _clean(name):
    name = re.sub(r"^(mixamorig\d*[:_]|def[-_]|bip\d*[ _]|armature[|:])", "", name.lower())
    return re.sub(r"[\s.\-]+", "_", name)


def _side(name):
    n = _clean(name)
    if re.search(r"(^|_)(l|left)(_|$)|_l$|left|\.l$", n) or n.endswith("l") and n[-2:-1] in ("_",):
        return "l"
    if re.search(r"(^|_)(r|right)(_|$)|_r$|right|\.r$", n):
        return "r"
    return ""


def _part(name):
    """(part, side, finger joint number) a library bone name reads as, or None."""
    n = _clean(name)
    side = _side(name)
    words = re.sub(r"(^|_)(l|r|left|right)(_|$)", "_", n).strip("_")
    words = words.replace("left", "").replace("right", "")
    digits = re.findall(r"\d+", words)
    for part in FINGERS:
        if any(w in words for w in PARTS[part]):
            num = int(digits[-1]) if digits else 1
            return part, side, num
    order = ["upperchest", "upper_chest", "spine_03", "spine3", "spine03", "spine_02", "spine2", "spine02", "chest",
             "spine_01", "spine1", "spine01", "spine"]
    for w in order:
        if w in words:
            for part in ("spine_03", "spine_02", "spine_01"):
                if w in PARTS[part]:
                    return part, "", 0
    for part in ("lowerarm", "upperarm", "clavicle", "hand", "thigh", "calf", "foot", "ball", "neck_01", "head",
                 "pelvis"):
        if any(re.search(rf"(^|_){re.escape(w)}(_|$|\d)", words) or words.endswith(w) for w in PARTS[part]):
            return part, side, 0
    return None


def target_name(part, side, num=0):
    if part in FINGERS:
        return f"{part}_0{max(1, min(3, num))}_{side}"
    if part in SIDED:
        return f"{part}_{side}"
    return part


def match(source_names, target_names):
    """{target bone: source bone} for every target bone a source bone reads as."""
    out = {}
    fingers = {}
    for s in source_names:
        p = _part(s)
        if p is None:
            continue
        part, side, num = p
        if part in SIDED and not side:
            continue
        if part in FINGERS:
            fingers.setdefault((part, side), []).append((num, s))
            continue
        t = target_name(part, side)
        if t in target_names and t not in out:
            out[t] = s
    for (part, side), joints in fingers.items():  # a finger's joints in order, whatever they are numbered from
        for i, (_, s) in enumerate(sorted(joints)[:3]):
            t = target_name(part, side, i + 1)
            if t in target_names:
                out[t] = s
    return out


def import_library(path):
    """Import a GLB or FBX animation library; returns its armature and its actions."""
    before = set(bpy.data.objects)
    acts_before = set(bpy.data.actions)
    if path.lower().endswith((".glb", ".gltf")):
        bpy.ops.import_scene.gltf(filepath=path)
    else:
        bpy.ops.import_scene.fbx(filepath=path, automatic_bone_orientation=True)
    new = [o for o in bpy.data.objects if o not in before]
    arm = next((o for o in new if o.type == "ARMATURE"), None)
    if arm is None:
        raise RuntimeError(f"no skeleton in {path}")
    for o in new:  # the library's own meshes are not wanted
        if o.type == "MESH":
            bpy.data.objects.remove(o, do_unlink=True)
    actions = [a for a in bpy.data.actions if a not in acts_before]
    return arm, actions


def _rest_world(arm, name):
    return (arm.matrix_world @ arm.data.bones[name].matrix_local).to_quaternion()


def _rest_dir(arm, name):
    b = arm.data.bones[name]
    return (arm.matrix_world.to_3x3() @ (b.tail_local - b.head_local)).normalized()


def transfer(source, target, clip, mapping, fps=30, name=None, arm_out=0.0):
    """Bake one source action onto the target skeleton as a new action; returns its frame count.
    arm_out (radians): each upper arm turned that much further out from the side, so the hands pass
    clear of clothes wider than the library's own body (a flared skirt, a coat)."""
    scene = bpy.context.scene
    source.animation_data_create()
    source.animation_data.action = clip
    start, end = (int(round(v)) for v in clip.frame_range)
    target.animation_data_create()
    act = bpy.data.actions.new(name or clip.name)
    act.use_fake_user = True  # kept in the .blend and exported though only one clip is on the skeleton at a time
    target.animation_data.action = act
    order = [b.name for b in target.data.bones if b.name in mapping]  # parents before children
    fix, src_rest, tgt_rest = {}, {}, {}
    for t in order:
        s = mapping[t]
        src_rest[t] = _rest_world(source, s)
        tgt_rest[t] = _rest_world(target, t)
        # the limbs' rest directions are matched; a body bone (pelvis, spine, neck, head) takes the
        # library's turns as they are, so what hangs from it (a skirt's spring chains on the pelvis,
        # a ponytail on the head) keeps its frame and the character keeps its own spine curve
        fix[t] = (_rest_dir(target, t).rotation_difference(_rest_dir(source, s)) if t.startswith(REST_FIXED)
                  else Quaternion())
    hip_t, hip_s = mapping.get("pelvis"), None
    scale = 1.0
    if hip_t:
        hip_s = hip_t
        ht = (target.matrix_world @ target.data.bones["pelvis"].head_local).z
        hs = (source.matrix_world @ source.data.bones[mapping["pelvis"]].head_local).z
        scale = ht / hs if hs > 1e-6 else 1.0
        legs = _leg_length(target, list(mapping)), _leg_length(source, [mapping[t] for t in mapping])
        if legs[0] and legs[1]:  # steps and the hips' bob scale with the legs, not the hip height
            scale = legs[0] / legs[1]
        src_hip0 = source.matrix_world @ source.data.bones[mapping["pelvis"]].head_local
        tgt_hip0 = target.matrix_world @ target.data.bones["pelvis"].head_local
    feet = [(t, mapping[t]) for t in ("foot_l", "foot_r") if t in mapping]
    ankle0 = {t: ((target.matrix_world @ target.data.bones[t].head_local).z,
                  (source.matrix_world @ source.data.bones[s].head_local).z) for t, s in feet}
    leg_in = _leg_in(source, target, mapping, start, end)
    for pb in target.pose.bones:
        pb.rotation_mode = "QUATERNION"
    inv_t = target.matrix_world.inverted()
    for f in range(start, end + 1):
        scene.frame_set(f)
        for pb in target.pose.bones:
            pb.rotation_quaternion = Quaternion()
            pb.location = (0, 0, 0)
        bpy.context.view_layer.update()
        for t in order:
            s = mapping[t]
            spb = source.pose.bones[s]
            src_world = (source.matrix_world @ spb.matrix).to_quaternion()
            delta = src_world @ src_rest[t].inverted()
            want = delta @ fix[t] @ tgt_rest[t]
            tpb = target.pose.bones[t]
            if arm_out and t in ("upperarm_l", "upperarm_r"):  # about the forward axis, away from the body
                side = 1.0 if (target.matrix_world @ target.data.bones[t].head_local).x > 0 else -1.0
                want = Quaternion((0.0, 1.0, 0.0), -side * arm_out) @ want
            if leg_in and t in ("thigh_l", "thigh_r"):  # about the forward axis, towards the middle
                side = 1.0 if (target.matrix_world @ target.data.bones[t].head_local).x > 0 else -1.0
                want = Quaternion((0.0, 1.0, 0.0), side * leg_in) @ want
            m = Matrix.Translation(tpb.matrix.translation) @ (inv_t.to_quaternion() @ want).to_matrix().to_4x4()
            if t == "pelvis" and hip_s:
                src_hip = source.matrix_world @ spb.head
                move = (src_hip - src_hip0) * scale
                m = Matrix.Translation(inv_t @ (tgt_hip0 + move)) @ (inv_t.to_quaternion() @ want).to_matrix().to_4x4()
            tpb.matrix = m
            bpy.context.view_layer.update()
            tpb.keyframe_insert("rotation_quaternion", frame=f - start + 1)
        if hip_s:
            if feet:
                _stand(source, target, feet, ankle0, scale)
            target.pose.bones["pelvis"].keyframe_insert("location", frame=f - start + 1)
    return end - start + 1


AT_EASE = 1.4      # a person standing at ease: the ankles about this many times as far apart as the hip joints
WIDE_STANCE = 1.5  # a clip standing wider than this (a game library's idle) is brought in to AT_EASE


def _leg_in(source, target, mapping, start, end, samples=12):
    """How far (radians) to turn the thighs in so a clip that stands with its feet wide apart (the
    library's idle stands with the ankles about twice as far apart as the hips) stands as a person
    at ease does; the shins and feet keep the library's turns, so only the stance narrows. 0 for a
    clip that stands narrower (walking, running) and for any clip but an idle."""
    names = ("thigh_l", "thigh_r", "foot_l", "foot_r")
    if not all(n in mapping for n in names) or "idle" not in (source.animation_data.action.name or "").lower():
        return 0.0  # standing at ease only: a fighting stance (a punch, a guard) is wide by design
    scene = bpy.context.scene
    ratios = []
    for k in range(samples):
        scene.frame_set(start + (end - start) * k // max(1, samples - 1))
        p = {n: source.matrix_world @ source.pose.bones[mapping[n]].head for n in names}
        hips = abs(p["thigh_l"].x - p["thigh_r"].x)
        if hips > 1e-4:
            ratios.append(abs(p["foot_l"].x - p["foot_r"].x) / hips)
    if not ratios:
        return 0.0
    ratio = sum(ratios) / len(ratios)
    if ratio <= WIDE_STANCE:
        return 0.0
    bones = target.data.bones
    hips_t = abs(bones["thigh_l"].head_local.x - bones["thigh_r"].head_local.x) * target.matrix_world.to_scale().x
    thigh = bones["thigh_l"].length * target.matrix_world.to_scale().z
    if thigh <= 1e-6:
        return 0.0
    return math.asin(min(0.25, (ratio - AT_EASE) * hips_t / 2 / thigh))


def _leg_length(arm, names):
    """Hip joint to ankle at rest (the left leg, else the right), or None."""
    for side in ("l", "r"):
        thigh = next((n for n in names if _part(n) == ("thigh", side, 0)), None)
        foot = next((n for n in names if _part(n) == ("foot", side, 0)), None)
        if thigh and foot:
            return (arm.data.bones[thigh].head_local - arm.data.bones[foot].head_local).length * arm.matrix_world.to_scale().z
    return None


def _stand(source, target, feet, ankle0, scale):
    """Raise or lower the pelvis so the lower foot of the library's pose stands as high off the floor
    on the character (scaled) as it does in the library: legs of other lengths and other rest angles
    then neither sink into the floor nor hang above it."""
    def ankle(arm, name):
        return (arm.matrix_world @ arm.pose.bones[name].head).z
    t, s = min(feet, key=lambda p: ankle(source, p[1]))
    want = ankle0[t][0] + (ankle(source, s) - ankle0[t][1]) * scale
    lift = want - ankle(target, t)
    if abs(lift) < 1e-6:
        return
    pb = target.pose.bones["pelvis"]
    m = pb.matrix.copy()
    m.translation = m.translation + target.matrix_world.inverted().to_3x3() @ Vector((0, 0, lift))
    pb.matrix = m
    bpy.context.view_layer.update()


TEXT_PREFIX = "text:"  # a clip asked for in words (tools/text_motion.py), made before Blender runs


def _workdir():
    """ModelGen's working folder, as modelgen.config.workdir() finds it."""
    import os
    return os.environ.get("MODELGEN_WORKDIR") or os.path.dirname(os.path.dirname(os.path.dirname(
        os.path.abspath(__file__))))


def text_clip_file(prompt):
    """The JSON tools.text_motion.make_clip wrote for a prompt, or None."""
    import glob
    import hashlib
    import os
    prompt = prompt.strip()
    key = hashlib.sha1(prompt.lower().encode("utf-8")).hexdigest()[:12]
    hits = glob.glob(os.path.join(_workdir(), "data", "text_motion", "clips", f"*_{key}.json"))
    return hits[0] if hits else None


def text_clip(target, path):
    """A clip made from words (tools.text_motion: world rotations of the body bones, the model's
    rest directions) onto the skeleton, as an action; returns {"name", "frames", "fps", "source"}.
    Limbs have their rest directions matched, body bones take the turns as they are (as library
    clips do); bones the model does not drive keep their rest turn on their parent. The model gives
    no travel: the pelvis stays over its rest place, raised or lowered so the lower foot stands on
    the floor."""
    import json
    clip = json.load(open(path, encoding="utf-8"))
    rots = {b: [Quaternion(q) for q in qs] for b, qs in clip["bones"].items() if b in target.data.bones}
    order = [b.name for b in target.data.bones if b.name in rots]
    fix, rest = {}, {}
    for t in order:
        rest[t] = _rest_world(target, t)
        fix[t] = (_rest_dir(target, t).rotation_difference(Vector(clip["rest_dir"][t]).normalized())
                  if t.startswith(REST_FIXED) else Quaternion())
    target.animation_data_create()
    act = bpy.data.actions.new(clip["name"])
    act.use_fake_user = True
    target.animation_data.action = act
    for pb in target.pose.bones:
        pb.rotation_mode = "QUATERNION"
    inv_t = target.matrix_world.inverted()
    feet = [t for t in ("foot_l", "foot_r") if t in target.data.bones]
    ankle0 = {t: (target.matrix_world @ target.data.bones[t].head_local).z for t in feet}
    frames = int(clip["frames"])
    for f in range(frames):
        bpy.context.scene.frame_set(f + 1)
        for pb in target.pose.bones:
            pb.rotation_quaternion = Quaternion()
            pb.location = (0, 0, 0)
        bpy.context.view_layer.update()
        for t in order:
            want = rots[t][f] @ fix[t] @ rest[t]
            tpb = target.pose.bones[t]
            tpb.matrix = Matrix.Translation(tpb.matrix.translation) @ (inv_t.to_quaternion() @ want).to_matrix().to_4x4()
            bpy.context.view_layer.update()
            tpb.keyframe_insert("rotation_quaternion", frame=f + 1)
        if "pelvis" in target.pose.bones and feet:
            low = min(feet, key=lambda t: (target.matrix_world @ target.pose.bones[t].head).z)
            lift = ankle0[low] - (target.matrix_world @ target.pose.bones[low].head).z
            pb = target.pose.bones["pelvis"]
            m = pb.matrix.copy()
            m.translation = m.translation + inv_t.to_3x3() @ Vector((0, 0, lift))
            pb.matrix = m
            bpy.context.view_layer.update()
            pb.keyframe_insert("location", frame=f + 1)
    return {"name": clip["name"], "frames": frames, "fps": int(clip.get("fps", 30)),
            "source": f"{clip.get('model', 'text-to-motion')}: {clip.get('prompt', '')}"}


def library_clips(path, target, wanted=None, fps=30, arm_out=0.0):
    """Every clip of a library (or only those named in `wanted`, matched case-blind) transferred onto
    the target skeleton, and the clips asked for in words ("text:<prompt>" in `wanted`, made before
    by tools.text_motion). Returns ([{"name", "frames", "fps", "source"}], the bone mapping) and
    removes the library again."""
    asked = [w for w in (wanted or []) if str(w).startswith(TEXT_PREFIX)]
    wanted = [w for w in (wanted or []) if not str(w).startswith(TEXT_PREFIX)] if wanted else wanted
    made = []
    for w in asked:
        file = text_clip_file(w[len(TEXT_PREFIX):])
        if file:
            made.append(text_clip(target, file))
    if asked and not wanted:
        bpy.context.scene.render.fps = fps
        return made, {}
    source, actions = import_library(path)
    mapping = match([b.name for b in source.data.bones], {b.name for b in target.data.bones})
    if "pelvis" not in mapping or len(mapping) < 12:
        raise RuntimeError(f"could not match the library's skeleton ({len(mapping)} bones matched)")
    out = []
    pick = {w.lower(): w for w in (wanted or [])}
    for act in actions:
        key = act.name.lower()
        if wanted and key not in pick:
            continue
        frames = transfer(source, target, act, mapping, fps, name=_nice(act.name), arm_out=arm_out)
        out.append({"name": _nice(act.name), "frames": frames, "fps": fps, "source": act.name})
    bpy.data.objects.remove(source, do_unlink=True)
    for act in actions:
        bpy.data.actions.remove(act)
    bpy.context.scene.render.fps = fps
    return out + made, mapping


def _nice(name):
    """A clip name a person can read: the library's prefixes and armature names dropped."""
    name = name.split("|")[-1]
    return re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_") or "clip"
