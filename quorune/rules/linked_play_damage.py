"""A public graveyard choice linked to the entering object's play observer."""
from collections.abc import Mapping

from ..continuous_effect_model import ContinuousObjectIdentity
from ..linked_exile_return_model import validate_linked_ability_binding
from ..replacement.immutable import FrozenMap
from ..targeted_graveyard_exile_model import GRAVEYARD_EXILE_CHOICE_OPERATION
from .event_subscriptions import FixedEventSubscription, fixed_event_subscription_condition, LAND_PLAY_EVENT

PAIR = "graveyard_play_pair"
FIELD = "played_type_matches_linked_exile"
ENTRY = "linked-entry-exile-any-graveyard-v1"
READER = "linked-play-shared-type-damage-v1"
COMMON = ("zone.exile.linked_ability_pair", "trigger.effect.fixed_event", "trigger.placement.apnap")
PRODUCER = (*COMMON, "trigger.event.normalized_zone_change", "card.exile.public_graveyard",
            "choice.affected_player.graveyard_exile", "zone.change.destination_replacement",
            "variant.commander.zone_return", "target.revalidate_resolution")
OBSERVER = (*COMMON, "trigger.event.normalized_public_action", "trigger.event.normalized_spell_cast",
            "resolution.event_player.fixed_damage", "resolution.event_player.fixed_result",
            "trigger.subscription.fixed_multi_event", "damage.source.stack_current_or_lki",
            "damage.amount.positive", "damage.result.player_life")


def entry_effect(pair, actor="$controller"):
    validate_linked_ability_binding(pair)
    return {"op": GRAVEYARD_EXILE_CHOICE_OPERATION, "player": actor,
            "selection": {PAIR: pair, "source": "$context.linked_play_source"}}


def is_entry(effect):
    return isinstance(effect.get("selection"), Mapping) and PAIR in effect["selection"]


def check_entry(effect, actor="$controller"):
    pair = effect["selection"][PAIR]
    expected = entry_effect(pair, actor)
    if actor != "$controller":
        source = ContinuousObjectIdentity.from_dict(effect["selection"]["source"])
        expected["selection"]["source"] = source.to_dict()
    if FrozenMap(effect) != FrozenMap(expected):
        raise ValueError("Linked graveyard selection requires exactly one public card")
    return pair


def condition(pair):
    validate_linked_ability_binding(pair)
    return fixed_event_subscription_condition(tuple(
        FixedEventSubscription(event, {"field": FIELD, "op": "eq", "value": pair})
        for event in (LAND_PLAY_EVENT, "spell.cast")
    ))


def damage():
    return {"op": "damage", "source": "$source", "target": "$context.player", "amount": 2}


def entry_dependencies(program):
    if (len(program.effects) != 1 or program.target_schema is not None or program.handlers
            or (program.event, program.active_zone) != ("permanent.enter.self", "battlefield")
            or program.event_condition is not None or program.trigger_limit is not None or program.cost_schema):
        raise ValueError("Linked graveyard selection requires an untargeted entry trigger")
    check_entry(program.effects[0])
    return PRODUCER


def reader_pair(program):
    if program.event != LAND_PLAY_EVENT:
        return None
    children = (program.event_condition or {}).get("event_subscriptions", ())
    for child in children:
        clause = child.get("condition") or {}
        if clause.get("field") == FIELD:
            return clause.get("value")
    return None


def observer_dependencies(program):
    pair = reader_pair(program)
    if pair is None:
        return ()
    if (FrozenMap(program.event_condition) != FrozenMap(condition(pair))
            or program.active_zone != "battlefield" or program.target_schema or program.cost_schema or program.handlers
            or program.trigger_limit or "intervening_condition" not in program.coverage
            or tuple(program.effects) != (damage(),) or type(program.effects[0]["amount"]) is not int):
        raise ValueError("Shared type damage needs the original intervening type match and play actor")
    return OBSERVER


def source_context(program, source):
    if program.effects and is_entry(program.effects[0]):
        identity = ContinuousObjectIdentity(source.object_id, source.logical_object_id)
        return {"linked_play_source": identity.to_dict(), "source_logical_object_id": identity.logical_object_id}
    return {}


def card_types(host, card):
    return set(host._type_parts(str(host._effective_card_data(card).get("type_line") or ""))[0])


def played_facts(host, context):
    land = context.get("played_land_reference")
    if land is None:
        return {"linked_play_types": list(context.get("types", ()))}
    card = next((card for card in host.state.cards.values() if card.ref == land), None)
    if card is None:
        return {"linked_play_types": []}
    return {"linked_play_types": sorted(card_types(host, card)), "linked_play_land": card.logical_object_id}


def matches(host, source_id, incarnation, pair, context):
    from ..linked_ability_exile_state import current_linked_ability_exile

    if not source_id or not incarnation:
        return False
    linked = current_linked_ability_exile(host, source=ContinuousObjectIdentity(source_id, incarnation),
                                         ability_pair=pair)
    if not linked:
        return False
    types = set(context.get("linked_play_types", ()))
    land = context.get("linked_play_land")
    if land:
        card = next((card for card in host.state.cards.values() if card.logical_object_id == land), None)
        if card is not None and card.zone == "battlefield":
            types = card_types(host, card)
    return any(types.intersection(card_types(host, host.state.cards[obj.object_id])) for obj in linked)


def validate_choice_commit(host, program, parent, intent):
    from ..errors import GameRuleError

    if (parent.kind != "triggered_ability" or parent.controller != intent.actor or parent.targets
            or parent.context.get("currently_resolving") is not True
            or parent.source_object_id != intent.source.object_id
            or parent.context.get("source_logical_object_id") != intent.source.logical_object_id
            or not host.semantic_program_is_current_trusted(program) or not entry_dependencies(program)
            or check_entry(program.effects[0]) != intent.pair or len(intent.object_refs) != 1):
        raise GameRuleError("Linked graveyard selection lost its original entry trigger")


def play_trigger_context(host, source, program, event, context, discovery_context):
    """Freeze play facts once for both matching and the queued occurrence."""
    match, occurrence = discovery_context, context
    if reader_pair(program):
        match = occurrence = {**context, **played_facts(host, discovery_context),
                              "source_logical_object_id": source.logical_object_id}
    if event == "spell.cast" and source.object_kind == "emblem":
        from .emblem_cast_target_control import (
            CAPABILITY, ORIGINAL_TARGETS, capture_emblem_cast_permanent_targets,
        )
        if CAPABILITY in program.capability_dependencies:
            from ..errors import GameRuleError
            try:
                targets = capture_emblem_cast_permanent_targets(host, source, context)
            except (TypeError, ValueError) as exc:
                raise GameRuleError(str(exc)) from exc
            if not targets:
                return None
            occurrence = {**context, ORIGINAL_TARGETS: list(targets)}
            return occurrence, occurrence
    return match, occurrence
