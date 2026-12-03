"""Route closed ordered results of the current source's attack."""

from . import regex_working_set as re


_TOKEN_THEN_DAMAGE = re.compile(
    r"(?P<token>Create [^,]+ creature tokens?), then it deals X damage to any target, where X is the "
    r"number of (?P<subtypes>[^.]+) you control\.", re.I,
)


def source_attack_declaration_results(binding, body, *, card_name):
    from .attacking_card_entry_templates import attacking_hand_entry_return_result
    from .fixed_public_action_event_bindings import player_attack_threshold_result
    from .fixed_resolution_mana import player_attack_combat_mana_result, source_attack_turn_retained_mana_result
    from .tap_attack_result_templates import tap_attack_result_template

    if attacking_entry_return := attacking_hand_entry_return_result(binding, body):
        return attacking_entry_return, True
    if attack_payment := tap_attack_result_template(binding, body, card_name=card_name):
        return attack_payment, True
    if threshold := player_attack_threshold_result(binding, body, card_name=card_name):
        return threshold, True
    if attack_mana := (source_attack_turn_retained_mana_result(binding, body) or player_attack_combat_mana_result(binding, body)):
        return attack_mana, False
    if ordered_damage := _attack_token_count_damage(binding, body):
        return ordered_damage, True
    return None


def _attack_token_count_damage(binding, body):
    from .token_templates import fixed_token_creation_effect_template
    from ..creature_subtypes import canonical_creature_subtype_surface
    from ..replacement.immutable import thaw_value
    from ..rules.attack_token_count_damage import (
        ATTACK_CONDITION, DAMAGE_MECHANICS, MECHANIC, TEMPLATE, result_effect, token_subtype,
    )
    from ..rules.qualified_entry_effects import entry_subtype_damage_target_schema

    if ((binding.event.value, binding.active_zone) != ("creature.attacks", "battlefield")
            or thaw_value(binding.event_condition) != ATTACK_CONDITION or body != binding.body):
        return None
    match = _TOKEN_THEN_DAMAGE.fullmatch(body)
    if match is None:
        return None
    subtype = canonical_creature_subtype_surface(match["subtypes"])
    compiled = fixed_token_creation_effect_template(match["token"] + ".")
    if subtype is None or compiled is None:
        return None
    _, effects, schema, mechanics = compiled.compiled()
    if schema is not None or len(effects) != 1 or token_subtype(effects[0]) != subtype:
        return None
    return (TEMPLATE, (*effects, result_effect(subtype)), entry_subtype_damage_target_schema(),
            (*mechanics, *DAMAGE_MECHANICS, MECHANIC))
