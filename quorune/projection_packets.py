from __future__ import annotations

"""Packet delivery and isolated observation snapshots for state projections."""

from contextlib import nullcontext
from dataclasses import dataclass, field
from typing import Any

from .event_log_projection import (
    EntryHistoryBoundary, PublicSpellPosition, PublicZonePosition, attach_permanent_entries,
    attach_public_zone_transfers, attach_resolved_damage, attach_stack_arrivals, entry_history_boundary,
    public_spell_positions, public_zone_positions,
)
from .protocol import PROTOCOL_VERSION, detach_projection, snapshot_json_patch, view_hash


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
        self._sharing_observation_inputs = observation_epoch is not None
        try:
            scope = self._projection_read_scope
            with scope() if scope is not None else nullcontext():
                return self._project_packet(principal, cursor, force_full=force_full, observation_epoch=observation_epoch)
        finally:
            self._sharing_observation_inputs = previous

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
        payload: dict[str, Any] = {
            "v": PROTOCOL_VERSION,
            "mode": "full" if full else "delta",
            "principal": principal,
            "base": None if full else cursor.view_hash,
            "view": current_view_hash,
        }
        if full:
            payload["state"] = detach_projection(snapshot)
        else:
            payload["rev"] = snapshot["rev"]
            payload["event"] = snapshot["event"]
            payload["patch"] = [] if cached else snapshot_json_patch(cursor.snapshot, snapshot)

        # Decision capabilities are delivery metadata rather than persistent
        # view state. Repeat the live capability until it is consumed, and send
        # null explicitly so a client clears a stale decision after a delta.
        payload["decision"] = self._decision(principal)
        # The active chooser keeps the existing context field. A waiting
        # pilot receives inspection only, outside the decision capability.
        if self.state.pending_decision is not None and self.state.pending_decision.kind == "semantic.search":
            from .selection.targeted_search_round import pending_search_views

            parallel = pending_search_views(self.state, principal)
            if parallel:
                payload["parallel_search_views"] = parallel
            if len(parallel) > 1 and payload["decision"] is not None:
                payload["decision"]["ctx"]["parallel_search_views"] = parallel
        payload["view_revision"] = snapshot["rev"]

        decision = payload["decision"]
        previews = decision["ctx"].get("preview_cards", []) if decision is not None else []
        events = self._events(principal, 0 if principal_changed else cursor.event_id)
        positions = cursor.public_zone_positions
        spells = cursor.public_spell_positions
        entry_history = cursor.entry_history
        if not cached:
            positions = public_zone_positions(self.state, self._event_card_public)
            spells = public_spell_positions(self.state, self._event_card_public)
            entry_history = entry_history_boundary(self.state)
            if (not full and cursor.observation_principal == principal and cursor.snapshot is not None
                    and cursor.snapshot["rev"] + 1 == snapshot["rev"]):
                attach_public_zone_transfers(self.state, events, cursor.public_zone_positions, positions)
                attach_stack_arrivals(self.state, events, cursor.public_spell_positions, positions)
                attach_resolved_damage(self.state, events, cursor.public_zone_positions, positions, cursor.public_spell_positions)
                attach_permanent_entries(self.state, events, cursor.entry_history, cursor.public_zone_positions, positions)
        activity_cards = [card for row in events for card in row.get("cards", ())]
        views = (previews, activity_cards) if cached and not full else (snapshot, previews, activity_cards)
        visible, ambiguous = self._visible_oracles(*views)
        seen_oracles = set() if principal_changed else cursor.seen_oracles
        # Existing clients merge definition rows, including across a full
        # reconnect. An identity-only row replaces any stale fallback text.
        newly_visible = visible - seen_oracles
        definitions = [{"cid": prefix} for prefix in ambiguous]
        if newly_visible:
            previous_keys = {oracle_id[:8] for oracle_id in seen_oracles}
            read_definition = self._observation_definition if observation_epoch is not None else self._definition
            for oracle_id in sorted(newly_visible):
                prefix = oracle_id[:8]
                if prefix in ambiguous:
                    continue
                if prefix in previous_keys:
                    definitions.append({"cid": prefix})
                else:
                    definitions.append(read_definition(oracle_id))
        if definitions:
            payload["defs"] = sorted(definitions, key=lambda definition: definition["cid"])
        if events:
            payload["events"] = events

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
        cursor.packet_no += 1
        payload["pkt"] = cursor.packet_no
        return payload
