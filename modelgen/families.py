"""Object families: what kind of thing a model is, and what that changes.

The spec names a family (the brief chooses it; `of` guesses from the object's name when it did
not). Each family has its own short rules for the architect, the builders, the materials agent and
the critic, the kit functions (bpy_lib.kits) its builders start from, a triangle limit for a game
asset, and for some the flat views and the studio its renders use. `general` is everything else and
changes nothing.
"""

import re

# The plan / build / materials / review rules and the kit lists below are the agent team's. A sheet path
# (modelgen/paths) builds its family's models from a sheet instead and reads only the triangle limit,
# the views and the studio; its own family_entry is laid over this one. The team's rules stay for
# three cases: a path switched off in config.yaml (paths: {building: false}), "build it from scratch
# by the team", and the custom parts a sheet's designer hands to the builders.
FAMILIES = {
    "container": {
        "what": "a hollow vessel: mug, cup, bowl, bottle, vase, jar, pot, bucket, glass, jug",
        "words": r"mugs?|cups?|bowls?|bottles?|vases?|jars?|pots?|buckets?|jugs?|pitchers?|teapots?|kettles?|"
                 r"goblets?|tumblers?|flasks?|planters?|urns?|cans?",  # a barrel is the prop path's (paths/prop.py)
        "budget": 5000,
        "kit": ["vessel", "handle", "fuse"],
        "plan": (
            "- The vessel is ONE part: wall, inside, rim and foot are one solid on the real object. Plan a single "
            "`body` built with `k.vessel` from its OUTER profile ((radius, z) points, bottom to top) with a wall "
            "thickness; it makes the real hollow, the rounded rim and the foot ring itself. Never plan `interior`, "
            "`lip`, `rim`, `glaze` or `foot_ring` as parts: built apart they show as a lid over the opening and a "
            "collar round the rim.\n"
            "- A handle moulded onto the body (mug, jug, teapot) belongs to the same part: `k.handle`, then "
            "`k.fuse(body, [handle])`, so it meets the wall with a fillet and no joint. Only what really comes off "
            "is its own part: a lid, a cork, a cap, a saucer, a spoon.\n"
            "- The inside and outside colours are material slots of that one part (`inside`, `outside`), not parts. "
            "A glaze that wraps over the lip is `k.vessel`'s `inside_over_rim` (how far below the top edge the two "
            "colours meet on the outside), never a separate part or hand-painted faces.\n"
            "- `k.vessel` is exactly as tall as its profile (rim and foot ring included), so give a profile from "
            "z = 0 to the full height. `k.handle` takes the heights of its two joints and the body's radius there "
            "(top and bottom radius for a tapered body); it swells into the wall by itself.\n"
            "- Real sizes: ceramic walls 3 to 5 mm, glass 1.5 to 3 mm, a mug 80 to 85 mm across and 90 to 100 mm "
            "tall, a handle section about 14 x 10 mm with room for two or three fingers."),
        "build": (
            "- Build the body with `k.vessel` and a handle with `k.handle` + `k.fuse`, with the kit's own "
            "arguments (`inside_over_rim` for a glaze line, `flare` for the handle's joints, `squareness` for its "
            "shape): do not correct its height by hand, repaint its faces or reshape its joints afterwards. Do not "
            "revolve a solid and lay a disc on it. Give the outer profile the object's real curve (a slight taper, a rounded base "
            "corner, a shoulder and neck for a bottle), not a plain cylinder."),
        "materials": (
            "- The body carries the slots `outside` and `inside`: fill each with `m.assign_slot(obj, slot, "
            "material)`. `m.assign` would wipe both and paint the inside like the outside."),
        "review": (
            "- Look into the opening: there must be a real hollow with the inner wall and floor visible, a rim "
            "rounded and flush with the wall, and a handle that flows into the body. A flat disc just below the "
            "rim, a ring wider than the wall, or a notch or knob where the handle joins are faults of the part's "
            "construction: ask for the body to be rebuilt as one vessel, not for numbers to be nudged."),
    },
    "device": {
        "what": "a cased electronic device: phone, tablet, laptop, TV, monitor, console, handheld, camera, speaker, "
                "remote, router, radio, calculator, clock, keyboard, microwave, toaster, printer",
        # headphones, earbuds, controllers, gamepads and watches are not slabs: the device sheet cannot make
        # them, so they are left to the general family and the team
        "words": r"phones?|smartphones?|consoles?|game ?boys?|handhelds?|remotes?|speakers?|radios?|"
                 r"cameras?|monitors?|tvs?|televisions?|laptops?|tablets?|calculators?|clocks?|routers?|"
                 r"keyboards?|chargers?|walkie[- ]talkies?|microwaves?|toasters?|printers?",
        "budget": 6000,
        "kit": ["device_shell", "pocket", "plate", "round_button", "dpad", "slots", "port", "screen", "camera_island",
                "key_grid", "hinge", "speaker_holes"],
        "plan": (
            "- The case is ONE part built with `k.device_shell`, even when the real case is two moulded halves: "
            "the join is its `seam` groove. Never plan a front shell and a back shell as two parts; they never "
            "line up. Every recess is cut into that part by its builder: the screen well, a well under each "
            "button, the battery or cartridge bay (`k.pocket`), speaker slots (`k.slots`), and every connector at "
            "its real size with `k.port` (USB-C is 8.34 x 2.56 mm; never guess a port's size).\n"
            "- Separate parts are only what is separate on the real thing, each sitting in its pocket with a "
            "0.2 to 0.4 mm gap: the screen bezel (`k.plate`) and the display (`k.screen`, with a punch hole when "
            "the front camera looks through it), buttons (`k.round_button`, `k.dpad`), a keyboard or keypad "
            "(`k.key_grid`), a camera island with its lenses (`k.camera_island`), a lid's hinge (`k.hinge`), wheels, "
            "a cartridge. A fine speaker grille is a texture (`k.speaker_holes` on its material), not hundreds of "
            "holes.\n"
            "- Never copy a maker's signature: no logo or lettering, no three-lens square corner island, no camera "
            "bar across the back, no big round island in the middle, no screen notch.\n"
            "- Write every position ONCE, in the plan, as (cx, cz) on the face it sits on with its size, in the "
            "case's `details` and in the part's own entry, so the pocket and the piece that sits in it agree.\n"
            "- Give the back and the sides their details too: screws, a label recess, a battery door, ports, "
            "vents, rubber feet. A blank back reads as unfinished."),
        "build": (
            "- The case: `k.device_shell`, then `k.pocket` and `k.slots` for every recess in your plan entry, at "
            "exactly the plan's positions. A piece that sits in a pocket: `k.plate`, `k.round_button` or "
            "`k.dpad`, built about the anchor in the plan."),
        "materials": (
            "- A screen that is on takes `m.screen`; a lens or dark cover takes `m.window_glass`; moulded cases "
            "take `m.plastic` with a roughness of 0.4 to 0.6. Kit pieces carry slots: fill them with "
            "`m.assign_slot`."),
        "review": (
            "- Check the case is one piece with no step where halves meet, that every button sits in a well, and "
            "that the back and sides have their details. The screen must read as a screen (lit or a dark glass "
            "with a bezel), never a blank black slab."),
    },
    "furniture": {
        "what": "furniture: chair, table, desk, shelf, cabinet, bed, sofa, stool, wardrobe",
        "words": r"chairs?|tables?|desks?|shel(f|ves)|bookcases?|cabinets?|cupboards?|beds?|sofas?|couch(es)?|"
                 r"stools?|wardrobes?|dressers?|drawers?|armchairs?|nightstands?|sideboards?|thrones?|cribs?",
        "budget": 8000,
        "kit": [],
        "plan": (
            "- Parts are the real pieces of joinery: top, legs, aprons, stretchers, seat, back slats, doors, "
            "drawer fronts, pulls. Give each its real section: legs 35 to 60 mm, tops and shelves 18 to 40 mm, "
            "aprons 70 to 100 mm deep, set 10 to 20 mm in from the legs' faces.\n"
            "- Standard heights: seat 0.45 m, dining table 0.74 m, desk 0.73 m, coffee table 0.42 m, worktop 0.9 m.\n"
            "- Every board edge gets a 2 to 3 mm roundover, tops a slight overhang, legs a taper or a turned "
            "profile where the style has one. Upholstery is a soft subdivided form, never a sharp box.\n"
            "- Say each wooden part's grain direction (along its length) for the materials agent."),
        "build": "- Round or chamfer every board edge yourself (2 to 3 mm); taper legs; keep joints tight (parts touch).",
        "materials": "- One `m.wood` per grain direction (`grain_axis` along each part's length), grain_scale 8 to 14.",
        "review": "- Judge the thicknesses against real furniture: legs or tops that are too fat read as a toy.",
    },
    "building": {
        "what": "a building: house, tower, shop, church, barn, castle, garage, apartment block",
        "words": r"houses?|buildings?|towers?|skyscrapers?|shops?|stores?|church(es)?|mosques?|temples?|barns?|"
                 r"castles?|garages?|sheds?|cabins?|cottages?|villas?|apartments?|offices?|hotels?|schools?|"
                 r"stations?|lighthouses?|windmills?|warehouses?|factor(y|ies)|huts?|pagodas?|townhouses?",
        "budget": 20000,
        "kit": ["openings", "walls", "windows", "door", "roof", "curtain_tower"],
        "views": ["front_flat", "side", "rear_flat", "left_flat"],
        "plan": (
            "- EVERY wall gets its windows and doors: front, back and both sides. A blank wall is a fault unless "
            "it is a party wall against a neighbour (then say so in `assembly_notes`).\n"
            "- One layout feeds every part: work out the `k.openings(...)` arguments once (width, depth, floors, "
            "floor_height, bays per face, window size, sill height, the door) and write those exact numbers into "
            "the entries of `walls` (built with `k.walls`: the openings sunk as reveals), `windows` (`k.windows`: "
            "frames, glazing bars, sills and dark panes) and `door` (`k.door`), so they agree.\n"
            "- The roof is `k.roof` (gable, hip or flat with a parapet). A glass office or apartment tower is one "
            "`k.curtain_tower` part per tower. Build by hand only what the kit has not got: a gable ornament, "
            "steps, a chimney, gutters, a porch, balconies, a shop sign.\n"
            "- Real sizes: storeys 2.7 to 3.2 m in a house and 3.6 to 4.0 m in an office, sills 0.9 m above the "
            "floor, doors 2.1 m, window reveals 0.10 to 0.15 m deep, a plinth 0.3 to 0.6 m."),
        "build": (
            "- `walls`, `windows` and `door` must call the kit with the SAME openings numbers the plan gives; "
            "never retype positions by hand. Ornaments stand proud of the wall by a real amount (cornice 0.15 m, "
            "sill 0.05 m)."),
        "materials": (
            "- Walls: `m.brick`, `m.concrete` or `m.stone`; roofs: `m.roof_tiles`; window panes: `m.window_glass` "
            "(dark and opaque; `m.glass` shows the empty inside as white). Kit parts carry slots (`wall`, "
            "`reveal`, `frame`, `glass`, `sill`, `door`, `roof`...): fill them with `m.assign_slot`."),
        "review": (
            "- Walk round it: the flat views sheet shows all four sides. Every side must have its openings; glass "
            "must be dark, set back in a reveal; brick must read as brick at turntable distance (not pink)."),
    },
    "scene": {
        "what": "several objects on a ground: park, playground, street corner, plaza, garden, courtyard, diorama",
        "words": r"parks?|playgrounds?|streets?|plazas?|squares?|gardens?|courtyards?|dioramas?|scenes?|villages?|"
                 r"camp(site|ground)s?|farms?|markets?|landscapes?|islands?|harbou?rs?|yards?|crossroads?|campus(es)?",
        "budget": 60000,
        "kit": ["tree", "bench", "fence", "lamp_post"],
        "plan": (
            "- A scene is judged by its props, so each prop is built at its real size with the detail it would "
            "have as a model of its own. Plan at most about 18 parts: the ground surfaces (one slab part each), "
            "then the props.\n"
            "- Use the kit for common props: `k.tree` (give different `seed`s and heights so no two trees match), "
            "`k.bench`, `k.fence` along a list of points, `k.lamp_post`. Real sizes: a tree 4 to 8 m with a crown "
            "3 to 5 m across, a bench 1.5 m long and 0.45 m to the seat, a fence 1.0 to 1.2 m, a lamp post 4 m.\n"
            "- A ready-made model from the free catalogue can be a part: when `search_assets` finds a fitting one, "
            "name its id in the entry's `asset` (it comes with its own textures and needs no builder).\n"
            "- Place repeated props with varied rotation and uneven spacing in `instances`; never in a grid unless "
            "the real place has one. Everything stands on the ground it is placed on (give the ground's top Z)."),
        "build": "- Build your prop at real scale with real detail: it will be seen close up as well as from afar.",
        "materials": (
            "- Grounds: `m.grass`, `m.concrete`, `m.rubber`, `m.stone`; crowns `m.foliage`. Kit props carry slots "
            "(`trunk`, `leaves`, `wood`, `metal`, `post`, `rail`, `lamp`): fill them with `m.assign_slot`. A part "
            "that is a ready-made model keeps its own textures; leave it alone."),
        "review": (
            "- Judge the props from the close-ups, not only the wide views: lollipop trees, slab benches and "
            "ribbon-thin slides are faults. Check scale between props (a bench against a tree against a fence)."),
    },
    "vehicle": {
        "what": "a wheeled vehicle that is not a car: bus, truck, train, locomotive, tram, tractor, trailer, "
                "motorbike, bicycle, forklift",
        "words": r"bus(es)?|trucks?|lorr(y|ies)|trains?|locomotives?|trams?|tractors?|trailers?|motorbikes?|"
                 r"motorcycles?|scooters?|bicycles?|bikes?|forklifts?|karts?|carts?|wagons?|carriages?|"
                 r"ambulances?|fire ?(trucks?|engines?)|bulldozers?|excavators?|tanks?|rovers?|pickups?",
        "budget": 25000,
        "kit": ["vehicle_body", "hood", "wheel", "wheel_arches", "axle_positions", "pocket"],
        "views": ["side", "front_flat", "rear_flat", "top_flat"],
        "plan": (
            "- Set the side-view proportions first and write them into `assembly_notes`: overall length, wheelbase "
            "(each axle's Y), front and rear overhang, floor height, roof height, wheel radius. Real numbers: a "
            "city bus 12 x 2.55 x 3.1 m with 0.5 m wheels and a 6 m wheelbase; a school bus wheel 0.5 m; a truck "
            "wheel 0.52 m; a tractor rear wheel 0.8 m.\n"
            "- The body is ONE part built with `k.vehicle_body`: its side windows, windshield, rear window, doors "
            "and every lamp are openings sunk into that one solid, each with its own material slot (`glass`, "
            "`door`, `lamp_red`, `lamp_amber`, `lamp_clear`). NEVER plan windows, a windshield, doors, tail lamps, "
            "warning lamps or headlights as separate parts laid on the body: a plate on a solid body shows the "
            "body's colour through and around it, and each one costs a builder and hundreds of triangles. Give "
            "the body's entry the exact numbers: the window rows (count, first and last Y, bottom and top Z), the "
            "windshield and rear window heights, each door (side, position, width, heights) and each lamp (face, "
            "position, height, size, colour).\n"
            "- An engine hood (a conventional bus's or truck's nose) is `k.hood`: it narrows and slopes down to "
            "the grille, carries the grille, the headlights and the front fenders, and sits against the body's "
            "front. Never make it a box or a second `k.vehicle_body`: a box of the same length looks longer and "
            "heavier than the real nose. Its length is the distance from the body's front to the grille as "
            "MEASURED on a side view of the real vehicle or published; when the spec has only a guess for it, "
            "look at the reference photos and keep it short rather than long (on a full-size conventional bus "
            "the hood is plainly shorter than the gap between the axles is long, and its top stays below the "
            "windshield's bottom edge). Say in `assembly_notes` where the length came from. In its entry give the hood's top and its "
            "underside as heights above the ground in `details` (its underside is level with the body's floor, "
            "so the wheels and the road show under it), and in `dimensions` its own height, top minus underside. "
            "A cargo box or a "
            "trailer is a second `k.vehicle_body` without glass. The wheel arches are cut into the hood and the "
            "body with `k.wheel_arches` (8 to 10 percent bigger than the wheel). Wheels are `k.wheel` (one "
            "entry per wheel size, `count` and `instances` for the copies; `dual=True` for twin rear wheels).\n"
            "- Separate parts are only what stands off the body: bumpers, grille, mirrors, a stop arm, steps, a "
            "sign board, an exhaust, a chassis rail. Keep them few (a bus is about 10 to 12 parts in all) and "
            "plain: a mirror is 100 to 200 triangles, lettering is a flat board in another colour, never "
            "modelled letter by letter."),
        "build": (
            "- The body: `k.vehicle_body` with the plan's window rows, windshield, rear window, doors and lamps, "
            "then `k.wheel_arches`; a further recess is `k.pocket` with a slot name. The hood: `k.hood` with its "
            "grille, headlights and fenders, never a box. Do not build glass, doors or "
            "lamps as pieces of their own. Wheels: `k.wheel` with the plan's radius and width (give it `hub_reach` "
            "so its axle stub reaches into the body and the wheel is not left floating)."),
        "materials": (
            "- The body carries slots: `body` (the paint: `m.car_paint` with `flake=0` and `metallic=0`), `glass` "
            "(`m.window_glass`), `door` (the paint, or a shade darker so the door reads), `lamp_red`, `lamp_amber` "
            "and `lamp_clear` (`m.lamp` in red, amber and near-white). Fill every one with `m.assign_slot`; "
            "`m.assign` on the body would paint over its glass and lamps. Tyres are the wheel's `tyre` slot "
            "(`m.rubber`), rims its `rim` slot."),
        "review": (
            "- Use the flat side view to judge wheelbase, overhangs and wheel size against the real vehicle before "
            "anything else. Look hard at the hood or nose: compare its share of the length, and its height "
            "against the windshield, with the side-view photo; a hood that is too long or too tall is the first "
            "change, with the length you see in the photo. Then the glass: every window, the windshield and the doors' panes must read as dark "
            "glass sunk into the body, and red, amber and clear lamps must each be their own colour. Glass or "
            "lamps that show the body's colour mean they were built as plates: ask for the body to be rebuilt "
            "with them as openings (target `plan` when they are separate parts)."),
    },
    "person": {
        "what": "a person as a rigged, animated game character: any age from a baby to an old person, any sex and "
                "build, realistic or in a drawn style (cartoon, anime)",
        "words": r"persons?|people|humans?|man|men|woman|women|boys?|girls?|bab(y|ies)|infants?|toddlers?|kids?|"
                 r"child|children|teens?|teenagers?|guys?|gals?|lad(y|ies)|gentlem[ae]n|grand(ma|pa|mother|father)s?|"
                 r"nerds?|geeks?|athletes?|students?|soldiers?|doctors?|nurses?|teachers?|farmers?|workers?|"
                 r"businessm[ae]n|businesswom[ae]n|police(m[ae]n|wom[ae]n)?|firefighters?|chefs?|grannies|granny|"
                 r"elders?|elderly|adults?|humanoids?|"
                 # roles: a knight or a pirate is a person in a costume, built on the same body
                 r"knights?|wizards?|witch(es)?|pirates?|ninjas?|samurais?|kings?|queens?|princes?|princess(es)?|"
                 r"super ?hero(es)?|super ?heroines?|vikings?|cowboys?|cowgirls?|sailors?|pilots?|detectives?|monks?|"
                 r"warriors?|archers?|hunters?|mages?|sorcerers?|sorceress(es)?|priests?|nuns?|barbarians?|"
                 r"gladiators?|assassins?|thie(f|ves)|rogues?|bandits?|mercenar(y|ies)|paladins?|druids?|"
                 r"peasants?|villagers?|merchants?|blacksmiths?|astronauts?|scientists?|mechanics?|dancers?|"
                 r"singers?|musicians?|boxers?|wrestlers?|cheerleaders?|waiters?|waitress(es)?|bakers?|butchers?|"
                 r"butlers?|maids?|cops?|sheriffs?|spy|spies|explorers?|adventurers?|tourists?|hikers?|gamers?|"
                 r"hackers?|gardeners?|fisherm[ae]n|lumberjacks?|miners?|carpenters?|plumbers?|painters?|artists?|"
                 r"clowns?|magicians?|jesters?|ballerinas?|brides?|grooms?|sheikhs?|sultans?|pharaohs?|emperors?|"
                 r"empress(es)?|bedouins?|drivers?|bodyguards?|"
                 r"mothers?|fathers?|moms?|mums?|dads?|brothers?|sisters?|sons?|daughters?|husbands?|wi(fe|ves)|"
                 r"uncles?|aunts?|"
                 # species on the same body (tools.character.SPECIES)
                 # ("elf ears", "an alien spaceship" are things)
                 r"el(f|ves)(?! ears?)|orcs?|zombies?|goblins?|hobgoblins?|werewol(f|ves)|wolf ?m[ae]n|lycans?|trolls?|ogres?|ogress(es)?|(?<!garden )gnomes?|"
                 r"dwar(f|ves|fs)(?! (planets?|stars?|galax(y|ies)|trees?|conifers?|pines?|shrubs?|plants?|"
                 r"hamsters?|rabbits?|bunn(y|ies)|goats?|fruit|varieties|variety|walls?))|"
                 r"vampires?(?! (bats?|squids?|fangs?|teeth))|mumm(y|ies)|"
                 r"skeletons?(?![ -](keys?|crews?|staff|rigs?|rigged|for|of))|"
                 r"aliens?(?! (space ?ships?|ships?|crafts?|ufos?|planets?|worlds?|eggs?|plants?|pods?|artifacts?))|"
                 r"humanoid robots?|androids?",
        "budget": 20000,
        "kit": [],
    },
    "character": {
        "what": "a stylised figure: toy figure, mascot, statue, robot, animal, creature",
        # creatures, monsters, dragons and robots are the creature path's own family (modelgen/paths/creature.py)
        "words": r"characters?|figures?|figurines?|mascots?|statues?|dolls?|animals?|"
                 r"dogs?|cats?|horses?|birds?|dinosaurs?|bears?|rabbits?|fish(es)?|aliens?|zombies?|"
                 r"hero(es)?",
        "budget": 15000,
        "kit": [],
        "plan": (
            "- Stylised only: build the body as a few soft, overlapping forms (subdivided boxes and lofts) that "
            "sink into each other at the joints, one side mirrored to the other. Head, torso and pelvis are "
            "separate soft forms; limbs taper; hands and feet are simple mitten and boot shapes.\n"
            "- Faces are simple: eyes as inset discs or painted slots of the head, a brow, a small mouth. Hair is "
            "one solid mass with a few large clumps. Clothes are the body's own surface in another colour, with a "
            "raised hem or belt where they end, not a second shell."),
        "build": "- Keep forms soft (subdivision), sink each form 10 to 20 percent into its neighbour so no gap shows.",
        "materials": "- Matte, toy-like colours (`m.matte`, `m.plastic` at roughness 0.5 or more); no skin gloss.",
        "review": "- Judge the silhouette and the pose first; then that no gap or floating piece shows at a joint.",
    },
    # A real animal, made by the animal path (tools.animals): a rigged, animated pack animal or the
    # four-legged skeleton. No words of its own here, so guess() never names it: the animal path
    # finds animals with animal_word() and sets this family on what it makes (its triangle limit).
    "animal": {
        "what": "a real animal rigged and animated for a game: horse, dog, cow, deer, wolf, fish, rhino",
        "words": "",
        "budget": 20000,
        "kit": [],
    },
    "mechanical": {
        "what": "a mechanical part or mechanism shown working: gear, gear train, rack, shaft, bearing, pulley, "
                "piston, crankshaft, camshaft, turbocharger, spring, bolt, valve, gearbox",
        "words": r"gears?|gearing|gear ?trains?|gearbox(es)?|gear ?wheels?|cogs?|cogwheels?|sprockets?|pulleys?|"
                 r"bearings?|shafts?|axles? shafts?|pistons?|crank ?shafts?|crankshafts?|cranks?|cam ?shafts?|"
                 r"camshafts?|cams?|turbos?|turbochargers?|superchargers?|turbines?|impellers?|"
                 r"compressor wheels?|springs?|bolts?|nuts?|washers?|screws?|valves?|differentials?|racks? and pinions?|"
                 r"pinions?|ring gears?|planetary|worm gears?|worm wheels?|flywheels?|clutch(es)?|"
                 r"connecting rods?|con ?rods?|rocker arms?|mechanisms?|transmissions?",
        "budget": 30000,
        "kit": ["spur_gear", "helical_gear", "ring_gear", "rack", "bevel_gear", "shaft", "gear_pair_layout"],
        "views": ["front_flat", "side"],
        "plan": (
            "- Plan from the engineering numbers in the mechanism sheet, never by eye: module, tooth counts, face "
            "widths, bores, centre distances. A part the part tools make (a gear, a rack, a shaft) is already "
            "built from the sheet: keep its entry and its name, and plan only what no tool makes (a housing, a "
            "bracket, a base), sized to the sheet's numbers (a housing clears the gears' tip circles by 2 to 5 mm).\n"
            "- Real proportions: face width 6 to 12 modules, a rim at least 2 modules under the tooth roots, a hub "
            "1.6 to 2 times the bore, keys and keyways to standard sizes."),
        "build": (
            "- Never hand-shape teeth: a gear is `k.spur_gear`, `k.helical_gear`, `k.ring_gear`, `k.rack` or "
            "`k.bevel_gear` with the sheet's numbers in metres, a shaft `k.shaft`; place a meshing pair with "
            "`k.gear_pair_layout`. Build only the part the plan gives you."),
        "materials": (
            "- Gears and shafts carry the slots `tooth_face`, `hub` and `bore` (a shaft `shaft`): fill each with "
            "`m.assign_slot`. Machined steel is `m.brushed_metal` (roughness 0.3 to 0.45), brass a warm "
            "`m.brushed_metal`, a cast housing `m.painted` or `m.matte`. No rust or grime unless asked."),
        "review": (
            "- Judge tooth shape and meshing first: involute flanks, the tooth count and depth of the sheet, teeth "
            "sitting in each other's gaps all through the motion strip, never cutting into or floating off their "
            "mate (the mesh check measures this). Then speeds and directions, then proportions, then the look."),
    },
    "general": {
        "what": "anything else", "words": "", "budget": 12000, "kit": [],
        "plan": (
            "- Plan each part as ONE of the moves that build reliably, and name the move in its entry:\n"
            "  turn a profile (anything round about an axis: a knob, a lamp base, a bell, a wheel): `forms.lathe` "
            "with its (radius, z) profile;\n"
            "  extrude an outline (anything flat with one thickness: a bracket, a key, a plate, a sign): `h.extrude` "
            "of the closed outline;\n"
            "  sweep along a path (tubes, rails, handles, cables, frames): `forms.tube` along its points;\n"
            "  loft through sections (a body whose section changes: a handle, a hull, a shoe, a horn): "
            "`forms.loft_stations`, every section with the same point count;\n"
            "  repeat in a row or a ring (slats, spokes, teeth, bolts): build one, then `h.array` or "
            "`h.radial_array`, or `forms.copies`;\n"
            "  inset a panel (a door in a case, a screen, a label recess): `k.pocket` into the solid, then the "
            "panel as its own thin part in the pocket.\n"
            "- A part that needs two moves is two parts that touch. Do not plan free sculpting, and do not plan a "
            "boolean where one of the moves above gives the shape.\n"
            "- Give every part its real size from the real object, and say which parts touch which."),
        "build": (
            "- Build with the move your plan entry names (from bpy_lib import forms; kits as k): `forms.lathe`, "
            "`h.extrude`, `forms.tube`, `forms.loft_stations`, `h.array` / `h.radial_array` / `forms.copies`, "
            "`k.pocket`. Each gives a closed solid that cannot tear; keep booleans for real holes only."),
    },
}

_OWN = {name: dict(f) for name, f in FAMILIES.items()}  # the entries before any path added to them


def _merge(path):
    """A sheet path's family entry (modelgen/paths) on top of the family's own: its words are added
    to the family's, everything else it gives replaces the family's value."""
    entry = dict(path.family_entry or {})
    old = FAMILIES.get(path.family) or {"what": path.noun, "words": "", "budget": 12000, "kit": []}
    words = "|".join(w for w in (old.get("words"), entry.pop("words", "")) if w)
    FAMILIES[path.family] = {**old, **entry, "words": words, "path": path.name}


def _paths():
    """The sheet paths' families, read once while this module is imported."""
    try:
        from . import paths
        found = paths.all_paths()
    except Exception as exc:  # a broken path module must not stop ModelGen: it is left out, and said so
        import sys
        print(f"modelgen.families: the sheet paths could not be read ({type(exc).__name__}: {exc})", file=sys.stderr)
        return
    for path in found:
        _merge(path)


_paths()

# A scene names other families' things ("a park with benches"), so it is asked first; a vehicle
# before a building ("a bus station" is a building, but "a school bus" is a bus: the last word wins below).
_BASE_ORDER = ["scene", "vehicle", "building", "device", "furniture", "container", "character", "mechanical"]


def _compile():
    """The names, the words each family is guessed by, and the order they are asked in; again after
    a path is added or taken away at run time (paths.register)."""
    global NAMES, _GUESS, _ORDER
    NAMES = list(FAMILIES)
    _GUESS = [(name, re.compile(rf"\b({f['words']})\b", re.IGNORECASE)) for name, f in FAMILIES.items() if f["words"]]
    _ORDER = _BASE_ORDER + [n for n, _ in _GUESS if n not in _BASE_ORDER and n != "person"]


_compile()

# What may follow a scene word when it names the place itself: "a park with a church", "a farm, at
# dusk", "a playground for kids". Any other word after it makes it describe a thing ("a farm
# tractor", "a garden shed", "a park bench"), and the thing's own words decide.
_SCENE_LINK = re.compile(r"^\s*($|[,.;:!?()\-–—]|(with|and|next to|near|beside|by|full of|for|in|on|at|of|where|"
                         r"that|which|around|along|surrounded by|under|behind)\b)", re.IGNORECASE)


def scene_word(text):
    """Whether the text asks for a scene: a scene word that names the place itself, at the end of
    the object or followed by a link word ("a car park", "a park with people"), not one that only
    describes a thing ("a farm tractor", "a street lamp")."""
    text = str(text or "")
    return any(_SCENE_LINK.match(text[m.end():]) for m in dict(_GUESS)["scene"].finditer(text))


def add_path(path):
    """Give a path registered at run time its family (paths.register)."""
    _merge(path)
    _compile()


def remove_path(path):
    """Put a family back as it was before a path registered at run time added to it."""
    if path.family in _OWN:
        FAMILIES[path.family] = dict(_OWN[path.family])
    else:
        FAMILIES.pop(path.family, None)
    from . import paths
    for other in paths.all_paths():  # paths still registered keep what they gave
        if other.family == path.family:
            _merge(other)
    _compile()
# A part named by its own word is the part, not the machine it comes from: "a truck gearbox", "car engine
# piston" and "bicycle sprocket" are mechanical parts, whichever word comes last.
_MECHANICAL_FIRST = re.compile(r"\b(gears?|gearbox(es)?|cogs?|cogwheels?|sprockets?|pistons?|crank ?shafts?|"
                               r"crankshafts?|cam ?shafts?|camshafts?|turbochargers?|superchargers?|turbos?|"
                               r"differentials?|connecting rods?|flywheels?|pinions?|impellers?|"
                               r"compressor wheels?|bearings?|transmissions?|pulleys?|belt drives?|roller chains?|"
                               r"chain drives?|worm (gears?|drives?|wheels?)|planetary|epicyclic|cam followers?|"
                               r"cams? and followers?|poppet valves?|valve springs?|coil springs?|compression springs?|"
                               r"extension springs?|hex bolts?|bolts? and nuts?|nuts? and bolts?)\b", re.IGNORECASE)


# A person is built by the character path (a rigged body, tools.character); a robot, an animal, a
# creature, a statue or a toy is not a person even when a person word comes with it ("robot man").
_PERSON = re.compile(rf"\b({FAMILIES['person']['words']})\b", re.IGNORECASE)
_STYLED_CHARACTER = re.compile(r"\b(anime|manga|cartoon|toon|chibi|shonen|shounen|realistic|stylized|stylised|"
                               r"dragon ?ball|attack on titan|game)\b.*\bcharacters?\b|\bcharacters?\b.*\b(anime|manga|"
                               r"cartoon|toon|chibi|shonen|shounen|realistic|stylized|stylised|dragon ?ball|"
                               r"attack on titan)\b", re.IGNORECASE)
# Humanoid creatures that are not a species of the character path (an elf, an orc, a zombie, a goblin,
# a dwarf, a gnome, a troll, an ogre, a vampire, an alien and a humanoid robot are:
# a mummy, a skeleton and a werewolf are: tools.character.SPECIES). A minotaur or a demon is the creature path's.
_HUMANOID_CREATURE = (r"demons?|angels?|fair(y|ies)|mermaids?|merm[ae]n|centaurs?|"
                      r"minotaurs?|golems?|yetis?|cyclops(es)?|imps?|lizard ?m[ae]n|lizardfolk|gargoyles?")
_NOT_A_PERSON = re.compile(r"\b((?<!humanoid )robots?|cyborgs?|mechs?|monsters?|creatures?|"
                           r"dragons?(?! ?ball)|dinosaurs?|animals?|dogs?|cats?|horses?|birds?|bears?|rabbits?|"
                           r"fish(es)?|statues?|figurines?|toys?|dolls?|mascots?|ghosts?|snowm[ae]n|"
                           r"scarecrows?|mannequins?|action figures?|plush(ies|ie|y)?|lego|bees?|ants?|spiders?|"
                           r"wol(f|ves)|lions?|tigers?|monkeys?|apes?|pigs?|cows?|sheep|goats?|chickens?|ducks?|"
                           r"frogs?|snakes?|sharks?|whales?|elephants?|"
                           # a chess piece or a bed size, not a person
                           r"chess (kings?|queens?|knights?|pieces?)|(kings?|queens?|knights?) (chess )?pieces?|"
                           r"(king|queen)[ -]sized?|"
                           rf"{_HUMANOID_CREATURE})\b", re.IGNORECASE)
# "a game skeleton", "a skeleton rig", "rigged with a skeleton" mean the bones a character is animated
# by, not a skeleton monster: these phrases are taken out before the not-a-person words are looked for.
_RIG_SKELETON = re.compile(r"\b(game|animation|humanoid|standard|unreal|unity|godot|mixamo|bone|rig(ged)?( with)?"
                           r"( an?| the)?)[ -]skeletons?\b|\bskeletons?[ -](rigs?|rigged|for (a |the )?(game|animation|"
                           r"unity|unreal|godot)\w*)", re.IGNORECASE)
# A person word that only owns or describes a thing is not a person: "chef's knife", "a woman's
# handbag", "a soldier helmet", "boy's bicycle". A possessive always is one; a bare person word is one
# when a thing's word follows it directly (another family's word, or something worn or carried).
_THING_WORDS = "|".join(f["words"] for name, f in FAMILIES.items()
                        if f["words"] and name not in ("person", "character", "scene"))
_THING_AFTER = (rf"{_THING_WORDS}|helmets?|hats?|caps?|uniforms?|costumes?|outfits?|boots?|shoes?|jackets?|coats?|"
                r"dress(es)?|shirts?|gloves?|masks?|armou?rs?|swords?|shields?|kni(fe|ves)|bags?|handbags?|"
                r"backpacks?|badges?|tools?|kits?|bicycles?|bikes?|watch(es)?|glasses|rings?|wigs?|cribs?|strollers?|"
                r"capes?|cloaks?|robes?|crowns?|tiaras?|belts?|staffs?|staves|wands?|brooms?|cauldrons?|stars?|"
                r"shurikens?|katanas?|flags?|cards?|chests?|thrones?|ships?|boats?|longships?|longboats?")
# "a crown for a queen", "a sword for the knight": the person is only who the thing is for.
_PERSON_OWNS = re.compile(rf"\b({FAMILIES['person']['words']})(['’]s|s['’])(?=\s)|"
                          rf"\b({FAMILIES['person']['words']})(?=\s+({_THING_AFTER})\b)|"
                          rf"(?<=\w)\s+for\s+(an?|the|my|his|her|their)\s+({FAMILIES['person']['words']})\b",
                          re.IGNORECASE)


def person_word(text):
    """Whether the text asks for a person (a man, a baby, a nerd, an anime character...) and not a
    robot, an animal, a creature, a statue or a toy, nor a thing a person owns or wears ("chef's
    knife"). A skeleton is a creature, except as the bones of a rig ("a game skeleton")."""
    text = str(text or "")
    if _NOT_A_PERSON.search(_RIG_SKELETON.sub(" ", text)):
        return False
    # the bones of a rig ("a game skeleton") are not the skeleton species
    return bool(_PERSON.search(_PERSON_OWNS.sub(" ", _RIG_SKELETON.sub(" ", text))) or _STYLED_CHARACTER.search(text))


# Words that may or may not be a person ("a figure for my game", "a hero"): the AI check decides.
_AMBIGUOUS = re.compile(r"\b(characters?|figures?|hero(es)?|heroines?)\b", re.IGNORECASE)


def person_unclear(text):
    """Whether the words cannot tell if the text asks for a person: no person word, no word that rules
    one out, and no family but `general`, or only a word like "figure" or "character". A short AI
    check then decides (pipeline._sort_request)."""
    text = str(text or "")
    if not text.strip() or person_word(text) or _NOT_A_PERSON.search(_RIG_SKELETON.sub(" ", text)):
        return False
    family = guess(text)
    if family == "general":
        return True
    if family != "character":
        return False
    return not dict(_GUESS)["character"].search(_AMBIGUOUS.sub(" ", text))


# Real animals (the animal path, tools.animals). Four-legged ones the experimental four-legged
# skeleton can be built for when no pack has them (bpy_lib.quadruped); the rest are other animals.
_FOUR_LEGGED = (r"horses?|ponies|pony|foals?|stallions?|mares?|donkeys?|mules?|zebras?|cows?|cattle|calf|calves|"
                r"bulls?|ox|oxen|bison|buffalo(es)?|yaks?|deers?|stags?|fawns?|elks?|moose|reindeers?|caribous?|"
                r"antelopes?|gazelles?|impalas?|gnus?|wildebeests?|alpacas?|llamas?|camels?|dromedar(y|ies)|"
                r"goats?|sheep|lambs?|rams?|pigs?|piglets?|hogs?|boars?|warthogs?|dogs?|pupp(y|ies)|hounds?|"
                r"huskies|husky|pugs?|wol(f|ves)|fox(es)?|coyotes?|jackals?|hyenas?|cats?|kittens?|kitty|lions?|"
                r"lioness(es)?|tigers?|leopards?|cheetahs?|jaguars?|panthers?|lynx(es)?|cougars?|pumas?|bears?|"
                r"pandas?|raccoons?|badgers?|otters?|rats?|hamsters?|guinea pigs?|rabbits?|hares?|"
                r"rhinos?|rhinoceros(es)?|hippos?|hippopotam(us|i|uses)|elephants?|giraffes?|okapis?|tapirs?|"
                r"anteaters?|armadillos?|aardvarks?|meerkats?|mongooses?|ferrets?|weasels?|skunks?|porcupines?|"
                r"hedgehogs?|beavers?|capybaras?|shiba( inu)?s?|labradors?|retrievers?|collies?|poodles?|"
                r"beagles?|terriers?|bulldogs?|dachshunds?|chihuahuas?|greyhounds?")
_OTHER_ANIMAL = (r"animals?|birds?|eagles?|hawks?|owls?|parrots?|crows?|ravens?|pigeons?|doves?|sparrows?|"
                 r"chickens?|hens?|roosters?|ducks?|geese|goose|swans?|penguins?|flamingos?|ostrich(es)?|"
                 r"fish(es)?|goldfish|sharks?|whales?|dolphins?|porpoises?|rays|manta( rays?)?s?|sting ?rays?|"
                 r"carps?|trouts?|salmons?|tunas?|octopus(es)?|squids?|crabs?|lobsters?|seals?|walrus(es)?|"
                 r"turtles?|tortoises?|frogs?|toads?|snakes?|lizards?|crocodiles?|alligators?|geckos?|iguanas?|"
                 r"monkeys?|apes?|gorillas?|chimpanzees?|chimps?|orangutans?|kangaroos?|koalas?|sloths?|"
                 r"bees?|ants?|spiders?|butterfl(y|ies)|beetles?|dinosaurs?|dinos?|t-? ?rex|tyrannosaur(us|s)?|"
                 r"velociraptors?|raptors?|stegosaur(us|s)?|brontosaur(us|s)?|apatosaur(us|s)?|brachiosaur(us|s)?|"
                 r"diplodocus|parasaurolophus|triceratops")
_ANIMAL_RX = re.compile(rf"\b({_FOUR_LEGGED}|{_OTHER_ANIMAL})\b", re.IGNORECASE)
_FOUR_LEGGED_RX = re.compile(rf"\b({_FOUR_LEGGED})\b", re.IGNORECASE)
# Not a live animal: a likeness of one, or a thing for one ("a horse statue", "a dog bed", "a fish tank").
_NOT_LIVE = re.compile(r"\b(statues?|sculptures?|figurines?|toys?|plush(ies|ie|y)?|stuffed|teddy|robots?|robotic|"
                       r"mechs?|mechanical|cyborgs?|lego|origami|balloons?|logos?|icons?|emblems?|signs?|"
                       r"skeletons?|skulls?|fossils?|bones|costumes?|masks?|mascots?|cookies?|cakes?|"
                       r"(\w+-)?shaped|rocking|carousel|merry-go-round|weather ?vanes?|ornaments?|carvings?|"
                       r"busts?|heads? mounted|trophies|trophy|taxiderm\w*|chess)\b", re.IGNORECASE)
_FOR_ANIMAL = (r"beds?|houses?|kennels?|cages?|tanks?|bowls?|aquariums?|bells?|saddles?|collars?|leash(es)?|"
               r"food|treats?|trees?|carriers?|trailers?|carts?|carriages?|feeders?|stables?|barns?|pens?|coops?|"
               r"hutch(es)?|doors?|flaps?|shoes?|riders?|jockeys?|traps?|nets?|poles?|rods?|hooks?|boxes|crates?|"
               r"stalls?|troughs?|harness(es)?|bridles?|blankets?|statues?|figurines?|toys?|tags?|sleds?|"
               r"whistles?|brush(es)?|combs?|fences?|ranch(es)?|farms?")
_ANIMAL_THING = re.compile(rf"\b({_FOUR_LEGGED}|{_OTHER_ANIMAL})[ -]+({_FOR_ANIMAL})\b|"
                           rf"\b(horse|cow|bull|dog|cat|pig|fish|bird|sea)[ -]?(shoe|drawn|fighter|whip|hide|skin|"
                           rf"leather|pen|house|bowl|tank|food)s?\b", re.IGNORECASE)


def animal_word(text):
    """Whether the text asks for a real animal (a horse, a dog, a rhino, a fish...), not a likeness
    of one ("a horse statue", "a toy dog", "a robot dog"), a thing for one ("a dog bed", "a fish
    tank"), a person ("a horse rider") or a scene ("a farm with cows")."""
    text = str(text or "")
    if not _ANIMAL_RX.search(text) or _NOT_LIVE.search(text) or _ANIMAL_THING.search(text):
        return False
    if person_word(_ANIMAL_RX.sub(" ", text)) or scene_word(text):
        return False
    family = guess(text)
    return family in ("character", "general", "person")


def four_legged(text):
    """Whether the animal asked for walks on four legs (a rhino, a cat, a goat): the experimental
    four-legged skeleton can be built for it when no pack has it."""
    text = str(text or "")
    found = [m for m in _ANIMAL_RX.finditer(text)]
    return bool(found) and bool(_FOUR_LEGGED_RX.fullmatch(found[-1].group(0)))


def mechanical_word(text):
    """Whether the text names a mechanical part outright (a gear, a piston, a turbocharger...): such a
    request is that part, never a car or a ready-made model."""
    return bool(_MECHANICAL_FIRST.search(str(text or "")))


def guess(text):
    """The family an object's name points to, or "general". The family whose word comes last in
    the text wins ("school bus" is a vehicle, "bus station" a building), a scene word that names the
    place itself beats all ("a park with benches"; scene_word), and a word that names a mechanical
    part outright beats every other family ("truck gearbox"). A scene word that only describes a
    thing counts for nothing ("a farm tractor" is a vehicle, "a park bench" is general)."""
    text = str(text or "")
    if mechanical_word(text):
        return "mechanical"
    scene = scene_word(text)
    if person_word(text) and not scene:
        return "person"
    if scene:
        return "scene"
    best, where = "general", -1
    for name in _ORDER:
        if name == "scene":
            continue
        rx = dict(_GUESS)[name]
        hits = [m.start() for m in rx.finditer(text)]
        if not hits:
            continue
        if hits[-1] > where:
            best, where = name, hits[-1]
    return best


def of(spec):
    """The family of a spec: the one it names, else a guess from its object."""
    name = str((spec or {}).get("family") or "").strip().lower()
    return name if name in FAMILIES else guess((spec or {}).get("object"))


def rules(family, role):
    """This family's rules for one role (plan, build, materials, review) as a prompt section, or ""."""
    text = (FAMILIES.get(family) or {}).get(role)
    if not text:
        return ""
    title = {"plan": "planning", "build": "building", "materials": "the materials", "review": "the review"}[role]
    return f"## This is a {family}: rules for {title}\n{text}\n"


def kit(family):
    """The kit functions (bpy_lib.kits) this family's builders start from."""
    return list((FAMILIES.get(family) or {}).get("kit") or [])


def budget(family):
    """The triangle limit of a game asset of this family."""
    return int((FAMILIES.get(family) or FAMILIES["general"])["budget"])


def views(family):
    """The flat views a family's final renders add (a sheet of their own for the critic), or []."""
    return list((FAMILIES.get(family) or {}).get("views") or [])


def studio(family):
    """The studio a family is rendered in: "vehicle" for the car studio, else None."""
    return (FAMILIES.get(family) or {}).get("studio")


def brief_list():
    """The families in one line each, for the brief agent's task."""
    return "\n".join(f"- `{name}`: {f['what']}" for name, f in FAMILIES.items())
