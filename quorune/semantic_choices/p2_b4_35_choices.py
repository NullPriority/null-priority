"""Stage B semantic choice handlers for P2 Batch 4 ``p2-sb-155``
(``p2-b4-35``).

1. ``WallOfStolenIdentityChoiceHandler`` — Prompts controller via optional
   ``ObjectChoice`` to pick any creature on the battlefield (non-targeting,
   CR 707.5) to enter as a copy of (with Wall subtype + defender + reflexive
   tap & untap-step lock), or auto-continues if declined / pre-supplied / no
   legal creatures exist.
2. ``GyrusEtbCountersChoiceHandler`` — Auto-continues with
   ``GyrusEtbCountersIntent`` adding +1/+1 counters equal to the mana spent
   to cast Gyrus (0 if put onto the battlefield without being cast).
3. ``GyrusAttackReanimateChoiceHandler`` — Prompts controller via optional
   ``ObjectChoice`` to pick a creature card with lesser power in their
   graveyard to exile and create a tapped attacking token copy of (exiled at
   end of combat), or auto-continues if declined / pre-supplied / no legal
   targets exist.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b4_35_runtime import (
    GYRUS_ATTACK_CAPABILITY,
    GYRUS_ATTACK_HANDLER_ID,
    GYRUS_ATTACK_OP,
    GYRUS_ETB_CAPABILITY,
    GYRUS_ETB_HANDLER_ID,
    GYRUS_ETB_OP,
    GYRUS_NAME,
    WALL_OF_STOLEN_IDENTITY_CAPABILITY,
    WALL_OF_STOLEN_IDENTITY_HANDLER_ID,
    WALL_OF_STOLEN_IDENTITY_NAME,
    WALL_OF_STOLEN_IDENTITY_OP,
    GyrusAttackReanimateIntent,
    GyrusEtbCountersIntent,
    WallOfStolenIdentityCloneIntent,
    _card_by_ref,
    _current_turn_sequence,
    legal_copy_targets_for_wall,
    legal_gyrus_graveyard_targets,
)
from .model import (
    AutoContinue,
    ObjectChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


def _extract_optional_ref(response: Any, field_name: str) -> str | None:
    if response is None:
        return None
    if isinstance(response, str):
        return response or None
    if isinstance(response, (list, tuple)):
        for item in response:
            if item is not None and str(item):
                return str(item)
        return None
    if isinstance(response, Mapping):
        for key in (
            field_name,
            "selected_refs",
            "target_refs",
            "refs",
            "chosen_ref",
            "target_ref",
            "object_ref",
            "selected_ref",
        ):
            if key in response:
                return _extract_optional_ref(response[key], field_name)
        if response.get("decline") is True or response.get("skip") is True:
            return None
        return None
    raise SemanticChoiceError(f"Unsupported choice response: {type(response).__name__}")


def _resolve_mana_spent(effect: Mapping[str, Any], context: Any) -> int:
    for key in ("mana_spent_to_cast", "mana_spent", "total_mana_spent"):
        raw = effect.get(key)
        if raw is not None:
            return max(0, int(raw))
    if "x_value" in effect and effect["x_value"] is not None:
        return max(0, 3 + int(effect["x_value"]))
    source_ref = str(effect.get("_source_ref") or "")
    card = _card_by_ref(context, source_ref)
    if card is not None:
        anns = getattr(card, "annotations", None)
        if isinstance(anns, Mapping):
            for key in ("mana_spent_to_cast", "mana_spent", "total_mana_spent"):
                if key in anns and anns[key] is not None:
                    return max(0, int(anns[key]))
    return 0


# ---------------------------------------------------------------------------
# 1. Wall of Stolen Identity — optional clone + reflexive tap & untap lock
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class WallOfStolenIdentityChoiceHandler:
    operation: str = WALL_OF_STOLEN_IDENTITY_OP
    handler_id: str = WALL_OF_STOLEN_IDENTITY_HANDLER_ID
    schema_version: int = 1
    family: str = "replacement.copy_creature_with_wall_defender_and_lock"
    rule_references: tuple[str, ...] = (
        "400.7",
        "603.12",
        "614.1c",
        "614.12",
        "707.2",
        "707.5",
        "707.9b",
    )
    capability_dependencies: tuple[str, ...] = (WALL_OF_STOLEN_IDENTITY_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_35_version",
        "_actor",
        "_source_ref",
        "chosen_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "legal_refs",
    )
    mutation_path: tuple[str, ...] = ("cards.annotations", "players.stats")
    replay_fixture: str = "wall_of_stolen_identity_clone"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_155",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b4_35_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_35_version for Wall of Stolen Identity"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)

        # Pre-supplied choice or explicit decline skips prompt.
        if "chosen_ref" in effect:
            raw_chosen = effect.get("chosen_ref")
            chosen_ref = str(raw_chosen) if raw_chosen else None
            if chosen_ref is not None:
                legal = legal_copy_targets_for_wall(context, source_ref)
                if chosen_ref not in legal:
                    raise SemanticChoiceError(
                        f"Illegal copy target for {WALL_OF_STOLEN_IDENTITY_NAME}: {chosen_ref}"
                    )
            intent = WallOfStolenIdentityCloneIntent(
                actor=actor,
                source_ref=source_ref,
                chosen_ref=chosen_ref,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": WALL_OF_STOLEN_IDENTITY_OP,
                        "p2_b4_35_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "chosen_ref": chosen_ref,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="presupplied_choice",
                    prepend_effects=(),
                ),
            )

        legal = legal_copy_targets_for_wall(context, source_ref)
        if not legal:
            intent = WallOfStolenIdentityCloneIntent(
                actor=actor,
                source_ref=source_ref,
                chosen_ref=None,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": WALL_OF_STOLEN_IDENTITY_OP,
                        "p2_b4_35_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "chosen_ref": None,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="no_legal_creatures_on_battlefield",
                    prepend_effects=(),
                ),
            )

        choice = ObjectChoice(
            field_name="chosen_ref",
            legal_refs=legal,
            zones=("battlefield",),
            minimum=0,
            maximum=1,
            distinct=True,
        )
        request = SemanticChoiceRequest(
            prompt=(
                f"You may have {WALL_OF_STOLEN_IDENTITY_NAME} enter as a copy "
                "of a creature on the battlefield (as a Wall with defender)."
            ),
            choice=choice,
            public_context=FrozenMap(
                {
                    "card_name": WALL_OF_STOLEN_IDENTITY_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "legal_refs": legal,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": WALL_OF_STOLEN_IDENTITY_OP,
                    "p2_b4_35_version": 1,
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
        if effect.get("p2_b4_35_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_35_version for Wall of Stolen Identity"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        legal = legal_copy_targets_for_wall(context, source_ref)
        chosen_ref = _extract_optional_ref(response, "chosen_ref")
        if chosen_ref is not None and chosen_ref not in legal:
            raise SemanticChoiceError(
                f"Illegal copy target for {WALL_OF_STOLEN_IDENTITY_NAME}: {chosen_ref}"
            )
        turn_seq = _current_turn_sequence(context)
        intent = WallOfStolenIdentityCloneIntent(
            actor=actor,
            source_ref=source_ref,
            chosen_ref=chosen_ref,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(
            intents=(intent,),
            prepend_effects=(),
        )


# ---------------------------------------------------------------------------
# 2. Gyrus, Waker of Corpses — ETB +1/+1 counters equal to mana spent
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class GyrusEtbCountersChoiceHandler:
    operation: str = GYRUS_ETB_OP
    handler_id: str = GYRUS_ETB_HANDLER_ID
    schema_version: int = 1
    family: str = "replacement.etb_counters_mana_spent_to_cast"
    rule_references: tuple[str, ...] = ("107.3", "122.6", "614.1c", "614.12")
    capability_dependencies: tuple[str, ...] = (GYRUS_ETB_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_35_version",
        "_actor",
        "_source_ref",
        "mana_spent",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "mana_spent",
    )
    mutation_path: tuple[str, ...] = ("cards.counters", "players.stats")
    replay_fixture: str = "gyrus_etb_counters_mana_spent"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_155",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b4_35_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_35_version for Gyrus (ETB counters)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        mana_spent = _resolve_mana_spent(effect, context)
        turn_seq = _current_turn_sequence(context)
        intent = GyrusEtbCountersIntent(
            actor=actor,
            source_ref=source_ref,
            mana_spent=mana_spent,
            turn_sequence=turn_seq,
        )
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=FrozenMap(
                {
                    "op": GYRUS_ETB_OP,
                    "p2_b4_35_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                    "mana_spent": mana_spent,
                }
            ),
            preparation_intents=(intent,),
            auto_continue=AutoContinue(
                reason="deterministic_mana_spent_counters",
                prepend_effects=(),
            ),
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        _ = response
        if effect.get("p2_b4_35_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_35_version for Gyrus (ETB counters)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        mana_spent = _resolve_mana_spent(effect, context)
        turn_seq = _current_turn_sequence(context)
        intent = GyrusEtbCountersIntent(
            actor=actor,
            source_ref=source_ref,
            mana_spent=mana_spent,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(
            intents=(intent,),
            prepend_effects=(),
        )


# ---------------------------------------------------------------------------
# 3. Gyrus, Waker of Corpses — attack trigger exile graveyard + copy token
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class GyrusAttackReanimateChoiceHandler:
    operation: str = GYRUS_ATTACK_OP
    handler_id: str = GYRUS_ATTACK_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.attacks.exile_graveyard_creature_token_copy"
    rule_references: tuple[str, ...] = (
        "400.7",
        "508.4",
        "603.2",
        "603.7",
        "707.2",
    )
    capability_dependencies: tuple[str, ...] = (GYRUS_ATTACK_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_35_version",
        "_actor",
        "_source_ref",
        "target_ref",
        "defending_player",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "legal_refs",
        "defending_player",
    )
    mutation_path: tuple[str, ...] = (
        "players.zones.graveyard",
        "players.zones.exile",
        "players.zones.battlefield",
        "players.stats",
    )
    replay_fixture: str = "gyrus_attack_reanimate_token"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_155",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b4_35_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_35_version for Gyrus (attack reanimate)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        defending_player = (
            str(effect["defending_player"])
            if effect.get("defending_player")
            else None
        )
        turn_seq = _current_turn_sequence(context)

        if "target_ref" in effect:
            raw_target = effect.get("target_ref")
            target_ref = str(raw_target) if raw_target else None
            if target_ref is not None:
                legal = legal_gyrus_graveyard_targets(context, actor, source_ref)
                if target_ref not in legal:
                    raise SemanticChoiceError(
                        f"Illegal graveyard target for {GYRUS_NAME}: {target_ref}"
                    )
            intent = GyrusAttackReanimateIntent(
                actor=actor,
                source_ref=source_ref,
                target_ref=target_ref,
                defending_player=defending_player,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": GYRUS_ATTACK_OP,
                        "p2_b4_35_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "target_ref": target_ref,
                        "defending_player": defending_player,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="presupplied_choice",
                    prepend_effects=(),
                ),
            )

        legal = legal_gyrus_graveyard_targets(context, actor, source_ref)
        if not legal:
            intent = GyrusAttackReanimateIntent(
                actor=actor,
                source_ref=source_ref,
                target_ref=None,
                defending_player=defending_player,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": GYRUS_ATTACK_OP,
                        "p2_b4_35_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "target_ref": None,
                        "defending_player": defending_player,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="no_legal_graveyard_creature",
                    prepend_effects=(),
                ),
            )

        choice = ObjectChoice(
            field_name="target_ref",
            legal_refs=legal,
            zones=("graveyard",),
            minimum=0,
            maximum=1,
            distinct=True,
        )
        request = SemanticChoiceRequest(
            prompt=(
                f"You may exile target creature card with lesser power from "
                f"your graveyard for {GYRUS_NAME}."
            ),
            choice=choice,
            public_context=FrozenMap(
                {
                    "card_name": GYRUS_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "legal_refs": legal,
                    "defending_player": defending_player,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": GYRUS_ATTACK_OP,
                    "p2_b4_35_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                    "defending_player": defending_player,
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
        if effect.get("p2_b4_35_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_35_version for Gyrus (attack reanimate)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        defending_player = (
            str(effect["defending_player"])
            if effect.get("defending_player")
            else None
        )
        legal = legal_gyrus_graveyard_targets(context, actor, source_ref)
        target_ref = _extract_optional_ref(response, "target_ref")
        if target_ref is not None and target_ref not in legal:
            raise SemanticChoiceError(
                f"Illegal graveyard target for {GYRUS_NAME}: {target_ref}"
            )
        turn_seq = _current_turn_sequence(context)
        intent = GyrusAttackReanimateIntent(
            actor=actor,
            source_ref=source_ref,
            target_ref=target_ref,
            defending_player=defending_player,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(
            intents=(intent,),
            prepend_effects=(),
        )


P2_B4_35_CHOICE_HANDLERS = (
    WallOfStolenIdentityChoiceHandler(),
    GyrusEtbCountersChoiceHandler(),
    GyrusAttackReanimateChoiceHandler(),
)
