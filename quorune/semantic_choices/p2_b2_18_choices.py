"""Stage B semantic choice handlers for P2 Batch 2 ``p2-sb-33`` (``p2-b2-18``).

Covers:
1. The Master, Formed Anew — ``MasterFormedAnewBodyThiefChoiceHandler``
   Optional cast trigger: exile a creature you control and put a takeover counter on it.
2. The Master, Gallifrey's End — Make Them Pay:
   - ``MasterGallifreyExileChoiceHandler``: optional exile of the dying nontoken artifact creature
   - ``MasterGallifreyOpponentSelectChoiceHandler``: choose among opponents tied for most life
   - ``MasterGallifreyVillainousChoiceHandler`` (``requires_round_responder=True``):
     chosen opponent faces a villainous choice — lose 4 life, or controller creates a token copy.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b2_18_runtime import (
    BODY_THIEF_HANDLER_ID,
    BODY_THIEF_OP,
    BODY_THIEF_RUNTIME_DEPS,
    MAKE_THEM_PAY_HANDLER_ID,
    MAKE_THEM_PAY_OP,
    MAKE_THEM_PAY_OPPONENT_HANDLER_ID,
    MAKE_THEM_PAY_OPPONENT_OP,
    MAKE_THEM_PAY_RUNTIME_DEPS,
    MAKE_THEM_PAY_VILLAINOUS_HANDLER_ID,
    MAKE_THEM_PAY_VILLAINOUS_OP,
    MasterFormedAnewBodyThiefIntent,
    MasterGallifreyExileIntent,
    MasterGallifreyTokenCopyIntent,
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


def _eligible_body_thief_creatures(query: Any, player: str) -> FrozenMap:
    rows: dict[str, str] = {}
    for row in query.objects(zones=("battlefield",), controller=player):
        if row.phased_out:
            continue
        types = {str(t).casefold() for t in row.types}
        if "creature" in types:
            rows[row.ref] = row.logical_object_id
    return FrozenMap(rows)


@dataclass(frozen=True, slots=True)
class MasterFormedAnewBodyThiefChoiceHandler:
    operation: str = BODY_THIEF_OP
    handler_id: str = BODY_THIEF_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("406.1", "603.2", "608.2h")
    capability_dependencies: tuple[str, ...] = BODY_THIEF_RUNTIME_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b2_18_version",
        "player",
        "optional",
        "counter",
        "_candidates",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "prompt",
        "legal_actions.choice_schema.legal_refs",
    )
    mutation_path: tuple[str, ...] = ("ZoneMoveIntent(exile) with EffectEntryCounter(takeover)",)
    replay_fixture: str = "the-master-formed-anew"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_33",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        player = effect.get("player")
        counter = str(effect.get("counter") or "takeover")
        if (
            type(player) is not str
            or player != context.actor
            or player not in context.query.active_seats
            or counter != "takeover"
        ):
            raise SemanticChoiceError("Body Thief effect is malformed")
        candidates = _eligible_body_thief_creatures(context.query, player)
        if not candidates:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                auto_continue=AutoContinue(reason="No creature you control to exile with a takeover counter."),
            )
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt="Body Thief — You may exile a creature you control and put a takeover counter on it.",
                choice=ObjectChoice(
                    "cards",
                    tuple(sorted(candidates)),
                    ("battlefield",),
                    minimum=0,
                    maximum=1,
                    optional=True,
                ),
            ),
            continuation_effect=FrozenMap({**dict(effect), "_candidates": candidates}),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        effect = continuation.effect
        player = effect.get("player")
        counter = str(effect.get("counter") or "takeover")
        candidates = effect.get("_candidates")
        if (
            type(player) is not str
            or player not in query.active_seats
            or counter != "takeover"
            or not isinstance(candidates, Mapping)
        ):
            raise SemanticChoiceError("Body Thief continuation is invalid")
        selected = response.get("cards", ())
        if not isinstance(selected, (list, tuple)) or len(selected) > 1:
            raise SemanticChoiceError("Choose at most one creature you control")
        if not selected:
            return SemanticChoiceCompletion()
        ref = selected[0]
        if type(ref) is not str or ref not in candidates:
            raise SemanticChoiceError(f"Card {ref!r} is not a legal Body Thief creature")
        expected_logical = candidates[ref]
        row = query.object(ref, zones=("battlefield",))
        if (
            row is None
            or row.phased_out
            or row.controller != player
            or row.logical_object_id != expected_logical
            or "creature" not in {str(t).casefold() for t in row.types}
        ):
            return SemanticChoiceCompletion()
        intent = MasterFormedAnewBodyThiefIntent(
            actor=player,
            stack_ref=continuation.stack_ref,
            card_ref=ref,
            expected_logical_object_id=expected_logical,
            counter=counter,
            reason="The Master, Formed Anew — Body Thief",
        )
        return SemanticChoiceCompletion(intents=(intent,))


# ---------------------------------------------------------------------------
# The Master, Gallifrey's End — Make Them Pay
# ---------------------------------------------------------------------------


def _highest_life_opponents(query: Any, controller: str) -> tuple[str, ...]:
    opponents = [seat for seat in query.active_seats if seat != controller]
    if not opponents:
        return ()
    # Read life totals from query.players / query._host.state.players
    life_by_seat: dict[str, int] = {}
    for seat in opponents:
        life = query.player_life(seat) if hasattr(query, "player_life") else None
        if type(life) is not int:
            player_row = query.player(seat) if hasattr(query, "player") else None
            life = player_row.life if player_row is not None else 0
        life_by_seat[seat] = life
    max_life = max(life_by_seat.values())
    return tuple(sorted(seat for seat, life in life_by_seat.items() if life == max_life))


@dataclass(frozen=True, slots=True)
class MasterGallifreyExileChoiceHandler:
    operation: str = MAKE_THEM_PAY_OP
    handler_id: str = MAKE_THEM_PAY_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("603.2", "608.2h", "701.55")
    capability_dependencies: tuple[str, ...] = MAKE_THEM_PAY_RUNTIME_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b2_18_version",
        "player",
        "dying_card_ref",
        "dying_logical_object_id",
        "dying_zone_change_counter",
        "life_loss",
        "optional",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("prompt", "legal_actions.choice_schema.legal_values")
    mutation_path: tuple[str, ...] = ("ZoneMoveIntent(exile)", "villainous_choice")
    replay_fixture: str = "the-master-gallifreys-end"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_33",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        player = effect.get("player")
        dying_ref = str(effect.get("dying_card_ref") or "")
        if type(player) is not str or player != context.actor or player not in context.query.active_seats:
            raise SemanticChoiceError("Make Them Pay effect is malformed")
        row = context.query.object(dying_ref, zones=("graveyard",)) if dying_ref else None
        if row is None or not getattr(row, "is_card_object", True):
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                auto_continue=AutoContinue(reason="The artifact creature card is no longer in the graveyard."),
            )
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt="Make Them Pay — You may exile the artifact creature card from your graveyard.",
                choice=ScalarChoice("value", ("exile", "decline")),
                public_context=FrozenMap({"card": dying_ref}),
            ),
            continuation_effect=FrozenMap({
                **dict(effect),
                "dying_logical_object_id": row.logical_object_id,
                "dying_zone_change_counter": row.zone_change_counter,
            }),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        effect = continuation.effect
        player = effect.get("player")
        choice = response.get("value")
        if choice not in ("exile", "decline"):
            raise SemanticChoiceError("Choose 'exile' or 'decline'")
        if choice == "decline":
            return SemanticChoiceCompletion()
        dying_ref = str(effect.get("dying_card_ref") or "")
        dying_logical = str(effect.get("dying_logical_object_id") or "")
        dying_zcc = effect.get("dying_zone_change_counter")
        row = query.object(dying_ref, zones=("graveyard",)) if dying_ref else None
        if row is None or row.logical_object_id != dying_logical:
            return SemanticChoiceCompletion()
        exile_intent = MasterGallifreyExileIntent(
            actor=player,
            stack_ref=continuation.stack_ref,
            card_ref=dying_ref,
            expected_logical_object_id=dying_logical,
            expected_zone_change_counter=dying_zcc if type(dying_zcc) is int else None,
            reason="The Master, Gallifrey's End — Make Them Pay",
        )
        # Note: ZoneMoveIntent increments logical_object_id generation by 1 when moving graveyard -> exile
        physical, sep, gen_str = dying_logical.rpartition("@")
        exiled_logical = f"{physical}@{int(gen_str) + 1}" if (sep and gen_str.isdigit()) else dying_logical
        tied = _highest_life_opponents(query, player)
        if not tied:
            return SemanticChoiceCompletion(intents=(exile_intent,))
        life_loss = int(effect.get("life_loss", 4))
        if len(tied) == 1:
            next_effect = FrozenMap({
                "op": MAKE_THEM_PAY_VILLAINOUS_OP,
                "p2_b2_18_version": 1,
                "controller": player,
                "player": tied[0],
                "exiled_card_ref": dying_ref,
                "exiled_logical_object_id": exiled_logical,
                "life_loss": life_loss,
                "stack_ref": continuation.stack_ref,
            })
        else:
            next_effect = FrozenMap({
                "op": MAKE_THEM_PAY_OPPONENT_OP,
                "p2_b2_18_version": 1,
                "player": player,
                "candidates": tied,
                "exiled_card_ref": dying_ref,
                "exiled_logical_object_id": exiled_logical,
                "life_loss": life_loss,
                "stack_ref": continuation.stack_ref,
            })
        return SemanticChoiceCompletion(intents=(exile_intent,), prepend_effects=(next_effect,))


@dataclass(frozen=True, slots=True)
class MasterGallifreyOpponentSelectChoiceHandler:
    operation: str = MAKE_THEM_PAY_OPPONENT_OP
    handler_id: str = MAKE_THEM_PAY_OPPONENT_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("603.2", "701.55")
    capability_dependencies: tuple[str, ...] = MAKE_THEM_PAY_RUNTIME_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b2_18_version",
        "player",
        "candidates",
        "exiled_card_ref",
        "exiled_logical_object_id",
        "life_loss",
        "stack_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("prompt", "legal_actions.choice_schema.legal_values")
    mutation_path: tuple[str, ...] = ("select_opponent",)
    replay_fixture: str = "the-master-gallifreys-end"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_33",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        player = effect.get("player")
        candidates = tuple(effect.get("candidates") or ())
        if type(player) is not str or player != context.actor or not candidates:
            raise SemanticChoiceError("Make Them Pay opponent selection is malformed")
        active_candidates = tuple(seat for seat in candidates if seat in context.query.active_seats)
        if not active_candidates:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                auto_continue=AutoContinue(reason="No eligible opponent remains."),
            )
        if len(active_candidates) == 1:
            next_effect = FrozenMap({
                "op": MAKE_THEM_PAY_VILLAINOUS_OP,
                "p2_b2_18_version": 1,
                "controller": player,
                "player": active_candidates[0],
                "exiled_card_ref": effect["exiled_card_ref"],
                "exiled_logical_object_id": effect["exiled_logical_object_id"],
                "life_loss": int(effect.get("life_loss", 4)),
                "stack_ref": effect["stack_ref"],
            })
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                auto_continue=AutoContinue(
                    reason=f"Only {active_candidates[0]} has the most life.",
                    prepend_effects=(next_effect,),
                ),
            )
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt="Choose an opponent with the most life among your opponents to face a villainous choice.",
                choice=ScalarChoice("value", active_candidates),
            ),
            continuation_effect=FrozenMap(dict(effect)),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        del query
        effect = continuation.effect
        candidates = tuple(effect.get("candidates") or ())
        chosen = response.get("value")
        if chosen not in candidates:
            raise SemanticChoiceError(f"Opponent {chosen!r} is not tied for the most life")
        next_effect = FrozenMap({
            "op": MAKE_THEM_PAY_VILLAINOUS_OP,
            "p2_b2_18_version": 1,
            "controller": effect["player"],
            "player": chosen,
            "exiled_card_ref": effect["exiled_card_ref"],
            "exiled_logical_object_id": effect["exiled_logical_object_id"],
            "life_loss": int(effect.get("life_loss", 4)),
            "stack_ref": effect["stack_ref"],
        })
        return SemanticChoiceCompletion(prepend_effects=(next_effect,))


@dataclass(frozen=True, slots=True)
class MasterGallifreyVillainousChoiceHandler:
    requires_round_responder: bool = True
    operation: str = MAKE_THEM_PAY_VILLAINOUS_OP
    handler_id: str = MAKE_THEM_PAY_VILLAINOUS_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("701.55a", "701.55b", "707.2")
    capability_dependencies: tuple[str, ...] = MAKE_THEM_PAY_RUNTIME_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b2_18_version",
        "controller",
        "player",
        "exiled_card_ref",
        "exiled_logical_object_id",
        "life_loss",
        "stack_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("prompt", "legal_actions.choice_schema.legal_values")
    mutation_path: tuple[str, ...] = ("life_loss_4", "create_token_copy")
    replay_fixture: str = "the-master-gallifreys-end"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_33",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        opponent = effect.get("player")
        controller = effect.get("controller")
        if (
            type(opponent) is not str
            or opponent != context.actor
            or opponent not in context.query.active_seats
            or type(controller) is not str
        ):
            raise SemanticChoiceError("Wrong responder for Make Them Pay villainous choice")
        life_loss = int(effect.get("life_loss", 4))
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    f"Face a villainous choice: lose {life_loss} life, "
                    f"or {controller} creates a token that's a copy of the exiled artifact creature."
                ),
                choice=ScalarChoice("value", ("lose_4_life", "create_token_copy")),
                public_context=FrozenMap({
                    "controller": controller,
                    "exiled_card_ref": effect["exiled_card_ref"],
                    "life_loss": life_loss,
                }),
            ),
            continuation_effect=FrozenMap(dict(effect)),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        del query
        effect = continuation.effect
        opponent = effect["player"]
        controller = effect["controller"]
        life_loss = int(effect.get("life_loss", 4))
        choice = response.get("value")
        if choice == "lose_4_life":
            return SemanticChoiceCompletion(
                prepend_effects=(
                    FrozenMap({"op": "life", "player": opponent, "delta": -life_loss}),
                ),
            )
        if choice == "create_token_copy":
            intent = MasterGallifreyTokenCopyIntent(
                actor=controller,
                stack_ref=effect["stack_ref"],
                card_ref=effect["exiled_card_ref"],
                expected_logical_object_id=effect["exiled_logical_object_id"],
                reason="The Master, Gallifrey's End — Make Them Pay",
            )
            return SemanticChoiceCompletion(intents=(intent,))
        raise SemanticChoiceError("Choose 'lose_4_life' or 'create_token_copy'")


P2_B2_18_CHOICE_HANDLERS = (
    MasterFormedAnewBodyThiefChoiceHandler(),
    MasterGallifreyExileChoiceHandler(),
    MasterGallifreyOpponentSelectChoiceHandler(),
    MasterGallifreyVillainousChoiceHandler(),
)

__all__ = [
    "MasterFormedAnewBodyThiefChoiceHandler",
    "MasterGallifreyExileChoiceHandler",
    "MasterGallifreyOpponentSelectChoiceHandler",
    "MasterGallifreyVillainousChoiceHandler",
    "P2_B2_18_CHOICE_HANDLERS",
]
