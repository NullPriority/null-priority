"""One time travel instruction snapshots subjects and commits a single counter batch."""
from dataclasses import dataclass

from ..errors import GameRuleError
from ..native_rules import native
from .effect_shape_walkers import nested_effects
from .rdup_5_common import is_closed_native_program
from .spell_closure_common import is_unconditional_direct_spell_program

CAPABILITY = "counter.producer.time_travel"
DEPENDENCIES = (
    CAPABILITY, "keyword_action.time_travel", "counter.placement.quantity_replacement",
    "casting.lifecycle.fixed_zone_cast", "trigger.placement.apnap",
)


def time_travel_node_capabilities(*, effects, target_schema, mechanic_ids, cost_schema=None):
    if target_schema is not None and cost_schema is None:
        from .targeted_time import targeted_dependencies
        return targeted_dependencies(effects, target_schema, mechanic_ids)
    if (
        target_schema is None
        and "time-travel" in mechanic_ids
        and 1 <= len(effects) <= 3
        and all(effect == {"op": "time_travel"} for effect in effects)
    ):
        extras = []
        if "trigger-event-saga-chapter" in mechanic_ids:
            extras.append("counter.producer.saga_lore")
        if "trigger-event-normalized-damage" in mechanic_ids:
            extras.append("trigger.event.normalized_damage")
        if "fixed-typed-event-effect-trigger" in mechanic_ids:
            extras.append("trigger.effect.fixed_event")
        return (*DEPENDENCIES, *extras)
    return ()


def time_travel_program_dependencies(program):
    from .targeted_time import DAMAGE, DAMAGE_CAP, HAND, HAND_CAP
    from ..semantic_runtime.activated_abilities import ACTIVATED_ABILITY_CATALOG_HANDLER_ID
    from ..semantic_runtime.tokens_counters_girl_master_runtime import GIRL_CH3_CAPABILITY, GIRL_CH3_OP

    # The chapter schedules a repeating watch. Only its child instruction
    # travels, so never recognize the scheduler as direct time travel.
    if (GIRL_CH3_CAPABILITY in program.capability_dependencies
            or any(e.get("op") == GIRL_CH3_OP for e in program.effects)):
        if ((program.event, program.active_zone) != ("saga.chapter.3", "battlefield")
                or not program.ability_id.startswith("trigger:") or program.trigger_limit is not None
                or program.event_condition != {"field": "card", "op": "eq", "value": "$source.ref"}
                or program.handlers or program.cost_schema is not None or program.target_schema is not None
                or tuple(program.effects) != ({"op": GIRL_CH3_OP, "p2_b2_18_version": 1},)
                or type(program.effects[0]["p2_b2_18_version"]) is not int
                or {HAND_CAP, DAMAGE_CAP}.intersection(program.capability_dependencies)):
            raise ValueError("Delayed time travel needs its original third chapter and one controller watch")
        return (GIRL_CH3_CAPABILITY, "counter.producer.saga_lore", "trigger.event.normalized_damage", *DEPENDENCIES)
    if (not {CAPABILITY, HAND_CAP, DAMAGE_CAP}.intersection(program.capability_dependencies)
            and not {"time-travel", "reciprocal-hand-suspend", "temporary-block-subtype",
                     "shared-creature-type-damage"}.intersection(program.coverage)
            and not any(e.get("op") in {"time_travel", HAND} or DAMAGE in e
                        for e in nested_effects((*program.effects, *program.handlers)))):
        return ()
    required = time_travel_node_capabilities(
        effects=program.effects, target_schema=program.target_schema,
        mechanic_ids=program.coverage, cost_schema=program.cost_schema,
    )
    if not required and tuple(program.effects) == (
            {"op": "time_travel"}, {"op": "draw", "player": "$controller", "count": 1, "private": True}
    ) and type(program.effects[1]["count"]) is int and program.effects[1]["private"] is True:
        first = time_travel_node_capabilities(
            effects=program.effects[:1], target_schema=program.target_schema,
            mechanic_ids=program.coverage, cost_schema=program.cost_schema,
        )
        if first:
            required = (*first, "zone.draw.library_to_hand")
    if not required or program.event_condition is not None and program.event != "damage.dealt.self":
        raise ValueError("Expected a complete time travel instruction and its original target schema")
    is_spell = is_unconditional_direct_spell_program(program)
    is_activation = (
        (program.event, program.active_zone) == ("activate", "battlefield")
        and program.target_schema is None
        and program.cost_schema is not None
        and len(program.handlers) == 1
        and program.handlers[0].get("handler_id") == ACTIVATED_ABILITY_CATALOG_HANDLER_ID
        and program.ability_id.startswith("ability:")
    )
    is_combat_damage_trigger = (
        (program.event, program.active_zone) == ("damage.dealt.self", "battlefield")
        and program.target_schema is None
        and program.cost_schema is None
        and not program.handlers
        and program.ability_id.startswith("trigger:")
    )
    is_saga_chapter = (
        program.event.startswith("saga.chapter.")
        and program.active_zone == "battlefield"
        and program.target_schema is None
        and program.cost_schema is None
        and not program.handlers
        and program.ability_id.startswith("trigger:")
    )
    if not (is_spell or is_activation or is_combat_damage_trigger or is_saga_chapter):
        raise ValueError("Expected a complete spell, activation, or trigger time travel instruction")
    if (CAPABILITY in program.capability_dependencies and CAPABILITY not in required
            or HAND_CAP in program.capability_dependencies and HAND_CAP not in required
            or DAMAGE_CAP in program.capability_dependencies and DAMAGE_CAP not in required):
        raise ValueError("Missing represented time or damage instruction")
    return required


def is_closed_time_travel_program(program):
    return is_closed_native_program(time_travel_program_dependencies, program)


def time_subjects(host, actor):
    from ..suspend import _exile_suspend_spec

    cards = sorted((card for card in host.state.cards.values()
                    if card.zone in ("battlefield", "exile")), key=lambda card: card.ref)
    rows = [
        (card.zone, card.owner, card.controller or "", card.phased_out,
         card.zone == "exile" and not getattr(card, "face_down", False)
         and _exile_suspend_spec(host, card) is not None, card.counters.get("time", 0))
        for card in cards
    ]
    return tuple((cards[i].ref, cards[i].logical_object_id, rows[i][-1])
                 for i in native.time_travel(actor, rows))


@dataclass(frozen=True, slots=True)
class TimeTravelIntent:
    actor: str
    source_ref: str | None
    subjects: tuple[tuple[str, str, int], ...]
    decisions: tuple[str, ...]
    replacement_selections: tuple = ()

    def identity(self):
        return {"actor": self.actor, "source_ref": self.source_ref,
                "subjects": [list(row) for row in self.subjects], "decisions": list(self.decisions)}


def validate_time_identity(value):
    from ..semantic_choices.model import SemanticChoiceError
    from collections.abc import Mapping

    if (not isinstance(value, Mapping) or set(value) != {"actor", "source_ref", "subjects", "decisions"}
            or not isinstance(value["actor"], str) or not value["actor"]
            or value["source_ref"] is not None and not isinstance(value["source_ref"], str)
            or not isinstance(value["subjects"], (tuple, list)) or not value["subjects"]
            or not isinstance(value["decisions"], (tuple, list))
            or len(value["subjects"]) != len(value["decisions"])
            or any(not isinstance(row, (tuple, list)) or len(row) != 3
                   or not all(type(s) is str and s for s in row[:2])
                   or type(row[2]) is not int or row[2] < 1 for row in value["subjects"])
            or len({row[0] for row in value["subjects"]}) != len(value["subjects"])
            or any(d not in ("add", "remove", "keep") for d in value["decisions"])):
        raise SemanticChoiceError("Malformed time travel replacement identity")
    return TimeTravelIntent(**value).identity()


def execute_time_travel(host, intent):
    from ..counter_placement import (
        CounterPlacementRequest, finish_counter_placement_commit,
        plan_prepared_counter_placement_commit, prepare_counter_placements,
    )
    from ..counter_removal_events import capture_counter_removal_events, dispatch_counter_removal_events
    from ..counter_state import CounterChange, CounterStatePlan, commit_counter_changes, plan_counter_changes
    from ..suspend import suspend_last_counter_trigger_items
    from ..trigger_processing import enqueue_trigger_batch

    if (intent.subjects != time_subjects(host, intent.actor)
            or len(intent.subjects) != len(intent.decisions)
            or any(d not in ("add", "remove", "keep") for d in intent.decisions)):
        raise GameRuleError("Stale or invalid time travel selection")
    by_ref = {card.ref: card for card in host.state.cards.values()}
    additions, removals = [], []
    for (ref, identity, _), decision in zip(intent.subjects, intent.decisions, strict=True):
        card = by_ref[ref]
        if decision == "add":
            additions.append(CounterPlacementRequest(
                subject_kind="permanent", subject_id=card.object_id, counter_name="time",
                amount=1, placing_player=intent.actor, source_ref=intent.source_ref,
                effect_generated=True,
            ))
        elif decision == "remove":
            removals.append(CounterChange("permanent", card.object_id, "time", -1, card.zone, identity))
    if not additions and not removals:
        return
    prepared = prepare_counter_placements(host, additions, selections=intent.replacement_selections)
    placement = plan_prepared_counter_placement_commit(host, prepared)
    removal = plan_counter_changes(host, removals)
    if removal.ledger != placement.state_plan.ledger:
        raise GameRuleError("Time travel counter plans disagree on the current teams")
    removed = removal.transitions
    placed = placement.state_plan.transitions
    committed = commit_counter_changes(host, CounterStatePlan((*removed, *placed), ledger=removal.ledger))
    # Observe battlefield removals after all simultaneous changes, before stabilization.
    dispatch_counter_removal_events(host, capture_counter_removal_events(host, committed))
    finish_counter_placement_commit(host, placement, placed, reason="Time travel")
    from ..semantic_runtime.tokens_counters_07_runtime import exile_time_counter_removed_trigger_items
    triggers = (
        *suspend_last_counter_trigger_items(host, removed),
        *exile_time_counter_removed_trigger_items(host, removed, removing_player=intent.actor),
    )
    if triggers:
        enqueue_trigger_batch(host, triggers)
