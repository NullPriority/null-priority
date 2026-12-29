"""Route closed ordered results of the current source's attack."""

from . import regex_working_set as re


_TOKEN_THEN_DAMAGE = re.compile(
    r"(?P<token>Create [^,]+ creature tokens?), then it deals X damage to any target, where X is the "
    r"number of (?P<subtypes>[^.]+) you control\.", re.I,
)


def source_attack_declaration_results(binding, body, *, card_name):
    from .fixed_public_action_event_bindings import player_attack_threshold_result
    from .fixed_resolution_mana import player_attack_combat_mana_result, source_attack_turn_retained_mana_result
    from .tap_attack_result_templates import tap_attack_result_template

    if attack_payment := tap_attack_result_template(binding, body, card_name=card_name):
        return attack_payment, True
    if threshold := player_attack_threshold_result(binding, body, card_name=card_name):
        return threshold, True
    if attack_mana := (source_attack_turn_retained_mana_result(binding, body) or player_attack_combat_mana_result(binding, body)):
        return attack_mana, False
    if bonus := _paid_combat_bonus(binding, body):
        return bonus, True
    from ..replacement.immutable import thaw_value
    from ..rules.attack_token_count_damage import ATTACK_CONDITION

    if ((binding.event.value, binding.active_zone) != ("creature.attacks", "battlefield")
            or thaw_value(binding.event_condition) != ATTACK_CONDITION or body != binding.body):
        return None
    if boost := _energy_attack_boost(binding, body):
        return boost, True
    if damage := _source_attack_treasure_damage(body, card_name=card_name):
        return damage, False
    if ordered_damage := _attack_token_count_damage(body):
        return ordered_damage, True
    return None


def _paid_combat_bonus(binding, body):
    if (binding.active_zone != "battlefield" or body != binding.body
            or binding.variant not in {"source_attacks", "combat on your turn"}
            or not re.fullmatch(
                r"You may pay \{E\}\. If you do, another target (?:attacking creature|creature you control) "
                r"gets \+1/\+0 and gains (?:menace|haste) until end of turn\.", body, re.I,
            )):
        return None
    from ..rules.target_characteristic_sets import combat_bonus_trigger
    from .fixed_effect_payment_templates import fixed_effect_payment_template
    from .fixed_target_effect_sequences import fixed_target_characteristics_effect_template
    from .target_characteristic_sets import target_characteristic_set_result

    def paid_result(text):
        template = fixed_target_characteristics_effect_template(text, extended=True)
        compiled = target_characteristic_set_result(template, "one")
        if compiled and combat_bonus_trigger(compiled[1][0], compiled[2]) == (
            binding.event.value, binding.event_condition,
        ):
            return compiled
        return None, (), None, ()

    return fixed_effect_payment_template(body, compile_effect=paid_result, source_is_permanent=True)


def _energy_attack_boost(binding, body):
    """Bind the paid pronoun to the attacking incarnation, never a target or a new object."""
    if binding.variant != "source_attacks" or not re.match(r"You may pay (?:\{E\})+\. If you do, it gets ", body, re.I):
        return None
    from .fixed_effect_payment_templates import fixed_effect_payment_template
    from .fixed_target_effect_sequences import fixed_source_characteristics_effect_template
    from .source_self_effect_templates import normalized_source_result_body

    def paid_result(text):
        normalized = normalized_source_result_body(text)
        result = normalized and fixed_source_characteristics_effect_template(
            normalized, source_is_permanent=True, source_card_types=("creature",),
        )
        return result.compiled() if result else (None, (), None, ())

    return fixed_effect_payment_template(body, compile_effect=paid_result, source_is_permanent=True)


def _source_attack_treasure_damage(body, *, card_name):
    from ..native_rules import native
    native_attack_treasure_damage_result = native.native_attack_treasure_damage_result

    normalized = native_attack_treasure_damage_result(body)
    if normalized is None:
        return None
    from .damage_templates import source_pronoun_damage_effect_template
    from .public_query_effect_amounts import public_query_effect_amount_template

    def compile_damage(text):
        damage = source_pronoun_damage_effect_template(text)
        return damage.compiled() if damage is not None else (None, (), None, ())

    return public_query_effect_amount_template(
        normalized, source_name=card_name, compile_fixed=compile_damage,
    )


def _attack_token_count_damage(body):
    from .token_templates import fixed_token_creation_effect_template
    from ..creature_subtypes import canonical_creature_subtype_surface
    from ..rules.attack_token_count_damage import (
        DAMAGE_MECHANICS, MECHANIC, TEMPLATE, result_effect, token_subtype,
    )
    from ..rules.qualified_entry_effects import entry_subtype_damage_target_schema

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
