"""Two closed target roles for mandatory counter transfers and result-bound draws."""
from dataclasses import dataclass
from ..counter_snapshot import permanent_counter_snapshot
from ..counter_removal import RemoveAllCountersIntent
from ..replacement.immutable import FrozenMap
from ..semantic_runtime.counter_movement_intent import MoveCounterSetIntent
from .model import AutoContinue, IntentResultAmount, SemanticChoicePreparation, SemanticChoiceError

OP = "controlled_nonland_counter_action"
CAP = "counter.producer.controlled_nonland_modes"
MOVE = "move all counters from target nonland permanent you control onto another target nonland permanent you control."
DRAW = "remove all counters from target nonland permanent you control. draw a card for each counter removed this way."


def leaf(body):
    from ..compiler.direct_target import direct_permanent_target_spec
    if body.casefold() not in (MOVE, DRAW):
        return None
    target = direct_permanent_target_spec("target nonland permanent you control")
    if target is None:
        return None
    schema = target.to_target_schema()
    effect = {"op": OP, "player": "$controller", "donor": "$target.0"}
    if body.casefold() == MOVE:
        effect.update(donor="$target_group.donor.0", recipient="$target_group.recipient.0")
        schema = {"groups": [{"id": role, **schema} for role in ("donor", "recipient")],
                  "globally_distinct": True}
    return ("controlled-nonland-counter-action-v1", (effect,), schema, ("cr-122-counters", "cr-115-targets"))


def dependencies(schema):
    from ..rules.modal_selection import commander_cast_mode_limit_matches
    from collections.abc import Mapping
    if not isinstance(schema, Mapping) or not isinstance(schema.get("modes"), Mapping):
        return ()
    modes = schema["modes"]
    if not any(e.get("op") == OP for mode in modes.values() if isinstance(mode, Mapping)
               for e in (mode.get("effects") or ()) if isinstance(e, Mapping)):
        return ()
    if (not commander_cast_mode_limit_matches(schema) or tuple(modes) != ("mode_1", "mode_2")
            or set(schema) != {"mode_count", "min_modes", "max_modes", "modes", "cast_mode_limit"}
            or schema["mode_count"] != 1 or any(type(schema[k]) is not int for k in ("mode_count", "min_modes", "max_modes"))):
        raise ValueError("Counter actions require the original ordered commander modes")
    for key, body in zip(modes, (MOVE, DRAW)):
        _, effects, target, mechanics = leaf(body)
        shape = ({**target, "group_scope": "mode"} if body == MOVE else
                 {"groups": [{**target, "id": "mode_2_target_1"}]})
        if FrozenMap(modes[key]) != FrozenMap({**shape, "effects": effects, "mechanics": mechanics}):
            raise ValueError("Counter action lost its original targets or result")
    return (CAP, "counter.removal.all_effect", "counter.placement.quantity_replacement",
            "zone.draw.library_to_hand", "target.revalidate_resolution", "choice.modal.commander_cast_both")


@dataclass(frozen=True, slots=True)
class ControlledCounterAction:
    operation: str = OP
    handler_id: str = "choice.controlled-nonland-counters.v1"
    schema_version: int = 1
    rule_references: tuple = ("CR 122.5", "CR 608.2b", "CR 608.2c")
    capability_dependencies: tuple = (CAP,)
    continuation_fields: tuple = ("player", "donor", "recipient")
    private_data: tuple = ()
    projected_fields: tuple = ()
    mutation_path: tuple = ("MoveCounterSetIntent", "RemoveAllCountersIntent", "draw")
    replay_fixture: str = "controlled-nonland-counters"
    test_modules: tuple = ("tests.test_precon_commander_modes",)

    def prepare(self, effect, context):
        if (set(effect) not in ({"op", "player", "donor"}, {"op", "player", "donor", "recipient"})
                or effect["op"] != OP or effect["player"] != context.actor):
            raise SemanticChoiceError("Counter action lost its original controller or roles")
        def lookup(ref):
            obj = context.query.object(ref, zones=("battlefield",)) if ref else None
            if obj and not obj.phased_out and obj.controller == context.actor and "land" not in obj.types:
                return obj
        def finish(reason, intents=(), **kwargs):
            return SemanticChoicePreparation(request=None, continuation_effect=FrozenMap(effect),
                preparation_intents=intents, auto_continue=AutoContinue(reason, **kwargs))
        donor = lookup(effect["donor"])
        if donor is None:
            return finish("Original donor unavailable")
        if "recipient" not in effect:
            intent = RemoveAllCountersIntent(context.actor, donor.ref, "Remove all counters", context.stack_ref)
            return finish("Draw for counters actually removed", (intent,),
                prepend_effects=(FrozenMap({"op": "draw", "player": context.actor, "count": 1, "private": True}),),
                amount_from_result=IntentResultAmount(0, 0, "count"))
        recipient = lookup(effect["recipient"])
        if recipient is None or recipient.object_id == donor.object_id:
            return finish("Distinct original recipient unavailable")
        amounts = permanent_counter_snapshot(donor.counters)
        if not amounts:
            return finish("No counters to move")
        return finish("Move all counters", (MoveCounterSetIntent(
            actor=context.actor, from_ref=donor.ref, from_identity=donor.logical_object_id,
            to_ref=recipient.ref, to_identity=recipient.logical_object_id, amounts=FrozenMap(amounts),
            reason="Move all counters", source_ref=context.stack_ref),))

    def complete(self, continuation, response, query):
        raise SemanticChoiceError("Mandatory counter actions have no response")



@dataclass(frozen=True, slots=True)
class SelectedGreatestLoss:
    operation: str = "selected_greatest_loss"
    handler_id: str = "choice.selected-greatest-loss.v1"
    schema_version: int = 1
    rule_references: tuple = ("CR 101.4", "CR 608.2b", "CR 608.2c")
    capability_dependencies: tuple = ("choice.affected_player.fixed_sacrifice", "life.change.effect")
    continuation_fields: tuple = ("player", "seats")
    private_data: tuple = ()
    projected_fields: tuple = ()
    mutation_path: tuple = ("choose_cards_apnap", "life")
    replay_fixture: str = "selected-greatest-loss"
    test_modules: tuple = ("tests.test_precon_commander_modes",)

    def prepare(self, effect, context):
        from ..power_sacrifice_model import GreatestPowerSacrificeSpec
        if (set(effect) != {"op", "player", "seats"} or effect["player"] != context.actor
                or not isinstance(effect["seats"], (tuple, list))):
            raise SemanticChoiceError("Missing selected opponents")
        seats = tuple(s for s in effect["seats"] if s is not None)
        if len(seats) != len(set(seats)) or context.actor in seats:
            raise SemanticChoiceError("Repeated or controlled opponent")
        pending = ()
        if seats:
            sacrifice = GreatestPowerSacrificeSpec(selected=seats).effect(actor=context.actor)
            pending = (FrozenMap(sacrifice), *(FrozenMap({"op": "life", "player": s, "delta": -3})
                                               for s in seats))
        return SemanticChoicePreparation(request=None, continuation_effect=FrozenMap(effect),
            preparation_intents=(), auto_continue=AutoContinue("Selected opponent sacrifice and loss",
                                                               prepend_effects=pending))

    def complete(self, continuation, response, query):
        raise SemanticChoiceError("Selected opponents were announced on cast")
