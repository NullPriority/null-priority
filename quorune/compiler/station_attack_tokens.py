"""Compile tapped attacking tokens inside a station striation before it captures child keys."""
from dataclasses import replace

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..rules.attacking_token_results import attacking_token_result_closure
from . import regex_working_set as re
from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleNode
from .oracle_source_text import without_ability_word_label
from .token_templates import fixed_token_creation_effect_template

_ATTACK = re.compile(
    r"Whenever (?P<source>.+?) attacks, create a tapped and attacking "
    r"(?P<definition>4/3 colorless Spacecraft Illusion artifact creature token with flying)\. "
    r"Exile that token at end of combat\.", re.I,
)


def lower_station_attack_tokens(nodes, *, card_name, context, residuals, capability_registry, capability_profile):
    """Keep the source span and let the normal Station owner apply its threshold."""
    result = list(nodes)
    for index, node in enumerate(nodes):
        if node.exact or not any(node.span.line in symbol.member_lines for symbol in context.symbols):
            continue
        match = _ATTACK.fullmatch(without_ability_word_label(node.text.strip()) or "")
        if not match or match["source"] not in (card_name, card_name.partition(",")[0], "this Spacecraft"):
            continue
        # Normalize the prefixed tapped-and-attacking rider to the ordinary
        # creature token grammar, retaining the delayed cleanup instruction.
        token = fixed_token_creation_effect_template(
            f"Create a {match['definition']} that's tapped and attacking. Exile that token at end of combat.")
        if token is None:
            continue
        required, _ = attacking_token_result_closure(token.effect)
        gate = explicit_capabilities_gate((
            *required, "trigger.attack.create_tapped_attacking_spacecraft_illusion_exile_eoc",
            "trigger.event.normalized_public_action", "trigger.placement.apnap", "trigger.effect.fixed_event",
        ), capability_registry=capability_registry, capability_profile=capability_profile)
        old = set(node.residual_ids)
        if gate.blockers:
            residuals[:] = [replace(row, kind="dependency_contract", blockers=gate.blockers,
                                    reason="Attack token requires its creation and delayed cleanup owners")
                            if row.residual_id in old else row for row in residuals]
        else:
            residuals[:] = [row for row in residuals if row.residual_id not in old]
        closure = gate.closure
        result[index] = OracleNode(
            node_id=node.node_id, kind="triggered_ability", text=node.text, span=node.span,
            active_zone="battlefield", event="creature.attacks",
            event_condition={"field": "card", "op": "eq", "value": "$source.ref"},
            lowerable=True, exact=not gate.blockers, template_id="station-attack-fixed-token-cleanup-v1",
            effects=(token.effect,), mechanics=("cr-603-handling-triggered-abilities",
                "trigger-event-normalized-public-action", *token.mechanics),
            runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,),
            residual_ids=node.residual_ids if gate.blockers else (),
            capability_dependencies=gate.capabilities,
            capability_closure=closure.reachable if closure else (),
            capability_profile=closure.profile if closure else None,
            capability_fingerprint=closure.fingerprint if closure else None,
        )
    return tuple(result)
