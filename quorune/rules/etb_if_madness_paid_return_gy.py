"""Neutral owner for madness-paid self-entry graveyard-card return triggers.

CR 400.3, 400.7, 603.3d, 603.4, 608.2b, 702.35a, 702.35b:
"When this creature enters, if its madness cost was paid, you may return target
creature card from a graveyard to its owner's hand."

Also honors WotC ruling (2021-03-19): a card's madness cost was paid whenever
it was cast using its madness ability (``fixed_cast_lifecycle.kind == "madness"``
from ``cast_origin == "exile"``), even if an effect changed the amount of mana
actually paid for that cost.

Uses strictly existing trusted capabilities (0 new capabilities).
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from typing import Any

from ..cast_lifecycles import (
    FIXED_CAST_LIFECYCLE_CONTEXT_FIELD,
    FixedCastLifecycleError,
    FixedCastLifecycleKind,
    FixedCastLifecycleSpec,
)
from ..continuous_effect_values import ContinuousObjectIdentity
from ..replacement.immutable import FrozenMap, thaw_value
from ..return_to_hand import (
    ReturnToHandError,
    commit_graveyard_card_return_to_owner_hand,
    prepare_graveyard_card_return_to_owner_hand,
    request_for_card,
)
from .graveyard_card_targets import (
    GraveyardReturnScope,
    PublicGraveyardCardTargetKind,
    PublicGraveyardCardTargetSpec,
)


OPERATION = "etb_if_madness_paid_return_gy"
FIELD = "etb_if_madness_paid_return_gy_version"
SPEC_FIELD = "etb_if_madness_paid_return_gy"
VERSION = 1

TEMPLATE = "etb-if-madness-paid-return-gy-v1"
MECHANIC = "etb-if-madness-paid-return-gy"
EVENT = "permanent.enter.self"
ACTIVE_ZONE = "battlefield"

ENTRY_FIELD = "madness_entry_information"
ENTRY_CONDITION_FIELD = "madness_cost_paid_entry"
CHOICE_HANDLER_ID = "choice.etb.if-madness-paid-return-gy.v1"
SCHEMA_VERSION = 1

DEPENDENCIES: tuple[str, ...] = (
    "card.return.own_graveyard_to_owner_hand",
    "card.return.public_graveyard_to_owner_hand",
    "casting.madness.fixed_mana",
    "effect.choice.optional_fixed",
    "target.revalidate_resolution",
    "trigger.condition.source_entry_cast",
    "trigger.event.normalized_zone_change",
    "trigger.placement.apnap",
    "zone.change.destination_replacement",
    "zone.discard.typed_cause",
)

SUPPORTED_CARD_FILTERS: frozenset[str] = frozenset(
    {
        "card",
        "creature",
        "artifact_or_enchantment",
        "creature_or_land",
    }
)
SUPPORTED_OWNER_RELATIONS: frozenset[str] = frozenset({"any", "own", "opponent"})

_FILTER_TO_TARGET_KIND: dict[str, PublicGraveyardCardTargetKind] = {
    "card": PublicGraveyardCardTargetKind.CARD,
    "creature": PublicGraveyardCardTargetKind.CREATURE_CARD,
    "artifact_or_enchantment": PublicGraveyardCardTargetKind.ARTIFACT_OR_ENCHANTMENT_CARD,
    "creature_or_land": PublicGraveyardCardTargetKind.CREATURE_OR_LAND_CARD,
}
_FILTER_TO_TYPES_ANY: dict[str, tuple[str, ...]] = {
    "card": (),
    "creature": ("creature",),
    "artifact_or_enchantment": ("artifact", "enchantment"),
    "creature_or_land": ("creature", "land"),
}

_ALLOWED_FACT_KEYS = frozenset({"kind", "schema_version", "paid", "cost_text"})
_ALLOWED_RECEIPT_KEYS = frozenset(
    {"kind", "schema_version", "source", "fact", "stack_logical_object_id"}
)
_ALLOWED_SOURCE_KEYS = frozenset({"object_id", "logical_object_id"})
_ALLOWED_CONDITION_KEYS = frozenset({"field", "op", "value"})
_ALLOWED_SPEC_KEYS = frozenset({"card_filter", "owner_relation", "optional"})
_ALLOWED_EFFECT_KEYS = frozenset({"op", FIELD, SPEC_FIELD})
_ALLOWED_DECISIONS = frozenset({"return", "decline"})

_CONTINUATION_KEYS = frozenset(
    {
        "op",
        FIELD,
        SPEC_FIELD,
        "_actor",
        "_stack_ref",
        "_stack_label",
        "_source_ref",
        "_source_object_id",
        "_source_logical_object_id",
        "_target_ref",
        "_target_object_id",
        "_target_logical_object_id",
        "_legal_decisions",
    }
)

_RESOLVING_ENTRY: ContextVar[tuple[Any, str, str, MadnessPaidFact] | None] = ContextVar(
    "madness_paid_resolving_entry",
    default=None,
)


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
class MadnessPaidFact:
    """Sealed CR 702.35a payment fact captured from a resolving stack spell."""

    paid: bool
    cost_text: str | None = None
    schema_version: int = SCHEMA_VERSION

    def __post_init__(self) -> None:
        if type(self.schema_version) is not int or self.schema_version != SCHEMA_VERSION:
            raise ValueError("Madness paid fact requires schema_version == 1")
        if type(self.paid) is not bool:
            raise ValueError("Madness paid fact requires an exact bool for 'paid'")
        if self.cost_text is not None and (
            type(self.cost_text) is not str or not self.cost_text.strip()
        ):
            raise ValueError("Madness paid fact cost_text must be None or a nonempty string")
        if not self.paid and self.cost_text is not None:
            raise ValueError("Unpaid madness fact cannot carry a cost_text")

    def to_dict(self) -> dict[str, Any]:
        return {
            "kind": "madness_paid_fact",
            "schema_version": self.schema_version,
            "paid": self.paid,
            "cost_text": self.cost_text,
        }

    @classmethod
    def from_dict(cls, value: Any) -> MadnessPaidFact:
        if not isinstance(value, Mapping):
            raise ValueError("Madness paid fact must be a mapping")
        raw = thaw_value(value)
        if (
            not isinstance(raw, Mapping)
            or set(raw) != _ALLOWED_FACT_KEYS
            or raw.get("kind") != "madness_paid_fact"
        ):
            raise ValueError("Madness paid fact fields are closed")
        return cls(
            paid=raw["paid"],
            cost_text=raw["cost_text"],
            schema_version=raw["schema_version"],
        )


@dataclass(frozen=True, slots=True)
class MadnessEntryReceipt:
    """Sealed CR 400.7/603.4 receipt linking an entering permanent to its stack cast."""

    source: ContinuousObjectIdentity
    fact: MadnessPaidFact
    stack_logical_object_id: str | None = None
    schema_version: int = SCHEMA_VERSION

    def __post_init__(self) -> None:
        if type(self.schema_version) is not int or self.schema_version != SCHEMA_VERSION:
            raise ValueError("Madness entry receipt requires schema_version == 1")
        if not isinstance(self.source, ContinuousObjectIdentity):
            raise ValueError("Madness entry receipt source must be a ContinuousObjectIdentity")
        if not isinstance(self.fact, MadnessPaidFact):
            raise ValueError("Madness entry receipt fact must be a MadnessPaidFact")
        if type(self.source.object_id) is not str or not self.source.object_id:
            raise ValueError("Madness entry receipt source.object_id must be a nonempty string")
        _validate_incarnation_id(
            self.source.logical_object_id,
            expected_object_id=self.source.object_id,
        )
        stack_lid = self.stack_logical_object_id
        if stack_lid is not None:
            _validate_incarnation_id(stack_lid, expected_object_id=self.source.object_id)
            if stack_lid == self.source.logical_object_id:
                raise ValueError(
                    "Madness entry receipt stack incarnation must precede battlefield incarnation"
                )
        if self.fact.paid and stack_lid is None:
            raise ValueError(
                "A madness-paid entry requires the resolving stack incarnation"
            )

    def to_dict(self) -> dict[str, Any]:
        return {
            "kind": "madness_entry_receipt",
            "schema_version": self.schema_version,
            "source": {
                "object_id": self.source.object_id,
                "logical_object_id": self.source.logical_object_id,
            },
            "fact": self.fact.to_dict(),
            "stack_logical_object_id": self.stack_logical_object_id,
        }

    @classmethod
    def from_dict(cls, value: Any) -> MadnessEntryReceipt:
        if not isinstance(value, Mapping):
            raise ValueError("Madness entry receipt must be a mapping")
        raw = thaw_value(value)
        if (
            not isinstance(raw, Mapping)
            or set(raw) != _ALLOWED_RECEIPT_KEYS
            or raw.get("kind") != "madness_entry_receipt"
        ):
            raise ValueError("Madness entry receipt fields are closed")
        raw_source = raw["source"]
        if not isinstance(raw_source, Mapping) or set(raw_source) != _ALLOWED_SOURCE_KEYS:
            raise ValueError("Madness entry receipt source fields are closed")
        return cls(
            source=ContinuousObjectIdentity(
                object_id=raw_source["object_id"],
                logical_object_id=raw_source["logical_object_id"],
            ),
            fact=MadnessPaidFact.from_dict(raw["fact"]),
            stack_logical_object_id=raw["stack_logical_object_id"],
            schema_version=raw["schema_version"],
        )


@dataclass(frozen=True, slots=True)
class EtbIfMadnessPaidReturnGySpec:
    """Closed spec for a madness-paid self-entry graveyard-to-owner-hand return."""

    card_filter: str = "creature"
    owner_relation: str = "any"
    optional: bool = True

    def __post_init__(self) -> None:
        if type(self.card_filter) is not str or self.card_filter not in SUPPORTED_CARD_FILTERS:
            raise ValueError(f"Unsupported graveyard card_filter: {self.card_filter!r}")
        if (
            type(self.owner_relation) is not str
            or self.owner_relation not in SUPPORTED_OWNER_RELATIONS
        ):
            raise ValueError(f"Unsupported graveyard owner_relation: {self.owner_relation!r}")
        if type(self.optional) is not bool:
            raise ValueError("optional must be an exact bool")

    def to_dict(self) -> dict[str, Any]:
        return {
            "card_filter": self.card_filter,
            "owner_relation": self.owner_relation,
            "optional": self.optional,
        }

    @classmethod
    def from_dict(cls, value: Any) -> EtbIfMadnessPaidReturnGySpec:
        if not isinstance(value, Mapping):
            raise ValueError(f"{OPERATION} spec must be a mapping")
        raw = thaw_value(value)
        if not isinstance(raw, Mapping) or set(raw) != _ALLOWED_SPEC_KEYS:
            raise ValueError(f"{OPERATION} spec keys must be {sorted(_ALLOWED_SPEC_KEYS)}")
        return cls(
            card_filter=raw["card_filter"],
            owner_relation=raw["owner_relation"],
            optional=raw["optional"],
        )


def madness_paid_fact_from_stack_item(item: Any) -> MadnessPaidFact:
    """Derive the sealed madness-paid fact strictly from a resolving stack spell.

    A spell's madness cost was paid iff it is a physical ``spell`` cast from
    ``exile`` carrying a valid ``fixed_cast_lifecycle`` descriptor with
    ``kind is FixedCastLifecycleKind.MADNESS``. Cost reductions or increases
    that changed the mana actually spent do not affect this fact (WotC ruling
    2021-03-19).
    """
    if getattr(item, "kind", None) != "spell":
        return MadnessPaidFact(paid=False, cost_text=None)
    ctx = getattr(item, "context", None)
    if not isinstance(ctx, Mapping):
        return MadnessPaidFact(paid=False, cost_text=None)
    raw_lifecycle = ctx.get(FIXED_CAST_LIFECYCLE_CONTEXT_FIELD)
    if raw_lifecycle is None:
        return MadnessPaidFact(paid=False, cost_text=None)
    try:
        spec = FixedCastLifecycleSpec.from_dict(raw_lifecycle)
    except (FixedCastLifecycleError, TypeError, ValueError) as exc:
        raise ValueError(f"Malformed fixed_cast_lifecycle on stack item: {exc}") from exc
    if spec.kind is not FixedCastLifecycleKind.MADNESS:
        return MadnessPaidFact(paid=False, cost_text=None)
    if ctx.get("cast_origin") != "exile":
        raise ValueError("Madness-paid stack spell must originate from exile")
    return MadnessPaidFact(paid=True, cost_text=spec.cost_text)


def madness_entry_condition() -> dict[str, Any]:
    """Return the canonical declarative event condition for madness-paid ETB."""
    return {"field": ENTRY_CONDITION_FIELD, "op": "eq", "value": True}


def validate_madness_entry_condition(condition: Any) -> bool:
    """Validate the closed madness-paid intervening-if event condition."""
    if not isinstance(condition, Mapping):
        raise ValueError("Madness entry condition must be a mapping")
    raw = thaw_value(condition)
    if (
        not isinstance(raw, Mapping)
        or set(raw) != _ALLOWED_CONDITION_KEYS
        or raw.get("field") != ENTRY_CONDITION_FIELD
        or raw.get("op") != "eq"
        or raw.get("value") is not True
    ):
        raise ValueError("Madness entry condition shape is invalid")
    return True


def etb_if_madness_paid_return_gy_effect(
    spec: EtbIfMadnessPaidReturnGySpec | None = None,
    *,
    card_filter: str = "creature",
    owner_relation: str = "any",
    optional: bool = True,
) -> dict[str, Any]:
    """Build the closed effect dict for a madness-paid ETB graveyard return."""
    resolved = (
        spec
        if spec is not None
        else EtbIfMadnessPaidReturnGySpec(
            card_filter=card_filter,
            owner_relation=owner_relation,
            optional=optional,
        )
    )
    if not isinstance(resolved, EtbIfMadnessPaidReturnGySpec):
        raise ValueError("Expected EtbIfMadnessPaidReturnGySpec")
    return {
        "op": OPERATION,
        FIELD: VERSION,
        SPEC_FIELD: resolved.to_dict(),
    }


def etb_if_madness_paid_return_gy_target_schema(
    spec: EtbIfMadnessPaidReturnGySpec,
) -> dict[str, Any]:
    """Build the closed public graveyard target schema reusing existing specs."""
    kind = _FILTER_TO_TARGET_KIND[spec.card_filter]
    return dict(PublicGraveyardCardTargetSpec(kind, spec.owner_relation).to_target_schema())


def parse_etb_if_madness_paid_return_gy_effect(
    effect: Any,
) -> EtbIfMadnessPaidReturnGySpec:
    """Validate and decode one closed effect dict."""
    if not isinstance(effect, Mapping):
        raise ValueError(f"{OPERATION} effect must be a mapping")
    raw = thaw_value(effect)
    if (
        not isinstance(raw, Mapping)
        or set(raw) != _ALLOWED_EFFECT_KEYS
        or raw.get("op") != OPERATION
        or type(raw.get(FIELD)) is not int
        or raw.get(FIELD) != VERSION
    ):
        raise ValueError(f"{OPERATION} effect has an invalid shape or version")
    return EtbIfMadnessPaidReturnGySpec.from_dict(raw[SPEC_FIELD])


def validate_effect_dict(effect: Any) -> EtbIfMadnessPaidReturnGySpec:
    """Validate an effect dict for shared node-shape dispatch."""
    return parse_etb_if_madness_paid_return_gy_effect(effect)


def etb_if_madness_paid_return_gy_node_capabilities(
    effects: Any,
    target_schema: Any = None,
    cost_schema: Any = None,
    *,
    event_condition: Any = None,
) -> tuple[str, ...]:
    """Return reused trusted capabilities when effects and schemas match exactly."""
    if cost_schema is not None:
        return ()
    if not isinstance(effects, (list, tuple)) or len(effects) != 1:
        return ()
    effect = effects[0]
    if not isinstance(effect, Mapping) or effect.get("op") != OPERATION:
        return ()
    try:
        spec = parse_etb_if_madness_paid_return_gy_effect(effect)
        expected_schema = etb_if_madness_paid_return_gy_target_schema(spec)
        if target_schema is None or thaw_value(target_schema) != expected_schema:
            return ()
        if event_condition is not None:
            validate_madness_entry_condition(event_condition)
    except (TypeError, ValueError, KeyError):
        return ()
    return DEPENDENCIES


def etb_if_madness_paid_return_gy_runtime_dependencies(program: Any) -> tuple[str, ...]:
    """Validate a compiled program and return its reused capability dependencies."""
    event_condition = getattr(program, "event_condition", None)
    effects = getattr(program, "effects", ())
    has_op = isinstance(effects, (list, tuple)) and any(
        isinstance(e, Mapping) and e.get("op") == OPERATION for e in effects
    )
    has_cond = (
        isinstance(event_condition, Mapping)
        and event_condition.get("field") == ENTRY_CONDITION_FIELD
    )
    if not has_op and not has_cond:
        return ()
    if (
        getattr(program, "event", None) != EVENT
        or getattr(program, "active_zone", None) != ACTIVE_ZONE
        or getattr(program, "cost_schema", None) is not None
        or getattr(program, "trigger_limit", None) is not None
        or getattr(program, "destination", None) is not None
        or bool(getattr(program, "handlers", ()))
    ):
        raise ValueError(
            f"{OPERATION} requires a battlefield self-entry trigger with no cost/limit/handlers"
        )
    validate_madness_entry_condition(event_condition)
    required = etb_if_madness_paid_return_gy_node_capabilities(
        effects,
        getattr(program, "target_schema", None),
        getattr(program, "cost_schema", None),
        event_condition=event_condition,
    )
    if not required:
        raise ValueError(f"{OPERATION} program effects or target schema are invalid")
    return required


def validated_madness_entry_occurrence(
    occurrence: Any,
) -> FrozenMap | None:
    """Validate the sealed receipt stored on a committed zone-change occurrence."""
    value = getattr(occurrence, ENTRY_FIELD, None)
    if value is None:
        return None
    receipt = MadnessEntryReceipt.from_dict(value)
    expected_source = ContinuousObjectIdentity(
        occurrence.object_id,
        occurrence.current_logical_object_id,
    )
    if occurrence.destination != ACTIVE_ZONE or receipt.source != expected_source:
        raise ValueError("Madness entry receipt differs from actual battlefield entry")
    if receipt.stack_logical_object_id is not None:
        if (
            occurrence.origin != "stack"
            or receipt.stack_logical_object_id != occurrence.previous_logical_object_id
            or occurrence.previous_logical_object_id == occurrence.current_logical_object_id
        ):
            raise ValueError(
                "Madness entry receipt does not match resolving stack-to-battlefield transition"
            )
    return FrozenMap(receipt.to_dict())


def madness_entry_event_context(occurrence: Any) -> dict[str, Any]:
    """Project a validated occurrence receipt into normalized event context fields."""
    validated = validated_madness_entry_occurrence(occurrence)
    if validated is None:
        return {}
    receipt = MadnessEntryReceipt.from_dict(validated)
    return {
        ENTRY_FIELD: receipt.to_dict(),
        ENTRY_CONDITION_FIELD: receipt.fact.paid is True,
    }


def madness_entry_condition_holds(
    condition: Mapping[str, Any],
    context: Mapping[str, Any],
    *,
    source: Any | None = None,
) -> bool:
    """CR 603.4 intervening-if check against the sealed receipt in event context."""
    validate_madness_entry_condition(condition)
    if not isinstance(context, Mapping):
        return False
    raw_receipt = context.get(ENTRY_FIELD)
    if raw_receipt is None:
        return False
    receipt = MadnessEntryReceipt.from_dict(raw_receipt)
    if source is not None:
        source_identity = ContinuousObjectIdentity(
            source.object_id,
            source.logical_object_id,
        )
        if receipt.source != source_identity:
            raise ValueError("Madness entry receipt source incarnation does not match trigger source")
    if receipt.fact.paid:
        if context.get("from") != "stack" or receipt.stack_logical_object_id is None:
            raise ValueError("Madness-paid entry condition requires a genuine stack-origin entry")
    return receipt.fact.paid is True


def _source_needs_madness_entry_receipt(host: Any, card: Any) -> bool:
    from ..card_program_faces import program_matches_face

    programs = getattr(getattr(host, "semantics", None), "programs_for_oracle", None)
    reader = getattr(host, "card_record", None)
    if not callable(programs) or not callable(reader):
        return False
    record = reader(card)
    if record is None:
        return False
    for program in programs(record.oracle_id):
        if (
            not host.semantic_program_is_current_trusted(program)
            or not program_matches_face(record, program, card)
            or getattr(program, "event", None) != EVENT
        ):
            continue
        cond = getattr(program, "event_condition", None)
        if isinstance(cond, Mapping) and cond.get("field") == ENTRY_CONDITION_FIELD:
            etb_if_madness_paid_return_gy_runtime_dependencies(program)
            return True
    return False


@contextmanager
def resolving_madness_paid_entry(host: Any, item: Any):
    """Seal the resolving stack spell's madness-paid fact for its ETB consumer."""
    card = host.state.cards.get(getattr(item, "card_object_id", None) or "")
    if card is None or not _source_needs_madness_entry_receipt(host, card):
        yield
        return
    if card.zone != "stack" or getattr(item, "kind", None) not in {"spell", "spell_copy"}:
        raise ValueError("Madness entry scope requires an actual resolving spell or spell copy")
    fact = madness_paid_fact_from_stack_item(item)
    token = _RESOLVING_ENTRY.set((host, card.object_id, card.logical_object_id, fact))
    try:
        yield
    finally:
        _RESOLVING_ENTRY.reset(token)


def information_for_madness_entry(
    host: Any,
    card: Any,
    departure: Any,
) -> dict[str, Any] | None:
    """Capture the sealed madness-entry receipt when a consuming permanent enters."""
    if card.zone != ACTIVE_ZONE:
        return None
    if not _source_needs_madness_entry_receipt(host, card):
        return None
    current = _RESOLVING_ENTRY.get()
    fact = MadnessPaidFact(paid=False, cost_text=None)
    stack_lid: str | None = None
    if (
        current is not None
        and current[0] is host
        and current[1] == card.object_id
        and departure.origin == "stack"
    ):
        if current[2] != departure.logical_object_id:
            raise ValueError("Madness entry changed the resolving stack incarnation")
        stack_lid, fact = current[2], current[3]
    return MadnessEntryReceipt(
        source=ContinuousObjectIdentity(card.object_id, card.logical_object_id),
        fact=fact,
        stack_logical_object_id=stack_lid,
    ).to_dict()


def _card_matches_filter(host: Any, card: Any, card_filter: str) -> bool:
    if not getattr(card, "is_card_object", True):
        return False
    types_any = _FILTER_TO_TYPES_ANY[card_filter]
    if not types_any:
        return True
    data = host._effective_card_data(card)
    types, _, _ = host._type_parts(str(data.get("type_line") or ""))
    return bool(types.intersection(types_any))


def _owner_matches_relation(owner: str, actor: str, owner_relation: str) -> bool:
    if owner_relation == "any":
        return True
    if owner_relation == "own":
        return owner == actor
    if owner_relation == "opponent":
        return owner != actor
    return False


def _graveyard_scope_for_relation(owner_relation: str) -> GraveyardReturnScope:
    if owner_relation == "own":
        return GraveyardReturnScope.OWN
    return GraveyardReturnScope.PUBLIC


def legal_graveyard_return_candidates(
    host: Any,
    actor: str,
    spec: EtbIfMadnessPaidReturnGySpec,
) -> tuple[Any, ...]:
    """Return physical graveyard cards legal for ``spec`` from ``actor``'s perspective."""
    if actor not in host.state.players:
        raise ValueError(f"Unknown actor seat: {actor!r}")
    results: list[Any] = []
    for seat in host.state.players:
        if not _owner_matches_relation(seat, actor, spec.owner_relation):
            continue
        for oid in host.state.players[seat].zones["graveyard"]:
            card = host.state.cards.get(oid)
            if card is None or card.zone != "graveyard" or card.owner != seat:
                continue
            if _card_matches_filter(host, card, spec.card_filter):
                results.append(card)
    return tuple(results)


def resolve_etb_if_madness_paid_return_gy(
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
    reason: str = OPERATION,
    replacement_selections: Sequence[str | Mapping[str, Any]] = (),
) -> dict[str, Any]:
    """Execute the sealed optional graveyard-to-owner-hand return (CR 608.2b)."""
    from ..errors import GameRuleError

    base_effect = {
        "op": effect.get("op"),
        FIELD: effect.get(FIELD),
        SPEC_FIELD: effect.get(SPEC_FIELD),
    }
    try:
        spec = parse_etb_if_madness_paid_return_gy_effect(base_effect)
    except (TypeError, ValueError, KeyError) as exc:
        raise GameRuleError(str(exc)) from exc

    decision = effect.get("decision")
    if decision not in _ALLOWED_DECISIONS:
        raise GameRuleError(f"Invalid {OPERATION} decision: {decision!r}")
    if decision == "decline":
        if not spec.optional:
            raise GameRuleError("Mandatory graveyard return cannot be declined")
        target_ref = effect.get("target_ref")
        host._log(
            actor,
            "card.return_from_graveyard_declined",
            f"{actor} declined to return {target_ref or 'target'} from graveyard to owner's hand.",
            {"target": target_ref, "reason": reason},
            importance=1,
            changed_players=[actor],
        )
        return {"status": "declined", "returned": False, "target_ref": target_ref}

    target_oid = effect.get("target_object_id")
    target_lid = effect.get("target_logical_object_id")
    target_ref = effect.get("target_ref")
    if not target_oid:
        return {"status": "no_target", "returned": False, "target_ref": target_ref}
    card = host.state.cards.get(str(target_oid))
    if (
        card is None
        or card.zone != "graveyard"
        or (target_lid is not None and card.logical_object_id != target_lid)
        or (target_ref is not None and card.ref != target_ref)
        or not _owner_matches_relation(card.owner, actor, spec.owner_relation)
        or not _card_matches_filter(host, card, spec.card_filter)
    ):
        host._log(
            actor,
            "card.return_from_graveyard_fizzled",
            f"Target {target_ref or target_oid} is no longer a legal graveyard card.",
            {"target": target_ref, "reason": reason},
            importance=1,
            changed_players=[actor],
        )
        return {"status": "fizzled", "returned": False, "target_ref": target_ref}

    scope = _graveyard_scope_for_relation(spec.owner_relation)
    try:
        plan = prepare_graveyard_card_return_to_owner_hand(
            host,
            request_for_card(card),
            actor=actor,
            reason=reason,
            replacement_selections=replacement_selections,
            scope=scope,
        )
        result = commit_graveyard_card_return_to_owner_hand(host, plan, scope=scope)
    except ReturnToHandError as exc:
        raise GameRuleError(str(exc)) from exc
    return {
        "status": "returned",
        "returned": True,
        "object_id": result.object_id,
        "object_ref": result.object_ref,
        "owner": result.owner,
        "destination": result.destination,
    }


def _extract_source_identity(
    effect: Mapping[str, Any],
    context: Any,
) -> tuple[str | None, str | None, str | None]:
    runtime_src = effect.get("_runtime_source") or {}
    source = getattr(context, "source", None)
    source_ref = (
        effect.get("_source_ref")
        or runtime_src.get("card_ref")
        or getattr(context, "source_ref", None)
        or (getattr(source, "ref", None) if source is not None else None)
    )
    source_oid = (
        effect.get("_source_object_id")
        or runtime_src.get("object_id")
        or getattr(context, "source_object_id", None)
        or (getattr(source, "object_id", None) if source is not None else None)
    )
    source_lid = (
        effect.get("_source_logical_object_id")
        or runtime_src.get("logical_object_id")
        or getattr(context, "source_logical_object_id", None)
        or (getattr(source, "logical_object_id", None) if source is not None else None)
    )
    return source_ref, source_oid, source_lid


@dataclass(frozen=True, slots=True)
class EtbIfMadnessPaidReturnGyChoiceHandler:
    """Interactive choice handler for optional madness-paid ETB graveyard return."""

    operation: str = OPERATION
    handler_id: str = CHOICE_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 400.3",
        "CR 400.7",
        "CR 603.3d",
        "CR 603.4",
        "CR 608.2b",
        "CR 702.35a",
        "CR 702.35b",
    )
    capability_dependencies: tuple[str, ...] = DEPENDENCIES
    continuation_fields: tuple[str, ...] = tuple(sorted(_CONTINUATION_KEYS))
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "prompt",
        "target",
        "legal_actions.choice_schema.legal_values",
    )
    mutation_path: tuple[str, ...] = ("DomainEffectIntent", OPERATION)
    replay_fixture: str = "etb-if-madness-paid-return-gy"
    test_modules: tuple[str, ...] = ("tests.test_etb_if_madness_paid_return_gy_e2e",)

    def _resolve_target_card(self, host: Any, effect: Mapping[str, Any], context: Any, spec: EtbIfMadnessPaidReturnGySpec, actor: str) -> Any | None:
        raw_target_ref = effect.get("_target_ref") or effect.get("card")
        if isinstance(raw_target_ref, str) and raw_target_ref and not raw_target_ref.startswith("$"):
            for card in legal_graveyard_return_candidates(host, actor, spec):
                if card.ref == raw_target_ref:
                    return card
            return None
        targets = getattr(context, "targets", None) or ()
        if not targets:
            stack_ref = str(effect.get("_stack_ref") or getattr(context, "stack_ref", "") or "")
            for item in getattr(getattr(host, "state", None), "stack", ()) or ():
                if getattr(item, "ref", None) == stack_ref:
                    targets = getattr(item, "targets", None) or ()
                    break
        if targets:
            first = targets[0]
            ref = first if isinstance(first, str) else getattr(first, "ref", None)
            if isinstance(ref, str) and ref:
                for card in legal_graveyard_return_candidates(host, actor, spec):
                    if card.ref == ref:
                        return card
                return None
        return None

    def prepare_with_host(self, host: Any, effect: Mapping[str, Any], context: Any) -> Any:
        from ..semantic_choices.model import (
            ScalarChoice,
            SemanticChoiceError,
            automatic_preparation,
            requested_preparation,
        )
        from ..semantic_runtime.intents import DomainEffectIntent

        base_effect = {
            "op": effect.get("op"),
            FIELD: effect.get(FIELD),
            SPEC_FIELD: thaw_value(effect.get(SPEC_FIELD)),
        }
        try:
            spec = parse_etb_if_madness_paid_return_gy_effect(base_effect)
        except (TypeError, ValueError, KeyError) as exc:
            raise SemanticChoiceError(str(exc)) from exc

        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        if actor not in host.state.players:
            raise SemanticChoiceError(f"{OPERATION} requires a valid actor seat")
        stack_ref = str(effect.get("_stack_ref") or getattr(context, "stack_ref", "") or "")
        stack_label = str(effect.get("_stack_label") or getattr(context, "stack_label", OPERATION))
        source_ref, source_oid, source_lid = _extract_source_identity(effect, context)

        target_card = self._resolve_target_card(host, effect, context, spec, actor)
        if target_card is None:
            return automatic_preparation(
                reason="no legal graveyard creature target",
                intent=DomainEffectIntent(
                    actor=actor,
                    operation=OPERATION,
                    reason=stack_label,
                    effect=FrozenMap(
                        {
                            **base_effect,
                            "decision": "decline" if spec.optional else "return",
                            "target_ref": effect.get("_target_ref") or effect.get("card"),
                            "target_object_id": None,
                            "target_logical_object_id": None,
                        }
                    ),
                )
            )

        legal_decisions = ("return", "decline") if spec.optional else ("return",)
        if not spec.optional:
            return automatic_preparation(
                intent=DomainEffectIntent(
                    actor=actor,
                    operation=OPERATION,
                    reason=stack_label,
                    effect=FrozenMap(
                        {
                            **base_effect,
                            "decision": "return",
                            "target_ref": target_card.ref,
                            "target_object_id": target_card.object_id,
                            "target_logical_object_id": target_card.logical_object_id,
                        }
                    ),
                )
            )

        prompt = (
            f"Return {target_card.ref} from {target_card.owner}'s graveyard "
            f"to its owner's hand?"
        )
        return requested_preparation(
            prompt=prompt,
            choice=ScalarChoice(field_name="decision", legal_values=legal_decisions),
            public_context=FrozenMap(
                {
                    "stack": stack_ref,
                    "operation": OPERATION,
                    "target": target_card.ref,
                    "target_owner": target_card.owner,
                }
            ),
            continuation_effect=FrozenMap(
                {
                    **base_effect,
                    "_actor": actor,
                    "_stack_ref": stack_ref,
                    "_stack_label": stack_label,
                    "_source_ref": source_ref,
                    "_source_object_id": source_oid,
                    "_source_logical_object_id": source_lid,
                    "_target_ref": target_card.ref,
                    "_target_object_id": target_card.object_id,
                    "_target_logical_object_id": target_card.logical_object_id,
                    "_legal_decisions": list(legal_decisions),
                }
            ),
        )

    def complete_with_host(
        self,
        host: Any,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> Any:
        from ..semantic_choices.model import SemanticChoiceError, intent_completion
        from ..semantic_runtime.intents import DomainEffectIntent

        del query
        effect = continuation.effect
        base_effect = {
            "op": effect.get("op"),
            FIELD: effect.get(FIELD),
            SPEC_FIELD: thaw_value(effect.get(SPEC_FIELD)),
        }
        try:
            spec = parse_etb_if_madness_paid_return_gy_effect(base_effect)
        except (TypeError, ValueError, KeyError) as exc:
            raise SemanticChoiceError(str(exc)) from exc

        legal = tuple(effect.get("_legal_decisions") or ())
        expected_legal = ("return", "decline") if spec.optional else ("return",)
        if legal != expected_legal:
            raise SemanticChoiceError(f"{OPERATION} legal decisions changed")
        decision = response.get("decision")
        if type(decision) is not str or decision not in legal:
            raise SemanticChoiceError(f"Choose one of {legal!r}")

        actor = str(effect.get("_actor") or "")
        target_oid = effect.get("_target_object_id")
        target_lid = effect.get("_target_logical_object_id")
        target_ref = effect.get("_target_ref")
        card = host.state.cards.get(str(target_oid or ""))
        if decision == "return":
            if (
                card is None
                or card.zone != "graveyard"
                or card.logical_object_id != target_lid
                or card.ref != target_ref
                or not _owner_matches_relation(card.owner, actor, spec.owner_relation)
                or not _card_matches_filter(host, card, spec.card_filter)
            ):
                raise SemanticChoiceError(
                    "Target graveyard card incarnation changed before completion"
                )

        return intent_completion(
            intent=DomainEffectIntent(
                actor=actor,
                operation=OPERATION,
                reason=str(effect.get("_stack_label") or OPERATION),
                effect=FrozenMap(
                    {
                        **base_effect,
                        "decision": decision,
                        "target_ref": target_ref,
                        "target_object_id": target_oid,
                        "target_logical_object_id": target_lid,
                    }
                ),
            )
        )

    def prepare(self, effect: Mapping[str, Any], context: Any) -> Any:
        from ..semantic_choices.model import SemanticChoiceError

        host = getattr(getattr(context, "query", None), "host", None)
        if host is None:
            raise SemanticChoiceError(f"{OPERATION} choice requires a live host context")
        return self.prepare_with_host(host, effect, context)

    def complete(self, continuation: Any, response: Mapping[str, Any], query: Any) -> Any:
        from ..semantic_choices.model import SemanticChoiceError

        host = getattr(query, "host", None)
        if host is None:
            raise SemanticChoiceError(f"{OPERATION} choice requires a live host context")
        return self.complete_with_host(host, continuation, response, query)


__all__ = [
    "ACTIVE_ZONE",
    "CHOICE_HANDLER_ID",
    "DEPENDENCIES",
    "ENTRY_CONDITION_FIELD",
    "ENTRY_FIELD",
    "EtbIfMadnessPaidReturnGyChoiceHandler",
    "EtbIfMadnessPaidReturnGySpec",
    "EVENT",
    "FIELD",
    "MECHANIC",
    "MadnessEntryReceipt",
    "MadnessPaidFact",
    "OPERATION",
    "SCHEMA_VERSION",
    "SPEC_FIELD",
    "SUPPORTED_CARD_FILTERS",
    "SUPPORTED_OWNER_RELATIONS",
    "TEMPLATE",
    "VERSION",
    "etb_if_madness_paid_return_gy_effect",
    "etb_if_madness_paid_return_gy_node_capabilities",
    "etb_if_madness_paid_return_gy_runtime_dependencies",
    "etb_if_madness_paid_return_gy_target_schema",
    "information_for_madness_entry",
    "legal_graveyard_return_candidates",
    "madness_entry_condition",
    "madness_entry_condition_holds",
    "madness_entry_event_context",
    "madness_paid_fact_from_stack_item",
    "parse_etb_if_madness_paid_return_gy_effect",
    "resolve_etb_if_madness_paid_return_gy",
    "resolving_madness_paid_entry",
    "validate_effect_dict",
    "validate_madness_entry_condition",
    "validated_madness_entry_occurrence",
]
