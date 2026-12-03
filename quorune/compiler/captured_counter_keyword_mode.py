"""Closed controlled-land-entry counter and keyword branch."""

from . import regex_working_set as re
from ..rules.captured_counter_keyword_grant import (
    CAPTURED_COUNTER_KEYWORD_MECHANICS, CAPTURED_LEGENDARY_CAST_KEYWORDS,
    captured_counter_keyword_instruction, captured_legendary_counter_keyword_instruction,
    captured_legendary_counter_keyword_mechanics, legendary_counter_keyword_cast_condition,
)


_BODY = re.compile(
    r"Put a \+1/\+1 counter on each creature you control\. "
    r"Those creatures gain vigilance until end of turn\.", re.I,
)


def captured_counter_keyword_mode(header, body, *, card_name):
    if _BODY.fullmatch(" ".join(body.split())) is None:
        return None
    from .fixed_counter_trigger_nodes import fixed_counter_trigger_binding

    binding = fixed_counter_trigger_binding(header, card_name=card_name)
    if binding is None or (binding.event.value, binding.variant) != ("land.enter", "controlled_land"):
        return None
    return (
        "captured-counter-keyword-grant-v1", (captured_counter_keyword_instruction(),),
        None, CAPTURED_COUNTER_KEYWORD_MECHANICS,
    )



_LEGENDARY_CAST_BODY = re.compile(
    r"Put a \+1/\+1 counter on each legendary creature you control\. "
    r"They gain (?P<keyword>vigilance|menace) until end of turn\.", re.I,
)


def captured_legendary_cast_counter_result(binding, body):
    if (binding.event.value, binding.active_zone) != ("spell.cast", "battlefield") or body != binding.body:
        return None
    match = _LEGENDARY_CAST_BODY.fullmatch(" ".join(body.split()))
    if match is None:
        return None
    keyword = match["keyword"].title()
    for color, result in CAPTURED_LEGENDARY_CAST_KEYWORDS.items():
        if keyword == result and binding.event_condition == legendary_counter_keyword_cast_condition(color):
            return (
                "captured-legendary-cast-counter-keyword-v3",
                (captured_legendary_counter_keyword_instruction(color),), None,
                captured_legendary_counter_keyword_mechanics(keyword),
            ), True
    return None



_CREATURE_SET_BODY = re.compile(
    r"Put (?P<amount>a|one|two|three) \+1/\+1 (?P<counters>counters?) on "
    r"(?P<scope>each (?:other creature|creature token|creature) you control)"
    r"(?:\. | and )(?:Those creatures|They) gain (?P<keyword>trample|vigilance) until end of turn\."
    r"(?P<ring> The Ring tempts you\.)?", re.I,
)


def captured_creature_set_result(text, *, could_tempt_ring=False):
    from ..rules.captured_creature_counter_keyword import RING, SCOPES, TEMPLATE, instruction, mechanics
    from ..replacement.immutable import thaw_value

    match = _CREATURE_SET_BODY.fullmatch(" ".join(text.split()))
    if match is None or match["ring"] is not None and not could_tempt_ring:
        return None
    count = {"a": 1, "one": 1, "two": 2, "three": 3}[match["amount"].casefold()]
    if (count == 1) != (match["counters"].casefold() == "counter"):
        return None
    effect = instruction(SCOPES[match["scope"].casefold()], count, match["keyword"].title())
    ring = match["ring"] is not None
    return TEMPLATE, (effect, *((thaw_value(RING),) if ring else ())), None, mechanics(effect, ring=ring)


def captured_creature_set_trigger_result(binding, body):
    if (binding.event.value, binding.active_zone, binding.variant, binding.body) == (
        "permanent.enter", "battlefield", "source_enters_or_attacks", body,
    ):
        if result := captured_creature_set_result(body):
            return result, True
    return captured_legendary_cast_counter_result(binding, body)


def captured_creature_set_activation_result(ability, text, *, public_timing):
    from ..rules.captured_creature_counter_keyword import activation_price_is_closed
    from .activated_costs import activated_ability_cost

    if (public_timing is None and ability.zones == ("battlefield",)
            and not ability.sorcery_speed and not ability.mana_ability and not ability.activation_conditions
            and ability.activation_limit is None and activation_price_is_closed(activated_ability_cost(ability))):
        return captured_creature_set_result(text)
    return None


def captured_creature_set_spell_result(text):
    # This carrier owns the combined fixed result and controller Ring procedure.
    if text.strip().casefold().endswith("the ring tempts you."):
        return captured_creature_set_result(text, could_tempt_ring=True)
    return None

def captured_creature_set_activation_gate(**scope):
    from ..rules.captured_creature_counter_keyword import CAPABILITY, MECHANIC, node_capabilities
    from .dependency_gate import DependencyGate, explicit_capabilities_gate

    if MECHANIC not in scope["mechanics"]:
        return None
    required = node_capabilities(effects=scope["effects"], target_schema=scope["target_schema"],
                                 mechanic_ids=scope["mechanics"], cost_schema=scope["cost_schema"])
    if not required or scope["active_zone"] != "battlefield":
        return DependencyGate(blockers=(f"capability:{CAPABILITY}",))
    return explicit_capabilities_gate(required, capability_registry=scope["capability_registry"],
                                      capability_profile=scope["capability_profile"])
