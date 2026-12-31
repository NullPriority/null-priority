from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping, Protocol, Sequence

from ..replacement_effects import (
    CreateAffectedObjectCounter,
    ReplacementClass,
    ReplacementEffect,
)
from .component_registry import (
    RuntimeComponentRegistry,
    exact_fields,
    validate_handler_envelope,
)
from .context import SemanticNodeError
from .zone_replacement_inputs import intrinsic_subject_replacement_effects
from .zone_replacement_model import (
    SUPPORTED_ZONE_DESTINATIONS,
    ZoneChangeReplacementContext,
    ZoneChangeSubjectSnapshot,
    ZoneDestinationIntent,
    ZoneDestinationReplacementNode,
)

_DESTINATION_HANDLER_ID = "replacement.zone.destination.v1"
_COUNTERS_FIELD = "counters"


class ZoneReplacementHost(Protocol):
    state: Any
    semantics: Any
    card_db: Any

    @property
    def active_seats(self) -> list[str]: ...

    def _semantic_event_sources(
        self, *, zones: set[str]
    ) -> Sequence[Any]: ...

    def semantic_program_is_current_trusted(self, program: Any) -> bool: ...

    def apnap_order(self, *, start: str | None = None) -> list[str]: ...

    def _effective_card_data(self, card: Any) -> Mapping[str, Any]: ...

    def _effective_static_component_keys(
        self,
        card: Any,
        *,
        prospective_zone: str | None = None,
        prospective_controller: str | None = None,
    ) -> tuple[str, ...]: ...

    def card_record(self, card: Any) -> Any: ...

    def _type_parts(
        self, type_line: str
    ) -> tuple[set[str], set[str], set[str]]: ...

    def _log(
        self,
        actor: str | None,
        code: str,
        message: str,
        details: Mapping[str, Any] | None = None,
        *,
        importance: int = 1,
        changed_objects: Sequence[str] | None = None,
        visibility: Sequence[str] | None = None,
    ) -> Any: ...


@dataclass(frozen=True, slots=True)
class ZoneDestinationReplacementHandler:
    handler_id: str = _DESTINATION_HANDLER_ID
    schema_version: int = 1
    family: str = "replacement.zone.destination"
    event: str = "zone.change"
    rule_references: tuple[str, ...] = (
        "400.6",
        "614.1",
        "614.1a",
        "614.5",
        "616.1",
        "616.1f",
        "616.2",
    )
    capability_dependencies: tuple[str, ...] = (
        "zone.change.destination_replacement",
    )

    def validate(
        self, descriptor: Mapping[str, Any]
    ) -> ZoneDestinationReplacementNode:
        validate_handler_envelope(self, descriptor, {"condition", "destination", _COUNTERS_FIELD})
        condition = descriptor["condition"]
        if not isinstance(condition, Mapping):
            raise SemanticNodeError("runtime handler condition must be an object")
        exact_fields(
            condition,
            {"destination", "object_kind", "owner_relation"},
            field="runtime handler condition",
        )
        destination = str(condition["destination"] or "")
        object_kind = str(condition["object_kind"] or "")
        owner_relation = str(condition["owner_relation"] or "")
        replacement_destination = str(descriptor["destination"] or "")
        if (
            destination not in SUPPORTED_ZONE_DESTINATIONS
            or replacement_destination not in SUPPORTED_ZONE_DESTINATIONS
        ):
            raise SemanticNodeError(
                "Zone destination replacement requires supported game zones"
            )
        if object_kind != "card":
            raise SemanticNodeError(
                "Zone destination replacement currently requires object_kind=card"
            )
        if owner_relation != "opponent":
            raise SemanticNodeError(
                "Zone destination replacement currently requires "
                "owner_relation=opponent"
            )
        counters_value = descriptor[_COUNTERS_FIELD]
        if not isinstance(counters_value, Mapping):
            raise SemanticNodeError("replacement counters must be an object")
        counters: list[tuple[str, int]] = []
        for raw_name, raw_amount in counters_value.items():
            name = " ".join(str(raw_name).casefold().split())
            if (
                not name
                or type(raw_amount) is not int
                or int(raw_amount) < 1
            ):
                raise SemanticNodeError(
                    "replacement counters require positive integer amounts"
                )
            counters.append((name, int(raw_amount)))
        return ZoneDestinationReplacementNode(
            destination=destination,
            object_kind=object_kind,
            owner_relation=owner_relation,
            replacement_destination=replacement_destination,
            counters=tuple(sorted(counters)),
        )

    def lower(
        self,
        descriptor: Mapping[str, Any],
        context: ZoneChangeReplacementContext,
    ) -> tuple[ZoneDestinationIntent, ...]:
        node = self.validate(descriptor)
        if (
            context.destination != node.destination
            or not context.is_card_object
            or context.object_owner == context.source_controller
        ):
            return ()
        return (
            ZoneDestinationIntent(
                handler_id=self.handler_id,
                source_ref=context.source_ref,
                destination=node.replacement_destination,
                counters=node.counters,
            ),
        )

    def replacement_effect(
        self,
        descriptor: Mapping[str, Any],
        context: ZoneChangeReplacementContext,
    ) -> ReplacementEffect:
        node = self.validate(descriptor)
        return self._source_replacement_effect(
            node,
            source_ref=context.source_ref,
            source_controller=context.source_controller,
            component_id=(
                context.component_id or node.replacement_destination
            ),
        )

    def source_replacement_effect(
        self,
        descriptor: Mapping[str, Any],
        *,
        source_ref: str,
        source_controller: str,
        component_id: str,
    ) -> ReplacementEffect:
        return self._source_replacement_effect(
            self.validate(descriptor),
            source_ref=source_ref,
            source_controller=source_controller,
            component_id=component_id,
        )

    def _source_replacement_effect(
        self,
        node: ZoneDestinationReplacementNode,
        *,
        source_ref: str,
        source_controller: str,
        component_id: str,
    ) -> ReplacementEffect:
        if not source_ref or not source_controller or not component_id:
            raise SemanticNodeError(
                "Zone replacement sources require stable identity"
            )
        operations: list[Mapping[str, Any]] = [
            {
                "op": "set",
                "field": "destination",
                "value": node.replacement_destination,
            }
        ]
        for index, (name, amount) in enumerate(node.counters):
            operations.append(
                CreateAffectedObjectCounter(
                    counter_name=name,
                    amount=amount,
                    placing_player=source_controller,
                    source_ref=source_ref,
                    sequence=index,
                )
            )
        return ReplacementEffect(
            effect_id=(
                f"{self.handler_id}:{source_ref}:{component_id}"
            ),
            source_id=source_ref,
            event_kind=self.event,
            replacement_class=ReplacementClass.OTHER,
            conditions={
                "destination": {"eq": node.destination},
                "object_kind": {"eq": node.object_kind},
                "owner": {"not_in": [source_controller]},
            },
            operations=tuple(operations),
            label=(
                f"{source_ref}: put the card into "
                f"{node.replacement_destination} instead"
            ),
        )


class ZoneChangeReplacementRegistry(
    RuntimeComponentRegistry[
        ZoneChangeReplacementContext,
        ZoneDestinationIntent,
    ]
):
    def replacement_effect(
        self,
        descriptor: Mapping[str, Any],
        context: ZoneChangeReplacementContext,
    ) -> ReplacementEffect:
        return self._compile_replacement_effect(descriptor, context)

    def source_replacement_effect(
        self,
        descriptor: Mapping[str, Any],
        *,
        source_ref: str,
        source_controller: str,
        component_id: str,
        source_context: Any = None,
    ) -> ReplacementEffect | None:
        handler = self._handler(descriptor)
        compiler = getattr(handler, "source_replacement_effect", None)
        if compiler is None:
            raise SemanticNodeError(
                f"Runtime handler {handler.handler_id} cannot compile a "
                "source replacement effect"
            )
        return compiler(
            descriptor,
            source_ref=source_ref,
            source_controller=source_controller,
            component_id=component_id,
            **({'source_context':source_context} if source_context is not None else {}),
        )

    def source_replacement_effects(self, descriptor, *, source_ref, source_controller,
                                   component_id, source_context=None) -> tuple[ReplacementEffect, ...]:
        handler = self._handler(descriptor)
        compiler = getattr(handler, 'source_replacement_effects', None)
        if compiler is not None:
            effects = tuple(compiler(descriptor, source_ref=source_ref,
                source_controller=source_controller, component_id=component_id,
                source_context=source_context))
            if any(not isinstance(effect, ReplacementEffect) for effect in effects):
                raise SemanticNodeError('Source replacement compilation must be typed')
            return effects
        effect = self.source_replacement_effect(descriptor, source_ref=source_ref,
            source_controller=source_controller, component_id=component_id, source_context=source_context)
        return () if effect is None else (effect,)

    def subject_replacement_effect(
        self,
        descriptor: Mapping[str, Any],
        *,
        subject: ZoneChangeSubjectSnapshot,
        component_id: str,
    ) -> ReplacementEffect | None:
        handler = self._handler(descriptor)
        compiler = getattr(handler, "subject_replacement_effect", None)
        if compiler is None:
            raise SemanticNodeError(
                f"Runtime handler {handler.handler_id} cannot compile an "
                "affected-object replacement effect"
            )
        return compiler(
            descriptor,
            subject=subject,
            component_id=component_id,
        )

    def subject_replacement_effects(
        self,
        descriptor: Mapping[str, Any],
        *,
        subject: ZoneChangeSubjectSnapshot,
        component_id: str,
        host: ZoneReplacementHost | None = None,
        simultaneous_departures: tuple[str, ...] = (),
    ) -> tuple[ReplacementEffect, ...]:
        return intrinsic_subject_replacement_effects(
            self._handler(descriptor), descriptor, subject=subject, component_id=component_id,
            host=host, simultaneous_departures=simultaneous_departures, fallback=self.subject_replacement_effect,
        )
