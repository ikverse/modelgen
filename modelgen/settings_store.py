"""Settings the person changes on the page: the spending limits, the Blender path, whether an
installed copy checks for updates, the folder exports are sent to, notifications and the saved
export presets.

They are saved in data\\settings.json on top of config.yaml, which keeps the defaults, so the page
never rewrites config.yaml.
"""

import json
import threading

from . import config

_lock = threading.Lock()


def defaults():
    return {
        "daily_usd": float(config.get("budget", "daily_usd", 25)),
        "per_model_usd": float(config.get("budget", "per_model_usd", 6)),
        "blender_path": (config.get("blender", "path") or "").strip(),
        "auto_update": bool(config.get("updates", "auto_check", True)),
        "export_folder": "",
        "notifications": True,
        "export_presets": {},
        "open_last": True,   # the page opens on the last model; off: on the Library
    }


def _path():
    return config.data_dir() / "settings.json"


def load():
    out = defaults()
    p = _path()
    if p.is_file():
        try:
            saved = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            saved = {}
        out.update({k: v for k, v in saved.items() if k in out})
    return out


def _presets(given):
    """The person's saved export presets, {name: options}, each checked (export_presets.validate)."""
    from . import export_presets
    if given is None:
        return {}
    if not isinstance(given, dict):
        raise ValueError("export_presets must be an object of name: options")
    out = {}
    for name, options in given.items():
        name = str(name).strip()
        if not 1 <= len(name) <= 40:
            raise ValueError("an export preset's name must be 1 to 40 characters")
        try:
            out[name] = export_presets.validate({**options, "preset": name} if isinstance(options, dict) else options)
        except ValueError as exc:
            raise ValueError(f"export preset \"{name}\": {exc}")
    return out


def save(changes):
    """Validate and save the changed settings. Returns the full settings, or raises ValueError."""
    clean = {}
    for key in ("daily_usd", "per_model_usd"):
        if key in changes and changes[key] is not None:
            try:
                value = round(float(changes[key]), 2)
            except (TypeError, ValueError):
                raise ValueError(f"{key} must be a number")
            if value < 0:
                raise ValueError(f"{key} cannot be negative")
            clean[key] = value
    if "blender_path" in changes:
        clean["blender_path"] = str(changes["blender_path"] or "").strip().strip('"')
    if "auto_update" in changes:
        if not isinstance(changes["auto_update"], bool):
            raise ValueError("auto_update must be true or false")
        clean["auto_update"] = changes["auto_update"]
    if "export_folder" in changes:
        if changes["export_folder"] is not None and not isinstance(changes["export_folder"], str):
            raise ValueError("export_folder must be a folder path")
        clean["export_folder"] = str(changes["export_folder"] or "").strip().strip('"')
    for key in ("notifications", "open_last"):
        if key in changes:
            if not isinstance(changes[key], bool):
                raise ValueError(f"{key} must be true or false")
            clean[key] = changes[key]
    if "export_presets" in changes:
        clean["export_presets"] = _presets(changes["export_presets"])
    with _lock:
        current = load()
        current.update(clean)
        p = _path()
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(".tmp")
        tmp.write_text(json.dumps(current, indent=2, ensure_ascii=False), encoding="utf-8")
        tmp.replace(p)
    return current
