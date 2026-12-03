"""Compile a public X-prefix and optional permanent entry with a graveyard remainder."""

from . import regex_working_set as re
from ..rules.announced_permanent_reveal import (
    MECHANIC, SELF_CAST_DEPENDENCIES, SELF_CAST_MECHANIC, SELF_CAST_NONLAND_TEMPLATE, SELF_CAST_TEMPLATE,
    announced_permanent_reveal_effect, self_cast_nonland_reveal_effect, self_cast_reveal_effect,
)

_INSTRUCTION = re.compile(
    r"Reveal the top X cards of your library\. You may put any number of permanent cards with mana value "
    r"X or less from among them onto the battlefield\. Then put all cards revealed this way that weren['’]t "
    r"put onto the battlefield into your graveyard\.",
    re.IGNORECASE,
)


def announced_permanent_reveal_template(text):
    if _INSTRUCTION.fullmatch(" ".join(text.split())) is None:
        return None
    return "announced-revealed-permanents-v1", (announced_permanent_reveal_effect(),), None, (MECHANIC,)


_SELF_CAST_INSTRUCTION = re.compile(
    r"Reveal the top X cards of your library\. You may put (?:a|an) "
    r"(?P<quality>artifact|battle|creature|enchantment|land|nonland permanent|permanent|planeswalker) card "
    r"with mana value X or less from among them onto the battlefield\. "
    r"(?:Then shuffle your library|(?:Then )?shuffle the rest into your library)\.",
    re.IGNORECASE,
)


def self_cast_reveal_trigger_compiler(record, compile_trigger):
    from ..util import mana_cost_to_vector
    from .dependency_gate import explicit_capabilities_gate
    from .ir_model import OracleNode, append_residual
    from .spell_cast_predicates import fixed_spell_cast_binding_spec

    _, symbols = mana_cost_to_vector(record.mana_cost)
    if record.faces or symbols.count("X") != 1:
        return compile_trigger

    def compile_reveal(**values):
        material = " ".join(values["material_line"].split())
        if not material.casefold().startswith("when you cast this spell, "):
            return compile_trigger(**values)
        binding = fixed_spell_cast_binding_spec(material)
        matched = (_SELF_CAST_INSTRUCTION.fullmatch(binding.body)
                   if binding is not None and binding.subject.source_spell else None)
        if matched is None:
            return compile_trigger(**values)
        gate = explicit_capabilities_gate(
            SELF_CAST_DEPENDENCIES, capability_registry=values["capability_registry"],
            capability_profile=values["capability_profile"],
        )
        residual_ids = ()
        if gate.blockers:
            residual_ids = (append_residual(values["residuals"], kind="dependency_contract",
                text=values["line"], span=values["span"], blockers=gate.blockers,
                reason="Original cast reveal lacks a trusted capability closure"),)
        closure = gate.closure
        quality = matched["quality"].casefold()
        template, effect = ((SELF_CAST_NONLAND_TEMPLATE, self_cast_nonland_reveal_effect())
                            if quality == "nonland permanent" else (SELF_CAST_TEMPLATE, self_cast_reveal_effect(quality)))
        return OracleNode(
            node_id=values["node_id"], kind="triggered_ability", text=values["line"], span=values["span"],
            active_zone="stack", event="spell.cast", lowerable=True, exact=not gate.blockers,
            template_id=template, effects=(effect,),
            event_condition=binding.subject.event_condition, runtime_coverage=("trigger_queue", "apnap"),
            mechanics=("cr-603-handling-triggered-abilities", SELF_CAST_MECHANIC), residual_ids=residual_ids,
            capability_dependencies=gate.capabilities, capability_closure=closure.reachable if closure else (),
            capability_profile=values["capability_profile"], capability_fingerprint=closure.fingerprint if closure else None,
        )

    return compile_reveal
