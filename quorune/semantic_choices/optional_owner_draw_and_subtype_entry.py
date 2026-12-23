"""An optional target owner's ordered draw and shuffle, and private subtype entry."""
from __future__ import annotations

from dataclasses import dataclass

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.intents import ZoneMoveIntent
from .model import (
    AutoContinue, ObjectChoice, SemanticChoiceCompletion, SemanticChoiceError,
    SemanticChoicePreparation, SemanticChoiceRequest,
)
from .model import automatic_preparation, intent_completion, requested_preparation

OWNER_DRAW = "optional_creature_owner_draw_shuffle"
SHUFFLE = "shuffle_draw_recipient_creature"
SPACECRAFT = "choose_hand_or_graveyard_spacecraft_entry"
_MODULES = ("tests.test_optional_owner_draw_and_subtype_entry",)


def _automatic(effect, reason, *steps):
    return automatic_preparation(
        continuation_effect=FrozenMap(effect),
        reason=reason,
        prepend_effects=steps,
    )


@dataclass(frozen=True, slots=True)
class OptionalOwnerDraw:
    operation: str
    handler_id: str
    schema_version: int = 1
    rule_references: tuple = ("115.1d", "121.1", "400.7", "608.2b", "608.2c")
    capability_dependencies: tuple = (
        "saga.chapter.target_owner_draws_two_then_shuffles_into_library",
        "zone.draw.library_to_hand", "zone.single_owner_move.fixed_destination",
    )
    continuation_fields: tuple = ("player", "_recipient", "_identity")
    private_data: tuple = ()
    projected_fields: tuple = ()
    mutation_path: tuple = ("draw", "shuffle_into_library")
    replay_fixture: str = "optional-creature-owner-draw-shuffle"
    test_modules: tuple = _MODULES

    def prepare(self, effect, context):
        actor = context.actor
        stack = context.query.stack_object(context.stack_ref)
        if (actor != context.stack_controller or effect.get("player") != actor or stack is None
                or stack.kind not in ("triggered_ability", "triggered_ability_copy")
                or stack.controller != actor or len(stack.targets) > 1):
            raise SemanticChoiceError("Expected a resolving optional creature target")
        ref = next(iter(stack.targets), None)
        if not ref:
            return _automatic(effect, "No creature was targeted")
        row = context.query.object(ref, zones=("battlefield",))
        if row is None or row.phased_out or row.owner not in context.query.active_seats:
            return _automatic(effect, "The original creature is unavailable")
        if self.operation == OWNER_DRAW:
            if dict(effect) != {"op": OWNER_DRAW, "player": actor} or not row.logical_object_id:
                raise SemanticChoiceError("Malformed target owner draw")
            if "creature" not in {t.casefold() for t in row.types}:
                return _automatic(effect, "Target is no longer a creature")
            return _automatic(
                effect, "The target's owner draws before shuffling the target",
                FrozenMap({"op": "draw", "player": row.owner, "count": 2}),
                FrozenMap({"op": SHUFFLE, "player": actor, "_recipient": row.owner,
                           "_identity": row.logical_object_id}),
            )
        if row.logical_object_id != effect["_identity"] or row.owner != effect["_recipient"]:
            return _automatic(effect, "The targeted permanent changed zones during the draw")
        return _automatic(effect, "Shuffle the original target into its owner's library",
                          FrozenMap({"op": "shuffle_into_library", "card": row.ref}))

    def complete(self, continuation, response, query):
        raise SemanticChoiceError("An automatic owner draw cannot accept a player response")


def _eligible(row, actor):
    return (row.physical_card and row.owner == actor and row.zone in ("hand", "graveyard")
            and "spacecraft" in {s.casefold() for s in row.subtypes})


@dataclass(frozen=True, slots=True)
class OptionalSpacecraftEntry:
    operation: str = SPACECRAFT
    handler_id: str = "choice.spacecraft.hand-or-graveyard.v1"
    schema_version: int = 1
    rule_references: tuple = ("400.7", "608.2d", "714.2")
    capability_dependencies: tuple = (
        "saga.chapter.optional_put_spacecraft_from_hand_or_graveyard",
        "zone.change.destination_replacement",
    )
    continuation_fields: tuple = ("player", "_legal_logical_ids", "_stack_label")
    private_data: tuple = ("eligible hand cards",)
    projected_fields: tuple = ("prompt", "objects", "legal_actions.choice_schema.legal_refs")
    mutation_path: tuple = ("ZoneMoveIntent", "move_object_intent")
    replay_fixture: str = "optional-subtype-entry"
    test_modules: tuple = _MODULES

    def prepare(self, effect, context):
        actor = context.actor
        if actor != context.stack_controller or dict(effect) != {"op": self.operation, "player": actor}:
            raise SemanticChoiceError("Expected the resolving controller's optional subtype entry")
        rows = sorted((row for row in context.query.objects(zones=("hand", "graveyard"), owner=actor)
                       if _eligible(row, actor)), key=lambda row: row.ref)
        if not rows:
            return _automatic(effect, "No owned Spacecraft card is available")
        return requested_preparation(
            prompt="Put a Spacecraft card from your hand or graveyard onto the battlefield?",
            choice=ObjectChoice("card", tuple(row.ref for row in rows), ("hand", "graveyard"),
                         minimum=0, maximum=1, optional=True, visibility="actor_private", owner_relation="actor"),
            public_context=FrozenMap({"operation": self.operation, "stack": context.stack_ref,
                       "objects": [{"id": r.ref, "name": r.printed_name, "zone": r.zone} for r in rows]}),
            continuation_effect=FrozenMap({**effect, "_legal_logical_ids": {r.ref: r.logical_object_id for r in rows},
                       "_stack_label": context.stack_label}),
        )

    def complete(self, continuation, response, query):
        effect = continuation.effect
        actor = effect["player"]
        if actor != continuation.semantic_frame.controller or actor not in query.active_seats:
            raise SemanticChoiceError("The choosing player changed")
        ref = response.get("card")
        if ref in (None, "", (), []):
            return SemanticChoiceCompletion()
        if isinstance(ref, (list, tuple)) and len(ref) == 1:
            ref = ref[0]
        if type(ref) is not str or ref not in effect["_legal_logical_ids"]:
            raise SemanticChoiceError("Choose at most one offered Spacecraft")
        row = query.object(ref, zones=("hand", "graveyard"))
        if (row is None or not _eligible(row, actor) or not row.logical_object_id
                or row.logical_object_id != effect["_legal_logical_ids"][ref]):
            raise SemanticChoiceError("The selected Spacecraft changed")
        prefix, _, counter = row.logical_object_id.rpartition("@")
        if prefix != row.object_id or not counter.isdecimal():
            raise SemanticChoiceError("The selected Spacecraft lacks an exact incarnation")
        move = ZoneMoveIntent(actor=actor, object_ref=ref, expected_zones=(row.zone,),
                              destination="battlefield", reason=effect["_stack_label"], owned_only=True,
                              new_controller=actor, tapped_policy="untapped", expected_zone_change_counter=int(counter))
        return intent_completion(intent=move)


OPTIONAL_OWNER_DRAW_AND_SUBTYPE_ENTRY_HANDLERS = (
    OptionalOwnerDraw(OWNER_DRAW, "choice.optional-creature-owner-draw.v1"),
    OptionalOwnerDraw(SHUFFLE, "choice.shuffle-draw-recipient-creature.v1"),
    OptionalSpacecraftEntry(),
)
