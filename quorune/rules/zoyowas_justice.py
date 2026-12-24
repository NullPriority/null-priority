"""Zoyowa's Justice: owner shuffles target artifact/creature (MV >= 1) into library and discovers X."""

from __future__ import annotations

from collections.abc import Mapping
from ..replacement.immutable import FrozenMap

from ..discover_model import DISCOVER_OPERATION
from ..errors import GameRuleError
from ..replacement.immutable import thaw_value


CAPABILITY = "permanent.shuffle_into_library_owner_discovers_mv"
MECHANIC = "shuffle-target-permanent-owner-discovers-mv"
MARKER_FIELD = "zoyowas_justice_version"
DEPENDENCIES = (
    CAPABILITY,
    "target.revalidate_resolution",
    "library.shuffle.fixed_controller",
    "library.discover.controller",
    "zone.change.destination_replacement",
)


def target_schema() -> dict[str, object]:
    return {
        "zones": ["battlefield"],
        "categories": ["permanent"],
        "types_any": ["artifact", "creature"],
        "mana_value_min": 1,
        "count": 1,
    }


def effect_spec() -> dict[str, object]:
    return {"op": "move_if_in_zone", MARKER_FIELD: 1}


OWNER_SCOPE = "shuffled_permanent_discover"


def owner_discover_program(program):
    return (program is not None and (program.event, program.active_zone) == ("resolve", "stack")
            and not program.handlers and program.cost_schema is None and program.event_condition is None
            and program.trigger_limit is None and len(program.effects) == 1
            and type(program.effects[0].get(MARKER_FIELD)) is int and program.effects[0] == effect_spec()
            and FrozenMap(program.target_schema or {}) == FrozenMap(target_schema())
            and type(program.target_schema["mana_value_min"]) is int and type(program.target_schema["count"]) is int
            and set(DEPENDENCIES) <= set(program.capability_dependencies))


def admitted_owner_discover(host, item):
    receipt = item.context.get(OWNER_SCOPE)
    if receipt is None:
        return None
    program = host.semantics.get(item.semantic_key) if item.semantic_key else None
    if (not isinstance(receipt, Mapping) or set(receipt) != {"stack", "target", "owner", "amount"}
            or item.kind not in {"spell", "spell_copy"} or item.context.get("currently_resolving") is not True
            or receipt["stack"] != item.ref or tuple(item.targets) != (receipt["target"],)
            or receipt["owner"] not in host.active_seats or type(receipt["amount"]) is not int or receipt["amount"] < 1
            or not owner_discover_program(program) or not host.semantic_program_is_current_trusted(program)):
        raise GameRuleError("Owner Discover lost the original resolving spell and target")
    return receipt["owner"], receipt["amount"]


def matches_owner_discover(query, stack_ref, actor, amount):
    stack = query.stack_object(stack_ref)
    return (stack is not None and type(amount) is int and amount > 0
            and stack.owner_discover == (actor, amount))


def execute_zoyowas_justice(host, item, raw_effect: Mapping[str, object], *, instruction_pointer: int):
    data = thaw_value(raw_effect)
    if data != effect_spec() or type(data.get(MARKER_FIELD)) is not int or OWNER_SCOPE in item.context:
        raise GameRuleError("Malformed Zoyowa's Justice instruction")
    if item.kind not in {"spell", "spell_copy"} or item.context.get("currently_resolving") is not True:
        raise GameRuleError("Zoyowa's Justice requires its resolving spell")
    if len(item.targets) != 1 or not isinstance(item.targets[0], str):
        return None
    target_ref = item.targets[0]
    card = next(
        (c for c in host.state.cards.values() if c.ref == target_ref and c.zone == "battlefield" and not c.phased_out),
        None,
    )
    if card is None:
        return None
    eff_data = host._effective_card_data(card)
    types = host._type_parts(str(eff_data.get("type_line") or ""))[0]
    from ..public_quantity_reductions import public_mana_value
    mv = public_mana_value(eff_data)
    if not ({"artifact", "creature"} & types) or mv < 1:
        return None
    owner = card.owner

    from ..effect_runtime.linked_zone_movement import apply_shuffle_into_library

    apply_shuffle_into_library(host, {"card": target_ref}, actor=item.controller,
                               operation="shuffle_into_library", reason=item.label)
    item.context[OWNER_SCOPE] = {"stack": item.ref, "target": target_ref, "owner": owner, "amount": mv}

    # Step 2: return canonical discover effect for owner with amount = mv (CR 701.55a).
    return {
        "op": DISCOVER_OPERATION,
        "schema_version": 1,
        "player": owner,
        "amount": mv,
    }
