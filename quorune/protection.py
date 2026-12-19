from __future__ import annotations

"""Published Python protection models and native host adapters."""

from dataclasses import dataclass, field
from enum import Enum
from typing import TYPE_CHECKING, Any, Iterable, Mapping, Protocol

from .ability_fragments import ProtectionSpec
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


__all__ = [
    "ProtectionSource",
    "ProtectionVerdict",
    "ProtectionQueryHost",
    "protection_fragments_to_dicts",
    "protection_verdict",
    "protection_verdict_for_damage",
    "protection_verdict_for_ref",
    "source_characteristics_for_ref",
]
