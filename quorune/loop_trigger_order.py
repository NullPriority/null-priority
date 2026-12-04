"""Recognize and rebind demonstrated orders of public trigger batches."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from .entry_copy import copiable_oracle_id
from .model import GameState

if TYPE_CHECKING:
    from .trigger_batches import PendingTriggerItem, TriggerControllerGroup

TriggerIdentity = tuple[str, str, str]
_COPY_ROLE_PREFIX = "$copy-of:"


def trigger_role_source(state, source):
    if source.is_token and source.zone == "battlefield" and not source.face_down and not source.phased_out:
        original = state.cards.get(source.annotations.get("copied_from"))
        if (
            original is not None and not original.is_token and original.zone == "battlefield"
            and not original.face_down and not original.phased_out and original.controller == source.controller
            and copiable_oracle_id(original) == copiable_oracle_id(source)
        ):
            return _COPY_ROLE_PREFIX + original.ref
    return source.ref


def trigger_role_display_ref(role: str) -> str:
    return role.removeprefix(_COPY_ROLE_PREFIX)


@dataclass(frozen=True, slots=True)
class PublicTriggerBatchOrder:
    """A permutation of the public occurrences in their original offer order."""

    offered: tuple[TriggerIdentity, ...]
    positions: tuple[int, ...]


def pending_trigger_target_boundary(state: GameState, proposer: str) -> bool:
    pending = state.pending_decision
    if (state.priority_player is not None or state.priority_passes or len(state.stack) != 1
            or pending is None or pending.kind != "semantic.target" or tuple(pending.actors) != (proposer,)):
        return False
    item = state.stack[0]
    return (item.kind == "triggered_ability" and item.controller == proposer and not item.targets
            and bool(item.context.get("trigger_target_selection_pending"))
            and pending.payload_by_actor.get(proposer, {}).get("stack") == item.ref)


def public_trigger_catalog(state: GameState, seat: str, *, copy_roles: bool = False) -> dict[str, TriggerIdentity]:
    catalog = {}
    cards_by_ref = {card.ref: card for card in state.cards.values()} if copy_roles else {}
    for event in state.events[-512:]:
        if event.code != "stack.trigger" or event.actor != seat or "spectator" not in event.visibility:
            continue
        ref, source, program, occurrence = (
            event.details.get(key) for key in ("stack", "source", "semantic_program", "event")
        )
        if all(isinstance(value, str) and value for value in (ref, source, program, occurrence)):
            card = cards_by_ref.get(source)
            role = trigger_role_source(state, card) if card is not None else source
            catalog[ref] = (role, program, occurrence)
    return catalog


def witnessed_public_batch_order(
    row: Mapping[str, Any], catalog: Mapping[str, TriggerIdentity],
) -> PublicTriggerBatchOrder | None:
    payload = row["payload"]
    if set(payload) != {"triggers"}:
        return None
    ordered = payload["triggers"]
    offered = row["decision_context"].get("triggers")
    if (not isinstance(offered, list) or not isinstance(ordered, list)
            or len(ordered) < 2 or any(type(ref) is not str or ref not in catalog for ref in ordered)
            or any(not isinstance(option, Mapping) or type(option.get("id")) is not str for option in offered)):
        return None
    if (set(ordered) != {option["id"] for option in offered}
            or len(set(ordered)) != len(ordered) or len(ordered) != len(offered)):
        return None
    positions = {option["id"]: index for index, option in enumerate(offered)}
    return PublicTriggerBatchOrder(tuple(catalog[ref] for ref in positions), tuple(positions[ref] for ref in ordered))


def witnessed_trigger_order(
    row: Mapping[str, Any], catalog: Mapping[str, TriggerIdentity],
) -> tuple[TriggerIdentity, ...] | None:
    batch = witnessed_public_batch_order(row, catalog)
    if batch is None or len(set(batch.offered)) != len(batch.offered):
        return None
    return tuple(batch.offered[index] for index in batch.positions)


def _pending_group(state: GameState, seat: str) -> TriggerControllerGroup | None:
    decision = state.pending_decision
    if (decision is None or decision.kind != "trigger.order" or decision.actors != [seat]
            or not state.pending_trigger_batches):
        return None
    batch = state.pending_trigger_batches[0]
    if not batch.placement_started or batch.batch_id != decision.continuation.get("trigger_batch_id") or not batch.groups:
        return None
    group = batch.groups[0]
    return group if group.controller == seat else None


def ordered_trigger_boundary(state: GameState, seat: str, refs: Any) -> tuple[PendingTriggerItem, tuple[str, ...]] | None:
    """Return the exact untargeted top and lower stack after this order."""
    group = _pending_group(state, seat)
    if group is None or not isinstance(refs, list) or any(type(ref) is not str for ref in refs):
        return None
    items = {item.ref: item for item in group.items}
    if len(refs) != len(items) or set(refs) != set(items) or not refs:
        return None
    top = items[refs[-1]]
    if top.target_selection_required or top.payload.get("modes") or top.payload.get("targets"):
        return None
    return top, (*tuple(item.ref for item in state.stack), *refs[:-1])


def rebind_trigger_order(
    state: GameState, seat: str, order: tuple[TriggerIdentity, ...],
) -> dict[str, list[str]] | None:
    group = _pending_group(state, seat)
    if group is None or len(group.items) != len(order):
        return None
    copy_roles = any(source.startswith(_COPY_ROLE_PREFIX) for source, _, _ in order)
    identities = _public_group_identities(state, group, copy_roles=copy_roles)
    if identities is None:
        return None
    refs = dict(zip(identities, (item.ref for item in group.items), strict=True))
    if len(refs) != len(group.items) or set(refs) != set(order):
        return None
    return {"triggers": [refs[identity] for identity in order]}


def _public_group_identities(
    state: GameState, group: TriggerControllerGroup, *, copy_roles: bool = False,
) -> tuple[TriggerIdentity, ...] | None:
    active = set(state.active_seats())
    identities = []
    for item in group.items:
        source = state.cards.get(item.source_object_id)
        if (source is None or source.zone != "battlefield" or source.face_down or source.phased_out
                or not active.issubset(item.visibility) or not item.source_ability_id or not item.normalized_event_id):
            return None
        role = trigger_role_source(state, source) if copy_roles else source.ref
        identities.append((role, item.source_ability_id, item.normalized_event_id))
    return tuple(identities)


def rebind_public_batch_order(
    state: GameState, seat: str, batch: PublicTriggerBatchOrder,
) -> dict[str, list[str]] | None:
    group = _pending_group(state, seat)
    if (group is None or _public_group_identities(state, group) != batch.offered
            or tuple(sorted(batch.positions)) != tuple(range(len(group.items)))
            or any(item.target_selection_required or item.payload.get("targets") or item.payload.get("modes")
                   for item in group.items)):
        return None
    return {"triggers": [group.items[index].ref for index in batch.positions]}
