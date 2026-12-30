from __future__ import annotations
from .value_codec import record_to_dict as _value_record_to_dict

from .discard_effect_origin import DiscardEffectOrigin

from collections.abc import Mapping
from dataclasses import dataclass
from enum import Enum
import hashlib
import re
from typing import Any, Literal, Sequence

from .characteristic_evaluation import type_parts
from .counter_names import normalized_counter_name
from .errors import GameRuleError
from .replacement.immutable import (
    FrozenMap,
    ImmutableValueError,
    thaw_value,
)
from .util import stable_json
from .composition_departure import CompositionZoneFact


ZoneEventSourceTiming = Literal["before", "after"]
_SACRIFICE_TRANSITION_KIND = "sacrifice"

COUNTER_DESTINATION_FIELD = "counter_destination"
COUNTER_DESTINATION_CAPABILITY = "stack.counter.destination_replacement"
COUNTER_SUSPEND_DESTINATION = "exile_with_suspend"
COUNTER_SUSPEND_CAPABILITY = "stack.counter.exile_with_suspend"
COUNTER_SPELLJACK_DESTINATION = "exile_free_play"
_COUNTER_DESTINATIONS = {
    "exile": ("exile", "top"),
    COUNTER_SUSPEND_DESTINATION: ("exile", "top"),
    COUNTER_SPELLJACK_DESTINATION: ("exile", "top"),
    "owner_hand": ("hand", "top"),
    "library_top": ("library", "top"),
    "library_bottom": ("library", "bottom"),
}


def counter_destination_fields(value: Any) -> tuple[str, str]:
    if type(value) is not str or value not in _COUNTER_DESTINATIONS:
        raise ValueError("Unsupported countered-spell destination")
    return _COUNTER_DESTINATIONS[value]


def counter_destination_payload_dependencies(value: Mapping[str, Any]) -> tuple[str, ...]:
    if COUNTER_DESTINATION_FIELD not in value:
        return ()
    if value.get("op") not in {"counter_stack_target", "counter_unless_pay"}:
        raise ValueError("Countered-spell destinations require their stack counter owner")
    destination = value[COUNTER_DESTINATION_FIELD]
    counter_destination_fields(destination)
    if destination == COUNTER_SUSPEND_DESTINATION:
        if value.get("op") != "counter_stack_target":
            raise ValueError("A suspended counter destination requires the fixed spell counter")
        return (COUNTER_DESTINATION_CAPABILITY, COUNTER_SUSPEND_CAPABILITY)
    if destination == COUNTER_SPELLJACK_DESTINATION:
        if value.get("op") != "counter_stack_target":
            raise ValueError("A free-play exile counter requires the fixed spell counter")
        return (
            COUNTER_DESTINATION_CAPABILITY,
            "stack.counter.effect",
            "target.revalidate_resolution",
            "zone.change.destination_replacement",
            "casting.permission.one_shot_exile_without_mana",
            "casting.lifecycle.fixed_zone_cast",
        )
    return (COUNTER_DESTINATION_CAPABILITY,)


class ZoneTransitionKind(str, Enum):
    """Closed semantic cause needed by normalized zone-event derivation."""

    ORDINARY = "ordinary"
    COUNTERED_SPELL = "countered_spell"
    DISCARD = "discard"
    SACRIFICE = _SACRIFICE_TRANSITION_KIND


class ZoneTriggerEventError(ValueError):
    """A normalized zone-change trigger occurrence is malformed."""


_EXILE_ZONE = "exile"
_LIBRARY_ZONE = "library"
VISIBLE_OBJECT_PUT_INTO_HAND_OR_LIBRARY_EVENT = "object.put_into_hand_or_library"
_ZONE_CHANGE_DESTINATIONS = frozenset(
    {_LIBRARY_ZONE, "hand", "battlefield", "graveyard", _EXILE_ZONE, "command", "outside"}
)
BATTLEFIELD_NONDEATH_DESTINATIONS = tuple(sorted(
    _ZONE_CHANGE_DESTINATIONS - {"battlefield", "graveyard", "outside"}
))


def validate_zone_transition_request(
    cards: Mapping[str, Any],
    object_id: str,
    destination: Any,
    transition_kind: Any,
) -> Any:
    """Fail before mutation when a committed move has an invalid event cause."""

    if destination not in _ZONE_CHANGE_DESTINATIONS:
        raise GameRuleError(f"Unsupported destination {destination}")
    if not isinstance(transition_kind, ZoneTransitionKind):
        raise GameRuleError("Zone transitions require a supported typed event kind")
    card = cards[object_id]
    if getattr(card, "object_kind", "card") == "dungeon":
        raise GameRuleError("A dungeon moves only through its Venture and completion rules")
    if transition_kind is ZoneTransitionKind.COUNTERED_SPELL and card.zone != "stack":
        raise GameRuleError(
            "Only a physical spell on the stack can use the countered-spell transition"
        )
    if transition_kind is ZoneTransitionKind.SACRIFICE and card.zone != "battlefield":
        raise GameRuleError(
            "Only a battlefield permanent can use the sacrifice transition"
        )
    if transition_kind is ZoneTransitionKind.DISCARD and (
        card.zone != "hand" or destination != "graveyard"
    ):
        raise GameRuleError(
            "Only a requested hand-to-graveyard move can use the discard transition"
        )
    return card


def normalized_transition_kind_map(
    changes: Sequence[tuple[str, str]],
    values: Mapping[str, ZoneTransitionKind] | None,
    *, discard_effect_origin: DiscardEffectOrigin | None = None,
) -> dict[str, ZoneTransitionKind]:
    """Validate closed per-object transition causes for one move batch."""

    if values is not None and not isinstance(values, Mapping):
        raise GameRuleError("Simultaneous transition kinds require an object mapping")
    result = {} if values is None else dict(values)
    changed_ids = {object_id for object_id, _destination in changes}
    if not set(result).issubset(changed_ids) or any(
        not isinstance(value, ZoneTransitionKind)
        for value in result.values()
    ):
        raise GameRuleError(
            "Simultaneous transition kinds must be typed and name changed objects"
        )
    if discard_effect_origin is not None:
        discard_destinations = [dest for object_id, dest in changes
                                if result.get(object_id) is ZoneTransitionKind.DISCARD]
        if (not isinstance(discard_effect_origin, DiscardEffectOrigin)
                or not discard_destinations or any(dest != "graveyard" for dest in discard_destinations)):
            raise GameRuleError("Discard effect provenance requires a committed discard in the batch")
    return result


def cost_transition_kind(log_kind: str) -> ZoneTransitionKind:
    return {
        "discard": ZoneTransitionKind.DISCARD,
        "sacrifice": ZoneTransitionKind.SACRIFICE,
    }.get(str(log_kind), ZoneTransitionKind.ORDINARY)


def uniform_transition_kind_map(
    object_ids: Sequence[str],
    kind: ZoneTransitionKind,
) -> dict[str, ZoneTransitionKind]:
    if not isinstance(kind, ZoneTransitionKind):
        raise GameRuleError("Uniform zone transition kind must be typed")
    return {str(object_id): kind for object_id in object_ids}


def normalized_library_position(
    destination: str,
    position: str | int,
) -> str | int | None:
    """Normalize a library insertion request, or ignore it for another zone."""

    if destination != _LIBRARY_ZONE:
        return None
    if isinstance(position, bool):
        raise GameRuleError(
            "Library position must be top, bottom, or a positive N"
        )
    if isinstance(position, int):
        if position < 1:
            raise GameRuleError(
                "Nth-from-top library position must be positive"
            )
        return position
    normalized = str(position).strip().casefold()
    if normalized not in {"top", "bottom"}:
        raise GameRuleError(
            "Library position must be top, bottom, or a positive N"
        )
    return normalized


def _string(value: Any, *, field: str) -> str:
    if type(value) is not str or not value:
        raise ZoneTriggerEventError(f"{field} must be a nonempty string")
    return value


def _optional_string(value: Any, *, field: str) -> str | None:
    if value is None:
        return None
    return _string(value, field=field)


def _string_tuple(value: Any, *, field: str) -> tuple[str, ...]:
    if not isinstance(value, (list, tuple)):
        raise ZoneTriggerEventError(f"{field} must be an array")
    result = tuple(
        _string(item, field=f"{field}[{index}]")
        for index, item in enumerate(value)
    )
    if len(set(result)) != len(result):
        raise ZoneTriggerEventError(f"{field} must not contain duplicates")
    return result


@dataclass(frozen=True, slots=True)
class ZoneChangeOccurrence:
    """Immutable CR 603.6 facts captured around one committed zone change."""

    object_id: str
    card_ref: str
    owner: str
    origin: str
    destination: str
    previous_controller: str
    current_controller: str
    previous_logical_object_id: str
    current_logical_object_id: str
    zone_change_counter: int
    token: bool
    card_object: bool
    previous_characteristics: FrozenMap
    current_characteristics: FrozenMap
    previous_copy_snapshot: Mapping[str, Any] | None = None
    current_copy_snapshot: Mapping[str, Any] | None = None
    previous_attachments: tuple[str, ...] = ()
    previous_attached_to: str | None = None
    tapped: bool = False
    cause: str = ""
    transition_kind: ZoneTransitionKind = ZoneTransitionKind.ORDINARY
    read_ahead_chapter: int | None = None
    cast_option: str | None = None
    schema_version: int = 1
    previous_counters: Mapping[str, int] | None = None
    current_counters: Mapping[str, int] | None = None
    paid_entry_copy: Mapping[str, Any] | None = None
    multikicker_paid: Mapping[str, Any] | None = None
    paired_kicker_paid: Mapping[str, Any] | None = None
    declared_cast_costs: Mapping[str, Any] | None = None
    source_entry_cast_information: Mapping[str,Any] | None = None
    source_entry_x_information: Mapping[str,Any] | None = None
    composition: CompositionZoneFact | Mapping[str,Any] | None = None
    paid_alternative_entry_information: Mapping[str,Any] | None = None
    madness_entry_information: Mapping[str, Any] | None = None
    variable_kicker_entry_information: Mapping[str, Any] | None = None
    discard_effect_origin: DiscardEffectOrigin | None = None
    putting_player: str | None = None
    exiling_controller: str | None = None
    discard_was_revealed: bool = False
    origin_visible_to_all: bool | None = None

    def __post_init__(self) -> None:
        for field in (
            "object_id",
            "card_ref",
            "owner",
            "origin",
            "destination",
            "previous_controller",
            "current_controller",
            "previous_logical_object_id",
            "current_logical_object_id",
        ):
            _string(getattr(self, field), field=f"zone_occurrence.{field}")
        if type(self.zone_change_counter) is not int or self.zone_change_counter < 0:
            raise ZoneTriggerEventError(
                "zone_occurrence.zone_change_counter must be a nonnegative integer"
            )
        for field in ("token", "card_object", "tapped"):
            if type(getattr(self, field)) is not bool:
                raise ZoneTriggerEventError(
                    f"zone_occurrence.{field} must be a boolean"
                )
        if type(self.discard_was_revealed) is not bool or (self.discard_was_revealed and (
            self.transition_kind is not ZoneTransitionKind.DISCARD or self.origin != "hand"
        )):
            raise ZoneTriggerEventError("A public replacement reveal must belong to an actual hand discard")
        if self.origin_visible_to_all is not None and type(self.origin_visible_to_all) is not bool:
            raise ZoneTriggerEventError(
                "zone_occurrence.origin_visible_to_all must be a boolean or null"
            )
        if type(self.cause) is not str:
            raise ZoneTriggerEventError("zone_occurrence.cause must be a string")
        if not isinstance(self.transition_kind, ZoneTransitionKind):
            raise ZoneTriggerEventError(
                "zone_occurrence.transition_kind must be a supported typed value"
            )
        if self.putting_player is not None:
            _string(self.putting_player, field="zone_occurrence.putting_player")
            if self.origin == "battlefield" or self.destination != "battlefield":
                raise ZoneTriggerEventError("Putting-player authority requires a committed battlefield entry")
        if self.exiling_controller is not None:
            _string(self.exiling_controller, field="zone_occurrence.exiling_controller")
            if self.destination != "exile":
                raise ZoneTriggerEventError("Exiling-controller authority requires a committed exile transition")
        if self.discard_effect_origin is not None and (
            not isinstance(self.discard_effect_origin, DiscardEffectOrigin)
            or self.transition_kind is not ZoneTransitionKind.DISCARD or self.origin != "hand"
            or not self.card_object or self.token
            or self.previous_logical_object_id == self.current_logical_object_id
        ):
            raise ZoneTriggerEventError("A discard effect origin must describe one committed hand discard")
        if self.composition is not None:
            fact=CompositionZoneFact.from_dict(self.composition) if isinstance(self.composition,Mapping) else self.composition
            if not isinstance(fact,CompositionZoneFact):raise ZoneTriggerEventError('Composition event facts must be typed')
            fact.validate_occurrence(self)
            object.__setattr__(self,'composition',fact)
        if self.read_ahead_chapter is not None and (
            type(self.read_ahead_chapter) is not int
            or self.read_ahead_chapter < 1
        ):
            raise ZoneTriggerEventError(
                "zone_occurrence.read_ahead_chapter must be positive or null"
            )
        object.__setattr__(self, 'paid_entry_copy', _validated_cast_metadata(self))
        object.__setattr__(self, 'multikicker_paid', _validated_multikicker_metadata(self))
        object.__setattr__(self, 'paired_kicker_paid', _validated_paired_kicker_metadata(self))
        object.__setattr__(self, 'declared_cast_costs', _validated_declared_cast_cost_metadata(self))
        object.__setattr__(self,'source_entry_cast_information',_validated_source_entry_cast_information(self))
        object.__setattr__(self,'source_entry_x_information',_validated_source_entry_x_information(self))
        from .paid_alternative_cast_model import validated_paid_entry_occurrence
        try:object.__setattr__(self,'paid_alternative_entry_information',validated_paid_entry_occurrence(self))
        except (ValueError,TypeError) as exc:raise ZoneTriggerEventError(str(exc)) from exc
        from .rules.etb_if_madness_paid_return_gy import validated_madness_entry_occurrence
        try: object.__setattr__(self, 'madness_entry_information', validated_madness_entry_occurrence(self))
        except (ValueError,TypeError) as exc:raise ZoneTriggerEventError(str(exc)) from exc
        from .rules.variable_kicker_effects import validated_variable_kicker_entry_occurrence
        try: object.__setattr__(self, 'variable_kicker_entry_information', validated_variable_kicker_entry_occurrence(self))
        except (ValueError,TypeError) as exc:raise ZoneTriggerEventError(str(exc)) from exc
        if type(self.schema_version) is not int or self.schema_version not in {1, 2}:
            raise ZoneTriggerEventError(
                "Unsupported zone-trigger occurrence schema version"
            )
        for field in ("previous_counters", "current_counters"):
            counters = getattr(self, field)
            if self.schema_version == 1:
                if counters is not None:
                    raise ZoneTriggerEventError("Counter occurrence facts require schema version 2")
                continue
            if not isinstance(counters, Mapping) or any(
                type(name) is not str or not name.strip()
                or normalized_counter_name(name) != name
                or type(count) is not int or count < 0
                for name, count in counters.items()
            ):
                raise ZoneTriggerEventError(f"zone_occurrence.{field} requires canonical nonnegative counter facts")
            object.__setattr__(self, field, FrozenMap(counters))
        for field in ("previous_characteristics", "current_characteristics"):
            value = getattr(self, field)
            if not isinstance(value, Mapping):
                raise ZoneTriggerEventError(
                    f"zone_occurrence.{field} must be an object"
                )
            if not isinstance(value, FrozenMap):
                try:
                    value = FrozenMap(value)
                except ImmutableValueError as exc:
                    raise ZoneTriggerEventError(
                        f"zone_occurrence.{field} is not canonical"
                    ) from exc
                object.__setattr__(self, field, value)
        for field in ("previous_copy_snapshot", "current_copy_snapshot"):
            value = getattr(self, field)
            if value is not None:
                if not isinstance(value, Mapping):
                    raise ZoneTriggerEventError("Copiable occurrence snapshot must be an object")
                object.__setattr__(self, field, FrozenMap(value))
        if not isinstance(self.previous_attachments, tuple):
            object.__setattr__(
                self,
                "previous_attachments",
                _string_tuple(
                    self.previous_attachments,
                    field="zone_occurrence.previous_attachments",
                ),
            )
        else:
            _string_tuple(
                self.previous_attachments,
                field="zone_occurrence.previous_attachments",
            )
        _optional_string(
            self.previous_attached_to,
            field="zone_occurrence.previous_attached_to",
        )

        if self.object_id in self.previous_attachments or self.previous_attached_to == self.object_id:
            raise ZoneTriggerEventError("A departing object cannot be attached to itself")

    def to_dict(self) -> dict[str, Any]:
        result = {
            "schema_version": self.schema_version,
            "object_id": self.object_id,
            "card_ref": self.card_ref,
            "owner": self.owner,
            "origin": self.origin,
            "destination": self.destination,
            "previous_controller": self.previous_controller,
            "current_controller": self.current_controller,
            "previous_logical_object_id": self.previous_logical_object_id,
            "current_logical_object_id": self.current_logical_object_id,
            "zone_change_counter": self.zone_change_counter,
            "token": self.token,
            "card_object": self.card_object,
            "previous_characteristics": thaw_value(
                self.previous_characteristics
            ),
            "current_characteristics": thaw_value(
                self.current_characteristics
            ),
            "previous_attachments": list(self.previous_attachments),
            "previous_attached_to": self.previous_attached_to,
            "tapped": self.tapped,
            "cause": self.cause,
        }
        # Preserve historical ordinary occurrence fingerprints while making
        # semantic transition causes explicit and replay-stable.
        if self.schema_version == 2:
            result["previous_counters"] = thaw_value(self.previous_counters)
            result["current_counters"] = thaw_value(self.current_counters)
        if self.transition_kind is not ZoneTransitionKind.ORDINARY:
            result["transition_kind"] = self.transition_kind.value
        if self.read_ahead_chapter is not None:
            result["read_ahead_chapter"] = self.read_ahead_chapter
        if self.cast_option is not None:
            result["cast_option"] = self.cast_option
        if self.paid_entry_copy is not None:
            result['paid_entry_copy'] = thaw_value(self.paid_entry_copy)
        if self.declared_cast_costs is not None:
            result['declared_cast_costs'] = thaw_value(self.declared_cast_costs)
        if self.multikicker_paid is not None:
            result['multikicker_paid'] = thaw_value(self.multikicker_paid)
        if self.paired_kicker_paid is not None:
            result['paired_kicker_paid'] = thaw_value(self.paired_kicker_paid)
        if self.source_entry_cast_information is not None:
            result['source_entry_cast_information']=thaw_value(self.source_entry_cast_information)
        if self.source_entry_x_information is not None:result['source_entry_x_information']=thaw_value(self.source_entry_x_information)
        if self.paid_alternative_entry_information is not None:
            result['paid_alternative_entry_information']=thaw_value(self.paid_alternative_entry_information)
        if self.madness_entry_information is not None:
            result['madness_entry_information'] = thaw_value(self.madness_entry_information)
        if self.variable_kicker_entry_information is not None:
            result['variable_kicker_entry_information'] = thaw_value(self.variable_kicker_entry_information)
        if self.previous_copy_snapshot is not None:
            result["previous_copy_snapshot"] = thaw_value(self.previous_copy_snapshot)
        if self.current_copy_snapshot is not None:
            result["current_copy_snapshot"] = thaw_value(self.current_copy_snapshot)
        if self.composition is not None:result['composition']=self.composition.to_dict()
        if self.discard_effect_origin is not None:
            result["discard_effect_origin"] = self.discard_effect_origin.to_dict()
        if self.putting_player is not None:
            result["putting_player"] = self.putting_player
        if self.discard_was_revealed:
            result["discard_was_revealed"] = True
        if self.origin_visible_to_all is not None:
            result["origin_visible_to_all"] = self.origin_visible_to_all
        return result

    @property
    def fingerprint(self) -> str:
        return hashlib.sha256(
            stable_json(self.to_dict()).encode("utf-8")
        ).hexdigest()


def _validated_source_entry_cast_information(occurrence):
    value=occurrence.source_entry_cast_information
    if value is None:return None
    from .source_entry_cast_information import EntryCastInformation
    from .continuous_effect_model import ContinuousObjectIdentity
    info=EntryCastInformation.from_dict(value)
    if (occurrence.destination!='battlefield' or info.source!=ContinuousObjectIdentity(
            occurrence.object_id,occurrence.current_logical_object_id)
            or info.cast is not None and (occurrence.origin!='stack'
                or info.cast.stack_logical_object_id!=occurrence.previous_logical_object_id)
            or info.mana_spent_counts is not None and (occurrence.origin != "stack"
                or info.mana_spent_counts.logical_object_id != occurrence.previous_logical_object_id)):
        raise ZoneTriggerEventError('Source-entry information differs from the actual committed entry')
    return FrozenMap(info.to_dict())


def _validated_source_entry_x_information(occurrence):
    if occurrence.source_entry_x_information is None:return None
    from .ravenous_model import EntryXInformation
    try:info=EntryXInformation.from_dict(occurrence.source_entry_x_information)
    except (ValueError,TypeError) as exc:raise ZoneTriggerEventError(str(exc)) from exc
    if (occurrence.destination!='battlefield' or info.object_id!=occurrence.object_id
            or info.logical_object_id!=occurrence.current_logical_object_id
            or occurrence.origin!='stack' and info.amount!=0):raise ZoneTriggerEventError('Entry X differs from the committed incarnation')
    return FrozenMap(info.to_dict())


def _validated_declared_cast_cost_metadata(occurrence):
    if occurrence.declared_cast_costs is None:return None
    from .declared_cast_cost_model import DeclaredCastCostFacts
    if occurrence.origin != 'stack' or occurrence.destination != 'battlefield':
        raise ZoneTriggerEventError('Declared casting facts require stack-to-battlefield entry')
    try:return FrozenMap(DeclaredCastCostFacts.from_dict(occurrence.declared_cast_costs).to_dict())
    except (TypeError, ValueError) as exc:raise ZoneTriggerEventError(str(exc)) from exc


def _validated_cast_metadata(occurrence):
    if occurrence.cast_option is not None and (type(occurrence.cast_option) is not str or not occurrence.cast_option):
        raise ZoneTriggerEventError('zone_occurrence.cast_option must be nonempty or null')
    if occurrence.paid_entry_copy is None:
        return None
    from .paid_entry_copy_model import validate_paid_entry_copy_fact
    if occurrence.origin != 'stack' or occurrence.destination != 'battlefield':
        raise ZoneTriggerEventError('Paid entry copy facts require stack-to-battlefield entry')
    try:
        return FrozenMap(validate_paid_entry_copy_fact(occurrence.paid_entry_copy))
    except (TypeError, ValueError) as exc:
        raise ZoneTriggerEventError(str(exc)) from exc


def _validated_multikicker_metadata(occurrence):
    if occurrence.multikicker_paid is None:
        return None
    from .multikicker_model import validate_multikicker_fact
    if (occurrence.origin != 'stack' or occurrence.destination != 'battlefield'
            or occurrence.cast_option != 'kicked'):
        raise ZoneTriggerEventError('Multikicker facts require their resolving kicked spell entry')
    try:
        return FrozenMap(validate_multikicker_fact(occurrence.multikicker_paid))
    except (TypeError, ValueError) as exc:
        raise ZoneTriggerEventError(str(exc)) from exc


def _validated_paired_kicker_metadata(occurrence):
    if occurrence.paired_kicker_paid is None:
        return None
    from .paired_kicker import PairedKickerPaid
    if (occurrence.origin != 'stack' or occurrence.destination != 'battlefield'
            or occurrence.cast_option != 'kicked'):
        raise ZoneTriggerEventError('Paired kicker facts require their resolving kicked spell entry')
    try:
        return FrozenMap(PairedKickerPaid.from_dict(occurrence.paired_kicker_paid).to_dict())
    except (TypeError, ValueError) as exc:
        raise ZoneTriggerEventError(str(exc)) from exc


@dataclass(frozen=True, slots=True)
class NormalizedZoneTriggerEvent:
    """One closed event kind derived from a committed zone occurrence."""

    kind: str
    source_timing: ZoneEventSourceTiming
    context: FrozenMap

    def __post_init__(self) -> None:
        _string(self.kind, field="zone_trigger_event.kind")
        if self.source_timing not in {"before", "after"}:
            raise ZoneTriggerEventError(
                "zone_trigger_event.source_timing must be before or after"
            )
        if not isinstance(self.context, FrozenMap):
            object.__setattr__(self, "context", FrozenMap(self.context))

    def to_dict(self) -> dict[str, Any]:
        return _value_record_to_dict(self, __class__, convert={'context': 'thaw'})


def _paid_alternative_entry_context(occurrence: ZoneChangeOccurrence) -> dict[str, Any]:
    """Project the separately sealed payment receipt into normalized event facts."""
    if occurrence.paid_alternative_entry_information is None:
        return {}
    from .paid_alternative_cast_model import PaidAlternativeEntryInformation, PAID_ALTERNATIVE_ENTRY_CONDITION
    info = PaidAlternativeEntryInformation.from_dict(occurrence.paid_alternative_entry_information)
    return {
        "paid_alternative_entry_information": info.to_dict(),
        PAID_ALTERNATIVE_ENTRY_CONDITION: info.fact.method if info.fact.paid else None,
    }


def _type_parts(characteristics: Mapping[str, Any]) -> tuple[set[str], set[str]]:
    types, subtypes, _supertypes = type_parts(
        str(characteristics.get("type_line") or "")
    )
    return types, subtypes


def _public_numeric_power(characteristics: Mapping[str, Any], field: str = "power") -> int | None:
    """Read a sealed integer statistic without re-entering characteristic evaluation."""

    value = characteristics.get(field)
    if type(value) is int:
        return value
    if isinstance(value, float) and value.is_integer():
        return int(value)
    if isinstance(value, str) and re.fullmatch(r"-?[0-9]+", value.strip()):
        return int(value.strip())
    return None


def _public_colors(characteristics: Mapping[str, Any]) -> list[str]:
    values = characteristics.get("colors") or ()
    if isinstance(values, (str, bytes)):
        return []
    return sorted(
        {
            str(value).strip().upper()
            for value in values
            if str(value).strip().upper() in {"W", "U", "B", "R", "G"}
        }
    )


def sealed_public_characteristic_facts(
    characteristics: Mapping[str, Any],
) -> dict[str, Any]:
    """Normalize public facts from one already-sealed characteristic view."""
    from .permanent_event_state_model import ZONE_EVENT_NUMERICS_KEY, sealed_permanent_state_context

    types, subtypes, supertypes = type_parts(str(characteristics.get("type_line") or ""))
    numerics = characteristics.get(ZONE_EVENT_NUMERICS_KEY, characteristics)
    return {
        **sealed_permanent_state_context(characteristics),
        "types": sorted(types),
        "subtypes": sorted(subtypes),
        "colors": _public_colors(characteristics),
        "power": _public_numeric_power(numerics),
        "toughness": _public_numeric_power(numerics, "toughness"),
        "supertypes": sorted(supertypes),
        "keywords": sorted(str(value).casefold() for value in characteristics.get("keywords", ()) or ()),
        "mana_value": float(characteristics.get("mana_value", 0) or 0),
    }


def _state_timed_zone_events(occurrence,events):
    from .permanent_event_state_model import PERMANENT_EVENT_STATE_PREFIX,sealed_permanent_state_context
    current=sealed_permanent_state_context(occurrence.current_characteristics)
    result=[]
    for event in events:
        if event.source_timing=='after':
            context={key:value for key,value in event.context.items() if not key.startswith(PERMANENT_EVENT_STATE_PREFIX)}
            context.update(current)
            event=NormalizedZoneTriggerEvent(event.kind,event.source_timing,FrozenMap(context))
        result.append(event)
    return tuple(result)


def _committed_discard_context(occurrence, event_context):
    if occurrence.discard_effect_origin is None:
        return event_context
    return {**event_context, "discard_effect_origin": occurrence.discard_effect_origin.to_dict()}


def _normalized_battlefield_entry_events(occurrence: ZoneChangeOccurrence, common):
    """All entry notifications share the same post-layer object and state."""
    common = dict(common)
    # A previous incarnation's counters and copy data never carry across zones.
    common.pop("counter_names", None)
    common.pop("copiable_snapshot", None)
    result = []
    current_facts = sealed_public_characteristic_facts(
        occurrence.current_characteristics
    )
    current_types = set(current_facts["types"])
    entered = {
        **common,
        "controller": occurrence.current_controller,
        **current_facts,
        **({"counter_names": sorted(name for name, count in occurrence.current_counters.items() if count > 0)}
           if occurrence.current_counters is not None else {}),
        "attachments": [],
        "attached_to": None,
        "tapped": occurrence.tapped,
        "card_object_identity": occurrence.current_logical_object_id,
        **({"putting_player": occurrence.putting_player} if occurrence.putting_player is not None else {}),
        **({"copiable_snapshot": dict(occurrence.current_copy_snapshot)} if occurrence.current_copy_snapshot is not None else {}),
    }
    result.append(
        NormalizedZoneTriggerEvent(
            "permanent.enter", "after", FrozenMap(entered)
        )
    )
    for card_type in ("artifact", "creature", "land", "enchantment"):
        if card_type in current_types:
            result.append(NormalizedZoneTriggerEvent(
                f"{card_type}.enter", "after", FrozenMap(entered),
            ))
    return result


def _owned_zone_exile_event(occurrence: ZoneChangeOccurrence, *, physical: bool):
    from .rules.event_subscriptions import OWNED_ZONE_EXILE_EVENT

    if (not physical or not occurrence.card_object or occurrence.token or occurrence.destination != "exile"
            or occurrence.origin not in {"library", "graveyard"}):
        return ()
    timing = "before" if occurrence.origin == "graveyard" else "after"
    # The trigger needs only the owner. In particular, a face-down arrival
    # must never expose the card's identity or its old library position.
    return (NormalizedZoneTriggerEvent(OWNED_ZONE_EXILE_EVENT, timing, FrozenMap({"owner": occurrence.owner})),)


def normalized_zone_trigger_events(
    occurrence: ZoneChangeOccurrence,
) -> tuple[NormalizedZoneTriggerEvent, ...]:
    """Derive the represented CR 603.6 event vocabulary without state access."""

    previous_facts = sealed_public_characteristic_facts(
        occurrence.previous_characteristics
    )
    previous_types = set(previous_facts["types"])
    common = {
        "card": occurrence.card_ref,
        "card_object_identity": occurrence.previous_logical_object_id,
        "card_zone_change_counter": occurrence.zone_change_counter,
        "owner": occurrence.owner,
        "controller": occurrence.current_controller,
        "previous_controller": occurrence.previous_controller,
        "from": occurrence.origin,
        "to": occurrence.destination,
        "cause": occurrence.cause,
        "token": occurrence.token,
        "attachments": list(occurrence.previous_attachments),
        "attached_to": occurrence.previous_attached_to,
        **previous_facts,
        **({"counter_names": sorted(name for name, count in occurrence.previous_counters.items() if count > 0)}
           if occurrence.previous_counters is not None else {}),
        **({"copiable_snapshot": dict(occurrence.previous_copy_snapshot)} if occurrence.previous_copy_snapshot is not None else {}),
    }
    if occurrence.cast_option is not None:
        common["cast_option"] = occurrence.cast_option
    if occurrence.source_entry_cast_information is not None:
        common['source_entry_cast_information']=thaw_value(occurrence.source_entry_cast_information)
    if occurrence.source_entry_x_information is not None:common['source_entry_x_information']=thaw_value(occurrence.source_entry_x_information)
    common.update(_paid_alternative_entry_context(occurrence))
    if occurrence.madness_entry_information is not None:
        from .rules.etb_if_madness_paid_return_gy import madness_entry_event_context
        common.update(madness_entry_event_context(occurrence))
    if occurrence.variable_kicker_entry_information is not None:
        from .rules.variable_kicker_effects import variable_kicker_entry_event_context
        common.update(variable_kicker_entry_event_context(occurrence))
    if occurrence.declared_cast_costs is not None:
        from .declared_cast_cost_model import DeclaredCastCostFacts
        common['declared_cast_cost_instances'] = list(DeclaredCastCostFacts.from_dict(occurrence.declared_cast_costs).chosen_instances())
    if occurrence.multikicker_paid is not None:
        common['multikicker_paid'] = thaw_value(occurrence.multikicker_paid)
    if occurrence.paired_kicker_paid is not None:
        common['paired_kicker_paid'] = thaw_value(occurrence.paired_kicker_paid)
    if occurrence.paid_entry_copy is not None:
        common['paid_entry_copy_instance'] = occurrence.paid_entry_copy['instance_id']
        common['paid_entry_copy_count'] = occurrence.paid_entry_copy['count']
    result: list[NormalizedZoneTriggerEvent] = []
    permanent=occurrence.composition is None or occurrence.composition.permanent_departure
    physical=occurrence.composition is None or occurrence.composition.physical_arrival
    if occurrence.composition is not None:common['composition']=occurrence.composition.to_dict()
    # CR 603.10a,e use the same pre-event subject even when ownership
    # and control differ or the destination was replaced.
    departure = {**common, "controller": occurrence.previous_controller}
    if permanent and occurrence.transition_kind is ZoneTransitionKind.SACRIFICE:
        result.append(
            NormalizedZoneTriggerEvent(
                "permanent.sacrificed", "before", FrozenMap(departure)
            )
        )
    if occurrence.transition_kind is ZoneTransitionKind.COUNTERED_SPELL:
        result.append(
            NormalizedZoneTriggerEvent(
                "spell.countered", "before", FrozenMap(departure)
            )
        )
        if occurrence.card_object and occurrence.destination == "graveyard":
            result.append(
                NormalizedZoneTriggerEvent(
                    "card.graveyard", "after", FrozenMap(common)
                )
            )
    if permanent and occurrence.origin == "battlefield" and occurrence.destination != "battlefield":
        result.append(
            NormalizedZoneTriggerEvent(
                "permanent.leave", "before", FrozenMap(departure)
            )
        )
        if occurrence.destination == "graveyard":
            if "creature" in previous_types:
                result.append(
                    NormalizedZoneTriggerEvent(
                        "creature.dies", "before", FrozenMap(departure)
                    )
                )
            if "artifact" in previous_types:
                result.append(
                    NormalizedZoneTriggerEvent(
                        "artifact.graveyard", "before", FrozenMap(departure)
                    )
                )
            result.append(
                NormalizedZoneTriggerEvent(
                    "permanent.graveyard", "before", FrozenMap(departure)
                )
            )
    if occurrence.origin == "graveyard" and occurrence.destination != "graveyard":
        result.append(
            NormalizedZoneTriggerEvent(
                "card.leave_graveyard", "before", FrozenMap(departure)
            )
        )
    if (
        permanent
        and occurrence.origin_visible_to_all is True
        and occurrence.destination in {"hand", "library"}
        and occurrence.origin != occurrence.destination
    ):
        result.append(
            NormalizedZoneTriggerEvent(
                VISIBLE_OBJECT_PUT_INTO_HAND_OR_LIBRARY_EVENT,
                "before",
                FrozenMap(departure),
            )
        )
    if occurrence.transition_kind is ZoneTransitionKind.DISCARD:
        result.append(
            NormalizedZoneTriggerEvent(
                "card.discarded", "after", FrozenMap(_committed_discard_context(occurrence, common))
            )
        )
    if occurrence.destination == "battlefield" and occurrence.origin != "battlefield":
        result.extend(_normalized_battlefield_entry_events(occurrence, common))
    if (physical and occurrence.card_object and not occurrence.token
            and occurrence.destination == 'graveyard' and occurrence.origin != 'graveyard'):
        entered_graveyard = {
            **common, **sealed_public_characteristic_facts(occurrence.current_characteristics),
            'card_object_identity': occurrence.current_logical_object_id,
            'attachments': [], 'attached_to': None,
        }
        entered_graveyard.pop('copiable_snapshot', None)
        entered_graveyard.pop('counter_names', None)
        if occurrence.current_copy_snapshot is not None:
            entered_graveyard['copiable_snapshot'] = dict(occurrence.current_copy_snapshot)
        if occurrence.current_counters is not None:
            entered_graveyard['counter_names'] = sorted(
                name for name, count in occurrence.current_counters.items() if count > 0
            )
        result.append(NormalizedZoneTriggerEvent('card.enter_graveyard', 'after', FrozenMap(entered_graveyard)))
    result.extend(_owned_zone_exile_event(occurrence, physical=physical))
    return _state_timed_zone_events(occurrence,result)


__all__ = [
    "NormalizedZoneTriggerEvent",
    "VISIBLE_OBJECT_PUT_INTO_HAND_OR_LIBRARY_EVENT",
    "ZoneChangeOccurrence",
    "ZoneTransitionKind",
    "cost_transition_kind",
    "uniform_transition_kind_map",
    "ZoneTriggerEventError",
    "normalized_library_position",
    "normalized_transition_kind_map",
    "normalized_zone_trigger_events",
    "sealed_public_characteristic_facts",
    "validate_zone_transition_request",
]
