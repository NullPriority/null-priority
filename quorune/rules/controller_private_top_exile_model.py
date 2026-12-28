"""Closed spell instructions for private library tops and enduring play permissions."""

from collections.abc import Mapping
from dataclasses import dataclass

from ..creature_subtypes import canonical_creature_subtype


CONTROLLER_PRIVATE_TOP_EXILE_OPERATION = "exile_controller_library_tops_private_play"
CONTROLLER_PRIVATE_TOP_EXILE_CAPABILITY = "library.exile.controller_top_private_conditional_play"
CONTROLLER_PRIVATE_TOP_EXILE_MECHANIC = "controller-private-top-conditional-play"
CONTROLLER_PRIVATE_TOP_EXILE_RULES = ("305.1", "400.7", "406.3", "406.3a", "601.2", "608.2c", "609.3")


EACH_PRIVATE_TOP_OPERATION = "exile_each_library_top_private_free_play"
EACH_PRIVATE_TOP_MECHANIC = "each-library-top-private-free-play"
EACH_PRIVATE_TOP_DEPENDENCIES = (
    "spell.exile_top_each_library_face_down_free_play", "zone.change.destination_replacement",
)


@dataclass(frozen=True, slots=True)
class EachLibraryTopFreePlay:
    """One private look and simultaneous exile, with play tied to each arrival."""

    dependencies = EACH_PRIVATE_TOP_DEPENDENCIES

    def instruction(self):
        return {"op": EACH_PRIVATE_TOP_OPERATION, "schema_version": 1, "player": "$controller"}

    @classmethod
    def from_instruction(cls, effect, *, actor=None):
        if (not isinstance(effect, Mapping) or type(effect.get("schema_version")) is not int
                or dict(effect) != {**cls().instruction(), "player": "$controller" if actor is None else actor}):
            raise ValueError("Private free play requires one top card per library and the original controller")
        return cls()


@dataclass(frozen=True, slots=True)
class ControllerPrivateTopExile:
    """One fixed count and a currently controlled permanent's creature subtype."""

    subtype: str
    dependencies = (CONTROLLER_PRIVATE_TOP_EXILE_CAPABILITY,)

    def __post_init__(self):
        if type(self.subtype) is not str or canonical_creature_subtype(self.subtype) != self.subtype:
            raise ValueError("Private top exile requires a canonical creature subtype")

    def instruction(self):
        return {"op": CONTROLLER_PRIVATE_TOP_EXILE_OPERATION, "schema_version": 1,
                "player": "$controller", "count": 2, "subtype": self.subtype}

    @classmethod
    def from_instruction(cls, effect, *, actor=None):
        if (not isinstance(effect, Mapping)
                or set(effect) != {"op", "schema_version", "player", "count", "subtype"}
                or effect["op"] != CONTROLLER_PRIVATE_TOP_EXILE_OPERATION
                or type(effect["schema_version"]) is not int or effect["schema_version"] != 1
                or type(effect["count"]) is not int or effect["count"] != 2
                or effect["player"] != ("$controller" if actor is None else actor)):
            raise ValueError("Private top exile requires its closed controller-library instruction")
        return cls(effect["subtype"])


def private_top_spec(effect, *, actor=None):
    model = EachLibraryTopFreePlay if effect.get("op") == EACH_PRIVATE_TOP_OPERATION else ControllerPrivateTopExile
    return model.from_instruction(effect, actor=actor)


def _private_top_exile_instructions(value):
    if isinstance(value, Mapping):
        if value.get("op") in (CONTROLLER_PRIVATE_TOP_EXILE_OPERATION, EACH_PRIVATE_TOP_OPERATION):
            yield value
        for child in value.values():
            yield from _private_top_exile_instructions(child)
    elif isinstance(value, (list, tuple)):
        for child in value:
            yield from _private_top_exile_instructions(child)


def controller_private_top_exile_program_dependencies(program, values):
    """Require the closed private batch to be the whole untargeted spell."""
    instructions = tuple(_private_top_exile_instructions(values))
    if not instructions:
        return ()
    if (program.event != "resolve" or not program.ability_id.startswith("spell:")
            or program.target_schema is not None or len(instructions) != 1
            or tuple(program.effects) != instructions):
        raise ValueError("Private controller-library exile requires one untargeted spell instruction")
    if instructions[0].get("op") == EACH_PRIVATE_TOP_OPERATION and program.active_zone != "stack":
        raise ValueError("A free private library spell must resolve from the stack")
    return private_top_spec(instructions[0]).dependencies


def is_closed_controller_private_top_exile_program(program):
    try:
        required = controller_private_top_exile_program_dependencies(program, program.effects)
    except (TypeError, ValueError):
        return False
    return bool(required) and set(required) <= set(program.capability_dependencies)
