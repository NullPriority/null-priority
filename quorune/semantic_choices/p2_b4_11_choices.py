"""Stage B semantic choice handlers for P2 Batch 4 ``p2-sb-131``
(``p2-b4-11``).

1. ``ArcaneEndeavorRollChoiceHandler`` — Deterministically rolls two d8 and
   prompts the controller to choose which result (index 0 or 1) determines the
   number of cards drawn. Emits ``ArcaneEndeavorDrawIntent`` and prepends the
   follow-up ``p2_b4_11_arcane_endeavor_cast`` effect for the other result.
2. ``ArcaneEndeavorCastChoiceHandler`` — After drawing, prompts the controller
   via optional ``ObjectChoice`` to choose an instant or sorcery card in their
   hand with mana value <= the other result to cast without paying its mana
   cost (or auto-continues if none are legal).
3. ``BagOfTricksChoiceHandler`` — Auto-continues to emit ``BagOfTricksIntent``
   which rolls a d8, reveals from the top of the library until a creature card
   with matching mana value is found, puts it onto the battlefield, and puts
   the rest on the bottom in a random order.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b4_11_runtime import (
    ARCANE_ENDEAVOR_CAPABILITY,
    ARCANE_ENDEAVOR_CAST_HANDLER_ID,
    ARCANE_ENDEAVOR_CAST_OP,
    ARCANE_ENDEAVOR_HANDLER_ID,
    ARCANE_ENDEAVOR_NAME,
    ARCANE_ENDEAVOR_OP,
    BAG_OF_TRICKS_CAPABILITY,
    BAG_OF_TRICKS_HANDLER_ID,
    BAG_OF_TRICKS_NAME,
    BAG_OF_TRICKS_OP,
    ArcaneEndeavorCastIntent,
    ArcaneEndeavorDrawIntent,
    BagOfTricksIntent,
    legal_arcane_endeavor_cast_refs,
    roll_arcane_endeavor_d8s,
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
# 1. Arcane Endeavor — step 1: roll two d8 and choose one result to draw
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class ArcaneEndeavorRollChoiceHandler:
    operation: str = ARCANE_ENDEAVOR_OP
    handler_id: str = ARCANE_ENDEAVOR_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.roll_two_d8_draw_free_cast"
    rule_references: tuple[str, ...] = ("118.9", "706.2")
    capability_dependencies: tuple[str, ...] = (ARCANE_ENDEAVOR_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_11_version",
        "_actor",
        "_source_ref",
        "_rolls",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("card_name", "source_ref", "rolls")
    mutation_path: tuple[str, ...] = ("hand", "stack")
    replay_fixture: str = "arcane-endeavor-roll"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_131",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b4_11_version") != 1:
            raise SemanticChoiceError("Arcane Endeavor effect version is invalid")
        actor = effect.get("_actor") or getattr(context, "actor", None)
        if type(actor) is not str or not actor:
            raise SemanticChoiceError("Arcane Endeavor requires a valid actor")
        source_ref = effect.get("_source_ref")
        if type(source_ref) is not str or not source_ref:
            raise SemanticChoiceError("Arcane Endeavor requires a valid source_ref")

        raw_rolls = effect.get("_rolls")
        if (
            isinstance(raw_rolls, (tuple, list))
            and len(raw_rolls) == 2
            and all(type(v) is int and 1 <= v <= 8 for v in raw_rolls)
        ):
            rolls = (int(raw_rolls[0]), int(raw_rolls[1]))
        else:
            rolls = roll_arcane_endeavor_d8s(context, actor=actor, source_ref=source_ref)

        continuation = FrozenMap(
            {
                **dict(effect),
                "_actor": actor,
                "_source_ref": source_ref,
                "_rolls": rolls,
            }
        )
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    f"{ARCANE_ENDEAVOR_NAME}: Rolled {rolls[0]} and {rolls[1]}. "
                    f"Choose result index (0 for {rolls[0]}, 1 for {rolls[1]}) to draw cards."
                ),
                choice=ScalarChoice(
                    field_name="chosen_index",
                    legal_values=(0, 1),
                    value_type="integer",
                ),
                public_context=FrozenMap(
                    {
                        "card_name": ARCANE_ENDEAVOR_NAME,
                        "source_ref": source_ref,
                        "rolls": rolls,
                    }
                ),
            ),
            continuation_effect=continuation,
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        if "chosen_index" not in response:
            raise SemanticChoiceError("Arcane Endeavor requires a 'chosen_index' choice")
        chosen_index = response["chosen_index"]
        if type(chosen_index) is not int or chosen_index not in (0, 1):
            raise SemanticChoiceError("Arcane Endeavor chosen_index must be 0 or 1")

        actor = str(continuation["_actor"])
        source_ref = str(continuation["_source_ref"])
        raw_rolls = continuation["_rolls"]
        rolls = (int(raw_rolls[0]), int(raw_rolls[1]))
        other_result = rolls[1] if chosen_index == 0 else rolls[0]

        draw_intent = ArcaneEndeavorDrawIntent(
            actor=actor,
            source_ref=source_ref,
            rolls=rolls,
            chosen_index=chosen_index,
        )
        cast_followup = FrozenMap(
            {
                "op": ARCANE_ENDEAVOR_CAST_OP,
                "p2_b4_11_version": 1,
                "player": "$controller",
                "_actor": actor,
                "_source_ref": source_ref,
                "_rolls": rolls,
                "_cast_mv_limit": other_result,
            }
        )
        return SemanticChoiceCompletion(
            intents=(draw_intent,),
            prepend_effects=(cast_followup,),
        )


# ---------------------------------------------------------------------------
# 2. Arcane Endeavor — step 2: optionally cast instant/sorcery with MV <= other
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class ArcaneEndeavorCastChoiceHandler:
    operation: str = ARCANE_ENDEAVOR_CAST_OP
    handler_id: str = ARCANE_ENDEAVOR_CAST_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.roll_two_d8_draw_free_cast"
    rule_references: tuple[str, ...] = ("118.9", "706.2")
    capability_dependencies: tuple[str, ...] = (ARCANE_ENDEAVOR_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_11_version",
        "_actor",
        "_source_ref",
        "_cast_mv_limit",
        "_legal_refs",
    )
    private_data: tuple[str, ...] = ("legal_refs",)
    projected_fields: tuple[str, ...] = ("card_name", "source_ref", "cast_mv_limit")
    mutation_path: tuple[str, ...] = ("hand", "stack")
    replay_fixture: str = "arcane-endeavor-cast"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_131",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b4_11_version") != 1:
            raise SemanticChoiceError("Arcane Endeavor cast effect version is invalid")
        actor = effect.get("_actor") or getattr(context, "actor", None)
        if type(actor) is not str or not actor:
            raise SemanticChoiceError("Arcane Endeavor cast requires a valid actor")
        source_ref = effect.get("_source_ref")
        if type(source_ref) is not str or not source_ref:
            raise SemanticChoiceError("Arcane Endeavor cast requires a valid source_ref")
        mv_limit = effect.get("_cast_mv_limit")
        if type(mv_limit) is not int or mv_limit < 0:
            raise SemanticChoiceError("Arcane Endeavor cast requires a valid _cast_mv_limit")

        legal_refs = legal_arcane_endeavor_cast_refs(
            context, actor=actor, mv_limit=mv_limit
        )
        if not legal_refs:
            intent = ArcaneEndeavorCastIntent(
                actor=actor,
                source_ref=source_ref,
                card_ref=None,
                cast_mv_limit=mv_limit,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(effect),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(reason="arcane_endeavor_no_legal_spell"),
            )

        continuation = FrozenMap(
            {
                **dict(effect),
                "_actor": actor,
                "_source_ref": source_ref,
                "_cast_mv_limit": mv_limit,
                "_legal_refs": legal_refs,
            }
        )
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    f"{ARCANE_ENDEAVOR_NAME}: You may cast an instant or sorcery spell "
                    f"with mana value <= {mv_limit} from your hand without paying its mana cost."
                ),
                choice=ObjectChoice(
                    field_name="card_ref",
                    legal_refs=legal_refs,
                    zones=("hand",),
                    minimum=0,
                    maximum=1,
                    optional=True,
                    visibility="actor_private",
                    owner_relation="you",
                ),
                public_context=FrozenMap(
                    {
                        "card_name": ARCANE_ENDEAVOR_NAME,
                        "source_ref": source_ref,
                        "cast_mv_limit": mv_limit,
                    }
                ),
            ),
            continuation_effect=continuation,
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        actor = str(continuation["_actor"])
        source_ref = str(continuation["_source_ref"])
        mv_limit = int(continuation["_cast_mv_limit"])
        legal_refs = tuple(continuation.get("_legal_refs", ()))

        raw_ref = response.get("card_ref")
        chosen_ref: str | None = None
        if raw_ref is None or raw_ref == "" or raw_ref == () or raw_ref == []:
            chosen_ref = None
        elif isinstance(raw_ref, str):
            chosen_ref = raw_ref
        elif isinstance(raw_ref, (list, tuple)):
            if len(raw_ref) == 0:
                chosen_ref = None
            elif len(raw_ref) == 1 and isinstance(raw_ref[0], str):
                chosen_ref = raw_ref[0]
            else:
                raise SemanticChoiceError(
                    "Arcane Endeavor allows choosing at most one spell from hand"
                )
        else:
            raise SemanticChoiceError(
                "Arcane Endeavor card_ref must be a string, empty, or None"
            )

        if chosen_ref is not None and chosen_ref not in legal_refs:
            raise SemanticChoiceError(
                f"Chosen spell {chosen_ref!r} is not legal for {ARCANE_ENDEAVOR_NAME}"
            )

        intent = ArcaneEndeavorCastIntent(
            actor=actor,
            source_ref=source_ref,
            card_ref=chosen_ref,
            cast_mv_limit=mv_limit,
        )
        return SemanticChoiceCompletion(intents=(intent,))


# ---------------------------------------------------------------------------
# 3. Bag of Tricks — roll d8, reveal creature with matching MV, rest bottom
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class BagOfTricksChoiceHandler:
    operation: str = BAG_OF_TRICKS_OP
    handler_id: str = BAG_OF_TRICKS_HANDLER_ID
    schema_version: int = 1
    family: str = "activated.roll_d8_reveal_creature_to_battlefield"
    rule_references: tuple[str, ...] = ("602.2", "701.16", "706.2")
    capability_dependencies: tuple[str, ...] = (BAG_OF_TRICKS_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_11_version",
        "_actor",
        "_source_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("card_name", "source_ref")
    mutation_path: tuple[str, ...] = ("library", "battlefield")
    replay_fixture: str = "bag-of-tricks"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_131",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b4_11_version") != 1:
            raise SemanticChoiceError("Bag of Tricks effect version is invalid")
        actor = effect.get("_actor") or getattr(context, "actor", None)
        if type(actor) is not str or not actor:
            raise SemanticChoiceError("Bag of Tricks requires a valid actor")
        source_ref = effect.get("_source_ref")
        if type(source_ref) is not str or not source_ref:
            raise SemanticChoiceError("Bag of Tricks requires a valid source_ref")

        intent = BagOfTricksIntent(
            actor=actor,
            source_ref=source_ref,
        )
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=FrozenMap(effect),
            preparation_intents=(intent,),
            auto_continue=AutoContinue(reason="bag_of_tricks_roll_and_reveal"),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        raise SemanticChoiceError(
            "Bag of Tricks handler auto-continues and does not accept responses"
        )


P2_B4_11_CHOICE_HANDLERS: tuple[Any, ...] = (
    ArcaneEndeavorRollChoiceHandler(),
    ArcaneEndeavorCastChoiceHandler(),
    BagOfTricksChoiceHandler(),
)
