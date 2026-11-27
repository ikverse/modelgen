# ModelGen: the characters path

> 2026-11-27: the rubric and critic notes below are history. A character is now judged by the one
> critic like every model (OBJECTS_PLAN.md, "One critic, and no old build for objects"), and its
> pieces are built by the forms path, never by builder agents.

Written 2026-11-20. The user approved the whole change list below with one "approve" on 2026-11-20.
That approval covers only what is listed; anything else goes back to the user first. Finish each
stage fully (tools, tests, one real job, pictures next to real references), report briefly, commit
per stage by file name (never `git add -A`), push or release only when asked. Another session may
be editing car files, `director.py` and `pipeline.py` at the same time: stage only this plan's hunks.

## The goal

The user's words: "create a characters path from scratch to achieve high quality real characters
like persons old young baby girl woman cool guy nerd cartoon real in a specific direction like
dragon ball style or attack on titan style ... the characters should be animated with a small built
in house physics engine ... built on ai to achieve the best models". Constraints from earlier
sessions: free only, AI allowed, game-ready (about 20k triangles), original designs (never copy a
named character; a general drawing style is fine).

## The approach

- **Body**: the MakeHuman base mesh and macro targets (CC0), as packaged in the Anny body model
  (NAVER, Apache-2.0 code, CC0 assets, `assets_cc0/anny_body`). Newborn to 90 years, sex, muscle,
  weight, height, proportions, ancestry, blended exactly as Anny/MakeHuman do. Only the free assets
  are used; Anny's non-commercial SMPL/SMPL-X parts are never installed.
  *Change from the posted plan:* the network ran at about 13 KB/s, so instead of installing PyTorch
  and Anny (hundreds of MB), only the 48 MB Anny wheel was downloaded (SHA-256 checked against
  PyPI) and its body maths re-implemented in numpy inside Blender (`bpy_lib/character_body.py`).
  Fewer downloads than planned, the same body.
- **Skeleton**: the 53-bone game-engine rig of that data (pelvis, spine_01..03, neck_01, head,
  clavicle, upperarm, lowerarm, hand, five three-bone fingers, thigh, calf, foot, ball), joints
  placed from the shaped mesh, MPFB2's painted weights, at most four per vertex.
- **Design**: the `character_designer` agent turns words into a character sheet
  (`tools/character.py`); a program can send the sheet itself (`character` in a `/v1` job), then no
  agent runs.
- **Hair, clothes, faces, styles** (stage 2), **clips** (stage 3), **physics** (stage 4),
  **text-to-motion** (stage 5) as listed below.

## Change list (approved 2026-11-20)

### Stage 1: body and skeleton
1. `CHARACTERS_PLAN.md` (this file).
2. `PLAN.md`: characters may use rigging, animation and local AI models.
3. `modelgen/tools/character.py`: character sheet, validation, catalogue.
4. `modelgen/bpy_lib/character_body.py`: the body and skeleton from the sheet.
5. `modelgen/agents/character_designer.md`, its caps line and a `characters:` section in `config.yaml`.
6. `modelgen/families.py`: person words win outright.
7. `modelgen/pipeline.py`: `_try_character` / `_run_character` / `_report_character`, kind `character`,
   no ready-made catalogue for people.
8. Exports keep rigs: `bpy_lib/rig.py`, `bpy_lib/helpers.py`, `bpy_lib/game.py`, step kinds in
   `tools/blender.py`.
9. `modelgen/web/viewer.js`: clip picker.
10. Source `character` in `modelgen/jobs.py`, `modelgen/studio_state.py`, one label in `map/js/app.js`.
11. `tests/test_characters.py`.
Finished when a baby, girl, woman, old man, cool guy and nerd stand side by side, rigged, next to
real references.

### Stage 2: hair, clothes, faces, styles
12. `bpy_lib/character_parts.py`: hair and garments fitted to the body, weights taken from it.
13. Agents `character_hair.md`, `character_tailor.md`, with caps.
14. `modelgen/character_styles.yaml`: realistic, cartoon, shonen-anime, gritty-anime profiles.
15. `bpy_lib/materials.py`: skin, eyes, cel shading with outlines.
16. `web/viewer.js`: toon shading and outlines.
17. `modelgen/rubric_character.yaml` and the rubric choice in `tools/agent_tools.py`.
18. `bpy_lib/measure.py`, `tools/checks.py`: weights, bone count, clothes through the body.
19. `bpy_lib/game.py`: LODs keep their weights.
20. `agents/brief.md`, `critic.md`, `director.md` for characters.
Finished when the six people are dressed and haired, and one request is shown in all four styles.

### Stage 3: animation clips
21. `assets_cc0/animations/` (free clip libraries).
22. `bpy_lib/retarget.py`: library clips onto the skeleton as named clips.
23. `tools/clips.py`: clip catalogue.
24. API: `clips` field, `clips.json`, `GET /v1/characters` (`jobs.py`, `api_v1.py`, `modelgen_client.py`).
25. `tools/render.py`: a frame strip per clip.
26. `agents/animator.md` chooses clips for characters.
Finished when a character plays at least ten named clips in the viewer and in GLB and FBX.

### Stage 4: in-house physics
27. `modelgen/physics/`: particles, spring chains, XPBD distance/bend, capsule colliders, ragdoll limits.
28. `bpy_lib/physics_bake.py`: hair, cloth and accessory motion baked into every clip.
29. `web/physics.js`: the same engine live in the viewer.
30. Spring settings in the GLB extras.
31. A check across each clip that hair and cloth never pass through the body.
32. `tests/test_physics.py`.
Finished when hair and a coat swing in walk and run, and a ragdoll drop works in the viewer.

### Stage 5: text-to-motion
33. `tools/text_motion.py`: NVIDIA Kimodo locally, its output as a named clip.
34. `characters.text_motion` switch in `config.yaml`, falling back to the clip library.
Finished when "does a spinning kick" makes a new clip, or it is reported that Kimodo cannot run here.

### Across all stages
35. Docs each stage: `API.md`, `README.md`, `CHARACTERS_GUIDE.md`.
36. Downloads, all free; each size reported; stop and ask over 3 GB.
37. Commits per stage by file name, no push; ask before committing the user's own uncommitted files.

Not in this plan: interiors, facial animation and lip sync, copies of named characters, neural
image-to-3D models (21-24 GB of video memory).

### Stage 6: surface quality (approved 2026-11-22, built in another session)
The user's words on the first character: "the clothes has no texture it looks like paint and also no
shoes painted legs", then the face and hair quality. Checked on the hardest case only (the cool guy in
a leather jacket), as agreed.
38. Routing: "skeleton" is a creature again except as a rig's ("a game skeleton"); a person word that
    only owns or describes a thing ("chef's knife", "a soldier helmet") is not a person (`families.py`).
39. The cut of clothes (`character_parts.py`: `drape`, `drape_torso`, `drape_seat`, `drape_limb`), layers
    kept clear of each other (`_clear`), collars, a zip, belt loops.
40. Cloth (`materials.cloth`): grain per kind, folds, hems, stitches, seams, drawn pockets; read from what
    each garment's vertices carry (`mg_rest`, `mg_along`, `mg_fold`, `mg_edge`, `mg_side`).
41. Shoes built round the foot (`character_parts.shoes`): upper, toe box, sole and heel, laces, shaft.
42. Face (`character_body.py`): skin with lips, flush, pores, stubble, lines of age (the body model's CC0
    masks plus positions on the face), a drawn iris, finer lashes; 23 more face sliders offered.
43. Hair: locks over a darker under-layer, a tinted scalp for a soft hairline and cropped sides.
44. The critic reviews every character version (`characters.review`); "Build next version" makes its
    changes (`pipeline.character_changes`).
45. Game files: a character's pictures are 1024 px JPEG at most (`rig.COMPACT_BAKE`); eyes, lashes and
    locks are never thinned (`mg_keep_detail`).

## Progress

- Stage 1: built and tested (46 tests in `tests/test_characters.py`, real Blender jobs included).
- Stage 2: built and tested. Clothes come from the helper-tights and helper-skirt shells; hair grows
  from the scalp (ears found from the ear targets); brows are arched strips laid on the skin; face
  sliders from the local targets; styles in `modelgen/character_styles.yaml` (eye-region scale, cel
  bands as an Emission ramp so Cycles draws them, render-only ink shells; the viewer draws its own
  outline from `mg_outline`). Checks added: clothes cover the skin in the test poses. The user asked
  (2026-11-21) to test only the hardest cases while building and test the rest themselves.
- Stage 3: built and tested. The user downloaded the Quaternius Universal Animation Library
  (Standard, CC0, 43 clips incl. a T-pose) into `assets_cc0\animations\quaternius_ual\` (itch.io's
  pay-what-you-want page; a scripted download was refused by the permission guard). Its skeleton uses
  the same Unreal-style names; `bpy_lib/retarget.py` moves clips in world space, matching rest
  directions only for arms and fingers (the pelvis and spine take the library's turns as they are, or
  spring chains on them turn sideways). `tools/clips.py`: "default" (12), "all" (42), a list or [].
  `clips.json`, `renders/sheet_clips.jpg`, `GET /v1/characters` lists the clips; `CHARACTERS_GUIDE.md`.
  Known: a skirt's chains let a leg show through between them in wide stances.
- Stage 5: Kimodo cannot run here (8B text encoder, ~16 GB); the switch and the closest-clip
  fallback are in.
- Stage 4: built and tested ahead of stage 3 (it needs no download). `modelgen/physics` (Verlet +
  XPBD, spring chains, capsules, cone limits, floor, ragdoll) with `tests/test_physics.py`;
  `bpy_lib/physics_bake.py` adds chains (ponytail 1x4, hair strands 6x3, skirt and coat tails 12x5; a
  skirt under a coat shares the coat's chains), fits colliders, bakes every clip (two passes, the
  second keyed); `web/physics.js` runs the springs live in the viewer and the ragdoll drop. Known: the
  rig_test clip's deep knee lift still opens a long coat at the knee.
- Stage 6: built and tested on the leather-jacket guy. A build is about 35 000 triangles before the
  game file's reduction (was 40 000: the old boots were the whole foot's skin, toes and all). Known:
  folds are drawn, they do not change as the body moves; a flat shoe's edge is ragged where the instep
  comes out of it; brows are still plain strips; long hair's locks stop at the scalp's edge, where the
  swinging shell takes over.

- Stage 6, second pass (approved 2026-11-22, after the critic scored the leather-jacket guy 60.9): an
  undercut is a quiff over short faded sides (`_short_sides`, the look's `quiff`); an open front is a V
  brought to its width (`_close_front`, `open_hem`); a leather jacket has lapels, a belt with a buckle,
  shoulder straps, cuff zips and chest pocket zips (`_biker`); boots have a taller, thicker shaft and
  trousers stop above the ankle over them; brows are a core with hairs brushed over it; stubble shows
  from 0.35; the hair agent may push the two or three sliders that carry a face to 0.8.

- Stage 6, third pass (approved 2026-11-22; the user: "its a man why a man has an eyeliner and a woman's
  lips"): a man has no lashes under the eye and short brown ones above, no darkened lids, lips near his
  skin tone and matt, and a face that starts leaner with thinner lips (`character.MALE_FACE`; a woman's
  lashes and lips are fuller and rosier by the sheet's sex). Brows are denser. Hair locks are thicker
  clumps; an undercut's sides run up under the top and fade into the tinted scalp at their edge. A
  collar stands and folds and lies outside the cloth; a belted hem is drawn in; boots have a rounder
  toe, a shaft that widens into the shoe and a pull tab; trousers lie flat down the front.

- Hairline (approved 2026-11-22; the user marked a bald band between the forehead and the hair): every
  style has the one front hairline (`HAIRLINE`), the under-layer is full right up to it, and a row of
  locks is rooted on it every few millimetres, so hair starts on the line the tinted scalp shows.

## Stage 7: judging, look, motion, routing, wardrobe and animals (approved 2026-11-20 to 2026-11-23)

Built in parallel sessions on their own branches and merged here.

- Judging (Wave 1 A): the critic sees face, hand and pose close-ups (`sheet_character.jpg`) and four
  frames of each clip; the researcher finds photos of real people like the character first
  (Openverse, then Wikimedia; `characters.research`); up to `characters.max_rounds` (3) versions are
  built until one passes, the best kept; new gates for the scalp, planted feet and the idle stance; a
  `/v1` character job may ask for `review: true` (a score and the critic's words, one version only).
- Look (Wave 1 B): ankle boots; hair styles `quiff`, `fade`, `side_part`, `braids`, `wavy`; beards
  and moustaches; brows as hair strokes over a skin shadow; a face, skin and ancestry picked per
  character when left out; garment fields `closure`, `details`, top `length`; a one-piece coat, a
  soft footed onesie, a fitted dress; relaxed hands; a heavy build's belly and a grown woman's figure.
- Motion (Wave 1 C): the legs take the library's rest directions; nine face expressions with teeth
  and tongue in the GLB and FBX; clips in words (QtMesh T2M, `characters.text_motion`); a skirt's or
  coat's chains are one hem, kept out of the legs; leg colliders under trousers; skin through the
  clothes measured as each clip plays.
- Routing (Wave 1 D): role words (knight, wizard, pirate, ninja, king, samurai, superhero) are people;
  a short AI check for unclear words; the brief labels a person `person`.
- After the merge: the moving-cloth gate `clothes_cover_moving` (hands left out); drawn styles render
  flat and their lit band is the colour itself (Blender, viewer and game files agree); drawn skin in
  two tones, no ink round the eyes, one line of upper lashes, the lids grow with the eyes; an idle
  that stands wider than a person at ease is narrowed at the thighs; the arms turn out to clear a
  flared skirt or a coat; boots laced up the shaft; a beard's cheek line curves into the sideburns;
  short hair lies straight; a top's hem stays under a coat's tails; the hair check counts every hair
  piece.
- Wardrobe (Wave 2 E): `species` (human, elf, orc, zombie, alien, robot); tunic, uniform jacket,
  robe; plate or leather armour (cuirass, pauldrons, gauntlets, greaves, helmet); gloves; a swinging
  cape; hats; bags; `pieces` built from scratch by the build team and fixed to a bone (a sword in the
  hand, a robot's plates), each with a triangle share so the game file stays near 20 000.
- Animals (Wave 2 F): a request for an animal takes the closest rigged, animated animal from the
  free Quaternius packs (CC0), recoloured and sized from the words (`animals.pack`); a four-legged
  animal no pack has is designed by the animal designer (with its real `weight_kg`, the trunk
  checked against it) and built on an experimental four-legged skeleton with made-in-code walk and
  idle (`animals.four_legged`, off): leg joints where the leg leaves the body, skin weights by place
  along each chain, smooth tubes and a blended trunk with no shoulder or rump creases.
- After Wave 2: shoes rebuilt in their parts (a shaped last, the opening and collar, sewn-on
  panels, a real sole, threaded laces), seven new kinds and shoe fields `material`, `toe_shape`,
  `sole_colour`, `accent`, `lace_colour`; a boot's shaft grows out of the upper and follows the
  shin's slant; `boots` `length` ankle, calf or knee. The knight: the cape in six uneven folds with
  a wavy hem and a swing limit; calf-shaped greaves down to the ankle, a knee cup with lames;
  gauntlets with plate fingers; plates thinned before they get their thickness; `bare` and
  `kettle` helmets; mail tunics and trousers; built pieces keep their material and size.

Tested: the anime girl in a knee dress, the heavy man in a coat and the leather-jacket guy pass every
gate; an armoured knight built end to end from "an armoured knight in plate armour with a red cape, a
helmet and a sword" passes every gate (19 991 triangles) and scored 62.7, 67.3, 64.5 over three rounds.
After the Wave 2 and knight merges the same request again passes every gate and scored 65.5, 66.4,
68.2 (`projects/armoured-knight-4`): a real longsword with a cross guard, plate gauntlets with
fingers, calf-shaped greaves over the boots, the cape in folds.

Known, judged against real people and real armour:
- The knight (after the merges): the arms and thighs are bare padded cloth (no vambraces,
  rerebraces or cuisses exist as garments, so the critic's asks for them cannot be met); the closed
  helmet is a smooth egg with a wide slot and leaves the back of the neck bare (no gorget); the cape
  hangs from a thin bar across the throat; plate still reads too shiny. The greaves taper less than
  real ones.
- Drawn eyes: better, but a dark rim shows round parts of the eye; flat painted eyes would fit a
  drawn style better than enlarged eyeballs.
- The coat reads as a robe; a quiff's locks are blocky spikes; the cape's folds are shallow; greaves
  are boxy; tassets small.
- A fitted knee dress in Walk: the swinging thigh presses into the cloth (19 dress vertices within the
  leg colliders, the test allows 14); no skin shows in the renders.
