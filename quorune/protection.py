from __future__ import annotations

"""Published Python protection models and native host adapters."""

from dataclasses import dataclass, field
from enum import Enum
from typing import TYPE_CHECKING, Any, Iterable, Mapping, Protocol

from .ability_fragments import ProtectionQualityKind, ProtectionSpec
from .native_rules import native

if TYPE_CHECKING:
    from .damage_source import DamageSourceSnapshot


class ProtectionVerdict(str, Enum):
    ALLOWED = "allowed"
    BLOCKED = "blocked"
    UNRESOLVED = "unresolved"


@dataclass(frozen=True, slots=True)
class ProtectionSource:
    colors: frozenset[str] = frozenset()
    card_types: frozenset[str] = frozenset()
    subtypes: frozenset[str] = frozenset()
    supertypes: frozenset[str] = frozenset()
    mana_value: float | None = None

    color_facts_known: bool = True
    card_types_known: bool = True
    subtypes_known: bool = True
    supertypes_known: bool = True
    # Absent is unavailable. The empty string represents a known nameless object.
    name: str | None = field(default=None, repr=False)

    # The acting player and the source's controller can differ.
    source_controller: str | None = None

    @classmethod
    def from_characteristics(cls, value: Mapping[str, Any]) -> "ProtectionSource":
        return _protection.from_characteristics(cls, value)


class ProtectionQueryHost(Protocol):
    state: Any

    def _effective_card_data(self, card: Any) -> Mapping[str, Any]: ...



_protection = native.TypedProtection
_native_expand_protection_set = getattr(_protection, "expand_protection_set", None)
_native_each_color_specs = getattr(_protection, "protection_from_each_color_specs", None)
_native_each_player_specs = getattr(_protection, "protection_from_each_player_specs", None)
_native_each_verdict = getattr(_protection, "protection_from_each_verdict", None)


def source_characteristics_for_ref(host: ProtectionQueryHost, source_ref: str | None) -> Mapping[str, Any] | None:
    return _protection.source_characteristics_for_ref(host, source_ref)


def protection_verdict(
    protected_characteristics: Mapping[str, Any], source: ProtectionSource | None, *,
    retaining_aura: str | None = None, retaining_attachment=None, simultaneous_sources=(), source_player: str | None = None,
) -> ProtectionVerdict:
    return _protection.protection_verdict(protected_characteristics, source, retaining_aura,
                                          retaining_attachment, simultaneous_sources, source_player)


def protection_verdict_for_damage(
    protected_characteristics: Mapping[str, Any], source: DamageSourceSnapshot,
) -> ProtectionVerdict:
    return _protection.protection_verdict_for_damage(protected_characteristics, source)


def protection_verdict_for_ref(
    host: ProtectionQueryHost, protected_characteristics: Mapping[str, Any], source_ref: str | None, *,
    source_player: str | None = None, retaining_attachment=None,
) -> ProtectionVerdict:
    return _protection.protection_verdict_for_ref(host, protected_characteristics, source_ref, source_player, retaining_attachment)


def protection_fragments_to_dicts(values: Iterable[ProtectionSpec]) -> list[dict[str, Any]]:
    return _protection.protection_fragments_to_dicts(values)


ALL_PROTECTION_COLORS: tuple[str, ...] = ("W", "U", "B", "R", "G")


def expand_protection_set(values: Iterable[ProtectionSpec]) -> tuple[ProtectionSpec, ...]:
    """CR 702.16i: expand a set of protection qualities into separate ProtectionSpec abilities.

    Preserves first-seen order and removes exact duplicates.
    """
    if _native_expand_protection_set is not None:
        return _native_expand_protection_set(values)
    seen: set[ProtectionSpec] = set()
    expanded: list[ProtectionSpec] = []
    for item in values:
        if not isinstance(item, ProtectionSpec):
            raise TypeError(f"Expected ProtectionSpec, got {type(item).__name__}")
        if item not in seen:
            seen.add(item)
            expanded.append(item)
    return tuple(expanded)


def protection_from_each_color_specs(*, excluded: Iterable[str] = ()) -> tuple[ProtectionSpec, ...]:
    """CR 702.16i: separate ProtectionSpec abilities for each WUBRG color not in ``excluded``."""
    if _native_each_color_specs is not None:
        return _native_each_color_specs(excluded)
    excluded_set = {str(color).upper() for color in excluded}
    return tuple(
        ProtectionSpec(ProtectionQualityKind.COLOR, color)
        for color in ALL_PROTECTION_COLORS
        if color not in excluded_set
    )


def protection_from_each_player_specs(seats: Iterable[str]) -> tuple[ProtectionSpec, ...]:
    """CR 702.16i: separate ProtectionSpec abilities for each player seat in ``seats``."""
    if _native_each_player_specs is not None:
        return _native_each_player_specs(seats)
    return expand_protection_set(
        ProtectionSpec(ProtectionQualityKind.PLAYER, seat, schema_version=4)
        for seat in seats
    )


def protection_from_each_verdict(
    specs: Iterable[ProtectionSpec],
    source: ProtectionSource | None,
    *,
    retaining_aura: str | None = None,
    retaining_attachment=None,
    simultaneous_sources=(),
    source_player: str | None = None,
) -> ProtectionVerdict:
    """CR 702.16i: evaluate a 'protection from each [set]' expansion as separate abilities.

    Returns BLOCKED if any individual protection ability blocks the source,
    UNRESOLVED if none blocks and at least one is unresolved, else ALLOWED.
    """
    if _native_each_verdict is not None:
        return _native_each_verdict(
            specs,
            source,
            retaining_aura,
            retaining_attachment,
            simultaneous_sources,
            source_player,
        )
    unresolved = False
    for spec in expand_protection_set(specs):
        single = {
            "keywords": ["Protection"],
            "ability_fragments": protection_fragments_to_dicts((spec,)),
        }
        verdict = protection_verdict(
            single,
            source,
            retaining_aura=retaining_aura,
            retaining_attachment=retaining_attachment,
            simultaneous_sources=simultaneous_sources,
            source_player=source_player,
        )
        if verdict is ProtectionVerdict.BLOCKED:
            return ProtectionVerdict.BLOCKED
        if verdict is ProtectionVerdict.UNRESOLVED:
            unresolved = True
    return ProtectionVerdict.UNRESOLVED if unresolved else ProtectionVerdict.ALLOWED


__all__ = [
    "ALL_PROTECTION_COLORS",
    "ProtectionSource",
    "ProtectionVerdict",
    "ProtectionQueryHost",
    "expand_protection_set",
    "protection_fragments_to_dicts",
    "protection_from_each_color_specs",
    "protection_from_each_player_specs",
    "protection_from_each_verdict",
    "protection_verdict",
    "protection_verdict_for_damage",
    "protection_verdict_for_ref",
    "source_characteristics_for_ref",
]
