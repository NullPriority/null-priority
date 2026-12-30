"""Neutral owner for dynamic characteristic-defining Scavenge abilities (CR 702.97).

Covers single-face cards whose printed power is ``*`` and whose power is
defined by a closed all-zone ``query_power_toughness_definition`` static
ability, such as:
- power = greatest mana value among creatures you control
- power & toughness = number of other creature cards in your graveyard

CR 400.7j / 608.2h / 702.97a:
- Exiling the card from your graveyard is part of the activation cost.
- Sorcery-speed timing and graveyard-only origin are enforced by the canonical
  ``ActivatedAbility`` offer/legality/commit pipeline.
- The card's power is snapshotted immediately **before** it leaves the
  graveyard to pay the exile cost, never re-read from exile or after later
  zone/board/graveyard changes.
- Counter placement delegates to the canonical replacement-aware
  ``place_counters`` handler (``amount == 0`` is a clean no-op).

Zero new capability IDs: reuses strictly existing trusted capabilities across
all profiles. Zero card names, sets, collector numbers, or Oracle IDs.
Zero direct zone-field or stack-list mutations.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
import re
from typing import Any

from ..abilities import ActivatedAbility
from ..characteristic_evaluation import type_parts
from ..fixed_mana_abilities import MANA_COST_KEYS
from ..object_query import exact_numeric_characteristic
from ..replacement.immutable import FrozenMap, thaw_value
from ..util import mana_cost_to_vector


OPERATION = "dynamic_scavenge_place_counters"
OPS = frozenset({OPERATION})
MECHANIC = "dynamic-scavenge-cda-power"
TEMPLATE_ID = "dynamic-scavenge-activation-v1"
HANDLER_ID = "ability.activated.dynamic-scavenge.v1"
SCHEMA_VERSION = 1
ACTIVE_ZONE = "graveyard"
SCAVENGE_COUNTER_NAME = "+1/+1"
AMOUNT_SOURCE = "lki_graveyard_power"

SCAVENGE_LKI_CONTEXT_KEY = "dynamic_scavenge_lki_v1"
SCAVENGE_PAID_EXILE_CONTEXT_KEY = "dynamic_scavenge_paid_exile_v1"

# Strictly existing trusted capabilities across traditional, commander_duel,
# and commander_review (0 new capabilities).
DEPENDENCIES: tuple[str, ...] = (
    "activation.source_zone_change.fixed",
    "continuous.characteristics.query_power_toughness_definition",
    "counter.producer.fixed_effect",
    "target.revalidate_resolution",
)

CORE_MECHANICS: tuple[str, ...] = (
    "scavenge",
    MECHANIC,
    "cr-115-targets",
    "cr-122-counters",
    "cr-608-resolving-spells-and-abilities",
    "cr-702-97-scavenge",
)

SCAVENGE_TARGET_SCHEMA = FrozenMap(
    {
        "zones": ["battlefield"],
        "categories": ["permanent"],
        "types_any": ["creature"],
        "count": 1,
    }
)

_ABILITY_ID_RE = re.compile(r"^ab[1-9][0-9]*$")
_ORDINARY_COST = r"(?:\{(?:0|[1-9]\d*|[WUBRGC])\})+"
_ORDINARY_COST_RE = re.compile(rf"^{_ORDINARY_COST}$")
_SCAVENGE_GRAMMAR = re.compile(
    rf"^Scavenge\s+(?P<cost>{_ORDINARY_COST})\.?$",
    re.IGNORECASE,
)
_SERIAL_RE = re.compile(r"^(?:0|[1-9][0-9]*)$")

_ALLOWED_EFFECT_KEYS = frozenset(
    {
        "op",
        "schema_version",
        "card",
        "counter",
        "amount_source",
        "source",
    }
)
_REQUIRED_SPEC_KEYS = frozenset(
    {
        "ability_id",
        "line_index",
        "oracle_line",
        "cost_text",
        "mana_cost",
    }
)
_EXPECTED_COST_FALSE_FLAGS = (
    "tap_source",
    "untap_source",
    "discard_source",
    "sacrifice_source",
)


class DynamicScavengeError(ValueError):
    """Raised when a dynamic Scavenge descriptor, payment, or LKI fact is invalid."""


@dataclass(frozen=True, slots=True)
class DynamicScavengeSpec:
    ability_id: str
    line_index: int
    oracle_line: str
    cost_text: str
    mana_cost: FrozenMap

    def __post_init__(self) -> None:
        if type(self.ability_id) is not str or _ABILITY_ID_RE.fullmatch(self.ability_id) is None:
            raise DynamicScavengeError("Ability ID must be abN")
        if type(self.line_index) is not int or self.line_index < 0:
            raise DynamicScavengeError("Ability line_index must be nonnegative")
        if type(self.oracle_line) is not str or not self.oracle_line.strip():
            raise DynamicScavengeError("Ability oracle_line must be nonempty")
        if type(self.cost_text) is not str or _ORDINARY_COST_RE.fullmatch(self.cost_text) is None:
            raise DynamicScavengeError("Dynamic Scavenge cost must use fixed ordinary mana symbols")
        if not isinstance(self.mana_cost, FrozenMap):
            if not isinstance(self.mana_cost, Mapping):
                raise DynamicScavengeError("Mana cost must be a mapping")
            object.__setattr__(self, "mana_cost", FrozenMap(self.mana_cost))
        mana = thaw_value(self.mana_cost)
        if set(mana) != set(MANA_COST_KEYS) or any(
            type(v) is not int or v < 0 for v in mana.values()
        ):
            raise DynamicScavengeError("Mana cost must contain canonical nonnegative keys")
        expected_mana, complex_symbols = mana_cost_to_vector(self.cost_text)
        if complex_symbols or mana != expected_mana:
            raise DynamicScavengeError("Mana cost does not match printed Scavenge cost")

    def to_dict(self) -> dict[str, Any]:
        return {
            "ability_id": self.ability_id,
            "line_index": self.line_index,
            "oracle_line": self.oracle_line,
            "cost_text": self.cost_text,
            "mana_cost": thaw_value(self.mana_cost),
        }

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> "DynamicScavengeSpec":
        if not isinstance(value, Mapping):
            raise DynamicScavengeError("Dynamic Scavenge spec must be a mapping")
        missing = sorted(_REQUIRED_SPEC_KEYS - set(value))
        unknown = sorted(set(value) - _REQUIRED_SPEC_KEYS)
        if missing:
            raise DynamicScavengeError(
                f"Dynamic Scavenge spec missing fields: {', '.join(missing)}"
            )
        if unknown:
            raise DynamicScavengeError(
                f"Dynamic Scavenge spec has unknown fields: {', '.join(unknown)}"
            )
        mana_cost = value["mana_cost"]
        if not isinstance(mana_cost, Mapping):
            raise DynamicScavengeError("Mana cost must be a mapping")
        return cls(
            ability_id=value["ability_id"],
            line_index=value["line_index"],
            oracle_line=value["oracle_line"],
            cost_text=value["cost_text"],
            mana_cost=FrozenMap(mana_cost),
        )

    def to_activated_ability(self) -> ActivatedAbility:
        return ActivatedAbility(
            ability_id=self.ability_id,
            line_index=self.line_index,
            oracle_line=self.oracle_line,
            cost_text=f"{self.cost_text}, Exile this card from your graveyard",
            effect_text=(
                "Put a number of +1/+1 counters equal to this card's power on target creature."
            ),
            zones=(ACTIVE_ZONE,),
            mana=thaw_value(self.mana_cost),
            exile_source=True,
            sorcery_speed=True,
            target_schema=thaw_value(SCAVENGE_TARGET_SCHEMA),
        )


def match_scavenge_cost(material_line: str) -> tuple[str, dict[str, int]] | None:
    """Return ``(COST_TEXT, mana_vector)`` for an ordinary-mana Scavenge line, else ``None``."""
    if type(material_line) is not str:
        return None
    match = _SCAVENGE_GRAMMAR.fullmatch(material_line.strip())
    if match is None:
        return None
    cost_text = match.group("cost").upper()
    mana_cost, complex_symbols = mana_cost_to_vector(cost_text)
    if complex_symbols:
        return None
    return cost_text, mana_cost


def dynamic_scavenge_effect() -> dict[str, Any]:
    """Return the closed unbound effect payload for dynamic CDA Scavenge."""
    return {
        "op": OPERATION,
        "schema_version": SCHEMA_VERSION,
        "card": "$target.0",
        "counter": SCAVENGE_COUNTER_NAME,
        "amount_source": AMOUNT_SOURCE,
        "source": "$source",
    }


def validate_dynamic_scavenge_effect(effect: Mapping[str, Any]) -> dict[str, Any]:
    """Strictly validate an unbound ``dynamic_scavenge_place_counters`` payload."""
    if not isinstance(effect, Mapping):
        raise DynamicScavengeError("dynamic Scavenge effect must be a mapping")
    if set(effect) != _ALLOWED_EFFECT_KEYS:
        raise DynamicScavengeError("dynamic Scavenge effect fields are malformed")
    if (
        effect.get("op") != OPERATION
        or type(effect.get("schema_version")) is not int
        or effect.get("schema_version") != SCHEMA_VERSION
        or effect.get("card") != "$target.0"
        or effect.get("counter") != SCAVENGE_COUNTER_NAME
        or effect.get("amount_source") != AMOUNT_SOURCE
        or effect.get("source") != "$source"
    ):
        raise DynamicScavengeError("dynamic Scavenge effect payload does not match schema")
    return dict(effect)


def _cost_schema_is_closed(cost_schema: Mapping[str, Any] | None) -> bool:
    if not isinstance(cost_schema, Mapping):
        return False
    if cost_schema.get("exile_source") is not True:
        return False
    if any(cost_schema.get(flag) is not False for flag in _EXPECTED_COST_FALSE_FLAGS):
        return False
    if cost_schema.get("life_payment") not in (0, None):
        return False
    if cost_schema.get("energy_payment") not in (0, None):
        return False
    if cost_schema.get("loyalty_delta") not in (0, None):
        return False
    if cost_schema.get("source_counter_removal_cost") is not None:
        return False
    if cost_schema.get("complex_symbols") or cost_schema.get("choices") or cost_schema.get("uncompiled_costs"):
        return False
    mana = cost_schema.get("mana")
    if not isinstance(mana, Mapping):
        return False
    if set(mana) != set(MANA_COST_KEYS):
        return False
    return all(type(v) is int and v >= 0 for v in mana.values())


def dynamic_scavenge_node_capabilities(
    *,
    effects: Iterable[Mapping[str, Any]],
    target_schema: Mapping[str, Any] | None,
    mechanic_ids: Iterable[str],
    cost_schema: Mapping[str, Any] | None,
) -> tuple[str, ...]:
    """Return the trusted capability closure for one exact dynamic Scavenge node."""
    if MECHANIC not in tuple(mechanic_ids):
        return ()
    effect_tuple = tuple(effects)
    if len(effect_tuple) != 1:
        return ()
    try:
        validate_dynamic_scavenge_effect(effect_tuple[0])
    except DynamicScavengeError:
        return ()
    if not isinstance(target_schema, Mapping) or FrozenMap(target_schema) != SCAVENGE_TARGET_SCHEMA:
        return ()
    if not _cost_schema_is_closed(cost_schema):
        return ()
    return DEPENDENCIES


def dynamic_scavenge_runtime_dependencies(program: Any) -> tuple[str, ...]:
    """Return trusted runtime dependencies for a compiled dynamic Scavenge program."""
    effects = tuple(getattr(program, "effects", ()))
    if len(effects) != 1 or getattr(effects[0], "get", lambda *_: None)("op") != OPERATION:
        return ()
    if getattr(program, "active_zone", None) != ACTIVE_ZONE or getattr(program, "event", None) != "activate":
        return ()
    validate_dynamic_scavenge_effect(effects[0])
    target_schema = getattr(program, "target_schema", None)
    if not isinstance(target_schema, Mapping) or FrozenMap(target_schema) != SCAVENGE_TARGET_SCHEMA:
        return ()
    if not _cost_schema_is_closed(getattr(program, "cost_schema", None)):
        return ()
    return DEPENDENCIES


def _expected_origin_and_exile(item: Any) -> tuple[str, str]:
    context = getattr(item, "context", None) or {}
    origin = context.get("source_logical_object_id")
    source_id = getattr(item, "source_object_id", None)
    if type(origin) is not str or type(source_id) is not str or not source_id:
        raise DynamicScavengeError("Missing dynamic Scavenge payment identity")
    physical, sep, serial = origin.rpartition("@")
    if not sep or physical != source_id or _SERIAL_RE.fullmatch(serial) is None:
        raise DynamicScavengeError("Invalid dynamic Scavenge payment identity")
    return origin, f"{source_id}@{int(serial) + 1}"


def is_dynamic_scavenge_item(host: Any, item: Any) -> bool:
    """Return True iff ``item`` is an activated dynamic Scavenge stack object."""
    if getattr(item, "kind", None) != "activated_ability":
        return False
    semantic_key = getattr(item, "semantic_key", None)
    semantics = getattr(host, "semantics", None)
    if not semantic_key or semantics is None:
        return False
    program = semantics.get(semantic_key)
    if program is None:
        return False
    if program.active_zone != ACTIVE_ZONE or program.event != "activate":
        return False
    effects = tuple(getattr(program, "effects", ()))
    if len(effects) != 1:
        return False
    try:
        validate_dynamic_scavenge_effect(effects[0])
    except DynamicScavengeError:
        return False
    return True


def _public_graveyard_power(host: Any, card: Any) -> int:
    if card.zone != ACTIVE_ZONE or getattr(card, "face_down", False):
        raise DynamicScavengeError("Dynamic Scavenge LKI requires a public graveyard source")
    data = host._effective_card_data(card)
    power = exact_numeric_characteristic(card, data, "power")
    if type(power) is not int:
        raise DynamicScavengeError("Dynamic Scavenge graveyard power is not an exact integer")
    return power


def pin_dynamic_scavenge_departures(
    host: Any,
    cards: Iterable[Any],
    *,
    error_type: type[BaseException] = DynamicScavengeError,
) -> None:
    """Snapshot the source card's CDA power immediately before graveyard departure.

    CR 608.2h / 400.7j: captures the last-known power in the graveyard for the
    exact announced graveyard incarnation. Subsequent departures (including
    leaving exile) never overwrite the pinned graveyard LKI fact.
    """
    departing = {
        card.object_id: card
        for card in cards
        if card.zone == ACTIVE_ZONE
    }
    if not departing:
        return
    updates: list[tuple[Any, dict[str, Any]]] = []
    try:
        for item in host.state.stack:
            card = departing.get(item.source_object_id)
            if card is None or not is_dynamic_scavenge_item(host, item):
                continue
            origin_id, paid_exile_id = _expected_origin_and_exile(item)
            if card.logical_object_id != origin_id:
                continue
            fact = {
                "origin_identity": origin_id,
                "paid_exile_identity": paid_exile_id,
                "power": _public_graveyard_power(host, card),
            }
            existing = item.context.get(SCAVENGE_LKI_CONTEXT_KEY)
            if existing is not None:
                if (
                    not isinstance(existing, Mapping)
                    or type(existing.get("power")) is not int
                    or dict(existing) != fact
                ):
                    raise DynamicScavengeError("Conflicting dynamic Scavenge graveyard LKI")
            updates.append((item, fact))
    except (TypeError, ValueError) as exc:
        raise error_type(str(exc)) from exc
    for item, fact in updates:
        item.context[SCAVENGE_LKI_CONTEXT_KEY] = fact


def record_dynamic_scavenge_payment(
    host: Any,
    card: Any,
    *,
    error_type: type[BaseException] = DynamicScavengeError,
) -> None:
    """Bind the committed exile incarnation immediately after paying the Scavenge cost."""
    pending: list[tuple[Any, str]] = []
    try:
        for item in host.state.stack:
            if item.source_object_id != card.object_id or not is_dynamic_scavenge_item(host, item):
                continue
            origin_id, paid_exile_id = _expected_origin_and_exile(item)
            if SCAVENGE_PAID_EXILE_CONTEXT_KEY in item.context:
                if item.context[SCAVENGE_PAID_EXILE_CONTEXT_KEY] == card.logical_object_id:
                    raise DynamicScavengeError("Duplicate dynamic Scavenge exile payment")
                continue
            if card.zone != "exile" or getattr(card, "face_down", False):
                raise DynamicScavengeError("Dynamic Scavenge payment must move source face-up to exile")
            if card.logical_object_id != paid_exile_id:
                raise DynamicScavengeError("Dynamic Scavenge exile incarnation mismatch")
            fact = item.context.get(SCAVENGE_LKI_CONTEXT_KEY)
            if (
                not isinstance(fact, Mapping)
                or set(fact) != {"origin_identity", "paid_exile_identity", "power"}
                or fact["origin_identity"] != origin_id
                or fact["paid_exile_identity"] != paid_exile_id
                or type(fact["power"]) is not int
            ):
                raise DynamicScavengeError("Dynamic Scavenge payment lacks graveyard LKI snapshot")
            pending.append((item, card.logical_object_id))
        if len(pending) > 1:
            raise DynamicScavengeError("Ambiguous dynamic Scavenge exile payment")
    except (TypeError, ValueError) as exc:
        raise error_type(str(exc)) from exc
    if pending:
        item, paid_id = pending[0]
        item.context[SCAVENGE_PAID_EXILE_CONTEXT_KEY] = paid_id


def dynamic_scavenge_power(host: Any, item: Any) -> int:
    """Read the pinned graveyard LKI power (CR 608.2h). Never reads live exile/GY power."""
    del host
    origin_id, paid_exile_id = _expected_origin_and_exile(item)
    context = getattr(item, "context", None) or {}
    paid = context.get(SCAVENGE_PAID_EXILE_CONTEXT_KEY)
    if type(paid) is not str or paid != paid_exile_id:
        raise DynamicScavengeError("Missing or inconsistent dynamic Scavenge exile payment")
    fact = context.get(SCAVENGE_LKI_CONTEXT_KEY)
    if (
        not isinstance(fact, Mapping)
        or set(fact) != {"origin_identity", "paid_exile_identity", "power"}
        or fact["origin_identity"] != origin_id
        or fact["paid_exile_identity"] != paid_exile_id
        or type(fact["power"]) is not int
    ):
        raise DynamicScavengeError("Missing or invalid dynamic Scavenge graveyard LKI power")
    return fact["power"]


def _extract_target_binding(raw_target: Any, context: Mapping[str, Any]) -> tuple[str, str | None]:
    if isinstance(raw_target, str) and raw_target:
        expected = context.get("target_logical_object_id")
        if expected is None:
            by_ref = context.get("target_logical_object_ids")
            if isinstance(by_ref, Mapping):
                expected = by_ref.get(raw_target)
        return raw_target, expected if isinstance(expected, str) and expected else None
    if isinstance(raw_target, Mapping):
        ref = raw_target.get("ref") or raw_target.get("card") or raw_target.get("object_ref")
        expected = raw_target.get("logical_object_id") or raw_target.get("identity")
        if isinstance(ref, str) and ref:
            return ref, expected if isinstance(expected, str) and expected else None
    raise DynamicScavengeError("Dynamic Scavenge target binding is malformed")


def resolve_dynamic_scavenge_target_ref(host: Any, item: Any) -> str | None:
    """Revalidate the single creature target (CR 115.1 / 400.7 / 608.2b)."""
    targets = getattr(item, "targets", ()) or ()
    if len(targets) != 1:
        raise DynamicScavengeError("Dynamic Scavenge requires exactly one target")
    context = getattr(item, "context", None) or {}
    target_ref, expected_logical = _extract_target_binding(targets[0], context)
    target_card = next(
        (card for card in host.state.cards.values() if card.ref == target_ref),
        None,
    )
    if target_card is None:
        return None
    if target_card.zone != "battlefield" or getattr(target_card, "phased_out", False):
        return None
    if expected_logical is not None and target_card.logical_object_id != expected_logical:
        return None
    data = host._effective_card_data(target_card)
    types_set = type_parts(str(data.get("type_line") or ""))[0]
    if "creature" not in types_set:
        return None
    return target_card.ref


def bind_dynamic_scavenge_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    """Adapter matching ``semantic_runtime.dispatch_extensions._BINDERS``.

    Returns a canonical ``place_counters`` payload bound with the target ref,
    source ref (via ``state.cards[item.source_object_id].ref``), and clamped
    nonnegative graveyard LKI power. Returns ``None`` if ``raw_effect`` does not
    belong to this op or if the target is no longer legal (CR 608.2b).
    """
    if not isinstance(raw_effect, Mapping) or raw_effect.get("op") != OPERATION:
        return None
    validate_dynamic_scavenge_effect(raw_effect)
    if not is_dynamic_scavenge_item(host, item):
        raise DynamicScavengeError("dynamic Scavenge effect requires a dynamic Scavenge stack item")
    target_ref = resolve_dynamic_scavenge_target_ref(host, item)
    if target_ref is None:
        return None
    source_id = getattr(item, "source_object_id", None)
    source_card = host.state.cards.get(source_id) if isinstance(source_id, str) else None
    if source_card is None:
        raise DynamicScavengeError("Missing dynamic Scavenge source object record")
    amount = max(0, dynamic_scavenge_power(host, item))
    return {
        "op": "place_counters",
        "card": target_ref,
        "counter": SCAVENGE_COUNTER_NAME,
        "amount": amount,
        "source": source_card.ref,
    }


__all__ = [
    "ACTIVE_ZONE",
    "AMOUNT_SOURCE",
    "CORE_MECHANICS",
    "DEPENDENCIES",
    "HANDLER_ID",
    "MECHANIC",
    "OPERATION",
    "OPS",
    "SCAVENGE_COUNTER_NAME",
    "SCAVENGE_LKI_CONTEXT_KEY",
    "SCAVENGE_PAID_EXILE_CONTEXT_KEY",
    "SCAVENGE_TARGET_SCHEMA",
    "SCHEMA_VERSION",
    "TEMPLATE_ID",
    "DynamicScavengeError",
    "DynamicScavengeSpec",
    "bind_dynamic_scavenge_effect",
    "dynamic_scavenge_effect",
    "dynamic_scavenge_node_capabilities",
    "dynamic_scavenge_runtime_dependencies",
    "dynamic_scavenge_power",
    "is_dynamic_scavenge_item",
    "match_scavenge_cost",
    "pin_dynamic_scavenge_departures",
    "record_dynamic_scavenge_payment",
    "resolve_dynamic_scavenge_target_ref",
    "validate_dynamic_scavenge_effect",
]
