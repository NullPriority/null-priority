"""Private hand casting and optional reveal after an ordered surveil."""
from __future__ import annotations

from dataclasses import dataclass

from ..discover_model import discover_options_fingerprint
from ..replacement.immutable import FrozenMap
from ..semantic_runtime.conditional_activations import (
    ARTIFACT_REVEAL, CAST_DEPS, FREE_CAST, REVEAL_DEPS, HandCastIntent, RevealTopIntent,
)
from ..semantic_runtime.intents import PlaceCountersIntent
from .captured_draw_cast import _submitted_cast
from .model import (
    AutoContinue, CastOrDeclineChoice, ScalarChoice, SemanticChoiceCompletion,
    SemanticChoiceError, SemanticChoicePreparation, SemanticChoiceRequest,
)
from .model import automatic_preparation, intent_completion, requested_preparation

_COPY = "copy_committed_hand_spell"
_CHECK_DRAW = "check_artifact_reveal_draw"


def _draw(player):
    return FrozenMap({"op": "draw", "player": player, "count": 1})


def _auto(effect, reason, *, effects=(), intents=()):
    return automatic_preparation(
        continuation_effect=FrozenMap(effect),
        intents=intents,
        reason=reason,
        prepend_effects=effects,
    )


def _source_counters(effect, query):
    for row in query.objects(zones=("battlefield",)):
        if (not row.phased_out and row.object_id == effect["source_id"] and row.logical_object_id
                and row.logical_object_id == effect["incarnation"]):
            return (PlaceCountersIntent(effect["player"], (row.ref,), "+1/+1", 2,
                                        "No card was drawn after surveilling", source_ref=row.ref),)
    return ()


@dataclass(frozen=True, slots=True)
class RevealChoice:
    operation: str
    handler_id: str
    schema_version: int = 1
    rule_references: tuple = ("701.20", "701.25", "121.1", "400.7")
    capability_dependencies: tuple = REVEAL_DEPS
    continuation_fields: tuple = ("player", "source_id", "incarnation", "_top", "_draw_count")
    private_data: tuple = ("library top incarnation",)
    projected_fields: tuple = ("prompt", "operation")
    mutation_path: tuple = ("RevealTopIntent", "DrawCardsIntent", "PlaceCountersIntent")
    replay_fixture: str = "conditional-activations"
    test_modules: tuple = ("tests.test_conditional_activations",)

    def prepare(self, effect, context):
        actor = context.actor
        if actor != context.stack_controller or actor != effect["player"]:
            raise SemanticChoiceError("Only the resolving controller can reveal")
        query = context.query
        if self.operation == _CHECK_DRAW:
            drawn = len(query.drawn_this_turn(actor)) > effect["_draw_count"]
            return _auto(effect, "Check whether a card was drawn",
                         intents=() if drawn else _source_counters(effect, query))
        refs = query.library_refs(actor, top_first=True)
        if not refs:
            return _auto(effect, "No card to reveal", intents=_source_counters(effect, query))
        top = query.object(refs[0], zones=("library",))
        if top is None or not top.logical_object_id:
            raise SemanticChoiceError("The surveilled library changed")
        return requested_preparation(
            prompt="Reveal the top card of your library?",
            choice=ScalarChoice("choice", ("reveal", "decline")),
            public_context=FrozenMap({"operation": self.operation}),
            continuation_effect=FrozenMap({**effect, "_top": top.logical_object_id}),
        )

    def complete(self, continuation, response, query):
        effect = continuation.effect
        actor = effect["player"]
        if self.operation != ARTIFACT_REVEAL or response.get("choice") not in ("decline", "reveal"):
            raise SemanticChoiceError("Choose whether to reveal the top card")
        if response["choice"] == "decline":
            return SemanticChoiceCompletion(intents=_source_counters(effect, query))
        refs = query.library_refs(actor, top_first=True)
        top = query.object(refs[0], zones=("library",)) if refs else None
        if top is None or top.logical_object_id != effect["_top"]:
            raise SemanticChoiceError("Top card changed before reveal")
        reveal = RevealTopIntent(actor, top.logical_object_id)
        if "artifact" not in {t.casefold() for t in top.types}:
            return SemanticChoiceCompletion(intents=(reveal, *_source_counters(effect, query)))
        check = FrozenMap({"op": _CHECK_DRAW, "player": actor, "source_id": effect["source_id"],
                           "incarnation": effect["incarnation"], "_draw_count": len(query.drawn_this_turn(actor))})
        return intent_completion(intent=reveal, prepend_effects=(_draw(actor), check))


@dataclass(frozen=True, slots=True)
class HandCastChoice:
    operation: str
    handler_id: str
    schema_version: int = 1
    rule_references: tuple = ("118.9", "601.2", "608.2g", "707.10")
    capability_dependencies: tuple = CAST_DEPS
    continuation_fields: tuple = ("player", "beneficiary", "_options_fingerprint", "_cast_id", "_caster")
    private_data: tuple = ("hand spell casting options",)
    projected_fields: tuple = ("prompt", "operation")
    mutation_path: tuple = ("HandCastIntent", "CopyStackItemIntent", "DrawCardsIntent")
    replay_fixture: str = "conditional-activations"
    test_modules: tuple = ("tests.test_conditional_activations",)

    def prepare(self, effect, context):
        actor = context.actor
        if actor != effect["player"] or actor not in context.query.active_seats:
            raise SemanticChoiceError("The resolving player changed")
        if self.operation == _COPY:
            # The underlying card now has a new incarnation. Stack rows expose
            # its stack reference, not the old hand reference.
            spell = next((r for r in context.query.objects(zones=("stack",))
                          if r.object_id == effect["_cast_id"]), None)
            target = context.query.stack_object(spell.ref) if spell else None
            if (actor != context.stack_controller or target is None or target.kind != "spell"
                    or target.controller != effect["_caster"]):
                raise SemanticChoiceError("The chosen hand spell was not cast")
            return _auto(effect, "Copy the spell just cast", effects=(
                FrozenMap({"op": "copy_stack_item", "stack": target.ref}),))
        if actor == context.stack_controller or effect["beneficiary"] != context.stack_controller:
            raise SemanticChoiceError("Only the targeted opponent may cast")
        options = tuple(context.query.authorized_cast_options())
        if not options:
            return _auto(effect, "No legal spell to cast", effects=(_draw(context.stack_controller),))
        return requested_preparation(
            prompt="Cast a spell from your hand without paying its mana cost?",
            choice=CastOrDeclineChoice(options),
            public_context=FrozenMap({"operation": self.operation}),
            continuation_effect=FrozenMap({**effect, "_options_fingerprint": discover_options_fingerprint(options)}),
        )

    def complete(self, continuation, response, query):
        effect = continuation.effect
        actor, beneficiary = effect["player"], effect["beneficiary"]
        options = tuple(query.authorized_cast_options())
        fingerprint = effect["_options_fingerprint"]
        if self.operation != FREE_CAST or not options or discover_options_fingerprint(options) != fingerprint:
            raise SemanticChoiceError("The offered hand spells changed")
        submitted = _submitted_cast(response)
        if submitted is None:
            return SemanticChoiceCompletion(prepend_effects=(_draw(beneficiary),))
        refs = {option["card"] for option in options
                if submitted.get("cost_option") in (None, option["id"])
                and submitted.get("card", option["card"]) == option["card"]}
        card = query.object(next(iter(refs)), zones=("hand",)) if len(refs) == 1 else None
        if card is None or card.owner != actor:
            raise SemanticChoiceError("Choose one spell from your own hand")
        cast = HandCastIntent(actor, continuation.stack_ref, fingerprint, submitted)
        copy = FrozenMap({"op": _COPY, "player": beneficiary, "_caster": actor, "_cast_id": card.object_id})
        return intent_completion(intent=cast, prepend_effects=(copy,))


CONDITIONAL_ACTIVATION_CHOICE_HANDLERS = (
    RevealChoice(ARTIFACT_REVEAL, "choice.optional-artifact-reveal.v1"),
    RevealChoice(_CHECK_DRAW, "choice.check-artifact-draw.v1"),
    HandCastChoice(FREE_CAST, "choice.active-opponent-free-cast.v1"),
    HandCastChoice(_COPY, "choice.copy-committed-hand-spell.v1"),
)
