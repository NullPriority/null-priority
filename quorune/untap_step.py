from __future__ import annotations

"""Immutable CR 502 untap-step participation values and planning."""

from collections.abc import Mapping
from dataclasses import dataclass
from enum import Enum
from typing import Iterable

from .object_predicate import ObjectQuerySpec
from .object_query import ObjectQueryResult, object_matches_query


class UntapStepError(ValueError):
    """An untap-step descriptor or snapshot is malformed."""


CONDITIONAL_UNTAP_HANDLER_ID = "participation.untap-step.conditional.v1"
CONDITIONAL_UNTAP_CAPABILITY = "untap.step.conditional_participation"
SOURCE_QUEST_UNTAP_SCOPE = "source_quest_counter_threshold"
WITHOUT_STORY_SCOPE = "source_controller_without_enduring_story"


def enduring_story_condition():
    from .continuous_conditions import FixedPublicStateConditionKind, FixedPublicStateConditionSpec, FixedPublicStateFact

    return FixedPublicStateConditionSpec(FixedPublicStateConditionKind.PUBLIC_FACT_AT_LEAST, amount=1,
        schema_version=4, fact=FixedPublicStateFact.CONTROLLER_HAS_ENDURING_STORY)
SOURCE_QUEST_UNTAP_CAPABILITY = "untap.step.other_player_creatures_source_quest"


def source_quest_untap_condition():
    from .continuous_conditions import FixedPublicStateConditionKind, FixedPublicStateConditionSpec

    return FixedPublicStateConditionSpec(
        FixedPublicStateConditionKind.SOURCE_COUNTER_AT_LEAST,
        amount=4, counter_name="quest",
    )


def conditional_untap_scope_dependencies(descriptor):
    if descriptor.get("handler_id") != CONDITIONAL_UNTAP_HANDLER_ID:
        return ()
    condition = descriptor.get("public_condition")
    if not isinstance(condition, Mapping):
        return ()
    scope = condition.get("scope")
    if scope == WITHOUT_STORY_SCOPE:
        from .rules.enduring_story import STORIED_CAPABILITY

        return (STORIED_CAPABILITY,)
    if scope == "subject_controller_not_monarch":
        return ("variant.monarch.designate",)
    if scope == SOURCE_QUEST_UNTAP_SCOPE:
        return (SOURCE_QUEST_UNTAP_CAPABILITY,)
    return ()


class UntapInstruction(str, Enum):
    OPTIONAL = "optional"
    PROHIBIT = "prohibition"
    ADDITIONAL = "additional"
    LIMIT = "limit"


class UntapSubjectRelation(str, Enum):
    SOURCE = "source"
    ATTACHED_OBJECT = "attached_object"
    LOCKED_OBJECT = "locked_object"
    QUERY = "query"


class UntapTurnRelation(str, Enum):
    ANY = 'any'
    SUBJECT_CONTROLLER = "subject_controller"
    OTHER_PLAYER = "other_player"


@dataclass(frozen=True, slots=True)
class UntapStepParticipation:
    """One source-pinned rule that changes CR 502.3 participation."""

    participation_id: str
    source_object_id: str
    source_ref: str
    source_controller: str
    instruction: UntapInstruction
    subject_relation: UntapSubjectRelation
    turn_relation: UntapTurnRelation
    predicate: ObjectQuerySpec
    subject_object_id: str | None = None
    maximum: int | None = None

    def __post_init__(self) -> None:
        for field_name in (
            "participation_id",
            "source_object_id",
            "source_ref",
            "source_controller",
        ):
            value = getattr(self, field_name)
            if type(value) is not str or not value:
                raise UntapStepError(
                    f"Untap-step {field_name} must be a nonempty string"
                )
        if not isinstance(self.instruction, UntapInstruction):
            raise UntapStepError("Untap-step instruction must be typed")
        if not isinstance(self.subject_relation, UntapSubjectRelation):
            raise UntapStepError("Untap-step subject relation must be typed")
        if not isinstance(self.turn_relation, UntapTurnRelation):
            raise UntapStepError("Untap-step turn relation must be typed")
        if not isinstance(self.predicate, ObjectQuerySpec):
            raise UntapStepError("Untap-step predicate must be typed")
        if self.subject_relation is UntapSubjectRelation.QUERY:
            if self.subject_object_id is not None:
                raise UntapStepError(
                    "Query untap-step subjects cannot pin one object"
                )
        elif type(self.subject_object_id) is not str or not self.subject_object_id:
            raise UntapStepError(
                "Identity-based untap-step subjects require one object"
            )
        if self.subject_relation is UntapSubjectRelation.LOCKED_OBJECT and (
            self.instruction is not UntapInstruction.PROHIBIT
            or self.turn_relation is not UntapTurnRelation.SUBJECT_CONTROLLER
        ):
            raise UntapStepError("Locked subjects require a prohibition during their controller's step")
        if self.instruction is UntapInstruction.LIMIT:
            if type(self.maximum) is not int or self.maximum < 0:
                raise UntapStepError(
                    "Untap-step limits require a nonnegative integer maximum"
                )
        elif self.maximum is not None:
            raise UntapStepError(
                "Only untap-step limits may declare a maximum"
            )


@dataclass(frozen=True, slots=True)
class FixedUntapSelectionLimit(UntapStepParticipation):
    """Current fine-capability limit; historical generic LIMIT stays unsupported."""

    def __post_init__(self) -> None:
        UntapStepParticipation.__post_init__(self)
        if (self.instruction is not UntapInstruction.LIMIT or self.subject_relation is not UntapSubjectRelation.QUERY
                or self.turn_relation is not UntapTurnRelation.SUBJECT_CONTROLLER
                or type(self.maximum) is not int or not 0 <= self.maximum <= 10):
            raise UntapStepError('Fixed selection limits require a closed own-step query and maximum')


@dataclass(frozen=True, slots=True)
class UntapSelectionConstraint:
    object_ids: tuple[str, ...]
    maximum: int

    def __post_init__(self) -> None:
        if (type(self.object_ids) is not tuple or len(set(self.object_ids)) != len(self.object_ids)
                or any(type(v) is not str or not v for v in self.object_ids)
                or type(self.maximum) is not int or not 0 <= self.maximum <= 10):
            raise UntapStepError('Untap selection constraint is malformed')


@dataclass(frozen=True, slots=True)
class UntapStepPlan:
    active_player: str
    prohibited_object_ids: tuple[str, ...]
    additional_object_ids: tuple[str, ...]
    unsupported_source_object_id: str | None = None
    supporting_source_refs: tuple[str, ...] = ()
    optional_object_ids: tuple[str, ...] = ()
    selection_limits: tuple[UntapSelectionConstraint, ...] = ()

    def __post_init__(self) -> None:
        if type(self.active_player) is not str or not self.active_player:
            raise UntapStepError(
                "An untap-step plan requires one active player"
            )
        for field_name in (
            "prohibited_object_ids",
            "additional_object_ids",
            "supporting_source_refs",
            "optional_object_ids",
        ):
            values = getattr(self, field_name)
            if len(values) != len(set(values)) or any(
                type(value) is not str or not value for value in values
            ):
                raise UntapStepError(
                    f"Untap-step {field_name} must contain unique strings"
                )
        overlap = set(self.prohibited_object_ids).intersection(
            self.additional_object_ids
        )
        if overlap:
            raise UntapStepError(
                "An object cannot be both prohibited and additionally untapped"
            )
        if self.unsupported_source_object_id is not None and (
            type(self.unsupported_source_object_id) is not str
            or not self.unsupported_source_object_id
        ):
            raise UntapStepError(
                "Unsupported untap-step source identity must be nonempty"
            )
        if type(self.selection_limits) is not tuple or any(
            not isinstance(v, UntapSelectionConstraint) for v in self.selection_limits
        ):
            raise UntapStepError('Untap plan selection constraints must be typed')


def _matching_subjects(
    participation: UntapStepParticipation,
    rows: tuple[ObjectQueryResult, ...],
) -> tuple[ObjectQueryResult, ...]:
    return tuple(
        row
        for row in rows
        if (
            participation.subject_relation is UntapSubjectRelation.QUERY
            or row.object_id == participation.subject_object_id
        )
        and object_matches_query(row, participation.predicate)
    )


def _turn_matches(
    participation: UntapStepParticipation,
    row: ObjectQueryResult,
    active_player: str,
) -> bool:
    if participation.turn_relation is UntapTurnRelation.ANY:return True
    if participation.turn_relation is UntapTurnRelation.SUBJECT_CONTROLLER:
        return row.controller == active_player
    return (
        active_player != participation.source_controller
        and row.controller == participation.source_controller
    )


def plan_untap_step(
    active_player: str,
    rows: Iterable[ObjectQueryResult],
    participations: Iterable[UntapStepParticipation],
    *,
    prohibited_object_ids: Iterable[str] = (),
) -> UntapStepPlan:
    """Resolve one deterministic, mutation-free untap participation plan."""

    if type(active_player) is not str or not active_player:
        raise UntapStepError("Untap-step active player must be nonempty")
    snapshot = tuple(rows)
    object_ids = [row.object_id for row in snapshot]
    if len(object_ids) != len(set(object_ids)) or any(
        type(value) is not str or not value for value in object_ids
    ):
        raise UntapStepError(
            "Untap-step snapshot object identities must be unique"
        )
    normalized = tuple(
        sorted(participations, key=lambda value: value.participation_id)
    )
    participation_ids = [value.participation_id for value in normalized]
    if len(participation_ids) != len(set(participation_ids)):
        raise UntapStepError(
            "Untap-step participation identities must be unique"
        )

    prohibited = set(prohibited_object_ids)
    if not prohibited.issubset(object_ids):
        raise UntapStepError("Untap prohibitions must name objects in the current snapshot")
    additional: set[str] = set()
    optional: set[str] = set()
    supporting_refs: set[str] = set()
    unsupported_source: str | None = None
    limits: dict[tuple[str, ...], int] = {}
    for participation in normalized:
        matches = tuple(
            row
            for row in _matching_subjects(participation, snapshot)
            if _turn_matches(participation, row, active_player)
        )
        if not matches:
            continue
        supporting_refs.add(participation.source_ref)
        if participation.instruction is UntapInstruction.LIMIT:
            if not isinstance(participation, FixedUntapSelectionLimit):
                unsupported_source = participation.source_object_id
                break
            if participation.maximum == 0:
                prohibited.update(row.object_id for row in matches)
                continue
            identities = tuple(sorted(row.object_id for row in matches))
            limits[identities] = min(limits.get(identities, participation.maximum), participation.maximum)
            continue
        if participation.instruction is UntapInstruction.PROHIBIT:
            prohibited.update(row.object_id for row in matches)
        elif participation.instruction is UntapInstruction.OPTIONAL:
            optional.update(row.object_id for row in matches if row.controller == active_player and row.tapped)
        else:
            additional.update(row.object_id for row in matches)

    # A prohibition applicable in the current step wins over an additional
    # instruction for the same physical object.  The closed compiler family
    # normally makes the two turn relations disjoint, but this keeps composed
    # reviewed descriptors deterministic and fail-safe.
    additional.difference_update(prohibited)
    optional.difference_update(prohibited)
    return UntapStepPlan(
        active_player=active_player,
        prohibited_object_ids=tuple(sorted(prohibited)),
        additional_object_ids=tuple(sorted(additional)),
        unsupported_source_object_id=unsupported_source,
        supporting_source_refs=tuple(sorted(supporting_refs)),
        optional_object_ids=tuple(sorted(optional)),
        selection_limits=tuple(UntapSelectionConstraint(ids, maximum) for ids, maximum in sorted(limits.items())),
    )


__all__ = [
    "plan_untap_step",
    "UntapInstruction",
    "UntapStepError",
    "UntapStepParticipation",
    "UntapStepPlan",
    "UntapSubjectRelation",
    "UntapTurnRelation",
]
