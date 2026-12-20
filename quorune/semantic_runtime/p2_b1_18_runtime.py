"""Stage B real runtime handlers, binders, and intents for P2 Batch 1 ``p2-sb-09`` (``p2-b1-18``).

Covers ``casting.disguise`` turned-face-up triggers:
1. Boltbender (``055e1799-8188-48f4-854e-d3e28363084f``, MKC)
   - Binder ``bind_boltbender_retarget`` (choice handler lives in
     ``quorune.semantic_choices.p2_b1_18_choices`` to avoid circular imports).
2. Experiment Twelve (``67a10da3-76f2-4f4a-90d1-e77abb5842fe``, MKC)
   - ``ExperimentTwelvePowerCountersHandler`` / ``ExperimentTwelvePowerCountersIntent``
     / ``execute_experiment_twelve_power_counters_intent``
3. Printlifter Ooze (``3cbed112-9f2b-46b4-a9c3-bfd8a6856f79``, MKC)
   - ``PrintlifterOozeTokenHandler`` / ``PrintlifterOozeTokenIntent``
     / ``execute_printlifter_ooze_token_intent``
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap, thaw_value
from .context import ReadOnlyHandlerContext, SemanticNodeError
from .intents import IntentPlan

# ---------------------------------------------------------------------------
# Card & capability metadata
# ---------------------------------------------------------------------------

BOLTBENDER_NAME = "Boltbender"
BOLTBENDER_ORACLE_ID = "055e1799-8188-48f4-854e-d3e28363084f"
BOLTBENDER_TEMPLATE_ID = "p2-b1-18-boltbender-retarget-any-number-v1"
BOLTBENDER_CAPABILITY = "trigger.turn_face_up.retarget_any_number_other_stack_items"
BOLTBENDER_OP = "p2_b1_18_boltbender_retarget_any_number"
BOLTBENDER_HANDLER_ID = "choice.p2-b1-18.boltbender-retarget-any-number.v1"
BOLTBENDER_RUNTIME_DEPS: tuple[str, ...] = (
    "target.revalidate_resolution",
    "trigger.event.normalized_target_announcement",
    "trigger.placement.apnap",
)

EXPERIMENT_TWELVE_NAME = "Experiment Twelve"
EXPERIMENT_TWELVE_ORACLE_ID = "67a10da3-76f2-4f4a-90d1-e77abb5842fe"
EXPERIMENT_TWELVE_TEMPLATE_ID = "p2-b1-18-experiment-twelve-power-counters-v1"
EXPERIMENT_TWELVE_CAPABILITY = "trigger.turn_face_up.controlled_creature_power_counters"
EXPERIMENT_TWELVE_OP = "p2_b1_18_experiment_twelve_power_counters"
EXPERIMENT_TWELVE_HANDLER_ID = "trigger.p2-b1-18.experiment-twelve-power-counters.v1"
EXPERIMENT_TWELVE_RUNTIME_DEPS: tuple[str, ...] = (
    "counter.producer.fixed_effect",
    "trigger.placement.apnap",
)

PRINTLIFTER_OOZE_NAME = "Printlifter Ooze"
PRINTLIFTER_OOZE_ORACLE_ID = "3cbed112-9f2b-46b4-a9c3-bfd8a6856f79"
PRINTLIFTER_OOZE_TEMPLATE_ID = "p2-b1-18-printlifter-ooze-token-v1"
PRINTLIFTER_OOZE_CAPABILITY = "trigger.turn_face_up.controlled_creature_ooze_token_other_creatures"
PRINTLIFTER_OOZE_OP = "p2_b1_18_printlifter_ooze_token"
PRINTLIFTER_OOZE_HANDLER_ID = "trigger.p2-b1-18.printlifter-ooze-token.v1"
PRINTLIFTER_OOZE_RUNTIME_DEPS: tuple[str, ...] = (
    "token.creation.fixed_definition",
    "counter.producer.fixed_effect",
    "trigger.placement.apnap",
)

P2_B1_18_CAPABILITIES: tuple[str, ...] = (
    BOLTBENDER_CAPABILITY,
    EXPERIMENT_TWELVE_CAPABILITY,
    PRINTLIFTER_OOZE_CAPABILITY,
)

P2_B1_18_ORACLE_IDS: dict[str, str] = {
    BOLTBENDER_NAME: BOLTBENDER_ORACLE_ID,
    EXPERIMENT_TWELVE_NAME: EXPERIMENT_TWELVE_ORACLE_ID,
    PRINTLIFTER_OOZE_NAME: PRINTLIFTER_OOZE_ORACLE_ID,
}

_OOZE_TOKEN_CHARACTERISTICS = FrozenMap({
    "type_line": "Token Creature — Ooze",
    "colors": ("G",),
    "power": "0",
    "toughness": "0",
    "keywords": ("Trample",),
})


# ---------------------------------------------------------------------------
# Occurrence binders (invoked from stack_effect_binding.py)
# ---------------------------------------------------------------------------


def bind_boltbender_retarget(host: Any, item: Any, raw_effect: Mapping[str, Any]) -> dict[str, Any]:
    """Bind Boltbender's resolving turned-face-up trigger to its controller."""
    del host, raw_effect
    if item.kind != "triggered_ability" or item.context.get("currently_resolving") is not True:
        raise ValueError("Boltbender trigger requires a resolving triggered ability")
    if item.context.get("event") != "permanent.turned_face_up":
        raise ValueError("Boltbender trigger requires a permanent.turned_face_up occurrence")
    return {
        "op": BOLTBENDER_OP,
        "p2_b1_18_version": 1,
        "player": item.controller,
    }


def bind_experiment_twelve_power_counters(host: Any, item: Any, raw_effect: Mapping[str, Any]) -> dict[str, Any]:
    """Bind Experiment Twelve's resolving trigger to the turned-face-up permanent incarnation."""
    del host
    if item.kind != "triggered_ability" or item.context.get("currently_resolving") is not True:
        raise ValueError("Experiment Twelve trigger requires a resolving triggered ability")
    if item.context.get("event") != "permanent.turned_face_up":
        raise ValueError("Experiment Twelve trigger requires a permanent.turned_face_up occurrence")
    card_ref = item.context.get("card") or item.context.get("object_ref")
    object_id = item.context.get("object_id")
    logical_id = item.context.get("logical_object_id")
    if any(type(v) is not str or not v for v in (card_ref, object_id, logical_id)):
        raise ValueError("Experiment Twelve trigger lost its turned-face-up permanent incarnation")
    bound = dict(raw_effect)
    bound["_target_card_ref"] = card_ref
    bound["_target_object_id"] = object_id
    bound["_target_logical_object_id"] = logical_id
    bound["_controller"] = item.controller
    return bound


def bind_printlifter_ooze_token(host: Any, item: Any, raw_effect: Mapping[str, Any]) -> dict[str, Any]:
    """Bind Printlifter Ooze's resolving turned-face-up trigger to its controller."""
    del host
    if item.kind != "triggered_ability" or item.context.get("currently_resolving") is not True:
        raise ValueError("Printlifter Ooze trigger requires a resolving triggered ability")
    if item.context.get("event") != "permanent.turned_face_up":
        raise ValueError("Printlifter Ooze trigger requires a permanent.turned_face_up occurrence")
    bound = dict(raw_effect)
    bound["_controller"] = item.controller
    return bound


# ---------------------------------------------------------------------------
# Experiment Twelve runtime handler & intent
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class ExperimentTwelvePowerCountersIntent:
    actor: str
    stack_ref: str
    source_ref: str
    target_card_ref: str
    target_object_id: str
    target_logical_object_id: str
    counter: str
    reason: str

    def __post_init__(self) -> None:
        for label, value in (
            ("actor", self.actor),
            ("stack_ref", self.stack_ref),
            ("source_ref", self.source_ref),
            ("target_card_ref", self.target_card_ref),
            ("target_object_id", self.target_object_id),
            ("target_logical_object_id", self.target_logical_object_id),
            ("counter", self.counter),
            ("reason", self.reason),
        ):
            if type(value) is not str or not value:
                raise SemanticNodeError(f"Experiment Twelve intent requires nonempty {label}")


@dataclass(frozen=True, slots=True)
class ExperimentTwelvePowerCountersHandler:
    operation: str = EXPERIMENT_TWELVE_OP
    handler_id: str = EXPERIMENT_TWELVE_HANDLER_ID
    schema_version: int = 1
    family: str = "counter.placement"
    rule_references: tuple[str, ...] = ("122.1a", "603.2", "608.2h", "702.168", "708.8")
    capability_dependencies: tuple[str, ...] = EXPERIMENT_TWELVE_RUNTIME_DEPS

    def lower(
        self,
        effect: Mapping[str, Any],
        context: ReadOnlyHandlerContext,
    ) -> IntentPlan:
        if context.source is None or not context.source.stack_ref:
            raise SemanticNodeError("Experiment Twelve requires a resolving stack trigger")
        actor = context.query.require_active_seat(context.actor)
        counter = str(effect.get("counter") or "+1/+1")
        if counter != "+1/+1":
            raise SemanticNodeError("Experiment Twelve places +1/+1 counters")
        card_ref = effect.get("_target_card_ref")
        object_id = effect.get("_target_object_id")
        logical_id = effect.get("_target_logical_object_id")
        if any(type(v) is not str or not v for v in (card_ref, object_id, logical_id)):
            raise SemanticNodeError("Experiment Twelve requires a bound turned-face-up permanent")
        source_ref = context.source.card_ref or context.source.stack_ref
        intent = ExperimentTwelvePowerCountersIntent(
            actor=actor,
            stack_ref=context.source.stack_ref,
            source_ref=source_ref,
            target_card_ref=card_ref,
            target_object_id=object_id,
            target_logical_object_id=logical_id,
            counter=counter,
            reason=context.default_reason,
        )
        return IntentPlan(self.operation, self.handler_id, (intent,))


def execute_experiment_twelve_power_counters_intent(
    sink: Any,
    intent: ExperimentTwelvePowerCountersIntent,
) -> tuple[str, int] | None:
    """Put +1/+1 counters equal to the turned-face-up creature's live power at resolution."""
    from ..counter_placement import (
        CounterPlacementRequest,
        commit_prepared_counter_placements,
        prepare_counter_placements,
    )

    item = sink.state.stack[-1] if sink.state.stack else None
    if (
        item is None
        or item.ref != intent.stack_ref
        or item.controller != intent.actor
        or item.context.get("currently_resolving") is not True
    ):
        raise SemanticNodeError("Experiment Twelve requires its current resolving stack trigger")

    card = sink.state.cards.get(intent.target_object_id)
    if (
        card is None
        or card.zone != "battlefield"
        or card.phased_out
        or card.ref != intent.target_card_ref
        or card.logical_object_id != intent.target_logical_object_id
    ):
        return None

    power = sink._numeric_stat(card.object_id, "power")
    if type(power) is not int or power <= 0:
        return None

    event_id = f"counter.place:{intent.stack_ref}:{card.ref}:experiment_twelve"
    prepared = prepare_counter_placements(
        sink,
        (
            CounterPlacementRequest(
                subject_kind="permanent",
                subject_id=card.object_id,
                counter_name=intent.counter,
                amount=power,
                placing_player=intent.actor,
                source_ref=intent.source_ref,
            ),
        ),
        event_ids=(event_id,),
    )
    commit_prepared_counter_placements(sink, prepared, reason=intent.reason)
    return card.ref, power


# ---------------------------------------------------------------------------
# Printlifter Ooze runtime handler & intent
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class PrintlifterOozeTokenIntent:
    actor: str
    stack_ref: str
    quantity: int
    name: str
    counter: str
    characteristics: FrozenMap
    reason: str

    def __post_init__(self) -> None:
        for label, value in (
            ("actor", self.actor),
            ("stack_ref", self.stack_ref),
            ("name", self.name),
            ("counter", self.counter),
            ("reason", self.reason),
        ):
            if type(value) is not str or not value:
                raise SemanticNodeError(f"Printlifter Ooze intent requires nonempty {label}")
        if type(self.quantity) is not int or self.quantity < 1:
            raise SemanticNodeError("Printlifter Ooze token quantity must be a positive integer")
        if self.counter != "+1/+1":
            raise SemanticNodeError("Printlifter Ooze places +1/+1 entry counters")


@dataclass(frozen=True, slots=True)
class PrintlifterOozeTokenHandler:
    operation: str = PRINTLIFTER_OOZE_OP
    handler_id: str = PRINTLIFTER_OOZE_HANDLER_ID
    schema_version: int = 1
    family: str = "token.creation"
    rule_references: tuple[str, ...] = ("111.1", "122.6a", "603.2", "702.168", "708.8")
    capability_dependencies: tuple[str, ...] = PRINTLIFTER_OOZE_RUNTIME_DEPS

    def lower(
        self,
        effect: Mapping[str, Any],
        context: ReadOnlyHandlerContext,
    ) -> IntentPlan:
        if context.source is None or not context.source.stack_ref:
            raise SemanticNodeError("Printlifter Ooze requires a resolving stack trigger")
        actor = context.query.require_active_seat(context.actor)
        quantity = effect.get("quantity", 1)
        if type(quantity) is not int or quantity < 1:
            raise SemanticNodeError("Printlifter Ooze token quantity must be a positive integer")
        name = str(effect.get("name") or "Ooze Token")
        counter = str(effect.get("counter") or "+1/+1")
        chars = effect.get("characteristics")
        frozen_chars = FrozenMap(thaw_value(chars)) if isinstance(chars, Mapping) else _OOZE_TOKEN_CHARACTERISTICS
        intent = PrintlifterOozeTokenIntent(
            actor=actor,
            stack_ref=context.source.stack_ref,
            quantity=quantity,
            name=name,
            counter=counter,
            characteristics=frozen_chars,
            reason=context.default_reason,
        )
        return IntentPlan(self.operation, self.handler_id, (intent,))


def execute_printlifter_ooze_token_intent(
    sink: Any,
    intent: PrintlifterOozeTokenIntent,
) -> tuple[str, ...]:
    """Create a 0/0 green Ooze with trample entering with X +1/+1 counters (other creatures you control)."""
    from ..entry_counter_model import EffectEntryCounter
    from ..token_creation import create_tokens

    item = sink.state.stack[-1] if sink.state.stack else None
    if (
        item is None
        or item.ref != intent.stack_ref
        or item.controller != intent.actor
        or item.context.get("currently_resolving") is not True
    ):
        raise SemanticNodeError("Printlifter Ooze requires its current resolving stack trigger")

    other_creatures = 0
    for card in sink.state.cards.values():
        if card.zone != "battlefield" or card.phased_out or card.controller != intent.actor:
            continue
        if "creature" in sink._effective_type_parts(card)[0]:
            other_creatures += 1

    entry_counters = (
        (EffectEntryCounter(intent.counter, other_creatures, intent.actor, intent.stack_ref, "122.6a"),)
        if other_creatures > 0
        else ()
    )
    created_refs = create_tokens(
        sink,
        intent.actor,
        name=intent.name,
        quantity=intent.quantity,
        tapped=False,
        characteristics=thaw_value(intent.characteristics),
        effect_entry_counters=entry_counters,
        reason=intent.reason,
    )
    return tuple(created_refs)


# ---------------------------------------------------------------------------
# Intent dispatch registry hook
# ---------------------------------------------------------------------------

P2_B1_18_INTENT_TYPES = (
    ExperimentTwelvePowerCountersIntent,
    PrintlifterOozeTokenIntent,
)

P2_B1_18_HANDLERS = (
    ExperimentTwelvePowerCountersHandler(),
    PrintlifterOozeTokenHandler(),
)


def execute_p2_b1_18_intent(sink: Any, intent: Any) -> tuple[str, Any]:
    if isinstance(intent, ExperimentTwelvePowerCountersIntent):
        return intent.actor, execute_experiment_twelve_power_counters_intent(sink, intent)
    if isinstance(intent, PrintlifterOozeTokenIntent):
        return intent.actor, execute_printlifter_ooze_token_intent(sink, intent)
    raise TypeError(f"Unsupported p2_b1_18 intent {type(intent).__name__}")


__all__ = [
    "BOLTBENDER_CAPABILITY",
    "BOLTBENDER_HANDLER_ID",
    "BOLTBENDER_NAME",
    "BOLTBENDER_OP",
    "BOLTBENDER_ORACLE_ID",
    "BOLTBENDER_RUNTIME_DEPS",
    "BOLTBENDER_TEMPLATE_ID",
    "EXPERIMENT_TWELVE_CAPABILITY",
    "EXPERIMENT_TWELVE_HANDLER_ID",
    "EXPERIMENT_TWELVE_NAME",
    "EXPERIMENT_TWELVE_OP",
    "EXPERIMENT_TWELVE_ORACLE_ID",
    "EXPERIMENT_TWELVE_RUNTIME_DEPS",
    "EXPERIMENT_TWELVE_TEMPLATE_ID",
    "ExperimentTwelvePowerCountersHandler",
    "ExperimentTwelvePowerCountersIntent",
    "P2_B1_18_CAPABILITIES",
    "P2_B1_18_HANDLERS",
    "P2_B1_18_INTENT_TYPES",
    "P2_B1_18_ORACLE_IDS",
    "PRINTLIFTER_OOZE_CAPABILITY",
    "PRINTLIFTER_OOZE_HANDLER_ID",
    "PRINTLIFTER_OOZE_NAME",
    "PRINTLIFTER_OOZE_OP",
    "PRINTLIFTER_OOZE_ORACLE_ID",
    "PRINTLIFTER_OOZE_RUNTIME_DEPS",
    "PRINTLIFTER_OOZE_TEMPLATE_ID",
    "PrintlifterOozeTokenHandler",
    "PrintlifterOozeTokenIntent",
    "bind_boltbender_retarget",
    "bind_experiment_twelve_power_counters",
    "bind_printlifter_ooze_token",
    "execute_experiment_twelve_power_counters_intent",
    "execute_p2_b1_18_intent",
    "execute_printlifter_ooze_token_intent",
]
