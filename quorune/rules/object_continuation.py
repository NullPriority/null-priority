from __future__ import annotations
from ..value_codec import record_to_dict as _value_record_to_dict

"""Generic CR 400.7 object-continuation helpers for isolated rules testing.

Each CR 400.7 subrule defines a narrow exception allowing an effect, ability,
payment record, or permission clause to track a card across a single specific
zone transition even though CR 400.7 otherwise treats the destination object
as a new logical incarnation with no memory of its previous existence.

This module generalizes the continuation contracts currently implemented per
card family in:
- ``quorune.semantic_runtime.battlefield_blitz`` (CR 400.7b)
- ``quorune.damage_modifier_state`` (CR 400.7c)
- ``quorune.declared_cast_cost_model``, ``quorune.turn_history``,
  ``quorune.source_entry_cast_information`` (CR 400.7d)
- ``quorune.attachment_source_return_model`` (CR 400.7f)
- ``quorune.rules.death_cast_permissions`` and
  ``quorune.semantic_runtime.color_set_mana_abilities`` (CR 400.7g / 400.7h)
"""

import copy
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from ..damage_modifier_state import chosen_permanent_successor
from ..stack_resolution_authority_model import (
    PERMANENT_ENTRY_IDENTITY_VERSION,
    permanent_entry_counter,
)

STATIC_ABILITY_GRANTED_FIELD = "static_ability_granted_v1"
STATIC_ABILITY_CONTINUATION_FIELD = "static_ability_continuation_v1"
CAST_COST_PROVENANCE_FIELD = "cast_cost_provenance_v1"

_NON_HAND_CAST_ORIGINS = frozenset({"graveyard", "exile", "library", "command", "outside"})
_PUBLIC_ZONES = frozenset({"battlefield", "graveyard", "exile", "stack", "command"})
_MANA_TYPES = ("W", "U", "B", "R", "G", "C")


class ObjectContinuationError(ValueError):
    """Raised when a CR 400.7 continuation request violates its contract."""


def parse_logical_object_id(object_id: str, logical_object_id: str) -> int:
    """Validate ``<object_id>@<counter>`` and return the integer counter."""
    if type(object_id) is not str or not object_id or object_id.strip() != object_id:
        raise ObjectContinuationError("object_id must be a non-empty canonical string")
    if type(logical_object_id) is not str:
        raise ObjectContinuationError("logical_object_id must be a string")
    oid, sep, raw = logical_object_id.rpartition("@")
    if (
        not sep
        or oid != object_id
        or not raw.isascii()
        or not raw.isdecimal()
        or raw != str(int(raw))
    ):
        raise ObjectContinuationError(
            f"Malformed logical_object_id {logical_object_id!r} for {object_id!r}"
        )
    return int(raw)


def format_logical_object_id(object_id: str, counter: int) -> str:
    """Format a canonical ``<object_id>@<counter>`` logical incarnation ID."""
    if type(object_id) is not str or not object_id or object_id.strip() != object_id:
        raise ObjectContinuationError("object_id must be a non-empty canonical string")
    if type(counter) is not int or counter < 0:
        raise ObjectContinuationError("zone_change_counter must be a non-negative int")
    return f"{object_id}@{counter}"


def is_immediate_successor(
    object_id: str,
    origin_logical_id: str,
    destination_logical_id: str,
    *,
    identity_version: int | None = PERMANENT_ENTRY_IDENTITY_VERSION,
) -> bool:
    """Return True iff ``destination_logical_id`` is the immediate CR 400.7 successor."""
    origin_counter = parse_logical_object_id(object_id, origin_logical_id)
    dest_counter = parse_logical_object_id(object_id, destination_logical_id)
    expected = permanent_entry_counter(origin_counter, identity_version)
    return dest_counter == expected


@dataclass(frozen=True, slots=True)
class ContinuationBinding:
    """Verified single-hop CR 400.7 identity link between two incarnations."""

    object_id: str
    origin_zone: str
    destination_zone: str
    origin_logical_object_id: str
    destination_logical_object_id: str
    rule_id: str

    def __post_init__(self) -> None:
        parse_logical_object_id(self.object_id, self.origin_logical_object_id)
        parse_logical_object_id(self.object_id, self.destination_logical_object_id)
        if not self.origin_zone or not self.destination_zone or not self.rule_id:
            raise ObjectContinuationError("ContinuationBinding requires zones and rule_id")

    def matches_current(
        self,
        *,
        object_id: str,
        zone: str,
        logical_object_id: str,
    ) -> bool:
        """Return True only when queried against the exact destination incarnation."""
        return (
            object_id == self.object_id
            and zone == self.destination_zone
            and logical_object_id == self.destination_logical_object_id
        )

    def to_dict(self) -> dict[str, str]:
        return _value_record_to_dict(self, __class__)

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> ContinuationBinding:
        fields = {
            "object_id",
            "origin_zone",
            "destination_zone",
            "origin_logical_object_id",
            "destination_logical_object_id",
            "rule_id",
        }
        if not isinstance(value, Mapping) or set(value) != fields:
            raise ObjectContinuationError("ContinuationBinding requires a closed schema")
        if any(type(value[key]) is not str or not value[key] for key in fields):
            raise ObjectContinuationError("ContinuationBinding fields must be non-empty strings")
        return cls(
            object_id=value["object_id"],
            origin_zone=value["origin_zone"],
            destination_zone=value["destination_zone"],
            origin_logical_object_id=value["origin_logical_object_id"],
            destination_logical_object_id=value["destination_logical_object_id"],
            rule_id=value["rule_id"],
        )


def _require_stack_to_battlefield(
    *,
    object_id: str,
    origin_zone: str,
    destination_zone: str,
    origin_logical_id: str,
    destination_logical_id: str,
    is_permanent_spell: bool,
    identity_version: int | None,
) -> bool:
    """Check whether a transition qualifies for CR 400.7a/b/c/d resolution carryover."""
    if not is_permanent_spell:
        return False
    if origin_zone != "stack" or destination_zone != "battlefield":
        return False
    return is_immediate_successor(
        object_id,
        origin_logical_id,
        destination_logical_id,
        identity_version=identity_version,
    )


# ---------------------------------------------------------------------------
# CR 400.7b: Static ability granting a battlefield-functioning ability
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class StaticGrantedAbility:
    """One static ability granted to a permanent spell on the stack."""

    effect_id: str
    source_ref: str
    ability_key: str
    applies_zones: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if (
            not self.effect_id
            or not self.source_ref
            or not self.ability_key
            or any(type(z) is not str or not z for z in self.applies_zones)
        ):
            raise ObjectContinuationError("StaticGrantedAbility fields must be non-empty strings")

    def functions_on_battlefield(self) -> bool:
        return not self.applies_zones or "battlefield" in self.applies_zones

    def to_dict(self) -> dict[str, Any]:
        return _value_record_to_dict(self, __class__, convert={'applies_zones': 'list'})

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> StaticGrantedAbility:
        fields = {"effect_id", "source_ref", "ability_key", "applies_zones"}
        if not isinstance(value, Mapping) or set(value) != fields:
            raise ObjectContinuationError("StaticGrantedAbility requires a closed schema")
        zones = value["applies_zones"]
        if not isinstance(zones, (list, tuple)) or any(type(z) is not str or not z for z in zones):
            raise ObjectContinuationError("StaticGrantedAbility.applies_zones must be strings")
        if any(type(value[k]) is not str or not value[k] for k in ("effect_id", "source_ref", "ability_key")):
            raise ObjectContinuationError("StaticGrantedAbility fields must be non-empty strings")
        return cls(
            effect_id=value["effect_id"],
            source_ref=value["source_ref"],
            ability_key=value["ability_key"],
            applies_zones=tuple(zones),
        )


@dataclass(frozen=True, slots=True)
class StaticAbilityContinuation:
    """CR 400.7b continuation of battlefield-functioning granted abilities."""

    binding: ContinuationBinding
    abilities: tuple[StaticGrantedAbility, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": 1,
            "binding": self.binding.to_dict(),
            "abilities": [ability.to_dict() for ability in self.abilities],
        }

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> StaticAbilityContinuation:
        if (
            not isinstance(value, Mapping)
            or set(value) != {"schema_version", "binding", "abilities"}
            or type(value["schema_version"]) is not int
            or value["schema_version"] != 1
        ):
            raise ObjectContinuationError("StaticAbilityContinuation requires a closed schema")
        raw_abilities = value["abilities"]
        if not isinstance(raw_abilities, (list, tuple)) or not raw_abilities:
            raise ObjectContinuationError("StaticAbilityContinuation requires non-empty abilities")
        binding = ContinuationBinding.from_dict(value["binding"])
        if binding.rule_id != "400.7b":
            raise ObjectContinuationError("StaticAbilityContinuation requires rule_id '400.7b'")
        abilities = tuple(StaticGrantedAbility.from_dict(item) for item in raw_abilities)
        if any(not ability.functions_on_battlefield() for ability in abilities):
            raise ObjectContinuationError(
                "StaticAbilityContinuation can retain only battlefield-functioning abilities"
            )
        return cls(binding=binding, abilities=abilities)


def carry_static_granted_abilities(
    *,
    object_id: str,
    origin_zone: str,
    destination_zone: str,
    origin_logical_id: str,
    destination_logical_id: str,
    is_permanent_spell: bool,
    abilities: Sequence[StaticGrantedAbility],
    identity_version: int | None = PERMANENT_ENTRY_IDENTITY_VERSION,
) -> StaticAbilityContinuation | None:
    """Carry CR 400.7b static-granted abilities from a resolving permanent spell.

    Returns ``None`` on any CR 400.7 reset (non-permanent spell, countered or
    exiled spell, flicker/re-entry, or non-immediate incarnation). Abilities
    whose ``applies_zones`` excludes ``"battlefield"`` are filtered out.
    """
    if not _require_stack_to_battlefield(
        object_id=object_id,
        origin_zone=origin_zone,
        destination_zone=destination_zone,
        origin_logical_id=origin_logical_id,
        destination_logical_id=destination_logical_id,
        is_permanent_spell=is_permanent_spell,
        identity_version=identity_version,
    ):
        return None
    kept = tuple(a for a in abilities if a.functions_on_battlefield())
    if not kept:
        return None
    return StaticAbilityContinuation(
        binding=ContinuationBinding(
            object_id=object_id,
            origin_zone=origin_zone,
            destination_zone=destination_zone,
            origin_logical_object_id=origin_logical_id,
            destination_logical_object_id=destination_logical_id,
            rule_id="400.7b",
        ),
        abilities=kept,
    )


# ---------------------------------------------------------------------------
# CR 400.7c: Damage prevention / modifier binding for a permanent spell
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class DamagePreventionBinding:
    """One damage-prevention or modifier effect targeting a spell's damage."""

    effect_id: str
    source_ref: str
    shield_amount: int | None = None

    def __post_init__(self) -> None:
        if not self.effect_id or not self.source_ref:
            raise ObjectContinuationError("DamagePreventionBinding requires effect_id and source_ref")
        if self.shield_amount is not None and (
            type(self.shield_amount) is not int or self.shield_amount < 0
        ):
            raise ObjectContinuationError("shield_amount must be a non-negative int or None")


@dataclass(frozen=True, slots=True)
class DamagePreventionContinuation:
    """CR 400.7c continuation of spell damage prevention onto the permanent."""

    binding: ContinuationBinding
    preventions: tuple[DamagePreventionBinding, ...]


def carry_damage_prevention_bindings(
    *,
    object_id: str,
    origin_zone: str,
    destination_zone: str,
    origin_logical_id: str,
    destination_logical_id: str,
    is_permanent_spell: bool,
    preventions: Sequence[DamagePreventionBinding],
    identity_version: int | None = PERMANENT_ENTRY_IDENTITY_VERSION,
) -> DamagePreventionContinuation | None:
    """Rebind CR 400.7c damage-prevention effects onto the resolving permanent.

    Reuses ``quorune.damage_modifier_state.chosen_permanent_successor`` when
    ``identity_version == PERMANENT_ENTRY_IDENTITY_VERSION`` so the successor
    check stays identical to the damage-modifier runtime.
    """
    if not is_permanent_spell or origin_zone != "stack" or destination_zone != "battlefield":
        return None
    if not preventions:
        return None
    if identity_version == PERMANENT_ENTRY_IDENTITY_VERSION:
        expected = chosen_permanent_successor(object_id, origin_logical_id)
        if destination_logical_id != expected:
            return None
    elif not is_immediate_successor(
        object_id,
        origin_logical_id,
        destination_logical_id,
        identity_version=identity_version,
    ):
        return None
    return DamagePreventionContinuation(
        binding=ContinuationBinding(
            object_id=object_id,
            origin_zone=origin_zone,
            destination_zone=destination_zone,
            origin_logical_object_id=origin_logical_id,
            destination_logical_object_id=destination_logical_id,
            rule_id="400.7c",
        ),
        preventions=tuple(preventions),
    )


# ---------------------------------------------------------------------------
# CR 400.7d: Paid-cost and spent-mana provenance on a permanent
# ---------------------------------------------------------------------------


def _normalize_mana_spent(
    mana_spent: Mapping[str, int] | None,
) -> tuple[tuple[str, int], ...]:
    if not mana_spent:
        return ()
    items: list[tuple[str, int]] = []
    for mana_type in _MANA_TYPES:
        amount = mana_spent.get(mana_type, 0)
        if type(amount) is not int or amount < 0:
            raise ObjectContinuationError(
                f"Mana spent for {mana_type!r} must be a non-negative int"
            )
        if amount:
            items.append((mana_type, amount))
    unknown = set(mana_spent) - set(_MANA_TYPES)
    if unknown:
        raise ObjectContinuationError(f"Unknown mana types: {sorted(unknown)}")
    return tuple(items)


@dataclass(frozen=True, slots=True)
class CastCostProvenance:
    """CR 400.7d immutable snapshot of cast cost choices and spent mana."""

    binding: ContinuationBinding
    caster: str
    cast_origin: str
    origin_owner: str
    stack_ref: str
    declared_costs: tuple[tuple[str, Any], ...]
    mana_spent_by_type: tuple[tuple[str, int], ...]
    treasure_mana_spent: int
    is_spell_copy: bool

    @property
    def total_mana_spent(self) -> int:
        return sum(amount for _, amount in self.mana_spent_by_type)

    def mana_spent_of_type(
        self,
        mana_type: str,
        *,
        object_id: str,
        zone: str,
        logical_object_id: str,
    ) -> int:
        """Query mana spent of ``mana_type`` on the exact permanent incarnation."""
        if not self.binding.matches_current(
            object_id=object_id,
            zone=zone,
            logical_object_id=logical_object_id,
        ):
            raise ObjectContinuationError(
                "Cast cost provenance does not match the current object incarnation"
            )
        if mana_type not in _MANA_TYPES:
            raise ObjectContinuationError(f"Unknown mana type {mana_type!r}")
        for key, amount in self.mana_spent_by_type:
            if key == mana_type:
                return amount
        return 0

    def was_color_spent(
        self,
        mana_type: str,
        *,
        object_id: str,
        zone: str,
        logical_object_id: str,
    ) -> bool:
        return (
            self.mana_spent_of_type(
                mana_type,
                object_id=object_id,
                zone=zone,
                logical_object_id=logical_object_id,
            )
            > 0
        )

    def paid_with_treasure(
        self,
        *,
        object_id: str,
        zone: str,
        logical_object_id: str,
    ) -> bool:
        if not self.binding.matches_current(
            object_id=object_id,
            zone=zone,
            logical_object_id=logical_object_id,
        ):
            raise ObjectContinuationError(
                "Cast cost provenance does not match the current object incarnation"
            )
        return self.treasure_mana_spent > 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": 1,
            "binding": self.binding.to_dict(),
            "caster": self.caster,
            "cast_origin": self.cast_origin,
            "origin_owner": self.origin_owner,
            "stack_ref": self.stack_ref,
            "declared_costs": [[key, copy.deepcopy(val)] for key, val in self.declared_costs],
            "mana_spent_by_type": {key: amount for key, amount in self.mana_spent_by_type},
            "treasure_mana_spent": self.treasure_mana_spent,
            "is_spell_copy": self.is_spell_copy,
        }

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> CastCostProvenance:
        fields = {
            "schema_version",
            "binding",
            "caster",
            "cast_origin",
            "origin_owner",
            "stack_ref",
            "declared_costs",
            "mana_spent_by_type",
            "treasure_mana_spent",
            "is_spell_copy",
        }
        if (
            not isinstance(value, Mapping)
            or set(value) != fields
            or type(value["schema_version"]) is not int
            or value["schema_version"] != 1
        ):
            raise ObjectContinuationError("CastCostProvenance requires a closed schema")
        binding = ContinuationBinding.from_dict(value["binding"])
        if binding.rule_id != "400.7d":
            raise ObjectContinuationError("CastCostProvenance requires rule_id '400.7d'")
        for key in ("caster", "cast_origin", "origin_owner", "stack_ref"):
            if type(value[key]) is not str:
                raise ObjectContinuationError(f"CastCostProvenance.{key} must be a string")
        raw_declared = value["declared_costs"]
        if not isinstance(raw_declared, (list, tuple)):
            raise ObjectContinuationError("CastCostProvenance.declared_costs must be a sequence")
        declared_items: list[tuple[str, Any]] = []
        seen_keys: set[str] = set()
        for pair in raw_declared:
            if (
                not isinstance(pair, (list, tuple))
                or len(pair) != 2
                or type(pair[0]) is not str
                or not pair[0]
                or pair[0] in seen_keys
            ):
                raise ObjectContinuationError("CastCostProvenance.declared_costs entries are malformed")
            seen_keys.add(pair[0])
            declared_items.append((pair[0], copy.deepcopy(pair[1])))
        if type(value["is_spell_copy"]) is not bool:
            raise ObjectContinuationError("CastCostProvenance.is_spell_copy must be a bool")
        treasure = value["treasure_mana_spent"]
        if type(treasure) is not int or treasure < 0:
            raise ObjectContinuationError("treasure_mana_spent must be a non-negative int")
        raw_mana = value["mana_spent_by_type"]
        if not isinstance(raw_mana, Mapping):
            raise ObjectContinuationError("CastCostProvenance.mana_spent_by_type must be a mapping")
        normalized_mana = _normalize_mana_spent(raw_mana)
        if value["is_spell_copy"] and (normalized_mana or treasure):
            raise ObjectContinuationError("Spell copies cannot retain paid mana or Treasure mana provenance")
        total_mana = sum(amount for _, amount in normalized_mana)
        if treasure > total_mana and normalized_mana:
            raise ObjectContinuationError("treasure_mana_spent cannot exceed total mana spent")
        return cls(
            binding=binding,
            caster=value["caster"],
            cast_origin=value["cast_origin"],
            origin_owner=value["origin_owner"],
            stack_ref=value["stack_ref"],
            declared_costs=tuple(declared_items),
            mana_spent_by_type=normalized_mana,
            treasure_mana_spent=treasure,
            is_spell_copy=value["is_spell_copy"],
        )


def carry_cast_cost_provenance(
    *,
    object_id: str,
    origin_zone: str,
    destination_zone: str,
    origin_logical_id: str,
    destination_logical_id: str,
    is_permanent_spell: bool,
    caster: str,
    cast_origin: str,
    origin_owner: str,
    stack_ref: str,
    declared_costs: Mapping[str, Any] | None = None,
    mana_spent: Mapping[str, int] | None = None,
    treasure_mana_spent: int = 0,
    is_spell_copy: bool = False,
    identity_version: int | None = PERMANENT_ENTRY_IDENTITY_VERSION,
) -> CastCostProvenance | None:
    """Carry CR 400.7d cost choices and spent-mana provenance onto a permanent.

    Spell copies never inherit paid mana or Treasure-mana provenance; they may
    carry only explicitly declared/chosen cost facts.
    """
    if not _require_stack_to_battlefield(
        object_id=object_id,
        origin_zone=origin_zone,
        destination_zone=destination_zone,
        origin_logical_id=origin_logical_id,
        destination_logical_id=destination_logical_id,
        is_permanent_spell=is_permanent_spell,
        identity_version=identity_version,
    ):
        return None
    if type(treasure_mana_spent) is not int or treasure_mana_spent < 0:
        raise ObjectContinuationError("treasure_mana_spent must be a non-negative int")
    normalized_mana = () if is_spell_copy else _normalize_mana_spent(mana_spent)
    normalized_treasure = 0 if is_spell_copy else treasure_mana_spent
    total_mana = sum(amount for _, amount in normalized_mana)
    if normalized_treasure > total_mana and normalized_mana:
        raise ObjectContinuationError("treasure_mana_spent cannot exceed total mana spent")
    normalized_declared = tuple(sorted((declared_costs or {}).items()))
    return CastCostProvenance(
        binding=ContinuationBinding(
            object_id=object_id,
            origin_zone=origin_zone,
            destination_zone=destination_zone,
            origin_logical_object_id=origin_logical_id,
            destination_logical_object_id=destination_logical_id,
            rule_id="400.7d",
        ),
        caster=caster,
        cast_origin=cast_origin,
        origin_owner=origin_owner,
        stack_ref=stack_ref,
        declared_costs=normalized_declared,
        mana_spent_by_type=normalized_mana,
        treasure_mana_spent=normalized_treasure,
        is_spell_copy=bool(is_spell_copy),
    )


# ---------------------------------------------------------------------------
# CR 400.7f: Enchanted permanent / Aura departure pairing
# ---------------------------------------------------------------------------


def match_aura_departure_continuation(
    *,
    aura_object_id: str,
    battlefield_logical_id: str,
    destination_zone: str,
    destination_logical_id: str,
) -> ContinuationBinding | None:
    """Follow an Aura to its exact first public-zone departure incarnation (CR 400.7f)."""
    if destination_zone not in _PUBLIC_ZONES or destination_zone == "battlefield":
        return None
    origin_counter = parse_logical_object_id(aura_object_id, battlefield_logical_id)
    dest_counter = parse_logical_object_id(aura_object_id, destination_logical_id)
    if dest_counter != origin_counter + 1:
        return None
    return ContinuationBinding(
        object_id=aura_object_id,
        origin_zone="battlefield",
        destination_zone=destination_zone,
        origin_logical_object_id=battlefield_logical_id,
        destination_logical_object_id=destination_logical_id,
        rule_id="400.7f",
    )


# ---------------------------------------------------------------------------
# CR 400.7g / 400.7h: Non-hand cast permission and granted ability to stack
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class CastPermissionContinuation:
    """CR 400.7g/h continuation from a zone-cast permission onto the stack object."""

    binding: ContinuationBinding
    caster: str
    source_ref: str
    permission_kind: str
    granted_ability_keys: tuple[str, ...]
    rider_kind: str | None
    entry_counters: tuple[tuple[str, int], ...]

    @property
    def rule_id(self) -> str:
        return self.binding.rule_id

    def follow_to_battlefield(
        self,
        *,
        destination_zone: str,
        battlefield_logical_id: str,
        is_permanent_spell: bool,
        identity_version: int | None = PERMANENT_ENTRY_IDENTITY_VERSION,
    ) -> ContinuationBinding | None:
        """Follow the permission's rider link from stack to permanent (CR 400.7a/h)."""
        if not _require_stack_to_battlefield(
            object_id=self.binding.object_id,
            origin_zone=self.binding.destination_zone,
            destination_zone=destination_zone,
            origin_logical_id=self.binding.destination_logical_object_id,
            destination_logical_id=battlefield_logical_id,
            is_permanent_spell=is_permanent_spell,
            identity_version=identity_version,
        ):
            return None
        return ContinuationBinding(
            object_id=self.binding.object_id,
            origin_zone="stack",
            destination_zone="battlefield",
            origin_logical_object_id=self.binding.destination_logical_object_id,
            destination_logical_object_id=battlefield_logical_id,
            rule_id="400.7h",
        )


def carry_cast_permission_to_stack(
    *,
    object_id: str,
    origin_zone: str,
    destination_zone: str,
    origin_logical_id: str,
    stack_logical_id: str,
    caster: str,
    source_ref: str,
    permission_kind: str,
    granted_ability_keys: Sequence[str] = (),
    rider_kind: str | None = None,
    entry_counters: Mapping[str, int] | None = None,
) -> CastPermissionContinuation | None:
    """Carry a CR 400.7g granted cast ability or CR 400.7h permission clause to stack."""
    if origin_zone not in _NON_HAND_CAST_ORIGINS or destination_zone != "stack":
        return None
    origin_counter = parse_logical_object_id(object_id, origin_logical_id)
    stack_counter = parse_logical_object_id(object_id, stack_logical_id)
    if stack_counter != origin_counter + 1:
        return None
    if not caster or not source_ref or not permission_kind:
        raise ObjectContinuationError("Cast permission requires caster, source_ref, and permission_kind")
    counters_tuple: list[tuple[str, int]] = []
    for name, amount in sorted((entry_counters or {}).items()):
        if not name or type(amount) is not int or amount < 1:
            raise ObjectContinuationError("Entry counters require non-empty name and positive int")
        counters_tuple.append((name, amount))
    rule_id = "400.7g" if granted_ability_keys and not rider_kind and not counters_tuple else "400.7h"
    return CastPermissionContinuation(
        binding=ContinuationBinding(
            object_id=object_id,
            origin_zone=origin_zone,
            destination_zone="stack",
            origin_logical_object_id=origin_logical_id,
            destination_logical_object_id=stack_logical_id,
            rule_id=rule_id,
        ),
        caster=caster,
        source_ref=source_ref,
        permission_kind=permission_kind,
        granted_ability_keys=tuple(granted_ability_keys),
        rider_kind=rider_kind,
        entry_counters=tuple(counters_tuple),
    )


# ---------------------------------------------------------------------------
# CR 400.7i: Land-play permission continuation to battlefield
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class LandPlayPermissionContinuation:
    """CR 400.7i continuation from a land-play permission to the entering land."""

    binding: ContinuationBinding
    player: str
    source_ref: str
    permission_kind: str
    follow_up_clauses: tuple[str, ...]


def carry_land_play_permission_to_battlefield(
    *,
    object_id: str,
    origin_zone: str,
    destination_zone: str,
    origin_logical_id: str,
    battlefield_logical_id: str,
    player: str,
    source_ref: str,
    permission_kind: str,
    follow_up_clauses: Sequence[str] = (),
) -> LandPlayPermissionContinuation | None:
    """Carry a CR 400.7i land-play permission effect to the entering battlefield land."""
    if origin_zone not in _NON_HAND_CAST_ORIGINS or destination_zone != "battlefield":
        return None
    origin_counter = parse_logical_object_id(object_id, origin_logical_id)
    bf_counter = parse_logical_object_id(object_id, battlefield_logical_id)
    if bf_counter != origin_counter + 1:
        return None
    if not player or not source_ref or not permission_kind:
        raise ObjectContinuationError("Land-play permission requires player, source_ref, and permission_kind")
    return LandPlayPermissionContinuation(
        binding=ContinuationBinding(
            object_id=object_id,
            origin_zone=origin_zone,
            destination_zone="battlefield",
            origin_logical_object_id=origin_logical_id,
            destination_logical_object_id=battlefield_logical_id,
            rule_id="400.7i",
        ),
        player=player,
        source_ref=source_ref,
        permission_kind=permission_kind,
        follow_up_clauses=tuple(follow_up_clauses),
    )


def valid_cast_cost_provenance(card, value) -> bool:
    if card.zone != "battlefield":
        return False
    try:
        provenance = CastCostProvenance.from_dict(value)
    except ObjectContinuationError:
        return False
    return provenance.binding.matches_current(
        object_id=card.object_id,
        zone=card.zone,
        logical_object_id=card.logical_object_id,
    )


__all__ = [
    "CAST_COST_PROVENANCE_FIELD",
    "STATIC_ABILITY_CONTINUATION_FIELD",
    "STATIC_ABILITY_GRANTED_FIELD",
    "CastCostProvenance",
    "CastPermissionContinuation",
    "ContinuationBinding",
    "DamagePreventionBinding",
    "DamagePreventionContinuation",
    "LandPlayPermissionContinuation",
    "ObjectContinuationError",
    "StaticAbilityContinuation",
    "StaticGrantedAbility",
    "carry_cast_cost_provenance",
    "carry_cast_permission_to_stack",
    "carry_damage_prevention_bindings",
    "carry_land_play_permission_to_battlefield",
    "carry_static_granted_abilities",
    "format_logical_object_id",
    "is_immediate_successor",
    "match_aura_departure_continuation",
    "parse_logical_object_id",
    "valid_cast_cost_provenance",
]
