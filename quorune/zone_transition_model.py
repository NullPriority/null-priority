from __future__ import annotations

"""Typed boundary values for authoritative zone transitions."""

from dataclasses import dataclass, replace

from .native_rules import native
ZoneTransitionModel = native.ZoneTransitionModel
from typing import TYPE_CHECKING, Any, Mapping, Protocol, Sequence
from .characteristic_read_frames import characteristic_read_frame
from .conditional_exile_model import ConditionalExileBinding
from .errors import GameRuleError
from .self_graveyard_exile_model import SELF_GRAVEYARD_SHUFFLE_RESULT

from .model import CardInstance, GameState
from .life_state import PreparedLifePayment
from .semantic_runtime import PreparedZoneChange
from .zone_trigger_processing import DepartureTriggerSnapshot
from .zone_trigger_events import ZoneTransitionKind

if TYPE_CHECKING:
    from .beheld_exile_state import PaidBeheldExile


EXILE_ZONE = "exile"
LIBRARY_ZONE = "library"


def sacrifice_transition_is_prohibited(state, card, kind):
    return ZoneTransitionModel.sacrifice_is_prohibited(state, card, kind)


def filter_prohibited_sacrifice_transitions(state, changes, transition_kinds):
    return ZoneTransitionModel.filter_prohibited(state, changes, transition_kinds)


def _validate_outside_entry(host, card, destination):
    if card.zone != "outside" or destination == "outside" or not card.is_card_object or card.is_token:
        return
    from .rules.activated_companion_action import paid_companion_entry

    from .zone_object_state import outside_entry_allowed

    if not paid_companion_entry(host, card, destination):
        raise GameRuleError("A physical card cannot enter from outside without an authorized action")
    if not outside_entry_allowed(host.card_db.by_oracle_id(card.oracle_id)):
        raise GameRuleError("This card type cannot enter from outside the game")


def zone_transition_is_prohibited(host, card, destination, kind, cause):
    _validate_outside_entry(host, card, destination)
    if sacrifice_transition_is_prohibited(host.state, card, kind):
        return True
    if cause is None:
        return False
    from .semantic_runtime.triggered_token_movement import denies_triggered_token_move

    return denies_triggered_token_move(host, card, destination, kind, cause)


def filter_prohibited_zone_transitions(host, changes, kinds, cause):
    for object_id, destination in changes:
        card = host.state.cards.get(object_id)
        if card is not None:
            _validate_outside_entry(host, card, destination)
    changes, kinds = filter_prohibited_sacrifice_transitions(host.state, changes, kinds)
    if cause is None:
        return changes, kinds
    from .semantic_runtime.triggered_token_movement import filter_triggered_token_moves

    return filter_triggered_token_moves(host, changes, kinds, cause)


def validate_single_move_options(*, defer_control_sync: bool, entry_instruction: str | None) -> None:
    """Validate move policies before looking up the requested object."""
    if type(defer_control_sync) is not bool:
        raise GameRuleError("Zone-move control synchronization policy must be boolean")
    if entry_instruction is not None and entry_instruction not in ("transformed", "converted"):
        raise GameRuleError("Entry face instruction must be transformed or converted")


def validate_simultaneous_controllers(changes, controllers, aura_targets, active_seats):
    return ZoneTransitionModel.validate_controllers(changes, controllers, aura_targets, active_seats)


def replacement_library_position(prepared: PreparedZoneChange, position: str | int | None) -> str | int | None:
    return ZoneTransitionModel.library_position(prepared, position)


def library_insertion_index(library_size: int, position: str | int | None) -> int:
    return ZoneTransitionModel.library_index(library_size, position)


JOURNAL_REASON_FIELD = "reason"
PUBLIC_ZONES = frozenset(
    {"battlefield", "graveyard", EXILE_ZONE, "command", "stack"}
)
HIDDEN_ZONES = frozenset({"hand", LIBRARY_ZONE})


class ZoneTransitionHost(Protocol):
    state: GameState
    seats: tuple[str, ...]
    active_seats: list[str]

    def _require_seat(self, seat: str, *, in_game: bool = False) -> None: ...

    def _log(
        self,
        actor: str | None,
        code: str,
        summary: str,
        details: Mapping[str, Any] | None = None,
        **kwargs: Any,
    ) -> Any: ...

    def _effective_card_data(
        self,
        card: CardInstance,
    ) -> Mapping[str, Any]: ...

    def _type_parts(
        self,
        type_line: str,
    ) -> tuple[set[str], set[str], set[str]]: ...

    def _remove_object_from_combat(
        self,
        card: CardInstance,
        *,
        reason: str,
    ) -> None: ...

    def _refresh_world_supertype_timestamp(
        self,
        card: CardInstance,
        *,
        gained_at: int | None = None,
    ) -> None: ...

    def _resolve_object(
        self,
        seat: str,
        value: str,
        **kwargs: Any,
    ) -> CardInstance: ...

    def _next_ref(self, prefix: str) -> str: ...

    def _stable_runtime_id(self, kind: str, ref: str) -> str: ...

    def _semantic_event_sources(
        self,
        *,
        zones: set[str] | None = None,
    ) -> list[CardInstance]: ...

    def _dispatch_semantic_event(
        self,
        event: str,
        context: Mapping[str, Any],
        **kwargs: Any,
    ) -> list[str]: ...

    def _record_turn_history(self, kind: str, **kwargs: Any) -> None: ...

    def _dispatch_zone_change_events(
        self,
        card: CardInstance,
        **kwargs: Any,
    ) -> None: ...

@dataclass(frozen=True, slots=True)
class ZoneDepartureSnapshot:
    origin: str
    controller: str
    logical_object_id: str
    characteristics: Mapping[str, Any]
    attachments: tuple[str, ...]
    attached_to: str | None
    trigger_sources: DepartureTriggerSnapshot
    copy_snapshot: Mapping[str, Any] | None = None
    cast_option: str | None = None
    paid_entry_copy: Mapping[str, Any] | None = None
    multikicker_paid: Mapping[str, Any] | None = None
    paired_kicker_paid: Mapping[str, Any] | None = None
    declared_cast_costs: Mapping[str, Any] | None = None
    counters: Mapping[str, int] | None = None
    conditional_returns: tuple[ConditionalExileBinding, ...] = ()
    putting_player: str | None = None
    exiling_controller: str | None = None
    paid_beheld_exile: PaidBeheldExile | None = None
    paid_delve_exile: Any = None
    paid_convoke_payers: Any = None

    @classmethod
    def from_event_sources(
        cls, *, origin: str, controller: str, logical_object_id: str,
        characteristics: Mapping[str, Any], counters: Mapping[str, int] | None,
        attachments: Sequence[str], attached_to: str | None,
        cast_option: str | None, sources: Sequence[CardInstance],
        source_zones: Mapping[str, str],
        source_characteristics: Mapping[str, Mapping[str, Any]],
        paid_entry_copy: Mapping[str, Any] | None = None,
        multikicker_paid: Mapping[str, Any] | None = None,
        paired_kicker_paid: Mapping[str, Any] | None = None,
        declared_cast_costs: Mapping[str, Any] | None = None,
        putting_player: str | None = None,
        copy_snapshot: Mapping[str, Any] | None = None,
        exiling_controller: str | None = None,
    ) -> ZoneDepartureSnapshot:
        """Adapt the historical engine facade's event facts at their typed boundary."""
        return cls(
            origin=origin, controller=controller, logical_object_id=logical_object_id,
            characteristics=characteristics, counters=counters, copy_snapshot=copy_snapshot,
            attachments=tuple(attachments), attached_to=attached_to, cast_option=cast_option, paid_entry_copy=paid_entry_copy,
            multikicker_paid=multikicker_paid,
            paired_kicker_paid=paired_kicker_paid,
            declared_cast_costs=declared_cast_costs, putting_player=putting_player,
            exiling_controller=exiling_controller,
            trigger_sources=DepartureTriggerSnapshot(
                sources=tuple(sources), source_zones=dict(source_zones),
                source_characteristics=dict(source_characteristics),
            ),
        )


@dataclass(frozen=True, slots=True)
class ZoneMovePlan:
    card: CardInstance
    requested_destination: str
    destination: str
    origin: str
    origin_identity_public: bool
    library_position: str | int | None
    destination_type_line: str
    enter_face: str | None
    prepared_replacement: PreparedZoneChange
    prepared_life_payment: PreparedLifePayment | None
    prospective_battle_protector: str | None
    aura_entry_plan: Any
    manifest_entry: bool = False
    reveal_face_down_departure: bool = False
    cloak_entry: bool = False
    effect_face_down: bool = False
    meld_entry: Any = None
    prospective_aura_characteristics: Mapping[str, Any] | None = None

    @property
    def library_face_down_entry(self) -> bool:
        return self.manifest_entry or self.cloak_entry or self.effect_face_down


def entry_controller(
    state: GameState, explicit: str | None, putting_player: str | None,
) -> str | None:
    """CR 110.2a after native actor validation. V1 recorded actors for events only."""
    if explicit is not None or state.battlefield_entry_player_version != 2:
        return explicit
    return putting_player


def entry_putting_player(host, card, destination, player):
    return ZoneTransitionModel.entry_player(host, card, destination, player)


def batch_putting_players(host, changes, putting_players):
    return ZoneTransitionModel.batch_entry_players(host, changes, putting_players)


def _with_alone_combat_departure_snapshot(
    host: Any,
    card: CardInstance,
    departure: ZoneDepartureSnapshot,
) -> ZoneDepartureSnapshot:
    if card.zone != "battlefield":
        return departure
    from .rules.alone_combat_death_exile import (
        CAPABILITY as ALONE_COMBAT_DEATH_CAPABILITY,
        SNAPSHOT_FIELD as ALONE_COMBAT_DEATH_SNAPSHOT,
        capture_alone_combat_departure,
    )
    from .rules.event_subscriptions import event_has_capability_subscriber

    if not event_has_capability_subscriber(
        host, "creature.dies", ALONE_COMBAT_DEATH_CAPABILITY
    ):
        return departure
    snapshot = capture_alone_combat_departure(host, card).to_dict()
    return replace(
        departure,
        characteristics={
            **dict(departure.characteristics),
            ALONE_COMBAT_DEATH_SNAPSHOT: snapshot,
        },
    )


def capture_simultaneous_departure(
    host: ZoneTransitionHost,
    card: CardInstance,
    *,
    source_snapshot: DepartureTriggerSnapshot,
    putting_player: str | None = None,
) -> tuple[CardInstance, ZoneDepartureSnapshot]:
    captured_card, departure = ZoneTransitionModel.capture(host, card, source_snapshot, putting_player)
    return captured_card, _with_alone_combat_departure_snapshot(host, card, departure)


def capture_simultaneous_departures(host, changes, *, source_snapshot, putting_players, exiling_controllers=None):
    """Retain one read frame until all pre-move facts have been detached."""
    with characteristic_read_frame(host):
        snapshots = ZoneTransitionModel.capture_batch(host, changes, source_snapshot, dict(putting_players or {}))
    result = []
    for card, departure in snapshots:
        updated = _with_alone_combat_departure_snapshot(host, card, departure)
        if exiling_controllers and card.object_id in exiling_controllers:
            updated = replace(updated, exiling_controller=exiling_controllers[card.object_id])
        result.append((card, updated))
    return tuple(result)


def prepare_entry_replacement_for_move(host, card, destination, *, controller, entry_characteristics,
        tapped, entry_pay_life, transition_kind, replacement_selections, prepared_replacement, library_face_down_entry,
        cloaked=False, discard_effect_origin=None):
    return ZoneTransitionModel.prepare_replacement(host, card, destination, {
        "controller": controller,
        "entry_characteristics": entry_characteristics,
        "tapped": tapped,
        "entry_pay_life": entry_pay_life,
        "transition_kind": transition_kind,
        "replacement_selections": replacement_selections,
        "prepared_replacement": prepared_replacement,
        "library_face_down_entry": library_face_down_entry,
        "cloaked": cloaked,
        "discard_effect_origin": discard_effect_origin,
    })


__all__ = [
    "EXILE_ZONE",
    "HIDDEN_ZONES",
    "JOURNAL_REASON_FIELD",
    "LIBRARY_ZONE",
    "PUBLIC_ZONES",
    "ZoneDepartureSnapshot",
    "ZoneMovePlan",
    "ZoneTransitionHost",
]



def prepare_move_entry_characteristics(host, card, enter_face, library_face_down_entry, destination, *, cloaked, meld_entry, type_setting=None):
    return ZoneTransitionModel.entry_characteristics(
        host, card, enter_face, library_face_down_entry, destination, cloaked, meld_entry, type_setting,
    )


def prepare_move_entry_life_payment(host, replacement):
    return ZoneTransitionModel.entry_life(host, replacement)


def synchronize_simultaneous_world_entrants(snapshots):
    """CR 704.5k: simultaneously entering World permanents share one timestamp."""
    world_entrants = [
        card for card, departure in snapshots
        if departure.origin != "battlefield" and card.zone == "battlefield"
        and card.world_supertype_timestamp is not None
    ]
    if len(world_entrants) > 1:
        shared_world_stamp = max(card.world_supertype_timestamp for card in world_entrants)
        for card in world_entrants:
            card.world_supertype_timestamp = shared_world_stamp
