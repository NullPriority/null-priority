from __future__ import annotations

"""Canonical owner for turn selection and phase/step progression."""

import copy
from .rules.team_combat import TeamCombat
from dataclasses import replace

from typing import Any, Mapping, Protocol, Sequence

from .additional_beginning_model import AdditionalBeginningPhases
from .additional_end_step_model import (
    AdditionalEndSteps, END_STEP_BOUNDARY, END_STEP_INSTANCE_FIELD, current_end_step,
)
from .extra_combat_model import (
    MAIN_PHASE_COMBAT_GRANT_FIELD, MainPhaseCombatSchedule as LegacyMainPhaseCombatSchedule,
    MainPhaseInsertion, own_main_phase_for_combat,
)
from .rules.main_phase_combat_model import MAIN_PHASES, POSTCOMBAT_MAIN, MainPhaseCombatInstruction, MainPhaseCombatSchedule
from .errors import GameRuleError, StateInvariantError
from .continuous_effect_model import ContinuousEffectDuration, Layer
from .continuous_effect_state import (
    expire_end_of_turn_continuous_effects,
    expire_next_turn_continuous_effects,
    expire_recipient_controller_untap_effects,
    next_turn_expiry_players,
)
from .control_effects import synchronize_control_effects
from .damage_prevention import expire_end_of_turn_damage_modifiers, expire_next_turn_damage_modifiers
from .impulse_access import expire_next_end_step_play_permissions, expire_temporary_play_permissions
from .opponent_library_exile import expire_opponent_library_exile_play_permissions
from .turn_skip_model import ScheduledTurnSkip, TurnBoundary, TurnSkipScope, TurnSkipSpec
from .rules.land_play_permissions import (
    reset_additional_land_play_permissions,
)
from .rules.next_spell_payment import expire_temporary_cast_ability_grants
from .model import (
    GameState,
    StackItem,
    TurnEntry,
    YieldPolicy,
)
from .turn_history import roll_turn_history
from .turn_priority_model import (
    NEXT_TURN_CONTROL_LIFETIME_VERSION_FIELD, TURN_CONTROL_LIFETIME_VERSION_FIELD,
    apnap_participants, read_turn_control_lifetime_version,
)
from .trigger_processing import (
    clear_pending_trigger_batches,
    expire_controlled_combat_token_triggers,
    expire_turn_attacker_untap_triggers,
    expire_same_turn_spell_cast_triggers,
    expire_target_death_return_triggers,
    expire_watched_combat_draw_triggers,
    matching_delayed_triggers,
)
from .util import unique_preserving_order


TURN_STEPS: tuple[tuple[str, str], ...] = (
    ("beginning", "untap"),
    ("beginning", "upkeep"),
    ("beginning", "draw"),
    ("precombat_main", "main"),
    ("combat", "beginning_combat"),
    ("combat", "declare_attackers"),
    ("combat", "declare_blockers"),
    ("combat", "combat_damage"),
    ("combat", "end_combat"),
    ("postcombat_main", "main"),
    ("ending", "end_step"),
    ("ending", "cleanup"),
)

_COMBAT_START_INDEX = TURN_STEPS.index(("combat", "beginning_combat"))
_COMBAT_END_INDEX = TURN_STEPS.index(("postcombat_main", "main"))
_END_STEP_INDEX = TURN_STEPS.index(("ending", "end_step"))
_END_TURN_CLEANUP_PENDING = "end_turn_cleanup_pending"


def pending_ending_for(state: GameState) -> dict[str, Any] | None:
    rows = [row for row in state.annotations
            if row.get("kind") == _END_TURN_CLEANUP_PENDING]
    if len(rows) > 1:
        raise StateInvariantError("Multiple pending endings")
    return rows[0] if rows else None


class TurnStepHost(Protocol):
    """Narrow engine port used by the turn scheduler."""

    state: GameState
    permissions: Any

    @property
    def active_seats(self) -> list[str]: ...

    def apnap_order(self) -> list[str]: ...

    def _combat_sides(self) -> TeamCombat: ...

    def _next_ref(self, prefix: str) -> str: ...

    def _next_active_after(self, seat: str) -> str: ...

    def _require_seat(self, seat: str, *, in_game: bool = False) -> None: ...

    def _increment_optimization(self, seat: str, key: str) -> None: ...

    def _expire_goad_designations(self, player: str, *, departed_turn: bool = False) -> None: ...

    def _clear_mana(self, *, reason: str, ending_combat: bool = False) -> None: ...

    def _finish_combat_phase(self) -> None: ...

    def _stabilize(self) -> bool: ...

    def _grant_priority(self, seat: str | None) -> None: ...

    def change_control(
        self,
        object_id: str,
        controller: str,
        *,
        reason: str,
    ) -> None: ...

    def _move_cards_simultaneously(
        self, changes: Sequence[tuple[str, str]], *, reason: str,
    ) -> Sequence[Any]: ...

    def move_card(
        self,
        object_id: str,
        destination: str,
        *,
        reason: str,
        log: bool = True,
        semantic_events: bool = True,
    ) -> Any: ...

    def _enter_step(
        self,
        *,
        held_triggers: Sequence[StackItem] = (),
        phase: str | None = None,
        step: str | None = None,
        active: str | None = None,
    ) -> None: ...

    def _begin_draw_sequence(
        self,
        seat: str,
        count: int,
        *,
        reason: str,
        continuation: Mapping[str, Any] | None = None,
    ) -> None: ...

    def _complete_draw_step_entry(self, active: str) -> None: ...

    def _log(
        self,
        actor: str | None,
        code: str,
        message: str,
        details: Mapping[str, Any] | None = None,
        *,
        importance: int = 1,
        changed_objects: Sequence[str] = (),
        changed_players: Sequence[str] = (),
    ) -> Any: ...


# Preserve existing serialized step keys. The two main phases share
# a step name, so use the phase itself for those anchors.
_INSERTION_ANCHORS = {
    step if step != "main" else phase: (phase, step)
    for phase, step in TURN_STEPS
    if phase == "beginning" or phase in MAIN_PHASES or step == "end_combat"
}


class TurnStepOwner:
    """Own deterministic turn and step state behind an engine facade."""

    def __init__(self, host: TurnStepHost):
        self._host = host

    @property
    def state(self) -> GameState:
        return self._host.state

    def start_game(self) -> None:
        from .opening_hand import begin_opening_hand_actions
        if begin_opening_hand_actions(self._host):
            return
        self.start_first_turn()

    def start_first_turn(self) -> None:
        if self.state.started:
            raise GameRuleError('The first turn has already begun')
        if self.state.config.format_name.strip().casefold() == "planechase":
            from .planar import PlanarSetup

            PlanarSetup.require_start(self.state)
        first = self.state.turn_order[0]
        participants = TeamCombat.turn_members(self.state, first)
        if first not in participants:
            raise GameRuleError("Invalid starting team")
        self.state.started = True
        entry = TurnEntry(
            turn_id=self._host._next_ref("N"),
            player=first,
            extra=False,
            created_sequence=self.state.turn_sequence,
        )
        self._host._log(
            None,
            "game.start",
            (f"The game began; {first} takes the first turn." if len(participants) == 1
             else f"The game began. {', '.join(participants)} take the first turn."),
            importance=3,
        )
        self.begin_turn(entry)

    def turn_anchor(self, seat: str) -> str:
        members = TeamCombat.turn_members(self.state, seat)
        if not members:
            raise GameRuleError("Expected a live turn participant")
        return members[0]

    def schedule_extra_turn(
        self,
        seat: str,
        *,
        source: str | None = None,
    ) -> TurnEntry:
        return self.schedule_extra_turns((seat,), source=source)[0]

    def schedule_extra_turns(
        self, seats: Sequence[str], *, source: str | None = None,
        after_turn_id: str | None = None,
    ) -> tuple[TurnEntry, ...]:
        """Grant after this turn or a named queued extra turn. Validate before allocating refs."""
        if isinstance(seats, str) or not seats:
            raise GameRuleError("Expected extra turn beneficiaries")
        position = 0
        if after_turn_id is not None:
            matches = [i for i, entry in enumerate(self.state.extra_turns)
                       if entry.turn_id == after_turn_id and entry.extra]
            if type(after_turn_id) is not str or not after_turn_id or len(matches) != 1:
                raise GameRuleError("Expected one queued extra turn anchor")
            self._validate_turn_entry(self.state.extra_turns[matches[0]])
            position = matches[0] + 1
        requested = tuple(seats)
        for player in requested:
            self._host._require_seat(player, in_game=True)
        order = self._host.apnap_order() if len(requested) > 1 else requested
        if len(set(order)) != len(order) or not set(requested).issubset(order):
            raise StateInvariantError("Invalid APNAP order for extra turns")
        # Group BEFORE filtering. A partner can sit after an opponent even
        # when that partner is the only beneficiary on the active team.
        awards = {}
        for player in order:
            anchor = self.turn_anchor(player)
            awards[anchor] = max(awards.get(anchor, 0), requested.count(player))
        return tuple(self._grant_extra_turn(anchor, source, position)
                     for anchor, count in awards.items() for _ in range(count))

    def _grant_extra_turn(self, seat: str, source: str | None, position: int) -> TurnEntry:
        entry = TurnEntry(
            turn_id=self._host._next_ref("X"),
            player=seat,
            extra=True,
            source=source,
            created_sequence=self.state.turn_sequence,
        )
        # Most recently created extra turn is taken first.
        self.state.extra_turns.insert(position, entry)
        self._host._log(
            seat,
            "turn.extra.scheduled",
            (f"{seat} received an extra turn after this one." if not position else
             f"{seat} received an extra turn after {self.state.extra_turns[position - 1].turn_id}."),
            {"turn": entry.turn_id, "source": source},
            importance=2,
            changed_players=[seat],
        )
        return entry

    def require_current_combat(self) -> None:
        if self.state.phase != "combat" or self.state.current_turn is None:
            raise GameRuleError("An extra combat requires a current combat phase")

    def in_current_own_combat(self, actor: str) -> bool:
        return (self.state.current_turn is not None and self.state.phase == "combat"
                and actor in TeamCombat.turn_members(self.state, self.state.active_player))

    def schedule_extra_combat(self, actor: str, *, source: str) -> None:
        self._host._require_seat(actor, in_game=True)
        self.require_current_combat()
        self.state.extra_combat_phases += 1
        self._host._log(
            actor,
            "combat.extra.scheduled",
            "An additional combat phase will follow this phase.",
            {"source": source, "active_player": self.state.active_player,
             "queued_phases": self.state.extra_combat_phases},
            importance=2,
        )

    def schedule_main_phase_combat(self, actor: str, *, source: str, grant: str, follow_with_main: bool = False) -> None:
        self._host._require_seat(actor, in_game=True)
        phase_owner = self.state.active_player if follow_with_main else actor
        if not own_main_phase_for_combat(self.state, phase_owner):
            raise GameRuleError("The granted combat must follow the resolving controller's main phase")
        staged = (MainPhaseInsertion("combat", grant),)
        if follow_with_main:
            staged += (MainPhaseInsertion("main"),)
        queue = self.state.main_phase_extra_combats
        if queue is None:
            beginning = self.state.additional_beginning_phases if self.state.phase == "postcombat_main" else None
            earlier = (MainPhaseInsertion("beginning"),) * beginning.pending if beginning is not None else ()
            self.state.main_phase_extra_combats = LegacyMainPhaseCombatSchedule(
                self.state.phase, self.state.turn_sequence, (*staged, *earlier),
            )
        else:
            self._require_current_main_insertion(queue)
            self.state.main_phase_extra_combats = replace(queue, pending=(*staged, *queue.pending))
        self._host._log(
            actor, "combat.extra.scheduled",
            ("An additional combat and main phase will follow this main phase." if follow_with_main
             else "An additional combat phase will follow this main phase."),
            {"source": source, "grant": grant, "after_phase": self.state.phase,
             **({"main_phase_count": 1} if follow_with_main else {})},
            importance=2,
        )

    def _require_current_main_insertion(self, queue: LegacyMainPhaseCombatSchedule) -> None:
        expected = "postcombat_main" if queue.engaged and queue.reached_added_main else queue.after_phase
        if (queue.turn_sequence != self.state.turn_sequence or self.state.phase != expected
                or queue.engaged and not queue.reached_added_main):
            raise StateInvariantError("The scheduled phases belong to a different main-phase boundary")

    def insert_second_main_combat(self, grant: str) -> None:
        """Insert the granted pair immediately after the second main, newest first."""
        if (self.state.phase, self.state.step) != (POSTCOMBAT_MAIN, "main"):
            raise StateInvariantError("A second-main combat must be anchored to its main phase")
        schedule = self.state.main_phase_combat_schedule
        if schedule is None and self.state.main_phase_extra_combats is not None:
            self.schedule_main_phase_combat(self.state.active_player, source=grant, grant=grant, follow_with_main=True)
            return
        phases = MainPhaseCombatInstruction.SECOND_MAIN_DELAYED_UNTAP.phases
        if schedule is None:
            beginning = self.state.additional_beginning_phases
            earlier = ("beginning",) * beginning.pending if beginning is not None else ()
            schedule = MainPhaseCombatSchedule(POSTCOMBAT_MAIN, (*phases, *earlier),
                                               pending_grants=(grant, None, *(None for _ in earlier)))
        else:
            schedule = schedule.prepend(*phases, grant=grant)
        self.state.main_phase_combat_schedule = schedule

    def schedule_fixed_combats_after_main(
        self, actor: str, *, source: str, instruction: MainPhaseCombatInstruction,
    ) -> bool:
        self._host._require_seat(actor, in_game=True)
        phase = self.state.phase
        if phase not in MAIN_PHASES or self.state.step != "main" or self.state.current_turn is None:
            return False
        current = self.state.main_phase_combat_schedule
        phases = instruction.phases
        if current is None:
            beginning = self.state.additional_beginning_phases
            existing = ("beginning",) * beginning.pending if beginning is not None else ()
            staged = MainPhaseCombatSchedule(phase, (*phases, *existing))
        else:
            if (current.active_phase or current.main_phase) != phase:
                raise StateInvariantError("Inserted phases lost their current main phase")
            staged = current.prepend(*phases)
        self.state.main_phase_combat_schedule = staged
        adds_main = "postcombat_main" in phases
        details = {"source": source, "active_player": self.state.active_player, "main_phase": phase, "count": phases.count("combat")}
        if adds_main:
            details["main_phase_count"] = 1
        if adds_main:
            message = "An additional combat and main phase will follow this main phase."
        elif details["count"] == 1:
            message = "An additional combat phase will follow this main phase."
        else:
            message = "Two additional combat phases will follow this main phase."
        self._host._log(actor, "combat.extra.after_main.scheduled", message, details, importance=2)
        return True

    def schedule_additional_beginning(self, player: str, *, source: str) -> None:
        if (
            player not in TeamCombat.turn_members(self.state, self.state.active_player)
            or (self.state.phase, self.state.step) != ("postcombat_main", "main")
            or type(source) is not str or not source
        ):
            raise GameRuleError("An additional beginning phase must follow the current postcombat main")
        queue = self.state.main_phase_extra_combats
        if queue is not None:
            self._require_current_main_insertion(queue)
            self.state.main_phase_extra_combats = replace(
                queue, pending=(MainPhaseInsertion("beginning"), *queue.pending),
            )
        if self.state.main_phase_combat_schedule is not None:
            self.state.main_phase_combat_schedule = self.state.main_phase_combat_schedule.prepend("beginning")
        self.state.additional_beginning_phases = (
            self.state.additional_beginning_phases.queue_one()
            if self.state.additional_beginning_phases is not None else AdditionalBeginningPhases(1)
        )
        self._host._log(
            player, "phase.additional_beginning",
            f"{player} will take an additional beginning phase.",
            {"source": source, "queued_phases": self.state.additional_beginning_phases.pending},
            importance=1,
        )

    def _advance_main_phase_combat_schedule(self, schedule: MainPhaseCombatSchedule) -> int:
        beginning = self.state.additional_beginning_phases
        if schedule.pending:
            advanced = schedule.begin_next()
            self.state.main_phase_combat_schedule = advanced
            if advanced.active_phase == "beginning":
                if beginning is None or not beginning.pending:
                    raise StateInvariantError("An inserted beginning phase lost its existing owner")
                self.state.additional_beginning_phases = beginning.begin_next()
                return TURN_STEPS.index(("beginning", "untap"))
            if advanced.active_phase == POSTCOMBAT_MAIN:
                return _COMBAT_END_INDEX
        else:
            self.state.main_phase_combat_schedule = None
        if beginning is not None and beginning.active:
            self.state.additional_beginning_phases = AdditionalBeginningPhases(beginning.pending) if beginning.pending else None
        if schedule.pending or schedule.main_phase == "precombat_main":
            return _COMBAT_START_INDEX
        return _END_STEP_INDEX

    def _qualified_step(self, actor: str, controller_only: bool) -> bool:
        if type(controller_only) is not bool:
            raise GameRuleError("Invalid step beneficiary")
        self._host._require_seat(actor, in_game=True)
        return not controller_only or actor in TeamCombat.turn_members(self.state, self.state.active_player)

    def schedule_additional_end_step(
        self, actor: str, *, source_ref: str, controller_only: bool = False,
    ) -> None:
        if not self._qualified_step(actor, controller_only):
            return
        current = current_end_step(self.state)
        if (current is None or type(self.state.phase_index) is not int
                or self.state.phase_index != _END_STEP_INDEX
                or type(source_ref) is not str or not source_ref):
            raise GameRuleError("An additional end step must follow the current actual end step")
        schedule = self.state.additional_end_steps or AdditionalEndSteps(self.state.turn_sequence)
        self.state.additional_end_steps = schedule.queue_one()
        self._host._log(
            actor,
            "step.additional_end",
            f"{actor} scheduled an additional end step.",
            {"source": source_ref, "after": current.to_dict(),
             "insertion_id": self.state.additional_end_steps.pending[0]},
            importance=1,
        )

    def _step_plan(self):
        plans = [m for m in self.state.annotations if m.get("kind") == "turn.insert_steps"]
        if not plans:
            return None
        plan = plans[0]
        if (len(plans) != 1 or type(plan.get("turn")) is not int
                or plan["turn"] != self.state.turn_sequence
                or set(plan) != {"kind", "turn", "anchor", "entered", "pending"}
                or type(plan.get("anchor")) is not str
                or plan["anchor"] not in _INSERTION_ANCHORS
                or type(plan.get("entered")) is not bool
                or type(plan.get("pending")) is not list
                or not (plan["entered"] or plan["pending"])
                or any(name not in ("upkeep", "draw") for name in plan["pending"])):
            raise StateInvariantError("Malformed step insertion")
        index = self.state.phase_index
        allowed = (("beginning", "upkeep"), ("beginning", "draw")) if plan["entered"] else (
            _INSERTION_ANCHORS[plan["anchor"]],
        )
        if type(index) is not int or not 0 <= index < len(TURN_STEPS) or TURN_STEPS[index] not in allowed:
            raise StateInvariantError("Stale step insertion")
        return plan

    def schedule_beginning_step(
        self, actor: str, step: str, *, controller_only: bool, before: str | None = None,
    ) -> None:
        """Insert after this step or immediately before its ordinary successor."""
        if not self._qualified_step(actor, controller_only):
            return
        state = self.state
        boundary = (state.phase, state.step)
        plan = self._step_plan()
        if (step not in ("draw", "upkeep")
                or boundary not in _INSERTION_ANCHORS.values()
                or TURN_STEPS.index(boundary) != state.phase_index):
            raise GameRuleError("Unsupported beginning step insertion")
        position = 0
        if before is not None:
            if type(before) is not str or before not in ("upkeep", "draw"):
                raise GameRuleError("Expected the next beginning step")
            # A nested insertion returns to the original anchor. Its next
            # step may itself be an insertion, even after a main phase.
            anchor = _INSERTION_ANCHORS[plan["anchor"]] if plan else boundary
            ordinary = TURN_STEPS[TURN_STEPS.index(anchor) + 1]
            pending = plan["pending"] if plan else []
            if before in pending:
                position = pending.index(before)
            elif ordinary == ("beginning", before):
                position = len(pending)
            else:
                raise GameRuleError("Expected the next beginning step")
        if plan is None:
            plan = {"kind": "turn.insert_steps", "turn": state.turn_sequence,
                    "anchor": state.phase if state.step == "main" else state.step, "entered": False, "pending": []}
            state.annotations.append(plan)
        plan["pending"].insert(position, step)

    def _advance_insertions(self, phase: str, step: str) -> int:
        plan = self._step_plan()
        if plan is not None:
            if plan["pending"]:
                plan["entered"] = True
                return TURN_STEPS.index(("beginning", plan["pending"].pop(0)))
            self.state.annotations.remove(plan)
            phase, step = _INSERTION_ANCHORS[plan["anchor"]]
            self.state.phase_index = TURN_STEPS.index((phase, step))
        if (phase, step) == ("combat", "end_combat"):
            return self._phase_index_after_combat()
        return self._next_start_or_end_index(phase, step)

    def _next_start_or_end_index(self, phase: str, step: str) -> int:
        end_steps = self.state.additional_end_steps
        if (phase, step) == END_STEP_BOUNDARY and end_steps is not None and end_steps.pending:
            self.state.additional_end_steps = end_steps.enter_next()
            return _END_STEP_INDEX
        queue = self.state.main_phase_extra_combats
        schedule = self.state.main_phase_combat_schedule
        if schedule is not None and (
            (phase, step, schedule.active_phase) == (schedule.main_phase, "main", None)
            or (phase, step, schedule.active_phase) == ("beginning", "draw", "beginning")
            or (phase, step, schedule.active_phase) == (POSTCOMBAT_MAIN, "main", POSTCOMBAT_MAIN)
        ):
            return self._advance_main_phase_combat_schedule(schedule)
        extra = self.state.additional_beginning_phases
        if queue is not None and (
            (phase, step) == (queue.after_phase, "main")
            or queue.engaged and queue.reached_added_main and (phase, step) == ("postcombat_main", "main")
            or queue.engaged and extra is not None and extra.active and (phase, step) == ("beginning", "draw")
        ):
            return self._next_main_phase_insertion()
        if extra is not None and (
            (phase, step) == ("postcombat_main", "main")
            or (extra.active and (phase, step) == ("beginning", "draw"))
        ):
            if extra.pending:
                self.state.additional_beginning_phases = extra.begin_next()
                return TURN_STEPS.index(("beginning", "untap"))
            self.state.additional_beginning_phases = None
            return TURN_STEPS.index(("ending", "end_step"))
        return self.state.phase_index + 1

    def _next_main_phase_insertion(self) -> int:
        queue = self.state.main_phase_extra_combats
        if queue is None or queue.turn_sequence != self.state.turn_sequence:
            raise StateInvariantError("The main-phase insertion lost its original turn")
        extra = self.state.additional_beginning_phases
        if extra is not None and extra.active:
            extra = AdditionalBeginningPhases(extra.pending) if extra.pending else None
            self.state.additional_beginning_phases = extra
        if not queue.pending:
            self.state.main_phase_extra_combats = None
            if queue.after_phase == "precombat_main":
                return _COMBAT_START_INDEX
            return TURN_STEPS.index(("ending", "end_step"))
        first, *remaining = queue.pending
        self.state.main_phase_extra_combats = replace(
            queue, pending=tuple(remaining), engaged=True, combat_grant=first.grant,
            reached_added_main=queue.reached_added_main or first.kind == "main",
        )
        if first.kind == "combat":
            return _COMBAT_START_INDEX
        if first.kind == "main":
            return _COMBAT_END_INDEX
        if extra is None or not extra.pending:
            raise StateInvariantError("The additional beginning phase lost its canonical queue")
        self.state.additional_beginning_phases = extra.begin_next()
        return TURN_STEPS.index(("beginning", "untap"))

    def _cancel_main_combat_delays(self, grants: set[str]) -> None:
        for trigger in self.state.delayed_triggers:
            if trigger.active and trigger.condition.get(MAIN_PHASE_COMBAT_GRANT_FIELD) in grants:
                trigger.active = False

    def _clear_main_phase_combats(self) -> None:
        queue = self.state.main_phase_extra_combats
        if queue is not None:
            grants = {entry.grant for entry in queue.pending if entry.grant is not None}
            if queue.combat_grant is not None:
                grants.add(queue.combat_grant)
            self._cancel_main_combat_delays(grants)
            self.state.main_phase_extra_combats = None

    def _phase_index_after_combat(self) -> int:
        queue = self.state.main_phase_extra_combats
        if queue is not None and queue.engaged and queue.combat_grant is not None:
            self._cancel_main_combat_delays({queue.combat_grant})
            self.state.main_phase_extra_combats = replace(queue, combat_grant=None)
        if self.state.extra_combat_phases:
            self.state.extra_combat_phases -= 1
            return _COMBAT_START_INDEX
        schedule = self.state.main_phase_combat_schedule
        if schedule is not None and schedule.active_phase == "combat":
            return self._advance_main_phase_combat_schedule(schedule)
        if queue is not None and queue.engaged:
            return self._next_main_phase_insertion()
        return _COMBAT_END_INDEX

    def schedule_skip(self, seat: str, spec: TurnSkipSpec) -> ScheduledTurnSkip | None:
        self._host._require_seat(seat, in_game=True)
        from .turn_skip_model import SkipThenLoseLifeSpec
        if isinstance(spec, SkipThenLoseLifeSpec):
            from .turn_skip_replacements import schedule_skip_then_lose_life
            return schedule_skip_then_lose_life(self._host, seat, spec.boundary, spec.amount)
        seat = self.turn_anchor(seat)
        if spec.scope.binds_current_turn and (
            self.state.active_player is None
            or seat not in TeamCombat.turn_members(self.state, self.state.active_player)
        ):
            return None
        previous = next((
            grant for grant in self.state.scheduled_turn_skips
            if grant.player == seat and grant.spec.boundary is TurnBoundary.TURN
        ), None) if spec.boundary is TurnBoundary.TURN else None
        if previous is None:
            grant = ScheduledTurnSkip(
                self._host._next_ref("TS"), seat, spec,
                self.state.turn_sequence if spec.scope.binds_current_turn else None,
            )
            self.state.scheduled_turn_skips.append(grant)
        else:
            grant = replace(previous, spec=replace(spec, count=previous.spec.count + spec.count))
            index = self.state.scheduled_turn_skips.index(previous)
            self.state.scheduled_turn_skips[index] = grant
        self._host._log(
            seat, "turn.skip.scheduled", f"{seat} will skip {spec.boundary.value}.",
            {"grant": grant.grant_id, **spec.to_dict()}, importance=2, changed_players=[seat],
        )
        return grant

    def consume_skip(self, grant: ScheduledTurnSkip) -> None:
        if grant.spec.scope.repeats:
            return
        index = self.state.scheduled_turn_skips.index(grant)
        if grant.spec.count == 1:
            self.state.scheduled_turn_skips.pop(index)
        else:
            self.state.scheduled_turn_skips[index] = replace(
                grant, spec=replace(grant.spec, count=grant.spec.count - 1)
            )

    def _departure_expiry_players(self) -> frozenset[str]:
        from .rules.extra_turn_player_protection import (
            PROTECTION_FROM_PLAYERS_UNTIL_NEXT_TURN_KEY,
        )

        players = set(next_turn_expiry_players(self.state))
        players.update(
            seat
            for seat, record in self.state.players.items()
            if PROTECTION_FROM_PLAYERS_UNTIL_NEXT_TURN_KEY in (getattr(record, "stats", None) or ())
        )
        if self.state.departed_turn_boundary_version == 1:
            from .turn_history import departed_last_turn_players
            players.update(departed_last_turn_players(self.state))
            players.update(
                designation.player for card in self.state.cards.values() for designation in card.goaded_by
            )
        return frozenset(players)

    def retire_departed_turns(self, seat: str) -> None:
        retain_boundary = seat in self._departure_expiry_players()
        if not retain_boundary:
            self.state.extra_turns = [entry for entry in self.state.extra_turns if entry.player != seat]
        if self.state.scheduled_turn_skips:
            self.state.scheduled_turn_skips = [
                grant for grant in self.state.scheduled_turn_skips
                if grant.player != seat or retain_boundary and grant.spec.boundary is TurnBoundary.TURN
            ]

    def _whole_turn_skip(self, seat: str) -> ScheduledTurnSkip | None:
        return next((grant for grant in self.state.scheduled_turn_skips
                     if grant.applies(seat, TurnBoundary.TURN, self.state.turn_sequence)), None)

    def _visit_departed_turn_boundary(self, seat: str) -> None:
        """CR 800.4k/m preserves the duration boundary of an eligible absent turn."""
        skip = self._whole_turn_skip(seat)
        if skip is not None:
            self.consume_skip(skip)
        else:
            from .rules.extra_turn_player_protection import (
                expire_player_protection_from_players,
            )

            expire_next_turn_continuous_effects(self.state, seat, departed_turn=True)
            expire_player_protection_from_players(self.state, seat)
            expire_next_turn_damage_modifiers(self.state, seat)
            if self.state.departed_turn_boundary_version == 1:
                from .turn_history import expire_last_turn
                self._host._expire_goad_designations(seat, departed_turn=True)
                expire_last_turn(self.state, seat)
            self.retire_departed_turns(seat)

    def _bind_turn_skips(self, seat: str) -> None:
        if not self.state.scheduled_turn_skips:
            return
        self.state.scheduled_turn_skips = [
            replace(grant, turn_sequence=self.state.turn_sequence)
            if grant.player == seat and grant.spec.scope is TurnSkipScope.ALL_OF_NEXT_TURN else grant
            for grant in self.state.scheduled_turn_skips
            if grant.turn_sequence is None
        ]

    def _advance_normal_rotation(self, entry: TurnEntry) -> None:
        if entry.extra:
            return
        from .phasing import mark_departed_phasing_returns

        previous = self.state.last_normal_turn_player
        expiry_players = self._departure_expiry_players() if self.state.eliminated_players else frozenset()
        if previous is not None and expiry_players.intersection(self.state.eliminated_players):
            from .turn_direction import directed_roster

            seats = directed_roster(self.state)
            for seat in apnap_participants(seats, seats, previous)[1:]:
                if seat == entry.player or self.state.players[seat].in_game:
                    break
                if seat in expiry_players:
                    self._visit_departed_turn_boundary(seat)
        mark_departed_phasing_returns(self.state, previous, entry.player)
        self.state.last_normal_turn_player = entry.player

    def _first_unskipped_turn(self, entry: TurnEntry, *, boundary_replacement=None) -> TurnEntry | None:
        from .turn_skip_replacements import apply_turn_start_skip_replacement

        while True:
            self._validate_turn_entry(entry)
            player = self.state.players.get(entry.player)
            if player is None:
                raise StateInvariantError(f"Turn entry names unknown player {entry.player!r}")
            if player.in_game:
                skipped = apply_turn_start_skip_replacement(
                    self._host, entry, selection=boundary_replacement,
                )
                if skipped is None:
                    return None
                if not skipped:
                    return entry
                boundary_replacement = None
            elif entry.player in self._departure_expiry_players():
                self._visit_departed_turn_boundary(entry.player)
            entry = self.select_next_turn()

    def next_normal_player(self) -> str:
        anchor = (
            self.state.last_normal_turn_player
            or self.state.turn_order[0]
        )
        current = TeamCombat.turn_members(self.state, anchor)
        candidate = self._host._next_active_after(anchor)
        for _ in self.state.turn_order:
            if candidate not in current or candidate == anchor:
                return self.turn_anchor(candidate)
            candidate = self._host._next_active_after(candidate)
        raise StateInvariantError("No next turn participant")

    @staticmethod
    def _validate_turn_entry(entry: TurnEntry) -> None:
        if type(entry.skip_steps) is not list or entry.skip_steps:
            raise GameRuleError(
                "Skipped-step turn entries are not implemented; the turn cannot begin"
            )

    def select_next_turn(self) -> TurnEntry:
        while self.state.extra_turns:
            entry = self.state.extra_turns[0]
            self._validate_turn_entry(entry)
            if entry.player not in self.state.players:
                raise StateInvariantError(f"Turn entry names unknown player {entry.player!r}")
            self.state.extra_turns.pop(0)
            if self.state.players[entry.player].in_game:
                return entry
            if entry.player in self._departure_expiry_players():
                self._visit_departed_turn_boundary(entry.player)
        seat = self.next_normal_player()
        return TurnEntry(
            turn_id=self._host._next_ref("N"),
            player=seat,
            extra=False,
            created_sequence=self.state.turn_sequence,
        )

    def begin_turn(self, entry: TurnEntry, *, boundary_replacement=None) -> None:
        entry = self._first_unskipped_turn(entry, boundary_replacement=boundary_replacement)
        if entry is None:
            return

        from .compensated_turn_control import ACTIVE_GRANTS, PENDING_GRANTS, read_turn_control_grants

        spec = getattr(self.state.config, "multiplayer", None)
        if spec is not None:
            from .rules.influence_snapshot import begin_range
            self.state.influence_snapshot = begin_range(self.state, entry)
        elif getattr(self.state, "influence_snapshot", None) is not None:
            self.state.influence_snapshot = None

        previous_active_player = (
            self.state.current_turn.player
            if self.state.current_turn is not None
            else None
        )
        if previous_active_player in self.state.players:
            previous_stats = self.state.players[previous_active_player].stats
            previous_stats.pop(ACTIVE_GRANTS, None)
            if read_turn_control_lifetime_version(previous_stats) is not None:
                previous_stats.pop(TURN_CONTROL_LIFETIME_VERSION_FIELD)
                previous_stats.pop("turn_controlled_by", None)
        self._advance_normal_rotation(entry)
        self.state.current_turn = entry
        self.state.active_player = entry.player
        self.state.reset_upkeep_completion()
        from .rules.extra_turn_player_protection import (
            expire_player_protection_from_players,
        )

        expire_next_turn_continuous_effects(self.state, entry.player)
        for member in TeamCombat.turn_members(self.state, entry.player):
            expire_player_protection_from_players(self.state, member)
        self.state.turn_sequence += 1
        if getattr(self.state, "planar_table", None) is not None and self.state.started:
            self.state.planar_table = self.state.planar_table.begin_turn(self.state)
        expire_controlled_combat_token_triggers(self._host)
        expire_same_turn_spell_cast_triggers(self._host)
        expire_target_death_return_triggers(self._host)
        expire_watched_combat_draw_triggers(self._host)
        self._bind_turn_skips(entry.player)
        if self.state.turn_history is not None:
            from .turn_history import remember_active_actions
            remember_active_actions(self.state, previous_active_player)
            self.state.turn_history = roll_turn_history(
                self.state.turn_history,
                next_turn_sequence=self.state.turn_sequence,
                previous_active_player=previous_active_player,
            )

        from .semantic_runtime.player_target_protection import (
            PROTECTION_FROM_EVERYTHING_UNTIL_NEXT_TURN_KEY,
            PROTECTION_FROM_EVERYTHING_UNTIL_NEXT_TURN_TIMESTAMP,
        )

        player = self.state.players[entry.player]
        player.stats.pop(
            PROTECTION_FROM_EVERYTHING_UNTIL_NEXT_TURN_KEY,
            None,
        )
        player.stats.pop(
            PROTECTION_FROM_EVERYTHING_UNTIL_NEXT_TURN_TIMESTAMP,
            None,
        )
        lifetime = read_turn_control_lifetime_version(player.stats, NEXT_TURN_CONTROL_LIFETIME_VERSION_FIELD)
        player.stats.pop(NEXT_TURN_CONTROL_LIFETIME_VERSION_FIELD, None)
        player.stats.pop(TURN_CONTROL_LIFETIME_VERSION_FIELD, None)
        next_turn_controller = player.stats.pop(
            "next_turn_controlled_by",
            None,
        )
        if (
            next_turn_controller in self._host.active_seats
            and (next_turn_controller != entry.player
                 or len(TeamCombat.turn_members(self.state, entry.player)) > 1)
        ):
            player.stats["turn_controlled_by"] = next_turn_controller
            if lifetime is not None:
                player.stats[TURN_CONTROL_LIFETIME_VERSION_FIELD] = lifetime
        else:
            player.stats.pop("turn_controlled_by", None)
        pending_grants = read_turn_control_grants(player.stats, PENDING_GRANTS)
        if pending_grants:
            player.stats.pop(PENDING_GRANTS)
            player.stats[ACTIVE_GRANTS] = [grant.to_dict() for grant in pending_grants]
            for grant in pending_grants:
                if grant.compensation_source is not None:
                    self.schedule_extra_turn(entry.player, source=grant.compensation_source)
        for member in TeamCombat.turn_members(self.state, entry.player):
            player = self.state.players[member]
            player.turns_begun += 1
            expire_next_turn_damage_modifiers(self.state, member)
            self._host._expire_goad_designations(member)
            player.land_plays_remaining = 1
            reset_additional_land_play_permissions(self._host, player.seat)
            if player.yield_policy.mode != "none":
                self._host._increment_optimization(
                    member,
                    "yields_invalidated_by_phase",
                )
            player.yield_policy = YieldPolicy()
        self.state.combat = self.state.combat.fresh()
        self.state.additional_end_steps = None
        self.state.extra_combat_phases = 0
        self._clear_main_phase_combats()
        self.state.inserted_main_phase_count = 0
        self.state.additional_beginning_phases = None
        self.state.main_phase_combat_schedule = None
        self.state.phase_index = 0
        self.state.priority_player = None
        self.state.priority_passes = []
        self._host._log(
            entry.player,
            "turn.begin",
            (
                f"Turn {self.state.turn_sequence} began for "
                f"{entry.player}{' (extra)' if entry.extra else ''}."
            ),
            {
                "turn_id": entry.turn_id,
                "extra": entry.extra,
                "source": entry.source,
            },
            importance=2,
            changed_players=[entry.player],
        )
        self.enter_step()

    def _enter_scheduled_main(self, phase: str, step: str) -> None:
        schedule = self.state.main_phase_combat_schedule
        queue = self.state.main_phase_extra_combats
        if (phase, step) == (POSTCOMBAT_MAIN, "main") and (
            schedule is not None and schedule.active_phase == POSTCOMBAT_MAIN
            or queue is not None and queue.engaged and queue.reached_added_main
        ):
            # Count only real entries. A proposed inserted main can itself be skipped.
            self.state.inserted_main_phase_count += 1
        if (phase, step) == (POSTCOMBAT_MAIN, "main") and self.state.delayed_triggers:
            from .rules.main_phase_combat_runtime import pending_second_main_grants

            for grant in pending_second_main_grants(self.state):
                self.insert_second_main_combat(grant)

    def enter_step(
        self,
        *,
        held_triggers: Sequence[StackItem] = (),
        boundary_replacement: str | None = None,
    ) -> None:
        pending_end = self.pending_ending()
        if pending_end is not None and not self._finish_pending_turn_end(pending_end):
            return
        if any(not isinstance(item, StackItem) for item in held_triggers):
            raise StateInvariantError("A step can only hold typed trigger occurrences")
        active = self.state.active_player
        if active is None:
            raise StateInvariantError("A turn has no active player")
        if active not in self.state.players:
            raise StateInvariantError(
                f"A turn names unknown active player {active!r}"
            )
        from .turn_skip_replacements import apply_step_skip_replacement

        # The index names the proposed step. Keep phase/step and completion
        # history at the last real entry until every skip choice has resumed.
        while True:
            index = self.state.phase_index
            if type(index) is not int or not 0 <= index < len(TURN_STEPS):
                raise StateInvariantError(f"Invalid turn-step index {index}")
            phase, step = TURN_STEPS[index]
            plan = self._step_plan() if phase == "beginning" else None
            skipped = apply_step_skip_replacement(
                self._host, active, step, held_triggers, selection=boundary_replacement,
                inserted=bool(plan and plan["entered"]),
            )
            if skipped is None:
                return
            if not skipped:
                break
            boundary_replacement = None
            if step == "beginning_combat":
                from .rules.combat_window import record_first_combat_step
                record_first_combat_step(self.state, "skipped")
                self.state.phase_index = self._phase_index_after_combat()
            else:
                self.state.phase_index = self._advance_insertions(phase, step)

        # CR 800.4j leaves the current turn in progress when its active player
        # leaves a multiplayer game.  The turn therefore retains that physical
        # player's identity through later step boundaries; priority ownership
        # independently advances to a remaining player.

        self.state.phase = phase
        self.state.step = step
        if step == "cleanup":
            self.state.annotations[:] = [m for m in self.state.annotations if m.get("kind") != "turn.insert_steps"]
            self.state.additional_end_steps = None
        self._enter_scheduled_main(phase, step)
        if step == "upkeep":
            self._expire_boundary(ContinuousEffectDuration.UNTIL_NEXT_UPKEEP)
        if step == "untap":
            expire_recipient_controller_untap_effects(self.state, active)
        elif step == "end_step":
            expire_next_end_step_play_permissions(self.state, active_player=active)
        from .forecast import synchronize_forecast_reveals
        synchronize_forecast_reveals(self._host)
        self.state.priority_player = None
        self.state.priority_passes = []
        end_steps = self.state.additional_end_steps
        details = ({END_STEP_INSTANCE_FIELD: end_steps.current.to_dict()}
                   if step == "end_step" and end_steps is not None else None)
        if plan and plan["entered"] and _INSERTION_ANCHORS[plan["anchor"]][0] != "beginning":
            # CR 500.10. Allocate only on actual entry, after skip replacement.
            details = {"inserted_beginning": self._host._next_ref("P"),
                       "after": plan["anchor"]}
        self._host._log(
            None,
            "step.begin",
            f"{self.state.turn_sequence}:{phase}/{step}.",
            details,
            importance=0,
        )
        from .turn_skip_replacements import drain_skip_followups
        drain_skip_followups(self._host)
        if step == "beginning_combat":
            from .turn_history import record_begun_combat_phase

            record_begun_combat_phase(self.state)
            # CR 802.2 uses attack-multiple-players in the supported profile.
            # Unsupported CR 507.1 variants fail during game setup.
            self.state.combat = self.state.combat.fresh(
                damage_sequence_id=self._host._next_ref("CD"),
                defending_players=(
                    list((TeamCombat.read(self._host, opening=True)
                          if getattr(self.state.config, "multiplayer", None) is not None
                          else self._host._combat_sides()).defending)
                    if active in self._host.active_seats
                    else [s for s in self._host.active_seats
                          if s not in TeamCombat.turn_members(self.state, active)]
                ),
            )
        if phase == "combat":
            from .rules.combat_window import record_first_combat_step
            record_first_combat_step(self.state, step)
        from .rad_counters import collect_rad_trigger

        radiation = tuple(
            trigger
            for member in TeamCombat.turn_members(self.state, active)
            for trigger in collect_rad_trigger(self._host, member, phase, step)
        ) if (phase, step) == ("precombat_main", "main") else ()
        self._host._enter_step(
            held_triggers=(*held_triggers, *radiation),
            phase=phase,
            step=step,
            active=active,
        )

    def complete_team_draw_order(self, decision) -> None:
        if (
            type(decision.continuation) is dict
            and decision.continuation.get("kind") == "draw_batch_team_order"
        ):
            from .drawing.coordinator import complete_team_draw_batch_order

            complete_team_draw_batch_order(self._host, decision)
            return
        state = self.state
        if (state.game_over or state.step != "draw" or decision.role != "pilot"
                or not state.config.auto_draw or decision.kind != "draw.team_order"):
            raise GameRuleError("Stale team draw")
        self.enter_draw_step(state.active_player, resume=decision)

    def _choose_draw_order(self, draws, resume):
        """Take one order per team, with no draw or replacement until all reply."""
        from .rules.team_combat import TeamCombat
        from .turn_counter_coordination import MainActionPlan, _turn_action_frame

        seats = tuple(dict.fromkeys(draw.player for draw in draws))
        groups = {}
        for seat in seats:
            team = TeamCombat.turn_members(self.state, seat)
            groups.setdefault(team, [p for p in seats if p in team])
        frame = _turn_action_frame(self._host)
        frame["teams"] = [list(team) for team in groups]
        frame["draws"] = [draw.to_dict() for draw in draws]
        previous = [] if resume is None else resume.continuation.get("orders")
        if type(previous) is not list:
            raise GameRuleError("Invalid prior draw orders")
        orders = []
        result = []
        for team, group in groups.items():
            if len(group) == 1:
                result.extend(group)
                continue
            actor = team[0]
            if len(orders) < len(previous):
                order = previous[len(orders)]
            elif resume is not None:
                if (resume.actors != [actor] or set(resume.responses) != {actor}
                        or not MainActionPlan._same_cursor(resume.continuation, dict(frame, orders=orders))):
                    raise GameRuleError("Team draw window changed")
                answer = resume.responses[actor]
                if type(answer) is not dict or answer.get("action") != "order":
                    raise GameRuleError("Expected team draw order")
                order = answer.get("order")
                resume = None
            else:
                self._host.permissions.issue(
                    kind="draw.team_order", role="pilot", actors=[actor], allowed_actions=["order"],
                    payload_by_actor={actor: {"players": group}},
                    continuation=dict(frame, orders=orders),
                )
                return None
            if (type(order) is not list or any(type(p) is not str for p in order)
                    or sorted(order) != sorted(group)):
                raise GameRuleError("Order each drawing teammate once")
            orders.append(list(order))
            result.extend(order)
        if resume is not None:
            raise GameRuleError("No outstanding draw order")
        return tuple(result)

    def enter_draw_step(self, active: str, *, draw_order: tuple[str, ...] | None = None, resume=None) -> None:
        """Perform CR 504's turn-based draws before the ordinary priority boundary."""
        from .drawing import DrawError, DrawResume, QueuedDraw, begin_draw_batch
        from .semantic_runtime.command_step_emblems import command_draw_step_participants

        active_in_game = active in self._host.active_seats
        if not active_in_game:
            self._host._log(
                active,
                "draw.skip",
                f"{active} left the game and did not take the turn-based draw.",
                {"reason": "active_player_left_game"},
                importance=0,
            )
        from .turn_skip_replacements import omit_opening_draw
        plan = self._step_plan()
        should_draw = not omit_opening_draw(self.state, inserted=bool(plan and plan["entered"]))
        if resume is not None and not should_draw:
            raise GameRuleError("Draw step is skipped")
        if self.state.config.auto_draw and should_draw:
            extra_draws = command_draw_step_participants(self._host, active)
            drawers = tuple(s for s in TeamCombat.turn_members(self.state, active)
                            if s in self._host.active_seats)
            if resume is not None or draw_order is not None or extra_draws or drawers != ((active,) if active_in_game else ()):
                active_draw = tuple(QueuedDraw(s, 1, "turn-based draw") for s in drawers)
                from .drawing.coordinator import order_turn_draws
                draws = order_turn_draws(self._host, (*active_draw, *extra_draws), draw_order)
                if (draw_order is None and getattr(self.state, "step", None) == "draw"
                        and (resume is not None or len(draws) > 1)):
                    order = self._choose_draw_order(draws, resume)
                    if order is None:
                        return
                    draws = order_turn_draws(self._host, draws, order)
                try:
                    begin_draw_batch(
                        self._host, draws,
                        continuation=DrawResume(kind="turn_draw", seat=active).to_dict(),
                    )
                except DrawError as exc:
                    raise GameRuleError(str(exc)) from exc
                return
            if active_in_game:
                self._host._begin_draw_sequence(
                    active,
                    1,
                    reason="turn-based draw",
                    continuation={"kind": "turn_draw", "seat": active},
                )
                return
        if active_in_game and not should_draw:
            self._host._log(
                active,
                "draw.skip",
                f"{active} skipped the first-turn draw.",
                importance=0,
            )
        self._host._complete_draw_step_entry(active)

    def _expire_boundary(self, duration: ContinuousEffectDuration) -> None:
        if duration is ContinuousEffectDuration.UNTIL_END_OF_COMBAT and self.state.delayed_triggers:
            from .rules.delayed_counter_shapes import WATCH_FIELD, expire_combat_counters

            if any(WATCH_FIELD in row.condition for row in self.state.delayed_triggers):
                expire_combat_counters(self._host)
        from .continuous_effect_state import consume_continuous_effects

        expired = [
            effect for effect in self.state.continuous_effects or ()
            if getattr(effect, "duration", None) is duration
        ]
        if not expired:
            return
        control_expired = any(getattr(effect, "layer", None) is Layer.CONTROL for effect in expired)
        consume_continuous_effects(self.state, [effect.effect_id for effect in expired])
        if control_expired:
            synchronize_control_effects(self._host, reason="temporary control effect ended")

    def _end_step(self, *, ending_combat: bool) -> None:
        # CR 500.5 and 511.2. Mana retention observes the expired effects.
        if ending_combat:
            self._expire_boundary(ContinuousEffectDuration.UNTIL_END_OF_COMBAT)
        if ending_combat and self.state.step != "end_combat":
            self._host._clear_mana(reason="step or phase ended", ending_combat=True)
        else:
            self._host._clear_mana(reason="step or phase ended")
        if ending_combat:
            self._host._finish_combat_phase()

    def advance_step(
        self,
        *,
        held_triggers: Sequence[StackItem] = (),
    ) -> None:
        ending_combat = (self.state.phase, self.state.step) == ("combat", "end_combat")
        self._step_plan()  # Reject stale replay data before expiring effects or mana.
        self._end_step(ending_combat=ending_combat)
        if (self.state.phase, self.state.step) == ("beginning", "upkeep"):
            self.state.complete_upkeep()
        if (
            (self.state.phase, self.state.step)
            == ("combat", "declare_attackers")
            and not (
                self.state.combat.had_attacking_creature
                or self.state.combat.attackers
            )
        ):
            self.state.phase_index = TURN_STEPS.index(
                ("combat", "end_combat")
            )
            self.enter_step(held_triggers=held_triggers)
            return
        if (
            (self.state.phase, self.state.step)
            == ("combat", "combat_damage")
            and self.state.combat.first_strike_step
            and self.state.combat.damage_step_index == 0
        ):
            self.state.combat.damage_step_index = 1
            self.enter_step(held_triggers=held_triggers)
            return
        self.state.phase_index = self._advance_insertions(self.state.phase, self.state.step)
        if self.state.phase_index >= len(TURN_STEPS):
            if (self.state.phase, self.state.step) == (
                "ending",
                "cleanup",
            ):
                self.state.phase_index = TURN_STEPS.index(
                    ("ending", "cleanup")
                )
                self.enter_step()
                return
            self.finish_cleanup()
            return
        self.enter_step(held_triggers=held_triggers)

    def active_cleanup_frame(self) -> dict[str, Any] | None:
        return next(
            (
                annotation
                for annotation in reversed(self.state.annotations)
                if annotation.get("kind") == "cleanup_exception_frame"
                and annotation.get("active", False)
            ),
            None,
        )

    def remove_cleanup_frames(self) -> None:
        self.state.annotations = [
            annotation
            for annotation in self.state.annotations
            if annotation.get("kind") != "cleanup_exception_frame"
        ]

    def finish_cleanup(self) -> None:
        active = self.state.active_player
        active_stats = self.state.players[active].stats if active in self.state.players else None
        lifetime = read_turn_control_lifetime_version(active_stats) if active_stats is not None else None
        in_cleanup_step = (self.state.phase, self.state.step) == (
            "ending",
            "cleanup",
        )
        self.remove_cleanup_frames()
        cleanup_iteration = 1 + sum(
            event.code == "turn.cleanup"
            and event.turn_sequence == self.state.turn_sequence
            for event in self.state.events
        )
        cleanup_delayed = (
            matching_delayed_triggers(
                self._host,
                "step.begin",
                {
                    "phase": "ending",
                    "step": "cleanup",
                    "player": active,
                },
            )
            if in_cleanup_step
            else []
        )
        frame = {
            "kind": "cleanup_exception_frame",
            "active": True,
            "turn_sequence": self.state.turn_sequence,
            "active_player": active,
            "iteration": cleanup_iteration,
            "delayed_trigger_ids": [
                trigger.trigger_id for trigger in cleanup_delayed
            ],
            "delayed_triggers_queued": False,
            "priority_granted": False,
            "exception_reasons": [],
        }
        if in_cleanup_step:
            self.state.annotations.append(frame)
        expire_temporary_play_permissions(
            self.state,
            active_player=active,
        )
        from .delayed_triggers import expire_same_turn_entry_draws
        from .semantic_runtime.turn_graveyard_loss import expire_turn_opponent_graveyard_losses
        from .semantic_runtime.graveyard_adventure import expire_graveyard_adventure_permissions
        from .semantic_runtime.tokens_counters_09_runtime import expire_nuka_nuke_rad_triggers

        expire_same_turn_entry_draws(self.state)
        expire_turn_opponent_graveyard_losses(self.state)
        expire_graveyard_adventure_permissions(self.state, active_player=active)
        expire_nuka_nuke_rad_triggers(self._host, active_player=active)
        expire_controlled_combat_token_triggers(self._host, include_current_turn=True)
        expire_same_turn_spell_cast_triggers(self._host, include_current_turn=True)
        expire_target_death_return_triggers(self._host, include_current_turn=True)
        expire_watched_combat_draw_triggers(self._host, include_current_turn=True)
        expire_turn_attacker_untap_triggers(self._host)
        expire_opponent_library_exile_play_permissions(self.state, active_player=active)
        self._expire_card_cleanup_state()
        from .qualified_hexproof import TURN_PLAYER_COLOR_HEXPROOF
        from .mana_provenance import RETAIN_RED_MANA_UNTIL_CLEANUP
        from .semantic_runtime.player_target_protection import TURN_PLAYER_COLOR_HEXPROOF_TIMESTAMPS

        for player in self.state.players.values():
            expire_temporary_cast_ability_grants(player.stats)
            player.stats.pop(TURN_PLAYER_COLOR_HEXPROOF, None)
            player.stats.pop(TURN_PLAYER_COLOR_HEXPROOF_TIMESTAMPS, None)
            player.stats.pop(RETAIN_RED_MANA_UNTIL_CLEANUP, None)
            player.stats.pop("next_spell_uncounterable", None)
            player.stats.pop(
                "spells_cant_be_countered_until_end",
                None,
            )
            player.stats.pop("hexproof_from_colors_until_end", None)
        expire_end_of_turn_damage_modifiers(self.state)
        expire_end_of_turn_continuous_effects(self.state)
        synchronize_control_effects(self._host, reason="temporary control effect ended")
        self._host._clear_mana(reason="cleanup")
        self._host._log(
            active,
            "turn.cleanup",
            f"{active} completed cleanup.",
            importance=0,
        )
        if active_stats is not None and (lifetime is None or self.state.game_over):
            active_stats.pop("turn_controlled_by", None)
            active_stats.pop(TURN_CONTROL_LIFETIME_VERSION_FIELD, None)
        if self.state.game_over:
            self.remove_cleanup_frames()
            return
        if in_cleanup_step:
            event_count = len(self.state.events)
            waiting = self._host._stabilize()
            stabilization_events = self.state.events[event_count:]
            reasons: list[str] = []
            if cleanup_delayed:
                reasons.append("cleanup_trigger")
            if waiting:
                reasons.append("state_or_trigger_choice")
            if any(
                event.code.startswith("state.")
                or event.code == "player.eliminated"
                for event in stabilization_events
            ):
                reasons.append("state_based_action")
            if (
                self.state.stack
                or self.state.pending_trigger_batches
                or any(
                    event.code == "stack.trigger"
                    for event in stabilization_events
                )
            ):
                reasons.append("trigger_waiting")
            frame["exception_reasons"] = unique_preserving_order(reasons)
            if reasons:
                self._host._log(
                    active,
                    "cleanup.priority_required",
                    (
                        "Cleanup created a state action or waiting "
                        "trigger; the active player receives priority."
                    ),
                    {
                        "iteration": cleanup_iteration,
                        "reasons": frame["exception_reasons"],
                    },
                    importance=2,
                    changed_players=[active] if active else [],
                )
                if waiting:
                    return
                self._host._grant_priority(active)
                return
            self.remove_cleanup_frames()
        self.begin_turn(self.select_next_turn())

    def _expire_card_cleanup_state(self) -> None:
        from .damage_results import reset_damage_marks
        from .entry_results import expire_copy_scope
        from .replacement.face_status_copy import CopyExpiry

        for card in self.state.cards.values():
            reset_damage_marks(card)
            card.regeneration_shields = 0
            card.temporary_keywords.clear()
            card.attacking = None
            card.blocking = None
            until_end = dict(
                card.annotations.get("until_end_of_turn") or {}
            )
            expire_copy_scope(card, CopyExpiry.END_OF_TURN)
            previous_controller = until_end.get("control_previous")
            if (
                previous_controller in self.state.players
                and card.zone == "battlefield"
                and card.controller != previous_controller
            ):
                self._host.change_control(
                    card.object_id,
                    str(previous_controller),
                    reason="temporary control effect ended",
                )
            card.annotations.pop("until_end_of_turn", None)
    def pending_ending(self) -> dict[str, Any] | None:
        return pending_ending_for(self.state)

    def ending_choice_open(self, pending: dict[str, Any] | None) -> bool:
        # CR 725. Fresh occurrences must wait for the current SBA choice or
        # the destination cleanup discard, even on reentrant stabilization.
        decision = self.state.pending_decision
        return decision is not None and (
            pending is not None or decision.kind == "cleanup.discard"
        )

    def validate_pending_ending(self, pending: dict[str, Any]) -> bool:
        combat_only = pending.get("combat_step") is not None
        expected = {"kind": _END_TURN_CLEANUP_PENDING, "schema_version": 1,
                    "turn_sequence": self.state.turn_sequence}
        if combat_only:
            if self.state.phase != "combat" or ("combat", self.state.step) not in TURN_STEPS:
                raise StateInvariantError("Combat ending outside combat")
            expected["combat_step"] = self.state.step
        if (pending != expected
                or type(pending["schema_version"]) is not int or type(pending["turn_sequence"]) is not int
                or self.state.stack or self.state.priority_player is not None
                or self.state.priority_passes):
            raise StateInvariantError("The pending turn ending no longer matches the current turn")
        return combat_only

    def _finish_pending_turn_end(self, pending: dict[str, Any]) -> bool:
        """Complete CR 725 before the destination step can offer priority."""
        combat_only = self.validate_pending_ending(pending)
        if self._host._stabilize() and not self.state.game_over:
            return False
        self.state.annotations.remove(pending)
        if self.state.game_over:
            return False
        self._end_step(ending_combat=self.state.phase == "combat")
        if combat_only:
            self.state.phase_index = self._phase_index_after_combat()
            return True
        self.state.extra_combat_phases = 0
        self._clear_main_phase_combats()
        self.state.additional_beginning_phases = None
        self.state.main_phase_combat_schedule = None
        self.state.phase_index = TURN_STEPS.index(("ending", "cleanup"))
        return True

    def end_turn_now(self, *, actor: str, reason: str, check_state_actions: bool = True) -> None:
        self._end_now(actor, reason, combat_only=False, check_state_actions=check_state_actions)

    def end_combat_now(self, *, actor: str, reason: str) -> None:
        if self.state.phase == "combat" and not self.state.game_over:
            self._end_now(actor, reason, combat_only=True, check_state_actions=True)

    def _end_now(self, actor: str, reason: str, *, combat_only: bool, check_state_actions: bool) -> None:
        if self.pending_ending() is not None:
            raise StateInvariantError("An ending is already in progress")
        stack = tuple(self.state.stack)
        exiled_cards = [
            item.card_object_id for item in stack
            if item.card_object_id and (card := self.state.cards.get(item.card_object_id)) is not None
            and card.zone == "stack"
        ]
        if check_state_actions:
            if len(set(exiled_cards)) != len(exiled_cards):
                raise StateInvariantError("Duplicate physical card in ending stack")
            from .combat_entry_activations import cleanup_ninjutsu_reveal
            from .effect_runtime.hand_inspection import cleanup_stack_cost_hand_reveals
            from .spell_resolution_names import finish_spell_resolution_names

            clear_pending_trigger_batches(self._host)
            self._host._move_cards_simultaneously([(object_id, "exile") for object_id in exiled_cards], reason=reason)
            for item in stack:
                cleanup_ninjutsu_reveal(self._host, item)
                cleanup_stack_cost_hand_reveals(self._host, item)
                finish_spell_resolution_names(self._host, item)
            self.remove_cleanup_frames()
        else:
            for object_id in exiled_cards:
                self._host.move_card(object_id, "exile", reason=reason, log=False, semantic_events=False)
        removed_stack = [item.ref for item in self.state.stack]
        self.state.stack.clear()
        if not combat_only:
            self.state.additional_end_steps = None
        if not check_state_actions:
            clear_pending_trigger_batches(self._host)
        self._host.permissions.invalidate_current()
        self.state.priority_player = None
        self.state.priority_passes = []
        if not check_state_actions:
            if self.state.phase == "combat":
                self._expire_boundary(ContinuousEffectDuration.UNTIL_END_OF_COMBAT)
            self.state.combat = self.state.combat.fresh()
            self.state.extra_combat_phases = 0
            self._clear_main_phase_combats()
            self.state.additional_beginning_phases = None
            self.state.main_phase_combat_schedule = None
        self._host._log(
            actor,
            "combat.ended" if combat_only else "turn.ended",
            f"{actor} ended the combat phase." if combat_only else f"{actor} ended the turn.",
            {
                "stack_objects_exiled": removed_stack,
                "cards_exiled": [
                    self.state.cards[object_id].ref
                    for object_id in exiled_cards
                ],
                "reason": reason,
            },
            importance=3,
            changed_objects=exiled_cards,
        )
        if check_state_actions:
            self.state.annotations.append({
                "kind": _END_TURN_CLEANUP_PENDING, "schema_version": 1, "turn_sequence": self.state.turn_sequence,
                **({"combat_step": self.state.step} if combat_only else {}),
            })
        else:
            self.state.phase_index = TURN_STEPS.index(("ending", "cleanup"))
        self.enter_step()
