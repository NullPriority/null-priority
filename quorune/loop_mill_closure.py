"""Check that a consented mill interval cannot introduce new observers."""

from typing import TYPE_CHECKING

from .entry_copy import copiable_oracle_id
from .loop_mill_outcome import MillCycleOutcome, mill_choice_boundary
from .loop_rule_closure import fixed_loop_activation
from .permissions import current_turn_controller
from .rules.opposing_owner_entry_life import (
    opposing_graveyard_quest_event_condition, optional_opposing_graveyard_life,
)

if TYPE_CHECKING:
    from .engine import CommanderEngine
    from .model import GameState


_MILL_BY_LOSS = {
    "op": "mill", "player": "$context.player", "count": {
        "kind": "scalar_effect_amount", "schema_version": 1, "origin": "committed_event_amount",
        "characteristic": None, "history_fact": None, "coefficient": 1, "binding_id": None,
    },
}


def closed_mill_prefix(
    host: "CommanderEngine", before: "GameState", seat: str, outcome: MillCycleOutcome, limit: int,
) -> int:
    """Bound the consented prefix before the first unproved library arrival."""
    state = host.state
    if (limit < 3 or (outcome.count, outcome.loss, outcome.gain) != (2, 2, 2)
            or state.active_player != seat or (state.priority_player != seat and not mill_choice_boundary(state, seat))
            or state.pending_trigger_batches
            or state.delayed_triggers or state.continuous_effects or state.annotations or state.soulbond_pairs
            or host.semantics.runtime_handler_compatibility_enabled
            or any(current_turn_controller(state, actor) for actor in state.active_seats())):
        return 0
    limit = min(limit, 1 + outcome.safe_repeats(state))
    found = set()
    for card in state.cards.values():
        if card.zone == "outside":
            continue
        if (card.face_down or card.phased_out or card.active_face is not None or card.is_token
                or card.attachments or card.attached_to
                or any(
                    key != "last_permanent_activation" or value != [card.logical_object_id, state.turn_sequence]
                    for key, value in card.annotations.items()
                )
                or card.permanent_composition is not None
                or card.shared_type_doors is not None or card.temporary_keywords or card.marked_damage or card.deathtouch_damage
                or (card.counters and card.ref != outcome.drain[0])):
            return 0
        zones = {card.zone, "all"}
        for program in host.semantics.programs_for_oracle(copiable_oracle_id(card)):
            if program.active_zone not in zones or program.event in {"resolve", "step.begin"}:
                continue
            if not program.effects and not program.handlers and program.event in {"continuous", "intrinsic_ability"}:
                continue
            if (card.zone == "command" and fixed_loop_activation(program)
                    and host.semantic_program_is_current_trusted(program)):
                continue
            if (program.handlers or program.target_schema or program.cost_schema or program.trigger_limit is not None
                    or not host.semantic_program_is_current_trusted(program)):
                return 0
            identity = card.ref, program.key
            if (identity == outcome.drain and program.event == "card.enter_graveyard"
                    and card.zone == "battlefield" and card.controller == seat and card.counters.get("quest", 0) >= 3
                    and program.event_condition == opposing_graveyard_quest_event_condition()
                    and program.effects == [optional_opposing_graveyard_life()]):
                found.add(identity)
            elif (identity == outcome.mill and program.event == "life.lost" and card.zone == "battlefield"
                  and card.controller == seat and program.effects == [_MILL_BY_LOSS]
                  and program.event_condition == {"field": "player", "op": "ne", "value": "$source.controller"}):
                found.add(identity)
            else:
                return 0
    if found != {outcome.drain, outcome.mill}:
        return 0

    # Check the original top-first order, including the two native witnesses.
    original = before.players[outcome.target].zones["library"]
    interval = reversed(original[-2 * limit:])
    safe = 0
    for oid in interval:
        card = state.cards[oid]
        if (not card.is_card_object or card.is_commander or card.owner != outcome.target
                or card.controller != outcome.target or host.card_record(card) is None):
            break
        if any(program.active_zone == "graveyard" and program.event not in {"resolve", "step.begin"}
               and (program.effects or program.handlers or program.event not in {"continuous", "intrinsic_ability"})
               for program in host.semantics.programs_for_oracle(copiable_oracle_id(card))):
            break
        safe += 1
    return safe // 2
