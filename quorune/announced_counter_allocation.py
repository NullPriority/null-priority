from __future__ import annotations

"""Original target slots for announced triggered counter distributions."""

from collections.abc import Mapping

from .replacement.immutable import FrozenMap


COUNTER_ALLOCATION_FIELD = "target_counter_allocation"
ANNOUNCED_COUNTER_CONTEXT = "announced_counter_allocation"
BOUND_COUNTER_SHARES = "counter_target_shares"
ANNOUNCED_COUNTER_KIND = "announced_three_counter_target_allocation"
ANNOUNCED_COUNTER_CAPABILITY = "counter.producer.announced_three_target_allocation"
ANNOUNCED_COUNTER_MECHANIC = "announced-three-counter-target-allocation"


def announced_counter_target_schema():
    return {
        "groups": [{
            "zones": ["battlefield"], "categories": ["permanent"], "types_any": ["creature"],
            "controller_relation": "you", "min": 1, "max": 3,
        }],
        COUNTER_ALLOCATION_FIELD: {"schema_version": 1, "total": 3},
    }


def announced_counter_effect():
    return {
        "op": "place_counters_on_targets", "schema_version": 2, "cards": "$targets",
        "maximum_targets": 3, "counter": "+1/+1", "source": "$source",
        "amount": {"kind": ANNOUNCED_COUNTER_KIND, "schema_version": 1},
    }


def uses_announced_counter_amount(value):
    amount = value.get("amount")
    return isinstance(amount, Mapping) and amount.get("kind") == ANNOUNCED_COUNTER_KIND


def validate_announced_counter_effect(effect):
    if (FrozenMap(effect) != FrozenMap(announced_counter_effect())
            or type(effect["schema_version"]) is not int or type(effect["maximum_targets"]) is not int
            or type(effect["amount"]["schema_version"]) is not int):
        raise ValueError("Three-counter distribution requires its exact original target instruction")


def validate_announced_counter_schema(schema):
    if (not isinstance(schema, Mapping) or FrozenMap(schema) != FrozenMap(announced_counter_target_schema())
            or any(type(schema["groups"][0][key]) is not int for key in ("min", "max"))
            or any(type(schema[COUNTER_ALLOCATION_FIELD][key]) is not int for key in ("schema_version", "total"))):
        raise ValueError("Three-counter distribution requires one exact controlled creature target group")


def _validate_shares(shares, *, count, original):
    if (type(count) is not int or not 1 <= count <= 3
            or not isinstance(shares, (list, tuple)) or len(shares) != count
            or any(type(value) is not int or value < 1 for value in shares)):
        raise ValueError("Each selected creature needs a positive exact counter share")
    total = sum(shares)
    if total > 3 or original and total != 3:
        raise ValueError("Distribute all three counters across the selected creatures")


def bind_life_gained_counter_schema(host, item, program, schema):
    """Read committed gains only until announcement, then use the recorded ceiling even on a copy."""
    from .rules.source_counter_distribution import (
        LIFE_GAINED_COUNTER_CAPABILITY, life_gained_counter_schema, validate_life_gained_counter_schema,
    )
    from .turn_history import current_turn_history_events

    if program is None or LIFE_GAINED_COUNTER_CAPABILITY not in program.capability_dependencies:
        return schema
    validate_life_gained_counter_schema(schema)
    if ANNOUNCED_COUNTER_CONTEXT in item.context:
        total, _ = _life_gained_slots(item)
    else:
        history = host.state.turn_history
        turn = host.state.turn_sequence
        if history is None or history.schema_version != 1 or history.turn_sequence != turn:
            raise ValueError("Missing current-turn life gain history")
        events = current_turn_history_events(history, turn_sequence=turn, kind="player_gained_life")
        total = sum(event.amount for event in events if event.target == item.controller)
    return life_gained_counter_schema(total)


def _gain_limit(schema):
    from .rules.source_counter_distribution import validate_life_gained_counter_schema

    total = schema[COUNTER_ALLOCATION_FIELD].get("total")
    if type(total) is not int:
        raise ValueError("Missing bound life gain total")
    validate_life_gained_counter_schema(schema, total)
    return total


def _gain_shares(total, shares, targets):
    from .native_rules import native

    if (type(total) is not int or not 1 <= total <= 0x7fffffff
            or not isinstance(shares, (tuple, list)) or len(shares) != len(targets)
            or any(type(share) is not int or share <= 0 for share in shares) or sum(shares) > total):
        raise ValueError("Announce a positive share per creature within the life gained")
    if not shares:
        return []
    # The native slot projection consumes the chosen sum, not the optional ceiling.
    slots = native.native_counter_slots(sum(shares), list(shares), [ref is not None for ref in targets])
    if slots is None:
        raise ValueError("Invalid life gain counter allocation")
    return slots


def _announce_gain_shares(schema, targets, response, trigger_creation):
    total = _gain_limit(schema)
    submitted = response.get(COUNTER_ALLOCATION_FIELD, {})
    if (not trigger_creation or not isinstance(submitted, Mapping)
            or any(type(ref) is not str or not ref for ref in targets)
            or len(submitted) != len(targets) or set(submitted) != set(targets)):
        raise ValueError("Name every other target creature exactly once at trigger placement")
    shares = _gain_shares(total, [submitted[ref] for ref in targets], targets)
    return {ANNOUNCED_COUNTER_CONTEXT: {"schema_version": 3, "total": total, "shares": shares}}


def _life_gained_slots(item):
    stored = item.context.get(ANNOUNCED_COUNTER_CONTEXT)
    if (not isinstance(stored, Mapping) or set(stored) != {"schema_version", "total", "shares"}
            or type(stored["schema_version"]) is not int or stored["schema_version"] != 3):
        raise ValueError("Missing original life gain allocation")
    return stored["total"], _gain_shares(stored["total"], stored["shares"], item.targets)


def _bind_gain_shares(effect, item):
    from .rules.source_counter_distribution import validate_life_gained_counter_effect

    validate_life_gained_counter_effect(effect)
    total, shares = _life_gained_slots(item)
    if item.targets and item.context.get("targets_revalidated") is not True:
        raise ValueError("Life gain counters require revalidated original target slots")
    pairs = [(ref, share) for ref, share in zip(item.targets, shares, strict=True) if ref is not None]
    if len(dict(pairs)) != len(pairs):
        raise ValueError("Surviving targets must remain distinct")
    return {**effect, "amount": 1, "maximum_targets": total, "announced_target_count": True,
            BOUND_COUNTER_SHARES: dict(pairs), "resolution_allocation_version": 3}


def announce_counter_allocation(schema, targets, response, *, trigger_creation):
    if not isinstance(schema, Mapping) or COUNTER_ALLOCATION_FIELD not in schema:
        if COUNTER_ALLOCATION_FIELD in response:
            raise ValueError("This ability does not announce a counter allocation")
        return {}
    allocation = schema[COUNTER_ALLOCATION_FIELD]
    if isinstance(allocation, Mapping) and allocation.get("schema_version") == 2:
        from .rules.paid_counter_slots import announce_paid_shares

        return announce_paid_shares(schema, targets, response, trigger_creation=trigger_creation)
    if isinstance(allocation, Mapping) and allocation.get("schema_version") == 3:
        return _announce_gain_shares(schema, targets, response, trigger_creation)
    validate_announced_counter_schema(schema)
    if not trigger_creation:
        raise ValueError("This counter allocation must be announced when the trigger is placed")
    submitted = response.get(COUNTER_ALLOCATION_FIELD)
    if not isinstance(submitted, Mapping) or set(submitted) != set(targets) or len(submitted) != len(targets):
        raise ValueError("The counter allocation must name each originally selected target exactly")
    shares = [submitted[ref] for ref in targets]
    _validate_shares(shares, count=len(targets), original=True)
    return {ANNOUNCED_COUNTER_CONTEXT: {"schema_version": 1, "shares": shares}}


def validate_trigger_division(schema):
    """Only offer divisions that have a bound total and a single allocation schema."""
    from .announced_damage import VariableDamageAllocationSpec, damage_allocation_spec

    damage = damage_allocation_spec(schema)
    if isinstance(damage, VariableDamageAllocationSpec):
        raise ValueError("Trigger damage requires a bound allocation total")
    if COUNTER_ALLOCATION_FIELD in schema:
        allocation = schema[COUNTER_ALLOCATION_FIELD]
        if isinstance(allocation, Mapping) and allocation.get("schema_version") == 2:
            from .rules.paid_counter_slots import counter_child

            total = allocation.get("total")
            child = counter_child(total)
            if (not total or type(allocation.get("schema_version")) is not int
                    or FrozenMap(schema) != child.target_schema
                    or any(type(schema["groups"][0][field]) is not int for field in ("min", "max"))):
                raise ValueError("Paid counters require the original trigger target schema")
            return
        if isinstance(allocation, Mapping) and allocation.get("schema_version") == 3:
            _gain_limit(schema)
            return
        validate_announced_counter_schema(schema)


def announce_target_allocations(schema, targets, response, *, trigger_creation):
    from .announced_damage import DAMAGE_ALLOCATION_FIELD, announced_allocation_details

    if trigger_creation and DAMAGE_ALLOCATION_FIELD in response and DAMAGE_ALLOCATION_FIELD not in schema:
        raise ValueError("This trigger does not announce a damage allocation")

    return {
        **announced_allocation_details(schema, targets, response),
        **announce_counter_allocation(schema, targets, response, trigger_creation=trigger_creation),
    }


def read_announced_counter_shares(value, *, count):
    if (not isinstance(value, Mapping) or set(value) != {"schema_version", "shares"}
            or type(value["schema_version"]) is not int or value["schema_version"] != 1):
        raise ValueError("The recorded counter allocation is malformed")
    shares = value["shares"]
    _validate_shares(shares, count=count, original=True)
    return tuple(shares)


def public_target_allocation_shares(item):
    from .announced_damage import ANNOUNCED_DAMAGE_CONTEXT

    result = {}
    for context_key, public_key in (
        (ANNOUNCED_DAMAGE_CONTEXT, "damage_shares"), (ANNOUNCED_COUNTER_CONTEXT, "counter_shares"),
    ):
        allocation = item.context.get(context_key)
        shares = allocation.get("shares") if isinstance(allocation, Mapping) else None
        if (isinstance(shares, (list, tuple)) and len(shares) == len(item.targets)
                and all(type(share) is int and share > 0 for share in shares)):
            result[public_key] = list(shares)
    return result


def bind_announced_counter_allocation(effect, item):
    from .rules.source_counter_distribution import uses_life_gained_counter_amount

    if uses_life_gained_counter_amount(effect):
        return _bind_gain_shares(effect, item)
    amount = effect.get("amount")
    if isinstance(amount, Mapping) and amount.get("kind") == "paid_x_counter_slots":
        from .rules.paid_counter_slots import counter_child, surviving_shares

        total = effect.get("maximum_targets")
        if (FrozenMap(effect) != counter_child(total).effects[0]
                or type(effect["schema_version"]) is not int or type(amount["schema_version"]) is not int
                or item.context.get("event") != "trigger.reflexive" or not item.context.get("reflexive_parent")
                or type(item.context.get("paid_counter_x")) is not int or item.context["paid_counter_x"] != total):
            raise ValueError("Paid counters require the original bound consequence")
        if total == 0:
            if item.targets or ANNOUNCED_COUNTER_CONTEXT in item.context:
                raise ValueError("A zero counter payment cannot target")
            return {**effect, "amount": 1, "announced_target_count": True, "cards": []}
        return {**effect, "amount": 1, "announced_target_count": True,
                BOUND_COUNTER_SHARES: surviving_shares(item, total), "resolution_allocation_version": 3}
    if not uses_announced_counter_amount(effect):
        return effect
    validate_announced_counter_effect(effect)
    if item.context.get("targets_revalidated") is not True:
        raise ValueError("Announced counters require revalidated original target slots")
    shares = read_announced_counter_shares(item.context.get(ANNOUNCED_COUNTER_CONTEXT), count=len(item.targets))
    bound = {ref: amount for ref, amount in zip(item.targets, shares, strict=True) if ref is not None}
    if len(bound) != sum(ref is not None for ref in item.targets):
        raise ValueError("Announced counter targets must remain distinct")
    return {**effect, "amount": 1, BOUND_COUNTER_SHARES: bound}


def validate_bound_counter_shares(
    shares, *, refs, counter_name, amount, maximum_targets, resolution_allocation_version=None,
):
    if type(resolution_allocation_version) is int and resolution_allocation_version == 3:
        if (type(maximum_targets) is not int or not 1 <= maximum_targets <= 0x7fffffff
                or counter_name != "+1/+1" or type(amount) is not int or amount != 1
                or not isinstance(shares, Mapping) or set(shares) != set(refs) or len(shares) != len(refs)
                or any(type(ref) is not str or not ref for ref in shares)
                or any(type(value) is not int or value <= 0 for value in shares.values())
                or sum(shares.values()) > maximum_targets):
            raise ValueError("Invalid surviving variable counter shares")
        return FrozenMap(shares)
    if type(resolution_allocation_version) is int and resolution_allocation_version == 2:
        from .rules.current_base_power_counters import validate_current_base_power_shares

        return validate_current_base_power_shares(shares, refs=refs, counter_name=counter_name,
            amount=amount, maximum_targets=maximum_targets, version=resolution_allocation_version)
    if resolution_allocation_version is not None:
        from .rules.reanimation_counter_allocation import validate_resolution_counter_allocation

        return validate_resolution_counter_allocation(
            shares, refs=refs, counter_name=counter_name, amount=amount,
            maximum_targets=maximum_targets, version=resolution_allocation_version,
        )
    if (maximum_targets != 3 or type(maximum_targets) is not int or counter_name != "+1/+1"
            or type(amount) is not int or amount != 1 or not isinstance(shares, Mapping)
            or any(type(ref) is not str or not ref for ref in shares)
            or set(shares) != set(refs) or len(shares) != len(refs)):
        raise ValueError("The surviving counter shares must match their exact original target references")
    _validate_shares(tuple(shares.values()), count=len(refs), original=False)
    return FrozenMap(shares)
