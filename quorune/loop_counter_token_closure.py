"""Bound the public observers of a recurring token and counter exchange."""

from .entry_copy import copiable_oracle_id
from .evolve import EVOLVE_EVENT_CONDITION_FIELD
from .permissions import current_turn_controller
from .rules.object_continuation import CAST_COST_PROVENANCE_FIELD, CastCostProvenance, ObjectContinuationError


def _valid_cast_cost_provenance(card, value) -> bool:
    if card.zone != "battlefield":
        return False
    try:
        provenance = CastCostProvenance.from_dict(value)
    except ObjectContinuationError:
        return False
    return provenance.binding.matches_current(
        object_id=card.object_id,
        zone=card.zone,
        logical_object_id=card.logical_object_id,
    )


def certify_counter_token_cycle(host, seat, object_id, witness) -> bool:
    state = host.state
    target = state.cards.get(object_id)
    if (target is None or target.zone != "battlefield" or target.controller != seat
            or len(witness) != 2 or witness[0] == witness[1] or witness[1][0] != target.ref
            or state.active_player != seat or state.step != "main" or len(state.stack) != 1
            or state.continuous_effects or state.pending_trigger_batches or state.delayed_triggers or state.annotations
            or state.soulbond_pairs or host.semantics.runtime_handler_compatibility_enabled
            or any(current_turn_controller(state, player) for player in state.active_seats())):
        return False
    if state.stack[0].targets != [target.ref] or state.stack[0].semantic_key != witness[0][1]:
        return False
    token = next((card for card in state.cards.values() if card.ref == state.stack[0].context.get("card")), None)
    if token is None or not token.is_token or token.zone != "battlefield" or token.controller != seat:
        return False
    counter_effect = {"op": "place_counters", "card": "$target.0", "counter": "+1/+1", "amount": 1, "source": "$source"}
    enter_condition = {"all": [
        {"field": "types", "op": "contains_any", "value": ["creature"]},
        {"field": "colors", "op": "contains_any", "value": ["G"]},
        {"field": "controller", "op": "eq", "value": "$source.controller"},
        {"field": "card", "op": "ne", "value": "$source.ref"},
    ]}
    put_condition = {"all": [
        {"field": "counter", "op": "eq", "value": "+1/+1"},
        {"field": "card", "op": "eq", "value": "$source.ref"},
        {"field": "amount", "op": "gte", "value": 1},
    ]}
    found = set()
    for card in state.cards.values():
        if card.zone == "outside":
            continue
        if (card.face_down or card.phased_out or card.active_face is not None or card.attachments or card.attached_to
                or card.permanent_composition is not None or card.shared_type_doors is not None
                or card.temporary_keywords or card.marked_damage or card.deathtouch_damage):
            return False
        if card.is_token:
            if (card.controller != seat or card.zone != "battlefield" or card.counters or card.annotations != token.annotations
                    or card.object_kind != "token"):
                return False
        elif card.object_kind != "card" or any(
            key != CAST_COST_PROVENANCE_FIELD or not _valid_cast_cost_provenance(card, value)
            for key, value in card.annotations.items()
        ):
            return False
        for program in host.semantics.programs_for_oracle(copiable_oracle_id(card)):
            if program.active_zone not in {card.zone, "all"} or program.event in {"resolve", "activate", "cast.permission"}:
                continue
            if not program.effects and not program.handlers and program.event in {"continuous", "intrinsic_ability"}:
                continue
            if program.handlers or program.trigger_limit is not None or not host.semantic_program_is_current_trusted(program):
                return False
            identity = card.ref, program.key
            if (identity == witness[0] and program.event == "permanent.enter"
                    and program.effects == [counter_effect] and program.event_condition == enter_condition):
                found.add(identity)
                continue
            if identity == witness[1] and program.event == "counter.put" and program.event_condition == put_condition:
                if len(program.effects) != 1:
                    return False
                choice = program.effects[0]
                effects = choice.get("effects", ())
                if choice.get("op") != "offer_optional_effect" or choice.get("player") != "$controller" or len(effects) != 1:
                    return False
                creation = effects[0]
                characteristics = creation.get("characteristics")
                if (set(creation) != {"op", "controller", "name", "quantity", "characteristics"}
                        or creation.get("op") != "create_token" or creation.get("controller") != "$controller"
                        or creation.get("quantity") != 1 or creation.get("name") != token.printed_name
                        or not isinstance(characteristics, dict)
                        or set(characteristics) - {"colors", "power", "toughness", "type_line", "literal_token_name_version"}):
                    return False
                found.add(identity)
                continue
            if (card is target and program.event == "creature.enter"
                    and program.event_condition == {"field": EVOLVE_EVENT_CONDITION_FIELD, "op": "truthy"}
                    and program.effects == [{**counter_effect, "card": "$source"}]):
                printed = host._effective_card_data(target)
                entrant = host._effective_card_data(token)
                try:
                    if any(int(entrant[key]) > int(printed[key]) for key in ("power", "toughness")):
                        return False
                except (TypeError, ValueError, KeyError):
                    return False
                continue
            return False
    return found == set(witness)
