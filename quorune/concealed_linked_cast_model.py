"""Closed paired instructions for a private combat damage exile and cast."""

from collections.abc import Mapping


CONCEALED_CAPABILITY = "trigger.combat_damage_player.exile_top_two_face_down_cast_hero_or_noncreature_free"
REQUIRED = (
    CONCEALED_CAPABILITY, "trigger.event.normalized_damage", "trigger.effect.fixed_event",
    "trigger.placement.apnap", "zone.change.destination_replacement",
    "zone.exile.linked_ability_pair", "zone.exile.fixed_top_resolving_cast",
)
TEMPLATE = "combat-private-linked-spell-cast-v1"
EXILE = "exile_private_linked_library_pair"
OFFER = "offer_one_concealed_linked_spell"
PAIR = "combat-private-library-spell-pool-v1"


def exile_effect(player="$controller"):
    return {"op": EXILE, "schema_version": 1, "player": player, "count": 2, "ability_pair": PAIR}


def cast_effect(player="$controller"):
    return {"op": OFFER, "schema_version": 1, "player": player, "ability_pair": PAIR,
            "subtype_or_noncreature": "Hero", "payment": "free"}


def validate_exile(effect, *, actor="$controller"):
    if (not isinstance(effect, Mapping) or type(effect.get("schema_version")) is not int
            or type(effect.get("count")) is not int or effect != exile_effect(actor)):
        raise ValueError("Expected the exact linked private top two exile")


def validate_offer(effect, *, actor):
    if (type(actor) is not str or not actor or type(effect.get("schema_version")) is not int
            or effect != cast_effect(actor)):
        raise ValueError("Expected one free linked Hero or noncreature spell")
