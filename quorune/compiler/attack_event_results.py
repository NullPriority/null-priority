"""Adapt native attack-result decisions to existing effect and query compilers."""

from dataclasses import replace

from ..native_rules import native as _native

from ..attack_batch_model import ATTACHED_PLAYER_ATTACK_VARIANT, DIRECT_PLAYER_ATTACK_EVENT, QUALIFIED_ATTACK_BATCH_VARIANT
from ..keyword_abilities import FIXED_CHARACTERISTIC_KEYWORDS
from ..qualified_attack_model import QUALIFIED_ATTACK_VARIANT
from ..query_effect_amount_model import PUBLIC_QUERY_AMOUNT_KIND, PublicQueryAmountSpec, attack_shared_type_amount_spec
from ..rules.attack_batches import attacker_offer_effects
from ..rules.attack_batches import OTHER_ATTACK_DRAW_DEPENDENCIES, OTHER_ATTACK_DRAW_VARIANT
from ..rules.attacking_token_results import ATTACKER_CONTROLLER_TOKEN_VERSION
from ..rules.blocking_requirements import ATTACK_BLOCK_REQUIREMENT_CONDITION, attack_block_requirement_result
from ..rules.creature_subtype_set_results import CREATURE_SUBTYPE_SET_RESULT_MECHANIC, CreatureSubtypeSetResult
from ..rules.event_damage_sources import GOADED_ATTACK_VARIANT
from ..rules.per_opponent_attacking_tokens import DECLARED_DEFENDER_TOKEN_MECHANIC, OPPONENT_ATTACKING_TOKEN_MECHANIC
from . import regex_working_set as re
from .fixed_target_effect_sequences import FixedSourceCharacteristicsTemplate
from .optional_effect_templates import FIXED_OPTIONAL_EFFECT_MECHANIC, FixedOptionalEffectTemplate
from .procedure_variants import _regex_compile
from .public_event_closure_variants import ATTACHED_CREATURE_ATTACK_VARIANTS
from .public_query_effect_amounts import PUBLIC_QUERY_EFFECT_AMOUNT_MECHANIC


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


def _attacking_opponent_zombie_effects():
    from ..rules.attack_batches import attacking_opponent_token_effects

    return attacking_opponent_token_effects(2)


def attached_player_attack_untap_body_is_closed(body):
    return _native.native_attached_player_attack_untap_body(body)


def _attacking_opponent_untap_effects():
    from ..rules.attacking_opponent_untap import untap_effects

    return untap_effects()


def _attack_discard_effects():
    from ..rules.attack_discard import effects
    return effects()


def _attacking_opponent_draw_effects():
    from ..rules.attack_batches import attacking_opponent_draw_effects

    return attacking_opponent_draw_effects()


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
    return _native.native_attached_gold_body(body, globals()) or _native.native_attached_zombie_body(body)


def attached_player_attack_draw_body_is_closed(body):
    return _native.native_attached_player_attack_draw_body(body)


def direct_player_attack_token_result(binding, body):
    from ..rules.attacker_declared_defender_token import (
        MECHANIC as ATTACKER_DECLARED_DEFENDER_MECHANIC,
        TEMPLATE as ATTACKER_DECLARED_DEFENDER_TEMPLATE,
        VARIANT as ATTACKER_DECLARED_DEFENDER_VARIANT,
        token_effect as attacker_declared_defender_effect,
    )
    if (binding.event.value == DIRECT_PLAYER_ATTACK_EVENT
            and binding.active_zone == "battlefield"
            and binding.variant == ATTACKER_DECLARED_DEFENDER_VARIANT
            and body == binding.body):
        match = re.fullmatch(
            r"that attacking player creates (?P<spec>a tapped .+ creature token(?: .+?)?) that['’]s attacking that opponent\.",
            body, re.IGNORECASE,
        )
        if match is not None:
            from .token_templates import fixed_token_creation_effect_template
            compiled = fixed_token_creation_effect_template(f"Create {match['spec']}.")
            if (compiled is not None
                    and compiled.target_schema is None
                    and compiled.effect.get("op") == "create_token"
                    and compiled.effect.get("quantity") == 1
                    and compiled.effect.get("tapped") is True):
                return (
                    ATTACKER_DECLARED_DEFENDER_TEMPLATE,
                    (attacker_declared_defender_effect(compiled.effect),),
                    None,
                    (*compiled.mechanics, ATTACKER_DECLARED_DEFENDER_MECHANIC),
                )
        return None
    return _native.native_direct_player_attack_token(binding, body, globals())


def _equipped_first_combat_result(body):
    from ..extra_combat_model import (
        EQUIPPED_FIRST_COMBAT_ALL_ATTACKERS_TEMPLATE, EQUIPPED_FIRST_COMBAT_TEMPLATE, ExtraCombatUntap,
    )

    if _native.native_equipped_combat_phase_text(body):
        return EQUIPPED_FIRST_COMBAT_TEMPLATE, ExtraCombatUntap.FIRST_COMBAT_EQUIPPED_ATTACKER
    if _native.native_equipped_first_combat_all_attackers_text(body):
        return EQUIPPED_FIRST_COMBAT_ALL_ATTACKERS_TEMPLATE, ExtraCombatUntap.FIRST_COMBAT_EQUIPPED_ALL_ATTACKERS
    return None


def _source_attacking_set(body):
    from .fixed_resolution_characteristic_queries import (
        ATTACKING_FLYERS, CONTROLLED_MODIFIED_ATTACKERS, OTHER_MODIFIED_ATTACKERS, SOURCE_ATTACK_SET,
    )

    text = " ".join(body.casefold().split()).removesuffix(
        " (equipment, auras you control, and counters are modifications.)"
    ).removesuffix(".")
    if text == "attacking modified creatures you control gain double strike until end of turn":
        scope, bonus, keyword = CONTROLLED_MODIFIED_ATTACKERS, 0, "Double Strike"
    elif text == "other attacking modified creatures gain flying until end of turn":
        scope, bonus, keyword = OTHER_MODIFIED_ATTACKERS, 0, "Flying"
    elif text == "attacking creatures with flying get +1/+1 until end of turn":
        scope, bonus, keyword = ATTACKING_FLYERS, 1, None
    else:
        return None
    effect = {
        "op": "modify_all_matching_permanents_until_end_of_turn",
        "predicate": scope.to_dict(), "power": bonus, "toughness": bonus,
    }
    mechanics = ["cr-611-continuous-effects"]
    if keyword:
        effect["keywords"] = [keyword]
        mechanics.append(keyword.casefold())
    return SOURCE_ATTACK_SET, (effect,), None, tuple(mechanics)


def qualified_attack_characteristic_result(binding, body, *, effect_template, card_name):
    from .. import attached_defender as attached

    if binding.variant in (attached.SINGLE, attached.GROUP):
        if binding.active_zone != "battlefield" or binding.event_condition != attached.condition() or body != binding.body:
            return None
        if binding.variant == attached.GROUP:
            if binding.event.value == DIRECT_PLAYER_ATTACK_EVENT and body.casefold() == attached.TAP:
                return attached.tap_result(), True
            return None
        if binding.event.value == "creature.attacks" and body.casefold() == attached.SINGLE_RESULTS[1]:
            from ..target_controller_information import occurrence_controller_reference

            effect = {"op": "life", "player": occurrence_controller_reference(), "delta": 1}
            return ("fixed-event-player-result-v1", (effect,), None, ("fixed-event-player-result", "cr-119-life")), False
        if binding.event.value == "creature.attacks" and body.casefold() == attached.SINGLE_RESULTS[0]:
            from .event_counter_results import entry_event_counter_result

            return entry_event_counter_result(binding, body, effect_template=effect_template, card_name=card_name)
    from ..extra_combat_model import (
        EXTRA_COMBAT_MECHANIC, MODIFIED_ATTACK_EXTRA_COMBAT_TEMPLATE, ExtraCombatUntap,
        extra_combat_effect, modified_attack_extra_combat_condition,
    )
    from .occurrence_object_results import occurrence_power_damage_result
    from .saga_lore_reward import source_attack_lore_reward_result

    if ((binding.event.value, binding.active_zone, binding.variant) ==
            ("creature.attacks", "battlefield", QUALIFIED_ATTACK_BATCH_VARIANT)
            and binding.event_condition == modified_attack_extra_combat_condition() and body == binding.body
            and _native.native_modified_attack_extra_combat_text(body)):
        return (MODIFIED_ATTACK_EXTRA_COMBAT_TEMPLATE,
                (extra_combat_effect(ExtraCombatUntap.CONTROLLED_MODIFIED_CREATURES),),
                None, (EXTRA_COMBAT_MECHANIC,)), True
    if lore_reward := source_attack_lore_reward_result(binding, body, card_name):
        return lore_reward, False
    from ..qualified_attack_model import QUALIFIED_ATTACK_VARIANT
    from ..rules import declared_attacks_damage

    if ((binding.event.value, binding.active_zone, binding.variant)
            == ("creature.attacks", "battlefield", "source_attacks")
            and binding.event_condition == declared_attacks_damage.condition(3) and body == binding.body
            and " ".join(body.casefold().replace("’", "'").split()) ==
            "it deals 1 damage to the player or planeswalker it's attacking."):
        return (declared_attacks_damage.SOURCE_TEMPLATE, (declared_attacks_damage.instruction(3),), None,
                ("cr-120-damage",)), True
    if ((binding.event.value, binding.active_zone, binding.variant)
            == ("creature.attacks", "battlefield", "public_attack_a_creature_you_control")
            and binding.event_condition == declared_attacks_damage.condition(2) and body == binding.body
            and " ".join(body.casefold().replace("’", "'").split()) ==
            "this creature deals 1 damage to the player or planeswalker it's attacking."):
        return (declared_attacks_damage.UNBOUNDED_TEMPLATE, (declared_attacks_damage.instruction(2),), None,
                ("cr-120-damage",)), True
    if ((binding.event.value, binding.active_zone, binding.variant) == ("creature.attacks", "battlefield", QUALIFIED_ATTACK_VARIANT)
            and binding.event_condition == declared_attacks_damage.condition() and body == binding.body
            and " ".join(body.casefold().split()) ==
            "this enchantment deals 1 damage to the player or planeswalker that creature is attacking."):
        return (declared_attacks_damage.TEMPLATE, (declared_attacks_damage.instruction(),), None,
                ("cr-120-damage",)), True
    from ..attack_batch_model import attack_batch_conditions
    from ..rules.declared_attack_stats import TEMPLATE as DECLARED_STATS_TEMPLATE, condition_for, instruction

    if (binding.variant == QUALIFIED_ATTACK_BATCH_VARIANT and binding.event.value == "creature.attacks"
            and binding.active_zone == "battlefield" and body == binding.body):
        from ..rules.declared_attack_stats import menace_condition, menace_instruction
        if (binding.event_condition == menace_condition()
                and body.casefold() == "those creatures gain menace until end of turn."):
            return (DECLARED_STATS_TEMPLATE, (menace_instruction(),), None, ("cr-611-continuous-effects",)), True
        specs = attack_batch_conditions(binding.event_condition)
        result = re.fullmatch(r"Those creatures get \+([1-9][0-9]*)/\+([1-9][0-9]*) until end of turn\.", body, re.I)
        if len(specs) == 1 and result is not None and binding.event_condition == condition_for(specs[0].minimum):
            bonus = instruction(specs[0].minimum, *map(int, result.groups()))
            return (DECLARED_STATS_TEMPLATE, (bonus,), None, ("cr-611-continuous-effects",)), True
    if ((binding.event.value, binding.active_zone, binding.variant) == ("creature.attacks", "battlefield", "equipped_creature_attacks")
            and binding.event_condition == {"field": "source_attachment_target_ref", "op": "eq", "value": "$context.card"}
            and body == binding.body and (result := _equipped_first_combat_result(body))):
        template, scope = result
        return (template, (extra_combat_effect(scope),), None, (EXTRA_COMBAT_MECHANIC,)), True
    if binding.variant == "equipped_creature_attacks":
        from ..rules.event_damage_sources import LEGENDARY_ATTACK_TOKEN_TEMPLATE, legendary_attack_token_effect
        from ..rules.attacking_token_results import ATTACKING_TOKEN_MECHANIC

        if body == binding.body and _native.native_equipped_legendary_spirit_results_text(" ".join(body.split())):
            return (LEGENDARY_ATTACK_TOKEN_TEMPLATE, (legendary_attack_token_effect(),), None,
                    (ATTACKING_TOKEN_MECHANIC, "cr-111-tokens", "flying")), True
        if damage := occurrence_power_damage_result(binding, body):
            return damage
        from .equipped_attack_bite_templates import equipped_attack_bite_result
        if bite := equipped_attack_bite_result(binding, body):
            return bite
    if ((binding.event.value, binding.active_zone, binding.variant) == ("creature.attacks", "battlefield", "source_attacks")
            and body == binding.body):
        if binding.event_condition == {"field": "card", "op": "eq", "value": "$source.ref"}:
            if result := _source_attacking_set(body):
                return result, False
            from .conditional_exile_templates import optional_attack_exile_until_leaves_result
            if result := optional_attack_exile_until_leaves_result(binding, body, card_name=card_name):
                return result
            from .free_hand_spell_attack_templates import free_hand_spell_attack_result
            if free_hand := free_hand_spell_attack_result(binding, body):
                return free_hand
            from .backup_attack_triggers_templates import backup_attack_trigger_result
            if backup_attack := backup_attack_trigger_result(binding, body):
                return backup_attack
        flying_match = re.fullmatch(
            r"Other attacking creatures you control with flying get "
            r"(?P<power>[+-][0-9]+)/(?P<toughness>[+-][0-9]+) until end of turn\.?",
            " ".join(body.split()),
            re.IGNORECASE,
        )
        if flying_match is not None:
            power_delta = int(flying_match["power"])
            toughness_delta = int(flying_match["toughness"])
            if power_delta or toughness_delta:
                from .fixed_public_characteristic_sets import FIXED_PUBLIC_CHARACTERISTIC_SET_TEMPLATE_ID
                from .fixed_resolution_characteristic_queries import OTHER_ATTACKING_CONTROLLED_FLYING_CREATURES_QUERY

                effect = {
                    "op": "modify_all_matching_permanents_until_end_of_turn",
                    "predicate": OTHER_ATTACKING_CONTROLLED_FLYING_CREATURES_QUERY.to_dict(),
                    "power": power_delta,
                    "toughness": toughness_delta,
                }
                return (FIXED_PUBLIC_CHARACTERISTIC_SET_TEMPLATE_ID, (effect,), None, ("cr-611-continuous-effects",)), False
        artifact_pair = re.fullmatch(
            r"Draw a card if you control three or more artifacts\. "
            r"Then if you control six or more artifacts, creatures you control get "
            r"(?P<power>[+-][0-9]+)/(?P<toughness>[+-][0-9]+) until end of turn\.?",
            " ".join(body.split()),
            re.IGNORECASE,
        )
        if artifact_pair is not None:
            from .continuous_templates import controlled_creature_until_end_of_turn_effect
            from .draw_templates import fixed_draw_effect_template
            from .sequential_public_conditions import sequential_public_condition_template

            def _compile_part(clause: str):
                if clause.casefold().startswith("draw "):
                    draw = fixed_draw_effect_template(clause)
                    return draw.compiled() if hasattr(draw, "compiled") else draw
                pump = controlled_creature_until_end_of_turn_effect(clause)
                return (pump[0], pump[1], None, pump[2]) if pump is not None else (None, (), None, ())

            normalized_pair = (
                "Draw a card if you control three or more artifacts. "
                f"If you control six or more artifacts, creatures you control get "
                f"{artifact_pair['power']}/{artifact_pair['toughness']} until end of turn."
            )
            seq = sequential_public_condition_template(
                normalized_pair,
                source_name=card_name,
                compile_component=_compile_part,
            )
            if seq is not None:
                return seq, False
    return _native.native_qualified_attack_characteristic(binding, body, effect_template, card_name, globals())


def equipped_first_combat_intervening_binding(match, *, card_name, compile_binding):
    if match["prefix"].casefold() not in {"when equipped creature attacks", "whenever equipped creature attacks"}:
        return None
    body = f"If {match['condition']}, {match['body']}"
    if _equipped_first_combat_result(body) is None:
        return None
    binding = compile_binding(f"{match['prefix']}, {match['body']}", card_name=card_name)
    if binding is None or binding.variant != "equipped_creature_attacks":
        return None
    return replace(binding, body=body)


def refine_equipped_first_combat_binding(binding, template):
    from ..extra_combat_model import (
        EQUIPPED_FIRST_COMBAT_ALL_ATTACKERS_TEMPLATE, EQUIPPED_FIRST_COMBAT_TEMPLATE, equipped_first_combat_condition,
    )

    if template in {EQUIPPED_FIRST_COMBAT_TEMPLATE, EQUIPPED_FIRST_COMBAT_ALL_ATTACKERS_TEMPLATE}:
        return replace(binding, public_condition=equipped_first_combat_condition())
    return binding


def vehicle_attack_first_strike_mode(header, body):
    return _native.native_vehicle_attack_first_strike(header, body, globals())
