"""Certify that an approved draw interval has only its demonstrated observers."""

from .enchant_spec import SimpleEnchantSpec
from .loop_damage_event_closure import require_unmodified_noncombat_player_damage
from .loop_rule_closure import fixed_loop_activation
from .permissions import current_turn_controller
from .rules.object_continuation import CAST_COST_PROVENANCE_FIELD
from .semantic_runtime.ability_fragments import ENCHANT_FRAGMENT_HANDLER_ID, EnchantAbilityFragmentHandler


def closed_draw_prefix(host, seat, outcome, count) -> int:
    """Count the leading approved draws with a closed rules scope."""
    state = host.state
    if (count < 3 or count > outcome.safe_repeats(state, seat) or state.active_player != seat or state.step != "main"
            or state.annotations or state.delayed_triggers or state.pending_trigger_batches
            or state.continuous_effects or state.soulbond_pairs or host.semantics.runtime_handler_compatibility_enabled
            or any(current_turn_controller(state, actor) for actor in state.active_seats())):
        return 0
    require_unmodified_noncombat_player_damage(host, outcome.target)
    source = state.cards.get(state.stack[0].source_object_id)
    aura = next((card for card in state.cards.values() if card.ref == outcome.draw[0]), None)
    if (source is None or source.ref != outcome.source[0] or aura is None
            or source.controller != seat or aura.controller != seat or source.zone != "battlefield"
            or aura.zone != "battlefield" or aura.attached_to != source.object_id
            or list(source.attachments) != [aura.object_id]):
        return 0
    damage = {"op": "damage", "source": "$source", "target": "$target.0", "amount": outcome.damage}
    draw = {"op": "draw", "player": "$controller", "count": 1, "private": True}
    optional = {"op": "offer_optional_effect", "player": "$controller", "effects": [draw]}
    attachment_filter = {"all": [
        {"field": "source_attachment_target_ref", "op": "eq", "value": "$context.source"},
        {"field": "target_kind", "op": "eq", "value": "player"},
        {"field": "target", "op": "ne", "value": "$source.controller"},
    ]}
    found = set()
    for card in state.cards.values():
        if card.zone in {"outside", "library"}:
            continue
        if (not _plain_draw_object(card, turn_sequence=state.turn_sequence)
                or (card is not aura and card.attached_to) or (card is not source and card.attachments)):
            return 0
        for program in host.semantics.programs_for_oracle(card.oracle_id):
            if program.active_zone not in {card.zone, "all"} or program.event in {"resolve", "step.begin"}:
                continue
            if not program.effects and not program.handlers and program.event in {"continuous", "intrinsic_ability"}:
                continue
            if not host.semantic_program_is_current_trusted(program) or program.trigger_limit is not None:
                return 0
            if fixed_loop_activation(program):
                continue
            if (card is aura and program.event == "continuous" and not program.effects and len(program.handlers) == 1
                    and program.handlers[0].get("handler_id") == ENCHANT_FRAGMENT_HANDLER_ID
                    and EnchantAbilityFragmentHandler().validate(program.handlers[0]) == SimpleEnchantSpec("creature")):
                continue
            identity = card.ref, program.key
            if program.handlers or program.cost_schema:
                return 0
            if (card is source and program.event == "spell.cast" and program.effects == [draw]):
                continue
            if (identity == outcome.source and card is source and program.event == "card.drawn"
                    and program.event_condition == {"field": "player", "op": "eq", "value": "$source.controller"}
                    and program.effects == [damage] and program.target_schema == {
                        "zones": ["player", "battlefield"], "categories": ["player", "permanent"],
                        "predicate": "damageable", "count": 1,
                    }):
                found.add(identity)
            elif (identity == outcome.draw and card is aura and program.event == "damage.dealt"
                    and program.event_condition == attachment_filter and program.effects == [optional]
                    and program.target_schema is None):
                found.add(identity)
            else:
                return 0
    if found != {outcome.source, outcome.draw}:
        return 0
    for safe, identity in enumerate(reversed(state.players[seat].zones["library"][-count:])):
        card = state.cards[identity]
        if (card.owner != seat or card.controller != seat or not _plain_draw_object(card)
                or card.attachments or card.attached_to or host.card_record(card) is None):
            return safe
        if any(program.active_zone in {"library", "hand", "all"} and (
            program.handlers or program.effects or program.event not in {"continuous", "intrinsic_ability"}
        ) for program in host.semantics.programs_for_oracle(card.oracle_id)):
            return safe
    return count


def _plain_draw_object(card, *, turn_sequence: int | None = None) -> bool:
    return (card.object_kind == "card" and not card.is_token and not card.face_down and not card.phased_out
            and card.active_face is None
            and all(
                key == CAST_COST_PROVENANCE_FIELD
                or (
                    key == "last_permanent_activation"
                    and turn_sequence is not None
                    and value == [card.logical_object_id, turn_sequence]
                )
                for key, value in card.annotations.items()
            )
            and not card.counters and not card.temporary_keywords
            and card.permanent_composition is None and card.shared_type_doors is None
            and not card.marked_damage and not card.deathtouch_damage)
