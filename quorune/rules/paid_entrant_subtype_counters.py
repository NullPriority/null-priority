from __future__ import annotations

"""A fixed counter payment result bound to its original public entrant."""

from collections.abc import Mapping

from ..creature_subtypes import canonical_creature_subtype_surface
from ..counter_names import normalized_counter_name
from ..event_counter_reference import EVENT_ENTRY_OBJECT, resolve_entry_event_counter_recipient
from ..replacement.immutable import FrozenMap

FIELD = "paid_entrant_subtype_counter"
MECHANICS = ("cr-122-counters", "fixed-entry-event-object-counter")
OTHER_CONTROLLED_CREATURE_ENTRY = FrozenMap({"all": [
    {"field": "controller", "op": "eq", "value": "$source.controller"},
    {"field": "card", "op": "ne", "value": "$source.ref"},
]})


def uses_paid_entrant_subtype_counters(effect):
    return isinstance(effect, Mapping) and FIELD in effect


def entrant_subtype_counter_parts(effect):
    if not uses_paid_entrant_subtype_counters(effect) or set(effect) != {
        "op", "card", "source", "amount", "counter", FIELD,
    }:
        raise ValueError("The paid entrant counter requires its original result descriptor")
    spec = effect[FIELD]
    if not isinstance(spec, Mapping) or set(spec) != {"schema_version", "subtype", "matched_amount"}:
        raise ValueError("The paid entrant counter subtype descriptor is malformed")
    base, matched, subtype = effect["amount"], spec["matched_amount"], spec["subtype"]
    counter = effect["counter"]
    if (
        (effect["op"], effect["card"], effect["source"]) != ("place_counters", EVENT_ENTRY_OBJECT, "$source")
        or type(spec["schema_version"]) is not int or spec["schema_version"] != 1
        or type(subtype) is not str or canonical_creature_subtype_surface(subtype) != subtype
        or type(counter) is not str or not counter or normalized_counter_name(counter) != counter
        or type(base) is not int or type(matched) is not int or not 0 < base < matched
    ):
        raise ValueError("The paid entrant counter must use the same entrant and a fixed subtype bonus")
    return subtype, {key: value for key, value in effect.items() if key != FIELD}


def entrant_subtype_counter_capabilities(effect, target_schema, mechanics):
    from .counter_placement_capability_shapes import fixed_counter_placement_node_capabilities

    if target_schema is not None or not set(MECHANICS) <= set(mechanics):
        return ()
    try:
        _, counter = entrant_subtype_counter_parts(effect)
    except (TypeError, ValueError):
        return ()
    owned = fixed_counter_placement_node_capabilities(
        effects=(counter,), target_schema=None, mechanic_ids=mechanics,
    )
    return (*owned, "resolution.effect.public_condition") if owned else ()


def paid_entrant_subtype_counter_child(payment):
    if not isinstance(payment, Mapping):
        return None
    effects = payment.get("effects")
    if not isinstance(effects, (list, tuple)) or len(effects) != 1:
        return None
    effect = effects[0]
    return effect if uses_paid_entrant_subtype_counters(effect) else None


def validate_paid_entrant_subtype_counter_program(program, payment):
    from ..fixed_effect_payment import FixedEffectPaymentSpec
    from .hybrid_resolution_payment import HYBRID_RESOLUTION_PAYMENT_KIND

    if (
        len(program.effects) != 1 or FrozenMap(program.effects[0]) != FrozenMap(payment)
        or program.event != "creature.enter" or program.active_zone != "battlefield"
        or getattr(program, "target_schema", None) is not None or program.cost_schema is not None or program.handlers
        or FrozenMap(program.event_condition or {}) != OTHER_CONTROLLED_CREATURE_ENTRY
        or set(payment) != {"op", "schema_version", "player", "payment", "effects"}
        or payment["op"] != "offer_optional_mana_payment" or payment["player"] != "$controller"
        or type(payment["schema_version"]) is not int or payment["schema_version"] != 2
    ):
        raise ValueError("Paid entrant counters require the original controlled other-creature event and payment")
    cost = FixedEffectPaymentSpec.from_dict(payment["payment"])
    if (cost.kind != HYBRID_RESOLUTION_PAYMENT_KIND or len(cost.hybrid_symbols) != 1
            or any(cost.requirements.values())):
        raise ValueError("Paid entrant counters require one fixed hybrid mana symbol")
    effect = paid_entrant_subtype_counter_child(payment)
    entrant_subtype_counter_parts(effect)
    return effect


def bind_paid_entrant_subtype_counters(host, item, result):
    program = host.semantics.get(item.semantic_key) if item.semantic_key else None
    if (program is None or item.kind != "triggered_ability" or item.targets
            or item.context.get("event") != "creature.enter"
            or item.context.get("currently_resolving") is not True
            or not host.semantic_program_is_current_trusted(program)
            or len(program.effects) != 1):
        raise ValueError("The paid entrant counter lost its original resolving trigger")
    original = validate_paid_entrant_subtype_counter_program(program, program.effects[0])
    if FrozenMap(original) != FrozenMap(result):
        raise ValueError("The paid entrant counter descriptor changed during payment")
    subtype, counter = entrant_subtype_counter_parts(result)
    reference = resolve_entry_event_counter_recipient(host, item)
    if reference is None:
        return None
    object_id = item.context["card_object_identity"].rpartition("@")[0]
    card = host.state.cards.get(object_id)
    if card is None or card.ref != reference:
        raise ValueError("The paid counter recipient could not be resolved to its original incarnation")
    _, subtypes, _ = host._effective_type_parts(card)
    amount = result[FIELD]["matched_amount"] if subtype in subtypes else counter["amount"]
    return {**counter, "card": reference, "amount": amount, "source": host._stack_source_ref(item)}
