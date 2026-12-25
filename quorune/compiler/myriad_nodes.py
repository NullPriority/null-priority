from __future__ import annotations

from . import regex_working_set as re
from typing import Any

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..combat_entry_activations import (
    FIXED_COMBAT_ENTRY_LIFECYCLE_CAPABILITY_ID,
)
from ..rules.capabilities import CapabilityRegistry
from ..semantic_choices.attacking_tokens import (
    MYRIAD_TOKEN_DESTINATION_OPERATION,
)
from .gated_node import build_gated_triggered_node
from .ir_model import OracleNode, OracleResidual, SourceSpan, append_residual


MYRIAD_MECHANIC_ID = "myriad"


def fixed_myriad_keyword_node(
    *,
    node_id: str,
    line: str,
    material_line: str,
    span: SourceSpan,
    mechanics: tuple[str, ...],
    capability_registry: CapabilityRegistry | None,
    capability_profile: str,
    residuals: list[OracleResidual],
    **_unused: Any,
) -> OracleNode | None:
    if mechanics != (MYRIAD_MECHANIC_ID,):
        return None
    if re.fullmatch(r"Myriad\.?", material_line.strip(), re.IGNORECASE) is None:
        residual_id = append_residual(
            residuals,
            kind="unsupported_myriad_grammar",
            text=line,
            span=span,
            reason="Myriad declaration is outside the closed bare grammar",
            blockers=("one isolated printed Myriad instance",),
        )
        return OracleNode(
            node_id=node_id,
            kind="triggered_ability",
            text=line,
            span=span,
            active_zone="battlefield",
            event="creature.attacks.self",
            lowerable=False,
            exact=False,
            template_id="fixed-myriad-trigger-residual-v1",
            mechanics=mechanics,
            residual_ids=(residual_id,),
        )
    return build_gated_triggered_node(
        node_id=node_id, line=line, span=span, dependencies=(FIXED_COMBAT_ENTRY_LIFECYCLE_CAPABILITY_ID,),
        capability_registry=capability_registry, capability_profile=capability_profile, residuals=residuals,
        event='creature.attacks.self', reason='Fixed Myriad lacks trusted trigger/token closure',
        template_id='fixed-myriad-trigger-v1',
        effects=({'op': MYRIAD_TOKEN_DESTINATION_OPERATION, 'player': '$controller', 'copy_of': '$source', 'copy_snapshot': '$context.myriad_copy_snapshot', 'defending_player': '$context.defending_player'},),
        event_condition={'field': 'card', 'op': 'eq', 'value': '$source.ref'}, mechanics=mechanics,
        runtime_coverage=('normalized_self_attack_trigger', 'optional_copy_per_other_opponent', 'public_attacking_destination_choice', 'replacement_aware_copy_token_creation', 'identity_pinned_end_combat_exile', CURRENT_ABILITY_FRAGMENT_COVERAGE),
        closure_is_not_none=True,
    )


__all__ = ["fixed_myriad_keyword_node", "MYRIAD_MECHANIC_ID"]
