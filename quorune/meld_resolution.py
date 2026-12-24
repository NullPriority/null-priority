"""Resolve the original no-target meld and preserve actual exile incarnations."""


from .continuous_effect_model import ContinuousObjectIdentity
from .errors import GameRuleError
from .meld_entry import _physical_exile_member, _printed_meld_front, commit_meld_entry, prepare_meld_entry
from .meld_model import MELD_PAIR_FIELD, MeldPairSpec, _name_key, meld_pair_effects, validate_meld_pair_instruction
from .replacement.immutable import FrozenMap
from .rules.meld_pair_shapes import meld_pair_runtime_dependencies


MELD_EXILE_COMMIT = "meld_exile_commit"


def _require_meld_program(host, item, actor, spec):
    program = host.semantics.get(item.semantic_key) if item is not None else None
    if (item is None or item.controller != actor or item.kind not in {"activated_ability", "activated_ability_copy"}
            or item.targets or item.context.get("currently_resolving") is not True or program is None
            or not host.semantic_program_is_current_trusted(program) or not meld_pair_runtime_dependencies(program)
            or tuple(map(FrozenMap, program.effects)) != tuple(map(FrozenMap, meld_pair_effects(spec)))):
        raise GameRuleError("Meld needs its original resolving activation")


def _current_source(host, item, actor):
    source = host.state.cards.get(item.source_object_id)
    if (source is None or source.logical_object_id != item.context.get("source_logical_object_id")
            or source.zone != "battlefield" or source.owner != actor or source.controller != actor or source.phased_out):
        return None
    return source


def _eligible_partner(host, card, actor, spec):
    if (card.zone != "battlefield" or card.owner != actor or card.controller != actor or card.phased_out):
        return False
    data = host._effective_card_data(card)
    return (str(data.get("name") or "") and _name_key(str(data["name"])) == _name_key(spec.partner_name)
            and "creature" in host._type_parts(str(data.get("type_line") or ""))[0])


def meld_partner_candidate_refs(host, item, actor, effect):
    spec = MeldPairSpec.from_dict(effect[MELD_PAIR_FIELD])
    _require_meld_program(host, item, actor, spec)
    source = _current_source(host, item, actor)
    if source is None:
        return ()
    return tuple(sorted(card.ref for card in host.state.cards.values()
                        if card.object_id != source.object_id and _eligible_partner(host, card, actor, spec)))


def _commit_pair_exile(host, item, effect, *, actor, spec, reason):
    from .zone_transitions import ZoneTransitionOwner

    if MELD_EXILE_COMMIT in item.context:
        raise GameRuleError("Meld already committed its original exile instruction")
    source = _current_source(host, item, actor)
    selected = ContinuousObjectIdentity(**effect["partner"])
    partner = host.state.cards.get(selected.object_id)
    if (source is None or partner is None or source.object_id == partner.object_id
            or partner.logical_object_id != selected.logical_object_id or not _eligible_partner(host, partner, actor, spec)):
        return ()
    moved = ZoneTransitionOwner(host).move_cards_simultaneously(
        ((source.object_id, "exile"), (partner.object_id, "exile")), reason=reason,
        replacement_selections=tuple(effect.get("_replacement_selections") or ()),
    )
    originals = (source.object_id, partner.object_id)
    exiled = {card.object_id: card for card in moved if card.zone == "exile" and card.is_card_object and not card.is_token}
    if len(moved) == 2 and set(exiled) == set(originals):
        item.context[MELD_EXILE_COMMIT] = [
            {"object_id": part, "logical_object_id": exiled[part].logical_object_id} for part in originals
        ]
    return tuple(card.ref for card in moved)


def _find_original_meld_pair(host, committed, actor, spec: MeldPairSpec):
    """Resolve the two sealed exile identities before reading any combined face."""
    if not isinstance(committed, (tuple, list)) or len(committed) != 2:
        raise GameRuleError("Meld requires the two recorded exile identities")
    try:
        identities = tuple(ContinuousObjectIdentity(**raw) for raw in committed)
    except (TypeError, ValueError) as exc:
        raise GameRuleError("Meld exile identity is malformed") from exc
    if identities[0].object_id == identities[1].object_id:
        raise GameRuleError("Meld requires two distinct physical exile cards")
    parts = []
    for identity, name in zip(identities, (spec.source_name, spec.partner_name), strict=True):
        try:
            card = _physical_exile_member(host, identity, actor)
        except GameRuleError:
            # A departed, hidden or replaced physical card cannot join the pair.
            return ()
        if _printed_meld_front(host, card, name) is None:
            return ()
        parts.append(card)
    return tuple(parts)


def resolve_meld_instruction(host, item, effect, *, actor, reason):
    from .zone_transitions import ZoneTransitionOwner

    instruction = {key: value for key, value in effect.items() if key != "_runtime_source"}
    spec = validate_meld_pair_instruction(instruction)
    _require_meld_program(host, item, actor, spec)
    if effect["phase"] == "exile":
        return _commit_pair_exile(host, item, effect, actor=actor, spec=spec, reason=reason)
    committed = item.context.get(MELD_EXILE_COMMIT)
    if committed is None:
        return ()
    parts = _find_original_meld_pair(host, committed, actor, spec)
    if not parts:
        return ()
    result = host.card_db.lookup(spec.result_name, fuzzy=False)
    entry = prepare_meld_entry(host, *parts, result, actor=actor)
    return commit_meld_entry(ZoneTransitionOwner(host), entry, reason=reason,
                             replacement_selections=tuple(effect.get("_replacement_selections") or ()))


def resolve_triggered_exile_and_meld(
    host, source, partner, *, actor, spec: MeldPairSpec, reason: str,
    tapped: bool | None = None, attacking_recipient=None, replacement_selections=(),
) -> tuple[str, ...]:
    """Simultaneously exile a verified physical pair and meld them into their combined face."""
    from .zone_transitions import ZoneTransitionOwner

    if (source.object_id == partner.object_id
            or source.zone != "battlefield" or partner.zone != "battlefield"
            or source.phased_out or partner.phased_out
            or source.owner != actor or source.controller != actor
            or partner.owner != actor or partner.controller != actor
            or source.is_token or partner.is_token
            or not source.is_card_object or not partner.is_card_object
            or _printed_meld_front(host, source, spec.source_name) is None
            or _printed_meld_front(host, partner, spec.partner_name) is None):
        return ()
    owner = ZoneTransitionOwner(host)
    originals = (source.object_id, partner.object_id)
    moved = owner.move_cards_simultaneously(
        ((source.object_id, "exile"), (partner.object_id, "exile")),
        reason=reason,
        replacement_selections=tuple(replacement_selections),
    )
    exiled = {card.object_id: card for card in moved if card.zone == "exile" and card.is_card_object and not card.is_token}
    if len(moved) != 2 or set(exiled) != set(originals):
        return ()
    committed = [
        {"object_id": part, "logical_object_id": exiled[part].logical_object_id}
        for part in originals
    ]
    parts = _find_original_meld_pair(host, committed, actor, spec)
    if not parts:
        return ()
    result = host.card_db.lookup(spec.result_name, fuzzy=False)
    entry = prepare_meld_entry(host, *parts, result, actor=actor)
    return commit_meld_entry(
        owner, entry, reason=reason,
        replacement_selections=tuple(replacement_selections),
        tapped=tapped,
        attacking_recipient=attacking_recipient,
    )
