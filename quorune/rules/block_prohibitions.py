from __future__ import annotations

"""Read-only combat prohibition owner shared by offers and block validation."""

from collections.abc import Iterable
from dataclasses import replace

from ..errors import GameRuleError
from .temporary_declaration_restrictions import (
    current_declaration_restrictions,
    sector_block_prohibited,
    temporary_declaration_restriction,
)
from .source_block_pairs import source_block_pair_prohibits


def projected_unblockable_attackers(host, attacker_refs: Iterable[str]) -> tuple[str, ...]:
    """Expose only unconditional active rules for the attackers in the offer."""
    incoming = set(attacker_refs)
    intrinsic = temporary_declaration_restriction("unblockable")
    attached = replace(intrinsic, template_id="attached-unblockable-v1", scope="attached_option")
    result: set[str] = set()
    for participant in current_declaration_restrictions(host):
        if participant.block_opponents_of is not None:
            continue
        if participant.template == intrinsic:
            target = participant.source
        elif participant.template == attached:
            target = host.state.cards.get(participant.source.attached_to)
        else:
            continue
        if target is not None and target.ref in incoming:
            result.add(target.ref)
    return tuple(sorted(result))


def block_prohibition_verdict(host, attacker, blocker):
    by_ref = {card.ref: card for card in host.state.cards.values()}
    for participant in current_declaration_restrictions(host, error_type=GameRuleError):
        source = participant.source
        if participant.block_opponents_of is not None and blocker.controller == participant.block_opponents_of:
            continue
        for template in (participant.template,):
            if 'block' not in template.declarations or template.mode != 'prohibit':
                continue
            applies = {
                'self': source.object_id == blocker.object_id,
                'attached': source.attached_to == blocker.object_id,
                'attached_option': source.attached_to == attacker.object_id,
                'source_opponents': blocker.controller != source.controller,
                'source_option': source.object_id == attacker.object_id,
                'global': True,
            }[template.scope]
            if not applies:
                continue
            if not host._declaration_option_matches_relation(
                template, kind='block', source=source, option=attacker.ref, by_ref=by_ref,
            ):
                continue
            if template.condition is not None and host._declaration_condition_holds(
                template.condition, kind='block', source=source,
                variable=blocker.ref, option=attacker.ref, by_ref=by_ref,
            ) != template.applies_when_condition:
                continue
            if (host._matches_declaration_predicate(blocker, template.subject, source=source)
                    and host._matches_declaration_predicate(attacker, template.opposing, source=source)):
                return (False, f'declaration_restriction:{template.template_id}')
    if sector_block_prohibited(host.state, attacker, blocker):
        return False, 'declaration_restriction:same_sector'
    if source_block_pair_prohibits(host.state, attacker, blocker):
        return False, 'declaration_restriction:source_block_pair'
    from ..semantic_runtime.combat_triggers_02_runtime import immortal_obligation_block_prohibits
    if immortal_obligation_block_prohibits(host.state, attacker, blocker):
        return False, 'declaration_restriction:immortal_obligation'
    return None
