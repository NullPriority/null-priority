"""Stage B semantic choice handlers for P2 Batch 4 ``p2-sb-180``
(``p2-b4-60``).

1. ``RayOfCommandChoiceHandler`` — Selects one target creature controlled by an
   opponent (tapped or untapped, respecting shroud/hexproof/protection), then
   emits ``RayOfCommandIntent`` to untap it, gain control until end of turn,
   grant haste until end of turn, and install the delayed tap trigger rider.
2. ``RuhanOfTheFomoriChoiceHandler`` — Automatically chooses an active opponent
   at random (or validates an explicit replay/test opponent override) and emits
   ``RuhanOfTheFomoriIntent`` to install the combat attack requirement rider.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_static_control_04_runtime import (
    RAY_OF_COMMAND_CAPABILITY,
    RAY_OF_COMMAND_HANDLER_ID,
    RAY_OF_COMMAND_NAME,
    RAY_OF_COMMAND_OP,
    RUHAN_CAPABILITY,
    RUHAN_HANDLER_ID,
    RUHAN_NAME,
    RUHAN_OP,
    RayOfCommandIntent,
    RuhanOfTheFomoriIntent,
    _card_by_ref,
    _current_turn_sequence,
    _next_ruhan_combat_index,
    choose_ruhan_opponent_at_random,
    legal_ray_of_command_targets,
    legal_ruhan_opponents,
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
# 1. Ray of Command
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class RayOfCommandChoiceHandler:
    operation: str = RAY_OF_COMMAND_OP
    handler_id: str = RAY_OF_COMMAND_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.untap_gain_control_haste_delayed_tap"
    face_names: frozenset[str] = frozenset({RAY_OF_COMMAND_NAME})
    rule_references: tuple[str, ...] = (
        "115.1",
        "400.7",
        "514.2",
        "603.7",
        "608.2b",
        "611.2a",
        "613.1b",
        "613.1f",
        "702.10",
    )
    capability_dependencies: tuple[str, ...] = (RAY_OF_COMMAND_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_60_version",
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
        "cards.tapped",
        "cards.controller",
        "cards.annotations",
        "players.stats",
    )
    replay_fixture: str = "ray_of_command_steal_and_tap"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_180",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b4_60_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_60_version for Ray of Command"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)
        legal_refs = legal_ray_of_command_targets(context, actor)

        if "target_ref" in effect and effect.get("target_ref"):
            preset = str(effect["target_ref"])
            if preset not in legal_refs:
                raise SemanticChoiceError(
                    f"Illegal target for {RAY_OF_COMMAND_NAME}: {preset}"
                )
            intent = RayOfCommandIntent(
                actor=actor,
                source_ref=source_ref,
                target_ref=preset,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": RAY_OF_COMMAND_OP,
                        "p2_b4_60_version": 1,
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
            intent = RayOfCommandIntent(
                actor=actor,
                source_ref=source_ref,
                target_ref="",
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": RAY_OF_COMMAND_OP,
                        "p2_b4_60_version": 1,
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
            prompt=f"Choose target creature an opponent controls for {RAY_OF_COMMAND_NAME}.",
            choice=choice,
            public_context=FrozenMap(
                {
                    "card_name": RAY_OF_COMMAND_NAME,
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
                    "op": RAY_OF_COMMAND_OP,
                    "p2_b4_60_version": 1,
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
        if effect.get("p2_b4_60_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_60_version for Ray of Command"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)
        legal_refs = legal_ray_of_command_targets(context, actor)

        target_ref = ""
        if "target_ref" in effect and effect.get("target_ref"):
            target_ref = str(effect["target_ref"])
        elif response is not None:
            target_ref = _extract_single_ref(response, "target_ref")

        if target_ref and target_ref not in legal_refs:
            raise SemanticChoiceError(
                f"Illegal target for {RAY_OF_COMMAND_NAME}: {target_ref}"
            )

        intent = RayOfCommandIntent(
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
# 2. Ruhan of the Fomori
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class RuhanOfTheFomoriChoiceHandler:
    operation: str = RUHAN_OP
    handler_id: str = RUHAN_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.begin_combat_random_opponent_must_attack"
    face_names: frozenset[str] = frozenset({RUHAN_NAME})
    rule_references: tuple[str, ...] = ("400.7", "507.1", "508.1d", "603.2")
    capability_dependencies: tuple[str, ...] = (RUHAN_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_60_version",
        "_actor",
        "_source_ref",
        "chosen_opponent",
        "combat_index",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "chosen_opponent",
        "combat_index",
    )
    mutation_path: tuple[str, ...] = (
        "cards.annotations",
        "players.stats",
    )
    replay_fixture: str = "ruhan_of_the_fomori_random_attack"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_180",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b4_60_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_60_version for Ruhan of the Fomori"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)
        source_card = _card_by_ref(context, source_ref) if source_ref else None
        source_oid = (
            str(getattr(source_card, "object_id", "") or "")
            if source_card is not None
            else ""
        )
        combat_index = int(
            effect.get("combat_index")
            or _next_ruhan_combat_index(context, actor, source_oid, turn_seq)
        )
        opponents = legal_ruhan_opponents(context, actor)

        chosen_opponent: str | None = None
        if effect.get("chosen_opponent") is not None:
            chosen_opponent = str(effect["chosen_opponent"]) or None
        if chosen_opponent is not None and chosen_opponent not in opponents:
            raise SemanticChoiceError(
                f"Illegal opponent {chosen_opponent!r} for {RUHAN_NAME}"
            )
        if chosen_opponent is None:
            chosen_opponent = choose_ruhan_opponent_at_random(
                context,
                actor,
                source_object_id=source_oid,
                turn_sequence=turn_seq,
                combat_index=combat_index,
            )

        intent = RuhanOfTheFomoriIntent(
            actor=actor,
            source_ref=source_ref,
            chosen_opponent=chosen_opponent,
            combat_index=combat_index,
            turn_sequence=turn_seq,
        )
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=FrozenMap(
                {
                    "op": RUHAN_OP,
                    "p2_b4_60_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                    "chosen_opponent": chosen_opponent,
                    "combat_index": combat_index,
                }
            ),
            preparation_intents=(intent,),
            auto_continue=AutoContinue(
                reason="random_opponent_selection",
                prepend_effects=(),
            ),
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        if effect.get("p2_b4_60_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_60_version for Ruhan of the Fomori"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)
        source_card = _card_by_ref(context, source_ref) if source_ref else None
        source_oid = (
            str(getattr(source_card, "object_id", "") or "")
            if source_card is not None
            else ""
        )
        combat_index = int(
            effect.get("combat_index")
            or _next_ruhan_combat_index(context, actor, source_oid, turn_seq)
        )
        opponents = legal_ruhan_opponents(context, actor)

        chosen_opponent: str | None = None
        if effect.get("chosen_opponent") is not None:
            chosen_opponent = str(effect["chosen_opponent"]) or None
        elif isinstance(response, Mapping) and response.get("chosen_opponent") is not None:
            chosen_opponent = str(response["chosen_opponent"]) or None
        elif isinstance(response, str) and response.strip():
            chosen_opponent = response.strip()

        if chosen_opponent is not None and chosen_opponent not in opponents:
            raise SemanticChoiceError(
                f"Illegal opponent {chosen_opponent!r} for {RUHAN_NAME}"
            )
        if chosen_opponent is None:
            chosen_opponent = choose_ruhan_opponent_at_random(
                context,
                actor,
                source_object_id=source_oid,
                turn_sequence=turn_seq,
                combat_index=combat_index,
            )

        intent = RuhanOfTheFomoriIntent(
            actor=actor,
            source_ref=source_ref,
            chosen_opponent=chosen_opponent,
            combat_index=combat_index,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(
            intents=(intent,),
            prepend_effects=(),
        )


P2_B4_60_CHOICE_HANDLERS = (
    RayOfCommandChoiceHandler(),
    RuhanOfTheFomoriChoiceHandler(),
)
