"""rig._true_sheen: Blender's glTF exporter drops the Sheen Weight and writes the full Sheen Tint, so
the tint must carry the strength before export (once only), and mg_sheen tells the viewer so.
Blender is faked: rig only needs bpy, bmesh and mathutils to import."""
import importlib
import sys
import types

import pytest


class _Anything(types.ModuleType):
    """A stand-in module: every name on it is a harmless dummy."""
    def __getattr__(self, name):
        if name.startswith("__"):
            raise AttributeError(name)
        return type(name, (), {"__init__": lambda self, *a, **k: None})


@pytest.fixture
def rig(monkeypatch):
    for name in ("bpy", "bmesh", "mathutils", "bpy.types", "bpy.props"):
        monkeypatch.setitem(sys.modules, name, _Anything(name))
    for name in [m for m in sys.modules if m.startswith("modelgen.bpy_lib")]:
        monkeypatch.delitem(sys.modules, name)
    return importlib.import_module("modelgen.bpy_lib.rig")


class _Socket:
    def __init__(self, value, linked=False):
        self.default_value, self.is_linked = value, linked


class _Bsdf:
    type = "BSDF_PRINCIPLED"

    def __init__(self, weight, tint=(1.0, 1.0, 1.0, 1.0), linked=False):
        self.inputs = {"Sheen Weight": _Socket(weight), "Sheen Tint": _Socket(tint, linked)}


class _Mat(dict):
    def __init__(self, *nodes):
        super().__init__()
        self.node_tree = types.SimpleNamespace(nodes=list(nodes))


def test_tint_carries_the_weight_once_and_is_marked(rig):
    bsdf = _Bsdf(0.4)
    mat = _Mat(bsdf)
    rig._true_sheen(mat)
    rig._true_sheen(mat)  # a second export in the same job must not compound
    assert bsdf.inputs["Sheen Tint"].default_value == pytest.approx((0.2, 0.2, 0.2, 1.0))
    assert mat["mg_sheen"] == pytest.approx(0.4)


def test_no_sheen_or_a_linked_tint_is_left_alone(rig):
    plain, linked = _Bsdf(0.0), _Bsdf(0.5, linked=True)
    a, b = _Mat(plain), _Mat(linked)
    rig._true_sheen(a)
    rig._true_sheen(b)
    assert plain.inputs["Sheen Tint"].default_value == (1.0, 1.0, 1.0, 1.0) and "mg_sheen" not in a
    assert linked.inputs["Sheen Tint"].default_value == (1.0, 1.0, 1.0, 1.0) and "mg_sheen" not in b
