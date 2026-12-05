from __future__ import annotations

"""Python host and patch seams for native scalar resolution."""

from collections.abc import Mapping, Sequence
from typing import Any, Protocol

from .native_rules import native
from .query_effect_amount_model import PublicQueryAmountError
from .scalar_effect_amount_model import ScalarEffectAmountSpec


class ScalarAmountHost(Protocol):
    state: Any

    def _effective_card_data(self, card: Any) -> Mapping[str, Any]: ...
    def _type_parts(self, text: str) -> tuple[set[str], set[str], set[str]]: ...


_runtime = native.ScalarAmountRuntime


def _snapshot(host, card, *, characteristics=None, include_counters=False, include_mutations=False,
              requested_characteristic=None):
    return _runtime.snapshot(host, card, characteristics, include_counters, include_mutations, requested_characteristic)


def scalar_source_context(host, source, effects, *, characteristics=None):
    """Seed source identity before the existing activation transaction."""
    return _runtime.scalar_source_context(host, source, effects, characteristics)


def _reference(host, item, spec, *, use_phased_source_lki=False):
    return _runtime.reference(host, item, spec, use_phased_source_lki)


def _reference_identity(host, item, spec):
    return _runtime.reference_identity(host, item, spec)


def pin_scalar_characteristic_departures(host, cards: Sequence[Any], *, error_type=PublicQueryAmountError, phase_out=False):
    """Pin source or target LKI at the existing ordered transition boundary."""
    return _runtime.pin_scalar_characteristic_departures(host, cards, error_type, phase_out)


def library_bottom_source_power(host, item):
    return _runtime.library_bottom_source_power(host, item)


def _paid_creature_stat_amount(item, characteristic):
    return _runtime.paid_creature_stat_amount(item, characteristic)


def resolve_paid_sacrifice_condition(value: Mapping, item) -> bool:
    return _runtime.resolve_paid_sacrifice_condition(value, item)


def _paid_sacrifice_mana_value(item):
    return _runtime.paid_sacrifice_mana_value(item)


def _reflexive_paid_creature_power(item, spec: ScalarEffectAmountSpec) -> int:
    return _runtime.reflexive_paid_creature_power(item, spec)


def _current_target_hand_count(host, seat):
    return _runtime.current_target_hand_count(host, seat)


def resolve_scalar_effect_amount(host: ScalarAmountHost, value: Mapping[str, Any], item, *,
                                 use_phased_source_lki=False) -> int:
    return _runtime.resolve_scalar_effect_amount(host, value, item, use_phased_source_lki)
