from __future__ import annotations

from dataclasses import dataclass, field
from enum import IntEnum
from typing import Any, Iterable, Mapping, Sequence

from .immutable import FrozenMap, ImmutableValueError, thaw_value
from .operations import (
    PreventAmount,
    SetField,
    ReplacementOperation,
    ReplacementOperationError,
    lower_operation,
    operation_to_dict,
)


class ReplacementEffectError(ValueError):
    pass


COUNTER_REPLACEMENT_GENERATED_FIELD = "counter_replacement_generated"
COUNTER_PLACEMENT_ROUNDED_TO_ZERO_FIELD = "counter_placement_rounded_to_zero"
COUNTER_INSTRUCTION_ORDER_FIELD = "counter_instruction_order_version"


def _validate_shared_replacement_occurrence(effect, operations, decline_operations):
    from .face_status_copy import FACE_UP_COPY_EVENT, validate_face_up_copy_replacement

    if effect.event_kind == FACE_UP_COPY_EVENT:
        try:
            validate_face_up_copy_replacement(effect, operations, decline_operations)
        except (ValueError, TypeError) as exc:
            raise ReplacementEffectError(str(exc)) from exc
        return
    from ..rules.token_definition_alternatives import matches_token_definition_replacement_scope

    try:
        if matches_token_definition_replacement_scope(effect, operations, decline_operations):
            return
    except (TypeError, ValueError, KeyError) as exc:
        raise ReplacementEffectError(str(exc)) from exc
    if effect.occurrence_id is None:
        return
    if (type(effect.occurrence_id) is not str or not effect.occurrence_id
            or effect.event_kind != 'zone.change'
            or (effect.replacement_class is not ReplacementClass.ENTERS_COPY
                and effect.replacement_class is not ReplacementClass.OTHER)):
        raise ReplacementEffectError('Shared replacement occurrence requires an entry identity')
    from .tribute import OpenTributeEntryChoice
    if len(operations)==1 and isinstance(operations[0],OpenTributeEntryChoice):
        return  # The Tribute operation validator binds this entire shared scope.
    if effect.replacement_class is ReplacementClass.OTHER and (
            len(operations) != 1 or not isinstance(operations[0], SetField)
            or operations[0].field != 'tapped' or type(operations[0].value) is not bool
            or effect.conditions.get('destination') != {'eq': 'battlefield'}
            or effect.optional or decline_operations):
        raise ReplacementEffectError('Shared ordinary entry occurrence requires mandatory tap state')


def _validate_prevention_life_scope(effect, operations, decline_operations):
    bound = tuple(operation.life_gain_player for operation in (*operations, *decline_operations)
                  if isinstance(operation, PreventAmount) and operation.life_gain_player is not None)
    if not bound:
        return
    if (
        len(bound) != 1 or len(operations) != 1 or decline_operations
        or effect.event_kind != "damage" or effect.replacement_class is not ReplacementClass.OTHER
        or effect.optional or thaw_value(effect.conditions) != {
            "target_controller": {"eq": bound[0]}, "target_kind": {"in": ["player"]},
            "amount": {"not_in": [0]}, "combat": {"eq": False},
        }
    ):
        raise ReplacementEffectError("Prevention life gain requires one mandatory noncombat controller prevention")


def _validate_recipient_counter_prevention_scope(effect, operations, decline_operations):
    placing_players = tuple(
        operation.counter_placing_player for operation in (*operations, *decline_operations)
        if isinstance(operation, PreventAmount) and operation.counter_placing_player is not None
    )
    if not placing_players:
        return
    from ..damage_prevention_scope import other_controlled_creature_prevention_scope

    scope = other_controlled_creature_prevention_scope(effect.source_id)
    expected = {**scope.event_conditions(controller=placing_players[0]), "amount": {"not_in": [0]}}
    if (
        len(placing_players) != 1 or len(operations) != 1 or decline_operations
        or effect.event_kind != "damage" or effect.replacement_class is not ReplacementClass.OTHER
        or effect.optional or effect.application_group_id is not None or thaw_value(effect.conditions) != expected
    ):
        raise ReplacementEffectError("Prevention counters require one mandatory other-controlled-creature prevention")


def _validate_combat_prevention_draw_scope(effect, operations, decline_operations):
    marked = [operation for operation in (*operations, *decline_operations)
              if isinstance(operation, PreventAmount) and operation.draw_for_combat_players]
    if not marked:
        return
    conditions = thaw_value(effect.conditions)
    source = conditions.get("source_logical_object_id", {})
    logical_id = source.get("eq") if isinstance(source, dict) else None
    if (len(marked) != 1 or len(operations) != 1 or decline_operations or effect.optional
            or effect.event_kind != "damage" or effect.replacement_class is not ReplacementClass.OTHER
            or type(logical_id) is not str or not logical_id
            or not effect.effect_id.startswith("combat-prevention-draw:")
            or conditions != {"source_logical_object_id": {"eq": logical_id}, "combat": {"eq": True},
                              "target_kind": {"eq": "player"}, "amount": {"not_in": [0]}}):
        raise ReplacementEffectError("Prevention draws require the one granted source and a combat player recipient")


def _translate_error(exc: Exception) -> ReplacementEffectError:
    return ReplacementEffectError(str(exc))


def exact_fields(
    value: Mapping[str, Any], expected: set[str], *, field_name: str
) -> None:
    actual = set(value)
    if actual == expected:
        return
    missing = sorted(expected - actual)
    unknown = sorted(actual - expected)
    details: list[str] = []
    if missing:
        details.append("missing " + ", ".join(missing))
    if unknown:
        details.append("unknown " + ", ".join(unknown))
    raise ReplacementEffectError(
        f"Replacement {field_name} fields: {'; '.join(details)}"
    )


def sequence(value: Any, *, field_name: str) -> Sequence[Any]:
    if not isinstance(value, Sequence) or isinstance(value, (str, bytes)):
        raise ReplacementEffectError(
            f"Replacement {field_name} must be an array"
        )
    return value


def mapping_sequence(
    value: Any, *, field_name: str
) -> tuple[Mapping[str, Any], ...]:
    items = sequence(value, field_name=field_name)
    if any(not isinstance(item, Mapping) for item in items):
        raise ReplacementEffectError(
            f"Replacement {field_name} must contain only objects"
        )
    return tuple(items)


def string_sequence(value: Any, *, field_name: str) -> tuple[str, ...]:
    items = sequence(value, field_name=field_name)
    if any(not isinstance(item, str) or not item for item in items):
        raise ReplacementEffectError(
            f"Replacement {field_name} must contain nonempty strings"
        )
    result = tuple(items)
    if len(result) != len(set(result)):
        raise ReplacementEffectError(
            f"Replacement {field_name} must contain unique values"
        )
    return result


class ReplacementClass(IntEnum):
    SELF_REPLACEMENT = 1
    ENTERS_CONTROL = 2
    ENTERS_COPY = 3
    ENTERS_BACK_FACE = 4
    OTHER = 5


@dataclass(frozen=True, slots=True)
class AffectedObject:
    object_id: str
    owner: str
    controller: str | None = None

    def __post_init__(self) -> None:
        if not self.object_id or not self.owner:
            raise ReplacementEffectError(
                "An affected object requires stable object and owner IDs"
            )
        if self.controller == "":
            raise ReplacementEffectError(
                "An affected object controller cannot be empty"
            )

    @property
    def chooser(self) -> str:
        return self.controller or self.owner

    def to_dict(self) -> dict[str, Any]:
        return {
            "object_id": self.object_id,
            "owner": self.owner,
            "controller": self.controller,
        }

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> "AffectedObject":
        exact_fields(
            value,
            {"object_id", "owner", "controller"},
            field_name="affected_object",
        )
        return cls(
            object_id=str(value.get("object_id") or ""),
            owner=str(value.get("owner") or ""),
            controller=(
                str(value["controller"])
                if value.get("controller") is not None
                else None
            ),
        )


@dataclass(frozen=True, slots=True)
class EntryReplacementScope:
    entering_objects: tuple[str, ...]
    entering_from_library: tuple[str, ...] = ()
    reserved_zone_changes: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        for name in (
            "entering_objects",
            "entering_from_library",
            "reserved_zone_changes",
        ):
            values = tuple(str(value) for value in getattr(self, name))
            object.__setattr__(self, name, values)
            if any(not value for value in values) or len(values) != len(
                set(values)
            ):
                raise ReplacementEffectError(
                    f"Entry replacement {name} must be unique stable IDs"
                )
        if not set(self.entering_from_library).issubset(
            self.entering_objects
        ):
            raise ReplacementEffectError(
                "Library entrants must also be entering objects"
            )
        if set(self.reserved_zone_changes).intersection(
            self.entering_objects
        ):
            raise ReplacementEffectError(
                "Entering objects cannot be reserved for another zone change"
            )

    def eligible_zone_choices(
        self, candidates: Iterable[str]
    ) -> tuple[str, ...]:
        unavailable = {*self.entering_objects, *self.reserved_zone_changes}
        return tuple(value for value in candidates if value not in unavailable)

    def reserve_zone_changes(
        self, object_ids: Iterable[str]
    ) -> "EntryReplacementScope":
        selected = tuple(str(value) for value in object_ids)
        if any(not value for value in selected) or len(selected) != len(
            set(selected)
        ):
            raise ReplacementEffectError(
                "Entry replacement zone-change choices must be unique IDs"
            )
        eligible = set(self.eligible_zone_choices(selected))
        invalid = [value for value in selected if value not in eligible]
        if invalid:
            raise ReplacementEffectError(
                "Entry replacement object(s) are not eligible for another "
                "zone change: " + ", ".join(invalid)
            )
        return EntryReplacementScope(
            entering_objects=self.entering_objects,
            entering_from_library=self.entering_from_library,
            reserved_zone_changes=(*self.reserved_zone_changes, *selected),
        )


    def library_order_for_replacement(
        self, library_order: Iterable[str]
    ) -> tuple[str, ...]:
        entering = set(self.entering_from_library)
        return tuple(value for value in library_order if value not in entering)

    def to_dict(self) -> dict[str, Any]:
        return {
            "entering_objects": list(self.entering_objects),
            "entering_from_library": list(self.entering_from_library),
            "reserved_zone_changes": list(self.reserved_zone_changes),
        }

    @classmethod
    def from_dict(
        cls, value: Mapping[str, Any]
    ) -> "EntryReplacementScope":
        exact_fields(
            value,
            {
                "entering_objects",
                "entering_from_library",
                "reserved_zone_changes",
            },
            field_name="entry_scope",
        )
        return cls(
            entering_objects=string_sequence(
                value["entering_objects"], field_name="entering_objects"
            ),
            entering_from_library=string_sequence(
                value["entering_from_library"],
                field_name="entering_from_library",
            ),
            reserved_zone_changes=string_sequence(
                value["reserved_zone_changes"],
                field_name="reserved_zone_changes",
            ),
        )


@dataclass(frozen=True, slots=True)
class ReplaceableEvent:
    event_id: str
    kind: str
    affected_player: str | None
    payload: Mapping[str, Any]
    applied_effects: tuple[str, ...] = ()
    affected_object: AffectedObject | None = None
    children: tuple["ReplaceableEvent", ...] = ()
    entry_scope: EntryReplacementScope | None = None

    def __post_init__(self) -> None:
        if not self.event_id or not self.kind:
            raise ReplacementEffectError(
                "Replaceable events require stable IDs and kinds"
            )
        if (self.affected_player is None) == (self.affected_object is None):
            raise ReplacementEffectError(
                "A replaceable event requires exactly one affected subject"
            )
        if self.affected_player == "":
            raise ReplacementEffectError(
                "An affected player must have a stable seat ID"
            )
        try:
            object.__setattr__(self, "payload", FrozenMap(self.payload))
        except ImmutableValueError as exc:
            raise _translate_error(exc) from exc
        applied = tuple(str(value) for value in self.applied_effects)
        if any(not value for value in applied) or len(applied) != len(
            set(applied)
        ):
            raise ReplacementEffectError(
                "A replacement effect cannot be journaled twice on one event"
            )
        object.__setattr__(self, "applied_effects", applied)
        if COUNTER_REPLACEMENT_GENERATED_FIELD in self.payload:
            generated = self.payload[COUNTER_REPLACEMENT_GENERATED_FIELD]
            if (
                self.kind != "counter.place" or self.payload.get("effect_generated") is not False
                or type(generated) is not bool or (generated and not applied)
            ):
                raise ReplacementEffectError("Counter replacement provenance is malformed")
        if COUNTER_PLACEMENT_ROUNDED_TO_ZERO_FIELD in self.payload:
            amount = self.payload.get("amount")
            if (self.kind != "counter.place" or self.payload[COUNTER_PLACEMENT_ROUNDED_TO_ZERO_FIELD] is not True
                    or type(amount) is not int or amount != 0 or not applied):
                raise ReplacementEffectError("Rounded-to-zero counter placement requires its applied quantity result")
        children = tuple(self.children)
        if any(not isinstance(child, ReplaceableEvent) for child in children):
            raise ReplacementEffectError(
                "Nested replaceable events must be typed events"
            )
        object.__setattr__(self, "children", children)
        child_ids = [child.event_id for child in children]
        if len(child_ids) != len(set(child_ids)):
            raise ReplacementEffectError(
                "Nested replaceable event IDs must be unique"
            )
        from .face_status_copy import FACE_UP_COPY_EVENT, validate_face_up_copy_event
        if self.kind == FACE_UP_COPY_EVENT:
            try:
                validate_face_up_copy_event(self)
            except (ValueError, TypeError) as exc:
                raise ReplacementEffectError(str(exc)) from exc
        from ..tribute_model import TRIBUTE_ENTRY_EVENT
        if self.kind==TRIBUTE_ENTRY_EVENT:
            from .tribute import validate_tribute_choice_event
            try:validate_tribute_choice_event(self)
            except (ValueError,TypeError) as exc:raise ReplacementEffectError(str(exc)) from exc

    @property
    def chooser(self) -> str:
        if self.affected_player is not None:
            return self.affected_player
        assert self.affected_object is not None
        return self.affected_object.chooser

    def with_payload(
        self,
        payload: Mapping[str, Any],
        *,
        applied_effect: str,
        children: Sequence["ReplaceableEvent"] | None = None,
        entry_scope: EntryReplacementScope | None = None,
    ) -> "ReplaceableEvent":
        return ReplaceableEvent(
            event_id=self.event_id,
            kind=self.kind,
            affected_player=self.affected_player,
            payload=payload,
            applied_effects=(*self.applied_effects, applied_effect),
            affected_object=self.affected_object,
            children=tuple(self.children if children is None else children),
            entry_scope=self.entry_scope if entry_scope is None else entry_scope,
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "event_id": self.event_id,
            "kind": self.kind,
            "affected_player": self.affected_player,
            "affected_object": (
                self.affected_object.to_dict()
                if self.affected_object is not None
                else None
            ),
            "payload": thaw_value(self.payload),
            "applied_effects": list(self.applied_effects),
            "children": [child.to_dict() for child in self.children],
            "entry_scope": (
                self.entry_scope.to_dict()
                if self.entry_scope is not None
                else None
            ),
        }

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> "ReplaceableEvent":
        exact_fields(
            value,
            {
                "event_id",
                "kind",
                "affected_player",
                "affected_object",
                "payload",
                "applied_effects",
                "children",
                "entry_scope",
            },
            field_name="event",
        )
        affected_object = value["affected_object"]
        entry_scope = value["entry_scope"]
        if affected_object is not None and not isinstance(
            affected_object, Mapping
        ):
            raise ReplacementEffectError(
                "Replacement affected_object must be an object or null"
            )
        if entry_scope is not None and not isinstance(entry_scope, Mapping):
            raise ReplacementEffectError(
                "Replacement entry_scope must be an object or null"
            )
        payload = value["payload"]
        if not isinstance(payload, Mapping):
            raise ReplacementEffectError(
                "Replacement event payload must be an object"
            )
        return cls(
            event_id=str(value["event_id"] or ""),
            kind=str(value["kind"] or ""),
            affected_player=(
                str(value["affected_player"])
                if value["affected_player"] is not None
                else None
            ),
            affected_object=(
                AffectedObject.from_dict(affected_object)
                if isinstance(affected_object, Mapping)
                else None
            ),
            payload=payload,
            applied_effects=string_sequence(
                value["applied_effects"], field_name="applied_effects"
            ),
            children=tuple(
                cls.from_dict(child)
                for child in mapping_sequence(
                    value["children"], field_name="event children"
                )
            ),
            entry_scope=(
                EntryReplacementScope.from_dict(entry_scope)
                if isinstance(entry_scope, Mapping)
                else None
            ),
        )


@dataclass(frozen=True, slots=True)
class ReplacementEffect:
    effect_id: str
    source_id: str
    event_kind: str
    replacement_class: ReplacementClass
    conditions: Mapping[str, Any] = field(default_factory=dict)
    operations: tuple[ReplacementOperation | Mapping[str, Any], ...] = ()
    decline_operations: tuple[
        ReplacementOperation | Mapping[str, Any], ...
    ] = ()
    optional: bool = False
    chooser: str = "affected_player"
    label: str = ""
    application_group_id: str | None = None
    decline_label: str | None = None
    occurrence_id: str | None = None
    counter_instruction_order_version: int | None = None
    exclusive_damage_scope: str | None = None

    def __post_init__(self) -> None:
        if not self.effect_id or not self.source_id:
            raise ReplacementEffectError(
                "Replacement effects require stable IDs"
            )
        if self.effect_id.startswith("decline:"):
            raise ReplacementEffectError(
                "Replacement effect IDs cannot use the decline namespace"
            )
        if not self.event_kind:
            raise ReplacementEffectError(
                "Replacement effects require an event kind"
            )
        if self.chooser != "affected_player":
            raise ReplacementEffectError(
                "Only affected-player/object-controller choice is compiled"
            )
        if not isinstance(self.replacement_class, ReplacementClass):
            raise ReplacementEffectError(
                "Replacement effects require a typed replacement class"
            )
        if type(self.optional) is not bool:
            raise ReplacementEffectError(
                "Replacement effect optional must be a boolean"
            )
        if self.application_group_id is not None and (
            type(self.application_group_id) is not str
            or not self.application_group_id
        ):
            raise ReplacementEffectError(
                "Replacement application-group identity must be nonempty or null"
            )
        try:
            object.__setattr__(self, "conditions", FrozenMap(self.conditions))
            lowered = tuple(lower_operation(value) for value in self.operations)
            lowered_decline = tuple(
                lower_operation(value) for value in self.decline_operations
            )
        except (ImmutableValueError, ReplacementOperationError) as exc:
            raise _translate_error(exc) from exc
        if not lowered:
            raise ReplacementEffectError(
                "Replacement effects require operations"
            )
        if self.counter_instruction_order_version is not None:
            controller = self.conditions.get("target_controller")
            if (
                type(self.counter_instruction_order_version) is not int or self.counter_instruction_order_version != 1
                or (self.event_kind, self.replacement_class) != ("counter.place", ReplacementClass.OTHER)
                or self.optional or lowered_decline or self.application_group_id or self.occurrence_id
                or set(self.conditions) != {"target_kind", "target_controller"}
                or thaw_value(self.conditions["target_kind"]) != {"in": ["permanent"]}
                or not isinstance(controller, Mapping) or set(controller) != {"eq"}
                or type(controller["eq"]) is not str or not controller["eq"]
                or tuple(operation_to_dict(operation) for operation in lowered)
                    != ({"op": "add", "field": "amount", "amount": 1},)
            ):
                raise ReplacementEffectError("Instruction-wide counter order requires one mandatory controlled-permanent increment")
        from .tribute import validate_tribute_replacement
        validate_tribute_replacement(self,lowered,lowered_decline)
        _validate_shared_replacement_occurrence(self, lowered, lowered_decline)
        _validate_prevention_life_scope(self, lowered, lowered_decline)
        _validate_recipient_counter_prevention_scope(self, lowered, lowered_decline)
        _validate_combat_prevention_draw_scope(self, lowered, lowered_decline)
        from .damage_redirection import validate_exclusive_damage_scope, validate_finite_damage_redirection

        validate_finite_damage_redirection(self, lowered, lowered_decline)
        validate_exclusive_damage_scope(self, lowered, lowered_decline)
        from ..entry_designations import EntryCardNameChoice
        if any(isinstance(operation, EntryCardNameChoice) for operation in (*lowered, *lowered_decline)):
            if (self.event_kind != "zone.change" or self.optional or len(lowered) != 1
                    or not isinstance(lowered[0], EntryCardNameChoice) or lowered_decline):
                raise ReplacementEffectError("An entry name is one mandatory zone-change choice")
        if self.application_group_id is not None and (
            len(lowered) != 1
            or operation_to_dict(lowered[0]) != {"op": "prevent"}
            or lowered_decline
            or self.optional
        ):
            raise ReplacementEffectError(
                "Replacement application groups require mandatory prevent-all siblings"
            )
        object.__setattr__(self, "operations", lowered)
        if lowered_decline and not self.optional:
            raise ReplacementEffectError(
                "Only optional replacements may define decline operations"
            )
        object.__setattr__(self, "decline_operations", lowered_decline)
        if self.decline_label is not None and (
            type(self.decline_label) is not str or not self.decline_label.strip()
            or not self.optional or not lowered_decline
        ):
            raise ReplacementEffectError(
                "A named alternative requires optional replacement result operations"
            )

    def to_dict(self) -> dict[str, Any]:
        result = {
            "effect_id": self.effect_id,
            "source_id": self.source_id,
            "event_kind": self.event_kind,
            "replacement_class": int(self.replacement_class),
            "conditions": thaw_value(self.conditions),
            "operations": [operation_to_dict(value) for value in self.operations],
            "optional": self.optional,
            "chooser": self.chooser,
            "label": self.label,
        }
        if self.decline_operations:
            result["decline_operations"] = [
                operation_to_dict(value)
                for value in self.decline_operations
            ]
        if self.application_group_id is not None:
            result["application_group_id"] = self.application_group_id
        if self.decline_label is not None:
            result["decline_label"] = self.decline_label
        if self.occurrence_id is not None:result["occurrence_id"]=self.occurrence_id
        if self.counter_instruction_order_version is not None:
            result[COUNTER_INSTRUCTION_ORDER_FIELD] = self.counter_instruction_order_version
        if self.exclusive_damage_scope is not None:
            result["exclusive_damage_scope"] = self.exclusive_damage_scope
        return result

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> "ReplacementEffect":
        required = {
                "effect_id",
                "source_id",
                "event_kind",
                "replacement_class",
                "conditions",
                "operations",
                "optional",
                "chooser",
                "label",
        }
        actual = set(value)
        missing = sorted(required - actual)
        unknown = sorted(
            actual
            - required
            - {"application_group_id", "decline_operations", "decline_label", "occurrence_id", COUNTER_INSTRUCTION_ORDER_FIELD, "exclusive_damage_scope"}
        )
        if missing or unknown:
            details: list[str] = []
            if missing:
                details.append("missing " + ", ".join(missing))
            if unknown:
                details.append("unknown " + ", ".join(unknown))
            raise ReplacementEffectError(
                f"Replacement effect fields: {'; '.join(details)}"
            )
        if COUNTER_INSTRUCTION_ORDER_FIELD in value and (
            type(value[COUNTER_INSTRUCTION_ORDER_FIELD]) is not int or value[COUNTER_INSTRUCTION_ORDER_FIELD] != 1
        ):
            raise ReplacementEffectError("Unsupported counter instruction order version")
        if "exclusive_damage_scope" in value and type(value["exclusive_damage_scope"]) is not str:
            raise ReplacementEffectError("A persisted exclusive damage scope must be a string")
        conditions = value["conditions"]
        if not isinstance(conditions, Mapping):
            raise ReplacementEffectError(
                "Replacement effect conditions must be an object"
            )
        if type(value["optional"]) is not bool:
            raise ReplacementEffectError(
                "Replacement effect optional must be a boolean"
            )
        try:
            replacement_class = ReplacementClass(
                int(value["replacement_class"])
            )
        except (TypeError, ValueError) as exc:
            raise ReplacementEffectError(
                "Replacement effect has an invalid replacement class"
            ) from exc
        return cls(
            effect_id=str(value["effect_id"] or ""),
            source_id=str(value["source_id"] or ""),
            event_kind=str(value["event_kind"] or ""),
            replacement_class=replacement_class,
            conditions=conditions,
            operations=tuple(
                mapping_sequence(
                    value["operations"], field_name="effect operations"
                )
            ),
            decline_operations=tuple(
                mapping_sequence(
                    value.get("decline_operations", ()),
                    field_name="effect decline operations",
                )
            ),
            optional=value["optional"],
            chooser=str(value["chooser"] or ""),
            label=str(value["label"] or ""),
            decline_label=value.get("decline_label"),
            occurrence_id=value.get("occurrence_id"),
            counter_instruction_order_version=value.get(COUNTER_INSTRUCTION_ORDER_FIELD),
            exclusive_damage_scope=value.get("exclusive_damage_scope"),
            application_group_id=(
                str(value["application_group_id"])
                if value.get("application_group_id") is not None
                else None
            ),
        )


@dataclass(frozen=True, slots=True)
class ReplacementChoice:
    event: ReplaceableEvent
    chooser: str
    options: tuple[str, ...]
    optional_options: tuple[str, ...]
    replacement_class: ReplacementClass

    @property
    def legal_selections(self) -> tuple[str, ...]:
        result: list[str] = []
        for option in self.options:
            result.append(option)
            if option in self.optional_options:
                result.append(f"decline:{option}")
        return tuple(result)


@dataclass(frozen=True, slots=True)
class ReplacementTreeChoice:
    path: tuple[int, ...]
    choice: ReplacementChoice
    counter_instruction_members: tuple[tuple[tuple[int, ...], ReplacementChoice], ...] = ()


@dataclass(frozen=True, slots=True)
class ReplacementSelection:
    event_id: str
    path: tuple[int, ...]
    chooser: str
    effect_id: str
    allocation: Mapping[str, int] | None = None
    objects: tuple[str,...] | None = None
    card_name: str | None = None

    def __post_init__(self) -> None:
        if not self.event_id or not self.chooser:
            raise ReplacementEffectError(
                "Replacement selections require event and chooser IDs"
            )
        path = tuple(self.path)
        if any(type(index) is not int or index < 0 for index in path):
            raise ReplacementEffectError(
                "Replacement selection paths require nonnegative integers"
            )
        object.__setattr__(self, "path", path)
        if self.objects is not None:
            if (not isinstance(self.objects,(list,tuple)) or any(type(v) is not str or not v for v in self.objects)
                    or len(set(self.objects))!=len(self.objects) or self.allocation is not None):
                raise ReplacementEffectError('Replacement object choices require distinct references and cannot be prevention allocations')
            object.__setattr__(self,'objects',tuple(self.objects))
        if self.card_name is not None and (
            type(self.card_name) is not str or not self.card_name or self.card_name != self.card_name.strip()
            or self.objects is not None or self.allocation is not None
        ):
            raise ReplacementEffectError("An entry card name is one distinct replacement choice")
        if not isinstance(self.effect_id, str) or not self.effect_id:
            raise ReplacementEffectError(
                "Replacement selection effect IDs must be canonical strings"
            )
        if self.allocation is not None:
            if not isinstance(self.allocation, Mapping):
                raise ReplacementEffectError(
                    "Replacement prevention allocation must be an object"
                )
            allocation: dict[str, int] = {}
            for event_id, amount in self.allocation.items():
                event_key = str(event_id or "")
                if (
                    not event_key
                    or type(amount) is not int
                    or amount < 0
                ):
                    raise ReplacementEffectError(
                        "Replacement prevention allocations require event IDs "
                        "and nonnegative integer amounts"
                    )
                allocation[event_key] = amount
            if not allocation or not any(allocation.values()):
                raise ReplacementEffectError(
                    "Replacement prevention allocation must prevent damage"
                )
            object.__setattr__(self, "allocation", FrozenMap(allocation))

    def to_dict(self) -> dict[str, Any]:
        return {
            "event_id": self.event_id,
            "path": list(self.path),
            "chooser": self.chooser,
            "effect_id": self.effect_id,
            **({'objects':list(self.objects)} if self.objects is not None else {}),
            **({"card_name": self.card_name} if self.card_name is not None else {}),
            **(
                {"allocation": thaw_value(self.allocation)}
                if self.allocation is not None
                else {}
            ),
        }

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> "ReplacementSelection":
        expected = {"event_id", "path", "chooser", "effect_id"}
        if "allocation" in value:
            expected.add("allocation")
        if 'objects' in value:expected.add('objects')
        if "card_name" in value:
            if type(value["card_name"]) is not str:
                raise ReplacementEffectError("A replacement card name must be a string")
            expected.add("card_name")
        exact_fields(value, expected, field_name="selection")
        if 'objects' in value and not isinstance(value['objects'],(list,tuple)):
            raise ReplacementEffectError('Replacement object selections must be an array')
        if not isinstance(value["effect_id"], str):
            raise ReplacementEffectError(
                "Replacement selection effect IDs must be canonical strings"
            )
        path_values = sequence(value["path"], field_name="selection path")
        if any(type(item) is not int for item in path_values):
            raise ReplacementEffectError(
                "Replacement selection paths require integer indexes"
            )
        return cls(
            event_id=str(value["event_id"] or ""),
            path=tuple(path_values),
            chooser=str(value["chooser"] or ""),
            effect_id=value["effect_id"],
            allocation=(
                value["allocation"] if "allocation" in value else None
            ),
            objects=value['objects'] if 'objects' in value else None,
            card_name=value.get("card_name"),
        )


def event_at_path(
    event: ReplaceableEvent, path: tuple[int, ...]
) -> ReplaceableEvent:
    current = event
    for index in path:
        if index < 0 or index >= len(current.children):
            raise ReplacementEffectError(
                "Replacement event path is no longer valid"
            )
        current = current.children[index]
    return current


def walk_events(event: ReplaceableEvent) -> Iterable[ReplaceableEvent]:
    yield event
    for child in event.children:
        yield from walk_events(child)


@dataclass(frozen=True, slots=True)
class ReplacementEventBatch:
    batch_id: str
    events: tuple[ReplaceableEvent, ...]
    apnap_order: tuple[str, ...]
    journal: tuple[ReplacementSelection, ...] = ()

    def __post_init__(self) -> None:
        events = tuple(self.events)
        order = tuple(str(value) for value in self.apnap_order)
        journal = tuple(self.journal)
        object.__setattr__(self, "events", events)
        object.__setattr__(self, "apnap_order", order)
        object.__setattr__(self, "journal", journal)
        if not self.batch_id or not events:
            raise ReplacementEffectError(
                "A replacement batch requires an ID and at least one event"
            )
        if any(not isinstance(event, ReplaceableEvent) for event in events):
            raise ReplacementEffectError(
                "Replacement batches require typed events"
            )
        if not order or any(not value for value in order) or len(order) != len(
            set(order)
        ):
            raise ReplacementEffectError(
                "Replacement batch APNAP order must contain unique seats"
            )
        tree_events = [nested for event in events for nested in walk_events(event)]
        event_ids = [event.event_id for event in tree_events]
        if len(event_ids) != len(set(event_ids)):
            raise ReplacementEffectError(
                "Replacement event IDs must be unique across the batch tree"
            )
        unknown = sorted(
            {event.chooser for event in tree_events if event.chooser not in order}
        )
        if unknown:
            raise ReplacementEffectError(
                "Affected chooser(s) are missing from APNAP order: "
                + ", ".join(unknown)
            )
        roots = {event.event_id: event for event in events}
        for selection in journal:
            if not isinstance(selection, ReplacementSelection):
                raise ReplacementEffectError(
                    "Replacement journals require typed selections"
                )
            root = roots.get(selection.event_id)
            if root is None:
                raise ReplacementEffectError(
                    "Replacement journal event is absent from the batch"
                )
            selected_event = event_at_path(root, selection.path)
            applied_effect = selection.effect_id.removeprefix("decline:")
            chooser_at_application = dict(
                selected_event.payload.get("replacement_choosers") or {}
            ).get(applied_effect, selected_event.chooser)
            if chooser_at_application != selection.chooser:
                raise ReplacementEffectError(
                    "Replacement journal chooser does not match its event path"
                )
            if applied_effect not in selected_event.applied_effects:
                raise ReplacementEffectError(
                    "Replacement journal effect is not applied at its event path"
                )

    def to_dict(self) -> dict[str, Any]:
        return {
            "batch_id": self.batch_id,
            "events": [event.to_dict() for event in self.events],
            "apnap_order": list(self.apnap_order),
            "journal": [selection.to_dict() for selection in self.journal],
        }

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> "ReplacementEventBatch":
        exact_fields(
            value,
            {"batch_id", "events", "apnap_order", "journal"},
            field_name="batch",
        )
        return cls(
            batch_id=str(value["batch_id"] or ""),
            events=tuple(
                ReplaceableEvent.from_dict(event)
                for event in mapping_sequence(
                    value["events"], field_name="batch events"
                )
            ),
            apnap_order=string_sequence(
                value["apnap_order"], field_name="APNAP order"
            ),
            journal=tuple(
                ReplacementSelection.from_dict(selection)
                for selection in mapping_sequence(
                    value["journal"], field_name="batch journal"
                )
            ),
        )


@dataclass(frozen=True, slots=True)
class ReplacementBatchChoice:
    batch_id: str
    event_index: int
    event_id: str
    tree_choice: ReplacementTreeChoice
    prior_public_choices: tuple[ReplacementSelection, ...]
    prevention_allocations: tuple["PreventionAllocationChoice", ...] = ()
    event_order_options: tuple[str, ...] = ()
    event_choices: tuple[tuple[str,ReplacementChoice], ...] = ()

    def __post_init__(self) -> None:
        options = tuple(self.event_order_options)
        if options and (
            len(options) < 2
            or len(options) != len(set(options))
            or self.event_id not in options
            or any(not value for value in options)
        ):
            raise ReplacementEffectError(
                "Replacement event-order options must be unique and include the current event"
            )
        object.__setattr__(self, "event_order_options", options)
        choices=tuple(self.event_choices)
        if choices and ({event_id for event_id,_ in choices}!=set(options)
                or len(choices)!=len(options) or any(not isinstance(choice,ReplacementChoice) for _,choice in choices)):
            raise ReplacementEffectError('Replacement event choices must match their available events')
        object.__setattr__(self,'event_choices',choices)

    @property
    def choice(self) -> ReplacementChoice:
        return self.tree_choice.choice

    @property
    def path(self) -> tuple[int, ...]:
        return self.tree_choice.path


@dataclass(frozen=True, slots=True)
class PreventionAllocationChoice:
    effect_id: str
    shield_id: str
    available: int | None
    events: tuple[tuple[str, int, bool], ...]
    allocation_required: bool

    def __post_init__(self) -> None:
        if not self.effect_id or not self.shield_id or not self.events:
            raise ReplacementEffectError(
                "A prevention allocation choice requires stable IDs and events"
            )
        if self.available is not None and (
            type(self.available) is not int or self.available < 1
        ):
            raise ReplacementEffectError(
                "A prevention allocation requires a positive available amount"
            )
        event_ids = [event_id for event_id, _, _ in self.events]
        if len(event_ids) != len(set(event_ids)) or any(
            not event_id
            or type(amount) is not int
            or amount < 0
            or type(unpreventable) is not bool
            for event_id, amount, unpreventable in self.events
        ):
            raise ReplacementEffectError(
                "A prevention allocation requires unique valid damage events"
            )

    @property
    def automatic_allocation(self) -> dict[str, int] | None:
        preventable = [
            (event_id, amount)
            for event_id, amount, unpreventable in self.events
            if not unpreventable and amount > 0
        ]
        total = sum(amount for _, amount in preventable)
        if total == 0:
            return {}
        if self.available is None or total <= self.available:
            return dict(preventable)
        if len(preventable) == 1:
            event_id, amount = preventable[0]
            return {event_id: min(amount, self.available)}
        return None


@dataclass(frozen=True, slots=True)
class ReplacementBatchProgress:
    batch: ReplacementEventBatch
    pending: ReplacementBatchChoice | None
    consumed_selections: int = 0
