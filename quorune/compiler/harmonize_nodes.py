"""Source-spanned lowering for the closed fixed and one-X Harmonize prices."""

from ..harmonize import EVENT, FIXED_MANA_VERSION, MECHANIC, HarmonizeSpec, harmonize_handler_descriptor
from ..util import mana_cost_to_vector, parse_mana_symbols
from . import regex_working_set as re
from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleNode, append_residual


_PRICE = re.compile(r"Harmonize (?P<cost>(?:\{(?:X|[0-9]+|[WUBRGC])\})+)\.?", re.I)


def harmonize_keyword_node(*, record, node_id, line, material_line, span, capability_registry,
                           capability_profile, residuals, **_unused):
    match = _PRICE.fullmatch(material_line)
    if (
        match is None or record.layout != "normal" or record.faces
        or not {"instant", "sorcery"}.intersection(record.type_line.lower().split())
    ):
        return None
    cost = match["cost"].upper()
    x_symbols = parse_mana_symbols(cost).count("X")
    if x_symbols not in {0, 1} or parse_mana_symbols(record.mana_cost).count("X") != x_symbols:
        return None
    vector, complex_symbols = mana_cost_to_vector(cost.replace("{X}", ""))
    if complex_symbols:
        return None
    price = HarmonizeSpec(vector, schema_version=1 if x_symbols else FIXED_MANA_VERSION)
    gate = explicit_capabilities_gate(
        price.capability_dependencies, capability_registry=capability_registry, capability_profile=capability_profile,
    )
    blocked = (append_residual(
        residuals, kind="dependency_contract", text=line, span=span,
        reason="Harmonize requires its graveyard cast, tap, and departure owners",
        blockers=gate.blockers,
    ),) if gate.blockers else ()
    closure = gate.closure
    return OracleNode(
        node_id=node_id, kind="keyword_ability", text=line, span=span, active_zone="all",
        event=EVENT, lowerable=True, exact=not blocked,
        template_id="fixed-announced-x-harmonize-v1" if x_symbols else "fixed-mana-harmonize-v1",
        handlers=(harmonize_handler_descriptor(price),), mechanics=(MECHANIC,), residual_ids=blocked,
        capability_dependencies=gate.capabilities, capability_closure=closure.reachable if closure else (),
        capability_profile=closure.profile if closure else None,
        capability_fingerprint=closure.fingerprint if closure else None,
    )
