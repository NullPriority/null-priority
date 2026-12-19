from __future__ import annotations

"""Resume Connive for the original payment creatures of a real resolving spell."""

from collections.abc import Mapping
from ..connive import CONNIVE_CAPABILITY, ConnivingObject, FixedConniveSpec, connive_effect
from ..convoke import ConvokePaymentPlan
from ..native_rules import native
from ..replacement.immutable import FrozenMap
from .effect_shape_walkers import nested_effects


OPERATION = "convoked_creatures_connive"
CAPABILITY = "casting.result.committed_convokers_connive"
TEMPLATE = "destroy-creature-or-planeswalker-then-paid-convoke-connive-v1"
MECHANIC = "fixed-destruction-then-committed-convoke-connive"
RECEIPT = "actual_convoked_creature_receipt"
GROUPS = "sealed_connive_groups"
_STARTED = "paid_connive_started_v2"
DEPENDENCIES = (CAPABILITY, CONNIVE_CAPABILITY, "casting.payment.convoke", "permanent.destroy.effect",
                "resolution.effect_sequence.fixed_clauses",
                "target.revalidate_resolution")


def target_schema():
    return {"zones": ["battlefield"], "categories": ["permanent"], "types_any": ["creature", "planeswalker"], "count": 1}


def effects():
    return ({"op": "destroy", "card": "$target.0"},
            {"op": OPERATION, "schema_version": 1, "controller": "$controller"})


def node_dependencies(rows, schema):
    if (len(rows) != 2 or FrozenMap(schema or {}) != FrozenMap(target_schema())
            or type((schema or {}).get("count")) is not int
            or tuple(map(FrozenMap, rows)) != tuple(map(FrozenMap, effects()))
            or type(rows[1].get("schema_version")) is not int):
        return ()
    return DEPENDENCIES


def is_closed_convoked_connive_program(program):
    return (
        (program.event, program.active_zone) == ("resolve", "stack")
        and program.provenance.get("template_id") == TEMPLATE
        and bool(node_dependencies(program.effects, program.target_schema))
        and program.trigger_limit is None and program.event_condition is None
        and set(DEPENDENCIES) <= set(program.capability_dependencies)
    )


def program_dependencies(program):
    if (CAPABILITY not in program.capability_dependencies
            and not any(effect.get("op") == OPERATION for effect in nested_effects(program.effects))):
        return ()
    if program.requires_arbiter or not is_closed_convoked_connive_program(program):
        raise ValueError("Only the original ordered resolving spell may use the committed Convoke receipts")
    return DEPENDENCIES


def committed_convoker_context(host, program, native_option, actual_tap_cards, controller):
    if program is None or CAPABILITY not in program.capability_dependencies:
        return {}
    if not program_dependencies(program):
        raise ValueError("The payment does not belong to an original Convoke result")
    raw = native_option.get("convoke_payment")
    plan = ConvokePaymentPlan.from_dict(raw) if raw is not None else None
    by_ref = {card.ref: card for card in actual_tap_cards}
    paid = plan.selected_refs if plan is not None else ()
    if not native.convoked_connive_receipt_refs(paid, tuple(by_ref)):
        raise ValueError("A Convoke receipt requires exact distinct already paid tap contributions")
    rows = []
    for contribution in plan.contributions if plan is not None else ():
        chosen = contribution.candidate
        card = by_ref[chosen.ref]
        if (card.zone != "battlefield" or card.object_id != chosen.object_id
                or card.logical_object_id != chosen.logical_object_id or card.controller != controller or not card.tapped):
            raise ValueError("Convoke did not commit the original creature incarnation")
        rows.append(ConnivingObject(card.object_id, card.logical_object_id, card.ref, card.controller).to_dict())
    from .connive_type_facts import paid_convoker_facts

    return {RECEIPT: {"schema_version": 1, "rows": rows},
            **paid_convoker_facts(host, tuple(by_ref[ref] for ref in paid))}


def read_convoked_connive_objects(value):
    if (not isinstance(value, Mapping) or set(value) != {"schema_version", "rows"}
            or type(value["schema_version"]) is not int or value["schema_version"] != 1
            or not isinstance(value["rows"], (list, tuple))):
        raise ValueError("The paid Convoke receipt has a closed scope and version")
    rows = tuple(ConnivingObject.from_dict(row) for row in value["rows"])
    if (len({row.object_id for row in rows}) != len(rows)
            or len({row.logical_object_id for row in rows}) != len(rows)
            or len({row.ref for row in rows}) != len(rows)):
        raise ValueError("A Convoke creature cannot appear twice in one payment receipt")
    return rows


def preserve_convoker_departure(item, card):
    if RECEIPT not in item.context:
        return
    rows = read_convoked_connive_objects(item.context[RECEIPT])
    for index, row in enumerate(rows):
        if (row.object_id, row.logical_object_id, row.ref) == (card.object_id, card.logical_object_id, card.ref):
            updated = list(row.to_dict() for row in rows)
            updated[index] = ConnivingObject(card.object_id, card.logical_object_id, card.ref, card.controller).to_dict()
            item.context[RECEIPT] = {"schema_version": 1, "rows": updated}
            return


def bound_connive_step(conniver):
    return {**connive_effect(FixedConniveSpec(), card=conniver.ref, player=conniver.controller),
            "_connive_stage": "draw", "_conniver": conniver.to_dict()}


def _unstarted_groups(host, item, paid):
    from ..semantic_choices.connive import subject_groups

    started = item.context.get(_STARTED, ())
    if (not isinstance(started, (list, tuple)) or any(type(key) is not str for key in started)
            or len(started) != len(set(started))
            or not set(started) <= {row.logical_object_id for row in paid}):
        raise ValueError("Connive progress differs from the payment receipt")
    return subject_groups(
        host.apnap_order(), (row for row in paid if row.logical_object_id not in started),
        lambda row: host.state.cards.get(row.object_id),
    )


def _bound_rows(seat, subjects):
    return tuple({**row.to_dict(), "controller": seat} for row in subjects)


def bind_paid_connive_step(host, item, effect):
    if RECEIPT not in item.context:
        return
    from .connive_type_facts import PAID_CONVOKER_LKI, begin

    retained = ConnivingObject.from_dict(effect["_conniver"])
    paid = read_convoked_connive_objects(item.context[RECEIPT])
    if _STARTED in item.context:
        from ..semantic_choices.connive import next_subject

        selected = next_subject(_unstarted_groups(host, item, paid), retained.controller, [retained.ref])
        if retained.to_dict() != {**selected.to_dict(), "controller": retained.controller}:
            raise ValueError("Connive step changed the chosen creature's incarnation")
    elif not any((retained.object_id, retained.logical_object_id, retained.ref) ==
                 (row.object_id, row.logical_object_id, row.ref) for row in paid):
        raise ValueError("Connive step lost its original paid creature")
    card = host.state.cards.get(retained.object_id)
    last_known = item.context.get(PAID_CONVOKER_LKI, {}).get(retained.logical_object_id)
    begin(host, item, retained, card, last_known=last_known)
    if _STARTED in item.context:
        item.context[_STARTED] = [*item.context[_STARTED], retained.logical_object_id]


def bind_convoked_connive(host, item, raw):
    program = host.semantics.get(item.semantic_key) if item.semantic_key else None
    if (item.kind not in {"spell", "spell_copy"} or item.context.get("currently_resolving") is not True
            or program is None or CAPABILITY not in program.capability_dependencies or not program_dependencies(program)
            or not host.semantic_program_is_current_trusted(program)):
        raise ValueError("Conniving payment creatures require the original resolving removal spell")
    retained = read_convoked_connive_objects(item.context.get(RECEIPT))
    eligible = _unstarted_groups(host, item, retained)
    if FrozenMap(raw) == FrozenMap(program.effects[1]):
        if not eligible:
            return None
        # The continuation re-enters here after the entire draw/discard/counter/event
        # sequence. Only the authoritative receipt and committed starts survive it.
        item.context.setdefault(_STARTED, [])
        seat, subjects = eligible[0]
        offer = {"schema_version": 2, "rows": _bound_rows(seat, subjects)}
        return {**raw, "controller": item.controller, GROUPS: offer, "player": seat}

    # Only historical checkpoints can contain preordered controller suffixes.
    if _STARTED in item.context:
        raise ValueError("Paid Connive must refresh the remaining payment creatures")
    groups = tuple(_bound_rows(seat, subjects) for seat, subjects in eligible)
    normalized = {**program.effects[1], "controller": item.controller}
    if ({key: value for key, value in raw.items() if key not in {GROUPS, "player"}} != normalized
            or not isinstance(raw.get(GROUPS), (tuple, list)) or not raw[GROUPS]
            or FrozenMap({"groups": raw[GROUPS]}) != FrozenMap({"groups": groups[-len(raw[GROUPS]):]})
            or raw["player"] != raw[GROUPS][0][0]["controller"]):
        raise ValueError("The remaining Connive groups changed their original paid creatures")
    return raw
