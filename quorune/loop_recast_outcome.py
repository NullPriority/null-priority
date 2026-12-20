"""Validate a public sacrifice and recast cycle against its native boundaries."""

from dataclasses import fields, replace

from .loop_transcript import public_effect_events
from .model import GameState
from .rules.object_continuation import CAST_COST_PROVENANCE_FIELD, CastCostProvenance, ObjectContinuationError
from .stack_resolution_authority_model import permanent_entry_counter
from .util import stable_json


RECAST_CYCLE_EVENTS = frozenset({"zone.move", "mana.ability", "stack.cast", "priority.pass", "stack.resolve"})
_RECAST_FACTS = (
    "card_arrived_graveyard", "permanent_died", "creature_died", "permanent_arrived_graveyard",
    "permanent_left", "permanent_sacrificed", "card_left_graveyard", "spell_mana_spent",
    "spell_cast", "permanent_entered",
)
_RECAST_OUTPUT_FIELDS = frozenset({
    "action_opportunities", "capabilities", "events", "event_sequence", "opportunity_sequence",
    "pending_decision", "priority_epoch", "ref_counters", "revision", "cards", "players",
    "spell_resolution_name_ledger", "timestamp_sequence", "turn_history",
})


def public_recast_cycle_outcome(
    before: GameState, after: GameState, seat: str, object_id: str,
) -> str | None:
    """Recognize a bounded public creature recurrence whose only output is history."""
    prior = before.cards.get(object_id)
    current = after.cards.get(object_id)
    if prior is None or current is None:
        return None
    stack_counter = prior.zone_change_counter + 2
    returned_counter = permanent_entry_counter(stack_counter, after.permanent_entry_identity_version)
    prior_annotations = {k: v for k, v in prior.annotations.items() if k != CAST_COST_PROVENANCE_FIELD}
    current_annotations = {k: v for k, v in current.annotations.items() if k != CAST_COST_PROVENANCE_FIELD}
    has_prior_prov = CAST_COST_PROVENANCE_FIELD in prior.annotations
    has_current_prov = CAST_COST_PROVENANCE_FIELD in current.annotations
    if has_prior_prov != has_current_prov or prior_annotations != current_annotations:
        return None
    before_prov = after_prov = None
    if has_prior_prov:
        try:
            before_prov = CastCostProvenance.from_dict(prior.annotations[CAST_COST_PROVENANCE_FIELD])
            after_prov = CastCostProvenance.from_dict(current.annotations[CAST_COST_PROVENANCE_FIELD])
        except ObjectContinuationError:
            return None
        stack_inc = f"{object_id}@{stack_counter}"
        if (
            not before_prov.binding.matches_current(
                object_id=object_id, zone="battlefield", logical_object_id=prior.logical_object_id,
            )
            or not after_prov.binding.matches_current(
                object_id=object_id, zone="battlefield", logical_object_id=current.logical_object_id,
            )
            or after_prov.binding.origin_logical_object_id != stack_inc
            or after_prov.cast_origin != "graveyard"
            or after_prov.caster != seat
            or after_prov.origin_owner != prior.owner
            or replace(after_prov, binding=before_prov.binding, stack_ref=before_prov.stack_ref) != before_prov
        ):
            return None
    if (
        prior.zone != "battlefield" or prior.face_down or prior.phased_out
        or prior.is_token or prior.owner != seat or prior.controller != seat
        or prior.attachments or prior.attached_to is not None
        or current.zone_change_counter != returned_counter
        or current.zone_timestamp != after.timestamp_sequence
        or current.acquired_control_timestamp != current.zone_timestamp
        or after.timestamp_sequence != before.timestamp_sequence + 3
        or replace(
            current, zone_change_counter=prior.zone_change_counter, zone_timestamp=prior.zone_timestamp,
            acquired_control_timestamp=prior.acquired_control_timestamp,
            annotations=prior.annotations,
        ) != prior
    ):
        return None
    if before.cards.keys() != after.cards.keys() or any(
        card != after.cards[key] for key, card in before.cards.items() if key != object_id
    ):
        return None
    if any(
        getattr(before, attr.name) != getattr(after, attr.name)
        for attr in fields(before) if attr.name not in _RECAST_OUTPUT_FIELDS
    ) or before.players.keys() != after.players.keys():
        return None
    for actor, player in before.players.items():
        latest = after.players[actor]
        if replace(latest, stats={
            key: value for key, value in latest.stats.items() if key != "decision_optimization"
        }) != replace(player, stats={
            key: value for key, value in player.stats.items() if key != "decision_optimization"
        }):
            return None

    events = after.events[len(before.events):]
    public = public_effect_events(events, RECAST_CYCLE_EVENTS)
    if public is None:
        return None
    moves = [event for event in public if event.code != "priority.pass"]
    if tuple(event.code for event in moves) != ("zone.move", "mana.ability", "stack.cast", "stack.resolve"):
        return None
    depart, payment, cast, resolution = (event.details for event in moves)
    if (
        any(event.actor != seat for event in moves[1:])
        or (depart.get("object"), depart.get("from"), depart.get("to"), depart.get("reason"))
        != (prior.ref, "battlefield", "graveyard", "activated ability cost")
        or payment.get("cost_objects") != [prior.ref]
        or (cast.get("object"), cast.get("from")) != (prior.ref, "graveyard")
        or (after_prov is not None and after_prov.stack_ref != cast.get("stack"))
        or resolution.get("stack") != cast.get("stack") or resolution.get("destination") != "battlefield"
        or resolution.get("effects") != []
    ):
        return None

    ledger = before.spell_resolution_name_ledger
    if (
        ledger is None or ledger.cast_history is None
        or not ledger.history.has_same_name_resolution(seat, (prior.printed_name,))
        or after.spell_resolution_name_ledger != replace(
            ledger, cast_history=ledger.cast_history.note_cast(caster=seat, names=(prior.printed_name,)),
        )
    ):
        return None

    old_history, history = before.turn_history, after.turn_history
    if (
        old_history is None or history is None or history.turn_sequence != old_history.turn_sequence
        or history.events[:len(old_history.events)] != old_history.events
    ):
        return None
    facts = history.events[len(old_history.events):]
    middle = f"{object_id}@{prior.zone_change_counter + 1}"
    stack_ref = f"{object_id}@{stack_counter}"
    expected_refs = (
        middle, prior.logical_object_id, prior.logical_object_id, prior.logical_object_id,
        prior.logical_object_id, prior.logical_object_id, middle, None,
        stack_ref, current.logical_object_id,
    )
    if (
        tuple(fact.kind for fact in facts) != _RECAST_FACTS
        or tuple(fact.object_incarnation for fact in facts) != expected_refs
        or any(fact.actor != seat or fact.target is not None or fact.target_object_incarnation is not None
               for fact in facts)
    ):
        return None

    incarnations = {
        prior.logical_object_id: "$original",
        middle: "$graveyard",
        stack_ref: "$stack",
        current.logical_object_id: "$returned",
    }
    return stable_json({
        "facts": [
            {**fact.to_dict(), "object_incarnation": incarnations.get(fact.object_incarnation)}
            for fact in facts
        ],
        "mana": payment.get("bundle"),
        "cast": {key: value for key, value in cast.items() if key != "stack"},
    })
