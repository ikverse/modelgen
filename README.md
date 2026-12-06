# ModelGen

A team of Claude agents that turns an object you describe, in English or Egyptian Arabic,
into a 3D model built purely from Blender Python code the agents write, render, critique and
refine. No 3D generation service and no API key: every agent asks Claude through ClaudeIn, the tray
program that uses the Claude login of this PC.

## Install (on any Windows PC)

1. Download `ModelGen-Setup.exe` from the latest release
   (https://github.com/ikverse/modelgen/releases/latest) and run it. Windows may warn that the file
   is not signed: choose **More info**, then **Run anyway**.
2. Keep ClaudeIn running while you use ModelGen (its icon is in the hidden icons by the clock).
   ModelGen reaches Claude only through it.

The setup checks the PC and installs only what is missing:
- ClaudeIn, from its latest release (https://github.com/ikverse/ClaudeIn/releases). Its own setup
  window opens, where you pick its options and sign in to Claude.
- Python 3.14, from python.org.
- ModelGen's packages.
- Blender 5.2, from blender.org (about 400 MB), when the PC has no Blender or one older than 5.2.
  It goes into ModelGen's own folder; a Blender you installed yourself is left alone.
- Motion from words (optional): the QtMesh T2M model and its two packages (about 740 MB, from
  Hugging Face), which make a character's clip from a sentence. If this download fails the setup
  still finishes, and such a clip takes the closest one from the animation library instead.

ModelGen then updates itself: when a newer release is out, the top bar offers it.

## Setup from this source folder (development)

1. Install Blender (`winget install --id BlenderFoundation.Blender -e`). ModelGen finds it under
   `C:\Program Files\Blender Foundation\` by itself; elsewhere, put the path to `blender.exe` on the
   Settings page (or in `config.yaml` under `blender: path:`).
2. Put ClaudeIn's folder next to this one (`..\ClaudeIn`) and keep ClaudeIn running.
3. Double-click `Setup-ModelGen.bat`. It builds ModelGen's own Python environment in `.venv`,
   installs the packages and the ClaudeIn client, installs the 3D viewer library (three.js, needs
   Node.js) and says whether Blender was found.

A source folder never updates itself. To publish a new version for installed copies: raise
`__version__` in `modelgen\__init__.py`, commit, then run `installer\Publish-Release.bat`
(`installer\Build-Installer.bat` only builds `dist\ModelGen-Setup.exe`; it needs Inno Setup 6).

## Use

Start ModelGen from the Start menu (or double-click `ModelGen.vbs`). It runs with no window and the
page opens at http://127.0.0.1:8770/ (it moves to `/map/`). ModelGen closes by itself about 15
seconds after you close its page, once no build or job is running; **Settings → Restart ModelGen**
starts it fresh. `ModelGen.bat` does the same with its window showing, and the server's messages
from a start without a window are in `data\server.log`.

The page is the studio, dark by default (the moon and sun button in the top bar switches to the
light theme). The top bar has Models, Shots, Parts, Activity and Settings, the open model with a
list of recent models to switch to, *Needs you*, search (Ctrl K) and *New model*; the logo goes back
to the open model. It opens on the model you had open last. The bottom bar shows the build that is
running (model, version, step, progress) and every model waiting for you; a click opens it.

The open model's 3D view fills the centre. Left of it, the picture strip holds the selected
version's renders, close-ups and a before / after against the version before it: click one to see
it large, *Back to 3D* to return. Under it are the versions with their score. On the far right is the
chat with Hange, always open as a column (Ctrl \\ hides or shows it). Between the viewer and the
chat sits one panel for **Review**, **Build** or **Export** (the modes in the top bar, Alt 1 to 3).
The chips under the chat's header open or close it, each with a dot when that mode is working,
needs you, is done or stopped, and *Shots* and *About* open the picture grid and the model's
details. Cards in the chat (*Open the review*, a build's progress, *Change the settings*) open the
panel on the right mode; ✕ or Esc closes it, and the viewer takes the room back. The modes follow
the model by themselves and open the panel: Build when a build starts, Review when a version gets
its score, Export when you accept. On a window narrower than 1400 px the panel floats over the
viewer's edge.

The team works as nine characters on the studio floor. Hange (the director) is at the front desk,
Armin writes the spec, Pieck plans the parts, up to four Erens build parts at once, Mikasa assembles,
Reiner does the materials, Jean adds the motion from the Motion booth, Annie renders and reviews, and
Historia keeps the parts library.

- **Chat with Hange**: the column on the right (Ctrl \\ hides or shows it). Describe what you
  want, in English or Egyptian Arabic. Hange asks at most two questions, then starts. The photo
  button (or pasting an image) attaches a reference image the team looks at. "@Annie why is the
  score low?" asks Hange about one team member. The chat shows the open model's messages; *All
  models* shows everything.
- **Questions** show in the chat when someone needs you: a team member blocked by a choice only you
  can make, the spending limit, or "accept this version?" at the end. The Review chip's dot and the
  Inbox show it too. An agent's question waits nine
  minutes, then the agent decides itself.
- **Notifications**: when a version is ready or a question waits while you are in another window,
  Windows shows a notification (the browser asks once). Only while the page is open; switch it off
  in Settings.
- **Review**: Annie's score, criteria and summary; what was asked of the version before and whether
  it came out; the checks and the build tool's limits, folded; and what the next version will
  change: untick one of Annie's changes to skip it, or add your own, then *Send to Hange*. The bar at
  the bottom is the decision: *Accept*, *Build next version*, *Add my comments*. *Build changes from*
  under an older version starts the next one from it.
- **Build**: the steps of the build with their times and *Stop the build*, a note on the live
  preview (the big viewer shows each part as it is built), the studio floor folded (open it small,
  or *Full size* over the workspace; clicking a character opens it full size with what they are
  doing and a chat with them), and every agent's tool calls.
- **Export**: the files made with every build (GLB, FBX, OBJ, STL, the .blend, the game-ready files
  and a GLB with the colours you set in the view), and *Export with options*: a preset for Unity,
  Unreal, Godot, Web, Blender or 3D print (or one you saved), and under it formats, units, up axis,
  pivot, one mesh or separate parts, levels of detail (LOD0 to LOD3), collision (a box or convex
  hulls), motion, materials (plain colours, baked into 512 to 4K pictures, or the procedural .blend),
  a thumbnail, every render and the file names. It shows the files it will make; *Build export* runs
  Blender (baking takes a minute or more). Every export is kept under *Past exports* to download
  again, as a zip, or *Send to folder* (the folder is in Settings).
- **Shots**: every picture of this model, by version, filtered by renders, close-ups or before /
  after. Click one for a large view with *Open this version*, copy, download and *Attach to chat*.
  The **Shots** page in the top bar has every model's pictures, so none are lost when you open
  another model.
- **Brief**: what was asked for, the size and budget, the reference images, what the research found,
  how the model is made, the spec, and what you said it is built for.
- **Compare**: the split button in the viewer's toolbar wipes between the same render of this
  version and the one before: drag across the picture.
- **Motion**: a vehicle on wheels moves by itself. Armin puts a `motion` entry in the spec (the
  speed, the wheels, and smoke or steam for a steam engine), and Jean writes a short looping
  motion after the materials: the wheels turn at the right speed for their size, the body can
  bounce on its springs, and markers say where smoke or steam rises. The viewer plays it (a play
  button appears next to Spin; the ground slides under the vehicle, which stays in place) and
  draws the smoke and steam at the markers. The GLB and FBX downloads carry the wheel motion, so a
  game can play it; OBJ and STL cannot hold motion. Smoke and steam are drawn by the page only.
  Ask Hange for a speed, for something else to move, or for no motion. Annie sees a strip of
  frames across the loop and sends motion changes to Jean.
- **One version per build**: one version is built, Annie reviews it, and the build stops.
  Hange then asks: *Accept* it, *Build next version* (with the verdict's sheet changes), or *Add my comments* (your comments and Annie's open changes go into the next version
  together; yours win where they disagree). Nothing more is built until you choose. A next
  version starts from the best version so far, so a worse result never becomes the starting
  point; *Build changes from* still picks another one.
- **Delete a version**: *Delete* under a version in the strip under the viewer removes it for good (its
  folder and its row) after you confirm; it is hidden while that model is building. If it was the
  accepted version or the next version's starting point, that moves to the best version left.
  What it cost and the activity log stay, and its number is never given to another version.
- **New model**: describe it, add reference images, a size and a budget for that model, and what it
  is built for (Unity, Unreal, Godot, Web, 3D print) and its detail. That last pair only fills the
  Export tab; it does not change how the team builds it.
- **Models**, **Parts library** and **Activity** list every model (filter by name or kind; the
  ones waiting for you and the one building come first), every saved part and everything the team
  did.
- **Settings**: the daily and per-model spending limits, the Blender path, notifications, the
  send-to folder for exports, updates and the theme.

Adding `?demo=1` to the studio address plays a scripted demo run with no engine work and no cost.

Everything is kept: `projects\<model>\v1, v2, ...` hold each version's scripts, previews,
renders, exports, .blend and review; `data\modelgen.db` holds the chat, direct messages, events and
every agent run with its cost; `data\uploads` holds reference images; `data\settings.json` holds
what you changed on the Settings page; `library\` holds part functions, material recipes and part
pictures worth reusing.

## A sample session in Egyptian Arabic

> **أنت:** عايز مج قهوة سيراميك، شكله بسيط ومودرن، لونه أوف وايت.
>
> **الديركتور:** حلو. سؤالين بس: المج ده للرندر ولا هتطبعه 3D؟ وعايزه حجم عادي (حوالي ٣٥٠ مل) ولا كبير؟
>
> **أنت:** للرندر، حجم عادي.
>
> **الديركتور:** تمام، الفريق بدأ. هتلاقي التقدم على الصفحة، وأول نسخة هتظهر في الـ viewer لما تخلص.
>
> *(بعد كام دقيقة)*
>
> **الديركتور:** النسخة v2 خدت ٨٣ من ١٠٠ وعدّت كل الاختبارات. الشكل والإيد طالعين حلوين، والناقد شايف إن
> لمعة الجليز ممكن تبقى أهدى شوية. تقدر تلفّه في الـ viewer، تقبله، أو تقولي تغيّر إيه.
>
> **أنت:** خلي الإيد أتخن شوية والجليز مطفي.
>
> **الديركتور:** ماشي، بعت التعديلات للفريق: إيد أتخن وجليز مطفي. هقولك لما النسخة الجديدة تخلص.

The team works in English internally; the director always answers in the language you used.

## How an object that is not a car is made

1. **A ready-made model, when the catalogue has it.** ModelGen keeps a catalogue of free
   public-domain models (Poly Haven: about 520 realistic, textured props, furniture, plants, rocks
   and tools). When you ask for one ordinary object it has ("a wooden chair", "a barrel"), a small
   agent checks that a candidate really is what you asked for, and the asset is made from it in
   about a minute with no build team: resized to the size you gave, recoloured if you named a
   colour. *Build next version* tries the next candidate; a colour or a size changes the same
   model; "build it from scratch" hands it on. The model's files are downloaded from
   polyhaven.com the first time it is used and kept in `assets_cc0\objects`. Two requests for the
   same thing can give the same model. Turn this off with `objects: generator: agents` in
   `config.yaml`; refresh the catalogue with
   `.venv\Scripts\python.exe -m modelgen.tools.asset_catalog --build`. Any `.glb` pack you put in
   `assets_cc0\objects\<name>\` (a Quaternius or Kenney pack) is added by the same command.
2. **A sheet path, for the kinds it knows.** Seven kinds of object are built whole by tested code
   from a sheet: a small list of choices and real numbers. One designer agent fills the sheet from
   your words (after research, when you name a real place or style), code corrects it against real
   ranges and adds what the kind must have (a mosque its dome and minaret, a playground its soft
   surface and railing), and one Blender run builds the model. Measured checks then judge it, Annie
   scores it from the pictures, and the designer makes her changes for the next version (up to
   `paths: max_rounds`, 2). About three agent runs a model instead of twelve.

   | Path | Makes | Triangle limit |
   |---|---|---|
   | building | houses, townhouses, shops, apartment blocks, office towers, warehouses, barns, churches, mosques, castles, lighthouses, windmills, pagodas, in 14 styles | 20,000 |
   | environment | a scene on its own ground: a park, a playground, a village on a hillside, an island; terrain, water, routes, zones, trees by species, street pieces, real buildings seen from afar, and vehicles, furniture or props from their own paths | 60,000 |
   | vehicle | 29 types that are not cars: buses, trucks, a fire engine, bicycles and motorbikes, diggers and tractors, a tank, steam, diesel and electric locomotives, a tram, a simple boat and aircraft | 25,000 |
   | creature | dragons, wyverns, serpents, monsters, golems, robots, a robot dog, and statues or toys of beasts, with a skeleton where they move; tried before the catalogue | 15,000 |
   | furniture | chairs, armchairs, stools, tables, desks, beds, sofas, shelves, cabinets, wardrobes, kitchen units, in 6 styles | 12,000 |
   | prop | swords, axes, bows, shields, staffs, crates, barrels, chests, oil drums, pallets, signs, traffic cones, hydrants | 5,000 |
   | device | phones, tablets, laptops, TVs, monitors, consoles, cameras, speakers, remotes, handhelds and boxed devices (a router, a radio, a microwave) | 6,000 |
   | container | mugs, cups, glasses, wine glasses, bowls, plates, vases, bottles, jars, jugs, teapots, kettles, cooking pots, buckets, flowerpots | 6,000 |
   | forms | anything else (headphones, a game controller, a watch, a lamp, a tool): the forms designer describes it as tested forms (turned, lofted, boxed, tubed, mirrored) with real sizes, and code builds it | 15,000 |

   A piece the sheet cannot make (a gable ornament, a ship's figurehead) is a *custom part*: the
   designer lists up to four; the forms designer describes each one as forms and code builds it,
   placed on the model. Each path except forms can be switched off in `config.yaml`
   (`paths: {building: false}`); its requests then go to the catalogue and then the forms path.
   `.venv\Scripts\python.exe -m modelgen.tools.kit_samples --path building` builds and renders a
   path's fixed hardest cases with no agent.
   Honest limits: buildings are exteriors only, with dark opaque glass; a scene's buildings are
   plain far versions (flat windows, no chimneys); furniture and props placed in a scene are the
   full models; boats and aircraft are simple hulls; forms cannot yet make cloth that drapes,
   lettering, double-curved shells with openings (a shoe upper) or pieces that bend with a body:
   such a feature is told to you as a gap before anything is built.
3. **Before anything is built**, the acceptance agent writes down what the model must show (8 to 15
   features, the key sizes with where each comes from, the colours), and every version is judged
   against that same list. After the build the sizes and colours are measured and fixed before any
   render; then three independent critics review it and their middle score is taken (see "How a
   version is judged"). Only a car is still built by agents (the car builder).

## How a version is judged

Every kind of model is judged by one critic (`modelgen\agents\critic.md`) and one scoring method
(`modelgen\review_kinds.yaml`, `modelgen\tools\review.py`):

- the **acceptance list** written before the build (`acceptance.json` in the model's folder) is the
  fixed target; each listed feature is matched to what the sheet builds, and a feature nothing
  builds is shown as a gap at once;
- **features, sizes and colours are measured**, not judged: each feature built and readable, built
  but too small or faint to read, or not built; each size inside its real range; each colour on its
  feature;
- three critics, each on their own, mark every feature with the picture they saw it on and judge
  the **silhouette** and the **clean build** against written anchors (a person's face and rig, a
  mechanism's motion too); a "missing" mark on something that was built is refused; the middle of
  the three is taken;
- the **verdict** has three parts: the sheet changes the next version makes, the gaps in the kit, and
  pass or fail (every check, every must-show feature, and the pass mark `loop.pass_score`). Another
  round is built only while the measured result improves.

`.venv\Scripts\python.exe -m modelgen.calibrate --source <projects folder>` reviews the saved
calibration set again and checks the critic holds (the same version twice within two points, a
broken version low, the right order).

## How a person is made

A request for a person ("a cool guy", "an old grandma", "baby girl", "a nerd", and role words such as
a knight, wizard, pirate, ninja, king, samurai or superhero; a short AI check settles unclear words)
goes to the **character path**, not the team. The character designer agent turns your words into a character
sheet (age, sex, height, build, ancestry, skin tone), and the body is built from it exactly in one
Blender run: MakeHuman's free body data (CC0, as packaged by the Anny body model, in
`assets_cc0\anny_body`) covers a newborn to a 90-year-old, at the real height for the age and sex
unless you give one. Every character gets a **53-bone game skeleton** (the usual names: `pelvis`,
`spine_01`, `upperarm_l`, fingers...) and skin weights, kept in the GLB and FBX files and in the game
files (20,000 triangles, lower-detail versions keep the skeleton). The viewer plays its clips; a
clip picker appears when it has more than one. Annie then reviews it as every model is reviewed (its
face and rig are two more judged criteria; `characters.review` in `config.yaml` turns that off), judging it against
photos of real people like it that the researcher finds first, with close-ups of the face, the hands
and the pose and frames of its clips. Up to `characters.max_rounds` (3) versions are built, the
designer making her changes each time, until one passes; "Build next version" makes more, or ask for
your own in words ("make her ten years older"). Elves, orcs, zombies, aliens and humanoid robots are
characters too (a `species` on the same skeleton; a robot is rigid plates built for each bone), and
so are goblins, trolls, ogres, dwarves, gnomes, vampires, mummies, skeletons and werewolves.
A statue or a monster is not a person: the creature path builds those. An animal ("a white horse", "a
wolf") is the closest rigged, animated animal from the free Quaternius packs (CC0), in seconds,
recoloured and sized from the request; a four-legged animal no pack has (a rhino) can be designed
and built on a four-legged skeleton with its own walk and idle (`animals.four_legged`, off by
default: experimental, a smooth one-piece body).

A tailor agent chooses the clothes and a hair agent the hair, stubble, brows and face from the
designer's words; the tools cut every garment from shells that already fit the body and then give it
its cut (a jacket hangs from the shoulders, trouser legs fall straight, cloth spans the hollows of the
body), its cloth (denim, leather, cotton, knit, with folds, hems, seams and stitches), a collar, a zip
and belt loops where it has them. Shoes are built round the foot in their parts: a shaped last, an opening with a collar,
sewn-on panels, a real sole and threaded laces; eleven kinds from sneakers and loafers to work
boots and tall boots, a boot's shaft growing out of the upper. Armour (a cuirass, pauldrons, gauntlets with plate fingers, greaves down to the ankle, a
helmet open, closed, bare or a brimmed kettle hat, in plate or leather; a tunic or trousers of
mail) is rigid plates, each following one bone; capes and robes swing; hats and bags are worn over
it all. What no garment makes (a sword in the hand, an unusual helmet) the build team makes from
scratch and the build fixes to its bone. Hair is locks lying over the scalp, starting on one hairline; skin has lips, pores,
stubble and lines of age; eyes have a drawn iris. All of it is baked into pictures in the game file,
so it looks the same in a game engine as in the renders, and everything moves with the skeleton. Four styles: realistic, cartoon, shonen anime and gritty anime (bigger heads and eyes,
cel shading and an ink outline for the drawn ones; never a copy of a named character). Ponytails,
long hair, skirts and coat tails swing on spring chains run by ModelGen's own small physics engine
(`modelgen\physics`): baked into every clip for game engines, and run live in the viewer, whose clip
picker also has a "ragdoll drop". Every character gets 12 everyday animation clips (idle, walk, jog,
sprint, jumps, a punch, talking, dancing, sitting, crouching) from the free Quaternius Universal
Animation Library, moved onto its own skeleton; ask for "all" 42 or name the ones you want. Faces carry nine expressions as shape keys (blink, smile, angry, four mouth shapes for talking), and
a clip may be asked for in words ("waves hello"; made by a small text-to-motion model when
`characters.text_motion` is on). Every character is measured before it is kept, including skin
showing through the clothes as each clip plays and an idle stance with the feet under the hips.
Honest limits: hair is locks rather than single strands, cloth does not wrinkle
anew as the body moves (its folds are drawn in), and the drawn styles are a general look, not a
studio's art.

Every finished model, however it was made, also gets **game-ready files** in its `game` folder
(they are listed in the Export tab and are in the *All of it* zip): `<name>_game.glb` within the triangle limit of its family, with
the pivot at the centre of its base and real-world scale, `<name>_LOD1.glb` and `_LOD2.glb` at half
and a fifth of the triangles, `<name>_collision.glb` (one box), and `game.json` with the counts.
The triangle limits are in `modelgen\families.py` (5,000 for a container to 60,000 for a scene).
Copies of a part (a scene's trees, a bus's wheels) share one mesh in these files, and it counts once
toward the limit. Patterns such as brick or wood grain are baked into pictures packed in the GLB
(colour, roughness and surface detail), so a game engine shows what the renders show; a pattern that
cannot be baked falls back to the material's plain colour.

## What it is good at, honestly

Code-built geometry is excellent for manufactured, hard-surface objects: furniture, tableware,
tools, machines, buildings, vehicles, props. It is much weaker at realistic organic forms (faces,
animals, plants, draped cloth); for those the director offers a stylised version.

## Settings

The Settings page changes the spending limits and the Blender path. Before any agent run that
could take spending past today's limit or the model's limit, the build waits and Hange asks you
whether to raise the limit and continue or stop. A budget set on the New model screen replaces the
per-model limit for that model.

`config.yaml` holds the defaults and everything else: Blender time limit, render engine, size and
samples, pass score, versions per build (`loop: max_rounds`, 1 so you are asked before each
next version), parallel builders, the default limits, how long a question
waits, the sheet paths' switches (`paths`), and the turn and dollar caps for each agent's runs
(`talk` is for direct messages). Each agent's model and role prompt is in
`modelgen\agents\<name>.md`; change the model there.

## Tests

```
.venv\Scripts\python.exe -m pytest tests
```

The Blender tests (a mug, a chair and a table built from fixed scripts) skip with the install
command when Blender is not installed. Every Claude call in the tests is a fake, so they cost
nothing; `tests\test_studio.py` covers the studio page's data, questions, limits and endpoints.

To try one saved request through the whole pipeline without the page (real agent runs, so it
costs): `.venv\Scripts\python.exe -m modelgen.bench --label try --only mosque --max-usd 5`. The
requests are in `tests\bench\`, one for each sheet path's hardest case.

## Release notes

### 1.4.0

- Seven **sheet paths** build whole kinds of object by code from a sheet a designer agent fills:
  buildings, scenes, vehicles that are not cars, creatures, furniture, props and devices (see "How
  an object that is not a car is made"). `GET /v1/kinds` lists what each sheet takes; a program can
  send a sheet itself (`building`, `scene`, `vehicle`, `creature`, `furniture`, `prop`, `device`).
- **Scenes** place real buildings, and vehicles, furniture and props from their own paths, in
  daylight (a sun and a sky instead of the grey studio).
- **New species** on the people path: goblin, troll, ogre, dwarf, gnome, vampire, mummy, skeleton,
  werewolf.
- **Game files**: copies of a part share one mesh and count once toward the triangle limit; a
  scene's game files are written in about a minute and a half (they did not finish before).
- **Routing**: "a robot dog", "a dragon statue" and "a horse statue" go to the creature path; "a
  barrel" to the prop path after the catalogue; "a table lamp" to the forms path, not built as a table.
- Fixed: a second recess on one side of a vehicle body emptied it; the nuts of a `steel` wheel
  floated on large rims.
