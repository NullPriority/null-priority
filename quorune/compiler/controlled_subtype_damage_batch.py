"""Compile complete grouped controlled damage triggers."""

from . import regex_working_set as re
from ..creature_subtypes import canonical_creature_subtype
from ..native_rules import native
from ..rules import combat_opponent_count_draw_discard
from ..rules.controlled_subtype_damage_batch import (
    AMOUNT_REFERENCE, COMBAT_EVENT, COMBAT_MECHANIC, COMBAT_TEMPLATE, COMBAT_VARIANT,
    EVENT, MECHANIC, TEMPLATE, VARIANT, combat_subtype_hand_entry_effect,
    TRAMPLE_BODY, TRAMPLE_EVENT, TRAMPLE_MECHANIC, TRAMPLE_TEMPLATE, TRAMPLE_VARIANT,
    FLYING_EVENT, FLYING_MECHANIC, FLYING_TEMPLATE, FLYING_VARIANT,
    DAMAGED_PLAYER_DESTROY_MECHANIC, DAMAGED_PLAYER_DESTROY_TEMPLATE, DAMAGED_PLAYER_DESTROY_VARIANT,
    damaged_player_destroy_result,
    controlled_combat_player_condition, flying_damage_draw_effect, trample_damage_token_effect,
    controlled_subtype_combat_damage_condition, controlled_subtype_damage_condition,
)
from .oracle_source_text import without_parenthetical_reminder
from .token_templates import fixed_token_creation_effect_template


_PATTERN = re.compile(
    r"Whenever one or more (?P<subtype>[A-Za-z'’ -]+?)s you control deal damage to your opponents, "
    r"(?P<body>you create a Treasure token for each opponent dealt damage\.)",
    re.I,
)


_COMBAT_HAND_ENTRY = re.compile(
    r"Whenever one or more (?P<subtype>[A-Za-z'’ -]+?)s you control deal combat damage to a player, "
    r"(?P<body>you may put a permanent card with mana value less than or equal to that damage "
    r"from your hand onto the battlefield\.)",
    re.I,
)


_TRAMPLE_TOKEN = re.compile(
    r"Whenever one or more creatures you control with trample deal combat damage to a player, "
    rf"(?P<body>{re.escape(TRAMPLE_BODY)})",
    re.I,
)


_FLYING_DRAW = re.compile(
    r"Whenever one or more creatures you control with flying deal combat damage to a player, "
    r"(?P<body>draw a card\.)", re.I,
)


def _combat_binding_parts(material):
    if native.DamageEventBindings.is_controlled_zombie_combat_opponents_draw_discard_text(material):
        loot = combat_opponent_count_draw_discard
        return loot.EVENT, loot.TEMPLATE, material.split(",", 1)[1].strip(), loot.TEMPLATE, loot.MECHANIC, loot.condition()
    if material.casefold().startswith("whenever one or more cats you control"):
        from ..native_rules import native as _native_rules_mod
        EventPlayerTargets = _native_rules_mod.EventPlayerTargets

        if body := EventPlayerTargets.grouped_cat_damage_destroy_text(material):
            return (COMBAT_EVENT, DAMAGED_PLAYER_DESTROY_VARIANT, body, DAMAGED_PLAYER_DESTROY_TEMPLATE,
                    COMBAT_MECHANIC, controlled_subtype_combat_damage_condition("cat"))
    if flying := _FLYING_DRAW.fullmatch(material):
        return (FLYING_EVENT, FLYING_VARIANT, flying["body"], FLYING_TEMPLATE, FLYING_MECHANIC,
                controlled_combat_player_condition())
    if trample := _TRAMPLE_TOKEN.fullmatch(material):
        return (TRAMPLE_EVENT, TRAMPLE_VARIANT, trample["body"], TRAMPLE_TEMPLATE, TRAMPLE_MECHANIC,
                controlled_combat_player_condition())
    match = _COMBAT_HAND_ENTRY.fullmatch(material)
    subtype = canonical_creature_subtype(match["subtype"]) if match else None
    if subtype is None:
        return None
    return (COMBAT_EVENT, COMBAT_VARIANT, match["body"], COMBAT_TEMPLATE, COMBAT_MECHANIC,
            controlled_subtype_combat_damage_condition(subtype))


def controlled_subtype_damage_binding_parts(text):
    material = " ".join(without_parenthetical_reminder(text).split())
    match = _PATTERN.fullmatch(material)
    if match is None:
        return _combat_binding_parts(material)
    subtype = canonical_creature_subtype(match["subtype"])
    if subtype is None:
        return None
    return EVENT, VARIANT, match["body"], TEMPLATE, MECHANIC, controlled_subtype_damage_condition(subtype)


def controlled_subtype_damage_result(binding, body):
    loot = combat_opponent_count_draw_discard
    if (binding.event.value, binding.variant, binding.active_zone, body) == (
        loot.EVENT, loot.TEMPLATE, "battlefield", binding.body,
    ):
        return (loot.TEMPLATE, (loot.effect(),), None, (loot.MECHANIC,)), False
    if (binding.event.value, binding.variant, binding.active_zone) == (COMBAT_EVENT, DAMAGED_PLAYER_DESTROY_VARIANT, "battlefield"):
        if body != binding.body:
            return None
        from .fixed_homogeneous_target_sets import FIXED_HOMOGENEOUS_TARGET_SET_MECHANIC

        effect, target_schema = damaged_player_destroy_result()
        return (DAMAGED_PLAYER_DESTROY_TEMPLATE, (effect,), target_schema,
                (COMBAT_MECHANIC, DAMAGED_PLAYER_DESTROY_MECHANIC, FIXED_HOMOGENEOUS_TARGET_SET_MECHANIC,
                 "destroy", "cr-115-targets")), True
    if (binding.event.value, binding.variant, binding.active_zone) == (FLYING_EVENT, FLYING_VARIANT, "battlefield"):
        if body != binding.body:
            return None
        return (FLYING_TEMPLATE, (flying_damage_draw_effect(),), None, (FLYING_MECHANIC,)), False
    if (binding.event.value, binding.variant, binding.active_zone) == (TRAMPLE_EVENT, TRAMPLE_VARIANT, "battlefield"):
        if body != binding.body:
            return None
        return (TRAMPLE_TEMPLATE, (trample_damage_token_effect(),), None,
                (TRAMPLE_MECHANIC, "cr-111-tokens", "trample")), False
    if (binding.event.value, binding.variant, binding.active_zone) == (COMBAT_EVENT, COMBAT_VARIANT, "battlefield"):
        if body != binding.body:
            return None
        return (COMBAT_TEMPLATE, (combat_subtype_hand_entry_effect(),), None, (COMBAT_MECHANIC,)), False
    if (binding.event.value != EVENT or binding.variant != VARIANT or binding.active_zone != "battlefield"
            or body.casefold() != "you create a treasure token for each opponent dealt damage."):
        return None
    template = fixed_token_creation_effect_template("Create a Treasure token.")
    if template is None:
        return None
    return (TEMPLATE, ({**template.effect, "quantity": AMOUNT_REFERENCE},), None, template.mechanics), False
