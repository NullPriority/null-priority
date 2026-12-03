from __future__ import annotations

"""Privacy-preserving event journals for committed zone transitions."""

from .discard_effect_origin import DISCARD_EVENT_JOURNAL_VERSION, DiscardEffectOrigin
from .errors import GameRuleError
from .model import CardInstance, StackItem
from .paid_discard_model import record_paid_discard_replacement_reveal
from .replacement.operations import SetField
from .self_graveyard_exile_model import SELF_GRAVEYARD_SHUFFLE_RESULT, RevealForOwnerLibraryShuffle
from .zone_object_state import validate_library_face_down_exile_move
from .zone_transition_model import (
    HIDDEN_ZONES,
    JOURNAL_REASON_FIELD,
    LIBRARY_ZONE,
    ZoneDepartureSnapshot,
    ZoneMovePlan,
    ZoneTransitionHost,
)
from .zone_trigger_events import ZoneTransitionKind


def validate_hidden_search_result_journal(card, destination, *, reveal_to, controller, putting_player, hidden_search_result_viewer):
    if hidden_search_result_viewer is not None and (
        card.zone != "library" or destination != "battlefield" or reveal_to is not None
        or hidden_search_result_viewer != card.owner
        or controller != card.owner or putting_player != card.owner
    ):
        raise GameRuleError("Hidden search journals require a selected card in the searcher's own library")


def validate_move_journal_visibility(
    host, journal, card, *, destination, controller, putting_player, is_batch, prepared_replacement, reveal_to,
    hidden_search_result_viewer, private_library_exile_viewer, private_replacement_journal,
    unviewed_library_exile, private_library_cast_source,
):
    validate_library_face_down_exile_move(
        card, destination=destination, reveal_to=reveal_to, unviewed_library_exile=unviewed_library_exile,
        private_library_exile_viewer=private_library_exile_viewer, private_library_cast_source=private_library_cast_source,
        active_seats=host.active_seats, stack=host.state.stack, private_replacement_journal=private_replacement_journal,
    )
    validate_hidden_search_result_journal(
        card, destination, reveal_to=reveal_to, controller=controller, putting_player=putting_player,
        hidden_search_result_viewer=hidden_search_result_viewer,
    )
    if journal is None:
        return hidden_search_result_viewer
    from .rules.targeted_library_exile import TargetedLibraryCreatureEntryJournal

    if (
        not isinstance(journal, TargetedLibraryCreatureEntryJournal)
        or not is_batch or prepared_replacement is None or reveal_to is not None
        or hidden_search_result_viewer is not None or private_library_exile_viewer is not None
        or private_replacement_journal or unviewed_library_exile or private_library_cast_source is not None
    ):
        raise GameRuleError("Targeted creature entry journal cannot share other private routing")
    return journal.viewer_for_move(host, card, destination=destination, controller=controller)


def validate_targeted_library_entry_batch(
    host, journal, changes, controllers, putting_players, *, private_top_exile, discard_effect_origin,
):
    if journal is None:
        return
    from .rules.targeted_library_exile import TargetedLibraryCreatureEntryJournal

    if (
        not isinstance(journal, TargetedLibraryCreatureEntryJournal)
        or private_top_exile is not None or discard_effect_origin is not None
    ):
        raise GameRuleError("Targeted creature entry journal requires its own private route")
    journal.validate_batch(changes, controllers, putting_players)
    selected = host.state.cards.get(journal.identity.object_id)
    if selected is None:
        raise GameRuleError("Targeted creature entry journal has no live selected object")
    journal.viewer_for_move(host, selected, destination="battlefield", controller=journal.actor)


def prepare_self_graveyard_reveals(host, prepared):
    """Check every selected replacement and original object before any reveal."""
    obligations = []
    for plan in prepared:
        raw = plan.event.payload.get(SELF_GRAVEYARD_SHUFFLE_RESULT)
        if raw is None:
            continue
        try:
            obligation = RevealForOwnerLibraryShuffle.from_dict(raw)
        except ValueError as exc:
            raise GameRuleError(str(exc)) from exc
        card = host.state.cards.get(obligation.object_id)
        applied = [effect for effect in plan.effects if effect.effect_id in plan.event.applied_effects
                   and effect.operations == (SetField("destination", "library"), obligation)]
        if (len(applied) != 1 or plan.object_id != obligation.object_id or card is None
                or card.logical_object_id != obligation.logical_object_id or card.zone != plan.origin
                or card.ref != obligation.object_ref or card.owner != obligation.owner
                or card.is_commander is not obligation.is_commander or obligation.owner not in host.active_seats):
            raise GameRuleError("Self-shuffle replacement lost its original moving object or owner")
        obligations.append(obligation)
    return tuple(obligations)


def _self_shuffle_members(host, obligation, physical_components):
    if physical_components is not None and obligation.object_id in physical_components:
        return physical_components[obligation.object_id]
    return (host.state.cards[obligation.object_id],)


def journal_self_graveyard_reveals(host, obligations, *, physical_components=None):
    """Publish the explicitly revealed physical cards after replacement choices commit."""
    for obligation in obligations:
        for card in _self_shuffle_members(host, obligation, physical_components):
            if card.is_card_object:
                record_paid_discard_replacement_reveal(card.logical_object_id)
                host._log(card.owner, "card.reveal", "A card was revealed for its owner-library replacement.",
                          {"player": card.owner, "object": card.ref, "card": card.printed_name},
                          changed_objects=[card.object_id], changed_players=[card.owner])


def committed_discard_was_revealed(reveals, *, object_id, departure, transition_kind):
    """Match only the actual pre-move reveal already committed for this hand object."""
    return transition_kind is ZoneTransitionKind.DISCARD and any(
        row.object_id == object_id and row.logical_object_id == departure.logical_object_id
        for row in reveals
    )


def prepare_zone_side_effects(host, prepared):
    from .counter_removal import commit_entry_counter_transfer

    reveals = prepare_self_graveyard_reveals(host, prepared)
    commit_entry_counter_transfer(host, prepared)
    journal_self_graveyard_reveals(host, reveals)
    return reveals


def finish_self_graveyard_shuffles(owner, obligations, *, physical_components=None):
    if not obligations:
        return
    shuffles = []
    for obligation in obligations:
        members = _self_shuffle_members(owner.host, obligation, physical_components)
        players = {obligation.owner}
        for card in members:
            if card.is_card_object:
                players.add(card.owner)
                if card.zone == LIBRARY_ZONE:
                    # CR 701.20d gives a revealed library object a fresh incarnation on reorder.
                    owner.reset_zone_change(card, LIBRARY_ZONE, revealed_library_reorder=True)
        shuffles.extend(sorted(players))
    order = {seat: index for index, seat in enumerate(owner.host.apnap_order())}
    for player in sorted(shuffles, key=order.__getitem__):
        library = owner.state.players[player].zones[LIBRARY_ZONE]
        copies = tuple(object_id for object_id in library if not owner.state.cards[object_id].is_card_object)
        owner.shuffle_library(player, reason="self graveyard replacement", excluded_object_ids=copies)


def journal_prevented_token_move(
    host: ZoneTransitionHost, card: CardInstance, origin: str, destination: str, *, log: bool,
) -> None:
    _journal_prevented_zone_move(
        host, card, origin, destination, rule="111.8",
        cause="a token that left the battlefield cannot move again", log=log,
    )


def journal_prevented_nonpermanent_move(
    host: ZoneTransitionHost, card: CardInstance, origin: str, destination: str, *, log: bool,
) -> None:
    _journal_prevented_zone_move(
        host, card, origin, destination, rule="400.4a",
        cause="an instant or sorcery card cannot enter the battlefield", log=log,
    )


def _journal_prevented_zone_move(
    host: ZoneTransitionHost,
    card: CardInstance,
    origin: str,
    destination: str,
    *,
    rule: str,
    cause: str,
    log: bool,
) -> None:
    if not log:
        return
    host._log(
        None,
        "zone.move.prevented",
        f"{card.ref} remained in {origin}; {cause}.",
        {
            "object": card.ref,
            "from": origin,
            "requested_destination": destination,
            "rule": rule,
        },
        importance=2,
        changed_objects=[card.object_id],
        changed_players=[card.owner],
    )


def _journal_card(card: CardInstance) -> dict[str, str]:
    return {"ref": card.ref, "name": card.printed_name, "oracle_id": card.oracle_id}


def journal_public_stack_source(host: ZoneTransitionHost, item: StackItem) -> dict | None:
    """Retain only the source identity disclosed by this exact public stack item."""
    if item.visibility and "spectator" not in item.visibility and not set(host.state.players).issubset(item.visibility):
        return None
    try:
        record = DiscardEffectOrigin.from_resolving_stack(item).to_dict()
    except ValueError:
        return None
    spell = item.kind in {"spell", "spell_copy"}
    card = host.state.cards.get(item.card_object_id if spell else item.source_object_id)
    if card is not None and not card.face_down:
        if spell:
            return {**record, "name": item.label, "card": {**_journal_card(card), "name": item.label}}
        if item.label.startswith(card.printed_name + " — ") or item.label == card.printed_name:
            return {**record, "name": card.printed_name, "card": _journal_card(card)}
    return record


def _discard_details(
    host: ZoneTransitionHost, plan: ZoneMovePlan, origin: DiscardEffectOrigin | None,
) -> dict:
    if plan.prepared_replacement.transition_kind is not ZoneTransitionKind.DISCARD:
        return {}
    details = {"player": plan.card.owner}
    if origin is not None:
        item = next((entry for entry in host.state.stack if entry.ref == origin.stack_ref), None)
        if item is not None and (item.controller, item.kind) == (origin.controller, origin.kind):
            if (source := journal_public_stack_source(host, item)) is not None:
                details["source"] = source
    return details


def _named_discard(details: dict, card: CardInstance, **extra) -> dict:
    return {"discard": {**details, "card": _journal_card(card), **extra}} if details else {}


def journal_committed_move(
    owner, plan, departure, life_plans, reveals, *, reveal_to, reason, log, unviewed_library_exile,
    discard_effect_origin, discard_reveals,
):
    from .semantic_runtime.zone_life_followup import commit_zone_life_batches
    from .rules.cipher import reconcile_cipher_links

    host = owner.host
    zone_life_records = commit_zone_life_batches(host, life_plans)
    finish_self_graveyard_shuffles(owner, reveals)
    reconcile_cipher_links(host)
    journal_zone_move(
        host, plan, departure, reveal_to=reveal_to, reason=reason, log=log,
        unviewed_library_exile=unviewed_library_exile, discard_effect_origin=discard_effect_origin,
        discard_was_revealed=committed_discard_was_revealed(
            discard_reveals, object_id=plan.card.object_id, departure=departure,
            transition_kind=plan.prepared_replacement.transition_kind,
        ),
    )
    return zone_life_records


def journal_zone_move(
    host: ZoneTransitionHost,
    plan: ZoneMovePlan,
    departure: ZoneDepartureSnapshot,
    *,
    reveal_to: tuple[str, ...],
    reason: str,
    log: bool,
    unviewed_library_exile: bool = False,
    discard_effect_origin: DiscardEffectOrigin | None = None,
    discard_was_revealed: bool = False,
) -> None:
    card = plan.card
    if plan.reveal_face_down_departure:
        host._log(
            card.owner, "card.reveal", f"{card.owner} revealed {card.printed_name} as it returned to hand.",
            {"player": card.owner, "object": card.ref, "card": card.printed_name,
             JOURNAL_REASON_FIELD: "face_down_battlefield_departure"},
            changed_objects=[card.object_id], changed_players=[card.owner],
        )
    journal_discard = (
        getattr(host.state, "discard_event_journal_version", None) == DISCARD_EVENT_JOURNAL_VERSION
        and plan.prepared_replacement.transition_kind is ZoneTransitionKind.DISCARD
    )
    if not log and not journal_discard:
        return
    from .private_opponent_library_cast_model import (
        has_private_opponent_library_cast_designation, private_opponent_library_exile_viewer,
    )

    private_cast_exile = card.face_down and has_private_opponent_library_cast_designation(card)
    private_cast_viewer = private_opponent_library_exile_viewer(host.state, card) if private_cast_exile else None
    identity_became_hidden = (
        card.zone in HIDDEN_ZONES and not plan.origin_identity_public
    )
    identity_remains_face_down = bool(
        card.face_down
        and card.zone in {"battlefield", "exile", "stack", "command"}
        and (unviewed_library_exile or not plan.origin_identity_public)
    )
    discard = _discard_details(host, plan, discard_effect_origin) if journal_discard else {}
    code = "zone.move" if log else "card.discard"
    actor = None if log else card.owner
    if private_cast_exile or identity_became_hidden or identity_remains_face_down:
        public_discard = {"discard": discard} if discard else {}
        if discard_was_revealed:
            public_discard = _named_discard(discard, card)
        public_move = host._log(
            actor,
            code,
            f"{card.owner} moved a card: {departure.origin} → {card.zone}.",
            {
                "from": departure.origin,
                "to": card.zone,
                JOURNAL_REASON_FIELD: reason,
                **public_discard,
            },
            changed_objects=[card.object_id],
            changed_players=[card.owner, card.controller],
        )
        host._log(
            actor,
            code + ".private",
            f"{card.ref} {card.printed_name}: {departure.origin} → {card.zone}.",
            {
                "object": card.ref,
                "from": departure.origin,
                "to": card.zone,
                JOURNAL_REASON_FIELD: reason,
                "tapped": card.tapped,
                **_named_discard({} if discard_was_revealed else discard, card, public_move=public_move.event_id),
            },
            visibility=(
                ["analyst", *([private_cast_viewer] if private_cast_viewer is not None else [])]
                if private_cast_exile or unviewed_library_exile else sorted({
                    card.owner,
                    card.controller,
                    "analyst",
                    *card.known_to,
                    *reveal_to,
                })
            ),
            changed_objects=[card.object_id],
            changed_players=[card.owner, card.controller],
        )
        return
    host._log(
        actor,
        code,
        f"{card.ref} {card.printed_name}: {departure.origin} → {card.zone}.",
        {
            "object": card.ref,
            "from": departure.origin,
            "to": card.zone,
            JOURNAL_REASON_FIELD: reason,
            "tapped": card.tapped,
            **_named_discard(discard, card),
        },
        changed_objects=[card.object_id],
        changed_players=[card.owner, card.controller],
    )


__all__ = ["journal_zone_move"]
