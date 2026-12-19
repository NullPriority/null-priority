from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .counter_placement import CounterPlacementResult
    from .semantic_runtime.intents import PlaceCountersIntent


EVOLVE_EVENT_CONDITION_FIELD = "evolve_entered_creature_is_larger"
EVOLVE_ENTRANT_CONTEXT = "evolve_entrant_observation"
EVOLVE_ENTRANT_LKI_VERSION_FIELD = "evolve_entrant_lki_version"
EVOLVE_ENTRANT_LKI_VERSION = 1


class EvolveError(ValueError):
    """A typed Evolve characteristic snapshot is malformed."""


@dataclass(frozen=True, slots=True)
class EvolveCharacteristics:
    """The current characteristics CR 702.100 compares at one check."""

    is_creature: bool
    power: int
    toughness: int

    def __post_init__(self) -> None:
        if type(self.is_creature) is not bool:
            raise EvolveError("Evolve creature status must be a boolean")
        for field in ("power", "toughness"):
            if type(getattr(self, field)) is not int:
                raise EvolveError(
                    f"Evolve {field} must be an exact integer"
                )



def evolve_entrant_lki_version(value):
    if value is not None and (type(value) is not int or value != EVOLVE_ENTRANT_LKI_VERSION):
        raise EvolveError("Unsupported Evolve entrant observation version")
    return value


def evolve_entrant_lki_fields(value):
    version = evolve_entrant_lki_version(value)
    return {EVOLVE_ENTRANT_LKI_VERSION_FIELD: version} if version is not None else {}


@dataclass(frozen=True, slots=True)
class EvolveEntrantObservation:
    reference: str
    zone_change_counter: int
    last_known: EvolveCharacteristics | None = None

    def __post_init__(self):
        if type(self.reference) is not str or not self.reference:
            raise EvolveError("Evolve event requires an entered card ref")
        if type(self.zone_change_counter) is not int or self.zone_change_counter < 0:
            raise EvolveError("Evolve event requires a nonnegative zone-change counter")
        if self.last_known is not None and not isinstance(self.last_known, EvolveCharacteristics):
            raise EvolveError("Evolve entrant last-known characteristics must be typed")

    def identifies(self, card):
        return (card.ref, card.zone_change_counter) == (self.reference, self.zone_change_counter)

    def to_dict(self):
        stats = self.last_known
        return {
            "schema_version": EVOLVE_ENTRANT_LKI_VERSION,
            "reference": self.reference,
            "zone_change_counter": self.zone_change_counter,
            "last_known": None if stats is None else {
                "is_creature": stats.is_creature, "power": stats.power, "toughness": stats.toughness,
            },
        }

    @classmethod
    def from_dict(cls, raw):
        if (not isinstance(raw, Mapping) or set(raw) != {"schema_version", "reference", "zone_change_counter", "last_known"}
                or evolve_entrant_lki_version(raw["schema_version"]) is None):
            raise EvolveError("Evolve entrant observation must use the closed versioned shape")
        last_known = raw["last_known"]
        if last_known is not None:
            if not isinstance(last_known, Mapping) or set(last_known) != {"is_creature", "power", "toughness"}:
                raise EvolveError("Evolve last-known characteristics must use the closed shape")
            last_known = EvolveCharacteristics(**last_known)
        return cls(raw["reference"], raw["zone_change_counter"], last_known)

    @classmethod
    def from_context(cls, context, *, use_observation):
        event = cls(context.get("card"), context.get("card_zone_change_counter"))
        if not use_observation or EVOLVE_ENTRANT_CONTEXT not in context:
            return event
        retained = cls.from_dict(context[EVOLVE_ENTRANT_CONTEXT])
        if (retained.reference, retained.zone_change_counter) != (event.reference, event.zone_change_counter):
            raise EvolveError("Evolve observation differs from its entering incarnation")
        return retained


def evolve_condition_holds(
    source: EvolveCharacteristics,
    entered: EvolveCharacteristics,
) -> bool:
    """Return the intervening-if result for one Evolve instance."""

    if not isinstance(source, EvolveCharacteristics) or not isinstance(
        entered, EvolveCharacteristics
    ):
        raise EvolveError("Evolve comparisons require typed characteristics")
    if not source.is_creature or not entered.is_creature:
        return False
    return (
        entered.power > source.power
        or entered.toughness > source.toughness
    )


EVOLVED_EVENT = "creature.evolved"


@dataclass(frozen=True, slots=True)
class EvolutionOccurrence:
    """One successful resolution, independent of replacement quantity."""

    trigger: str
    card: str
    card_zone_change_counter: int
    controller: str
    amount: int

    def public_context(self):
        return {
            "event_id": f"evolve:{self.trigger}",
            "trigger": self.trigger,
            "card": self.card,
            "card_zone_change_counter": self.card_zone_change_counter,
            "controller": self.controller,
            "amount": self.amount,
        }


def record_evolution(
    host, intent: PlaceCountersIntent, results: tuple[CounterPlacementResult, ...],
) -> None:
    """CR 702.100b. Consume only this instruction's committed placement rows."""
    if (not intent.effect_generated or intent.counter_name != "+1/+1"
            or type(intent.amount) is not int or intent.amount != 1 or not intent.source_ref
            or intent.object_refs != (intent.source_ref,) or not results):
        return
    # The compiler lowers each instance to exactly one source placement.
    # The same source may also receive unrelated counters while this waits.
    stack = host.state.stack
    if not stack:
        return
    item = stack[-1]
    if (item.kind not in {"triggered_ability", "triggered_ability_copy"}
            or item.controller != intent.actor
            or item.context.get("currently_resolving") is not True
            or item.context.get("intervening_condition") != {
                "field": EVOLVE_EVENT_CONDITION_FIELD, "op": "truthy",
            }):
        return
    program = host.semantics.get(item.semantic_key)
    if (program is None or program.provenance.get("template_id")
            != "evolve-creature-enter-counter-v1"):
        return
    source = host.state.cards.get(item.source_object_id)
    if (source is None or source.zone != "battlefield" or source.phased_out
            or source.ref != intent.source_ref
            or source.logical_object_id != item.context.get("source_logical_object_id")):
        return
    placed = sum(
        row.placed for row in results
        if row.subject_kind == "permanent" and row.subject_id == source.object_id
        and row.counter_name == "+1/+1" and row.placed > 0
    )
    if placed:
        occurrence = EvolutionOccurrence(
            item.ref, source.ref, source.zone_change_counter, source.controller, placed,
        )
        host._dispatch_semantic_event(EVOLVED_EVENT, occurrence.public_context())


__all__ = [
    "EVOLVED_EVENT",
    "EvolutionOccurrence",
    "record_evolution",
    "EVOLVE_EVENT_CONDITION_FIELD",
    "EVOLVE_ENTRANT_CONTEXT",
    "EVOLVE_ENTRANT_LKI_VERSION",
    "EVOLVE_ENTRANT_LKI_VERSION_FIELD",
    "EvolveEntrantObservation",
    "EvolveCharacteristics",
    "EvolveError",
    "evolve_condition_holds",
    "evolve_entrant_lki_fields",
    "evolve_entrant_lki_version",
]
