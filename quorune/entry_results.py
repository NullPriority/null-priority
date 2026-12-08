from __future__ import annotations

"""Python model boundaries for native zone-entry and retained copy results."""

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Protocol, Sequence

from _quorune_rules_native import EntryCharacteristicPlans, EntryCopyIdentity, EntryTransitionResults

from .counter_placement import CounterPlacementResult
from .entry_keyword_grants import EntryKeywordGrant

if TYPE_CHECKING:
    from .continuous_effect_state import ResolutionEffectSource


@dataclass(frozen=True, slots=True)
class EntryCharacteristicAddition:
    """One resolving source's characteristics on actual battlefield arrivals."""

    source: ResolutionEffectSource
    colors: tuple[str, ...]
    creature_subtypes: tuple[str, ...]
    prospective: bool = False
    creature_base_stats: tuple[int, int] | None = None

    def __post_init__(self) -> None:
        EntryCharacteristicPlans.validate(self)


def prospective_entry_characteristics(host, *, card, enter_face, addition):
    return EntryCharacteristicPlans.prospective(host, card, enter_face, addition)


def prepare_entry_characteristic_additions(state, changes, additions):
    return EntryCharacteristicPlans.prepare(state, changes, additions)


def prepare_simultaneous_entries(state, changes, additions, tapped_by_object):
    return EntryCharacteristicPlans.batch(state, changes, additions, tapped_by_object)


def commit_entry_characteristic_additions(host, prepared):
    EntryCharacteristicPlans.commit(host, prepared)


class PreparedEntryResult(Protocol):
    event: Any
    effects: Sequence[Any]
    journal: Sequence[Any]
    keyword_grants: Sequence[EntryKeywordGrant]


def prospective_zone_entry(host, card, enter_face, face_down, battlefield_entry, *, cloaked, type_setting):
    return EntryCharacteristicPlans.prospective_zone(host, card, enter_face, face_down, battlefield_entry, cloaked, type_setting)


def with_copy_entry_preview(host, card, replacement, characteristics, type_line, enchant_spec, type_setting):
    return EntryCharacteristicPlans.copy_preview(host, card, replacement, characteristics, type_line, enchant_spec, type_setting)


def commit_entry_designations(
    host: Any,
    card: Any,
    *,
    color: str | None,
    creature_type: str | None,
    card_name: str | None = None,
    faction: str | None = None,
    basic_land_type: str | None = None,
    jeskai_temur_faction: str | None = None,
    temur_sultai_faction: str | None = None,
    number: str | None = None,
) -> None:
    EntryTransitionResults.designate(host, card, {
        "color": color, "creature_type": creature_type, "card_name": card_name,
        "faction": faction, "basic_land_type": basic_land_type,
        "jeskai_temur_faction": jeskai_temur_faction,
        "temur_sultai_faction": temur_sultai_faction, "number": number,
    })


def commit_prepared_copy_values(prepared, card, *, error_type, preserve_physical_face=False):
    EntryCopyIdentity.commit(prepared, card, error_type, preserve_physical_face)


def install_copiable_values(card, values, *, error_type, preserve_physical_face):
    EntryCopyIdentity.install(card, values, error_type, preserve_physical_face)


def retain_linked_copy_forms(card):
    EntryCopyIdentity.retain(card)


def install_copy_history(card, history):
    EntryCopyIdentity.install_history(card, history)


def begin_face_status_copy(card, values):
    EntryCopyIdentity.begin(card, values)


def record_temporary_copy(card, values, *, timestamp=0):
    EntryCopyIdentity.temporary(card, values, timestamp)


def record_persistent_copy(card, values, *, host):
    EntryCopyIdentity.persistent(card, values, host)


def expire_copy_scope(card, scope):
    EntryCopyIdentity.expire(card, scope)


def reset_scoped_copy_on_departure(card):
    EntryCopyIdentity.depart(card)


def commit_prepared_entry_identity_results(prepared, card, *, error_type, preserve_physical_face=False, host=None):
    EntryTransitionResults.identity(prepared, card, error_type, preserve_physical_face, host)


def commit_prepared_entry_results(
    host: Any, prepared: PreparedEntryResult, card: Any, *,
    reason: str, log: bool, error_type: type[Exception],
) -> tuple[CounterPlacementResult, ...]:
    return EntryTransitionResults.commit(host, prepared, card, reason, log, error_type)


def validate_pending_amplify_reveals(host, batch, effects, selection, *, error_type):
    EntryTransitionResults.amplify(host, batch, effects, selection, error_type)


__all__ = ["PreparedEntryResult", "commit_prepared_entry_results", "validate_pending_amplify_reveals"]
