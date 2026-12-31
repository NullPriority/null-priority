"""Narrow CR607 exile-link owner; source departure is not a duration return."""
from __future__ import annotations

from dataclasses import dataclass

from .errors import GameRuleError
from .continuous_effect_model import ContinuousObjectIdentity
from .linked_ability_exile_model import (
    LINKED_ABILITY_EXILE_ANNOTATION, LinkedAbilityExile, linked_exile_objects,
)
from .linked_exile_return_model import ExiledObjectIdentity, LinkedExileReturnSpec, LinkedFadingScope
from .linked_exile_return import linked_arrivals, require_linked_subjects, return_linked_exiled_objects
from .zone_transitions import ZoneTransitionOwner


def _stored_links(card):
    raw = card.annotations.get(LINKED_ABILITY_EXILE_ANNOTATION, [])
    if not isinstance(raw, list):
        raise GameRuleError('Linked ability exile payload must be a closed list')
    try:
        links = tuple(LinkedAbilityExile.from_dict(value) for value in raw)
    except (TypeError, ValueError) as exc:
        raise GameRuleError(str(exc)) from exc
    if any(link.exiled.object_id != card.object_id or link.exiled.ref != card.ref for link in links):
        raise GameRuleError('An exile-link payload belongs to a different physical object')
    if len(set(links)) != len(links):
        raise GameRuleError('Duplicate linked exile record')
    return tuple(link for link in links if link.exiled.matches_exiled_card(card))


def card_has_current_exile_link(card, *, source_incarnation: str | None, ability_pair: str) -> bool:
    """Check this card's current exile incarnation against one source ability pair."""
    if (type(source_incarnation) is not str or not source_incarnation
            or type(ability_pair) is not str or not ability_pair.strip()
            or ability_pair != ability_pair.strip()):
        return False
    return any(
        link.source.logical_object_id == source_incarnation and link.ability_pair == ability_pair
        for link in _stored_links(card)
    )


def opposing_draw_viewer(card):
    """The look grant survives source departure, but never an exile zone change."""
    from .rules.linked_exile_play import is_opposing_draw_pair

    seat = card.annotations.get("opposing_draw_exiler")
    if (type(seat) is not str or not seat or seat == card.owner or card.zone != "exile"
            or not card.is_card_object or card.face_down and tuple(card.known_to) != (seat,)):
        return None
    return seat if any(is_opposing_draw_pair(link.ability_pair) for link in _stored_links(card)) else None


def can_play_opposing_draw_card(card, *, seat, source_incarnation, ability_pair):
    from .rules.linked_exile_play import is_opposing_draw_pair

    return (is_opposing_draw_pair(ability_pair) and type(seat) is str and opposing_draw_viewer(card) == seat
            and card_has_current_exile_link(card, source_incarnation=source_incarnation, ability_pair=ability_pair))


def exile_opposing_draw_top(host, *, owner, player, source, ability_pair, reason):
    from .rules.linked_exile_play import is_opposing_draw_pair
    from .rules.private_opponent_top_exile import exile_opponents

    if not is_opposing_draw_pair(ability_pair) or owner not in exile_opponents(host, player):
        raise GameRuleError("The chosen library must belong to a current opponent")
    library = host.state.players[owner].zones["library"]
    if not library:
        return ()
    card = host.state.cards[library[-1]]
    if card.zone != "library" or card.owner != owner or not card.is_card_object:
        raise GameRuleError("A draw replacement lost its opposing library top")
    moved = ZoneTransitionOwner(host).move_card(
        card.object_id, "exile", reason=reason, unviewed_library_exile=True, semantic_events=True,
    )
    if moved.zone != "exile":
        return ()
    if not moved.face_down or moved.object_id != card.object_id or not moved.is_card_object:
        raise GameRuleError("Opposing library exile lost its private arrival")
    record_linked_ability_exile(host, source=source, ability_pair=ability_pair,
                                objects=(ExiledObjectIdentity(moved.object_id, moved.ref, moved.logical_object_id),))
    moved.known_to = [player]
    moved.annotations["opposing_draw_exiler"] = player
    return (moved.object_id,)


def public_linked_exile_refs(source, cards, is_public):
    """Expose public links only while both zone objects still match."""
    for object_id, card in cards.items():
        if (object_id != card.object_id or card.zone != "exile" or card.face_down or card.is_token or card.is_spell_copy
                or LINKED_ABILITY_EXILE_ANNOTATION not in card.annotations or not is_public(card)):
            continue
        if any(link.source.object_id == source.object_id
               and link.source.logical_object_id == source.logical_object_id
               for link in _stored_links(card)):
            yield card.ref


def _require_linked_pair(source, ability_pair):
    if (not isinstance(source, ContinuousObjectIdentity) or type(ability_pair) is not str
            or not ability_pair.strip() or ability_pair != ability_pair.strip()):
        raise GameRuleError('Exile links require an exact original source and ability pair')


def record_linked_ability_exile(host, *, source, ability_pair, objects):
    """Record only actual exile incarnations after canonical movement commits."""
    return _write_exile_links(_pending_exile_links(host, source, ability_pair, objects))


@dataclass(frozen=True, slots=True)
class _PendingLink:
    host: object
    card: object
    retained: tuple[LinkedAbilityExile, ...]
    link: LinkedAbilityExile

    def validate(self):
        arrival = self.link.exiled
        if (self.host.state.cards.get(arrival.object_id) is not self.card
                or not arrival.matches_exiled_card(self.card)
                or self.retained != _stored_links(self.card)):
            raise GameRuleError("Exile-link reservation changed before commit")


def _pending_exile_links(host, source, ability_pair, objects):
    _require_linked_pair(source, ability_pair)
    pending = []
    objects = tuple(objects)
    if any(not isinstance(identity, ExiledObjectIdentity) for identity in objects):
        raise GameRuleError('An exile link requires its actual typed incarnation')
    try:
        # Live retention must obey the same uniqueness contract as replay.
        arrivals = ExiledObjectIdentity.decode_batch([identity.to_dict() for identity in objects])
    except ValueError as exc:
        raise GameRuleError('An exile-link batch cannot repeat an object, ref or incarnation') from exc
    for identity in arrivals:
        card = host.state.cards.get(identity.object_id)
        if not identity.matches_exiled_card(card):
            raise GameRuleError('An exile link cannot bind an absent or changed object')
        try:
            link = LinkedAbilityExile(source, ability_pair, identity)
        except ValueError as exc:
            raise GameRuleError(str(exc)) from exc
        retained = _stored_links(card)
        if link not in retained:
            pending.append(_PendingLink(host, card, retained, link))
    return pending


def _write_exile_links(pending, *, entry_source=None):
    # Entry components reserve disjoint subjects. Two pending snapshots
    # for one card would silently overwrite the first producer's link.
    staged = {}
    reservations = tuple(pending)
    for reservation in reservations:
        reservation.validate()
        card = reservation.card
        links = (*reservation.retained, reservation.link)
        if card.object_id in staged:
            raise GameRuleError("Exile-link components cannot reserve the same subject")
        staged[card.object_id] = (card, [link.to_dict() for link in links], links[-1].exiled)
    # Check each registry once, before any new link becomes observable.
    # Separate producer commits must not alias an earlier arrival.
    registries = {id(row.host.state.cards): row.host.state.cards for row in reservations}
    for registry in registries.values():
        _registered_arrivals(registry)
    if entry_source is not None:
        retain_linked_graveyard_entry_source(entry_source)
    for card, payload, _ in staged.values():
        card.annotations[LINKED_ABILITY_EXILE_ANNOTATION] = payload
    return tuple(identity for _, _, identity in staged.values())


@dataclass(frozen=True, slots=True)
class ExileGroupKey:
    source: ContinuousObjectIdentity
    ability_pair: str

    def __post_init__(self):
        _require_linked_pair(self.source, self.ability_pair)


def _registered_arrivals(registry):
    arrivals = linked_arrivals(registry.values())
    result = []
    for arrival in arrivals:
        card = registry.get(arrival.object_id)
        if not arrival.matches_exiled_card(card):
            raise GameRuleError("An exile arrival must match its physical registry key")
        result.append((arrival, card))
    return result


def current_exile_groups(host):
    """Private index. Own abilities follow a singleton arrival even on linked cards."""
    groups = {}
    for arrival, card in _registered_arrivals(host.state.cards):
        groups[arrival] = (arrival,)
        for link in _stored_links(card):
            groups.setdefault(ExileGroupKey(link.source, link.ability_pair), []).append(link)
    return groups


@dataclass(frozen=True, slots=True)
class LinkedExileSnapshot:
    objects: tuple[ExiledObjectIdentity, ...]

    def each(self, project):
        """One projected answer or copy input per arrival, retaining equal answers."""
        return tuple(project(identity) for identity in self.objects)

    def variable(self, characteristic):
        return sum(self.each(characteristic))

    def choose(self, identity, *, controller, actor):
        if (type(controller) is not str or not controller or actor != controller
                or not isinstance(identity, ExiledObjectIdentity) or identity not in self.objects):
            raise GameRuleError("A linked choice requires its controller and a current arrival")
        return identity


def linked_exile_snapshot(host, *, source, ability_pair):
    key = ExileGroupKey(source, ability_pair)
    groups = current_exile_groups(host)
    arrivals = (row for row in groups if isinstance(row, ExiledObjectIdentity))
    return LinkedExileSnapshot(linked_exile_objects(
        groups.get(key, ()), source=source, ability_pair=ability_pair, current_exiled=arrivals,
    ))


def current_linked_ability_exile(host, *, source, ability_pair):
    return linked_exile_snapshot(host, source=source, ability_pair=ability_pair).objects


def exile_for_linked_ability(host, *, card, source, ability_pair, reason, replacement_selections=(), triggered_movement_cause=None):
    """Commit one admitted subject and retain only its actual exile incarnation."""
    return exile_batch_for_linked_ability(
        host, cards=(card,), source=source, ability_pair=ability_pair, reason=reason,
        replacement_selections=replacement_selections, triggered_movement_cause=triggered_movement_cause,
    )


def _record_copy_exile(host, result, *, source: ContinuousObjectIdentity, ability_pair: str):
    """The exile survives departure, but only the original source can retain copy forms."""
    record_linked_ability_exile(
        host, source=source, ability_pair=ability_pair,
        objects=(ExiledObjectIdentity(result.object_id, result.object_ref, result.logical_object_id),),
    )
    current = host.state.cards.get(source.object_id)
    if (current is not None and current.zone == "battlefield"
            and current.logical_object_id == source.logical_object_id):
        from .entry_results import retain_linked_copy_forms

        retain_linked_copy_forms(current)


def exile_graveyard_card_for_linked_ability(
    host, *, object_ref, source, ability_pair, actor, reason, replacement_selections=(),
):
    """Link the actual exile incarnation produced by the canonical graveyard move."""
    from .public_zone_moves import exile_public_graveyard_card_transition

    _require_linked_pair(source, ability_pair)
    result = exile_public_graveyard_card_transition(
        host, object_ref, actor=actor, reason=reason, replacement_selections=replacement_selections,
    )
    if result.actual_destination == "exile":
        _record_copy_exile(host, result, source=source, ability_pair=ability_pair)
    return result.object_ref


def exile_permanent_for_linked_activation(host, intent):
    from .permanent_exile import exile_permanent

    _require_linked_pair(intent.linked_source, intent.linked_pair)
    result = exile_permanent(
        host, intent.object_ref, actor=intent.actor, reason=intent.reason,
        replacement_selections=intent.replacement_selections,
    )
    card = host.state.cards.get(result.object_id)
    if result.exiled and card is not None and not card.is_token and not card.is_spell_copy:
        _record_copy_exile(host, result, source=intent.linked_source, ability_pair=intent.linked_pair)
    return result


def exile_batch_for_linked_ability(host, *, cards, source, ability_pair, reason, replacement_selections=(), triggered_movement_cause=None):
    """Move the selected batch once before retaining its actual exiled members."""
    _require_linked_pair(source, ability_pair)
    cards = tuple(cards)
    if not cards:
        return ()
    require_linked_subjects(host, cards)
    moved = ZoneTransitionOwner(host).move_cards_simultaneously(
        tuple((card.object_id, "exile") for card in cards),
        reason=reason, replacement_selections=replacement_selections, triggered_movement_cause=triggered_movement_cause,
    )
    actual = linked_arrivals(moved)
    record_linked_ability_exile(host, source=source, ability_pair=ability_pair, objects=actual)
    return tuple(value.ref for value in moved)


def return_linked_ability_exile(host, *, source, ability_pair, actor, reason,
                               replacement_selections=(), aura_target_refs=None, owner_order=(), tapped=False,
                               to_hand=False):
    """Resolve a linked return only when its actual returning ability resolves."""
    snapshot = linked_exile_snapshot(host, source=source, ability_pair=ability_pair)
    objects = snapshot.objects
    if owner_order:
        ranks = {seat: index for index, seat in enumerate(owner_order)}
        objects = tuple(sorted(objects, key=lambda value: ranks.get(host.state.cards[value.object_id].owner, len(ranks))))
    if to_hand:
        returned = ZoneTransitionOwner(host).move_cards_simultaneously(
            tuple((value.object_id, "hand") for value in objects if host.state.cards[value.object_id].owner in owner_order),
            reason=reason, replacement_selections=replacement_selections,
        )
        return [card.ref for card in returned]
    return return_linked_exiled_objects(host, {
        'op': 'return_linked_exiled_objects',
        'objects': list(LinkedExileSnapshot(objects).each(ExiledObjectIdentity.to_dict)),
        'spec': LinkedExileReturnSpec(tapped=tapped).to_dict(),
        **({'_replacement_selections': replacement_selections} if replacement_selections else {}),
        **({'_aura_target_refs': aura_target_refs} if aura_target_refs else {}),
    }, actor=actor, operation='return_linked_exiled_objects', reason=reason)


def resolve_linked_ability_instruction(host, item, effect, *, actor, reason, spec=None):
    if effect.get("phase") not in ("exile", "return"):
        raise GameRuleError("Unknown linked ability phase")
    scope = spec.fading_scope if spec is not None else None
    activation = scope is not None and effect["phase"] == "exile"
    if item.kind != ("activated_ability" if activation else "triggered_ability") or item.controller != actor:
        raise GameRuleError("A linked ability instruction requires its matching resolving ability")
    try:
        source = ContinuousObjectIdentity(item.source_object_id, item.context.get("source_logical_object_id"))
    except ValueError as exc:
        raise GameRuleError("A linked ability instruction lost its original source") from exc
    pair = effect.get("binding_id")
    _require_linked_pair(source, pair)
    selections = tuple(effect.get("_replacement_selections", ()))
    if effect["phase"] == "return":
        return return_linked_ability_exile(host, source=source, ability_pair=pair, actor=actor, reason=reason,
            replacement_selections=selections, aura_target_refs=effect.get("_aura_target_refs"),
            owner_order=host.apnap_order(), tapped=spec.tapped if spec is not None else False,
            to_hand=spec is not None and spec.linked_ability_returns_to_hand)
    refs = effect["cards"]
    refs = (refs,) if isinstance(refs, str) else refs or ()
    if activation:
        if (item.context.get("currently_resolving") is not True
                or item.context.get("targets_revalidated") is not True or len(item.targets) != 1):
            raise GameRuleError("A linked Fading activation lost its revalidated target")
        if scope is LinkedFadingScope.OPPONENT_HAND:
            opponent, = item.targets
            if opponent == actor or opponent not in host.apnap_order() or len(refs) > 1:
                raise GameRuleError("A linked hand exile requires its chosen opponent's card")
            if not refs:
                return []
            card = host._resolve_object(opponent, refs[0], zones={"hand"}, owned_only=True)
            return list(exile_for_linked_ability(
                host, card=card, source=source, ability_pair=pair, reason=reason,
                replacement_selections=selections,
            ))
        if tuple(refs) != tuple(item.targets):
            raise GameRuleError("A linked Fading exile requires the revalidated permanent")
    from .semantic_runtime.triggered_token_movement import capture_triggered_token_move_cause

    cause = capture_triggered_token_move_cause(host, item, actor)
    if spec is not None and spec.batch_departure_scope is not None:
        from .rules.linked_batch_departure_return import select_linked_batch_departure_cards

        cards = select_linked_batch_departure_cards(
            host, item, source, spec.batch_departure_scope, refs, actor=actor,
        )
        return list(exile_batch_for_linked_ability(
            host, cards=cards, source=source, ability_pair=pair, reason=reason,
            replacement_selections=selections, triggered_movement_cause=cause,
        ))
    if not refs:
        return []
    if len(refs) != 1 or type(refs[0]) is not str or not refs[0]:
        raise GameRuleError("A linked exile requires its one legal target")
    card = host._resolve_object(actor, refs[0], zones={"battlefield"})
    if card.phased_out:
        raise GameRuleError("A linked exile target is phased out")
    if activation and scope.value not in host._effective_type_parts(card)[0]:
        raise GameRuleError("A linked Fading exile lost its required target type")
    return list(exile_for_linked_ability(host, card=card, source=source, ability_pair=pair, reason=reason,
                                         replacement_selections=selections, triggered_movement_cause=cause))


def retain_linked_graveyard_entry_source(card):
    """Keep the entry's native ability instance on this physical object."""
    from .rules.linked_graveyard_entry import LINKED_GRAVEYARD_ENTRY_SOURCE_FIELD, linked_graveyard_entry_scope

    card.annotations[LINKED_GRAVEYARD_ENTRY_SOURCE_FIELD] = linked_graveyard_entry_scope(card)


def expire_linked_graveyard_entry_source(card, expiry=None):
    from .rules.linked_graveyard_entry import LINKED_GRAVEYARD_ENTRY_SOURCE_FIELD

    retained = card.annotations.get(LINKED_GRAVEYARD_ENTRY_SOURCE_FIELD)
    if retained is not None and (expiry is None or retained["expiry"] == expiry.value):
        card.annotations.pop(LINKED_GRAVEYARD_ENTRY_SOURCE_FIELD)


def commit_linked_graveyard_entry(host, prepared, card):
    from .rules.linked_exile_copy import LINKED_EXILE_COPY_PAIR
    from .rules.linked_graveyard_entry import (
        LINKED_VEHICLE_IMPRINT_PAIR, LINKED_VEHICLE_IMPRINT_VERSION, linked_graveyard_entry_receipts,
    )

    if card.zone != "battlefield":
        return
    source = ContinuousObjectIdentity(card.object_id, card.logical_object_id)
    receipts = linked_graveyard_entry_receipts(prepared.event, prepared.graveyard_copy_exiles)
    # Components reserve disjoint cards. Validate live objects and retained
    # annotations for *both* pairs before publishing either pair or its scope.
    pending = []
    for version, pair in ((1, LINKED_EXILE_COPY_PAIR), (LINKED_VEHICLE_IMPRINT_VERSION, LINKED_VEHICLE_IMPRINT_PAIR)):
        identities = tuple(identity for receipt in receipts if receipt.selection.version == version
                           for identity in receipt.actual_exiled)
        if identities:
            pending.extend(_pending_exile_links(host, source, pair, identities))
    native = any(receipt.selection.version == 1 and receipt.actual_exiled for receipt in receipts)
    _write_exile_links(pending, entry_source=card if native else None)


def retain_linked_artifact_search_result(host, item, effect, card, *, actor):
    from .linked_library_imprint_model import (
        LINKED_SAGA_LIBRARY_PAIR, uses_linked_artifact_library_instruction, uses_linked_saga_library_instruction,
    )
    from .rules.linked_library_imprint import linked_artifact_library_source, linked_saga_library_source

    if not (uses_linked_artifact_library_instruction(effect) or uses_linked_saga_library_instruction(effect)):
        return card
    try:
        if uses_linked_saga_library_instruction(effect):
            instruction = {key: value for key, value in effect.items()
                           if key not in {"_search_completion", "_replacement_selections"}}
            source = linked_saga_library_source(host, item, instruction, actor=actor)
            pair = LINKED_SAGA_LIBRARY_PAIR
        else:
            source, pair = linked_artifact_library_source(host, item, effect, actor=actor)
    except (TypeError, ValueError, KeyError) as exc:
        raise GameRuleError(str(exc)) from exc
    if card.zone == "exile" and not card.is_token and not card.is_spell_copy:
        record_linked_ability_exile(host, source=source, ability_pair=pair,
            objects=(ExiledObjectIdentity(card.object_id, card.ref, card.logical_object_id),))
    return card
