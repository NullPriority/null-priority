"""Stage B semantic choice handlers for P2 Batch 4 ``p2-sb-122``
(``p2-b4-02``).

1. ``FalkenrathGorgerDiscardChoiceHandler`` — Prompts controller via
   ``ObjectChoice`` to choose a Vampire creature card in their hand that is
   granted madness by Falkenrath Gorger, discards it into exile via
   ``FalkenrathGorgerMadnessDiscardIntent``, and prepends
   ``p2_b4_02_falkenrath_gorger_madness_choice``.
2. ``FalkenrathGorgerMadnessChoiceHandler`` — Prompts controller via
   ``ScalarChoice`` to either cast the exiled Vampire creature card for its
   madness cost (equal to its mana cost) or put it into their graveyard.
3. ``FloodOfTearsChoiceHandler`` — Auto-continues to emit
   ``FloodOfTearsBounceIntent`` via ``preparation_intents`` and prepends
   ``p2_b4_02_flood_of_tears_put`` so that the subsequent hand choice sees all
   cards just returned by Flood of Tears.
4. ``FloodOfTearsPutChoiceHandler`` — If four or more nontoken permanents
   controlled by the caster were returned, prompts via ``ObjectChoice``
   (optional, 0 or 1) over permanent cards in hand and emits
   ``FloodOfTearsPutIntent``.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b4_02_runtime import (
    FALKENRATH_GORGER_CAPABILITY,
    FALKENRATH_GORGER_DISCARD_HANDLER_ID,
    FALKENRATH_GORGER_DISCARD_OP,
    FALKENRATH_GORGER_MADNESS_HANDLER_ID,
    FALKENRATH_GORGER_MADNESS_OP,
    FALKENRATH_GORGER_NAME,
    FLOOD_OF_TEARS_CAPABILITY,
    FLOOD_OF_TEARS_HANDLER_ID,
    FLOOD_OF_TEARS_NAME,
    FLOOD_OF_TEARS_OP,
    FLOOD_OF_TEARS_PUT_HANDLER_ID,
    FLOOD_OF_TEARS_PUT_OP,
    FalkenrathGorgerMadnessDiscardIntent,
    FalkenrathGorgerMadnessResolveIntent,
    FloodOfTearsBounceIntent,
    FloodOfTearsPutIntent,
    _card_by_ref,
    _get_rider_stat,
    eligible_madness_discard_refs,
    flood_of_tears_rider_key,
    granted_madness_cost,
    permanent_card_refs_in_hand,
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


def _extract_selected_ref(value: Mapping[str, Any]) -> str | None:
    refs = value.get("refs")
    if isinstance(refs, (list, tuple)):
        if len(refs) == 0:
            return None
        if len(refs) == 1 and isinstance(refs[0], str) and refs[0]:
            return refs[0]
        raise SemanticChoiceError("Choice must select at most one card ref")
    ref = value.get("ref")
    if ref is None:
        return None
    if isinstance(ref, str) and ref:
        return ref
    raise SemanticChoiceError("Choice ref must be a non-empty string or None")


def _extract_effect(continuation: Any) -> Mapping[str, Any]:
    if isinstance(continuation, Mapping):
        return continuation
    effect = getattr(continuation, "effect", None)
    if isinstance(effect, Mapping):
        return effect
    raise SemanticChoiceError("Choice continuation must be a mapping")


def _extract_actor(continuation: Any, effect: Mapping[str, Any], query: Any) -> str:
    actor = (
        getattr(continuation, "actor", None)
        or effect.get("_actor")
        or getattr(query, "actor", None)
    )
    if type(actor) is not str or not actor:
        raise SemanticChoiceError("Choice requires a valid actor")
    return actor


# ---------------------------------------------------------------------------
# 1. Falkenrath Gorger — discard Vampire creature card into exile
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class FalkenrathGorgerDiscardChoiceHandler:
    operation: str = FALKENRATH_GORGER_DISCARD_OP
    handler_id: str = FALKENRATH_GORGER_DISCARD_HANDLER_ID
    schema_version: int = 1
    family: str = "static.grant_madness_discard"
    rule_references: tuple[str, ...] = ("702.35a", "604.1", "613.1f")
    capability_dependencies: tuple[str, ...] = (FALKENRATH_GORGER_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_02_version",
        "_actor",
        "_source_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("card_name", "source_ref", "candidates")
    mutation_path: tuple[str, ...] = ("zone.exile",)
    replay_fixture: str = "falkenrath-gorger-discard"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_122",)

    def prepare(
        self, effect: Mapping[str, Any], context: Any
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b4_02_version") != 1:
            raise SemanticChoiceError("Falkenrath Gorger discard effect version is invalid")
        actor = effect.get("_actor") or getattr(context, "actor", None)
        if type(actor) is not str or not actor:
            raise SemanticChoiceError("Falkenrath Gorger discard requires a valid actor")
        source_ref = effect.get("_source_ref")
        if type(source_ref) is not str or not source_ref:
            raise SemanticChoiceError("Falkenrath Gorger discard requires a valid source_ref")

        candidates = eligible_madness_discard_refs(context, actor)
        if not candidates:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                auto_continue=AutoContinue(reason="no_eligible_vampire_in_hand"),
            )

        request = SemanticChoiceRequest(
            prompt=f"{FALKENRATH_GORGER_NAME}: Choose a Vampire creature card in your hand to discard into exile with madness.",
            choice=ObjectChoice(
                field_name="refs",
                legal_refs=candidates,
                zones=("hand",),
                minimum=1,
                maximum=1,
            ),
            public_context=FrozenMap(
                {
                    "card_name": FALKENRATH_GORGER_NAME,
                    "source_ref": source_ref,
                    "candidates": candidates,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(dict(effect)),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        effect = _extract_effect(continuation)
        actor = _extract_actor(continuation, effect, query)
        source_ref = effect["_source_ref"]
        chosen_ref = _extract_selected_ref(response)
        if chosen_ref is None:
            raise SemanticChoiceError("Must choose a Vampire creature card to discard")
        card = _card_by_ref(query, chosen_ref)
        madness_cost = granted_madness_cost(query, card, actor)
        if card is None or madness_cost is None:
            raise SemanticChoiceError(
                f"Card {chosen_ref!r} does not have madness granted by {FALKENRATH_GORGER_NAME}"
            )
        intent = FalkenrathGorgerMadnessDiscardIntent(
            actor=actor,
            source_ref=source_ref,
            card_ref=chosen_ref,
        )
        follow_up = FrozenMap(
            {
                "op": FALKENRATH_GORGER_MADNESS_OP,
                "p2_b4_02_version": 1,
                "_actor": actor,
                "_source_ref": source_ref,
                "_card_ref": chosen_ref,
                "_madness_cost": madness_cost,
            }
        )
        return SemanticChoiceCompletion(
            intents=(intent,),
            prepend_effects=(follow_up,),
        )


# ---------------------------------------------------------------------------
# 2. Falkenrath Gorger — cast exiled Vampire for madness cost or put in graveyard
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class FalkenrathGorgerMadnessChoiceHandler:
    operation: str = FALKENRATH_GORGER_MADNESS_OP
    handler_id: str = FALKENRATH_GORGER_MADNESS_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.madness_cast_or_graveyard"
    rule_references: tuple[str, ...] = ("702.35a",)
    capability_dependencies: tuple[str, ...] = (FALKENRATH_GORGER_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_02_version",
        "_actor",
        "_source_ref",
        "_card_ref",
        "_madness_cost",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "card_ref",
        "madness_cost",
    )
    mutation_path: tuple[str, ...] = ("zone.stack", "zone.graveyard")
    replay_fixture: str = "falkenrath-gorger-madness-choice"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_122",)

    def prepare(
        self, effect: Mapping[str, Any], context: Any
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b4_02_version") != 1:
            raise SemanticChoiceError("Falkenrath Gorger madness effect version is invalid")
        actor = effect.get("_actor") or getattr(context, "actor", None)
        source_ref = effect.get("_source_ref")
        card_ref = effect.get("_card_ref")
        madness_cost = effect.get("_madness_cost")
        if not all(isinstance(v, str) and v for v in (actor, source_ref, card_ref, madness_cost)):
            raise SemanticChoiceError("Falkenrath Gorger madness choice is missing required fields")

        request = SemanticChoiceRequest(
            prompt=f"{FALKENRATH_GORGER_NAME}: Cast {card_ref} for its madness cost ({madness_cost}) or put it into your graveyard?",
            choice=ScalarChoice(
                field_name="value",
                legal_values=("cast", "graveyard"),
            ),
            public_context=FrozenMap(
                {
                    "card_name": FALKENRATH_GORGER_NAME,
                    "source_ref": source_ref,
                    "card_ref": card_ref,
                    "madness_cost": madness_cost,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(dict(effect)),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        effect = _extract_effect(continuation)
        actor = _extract_actor(continuation, effect, query)
        decision = response.get("value")
        if decision not in {"cast", "graveyard"}:
            raise SemanticChoiceError("Madness choice must be 'cast' or 'graveyard'")
        intent = FalkenrathGorgerMadnessResolveIntent(
            actor=actor,
            source_ref=effect["_source_ref"],
            card_ref=effect["_card_ref"],
            decision=str(decision),
            madness_cost=effect["_madness_cost"],
        )
        return SemanticChoiceCompletion(intents=(intent,))


# ---------------------------------------------------------------------------
# 3. Flood of Tears — bounce all nonland permanents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class FloodOfTearsChoiceHandler:
    operation: str = FLOOD_OF_TEARS_OP
    handler_id: str = FLOOD_OF_TEARS_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.bounce_all_nonland"
    rule_references: tuple[str, ...] = ("608.2", "400.7", "111.7")
    capability_dependencies: tuple[str, ...] = (FLOOD_OF_TEARS_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_02_version",
        "_actor",
        "_source_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("card_name", "source_ref")
    mutation_path: tuple[str, ...] = ("zone.hand",)
    replay_fixture: str = "flood-of-tears-bounce"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_122",)

    def prepare(
        self, effect: Mapping[str, Any], context: Any
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b4_02_version") != 1:
            raise SemanticChoiceError("Flood of Tears effect version is invalid")
        actor = effect.get("_actor") or getattr(context, "actor", None)
        if type(actor) is not str or not actor:
            raise SemanticChoiceError("Flood of Tears requires a valid actor")
        source_ref = effect.get("_source_ref")
        if type(source_ref) is not str or not source_ref:
            raise SemanticChoiceError("Flood of Tears requires a valid source_ref")

        follow_up = FrozenMap(
            {
                "op": FLOOD_OF_TEARS_PUT_OP,
                "p2_b4_02_version": 1,
                "_actor": actor,
                "_source_ref": source_ref,
            }
        )
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=FrozenMap(dict(effect)),
            preparation_intents=(FloodOfTearsBounceIntent(actor=actor, source_ref=source_ref),),
            auto_continue=AutoContinue(
                reason="flood_of_tears_bounce_nonland_permanents",
                prepend_effects=(follow_up,),
            ),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        raise SemanticChoiceError("FloodOfTearsChoiceHandler auto-continues and has no completion")


# ---------------------------------------------------------------------------
# 4. Flood of Tears — optional put permanent card from hand onto battlefield
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class FloodOfTearsPutChoiceHandler:
    operation: str = FLOOD_OF_TEARS_PUT_OP
    handler_id: str = FLOOD_OF_TEARS_PUT_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.put_permanent_from_hand"
    rule_references: tuple[str, ...] = ("608.2", "400.7")
    capability_dependencies: tuple[str, ...] = (FLOOD_OF_TEARS_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_02_version",
        "_actor",
        "_source_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("card_name", "source_ref", "candidates")
    mutation_path: tuple[str, ...] = ("zone.battlefield",)
    replay_fixture: str = "flood-of-tears-put"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_122",)

    def prepare(
        self, effect: Mapping[str, Any], context: Any
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b4_02_version") != 1:
            raise SemanticChoiceError("Flood of Tears put effect version is invalid")
        actor = effect.get("_actor") or getattr(context, "actor", None)
        if type(actor) is not str or not actor:
            raise SemanticChoiceError("Flood of Tears put requires a valid actor")
        source_ref = effect.get("_source_ref")
        if type(source_ref) is not str or not source_ref:
            raise SemanticChoiceError("Flood of Tears put requires a valid source_ref")

        rider = _get_rider_stat(context, actor, flood_of_tears_rider_key(source_ref))
        if not isinstance(rider, Mapping) or not rider.get("qualifies_for_put"):
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                auto_continue=AutoContinue(reason="fewer_than_four_nontoken_permanents_returned"),
            )

        candidates = permanent_card_refs_in_hand(context, actor)
        if not candidates:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                preparation_intents=(
                    FloodOfTearsPutIntent(
                        actor=actor,
                        source_ref=source_ref,
                        chosen_ref=None,
                    ),
                ),
                auto_continue=AutoContinue(reason="no_permanent_card_in_hand"),
            )

        request = SemanticChoiceRequest(
            prompt=f"{FLOOD_OF_TEARS_NAME}: You may put a permanent card from your hand onto the battlefield.",
            choice=ObjectChoice(
                field_name="refs",
                legal_refs=candidates,
                zones=("hand",),
                minimum=0,
                maximum=1,
                optional=True,
            ),
            public_context=FrozenMap(
                {
                    "card_name": FLOOD_OF_TEARS_NAME,
                    "source_ref": source_ref,
                    "candidates": candidates,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(dict(effect)),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        effect = _extract_effect(continuation)
        actor = _extract_actor(continuation, effect, query)
        chosen_ref = _extract_selected_ref(response)
        intent = FloodOfTearsPutIntent(
            actor=actor,
            source_ref=effect["_source_ref"],
            chosen_ref=chosen_ref,
        )
        return SemanticChoiceCompletion(intents=(intent,))


P2_B4_02_CHOICE_HANDLERS: tuple[Any, ...] = (
    FalkenrathGorgerDiscardChoiceHandler(),
    FalkenrathGorgerMadnessChoiceHandler(),
    FloodOfTearsChoiceHandler(),
    FloodOfTearsPutChoiceHandler(),
)
