"""Typed next-cast entry schedule and exact stack recipient."""

from collections.abc import Mapping
from dataclasses import dataclass


FIELD = "next_creature_cast_entry_counter"
OPERATION = "resolve_next_creature_cast_entry_counter"
CAPABILITY = "trigger.delayed.next_creature_cast_entry_counter"
LABEL = "The next creature spell you cast this turn enters with an additional +1/+1 counter"
RULES = ("122.6a", "601.2i", "603.7", "614.1c", "614.12")


def schedule_next_creature_entry_effect(controller: str = "$controller") -> dict:
    return {"op": "delayed_trigger", "controller": controller, FIELD: 1}


def validate_schedule_effect(effect, *, controller="$controller"):
    expected = schedule_next_creature_entry_effect(controller)
    if type(effect.get(FIELD)) is not int or dict(effect) != expected:
        raise ValueError("The next-creature entry schedule has a closed payload")


def validate_next_creature_cast_entry_trigger(trigger):
    if (trigger.event_kind != "spell.cast"
            or set(trigger.condition) != {FIELD}
            or type(trigger.condition[FIELD]) is not int or trigger.condition[FIELD] != 1
            or type(trigger.controller) is not str or not trigger.controller
            or trigger.once is not True or type(trigger.active) is not bool
            or type(trigger.created_turn_sequence) is not int or trigger.created_turn_sequence < 0
            or type(trigger.expires_turn_sequence) is not int
            or trigger.expires_turn_sequence != trigger.created_turn_sequence
            or trigger.stack_template != {} or trigger.referred_object_ids
            or type(trigger.source_object_id) is not str or not trigger.source_object_id
            or type(trigger.source_logical_object_id) is not str or not trigger.source_logical_object_id):
        raise ValueError("The next-creature entry trigger requires its source and same-turn one-shot window")


@dataclass(frozen=True, slots=True)
class CastEntryRecipient:
    stack_ref: str
    object_id: str
    logical_object_id: str

    def __post_init__(self):
        if any(type(value) is not str or not value for value in (
            self.stack_ref, self.object_id, self.logical_object_id,
        )):
            raise ValueError("A creature cast entry recipient requires an exact stack incarnation")

    def to_dict(self):
        return {"stack_ref": self.stack_ref, "object_id": self.object_id,
                "logical_object_id": self.logical_object_id}

    @classmethod
    def from_dict(cls, value):
        if not isinstance(value, Mapping) or set(value) != {"stack_ref", "object_id", "logical_object_id"}:
            raise ValueError("The creature cast entry recipient fields are closed")
        return cls(**value)

    def matches(self, item, card):
        return (item.ref == self.stack_ref and item.card_object_id == self.object_id
                and card is not None and card.logical_object_id == self.logical_object_id
                and card.zone == "stack")
