from __future__ import annotations

"""Closed schema vocabulary for CR 702.145 and CR 732."""

from dataclasses import dataclass
from enum import Enum
from collections.abc import Mapping


DAY_NIGHT_CAPABILITY_ID = "card_form.day_night"
DAY_NIGHT_MECHANIC_ID = "daybound-and-nightbound"
DAY_NIGHT_DESIGNATION_OPERATION = "set_day_night"
DAY_NIGHT_DESIGNATION_CAPABILITY = "game.day_night.fixed_designation"
DAY_NIGHT_DESIGNATION_MECHANIC = "fixed-day-night-designation"
DAYBOUND_TEMPLATE_ID = "daybound-static-v1"
NIGHTBOUND_TEMPLATE_ID = "nightbound-static-v1"


class DayNightBoundMode(str, Enum):
    DAYBOUND = "daybound"
    NIGHTBOUND = "nightbound"

    @property
    def template_id(self) -> str:
        return (
            DAYBOUND_TEMPLATE_ID
            if self is DayNightBoundMode.DAYBOUND
            else NIGHTBOUND_TEMPLATE_ID
        )


def bound_program_mode(program: object) -> DayNightBoundMode | None:
    """Resolve a bound template without reading keyword labels or card text."""
    provenance = getattr(program, "provenance", None)
    template = provenance.get("template_id") if isinstance(provenance, Mapping) else None
    if template == DAYBOUND_TEMPLATE_ID:
        return DayNightBoundMode.DAYBOUND
    if template == NIGHTBOUND_TEMPLATE_ID:
        return DayNightBoundMode.NIGHTBOUND
    return None


class DayNightError(ValueError):
    """A day/night descriptor, designation, or transition is malformed."""


def validate_day_night_designation(effect):
    if (not isinstance(effect, Mapping) or set(effect)!={'op','designation'}
            or effect['op']!=DAY_NIGHT_DESIGNATION_OPERATION
            or type(effect['designation']) is not str or effect['designation'] not in {'day','night'}):
        raise DayNightError('Day/night instruction requires a closed designation enum')


@dataclass(frozen=True, slots=True)
class DayNightBoundSpec:
    mode: DayNightBoundMode
    schema_version: int = 1

    def __post_init__(self) -> None:
        if self.schema_version != 1 or type(self.schema_version) is not int:
            raise DayNightError("Unsupported day/night schema version")
        if not isinstance(self.mode, DayNightBoundMode):
            raise DayNightError("Day/night bound mode is invalid")

    @property
    def template_id(self) -> str:
        return self.mode.template_id


__all__ = [
    "DAYBOUND_TEMPLATE_ID",
    "DAY_NIGHT_CAPABILITY_ID",
    "DAY_NIGHT_MECHANIC_ID",
    "DayNightBoundMode",
    "DayNightBoundSpec",
    "DayNightError",
    "NIGHTBOUND_TEMPLATE_ID",
]


DAY_ENTRY_CAPABILITY = "card_form.initial_day_as_enters"
DAY_ENTRY_HANDLER = "replacement.zone.initial_day.v1"
DAY_ENTRY_FIELD = "entry_initial_day"
DAY_TOGGLE_EVENT = "game.day_night.changed"
DAY_TOGGLE_COUNTER_CAPABILITY = "counter.producer.day_night_toggle"
DAY_TOGGLE_COUNTER_VARIANT = "day_night_toggle_source_counter"


def day_entry_descriptor():
    return {"handler_id":DAY_ENTRY_HANDLER, "schema_version":1, "event":"zone.change"}


def day_night_toggle_condition():
    return {"any": [{"all": [{"field":"from", "op":"eq", "value":before},
                             {"field":"to", "op":"eq", "value":after}]}
                    for before, after in (("day","night"),("night","day"))]}


def day_night_toggle_profile_blocker(event, required, profile):
    """Restrict the five additional outcomes, preserving the source counter."""
    if (event == DAY_TOGGLE_EVENT and profile != "commander_review"
            and DAY_TOGGLE_COUNTER_CAPABILITY not in required):
        return f"profile:day_night_toggle_effect:{profile}"
    return None


def day_night_toggle_runtime_dependencies(program):
    if (program.event != DAY_TOGGLE_EVENT
            and DAY_TOGGLE_COUNTER_CAPABILITY not in program.capability_dependencies
            and program.provenance.get("template_id") not in (
                "day-night-toggle-effect-v1", "day-night-toggle-counter-v1",
            )):
        return ()
    from .ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
    from .replacement.immutable import thaw_value

    if ((program.event, program.active_zone) != (DAY_TOGGLE_EVENT, "battlefield")
            or thaw_value(program.event_condition) != day_night_toggle_condition()
            or len(program.effects) != 1 or program.cost_schema is not None or program.handlers
            or program.trigger_limit is not None or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage):
        raise ValueError("A day/night toggle requires the original battlefield occurrence.")
    effect = thaw_value(program.effects[0])
    target = thaw_value(program.target_schema)
    dependencies = _toggle_result_dependencies(effect, target)
    if not dependencies or (DAY_TOGGLE_COUNTER_CAPABILITY in program.capability_dependencies
                            and DAY_TOGGLE_COUNTER_CAPABILITY not in dependencies):
        raise ValueError("Unsupported day/night toggle result or target.")
    return (*dependencies, "trigger.event.normalized_public_action", "trigger.placement.apnap")


def _toggle_result_dependencies(effect, target):
    permanent = {"zones": ["battlefield"], "categories": ["permanent"], "count": 1}
    if target is not None and type(target.get("count")) is not int:
        return ()
    if effect.get("op") == "place_counters" and type(effect.get("amount")) is int:
        counter = {"op": "place_counters", "counter": "+1/+1", "amount": 1, "source": "$source"}
        if target is None and effect == {**counter, "card": "$source.zone_object"}:
            return (DAY_TOGGLE_COUNTER_CAPABILITY, "counter.producer.fixed_effect")
        if (target == {**permanent, "types_any": ["creature"], "controller_relation": "you"}
                and effect == {**counter, "card": "$target.0"}):
            return ("counter.producer.fixed_effect", "target.revalidate_resolution")
    if (target == {**permanent, "types_none": ["land"]}
            and effect.get("op") == "choose_option" and effect.get("player") == "$controller"):
        from .source_tap_effect import optional_target_tap_state_capabilities

        # The exact nonland target above has one negative type predicate.
        return optional_target_tap_state_capabilities(effect, ("target.permanent.characteristic_predicate",))
    if target is not None:
        return ()
    if (effect == {"op": "draw", "player": "$controller", "count": 1, "private": True}
            and type(effect["count"]) is int and effect["private"] is True):
        return ("zone.draw.library_to_hand",)
    if (effect == {"op": "damage_each_opponent", "source": "$source", "amount": 1}
            and type(effect["amount"]) is int):
        return ("damage.amount.positive", "damage.result.player_life", "damage.source.stack_current_or_lki")
    if effect.get("op") == "discard_draw_up_to" and effect.get("maximum") == 2:
        from .discard_result_model import FIXED_SUBSET_DISCARD_DRAW_CAPABILITY, validate_fixed_subset_discard_draw

        validate_fixed_subset_discard_draw(effect)
        return (FIXED_SUBSET_DISCARD_DRAW_CAPABILITY,)
    return ()
