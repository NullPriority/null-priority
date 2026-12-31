"""Neutral owner for variable-mana Kicker cast facts, entries, and results.

CR 107.3a, 107.3m, 122.1a, 122.6, 400.7, 601.2f, 603.4, 614.1c, 702.33a,
702.33b, 702.33d, 707.10:
Handles optional additional ``Kicker {X}...`` costs (where ``X = 0`` is legal
when electing to kick), optional colored-unique X spending restrictions
("Spend only colored mana on X. No more than one mana of each color may be
spent this way."), and the three closed kicker-linked result shapes:

1. Kicked self-entry counter trigger:
   ``When <self> enters, if it was kicked, put X <counter> counters on it.``
2. Kicked self-entry creature-token trigger:
   ``When <self> enters, if it was kicked, create X <p>/<t> <color> <subtype> creature tokens.``
3. Kicked self-entry counter replacement:
   ``If this creature was kicked, it enters with X <counter> counters on it.``

Reuses ``VariableManaKickerSpec`` and validators from
``quorune.rules.kicker_variants`` and strictly existing trusted capabilities
(0 new capabilities).
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
import re
from typing import Any

from ..card_programs.admission import REQUIRES_COMPLETE_CARD_PROGRAM_FIELD
from ..continuous_effect_values import ContinuousObjectIdentity
from ..counter_placement import CounterPlacementError, CounterPlacementRequest, place_counters
from ..errors import GameRuleError
from ..replacement.immutable import FrozenMap, thaw_value
from ..replacement.model import ReplacementClass, ReplacementEffect
from ..replacement.operations import CreateAffectedObjectCounter
from ..semantic_runtime.component_registry import exact_fields
from ..semantic_runtime.context import SemanticNodeError, shared_validate_descriptor_fields
from .kicker_variants import (
    COLORED_UNIQUE_X_TEMPLATE_ID,
    VARIABLE_KICKER_HANDLER_ID,
    VARIABLE_KICKER_TEMPLATE_ID,
    VariableManaKickerSpec,
    compile_variable_mana_kicker,
    is_colored_unique_x_restriction_line,
    validate_variable_kicker_cast_fact,
)


VERSION = 1
SCHEMA_VERSION = 1
FIELD = "variable_kicker_effects_version"
SPEC_FIELD = "variable_kicker_effect"

ACTIVE_ZONE = "battlefield"
COST_ACTIVE_ZONE = "all"
COST_EVENT = "cast.cost"
ENTRY_EVENT = "permanent.enter.self"
REPLACEMENT_EVENT = "zone.change"

COST_HANDLER_ID = VARIABLE_KICKER_HANDLER_ID
COST_TEMPLATE_ID = VARIABLE_KICKER_TEMPLATE_ID
RESTRICTION_TEMPLATE_ID = COLORED_UNIQUE_X_TEMPLATE_ID

OP_ETB_COUNTERS = "variable_kicker_etb_counters"
OP_ETB_TOKENS = "variable_kicker_etb_tokens"
OP_ENTRY_COUNTERS = "variable_kicker_entry_counters"

TEMPLATE_ETB_COUNTERS = "variable-kicker-etb-counters-v1"
TEMPLATE_ETB_TOKENS = "variable-kicker-etb-tokens-v1"
TEMPLATE_ENTRY_COUNTERS = "variable-kicker-entry-counters-v1"

MECHANIC_ETB_COUNTERS = "variable-kicker-etb-counters"
MECHANIC_ETB_TOKENS = "variable-kicker-etb-tokens"
MECHANIC_ENTRY_COUNTERS = "variable-kicker-entry-counters"

VARIABLE_KICKER_OPTION_ID = "kicked"
VARIABLE_KICKER_OPTION_FLAG = "variable_mana_kicker"
VARIABLE_KICKER_FACT_FIELD = "variable_kicker_cast_fact"
VARIABLE_KICKER_ENTRY_FIELD = "variable_kicker_entry_information"
VARIABLE_KICKER_CONDITION_FIELD = "variable_kicker_paid_entry"
COLORED_UNIQUE_X_SPENT_FIELD = "colored_unique_mana_spent_on_x"

# Strictly reused trusted capability IDs (0 new capabilities).
COST_DEPENDENCIES: tuple[str, ...] = (
    "casting.kicker.fixed_mana",
    "casting.kicker.positive_generic_x",
)
ETB_COUNTER_DEPENDENCIES: tuple[str, ...] = (
    "casting.kicker.fixed_mana",
    "casting.kicker.positive_generic_x",
    "counter.placement.quantity_replacement",
    "counter.producer.dynamic_self_entry",
    "quantity_expression.source_entry_x",
    "trigger.condition.source_entry_cast",
    "trigger.entry.fixed_kicked_result",
    "trigger.event.normalized_zone_change",
    "trigger.placement.apnap",
    "zone.change.destination_replacement",
)
ETB_TOKEN_DEPENDENCIES: tuple[str, ...] = (
    "casting.kicker.fixed_mana",
    "casting.kicker.positive_generic_x",
    "quantity_expression.source_entry_x",
    "token.creation.fixed_definition",
    "token.creation.quantity_replacement",
    "trigger.condition.source_entry_cast",
    "trigger.entry.fixed_kicked_result",
    "trigger.event.normalized_zone_change",
    "trigger.placement.apnap",
    "zone.change.destination_replacement",
)
ENTRY_COUNTER_DEPENDENCIES: tuple[str, ...] = (
    "casting.kicker.fixed_mana",
    "casting.kicker.positive_generic_x",
    "counter.placement.quantity_replacement",
    "counter.producer.dynamic_self_entry",
    "replacement.kicker.fixed_entry",
    "zone.change.destination_replacement",
)

ALL_OPERATIONS: frozenset[str] = frozenset(
    {
        OP_ETB_COUNTERS,
        OP_ETB_TOKENS,
        OP_ENTRY_COUNTERS,
    }
)
ALL_MECHANICS: frozenset[str] = frozenset(
    {
        MECHANIC_ETB_COUNTERS,
        MECHANIC_ETB_TOKENS,
        MECHANIC_ENTRY_COUNTERS,
    }
)

_COLORS = ("W", "U", "B", "R", "G")
_COUNTER_NAME_RE = re.compile(r"^(?:\+1/\+1|-1/-1|[a-z][a-z0-9 -]{0,31})$")
_SUBTYPE_RE = re.compile(r"^[A-Z][A-Za-z'-]*$")
_ABILITY_ID_RE = re.compile(r"^ab[1-9][0-9]*$")
_FINGERPRINT_RE = re.compile(r"^[0-9a-f]{64}$")

_ALLOWED_EFFECT_KEYS = frozenset({"op", FIELD, SPEC_FIELD})
_ALLOWED_CONDITION_KEYS = frozenset({"field", "op", "value"})
_ALLOWED_SOURCE_KEYS = frozenset({"object_id", "logical_object_id"})
_ALLOWED_RECEIPT_KEYS = frozenset(
    {
        "kind",
        "schema_version",
        "source",
        "kicked",
        "chosen_x",
        "kicker_fingerprint",
        "ability_id",
        "mana_spent_on_x",
        "stack_logical_object_id",
    }
)
_OPTIONAL_RUNTIME_FIELDS = frozenset(
    {
        "_runtime_source",
        "_replacement_selections",
        "reason",
        VARIABLE_KICKER_ENTRY_FIELD,
        "source_object_id",
        "source_logical_object_id",
    }
)

_RESOLVING_VARIABLE_KICKER: ContextVar[tuple[Any, str, str, dict[str, Any] | None] | None] = (
    ContextVar("variable_kicker_resolving_entry", default=None)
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


def _validate_counter_name(value: Any) -> str:
    if type(value) is not str or not _COUNTER_NAME_RE.fullmatch(value):
        raise ValueError(f"Unsupported counter name: {value!r}")
    return value


def _validate_mana_spent_on_x(
    mana_spent_on_x: Any,
    *,
    chosen_x: int,
) -> dict[str, int] | None:
    if mana_spent_on_x is None:
        return None
    if not isinstance(mana_spent_on_x, Mapping):
        raise ValueError("mana_spent_on_x must be a mapping or None")
    normalized: dict[str, int] = {}
    for key, amount in mana_spent_on_x.items():
        if key not in _COLORS or type(amount) is not int or amount not in (0, 1):
            raise ValueError("mana_spent_on_x must map W/U/B/R/G to 0 or 1")
        if amount == 1:
            normalized[key] = 1
    if sum(normalized.values()) != chosen_x:
        raise ValueError("mana_spent_on_x total must equal chosen_x")
    return {color: normalized[color] for color in _COLORS if color in normalized}


@dataclass(frozen=True, slots=True)
class VariableKickerCounterSpec:
    """Closed spec describing the counter kind placed using variable kicker X."""

    counter_name: str

    def __post_init__(self) -> None:
        _validate_counter_name(self.counter_name)

    def to_dict(self) -> dict[str, Any]:
        return {
            "kind": "counter",
            "counter_name": self.counter_name,
        }

    @classmethod
    def from_dict(cls, value: Any) -> VariableKickerCounterSpec:
        raw = thaw_value(value)
        if not isinstance(raw, Mapping) or set(raw) != {"kind", "counter_name"}:
            raise ValueError("Variable kicker counter spec has unexpected fields")
        if raw.get("kind") != "counter":
            raise ValueError("Variable kicker counter spec kind must be 'counter'")
        return cls(counter_name=raw["counter_name"])


@dataclass(frozen=True, slots=True)
class VariableKickerTokenSpec:
    """Closed spec describing the creature token created X times."""

    power: int
    toughness: int
    colors: tuple[str, ...]
    subtypes: tuple[str, ...]
    types: tuple[str, ...] = ("Creature",)

    def __post_init__(self) -> None:
        if type(self.power) is not int or self.power < 0:
            raise ValueError("Token power must be a nonnegative integer")
        if type(self.toughness) is not int or self.toughness < 0:
            raise ValueError("Token toughness must be a nonnegative integer")
        if not isinstance(self.colors, tuple) or any(c not in _COLORS for c in self.colors):
            raise ValueError("Token colors must be a tuple of W/U/B/R/G")
        if len(set(self.colors)) != len(self.colors):
            raise ValueError("Token colors must be distinct")
        if (
            not isinstance(self.subtypes, tuple)
            or not self.subtypes
            or any(type(s) is not str or _SUBTYPE_RE.fullmatch(s) is None for s in self.subtypes)
        ):
            raise ValueError("Token subtypes must be a nonempty tuple of title-case words")
        if self.types != ("Creature",):
            raise ValueError("Variable kicker token spec supports creature tokens only")

    @property
    def name(self) -> str:
        return " ".join(self.subtypes)

    def to_token_characteristics(self) -> dict[str, Any]:
        return {
            "type_line": f"Token {' '.join(self.types)} — {' '.join(self.subtypes)}",
            "types": list(self.types),
            "subtypes": list(self.subtypes),
            "colors": list(self.colors),
            "power": str(self.power),
            "toughness": str(self.toughness),
        }

    def to_dict(self) -> dict[str, Any]:
        return {
            "kind": "creature_token",
            "power": self.power,
            "toughness": self.toughness,
            "colors": list(self.colors),
            "subtypes": list(self.subtypes),
            "types": list(self.types),
        }

    @classmethod
    def from_dict(cls, value: Any) -> VariableKickerTokenSpec:
        raw = thaw_value(value)
        expected = {"kind", "power", "toughness", "colors", "subtypes", "types"}
        if not isinstance(raw, Mapping) or set(raw) != expected:
            raise ValueError("Variable kicker token spec has unexpected fields")
        if raw.get("kind") != "creature_token":
            raise ValueError("Variable kicker token spec kind must be 'creature_token'")
        if not isinstance(raw["colors"], (list, tuple)) or not isinstance(raw["subtypes"], (list, tuple)):
            raise ValueError("Token colors and subtypes must be sequences")
        if not isinstance(raw["types"], (list, tuple)):
            raise ValueError("Token types must be a sequence")
        return cls(
            power=raw["power"],
            toughness=raw["toughness"],
            colors=tuple(raw["colors"]),
            subtypes=tuple(raw["subtypes"]),
            types=tuple(raw["types"]),
        )


@dataclass(frozen=True, slots=True)
class VariableKickerEntryReceipt:
    """Sealed CR 400.7/603.4/707.10 receipt linking entry to its stack cast fact."""

    source: ContinuousObjectIdentity
    kicked: bool
    chosen_x: int
    kicker_fingerprint: str | None = None
    ability_id: str | None = None
    mana_spent_on_x: FrozenMap | None = None
    stack_logical_object_id: str | None = None
    schema_version: int = SCHEMA_VERSION

    def __post_init__(self) -> None:
        if type(self.schema_version) is not int or self.schema_version != SCHEMA_VERSION:
            raise ValueError("Variable kicker entry receipt requires schema_version == 1")
        if not isinstance(self.source, ContinuousObjectIdentity):
            raise ValueError("Variable kicker entry receipt requires ContinuousObjectIdentity source")
        _validate_incarnation_id(
            self.source.logical_object_id,
            expected_object_id=self.source.object_id,
        )
        if type(self.kicked) is not bool:
            raise ValueError("Variable kicker entry receipt requires bool kicked")
        if type(self.chosen_x) is not int or self.chosen_x < 0:
            raise ValueError("Variable kicker entry receipt requires nonnegative int chosen_x")
        if self.kicked:
            if (
                type(self.ability_id) is not str
                or _ABILITY_ID_RE.fullmatch(self.ability_id) is None
            ):
                raise ValueError("Kicked variable kicker receipt requires valid ability_id")
            if (
                type(self.kicker_fingerprint) is not str
                or _FINGERPRINT_RE.fullmatch(self.kicker_fingerprint) is None
            ):
                raise ValueError("Kicked variable kicker receipt requires 64-hex fingerprint")
            if self.stack_logical_object_id is None:
                raise ValueError("Kicked variable kicker receipt requires stack_logical_object_id")
            _validate_incarnation_id(
                self.stack_logical_object_id,
                expected_object_id=self.source.object_id,
            )
            if self.stack_logical_object_id == self.source.logical_object_id:
                raise ValueError(
                    "Stack incarnation must precede battlefield incarnation"
                )
            if self.mana_spent_on_x is not None:
                normalized = _validate_mana_spent_on_x(
                    thaw_value(self.mana_spent_on_x),
                    chosen_x=self.chosen_x,
                )
                object.__setattr__(self, "mana_spent_on_x", FrozenMap(normalized or {}))
        else:
            if self.chosen_x != 0:
                raise ValueError("Unkicked variable kicker receipt must have chosen_x == 0")
            if (
                self.kicker_fingerprint is not None
                or self.ability_id is not None
                or self.mana_spent_on_x is not None
                or self.stack_logical_object_id is not None
            ):
                raise ValueError("Unkicked variable kicker receipt cannot carry payment fields")

    def to_dict(self) -> dict[str, Any]:
        return {
            "kind": "variable_kicker_entry_receipt",
            "schema_version": self.schema_version,
            "source": {
                "object_id": self.source.object_id,
                "logical_object_id": self.source.logical_object_id,
            },
            "kicked": self.kicked,
            "chosen_x": self.chosen_x,
            "kicker_fingerprint": self.kicker_fingerprint,
            "ability_id": self.ability_id,
            "mana_spent_on_x": (
                thaw_value(self.mana_spent_on_x)
                if self.mana_spent_on_x is not None
                else None
            ),
            "stack_logical_object_id": self.stack_logical_object_id,
        }

    @classmethod
    def from_dict(cls, value: Any) -> VariableKickerEntryReceipt:
        raw = thaw_value(value)
        if (
            not isinstance(raw, Mapping)
            or set(raw) != _ALLOWED_RECEIPT_KEYS
            or raw.get("kind") != "variable_kicker_entry_receipt"
        ):
            raise ValueError("Variable kicker entry receipt fields are closed")
        raw_source = raw["source"]
        if not isinstance(raw_source, Mapping) or set(raw_source) != _ALLOWED_SOURCE_KEYS:
            raise ValueError("Variable kicker entry receipt source fields are closed")
        spent = raw["mana_spent_on_x"]
        if spent is not None and not isinstance(spent, Mapping):
            raise ValueError("mana_spent_on_x must be a mapping or None")
        return cls(
            source=ContinuousObjectIdentity(
                object_id=raw_source["object_id"],
                logical_object_id=raw_source["logical_object_id"],
            ),
            kicked=raw["kicked"],
            chosen_x=raw["chosen_x"],
            kicker_fingerprint=raw["kicker_fingerprint"],
            ability_id=raw["ability_id"],
            mana_spent_on_x=FrozenMap(spent) if spent is not None else None,
            stack_logical_object_id=raw["stack_logical_object_id"],
            schema_version=raw["schema_version"],
        )


def variable_kicker_cost_handler_descriptor(spec: VariableManaKickerSpec) -> dict[str, Any]:
    """Build the runtime handler descriptor for one variable-mana Kicker cost."""
    if not isinstance(spec, VariableManaKickerSpec):
        raise ValueError("Expected VariableManaKickerSpec")
    return {
        "handler_id": COST_HANDLER_ID,
        "schema_version": 1,
        "event": COST_EVENT,
        REQUIRES_COMPLETE_CARD_PROGRAM_FIELD: True,
        "kicker": spec.to_dict(),
    }


@dataclass(frozen=True, slots=True)
class VariableManaKickerHandler:
    """Runtime handler validating variable-mana Kicker cost descriptors."""

    handler_id: str = COST_HANDLER_ID
    schema_version: int = 1
    family: str = "casting.kicker.variable_mana"
    event: str = COST_EVENT
    rule_references: tuple[str, ...] = ("107.3a", "601.2f", "702.33", "702.33a", "702.33b")
    capability_dependencies: tuple[str, ...] = COST_DEPENDENCIES

    def validate(self, descriptor: Mapping[str, Any]) -> VariableManaKickerSpec:
        exact_fields(
            descriptor,
            {
                "handler_id",
                "schema_version",
                "event",
                REQUIRES_COMPLETE_CARD_PROGRAM_FIELD,
                "kicker",
            },
            field="variable-mana Kicker handler",
        )
        shared_validate_descriptor_fields(
            descriptor,
            handler_id=self.handler_id,
            handler_id_msg="Variable Kicker handler identity changed",
            schema_version=self.schema_version,
            schema_version_msg="Unsupported variable Kicker handler schema version",
            event=self.event,
            event_msg="Variable Kicker handler event changed",
            complete_card_field=REQUIRES_COMPLETE_CARD_PROGRAM_FIELD,
            complete_card_msg="Variable Kicker requires complete-card admission",
        )
        raw = descriptor["kicker"]
        if not isinstance(raw, Mapping):
            raise SemanticNodeError("Variable Kicker descriptor must be an object")
        expected_keys = {
            "schema_version",
            "ability_id",
            "line_index",
            "oracle_line",
            "cost_text",
            "fixed_mana",
            "x_symbols",
            "allow_zero_x",
            "colored_unique_x_only",
        }
        if set(raw) != expected_keys:
            raise SemanticNodeError("Variable Kicker descriptor has unexpected fields")
        try:
            return VariableManaKickerSpec(
                ability_id=raw["ability_id"],
                line_index=raw["line_index"],
                oracle_line=raw["oracle_line"],
                cost_text=raw["cost_text"],
                fixed_mana=FrozenMap(raw["fixed_mana"]),
                x_symbols=raw["x_symbols"],
                allow_zero_x=raw["allow_zero_x"],
                colored_unique_x_only=raw["colored_unique_x_only"],
                schema_version=raw["schema_version"],
            )
        except (GameRuleError, TypeError, ValueError) as exc:
            raise SemanticNodeError(str(exc)) from exc

    def lower(
        self,
        descriptor: Mapping[str, Any],
        context: object,
    ) -> tuple[VariableManaKickerSpec, ...]:
        del context
        return (self.validate(descriptor),)


def build_variable_kicker_cast_option(
    spec: VariableManaKickerSpec,
    *,
    chosen_x: int,
    mana_spent_on_x: Mapping[str, int] | None = None,
) -> dict[str, Any]:
    """Build a sealed cast cost option for kicking a variable-mana Kicker spell."""
    requirements = spec.total_requirements(chosen_x)
    fact = spec.payment_fact(chosen_x=chosen_x, mana_spent_on_x=mana_spent_on_x)
    option: dict[str, Any] = {
        "id": VARIABLE_KICKER_OPTION_ID,
        "kind": "kicker",
        "label": f"Kicker {spec.cost_text} (X={chosen_x})",
        "requirements": requirements,
        "kicker_fingerprint": spec.fingerprint,
        VARIABLE_KICKER_OPTION_FLAG: True,
        VARIABLE_KICKER_FACT_FIELD: fact,
    }
    if spec.colored_unique_x_only:
        spent = fact["mana_spent_on_x"] or {}
        for color, amount in spent.items():
            requirements[color] += amount
        option[COLORED_UNIQUE_X_SPENT_FIELD] = dict(spent)
    return option


def validate_variable_kicker_option_commit(
    spec: VariableManaKickerSpec,
    option: Mapping[str, Any],
    *,
    announced_x: int | None = None,
) -> dict[str, Any]:
    """Revalidate a sealed variable-mana Kicker cast option before commit."""
    if not isinstance(option, Mapping):
        raise GameRuleError("Cast option must be a mapping")
    if option.get(VARIABLE_KICKER_OPTION_FLAG) is not True:
        raise GameRuleError("Not a variable-mana Kicker cast option")
    raw_fact = option.get(VARIABLE_KICKER_FACT_FIELD)
    if raw_fact is None:
        raise GameRuleError("Missing variable-mana Kicker cast fact on option")
    fact = validate_variable_kicker_cast_fact(raw_fact)
    if fact["ability_id"] != spec.ability_id or fact["kicker_fingerprint"] != spec.fingerprint:
        raise GameRuleError("Variable-mana Kicker cast fact does not match printed contract")
    if option.get("kicker_fingerprint") != spec.fingerprint:
        raise GameRuleError("Option kicker_fingerprint does not match printed contract")
    if announced_x is not None and (
        type(announced_x) is not int or announced_x != fact["chosen_x"]
    ):
        raise GameRuleError("Announced X changed before variable-mana Kicker commit")
    if spec.colored_unique_x_only:
        spent = fact["mana_spent_on_x"]
        if spent is None or not spec.validate_colored_unique_x_payment(fact["chosen_x"], spent):
            raise GameRuleError(
                "Spend only colored mana on X, with no more than one mana of each color"
            )
    elif fact["mana_spent_on_x"] is not None:
        raise GameRuleError("Unexpected colored-unique mana map on generic variable Kicker")
    return fact


def variable_kicker_stack_context(selected_option: Mapping[str, Any]) -> dict[str, Any]:
    """Project a validated variable-mana Kicker cast fact onto stack item context."""
    raw_fact = selected_option.get(VARIABLE_KICKER_FACT_FIELD)
    if raw_fact is None:
        return {}
    fact = validate_variable_kicker_cast_fact(raw_fact)
    return {
        VARIABLE_KICKER_FACT_FIELD: fact,
        "kicked": True,
    }


def variable_kicker_fact_from_stack_item(item: Any) -> dict[str, Any] | None:
    """Read the sealed variable-mana Kicker fact from a physical spell or spell copy.

    Per WotC ruling (2024-11-08): if a kicked spell is copied on the stack,
    the copy is also kicked (preserving its chosen X and payment fact).
    """
    if getattr(item, "kind", None) not in {"spell", "spell_copy"}:
        return None
    ctx = getattr(item, "context", None)
    if not isinstance(ctx, Mapping):
        return None
    raw_fact = ctx.get(VARIABLE_KICKER_FACT_FIELD)
    if raw_fact is None:
        return None
    return validate_variable_kicker_cast_fact(raw_fact)


def variable_kicker_entry_condition() -> dict[str, Any]:
    """Return the canonical intervening-if condition for variable-kicker ETB triggers."""
    return {"field": VARIABLE_KICKER_CONDITION_FIELD, "op": "eq", "value": True}


def validate_variable_kicker_entry_condition(condition: Any) -> bool:
    """Validate the closed variable-kicker intervening-if event condition."""
    raw = thaw_value(condition)
    if (
        not isinstance(raw, Mapping)
        or set(raw) != _ALLOWED_CONDITION_KEYS
        or raw.get("field") != VARIABLE_KICKER_CONDITION_FIELD
        or raw.get("op") != "eq"
        or raw.get("value") is not True
    ):
        raise ValueError("Variable kicker entry condition shape is invalid")
    return True


def variable_kicker_etb_counters_effect(counter_name: str) -> dict[str, Any]:
    """Build the closed effect dict for kicked ETB X counters."""
    spec = VariableKickerCounterSpec(counter_name=counter_name)
    return {
        "op": OP_ETB_COUNTERS,
        FIELD: VERSION,
        SPEC_FIELD: spec.to_dict(),
    }


def variable_kicker_etb_tokens_effect(token_spec: VariableKickerTokenSpec) -> dict[str, Any]:
    """Build the closed effect dict for kicked ETB X creature tokens."""
    if not isinstance(token_spec, VariableKickerTokenSpec):
        raise ValueError("Expected VariableKickerTokenSpec")
    return {
        "op": OP_ETB_TOKENS,
        FIELD: VERSION,
        SPEC_FIELD: token_spec.to_dict(),
    }


def variable_kicker_entry_counters_effect(counter_name: str) -> dict[str, Any]:
    """Build the closed effect dict for kicked self-entry X counters replacement."""
    spec = VariableKickerCounterSpec(counter_name=counter_name)
    return {
        "op": OP_ENTRY_COUNTERS,
        FIELD: VERSION,
        SPEC_FIELD: spec.to_dict(),
    }


def parse_variable_kicker_effect(
    effect: Any,
) -> tuple[str, VariableKickerCounterSpec | VariableKickerTokenSpec]:
    """Validate and decode one closed variable-kicker effect descriptor."""
    raw = thaw_value(effect)
    if not isinstance(raw, Mapping) or set(raw) != _ALLOWED_EFFECT_KEYS:
        raise ValueError("Variable kicker effect descriptor has unexpected fields")
    op = raw.get("op")
    if op not in ALL_OPERATIONS:
        raise ValueError(f"Unsupported variable kicker operation: {op!r}")
    if type(raw.get(FIELD)) is not int or raw.get(FIELD) != VERSION:
        raise ValueError(f"Unsupported {FIELD} version: {raw.get(FIELD)!r}")
    if op in (OP_ETB_COUNTERS, OP_ENTRY_COUNTERS):
        return str(op), VariableKickerCounterSpec.from_dict(raw[SPEC_FIELD])
    return str(op), VariableKickerTokenSpec.from_dict(raw[SPEC_FIELD])


def validate_effect_dict(effect: Any) -> tuple[str, VariableKickerCounterSpec | VariableKickerTokenSpec]:
    """Validate an effect dict for shared node-shape dispatch."""
    return parse_variable_kicker_effect(effect)


def dependencies_for_operation(operation: str) -> tuple[str, ...]:
    """Return the exact reused trusted capability tuple for one operation."""
    if operation == OP_ETB_COUNTERS:
        return ETB_COUNTER_DEPENDENCIES
    if operation == OP_ETB_TOKENS:
        return ETB_TOKEN_DEPENDENCIES
    if operation == OP_ENTRY_COUNTERS:
        return ENTRY_COUNTER_DEPENDENCIES
    raise ValueError(f"Unsupported variable kicker operation: {operation!r}")


def variable_kicker_node_capabilities(
    effects: Any,
    target_schema: Any = None,
    cost_schema: Any = None,
    *,
    event_condition: Any = None,
) -> tuple[str, ...]:
    """Return reused trusted capabilities when effects and envelope match exactly."""
    if target_schema is not None or cost_schema is not None:
        return ()
    if not isinstance(effects, (list, tuple)) or len(effects) != 1:
        return ()
    try:
        op, _spec = parse_variable_kicker_effect(effects[0])
        if op in (OP_ETB_COUNTERS, OP_ETB_TOKENS):
            if event_condition is not None:
                validate_variable_kicker_entry_condition(event_condition)
        elif event_condition is not None:
            return ()
    except (TypeError, ValueError, KeyError):
        return ()
    return dependencies_for_operation(op)


def variable_kicker_runtime_dependencies(program: Any) -> tuple[str, ...]:
    """Validate a compiled program and return its reused capability dependencies."""
    effects = getattr(program, "effects", ())
    matching_ops = [
        e.get("op")
        for e in (effects if isinstance(effects, (list, tuple)) else ())
        if isinstance(e, Mapping) and e.get("op") in ALL_OPERATIONS
    ]
    event_condition = getattr(program, "event_condition", None)
    has_cond = (
        isinstance(event_condition, Mapping)
        and event_condition.get("field") == VARIABLE_KICKER_CONDITION_FIELD
    )
    if not matching_ops and not has_cond:
        return ()
    if len(matching_ops) != 1:
        raise ValueError("Variable kicker program must contain exactly one closed effect")
    op = matching_ops[0]
    if (
        getattr(program, "target_schema", None) is not None
        or getattr(program, "cost_schema", None) is not None
        or getattr(program, "trigger_limit", None) is not None
        or getattr(program, "destination", None) is not None
        or bool(getattr(program, "handlers", ()))
    ):
        raise ValueError(f"{op} forbids target/cost/limit/destination/handler extras")
    if op in (OP_ETB_COUNTERS, OP_ETB_TOKENS):
        if (
            getattr(program, "event", None) != ENTRY_EVENT
            or getattr(program, "active_zone", None) != ACTIVE_ZONE
        ):
            raise ValueError(f"{op} requires a battlefield permanent.enter.self trigger")
        validate_variable_kicker_entry_condition(event_condition)
    else:
        if (
            getattr(program, "event", None) != REPLACEMENT_EVENT
            or getattr(program, "active_zone", None) != COST_ACTIVE_ZONE
            or event_condition is not None
        ):
            raise ValueError(f"{op} requires a zone.change replacement with active_zone='all'")
    required = variable_kicker_node_capabilities(
        effects,
        getattr(program, "target_schema", None),
        getattr(program, "cost_schema", None),
        event_condition=event_condition,
    )
    if not required:
        raise ValueError(f"{op} program effects are invalid")
    return required


def _source_needs_variable_kicker_receipt(host: Any, card: Any) -> bool:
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
        ):
            continue
        event = getattr(program, "event", None)
        if event not in (ENTRY_EVENT, REPLACEMENT_EVENT):
            continue
        effects = getattr(program, "effects", ())
        if isinstance(effects, (list, tuple)) and any(
            isinstance(e, Mapping) and e.get("op") in ALL_OPERATIONS for e in effects
        ):
            variable_kicker_runtime_dependencies(program)
            return True
    return False


@contextmanager
def resolving_variable_kicker_entry(host: Any, item: Any):
    """Seal the resolving stack spell's variable-mana Kicker fact for entry consumers."""
    card = host.state.cards.get(getattr(item, "card_object_id", None) or "")
    if card is None or not _source_needs_variable_kicker_receipt(host, card):
        yield
        return
    if card.zone != "stack" or getattr(item, "kind", None) not in {"spell", "spell_copy"}:
        raise ValueError("Variable kicker entry scope requires an actual resolving spell or copy")
    fact = variable_kicker_fact_from_stack_item(item)
    token = _RESOLVING_VARIABLE_KICKER.set((host, card.object_id, card.logical_object_id, fact))
    try:
        yield
    finally:
        _RESOLVING_VARIABLE_KICKER.reset(token)


def information_for_variable_kicker_entry(
    host: Any,
    card: Any,
    departure: Any,
) -> dict[str, Any] | None:
    """Capture a sealed variable-kicker entry receipt when a consumer enters battlefield.

    Non-cast entries (blink, reanimation, permanent copy) always record
    ``kicked=False, chosen_x=0``.
    """
    if card.zone != ACTIVE_ZONE:
        return None
    if not _source_needs_variable_kicker_receipt(host, card):
        return None
    current = _RESOLVING_VARIABLE_KICKER.get()
    if (
        current is not None
        and current[0] is host
        and current[1] == card.object_id
        and departure.origin == "stack"
        and current[3] is not None
    ):
        if current[2] != departure.logical_object_id:
            raise ValueError("Variable kicker entry changed the resolving stack incarnation")
        fact = current[3]
        return VariableKickerEntryReceipt(
            source=ContinuousObjectIdentity(card.object_id, card.logical_object_id),
            kicked=True,
            chosen_x=fact["chosen_x"],
            kicker_fingerprint=fact["kicker_fingerprint"],
            ability_id=fact["ability_id"],
            mana_spent_on_x=(
                FrozenMap(fact["mana_spent_on_x"])
                if fact["mana_spent_on_x"] is not None
                else None
            ),
            stack_logical_object_id=current[2],
        ).to_dict()
    return VariableKickerEntryReceipt(
        source=ContinuousObjectIdentity(card.object_id, card.logical_object_id),
        kicked=False,
        chosen_x=0,
    ).to_dict()


def validated_variable_kicker_entry_occurrence(occurrence: Any) -> FrozenMap | None:
    """Validate the sealed variable-kicker receipt on a committed zone-change occurrence."""
    value = getattr(occurrence, VARIABLE_KICKER_ENTRY_FIELD, None)
    if value is None:
        return None
    receipt = VariableKickerEntryReceipt.from_dict(value)
    expected_source = ContinuousObjectIdentity(
        occurrence.object_id,
        occurrence.current_logical_object_id,
    )
    if occurrence.destination != ACTIVE_ZONE or receipt.source != expected_source:
        raise ValueError("Variable kicker entry receipt differs from actual battlefield entry")
    if receipt.kicked:
        if (
            occurrence.origin != "stack"
            or receipt.stack_logical_object_id != occurrence.previous_logical_object_id
            or occurrence.previous_logical_object_id == occurrence.current_logical_object_id
        ):
            raise ValueError(
                "Variable kicker receipt does not match resolving stack-to-battlefield transition"
            )
    return FrozenMap(receipt.to_dict())


def variable_kicker_entry_event_context(occurrence: Any) -> dict[str, Any]:
    """Project a validated occurrence receipt into normalized event context fields."""
    validated = validated_variable_kicker_entry_occurrence(occurrence)
    if validated is None:
        return {}
    receipt = VariableKickerEntryReceipt.from_dict(validated)
    return {
        VARIABLE_KICKER_ENTRY_FIELD: receipt.to_dict(),
        VARIABLE_KICKER_CONDITION_FIELD: receipt.kicked is True,
    }


def variable_kicker_entry_condition_holds(
    condition: Mapping[str, Any],
    context: Mapping[str, Any],
    *,
    source: Any | None = None,
) -> bool:
    """CR 603.4 intervening-if check against the sealed variable-kicker receipt."""
    validate_variable_kicker_entry_condition(condition)
    if not isinstance(context, Mapping):
        return False
    raw_receipt = context.get(VARIABLE_KICKER_ENTRY_FIELD)
    if raw_receipt is None:
        return False
    receipt = VariableKickerEntryReceipt.from_dict(raw_receipt)
    if source is not None:
        source_identity = ContinuousObjectIdentity(
            source.object_id,
            source.logical_object_id,
        )
        if receipt.source != source_identity:
            raise ValueError(
                "Variable kicker entry receipt source incarnation does not match trigger source"
            )
    if receipt.kicked:
        if context.get("from") != "stack" or receipt.stack_logical_object_id is None:
            raise ValueError("Kicked variable entry condition requires a stack-origin entry")
    return receipt.kicked is True


def _extract_receipt(effect: Mapping[str, Any]) -> VariableKickerEntryReceipt:
    raw = effect.get(VARIABLE_KICKER_ENTRY_FIELD)
    if raw is None:
        raise GameRuleError("Missing sealed variable kicker entry receipt")
    try:
        return VariableKickerEntryReceipt.from_dict(raw)
    except (TypeError, ValueError) as exc:
        raise GameRuleError(str(exc)) from exc


def resolve_variable_kicker_etb_counters(
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
    reason: str = OP_ETB_COUNTERS,
    replacement_selections: Sequence[str | Mapping[str, Any]] = (),
) -> dict[str, Any]:
    """Place X named counters on the entering permanent if it was kicked (CR 107.3m/400.7)."""
    base = {k: v for k, v in effect.items() if k not in _OPTIONAL_RUNTIME_FIELDS}
    try:
        op, spec = parse_variable_kicker_effect(base)
    except (TypeError, ValueError, KeyError) as exc:
        raise GameRuleError(str(exc)) from exc
    if op != OP_ETB_COUNTERS or not isinstance(spec, VariableKickerCounterSpec):
        raise GameRuleError("Expected variable_kicker_etb_counters effect")
    receipt = _extract_receipt(effect)
    if not receipt.kicked:
        return {"status": "not_kicked", "placed": 0}
    if receipt.chosen_x == 0:
        host._log(
            actor,
            "effect.counters_noop",
            f"Variable kicker resolved with X=0; no {spec.counter_name} counters placed.",
            {"source": receipt.source.object_id, "counter": spec.counter_name, "reason": reason},
            importance=1,
            changed_players=[actor],
        )
        return {"status": "zero_x", "placed": 0, "counter": spec.counter_name}
    card = host.state.cards.get(receipt.source.object_id)
    if (
        card is None
        or card.zone != ACTIVE_ZONE
        or getattr(card, "phased_out", False)
        or card.logical_object_id != receipt.source.logical_object_id
    ):
        host._log(
            actor,
            "effect.counters_missing_source",
            "Source permanent left the battlefield before kicked counters were placed.",
            {"source": receipt.source.object_id, "counter": spec.counter_name, "reason": reason},
            importance=1,
            changed_players=[actor],
        )
        return {"status": "source_left", "placed": 0, "counter": spec.counter_name}
    try:
        results = place_counters(
            host,
            (
                CounterPlacementRequest(
                    subject_kind="permanent",
                    subject_id=card.object_id,
                    counter_name=spec.counter_name,
                    amount=receipt.chosen_x,
                    placing_player=actor,
                    source_ref=card.ref,
                ),
            ),
            selections=replacement_selections,
            reason=reason,
        )
    except CounterPlacementError as exc:
        raise GameRuleError(str(exc)) from exc
    placed = sum(r.placed for r in results)
    return {
        "status": "placed",
        "placed": placed,
        "chosen_x": receipt.chosen_x,
        "counter": spec.counter_name,
        "object_id": card.object_id,
    }


def resolve_variable_kicker_etb_tokens(
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
    reason: str = OP_ETB_TOKENS,
    replacement_selections: Sequence[str | Mapping[str, Any]] = (),
) -> dict[str, Any]:
    """Create X creature tokens when the kicked permanent enters (CR 107.3m/603.4)."""
    from ..effect_runtime.objects_stack_and_tokens import _apply_create_token

    base = {k: v for k, v in effect.items() if k not in _OPTIONAL_RUNTIME_FIELDS}
    try:
        op, spec = parse_variable_kicker_effect(base)
    except (TypeError, ValueError, KeyError) as exc:
        raise GameRuleError(str(exc)) from exc
    if op != OP_ETB_TOKENS or not isinstance(spec, VariableKickerTokenSpec):
        raise GameRuleError("Expected variable_kicker_etb_tokens effect")
    receipt = _extract_receipt(effect)
    if not receipt.kicked:
        return {"status": "not_kicked", "created": 0}
    if receipt.chosen_x == 0:
        host._log(
            actor,
            "effect.tokens_noop",
            f"Variable kicker resolved with X=0; no {spec.name} tokens created.",
            {"source": receipt.source.object_id, "token": spec.name, "reason": reason},
            importance=1,
            changed_players=[actor],
        )
        return {"status": "zero_x", "created": 0, "token": spec.name}
    token_effect: dict[str, Any] = {
        "op": "create_token",
        "controller": actor,
        "name": spec.name,
        "quantity": receipt.chosen_x,
        "characteristics": spec.to_token_characteristics(),
        "tapped": False,
    }
    if replacement_selections:
        token_effect["_replacement_selections"] = list(replacement_selections)
    created = _apply_create_token(
        host,
        token_effect,
        actor=actor,
        operation="create_token",
        reason=reason,
    )
    created_count = len(created) if isinstance(created, (list, tuple)) else int(receipt.chosen_x)
    return {
        "status": "created",
        "created": created_count,
        "chosen_x": receipt.chosen_x,
        "token": spec.name,
    }


def apply_variable_kicker_entry_counters(
    card: Any,
    *,
    receipt: VariableKickerEntryReceipt,
    counter_name: str,
) -> int:
    """Apply self-replacement entry counters from a sealed variable-kicker receipt."""
    _validate_counter_name(counter_name)
    if not isinstance(receipt, VariableKickerEntryReceipt):
        raise GameRuleError("Expected VariableKickerEntryReceipt")
    expected_source = ContinuousObjectIdentity(
        str(getattr(card, "object_id", "")),
        str(getattr(card, "logical_object_id", "")),
    )
    if receipt.source != expected_source:
        raise GameRuleError("Variable kicker entry receipt does not match entering object")
    if getattr(card, "zone", None) != ACTIVE_ZONE:
        raise GameRuleError("Entry counter replacement requires battlefield entry")
    if not receipt.kicked or receipt.chosen_x == 0:
        return 0
    counters = getattr(card, "counters", None)
    if not isinstance(counters, dict):
        raise GameRuleError("Permanent counters mapping must be mutable dict")
    current = counters.get(counter_name, 0)
    if type(current) is not int or current < 0:
        raise GameRuleError(f"Malformed {counter_name!r} counter count on entering permanent")
    counters[counter_name] = current + receipt.chosen_x
    return receipt.chosen_x


def variable_kicker_subject_replacement_effect(
    *,
    subject_ref: str,
    destination_controller: str,
    component_id: str,
    counter_name: str,
    receipt: VariableKickerEntryReceipt,
) -> ReplacementEffect | None:
    """Build a CR 614.1c self-replacement effect for kicked X entry counters."""
    _validate_counter_name(counter_name)
    if not subject_ref or not destination_controller or not component_id:
        raise GameRuleError("Self-replacement effect requires subject, controller, and component ID")
    if not receipt.kicked or receipt.chosen_x == 0:
        return None
    return ReplacementEffect(
        effect_id=f"{OP_ENTRY_COUNTERS}:{subject_ref}:{component_id}",
        source_id=subject_ref,
        event_kind=REPLACEMENT_EVENT,
        replacement_class=ReplacementClass.SELF_REPLACEMENT,
        conditions={
            "destination": {"eq": ACTIVE_ZONE},
            "object_ref": {"eq": subject_ref},
            "cast_option": {"eq": VARIABLE_KICKER_OPTION_ID},
        },
        operations=(
            CreateAffectedObjectCounter(
                counter_name=counter_name,
                amount=receipt.chosen_x,
                placing_player=destination_controller,
                source_ref=subject_ref,
                sequence=0,
            ),
        ),
        label=f"{subject_ref}: variable kicked entry with {receipt.chosen_x} {counter_name} counter(s)",
    )


def variable_kicker_entry_effects_from_program(
    host: Any,
    card: Any,
    subject: Any,
    program: Any,
    *,
    component_id: str,
) -> tuple[ReplacementEffect, ...]:
    """Return CR 614.1c self-replacement effects for a resolving kicked spell."""
    if (
        getattr(subject, "origin", None) != "stack"
        or getattr(subject, "destination", None) != ACTIVE_ZONE
        or getattr(subject, "cast_option", None) != VARIABLE_KICKER_OPTION_ID
    ):
        return ()
    effects = getattr(program, "effects", ())
    if not isinstance(effects, (list, tuple)) or len(effects) != 1:
        return ()
    raw_effect = effects[0]
    if not isinstance(raw_effect, Mapping) or raw_effect.get("op") != OP_ENTRY_COUNTERS:
        return ()
    op, spec = parse_variable_kicker_effect(raw_effect)
    if op != OP_ENTRY_COUNTERS or not isinstance(spec, VariableKickerCounterSpec):
        return ()
    current = _RESOLVING_VARIABLE_KICKER.get()
    fact = None
    if (
        current is not None
        and current[0] is host
        and current[1] == getattr(card, "object_id", None)
        and current[3] is not None
    ):
        fact = current[3]
    else:
        obj_id = getattr(card, "object_id", None)
        for item in reversed(getattr(getattr(host, "state", None), "stack", ())):
            if getattr(item, "card_object_id", None) == obj_id:
                fact = variable_kicker_fact_from_stack_item(item)
                break
    if fact is None:
        return ()
    chosen_x = int(fact.get("chosen_x") or 0)
    if not chosen_x:
        return ()
    return (
        ReplacementEffect(
            effect_id=f"{OP_ENTRY_COUNTERS}:{subject.object_ref}:{component_id}",
            source_id=subject.object_ref,
            event_kind=REPLACEMENT_EVENT,
            replacement_class=ReplacementClass.SELF_REPLACEMENT,
            conditions={
                "destination": {"eq": ACTIVE_ZONE},
                "object_ref": {"eq": subject.object_ref},
            },
            operations=(
                CreateAffectedObjectCounter(
                    counter_name=spec.counter_name,
                    amount=chosen_x,
                    placing_player=subject.destination_controller,
                    source_ref=subject.object_ref,
                    sequence=0,
                ),
            ),
            label=f"{subject.object_ref}: variable kicked entry with {chosen_x} {spec.counter_name} counter(s)",
        ),
    )


__all__ = [
    "ACTIVE_ZONE",
    "ALL_MECHANICS",
    "ALL_OPERATIONS",
    "COLORED_UNIQUE_X_SPENT_FIELD",
    "COST_ACTIVE_ZONE",
    "COST_DEPENDENCIES",
    "COST_EVENT",
    "COST_HANDLER_ID",
    "COST_TEMPLATE_ID",
    "ENTRY_COUNTER_DEPENDENCIES",
    "ENTRY_EVENT",
    "ETB_COUNTER_DEPENDENCIES",
    "ETB_TOKEN_DEPENDENCIES",
    "FIELD",
    "MECHANIC_ENTRY_COUNTERS",
    "MECHANIC_ETB_COUNTERS",
    "MECHANIC_ETB_TOKENS",
    "OP_ENTRY_COUNTERS",
    "OP_ETB_COUNTERS",
    "OP_ETB_TOKENS",
    "REPLACEMENT_EVENT",
    "RESTRICTION_TEMPLATE_ID",
    "SCHEMA_VERSION",
    "SPEC_FIELD",
    "TEMPLATE_ENTRY_COUNTERS",
    "TEMPLATE_ETB_COUNTERS",
    "TEMPLATE_ETB_TOKENS",
    "VARIABLE_KICKER_CONDITION_FIELD",
    "VARIABLE_KICKER_ENTRY_FIELD",
    "VARIABLE_KICKER_FACT_FIELD",
    "VARIABLE_KICKER_OPTION_FLAG",
    "VARIABLE_KICKER_OPTION_ID",
    "VERSION",
    "VariableKickerCounterSpec",
    "VariableKickerEntryReceipt",
    "VariableKickerTokenSpec",
    "VariableManaKickerHandler",
    "VariableManaKickerSpec",
    "apply_variable_kicker_entry_counters",
    "build_variable_kicker_cast_option",
    "compile_variable_mana_kicker",
    "dependencies_for_operation",
    "information_for_variable_kicker_entry",
    "is_colored_unique_x_restriction_line",
    "parse_variable_kicker_effect",
    "resolve_variable_kicker_etb_counters",
    "resolve_variable_kicker_etb_tokens",
    "resolving_variable_kicker_entry",
    "validate_effect_dict",
    "validate_variable_kicker_entry_condition",
    "validate_variable_kicker_option_commit",
    "validated_variable_kicker_entry_occurrence",
    "variable_kicker_cost_handler_descriptor",
    "variable_kicker_entry_condition",
    "variable_kicker_entry_condition_holds",
    "variable_kicker_entry_counters_effect",
    "variable_kicker_entry_event_context",
    "variable_kicker_etb_counters_effect",
    "variable_kicker_etb_tokens_effect",
    "variable_kicker_fact_from_stack_item",
    "variable_kicker_node_capabilities",
    "variable_kicker_runtime_dependencies",
    "variable_kicker_stack_context",
    "variable_kicker_subject_replacement_effect",
]
