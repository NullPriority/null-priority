"""Parse one isolated keyword action, without claiming its enclosing ability."""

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
