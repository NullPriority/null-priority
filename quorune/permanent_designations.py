from __future__ import annotations

"""Typed ownership for public noncopiable permanent designations.

CR 701.37b's monstrous value, CR 702.112b's renowned marker, and CR 716.2b's
Class level and CR 701.60's suspected designation are stored on the current logical object, survive control changes
and phasing, and are cleared only by the canonical zone-change owner.
"""

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Mapping, Protocol, Sequence

if TYPE_CHECKING:
    from .semantics import SemanticProgram


HARNESS_CAPABILITY = "permanent.designation.harnessed"
HARNESS_OPERATION = "harness"
HARNESS_MECHANIC = "fixed-self-harness"
INFINITY_UPKEEP_CAPABILITY = "trigger.ability.infinity_harnessed_upkeep_reanimation"
INFINITY_UPKEEP_MECHANIC = "infinity-harnessed-upkeep-reanimation"
INFINITY_END_STEP_BLINK_CAPABILITY = "trigger.ability.infinity_harnessed_end_step_blink"
INFINITY_END_STEP_BLINK_MECHANIC = "infinity-harnessed-end-step-blink"
INFINITY_SOURCE_FIELD = "infinity_source_harnessed"


class PermanentDesignationError(ValueError):
    """A permanent designation request is malformed or stale."""


class PermanentDesignationHost(Protocol):
    state: Any

    def _effective_card_data(self, card: Any) -> Mapping[str, Any]: ...

    def _type_parts(self, type_line: str) -> tuple[set[str], set[str], set[str]]: ...

    def _log(
        self,
        actor: str | None,
        code: str,
        summary: str,
        details: Mapping[str, Any] | None = None,
        *,
        importance: int = 1,
        changed_objects: Sequence[str] = (),
        changed_players: Sequence[str] = (),
    ) -> None: ...

    def _dispatch_semantic_event(
        self,
        event: str,
        context: Mapping[str, Any],
        **kwargs: Any,
    ) -> list[str]: ...


@dataclass(frozen=True, slots=True)
class HarnessIntent:
    actor: str
    object_id: str
    object_ref: str
    logical_object_id: str
    reason: str

    def __post_init__(self) -> None:
        if any(type(value) is not str or not value for value in (
            self.actor, self.object_id, self.object_ref, self.logical_object_id, self.reason,
        )):
            raise PermanentDesignationError("Harness requires the original permanent and resolving actor")


def harness_effect():
    return {"op": HARNESS_OPERATION, "card": "$source.zone_object"}


def current_harnessed(source) -> bool:
    return (source.zone == "battlefield" and source.phased_out is False
            and source.face_down is False and source.harnessed is True)


_SOLVED_KEY = "case_solved_incarnation"


def case_face_available(source) -> bool:
    """Printed Case abilities are unavailable face down. Pending triggers remain independent."""
    return (source is not None and source.zone == "battlefield" and source.phased_out is False
            and getattr(source, "face_down", False) is False)


def current_solved(source) -> bool:
    """Public designation belongs to the permanent even when it loses all abilities."""
    return (
        source is not None and source.zone == "battlefield" and source.phased_out is False
        and type(source.logical_object_id) is str and bool(source.logical_object_id)
        and source.annotations.get(_SOLVED_KEY) == source.logical_object_id
    )


@dataclass(frozen=True, slots=True)
class CaseTrigger:
    """CR 720.3a, the supported life threshold. Retain the trigger controller."""

    logical_object_id: str
    controller: str

    def __post_init__(self):
        if any(type(v) is not str or not v for v in (self.logical_object_id, self.controller)):
            raise PermanentDesignationError("Case trigger requires source and controller")

    def _intervening_if(self, source, players) -> bool:
        controller = players.get(self.controller)
        return (
            controller is not None and controller.in_game is True
            and source is not None and source.zone == "battlefield"
            and source.phased_out is False and source.logical_object_id == self.logical_object_id
            # A serialized copy can carry a different incarnation's marker.
            # It confers no abilities and cannot prevent this Case solving.
            and not current_solved(source)
            and type(controller.life) is int and controller.life >= 20
        )

    @classmethod
    def discover(cls, source, active_player: str, *, players) -> CaseTrigger | None:
        if not case_face_available(source) or source.controller != active_player:
            return None
        pending = cls(source.logical_object_id, active_player)
        return pending if pending._intervening_if(source, players) else None

    def resolve(self, source, *, players) -> bool:
        if not self._intervening_if(source, players):
            return False
        source.annotations[_SOLVED_KEY] = self.logical_object_id
        return True


@dataclass(frozen=True, slots=True)
class InfinityGrant:
    """CR 702.186. Static provider of one validated, separately resolving child."""

    child: SemanticProgram

    def __post_init__(self) -> None:
        from .rules.suspect_shapes import harness_infinity_runtime_dependencies
        from .semantics import SemanticProgram

        if not isinstance(self.child, SemanticProgram) or not self.is_candidate(self.child):
            raise PermanentDesignationError("Infinity requires a typed trigger body")
        # Reuse the original binding contract for both step schedules. A marker
        # alone, a price, or a trigger with the wrong result cannot be granted.
        required = harness_infinity_runtime_dependencies(self.child)
        if not required or not set(required).issubset(self.child.capability_dependencies):
            raise PermanentDesignationError("Infinity requires the complete child dependencies")

    @staticmethod
    def is_candidate(program: SemanticProgram) -> bool:
        from .rules.suspect_shapes import _mentions_infinity

        # A missing capability must not turn the serialized subscription
        # into a permanently available ordinary trigger.
        return (INFINITY_UPKEEP_CAPABILITY in program.capability_dependencies
                or INFINITY_END_STEP_BLINK_CAPABILITY in program.capability_dependencies
                or (program.event == "step.begin" and _mentions_infinity(program.event_condition)))

    @staticmethod
    def condition_holds(source, condition: Mapping[str, Any], *, context=None) -> bool:
        """Compatibility leaf in previously serialized step subscriptions."""
        if (set(condition) != {"field", "op", "value"}
                or condition["field"] != INFINITY_SOURCE_FIELD
                or condition["op"] != "truthy" or condition["value"] is not True):
            raise PermanentDesignationError("Malformed Infinity availability condition")
        if (context is not None and "source_logical_object_id" in context
                and context["source_logical_object_id"] != source.logical_object_id):
            return False
        return current_harnessed(source)

    def effective_children(self, source) -> tuple[SemanticProgram, ...]:
        return (self.child,) if current_harnessed(source) else ()


def effective_infinity_programs(
    source, programs: Sequence[SemanticProgram],
) -> list[SemanticProgram]:
    """Filter the selected face's programs at discovery, never pending stack items."""
    result = []
    for program in programs:
        if InfinityGrant.is_candidate(program):
            result.extend(InfinityGrant(program).effective_children(source))
        else:
            result.append(program)
    return result


def apply_harness_designation(host: PermanentDesignationHost, intent: HarnessIntent) -> bool:
    """Apply CR 701.64 to the resolving ability's original permanent."""
    if not isinstance(intent, HarnessIntent):
        raise PermanentDesignationError("Harness requires a typed designation intent")
    card = host.state.cards.get(intent.object_id)
    if (card is None or card.ref != intent.object_ref or card.logical_object_id != intent.logical_object_id
            or card.zone != "battlefield" or card.phased_out or card.harnessed):
        return False
    card.harnessed = True
    host._log(intent.actor, "permanent.harnessed", f"{card.ref} became harnessed.", {
        "object": card.ref, "logical_object_id": card.logical_object_id, "reason": intent.reason,
    }, importance=2, changed_objects=[card.object_id])
    return True


@dataclass(frozen=True, slots=True)
class BecomeMonstrousRequest:
    """One identity-pinned CR 701.37 designation transition."""

    object_id: str
    object_ref: str
    logical_object_id: str
    value: int
    actor: str
    reason: str

    def __post_init__(self) -> None:
        if any(
            type(value) is not str or not value
            for value in (
                self.object_id,
                self.object_ref,
                self.logical_object_id,
                self.actor,
                self.reason,
            )
        ):
            raise PermanentDesignationError(
                "Monstrous designation identity and provenance are required"
            )
        if type(self.value) is not int or self.value < 0:
            raise PermanentDesignationError(
                "Monstrosity requires an exact nonnegative value"
            )


@dataclass(frozen=True, slots=True)
class MonstrousDesignationResult:
    object_ref: str
    logical_object_id: str
    value: int | None
    changed: bool


@dataclass(frozen=True, slots=True)
class BecomeRenownedRequest:
    """One identity-pinned CR 702.112 designation transition."""

    object_id: str
    object_ref: str
    logical_object_id: str
    actor: str
    reason: str

    def __post_init__(self) -> None:
        if any(
            type(value) is not str or not value
            for value in (
                self.object_id,
                self.object_ref,
                self.logical_object_id,
                self.actor,
                self.reason,
            )
        ):
            raise PermanentDesignationError(
                "Renowned designation identity and provenance are required"
            )


@dataclass(frozen=True, slots=True)
class RenownedDesignationResult:
    object_ref: str
    logical_object_id: str
    changed: bool


@dataclass(frozen=True, slots=True)
class AdvanceClassLevelRequest:
    """One identity-pinned CR 716.2a-b level transition."""

    object_id: str
    object_ref: str
    logical_object_id: str
    level: int
    actor: str
    reason: str

    def __post_init__(self) -> None:
        if any(
            type(value) is not str or not value
            for value in (
                self.object_id,
                self.object_ref,
                self.logical_object_id,
                self.actor,
                self.reason,
            )
        ):
            raise PermanentDesignationError(
                "Class level identity and provenance are required"
            )
        if type(self.level) is not int or self.level not in {2, 3}:
            raise PermanentDesignationError(
                "Class level transitions support exactly levels 2 and 3"
            )


@dataclass(frozen=True, slots=True)
class ClassLevelResult:
    object_ref: str
    logical_object_id: str
    level: int | None
    changed: bool


def current_class_level(card: Any) -> int:
    """Return CR 716.2d's effective level for one permanent object."""

    value = getattr(card, "class_level", None)
    if value is None:
        return 1
    if type(value) is not int or value not in {2, 3}:
        raise PermanentDesignationError(
            "The permanent's Class level designation is malformed"
        )
    return value


def monstrosity_x(source: Any) -> int | None:
    """CR 701.37c. Read the first designation, including zero, never current counters."""
    value = getattr(source, "monstrous_value", None)
    if value is not None and (type(value) is not int or value < 0):
        raise PermanentDesignationError(
            "The permanent's monstrous designation is malformed"
        )
    return value


def current_monstrosity_x(source, logical_id) -> int | None:
    """Bind dependent reads to the permanent whose designation they reference."""
    if (source is None or source.zone != "battlefield" or source.phased_out
            or type(logical_id) is not str or not logical_id
            or logical_id != source.logical_object_id):
        return None
    return monstrosity_x(source)


def permanent_numeric_designations(card: Any) -> dict[str, int]:
    """Expose typed public numeric designations to shared applicability."""

    result = {"class_level": current_class_level(card)}
    value = monstrosity_x(card)
    if value is not None:
        result["monstrosity_x"] = value
    return result


def apply_suspect_designation(host: Any, request):
    """Apply CR 701.60 to the referenced permanent or the fixed creature set."""
    from .continuous_effect_state import matching_battlefield_objects
    from .errors import GameRuleError
    from .object_predicate import ObjectQuerySpec

    if request.clear_creatures:
        cards = matching_battlefield_objects(host, ObjectQuerySpec(zones=("battlefield",), types_all=("creature",)))
    elif request.card_ref is None:
        return ()
    else:
        try:
            card = host._resolve_object(request.actor, request.card_ref, zones={"battlefield"})
            if card.ref != request.card_ref or card.phased_out:
                return ()
            cards = (card,)
        except GameRuleError:
            return ()
    suspected = not request.clear_creatures
    changed = []
    for card in cards:
        if (card.suspected_at is not None) == suspected:
            continue
        card.suspected_at = host._next_zone_timestamp() if suspected else None
        changed.append(card.ref)
        host._log(
            request.actor, "permanent.suspect_designation",
            f"{card.ref} became suspected." if suspected else f"{card.ref} is no longer suspected.",
            {"object": card.ref, "suspected": suspected}, importance=1, changed_objects=[card.object_id],
        )
    return tuple(changed)


def advance_class_level(
    host: PermanentDesignationHost,
    request: AdvanceClassLevelRequest,
) -> ClassLevelResult:
    """Apply a Class level to the exact resolving source incarnation."""

    if not isinstance(request, AdvanceClassLevelRequest):
        raise PermanentDesignationError(
            "Class level advancement requires a typed request"
        )
    card = host.state.cards.get(request.object_id)
    if (
        card is None
        or card.ref != request.object_ref
        or card.logical_object_id != request.logical_object_id
        or card.zone != "battlefield"
        or card.phased_out
    ):
        return ClassLevelResult(
            object_ref=request.object_ref,
            logical_object_id=request.logical_object_id,
            level=None,
            changed=False,
        )
    prior = current_class_level(card)
    if prior == request.level:
        return ClassLevelResult(
            object_ref=card.ref,
            logical_object_id=card.logical_object_id,
            level=prior,
            changed=False,
        )
    card.class_level = request.level
    details = {
        "object": card.ref,
        "card": card.ref,
        "logical_object_id": card.logical_object_id,
        "controller": card.controller,
        "previous_level": prior,
        "level": request.level,
        "reason": request.reason,
    }
    host._log(
        request.actor,
        "permanent.class_level",
        f"{card.ref} became level {request.level}.",
        details,
        importance=2,
        changed_objects=[card.object_id],
        changed_players=[card.controller],
    )
    host._dispatch_semantic_event(
        "permanent.class_level_changed",
        details,
        sources=(card,),
    )
    return ClassLevelResult(
        object_ref=card.ref,
        logical_object_id=card.logical_object_id,
        level=request.level,
        changed=prior != request.level,
    )


def become_monstrous(
    host: PermanentDesignationHost,
    request: BecomeMonstrousRequest,
) -> MonstrousDesignationResult:
    """Apply one CR 701.37a-b transition without copying or rediscovery.

    A source that left the battlefield or became a new logical object cannot
    be affected by the old resolving ability.  That is an ordinary impossible
    instruction, so the request becomes a deterministic no-op rather than
    finding a new object through its public reference.
    """

    if not isinstance(request, BecomeMonstrousRequest):
        raise PermanentDesignationError(
            "Monstrous designation requires a typed request"
        )
    card = host.state.cards.get(request.object_id)
    if (
        card is None
        or card.ref != request.object_ref
        or card.logical_object_id != request.logical_object_id
        or card.zone != "battlefield"
        or card.phased_out
    ):
        return MonstrousDesignationResult(
            object_ref=request.object_ref,
            logical_object_id=request.logical_object_id,
            value=None,
            changed=False,
        )
    prior = monstrosity_x(card)
    if prior is not None:
        return MonstrousDesignationResult(
            object_ref=card.ref,
            logical_object_id=card.logical_object_id,
            value=prior,
            changed=False,
        )

    card.monstrous_value = request.value
    details = {
        "object": card.ref,
        "logical_object_id": card.logical_object_id,
        "value": request.value,
        "controller": card.controller,
        "reason": request.reason,
    }
    host._log(
        request.actor,
        "permanent.monstrous",
        f"{card.ref} became monstrous.",
        details,
        importance=2,
        changed_objects=[card.object_id],
        changed_players=[card.controller],
    )
    host._dispatch_semantic_event(
        "permanent.becomes_monstrous",
        details,
        sources=(card,),
    )
    _publish_public_designation(host, card, 'monstrous', value=request.value)
    return MonstrousDesignationResult(
        object_ref=card.ref,
        logical_object_id=card.logical_object_id,
        value=request.value,
        changed=True,
    )


def become_renowned(
    host: PermanentDesignationHost,
    request: BecomeRenownedRequest,
) -> RenownedDesignationResult:
    """Apply one CR 702.112a-b transition to the pinned logical object."""

    if not isinstance(request, BecomeRenownedRequest):
        raise PermanentDesignationError(
            "Renowned designation requires a typed request"
        )
    card = host.state.cards.get(request.object_id)
    if (
        card is None
        or card.ref != request.object_ref
        or card.logical_object_id != request.logical_object_id
        or card.zone != "battlefield"
        or card.phased_out
    ):
        return RenownedDesignationResult(
            object_ref=request.object_ref,
            logical_object_id=request.logical_object_id,
            changed=False,
        )
    if type(card.renowned) is not bool:
        raise PermanentDesignationError(
            "The permanent's renowned designation is malformed"
        )
    if card.renowned:
        return RenownedDesignationResult(
            object_ref=card.ref,
            logical_object_id=card.logical_object_id,
            changed=False,
        )

    card.renowned = True
    details = {
        "object": card.ref,
        "logical_object_id": card.logical_object_id,
        "controller": card.controller,
        "reason": request.reason,
    }
    host._log(
        request.actor,
        "permanent.renowned",
        f"{card.ref} became renowned.",
        details,
        importance=2,
        changed_objects=[card.object_id],
        changed_players=[card.controller],
    )
    host._dispatch_semantic_event(
        "permanent.becomes_renowned",
        details,
        sources=(card,),
    )
    _publish_public_designation(host, card, 'renowned')
    return RenownedDesignationResult(
        object_ref=card.ref,
        logical_object_id=card.logical_object_id,
        changed=True,
    )


def _publish_public_designation(host, card, designation, *, value=None):
    from .designation_event_model import PermanentDesignationOccurrence
    types, subtypes, _ = host._type_parts(str(host._effective_card_data(card).get('type_line') or ''))
    occurrence = PermanentDesignationOccurrence(card.object_id, card.ref, card.logical_object_id,
        card.controller, tuple(sorted(types)), tuple(sorted(subtypes)), designation, value)
    # Preserve the historical source-only streams and their payloads above.
    # Fresh subscriptions consume this separately normalized public occurrence.
    host._dispatch_semantic_event(occurrence.event, occurrence.context())


__all__ = [
    "AdvanceClassLevelRequest",
    "BecomeMonstrousRequest",
    "BecomeRenownedRequest",
    "ClassLevelResult",
    "MonstrousDesignationResult",
    "PermanentDesignationError",
    "PermanentDesignationHost",
    "RenownedDesignationResult",
    "advance_class_level",
    "become_monstrous",
    "become_renowned",
    "current_class_level",
    "current_monstrosity_x",
    "InfinityGrant",
    "effective_infinity_programs",
    "monstrosity_x",
    "permanent_numeric_designations",
]
