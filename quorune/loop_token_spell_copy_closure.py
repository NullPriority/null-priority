"""Check the rules scope of a hasty spell-copy token recurrence."""

from .loop_rule_closure import fixed_loop_activation
from .rules.object_continuation import CAST_COST_PROVENANCE_FIELD
from .loop_token_spell_copy import token_spell_copy_specimen
from .permissions import current_turn_controller


def certify_token_spell_copy(host, seat, outcome) -> bool:
    state = host.state
    if (state.active_player != seat or state.step != "main" or state.annotations
            or state.continuous_effects or state.pending_trigger_batches or state.soulbond_pairs
            or host.semantics.runtime_handler_compatibility_enabled
            or any(current_turn_controller(state, actor) for actor in state.active_seats())
            or any(trigger.event_kind != "step.begin" or trigger.condition != {"phase": "ending", "step": "end_step"}
                   for trigger in state.delayed_triggers)):
        return False
    original, trigger = state.stack
    specimen = token_spell_copy_specimen(state, outcome)
    if (original.ref != outcome.original or specimen is None or specimen.controller != seat
            or specimen.zone != "battlefield"
            or trigger.semantic_key != outcome.trigger_program or trigger.source_object_id not in state.cards):
        return False
    follows_source = outcome.specimen is None
    root = _physical_copy_root(state, specimen) if follows_source else specimen
    if root is None or root.is_token or root.zone != "battlefield" or root.owner != seat or root.controller != seat:
        return False
    expected_overrides = specimen.annotations.get("copy_overrides") if follows_source else None
    if follows_source and (not specimen.is_token or expected_overrides is None):
        return False
    verified = {root.object_id}
    found = set()
    for card in state.cards.values():
        if card.zone in {"library", "outside"}:
            continue
        if (card.face_down or card.phased_out or card.active_face is not None or card.attachments or card.attached_to
                or card.permanent_composition is not None or card.shared_type_doors is not None or card.temporary_keywords
                or card.marked_damage or card.counters or card.deathtouch_damage):
            return False
        if card.is_token:
            if (card.controller != seat or card.owner != seat or card.zone != "battlefield"
                    or card.oracle_id != root.oracle_id
                    or set(card.annotations) != {"copied_from", "copy_overrides", "token_copy_value_version"}):
                return False
            if follows_source:
                if not _matches_copy_lineage(state, card, root, expected_overrides, verified):
                    return False
            elif card.annotations.get("copied_from") != root.object_id:
                return False
        elif any(key != CAST_COST_PROVENANCE_FIELD for key in card.annotations) or card.object_kind != "card":
            return False
        for program in host.semantics.programs_for_oracle(card.oracle_id):
            if program.active_zone not in {card.zone, "all"} or program.event in {"step.begin", "untap.step", "cast.cost"}:
                continue
            if not program.effects and not program.handlers and program.event in {"continuous", "intrinsic_ability"}:
                continue
            if not host.semantic_program_is_current_trusted(program) or program.trigger_limit is not None:
                return False
            if card.object_id == original.card_object_id and program.key == original.semantic_key:
                if (program.event != "resolve" or program.event_condition or program.handlers
                        or program.effects != [{"op": "create_token_batch", "controller": "$controller",
                                               "copy_batch": {"schema_version": 3, "kind": "announced_hasty_copies"}}]):
                    return False
                found.add("spell")
                continue
            if ((card is root or card.is_token) and program.key == outcome.trigger_program
                    and program.event == "permanent.enter.self" and not program.handlers and not program.event_condition
                    and program.effects == [{"op": "copy_stack_item", "stack": "$target.0"}]):
                found.add("trigger")
                continue
            if not fixed_loop_activation(program):
                return False
    return found == {"spell", "trigger"}


def _physical_copy_root(state, card):
    seen = set()
    while card is not None and card.is_token:
        if card.object_id in seen:
            return None
        seen.add(card.object_id)
        card = state.cards.get(card.annotations.get("copied_from"))
    return card


def _matches_copy_lineage(state, card, root, expected_overrides, verified) -> bool:
    seen = set()
    while card is not None and card.object_id not in verified:
        if (card.object_id in seen or not card.is_token or card.zone != "battlefield"
                or card.oracle_id != root.oracle_id or card.owner != root.owner or card.controller != root.controller
                or card.annotations.get("copy_overrides") != expected_overrides):
            return False
        seen.add(card.object_id)
        card = state.cards.get(card.annotations.get("copied_from"))
    if card is None:
        return False
    verified.update(seen)
    return True
