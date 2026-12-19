"""Read current public giver rules without changing keywords or tapped state."""
from dataclasses import dataclass

from ..ability_fragments import canonical_ability_fragments
from ..attachments import attached_object_identity
from ..block_as_though_model import BlockAsThoughAssumptions,BlockAsThoughPermission
from ..characteristic_evaluation import type_parts


@dataclass(frozen=True, slots=True)
class _BlockGrant:
    permission: BlockAsThoughPermission
    requires: str | None = None


def _resolve_block_grants(grants: list[_BlockGrant]) -> BlockAsThoughAssumptions:
    """Least closure for a single proposed block (CR 609.4a).

    Only a satisfied grant can seed another. An unsupported cycle therefore
    contributes nothing, irrespective of battlefield or fragment order.
    """
    active: set[str] = set()
    while True:
        previous = len(active)
        for grant in grants:
            if grant.requires is None or grant.requires in active:
                active.add(grant.permission.assumption)
        if len(active) == previous:
            return BlockAsThoughAssumptions(**{name: True for name in active})


def current_block_as_though_assumptions(host, blocker, attacker=None) -> BlockAsThoughAssumptions:
    if blocker.zone != 'battlefield' or blocker.phased_out:
        return BlockAsThoughAssumptions()

    subject = blocker.object_id, blocker.logical_object_id
    grants = []
    for source in sorted(host.state.cards.values(), key=lambda card: card.ref):
        if source.zone != 'battlefield' or source.phased_out:
            continue
        for permission in canonical_ability_fragments(host._effective_ability_fragments(source)):
            if not isinstance(permission, BlockAsThoughPermission):
                continue
            if permission.scope == 'controlled_tapped_blocker':
                if source.controller == blocker.controller and blocker.tapped:
                    grants.append(_BlockGrant(permission))
                continue
            if permission.scope == 'self':
                identity = source
            elif permission.scope == 'attached_blocker':
                identity = attached_object_identity(host.state.cards, source)
            else:
                continue
            if identity is None or (identity.object_id, identity.logical_object_id) != subject:
                continue
            if permission.assumption == 'reach_against_dragons':
                if attacker is None:
                    continue
                type_line = str(host._effective_card_data(attacker).get('type_line') or '')
                if 'dragon' not in type_parts(type_line)[1]:
                    continue
            # A tapped body needs block eligibility before it can use its
            # evasion exceptions. Keep that prerequisite local to this query.
            grants.append(_BlockGrant(permission, 'untapped' if blocker.tapped else None))
    return _resolve_block_grants(grants)


def blocker_tap_allows_block(host,blocker):
    return not blocker.tapped or current_block_as_though_assumptions(host,blocker).untapped
