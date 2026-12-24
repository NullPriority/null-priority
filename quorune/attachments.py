from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, Mapping, MutableMapping

from .continuous_effect_model import ContinuousObjectIdentity
from .model import CardInstance, PlayerState


PLAYER_ATTACHMENT_PREFIX = "player:"


class AttachmentRelationError(ValueError):
    """An authoritative attachment relation is malformed or cannot commit."""


@dataclass(frozen=True, slots=True)
class AttachmentTransition:
    source_id: str
    previous_target_id: str | None
    target_id: str | None
    changed: bool
    source_timestamp: int


@dataclass(frozen=True, slots=True)
class PendingAttachment:
    target_ref: str
    target_zone: str


@dataclass(frozen=True, slots=True)
class FortifyAbility:
    """One independent CR 702.67 Fortify activated ability instance."""

    ability_id: str
    cost_text: str
    oracle_line: str
    semantic_key: str
    sorcery_only: bool = True
    target_schema: Mapping[str, object] | None = None


def fortify_abilities_from_lines(lines: Iterable[str]) -> tuple[FortifyAbility, ...]:
    """CR 702.67a, 702.67c: each Fortify line is a separate activated ability."""
    from .rules.attachment_actions import FORTIFY_SEMANTIC_KEY, fixed_fortify_ability_spec

    abilities: list[FortifyAbility] = []
    for index, raw_line in enumerate(lines):
        if not isinstance(raw_line, str):
            continue
        spec = fixed_fortify_ability_spec(raw_line)
        if spec is None:
            continue
        abilities.append(
            FortifyAbility(
                ability_id=f"fortify_{index + 1}",
                cost_text=spec.cost_text,
                oracle_line=raw_line.strip(),
                semantic_key=FORTIFY_SEMANTIC_KEY,
                sorcery_only=True,
                target_schema=spec.target_schema,
            )
        )
    return tuple(abilities)


def fortify_attachment_allowed(
    source_types: set[str],
    source_subtypes: set[str],
    target_types: set[str],
    *,
    source_controller: str,
    target_controller: str,
    source_zone: str = "battlefield",
    target_zone: str = "battlefield",
    source_phased_out: bool = False,
    target_phased_out: bool = False,
) -> bool:
    """CR 301.6 and 702.67a legality for Fortify attachment."""
    if source_zone != "battlefield" or target_zone != "battlefield":
        return False
    if source_phased_out or target_phased_out:
        return False
    if source_controller != target_controller:
        return False
    if "artifact" not in source_types or "fortification" not in source_subtypes:
        return False
    if not attachment_source_allowed(source_types, source_subtypes):
        return False
    required = artifact_recipient_types(source_subtypes)
    return bool(required) and required.issubset(target_types)


def commit_fortify_attachment(
    cards: MutableMapping[str, CardInstance],
    source: CardInstance,
    target: CardInstance,
    *,
    source_types: set[str],
    source_subtypes: set[str],
    target_types: set[str],
    actor: str,
    source_timestamp: int,
    players: Mapping[str, PlayerState] | None = None,
) -> AttachmentTransition:
    """Commit one CR 702.67a Fortify attachment atomically or fail closed."""
    if source.controller != actor:
        raise AttachmentRelationError("Only the Fortification's controller may fortify")
    if not fortify_attachment_allowed(
        source_types,
        source_subtypes,
        target_types,
        source_controller=actor,
        target_controller=target.controller,
        source_zone=source.zone,
        target_zone=target.zone,
        source_phased_out=source.phased_out,
        target_phased_out=target.phased_out,
    ):
        raise AttachmentRelationError(
            "Fortify requires a noncreature Fortification and a controlled land"
        )
    return attach_objects(
        cards,
        source,
        target,
        source_timestamp=source_timestamp,
        players=players,
    )


def attachment_source_allowed(types: set[str], subtypes: set[str], *, enchanting: bool = False) -> bool:
    """CR 310.10, 303.4d and 301.6. Apply before any kind-specific exceptions."""
    return "battle" not in types and not (
        "creature" in types and (enchanting or bool({"aura", "fortification"} & subtypes))
    )


def artifact_recipient_types(subtypes, *, equipment_type="creature") -> frozenset[str]:
    """Intersect the recipient restrictions of every applicable artifact subtype."""
    return frozenset(required for subtype, required in (
        ("equipment", equipment_type), ("fortification", "land"),
    ) if subtype in subtypes)


def player_attachment_target_id(seat: str) -> str:
    if type(seat) is not str or not seat or seat.startswith(
        PLAYER_ATTACHMENT_PREFIX
    ):
        raise AttachmentRelationError(
            "Player attachment targets require one nonempty seat"
        )
    return f"{PLAYER_ATTACHMENT_PREFIX}{seat}"


def attached_player_seat(source: CardInstance) -> str | None:
    value = source.attached_to
    if not isinstance(value, str) or not value.startswith(
        PLAYER_ATTACHMENT_PREFIX
    ):
        return None
    seat = value.removeprefix(PLAYER_ATTACHMENT_PREFIX)
    return seat or None


def attachment_player_matches(player: PlayerState | None, seat: str) -> bool:
    """A public seat and its state must agree before reading or writing a relation."""
    return (bool(seat) and not seat.startswith(PLAYER_ATTACHMENT_PREFIX)
            and player is not None and getattr(player, "seat", seat) == seat)


def _sole_host(holders, source, target):
    return all(holder is target or source.object_id not in holder.attachments for holder in holders)


def current_attached_player_seat(source: CardInstance, players: Mapping[str, PlayerState], *,
                                 cards: Mapping[str, CardInstance] | None = None) -> str | None:
    """Read one present reciprocal player attachment without changing it."""
    seat = attached_player_seat(source)
    player = players.get(seat or "")
    if (not seat or not attachment_player_matches(player, seat)
            or source.zone != "battlefield" or source.phased_out or not getattr(player, "in_game", True)
            or player.attachments.count(source.object_id) != 1
            or not _sole_host(players.values(), source, player)
            or (cards is not None and (cards.get(source.object_id) is not source
                                       or source.attached_to in cards
                                       or not _sole_host(cards.values(), source, None)))):
        return None
    return seat


def _reciprocal_object(cards: Mapping[str, CardInstance], source: CardInstance, *,
                       players: Mapping[str, PlayerState] | None = None) -> CardInstance | None:
    """Object and public-reference consumers share identity checks across zones."""
    if cards.get(source.object_id) is not source or source.zone != "battlefield" or source.phased_out:
        return None
    target = cards.get(source.attached_to or "")
    if (source.attached_to and target is not None and target is not source and not target.phased_out
            and target.object_id == source.attached_to and target.attachments.count(source.object_id) == 1
            and _sole_host(cards.values(), source, target)
            and (players is None or _sole_host(players.values(), source, None))):
        return target
    return None


def current_attached_object_ref(cards: Mapping[str, CardInstance], source: CardInstance, *,
                                players: Mapping[str, PlayerState] | None = None) -> str | None:
    target = _reciprocal_object(cards, source, players=players)
    return target.ref if target is not None else None


def attachment_target_ref(
    cards: Mapping[str, CardInstance],
    players: Mapping[str, PlayerState],
    source: CardInstance,
) -> str | None:
    """Return the public ref of one reciprocal object or player relation."""

    ref = current_attached_object_ref(cards, source, players=players)
    return ref if ref is not None else current_attached_player_seat(source, players, cards=cards)


def _previous_target(
    cards: Mapping[str, CardInstance],
    players: Mapping[str, PlayerState] | None,
    source: CardInstance,
) -> tuple[CardInstance | None, PlayerState | None]:
    previous_id = source.attached_to
    if previous_id is None:
        return None, None
    previous = cards.get(previous_id)
    if previous is not None:
        if (previous is source or previous.object_id != previous_id
                or previous.attachments.count(source.object_id) != 1):
            raise AttachmentRelationError(
                "Attachment source and previous target are not reciprocal"
            )
        return previous, None
    seat = attached_player_seat(source)
    player = players.get(seat or "") if players is not None else None
    if not seat or not attachment_player_matches(player, seat) or player.attachments.count(source.object_id) != 1:
        raise AttachmentRelationError(
            "Attachment source names a missing or nonreciprocal previous target"
        )
    return None, player


def _remove_previous(
    source: CardInstance,
    previous: CardInstance | None,
    previous_player: PlayerState | None,
) -> None:
    if previous is not None:
        previous.attachments.remove(source.object_id)
    if previous_player is not None:
        previous_player.attachments.remove(source.object_id)


def take_pending_attachment(source: CardInstance) -> PendingAttachment | None:
    """Consume one represented deferred attachment instruction."""

    target_ref = source.annotations.pop("pending_aura_target", None)
    if not target_ref:
        return None
    return PendingAttachment(
        target_ref=str(target_ref),
        target_zone=str(
            source.annotations.pop("pending_aura_zone", "graveyard")
        ),
    )


def attached_object_identity(
    cards: Mapping[str, CardInstance],
    source: CardInstance,
    *, players: Mapping[str, PlayerState] | None = None,
) -> ContinuousObjectIdentity | None:
    """Return the exact live object affected by an attached-source effect.

    Both halves of the relation are checked.  Stale copied annotations or a
    one-sided object ID therefore cannot grant characteristics.
    """

    target = _reciprocal_object(cards, source, players=players)
    if target is None or target.zone != "battlefield":
        return None
    return ContinuousObjectIdentity(
        object_id=target.object_id,
        logical_object_id=target.logical_object_id,
    )


def current_protection_attachment(cards, attachment, target, *, players=None):
    """Return the exact live relation used by source protection."""
    from .protection_attachment_exceptions import CurrentProtectionAttachment

    identity = attached_object_identity(cards, attachment, players=players)
    if (identity is None or cards.get(identity.object_id) is not target
            or identity.logical_object_id != target.logical_object_id):
        return None
    return CurrentProtectionAttachment(
        attachment.logical_object_id, target.logical_object_id, attachment.controller, attachment.zone_timestamp,
    )


def record_simultaneous_protection_attachments(host, snapshots):
    """Retain the attachment cohort established by one simultaneous entry."""
    from .protection_attachment_exceptions import (
        CONTROLLED_ATTACHMENT_PROTECTION_HANDLER, PROTECTION_ATTACHMENT_CUTOFF_FIELD,
    )
    from .entry_copy import copiable_oracle_id

    groups = {}
    for source, departure in snapshots:
        if departure.origin != "battlefield" and source.zone == "battlefield":
            target = attached_object_identity(host.state.cards, source, players=host.state.players)
            if target is not None:
                groups.setdefault(target, []).append(source)
    for target, sources in groups.items():
        if len(sources) < 2:
            continue
        cutoff = max(source.zone_timestamp for source in sources)
        for source in sources:
            if source.zone_timestamp == cutoff:
                continue
            programs = host.semantics.programs_for_oracle(copiable_oracle_id(source))
            if any(
                descriptor.get("handler_id") == CONTROLLED_ATTACHMENT_PROTECTION_HANDLER
                and host.semantic_program_is_current_trusted(program)
                for program in programs for descriptor in program.handlers
            ):
                source.annotations[PROTECTION_ATTACHMENT_CUTOFF_FIELD] = {
                    "source": source.logical_object_id, "target": target.logical_object_id,
                    "timestamp": source.zone_timestamp, "cutoff": cutoff,
                }


def renew_attachment_stickers(host, source: CardInstance, transition: AttachmentTransition) -> None:
    """CR 613.7k. A redundant instruction never renews sticker timestamps."""
    if transition.changed:
        from .zone_transitions import ZoneTransitionOwner

        ZoneTransitionOwner(host)._renew_stickers(source)


def attach_objects(
    cards: MutableMapping[str, CardInstance],
    source: CardInstance,
    target: CardInstance,
    *,
    source_timestamp: int,
    players: Mapping[str, PlayerState] | None = None,
) -> AttachmentTransition:
    """Commit one CR 701.3 relation and its source timestamp atomically.

    The caller owns game-specific legality.  This function owns reciprocal
    identity integrity and CR 701.3c's new timestamp when the source becomes
    attached to a different object.
    """

    if source.object_id == target.object_id:
        raise AttachmentRelationError("An object cannot attach to itself")
    if cards.get(source.object_id) is not source:
        raise AttachmentRelationError("Attachment source is not authoritative")
    if cards.get(target.object_id) is not target:
        raise AttachmentRelationError("Attachment target is not authoritative")
    return _commit_attachment(cards, players, source, target, target.object_id, source_timestamp)


def attach_to_player(
    cards: MutableMapping[str, CardInstance],
    players: MutableMapping[str, PlayerState],
    source: CardInstance,
    seat: str,
    *,
    source_timestamp: int,
) -> AttachmentTransition:
    """Commit one reciprocal CR 701.3 relation to a player."""

    if cards.get(source.object_id) is not source:
        raise AttachmentRelationError("Attachment source is not authoritative")
    target = players.get(seat)
    if not attachment_player_matches(target, seat) or not target.in_game or player_attachment_target_id(seat) in cards:
        raise AttachmentRelationError("Attachment player is not authoritative")
    return _commit_attachment(cards, players, source, target, player_attachment_target_id(seat), source_timestamp)


def validate_attachment_sources(
    cards: Mapping[str, CardInstance],
    players: Mapping[str, PlayerState] | None,
    sources: tuple[CardInstance, ...],
) -> None:
    """Validate all reverse links before a batch can spend timestamps or detach."""
    expected = {}
    for source in sources:
        if cards.get(source.object_id) is not source or source.object_id in expected:
            raise AttachmentRelationError("Attachment sources must be distinct current objects")
        previous, player = _previous_target(cards, players, source)
        expected[source.object_id] = previous if previous is not None else player
    for holder in (*cards.values(), *(players or {}).values()):
        for object_id in holder.attachments:
            if object_id in expected and expected[object_id] is not holder:
                raise AttachmentRelationError("Multiple or unrelated attachment hosts")


def _commit_attachment(
    cards: Mapping[str, CardInstance],
    players: Mapping[str, PlayerState] | None,
    source: CardInstance,
    target: CardInstance | PlayerState,
    target_id: str,
    source_timestamp: int,
) -> AttachmentTransition:
    if type(source_timestamp) is not int or source_timestamp < 0:
        raise AttachmentRelationError(
            "Attachment timestamps must be nonnegative integers"
        )

    validate_attachment_sources(cards, players, (source,))
    previous_id = source.attached_to
    previous, previous_player = _previous_target(cards, players, source)
    target_mentions_source = source.object_id in target.attachments
    if previous_id == target_id:
        if target.attachments.count(source.object_id) != 1:
            raise AttachmentRelationError(
                "Attachment source and target are not reciprocal"
            )
        return AttachmentTransition(
            source_id=source.object_id,
            previous_target_id=previous_id,
            target_id=target_id,
            changed=False,
            source_timestamp=source.zone_timestamp,
        )
    if target_mentions_source:
        raise AttachmentRelationError(
            "Attachment target already names an unrelated source relation"
        )

    _remove_previous(source, previous, previous_player)
    source.attached_to = target_id
    target.attachments.append(source.object_id)
    source.zone_timestamp = source_timestamp
    return AttachmentTransition(
        source_id=source.object_id,
        previous_target_id=previous_id,
        target_id=target_id,
        changed=True,
        source_timestamp=source_timestamp,
    )


def detach_object(
    cards: MutableMapping[str, CardInstance],
    source: CardInstance,
    *,
    players: MutableMapping[str, PlayerState] | None = None,
) -> AttachmentTransition:
    """Remove one reciprocal attachment relation without changing timestamp."""

    if cards.get(source.object_id) is not source:
        raise AttachmentRelationError("Attachment source is not authoritative")
    previous_id = source.attached_to
    previous, previous_player = _previous_target(cards, players, source)
    # A phased-out Aura may lose its host while absent. Only the return
    # path (which calls detach even for a missing link) ends bestow then.
    if source.zone == "battlefield" and not source.phased_out:
        source.annotations.pop("bestowed", None)
    if previous_id is None:
        return AttachmentTransition(
            source_id=source.object_id,
            previous_target_id=None,
            target_id=None,
            changed=False,
            source_timestamp=source.zone_timestamp,
        )
    _remove_previous(source, previous, previous_player)
    source.attached_to = None
    return AttachmentTransition(
        source_id=source.object_id,
        previous_target_id=previous_id,
        target_id=None,
        changed=True,
        source_timestamp=source.zone_timestamp,
    )


def validate_departure_attachments(
    cards: MutableMapping[str, CardInstance],
    card: CardInstance,
    *,
    players: MutableMapping[str, PlayerState] | None = None,
) -> tuple[CardInstance, ...]:
    """Check outgoing and incoming relations without mutating departure state."""

    if cards.get(card.object_id) is not card:
        raise AttachmentRelationError("Departing card is not authoritative")
    _previous_target(cards, players, card)
    # Validate the full set before touching any links. A stale second
    # source must not strand the first one or remove its bestow status.
    sources = []
    for source_id in tuple(card.attachments):
        source = cards.get(source_id)
        if (source is None or source is card or source.object_id != source_id
                or source.attached_to != card.object_id):
            raise AttachmentRelationError("Attached object and target are not reciprocal")
        _previous_target(cards, players, source)
        sources.append(source)
    return tuple(sources)


def clear_object_attachment_relations(
    cards: MutableMapping[str, CardInstance],
    card: CardInstance,
    *,
    players: MutableMapping[str, PlayerState] | None = None,
) -> tuple[AttachmentTransition, ...]:
    """Detach an object and everything attached to it before a zone change."""
    sources = validate_departure_attachments(cards, card, players=players)
    transitions: list[AttachmentTransition] = []
    if card.attached_to is not None:
        transitions.append(detach_object(cards, card, players=players))
    transitions.extend(detach_object(cards, source, players=players) for source in sources)
    return tuple(transitions)


__all__ = [
    "AttachmentRelationError",
    "AttachmentTransition",
    "FortifyAbility",
    "PendingAttachment",
    "attach_to_player",
    "attach_objects",
    "attached_player_seat",
    "attached_object_identity",
    "attachment_target_ref",
    "commit_fortify_attachment",
    "fortify_abilities_from_lines",
    "fortify_attachment_allowed",
    "validate_departure_attachments",
    "clear_object_attachment_relations",
    "detach_object",
    "player_attachment_target_id",
    "take_pending_attachment",
]
