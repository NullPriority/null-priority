"""Ordered compound entry keywords before ordinary keyword planning."""
from .ravenous_nodes import ravenous_keyword_nodes
from .devour_nodes import devour_keyword_nodes
from .amplify_nodes import amplify_keyword_nodes
from .descriptor_template_common import descriptor_envelope
from .impending_nodes import fixed_mana_impending_nodes
from . import regex_working_set as re


def entrant_keyword_counter_result(binding, body, *, card_name):
    """Lower the complete mandatory two-sentence reward for one other Hero."""
    from ..entry_keyword_grants import entrant_turn_keyword_effects
    from ..rules.counter_placement_capability_shapes import (
        ENTRANT_REWARD_MECHANICS, entrant_reward_condition, entrant_source_counters,
    )
    from ..rules.source_references import SourceReferenceSpec

    if (body != binding.body or (binding.event.value, binding.active_zone) != ("permanent.enter", "battlefield")
            or binding.event_condition != entrant_reward_condition()):
        return None
    prefix = ("it gains vigilance and haste until end of turn. "
              "Put a +1/+1 counter on that Hero and a +1/+1 counter on ")
    if not body.startswith(prefix) or not body.endswith("."):
        return None
    if not SourceReferenceSpec(card_name).matches(body[len(prefix):-1]):
        return None
    effects = (*entrant_turn_keyword_effects(), *entrant_source_counters())
    return ("fixed-entrant-keywords-paired-counters-v1", effects, None, ENTRANT_REWARD_MECHANICS), True


_CHOSEN_TRANSFER = re.compile(
    r"as (?P<source>.+?) enters, remove all counters from any number of "
    r"(?P<first>artifacts|creatures|enchantments), (?P<second>artifacts|creatures|enchantments),? "
    r"and (?P<third>artifacts|creatures|enchantments)\. (?P<entrant>.+?) enters with x "
    r"\+1/\+1 counters on it, where x (?:is|equals) twice the number of counters removed this way\.?",
    re.IGNORECASE,
)


def _counter_transfer_entry_nodes(*, record, node_id, line, material_line, span,
                                  capability_registry, capability_profile, residuals):
    if not record.is_creature:
        return None
    normalized = " ".join(material_line.split())
    all_permanents = normalized.casefold() == (
        "as this creature enters, remove all counters from all permanents. "
        "this creature enters with a +1/+1 counter on it for each counter removed this way."
    )
    from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
    from ..rules.source_references import SourceReferenceSpec
    from ..semantic_runtime.self_entry_counters import (
        CHOSEN_ENTRY_COUNTER_TRANSFER_HANDLER_ID, ENTRY_COUNTER_TRANSFER_DEPENDENCIES, ENTRY_COUNTER_TRANSFER_HANDLER_ID,
    )
    from .gated_node import build_gated_static_node

    handler_id = ENTRY_COUNTER_TRANSFER_HANDLER_ID
    template_id = "entry-permanent-counter-transfer-v1"
    if not all_permanents:
        match = _CHOSEN_TRANSFER.fullmatch(normalized)
        if match is None or len({match[name].casefold() for name in ("first", "second", "third")}) != 3:
            return None
        source = SourceReferenceSpec(record.name)
        if any(match[name].casefold() != "this creature" and not source.matches(match[name])
               for name in ("source", "entrant")):
            return None
        handler_id = CHOSEN_ENTRY_COUNTER_TRANSFER_HANDLER_ID
        template_id = "chosen-public-entry-counter-transfer-v1"

    return (build_gated_static_node(
        node_id=node_id, line=line, span=span,
        dependencies=ENTRY_COUNTER_TRANSFER_DEPENDENCIES,
        capability_registry=capability_registry, capability_profile=capability_profile,
        residuals=residuals,
        reason="Entry counter transfer requires canonical removal, entry, and counter quantity owners",
        active_zone="all", event="zone.change", template_id=template_id,
        handlers=(descriptor_envelope(handler_id, "zone.change"),),
        runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,),
    ),)


def _tapped_entry_and_untap_prohibition(*, record, node_id, line, material_line, span,
                                        capability_registry, capability_profile, residuals):
    from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
    from ..native_rules import native
    from ..rules.source_references import SourceReferenceSpec
    from .dependency_gate import explicit_capabilities_gate
    from .entry_state_templates import static_entry_state_handler
    from .ir_model import OracleNode, append_residual
    from .untap_step_templates import static_untap_step_handler

    name = native.EntryCharacteristicPlans.tapped_and_untap_step_source(material_line)
    if name is None or not SourceReferenceSpec(record.name).matches(name):
        return None
    entry = static_entry_state_handler("This permanent enters tapped.", source_name=record.name)
    untap = static_untap_step_handler("This permanent doesn't untap during your untap step.", source_name=record.name)
    if entry is None or untap is None:
        return None
    nodes = []
    for kind, suffix, active_zone, (template, descriptor, capabilities) in (
        ("replacement_effect", "", "all", entry),
        ("static_ability", ":untap-step", "battlefield", untap),
    ):
        gate = explicit_capabilities_gate(
            (capabilities,) if isinstance(capabilities, str) else capabilities,
            capability_registry=capability_registry, capability_profile=capability_profile,
        )
        blocked = gate.blocked_residuals(
            residuals, text=line, span=span,
            reason="Tapped entry and untap prohibition require their respective static owners",
        )
        nodes.append(OracleNode(
            node_id=node_id+suffix, kind=kind, text=line, span=span, active_zone=active_zone,
            event=descriptor["event"], lowerable=True, exact=not blocked, template_id=template,
            handlers=(descriptor,), runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,),
            residual_ids=blocked, **gate.node_capabilities(),
        ))
    return tuple(nodes)


def compound_entry_keyword_nodes(*,record,node_id,line,material_line,span,printed_card_types,
        capability_registry,capability_profile,residuals):
    values=dict(node_id=node_id,line=line,material_line=material_line,span=span,
        capability_registry=capability_registry,capability_profile=capability_profile,residuals=residuals)
    if tapped_and_prohibited := _tapped_entry_and_untap_prohibition(record=record, **values):
        return tapped_and_prohibited
    if "Hideaway" in record.keywords:
        from .hideaway_nodes import hideaway_keyword_node

        if hideaway := hideaway_keyword_node(printed_card_types=printed_card_types, **values):
            return (hideaway,)
    if impending := fixed_mana_impending_nodes(card_types=printed_card_types, **values):
        return impending
    ravenous=ravenous_keyword_nodes(record=record,printed_card_types=printed_card_types,**values)
    if ravenous is not None:
        return ravenous
    if transfer := _counter_transfer_entry_nodes(record=record, **values):
        return transfer
    devour = devour_keyword_nodes(**values)
    return devour if devour is not None else amplify_keyword_nodes(**values)
