from __future__ import annotations

"""Typed fixed-mana face-down casting method contracts.

The represented family is deliberately narrower than the aggregate mechanics:
one printed Morph, Megamorph, or Disguise ability with a fixed ordinary or
two-color hybrid mana turn-up cost. Variable, Phyrexian, snow, nonmana, copied, granted, and
other face-down methods remain outside this contract.
"""

from dataclasses import dataclass
import hashlib
import re
from typing import Any, Mapping, Protocol

from .card_programs.admission import REQUIRES_COMPLETE_CARD_PROGRAM_FIELD
from .ability_fragments import ability_fragment_to_dict
from .activation_mana_cost import ActivationManaCostOption, fixed_complex_activation_mana_options
from .keyword_abilities import normalized_effective_keywords
from .trigger_participation import WardSpec
from .util import mana_cost_to_vector, stable_json


MORPH_CAPABILITY_ID = "casting.morph.fixed_mana"
MEGAMORPH_CAPABILITY_ID = "casting.megamorph.fixed_mana"
DISGUISE_CAPABILITY_ID = "casting.disguise.fixed_mana"
MORPH_HANDLER_ID = "casting.morph.fixed-mana.v1"
MEGAMORPH_HANDLER_ID = "casting.megamorph.fixed-mana.v1"
DISGUISE_HANDLER_ID = "casting.disguise.fixed-mana.v1"
MORPH_RUNTIME_EVENT = "morph.action"
MEGAMORPH_RUNTIME_EVENT = "megamorph.action"
DISGUISE_RUNTIME_EVENT = "disguise.action"
MORPH_FACE_DOWN_ANNOTATION = "face_down_characteristics"
EFFECT_FACE_DOWN_ANNOTATION = "turned_face_down_by_effect"
MORPH_METHOD_ANNOTATION = "face_down_method"
MORPH_CAST_METHOD = "morph"
MEGAMORPH_CAST_METHOD = "megamorph"
DISGUISE_CAST_METHOD = "disguise"
FACE_DOWN_CAST_METHODS = (
    MORPH_CAST_METHOD,
    MEGAMORPH_CAST_METHOD,
    DISGUISE_CAST_METHOD,
)
FACE_DOWN_METHOD_CAPABILITY_IDS = {
    MORPH_CAST_METHOD: MORPH_CAPABILITY_ID,
    MEGAMORPH_CAST_METHOD: MEGAMORPH_CAPABILITY_ID,
    DISGUISE_CAST_METHOD: DISGUISE_CAPABILITY_ID,
}
FACE_DOWN_METHOD_HANDLER_IDS = {
    MORPH_CAST_METHOD: MORPH_HANDLER_ID,
    MEGAMORPH_CAST_METHOD: MEGAMORPH_HANDLER_ID,
    DISGUISE_CAST_METHOD: DISGUISE_HANDLER_ID,
}
FACE_DOWN_METHOD_RUNTIME_EVENTS = {
    MORPH_CAST_METHOD: MORPH_RUNTIME_EVENT,
    MEGAMORPH_CAST_METHOD: MEGAMORPH_RUNTIME_EVENT,
    DISGUISE_CAST_METHOD: DISGUISE_RUNTIME_EVENT,
}
MORPH_FACE_DOWN_LABEL = "Face-down spell"
CLOAK_CHARACTERISTIC_METHOD = "cloak"
MORPH_FACE_DOWN_VALUES: dict[str, Any] = {
    "name": "",
    "mana_cost": "",
    "mana_value": 0,
    "text": "",
    "supertypes": [],
    "card_types": ["Creature"],
    "subtypes": [],
    "colors": [],
    "abilities": [],
    "power": 2,
    "toughness": 2,
}
_FACE_DOWN_METHOD_LINE = re.compile(
    r"^(?P<method>Morph|Megamorph|Disguise)\s+"
    r"(?P<cost>(?:\{(?:0|[1-9]\d*|[WUBRGC]|[WUBRG]/[WUBRG])\})+)\.?$",
    re.IGNORECASE,
)
_MANA_FIELDS = ("GENERIC", "W", "U", "B", "R", "G", "C")


class MorphError(ValueError):
    """A represented face-down descriptor, marker, or action is malformed."""


@dataclass(frozen=True, slots=True)
class FixedManaFaceDownMethodSpec:
    requirements: tuple[int, int, int, int, int, int, int]
    method: str = MORPH_CAST_METHOD
    schema_version: int = 1
    hybrid_symbols: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if type(self.schema_version) is not int or self.schema_version not in {1, 2}:
            raise MorphError("Unsupported fixed-mana face-down schema version")
        if self.method not in FACE_DOWN_CAST_METHODS:
            raise MorphError("Unsupported fixed-mana face-down method")
        if (
            not isinstance(self.requirements, tuple)
            or len(self.requirements) != len(_MANA_FIELDS)
            or any(type(value) is not int or value < 0 for value in self.requirements)
        ):
            raise MorphError(
                "Fixed-mana face-down requirements must be seven nonnegative integers"
            )
        if (not isinstance(self.hybrid_symbols, tuple)
                or (self.schema_version == 1 and self.hybrid_symbols)
                or (self.schema_version == 2 and not self.hybrid_symbols)
                or any(type(symbol) is not str
                    or re.fullmatch(r'[WUBRG]/[WUBRG]', symbol) is None
                    or symbol[0] == symbol[2] for symbol in self.hybrid_symbols)):
            raise MorphError("Hybrid face-down costs require schema 2 and distinct canonical colors")
        if self.hybrid_symbols and not self.mana_cost_options:
            raise MorphError("Hybrid face-down cost exceeds the fixed payment option boundary")

    @classmethod
    def from_cost(
        cls,
        cost: str,
        *,
        method: str = MORPH_CAST_METHOD,
    ) -> "FixedManaFaceDownMethodSpec":
        # The generic vector parser also accepts mixed activation costs.
        # A fixed reveal descriptor must consume the entire cost.
        match = _FACE_DOWN_METHOD_LINE.fullmatch(f"{method} {cost}") if type(cost) is str else None
        if match is None or match["cost"] != cost:
            raise MorphError("Expected a complete fixed face-down mana cost")
        requirements, complex_symbols = mana_cost_to_vector(cost)
        return cls(
            tuple(int(requirements[field]) for field in _MANA_FIELDS),
            method=method,
            schema_version=2 if complex_symbols else 1,
            hybrid_symbols=tuple(str(symbol).upper() for symbol in complex_symbols),
        )

    @classmethod
    def from_dict(
        cls,
        value: Mapping[str, Any],
    ) -> "FixedManaFaceDownMethodSpec":
        if isinstance(value, Mapping) and value.get('schema_version') == 3:
            from .nonmana_morph_model import FixedNonmanaMorphSpec
            try:
                return FixedNonmanaMorphSpec.from_dict(value)
            except (KeyError, TypeError, ValueError) as exc:
                raise MorphError(str(exc)) from exc
        if not isinstance(value, Mapping) or frozenset(value) not in {
            frozenset({"schema_version", "requirements"}),
            frozenset({"schema_version", "method", "requirements"}),
            frozenset({"schema_version", "requirements", "hybrid_symbols"}),
            frozenset({"schema_version", "method", "requirements", "hybrid_symbols"}),
        }:
            raise MorphError(
                "Fixed-mana face-down descriptors have a closed shape"
            )
        requirements = value["requirements"]
        if not isinstance(requirements, Mapping) or set(requirements) != set(
            _MANA_FIELDS
        ):
            raise MorphError(
                "Fixed-mana face-down requirements have a closed shape"
            )
        symbols = value.get("hybrid_symbols", ())
        if not isinstance(symbols, (list, tuple)):
            raise MorphError("Hybrid face-down symbols must be an array")
        if ("hybrid_symbols" in value) != (value["schema_version"] == 2):
            raise MorphError("Hybrid face-down fields require schema 2")
        return cls(
            tuple(requirements[field] for field in _MANA_FIELDS),
            method=value.get("method", MORPH_CAST_METHOD),
            schema_version=value["schema_version"],
            hybrid_symbols=tuple(symbols),
        )

    @property
    def requirements_dict(self) -> dict[str, int]:
        return dict(zip(_MANA_FIELDS, self.requirements, strict=True))

    @property
    def mana_cost_options(self) -> tuple[ActivationManaCostOption, ...]:
        return fixed_complex_activation_mana_options(
            self.requirements_dict, self.hybrid_symbols,
        )

    @property
    def cost_text(self) -> str:
        parts: list[str] = []
        generic = self.requirements_dict["GENERIC"]
        if generic:
            parts.append(f"{{{generic}}}")
        for color in "WUBRGC":
            parts.extend(f"{{{color}}}" for _ in range(self.requirements_dict[color]))
        parts.extend(f"{{{symbol}}}" for symbol in self.hybrid_symbols)
        return "".join(parts) or "{0}"

    @property
    def fingerprint(self) -> str:
        return hashlib.sha256(stable_json(self.to_dict()).encode("utf-8")).hexdigest()

    def to_dict(self) -> dict[str, Any]:
        result = {
            "schema_version": self.schema_version,
            "requirements": self.requirements_dict,
        }
        if self.method != MORPH_CAST_METHOD:
            result["method"] = self.method
        if self.schema_version == 2:
            result["hybrid_symbols"] = list(self.hybrid_symbols)
        return result


FixedManaMorphSpec = FixedManaFaceDownMethodSpec


def compile_fixed_mana_face_down_method(
    material_line: str,
) -> FixedManaFaceDownMethodSpec | None:
    match = _FACE_DOWN_METHOD_LINE.fullmatch(material_line.strip())
    if match is None:
        return None
    method = match.group("method").casefold()
    try:
        return FixedManaFaceDownMethodSpec.from_cost(
            match.group("cost"),
            method=method,
        )
    except MorphError:
        return None


def compile_fixed_mana_morph(
    material_line: str,
) -> FixedManaFaceDownMethodSpec | None:
    spec = compile_fixed_mana_face_down_method(material_line)
    return spec if spec is not None and spec.method == MORPH_CAST_METHOD else None


def face_down_method_handler_descriptor(
    spec: FixedManaFaceDownMethodSpec,
) -> dict[str, Any]:
    from .nonmana_morph_model import FixedNonmanaMorphSpec, NONMANA_MORPH_HANDLER
    payload_field = (
        "morph"
        if spec.method == MORPH_CAST_METHOD
        else "face_down_method"
    )
    return {
        "handler_id": NONMANA_MORPH_HANDLER if isinstance(spec, FixedNonmanaMorphSpec)
            else FACE_DOWN_METHOD_HANDLER_IDS[spec.method],
        "schema_version": 1,
        "event": FACE_DOWN_METHOD_RUNTIME_EVENTS[spec.method],
        REQUIRES_COMPLETE_CARD_PROGRAM_FIELD: True,
        payload_field: spec.to_dict(),
    }


def morph_handler_descriptor(
    spec: FixedManaFaceDownMethodSpec,
) -> dict[str, Any]:
    return face_down_method_handler_descriptor(spec)


def face_down_characteristics(
    method: str,
) -> dict[str, Any]:
    if method not in FACE_DOWN_CAST_METHODS and method != CLOAK_CHARACTERISTIC_METHOD:
        raise MorphError("Unsupported face-down characteristic method")
    values = {
        key: list(value) if isinstance(value, list) else value
        for key, value in MORPH_FACE_DOWN_VALUES.items()
    }
    if method in {DISGUISE_CAST_METHOD, CLOAK_CHARACTERISTIC_METHOD}:
        values["abilities"] = ["Ward {2}"]
        values["ability_fragments"] = [
            ability_fragment_to_dict(WardSpec(generic_cost=2))
        ]
    return values


def morph_face_down_annotation(
    spec: FixedManaFaceDownMethodSpec,
) -> dict[str, Any]:
    return {
        "schema_version": 1,
        "kind": spec.method,
        "spec_fingerprint": spec.fingerprint,
    }


def physical_face_down_record(host, card):
    """Bind printed queries to a physical card, never its copiable identity."""
    identity = card.oracle_id
    if (card.is_token is not False or card.object_kind != "card"
            or type(identity) is not str or not identity.strip()):
        return None
    try:
        record = host.card_db.by_oracle_id(identity)
    except KeyError:
        return None
    record_identity = getattr(record, "oracle_id", None)
    if type(record_identity) is not str or record_identity != identity:
        return None
    if getattr(record, "layout", None) in ("transform", "modal_dfc"):
        faces = getattr(record, "faces", None)
        if (not isinstance(faces, (tuple, list)) or len(faces) != 2
                or any(not isinstance(face, Mapping) or type(face.get("name")) is not str
                       or not face["name"].strip() or face["name"] != face["name"].strip()
                       for face in faces)
                or faces[0]["name"].casefold() == faces[1]["name"].casefold()):
            return None
    return record


def validated_face_down_mask(card: Any) -> dict[str, Any]:
    """Accept only the listed layer-1b characteristics for the declared method."""
    from .manifest import CLOAK_MARKER, MANIFEST_MARKER
    from .replacement.immutable import immutable_fingerprint

    if getattr(card, "face_down", None) is not True:
        raise MorphError("Expected literal face-down status")
    annotations = getattr(card, "annotations", None)
    if not isinstance(annotations, Mapping):
        raise MorphError("Invalid face-down annotations")
    mask = annotations.get(MORPH_FACE_DOWN_ANNOTATION)
    if not isinstance(mask, Mapping):
        raise MorphError('Face-down copying requires represented status characteristics')
    markers = (CLOAK_MARKER, MANIFEST_MARKER, EFFECT_FACE_DOWN_ANNOTATION, MORPH_METHOD_ANNOTATION)
    present = [key for key in markers if key in annotations]
    if len(present) > 1:
        raise MorphError("Conflicting face-down methods")
    method = MORPH_CAST_METHOD
    if present:
        key = present[0]
        marker = annotations[key]
        if (not isinstance(marker, Mapping) or type(marker.get("schema_version")) is not int
                or marker["schema_version"] != 1):
            raise MorphError("Invalid face-down method version")
        if key == MORPH_METHOD_ANNOTATION:
            if (set(marker) != {"schema_version", "kind", "spec_fingerprint"}
                    or type(marker["kind"]) is not str or marker["kind"] not in FACE_DOWN_CAST_METHODS
                    or type(marker["spec_fingerprint"]) is not str or not re.fullmatch(r"[0-9a-f]{64}", marker["spec_fingerprint"])):
                raise MorphError("Invalid face-down cast method")
            method = marker["kind"]
        elif set(marker) != {"schema_version"}:
            raise MorphError("Invalid face-down effect marker")
        elif key == CLOAK_MARKER:
            method = CLOAK_CHARACTERISTIC_METHOD
    elif mask == face_down_characteristics(CLOAK_CHARACTERISTIC_METHOD):
        # Prospective casts can carry just the listed mask, without the paid method.
        method = CLOAK_CHARACTERISTIC_METHOD
    expected = face_down_characteristics(method)
    try:
        matches = immutable_fingerprint(mask) == immutable_fingerprint(expected)
    except (TypeError, ValueError) as exc:
        raise MorphError("Malformed face-down characteristics") from exc
    if not matches:
        raise MorphError("Face-down characteristics disagree with the represented method")
    return expected


def public_face_down_status(card: Any) -> tuple[str, dict[str, Any]] | None:
    """Pair the cause with detached listed values, never a printed or payment record."""
    from .manifest import CLOAK_MARKER, MANIFEST_MARKER

    if getattr(card, "zone", "battlefield") not in ("battlefield", "stack"):
        return None
    try:
        values = validated_face_down_mask(card)
    except MorphError:
        return None
    for key, label in ((CLOAK_MARKER, "cloak"), (MANIFEST_MARKER, "manifest"),
                       (EFFECT_FACE_DOWN_ANNOTATION, "effect")):
        if key in card.annotations:
            return label, values
    marker = card.annotations.get(MORPH_METHOD_ANNOTATION)
    return (marker["kind"], values) if marker else None


def public_face_down_method(card: Any) -> str | None:
    status = public_face_down_status(card)
    return status[0] if status else None


def validate_retained_face_down_status(card: Any) -> None:
    """Allow historical unannotated snapshots, never partial method records."""
    from .manifest import CLOAK_MARKER, MANIFEST_MARKER

    annotations = getattr(card, "annotations", {})
    if not isinstance(annotations, Mapping) or card.face_down is not True:
        raise MorphError("Invalid retained face-down status")
    markers = (CLOAK_MARKER, MANIFEST_MARKER, EFFECT_FACE_DOWN_ANNOTATION, MORPH_METHOD_ANNOTATION)
    if any(key in annotations for key in markers) or MORPH_FACE_DOWN_ANNOTATION in annotations:
        validated_face_down_mask(card)


def validate_morph_face_down_state(
    card: Any,
    spec: FixedManaFaceDownMethodSpec,
) -> None:
    annotations = getattr(card, "annotations", None)
    if not isinstance(annotations, Mapping):
        raise MorphError("Face-down permanent is not the represented method object")
    marker = annotations.get(MORPH_METHOD_ANNOTATION)
    if getattr(card, "face_down", False) is not True or not isinstance(marker, Mapping):
        raise MorphError("Face-down permanent is not the represented method object")
    validated_face_down_mask(card)
    if marker["kind"] != spec.method or marker["spec_fingerprint"] != spec.fingerprint:
        raise MorphError("Face-down permanent is not the represented method object")


def is_turned_face_down_by_effect(card: Any) -> bool:
    annotations = getattr(card, "annotations", {})
    if not isinstance(annotations, Mapping):
        raise MorphError("Invalid face-down annotations")
    if EFFECT_FACE_DOWN_ANNOTATION not in annotations:
        return False
    if not getattr(card, "face_down", False):
        raise MorphError("Effect face-down state has a closed physical representation")
    validated_face_down_mask(card)
    return True


class MorphCharacteristicHost(Protocol):
    def _effective_card_data(
        self,
        card: Any,
        *,
        ignore_face_down: bool = False,
    ) -> Mapping[str, Any]: ...


def current_face_up_has_face_down_method(
    host: MorphCharacteristicHost,
    card: Any,
    *,
    method: str,
) -> bool:
    """Use one shared effective-keyword boundary for layer-6 applicability."""

    if method not in FACE_DOWN_CAST_METHODS:
        raise MorphError("Unsupported current face-down method query")
    return method in normalized_effective_keywords(
        host,
        card,
        ignore_face_down=True,
    )


def current_face_up_has_morph(
    host: MorphCharacteristicHost,
    card: Any,
) -> bool:
    return current_face_up_has_face_down_method(
        host,
        card,
        method=MORPH_CAST_METHOD,
    )


__all__ = [
    "compile_fixed_mana_morph",
    "compile_fixed_mana_face_down_method",
    "current_face_up_has_face_down_method",
    "current_face_up_has_morph",
    "DISGUISE_CAPABILITY_ID",
    "DISGUISE_CAST_METHOD",
    "DISGUISE_HANDLER_ID",
    "DISGUISE_RUNTIME_EVENT",
    "FACE_DOWN_CAST_METHODS",
    "FACE_DOWN_METHOD_CAPABILITY_IDS",
    "FACE_DOWN_METHOD_HANDLER_IDS",
    "validated_face_down_mask",
    "FACE_DOWN_METHOD_RUNTIME_EVENTS",
    "face_down_characteristics",
    "face_down_method_handler_descriptor",
    "FixedManaFaceDownMethodSpec",
    "FixedManaMorphSpec",
    "MEGAMORPH_CAPABILITY_ID",
    "MEGAMORPH_CAST_METHOD",
    "MEGAMORPH_HANDLER_ID",
    "MEGAMORPH_RUNTIME_EVENT",
    "MORPH_CAPABILITY_ID",
    "MORPH_CAST_METHOD",
    "MORPH_FACE_DOWN_ANNOTATION",
    "MORPH_FACE_DOWN_LABEL",
    "MORPH_FACE_DOWN_VALUES",
    "MORPH_HANDLER_ID",
    "MORPH_METHOD_ANNOTATION",
    "MORPH_RUNTIME_EVENT",
    "MorphError",
    "morph_face_down_annotation",
    "morph_handler_descriptor",
    "validate_morph_face_down_state",
]
