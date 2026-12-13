"""Current public-name intervening predicate on an untargeted source-entry draw."""

from collections.abc import Mapping
from dataclasses import dataclass

from ..continuous_conditions import (
    FIXED_PUBLIC_STATE_INTERVENING_CONDITION_FIELD, FIXED_PUBLIC_STATE_INTERVENING_COVERAGE,
)
from ..event_counter_reference import event_object_identity
from ..native_rules import native
from ..object_query import ObjectQuerySpec, query_objects
from ..replacement.immutable import FrozenMap


NAMED_CREATURE_ENTRY_KIND = "controller_has_other_named_creature"
NAMED_CREATURE_ENTRY_TEMPLATE = "source-entry-other-named-creature-draw-v1"
NAMED_CREATURE_ENTRY_CAPABILITIES = (
    "trigger.condition.fixed_public_state",
    "state_query.permanent.public_state_predicate",
)


@dataclass(frozen=True, slots=True)
class NamedCreatureEntryCondition:
    name: str

    def __post_init__(self):
        if type(self.name) is not str or not self.name or self.name != " ".join(self.name.split()):
            raise ValueError("A named-creature condition requires one exact public rules name")

    def to_dict(self):
        return {"schema_version": 1, "kind": NAMED_CREATURE_ENTRY_KIND, "name": self.name}

    @classmethod
    def from_dict(cls, condition):
        if (not is_named_creature_entry_condition(condition)
                or set(condition) != {"schema_version", "kind", "name"}
                or type(condition["schema_version"]) is not int or condition["schema_version"] != 1):
            raise ValueError("Malformed named-creature entry condition")
        return cls(condition["name"])


def is_named_creature_entry_condition(condition):
    return isinstance(condition, Mapping) and condition.get("kind") == NAMED_CREATURE_ENTRY_KIND


def named_creature_entry_condition(event_condition):
    if not isinstance(event_condition, Mapping):
        return None
    if is_named_creature_entry_condition(event_condition.get("condition")):
        if (set(event_condition) != {"field", "op", "value", "condition"}
                or event_condition["field"] != FIXED_PUBLIC_STATE_INTERVENING_CONDITION_FIELD
                or event_condition["op"] != "truthy" or event_condition["value"] is not True):
            raise ValueError("A named-creature entry must use its exact intervening condition")
        return NamedCreatureEntryCondition.from_dict(event_condition["condition"])
    return None


def named_creature_entry_runtime_dependencies(program):
    condition = named_creature_entry_condition(program.event_condition)
    if condition is None:
        if program.provenance.get("template_id") == NAMED_CREATURE_ENTRY_TEMPLATE:
            raise ValueError("The named-creature entry lost its intervening condition")
        return ()
    expected_effect = FrozenMap({"op": "draw", "player": "$controller", "count": 1, "private": True})
    if ((program.event, program.active_zone) != ("permanent.enter.self", "battlefield")
            or program.target_schema is not None or program.cost_schema is not None
            or program.trigger_limit is not None or program.handlers
            or not {"intervening_condition", FIXED_PUBLIC_STATE_INTERVENING_COVERAGE} <= set(program.coverage)
            or tuple(program.effects) != (expected_effect,) or type(program.effects[0]["count"]) is not int
            or program.effects[0]["private"] is not True):
        raise ValueError("The named-creature condition requires a source-entry private draw")
    return (*NAMED_CREATURE_ENTRY_CAPABILITIES, "trigger.event.normalized_zone_change",
            "zone.draw.library_to_hand")


def named_creature_entry_holds(host, spec, context, *, controller, source_object_id):
    entrant = event_object_identity("permanent.enter", context)
    incarnation = entrant["logical_object_id"]
    if not source_object_id or incarnation.rpartition("@")[0] != source_object_id:
        raise ValueError("The named-creature entry lost its entering source incarnation")
    if controller not in host.active_seats:
        return False
    rows = [
        host._public_object_query_result(card)
        for card in host.state.cards.values()
        if card.zone == "battlefield" and card.controller == controller and not card.phased_out
        and card.logical_object_id != incarnation
    ]
    query = ObjectQuerySpec(zones=("battlefield",), types_all=("creature",), controller=controller)
    return native.QualifiedDestruction.contains_literal_name(query_objects(rows, query), spec.name)
