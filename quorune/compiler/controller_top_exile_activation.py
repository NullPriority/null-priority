"""Lower the fixed tap and life-paid top-exile activation."""

from ..rules.controller_top_exile_activation import (
    CONTROLLER_TOP_EXILE_CAPABILITY,
    LATEST_EXILE_TEMPLATE,
    latest_exile_effect,
    CONTROLLER_TOP_EXILE_MECHANIC,
    PAID_TOP_EXILE_COUNTER_CAPABILITY,
    PAID_TOP_EXILE_COUNTER_MECHANIC,
    paid_top_exile_counter_dependencies,
    paid_top_exile_counter_effect,
    controller_top_exile_activation_dependencies,
    controller_top_exile_effect,
)
from .activated_costs import activated_ability_cost
from .dependency_gate import DependencyGate, explicit_capabilities_gate


def controller_top_exile_activation(ability, text, *, source_name, public_timing):
    if ability.exile_library_top:
        return paid_top_exile_counter_activation(
            ability, text, source_name=source_name, public_timing=public_timing,
        )
    normalized = " ".join(text.casefold().split())
    if normalized == (
        "exile the top card of your library. "
        "you may play it until you exile another card with this artifact."
    ):
        if (public_timing is not None or ability.zones != ("battlefield",) or ability.mana_ability
                or ability.sorcery_speed or ability.activation_conditions or ability.target_schema is not None):
            return None
        effects = (latest_exile_effect(),)
        cost = activated_ability_cost(ability)
        if not controller_top_exile_activation_dependencies(effects, None, "battlefield", cost):
            return None
        return LATEST_EXILE_TEMPLATE, effects, None, (CONTROLLER_TOP_EXILE_MECHANIC,)
    if (
        normalized != "exile the top card of your library."
        or ability.zones != ("battlefield",) or ability.mana_ability or ability.sorcery_speed
        or ability.activation_conditions
    ):
        return None
    effects = (controller_top_exile_effect(),)
    cost = activated_ability_cost(ability, public_timing=public_timing)
    if not controller_top_exile_activation_dependencies(effects, None, "battlefield", cost):
        return None
    return "controller-top-exile-activation-v1", effects, None, (CONTROLLER_TOP_EXILE_MECHANIC,)


def paid_top_exile_counter_activation(ability, text, *, source_name, public_timing):
    from . import regex_working_set as re
    from ..rules.source_references import SourceReferenceSpec

    if not ability.exile_library_top or public_timing is not None:
        return None
    match = re.fullmatch(
        r"Put X \+1/\+1 counters on (?P<subject>.+?), where X is the exiled card['’]s mana value\.",
        text, re.I,
    )
    if match is None:
        return None
    subject = match["subject"]
    if subject.casefold() != "this creature" and not SourceReferenceSpec(source_name).matches(subject):
        return None
    effects = (paid_top_exile_counter_effect(),)
    if not paid_top_exile_counter_dependencies(effects, None, "battlefield", activated_ability_cost(ability)):
        return None
    return "paid-top-exile-source-counters-v1", effects, None, (PAID_TOP_EXILE_COUNTER_MECHANIC, "cr-122-counters")


def controller_top_exile_activation_gate(**scope):
    if PAID_TOP_EXILE_COUNTER_MECHANIC in scope["mechanics"]:
        required = paid_top_exile_counter_dependencies(
            scope["effects"], scope["target_schema"], scope["active_zone"], scope["cost_schema"],
        )
        if not required:
            return DependencyGate(blockers=(f"capability:{PAID_TOP_EXILE_COUNTER_CAPABILITY}",))
        return explicit_capabilities_gate(
            required,
            capability_registry=scope["capability_registry"],
            capability_profile=scope["capability_profile"],
        )
    if CONTROLLER_TOP_EXILE_MECHANIC not in scope["mechanics"]:
        return None
    required = controller_top_exile_activation_dependencies(
        scope["effects"], scope["target_schema"], scope["active_zone"], scope["cost_schema"],
    )
    if not required:
        return DependencyGate(blockers=(f"capability:{CONTROLLER_TOP_EXILE_CAPABILITY}",))
    return explicit_capabilities_gate(
        required,
        capability_registry=scope["capability_registry"],
        capability_profile=scope["capability_profile"],
    )
