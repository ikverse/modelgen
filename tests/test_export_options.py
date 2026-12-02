"""Export with options: presets and their checks, the export routes with a fake Blender job, the
zip, sending to the export folder and the new settings."""

import io
import json
import zipfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from modelgen import db, export_presets, exporter, pipeline, server, settings_store
from modelgen.tools.blender import BlenderResult


@pytest.fixture
def client():
    with TestClient(server.app) as c:
        yield c


@pytest.fixture
def fake_blender(monkeypatch):
    """A Blender job that writes one small file per chosen format and LOD."""
    jobs = []

    async def run(steps, open_blend=None, timeout=None, render=None):
        step = steps[0]
        jobs.append(step)
        out, opts = Path(step["dir"]), step["options"]
        written = []
        for lod in opts["lods"]:
            for fmt in opts["formats"]:
                p = out / f"{opts['name'].format(model=step['basename'], lod=f'LOD{lod}')}.{fmt}"
                p.write_bytes(b"x" * 10)
                written.append(str(p))
        return BlenderResult(ok=True, outputs={"export_options": written})

    monkeypatch.setattr(exporter.blender, "run_job_async", run)
    return jobs


def _version():
    name = db.create_project("ceramic mug", "a mug")["name"]
    db.add_version(name, 1)
    folder = pipeline.version_dir(name, 1)
    (folder / "exports").mkdir(parents=True)
    (folder / "exports" / f"{name}.glb").write_bytes(b"glTF")
    (folder / "model.blend").write_bytes(b"BLENDER")
    (folder / "renders").mkdir()
    (folder / "renders" / "turntable_00.png").write_bytes(b"\x89PNG")
    return name


def test_a_preset_fills_missing_options_and_bad_ones_are_refused():
    opts = export_presets.fill({"preset": "Unreal", "formats": ["glb", "fbx"]})
    assert opts["unit"] == "cm" and opts["up"] == "Z" and opts["lods"] == [0, 1, 2, 3]
    assert opts["formats"] == ["glb", "fbx"] and opts["collision"] == "hulls"
    assert export_presets.fill({"preset": "3D print"})["motion"] is False
    for bad, words in (({"preset": "Nope"}, "no preset"), ({"preset": "Unity", "unit": "km"}, "unit"),
                       ({"preset": "Unity", "lods": []}, "lods"), ({"preset": "Unity", "formats": ["max"]}, "max"),
                       ({"preset": "Unity", "name": "{model}"}, "{lod}"), ({"formats": ["glb"]}, "missing"),
                       ({"preset": "Unity", "colour": 1}, "unknown")):
        with pytest.raises(ValueError, match=words):
            export_presets.fill(bad)


def test_export_route_writes_its_record_and_lists_it(client, fake_blender):
    name = _version()
    rec = client.post(f"/api/projects/{name}/versions/1/export", json={"preset": "Godot"}).json()
    assert rec["version"] == 1 and rec["preset"] == "Godot" and rec["id"].endswith("-godot")
    names = {f["name"] for f in rec["files"]}
    assert names == {f"{name}_LOD0.glb", f"{name}_LOD1.glb", f"{name}_LOD2.glb", "thumbnail.png"}
    assert all(f["url"].startswith(f"/files/{name}/v1/exports/custom/{rec['id']}/") for f in rec["files"])
    saved = json.loads((pipeline.version_dir(name, 1) / "exports" / "custom" / rec["id"] / "export.json").read_text())
    assert saved["options"]["unit"] == "m" and {f["name"] for f in saved["files"]} == names
    assert (pipeline.version_dir(name, 1) / "exports" / f"{name}.glb").read_bytes() == b"glTF"  # build's own file
    assert client.get(rec["files"][0]["url"]).status_code == 200
    assert [r["id"] for r in client.get(f"/api/projects/{name}/exports").json()] == [rec["id"]]


def test_export_route_refuses_bad_options_and_missing_versions(client, fake_blender):
    name = _version()
    bad = client.post(f"/api/projects/{name}/versions/1/export", json={"preset": "Web", "texture": 300})
    assert bad.status_code == 400 and "texture" in bad.json()["detail"]
    assert client.post(f"/api/projects/{name}/versions/9/export", json={"preset": "Web"}).status_code == 404
    assert not fake_blender


def test_zip_route_packs_the_export(client, fake_blender):
    name = _version()
    rec = client.post(f"/api/projects/{name}/versions/1/export", json={"preset": "Web"}).json()
    res = client.get(rec["zip"])
    assert res.status_code == 200
    assert set(zipfile.ZipFile(io.BytesIO(res.content)).namelist()) == {f"{name}_LOD0.glb", "thumbnail.png",
                                                                         "export.json"}
    assert client.get(f"/api/projects/{name}/exports/nothing.zip").status_code == 404


def test_send_needs_an_export_folder_then_copies_there(client, fake_blender, tmp_path):
    name = _version()
    rec = client.post(f"/api/projects/{name}/versions/1/export", json={"preset": "Web"}).json()
    refused = client.post(f"/api/projects/{name}/exports/{rec['id']}/send")
    assert refused.status_code == 400 and refused.json()["detail"] == "Set an export folder in Settings first"
    settings_store.save({"export_folder": str(tmp_path / "out")})
    sent = client.post(f"/api/projects/{name}/exports/{rec['id']}/send").json()
    assert (Path(sent["path"]) / f"{name}_LOD0.glb").is_file() and Path(sent["path"]).parent == tmp_path / "out"


def test_new_settings_are_checked():
    s = settings_store.load()
    assert s["export_folder"] == "" and s["notifications"] is True and s["export_presets"] == {}
    saved = settings_store.save({"notifications": False, "export_presets": {"My game": {"preset": "x", **{
        k: v for k, v in export_presets.BUILTIN["Godot"].items() if k != "preset"}}}})
    assert saved["notifications"] is False and saved["export_presets"]["My game"]["preset"] == "My game"
    assert export_presets.fill({"preset": "My game"}, saved["export_presets"])["formats"] == ["glb"]
    for bad in ({"notifications": "yes"}, {"export_presets": {"": export_presets.BUILTIN["Web"]}},
                {"export_presets": {"x" * 41: export_presets.BUILTIN["Web"]}},
                {"export_presets": {"Bad": {"formats": ["glb"]}}}, {"export_folder": 5}):
        with pytest.raises(ValueError):
            settings_store.save(bad)
