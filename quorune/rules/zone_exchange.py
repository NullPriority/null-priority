"""Private, simultaneous card exchanges (CR 701.12d-f, 702.65).

An artifact sacrifice followed by a return is not an exchange. This owner
is for instructions explicitly exchanging two groups, never a public choice.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from ..continuous_effect_model import ContinuousObjectIdentity
from ..errors import GameRuleError
from ..hand_library_redraw_model import HandLibraryArrivalOrder


@dataclass(frozen=True, slots=True)
class ZoneExchangePlan:
    owner: str
    other_zone: str
    hand: tuple[ContinuousObjectIdentity, ...] = field(repr=False)
    other: tuple[ContinuousObjectIdentity, ...] = field(repr=False)
    whole: bool = False
    attachment: ContinuousObjectIdentity | None = field(default=None, repr=False)

    aura_only: bool = False

    @classmethod
    def battlefield_pair(cls, state, owner, source, selected):
        """Snapshot both identities and the original reciprocal target, if any."""
        if selected is None:
            return None
        outgoing = state.cards.get(source.object_id)
        if outgoing is None or outgoing.logical_object_id != source.logical_object_id:
            return None
        attachment = None
        if outgoing.attached_to is not None:
            target = state.cards.get(outgoing.attached_to)
            if target is None or target.attachments.count(outgoing.object_id) != 1:
                return None
            attachment = ContinuousObjectIdentity(target.object_id, target.logical_object_id)
        return cls(owner, "battlefield", (selected,), (source,), attachment=attachment)

    @classmethod
    def aura_swap(cls, state, owner, source: ContinuousObjectIdentity, selected: ContinuousObjectIdentity | None):
        from dataclasses import replace

        pair = cls.battlefield_pair(state, owner, source, selected)
        if pair is None or pair.attachment is None:
            return None
        return replace(pair, aura_only=True)

    def _attachment_target(self, host):
        if self.attachment is None or len(self.hand) != 1 or len(self.other) != 1:
            return None
        cards = host.state.cards
        target = cards.get(self.attachment.object_id)
        source = cards.get(self.other[0].object_id)
        incoming = cards.get(self.hand[0].object_id)
        if (not target or not source or not incoming
                or source.phased_out or target.phased_out or target.zone != "battlefield"
                or target.logical_object_id != self.attachment.logical_object_id
                or source.attached_to != target.object_id
                or target.attachments.count(source.object_id) != 1
                or incoming.object_id in target.attachments
                or incoming.annotations.get("pending_aura_target")):
            return None
        return target

    def _move(self, host, changes, reason, library_order):
        if self.other_zone != "battlefield":
            return host._move_cards_simultaneously(
                changes, reason=reason, log=False, library_order=library_order,
            )
        from ..zone_transitions import ZoneTransitionOwner

        target = self._attachment_target(host)
        if self.attachment is not None and target is None:
            raise _IncompleteExchange
        from ..aura.grammar import is_aura_type_line

        incoming = self.hand[0].object_id
        outgoing = self.other[0].object_id
        card = host.state.cards[incoming]
        aura = is_aura_type_line(str(host._effective_card_data(card).get("type_line") or ""))
        if (card.annotations.get("pending_aura_target") or (target is None and aura)
                or (self.aura_only and (not aura or not is_aura_type_line(
                    str(host._effective_card_data(host.state.cards[outgoing]).get("type_line") or "")
                )))):
            raise _IncompleteExchange

        # The batch owner stages departures and attachments before trigger discovery.
        # Refuse a reduced or redirected batch at that boundary, before any observer.
        class PairedEntry(ZoneTransitionOwner):
            def _publish_simultaneous_zone_batch(batch, snapshots, prepared, kinds, **kwargs):
                cards = batch.state.cards
                if target is None:
                    if not self._arrivals_intact(batch.state, changes):
                        raise _IncompleteExchange
                    return super()._publish_simultaneous_zone_batch(snapshots, prepared, kinds, **kwargs)
                current = cards.get(target.object_id)
                if (current is None or current.zone != "battlefield"
                        or current.logical_object_id != self.attachment.logical_object_id
                        or outgoing not in cards or incoming not in cards
                        or cards[outgoing].zone != "hand" or cards[incoming].zone != "battlefield"
                        or cards[outgoing].attached_to is not None or outgoing in current.attachments
                        or current.phased_out or cards[incoming].phased_out):
                    raise _IncompleteExchange
                # The entering permanent can have several attachment kinds.
                # Check every restriction on its actual face, including Auras
                # that the zone owner has already attached without targeting.
                from ..effect_runtime.zones_and_attachments import (
                    _attachment_target_is_legal, _resolved_attachment_kinds,
                )

                source = cards[incoming]
                kinds_now = _resolved_attachment_kinds(host, source, None)
                if (not kinds_now or ("aura" in kinds_now) != aura
                        or not all(_attachment_target_is_legal(host, source, current, attachment_kind=kind)
                                   for kind in kinds_now)):
                    raise _IncompleteExchange
                if not aura:
                    from ..effect_runtime.controlled_attachment_batch import commit_legal_object_attachment

                    if source.attached_to is not None:
                        raise _IncompleteExchange
                    commit_legal_object_attachment(host, self.owner, source, current, kinds_now[0], reason)
                if not self._arrivals_intact(batch.state, changes):
                    raise _IncompleteExchange
                return super()._publish_simultaneous_zone_batch(snapshots, prepared, kinds, **kwargs)

        return PairedEntry(host).move_cards_simultaneously(
            changes, reason=reason, log=False, aura_target_refs={incoming: target.ref} if target is not None and aura else None,
        )

    @classmethod
    def whole_hand_and_library(cls, state, owner: str) -> ZoneExchangePlan:
        zones = state.players[owner].zones
        return cls(owner, "library", _snapshot(state, zones["hand"]), _snapshot(state, zones["library"]), True)

    @classmethod
    def hand_and_exile(cls, state, owner: str, hand_ids, exile_ids) -> ZoneExchangePlan:
        return cls(owner, "exile", _snapshot(state, hand_ids), _snapshot(state, exile_ids))

    def _changes(self, host) -> tuple[tuple[str, str], ...]:
        if (type(self.whole) is not bool or type(self.aura_only) is not bool
                or (self.aura_only and self.attachment is None)):
            return ()
        if self.owner not in host.active_seats or (self.other_zone, self.whole) not in {
            ("exile", False), ("library", True), ("battlefield", False)
        }:
            return ()
        if self.other_zone == "battlefield":
            if len(self.hand) != 1 or len(self.other) != 1:
                return ()
            outgoing = host.state.cards.get(self.other[0].object_id)
            if (outgoing is None or outgoing.phased_out
                    or outgoing.attached_to != (self.attachment.object_id if self.attachment else None)):
                return ()
        elif self.attachment is not None:
            return ()
        state = host.state
        zones = state.players[self.owner].zones
        if self.whole and self != self.whole_hand_and_library(state, self.owner):
            return ()
        changes = []
        seen = set()
        for group, origin, destination in (
            (self.hand, "hand", self.other_zone), (self.other, self.other_zone, "hand")
        ):
            present = set(zones[origin])
            if len(present) != len(zones[origin]):
                return ()
            existing = set(zones[destination])
            for identity in group:
                oid = identity.object_id
                card = state.cards.get(oid)
                if (oid in seen or oid in existing or oid not in present or card is None or card.zone != origin
                        or card.owner != self.owner or not card.is_card_object
                        or card.logical_object_id != identity.logical_object_id
                        or (origin != "battlefield" and card.attached_to is not None)):
                    return ()
                seen.add(oid)
                changes.append((oid, destination))
        return tuple(changes)

    def _links_intact(self, state, changes):
        if self.other_zone == "battlefield":
            from ..attachments import AttachmentRelationError, validate_attachment_sources

            try:
                validate_attachment_sources(state.cards, state.players, tuple(state.cards[oid] for oid, _ in changes))
            except AttachmentRelationError:
                return False
        return True

    def _arrivals_intact(self, state, changes):
        """Require a bijection to fresh objects before accepting a paired move."""
        previous = {entry.logical_object_id for entry in (*self.hand, *self.other)}
        fresh = set()
        for oid, destination in changes:
            card = state.cards.get(oid)
            if (card is None or card.object_id != oid or card.zone != destination
                    or card.owner != self.owner or not card.is_card_object
                    or not card.logical_object_id or card.logical_object_id in previous
                    or card.logical_object_id in fresh):
                return False
            fresh.add(card.logical_object_id)
        moved_ids = {oid for oid, _ in changes}
        if any(card.logical_object_id in fresh for oid, card in state.cards.items() if oid not in moved_ids):
            return False
        if self.other_zone == "battlefield":
            incoming = state.cards[self.hand[0].object_id]
            outgoing = state.cards[self.other[0].object_id]
            expected = self.attachment.object_id if self.attachment else None
            if (incoming.attached_to != expected or outgoing.attached_to is not None
                    or incoming.phased_out):
                return False
            if expected is not None:
                target = state.cards.get(expected)
                if (target is None or target.zone != "battlefield" or target.phased_out
                        or target.logical_object_id != self.attachment.logical_object_id):
                    return False
        return self._links_intact(state, changes)

    def commit(self, host, *, reason: str, library_order: HandLibraryArrivalOrder | None = None) -> bool:
        """Accept only an independently chosen private order over this exact hand."""
        changes = self._changes(host)
        if not changes or not self._links_intact(host.state, changes):
            return False
        # The zone owner validates orders over the complete batch. Never
        # split two nonempty sides into independent movements to satisfy it.
        if library_order is not None:
            if (type(library_order) is not HandLibraryArrivalOrder
                    or not self.whole or library_order.chooser != self.owner
                    or len(library_order.members) != len(self.hand)
                    or set(library_order.members) != {member.object_id for member in self.hand}):
                raise GameRuleError("Invalid private library arrival order for exchange")
        elif self.whole and len(self.hand) > 1:
            raise GameRuleError("Exchange requires a private library arrival order")
        if library_order is not None and self.other:
            from .library_partition import WholeExchangeOrder

            library_order = WholeExchangeOrder(self.owner, "bottom", library_order.members)
        destinations = dict(changes)
        try:
            with host.transaction():
                moved = self._move(host, changes, reason, library_order)
                # A replacement can redirect one member while still returning
                # the requested number and identities. Check actual outcomes
                # before the transaction can release triggers or private logs.
                if (len(moved) != len(changes)
                        or {card.object_id for card in moved} != destinations.keys()):
                    raise _IncompleteExchange
                zones = host.state.players[self.owner].zones
                present = {zone: set(zones[zone]) for zone in ("hand", self.other_zone)}
                if (any(len(zones[key]) != len(ids) for key, ids in present.items())
                        or not self._arrivals_intact(host.state, changes)
                        or any(host.state.cards.get(card.object_id) is not card for card in moved)):
                    raise _IncompleteExchange
                if self.whole:
                    ordered = library_order.members if library_order is not None else tuple(i.object_id for i in self.hand)
                    if (tuple(zones["library"]) != tuple(ordered)
                            or len(zones["hand"]) != len(self.other)
                            or present["hand"] != {i.object_id for i in self.other}):
                        raise _IncompleteExchange
                for oid, destination in changes:
                    origin = "hand" if destination == self.other_zone else self.other_zone
                    if oid not in present[destination] or oid in present[origin]:
                        raise _IncompleteExchange
        except _IncompleteExchange:
            return False
        return True


class _IncompleteExchange(Exception):
    """Roll back a batch in which only some members could move."""


def _snapshot(state, ids) -> tuple[ContinuousObjectIdentity, ...]:
    return tuple(ContinuousObjectIdentity(oid, state.cards[oid].logical_object_id) for oid in ids)
