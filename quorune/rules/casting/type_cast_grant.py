"""Adapt grouped free exile permissions to typed cast options."""
from ...native_rules import native
from .model import CastProposalError


def apply_receipt(host, actor, effect):
    from ...errors import GameRuleError
    from ...fixed_top_exile import (
        TYPE_GRANT_CAPABILITY, fixed_top_exile_result_rows, type_grant_instruction,
    )

    source = effect.get("_runtime_source") or {}
    item = next((s for s in host.state.stack if s.ref == source.get("stack_ref")), None)
    program = host.semantics.get(item.semantic_key) if item and item.semantic_key else None
    receipt = effect["type_exile_receipt"]
    if (set(effect) - {"reason", "_runtime_source"} != {"op", "player", "type_exile_receipt"}
            or effect["op"] != "grant_cast_permission" or effect["player"] != actor
            or item is None or item.controller != actor or item.kind not in {"spell", "spell_copy"}
            or item.targets or item.context.get("currently_resolving") is not True
            or program is None or not host.semantic_program_is_current_trusted(program)
            or TYPE_GRANT_CAPABILITY not in program.capability_dependencies
            or tuple(program.effects) != (type_grant_instruction(),)
            or receipt.get("instruction") != type_grant_instruction(actor)):
        raise GameRuleError("Type-limited cast permission requires its original resolving spell")
    cards = []
    for owner, identity in fixed_top_exile_result_rows(receipt):
        card = host.state.cards.get(identity.object_id)
        if (card and card.owner == owner and card.zone == "exile" and card.is_card_object
                and not card.face_down and card.ref == identity.ref
                and card.logical_object_id == identity.logical_object_id):
            cards.append(card)
    grant_group(host, actor, cards, item.ref)
    return tuple(card.ref for card in cards)


def grant_group(host, seat, cards, resolution):
    from ...impulse_access import grant_temporary_cast_permission
    from ...impulse_access_model import ImpulseAccessDuration, TemporaryCastPermissionGrant

    cards = tuple(cards)
    objects = [card.logical_object_id for card in cards]
    grant = TemporaryCastPermissionGrant(
        seat, ImpulseAccessDuration.END_OF_TURN, None, True, resolution,
    )
    for card in cards:
        grant_temporary_cast_permission(
            host, card=card, grant=grant, reason="One spell per nonland type",
            exclusive_free_cast=True, exile_incarnation=card.logical_object_id,
        )
        card.annotations["temporary_play_permission"]["type_group"] = {
            "objects": list(objects), "spent": [],
        }


def _allowances(host, seat, card, permission, line, resolution, selected=None):
    group = permission["type_group"]
    return native.exile_type_allowances(
        (permission["source"], permission["player"], permission["turn_sequence"]),
        (resolution, seat, host.state.turn_sequence),
        group["objects"], card.logical_object_id, group["spent"], line or "", selected,
    )


def type_options(host, seat, card, permission, line, base):
    if not permission or "type_group" not in permission:
        return base
    if line is None:
        line = str(host._effective_card_data(card).get("type_line") or "")
    resolution = permission["source"]
    choices = _allowances(host, seat, card, permission, line, resolution)
    return [
        {**option, "id": f'{option["id"]}:type:{kind}',
         "label": f'{option["label"]} as {kind}', "exile_type_use": [resolution, kind]}
        for option in base if option["id"] == "without_mana_cost"
        for kind in choices or ()
    ]


def reserve_type_use(host, proposal, card, option):
    use = option.get("exile_type_use")
    if use is None:
        return
    permission = host._temporary_play_permission(proposal.seat, card)
    if permission and "type_group" in permission:
        spent = _allowances(host, proposal.seat, card, permission, proposal.type_line, *use)
        if spent is not None:
            group = permission["type_group"]
            peers = []
            for other in host.state.cards.values():
                peer = other.annotations.get("temporary_play_permission")
                if (peer and peer.get("source") == permission["source"]
                        and peer.get("type_group") == group
                        and other.logical_object_id in group["objects"]):
                    peers.append(peer)
            for peer in peers:
                peer["type_group"]["spent"] = list(spent)
            return
    raise CastProposalError("Stale exile type allowance", reason="stale_exile_type")
