# Asking ModelGen for characters: a guide for client programs

ModelGen makes people as rigged, animated game characters: any age from a baby to an old person,
dressed, with hair, in a realistic or a drawn style, with animation clips and hair and clothes that
swing. This guide says what to send so the result is right first time. The full contract is in
`API.md` (section Characters); the copy-in client is `modelgen_client.py`.

ModelGen runs on this PC at `http://127.0.0.1:8770/v1`. Check `GET /v1/health` first; every other
call needs the key from ModelGen's `data\api_key.txt` as `X-ModelGen-Key` (the client does this).

## Two ways to ask

| | a character sheet (`character`) | plain words (`object`) |
|---|---|---|
| what you send | the person's numbers and look | "an old grandma with a bun and glasses" |
| who decides | you | the designer, tailor and hair agents (listed back in `assumed`) |
| Claude usage | none | three short calls (about $0.05 together) |
| time | about 5 minutes with the 12 everyday clips | a minute more |
| exact | the same sheet gives the same character | close to what you described |

`GET /v1/characters` lists every field, the garment and hair types, the face sliders, the styles
and the clip names. Ask it rather than hard-coding this guide's lists.

## The sheet

```json
{"client": "mygame", "outputs": ["game", "full"],
 "character": {"name": "cool guy", "age": 26, "sex": "male", "build": "athletic",
               "style": "realistic",
               "hair": {"style": "undercut", "colour": "#1d1612"},
               "outfit": [{"type": "tshirt", "colour": "#f2f2f2"}, {"type": "jeans", "colour": "#2f3e5c"},
                          {"type": "sneakers", "colour": "#f5f5f5"}, {"type": "leather_jacket", "colour": "#1c1c1e"}],
               "face": {"chin-width-decr-incr": 0.5},
               "clips": ["Idle_Loop", "Walk_Loop", "Jog_Fwd_Loop", "Punch_Jab"]}}
```

- **Who**: `age` in years (0.5 a baby, 8 a child, 80 an old person), `sex`, `build`, `height_cm`
  (leave it out for the median of the age and sex), `ancestry`, `skin`, `eyes`. Left out, the
  ancestry, skin tone and face are picked for each character (fixed by the sheet, so the same sheet
  gives the same person, and no two characters share the average head); a face reads as a man's, a
  woman's, a child's or an old person's by its age and sex.
- **Look**: `outfit` (one inner top, one outer top, one bottom or a dress or a onesie, one pair of
  shoes; skirts and dresses take a `length`), `hair` (`style`, `colour`, `stubble` 0..1 for a man's
  beard shadow, `beard` `stubble`/`short`/`full`/`goatee` and `moustache` `thin`/`full`; never on a
  child), `brows`, `accessories` (glasses), `face` sliders (-1..1; small values look natural; four
  to eight spread over the face make it a person's own). Giving any face slider replaces the picked
  face entirely.
- **How a garment is worn**: an inner top takes `length` `tucked`, `normal` or `long`; an outer top
  (`cardigan`, `jacket`, `leather_jacket`, `coat`) takes `closure` `open`, `half` or `closed` (a coat
  is closed unless asked); a leather jacket takes `details` `biker` (the default: slanted zip, belt,
  shoulder straps) or `plain`.
- **Species**: `human` (the default), `elf` (pointed tall ears, high cheekbones, slim), `orc` (a broad
  jaw with two lower tusks, a heavy brow, grey-green skin, muscular), `zombie` (grey blotched skin, a
  gaunt face, clouded eyes), `alien` (a tall smooth cranium, large dark eyes, grey-blue or green
  skin) or `robot` (rigid plates built for every main bone, no skin). Creatures shaped like people
  are species too: `goblin`, `troll`, `ogre`, `dwarf`, `gnome` and `vampire` (their own faces, ears,
  skin and build), `mummy` (wrappings as its skin), `skeleton` (bones in place of a body) and
  `werewolf` (a wolf's head, a mane, a tail, claws, fur as its skin). Every species keeps the same
  skeleton, so the clips and the swinging parts work the same. A dragon, a golem or a robot dog is
  not a character: ask for it in words or with a `creature` sheet (`API.md`, Sheet paths).
- **Armour and more**: `tunic`, `uniform_jacket` and `robe` (a long robe with a rope belt); armour,
  each plate following one bone: `cuirass` (breastplate, fauld, tassets), `pauldrons`, `gauntlets`,
  `greaves`, `helmet`, with `material` `plate` (the default) or `leather` and, on a helmet,
  `details` `open` (a nose bar), `closed` (an eye slit), `bare` (no nose bar, the edge above the
  brows) or `kettle` (a brimmed war hat); a `tunic` or `pants` may be `material` `mail`; `gloves`; a `cape` (`length` `knee`,
  `midi` or `long`) that swings; hats (`cap`, `beanie`, `brimmed_hat`, `pointed_hat`); bags
  (`backpack`, `satchel`). Hair under a hat or helmet is trimmed away. A cuirass is not worn with a
  jacket or coat. Each piece has a fixed share of the 20 000 game triangles.
- **Pieces no garment makes**: `pieces`, up to 12 of `{name, about, bone, held, mirror, size_m,
  triangles, colour}`, built from scratch by the build team and fixed to one bone: a sword, staff or
  gun held in `hand_r` (it sits across the palm as in a real grip), a helmet of an unusual shape on
  `head`, a robot's plates. Give a `colour`, or a piece is plain steel.
- **Style**: `realistic`, `cartoon`, `shonen_anime` or `gritty_anime`. A drawn style is a general
  look (big eyes, flat cel colour, an outline); ModelGen never copies a named character from a show.
- **Clips**: leave out for 12 everyday clips; `"all"` for all 42; a list of names; `[]` for none. A
  list may also hold a motion in words (`"waves hello"`, or `"text:does a spinning kick"`): it is
  made by a small text-to-motion model when `characters.text_motion` is on in `config.yaml`, else
  the library clip whose name fits it best is used. A game that ships a made clip ships
  `data\text_motion\qtmesh_t2m\ATTRIBUTION.md` with it.

Every value ModelGen fills in is listed in `assumed`. A sheet that cannot be built is refused with
the field named.

## What you get

- `game/<name>_game.glb` (20 000 triangles) and `_LOD1`, `_LOD2` (half, a fifth), each with the
  skeleton, the skin weights and every clip; `exports/` the full-detail GLB and FBX.
- The **53-bone game skeleton** (Unreal-style names: `pelvis`, `spine_01`..`03`, `upperarm_l`,
  fingers...), Z up in Blender (Y up in the GLB), facing the front, feet on the floor at the origin,
  real scale in metres.
- Swinging parts hang from **spring chains** (`spring_<piece>_<chain>_<bone>`), baked into every clip.
  To run them live instead, read `mg_spring` on each chain's root bone and `mg_collider` on the body
  bones (see `API.md`), and drop the baked spring keys.
- A drawn style's materials carry `mg_toon_colors`, `mg_toon_stops`, `mg_toon_light` and
  `mg_outline`: draw them as cel shading with an outline of that width, with no tone mapping (the
  lit band is the colour itself, as ModelGen's renders and viewer show it).
- **Face expressions** as shape keys on the body, lashes, brows, teeth and tongue, in the GLB and FBX:
  `blink`, `blink_l`, `blink_r`, `smile`, `angry`, and the talking mouths `mouth_open`, `mouth_o`,
  `mouth_ee`, `mouth_mbp`.
- `clips.json` (the clips, their frames, 30 a second) and `renders/sheet_clips.jpg` (four frames of
  each).

## Using the clips

Clips are in place: they do not move the character forward. Move it in your game yourself, at a
speed where the feet do not slide (set it by eye once per clip; a shorter character takes shorter
steps). The loops (`*_loop`) repeat seamlessly; `jump_start`, `jump_loop` and `jump_land` play in
order.

## What the clothes, shoes, hair and face are

- Clothes have a cut: tops hang from the chest and shoulders, sleeves and trouser legs are tubes that
  never narrow going up, trousers reach down onto the shoe. Each has its cloth (jeans are denim, a
  leather jacket leather, a sweater knit) with folds at the elbows, knees and waist, raised hems with
  a line of stitches, side seams, and on trousers a waistband, a fly, back pockets and belt loops. A
  shirt, jacket, leather jacket and coat have a collar. A jacket, leather jacket and cardigan are worn
  open in a V (narrow at the hem). A leather jacket is a biker's: lapels, a zip, a belt with a buckle,
  shoulder straps, zips on the cuffs and the chest pockets.
  A `coat` is one piece with lapels, buttons and pockets, closed unless asked; its tails swing. A
  `onesie` is soft with closed feet; a `dress` is fitted at the waist and flares. Under a coat, the
  top's hem stays inside it.
- Shoes are separate shoes, not painted feet, built in their parts (a shaped last, the opening
  with its collar, sewn-on panels, a real sole, threaded laces tied in a bow): `sneakers`,
  `high_tops`, `runners`, `shoes`, `oxfords`, `loafers`, `flats`, `boots` (ankle boots, laced up
  the shaft, a pull tab), `work_boots`, `chelsea_boots`, `tall_boots`. A boot's shaft grows out of
  the upper as one surface; `boots` take `length` `ankle`, `calf` or `knee`. Any shoe may take
  `material` (`leather`, `suede`, `canvas`, `patent`), `toe_shape` (`round`, `almond`, `square`,
  `pointed`), `sole_colour`, `accent` (the panels) and `lace_colour`; left out, each kind has its
  own. Full-length trousers stop on a boot's shaft, so the boot shows. The foot inside is removed.
- Hair is locks over the scalp, all starting on one front hairline. `undercut`, `quiff` and `fade`
  have short sides of real hair down to the ears; `side_part` is combed across from a parting;
  `braids` swing on spring chains; `wavy` is long and waved; a `buzz` cut is the cropped scalp
  itself. Brows are hair strokes over a soft shadow on the skin. `stubble` shows from about 0.35; a
  beard thins out at its edge, its cheek line curving up into the sideburns.
- Hands rest gently curled, as real hands do.
- All of this reaches the game file as pictures (base colour, roughness, normal map), so it needs no
  shader work in your engine.

## Animals

An animal is not a character sheet: ask for it in plain words (`object`, "a white horse", "a
wolf"). It is the closest rigged, animated animal from the free Quaternius packs (CC0: horses,
cattle, deer, dogs, wolves, foxes, farm animals, fish, whales, dinosaurs), with the pack's own
skeleton and clips, recoloured and sized from the words. A four-legged animal no pack has ("a
rhino") is designed by the animal designer and built on a four-legged skeleton with a walk and an
idle when `animals.four_legged` is on in `config.yaml` (off by default: experimental, a smooth
one-piece body); else the build team makes it.

## Common mistakes

- Two outer tops, a dress with trousers, a onesie with anything but shoes: refused, with the reason.
- Face slider values near 1 or -1 on many sliders at once look like caricatures: keep most under 0.6.
- `clips: "all"` triples the build time; ask for the clips your game uses.
- A long skirt or coat with deep knee lifts (a sprint, a kick) can show the leg through the cloth.
  Over a flared skirt or a coat the arms are turned out a little in every clip, so the hands pass
  clear of it.

## How a character is checked

Every character is measured before it is kept: its height, standing on the floor, the full
skeleton, every vertex skinned to at most four bones, skin that does not tear in test poses,
clothes covering the skin at rest, in test poses and as each clip plays (`clothes_cover_moving`,
hands left out), hair covering the scalp, feet that stay planted in the loops, and an idle stance
with the feet under the hips. A job can also ask for the one critic's review (`review: true`): its
acceptance list, three independent reviews and their verdict (see API.md, Reviews), judged against
photos of real people like the character; one version only.
