"""Copy one declared controlled creature using the current committed spell count."""

from collections.abc import Mapping

from ..replacement.immutable import FrozenMap, thaw_value
from ..token_copy_recipes import TokenCopyRecipeSpec


CAPABILITY = "token.creation.cast_history.copy_batch"
MECHANIC = "target-token-copies-by-current-spell-casts"
AMOUNT_KIND = "controller_instant_sorcery_cast_count_plus_one"
_AMOUNT = {"kind": AMOUNT_KIND, "schema_version": 1}
_CONDITION = FrozenMap({"all": [
    {"field": "player", "op": "eq", "value": "$source.controller"},
    {"field": "step", "op": "eq", "value": "beginning_combat"},
]})
_COPY_MECHANICS = ("cr-111-tokens", "fixed-token-production", "fixed-token-copy", "cr-707-copying-objects")


def target_schema():
    return {"zones": ["battlefield"], "categories": ["permanent"], "count": 1,
            "types_any": ["creature"], "controller_relation": "you", "source_exclusion": True}


def effect():
    recipe = TokenCopyRecipeSpec("target", cleanup="exile_next_end_step", temporary_keywords=("Haste",))
    return {"op": "create_token", "controller": "$controller", "quantity": dict(_AMOUNT), "copy_spec": recipe.to_dict()}


def template(text):
    if "the number of instant and sorcery spells" not in text.casefold():
        return None
    from ..native_rules import native
    native_cast_history_token_copy_text = native.native_cast_history_token_copy_text

    if not native_cast_history_token_copy_text(text):
        return None
    return "fixed-current-cast-history-token-copy-v1", (effect(),), target_schema(), (MECHANIC, *_COPY_MECHANICS)


def node_dependencies(effects, schema, mechanics):
    if (not {MECHANIC, *_COPY_MECHANICS}.issubset(mechanics) or len(effects) != 1
            or FrozenMap(effects[0]) != FrozenMap(effect()) or thaw_value(schema) != target_schema()
            or type(effects[0]["quantity"].get("schema_version")) is not int):
        return ()
    from .token_creation_capability_shapes import fixed_token_creation_node_capabilities

    fixed = {**effects[0], "quantity": 1}
    ordinary = fixed_token_creation_node_capabilities(
        effects=(fixed,), target_schema=schema, mechanic_ids=set(_COPY_MECHANICS),
    )
    return (CAPABILITY, "condition.history.fixed_public_query", *ordinary) if ordinary else ()


def uses(value):
    return isinstance(value, Mapping) and value.get("kind") == AMOUNT_KIND


def runtime_dependencies(program):
    if (CAPABILITY not in program.capability_dependencies
            and not any(uses(item.get("quantity")) for item in program.effects)):
        return ()
    required = node_dependencies(program.effects, program.target_schema, set(program.coverage))
    if (not required or (program.event, program.active_zone) != ("step.begin", "battlefield")
            or FrozenMap(program.event_condition or {}) != _CONDITION or program.cost_schema is not None
            or program.handlers or program.trigger_limit is not None):
        raise ValueError("Cast-count copies require the original beginning-of-combat trigger")
    return required


def resolve(host, value, item):
    from ..native_rules import native
    native_controller_instant_sorcery_cast_count = native.native_controller_instant_sorcery_cast_count

    if (FrozenMap(value) != FrozenMap(_AMOUNT) or type(value.get("schema_version")) is not int
            or item.kind not in {"triggered_ability", "triggered_ability_copy"}
            or item.context.get("event") != "step.begin" or len(item.targets) != 1
            or item.context.get("targets_revalidated") is not True):
        raise ValueError("Cast-count copies require their current original target")
    history = host.state.turn_history
    if history is None or history.schema_version != 1 or history.turn_sequence != host.state.turn_sequence:
        raise ValueError("Cast-count copies require current committed turn history")
    casts = [(event.actor, list(event.types)) for event in history.events if event.kind == "spell_cast"]
    return 1 + native_controller_instant_sorcery_cast_count(item.controller, casts)
