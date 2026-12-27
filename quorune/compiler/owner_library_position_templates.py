"""Lower an owner's top-or-bottom choice for a single targeted permanent."""

from . import regex_working_set as re
from .direct_target import direct_permanent_target_spec
from ..public_zone_moves import (
    FIXED_OWNER_ZONE_MOVE_MECHANIC, OWNER_LIBRARY_POSITION_MECHANIC, OWNER_LIBRARY_POSITION_OPERATION,
)
from ..target_controller_information import TARGET_OWNER_INFORMATION_MECHANIC, target_owner_reference
from ..rules.public_zone_move_capability_shapes import fixed_owner_zone_move_node_capabilities


_RESULT = re.compile(
    r"(?:(?P<possessive>target [^.]+?)'s owner|the owner of (?P<direct>target [^.]+?)) "
    r"puts it on their choice of the top or (?:the )?bottom of their library\.",
    re.IGNORECASE,
)


def owner_library_position_template(text):
    body = " ".join(text.replace("’", "'").strip().split())
    match = _RESULT.fullmatch(body)
    if match is None:
        return None
    target = direct_permanent_target_spec(match["possessive"] or match["direct"])
    if target is None:
        return None
    schema = target.to_target_schema()
    if schema.get("zones") != ["battlefield"]:
        return None
    mechanics = (FIXED_OWNER_ZONE_MOVE_MECHANIC, "fixed-public-zone-move", "cr-115-targets")
    for position in ("top", "bottom"):
        effect = {"op": "move", "card": "$target.0", "destination": "library", "position": position}
        if not fixed_owner_zone_move_node_capabilities(effects=(effect,), target_schema=schema, mechanic_ids=mechanics):
            return None
    choice = {
        "op": OWNER_LIBRARY_POSITION_OPERATION, "schema_version": 1,
        "card": "$target.0", "player": target_owner_reference(0),
    }
    return "fixed-owner-library-position-choice-v1", (choice,), schema, (*mechanics, OWNER_LIBRARY_POSITION_MECHANIC, TARGET_OWNER_INFORMATION_MECHANIC)


_ENTRY = re.compile(
    r"When (?P<source>[^,]+) enters, the owner of up to one other target nonland permanent "
    r"puts it on their choice of the top or (?:the )?bottom of their library\.",
    re.IGNORECASE,
)


def owner_library_position_entry_node(*, node_id, line, material_line, span, card_name,
                                      capability_registry, capability_profile, residuals):
    """The target count belongs to placement of this trigger, never the spell."""
    from .dependency_gate import explicit_capabilities_gate
    from .ir_model import OracleNode, append_residual
    from ..rules.owner_library_position_shapes import (
        OWNER_POSITION_ENTRY_TEMPLATE, owner_library_position_entry, owner_library_position_node_capabilities,
    )
    from ..rules.source_references import SourceReferenceSpec, source_self_permanent_type

    match = _ENTRY.fullmatch(" ".join(material_line.split()))
    if not match or not (source_self_permanent_type(match["source"]) is not None
                         or SourceReferenceSpec(card_name).matches(match["source"])):
        return None
    effects, schema, mechanics = owner_library_position_entry()
    required = owner_library_position_node_capabilities(
        effects=effects, target_schema=schema, mechanic_ids=mechanics,
    )
    if not required:
        return None
    gate = explicit_capabilities_gate(required, capability_registry=capability_registry,
                                      capability_profile=capability_profile)
    blocked = (append_residual(
        residuals, kind="dependency_contract", text=line, span=span, blockers=gate.blockers,
        reason="Entry requires an optional other nonland target and its owner's library position choice",
    ),) if gate.blockers else ()
    closure = gate.closure
    return OracleNode(
        node_id=node_id, kind="triggered_ability", text=line, span=span, active_zone="battlefield",
        event="permanent.enter.self", effects=effects, target_schema=schema, mechanics=mechanics,
        template_id=OWNER_POSITION_ENTRY_TEMPLATE, lowerable=True, exact=not blocked, residual_ids=blocked,
        capability_dependencies=gate.capabilities, capability_closure=closure.reachable if closure else (),
        capability_profile=closure.profile if closure else None,
        capability_fingerprint=closure.fingerprint if closure else None,
    )
