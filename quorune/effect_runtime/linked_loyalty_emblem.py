"""Commit the original loyalty source's public exile receipts and entry emblem."""

from collections.abc import Mapping

from ..continuous_effect_model import ContinuousObjectIdentity
from ..continuous_effect_state import ResolutionEffectSource
from ..errors import GameRuleError
from ..replacement.immutable import FrozenMap, thaw_value
from ..rules.linked_loyalty_emblem import (
    ENTRY_FIELD, ENTRY_TEMPLATE, activation_template, is_closed_linked_loyalty_emblem_program, loyalty_exile_instructions,
)
from ..rules.linked_loyalty_emblem_play import EXILE_FIELD, LinkedLoyaltyExileReceipt
from ..selection.target_query import target_identity_matches_snapshot


def commit_linked_loyalty_entry_emblem(host, prepared, source_card):
    marker = prepared.event.payload.get(ENTRY_FIELD)
    if marker is None or source_card.zone != "battlefield":
        return
    if (not isinstance(marker, Mapping) or set(marker) != {"schema_version", "program"}
            or type(marker["schema_version"]) is not int or marker["schema_version"] != 1
            or type(marker["program"]) is not str or not marker["program"]):
        raise ValueError("Linked emblem lost its prepared entry declaration")
    program = host.semantics.get(marker["program"])
    if (program is None or not host.semantic_program_is_current_trusted(program)
            or program.provenance.get("template_id") != ENTRY_TEMPLATE
            or not is_closed_linked_loyalty_emblem_program(program)):
        raise ValueError("Linked emblem requires its original trusted entry declaration")
    from ..emblems import create_linked_loyalty_emblem

    origin = ContinuousObjectIdentity(source_card.object_id, source_card.logical_object_id)
    create_linked_loyalty_emblem(host, source_card.controller, origin)


def _original_activation(host, effect, actor):
    source = ResolutionEffectSource.from_effect(effect)
    item = next((row for row in host.state.stack if row.ref == source.stack_ref), None)
    program = host.semantics.get(item.semantic_key) if item is not None and item.semantic_key else None
    role = effect.get("role")
    if (item is None or item.kind != "activated_ability" or item.controller != actor
            or item.context.get("currently_resolving") is not True or program is None
            or program.provenance.get("template_id") != activation_template(role)
            or not host.semantic_program_is_current_trusted(program)
            or not is_closed_linked_loyalty_emblem_program(program)):
        raise ValueError("Linked exile requires its original resolving loyalty program")
    identity = ContinuousObjectIdentity(item.source_object_id, item.context.get("source_logical_object_id"))
    if source.object_id is not None and identity != ContinuousObjectIdentity(source.object_id, source.logical_object_id):
        raise ValueError("Linked exile lost its original loyalty source incarnation")
    return item, identity


def _target_candidate(host, item):
    if (len(item.targets) != 1 or not isinstance(item.targets[0], str)
            or item.context.get("targets_revalidated") is not True):
        return ()
    ref, = item.targets
    snapshot = item.context.get("target_snapshots", {}).get(ref, {})
    if (not snapshot.get("object_id") or snapshot.get("zone_change_counter") is None
            or not target_identity_matches_snapshot(host, ref, snapshot)):
        return ()
    card = host.state.cards.get(snapshot["object_id"])
    return (card.object_id,) if card is not None and card.zone == "battlefield" else ()


def _exile_candidates(host, item, role):
    if role == "target":
        return _target_candidate(host, item)
    if item.targets:
        raise ValueError("This linked loyalty exile has no target slots")
    seats = host.apnap_order()
    if role == "library_tops":
        libraries = (host.state.players[seat].zones["library"] for seat in seats)
        return tuple(cards[-1] for cards in libraries if cards)
    return tuple(object_id for seat in seats for object_id in host.state.players[seat].zones["graveyard"])


def apply_linked_loyalty_emblem_exile(host, effect, *, actor, operation, reason):
    from ..zone_transitions import ZoneTransitionOwner

    role = effect.get("role")
    try:
        instruction = loyalty_exile_instructions(role)[0]
        item, source = _original_activation(host, effect, actor)
        raw = {key: value for key, value in thaw_value(effect).items()
               if key not in {"_runtime_source", "_replacement_selections", "reason"}}
        if role == "target":
            if len(item.targets) != 1 or raw.get("card") != item.targets[0]:
                raise ValueError("Linked loyalty exile cannot replace the announced target")
            raw["card"] = "$target.0"
        if type(raw.get("schema_version")) is not int or FrozenMap(raw) != FrozenMap(instruction):
            raise ValueError("Linked loyalty exile received a changed resolution descriptor")
        candidates = _exile_candidates(host, item, role)
    except (TypeError, ValueError, KeyError) as exc:
        raise GameRuleError(str(exc)) from exc
    if not candidates:
        return ()
    originals = {object_id: host.state.cards[object_id].logical_object_id for object_id in candidates}
    moved = ZoneTransitionOwner(host).move_cards_simultaneously(
        tuple((object_id, "exile") for object_id in candidates), reason=reason, log=True,
        replacement_selections=tuple(effect.get("_replacement_selections", ())),
    )
    arrivals = []
    for card in moved:
        if (card.object_id not in originals or card.logical_object_id == originals[card.object_id]
                or card.zone != "exile" or card.face_down or not card.is_card_object):
            continue
        receipt = LinkedLoyaltyExileReceipt(source, ContinuousObjectIdentity(card.object_id, card.logical_object_id))
        card.annotations[EXILE_FIELD] = receipt.to_dict()
        arrivals.append(card.ref)
    return tuple(arrivals)
