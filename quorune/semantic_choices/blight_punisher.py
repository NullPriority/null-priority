"""Rottenmouth Viper blight-counter repeating opponent punisher choice handlers."""

from __future__ import annotations

from dataclasses import dataclass

from ..object_predicate import ObjectQuerySpec
from ..replacement.immutable import FrozenMap
from ..rules.rottenmouth_viper import (
    BLIGHT_PUNISHER_CAPABILITY,
    BLIGHT_PUNISHER_OP,
    BLIGHT_PUNISHER_STEP_OP,
)
from .model import (
    AutoContinue,
    ScalarChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


def _blight_count(context) -> int:
    row = context.query.object(context.source_ref, zones=("battlefield",))
    if row is not None:
        return max(0, int(row.counters.get("blight", 0)))
    return 0


def _nonland_permanents(query, seat: str):
    return [
        row
        for row in query.objects(zones=("battlefield",), controller=seat)
        if not row.phased_out and "land" not in row.types
    ]


def _hand_card_refs(query, seat: str):
    return query.objects(zones=("hand",), owner=seat)


@dataclass(frozen=True, slots=True)
class BlightPunisherDispatchHandler:
    operation: str = BLIGHT_PUNISHER_OP
    handler_id: str = "choice.trigger.blight-punisher-dispatch.v1"
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("101.4", "608.2c", "608.2h", "701.17", "701.8")
    capability_dependencies: tuple[str, ...] = (BLIGHT_PUNISHER_CAPABILITY,)
    continuation_fields: tuple[str, ...] = ("schema_version",)
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ()
    mutation_path: tuple[str, ...] = (BLIGHT_PUNISHER_STEP_OP,)
    replay_fixture: str = "rottenmouth-viper-blight-punisher"
    test_modules: tuple[str, ...] = ("tests.test_p1_res2a_rottenmouth_viper",)

    def prepare(self, effect, context):
        if (
            set(effect) != {"op", "schema_version"}
            or effect.get("op") != BLIGHT_PUNISHER_OP
            or type(effect.get("schema_version")) is not int
            or effect["schema_version"] != 1
        ):
            raise SemanticChoiceError("Blight punisher dispatch effect is malformed")
        rounds = _blight_count(context)
        opponents = [
            seat
            for seat in context.query.apnap_order
            if seat != context.stack_controller and seat in context.query.active_seats
        ]
        if rounds <= 0 or not opponents:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(effect),
                auto_continue=AutoContinue(reason="No blight counters or active opponents remain."),
            )
        steps = tuple(
            FrozenMap({"op": BLIGHT_PUNISHER_STEP_OP, "schema_version": 1, "player": seat})
            for _ in range(rounds)
            for seat in opponents
        )
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=FrozenMap(effect),
            auto_continue=AutoContinue(
                reason="Resolve blight punisher choices once per blight counter in APNAP order.",
                prepend_effects=steps,
            ),
        )

    def complete(self, continuation, response, query):
        raise SemanticChoiceError("Blight punisher dispatch has no separate choice")


@dataclass(frozen=True, slots=True)
class BlightPunisherOpponentChoiceHandler:
    operation: str = BLIGHT_PUNISHER_STEP_OP
    handler_id: str = "choice.trigger.blight-punisher-opponent.v1"
    schema_version: int = 1
    requires_round_responder: bool = True
    rule_references: tuple[str, ...] = ("119.3", "608.2d", "701.8", "701.17")
    capability_dependencies: tuple[str, ...] = (BLIGHT_PUNISHER_CAPABILITY,)
    continuation_fields: tuple[str, ...] = ("schema_version", "player")
    private_data: tuple[str, ...] = ("opponent hand",)
    projected_fields: tuple[str, ...] = ("prompt", "legal_actions.choice_schema.legal_values")
    mutation_path: tuple[str, ...] = ("life", "choose_cards_apnap")
    replay_fixture: str = "rottenmouth-viper-blight-punisher"
    test_modules: tuple[str, ...] = ("tests.test_p1_res2a_rottenmouth_viper",)

    def prepare(self, effect, context):
        if (
            set(effect) != {"op", "schema_version", "player"}
            or effect.get("op") != BLIGHT_PUNISHER_STEP_OP
            or type(effect.get("schema_version")) is not int
            or effect["schema_version"] != 1
            or type(effect.get("player")) is not str
            or not effect["player"]
        ):
            raise SemanticChoiceError("Blight punisher opponent choice is malformed")
        player = effect["player"]
        if player not in context.query.active_seats:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(effect),
                auto_continue=AutoContinue(reason="Opponent is no longer active."),
            )
        options = ["lose_life"]
        if _nonland_permanents(context.query, player):
            options.append("sacrifice")
        if _hand_card_refs(context.query, player):
            options.append("discard")
        if len(options) == 1:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(effect),
                auto_continue=AutoContinue(
                    reason="Opponent has no nonland permanent to sacrifice or card to discard; loses 4 life.",
                    prepend_effects=(FrozenMap({"op": "life", "player": player, "delta": -4}),),
                ),
            )
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt="Lose 4 life unless you sacrifice a nonland permanent or discard a card.",
                choice=ScalarChoice("choice", legal_values=tuple(options)),
                public_context=FrozenMap({
                    "stack": context.stack_ref,
                    "operation": BLIGHT_PUNISHER_STEP_OP,
                    "player": player,
                    "options": options,
                }),
            ),
            continuation_effect=FrozenMap(effect),
        )

    def complete(self, continuation, response, query):
        player = continuation.effect.get("player")
        controller = continuation.semantic_frame.controller
        if type(player) is not str or player not in query.active_seats:
            return SemanticChoiceCompletion()
        choice = response.get("choice")
        if choice == "lose_life":
            return SemanticChoiceCompletion(
                prepend_effects=(FrozenMap({"op": "life", "player": player, "delta": -4}),),
            )
        if choice == "sacrifice":
            if not _nonland_permanents(query, player):
                raise SemanticChoiceError("Opponent controls no nonland permanent to sacrifice")
            return SemanticChoiceCompletion(
                prepend_effects=(
                    FrozenMap({
                        "op": "choose_cards_apnap",
                        "actor": controller,
                        "players": [player],
                        "zone": "battlefield",
                        "predicate": ObjectQuerySpec(zones=("battlefield",), excluded_types=("land",)).to_dict(),
                        "count": 1,
                        "then": "sacrifice",
                        "prompt": "Choose a nonland permanent to sacrifice.",
                    }),
                ),
            )
        if choice == "discard":
            if not _hand_card_refs(query, player):
                raise SemanticChoiceError("Opponent has no card to discard")
            return SemanticChoiceCompletion(
                prepend_effects=(
                    FrozenMap({
                        "op": "choose_cards_apnap",
                        "actor": controller,
                        "players": [player],
                        "zone": "hand",
                        "predicate": ObjectQuerySpec(zones=("hand",)).to_dict(),
                        "count": 1,
                        "then": "discard",
                        "hidden": True,
                        "prompt": "Choose a card to discard.",
                    }),
                ),
            )
        raise SemanticChoiceError("Invalid blight punisher choice")
