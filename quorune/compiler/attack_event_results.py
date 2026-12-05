"""Adapt native attack-result decisions to existing effect and query compilers."""

from dataclasses import replace

import _quorune_rules_native as _native

from ..attack_batch_model import ATTACHED_PLAYER_ATTACK_VARIANT, DIRECT_PLAYER_ATTACK_EVENT, QUALIFIED_ATTACK_BATCH_VARIANT
from ..keyword_abilities import FIXED_CHARACTERISTIC_KEYWORDS
from ..qualified_attack_model import QUALIFIED_ATTACK_VARIANT
from ..query_effect_amount_model import PUBLIC_QUERY_AMOUNT_KIND, PublicQueryAmountSpec, attack_shared_type_amount_spec
from ..rules.attack_batches import OTHER_ATTACK_DRAW_DEPENDENCIES, OTHER_ATTACK_DRAW_VARIANT
from ..rules.attacking_token_results import ATTACKER_CONTROLLER_TOKEN_VERSION
from ..rules.creature_subtype_set_results import CREATURE_SUBTYPE_SET_RESULT_MECHANIC, CreatureSubtypeSetResult
from ..rules.event_damage_sources import GOADED_ATTACK_VARIANT
from ..rules.per_opponent_attacking_tokens import DECLARED_DEFENDER_TOKEN_MECHANIC, OPPONENT_ATTACKING_TOKEN_MECHANIC
from . import regex_working_set as re
from .fixed_target_effect_sequences import FixedSourceCharacteristicsTemplate
from .optional_effect_templates import FIXED_OPTIONAL_EFFECT_MECHANIC, FixedOptionalEffectTemplate
from .public_event_closure_variants import ATTACHED_CREATURE_ATTACK_VARIANTS
from .public_query_effect_amounts import PUBLIC_QUERY_EFFECT_AMOUNT_MECHANIC


def _regex_compile(pattern, flags):
    return re.compile(pattern, flags)


def _public_event_spec(*args, **kwargs):
    from .fixed_public_event_trigger_bindings import _spec

    return _spec(*args, **kwargs)


def _other_attack_draw_condition():
    from ..rules.attack_batches import other_attack_draw_condition

    return other_attack_draw_condition()


def _other_attack_draw_effect():
    from ..rules.attack_batches import other_attack_draw_effect

    return other_attack_draw_effect()


def _attacking_opponent_token_effects():
    from ..rules.attack_batches import attacking_opponent_token_effects

    return attacking_opponent_token_effects()


def _fixed_attacking_token_template(body):
    from .attacking_token_results import fixed_attacking_token_template
    from .token_templates import fixed_token_creation_effect_template

    return fixed_attacking_token_template(body, compile_fixed=fixed_token_creation_effect_template)


def _declared_defender_token_effect(effect):
    from ..rules.per_opponent_attacking_tokens import declared_defender_token_effect

    return declared_defender_token_effect(effect)


def _controller_counter_earthbend_result(binding, body):
    from .earthbend_templates import controller_counter_earthbend_result

    return controller_counter_earthbend_result(binding, body)


def _grouped_player_attack_binding_is_closed(event, condition):
    from ..rules.creature_subtype_set_results import grouped_player_attack_binding_is_closed

    return grouped_player_attack_binding_is_closed(event, condition)


def _canonical_creature_subtype(name):
    from ..creature_subtypes import canonical_creature_subtype

    return canonical_creature_subtype(name)


def _goaded_attack_damage_effect():
    from ..rules.event_damage_sources import goaded_attack_damage_effect

    return goaded_attack_damage_effect()


def _attack_shared_type_amount_spec():
    return attack_shared_type_amount_spec()


def _attack_occurrence_multiplier_template(body):
    from .fixed_stat_multipliers import attack_occurrence_multiplier_template

    return attack_occurrence_multiplier_template(body)


def _attack_event_characteristic_capabilities(**scope):
    from ..rules.attack_event_results import attack_event_characteristic_capabilities

    return attack_event_characteristic_capabilities(**scope)


def other_attack_draw_binding(text):
    return _native.native_other_attack_draw_binding(text, globals())


def other_attack_draw_result(binding):
    return _native.native_other_attack_draw_result(binding, globals())


def attached_player_attack_token_body_is_closed(body):
    return _native.native_attached_gold_body(body, globals())


def direct_player_attack_token_result(binding, body):
    return _native.native_direct_player_attack_token(binding, body, globals())


def qualified_attack_characteristic_result(binding, body, *, effect_template, card_name):
    from ..extra_combat_model import EQUIPPED_FIRST_COMBAT_TEMPLATE, EXTRA_COMBAT_MECHANIC, ExtraCombatUntap, extra_combat_effect
    from .occurrence_object_results import occurrence_power_damage_result
    from .saga_lore_reward import source_attack_lore_reward_result

    if lore_reward := source_attack_lore_reward_result(binding, body, card_name):
        return lore_reward, False
    if ((binding.event.value, binding.active_zone, binding.variant) == ("creature.attacks", "battlefield", "equipped_creature_attacks")
            and binding.event_condition == {"field": "source_attachment_target_ref", "op": "eq", "value": "$context.card"}
            and body == binding.body and _native.native_equipped_combat_phase_text(body)):
        return ((EQUIPPED_FIRST_COMBAT_TEMPLATE, (extra_combat_effect(ExtraCombatUntap.FIRST_COMBAT_EQUIPPED_ATTACKER),),
                 None, (EXTRA_COMBAT_MECHANIC,)), True)
    if binding.variant == "equipped_creature_attacks":
        if damage := occurrence_power_damage_result(binding, body):
            return damage
    return _native.native_qualified_attack_characteristic(binding, body, effect_template, card_name, globals())


def equipped_first_combat_intervening_binding(match, *, card_name, compile_binding):
    if match["prefix"].casefold() not in {"when equipped creature attacks", "whenever equipped creature attacks"}:
        return None
    body = f"If {match['condition']}, {match['body']}"
    if not _native.native_equipped_combat_phase_text(body):
        return None
    binding = compile_binding(f"{match['prefix']}, {match['body']}", card_name=card_name)
    if binding is None or binding.variant != "equipped_creature_attacks":
        return None
    return replace(binding, body=body)


def refine_equipped_first_combat_binding(binding, template):
    from ..extra_combat_model import EQUIPPED_FIRST_COMBAT_TEMPLATE, equipped_first_combat_condition

    if template == EQUIPPED_FIRST_COMBAT_TEMPLATE:
        return replace(binding, public_condition=equipped_first_combat_condition())
    return binding


def vehicle_attack_first_strike_mode(header, body):
    return _native.native_vehicle_attack_first_strike(header, body, globals())
