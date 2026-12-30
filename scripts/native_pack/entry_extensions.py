"""Closed proposed next-carrier entry descriptors. The common caller gates the carrier."""

_LAND_TYPES = frozenset({"plains", "island", "swamp", "mountain", "forest"})


def _entry(kind, **operands):
    return {"kind": "entry", "rule": {"kind": kind, **operands}}


def lower(handler):
    if not isinstance(handler, dict) or type(handler.get("schema_version")) is not int:
        return None
    if handler == {
        "handler_id": "replacement.zone.entry-designation.v1",
        "schema_version": 1,
        "event": "zone.change",
        "designation": "color",
    }:
        return _entry("choose_color")

    amount = handler.get("amount")
    if type(amount) is int and 0 < amount < 2**31 and handler.get("optional") is False:
        if handler == {
            "handler_id": "replacement.zone.self-entry-counter.v1",
            "schema_version": 1,
            "event": "zone.change",
            "rule_id": "614.1c",
            "counter_name": "page",
            "amount": amount,
            "optional": False,
        }:
            return _entry("counters", counter="page", amount=amount)

    condition = handler.get("condition")
    instruction = handler.get("instruction")
    if not isinstance(condition, dict) or not isinstance(instruction, dict):
        return None
    types = condition.get("controlled_basic_types_any")
    payment = instruction.get("optional_life")
    if (
        not isinstance(types, list)
        or any(type(subtype) is not str or subtype not in _LAND_TYPES for subtype in types)
        or type(payment) is not int
        or instruction.get("tapped") is not True
        or handler != {
            "handler_id": "replacement.zone.entry-state.v1",
            "schema_version": 1,
            "event": "zone.change",
            "source_relation": "affected_object",
            "subject": {"types_all": ["land"]},
            "condition": {"minimum_opponents": None, "controlled_basic_types_any": types},
            "instruction": {"tapped": True, "optional_life": payment},
        }
    ):
        return None
    if not types and 0 < payment < 2**31:
        return _entry("tapped_unless_life_paid", amount=payment)
    if payment == 0 and len(types) == 2 and types[0] != types[1]:
        return _entry("tapped_unless_controlled_basic_type", basic_land_types=types)
    return None
