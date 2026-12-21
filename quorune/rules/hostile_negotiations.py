"""Hostile Negotiations: exile top 3+3 into face-down piles, reveal one, opponent picks, lose life."""

from __future__ import annotations

from typing import Any

from ..rules.influence import opponents_for
from .exile_piles import (
    ExilePileError,
    ExilePileKey,
    ExilePileRngState,
    ExileProvenanceKind,
    partition_exile_piles,
    tag_exile_pile_batch,
)


CAPABILITY = "library.exile_two_face_down_piles_opponent_choice"
OPERATION = "hostile_negotiations_piles"
MECHANIC = "exile-two-face-down-piles-opponent-choice"
HANDLER_ID = "choice.library.hostile-negotiations-piles.v1"
DEPENDENCIES = (
    CAPABILITY,
    "permanent.exile.effect",
    "life.change.effect",
    "zone.change.destination_replacement",
    "zone.graveyard.ordered_simultaneous_arrival",
)


def effect_spec(*, pile_size: int = 3, life_loss: int = 3) -> dict[str, object]:
    return {
        "op": OPERATION,
        "schema_version": 1,
        "player": "$controller",
        "controller": "$controller",
        "pile_size": pile_size,
        "life_loss": life_loss,
        "stage": "start",
    }


def is_closed_opponent_exile_piles_program(program) -> bool:
    if (len(program.effects) != 1 or program.effects[0].get("op") != OPERATION
            or (program.event, program.active_zone) != ("resolve", "stack")
            or not program.ability_id.startswith("spell:") or program.handlers
            or program.target_schema is not None or program.event_condition is not None
            or program.cost_schema is not None or MECHANIC not in program.coverage
            or not set(DEPENDENCIES).issubset(program.capability_dependencies)):
        return False
    effect = program.effects[0]
    if type(effect.get("schema_version")) is not int:
        return False
    loss = effect.get("life_loss")
    return (type(effect.get("pile_size")) is int and type(loss) is int and loss > 0
            and effect == effect_spec(life_loss=loss))


def opponents_list(query, controller: str) -> tuple[str, ...]:
    team_groups = getattr(query, "team_groups", None)
    if team_groups:
        return opponents_for(query.active_seats, controller, tuple(tuple(g) for g in team_groups))
    return tuple(seat for seat in query.active_seats if seat != controller)


def hostile_negotiations_rng_state(
    *,
    controller: str,
    source_object_id: str,
    instruction_id: str | None = None,
    rng_state: ExilePileRngState | None = None,
    seed: Any = None,
) -> ExilePileRngState:
    """Return an explicit replayable RNG state for random selection within HN exile piles."""
    if rng_state is not None and seed is not None:
        raise ExilePileError("Provide exactly one of rng_state or seed")
    if rng_state is not None:
        if not isinstance(rng_state, ExilePileRngState):
            raise ExilePileError("rng_state must be an ExilePileRngState")
        return rng_state
    if seed is None:
        raise ExilePileError("Provide exactly one of rng_state or seed")
    instruction_key = f"{OPERATION}:{source_object_id}:{instruction_id or 'default'}"
    return ExilePileRngState.from_seed(seed, instruction_key=instruction_key, seat=controller)


def resolve_hostile_negotiations_exile(
    host,
    *,
    controller: str,
    pile_size: int,
    source_object_id: str | None = None,
    source_logical_object_id: str | None = None,
    instruction_id: str | None = None,
    rng_state: ExilePileRngState | None = None,
    seed: Any = None,
):
    """Exile top pile_size cards into pile_1 and next pile_size into pile_2 face-down (private to controller)."""
    resolved_source_id = f"{OPERATION}:{controller}" if source_object_id is None else source_object_id
    resolved_source_logical_id = (
        resolved_source_id if source_logical_object_id is None else source_logical_object_id
    )
    if rng_state is not None or seed is not None:
        hostile_negotiations_rng_state(
            controller=controller,
            source_object_id=resolved_source_id,
            instruction_id=instruction_id,
            rng_state=rng_state,
            seed=seed,
        )

    library = host.state.players[controller].zones["library"]
    pile_1_ids = list(reversed(library[-pile_size:])) if pile_size > 0 and library else []
    remaining_len = len(library) - len(pile_1_ids)
    pile_2_ids = (
        list(reversed(library[max(0, remaining_len - pile_size):remaining_len]))
        if pile_size > 0 and remaining_len > 0
        else []
    )
    all_ids = pile_1_ids + pile_2_ids
    if not all_ids:
        return (), ()
    from ..zone_transitions import ZoneTransitionOwner

    ZoneTransitionOwner(host).move_cards_simultaneously(
        [(oid, "exile") for oid in all_ids],
        reason="Hostile Negotiations",
    )
    pile_1_cards = [
        c for oid in pile_1_ids
        if (c := host.state.cards.get(oid)) is not None and c.zone == "exile"
    ]
    pile_2_cards = [
        c for oid in pile_2_ids
        if (c := host.state.cards.get(oid)) is not None and c.zone == "exile"
    ]
    all_cards = (*pile_1_cards, *pile_2_cards)
    if not all_cards:
        return (), ()

    for card in all_cards:
        card.face_down = True
        card.known_to = [controller]
        card.revealed_to = [controller]

    resolved_instruction_id = (
        f"ts:{min(c.zone_timestamp for c in all_cards)}"
        if instruction_id is None and source_object_id is None
        else instruction_id
    )
    pile_1_key = ExilePileKey(
        source_object_id=resolved_source_id,
        source_logical_object_id=resolved_source_logical_id,
        pile_id="pile_1",
        provenance_kind=ExileProvenanceKind.FACE_DOWN_PILE,
        owner=controller,
        instruction_id=resolved_instruction_id,
    )
    pile_2_key = ExilePileKey(
        source_object_id=resolved_source_id,
        source_logical_object_id=resolved_source_logical_id,
        pile_id="pile_2",
        provenance_kind=ExileProvenanceKind.FACE_DOWN_PILE,
        owner=controller,
        instruction_id=resolved_instruction_id,
    )
    tag_exile_pile_batch(pile_1_cards, pile=pile_1_key, assign_positions=True)
    tag_exile_pile_batch(pile_2_cards, pile=pile_2_key, assign_positions=True)

    partitions = partition_exile_piles(
        host.state,
        owner=controller,
        source_object_id=resolved_source_id,
        provenance_kind=ExileProvenanceKind.FACE_DOWN_PILE,
    )
    pile_1_part = partitions.get(pile_1_key)
    pile_2_part = partitions.get(pile_2_key)
    pile_1_refs = tuple(ident.ref for ident in pile_1_part.face_down) if pile_1_part is not None else ()
    pile_2_refs = tuple(ident.ref for ident in pile_2_part.face_down) if pile_2_part is not None else ()
    return pile_1_refs, pile_2_refs
