from __future__ import annotations

"""Typed random-discard preparation with one replacement-aware zone batch."""

from dataclasses import dataclass
from ..random_discard import (
    RANDOM_DISCARD_OPERATION, RANDOM_DISCARD_CAPABILITY, RandomDiscardIntent, resolve_random_discard,
)
from ..rules.committed_quantity_followups import CommittedQuantityFollowup
from ..rules.search_shuffle_discard_damage import (
    FIELD, SearchRandomDiscardIntent, SearchShuffleDiscardDamage, observe_search_discard,
    random_discard_damage_followup, require_resolving_discard_program,
)
from .context import SemanticNodeError
from ..discard_effect_origin import BOUND_DISCARD_EFFECT_ORIGIN, read_bound_discard_origin
from .intents import IntentPlan, MoveObjectsSimultaneouslyIntent
from ..zone_trigger_events import ZoneTransitionKind


@dataclass(frozen=True, slots=True)
class RandomDiscardHandler:
    operation: str = RANDOM_DISCARD_OPERATION
    handler_id: str = "generic.discard-random-cards.v1"
    schema_version: int = 1
    family: str = RANDOM_DISCARD_CAPABILITY
    rule_references: tuple[str, ...] = ("101.4", "402.1", "608.2c", "701.9a", "701.9b", "701.9c")
    capability_dependencies: tuple[str, ...] = (RANDOM_DISCARD_CAPABILITY,)

    def lower(self, effect, context):
        if (set(effect) - {"op", "actor", "players", "count", "reason", "_replacement_selections", BOUND_DISCARD_EFFECT_ORIGIN, FIELD}
                or not {"op", "actor", "players", "count"} <= set(effect)
                or effect["op"] != self.operation or effect["actor"] != context.actor):
            raise SemanticNodeError("Random discard fields or actor are invalid")
        if context.source is None:
            raise SemanticNodeError("Random discard requires its authoritative stack instruction identity")
        raw = effect["players"]
        if raw == "all":
            players = context.query.apnap_order
        elif raw == "opponents":
            players = tuple(player for player in context.query.apnap_order if player != context.actor)
        elif isinstance(raw, (list, tuple)) and len(raw) == 1 and type(raw[0]) is str:
            players = (context.query.require_active_seat(raw[0]),)
        else:
            raise SemanticNodeError("Random discard requires a represented active player set")
        try:
            owned = FIELD in effect
            intent_class = SearchRandomDiscardIntent if owned else RandomDiscardIntent
            followup = {"damage_scope": SearchShuffleDiscardDamage.from_dict(effect[FIELD]),
                        "instruction_pointer": context.source.instruction_pointer} if owned else {}
            intent = intent_class(
                actor=context.actor, players=players, count=effect["count"],
                randomization_key=f"{context.source.stack_ref}|{context.source.instruction_pointer}",
                reason=str(effect.get("reason") or context.default_reason),
                replacement_selections=effect.get("_replacement_selections", ()),
                effect_origin=read_bound_discard_origin(
                    effect, stack_ref=context.source.stack_ref, controller=context.actor,
                ),
                **followup,
            )
        except (TypeError, ValueError) as exc:
            raise SemanticNodeError(str(exc)) from exc
        return IntentPlan(operation=self.operation, handler_id=self.handler_id, intents=(intent,))


def execute_random_discard(sink, intent):
    owned = isinstance(intent, SearchRandomDiscardIntent)
    if owned:
        require_resolving_discard_program(sink, intent)

    def commit(refs):
        move = MoveObjectsSimultaneouslyIntent(
            actor=intent.actor, object_refs=refs, expected_zones=("hand",),
            destination="graveyard", reason=intent.reason, transition_kind=ZoneTransitionKind.DISCARD,
            replacement_selections=intent.replacement_selections,
            discard_effect_origin=intent.effect_origin,
        )
        if not owned:
            return sink.move_objects_simultaneously_intent(move)
        ref, = refs
        card = sink._resolve_object(intent.actor, ref, zones={"hand"}, owned_only=True)
        with observe_search_discard(intent, card.logical_object_id) as observation:
            sink.move_objects_simultaneously_intent(move)
        return random_discard_damage_followup(observation)

    result = resolve_random_discard(sink, intent, commit_batch=commit)
    return CommittedQuantityFollowup(()) if owned and result == () else result
