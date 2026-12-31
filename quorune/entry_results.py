from __future__ import annotations

"""Python model boundaries for native zone-entry and retained copy results."""

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Literal, Mapping, Protocol, Sequence

from .native_rules import native
EntryCharacteristicPlans = native.EntryCharacteristicPlans
EntryCopyIdentity = native.EntryCopyIdentity
EntryTransitionResults = native.EntryTransitionResults

from .counter_placement import CounterPlacementResult
from .entry_keyword_grants import EntryKeywordGrant

if TYPE_CHECKING:
    from .continuous_effect_state import ResolutionEffectSource


@dataclass(frozen=True, slots=True)
class EntryFacePlan:
    """CR 712.11. A None destination leaves the current incarnation untouched."""

    destination: Literal["battlefield", "graveyard"] | None
    face: str | None = None


def prohibited_entry_type(types: set[str]) -> bool:
    """CR 400.4a applies to the prospective face, including batch arrivals."""
    return bool(types.intersection({"instant", "sorcery"}))


def plan_entry_face(
    record: Any, *, origin: str, face: str | None = None,
    instruction: Literal["transformed", "converted"] | None = None,
) -> EntryFacePlan:
    """Resolve physical face-up entry before replacements, independently of targeting.

    The stack caller supplies the spell's selected face. Graveyard uses the
    ordinary owner-zone move. Neither failure outcome schedules an ETB.
    """
    from .characteristic_evaluation import type_parts
    from .external_entry_state_model import PERMANENT_CARD_TYPES

    stay = EntryFacePlan(None)
    if getattr(record, "layout", None) not in {"transform", "modal_dfc"}:
        return stay if instruction is not None else EntryFacePlan("battlefield", face)

    faces = getattr(record, "faces", None)
    if not isinstance(faces, (tuple, list)) or len(faces) != 2:
        return stay
    if not all(isinstance(row, Mapping) for row in faces):
        return stay
    names = tuple(row.get("name") for row in faces)
    if not all(type(name) is str and name.strip() for name in names) or names[0] == names[1]:
        return stay
    if instruction is not None:
        if instruction not in ("transformed", "converted") or face is not None:
            return stay
        face = names[1]
    elif face is None and origin != "stack":
        face = names[0]
    if face not in names:
        return stay
    line = faces[names.index(face)].get("type_line")
    if type(line) is not str:
        return stay
    types = type_parts(line)[0]
    if prohibited_entry_type(types):
        return EntryFacePlan("graveyard") if origin == "stack" else stay
    return EntryFacePlan("battlefield", face) if types & PERMANENT_CARD_TYPES else stay


@dataclass(frozen=True, slots=True)
class EntryCharacteristicAddition:
    """One resolving source's characteristics on actual battlefield arrivals."""

    source: ResolutionEffectSource
    colors: tuple[str, ...]
    creature_subtypes: tuple[str, ...]
    prospective: bool = False
    creature_base_stats: tuple[int, int] | None = None
    assimilate: bool = False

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


def temporary_copy_timestamp(host, recipients: Sequence[Any]) -> int:
    """Allocate a single timestamp for the whole resolving copy instruction."""
    if any(EntryCopyIdentity.requires_temporary_timestamp(card) for card in recipients):
        return host._next_zone_timestamp()
    return 0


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
