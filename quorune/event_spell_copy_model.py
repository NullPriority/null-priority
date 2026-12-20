"""Immutable information for an exact spell referenced by its cast trigger."""

from collections.abc import Mapping
from dataclasses import dataclass

EVENT_SPELL_COPY_CAPABILITY='stack.copy.cast_event_spell'
EVENT_SPELL_COPY_MECHANIC='cast-event-spell-copy'
EVENT_SPELL_COPY_CONTEXT='event_spell_copy_source'
CAST_SPELL_TOKEN_ORACLE_CONTEXT = 'cast_spell_token_oracle_id'


def cast_spell_token_condition():
    """The actual original spell cast by its own controller."""
    return {"all": [
        {"field":"controller","op":"eq","value":"$source.controller"},
        {"field":"card","op":"eq","value":"$source.ref"},
    ]}


def event_spell_copy_effect(*,retain_targets_only=False):
    return {'op':'copy_stack_item','stack':'$context.stack','copy_source':'$context.'+EVENT_SPELL_COPY_CONTEXT,
        **({'retain_targets_only':True} if retain_targets_only else {})}


NEXT_CAST_COPY_CAPABILITY = "trigger.delayed.next_cast_spell_copy"
NEXT_CAST_COPY_MECHANIC = "fixed-next-cast-spell-copy"
NEXT_CAST_COPY_FIELD = "next_cast_copy"
NEXT_CAST_COMMANDER_COPY_CAPABILITY = "trigger.delayed.next_cast_commander_copy"
NEXT_CAST_COMMANDER_COPY_CONTEXT = "next_cast_commander_copy"
COMMANDER_CAST_COUNT = "controller_commander_cast_count"
COMMANDER_CAST_COPY_CAPABILITY = "trigger.commander_cast_copy"


@dataclass(frozen=True, slots=True)
class NextCastCopySpec:
    scope: str
    maximum_mana_value: int | None = None
    copies: int | str = 1
    schema_version: int = 1

    def __post_init__(self) -> None:
        if (type(self.schema_version) is not int or self.schema_version not in {1, 2}
                or type(self.scope) is not str or self.scope not in {"instant_or_sorcery", "lesson", "any"}
                or (self.maximum_mana_value is not None
                    and (type(self.maximum_mana_value) is not int or self.maximum_mana_value < 0))):
            raise ValueError("Next-cast copy requires a closed spell scope and mana ceiling")
        if self.uses_commander_count:
            if (type(self.copies) is not str or self.copies != COMMANDER_CAST_COUNT
                    or self.scope != "instant_or_sorcery" or self.maximum_mana_value is not None):
                raise ValueError("The commander count requires the next instant or sorcery with no mana ceiling")
        elif type(self.copies) is not int or self.copies not in (1, 2):
            raise ValueError("The fixed next-cast copy count must be one or two")

    @property
    def uses_commander_count(self) -> bool:
        return self.schema_version == 2

    @property
    def capability_dependencies(self) -> tuple[str, ...]:
        if not self.uses_commander_count:
            return (NEXT_CAST_COPY_CAPABILITY,)
        from .commander_cast_count_model import COMMANDER_CAST_COUNT_CAPABILITY

        return (NEXT_CAST_COPY_CAPABILITY, NEXT_CAST_COMMANDER_COPY_CAPABILITY,
                COMMANDER_CAST_COUNT_CAPABILITY, COMMANDER_CAST_COPY_CAPABILITY)

    def to_dict(self):
        return {"schema_version": self.schema_version, "scope": self.scope,
                "maximum_mana_value": self.maximum_mana_value, "copies": self.copies}

    @classmethod
    def from_dict(cls, value):
        if not isinstance(value, Mapping) or set(value) != {"schema_version", "scope", "maximum_mana_value", "copies"}:
            raise ValueError("Next-cast copy spec fields are closed")
        return cls(**dict(value))


def next_cast_copy_effect(spec: NextCastCopySpec):
    return {"op": "delayed_trigger", "controller": "$controller", NEXT_CAST_COPY_FIELD: spec.to_dict()}


def next_cast_copy_payload(effect, *, actor="$controller"):
    fields = {"op", "controller", NEXT_CAST_COPY_FIELD}
    if actor != "$controller":
        fields.add("_runtime_source")
    if not isinstance(effect, Mapping) or set(effect) != fields or effect["op"] != "delayed_trigger" or effect["controller"] != actor:
        raise ValueError("Next-cast copy effect requires a closed controller and source")
    return NextCastCopySpec.from_dict(effect[NEXT_CAST_COPY_FIELD])


def next_cast_copy_trigger_spec(trigger):
    if (trigger.event_kind != "spell.cast" or set(trigger.condition) != {NEXT_CAST_COPY_FIELD}
            or type(trigger.controller) is not str or not trigger.controller or type(trigger.active) is not bool
            or trigger.once is not True or type(trigger.created_turn_sequence) is not int
            or trigger.created_turn_sequence < 0 or type(trigger.expires_turn_sequence) is not int
            or trigger.expires_turn_sequence != trigger.created_turn_sequence or trigger.stack_template != {}
            or trigger.referred_object_ids
            or not isinstance(trigger.source_object_id, str) or not trigger.source_object_id
            or not isinstance(trigger.source_logical_object_id, str) or not trigger.source_logical_object_id):
        raise ValueError("Next-cast copy trigger requires its original source and same-turn one-shot window")
    return NextCastCopySpec.from_dict(trigger.condition[NEXT_CAST_COPY_FIELD])


SAME_TURN_CAST_KEYWORD_FIELD = "same_turn_noncreature_keyword"
SAME_TURN_CAST_KEYWORD_CAPABILITY = "trigger.delayed.same_turn_noncreature_keyword"
SAME_TURN_CAST_KEYWORD_MECHANIC = "same-turn-noncreature-keyword"
SAME_TURN_CAST_KEYWORD_REQUIRED = (
    SAME_TURN_CAST_KEYWORD_CAPABILITY,
    "trigger.event.normalized_spell_cast",
    "trigger.placement.apnap",
    "target.revalidate_resolution",
    "continuous.resolution.fixed_characteristics_until_end_of_turn",
    "combat.damage.participation.strike_steps",
)


def same_turn_cast_keyword_effect():
    return {"op": "delayed_trigger", "controller": "$controller", SAME_TURN_CAST_KEYWORD_FIELD: 1}


def validate_same_turn_cast_keyword_effect(effect, *, actor="$controller"):
    expected = {**same_turn_cast_keyword_effect(), "controller": actor}
    if (not isinstance(effect, Mapping)
            or type(effect.get(SAME_TURN_CAST_KEYWORD_FIELD)) is not int
            or (dict(effect) if actor == "$controller" else {
                key: value for key, value in effect.items() if key != "_runtime_source"
            }) != expected
            or actor != "$controller" and "_runtime_source" not in effect):
        raise ValueError("Same-turn cast keyword requires its closed, versioned instruction")


def same_turn_cast_keyword_target_schema():
    return {"zones": ["battlefield"], "categories": ["permanent"], "count": 1,
            "types_any": ["creature"], "controller_relation": "you"}


def same_turn_cast_keyword_result():
    return {"op": "grant_keyword_until_end_of_turn", "card": "$target.0", "keyword": "Double Strike"}


SAME_TURN_CAST_COUNTER_FIELD = "same_turn_spell_cast_counter"
SAME_TURN_CAST_COUNTER_CAPABILITY = "saga.chapter.multi_delayed_cast_plus1_counter_target"
SAME_TURN_CAST_COUNTER_MECHANIC = "same-turn-spell-cast-counter"
SAME_TURN_CAST_COUNTER_REQUIRED = (
    SAME_TURN_CAST_COUNTER_CAPABILITY,
    "counter.producer.fixed_effect",
    "counter.producer.saga_lore",
    "trigger.event.normalized_spell_cast",
    "trigger.placement.apnap",
    "target.revalidate_resolution",
)


def same_turn_cast_counter_effect():
    return {"op": "delayed_trigger", "controller": "$controller", SAME_TURN_CAST_COUNTER_FIELD: 1}


def validate_same_turn_cast_counter_effect(effect, *, actor="$controller"):
    expected = {**same_turn_cast_counter_effect(), "controller": actor}
    if (not isinstance(effect, Mapping)
            or type(effect.get(SAME_TURN_CAST_COUNTER_FIELD)) is not int
            or (dict(effect) if actor == "$controller" else {
                key: value for key, value in effect.items() if key != "_runtime_source"
            }) != expected
            or actor != "$controller" and "_runtime_source" not in effect):
        raise ValueError("Same-turn cast counter requires its closed, versioned instruction")


def same_turn_cast_counter_target_schema():
    return {"zones": ["battlefield"], "categories": ["permanent"], "count": 1,
            "types_any": ["creature"], "controller_relation": "you"}


def same_turn_cast_counter_result():
    return {"op": "place_counters", "card": "$target.0", "counter": "+1/+1", "amount": 1, "source": "$source"}
