"""Bind a nontarget battlefield choice to an exact linked departure."""

from collections.abc import Mapping
from dataclasses import dataclass

from ..continuous_effect_model import ContinuousObjectIdentity
from ..replacement.immutable import FrozenMap


LINKED_CREATURE_FIELD = "chosen_creature_departure"
LINKED_CREATURE_ANNOTATION = "chosen_creature_departure_v1"
LINKED_CREATURE_CAPABILITY = "trigger.linked_chosen_creature_departure"
LINKED_CREATURE_CONDITION = "chosen_creature_left_battlefield"
CHOSEN_CREATURE_CANDIDATES = "_linked_creature_candidates"
CHOSEN_CREATURE_DEBUFF = "linked_creature_debuff"
LINKED_CREATURE_REQUIREMENTS = (
    LINKED_CREATURE_CAPABILITY,
    "trigger.event.normalized_zone_change",
    "trigger.placement.apnap",
    "continuous.resolution.fixed_characteristics_until_end_of_turn",
    "permanent.transform.face_change",
)


def linked_creature_choice_instruction():
    return {"op": "choose_objects", LINKED_CREATURE_FIELD: 1}


def linked_creature_departure_condition():
    return {"field": LINKED_CREATURE_CONDITION, "op": "eq", "value": True}


def linked_creature_transform_effect():
    return {"op": "transform", "card": "$source.zone_object",
            "expected_transform_count": "$source.transform_count"}


def linked_creature_debuff_result(selected, stack_ref):
    return {
        "op": "modify_all_matching_permanents_until_end_of_turn",
        CHOSEN_CREATURE_DEBUFF: 1,
        "selected": selected.to_dict() if selected is not None else None,
        "stack_ref": stack_ref,
    }


@dataclass(frozen=True, slots=True)
class ChosenCreatureDepartureLink:
    source: ContinuousObjectIdentity
    selected: ContinuousObjectIdentity

    def __post_init__(self):
        if (not isinstance(self.source, ContinuousObjectIdentity)
                or not isinstance(self.selected, ContinuousObjectIdentity)):
            raise ValueError("A linked creature choice requires original incarnations")

    def to_dict(self):
        return {"schema_version": 1, "source": self.source.to_dict(), "selected": self.selected.to_dict()}

    @classmethod
    def from_dict(cls, value):
        if (not isinstance(value, Mapping) or set(value) != {"schema_version", "source", "selected"}
                or type(value["schema_version"]) is not int or value["schema_version"] != 1):
            raise ValueError("Malformed linked creature choice")
        return cls(ContinuousObjectIdentity.from_dict(value["source"]),
                   ContinuousObjectIdentity.from_dict(value["selected"]))


def read_chosen_creature_departure_links(card):
    value = card.annotations.get(LINKED_CREATURE_ANNOTATION, ())
    if not isinstance(value, (tuple, list)):
        raise ValueError("Malformed linked creature choices")
    return tuple(ChosenCreatureDepartureLink.from_dict(row) for row in value)


def chosen_creature_departure_matches(source, event):
    if event.get("from") != "battlefield" or event.get("to") == "battlefield":
        return False
    return any(link.source.object_id == source.object_id
               and link.source.logical_object_id == source.logical_object_id
               and link.selected.logical_object_id == event.get("card_object_identity")
               for link in read_chosen_creature_departure_links(source))


def linked_creature_runtime_dependencies(program):
    condition = program.event_condition
    writes_link = any(LINKED_CREATURE_FIELD in effect for effect in program.effects)
    reads_link = isinstance(condition, Mapping) and condition.get("field") == LINKED_CREATURE_CONDITION
    if not (writes_link or reads_link or LINKED_CREATURE_CAPABILITY in program.capability_dependencies):
        return ()
    if (program.active_zone != "battlefield" or program.target_schema is not None
            or program.cost_schema is not None or program.handlers or len(program.effects) != 1):
        raise ValueError("Linked creature choice requires its exact nontarget triggers")
    effect, = program.effects
    if (writes_link and not reads_link and program.event == "permanent.enter.self" and condition is None
            and type(effect.get(LINKED_CREATURE_FIELD)) is int
            and effect == FrozenMap(linked_creature_choice_instruction())):
        return LINKED_CREATURE_REQUIREMENTS
    if (reads_link and not writes_link and program.event == "permanent.leave"
            and condition == FrozenMap(linked_creature_departure_condition())
            and type(condition.get("value")) is bool and effect == FrozenMap(linked_creature_transform_effect())):
        return LINKED_CREATURE_REQUIREMENTS
    raise ValueError("Linked creature trigger changed its source, condition or result")
