"""Compile the God upkeep voyage and the Vehicle combat land access."""

from . import regex_working_set as re
from .gated_node import build_gated_triggered_node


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
    return (build_gated_triggered_node(
        node_id=node_id, line=line, span=span, dependencies=owner.DEPENDENCIES,
        capability_registry=capability_registry, capability_profile=capability_profile,
        residuals=residuals, event=owner.EVENT,
        reason="This complete result needs its registered exile and trigger owners",
        template_id=owner.TEMPLATE, effects=effects, event_condition=condition,
        mechanics=(owner.MECHANIC, "cr-603-handling-triggered-abilities"),
        runtime_coverage=(),
    ),)
