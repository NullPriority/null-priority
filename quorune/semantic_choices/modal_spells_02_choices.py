"""Consolidated P2 Stage B choices module: modal_spells_02_choices.

Bundles: p2_b4_34_choices, p2_b6_36_choices
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.modal_spells_road_runic_runtime import (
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
from .semantic_choice_helpers_01 import shared_extract_mode_c8f0ab1d as _extract_mode
from ..semantic_runtime.modal_spells_gandalf_gix_runtime import (
    GANDALF_CAPABILITY,
    GANDALF_COPY_SPELL_HANDLER_ID,
    GANDALF_COPY_SPELL_OP,
    GANDALF_HANDLER_ID,
    GANDALF_MODE_COPY_SPELL,
    GANDALF_MODE_DAMAGE_OPPONENTS,
    GANDALF_MODE_TAP_UNTAP,
    GANDALF_MODE_TOP_LIBRARY,
    GANDALF_NAME,
    GANDALF_OP,
    GANDALF_TAP_ACTION_HANDLER_ID,
    GANDALF_TAP_ACTION_OP,
    GANDALF_TAP_UNTAP_HANDLER_ID,
    GANDALF_TAP_UNTAP_OP,
    GIX_CAPABILITY,
    GIX_COUNTERS_LIFELINK_HANDLER_ID,
    GIX_COUNTERS_LIFELINK_OP,
    GIX_HANDLER_ID,
    GIX_LEGAL_MODE_PAIRS,
    GIX_MODE_COUNTERS_LIFELINK,
    GIX_MODE_DESTROY_SMALL,
    GIX_MODE_OPPONENTS_SACRIFICE,
    GIX_MODE_ORDER,
    GIX_MODE_RETURN_CREATURES,
    GIX_NAME,
    GIX_OP,
    GIX_RETURN_CREATURES_HANDLER_ID,
    GIX_RETURN_CREATURES_OP,
    GIX_SACRIFICE_GREATEST_HANDLER_ID,
    GIX_SACRIFICE_GREATEST_OP,
    GandalfCopySpellIntent,
    GandalfDamageOpponentsIntent,
    GandalfRecordModeIntent,
    GandalfTapUntapIntent,
    GandalfTopLibraryIntent,
    GixCountersLifelinkIntent,
    GixDestroySmallIntent,
    GixReturnCreaturesIntent,
    GixSacrificeGreatestIntent,
    _ordered_seats,
    _resolve_state,
    legal_battlefield_creatures,
    legal_battlefield_permanents,
    legal_controlled_instant_sorcery_stack_refs,
    legal_gandalf_modes,
    legal_graveyard_creature_cards,
    tied_greatest_power_creatures,
)


# === p2_b4_34_choices ===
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


# === p2_b6_36_choices ===
def _extract_scalar(response: Any, field_name: str) -> str:
    if isinstance(response, str):
        return response
    if isinstance(response, Mapping):
        for key in (field_name, "value", "choice", "action", "mode"):
            val = response.get(key)
            if isinstance(val, str):
                return val
    raise SemanticChoiceError(
        f"Expected scalar string response for '{field_name}', got {type(response).__name__}"
    )


def _extract_multi_refs(response: Any, field_name: str) -> tuple[str, ...]:
    if response is None:
        return ()
    if isinstance(response, str):
        if response.lower() in ("", "decline", "none"):
            return ()
        return (response,)
    if isinstance(response, (list, tuple)):
        if not all(isinstance(r, str) for r in response):
            raise SemanticChoiceError("Multi-ref response entries must be strings")
        return tuple(response)
    if isinstance(response, Mapping):
        for key in (field_name, "selected_refs", "refs", "values", "value", "choice"):
            if key in response:
                return _extract_multi_refs(response[key], field_name)
    raise SemanticChoiceError(
        f"Unsupported multi-ref response: {type(response).__name__}"
    )


def _extract_gix_modes(response: Any) -> tuple[str, str]:
    raw_modes: list[str]
    if isinstance(response, str):
        raw_modes = [m.strip() for m in response.split(",") if m.strip()]
    elif isinstance(response, (list, tuple)):
        if not all(isinstance(m, str) for m in response):
            raise SemanticChoiceError("Mode entries must be strings")
        raw_modes = [m.strip() for m in response if m.strip()]
    elif isinstance(response, Mapping):
        for key in ("modes", "value", "choice", "values"):
            if key in response:
                return _extract_gix_modes(response[key])
        raise SemanticChoiceError("Missing 'modes' in Gix's Command response")
    else:
        raise SemanticChoiceError(
            f"Unsupported modes response: {type(response).__name__}"
        )

    if len(raw_modes) != 2 or raw_modes[0] == raw_modes[1]:
        raise SemanticChoiceError(
            f"Gix's Command requires two distinct modes, got {raw_modes!r}"
        )
    for mode in raw_modes:
        if mode not in GIX_MODE_ORDER:
            raise SemanticChoiceError(f"Unknown Gix's Command mode: {mode!r}")

    ordered = tuple(m for m in GIX_MODE_ORDER if m in raw_modes)
    return (ordered[0], ordered[1])


# ---------------------------------------------------------------------------
# Gandalf the Grey handlers
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class GandalfTheGreyChoiceHandler:
    handler_id: str = GANDALF_HANDLER_ID
    operation: str = GANDALF_OP
    capability: str = GANDALF_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 400.7", "CR 603.1", "CR 700.2", "CR 707.10")
    capability_dependencies: tuple[str, ...] = (GANDALF_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        source_object_id = str(
            effect.get("source_object_id")
            or getattr(item, "source_object_id", "")
            or ""
        )
        modes = legal_gandalf_modes(
            host_or_query, controller, source_object_id, source_ref
        )
        if not modes:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="all_modes_already_chosen"),
                continuation_effect=FrozenMap({}),
            )
        request = SemanticChoiceRequest(
            prompt=f"{GANDALF_NAME}: Choose one mode that hasn't been chosen.",
            choice=ScalarChoice(
                field_name="mode",
                legal_values=modes,
            ),
            public_context=FrozenMap(
                {
                    "card_name": GANDALF_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_object_id": source_object_id,
                    "source_ref": source_ref,
                    "legal_modes": list(modes),
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(dict(effect)),
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
        request: SemanticChoiceRequest,
        response: Any,
    ) -> SemanticChoiceCompletion:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        source_object_id = str(
            effect.get("source_object_id")
            or getattr(item, "source_object_id", "")
            or ""
        )
        mode = _extract_scalar(response, "mode")
        legal = request.choice.legal_values
        if mode not in legal:
            raise SemanticChoiceError(
                f"Mode {mode!r} is not legal for {GANDALF_NAME}; legal={legal!r}"
            )
        record_intent = GandalfRecordModeIntent(
            controller=controller,
            source_object_id=source_object_id,
            source_ref=source_ref,
            mode=mode,
        )
        if mode == GANDALF_MODE_DAMAGE_OPPONENTS:
            return SemanticChoiceCompletion(
                intents=(
                    record_intent,
                    GandalfDamageOpponentsIntent(
                        controller=controller,
                        source_object_id=source_object_id,
                        source_ref=source_ref,
                        amount=3,
                    ),
                ),
            )
        if mode == GANDALF_MODE_TOP_LIBRARY:
            return SemanticChoiceCompletion(
                intents=(
                    record_intent,
                    GandalfTopLibraryIntent(
                        controller=controller,
                        source_object_id=source_object_id,
                        source_ref=source_ref,
                    ),
                ),
            )
        if mode == GANDALF_MODE_TAP_UNTAP:
            return SemanticChoiceCompletion(
                intents=(record_intent,),
                prepend_effects=(
                    FrozenMap(
                        {
                            "op": GANDALF_TAP_UNTAP_OP,
                            "controller": controller,
                            "source_object_id": source_object_id,
                            "source_ref": source_ref,
                        }
                    ),
                ),
            )
        if mode == GANDALF_MODE_COPY_SPELL:
            return SemanticChoiceCompletion(
                intents=(record_intent,),
                prepend_effects=(
                    FrozenMap(
                        {
                            "op": GANDALF_COPY_SPELL_OP,
                            "controller": controller,
                            "source_object_id": source_object_id,
                            "source_ref": source_ref,
                        }
                    ),
                ),
            )
        raise SemanticChoiceError(f"Unhandled {GANDALF_NAME} mode: {mode!r}")


@dataclass(frozen=True)
class GandalfTapUntapChoiceHandler:
    handler_id: str = GANDALF_TAP_UNTAP_HANDLER_ID
    operation: str = GANDALF_TAP_UNTAP_OP
    capability: str = GANDALF_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 701.21", "CR 700.2")
    capability_dependencies: tuple[str, ...] = (GANDALF_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        source_object_id = str(effect.get("source_object_id") or "")
        legal_refs = legal_battlefield_permanents(host_or_query)
        if not legal_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_legal_permanents"),
                continuation_effect=FrozenMap({}),
            )
        request = SemanticChoiceRequest(
            prompt=f"{GANDALF_NAME}: Choose target permanent to tap or untap (or decline).",
            choice=ObjectChoice(
                field_name="target_ref",
                zones=("battlefield",),
                legal_refs=legal_refs,
                minimum=0,
                maximum=min(1, len(legal_refs)),
            ),
            public_context=FrozenMap(
                {
                    "card_name": GANDALF_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_object_id": source_object_id,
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
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
        request: SemanticChoiceRequest,
        response: Any,
    ) -> SemanticChoiceCompletion:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        source_object_id = str(effect.get("source_object_id") or "")
        refs = _extract_multi_refs(response, "target_ref")
        if not refs:
            return SemanticChoiceCompletion(
                intents=(
                    GandalfTapUntapIntent(
                        controller=controller,
                        source_object_id=source_object_id,
                        source_ref=source_ref,
                        target_ref="",
                        action="decline",
                    ),
                ),
            )
        if len(refs) > 1 or refs[0] not in request.choice.legal_refs:
            raise SemanticChoiceError(f"Illegal permanent target: {refs!r}")
        return SemanticChoiceCompletion(
            prepend_effects=(
                FrozenMap(
                    {
                        "op": GANDALF_TAP_ACTION_OP,
                        "controller": controller,
                        "source_object_id": source_object_id,
                        "source_ref": source_ref,
                        "target_ref": refs[0],
                    }
                ),
            ),
        )


@dataclass(frozen=True)
class GandalfTapActionChoiceHandler:
    handler_id: str = GANDALF_TAP_ACTION_HANDLER_ID
    operation: str = GANDALF_TAP_ACTION_OP
    capability: str = GANDALF_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 701.21",)
    capability_dependencies: tuple[str, ...] = (GANDALF_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        target_ref = str(effect.get("target_ref") or "")
        request = SemanticChoiceRequest(
            prompt=f"{GANDALF_NAME}: Tap, untap, or decline for {target_ref}.",
            choice=ScalarChoice(
                field_name="action",
                legal_values=("tap", "untap", "decline"),
            ),
            public_context=FrozenMap(
                {
                    "card_name": GANDALF_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "target_ref": target_ref,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(dict(effect)),
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
        request: SemanticChoiceRequest,
        response: Any,
    ) -> SemanticChoiceCompletion:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        source_object_id = str(effect.get("source_object_id") or "")
        target_ref = str(effect.get("target_ref") or "")
        action = _extract_scalar(response, "action")
        if action not in ("tap", "untap", "decline"):
            raise SemanticChoiceError(f"Illegal tap/untap action: {action!r}")
        return SemanticChoiceCompletion(
            intents=(
                GandalfTapUntapIntent(
                    controller=controller,
                    source_object_id=source_object_id,
                    source_ref=source_ref,
                    target_ref=target_ref,
                    action=action,
                ),
            ),
        )


@dataclass(frozen=True)
class GandalfCopySpellChoiceHandler:
    handler_id: str = GANDALF_COPY_SPELL_HANDLER_ID
    operation: str = GANDALF_COPY_SPELL_OP
    capability: str = GANDALF_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 707.10",)
    capability_dependencies: tuple[str, ...] = (GANDALF_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        source_object_id = str(effect.get("source_object_id") or "")
        legal_refs = legal_controlled_instant_sorcery_stack_refs(
            host_or_query, controller, exclude_ref=source_ref
        )
        if not legal_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_legal_spell_to_copy"),
                continuation_effect=FrozenMap({}),
            )
        request = SemanticChoiceRequest(
            prompt=f"{GANDALF_NAME}: Choose target instant or sorcery spell you control to copy.",
            choice=ObjectChoice(
                field_name="target_stack_ref",
                zones=("stack",),
                legal_refs=legal_refs,
                minimum=1,
                maximum=min(1, len(legal_refs)),
            ),
            public_context=FrozenMap(
                {
                    "card_name": GANDALF_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_object_id": source_object_id,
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
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
        request: SemanticChoiceRequest,
        response: Any,
    ) -> SemanticChoiceCompletion:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        source_object_id = str(effect.get("source_object_id") or "")
        refs = _extract_multi_refs(response, "target_stack_ref")
        if len(refs) != 1 or refs[0] not in request.choice.legal_refs:
            raise SemanticChoiceError(f"Illegal spell target to copy: {refs!r}")
        new_targets: tuple[str, ...] = ()
        if isinstance(response, Mapping) and response.get("new_targets"):
            raw_nt = response.get("new_targets")
            if isinstance(raw_nt, (list, tuple)) and all(isinstance(t, str) for t in raw_nt):
                new_targets = tuple(raw_nt)
        return SemanticChoiceCompletion(
            intents=(
                GandalfCopySpellIntent(
                    controller=controller,
                    source_object_id=source_object_id,
                    source_ref=source_ref,
                    target_stack_ref=refs[0],
                    new_targets=new_targets,
                ),
            ),
        )


# ---------------------------------------------------------------------------
# Gix's Command handlers
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class GixsCommandChoiceHandler:
    handler_id: str = GIX_HANDLER_ID
    operation: str = GIX_OP
    capability: str = GIX_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 122.1", "CR 608.2", "CR 700.2", "CR 701.7", "CR 701.17")
    capability_dependencies: tuple[str, ...] = (GIX_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        request = SemanticChoiceRequest(
            prompt=f"{GIX_NAME}: Choose two distinct modes.",
            choice=ScalarChoice(
                field_name="modes",
                legal_values=GIX_LEGAL_MODE_PAIRS,
            ),
            public_context=FrozenMap(
                {
                    "card_name": GIX_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "mode_order": list(GIX_MODE_ORDER),
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(dict(effect)),
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
        request: SemanticChoiceRequest,
        response: Any,
    ) -> SemanticChoiceCompletion:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        state = _resolve_state(host_or_query)
        mode_a, mode_b = _extract_gix_modes(response)

        immediate_intents: list[Any] = []
        prepended: list[FrozenMap] = []

        for mode in (mode_a, mode_b):
            if mode == GIX_MODE_COUNTERS_LIFELINK:
                prepended.append(
                    FrozenMap(
                        {
                            "op": GIX_COUNTERS_LIFELINK_OP,
                            "controller": controller,
                            "source_ref": source_ref,
                        }
                    )
                )
            elif mode == GIX_MODE_DESTROY_SMALL:
                if not prepended:
                    immediate_intents.append(
                        GixDestroySmallIntent(
                            controller=controller,
                            source_ref=source_ref,
                            max_power=2,
                        )
                    )
                else:
                    prepended.append(
                        FrozenMap(
                            {
                                "op": GIX_COUNTERS_LIFELINK_OP,
                                "controller": controller,
                                "source_ref": source_ref,
                                "_delegate_destroy_small": True,
                            }
                        )
                    )
            elif mode == GIX_MODE_RETURN_CREATURES:
                prepended.append(
                    FrozenMap(
                        {
                            "op": GIX_RETURN_CREATURES_OP,
                            "controller": controller,
                            "source_ref": source_ref,
                        }
                    )
                )
            elif mode == GIX_MODE_OPPONENTS_SACRIFICE:
                for seat in _ordered_seats(state, controller):
                    if seat == controller:
                        continue
                    tied = tied_greatest_power_creatures(host_or_query, seat)
                    if not tied:
                        continue
                    if len(tied) == 1 and not prepended:
                        immediate_intents.append(
                            GixSacrificeGreatestIntent(
                                controller=controller,
                                source_ref=source_ref,
                                opponent=seat,
                                chosen_ref=tied[0],
                            )
                        )
                    else:
                        prepended.append(
                            FrozenMap(
                                {
                                    "op": GIX_SACRIFICE_GREATEST_OP,
                                    "controller": controller,
                                    "source_ref": source_ref,
                                    "opponent": seat,
                                }
                            )
                        )

        return SemanticChoiceCompletion(
            intents=tuple(immediate_intents),
            prepend_effects=tuple(prepended),
        )


@dataclass(frozen=True)
class GixCountersLifelinkChoiceHandler:
    handler_id: str = GIX_COUNTERS_LIFELINK_HANDLER_ID
    operation: str = GIX_COUNTERS_LIFELINK_OP
    capability: str = GIX_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 122.1", "CR 608.2")
    capability_dependencies: tuple[str, ...] = (GIX_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        if effect.get("_delegate_destroy_small"):
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="destroy_small_mode"),
                continuation_effect=FrozenMap(dict(effect)),
            )
        legal_refs = legal_battlefield_creatures(host_or_query)
        if not legal_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_legal_creatures"),
                continuation_effect=FrozenMap({}),
            )
        request = SemanticChoiceRequest(
            prompt=f"{GIX_NAME}: Choose up to one creature to get two +1/+1 counters and lifelink until end of turn.",
            choice=ObjectChoice(
                field_name="target_ref",
                zones=("battlefield",),
                legal_refs=legal_refs,
                minimum=0,
                maximum=min(1, len(legal_refs)),
            ),
            public_context=FrozenMap(
                {
                    "card_name": GIX_NAME,
                    "capability": self.capability,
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
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
        request: SemanticChoiceRequest,
        response: Any,
    ) -> SemanticChoiceCompletion:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        if effect.get("_delegate_destroy_small"):
            return SemanticChoiceCompletion(
                intents=(
                    GixDestroySmallIntent(
                        controller=controller,
                        source_ref=source_ref,
                        max_power=2,
                    ),
                ),
            )
        refs = _extract_multi_refs(response, "target_ref")
        if len(refs) > 1:
            raise SemanticChoiceError(f"Expected at most 1 creature target, got {refs!r}")
        target_ref = refs[0] if refs else ""
        if target_ref and target_ref not in request.choice.legal_refs:
            raise SemanticChoiceError(f"Illegal creature target: {target_ref!r}")
        return SemanticChoiceCompletion(
            intents=(
                GixCountersLifelinkIntent(
                    controller=controller,
                    source_ref=source_ref,
                    target_ref=target_ref,
                    counters=2,
                ),
            ),
        )


@dataclass(frozen=True)
class GixReturnCreaturesChoiceHandler:
    handler_id: str = GIX_RETURN_CREATURES_HANDLER_ID
    operation: str = GIX_RETURN_CREATURES_OP
    capability: str = GIX_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 608.2",)
    capability_dependencies: tuple[str, ...] = (GIX_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        legal_refs = legal_graveyard_creature_cards(host_or_query, controller)
        if not legal_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_creature_cards_in_graveyard"),
                continuation_effect=FrozenMap({}),
            )
        request = SemanticChoiceRequest(
            prompt=f"{GIX_NAME}: Return up to two creature cards from your graveyard to your hand.",
            choice=ObjectChoice(
                field_name="card_refs",
                zones=("graveyard",),
                legal_refs=legal_refs,
                minimum=0,
                maximum=min(2, len(legal_refs)),
            ),
            public_context=FrozenMap(
                {
                    "card_name": GIX_NAME,
                    "capability": self.capability,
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
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
        request: SemanticChoiceRequest,
        response: Any,
    ) -> SemanticChoiceCompletion:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        refs = _extract_multi_refs(response, "card_refs")
        if len(refs) > 2 or len(set(refs)) != len(refs):
            raise SemanticChoiceError(f"Expected up to 2 distinct graveyard creature refs, got {refs!r}")
        for ref in refs:
            if ref not in request.choice.legal_refs:
                raise SemanticChoiceError(f"Illegal graveyard creature ref: {ref!r}")
        return SemanticChoiceCompletion(
            intents=(
                GixReturnCreaturesIntent(
                    controller=controller,
                    source_ref=source_ref,
                    card_refs=refs,
                ),
            ),
        )


@dataclass(frozen=True)
class GixSacrificeGreatestChoiceHandler:
    handler_id: str = GIX_SACRIFICE_GREATEST_HANDLER_ID
    operation: str = GIX_SACRIFICE_GREATEST_OP
    capability: str = GIX_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 701.17",)
    capability_dependencies: tuple[str, ...] = (GIX_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        opponent = str(effect.get("opponent") or "")
        tied = tied_greatest_power_creatures(host_or_query, opponent)
        if not tied:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="opponent_has_no_creatures"),
                continuation_effect=FrozenMap({}),
            )
        request = SemanticChoiceRequest(
            prompt=f"{GIX_NAME}: {opponent} sacrifices a creature with the greatest power.",
            choice=ObjectChoice(
                field_name="chosen_ref",
                zones=("battlefield",),
                legal_refs=tied,
                minimum=1,
                maximum=min(1, len(tied)),
            ),
            public_context=FrozenMap(
                {
                    "card_name": GIX_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "opponent": opponent,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(dict(effect)),
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
        request: SemanticChoiceRequest,
        response: Any,
    ) -> SemanticChoiceCompletion:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        opponent = str(effect.get("opponent") or "")
        refs = _extract_multi_refs(response, "chosen_ref")
        if len(refs) != 1 or refs[0] not in request.choice.legal_refs:
            raise SemanticChoiceError(f"Illegal sacrifice choice for {opponent}: {refs!r}")
        return SemanticChoiceCompletion(
            intents=(
                GixSacrificeGreatestIntent(
                    controller=controller,
                    source_ref=source_ref,
                    opponent=opponent,
                    chosen_ref=refs[0],
                ),
            ),
        )


P2_B6_36_CHOICE_HANDLERS = (
    GandalfTheGreyChoiceHandler(),
    GandalfTapUntapChoiceHandler(),
    GandalfTapActionChoiceHandler(),
    GandalfCopySpellChoiceHandler(),
    GixsCommandChoiceHandler(),
    GixCountersLifelinkChoiceHandler(),
    GixReturnCreaturesChoiceHandler(),
    GixSacrificeGreatestChoiceHandler(),
)
