"""A page counter is an activation price, independent of cumulative upkeep."""

from ..activated_ability_descriptor import PAGE_PRICE, PageCounterPrice, is_page_descriptor


PAGE_CAPABILITY = "artifact.counter_cost.scry_draw_threshold_exile"


def page_result(ability):
    generic = ability.mana.get("GENERIC", 0)
    if (not ability.tap_source or type(generic) is not int
            or any(amount for color, amount in ability.mana.items() if color != "GENERIC")):
        return None
    if generic == 0:
        return "scry"
    if generic == 2:
        return "draw"
    return None


def page_exile_effect():
    return {"op": "exile", "card": "$source.zone_object", "page_exile_version": 1}


def resolve_page_exile(host, effect, *, actor, reason):
    from ..errors import GameRuleError
    from ..state_trigger_model import STATE_TRIGGER_IDENTITY
    from .p2_gy_command import StateCounterThresholdExileTrigger, resolve_counter_threshold_exile_and_gain_life

    if set(effect) - {"op", "card", "page_exile_version", "reason", "_runtime_source"}:
        raise GameRuleError("Page exile cannot combine with another zone movement")
    item = host.state.stack[-1] if host.state.stack else None
    if (item is None or item.kind != "triggered_ability" or item.controller != actor
            or item.context.get("currently_resolving") is not True
            or type(effect.get("page_exile_version")) is not int or effect["page_exile_version"] != 1):
        raise GameRuleError("Page exile requires a resolving state trigger")
    program = host.semantics.get(item.semantic_key)
    if (program is None or PAGE_CAPABILITY not in program.capability_dependencies
            or not host.semantic_program_is_current_trusted(program)
            or tuple(program.effects) != (page_exile_effect(),)):
        raise GameRuleError("Page exile requires its bound source program")
    source = host.state.cards.get(item.source_object_id)
    identity = item.context.get(STATE_TRIGGER_IDENTITY)
    if not identity:
        raise GameRuleError("Page exile lost the source incarnation")
    if source is None or source.logical_object_id != identity or source.zone != "battlefield" or source.phased_out:
        return None
    if effect.get("card") != source.ref:
        raise GameRuleError("Page exile cannot redirect its source")
    trigger = StateCounterThresholdExileTrigger(actor, source.ref, identity, event_id=item.ref)
    result = resolve_counter_threshold_exile_and_gain_life(host, trigger, reason=reason)
    return {"exiled": result.exiled, "life_gained": result.life_gained}
