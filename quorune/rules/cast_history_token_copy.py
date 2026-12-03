"""Bind current-turn instant and sorcery casts to one closed temporary copy recipe."""

from ..public_history_query_model import PUBLIC_HISTORY_QUERY_CAPABILITY, PublicHistoryQuerySpec, public_history_query_value
from ..replacement.immutable import thaw_value
from ..token_copy_recipes import TokenCopyRecipeSpec
from .effect_shape_walkers import nested_effects


FIELD = "controller_cast_history_copy"
CAPABILITY = "token.creation.controller_cast_history_copies"
TEMPLATE = "own-combat-cast-history-creature-copies-v1"
MECHANICS = ("cr-111-tokens", "cr-115-targets", "cr-603-handling-triggered-abilities",
             "cr-707-copying-objects", "fixed-token-copy", "fixed-token-production", "haste")
_QUERY = PublicHistoryQuerySpec("spell_cast", types_any=("instant", "sorcery"))


def target_schema():
    return {"zones": ["battlefield"], "categories": ["permanent"], "count": 1,
            "types_any": ["creature"], "controller_relation": "you", "source_exclusion": True}


def combat_condition():
    return {"all": [{"field": "player", "op": "eq", "value": "$source.controller"},
                    {"field": "step", "op": "eq", "value": "beginning_combat"}]}


def history_copy_effect():
    recipe = TokenCopyRecipeSpec(origin="target", cleanup="exile_next_end_step", temporary_keywords=("Haste",))
    return {"op": "create_token", "controller": "$controller", "quantity": 1, "copy_spec": recipe.to_dict(),
            FIELD: {"schema_version": 1, "query": _QUERY.to_dict()}}


def copy_history_capabilities(effect, schema):
    if thaw_value(effect) != history_copy_effect() or type(effect.get("quantity")) is not int:
        return ()
    if (thaw_value(schema) != target_schema() or type(schema.get("count")) is not int
            or type(effect[FIELD].get("schema_version")) is not int):
        return ()
    try:
        if PublicHistoryQuerySpec.from_dict(effect[FIELD]["query"]) != _QUERY:
            return ()
    except (TypeError, ValueError, KeyError):
        return ()
    from .token_creation_capability_shapes import _copy_recipe_capabilities

    base = {key: value for key, value in effect.items() if key != FIELD}
    owned = _copy_recipe_capabilities(base, schema, set(MECHANICS))
    return (CAPABILITY, PUBLIC_HISTORY_QUERY_CAPABILITY, "trigger.effect.fixed_event", "trigger.placement.apnap",
            *owned) if owned else ()


def copy_history_program_dependencies(program):
    if (CAPABILITY not in program.capability_dependencies
            and not any(FIELD in effect for effect in nested_effects((program.effects, program.handlers)))):
        return ()
    required = copy_history_capabilities(program.effects[0], program.target_schema) if len(program.effects) == 1 else ()
    if (not required or (program.event, program.active_zone) != ("step.begin", "battlefield")
            or program.cost_schema is not None or program.handlers
            or thaw_value(program.event_condition) != combat_condition()):
        raise ValueError("Cast-history copies require the exact normal own-combat trigger and controlled target")
    return required


def bind_cast_history_copy(host, item, raw_effect):
    if FIELD not in raw_effect:
        return raw_effect
    program = host.semantics.get(item.semantic_key) if item.semantic_key else None
    if (program is None or not host.semantic_program_is_current_trusted(program)
            or not set(copy_history_program_dependencies(program)) <= set(program.capability_dependencies)
            or raw_effect != program.effects[0] or item.kind != "triggered_ability"
            or item.context.get("event") != "step.begin" or item.context.get("step") != "beginning_combat"
            or item.context.get("player") != item.controller):
        raise ValueError("Cast-history copies lost their trusted original combat trigger")
    casts = public_history_query_value(host.state, item.controller, _QUERY)
    if type(casts) is not int or casts < 0:
        raise ValueError("Cast-history copies need this turn's committed instant and sorcery facts")
    return {**{key: value for key, value in raw_effect.items() if key != FIELD}, "quantity": casts + 1}
