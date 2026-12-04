"""Compile one source exclusion and its independent ordered upkeep results."""

from . import regex_working_set as re
from ..creature_subtypes import canonical_creature_subtype_surface
from ..rules.attack_token_count_damage import token_subtype
from ..rules.upkeep_other_subtype import COVERAGE, DEPENDENCIES, RETURN_EFFECT, TEMPLATE, condition
from .fixed_public_event_trigger_bindings import FixedPublicEventBindingSpec
from .qualified_zone_event_bindings import public_binding_from_spec
from .self_return_templates import FIXED_SELF_RETURN_MECHANIC
from .token_templates import fixed_token_creation_effect_template


_ABSENCE = re.compile(r"you control no (?P<subtypes>[^.]+) other than this creature", re.I)
_RESULT = re.compile(r"return this creature to its owner['’]s hand and (?P<creation>create [^.]+\.)", re.I)


def _token_result(body):
    match = _RESULT.fullmatch(body)
    if match is None:
        return None
    template = fixed_token_creation_effect_template(match["creation"])
    if template is None:
        return None
    _, effects, schema, mechanics = template.compiled()
    if schema is not None or len(effects) != 1 or token_subtype(effects[0]) is None:
        return None
    return TEMPLATE, (dict(RETURN_EFFECT), *effects), None, (COVERAGE, FIXED_SELF_RETURN_MECHANIC, *mechanics)


def upkeep_other_subtype_binding(match):
    if match["prefix"].casefold() != "at the beginning of your upkeep":
        return None
    absence = _ABSENCE.fullmatch(match["condition"])
    subtype = canonical_creature_subtype_surface(absence["subtypes"]) if absence else None
    result = _token_result(match["body"])
    if subtype is None or result is None or token_subtype(result[1][1]) != subtype:
        return None
    from .fixed_counter_trigger_nodes import FixedCounterTriggerBinding, FixedCounterTriggerEvent

    return public_binding_from_spec(
        FixedPublicEventBindingSpec(
            event="step.begin", variant=COVERAGE, body=match["body"],
            template_id=TEMPLATE, mechanic="cr-603-handling-triggered-abilities",
            condition=condition(subtype), capabilities=DEPENDENCIES,
        ), binding_type=FixedCounterTriggerBinding, event_type=FixedCounterTriggerEvent,
    )


def upkeep_other_subtype_result(binding, body):
    if ((binding.event.value, binding.active_zone, binding.variant) != ("step.begin", "battlefield", COVERAGE)
            or binding.body != body):
        return None
    return _token_result(body)
