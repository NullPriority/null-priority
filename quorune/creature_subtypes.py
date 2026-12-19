from __future__ import annotations

from functools import lru_cache


# Canonical CR 205.3m vocabulary. The rule-index pin and the reviewed set
# fingerprint are checked by the source assurance tests.
_PINNED_CREATURE_SUBTYPES = """
advisor|aenar|aetherborn|alien|ally|andorian|android|angel|antelope|ape|archer|
archon|armadillo|army|artificer|assassin|assembly-worker|astartes|atog|aurochs|
avatar|azra|badger|bajoran|balloon|barbarian|bard|basilisk|bat|bear|beast|
beaver|beeble|beholder|berserker|betazoid|bird|bison|blinkmoth|boar|bolian|
borg|brikar|bringer|brushwagg|c'tan|caitian|camarid|camel|capybara|cardassian|
caribou|carrier|cat|centaur|child|chimera|citizen|cleric|clown|cockatrice|
construct|coward|coyote|crab|crocodile|custodes|cyberman|cyclops|dalek|dauthi|
demigod|demon|denobulan|deserter|detective|devil|dinosaur|djinn|doctor|dog|
dragon|drake|dreadnought|drix|drone|druid|dryad|dwarf|echidna|edosian|efreet|
egg|el-aurian|elder|eldrazi|elemental|elephant|elf|elk|employee|eternal|
excalbian|eye|faerie|ferengi|ferret|fish|flagbearer|fox|fractal|frog|fungus|
gamer|gamma|gargoyle|germ|giant|giraffe|gith|glimmer|gnoll|gnome|goat|goblin|
god|golem|gorgon|gorn|graveborn|gremlin|griffin|guest|hag|halfling|hamster|
harpy|hedgehog|hellion|hero|hippo|hippogriff|hirogen|homarid|homunculus|horror|
horse|human|hydra|hyena|illusion|illyrian|imp|incarnation|inhuman|inkling|
inquisitor|insect|jackal|jellyfish|jem'hadar|juggernaut|kangaroo|kavu|kelpien|
kirin|kithkin|klingon|knight|kobold|kor|kraken|kree|kwejian|lamia|lammasu|
lanthanite|leech|lemur|leviathan|lhurgoyf|licid|lizard|llama|lobster|manticore|
masticore|medusan|melkotian|mercenary|merfolk|metathran|minion|minotaur|mite|
mole|monger|mongoose|monk|monkey|moogle|moonfolk|mount|mouse|mutant|myr|mystic|
na'kuhl|nautilus|necron|nephilim|nightmare|nightstalker|ninja|noble|noggle|
nomad|nymph|ocampa|octopus|officer|ogre|ooze|orb|orc|orgg|orion|otter|ouphe|ox|
oyster|pangolin|peasant|pegasus|pentavite|performer|pest|phelddagrif|phoenix|
phyrexian|pilot|pincher|pirate|plant|platypus|porcupine|possum|praetor|
primarch|prism|processor|q|qu|rabbit|raccoon|ranger|rat|rebel|reflection|rhino|
rigger|robot|rogue|romulan|sable|salamander|samurai|sand|saproling|satyr|
scarecrow|scientist|scion|scorpion|scout|sculpture|seal|serf|serpent|servo|
shade|shaman|shapeshifter|shark|sheep|shi'ar|siren|skeleton|skrull|skunk|slith|
sliver|sloth|slug|snail|snake|soldier|soltari|sorcerer|spawn|specter|
spellshaper|sphinx|spider|spike|spirit|splinter|sponge|spy|squid|squirrel|
starfish|surrakar|survivor|symbiote|synth|talaxian|talosian|tamarian|tellarite|
tentacle|tetravite|thalakos|tholian|thopter|thrull|tiefling|time lord|tosk|toy|
treefolk|tribble|trill|trilobite|triskelavite|troll|turtle|tyranid|unicorn|
utrom|vampire|varmint|vau-n'akat|vedalken|villain|volver|vorta|vulcan|wall|
walrus|warlock|warrior|weasel|weird|werewolf|whale|wizard|wolf|wolverine|
wombat|worm|wraith|wurm|xindi|yeti|zombie|zubera
"""

CREATURE_SUBTYPES = frozenset(
    value.strip()
    for value in _PINNED_CREATURE_SUBTYPES.replace("\n", "").split("|")
    if value.strip()
)
CREATURE_SUBTYPE_RULE_REFERENCE = "205.3m"
CREATURE_SUBTYPE_SNAPSHOT = "2026-11-06"

_IRREGULAR_CREATURE_PLURALS = dict(
    value.split(":", 1)
    for value in (
        "aetherborn:aetherborn|allies:ally|dwarves:dwarf|elves:elf|"
        "faeries:faerie|heroes:hero|kithkin:kithkin|merfolk:merfolk|"
        "mice:mouse|myr:myr|octopuses:octopus|oxen:ox|pegasi:pegasus|"
        "phyrexians:phyrexian|treefolk:treefolk|"
        "wolves:wolf|werewolves:werewolf"
    ).split("|")
)


def canonical_creature_subtype(value: str) -> str | None:
    """Return one pinned creature subtype, or ``None`` if unsupported."""

    if type(value) is not str:
        return None
    return _normalized_subtype(value)


def _subtype_key(value: str) -> str:
    # U+FFFD marks lost data and cannot identify the original punctuation.
    return " ".join(value.casefold().replace("’", "'").split())


@lru_cache(maxsize=1024)
def _normalized_subtype(value: str) -> str | None:
    normalized = _subtype_key(value)
    return normalized if normalized in CREATURE_SUBTYPES else None


def canonical_creature_subtype_surface(value: str) -> str | None:
    """Resolve one pinned subtype from a supported singular or plural surface."""

    if type(value) is not str:
        return None
    normalized = _subtype_key(value)
    if normalized in CREATURE_SUBTYPES:
        return normalized
    if normalized in _IRREGULAR_CREATURE_PLURALS:
        return canonical_creature_subtype(
            _IRREGULAR_CREATURE_PLURALS[normalized]
        )
    if (
        normalized.endswith("s")
        and not normalized.endswith("ss")
        and len(normalized) > 2
    ):
        return canonical_creature_subtype(normalized[:-1])
    return None


__all__ = [
    "CREATURE_SUBTYPES",
    "CREATURE_SUBTYPE_RULE_REFERENCE",
    "CREATURE_SUBTYPE_SNAPSHOT",
    "canonical_creature_subtype",
    "canonical_creature_subtype_surface",
]
