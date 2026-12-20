"""Stage B semantic choice handlers for P2 Batch 4 ``p2-sb-157``
(``p2-b4-37``).

1. ``PredictChoiceHandler`` — Prompts controller to choose a card name
   (CR 201.4) before target player mills 1 card and controller draws 2 (match)
   or 1 (otherwise).
2. ``ArahboEminenceChoiceHandler`` — Prompts controller via ``ObjectChoice``
   to pick another Cat creature they control on the battlefield for +3/+3 until
   end of turn, or auto-continues when Arahbo is not in command/battlefield or
   no legal Cat exists.
3. ``ArahboAttackChoiceHandler`` — Prompts controller via optional payment
   ``ScalarChoice`` to pay ``{1}{G}{W}`` for trample and +X/+X until end of
   turn (where X is the attacking Cat's power).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b4_37_runtime import (
    ARAHBO_ATTACK_CAPABILITY,
    ARAHBO_ATTACK_HANDLER_ID,
    ARAHBO_ATTACK_OP,
    ARAHBO_EMINENCE_CAPABILITY,
    ARAHBO_EMINENCE_HANDLER_ID,
    ARAHBO_EMINENCE_OP,
    ARAHBO_NAME,
    PREDICT_CAPABILITY,
    PREDICT_HANDLER_ID,
    PREDICT_NAME,
    PREDICT_OP,
    ArahboAttackIntent,
    ArahboEminenceIntent,
    PredictIntent,
    _current_turn_sequence,
    _player_in_game,
    arahbo_eminence_condition_met,
    can_pay_1gw,
    legal_cats_for_arahbo_eminence,
    legal_players_for_predict,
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
            "target_ref",
            "chosen_ref",
            "object_ref",
            "selected_ref",
        ):
            if key in response:
                return _extract_optional_ref(response[key], field_name)
        return None
    raise SemanticChoiceError(f"Unsupported choice response: {type(response).__name__}")


def _extract_chosen_name(response: Any) -> str:
    if isinstance(response, str):
        name = response.strip()
        if not name:
            raise SemanticChoiceError(f"{PREDICT_NAME} requires a nonempty card name")
        return name
    if isinstance(response, Mapping):
        for key in ("chosen_name", "card_name", "name", "value"):
            if key in response and response[key] is not None:
                return _extract_chosen_name(response[key])
    raise SemanticChoiceError(f"{PREDICT_NAME} requires a nonempty card name")


def _extract_pay_bool(response: Any) -> bool:
    if isinstance(response, bool):
        return response
    if isinstance(response, str):
        low = response.strip().lower()
        if low in ("pay", "yes", "true", "1"):
            return True
        if low in ("decline", "no", "false", "0", "skip"):
            return False
    if isinstance(response, Mapping):
        for key in ("pay_mana", "pay", "value", "choice"):
            if key in response:
                return _extract_pay_bool(response[key])
        if response.get("decline") is True or response.get("skip") is True:
            return False
    raise SemanticChoiceError(f"Unsupported payment response: {type(response).__name__}")


# ---------------------------------------------------------------------------
# 1. Predict — choose a card name, mill target player, conditional draw
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class PredictChoiceHandler:
    operation: str = PREDICT_OP
    handler_id: str = PREDICT_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.choose_name_mill_conditional_draw"
    rule_references: tuple[str, ...] = (
        "121.2",
        "201.4",
        "608.2b",
        "608.2c",
        "701.13",
    )
    capability_dependencies: tuple[str, ...] = (PREDICT_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_37_version",
        "_actor",
        "_source_ref",
        "target_player",
        "chosen_name",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "target_player",
        "legal_players",
    )
    mutation_path: tuple[str, ...] = (
        "players.zones.library",
        "players.zones.graveyard",
        "players.zones.hand",
        "players.stats",
    )
    replay_fixture: str = "predict_choose_name_mill_draw"

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b4_37_version") != 1:
            raise SemanticChoiceError(f"Unsupported p2_b4_37_version for {PREDICT_NAME}")
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)
        legal_players = legal_players_for_predict(context)
        target_player = str(effect.get("target_player") or "")
        if not target_player:
            target_player = actor if actor in legal_players else (legal_players[0] if legal_players else "")

        if "chosen_name" in effect and effect.get("chosen_name"):
            chosen_name = _extract_chosen_name(effect["chosen_name"])
            if not target_player or not _player_in_game(context, target_player):
                raise SemanticChoiceError(
                    f"Illegal target player for {PREDICT_NAME}: {target_player!r}"
                )
            intent = PredictIntent(
                actor=actor,
                source_ref=source_ref,
                target_player=target_player,
                chosen_name=chosen_name,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": PREDICT_OP,
                        "p2_b4_37_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "target_player": target_player,
                        "chosen_name": chosen_name,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="presupplied_card_name",
                    prepend_effects=(),
                ),
            )

        request = SemanticChoiceRequest(
            prompt=f"Choose a card name for {PREDICT_NAME}.",
            choice=ScalarChoice(
                field_name="chosen_name",
                value_type="string",
                nonempty=True,
            ),
            public_context=FrozenMap(
                {
                    "card_name": PREDICT_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "target_player": target_player,
                    "legal_players": legal_players,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": PREDICT_OP,
                    "p2_b4_37_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                    "target_player": target_player,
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
        if effect.get("p2_b4_37_version") != 1:
            raise SemanticChoiceError(f"Unsupported p2_b4_37_version for {PREDICT_NAME}")
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        target_player = str(effect.get("target_player") or "")
        if isinstance(response, Mapping) and response.get("target_player"):
            target_player = str(response["target_player"])
        if not target_player or not _player_in_game(context, target_player):
            raise SemanticChoiceError(
                f"Illegal target player for {PREDICT_NAME}: {target_player!r}"
            )
        chosen_name = _extract_chosen_name(response)
        turn_seq = _current_turn_sequence(context)
        intent = PredictIntent(
            actor=actor,
            source_ref=source_ref,
            target_player=target_player,
            chosen_name=chosen_name,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(
            intents=(intent,),
            prepend_effects=(),
        )


# ---------------------------------------------------------------------------
# 2. Arahbo, Roar of the World — Eminence beginning of combat +3/+3
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class ArahboEminenceChoiceHandler:
    operation: str = ARAHBO_EMINENCE_OP
    handler_id: str = ARAHBO_EMINENCE_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.eminence.begin_combat_cat_pump"
    rule_references: tuple[str, ...] = (
        "400.7",
        "507.1",
        "603.2",
        "603.4",
        "613.4c",
        "903.3",
    )
    capability_dependencies: tuple[str, ...] = (ARAHBO_EMINENCE_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_37_version",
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
    mutation_path: tuple[str, ...] = ("state.annotations", "players.stats")
    replay_fixture: str = "arahbo_eminence_begin_combat_pump"

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b4_37_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b4_37_version for {ARAHBO_NAME} (Eminence)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)

        if not arahbo_eminence_condition_met(context, source_ref):
            intent = ArahboEminenceIntent(
                actor=actor,
                source_ref=source_ref,
                target_ref=None,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": ARAHBO_EMINENCE_OP,
                        "p2_b4_37_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "target_ref": None,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="intervening_if_not_met",
                    prepend_effects=(),
                ),
            )

        legal = legal_cats_for_arahbo_eminence(context, actor, source_ref)
        if "target_ref" in effect:
            raw_target = effect.get("target_ref")
            target_ref = str(raw_target) if raw_target else None
            if target_ref is not None and target_ref not in legal:
                raise SemanticChoiceError(
                    f"Illegal Cat target for {ARAHBO_NAME} (Eminence): {target_ref}"
                )
            intent = ArahboEminenceIntent(
                actor=actor,
                source_ref=source_ref,
                target_ref=target_ref,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": ARAHBO_EMINENCE_OP,
                        "p2_b4_37_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "target_ref": target_ref,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="presupplied_target",
                    prepend_effects=(),
                ),
            )

        if not legal:
            intent = ArahboEminenceIntent(
                actor=actor,
                source_ref=source_ref,
                target_ref=None,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": ARAHBO_EMINENCE_OP,
                        "p2_b4_37_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "target_ref": None,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="no_legal_cat_targets",
                    prepend_effects=(),
                ),
            )

        request = SemanticChoiceRequest(
            prompt=(
                f"Choose another target Cat you control to get +3/+3 until end "
                f"of turn ({ARAHBO_NAME} Eminence)."
            ),
            choice=ObjectChoice(
                field_name="target_ref",
                legal_refs=legal,
                zones=("battlefield",),
                minimum=1,
                maximum=1,
                distinct=True,
            ),
            public_context=FrozenMap(
                {
                    "card_name": ARAHBO_NAME,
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
                    "op": ARAHBO_EMINENCE_OP,
                    "p2_b4_37_version": 1,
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
        if effect.get("p2_b4_37_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b4_37_version for {ARAHBO_NAME} (Eminence)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        legal = legal_cats_for_arahbo_eminence(context, actor, source_ref)
        target_ref = _extract_optional_ref(response, "target_ref")
        if target_ref is None or target_ref not in legal:
            raise SemanticChoiceError(
                f"Illegal Cat target for {ARAHBO_NAME} (Eminence): {target_ref}"
            )
        turn_seq = _current_turn_sequence(context)
        intent = ArahboEminenceIntent(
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
# 3. Arahbo, Roar of the World — attack trigger pay {1}{G}{W} for +X/+X trample
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class ArahboAttackChoiceHandler:
    operation: str = ARAHBO_ATTACK_OP
    handler_id: str = ARAHBO_ATTACK_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.attacks.pay_double_power_and_trample"
    rule_references: tuple[str, ...] = (
        "400.7",
        "603.2",
        "603.12",
        "608.2h",
        "613.1f",
        "613.4c",
        "702.19",
    )
    capability_dependencies: tuple[str, ...] = (ARAHBO_ATTACK_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_37_version",
        "_actor",
        "_source_ref",
        "attacker_ref",
        "pay_mana",
        "mana_already_paid",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "attacker_ref",
        "cost",
        "can_pay",
    )
    mutation_path: tuple[str, ...] = (
        "players.mana_pool",
        "state.annotations",
        "players.stats",
    )
    replay_fixture: str = "arahbo_attack_pay_double_power_trample"

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b4_37_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b4_37_version for {ARAHBO_NAME} (attack)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        attacker_ref = str(effect.get("attacker_ref") or "")
        mana_already_paid = bool(effect.get("mana_already_paid", False))
        turn_seq = _current_turn_sequence(context)

        if "pay_mana" in effect:
            pay_mana = bool(effect.get("pay_mana"))
            intent = ArahboAttackIntent(
                actor=actor,
                source_ref=source_ref,
                attacker_ref=attacker_ref,
                pay_mana=pay_mana,
                mana_already_paid=mana_already_paid,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": ARAHBO_ATTACK_OP,
                        "p2_b4_37_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "attacker_ref": attacker_ref,
                        "pay_mana": pay_mana,
                        "mana_already_paid": mana_already_paid,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="presupplied_payment_choice",
                    prepend_effects=(),
                ),
            )

        affordable = mana_already_paid or can_pay_1gw(context, actor)
        if not affordable:
            intent = ArahboAttackIntent(
                actor=actor,
                source_ref=source_ref,
                attacker_ref=attacker_ref,
                pay_mana=False,
                mana_already_paid=False,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": ARAHBO_ATTACK_OP,
                        "p2_b4_37_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "attacker_ref": attacker_ref,
                        "pay_mana": False,
                        "mana_already_paid": False,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="cannot_pay_1gw",
                    prepend_effects=(),
                ),
            )

        request = SemanticChoiceRequest(
            prompt=(
                f"You may pay {{1}}{{G}}{{W}} for {ARAHBO_NAME} to give "
                f"{attacker_ref} trample and +X/+X until end of turn."
            ),
            choice=ScalarChoice(
                field_name="pay_mana",
                legal_values=(True, False),
            ),
            public_context=FrozenMap(
                {
                    "card_name": ARAHBO_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "attacker_ref": attacker_ref,
                    "cost": "{1}{G}{W}",
                    "can_pay": affordable,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": ARAHBO_ATTACK_OP,
                    "p2_b4_37_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                    "attacker_ref": attacker_ref,
                    "mana_already_paid": mana_already_paid,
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
        if effect.get("p2_b4_37_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b4_37_version for {ARAHBO_NAME} (attack)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        attacker_ref = str(effect.get("attacker_ref") or "")
        mana_already_paid = bool(effect.get("mana_already_paid", False))
        pay_mana = _extract_pay_bool(response)
        turn_seq = _current_turn_sequence(context)
        intent = ArahboAttackIntent(
            actor=actor,
            source_ref=source_ref,
            attacker_ref=attacker_ref,
            pay_mana=pay_mana,
            mana_already_paid=mana_already_paid,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(
            intents=(intent,),
            prepend_effects=(),
        )


P2_B4_37_CHOICE_HANDLERS = (
    PredictChoiceHandler(),
    ArahboEminenceChoiceHandler(),
    ArahboAttackChoiceHandler(),
)
