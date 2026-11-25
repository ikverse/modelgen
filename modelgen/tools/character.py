"""Characters (people) built from a character sheet, with no build team.

A character sheet says who the person is: age in years, sex, height, build, ancestry, skin tone,
style, and for later stages their hair, clothes and face. `clean` checks a sheet and fills in what
it leaves out (every filled-in value is listed in `assumed`); `body` turns it into the body model's
sliders (bpy_lib.character_body); `steps` gives the Blender job that builds, rigs, dresses,
animates, measures and exports the character in one run.

Everything here is plain Python: the host checks a sheet without Blender, and the same numbers
reach Blender in the job.
"""

import functools
import hashlib
import json
import math

from .. import config

SEXES = {"female": 1.0, "woman": 1.0, "girl": 1.0, "f": 1.0, "male": 0.0, "man": 0.0, "boy": 0.0, "m": 0.0,
         "neutral": 0.5, "androgynous": 0.5}
# build -> (muscle, weight) sliders, 0..1 with 0.5 average
BUILDS = {"skinny": (0.15, 0.0), "slim": (0.3, 0.15), "average": (0.5, 0.5), "athletic": (0.9, 0.4),
          "muscular": (1.0, 0.65), "stocky": (0.7, 0.8), "chubby": (0.3, 0.85), "heavy": (0.4, 1.0)}
STYLES = ("realistic", "cartoon", "shonen_anime", "gritty_anime")
# what the clothes and hair tools make (bpy_lib.character_parts GARMENTS and HAIR_STYLES; a test keeps
# the two lists the same)
GARMENT_TYPES = ("tshirt", "tank_top", "shirt", "blouse", "sweater", "hoodie", "cardigan", "turtleneck", "jacket",
                 "leather_jacket", "coat", "pants", "jeans", "chinos", "shorts", "leggings", "skirt", "dress", "onesie",
                 "sneakers", "shoes", "flats", "boots",
                 "high_tops", "runners", "oxfords", "loafers", "chelsea_boots", "work_boots", "tall_boots",
                 # Wave 2: a padded tunic (under armour), a uniform's jacket, a robe; armour; gloves; a cape;
                 # hats and helmets; bags
                 "tunic", "uniform_jacket", "robe", "cuirass", "pauldrons", "gauntlets", "greaves", "gloves", "cape",
                 "cap", "beanie", "brimmed_hat", "pointed_hat", "helmet", "backpack", "satchel")
GARMENT_KIND = {**{t: "top" for t in ("tshirt", "tank_top", "shirt", "blouse", "sweater", "hoodie", "cardigan",
                                      "turtleneck", "jacket", "leather_jacket", "coat", "tunic", "uniform_jacket")},
                **{t: "bottom" for t in ("pants", "jeans", "chinos", "shorts", "leggings", "skirt")},
                "dress": "dress", "robe": "dress", "onesie": "onesie",
                **{t: "shoes" for t in ("sneakers", "shoes", "flats", "boots", "high_tops", "runners", "oxfords",
                                        "loafers", "chelsea_boots", "work_boots", "tall_boots")},
                "cuirass": "cuirass", "pauldrons": "pauldrons", "greaves": "greaves", "gauntlets": "hands",
                "gloves": "hands", "cape": "back", **{t: "head" for t in ("cap", "beanie", "brimmed_hat", "pointed_hat",
                                                                           "helmet")},
                "backpack": "bag", "satchel": "bag"}
OUTER = ("cardigan", "jacket", "leather_jacket", "coat", "uniform_jacket")  # tops worn over another top
ARMOUR = ("cuirass", "pauldrons", "gauntlets", "greaves", "helmet")  # rigid: each plate follows one bone
MATERIALS = {"cuirass": ("plate", "leather"), "pauldrons": ("plate", "leather"), "gauntlets": ("plate", "leather"),
             "greaves": ("plate", "leather"), "helmet": ("plate", "leather"), "gloves": ("leather", "cloth")}
MATERIAL_DEFAULT = {"gloves": "leather"}  # armour: plate
# shoes: what the upper is made of, the toe's shape, and colours of their own for the sole, the sewn-on
# panels (toe cap, lace stays, heel counter) and the laces (bpy_lib.character_parts SHOE_CLOTH, TOE_SHAPES)
SHOE_TYPES = ("sneakers", "high_tops", "runners", "shoes", "oxfords", "loafers", "flats", "boots", "work_boots",
              "chelsea_boots", "tall_boots")
SHOE_MATERIALS = ("leather", "suede", "canvas", "patent")
TOE_SHAPES = ("round", "almond", "square", "pointed")
SHOE_COLOURS = ("sole_colour", "accent", "lace_colour")
# cloth that may instead be chainmail (steel rings): only when the sheet says so
CLOTH_MATERIALS = {"tunic": ("wool", "mail"), "pants": ("cotton", "mail")}
# open: an open face with a nose bar; closed: a closed face with an eye slit; bare: an open face, no
# nose bar, the edge above the brows; kettle: a brimmed steel war hat, the face open
HELMET_DETAILS = ("open", "closed", "bare", "kettle")
CAPE_LENGTHS = ("knee", "midi", "long")  # a cape's hem: the knee, mid-calf, the ankle
ROBE_LENGTHS = ("midi", "long")
BOOT_LENGTHS = ("ankle", "calf", "knee")  # where a boot's shaft ends: over the ankle, mid-calf, under the knee
# what a built piece is made of (bpy_lib.character_parts.attach_piece): plate is brushed steel
PIECE_MATERIALS = ("plate", "leather", "cloth", "wood", "plain")
PIECE_ABOUT_MAX = 800
HAIR_STYLES = ("bald", "buzz", "short", "crew", "undercut", "quiff", "fade", "side_part", "medium", "bob", "long",
               "wavy", "ponytail", "bun", "braids", "spiky", "curly", "afro")
BEARDS = ("none", "stubble", "short", "full", "goatee")
MOUSTACHES = ("none", "thin", "full")
SKIRT_LENGTHS = ("mini", "knee", "midi", "long")
INNER_TOPS = ("tshirt", "tank_top", "shirt", "blouse", "sweater", "hoodie", "turtleneck", "tunic")
TOP_LENGTHS = ("tucked", "normal", "long")  # an inner top's hem: inside the trousers, at the hip, lower
CLOSURES = ("open", "half", "closed")       # an outer top's front: open, done up to mid-chest, done up
DETAILS = ("biker", "plain")                # a leather jacket: a biker's (diagonal zip, belt, straps) or plain
CLOSURE_DEFAULT = {"coat": "closed", "uniform_jacket": "closed"}
ACCESSORIES = ("glasses",)
# the face and body sliders the agents are shown (the body model has about 190; these shape a face)
FACE_SLIDERS = ("head-scale-horiz-decr-incr", "head-scale-vert-decr-incr", "head-fat-decr-incr",
                "head-age-decr-incr", "eye-scale-decr-incr", "eye-trans-down-up", "eye-corner1-down-up",
                "eye-epicanthus-in-out", "eyebrows-trans-down-up", "eyebrows-angle-down-up",
                "nose-scale-horiz-decr-incr", "nose-scale-vert-decr-incr", "nose-hump-decr-incr",
                "nose-point-width-decr-incr", "mouth-scale-horiz-decr-incr", "mouth-lowerlip-volume-decr-incr",
                "mouth-upperlip-height-decr-incr", "mouth-angles-down-up", "chin-width-decr-incr",
                "chin-prominent-decr-incr", "chin-height-decr-incr", "cheek-bones-decr-incr",
                "ear-scale-decr-incr", "neck-scale-horiz-decr-incr", "torso-vshape-decr-incr",
                "chin-jaw-drop-decr-incr", "chin-cleft-decr-incr", "chin-bones-decr-incr", "cheek-volume-decr-incr",
                "cheek-inner-decr-incr", "eye-height2-decr-incr", "eye-trans-in-out", "eye-bag-decr-incr",
                "eye-eyefold-down-up", "nose-curve-concave-convex", "nose-nostrils-width-decr-incr",
                "nose-point-down-up", "nose-volume-decr-incr", "nose-greek-decr-incr",
                "mouth-upperlip-volume-decr-incr", "mouth-cupidsbow-decr-incr", "mouth-laugh-lines-in-out",
                "mouth-dimples-in-out", "mouth-trans-down-up", "forehead-scale-vert-decr-incr",
                "forehead-temple-decr-incr", "ear-wing-decr-incr", "neck-double-decr-incr")
# where a grown man's face starts from, in a realistic style (see body())
MALE_FACE = {"mouth-upperlip-volume-decr-incr": -0.45, "mouth-lowerlip-volume-decr-incr": -0.4,
             "cheek-bones-decr-incr": 0.25, "chin-bones-decr-incr": 0.3, "cheek-volume-decr-incr": -0.25,
             "chin-width-decr-incr": 0.2}
MAX_GARMENTS = 12
# typical skin tones (sRGB) by the largest ancestry share, light to deep within each
SKIN = {"african": "#6b4430", "asian": "#d9ae8c", "caucasian": "#e3b9a0", "mixed": "#b9876a"}
# the range of real skin tones (light to deep) for each, one picked per character when none is given
SKIN_RANGE = {"african": ("#a06a48", "#8d5a3b", "#6b4430", "#4f3122", "#3b2419"),
              "asian": ("#ecc9aa", "#e0b593", "#d9ae8c", "#c49572", "#a8774f"),
              "caucasian": ("#f3d3bf", "#ecc4ab", "#e3b9a0", "#d6a587", "#c08b6a"),
              "mixed": ("#d4a582", "#c99a78", "#b9876a", "#a0704f", "#8a5d40")}
# ancestries a character with none given is drawn from: one people or a mix, as people are
ANCESTRY_PICKS = ({"african": 1.0}, {"asian": 1.0}, {"caucasian": 1.0}, {"african": 0.5, "caucasian": 0.5},
                  {"asian": 0.5, "caucasian": 0.5}, {"african": 0.3, "asian": 0.2, "caucasian": 0.5},
                  {"african": 0.7, "caucasian": 0.3}, {"asian": 0.7, "caucasian": 0.3})
EYES = {"african": "#3b2416", "asian": "#3b2416", "caucasian": "#5a6e8a", "mixed": "#4a3322"}
# species: the same body, skeleton and clips, changed by sliders and skin. A creature's also has: over (the
# body's targets carried past the human -1..1), features (bpy_lib.character_body.creature_features: the
# ears drawn to a point) and in skin_look: creature (a hide: darker thin skin, dark nails and lips, a grain
# over the whole body), warts 0..1, wrinkles 0..1, second (a second tone in blotches).
# species: the same body, skeleton and clips, changed by sliders and skin. face: sliders added to the
# body's own (a sheet's face sliders add on top); skin: the colour range one is picked from when the
# sheet gives none (None: the ancestry's real range); skin_look: how character_body._skin_material
# draws it (pores 0 smooth .. 1 deep, mottle 0 .. 1 blotches and veins, gloss 0 .. 1); build: the
# build when the sheet gives none; height_cm: added to the median height when the sheet gives none
SPECIES = {
    "human": {},
    "elf": {"face": {"ear-shape-pointed-triangle": 1.0, "ear-scale-vert-decr-incr": 0.8, "ear-rot-backward-forward": -0.5,
                     "ear-trans-backward-forward": -0.2, "cheek-bones-decr-incr": 0.45, "chin-width-decr-incr": -0.35,
                     "chin-prominent-decr-incr": 0.15, "eye-scale-decr-incr": 0.25, "eye-corner1-down-up": 0.45,
                     "nose-scale-horiz-decr-incr": -0.3, "nose-point-width-decr-incr": -0.3,
                     "neck-scale-horiz-decr-incr": -0.25},
            "skin_look": {"pores": 0.35}, "build": "slim", "height_cm": 5.0, "eyes": "#5f7d5a",
            "about": "pointed tall ears, high cheekbones, a narrow chin, slim and a little taller"},
    "orc": {"face": {"chin-width-decr-incr": 1.0, "chin-bones-decr-incr": 1.0, "chin-prominent-decr-incr": 0.6,
                     "chin-height-decr-incr": 0.4, "forehead-trans-backward-forward": 1.0, "eyebrows-trans-down-up": -0.9,
                     "eyebrows-trans-backward-forward": 1.0, "head-fat-decr-incr": 0.4, "nose-volume-decr-incr": 0.6,
                     "eyebrows-angle-down-up": -0.4, "forehead-scale-vert-decr-incr": -0.5,
                     "nose-scale-horiz-decr-incr": 0.8, "nose-point-width-decr-incr": 0.8, "nose-flaring-decr-incr": 0.7,
                     "nose-scale-vert-decr-incr": -0.3, "nose-compression-compress-uncompress": -0.5,
                     "mouth-scale-horiz-decr-incr": 0.7, "mouth-lowerlip-volume-decr-incr": 0.5,
                     "mouth-trans-backward-forward": 0.5,
                     "eye-scale-decr-incr": -0.35, "eye-trans-down-up": -0.2, "cheek-bones-decr-incr": 0.4,
                     "ear-shape-pointed-triangle": 0.8, "ear-scale-decr-incr": -0.2, "ear-rot-backward-forward": -0.6,
                     "head-scale-horiz-decr-incr": 0.25, "neck-scale-horiz-decr-incr": 0.8,
                     "measure-neck-circ-decr-incr": 0.7, "torso-vshape-decr-incr": 0.6,
                     "measure-shoulder-dist-decr-incr": 0.5, "upperarm-shoulder-muscle-decr-incr": 0.5},
            "skin": ("#7d8a55", "#6b7a45", "#5e6e3e", "#6f7461", "#4f5a36"),
            "skin_look": {"pores": 0.9, "mottle": 0.25}, "build": "muscular", "height_cm": 8.0, "eyes": "#8a6a1e",
            "tusks": True, "about": "a broad jaw with two lower tusks, a heavy brow, a wide flat nose, small pointed "
                                   "ears, grey-green skin, a thick neck, muscular and taller"},
    "zombie": {"face": {"cheek-volume-decr-incr": -0.8, "cheek-inner-decr-incr": -0.6, "eye-bag-decr-incr": 0.8,
                        "eye-push1-in-out": -0.4, "head-fat-decr-incr": -0.6, "mouth-lowerlip-volume-decr-incr": -0.4,
                        "mouth-upperlip-volume-decr-incr": -0.4, "mouth-angles-down-up": -0.5,
                        "chin-bones-decr-incr": 0.4, "neck-scale-horiz-decr-incr": -0.3},
               "skin": ("#a7a593", "#9aa08a", "#8b9483", "#7f8a7a", "#959884"),
               "skin_look": {"pores": 0.7, "mottle": 1.0}, "build": "skinny", "height_cm": 0.0, "eyes": "#c9cbb8",
               "about": "grey, blotched skin with dark veins, a gaunt face with sunken cheeks and eyes, clouded eyes"},
    "alien": {"face": {"head-scale-vert-decr-incr": 0.6, "forehead-scale-vert-decr-incr": 1.0,
                       "forehead-temple-decr-incr": 0.6, "head-back-scale-depth-decr-incr": 0.6,
                       "eye-scale-decr-incr": 1.0, "eye-corner1-down-up": 0.6, "eye-height2-decr-incr": 0.5,
                       "nose-scale-horiz-decr-incr": -1.0, "nose-scale-vert-decr-incr": -0.8,
                       "nose-scale-depth-decr-incr": -0.8, "mouth-scale-horiz-decr-incr": -0.6,
                       "mouth-lowerlip-volume-decr-incr": -0.6, "mouth-upperlip-volume-decr-incr": -0.6,
                       "ear-scale-decr-incr": -1.0, "chin-width-decr-incr": -0.7, "chin-height-decr-incr": 0.3,
                       "neck-scale-horiz-decr-incr": -0.5},
              "skin": ("#9aa6b2", "#b0b8c4", "#8fa5a0", "#7d8fa8", "#9bb08f"),
              "skin_look": {"pores": 0.0, "gloss": 0.6}, "build": "slim", "height_cm": 0.0, "eyes": "#0e1014",
              "about": "a tall smooth cranium, large dark eyes, a tiny nose, mouth and ears, grey-blue or green skin"},
    # a humanoid robot: the body is the skeleton's frame only (its skin hidden); every main bone carries a
    # rigid plate the build team makes from the sheet's pieces (ROBOT_PIECES when the sheet gives none)
    "robot": {"skin_look": {}, "hide_body": True, "eyes": "#5ad1ff",
              "about": "a humanoid robot: rigid plates built for every main bone on the same skeleton, no skin"},
    # Human-shaped creatures (OBJECTS_PLAN.md, Stage 4). proportions: the head, hands and legs grown or
    # shrunk as a drawing style does (character_body.restyle), times the style's own; adult_cm: a grown
    # one's median height (a child's is scaled from it); height_range: what the sheet may ask for;
    # look: hair and clothes when the sheet gives none. Heads tall are measured on the built body.
    "goblin": {"face": {"ear-scale-decr-incr": 1.0, "ear-shape-pointed-triangle": 1.0, "ear-scale-vert-decr-incr": 0.6,
                        "ear-rot-backward-forward": -0.8, "ear-flap-decr-incr": 1.0, "ear-wing-decr-incr": 1.0,
                        "nose-scale-vert-decr-incr": 0.9, "nose-trans-backward-forward": 0.8,
                        "nose-point-down-up": -0.7, "nose-hump-decr-incr": 0.8, "nose-point-width-decr-incr": 0.3,
                        "eye-scale-decr-incr": 0.5, "eye-corner1-down-up": 0.5, "eyebrows-trans-down-up": -0.5,
                        "mouth-scale-horiz-decr-incr": 0.8, "mouth-lowerlip-volume-decr-incr": -0.4,
                        "chin-prominent-decr-incr": 0.4, "chin-width-decr-incr": -0.4, "cheek-bones-decr-incr": 0.6,
                        "measure-upperarm-length-decr-incr": 1.0, "measure-lowerarm-length-decr-incr": 1.0,
                        "hand-fingers-length-decr-incr": 0.8, "neck-scale-horiz-decr-incr": -0.4,
                        "torso-scale-horiz-decr-incr": -0.3, "foot-scale-decr-incr": 0.6},
               # past a person's limits: the body model's own targets carried further, then the ears drawn to a point
               "over": {"ear-scale-decr-incr": 0.6, "ear-wing-decr-incr": 1.6, "ear-scale-vert-decr-incr": 0.3,
                        "nose-scale-vert-decr-incr": 0.9, "nose-trans-backward-forward": 1.0, "nose-point-down-up": -0.6,
                        "nose-hump-decr-incr": 1.6, "nose-scale-depth-decr-incr": 1.2,
                        "eyebrows-trans-backward-forward": 1.6, "chin-prognathism-decr-incr": 1.2,
                        "mouth-scale-horiz-decr-incr": 1.2},
               "features": {"ears": {"length": 0.09, "out": 0.85, "up": 0.45, "back": 0.3, "taper": 0.7}},
               "proportions": {"head": 1.75, "hands": 1.3, "legs": 0.8},
               "skin": ("#6f8a3e", "#7d9447", "#5f7a36", "#8a9a52", "#6a7d45"),
               "skin_look": {"creature": True, "pores": 0.8, "mottle": 0.15, "warts": 0.7, "wrinkles": 0.6,
                             "second": "#55692e"}, "build": "skinny", "adult_cm": 105.0,
               "height_range": (60.0, 140.0), "eyes": "#c9a227",
               "tusks": True,
               "look": {"hair": {"style": "bald", "colour": "#2b2a22"}, "brows": {"thickness": 0.05, "colour": "#3a3a22"},
                        "outfit": [{"type": "tank_top", "colour": "#5a4630"}, {"type": "shorts", "colour": "#4a3f2e"}]},
               "about": "about 4 heads tall and 1 m high: a big head, huge pointed ears, a long hooked nose, arms that "
                        "reach the knees, long fingers, thin limbs, green skin"},
    "dwarf": {"face": {"nose-volume-decr-incr": 0.7, "nose-scale-horiz-decr-incr": 0.5, "nose-point-width-decr-incr": 0.6,
                       "eyebrows-trans-backward-forward": 0.6, "forehead-trans-backward-forward": 0.4,
                       "chin-width-decr-incr": 0.5, "head-scale-horiz-decr-incr": 0.3, "cheek-volume-decr-incr": 0.3,
                       "measure-shoulder-dist-decr-incr": 1.0, "torso-scale-horiz-decr-incr": 0.6,
                       "torso-scale-depth-decr-incr": 0.5, "neck-scale-horiz-decr-incr": 0.8,
                       "neck-scale-vert-decr-incr": -0.6, "hand-scale-decr-incr": 0.6,
                       "upperarm-muscle-decr-incr": 0.6, "lowerarm-muscle-decr-incr": 0.6},
              "proportions": {"head": 1.4, "hands": 1.2, "legs": 0.72},
              "skin_look": {"pores": 0.8}, "build": "stocky", "adult_cm": 137.0, "height_range": (90.0, 160.0),
              "look": {"hair": {"style": "long", "colour": "#6b3e1f", "beard": "full", "moustache": "full"},
                       "outfit": [{"type": "tunic", "colour": "#5c3a2a"}, {"type": "pants", "colour": "#3f3a33"},
                                  {"type": "boots", "colour": "#3a2a1e"}]},
              "about": "about 4.5 heads tall and 1.35 m high: very wide shoulders and chest, short thick legs, a thick "
                       "neck, big hands, a broad nose, a full beard"},
    "gnome": {"face": {"nose-volume-decr-incr": 0.8, "nose-scale-vert-decr-incr": 0.4, "nose-point-width-decr-incr": 0.8,
                       "cheek-volume-decr-incr": 0.6, "ear-scale-decr-incr": 0.5, "ear-shape-pointed-triangle": 0.6,
                       "eye-scale-decr-incr": 0.3, "head-fat-decr-incr": 0.4, "neck-scale-vert-decr-incr": -0.6,
                       "torso-scale-depth-decr-incr": 0.4},
              "proportions": {"head": 1.7, "hands": 1.15, "legs": 0.75},
              "skin_look": {"pores": 0.5}, "build": "chubby", "adult_cm": 100.0, "height_range": (50.0, 130.0),
              "look": {"hair": {"style": "short", "colour": "#e8e6e0", "beard": "full", "moustache": "full"},
                       "outfit": [{"type": "tunic", "colour": "#3f5f8a"}, {"type": "pants", "colour": "#5a4632"},
                                  {"type": "boots", "colour": "#3a2a1e"}, {"type": "pointed_hat", "colour": "#b3262d"}]},
              "about": "about 4 heads tall and 1 m high: a big round head, a round bulbous nose, full cheeks, slightly "
                       "pointed ears, a round body, a white beard and a pointed hat"},
    "troll": {"face": {"head-scale-horiz-decr-incr": -0.2, "forehead-trans-backward-forward": 1.0,
                       "eyebrows-trans-backward-forward": 1.0, "eyebrows-trans-down-up": -0.8,
                       "forehead-scale-vert-decr-incr": -0.8, "eye-scale-decr-incr": -0.6,
                       "nose-volume-decr-incr": 1.0, "nose-scale-horiz-decr-incr": 1.0, "nose-scale-vert-decr-incr": 0.7,
                       "nose-trans-backward-forward": 0.5, "nose-point-down-up": -0.6,
                       "chin-prognathism-decr-incr": 1.0, "chin-width-decr-incr": 0.8, "mouth-scale-horiz-decr-incr": 1.0,
                       "mouth-trans-backward-forward": 0.6, "ear-scale-decr-incr": 0.6, "ear-shape-pointed-triangle": 0.5,
                       "neck-trans-backward-forward": 1.0, "neck-scale-horiz-decr-incr": 1.0,
                       "measure-neck-circ-decr-incr": 1.0, "measure-shoulder-dist-decr-incr": 1.0,
                       "upperarm-shoulder-muscle-decr-incr": 1.0, "torso-vshape-decr-incr": 0.8,
                       "torso-scale-depth-decr-incr": 0.6, "measure-upperarm-length-decr-incr": 1.0,
                       "measure-lowerarm-length-decr-incr": 1.0, "hand-scale-decr-incr": 1.0,
                       "upperarm-muscle-decr-incr": 1.0, "lowerarm-muscle-decr-incr": 1.0, "foot-scale-decr-incr": 0.8},
              "proportions": {"head": 0.82, "hands": 1.35, "legs": 0.92},
              "skin": ("#7f8577", "#6e7468", "#8a8473", "#6b7a6a", "#5f665c"),
              "skin_look": {"pores": 1.0, "mottle": 0.5}, "build": "muscular", "adult_cm": 250.0,
              "height_range": (200.0, 320.0), "eyes": "#8a6a1e",
              "look": {"hair": {"style": "bald", "colour": "#2b2a22"},
                       "outfit": [{"type": "shorts", "colour": "#5a4a36"}]},
              "about": "2.5 m tall: a small head with a heavy brow and a jutting jaw low on a huge muscled back and "
                       "shoulders, arms that hang past the knees, enormous hands and feet, grey stony skin"},
    "ogre": {"face": {"head-fat-decr-incr": 0.8, "head-scale-horiz-decr-incr": 0.3, "chin-width-decr-incr": 1.0,
                      "chin-bones-decr-incr": 1.0, "chin-prognathism-decr-incr": 0.6, "chin-height-decr-incr": 0.4,
                      "cheek-volume-decr-incr": 0.8, "neck-double-decr-incr": 1.0, "eye-scale-decr-incr": -0.5,
                      "eyebrows-trans-down-up": -0.7, "eyebrows-trans-backward-forward": 0.8,
                      "nose-volume-decr-incr": 0.8, "nose-scale-horiz-decr-incr": 0.8, "nose-flaring-decr-incr": 0.8,
                      "mouth-scale-horiz-decr-incr": 1.0, "mouth-lowerlip-volume-decr-incr": 0.8,
                      "ear-scale-decr-incr": 0.3, "neck-scale-horiz-decr-incr": 1.0,
                      "measure-neck-circ-decr-incr": 1.0, "measure-shoulder-dist-decr-incr": 0.8,
                      "torso-scale-horiz-decr-incr": 0.6, "hand-scale-decr-incr": 0.8, "foot-scale-decr-incr": 0.6},
             "proportions": {"head": 0.9, "hands": 1.25, "legs": 0.88},
             "skin": ("#a08a5e", "#8f8a55", "#9c7d5b", "#7e8a5a", "#a3906a"),
             "skin_look": {"pores": 1.0, "mottle": 0.35}, "build": "heavy", "adult_cm": 265.0,
             "height_range": (210.0, 320.0), "eyes": "#5a3b1a", "tusks": True,
             "look": {"hair": {"style": "bald", "colour": "#2b2a22"},
                      "outfit": [{"type": "tunic", "colour": "#6b5a3a"}, {"type": "pants", "colour": "#4a3f2e"}]},
             "about": "2.6 m tall and heavy: a big belly, a fat neck, a wide jaw with two lower tusks, small eyes under "
                      "a low brow, thick arms and big hands, yellow-brown skin"},
    "vampire": {"face": {"cheek-volume-decr-incr": -0.6, "cheek-bones-decr-incr": 0.8, "cheek-inner-decr-incr": -0.4,
                         "chin-prominent-decr-incr": 0.4, "chin-width-decr-incr": -0.3, "eye-corner1-down-up": 0.4,
                         "eyebrows-angle-down-up": 0.5, "nose-scale-horiz-decr-incr": -0.3, "nose-hump-decr-incr": 0.3,
                         "ear-shape-pointed-triangle": 0.6, "ear-scale-vert-decr-incr": 0.3,
                         "mouth-upperlip-volume-decr-incr": -0.4, "head-fat-decr-incr": -0.4},
                "skin": ("#ecdcd2", "#e6d6d6", "#dcd2cc", "#e2dcd6", "#d6cac6"),
                "skin_look": {"pores": 0.2, "gloss": 0.2}, "build": "slim", "height_cm": 4.0, "eyes": "#9a1a1a",
                "look": {"hair": {"style": "side_part", "colour": "#141214"},
                         "outfit": [{"type": "shirt", "colour": "#e9e4dc"}, {"type": "pants", "colour": "#141416"},
                                    {"type": "coat", "colour": "#1b1418"}, {"type": "boots", "colour": "#111111"}]},
                "about": "a human body, slim and a little tall: pale grey-white skin, high gaunt cheekbones, red eyes, "
                         "slightly pointed ears (no fangs: the body model has none)"},
}
SPECIES["mummy"] = {
    "face": {"cheek-volume-decr-incr": -1.0, "cheek-inner-decr-incr": -0.8, "eye-push1-in-out": -0.6, "head-fat-decr-incr": -0.8,
             "mouth-lowerlip-volume-decr-incr": -0.8, "mouth-upperlip-volume-decr-incr": -0.8, "nose-volume-decr-incr": -0.6,
             "neck-scale-horiz-decr-incr": -0.5, "chin-bones-decr-incr": 0.4},
    "skin": ("#cbbb96", "#c4b48c", "#d2c4a2", "#bfae88", "#c8b78f"),
    # wrapped from head to foot: the wrappings are its skin (bands, dark edges, stains); nothing else is worn
    "skin_look": {"wraps": 1.0, "pores": 0.0}, "build": "skinny", "height_cm": 0.0, "eyes": "#1a1208",
    "look": {"hair": {"style": "bald", "colour": "#2b2a22"}, "brows": {"thickness": 0.0, "colour": "#cbbb96"}, "outfit": []},
    "about": "a gaunt body wound from head to foot in stained linen bands, sunken eyes"}
SPECIES["skeleton"] = {
    # no skin at all: every bone of the rig carries its own designed bone (bpy_lib.skeleton_kit), sized from the
    # body it would have had, so it moves with the same skeleton and clips
    "skin": ("#e3dac6", "#ddd2ba", "#e8e0cf"), "skin_look": {}, "hide_body": True, "bones": True, "build": "slim",
    "height_cm": 0.0, "eyes": "#0c0a08",
    "look": {"hair": {"style": "bald", "colour": "#2b2a22"}, "outfit": []},
    "about": "a bare human skeleton: skull with eye sockets and teeth, spine, ribcage, hip bones, every long bone and "
             "finger bone, moving on the same rig"}
SPECIES["werewolf"] = {
    # a person's body made a beast's: the head is the creature path's designed wolf head on the head bone, the
    # skin a coat of fur, with a ruff, a mane, a tail and claws (bpy_lib.beast_kit); the face sliders only
    # thicken the neck the ruff sits on, the human head itself is hidden inside the wolf's skull
    "face": {"neck-scale-horiz-decr-incr": 1.0, "measure-neck-circ-decr-incr": 1.0, "neck-trans-backward-forward": 1.0,
             "measure-shoulder-dist-decr-incr": 1.0, "upperarm-shoulder-muscle-decr-incr": 1.0, "torso-vshape-decr-incr": 1.0,
             "torso-scale-depth-decr-incr": 0.7, "measure-upperarm-length-decr-incr": 0.8,
             "measure-lowerarm-length-decr-incr": 1.0, "hand-scale-decr-incr": 0.9, "upperarm-muscle-decr-incr": 0.9,
             "lowerarm-muscle-decr-incr": 0.9, "foot-scale-decr-incr": 0.7},
    "over": {"torso-vshape-decr-incr": 0.4, "measure-shoulder-dist-decr-incr": 0.3, "measure-lowerarm-length-decr-incr": 0.3},
    "proportions": {"head": 0.9, "hands": 1.3, "legs": 0.95},
    "skin": ("#4e4338", "#3b3531", "#5c4a39", "#2f2b29", "#6a5a48", "#57534e"),
    # athletic, not muscular: the muscular build's thighs come through the shorts with a knee raised (6%, limit 5%)
    "skin_look": {"fur": 1.0}, "build": "athletic", "adult_cm": 215.0, "height_range": (170.0, 280.0), "eyes": "#e0a820",
    "beast": {"head": {"shape": "wolf", "snout": 0.85, "jaw_open": 6, "ears": "pointed", "teeth": True,
                       "eyes": {"count": 2, "size": 0.16}, "horns": {"count": 0}},
              "cranium": 0.06, "tilt": 16, "lift": -0.15, "ahead": 0.0},
    "look": {"hair": {"style": "bald", "colour": "#2b2a22"}, "brows": {"thickness": 0.0, "colour": "#4e4338"},
             "outfit": [{"type": "shorts", "colour": "#3a3128"}]},
    "about": "a wolf's head with an open jaw, teeth and pointed ears on a heavy-shouldered, long-armed body in a coat of "
             "fur: a ruff round the neck, a mane down the back, a tail, claws on every finger and toe"}
# What takes each of these past a person (added to the entries above): `over` adds to the species' own sliders
# beyond the human -1..1, `features` draws the ears out, `skin_look` gives the hide. Each set was judged on a
# render of the face and the whole body (troll and ogre 2026-11-25; dwarf, gnome and vampire set by the same
# rules, not yet judged on a render).
CREATURE_SHAPING = {'troll': {'over': {'eyebrows-trans-backward-forward': 1.0,
                    'forehead-trans-backward-forward': 0.6,
                    'chin-prognathism-decr-incr': 0.2,
                    'chin-width-decr-incr': 0.6,
                    'chin-bones-decr-incr': 0.6,
                    'nose-volume-decr-incr': 0.6,
                    'nose-scale-horiz-decr-incr': 0.5,
                    'mouth-scale-horiz-decr-incr': 0.4,
                    'forehead-scale-vert-decr-incr': 0.0,
                    'neck-trans-backward-forward': 0.8,
                    'measure-shoulder-dist-decr-incr': 1.8,
                    'upperarm-shoulder-muscle-decr-incr': 1.6,
                    'hand-scale-decr-incr': 1.5,
                    'torso-muscle-dorsi-decr-incr': 1.6,
                    'measure-neck-circ-decr-incr': 1.6},
           'features': {'ears': {'length': 0.035, 'out': 0.8, 'up': 0.5, 'back': 0.4, 'taper': 0.5}},
           'skin_look': {'creature': True,
                         'pores': 1.0,
                         'mottle': 0.2,
                         'warts': 1.0,
                         'wrinkles': 0.8,
                         'second': '#565c50'},
           'tusks': True,
           'look': {'hair': {'style': 'bald', 'colour': '#2b2a22'},
                    'brows': {'thickness': 0.05, 'colour': '#3a3a32'},
                    'outfit': [{'type': 'shorts', 'colour': '#5a4a36'}]},
           'proportions': {'head': 0.9, 'hands': 1.35, 'legs': 0.92}},
 'ogre': {'over': {'chin-width-decr-incr': 0.6,
                   'chin-bones-decr-incr': 0.5,
                   'chin-prognathism-decr-incr': 0.2,
                   'head-fat-decr-incr': 0.6,
                   'cheek-volume-decr-incr': 0.5,
                   'nose-volume-decr-incr': 0.6,
                   'nose-scale-horiz-decr-incr': 0.5,
                   'nose-flaring-decr-incr': 0.5,
                   'mouth-scale-horiz-decr-incr': 0.4,
                   'eyebrows-trans-backward-forward': 0.8,
                   'forehead-scale-vert-decr-incr': 0.0,
                   'measure-neck-circ-decr-incr': 0.8,
                   'stomach-pregnant-decr-incr': 0.9,
                   'measure-waist-circ-decr-incr': 1.6,
                   'hand-scale-decr-incr': 1.4,
                   'measure-shoulder-dist-decr-incr': 1.4},
          'features': {'ears': {'length': 0.02, 'out': 0.8, 'up': 0.5, 'back': 0.4, 'taper': 0.4}},
          'skin_look': {'creature': True,
                        'pores': 1.0,
                        'mottle': 0.25,
                        'warts': 0.6,
                        'wrinkles': 0.6,
                        'second': '#7a6a48'},
          'look': {'hair': {'style': 'bald', 'colour': '#2b2a22'},
                   'brows': {'thickness': 0.1, 'colour': '#3a2a1e'},
                   'outfit': [{'type': 'tank_top', 'colour': '#6b5a3a'}, {'type': 'shorts', 'colour': '#4a3f2e'}]}},
 'dwarf': {'over': {'nose-volume-decr-incr': 1.5,
                    'nose-scale-horiz-decr-incr': 1.3,
                    'eyebrows-trans-backward-forward': 1.3,
                    'measure-shoulder-dist-decr-incr': 1.6,
                    'torso-scale-horiz-decr-incr': 1.3,
                    'hand-scale-decr-incr': 1.3,
                    'measure-neck-circ-decr-incr': 1.5,
                    'torso-scale-depth-decr-incr': 1.2}},
 'gnome': {'over': {'nose-volume-decr-incr': 1.8,
                    'nose-point-width-decr-incr': 1.6,
                    'cheek-volume-decr-incr': 1.4,
                    'eye-scale-decr-incr': 1.2},
           'features': {'ears': {'length': 0.03, 'out': 0.7, 'up': 0.6, 'back': 0.3, 'taper': 0.6}}},
 'vampire': {'over': {'cheek-bones-decr-incr': 1.4, 'cheek-volume-decr-incr': -1.3, 'eyebrows-angle-down-up': 1.2},
             'features': {'ears': {'length': 0.025, 'out': 0.4, 'up': 0.85, 'back': 0.35, 'taper': 0.6}},
             'skin_look': {'pores': 0.2, 'gloss': 0.2, 'creature': True, 'wrinkles': 0.0},
             'tusks': False}}
for _name, _more in CREATURE_SHAPING.items():
    SPECIES[_name].update(_more)
SPECIES_NAMES = tuple(SPECIES)
# the most the species' and the style's proportions may grow or shrink a head, the hands or the legs together
PROPORTION_RANGE = {"head": (0.75, 2.0), "hands": (0.8, 1.6), "legs": (0.65, 1.2), "eyes": (0.8, 1.6)}
# a robot's plates when its sheet gives no pieces: one per bone (mirror: built once, copied to the _l side)
ROBOT_PIECES = (
    {"name": "robot_head", "bone": "head", "about": "the head: a helmet-like shell with a visor or eye lenses"},
    {"name": "robot_neck", "bone": "neck_01", "about": "the neck: a jointed cylinder"},
    {"name": "robot_chest", "bone": "spine_03", "about": "the chest: an armoured torso shell"},
    {"name": "robot_abdomen", "bone": "spine_01", "about": "the abdomen: segmented plates over a core"},
    {"name": "robot_pelvis", "bone": "pelvis", "about": "the pelvis: a hip block with hip joints"},
    {"name": "robot_upperarm", "bone": "upperarm_r", "mirror": True, "about": "an upper arm with a shoulder joint"},
    {"name": "robot_forearm", "bone": "lowerarm_r", "mirror": True, "about": "a forearm with an elbow joint"},
    {"name": "robot_hand", "bone": "hand_r", "mirror": True, "about": "a hand: palm block and fingers"},
    {"name": "robot_thigh", "bone": "thigh_r", "mirror": True, "about": "a thigh with a hip joint"},
    {"name": "robot_shin", "bone": "calf_r", "mirror": True, "about": "a shin with a knee joint"},
    {"name": "robot_foot", "bone": "foot_r", "mirror": True, "about": "a foot: a flat-soled block"},
)
# bones a built piece may be attached to (the game skeleton's main bones)
PIECE_BONES = ("pelvis", "spine_01", "spine_02", "spine_03", "neck_01", "head", "clavicle_l", "clavicle_r",
               "upperarm_l", "upperarm_r", "lowerarm_l", "lowerarm_r", "hand_l", "hand_r", "thigh_l", "thigh_r",
               "calf_l", "calf_r", "foot_l", "foot_r")
MAX_PIECES = 12
PIECE_TRIANGLES = (200, 3000)  # a built piece's triangle share: at least, at most
AGE_RANGE = (0.0, 95.0)
HEIGHT_RANGE = (40.0, 230.0)
ANCESTRY = ("african", "asian", "caucasian")


class CharacterError(ValueError):
    pass


def height_range(species):
    """The heights (cm) a sheet may ask for: a troll's are not a person's."""
    return tuple(SPECIES.get(species or "human", {}).get("height_range") or HEIGHT_RANGE)


def proportions(sheet):
    """The head, hands, legs and eyes scale of the body: the style's times the species', each kept
    inside PROPORTION_RANGE (a cartoon goblin's head does not grow past twice a person's)."""
    own = style(sheet.get("style", "realistic")).get("proportions") or {}
    kind = SPECIES.get(sheet.get("species") or "human", {}).get("proportions") or {}
    out = {}
    for k in set(own) | set(kind):
        v = float(own.get(k, 1.0)) * float(kind.get(k, 1.0))
        lo, hi = PROPORTION_RANGE.get(k, (0.5, 2.0))
        out[k] = round(min(hi, max(lo, v)), 4) if kind.get(k) is not None else v
    return out


def _num(raw, key, low, high, where="character"):
    value = raw.get(key)
    try:
        value = float(value)
    except (TypeError, ValueError):
        raise CharacterError(f"{where}.{key} must be a number from {low} to {high}, not {value!r}") from None
    if not low <= value <= high:
        raise CharacterError(f"{where}.{key} must be from {low} to {high}, not {value:g}")
    return value


def _hex(value, where):
    text = str(value or "").strip().lower()
    if len(text) == 7 and text[0] == "#" and all(c in "0123456789abcdef" for c in text[1:]):
        return text
    raise CharacterError(f"{where} must be a colour like \"#c8a088\", not {value!r}")


def _sex(raw, assumed):
    if "female" in raw and raw["female"] is not None:
        return _num(raw, "female", 0.0, 1.0)
    sex = str(raw.get("sex") or "").strip().lower()
    if not sex:
        assumed.append("sex: neutral (not given)")
        return 0.5
    if sex not in SEXES:
        raise CharacterError(f"character.sex must be female, male or neutral, not {sex!r}")
    return SEXES[sex]


def typical_height_cm(age, female):
    """The median height (cm) for an age in years and a sex (0 male .. 1 female); the same table
    the body model uses (bpy_lib.character_body.HEIGHTS)."""
    table = [(0, 50, 49), (1, 76, 74), (2, 87, 86), (4, 103, 102), (6, 116, 115), (8, 128, 127), (10, 138, 138),
             (12, 149, 151), (14, 164, 160), (16, 174, 163), (18, 176, 164), (30, 177, 164), (50, 176, 163),
             (70, 173, 160), (90, 169, 156)]
    age = min(max(float(age), 0.0), 90.0)
    for (a0, m0, f0), (a1, m1, f1) in zip(table, table[1:]):
        if age <= a1:
            t = (age - a0) / (a1 - a0)
            male, fem = m0 + t * (m1 - m0), f0 + t * (f1 - f0)
            return male + float(female) * (fem - male)
    return table[-1][1] + float(female) * (table[-1][2] - table[-1][1])


def _seed(*parts):
    """A number fixed by what a sheet says (the same sheet always gives the same one)."""
    return int(hashlib.sha1(json.dumps(parts, sort_keys=True, default=str).encode()).hexdigest()[:8], 16)


def _ancestry(raw, assumed, seed=0):
    given = raw.get("ancestry")
    if not given:
        pick = ANCESTRY_PICKS[_seed(seed, "ancestry") % len(ANCESTRY_PICKS)]
        shares = {k: float(pick.get(k, 0.0)) for k in ANCESTRY}
        assumed.append("ancestry: " + ", ".join(f"{k} {v:g}" for k, v in shares.items() if v) + " (not given)")
        return shares
    if isinstance(given, str):
        key = given.strip().lower()
        if key not in ANCESTRY:
            raise CharacterError(f"character.ancestry must be one of {', '.join(ANCESTRY)} or shares of them, "
                                 f"not {given!r}")
        return {k: (1.0 if k == key else 0.0) for k in ANCESTRY}
    if not isinstance(given, dict):
        raise CharacterError("character.ancestry must be a name or {african, asian, caucasian} shares")
    shares = {}
    for k in ANCESTRY:
        v = given.get(k, 0)
        try:
            shares[k] = max(0.0, float(v))
        except (TypeError, ValueError):
            raise CharacterError(f"character.ancestry.{k} must be a number") from None
    unknown = set(given) - set(ANCESTRY)
    if unknown:
        raise CharacterError(f"character.ancestry has unknown keys {sorted(unknown)}: use {', '.join(ANCESTRY)}")
    total = sum(shares.values())
    if total <= 0:
        raise CharacterError("character.ancestry shares add up to nothing")
    return {k: round(v / total, 3) for k, v in shares.items()}


def _main_ancestry(shares):
    best = max(shares, key=shares.get)
    return best if shares[best] >= 0.6 else "mixed"


@functools.lru_cache(maxsize=1)
def face_sliders():
    """The local sliders the body model has (nose, eyes, mouth, chin, head shape, torso...), named as
    bpy_lib.character_body.local_targets names them; each runs from -1 to 1."""
    path = config.ROOT / str(config.get("characters", "data", "assets_cc0/anny_body")) / "targets" / "target.json"
    if not path.is_file():
        return ()
    out = []
    for key, group in json.loads(path.read_text(encoding="utf-8")).items():
        if key == "genitals":
            continue
        for cat in group.get("categories", []):
            opp = cat.get("opposites") or {}
            if opp.get("negative-unsided") and opp.get("positive-unsided"):
                out.append(cat["name"])
            elif opp.get("negative-left") and opp.get("positive-left"):
                out.append(cat["name"])  # sided: one value moves both sides
    return tuple(sorted(out))


def _grey_for(age):
    return "#d8d6d2" if age >= 72 else "#b9b6b0" if age >= 60 else None


def default_look(sheet):
    """A plain look for the age and sex when the sheet gives none: what most people wear."""
    age, sex = sheet["age"], sheet["sex"]
    if sheet.get("species") == "robot":
        return {"hair": {"style": "bald", "colour": "#3b2a1e"}, "outfit": []}
    own = SPECIES.get(sheet.get("species") or "human", {}).get("look")
    if own and age >= 2:
        return {"hair": dict(own["hair"]), "outfit": [dict(g) for g in own["outfit"]]}
    hair_colour = _grey_for(age) or "#3b2a1e"
    if age < 2:
        return {"hair": {"style": "buzz", "colour": "#6b4a2b"}, "outfit": [{"type": "onesie", "colour": "#a9cbe6"}]}
    hair = {"style": "ponytail" if sex == "female" and age < 60 else "bob" if sex == "female" else "short",
            "colour": hair_colour}
    if sex == "female":
        outfit = [{"type": "blouse", "colour": "#e9e4dc"}, {"type": "jeans", "colour": "#3d5a80"},
                  {"type": "flats", "colour": "#3a2a22"}]
    else:
        outfit = [{"type": "tshirt", "colour": "#e8e8e8"}, {"type": "jeans", "colour": "#3d5a80"},
                  {"type": "sneakers", "colour": "#f2f2f2"}]
    return {"hair": hair, "outfit": outfit}


def clean_look(raw, sheet, assumed):
    """The structured look (hair, outfit, accessories, brows, face) of a sheet, checked; what was
    filled in goes to assumed. Raises CharacterError naming the field."""
    out = {}
    given = {k: raw.get(k) for k in ("hair", "outfit", "accessories", "brows", "face") if raw.get(k) is not None}
    plain = default_look(sheet)
    if "outfit" not in given:
        assumed.append("outfit: " + ", ".join(g["type"].replace("_", " ") for g in plain["outfit"]))
    if "hair" not in given:
        assumed.append(f"hair: {plain['hair']['style']}")
    outfit = given.get("outfit", plain["outfit"])
    if not isinstance(outfit, list) or len(outfit) > MAX_GARMENTS:
        raise CharacterError(f"character.outfit must be a list of at most {MAX_GARMENTS} garments")
    clean_outfit, kinds = [], {}
    for i, g in enumerate(outfit):
        where = f"character.outfit[{i}]"
        if not isinstance(g, dict) or g.get("type") not in GARMENT_TYPES:
            raise CharacterError(f"{where}.type must be one of {', '.join(GARMENT_TYPES)}, not "
                                 f"{(g or {}).get('type') if isinstance(g, dict) else g!r}")
        steel = g["type"] in MATERIALS and (g.get("material") or MATERIAL_DEFAULT.get(g["type"], "plate")) == "plate"
        item = {"type": g["type"], "colour": _hex(g.get("colour") or ("#9a9ea3" if steel else "#777777"),
                                                  f"{where}.colour")}
        if g["type"] in MATERIALS:
            material = g.get("material") or MATERIAL_DEFAULT.get(g["type"], "plate")
            if material not in MATERIALS[g["type"]]:
                raise CharacterError(f"{where}.material of a {g['type']} must be one of "
                                     f"{', '.join(MATERIALS[g['type']])}")
            item["material"] = material
        elif g["type"] in SHOE_TYPES:
            if g.get("material"):
                if g["material"] not in SHOE_MATERIALS:
                    raise CharacterError(f"{where}.material of {g['type']} must be one of {', '.join(SHOE_MATERIALS)}")
                item["material"] = g["material"]
            if g.get("toe_shape"):
                if g["toe_shape"] not in TOE_SHAPES:
                    raise CharacterError(f"{where}.toe_shape must be one of {', '.join(TOE_SHAPES)}")
                item["toe_shape"] = g["toe_shape"]
            for key in SHOE_COLOURS:
                if g.get(key):
                    item[key] = _hex(g[key], f"{where}.{key}")
        elif g["type"] in CLOTH_MATERIALS and g.get("material"):
            if g["material"] not in CLOTH_MATERIALS[g["type"]]:
                raise CharacterError(f"{where}.material of a {g['type']} must be one of "
                                     f"{', '.join(CLOTH_MATERIALS[g['type']])}")
            item["material"] = g["material"]
        elif g.get("material"):
            raise CharacterError(f"{where}: only {', '.join([*MATERIALS, *CLOTH_MATERIALS])} and shoes take a material")
        if g["type"] not in SHOE_TYPES and any(g.get(k) for k in ("toe_shape",) + SHOE_COLOURS):
            raise CharacterError(f"{where}: only shoes take a toe_shape, a sole_colour, an accent or a lace_colour")
        if g["type"] == "helmet":
            details = g.get("details") or "open"
            if details not in HELMET_DETAILS:
                raise CharacterError(f"{where}.details of a helmet must be one of {', '.join(HELMET_DETAILS)}")
            item["details"] = details
        if g["type"] in ("cape", "robe"):
            choices = CAPE_LENGTHS if g["type"] == "cape" else ROBE_LENGTHS
            length = g.get("length") or ("midi" if g["type"] == "cape" else "long")
            if length not in choices:
                raise CharacterError(f"{where}.length of a {g['type']} must be one of {', '.join(choices)}")
            item["length"] = length
        elif g["type"] in ("skirt", "dress"):
            length = g.get("length") or "knee"
            if length not in SKIRT_LENGTHS:
                raise CharacterError(f"{where}.length must be one of {', '.join(SKIRT_LENGTHS)}")
            item["length"] = length
        elif g["type"] in INNER_TOPS:
            length = g.get("length") or "normal"
            if length not in TOP_LENGTHS:
                raise CharacterError(f"{where}.length of a {g['type']} must be one of {', '.join(TOP_LENGTHS)}")
            item["length"] = length
        elif g["type"] == "boots" and g.get("length"):
            if g["length"] not in BOOT_LENGTHS:
                raise CharacterError(f"{where}.length of boots must be one of {', '.join(BOOT_LENGTHS)}")
            item["length"] = g["length"]
        elif g.get("length"):
            raise CharacterError(f"{where}: a {g['type']} takes no length")
        if g["type"] in OUTER:
            closure = g.get("closure") or CLOSURE_DEFAULT.get(g["type"], "open")
            if closure not in CLOSURES:
                raise CharacterError(f"{where}.closure must be one of {', '.join(CLOSURES)}")
            item["closure"] = closure
        elif g.get("closure"):
            raise CharacterError(f"{where}: only an outer top ({', '.join(OUTER)}) takes a closure")
        if g["type"] == "leather_jacket":
            details = g.get("details") or "biker"
            if details not in DETAILS:
                raise CharacterError(f"{where}.details must be one of {', '.join(DETAILS)}")
            item["details"] = details
        elif g.get("details") and g["type"] != "helmet":
            raise CharacterError(f"{where}: only a leather_jacket or a helmet takes details")
        kind = GARMENT_KIND[g["type"]]
        slot = "outer" if g["type"] in OUTER else kind
        if slot in kinds:
            raise CharacterError(f"{where}: two {slot} garments ({kinds[slot]} and {g['type']}); one {slot} at most")
        kinds[slot] = g["type"]
        clean_outfit.append(item)
    if "onesie" in kinds.values() and len(kinds) > 2:
        raise CharacterError("character.outfit: a onesie is worn alone (shoes at most)")
    if "dress" in kinds and ("top" in kinds or "bottom" in kinds):
        raise CharacterError(f"character.outfit: a {kinds['dress']} takes no other top or bottom (an outer layer and "
                             "shoes are fine)")
    if "cuirass" in kinds and "outer" in kinds:
        raise CharacterError(f"character.outfit: a cuirass is worn over the inner top, not with a {kinds['outer']} "
                             "(a cape goes over it)")
    if "onesie" in kinds.values() and set(kinds) - {"onesie", "shoes"}:
        raise CharacterError("character.outfit: a onesie is worn alone (shoes at most)")
    order = {"top": 0, "dress": 0, "onesie": 0, "bottom": 1, "shoes": 2, "outer": 3, "cuirass": 4, "greaves": 4,
             "pauldrons": 5, "hands": 5, "back": 6, "bag": 6, "head": 7}
    clean_outfit.sort(key=lambda g: order["outer" if g["type"] in OUTER else GARMENT_KIND[g["type"]]])
    out["outfit"] = clean_outfit
    out["pieces"] = clean_pieces(raw.get("pieces"), sheet)
    hair = given.get("hair", plain["hair"])
    if sheet.get("species") == "robot":  # a robot grows no hair: its head is a built plate
        hair = {"style": "bald", "colour": "#3b2a1e"}
    if not isinstance(hair, dict) or hair.get("style") not in HAIR_STYLES:
        raise CharacterError(f"character.hair.style must be one of {', '.join(HAIR_STYLES)}")
    out["hair"] = {"style": hair["style"],
                   "colour": _hex(hair.get("colour") or _grey_for(sheet["age"]) or "#3b2a1e", "character.hair.colour")}
    if hair.get("length") is not None and hair["style"] == "long":
        out["hair"]["length"] = _num(hair, "length", 0.0, 0.4, "character.hair")
    if hair.get("stubble") is not None:  # 0 clean shaven .. 1 a heavy shadow (never on a child)
        out["hair"]["stubble"] = _num(hair, "stubble", 0.0, 1.0, "character.hair") if sheet["age"] >= 15 else 0.0
    for field, choices in (("beard", BEARDS), ("moustache", MOUSTACHES)):  # never on a child
        value = hair.get(field) or "none"
        if value not in choices:
            raise CharacterError(f"character.hair.{field} must be one of {', '.join(choices)}")
        if value != "none" and sheet["age"] >= 15:
            out["hair"][field] = value
    if out["hair"].get("beard") == "stubble" and "stubble" not in out["hair"]:
        out["hair"]["stubble"] = 0.6
    brows = given.get("brows") or (SPECIES.get(sheet.get("species") or "human", {}).get("look") or {}).get("brows") or {}
    if not isinstance(brows, dict):
        raise CharacterError("character.brows must be {colour, thickness, arch}")
    female = float(sheet.get("female", 0.5))
    age_thick = 0.05 if sheet["age"] < 2 else 0.3 if sheet["age"] < 12 else round(0.65 - 0.2 * female, 2)
    age_arch = round(0.3 + 0.3 * female, 2) if sheet["age"] >= 14 else 0.5
    out["brows"] = {"colour": _hex(brows.get("colour") or (_lighter(out["hair"]["colour"]) if sheet["age"] < 2
                                                             else out["hair"]["colour"]), "character.brows.colour"),
                    "thickness": _num(brows, "thickness", 0, 1, "character.brows") if brows.get("thickness") is not None
                    else age_thick,
                    "arch": _num(brows, "arch", 0, 1, "character.brows") if brows.get("arch") is not None else age_arch}
    accessories = given.get("accessories") or []
    if not isinstance(accessories, list):
        raise CharacterError("character.accessories must be a list")
    out["accessories"] = []
    for i, a in enumerate(accessories):
        if not isinstance(a, dict) or a.get("type") not in ACCESSORIES:
            raise CharacterError(f"character.accessories[{i}].type must be one of {', '.join(ACCESSORIES)}")
        item = {"type": a["type"], "shape": a.get("shape") or "round", "frame": a.get("frame") or "thin",
                "colour": _hex(a.get("colour") or "#1b1b1b", f"character.accessories[{i}].colour")}
        if item["shape"] not in ("round", "square") or item["frame"] not in ("thin", "thick"):
            raise CharacterError(f"character.accessories[{i}]: shape round or square, frame thin or thick")
        out["accessories"].append(item)
    face = given.get("face") or {}
    if not isinstance(face, dict):
        raise CharacterError("character.face must be {slider: -1..1}")
    names = set(face_sliders())
    # a face for the age and sex when the sheet gives none (a sheet that gives any keeps exactly its own)
    out["face"] = {} if face else {k: v for k, v in face_defaults(sheet).items() if not names or k in names}
    for k, v in face.items():
        if names and k not in names:
            close = [n for n in names if n.split("-")[0] == str(k).split("-")[0]][:6]
            raise CharacterError(f"character.face has no slider {k!r}" + (f"; for example {', '.join(close)}"
                                                                         if close else ""))
        out["face"][k] = round(_num(face, k, -1.0, 1.0, "character.face"), 3)
    return out


def _piece_name(value, where):
    text = str(value or "").strip().lower().replace(" ", "_").replace("-", "_")
    if not (2 <= len(text) <= 30 and text[0].isalpha() and all(c.isalnum() or c == "_" for c in text)):
        raise CharacterError(f"{where}.name must be a short name of letters, digits and _ (like \"sword\"), "
                             f"not {value!r}")
    return text


PIECE_ROOM = (0.05, 0.05, 0.04)  # a worn piece: at most this much wider, deeper, taller than the body round its bone
STEEL_WORDS = ("steel", "iron", "metal", "plate", "sword", "blade", "helm", "axe", "mace", "spear", "dagger",
               "knife", "armour", "armor", "shield", "chrome", "silver")
WOOD_WORDS = ("wood", "wooden", "staff", "bow", "club", "oak")


def piece_bounds(frame):
    """The largest [width, depth, height] in metres a worn piece may be on a bone whose body spans
    frame["x"], frame["y"], frame["z"] ([low, high] each): the body plus PIECE_ROOM (a helm no wider
    than the head and a couple of fingers each side). None without a measured frame."""
    if not all(frame.get(k) for k in "xyz"):
        return None
    return [round(float(frame[k][1]) - float(frame[k][0]) + room, 4) for k, room in zip("xyz", PIECE_ROOM)]


def piece_material(piece):
    """What a built piece is made of: the sheet's word, else read from its name and words (plate for
    a sword or a helm, wood for a staff), else plain (the sheet's colour, no finish)."""
    if piece.get("material"):
        return piece["material"]
    words = f"{piece.get('name', '')} {piece.get('about', '')}".lower().replace("_", " ").split()
    words = [w.strip(".,;:()") for w in words]
    if any(w in STEEL_WORDS for w in words):
        return "plate"
    if any(w in WOOD_WORDS for w in words):
        return "wood"
    return "plain"


def clean_pieces(given, sheet):
    """The pieces the build team makes from scratch and fixes to a bone (a sword in the hand, a custom
    helmet, a robot's plates), checked: [{name, about, bone, held, mirror, size_m, triangles, colour}].
    held: in the hand (its grip at the origin, along +Z); otherwise worn, built about the bone's
    joint in the rest pose. A robot with none given gets ROBOT_PIECES. Raises CharacterError."""
    if given in (None, "", []) and sheet.get("species") == "robot":
        given = [dict(p) for p in ROBOT_PIECES]
    given = given or []
    if not isinstance(given, list) or len(given) > MAX_PIECES:
        raise CharacterError(f"character.pieces must be a list of at most {MAX_PIECES} pieces")
    out, names = [], set()
    for i, p in enumerate(given):
        where = f"character.pieces[{i}]"
        if not isinstance(p, dict):
            raise CharacterError(f"{where} must be {{name, about, bone}}")
        name = _piece_name(p.get("name"), where)
        if name in names or name in GARMENT_TYPES or name in ("body", "eyes", "hair", "brows", "teeth", "tongue"):
            raise CharacterError(f"{where}.name {name!r} is already taken: give each piece its own name")
        names.add(name)
        about = str(p.get("about") or "").strip()[:PIECE_ABOUT_MAX]
        if len(about) < 8:
            raise CharacterError(f"{where}.about must say in words what the piece is, its shape, size and material "
                                 "(\"a one-handed arming sword, 90 cm, steel blade, leather grip\")")
        bone = str(p.get("bone") or "").strip()
        if bone not in PIECE_BONES:
            raise CharacterError(f"{where}.bone must be one of {', '.join(PIECE_BONES)}, not {bone!r}")
        held = bool(p.get("held", bone.startswith("hand_") and sheet.get("species") != "robot"))
        if held and not bone.startswith("hand_"):
            raise CharacterError(f"{where}: only a hand bone (hand_l, hand_r) holds a piece")
        mirror = bool(p.get("mirror", False))
        if mirror and not bone.endswith("_r"):
            raise CharacterError(f"{where}: mirror copies a piece from a _r bone to its _l twin; this bone is {bone}")
        item = {"name": name, "about": about, "bone": bone, "held": held, "mirror": mirror}
        size = p.get("size_m")
        if size is not None:
            if not (isinstance(size, (list, tuple)) and len(size) == 3):
                raise CharacterError(f"{where}.size_m must be [width, depth, height] in metres")
            try:
                item["size_m"] = [round(float(v), 4) for v in size]
            except (TypeError, ValueError):
                raise CharacterError(f"{where}.size_m must be three numbers") from None
            if not all(0.005 <= v <= 2.5 for v in item["size_m"]):
                raise CharacterError(f"{where}.size_m: each side from 0.005 to 2.5 m")
        low, high = PIECE_TRIANGLES
        default = 1500 if held else 900
        item["triangles"] = int(_num(p, "triangles", low, high, where)) if p.get("triangles") is not None else default
        if p.get("colour"):
            item["colour"] = _hex(p["colour"], f"{where}.colour")
        if p.get("material"):
            if p["material"] not in PIECE_MATERIALS:
                raise CharacterError(f"{where}.material must be one of {', '.join(PIECE_MATERIALS)}")
            item["material"] = p["material"]
        if p.get("grip_colour"):
            if not held:
                raise CharacterError(f"{where}: only a held piece has a grip (grip_colour)")
            item["grip_colour"] = _hex(p["grip_colour"], f"{where}.grip_colour")
        out.append(item)
    total = sum(p["triangles"] * (2 if p["mirror"] else 1) for p in out)
    if total > 16000:
        raise CharacterError(f"character.pieces take {total} triangles together; at most 16000 (the game file is "
                             "about 20000 in all)")
    return out


# the face sliders that shape a face without making it a caricature, and how far a character's own
# variation may move each
FACE_VARY = (("head-scale-horiz-decr-incr", 0.25), ("chin-width-decr-incr", 0.3), ("chin-prominent-decr-incr", 0.3),
             ("chin-height-decr-incr", 0.25), ("cheek-bones-decr-incr", 0.3), ("cheek-volume-decr-incr", 0.25),
             ("nose-scale-horiz-decr-incr", 0.3), ("nose-scale-vert-decr-incr", 0.25), ("nose-hump-decr-incr", 0.3),
             ("nose-point-width-decr-incr", 0.25), ("mouth-scale-horiz-decr-incr", 0.25),
             ("mouth-lowerlip-volume-decr-incr", 0.25), ("mouth-upperlip-volume-decr-incr", 0.25),
             ("eye-scale-decr-incr", 0.2), ("eye-trans-in-out", 0.2), ("eyebrows-angle-down-up", 0.25),
             ("forehead-scale-vert-decr-incr", 0.25), ("ear-scale-decr-incr", 0.2))


def face_defaults(sheet):
    """Face sliders for a sheet that leaves them out: what makes a face read as a man's, a woman's,
    a child's or an old person's, and a small variation of the person's own (fixed by the sheet), so
    no two characters have the average head. The sheet's own sliders win over these."""
    import random
    age, female = float(sheet["age"]), float(sheet.get("female", 0.5))
    male = 1.0 - female
    out = {}

    def add(k, v):
        out[k] = round(max(-1.0, min(1.0, out.get(k, 0.0) + v)), 3)

    if age >= 14:
        grown = min(1.0, (age - 14) / 6)
        for k, v in (("chin-width-decr-incr", 0.35), ("chin-prominent-decr-incr", 0.25), ("chin-bones-decr-incr", 0.25),
                     ("cheek-bones-decr-incr", 0.15), ("nose-scale-vert-decr-incr", 0.1),
                     ("eyebrows-trans-down-up", -0.15)):
            add(k, v * male * grown)
        for k, v in (("mouth-lowerlip-volume-decr-incr", 0.3), ("mouth-upperlip-volume-decr-incr", 0.25),
                     ("cheek-bones-decr-incr", 0.3), ("chin-width-decr-incr", -0.25),
                     ("nose-scale-horiz-decr-incr", -0.2), ("eye-scale-decr-incr", 0.15)):
            add(k, v * female * grown)
        if age >= 16 and female < 0.35 and style(sheet.get("style", "realistic")).get("shading", "pbr") == "pbr":
            # the body model's average face is soft and full-lipped: a grown man's starts leaner, with
            # thinner lips and more bone to it (the variation below moves it a little, never undoes it)
            for k, v in MALE_FACE.items():
                out[k] = v
    elif age >= 2:
        for k, v in (("eye-scale-decr-incr", 0.2), ("nose-scale-horiz-decr-incr", -0.2),
                     ("nose-scale-vert-decr-incr", -0.2), ("cheek-volume-decr-incr", 0.2)):
            add(k, v)
    if age >= 55:
        old = min(1.0, (age - 55) / 25)
        for k, v in (("head-age-decr-incr", 0.5), ("eye-bag-decr-incr", 0.4), ("mouth-laugh-lines-in-out", 0.4)):
            add(k, v * old)
    rng = random.Random(_seed(sheet["age"], sheet.get("female"), sheet.get("build"), sheet.get("look", "")))
    scale = 0.5 if age < 2 else 1.0
    for k, reach in rng.sample(FACE_VARY, 6):
        add(k, rng.uniform(-reach, reach) * scale)
    return {k: v for k, v in out.items() if abs(v) >= 0.02}


def _lighter(hex_colour, amount=0.45):
    c = [int(hex_colour[i:i + 2], 16) for i in (1, 3, 5)]
    return "#" + "".join(f"{round(x + (255 - x) * amount):02x}" for x in c)


def clean(raw):
    """Check a character sheet and fill in what it leaves out. Returns (sheet, assumed): assumed
    lists each value chosen by default, in words. Raises CharacterError naming the field."""
    if not isinstance(raw, dict):
        raise CharacterError("the character must be an object: {\"age\": 30, \"sex\": \"female\", ...}")
    assumed = []
    out = {}
    out["name"] = str(raw.get("name") or "").strip()[:60] or "character"
    if raw.get("age") is None:
        assumed.append("age: 30 (not given)")
        out["age"] = 30.0
    else:
        out["age"] = _num(raw, "age", *AGE_RANGE)
    out["female"] = _sex(raw, assumed)
    out["sex"] = "female" if out["female"] > 0.75 else "male" if out["female"] < 0.25 else "neutral"
    species = str(raw.get("species") or "human").strip().lower()
    if species not in SPECIES:
        raise CharacterError(f"character.species must be one of {', '.join(SPECIES_NAMES)}, not {species!r}")
    out["species"] = species
    kind = SPECIES[species]
    if raw.get("height_cm") is not None:
        out["height_cm"] = _num(raw, "height_cm", *height_range(species))
    elif kind.get("adult_cm"):  # a goblin or a troll: its own grown height, a child's scaled from it
        grown = typical_height_cm(30, out["female"])
        out["height_cm"] = round(typical_height_cm(out["age"], out["female"]) * float(kind["adult_cm"]) / grown, 1)
        assumed.append(f"height: {out['height_cm']:g} cm, the median for a {species} of that age and sex")
    else:
        extra = float(kind.get("height_cm", 0.0)) * min(1.0, out["age"] / 16)
        out["height_cm"] = round(typical_height_cm(out["age"], out["female"]) + extra, 1)
        assumed.append(f"height: {out['height_cm']:g} cm, the median for that age and sex"
                       + (f" and {species}" if extra else ""))
    build = str(raw.get("build") or "").strip().lower()
    if build and build not in BUILDS:
        raise CharacterError(f"character.build must be one of {', '.join(BUILDS)}, not {build!r}")
    if not build and raw.get("muscle") is None and raw.get("weight") is None:
        build = kind.get("build") if out["age"] >= 14 else None
        assumed.append(f"build: {build or 'average'}" + (f" (a {species}'s)" if build else ""))
    out["build"] = build or "average"
    muscle, weight = BUILDS[out["build"]]
    out["muscle"] = _num(raw, "muscle", 0.0, 1.0) if raw.get("muscle") is not None else muscle
    out["weight"] = _num(raw, "weight", 0.0, 1.0) if raw.get("weight") is not None else weight
    out["proportions"] = _num(raw, "proportions", 0.0, 1.0) if raw.get("proportions") is not None else 0.5
    seed = _seed(out["age"], out["female"], out["build"], str(raw.get("look") or ""))
    out["ancestry"] = _ancestry(raw, assumed, seed)
    main = _main_ancestry(out["ancestry"])
    if raw.get("skin"):
        out["skin"] = _hex(raw["skin"], "character.skin")
    else:
        tones = kind.get("skin") or SKIN_RANGE[main]
        out["skin"] = tones[_seed(seed, "skin") % len(tones)]
        assumed.append(f"skin tone {out['skin']}" + (f" (a {species}'s)" if kind.get("skin") else ""))
    out["eyes"] = _hex(raw["eyes"], "character.eyes") if raw.get("eyes") else kind.get("eyes") or EYES[main]
    style = str(raw.get("style") or "realistic").strip().lower()
    if style not in STYLES:
        raise CharacterError(f"character.style must be one of {', '.join(STYLES)}, not {style!r}")
    out["style"] = style
    out["look"] = str(raw.get("look") or "").strip()[:600]  # hair, clothes, face in words
    if out["age"] < 3 and out["build"] in ("athletic", "muscular"):
        raise CharacterError(f"character.build {out['build']!r} does not fit a {out['age']:g}-year-old: "
                             "use slim, average or chubby")
    out.update(clean_look(raw, out, assumed))
    from . import clips as clip_lib
    try:
        out["clips"] = clip_lib.clean(raw.get("clips"))
    except clip_lib.ClipError as exc:
        raise CharacterError(str(exc)) from None
    if raw.get("clips") in (None, "", "default") and out["clips"]:
        assumed.append(f"clips: the everyday set ({len(out['clips'])})")
    return out, assumed


STYLES_FILE = config.PACKAGE / "character_styles.yaml"


@functools.lru_cache(maxsize=1)
def _styles():
    import yaml
    return yaml.safe_load(STYLES_FILE.read_text(encoding="utf-8")) or {}


def style(name):
    """A drawing style's profile (character_styles.yaml): proportions, face, shading, outline,
    saturation, hair volume."""
    return _styles().get(name) or _styles()["realistic"]


# what the weight slider alone leaves out of a heavy build: the belly and the waist of a real heavy
# man or woman (a heavy man's waist is about 115 cm; the weight slider at its top gives 96)
BUILD_SHAPE = {"heavy": {"measure-waist-circ-decr-incr": 0.8, "stomach-pregnant-decr-incr": 0.35,
                         "torso-scale-depth-decr-incr": 0.25},
               "chubby": {"measure-waist-circ-decr-incr": 0.45, "stomach-pregnant-decr-incr": 0.2},
               "stocky": {"measure-waist-circ-decr-incr": 0.3, "torso-scale-depth-decr-incr": 0.15}}
# a grown woman's figure, which the slim builds and the drawn styles' big heads otherwise lose (a
# 17-year-old in a dress read as a child): a narrower waist, fuller hips and bust
FIGURE = {"measure-waist-circ-decr-incr": -0.2, "measure-hips-circ-decr-incr": 0.3, "measure-bust-circ-decr-incr": 0.25}


def body(sheet):
    """The body model's sliders for a cleaned sheet (bpy_lib.character_body.coefficients), with the
    style's proportions and face sliders, the build's shape and a grown woman's figure added to the
    sheet's own."""
    prof = style(sheet.get("style", "realistic"))
    local = dict(prof.get("face") or {})
    if prof.get("shading", "pbr") == "pbr" and sheet["age"] >= 16 and sheet["female"] < 0.35:
        # the body model's average face is soft and full-lipped: a grown man's starts leaner, with
        # thinner lips and more bone to it. A slider the sheet sets itself is the sheet's alone.
        for k, v in MALE_FACE.items():
            if k not in (sheet.get("face") or {}):
                local[k] = v
    # the species' face and body, as strong on a child as its face is grown (a young elf's ears are pointed too)
    for k, v in (SPECIES.get(sheet.get("species") or "human", {}).get("face") or {}).items():
        local[k] = max(-1.0, min(1.0, local.get(k, 0.0) + v))
    for k, v in BUILD_SHAPE.get(sheet.get("build"), {}).items():
        local[k] = local.get(k, 0.0) + v * (1.0 if sheet["age"] >= 16 else 0.5)
    grown = min(1.0, max(0.0, (sheet["age"] - 13) / 5)) * max(0.0, (float(sheet.get("female", 0.5)) - 0.5) * 2)
    if grown > 0:
        for k, v in FIGURE.items():
            local[k] = local.get(k, 0.0) + v * grown
    for k, v in (sheet.get("face") or {}).items():
        local[k] = max(-1.0, min(1.0, local.get(k, 0.0) + v))
    return {"age": sheet["age"], "female": sheet["female"], "muscle": sheet["muscle"], "weight": sheet["weight"],
            "proportions": sheet["proportions"], "height_cm": sheet["height_cm"], **sheet["ancestry"],
            "local": local, "style_proportions": proportions(sheet),
            "over": dict(SPECIES.get(sheet.get("species") or "human", {}).get("over") or {}),
            "features": dict(SPECIES.get(sheet.get("species") or "human", {}).get("features") or {})}


def _saturate(hex_colour, amount):
    import colorsys
    r, g, b = (int(hex_colour[i:i + 2], 16) / 255 for i in (1, 3, 5))
    h, lum, s = colorsys.rgb_to_hls(r, g, b)
    r, g, b = colorsys.hls_to_rgb(h, lum, max(0.0, min(1.0, s * amount)))
    return "#" + "".join(f"{round(x * 255):02x}" for x in (r, g, b))


def look(sheet):
    """What Blender dresses the character in: the sheet's look with the style's colours and hair
    volume, and how it is shaded."""
    prof = style(sheet.get("style", "realistic"))
    sat = float(prof.get("saturation", 1.0))
    paint = (lambda c: _saturate(c, sat)) if sat != 1.0 else (lambda c: c)
    kind = SPECIES.get(sheet.get("species") or "human", {})
    return {"outfit": [{**g, "colour": paint(g["colour"])} for g in sheet.get("outfit") or []],
            "hair": {**sheet["hair"], "colour": paint(sheet["hair"]["colour"]),
                     "volume": float(prof.get("hair_volume", 1.0))} if sheet.get("hair") else None,
            "brows": sheet.get("brows"), "accessories": sheet.get("accessories") or [],
            "skin": sheet["skin"], "eyes": sheet["eyes"],  # a drawn style keeps the skin's true tone
            "shading": prof.get("shading", "pbr"), "outline": float(prof.get("outline", 0) or 0),
            "iris_deg": float(prof.get("iris_deg", 30)), "glint": bool(prof.get("glint", False)),
            "species": sheet.get("species") or "human", "skin_look": dict(kind.get("skin_look") or {}),
            "tusks": bool(kind.get("tusks")), "hide_body": bool(kind.get("hide_body")), "bones": bool(kind.get("bones")),
            "pieces": list(sheet.get("pieces") or []), **({"beast": beast(sheet)} if kind.get("beast") else {})}


def beast(sheet):
    """A beast-headed species' own head for bpy_lib.beast_kit (None for the others): the creature path's
    designed head laid out in cranium radii about the end of the neck, facing -Y and tilted down."""
    spec = SPECIES.get(sheet.get("species") or "human", {}).get("beast")
    if not spec:
        return None
    from . import creature
    made, _ = creature.clean({"type": "monster", "finish": "fur", "head": dict(spec["head"]), "seed": sheet.get("seed", 1)})
    g = creature.Graph(made, "full")
    tilt = math.radians(float(spec.get("tilt", 0)))
    F = [0.0, -math.cos(tilt), -math.sin(tilt)]
    U = [0.0, -math.sin(tilt), math.cos(tilt)]
    creature._head(g, [0.0, 0.0, 0.0], F, U, 1.0, None)
    _bones, prims = g.result(1.0)
    return {"prims": prims, "forward": F, "up": U, "cranium": spec["cranium"], "lift": spec.get("lift", 0.15),
            "ahead": spec.get("ahead", 0.1), "seed": int(sheet.get("seed", 1) or 1) % 100000}


def key(sheet):
    """A short id of exactly this character: the same sheet always gives the same key."""
    keep = {k: v for k, v in sheet.items() if k != "name"}
    return hashlib.sha1(json.dumps(keep, sort_keys=True).encode()).hexdigest()[:12]


def age_words(age):
    if age < 1:
        return f"{round(age * 12)}-month-old"
    return f"{age:g}-year-old"


def who(sheet):
    """The person in a few words: "a 30-year-old man", "an 8-year-old girl", "a 6-month-old baby"."""
    age, sex = sheet["age"], sheet["sex"]
    if age < 2:
        noun = "baby"
    elif age < 13:
        noun = {"female": "girl", "male": "boy"}.get(sex, "child")
    elif age < 18:
        noun = {"female": "teenage girl", "male": "teenage boy"}.get(sex, "teenager")
    else:
        noun = {"female": "woman", "male": "man"}.get(sex, "person")
    species = sheet.get("species") or "human"
    if species == "robot":
        noun = {"female": "female robot", "male": "male robot"}.get(sex, "robot") if age >= 13 else "child robot"
    elif species != "human":
        noun = f"{species} {noun}"
    words = age_words(age)
    article = "an" if words[0] in "8" or words.startswith(("11-", "18-")) else "a"
    return f"{article} {words} {noun}"


def describe(sheet):
    """One line: who, how tall, what build, what style."""
    build = "" if sheet["build"] == "average" else f", {sheet['build']}"
    return f"{who(sheet)}, {sheet['height_cm']:g} cm{build}, {sheet['style']}"


def catalogue():
    """What a character sheet takes, for the designer agent and GET /v1/characters."""
    return {
        "name": {"type": "text", "about": "a short name for the character"},
        "age": {"unit": "years", "min": AGE_RANGE[0], "max": AGE_RANGE[1], "default": 30,
                "about": "0.5 is a six-month-old baby, 8 a child, 16 a teenager, 80 an old person"},
        "sex": {"choices": ["female", "male", "neutral"], "default": "neutral"},
        "height_cm": {"unit": "cm", "min": HEIGHT_RANGE[0], "max": HEIGHT_RANGE[1],
                      "default": "the median for the age and sex (and species)",
                      "species": {k: list(v["height_range"]) for k, v in SPECIES.items() if v.get("height_range")}},
        "build": {"choices": list(BUILDS), "default": "average"},
        "muscle": {"min": 0, "max": 1, "default": "from build", "about": "0.5 average; overrides build"},
        "weight": {"min": 0, "max": 1, "default": "from build", "about": "0.5 average; overrides build"},
        "proportions": {"min": 0, "max": 1, "default": 0.5, "about": "0 idealised, 1 uncommon"},
        "ancestry": {"choices": list(ANCESTRY), "about": "a name, or shares {african, asian, caucasian}",
                     "default": "one picked for the character (listed in what was filled in)"},
        "skin": {"type": "colour", "default": "a tone from the real range for the ancestry"},
        "eyes": {"type": "colour", "default": "a typical colour for the ancestry"},
        "species": {"choices": list(SPECIES_NAMES), "default": "human",
                    "about": {k: v.get("about", "a person") for k, v in SPECIES.items()}},
        "style": {"choices": list(STYLES), "default": "realistic",
                  "about": {k: style(k).get("about") for k in STYLES}},
        "look": {"type": "text", "about": "hair, clothes and face in words"},
        "outfit": {"about": "[{type, colour, length, closure, details, material}]: one inner top, one outer top, one "
                            "bottom (or a dress or a robe, or a onesie alone), one pair of shoes; and one of each: "
                            "cuirass, pauldrons, greaves, gloves or gauntlets, a cape, a hat or a helmet, a bag",
                   "types": list(GARMENT_TYPES), "slots": dict(GARMENT_KIND),
                   "material": {**{k: list(v) for k, v in MATERIALS.items()},
                                **{k: list(v) for k, v in CLOTH_MATERIALS.items()}},
                   "shoes": {"of": list(SHOE_TYPES), "material": list(SHOE_MATERIALS), "toe_shape": list(TOE_SHAPES),
                             "colours": list(SHOE_COLOURS),
                             "about": "material, toe_shape, sole_colour, accent (the sewn-on panels) and "
                                      "lace_colour are optional: each kind of shoe has its own"},
                   "helmet_details": list(HELMET_DETAILS), "cape_lengths": list(CAPE_LENGTHS),
                   "robe_lengths": list(ROBE_LENGTHS), "boot_lengths": list(BOOT_LENGTHS),
                   "outer": list(OUTER), "lengths": list(SKIRT_LENGTHS),
                   "top_lengths": {"of": list(INNER_TOPS), "choices": list(TOP_LENGTHS), "default": "normal"},
                   "closure": {"of": list(OUTER), "choices": list(CLOSURES), "default": "open (a coat closed)"},
                   "details": {"of": ["leather_jacket"], "choices": list(DETAILS), "default": "biker"},
                   "default": "plain clothes for the age"},
        "hair": {"about": "{style, colour, stubble 0..1 (a beard shadow), beard, moustache}; beard and moustache "
                          "never on a child", "styles": list(HAIR_STYLES), "beards": list(BEARDS),
                 "moustaches": list(MOUSTACHES)},
        "brows": {"about": "{colour, thickness 0..1, arch 0..1}",
                  "default": "the hair's colour; thin for a child, fuller and straighter for a man"},
        "accessories": {"about": "[{type: glasses, shape: round|square, frame: thin|thick, colour}]"},
        "face": {"about": "{slider: -1..1}", "sliders": list(FACE_SLIDERS),
                 "default": "a face for the age and sex with a variation of the person's own"},
        "pieces": {"about": "[{name, about, bone, held, mirror, size_m, triangles, colour, material, grip_colour}]: what "
                            "no garment makes, "
                            "built from scratch by the build team and fixed to one bone: a sword, a staff or a gun "
                            "held in hand_r, a helmet of an unusual shape on head, a robot's plates",
                   "bones": list(PIECE_BONES), "max": MAX_PIECES, "triangles": list(PIECE_TRIANGLES),
                   "material": {"choices": list(PIECE_MATERIALS), "default": "plate for steel words (a sword, a helm), "
                                "else plain"},
                   "grip_colour": "a held piece: the colour of its grip's wrap (default dark-brown leather on a "
                                  "steel piece)"},
        "clips": {"about": '"default" (an everyday set), "all", or a list of clip names from the animation library',
                  "default": "the everyday set", "choices": _clip_names()},
    }


def _clip_names():
    from . import clips as clip_lib
    return clip_lib.available()


def data_root():
    return str(config.ROOT / str(config.get("characters", "data", "assets_cc0/anny_body")))


def cache_dir():
    return str(config.data_dir() / "body_cache")


def available():
    """Whether the body data is on this PC."""
    return (config.ROOT / str(config.get("characters", "data", "assets_cc0/anny_body")) / "3dobjs" / "base.obj").is_file()


def build_step(sheet, clips=None, pieces=None):
    """The Blender step that builds, rigs, colours and animates the character of a cleaned sheet:
    the sheet's library clips moved onto its skeleton, or the rig_test clip when there are none.
    pieces: the built pieces to fix to their bones ([{..., "file"}], pipeline._build_pieces)."""
    from . import clips as clip_lib
    library = sheet.get("clips") or []
    return {"kind": "character", "body": body(sheet), "sheet": sheet, "look": look(sheet), "root": data_root(),
            "cache": cache_dir(), "library": str(clip_lib.library_path()) if library else None,
            "library_clips": list(library), "pieces": list(pieces or []),
            "clips": list(clips or ([] if library else ["rig_test"])), "label": f"build {who(sheet)}"}


def report_step():
    return {"kind": "rig_report", "label": "check the skeleton and the skinning"}
