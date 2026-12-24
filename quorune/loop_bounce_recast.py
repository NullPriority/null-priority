"""Verify a public cycle that alternates two casts and two returns to hand."""

from collections.abc import Sequence
from dataclasses import dataclass, replace

from .mana import MANA_COLORS
from .loop_transcript import public_effect_events, state_changed_outside
from .model import Event, GameState
from .rules.object_continuation import CAST_COST_PROVENANCE_FIELD
from .stack_resolution_authority_model import permanent_entry_counter


BOUNCE_RECAST_EVENTS = frozenset({
    "mana.ability", "stack.cast", "stack.trigger", "permanent.return_to_owner_hand", "stack.resolve", "priority.pass",
})


@dataclass(frozen=True, slots=True)
class BounceRecast:
    source: str
    alternate: str
    mana_ability: str
    trigger_source: str
    trigger_program: str
    gain: tuple[tuple[str, int], ...]


def _recast_effects(events: Sequence[Event]) -> list[Event]:
    return [event for event in events if event.code not in {"decision.response", "priority.pass"}]


def public_bounce_recast(events: Sequence[Event], seat: str) -> BounceRecast | None:
    effects = public_effect_events(events, BOUNCE_RECAST_EVENTS, omit_passes=True)
    if effects is None:
        return None
    if (tuple(event.code for event in effects) != ("mana.ability",) + (
        "stack.cast", "stack.trigger", "permanent.return_to_owner_hand", "stack.resolve", "stack.resolve",
    ) * 2 or any(event.actor != seat for event in effects)):
        return None
    mana, cast_a, target_a, returned_a, bounced_a, resolved_a, cast_b, target_b, returned_b, bounced_b, resolved_b = (
        event.details for event in effects
    )
    source, alternate, ability = mana.get("source"), cast_a.get("object"), mana.get("ability")
    origin, program = target_a.get("source"), target_a.get("semantic_program")
    if (not all(isinstance(part, str) and part for part in (source, alternate, ability, origin, program))
            or len({source, alternate, origin}) != 3 or cast_b.get("object") != source
            or mana.get("from") != "battlefield" or mana.get("cost_objects")):
        return None
    bundle = mana.get("bundle")
    if (not isinstance(bundle, dict) or not bundle
            or any(color not in MANA_COLORS or type(amount) is not int or amount < 1 for color, amount in bundle.items())):
        return None
    stack_refs = [row.get("stack") for row in (cast_a, target_a, cast_b, target_b)]
    if any(not isinstance(ref, str) or not ref for ref in stack_refs) or len(set(stack_refs)) != 4:
        return None
    for returned, cast, trigger, move, bounce, resolved in (
        (source, cast_a, target_a, returned_a, bounced_a, resolved_a),
        (alternate, cast_b, target_b, returned_b, bounced_b, resolved_b),
    ):
        requirements = cast.get("requirements")
        if (cast.get("from") != "hand" or cast.get("cost_option") != "normal"
                or not isinstance(requirements, dict) or any(type(value) is not int or value for value in requirements.values())
                or any(cast.get(key) for key in (
                    "payment", "mana_sources", "targets", "modes", "x", "commander_tax",
                    "exiled_for_cost", "additional_cost_objects", "tap_cost_objects",
                ))
                or (trigger.get("source"), trigger.get("semantic_program"), trigger.get("event")) != (origin, program, "spell.cast")
                or (move.get("object"), move.get("owner"), move.get("origin_controller"),
                    move.get("requested_destination"), move.get("destination")) != (returned, seat, seat, "hand", "hand")
                or bounce.get("stack") != trigger.get("stack")
                or bounce.get("effects") != [{"op": "bounce", "card": "$target.0"}]
                or resolved.get("stack") != cast.get("stack") or resolved.get("destination") != "battlefield"
                or resolved.get("effects") != []):
            return None
    return BounceRecast(source, alternate, ability, origin, program,
                        tuple((color, bundle[color]) for color in MANA_COLORS if color in bundle))


def bounce_recast_pass_bounds(events: Sequence[Event]) -> tuple[tuple[int, ...], tuple[int, ...]]:
    """Identify the four passes around the two bounce triggers and spells."""
    _, _, first_trigger, _, first_bounce, first_spell, _, second_trigger, _, second_bounce, second_spell = (
        event.event_id for event in _recast_effects(events)
    )
    return (first_trigger, first_bounce, second_trigger, second_bounce), (
        first_bounce, first_spell, second_bounce, second_spell,
    )


def witnessed_bounce_recast(
    state: GameState, seat: str,
) -> tuple[BounceRecast, tuple[Sequence[Event], Sequence[Event]]] | None:
    if state.stack or not any(event.code == "permanent.return_to_owner_hand" for event in state.events[-50:]):
        return None
    history = state.events[-150:]
    starts = [index for index, event in enumerate(history) if event.code == "mana.ability"]
    if len(starts) < 2:
        return None
    first, second = starts[-2:]
    earlier, latest = history[first:second], history[second:]
    outcome = public_bounce_recast(latest, seat)
    if outcome is None or public_bounce_recast(earlier, seat) != outcome:
        return None
    cards = {card.ref: card for card in state.cards.values()
             if card.owner == seat and card.controller == seat and not card.face_down and not card.phased_out}
    source, alternate, trigger = (cards.get(ref) for ref in (outcome.source, outcome.alternate, outcome.trigger_source))
    if (source is None or alternate is None or trigger is None
            or (source.zone, alternate.zone, trigger.zone) != ("battlefield", "hand", "battlefield")):
        return None
    return outcome, (earlier, latest)


def recast_historic_stats(state: GameState, seat: str, repeats: int) -> dict:
    """Each certified cycle casts both artifacts once on the same turn."""
    from .semantic_runtime.draw_library_03_runtime import (
        HISTORIC_CAST_COUNT_FIELD, HISTORIC_CAST_TURN_FIELD, historic_spells_cast_this_turn,
    )

    return {
        HISTORIC_CAST_TURN_FIELD: state.turn_sequence,
        HISTORIC_CAST_COUNT_FIELD: historic_spells_cast_this_turn(state, seat) + 2 * repeats,
    }


def verify_bounce_recast(before: GameState, after: GameState, seat: str, outcome: BounceRecast, journal_fields: set[str]) -> bool:
    if (public_bounce_recast(after.events[len(before.events):], seat) != outcome
            or before.stack or after.stack or after.timestamp_sequence != before.timestamp_sequence + 6
            or before.cards.keys() != after.cards.keys() or before.players.keys() != after.players.keys()
            or state_changed_outside(before, after, journal_fields | {
                "players", "cards", "turn_history", "timestamp_sequence", "spell_resolution_name_ledger",
                })):
        return False
    cards = {card.ref: card for card in before.cards.values() if card.ref in {outcome.source, outcome.alternate}}
    if set(cards) != {outcome.source, outcome.alternate}:
        return False
    source, alternate = cards[outcome.source], cards[outcome.alternate]
    if (source.zone, alternate.zone) != ("battlefield", "hand"):
        return False
    cycle_step = permanent_entry_counter(2, before.permanent_entry_identity_version)
    current_source, current_alternate = after.cards[source.object_id], after.cards[alternate.object_id]
    recast_events = _recast_effects(after.events[len(before.events):])
    source_cast_stack_ref = recast_events[6].details.get("stack")
    expected_source_provenance = {
        "schema_version": 1,
        "binding": {
            "object_id": source.object_id,
            "origin_zone": "stack",
            "destination_zone": "battlefield",
            "origin_logical_object_id": f"{source.object_id}@{source.zone_change_counter + 2}",
            "destination_logical_object_id": current_source.logical_object_id,
            "rule_id": "400.7d",
        },
        "caster": seat,
        "cast_origin": "hand",
        "origin_owner": seat,
        "stack_ref": source_cast_stack_ref,
        "declared_costs": [],
        "mana_spent_by_type": {},
        "treasure_mana_spent": 0,
        "is_spell_copy": False,
    }
    for prior, current, zone_delta, control_delta in ((source, current_source, 6, 6), (alternate, current_alternate, 5, 3)):
        prior_annotations = prior.annotations
        current_annotations = current.annotations
        if prior is source and current_annotations != prior_annotations:
            if current_annotations.get(CAST_COST_PROVENANCE_FIELD) != expected_source_provenance:
                return False
            prior_annotations = {k: v for k, v in prior_annotations.items() if k != CAST_COST_PROVENANCE_FIELD}
            current_annotations = {k: v for k, v in current_annotations.items() if k != CAST_COST_PROVENANCE_FIELD}
        if (prior.is_token or prior.is_commander or prior.face_down or prior.phased_out or prior.owner != seat
                or prior.attachments or prior.attached_to is not None
                or current.zone_change_counter != prior.zone_change_counter + cycle_step
                or current.zone_timestamp != before.timestamp_sequence + zone_delta
                or current.acquired_control_timestamp != before.timestamp_sequence + control_delta
                or replace(current, zone_change_counter=prior.zone_change_counter, zone_timestamp=prior.zone_timestamp,
                           acquired_control_timestamp=prior.acquired_control_timestamp,
                           annotations=prior_annotations) != replace(prior, annotations=prior_annotations)
                or current_annotations != prior_annotations):
            return False
    if any(card != after.cards[key] for key, card in before.cards.items() if key not in {source.object_id, alternate.object_id}):
        return False
    gains = dict(outcome.gain)
    for actor, player in before.players.items():
        latest = after.players[actor]
        if replace(latest, stats=player.stats, mana_pool=player.mana_pool) != player:
            return False
        if any(latest.mana_pool[color] != amount + (gains.get(color, 0) if actor == seat else 0)
               for color, amount in player.mana_pool.items()):
            return False
        prior_stats = {key: value for key, value in player.stats.items() if key != "decision_optimization"}
        current_stats = {key: value for key, value in latest.stats.items() if key != "decision_optimization"}
        if actor == seat and prior_stats.get("mana_provenance_v1") != current_stats.get("mana_provenance_v1"):
            prior_lots = prior_stats.get("mana_provenance_v1") or []
            current_lots = current_stats.get("mana_provenance_v1") or []
            expected_lot = {
                "bundle": gains,
                "snow": False,
                "restriction": None,
                "source_ref": source.ref,
                "producer_identity": [source.object_id, source.logical_object_id],
            }
            if (not isinstance(prior_lots, list) or not isinstance(current_lots, list)
                    or current_lots != [*prior_lots, expected_lot]):
                return False
            prior_stats = {key: value for key, value in prior_stats.items() if key != "mana_provenance_v1"}
            current_stats = {key: value for key, value in current_stats.items() if key != "mana_provenance_v1"}
        if actor == seat:
            prior_stats.update(recast_historic_stats(before, seat, 1))
        if current_stats != prior_stats:
            return False
    ledger = before.spell_resolution_name_ledger
    if ledger is None or ledger.cast_history is None:
        return False
    cast_history = ledger.cast_history
    for card in (alternate, source):
        if not ledger.history.has_same_name_resolution(seat, (card.printed_name,)):
            return False
        cast_history = cast_history.note_cast(caster=seat, names=(card.printed_name,))
    if after.spell_resolution_name_ledger != replace(ledger, cast_history=cast_history):
        return False
    old, new = before.turn_history, after.turn_history
    if (old is None or new is None or new.events[:len(old.events)] != old.events
            or replace(new, events=old.events) != old):
        return False
    alt_cast = f"{alternate.object_id}@{alternate.zone_change_counter + 1}"
    alt_entered = f"{alternate.object_id}@{permanent_entry_counter(alternate.zone_change_counter + 1, before.permanent_entry_identity_version)}"
    src_cast = f"{source.object_id}@{source.zone_change_counter + 2}"
    return tuple((fact.kind, fact.actor, fact.object_incarnation) for fact in new.events[len(old.events):]) == (
        ("spell_cast", seat, alt_cast),
        ("permanent_arrived_hand", seat, source.logical_object_id),
        ("permanent_left", seat, source.logical_object_id),
        ("permanent_entered", seat, alt_entered),
        ("spell_cast", seat, src_cast),
        ("permanent_arrived_hand", seat, alt_entered),
        ("permanent_left", seat, alt_entered),
        ("permanent_entered", seat, current_source.logical_object_id),
    )
