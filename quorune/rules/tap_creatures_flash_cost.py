"""Neutral owner for instant-timing permissions paid by tapping permanents.

CR 113.6e, 118.12, 302.6, 601.2b, 601.2f, 601.2g, 601.2h, 609.4, 701.21a, 702.8a:
"You may cast this spell as though it had flash by tapping N untapped
<matching permanents> you control [with <keywords>] [in addition to paying its
other costs]."

Key invariants:
- Grants only a CastTimingPermission(timing='instant', scope='this_face') when
  paid; never grants the real Flash keyword.
- Generalized to tapping N >= 1 untapped matching permanents controlled by the
  casting player (supports permanent type union, optional creature subtypes,
  optional colors, and optional keywords).
- Summoning sickness independence (CR 302.6): tapping a controlled creature as
  part of a spell's cost ignores summoning sickness (acquired_control_turn_count).
- Fails closed on < N eligible permanents, duplicates, tapping the spell
  itself, already-tapped or phased-out permanents, non-matching characteristics,
  foreign controllers, stale logical_object_id incarnations, or forged option
  payloads.
- Atomic commit: revalidates the entire selected set before mutating any
  permanent's tap state so rejected commits leave authoritative_state_hash
  unchanged.
"""

from __future__ import annotations

from collections.abc import Mapping
from copy import deepcopy
from dataclasses import asdict, dataclass
from typing import Any

from ..card_program_faces import program_matches_face
from ..cast_timing import (
    CAST_PERMISSION_ACTIVE_ZONE,
    CAST_PERMISSION_EVENT,
    CastTimingPermission,
    cast_timing_is_legal,
)
from ..creature_subtypes import canonical_creature_subtype
from ..object_predicate import ObjectQuerySpec
from ..object_query import object_query_result, query_objects
from ..replacement.immutable import thaw_value
from ..semantic_runtime.component_registry import exact_fields
from ..semantic_runtime.context import SemanticNodeError
from ..tap_state import dispatch_tapped_cost_group, set_permanent_tapped, shared_is_tapped
from .activation_costs import FixedTapCostCandidate
from .tap_additional_cost import TAP_ADDITIONAL_COST_CAPABILITY


TAP_FLASH_CAPABILITY = "timing.cast.tap_permanents_flash"
TAP_FLASH_HANDLER = "permission.cast.tap-permanents-flash.v1"
TAP_FLASH_TEMPLATE = "tap-permanents-self-flash-v1"
TAP_FLASH_OPTION_FIELD = "tap_permanents_flash"
TAP_FLASH_CHOICE_FIELD = "tap_flash_cards"
TAP_FLASH_FAMILY = "permission.cast.tap_permanents_flash"

TAP_FLASH_DEPENDENCIES: tuple[str, ...] = (
    "timing.cast.printed_flash",
    TAP_ADDITIONAL_COST_CAPABILITY,
)
TAP_FLASH_FULL_DEPENDENCIES: tuple[str, ...] = (
    TAP_FLASH_CAPABILITY,
    *TAP_FLASH_DEPENDENCIES,
)
TAP_FLASH_RULE_REFERENCES: tuple[str, ...] = (
    "113.6e",
    "118.12",
    "302.6",
    "601.2b",
    "601.2f",
    "601.2g",
    "601.2h",
    "609.4",
    "701.21a",
    "702.8a",
)

SUPPORTED_PERMANENT_TYPES: frozenset[str] = frozenset(
    {"artifact", "battle", "creature", "enchantment", "land", "planeswalker"}
)
SUPPORTED_COLORS: frozenset[str] = frozenset({"W", "U", "B", "R", "G"})
SUPPORTED_KEYWORDS: frozenset[str] = frozenset(
    {
        "deathtouch",
        "defender",
        "double strike",
        "first strike",
        "flash",
        "flying",
        "haste",
        "hexproof",
        "indestructible",
        "lifelink",
        "menace",
        "reach",
        "shroud",
        "trample",
        "vigilance",
    }
)

_SPEC_REQUIRED_KEYS = frozenset({"schema_version", "count", "permanent_types"})
_SPEC_OPTIONAL_KEYS = frozenset({"subtypes_all", "colors_all", "keywords_all"})
_SPEC_ALLOWED_KEYS = _SPEC_REQUIRED_KEYS | _SPEC_OPTIONAL_KEYS
_PAYMENT_KEYS = frozenset({"schema_version", "spec", "objects"})
_PENDING_PAYMENT_KEYS = frozenset({"schema_version", "spec", "pending"})
_OBJECT_ID_KEYS = frozenset({"object_id", "object_ref", "logical_object_id"})
_DESCRIPTOR_KEYS = frozenset({"handler_id", "schema_version", "event", "tap_cost"})

_PLURAL_TYPE_NOUNS: dict[str, str] = {
    "artifact": "artifacts",
    "battle": "battles",
    "creature": "creatures",
    "enchantment": "enchantments",
    "land": "lands",
    "planeswalker": "planeswalkers",
}


class TapPermanentsFlashError(ValueError):
    """A tap-permanents instant-timing spec, descriptor, or payment is invalid."""


def _validate_canonical_tuple(
    value: Any,
    *,
    field_name: str,
    allowed: frozenset[str] | None = None,
    require_nonempty: bool = False,
) -> tuple[str, ...]:
    if type(value) is not tuple:
        raise TapPermanentsFlashError(f"{field_name} must be a tuple of strings")
    if require_nonempty and not value:
        raise TapPermanentsFlashError(f"{field_name} must be nonempty")
    if any(type(item) is not str or not item for item in value):
        raise TapPermanentsFlashError(f"{field_name} must contain only nonempty strings")
    if tuple(sorted(set(value))) != value:
        raise TapPermanentsFlashError(f"{field_name} must be canonical, sorted, and distinct")
    if allowed is not None and not set(value) <= allowed:
        raise TapPermanentsFlashError(f"{field_name} contains unsupported values")
    return value


@dataclass(frozen=True, slots=True)
class TapPermanentsFlashSpec:
    """Closed spec for tapping N untapped matching permanents for instant timing."""

    count: int
    permanent_types: tuple[str, ...]
    subtypes_all: tuple[str, ...] = ()
    colors_all: tuple[str, ...] = ()
    keywords_all: tuple[str, ...] = ()
    schema_version: int = 1

    def __post_init__(self) -> None:
        if type(self.schema_version) is not int or self.schema_version != 1:
            raise TapPermanentsFlashError("Unsupported tap-permanents flash schema_version")
        if type(self.count) is not int or self.count < 1:
            raise TapPermanentsFlashError("Tap-permanents flash count must be a positive integer")
        _validate_canonical_tuple(
            self.permanent_types,
            field_name="permanent_types",
            allowed=SUPPORTED_PERMANENT_TYPES,
            require_nonempty=True,
        )
        _validate_canonical_tuple(self.subtypes_all, field_name="subtypes_all")
        if self.subtypes_all:
            if self.permanent_types != ("creature",):
                raise TapPermanentsFlashError(
                    "Creature subtypes require permanent_types == ('creature',)"
                )
            for subtype in self.subtypes_all:
                if canonical_creature_subtype(subtype) != subtype:
                    raise TapPermanentsFlashError(
                        f"Non-canonical creature subtype: {subtype!r}"
                    )
        _validate_canonical_tuple(
            self.colors_all,
            field_name="colors_all",
            allowed=SUPPORTED_COLORS,
        )
        _validate_canonical_tuple(
            self.keywords_all,
            field_name="keywords_all",
            allowed=SUPPORTED_KEYWORDS,
        )

    def to_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "schema_version": self.schema_version,
            "count": self.count,
            "permanent_types": list(self.permanent_types),
        }
        if self.subtypes_all:
            payload["subtypes_all"] = list(self.subtypes_all)
        if self.colors_all:
            payload["colors_all"] = list(self.colors_all)
        if self.keywords_all:
            payload["keywords_all"] = list(self.keywords_all)
        return payload

    @classmethod
    def from_dict(cls, value: Any) -> TapPermanentsFlashSpec:
        if not isinstance(value, Mapping):
            raise TapPermanentsFlashError("Tap-permanents flash spec must be a mapping")
        raw = thaw_value(value)
        if not isinstance(raw, Mapping):
            raise TapPermanentsFlashError("Tap-permanents flash spec must be a mapping")
        keys = set(raw)
        if not _SPEC_REQUIRED_KEYS <= keys or not keys <= _SPEC_ALLOWED_KEYS:
            raise TapPermanentsFlashError("Tap-permanents flash spec fields are closed")
        raw_types = raw["permanent_types"]
        if type(raw_types) is not list:
            raise TapPermanentsFlashError("permanent_types must be a list")
        raw_subtypes = raw.get("subtypes_all")
        if raw_subtypes is not None and (type(raw_subtypes) is not list or not raw_subtypes):
            raise TapPermanentsFlashError("subtypes_all must be a nonempty list when present")
        raw_colors = raw.get("colors_all")
        if raw_colors is not None and (type(raw_colors) is not list or not raw_colors):
            raise TapPermanentsFlashError("colors_all must be a nonempty list when present")
        raw_keywords = raw.get("keywords_all")
        if raw_keywords is not None and (type(raw_keywords) is not list or not raw_keywords):
            raise TapPermanentsFlashError("keywords_all must be a nonempty list when present")
        return cls(
            count=raw["count"],
            permanent_types=tuple(raw_types),
            subtypes_all=tuple(raw_subtypes) if raw_subtypes is not None else (),
            colors_all=tuple(raw_colors) if raw_colors is not None else (),
            keywords_all=tuple(raw_keywords) if raw_keywords is not None else (),
            schema_version=raw["schema_version"],
        )

    def to_predicate(self, actor: str = "$actor") -> ObjectQuerySpec:
        return ObjectQuerySpec(
            zones=("battlefield",),
            controller=actor,
            types_any=self.permanent_types,
            subtypes_all=self.subtypes_all,
            colors_all=self.colors_all,
            keywords_all=self.keywords_all,
            tapped=False,
            known_to_actor=True,
        )

    def label(self) -> str:
        parts: list[str] = [f"Tap {self.count} untapped"]
        if self.colors_all:
            parts.append("/".join(self.colors_all))
        if self.subtypes_all:
            parts.append(" ".join(self.subtypes_all))
        if set(self.permanent_types) == SUPPORTED_PERMANENT_TYPES:
            noun = "permanent" if self.count == 1 else "permanents"
        elif len(self.permanent_types) == 1:
            base = self.permanent_types[0]
            noun = base if self.count == 1 else _PLURAL_TYPE_NOUNS[base]
        else:
            noun = " or ".join(
                t if self.count == 1 else _PLURAL_TYPE_NOUNS[t]
                for t in self.permanent_types
            )
        parts.append(f"{noun} you control")
        if self.keywords_all:
            parts.append("with " + " and ".join(self.keywords_all))
        parts.append("for instant timing")
        return " ".join(parts)


@dataclass(frozen=True, slots=True)
class TapPermanentsFlashPermissionHandler:
    """Face-bound instant-timing permission whose tap cost is enforced by casting."""

    handler_id: str = TAP_FLASH_HANDLER
    schema_version: int = 1
    family: str = TAP_FLASH_FAMILY
    event: str = CAST_PERMISSION_EVENT
    rule_references: tuple[str, ...] = TAP_FLASH_RULE_REFERENCES
    capability_dependencies: tuple[str, ...] = TAP_FLASH_FULL_DEPENDENCIES

    def validate(self, descriptor: Mapping[str, Any]) -> TapPermanentsFlashSpec:
        exact_fields(descriptor, _DESCRIPTOR_KEYS, field="Tap-permanents Flash")
        if (
            descriptor["handler_id"] != self.handler_id
            or type(descriptor["schema_version"]) is not int
            or descriptor["schema_version"] != 1
            or descriptor["event"] != self.event
        ):
            raise SemanticNodeError("Tap-permanents Flash identity changed")
        try:
            return TapPermanentsFlashSpec.from_dict(descriptor["tap_cost"])
        except (TapPermanentsFlashError, TypeError, ValueError) as exc:
            raise SemanticNodeError(str(exc)) from exc

    def lower(
        self,
        descriptor: Mapping[str, Any],
        context: object,
    ) -> tuple[CastTimingPermission, ...]:
        del context
        self.validate(descriptor)
        return (CastTimingPermission(),)


def compiled_tap_permanents_flash_spec(
    host: Any,
    card: Any,
    *,
    face_name: str | None = None,
) -> TapPermanentsFlashSpec | None:
    """Read one trusted face-bound tap-permanents flash spec, never Oracle text."""
    if getattr(card, "face_down", False):
        return None
    record = host.card_record(card)
    if record is None:
        return None
    found: list[TapPermanentsFlashSpec] = []
    handler = TapPermanentsFlashPermissionHandler()
    for program in host.semantics.runtime_handler_programs_for_oracle(
        record.oracle_id,
        active_zone=CAST_PERMISSION_ACTIVE_ZONE,
        event=CAST_PERMISSION_EVENT,
    ):
        descriptors = [
            row
            for row in program.handlers
            if row.get("handler_id") == TAP_FLASH_HANDLER
        ]
        if (
            not descriptors
            or not host.semantic_program_is_current_trusted(program)
            or not program_matches_face(record, program, card, prospective_name=face_name)
        ):
            continue
        found.extend(handler.validate(row) for row in descriptors)
    if not found:
        return None
    if len(set(found)) != 1:
        raise TapPermanentsFlashError(
            "A face has conflicting tap-permanents flash permissions"
        )
    return found[0]


def tap_permanents_flash_candidates(
    host: Any,
    seat: str,
    card: Any,
    spec: TapPermanentsFlashSpec,
) -> tuple[Any, ...]:
    """Return sorted untapped eligible permanents controlled by ``seat``.

    CR 302.6: summoning sickness is intentionally ignored because tapping a
    permanent to pay a spell's cost is not activating a ``{T}`` ability on it.
    """
    if not isinstance(spec, TapPermanentsFlashSpec):
        raise TapPermanentsFlashError("Expected a TapPermanentsFlashSpec")
    player = host.state.players.get(seat)
    if player is None or not player.in_game:
        return ()
    rows = []
    source_id = getattr(card, "object_id", None)
    for oid in player.zones["battlefield"]:
        candidate = host.state.cards.get(oid)
        if candidate is None or candidate.object_id == source_id:
            continue
        if getattr(candidate, "zone", None) != "battlefield":
            continue
        if getattr(candidate, "controller", None) != seat:
            continue
        if getattr(candidate, "phased_out", False) or shared_is_tapped(candidate):
            continue
        data = host._effective_card_data(candidate)
        type_line = str(data.get("type_line") or "")
        rows.append(
            object_query_result(
                candidate,
                data,
                type_parts=host._type_parts(type_line),
                known_to_actor=True,
                attached_to_ref=None,
            )
        )
    predicate = spec.to_predicate(seat)
    matched = query_objects(rows, predicate)
    return tuple(
        host.state.cards[row.object_id]
        for row in sorted(matched, key=lambda item: item.ref)
    )


def tap_permanents_flash_permission(
    host: Any,
    actor: str,
    card: Any,
    *,
    face_name: str | None = None,
) -> tuple[CastTimingPermission, ...]:
    """Return an instant-timing permission iff ``actor`` can currently pay the tap cost."""
    spec = compiled_tap_permanents_flash_spec(host, card, face_name=face_name)
    if spec is None:
        return ()
    candidates = tap_permanents_flash_candidates(host, actor, card, spec)
    return (CastTimingPermission(),) if len(candidates) >= spec.count else ()


def tap_permanents_flash_payment_fact(
    spec: TapPermanentsFlashSpec,
    cards: tuple[Any, ...],
) -> dict[str, Any]:
    """Build the closed, incarnation-pinned payment snapshot for ``option``."""
    if not isinstance(spec, TapPermanentsFlashSpec):
        raise TapPermanentsFlashError("Expected a TapPermanentsFlashSpec")
    if len(cards) != spec.count:
        raise TapPermanentsFlashError(
            f"Tap-permanents flash requires exactly {spec.count} distinct permanents"
        )
    return {
        "schema_version": 1,
        "spec": spec.to_dict(),
        "objects": [
            asdict(
                FixedTapCostCandidate(
                    object_id=c.object_id,
                    object_ref=c.ref,
                    logical_object_id=c.logical_object_id,
                )
            )
            for c in cards
        ],
    }


def has_tap_permanents_flash_option(option: Mapping[str, Any]) -> bool:
    """Return True iff ``option`` carries a tap-permanents flash branch."""
    return isinstance(option, Mapping) and TAP_FLASH_OPTION_FIELD in option


def _resolve_validated_identities(
    source: Any,
    identities: tuple[FixedTapCostCandidate, ...],
    candidates: tuple[Any, ...],
) -> tuple[Any, ...]:
    for field_name in ("object_id", "object_ref", "logical_object_id"):
        if len({getattr(row, field_name) for row in identities}) != len(identities):
            raise TapPermanentsFlashError("Tap-permanents flash payment repeats an object")
    by_id = {card.object_id: card for card in candidates}
    source_id = getattr(source, "object_id", None)
    selected: list[Any] = []
    for identity in identities:
        card = by_id.get(identity.object_id)
        if (
            card is None
            or card.object_id == source_id
            or card.ref != identity.object_ref
            or card.logical_object_id != identity.logical_object_id
        ):
            raise TapPermanentsFlashError(
                "Tap-permanents flash permanent changed or is no longer eligible"
            )
        selected.append(card)
    return tuple(selected)


def validate_tap_permanents_flash_payment(
    host: Any,
    seat: str,
    source: Any,
    option: Mapping[str, Any],
) -> tuple[Any, ...]:
    """Fail-closed validation of a sealed tap-permanents flash payment snapshot."""
    if not isinstance(option, Mapping):
        raise TapPermanentsFlashError("Cast option must be a mapping")
    raw = option.get(TAP_FLASH_OPTION_FIELD)
    spec = compiled_tap_permanents_flash_spec(host, source)
    if raw is None:
        return ()
    if spec is None:
        raise TapPermanentsFlashError(
            "Tap-permanents flash payment has no current face declaration"
        )
    if not isinstance(raw, Mapping):
        raise TapPermanentsFlashError("Tap-permanents flash payment snapshot must be a mapping")
    unwrapped = thaw_value(raw)
    if (
        not isinstance(unwrapped, Mapping)
        or set(unwrapped) != _PAYMENT_KEYS
        or type(unwrapped["schema_version"]) is not int
        or unwrapped["schema_version"] != 1
    ):
        raise TapPermanentsFlashError("Tap-permanents flash payment snapshot is malformed")
    paid_spec = TapPermanentsFlashSpec.from_dict(unwrapped["spec"])
    if paid_spec != spec:
        raise TapPermanentsFlashError(
            "Tap-permanents flash payment spec does not match the current face"
        )
    raw_objects = unwrapped["objects"]
    if type(raw_objects) is not list or len(raw_objects) != spec.count:
        raise TapPermanentsFlashError(
            f"Tap-permanents flash payment must select exactly {spec.count} permanents"
        )
    identities: list[FixedTapCostCandidate] = []
    for row in raw_objects:
        if not isinstance(row, Mapping) or set(row) != _OBJECT_ID_KEYS:
            raise TapPermanentsFlashError("Tap-permanents flash object identity is malformed")
        try:
            identities.append(FixedTapCostCandidate(**row))
        except (TypeError, ValueError) as exc:
            raise TapPermanentsFlashError(str(exc)) from exc
    candidates = tap_permanents_flash_candidates(host, seat, source, spec)
    return _resolve_validated_identities(source, tuple(identities), candidates)


def validate_tap_permanents_flash_after_mana_payment(
    host: Any,
    seat: str,
    source: Any,
    option: Mapping[str, Any],
) -> tuple[Any, ...]:
    """Post-mana revalidation hook matching ``post_mana_checks.py``."""
    return validate_tap_permanents_flash_payment(host, seat, source, option)


def _independent_timing_legal(
    host: Any,
    seat: str,
    card: Any,
    *,
    independent_timing_legal: bool | None,
) -> bool:
    if independent_timing_legal is not None:
        return bool(independent_timing_legal)
    record = host.card_record(card)
    face = host._select_cast_face(record, card.active_face) if record is not None else None
    face_name = str(face.get("name") or "") if face else None
    type_line = str(face.get("type_line") or "") if face else (record.type_line if record else "")
    from .casting.proposal import _combined_cast_timing_permissions

    independent = _combined_cast_timing_permissions(
        host,
        seat,
        card,
        face=face,
        face_name=face_name,
        face_down=False,
        include_tap_flash=False,
    )
    return cast_timing_is_legal(host.state, seat, type_line, independent)


def tap_permanents_flash_variants(
    host: Any,
    seat: str,
    card: Any,
    options: list[dict[str, Any]] | tuple[dict[str, Any], ...],
    *,
    suppress_source_costs: bool = False,
    ignore_timing: bool = False,
    independent_timing_legal: bool | None = None,
) -> list[dict[str, Any]]:
    """Expand cast cost options with the tap-for-instant-timing branch.

    Retains ordinary options only when ``ignore_timing`` is True or independent
    timing already permits casting. Emits the paid branch only when at least
    ``spec.count`` eligible untapped permanents are currently controlled.
    """
    if suppress_source_costs:
        return list(options)
    spec = compiled_tap_permanents_flash_spec(host, card)
    if spec is None:
        return list(options)
    normal = ignore_timing or _independent_timing_legal(
        host, seat, card, independent_timing_legal=independent_timing_legal
    )
    result = [deepcopy(opt) for opt in options] if normal else []
    candidates = tap_permanents_flash_candidates(host, seat, card, spec)
    if len(candidates) < spec.count:
        return result
    legal_refs = [c.ref for c in candidates]
    choice_entry = {
        "type": "object_ref_array",
        "legal_refs": legal_refs,
        "minimum": spec.count,
        "maximum": spec.count,
        "distinct": True,
        "zone": "battlefield",
        "payment": "tap",
        "label": spec.label(),
    }
    for raw in options:
        option = deepcopy(raw)
        schema = dict(option.get("choice_schema") or {})
        schema[TAP_FLASH_CHOICE_FIELD] = dict(choice_entry)
        option.update(
            id=f"{option['id']}+tap-flash",
            kind="optional_additional",
            label=spec.label(),
            choice_schema=schema,
            **{
                TAP_FLASH_OPTION_FIELD: {
                    "schema_version": 1,
                    "spec": spec.to_dict(),
                    "pending": True,
                }
            },
        )
        result.append(option)
    return result


def finalize_tap_permanents_flash_selection(
    host: Any,
    seat: str,
    source: Any,
    option: Mapping[str, Any],
    response: Mapping[str, Any],
    *,
    hint: bool = False,
) -> dict[str, Any] | None:
    """Bind exact distinct permanent refs into a sealed payment snapshot."""
    if not has_tap_permanents_flash_option(option):
        return dict(option)
    spec = compiled_tap_permanents_flash_spec(host, source)
    if spec is None:
        return None
    raw = option.get(TAP_FLASH_OPTION_FIELD)
    if not isinstance(raw, Mapping):
        return None
    unwrapped = thaw_value(raw)
    if not isinstance(unwrapped, Mapping):
        return None
    keys = set(unwrapped)
    if keys == _PENDING_PAYMENT_KEYS:
        if (
            type(unwrapped["schema_version"]) is not int
            or unwrapped["schema_version"] != 1
            or unwrapped["pending"] is not True
        ):
            return None
        try:
            declared_spec = TapPermanentsFlashSpec.from_dict(unwrapped["spec"])
        except (TapPermanentsFlashError, TypeError, ValueError):
            return None
        if declared_spec != spec:
            return None
    elif keys == _PAYMENT_KEYS:
        try:
            selected = validate_tap_permanents_flash_payment(host, seat, source, option)
        except TapPermanentsFlashError:
            return None
        if len(selected) != spec.count:
            return None
        finalized = deepcopy(dict(option))
        if hint:
            finalized.setdefault("recommended_payment_refs", {})[TAP_FLASH_CHOICE_FIELD] = [
                c.ref for c in selected
            ]
        return finalized
    else:
        return None

    candidates = tap_permanents_flash_candidates(host, seat, source, spec)
    if len(candidates) < spec.count:
        return None
    by_ref = {c.ref: c for c in candidates}
    requested = response.get(TAP_FLASH_CHOICE_FIELD)
    if hint and requested is None:
        selected = candidates[: spec.count]
    else:
        if (
            type(requested) is not list
            or len(requested) != spec.count
            or any(type(ref) is not str for ref in requested)
            or len(set(requested)) != len(requested)
            or any(ref not in by_ref for ref in requested)
        ):
            return None
        selected = tuple(by_ref[ref] for ref in requested)

    finalized = deepcopy(dict(option))
    finalized[TAP_FLASH_OPTION_FIELD] = tap_permanents_flash_payment_fact(spec, selected)
    schema = dict(finalized.get("choice_schema") or {})
    schema[TAP_FLASH_CHOICE_FIELD] = {
        "type": "object_ref_array",
        "legal_refs": [c.ref for c in candidates],
        "minimum": spec.count,
        "maximum": spec.count,
        "distinct": True,
        "zone": "battlefield",
        "payment": "tap",
        "label": spec.label(),
    }
    finalized["choice_schema"] = schema
    if hint:
        finalized.setdefault("recommended_payment_refs", {})[TAP_FLASH_CHOICE_FIELD] = [
            c.ref for c in selected
        ]
    return finalized


def commit_tap_permanents_flash_payment(
    host: Any,
    seat: str,
    source: Any,
    option: Mapping[str, Any],
    *,
    cost_option_id: str | None = None,
) -> tuple[Any, ...]:
    """Atomically revalidate and tap the sealed permanent set for instant timing."""
    selected = validate_tap_permanents_flash_payment(host, seat, source, option)
    if not selected:
        return ()
    # Double-check none became tapped before mutating any member.
    for card in selected:
        if shared_is_tapped(card):
            raise TapPermanentsFlashError(
                f"{card.ref} is no longer available for a tap-flash cost"
            )
    reason = f"{source.printed_name} instant-timing tap cost"
    for card in selected:
        set_permanent_tapped(
            host,
            card.ref,
            actor=seat,
            tapped=True,
            reason=reason,
            log=False,
            semantic_events=False,
            card=card,
        )
        host._log(
            seat,
            "cost.tap",
            f"{seat} tapped {card.ref} to cast {source.printed_name} with instant timing.",
            {
                "spell": source.ref,
                "object": card.ref,
                "cost_option": cost_option_id or str(option.get("id") or ""),
            },
            importance=1,
            changed_objects=[card.object_id],
            changed_players=[seat],
        )
    dispatch_tapped_cost_group(host, selected, reason=reason)
    return selected


__all__ = [
    "SUPPORTED_COLORS",
    "SUPPORTED_KEYWORDS",
    "SUPPORTED_PERMANENT_TYPES",
    "TAP_FLASH_CAPABILITY",
    "TAP_FLASH_CHOICE_FIELD",
    "TAP_FLASH_DEPENDENCIES",
    "TAP_FLASH_FAMILY",
    "TAP_FLASH_FULL_DEPENDENCIES",
    "TAP_FLASH_HANDLER",
    "TAP_FLASH_OPTION_FIELD",
    "TAP_FLASH_RULE_REFERENCES",
    "TAP_FLASH_TEMPLATE",
    "TapPermanentsFlashError",
    "TapPermanentsFlashPermissionHandler",
    "TapPermanentsFlashSpec",
    "commit_tap_permanents_flash_payment",
    "compiled_tap_permanents_flash_spec",
    "finalize_tap_permanents_flash_selection",
    "has_tap_permanents_flash_option",
    "tap_permanents_flash_candidates",
    "tap_permanents_flash_payment_fact",
    "tap_permanents_flash_permission",
    "tap_permanents_flash_variants",
    "validate_tap_permanents_flash_after_mana_payment",
    "validate_tap_permanents_flash_payment",
]
