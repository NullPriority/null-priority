"""The typed two-instruction follow-up for opponents who actually drew."""

from collections.abc import Mapping
from dataclasses import dataclass, replace

from ..native_rules import native
from .effect_shape_walkers import contains_nested_key


DISTINCT_DRAW_CAPABILITY = "zone.draw.distinct_opponent_followup"
DISTINCT_DRAW_PHASE = "distinct_opponent_draw_phase"
DISTINCT_DRAW_ACTION = "count_distinct_opponent_draw"
DISTINCT_DRAW_OBSERVER = "distinct_opponent_draw_observer"
DISTINCT_DRAW_RECEIPT = "_distinct_opponent_draw_receipt"
_REQUIRED = ("zone.draw.library_to_hand", "zone.draw.result_generated_ordering", DISTINCT_DRAW_CAPABILITY)


@dataclass(frozen=True, slots=True)
class CountDistinctOpponentDraw:
    """Observe a committed draw descended from one spell's opponent batch."""

    stack_ref: str
    controller: str
    selected: bool = False

    def __post_init__(self):
        if not native.valid_distinct_draw_observer(self.stack_ref, self.controller, self.selected):
            raise ValueError("An opponent draw observer requires a resolved stack and controller")

    def to_dict(self):
        data = {"action": DISTINCT_DRAW_ACTION, "stack_ref": self.stack_ref, "controller": self.controller}
        if self.selected:
            data["schema_version"] = 2
        return data

    @classmethod
    def from_dict(cls, value):
        selected = native.distinct_draw_observer_variant(value, DISTINCT_DRAW_ACTION)
        if selected is None:
            raise ValueError("An opponent draw observer requires exact typed fields")
        return cls(value["stack_ref"], value["controller"], selected)


@dataclass(frozen=True, slots=True)
class DistinctOpponentDrawReceipt:
    """Record only public seats that drew through the observed instruction."""

    observer: CountDistinctOpponentDraw
    opponents: tuple[str, ...]
    drawers: tuple[str, ...] = ()

    def __post_init__(self):
        if not (isinstance(self.opponents, tuple) and isinstance(self.drawers, tuple)
                and native.valid_distinct_draw_receipt_seats(
                    self.opponents, self.drawers, self.observer.controller, self.observer.selected,
                )):
            raise ValueError("The draw receipt requires sorted distinct authorized seats and only their drawers")

    def with_drawer(self, seat):
        updated = native.distinct_draw_receipt_add(self.opponents, self.drawers, seat)
        return self if updated is None else replace(self, drawers=tuple(updated))

    def to_dict(self):
        key = "participants" if self.observer.selected else "opponents"
        return {**self.observer.to_dict(), "schema_version": 2 if self.observer.selected else 1,
                key: list(self.opponents), "drawers": list(self.drawers)}

    @classmethod
    def from_dict(cls, value, observer):
        key = "participants" if observer.selected else "opponents"
        identity = {**observer.to_dict(), "schema_version": 2 if observer.selected else 1}
        if (not isinstance(value, Mapping) or set(value) != {*identity, key, "drawers"}
                or type(value["schema_version"]) is not int
                or any(value[field] != expected for field, expected in identity.items())
                or not isinstance(value[key], list) or not isinstance(value["drawers"], list)):
            raise ValueError("The receipt must match its exact opponent draw observer")
        return cls(observer, tuple(value[key]), tuple(value["drawers"]))


def distinct_opponent_draw_effects():
    return (
        {"op": "draw_each_player", "schema_version": 1, DISTINCT_DRAW_PHASE: "opponents"},
        {"op": "draw", "schema_version": 1, DISTINCT_DRAW_PHASE: "controller"},
    )


def distinct_draw_node_capabilities(effects, target_schema):
    if (target_schema is None and tuple(effects) == distinct_opponent_draw_effects()
            and all(type(effect["schema_version"]) is int for effect in effects)):
        return _REQUIRED
    return ()


def distinct_draw_runtime_dependencies(program):
    if (DISTINCT_DRAW_CAPABILITY not in program.capability_dependencies
            and not contains_nested_key((program.effects, program.handlers), DISTINCT_DRAW_PHASE)):
        return ()
    required = distinct_draw_node_capabilities(program.effects, program.target_schema)
    if (not required or (program.event, program.active_zone) != ("resolve", "stack")
            or not program.ability_id.startswith("spell:") or program.cost_schema is not None
            or program.event_condition is not None or program.handlers):
        raise ValueError("An opponent draw follow-up requires its complete untargeted spell")
    return required
