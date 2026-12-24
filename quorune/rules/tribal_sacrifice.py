"""Resolve optional sacrifices followed by a controlled subtype-set result."""

from ..fixed_effect_payment import FixedEffectPaymentSpec
from ..object_predicate import ObjectQuerySpec
from ..replacement.immutable import FrozenMap


ATTACK = "attack_sacrifice_draw_subtype_bonus"
ATTACK_CAPABILITY = "trigger.attack.optional_sacrifice_draw_klingon_warrior_pump"
COST_DEPS = (
    "effect.choice.optional_fixed_mana_payment", "choice.affected_player.fixed_sacrifice",
    "zone.change.destination_replacement",
)
ATTACK_DEPS = tuple(sorted((
    *COST_DEPS, ATTACK_CAPABILITY, "trigger.event.normalized_public_action",
    "trigger.placement.apnap", "cost.sacrifice.another_fixed_resolution",
    "zone.draw.library_to_hand", "continuous.resolution.fixed_characteristics_until_end_of_turn",
)))
SUBTYPES = ("klingon", "warrior")


def _attack_instruction(player, exclude):
    return {"op": "offer_optional_mana_payment", "action": ATTACK, "schema_version": 64,
            "player": player, "exclude": exclude}


RETURN = "sacrifice_subtype_return_others"
RETURN_CAPABILITY = "spell.reanimate.optional_sac_klingon_or_warrior_return_all_other"
RETURN_DEPS = tuple(sorted((
    *COST_DEPS, RETURN_CAPABILITY, "zone.move.fixed_public_set",
    "zone.reanimate.after_mandatory_creature_sacrifice", "zone.reanimate.fixed_target_set",
)))


def _return_instruction(player):
    return {"op": "offer_optional_mana_payment", "action": RETURN, "schema_version": 65, "player": player}


def dependencies(program):
    if (RETURN_CAPABILITY in getattr(program, "capability_dependencies", ())
            or any(row.get("action") == RETURN for row in program.effects)):
        if (len(program.effects) != 1 or program.handlers or program.trigger_limit is not None
                or program.cost_schema is not None or program.target_schema is not None
                or not program.ability_id.startswith("spell:") or program.event_condition is not None
                or (program.event, program.active_zone) != ("resolve", "stack")
                or type(program.effects[0].get("schema_version")) is not int
                or FrozenMap(program.effects[0]) != FrozenMap(_return_instruction("$controller"))):
            raise ValueError("The optional subtype sacrifice needs its complete untargeted spell")
        return RETURN_DEPS
    if (ATTACK_CAPABILITY not in getattr(program, "capability_dependencies", ())
            and not any(row.get("action") == ATTACK for row in program.effects)):
        return ()
    if (len(program.effects) != 1 or program.handlers or program.trigger_limit is not None
            or program.cost_schema is not None or program.target_schema is not None
            or (program.event, program.active_zone) != ("player.attacks", "battlefield")
            or program.event_condition != {"field": "player", "op": "eq", "value": "$source.controller"}
            or type(program.effects[0].get("schema_version")) is not int
            or FrozenMap(program.effects[0]) != FrozenMap(_attack_instruction("$controller", "$source.zone_object"))):
        raise ValueError("A sacrifice for a subtype bonus requires the complete controller attack instruction")
    return ATTACK_DEPS


def _price(effect, actor, *, resumed):
    from ..semantic_choices.model import SemanticChoiceError

    metadata = {"_choice_actor", "_stack_label", "_legal_objects"} if resumed else set()
    if effect.get("action") == RETURN:
        if (not metadata <= set(effect) or type(effect.get("schema_version")) is not int
                or {k: v for k, v in effect.items() if k not in metadata} != _return_instruction(actor)):
            raise SemanticChoiceError("Invalid subtype sacrifice price")
        return FixedEffectPaymentSpec("sacrifice", predicate=ObjectQuerySpec(
            zones=("battlefield",), controller=actor, subtypes_any=SUBTYPES,
        ))
    exclude = effect.get("exclude")
    if (not metadata <= set(effect) or not isinstance(actor, str)
            or type(effect.get("schema_version")) is not int
            or exclude is not None and (not isinstance(exclude, str) or not exclude or exclude.startswith("$"))
            or {k: v for k, v in effect.items() if k not in metadata} != _attack_instruction(actor, exclude)):
        raise SemanticChoiceError("The optional sacrifice lost its original controller or source")
    return FixedEffectPaymentSpec("sacrifice", schema_version=6, predicate=ObjectQuerySpec(
        zones=("battlefield",), controller=actor, types_all=("creature",), exclude_ref=exclude,
    ))


def prepare(effect, context):
    from ..semantic_choices.model import AutoContinue, SemanticChoiceError, SemanticChoicePreparation
    from ..semantic_choices.fixed_effect_payment import prepare_fixed_payment_cost

    if context.actor != context.stack_controller or context.actor not in context.query.active_seats:
        raise SemanticChoiceError("Only the trigger controller can sacrifice")
    if effect.get("action") == RETURN and "sacrificed" in effect:
        return _prepare_return(effect, context)
    prepared = prepare_fixed_payment_cost(_price(effect, context.actor, resumed=False), effect, context)
    if not prepared.continuation_effect["_legal_objects"]:
        return SemanticChoicePreparation(request=None, continuation_effect=FrozenMap(effect),
                                         auto_continue=AutoContinue("No legal sacrifice available."))
    return prepared


def complete(continuation, response, query):
    from ..semantic_choices.model import SemanticChoiceCompletion, SemanticChoiceError
    from ..semantic_choices.fixed_effect_payment import complete_fixed_payment_cost

    effect = continuation.effect
    actor = effect.get("_choice_actor")
    if actor != continuation.semantic_frame.controller or actor not in query.active_seats:
        raise SemanticChoiceError("The sacrifice payer changed")
    paid = complete_fixed_payment_cost(_price(effect, actor, resumed=True), effect, response, query)
    if not paid.intents:
        return paid
    if effect.get("action") == RETURN:
        ref, = paid.intents[0].object_refs
        selected = query.object(ref, zones=("battlefield",))
        if selected is None:
            raise SemanticChoiceError("Sacrifice lost its chosen permanent")
        return SemanticChoiceCompletion(intents=paid.intents, prepend_effects=(FrozenMap({
            **_return_instruction(actor), "sacrificed": selected.object_id, "stack": continuation.stack_ref,
        }),))
    # CR 608.2c. Resolve the draw before the continuous-effect owner locks recipients.
    query_spec = ObjectQuerySpec(zones=("battlefield",), controller=actor, subtypes_any=SUBTYPES)
    return SemanticChoiceCompletion(intents=paid.intents, prepend_effects=(
        FrozenMap({"op": "draw", "player": actor, "count": 1, "private": True}),
        FrozenMap({"op": "modify_all_matching_permanents_until_end_of_turn",
                   "predicate": query_spec.to_dict(), "power": 2, "toughness": 2}),
    ))


def _prepare_return(effect, context):
    """Read the graveyard only after payment and exclude the sacrificed physical card."""
    from ..public_zone_moves import PublicBattlefieldController
    from ..semantic_choices.model import AutoContinue, SemanticChoiceError, SemanticChoicePreparation
    from ..semantic_runtime.zone_move_intent import FrontFaceGraveyardCreatureReturnIntent

    actor = context.actor
    excluded = effect["sacrificed"]
    if (type(excluded) is not str or not excluded or type(effect.get("schema_version")) is not int
            or FrozenMap(effect) != FrozenMap({**_return_instruction(actor), "sacrificed": excluded,
                                               "stack": context.stack_ref})):
        raise SemanticChoiceError("The return instruction lost its sacrifice identity")
    refs = tuple(row.ref for row in context.query.objects(zones=("graveyard",), owner=actor)
                 if row.object_id != excluded and row.physical_card and "creature" in row.types
                 and not set(row.subtypes).isdisjoint(SUBTYPES))
    intents = (FrontFaceGraveyardCreatureReturnIntent(
        actor=actor, object_refs=refs, expected_zones=("graveyard",), destination="battlefield",
        reason=context.stack_label, owned_only=True, battlefield_controller=PublicBattlefieldController.ACTOR,
    ),) if refs else ()
    return SemanticChoicePreparation(request=None, continuation_effect=FrozenMap(effect), preparation_intents=intents,
                                     auto_continue=AutoContinue("Return all other matching creature cards together."))
