"""Source-bound public damage triggers."""
from . import regex_working_set as re
from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..rules import cast_random_damage
from ..rules.source_references import SourceReferenceSpec
from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleNode, append_residual


def linked_damage_node(*, node_id, line, material_line, span, card_name,
                       capability_registry, capability_profile, residuals):
    match = re.fullmatch(
        r"Whenever you cast your first spell each turn, choose an opponent at random\. "
        r"(.+?) deals damage equal to that spell's mana value to that player or a planeswalker that player controls\.?",
        material_line, re.IGNORECASE)
    from ..rules.combat_damage_zones import FAMILIES
    family = next((f for f in FAMILIES if material_line.casefold().rstrip(".").replace("’", "'") == f.text), None)
    if family:
        owner, event = family, family.event
    elif match and SourceReferenceSpec(card_name).matches(match[1]):
        owner, event = cast_random_damage, "spell.cast"
    elif material_line.casefold().rstrip(".") == (
        "whenever damage is dealt to one of the chosen players, the other chosen player also loses that much life"
    ):
        from ..rules import paired_damage_loss
        owner, event = paired_damage_loss, "damage.dealt"
    else:
        return None
    gate = explicit_capabilities_gate(owner.DEPENDENCIES, capability_registry=capability_registry,
                                      capability_profile=capability_profile)
    blocked = (append_residual(residuals, kind="dependency_contract", text=line, span=span,
        reason="Damage requires its complete occurrence and result capabilities", blockers=gate.blockers),
    ) if gate.blockers else ()
    closure = gate.closure
    return OracleNode(
        node_id=node_id, kind="triggered_ability", text=line, span=span, active_zone=family.zone if family else "battlefield",
        target_schema=family.targets if family else None,
        event=event, event_condition=owner.condition(), effects=owner.effects(),
        lowerable=True, exact=not blocked, template_id=owner.TEMPLATE,
        mechanics=("cr-603-handling-triggered-abilities",), runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,),
        residual_ids=blocked, capability_dependencies=gate.capabilities,
        capability_closure=closure.reachable if closure else (),
        capability_profile=closure.profile if closure else None,
        capability_fingerprint=closure.fingerprint if closure else None,
    )
