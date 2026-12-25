"""Paid-X target allocation for a bound reflexive trigger."""
from collections.abc import Mapping

from ..announced_counter_allocation import ANNOUNCED_COUNTER_CONTEXT, COUNTER_ALLOCATION_FIELD
from ..reflexive_trigger_model import BOUND_REFLEXIVE_PROGRAM_VERSION, ReflexiveTriggerProgram
from ..replacement.immutable import FrozenMap


def counter_child(total):
    if type(total) is not int or not 0 <= total <= 0x7fffffff:
        raise ValueError("Expected a nonnegative paid X")
    schema = {
        "groups": [{"zones": ["battlefield"], "categories": ["permanent"],
                    "subtypes_any": ["elf"], "min": int(total > 0), "max": total}],
        COUNTER_ALLOCATION_FIELD: {"schema_version": 2, "total": total},
    }
    return ReflexiveTriggerProgram(
        effects=({"op": "place_counters_on_targets", "schema_version": 2,
                  "cards": "$targets", "source": "$source", "maximum_targets": total,
                  "counter": "+1/+1", "amount": {"kind": "paid_x_counter_slots", "schema_version": 1}},),
        target_schema=schema if total else None,
        mechanic_ids=("cr-122-counters", "cr-115-targets"),
        schema_version=BOUND_REFLEXIVE_PROGRAM_VERSION,
    )


def queue_paid_counter_child(host, parent, paid_x):
    """Called only after the trusted payment continuation has committed its cost."""
    from .reflexive_triggers import _bound_reflexive_context, _place_reflexive_trigger

    child = counter_child(paid_x)
    source_id = parent.source_object_id
    context = _bound_reflexive_context(parent, child, source_id)
    context["paid_counter_x"] = paid_x
    return _place_reflexive_trigger(host, parent, child, source_id=source_id, source_context=context)


def _slots(total, shares, targets):
    from ..native_rules import native
    native_counter_slots = native.native_counter_slots

    if (not isinstance(shares, (list, tuple)) or len(shares) != len(targets)
            or any(type(value) is not int or not 0 <= value <= 0xffffffff for value in shares)):
        raise ValueError("Invalid paid counter slots")
    live = [ref is not None for ref in targets]
    result = native_counter_slots(total, list(shares), live)
    if result is None:
        raise ValueError("Announce a positive share per target totaling paid X")
    return result


def announce_paid_shares(schema, targets, response, *, trigger_creation):
    allocation = schema[COUNTER_ALLOCATION_FIELD]
    total = allocation.get("total")
    child = counter_child(total)
    if (not trigger_creation or not total or type(allocation.get("schema_version")) is not int
            or FrozenMap(schema) != child.target_schema
            or any(type(schema["groups"][0][field]) is not int for field in ("min", "max"))):
        raise ValueError("Paid counters require the original trigger target schema")
    submitted = response.get(COUNTER_ALLOCATION_FIELD)
    if (not isinstance(submitted, Mapping) or len(submitted) != len(targets)
            or set(submitted) != set(targets) or any(type(ref) is not str or not ref for ref in targets)):
        raise ValueError("Name every original target exactly once")
    shares = _slots(total, [submitted[ref] for ref in targets], targets)
    return {ANNOUNCED_COUNTER_CONTEXT: {"schema_version": 2, "shares": shares}}


def surviving_shares(item, total):
    child = counter_child(total)
    context = item.context
    stored = context.get(ANNOUNCED_COUNTER_CONTEXT)
    if (context.get("event") != "trigger.reflexive" or not context.get("reflexive_parent")
            or context.get("targets_revalidated") is not True
            or context.get("paid_counter_x") != total or type(context.get("paid_counter_x")) is not int
            or not isinstance(stored, Mapping) or set(stored) != {"schema_version", "shares"}
            or type(stored["schema_version"]) is not int or stored["schema_version"] != 2
            or FrozenMap(context.get("target_schema_override") or {}) != child.target_schema):
        raise ValueError("Missing original paid allocation")
    slots = _slots(total, stored["shares"], item.targets)
    pairs = [(ref, value) for ref, value in zip(item.targets, slots, strict=True) if ref is not None]
    if len(dict(pairs)) != len(pairs):
        raise ValueError("Surviving targets must remain distinct")
    return dict(pairs)
