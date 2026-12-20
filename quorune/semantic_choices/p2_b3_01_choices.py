"""Stage B semantic choice handlers for P2 Batch 3 ``p2-sb-61``
(``p2-b3-01``).

1. ``TheRaniMarkTokenChoiceHandler`` — When The Rani enters or attacks,
   controller chooses another target creature on the battlefield. Creates a red
   Aura enchantment token named Mark of the Rani attached to it, giving +2/+2
   and goading it. Auto-continues if no other creature exists.
2. ``TheRaniInvestigateChoiceHandler`` — When a goaded creature deals combat
   damage to an opponent of The Rani's controller, auto-continues to
   investigate (create a Clue token).
3. ``TheSeventhDoctorAttackChoiceHandler`` — Multi-step choice handler:
   - Phase ``"choose_card"``: Controller secretly chooses a card in their hand
     (private; never leaked into ``public_context``).
   - Phase ``"guess"``: Defending player guesses whether that card's mana value
     is strictly greater (``"greater"``) or not greater (``"not_greater"``)
     than the number of artifacts controller controls.
   - Phase ``"cast_offer"``: If defending player guessed wrong, controller may
     cast the chosen card without paying its mana cost. If they don't cast a
     spell this way (or defending player guessed right), controller
     investigates (creates a Clue token).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from ..replacement.immutable import FrozenMap
from ..semantic_runtime.intents import RecordChoiceIntent
from ..semantic_runtime.p2_b3_01_runtime import (
    P2B301InvestigateIntent,
    THE_RANI_INVESTIGATE_DEPS,
    THE_RANI_INVESTIGATE_EVENT,
    THE_RANI_INVESTIGATE_HANDLER_ID,
    THE_RANI_INVESTIGATE_OP,
    THE_RANI_MARK_DEPS,
    THE_RANI_MARK_HANDLER_ID,
    THE_RANI_MARK_OP,
    THE_RANI_NAME,
    THE_SEVENTH_DOCTOR_DEPS,
    THE_SEVENTH_DOCTOR_GUESS_VALUES,
    THE_SEVENTH_DOCTOR_HANDLER_ID,
    THE_SEVENTH_DOCTOR_INVESTIGATE_EVENT,
    THE_SEVENTH_DOCTOR_NAME,
    THE_SEVENTH_DOCTOR_OP,
    THE_SEVENTH_DOCTOR_REVEAL_EVENT,
    TheRaniMarkTokenIntent,
    TheSeventhDoctorCastIntent,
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


# ---------------------------------------------------------------------------
# Row helpers
# ---------------------------------------------------------------------------

def _row_has_type(row: Any, expected: str) -> bool:
    raw_types = getattr(row, "types", None)
    if raw_types and any(str(t).casefold() == expected for t in raw_types):
        return True
    type_line = str(getattr(row, "type_line", "") or "")
    if type_line:
        types, _, _ = type_parts(type_line)
        return any(str(t).casefold() == expected for t in types)
    return False


def _row_mana_value(row: Any) -> int:
    for attr in ("mana_value", "cmc"):
        val = getattr(row, attr, None)
        if val is not None:
            try:
                return int(val)
            except (TypeError, ValueError):
                pass
    return 0


def _other_battlefield_creatures(query: Any, source_object_id: str) -> FrozenMap:
    rows: dict[str, str] = {}
    for row in query.objects(zones=("battlefield",)):
        if getattr(row, "object_id", None) == source_object_id:
            continue
        if _row_has_type(row, "creature"):
            rows[row.ref] = row.logical_object_id
    return FrozenMap(rows)


def _hand_cards(query: Any, player: str) -> FrozenMap:
    rows: dict[str, str] = {}
    for row in query.objects(zones=("hand",), owner=player):
        if row.owner != player:
            continue
        rows[row.ref] = row.logical_object_id
    return FrozenMap(rows)


def _artifact_count(query: Any, controller: str) -> int:
    count = 0
    for row in query.objects(zones=("battlefield",)):
        if getattr(row, "controller", None) != controller:
            continue
        if _row_has_type(row, "artifact"):
            count += 1
    return count


def _find_hand_row(query: Any, player: str, card_ref: str) -> Any | None:
    for row in query.objects(zones=("hand",), owner=player):
        if row.owner == player and row.ref == card_ref:
            return row
    return None


def _row_is_land(row: Any) -> bool:
    return _row_has_type(row, "land")


def _extract_selected_ref(response: Mapping[str, Any], field_name: str) -> str | None:
    val = response.get(field_name)
    if isinstance(val, str) and val:
        return val
    if isinstance(val, (list, tuple)) and len(val) == 1 and isinstance(val[0], str):
        return val[0]
    return None


# ---------------------------------------------------------------------------
# 1. The Rani — ETB / attack create Mark of the Rani Aura token
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class TheRaniMarkTokenChoiceHandler:
    operation: str = THE_RANI_MARK_OP
    handler_id: str = THE_RANI_MARK_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("303.4", "603.2", "701.6", "701.38")
    capability_dependencies: tuple[str, ...] = THE_RANI_MARK_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b3_01_version",
        "player",
        "_stack_ref",
        "_source_object_id",
        "_candidates",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "prompt",
        "legal_actions.choice_schema.legal_refs",
    )
    mutation_path: tuple[str, ...] = ("TheRaniMarkTokenIntent",)
    replay_fixture: str = "the-rani-mark-token"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_61",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b3_01_version") != 1:
            raise SemanticChoiceError("The Rani mark token effect version is invalid")
        player = effect.get("player")
        stack_ref = effect.get("_stack_ref")
        source_object_id = str(effect.get("_source_object_id") or "")
        if type(player) is not str or type(stack_ref) is not str:
            raise SemanticChoiceError("The Rani mark token effect is malformed")

        candidates = _other_battlefield_creatures(context.query, source_object_id)
        if not candidates:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                auto_continue=AutoContinue(
                    reason="No other creatures on the battlefield for Mark of the Rani.",
                ),
            )

        legal_refs = tuple(sorted(candidates))
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    f"{THE_RANI_NAME} — Choose another target creature to attach "
                    "a Mark of the Rani Aura token (+2/+2 and goaded) to."
                ),
                choice=ObjectChoice(
                    "target",
                    legal_refs,
                    ("battlefield",),
                    minimum=1,
                    maximum=1,
                    optional=False,
                ),
                public_context=FrozenMap({"source": THE_RANI_NAME}),
            ),
            continuation_effect=FrozenMap(
                {
                    **dict(effect),
                    "_candidates": candidates,
                }
            ),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        effect = continuation.effect
        player = effect.get("player")
        stack_ref = effect.get("_stack_ref")
        candidates = effect.get("_candidates")
        if (
            effect.get("p2_b3_01_version") != 1
            or type(player) is not str
            or type(stack_ref) is not str
            or not isinstance(candidates, Mapping)
        ):
            raise SemanticChoiceError("The Rani mark token continuation is malformed")

        if response.get("action", "choose") != "choose":
            raise SemanticChoiceError("The Rani mark token requires choosing a target creature")
        target_ref = _extract_selected_ref(response, "target")
        if target_ref is None or target_ref not in candidates:
            raise SemanticChoiceError(
                f"Selected target {target_ref!r} is not another legal battlefield creature"
            )
        expected_logical = str(candidates[target_ref])
        intent = TheRaniMarkTokenIntent(
            actor=player,
            stack_ref=stack_ref,
            target_ref=target_ref,
            expected_logical_object_id=expected_logical,
        )
        return SemanticChoiceCompletion(intents=(intent,))


# ---------------------------------------------------------------------------
# 2. The Rani — goaded creature combat damage to opponent -> investigate
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class TheRaniInvestigateChoiceHandler:
    operation: str = THE_RANI_INVESTIGATE_OP
    handler_id: str = THE_RANI_INVESTIGATE_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("603.2", "701.35", "701.38")
    capability_dependencies: tuple[str, ...] = THE_RANI_INVESTIGATE_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b3_01_version",
        "player",
        "_stack_ref",
        "_should_investigate",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ()
    mutation_path: tuple[str, ...] = ("P2B301InvestigateIntent",)
    replay_fixture: str = "the-rani-investigate"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_61",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b3_01_version") != 1:
            raise SemanticChoiceError("The Rani investigate effect version is invalid")
        player = effect.get("player")
        stack_ref = effect.get("_stack_ref")
        should_investigate = effect.get("_should_investigate") is True
        if type(player) is not str or type(stack_ref) is not str:
            raise SemanticChoiceError("The Rani investigate effect is malformed")
        if not should_investigate:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                auto_continue=AutoContinue(
                    reason="Combat damage was not dealt by a goaded creature to an opponent.",
                ),
            )
        intent = P2B301InvestigateIntent(
            actor=player,
            stack_ref=stack_ref,
            event_code=THE_RANI_INVESTIGATE_EVENT,
            reason=f"{THE_RANI_NAME} — investigate after goaded creature dealt combat damage",
        )
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=FrozenMap(dict(effect)),
            preparation_intents=(intent,),
            auto_continue=AutoContinue(
                reason=f"{THE_RANI_NAME} triggers investigate.",
            ),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        raise SemanticChoiceError("The Rani investigate handler auto-continues and accepts no choice")


# ---------------------------------------------------------------------------
# 3. The Seventh Doctor — secret hand pick, defender guesses MV > artifacts
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class TheSeventhDoctorAttackChoiceHandler:
    operation: str = THE_SEVENTH_DOCTOR_OP
    handler_id: str = THE_SEVENTH_DOCTOR_HANDLER_ID
    schema_version: int = 1
    requires_round_responder: bool = True
    rule_references: tuple[str, ...] = ("118.9", "508.1", "603.2", "608.2c", "701.35")
    capability_dependencies: tuple[str, ...] = THE_SEVENTH_DOCTOR_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b3_01_version",
        "player",
        "_controller",
        "_defender",
        "_stack_ref",
        "_phase",
        "_candidates",
        "_hand_mana_values",
        "_hand_names",
        "_hand_is_land",
        "_chosen_ref",
        "_chosen_logical",
        "_chosen_name",
        "_chosen_mv",
        "_chosen_is_land",
        "_artifact_count",
        "_guess",
        "_guessed_wrong",
    )
    private_data: tuple[str, ...] = (
        "_hand_mana_values",
        "_hand_names",
        "_hand_is_land",
        "_chosen_ref",
        "_chosen_logical",
        "_chosen_name",
        "_chosen_mv",
        "_chosen_is_land",
    )
    projected_fields: tuple[str, ...] = (
        "prompt",
        "phase",
        "chooser",
        "artifact_count",
        "legal_actions.choice_schema",
    )
    mutation_path: tuple[str, ...] = (
        "RecordChoiceIntent(guess_revealed)",
        "TheSeventhDoctorCastIntent",
        "P2B301InvestigateIntent",
    )
    replay_fixture: str = "the-seventh-doctor-attack"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_61",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b3_01_version") != 1:
            raise SemanticChoiceError("The Seventh Doctor effect version is invalid")
        controller = effect.get("_controller")
        defender = effect.get("_defender")
        stack_ref = effect.get("_stack_ref")
        phase = effect.get("_phase", "choose_card")
        if (
            type(controller) is not str
            or type(defender) is not str
            or type(stack_ref) is not str
            or type(phase) is not str
        ):
            raise SemanticChoiceError("The Seventh Doctor effect is malformed")

        if phase == "choose_card":
            hand = _hand_cards(context.query, controller)
            if not hand:
                investigate = P2B301InvestigateIntent(
                    actor=controller,
                    stack_ref=stack_ref,
                    event_code=THE_SEVENTH_DOCTOR_INVESTIGATE_EVENT,
                    reason=f"{THE_SEVENTH_DOCTOR_NAME} — hand is empty, investigate",
                )
                return SemanticChoicePreparation(
                    request=None,
                    continuation_effect=FrozenMap(dict(effect)),
                    preparation_intents=(investigate,),
                    auto_continue=AutoContinue(
                        reason="Controller's hand is empty; investigating instead.",
                    ),
                )
            legal_refs = tuple(sorted(hand))
            return SemanticChoicePreparation(
                request=SemanticChoiceRequest(
                    prompt=(
                        f"{THE_SEVENTH_DOCTOR_NAME} — Secretly choose a card in your hand "
                        f"for {defender} to guess whether its mana value is greater than "
                        "the number of artifacts you control."
                    ),
                    choice=ObjectChoice(
                        "card",
                        legal_refs,
                        ("hand",),
                        minimum=1,
                        maximum=1,
                        optional=False,
                    ),
                    public_context=FrozenMap(
                        {
                            "phase": "choose_card",
                            "chooser": controller,
                        }
                    ),
                ),
                continuation_effect=FrozenMap(
                    {
                        **dict(effect),
                        "player": controller,
                        "_phase": "choose_card",
                        "_candidates": hand,
                    }
                ),
            )

        if phase == "guess":
            artifact_count = _artifact_count(context.query, controller)
            # Privacy: do NOT include chosen card ref, name, or mana value in public_context!
            return SemanticChoicePreparation(
                request=SemanticChoiceRequest(
                    prompt=(
                        f"{THE_SEVENTH_DOCTOR_NAME} — Guess whether the chosen card's "
                        f"mana value is greater than the number of artifacts {controller} "
                        f"controls ({artifact_count})."
                    ),
                    choice=ScalarChoice(
                        field_name="guess",
                        legal_values=THE_SEVENTH_DOCTOR_GUESS_VALUES,
                        value_type="string",
                        nonempty=True,
                    ),
                    public_context=FrozenMap(
                        {
                            "phase": "guess",
                            "chooser": defender,
                            "artifact_count": artifact_count,
                        }
                    ),
                ),
                continuation_effect=FrozenMap(
                    {
                        **dict(effect),
                        "player": defender,
                        "_phase": "guess",
                        "_artifact_count": artifact_count,
                    }
                ),
            )

        if phase == "cast_offer":
            chosen_name = str(effect.get("_chosen_name") or "the chosen card")
            return SemanticChoicePreparation(
                request=SemanticChoiceRequest(
                    prompt=(
                        f"{THE_SEVENTH_DOCTOR_NAME} — {defender} guessed wrong! "
                        f"You may cast {chosen_name} without paying its mana cost. "
                        "If you don't cast a spell this way, investigate."
                    ),
                    choice=ScalarChoice(
                        field_name="decision",
                        legal_values=("cast", "decline"),
                        value_type="string",
                        nonempty=True,
                    ),
                    public_context=FrozenMap(
                        {
                            "phase": "cast_offer",
                            "chooser": controller,
                            "chosen_name": chosen_name,
                        }
                    ),
                ),
                continuation_effect=FrozenMap(
                    {
                        **dict(effect),
                        "player": controller,
                        "_phase": "cast_offer",
                    }
                ),
            )

        raise SemanticChoiceError(f"Unknown The Seventh Doctor phase: {phase!r}")

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        effect = continuation.effect
        if effect.get("p2_b3_01_version") != 1:
            raise SemanticChoiceError("The Seventh Doctor continuation version is invalid")
        controller = effect.get("_controller")
        defender = effect.get("_defender")
        stack_ref = effect.get("_stack_ref")
        phase = effect.get("_phase")
        if (
            type(controller) is not str
            or type(defender) is not str
            or type(stack_ref) is not str
            or type(phase) is not str
        ):
            raise SemanticChoiceError("The Seventh Doctor continuation is malformed")

        if phase == "choose_card":
            candidates = effect.get("_candidates")
            if not isinstance(candidates, Mapping):
                raise SemanticChoiceError("The Seventh Doctor hand candidates missing")
            if response.get("action", "choose") != "choose":
                raise SemanticChoiceError("Controller must choose a card in hand")
            chosen_ref = _extract_selected_ref(response, "card")
            if chosen_ref is None or chosen_ref not in candidates:
                raise SemanticChoiceError(f"Selected card {chosen_ref!r} is not in hand")
            row = _find_hand_row(query, controller, chosen_ref)
            if row is None:
                raise SemanticChoiceError(f"Chosen card {chosen_ref!r} is no longer in hand")
            hand_mvs = effect.get("_hand_mana_values")
            hand_names = effect.get("_hand_names")
            hand_is_land = effect.get("_hand_is_land")
            if isinstance(hand_mvs, Mapping) and chosen_ref in hand_mvs:
                chosen_mv = int(hand_mvs[chosen_ref])
            else:
                chosen_mv = _row_mana_value(row)
            if isinstance(hand_names, Mapping) and chosen_ref in hand_names:
                chosen_name = str(hand_names[chosen_ref])
            else:
                chosen_name = str(getattr(row, "printed_name", None) or getattr(row, "name", None) or chosen_ref)
            if isinstance(hand_is_land, Mapping) and chosen_ref in hand_is_land:
                chosen_is_land = bool(hand_is_land[chosen_ref])
            else:
                chosen_is_land = _row_is_land(row)
            next_effect = FrozenMap(
                {
                    "op": THE_SEVENTH_DOCTOR_OP,
                    "p2_b3_01_version": 1,
                    "player": defender,
                    "_controller": controller,
                    "_defender": defender,
                    "_stack_ref": stack_ref,
                    "_phase": "guess",
                    "_chosen_ref": chosen_ref,
                    "_chosen_logical": str(candidates[chosen_ref]),
                    "_chosen_name": chosen_name,
                    "_chosen_mv": chosen_mv,
                    "_chosen_is_land": chosen_is_land,
                }
            )
            return SemanticChoiceCompletion(prepend_effects=(next_effect,))

        if phase == "guess":
            if response.get("action", "choose") != "choose":
                raise SemanticChoiceError("Defending player must guess 'greater' or 'not_greater'")
            guess = response.get("guess")
            if type(guess) is not str or guess not in THE_SEVENTH_DOCTOR_GUESS_VALUES:
                raise SemanticChoiceError(
                    f"Guess must be 'greater' or 'not_greater' (got {guess!r})"
                )
            chosen_ref = str(effect.get("_chosen_ref") or "")
            chosen_logical = str(effect.get("_chosen_logical") or "")
            chosen_name = str(effect.get("_chosen_name") or chosen_ref)
            chosen_mv = int(effect.get("_chosen_mv", 0))
            artifact_count = _artifact_count(query, controller)
            actual_greater = chosen_mv > artifact_count
            guessed_greater = guess == "greater"
            guessed_wrong = actual_greater != guessed_greater

            reveal = RecordChoiceIntent(
                actor=controller,
                event_code=THE_SEVENTH_DOCTOR_REVEAL_EVENT,
                message=(
                    f"{controller} reveals {chosen_name} (mana value {chosen_mv}); "
                    f"{controller} controls {artifact_count} artifact(s). "
                    f"{defender} guessed {guess} ({'wrong' if guessed_wrong else 'correct'})."
                ),
                details=FrozenMap(
                    {
                        "controller": controller,
                        "defender": defender,
                        "card_ref": chosen_ref,
                        "card_name": chosen_name,
                        "mana_value": chosen_mv,
                        "artifact_count": artifact_count,
                        "guess": guess,
                        "actual_greater": actual_greater,
                        "guessed_wrong": guessed_wrong,
                    }
                ),
                changed_object_refs=(chosen_ref,) if chosen_ref else (),
                changed_players=(controller, defender),
            )

            # Note: during defender's guess phase, the read-only query is scoped
            # to the defending player and cannot inspect controller's hidden hand.
            # Use the server-side snapshotted _chosen_is_land flag; the cast
            # executor re-validates live zone/logical_object_id/castability.
            is_castable = bool(chosen_ref and chosen_logical) and not bool(
                effect.get("_chosen_is_land", False)
            )

            if guessed_wrong and is_castable:
                next_effect = FrozenMap(
                    {
                        "op": THE_SEVENTH_DOCTOR_OP,
                        "p2_b3_01_version": 1,
                        "player": controller,
                        "_controller": controller,
                        "_defender": defender,
                        "_stack_ref": stack_ref,
                        "_phase": "cast_offer",
                        "_chosen_ref": chosen_ref,
                        "_chosen_logical": chosen_logical,
                        "_chosen_name": chosen_name,
                        "_chosen_mv": chosen_mv,
                        "_artifact_count": artifact_count,
                        "_guess": guess,
                        "_guessed_wrong": True,
                    }
                )
                return SemanticChoiceCompletion(
                    intents=(reveal,),
                    prepend_effects=(next_effect,),
                )

            investigate = P2B301InvestigateIntent(
                actor=controller,
                stack_ref=stack_ref,
                event_code=THE_SEVENTH_DOCTOR_INVESTIGATE_EVENT,
                reason=(
                    f"{THE_SEVENTH_DOCTOR_NAME} — investigate "
                    f"({'land not castable' if guessed_wrong else 'defender guessed right'})"
                ),
            )
            return SemanticChoiceCompletion(intents=(reveal, investigate))

        if phase == "cast_offer":
            decision = response.get("decision")
            if type(decision) is not str or decision not in ("cast", "decline"):
                raise SemanticChoiceError(
                    f"Decision must be 'cast' or 'decline' (got {decision!r})"
                )
            chosen_ref = str(effect.get("_chosen_ref") or "")
            chosen_logical = str(effect.get("_chosen_logical") or "")
            if decision == "cast":
                cast_intent = TheSeventhDoctorCastIntent(
                    actor=controller,
                    stack_ref=stack_ref,
                    card_ref=chosen_ref,
                    expected_logical_object_id=chosen_logical,
                )
                return SemanticChoiceCompletion(intents=(cast_intent,))
            investigate = P2B301InvestigateIntent(
                actor=controller,
                stack_ref=stack_ref,
                event_code=THE_SEVENTH_DOCTOR_INVESTIGATE_EVENT,
                reason=f"{THE_SEVENTH_DOCTOR_NAME} — declined free cast, investigate",
            )
            return SemanticChoiceCompletion(intents=(investigate,))

        raise SemanticChoiceError(f"Unknown The Seventh Doctor phase: {phase!r}")


P2_B3_01_CHOICE_HANDLERS: tuple[Any, ...] = (
    TheRaniMarkTokenChoiceHandler(),
    TheRaniInvestigateChoiceHandler(),
    TheSeventhDoctorAttackChoiceHandler(),
)

__all__ = [
    "P2_B3_01_CHOICE_HANDLERS",
    "TheRaniInvestigateChoiceHandler",
    "TheRaniMarkTokenChoiceHandler",
    "TheSeventhDoctorAttackChoiceHandler",
]
