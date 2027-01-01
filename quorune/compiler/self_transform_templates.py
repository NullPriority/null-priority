from __future__ import annotations

"""Source-pinned Transform instructions through the existing owner."""

from . import regex_working_set as re
from ..rules.source_references import SourceReferenceSpec
from ..rules.transform_capability_shapes import TRIGGERED_SOURCE_TRANSFORM_MECHANIC

SELF_TRANSFORM_MECHANIC = "fixed-activated-source-transform"


def fixed_self_transform_effect_template(text, *, card_name, triggered=False):
    subjects = "this creature|this artifact|this permanent|this land"
    if triggered:
        subjects += "|this enchantment"
    reference = SourceReferenceSpec(card_name).regex_pattern
    if re.fullmatch(rf"Transform (?:{subjects}|{reference})\.?", text.strip(), re.I) is None:
        return None
    mechanic = TRIGGERED_SOURCE_TRANSFORM_MECHANIC if triggered else SELF_TRANSFORM_MECHANIC
    return (f"{mechanic}-v1", (_source_transform_effect(),), None, (mechanic, "cr-701-transform"))


def life_threshold_source_transform(text, *, source_name, compile_fixed):
    """Resolve the printed life gain before comparing to starting life."""
    if " ".join(text.casefold().split()) != (
        "you gain 1 life. then if you have at least 10 life more than your starting life total, "
        "transform this artifact."
    ):
        return None
    from .public_state_queries import fixed_public_state_condition
    from ..resolution_conditions import RESOLUTION_CONDITION_MECHANIC, RESOLUTION_CONDITION_OPERATION

    _, gain, targets, prefix_mechanics = compile_fixed("You gain 1 life.")
    if targets is not None or gain != ({"op": "life", "player": "$controller", "delta": 1},):
        return None
    condition = fixed_public_state_condition(
        "you have at least 10 life more than your starting life total", source_name=source_name,
    )
    if condition is None:
        return None
    transform_mechanics = (SELF_TRANSFORM_MECHANIC, "cr-701-transform")
    wrapper = {
        "op": RESOLUTION_CONDITION_OPERATION, "player": "$controller",
        "condition": condition.to_dict(), "effects": [_source_transform_effect()],
        "mechanic_ids": list(transform_mechanics), "prefix_mechanic_ids": list(prefix_mechanics),
    }
    return (
        "activated-life-threshold-source-transform-v1", (*gain, wrapper), None,
        (RESOLUTION_CONDITION_MECHANIC, *prefix_mechanics, *transform_mechanics),
    )


def _source_transform_effect():
    return {
        "op": "transform", "card": "$source.zone_object",
        "expected_transform_count": "$source.transform_count",
    }


def optional_equipped_source_transform_result(binding, body):
    if (
        (binding.event.value, binding.variant, binding.active_zone)
        != ("damage.dealt", "equipped_creature_combat_damage_a_player", "battlefield")
        or body != binding.body
        or body.casefold() != "you may transform this equipment."
    ):
        return None

    from ..rules.transform_capability_shapes import OPTIONAL_SOURCE_TRANSFORM_VERSION
    from .optional_effect_templates import FIXED_OPTIONAL_EFFECT_MECHANIC

    effect = {
        "op": "offer_optional_effect", "player": "$controller",
        "schema_version": OPTIONAL_SOURCE_TRANSFORM_VERSION,
        "effects": [_source_transform_effect()],
    }
    return ("equipped-optional-source-transform-v1", (effect,), None,
            (FIXED_OPTIONAL_EFFECT_MECHANIC, TRIGGERED_SOURCE_TRANSFORM_MECHANIC, "cr-701-transform"))
