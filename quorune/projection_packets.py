from __future__ import annotations

"""Packet delivery and isolated observation snapshots for state projections."""

from contextlib import nullcontext
import copy
from copy import deepcopy as _standard_deepcopy
from dataclasses import dataclass, field
from typing import Any

from .event_log_projection import (
    EntryHistoryBoundary, PublicSpellPosition, PublicZonePosition, attach_permanent_entries,
    attach_public_zone_transfers, entry_history_boundary,
    public_spell_positions, public_zone_positions,
)
from .native_rules import native as _quorune_rules_native
from .event_motion_projection import attach_resolution_motion
from .protocol import PROTOCOL_VERSION, ProtocolError, detach_projection, view_hash


@dataclass(slots=True)
class ProjectionCursor:
    """Per-principal protocol memory.

    The cursor belongs to the delivery layer, not the rules engine. A network
    client can persist these three values as its resume token.
    """

    event_id: int = 0
    snapshot: dict[str, Any] | None = None
    seen_oracles: set[str] = field(default_factory=set)
    packet_no: int = 0
    view_hash: str | None = None
    observation_epoch: object | None = field(default=None, repr=False)
    observation_principal: str | None = field(default=None, repr=False)
    public_zone_positions: dict[str, PublicZonePosition] = field(default_factory=dict, repr=False)
    public_spell_positions: dict[str, PublicSpellPosition] = field(default_factory=dict, repr=False)
    entry_history: EntryHistoryBoundary | None = field(default=None, repr=False)


class ProjectionPacketOwner:
    """Reuse immutable observation inputs while delivering independent views."""

    def _observation_land_plays(self, seat: str, default: int) -> int:
        read = self.land_play_count_resolver
        if read is None:
            return default
        if not self._sharing_observation_inputs:
            return read(seat)
        if seat not in self._land_play_snapshot:
            self._land_play_snapshot[seat] = read(seat)
        return self._land_play_snapshot[seat]

    def _observation_snapshot(self, principal: str, epoch: object | None) -> tuple[dict[str, Any], str]:
        if epoch is None:
            snapshot = self._snapshot(principal)
            return snapshot, view_hash(snapshot)

        identity = (id(self.state), self.state.revision, self.state.event_sequence)
        if epoch is not self._snapshot_epoch or identity != self._snapshot_identity:
            self._principal_snapshots.clear()
            self._oracle_prefix_index = None
            self._definition_snapshot.clear()
            self._display_characteristics.clear()
            self._land_play_snapshot.clear()
            self._snapshot_epoch = epoch
            self._snapshot_identity = identity
        cached = self._principal_snapshots.get(principal)
        if cached is None:
            # Snapshot fields can reference the game state. Cache a detached
            # view and keep packet and cursor copies independent of it.
            snapshot = detach_projection(self._snapshot(principal))
            cached = snapshot, view_hash(snapshot)
            if len(self._principal_snapshots) < 8:
                self._principal_snapshots[principal] = cached
        return cached


    def packet(
        self,
        principal: str,
        cursor: ProjectionCursor,
        *,
        force_full: bool = False,
        observation_epoch: object | None = None,
    ) -> dict[str, Any]:
        # Visibility and action authorization still run independently for every
        # principal. Only principal-independent display and catalog inputs are
        # reused, and wire packets never borrow their nested containers.
        previous = self._sharing_observation_inputs
        previous_display = self._display_characteristics
        previous_land_plays = self._land_play_snapshot
        previous_oracle_index = self._oracle_prefix_index
        previous_view_seats = self._packet_view_seats
        previous_hand_public = self._packet_hand_public
        self._sharing_observation_inputs = True
        if observation_epoch is None:
            self._display_characteristics = {}
            self._land_play_snapshot = {}
            self._oracle_prefix_index = None
        self._packet_view_seats = {}
        self._packet_hand_public = {}
        try:
            scope = self._projection_read_scope
            with scope() if scope is not None else nullcontext():
                return self._project_packet(principal, cursor, force_full=force_full, observation_epoch=observation_epoch)
        finally:
            self._sharing_observation_inputs = previous
            if observation_epoch is None:
                self._display_characteristics = previous_display
                self._land_play_snapshot = previous_land_plays
                self._oracle_prefix_index = previous_oracle_index
            self._packet_view_seats = previous_view_seats
            self._packet_hand_public = previous_hand_public

    def _project_packet(self, principal, cursor, *, force_full, observation_epoch):
        cached = (
            observation_epoch is not None and cursor.observation_epoch is observation_epoch
            and self._snapshot_identity == (id(self.state), self.state.revision, self.state.event_sequence)
            and cursor.observation_principal == principal and cursor.snapshot is not None
        )
        if cached:
            snapshot, current_view_hash = cursor.snapshot, cursor.view_hash
        else:
            snapshot, current_view_hash = self._observation_snapshot(principal, observation_epoch)
        principal_changed = (
            cursor.observation_principal is not None and cursor.observation_principal != principal
        )
        full = force_full or principal_changed or cursor.snapshot is None or cursor.packet_no == 0

        # Decision capabilities are delivery metadata rather than persistent
        # view state. Repeat the live capability until it is consumed, and send
        # null explicitly so a client clears a stale decision after a delta.
        decision = self._decision(principal)
        # The active chooser keeps the existing context field. A waiting
        # pilot receives inspection only, outside the decision capability.
        parallel = None
        if self.state.pending_decision is not None and self.state.pending_decision.kind == "semantic.search":
            from .selection.targeted_search_round import pending_search_views

            parallel = pending_search_views(self.state, principal)

        begun = _quorune_rules_native.begin_projection_packet(
            PROTOCOL_VERSION,
            principal,
            full,
            cached,
            cursor.view_hash,
            current_view_hash,
            snapshot,
            cursor.snapshot,
            decision,
            parallel,
            copy.deepcopy,
            copy.deepcopy is _standard_deepcopy,
        )
        if begun is None:
            raise ProtocolError("Projection diff requires exact JSON-compatible values within depth limit")
        payload, previews = begun

        events = self._events(principal, 0 if principal_changed else cursor.event_id)
        positions = cursor.public_zone_positions
        spells = cursor.public_spell_positions
        entry_history = cursor.entry_history
        if not cached:
            positions = public_zone_positions(self.state, self._event_card_public)
            spells = public_spell_positions(self.state, self._event_card_public)
            entry_history = entry_history_boundary(self.state)
            if (not full and cursor.observation_principal == principal and cursor.snapshot is not None
                    and cursor.snapshot["rev"] < snapshot["rev"]):
                adjacent = cursor.snapshot["rev"] + 1 == snapshot["rev"]
                if adjacent:
                    attach_public_zone_transfers(self.state, events, cursor.public_zone_positions, positions)
                attach_resolution_motion(self.state, events, cursor.public_zone_positions, positions,
                                         cursor.public_spell_positions, cursor.snapshot, self._target_activity.stack_commit)
                if adjacent or any(row.get("motion", {}).get("departure_events") for row in events):
                    attach_permanent_entries(self.state, events, cursor.entry_history, cursor.public_zone_positions, positions)
        activity_cards = _quorune_rules_native.collect_activity_cards(events)
        views = (previews, activity_cards) if cached and not full else (snapshot, previews, activity_cards)
        visible, ambiguous = self._visible_oracles(*views)
        seen_oracles = set() if principal_changed else cursor.seen_oracles
        # Existing clients merge definition rows, including across a full
        # reconnect. An identity-only row replaces any stale fallback text.
        read_definition = self._observation_definition if observation_epoch is not None else self._definition
        next_packet_no = cursor.packet_no + 1
        _quorune_rules_native.finalize_projection_packet(
            payload, events, visible, ambiguous, seen_oracles, read_definition, next_packet_no,
        )

        if not cached:
            cursor.snapshot = detach_projection(snapshot)
            cursor.public_zone_positions = positions
            cursor.public_spell_positions = spells
            cursor.entry_history = entry_history
        cursor.observation_epoch = observation_epoch
        cursor.observation_principal = principal
        cursor.view_hash = current_view_hash
        cursor.event_id = self.state.event_sequence
        cursor.seen_oracles = seen_oracles
        cursor.seen_oracles.update(visible)
        cursor.packet_no = next_packet_no
        return payload
