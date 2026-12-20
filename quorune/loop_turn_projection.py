"""Advance the clock and journals of a closed, resource-neutral extra turn."""

from dataclasses import dataclass, fields, replace

from .loop_known_top_turn import _returns_blinked_targets, schedules_turn_for_caster
from .loop_priority_interval import PriorityInterval
from .loop_rule_closure import fixed_loop_activation
from .permissions import current_turn_controller


_CARD_CLOCKS = frozenset({
    "zone_change_counter", "zone_timestamp", "acquired_control_turn_count",
    "acquired_control_timestamp", "entered_battlefield_turn_sequence",
})


def certify_closed_extra_turn(host, seat, roles) -> bool:
    """Exclude rule sources whose behaviour may change across skipped turns."""
    state = host.state
    watch = state.mandatory_linked_loop
    if (
        state.active_player != seat or state.stack or state.extra_turns or state.scheduled_turn_skips
        or state.delayed_triggers or state.continuous_effects or state.annotations or state.pending_trigger_batches
        or state.additional_beginning_phases or state.additional_end_steps or state.extra_combat_phases
        or state.main_phase_extra_combats or state.main_phase_combat_schedule or state.inserted_main_phase_count
        or state.next_player_untap_restrictions or state.damage_prevention_shields or state.damage_redirections
        or state.monarch or state.initiative or state.day_night or state.soulbond_pairs
        or (watch is not None and (watch.anchor is not None or watch.cursor is not None or watch.distance or watch.family))
        or host.semantics.runtime_handler_compatibility_enabled
        or any(current_turn_controller(state, actor) for actor in state.active_seats())
    ):
        return False
    participants = {roles.turn_spell, roles.return_spell, *roles.blink_targets}
    certified = set()
    for card in state.cards.values():
        if card.zone == "outside":
            continue
        if (
            card.face_down or card.phased_out or card.active_face is not None or card.is_token
            or card.attachments or card.attached_to
            or any(
                key != "last_permanent_activation"
                or not isinstance(value, list)
                or len(value) != 2
                or value[0] != card.logical_object_id
                or type(value[1]) is not int
                or not 0 <= value[1] <= state.turn_sequence
                for key, value in card.annotations.items()
            )
            or card.permanent_composition is not None
            or card.shared_type_doors is not None or card.temporary_keywords or card.marked_damage or card.counters
            or card.deathtouch_damage or card.object_kind != "card"
        ):
            return False
        record = host.card_record(card)
        if record is None or record.layout != "normal" or record.faces:
            return False
        if set(record.keywords) - ({"Flying"} if card.zone == "command" else set()):
            return False
        if card.ref not in participants and card.zone != "command" and not record.type_line.startswith("Basic Land — "):
            return False
        for program in host.semantics.programs_for_oracle(card.oracle_id):
            if program.event == "intrinsic_ability" and not program.effects and not program.handlers:
                continue
            if (card.zone == "command" and program.active_zone == "battlefield"
                    and program.event in {"continuous", "permanent.enter"}):
                continue
            if (not host.semantic_program_is_current_trusted(program) or program.trigger_limit is not None):
                return False
            if card.ref == roles.turn_spell and not program.handlers and program.event_condition is None and (
                program.event == "resolve" and program.active_zone == "stack"
                and schedules_turn_for_caster(program.effects, seat, roles.turn_targets)
            ):
                certified.add("extra_turn")
            elif card.ref == roles.return_spell and not program.handlers and program.event_condition is None and (
                program.event == "resolve" and program.active_zone == "stack" and _returns_blinked_targets(program.effects)
            ):
                certified.add("return")
            elif (card.ref, program.key) == roles.hand_trigger and not program.handlers and program.event_condition is None and (
                program.event == "permanent.enter.self" and program.active_zone == "battlefield"
                and program.effects == [
                    {"op": "return_graveyard_card_to_owner_hand", "card": "$target.0"},
                ]
            ):
                certified.add("hand")
            elif (card.ref, program.key) == roles.library_trigger and not program.handlers and (
                program.event == "permanent.enter.self" and program.active_zone == "battlefield"
                and program.event_condition == {"field": "tapped", "op": "falsy", "value": True}
                and program.effects == [{"op": "offer_optional_effect", "player": "$controller", "effects": [
                    {"op": "move", "card": "$target.0", "destination": "library", "position": "top"},
                ]}]
            ):
                certified.add("top")
            elif card.ref == roles.library_trigger[0] and program.event == "zone.change" and program.active_zone == "all" and (
                not program.effects and program.event_condition is None
                and program.handlers == [{
                    "handler_id": "replacement.zone.entry-state-fixed-condition.v1", "schema_version": 1,
                    "event": "zone.change", "subject": {"types_all": ["land"]},
                    "condition": {"metric": "controller_islands", "minimum": 3, "maximum": None, "tapped_when_met": False},
                }]
            ):
                continue
            elif (card.zone == program.active_zone == "command"
                  and program.event_condition is None and fixed_loop_activation(program)):
                continue
            else:
                return False
    return certified == {"extra_turn", "return", "hand", "top"}


def _card_clock_changes(before, after):
    changes = {}
    activated = []
    for object_id, card in before.cards.items():
        current = after.cards[object_id]
        deltas = {}
        for field in fields(card):
            prior, value = getattr(card, field.name), getattr(current, field.name)
            if prior == value:
                continue
            if field.name == "annotations" and card.zone == "battlefield" and current.zone == "battlefield":
                old_mark = prior.get("last_permanent_activation")
                new_mark = value.get("last_permanent_activation")
                restored = {k: v for k, v in value.items() if k != "last_permanent_activation"}
                if old_mark is not None:
                    restored["last_permanent_activation"] = old_mark
                if (new_mark == [card.logical_object_id, before.turn_sequence]
                        and (old_mark is None or (
                            isinstance(old_mark, list) and len(old_mark) == 2
                            and old_mark[0] == card.logical_object_id
                            and type(old_mark[1]) is int and old_mark[1] < before.turn_sequence
                        ))
                        and restored == prior):
                    activated.append(object_id)
                    continue
            if field.name not in _CARD_CLOCKS or type(prior) is not int or type(value) is not int or value < prior:
                return None
            deltas[field.name] = value - prior
        if deltas:
            changes[object_id] = deltas
    return changes, tuple(activated)


@dataclass(frozen=True, slots=True)
class ExtraTurnStride:
    cards: dict[str, dict[str, int]]
    interval: PriorityInterval
    timestamps: int
    opportunities: int
    activated_marks: tuple[str, ...] = ()


def observe_extra_turn_stride(before, after, seat, roles) -> ExtraTurnStride | None:
    if after.cards.keys() != before.cards.keys():
        return None
    observed = _card_clock_changes(before, after)
    if observed is None:
        return None
    changes, activated = observed
    if not changes or {after.cards[oid].ref for oid in changes} != {
        roles.turn_spell, roles.return_spell, *roles.blink_targets,
    }:
        return None
    interval = PriorityInterval.between(
        before, after, stack_refs=4, trigger_batches=1,
        additional_refs={"X": 1, "CD": 1, f"yield_change:draw:{seat}": 1, f"yield_change:action:{seat}": 1},
    )
    timestamps = after.timestamp_sequence - before.timestamp_sequence
    opportunities = after.opportunity_sequence - before.opportunity_sequence
    old_upkeep, upkeep = before.players[seat].last_upkeep_timestamp, after.players[seat].last_upkeep_timestamp
    if (interval is None or type(old_upkeep) is not int or type(upkeep) is not int
            or upkeep - old_upkeep != timestamps or min(timestamps, opportunities) <= 0):
        return None
    return ExtraTurnStride(changes, interval, timestamps, opportunities, activated)


def project_closed_extra_turns(session, before, seat, roles, stride: ExtraTurnStride, repeats, holds) -> bool:
    """Apply the witnessed temporal changes after the caller proves rules closure."""
    engine, state = session.engine, session.state
    if repeats < 1:
        return False
    changes = stride.cards
    old_turn, turn = before.current_turn, state.current_turn
    old_history, history = before.turn_history, state.turn_history
    ledger, old_ledger = state.spell_resolution_name_ledger, before.spell_resolution_name_ledger
    old_player, player = before.players[seat], state.players[seat]
    if (
        old_turn is None or turn is None or old_history is None or history is None
        or old_ledger is None or ledger is None or old_ledger.pending or ledger.pending
        or ledger.cast_history is None or old_ledger.cast_history is None
        or ledger.history != old_ledger.history or len(history.events) != 1
        or turn.turn_id != f"X{state.ref_counters['X']}" or turn.created_sequence != state.turn_sequence - 1
        or state.turn_sequence != before.turn_sequence + 1 or old_turn.created_sequence != turn.created_sequence - 1
        or not turn.extra or not old_turn.extra or turn.skip_steps or old_turn.skip_steps
        or old_turn.source != roles.turn_spell or turn.source != roles.turn_spell or turn.player != seat
        or len(player.draw_history) != len(old_player.draw_history) + 1
        or player.draw_history[-1].get("object") != roles.turn_spell
    ):
        return False
    draw_id = next(oid for oid in changes if state.cards[oid].ref == roles.turn_spell)
    draw_fact, = history.events
    if draw_fact.object_incarnation != state.cards[draw_id].logical_object_id:
        return False
    names = tuple(sorted(state.cards[oid].printed_name for oid in changes
                         if state.cards[oid].ref in (roles.turn_spell, roles.return_spell)))
    if len(set(names)) != 2 or old_ledger.cast_history.note_cast(caster=seat, names=names) != ledger.cast_history:
        return False

    next_turn = state.turn_sequence + repeats
    for oid, deltas in changes.items():
        card = state.cards[oid]
        for field, delta in deltas.items():
            setattr(card, field, getattr(card, field) + delta * repeats)
    for oid in stride.activated_marks:
        card = state.cards[oid]
        card.annotations["last_permanent_activation"] = [card.logical_object_id, next_turn - 1]
    draw = dict(player.draw_history[-1])
    for number in range(state.turn_sequence + 1, next_turn + 1):
        player.draw_history.append({**draw, "turn_sequence": number})
        for field in ("cards_drawn_by_turn", "cards_drawn_in_draw_step_by_turn"):
            player.stats[field][str(number)] = 1
    cast_history = ledger.cast_history
    for _ in range(repeats):
        cast_history = cast_history.note_cast(caster=seat, names=names)
    state.spell_resolution_name_ledger = replace(ledger, cast_history=cast_history)
    player.turns_begun += repeats
    player.last_upkeep_timestamp += stride.timestamps * repeats
    state.timestamp_sequence += stride.timestamps * repeats
    state.opportunity_sequence += stride.opportunities * repeats - 1
    state.turn_sequence = next_turn
    state.current_turn = replace(turn, turn_id=f"X{state.ref_counters['X'] + repeats}", created_sequence=next_turn - 1)
    state.turn_history = replace(
        history, turn_sequence=next_turn, previous_turn_sequence=next_turn - 1,
        events=[replace(draw_fact, object_incarnation=state.cards[draw_id].logical_object_id)],
    )
    return stride.interval.reopen(
        engine, seat, repeats, holds, summary=f"Completed {repeats} approved extra turns.",
        details={"turns": repeats, "player": seat}, changed_players=[seat],
        changed_objects=list(changes), private_draw=(draw_id,) * repeats, summary_code="turn.extra.shortcut",
    )
