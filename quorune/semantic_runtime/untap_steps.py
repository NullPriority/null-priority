from __future__ import annotations
from ..entry_copy import copiable_oracle_id

"""CardProgram runtime components for turn-step participation."""

from dataclasses import dataclass, replace
from functools import lru_cache
from typing import Any, Mapping, Protocol, Sequence

from ..characteristic_read_frames import characteristic_read_method
from ..object_predicate import ObjectQueryError, ObjectQuerySpec
from ..drawing.model import QueuedDraw
from ..object_query import object_query_result
from ..phasing_model import PHASING_CAPABILITY, PHASING_EVENT, PHASING_HANDLER_ID
from ..rules.capabilities import load_default_capability_registry
from ..untap_step import (
    FixedUntapSelectionLimit,
    plan_untap_step,
    UntapInstruction,
    UntapStepParticipation,
    UntapStepPlan,
    UntapSubjectRelation,
    UntapTurnRelation,
)
from .component_registry import RuntimeComponentRegistry, exact_fields
from .context import SemanticNodeError
from .activation_restrictions import attached_activation_untap_participations


UNTAP_STEP_HANDLER_ID = "participation.untap-step.static.v1"
OPTIONAL_UNTAP_HANDLER_ID = "participation.untap-step.optional-source.v1"
STATIC_STEP_SKIP_HANDLER_ID = "participation.turn-step.skip.v1"
STATIC_STEP_SKIP_EVENT = "turn.step.skip"
STATIC_STEP_SKIP_CAPABILITY = "turn.step.static_skip"
STATIC_EXTRA_TURN_SKIP_HANDLER_ID = "participation.turn-step.opponent-extra-skip.v1"
STATIC_EXTRA_TURN_SKIP_TEMPLATE = "static-opponent-extra-turn-skip-v1"
EXTRA_TURN_SKIP_STEP = "extra_turn"
_SKIPPABLE_STEPS = frozenset({"untap", "upkeep", "draw"})
_SOURCE_STATES = {"any", "untapped"}
_CONTROLLER_RELATIONS = {"any", "source_controller"}


class UntapStepSemantics(Protocol):
    def programs_for_event(self, event: str) -> Sequence[Any]: ...

    def runtime_handler_programs_for_oracle(
        self,
        oracle_id: str,
        *,
        active_zone: str,
        event: str,
    ) -> Sequence[Any]: ...


class UntapStepHost(Protocol):
    state: Any
    semantics: UntapStepSemantics
    active_seats: list[str]

    def _semantic_event_sources(
        self, *, zones: set[str] | None = None
    ) -> list[Any]: ...

    def _effective_static_component_key_map(self) -> Mapping[str, Sequence[str]]: ...
    def _battlefield_program_characteristic_effects(
        self, *, maximum_layer: Any, enforce_static_components: bool, keys: Mapping[str, Sequence[str]],
    ) -> tuple[Any, ...]: ...
    def _effective_card_data(self, card: Any, *, _include_display: bool = False) -> Mapping[str, Any]: ...

    def _type_parts(
        self, type_line: str
    ) -> tuple[set[str], set[str], set[str]]: ...

    def semantic_program_is_current_trusted(self, program: Any) -> bool: ...

    def _effective_static_component_keys(self, card: Any) -> set[str]: ...


@dataclass(frozen=True, slots=True)
class UntapStepSourceContext:
    source_object_id: str
    source_ref: str
    source_controller: str
    source_tapped: bool
    component_id: str
    attached_object_id: str | None = None
    public_condition_applies: bool | None = None

    def __post_init__(self) -> None:
        for field_name in (
            "source_object_id",
            "source_ref",
            "source_controller",
            "component_id",
        ):
            value = getattr(self, field_name)
            if type(value) is not str or not value:
                raise SemanticNodeError(
                    f"Untap-step {field_name} must be a nonempty string"
                )
        if type(self.source_tapped) is not bool:
            raise SemanticNodeError(
                "Untap-step source tapped state must be boolean"
            )
        if self.public_condition_applies is not None and type(self.public_condition_applies) is not bool:
            raise SemanticNodeError("Untap-step public condition result must be boolean")
        if self.attached_object_id is not None and (
            type(self.attached_object_id) is not str
            or not self.attached_object_id
        ):
            raise SemanticNodeError(
                "Untap-step attached object identity must be nonempty"
            )


@dataclass(frozen=True, slots=True)
class UntapStepNode:
    source_state: str
    turn_relation: UntapTurnRelation
    subject_relation: UntapSubjectRelation
    controller_relation: str
    predicate: ObjectQuerySpec
    instruction: UntapInstruction
    maximum: int | None


@dataclass(frozen=True, slots=True)
class StaticUntapStepParticipationHandler:
    handler_id: str = UNTAP_STEP_HANDLER_ID
    schema_version: int = 1
    family: str = "participation.untap_step.static"
    event: str = "untap.step"
    rule_references: tuple[str, ...] = ("502.3",)
    capability_dependencies: tuple[str, ...] = (
        "untap.step.static_participation",
    )

    def validate(self, descriptor: Mapping[str, Any]) -> UntapStepNode:
        exact_fields(
            descriptor,
            {
                "handler_id",
                "schema_version",
                "event",
                "condition",
                "subject",
                "instruction",
            },
            field="runtime handler",
        )
        if descriptor["handler_id"] != self.handler_id:
            raise SemanticNodeError(
                "Runtime handler ID does not match the untap-step registry"
            )
        if descriptor["schema_version"] != self.schema_version:
            raise SemanticNodeError(
                f"Unsupported {self.handler_id} schema version"
            )
        if descriptor["event"] != self.event:
            raise SemanticNodeError(
                f"{self.handler_id} must handle {self.event}"
            )

        condition = descriptor["condition"]
        if not isinstance(condition, Mapping):
            raise SemanticNodeError(
                "Untap-step condition must be an object"
            )
        exact_fields(
            condition,
            {"turn_relation", "source_state"},
            field="untap-step condition",
        )
        if condition['turn_relation']=='any':
            raise SemanticNodeError('Historical step descriptors retain their original turn relations')
        source_state = condition["source_state"]
        if type(source_state) is not str or source_state not in _SOURCE_STATES:
            raise SemanticNodeError(
                "Untap-step source state must be any or untapped"
            )
        try:
            turn_relation = UntapTurnRelation(condition["turn_relation"])
        except (TypeError, ValueError) as exc:
            raise SemanticNodeError(
                "Untap-step turn relation is unsupported"
            ) from exc

        subject = descriptor["subject"]
        if not isinstance(subject, Mapping):
            raise SemanticNodeError("Untap-step subject must be an object")
        exact_fields(
            subject,
            {"relation", "controller_relation", "predicate"},
            field="untap-step subject",
        )
        try:
            subject_relation = UntapSubjectRelation(subject["relation"])
        except (TypeError, ValueError) as exc:
            raise SemanticNodeError(
                "Untap-step subject relation is unsupported"
            ) from exc
        controller_relation = subject["controller_relation"]
        if (
            type(controller_relation) is not str
            or controller_relation not in _CONTROLLER_RELATIONS
        ):
            raise SemanticNodeError(
                "Untap-step controller relation must be any or source_controller"
            )
        try:
            predicate = ObjectQuerySpec.from_dict(subject["predicate"])
        except ObjectQueryError as exc:
            raise SemanticNodeError(str(exc)) from exc
        if (
            predicate.owner is not None
            or predicate.controller is not None
            or predicate.exclude_ref is not None
            or predicate.known_to_actor is not None
        ):
            raise SemanticNodeError(
                "Untap-step predicates reserve owner, controller, visibility, and exclusions"
            )
        if predicate.zones not in {(), ("battlefield",)}:
            raise SemanticNodeError(
                "Untap-step predicates apply only on the battlefield"
            )
        if predicate.include_phased_out:
            raise SemanticNodeError(
                "Untap-step participation excludes phased-out objects"
            )

        instruction = descriptor["instruction"]
        if not isinstance(instruction, Mapping):
            raise SemanticNodeError(
                "Untap-step instruction must be an object"
            )
        exact_fields(
            instruction,
            {"kind", "maximum"},
            field="untap-step instruction",
        )
        try:
            kind = UntapInstruction(instruction["kind"])
        except (TypeError, ValueError) as exc:
            raise SemanticNodeError(
                "Untap-step instruction kind is unsupported"
            ) from exc
        maximum = instruction["maximum"]
        node = UntapStepNode(
            source_state=source_state,
            turn_relation=turn_relation,
            subject_relation=subject_relation,
            controller_relation=controller_relation,
            predicate=predicate,
            instruction=kind,
            maximum=maximum,
        )
        self._validate_instruction(node)
        return node

    def _validate_instruction(self, node: UntapStepNode) -> None:
        if node.subject_relation is UntapSubjectRelation.LOCKED_OBJECT:
            raise SemanticNodeError("Locked untap-step subjects require a resolution-created rule")
        if node.instruction is UntapInstruction.OPTIONAL:
            raise SemanticNodeError("Static untap handler cannot represent optional untaps")
        if node.subject_relation is not UntapSubjectRelation.QUERY and node.controller_relation != "any":
            raise SemanticNodeError("Pinned untap-step subjects reserve controller relations")
        if node.instruction is UntapInstruction.LIMIT:
            if type(node.maximum) is not int or node.maximum < 0:
                raise SemanticNodeError(
                    "Untap-step limits require a nonnegative integer maximum"
                )
            if node.subject_relation is not UntapSubjectRelation.QUERY:
                raise SemanticNodeError(
                    "Untap-step limits require a query subject"
                )
        elif node.maximum is not None:
            raise SemanticNodeError(
                "Only untap-step limits may declare a maximum"
            )
        if (
            node.instruction is UntapInstruction.ADDITIONAL
            and node.turn_relation is not UntapTurnRelation.OTHER_PLAYER
        ):
            raise SemanticNodeError(
                "Additional untaps require another player's untap step"
            )

    def lower(
        self,
        descriptor: Mapping[str, Any],
        context: UntapStepSourceContext,
    ) -> tuple[UntapStepParticipation, ...]:
        node = self.validate(descriptor)
        if node.source_state == "untapped" and context.source_tapped:
            return ()
        subject_object_id = None
        if node.subject_relation is UntapSubjectRelation.SOURCE:
            subject_object_id = context.source_object_id
        elif node.subject_relation is UntapSubjectRelation.ATTACHED_OBJECT:
            subject_object_id = context.attached_object_id
            if subject_object_id is None:
                return ()
        predicate = replace(
            node.predicate,
            zones=("battlefield",),
            controller=(
                context.source_controller
                if node.controller_relation == "source_controller"
                else None
            ),
        )
        return (
            UntapStepParticipation(
                participation_id=(
                    f"{self.handler_id}:{context.source_object_id}:"
                    f"{context.component_id}"
                ),
                source_object_id=context.source_object_id,
                source_ref=context.source_ref,
                source_controller=context.source_controller,
                instruction=node.instruction,
                subject_relation=node.subject_relation,
                turn_relation=node.turn_relation,
                predicate=predicate,
                subject_object_id=subject_object_id,
                maximum=node.maximum,
            ),
        )


@dataclass(frozen=True, slots=True)
class OptionalSourceUntapStepHandler(StaticUntapStepParticipationHandler):
    handler_id: str = OPTIONAL_UNTAP_HANDLER_ID
    family: str = "participation.untap_step.static"
    capability_dependencies: tuple[str, ...] = ("untap.step.optional_source",)

    def _validate_instruction(self, node: UntapStepNode) -> None:
        if (node.instruction is not UntapInstruction.OPTIONAL
                or node.subject_relation is not UntapSubjectRelation.SOURCE
                or node.controller_relation != "source_controller"
                or node.turn_relation is not UntapTurnRelation.SUBJECT_CONTROLLER
                or node.source_state != "any" or node.maximum is not None
                or node.predicate != ObjectQuerySpec(zones=("battlefield",))):
            raise SemanticNodeError("Optional untap requires exactly its controller's source")


@dataclass(frozen=True, slots=True)
class TurnStepSkip:
    step: str
    scope: str
    requires_empty_hand: bool


@dataclass(frozen=True, slots=True)
class StaticTurnStepSkipHandler:
    handler_id: str = STATIC_STEP_SKIP_HANDLER_ID
    schema_version: int = 1
    family: str = "participation.turn_step.skip"
    event: str = STATIC_STEP_SKIP_EVENT
    rule_references: tuple[str, ...] = ("500.11", "611.3b", "614.10")
    capability_dependencies: tuple[str, ...] = (STATIC_STEP_SKIP_CAPABILITY,)

    def validate(self, descriptor: Mapping[str, Any]) -> TurnStepSkip:
        exact_fields(
            descriptor, {"handler_id", "schema_version", "event", "step", "scope", "requires_empty_hand"},
            field="Static step skip",
        )
        if (
            descriptor["handler_id"] != self.handler_id
            or type(descriptor["schema_version"]) is not int
            or descriptor["schema_version"] != self.schema_version
            or descriptor["event"] != self.event
        ):
            raise SemanticNodeError("Static step skips require their exact handler identity")
        step, scope, empty = (descriptor[key] for key in ("step", "scope", "requires_empty_hand"))
        if (
            type(step) is not str or step not in _SKIPPABLE_STEPS
            or type(scope) is not str or scope not in {"source_controller", "all_players"}
            or type(empty) is not bool
            or empty and (step, scope) != ("upkeep", "source_controller")
        ):
            raise SemanticNodeError("Static step skip requires a closed step, player scope and condition")
        return TurnStepSkip(step, scope, empty)

    def lower(self, descriptor, context) -> tuple[TurnStepSkip, ...]:
        return (self.validate(descriptor),)


@dataclass(frozen=True, slots=True)
class StaticExtraTurnSkipHandler(StaticTurnStepSkipHandler):
    handler_id: str = STATIC_EXTRA_TURN_SKIP_HANDLER_ID
    rule_references: tuple[str, ...] = ("500.7", "614.10", "616.1")
    capability_dependencies: tuple[str, ...] = (STATIC_STEP_SKIP_CAPABILITY, "turn.boundary.scheduled_skip")

    def validate(self, descriptor: Mapping[str, Any]) -> TurnStepSkip:
        expected = {
            "handler_id": self.handler_id, "schema_version": self.schema_version, "event": self.event,
            "step": EXTRA_TURN_SKIP_STEP, "scope": "source_opponents", "requires_empty_hand": False,
        }
        if (descriptor != expected or type(descriptor["schema_version"]) is not int
                or descriptor["requires_empty_hand"] is not False):
            raise SemanticNodeError("A static extra-turn skip requires its exact opposing turn scope")
        return TurnStepSkip(EXTRA_TURN_SKIP_STEP, "source_opponents", False)


@dataclass(frozen=True, slots=True)
class PrintedPhasing:
    """One current literal Phasing instruction."""


@dataclass(frozen=True, slots=True)
class PrintedPhasingHandler:
    handler_id: str = PHASING_HANDLER_ID
    schema_version: int = 1
    family: str = PHASING_CAPABILITY
    event: str = PHASING_EVENT
    rule_references: tuple[str, ...] = ("502.1", "702.26a", "702.26g", "702.26n")
    capability_dependencies: tuple[str, ...] = (PHASING_CAPABILITY,)

    def validate(self, descriptor):
        exact_fields(descriptor, {"handler_id", "schema_version", "event"}, field="printed Phasing")
        if (descriptor["handler_id"] != self.handler_id or type(descriptor["schema_version"]) is not int
                or descriptor["schema_version"] != self.schema_version or descriptor["event"] != self.event):
            raise SemanticNodeError("Printed Phasing handler identity changed")
        return PrintedPhasing()

    def lower(self, descriptor, context):
        return (self.validate(descriptor),)


class UntapStepComponentRegistry(
    RuntimeComponentRegistry[
        UntapStepSourceContext,
        UntapStepParticipation | TurnStepSkip | PrintedPhasing | QueuedDraw,
    ]
):
    pass


@dataclass(frozen=True, slots=True)
class FixedUntapSelectionLimitHandler(StaticUntapStepParticipationHandler):
    handler_id: str = 'participation.untap-step.fixed-selection-limit.v1'
    family: str = 'participation.untap_step.fixed_selection_limit'
    capability_dependencies: tuple[str, ...] = ('untap.step.fixed_selection_limit',)

    def _validate_instruction(self, node: UntapStepNode) -> None:
        super(FixedUntapSelectionLimitHandler, self)._validate_instruction(node)
        if (node.instruction is not UntapInstruction.LIMIT
                or node.turn_relation is not UntapTurnRelation.SUBJECT_CONTROLLER
                or node.maximum > 10):
            raise SemanticNodeError('Fixed untap limits require a closed own-step selection bound')

    def lower(self, descriptor, context):
        from dataclasses import fields
        return tuple(FixedUntapSelectionLimit(**{field.name:getattr(row,field.name)
            for field in fields(UntapStepParticipation)})
            for row in super(FixedUntapSelectionLimitHandler, self).lower(descriptor, context))


@lru_cache(maxsize=1)
def default_untap_step_component_registry() -> UntapStepComponentRegistry:
    from .conditional_untap import ConditionalUntapStepParticipationHandler
    from .command_step_emblems import CommandEmblemDrawHandler

    from ..rules.untap_type_choices import UntapTypeChoiceHandler
    registry = UntapStepComponentRegistry(
        (StaticUntapStepParticipationHandler(), OptionalSourceUntapStepHandler(),
         ConditionalUntapStepParticipationHandler(),
         UntapTypeChoiceHandler(), FixedUntapSelectionLimitHandler(), StaticTurnStepSkipHandler(), StaticExtraTurnSkipHandler(),
         PrintedPhasingHandler(), CommandEmblemDrawHandler())
    )
    return registry.freeze_with_capabilities(load_default_capability_registry())


def _active_step_programs(host: UntapStepHost, event: str):
    from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE

    for source in host._semantic_event_sources(zones={"battlefield"}):
        if (
            source.zone != "battlefield"
            or source.phased_out
            or source.controller not in host.active_seats
        ):
            continue
        programs = host.semantics.runtime_handler_programs_for_oracle(
            copiable_oracle_id(source),
            active_zone="battlefield",
            event=event,
        )
        for program in programs:
            if not host.semantic_program_is_current_trusted(program):
                continue
            if (CURRENT_ABILITY_FRAGMENT_COVERAGE in program.coverage
                    and program.key not in host._effective_static_component_keys(source)):
                continue
            yield source, program

    from .command_step_emblems import UNTAP_EVENT, command_step_programs

    if event == UNTAP_EVENT:
        yield from command_step_programs(host, event)


def current_phasing_object_ids(host: UntapStepHost, candidates: set[str]) -> frozenset[str]:
    """Require printed authority or an applied grant for each effective keyword."""
    from ..continuous_effect_model import ContinuousEffect, ContinuousEffectOrigin, Layer
    from ..continuous_effect_state import active_resolution_effects
    from ..continuous_effects import _recipient_operations

    static_effects = None

    def trusted_grant(effect, active):
        nonlocal static_effects
        if effect.origin is ContinuousEffectOrigin.RESOLUTION:
            return effect in active
        if effect.origin is not ContinuousEffectOrigin.STATIC_ABILITY:
            return False
        # Reuse the same trusted program collection and layer-six keys as
        # characteristic evaluation. A display row by itself confers no authority.
        if static_effects is None:
            static_effects = tuple(host._battlefield_program_characteristic_effects(
                maximum_layer=None, enforce_static_components=True,
                keys=host._effective_static_component_key_map(),
            ))
        return effect in static_effects

    printed = current_printed_phasing_object_ids(host)
    supported = candidates.intersection(printed)
    for oid in sorted(candidates - printed):
        card = host.state.cards[oid]
        # Use the evaluator's applied effects, never the raw journal or public
        # inspection rows. In particular, a locked grant may have been denied.
        snapshot = host._effective_card_data(card, _include_display=True)
        active = active_resolution_effects(host.state, card)
        context = {"object_id": oid, "logical_object_id": card.logical_object_id}
        if any(
            trusted_grant(effect, active)
            for effect in snapshot.get("_display_effects", ())
            if isinstance(effect, ContinuousEffect)
            and effect.layer is Layer.ABILITY
            for operation in _recipient_operations(effect, context)
            if operation.op == "add_ability" and operation.value.casefold() == "phasing"
        ):
            supported.add(oid)
    return frozenset(supported)


def current_printed_phasing_object_ids(host: UntapStepHost) -> frozenset[str]:
    handler = PrintedPhasingHandler()
    return frozenset(source.object_id for source, program in _active_step_programs(host, PHASING_EVENT)
                     if any(handler.validate(descriptor) for descriptor in program.handlers))


def static_extra_turn_skip_dependencies(program):
    from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
    from ..turn_skip_model import TURN_SKIP_CAPABILITY

    marked = any(descriptor.get("handler_id") == STATIC_EXTRA_TURN_SKIP_HANDLER_ID
                 for descriptor in program.handlers)
    if not marked and program.provenance.get("template_id") != STATIC_EXTRA_TURN_SKIP_TEMPLATE:
        return ()
    if (not marked or len(program.handlers) != 1 or program.effects or program.event_condition is not None
            or program.cost_schema is not None or program.target_schema is not None
            or (program.event, program.active_zone) != (STATIC_STEP_SKIP_EVENT, "battlefield")
            or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage):
        raise ValueError("A static extra-turn replacement requires its complete live source")
    StaticExtraTurnSkipHandler().validate(program.handlers[0])
    return (STATIC_STEP_SKIP_CAPABILITY, TURN_SKIP_CAPABILITY)


def active_step_skip_sources(host: UntapStepHost, active: str, step: str):
    if (
        step not in _SKIPPABLE_STEPS and step != EXTRA_TURN_SKIP_STEP
        or active not in host.active_seats
        or not host.semantics.programs_for_event(STATIC_STEP_SKIP_EVENT)
    ):
        return
    step_handler = StaticTurnStepSkipHandler()
    extra_turn_handler = StaticExtraTurnSkipHandler()
    for source, program in _active_step_programs(host, STATIC_STEP_SKIP_EVENT):
        for index, descriptor in enumerate(program.handlers):
            handler = extra_turn_handler if descriptor.get("handler_id") == extra_turn_handler.handler_id else step_handler
            skip = handler.validate(descriptor)
            if (skip.step != step or skip.scope == "source_controller" and source.controller != active
                    or skip.scope == "source_opponents" and source.controller == active):
                continue
            if skip.requires_empty_hand and host.state.players[active].zones["hand"]:
                continue
            yield source, program.key, index


def current_step_is_skipped(host: UntapStepHost, active: str, step: str) -> bool:
    return next(active_step_skip_sources(host, active, step), None) is not None


def collect_untap_step_participations(
    host: UntapStepHost,
) -> tuple[UntapStepParticipation, ...]:
    from .conditional_untap import conditional_untap_applies

    registry = default_untap_step_component_registry()
    participations: list[UntapStepParticipation] = []
    for source, program in _active_step_programs(host, "untap.step"):
        for descriptor_index, descriptor in enumerate(program.handlers):
            participations.extend(
                registry.lower(
                    descriptor,
                    UntapStepSourceContext(
                        source_object_id=source.object_id,
                        source_ref=source.ref,
                        source_controller=source.controller,
                        source_tapped=bool(source.tapped),
                        component_id=f"{program.key}:{descriptor_index}",
                        public_condition_applies=conditional_untap_applies(host, source, descriptor),
                        attached_object_id=(
                            source.attached_to
                            if source.attached_to in host.state.cards
                            else None
                        ),
                    ),
                )
            )
    participations.extend(attached_activation_untap_participations(host))
    from ..rules.untap_permissions import attached_restraint_step_participations, resolved_restraint_step_participations
    participations.extend(attached_restraint_step_participations(host))
    participations.extend(resolved_restraint_step_participations(host))
    return tuple(
        sorted(
            participations,
            key=lambda value: value.participation_id,
        )
    )


@characteristic_read_method
def current_untap_step_plan(
    host: UntapStepHost,
    active_player: str,
) -> UntapStepPlan:
    participations = collect_untap_step_participations(host)
    types = next((row.scope.permanent_types for row in getattr(host.state, "next_player_untap_restrictions", ())
                  if row.player == active_player), frozenset())
    if not participations and not types:
        return plan_untap_step(active_player, (), ())

    rows = []
    for card in host.state.cards.values():
        if card.zone != "battlefield" or card.phased_out:
            continue
        effective = host._effective_card_data(card)
        rows.append(
            object_query_result(
                card,
                effective,
                type_parts=host._type_parts(
                    str(effective.get("type_line") or "")
                ),
                known_to_actor=True,
                attached_to_ref=(
                    host.state.cards[card.attached_to].ref
                    if card.attached_to in host.state.cards
                    else None
                ),
            )
        )
    prohibited = (row.object_id for row in rows if row.controller == active_player and not types.isdisjoint(row.types))
    return plan_untap_step(
        active_player,
        rows,
        participations,
        prohibited_object_ids=prohibited,
    )


__all__ = [
    "collect_untap_step_participations",
    "current_untap_step_plan",
    "default_untap_step_component_registry",
    "StaticUntapStepParticipationHandler",
    "UNTAP_STEP_HANDLER_ID",
    "UntapStepComponentRegistry",
    "UntapStepHost",
    "UntapStepNode",
    "UntapStepSourceContext",
]
