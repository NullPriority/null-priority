"""Commit one resolving attachment choice through the canonical attachment owners."""

from ..attachments import attach_objects, attach_to_player, player_attachment_target_id
from ..rules.reconfigure import source_has_reconfigure, commit_reconfigure_attachment_effect
from ..aura import legal_aura_target_refs
from ..errors import GameRuleError
from ..rules.attachment_actions import equipment_attachment_is_legal
from ..rules.controlled_attachment_batch import CAPABILITY, COMMIT_FIELD, VERSION, controlled_attachment_set_runtime_dependencies
from ..unattachment_triggers import dispatch_unattachment, prepare_equipment_unattachment


def _retained_target(host, item, actor):
    if (item is None or item.controller != actor or actor not in host.active_seats or item.kind != "triggered_ability"
            or not item.context.get("currently_resolving") or len(item.targets) != 1):
        raise GameRuleError("The attachment set requires its original resolving triggered ability")
    program = host.semantics.get(item.semantic_key)
    if program is None or not host.semantic_program_is_current_trusted(program):
        raise GameRuleError("The attachment choice has no trusted typed source")
    try:
        if CAPABILITY not in controlled_attachment_set_runtime_dependencies(program):
            raise ValueError("The triggered ability has no controlled attachment-set instruction")
    except (TypeError, ValueError, KeyError) as exc:
        raise GameRuleError(str(exc)) from exc
    return item.targets[0]


def _eligible_attachments(host, actor, target_ref):
    cards = host.state.cards.values()
    is_player = target_ref in host.active_seats
    target = None if is_player else next((card for card in cards if card.ref == target_ref
                                           and card.zone == "battlefield" and not card.phased_out), None)
    if not is_player and target is None:
        return None, {}
    found = {}
    for card in cards:
        if card.zone != "battlefield" or card.controller != actor or card.phased_out:
            continue
        types, subtypes, _ = host._type_parts(str(host._effective_card_data(card).get("type_line") or ""))
        aura = "enchantment" in types and "aura" in subtypes
        equipment = "artifact" in types and "equipment" in subtypes
        if "battle" in types or not (aura or equipment) or aura and "creature" in types:
            continue
        if equipment and (target is None or not equipment_attachment_is_legal(host, card, target)):
            continue
        if aura:
            spec = host._compiled_enchant_spec(card)
            if spec is None or target_ref not in legal_aura_target_refs(host, card, spec, controller=actor, as_target=False):
                continue
        found[card.ref] = (card, "equipment" if equipment else "aura")
    return target, found


def attachment_set_candidate_refs(host, item, *, actor):
    target_ref = _retained_target(host, item, actor)
    _target, candidates = _eligible_attachments(host, actor, target_ref)
    return tuple(sorted(candidates))


def eligible_equipment_for_creature(host, actor, target_ref):
    target, ready = _eligible_attachments(host, actor, target_ref)
    return target, {ref: card for ref, (card, kind) in ready.items() if kind == "equipment"}


def eligible_equipment_for_creature(host, actor, target_ref):
    target, ready = _eligible_attachments(host, actor, target_ref)
    return target, {ref: card for ref, (card, kind) in ready.items() if kind == "equipment"}


def commit_legal_object_attachment(host, actor, attachment, creature, attachment_kind, reason, *, legacy_equipment_shape=False, known_reconfigure=None):
    if known_reconfigure is not None and type(known_reconfigure) is not bool:
        raise ValueError("The pre-move reconfigure snapshot must be boolean")
    has_reconfigure = (attachment_kind == 'equipment' and source_has_reconfigure(host, attachment)
                       if known_reconfigure is None else known_reconfigure)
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
    if aura.attached_to == player_attachment_target_id(target):
        return
    transition = attach_to_player(host.state.cards, host.state.players, aura, target,
                                  source_timestamp=host._next_zone_timestamp())
    if transition.changed:
        host._log(actor, "attachment.attach", f"{aura.ref} became attached to {target}.",
                  {"attachment": aura.ref, "attachment_kind": "aura", "player": target, "reason": reason},
                  importance=2, changed_objects=[aura.object_id], changed_players=[target])


def apply_attachment_set(host, effect, *, actor, reason):
    if (set(effect) - {"_runtime_source"} != {"op", COMMIT_FIELD, "stack", "target", "selected"}
            or effect["op"] != "attach" or type(effect[COMMIT_FIELD]) is not int or effect[COMMIT_FIELD] != VERSION):
        raise GameRuleError("The attachment set commit requires its exact accepted choice")
    item = next((entry for entry in host.state.stack if entry.ref == effect["stack"]), None)
    target_ref = _retained_target(host, item, actor)
    if target_ref is None or target_ref != effect["target"]:
        raise GameRuleError("The attachment set lost its announced target")
    target, available = _eligible_attachments(host, actor, target_ref)
    selected = effect["selected"]
    if (not isinstance(selected, (list, tuple)) or not selected
            or any(not isinstance(row, (list, tuple)) or len(row) != 2 or any(type(value) is not str for value in row)
                   for row in selected)
            or len({ref for ref, _ in selected}) != len(selected)
            or any(ref not in available or available[ref][0].logical_object_id != identity for ref, identity in selected)):
        raise GameRuleError("The chosen attachments are no longer the original eligible incarnations")
    moves = tuple(available[ref] for ref, _ in selected)
    if target is None:
        for card, _kind in moves:
            _commit_player_reattachment(host, actor, card, target_ref, reason)
        return
    return commit_object_attachment_moves(host, actor, target, moves, reason)


def commit_object_attachment_moves(host, actor, target, moves, reason):
    former = [prepare_equipment_unattachment(host, card) for card, _kind in moves
              if card.attached_to != target.object_id]
    for card, kind in moves:
        commit_legal_object_attachment(host, actor, card, target, kind, reason)
    for occurrence in former:
        dispatch_unattachment(host, occurrence)
