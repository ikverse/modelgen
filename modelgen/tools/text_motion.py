"""A motion asked for in words ("does a spinning kick", "waves hello") as a clip.

The model is QtMesh T2M (the QtMeshEditor project, Hugging Face fernandotonon/QtMeshEditor-t2m):
a 22.6-million-parameter flow-matching model (CC0 weights, trained only on CC0 and CC-BY motion, no
AMASS or other non-commercial data) that reads the prompt through Qwen3-Embedding-0.6B (Apache-2.0)
and gives world rotations of 22 body joints at 30 a second, up to 5 seconds, without root travel.
It runs on the processor in a few seconds (ONNX Runtime and llama.cpp). Its files are kept in
data/text_motion/qtmesh_t2m with their licences and the credits for its CC-BY training data
(ATTRIBUTION.md), which travel with anything made from it.

NVIDIA Kimodo, the stronger model, cannot run here: its text encoder is an 8-billion-parameter
language model (about 16 GB). The small models trained on HumanML3D (MoMask, T2M-GPT, MDM) were
left out: that data comes from AMASS, which is for non-commercial research only.

The model is experimental and some prompts give a weak motion, so three are generated and the
liveliest kept. With config.yaml's characters.text_motion off, the model's files missing or the
model failing, a request in words takes the library clip whose name fits it best.

A made clip is saved as JSON in data/text_motion/clips, already in the character skeleton's terms
(Blender's Z up, the front on -Y): bpy_lib.retarget.text_clip puts it on the skeleton.
"""

import atexit
import hashlib
import json
import re

from .. import config

# words in a request -> words in a library clip's name (Quaternius, Mixamo and the like)
SYNONYMS = {
    "idle": ["idle", "stand", "breath"], "walk": ["walk"], "run": ["run", "jog", "sprint"],
    "jump": ["jump", "hop", "leap"], "wave": ["wave", "hello", "greet"], "punch": ["punch", "jab", "hit", "attack"],
    "kick": ["kick"], "dance": ["dance"], "sit": ["sit", "chair"], "crouch": ["crouch", "sneak", "duck"],
    "fall": ["fall", "death", "die"], "roll": ["roll", "dodge"], "climb": ["climb"], "swim": ["swim"],
    "talk": ["talk", "speak", "conversation"], "yes": ["yes", "nod"], "no": ["no", "shake"],
    "clap": ["clap", "cheer", "celebrate"], "shoot": ["shoot", "gun", "pistol", "rifle"], "sword": ["sword", "slash"],
    "push": ["push"], "pick": ["pick", "grab", "lift"], "spin": ["spin", "turn"], "fight": ["fight", "boxing", "combat"],
}

PREFIX = "text:"   # a sheet's clip asked for in words: "text:does a spinning kick"
MODEL = "QtMesh T2M"
FILES = {  # SHA-256 as the QtMeshEditor project pins them (src/AIMotion/QtMeshT2M.cpp)
    "t2m-text.onnx": "679854e2621536c413abafb1ddfdc3c33f8b8d774097c24ceb403799ba610da3",
    "t2m-text.json": "c850f82603308ccb4a4ba73556c519dd1e2ab38ffa1f8fb0952ac97b1327afd3",
    "Qwen3-Embedding-0.6B-Q8_0.gguf": "06507c7b42688469c4e7298b0a1e16deff06caf291cf0a5b278c308249c3e439",
}
# the model's 22 joints in order (QtMeshEditor scripts/prep-t2m-v4.py CANON) and the bones of the game
# skeleton each drives; a bone left out (spine_03, the balls, the fingers) keeps its rest turn on its
# parent. "buttock" is the CMU hip joint, which the model leaves still.
JOINTS = ["hip", "abdomen", "chest", "neck", "neck1", "head",
          "rcollar", "rshoulder", "relbow", "rhand", "lcollar", "lshoulder", "lelbow", "lhand",
          "rbuttock", "rhip", "rknee", "rfoot", "lbuttock", "lhip", "lknee", "lfoot"]
BONES = {"hip": "pelvis", "abdomen": "spine_01", "chest": "spine_02", "neck": "neck_01", "head": "head",
         "rcollar": "clavicle_r", "rshoulder": "upperarm_r", "relbow": "lowerarm_r", "rhand": "hand_r",
         "lcollar": "clavicle_l", "lshoulder": "upperarm_l", "lelbow": "lowerarm_l", "lhand": "hand_l",
         "rhip": "thigh_r", "rknee": "calf_r", "rfoot": "foot_r", "lhip": "thigh_l", "lknee": "calf_l", "lfoot": "foot_l"}
LEAD_IN = 30          # extra frames asked for: the model often stands still a moment before it moves
STILL_DEG = 0.5       # a frame turning the joints less than this on average is still
VARIATIONS = 3


class TextMotionError(RuntimeError):
    pass


def model_dir():
    return config.data_dir() / "text_motion" / "qtmesh_t2m"


def clips_dir():
    return config.data_dir() / "text_motion" / "clips"


def switched_on():
    return bool(config.get("characters", "text_motion", False))


def installed():
    """Whether the model's files and the two runtimes it needs are on this PC."""
    if not all((model_dir() / f).is_file() for f in FILES):
        return False
    try:
        import llama_cpp  # noqa: F401
        import onnxruntime  # noqa: F401
    except ImportError:
        return False
    return True


def enabled():
    return switched_on() and installed()


def words(text):
    return re.findall(r"[a-z]+", str(text or "").lower())


def slug(prompt):
    """The clip name for a prompt: "Does a spinning kick!" -> does_a_spinning_kick."""
    return "_".join(words(prompt))[:48] or "motion"


def is_request(item):
    return isinstance(item, str) and item.startswith(PREFIX)


def prompt_of(item):
    return item[len(PREFIX):].strip()


def clip_path(prompt):
    key = hashlib.sha1(prompt.strip().lower().encode("utf-8")).hexdigest()[:12]
    return clips_dir() / f"{slug(prompt)}_{key}.json"


def closest_clip(request, clips):
    """The clip (from the names given) whose name fits the request in words best, or None."""
    asked = set(words(request))
    want = set(asked)
    for key, alts in SYNONYMS.items():
        if any(a.startswith(alt) for a in asked for alt in alts + [key]):  # "running" is "run"
            want |= set(alts) | {key}
    best, score = None, 0
    for name in clips:
        have = set(words(name.replace("_", " ")))
        s = len(have & want) * 2 + sum(1 for w in want if any(w in h for h in have))
        if s > score:
            best, score = name, s
    return best


def motion_for(request, clips, seconds=3.0):
    """{"clip": name or None, "how": ..., "file": path of a made clip or None} for a motion asked for
    in words: a clip made by the model when it is switched on and here, else the closest library clip."""
    if enabled():
        try:
            path = make_clip(request, seconds)
            return {"clip": slug(request), "how": f"made from the words by {MODEL}", "file": str(path)}
        except TextMotionError as exc:
            how = f"the closest library clip ({MODEL} failed: {exc})"
        else:  # pragma: no cover
            how = ""
    elif switched_on():
        how = f"the closest library clip ({MODEL} is switched on, but its files are not in {model_dir()})"
    else:
        how = "the closest library clip"
    return {"clip": closest_clip(request, clips), "how": how, "file": None}


# --- the model --------------------------------------------------------------------------

_ENCODER = None
_SESSION = None


def _meta():
    return json.loads((model_dir() / "t2m-text.json").read_text(encoding="utf-8"))


def _close_encoder():
    global _ENCODER
    if _ENCODER is not None:
        _ENCODER.close()
        _ENCODER = None


def embed(prompt, meta=None):
    """The prompt's L2-normalised embedding as the model was trained on it (the instruction first,
    the last token's state)."""
    global _ENCODER
    import llama_cpp
    import numpy as np
    meta = meta or _meta()
    if _ENCODER is None:
        _ENCODER = llama_cpp.Llama(model_path=str(model_dir() / meta["encoder"]), embedding=True, n_ctx=512,
                                   n_batch=512, n_ubatch=512, pooling_type=llama_cpp.LLAMA_POOLING_TYPE_LAST,
                                   verbose=False)
        atexit.register(_close_encoder)  # closed while Python can still free it (else it complains at exit)
    v = np.asarray(_ENCODER.embed(meta["instruct"] + prompt.strip()), dtype=np.float32).reshape(-1)
    n = float(np.linalg.norm(v))
    if v.size != int(meta["embedDim"]) or n <= 0:
        raise TextMotionError(f"the text encoder gave {v.size} numbers, the model wants {meta['embedDim']}")
    return v / n


def sample(vec, frames, seed, meta=None):
    """One motion: [frames][22] unit quaternions (x, y, z, w) in the model's frame (Y up, front +Z)."""
    global _SESSION
    import numpy as np
    import onnxruntime as ort
    meta = meta or _meta()
    if _SESSION is None:
        _SESSION = ort.InferenceSession(str(model_dir() / "t2m-text.onnx"), providers=["CPUExecutionProvider"])
    rng = np.random.default_rng(seed)
    noise = rng.normal(0.0, 0.5, (1, int(meta["Z"]))).astype(np.float32)
    out = _SESSION.run(["motion"], {"text": vec[None, :].astype(np.float32), "seed": noise,
                                    "length": np.array([float(frames)], dtype=np.float32)})[0]
    q = out[0, :frames].reshape(frames, int(meta["J"]), 10)[:, :, 3:7].astype(np.float64)
    n = np.linalg.norm(q, axis=-1, keepdims=True)
    return np.where(n > 1e-12, q / np.maximum(n, 1e-12), np.array([0, 0, 0, 1.0]))


def _turn_deg(a, b):
    """Angle in degrees between unit quaternions, per joint."""
    import numpy as np
    d = np.abs((a * b).sum(-1)).clip(0, 1)
    return np.degrees(2 * np.arccos(d))


def lead_in(q, most):
    """How many still frames start the motion (at most `most`); the hip joints of the CMU skeleton
    (still in the model) are not counted."""
    live = [j for j, name in enumerate(JOINTS) if "buttock" not in name]
    k = 0
    while k < most and k + 1 < len(q):
        if _turn_deg(q[k][live], q[k + 1][live]).mean() >= STILL_DEG:
            break
        k += 1
    return k


def liveliness(q):
    """How much a motion moves: the mean turn of its joints per frame, in degrees."""
    return float(_turn_deg(q[:-1], q[1:]).mean()) if len(q) > 1 else 0.0


def to_blender(q):
    """Quaternions (x, y, z, w) in the model's frame (Y up, front +Z) as (w, x, y, z) in Blender's
    (Z up, front -Y): a vector (x, y, z) there is (x, -z, y) here, and so is a quaternion's axis."""
    import numpy as np
    x, y, z, w = q[..., 0], q[..., 1], q[..., 2], q[..., 3]
    return np.stack([w, x, -z, y], axis=-1)


def make_clip(prompt, seconds=3.0, seed=None, variations=VARIATIONS):
    """Make (or find, made before) the clip for a prompt; returns the path of its JSON:
    {"name", "prompt", "model", "fps", "frames", "bones": {bone: [[w, x, y, z] per frame]},
    "rest_dir": {bone: [x, y, z]}} in Blender's frame."""
    import numpy as np
    prompt = str(prompt or "").strip()
    if not prompt or "\n" in prompt:
        raise TextMotionError("one motion per prompt, on one line")
    path = clip_path(prompt)
    if path.is_file():
        return path
    if not installed():
        raise TextMotionError(f"the model's files are not in {model_dir()}")
    try:
        meta = _meta()
        fps, most = int(meta["fps"]), int(meta["T"])
        wanted = max(2, min(most, int(round(float(seconds) * fps))))
        frames = min(most, wanted + LEAD_IN)
        vec = embed(prompt, meta)
        base = int(hashlib.sha1(prompt.lower().encode("utf-8")).hexdigest()[:8], 16) if seed is None else int(seed)
        best, score = None, -1.0
        for v in range(max(1, int(variations))):
            q = sample(vec, frames, base + v, meta)
            start = lead_in(q, frames - wanted)
            q = q[start:start + wanted]
            s = liveliness(q)
            if s > score:
                best, score = q, s
    except TextMotionError:
        raise
    except Exception as exc:  # a broken install or an unexpected graph: say so, the caller falls back
        raise TextMotionError(f"{type(exc).__name__}: {exc}") from exc
    rot = to_blender(best)
    rest = np.asarray(meta["restDir"], dtype=np.float64)
    rest = np.stack([rest[:, 0], -rest[:, 2], rest[:, 1]], axis=-1)
    clip = {"name": slug(prompt), "prompt": prompt, "model": MODEL, "fps": fps, "frames": int(len(rot)),
            "liveliness": round(score, 3),
            "bones": {BONES[j]: [[round(float(x), 6) for x in f] for f in rot[:, i]]
                      for i, j in enumerate(JOINTS) if j in BONES},
            "rest_dir": {BONES[j]: [round(float(x), 6) for x in rest[i]] for i, j in enumerate(JOINTS) if j in BONES}}
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(clip), encoding="utf-8")
    return path

