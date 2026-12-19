"""Semantic choice handler for Murmurs from Beyond."""

from __future__ import annotations

from dataclasses import dataclass

from ..replacement.immutable import FrozenMap
from ..rules.murmurs_from_beyond import (
    CAPABILITY,
    HANDLER_ID,
    OPERATION,
    opponents_list,
)
from .model import (
    AutoContinue,
    ScalarChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


def _split_effects(controller: str, revealed: tuple[str, ...], grave_ref: str):
    effects = [
        FrozenMap({
            "op": "move", "card": grave_ref, "from": "library", "destination": "graveyard",
            "controller": controller,
        })
    ]
    for ref in revealed:
        if ref == grave_ref:
            continue
        effects.append(FrozenMap({
            "op": "move", "card": ref, "from": "library", "destination": "hand",
            "controller": controller, "private": True,
        }))
    return tuple(effects)


@dataclass(frozen=True, slots=True)
class MurmursFromBeyondChoiceHandler:
    operation: str = OPERATION
    handler_id: str = HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("401.4", "608.2c", "701.16a")
    capability_dependencies: tuple[str, ...] = (CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "schema_version", "player", "controller", "count", "stage", "revealed", "opponent",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("stage", "revealed")
    mutation_path: tuple[str, ...] = ("move",)
    replay_fixture: str = "murmurs-from-beyond"
    test_modules: tuple[str, ...] = ("tests.test_p1_wave13_final_spells",)

    def prepare(self, effect, context):
        stage = effect.get("stage", "start")
        controller = effect.get("controller", context.stack_controller)
        count = int(effect.get("count", 3))
        revealed = tuple(effect.get("revealed") or ())

        if stage == "start":
            if not revealed:
                return SemanticChoicePreparation(
                    None, FrozenMap(effect),
                    auto_continue=AutoContinue("Library is empty; no cards revealed."),
                )
            opps = opponents_list(context.query, controller)
            if not opps:
                return SemanticChoicePreparation(
                    None, FrozenMap(effect),
                    auto_continue=AutoContinue(
                        "No opponent remains; put all revealed cards into hand.",
                        prepend_effects=tuple(
                            FrozenMap({"op": "move", "card": ref, "from": "library", "destination": "hand", "controller": controller, "private": True})
                            for ref in revealed
                        ),
                    ),
                )
            if len(opps) == 1:
                next_eff = FrozenMap({
                    "op": OPERATION, "schema_version": 1, "player": opps[0], "controller": controller,
                    "count": count, "stage": "opponent_pick", "revealed": revealed, "opponent": opps[0],
                })
                return SemanticChoicePreparation(
                    None, FrozenMap(effect),
                    auto_continue=AutoContinue("Sole opponent chooses a card.", prepend_effects=(next_eff,)),
                )
            continuation = FrozenMap({
                "op": OPERATION, "schema_version": 1, "player": controller, "controller": controller,
                "count": count, "stage": "choose_opponent", "revealed": revealed, "opponent": None,
            })
            request = SemanticChoiceRequest(
                prompt="Choose an opponent to choose one of the revealed cards.",
                choice=ScalarChoice(field_name="opponent", legal_values=opps),
                public_context=FrozenMap({"stage": "choose_opponent", "revealed": revealed}),
            )
            return SemanticChoicePreparation(request, continuation)

        if stage == "opponent_pick":
            opponent = effect["opponent"]
            continuation = FrozenMap({**effect, "player": opponent, "stage": "opponent_pick"})
            request = SemanticChoiceRequest(
                prompt=f"Choose one revealed card to put into {controller}'s graveyard (the rest go to hand).",
                choice=ScalarChoice(field_name="card", legal_values=revealed),
                public_context=FrozenMap({"stage": "opponent_pick", "revealed": revealed}),
            )
            return SemanticChoicePreparation(request, continuation)

        raise SemanticChoiceError(f"Unknown Murmurs from Beyond stage: {stage!r}")

    def complete(self, continuation, response, query):
        eff = continuation.effect
        stage = eff["stage"]
        controller = eff["controller"]
        revealed = tuple(eff["revealed"])

        if stage == "choose_opponent":
            opps = opponents_list(query, controller)
            chosen_opp = response.get("opponent")
            if chosen_opp not in opps:
                raise SemanticChoiceError("Choose an active opponent")
            next_eff = FrozenMap({
                **eff, "player": chosen_opp, "opponent": chosen_opp, "stage": "opponent_pick",
            })
            return SemanticChoiceCompletion(prepend_effects=(next_eff,))

        if stage == "opponent_pick":
            chosen_ref = response.get("card")
            if chosen_ref not in revealed:
                raise SemanticChoiceError("Choose one of the revealed cards")
            return SemanticChoiceCompletion(
                prepend_effects=_split_effects(controller, revealed, chosen_ref)
            )

        raise SemanticChoiceError(f"Unknown Murmurs from Beyond completion stage: {stage!r}")
