from __future__ import annotations

"""Typed mandatory fixed-count Mill preparation and commit owner."""

from dataclasses import dataclass
from typing import Any, Mapping, Protocol, Sequence

from .errors import GameRuleError
from .fractional_quantity_model import HalfQuantitySpec
from .query_effect_amount_model import OpponentHandMillCount
from .selected_graveyard_mill_count import SelectedGraveyardMillCount
from .model import CardInstance
from .replacement.model import EntryReplacementScope, ReplaceableEvent, ReplacementEventBatch
from .replacement.ordering import ReplacementChoiceRequired, advance_replacement_batch
from .semantic_runtime.mill_replacements import MILL_AMOUNT_EVENT, collect_mill_amount_replacements
from .zone_transition_model import PUBLIC_ZONES
from .zone_transitions import ZoneTransitionOwner


class MillHost(Protocol):
    state: Any

    def _require_seat(self, seat: str, *, in_game: bool = False) -> None: ...

    def _log(self, *args: Any, **kwargs: Any) -> None: ...


@dataclass(frozen=True, slots=True)
class MillRequest:
    actor: str
    player: str
    count: int
    reason: str
    entry_scope: EntryReplacementScope | None = None

    def __post_init__(self) -> None:
        if self.entry_scope is not None and not isinstance(self.entry_scope, EntryReplacementScope):
            raise GameRuleError("Mill requires a typed entry scope")
        if any(
            type(value) is not str or not value
            for value in (self.actor, self.player, self.reason)
        ):
            raise GameRuleError(
                "Mill requests require an actor, player, and reason"
            )
        if type(self.count) is not int or self.count < 0:
            raise GameRuleError("Mill requests require a nonnegative fixed count")


@dataclass(frozen=True, slots=True)
class MillObjectIdentity:
    object_id: str
    logical_object_id: str
    ref: str

    def __post_init__(self) -> None:
        if any(
            type(value) is not str or not value
            for value in (self.object_id, self.logical_object_id, self.ref)
        ):
            raise GameRuleError("Mill object identities must be complete")

    @classmethod
    def from_card(cls, card: CardInstance) -> "MillObjectIdentity":
        return cls(card.object_id, card.logical_object_id, card.ref)


def _distinct_mill_identities(identities: tuple[MillObjectIdentity, ...]) -> bool:
    """Movements use object IDs, but linked choices are keyed by public ref."""
    return (len({value.object_id for value in identities}) == len(identities)
            and len({value.ref for value in identities}) == len(identities))


@dataclass(frozen=True, slots=True)
class MillPlan:
    request: MillRequest
    top_first: tuple[MillObjectIdentity, ...]
    effective_count: int | None = None

    @property
    def amount(self) -> int:
        return self.request.count if self.effective_count is None else self.effective_count

    def __post_init__(self) -> None:
        identities = tuple(self.top_first)
        if (
            any(
                not isinstance(value, MillObjectIdentity)
                for value in identities
            )
            or type(self.amount) is not int or self.amount < 0
            or len(identities) > self.amount
            or not _distinct_mill_identities(identities)
        ):
            raise GameRuleError(
                "Mill plans require a bounded unique top snapshot"
            )
        object.__setattr__(self, "top_first", identities)


@dataclass(frozen=True, slots=True)
class MilledCardResult:
    identity: MillObjectIdentity
    destination: str
    destination_logical_object_id: str

    def __post_init__(self) -> None:
        if not isinstance(self.identity, MillObjectIdentity) or any(
            type(value) is not str or not value
            for value in (self.destination, self.destination_logical_object_id)
        ):
            raise GameRuleError("Milled-card results require typed destinations")


@dataclass(frozen=True, slots=True)
class MillResult:
    player: str
    requested_count: int
    cards: tuple[MilledCardResult, ...]
    effective_count: int | None = None

    def __post_init__(self) -> None:
        cards = tuple(self.cards)
        if (
            type(self.player) is not str or not self.player
            or type(self.requested_count) is not int
            or self.requested_count < 0
            or (self.effective_count is not None
                and (type(self.effective_count) is not int or self.effective_count < 0))
            or len(cards) > (self.requested_count if self.effective_count is None else self.effective_count)
            or any(not isinstance(card, MilledCardResult) for card in cards)
            or not _distinct_mill_identities(tuple(card.identity for card in cards))
        ):
            raise GameRuleError("Mill results require a bounded typed card set")
        object.__setattr__(self, "cards", cards)

    @property
    def actual_count(self) -> int:
        return len(self.cards)

    @property
    def refs(self) -> tuple[str, ...]:
        return tuple(card.identity.ref for card in self.cards)


def event_mill_recipient_has_left(
    host: MillHost, raw_effect: Mapping[str, Any], effect: Mapping[str, Any],
) -> bool:
    """An accepted event binding can outlive its recipient's library."""
    recipient = effect.get("player")
    return (
        raw_effect.get("player") in ("$context.target", "$context.player", "$context.defending_player")
        and isinstance(recipient, str) and recipient in host.state.players
        and not host.state.players[recipient].in_game
    )


def mill_request(
    host: MillHost, *, actor: str, player: str,
    count: int | HalfQuantitySpec | OpponentHandMillCount | SelectedGraveyardMillCount, reason: str,
) -> MillRequest:
    if isinstance(count, HalfQuantitySpec):
        host._require_seat(player, in_game=True)
        count = count.amount(len(host.state.players[player].zones["library"]))
    elif isinstance(count, OpponentHandMillCount):
        host._require_seat(player, in_game=True)
        if player == actor:
            raise GameRuleError("Hand-count Mill cannot apply to its controller")
        hand = host.state.players[player].zones["hand"]
        if not isinstance(hand, list):
            raise GameRuleError("Current opponent hand count is unavailable")
        count = len(hand)
    elif isinstance(count, SelectedGraveyardMillCount):
        host._require_seat(player, in_game=True)
        graveyard = host.state.players[player].zones["graveyard"]
        count = sum(host.state.cards[object_id].object_kind == "card" for object_id in graveyard)
    return MillRequest(actor=actor, player=player, count=count, reason=reason)


def resolve_mill_amounts(host: MillHost, requests: Sequence[MillRequest], selections=(), *, effects=None):
    """Resolve quantity choices first, retaining the suffix for physical movement."""
    for request in requests:
        host._require_seat(request.actor, in_game=True)
        host._require_seat(request.player, in_game=True)
    positive = tuple(request for request in requests if request.count)
    if not positive:
        return tuple(request.count for request in requests), tuple(selections)
    if effects is None:
        effects = collect_mill_amount_replacements(host, tuple(request.player for request in positive))
    if not effects:
        return tuple(request.count for request in requests), tuple(selections)
    batch = ReplacementEventBatch(
        batch_id=MILL_AMOUNT_EVENT,
        events=tuple(ReplaceableEvent(
            event_id=f"{MILL_AMOUNT_EVENT}:{request.player}", kind=MILL_AMOUNT_EVENT,
            affected_player=request.player, entry_scope=request.entry_scope, payload={
                "actor": request.actor, "player": request.player,
                "requested_count": request.count, "count": request.count,
            },
        ) for request in positive),
        apnap_order=tuple(host.apnap_order()),
    )
    progress = advance_replacement_batch(
        batch, effects, selections=selections, require_all_selections=False, allow_bound_single_event=True,
    )
    if progress.pending is not None:
        raise ReplacementChoiceRequired(batch=progress.batch, effects=effects, pending=progress.pending)
    counts = {event.affected_player: event.payload.get("count") for event in progress.batch.events}
    if any(type(count) is not int or count < 0 for count in counts.values()):
        raise GameRuleError("Mill amount replacements must produce nonnegative fixed counts")
    return (tuple(counts.get(request.player, request.count) for request in requests),
            tuple(selections)[progress.consumed_selections:])


def _mandatory_top(library: Sequence[str], amount: int, scope: EntryReplacementScope | None) -> tuple[str, ...]:
    """Use the same CR 614.13b library projection at proposal and commit."""
    if scope is not None:
        library = scope.library_order_for_replacement(library)
    return tuple(reversed(library[-amount:])) if amount else ()


def prepare_mill(host: MillHost, request: MillRequest, *, effective_count: int | None = None) -> MillPlan:
    """Snapshot the exact current top cards for one mandatory instruction."""

    host._require_seat(request.actor, in_game=True)
    host._require_seat(request.player, in_game=True)
    library = host.state.players[request.player].zones["library"]
    amount = request.count if effective_count is None else effective_count
    if type(amount) is not int or amount < 0:
        raise GameRuleError("Mill snapshots require a nonnegative resolved count")
    object_ids = _mandatory_top(library, amount, request.entry_scope)
    return MillPlan(
        request=request,
        effective_count=effective_count,
        top_first=tuple(
            MillObjectIdentity.from_card(host.state.cards[object_id])
            for object_id in object_ids
        ),
    )


def _validate_plan(host: MillHost, plan: MillPlan) -> tuple[str, ...]:
    request = plan.request
    host._require_seat(request.actor, in_game=True)
    host._require_seat(request.player, in_game=True)
    library = host.state.players[request.player].zones["library"]
    object_ids = tuple(identity.object_id for identity in plan.top_first)
    current_top = _mandatory_top(library, plan.amount, request.entry_scope)
    if current_top != object_ids:
        raise GameRuleError("The library top changed before Mill committed")
    for identity in plan.top_first:
        card = host.state.cards.get(identity.object_id)
        if (
            card is None
            or card.owner != request.player
            or card.zone != "library"
            or card.logical_object_id != identity.logical_object_id
            or card.ref != identity.ref
        ):
            raise GameRuleError("A prepared Mill object identity changed")
    return object_ids


def commit_mill(
    host: MillHost, plan: MillPlan, *,
    replacement_selections: Sequence[str | None | Mapping[str, Any]] = (),
    graveyard_orders: Any = None,
    require_graveyard_order: bool = False,
) -> MillResult:
    """Commit one validated simultaneous library-to-graveyard instruction."""

    object_ids = _validate_plan(host, plan)
    if plan.request.count == 0:
        return MillResult(player=plan.request.player, requested_count=0, cards=())
    moved: Sequence[CardInstance] = (
        ZoneTransitionOwner(host).move_cards_simultaneously(
            [(object_id, "graveyard") for object_id in object_ids],
            reason=plan.request.reason,
            log=False,
            replacement_selections=replacement_selections,
            graveyard_orders=graveyard_orders,
            require_graveyard_order=require_graveyard_order,
        )
        if object_ids
        else ()
    )
    result = _finish_mill(host, plan, object_ids, moved)
    from .rules.committed_nonland_mill import publish_committed_nonland_mill

    publish_committed_nonland_mill(host, (result,))
    return result


def _finish_mill(
    host: MillHost,
    plan: MillPlan,
    object_ids: tuple[str, ...],
    moved: Sequence[CardInstance],
) -> MillResult:
    results = tuple(
        MilledCardResult(
            identity=identity,
            destination=card.zone,
            destination_logical_object_id=card.logical_object_id,
        )
        for identity, card in zip(plan.top_first, moved, strict=True)
    )
    publicly_visible_refs = [
        card.identity.ref
        for card in results
        if current_public_milled_card(host, plan.request.player, card, require_current=True) is not None
    ]
    from .turn_history import record_milled_graveyard_arrivals
    record_milled_graveyard_arrivals(host,plan.request.player,results)
    host._log(
        plan.request.actor,
        "card.mill",
        f"{plan.request.player} milled {len(results)} card(s).",
        {
            "player": plan.request.player,
            "count": len(results),
            "objects": publicly_visible_refs,
            "reason": plan.request.reason,
        },
        importance=1,
        changed_objects=list(object_ids),
        changed_players=[plan.request.player],
    )
    return MillResult(
        player=plan.request.player,
        requested_count=plan.request.count,
        cards=results,
        effective_count=plan.effective_count,
    )


def mill_cards(
    host: MillHost, request: MillRequest, *,
    replacement_selections: Sequence[str | None | Mapping[str, Any]] = (),
    graveyard_orders: Any = None,
    require_graveyard_order: bool = False,
) -> MillResult:
    (amount,), remaining = resolve_mill_amounts(host, (request,), replacement_selections)
    plan = prepare_mill(host, request, effective_count=amount if amount != request.count else None)
    return commit_mill(
        host, plan, replacement_selections=remaining,
        graveyard_orders=graveyard_orders,
        require_graveyard_order=require_graveyard_order,
    )


def current_public_milled_cards(
    host: MillHost, result: MillResult,
) -> tuple[CardInstance, ...]:
    """Find the exact milled cards that still occupy their public destinations."""

    if not isinstance(result, MillResult):
        raise GameRuleError("A linked Mill instruction requires the committed result")
    return tuple(
        card for outcome in result.cards
        if (card := current_public_milled_card(host, result.player, outcome)) is not None
    )


@dataclass(frozen=True, slots=True)
class PublicMillArrival:
    """The fields available both at commit and in a resumed movement receipt."""

    object_id: str
    logical_object_id: str
    zone: str

    def __post_init__(self) -> None:
        if (any(type(field) is not str or not field
                for field in (self.object_id, self.logical_object_id, self.zone))
                or self.zone not in PUBLIC_ZONES):
            raise GameRuleError("Committed Mill movement has malformed public identities")

    @classmethod
    def from_snapshot(cls, row: Mapping[str, str]) -> PublicMillArrival:
        if not isinstance(row, Mapping) or set(row) != {"object_id", "logical_object_id", "zone"}:
            raise GameRuleError("Committed Mill movement has malformed public identities")
        return cls(row["object_id"], row["logical_object_id"], row["zone"])

    def snapshot(self) -> dict[str, str]:
        return {"object_id": self.object_id, "logical_object_id": self.logical_object_id, "zone": self.zone}

    def current(self, host: MillHost, player: str, *, ref: str | None = None,
                require_current: bool = False) -> CardInstance | None:
        card = host.state.cards.get(self.object_id)
        if (card is None or card.object_id != self.object_id or card.owner != player
                or card.zone != self.zone or card.logical_object_id != self.logical_object_id
                or not card.is_card_object or (ref is not None and card.ref != ref)):
            if require_current:
                raise GameRuleError("Milled card changed its committed destination")
            return None
        return None if card.face_down else card


def current_public_milled_card(
    host: MillHost, player: str, outcome: MilledCardResult, *, require_current: bool = False,
) -> CardInstance | None:
    """Ignore private destinations. Immediate consumers may require intact public arrivals."""
    if outcome.destination not in PUBLIC_ZONES:
        return None
    identity = outcome.identity
    arrival = PublicMillArrival(identity.object_id, outcome.destination_logical_object_id, outcome.destination)
    return arrival.current(host, player, ref=identity.ref, require_current=require_current)


def mill_player_batch(
    host: MillHost, requests: Sequence[MillRequest], *,
    replacement_selections: Sequence[str | None | Mapping[str, Any]] = (),
    graveyard_orders: Any = None,
    require_graveyard_order: bool = False,
) -> tuple[MillResult, ...]:
    """Validate every player's top snapshot before one simultaneous zone move."""
    requests = tuple(requests)
    if any(not isinstance(request, MillRequest) for request in requests):
        raise GameRuleError("Mill batches require typed requests")
    if len({request.player for request in requests}) != len(requests):
        raise GameRuleError("Mill batches require distinct players")
    if len({(request.actor, request.reason) for request in requests}) > 1:
        raise GameRuleError("Mill batches require one actor and reason")
    amounts, movement_selections = resolve_mill_amounts(host, requests, replacement_selections)
    plans = tuple(prepare_mill(host, request, effective_count=amount if amount != request.count else None)
                  for request, amount in zip(requests, amounts, strict=True))
    identities = tuple(_validate_plan(host, plan) for plan in plans)
    object_ids = tuple(object_id for group in identities for object_id in group)
    moved = (
        ZoneTransitionOwner(host).move_cards_simultaneously(
            [(object_id, "graveyard") for object_id in object_ids],
            reason=requests[0].reason,
            log=False,
            replacement_selections=movement_selections,
            graveyard_orders=graveyard_orders,
            require_graveyard_order=require_graveyard_order,
        ) if object_ids else ()
    )
    results = []
    offset = 0
    for plan, group in zip(plans, identities, strict=True):
        results.append(
            _finish_mill(host, plan, group, moved[offset:offset + len(group)])
            if plan.request.count else MillResult(plan.request.player, 0, ())
        )
        offset += len(group)
    committed = tuple(results)
    from .rules.committed_nonland_mill import publish_committed_nonland_mill

    publish_committed_nonland_mill(host, committed)
    return committed


def resolve_linked_milled_cards(
    host: MillHost,
    result: MillResult,
    *,
    predicate: Any = None,
) -> tuple[CardInstance, ...]:
    """CR 701.17c: find milled cards still occupying their public destination zones."""
    cards = current_public_milled_cards(host, result)
    if predicate is None:
        return cards
    if not callable(predicate):
        raise GameRuleError("Linked milled-card predicate must be callable")
    return tuple(card for card in cards if predicate(card))


def _require_single_mill_result(result: MillResult) -> None:
    if not isinstance(result, MillResult):
        raise GameRuleError("Expanded single-Mill consumers require a typed MillResult")
    if result.requested_count != 1:
        raise GameRuleError("CR 701.17d applies only to instructions that mill a single card")


def resolve_expanded_single_mill_info(
    host: MillHost,
    result: MillResult,
    info_fn: Any,
) -> tuple[Any, ...]:
    """CR 701.17d: gather one answer per public milled card when 1 card becomes N."""
    _require_single_mill_result(result)
    if not callable(info_fn):
        raise GameRuleError("Expanded single-Mill info consumer must be callable")
    return tuple(info_fn(card) for card in current_public_milled_cards(host, result))


def sum_expanded_single_mill_value(
    host: MillHost,
    result: MillResult,
    value_fn: Any,
) -> int:
    """CR 701.17d: sum numeric answers across all public cards milled by a replaced single Mill."""
    values = resolve_expanded_single_mill_info(host, result, value_fn)
    total = 0
    for value in values:
        if type(value) is not int:
            raise GameRuleError("Expanded single-Mill variable value must be an exact int")
        total += value
    return total


def expanded_single_mill_permissions(
    host: MillHost,
    result: MillResult,
    permission_kind: str,
) -> tuple[tuple[CardInstance, str], ...]:
    """CR 701.17d: grant 'that card' cast/play permission to each public milled card."""
    _require_single_mill_result(result)
    if permission_kind not in {"cast", "play"}:
        raise GameRuleError("Expanded single-Mill permission must be 'cast' or 'play'")
    return tuple((card, permission_kind) for card in current_public_milled_cards(host, result))


def expanded_single_mill_targets(
    host: MillHost,
    result: MillResult,
    *,
    quantifier: str,
    chosen_ref: str | None = None,
) -> tuple[CardInstance, ...]:
    """CR 701.17d: 'the' card affects every public milled card; 'a' card requires controller choice."""
    _require_single_mill_result(result)
    cards = current_public_milled_cards(host, result)
    if quantifier == "the":
        return cards
    if quantifier == "a":
        if not cards:
            return ()
        if len(cards) == 1:
            if chosen_ref is not None and chosen_ref != cards[0].ref:
                raise GameRuleError("Chosen milled card is not among the public milled cards")
            return cards
        if type(chosen_ref) is not str or not chosen_ref:
            raise GameRuleError("Controller must choose which milled card is affected")
        selected = next((card for card in cards if card.ref == chosen_ref), None)
        if selected is None:
            raise GameRuleError("Chosen milled card is not among the public milled cards")
        return (selected,)
    raise GameRuleError("Expanded single-Mill quantifier must be 'the' or 'a'")


__all__ = [
    "commit_mill",
    "current_public_milled_card",
    "current_public_milled_cards",
    "expanded_single_mill_permissions",
    "expanded_single_mill_targets",
    "MilledCardResult",
    "MillHost",
    "MillObjectIdentity",
    "MillPlan",
    "MillRequest",
    "MillResult",
    "PublicMillArrival",
    "mill_cards",
    "mill_player_batch",
    "prepare_mill",
    "resolve_expanded_single_mill_info",
    "resolve_linked_milled_cards",
    "sum_expanded_single_mill_value",
]
