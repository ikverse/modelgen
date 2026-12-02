"""Exports with options: a version's model written as the person chose (export_presets) into
projects\\<name>\\vN\\exports\\custom\\<YYYYmmdd-HHMMSS>-<preset>\\, with an export.json record, and
copied on to the person's export folder when asked. The files the build writes into exports\\
itself are never touched.

export.json: {"id", "version", "preset", "created", "options", "files": [{"name", "bytes"}]}
"""

import io
import json
import shutil
import time
import zipfile
from pathlib import Path

from . import db, export_presets, pipeline, settings_store
from .tools import blender

RECORD = "export.json"


class ExportError(RuntimeError):
    """The export could not be made; the message says why in plain words."""


def custom_dir(project, number):
    return pipeline.version_dir(project, number) / "exports" / "custom"


def _new_id(project, preset):
    stamp = time.strftime("%Y%m%d-%H%M%S")
    base = f"{stamp}-{export_presets.slug(preset)}"
    taken = {p.name for row in db.versions(project) if custom_dir(project, row["number"]).is_dir()
             for p in custom_dir(project, row["number"]).iterdir()}
    out, n = base, 2
    while out in taken:
        out, n = f"{base}-{n}", n + 1
    return out


def record(project, number, folder):
    """The export's record as the page gets it: export.json plus a link for each file and the zip."""
    data = json.loads((folder / RECORD).read_text(encoding="utf-8"))
    rel = f"v{number}/exports/custom/{folder.name}"
    files = [{"name": f["name"], "url": f"/files/{project}/{rel}/{f['name']}", "bytes": f["bytes"]}
             for f in data.get("files") or []]
    return {"id": data.get("id") or folder.name, "version": number, "preset": data.get("preset"),
            "created": data.get("created"), "options": data.get("options"), "files": files,
            "zip": f"/api/projects/{project}/exports/{folder.name}.zip"}


async def export_version(project, number, options):
    """Export version `number` of the project with these (already checked) options. Returns the
    record. Raises ExportError when there is no saved model or Blender fails."""
    vdir = pipeline.version_dir(project, number)
    blend = vdir / "model.blend"
    if not blend.is_file():
        raise ExportError("this version has no saved model to export")
    export_id = _new_id(project, options["preset"])
    folder = custom_dir(project, number) / export_id
    folder.mkdir(parents=True, exist_ok=True)
    result = await blender.run_job_async([blender.export_options_step(folder, project, options)], open_blend=blend)
    if not result.ok:
        info = result.summary()
        shutil.rmtree(folder, ignore_errors=True)
        lines = str(info.get("error") or info.get("traceback") or "").strip().splitlines()
        raise ExportError("the export failed: " + (lines[-1] if lines else "Blender stopped"))
    renders = vdir / "renders"
    if options.get("thumbnail") and (renders / "turntable_00.png").is_file():
        shutil.copy2(renders / "turntable_00.png", folder / "thumbnail.png")
    if options.get("renders") and renders.is_dir():
        (folder / "renders").mkdir(exist_ok=True)
        for p in sorted(renders.iterdir()):
            if p.is_file():
                shutil.copy2(p, folder / "renders" / p.name)
    files = [{"name": p.relative_to(folder).as_posix(), "bytes": p.stat().st_size}
             for p in sorted(folder.rglob("*")) if p.is_file() and p.name != RECORD]
    data = {"id": export_id, "version": number, "preset": options["preset"],
            "created": time.strftime("%Y-%m-%dT%H:%M:%S"), "options": options, "files": files}
    (folder / RECORD).write_text(json.dumps(data, indent=1, ensure_ascii=False), encoding="utf-8")
    return record(project, number, folder)


def _all(project):
    """[(version number, export folder)] of every export of the project that has a record."""
    out = []
    for row in db.versions(project):
        base = custom_dir(project, row["number"])
        if base.is_dir():
            out += [(row["number"], p) for p in base.iterdir() if (p / RECORD).is_file()]
    return out


def list_exports(project):
    """Every export's record, newest first, across all versions."""
    recs = []
    for number, folder in _all(project):
        try:
            recs.append(record(project, number, folder))
        except (OSError, ValueError):
            continue
    return sorted(recs, key=lambda r: (r.get("created") or "", r["id"]), reverse=True)


def find(project, export_id):
    """(version number, folder) of one export, or None."""
    return next(((n, p) for n, p in _all(project) if p.name == export_id), None)


def zip_bytes(folder):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for p in sorted(folder.rglob("*")):
            if p.is_file():
                zf.write(p, p.relative_to(folder).as_posix())
    return buf.getvalue()


def send(project, export_id):
    """Copy one export's folder into the export folder from the settings. Returns the copy's path;
    ValueError with a plain message when there is no folder set or it cannot be written."""
    found = find(project, export_id)
    if found is None:
        raise LookupError("no such export")
    target = str(settings_store.load().get("export_folder") or "").strip()
    if not target:
        raise ValueError("Set an export folder in Settings first")
    dest = Path(target) / f"{project}-{export_id}"
    try:
        Path(target).mkdir(parents=True, exist_ok=True)
        shutil.copytree(found[1], dest, dirs_exist_ok=True)
    except OSError as exc:
        raise ValueError(f"Could not copy to the export folder: {exc.strerror or exc}")
    return dest
