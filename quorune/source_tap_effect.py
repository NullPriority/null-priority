from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from .next_turn_effect import NEXT_TURN_EFFECT_FIELD


SOURCE_TAP_EFFECT_FIELD = "while_source_remains_tapped"
SOURCE_TAP_EFFECT_CAPABILITY = "continuous.resolution.while_source_remains_tapped"
SOURCE_TAP_UNTAP_CAPABILITY = "untap.step.while_source_remains_tapped"
SOURCE_CONTROL_UNTAP_CAPABILITY = "untap.step.while_source_remains_controlled"
SOURCE_CONTROL_UNTAP_FIELD = "controlled_source_untap_restraint_version"
OPTIONAL_SOURCE_CONTROL_UNTAP_VERSION = 2
SOURCE_TAP_MODIFIER_VERSION = 13
RUNTIME_SOURCE_CONTINUITY_FIELD = "_runtime_source_continuity"


def split_source_tap_effect(effect: Mapping[str, Any]) -> tuple[Mapping[str, Any], bool]:
    if SOURCE_TAP_EFFECT_FIELD not in effect:
        return effect, False
    version = effect.get("schema_version")
    if (
        effect[SOURCE_TAP_EFFECT_FIELD] is not True
        or effect.get("op") != "apply_source_characteristics_until_end_of_turn"
        or type(version) is not int
        or version not in {2, 6, SOURCE_TAP_MODIFIER_VERSION}
        or NEXT_TURN_EFFECT_FIELD in effect
        or version == 6 and (effect.get("maximum_targets") != 1 or "announced_target_count" in effect)
    ):
        raise ValueError("Tapped-source duration requires one supported fixed characteristic result")
    return {key: value for key, value in effect.items() if key != SOURCE_TAP_EFFECT_FIELD}, True


def split_source_tap_untap_restraint(effect: Mapping[str, Any]) -> tuple[Mapping[str, Any], bool]:
    if SOURCE_TAP_EFFECT_FIELD not in effect:
        return effect, False
    operation = effect.get("op")
    if (
        effect[SOURCE_TAP_EFFECT_FIELD] is not True
        or operation not in ("tap", "set_public_tap_state")
        or (operation == "set_public_tap_state" and effect.get("tapped") is not True)
    ):
        raise ValueError("A tapped-source untap restraint requires a supported tap instruction")
    return {key: value for key, value in effect.items() if key != SOURCE_TAP_EFFECT_FIELD}, True


def split_source_control_untap_restraint(effect: Mapping[str, Any]) -> tuple[Mapping[str, Any], bool]:
    if SOURCE_CONTROL_UNTAP_FIELD not in effect:
        return effect, False
    version = effect[SOURCE_CONTROL_UNTAP_FIELD]
    if (
        type(version) is not int or version not in {1, OPTIONAL_SOURCE_CONTROL_UNTAP_VERSION}
        or effect.get("op") != "tap" or SOURCE_TAP_EFFECT_FIELD in effect
    ):
        raise ValueError("Source-control untap restraint requires its versioned single tap")
    return {key: value for key, value in effect.items() if key != SOURCE_CONTROL_UNTAP_FIELD}, True


def source_tap_effect_dependencies(value: Any) -> tuple[str, ...]:
    required = set()
    if isinstance(value, Mapping):
        if SOURCE_CONTROL_UNTAP_FIELD in value:
            split_source_control_untap_restraint(value)
            required.add(SOURCE_CONTROL_UNTAP_CAPABILITY)
        if SOURCE_TAP_EFFECT_FIELD in value:
            if value.get("op") in ("tap", "set_public_tap_state"):
                split_source_tap_untap_restraint(value)
                required.add(SOURCE_TAP_UNTAP_CAPABILITY)
            else:
                split_source_tap_effect(value)
                required.add(SOURCE_TAP_EFFECT_CAPABILITY)
        children = value.values()
    elif isinstance(value, (list, tuple)):
        children = value
    else:
        return ()
    # Check every child even when an earlier one requires the capability.
    for child in children:
        required.update(source_tap_effect_dependencies(child))
    return tuple(sorted(required))


def optional_target_tap_state_capabilities(
    effect: Mapping[str, object],
    target_capabilities: tuple[str, ...],
) -> tuple[str, ...]:
    if set(effect) != {
        "op",
        "player",
        "prompt",
        "options",
        "then_by_choice",
    } or effect.get("op") != "choose_option":
        return ()
    options = effect.get("options")
    then_by_choice = effect.get("then_by_choice")
    choice_rows = (
        {key: list(value) for key, value in then_by_choice.items()}
        if isinstance(then_by_choice, Mapping)
        and all(isinstance(value, (list, tuple)) for value in then_by_choice.values())
        else None
    )
    if (
        effect.get("player") not in ("$controller", "$context.player")
        or effect.get("prompt") != "Tap, untap, or leave the target unchanged."
        or not isinstance(options, (list, tuple))
        or list(options) != [
            {"id": "tap", "label": "Tap"},
            {"id": "untap", "label": "Untap"},
            {"id": "decline", "label": "Leave unchanged"},
        ]
        or choice_rows is None
        or set(choice_rows) != {"tap", "untap", "decline"}
        or choice_rows["tap"] != [{"op": "tap", "card": "$target.0"}]
        or choice_rows["untap"] != [{"op": "untap", "card": "$target.0"}]
        or choice_rows["decline"] != []
    ):
        return ()
    return (
        "permanent.tap.effect",
        "permanent.tap_state.optional_choice",
        "permanent.untap.effect",
        *target_capabilities,
        "target.revalidate_resolution",
    )
