from __future__ import annotations

"""Fixed turn-duration results for a sealed battlefield entry."""

from collections.abc import Mapping

from ..event_counter_reference import EVENT_ENTRY_OBJECT
from ..replacement.immutable import FrozenMap, thaw_value
from ..saddle import SADDLE_CAPABILITY, SADDLE_OPERATION
from .effect_shape_walkers import contains_nested_key


ENTRY_PERMANENT_RESULT_CAPABILITY = "resolution.event_object.fixed_entry_permanent_result"
ENTRY_PERMANENT_RESULT_MECHANIC = "fixed-entry-permanent-result"
ENTRY_ANIMATION_OPERATION = "add_types_until_end_of_turn"
TAPPED_ENTRY_UNTAP_OPERATION = "untap"
TAPPED_ENTRY_UNTAP_CAPABILITY = "trigger.event.tapped_entry_untap"
TAPPED_ENTRY_VARIANT = "controlled_permanent_entered_tapped"
TAPPED_ENTRY_FIELD = "entered_tapped"
UNTAPPED_ENTRY_TAP_VARIANT = "opponent_artifact_or_creature_enters_untapped"
UNTAPPED_ENTRY_TAP_TEMPLATE = "untapped-opponent-entry-tap-or-token-v1"
UNTAPPED_ENTRY_TAP_FIELD = "untapped_entry_tap_or_token_version"
UNTAPPED_ENTRY_TAP_CAPABILITY = "resolution.choice.untapped_opponent_entry_tap_or_token"


def untapped_opponent_entry_condition():
    return {"all": [
        {"field": "types", "op": "contains_any", "value": ["artifact", "creature"]},
        {"field": "controller", "op": "ne", "value": "$source.controller"},
        {"field": "tapped", "op": "eq", "value": False},
    ]}


def untapped_entry_tap_choice(token):
    return {
        "op": "choose_option", UNTAPPED_ENTRY_TAP_FIELD: 1, "player": "$context.controller",
        "entrant": {"ref": "$context.card", "logical_object_id": "$context.card_object_identity"},
        "prompt": "Tap the permanent that entered?",
        "options": [
            {"id": "tap", "label": "Tap that permanent"}, {"id": "decline", "label": "Decline"},
        ],
        "then_by_choice": {"tap": [], "decline": [token]},
    }


def untapped_entry_tap_node_capabilities(effects, target_schema, cost_schema, mechanics):
    if target_schema is not None or cost_schema is not None or len(effects) != 1:
        return ()
    choice, = effects
    try:
        token, = choice["then_by_choice"]["decline"]
    except (KeyError, TypeError, ValueError):
        return ()
    if (type(choice.get(UNTAPPED_ENTRY_TAP_FIELD)) is not int
            or FrozenMap(choice) != FrozenMap(untapped_entry_tap_choice(token))
            or not isinstance(token, Mapping) or set(token) != {"op", "controller", "name", "quantity", "characteristics"}
            or token.get("op") != "create_token" or token.get("controller") != "$controller"
            or type(token["quantity"]) is not int or token["quantity"] != 1
            or not isinstance(token["characteristics"], Mapping)
            or thaw_value(token["characteristics"].get("keywords")) != ["Lifelink"]):
        return ()
    from .token_creation_capability_shapes import fixed_token_creation_node_capabilities

    token_capabilities = fixed_token_creation_node_capabilities(
        effects=(thaw_value(FrozenMap(token)),), target_schema=None, mechanic_ids=set(mechanics),
    )
    if not token_capabilities:
        return ()
    return (UNTAPPED_ENTRY_TAP_CAPABILITY, "damage.result.lifelink", "permanent.tap.effect", "trigger.effect.fixed_event",
            "trigger.event.normalized_zone_change", "trigger.placement.apnap", *token_capabilities)


def untapped_entry_tap_runtime_dependencies(program):
    if (not contains_nested_key((*program.effects, *program.handlers), UNTAPPED_ENTRY_TAP_FIELD)
            and UNTAPPED_ENTRY_TAP_CAPABILITY not in program.capability_dependencies):
        return ()
    from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE

    required = untapped_entry_tap_node_capabilities(
        program.effects, program.target_schema, program.cost_schema,
        set(program.coverage) - {CURRENT_ABILITY_FRAGMENT_COVERAGE},
    )
    if (not required or program.handlers or program.trigger_limit is not None
            or (program.event, program.active_zone) != ("permanent.enter", "battlefield")
            or not program.ability_id.startswith("trigger:")
            or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage
            or "intervening_condition" in program.coverage
            or FrozenMap(program.event_condition or {}) != FrozenMap(untapped_opponent_entry_condition())
            or thaw_value(program.event_condition)["all"][2]["value"] is not False):
        raise ValueError("Optional entry tap requires its exact untapped opponent entry trigger")
    return required


def require_untapped_entry_tap_choice(host, item, effect, *, resuming_actor=None):
    if UNTAPPED_ENTRY_TAP_FIELD not in effect:
        return
    from .entry_type_return import battlefield_entry_observation

    context = item.context
    player = context.get("controller")
    program = host.semantics.get(item.semantic_key)
    if (item.kind != "triggered_ability" or context.get("currently_resolving") is not True or item.targets
            or type(player) is not str or player not in host.state.players or context.get("tapped") is not False
            or not {"artifact", "creature"}.intersection(context.get("types", ()))
            or program is None or not host.semantic_program_is_current_trusted(program)
            or not untapped_entry_tap_runtime_dependencies(program)):
        raise ValueError("Optional tap lost its original committed entry")
    battlefield_entry_observation(context.get("event"), context)
    supplied = dict(effect)
    if resuming_actor is not None:
        if (player != resuming_actor or supplied.pop("_choice_actor", None) != player
                or tuple(supplied.pop("_legal_values", ())) != ("tap", "decline")):
            raise ValueError("Optional entry tap lost its original chooser")
        supplied.pop("_source_ref", None)
        supplied.pop("_stack_label", None)
    if FrozenMap(supplied) != FrozenMap(host._semantic_value(program.effects[0], item)):
        raise ValueError("Optional entry tap changed its permanent or outcome")


def available_untapped_entrant(effect, query):
    if effect["player"] not in query.active_seats:
        return None
    entrant = effect["entrant"]
    row = query.object(entrant["ref"], zones=("battlefield",))
    if (row is None or row.tapped or row.phased_out
            or row.logical_object_id != entrant["logical_object_id"]):
        return None
    return row


def tapped_entry_untap_condition():
    return {"all": [
        {"field": "controller", "op": "eq", "value": "$source.controller"},
        {"field": TAPPED_ENTRY_FIELD, "op": "eq", "value": True},
    ]}


def capture_tapped_entry_fact(host, context, card, occurrence):
    from .event_subscriptions import event_has_capability_subscriber

    if (card.tapped is not True or card.zone != "battlefield"
            or card.logical_object_id != occurrence.current_logical_object_id
            or context.get("card_object_identity") != occurrence.current_logical_object_id
            or not event_has_capability_subscriber(host, "permanent.enter", TAPPED_ENTRY_UNTAP_CAPABILITY)):
        return context
    return {**context, TAPPED_ENTRY_FIELD: True}


def entry_permanent_result_effect(operation):
    effect = {"op": operation, "card": EVENT_ENTRY_OBJECT}
    if operation == ENTRY_ANIMATION_OPERATION:
        return {**effect, "types": ["Artifact", "Creature"]}
    if operation in {SADDLE_OPERATION, TAPPED_ENTRY_UNTAP_OPERATION}:
        return effect
    raise ValueError("Unknown entry permanent result")


def entry_permanent_result_binding(event, condition, operation):
    if event == "permanent.enter.self":
        return operation == ENTRY_ANIMATION_OPERATION and condition is None
    if event != "permanent.enter":
        return False
    if operation == TAPPED_ENTRY_UNTAP_OPERATION:
        facts = thaw_value(condition)
        return facts == tapped_entry_untap_condition() and type(facts["all"][1]["value"]) is bool
    subtype = "mount" if operation == SADDLE_OPERATION else "vehicle"
    return thaw_value(condition) == {"all": [
        {"field": "controller", "op": "eq", "value": "$source.controller"},
        {"field": "subtypes", "op": "contains_any", "value": [subtype]},
    ]}


def entry_permanent_result_capabilities(*, effects, target_schema, mechanic_ids):
    if ENTRY_PERMANENT_RESULT_MECHANIC not in mechanic_ids or target_schema is not None or len(effects) != 1:
        return ()
    operation = effects[0].get("op")
    if operation not in {ENTRY_ANIMATION_OPERATION, SADDLE_OPERATION, TAPPED_ENTRY_UNTAP_OPERATION}:
        return ()
    if thaw_value(effects[0]) != entry_permanent_result_effect(operation):
        return ()
    if operation == TAPPED_ENTRY_UNTAP_OPERATION:
        return (ENTRY_PERMANENT_RESULT_CAPABILITY, TAPPED_ENTRY_UNTAP_CAPABILITY,
                "permanent.untap.effect", "trigger.event.normalized_zone_change", "trigger.placement.apnap")
    effect_capability = (
        SADDLE_CAPABILITY if operation == SADDLE_OPERATION
        else "continuous.resolution.fixed_characteristics_until_end_of_turn"
    )
    return (ENTRY_PERMANENT_RESULT_CAPABILITY, effect_capability)


def entry_permanent_result_runtime_dependencies(program, operation):
    def uses_entry(value):
        if isinstance(value, Mapping):
            return (value.get("op") == operation and value.get("card") == EVENT_ENTRY_OBJECT
                or any(uses_entry(child) for child in value.values()))
        return isinstance(value, (list, tuple)) and any(uses_entry(child) for child in value)

    coverage = getattr(program, "coverage", ())
    declared = ENTRY_PERMANENT_RESULT_MECHANIC in coverage and any(
        effect.get("op") == operation for effect in program.effects
    )
    if not declared and not uses_entry(program.effects):
        return ()
    required = entry_permanent_result_capabilities(
        effects=program.effects, target_schema=program.target_schema, mechanic_ids=coverage,
    )
    if (not required or program.active_zone != "battlefield"
        or not entry_permanent_result_binding(program.event, program.event_condition, operation)):
        raise ValueError("Entry permanent results require their exact sealed entry occurrence")
    return required


def tapped_entry_untap_runtime_dependencies(program):
    return entry_permanent_result_runtime_dependencies(program, TAPPED_ENTRY_UNTAP_OPERATION)


def entry_animation_runtime_dependencies(program):
    return entry_permanent_result_runtime_dependencies(program, ENTRY_ANIMATION_OPERATION)
