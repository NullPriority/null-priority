"""Closed rules envelope for projecting a demonstrated copy-and-untap cycle."""

from __future__ import annotations

from typing import TYPE_CHECKING

from .entry_copy import copiable_oracle_id
from .loop_entry_ping import life_independent_activation, off_board_programs_are_inert
from .permissions import current_turn_controller
from .shortcut_priority import observed_stack_targets
from .token_copy_recipes import TokenCopyRecipeSpec

if TYPE_CHECKING:
    from .engine import CommanderEngine
    from .loop_entry_ping import EntryPing
    from .loop_shortcut import _ObservedStep


def certify_token_copy_cycle(
    host: CommanderEngine, seat: str, steps: tuple[_ObservedStep, ...], *, ping: EntryPing | None = None,
) -> bool:
    """Recognize one closed recipe by native effects and choices, without card identities."""
    state = host.state
    moves = [step for step in steps if step.action_id != "pass"]
    expected = ("priority", "semantic.target", "semantic.choice")
    if ping is not None:
        expected = ("priority", "trigger.order", "semantic.target", "semantic.choice")
        if state.damage_prevention_shields or state.damage_redirections:
            return False
    if (any(step.seat != seat for step in moves) or tuple(step.kind for step in moves) != expected
            or state.active_player != seat or state.step != "main" or state.stack
            or state.pending_trigger_batches or state.continuous_effects
            or any(current_turn_controller(state, player) for player in state.active_seats())
            or host.semantics.runtime_handler_compatibility_enabled):
        return False
    activation, target_choice, option = moves[0], moves[-2], moves[-1]
    if ping is not None and not any(item[:2] == (ping.source, ping.program) for item in moves[1].trigger_order):
        return False
    source_ref = activation.offer.get("source")
    copy_target = observed_stack_targets(activation.choices.get("targets"))
    if (
        activation.offer.get("action") != "activate" or not source_ref or copy_target is None or len(copy_target) != 1
        or observed_stack_targets(target_choice.choices.get("targets")) != (source_ref,)
        or option.choices != {"choice": "untap"}
    ):
        return False
    battlefield = {card.ref: card for card in state.cards.values() if card.zone == "battlefield"}
    source, copied = battlefield.get(source_ref), battlefield.get(copy_target[0])
    if source is None or copied is None or source is copied:
        return False
    def _has_unexpected_annotations(card):
        return any(
            key != "last_permanent_activation" or value != [card.logical_object_id, state.turn_sequence]
            for key, value in card.annotations.items()
        )
    if any(
        card.controller != seat or card.is_token or card.face_down or card.phased_out or card.tapped
        or _has_unexpected_annotations(card) or card.permanent_composition is not None or card.shared_type_doors is not None
        or card.attachments or card.attached_to or card.temporary_keywords
        for card in (source, copied)
    ):
        return False

    # The exact issued ability and its compiled resolution must cover the full
    # recurring transition. Decisions do not derive authority from Oracle prose.
    if activation.offer.get("cost_summary") != {"tap": 1}:
        return False
    ability = next((entry for entry in host._activated_abilities(source)
                    if entry.ability_id == activation.offer.get("ability")), None)
    resolution = host.semantics.get(ability.builtin_semantic_key) if ability is not None else None
    if resolution is None or len(resolution.effects) != 1 or not host.semantic_program_is_current_trusted(resolution):
        return False
    effect = resolution.effects[0]
    if (set(effect) != {"op", "controller", "quantity", "copy_spec"}
            or effect["op"] != "create_token" or effect["controller"] != "$controller" or effect["quantity"] != 1):
        return False
    try:
        recipe = TokenCopyRecipeSpec.from_dict(effect["copy_spec"])
    except (KeyError, TypeError, ValueError):
        return False
    if recipe.origin != "target" or recipe.schema_version != 1 or recipe.exception.add_ability_fragments:
        return False

    copies = tuple(card for card in battlefield.values() if card.is_token)
    if any(
        card.controller != seat or card.owner != seat or card.face_down or card.phased_out
        or card.annotations.get("copied_from") != copied.object_id
        or card.counters or card.marked_damage or card.deathtouch_damage
        or card.attachments or card.attached_to or card.permanent_composition is not None
        or set(card.annotations) - {"copied_from", "copy_overrides", "token_copy_value_version"}
        for card in copies
    ) or not copies:
        return False
    known_copy_ids = {card.object_id for card in copies}
    if any(not trigger.referred_object_ids or not set(trigger.referred_object_ids).issubset(known_copy_ids)
           or trigger.event_kind != "step.begin" or trigger.condition != {"phase": "ending", "step": "end_step"}
           for trigger in state.delayed_triggers):
        return False
    observed_trigger = None
    found_ping = ping is None
    for card in state.cards.values():
        if card.zone == "outside":
            continue
        if card.zone == "battlefield" and (card.phased_out or card.face_down or card.permanent_composition is not None
                                            or card.shared_type_doors is not None):
            return False
        if card.zone == "battlefield" and card is not source and card is not copied and not card.is_token:
            if _has_unexpected_annotations(card) or card.attachments or card.attached_to:
                return False
        programs = host.semantics.programs_for_oracle(copiable_oracle_id(card))
        if ping is not None and card.zone != "battlefield" and not off_board_programs_are_inert(programs):
            return False
        for program in programs:
            if program.active_zone not in {card.zone, "all"}:
                continue
            if program.key == resolution.key and card is source:
                continue
            if program.event in {"resolve", "activate", "cast.permission"}:
                if ping is not None and (
                    program.event == "cast.permission"
                    or (program.event == "activate" and not life_independent_activation(program))
                ):
                    return False
                continue
            if ping is not None and ping.matches_program(card, program) and host.semantic_program_is_current_trusted(program):
                found_ping = True
                continue
            if (program.event == "intrinsic_ability" and not program.effects and not program.handlers
                    and "intrinsic_basic_land_mana" in program.coverage):
                continue
            if program.event == "continuous" and not program.effects and not program.handlers:
                continue
            if (
                card.zone == "battlefield" and (card is copied or card.is_token)
                and program.event == "permanent.enter.self" and program.active_zone == "battlefield"
                and not program.handlers and not program.event_condition and program.trigger_limit is None
                and host.semantic_program_is_current_trusted(program) and len(program.effects) == 1
            ):
                choice = program.effects[0]
                if (set(choice) == {"op", "player", "prompt", "options", "then_by_choice"}
                        and choice.get("op") == "choose_option" and choice.get("player") == "$controller"
                        and choice.get("then_by_choice", {}).get("untap") == [{"op": "untap", "card": "$target.0"}]
                        and observed_trigger in {None, program.key}):
                    observed_trigger = program.key
                    continue
            return False
    return found_ping and observed_trigger is not None and not host._static_component_candidate_effects()
