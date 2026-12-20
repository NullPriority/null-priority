"""Stage B semantic choice handlers for P2 Batch 5 ``p2-sb-189``
(``p2-b5-09``).

1. ``ShieldsUpChoiceHandler`` — Selects one target artifact or creature you
   control (respecting shroud and protection from white/instants/everything;
   own hexproof permanent remains legal), then emits ``ShieldsUpIntent`` to
   grant hexproof and indestructible until end of turn and put a +1/+1 counter
   on it if it's a creature.
2. ``SupportMissionChoiceHandler`` — Auto-continues with
   ``SupportMissionIntent`` when a creature you control enters to put a quest
   counter on Support Mission and one (or two if 5+ quest counters) +1/+1
   counters on that creature.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_tokens_counters_14_runtime import (
    SHIELDS_UP_CAPABILITY,
    SHIELDS_UP_HANDLER_ID,
    SHIELDS_UP_NAME,
    SHIELDS_UP_OP,
    SUPPORT_MISSION_CAPABILITY,
    SUPPORT_MISSION_HANDLER_ID,
    SUPPORT_MISSION_NAME,
    SUPPORT_MISSION_OP,
    ShieldsUpIntent,
    SupportMissionIntent,
    _current_turn_sequence,
    legal_shields_up_targets,
)
from .model import (
    AutoContinue,
    ObjectChoice,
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
        for key in (field_name, "target_ref", "selected_ref", "chosen_ref", "ref"):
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
# 1. Shields Up!
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class ShieldsUpChoiceHandler:
    operation: str = SHIELDS_UP_OP
    handler_id: str = SHIELDS_UP_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.grant_hexproof_indestructible_creature_counter"
    face_names: frozenset[str] = frozenset({SHIELDS_UP_NAME})
    rule_references: tuple[str, ...] = (
        "115.1",
        "122.1",
        "400.7",
        "514.2",
        "608.2b",
        "613.1f",
        "702.11",
        "702.12",
    )
    capability_dependencies: tuple[str, ...] = (SHIELDS_UP_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_09_version",
        "_actor",
        "_source_ref",
        "target_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "legal_refs",
    )
    mutation_path: tuple[str, ...] = (
        "cards.temporary_keywords",
        "cards.counters",
        "cards.annotations",
        "players.stats",
    )
    replay_fixture: str = "shields_up_hexproof_indestructible_counter"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_189",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b5_09_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b5_09_version for Shields Up!"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)
        legal_refs = legal_shields_up_targets(context, actor)

        if "target_ref" in effect and effect.get("target_ref"):
            preset = str(effect["target_ref"])
            if preset not in legal_refs:
                raise SemanticChoiceError(
                    f"Illegal target for {SHIELDS_UP_NAME}: {preset}"
                )
            intent = ShieldsUpIntent(
                actor=actor,
                source_ref=source_ref,
                target_ref=preset,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": SHIELDS_UP_OP,
                        "p2_b5_09_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "target_ref": preset,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="preset_target_bound",
                    prepend_effects=(),
                ),
            )

        if not legal_refs:
            intent = ShieldsUpIntent(
                actor=actor,
                source_ref=source_ref,
                target_ref="",
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": SHIELDS_UP_OP,
                        "p2_b5_09_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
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
            legal_refs=legal_refs,
            zones=("battlefield",),
            minimum=1,
            maximum=1,
            distinct=True,
        )
        request = SemanticChoiceRequest(
            prompt=f"Choose target artifact or creature you control for {SHIELDS_UP_NAME}.",
            choice=choice,
            public_context=FrozenMap(
                {
                    "card_name": SHIELDS_UP_NAME,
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
                    "op": SHIELDS_UP_OP,
                    "p2_b5_09_version": 1,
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
        if effect.get("p2_b5_09_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b5_09_version for Shields Up!"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)
        legal_refs = legal_shields_up_targets(context, actor)

        target_ref = ""
        if "target_ref" in effect and effect.get("target_ref"):
            target_ref = str(effect["target_ref"])
        elif response is not None:
            target_ref = _extract_single_ref(response, "target_ref")

        if target_ref and target_ref not in legal_refs:
            raise SemanticChoiceError(
                f"Illegal target for {SHIELDS_UP_NAME}: {target_ref}"
            )

        intent = ShieldsUpIntent(
            actor=actor,
            source_ref=source_ref,
            target_ref=target_ref,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(
            intents=(intent,),
            prepend_effects=(),
        )


# ---------------------------------------------------------------------------
# 2. Support Mission
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class SupportMissionChoiceHandler:
    operation: str = SUPPORT_MISSION_OP
    handler_id: str = SUPPORT_MISSION_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.etb_quest_counter_plus_counters"
    face_names: frozenset[str] = frozenset({SUPPORT_MISSION_NAME})
    rule_references: tuple[str, ...] = ("122.1", "400.7", "603.2", "603.10", "614.1a")
    capability_dependencies: tuple[str, ...] = (SUPPORT_MISSION_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_09_version",
        "_actor",
        "_source_ref",
        "entering_ref",
        "last_known_quest_counters",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "entering_ref",
    )
    mutation_path: tuple[str, ...] = (
        "cards.counters",
        "state.annotations",
    )
    replay_fixture: str = "support_mission_quest_and_plus_counters"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_189",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b5_09_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b5_09_version for Support Mission"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        entering_ref = str(effect.get("entering_ref") or "")
        last_known = effect.get("last_known_quest_counters")
        last_known_int = int(last_known) if last_known is not None else None
        turn_seq = _current_turn_sequence(context)

        intent = SupportMissionIntent(
            actor=actor,
            source_ref=source_ref,
            entering_ref=entering_ref,
            last_known_quest_counters=last_known_int,
            turn_sequence=turn_seq,
        )
        cont: dict[str, Any] = {
            "op": SUPPORT_MISSION_OP,
            "p2_b5_09_version": 1,
            "_actor": actor,
            "_source_ref": source_ref,
            "entering_ref": entering_ref,
        }
        if last_known_int is not None:
            cont["last_known_quest_counters"] = last_known_int
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=FrozenMap(cont),
            preparation_intents=(intent,),
            auto_continue=AutoContinue(
                reason="triggered_ability_auto_resolve",
                prepend_effects=(),
            ),
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        if effect.get("p2_b5_09_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b5_09_version for Support Mission"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        entering_ref = str(effect.get("entering_ref") or "")
        if not entering_ref and response is not None:
            entering_ref = _extract_single_ref(response, "entering_ref")
        last_known = effect.get("last_known_quest_counters")
        last_known_int = int(last_known) if last_known is not None else None
        turn_seq = _current_turn_sequence(context)

        intent = SupportMissionIntent(
            actor=actor,
            source_ref=source_ref,
            entering_ref=entering_ref,
            last_known_quest_counters=last_known_int,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(
            intents=(intent,),
            prepend_effects=(),
        )


P2_B5_09_CHOICE_HANDLERS = (
    ShieldsUpChoiceHandler(),
    SupportMissionChoiceHandler(),
)
