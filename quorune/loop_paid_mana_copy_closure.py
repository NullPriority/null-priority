"""Certify public fixed-payment ability-copy repeats without selecting card identities."""

from .loop_rule_closure import fixed_loop_activation
from .mana import MANA_COLORS
from .permissions import current_turn_controller


def certify_paid_mana_copy(host, seat, witness, gain) -> bool:
    state = host.state
    if (state.active_player != seat or state.step != "main" or state.continuous_effects or state.annotations
            or state.delayed_triggers or state.pending_trigger_batches or state.soulbond_pairs
            or host.semantics.runtime_handler_compatibility_enabled
            or any(current_turn_controller(state, actor) for actor in state.active_seats())
            or state.players[seat].stats.get("reversible_mana_activations")
            or len(gain) != 1 or len(witness.bundle) != 1 or len(witness.payment) != 1):
        return False
    color, amount = witness.bundle[0]
    cost_type, copy_price = witness.payment[0]
    if gain[0][0] != color or cost_type not in {color, "GENERIC"} or any(
        value and symbol != color for symbol, value in state.players[seat].mana_pool.items()
    ):
        return False
    cards = {card.ref: card for card in state.cards.values() if card.zone == "battlefield"}
    source, copier = cards.get(witness.source), cards.get(witness.copier)
    if source is None or copier is None or source.controller != seat or copier.controller != seat or source.tapped:
        return False
    copy_cost = {symbol: copy_price if symbol == cost_type else 0 for symbol in (*MANA_COLORS, "GENERIC")}
    copy_effect = {
        "op": "offer_optional_mana_payment", "schema_version": 19, "player": "$controller",
        "payment": {"schema_version": 2, "kind": "mana", "amount": 1, "requirements": copy_cost, "predicate": None},
        "cost": copy_cost,
        "effects": [{"op": "copy_stack_item", "stack": "$context.stack",
                     "activation_copy_source": "$context.activation_copy_source"}],
    }
    found = set()
    for card in state.cards.values():
        if card.zone in {"outside", "library"}:
            continue
        if (card.face_down or card.phased_out or card.active_face is not None or card.is_token
                or card.attachments or card.attached_to
                or any(
                    key != "last_permanent_activation" or value != [card.logical_object_id, state.turn_sequence]
                    for key, value in card.annotations.items()
                )
                or card.permanent_composition is not None
                or card.shared_type_doors is not None or card.temporary_keywords or card.marked_damage or card.counters
                or card.deathtouch_damage or card.object_kind != "card"):
            return False
        for program in host.semantics.programs_for_oracle(card.oracle_id):
            if program.active_zone not in {card.zone, "all"} or program.event in {"resolve", "step.begin", "untap.step"}:
                continue
            if not program.effects and not program.handlers and program.event in {"continuous", "intrinsic_ability"}:
                continue
            if not host.semantic_program_is_current_trusted(program) or program.trigger_limit is not None:
                return False
            if (card is copier and program.key == witness.copy_program and program.event == "ability.nonmana.activated"
                    and program.event_condition == {"field": "player", "op": "eq", "value": "$source.controller"}
                    and program.effects == [copy_effect] and not program.handlers and not program.cost_schema
                    and not program.target_schema):
                found.add("copy")
                continue
            if card is not source or program.event != "activate":
                if fixed_loop_activation(program):
                    continue
                return False
            catalogs = [entry.get("ability", {}) for entry in program.handlers
                        if entry.get("handler_id") == "activation.catalog.pinned.v1"]
            if len(catalogs) != 1:
                return False
            ability, = catalogs
            if any(ability.get(key) for key in (
                "untap_source", "discard_source", "sacrifice_source", "exile_source", "life_payment", "energy_payment",
                "loyalty_delta", "choices", "uncompiled_costs", "complex_symbols", "activation_conditions",
                "activation_limit", "target_schema", "mana_spend_restriction", "dynamic_mana_output",
                "mana_cost_options", "generic_reduction_per_legendary_creature", "color_set_mana_output",
            )):
                return False
            if ability.get("ability_id") == witness.mana_ability:
                if (ability.get("tap_source") is not True or ability.get("mana_ability") is not True
                        or any(ability.get("mana", {}).values()) or program.effects
                        or {entry.get("handler_id") for entry in program.handlers}
                        != {"activation.catalog.pinned.v1", "ability.activated.mana.fixed-output.v1"}
                        or ability.get("fixed_mana_outputs") != [{"bundle": {
                            symbol: amount if symbol == color else 0 for symbol in MANA_COLORS
                        }}]):
                    return False
                found.add("mana")
            elif ability.get("ability_id") == witness.untap_ability:
                requirements = ability.get("mana", {})
                price = sum(requirements.values())
                if (ability.get("tap_source") or ability.get("mana_ability") or len(program.handlers) != 1
                        or program.effects != [{"op": "untap", "card": "$source.zone_object"}]
                        or any(value and symbol not in {color, "GENERIC"} for symbol, value in requirements.items())
                        or 2 * amount - price - copy_price != gain[0][1]):
                    return False
                found.add("untap")
            else:
                return False
    return found == {"mana", "untap", "copy"}
