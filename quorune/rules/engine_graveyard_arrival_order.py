from __future__ import annotations

"""CR 404.3 simultaneous graveyard arrival ordering helpers extracted from CommanderEngine."""

import copy
from typing import Any, Mapping, Sequence

from ..discard_effect_origin import DiscardEffectOrigin
from ..errors import GameRuleError
from ..graveyard_arrival_order_model import GraveyardArrivalOrders
from ..library_order_model import LibraryArrivalOrder
from ..zone_transitions import ZoneTransitionOwner
from ..zone_trigger_events import ZoneTransitionKind


def issue_graveyard_arrival_order(
    engine: Any,
    orders: Any,
    *,
    changes: Sequence[tuple[str, str]],
    reason: str,
    log: bool,
    replacement_selections: Sequence[str | None | Mapping[str, Any]],
    transition_kinds: Mapping[str, ZoneTransitionKind] | None,
    tapped: bool | None,
    destination_controllers: Mapping[str, str] | None,
    library_order: LibraryArrivalOrder | None,
    discard_effect_origin: DiscardEffectOrigin | None,
    putting_players: Mapping[str, str] | None,
    prior_move_payload: Mapping[str, Any] | None = None,
) -> None:
    """Issue one APNAP-ordered, owner-private CR 404.3 ordering choice."""
    group = orders.current_group
    if group is None:
        raise GameRuleError("A pending graveyard order requires a graveyard owner")
    objects: list[dict[str, str]] = []
    for ref, identity in group.members:
        card = engine.state.cards.get(identity.object_id)
        if (
            card is None
            or card.ref != ref
            or card.logical_object_id != identity.logical_object_id
            or card.owner != group.owner
        ):
            raise GameRuleError("A graveyard order member changed before the prompt")
        objects.append({"id": ref, "name": card.printed_name})
    if prior_move_payload is not None:
        move_payload = dict(prior_move_payload)
    else:
        move_payload = {
            "changes": [[oid, dest] for oid, dest in changes],
            "reason": reason,
            "log": bool(log),
            "replacement_selections": copy.deepcopy(list(replacement_selections)),
            "transition_kinds": (
                {oid: kind.value for oid, kind in transition_kinds.items()}
                if transition_kinds is not None
                else None
            ),
            "tapped": tapped,
            "destination_controllers": (
                dict(destination_controllers)
                if destination_controllers is not None
                else None
            ),
            "library_order": (
                library_order.to_dict() if library_order is not None else None
            ),
            "discard_effect_origin": (
                discard_effect_origin.to_dict()
                if discard_effect_origin is not None
                else None
            ),
            "putting_players": (
                dict(putting_players) if putting_players is not None else None
            ),
        }
    engine.permissions.issue(
        kind="graveyard.order",
        role="pilot",
        actors=[group.owner],
        allowed_actions=["order"],
        payload_by_actor={
            group.owner: {
                "prompt": "Order the cards entering your graveyard from bottom to top.",
                "owner": group.owner,
                "order": "bottom_to_top",
                "objects": objects,
                "choice_schema": {
                    "kind": "order",
                    "field": "cards",
                    "options": list(group.refs),
                    "order": "bottom_to_top",
                },
            }
        },
        continuation={
            "graveyard_arrival_orders": orders.to_dict(),
            "graveyard_arrival_move": move_payload,
        },
    )


def complete_graveyard_arrival_order(engine: Any, decision: Any) -> None:
    """Record one owner's CR 404.3 order and prompt next owner or commit."""
    continuation = decision.continuation
    raw_orders = continuation.get("graveyard_arrival_orders")
    move_payload = continuation.get("graveyard_arrival_move")
    if not isinstance(raw_orders, Mapping) or not isinstance(move_payload, Mapping):
        raise GameRuleError("Graveyard order continuation is malformed")
    try:
        orders = GraveyardArrivalOrders.from_dict(raw_orders)
    except (TypeError, ValueError, KeyError) as exc:
        raise GameRuleError(str(exc)) from exc
    group = orders.current_group
    if group is None or decision.actors != [group.owner]:
        raise GameRuleError("Graveyard order decision actor does not match the owner")
    response = decision.responses.get(group.owner)
    if not isinstance(response, Mapping):
        raise GameRuleError("Missing graveyard order response")
    raw_cards = response.get("cards")
    if not isinstance(raw_cards, (list, tuple)) or any(
        type(ref) is not str for ref in raw_cards
    ):
        raise GameRuleError("Graveyard order cards must be a list of card references")
    try:
        updated = orders.submit(group.owner, raw_cards)
    except (TypeError, ValueError) as exc:
        raise GameRuleError(str(exc)) from exc
    if updated.current_group is not None:
        issue_graveyard_arrival_order(
            engine,
            updated,
            changes=(),
            reason="",
            log=False,
            replacement_selections=(),
            transition_kinds=None,
            tapped=None,
            destination_controllers=None,
            library_order=None,
            discard_effect_origin=None,
            putting_players=None,
            prior_move_payload=move_payload,
        )
        return
    raw_changes = move_payload.get("changes")
    if not isinstance(raw_changes, list) or any(
        not isinstance(pair, list) or len(pair) != 2 for pair in raw_changes
    ):
        raise GameRuleError("Graveyard order move changes are malformed")
    changes = [(str(oid), str(dest)) for oid, dest in raw_changes]
    raw_kinds = move_payload.get("transition_kinds")
    transition_kinds = (
        {str(oid): ZoneTransitionKind(str(kind)) for oid, kind in raw_kinds.items()}
        if isinstance(raw_kinds, Mapping)
        else None
    )
    raw_library_order = move_payload.get("library_order")
    library_order = (
        LibraryArrivalOrder.from_dict(raw_library_order)
        if isinstance(raw_library_order, Mapping)
        else None
    )
    raw_origin = move_payload.get("discard_effect_origin")
    discard_effect_origin = (
        DiscardEffectOrigin.from_dict(raw_origin)
        if isinstance(raw_origin, Mapping)
        else None
    )
    ZoneTransitionOwner(engine).move_cards_simultaneously(
        changes,
        reason=str(move_payload.get("reason") or ""),
        log=bool(move_payload.get("log", False)),
        replacement_selections=tuple(
            copy.deepcopy(move_payload.get("replacement_selections") or ())
        ),
        transition_kinds=transition_kinds,
        tapped=move_payload.get("tapped"),
        destination_controllers=move_payload.get("destination_controllers"),
        library_order=library_order,
        graveyard_orders=updated,
        require_graveyard_order=True,
        discard_effect_origin=discard_effect_origin,
        putting_players=move_payload.get("putting_players"),
    )
