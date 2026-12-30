"""Lower a closed self-entry replacement using its checked descriptor."""

from . import entry_extensions

_SELF_TAPPED = {
    "condition": {"controlled_basic_types_any": [], "minimum_opponents": None},
    "event": "zone.change",
    "handler_id": "replacement.zone.entry-state.v1",
    "instruction": {"optional_life": 0, "tapped": True},
    "schema_version": 1,
    "source_relation": "affected_object",
    "subject": {"types_all": []},
}


def lower(context, ability):
    if (
        context.schema_version < 3
        or ability.event != "zone.change"
        or ability.active_zone != "all"
        or ability.effects
        or ability.event_condition is not None
        or ability.destination is not None
        or ability.target_schema is not None
        or ability.cost_schema is not None
        or ability.trigger_limit is not None
        or "current_ability_fragment_required" not in ability.coverage
        or len(ability.handlers) != 1
    ):
        return None
    handler = ability.handlers[0]
    if (
        handler == _SELF_TAPPED
        and type(handler["schema_version"]) is int
        and type(handler["instruction"]["optional_life"]) is int
        and handler["instruction"]["tapped"] is True
    ):
        return {"kind": "entry", "rule": {"kind": "tapped"}}
    amount = handler.get("amount")
    if (
        type(amount) is int and 0 < amount < 2**31
        and type(handler.get("schema_version")) is int
        and handler.get("optional") is False
        and handler == {
            "amount": amount, "counter_name": "+1/+1", "event": "zone.change",
            "handler_id": "replacement.zone.self-entry-counter.v1", "optional": False,
            "rule_id": "614.1c", "schema_version": 1,
        }
    ):
        return {"kind": "entry", "rule": {"kind": "plus_one_counters", "amount": amount}}
    if context.schema_version >= 6 and (
        type(amount) is int and 0 < amount < 2**31
        and type(handler.get("schema_version")) is int
        and handler.get("optional") is False
        and handler == {
            "amount": amount, "counter_name": "shield", "event": "zone.change",
            "handler_id": "replacement.zone.self-entry-counter.v1", "optional": False,
            "rule_id": "614.1c", "schema_version": 1,
        }
    ):
        return {"kind": "entry", "rule": {"kind": "counters", "counter": "shield", "amount": amount}}
    return entry_extensions.lower(handler) if context.schema_version >= 5 else None
