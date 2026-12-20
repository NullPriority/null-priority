from __future__ import annotations

"""CR 406.4 / CR 406.5 exile pile orchestration extracted from CommanderEngine."""

from typing import TYPE_CHECKING, Any, Mapping, Sequence

from .exile_piles import (
    ExilePileError,
    ExilePileKey,
    ExilePileRngState,
    ExileProvenanceKind,
    build_pile_choice_request,
    cancel_post_payment_reveal,
    card_exile_pile_memberships,
    commit_post_payment_reveal,
    mark_pending_post_payment_reveal,
    pending_post_payment_reveal,
    select_random_from_exile_pile as _select_random,
    tag_exile_pile_batch,
    validate_pile_choice,
    verify_random_pile_receipt as _verify_receipt,
)

if TYPE_CHECKING:
    from ..model import CardInstance
    from ..permissions import DecisionGroup


def validate_exile_reveal_bundle(
    engine: Any,
    *,
    payment_token: str | None,
    action_id: str | None,
    viewers: Sequence[str] | None,
) -> tuple[str, str, tuple[str, ...]] | None:
    provided = (payment_token is not None, action_id is not None, viewers is not None)
    if not any(provided):
        return None
    if not all(provided):
        raise ExilePileError(
            "Deferred post-payment reveal requires payment_token, action_id, and viewers together"
        )
    if type(payment_token) is not str or not payment_token or payment_token != payment_token.strip():
        raise ExilePileError("payment_token must be a non-empty string without outer whitespace")
    if type(action_id) is not str or not action_id or action_id != action_id.strip():
        raise ExilePileError("action_id must be a non-empty string without outer whitespace")
    if not isinstance(viewers, (list, tuple)) or not viewers:
        raise ExilePileError("viewers must be a non-empty sequence of active seats")
    seat_tuple = tuple(viewers)
    if len(set(seat_tuple)) != len(seat_tuple):
        raise ExilePileError("viewers must contain unique seats")
    for seat in seat_tuple:
        if type(seat) is not str or seat not in engine.active_seats:
            raise ExilePileError(f"Reveal viewer {seat!r} must be an active player in the game")
    return payment_token, action_id, seat_tuple


def exile_pile_rng_state(engine: Any, *, stream_key: str = "default") -> Any:
    """Read the persisted CR 406.4 exile-pile RNG state for ``stream_key``."""
    if type(stream_key) is not str or not stream_key or stream_key != stream_key.strip():
        raise ExilePileError("stream_key must be a non-empty string without outer whitespace")
    for annotation in reversed(engine.state.annotations):
        if annotation.get("kind") == "exile.pile_rng" and annotation.get("stream") == stream_key:
            return ExilePileRngState.from_dict(annotation["rng_state"])
    return None


def persist_exile_pile_rng_state(engine: Any, *, stream_key: str, rng_state: Any) -> None:
    engine.state.annotations = [
        entry
        for entry in engine.state.annotations
        if not (entry.get("kind") == "exile.pile_rng" and entry.get("stream") == stream_key)
    ]
    engine.state.annotations.append(
        {
            "kind": "exile.pile_rng",
            "stream": stream_key,
            "rng_state": rng_state.to_dict(),
        }
    )


def select_random_from_exile_pile(
    engine: Any,
    *,
    pile: Any,
    actor: str,
    count: int = 1,
    face_down_only: bool = True,
    instruction_key: str,
    exclude_object_ids: frozenset[str] = frozenset(),
    rng_stream: str = "default",
) -> tuple[Any, Any]:
    """Deterministically sample from an exile pile with checkpoint-persisted RNG state (CR 406.4)."""
    if type(rng_stream) is not str or not rng_stream or rng_stream != rng_stream.strip():
        raise ExilePileError("rng_stream must be a non-empty string without outer whitespace")
    pre_state = exile_pile_rng_state(engine, stream_key=rng_stream)
    if pre_state is None:
        pre_state = ExilePileRngState.from_seed(
            engine.state.config.seed,
            instruction_key=f"exile_pile_rng:{rng_stream}",
            seat="engine",
        )
    receipt, post_state = _select_random(
        engine.state,
        pile=pile,
        actor=actor,
        count=count,
        face_down_only=face_down_only,
        rng_state=pre_state,
        instruction_key=instruction_key,
        exclude_object_ids=exclude_object_ids,
    )
    persist_exile_pile_rng_state(engine, stream_key=rng_stream, rng_state=post_state)
    engine.state.annotations.append(
        {
            "kind": "exile.pile_random_receipt",
            "stream": rng_stream,
            "pre_rng_state": pre_state.to_dict(),
            "receipt": receipt.to_dict(),
            "face_down_only": face_down_only,
            "exclude_object_ids": sorted(exclude_object_ids),
        }
    )
    engine._log(
        actor,
        "exile.pile_random_selected",
        f"{actor} randomly selected {count} card(s) from exile pile {pile.pile_id}.",
        receipt.public_summary(),
        importance=1,
        changed_players=[pile.owner] if pile.owner in engine.state.players else [],
    )
    return receipt, post_state


def verify_random_pile_receipt(
    engine: Any,
    receipt: Any,
    *,
    pre_rng_state: Any = None,
    seed: Any = None,
    expected_instruction_key: str | None = None,
    face_down_only: bool = True,
    exclude_object_ids: frozenset[str] = frozenset(),
) -> bool:
    """Verify a CR 406.4 random exile pile receipt using explicit or persisted RNG state."""
    resolved_pre = pre_rng_state
    if resolved_pre is None and seed is None:
        digest = getattr(receipt, "pre_rng_state_digest", None)
        if not isinstance(digest, str) or not digest:
            return False
        for annotation in reversed(engine.state.annotations):
            if annotation.get("kind") != "exile.pile_random_receipt":
                continue
            stored_receipt = annotation.get("receipt")
            if not isinstance(stored_receipt, Mapping):
                continue
            if stored_receipt.get("pre_rng_state_digest") != digest:
                continue
            try:
                resolved_pre = ExilePileRngState.from_dict(annotation["pre_rng_state"])
            except (ExilePileError, KeyError, TypeError):
                return False
            break
        if resolved_pre is None:
            return False
    return _verify_receipt(
        engine.state,
        receipt,
        pre_rng_state=resolved_pre,
        seed=seed,
        expected_instruction_key=expected_instruction_key,
        face_down_only=face_down_only,
        exclude_object_ids=exclude_object_ids,
    )


def begin_exile_pile_choice(
    engine: Any,
    *,
    piles: Sequence[Any],
    chooser: str,
    selection_mode: str = "pile",
    count: int = 1,
    require_face_down: bool = True,
    instruction_key: str,
    prompt: str | None = None,
    rng_stream: str = "default",
    reveal_payment_token: str | None = None,
    reveal_action_id: str | None = None,
    reveal_viewers: Sequence[str] | None = None,
) -> DecisionGroup:
    """Issue a privacy-safe CR 406.4 pile-level choice decision."""
    pile_tuple = tuple(piles)
    if not pile_tuple:
        raise ExilePileError("At least one exile pile must be offered for choice")
    if any(not isinstance(pile, ExilePileKey) for pile in pile_tuple):
        raise ExilePileError("piles must contain ExilePileKey instances")
    if len(set(pile_tuple)) != len(pile_tuple):
        raise ExilePileError("Offered exile piles must be unique")
    if type(instruction_key) is not str or not instruction_key:
        raise ExilePileError("instruction_key must be a non-empty string")
    if type(rng_stream) is not str or not rng_stream or rng_stream != rng_stream.strip():
        raise ExilePileError("rng_stream must be a non-empty string without outer whitespace")
    reveal_bundle = validate_exile_reveal_bundle(
        engine,
        payment_token=reveal_payment_token,
        action_id=reveal_action_id,
        viewers=reveal_viewers,
    )
    requests = tuple(
        build_pile_choice_request(
            engine.state,
            pile=pile,
            chooser=chooser,
            selection_mode=selection_mode,
            count=count,
            require_face_down=require_face_down,
            prompt=prompt,
        )
        for pile in pile_tuple
    )
    pile_id_counts: dict[str, int] = {}
    for pile in pile_tuple:
        pile_id_counts[pile.pile_id] = pile_id_counts.get(pile.pile_id, 0) + 1
    option_ids = [
        (
            pile.pile_id
            if pile_id_counts[pile.pile_id] == 1
            else f"{pile.source_object_id}:{pile.provenance_kind.value}:{pile.pile_id}"
        )
        for pile in pile_tuple
    ]
    if len(set(option_ids)) != len(option_ids):
        raise ExilePileError("Offered exile piles could not be assigned unambiguous option IDs")
    public_piles = [
        {"option_id": option_id, **req.public_context()}
        for option_id, req in zip(option_ids, requests)
    ]
    decision_prompt = prompt or (
        f"Choose an exile pile to select {count} card(s) at random from."
        if selection_mode == "random_from_pile"
        else "Choose an exile pile."
    )
    decision = engine.permissions.issue(
        kind="exile.pile_choice",
        role="pilot",
        actors=[chooser],
        allowed_actions=["choose"],
        payload_by_actor={
            chooser: {
                "prompt": decision_prompt,
                "selection_mode": selection_mode,
                "count": count,
                "piles": public_piles,
                "choice_schema": {
                    "kind": "choose",
                    "field": "pile_id",
                    "options": option_ids,
                },
            }
        },
        continuation={
            "exile_pile_choice": {
                "piles": [pile.to_dict() for pile in pile_tuple],
                "option_ids": option_ids,
                "chooser": chooser,
                "selection_mode": selection_mode,
                "count": count,
                "require_face_down": require_face_down,
                "instruction_key": instruction_key,
                "rng_stream": rng_stream,
                "reveal_payment_token": reveal_bundle[0] if reveal_bundle is not None else None,
                "reveal_action_id": reveal_bundle[1] if reveal_bundle is not None else None,
                "reveal_viewers": list(reveal_bundle[2]) if reveal_bundle is not None else None,
            }
        },
    )
    engine._log(
        chooser,
        "exile.pile_choice_requested",
        f"{chooser} must choose an exile pile.",
        {
            "chooser": chooser,
            "selection_mode": selection_mode,
            "count": count,
            "pile_count": len(pile_tuple),
        },
        importance=1,
    )
    return decision


def complete_exile_pile_choice(engine: Any, decision: Any) -> None:
    """Validate and resolve a completed CR 406.4 pile-level choice decision."""
    spec = decision.continuation.get("exile_pile_choice")
    if not isinstance(spec, Mapping):
        raise ExilePileError("Missing exile pile choice continuation metadata")
    chooser = spec.get("chooser")
    raw_piles = spec.get("piles")
    option_ids = spec.get("option_ids")
    if not isinstance(chooser, str) or chooser not in decision.responses:
        raise ExilePileError("Missing exile pile choice response")
    if not isinstance(raw_piles, list) or not isinstance(option_ids, list) or len(raw_piles) != len(option_ids):
        raise ExilePileError("Malformed exile pile choice continuation metadata")
    available_piles = tuple(ExilePileKey.from_dict(item) for item in raw_piles)
    response = decision.responses[chooser]
    chosen_option = response.get("pile_id")
    if type(chosen_option) is not str or not chosen_option:
        raise ExilePileError("Choose a valid exile pile option")
    if chosen_option not in option_ids:
        raise ExilePileError("Chosen exile pile is not in the legal offered piles")
    chosen_pile = available_piles[option_ids.index(chosen_option)]
    selection_mode = str(spec["selection_mode"])
    count = spec["count"]
    require_face_down = bool(spec["require_face_down"])
    instruction_key = str(spec["instruction_key"])
    rng_stream = str(spec.get("rng_stream") or "default")
    reveal_bundle = validate_exile_reveal_bundle(
        engine,
        payment_token=spec.get("reveal_payment_token"),
        action_id=spec.get("reveal_action_id"),
        viewers=spec.get("reveal_viewers"),
    )
    partition = validate_pile_choice(
        engine.state,
        available_piles=available_piles,
        chosen_pile=chosen_pile,
        chooser=chooser,
        require_non_empty=True,
        require_face_down=require_face_down,
    )
    receipt = None
    if selection_mode == "random_from_pile":
        receipt, _ = select_random_from_exile_pile(
            engine,
            pile=chosen_pile,
            actor=chooser,
            count=count,
            face_down_only=require_face_down,
            instruction_key=instruction_key,
            rng_stream=rng_stream,
        )
        selected_ids = [identity.object_id for identity in receipt.selected]
    elif selection_mode == "pile":
        eligible = partition.face_down if require_face_down else partition.all_members
        selected_ids = [identity.object_id for identity in eligible]
    else:
        raise ExilePileError(f"Unsupported pile selection mode: {selection_mode!r}")

    if reveal_bundle is not None:
        payment_token, action_id, viewers = reveal_bundle
        begin_exile_post_payment_reveal(
            engine,
            selected_ids,
            payment_token=payment_token,
            action_id=action_id,
            viewers=viewers,
            pile=chosen_pile,
        )

    summary: dict[str, Any] = {
        "kind": "exile.pile_choice_result",
        "instruction_key": instruction_key,
        "chooser": chooser,
        "option_id": chosen_option,
        "pile_id": chosen_pile.pile_id,
        "source_object_id": chosen_pile.source_object_id,
        "provenance_kind": chosen_pile.provenance_kind.value,
        "selection_mode": selection_mode,
        "count": count,
        "face_down_count": len(partition.face_down),
        "face_up_count": len(partition.face_up),
        "random_receipt_digest": receipt.post_rng_state_digest if receipt is not None else None,
        "pending_reveal_payment_token": reveal_bundle[0] if reveal_bundle is not None else None,
    }
    engine.state.annotations.append(summary)
    engine._log(
        chooser,
        "exile.pile_chosen",
        f"{chooser} chose exile pile {chosen_pile.pile_id}.",
        {k: v for k, v in summary.items() if k != "kind"},
        importance=1,
        changed_players=[chosen_pile.owner] if chosen_pile.owner in engine.state.players else [],
    )


def begin_exile_post_payment_reveal(
    engine: Any,
    card_object_ids: Sequence[str],
    *,
    payment_token: str,
    action_id: str,
    viewers: Sequence[str],
    pile: Any = None,
) -> tuple[Any, ...]:
    """Atomically attach deferred CR 406.4 post-payment reveal markers."""
    bundle = validate_exile_reveal_bundle(
        engine,
        payment_token=payment_token,
        action_id=action_id,
        viewers=viewers,
    )
    assert bundle is not None
    validated_token, validated_action, validated_viewers = bundle
    ids = tuple(card_object_ids)
    if not ids:
        raise ExilePileError("At least one exiled card is required for post-payment reveal")
    if len(set(ids)) != len(ids):
        raise ExilePileError("Post-payment reveal batch cannot repeat the same card")
    cards: list[CardInstance] = []
    for oid in ids:
        card = engine.state.cards.get(oid)
        if card is None or card.zone != "exile" or card.object_kind != "card" or card.is_token or card.is_spell_copy:
            raise ExilePileError("Post-payment reveal requires live physical cards in exile")
        if not card.face_down:
            raise ExilePileError("Post-payment reveal requires currently face-down exiled cards")
        if pending_post_payment_reveal(card) is not None:
            raise ExilePileError("Card already has an active pending post-payment reveal marker")
        if pile is not None and not any(m.pile == pile for m in card_exile_pile_memberships(card)):
            raise ExilePileError("Card does not currently belong to the specified exile pile")
        cards.append(card)
    return tuple(
        mark_pending_post_payment_reveal(
            card,
            payment_token=validated_token,
            action_id=validated_action,
            viewers=validated_viewers,
            pile=pile,
        )
        for card in cards
    )


def commit_exile_post_payment_reveal(
    engine: Any,
    card_object_ids: Sequence[str],
    *,
    payment_token: str,
    payment_completed: bool,
) -> list[bool]:
    """Atomically reveal marked face-down exiled cards strictly after payment completes."""
    if payment_completed is not True:
        raise ExilePileError("Cannot reveal before cost payment is complete")
    ids = tuple(card_object_ids)
    if not ids:
        raise ExilePileError("At least one exiled card is required to commit post-payment reveal")
    if len(set(ids)) != len(ids):
        raise ExilePileError("Post-payment reveal commit batch cannot repeat the same card")
    cards: list[CardInstance] = []
    audience: set[str] = set()
    for oid in ids:
        card = engine.state.cards.get(oid)
        if card is None or card.zone != "exile" or card.object_kind != "card" or card.is_token or card.is_spell_copy:
            raise ExilePileError("Post-payment reveal requires live physical cards in exile")
        marker = pending_post_payment_reveal(card)
        if marker is None:
            raise ExilePileError("Card has no active pending post-payment reveal marker")
        if marker.payment_token != payment_token:
            raise ExilePileError("Payment token does not match the pending reveal marker")
        cards.append(card)
        audience.update(marker.viewers)
    results = [
        commit_post_payment_reveal(
            card,
            payment_token=payment_token,
            payment_completed=True,
        )
        for card in cards
    ]
    engine._log(
        None,
        "exile.post_payment_revealed",
        f"Revealed {sum(1 for item in results if item)} exiled card(s) after payment completed.",
        {
            "payment_token": payment_token,
            "revealed_count": sum(1 for item in results if item),
            "viewers": sorted(audience),
        },
        visibility=sorted(audience | {"analyst"}),
        importance=1,
        changed_players=sorted({card.owner for card in cards}),
    )
    return results


def cancel_exile_post_payment_reveal(
    engine: Any,
    card_object_ids: Sequence[str],
    *,
    payment_token: str,
) -> list[bool]:
    """Atomically cancel deferred post-payment reveal markers without revealing cards."""
    ids = tuple(card_object_ids)
    if not ids:
        raise ExilePileError("At least one exiled card is required to cancel post-payment reveal")
    if len(set(ids)) != len(ids):
        raise ExilePileError("Post-payment reveal cancel batch cannot repeat the same card")
    cards: list[CardInstance] = []
    for oid in ids:
        card = engine.state.cards.get(oid)
        if card is None:
            raise ExilePileError("Post-payment reveal cancel requires existing cards")
        marker = pending_post_payment_reveal(card)
        if marker is not None and marker.payment_token != payment_token:
            raise ExilePileError("Payment token does not match the pending reveal marker")
        cards.append(card)
    results = [
        cancel_post_payment_reveal(card, payment_token=payment_token)
        for card in cards
    ]
    if any(results):
        engine._log(
            None,
            "exile.post_payment_reveal_cancelled",
            f"Cancelled {sum(1 for item in results if item)} pending exile reveal(s).",
            {
                "payment_token": payment_token,
                "cancelled_count": sum(1 for item in results if item),
            },
            importance=1,
        )
    return results


def tag_exile_provenance(
    engine: Any,
    card_object_ids: Sequence[str],
    *,
    source_object_id: str,
    pile_id: str,
    provenance_kind: Any,
    source_logical_object_id: str | None = None,
    owner: str | None = None,
    instruction_id: str | None = None,
    assign_positions: bool = True,
) -> tuple[Any, tuple[Any, ...]]:
    """Tag live exiled cards with CR 406.5 provenance (RETURN_INSTRUCTION, OWN_ABILITY, etc.)."""
    if not isinstance(provenance_kind, ExileProvenanceKind):
        raise ExilePileError("provenance_kind must be an ExileProvenanceKind")
    if source_logical_object_id is None:
        source_card = engine.state.cards.get(source_object_id)
        if source_card is None:
            raise ExilePileError("source_logical_object_id is required when source card is absent")
        source_logical_object_id = source_card.logical_object_id
    pile_key = ExilePileKey(
        source_object_id=source_object_id,
        source_logical_object_id=source_logical_object_id,
        pile_id=pile_id,
        provenance_kind=provenance_kind,
        owner=owner,
        instruction_id=instruction_id,
    )
    cards: list[CardInstance] = []
    for oid in card_object_ids:
        card = engine.state.cards.get(oid)
        if card is None:
            raise ExilePileError(f"Unknown card object_id {oid!r} for exile provenance tag")
        cards.append(card)
    memberships = tag_exile_pile_batch(cards, pile=pile_key, assign_positions=assign_positions)
    return pile_key, memberships


def exile_cards_with_provenance(
    engine: Any,
    card_object_ids: Sequence[str],
    *,
    source_object_id: str,
    pile_id: str,
    provenance_kind: Any,
    source_logical_object_id: str | None = None,
    owner: str | None = None,
    instruction_id: str | None = None,
    face_down: bool = False,
    viewers: Sequence[str] = (),
    reason: str = "",
    log: bool = True,
    assign_positions: bool = True,
) -> tuple[Any, tuple[Any, ...]]:
    """Move cards to exile and atomically attach a CR 406.5 provenance pile tag."""
    ids = tuple(card_object_ids)
    if not ids:
        raise ExilePileError("At least one card is required for exile_cards_with_provenance")
    if len(set(ids)) != len(ids):
        raise ExilePileError("Cannot exile the same card twice in one provenance batch")
    if not isinstance(provenance_kind, ExileProvenanceKind):
        raise ExilePileError("provenance_kind must be an ExileProvenanceKind")
    viewer_tuple = tuple(viewers)
    if face_down:
        if len(set(viewer_tuple)) != len(viewer_tuple):
            raise ExilePileError("face_down viewers must contain unique seats")
        for seat in viewer_tuple:
            if type(seat) is not str or seat not in engine.active_seats:
                raise ExilePileError(f"Face-down exile viewer {seat!r} must be an active player")
    for oid in ids:
        if oid not in engine.state.cards:
            raise ExilePileError(f"Unknown card object_id {oid!r}")
    if source_logical_object_id is None:
        source_card = engine.state.cards.get(source_object_id)
        if source_card is None:
            raise ExilePileError("source_logical_object_id is required when source card is absent")
        source_logical_object_id = source_card.logical_object_id
    pile_key = ExilePileKey(
        source_object_id=source_object_id,
        source_logical_object_id=source_logical_object_id,
        pile_id=pile_id,
        provenance_kind=provenance_kind,
        owner=owner,
        instruction_id=instruction_id,
    )
    exiled_cards: list[CardInstance] = []
    for oid in ids:
        moved = engine.move_card(oid, "exile", reason=reason, log=log)
        if moved.zone == "exile":
            if face_down:
                moved.face_down = True
                moved.known_to = list(viewer_tuple)
                moved.revealed_to = []
            exiled_cards.append(moved)
    memberships = tag_exile_pile_batch(
        exiled_cards,
        pile=pile_key,
        assign_positions=assign_positions,
    )
    return pile_key, memberships


def parse_exile_effect_metadata(
    engine: Any,
    effect: Mapping[str, Any],
) -> tuple[Mapping[str, Any], ExilePileKey | None, dict[str, int] | None]:
    raw_exile_pile = effect.get("exile_pile") if isinstance(effect, Mapping) else None
    if raw_exile_pile is None:
        return effect, None, None
    if str(effect.get("op") or "").casefold() != "exile":
        raise ExilePileError("exile_pile metadata is only valid for op='exile'")
    if not isinstance(raw_exile_pile, Mapping):
        raise ExilePileError("exile_pile metadata must be a mapping")
    exile_pile_key = ExilePileKey.from_dict(raw_exile_pile)
    stripped = {k: v for k, v in effect.items() if k != "exile_pile"}
    exile_before = {
        oid: card.zone_timestamp
        for oid, card in engine.state.cards.items()
        if card.zone == "exile"
    }
    return stripped, exile_pile_key, exile_before


def tag_newly_exiled_cards(
    engine: Any,
    exile_pile_key: ExilePileKey | None,
    exile_before: Mapping[str, int] | None,
) -> None:
    if exile_pile_key is None or exile_before is None:
        return
    newly_exiled = sorted(
        (
            card
            for oid, card in engine.state.cards.items()
            if card.zone == "exile"
            and card.object_kind == "card"
            and not card.is_token
            and not card.is_spell_copy
            and exile_before.get(oid) != card.zone_timestamp
        ),
        key=lambda card: (card.zone_timestamp, card.object_id),
    )
    if newly_exiled:
        tag_exile_pile_batch(newly_exiled, pile=exile_pile_key, assign_positions=True)
