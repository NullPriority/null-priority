"""Lower the exact equal-X, up-to-three-target legendary sorcery body."""

from . import regex_working_set as re
from ..rules.announced_three_target_damage import effect, target_schema
from ..rules.legendary_sorcery import is_legendary_sorcery
from ..rules.source_references import SourceReferenceSpec


def legendary_sorcery_damage_compiler(fallback, *, record, source_name):
    if not is_legendary_sorcery(record.type_line):
        return fallback
    pattern = re.compile(
        rf"{SourceReferenceSpec(source_name).regex_pattern} deals X damage to each of up to three targets\.", re.I,
    )

    def compile_spell(text, **context):
        if pattern.fullmatch(" ".join(text.split())):
            return "legendary-sorcery-announced-x-each-target-v1", (effect(),), target_schema(), (
                "cr-115-targets", "cr-120-damage",
            )
        return fallback(text, **context)

    return compile_spell


OPTIONAL_REANIMATE_DESTROY_TEMPLATE = "legendary-sorcery-optional-reanimate-destroy-v1"
OPTIONAL_REANIMATE_DESTROY_TEXT = (
    "put up to one target creature or planeswalker card from a graveyard onto the battlefield under your control. "
    "destroy up to one target creature or planeswalker."
)
OPTIONAL_REANIMATE_DESTROY_EFFECTS = (
    {"op": "reanimate", "card": "$target_group.clause_0.0", "controller": "$controller", "tapped": False},
    {"op": "destroy_targets", "cards": "$target_group.clause_1", "maximum_targets": 1},
)
OPTIONAL_REANIMATE_DESTROY_SCHEMA = {
    "groups": [
        {
            "id": "clause_0",
            "zones": ["graveyard"],
            "categories": ["card"],
            "owner_relation": "any",
            "types_any": ["creature", "planeswalker"],
            "min": 0,
            "max": 1,
        },
        {
            "id": "clause_1",
            "zones": ["battlefield"],
            "categories": ["permanent"],
            "types_any": ["creature", "planeswalker"],
            "min": 0,
            "max": 1,
        },
    ]
}


def legendary_sorcery_reanimate_destroy_compiler(fallback, *, record):
    if not is_legendary_sorcery(record.type_line):
        return fallback

    def compile_spell(text, **context):
        if " ".join(text.split()).casefold() == OPTIONAL_REANIMATE_DESTROY_TEXT:
            return (
                OPTIONAL_REANIMATE_DESTROY_TEMPLATE,
                tuple(dict(row) for row in OPTIONAL_REANIMATE_DESTROY_EFFECTS),
                {
                    "groups": [dict(group) for group in OPTIONAL_REANIMATE_DESTROY_SCHEMA["groups"]],
                },
                (
                    "fixed-target-reanimation",
                    "destroy",
                    "cr-115-targets",
                    "fixed-homogeneous-target-set",
                    "fixed-effect-clause-sequence",
                ),
            )
        return fallback(text, **context)

    return compile_spell
