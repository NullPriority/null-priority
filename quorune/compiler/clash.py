"""Parse clash instructions and lower their closed trigger forms."""

from ..rules.clash import ClashInstruction


def compile_clash(text: str) -> ClashInstruction | None:
    if type(text) is not str:
        return None
    normalized = " ".join(text.split()).casefold()
    return next((action for action in ClashInstruction
                 if action.value.casefold() == normalized), None)


def defender_clash_trigger_result(binding, body):
    from ..rules.clash import CLASH_ATTACK_CONDITION, CLASH_MECHANIC, defender_clash_effect

    if ((binding.event.value, binding.variant, binding.active_zone)
            != ("creature.attacks", "source_attacks", "battlefield")
            or binding.event_condition != CLASH_ATTACK_CONDITION or body != binding.body
            or compile_clash(body) is not ClashInstruction.WITH_DEFENDER):
        return None
    return ("defending-player-clash-v1", (defender_clash_effect(),), None, (CLASH_MECHANIC,)), False


def entry_clash_node(*, node_id, line, material_line, span, card_name,
                     capability_registry, capability_profile, residuals):
    "Bind the win to this round and the counter to the original permanent."
    prefix = "When this creature enters, "
    payoff = " If you win, put a +1/+1 counter on this creature."
    if not material_line.startswith(prefix) or not material_line.endswith(payoff):
        return None
    if compile_clash(material_line[len(prefix):-len(payoff)]) is not ClashInstruction.WITH_OPPONENT:
        return None
    from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
    from ..rules.clash import CLASH_MECHANIC, ENTRY_CLASH_DEPENDENCIES, entry_clash_instructions
    from .gated_node import build_gated_triggered_node

    return build_gated_triggered_node(
        node_id=node_id, line=line, span=span, residuals=residuals,
        capability_registry=capability_registry, capability_profile=capability_profile,
        event="permanent.enter.self", template_id="entry-clash-self-counter-v1",
        dependencies=ENTRY_CLASH_DEPENDENCIES, effects=entry_clash_instructions(),
        mechanics=("cr-122-counters", "cr-603-handling-triggered-abilities", "trigger-event-normalized-zone-change"),
        runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE, CLASH_MECHANIC),
        reason="The entry clash requires an opponent choice and a same-round source counter",
    )
