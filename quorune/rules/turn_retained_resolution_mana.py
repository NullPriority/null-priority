from collections.abc import Mapping

from ..replacement.immutable import FrozenMap, thaw_value


CAPABILITY = "mana.production.fixed_resolution_turn_retained"
ATTACK_CAPABILITY = "mana.production.source_attack_turn_retained"
ATTACK_LIFE_CAPABILITY = "mana.production.source_attack_turn_retained_and_life"
ATTACK_LIFE_MECHANIC = "fixed-source-attack-retained-mana-and-life"
ATTACK_LIFE_PRINTED_EFFECT = "add {w}{w}{w} and you gain 3 life. until end of turn, you don't lose this mana as steps and phases end."
RETENTION = "end_of_turn"
EVENT_CONDITION = {"field": "controller", "op": "eq", "value": "$source.controller"}
PRINTED_EFFECT = "add {r}. until end of turn, you don't lose this mana as steps and phases end."
ATTACK_EVENT_CONDITION = {"field": "card", "op": "eq", "value": "$source.ref"}
ATTACK_PRINTED_EFFECT = "add {r}{r}{r}{g}{g}{g}. until end of turn, you don't lose this mana as steps and phases end."
_UPKEEP_CONDITION = FrozenMap({"all": [
    {"field": "player", "op": "eq", "value": "$source.controller"},
    {"field": "step", "op": "eq", "value": "upkeep"},
]})
_COUNTED_TYPES = frozenset({"artifact", "battle", "creature", "enchantment", "land", "planeswalker"})
_NONARTIFACT_SPELL_PROHIBITED = "nonartifact_spell_prohibited"


def effect():
    return {"op": "mana", "player": "$controller", "color": "R", "amount": 1,
            "source": "$source", "retain_until": RETENTION}


def attack_effects():
    return tuple({**effect(), "color": color, "amount": 3} for color in ("R", "G"))


def attack_life_effects():
    mana = {**effect(), "color": "W", "amount": 3}
    life = {"op": "life", "player": "$controller", "delta": 3}
    return mana, life


def upkeep_retained_quantity_effect(color, permanent_type):
    from ..characteristic_fragments import CharacteristicQuantityScope, CharacteristicQuantitySpec
    from ..object_predicate import ObjectQuerySpec
    from ..query_effect_amount_model import PublicQueryAmountSpec

    if type(color) is not str or color not in tuple("WUBRGC") or permanent_type not in _COUNTED_TYPES:
        raise ValueError("Retained upkeep mana requires one color and one current controlled permanent type")
    quantity = CharacteristicQuantitySpec(
        CharacteristicQuantityScope.CONTROLLER_ZONE,
        query=ObjectQuerySpec(zones=("battlefield",), types_all=(permanent_type,)),
    )
    return {
        **effect(), "color": color, "amount": PublicQueryAmountSpec(quantity).to_dict(),
        "spend_restriction": _NONARTIFACT_SPELL_PROHIBITED,
    }


def upkeep_retained_quantity_dependencies(instruction):
    from ..characteristic_fragments import CharacteristicQuantitySpec
    from ..public_quantity_mana_model import PUBLIC_QUANTITY_MANA_CAPABILITY
    from ..query_effect_amount_model import PUBLIC_QUERY_AMOUNT_CAPABILITY, PublicQueryAmountSpec

    if not isinstance(instruction, Mapping) or instruction.get("retain_until") != RETENTION:
        return ()
    try:
        quantity = PublicQueryAmountSpec.from_dict(instruction.get("amount")).quantity
        if not isinstance(quantity, CharacteristicQuantitySpec) or quantity.query is None:
            return ()
        permanent_type, = quantity.query.types_all
        expected = upkeep_retained_quantity_effect(instruction.get("color"), permanent_type)
    except (TypeError, ValueError, KeyError):
        return ()
    if FrozenMap(instruction) != FrozenMap(expected):
        return ()
    return (CAPABILITY, "mana.production.fixed_resolution", PUBLIC_QUANTITY_MANA_CAPABILITY,
            PUBLIC_QUERY_AMOUNT_CAPABILITY)


def program_dependencies(program):
    if (getattr(program, "active_zone", None) != "battlefield" or program.target_schema is not None
            or program.cost_schema is not None or program.handlers):
        raise ValueError("Turn-retained mana requires its complete untargeted battlefield trigger")
    scope = (program.event, thaw_value(program.event_condition), thaw_value(program.effects))
    if (program.event == "step.begin" and program.trigger_limit is None and len(program.effects) == 1
            and program.ability_id.startswith("trigger:") and FrozenMap(program.event_condition or {}) == _UPKEEP_CONDITION
            and (required := upkeep_retained_quantity_dependencies(program.effects[0]))):
        return required
    if scope == ("spell.cast", EVENT_CONDITION, [effect()]):
        return (CAPABILITY, "mana.production.fixed_resolution")
    if scope == ("creature.attacks", ATTACK_EVENT_CONDITION, list(attack_effects())) and program.trigger_limit is None:
        return (ATTACK_CAPABILITY, "mana.production.fixed_resolution")
    if scope == ("creature.attacks", ATTACK_EVENT_CONDITION, list(attack_life_effects())) and program.trigger_limit is None:
        return (ATTACK_LIFE_CAPABILITY, ATTACK_CAPABILITY, "mana.production.fixed_resolution", "life.change.effect")
    raise ValueError("Turn-retained mana requires an exact supported event and bundle")


def _validate_upkeep_quantity_resolution(host, instruction, item, program, source, *, actor):
    from ..semantic_runtime.context import semantic_source_context
    from ..semantic_runtime.query_effect_amounts import resolve_public_query_amount

    context = item.context
    copied = item.kind == "triggered_ability_copy"
    copy_ref = context.get("copied_from_stack")
    if (not host.semantic_program_is_current_trusted(program) or not item.source_object_id
            or context.get("event") != "step.begin" or context.get("step") != "upkeep"
            or context.get("player") != host.state.active_player
            or not copied and context.get("player") != actor
            or copied and (type(copy_ref) is not str or not copy_ref)
            or source.to_dict() != semantic_source_context(item, host.state.cards).to_dict()):
        raise ValueError("Counted retained mana lost its original upkeep occurrence")
    original = program.effects[0]
    current_amount = resolve_public_query_amount(host, original["amount"], item)
    if ((instruction.get("player"), instruction.get("source"), instruction.get("color"),
         instruction.get("amount"), instruction.get("spend_restriction"))
            != (actor, host._stack_source_ref(item), original["color"], current_amount, _NONARTIFACT_SPELL_PROHIBITED)):
        raise ValueError("Counted retained mana changed its controller, public amount or spending rule")


def validate_resolution(host, instruction, *, actor):
    from ..continuous_effect_state import ResolutionEffectSource

    source = ResolutionEffectSource.from_effect(instruction)
    item = next((item for item in host.state.stack if item.ref == source.stack_ref), None)
    if (item is None or item.kind not in {"triggered_ability", "triggered_ability_copy"} or item.controller != actor
            or item.context.get("currently_resolving") is not True):
        raise ValueError("Turn-retained mana lost its original resolving cast trigger")
    program = host.semantics.get(item.semantic_key)
    if program is None:
        raise ValueError("Turn-retained mana requires its compiled trigger")
    required = program_dependencies(program)
    if program.event == "step.begin":
        _validate_upkeep_quantity_resolution(host, instruction, item, program, source, actor=actor)
        return
    with_life = ATTACK_LIFE_CAPABILITY in required
    if item.kind != "triggered_ability" and not with_life:
        raise ValueError("Retained mana requires its original resolving trigger")
    if program.event == "creature.attacks":
        source_id = item.source_object_id
        source_present = source_id in host.state.cards
        if (item.context.get("event") != "creature.attacks" or not source_id
                or source.object_id != (source_id if source_present else None)
                or not host.semantic_program_is_current_trusted(program)):
            raise ValueError("Turn-retained attack mana lost its original trusted attacking source")
        allowed = (("W", 3, actor, None),) if with_life else (("R", 3, actor, None), ("G", 3, actor, None))
    else:
        allowed = (("R", 1, actor, None),)
    if (instruction.get("color"), instruction.get("amount"), instruction.get("player"),
            instruction.get("spend_restriction")) not in allowed:
        raise ValueError("Turn-retained mana changed its exact controller and output")


FIGHT_EXCESS_RED_FIELD = "fight_excess_red_version"
TURN_POOL_COLOR_FIELD = "turn_pool_color_retention_version"
FIGHT_EXCESS_RED_CAPABILITY = "mana.production.fight_excess_red"
TURN_POOL_COLOR_CAPABILITY = "mana.pool.turn_color_retention"


def turn_pool_red_instruction():
    return {"op": "mana", "player": "$controller", "color": "R", "amount": 0,
            TURN_POOL_COLOR_FIELD: 1}


def _exact_turn_pool_red_instruction(instruction, *, player):
    expected = {**turn_pool_red_instruction(), "player": player}
    payload = {key: value for key, value in instruction.items() if key != "_runtime_source"}
    return (payload == expected and type(payload.get(TURN_POOL_COLOR_FIELD)) is int
            and type(payload.get("amount")) is int)


def uses_fight_excess_red(effects):
    return any(FIGHT_EXCESS_RED_FIELD in effect or TURN_POOL_COLOR_FIELD in effect for effect in effects)


def fight_excess_red_node_dependencies(effects, target_schema, mechanics):
    from ..replacement.immutable import FrozenMap
    from .creature_power_damage_capability_shapes import fixed_creature_power_damage_node_capabilities

    if len(effects) != 2 or not _exact_turn_pool_red_instruction(effects[1], player="$controller"):
        raise ValueError("Fight excess mana requires the original two ordered spell instructions")
    fight = dict(effects[0])
    version = fight.pop(FIGHT_EXCESS_RED_FIELD, None)
    target = thaw_value(FrozenMap(target_schema)) if target_schema is not None else None
    required = fixed_creature_power_damage_node_capabilities(
        effects=(fight,), target_schema=target, mechanic_ids=mechanics,
    )
    groups = target.get("groups", ()) if isinstance(target, dict) else ()
    if (type(version) is not int or version != 1 or fight.get("kind") != "fight" or not required
            or len(groups) != 2 or [group.get("controller_relation") for group in groups] != ["you", "opponent"]
            or any(group.get("count") != 1 for group in groups)):
        raise ValueError("Fight excess mana lost its controlled-versus-opponent fight")
    return (*required, FIGHT_EXCESS_RED_CAPABILITY, TURN_POOL_COLOR_CAPABILITY, "mana.production.fixed_resolution")


def fight_excess_red_program_dependencies(program):
    if not uses_fight_excess_red(program.effects):
        return ()
    if (program.event != "resolve" or program.active_zone != "stack"
            or program.handlers or program.cost_schema is not None):
        raise ValueError("Fight excess mana requires its original resolving spell")
    return fight_excess_red_node_dependencies(program.effects, program.target_schema, program.coverage)


def apply_turn_pool_red(host, effect, *, actor):
    from ..continuous_effect_state import ResolutionEffectSource
    from ..mana_provenance import TURN_POOL_COLOR_STAT

    marker = ResolutionEffectSource.from_effect(effect)
    item = next((item for item in host.state.stack if item.ref == marker.stack_ref), None)
    program = host.semantics.get(item.semantic_key) if item is not None else None
    if (item is None or item.kind not in {"spell", "spell_copy"} or item.controller != actor
            or item.context.get("currently_resolving") is not True or program is None
            or not host.semantic_program_is_current_trusted(program)
            or not fight_excess_red_program_dependencies(program)
            or not _exact_turn_pool_red_instruction(effect, player=actor)):
        raise ValueError("Turn red retention requires its original resolving spell")
    host.state.players[actor].stats[TURN_POOL_COLOR_STAT] = host.state.turn_sequence
