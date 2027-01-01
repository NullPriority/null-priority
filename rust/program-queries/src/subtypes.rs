//! Pinned subtype vocabulary shared by authored programs and live evaluation.

// Regenerate against the pinned CR 205.3m and quorune/creature_subtypes.py.
pub const CREATURE_SUBTYPES: &[&str] = &[
    "advisor",
    "aenar",
    "aetherborn",
    "alien",
    "ally",
    "andorian",
    "android",
    "angel",
    "antelope",
    "ape",
    "archer",
    "archon",
    "armadillo",
    "army",
    "artificer",
    "assassin",
    "assembly-worker",
    "astartes",
    "atog",
    "aurochs",
    "avatar",
    "azra",
    "badger",
    "bajoran",
    "balloon",
    "barbarian",
    "bard",
    "basilisk",
    "bat",
    "bear",
    "beast",
    "beaver",
    "beeble",
    "beholder",
    "berserker",
    "betazoid",
    "bird",
    "bison",
    "blinkmoth",
    "boar",
    "bolian",
    "borg",
    "brikar",
    "bringer",
    "brushwagg",
    "c'tan",
    "caitian",
    "camarid",
    "camel",
    "capybara",
    "cardassian",
    "caribou",
    "carrier",
    "cat",
    "centaur",
    "child",
    "chimera",
    "citizen",
    "cleric",
    "clown",
    "cockatrice",
    "construct",
    "coward",
    "coyote",
    "crab",
    "crocodile",
    "custodes",
    "cyberman",
    "cyclops",
    "dalek",
    "dauthi",
    "demigod",
    "demon",
    "denobulan",
    "deserter",
    "detective",
    "devil",
    "dinosaur",
    "djinn",
    "doctor",
    "dog",
    "dragon",
    "drake",
    "dreadnought",
    "drix",
    "drone",
    "druid",
    "dryad",
    "dwarf",
    "echidna",
    "edosian",
    "efreet",
    "egg",
    "el-aurian",
    "elder",
    "eldrazi",
    "elemental",
    "elephant",
    "elf",
    "elk",
    "employee",
    "eternal",
    "excalbian",
    "eye",
    "faerie",
    "ferengi",
    "ferret",
    "fish",
    "flagbearer",
    "fox",
    "fractal",
    "frog",
    "fungus",
    "gamer",
    "gamma",
    "gargoyle",
    "germ",
    "giant",
    "giraffe",
    "gith",
    "glimmer",
    "gnoll",
    "gnome",
    "goat",
    "goblin",
    "god",
    "golem",
    "gorgon",
    "gorn",
    "graveborn",
    "gremlin",
    "griffin",
    "guest",
    "hag",
    "halfling",
    "hamster",
    "harpy",
    "hedgehog",
    "hellion",
    "hero",
    "hippo",
    "hippogriff",
    "hirogen",
    "homarid",
    "homunculus",
    "horror",
    "horse",
    "human",
    "hydra",
    "hyena",
    "illusion",
    "illyrian",
    "imp",
    "incarnation",
    "inhuman",
    "inkling",
    "inquisitor",
    "insect",
    "jackal",
    "jellyfish",
    "jem'hadar",
    "juggernaut",
    "kangaroo",
    "kavu",
    "kelpien",
    "kirin",
    "kithkin",
    "klingon",
    "knight",
    "kobold",
    "kor",
    "kraken",
    "kree",
    "kwejian",
    "lamia",
    "lammasu",
    "lanthanite",
    "leech",
    "lemur",
    "leviathan",
    "lhurgoyf",
    "licid",
    "lizard",
    "llama",
    "lobster",
    "manticore",
    "masticore",
    "medusan",
    "melkotian",
    "mercenary",
    "merfolk",
    "metathran",
    "minion",
    "minotaur",
    "mite",
    "mole",
    "monger",
    "mongoose",
    "monk",
    "monkey",
    "moogle",
    "moonfolk",
    "mount",
    "mouse",
    "mutant",
    "myr",
    "mystic",
    "na'kuhl",
    "nautilus",
    "necron",
    "nephilim",
    "nightmare",
    "nightstalker",
    "ninja",
    "noble",
    "noggle",
    "nomad",
    "nymph",
    "ocampa",
    "octopus",
    "officer",
    "ogre",
    "ooze",
    "orb",
    "orc",
    "orgg",
    "orion",
    "otter",
    "ouphe",
    "ox",
    "oyster",
    "pangolin",
    "peasant",
    "pegasus",
    "pentavite",
    "performer",
    "pest",
    "phelddagrif",
    "phoenix",
    "phyrexian",
    "pilot",
    "pincher",
    "pirate",
    "plant",
    "platypus",
    "porcupine",
    "possum",
    "praetor",
    "primarch",
    "prism",
    "processor",
    "q",
    "qu",
    "rabbit",
    "raccoon",
    "ranger",
    "rat",
    "rebel",
    "reflection",
    "rhino",
    "rigger",
    "robot",
    "rogue",
    "romulan",
    "sable",
    "salamander",
    "samurai",
    "sand",
    "saproling",
    "satyr",
    "scarecrow",
    "scientist",
    "scion",
    "scorpion",
    "scout",
    "sculpture",
    "seal",
    "serf",
    "serpent",
    "servo",
    "shade",
    "shaman",
    "shapeshifter",
    "shark",
    "sheep",
    "shi'ar",
    "siren",
    "skeleton",
    "skrull",
    "skunk",
    "slith",
    "sliver",
    "sloth",
    "slug",
    "snail",
    "snake",
    "soldier",
    "soltari",
    "sorcerer",
    "spawn",
    "specter",
    "spellshaper",
    "sphinx",
    "spider",
    "spike",
    "spirit",
    "splinter",
    "sponge",
    "spy",
    "squid",
    "squirrel",
    "starfish",
    "surrakar",
    "survivor",
    "symbiote",
    "synth",
    "talaxian",
    "talosian",
    "tamarian",
    "tellarite",
    "tentacle",
    "tetravite",
    "thalakos",
    "tholian",
    "thopter",
    "thrull",
    "tiefling",
    "time lord",
    "tosk",
    "toy",
    "treefolk",
    "tribble",
    "trill",
    "trilobite",
    "triskelavite",
    "troll",
    "turtle",
    "tyranid",
    "unicorn",
    "utrom",
    "vampire",
    "varmint",
    "vau-n'akat",
    "vedalken",
    "villain",
    "volver",
    "vorta",
    "vulcan",
    "wall",
    "walrus",
    "warlock",
    "warrior",
    "weasel",
    "weird",
    "werewolf",
    "whale",
    "wizard",
    "wolf",
    "wolverine",
    "wombat",
    "worm",
    "wraith",
    "wurm",
    "xindi",
    "yeti",
    "zombie",
    "zubera",
];

/// True for closed CR 205.3i land subtypes (basic and nonbasic).
pub fn is_land_subtype(subtype: &str) -> bool {
    let lower = subtype.trim().to_ascii_lowercase();
    matches!(
        lower.as_str(),
        "plains"
            | "island"
            | "swamp"
            | "mountain"
            | "forest"
            | "desert"
            | "gate"
            | "lair"
            | "locus"
            | "mine"
            | "power-plant"
            | "sphere"
            | "tower"
            | "urza's"
            | "cave"
            | "town"
            | "planet"
    )
}

/// A type-set effect grants precisely the pinned creature subtypes.
/// Unknown subtypes must not match by omission from a noncreature list.
pub fn is_creature_subtype(subtype: &str) -> bool {
    CREATURE_SUBTYPES
        .binary_search(&subtype.to_ascii_lowercase().as_str())
        .is_ok()
}

pub fn is_enchantment_subtype(subtype: &str) -> bool {
    matches!(
        subtype.trim().to_ascii_lowercase().as_str(),
        "aura"
            | "saga"
            | "curse"
            | "shrine"
            | "rune"
            | "cartouche"
            | "case"
            | "class"
            | "role"
            | "room"
            | "background"
    )
}

/// True for closed CR 205.3 non-creature subtypes that Changeling never grants.
pub fn is_non_creature_subtype(subtype: &str) -> bool {
    if is_land_subtype(subtype) || is_enchantment_subtype(subtype) {
        return true;
    }
    let lower = subtype.trim().to_ascii_lowercase();
    matches!(
        lower.as_str(),
        // Artifact subtypes (CR 205.3g)
        |"equipment"| "fortification"
            | "vehicle"
            | "treasure"
            | "clue"
            | "food"
            | "blood"
            | "map"
            | "powerstone"
            | "vibranium"
            | "gold"
            | "junk"
            | "contraption"
            | "attraction"
            | "bobblehead"
            | "spacecraft"
            | "incubator"
            | "shard"
            // Spell subtypes (CR 205.3k)
            | "arcane"
            | "lesson"
            | "trap"
            | "adventure"
            | "omen"
            // Battle subtypes (CR 205.3p)
            | "siege"
    )
}

pub fn is_known_creature_subtype(chosen: &str) -> bool {
    CREATURE_SUBTYPES
        .iter()
        .any(|value| value.eq_ignore_ascii_case(chosen))
}

/// A complete ordered expansion of CR 205.3m, matching the existing
/// creature-type choice domain. Omitted, duplicate and foreign entries fail.
pub fn complete_creature_subtype_sequence<'a>(names: impl Iterator<Item = &'a str>) -> bool {
    names
        .map(str::to_ascii_lowercase)
        .eq(CREATURE_SUBTYPES.iter().copied())
}
