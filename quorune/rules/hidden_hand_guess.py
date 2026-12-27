"""CR 402.3, 608.2g and 709.4. Bind a private commitment to one resolving hit."""

from collections.abc import Mapping
from dataclasses import replace

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..bounded_hand_cast_model import (
    BOUNDED_HAND_CAST_FIELD, BOUNDED_HAND_CAST_MECHANIC, HIDDEN_HAND_GUESS_CAPABILITY,
    HIDDEN_HAND_GUESS_DEPENDENCIES, HIDDEN_HAND_GUESS_MECHANIC, HIDDEN_HAND_GUESS_OPERATION,
    HIDDEN_HAND_GUESS_VERSION, SOURCE_COMBAT_DAMAGE_PLAYER_CONDITION, HandGuessReceipt,
    bounded_hand_cast_payload_dependencies, hidden_hand_guess_effect,
)
from ..discover_model import discover_options_fingerprint
from ..errors import GameRuleError
from ..native_rules import native
from ..public_quantity_reductions import public_mana_value
from ..replacement.immutable import FrozenMap
from .effect_shape_walkers import nested_effects
from .option_pairs_common import fingerprinted_cast_option_pairs

_COMMITMENT = "private_hand_guess_commitment"
_INVALID = "The private hand choice is no longer current"


def _marked(effect):
    payload = effect.get(BOUNDED_HAND_CAST_FIELD)
    return (effect.get("op") == HIDDEN_HAND_GUESS_OPERATION
            or isinstance(payload, Mapping) and payload.get("schema_version") == HIDDEN_HAND_GUESS_VERSION)


def hidden_hand_guess_runtime_dependencies(program):
    effects = tuple(program.effects)
    if (HIDDEN_HAND_GUESS_CAPABILITY not in program.capability_dependencies
            and HIDDEN_HAND_GUESS_MECHANIC not in program.coverage
            and not any(_marked(row) for row in nested_effects((*effects, *program.handlers)))):
        return ()
    if (not native.own_combat_free_cast_program(program)
            or not {BOUNDED_HAND_CAST_MECHANIC, HIDDEN_HAND_GUESS_MECHANIC,
                    CURRENT_ABILITY_FRAGMENT_COVERAGE} <= set(program.coverage)
            or FrozenMap(program.event_condition or {}) != SOURCE_COMBAT_DAMAGE_PLAYER_CONDITION
            or effects != (hidden_hand_guess_effect(),)
            or bounded_hand_cast_payload_dependencies(effects[0]) != HIDDEN_HAND_GUESS_DEPENDENCIES):
        raise ValueError("Private guessing requires one source combat damage trigger and a closed permission")
    return HIDDEN_HAND_GUESS_DEPENDENCIES


def _damage_occurrence(host, item):
    """Adapt a CR 707.10 stack copy to the native combat occurrence contract."""
    context = item.context
    if item.kind == "triggered_ability" and "copied_from_stack" in context:
        # Engine._copy_stack_item preserves an ability's kind. Never change the
        # live item or transfer the source controller's hand to the copy.
        parent = context["copied_from_stack"]
        if (type(parent) is not str or not parent or parent == item.ref
                or context.get("copy_permanent_spell") is not False
                or context.get("targets_chosen_at_creation") is not True
                or item.card_object_id is not None
                or item.controller not in host.state.players
                or context.get("source_controller") not in host.state.players):
            return False
        item = replace(item, kind="triggered_ability_copy")
    return native.own_combat_free_cast_item(item, host.state.players)


def _require_occurrence(host, item):
    program = host.semantics.get(item.semantic_key) if item and item.semantic_key else None
    try:
        required = hidden_hand_guess_runtime_dependencies(program) if program else ()
        if (not required or not set(required) <= set(program.capability_dependencies)
                or not host.semantic_program_is_current_trusted(program)
                or not _damage_occurrence(host, item)):
            raise ValueError(_INVALID)
    except (ValueError, TypeError, KeyError) as exc:
        raise GameRuleError(_INVALID) from exc


def _selected(host, item, receipt):
    if (receipt.stack != item.ref or receipt.controller != item.controller
            or receipt.guesser != item.context["target"] or receipt.guesser not in host.active_seats
            or receipt.source != item.context["source_logical_object_id"]):
        raise GameRuleError(_INVALID)
    card = host._resolve_object(receipt.controller, receipt.card, zones={"hand"}, owned_only=True)
    if (card.ref != receipt.card or card.owner != receipt.controller
            or card.logical_object_id != receipt.incarnation
            or card.object_id not in host.state.players[receipt.controller].zones["hand"]):
        raise GameRuleError(_INVALID)
    return card


def hand_mana_value(host, card):
    """Read the whole card before choosing any face or price."""
    from .face_characteristic_values import printed_face_mana_value

    record = host.card_record(card)
    if record.layout == "split" and len(record.faces) == 2:
        value = sum(printed_face_mana_value(face) for face in record.faces)
    elif record.layout in {"modal_dfc", "transform", "adventure"} and record.faces:
        value = printed_face_mana_value(record.faces[0])
    else:
        value = host._effective_card_data(card).get("mana_value")
    return public_mana_value({"mana_value": value})


def commitment(receipt):
    return discover_options_fingerprint((receipt.to_dict(),))


def _check_commitment(item, receipt):
    expected = commitment(receipt) if receipt else None
    if item.context.get(_COMMITMENT) != expected:
        raise GameRuleError(_INVALID)


def _cast_pairs(host, item, receipt):
    _check_commitment(item, receipt)
    card = _selected(host, item, receipt)
    if receipt.answer is None or (receipt.answer == "greater") == (hand_mana_value(host, card) > 4):
        return ()
    return tuple(fingerprinted_cast_option_pairs(
        host, item.controller, card, origin="hand", id_prefix=f"hand-guess:{item.ref}",
        method_filter=lambda method, face: method in (None, "fuse"),
        include_card_ref_in_id=True, label_from_offer=False,
    ))


def hand_guess_options(host, item, actor, effect):
    """Revalidate every round. Never hand card options to the guesser."""
    from .bounded_hand_cast import _live_item

    if item is None or _live_item(host, item.controller, item.ref) is not item:
        raise GameRuleError(_INVALID)
    _require_occurrence(host, item)
    guesser = item.context["target"]
    try:
        receipt = HandGuessReceipt.from_dict(effect["_receipt"]) if "_receipt" in effect else None
        responder = guesser if receipt and receipt.answer is None else item.controller
        base = hidden_hand_guess_effect()
        base["player"] = responder
        base[BOUNDED_HAND_CAST_FIELD]["guesser"] = guesser
        raw = {key: value for key, value in effect.items()
               if key not in {"_receipt", "_source", "_hand", "_options_fingerprint"}}
        if (actor != responder or actor not in host.active_seats or raw != base
                or type(raw[BOUNDED_HAND_CAST_FIELD]["schema_version"]) is not int
                or type(raw[BOUNDED_HAND_CAST_FIELD]["threshold"]) is not int
                or effect.get("_source", item.context["source_logical_object_id"])
                != item.context["source_logical_object_id"]):
            raise ValueError(_INVALID)
        _check_commitment(item, receipt)
        if receipt is None:
            return ()
        if receipt.answer is None:
            _selected(host, item, receipt)
            return ()
        return tuple(public for public, _, _ in _cast_pairs(host, item, receipt))
    except (ValueError, TypeError, KeyError) as exc:
        raise GameRuleError(_INVALID) from exc


def commit_hand_guess(host, item, intent):
    """Advance the expected private round or return the final cast pairs."""
    _require_occurrence(host, item)
    receipt = intent.hand_guess
    if intent.response is None and intent.options_fingerprint == commitment(receipt):
        if intent.replacement_selections:
            raise GameRuleError(_INVALID)
        _check_commitment(item, replace(receipt, answer=None) if receipt.answer is not None else None)
        _selected(host, item, receipt)
        # The authenticated continuation holds the private fields, while this
        # resolving item retains only the commitment needed to revalidate them.
        item.context[_COMMITMENT] = commitment(receipt)
        return None
    if receipt.answer is None:
        raise GameRuleError(_INVALID)
    pairs = _cast_pairs(host, item, receipt)
    if intent.response is not None:
        validate_cast_response(intent.response, receipt, pairs)
    return pairs


def validate_cast_response(response, receipt, pairs):
    from ..announced_damage import DAMAGE_ALLOCATION_FIELD

    # Forward only the canonical division. The ordinary cast proposal checks
    # the selected spell's schema and targets, then revalidates before payment.
    if (response.get("card") != receipt.card or not response.get("cost_option")
            or type(response["cost_option"]) is not str
            or type(response.get("x", 0)) is not int or response.get("x", 0) != 0
            or set(response) - {
                "card", "cost_option", "face", "cast_method", "from", "targets",
                "modes", "x", DAMAGE_ALLOCATION_FIELD, "discard_cards", "return_cards",
                "sacrifice_cards", "exile_cards", "tap_cards", "sacrifice",
            }):
        raise GameRuleError(_INVALID)
    if "modes" in response:
        # Bind modes to this card's issued price. Nonmodal target schemas
        # otherwise pass unknown modes through canonical_modes unchanged.
        choices = [option for option, _, _ in pairs
                   if option["id"] == response["cost_option"] and option["card"] == receipt.card]
        if len(choices) != 1:
            raise GameRuleError(_INVALID)
        legal = (choices[0].get("target_schema") or {}).get("legal_modes")
        selected = response["modes"]
        if (legal is None or not isinstance(selected, (tuple, list))
                or any(type(mode) is not str or mode not in legal for mode in selected)):
            raise GameRuleError(_INVALID)
        # The normal cast proposal still enforces the price, cardinality,
        # cross-mode constraints, targets and all additional costs.
