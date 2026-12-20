"""Stage B semantic choice handlers for P2 Batch 4 ``p2-sb-154``
(``p2-b4-34``).

1. ``RoadOfReturnChoiceHandler`` — Modal sorcery with Entwine {2}. Allows
   returning a target permanent card from the controller's graveyard to hand,
   putting the controller's commander from the command zone into hand, or both
   when entwined.
2. ``RunicRepetitionChoiceHandler`` — Prompts controller via ``ObjectChoice``
   to select a face-up exiled card with flashback they own to return to hand.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b4_34_runtime import (
    ROAD_OF_RETURN_CAPABILITY,
    ROAD_OF_RETURN_HANDLER_ID,
    ROAD_OF_RETURN_LEGAL_MODES,
    ROAD_OF_RETURN_MODE_BOTH,
    ROAD_OF_RETURN_MODE_COMMANDER,
    ROAD_OF_RETURN_MODE_GRAVEYARD,
    ROAD_OF_RETURN_NAME,
    ROAD_OF_RETURN_OP,
    RUNIC_REPETITION_CAPABILITY,
    RUNIC_REPETITION_HANDLER_ID,
    RUNIC_REPETITION_NAME,
    RUNIC_REPETITION_OP,
    RoadOfReturnIntent,
    RunicRepetitionIntent,
    legal_command_zone_commanders,
    legal_exiled_flashback_cards,
    legal_graveyard_permanent_cards,
)
from .model import (
    AutoContinue,
    ObjectChoice,
    ScalarChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


def _extract_selected_ref(response: Any, field_name: str) -> str:
    if isinstance(response, Mapping):
        for key in (field_name, "target_ref", "object_ref", "selected_ref"):
            if key in response and response[key]:
                return str(response[key])
        for key in ("selected_refs", "target_refs", "refs"):
            raw = response.get(key)
            if isinstance(raw, (list, tuple)) and raw:
                return str(raw[0])
        return ""
    if isinstance(response, str):
        return response
    if isinstance(response, (list, tuple)) and response:
        return str(response[0])
    if response is None:
        return ""
    raise SemanticChoiceError(f"Unsupported choice response: {type(response).__name__}")


def _extract_mode(response: Any) -> str:
    if isinstance(response, Mapping):
        for key in ("mode", "selected_mode", "value"):
            if key in response and response[key]:
                return str(response[key])
        return ""
    if isinstance(response, str):
        return response
    if response is None:
        return ""
    raise SemanticChoiceError(f"Unsupported mode response: {type(response).__name__}")


# ---------------------------------------------------------------------------
# 1. Road of Return
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class RoadOfReturnChoiceHandler:
    operation: str = ROAD_OF_RETURN_OP
    handler_id: str = ROAD_OF_RETURN_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.modal_entwine_regrowth_or_commander"
    rule_references: tuple[str, ...] = ("608.2", "700.2", "702.42", "903.3")
    capability_dependencies: tuple[str, ...] = (ROAD_OF_RETURN_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_34_version",
        "_actor",
        "_source_ref",
        "mode",
        "entwined",
        "target_ref",
        "commander_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "mode",
        "entwined",
        "candidate_refs",
    )
    mutation_path: tuple[str, ...] = ("zones.graveyard", "zones.command", "zones.hand")
    replay_fixture: str = "road_of_return_modal_entwine"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_154",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b4_34_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_34_version for Road of Return"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        entwined = bool(effect.get("entwined", False))
        raw_mode = str(effect.get("mode") or "")
        if entwined and not raw_mode:
            raw_mode = ROAD_OF_RETURN_MODE_BOTH
        if raw_mode == ROAD_OF_RETURN_MODE_BOTH:
            entwined = True
        target_ref = str(effect.get("target_ref") or "")
        commander_ref = str(effect.get("commander_ref") or "")

        # Step 1: If no mode has been chosen yet, prompt for mode selection.
        if not raw_mode:
            choice = ScalarChoice(
                field_name="mode",
                legal_values=ROAD_OF_RETURN_LEGAL_MODES,
            )
            request = SemanticChoiceRequest(
                prompt=f"Choose a mode for {ROAD_OF_RETURN_NAME} (or 'both' if entwined)",
                choice=choice,
                public_context=FrozenMap(
                    {
                        "card_name": ROAD_OF_RETURN_NAME,
                        "source_ref": source_ref,
                        "controller": actor,
                        "legal_modes": ROAD_OF_RETURN_LEGAL_MODES,
                    }
                ),
            )
            return SemanticChoicePreparation(
                request=request,
                continuation_effect=FrozenMap(
                    {
                        "op": ROAD_OF_RETURN_OP,
                        "p2_b4_34_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "entwined": entwined,
                        "target_ref": target_ref,
                        "commander_ref": commander_ref,
                    }
                ),
                auto_continue=None,
            )

        if raw_mode not in ROAD_OF_RETURN_LEGAL_MODES:
            raise SemanticChoiceError(f"Invalid mode for {ROAD_OF_RETURN_NAME}: {raw_mode}")

        needs_graveyard_target = raw_mode in (
            ROAD_OF_RETURN_MODE_GRAVEYARD,
            ROAD_OF_RETURN_MODE_BOTH,
        )

        # Step 2: Mode 2 only (commander to hand) — does not target.
        if not needs_graveyard_target:
            if not commander_ref:
                commanders = legal_command_zone_commanders(context, actor)
                commander_ref = str(commanders[0].ref) if commanders else ""
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": ROAD_OF_RETURN_OP,
                        "p2_b4_34_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "mode": ROAD_OF_RETURN_MODE_COMMANDER,
                        "entwined": False,
                        "target_ref": "",
                        "commander_ref": commander_ref,
                    }
                ),
                preparation_intents=(
                    RoadOfReturnIntent(
                        actor=actor,
                        source_ref=source_ref,
                        mode=ROAD_OF_RETURN_MODE_COMMANDER,
                        entwined=False,
                        target_ref="",
                        commander_ref=commander_ref,
                    ),
                ),
                auto_continue=AutoContinue(
                    reason=f"{ROAD_OF_RETURN_NAME}: put commander into hand from command zone",
                    prepend_effects=(),
                ),
            )

        # Step 3: Graveyard target already chosen.
        if target_ref:
            if entwined and not commander_ref:
                commanders = legal_command_zone_commanders(context, actor)
                commander_ref = str(commanders[0].ref) if commanders else ""
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": ROAD_OF_RETURN_OP,
                        "p2_b4_34_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "mode": raw_mode,
                        "entwined": entwined,
                        "target_ref": target_ref,
                        "commander_ref": commander_ref,
                    }
                ),
                preparation_intents=(
                    RoadOfReturnIntent(
                        actor=actor,
                        source_ref=source_ref,
                        mode=raw_mode,
                        entwined=entwined,
                        target_ref=target_ref,
                        commander_ref=commander_ref,
                    ),
                ),
                auto_continue=AutoContinue(
                    reason=f"{ROAD_OF_RETURN_NAME}: target pre-selected",
                    prepend_effects=(),
                ),
            )

        # Step 4: Prompt for permanent card target in controller's graveyard.
        candidates = legal_graveyard_permanent_cards(context, actor)
        candidate_refs = tuple(str(c.ref) for c in candidates)
        if not candidate_refs:
            if entwined and not commander_ref:
                commanders = legal_command_zone_commanders(context, actor)
                commander_ref = str(commanders[0].ref) if commanders else ""
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": ROAD_OF_RETURN_OP,
                        "p2_b4_34_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "mode": raw_mode,
                        "entwined": entwined,
                        "target_ref": "",
                        "commander_ref": commander_ref,
                    }
                ),
                preparation_intents=(
                    RoadOfReturnIntent(
                        actor=actor,
                        source_ref=source_ref,
                        mode=raw_mode,
                        entwined=entwined,
                        target_ref="",
                        commander_ref=commander_ref,
                    ),
                ),
                auto_continue=AutoContinue(
                    reason=f"{ROAD_OF_RETURN_NAME}: no legal permanent cards in graveyard",
                    prepend_effects=(),
                ),
            )

        choice = ObjectChoice(
            field_name="target_ref",
            legal_refs=candidate_refs,
            zones=("graveyard",),
            minimum=1,
            maximum=1,
            distinct=True,
        )
        request = SemanticChoiceRequest(
            prompt=f"Choose target permanent card from your graveyard for {ROAD_OF_RETURN_NAME}",
            choice=choice,
            public_context=FrozenMap(
                {
                    "card_name": ROAD_OF_RETURN_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "mode": raw_mode,
                    "entwined": entwined,
                    "candidate_refs": candidate_refs,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": ROAD_OF_RETURN_OP,
                    "p2_b4_34_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                    "mode": raw_mode,
                    "entwined": entwined,
                    "commander_ref": commander_ref,
                }
            ),
            auto_continue=None,
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        if effect.get("p2_b4_34_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_34_version for Road of Return"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        entwined = bool(effect.get("entwined", False))
        raw_mode = str(effect.get("mode") or "")
        commander_ref = str(effect.get("commander_ref") or "")

        # Completing mode selection step.
        if not raw_mode:
            chosen_mode = _extract_mode(response)
            if chosen_mode not in ROAD_OF_RETURN_LEGAL_MODES:
                raise SemanticChoiceError(
                    f"Invalid mode for {ROAD_OF_RETURN_NAME}: {chosen_mode}"
                )
            chosen_entwined = entwined or chosen_mode == ROAD_OF_RETURN_MODE_BOTH
            if chosen_mode == ROAD_OF_RETURN_MODE_COMMANDER:
                if not commander_ref:
                    commanders = legal_command_zone_commanders(context, actor)
                    commander_ref = str(commanders[0].ref) if commanders else ""
                return SemanticChoiceCompletion(
                    intents=(
                        RoadOfReturnIntent(
                            actor=actor,
                            source_ref=source_ref,
                            mode=ROAD_OF_RETURN_MODE_COMMANDER,
                            entwined=False,
                            target_ref="",
                            commander_ref=commander_ref,
                        ),
                    ),
                    prepend_effects=(),
                )
            # Re-enter with chosen mode to select graveyard target (or auto-continue if none).
            return SemanticChoiceCompletion(
                intents=(),
                prepend_effects=(
                    FrozenMap(
                        {
                            "op": ROAD_OF_RETURN_OP,
                            "p2_b4_34_version": 1,
                            "_actor": actor,
                            "_source_ref": source_ref,
                            "mode": chosen_mode,
                            "entwined": chosen_entwined,
                            "target_ref": str(effect.get("target_ref") or ""),
                            "commander_ref": commander_ref,
                        }
                    ),
                ),
            )

        # Completing graveyard target selection step.
        target_ref = _extract_selected_ref(response, "target_ref")
        legal_refs = {str(c.ref) for c in legal_graveyard_permanent_cards(context, actor)}
        valid_target = target_ref if target_ref in legal_refs else ""
        if entwined and not commander_ref:
            commanders = legal_command_zone_commanders(context, actor)
            commander_ref = str(commanders[0].ref) if commanders else ""

        return SemanticChoiceCompletion(
            intents=(
                RoadOfReturnIntent(
                    actor=actor,
                    source_ref=source_ref,
                    mode=raw_mode,
                    entwined=entwined,
                    target_ref=valid_target,
                    commander_ref=commander_ref,
                ),
            ),
            prepend_effects=(),
        )


# ---------------------------------------------------------------------------
# 2. Runic Repetition
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class RunicRepetitionChoiceHandler:
    operation: str = RUNIC_REPETITION_OP
    handler_id: str = RUNIC_REPETITION_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.return_exiled_flashback_owned"
    rule_references: tuple[str, ...] = ("108.3", "406.3", "608.2", "702.34")
    capability_dependencies: tuple[str, ...] = (RUNIC_REPETITION_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_34_version",
        "_actor",
        "_source_ref",
        "target_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "candidate_refs",
    )
    mutation_path: tuple[str, ...] = ("zones.exile", "zones.hand")
    replay_fixture: str = "runic_repetition_exiled_flashback"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_154",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b4_34_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_34_version for Runic Repetition"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        target_ref = str(effect.get("target_ref") or "")

        if target_ref:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": RUNIC_REPETITION_OP,
                        "p2_b4_34_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "target_ref": target_ref,
                    }
                ),
                preparation_intents=(
                    RunicRepetitionIntent(
                        actor=actor,
                        source_ref=source_ref,
                        target_ref=target_ref,
                    ),
                ),
                auto_continue=AutoContinue(
                    reason=f"{RUNIC_REPETITION_NAME}: target pre-selected",
                    prepend_effects=(),
                ),
            )

        candidates = legal_exiled_flashback_cards(context, actor)
        candidate_refs = tuple(str(c.ref) for c in candidates)
        if not candidate_refs:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": RUNIC_REPETITION_OP,
                        "p2_b4_34_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "target_ref": "",
                    }
                ),
                preparation_intents=(
                    RunicRepetitionIntent(
                        actor=actor,
                        source_ref=source_ref,
                        target_ref="",
                    ),
                ),
                auto_continue=AutoContinue(
                    reason=f"{RUNIC_REPETITION_NAME}: no legal exiled flashback cards",
                    prepend_effects=(),
                ),
            )

        choice = ObjectChoice(
            field_name="target_ref",
            legal_refs=candidate_refs,
            zones=("exile",),
            minimum=1,
            maximum=1,
            distinct=True,
        )
        request = SemanticChoiceRequest(
            prompt=f"Choose target exiled card with flashback you own for {RUNIC_REPETITION_NAME}",
            choice=choice,
            public_context=FrozenMap(
                {
                    "card_name": RUNIC_REPETITION_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "candidate_refs": candidate_refs,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": RUNIC_REPETITION_OP,
                    "p2_b4_34_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                }
            ),
            auto_continue=None,
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        if effect.get("p2_b4_34_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_34_version for Runic Repetition"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        target_ref = _extract_selected_ref(response, "target_ref")
        legal_refs = {str(c.ref) for c in legal_exiled_flashback_cards(context, actor)}
        valid_target = target_ref if target_ref in legal_refs else ""

        return SemanticChoiceCompletion(
            intents=(
                RunicRepetitionIntent(
                    actor=actor,
                    source_ref=source_ref,
                    target_ref=valid_target,
                ),
            ),
            prepend_effects=(),
        )


P2_B4_34_CHOICE_HANDLERS = (
    RoadOfReturnChoiceHandler(),
    RunicRepetitionChoiceHandler(),
)
