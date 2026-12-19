"""Redoubled Stormsinger: attack batch token-copy-of-creature-tokens-entered-this-turn + delayed sacrifice."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from ..replacement.immutable import FrozenMap, thaw_value
from ..token_creation import preview_token_creation, token_copy_snapshot


CAPABILITY = "trigger.attack.token_copy_entered_this_turn_sacrifice"
MARKER_FIELD = "redoubled_stormsinger_attack_version"
DUE_FIELD = "due_redoubled_stormsinger_sacrifice_v1"
MECHANIC = "redoubled-stormsinger-token-copy-batch"
TEMPLATE = "redoubled-stormsinger-attack-copy-tokens-v1"
OPERATION = "move_if_in_zone"
CHOICE_OPERATION = "choose_redoubled_stormsinger_destinations"
CHOICE_HANDLER_ID = "choice.trigger.redoubled-stormsinger-destinations.v1"
SACRIFICE_OPERATION = "move_if_in_zone"
SOURCE_NAME = "Redoubled Stormsinger"

DEPENDENCIES = (
    CAPABILITY,
    "token.creation.fixed_copy",
    "token.creation.fixed_attacking_definition",
    "trigger.event.normalized_public_action",
    "trigger.delayed.fixed_object_action",
    "trigger.placement.apnap",
)


def event_condition() -> dict[str, str]:
    return {"field": "card", "op": "eq", "value": "$source.ref"}


def effect_spec() -> dict[str, Any]:
    return {"op": OPERATION, MARKER_FIELD: 1}


def uses_redoubled_stormsinger(effect: Any) -> bool:
    return isinstance(effect, Mapping) and (MARKER_FIELD in effect or DUE_FIELD in effect)


def redoubled_stormsinger_runtime_dependencies(program) -> tuple[str, ...]:
    from .effect_shape_walkers import nested_effects

    if not any(uses_redoubled_stormsinger(eff) for eff in nested_effects((program.effects, program.handlers))):
        return ()
    if (
        (program.event, program.active_zone) != ("creature.attacks", "battlefield")
        or program.target_schema is not None
        or program.cost_schema is not None
        or program.handlers
        or FrozenMap(program.event_condition or {}) != FrozenMap(event_condition())
        or len(program.effects) != 1
        or FrozenMap(program.effects[0]) != FrozenMap(effect_spec())
    ):
        raise ValueError("Redoubled Stormsinger requires its exact attack trigger")
    return DEPENDENCIES


def eligible_creature_tokens_entered_this_turn(host, controller: str) -> tuple[Any, ...]:
    """CR 111.1, 608.2h: controlled creature tokens on battlefield that entered this turn."""
    turn = host.state.turn_sequence
    if turn <= 0:
        return ()
    eligible = []
    for card in host.state.cards.values():
        if (
            card.zone != "battlefield"
            or card.controller != controller
            or not card.is_token
            or card.phased_out
            or card.entered_battlefield_turn_sequence != turn
        ):
            continue
        data = host._effective_card_data(card)
        if "creature" in host._type_parts(str(data.get("type_line") or ""))[0]:
            eligible.append(card)
    return tuple(sorted(eligible, key=lambda c: (c.zone_timestamp, c.object_id)))


def capture_token_copy_batch(host, controller: str) -> tuple[dict[str, Any], ...]:
    """Capture copiable values (CR 707.2) for each eligible token in entry-timestamp order."""
    entries = []
    for card in eligible_creature_tokens_entered_this_turn(host, controller):
        entries.append({
            "source_ref": card.ref,
            "source_object_id": card.object_id,
            "source_logical_object_id": card.logical_object_id,
            "copy_snapshot": token_copy_snapshot(host, card),
        })
    return tuple(entries)


def expand_batch_slot_counts(
    host,
    controller: str,
    batch: Sequence[Mapping[str, Any]],
    *,
    replacement_selections: Sequence[Any] = (),
) -> tuple[int, ...]:
    """Preview token replacement expansion for each model entry in the batch."""
    counts = []
    for entry in batch:
        resolved = preview_token_creation(
            host,
            controller,
            name="",
            quantity=1,
            tapped=True,
            attacking_groups=("any",),
            copy_of=entry["source_ref"],
            copy_snapshot=thaw_value(entry["copy_snapshot"]),
            replacement_selections=replacement_selections,
        )
        counts.append(sum(int(spec.get("quantity", 1)) for spec in resolved.specs))
    return tuple(counts)


def create_batch_and_schedule_sacrifice(
    host,
    *,
    actor: str,
    source_object_id: str | None,
    source_logical_object_id: str | None,
    batch: Sequence[Mapping[str, Any]],
    slot_counts: Sequence[int],
    destinations: Sequence[str],
    replacement_selections: Sequence[Any] = (),
    reason: str = SOURCE_NAME,
) -> tuple[str, ...]:
    """Create tapped-and-attacking token copies and schedule ONE delayed end-step sacrifice for the batch."""
    from ..trigger_processing import schedule_delayed_trigger

    if len(batch) != len(slot_counts):
        raise ValueError("Batch slot counts must match the captured token batch")
    expected_total = sum(slot_counts)
    if destinations and len(destinations) != expected_total:
        raise ValueError("Attacking destination count must match the replacement-expanded token batch")
    created_refs: list[str] = []
    subjects: list[dict[str, Any]] = []
    offset = 0
    for entry, qty in zip(batch, slot_counts, strict=True):
        if qty <= 0:
            offset += qty
            continue
        attacking_slice = tuple(destinations[offset : offset + qty]) if destinations else None
        offset += qty
        refs = tuple(
            host.create_token(
                actor,
                name="",
                quantity=1,
                copy_of=entry["source_ref"],
                copy_snapshot=thaw_value(entry["copy_snapshot"]),
                tapped=True,
                attacking=attacking_slice,
                attacking_groups=("any",) if attacking_slice else (),
                reason=reason,
                replacement_selections=replacement_selections,
            )
        )
        created_refs.extend(refs)
        for ref in refs:
            card = next((c for c in host.state.cards.values() if c.ref == ref), None)
            if card is not None and card.zone == "battlefield":
                subjects.append({
                    "object_id": card.object_id,
                    "ref": card.ref,
                    "zone_change_counter": card.zone_change_counter,
                })
    if subjects:
        payload = {
            "op": SACRIFICE_OPERATION,
            DUE_FIELD: 1,
            "subjects": subjects,
        }
        schedule_delayed_trigger(
            host,
            controller=actor,
            label=f"Sacrifice {SOURCE_NAME} tokens",
            event_kind="step.begin",
            condition={"phase": "ending", "step": "end_step"},
            stack_template={
                "label": f"{SOURCE_NAME} — sacrifice tokens",
                "context": {"dynamic_effects": [payload]},
            },
            source_object_id=source_object_id,
            source_logical_object_id=source_logical_object_id,
            referred_object_ids=tuple(s["object_id"] for s in subjects),
            once=True,
        )
    return tuple(created_refs)


def execute_due_sacrifice(
    host,
    item,
    payload: Mapping[str, Any],
    *,
    actor: str,
    reason: str = SOURCE_NAME,
    replacement_selections: Sequence[Any] = (),
) -> tuple[str, ...]:
    """CR 603.7b, 701.17a: sacrifice surviving controlled tokens from the exact created batch."""
    from ..composition_ordering import composition_resolution_actor, resolve_ordered_sacrifice_batch
    from ..errors import GameRuleError
    from ..util import stable_json
    from ..zone_transitions import ZoneTransitionOwner

    clean_payload = {
        k: thaw_value(v)
        for k, v in payload.items()
        if k not in ("reason", "_runtime_source", "_replacement_selections")
    }
    subjects = clean_payload.get("subjects")
    if (
        item.kind != "triggered_ability"
        or type(clean_payload.get(DUE_FIELD)) is not int
        or not isinstance(subjects, (list, tuple))
        or not subjects
        or stable_json(thaw_value(item.context.get("dynamic_effects"))) != stable_json([clean_payload])
    ):
        raise GameRuleError("Delayed Redoubled Stormsinger sacrifice lost its scheduled batch")
    ids: list[str] = []
    seen: set[str] = set()
    for subject in subjects:
        if (
            not isinstance(subject, Mapping)
            or set(subject) != {"object_id", "ref", "zone_change_counter"}
            or type(subject["object_id"]) is not str
            or type(subject["ref"]) is not str
            or type(subject["zone_change_counter"]) is not int
        ):
            raise GameRuleError("Delayed Redoubled Stormsinger subject identity is malformed")
        oid = subject["object_id"]
        if oid in seen:
            raise GameRuleError("Duplicate delayed sacrifice token identity")
        seen.add(oid)
        card = host.state.cards.get(oid)
        if (
            card is None
            or card.zone != "battlefield"
            or card.ref != subject["ref"]
            or card.zone_change_counter != subject["zone_change_counter"]
            or card.phased_out
            or card.controller != actor
        ):
            continue
        ids.append(oid)
    if not ids:
        return ()
    with composition_resolution_actor(actor):
        moved = resolve_ordered_sacrifice_batch(
            ZoneTransitionOwner(host),
            tuple(ids),
            actor=actor,
            reason=reason,
            replacement_selections=tuple(replacement_selections),
        )
    return tuple(card.ref for card in moved)


def execute_stormsinger_attack_trigger(
    host,
    item,
    raw_effect: Mapping[str, Any],
    *,
    instruction_pointer: int,
) -> dict[str, Any] | None:
    """Resolve Redoubled Stormsinger's attack trigger or delayed sacrifice."""
    del instruction_pointer
    actor = item.controller
    if DUE_FIELD in raw_effect:
        execute_due_sacrifice(
            host,
            item,
            raw_effect,
            actor=actor,
            replacement_selections=tuple(raw_effect.get("_replacement_selections") or ()),
        )
        return None
    stage = raw_effect.get("stage")
    source_object_id = item.source_object_id
    source_logical_object_id = item.context.get("source_logical_object_id")
    if stage == "commit":
        batch = tuple(thaw_value(entry) for entry in raw_effect.get("batch") or ())
        slot_counts = tuple(int(c) for c in raw_effect.get("slot_counts") or ())
        destinations = tuple(str(d) for d in raw_effect.get("destinations") or ())
        create_batch_and_schedule_sacrifice(
            host,
            actor=actor,
            source_object_id=source_object_id,
            source_logical_object_id=source_logical_object_id,
            batch=batch,
            slot_counts=slot_counts,
            destinations=destinations,
            replacement_selections=tuple(raw_effect.get("_replacement_selections") or ()),
        )
        return None
    if stage is not None:
        raise ValueError(f"Unknown Redoubled Stormsinger stage: {stage!r}")
    batch = capture_token_copy_batch(host, actor)
    if not batch:
        return None
    replacements = tuple(raw_effect.get("_replacement_selections") or ())
    slot_counts = expand_batch_slot_counts(host, actor, batch, replacement_selections=replacements)
    total_slots = sum(slot_counts)
    if total_slots <= 0:
        return None
    from .mishra_claimed_by_gix import legal_attack_recipients

    recipients = tuple(r.reference for r in legal_attack_recipients(host, actor))
    if len(recipients) <= 1:
        destinations = (recipients[0],) * total_slots if recipients else ()
        create_batch_and_schedule_sacrifice(
            host,
            actor=actor,
            source_object_id=source_object_id,
            source_logical_object_id=source_logical_object_id,
            batch=batch,
            slot_counts=slot_counts,
            destinations=destinations,
            replacement_selections=replacements,
        )
        return None
    return {
        "op": CHOICE_OPERATION,
        "schema_version": 1,
        "player": actor,
        "batch": list(batch),
        "slot_counts": list(slot_counts),
        "destinations": list(recipients),
        "replacement_selections": list(replacements),
    }
