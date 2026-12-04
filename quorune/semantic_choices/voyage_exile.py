"""Present the upkeep exile and the granted land-entry voyage alternatives."""

from dataclasses import dataclass

from ..replacement.immutable import FrozenMap
from ..rules.voyage_exile import APPLY, CAPABILITY, OFFER, upkeep_offer, visit_offer
from .model import (
    AutoContinue, ScalarChoice, SemanticChoiceCompletion, SemanticChoiceError,
    SemanticChoicePreparation, SemanticChoiceRequest,
)


def _instruction(effect):
    expected = upkeep_offer() if effect.get("phase") == "depart" else visit_offer()
    if type(effect.get("schema_version")) is not int or effect != expected:
        raise SemanticChoiceError("Voyage requires one exact original choice")
    return expected["phase"]


@dataclass(frozen=True, slots=True)
class VoyageExileChoiceHandler:
    operation: str = OFFER
    handler_id: str = "choice.exile.voyage.v1"
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 109.5", "CR 400.7", "CR 603.4", "CR 608.2d", "CR 122.6a")
    capability_dependencies: tuple[str, ...] = (CAPABILITY,)
    continuation_fields: tuple[str, ...] = ("schema_version", "phase", "source", "incarnation")
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("prompt", "legal_actions.choice_schema", "source")
    mutation_path: tuple[str, ...] = ("SemanticChoiceCompletion.prepend_effects", "resolve_voyage_choice")
    replay_fixture: str = "voyage-exile-land-entry"
    test_modules: tuple[str, ...] = ("tests.test_ordinary_saddle",)

    def prepare(self, effect, context):
        phase = _instruction(effect)
        zone = "battlefield" if phase == "depart" else "exile"
        source = context.query.object(context.source_ref, zones=(zone,)) if context.source_ref is not None else None
        if source is None or source.phased_out or source.logical_object_id != context.source_logical_object_id:
            return SemanticChoicePreparation(
                request=None, continuation_effect=FrozenMap(effect),
                auto_continue=AutoContinue("The original voyage object is no longer available"),
            )
        prompt = "Exile this permanent for a voyage?" if phase == "depart" else "Place a voyage counter or return this card?"
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=prompt, choice=ScalarChoice("choice", ("apply", "decline")),
                public_context=FrozenMap({"stack": context.stack_ref, "source": source.ref, "operation": OFFER}),
            ),
            continuation_effect=FrozenMap({**effect, "source": source.ref, "incarnation": source.logical_object_id}),
        )

    def complete(self, continuation, response, query):
        sealed = continuation.effect
        phase = _instruction({key: value for key, value in sealed.items() if key not in {"source", "incarnation"}})
        outcome = response.get("choice")
        if type(outcome) is not str or outcome not in {"apply", "decline"}:
            raise SemanticChoiceError("Choose apply or decline for the voyage")
        if phase == "depart" and outcome == "decline":
            return SemanticChoiceCompletion()
        action = "exile" if phase == "depart" else "voyage" if outcome == "apply" else "return"
        effects = [FrozenMap({"op": APPLY, "schema_version": 1, "action": action})]
        if action == "return":
            source = query.object(sealed["source"], zones=("exile",))
            if source is None or source.logical_object_id != sealed["incarnation"]:
                return SemanticChoiceCompletion()
            amount = source.counters.get("voyage", 0)
            if amount:
                effects.append(FrozenMap({"op": "draw", "player": continuation.semantic_frame.controller,
                                          "count": amount, "private": True}))
        return SemanticChoiceCompletion(prepend_effects=tuple(effects))
