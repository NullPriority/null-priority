"""Semantic choice handler for Hostile Negotiations (3-stage private/public pile split)."""

from __future__ import annotations

from dataclasses import dataclass

from ..replacement.immutable import FrozenMap
from ..rules.hostile_negotiations import (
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


def _finalize_effects(controller: str, chosen_pile: str, pile_1: tuple[str, ...], pile_2: tuple[str, ...], life_loss: int):
    hand_pile = pile_1 if chosen_pile == "pile_1" else pile_2
    grave_pile = pile_2 if chosen_pile == "pile_1" else pile_1
    effects = []
    # Hand pile goes to controller's hand WITHOUT revealing face-down identities to opponents.
    for ref in hand_pile:
        effects.append(FrozenMap({
            "op": "move", "card": ref, "from": "exile", "destination": "hand",
            "controller": controller, "private": True,
        }))
    for ref in grave_pile:
        effects.append(FrozenMap({
            "op": "move", "card": ref, "from": "exile", "destination": "graveyard",
            "controller": controller,
        }))
    if life_loss > 0:
        effects.append(FrozenMap({"op": "life", "player": controller, "delta": -life_loss}))
    return tuple(effects)


@dataclass(frozen=True, slots=True)
class HostileNegotiationsChoiceHandler:
    operation: str = OPERATION
    handler_id: str = HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("119.3", "406.3", "608.2c", "708.5")
    capability_dependencies: tuple[str, ...] = (CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "schema_version", "player", "controller", "pile_size", "life_loss",
        "stage", "pile_1", "pile_2", "face_up_pile", "opponent",
    )
    private_data: tuple[str, ...] = ("face-down pile contents",)
    projected_fields: tuple[str, ...] = ("stage", "face_up_pile", "pile_1_count", "pile_2_count", "face_up_cards")
    mutation_path: tuple[str, ...] = ("move", "life")
    replay_fixture: str = "hostile-negotiations"
    test_modules: tuple[str, ...] = ("tests.test_p1_wave12_heavyweights",)

    def prepare(self, effect, context):
        stage = effect.get("stage", "start")
        controller = effect.get("controller", context.stack_controller)
        pile_size = int(effect.get("pile_size", 3))
        life_loss = int(effect.get("life_loss", 3))
        pile_1 = tuple(effect.get("pile_1") or ())
        pile_2 = tuple(effect.get("pile_2") or ())

        if stage == "start":
            # Library top cards must already be exiled into pile_1 / pile_2 by bind/execute;
            # if not yet exiled, emit auto-continue marker after caller exiles or handle empty library.
            if not pile_1 and not pile_2:
                return SemanticChoicePreparation(
                    None, FrozenMap(effect),
                    auto_continue=AutoContinue(
                        "Library empty; lose life.",
                        prepend_effects=((FrozenMap({"op": "life", "player": controller, "delta": -life_loss}),) if life_loss > 0 else ()),
                    ),
                )
            continuation = FrozenMap({
                "op": OPERATION, "schema_version": 1, "player": controller, "controller": controller,
                "pile_size": pile_size, "life_loss": life_loss, "stage": "reveal",
                "pile_1": pile_1, "pile_2": pile_2, "face_up_pile": None, "opponent": None,
            })
            # Controller privately sees both piles (never exposed in public_context!).
            request = SemanticChoiceRequest(
                prompt="Choose a face-down pile to turn face up.",
                choice=ScalarChoice(field_name="choice", legal_values=("pile_1", "pile_2")),
                public_context=FrozenMap({
                    "stage": "reveal",
                    "pile_1_count": len(pile_1),
                    "pile_2_count": len(pile_2),
                }),
            )
            return SemanticChoicePreparation(request, continuation)

        if stage == "choose_opponent":
            face_up = effect["face_up_pile"]
            opps = opponents_list(context.query, controller)
            if not opps:
                return SemanticChoicePreparation(
                    None, FrozenMap(effect),
                    auto_continue=AutoContinue(
                        "No opponent remains; put face-up pile into hand.",
                        prepend_effects=_finalize_effects(controller, face_up, pile_1, pile_2, life_loss),
                    ),
                )
            if len(opps) == 1:
                next_eff = FrozenMap({**effect, "player": opps[0], "opponent": opps[0], "stage": "opponent_pick"})
                return SemanticChoicePreparation(
                    None, FrozenMap(effect),
                    auto_continue=AutoContinue("Only one opponent can choose.", prepend_effects=(next_eff,)),
                )
            continuation = FrozenMap({**effect, "player": controller, "stage": "choose_opponent"})
            request = SemanticChoiceRequest(
                prompt="Choose an opponent to pick a pile.",
                choice=ScalarChoice(field_name="opponent", legal_values=opps),
                public_context=FrozenMap({
                    "stage": "choose_opponent",
                    "face_up_pile": face_up,
                    "pile_1_count": len(pile_1),
                    "pile_2_count": len(pile_2),
                }),
            )
            return SemanticChoicePreparation(request, continuation)

        if stage == "opponent_pick":
            face_up = effect["face_up_pile"]
            opponent = effect["opponent"]
            face_up_cards = pile_1 if face_up == "pile_1" else pile_2
            # Privacy invariant: opponent ONLY sees face_up_cards and counts — NEVER the face-down pile refs!
            continuation = FrozenMap({**effect, "player": opponent, "stage": "opponent_pick"})
            request = SemanticChoiceRequest(
                prompt=f"Choose a pile for {controller}'s hand (the other goes to their graveyard).",
                choice=ScalarChoice(field_name="choice", legal_values=("pile_1", "pile_2")),
                public_context=FrozenMap({
                    "stage": "opponent_pick",
                    "face_up_pile": face_up,
                    "face_up_cards": tuple(face_up_cards),
                    "pile_1_count": len(pile_1),
                    "pile_2_count": len(pile_2),
                }),
            )
            return SemanticChoicePreparation(request, continuation)

        raise SemanticChoiceError(f"Unknown Hostile Negotiations stage: {stage!r}")

    def complete(self, continuation, response, query):
        eff = continuation.effect
        stage = eff["stage"]
        controller = eff["controller"]
        pile_1 = tuple(eff["pile_1"])
        pile_2 = tuple(eff["pile_2"])
        life_loss = int(eff["life_loss"])

        if stage == "reveal":
            face_up = response.get("choice")
            if face_up not in ("pile_1", "pile_2"):
                raise SemanticChoiceError("Choose pile_1 or pile_2 to turn face up")
            opps = opponents_list(query, controller)
            if not opps:
                return SemanticChoiceCompletion(
                    prepend_effects=_finalize_effects(controller, face_up, pile_1, pile_2, life_loss)
                )
            if len(opps) == 1:
                next_eff = FrozenMap({
                    **eff, "player": opps[0], "opponent": opps[0],
                    "face_up_pile": face_up, "stage": "opponent_pick",
                })
            else:
                next_eff = FrozenMap({
                    **eff, "player": controller, "face_up_pile": face_up, "stage": "choose_opponent",
                })
            return SemanticChoiceCompletion(prepend_effects=(next_eff,))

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
            chosen_pile = response.get("choice")
            if chosen_pile not in ("pile_1", "pile_2"):
                raise SemanticChoiceError("Choose pile_1 or pile_2")
            return SemanticChoiceCompletion(
                prepend_effects=_finalize_effects(controller, chosen_pile, pile_1, pile_2, life_loss)
            )

        raise SemanticChoiceError(f"Unknown Hostile Negotiations completion stage: {stage!r}")
