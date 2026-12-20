"""Stage B semantic choice handlers for P2 Batch 5 ``p2-sb-239``
(``p2-b5-59``).

1. ``JoragaInvocationChoiceHandler`` — No player choice required; auto-continues
   with ``JoragaInvocationIntent`` to grant +3/+3 and must-be-blocked until end
   of turn to each creature the controller controls on resolution.
2. ``FieryAnnihilationChoiceHandler`` — Selects target creature on the
   battlefield; if that creature has any Equipment attached, prepends optional
   Equipment selection, otherwise emits ``FieryAnnihilationIntent`` directly.
3. ``FieryAnnihilationEquipmentChoiceHandler`` — Optional target: exile up to
   one target Equipment attached to the chosen creature.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.static_control_joraga_fiery_runtime import (
    FIERY_ANNIHILATION_CAPABILITY,
    FIERY_ANNIHILATION_EQUIPMENT_HANDLER_ID,
    FIERY_ANNIHILATION_EQUIPMENT_OP,
    FIERY_ANNIHILATION_HANDLER_ID,
    FIERY_ANNIHILATION_NAME,
    FIERY_ANNIHILATION_OP,
    FIERY_OPTION_DECLINE,
    JORAGA_INVOCATION_CAPABILITY,
    JORAGA_INVOCATION_HANDLER_ID,
    JORAGA_INVOCATION_NAME,
    JORAGA_INVOCATION_OP,
    FieryAnnihilationIntent,
    JoragaInvocationIntent,
    _current_turn_sequence,
    legal_attached_equipment,
    legal_battlefield_creatures,
)
from .model import (
    AutoContinue,
    ObjectChoice,
    ScalarChoice,
    SemanticChoiceCompletion,
    SemanticChoiceContinuation,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


def _extract_single_ref(response: Any, *field_names: str) -> str:
    if response is None:
        return ""
    if isinstance(response, str):
        return response
    if isinstance(response, (list, tuple)):
        if len(response) == 0:
            return ""
        if len(response) == 1 and isinstance(response[0], str):
            return response[0]
        raise SemanticChoiceError("Expected at most one reference")
    if isinstance(response, Mapping):
        for key in (
            *field_names,
            "target_ref",
            "object_ref",
            "creature_ref",
            "equipment_ref",
            "selected_ref",
            "selected_refs",
            "target_refs",
            "refs",
            "value",
            "choice",
            "target",
        ):
            if key in response:
                return _extract_single_ref(response[key], *field_names)
    raise SemanticChoiceError(f"Unsupported single-ref response: {type(response).__name__}")


def _actor_from_effect(effect: Mapping[str, Any], context: Any = None) -> str:
    return str(
        effect.get("controller")
        or effect.get("_actor")
        or effect.get("player")
        or getattr(context, "controller", "")
        or getattr(context, "actor", "")
        or ""
    )


def _source_ref_from_effect(effect: Mapping[str, Any], context: Any = None) -> str:
    return str(
        effect.get("source_ref")
        or effect.get("_source_ref")
        or getattr(context, "source_ref", "")
        or getattr(context, "ref", "")
        or ""
    )


# ---------------------------------------------------------------------------
# 1. Joraga Invocation
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class JoragaInvocationChoiceHandler:
    operation: str = JORAGA_INVOCATION_OP
    handler_id: str = JORAGA_INVOCATION_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 509.1c", "CR 611.2c", "CR 613.4c")
    capability_dependencies: tuple[str, ...] = (JORAGA_INVOCATION_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_59_version",
        "controller",
        "source_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "controller",
        "source_ref",
    )
    mutation_path: tuple[str, ...] = (
        "players.stats",
        "annotations",
    )
    replay_fixture: str = "joraga_invocation_pump_must_block"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_239",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        controller = _actor_from_effect(effect, context)
        source_ref = _source_ref_from_effect(effect, context)
        turn_seq = _current_turn_sequence(context)
        intent = JoragaInvocationIntent(
            controller=controller,
            source_ref=source_ref,
            turn_sequence=turn_seq,
        )
        return SemanticChoicePreparation(
            request=None,
            auto_continue=AutoContinue(
                reason=f"{JORAGA_INVOCATION_NAME} resolves with no player choice required"
            ),
            preparation_intents=(intent,),
            continuation_effect=FrozenMap(dict(effect)),
        )

    def complete(
        self,
        continuation: SemanticChoiceContinuation,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        effect = continuation.effect
        controller = _actor_from_effect(effect, continuation.semantic_frame)
        source_ref = _source_ref_from_effect(effect, query)
        if not controller:
            raise SemanticChoiceError(f"{JORAGA_INVOCATION_NAME} requires a controller")
        turn_seq = _current_turn_sequence(query)
        intent = JoragaInvocationIntent(
            controller=controller,
            source_ref=source_ref,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(intents=(intent,))


# ---------------------------------------------------------------------------
# 2. Fiery Annihilation (target creature)
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class FieryAnnihilationChoiceHandler:
    operation: str = FIERY_ANNIHILATION_OP
    handler_id: str = FIERY_ANNIHILATION_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 120.3e", "CR 400.7", "CR 608.2b", "CR 614.1a")
    capability_dependencies: tuple[str, ...] = (FIERY_ANNIHILATION_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_59_version",
        "controller",
        "source_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "capability",
        "controller",
        "source_ref",
    )
    mutation_path: tuple[str, ...] = (
        "cards.marked_damage",
        "players.zones.exile",
        "players.stats",
        "annotations",
    )
    replay_fixture: str = "fiery_annihilation_damage_exile_equipment"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_239",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        controller = _actor_from_effect(effect, context)
        source_ref = _source_ref_from_effect(effect, context)
        candidates = legal_battlefield_creatures(context)
        if not candidates:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_legal_creature_targets"),
                continuation_effect=FrozenMap(dict(effect)),
            )
        request = SemanticChoiceRequest(
            prompt=f"{FIERY_ANNIHILATION_NAME}: Choose target creature.",
            choice=ObjectChoice(
                field_name="creature_ref",
                legal_refs=candidates,
                zones=("battlefield",),
                minimum=1,
                maximum=1,
            ),
            public_context=FrozenMap(
                {
                    "card_name": FIERY_ANNIHILATION_NAME,
                    "capability": FIERY_ANNIHILATION_CAPABILITY,
                    "controller": controller,
                    "source_ref": source_ref,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(dict(effect)),
        )

    def complete(
        self,
        continuation: SemanticChoiceContinuation,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        effect = continuation.effect
        controller = _actor_from_effect(effect, continuation.semantic_frame)
        source_ref = _source_ref_from_effect(effect, query)
        creature_ref = _extract_single_ref(response, "creature_ref")
        legal = set(legal_battlefield_creatures(query))
        if creature_ref not in legal:
            raise SemanticChoiceError(
                f"Illegal creature target for {FIERY_ANNIHILATION_NAME}: {creature_ref}"
            )
        attached = legal_attached_equipment(query, creature_ref)
        if attached:
            followup = FrozenMap(
                {
                    "op": FIERY_ANNIHILATION_EQUIPMENT_OP,
                    "p2_b5_59_version": 1,
                    "controller": controller,
                    "source_ref": source_ref,
                    "creature_ref": creature_ref,
                }
            )
            return SemanticChoiceCompletion(prepend_effects=(followup,))
        turn_seq = _current_turn_sequence(query)
        intent = FieryAnnihilationIntent(
            controller=controller,
            source_ref=source_ref,
            creature_ref=creature_ref,
            equipment_ref="",
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(intents=(intent,))


# ---------------------------------------------------------------------------
# 3. Fiery Annihilation (optional attached Equipment)
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class FieryAnnihilationEquipmentChoiceHandler:
    operation: str = FIERY_ANNIHILATION_EQUIPMENT_OP
    handler_id: str = FIERY_ANNIHILATION_EQUIPMENT_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 400.7", "CR 608.2b", "CR 701.10")
    capability_dependencies: tuple[str, ...] = (FIERY_ANNIHILATION_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_59_version",
        "controller",
        "source_ref",
        "creature_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "capability",
        "controller",
        "source_ref",
        "creature_ref",
    )
    mutation_path: tuple[str, ...] = (
        "cards.marked_damage",
        "players.zones.exile",
        "players.stats",
        "annotations",
    )
    replay_fixture: str = "fiery_annihilation_exile_attached_equipment"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_239",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        controller = _actor_from_effect(effect, context)
        source_ref = _source_ref_from_effect(effect, context)
        creature_ref = str(effect.get("creature_ref") or "")
        turn_seq = _current_turn_sequence(context)
        attached = legal_attached_equipment(context, creature_ref)
        if not attached:
            intent = FieryAnnihilationIntent(
                controller=controller,
                source_ref=source_ref,
                creature_ref=creature_ref,
                equipment_ref="",
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_attached_equipment"),
                preparation_intents=(intent,),
                continuation_effect=FrozenMap(dict(effect)),
            )
        request = SemanticChoiceRequest(
            prompt=f"{FIERY_ANNIHILATION_NAME}: Exile up to one target Equipment attached to that creature.",
            choice=ScalarChoice(
                field_name="equipment_ref",
                legal_values=(FIERY_OPTION_DECLINE, *attached),
            ),
            public_context=FrozenMap(
                {
                    "card_name": FIERY_ANNIHILATION_NAME,
                    "capability": FIERY_ANNIHILATION_CAPABILITY,
                    "controller": controller,
                    "source_ref": source_ref,
                    "creature_ref": creature_ref,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(dict(effect)),
        )

    def complete(
        self,
        continuation: SemanticChoiceContinuation,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        effect = continuation.effect
        controller = _actor_from_effect(effect, continuation.semantic_frame)
        source_ref = _source_ref_from_effect(effect, query)
        creature_ref = str(effect.get("creature_ref") or "")
        raw_choice = _extract_single_ref(response, "equipment_ref")
        turn_seq = _current_turn_sequence(query)
        if raw_choice == FIERY_OPTION_DECLINE or raw_choice == "":
            return SemanticChoiceCompletion(
                intents=(
                    FieryAnnihilationIntent(
                        controller=controller,
                        source_ref=source_ref,
                        creature_ref=creature_ref,
                        equipment_ref="",
                        turn_sequence=turn_seq,
                    ),
                )
            )
        legal = set(legal_attached_equipment(query, creature_ref))
        if raw_choice not in legal:
            raise SemanticChoiceError(
                f"Illegal Equipment target for {FIERY_ANNIHILATION_NAME}: {raw_choice}"
            )
        return SemanticChoiceCompletion(
            intents=(
                FieryAnnihilationIntent(
                    controller=controller,
                    source_ref=source_ref,
                    creature_ref=creature_ref,
                    equipment_ref=raw_choice,
                    turn_sequence=turn_seq,
                ),
            )
        )


P2_B5_59_CHOICE_HANDLERS: tuple[Any, ...] = (
    JoragaInvocationChoiceHandler(),
    FieryAnnihilationChoiceHandler(),
    FieryAnnihilationEquipmentChoiceHandler(),
)
