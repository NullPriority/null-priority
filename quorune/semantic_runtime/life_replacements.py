from __future__ import annotations
from ..entry_copy import copiable_oracle_id

from dataclasses import dataclass, replace
from functools import lru_cache
from typing import Any, Mapping, Protocol, Sequence

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..native_rules import native
from ..replacement.operations import MultiplyAmount, SetField
from ..replacement_effects import ReplacementClass, ReplacementEffect
from ..rules.capabilities import load_default_capability_registry
from ..life_gain_permission import FixedLifeGainProhibitionSpec, ControllerLifeTotalProhibition
from .component_registry import RuntimeComponentRegistry, exact_fields
from .current_ability_components import program_has_current_ability_fragments
from .context import SemanticNodeError


_LIFE_GAIN_HANDLER_ID = "replacement.life.gain.multiplier.v1"
ALL_LIFE_GAIN_ZERO_HANDLER_ID = "replacement.life.gain.multiplier.all_to_zero.v1"
LOW_LIFE_GAIN_MULTIPLIER_HANDLER_ID = "replacement.life.gain.multiplier.low_life.v1"
LOW_LIFE_GAIN_MULTIPLIER_CAPABILITY = "life.gain.replacement.controller_at_five_or_less"
_LOW_LIFE_GAIN_CEILING = 5
_LIFE_GAIN_ADDITION_HANDLER_ID = "replacement.life.gain.addition.v1"
_LIFE_GAIN_ADDITION_CAPABILITY = "life.gain.replacement.static_addition"
OPPONENT_LIFE_GAIN_TO_LOSS_HANDLER_ID = "replacement.life.gain.to_loss.opponent.v1"
OPPONENT_LIFE_GAIN_TO_LOSS_CAPABILITY = "life.gain.replacement.to_loss.opponent"
OPPONENT_LIFE_LOSS_MULTIPLIER_HANDLER_ID = "replacement.life.loss.multiplier.opponent_own_turn.v1"
OPPONENT_LIFE_LOSS_MULTIPLIER_CAPABILITY = "life.loss.replacement.opponent_during_controller_turn"
RADIATION_LIFE_LOSS_TO_GAIN_HANDLER_ID = "replacement.life.radiation_loss_to_gain.v1"
RADIATION_LIFE_LOSS_TO_GAIN_CAPABILITY = "replacement.life.radiation_loss_to_gain"
_RELATIONS = {"any", "source_controller", "opponent"}


class LifeReplacementSemantics(Protocol):
    def runtime_handler_programs_for_oracle(
        self,
        oracle_id: str,
        *,
        active_zone: str,
        event: str,
    ) -> Sequence[Any]: ...


class LifeReplacementPlayer(Protocol):
    life: int


class LifeReplacementState(Protocol):
    players: Mapping[str, LifeReplacementPlayer]


class LifeReplacementHost(Protocol):
    semantics: LifeReplacementSemantics
    state: LifeReplacementState
    active_seats: list[str]

    def _effective_static_component_key_map(self) -> Mapping[str, Sequence[str]]: ...

    def _semantic_event_sources(
        self, *, zones: set[str] | None = None
    ) -> list[Any]: ...

    def _effective_card_data(self, source: Any) -> Mapping[str, Any]: ...

    def semantic_program_is_current_trusted(self, program: Any) -> bool: ...


@dataclass(frozen=True, slots=True)
class LifeReplacementSourceContext:
    source_ref: str
    source_controller: str
    component_id: str = ""

    def __post_init__(self) -> None:
        if not self.source_ref or not self.source_controller:
            raise SemanticNodeError(
                "Life replacements require a source and controller"
            )


@dataclass(frozen=True, slots=True)
class LifeGainMultiplierNode:
    affected_player_relation: str
    multiplier: int


@dataclass(frozen=True, slots=True)
class LifeGainAdditionNode:
    affected_player_relation: str
    addition: int


def _relation_condition(
    relation: str,
    source_controller: str,
) -> Mapping[str, Any] | None:
    if relation == "any":
        return None
    if relation == "source_controller":
        return {"eq": source_controller}
    return {"not_in": [source_controller, None]}


def _relation(value: Any, *, field: str) -> str:
    relation = str(value)
    if relation not in _RELATIONS:
        raise SemanticNodeError(
            f"{field} must be any, source_controller, or opponent"
        )
    return relation


def _life_gain_modification(descriptor, *, handler_id, schema_version, event):
    exact_fields(
        descriptor,
        {"handler_id", "schema_version", "event", "condition", "modification"},
        field="runtime handler",
    )
    if descriptor["handler_id"] != handler_id:
        raise SemanticNodeError("Runtime handler ID does not match registry")
    if descriptor["schema_version"] != schema_version:
        raise SemanticNodeError(f"Unsupported {handler_id} schema version")
    if descriptor["event"] != event:
        raise SemanticNodeError(f"{handler_id} must handle {event}")
    condition = descriptor["condition"]
    if not isinstance(condition, Mapping):
        raise SemanticNodeError("Life-gain replacement condition must be an object")
    exact_fields(condition, {"affected_player_relation"}, field="life-gain replacement condition")
    modification = descriptor["modification"]
    if not isinstance(modification, Mapping):
        raise SemanticNodeError("Life-gain replacement modification must be an object")
    relation = _relation(condition["affected_player_relation"], field="condition.affected_player_relation")
    return relation, modification


def from_radiation(effect: ReplacementEffect) -> ReplacementEffect:
    """Narrow a trusted loss replacement without widening its player or amount scope."""
    from ..rad_counter_model import RADIATION_CAUSE

    if (effect.event_kind != "life.change" or effect.conditions.get("direction") != {"eq": "loss"}
            or "cause" in effect.conditions):
        raise SemanticNodeError("Expected an unqualified life-loss replacement")
    return replace(effect, conditions={**effect.conditions, "cause": {"eq": RADIATION_CAUSE}})


def _positive_life_amount_replacement(context, *, handler_id, event, relation, quantity, operation, label, direction="gain"):
    conditions = {"direction": {"eq": direction}, "amount": {"not_in": [0]}}
    affected = _relation_condition(relation, context.source_controller)
    if affected is not None:
        conditions["affected_player"] = affected
    component_id = context.component_id or str(quantity)
    return ReplacementEffect(
        effect_id=f"{handler_id}:{context.source_ref}:{component_id}",
        source_id=context.source_ref,
        event_kind=event,
        replacement_class=ReplacementClass.OTHER,
        conditions=conditions,
        operations=(operation,),
        label=f"{context.source_ref}: {label}",
    )


@dataclass(frozen=True, slots=True)
class LifeGainMultiplierHandler:
    handler_id: str = _LIFE_GAIN_HANDLER_ID
    schema_version: int = 1
    family: str = "replacement.life.gain.multiplier"
    event: str = "life.change"
    rule_references: tuple[str, ...] = (
        "119.3",
        "119.10",
        "614.1",
        "616.1",
        "616.1f",
        "616.1g",
    )
    capability_dependencies: tuple[str, ...] = (
        "life.gain.replacement.static_multiplier",
    )

    def validate(
        self, descriptor: Mapping[str, Any]
    ) -> LifeGainMultiplierNode:
        relation, modification = _life_gain_modification(
            descriptor, handler_id=self.handler_id, schema_version=self.schema_version, event=self.event,
        )
        exact_fields(modification, {"multiplier"}, field="life-gain replacement modification")
        multiplier = modification["multiplier"]
        if self.handler_id == ALL_LIFE_GAIN_ZERO_HANDLER_ID:
            if (type(descriptor["schema_version"]) is not int or relation != "any"
                    or type(multiplier) is not int or multiplier != 0):
                raise SemanticNodeError("The all-player life-gain replacement requires an exact zero result")
            return LifeGainMultiplierNode(affected_player_relation=relation, multiplier=multiplier)
        if type(multiplier) is not int or multiplier < 2:
            raise SemanticNodeError("Life-gain multiplier must be an integer of at least 2")
        if self.handler_id == LOW_LIFE_GAIN_MULTIPLIER_HANDLER_ID and (
            type(descriptor["schema_version"]) is not int or relation != "source_controller" or multiplier != 2
        ):
            raise SemanticNodeError("The low-life replacement requires its source-controller doubling")
        return LifeGainMultiplierNode(affected_player_relation=relation, multiplier=multiplier)

    def replacement_effect(
        self,
        descriptor: Mapping[str, Any],
        context: LifeReplacementSourceContext,
    ) -> ReplacementEffect:
        node = self.validate(descriptor)
        return _positive_life_amount_replacement(
            context, handler_id=self.handler_id, event=self.event, relation=node.affected_player_relation,
            quantity=node.multiplier, operation={"op": "multiply", "field": "amount", "factor": node.multiplier},
            label="gain no life" if node.multiplier == 0 else "multiply life gained",
        )

    def lower(
        self,
        descriptor: Mapping[str, Any],
        context: LifeReplacementSourceContext,
    ) -> tuple[ReplacementEffect, ...]:
        return (self.replacement_effect(descriptor, context),)


@dataclass(frozen=True, slots=True)
class LifeGainAdditionHandler:
    handler_id: str = _LIFE_GAIN_ADDITION_HANDLER_ID
    schema_version: int = 1
    family: str = "replacement.life.gain.addition"
    event: str = "life.change"
    rule_references: tuple[str, ...] = (
        "119.10", "120.4c", "614.1", "614.5", "616.1", "616.1f",
    )
    capability_dependencies: tuple[str, ...] = (_LIFE_GAIN_ADDITION_CAPABILITY,)

    def validate(self, descriptor: Mapping[str, Any]) -> LifeGainAdditionNode:
        relation, modification = _life_gain_modification(
            descriptor, handler_id=self.handler_id, schema_version=self.schema_version, event=self.event,
        )
        if type(descriptor["schema_version"]) is not int or relation != "source_controller":
            raise SemanticNodeError("Life-gain addition requires its versioned source-controller scope")
        exact_fields(modification, {"addition"}, field="life-gain replacement modification")
        amount = modification["addition"]
        if type(amount) is not int or amount < 1:
            raise SemanticNodeError("Life-gain addition must be a positive integer")
        return LifeGainAdditionNode(affected_player_relation=relation, addition=amount)

    def replacement_effect(
        self,
        descriptor: Mapping[str, Any],
        context: LifeReplacementSourceContext,
    ) -> ReplacementEffect:
        node = self.validate(descriptor)
        return _positive_life_amount_replacement(
            context, handler_id=self.handler_id, event=self.event, relation=node.affected_player_relation,
            quantity=node.addition, operation={"op": "add", "field": "amount", "amount": node.addition},
            label="add to life gained",
        )

    def lower(
        self,
        descriptor: Mapping[str, Any],
        context: LifeReplacementSourceContext,
    ) -> tuple[ReplacementEffect, ...]:
        return (self.replacement_effect(descriptor, context),)


@dataclass(frozen=True, slots=True)
class OpponentLifeGainToLossHandler:
    handler_id: str = OPPONENT_LIFE_GAIN_TO_LOSS_HANDLER_ID
    schema_version: int = 1
    family: str = "replacement.life.gain.to_loss"
    event: str = "life.change"
    rule_references: tuple[str, ...] = (
        "119.3", "119.7", "119.9", "119.10", "120.4c", "614.1",
        "614.4", "614.5", "614.6", "616.1", "616.1f",
    )
    capability_dependencies: tuple[str, ...] = (OPPONENT_LIFE_GAIN_TO_LOSS_CAPABILITY,)

    def validate(self, descriptor: Mapping[str, Any]) -> None:
        exact_fields(descriptor, {"handler_id", "schema_version", "event"}, field="runtime handler")
        if (descriptor["handler_id"] != self.handler_id
                or type(descriptor["schema_version"]) is not int
                or descriptor["schema_version"] != self.schema_version
                or descriptor["event"] != self.event):
            raise SemanticNodeError("Opposing life-gain conversion requires its exact versioned life-change descriptor")

    def replacement_effect(
        self, descriptor: Mapping[str, Any], context: LifeReplacementSourceContext,
    ) -> ReplacementEffect:
        self.validate(descriptor)
        return _positive_life_amount_replacement(
            context, handler_id=self.handler_id, event=self.event, relation="opponent",
            quantity="opponent", operation=SetField(field="direction", value="loss"),
            label="lose that much life instead",
        )

    def lower(
        self, descriptor: Mapping[str, Any], context: LifeReplacementSourceContext,
    ) -> tuple[ReplacementEffect, ...]:
        return (self.replacement_effect(descriptor, context),)


@dataclass(frozen=True, slots=True)
class OpponentOwnTurnLossMultiplierHandler:
    handler_id: str = OPPONENT_LIFE_LOSS_MULTIPLIER_HANDLER_ID
    schema_version: int = 1
    family: str = "replacement.life.loss.multiplier"
    event: str = "life.change"
    rule_references: tuple[str, ...] = ("118.11", "119.3", "119.4", "120.4c", "614.1", "616.1")
    capability_dependencies: tuple[str, ...] = (OPPONENT_LIFE_LOSS_MULTIPLIER_CAPABILITY,)

    def validate(self, descriptor: Mapping[str, Any]) -> None:
        if not native.valid_life_loss_multiplier_descriptor(descriptor, self.handler_id):
            raise SemanticNodeError("Opposing life-loss doubling requires its closed own-turn descriptor")

    def replacement_effect(self, descriptor: Mapping[str, Any], context: LifeReplacementSourceContext) -> ReplacementEffect:
        self.validate(descriptor)
        return _positive_life_amount_replacement(
            context, handler_id=self.handler_id, event=self.event, relation="opponent", direction="loss", quantity=2,
            operation=MultiplyAmount("amount", 2), label="multiply life lost",
        )

    def lower(self, descriptor: Mapping[str, Any], context: LifeReplacementSourceContext) -> tuple[ReplacementEffect, ...]:
        return (self.replacement_effect(descriptor, context),)


@dataclass(frozen=True, slots=True)
class RadiationLifeLossToGainHandler:
    """Replace life loss caused by radiation for the source's controller with life gain (CR 614.1, 725.1)."""

    handler_id: str = RADIATION_LIFE_LOSS_TO_GAIN_HANDLER_ID
    schema_version: int = 1
    family: str = "replacement.life.radiation_loss_to_gain"
    event: str = "life.change"
    rule_references: tuple[str, ...] = ("119.3", "119.7", "614.1", "614.5", "616.1", "725.1")
    capability_dependencies: tuple[str, ...] = ("life.change.effect", "variant.rad.inherent_resolution")

    def validate(self, descriptor: Mapping[str, Any]) -> None:
        exact_fields(descriptor, {"handler_id", "schema_version", "event"}, field="runtime handler")
        if (
            descriptor["handler_id"] != self.handler_id
            or type(descriptor["schema_version"]) is not int
            or descriptor["schema_version"] != self.schema_version
            or descriptor["event"] != self.event
        ):
            raise SemanticNodeError("Radiation life-loss replacement requires its exact versioned descriptor")

    def replacement_effect(
        self,
        descriptor: Mapping[str, Any],
        context: LifeReplacementSourceContext,
    ) -> ReplacementEffect:
        self.validate(descriptor)
        base = _positive_life_amount_replacement(
            context,
            handler_id=self.handler_id,
            event=self.event,
            relation="source_controller",
            direction="loss",
            quantity="radiation",
            operation=SetField(field="direction", value="gain"),
            label="gain life rather than lose life from radiation",
        )
        return from_radiation(base)

    def lower(
        self,
        descriptor: Mapping[str, Any],
        context: LifeReplacementSourceContext,
    ) -> tuple[ReplacementEffect, ...]:
        return (self.replacement_effect(descriptor, context),)


class LifeReplacementRegistry(
    RuntimeComponentRegistry[
        LifeReplacementSourceContext,
        ReplacementEffect | FixedLifeGainProhibitionSpec | ControllerLifeTotalProhibition,
    ]
):
    def replacement_effect(
        self,
        descriptor: Mapping[str, Any],
        context: LifeReplacementSourceContext,
    ) -> ReplacementEffect:
        return self._compile_replacement_effect(descriptor, context)


@lru_cache(maxsize=1)
def default_life_replacement_registry() -> LifeReplacementRegistry:
    from .life_prohibitions import LifeGainProhibitionHandler, LifeTotalProhibitionHandler
    registry = LifeReplacementRegistry((
        LifeGainMultiplierHandler(),
        LifeGainMultiplierHandler(handler_id=ALL_LIFE_GAIN_ZERO_HANDLER_ID),
        LifeGainMultiplierHandler(
            handler_id=LOW_LIFE_GAIN_MULTIPLIER_HANDLER_ID,
            capability_dependencies=(LOW_LIFE_GAIN_MULTIPLIER_CAPABILITY,),
        ),
        LifeGainAdditionHandler(), OpponentLifeGainToLossHandler(), OpponentOwnTurnLossMultiplierHandler(),
        RadiationLifeLossToGainHandler(),
        LifeGainProhibitionHandler(), LifeTotalProhibitionHandler(),
    ))
    return registry.freeze_with_capabilities(load_default_capability_registry())


def collect_life_change_replacement_effects(
    host: LifeReplacementHost,
    *,
    sources: Sequence[Any] | None = None,
    source_zones: Mapping[str, str] | None = None,
    scoped_handler: str | None = None,
) -> tuple[ReplacementEffect, ...]:
    """Compile trusted life-change replacements from one source snapshot."""

    candidates = (
        list(sources)
        if sources is not None
        else host._semantic_event_sources(zones={"battlefield"})
    )
    registry = default_life_replacement_registry()
    effects: list[ReplacementEffect] = []
    component_map = None
    for source in candidates:
        active_zone = (
            source_zones.get(source.object_id, source.zone)
            if source_zones is not None
            else source.zone
        )
        if (
            active_zone != "battlefield"
            or source.phased_out
            or source.controller not in host.active_seats
        ):
            continue
        programs = host.semantics.runtime_handler_programs_for_oracle(
            copiable_oracle_id(source),
            active_zone="battlefield",
            event="life.change",
        )
        for program in programs:
            selected = tuple((index, descriptor) for index, descriptor in enumerate(program.handlers)
                             if scoped_handler is None or descriptor.get("handler_id") == scoped_handler)
            if not selected or not host.semantic_program_is_current_trusted(program):
                continue
            if any(descriptor.get("handler_id") == ALL_LIFE_GAIN_ZERO_HANDLER_ID for _index, descriptor in selected):
                if CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage:
                    raise SemanticNodeError("All-player life-gain replacement requires its current source ability")
                if not program_has_current_ability_fragments(program, host._effective_card_data(source)):
                    continue
            current_scope = {
                OPPONENT_LIFE_GAIN_TO_LOSS_HANDLER_ID,
                OPPONENT_LIFE_LOSS_MULTIPLIER_HANDLER_ID,
                RADIATION_LIFE_LOSS_TO_GAIN_HANDLER_ID,
            }
            if any(descriptor.get("handler_id") in current_scope for _index, descriptor in selected):
                if CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage:
                    if any(descriptor.get("handler_id") == OPPONENT_LIFE_GAIN_TO_LOSS_HANDLER_ID for _index, descriptor in selected):
                        raise SemanticNodeError("Opposing life-gain conversion lacks current source-ability scope")
                    if any(descriptor.get("handler_id") == RADIATION_LIFE_LOSS_TO_GAIN_HANDLER_ID for _index, descriptor in selected):
                        raise SemanticNodeError("Radiation life-loss replacement lacks current source-ability scope")
                    raise SemanticNodeError("Opposing life-loss replacement lacks current source-ability scope")
                if not program_has_current_ability_fragments(program, host._effective_card_data(source)):
                    continue
            for descriptor_index, descriptor in selected:
                handler = descriptor.get("handler_id")
                if handler == OPPONENT_LIFE_LOSS_MULTIPLIER_HANDLER_ID and not native.active_life_loss_multiplier_controller(
                    source.controller, getattr(host.state, "active_player", None),
                ):
                    continue
                if handler == LOW_LIFE_GAIN_MULTIPLIER_HANDLER_ID:
                    if host.state.players[source.controller].life > _LOW_LIFE_GAIN_CEILING:
                        continue
                    if component_map is None:
                        component_map = host._effective_static_component_key_map()
                    if program.key not in component_map.get(source.object_id, ()):
                        continue
                effects.append(
                    registry.replacement_effect(
                        descriptor,
                        LifeReplacementSourceContext(
                            source_ref=source.ref,
                            source_controller=source.controller,
                            component_id=f"{program.key}:{descriptor_index}",
                        ),
                    )
                )
    return tuple(effects)


def loss_multiplier_payment(host, player, amount):
    semantics = getattr(host, "semantics", None)
    if amount == 0 or semantics is None or not hasattr(semantics, "programs_for_event"):
        return amount, ()
    registered = semantics.programs_for_event("life.change")
    if not any(OPPONENT_LIFE_LOSS_MULTIPLIER_CAPABILITY in program.capability_dependencies for program in registered):
        return amount, ()
    effects = collect_life_change_replacement_effects(host, scoped_handler=OPPONENT_LIFE_LOSS_MULTIPLIER_HANDLER_ID)
    loss, receipt = native.compose_own_turn_payment_loss(effects, player, amount, OPPONENT_LIFE_LOSS_MULTIPLIER_HANDLER_ID)
    return loss, tuple(receipt)


__all__ = [
    "collect_life_change_replacement_effects",
    "default_life_replacement_registry",
    "LifeGainMultiplierHandler",
    "LifeGainMultiplierNode",
    "LifeReplacementHost",
    "LifeReplacementRegistry",
    "LifeReplacementSourceContext",
]
