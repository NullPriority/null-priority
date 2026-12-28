from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Protocol, Sequence

from ..cast_timing import type_line_has_card_type
from ..rules.faction_trigger_model import (
    CountFactionDraw, FACTION_DRAW_OBSERVER_FIELD, FACTION_DRAW_RECEIPT_FIELD,
)
from ..rules.opponent_draw_result import (
    ObserveOpponentDraw, OPPONENT_DRAW_OBSERVER_FIELD, OPPONENT_DRAW_RECEIPT_FIELD,
)
from ..rules.opponent_draw_followup import (
    CountDistinctOpponentDraw, DISTINCT_DRAW_OBSERVER, DISTINCT_DRAW_RECEIPT,
    DistinctOpponentDrawReceipt, distinct_draw_runtime_dependencies,
)
from ..model import CardInstance, GameState
from ..next_draw_replacement_model import ResolvedNextDrawReplacement
from ..player_result_events import CardDrawEvent, dispatch_card_draw_event
from ..replacement.operations import (
    EXILE_TURN_PLAY_DRAW_RESULT,
    LINKED_EXILE_TURN_PLAY_DRAW_RESULT,
    WIN_INSTEAD_OF_EMPTY_DRAW,
)
from ..turn_history_model import DRAWN_HAND_CARD_EVENT
from ..zone_trigger_events import ZoneTransitionKind
from .captured_hand import CaptureDrawnHandCard
from .model import (
    DRAW_LIBRARY_CHOICE_EVENT,
    DiscardDrawnCardUnlessType,
    DrawLibraryChoiceOccurrence,
    DrawError,
    DrawEventResolution,
    PreparedDrawEvent,
    QueuedDraw,
    RevealDrawnCard,
    RevealDrawnCardBySource,
    validate_prepared_draw,
)
from .miracle_model import MiracleDrawOpportunity, MIRACLE_TRIGGER_EVENT

if TYPE_CHECKING:
    from ..semantic_runtime.intents import WinGameIntent


_DREDGE_KIND = "dredge"
_DREDGE_REASON_PREFIX = "Dredge "
_LIBRARY_ZONE = "library"
_REASON_FIELD = "reason"


class DrawCommitHost(Protocol):
    """Narrow mutation port owned by the canonical draw transaction."""

    state: GameState

    def apnap_order(self) -> list[str]: ...

    def player_outcome_intent(self, intent: WinGameIntent) -> None: ...

    def card_record(self, card: CardInstance) -> Any: ...

    def _record_turn_history(self, kind: str, **facts: Any) -> None: ...

    def _type_parts(
        self, type_line: str
    ) -> tuple[set[str], set[str], set[str]]: ...

    def move_card(
        self,
        object_id: str,
        destination: str,
        **kwargs: Any,
    ) -> CardInstance: ...

    def _move_cards_simultaneously(
        self,
        changes: Sequence[tuple[str, str]],
        *,
        reason: str,
        log: bool = False,
    ) -> list[CardInstance]: ...

    def _log(self, actor: str | None, code: str, message: str, details: Any, **kwargs: Any) -> Any: ...

    def _dispatch_semantic_event(
        self,
        event: str,
        context: dict[str, Any],
        **kwargs: Any,
    ) -> Any: ...


@dataclass(frozen=True, slots=True)
class DrawCommitResult:
    """Canonical outcome of one replacement-resolved draw event."""

    kind: str
    player: str
    moved_object_ids: tuple[str, ...] = ()
    drawn_object_id: str | None = None
    result_draws: tuple[QueuedDraw, ...] = ()
    discard_followup: QueuedDraw | None = None
    scheduled_result: ResolvedNextDrawReplacement | None = None
    library_choice: DrawLibraryChoiceOccurrence | None = None

    def __post_init__(self) -> None:
        if self.kind not in {
            "draw",
            EXILE_TURN_PLAY_DRAW_RESULT,
            LINKED_EXILE_TURN_PLAY_DRAW_RESULT,
            WIN_INSTEAD_OF_EMPTY_DRAW,
            "empty",
            "prevented",
            "prohibited",
            "result_draws",
            "discard_or_mill",
            "scheduled_result",
            "library_choice",
            _DREDGE_KIND,
        }:
            raise DrawError(f"Unsupported committed draw result {self.kind!r}")
        if type(self.player) is not str or not self.player:
            raise DrawError("Committed draw result requires a player")
        if any(
            type(value) is not str or not value
            for value in self.moved_object_ids
        ):
            raise DrawError("Committed draw object IDs must be nonempty strings")
        if self.kind == "draw":
            if (
                self.drawn_object_id is None
                or self.moved_object_ids != (self.drawn_object_id,)
            ):
                raise DrawError("An ordinary draw must identify its drawn object")
        elif self.drawn_object_id is not None:
            raise DrawError("Only an ordinary draw identifies a drawn object")
        if self.kind == "result_draws":
            if not self.result_draws:
                raise DrawError("A result-draw outcome requires queued draws")
        elif self.result_draws:
            raise DrawError("Only a result-draw outcome carries queued draws")
        if self.kind == "scheduled_result":
            if not isinstance(self.scheduled_result, ResolvedNextDrawReplacement) or self.scheduled_result.controller != self.player:
                raise DrawError("The draw replacement outcome requires its exact consumed grant")
        elif self.scheduled_result is not None:
            raise DrawError("Only a scheduled draw outcome may carry a consumed grant")
        if self.kind == "library_choice":
            if not isinstance(self.library_choice, DrawLibraryChoiceOccurrence) or self.library_choice.seat != self.player:
                raise DrawError("Library-choice outcome requires its committed draw occurrence")
        elif self.library_choice is not None:
            raise DrawError("Only a library-choice outcome carries its draw occurrence")
        if self.kind == "discard_or_mill":
            if (
                not isinstance(self.discard_followup, QueuedDraw)
                or self.discard_followup.player != self.player
                or self.discard_followup.count != 1
            ):
                raise DrawError("A discard replacement requires one sealed follow-up draw")
        elif self.discard_followup is not None:
            raise DrawError("Only a discard replacement seals a follow-up draw")


    @property
    def has_followup(self) -> bool:
        return (
            bool(self.result_draws) or self.discard_followup is not None
            or self.scheduled_result is not None or self.library_choice is not None
        )


def _require_current_request(
    host: DrawCommitHost,
    prepared: PreparedDrawEvent,
) -> None:
    request = prepared.request
    if request.player not in host.state.players:
        raise DrawError("Draw player is no longer present")
    if len(host.state.players[request.player].zones[_LIBRARY_ZONE]) != request.library_size:
        raise DrawError("Draw library size changed before commit")


def begin_faction_draw(item):
    observer = CountFactionDraw(item.ref, item.controller)
    if FACTION_DRAW_RECEIPT_FIELD in item.context:
        raise ValueError("The resolving faction draw was already started")
    item.context[FACTION_DRAW_RECEIPT_FIELD] = {
        **observer.to_dict(), "schema_version": 1, "count": 0,
    }
    return {
        "op": "draw_each_player", "scope": "controller_opponents", "count": 1,
        "private": True, FACTION_DRAW_OBSERVER_FIELD: observer.to_dict(),
    }


def _receipt_count(item, observer):
    receipt = item.context.get(FACTION_DRAW_RECEIPT_FIELD)
    identity = {**observer.to_dict(), "schema_version": 1}
    if (
        not isinstance(receipt, Mapping) or set(receipt) != {*identity, "count"}
        or type(receipt["schema_version"]) is not int
        or any(receipt[key] != value for key, value in identity.items())
        or type(receipt["count"]) is not int or receipt["count"] < 0
        or item.ref != observer.stack_ref or item.controller != observer.controller
        or item.kind != "triggered_ability" or item.context.get("currently_resolving") is not True
    ):
        raise ValueError("The faction draw receipt does not match its resolving instruction")
    return receipt["count"]


def record_faction_draw(state, observer):
    item = next((item for item in state.stack if item.ref == observer.stack_ref), None)
    if item is None:
        raise ValueError("The originating faction draw no longer exists")
    count = _receipt_count(item, observer)
    item.context[FACTION_DRAW_RECEIPT_FIELD] = {
        **item.context[FACTION_DRAW_RECEIPT_FIELD], "count": count + 1,
    }


def faction_draw_reward(item):
    count = _receipt_count(item, CountFactionDraw(item.ref, item.controller))
    del item.context[FACTION_DRAW_RECEIPT_FIELD]
    if count == 0:
        return None
    return {"op": "draw", "player": item.controller, "count": count, "private": True}


def _opponent_draw_receipt(item, observer):
    receipt = item.context.get(OPPONENT_DRAW_RECEIPT_FIELD)
    identity = {**observer.to_dict(), "schema_version": 1}
    if (
        not isinstance(receipt, Mapping) or set(receipt) != {*identity, "players"}
        or type(receipt["schema_version"]) is not int
        or any(receipt[key] != value for key, value in identity.items())
        or item.ref != observer.stack_ref or item.controller != observer.controller
        or item.kind not in {"spell", "spell_copy"} or item.context.get("currently_resolving") is not True
    ):
        raise ValueError("The opponent draw receipt lost its originating instruction")
    players = receipt["players"]
    if (
        not isinstance(players, (tuple, list))
        or any(type(player) is not str or not player or player == observer.controller for player in players)
        or list(players) != sorted(set(players))
    ):
        raise ValueError("The opponent draw receipt requires distinct ordered opponents")
    return players


def begin_opponent_draw(item):
    observer = ObserveOpponentDraw(item.ref, item.controller)
    if OPPONENT_DRAW_RECEIPT_FIELD in item.context:
        raise ValueError("The opponent draw result was already started")
    item.context[OPPONENT_DRAW_RECEIPT_FIELD] = {
        **observer.to_dict(), "schema_version": 1, "players": [],
    }
    return {"op": "draw_each_player", "scope": "controller_opponents", "count": 1,
            "private": True, OPPONENT_DRAW_OBSERVER_FIELD: observer.to_dict()}


def record_opponent_draw(state, observer, player):
    item = next((item for item in state.stack if item.ref == observer.stack_ref), None)
    if item is None or player not in state.players:
        raise ValueError("The actual draw lost its resolving spell or drawing player")
    players = _opponent_draw_receipt(item, observer)
    if player != observer.controller and player not in players:
        item.context[OPPONENT_DRAW_RECEIPT_FIELD] = {
            **item.context[OPPONENT_DRAW_RECEIPT_FIELD], "players": sorted((*players, player)),
        }


def opponent_draw_reward(item):
    players = _opponent_draw_receipt(item, ObserveOpponentDraw(item.ref, item.controller))
    del item.context[OPPONENT_DRAW_RECEIPT_FIELD]
    if players:
        return {"op": "draw", "player": item.controller, "count": len(players), "private": True}
    return None


def _distinct_draw_receipt(item, observer):
    from ..native_rules import native

    if not native.distinct_draw_matches_resolving_item(item, observer):
        raise DrawError("The observed draw receipt does not match its resolving instruction")
    try:
        return DistinctOpponentDrawReceipt.from_dict(item.context.get(DISTINCT_DRAW_RECEIPT), observer)
    except ValueError as exc:
        raise DrawError(str(exc)) from exc


def prepare_distinct_draw_followup(host, item, effect, instruction_pointer):
    """Start or conclude the two phases of a sealed, resolving spell."""
    program = host.semantics.get(item.semantic_key) if item.semantic_key else None
    if (
        program is None or program.trust_level != "trusted" or item.kind != "spell"
        or item.context.get("currently_resolving") is not True or item.targets
        or not distinct_draw_runtime_dependencies(program)
        or type(effect.get("schema_version")) is not int
        or effect != program.effects[0 if instruction_pointer == 0 else 1]
    ):
        raise DrawError("An opponent draw follow-up requires its original resolving spell")
    observer = CountDistinctOpponentDraw(item.ref, item.controller)
    if instruction_pointer == 0:
        if DISTINCT_DRAW_RECEIPT in item.context:
            raise DrawError("The opponent draw instruction was already started")
        opponents = tuple(sorted(seat for seat in host.apnap_order() if seat != item.controller))
        item.context[DISTINCT_DRAW_RECEIPT] = DistinctOpponentDrawReceipt(observer, opponents).to_dict()
        return {
            "op": "draw_each_player", "scope": "controller_opponents", "count": 1,
            "private": True, DISTINCT_DRAW_OBSERVER: observer.to_dict(),
        }
    receipt = _distinct_draw_receipt(item, observer)
    del item.context[DISTINCT_DRAW_RECEIPT]
    if receipt.drawers:
        return {"op": "draw", "player": item.controller, "count": len(receipt.drawers), "private": True}
    return None


def prepare_selected_draw_life_resolution(host, item, effect):
    from ..native_rules import native
    from ..rules.event_optional_draw_shapes import (
        EVENT_OPTIONAL_DRAW_FIELD, TABLE_DRAW_LIFE_VERSION,
        table_draw_life_runtime_dependencies,
    )
    from ..rules.public_life_gain_scopes import PUBLIC_LIFE_GAIN_FIELD, SELECTED_PUBLIC_LIFE_GAIN_VERSION
    from ..target_cardinality import ordered_selected_players

    program = host.semantics.get(item.semantic_key) if item.semantic_key else None
    if (program is None or not host.semantic_program_is_current_trusted(program)
            or not native.selected_draw_item_is_resolving_activation(item)
            or not table_draw_life_runtime_dependencies(program)):
        raise DrawError("Selected draw life requires the registered source's resolving activation")
    amount = native.validate_selected_draw_life_offer(program.effects[0], False)
    if effect.get(EVENT_OPTIONAL_DRAW_FIELD) == TABLE_DRAW_LIFE_VERSION:
        return native.selected_draw_offer_binding(effect, item.controller, amount)
    phase = native.selected_draw_life_phase(effect, amount)
    observer = CountDistinctOpponentDraw(item.ref, item.controller, selected=True)
    if phase == "draw":
        if DISTINCT_DRAW_RECEIPT in item.context:
            raise DrawError("The selected draw result was already started")
        players = ordered_selected_players(effect["players"], host.apnap_order())
        if not players:
            return None
        item.context[DISTINCT_DRAW_RECEIPT] = DistinctOpponentDrawReceipt(observer, tuple(sorted(players))).to_dict()
        return {"op": "draw_each_player", "players": players, "count": 1, "private": True,
                DISTINCT_DRAW_OBSERVER: observer.to_dict()}
    receipt = _distinct_draw_receipt(item, observer)
    del item.context[DISTINCT_DRAW_RECEIPT]
    players = tuple(native.actual_drawers_in_apnap(host.apnap_order(), set(receipt.drawers)))
    if not players:
        return None
    return {"op": "life", "players": players, "delta": amount,
            PUBLIC_LIFE_GAIN_FIELD: SELECTED_PUBLIC_LIFE_GAIN_VERSION}


def record_distinct_opponent_draw(state, observer, drawer):
    item = next((item for item in state.stack if item.ref == observer.stack_ref), None)
    if item is None:
        raise DrawError("The originating opponent draw spell no longer exists")
    receipt = _distinct_draw_receipt(item, observer)
    observed = receipt.with_drawer(drawer)
    if observed is not receipt:
        item.context[DISTINCT_DRAW_RECEIPT] = observed.to_dict()


def _record_draw(
    host: DrawCommitHost,
    prepared: PreparedDrawEvent,
    object_id: str,
    *,
    held_face_down: bool = False,
) -> None:
    resolution = prepared.resolution
    if resolution is None:
        raise DrawError("A pending draw cannot be recorded")
    player = host.state.players[resolution.player]
    card = host.state.cards[object_id]
    turn_key = str(host.state.turn_sequence)
    draw_tracker = player.stats.setdefault("cards_drawn_by_turn", {})
    before_count = int(draw_tracker.get(turn_key, 0))
    draw_tracker[turn_key] = before_count + 1
    in_own_draw_step = bool(
        host.state.active_player == resolution.player
        and (host.state.phase, host.state.step) == ("beginning", "draw")
    )
    draw_step_tracker = player.stats.setdefault(
        "cards_drawn_in_draw_step_by_turn", {}
    )
    before_draw_step_count = (
        int(draw_step_tracker.get(turn_key, 0)) if in_own_draw_step else 0
    )
    if in_own_draw_step:
        draw_step_tracker[turn_key] = before_draw_step_count + 1
        host.state.record_additional_beginning_draw()
    if getattr(getattr(host.state, "turn_history", None), "draw_identity_history_version", None) == 1:
        host._record_turn_history(
            DRAWN_HAND_CARD_EVENT, actor=resolution.player, object_incarnation=card.logical_object_id,
        )
    player.draw_history.append(
        {
            "turn_sequence": host.state.turn_sequence,
            "card": card.printed_name,
            "object": card.ref,
            _REASON_FIELD: resolution.reason,
        }
    )
    host._log(
        resolution.player,
        "card.draw",
        f"{resolution.player} drew 1 card(s).",
        {"count": 1, _REASON_FIELD: resolution.reason},
        changed_players=[resolution.player],
    )
    host._log(
        resolution.player,
        "card.draw.private",
        f"{resolution.player} drew {card.printed_name}.",
        {
            "objects": [card.ref],
            "cards": [card.printed_name],
            _REASON_FIELD: resolution.reason,
        },
        visibility=["analyst"] if held_face_down else [resolution.player, "analyst"],
        importance=0 if resolution.private else 1,
        changed_objects=[object_id],
        changed_players=[resolution.player],
    )
    dispatch_card_draw_event(
        host,
        CardDrawEvent(
            player=resolution.player,
            draw_ordinal=before_count + 1,
            in_own_draw_step=in_own_draw_step,
            draw_step_ordinal=(
                before_draw_step_count + 1 if in_own_draw_step else None
            ),
        ),
    )


def _drawn_card_type_line(host: DrawCommitHost, card: CardInstance) -> str:
    record = host.card_record(card)
    if record is None:
        raise DrawError(
            "A drawn-card post-action requires pinned card characteristics"
        )
    return (
        str(record.faces[0].get("type_line") or "")
        if record.faces
        else str(record.type_line)
    )


def _apply_source_linked_reveals(
    host: DrawCommitHost,
    prepared: PreparedDrawEvent,
    card: CardInstance,
    type_line: str,
    *,
    defer_reveal: bool = False,
) -> list[tuple[str, dict[str, Any]]]:
    """Apply CR 121.9 reveals before the drawn card enters its hand.

    When ``defer_reveal`` is true (CR 121.8), validates every source link
    immediately and returns the semantic events to defer until the enclosing
    cast or activation completes.
    """

    resolution = prepared.resolution
    if resolution is None:
        raise DrawError("A pending draw has no reveal-as-drawn actions")
    deferred_events: list[tuple[str, dict[str, Any]]] = []
    for action in resolution.post_draw_actions:
        if not isinstance(action, RevealDrawnCardBySource):
            continue
        source = host.state.cards.get(action.source_object_id)
        if (
            source is None
            or source.ref != action.source_ref
            or source.logical_object_id != action.source_logical_object_id
            or source.zone_change_counter
            != action.source_zone_change_counter
            or source.zone != "battlefield"
            or source.phased_out
        ):
            raise DrawError(
                "The source-linked draw reveal changed before commit"
            )
        card_types, subtypes, supertypes = host._type_parts(type_line)
        event_context = {
            "player": resolution.player,
            "object": card.ref,
            "source": source.ref,
            "reveal_source_object_id": source.object_id,
            "reveal_source_logical_object_id": (
                source.logical_object_id
            ),
            "revealed_card_types": sorted(card_types),
            "revealed_card_subtypes": sorted(subtypes),
            "revealed_card_supertypes": sorted(supertypes),
            _REASON_FIELD: resolution.reason,
        }
        if defer_reveal:
            deferred_events.append(("card.draw.revealed_by_source", event_context))
            continue
        card.revealed_to = sorted(host.state.players)
        host._log(
            resolution.player,
            "card.draw.reveal",
            f"{resolution.player} revealed {card.printed_name}.",
            {
                "object": card.ref,
                "card": card.printed_name,
                "source": source.ref,
                _REASON_FIELD: resolution.reason,
            },
            importance=2,
            changed_objects=[card.object_id, source.object_id],
            changed_players=[resolution.player],
        )
        host._dispatch_semantic_event(
            "card.draw.revealed_by_source",
            event_context,
        )
    return deferred_events


def _apply_drawn_card_actions(
    host: DrawCommitHost,
    prepared: PreparedDrawEvent,
    object_id: str,
    type_line: str,
    *,
    defer_reveal: bool = False,
) -> None:
    """Apply ordered CR 121.6c actions to the exact drawn object."""

    resolution = prepared.resolution
    if resolution is None:
        raise DrawError("A pending draw has no post-draw actions")
    for action in resolution.post_draw_actions:
        from .model import CountControllerDraw
        if isinstance(action, CountControllerDraw):
            from ..rules.variable_private_draw import record_draw
            try:
                record_draw(host.state, action, resolution.player)
            except ValueError as exc:
                raise DrawError(str(exc)) from exc
            continue
        if isinstance(action, CountFactionDraw):
            try:
                record_faction_draw(host.state, action)
            except ValueError as exc:
                raise DrawError(str(exc)) from exc
            continue
        if isinstance(action, ObserveOpponentDraw):
            try:
                record_opponent_draw(host.state, action, resolution.player)
            except ValueError as exc:
                raise DrawError(str(exc)) from exc
            continue
        if isinstance(action, CountDistinctOpponentDraw):
            record_distinct_opponent_draw(host.state, action, resolution.player)
            continue
        current = host.state.cards.get(object_id)
        if current is None or current.zone != "hand":
            raise DrawError(
                "The specifically drawn card left its hand before its "
                "post-draw actions completed"
            )
        if isinstance(action, RevealDrawnCard):
            if defer_reveal:
                continue
            current.revealed_to = sorted(host.state.players)
            host._log(
                resolution.player,
                "card.draw.reveal",
                f"{resolution.player} revealed {current.printed_name}.",
                {
                    "object": current.ref,
                    "card": current.printed_name,
                    _REASON_FIELD: resolution.reason,
                },
                importance=2,
                changed_objects=[object_id],
                changed_players=[resolution.player],
            )
            continue
        if isinstance(action, RevealDrawnCardBySource):
            # CR 121.9 actions were applied before the card entered the hand.
            continue
        if isinstance(action, CaptureDrawnHandCard):
            from .captured_hand_casting import capture_drawn_hand_card

            capture_drawn_hand_card(host, actor=resolution.player, card=current, action=action)
            continue
        if isinstance(action, DiscardDrawnCardUnlessType):
            if type_line_has_card_type(type_line, action.card_type):
                continue
            host.move_card(
                object_id,
                "graveyard",
                reason="discard specifically drawn nonland card",
                semantic_events=True,
                transition_kind=ZoneTransitionKind.DISCARD,
            )
            host._log(
                resolution.player,
                "card.draw.discard",
                (
                    f"{resolution.player} discarded the specifically "
                    f"drawn {current.printed_name}."
                ),
                {
                    "object": current.ref,
                    "card": current.printed_name,
                    _REASON_FIELD: resolution.reason,
                },
                importance=2,
                changed_objects=[object_id],
                changed_players=[resolution.player],
            )
            continue
        raise DrawError("Unsupported drawn-card post-action")


def consume_prevented_empty_draws(state, seats: Sequence[str]) -> None:
    """Expire attempts already examined at a state-based loss check."""
    for seat in seats:
        player = state.players[seat]
        if player.attempted_empty_draw:
            player.attempted_empty_draw = False


def _commit_ordinary_draw(
    host: DrawCommitHost,
    prepared: PreparedDrawEvent,
    *,
    miracle: MiracleDrawOpportunity | None = None,
) -> DrawCommitResult:
    resolution = prepared.resolution
    if resolution is None:
        raise DrawError("A pending draw cannot commit")
    player = host.state.players[resolution.player]
    if not player.zones[_LIBRARY_ZONE]:
        player.attempted_empty_draw = True
        host._log(
            resolution.player,
            "card.draw.empty",
            f"{resolution.player} attempted to draw from an empty library.",
            {_REASON_FIELD: resolution.reason},
            importance=2,
            changed_players=[resolution.player],
        )
        return DrawCommitResult(
            kind="empty",
            player=resolution.player,
        )
    from ..rules.casting.commit import (
        active_process_draw_hold,
        hold_drawn_card_for_active_process,
    )

    from ..semantic_runtime.draw_library_reverse_river_runtime import river_song_draw_index

    draw_index = river_song_draw_index(host, resolution.player, reason=resolution.reason)
    object_id = player.zones[_LIBRARY_ZONE][draw_index]
    card = host.state.cards[object_id]
    type_line = (
        _drawn_card_type_line(host, card)
        if resolution.post_draw_actions
        else ""
    )
    hold_active = active_process_draw_hold() is not None
    deferred_semantic_events = _apply_source_linked_reveals(
        host,
        prepared,
        card,
        type_line,
        defer_reveal=hold_active,
    )
    source_linked_reveal = any(
        isinstance(action, RevealDrawnCardBySource)
        for action in resolution.post_draw_actions
    )
    post_draw_reveal = any(
        isinstance(action, RevealDrawnCard)
        for action in resolution.post_draw_actions
    )
    if miracle is not None and not hold_active:
        card.revealed_to = sorted(host.state.players)
        host._log(
            resolution.player, "card.draw.reveal", f"{resolution.player} revealed {card.printed_name}.",
            {"object": card.ref, "card": card.printed_name, "source": card.ref, "reason": "Miracle"},
            importance=2, changed_objects=[card.object_id], changed_players=[resolution.player],
        )
    host.move_card(
        object_id,
        "hand",
        reason=resolution.reason,
        log=False,
        reveal_to=(
            None
            if hold_active
            else (
                sorted(host.state.players)
                if source_linked_reveal or miracle is not None
                else None
            )
        ),
    )
    if hold_active:
        if miracle is not None:
            deferred_semantic_events.append((
                MIRACLE_TRIGGER_EVENT.removesuffix(".self"),
                {
                    "card": card.ref,
                    "player": resolution.player,
                    "miracle_opportunity": miracle.to_dict(),
                },
            ))
        hold_drawn_card_for_active_process(
            host,
            resolution.player,
            card,
            reveal_requested=bool(
                source_linked_reveal or miracle is not None or post_draw_reveal
            ),
            deferred_semantic_events=deferred_semantic_events,
        )
    if miracle is not None and not hold_active:
        # CR121.9's reveal occurs before movement. The normalized linked event
        # captures the resulting hand incarnation before ordinary draw triggers.
        # Its ongoing disclosure is derived from the original trigger's live
        # presence, independently of other revealed_to sources and known_to.
        card.revealed_to = sorted(host.state.players) if source_linked_reveal else []
        host._dispatch_semantic_event(
            MIRACLE_TRIGGER_EVENT.removesuffix(".self"),
            {"card": card.ref, "player": resolution.player, "miracle_opportunity": miracle.to_dict()},
        )
    _record_draw(host, prepared, object_id, held_face_down=hold_active)
    _apply_drawn_card_actions(
        host,
        prepared,
        object_id,
        type_line,
        defer_reveal=hold_active,
    )
    return DrawCommitResult(
        kind="draw",
        player=resolution.player,
        moved_object_ids=(object_id,),
        drawn_object_id=object_id,
    )


def _commit_dredge(
    host: DrawCommitHost,
    prepared: PreparedDrawEvent,
    *,
    mill_replacement_selections=(),
) -> DrawCommitResult:
    resolution = prepared.resolution
    if resolution is None or resolution.kind != _DREDGE_KIND:
        raise DrawError("Dredge commit requires a closed Dredge result")
    object_id = resolution.dredge_source_object_id
    source_ref = resolution.dredge_source_ref
    incarnation = resolution.dredge_source_zone_change_counter
    mill_count = resolution.dredge_mill_count
    if (
        object_id is None
        or source_ref is None
        or incarnation is None
        or mill_count is None
    ):
        raise DrawError("Dredge result is missing source data")
    source = host.state.cards.get(object_id)
    if (
        source is None
        or source.ref != source_ref
        or source.owner != resolution.player
        or source.zone != "graveyard"
        or source.zone_change_counter != incarnation
    ):
        raise DrawError("Dredge source changed before commit")
    library = host.state.players[resolution.player].zones[_LIBRARY_ZONE]
    if len(library) < mill_count:
        raise DrawError("Dredge library became too small before commit")
    from ..milling import MillRequest, mill_cards
    from ..semantic_runtime.mill_replacements import collect_mill_amount_replacements

    reason = f"{_DREDGE_REASON_PREFIX}{mill_count}"
    if mill_replacement_selections or collect_mill_amount_replacements(host, (resolution.player,)):
        result = mill_cards(
            host, MillRequest(resolution.player, resolution.player, mill_count, reason),
            replacement_selections=mill_replacement_selections,
        )
        milled_ids = tuple(card.identity.object_id for card in result.cards)
    else:
        # Keep the original no-quantity-replacement draw event and replay projection.
        milled_ids = tuple(reversed(library[-mill_count:]))
        host._move_cards_simultaneously(
            tuple((milled_id, "graveyard") for milled_id in milled_ids), reason=reason, log=False,
        )
    host.move_card(
        source.object_id,
        "hand",
        reason=f"{_DREDGE_REASON_PREFIX}{mill_count}",
        semantic_events=True,
    )
    host._log(
        resolution.player,
        "draw.replaced.dredge",
        (
            f"{resolution.player} replaced a draw by milling {len(milled_ids)} "
            f"and returning {source.ref}."
        ),
        {
            "player": resolution.player,
            "card": source.ref,
            "mill": len(milled_ids),
            "objects": [host.state.cards[value].ref for value in milled_ids],
            _REASON_FIELD: resolution.reason,
        },
        visibility=[resolution.player, "analyst"],
        importance=2,
        changed_objects=[source.object_id, *milled_ids],
        changed_players=[resolution.player],
    )
    return DrawCommitResult(
        kind=_DREDGE_KIND,
        player=resolution.player,
        moved_object_ids=(source.object_id,),
    )


def _commit_library_choice_event(host, prepared, resolution):
    from ..replacement.operations import ReplaceDrawWithLibraryChoice

    request = prepared.request
    effect_id = resolution.library_choice_effect_id
    producers = tuple(effect for effect in prepared.effects if effect.effect_id == effect_id)
    if (
        len(producers) != 1 or len(producers[0].operations) != 1
        or type(producers[0].operations[0]) is not ReplaceDrawWithLibraryChoice
        or effect_id not in prepared.event.applied_effects
    ):
        raise DrawError("The library choice lost its selected draw replacement")
    # The applied producer owns the policy. The player chooses only the category.
    order = producers[0].operations[0].remainder_order
    details = {"draw_event_id": request.event_id, "effect_id": effect_id, "library_size": request.library_size}
    if order == "random":
        details["remainder_order"] = order
    host._log(
        resolution.player, DRAW_LIBRARY_CHOICE_EVENT,
        "A library category choice replaced this draw.",
        details,
        importance=1, changed_players=[resolution.player],
    )
    occurrence = DrawLibraryChoiceOccurrence(
        resolution.player, request.event_id, effect_id, request.library_size, host.state.event_sequence, order,
    )
    return DrawCommitResult(kind="library_choice", player=resolution.player, library_choice=occurrence)


def _commit_opposing_draw(host, prepared, resolution):
    from ..continuous_effect_model import ContinuousObjectIdentity
    from ..linked_ability_exile_state import exile_opposing_draw_top
    from ..replacement.operations import LinkedExileDrawInsteadOfDraw
    from ..semantic_runtime.draw_replacements import collect_draw_replacement_effects

    operation = LinkedExileDrawInsteadOfDraw(
        source_object_id=resolution.linked_exile_source_object_id,
        source_logical_object_id=resolution.linked_exile_source_logical_object_id,
        ability_pair=resolution.linked_exile_ability_pair,
    )
    selected = [effect for effect in prepared.effects if effect.operations == (operation,)
                and effect.effect_id in prepared.event.applied_effects]
    if (len(selected) != 1 or selected[0] not in collect_draw_replacement_effects(host, resolution.player)):
        raise DrawError("The selected opposing draw replacement is no longer current")
    _, separator, opponent = selected[0].effect_id.rpartition(":opponent:")
    if not separator or not opponent:
        raise DrawError("The selected draw replacement lost its opponent")
    moved = exile_opposing_draw_top(
        host, owner=opponent, player=resolution.player,
        source=ContinuousObjectIdentity(operation.source_object_id, operation.source_logical_object_id),
        ability_pair=operation.ability_pair, reason=f"Draw replacement for {resolution.reason}",
    )
    host._log(
        resolution.player, "card.draw.replaced.opposing_exile",
        f"{resolution.player} replaced a draw using {opponent}'s library.",
        {"opponent": opponent, "count": len(moved)}, importance=1, changed_players=[resolution.player, opponent],
    )
    return DrawCommitResult(kind=LINKED_EXILE_TURN_PLAY_DRAW_RESULT, player=resolution.player, moved_object_ids=moved)


def _commit_empty_draw_win(host: DrawCommitHost, resolution: DrawEventResolution) -> DrawCommitResult:
    from ..semantic_runtime.intents import WinGameIntent

    host._log(
        resolution.player, "card.draw.replaced.win_game",
        "An empty-library draw was replaced with a game-win instruction.",
        {_REASON_FIELD: resolution.reason}, importance=2, changed_players=[resolution.player],
    )
    host.player_outcome_intent(WinGameIntent(actor=resolution.player, player=resolution.player))
    return DrawCommitResult(kind=WIN_INSTEAD_OF_EMPTY_DRAW, player=resolution.player)


def commit_prepared_draw_result(
    host: DrawCommitHost,
    prepared: PreparedDrawEvent,
    *,
    miracle: MiracleDrawOpportunity | None = None,
    mill_replacement_selections=(),
) -> DrawCommitResult:
    """Validate and commit exactly one replacement-resolved draw event."""

    validate_prepared_draw(prepared, apnap_order=host.apnap_order())
    _require_current_request(host, prepared)
    resolution = prepared.resolution
    if resolution is None:
        raise DrawError("A pending draw cannot commit")
    if miracle is not None:
        from .miracle_discovery import discover_miracle_draw
        if (not isinstance(miracle, MiracleDrawOpportunity) or resolution.kind != "draw"
                or discover_miracle_draw(host, player=resolution.player,
                                         event_id=prepared.request.event_id) != miracle):
            raise DrawError("Miracle reveal lost its complete current draw opportunity")
    if resolution.kind == "draw":
        return _commit_ordinary_draw(host, prepared, miracle=miracle)
    if resolution.kind == WIN_INSTEAD_OF_EMPTY_DRAW:
        return _commit_empty_draw_win(host, resolution)
    if resolution.kind == EXILE_TURN_PLAY_DRAW_RESULT:
        from ..impulse_access import ImpulseAccessRequest, resolve_fixed_impulse_access
        from ..impulse_access_model import ImpulseAccessDuration

        resolve_fixed_impulse_access(host, ImpulseAccessRequest(
            actor=resolution.player, player=resolution.player, count=2,
            duration=ImpulseAccessDuration.END_OF_TURN, reason=f"Draw replacement for {resolution.reason}",
        ))
        return DrawCommitResult(kind=EXILE_TURN_PLAY_DRAW_RESULT, player=resolution.player)
    if resolution.kind == LINKED_EXILE_TURN_PLAY_DRAW_RESULT:
        from ..continuous_effect_model import ContinuousObjectIdentity
        from ..linked_ability_exile_state import exile_for_linked_ability
        from ..rules.linked_exile_play import is_opposing_draw_pair

        if is_opposing_draw_pair(resolution.linked_exile_ability_pair):
            return _commit_opposing_draw(host, prepared, resolution)
        library = host.state.players[resolution.player].zones[_LIBRARY_ZONE]
        if not library:
            host._log(
                resolution.player,
                "card.draw.replaced.linked_exile_empty",
                f"{resolution.player}'s draw was replaced with exiling nothing.",
                {_REASON_FIELD: resolution.reason},
                importance=1,
                changed_players=[resolution.player],
            )
            return DrawCommitResult(kind=LINKED_EXILE_TURN_PLAY_DRAW_RESULT, player=resolution.player)
        card = host.state.cards[library[-1]]
        source = ContinuousObjectIdentity(
            resolution.linked_exile_source_object_id,
            resolution.linked_exile_source_logical_object_id,
        )
        moved = exile_for_linked_ability(
            host,
            card=card,
            source=source,
            ability_pair=resolution.linked_exile_ability_pair,
            reason=f"Draw replacement for {resolution.reason}",
        )
        moved_ids: tuple[str, ...] = ()
        if card.zone == "exile" and not card.face_down:
            card.annotations["linked_exile_draw_turn"] = {
                "player": resolution.player,
                "turn_sequence": host.state.turn_sequence,
                "exiled_logical_object_id": card.logical_object_id,
            }
            moved_ids = (card.object_id,)
        elif moved:
            moved_ids = (card.object_id,)
        host._log(
            resolution.player,
            "card.draw.replaced.linked_exile",
            f"{resolution.player} exiled a card instead of drawing.",
            {_REASON_FIELD: resolution.reason, "card_ref": card.ref},
            importance=1,
            changed_players=[resolution.player],
        )
        return DrawCommitResult(
            kind=LINKED_EXILE_TURN_PLAY_DRAW_RESULT,
            player=resolution.player,
            moved_object_ids=moved_ids,
        )
    if resolution.kind == "prevented":
        host._log(
            resolution.player,
            "card.draw.prevented",
            f"{resolution.player}'s draw was prevented.",
            {_REASON_FIELD: resolution.reason},
            importance=1,
            changed_players=[resolution.player],
        )
        return DrawCommitResult(
            kind="prevented",
            player=resolution.player,
        )
    if resolution.kind == "prohibited":
        host._log(
            resolution.player,
            "card.draw.prohibited",
            f"{resolution.player} could not draw a card.",
            {
                _REASON_FIELD: resolution.reason,
                "prohibitions": list(resolution.prohibition_ids),
            },
            importance=1,
            changed_players=[resolution.player],
        )
        return DrawCommitResult(
            kind="prohibited",
            player=resolution.player,
        )
    if resolution.kind == "result_draws":
        host._log(
            resolution.player,
            "card.draw.replaced.result_draws",
            f"{resolution.player}'s draw was replaced with another draw instruction.",
            {
                _REASON_FIELD: resolution.reason,
                "counts": [draw.count for draw in resolution.result_draws],
            },
            importance=1,
            changed_players=[resolution.player],
        )
        return DrawCommitResult(
            kind="result_draws",
            player=resolution.player,
            result_draws=resolution.result_draws,
        )
    if resolution.kind == "library_choice":
        return _commit_library_choice_event(host, prepared, resolution)
    if resolution.kind == "scheduled_result":
        from .scheduled_draw_coordination import SCHEDULED_DRAW_EVENT
        from .scheduled_draw_results import consume_scheduled_draw_result

        grant = consume_scheduled_draw_result(host.state, prepared, apnap_order=host.apnap_order())
        host._log(
            resolution.player, SCHEDULED_DRAW_EVENT,
            "A scheduled result replaced this draw.",
            {
                "player": resolution.player, "grant": grant.effect_id, "source": grant.source_ref,
                "grant_fingerprint": grant.fingerprint,
            },
            importance=1, changed_players=[resolution.player],
        )
        return DrawCommitResult(kind="scheduled_result", player=resolution.player, scheduled_result=grant)
    if resolution.kind == "discard_or_mill":
        return DrawCommitResult(
            kind="discard_or_mill",
            player=resolution.player,
            discard_followup=resolution.discard_followup,
        )
    if resolution.kind == _DREDGE_KIND:
        return _commit_dredge(host, prepared, mill_replacement_selections=mill_replacement_selections)
    raise DrawError(f"Unsupported draw result {resolution.kind!r}")


def commit_prepared_draw(
    host: DrawCommitHost,
    prepared: PreparedDrawEvent,
) -> tuple[str, ...]:
    """Game Record v3-compatible object tuple for existing callers."""

    return commit_prepared_draw_result(host, prepared).moved_object_ids


__all__ = [
    "DrawCommitHost",
    "DrawCommitResult",
    "commit_prepared_draw",
    "commit_prepared_draw_result",
]
