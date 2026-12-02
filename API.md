# ModelGen API (v1)

Other programs on this PC can ask ModelGen for a 3D object and pick up its files when it is ready.
The Village is the first one. ModelGen must be running (`ModelGen.bat`); the API lives on the same
server as the page, `http://127.0.0.1:8770/v1`.

The quickest way in is [`modelgen_client.py`](modelgen_client.py): copy that one file into your
project (standard library only).

```python
from modelgen_client import ModelGen

mg = ModelGen(client="village")
if mg.health()["ok"]:
    job = mg.get("fire hydrant", notes="old cast iron, red", size={"h": 80, "unit": "cm"},
                 outputs=["game", "views"], style="flat", timeout=3600)
    if job["status"] == "done" and job["passed"]:
        glb = job["files"][job["main"]["game"]]["path"]
```

## Access

- Only programs on this PC: a request from another address is refused (403).
- Never from a web page: a request with an `Origin` header is refused (403), so a website open in
  the browser cannot start builds.
- Every call except `/v1/health` needs the key, sent as the `X-ModelGen-Key` header. ModelGen makes
  it on first start in `data\api_key.txt` (in the ModelGen folder); `modelgen_client.py` reads it
  from there. A missing or wrong key gets 401.

Errors come back as `{"detail": "what is wrong"}` with status 400 (a bad request), 401, 403 or 404.

## How a job runs

1. Jobs are built **one at a time, oldest first**. A job also waits while any other build runs,
   including one started on ModelGen's page.
2. With `reuse` on (the default), ModelGen first looks for an accepted model it made before. A small
   agent (about $0.05) checks that a match really is the object asked for; then the job is done in
   seconds with `source: "existing"` and costs nothing more.
3. Otherwise a new model is made, the same way as from the page:
   - an object in the free ready-made catalogue is made from it in about a minute (`ready_made`);
   - a car is made by the car generator in under a minute (`car_generator`);
   - a mechanical part the part tools make (gears, racks, shafts) is built from its numbers in 1 to 3
     minutes with no agents (`part_tools`; see Mechanisms);
   - a person (a baby, a girl, an old man, a nerd...) is built as a rigged, animated game character
     from a character sheet in a few minutes (`character`; see Characters);
   - a building, a scene, a vehicle that is not a car, a creature, a piece of furniture, a prop, a
     device or a container (a mug, a vase, a bottle, a teapot) is built whole by code from its sheet,
     which a designer agent fills from your words or you send yourself (`building`, `environment`,
     `vehicle`, `creature`, `furniture`, `prop`, `device`, `container`; see Sheet paths). An animal
     from the packs answers `animal`;
   - anything else (headphones, a controller, a watch, a lamp, a tool) is described as tested forms by
     the forms designer and built by code (`forms`, the `forms` sheet; see Sheet paths). No object is
     built by agents writing Blender code; only a car is built by the car builder (`built`).
4. **Nobody is asked anything.** An agent that would ask a question decides itself. Reaching the
   job's `budget_usd`, or today's spending limit, stops the build instead of asking.
5. After each version the next one is built with the critic's sheet changes, until a version passes
   (every check, every must-show feature of its acceptance list, and a score of at least
   `loop.pass_score`) or `max_versions` versions are made. The best version is **accepted
   automatically**. See Reviews for how a version is scored.
6. `passed` says whether that version's score is at least your `min_score` (a ready-made or
   generated model has no score: then it is whether its checks passed). Decide yourself whether to
   use a model that did not pass.
7. If `views` were asked for, the angle pictures are rendered last (a few minutes).
8. Every model is made generic: no brand names, logos or a brand's signature shapes.

**The Claude usage limit.** The agents run on this PC's Claude subscription through ClaudeIn;
`cost_usd` is what the runs would cost, an estimate. When the usage limit is reached the job goes to
`waiting_for_usage` and **the whole queue pauses**, trying again every 15 minutes until the limit
resets. Nothing fails because of it.

**Restarts and updates.** A job that was building when ModelGen closed goes back in the queue and
carries on with its model; queued jobs stay queued. While jobs are queued, ModelGen's page asks
before installing an update.

**On ModelGen's page** a job's model shows in the model list as "from village · ...". The page and
its chat never jump to it on their own; the person can open, stop or delete it like any other.

## Endpoints

### `GET /v1/health` (no key)

```json
{"ok": true, "app": "ModelGen", "api": "v1", "version": "1.0.1", "blender": true, "claudein": true,
 "queued": 2, "building": "j_3f2a9c1b7d4e", "paused_for_usage": false, "retry_at": null}
```

If this call fails, ModelGen is not running: fall back to something else. Do not run
`ModelGen.bat` from another program blindly; it stops a ModelGen that is already running.

### `POST /v1/jobs`

```json
{"object": "fire hydrant",
 "client": "village",
 "notes": "old cast iron, red",
 "size": {"w": 30, "d": 30, "h": 80, "unit": "cm"},
 "references": ["C:\\photos\\hydrant.jpg", "https://example.com/hydrant.png"],
 "request_key": "news-0412-hydrant",
 "outputs": ["game", "full", "views"],
 "style": "realistic", "camera": "persp",
 "reuse": true, "max_versions": 2, "min_score": 70, "budget_usd": 6}
```

| field | | |
|---|---|---|
| `object` | required | what to make, in a few words (up to 200 characters) |
| `client` | required | your program's name: lowercase letters, digits, `-`, `_` |
| `notes` | | details: colour, style, era, condition (up to 2000 characters) |
| `size` | | any of `w`, `d`, `h` (or `width`, `depth`, `height`) and `unit` `mm`, `cm` or `m` (default `cm`) |
| `references` | | up to 4 images: full file paths on this PC or http(s) links; they are copied in |
| `request_key` | | your own id for this request; sending the same key again returns the same job |
| `outputs` | `["game", "full"]` | which files you want (see Files) |
| `species` | `human` | `human`, `elf`, `orc`, `zombie`, `alien`, `robot`, `goblin`, `troll`, `ogre`, `dwarf`, `gnome`, `vampire`, `mummy`, `skeleton` or `werewolf`: face, ears, skin and build on the same skeleton (a robot: rigid built plates per bone, no skin) |
| `style` | `realistic` | pictures: `realistic` (photo studio), `flat` (flat colours, dark outline) or `explainer` (each part one clean saturated colour, soft light, crisp outline: for learning videos) |
| `camera` | `persp` | pictures: `persp` (15° above) or `ortho` (flat, side-on, no shadows) |
| `angle` | `front` | motion pictures: `front`, `front34` or `side` |
| `cut` | `auto` | cutaway: the half of each housing nearest the camera is cut away through its axis; or `top`, `side`, `front` |
| `colours` | the palette | explainer colour per part, `{"wheel": "#2e86ab"}` |
| `mechanism` | | a mechanical part or mechanism by its numbers (see Mechanisms); `object` may then be left out |
| `design` | | a Village vector design to match in 3D, instead of `mechanism` (see From a Village design) |
| `character` | | a person by their character sheet (see Characters); `object` may then be left out |
| `building`, `scene`, `vehicle`, `creature`, `furniture`, `prop`, `device` | | one of these: the model by its sheet (see Sheet paths); `object` may then be left out |
| `custom_parts` | | with one of those sheets: up to 4 pieces the sheet cannot make, each `{name, description, size: [w, d, h] m, at: [x, y, z] m, rotation_deg}`; the forms designer describes each as forms and code builds it |
| `review` | `false` | a job that gives a sheet only (`character` or a sheet path's): `true` has the one critic review it (an acceptance list is written, three reviews, the verdict; never another version, so the same sheet still gives the same model) |
| `reuse` | `true` | use a model made before when one fits |
| `max_versions` | `2` | 1 to 5 |
| `min_score` | `70` | 0 to 100: the score `passed` needs (the page shows it divided by 10) |
| `budget_usd` | the page's per-model limit | the spending limit for this model |

Answer: the job (as below) with `status: "queued"` and its `position` in the queue. An identical
request from the same program that is still queued returns that job instead of queueing twice.

### `GET /v1/jobs/{id}`

```json
{"id": "j_3f2a9c1b7d4e", "client": "village", "request_key": "news-0412-hydrant", "object": "fire hydrant",
 "status": "done", "step": "", "position": null,
 "project": "fire-hydrant", "version": 2, "score": 84, "passed": true, "source": "built",
 "cost_usd": 4.12, "error": null, "notes": [], "retry_at": null,
 "created": "2026-11-18T14:02:11", "started": "2026-11-18T14:02:12", "finished": "2026-11-18T14:51:40",
 "request": {"object": "fire hydrant", "notes": "...", "size": {"height": 80, "unit": "cm"}, "...": "..."},
 "main": {"game": "game/fire-hydrant_game.glb", "full": "exports/fire-hydrant.glb",
          "views": "views/realistic-persp/views.json"},
 "files": {"game/fire-hydrant_game.glb": {"url": "http://127.0.0.1:8770/files/fire-hydrant/v2/game/fire-hydrant_game.glb",
                                          "path": "C:\\...\\ModelGen\\projects\\fire-hydrant\\v2\\game\\fire-hydrant_game.glb"},
           "...": "..."}}
```

| `status` | |
|---|---|
| `queued` | waiting its turn (`position` 1 is next) |
| `building` | being made; `step` says what is happening now |
| `waiting_for_usage` | paused for the Claude usage limit until `retry_at` |
| `done` | finished: `files`, `score`, `passed` are set |
| `failed` | `error` says why |
| `cancelled` | cancelled by you |

`notes` lists anything worth knowing that did not fail the job (a later version failed and an
earlier one was kept; the angle pictures could not be made).

`files` maps each file's path inside the version folder to its `url` and its `path` on disk. A
program on this PC can simply copy the file from `path`. `main` names the file to start from for
each output.

### Other calls

- `GET /v1/jobs?client=village&status=queued,building&limit=50`: jobs, newest first.
- `POST /v1/jobs/{id}/cancel`: takes a job out of the queue or stops its build (what was built is
  kept on ModelGen's page).
- `GET /v1/models?q=fire hydrant&limit=10&min_score=70`: `{"models": [...], "ready_made": [...]}`.
  `models` are accepted models that match and reach `min_score` (default `70`, as for a job; a
  ready-made or part-tools model without a score needs to have passed its checks), best first, each with `name`, `title`, `source`, `version`,
  `score`, `passed`, `size_m`, `views` (the angle picture sets it has), `files` and `main`.
  `ready_made` are catalogue models not made yet; a job for that object makes one in a minute.
- `GET /v1/models/{name}`: one accepted model with all its files.
- `GET /v1/parts`: every part type the part tools build, with its fields, units, allowed ranges and
  defaults; also the styles, angles and the explainer palette.
- `GET /v1/characters`: the fields of a character sheet, with units, ranges and defaults; the
  skeleton and the clips a character comes with.
- `GET /v1/kinds`: every sheet path installed, each with its sheet's key, its `source`, its types
  and styles, and the sheet's fields with units, ranges and choices.

## Characters (people)

A request for a person ("a cool guy", "an old grandma", "baby girl", "a nerd") is built by the
character path: the character designer agent (about $0.05) writes a character sheet, then the body
is made from it exactly, with no build team. A job can instead carry the sheet itself as `character`;
then no agent runs at all (`cost_usd` 0):

```json
{"client": "village", "character": {"name": "cool guy", "age": 26, "sex": "male", "build": "athletic"},
 "outputs": ["game", "full"]}
```

| field | | |
|---|---|---|
| `age` | `30` | years, 0 to 95: 0.5 is a six-month-old baby, 8 a child, 80 an old person |
| `sex` | `neutral` | `female`, `male` or `neutral` |
| `height_cm` | the median for the age and sex | 40 to 230 |
| `build` | `average` | `skinny`, `slim`, `average`, `athletic`, `muscular`, `stocky`, `chubby`, `heavy` |
| `muscle`, `weight`, `proportions` | from `build`; `0.5` | 0 to 1, 0.5 average; they override `build` |
| `ancestry` | picked for the character | `african`, `asian` or `caucasian`, or shares `{"asian": 3, "caucasian": 1}`; left out, one is picked per character (fixed by the sheet) |
| `skin`, `eyes` | typical for the ancestry | `#rrggbb`; a skin left out is picked within the ancestry's range |
| `style` | `realistic` | `realistic`, `cartoon`, `shonen_anime` or `gritty_anime`: proportions (head, eyes, legs), face, cel shading and an outline width for the drawn ones |
| `look` | | hair, clothes and face in words (with plain words, the tailor and hair agents dress the character from it) |
| `outfit` | plain clothes for the age | `[{"type", "colour", "length", "closure", "details"}]`: one inner top, one outer top (`cardigan`, `jacket`, `leather_jacket`, `coat`), one bottom or a `dress` or a `onesie`, one pair of shoes, and over them armour (`cuirass`, `pauldrons`, `gauntlets`, `greaves`, `helmet`; `material` `plate` or `leather`; a helmet's `details` `open`, `closed`, `bare` or `kettle`; a `tunic` or `pants` may be `material` `mail`), `gloves`, a `cape` (`length` `knee`/`midi`/`long`), a hat and a bag; a `robe` is worn as a dress; shoes `sneakers`, `high_tops`, `runners`, `shoes`, `oxfords`, `loafers`, `flats`, `boots` (`length` `ankle`/`calf`/`knee`), `work_boots`, `chelsea_boots`, `tall_boots`, each optionally with `material` (`leather`, `suede`, `canvas`, `patent`), `toe_shape` (`round`, `almond`, `square`, `pointed`), `sole_colour`, `accent` and `lace_colour`; types and slots in `GET /v1/characters`. `length`: a skirt or dress `mini`/`knee`/`midi`/`long`, an inner top `tucked`/`normal`/`long`; `closure` (outer tops): `open`, `half`, `closed`; `details` (leather jacket): `biker` or `plain` |
| `hair` | by age and sex | `{"style", "colour", "stubble": 0..1, "beard", "moustache"}` (stubble: a man's beard shadow; `beard` `stubble`/`short`/`full`/`goatee`, `moustache` `thin`/`full`; none on a child): `bald`, `buzz`, `short`, `crew`, `undercut`, `quiff`, `fade`, `side_part`, `medium`, `bob`, `long`, `wavy`, `ponytail`, `bun`, `braids`, `spiky`, `curly`, `afro` |
| `brows` | the hair's colour | `{"colour", "thickness": 0..1, "arch": 0..1}` |
| `accessories` | | `[{"type": "glasses", "shape": "round" or "square", "frame": "thin" or "thick", "colour"}]` |
| `pieces` | | up to 12 `{"name", "about", "bone", "held", "mirror", "size_m", "triangles", "colour"}`: what no garment makes (a sword or staff held in `hand_r`, an unusual helmet, a robot's plates), built from scratch by the build team (agent cost) and fixed to one bone; bones and triangle limits in `GET /v1/characters` |
| `face` | picked for the character | `{"slider": -1..1}`: nose, eyes, mouth, chin, head shape...; the names in `GET /v1/characters`. Left out, a face is picked by age and sex with a small variation of its own; any slider given replaces it entirely |
| `clips` | `"default"` | animation clips: `"default"` (12 everyday clips: idle, walk, jog, sprint, jump start/loop/land, punch, talking, dance, sitting, crouching), `"all"` (the whole library, 42), a list of clip names (`GET /v1/characters` lists them) or motions in words (`"waves hello"`, `"text:does a spinning kick"`: made by the text-to-motion model when `characters.text_motion` is on, else the closest library clip; ship `data\text_motion\qtmesh_t2m\ATTRIBUTION.md` with a game that uses one), or `[]` for none |

Every value filled in is listed in `assumed`; a sheet that cannot be built is refused with the
field named (`character.age must be from 0.0 to 95.0, not 130`). The job's answer has `source:
"character"` and `character: {"key", "sheet"}`.

What you get: the body (MakeHuman's free CC0 body data, newborn to 90 years) at the real height,
standing on the floor at the origin, Z up, facing -Y, with a **53-bone game skeleton** (`pelvis`,
`spine_01`..`03`, `neck_01`, `head`, `clavicle_l`, `upperarm_l`, `lowerarm_l`, `hand_l`, three bones
per finger, `thigh_l`, `calf_l`, `foot_l`, `ball_l` and the same on the right) and skin weights of
at most four bones per vertex, in the GLB and FBX files (full and game). The game file is held to
20 000 triangles, with lower-detail versions that keep the skeleton. Clothes, shoes, hair, brows
and glasses are separate meshes skinned to the same skeleton (body skin hidden under clothes is
removed). Cloth, leather, skin, eyes and hair carry their look as pictures in the GLB (base colour,
roughness and a normal map per part, 1024 px, JPEG): a realistic character's game file is about 7
MB. A character built in the chat is also scored by the critic (judged against photos of real people
like it, with face, hand and pose close-ups and frames of its clips), and up to
`characters.max_rounds` versions are built until one passes; a `/v1` job's character is not, unless
the job asks for `review: true` (a score and the critic's words, one version only). Without it the
job has no `score`, and `passed` is whether its measured checks passed: height, on the floor,
skeleton, skinning, skin following the bones, clothes covering the skin at rest, in test poses and
as each clip plays (hands left out), hair covering the scalp, feet planted in the loops, and an
idle stance with the feet under the hips. A drawn style's materials carry `mg_toon_colors`, `mg_toon_stops`, `mg_toon_light` (cel
bands) and `mg_outline` (outline width, metres) as material extras: draw them as toon shading with an
inverted-hull outline and no tone mapping (the lit band is the colour itself). The body, lashes, brows,
teeth and tongue carry nine face shape keys: `blink`, `blink_l`, `blink_r`, `smile`, `angry`,
`mouth_open`, `mouth_o`, `mouth_ee`, `mouth_mbp`. Its clips come from the free Quaternius Universal Animation Library (CC0,
`assets_cc0\animations`), moved onto the character's own skeleton, named in lower case
(`walk_loop`, `punch_jab`...), 30 frames a second, in place (no root motion: move the character in
your game). The version's `clips.json` lists them with their frame counts, and
`renders\sheet_clips.jpg` shows four frames of each. A character asked for with `clips: []`
carries only `rig_test`, a 4-second loop that moves every main joint. A build with the 12 everyday
clips and swinging clothes takes about 5 minutes; with `"all"`, roughly three times that.

Secondary motion: what swings (a ponytail, long hair, a skirt, a dress's skirt, coat tails) hangs
from extra spring chains in the skeleton (`spring_<piece>_<chain>_<bone>`), simulated by ModelGen's
own physics engine and **baked into every clip**, so any engine that plays the clips shows it. Each
chain's root bone also carries `mg_spring` in its extras (JSON: `stiffness`, `drag`, `gravity`,
`radius`, `chain`: its bones) and the body bones carry `mg_collider` (a capsule radius, metres along
the bone): an engine can drop the baked spring keys and run the springs live instead, as ModelGen's
viewer does (it can also drop the character as a ragdoll).

### Animals

An animal is asked for in words (`object`): the closest rigged, animated animal from the free
Quaternius packs (CC0, `assets_cc0nimals`) with its own skeleton and clips, recoloured and sized
from the request, no agent cost. A four-legged animal no pack has is designed by the animal
designer and built on a four-legged skeleton (walk and idle) when `animals.four_legged` is on
(off by default, experimental); otherwise the build team makes it.

## Sheet paths (buildings, scenes, vehicles, creatures, furniture, props, devices, containers, forms)

Nine kinds of object are built whole by code from a **sheet**: a small JSON of choices and real
numbers. Ask in words (`object`) and a designer agent fills the sheet; or send the sheet yourself
under its key and no designer runs: the same sheet always gives the same model.

| sheet key | `source` | what it makes | a short sheet |
|---|---|---|---|
| `building` | `building` | house, townhouse, shop, apartment_block, office_tower, warehouse, barn, church, mosque, castle, lighthouse, windmill, pagoda; 14 styles | `{"type": "house", "style": "georgian", "storeys": 3}` |
| `scene` | `environment` | a scene on its own ground: terrain, water, routes, zones, plants, street pieces, buildings | `{"size": [80, 60], "terrain": {"kind": "rolling"}, "zones": [{"kind": "playground", "at": [0, 0], "size": [24, 18]}]}` |
| `vehicle` | `vehicle` | 29 types that are not cars: city_bus, fire_engine, bicycle, excavator, farm_tractor, steam_locomotive, tram... | `{"type": "city_bus"}` |
| `creature` | `creature` | dragon, wyvern, serpent, minotaur, golem, robot, robot_dog, toy, monster...; finishes from `scales` to `bronze` (a statue) | `{"type": "dragon", "size": 3.0}` |
| `furniture` | `furniture` | chair, armchair, stool, table, desk, bed, sofa, shelf, cabinet, wardrobe, kitchen_unit; 6 styles | `{"type": "sofa", "style": "victorian", "upholstery": "buttoned"}` |
| `prop` | `prop` | sword, axe, bow, shield, staff, crate, barrel, chest, oil_drum, pallet, sign, traffic_cone, hydrant | `{"type": "sword", "kind": "arming"}` |
| `device` | `device` | phone, tablet, laptop, tv, monitor, console, camera, speaker, remote, handheld, box | `{"type": "phone", "finish": "graphite"}` |
| `container` | `container` | mug, cup, glass, wine_glass, bowl, plate, vase, bottle, jar, jug, teapot, kettle, cooking_pot, bucket, flowerpot | `{"type": "teapot", "material": "ceramic"}` |
| `forms` | `forms` | anything else: the object as parts, each one tested form (turned, lofted, box, tube, cylinder, ball, slab, ring) with real sizes, a surface and an optional mirror | `{"object": "a mallet", "surfaces": {"wood": {"finish": "wood", "colour": "#8a5a32"}}, "parts": [{"name": "head", "surface": "wood", "form": {"kind": "cylinder", "from": [-0.06, 0, 0.3], "to": [0.06, 0, 0.3], "radius": 0.035}}]}` |

```json
{"client": "village", "building": {"type": "church", "style": "georgian"}, "outputs": ["game"]}
```

- **Ask `GET /v1/kinds`** for every key's types, styles and fields with their units and ranges,
  instead of hard-coding this table. A sheet needs only what you care about: everything left out is
  filled from the type, the style and the sheet's `seed`, and listed back in the job's `assumed`.
- **A sheet that cannot be built is refused with 400** and the field named (`building: type must be
  one of: house, townhouse...`). Numbers outside the real range for the type are moved into it.
- **The finished job** has `source` as in the table and `sheet: {path, key, sheet, custom_parts}`:
  the sheet as it was built, every value filled in (`key` is the same for the same model). Send that
  sheet again, changed, for a variant.
- **`custom_parts`** go with a sheet: pieces its code cannot make (a weather vane, a figurehead).
  The forms designer describes each one as forms (turned, lofted, boxed, tubed...) and code builds it;
  a piece no forms sheet can be made for is left out and named in the job's `missing`.
- **`review: true`** has the one critic review the model once (`sheet.review`; see Reviews). A sheet
  job is never given a second version by itself.
- **A scene places other paths' models.** A building in `scene.buildings` may carry the building
  path's sheet (`{"at": [x, y], "rotation_deg": 20, "sheet": {"type": "church"}}`; with only a `size`
  it is a plain house, and `building_style` names the one style of the scene's houses). An item may
  be `{"path": "vehicle" | "furniture" | "prop", "sheet": {...}, "at": [x, y], "rotation_deg"}`, at
  most six a scene. Buildings in a scene are far versions (plain walls, flat windows).
- Creatures of two legs that are people-shaped (a goblin, a troll, a mummy, a skeleton, a werewolf)
  are **characters**: send them as `character` with `species` (see Characters).
- In the game files, copies of a part share one mesh, patterns are baked into packed pictures, and
  a scene's ground keeps its colours as vertex colours (`COLOR_0`).

## Mechanisms (gears and other mechanical parts)

A job can carry `mechanism`: the parts by their engineering numbers. When every part has a tool
(`spur_gear`, `helical_gear`, `ring_gear`, `rack`, `bevel_gear`, `shaft`, `compressor_wheel`,
`turbine_wheel`, `volute` (with `houses`: its wheel), `bearing`, `centre_housing` (with `houses`: its
shaft), `crankshaft`, `connecting_rod` (`on_crank`), `piston` (`on_rod`), `piston_rings`
(`on_piston`), `cylinder` (`houses`: its piston), `bolt`, `nut` and `washer` (`on_bolt`), `spring`,
`pulley` and `belt` (`on`: two pulleys), `sprocket` and `chain` (`on`: two sprockets), `cam`, `follower`
and `valve` (`on_cam`), `planetary_set`, `worm` and `worm_wheel`; `GET /v1/parts` has them all), ModelGen
builds it straight from the tools with no agents, in about 1 to 3 minutes, and `source` is
`part_tools`. The same numbers asked for again return the stored model at once (`existing`, no
agent). A request in plain words that names a mechanical part ("two gears, the small one drives the
big one") goes to the engineer agent first (one short call, about $0.05), then the same way.

```json
{"client": "village",
 "mechanism": {"parts": [{"name": "pinion", "type": "spur_gear", "module": 2, "teeth": 12, "meshes_with": "wheel"},
                         {"name": "wheel", "type": "spur_gear", "module": 2, "teeth": 24}],
               "driver": "pinion", "rpm": 20, "direction": "clockwise"},
 "outputs": ["motion", "game"], "style": "explainer", "angle": "front"}
```

Lengths in mm, angles in degrees. Links: `meshes_with` (a name or a list), `on_shaft` (a shaft
part), `at` (direction from the gear it meshes with: 0 right, 90 up). A mechanism that cannot work
is refused with 400 and the field named ("mechanism: gear wheel has no tooth count", "gears a and b
cannot mesh: different module"). Every value ModelGen filled in is listed in the job's `assumed`;
a finished job also has `mechanism: {key, sizes_mm, colours}`.

The checks measure every part a closed solid, on the floor, and the mesh check at 12 moments
across the loop (meshing teeth never cut into each other or float apart, centre distances and speed
ratios as the sheet says, nothing else passes through anything). A mechanism built in the chat is
then reviewed by the one critic like every other model, its meshing scored from those gates; a
`/v1` job's only with `review: true`. A part no tool makes (a housing, a bracket) is described as
forms by the forms designer and built by code in the mechanism's own frame; it stands still while
the mechanism moves.

### From a Village design

Instead of `mechanism`, a job can send `design`: one of the Village's vector designs (the JSON
object, or the full path of its `design.json` on this PC). Each group whose filled outline is a
toothed ring becomes a spur gear with its teeth counted from the drawing, its bore and hub from the
round shapes inside it and its colour from its fill; gears drawn touching mesh at the angle drawn,
and the largest gear's teeth start where they are drawn. `design_module` (mm) or `design_mm_per_px`
sets the scale (default: a standard module near half the drawn one in pixels). The job then
answers with `design: {mm_per_px, parts: {name: {design_part, teeth, centre_px, tip_radius_px,
module_mm, colour}}, skipped: [{part, why}], unconnected}`. A design with nothing the part tools make
(a person, a background) is refused with 400 and the reason for each group.

## Reviews (the one critic)

Every kind of model is reviewed the same way: a sheet path's, a forms or container model, a car, a
person, a mechanism, a ready-made model. A job is reviewed only with `review: true`; the chat always.

1. **Before anything is built** the acceptance agent writes the **acceptance list**: the 8 to 15
   features the real object must show, its key sizes (each a range in metres with where the number
   comes from) and its colours. It is the same for every version of the model.
2. Each listed feature is matched to what the sheet builds. A feature nothing builds is a **gap**,
   known before the build and returned in `kit_gaps`.
3. After the build the listed sizes and colours are **measured**; a sheet path fixes them and builds
   again before anything is rendered.
4. Three independent critics mark every feature (`present`, `faint`: built but does not read,
   `crude`, `missing`) and judge the silhouette and the clean build against written anchors (a
   person's face and rig, a mechanism's motion too). A "missing" mark on a feature that was built is
   refused. The middle of the three is taken.
5. The score is the weighted mean of the five shared criteria (silhouette 3, proportions 3,
   features 2, clean build 2, colours 1), times ten; proportions, features and colours are computed,
   not judged. A failed hard gate caps the whole score (loose floating pieces or a custom part that
   does not fit: 30; far from the real size: 40). A pose the request names ("shown at rest") is a
   feature of the list every critic marks.

`review` (in `sheet.review` or `character.review`) then holds: `score` (0-100), `summary`,
`passed` with `why`, `tool_faults` and `kit_gaps` (what the kit cannot make yet), `sheet_changes`
(`[{item, change, short}]`, each tied to an item of the list: F3, S2, C1...), `acceptance`
(`[{feature, name, mark}]`) and `measured_score` (0-100, from the measurements alone). A version
passes with every check passing, no must-show feature missing, and a score of at least the pass mark
(`loop.pass_score` in config.yaml).

## Files

Inside the version folder `projects\<model>\v<n>\`:

| output | files |
|---|---|
| `game` | `game/<model>_game.glb` within the object family's triangle limit, `_LOD1.glb`, `_LOD2.glb` (lower detail), `_collision.glb`, `game.json` (triangles, size) |
| `full` | `exports/<model>.glb`, `.fbx`, `.obj`, `.stl` at full detail, and `model.blend` |
| `views` | `views/<style>-<camera>/`: transparent 1024 px PNGs `front`, `front34`, `side`, `back34`, `back`, `top`, a 24-frame turntable `turntable_00` … `turntable_23`, and (persp only) `<view>_shadow.png` for every view but top, plus `views.json` |
| `motion` | `motion/<style>-<camera>/`: transparent 1024 px `frame_000.png` … one seamless loop at 24 frames a second, `motion.json` and `parts.json` |
| `cutaway` | `cutaway/<style>-<camera>/`: the same loop with the housings sliced open (cut faces `#ff2e63`), `cutaway.json`, `parts.json` |
| `exploded` | `exploded/<style>-<camera>/`: 48 frames of the parts sliding apart along the shaft in assembly order and back, `exploded.json` (with each part's offset), `parts.json` |

`motion.json`: `frames`, `fps`, `loop_seconds`, `angle`, `view` (where the camera stood), `repeat`
(play the frames in order and start again: the frame after the last is the first), `mode` (`spin`,
or `swing` when a rack goes back and forth), `driver`, `driver_rpm`, each part's `turns` per loop,
`colours`. The loop is the shortest stretch after which every part looks as it started (a plain
gear repeats after one tooth), so it can be short: repeat it as long as the scene needs. One motion
set is kept per style and camera; asking for another angle renders it again in the same folder.
`parts.json`: for every frame, each part's `name`, `colour`, `box_px` (x0, y0, x1, y1 from the top
left) and `centre_px` (its axis): for labels and arrows. `flows`: air paths in picture pixels
(`intake`, `compressed`, `exhaust_in`, `exhaust` on a turbocharger's housings) for you to draw; they
are not in the pictures.

Angle pictures: azimuth 0 looks at the model's front, 90 at its side, 180 at its back; the
turntable starts at the front and turns 15° a frame. The shadow pictures hold only the soft shadow
on the ground (transparent elsewhere): draw the shadow, then the model, at the same place.

`views.json`:

```json
{"style": "flat", "camera": "persp", "size_px": 1024,
 "size_m": {"width": 0.3, "depth": 0.3, "height": 0.8},
 "views": {"front": {"azimuth_deg": 0, "elevation_deg": 15, "camera": "persp", "lens_mm": 50.0,
                     "distance_m": 2.1, "box_px": [312.0, 40.5, 712.0, 990.2], "ground_px": 990.2},
           "...": "..."},
 "turntable": {"frames": 24, "elevation_deg": 15, "first_azimuth_deg": 0},
 "shadows": true, "files": ["back.png", "back34.png", "..."]}
```

`box_px` is where the model is in the picture (x0, y0, x1, y1 from the top left) and `ground_px`
the height of its lowest point: put that row on your ground line, and scale the picture so the
model's real `size_m` matches your scene. An `ortho` view also gives `pixels_per_metre`.

## The page's export and pictures addresses

The studio page uses these; another local program may too (no key, like the rest of `/api/`).

- `GET /api/shots`: every model with each version's pictures, `[{project, name, created,
  versions: [{id, number, created, score, pictures: [{name, url, kind}]}]}]`; `kind` is `render`
  (turntable, flat and wireframe views) or `close` (close-ups). Contact sheets are left out.
- `GET /api/export/presets`: `{builtin: {name: options}, saved: {name: options}}`.
- `POST /api/projects/{name}/versions/{n}/export`, body = export options (keys missing are taken
  from the named `preset`): runs Blender and returns `{id, version, preset, created, options,
  files: [{name, url, bytes}], zip}`. The files are in
  `projects\<model>\v<n>\exports\custom\<date>-<preset>\` with `export.json`.
- `GET /api/projects/{name}/exports`: those records, newest first.
- `GET /api/projects/{name}/exports/{id}.zip`: one export zipped.
- `POST /api/projects/{name}/exports/{id}/send`: copies it into the send-to folder from Settings.

Export options: `formats` (`glb`, `fbx`, `obj`, `stl`, `blend`), `unit` (`m`, `cm`, `mm`), `up` (`Y`,
`Z`), `pivot` (`base`, `centre`, `origin`), `parts` (`one`, `separate`), `lods` (any of 0 to 3: full,
half, a fifth, a twelfth of the triangles), `collision` (`none`, `box`, `hulls`), `motion`,
`materials` (`plain`, `baked`, `procedural`, `none`), `texture` (512 to 4096), `thumbnail`,
`renders`, `name` (with `{model}` and `{lod}`), `preset`.
