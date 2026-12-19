"""Semantic choice handler for Descendants' Fury optional batch-participant sacrifice."""

from __future__ import annotations

from dataclasses import dataclass

from ..replacement.immutable import FrozenMap
from ..rules.descendants_fury import CAPABILITY, SACRIFICE_HANDLER_ID, SACRIFICE_OPERATION
from .model import (
    AutoContinue,
    ScalarChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


def _live_controlled_creature_refs(query, seat: str, candidate_refs: tuple[str, ...]) -> tuple[str, ...]:
    live: list[str] = []
    seen: set[str] = set()
    for ref in candidate_refs:
        if type(ref) is not str or not ref or ref in seen:
            continue
        obj = query.object(ref, zones=("battlefield",))
        if obj is None or obj.controller != seat:
            continue
        if "creature" not in {str(t).lower() for t in obj.types}:
            continue
        seen.add(ref)
        live.append(ref)
    return tuple(sorted(live))


@dataclass(frozen=True, slots=True)
class DescendantsFurySacrificeChoiceHandler:
    operation: str = SACRIFICE_OPERATION
    handler_id: str = SACRIFICE_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("603.2c", "608.2h", "701.17a", "701.20a")
    capability_dependencies: tuple[str, ...] = (CAPABILITY,)
    continuation_fields: tuple[str, ...] = ("schema_version", "player", "stage", "_candidates")
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("candidates",)
    mutation_path: tuple[str, ...] = ("sacrifice", "reveal_until_shared_type")
    replay_fixture: str = "descendants-fury-combat-sacrifice"
    test_modules: tuple[str, ...] = ("tests.test_p1_w2_fury_ooze",)

    def prepare(self, effect, context):
        actor = effect.get("player") or context.actor
        if type(actor) is not str or not actor:
            raise SemanticChoiceError("Descendants' Fury requires a resolved controller seat")
        raw_candidates = tuple(effect.get("candidates") or ())
        candidates = _live_controlled_creature_refs(context.query, actor, raw_candidates)
        if not candidates:
            return SemanticChoicePreparation(
                None,
                FrozenMap(effect),
                auto_continue=AutoContinue("No creatures that dealt combat damage remain under your control."),
            )
        continuation = FrozenMap({
            "op": SACRIFICE_OPERATION,
            "schema_version": 1,
            "player": actor,
            "stage": "choose",
            "_candidates": candidates,
        })
        legal_values = ("decline", *candidates)
        request = SemanticChoiceRequest(
            prompt="You may sacrifice one creature that dealt combat damage to reveal a creature sharing a type.",
            choice=ScalarChoice(field_name="creature", value_type="str", legal_values=legal_values),
            public_context=FrozenMap({"candidates": candidates}),
        )
        return SemanticChoicePreparation(request, continuation)

    def complete(self, continuation, response, query):
        eff = continuation.effect
        actor = eff["player"]
        candidates = tuple(eff["_candidates"])
        chosen = response.get("creature")
        if chosen == "decline":
            return SemanticChoiceCompletion(prepend_effects=())
        if type(chosen) is not str or chosen not in set(candidates):
            raise SemanticChoiceError("Must choose decline or a creature that dealt combat damage in this batch")
        obj = query.object(chosen, zones=("battlefield",))
        if obj is None or obj.controller != actor or "creature" not in {str(t).lower() for t in obj.types}:
            raise SemanticChoiceError("Chosen creature is no longer on the battlefield under your control")
        return SemanticChoiceCompletion(
            prepend_effects=(FrozenMap({"op": SACRIFICE_OPERATION, "player": actor, "chosen_ref": chosen}),)
        )
