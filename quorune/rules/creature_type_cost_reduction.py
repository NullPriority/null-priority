"""Neutral owner for self-spell cost reductions per controlled creature type.

CR 205.3m, 601.2f, 601.2h, 702.26b, 702.73a:
"This spell costs {N} less to cast for each creature type among creatures you
control. [This effect can't reduce the amount of mana this spell costs by more
than {M}.]"

Key invariants:
- Counts **distinct** canonical CR 205.3m creature subtypes across live,
  unphased battlefield permanents currently controlled by the casting player
  whose Layer-4-evaluated primary card types include ``creature``.
- Reads current derived characteristics via ``host._effective_card_data(card)``
  so Layer-4 effects (including changeling / all-creature-types definitions,
  copy effects, type-changing Auras, and face-down 2/2 overrides) are respected
  in timestamp order.
- Excludes non-creature subtypes (e.g., Equipment, Forest, Shrine), non-creature
  permanents with creature subtypes (e.g., Kindred Artifact), phased-out
  permanents, opponents' creatures, and the spell itself on the stack or in hand.
- Optional ``max_generic_reduction`` caps only this effect's contribution (never
  reducing by more than ``{M}`` even when additional taxes raise generic cost).
- Reduces only ``GENERIC`` mana requirements, floored at ``0``; colored mana
  symbols are never reduced.
- Printed self-cost-reduction abilities do not apply when the spell is cast
  face down (``face_down_method is not None``).
- Pure read-only derivation from authoritative ``GameState``: no hidden state,
  no side effects, deterministic under rollback and Game Record v3 replay.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from ..characteristic_evaluation import type_parts
from ..creature_subtypes import CREATURE_SUBTYPES
from ..replacement.immutable import thaw_value
from ..shared_creature_type_model import canonical_creature_types


HANDLER_ID = "modification.cast-cost.self-creature-type-count.v1"
SCHEMA_VERSION = 1
CAPABILITY_ID = "casting.cost.self_creature_type_reduction"
TEMPLATE_ID = "self-spell-creature-type-count-discount-v1"
EVENT = "cast.cost.modify"
ACTIVE_ZONE = "all"

RULE_REFERENCES: tuple[str, ...] = (
    "205.3m",
    "601.2f",
    "601.2h",
    "702.26b",
    "702.73a",
)

DEPENDENCIES: tuple[str, ...] = (
    "casting.cost.self_public_reduction",
)

FULL_DEPENDENCIES: tuple[str, ...] = (
    CAPABILITY_ID,
    *DEPENDENCIES,
)

MECHANICS: tuple[str, ...] = (
    "self-creature-type-cost-reduction",
    "cr-601-2f-total-cost",
    "cr-205-3m-creature-types",
)

RUNTIME_COVERAGE: tuple[str, ...] = ("self_cast_cost_reduction",)

_SPEC_KEYS: frozenset[str] = frozenset(
    {
        "schema_version",
        "generic_per_type",
        "max_generic_reduction",
    }
)

_DESCRIPTOR_KEYS: frozenset[str] = frozenset(
    {
        "handler_id",
        "schema_version",
        "event",
        "reduction",
    }
)


@dataclass(frozen=True, slots=True)
class CreatureTypeCostReductionSpec:
    """Closed contract for a generic self-cost reduction per controlled creature type."""

    generic_per_type: int
    max_generic_reduction: int | None = None
    schema_version: int = SCHEMA_VERSION

    def __post_init__(self) -> None:
        if type(self.schema_version) is not int or self.schema_version != SCHEMA_VERSION:
            raise ValueError(
                "Creature-type cost reduction requires schema_version 1"
            )
        if type(self.generic_per_type) is not int or self.generic_per_type <= 0:
            raise ValueError(
                "Creature-type cost reduction requires a positive integer generic_per_type"
            )
        if self.max_generic_reduction is not None and (
            type(self.max_generic_reduction) is not int
            or self.max_generic_reduction <= 0
        ):
            raise ValueError(
                "Creature-type cost reduction max_generic_reduction must be None or a positive integer"
            )

    def reduction_for_type_count(self, distinct_type_count: int) -> int:
        """Compute the capped generic reduction for ``distinct_type_count`` distinct types."""
        if type(distinct_type_count) is not int or distinct_type_count < 0:
            raise ValueError(
                "Distinct creature type count must be a non-negative integer"
            )
        raw = distinct_type_count * self.generic_per_type
        if self.max_generic_reduction is not None:
            return min(raw, self.max_generic_reduction)
        return raw

    def to_dict(self) -> dict[str, int | None]:
        return {
            "schema_version": self.schema_version,
            "generic_per_type": self.generic_per_type,
            "max_generic_reduction": self.max_generic_reduction,
        }

    @classmethod
    def from_dict(cls, value: Any) -> CreatureTypeCostReductionSpec:
        data = thaw_value(value)
        if not isinstance(data, Mapping) or set(data) != _SPEC_KEYS:
            raise ValueError(
                "Creature-type cost reduction spec has a closed schema"
            )
        return cls(
            generic_per_type=data["generic_per_type"],
            max_generic_reduction=data["max_generic_reduction"],
            schema_version=data["schema_version"],
        )


def build_creature_type_cost_reduction_descriptor(
    *,
    generic_per_type: int,
    max_generic_reduction: int | None = None,
) -> dict[str, Any]:
    """Build the closed static runtime descriptor for one creature-type cost reduction."""
    spec = CreatureTypeCostReductionSpec(
        generic_per_type=generic_per_type,
        max_generic_reduction=max_generic_reduction,
    )
    return {
        "handler_id": HANDLER_ID,
        "schema_version": spec.schema_version,
        "event": EVENT,
        "reduction": spec.to_dict(),
    }


def validate_creature_type_cost_reduction_descriptor(
    descriptor: Any,
) -> CreatureTypeCostReductionSpec:
    """Strictly validate one closed creature-type cost reduction descriptor."""
    data = thaw_value(descriptor)
    if not isinstance(data, Mapping) or set(data) != _DESCRIPTOR_KEYS:
        raise ValueError(
            "Creature-type cost reduction descriptor has a closed schema"
        )
    if data["handler_id"] != HANDLER_ID:
        raise ValueError("Creature-type cost reduction handler_id mismatch")
    if type(data["schema_version"]) is not int or data["schema_version"] != SCHEMA_VERSION:
        raise ValueError("Unsupported creature-type cost reduction schema_version")
    if data["event"] != EVENT:
        raise ValueError(
            f"Creature-type cost reduction descriptor must use event {EVENT}"
        )
    return CreatureTypeCostReductionSpec.from_dict(data["reduction"])


@dataclass(frozen=True, slots=True)
class CreatureTypeCostReductionStaticHandler:
    """Cast-cost component handler registered under ``cast.cost.modify``."""

    handler_id: str = HANDLER_ID
    schema_version: int = SCHEMA_VERSION
    family: str = "casting.cost.modifier.self_creature_type_count"
    event: str = EVENT
    rule_references: tuple[str, ...] = RULE_REFERENCES
    capability_dependencies: tuple[str, ...] = DEPENDENCIES

    def validate(self, descriptor: Any) -> CreatureTypeCostReductionSpec:
        return validate_creature_type_cost_reduction_descriptor(descriptor)

    def lower(
        self,
        descriptor: Any,
        context: object,
    ) -> tuple[CreatureTypeCostReductionSpec, ...]:
        del context
        return (self.validate(descriptor),)


def _selected_face_id(spell_program: Any) -> str:
    if spell_program is None:
        return "front"
    provenance = getattr(spell_program, "provenance", None)
    if isinstance(provenance, Mapping):
        face_id = str(provenance.get("face_id") or "")
        if face_id:
            return face_id
    ability_id = str(getattr(spell_program, "ability_id", "") or "")
    return ability_id.removeprefix("spell:") or "front"


def distinct_controlled_creature_types(
    host: Any,
    seat: str,
) -> frozenset[str]:
    """Return distinct canonical CR 205.3m creature subtypes among creatures ``seat`` controls.

    Uses ``host._effective_card_data(permanent)`` so all active Layer-4
    effects (changeling, copy effects, type changes, face-down overrides) are
    honored in authoritative timestamp order.
    """
    if type(seat) is not str or not seat:
        return frozenset()
    state = getattr(host, "state", None)
    if state is None:
        return frozenset()
    players = getattr(state, "players", None)
    cards = getattr(state, "cards", None)
    if not isinstance(players, Mapping) or not isinstance(cards, Mapping):
        return frozenset()
    player = players.get(seat)
    if player is None:
        return frozenset()
    zones = getattr(player, "zones", None)
    if not isinstance(zones, Mapping):
        return frozenset()
    bf_ids = zones.get("battlefield", ())
    if not bf_ids:
        return frozenset()

    effective_getter = getattr(host, "_effective_card_data", None)
    if not callable(effective_getter):
        return frozenset()
    parse_types = getattr(host, "_type_parts", None)
    if not callable(parse_types):
        parse_types = type_parts

    total_possible = len(CREATURE_SUBTYPES)
    seen: set[str] = set()
    for perm_id in bf_ids:
        permanent = cards.get(perm_id)
        if (
            permanent is None
            or getattr(permanent, "zone", None) != "battlefield"
            or getattr(permanent, "controller", None) != seat
            or getattr(permanent, "phased_out", False)
        ):
            continue
        data = effective_getter(permanent)
        if not isinstance(data, Mapping):
            continue
        raw_type_line = data.get("type_line", "")
        if type(raw_type_line) is not str or not raw_type_line:
            continue
        card_types, subtypes, _ = parse_types(raw_type_line)
        if "creature" not in card_types:
            continue
        if subtypes:
            seen.update(canonical_creature_types(list(subtypes)))
            if len(seen) >= total_possible:
                break
    return frozenset(seen)


def compiled_creature_type_cost_reduction_specs(
    host: Any,
    oracle_id: str,
    *,
    spell_program: Any,
) -> tuple[CreatureTypeCostReductionSpec, ...]:
    """Return trusted precompiled creature-type cost reduction specs for the selected face."""
    semantics = getattr(host, "semantics", None)
    is_trusted = getattr(host, "semantic_program_is_current_trusted", None)
    if semantics is None or not callable(is_trusted):
        return ()
    finder = getattr(semantics, "runtime_handler_programs_for_oracle", None)
    if not callable(finder):
        return ()

    expected_face = _selected_face_id(spell_program)
    result: list[CreatureTypeCostReductionSpec] = []
    for program in finder(
        oracle_id,
        active_zone=ACTIVE_ZONE,
        event=EVENT,
    ):
        if not is_trusted(program):
            continue
        provenance = getattr(program, "provenance", None)
        face_id = (
            str(provenance.get("face_id") or "")
            if isinstance(provenance, Mapping)
            else ""
        )
        if face_id != expected_face:
            continue
        for descriptor in getattr(program, "handlers", ()) or ():
            if (
                not isinstance(descriptor, Mapping)
                or descriptor.get("handler_id") != HANDLER_ID
            ):
                continue
            try:
                spec = validate_creature_type_cost_reduction_descriptor(descriptor)
            except (TypeError, ValueError):
                continue
            result.append(spec)
    return tuple(result)


def evaluate_creature_type_cost_reduction(
    host: Any,
    seat: str,
    spec: CreatureTypeCostReductionSpec,
) -> tuple[int, int]:
    """Return ``(generic_reduction, distinct_type_count)`` for ``seat`` under ``spec``."""
    distinct_types = distinct_controlled_creature_types(host, seat)
    count = len(distinct_types)
    return spec.reduction_for_type_count(count), count


def apply_creature_type_cost_reductions(
    host: Any,
    seat: str,
    card: Any,
    option: dict[str, Any],
    *,
    program: Any,
    face_down_method: str | None = None,
) -> int:
    """Apply trusted creature-type count generic reductions to ``option`` in place.

    - Never applies while casting face down (``face_down_method is not None``).
    - Each spec instance is capped independently by its own ``max_generic_reduction``.
    - Only reduces ``option['requirements']['GENERIC']``, floored at ``0``.
    - Colored mana requirements are never modified.
    """
    if face_down_method is not None:
        return 0
    oracle_id = getattr(card, "oracle_id", None)
    if type(oracle_id) is not str or not oracle_id:
        return 0
    specs = compiled_creature_type_cost_reduction_specs(
        host,
        oracle_id,
        spell_program=program,
    )
    if not specs:
        return 0

    requirements = option.get("requirements")
    if not isinstance(requirements, dict) or "GENERIC" not in requirements:
        return 0
    current_generic = int(requirements["GENERIC"])
    if current_generic <= 0:
        return 0

    distinct_count = 0
    total_reduction = 0
    for spec in specs:
        reduction, distinct_count = evaluate_creature_type_cost_reduction(
            host, seat, spec
        )
        total_reduction += reduction
    if total_reduction <= 0:
        return 0

    applied = min(current_generic, total_reduction)
    requirements["GENERIC"] = current_generic - applied
    option.setdefault("cost_reductions", []).append(
        {
            "kind": "self_creature_type_count",
            "count": applied,
            "distinct_types": distinct_count,
        }
    )
    return applied


def creature_type_cost_reduction_runtime_dependencies(
    program: Any,
) -> tuple[str, ...]:
    """Validate and return required capabilities for a matching static program."""
    deps = tuple(getattr(program, "capability_dependencies", ()) or ())
    handlers = tuple(getattr(program, "handlers", ()) or ())
    mentions_handler = any(
        isinstance(descriptor, Mapping)
        and descriptor.get("handler_id") == HANDLER_ID
        for descriptor in handlers
    )
    if CAPABILITY_ID not in deps and not mentions_handler:
        return ()
    if (
        getattr(program, "event", None) != EVENT
        or getattr(program, "active_zone", None) != ACTIVE_ZONE
        or getattr(program, "target_schema", None) is not None
        or getattr(program, "cost_schema", None) is not None
        or getattr(program, "effects", ())
        or len(handlers) != 1
    ):
        raise ValueError(
            "Creature-type cost reduction requires one all-zone cast.cost.modify handler"
        )
    validate_creature_type_cost_reduction_descriptor(handlers[0])
    return FULL_DEPENDENCIES


__all__ = [
    "ACTIVE_ZONE",
    "CAPABILITY_ID",
    "CreatureTypeCostReductionSpec",
    "CreatureTypeCostReductionStaticHandler",
    "DEPENDENCIES",
    "EVENT",
    "FULL_DEPENDENCIES",
    "HANDLER_ID",
    "MECHANICS",
    "RULE_REFERENCES",
    "RUNTIME_COVERAGE",
    "SCHEMA_VERSION",
    "TEMPLATE_ID",
    "apply_creature_type_cost_reductions",
    "build_creature_type_cost_reduction_descriptor",
    "compiled_creature_type_cost_reduction_specs",
    "creature_type_cost_reduction_runtime_dependencies",
    "distinct_controlled_creature_types",
    "evaluate_creature_type_cost_reduction",
    "validate_creature_type_cost_reduction_descriptor",
]
