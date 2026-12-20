"""Bound active rules before projecting a consented sacrifice-token cycle."""

from .entry_copy import copiable_oracle_id
from .fixed_token_production import TREASURE_TOKEN_CHARACTERISTICS
from .flashback import FLASHBACK_HANDLER_ID, FLASHBACK_RUNTIME_EVENT
from .loop_rule_closure import fixed_loop_activation
from .loop_sacrifice_tokens import SacrificeTokenReceipt
from .permissions import current_turn_controller
from .replacement.immutable import thaw_value
from .rules.announced_subtype_sacrifice import announced_subtype_sacrifice_choice
from .standard_token_abilities import standard_token_characteristics


def certify_sacrifice_token_projection(host, witness: SacrificeTokenReceipt) -> bool:
    state, plan = host.state, witness.plan
    seat = plan.seat
    if (state.active_player != seat or state.priority_player != seat or state.step != "main" or state.continuous_effects
            or state.pending_trigger_batches or state.delayed_triggers or state.annotations or state.soulbond_pairs
            or host.semantics.runtime_handler_compatibility_enabled
            or any(current_turn_controller(state, actor) for actor in state.active_seats())):
        return False
    cards = {card.ref: card for card in state.cards.values() if card.zone == "battlefield"}
    source, maker, token = (cards.get(ref) for ref in (plan.source, plan.trigger[0], witness.replacement))
    target = cards.get(plan.target)
    if any(card is None for card in (source, maker, token, target)) or not token.is_token:
        return False
    if any(card.controller != seat for card in (source, maker, token)):
        return False
    queued = state.stack[-1]
    ability = next((row for row in host._activated_abilities(source) if row.ability_id == plan.ability), None)
    if (ability is None or ability.activation_limit is not None or ability.activation_conditions or ability.sorcery_speed
            or thaw_value(ability.target_schema) != {"categories": ["permanent"], "count": 1,
                                                    "types_any": ["creature"], "zones": ["battlefield"]}
            or {color: amount for color, amount in ability.mana.items() if amount} != {plan.color: 1}
            or announced_subtype_sacrifice_choice(ability) is None or len(ability.choices) != 1
            or queued.semantic_key != ability.builtin_semantic_key):
        return False
    cost = announced_subtype_sacrifice_choice(ability).predicate
    subtypes = tuple(cost.get("subtypes_all", ()))
    if len(subtypes) != 1:
        return False
    found = set()
    for card in state.cards.values():
        if card.zone == "outside":
            continue
        if (card.face_down or card.phased_out or card.active_face is not None or card.attachments or card.attached_to
                or card.permanent_composition is not None or card.shared_type_doors is not None or card.counters
                or card.temporary_keywords or card.marked_damage or card.deathtouch_damage):
            return False
        if card.is_token:
            traits = card.annotations.get("token_characteristics", {})
            mana_token = plan.auto_mana and card.ref == witness.treasure
            expected_traits = standard_token_characteristics(TREASURE_TOKEN_CHARACTERISTICS) if mana_token else None
            if (card.zone != "battlefield" or card.controller != seat or not traits
                    or set(card.annotations) - {"token_characteristics", "copy_overrides", "token_copy_value_version"}
                    or card.annotations.get("copy_overrides", {}) != traits):
                return False
            if mana_token and (traits != expected_traits or card.tapped):
                return False
            if not mana_token and (set(traits) - {"type_line", "colors", "keywords", "power", "toughness"}
                                   or traits.get("keywords") or host._type_parts(str(traits.get("type_line", "")))[0] != {"creature"}):
                return False
        elif (
            card.object_kind != "card"
            or any(
                key != "last_permanent_activation" or value != [card.logical_object_id, state.turn_sequence]
                for key, value in card.annotations.items()
            )
        ):
            return False
        for program in host.semantics.programs_for_oracle(copiable_oracle_id(card)):
            if program.active_zone not in {card.zone, "all"} or program.event == "resolve":
                continue
            if not program.effects and not program.handlers and program.event in {"continuous", "intrinsic_ability"}:
                continue
            if not host.semantic_program_is_current_trusted(program) or program.trigger_limit is not None:
                return False
            if card.zone == "command" and fixed_loop_activation(program):
                continue
            if (card.zone == "graveyard" and program.event == FLASHBACK_RUNTIME_EVENT and not program.effects
                    and len(program.handlers) == 1 and program.handlers[0].get("handler_id") == FLASHBACK_HANDLER_ID):
                printed = host.card_record(card)
                if printed is not None and host._type_parts(printed.type_line)[0] == {"sorcery"}:
                    continue
            if card is source and program.key == queued.semantic_key and program.event == "activate":
                if program.effects != [{"op": "modify_stats_until_end_of_turn", "card": "$target.0",
                                        "power": "$x", "toughness": "$neg_x"}]:
                    return False
                found.add("activate")
            elif card is source and program.event == "token.create" and not program.effects and len(program.handlers) == 1:
                handler = program.handlers[0]
                recipe = handler.get("token", {})
                facts = token.annotations.get("token_characteristics", {})
                if (handler.get("handler_id") != "replacement.token.additional.v3"
                        or handler.get("quantity") != "match_pending_creation"
                        or handler.get("condition") != {"event_controller": "source_controller", "created_types_all": [], "created_subtypes_all": []}
                        or {key: value for key, value in recipe.items() if key not in {"name", "literal_token_name_version"}}
                        != {key: value for key, value in facts.items() if key != "keywords"}
                        or recipe.get("name") != token.printed_name or facts.get("keywords")):
                    return False
                found.add("replace")
            elif card is maker and program.key == plan.trigger[1] and program.event == "creature.dies":
                if (program.handlers or program.target_schema or program.cost_schema or program.event_condition != {"all": [
                    {"field": "controller", "op": "eq", "value": "$source.controller"},
                    {"field": "card", "op": "ne", "value": "$source.ref"},
                ]} or program.effects != [{"op": "create_token", "controller": "$controller", "name": "Treasure Token",
                                          "quantity": 1, "characteristics": {**TREASURE_TOKEN_CHARACTERISTICS,
                                                                                "literal_token_name_version": 1}}]):
                    return False
                found.add("create")
            else:
                return False
    return found == {"activate", "replace", "create"}
