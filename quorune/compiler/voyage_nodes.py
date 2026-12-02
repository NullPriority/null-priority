"""Compile the God upkeep voyage and the Vehicle combat land access."""

from . import regex_working_set as re
from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleNode, append_residual


_UPKEEP = re.compile(
    r'At the beginning of your upkeep, you may exile (?P<source>[^.]+)\. If you do, it gains '
    r'"Whenever a land you control enters, if (?P=source) is exiled, you may put a voyage counter on it\. '
    r"If you don't, return (?P=source) to the battlefield with X [+]1/[+]1 counters on it and draw X cards, "
    r'where X is the number of voyage counters on it\."', re.I,
)
_DAMAGED_VEHICLE = re.compile(
    r"Whenever a Vehicle you control deals combat damage to a player, that player exiles that many cards "
    r"from the top of their library\. You may play lands from among those cards for as long as they remain exiled\.",
    re.I,
)


def voyage_or_vehicle_land_nodes(*, node_id, line, material_line, span, source_name,
                                 capability_registry, capability_profile, residuals, **_scope):
    normalized = material_line.replace("’", "'")
    if match := _UPKEEP.fullmatch(normalized):
        from ..rules.source_references import SourceReferenceSpec
        from ..rules import voyage_exile as owner

        if not SourceReferenceSpec(source_name).matches(match["source"]):
            return None
        effects = (owner.upkeep_offer(),)
        condition = owner.upkeep_condition()
    elif _DAMAGED_VEHICLE.fullmatch(normalized):
        from ..rules import vehicle_damage_land_play as owner

        effects = (owner.compiled_effect(),)
        condition = owner.damage_condition()
    else:
        return None
    gate = explicit_capabilities_gate(owner.DEPENDENCIES, capability_registry=capability_registry,
                                      capability_profile=capability_profile)
    missing = (append_residual(residuals, kind="dependency_contract", text=line, span=span,
                  reason="This complete result needs its registered exile and trigger owners",
                  blockers=gate.blockers),) if gate.blockers else ()
    closure = gate.closure
    return (OracleNode(
        node_id=node_id, kind="triggered_ability", text=line, span=span,
        active_zone="battlefield", event=owner.EVENT, lowerable=True, exact=not missing,
        template_id=owner.TEMPLATE, event_condition=condition, effects=effects,
        mechanics=(owner.MECHANIC, "cr-603-handling-triggered-abilities"), residual_ids=missing,
        capability_dependencies=gate.capabilities, capability_closure=closure.reachable if closure else (),
        capability_profile=closure.profile if closure else None,
        capability_fingerprint=closure.fingerprint if closure else None,
    ),)
