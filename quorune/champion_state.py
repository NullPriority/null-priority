"""Champion movement delegates to the existing zone and linked-exile owners."""
from __future__ import annotations

from .champion_model import champion_candidates
from .continuous_effect_model import ContinuousObjectIdentity, Layer
from .errors import GameRuleError
from .linked_ability_exile_model import LinkedAbilityExile
from .linked_ability_exile_state import current_linked_ability_exile, exile_for_linked_ability
from .linked_exile_return_model import ExiledObjectIdentity
from .object_query import object_query_result
from .rules.champion_capability_shapes import champion_node_capabilities


def _champion_pair(ability_pair):
    return champion_node_capabilities(
        effects=({'op': 'return_champion_exile', 'ability_pair': ability_pair},),
        target_schema=None, mechanic_ids=('champion',),
    )


def championed_relation(host, *, source: ContinuousObjectIdentity, ability_pair: str,
                        exiled: ExiledObjectIdentity) -> LinkedAbilityExile | None:
    """CR 702.72c. Query the current card link, including after early source departure."""
    if not _champion_pair(ability_pair) or not isinstance(exiled, ExiledObjectIdentity):
        return None
    if not exiled.matches_exiled_card(host.state.cards.get(exiled.object_id)):
        return None
    if exiled in current_linked_ability_exile(host, source=source, ability_pair=ability_pair):
        return LinkedAbilityExile(source, ability_pair, exiled)
    return None


def sacrifice_champion_source_if_controlled(host, *, source, actor, reason, replacement_selections=()):
    card = host.state.cards.get(source.object_id)
    if (card is None or card.zone != 'battlefield' or card.phased_out
            or card.logical_object_id != source.logical_object_id or card.controller != actor):
        return False
    host.apply_effect({'op': 'sacrifice', 'card': card.ref, 'reason': reason,
        **({'_replacement_selections': replacement_selections} if replacement_selections else {})}, actor=actor)
    return True


def exile_champion_permanent(host, *, source, ability_pair, actor, subject, subject_ref, spec, reason,
                            replacement_selections=()):
    if not _champion_pair(ability_pair):
        raise GameRuleError('Champion requires an exact linked ability pair before movement')
    card = host.state.cards.get(subject.object_id)
    if card is None or card.ref != subject_ref or card.logical_object_id != subject.logical_object_id:
        raise GameRuleError('The chosen Champion object changed incarnation')
    effective = host._effective_card_data(card, maximum_layer=Layer.TYPE)
    row = object_query_result(card, effective, type_parts=host._type_parts(str(effective.get('type_line') or '')),
                              known_to_actor=True, attached_to_ref=None)
    if not champion_candidates((row,), spec=spec, actor=actor, source=source):
        raise GameRuleError('The chosen Champion object is no longer eligible')
    refs = exile_for_linked_ability(host, card=card, source=source, ability_pair=ability_pair, reason=reason,
                                   replacement_selections=replacement_selections)
    # The direct event survives loss of a link. Tokens can be championed
    # but must never acquire a linked return.
    moved = host.state.cards.get(subject.object_id)
    if moved is None or moved.zone != 'exile' or moved.is_spell_copy:
        return refs
    if subject_ref not in refs or moved.logical_object_id == subject.logical_object_id:
        raise GameRuleError('Champion exile lost its direct movement')
    if not moved.is_token:
        exiled = ExiledObjectIdentity(subject.object_id, subject_ref, moved.logical_object_id)
        if championed_relation(host, source=source, ability_pair=ability_pair, exiled=exiled) is None:
            raise GameRuleError('Champion exile lost its direct ability link')
    host._log(actor, 'champion.exile', 'A permanent was championed.', {
        'source': source.logical_object_id,
        'ability_pair': ability_pair,
        'subject': subject.logical_object_id,
        'ref': subject_ref,
        'token': moved.is_token,
    })
    return refs
