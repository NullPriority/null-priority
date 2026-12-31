"""Closed characteristic results on the sealed attacking object."""

from collections.abc import Mapping

from ..qualified_attack_model import ATTACK_CHARACTERISTIC_RESULT_CAPABILITY
from ..query_effect_amount_model import (
    PublicQueryAmountSpec, PUBLIC_QUERY_AMOUNT_CAPABILITY, ATTACK_SHARED_TYPE_AMOUNT_VERSION,
    public_query_amount_runtime_dependencies,
)
from ..characteristic_fragments import CharacteristicQuantityScope,CharacteristicQuantitySpec
from .blocking_requirements import attack_block_requirement_node_capabilities
from .node_capability_shapes import fixed_source_characteristics_node_capabilities
from .fixed_stat_multipliers import fixed_stat_multiplier_node_capabilities, is_fixed_stat_multiplier


SOURCE_ATTACK_COUNTER_TEMPLATE = "source-attack-counter-keyword-v1"


def source_attack_counter_dependencies(effects, target_schema, mechanics):
    from .node_capability_shapes import fixed_source_effect_sequence_node_capabilities

    required = fixed_source_effect_sequence_node_capabilities(
        effects=effects, target_schema=target_schema, mechanic_ids=mechanics,
    )
    if (not required or len(effects) != 2 or effects[0]["counter"] != "+1/+1"
            or effects[0]["amount"] != 1 or effects[1].get("keyword") != "Indestructible"):
        return ()
    return (*required, "trigger.event.normalized_self_attack", "counter.producer.fixed_event_trigger",
            "trigger.placement.apnap", "trigger.effect.fixed_event", "permanent.indestructible.ordinary")


def source_attack_counter_runtime_dependencies(program):
    from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
    from ..replacement.immutable import thaw_value

    marked = (getattr(program, "provenance", None) or {}).get("template_id") == SOURCE_ATTACK_COUNTER_TEMPLATE
    if not marked and (program.event != "creature.attacks" or len(program.effects) != 2
                       or program.effects[0].get("card") != "$source.zone_object"
                       or program.effects[0].get("op") != "place_counters"
                       or program.effects[1].get("keyword") != "Indestructible"):
        return ()
    required = source_attack_counter_dependencies(program.effects, program.target_schema, program.coverage)
    if (not required or (program.event, program.active_zone) != ("creature.attacks", "battlefield")
            or not program.ability_id.startswith("trigger:") or program.handlers or program.cost_schema is not None
            or program.trigger_limit is not None or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage
            or thaw_value(program.event_condition) != {"field": "card", "op": "eq", "value": "$source.ref"}):
        raise ValueError("A source attack grant requires its original counter, keyword and declaration")
    return required


PLAYER_ATTACK_MODE_TEMPLATE = "sole-player-attack-modes-v1"
PLAYER_ATTACK_MODE_COVERAGE = "sole_player_attack_modes"
_ATTACK_RESTRICTION_VERSION = "sole_player_attack_restriction_version"
_RESTRICTION_MECHANICS = ("cr-611-continuous-effects", "cr-509-declare-blockers-step")


def _attacker_restriction():
    return {"op": "grant_declaration_restriction_until_end_of_turn", "card": "$event.permanent_object",
            "restriction": "unblockable", _ATTACK_RESTRICTION_VERSION: 1}


def player_attack_modes():
    from ..compiler.fixed_target_effect_sequences import FixedSourceCharacteristicsTemplate

    strike = FixedSourceCharacteristicsTemplate(source_kind="creature", keywords=("Double Strike",))
    return {"mode_count": 1, "min_modes": 1, "max_modes": 1, "modes": {
        "mode_1": {"groups": [], "mechanics": list(strike.mechanics),
                   "effects": [{**strike.effects[0], "card": "$event.permanent_object"}]},
        "mode_2": {"groups": [], "mechanics": list(_RESTRICTION_MECHANICS),
                   "effects": [_attacker_restriction()]},
    }}


def player_attack_mode_capabilities(schema):
    from ..qualified_attack_model import QUALIFIED_ATTACK_CAPABILITY
    from .modal_node_capabilities import modal_schema_runtime_dependencies

    return tuple(sorted({
        "trigger.effect.fixed_event", "trigger.event.normalized_public_action", "trigger.placement.apnap",
        "trigger.condition.fixed_public_state", QUALIFIED_ATTACK_CAPABILITY,
        *modal_schema_runtime_dependencies(schema),
    }))


def player_attack_mode_dependencies(program):
    """Require the complete occurrence and both modes even if coverage was removed."""
    from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
    from ..replacement.immutable import immutable_fingerprint
    from .attack_batches import SOLE_PLAYER_ATTACK_FIELD, sole_player_attack_condition
    from .effect_shape_walkers import contains_nested_key

    condition = program.event_condition or {}
    schema = getattr(program, "target_schema", None)
    coverage = getattr(program, "coverage", ())
    if (not (isinstance(condition, Mapping) and condition.get("field") == SOLE_PLAYER_ATTACK_FIELD)
            and PLAYER_ATTACK_MODE_COVERAGE not in coverage
            and getattr(program, "provenance", {}).get("template_id") != PLAYER_ATTACK_MODE_TEMPLATE
            and not contains_nested_key((schema, getattr(program, "effects", ()), getattr(program, "handlers", ())),
                                        _ATTACK_RESTRICTION_VERSION)):
        return ()
    if ((program.event, program.active_zone) != ("creature.attacks", "battlefield")
            or program.effects or program.handlers or program.cost_schema is not None or program.trigger_limit is not None
            or not {CURRENT_ABILITY_FRAGMENT_COVERAGE, "fixed-nonrepeating-modal",
                    "intervening_condition", PLAYER_ATTACK_MODE_COVERAGE} <= set(coverage)
            or "one_or_more_event_batch" in coverage
            or condition != sole_player_attack_condition() or condition["value"] is not True
            or immutable_fingerprint(schema) != immutable_fingerprint(player_attack_modes())):
        raise ValueError("Player attack modes need one original attacker, a live recheck and both untargeted modes")
    return player_attack_mode_capabilities(schema)


def bind_player_attack_restriction(host, item, effects):
    """Bind the untargeted declaration rule to the attacker's original incarnation."""
    if not any(_ATTACK_RESTRICTION_VERSION in effect for effect in effects):
        return None
    from ..errors import GameRuleError
    from ..event_counter_reference import resolve_event_counter_recipient
    from .rdup_4_common import validate_bound_trigger_program

    error = "The declaration restriction requires the announced mode of a sole player attack"
    validate_bound_trigger_program(
        host, item, effects, program_dependencies_fn=player_attack_mode_dependencies,
        expected_effects=(_attacker_restriction(),), error_message=error,
    )
    if (item.targets or tuple(item.modes) != ("mode_2",) or item.context.get("event") != "creature.attacks"
            or type(effects[0][_ATTACK_RESTRICTION_VERSION]) is not int):
        raise GameRuleError(error)
    try:
        recipient = resolve_event_counter_recipient(host, item)
    except ValueError as exc:
        raise GameRuleError(str(exc)) from exc
    if recipient is None:
        return []
    return [{"op": effects[0]["op"], "restriction": effects[0]["restriction"], "card": recipient}]


def is_exact_attack_shared_type_power(effect, field):
    return (
        field == "power"
        and effect.get("op") == "apply_source_characteristics_until_end_of_turn"
        and effect.get("card") == "$event.permanent_object"
        and set(effect) == {"op", "card", "power", "toughness", "keywords", "set_card_types",
                            "set_subtypes", "set_colors", "base_power", "base_toughness"}
        and type(effect.get("toughness")) is int and effect["toughness"] == 0
        and effect.get("keywords") in ([], ())
        and all(effect.get(key) is None for key in (
            "set_card_types", "set_subtypes", "set_colors", "base_power", "base_toughness",
        ))
    )


def attack_event_characteristic_capabilities(*,effects,target_schema,mechanic_ids):
    from .declared_attack_stats import node_capabilities as declared_attack_stats_capabilities

    if declared := declared_attack_stats_capabilities(effects, target_schema):
        return declared
    if requirement := attack_block_requirement_node_capabilities(effects, target_schema):
        return requirement
    if len(effects) == 2:
        return attached_block_growth_node_capabilities(
            effects=effects, target_schema=target_schema, mechanic_ids=mechanic_ids,
        )
    if target_schema is not None or len(effects)!=1:return ()
    effect=effects[0]
    if _ATTACK_RESTRICTION_VERSION in effect:
        if (type(effect[_ATTACK_RESTRICTION_VERSION]) is not int or effect != _attacker_restriction()
                or set(mechanic_ids) != set(_RESTRICTION_MECHANICS)):
            return ()
        return ("resolution.event_object.fixed_result", "combat.declaration.typed_components",
                "continuous.resolution.declaration_rules_until_end_of_turn")
    if effect.get('op')!='apply_source_characteristics_until_end_of_turn' or effect.get('card')!='$event.permanent_object':return ()
    if is_fixed_stat_multiplier(effect):
        return fixed_stat_multiplier_node_capabilities(effects=effects, target_schema=None, mechanic_ids=mechanic_ids)
    projected={**effect,'card':'$source.zone_object'};amounts=set()
    for field in ('power','toughness'):
        value=projected.get(field)
        if isinstance(value,Mapping):
            try:spec=PublicQueryAmountSpec.from_dict(value)
            except (ValueError,TypeError):return ()
            if spec.schema_version == ATTACK_SHARED_TYPE_AMOUNT_VERSION:
                if not is_exact_attack_shared_type_power(effect, field):
                    return ()
                projected[field] = 1
                amounts.update(public_query_amount_runtime_dependencies(value))
                continue
            if (not isinstance(spec.quantity,CharacteristicQuantitySpec)
                    or spec.quantity.scope not in {CharacteristicQuantityScope.CONTROLLER_ZONE,
                    CharacteristicQuantityScope.OPPONENT_ZONES,CharacteristicQuantityScope.ALL_ZONES}
                    or spec.quantity.exclude_source and spec.schema_version != 3
                    or spec.quantity.exclude_attached_object):return ()
            projected[field]=spec.coefficient*2;amounts.add(PUBLIC_QUERY_AMOUNT_CAPABILITY)
    base=fixed_source_characteristics_node_capabilities(effects=(projected,),target_schema=None,mechanic_ids=mechanic_ids)
    return tuple(sorted({ATTACK_CHARACTERISTIC_RESULT_CAPABILITY,'resolution.event_object.fixed_result',*base,*amounts})) if base else ()


ATTACHED_BLOCK_GROWTH_CAPABILITY = "resolution.event_object.attached_block_growth_and_life"
ATTACHED_BLOCK_GROWTH_VARIANT = "enchanted_creature_blocks_or_becomes_blocked"
ATTACHED_BLOCK_GROWTH_TEMPLATE = "attached-block-occurrence-growth-and-life-v1"


def attached_block_growth_condition():
    from .event_subscriptions import FixedEventSubscription, fixed_event_subscription_condition

    attached = {"field": "source_attachment_target_ref", "op": "eq", "value": "$context.card"}
    return fixed_event_subscription_condition(tuple(
        FixedEventSubscription(event, attached) for event in ("creature.blocks", "creature.becomes_blocked")
    ))


def attached_block_growth_effects(power, toughness, life):
    if any(type(number) is not int for number in (power, toughness, life)) or not (power or toughness) or life < 1:
        raise ValueError("An attached block result requires fixed stats and positive life")
    return (
        {"op": "apply_source_characteristics_until_end_of_turn", "card": "$event.permanent_object",
         "power": power, "toughness": toughness, "keywords": [], "set_card_types": None,
         "set_subtypes": None, "set_colors": None, "base_power": None, "base_toughness": None},
        {"op": "life", "player": "$controller", "delta": life},
    )


def attached_block_growth_node_capabilities(*, effects, target_schema, mechanic_ids):
    from ..replacement.immutable import thaw_value

    if target_schema is not None or len(effects) != 2 or not isinstance(effects[0], Mapping) or not isinstance(effects[1], Mapping):
        return ()
    stat, life = effects
    if stat.get("card") != "$event.permanent_object" or stat.get("op") != "apply_source_characteristics_until_end_of_turn":
        return ()
    try:
        expected = attached_block_growth_effects(stat.get("power"), stat.get("toughness"), life.get("delta"))
    except ValueError:
        return ()
    if tuple(thaw_value(effect) for effect in effects) != expected:
        return ()
    return (ATTACHED_BLOCK_GROWTH_CAPABILITY, "resolution.event_object.fixed_result",
            "continuous.resolution.fixed_characteristics_until_end_of_turn", "life.change.effect",
            "trigger.subscription.fixed_multi_event", "attachment.reference.current_or_lki")


def attached_block_growth_runtime_dependencies(program):
    from ..replacement.immutable import thaw_value

    marked = (ATTACHED_BLOCK_GROWTH_CAPABILITY in program.capability_dependencies
              or ATTACHED_BLOCK_GROWTH_TEMPLATE in str(program.provenance.get("template_id")))
    if not marked and (program.event != "creature.blocks" or len(program.effects) != 2):
        return ()
    condition = thaw_value(program.event_condition)
    expected_condition = attached_block_growth_condition()
    if not marked and condition != expected_condition:
        return ()
    required = attached_block_growth_node_capabilities(
        effects=program.effects, target_schema=program.target_schema, mechanic_ids=program.coverage,
    )
    if (not required or condition != expected_condition or program.handlers or program.cost_schema is not None
            or (program.event, program.active_zone) != ("creature.blocks", "battlefield")):
        raise ValueError("Attached block life and growth require both exact sealed attachment occurrences")
    return required
