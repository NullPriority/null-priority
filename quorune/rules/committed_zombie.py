"""Resolve a single ordered destruction with an additive entry change."""
from collections.abc import Mapping

from ..continuous_effect_state import ResolutionEffectSource
from ..entry_results import EntryCharacteristicAddition
from ..errors import GameRuleError
from ..replacement.immutable import FrozenMap, thaw_value
from ..zone_transitions import ZoneTransitionOwner
from .announced_token_sweep import TOKEN_SWEEP_RESULT_FIELD, TOKEN_SWEEP_ORDER_FIELD
from .committed_quantity_followups import CommittedQuantityFollowup
from .destruction_result_model import DestructionFollowup, ZOMBIE_RETURN_VERSION

CAPABILITY = "permanent.destroy.committed_zombie_return"
DEPENDENCIES = (CAPABILITY, "permanent.destroy.result_quantity", "zone.graveyard.ordered_simultaneous_arrival",
                "zone.change.destination_replacement")
_RECEIPT = "committed_zombie_arrivals"


def candidates(host, result, *, owner):
    for object_id in result.died_object_ids:
        card = host.state.cards.get(object_id)
        if card is None or card.zone != "graveyard" or not card.is_card_object or card.is_token:
            continue
        if owner is not None and card.owner != owner:
            continue
        if "creature" in host._type_parts(host._effective_card_data(card)["type_line"])[0]:
            yield card


def is_sweep(host, item):
    program = host.semantics.get(item.semantic_key)
    if program is None or CAPABILITY not in program.capability_dependencies:
        return False
    follow = DestructionFollowup.zombie_return()
    expected = {"op": "destroy_all", "source": "$source", "set": follow.scope.to_dict(),
                "followup": follow.to_dict()}
    if (item.kind not in {"spell", "spell_copy"} or not host.semantic_program_is_current_trusted(program)
            or (program.event, program.active_zone) != ("resolve", "stack") or program.handlers
            or program.cost_schema or program.event_condition or program.target_schema
            or tuple(thaw_value(program.effects)) != (expected,)):
        raise GameRuleError("The ordered return requires its original untargeted sweep")
    return True


def _order(item):
    return {"op": "choose_objects", "player": item.controller, TOKEN_SWEEP_RESULT_FIELD: {
        "schema_version": 3, "stack_ref": item.ref, "controller": item.controller, "protected": [],
    }}


def bind_order(host, item, effect):
    follow = effect.get("followup")
    if not isinstance(follow, Mapping) or follow.get("schema_version") != ZOMBIE_RETURN_VERSION:
        return effect
    if not is_sweep(host, item) or not DestructionFollowup.from_destruction_effect(effect).uses_zombie_return:
        raise ValueError("Missing ordered return authority")
    return _order(item)


def validate_order(host, item, effect):
    expected = _order(item)
    raw = effect[TOKEN_SWEEP_RESULT_FIELD]
    if (not is_sweep(host, item) or item.context.get("currently_resolving") is not True
            or set(effect) - {*expected, TOKEN_SWEEP_ORDER_FIELD} or effect.get("op") != "choose_objects"
            or thaw_value(FrozenMap(raw)) != expected[TOKEN_SWEEP_RESULT_FIELD]
            or type(raw["schema_version"]) is not int
            or (TOKEN_SWEEP_ORDER_FIELD not in effect and effect.get("player") != item.controller)):
        raise ValueError("Changed sweep order")


def committed_choice(host, result, *, actor, source):
    item = host.state.stack[-1]
    if (item.ref != source or actor != item.controller or not is_sweep(host, item)
            or item.context.get("currently_resolving") is not True or _RECEIPT in item.context):
        raise GameRuleError("Invalid destruction receipt")
    cards = tuple(candidates(host, result, owner=None))
    item.context[_RECEIPT] = {card.ref: card.zone_change_counter for card in cards}
    if not cards:
        return CommittedQuantityFollowup(())
    branches = {card.ref: [{"op": "move_if_in_zone", "card": card.ref, "from": "graveyard",
                            "expected_zone_change_counter": card.zone_change_counter,
                            "destination": "battlefield", "controller": actor}] for card in cards}
    return CommittedQuantityFollowup((FrozenMap({
        "op": "choose_option", "player": actor, "prompt": "Choose a creature card put into a graveyard this way.",
        "options": [{"id": card.ref, "label": card.printed_name} for card in cards], "then_by_choice": branches,
    }),))


def return_card(host, card, effect, actor, reason):
    item = host.state.stack[-1]
    if (item.controller != actor or effect.get("controller") != actor
            or item.context.get("currently_resolving") is not True
            or item.context.get(_RECEIPT, {}).get(card.ref) != card.zone_change_counter
            or effect.get("expected_zone_change_counter") != card.zone_change_counter):
        raise GameRuleError("Return lost its committed graveyard incarnation")
    item.context[_RECEIPT] = {}
    addition = EntryCharacteristicAddition(ResolutionEffectSource(item.ref), colors=("B",),
                                           creature_subtypes=("zombie",), prospective=False)
    moved = ZoneTransitionOwner(host).move_cards_simultaneously(
        [(card.object_id, "battlefield")], reason=reason, destination_controllers={card.object_id: actor},
        putting_players={card.object_id: actor}, entry_characteristic_additions={card.object_id: addition},
        replacement_selections=tuple(effect.get("_replacement_selections", ())),
    )
    return next((entrant for entrant in moved if entrant.zone == "battlefield"), None)
