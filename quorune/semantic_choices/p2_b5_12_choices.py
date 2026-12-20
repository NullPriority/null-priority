"""Stage B semantic choice handlers for P2 Batch 5 ``p2-sb-192``
(``p2-b5-12``).

1. ``GnashingOfTheTeethChoiceHandler`` — Modal sorcery (CR 700.2): choose mode
   ``minus_five_exile`` (target creature gets -5/-5 until EOT and exile if it
   would die this turn) or ``minus_one_player`` (creatures target player
   controls get -1/-1 until EOT).
2. ``ThranduilsDecreeChoiceHandler`` — Targets one spell on the stack and emits
   ``ThranduilsDecreeIntent`` to counter it, exiling permanent spells with a
   cast-without-paying-mana-cost permission valid while exiled.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b5_12_runtime import (
    GNASHING_CAPABILITY,
    GNASHING_HANDLER_ID,
    GNASHING_MODE_MINUS_FIVE,
    GNASHING_MODE_MINUS_ONE_PLAYER,
    GNASHING_MODES,
    GNASHING_NAME,
    GNASHING_OP,
    THRANDUIL_CAPABILITY,
    THRANDUIL_HANDLER_ID,
    THRANDUIL_NAME,
    THRANDUIL_OP,
    GnashingOfTheTeethIntent,
    ThranduilsDecreeIntent,
    _current_turn_sequence,
    _normalize_gnashing_mode,
    legal_gnashing_creature_targets,
    legal_gnashing_player_targets,
    legal_thranduils_decree_targets,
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


def _extract_single_ref(response: Any, field_name: str = "target_ref") -> str:
    if response is None:
        return ""
    if isinstance(response, str):
        return response.strip()
    if isinstance(response, (list, tuple)):
        for item in response:
            val = _extract_single_ref(item, field_name)
            if val:
                return val
        return ""
    if isinstance(response, Mapping):
        for key in (
            field_name,
            "target_stack_ref",
            "target_ref",
            "target_player",
            "selected_ref",
            "chosen_ref",
            "ref",
        ):
            if key in response:
                return _extract_single_ref(response[key], field_name)
        for key in ("target_refs", "selected_refs", "chosen_refs", "refs"):
            if key in response:
                return _extract_single_ref(response[key], field_name)
        if response.get("decline") is True or response.get("skip") is True:
            return ""
        return ""
    raise SemanticChoiceError(
        f"Unsupported choice response: {type(response).__name__}"
    )


# ---------------------------------------------------------------------------
# 1. Gnashing of Teeth
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class GnashingOfTheTeethChoiceHandler:
    operation: str = GNASHING_OP
    handler_id: str = GNASHING_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.modal_minus_five_exile_or_wipe_one"
    face_names: frozenset[str] = frozenset({GNASHING_NAME})
    rule_references: tuple[str, ...] = (
        "115.1",
        "400.7",
        "514.2",
        "608.2b",
        "611.2c",
        "613.4c",
        "614.1a",
        "700.2",
        "704.5f",
    )
    capability_dependencies: tuple[str, ...] = (GNASHING_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_12_version",
        "_actor",
        "_source_ref",
        "mode",
        "target_ref",
        "target_player",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "mode",
        "legal_modes",
        "legal_refs",
        "legal_players",
    )
    mutation_path: tuple[str, ...] = (
        "cards.annotations",
        "players.stats",
        "cards.zone",
    )
    replay_fixture: str = "gnashing_of_teeth_modal_removal"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_192",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b5_12_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b5_12_version for Gnashing of Teeth"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)
        mode = _normalize_gnashing_mode(effect.get("mode"))
        legal_creatures = legal_gnashing_creature_targets(context, actor)
        legal_players = legal_gnashing_player_targets(context, actor)

        if not mode:
            choice = ScalarChoice(
                field_name="mode",
                legal_values=GNASHING_MODES,
                nonempty=True,
            )
            request = SemanticChoiceRequest(
                prompt=f"Choose a mode for {GNASHING_NAME}.",
                choice=choice,
                public_context=FrozenMap(
                    {
                        "card_name": GNASHING_NAME,
                        "source_ref": source_ref,
                        "controller": actor,
                        "legal_modes": GNASHING_MODES,
                        "legal_refs": legal_creatures,
                        "legal_players": legal_players,
                    }
                ),
            )
            return SemanticChoicePreparation(
                request=request,
                continuation_effect=FrozenMap(
                    {
                        "op": GNASHING_OP,
                        "p2_b5_12_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                    }
                ),
                auto_continue=None,
            )

        if mode == GNASHING_MODE_MINUS_FIVE:
            if effect.get("target_ref"):
                preset = str(effect["target_ref"])
                if preset not in legal_creatures:
                    raise SemanticChoiceError(
                        f"Illegal creature target for {GNASHING_NAME}: {preset}"
                    )
                intent = GnashingOfTheTeethIntent(
                    actor=actor,
                    source_ref=source_ref,
                    mode=mode,
                    target_ref=preset,
                    turn_sequence=turn_seq,
                )
                return SemanticChoicePreparation(
                    request=None,
                    continuation_effect=FrozenMap(
                        {
                            "op": GNASHING_OP,
                            "p2_b5_12_version": 1,
                            "_actor": actor,
                            "_source_ref": source_ref,
                            "mode": mode,
                            "target_ref": preset,
                        }
                    ),
                    preparation_intents=(intent,),
                    auto_continue=AutoContinue(
                        reason="preset_target_bound",
                        prepend_effects=(),
                    ),
                )
            if not legal_creatures:
                intent = GnashingOfTheTeethIntent(
                    actor=actor,
                    source_ref=source_ref,
                    mode=mode,
                    target_ref="",
                    turn_sequence=turn_seq,
                )
                return SemanticChoicePreparation(
                    request=None,
                    continuation_effect=FrozenMap(
                        {
                            "op": GNASHING_OP,
                            "p2_b5_12_version": 1,
                            "_actor": actor,
                            "_source_ref": source_ref,
                            "mode": mode,
                            "target_ref": "",
                        }
                    ),
                    preparation_intents=(intent,),
                    auto_continue=AutoContinue(
                        reason="no_legal_targets",
                        prepend_effects=(),
                    ),
                )
            choice = ObjectChoice(
                field_name="target_ref",
                legal_refs=legal_creatures,
                zones=("battlefield",),
                minimum=1,
                maximum=1,
                distinct=True,
            )
            request = SemanticChoiceRequest(
                prompt=f"Choose target creature for {GNASHING_NAME} (-5/-5 and exile if dies).",
                choice=choice,
                public_context=FrozenMap(
                    {
                        "card_name": GNASHING_NAME,
                        "source_ref": source_ref,
                        "controller": actor,
                        "mode": mode,
                        "legal_refs": legal_creatures,
                    }
                ),
            )
            return SemanticChoicePreparation(
                request=request,
                continuation_effect=FrozenMap(
                    {
                        "op": GNASHING_OP,
                        "p2_b5_12_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "mode": mode,
                    }
                ),
                auto_continue=None,
            )

        # mode == GNASHING_MODE_MINUS_ONE_PLAYER
        if effect.get("target_player"):
            preset_player = str(effect["target_player"])
            if preset_player not in legal_players:
                raise SemanticChoiceError(
                    f"Illegal player target for {GNASHING_NAME}: {preset_player}"
                )
            intent = GnashingOfTheTeethIntent(
                actor=actor,
                source_ref=source_ref,
                mode=mode,
                target_player=preset_player,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": GNASHING_OP,
                        "p2_b5_12_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "mode": mode,
                        "target_player": preset_player,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="preset_player_bound",
                    prepend_effects=(),
                ),
            )
        if not legal_players:
            intent = GnashingOfTheTeethIntent(
                actor=actor,
                source_ref=source_ref,
                mode=mode,
                target_player="",
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": GNASHING_OP,
                        "p2_b5_12_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "mode": mode,
                        "target_player": "",
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="no_legal_players",
                    prepend_effects=(),
                ),
            )
        choice = ScalarChoice(
            field_name="target_player",
            legal_values=legal_players,
            nonempty=True,
        )
        request = SemanticChoiceRequest(
            prompt=f"Choose target player for {GNASHING_NAME} (their creatures get -1/-1).",
            choice=choice,
            public_context=FrozenMap(
                {
                    "card_name": GNASHING_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "mode": mode,
                    "legal_players": legal_players,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": GNASHING_OP,
                    "p2_b5_12_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                    "mode": mode,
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
        if effect.get("p2_b5_12_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b5_12_version for Gnashing of Teeth"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)
        legal_creatures = legal_gnashing_creature_targets(context, actor)
        legal_players = legal_gnashing_player_targets(context, actor)

        mode = _normalize_gnashing_mode(effect.get("mode"))
        if not mode and isinstance(response, Mapping):
            mode = _normalize_gnashing_mode(response.get("mode"))
        if not mode and isinstance(response, (str, int)):
            mode = _normalize_gnashing_mode(response)
        if not mode:
            raise SemanticChoiceError(f"Illegal or missing mode for {GNASHING_NAME}")

        if mode == GNASHING_MODE_MINUS_FIVE:
            target_ref = str(effect.get("target_ref") or "")
            if not target_ref and response is not None:
                if isinstance(response, Mapping):
                    target_ref = _extract_single_ref(response, "target_ref")
                elif isinstance(response, str) and response != mode:
                    target_ref = response.strip()
            if target_ref and target_ref not in legal_creatures:
                raise SemanticChoiceError(
                    f"Illegal creature target for {GNASHING_NAME}: {target_ref}"
                )
            intent = GnashingOfTheTeethIntent(
                actor=actor,
                source_ref=source_ref,
                mode=mode,
                target_ref=target_ref,
                turn_sequence=turn_seq,
            )
            return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())

        # mode == GNASHING_MODE_MINUS_ONE_PLAYER
        target_player = str(effect.get("target_player") or "")
        if not target_player and response is not None:
            if isinstance(response, Mapping):
                target_player = _extract_single_ref(response, "target_player")
            elif isinstance(response, str) and response != mode:
                target_player = response.strip()
        if target_player and target_player not in legal_players:
            raise SemanticChoiceError(
                f"Illegal player target for {GNASHING_NAME}: {target_player}"
            )
        intent = GnashingOfTheTeethIntent(
            actor=actor,
            source_ref=source_ref,
            mode=mode,
            target_player=target_player,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())


# ---------------------------------------------------------------------------
# 2. Thranduil's Decree
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class ThranduilsDecreeChoiceHandler:
    operation: str = THRANDUIL_OP
    handler_id: str = THRANDUIL_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.counter_permanent_exile_cast_free"
    face_names: frozenset[str] = frozenset({THRANDUIL_NAME})
    rule_references: tuple[str, ...] = (
        "101.2",
        "115.1",
        "118.9",
        "400.7",
        "608.2b",
        "701.5a",
    )
    capability_dependencies: tuple[str, ...] = (THRANDUIL_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_12_version",
        "_actor",
        "_source_ref",
        "_source_stack_id",
        "target_stack_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "legal_refs",
    )
    mutation_path: tuple[str, ...] = (
        "stack",
        "cards.zone",
        "cards.annotations",
        "players.stats",
    )
    replay_fixture: str = "thranduils_decree_counter_and_steal"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_192",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b5_12_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b5_12_version for Thranduil's Decree"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        source_stack_id = str(effect.get("_source_stack_id") or "")
        turn_seq = _current_turn_sequence(context)
        legal_refs = legal_thranduils_decree_targets(
            context,
            actor,
            exclude_stack_id=source_stack_id or None,
            exclude_ref=source_ref or None,
        )

        if effect.get("target_stack_ref"):
            preset = str(effect["target_stack_ref"])
            if preset not in legal_refs:
                raise SemanticChoiceError(
                    f"Illegal stack target for {THRANDUIL_NAME}: {preset}"
                )
            intent = ThranduilsDecreeIntent(
                actor=actor,
                source_ref=source_ref,
                source_stack_id=source_stack_id,
                target_stack_ref=preset,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": THRANDUIL_OP,
                        "p2_b5_12_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "_source_stack_id": source_stack_id,
                        "target_stack_ref": preset,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="preset_target_bound",
                    prepend_effects=(),
                ),
            )

        if not legal_refs:
            intent = ThranduilsDecreeIntent(
                actor=actor,
                source_ref=source_ref,
                source_stack_id=source_stack_id,
                target_stack_ref="",
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": THRANDUIL_OP,
                        "p2_b5_12_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "_source_stack_id": source_stack_id,
                        "target_stack_ref": "",
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="no_legal_targets",
                    prepend_effects=(),
                ),
            )

        choice = ObjectChoice(
            field_name="target_stack_ref",
            legal_refs=legal_refs,
            zones=("stack",),
            minimum=1,
            maximum=1,
            distinct=True,
        )
        request = SemanticChoiceRequest(
            prompt=f"Choose target spell on the stack for {THRANDUIL_NAME}.",
            choice=choice,
            public_context=FrozenMap(
                {
                    "card_name": THRANDUIL_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "legal_refs": legal_refs,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": THRANDUIL_OP,
                    "p2_b5_12_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                    "_source_stack_id": source_stack_id,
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
        if effect.get("p2_b5_12_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b5_12_version for Thranduil's Decree"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        source_stack_id = str(effect.get("_source_stack_id") or "")
        turn_seq = _current_turn_sequence(context)
        legal_refs = legal_thranduils_decree_targets(
            context,
            actor,
            exclude_stack_id=source_stack_id or None,
            exclude_ref=source_ref or None,
        )

        target_ref = str(effect.get("target_stack_ref") or "")
        if not target_ref and response is not None:
            target_ref = _extract_single_ref(response, "target_stack_ref")
        if target_ref and target_ref not in legal_refs:
            raise SemanticChoiceError(
                f"Illegal stack target for {THRANDUIL_NAME}: {target_ref}"
            )

        intent = ThranduilsDecreeIntent(
            actor=actor,
            source_ref=source_ref,
            source_stack_id=source_stack_id,
            target_stack_ref=target_ref,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())


P2_B5_12_CHOICE_HANDLERS = (
    GnashingOfTheTeethChoiceHandler(),
    ThranduilsDecreeChoiceHandler(),
)
