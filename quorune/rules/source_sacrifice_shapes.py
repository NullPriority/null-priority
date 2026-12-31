"""Re-derive source-sacrifice authority from the versioned executable payload."""
from collections.abc import Mapping

from ..source_sacrifice_model import (
    CAST_PARTICIPANT_SACRIFICE_DRAW_VERSION, FORMER_ATTACHMENT_SACRIFICE_VERSION,
    ESCAPE_ENTRY_SACRIFICE_VERSION, sacrifice_unless_escaped_effect,
    SACRIFICE_FREE_SUBSET_VERSION,
    PAID_ENTRY_SACRIFICE_VERSION, SACRIFICE_TOKEN_CAPABILITY, SACRIFICE_TOKEN_VERSION,
    sacrifice_for_spirits_effect, sacrifice_spirit_group,
    REFLEXIVE_SEARCH_SACRIFICE_VERSION, SOURCE_SACRIFICE_FIELD, SOURCE_SACRIFICE_MECHANIC,
    UNATTACHMENT_EVENT, fixed_source_sacrifice_dependencies,
)
from .rdup_5_common import controller_upkeep_condition


def controlled_creature_death_condition():
    return {"all": [
        {"field": "controller", "op": "eq", "value": "$source.controller"},
        {"field": "types", "op": "contains_any", "value": ["creature"]},
    ]}


def sacrifice_token_dependencies():
    from .token_creation_capability_shapes import fixed_token_creation_node_capabilities, token_creation_component_mechanics

    effects = (sacrifice_spirit_group(),)
    mechanics = token_creation_component_mechanics(effects, set())
    token = fixed_token_creation_node_capabilities(effects=effects, target_schema=None, mechanic_ids=mechanics)
    if "token.creation.fixed_definition" not in token:
        raise ValueError("The sacrifice result requires its complete token definition")
    return tuple(dict.fromkeys((*fixed_source_sacrifice_dependencies(sacrifice_for_spirits_effect()), *token)))


def _check_sacrifice_token_program(program):
    from ..replacement.immutable import FrozenMap

    if ((program.event, program.active_zone) != ("permanent.graveyard", "battlefield")
            or FrozenMap(program.event_condition or {}) != FrozenMap(controlled_creature_death_condition())
            or program.handlers or program.target_schema is not None or program.cost_schema is not None
            or program.trigger_limit is not None or len(program.effects) != 1
            or FrozenMap(program.effects[0]) != FrozenMap(sacrifice_for_spirits_effect())):
        raise ValueError("The source sacrifice and fixed token group require each controlled creature death")
    return sacrifice_token_dependencies()


def fixed_source_sacrifice_node_capabilities(*, effects, target_schema, mechanic_ids):
    if target_schema is not None or SOURCE_SACRIFICE_MECHANIC not in mechanic_ids:
        return ()
    if len(effects) == 2:
        from ..source_sacrifice_model import fixed_source_sacrifice_effect
        from ..library_search_model import FIXED_CREATURE_GROUP_BATTLEFIELD_SEARCH_VERSION
        from .library_search_capability_shapes import fixed_counted_library_search_node_capabilities

        if (effects[0] != fixed_source_sacrifice_effect() or type(effects[0][SOURCE_SACRIFICE_FIELD]) is not int
                or effects[0]["tapped"] is not False
                or effects[1].get("schema_version") != FIXED_CREATURE_GROUP_BATTLEFIELD_SEARCH_VERSION):
            return ()
        search = fixed_counted_library_search_node_capabilities(
            effects=effects[1:], target_schema=None, mechanic_ids=mechanic_ids,
        )
        return (*fixed_source_sacrifice_dependencies(effects[0]), *search) if search else ()
    if len(effects) != 1:
        return ()
    try:
        return fixed_source_sacrifice_dependencies(effects[0])
    except (TypeError, ValueError):
        return ()


def uses_opponent_threshold_search(effects):
    from ..library_search_model import FIXED_CREATURE_GROUP_BATTLEFIELD_SEARCH_VERSION

    return any(effect.get("op") == "search"
               and effect.get("schema_version") == FIXED_CREATURE_GROUP_BATTLEFIELD_SEARCH_VERSION for effect in effects)


def uses_fixed_source_sacrifice_sequence(effects):
    return (bool(effects) and SOURCE_SACRIFICE_FIELD in effects[0]
            and (len(effects) == 1 or uses_opponent_threshold_search(effects)))


def _opponent_threshold_search_dependencies(program):
    from ..continuous_conditions import (
        FIXED_PUBLIC_STATE_INTERVENING_CONDITION_FIELD, FixedPublicStateConditionKind,
        FixedPublicStateConditionSpec, FixedPublicStateFact,
    )
    from ..player_maximum_model import OPPONENT_CREATURE_THRESHOLD_CAPABILITY
    from ..replacement.immutable import FrozenMap, thaw_value

    if ((program.event, program.active_zone) != ("step.begin", "battlefield")
            or program.cost_schema is not None or program.handlers or not isinstance(program.event_condition, Mapping)):
        raise ValueError("Opponent threshold search requires its original unpriced battlefield upkeep")
    raw = thaw_value(FrozenMap(program.event_condition))
    conditions = raw.get("all")
    schedule = controller_upkeep_condition()
    if set(raw) != {"all"} or not isinstance(conditions, list) or len(conditions) != 2 or conditions[0] != schedule:
        raise ValueError("Opponent threshold search requires its controller's upkeep")
    public = conditions[1]
    if (not isinstance(public, Mapping) or set(public) != {"field", "op", "value", "condition"}
            or public["field"] != FIXED_PUBLIC_STATE_INTERVENING_CONDITION_FIELD
            or public["op"] != "truthy" or public["value"] is not True):
        raise ValueError("Opponent threshold search requires an intervening public condition")
    condition = FixedPublicStateConditionSpec.from_dict(public["condition"])
    if (condition.kind is not FixedPublicStateConditionKind.PUBLIC_FACT_AT_LEAST
            or condition.fact is not FixedPublicStateFact.OPPONENT_CREATURE_COUNT_MAXIMUM):
        raise ValueError("Opponent threshold search needs its independent per-opponent creature count")
    required = fixed_source_sacrifice_node_capabilities(
        effects=program.effects, target_schema=program.target_schema, mechanic_ids=program.coverage,
    )
    if not required:
        raise ValueError("Opponent threshold search requires its original sacrifice and simultaneous search sequence")
    return (*required, OPPONENT_CREATURE_THRESHOLD_CAPABILITY,
            "trigger.condition.fixed_public_state", "trigger.effect.fixed_event", "trigger.placement.apnap")


def fixed_source_sacrifice_runtime_dependencies(program):
    from .effect_shape_walkers import nested_effects

    if uses_opponent_threshold_search(nested_effects((program.effects, program.handlers))):
        return _opponent_threshold_search_dependencies(program)

    required = set()
    versions = set()

    def visit(value):
        if isinstance(value, Mapping):
            required.update(fixed_source_sacrifice_dependencies(value))
            if SOURCE_SACRIFICE_FIELD in value:
                versions.add(value[SOURCE_SACRIFICE_FIELD])
            for child in value.values():
                visit(child)
        elif isinstance(value, (list, tuple)):
            for child in value:
                visit(child)
    visit((program.effects, program.handlers))
    if SACRIFICE_FREE_SUBSET_VERSION in versions:
        from .counter_threshold_reset import require_sacrifice_subset

        required.update(require_sacrifice_subset(program))
    if SACRIFICE_TOKEN_VERSION in versions or SACRIFICE_TOKEN_CAPABILITY in getattr(program, "capability_dependencies", ()):
        required.update(_check_sacrifice_token_program(program))
    if required and program.active_zone != 'battlefield':
        raise ValueError('Fixed source sacrifice requires its represented battlefield source')
    from ..source_entry_cast_information import PAID_COLOR_SACRIFICE_MECHANIC

    paid = PAID_ENTRY_SACRIFICE_VERSION in versions
    if paid != (PAID_COLOR_SACRIFICE_MECHANIC in getattr(program, "coverage", ())):
        raise ValueError("A mana-guarded sacrifice must keep its entry payment reader")
    if paid and (program.event != "permanent.enter.self" or program.event_condition is not None
                 or program.target_schema is not None or program.cost_schema is not None or program.handlers
                 or len(program.effects) != 1 or program.trigger_limit is not None
                 or program.effects[0].get(SOURCE_SACRIFICE_FIELD) != PAID_ENTRY_SACRIFICE_VERSION):
        raise ValueError("The sacrifice exception is checked on resolution of the unconditional entry trigger")
    if ESCAPE_ENTRY_SACRIFICE_VERSION in versions and (
        program.event != "permanent.enter.self" or program.event_condition is not None
        or program.target_schema is not None or getattr(program, "cost_schema", None) is not None
        or program.handlers or tuple(program.effects) != (sacrifice_unless_escaped_effect(),)
    ):
        raise ValueError("Escape sacrifice requires the original entry and its single resolving result")
    if FORMER_ATTACHMENT_SACRIFICE_VERSION in versions and (
        program.event != UNATTACHMENT_EVENT or program.target_schema is not None
        or getattr(program, 'cost_schema', None) is not None or program.handlers or len(program.effects) != 1
        or program.effects[0].get(SOURCE_SACRIFICE_FIELD) != FORMER_ATTACHMENT_SACRIFICE_VERSION
        or program.event_condition != {'field': 'card', 'op': 'eq', 'value': '$source.ref'}
    ):
        raise ValueError('Former attachment sacrifice requires its single untargeted source unattachment frame')
    if CAST_PARTICIPANT_SACRIFICE_DRAW_VERSION in versions and (
        program.event != 'spell.cast' or program.event_condition is not None
        or program.target_schema is not None or getattr(program, 'cost_schema', None) is not None
        or program.handlers or len(program.effects) != 1
        or program.effects[0].get(SOURCE_SACRIFICE_FIELD) != CAST_PARTICIPANT_SACRIFICE_DRAW_VERSION
    ):
        raise ValueError('Source sacrifice draw requires its single unqualified spell-cast frame')
    from .source_sacrifice_reflexive_search import CAPABILITY, validate_parent

    if REFLEXIVE_SEARCH_SACRIFICE_VERSION in versions or CAPABILITY in program.capability_dependencies:
        validate_parent(program)
    return tuple(sorted(required))


def is_closed_fixed_source_sacrifice_program(program):
    required = fixed_source_sacrifice_node_capabilities(effects=program.effects,
        target_schema=program.target_schema, mechanic_ids=program.coverage)
    if required and program.effects[0].get(SOURCE_SACRIFICE_FIELD) in {
        CAST_PARTICIPANT_SACRIFICE_DRAW_VERSION, REFLEXIVE_SEARCH_SACRIFICE_VERSION, SACRIFICE_TOKEN_VERSION,
        SACRIFICE_FREE_SUBSET_VERSION,
    }:
        try:
            fixed_source_sacrifice_runtime_dependencies(program)
        except (TypeError, ValueError):
            return False
    return bool(required) and set(required) <= set(program.capability_dependencies)
