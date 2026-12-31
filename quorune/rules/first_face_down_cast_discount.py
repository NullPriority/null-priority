"""Neutral owner for static first-face-down-creature-spell-each-turn cost discounts.

CR 601.2f, 702.37a, 702.168a, 708.2, 708.4:
"The first face-down creature spell you cast each turn costs {N} less to cast."

Tracks each player's committed face-down creature spell casts per turn in
``player.stats`` (rolled back automatically with ``GameState`` snapshots and
serialized deterministically for Game Record v3 replay and state hashing).
Only applies when:
- the spell is cast face down via a recognized casting method
  (``FACE_DOWN_CAST_METHODS``: morph, megamorph, or disguise),
- the casting player has cast 0 face-down creature spells this turn (including
  casts committed before the source entered the battlefield), and
- the source remains live on the battlefield, controlled by the caster,
  face up, unphased, with a current trusted static component program.

Opponents' spells, face-up creature spells, non-cast face-down entries
(manifest / cloak), and special actions (turning a permanent face up) never
receive or consume the discount. Multiple active sources stack their generic
reductions on the first face-down creature spell (floored at ``{0}`` during
total-cost determination).
"""

from __future__ import annotations

from collections.abc import Mapping, MutableMapping
from dataclasses import dataclass
from typing import Any

from ..ability_fragments import StaticComponentSpec, canonical_ability_fragments
from ..cast_cost_modifiers import CastCostAffectedController, PublicCastCostModifierSpec
from ..morph import FACE_DOWN_CAST_METHODS
from ..object_predicate import ObjectQuerySpec
from ..replacement.immutable import thaw_value


HANDLER_ID = "ability.static.first-face-down-cast-discount.v1"
SCHEMA_VERSION = 1
CAPABILITY_ID = "casting.cost.first_face_down_creature_reduction"
TEMPLATE_ID = "first-face-down-creature-spell-generic-discount-v1"
EVENT = "characteristics.evaluate"

FACE_DOWN_CAST_TURN_FIELD = "face_down_creature_spell_cast_turn_sequence"
FACE_DOWN_CAST_COUNT_FIELD = "face_down_creature_spell_cast_count"

RULE_REFERENCES: tuple[str, ...] = (
    "601.2f",
    "702.37a",
    "702.168a",
    "708.2",
    "708.4",
)

DEPENDENCIES: tuple[str, ...] = (
    "casting.cost.static_face_down_creature_reduction",
    "casting.cost.modifier.fixed_query",
)

FULL_DEPENDENCIES: tuple[str, ...] = (
    CAPABILITY_ID,
    *DEPENDENCIES,
)

MECHANICS: tuple[str, ...] = (
    "first-face-down-cast-discount",
    "cr-601-2f-total-cost",
    "cr-708-face-down-spells",
)

_DESCRIPTOR_KEYS: frozenset[str] = frozenset(
    {
        "handler_id",
        "schema_version",
        "event",
        "generic_reduction",
    }
)

_SPEC_KEYS: frozenset[str] = frozenset(
    {
        "schema_version",
        "generic_reduction",
    }
)


@dataclass(frozen=True, slots=True)
class FirstFaceDownCastDiscountSpec:
    """Closed contract for a generic reduction on the first face-down creature spell each turn."""

    generic_reduction: int
    schema_version: int = SCHEMA_VERSION

    def __post_init__(self) -> None:
        if type(self.schema_version) is not int or self.schema_version != SCHEMA_VERSION:
            raise ValueError(
                "First face-down cast discount requires schema_version 1"
            )
        if type(self.generic_reduction) is not int or self.generic_reduction <= 0:
            raise ValueError(
                "First face-down cast discount requires a positive integer generic_reduction"
            )

    def to_dict(self) -> dict[str, int]:
        return {
            "schema_version": self.schema_version,
            "generic_reduction": self.generic_reduction,
        }

    @classmethod
    def from_dict(cls, value: Any) -> FirstFaceDownCastDiscountSpec:
        data = thaw_value(value)
        if not isinstance(data, Mapping) or set(data) != _SPEC_KEYS:
            raise ValueError(
                "First face-down cast discount spec has a closed schema"
            )
        return cls(
            generic_reduction=data["generic_reduction"],
            schema_version=data["schema_version"],
        )


def build_first_face_down_cast_discount_descriptor(
    *,
    generic_reduction: int,
) -> dict[str, Any]:
    """Build the closed static runtime descriptor for one generic discount amount."""
    spec = FirstFaceDownCastDiscountSpec(generic_reduction=generic_reduction)
    return {
        "handler_id": HANDLER_ID,
        "schema_version": spec.schema_version,
        "event": EVENT,
        "generic_reduction": spec.generic_reduction,
    }


def validate_first_face_down_cast_discount_descriptor(
    descriptor: Any,
) -> FirstFaceDownCastDiscountSpec:
    """Strictly validate one closed static discount descriptor."""
    data = thaw_value(descriptor)
    if not isinstance(data, Mapping) or set(data) != _DESCRIPTOR_KEYS:
        raise ValueError(
            "First face-down cast discount descriptor has a closed schema"
        )
    if data["handler_id"] != HANDLER_ID:
        raise ValueError("First face-down cast discount handler_id mismatch")
    if type(data["schema_version"]) is not int or data["schema_version"] != SCHEMA_VERSION:
        raise ValueError("Unsupported first face-down cast discount schema_version")
    if data["event"] != EVENT:
        raise ValueError(
            f"First face-down cast discount descriptor must use event {EVENT}"
        )
    return FirstFaceDownCastDiscountSpec(
        generic_reduction=data["generic_reduction"],
        schema_version=data["schema_version"],
    )


@dataclass(frozen=True, slots=True)
class FirstFaceDownCastDiscountStaticHandler:
    """Static component handler registered under ``characteristics.evaluate``."""

    handler_id: str = HANDLER_ID
    schema_version: int = SCHEMA_VERSION
    family: str = "ability.static.first_face_down_cast_discount"
    event: str = EVENT
    rule_references: tuple[str, ...] = RULE_REFERENCES
    capability_dependencies: tuple[str, ...] = DEPENDENCIES

    def validate(self, value: Any) -> bool:
        validate_first_face_down_cast_discount_descriptor(value)
        return True

    def lower(self, value: Any, context: Any) -> tuple[Any, ...]:
        del context
        self.validate(value)
        return ()


def _turn_cast_count_or_none(state: Any, seat: str) -> int | None:
    """Return this turn's committed face-down creature cast count, or ``None`` if corrupted."""
    players = getattr(state, "players", None)
    if not isinstance(players, Mapping):
        return None
    player = players.get(seat)
    if player is None:
        return None
    stats = getattr(player, "stats", None)
    if not isinstance(stats, Mapping):
        return None
    turn_seq = getattr(state, "turn_sequence", None)
    if type(turn_seq) is not int:
        return None
    if stats.get(FACE_DOWN_CAST_TURN_FIELD) != turn_seq:
        return 0
    count = stats.get(FACE_DOWN_CAST_COUNT_FIELD, 0)
    if type(count) is not int or count < 0:
        return None
    return count


def face_down_creature_spells_cast_this_turn(state: Any, seat: str) -> int:
    """Return how many face-down creature spells ``seat`` has cast this turn."""
    count = _turn_cast_count_or_none(state, seat)
    return count if count is not None and count > 0 else 0


def _type_line_allows_creature(type_line: str | None) -> bool:
    if type_line is None:
        return True
    if type(type_line) is not str:
        return False
    primary = type_line.casefold().split("\u2014", 1)[0].split("--", 1)[0].strip()
    if not primary:
        return True
    return "creature" in primary.split()


def record_face_down_creature_spell_cast(
    state: Any,
    seat: str,
    *,
    cast_method: object = None,
    type_line: str | None = None,
) -> int | None:
    """Record a committed face-down creature spell cast and return its 1-based ordinal.

    Called only when committing a cast (never during cost preview or legal-action
    enumeration). Ignores face-up casts, non-creature type overrides, and non-cast
    face-down entries (manifest / cloak).
    """
    if cast_method not in FACE_DOWN_CAST_METHODS:
        return None
    if not _type_line_allows_creature(type_line):
        return None
    players = getattr(state, "players", None)
    if not isinstance(players, Mapping):
        return None
    player = players.get(seat)
    if player is None:
        return None
    stats = getattr(player, "stats", None)
    if not isinstance(stats, MutableMapping):
        return None
    turn_seq = getattr(state, "turn_sequence", None)
    if type(turn_seq) is not int:
        return None
    prior = _turn_cast_count_or_none(state, seat)
    if prior is None:
        raise ValueError(
            "Corrupted turn-scoped face-down creature spell cast counter"
        )
    ordinal = prior + 1
    stats[FACE_DOWN_CAST_TURN_FIELD] = turn_seq
    stats[FACE_DOWN_CAST_COUNT_FIELD] = ordinal
    return ordinal


def _semantics_may_contain_handler(semantics: Any) -> bool:
    programs_for_handler = getattr(semantics, "programs_for_handler", None)
    if callable(programs_for_handler):
        return bool(programs_for_handler(HANDLER_ID))
    programs_for_event = getattr(semantics, "programs_for_event", None)
    if callable(programs_for_event):
        for program in programs_for_event(EVENT):
            for descriptor in getattr(program, "handlers", ()) or ():
                if (
                    isinstance(descriptor, Mapping)
                    and descriptor.get("handler_id") == HANDLER_ID
                ):
                    return True
        return False
    return True


def _source_static_discount_specs(
    host: Any,
    permanent: Any,
    *,
    semantics: Any,
) -> list[FirstFaceDownCastDiscountSpec]:
    if (
        getattr(permanent, "zone", None) != "battlefield"
        or getattr(permanent, "phased_out", False)
        or getattr(permanent, "face_down", False)
    ):
        return []
    is_trusted = getattr(host, "semantic_program_is_current_trusted", None)
    if not callable(is_trusted):
        return []

    keys_getter = getattr(host, "_effective_static_component_keys", None)
    keys: list[str] = []
    seen_keys: set[str] = set()
    if callable(keys_getter):
        for key in keys_getter(permanent):
            if type(key) is str and key not in seen_keys:
                seen_keys.add(key)
                keys.append(key)
    else:
        effective_getter = getattr(host, "_effective_card_data", None)
        if not callable(effective_getter):
            return []
        data = effective_getter(permanent)
        if not isinstance(data, Mapping):
            return []
        for fragment in canonical_ability_fragments(
            data.get("ability_fragments", ())
        ):
            if (
                isinstance(fragment, StaticComponentSpec)
                and fragment.semantic_key not in seen_keys
            ):
                seen_keys.add(fragment.semantic_key)
                keys.append(fragment.semantic_key)

    specs: list[FirstFaceDownCastDiscountSpec] = []
    for key in keys:
        program = semantics.get(key)
        if (
            program is None
            or getattr(program, "active_zone", None) != "battlefield"
            or getattr(program, "event", None) != EVENT
            or not is_trusted(program)
        ):
            continue
        for descriptor in getattr(program, "handlers", ()) or ():
            if (
                not isinstance(descriptor, Mapping)
                or descriptor.get("handler_id") != HANDLER_ID
            ):
                continue
            try:
                spec = validate_first_face_down_cast_discount_descriptor(descriptor)
            except (TypeError, ValueError):
                continue
            specs.append(spec)
    return specs


def active_first_face_down_cast_discounts(
    host: Any,
    seat: str,
    card: Any,
    *,
    cast_type_line: str | None = None,
    face_down_method: str | None = None,
) -> tuple[PublicCastCostModifierSpec, ...]:
    """Return active generic reductions for ``seat``'s first face-down creature spell this turn.

    - Strictly requires ``face_down_method in FACE_DOWN_CAST_METHODS``.
    - Returns ``()`` once ``seat`` has cast at least one face-down creature spell
      this turn (or if the turn-scoped counter is malformed).
    - Stacks across multiple active face-up unphased battlefield sources controlled
      by ``seat``; opponents' spells are never affected.
    """
    del card
    if type(seat) is not str or not seat:
        return ()
    if face_down_method not in FACE_DOWN_CAST_METHODS:
        return ()
    if cast_type_line is not None:
        type_parts = getattr(host, "_type_parts", None)
        if callable(type_parts):
            primary = type_parts(str(cast_type_line))[0]
            if primary and "creature" not in primary:
                return ()
        elif not _type_line_allows_creature(cast_type_line):
            return ()

    state = getattr(host, "state", None)
    if state is None:
        return ()
    if _turn_cast_count_or_none(state, seat) != 0:
        return ()

    semantics = getattr(host, "semantics", None)
    if semantics is None or not _semantics_may_contain_handler(semantics):
        return ()

    players = getattr(state, "players", None)
    if not isinstance(players, Mapping) or seat not in players:
        return ()
    bf_ids = players[seat].zones.get("battlefield", ())
    if not bf_ids:
        return ()

    any_spell_query = (ObjectQuerySpec(),)
    modifiers: list[PublicCastCostModifierSpec] = []
    for perm_id in bf_ids:
        permanent = state.cards.get(perm_id)
        if permanent is None or getattr(permanent, "controller", None) != seat:
            continue
        for spec in _source_static_discount_specs(
            host,
            permanent,
            semantics=semantics,
        ):
            modifiers.append(
                PublicCastCostModifierSpec(
                    CastCostAffectedController.SOURCE_CONTROLLER,
                    any_spell_query,
                    -spec.generic_reduction,
                )
            )
    return tuple(modifiers)


def first_face_down_cast_discount_runtime_dependencies(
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
        or getattr(program, "active_zone", None) != "battlefield"
        or getattr(program, "target_schema", None) is not None
        or getattr(program, "cost_schema", None) is not None
        or getattr(program, "effects", ())
        or len(handlers) != 1
    ):
        raise ValueError(
            "First face-down cast discount requires one battlefield characteristics.evaluate handler"
        )
    validate_first_face_down_cast_discount_descriptor(handlers[0])
    return FULL_DEPENDENCIES


__all__ = [
    "CAPABILITY_ID",
    "DEPENDENCIES",
    "EVENT",
    "FACE_DOWN_CAST_COUNT_FIELD",
    "FACE_DOWN_CAST_TURN_FIELD",
    "FULL_DEPENDENCIES",
    "FirstFaceDownCastDiscountSpec",
    "FirstFaceDownCastDiscountStaticHandler",
    "HANDLER_ID",
    "MECHANICS",
    "RULE_REFERENCES",
    "SCHEMA_VERSION",
    "TEMPLATE_ID",
    "active_first_face_down_cast_discounts",
    "build_first_face_down_cast_discount_descriptor",
    "face_down_creature_spells_cast_this_turn",
    "first_face_down_cast_discount_runtime_dependencies",
    "record_face_down_creature_spell_cast",
    "validate_first_face_down_cast_discount_descriptor",
]
