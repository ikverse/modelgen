"""The bench's brief step: a saved spec is used as it is, a bare request takes the normal brief."""

import asyncio

from modelgen import bench


def test_every_bench_file_loads_and_a_bare_request_takes_the_normal_brief():
    specs = bench.load_specs()
    with_spec = [s for s in specs if s.get("spec")]
    bare = [s for s in specs if not s.get("spec")]
    assert with_spec and bare and all(s.get("request") for s in bare)
    asked = []

    async def normal(project, request, sheet=None):
        asked.append((request, sheet))
        return {"made": "by the brief"}

    brief = bench._saved_brief(specs, normal)
    one = with_spec[0]
    assert asyncio.run(brief("p", one.get("request") or one["title"], None)) == one["spec"] and not asked
    assert asyncio.run(brief("p", bare[0]["request"], "a sheet")) == {"made": "by the brief"}
    assert asked == [(bare[0]["request"], "a sheet")]
