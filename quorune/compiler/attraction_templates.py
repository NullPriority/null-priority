"""Closed Attraction instructions for a trusted resolver, without card admission."""
from enum import Enum


class AttractionAction(Enum):
    OPEN = "open"
    VISIT = "visit"


def attraction_instruction(text: str) -> AttractionAction | None:
    """Match complete single instructions only, never a trigger or optional clause."""
    if type(text) is not str:
        return None
    if text == "Open an Attraction.":
        return AttractionAction.OPEN
    if text == "Roll to visit your Attractions.":
        return AttractionAction.VISIT
    return None


ATTRACTION_OPERATION = "attraction_instruction"


def _effect(action: AttractionAction) -> dict[str, object]:
    return {"op": ATTRACTION_OPERATION, "action": action.value, "schema_version": 1}


def attraction_template(text: str):
    """Parse one controller instruction. Registration and permission stay private."""
    action = attraction_instruction(text)
    if action is None:
        return None
    name = f"attraction-{action.value}"
    return f"{name}-v1", (_effect(action),), None, (name,)


def checked_attraction_action(effect) -> AttractionAction:
    """Reject embedded deck information, preselected results and unknown versions."""
    from collections.abc import Mapping

    if (not isinstance(effect, Mapping) or type(effect.get("action")) is not str
            or type(effect.get("schema_version")) is not int):
        raise ValueError("Malformed Attraction instruction")
    action = AttractionAction(effect["action"])
    if effect != _effect(action):
        raise ValueError("Expected the complete Attraction instruction")
    return action


def checked_attraction_program(program) -> AttractionAction:
    """One whole spell, never a mode, trigger or nested instruction."""
    if ((program.event, program.active_zone) != ("resolve", "stack")
            or program.requires_arbiter or program.handlers or program.event_condition is not None
            or program.cost_schema is not None or program.target_schema is not None
            or len(program.effects) != 1):
        raise ValueError("Expected one closed Attraction spell")
    return checked_attraction_action(program.effects[0])


def provisional_attraction_program(program) -> bool:
    # No Attraction capability is registered. Do not treat an unrelated
    # dependency closure or template label as permission to promote this.
    if (program.trust_level != "provisional" or program.trigger_limit is not None
            or program.ability_id != "spell:front" or program.destination is not None
            or program.capability_dependencies or type(program.version) is not int or program.version != 1):
        return False
    try:
        action = checked_attraction_program(program)
    except ValueError:
        return False
    return program.provenance.get("template_id") == f"attraction-{action.value}-v1"
