"""Semantic choice handlers for Plunge into Darkness (both modes)."""

from __future__ import annotations

from dataclasses import dataclass

from ..semantic_runtime.intents import (
    MoveObjectsSimultaneouslyIntent, PayLifeIntent, RevealLibraryCardsIntent, ZoneMoveIntent,
)
from ..zone_trigger_events import ZoneTransitionKind
from ..replacement.immutable import FrozenMap
from ..rules.plunge_into_darkness import (
    LIFE_PER_CREATURE,
    PAY_LOOK_CAPABILITY,
    PAY_LOOK_HANDLER_ID,
    PAY_LOOK_OPERATION,
    SAC_GAIN_CAPABILITY,
    SAC_GAIN_HANDLER_ID,
    SAC_GAIN_OPERATION,
    validate_life_payment_amount,
    validate_look_pick,
    validate_sacrifice_selection,
)
from .model import (
    AutoContinue,
    ScalarChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


def _controlled_creatures(query, seat: str) -> tuple[str, ...]:
    refs: list[str] = []
    for obj in query.objects(zones=("battlefield",), controller=seat):
        if "creature" in {str(t).lower() for t in obj.types}:
            refs.append(obj.ref)
    return tuple(sorted(refs))


@dataclass(frozen=True, slots=True)
class PlungeSacrificeChoiceHandler:
    operation: str = SAC_GAIN_OPERATION
    handler_id: str = SAC_GAIN_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("608.2h", "701.17a", "119.3")
    capability_dependencies: tuple[str, ...] = (SAC_GAIN_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "schema_version", "player", "controller", "life_per_creature", "stage",
        "_candidates", "_chosen",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("candidates", "life_per_creature")
    mutation_path: tuple[str, ...] = ("MoveObjectsSimultaneouslyIntent", "life")
    replay_fixture: str = "plunge-into-darkness-sac"
    test_modules: tuple[str, ...] = ("tests.test_p1_w1_multi_a",)

    def prepare(self, effect, context):
        controller = effect.get("controller", context.stack_controller)
        life_per = effect.get("life_per_creature", LIFE_PER_CREATURE)
        if type(life_per) is not int or life_per < 0:
            raise SemanticChoiceError("Invalid life per creature")
        stage = effect.get("stage", "choose")
        if stage == "award_life":
            chosen = tuple(effect.get("_chosen") or ())
            # Count creatures that are no longer on the battlefield after sacrifice
            # (covers both normal graveyard moves and exile replacements like Rest in Peace).
            still_on_bf = {obj.ref for obj in context.query.objects(zones=("battlefield",))}
            sacrificed_count = sum(1 for ref in chosen if ref not in still_on_bf)
            if sacrificed_count <= 0 or life_per <= 0:
                return SemanticChoicePreparation(
                    None, FrozenMap(effect),
                    auto_continue=AutoContinue("No creatures were sacrificed; gain 0 life."),
                )
            return SemanticChoicePreparation(
                None, FrozenMap(effect),
                auto_continue=AutoContinue(
                    f"Gain {sacrificed_count * life_per} life for {sacrificed_count} sacrificed creature(s).",
                    prepend_effects=(
                        FrozenMap({"op": "life", "player": controller, "delta": sacrificed_count * life_per}),
                    ),
                ),
            )
        candidates = _controlled_creatures(context.query, controller)
        if not candidates:
            return SemanticChoicePreparation(
                None, FrozenMap(effect),
                auto_continue=AutoContinue("Controller has no creatures to sacrifice."),
            )
        continuation = FrozenMap({
            "op": SAC_GAIN_OPERATION,
            "schema_version": 1,
            "player": controller,
            "controller": controller,
            "life_per_creature": life_per,
            "stage": "choose",
            "_candidates": candidates,
        })
        request = SemanticChoiceRequest(
            prompt=f"Sacrifice any number of creatures. You gain {life_per} life for each creature sacrificed this way.",
            choice=ScalarChoice(field_name="sacrifice", value_type="list", optional=True),
            public_context=FrozenMap({
                "candidates": candidates,
                "life_per_creature": life_per,
            }),
        )
        return SemanticChoicePreparation(request, continuation)

    def complete(self, continuation, response, query):
        eff = continuation.effect
        controller = eff["controller"]
        life_per = eff["life_per_creature"]
        candidates = tuple(eff["_candidates"])
        raw = response.get("sacrifice")
        try:
            chosen = validate_sacrifice_selection(raw, controlled_creatures=candidates)
        except ValueError as exc:
            raise SemanticChoiceError(str(exc)) from exc
        if not chosen:
            return SemanticChoiceCompletion()
        if not set(chosen) <= set(_controlled_creatures(query, controller)):
            raise SemanticChoiceError("Sacrifice requires current controlled creatures")
        movement = MoveObjectsSimultaneouslyIntent(
            actor=controller, object_refs=chosen, expected_zones=("battlefield",),
            destination="graveyard", reason="Sacrifice chosen creatures", controlled_only=True,
            transition_kind=ZoneTransitionKind.SACRIFICE,
        )
        award = FrozenMap({
            "op": SAC_GAIN_OPERATION,
            "schema_version": 1,
            "player": controller,
            "controller": controller,
            "life_per_creature": life_per,
            "stage": "award_life",
            "_chosen": chosen,
        })
        return SemanticChoiceCompletion(intents=(movement,), prepend_effects=(award,))


@dataclass(frozen=True, slots=True)
class PlungePayLifeChoiceHandler:
    operation: str = PAY_LOOK_OPERATION
    handler_id: str = PAY_LOOK_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("119.4", "401.4", "608.2c")
    capability_dependencies: tuple[str, ...] = (PAY_LOOK_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "schema_version", "player", "controller", "stage", "life_paid", "cohort",
    )
    private_data: tuple[str, ...] = ("cohort",)
    projected_fields: tuple[str, ...] = ("stage", "max_payable")
    mutation_path: tuple[str, ...] = (
        "PayLifeIntent", "RevealLibraryCardsIntent", "ZoneMoveIntent", "MoveObjectsSimultaneouslyIntent",
    )
    replay_fixture: str = "plunge-into-darkness-pay-look"
    test_modules: tuple[str, ...] = ("tests.test_p1_w1_multi_a",)

    def prepare(self, effect, context):
        controller = effect.get("controller", context.stack_controller)
        stage = effect.get("stage", "pay_life")
        if stage == "pick":
            cohort = tuple(effect.get("cohort") or ())
            if not cohort:
                return SemanticChoicePreparation(
                    None, FrozenMap(effect),
                    auto_continue=AutoContinue("No cards to look at."),
                )
            continuation = FrozenMap({
                "op": PAY_LOOK_OPERATION,
                "schema_version": 1,
                "player": controller,
                "controller": controller,
                "stage": "pick",
                "life_paid": int(effect.get("life_paid", len(cohort))),
                "cohort": cohort,
            })
            request = SemanticChoiceRequest(
                prompt="Put one of the looked-at cards into your hand and exile the rest.",
                choice=ScalarChoice(field_name="keep", legal_values=cohort),
                public_context=FrozenMap({
                    "stage": "pick",
                    "looked_count": len(cohort),
                }),
            )
            if cohort != tuple(context.query.library_refs(controller, top_first=True)[:len(cohort)]):
                raise SemanticChoiceError("Private library prefix changed")
            look = RevealLibraryCardsIntent(controller, controller, controller, cohort, "Look at paid cards")
            return SemanticChoicePreparation(request, continuation, preparation_intents=(look,))
        max_payable = max(0, int(context.query.player_life_for_payment(controller)))
        continuation = FrozenMap({
            "op": PAY_LOOK_OPERATION,
            "schema_version": 1,
            "player": controller,
            "controller": controller,
            "stage": "pay_life",
        })
        request = SemanticChoiceRequest(
            prompt="Pay any amount of life, then look at that many cards from the top of your library.",
            choice=ScalarChoice(field_name="life_payment", value_type="integer", minimum=0, maximum=max_payable),
            public_context=FrozenMap({
                "stage": "pay_life",
                "max_payable": max_payable,
            }),
        )
        return SemanticChoicePreparation(request, continuation)

    def complete(self, continuation, response, query):
        eff = continuation.effect
        controller = eff["controller"]
        stage = eff["stage"]
        if stage == "pay_life":
            max_payable = max(0, int(query.player_life_for_payment(controller)))
            try:
                amount = validate_life_payment_amount(response.get("life_payment"), max_payable=max_payable)
            except ValueError as exc:
                raise SemanticChoiceError(str(exc)) from exc
            if amount == 0:
                return SemanticChoiceCompletion()
            cohort = tuple(eff.get("cohort") or ())
            if not cohort:
                cohort = tuple(query.library_refs(controller, top_first=True)[:amount])
            payment = PayLifeIntent(controller, controller, amount, "Pay life to look at library cards")
            prepend = []
            if cohort:
                prepend.append(FrozenMap({
                    "op": PAY_LOOK_OPERATION,
                    "schema_version": 1,
                    "player": controller,
                    "controller": controller,
                    "stage": "pick",
                    "life_paid": amount,
                    "cohort": cohort,
                }))
            return SemanticChoiceCompletion(intents=(payment,), prepend_effects=tuple(prepend))
        if stage == "pick":
            cohort = tuple(eff.get("cohort") or ())
            try:
                chosen = validate_look_pick(response.get("keep"), cohort_refs=cohort)
            except ValueError as exc:
                raise SemanticChoiceError(str(exc)) from exc
            if cohort != tuple(query.library_refs(controller, top_first=True)[:len(cohort)]):
                raise SemanticChoiceError("The looked-at cards changed")
            moves = [ZoneMoveIntent(controller, chosen, ("library",), "hand", "Keep a looked-at card",
                                    owned_only=True)]
            rest = tuple(ref for ref in cohort if ref != chosen)
            if rest:
                moves.append(MoveObjectsSimultaneouslyIntent(
                    actor=controller, object_refs=rest, expected_zones=("library",), destination="exile",
                    reason="Exile the remaining looked-at cards", owned_only=True,
                ))
            return SemanticChoiceCompletion(intents=tuple(moves))

        raise SemanticChoiceError(f"Unsupported Plunge into Darkness stage: {stage}")
