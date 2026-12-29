"""Independent target/query/result ownership for a target-player public quantity."""
from collections.abc import Mapping
from ..native_rules import native
from ..target_player_query_amount_model import (
    TargetPlayerQueryAmountSpec,TARGET_PLAYER_QUERY_AMOUNT_KIND as KIND,
    TARGET_PLAYER_QUERY_AMOUNT_CAPABILITY as CAP, SCOPED_TARGET_PLAYER_QUERY_VERSION, target_player_creature_count_amount,
)
from ..query_effect_amount_model import PUBLIC_QUERY_AMOUNT_CAPABILITY
from ..characteristic_fragments import characteristic_quantity_capabilities
from ..replacement.immutable import FrozenMap, thaw_value
from .condition_schema_common import (
    controller_step_condition,
    opponent_player_target_schema,
)
from .rdup_5_common import is_closed_typed_program


TARGET_PLAYER_CREATURE_TOKENS_CAPABILITY = "token.creation.target_player_creature_count"
TARGET_CREATURE_LOSS_WIPE_CAPABILITY = "resolution.effect.target_creature_count_loss_then_destroy"
TARGET_CREATURE_LOSS_WIPE_MECHANIC = "target-creature-count-loss-then-destroy"
TARGET_CREATURE_LOSS_WIPE_TEMPLATE = TARGET_CREATURE_LOSS_WIPE_MECHANIC + "-v1"
MAIN_PHASE_OPPONENT_MANA_CAPABILITY = "mana.production.once_per_turn_targeted_main_phase"
MAIN_PHASE_OPPONENT_MANA_LIMIT_VERSION = 5
MAIN_PHASE_OPPONENT_MANA_TEMPLATE = "optional-main-phase-opponent-basic-type-mana-v1"
_BASIC_LAND_SUBTYPES = frozenset({"plains", "island", "swamp", "mountain", "forest"})


def main_phase_opponent_mana_condition():
    return controller_step_condition("main")


def main_phase_opponent_mana_target_schema():
    return opponent_player_target_schema()


def main_phase_opponent_mana_effect(subtype):
    from ..characteristic_fragments import CharacteristicQuantityScope, CharacteristicQuantitySpec
    from ..object_predicate import ObjectQuerySpec
    from ..query_effect_amount_model import PublicQueryAmountSpec
    from ..variable_resolution_mana_model import MANA_COLORS, VariableResolutionManaChoiceSpec

    if subtype not in _BASIC_LAND_SUBTYPES:
        raise ValueError("Main-phase mana needs one canonical basic land type")
    query = ObjectQuerySpec(zones=("battlefield",), types_all=("land",), subtypes_all=(subtype,))
    quantity = CharacteristicQuantitySpec(scope=CharacteristicQuantityScope.CONTROLLER_ZONE, query=query)
    amount = TargetPlayerQueryAmountSpec(PublicQueryAmountSpec(quantity)).to_dict()
    return VariableResolutionManaChoiceSpec("one_color", tuple(sorted(MANA_COLORS)), amount, optional=True).effect()


def main_phase_opponent_mana_requirements(effects, schema):
    from ..resolution_mana_model import RESOLUTION_MANA_CHOICE_CAPABILITY
    from ..variable_resolution_mana_model import VariableResolutionManaChoiceSpec, VARIABLE_RESOLUTION_MANA_CAPABILITY

    if len(effects) != 1 or thaw_value(schema) != main_phase_opponent_mana_target_schema():
        return ()
    effect, = effects
    if type(schema["count"]) is not int:
        return ()
    try:
        spec = VariableResolutionManaChoiceSpec.from_effect(effect)
        amount = TargetPlayerQueryAmountSpec.from_dict(spec.amount)
        subtype, = amount.amount.quantity.query.subtypes_all
        if thaw_value(effect) != main_phase_opponent_mana_effect(subtype):
            return ()
    except (TypeError, ValueError, KeyError):
        return ()
    return tuple(sorted({
        MAIN_PHASE_OPPONENT_MANA_CAPABILITY, RESOLUTION_MANA_CHOICE_CAPABILITY, VARIABLE_RESOLUTION_MANA_CAPABILITY,
        "trigger.placement.apnap", "trigger.usage.once_per_turn_optional_result", "target.revalidate_resolution",
        *target_player_query_value_dependencies(effect["amount"]),
    }))


def has_main_phase_opponent_mana(program):
    from ..variable_resolution_mana_model import is_optional_target_mana_choice

    return any(is_optional_target_mana_choice(effect) for effect in program.effects)


def main_phase_opponent_mana_program_requirements(program):
    if (
        (program.event, program.active_zone) != ("step.begin", "battlefield")
        or thaw_value(program.event_condition) != main_phase_opponent_mana_condition()
        or thaw_value(program.trigger_limit) != {
            "schema_version": MAIN_PHASE_OPPONENT_MANA_LIMIT_VERSION, "kind": "optional_result_once_per_turn",
        }
        or program.cost_schema is not None or program.handlers
    ):
        raise ValueError("Optional opponent mana requires its original main-phase trigger and success limit")
    required = main_phase_opponent_mana_requirements(program.effects, program.target_schema)
    if not required:
        raise ValueError("Optional opponent mana requires one legal opponent, subtype count and one color choice")
    return required


def target_player_query_value_dependencies(value):
    if not isinstance(value,Mapping) or value.get('kind')!=KIND:return ()
    spec=TargetPlayerQueryAmountSpec.from_dict(value)
    scoped = (TARGET_PLAYER_CREATURE_TOKENS_CAPABILITY,) if spec.schema_version == SCOPED_TARGET_PLAYER_QUERY_VERSION else ()
    return tuple(sorted({CAP, PUBLIC_QUERY_AMOUNT_CAPABILITY, *scoped,
                         *characteristic_quantity_capabilities(spec.amount.quantity)}))


def _player_schema_is_closed(schema):
    raw=thaw_value(schema)
    return isinstance(raw,Mapping) and type(raw.get('count')) is int and any(raw=={
        'zones':['player'],'categories':['player'],'player_relation':relation,'count':1}
        for relation in ('any','opponent'))


def _target_player_damage_capabilities(effect, schema):
    """The same player supplies the public count and receives one damage event."""
    value = effect.get("amount")
    if (not isinstance(value, Mapping) or value.get("kind") != KIND
            or set(effect) != {"op", "source", "target", "amount"}
            or effect["source"] != "$source" or effect["target"] != "$target.0"):
        return ()
    from ..external_entry_state_model import PERMANENT_CARD_TYPES
    from ..object_predicate import ObjectQuerySpec
    from .damage_capability_shapes import fixed_damage_node_capabilities

    target = thaw_value(schema)
    if (not isinstance(target, Mapping) or type(target.get("count")) is not int
            or target.get("categories") != ["player"]):
        return ()
    try:
        spec = TargetPlayerQueryAmountSpec.from_dict(value)
    except (KeyError, TypeError, ValueError):
        return ()
    quantity = spec.amount.quantity
    query = quantity.query
    if (spec.schema_version != 1 or spec.amount.coefficient != 2 or quantity.schema_version != 1
            or (len(query.colors_all), len(query.colors_any)) not in {(1, 0), (0, 2)}
            or not set(query.colors_all or query.colors_any) <= set("WUBRG")):
        return ()
    colors = dict(colors_all=query.colors_all, colors_any=query.colors_any)
    if query not in (
        ObjectQuerySpec(zones=("battlefield",), types_all=("creature",), **colors),
        ObjectQuerySpec(zones=("battlefield",), **colors),
        ObjectQuerySpec(zones=("battlefield",), types_any=tuple(sorted(PERMANENT_CARD_TYPES)), **colors),
    ):
        return ()
    base = fixed_damage_node_capabilities(
        effects=({**effect, "amount": spec.amount.coefficient},), target_schema=target,
        mechanic_ids=("cr-120-damage", "cr-115-targets"),
    )
    return tuple(sorted({*base, *target_player_query_value_dependencies(value)})) if base else ()


def _target_player_creature_token_capabilities(effect, schema):
    from .token_creation_capability_shapes import fixed_token_creation_node_capabilities

    amount = effect.get("quantity")
    if (schema["player_relation"] != "any" or effect.get("controller") != "$controller"
            or not isinstance(amount, Mapping) or amount.get("kind") != KIND):
        return ()
    spec = TargetPlayerQueryAmountSpec.from_dict(amount)
    if spec != target_player_creature_count_amount():
        return ()
    fixed = {**effect, "quantity": 2}
    base = fixed_token_creation_node_capabilities(
        effects=(fixed,), target_schema=None, mechanic_ids=("cr-111-tokens",),
    )
    if not base:
        return ()
    return (*target_player_query_value_dependencies(amount), "target.revalidate_resolution", *base)


def creature_loss_wipe_target_schema():
    return opponent_player_target_schema()


def creature_loss_wipe_effects():
    from ..affected_permanents import AffectedPermanentSetSpec
    from ..characteristic_fragments import CharacteristicQuantityScope, CharacteristicQuantitySpec
    from ..object_predicate import ObjectQuerySpec
    from ..query_effect_amount_model import PublicQueryAmountSpec

    query = ObjectQuerySpec(zones=("battlefield",), types_all=("creature",))
    quantity = CharacteristicQuantitySpec(scope=CharacteristicQuantityScope.CONTROLLER_ZONE, query=query)
    amount = TargetPlayerQueryAmountSpec(PublicQueryAmountSpec(quantity)).to_dict()
    return (
        {"op": "lose_life", "player": "$target.0", "amount": amount},
        {"op": "destroy_all", "source": "$source", "set": AffectedPermanentSetSpec(query=query).to_dict()},
    )


def _creature_loss_wipe_dependencies(effects, target_schema):
    if (len(effects) != 2 or not isinstance(target_schema, Mapping) or type(target_schema.get("count")) is not int
            or FrozenMap(target_schema) != FrozenMap(creature_loss_wipe_target_schema())
            or thaw_value(effects) != list(creature_loss_wipe_effects())):
        return ()
    return (TARGET_CREATURE_LOSS_WIPE_CAPABILITY, "permanent.destroy.fixed_set", "life.change.effect",
            "target.revalidate_resolution", *target_player_query_value_dependencies(effects[0]["amount"]))


def tapped_permanent_loss(kind):
    """Bind the counted battlefield and the loss recipient to the same seat."""
    from ..characteristic_fragments import CharacteristicQuantityScope, CharacteristicQuantitySpec
    from ..object_predicate import ObjectQuerySpec
    from ..query_effect_amount_model import PublicQueryAmountSpec
    from ..target_player_query_amount_model import TARGET_PLAYER_QUERY_AMOUNT_MECHANIC

    if kind not in ("artifact", "creature", "land"):
        raise ValueError("Unsupported tapped permanent type")
    query = ObjectQuerySpec(zones=("battlefield",), types_all=(kind,), tapped=True)
    quantity = CharacteristicQuantitySpec(scope=CharacteristicQuantityScope.CONTROLLER_ZONE, query=query)
    amount = TargetPlayerQueryAmountSpec(PublicQueryAmountSpec(quantity)).to_dict()
    effect = {"op": "lose_life", "player": "$target.0", "amount": amount}
    schema = {"zones": ["player"], "categories": ["player"], "player_relation": "any", "count": 1}
    mechanics = (TARGET_PLAYER_QUERY_AMOUNT_MECHANIC, "cr-115-targets", "cr-119-life")
    return "target-player-public-query-result-v1", (effect,), schema, mechanics


def target_player_query_node_capabilities(*,effects,target_schema,mechanic_ids=(),**kwargs):
    if len(effects) == 2:
        from .graveyard_draw_loss import dependencies
        return dependencies(effects, target_schema) or _creature_loss_wipe_dependencies(effects, target_schema)
    if len(effects) == 1 and effects[0].get("op") == "damage":
        if kwargs.get("cost_schema") is not None:
            return ()
        return _target_player_damage_capabilities(effects[0], target_schema)
    if len(effects)!=1 or not _player_schema_is_closed(target_schema):return ()
    from ..variable_resolution_mana_model import is_optional_target_mana_choice
    effect=effects[0]
    if is_optional_target_mana_choice(effect):
        return main_phase_opponent_mana_requirements(effects, target_schema)
    op=effect.get('op')
    if op == "create_token":
        try:
            return _target_player_creature_token_capabilities(effect, target_schema)
        except (TypeError, ValueError, KeyError):
            return ()
    slot={'draw':'count','life':'delta','lose_life':'amount'}.get(op)
    value=effect.get(slot) if slot else None
    if not isinstance(value,Mapping) or value.get('kind')!=KIND:return ()
    try:
        spec=TargetPlayerQueryAmountSpec.from_dict(value)
        if spec.schema_version != 1:
            return ()
        if op == "lose_life":
            kind, = spec.amount.quantity.query.types_all
            _, expected, schema, _ = tapped_permanent_loss(kind)
            if not native.native_turn_result_fields(effects, target_schema, expected, schema):
                return ()
        projected={**effect,slot:2*spec.amount.coefficient}
        recipient=effect.get('player')
        if recipient not in ('$controller','$target.0'):return ()
        frame=target_schema if recipient=='$target.0' else None
        if op=='draw':
            from .node_capability_shapes import fixed_draw_node_capabilities
            base=fixed_draw_node_capabilities(effects=(projected,),target_schema=frame,
                mechanic_ids=('cr-121-drawing-a-card','cr-115-targets'))
        else:
            from .fixed_controller_effect_shapes import fixed_life_node_capabilities
            base=fixed_life_node_capabilities(effects=(projected,),target_schema=frame,
                mechanic_ids=('cr-119-life','cr-115-targets'))
        if not base:return ()
        return tuple(sorted({*target_player_query_value_dependencies(value),'target.revalidate_resolution',*base}))
    except (ValueError,TypeError,KeyError):return ()


def target_player_query_program_dependencies(program):
    if has_main_phase_opponent_mana(program):
        return main_phase_opponent_mana_program_requirements(program)
    found=[effect for effect in program.effects if isinstance(effect,Mapping)
        and any(isinstance(value,Mapping) and value.get('kind')==KIND for value in effect.values())]
    if not found:return ()
    if any(effect.get("op") == "damage" for effect in found):
        from .spell_closure_common import is_unconditional_direct_spell_program

        if not is_unconditional_direct_spell_program(program):
            raise ValueError("A targeted color count requires its original resolving damage spell")
    from .graveyard_draw_loss import dependencies
    if any(isinstance(v, Mapping) and v.get("kind") == KIND and v.get("schema_version") == 3
           for effect in found for v in effect.values()):
        required = dependencies(program.effects, program.target_schema)
        if (not required or (program.event, program.active_zone) != ("creature.dies.self", "battlefield")
                or program.event_condition or program.cost_schema is not None or program.handlers):
            raise ValueError("Expected one targeted self-death draw and life loss")
        return required
    if not ((program.event=='resolve' and program.active_zone=='stack' and str(program.ability_id).startswith('spell:'))
            or (program.event=='permanent.enter.self' and program.active_zone=='battlefield')):
        raise ValueError('Target public query requires its represented spell or self-entry result frame')
    required=target_player_query_node_capabilities(effects=program.effects,target_schema=program.target_schema)
    if not required:raise ValueError('Target public query requires one player target and a complete ordinary result')
    return required


def is_closed_target_player_query_program(program):
    return is_closed_typed_program(target_player_query_program_dependencies, program)
