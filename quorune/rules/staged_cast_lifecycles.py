from __future__ import annotations

"""Shared Foretell and Plot no-stack staging actions."""

from dataclasses import dataclass, replace
from typing import TYPE_CHECKING, Any, Mapping, Protocol, Sequence

if TYPE_CHECKING:
    from ..cost_payments import ManaCostPayment

from ..cast_lifecycles import (
    FixedCastLifecycleKind,
    FixedCastLifecycleSpec,
    REBOUND_EXILE_CAST_PRODUCER,
    current_foretell,
)
from ..compiled_cast_lifecycles import compiled_fixed_cast_lifecycle_specs
from ..errors import GameRuleError
from ..mana_undo import clear_mana_undo_stack
from ..model import CardInstance
from ..model import StackItem
from ..replacement.immutable import thaw_value
from .action_proposals import ActionOffer, freeze_json, thaw_json
from ..zone_object_state import mark_fixed_zone_cast_designation


STAGED_CAST_ACTION = "stage_cast_lifecycle"
_STAGED_KINDS = frozenset(
    {FixedCastLifecycleKind.FORETELL, FixedCastLifecycleKind.PLOT}
)


class StagedCastLifecycleHost(Protocol):
    state: Any
    seats: Sequence[str]

    def _check_priority(self, seat: str) -> None: ...

    def _resolve_object(
        self,
        actor: str,
        ref: str,
        *,
        zones: set[str],
        owned_only: bool = False,
    ) -> CardInstance: ...

    def _cost_is_affordable(
        self,
        seat: str,
        requirements: Mapping[str, int],
        *,
        spend_context: Any = None,
    ) -> bool: ...

    def _pay_for_cost(
        self,
        seat: str,
        requirements: Mapping[str, int],
        response: Mapping[str, Any],
        *,
        spend_context: Any = None,
    ) -> ManaCostPayment: ...

    def move_card(self, object_id: str, destination: str, **kwargs: Any) -> Any: ...

    def _log(
        self,
        actor: str | None,
        code: str,
        summary: str,
        details: Mapping[str, Any] | None = None,
        **kwargs: Any,
    ) -> Any: ...

    turn_priority: Any


def reveal_foretold_cards(
    host: StagedCastLifecycleHost, *, departing: Sequence[str] | None,
) -> None:
    """Journal CR 702.143f identities before removal or after a terminal result.

    The departure caller supplies the committed seats before resetting objects.
    Only a terminal caller may explicitly request disclosure for every owner.
    """
    if departing is None and not host.state.game_over:
        raise GameRuleError("Global foretell disclosure requires a terminal outcome")
    owners = None if departing is None else frozenset(departing)
    grouped: dict[str, list[CardInstance]] = {}
    for card in getattr(host.state, "cards", {}).values():
        if card.zone != "exile" or (owners is not None and card.owner not in owners):
            continue
        if current_foretell(card) is not None:
            grouped.setdefault(card.owner, []).append(card)

    for owner in sorted(grouped):
        cards = sorted(grouped[owner], key=lambda card: (card.zone_timestamp, card.ref, card.object_id))
        host._log(
            owner,
            "card.reveal",
            f"{owner} revealed their foretold cards. " + ", ".join(card.printed_name for card in cards),
            {
                "player": owner,
                "reason": "foretell_game_end" if owners is None else "foretell_owner_left",
                "cards": [
                    {"ref": card.ref, "name": card.printed_name, "oracle_id": card.oracle_id}
                    for card in cards
                ],
            },
            changed_objects=[card.object_id for card in cards],
            changed_players=[owner],
            importance=3,
        )


@dataclass(frozen=True, slots=True)
class PlotOrigin:
    """Trusted effect output for a specific card on the current turn."""
    actor: str
    incarnation: str
    zone: str
    turn: int
    authority: str


_PLOT_ZONES = ("graveyard", "command", "library")


def staged_candidates(host, seat):
    zones = host.state.players[seat].zones
    for object_id in zones["hand"]:
        yield host.state.cards[object_id]
    has_producer = callable(getattr(host.turn_priority, "plot_origins", None))
    for zone in _PLOT_ZONES:
        if not has_producer and zone != "library":
            continue
        object_ids = zones.get(zone, ())
        if not has_producer and zone == "library":
            object_ids = object_ids[-1:]
        for object_id in object_ids:
            card = host.state.cards[object_id]
            if _plot_origin(host, seat, card) is not None:
                yield card


def _plot_origin(host, seat, card):
    if card.zone not in _PLOT_ZONES:
        return None
    producer = getattr(host.turn_priority, "plot_origins", None)
    if callable(producer):
        matches = [
            row for row in producer(seat)
            if type(row) is PlotOrigin and row.actor == seat
            and row.incarnation == card.logical_object_id and row.zone == card.zone
            and type(row.turn) is int and row.turn == host.state.turn_sequence
            and type(row.authority) is str and row.authority.strip()
        ]
        if matches:
            return min(matches, key=lambda row: row.authority)
    if card.zone == "library":
        from .fblthp_lost_on_the_range import fblthp_top_plot_origin

        return fblthp_top_plot_origin(host, seat, card)
    return None


def _staged_specs(
    host: StagedCastLifecycleHost,
    card: CardInstance,
) -> tuple[FixedCastLifecycleSpec, ...]:
    values = tuple(
        spec
        for spec in compiled_fixed_cast_lifecycle_specs(host, card)
        if spec.kind in _STAGED_KINDS
        and (card.zone == "hand" or spec.kind is FixedCastLifecycleKind.PLOT)
    )
    return values if len(values) == 1 or card.zone == "library" else ()


def _staged_spec(host, card, ability_id=None):
    values = tuple(spec for spec in _staged_specs(host, card) if ability_id is None or spec.ability_id == ability_id)
    return values[0] if len(values) == 1 else None


def _special_action_timing_is_legal(
    host: StagedCastLifecycleHost,
    seat: str,
    spec: FixedCastLifecycleSpec,
) -> bool:
    if host.state.active_player != seat:
        return False
    if spec.kind is FixedCastLifecycleKind.FORETELL:
        return True
    from ..cast_timing import ActionWindow

    return (
        spec.kind is FixedCastLifecycleKind.PLOT
        and host.state.step == "main"
        and ActionWindow.capture(host.state, seat).empty_own_main
    )


def _staging_requirements(host: StagedCastLifecycleHost, seat: str, spec: FixedCastLifecycleSpec) -> dict[str, int]:
    if spec.kind is FixedCastLifecycleKind.FORETELL:
        return {"GENERIC": 2, **{color: 0 for color in "WUBRGC"}}
    if spec.kind is FixedCastLifecycleKind.PLOT and spec.mana_cost is not None:
        from .plot_cost_reduction import discounted_plot_requirements

        return discounted_plot_requirements(host, seat, thaw_value(spec.mana_cost))
    raise GameRuleError("This lifecycle has no represented staging cost")


def build_staged_cast_offer(
    host: StagedCastLifecycleHost,
    seat: str,
    card: CardInstance,
) -> ActionOffer | None:
    return _build_staged_offer(host, seat, card, _staged_spec(host, card))


def staged_cast_offers(host, seat, card):
    for spec in _staged_specs(host, card):
        offer = _build_staged_offer(host, seat, card, spec)
        if offer is not None:
            yield offer


def _build_staged_offer(host, seat, card, spec):
    if (
        spec is None
        or card.zone not in {"hand", *_PLOT_ZONES}
        or card.object_id not in host.state.players[seat].zones[card.zone]
        or card.owner != seat
        or card.object_kind != "card"
        or card.annotations.get("copy_overrides") is not None
        or not _special_action_timing_is_legal(host, seat, spec)
    ):
        return None
    origin = None
    if card.zone != "hand":
        origin = _plot_origin(host, seat, card)
        if origin is None:
            return None
    requirements = _staging_requirements(host, seat, spec)
    if not host._cost_is_affordable(
        seat,
        requirements,
        spend_context=None,
    ):
        return None
    return ActionOffer(
        action_id=f"{STAGED_CAST_ACTION}:{card.ref}:{spec.ability_id}",
        action=STAGED_CAST_ACTION,
        seat=seat,
        label=f"{spec.kind.value.title()} {card.printed_name}",
        expiry_revision=host.state.revision,
        payload=freeze_json(
            {
                "kind": STAGED_CAST_ACTION,
                "card": card.ref,
                "ability": spec.ability_id,
                **({"plot_origin": {
                    "zone": origin.zone, "authority": origin.authority,
                    "turn": origin.turn, "incarnation": origin.incarnation,
                }} if origin else {}),
                "lifecycle": spec.to_dict(),
                "requirements": requirements,
                "auto_pay": True,
            }
        ),
    )


def validate_staging_quote(offer: ActionOffer, response: Mapping[str, Any]) -> None:
    """A fingerprint never authorizes overriding the associated cost fields."""
    from ..util import stable_json

    payload = thaw_json(offer.payload)
    for key in ("requirements", "counter_count", "cost"):
        if key in response and (
            key not in payload or stable_json(response[key]) != stable_json(payload[key])
        ):
            raise GameRuleError("The staging quote changed before payment")


def commit_staged_cast_lifecycle(
    host: StagedCastLifecycleHost,
    *,
    seat: str,
    response: Mapping[str, Any],
) -> None:
    host._check_priority(seat)
    ref = response.get("card") or response.get("id")
    if type(ref) is not str or not ref:
        raise GameRuleError("Staged cast actions require a card ref")
    card = host._resolve_object(
        seat,
        ref,
        zones=set(_PLOT_ZONES) if "plot_origin" in response else {"hand"},
        owned_only=True,
    )
    spec = _staged_spec(host, card, response.get("ability"))
    offer = _build_staged_offer(host, seat, card, spec)
    if offer is None:
        raise GameRuleError("This card cannot currently be staged")
    validate_staging_quote(offer, response)
    supplied = response.get("proposal_fingerprint")
    payload = thaw_json(offer.payload)
    from ..util import stable_json
    if "plot_origin" in response and (
        supplied is None or stable_json(response["plot_origin"]) != stable_json(payload.get("plot_origin"))
    ):
        raise GameRuleError("The plot permission is stale")
    if supplied is not None:
        expiry = response.get("expiry_revision", offer.expiry_revision)
        if (
            type(expiry) is not int
            or host.state.revision not in {expiry, expiry + 1}
            or str(supplied)
            != replace(offer, expiry_revision=expiry).fingerprint
        ):
            raise GameRuleError("The advertised staged cast action is stale")
    if (
        spec is None
        or response.get("ability") != spec.ability_id
        or stable_json(response.get("lifecycle")) != stable_json(spec.to_dict())
    ):
        raise GameRuleError("The staged cast contract changed before payment")
    requirements = payload["requirements"]
    from .game_numbers import reject_fixed_special_action_x
    reject_fixed_special_action_x(response)
    from .special_action_journal import special_action_zone_selections
    selections = special_action_zone_selections(response, card_ref=card.ref)
    source_identity = (card.zone, card.logical_object_id)
    clear_mana_undo_stack(host.state.players[seat].stats)
    mana_payment = host._pay_for_cost(
        seat,
        requirements,
        response,
        spend_context=None,
    )
    # A mana activation can move the staged card or remove its permission.
    if (host.state.cards.get(card.object_id) is not card
            or (card.zone, card.logical_object_id) != source_identity
            or card.object_id not in host.state.players[seat].zones[card.zone]
            or card.owner != seat):
        raise GameRuleError("The staged object changed during payment")
    if _staged_spec(host, card, spec.ability_id) != spec:
        raise GameRuleError("The staged cast contract changed during payment")
    if card.zone != "hand":
        origin = _plot_origin(host, seat, card)
        if (origin is None or origin.authority != payload["plot_origin"]["authority"]
                or origin.turn != payload["plot_origin"]["turn"]):
            raise GameRuleError("The plot permission changed during payment")
    spent, activations = mana_payment.spent, mana_payment.activations
    host.move_card(
        card.object_id,
        "exile",
        reason=f"{spec.kind.value.title()} special action",
        log=False,
        semantic_events=True,
        replacement_selections=selections,
    )
    if card.zone == "exile":
        mark_fixed_zone_cast_designation(
            card,
            spec=spec,
            turn_sequence=host.state.turn_sequence,
            viewers=host.seats,
        )
    host._log(
        seat,
        f"card.{spec.kind.value}",
        f"{seat} used {spec.kind.value.title()} on {card.ref}.",
        {
            "card": card.ref,
            "destination": card.zone,
            "requirements": requirements,
            "payment": {key: value for key, value in spent.items() if value},
            "mana_sources": [
                activation.get("source_ref") or activation.get("source")
                for activation in activations
            ],
        },
        importance=2,
        changed_objects=[card.object_id],
        changed_players=[seat],
    )
    host.turn_priority.complete_special_action(seat)


def resolve_rebound_cast_trigger(host: Any, item: StackItem) -> None:
    card = host.state.cards.get(item.source_object_id or "")
    raw_spec = item.context.get("rebound_spec")
    try:
        spec = (
            FixedCastLifecycleSpec.from_dict(raw_spec)
            if isinstance(raw_spec, Mapping)
            else None
        )
    except (TypeError, ValueError):
        spec = None
    current = bool(
        card is not None
        and spec is not None
        and spec.kind is FixedCastLifecycleKind.REBOUND
        and card.zone == "exile"
        and card.logical_object_id
        == item.context.get("rebound_exile_identity", item.context.get("source_logical_object_id"))
    )
    if not current:
        host._finish_one_shot_exile_cast_resolution(
            item=item,
            producer=REBOUND_EXILE_CAST_PRODUCER,
            cleanup_cards=(),
            outcome="source_unavailable",
            candidate_ref=card.ref if card is not None else None,
        )
        return
    assert card is not None
    options = host._one_shot_exile_cast_options(
        actor=item.controller,
        card=card,
        maximum_mana_value=None,
    )
    if not options:
        host._finish_one_shot_exile_cast_resolution(
            item=item,
            producer=REBOUND_EXILE_CAST_PRODUCER,
            cleanup_cards=(),
            outcome="cast_unavailable",
            candidate_ref=card.ref,
        )
        return
    host._begin_one_shot_exile_cast_choice(
        item=item,
        card=card,
        cleanup_cards=(),
        maximum_mana_value=None,
        producer=REBOUND_EXILE_CAST_PRODUCER,
    )


__all__ = [
    "PlotOrigin",
    "staged_candidates",
    "staged_cast_offers",
    "build_staged_cast_offer",
    "commit_staged_cast_lifecycle",
    "reveal_foretold_cards",
    "resolve_rebound_cast_trigger",
    "STAGED_CAST_ACTION",
]
