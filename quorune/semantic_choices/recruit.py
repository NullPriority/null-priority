from __future__ import annotations

"""Prepare and resume the actor-private draw, discard and Recruit reward."""

from collections.abc import Mapping
from dataclasses import dataclass

from ..fixed_token_production import TOKEN_LITERAL_NAME_VERSION_FIELD, fixed_ordinary_token_name
from ..replacement.immutable import FrozenMap
from ..rules.recruit import CAPABILITY, OPERATION, STAGE_FIELD, validate_recruit_stage
from ..semantic_runtime.intents import CreateTokenIntent, DrawCardsIntent, MoveObjectsSimultaneouslyIntent
from ..zone_trigger_events import ZoneTransitionKind
from .model import (
    AutoContinue, ObjectChoice, SemanticChoiceCompletion, SemanticChoiceError,
    SemanticChoicePreparation, SemanticChoiceRequest,
)


def _next(effect, stage, **facts):
    return FrozenMap({"op": OPERATION, "player": effect["player"], "version": 1, STAGE_FIELD: stage, **facts})


def _automatic(effect, reason, *, intents=(), next_effect=None):
    return SemanticChoicePreparation(
        request=None, continuation_effect=FrozenMap(effect), preparation_intents=intents,
        auto_continue=AutoContinue(reason=reason, prepend_effects=(next_effect,) if next_effect else ()),
    )


def _stage(effect, actor):
    try:
        return validate_recruit_stage(effect, actor)
    except ValueError as exc:
        raise SemanticChoiceError(str(exc)) from exc


def _discard_request(effect, context):
    rows = sorted(context.query.objects(zones=("hand",), owner=context.actor), key=lambda row: row.ref)
    if not rows:
        return _automatic(effect, "No card can be discarded")
    hand = {row.ref: row.logical_object_id for row in rows}
    return SemanticChoicePreparation(
        request=SemanticChoiceRequest(
            prompt="Discard a card to recruit.",
            choice=ObjectChoice(
                field_name="cards", legal_refs=tuple(hand), zones=("hand",), minimum=1, maximum=1,
                visibility="actor_private", owner_relation="actor",
            ),
            public_context=FrozenMap({
                "stack": context.stack_ref, "operation": OPERATION,
                "cards": [{"ref": row.ref, "name": row.printed_name} for row in rows],
            }),
        ),
        continuation_effect=_next(effect, "choose_discard", _hand=hand, _stack_label=context.stack_label),
    )


def _earned_token(effect, context):
    discards = effect["_discards"]
    if not isinstance(discards, Mapping) or len(discards) != 1:
        raise SemanticChoiceError("Recruit requires a single retained discard identity")
    identity, nonland = next(iter(discards.items()))
    if type(identity) is not str or not identity or type(nonland) is not bool:
        raise SemanticChoiceError("Recruit retained discard identity is malformed")
    if (not nonland or identity not in context.query.committed_discard_incarnations()
            or identity not in context.query.defined_discard_characteristic_incarnations()):
        return _automatic(effect, "No defined nonland discard")
    token = CreateTokenIntent(
        actor=context.actor, controller=context.actor, name=fixed_ordinary_token_name("Human Soldier"), quantity=1,
        characteristics=FrozenMap({
            "type_line": "Token Creature — Human Soldier", TOKEN_LITERAL_NAME_VERSION_FIELD: 1,
            "colors": ["W"], "power": "1", "toughness": "1",
        }),
        reason=context.stack_label,
    )
    return _automatic(effect, "Create the Recruit token", intents=(token,))


@dataclass(frozen=True, slots=True)
class FixedRecruitChoiceHandler:
    operation: str = OPERATION
    handler_id: str = "choice.hand.fixed-recruit.v1"
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 701.70a", "CR 701.9c", "CR 121", "CR 111")
    capability_dependencies: tuple[str, ...] = (CAPABILITY,)
    continuation_fields: tuple[str, ...] = ("player", "version", STAGE_FIELD, "_hand", "_stack_label", "_discards")
    private_data: tuple[str, ...] = ("hand",)
    projected_fields: tuple[str, ...] = ("prompt", "cards", "legal_actions.choice_schema.legal_refs")
    mutation_path: tuple[str, ...] = ("DrawCardsIntent", "MoveObjectsSimultaneouslyIntent", "CreateTokenIntent")
    replay_fixture: str = "fixed-recruit"
    test_modules: tuple[str, ...] = ("tests.test_fixed_controller_effect_sequences",)

    def prepare(self, effect, context):
        stage = _stage(effect, context.actor)
        if stage == "draw":
            draw = DrawCardsIntent(player=context.actor, count=1, reason=context.stack_label, private=True)
            return _automatic(effect, "Draw before choosing a discard", intents=(draw,),
                              next_effect=_next(effect, "discard"))
        if stage == "discard":
            return _discard_request(effect, context)
        if stage == "token":
            return _earned_token(effect, context)
        raise SemanticChoiceError("Recruit cannot reopen a submitted discard choice")

    def complete(self, continuation, response, query):
        effect = continuation.effect
        actor = effect.get("player")
        selected = response.get("cards")
        if (_stage(effect, actor) != "choose_discard"
                or set(response) - {"cards", "action_id", "action", "choice_schema"}
                or not isinstance(selected, (list, tuple)) or len(selected) != 1
                or type(selected[0]) is not str or not selected[0]):
            raise SemanticChoiceError("Recruit requires exactly one offered discard")
        ref = selected[0]
        hand = effect["_hand"]
        current = query.object(ref, zones=("hand",))
        if (not isinstance(hand, Mapping) or current is None or current.owner != actor
                or current.logical_object_id != hand.get(ref)):
            raise SemanticChoiceError("Recruit discard is unavailable or its identity changed")
        intent = MoveObjectsSimultaneouslyIntent(
            actor=actor, object_refs=(ref,), expected_zones=("hand",), destination="graveyard",
            reason=effect["_stack_label"], transition_kind=ZoneTransitionKind.DISCARD,
            owned_only=True, discard_effect_origin=query.discard_effect_origin,
        )
        return SemanticChoiceCompletion(
            intents=(intent,),
            prepend_effects=(_next(effect, "token", _discards={current.logical_object_id: "land" not in current.types}),),
        )
