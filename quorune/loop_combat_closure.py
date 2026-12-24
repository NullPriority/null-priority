"""Bound the rules that can observe a projected extra-combat cycle."""

from collections.abc import Mapping
from typing import TYPE_CHECKING

from .affected_permanents import combat_player_land_tap_effect, fixed_controller_land_untap_effect
from .entry_copy import copiable_oracle_id
from .extra_combat_model import ExtraCombatUntap, extra_combat_effect
from .loop_combat_outcome import _same_grant
from .permissions import current_turn_controller
from .rules.attacking_token_results import ATTACKING_TOKEN_OPERATION

if TYPE_CHECKING:
    from .engine import CommanderEngine
    from .loop_shortcut import _ObservedStep
    from .model import GameState


def _optional_attack_trigger(program) -> bool:
    if program.event != "creature.attacks" or len(program.effects) != 1:
        return False
    outer = program.effects[0]
    effects = outer.get("effects", ())
    condition = (program.event_condition or {}).get("all", ())
    return (
        outer.get("op") == "offer_optional_effect" and outer.get("player") == "$controller"
        and len(effects) == 1 and effects[0].get("op") == ATTACKING_TOKEN_OPERATION
        and len(condition) == 2
        and condition[0] == {"field": "attacker_characteristics_version", "op": "eq", "value": 1}
        and condition[1].get("field") == "attacker_characteristics_subtypes"
        and condition[1].get("op") == "contains_any"
        and isinstance(condition[1].get("value"), (list, tuple))
    )


def certify_combat_cycle(
    host: "CommanderEngine", before: "GameState", steps: "tuple[_ObservedStep, ...]",
) -> bool:
    """Identify a closed board with only the witnessed attack, recharge and extra combat effects."""
    state = host.state
    seat = state.active_player
    if (seat is None or state.step != "combat_damage" or state.extra_combat_phases != 1
            or state.damage_prevention_shields or state.damage_redirections or state.pending_trigger_batches
            or state.delayed_triggers or state.annotations or state.soulbond_pairs or state.monarch or state.initiative
            or host.semantics.runtime_handler_compatibility_enabled
            or any(current_turn_controller(state, player) for player in state.active_seats())):
        return False
    attacks = [step.choices.get("attackers") for step in steps if step.kind == "combat.attackers"]
    activations = [step for step in steps if step.offer.get("action") == "activate"]
    choices = [step for step in steps if step.kind == "semantic.choice"]
    if (len(attacks) != 1 or not isinstance(attacks[0], Mapping) or len(attacks[0]) != 1
            or len(activations) != 1 or len(choices) != 1 or choices[0].choices != {"choice": "decline"}):
        return False
    attack_ref, target = next(iter(attacks[0].items()))
    activation = activations[0]
    cost = activation.offer.get("cost_summary")
    if (activation.seat != seat or activation.choices != {"pay": "auto"}
            or activation.offer.get("source") != attack_ref or target not in state.active_seats() or target == seat
            or not isinstance(cost, Mapping) or set(cost) != {"m"}
            or not isinstance(cost["m"], Mapping) or not cost["m"]
            or any(type(amount) is not int or amount < 1 for amount in cost["m"].values())):
        return False
    public = state.events[len(before.events):]
    trigger_rows = [event for event in public if event.code == "stack.trigger"]
    if len(trigger_rows) != 2 or any(row.actor != seat for row in trigger_rows):
        return False
    attack_trigger, damage_trigger = ((row.details.get("source"), row.details.get("semantic_program"))
                                     for row in trigger_rows)
    if attack_trigger[0] != attack_ref:
        return False

    attacker = next((card for card in state.cards.values() if card.ref == attack_ref), None)
    grants = state.continuous_effects or []
    if (attacker is None or not grants
            or any(not _same_grant(grants[-1], entry) for entry in grants)
            or grants[-1].source_id != attacker.object_id
            or tuple(row.logical_object_id for row in grants[-1].locked_objects) != (attacker.logical_object_id,)):
        return False

    allowed_activation = extra_combat_effect(ExtraCombatUntap.ATTACKING_CREATURES_WITH_KEYWORDS)
    damage_effects = [combat_player_land_tap_effect(), fixed_controller_land_untap_effect()]
    damage_condition = {"all": [
        {"field": "source_controller", "op": "eq", "value": "$source.controller"},
        {"field": "source_types", "op": "contains_any", "value": ["creature"]},
        {"field": "target_kind", "op": "eq", "value": "player"},
        {"field": "combat", "op": "truthy", "value": True},
    ]}
    found = set()
    for card in state.cards.values():
        if card.zone == "outside":
            continue
        if (card.object_kind != "card" or card.is_token or card.face_down or card.phased_out or card.active_face is not None
                or card.attachments or card.attached_to
                or any(
                    key != "last_permanent_activation" or value != [card.logical_object_id, state.turn_sequence]
                    for key, value in card.annotations.items()
                )
                or card.permanent_composition is not None
                or card.shared_type_doors is not None or card.temporary_keywords or card.counters or card.marked_damage
                or card.deathtouch_damage):
            return False
        if card.zone == "battlefield":
            printed = host.card_record(card)
            if printed is None:
                return False
            types, _, supertypes = host._type_parts(printed.type_line)
            if card is not attacker and card.ref != damage_trigger[0] and (types != {"land"} or supertypes != {"basic"}):
                return False
            if printed.keywords:
                return False
        for program in host.semantics.programs_for_oracle(copiable_oracle_id(card)):
            if program.active_zone not in {card.zone, "all"} or program.event == "resolve":
                continue
            if not program.effects and not program.handlers and program.event in {"continuous", "intrinsic_ability"}:
                continue
            if not host.semantic_program_is_current_trusted(program) or program.trigger_limit is not None:
                return False
            identity = card.ref, program.key
            if identity == attack_trigger and not program.handlers and _optional_attack_trigger(program):
                found.add("attack")
            elif (identity == damage_trigger and program.event == "damage.dealt" and not program.handlers
                  and program.effects == damage_effects and program.event_condition == damage_condition
                  and "one_or_more_event_batch" in program.coverage):
                found.add("damage")
            elif (card is attacker and program.event == "activate" and program.effects == [allowed_activation]
                  and any(handler.get("ability", {}).get("ability_id") == activation.offer.get("ability")
                          for handler in program.handlers)):
                found.add("activate")
            elif (card.zone == "command" and program.event == "activate" and all(
                not handler.get("ability", {}).get("activation_conditions") for handler in program.handlers
            )):
                continue
            else:
                return False
    return found == {"attack", "damage", "activate"}
