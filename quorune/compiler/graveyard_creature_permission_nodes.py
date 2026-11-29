"""Close the retained graveyard permission and the original-entry haste trigger."""

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..rules import nonhand_cast_entry_haste as haste, resolved_graveyard_creature_cast as graveyard
from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleNode, append_residual


def once_discard_graveyard_creature_template(ability, text):
    body = " ".join(text.casefold().split()).removesuffix(" activate only once each turn.")
    if (body != "you may cast a creature spell from your graveyard this turn."
            or not graveyard.exact_discard_activation(ability)):
        return None
    return graveyard.TEMPLATE, (graveyard.one_creature_cast_effect(),), None, (graveyard.MECHANIC,)


def nonhand_cast_entry_haste_node(*, node_id, line, material_line, span, capability_registry,
                                  capability_profile, residuals):
    normalized = " ".join(material_line.casefold().replace("’", "'").split())
    if normalized != ("whenever a nontoken creature you control enters, "
                       "if you didn't cast it from your hand, it gains haste until your next turn."):
        return None
    gate = explicit_capabilities_gate(haste.DEPS, capability_registry=capability_registry,
                                      capability_profile=capability_profile)
    blocked = (append_residual(residuals, kind="dependency_contract", text=line, span=span,
        reason="The entry haste needs the committed cast receipt and ordinary continuous owner",
        blockers=gate.blockers),) if gate.blockers else ()
    closure = gate.closure
    return OracleNode(
        node_id=node_id, kind="triggered_ability", text=line, span=span,
        active_zone="battlefield", event="permanent.enter",
        event_condition=haste.entry_haste_condition(), effects=(haste.entry_haste_effect(),),
        lowerable=True, exact=not blocked, template_id=haste.TEMPLATE, residual_ids=blocked,
        runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE, "intervening_condition", haste.COVERAGE),
        mechanics=("cr-603-handling-triggered-abilities", "cr-611-continuous-effects", "haste"),
        capability_dependencies=gate.capabilities, capability_closure=closure.reachable if closure else (),
        capability_profile=closure.profile if closure else None, capability_fingerprint=closure.fingerprint if closure else None,
    )
