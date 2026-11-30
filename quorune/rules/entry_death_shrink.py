"""A source's entry shrink and the repeating creature-death shrink it creates."""

from collections.abc import Mapping
from dataclasses import dataclass

from ..continuous_effect_state import ResolutionEffectSource, matching_battlefield_objects
from ..object_query import ObjectQuerySpec
from ..replacement.immutable import thaw_value
from .effect_shape_walkers import contains_nested_key

CAPABILITY = "trigger.delayed.own_entry_creature_death_shrink"
DEPENDS_ON = (
    "continuous.resolution.fixed_characteristics_until_end_of_turn",
    "trigger.event.normalized_zone_change",
    "trigger.placement.apnap",
)
MECHANICS = ("cr-603-handling-triggered-abilities", "cr-611-continuous-effects")
FIELD = "own_entry_death_shrink"
OPERATION = "modify_all_matching_permanents_until_end_of_turn"
DEATH_EVENT = "creature.dies"


@dataclass(frozen=True, slots=True)
class EntryDeathShrink:
    power: int
    toughness: int

    def __post_init__(self):
        if any(type(delta) is not int or delta >= 0 for delta in (self.power, self.toughness)):
            raise ValueError("Entry death shrink requires two fixed negative stat changes")

    def effect(self, stage: str) -> dict:
        return {"op": OPERATION, FIELD: {
            "schema_version": 1, "stage": stage, "power": self.power, "toughness": self.toughness,
        }}

    @classmethod
    def from_effect(cls, value: Mapping, stage: str):
        try:
            payload = value[FIELD]
            shrink = cls(payload["power"], payload["toughness"])
            if type(payload["schema_version"]) is int and thaw_value(value) == shrink.effect(stage):
                return shrink
        except (TypeError, KeyError):
            pass
        raise ValueError("Entry death shrink has an invalid instruction or stage")

    @property
    def death_label(self) -> str:
        return f"Each other creature gets {self.power}/{self.toughness} until end of turn"

    def delayed_template(self) -> dict:
        return {"context": {"dynamic_effects": [self.effect("death")]}}


def entry_death_shrink_program_dependencies(program):
    if not contains_nested_key((program.effects, program.handlers, program.cost_schema), FIELD):
        return ()
    if ((program.event, program.active_zone) != ("permanent.enter.self", "battlefield")
            or program.event_condition is not None or program.target_schema is not None
            or program.cost_schema is not None or program.trigger_limit is not None
            or program.handlers or len(program.effects) != 1
            or not set(MECHANICS) <= set(program.coverage)):
        raise ValueError("Entry death shrink requires its original untargeted self-entry ability")
    EntryDeathShrink.from_effect(program.effects[0], "entry")
    return (CAPABILITY, *DEPENDS_ON)


def is_closed_entry_death_shrink_program(program):
    try:
        required = entry_death_shrink_program_dependencies(program)
    except (TypeError, ValueError):
        return False
    return bool(required and set(required) <= set(program.capability_dependencies))


def collect_entry_death_shrinks(host, context, pending):
    """Materialize one ordinary trigger for this authoritative creature death."""
    from ..trigger_processing import TriggerProcessingOwner

    owner = TriggerProcessingOwner(host)
    pending.extend(
        owner.materialize_delayed_trigger(trigger, event_context=context)
        for trigger in owner.matching_delayed_triggers(DEATH_EVENT, context)
    )


def _validate_death_resolution(host, item, shrink):
    delay_ref = item.context.get("delayed_trigger_ref")
    trigger = next((trigger for trigger in host.state.delayed_triggers if trigger.ref == delay_ref), None)
    if (item.context.get("event") != DEATH_EVENT or trigger is None
            or trigger.event_kind != DEATH_EVENT or trigger.once is not False
            or trigger.controller != item.controller or trigger.source_object_id != item.source_object_id
            or trigger.source_logical_object_id != item.context.get("source_logical_object_id")
            or trigger.expires_turn_sequence != host.state.turn_sequence
            or trigger.condition or trigger.referred_object_ids or trigger.label != shrink.death_label
            or trigger.stack_template != shrink.delayed_template()
            or item.context.get("dynamic_effects") != [shrink.effect("death")]):
        raise ValueError("Creature-death shrink lost its turn-scoped trigger or original source")


def _bind_shrink_resolution(host, effect, actor):
    source = ResolutionEffectSource.from_effect(effect)
    item = next((item for item in host.state.stack if item.ref == source.stack_ref), None)
    if (item is None or item.kind != "triggered_ability" or item.controller != actor
            or item.targets or item.context.get("currently_resolving") is not True
            or not item.source_object_id or not item.context.get("source_logical_object_id")):
        raise ValueError("Entry death shrink requires its resolving ability and original source")
    stage = "death" if item.context.get("delayed_trigger_ref") else "entry"
    shrink = EntryDeathShrink.from_effect({key: value for key, value in effect.items()
                                          if key != "_runtime_source"}, stage)
    if stage == "entry":
        program = host.semantics.get(item.semantic_key)
        if (program is None or not is_closed_entry_death_shrink_program(program)
                or thaw_value(program.effects[0]) != shrink.effect("entry")):
            raise ValueError("Entry death shrink requires its original trusted entry instruction")
    else:
        _validate_death_resolution(host, item, shrink)
    return item, shrink, stage


def apply_entry_death_shrink(host, effect, *, actor, commit_stats):
    from ..semantic_runtime.values import resolve_semantic_value
    from ..trigger_processing import schedule_delayed_trigger

    item, shrink, stage = _bind_shrink_resolution(host, effect, actor)
    source = ResolutionEffectSource(item.ref, item.source_object_id, item.context["source_logical_object_id"])
    origin_ref = resolve_semantic_value(host, "$source.zone_object", item)
    query = ObjectQuerySpec(zones=("battlefield",), types_all=("creature",), exclude_ref=origin_ref)
    affected = matching_battlefield_objects(host, query)
    changed = commit_stats(
        host, {**effect, "_runtime_source": source.to_dict()}, affected, actor=actor,
        power_delta=shrink.power, toughness_delta=shrink.toughness,
    )
    if stage == "entry":
        schedule_delayed_trigger(
            host, controller=actor, label=shrink.death_label, event_kind=DEATH_EVENT,
            condition={}, stack_template=shrink.delayed_template(),
            source_object_id=source.object_id, source_logical_object_id=source.logical_object_id,
            once=False, expires_turn_sequence=host.state.turn_sequence,
        )
    return changed
