from __future__ import annotations

"""Typed ordinary fixed Flashback casting and stack departure."""

from collections.abc import Callable
from dataclasses import dataclass, replace
import hashlib
import re
from typing import Any, Iterable, Mapping

from .additional_cost_vocabulary import SACRIFICE_ONE_COST
from .card_programs.admission import REQUIRES_COMPLETE_CARD_PROGRAM_FIELD
from .model import CardInstance
from .object_predicate import ObjectQuerySpec
from .replacement.immutable import FrozenMap, thaw_value
from .replacement.model import ReplacementClass, ReplacementEffect
from .replacement.operations import SetField
from .rules.casting_additional_cost_groups import FixedLifePaymentAdditionalCost
from .rules.casting_additional_costs import FixedZoneChangeAdditionalCost
from .rules.keyword_meta import (
    GrantedKeywordVariableSpec,
    KeywordMetaError,
    evaluate_granted_keyword_variable,
)
from .rules.tap_additional_cost import (
    COLOR_TAP_ADDITIONAL_COST_CAPABILITY,
    MULTI_COLOR_TAP_SCHEMA_VERSION,
    TAP_ADDITIONAL_COST_CAPABILITY,
    FixedTapAdditionalCost,
)
from .util import mana_cost_to_vector, stable_json


FLASHBACK_CAPABILITY_ID = "casting.flashback.fixed_mana"
COMMANDER_FLASHBACK_CAPABILITY_ID = "casting.flashback.owned_commander_reduction"
COMMANDER_FLASHBACK_HANDLER_ID = "casting.flashback.owned-commander-reduction.v1"
COMMANDER_FLASHBACK_TEMPLATE_ID = "owned-commander-reduced-flashback-v1"
GRANTED_VARIABLE_FLASHBACK_CAPABILITY_ID = "casting.flashback.granted_variable"
SACRIFICE_FLASHBACK_CAPABILITY_ID = "casting.flashback.fixed_creature_sacrifice"
SACRIFICE_FLASHBACK_HANDLER_ID = "casting.flashback.fixed-creature-sacrifice.v1"
TAP_FLASHBACK_HANDLER_ID = "casting.flashback.fixed-tap-creatures.v1"
TAP_FLASHBACK_CAPABILITIES = (
    FLASHBACK_CAPABILITY_ID,
    TAP_ADDITIONAL_COST_CAPABILITY,
    COLOR_TAP_ADDITIONAL_COST_CAPABILITY,
)
FLASHBACK_CAST_ANNOTATION = "cast_via_flashback"
FLASHBACK_CAST_OPTION_ID = "flashback"
FLASHBACK_HANDLER_ID = "casting.flashback.fixed-mana.v1"
FLASHBACK_MECHANIC_ID = "flashback"
FLASHBACK_RUNTIME_EVENT = "cast.cost"
_ABILITY_ID = re.compile(r"^ab[1-9][0-9]*$")
_ORDINARY_COST = r"(?:\{(?:0|[1-9]\d*|[WUBRGC])\})+"
_FIXED_FLASHBACK = re.compile(
    rf"^Flashback(?:\s+(?P<mana_only>{_ORDINARY_COST})"
    r"(?P<commander>\. This spell costs \{X\} less to cast this way, where X is the greatest "
    r"mana value of a commander you own on the battlefield or in the command zone)?|"
    rf"[—–]\s*(?P<mana_life>{_ORDINARY_COST}),\s*"
    r"Pay (?P<life>[1-9]\d*) life)"
    r"\.?(?:\s+\(.*\))?\.?$",
    re.IGNORECASE,
)
_THREE_CREATURE_FLASHBACK = re.compile(
    r"^Flashback[—–]\s*Sacrifice three creatures\.?(?:\s+\(.*\))?\.?$", re.IGNORECASE
)
_THREE_WHITE_TAP_FLASHBACK = re.compile(
    r"^Flashback[—–]\s*Tap three untapped white creatures you control\.?(?:\s+\(.*\))?\.?$", re.IGNORECASE
)
_MANA_FIELDS = ("GENERIC", "W", "U", "B", "R", "G", "C")
_GRANTED_MANA_COST = re.compile(
    r"^(?:\{(?:0|[1-9]\d*|[WUBRGCX]|[WUBRG]/[WUBRG]|2/[WUBRG]|[WUBRG]/P|[WUBRG]/[WUBRG]/P|S)\})+$",
    re.IGNORECASE,
)


class FlashbackError(ValueError):
    """A Flashback descriptor or designation is malformed."""


@dataclass(frozen=True, slots=True)
class FixedManaFlashbackSpec:
    ability_id: str
    line_index: int
    oracle_line: str
    cost_text: str
    mana_cost: FrozenMap
    life_payment: int | None = None
    schema_version: int = 1
    owned_commander_reduction: bool = False

    def __post_init__(self) -> None:
        if type(self.schema_version) is not int or self.schema_version != 1:
            raise FlashbackError("Unsupported fixed-mana Flashback schema version")
        if (
            type(self.ability_id) is not str
            or _ABILITY_ID.fullmatch(self.ability_id) is None
        ):
            raise FlashbackError("Flashback ability ID must be abN")
        if type(self.line_index) is not int or self.line_index < 0:
            raise FlashbackError("Flashback line index must be nonnegative")
        if self.ability_id != f"ab{self.line_index + 1}":
            raise FlashbackError("Flashback ability ID does not match its source line")
        if type(self.oracle_line) is not str or not self.oracle_line:
            raise FlashbackError("Flashback Oracle line is required")
        oracle_match = _FIXED_FLASHBACK.fullmatch(self.oracle_line.strip())
        if oracle_match is None:
            raise FlashbackError("Flashback Oracle line is outside the closed grammar")
        if self.owned_commander_reduction is not bool(oracle_match.group("commander")):
            raise FlashbackError("Flashback reduction does not match its Oracle line")
        if (
            type(self.cost_text) is not str
            or re.fullmatch(_ORDINARY_COST, self.cost_text) is None
        ):
            raise FlashbackError("Flashback cost must use fixed ordinary mana")
        matched_cost = oracle_match.group("mana_only") or oracle_match.group(
            "mana_life"
        )
        if matched_cost.upper() != self.cost_text:
            raise FlashbackError("Flashback cost does not match its Oracle line")
        matched_life = (
            int(oracle_match.group("life")) if oracle_match.group("life") else None
        )
        if self.life_payment != matched_life or (
            self.life_payment is not None
            and (type(self.life_payment) is not int or self.life_payment <= 0)
        ):
            raise FlashbackError("Flashback life payment does not match its Oracle line")
        if not isinstance(self.mana_cost, FrozenMap):
            if not isinstance(self.mana_cost, Mapping):
                raise FlashbackError("Flashback mana cost must be an object")
            object.__setattr__(self, "mana_cost", FrozenMap(self.mana_cost))
        mana = thaw_value(self.mana_cost)
        expected, complex_symbols = mana_cost_to_vector(self.cost_text)
        if (
            set(mana) != set(_MANA_FIELDS)
            or any(type(value) is not int or value < 0 for value in mana.values())
            or complex_symbols
            or mana != expected
        ):
            raise FlashbackError("Flashback mana vector does not match its cost")

    @property
    def fingerprint(self) -> str:
        return hashlib.sha256(stable_json(self.to_dict()).encode()).hexdigest()

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> "FixedManaFlashbackSpec":
        expected = {
            "schema_version",
            "ability_id",
            "line_index",
            "oracle_line",
            "cost_text",
            "mana_cost",
            "life_payment",
        }
        if isinstance(value, Mapping) and value.get("owned_commander_reduction") is True:
            expected.add("owned_commander_reduction")
        if not isinstance(value, Mapping) or set(value) != expected:
            raise FlashbackError("Fixed-mana Flashback descriptors have a closed schema")
        mana_cost = value["mana_cost"]
        if not isinstance(mana_cost, Mapping):
            raise FlashbackError("Flashback mana cost must be an object")
        return cls(
            ability_id=value["ability_id"],
            line_index=value["line_index"],
            oracle_line=value["oracle_line"],
            cost_text=value["cost_text"],
            mana_cost=FrozenMap(mana_cost),
            life_payment=value["life_payment"],
            schema_version=value["schema_version"],
            owned_commander_reduction=value.get("owned_commander_reduction", False),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "ability_id": self.ability_id,
            "line_index": self.line_index,
            "oracle_line": self.oracle_line,
            "cost_text": self.cost_text,
            "mana_cost": thaw_value(self.mana_cost),
            "life_payment": self.life_payment,
            **({"owned_commander_reduction": True} if self.owned_commander_reduction else {}),
        }

    def cast_cost_option(self) -> dict[str, Any]:
        option = {
            "id": FLASHBACK_CAST_OPTION_ID,
            "kind": "alternate",
            "label": (
                f"Flashback {self.cost_text}"
                if self.life_payment is None
                else f"Flashback—{self.cost_text}, Pay {self.life_payment} life"
            ),
            "requirements": thaw_value(self.mana_cost),
            "flashback_fingerprint": self.fingerprint,
            "source_zone": "graveyard",
            "x_value_policy": "zero",
        }
        if self.owned_commander_reduction:
            option["_flashback_owned_commander_reduction"] = True
        if self.life_payment is not None:
            option["_additional_option_costs"] = [
                FixedLifePaymentAdditionalCost(
                    self.life_payment
                ).to_descriptor()
            ]
        return option


@dataclass(frozen=True, slots=True)
class FixedSacrificeFlashbackSpec:
    """Three distinct controlled creatures replace the spell’s printed mana cost."""

    ability_id: str
    line_index: int
    oracle_line: str

    def __post_init__(self) -> None:
        if (type(self.line_index) is not int or self.line_index < 0
                or self.ability_id != f"ab{self.line_index + 1}"
                or not isinstance(self.oracle_line, str)
                or _THREE_CREATURE_FLASHBACK.fullmatch(self.oracle_line.strip()) is None):
            raise FlashbackError("Unsupported source for three-creature Flashback")

    def to_dict(self) -> dict[str, Any]:
        return {"schema_version": 1, "ability_id": self.ability_id,
                "line_index": self.line_index, "oracle_line": self.oracle_line}

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> "FixedSacrificeFlashbackSpec":
        if (not isinstance(value, Mapping)
                or set(value) != {"schema_version", "ability_id", "line_index", "oracle_line"}
                or type(value["schema_version"]) is not int or value["schema_version"] != 1):
            raise FlashbackError("Three-creature Flashback descriptors have a closed schema")
        return cls(value["ability_id"], value["line_index"], value["oracle_line"])

    @property
    def fingerprint(self) -> str:
        return hashlib.sha256(stable_json(self.to_dict()).encode()).hexdigest()

    def cast_cost_option(self) -> dict[str, Any]:
        price = FixedZoneChangeAdditionalCost(
            operation=SACRIFICE_ONE_COST, choice_field="sacrifice_cards", count=3,
            predicate=ObjectQuerySpec(zones=("battlefield",), controller="$actor",
                                      known_to_actor=True, types_all=("creature",)),
        )
        return {
            "id": FLASHBACK_CAST_OPTION_ID,
            "kind": "alternate",
            "label": "Flashback—Sacrifice three creatures",
            "requirements": dict.fromkeys(_MANA_FIELDS, 0),
            "flashback_fingerprint": self.fingerprint,
            "source_zone": "graveyard",
            "x_value_policy": "zero",
            "_additional_option_costs": [price.to_descriptor()],
        }


def compile_fixed_sacrifice_flashback(
    *, material_line: str, oracle_line: str, line_index: int,
) -> FixedSacrificeFlashbackSpec | None:
    if _THREE_CREATURE_FLASHBACK.fullmatch(material_line.strip()) is None:
        return None
    return FixedSacrificeFlashbackSpec(f"ab{line_index + 1}", line_index, oracle_line)


@dataclass(frozen=True, slots=True)
class FixedTapFlashbackSpec:
    """Three distinct untapped white controlled creatures replace the spell's mana cost."""

    ability_id: str
    line_index: int
    oracle_line: str

    def __post_init__(self) -> None:
        if (type(self.line_index) is not int or self.line_index < 0
                or self.ability_id != f"ab{self.line_index + 1}"
                or not isinstance(self.oracle_line, str)
                or _THREE_WHITE_TAP_FLASHBACK.fullmatch(self.oracle_line.strip()) is None):
            raise FlashbackError("Unsupported source for three-white-creature tap Flashback")

    def to_dict(self) -> dict[str, Any]:
        return {"schema_version": 1, "ability_id": self.ability_id,
                "line_index": self.line_index, "oracle_line": self.oracle_line}

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> "FixedTapFlashbackSpec":
        if (not isinstance(value, Mapping)
                or set(value) != {"schema_version", "ability_id", "line_index", "oracle_line"}
                or type(value["schema_version"]) is not int or value["schema_version"] != 1):
            raise FlashbackError("Tap Flashback descriptors have a closed schema")
        return cls(value["ability_id"], value["line_index"], value["oracle_line"])

    @property
    def fingerprint(self) -> str:
        return hashlib.sha256(stable_json(self.to_dict()).encode()).hexdigest()

    def cast_cost_option(self) -> dict[str, Any]:
        price = FixedTapAdditionalCost(
            count=3,
            permanent_types=("creature",),
            schema_version=MULTI_COLOR_TAP_SCHEMA_VERSION,
            colors_all=("W",),
        )
        return {
            "id": FLASHBACK_CAST_OPTION_ID,
            "kind": "alternate",
            "label": "Flashback—Tap three untapped white creatures you control",
            "requirements": dict.fromkeys(_MANA_FIELDS, 0),
            "flashback_fingerprint": self.fingerprint,
            "source_zone": "graveyard",
            "x_value_policy": "zero",
            "_additional_option_costs": [price.to_descriptor()],
        }


def compile_fixed_tap_flashback(
    *, material_line: str, oracle_line: str, line_index: int,
) -> FixedTapFlashbackSpec | None:
    if _THREE_WHITE_TAP_FLASHBACK.fullmatch(material_line.strip()) is None:
        return None
    return FixedTapFlashbackSpec(f"ab{line_index + 1}", line_index, oracle_line)


def compile_fixed_mana_flashback(
    *,
    material_line: str,
    oracle_line: str,
    line_index: int,
) -> FixedManaFlashbackSpec | None:
    match = _FIXED_FLASHBACK.fullmatch(material_line.strip())
    if match is None:
        return None
    cost_text = (match.group("mana_only") or match.group("mana_life")).upper()
    mana, complex_symbols = mana_cost_to_vector(cost_text)
    if complex_symbols:
        return None
    return FixedManaFlashbackSpec(
        ability_id=f"ab{line_index + 1}",
        line_index=line_index,
        oracle_line=oracle_line,
        cost_text=cost_text,
        mana_cost=FrozenMap(mana),
        life_payment=(int(match.group("life")) if match.group("life") else None),
        owned_commander_reduction=bool(match.group("commander")),
    )


def flashback_handler_descriptor(
    spec: FixedManaFlashbackSpec | FixedSacrificeFlashbackSpec | FixedTapFlashbackSpec,
) -> dict[str, Any]:
    handler_id = (
        SACRIFICE_FLASHBACK_HANDLER_ID
        if isinstance(spec, FixedSacrificeFlashbackSpec)
        else TAP_FLASHBACK_HANDLER_ID
        if isinstance(spec, FixedTapFlashbackSpec)
        else COMMANDER_FLASHBACK_HANDLER_ID
        if spec.owned_commander_reduction
        else FLASHBACK_HANDLER_ID
    )
    return {
        "handler_id": handler_id,
        "schema_version": 1,
        "event": FLASHBACK_RUNTIME_EVENT,
        REQUIRES_COMPLETE_CARD_PROGRAM_FIELD: True,
        "flashback": spec.to_dict(),
    }


def flashed_back_leave_replacement(card: CardInstance) -> ReplacementEffect | None:
    """Return Flashback's mandatory replacement for the current stack object."""
    return paid_stack_exile_replacement(
        card, annotation=FLASHBACK_CAST_ANNOTATION, rule="flashback",
        description="exile the flashed-back spell instead",
    )


def paid_stack_exile_replacement(card, *, annotation, rule, description):

    if (
        not isinstance(card, CardInstance)
        or card.zone != "stack"
        or card.object_kind != "card"
        or card.annotations.get(annotation) is not True
    ):
        return None
    return ReplacementEffect(
        effect_id=f"rule:{rule}:{card.logical_object_id}",
        source_id=card.ref,
        event_kind="zone.change",
        replacement_class=ReplacementClass.SELF_REPLACEMENT,
        conditions={
            "origin": {"eq": "stack"},
            "destination": {"not_in": ["exile"]},
            "object_ref": {"eq": card.ref},
            "logical_object_id": {"eq": card.logical_object_id},
        },
        operations=(SetField("destination", "exile"),),
        label=f"{card.ref}: {description}",
    )


def flashed_back_subject_replacements(
    cards: Mapping[str, CardInstance],
    object_ids: Iterable[str],
) -> tuple[ReplacementEffect, ...]:
    """Collect current Flashback self-replacements for zone-move subjects."""

    return tuple(
        replacement
        for object_id in object_ids
        if (replacement := flashed_back_leave_replacement(cards.get(object_id)))
        is not None
    )


def _normalize_granted_flashback_cost(cost_text: Any) -> str:
    if type(cost_text) is not str:
        raise FlashbackError("Granted Flashback cost must be a mana cost string")
    cleaned = cost_text.strip()
    if not cleaned or _GRANTED_MANA_COST.fullmatch(cleaned) is None:
        raise FlashbackError(f"Malformed granted Flashback mana cost: {cost_text!r}")
    return cleaned.upper()


def _combine_ordinary_mana_costs(costs: Iterable[str]) -> str:
    totals = dict.fromkeys(_MANA_FIELDS, 0)
    for raw in costs:
        normalized = _normalize_granted_flashback_cost(raw)
        vector, complex_symbols = mana_cost_to_vector(normalized)
        if complex_symbols:
            raise FlashbackError(
                "Combined split-card Flashback cost requires explicit combined_cost when symbols are complex"
            )
        for field in _MANA_FIELDS:
            totals[field] += vector[field]
    parts: list[str] = []
    if totals["GENERIC"] > 0 or not any(totals[field] for field in _MANA_FIELDS if field != "GENERIC"):
        parts.append(f"{{{totals['GENERIC']}}}")
    for field in ("W", "U", "B", "R", "G", "C"):
        if totals[field] > 0:
            parts.append(f"{{{field}}}" * totals[field])
    return "".join(parts)


def granted_flashback_variable_spec(
    *,
    grant_id: str,
    evaluator: Callable[[Any], str],
    formatter: Callable[[Any], str] | None = None,
) -> GrantedKeywordVariableSpec:
    """Build a CR 702.1b live-evaluated Flashback variable spec (no caching)."""
    if type(grant_id) is not str or not grant_id.strip():
        raise FlashbackError("Granted Flashback grant_id must be a non-empty string")
    if not callable(evaluator):
        raise FlashbackError("Granted Flashback evaluator must be callable")

    def _validated_evaluator(state: Any) -> str:
        raw = evaluator(state)
        return _normalize_granted_flashback_cost(raw)

    return GrantedKeywordVariableSpec(
        keyword="Flashback",
        grant_id=grant_id.strip(),
        evaluator=_validated_evaluator,
        formatter=formatter,
    )


def _default_face_getter(state: Any) -> str | None:
    if isinstance(state, Mapping):
        value = state.get("chosen_face")
        if value is None:
            value = state.get("active_face")
        return value
    return getattr(state, "active_face", None)


def split_card_flashback_variable_spec(
    *,
    grant_id: str,
    face_costs: Mapping[str, str],
    combined_cost: str | None = None,
    face_getter: Callable[[Any], str | None] | None = None,
) -> GrantedKeywordVariableSpec:
    """Build a CR 702.1b live-evaluated Flashback spec for a split card (e.g., Fire // Ice).

    Returns the combined mana cost while no half is selected (CR 709.4) and the
    selected half's exact mana cost once a face is chosen (CR 709.3a).
    Reevaluates live on every call without caching and fails closed on unknown
    or malformed face names.
    """
    if not isinstance(face_costs, Mapping) or len(face_costs) < 2:
        raise FlashbackError("Split-card Flashback requires at least two distinct faces")
    frozen_faces: dict[str, str] = {}
    canonical_names: dict[str, str] = {}
    for raw_face, raw_cost in face_costs.items():
        if type(raw_face) is not str or not raw_face.strip():
            raise FlashbackError("Split-card face name must be a non-empty string")
        face_key = raw_face.strip().casefold()
        if face_key in frozen_faces:
            raise FlashbackError(f"Duplicate split-card face name: {raw_face!r}")
        frozen_faces[face_key] = _normalize_granted_flashback_cost(raw_cost)
        canonical_names[face_key] = raw_face.strip()
    if combined_cost is not None:
        resolved_combined = _normalize_granted_flashback_cost(combined_cost)
    else:
        resolved_combined = _combine_ordinary_mana_costs(frozen_faces.values())
    getter = _default_face_getter if face_getter is None else face_getter
    if not callable(getter):
        raise FlashbackError("Split-card face_getter must be callable")

    def _evaluate_split(state: Any) -> str:
        chosen = getter(state)
        if chosen is None:
            return resolved_combined
        if type(chosen) is not str or not chosen.strip():
            raise FlashbackError(f"Malformed split-card face selection: {chosen!r}")
        face_key = chosen.strip().casefold()
        if face_key not in frozen_faces:
            valid = ", ".join(canonical_names[k] for k in sorted(canonical_names))
            raise FlashbackError(
                f"Unknown split-card face {chosen!r}; expected one of: {valid}"
            )
        return frozen_faces[face_key]

    return granted_flashback_variable_spec(
        grant_id=grant_id,
        evaluator=_evaluate_split,
    )


def live_card_flashback_variable_spec(
    host: Any,
    seat: str,
    card: CardInstance,
    *,
    grant_id: str,
    face_getter: Callable[[Any], str | None] | None = None,
) -> GrantedKeywordVariableSpec:
    """Build a CR 702.1b Flashback spec reading live card characteristics from ``host.state``.

    Pins to the card's original ``logical_object_id`` so zone-change round-trips
    fail closed immediately, and reads the current face's printed mana cost via
    ``graveyard_printed_cast_price`` without caching.
    """
    if not isinstance(card, CardInstance):
        raise FlashbackError("Expected a CardInstance for live Flashback evaluation")
    pinned_object_id = card.object_id
    pinned_logical_id = card.logical_object_id
    getter = _default_face_getter if face_getter is None else face_getter
    if not callable(getter):
        raise FlashbackError("Live Flashback face_getter must be callable")

    def _evaluate_live(state: Any) -> str:
        from .rules.casting.face_queries import graveyard_printed_cast_price

        current_state = state if hasattr(state, "cards") else host.state
        current_card = current_state.cards.get(pinned_object_id)
        if (
            current_card is None
            or current_card.logical_object_id != pinned_logical_id
            or current_card.zone != "graveyard"
            or current_card.owner != seat
        ):
            raise FlashbackError("Granted Flashback target left the graveyard or changed incarnation")
        chosen_face = getter(state)
        if chosen_face is None:
            chosen_face = current_card.active_face
        view = (
            replace(current_card, active_face=chosen_face)
            if chosen_face is not None and chosen_face != current_card.active_face
            else current_card
        )
        price = graveyard_printed_cast_price(host, seat, view)
        if price is None:
            raise FlashbackError("Granted Flashback card currently has no legal mana cost")
        _, mana_cost = price
        return _normalize_granted_flashback_cost(mana_cost)

    return granted_flashback_variable_spec(
        grant_id=grant_id,
        evaluator=_evaluate_live,
    )


def reevaluate_granted_flashback(
    spec: GrantedKeywordVariableSpec,
    state: Any,
) -> dict[str, Any]:
    """Reevaluate a granted Flashback variable spec against live ``state`` (CR 702.1b)."""
    if not isinstance(spec, GrantedKeywordVariableSpec):
        raise FlashbackError("Expected a GrantedKeywordVariableSpec")
    if spec.keyword.strip().casefold() != FLASHBACK_MECHANIC_ID:
        raise FlashbackError(
            f"Expected a Flashback GrantedKeywordVariableSpec, got {spec.keyword!r}"
        )
    try:
        raw_cost = evaluate_granted_keyword_variable(spec, state)
    except KeywordMetaError as exc:
        raise FlashbackError(str(exc)) from exc
    cost_text = _normalize_granted_flashback_cost(raw_cost)
    if spec.formatter is not None:
        rendered = spec.formatter(raw_cost)
        if type(rendered) is not str or not rendered.strip():
            raise FlashbackError("Rendered granted Flashback parameter must be non-empty")
        keyword_text = f"{spec.keyword.strip()} {rendered.strip()}"
    else:
        keyword_text = f"{spec.keyword.strip()} {cost_text}"
    mana_cost, complex_symbols = mana_cost_to_vector(cost_text)
    return {
        "grant_id": spec.grant_id,
        "cost_text": cost_text,
        "keyword_text": keyword_text,
        "mana_cost": mana_cost,
        "complex_symbols": tuple(complex_symbols),
        "has_x": "X" in complex_symbols,
    }


def granted_flashback_cast_option(
    spec: GrantedKeywordVariableSpec,
    state: Any,
) -> dict[str, Any]:
    """Render a live uncached granted Flashback cast-cost option (CR 702.1b)."""
    evaluated = reevaluate_granted_flashback(spec, state)
    digest_payload = {
        "grant_id": evaluated["grant_id"],
        "cost_text": evaluated["cost_text"],
    }
    digest = hashlib.sha256(stable_json(digest_payload).encode()).hexdigest()
    option: dict[str, Any] = {
        "id": f"granted-flashback:{digest}",
        "kind": "alternate",
        "label": f"{evaluated['keyword_text']} (granted)",
        "requirements": evaluated["mana_cost"],
        "source_zone": "graveyard",
        "grant_id": evaluated["grant_id"],
        "cost_text": evaluated["cost_text"],
        "x_value_policy": "announced" if evaluated["has_x"] else "zero",
    }
    if evaluated["complex_symbols"]:
        option["complex_symbols"] = list(evaluated["complex_symbols"])
    return option


def validate_granted_flashback_quote(
    spec: GrantedKeywordVariableSpec,
    state: Any,
    quoted_option: Mapping[str, Any],
) -> dict[str, Any]:
    """Revalidate a previously quoted granted Flashback option against live ``state``."""
    if not isinstance(quoted_option, Mapping):
        raise FlashbackError("Quoted granted Flashback option must be a mapping")
    current = granted_flashback_cast_option(spec, state)
    if (
        quoted_option.get("id") != current["id"]
        or quoted_option.get("grant_id") != current["grant_id"]
        or quoted_option.get("cost_text") != current["cost_text"]
        or quoted_option.get("source_zone") != "graveyard"
    ):
        raise FlashbackError("Granted Flashback cost changed before commit")
    return current


__all__ = [
    "compile_fixed_mana_flashback",
    "FixedManaFlashbackSpec",
    "flashed_back_leave_replacement",
    "flashed_back_subject_replacements",
    "flashback_handler_descriptor",
    "FLASHBACK_CAPABILITY_ID",
    "COMMANDER_FLASHBACK_CAPABILITY_ID",
    "COMMANDER_FLASHBACK_HANDLER_ID",
    "COMMANDER_FLASHBACK_TEMPLATE_ID",
    "FLASHBACK_CAST_ANNOTATION",
    "FLASHBACK_CAST_OPTION_ID",
    "FLASHBACK_HANDLER_ID",
    "FLASHBACK_MECHANIC_ID",
    "FLASHBACK_RUNTIME_EVENT",
    "FlashbackError",
    "GRANTED_VARIABLE_FLASHBACK_CAPABILITY_ID",
    "granted_flashback_cast_option",
    "granted_flashback_variable_spec",
    "live_card_flashback_variable_spec",
    "reevaluate_granted_flashback",
    "split_card_flashback_variable_spec",
    "validate_granted_flashback_quote",
]
