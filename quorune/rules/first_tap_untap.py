from __future__ import annotations

"""First committed tap of an exact permanent incarnation during the current turn."""

from ..native_rules import native
from ..replacement.immutable import FrozenMap
from .effect_shape_walkers import contains_nested_key


FIELD = "first_own_turn_tap_untap"
FIRST_TAP = "first_committed_tap_this_turn"
HISTORY = "permanent_became_tapped"
CAPABILITY = "trigger.result.first_own_turn_tap_untap"
TEMPLATE = "first-committed-creature-tap-own-turn-untap-v1"
DEPENDENCIES = (CAPABILITY, "trigger.event.normalized_public_action", "trigger.effect.fixed_event",
                "trigger.placement.apnap", "permanent.untap.effect")


def condition():
    return {"all": [
        {"field": "controller", "op": "eq", "value": "$source.controller"},
        {"field": "active_player", "op": "eq", "value": "$source.controller"},
        {"field": "types", "op": "contains_any", "value": ["creature"]},
        {"field": FIRST_TAP, "op": "eq", "value": True},
    ]}


def effect():
    return {"op": "untap", "card": "$context.card", FIELD: 1}


def first_tap_untap_dependencies(program):
    if (CAPABILITY not in program.capability_dependencies
            and not contains_nested_key((program.effects, program.handlers), FIELD)):
        return ()
    if ((program.event, program.active_zone) != ("permanent.tap", "battlefield")
            or program.provenance.get("template_id") != TEMPLATE or program.handlers or program.cost_schema is not None
            or program.target_schema is not None or program.requires_arbiter or program.trigger_limit is not None
            or FrozenMap(program.event_condition or {}) != FrozenMap(condition())
            or len(program.effects) != 1 or type(program.effects[0].get(FIELD)) is not int
            or FrozenMap(program.effects[0]) != FrozenMap(effect())):
        raise ValueError("First-tap untap requires its original closed creature tap occurrence")
    return DEPENDENCIES


def capture_first_tap(host, card):
    registry = getattr(host, "semantics", None)
    if registry is None or not any(
        CAPABILITY in program.capability_dependencies for program in registry.programs_for_event("permanent.tap")
    ):
        return {}
    current = host.state.turn_history
    if current is None:
        return {}
    if current.turn_sequence != host.state.turn_sequence:
        raise ValueError("A first tap needs the current authoritative turn history")
    identity = card.logical_object_id
    seen = any(row.kind == HISTORY and row.object_incarnation == identity for row in current.events)
    if not seen:
        host._record_turn_history(HISTORY, actor=card.controller, object_incarnation=identity)
    return {FIRST_TAP: not seen}


def bind_first_tap_untap(host, item, raw):
    program = host.semantics.get(item.semantic_key) if item.semantic_key else None
    if (item.kind not in {"triggered_ability", "triggered_ability_copy"} or item.targets
            or item.context.get("currently_resolving") is not True
            or program is None or CAPABILITY not in program.capability_dependencies
            or not first_tap_untap_dependencies(program) or not host.semantic_program_is_current_trusted(program)
            or FrozenMap(raw) != FrozenMap(program.effects[0])
            or not native.first_committed_tap_occurrence(item.context, FIRST_TAP)):
        raise ValueError("The first-tap untap lost its original committed tap occurrence")
    context = item.context
    original = host.state.cards.get(context.get("card_object_id"))
    if (original is None or original.zone != "battlefield" or original.phased_out
            or original.ref != context.get("card") or original.logical_object_id != context.get("card_object_identity")):
        return None
    return {key: value for key, value in raw.items() if key != FIELD}
