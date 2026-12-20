"""Stage B semantic choice handlers for P2 Batch 5 ``p2-sb-191``
(``p2-b5-11``).

1. ``ShadowOfTheEnemyChoiceHandler`` — Selects one target player (any active
   player respecting shroud/hexproof/protection), then emits
   ``ShadowOfTheEnemyIntent`` to exile all creature cards from that player's
   graveyard and record CR 400.7 cast-with-any-mana permissions.
2. ``GalionElvenkingsButlerChoiceHandler`` — Optionally selects up to one other
   target creature controlled by the same player (respecting shroud/protection),
   then emits ``GalionElvenkingsButlerIntent`` to set its base P/T to Galion's
   current effective P/T until end of turn (Layer 7b).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b5_11_runtime import (
    GALION_CAPABILITY,
    GALION_HANDLER_ID,
    GALION_NAME,
    GALION_OP,
    SHADOW_OF_THE_ENEMY_CAPABILITY,
    SHADOW_OF_THE_ENEMY_HANDLER_ID,
    SHADOW_OF_THE_ENEMY_NAME,
    SHADOW_OF_THE_ENEMY_OP,
    GalionElvenkingsButlerIntent,
    ShadowOfTheEnemyIntent,
    _current_turn_sequence,
    legal_galion_targets,
    legal_shadow_of_the_enemy_targets,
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
        if response.get("decline") is True or response.get("skip") is True:
            return ""
        for key in (field_name, "target_ref", "selected_ref", "chosen_ref", "ref"):
            if key in response:
                return _extract_single_ref(response[key], field_name)
        for key in ("target_refs", "selected_refs", "chosen_refs", "refs"):
            if key in response:
                return _extract_single_ref(response[key], field_name)
        return ""
    raise SemanticChoiceError(
        f"Unsupported choice response: {type(response).__name__}"
    )


def _extract_single_player(response: Any, field_name: str = "target_player") -> str:
    if response is None:
        return ""
    if isinstance(response, str):
        return response.strip()
    if isinstance(response, (list, tuple)):
        for item in response:
            val = _extract_single_player(item, field_name)
            if val:
                return val
        return ""
    if isinstance(response, Mapping):
        if response.get("decline") is True or response.get("skip") is True:
            return ""
        for key in (
            field_name,
            "target_player",
            "player",
            "seat",
            "chosen_player",
            "selected_player",
        ):
            if key in response:
                return _extract_single_player(response[key], field_name)
        return ""
    raise SemanticChoiceError(
        f"Unsupported choice response: {type(response).__name__}"
    )


# ---------------------------------------------------------------------------
# 1. Shadow of the Enemy
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class ShadowOfTheEnemyChoiceHandler:
    operation: str = SHADOW_OF_THE_ENEMY_OP
    handler_id: str = SHADOW_OF_THE_ENEMY_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.exile_graveyard_creatures_cast_any_mana"
    face_names: frozenset[str] = frozenset({SHADOW_OF_THE_ENEMY_NAME})
    rule_references: tuple[str, ...] = (
        "106.1",
        "115.1",
        "115.4",
        "400.7",
        "404.1",
        "406.1",
        "601.2",
        "601.2f",
        "608.2b",
    )
    capability_dependencies: tuple[str, ...] = (SHADOW_OF_THE_ENEMY_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_11_version",
        "_actor",
        "_source_ref",
        "target_player",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "legal_players",
    )
    mutation_path: tuple[str, ...] = (
        "cards.zone",
        "cards.annotations",
        "players.stats",
    )
    replay_fixture: str = "shadow_of_the_enemy_exile_and_cast"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_191",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b5_11_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b5_11_version for Shadow of the Enemy"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)
        legal_players = legal_shadow_of_the_enemy_targets(context, actor)

        if "target_player" in effect and effect.get("target_player"):
            preset = str(effect["target_player"])
            if preset not in legal_players:
                raise SemanticChoiceError(
                    f"Illegal target player for {SHADOW_OF_THE_ENEMY_NAME}: {preset}"
                )
            intent = ShadowOfTheEnemyIntent(
                actor=actor,
                source_ref=source_ref,
                target_player=preset,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": SHADOW_OF_THE_ENEMY_OP,
                        "p2_b5_11_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "target_player": preset,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="preset_target_player_bound",
                    prepend_effects=(),
                ),
            )

        if not legal_players:
            intent = ShadowOfTheEnemyIntent(
                actor=actor,
                source_ref=source_ref,
                target_player="",
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": SHADOW_OF_THE_ENEMY_OP,
                        "p2_b5_11_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "target_player": "",
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="no_legal_target_players",
                    prepend_effects=(),
                ),
            )

        choice = ScalarChoice(
            field_name="target_player",
            legal_values=legal_players,
            value_type="string",
            nonempty=True,
        )
        request = SemanticChoiceRequest(
            prompt=f"Choose target player for {SHADOW_OF_THE_ENEMY_NAME}.",
            choice=choice,
            public_context=FrozenMap(
                {
                    "card_name": SHADOW_OF_THE_ENEMY_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "legal_players": legal_players,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": SHADOW_OF_THE_ENEMY_OP,
                    "p2_b5_11_version": 1,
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
        if effect.get("p2_b5_11_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b5_11_version for Shadow of the Enemy"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)
        legal_players = legal_shadow_of_the_enemy_targets(context, actor)

        target_player = ""
        if "target_player" in effect and effect.get("target_player"):
            target_player = str(effect["target_player"])
        elif response is not None:
            target_player = _extract_single_player(response, "target_player")

        if target_player and target_player not in legal_players:
            raise SemanticChoiceError(
                f"Illegal target player for {SHADOW_OF_THE_ENEMY_NAME}: {target_player}"
            )

        intent = ShadowOfTheEnemyIntent(
            actor=actor,
            source_ref=source_ref,
            target_player=target_player,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(
            intents=(intent,),
            prepend_effects=(),
        )


# ---------------------------------------------------------------------------
# 2. Galion, Elvenking's Butler
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class GalionElvenkingsButlerChoiceHandler:
    operation: str = GALION_OP
    handler_id: str = GALION_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.attacks_set_other_creature_base_pt"
    face_names: frozenset[str] = frozenset({GALION_NAME})
    rule_references: tuple[str, ...] = (
        "115.1",
        "508.1",
        "514.2",
        "603.2",
        "608.2b",
        "608.2h",
        "611.2a",
        "613.4b",
    )
    capability_dependencies: tuple[str, ...] = (GALION_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_11_version",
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
        "cards.annotations",
        "players.stats",
    )
    replay_fixture: str = "galion_elvenkings_butler_base_pt"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_191",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b5_11_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b5_11_version for Galion, Elvenking's Butler"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)
        legal_refs = legal_galion_targets(context, actor, source_ref)

        if "target_ref" in effect and effect.get("target_ref") is not None:
            preset = str(effect.get("target_ref") or "")
            if preset and preset not in legal_refs:
                raise SemanticChoiceError(
                    f"Illegal target for {GALION_NAME}: {preset}"
                )
            intent = GalionElvenkingsButlerIntent(
                actor=actor,
                source_ref=source_ref,
                target_ref=preset,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": GALION_OP,
                        "p2_b5_11_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "target_ref": preset,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="preset_target_bound" if preset else "optional_target_declined",
                    prepend_effects=(),
                ),
            )

        if not legal_refs:
            intent = GalionElvenkingsButlerIntent(
                actor=actor,
                source_ref=source_ref,
                target_ref="",
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": GALION_OP,
                        "p2_b5_11_version": 1,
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
            minimum=0,
            maximum=1,
            distinct=True,
        )
        request = SemanticChoiceRequest(
            prompt=f"Choose up to one other target creature you control for {GALION_NAME}.",
            choice=choice,
            public_context=FrozenMap(
                {
                    "card_name": GALION_NAME,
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
                    "op": GALION_OP,
                    "p2_b5_11_version": 1,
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
        if effect.get("p2_b5_11_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b5_11_version for Galion, Elvenking's Butler"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)
        legal_refs = legal_galion_targets(context, actor, source_ref)

        target_ref = ""
        if "target_ref" in effect and effect.get("target_ref"):
            target_ref = str(effect["target_ref"])
        elif response is not None:
            target_ref = _extract_single_ref(response, "target_ref")

        if target_ref and target_ref not in legal_refs:
            raise SemanticChoiceError(
                f"Illegal target for {GALION_NAME}: {target_ref}"
            )

        intent = GalionElvenkingsButlerIntent(
            actor=actor,
            source_ref=source_ref,
            target_ref=target_ref,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(
            intents=(intent,),
            prepend_effects=(),
        )


P2_B5_11_CHOICE_HANDLERS = (
    ShadowOfTheEnemyChoiceHandler(),
    GalionElvenkingsButlerChoiceHandler(),
)
