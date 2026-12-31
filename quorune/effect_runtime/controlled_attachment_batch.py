"""Commit one resolving attachment choice through the canonical attachment owners."""

from collections.abc import Mapping
from dataclasses import dataclass

from ..attachments import renew_attachment_stickers, validate_attachment_sources, attach_objects, attach_to_player, player_attachment_target_id
from ..rules.reconfigure import source_has_reconfigure, commit_reconfigure_attachment_effect
from ..errors import GameRuleError
from ..rules.controlled_attachment_batch import (
    CAPABILITY, COMMIT_FIELD, SELF_VERSION, VERSION, controlled_attachment_set_runtime_dependencies,
)
from ..unattachment_triggers import dispatch_unattachment, prepare_equipment_unattachment


def _retained_target(host, item, actor, *, expected_version=None):
    if (item is None or item.controller != actor or actor not in host.active_seats or item.kind != "triggered_ability"
            or not item.context.get("currently_resolving")):
        raise GameRuleError("The attachment set requires its original resolving triggered ability")
    program = host.semantics.get(item.semantic_key)
    if program is None or not host.semantic_program_is_current_trusted(program):
        raise GameRuleError("The attachment choice has no trusted typed source")
    try:
        if CAPABILITY not in controlled_attachment_set_runtime_dependencies(program):
            raise ValueError("The triggered ability has no controlled attachment-set instruction")
    except (TypeError, ValueError, KeyError) as exc:
        raise GameRuleError(str(exc)) from exc
    effect_version = program.effects[0]["schema_version"]
    if expected_version is not None and effect_version != expected_version:
        raise GameRuleError("The attachment set commit version does not match its triggered ability")
    if effect_version == SELF_VERSION:
        if item.targets:
            raise GameRuleError("The self-entry attachment set must not announce targets")
        object_id = str(getattr(item, "source_object_id", None) or "")
        logical_id = str(item.context.get("source_logical_object_id") or "")
        source = host.state.cards.get(object_id)
        if (source is None or source.zone != "battlefield" or source.phased_out
                or not logical_id or source.logical_object_id != logical_id
                or source.ref in host.active_seats):
            return None
        return source.ref
    if len(item.targets) != 1:
        raise GameRuleError("The attachment set requires its original resolving triggered ability")
    from ..selection.target_query import target_identity_matches_snapshot

    ref = item.targets[0]
    snapshots = item.context.get("target_snapshots")
    snapshot = snapshots.get(ref) if isinstance(snapshots, Mapping) else None
    if (not isinstance(snapshot, Mapping)
            or (ref not in host.active_seats and "zone_change_counter" not in snapshot)
            or not target_identity_matches_snapshot(host, ref, snapshot)):
        raise GameRuleError("The attachment choice lost its original target incarnation")
    return ref


def _eligible_attachments(host, actor, target_ref):
    from .zones_and_attachments import (
        _aura_destination_is_legal, _resolved_attachment_kinds, _attachment_target_is_legal,
    )

    cards = host.state.cards.values()
    is_player = target_ref in host.active_seats
    # Never resolve a snapshot to the first of several objects with the same public ref.
    from ..aura.runtime import aura_target_identities

    if not is_player and not any(card.ref == target_ref for card in cards):
        return None, {}
    aura_target_identities(host, (target_ref,))
    target = None if is_player else next((card for card in cards if card.ref == target_ref
                                           and card.zone == "battlefield" and not card.phased_out), None)
    if not is_player and target is None:
        return None, {}
    found = {}
    for card in cards:
        if card.zone != "battlefield" or card.controller != actor or card.phased_out:
            continue
        kinds = _resolved_attachment_kinds(host, card, None)
        if not ("equipment" in kinds or "aura" in kinds):
            continue
        if is_player:
            if kinds != ("aura",) or not _aura_destination_is_legal(host, card, target_ref):
                continue
        elif not all(_attachment_target_is_legal(host, card, target, attachment_kind=kind)
                     for kind in kinds):
            continue
        found[card.ref] = (card, kinds[0])
    if found:
        aura_target_identities(host, tuple(found))
    return target, found


def attachment_set_candidate_refs(host, item, *, actor):
    target_ref = _retained_target(host, item, actor)
    if target_ref is None:
        return ()
    _target, candidates = _eligible_attachments(host, actor, target_ref)
    return tuple(sorted(candidates))


def eligible_equipment_for_creature(host, actor, target_ref):
    target, ready = _eligible_attachments(host, actor, target_ref)
    return target, {ref: card for ref, (card, kind) in ready.items() if kind == "equipment"}


def commit_legal_object_attachment(host, actor, attachment, creature, attachment_kind, reason, *, legacy_equipment_shape=False, known_reconfigure=None):
    if known_reconfigure is not None and type(known_reconfigure) is not bool:
        raise ValueError("The pre-move reconfigure snapshot must be boolean")
    has_reconfigure = (attachment_kind == 'equipment' and source_has_reconfigure(host, attachment)
                       if known_reconfigure is None else known_reconfigure)
    validate_attachment_sources(host.state.cards, host.state.players, (attachment,))
    transition = attach_objects(
        host.state.cards,
        attachment,
        creature,
        source_timestamp=(
            attachment.zone_timestamp
            if attachment.attached_to == creature.object_id
            else host._next_zone_timestamp()
        ),
        players=host.state.players,
    )
    if not transition.changed:
        return creature.ref
    renew_attachment_stickers(host, attachment, transition)
    if has_reconfigure:
        commit_reconfigure_attachment_effect(host, attachment, creature)
    host._log(
        actor,
        "attachment.attach",
        f"{attachment.ref} became attached to {creature.ref}.",
        (
            {
                "equipment": attachment.ref,
                "creature": creature.ref,
                "reason": reason,
            }
            if legacy_equipment_shape
            else {
                "attachment": attachment.ref,
                "attachment_kind": attachment_kind,
                "creature": creature.ref,
                "reason": reason,
            }
        ),
        importance=2,
        changed_objects=[
            attachment.object_id,
            creature.object_id,
        ],
    )
    return creature.ref


def _commit_player_reattachment(host, actor, aura, target, reason):
    validate_attachment_sources(host.state.cards, host.state.players, (aura,))
    if aura.attached_to == player_attachment_target_id(target):
        return
    transition = attach_to_player(host.state.cards, host.state.players, aura, target,
                                  source_timestamp=host._next_zone_timestamp())
    renew_attachment_stickers(host, aura, transition)
    if transition.changed:
        host._log(actor, "attachment.attach", f"{aura.ref} became attached to {target}.",
                  {"attachment": aura.ref, "attachment_kind": "aura", "player": target, "reason": reason},
                  importance=2, changed_objects=[aura.object_id], changed_players=[target])


@dataclass(frozen=True, slots=True)
class AttachmentTimestampOrder:
    """CR 613.7m. One resolving controller orders its own selected incarnations."""

    controller: str
    subjects: tuple[tuple[str, str], ...]

    @classmethod
    def from_selection(cls, actor, selected):
        if (not isinstance(selected, (list, tuple)) or not selected
                or any(not isinstance(row, (list, tuple)) or len(row) != 2
                       or any(type(value) is not str or not value for value in row)
                       for row in selected)
                or len({ref for ref, _ in selected}) != len(selected)):
            raise GameRuleError("Malformed attachment timestamp choice")
        return cls(actor, tuple((ref, identity) for ref, identity in selected))

    def resolve(self, available):
        moves = []
        for ref, identity in self.subjects:
            move = available.get(ref)
            if (move is None or move[0].ref != ref or move[0].controller != self.controller
                    or move[0].logical_object_id != identity):
                raise GameRuleError("The chosen attachments are no longer the original eligible incarnations")
            moves.append(move)
        return tuple(moves)


def apply_attachment_set(host, effect, *, actor, reason):
    if (set(effect) - {"_runtime_source"} != {"op", COMMIT_FIELD, "stack", "target", "selected"}
            or effect["op"] != "attach" or type(effect[COMMIT_FIELD]) is not int
            or effect[COMMIT_FIELD] not in (VERSION, SELF_VERSION)):
        raise GameRuleError("The attachment set commit requires its exact accepted choice")
    matches = [entry for entry in host.state.stack if entry.ref == effect["stack"]]
    if len(matches) != 1 or matches[0] is not host.state.stack[-1]:
        raise GameRuleError("Attachment order requires one current resolving stack object")
    item, = matches
    version = effect[COMMIT_FIELD]
    target_ref = _retained_target(host, item, actor, expected_version=version)
    if target_ref is None or target_ref != effect["target"]:
        raise GameRuleError("The attachment set lost its announced target")
    target, available = _eligible_attachments(host, actor, target_ref)
    if version == SELF_VERSION and target is None:
        raise GameRuleError("The self-entry attachment set requires its original permanent")
    order = AttachmentTimestampOrder.from_selection(actor, effect["selected"])
    moves = order.resolve(available)
    if target is None:
        validate_attachment_sources(host.state.cards, host.state.players, tuple(card for card, _ in moves))
        for card, _kind in moves:
            _commit_player_reattachment(host, actor, card, target_ref, reason)
        return
    return commit_object_attachment_moves(host, actor, target, moves, reason)


def commit_object_attachment_moves(host, actor, target, moves, reason):
    moves = tuple(moves)
    validate_attachment_sources(host.state.cards, host.state.players, tuple(card for card, _ in moves))
    former = [prepare_equipment_unattachment(host, card) for card, _kind in moves
              if card.attached_to != target.object_id]
    # Determine abilities for the entire batch before any move changes layers.
    snapshots = tuple((card, kind, kind == "equipment" and source_has_reconfigure(host, card))
                      for card, kind in moves)
    for card, kind, reconfigure in snapshots:
        commit_legal_object_attachment(host, actor, card, target, kind, reason,
                                       known_reconfigure=reconfigure)
    for occurrence in former:
        dispatch_unattachment(host, occurrence)


def commit_attachment_selection(host, effect, *, actor, reason):
    """Route each batch by its own completion marker, leaving ordinary attach untouched."""
    from ..rules.attachment_reassignment import COMMIT_FIELD as reassign, commit_attachment_reassignment
    from ..rules.vehicle_dwarf_equipment import COMMIT_FIELD as dwarf, apply_equipment_result
    from ..semantic_runtime.goldwardens_gambit_runtime import DISTINCT_EQUIPMENT_COMMIT, commit_distinct_equipment

    for marker, commit in ((DISTINCT_EQUIPMENT_COMMIT, commit_distinct_equipment),
                           (reassign, commit_attachment_reassignment),
                           (dwarf, apply_equipment_result), (COMMIT_FIELD, apply_attachment_set)):
        if marker in effect:
            return True, commit(host, effect, actor=actor, reason=reason)
    return False, None


def equipment_choice_candidates(host, item, actor, effect):
    from ..rules.vehicle_dwarf_equipment import OPERATION as dwarf, equipment_candidates
    from ..semantic_runtime.goldwardens_gambit_runtime import GOLDWARDENS_GAMBIT_OP, distinct_equipment_candidates
    from ..rules.controlled_attachment_batch import OPERATION as controlled_set

    operation = effect.get("op")
    if operation == GOLDWARDENS_GAMBIT_OP:
        return distinct_equipment_candidates(host, item, actor, effect)
    if operation == dwarf and "recipient" in effect:
        return equipment_candidates(host, item, actor, effect)
    if operation == controlled_set:
        return attachment_set_candidate_refs(host, item, actor=actor)
    return None
