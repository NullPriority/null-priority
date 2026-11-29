"""Public permanent-type choices before one simultaneous sacrifice batch."""

from collections.abc import Mapping
from dataclasses import dataclass

from ..external_entry_state_model import PERMANENT_CARD_TYPES
from ..replacement.immutable import FrozenMap
from .effect_shape_walkers import nested_effects


KEEP_PERMANENTS_BY_TYPE_OPERATION = "choose_permanents_to_keep_by_type"
KEEP_PERMANENTS_BY_TYPE_CAPABILITY = "choice.affected_player.keep_by_permanent_type"
KEEP_PERMANENTS_BY_TYPE_TEMPLATE = "keep-permanents-by-type-then-sacrifice-v1"
OPPONENT_KEEP_TYPES_CAPABILITY = "choice.affected_player.opponent_keep_each_permanent_type"
OPPONENT_KEEP_TYPES_MODE = "opponent_all_types_choice"
_KEEP_TYPES = ("artifact", "creature", "enchantment")


@dataclass(frozen=True, slots=True)
class KeepPermanentsByType:
    mode: str

    def __post_init__(self):
        if type(self.mode) is not str or self.mode not in {
            "nonland_self_choice", "nonland_controller_choice", "land_self_choice", OPPONENT_KEEP_TYPES_MODE,
        }:
            raise ValueError("Keep-by-type sacrifice requires one exact printed chooser and domain")

    @property
    def opponents_only(self):
        return self.mode == OPPONENT_KEEP_TYPES_MODE

    @property
    def schema_version(self):
        return 2 if self.opponents_only else 1

    @property
    def types(self):
        if self.opponents_only:
            return tuple(sorted(PERMANENT_CARD_TYPES))
        fourth = "land" if self.mode == "land_self_choice" else "planeswalker"
        return (*_KEEP_TYPES, fourth)

    def chooser(self, controller, affected):
        return controller if self.mode == "nonland_controller_choice" else affected

    def can_keep(self, types):
        return self.mode != "nonland_self_choice" or "land" not in types

    def can_sacrifice(self, types):
        return self.opponents_only or self.mode == "land_self_choice" or "land" not in types

    def effect(self):
        return {
            "op": KEEP_PERMANENTS_BY_TYPE_OPERATION, "schema_version": self.schema_version, "mode": self.mode,
            "player": "$controller",
        }

    @classmethod
    def from_effect(cls, value):
        if (not isinstance(value, Mapping) or set(value) != {"op", "schema_version", "mode", "player"}
                or value.get("op") != KEEP_PERMANENTS_BY_TYPE_OPERATION
                or value.get("player") != "$controller" or type(value.get("schema_version")) is not int):
            raise ValueError("Keep-by-type sacrifice needs its complete untouched printed descriptor")
        scope = cls(value["mode"])
        if value["schema_version"] != scope.schema_version:
            raise ValueError("Keep-by-type descriptor version does not match its printed scope")
        return scope


def keep_by_type_capabilities(effect, target_schema):
    if target_schema is not None:
        raise ValueError("Keeping a permanent is a public choice without targets")
    scope = KeepPermanentsByType.from_effect(effect)
    return (KEEP_PERMANENTS_BY_TYPE_CAPABILITY, "choice.affected_player.fixed_sacrifice",
            "zone.change.destination_replacement",
            *((OPPONENT_KEEP_TYPES_CAPABILITY,) if scope.opponents_only else ()),
            *(("trigger.event.normalized_zone_change", "trigger.placement.apnap")
              if scope.mode == "nonland_self_choice" else ()))


def keep_by_type_runtime_dependencies(program):
    marked = tuple(effect for effect in nested_effects((*program.effects, *program.handlers))
                   if effect.get("op") == KEEP_PERMANENTS_BY_TYPE_OPERATION)
    if not marked and not {KEEP_PERMANENTS_BY_TYPE_CAPABILITY, OPPONENT_KEEP_TYPES_CAPABILITY}.intersection(
        program.capability_dependencies,
    ):
        return ()
    if len(marked) != 1 or tuple(program.effects) != marked:
        raise ValueError("Keep-by-type sacrifice requires one original complete result")
    scope = KeepPermanentsByType.from_effect(marked[0])
    if scope.opponents_only:
        from .repeated_apnap_payment import is_plain_loyalty_removal_program

        if not is_plain_loyalty_removal_program(program):
            raise ValueError("Opponent type choices require their original untargeted loyalty ability")
        return keep_by_type_capabilities(marked[0], program.target_schema)
    if (OPPONENT_KEEP_TYPES_CAPABILITY in program.capability_dependencies
            or program.handlers or program.cost_schema is not None):
        raise ValueError("The original printed type choices need their unmodified resolution")
    original = ("permanent.enter.self", "battlefield") if scope.mode == "nonland_self_choice" else ("resolve", "stack")
    if (program.event, program.active_zone) != original or program.event_condition is not None:
        raise ValueError("Keep-by-type sacrifice requires its printed self entry or resolving spell")
    return keep_by_type_capabilities(marked[0], program.target_schema)


def keep_by_type_plan(scope, query, order, *, controller=None):
    if (not isinstance(order, (tuple, list)) or len(order) != len(set(order))
            or any(type(seat) is not str or not seat for seat in order)
            or set(order) != set(query.active_seats)):
        raise ValueError("Keep-by-type sacrifice requires the exact active APNAP order")
    slots = []
    sacrifices = []
    identities = {}
    if scope.opponents_only and controller not in order:
        raise ValueError("Opponent type choices need their original resolving controller")
    for seat in order:
        if scope.opponents_only and seat == controller:
            continue
        rows = sorted(query.objects(zones=("battlefield",), controller=seat), key=lambda row: row.ref)
        current = tuple(row for row in rows if not row.phased_out)
        for row in current:
            if row.ref in identities or not row.logical_object_id or row.controller != seat:
                raise ValueError("Keep-by-type sacrifice lost an original public permanent")
            identities[row.ref] = row.logical_object_id
            if scope.can_sacrifice(row.types):
                sacrifices.append(row.ref)
        for category in scope.types:
            options = [row.ref for row in current if category in row.types and scope.can_keep(row.types)]
            if options:
                slots.append({"affected": seat, "category": category, "options": options})
    return FrozenMap({"slots": slots, "sacrifices": sacrifices, "identities": identities})


def validate_keep_by_type_choices(plan, chosen):
    slots = plan["slots"]
    if (not isinstance(chosen, (list, tuple)) or len(chosen) > len(slots)
            or any(type(ref) is not str or ref not in slot["options"] for ref, slot in zip(chosen, slots))):
        raise ValueError("Keep-by-type sacrifice must preserve its exact choices in slot order")


def keep_by_type_choice_progress(scope, plan, chosen):
    """Read prior legal choices and which slots remain in APNAP order."""
    if not scope.opponents_only:
        validate_keep_by_type_choices(plan, chosen)
        return tuple(zip(plan["slots"], chosen)), plan["slots"][len(chosen):]
    if not isinstance(chosen, (list, tuple)):
        raise ValueError("Opponent type choices require their original ordered selections")
    remaining = list(plan["slots"])
    completed = []
    for pair in chosen:
        if (not remaining or not isinstance(pair, (list, tuple)) or len(pair) != 2
                or any(type(value) is not str for value in pair)):
            raise ValueError("Opponent type choices require a category and an eligible reference")
        category, ref = pair
        affected = remaining[0]["affected"]
        slot = next((slot for slot in remaining if slot["affected"] == affected and slot["category"] == category), None)
        if slot is None or ref not in slot["options"]:
            raise ValueError("Only the next opponent may choose an original permanent for one of their remaining types")
        completed.append((slot, ref))
        remaining.remove(slot)
    return tuple(completed), tuple(remaining)


def unkept_type_choice_refs(scope, plan, chosen):
    completed, remaining = keep_by_type_choice_progress(scope, plan, chosen)
    if remaining:
        raise ValueError("All available type choices must precede the sacrifice")
    kept = {ref for _, ref in completed}
    return tuple(ref for ref in plan["sacrifices"] if ref not in kept)
