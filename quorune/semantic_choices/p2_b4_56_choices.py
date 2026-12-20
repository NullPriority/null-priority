"""Stage B semantic choice handlers for P2 Batch 4 ``p2-sb-176``
(``p2-b4-56``).

1. ``TemptWithReflectionsChoiceHandler`` — Prompts opponents sequentially in
   APNAP order (CR 101.4) with ``ScalarChoice("accept", ("yes", "no"))`` to
   decide whether to accept the tempting offer and create a token copy of the
   targeted creature, or auto-continues when decisions are pre-supplied / no
   opponents remain / the target is illegal (CR 608.2b).
2. ``WidespreadPanicChoiceHandler`` — Prompts the shuffling player with
   ``ObjectChoice`` to choose a card from their hand to put on top of their
   library (preserving hidden information), or auto-continues when the card is
   pre-supplied or their hand is empty.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b4_56_runtime import (
    TEMPT_WITH_REFLECTIONS_CAPABILITY,
    TEMPT_WITH_REFLECTIONS_HANDLER_ID,
    TEMPT_WITH_REFLECTIONS_NAME,
    TEMPT_WITH_REFLECTIONS_OP,
    WIDESPREAD_PANIC_CAPABILITY,
    WIDESPREAD_PANIC_HANDLER_ID,
    WIDESPREAD_PANIC_NAME,
    WIDESPREAD_PANIC_OP,
    TemptWithReflectionsIntent,
    WidespreadPanicIntent,
    _card_by_object_id_or_ref,
    _current_turn_sequence,
    legal_cards_for_widespread_panic,
    ordered_opponents_for_tempt_with_reflections,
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


def _resolve_source_ids(effect: Mapping[str, Any], context: Any) -> tuple[str, str]:
    source_ref = str(effect.get("_source_ref") or "")
    source_oid = str(effect.get("_source_object_id") or "")
    if source_ref and not source_oid:
        card = _card_by_object_id_or_ref(context, source_ref)
        if card is not None:
            source_oid = str(getattr(card, "object_id", "") or "")
    elif source_oid and not source_ref:
        card = _card_by_object_id_or_ref(context, source_oid)
        if card is not None:
            source_ref = str(getattr(card, "ref", "") or "")
    return source_oid, source_ref


def _resolve_actor(effect: Mapping[str, Any], context: Any) -> str:
    actor = str(effect.get("_actor") or effect.get("player") or getattr(context, "actor", "") or "")
    if actor == "$controller":
        return str(getattr(context, "actor", "") or "")
    return actor


def _extract_yes_no(response: Any) -> bool:
    if isinstance(response, bool):
        return response
    if isinstance(response, str):
        val = response.strip().lower()
        if val in ("yes", "true", "accept", "1"):
            return True
        if val in ("no", "false", "decline", "0"):
            return False
    if isinstance(response, Mapping):
        for key in ("accept", "accepted", "value", "choice", "decision"):
            if key in response:
                return _extract_yes_no(response[key])
    raise SemanticChoiceError(f"Unsupported yes/no choice response: {response!r}")


def _extract_required_ref(response: Any, field_name: str) -> str:
    if isinstance(response, str) and response:
        return response
    if isinstance(response, (list, tuple)):
        for item in response:
            if item is not None and str(item):
                return str(item)
    if isinstance(response, Mapping):
        for key in (
            field_name,
            "selected_refs",
            "target_refs",
            "refs",
            "chosen_ref",
            "object_ref",
            "selected_ref",
        ):
            if key in response:
                return _extract_required_ref(response[key], field_name)
    raise SemanticChoiceError(f"Missing required ref response: {response!r}")


# ---------------------------------------------------------------------------
# 1. Tempt with Reflections — tempting offer token copy
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class TemptWithReflectionsChoiceHandler:
    operation: str = TEMPT_WITH_REFLECTIONS_OP
    handler_id: str = TEMPT_WITH_REFLECTIONS_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.tempting_offer_token_copy"
    rule_references: tuple[str, ...] = (
        "101.4",
        "111.1",
        "400.7",
        "608.2b",
        "707.2",
    )
    capability_dependencies: tuple[str, ...] = (TEMPT_WITH_REFLECTIONS_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_56_version",
        "_actor",
        "_source_object_id",
        "_source_ref",
        "target_object_id",
        "target_ref",
        "_pending_opponents",
        "_accepted_opponents",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "target_ref",
        "deciding_player",
    )
    mutation_path: tuple[str, ...] = ("cards", "players.zones", "players.stats")
    replay_fixture: str = "tempt_with_reflections"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_176",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b4_56_version") != 1:
            raise SemanticChoiceError("Unsupported p2_b4_56_version for Tempt with Reflections")
        actor = _resolve_actor(effect, context)
        source_oid, source_ref = _resolve_source_ids(effect, context)
        target_oid = str(effect.get("target_object_id") or "")
        target_ref = str(effect.get("target_ref") or "")
        if target_ref and not target_oid:
            card = _card_by_object_id_or_ref(context, target_ref)
            if card is not None:
                target_oid = str(getattr(card, "object_id", "") or "")
        elif target_oid and not target_ref:
            card = _card_by_object_id_or_ref(context, target_oid)
            if card is not None:
                target_ref = str(getattr(card, "ref", "") or "")
        turn_seq = _current_turn_sequence(context)

        # Fast-path: pre-supplied opponent_decisions or accepted_opponents
        if "opponent_decisions" in effect or "accepted_opponents" in effect:
            if "accepted_opponents" in effect and effect.get("accepted_opponents") is not None:
                accepted = tuple(str(p) for p in effect["accepted_opponents"])
            else:
                decs = effect.get("opponent_decisions") or {}
                accepted = tuple(
                    opp
                    for opp in ordered_opponents_for_tempt_with_reflections(context, actor)
                    if bool(decs.get(opp, False))
                )
            intent = TemptWithReflectionsIntent(
                controller=actor,
                source_ref=source_ref,
                source_object_id=source_oid,
                target_ref=target_ref,
                target_object_id=target_oid,
                accepted_opponents=accepted,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=None,
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="presupplied_tempt_decisions",
                    prepend_effects=(),
                ),
            )

        if "_pending_opponents" in effect:
            pending = tuple(str(p) for p in (effect.get("_pending_opponents") or ()))
            accepted = tuple(str(p) for p in (effect.get("_accepted_opponents") or ()))
        else:
            pending = ordered_opponents_for_tempt_with_reflections(context, actor)
            accepted = ()

        if not pending:
            intent = TemptWithReflectionsIntent(
                controller=actor,
                source_ref=source_ref,
                source_object_id=source_oid,
                target_ref=target_ref,
                target_object_id=target_oid,
                accepted_opponents=accepted,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=None,
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="no_pending_opponents",
                    prepend_effects=(),
                ),
            )

        deciding = pending[0]
        choice = ScalarChoice(
            field_name="accept",
            legal_values=("yes", "no"),
        )
        request = SemanticChoiceRequest(
            prompt=(
                f"{TEMPT_WITH_REFLECTIONS_NAME}: {deciding}, may you create a "
                "token that's a copy of the targeted creature?"
            ),
            choice=choice,
            public_context=FrozenMap(
                {
                    "card_name": TEMPT_WITH_REFLECTIONS_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "target_ref": target_ref,
                    "deciding_player": deciding,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": TEMPT_WITH_REFLECTIONS_OP,
                    "p2_b4_56_version": 1,
                    "_actor": actor,
                    "_source_object_id": source_oid,
                    "_source_ref": source_ref,
                    "target_object_id": target_oid,
                    "target_ref": target_ref,
                    "_pending_opponents": pending,
                    "_accepted_opponents": accepted,
                }
            ),
            preparation_intents=(),
            auto_continue=None,
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        actor = _resolve_actor(effect, context)
        source_oid, source_ref = _resolve_source_ids(effect, context)
        target_oid = str(effect.get("target_object_id") or "")
        target_ref = str(effect.get("target_ref") or "")
        pending = tuple(str(p) for p in (effect.get("_pending_opponents") or ()))
        accepted = list(str(p) for p in (effect.get("_accepted_opponents") or ()))
        turn_seq = _current_turn_sequence(context)

        if not pending:
            intent = TemptWithReflectionsIntent(
                controller=actor,
                source_ref=source_ref,
                source_object_id=source_oid,
                target_ref=target_ref,
                target_object_id=target_oid,
                accepted_opponents=tuple(accepted),
                turn_sequence=turn_seq,
            )
            return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())

        deciding = pending[0]
        remaining = pending[1:]
        if _extract_yes_no(response):
            accepted.append(deciding)

        if remaining:
            next_effect = FrozenMap(
                {
                    "op": TEMPT_WITH_REFLECTIONS_OP,
                    "p2_b4_56_version": 1,
                    "_actor": actor,
                    "_source_object_id": source_oid,
                    "_source_ref": source_ref,
                    "target_object_id": target_oid,
                    "target_ref": target_ref,
                    "_pending_opponents": remaining,
                    "_accepted_opponents": tuple(accepted),
                }
            )
            return SemanticChoiceCompletion(intents=(), prepend_effects=(next_effect,))

        intent = TemptWithReflectionsIntent(
            controller=actor,
            source_ref=source_ref,
            source_object_id=source_oid,
            target_ref=target_ref,
            target_object_id=target_oid,
            accepted_opponents=tuple(accepted),
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())


# ---------------------------------------------------------------------------
# 2. Widespread Panic — shuffle trigger, put card from hand on top
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class WidespreadPanicChoiceHandler:
    operation: str = WIDESPREAD_PANIC_OP
    handler_id: str = WIDESPREAD_PANIC_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.shuffle_hand_to_top"
    rule_references: tuple[str, ...] = ("400.7", "603.2", "701.20")
    capability_dependencies: tuple[str, ...] = (WIDESPREAD_PANIC_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_56_version",
        "_actor",
        "_source_object_id",
        "_source_ref",
        "shuffling_player",
        "chosen_ref",
    )
    private_data: tuple[str, ...] = ("hand",)
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "shuffling_player",
    )
    mutation_path: tuple[str, ...] = ("cards.zone", "players.zones", "players.stats")
    replay_fixture: str = "widespread_panic"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_176",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b4_56_version") != 1:
            raise SemanticChoiceError("Unsupported p2_b4_56_version for Widespread Panic")
        actor = _resolve_actor(effect, context)
        source_oid, source_ref = _resolve_source_ids(effect, context)
        shuffling_player = str(effect.get("shuffling_player") or actor)
        turn_seq = _current_turn_sequence(context)
        hand_refs = legal_cards_for_widespread_panic(context, shuffling_player)

        if not hand_refs:
            intent = WidespreadPanicIntent(
                controller=actor,
                source_ref=source_ref,
                source_object_id=source_oid,
                shuffling_player=shuffling_player,
                chosen_ref=None,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=None,
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="empty_hand",
                    prepend_effects=(),
                ),
            )

        if "chosen_ref" in effect:
            chosen_ref = str(effect.get("chosen_ref") or "")
            if chosen_ref not in hand_refs:
                raise SemanticChoiceError(
                    f"Illegal card choice for {WIDESPREAD_PANIC_NAME}: {chosen_ref}"
                )
            intent = WidespreadPanicIntent(
                controller=actor,
                source_ref=source_ref,
                source_object_id=source_oid,
                shuffling_player=shuffling_player,
                chosen_ref=chosen_ref,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=None,
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="presupplied_hand_card",
                    prepend_effects=(),
                ),
            )

        choice = ObjectChoice(
            field_name="chosen_ref",
            legal_refs=hand_refs,
            zones=("hand",),
            minimum=1,
            maximum=1,
            distinct=True,
        )
        request = SemanticChoiceRequest(
            prompt=(
                f"{WIDESPREAD_PANIC_NAME}: {shuffling_player}, choose a card "
                "from your hand to put on top of your library."
            ),
            choice=choice,
            public_context=FrozenMap(
                {
                    "card_name": WIDESPREAD_PANIC_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "shuffling_player": shuffling_player,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": WIDESPREAD_PANIC_OP,
                    "p2_b4_56_version": 1,
                    "_actor": actor,
                    "_source_object_id": source_oid,
                    "_source_ref": source_ref,
                    "shuffling_player": shuffling_player,
                }
            ),
            preparation_intents=(),
            auto_continue=None,
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        actor = _resolve_actor(effect, context)
        source_oid, source_ref = _resolve_source_ids(effect, context)
        shuffling_player = str(effect.get("shuffling_player") or actor)
        turn_seq = _current_turn_sequence(context)
        hand_refs = legal_cards_for_widespread_panic(context, shuffling_player)
        chosen_ref = _extract_required_ref(response, "chosen_ref")
        if chosen_ref not in hand_refs:
            raise SemanticChoiceError(
                f"Illegal card choice for {WIDESPREAD_PANIC_NAME}: {chosen_ref}"
            )
        intent = WidespreadPanicIntent(
            controller=actor,
            source_ref=source_ref,
            source_object_id=source_oid,
            shuffling_player=shuffling_player,
            chosen_ref=chosen_ref,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())


P2_B4_56_CHOICE_HANDLERS = (
    TemptWithReflectionsChoiceHandler(),
    WidespreadPanicChoiceHandler(),
)

__all__ = [
    "TemptWithReflectionsChoiceHandler",
    "WidespreadPanicChoiceHandler",
    "P2_B4_56_CHOICE_HANDLERS",
]
