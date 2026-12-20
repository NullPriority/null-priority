"""Stage B semantic choice handlers for P2 Batch 4 ``p2-sb-138``
(``p2-b4-18``).

1. ``ValiantEndeavorChoiceHandler`` — Rolls two deterministic d6 via
   ``plan_fixed_die_roll``, prompts controller via ``ScalarChoice`` to choose
   which die result (index 0 or 1) sets the power threshold for destroying
   creatures (the other result sets the number of 2/2 white Knight tokens with
   vigilance to create). Auto-continues if both dice show the same result.
2. ``VrondissEnrageChoiceHandler`` — Optional ``ScalarChoice`` (True/False)
   to create a 5/4 red and green Dragon Spirit creature token with
   "When this token deals damage, sacrifice it."
3. ``VrondissDiceRollChoiceHandler`` — Optional ``ScalarChoice`` (True/False)
   to have Vrondiss deal 1 damage to itself when the controller rolls one or
   more dice.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b4_18_runtime import (
    VALIANT_ENDEAVOR_CAPABILITY,
    VALIANT_ENDEAVOR_HANDLER_ID,
    VALIANT_ENDEAVOR_NAME,
    VALIANT_ENDEAVOR_OP,
    VRONDISS_DICE_ROLL_CAPABILITY,
    VRONDISS_DICE_ROLL_HANDLER_ID,
    VRONDISS_DICE_ROLL_OP,
    VRONDISS_ENRAGE_CAPABILITY,
    VRONDISS_ENRAGE_HANDLER_ID,
    VRONDISS_ENRAGE_OP,
    VRONDISS_NAME,
    ValiantEndeavorIntent,
    VrondissDiceRollIntent,
    VrondissEnrageIntent,
    roll_valiant_endeavor_dice,
)
from .model import (
    AutoContinue,
    ScalarChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


def _extract_scalar(response: Any, field_name: str) -> Any:
    if isinstance(response, Mapping):
        if field_name in response:
            return response[field_name]
        if "value" in response:
            return response["value"]
        if "choice" in response:
            return response["choice"]
        raise SemanticChoiceError(
            f"Response mapping missing expected field {field_name!r}: {dict(response)!r}"
        )
    return response


# ---------------------------------------------------------------------------
# 1. Valiant Endeavor
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class ValiantEndeavorChoiceHandler:
    operation: str = VALIANT_ENDEAVOR_OP
    handler_id: str = VALIANT_ENDEAVOR_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.roll_two_d6_destroy_and_create_knights"
    rule_references: tuple[str, ...] = ("111.1", "701.7", "706.2")
    capability_dependencies: tuple[str, ...] = (VALIANT_ENDEAVOR_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_18_version",
        "_actor",
        "_source_ref",
        "_roll_results",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "roll_results",
        "sides",
    )
    mutation_path: tuple[str, ...] = (
        "zones.battlefield",
        "zones.graveyard",
        "annotations",
    )
    replay_fixture: str = "valiant-endeavor-roll-two-d6"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_138",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation | AutoContinue:
        if effect.get("p2_b4_18_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_18_version for Valiant Endeavor"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        if not actor:
            raise SemanticChoiceError("Valiant Endeavor requires an actor")

        raw_rolls = effect.get("_roll_results")
        if (
            isinstance(raw_rolls, (list, tuple))
            and len(raw_rolls) == 2
            and all(type(v) is int and 1 <= v <= 6 for v in raw_rolls)
        ):
            roll_results = (raw_rolls[0], raw_rolls[1])
        else:
            occurrence = roll_valiant_endeavor_dice(
                context, seat=actor, source_ref=source_ref
            )
            roll_results = (occurrence.results[0], occurrence.results[1])

        cont = dict(effect)
        cont["_roll_results"] = list(roll_results)

        if roll_results[0] == roll_results[1]:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(cont),
                preparation_intents=(
                    ValiantEndeavorIntent(
                        actor=actor,
                        source_ref=source_ref,
                        roll_results=roll_results,
                        chosen_index=0,
                    ),
                ),
                auto_continue=AutoContinue(reason="valiant_endeavor_doubles"),
            )

        request = SemanticChoiceRequest(
            prompt=(
                f"Valiant Endeavor: rolled {roll_results[0]} and {roll_results[1]} on 2d6. "
                "Choose index 0 or 1 for the destroy power threshold "
                "(the other result is the number of 2/2 Knight tokens created)."
            ),
            choice=ScalarChoice(
                field_name="chosen_index",
                legal_values=(0, 1),
            ),
            public_context=FrozenMap(
                {
                    "card_name": VALIANT_ENDEAVOR_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "roll_results": roll_results,
                    "sides": 6,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(cont),
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        context: Any,
        response: Any,
    ) -> SemanticChoiceCompletion:
        if effect.get("p2_b4_18_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_18_version for Valiant Endeavor"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        raw_rolls = effect.get("_roll_results")
        if (
            not isinstance(raw_rolls, (list, tuple))
            or len(raw_rolls) != 2
            or any(type(v) is not int or not (1 <= v <= 6) for v in raw_rolls)
        ):
            raise SemanticChoiceError(
                f"Valiant Endeavor continuation missing valid _roll_results; got {raw_rolls!r}"
            )
        roll_results = (raw_rolls[0], raw_rolls[1])

        chosen_index = _extract_scalar(response, "chosen_index")
        if type(chosen_index) is not int or chosen_index not in (0, 1):
            raise SemanticChoiceError(
                f"Valiant Endeavor requires chosen_index 0 or 1; got {chosen_index!r}"
            )

        return SemanticChoiceCompletion(
            intents=(
                ValiantEndeavorIntent(
                    actor=actor,
                    source_ref=source_ref,
                    roll_results=roll_results,
                    chosen_index=chosen_index,
                ),
            ),
        )


# ---------------------------------------------------------------------------
# 2. Vrondiss, Rage of Ancients — Enrage
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class VrondissEnrageChoiceHandler:
    operation: str = VRONDISS_ENRAGE_OP
    handler_id: str = VRONDISS_ENRAGE_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.enrage_create_dragon_spirit_token"
    rule_references: tuple[str, ...] = ("111.1", "120.3", "603.2")
    capability_dependencies: tuple[str, ...] = (VRONDISS_ENRAGE_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_18_version",
        "_actor",
        "_source_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
    )
    mutation_path: tuple[str, ...] = ("zones.battlefield",)
    replay_fixture: str = "vrondiss-enrage-dragon-spirit"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_138",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation | AutoContinue:
        if effect.get("p2_b4_18_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_18_version for Vrondiss (Enrage)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        if not actor:
            raise SemanticChoiceError("Vrondiss (Enrage) requires an actor")

        request = SemanticChoiceRequest(
            prompt=(
                "Vrondiss, Rage of Ancients (Enrage): create a 5/4 red and green "
                'Dragon Spirit creature token with "When this token deals damage, '
                'sacrifice it."?'
            ),
            choice=ScalarChoice(
                field_name="create_token",
                legal_values=(True, False),
            ),
            public_context=FrozenMap(
                {
                    "card_name": VRONDISS_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(dict(effect)),
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        context: Any,
        response: Any,
    ) -> SemanticChoiceCompletion:
        if effect.get("p2_b4_18_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_18_version for Vrondiss (Enrage)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        create_token = _extract_scalar(response, "create_token")
        if type(create_token) is not bool:
            raise SemanticChoiceError(
                f"Vrondiss (Enrage) requires a boolean create_token choice; got {create_token!r}"
            )
        return SemanticChoiceCompletion(
            intents=(
                VrondissEnrageIntent(
                    actor=actor,
                    source_ref=source_ref,
                    create_token=create_token,
                ),
            ),
        )


# ---------------------------------------------------------------------------
# 3. Vrondiss, Rage of Ancients — Dice Roll self-damage
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class VrondissDiceRollChoiceHandler:
    operation: str = VRONDISS_DICE_ROLL_OP
    handler_id: str = VRONDISS_DICE_ROLL_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.dice_roll_self_damage"
    rule_references: tuple[str, ...] = ("120.3", "603.2", "706.2")
    capability_dependencies: tuple[str, ...] = (VRONDISS_DICE_ROLL_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_18_version",
        "_actor",
        "_source_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
    )
    mutation_path: tuple[str, ...] = ("cards.marked_damage",)
    replay_fixture: str = "vrondiss-dice-roll-self-damage"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_138",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation | AutoContinue:
        if effect.get("p2_b4_18_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_18_version for Vrondiss (Dice Roll)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        if not actor:
            raise SemanticChoiceError("Vrondiss (Dice Roll) requires an actor")

        request = SemanticChoiceRequest(
            prompt=(
                "Vrondiss, Rage of Ancients: you rolled one or more dice. "
                "Have Vrondiss deal 1 damage to itself?"
            ),
            choice=ScalarChoice(
                field_name="deal_damage",
                legal_values=(True, False),
            ),
            public_context=FrozenMap(
                {
                    "card_name": VRONDISS_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(dict(effect)),
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        context: Any,
        response: Any,
    ) -> SemanticChoiceCompletion:
        if effect.get("p2_b4_18_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_18_version for Vrondiss (Dice Roll)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        deal_damage = _extract_scalar(response, "deal_damage")
        if type(deal_damage) is not bool:
            raise SemanticChoiceError(
                f"Vrondiss (Dice Roll) requires a boolean deal_damage choice; got {deal_damage!r}"
            )
        return SemanticChoiceCompletion(
            intents=(
                VrondissDiceRollIntent(
                    actor=actor,
                    source_ref=source_ref,
                    deal_damage=deal_damage,
                ),
            ),
        )


P2_B4_18_CHOICE_HANDLERS = (
    ValiantEndeavorChoiceHandler(),
    VrondissEnrageChoiceHandler(),
    VrondissDiceRollChoiceHandler(),
)
