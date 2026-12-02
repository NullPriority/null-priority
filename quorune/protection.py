from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from math import isfinite
from typing import TYPE_CHECKING, Any, Iterable, Mapping, Protocol

from .ability_fragments import (
    AbilityFragmentError,
    ProtectionQualityKind,
    ProtectionSourcePredicateSpec,
    ProtectionSpec,
    ability_fragment_from_dict,
    protection_specs,
)
from .characteristic_evaluation import type_parts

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

    @classmethod
    def from_characteristics(
        cls, value: Mapping[str, Any]
    ) -> "ProtectionSource":
        parsed_types, parsed_subtypes, parsed_supertypes = type_parts(
            str(value.get("type_line") or "")
        )
        type_values = value.get(
            "card_types",
            value.get("types", parsed_types),
        )
        subtype_values = value.get("subtypes", parsed_subtypes)
        supertype_values = value.get("supertypes", parsed_supertypes)
        raw_mana_value = value.get("mana_value", value.get("cmc"))
        mana_value = (
            float(raw_mana_value)
            if type(raw_mana_value) in {int, float}
            and raw_mana_value >= 0
            and isfinite(raw_mana_value)
            else None
        )
        return cls(
            colors=frozenset(
                str(item).upper() for item in value.get("colors", ())
            ),
            card_types=frozenset(
                str(item).casefold() for item in type_values
            ),
            subtypes=frozenset(
                str(item).casefold() for item in subtype_values
            ),
            supertypes=frozenset(
                str(item).casefold() for item in supertype_values
            ),
            mana_value=mana_value,
        )


class ProtectionQueryHost(Protocol):
    state: Any

    def _effective_card_data(self, card: Any) -> Mapping[str, Any]: ...


def _source_card_and_player(host, source_ref):
    if not source_ref:
        return None, None
    card = next(
        (
            candidate
            for candidate in host.state.cards.values()
            if candidate.ref == source_ref
        ),
        None,
    )
    if card is None:
        stack_item = next(
            (
                candidate
                for candidate in host.state.stack
                if candidate.ref == source_ref
            ),
            None,
        )
        if stack_item is not None:
            source_id = (
                stack_item.card_object_id
                or stack_item.source_object_id
            )
            card = host.state.cards.get(source_id) if source_id else None
            return card, stack_item.controller
    if card is None:
        return None, None
    player = card.controller if card.zone in {"battlefield", "stack"} else card.owner
    return card, player


def source_characteristics_for_ref(
    host: ProtectionQueryHost,
    source_ref: str | None,
) -> Mapping[str, Any] | None:
    """Resolve current typed source characteristics from a public reference."""

    card, _ = _source_card_and_player(host, source_ref)
    return host._effective_card_data(card) if card is not None else None


def _typed_protection_specs(
    characteristics: Mapping[str, Any],
) -> tuple[ProtectionSpec, ...] | None:
    raw = characteristics.get("ability_fragments", ())
    if not isinstance(raw, (list, tuple)):
        return None
    try:
        fragments = tuple(
            ability_fragment_from_dict(value)
            for value in raw
        )
    except (AbilityFragmentError, TypeError):
        return None
    return protection_specs(fragments)


def _has_untyped_protection_keyword(
    characteristics: Mapping[str, Any],
) -> bool:
    return any(
        str(value).casefold() == "protection"
        for value in characteristics.get("keywords", ())
    )


def _protection_predicate_verdict(
    predicate: ProtectionSourcePredicateSpec,
    source: ProtectionSource,
) -> ProtectionVerdict:
    if not set(predicate.types_all).issubset(source.card_types):
        return ProtectionVerdict.ALLOWED
    if not set(predicate.subtypes_all).issubset(source.subtypes):
        return ProtectionVerdict.ALLOWED
    if not source.subtypes.isdisjoint(predicate.excluded_subtypes):
        return ProtectionVerdict.ALLOWED
    if not set(predicate.supertypes_all).issubset(source.supertypes):
        return ProtectionVerdict.ALLOWED
    color_count = len(source.colors)
    if (
        (predicate.color_count == "colored" and color_count == 0)
        or (predicate.color_count == "monocolored" and color_count != 1)
        or (predicate.color_count == "multicolored" and color_count < 2)
    ):
        return ProtectionVerdict.ALLOWED
    minimum, maximum = predicate.minimum_mana_value, predicate.maximum_mana_value
    if minimum is not None or maximum is not None:
        if source.mana_value is None:
            return ProtectionVerdict.UNRESOLVED
        if ((minimum is not None and source.mana_value < minimum)
                or (maximum is not None and source.mana_value > maximum)):
            return ProtectionVerdict.ALLOWED
    return ProtectionVerdict.BLOCKED


def protection_verdict(
    protected_characteristics: Mapping[str, Any],
    source: ProtectionSource | None,
    *, retaining_aura: str | None = None, retaining_attachment=None, simultaneous_sources=(),
    source_player: str | None = None,
) -> ProtectionVerdict:
    """Evaluate represented DEBT protection qualities without Oracle text.

    A printed Protection keyword without an exact typed fragment is material
    semantic uncertainty.  Callers fail closed instead of assuming that the
    source does or does not match an unparsed quality.
    """

    specs = _typed_protection_specs(protected_characteristics)
    if specs is None:
        return ProtectionVerdict.UNRESOLVED
    had_specs=bool(specs)
    if retaining_aura is not None or retaining_attachment is not None or simultaneous_sources:
        from .protection_attachment_exceptions import protection_specs_for_current_attachment

        try:
            specs = protection_specs_for_current_attachment(
                specs, retaining_aura=retaining_aura, retaining_attachment=retaining_attachment,
                simultaneous_sources=simultaneous_sources,
            )
        except ValueError:
            return ProtectionVerdict.UNRESOLVED
    if not specs:
        if had_specs:
            return ProtectionVerdict.ALLOWED
        return (
            ProtectionVerdict.UNRESOLVED
            if _has_untyped_protection_keyword(protected_characteristics)
            else ProtectionVerdict.ALLOWED
        )
    if any(
        spec.quality_kind is ProtectionQualityKind.EVERYTHING
        for spec in specs
    ):
        return ProtectionVerdict.BLOCKED
    unresolved = False
    for spec in specs:
        if spec.quality_kind is ProtectionQualityKind.PLAYER:
            if source_player == spec.quality:
                return ProtectionVerdict.BLOCKED
            unresolved = unresolved or source_player is None
            continue
        if source is None:
            unresolved = True
            continue
        if spec.quality_kind is ProtectionQualityKind.PREDICATE:
            assert spec.source_predicate is not None
            verdict = _protection_predicate_verdict(
                spec.source_predicate,
                source,
            )
            if verdict is ProtectionVerdict.BLOCKED:
                return verdict
            unresolved = unresolved or verdict is ProtectionVerdict.UNRESOLVED
            continue
        if (
            spec.quality_kind is ProtectionQualityKind.COLOR
            and spec.quality in source.colors
        ):
            return ProtectionVerdict.BLOCKED
        if (
            spec.quality_kind is ProtectionQualityKind.CARD_TYPE
            and spec.quality in source.card_types
        ):
            return ProtectionVerdict.BLOCKED
        if (
            spec.quality_kind is ProtectionQualityKind.SUBTYPE
            and spec.quality in source.subtypes
        ):
            return ProtectionVerdict.BLOCKED
    return (
        ProtectionVerdict.UNRESOLVED
        if unresolved
        else ProtectionVerdict.ALLOWED
    )


def protection_verdict_for_damage(
    protected_characteristics: Mapping[str, Any], source: DamageSourceSnapshot,
) -> ProtectionVerdict:
    return protection_verdict(
        protected_characteristics,
        ProtectionSource(
            colors=frozenset(source.colors),
            card_types=frozenset(source.types),
            subtypes=frozenset(source.subtypes),
            supertypes=frozenset(source.supertypes),
            mana_value=source.mana_value,
        ),
        source_player=source.controller or source.owner,
    )


def protection_verdict_for_ref(
    host: ProtectionQueryHost,
    protected_characteristics: Mapping[str, Any],
    source_ref: str | None,
    *, source_player: str | None = None, retaining_attachment=None,
) -> ProtectionVerdict:
    """Apply typed protection using one canonical source-reference query."""

    card, object_player = _source_card_and_player(host, source_ref)
    source = ProtectionSource.from_characteristics(host._effective_card_data(card)) if card is not None else None
    return protection_verdict(
        protected_characteristics, source, source_player=source_player if source_player is not None else object_player,
        retaining_attachment=retaining_attachment,
    )


def protection_fragments_to_dicts(
    values: Iterable[ProtectionSpec],
) -> list[dict[str, Any]]:
    from .ability_fragments import ability_fragment_to_dict

    return [ability_fragment_to_dict(value) for value in values]


__all__ = [
    "ProtectionSource",
    "ProtectionVerdict",
    "ProtectionQueryHost",
    "protection_fragments_to_dicts",
    "protection_verdict",
    "protection_verdict_for_ref",
    "source_characteristics_for_ref",
]
