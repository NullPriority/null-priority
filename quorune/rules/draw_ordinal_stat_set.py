"""One resolution-locked source and subtype set at a committed draw ordinal."""

from collections.abc import Mapping
from dataclasses import dataclass

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..continuous_effect_state import ResolutionEffectSource, matching_battlefield_objects
from ..creature_subtypes import canonical_creature_subtype
from ..object_predicate import ObjectQuerySpec
from ..replacement.immutable import FrozenMap
from .effect_shape_walkers import contains_nested_key


EVENT = "card.drawn"
CAPABILITY = "continuous.resolution.draw_ordinal_source_subtype_stats"
TEMPLATE = "committed-draw-ordinal-source-subtype-stats-v1"
FIELD = "draw_ordinal_source_subtype_stats"
OPERATION = "modify_all_matching_permanents_until_end_of_turn"
REQUIREMENTS = (
    CAPABILITY, "trigger.event.normalized_card_draw", "trigger.effect.fixed_event",
    "trigger.placement.apnap", "continuous.resolution.fixed_characteristics_until_end_of_turn",
)
_DRAW_FACTS = {"player", "draw_ordinal", "in_own_draw_step", "draw_step_ordinal"}


@dataclass(frozen=True, slots=True)
class DrawOrdinalStatSet:
    ordinal: int
    subtype: str

    def __post_init__(self):
        if type(self.ordinal) is not int or not 1 <= self.ordinal <= 10:
            raise ValueError("Draw-ordinal stat sets require a supported fixed positive ordinal")
        if canonical_creature_subtype(self.subtype) != self.subtype or self.subtype is None:
            raise ValueError("Draw-ordinal stat sets require a canonical creature subtype")

    def condition(self):
        return {"all": [
            {"field": "player", "op": "eq", "value": "$source.controller"},
            {"field": "draw_ordinal", "op": "eq", "value": self.ordinal},
        ]}

    def effect(self):
        return {"op": OPERATION, FIELD: {
            "schema_version": 1, "ordinal": self.ordinal, "subtype": self.subtype,
        }}

    @classmethod
    def from_effect(cls, effect):
        if not isinstance(effect, Mapping) or set(effect) != {"op", FIELD} or effect["op"] != OPERATION:
            raise ValueError("Draw-ordinal stat sets require a closed modifier")
        value = effect[FIELD]
        if (not isinstance(value, Mapping) or set(value) != {"schema_version", "ordinal", "subtype"}
                or type(value["schema_version"]) is not int or value["schema_version"] != 1):
            raise ValueError("Draw-ordinal stat sets require their closed schema")
        return cls(value["ordinal"], value["subtype"])


def _program_spec(program):
    if ((program.event, program.active_zone) != (EVENT, "battlefield")
            or not program.ability_id.startswith("trigger:") or program.handlers
            or program.target_schema is not None or program.cost_schema is not None
            or program.trigger_limit is not None or len(program.effects) != 1
            or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage
            or {"intervening_condition", "one_or_more_event_batch"}.intersection(program.coverage)):
        raise ValueError("Draw-ordinal stat sets require their original untargeted draw trigger")
    spec = DrawOrdinalStatSet.from_effect(program.effects[0])
    if (FrozenMap(program.event_condition or {}) != FrozenMap(spec.condition())
            or type(program.event_condition["all"][1]["value"]) is not int):
        raise ValueError("Draw-ordinal stat sets must match their subscribed ordinal and source controller")
    return spec


def draw_ordinal_stat_runtime_dependencies(program):
    if (CAPABILITY not in program.capability_dependencies
            and not contains_nested_key((program.effects, program.handlers), FIELD)):
        return ()
    _program_spec(program)
    return REQUIREMENTS


def _draw_fact(context):
    from ..player_result_events import CardDrawEvent

    if not _DRAW_FACTS <= set(context):
        raise ValueError("Draw-ordinal stat sets require all committed public draw facts")
    return CardDrawEvent(**{key: context[key] for key in _DRAW_FACTS})


def capture_draw_ordinal_stat_source(source, program, event, occurrence):
    if CAPABILITY not in program.capability_dependencies:
        return {}
    spec = _program_spec(program)
    draw = _draw_fact(occurrence)
    if (event != EVENT or set(occurrence) != _DRAW_FACTS or source.zone != "battlefield"
            or draw.player != source.controller or draw.draw_ordinal != spec.ordinal):
        raise ValueError("Draw-ordinal stat sets lost their original public draw and source")
    return {"source_logical_object_id": source.logical_object_id}


def resolve_draw_ordinal_stat_set(host, effect, *, actor):
    """Take one snapshot of the controller's hand size and eligible public recipients."""
    source = ResolutionEffectSource.from_effect(effect)
    item = next((row for row in host.state.stack if row.ref == source.stack_ref), None)
    if (item is None or item.kind not in {"triggered_ability", "triggered_ability_copy"}
            or item.controller != actor or actor not in host.active_seats or item.targets or item.modes
            or item.context.get("currently_resolving") is not True or item.context.get("event") != EVENT):
        raise ValueError("Draw-ordinal stat sets require their current resolving trigger")
    program = host.semantics.get(item.semantic_key) if item.semantic_key is not None else None
    if (program is None or not set(REQUIREMENTS) <= set(program.capability_dependencies)
            or not host.semantic_program_is_current_trusted(program)):
        raise ValueError("Draw-ordinal stat sets require their original trusted program")
    spec = _program_spec(program)
    material = {key: value for key, value in effect.items() if key not in {"reason", "_runtime_source"}}
    if DrawOrdinalStatSet.from_effect(material) != spec:
        raise ValueError("Draw-ordinal stat sets cannot substitute a resolving instruction")
    draw = _draw_fact(item.context)
    copied_from = item.context.get("copied_from_stack")
    if (draw.draw_ordinal != spec.ordinal or draw.player not in host.state.players
            or draw.player != actor and (item.kind != "triggered_ability_copy"
                or type(copied_from) is not str or not copied_from)):
        raise ValueError("Draw-ordinal stat sets cannot substitute a different draw occurrence")
    logical_id = item.context.get("source_logical_object_id")
    object_id, _, incarnation = logical_id.rpartition("@") if type(logical_id) is str else ("", "", "")
    if not object_id or object_id != item.source_object_id or not incarnation.isascii() or not incarnation.isdecimal():
        raise ValueError("Draw-ordinal stat sets require the original source incarnation")

    cohort = matching_battlefield_objects(host, ObjectQuerySpec(
        zones=("battlefield",), controller=actor, subtypes_all=(spec.subtype,),
    ))
    recipients = {card.logical_object_id: card for card in cohort}
    original = host.state.cards.get(object_id)
    if (original is not None and original.logical_object_id == logical_id
            and original.zone == "battlefield" and not original.phased_out):
        recipients.setdefault(logical_id, original)
    affected = tuple(sorted(recipients.values(), key=lambda card: card.ref))
    return affected, len(host.state.players[actor].zones["hand"])
