"""Stage B semantic choice handler for Synth Eradicator (``p2-b1-15`` / ``p2-sb-10``).

Node 2: ``Whenever this creature attacks, exile the top card of your library.
You may get {E}{E} (two energy counters). If you don't, you may play that card this turn.``
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.intents import ZoneMoveIntent
from ..semantic_runtime.p2_b1_15_runtime import (
    SYNTH_ATTACK_DEPS,
    SYNTH_ATTACK_HANDLER_ID,
    SYNTH_ATTACK_OP,
    SynthAttackExileChoiceIntent,
)
from .model import (
    ScalarChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


@dataclass(frozen=True, slots=True)
class SynthAttackExileChoiceHandler:
    operation: str = SYNTH_ATTACK_OP
    handler_id: str = SYNTH_ATTACK_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("107.14", "508.1", "603.2", "608.2c")
    capability_dependencies: tuple[str, ...] = SYNTH_ATTACK_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b1_15_version",
        "energy",
        "_exiled_card_ref",
        "_exiled_logical_object_id",
        "_player",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "prompt",
        "exiled_card_ref",
        "legal_actions.choice_schema",
    )
    mutation_path: tuple[str, ...] = (
        "ZoneMoveIntent(library->exile)",
        "SynthAttackExileChoiceIntent(get_energy|play_card)",
    )
    replay_fixture: str = "synth-eradicator"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_10",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        actor = context.actor
        if type(actor) is not str or actor not in context.query.active_seats:
            raise SemanticChoiceError("Synth Eradicator trigger requires an active controller")
        energy = effect.get("energy", 2)
        if type(energy) is not int or energy < 1:
            raise SemanticChoiceError("Synth Eradicator energy amount must be positive")

        lib_refs = context.query.library_refs(actor, top_first=True)
        pre_intents: list[ZoneMoveIntent] = []
        exiled_ref: str | None = None
        exiled_logical: str | None = None
        if lib_refs:
            top_ref = lib_refs[0]
            top = context.query.object(top_ref, zones=("library",))
            if top is not None:
                exiled_ref = top.ref
                exiled_logical = top.logical_object_id
                pre_intents.append(
                    ZoneMoveIntent(
                        actor=actor,
                        object_ref=top.ref,
                        expected_zones=("library",),
                        destination="exile",
                        reason="Synth Eradicator",
                        optional_if_missing=True,
                    )
                )

        continuation_effect = FrozenMap(
            {
                **dict(effect),
                "p2_b1_15_version": 1,
                "energy": energy,
                "_exiled_card_ref": exiled_ref,
                "_exiled_logical_object_id": exiled_logical,
                "_player": actor,
            }
        )
        prompt = (
            f"Get {{E}}{{E}} ({energy} energy counters)? "
            "If you don't, you may play the exiled card this turn following normal costs and timing rules."
            if exiled_ref is not None
            else f"Your library was empty. Get {{E}}{{E}} ({energy} energy counters)?"
        )
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=prompt,
                choice=ScalarChoice(
                    "get_energy",
                    legal_values=(True, False),
                ),
                public_context=FrozenMap(
                    {
                        "energy": energy,
                        "exiled_card_ref": exiled_ref,
                    }
                ),
            ),
            continuation_effect=continuation_effect,
            preparation_intents=tuple(pre_intents),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        effect = continuation.effect
        actor = effect.get("_player")
        energy = effect.get("energy", 2)
        if type(actor) is not str or actor not in query.active_seats or type(energy) is not int or energy < 1:
            raise SemanticChoiceError("Synth Eradicator continuation is invalid")

        raw_choice = response.get("get_energy")
        if type(raw_choice) is not bool:
            raise SemanticChoiceError("Synth Eradicator choice must provide boolean 'get_energy'")

        exiled_ref = effect.get("_exiled_card_ref")
        exiled_logical = effect.get("_exiled_logical_object_id")
        if exiled_ref is not None and type(exiled_ref) is not str:
            raise SemanticChoiceError("Malformed exiled_card_ref in Synth Eradicator continuation")
        if exiled_logical is not None and type(exiled_logical) is not str:
            raise SemanticChoiceError("Malformed exiled_logical_object_id in Synth Eradicator continuation")

        intent = SynthAttackExileChoiceIntent(
            actor=actor,
            stack_ref=continuation.stack_ref,
            choice="get_energy" if raw_choice else "play_card",
            exiled_card_ref=exiled_ref,
            exiled_logical_object_id=exiled_logical,
            energy_amount=energy,
            reason=str(
                continuation.semantic_frame.label
                if hasattr(continuation.semantic_frame, "label")
                else "Synth Eradicator"
            ),
        )
        return SemanticChoiceCompletion(intents=(intent,))


__all__ = ["SynthAttackExileChoiceHandler"]
