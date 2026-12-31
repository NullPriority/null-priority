"""Neutral owner for alternative-cost-paid self-entry draw triggers.

CR 121.1, 400.7, 603.4, 702.76a, 702.117a, 702.137a, 702.173a:
"When this creature enters, if its prowl cost was paid, draw a card."

Generalizes cleanly over the closed fixed public alternative-cost keyword
methods (``prowl``, ``spectacle``, ``freerunning``) with fixed positive
controller draws, reusing ``FixedPublicAlternativeCostSpec`` provenance and
``ContinuousObjectIdentity`` incarnation tracking without relying on opaque
option-id strings or card/Oracle identities.
"""

from __future__ import annotations

from collections.abc import Mapping
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from typing import Any

from ..continuous_effect_values import ContinuousObjectIdentity
from ..public_alternative_costs import (
    FIXED_PUBLIC_ALTERNATIVE_COST_CAPABILITY,
    FixedPublicAlternativeConditionKind,
    FixedPublicAlternativeCostKind,
    FixedPublicAlternativeCostSpec,
)
from ..replacement.immutable import FrozenMap, thaw_value


CAPABILITY = "casting.fact.alt_cost_paid_entry"
MECHANIC = "alt-cost-paid-entry-draw"
TEMPLATE = "alt-cost-paid-entry-draw-v1"
EVENT = "permanent.enter.self"
ACTIVE_ZONE = "battlefield"

CONTEXT_FIELD = "alt_cost_paid_fact"
ENTRY_FIELD = "alt_cost_entry_receipt"
ENTRY_CONDITION_FIELD = "alt_cost_paid_entry_method"
SCHEMA_VERSION = 1

SUPPORTED_ALT_COST_METHODS: frozenset[str] = frozenset(
    {"prowl", "spectacle", "freerunning"}
)

_EXPECTED_CONDITION_KIND: dict[str, FixedPublicAlternativeConditionKind] = {
    "prowl": FixedPublicAlternativeConditionKind.PROWL,
    "spectacle": FixedPublicAlternativeConditionKind.OPPONENT_LOST_LIFE,
    "freerunning": FixedPublicAlternativeConditionKind.FREERUNNING,
}

EXISTING_DEPENDENCIES: tuple[str, ...] = (
    FIXED_PUBLIC_ALTERNATIVE_COST_CAPABILITY,
    "trigger.event.normalized_zone_change",
    "trigger.placement.apnap",
    "zone.draw.library_to_hand",
)

DEPENDENCIES: tuple[str, ...] = (
    CAPABILITY,
    *EXISTING_DEPENDENCIES,
)

_ALLOWED_FACT_KEYS = frozenset({"kind", "schema_version", "method", "paid", "cost_text"})
_ALLOWED_RECEIPT_KEYS = frozenset(
    {"kind", "schema_version", "source", "fact", "stack_logical_object_id"}
)
_ALLOWED_SOURCE_KEYS = frozenset({"object_id", "logical_object_id"})
_ALLOWED_CONDITION_KEYS = frozenset({"field", "op", "value"})
_ALLOWED_DRAW_KEYS = frozenset({"op", "player", "count", "private"})

_RESOLVING_ENTRY: ContextVar[tuple[Any, str, str, AltCostPaidFact] | None] = ContextVar(
    "alt_cost_paid_resolving_entry",
    default=None,
)


def _validate_method(method: Any) -> str:
    if type(method) is not str or method not in SUPPORTED_ALT_COST_METHODS:
        raise ValueError(
            f"Unsupported alternative-cost entry method: {method!r}"
        )
    return method


def _validate_incarnation_id(value: Any, *, expected_object_id: str | None = None) -> str:
    if type(value) is not str or not value or "@" not in value:
        raise ValueError("Object incarnation must be a nonempty 'object_id@counter' string")
    prefix, suffix = value.rsplit("@", 1)
    if not prefix or not suffix.isdigit():
        raise ValueError("Object incarnation suffix must be a nonnegative integer")
    if expected_object_id is not None and prefix != expected_object_id:
        raise ValueError("Object incarnation does not match expected object_id")
    return value


@dataclass(frozen=True, slots=True)
class AltCostPaidFact:
    """Sealed typed payment decision captured from an authorized cast option."""

    method: str
    paid: bool
    cost_text: str | None = None
    schema_version: int = SCHEMA_VERSION

    def __post_init__(self) -> None:
        if type(self.schema_version) is not int or self.schema_version != SCHEMA_VERSION:
            raise ValueError("Alternative-cost paid fact requires schema_version == 1")
        _validate_method(self.method)
        if type(self.paid) is not bool:
            raise ValueError("Alternative-cost paid fact requires an exact bool for 'paid'")
        if self.cost_text is not None and (type(self.cost_text) is not str or not self.cost_text.strip()):
            raise ValueError("Alternative-cost paid fact cost_text must be None or a nonempty string")

    def to_dict(self) -> dict[str, Any]:
        return {
            "kind": "alt_cost_paid_fact",
            "schema_version": self.schema_version,
            "method": self.method,
            "paid": self.paid,
            "cost_text": self.cost_text,
        }

    @classmethod
    def from_dict(cls, value: Any) -> AltCostPaidFact:
        if not isinstance(value, Mapping):
            raise ValueError("Alternative-cost paid fact must be a mapping")
        raw = thaw_value(value)
        if (
            not isinstance(raw, Mapping)
            or set(raw) != _ALLOWED_FACT_KEYS
            or raw.get("kind") != "alt_cost_paid_fact"
        ):
            raise ValueError("Alternative-cost paid fact fields are closed")
        return cls(
            method=raw["method"],
            paid=raw["paid"],
            cost_text=raw["cost_text"],
            schema_version=raw["schema_version"],
        )

    def satisfies(self, method: str) -> bool:
        """True iff this sealed fact records payment of ``method``."""
        _validate_method(method)
        return self.method == method and self.paid is True


@dataclass(frozen=True, slots=True)
class AltCostEntryReceipt:
    """Sealed CR 400.7/603.4 receipt linking an entering permanent to its stack cast."""

    source: ContinuousObjectIdentity
    fact: AltCostPaidFact
    stack_logical_object_id: str | None = None
    schema_version: int = SCHEMA_VERSION

    def __post_init__(self) -> None:
        if type(self.schema_version) is not int or self.schema_version != SCHEMA_VERSION:
            raise ValueError("Alternative-cost entry receipt requires schema_version == 1")
        if not isinstance(self.source, ContinuousObjectIdentity):
            raise ValueError("Entry receipt source must be a ContinuousObjectIdentity")
        if not isinstance(self.fact, AltCostPaidFact):
            raise ValueError("Entry receipt fact must be an AltCostPaidFact")
        if type(self.source.object_id) is not str or not self.source.object_id:
            raise ValueError("Entry receipt source.object_id must be a nonempty string")
        _validate_incarnation_id(
            self.source.logical_object_id,
            expected_object_id=self.source.object_id,
        )
        stack_lid = self.stack_logical_object_id
        if stack_lid is not None:
            _validate_incarnation_id(stack_lid, expected_object_id=self.source.object_id)
            if stack_lid == self.source.logical_object_id:
                raise ValueError(
                    "Entry receipt stack incarnation must precede the battlefield incarnation"
                )
        if self.fact.paid and stack_lid is None:
            raise ValueError(
                "A paid alternative-cost entry requires the resolving stack incarnation"
            )

    def to_dict(self) -> dict[str, Any]:
        return {
            "kind": "alt_cost_entry_receipt",
            "schema_version": self.schema_version,
            "source": {
                "object_id": self.source.object_id,
                "logical_object_id": self.source.logical_object_id,
            },
            "fact": self.fact.to_dict(),
            "stack_logical_object_id": self.stack_logical_object_id,
        }

    @classmethod
    def from_dict(cls, value: Any) -> AltCostEntryReceipt:
        if not isinstance(value, Mapping):
            raise ValueError("Alternative-cost entry receipt must be a mapping")
        raw = thaw_value(value)
        if (
            not isinstance(raw, Mapping)
            or set(raw) != _ALLOWED_RECEIPT_KEYS
            or raw.get("kind") != "alt_cost_entry_receipt"
        ):
            raise ValueError("Alternative-cost entry receipt fields are closed")
        raw_source = raw["source"]
        if not isinstance(raw_source, Mapping) or set(raw_source) != _ALLOWED_SOURCE_KEYS:
            raise ValueError("Alternative-cost entry receipt source fields are closed")
        return cls(
            source=ContinuousObjectIdentity(
                object_id=raw_source["object_id"],
                logical_object_id=raw_source["logical_object_id"],
            ),
            fact=AltCostPaidFact.from_dict(raw["fact"]),
            stack_logical_object_id=raw["stack_logical_object_id"],
            schema_version=raw["schema_version"],
        )


def alt_cost_paid_fact_from_option(
    method: str,
    selected_option: Mapping[str, Any],
    *,
    expected_cost_text: str | None = None,
) -> AltCostPaidFact:
    """Derive the paid fact strictly from the server-authorized option descriptor.

    Never reads opaque option-id strings or legacy kicker booleans.
    """
    _validate_method(method)
    if not isinstance(selected_option, Mapping):
        raise ValueError("Authorized selected_option must be a mapping")
    raw = selected_option.get("fixed_public_alternative_cost")
    if raw is None:
        return AltCostPaidFact(method=method, paid=False, cost_text=None)
    spec = FixedPublicAlternativeCostSpec.from_dict(raw)
    expected_kind = FixedPublicAlternativeCostKind(method)
    expected_condition = _EXPECTED_CONDITION_KIND[method]
    paid = spec.kind is expected_kind and spec.condition.kind is expected_condition
    if paid and expected_cost_text is not None and spec.cost_text != expected_cost_text:
        paid = False
    return AltCostPaidFact(
        method=method,
        paid=paid,
        cost_text=spec.cost_text if paid else None,
    )


def alt_cost_entry_condition(method: str) -> dict[str, str]:
    """Return the canonical declarative event condition for ``method``."""
    _validate_method(method)
    return {"field": ENTRY_CONDITION_FIELD, "op": "eq", "value": method}


def validate_alt_cost_entry_condition(condition: Any) -> str:
    """Validate and return the alternative-cost method from an event condition."""
    if not isinstance(condition, Mapping):
        raise ValueError("Alternative-cost entry condition must be a mapping")
    raw = thaw_value(condition)
    if (
        not isinstance(raw, Mapping)
        or set(raw) != _ALLOWED_CONDITION_KEYS
        or raw.get("field") != ENTRY_CONDITION_FIELD
        or raw.get("op") != "eq"
    ):
        raise ValueError("Alternative-cost entry condition shape is invalid")
    return _validate_method(raw["value"])


def alt_cost_paid_draw_effect(count: int = 1) -> dict[str, Any]:
    """Return the closed controller draw effect for an alt-cost-paid ETB trigger."""
    if type(count) is not int or not 1 <= count <= 99:
        raise ValueError("Draw count must be an exact integer in [1, 99]")
    return {
        "op": "draw",
        "player": "$controller",
        "count": count,
        "private": True,
    }


def parse_alt_cost_paid_draw_effect(effect: Any) -> int:
    """Validate a closed controller fixed draw effect and return its exact count."""
    if not isinstance(effect, Mapping):
        raise ValueError("Draw effect must be a mapping")
    raw = thaw_value(effect)
    if (
        not isinstance(raw, Mapping)
        or set(raw) != _ALLOWED_DRAW_KEYS
        or raw.get("op") != "draw"
        or raw.get("player") != "$controller"
        or raw.get("private") is not True
        or type(raw.get("count")) is not int
        or not 1 <= raw["count"] <= 99
    ):
        raise ValueError("Draw effect does not match the closed private controller draw shape")
    return raw["count"]


def alt_cost_paid_etb_program_dependencies(
    program: Any,
    *,
    require_admission: bool = True,
) -> tuple[str, ...]:
    """Validate an alt-cost-paid ETB draw program and return its required capabilities."""
    event_condition = getattr(program, "event_condition", None)
    if not isinstance(event_condition, Mapping) or event_condition.get("field") != ENTRY_CONDITION_FIELD:
        return ()
    validate_alt_cost_entry_condition(event_condition)
    if require_admission:
        from ..card_programs.admission import program_has_declared_complete_source_admission

        if not program_has_declared_complete_source_admission(program):
            raise ValueError(
                "Alternative-cost-paid entry requires declared complete source admission"
            )
    if (
        getattr(program, "event", None) != EVENT
        or getattr(program, "active_zone", None) != ACTIVE_ZONE
        or getattr(program, "target_schema", None) is not None
        or getattr(program, "cost_schema", None) is not None
        or getattr(program, "trigger_limit", None) is not None
        or getattr(program, "destination", None) is not None
        or bool(getattr(program, "handlers", ()))
    ):
        raise ValueError(
            "Alternative-cost-paid entry draw requires an untargeted battlefield self-entry trigger"
        )
    effects = getattr(program, "effects", ())
    if not isinstance(effects, (list, tuple)) or len(effects) != 1:
        raise ValueError("Alternative-cost-paid entry draw requires exactly one draw effect")
    parse_alt_cost_paid_draw_effect(effects[0])
    return DEPENDENCIES


def validated_alt_cost_entry_occurrence(
    occurrence: Any,
    *,
    expected_method: str | None = None,
) -> FrozenMap | None:
    """Validate the sealed receipt stored on a committed zone-change occurrence."""
    value = getattr(occurrence, ENTRY_FIELD, None)
    if value is None:
        return None
    receipt = AltCostEntryReceipt.from_dict(value)
    if expected_method is not None:
        _validate_method(expected_method)
        if receipt.fact.method != expected_method:
            raise ValueError("Entry receipt method does not match expected method")
    expected_source = ContinuousObjectIdentity(
        occurrence.object_id,
        occurrence.current_logical_object_id,
    )
    if occurrence.destination != ACTIVE_ZONE or receipt.source != expected_source:
        raise ValueError("Entry receipt differs from the actual committed battlefield entry")
    if receipt.stack_logical_object_id is not None:
        if (
            occurrence.origin != "stack"
            or receipt.stack_logical_object_id != occurrence.previous_logical_object_id
            or occurrence.previous_logical_object_id == occurrence.current_logical_object_id
        ):
            raise ValueError(
                "Paid entry receipt does not match the actual resolving stack-to-battlefield transition"
            )
    return FrozenMap(receipt.to_dict())


def alt_cost_entry_event_context(occurrence: Any) -> dict[str, Any]:
    """Project a validated occurrence receipt into normalized event context fields."""
    validated = validated_alt_cost_entry_occurrence(occurrence)
    if validated is None:
        return {}
    receipt = AltCostEntryReceipt.from_dict(validated)
    return {
        ENTRY_FIELD: receipt.to_dict(),
        ENTRY_CONDITION_FIELD: receipt.fact.method if receipt.fact.paid else None,
    }


def alt_cost_entry_condition_holds(
    condition: Mapping[str, Any],
    context: Mapping[str, Any],
    *,
    source: Any | None = None,
) -> bool:
    """CR 603.4 intervening-if check against the sealed entry receipt in event context."""
    expected_method = validate_alt_cost_entry_condition(condition)
    if not isinstance(context, Mapping):
        return False
    raw_receipt = context.get(ENTRY_FIELD)
    if raw_receipt is None:
        return False
    receipt = AltCostEntryReceipt.from_dict(raw_receipt)
    if source is not None:
        source_identity = ContinuousObjectIdentity(
            source.object_id,
            source.logical_object_id,
        )
        if receipt.source != source_identity:
            raise ValueError("Entry receipt source incarnation does not match trigger source")
    if receipt.fact.paid:
        if context.get("from") != "stack" or receipt.stack_logical_object_id is None:
            raise ValueError("Paid entry condition requires a genuine stack-origin entry")
    return receipt.fact.satisfies(expected_method)


def _source_methods(host: Any, card: Any) -> tuple[str, ...]:
    from ..card_program_faces import program_matches_face

    programs = getattr(getattr(host, "semantics", None), "programs_for_oracle", None)
    reader = getattr(host, "card_record", None)
    if not callable(programs) or not callable(reader):
        return ()
    record = reader(card)
    if record is None:
        return ()
    methods: set[str] = set()
    for program in programs(record.oracle_id):
        if (
            CAPABILITY not in getattr(program, "capability_dependencies", ())
            or not host.semantic_program_is_current_trusted(program)
            or not program_matches_face(record, program, card)
            or getattr(program, "event", None) != EVENT
        ):
            continue
        if alt_cost_paid_etb_program_dependencies(program):
            methods.add(validate_alt_cost_entry_condition(program.event_condition))
    if len(methods) > 1:
        raise ValueError("Conflicting alternative-cost entry requirements on one source face")
    return tuple(sorted(methods))


def alt_cost_paid_cast_context(
    host: Any,
    card: Any,
    selected_option: Mapping[str, Any],
) -> dict[str, Any]:
    """Build stack-item context dict for a spell with an alt-cost-paid ETB consumer."""
    methods = _source_methods(host, card)
    if not methods:
        return {}
    fact = alt_cost_paid_fact_from_option(methods[0], selected_option)
    return {CONTEXT_FIELD: fact.to_dict()}


@contextmanager
def resolving_alt_cost_entry(host: Any, item: Any):
    """Seal the resolving stack spell's alternative-cost paid fact during resolution."""
    card = host.state.cards.get(getattr(item, "card_object_id", None) or "")
    if card is None or not _source_methods(host, card):
        yield
        return
    if card.zone != "stack" or getattr(item, "kind", None) not in {"spell", "spell_copy"}:
        raise ValueError("Alternative-cost entry scope requires an actual resolving spell or spell copy")
    raw_fact = (getattr(item, "context", None) or {}).get(CONTEXT_FIELD)
    if raw_fact is None:
        methods = _source_methods(host, card)
        fact = AltCostPaidFact(method=methods[0], paid=False)
    else:
        fact = AltCostPaidFact.from_dict(raw_fact)
    token = _RESOLVING_ENTRY.set((host, card.object_id, card.logical_object_id, fact))
    try:
        yield
    finally:
        _RESOLVING_ENTRY.reset(token)


def information_for_alt_cost_entry(
    host: Any,
    card: Any,
    departure: Any,
) -> dict[str, Any] | None:
    """Capture the sealed entry receipt when a permanent with this consumer enters."""
    if card.zone != ACTIVE_ZONE:
        return None
    methods = _source_methods(host, card)
    if not methods:
        return None
    current = _RESOLVING_ENTRY.get()
    fact = AltCostPaidFact(method=methods[0], paid=False)
    stack_lid: str | None = None
    if (
        current is not None
        and current[0] is host
        and current[1] == card.object_id
        and departure.origin == "stack"
    ):
        if current[2] != departure.logical_object_id:
            raise ValueError("Alternative-cost entry changed the resolving stack incarnation")
        stack_lid, fact = current[2], current[3]
        if fact.method != methods[0]:
            raise ValueError("Alternative-cost entry fact method disagrees with source consumer")
    return AltCostEntryReceipt(
        source=ContinuousObjectIdentity(card.object_id, card.logical_object_id),
        fact=fact,
        stack_logical_object_id=stack_lid,
    ).to_dict()


__all__ = [
    "ACTIVE_ZONE",
    "AltCostEntryReceipt",
    "AltCostPaidFact",
    "CAPABILITY",
    "CONTEXT_FIELD",
    "DEPENDENCIES",
    "ENTRY_CONDITION_FIELD",
    "ENTRY_FIELD",
    "EVENT",
    "EXISTING_DEPENDENCIES",
    "MECHANIC",
    "SCHEMA_VERSION",
    "SUPPORTED_ALT_COST_METHODS",
    "TEMPLATE",
    "alt_cost_entry_condition",
    "alt_cost_entry_condition_holds",
    "alt_cost_entry_event_context",
    "alt_cost_paid_cast_context",
    "alt_cost_paid_draw_effect",
    "alt_cost_paid_etb_program_dependencies",
    "alt_cost_paid_fact_from_option",
    "information_for_alt_cost_entry",
    "parse_alt_cost_paid_draw_effect",
    "resolving_alt_cost_entry",
    "validate_alt_cost_entry_condition",
    "validated_alt_cost_entry_occurrence",
]
