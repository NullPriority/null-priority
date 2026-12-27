from __future__ import annotations

"""Authoritative priority, yield, and decision-window state transitions."""

import copy
import hashlib
from contextlib import contextmanager
from contextvars import ContextVar
from operator import index
from typing import Any, Callable, Mapping, Sequence

from .unattachment_triggers import pending_unattachment_snapshots
from .errors import GameRuleError, StateInvariantError
from .mana_payment_continuations import (
    execute_mana_choice_capable_priority_action,
)
from .land_entry_coordination import execute_land_entry_priority_action
from .mana_undo import (
    ManaUndoError,
    clear_mana_undo_stack,
    undo_mana_activation,
)
from .model import Capability, DecisionGroup, GameState, YieldPolicy
from .native_rules import native as _native
from .permissions import current_turn_controller
from .semantic_runtime.action_permissions import land_play_permission_options
from .rules.action_catalog import action_offer_signature_facts
from .sealed_journal import seal_journal_row
from .shortcut_priority import ObservedPriorityScope, ShortcutPriorityScope, WitnessedAnnouncementPass, WitnessedPassRound
from .trigger_processing import start_delayed_trigger_batch
from .shared_type_doors import shared_type_doors_enabled
from .turn_priority_model import (
    PriorityGrantPlan,
    PriorityRotation,
    priority_members,
    PriorityPassPlan,
    PriorityWindowHolds,
    TurnPriorityHost,
    YieldInvalidationReason,
    manual_main_priority,
)
from .util import stable_json


_YIELD_MODES = (
    "until_public_change",
    "until_my_turn",
    "auto_if_no_response",
)
_DEFAULT_TRANSITION_LIMIT = 1000
_INSPECTION_STATE: ContextVar[GameState | None] = ContextVar("inspection_state", default=None)


@contextmanager
def inspection_telemetry_scope(state: GameState):
    """Keep hypothetical target searches out of the authoritative decision counters."""
    token = _INSPECTION_STATE.set(state)
    try:
        yield
    finally:
        _INSPECTION_STATE.reset(token)


def _activation_offer_digest(offer: Mapping[str, Any]) -> str:
    return hashlib.sha256(stable_json(action_offer_signature_facts(offer)).encode("utf-8")).hexdigest()


def passed_activation_digests(offers: Sequence[Mapping[str, Any]], ignored: Sequence[str]) -> tuple[str, ...]:
    return tuple(sorted({_activation_offer_digest(offer) for offer in offers
                         if offer.get("id") in ignored and offer.get("action") == "activate"
                         and offer.get("mana_ability") is not True}))[:64]


def pass_turn_covered_activations(holds: PriorityWindowHolds, state: GameState, hints: Mapping[str, Any]) -> bool:
    if holds.activation_waiver_turn != state.turn_sequence or state.stack or not holds.activation_waivers:
        return False
    allowed = set(holds.activation_waivers)
    ordinary_mana_ids = {f"activate:{item['s']}:{item['a']}" for item in hints.get("mana_abilities", [])
                         if item not in hints.get("abilities", [])}
    remaining = [offer for offer in hints.get("actions", [])
                 if offer.get("id") not in ordinary_mana_ids and offer.get("id") not in {"pass", "concede"}]
    return bool(remaining) and all(
        offer.get("action") == "activate" and offer.get("mana_ability") is not True
        and _activation_offer_digest(offer) in allowed for offer in remaining
    )


class TurnPriorityDecisionOwner:
    """Single mutation owner for represented priority and yield progression."""

    def __init__(self, host: TurnPriorityHost) -> None:
        self.host = host
        self.window_holds: Mapping[str, PriorityWindowHolds] = {}
        self.shortcut_priority: ShortcutPriorityScope | ObservedPriorityScope | WitnessedPassRound | WitnessedAnnouncementPass | None = None

    @property
    def state(self) -> GameState:
        return self.host.state

    def yield_change_epoch(self, kind: str, seat: str | None = None) -> int:
        key = (
            f"yield_change:{kind}:{seat}"
            if seat is not None
            else f"yield_change:{kind}"
        )
        return int(self.state.ref_counters.get(key, 0))

    def increment_yield_change_epoch(
        self, kind: str, seat: str | None = None
    ) -> int:
        key = (
            f"yield_change:{kind}:{seat}"
            if seat is not None
            else f"yield_change:{kind}"
        )
        next_value = int(self.state.ref_counters.get(key, 0)) + 1
        self.state.ref_counters[key] = next_value
        return next_value

    def update_yield_change_epochs(self, event: Any) -> None:
        if event.code in {
            "stack.cast",
            "stack.activate",
            "stack.trigger",
            "stack.resolve",
            "stack.counter",
        }:
            self.increment_yield_change_epoch("stack")
            return
        if event.code == "card.draw.private":
            for seat in self.state.players:
                if seat in event.visibility:
                    self.increment_yield_change_epoch("draw", seat)
            return
        if event.code == "zone.move":
            if (
                event.details.get("from") == "hand"
                or event.details.get("to") == "hand"
            ):
                for seat in event.changed_players:
                    if seat in self.state.players:
                        self.increment_yield_change_epoch("action", seat)
            self.increment_yield_change_epoch("public")
            return
        if event.code == "permanent.untap":
            for seat in event.changed_players:
                if seat in self.state.players:
                    self.increment_yield_change_epoch("action", seat)
            self.increment_yield_change_epoch("public")
            return
        if event.code in {
            "land.play",
            "monarch.change",
            "initiative.taken",
            "dungeon.venture",
            "dungeon.completed",
            "player.speed",
            "game.day_night",
            "permanent.transform",
            "permanent.convert",
            "token.create",
            "control.change",
            "permanent.goad",
            "permanent.goad.expire",
            "player.eliminated",
            "turn.direction",
        }:
            self.increment_yield_change_epoch("public")

    def prepare_priority_grant(
        self,
        seat: str | None,
        *,
        cleanup_frame: bool,
    ) -> PriorityGrantPlan | None:
        active = self.host.active_seats
        if not active:
            return None
        resolved = seat
        if resolved not in active:
            anchor = resolved or self.state.active_player or active[0]
            resolved = self._live_recipient(anchor) if resolved is not None else self.host._next_active_after(anchor)
        return PriorityGrantPlan(
            seat=resolved,
            priority_epoch=self.state.priority_epoch + 1,
            cleanup_frame=cleanup_frame,
        )

    @staticmethod
    def _require_quiet_window(state):
        from .turn_step_owner import pending_ending_for
        if getattr(state, "pending_trigger_batches", None) or any(
                getattr(item, "context", {}).get("trigger_target_selection_pending", False) is not False
                for item in getattr(state, "stack", ())):
            raise StateInvariantError("Priority precedes waiting trigger placement")
        if getattr(state, "annotations", None) and pending_ending_for(state) is not None:
            raise StateInvariantError("Priority precedes pending turn ending")

    def _live_recipient(self, anchor):
        from .rules.team_combat import TeamCombat
        if anchor in self.host.active_seats:
            return anchor
        if anchor in self.state.players:
            for member in TeamCombat.turn_members(self.state, anchor):
                if member in self.host.active_seats:
                    return member
        return self.host._next_active_after(anchor)

    def commit_priority_grant(self, plan: PriorityGrantPlan) -> None:
        if plan.seat not in self.host.active_seats:
            raise StateInvariantError("Priority grant seat is no longer active")
        if plan.priority_epoch != self.state.priority_epoch + 1:
            raise StateInvariantError("Priority grant plan is stale")
        if self.state.game_over or self.state.pending_decision is not None:
            raise StateInvariantError("Priority grant interrupted")
        self._require_quiet_window(self.state)
        cleanup_frame = self.host._active_cleanup_frame() if plan.cleanup_frame else None
        if plan.cleanup_frame and cleanup_frame is None:
            raise StateInvariantError("Cleanup priority frame disappeared")
        self.state.priority_player = plan.seat
        self.state.priority_passes = []
        self.state.priority_epoch = plan.priority_epoch
        if cleanup_frame is not None:
            cleanup_frame["priority_granted"] = True

    def grant_priority(self, seat: str | None) -> None:
        if not self.host._stabilize() and self.state.pending_decision is None and not self.state.game_over:
            self.grant_stabilized_priority(seat)

    def grant_stabilized_priority(self, seat: str | None) -> None:
        """Grant after the caller completes the SBA loop without intervening mutation."""
        from .turn_step_owner import pending_ending_for
        if pending_ending_for(self.state) is not None:
            self.state.post_resolution_priority_seat = None
            self.host._enter_step()
            return
        self.state.post_resolution_priority_seat = None
        if not self.host.active_seats:
            return
        cleanup_frame = self.host._active_cleanup_frame()
        if (
            cleanup_frame is not None
            and not cleanup_frame.get("delayed_triggers_queued", False)
        ):
            cleanup_frame["delayed_triggers_queued"] = True
            delayed_ids = {
                str(value)
                for value in cleanup_frame.get("delayed_trigger_ids", [])
            }
            delayed = [
                trigger
                for trigger in self.state.delayed_triggers
                if trigger.trigger_id in delayed_ids
            ]
            if delayed:
                start_delayed_trigger_batch(
                    self.host,
                    delayed,
                    after="grant_priority",
                )
                return
        while ((table := getattr(self.state, "planar_table", None)) is not None
                and not self.state.pending_trigger_batches
                and self.state.pending_decision is None and not self.state.game_over
                and table.stabilize_phenomena(self.host)):
            if self.state.game_over or self.state.pending_decision is not None or self.host._stabilize():
                return
        plan = self.prepare_priority_grant(
            seat,
            cleanup_frame=cleanup_frame is not None,
        )
        if plan is not None:
            self.commit_priority_grant(plan)
            from .trigger_targeting import observe_received_damage_loop

            observe_received_damage_loop(self.host)

    def defer_post_resolution(self) -> None:
        if (
            self.state.post_resolution_priority_version == 1
            and self.state.pending_decision is not None and not self.state.game_over
        ):
            self.state.post_resolution_priority_seat = self.state.active_player

    def granted_special_permissions(self, seat):
        from .rules.action_catalog import discover_granted_specials
        return discover_granted_specials(self.host, seat)

    def issue_priority(
        self, seat: str, hints: Mapping[str, Any] | None = None
    ) -> DecisionGroup:
        self._require_quiet_window(self.state)
        members = priority_members(self.state, seat)
        if (not members or not set(members).issubset(self.host.active_seats)
                or len(members) > 1 and seat != self.state.priority_player):
            raise GameRuleError("Priority group changed")
        hints = dict(hints or self.host._priority_action_hints(seat))
        payload = {
            "stack": [
                {
                    "id": item.ref,
                    "label": item.label,
                    "controller": item.controller,
                }
                for item in reversed(self.state.stack)
            ],
            "legal": hints,
            "yield_modes": ["none", *_YIELD_MODES],
        }
        offers = {seat: payload}
        for partner in members[1:]:
            # Mirror the dispatch binding for scalar catalog readers. Never
            # advance an epoch or retain the inspected pilot on failure.
            holder = self.state.priority_player
            try:
                self.state.priority_player = partner
                offers[partner] = {**payload, "legal": self.host._priority_action_hints(partner)}
            finally:
                self.state.priority_player = holder
        from .permissions import CATALOG_PRIORITY_ACTIONS
        return self.host.permissions.issue(
            kind="priority",
            role="pilot",
            actors=members,
            allowed_actions=[
                "pass",
                "play_land",
                "cast",
                "activate",
                "turn_face_up",
                "suspend",
                "stage_cast_lifecycle", "companion_to_hand",
                *(action for action in CATALOG_PRIORITY_ACTIONS
                  if any(row.get("action") == action for offer in offers.values()
                         for row in offer["legal"].get("actions", ()))),
                *(("unlock_room",) if shared_type_doors_enabled(self.state) else ()),
                "undo_mana",
                "concede",
            ],
            payload_by_actor=offers,
        )

    @staticmethod
    def _team_window(state):
        # The same holder can receive priority on either side's turn.
        active = getattr(state, "active_player", None)
        return [state.turn_sequence, active, getattr(state, "phase", None), getattr(state, "step", None),
                list(priority_members(state, active)),
                list(getattr(state, "priority_passes", ())),
                [item.ref for item in getattr(state, "stack", ())], getattr(state, "phase_index", None)]

    @staticmethod
    def current_priority_members(state, decision: DecisionGroup) -> tuple[str, ...]:
        TurnPriorityDecisionOwner._require_quiet_window(state)
        members = priority_members(state, state.priority_player)
        if (decision.kind != "priority" or not members or tuple(decision.actors) != members
                or state.game_over or not set(decision.responses).issubset(members)):
            raise GameRuleError("Priority window changed")
        if len(members) > 1:
            from .turn_counter_coordination import MainActionPlan
            from .permissions import CapabilityManager
            # CapabilityManager allocates this serial once per prompt, even
            # when the phase, stack, previous passes and team recur unchanged.
            serial = state.ref_counters.get("decision")
            if type(serial) is not int or serial < 1 or decision.decision_id != f"D{serial}":
                raise GameRuleError("Shared priority grant changed")
            if not MainActionPlan._same_cursor(
                    decision.continuation.get("team_window"), TurnPriorityDecisionOwner._team_window(state)):
                raise GameRuleError("Shared turn changed")
            for actor, answer in decision.responses.items():
                if (not isinstance(answer, Mapping) or type(answer.get("action")) is not str
                        or any(key in answer and answer[key] != actor for key in ("actor", "payer"))):
                    raise GameRuleError("Invalid team response")
                if answer["action"] not in CapabilityManager.team_actions(decision, actor):
                    raise GameRuleError("Team action was not offered to this pilot")
                if answer["action"] == "pass":
                    TurnPriorityDecisionOwner.validate_team_pass(state, decision, actor, answer)
        return members

    def complete_priority(self, decision: DecisionGroup) -> None:
        # Payment continuations have their own request authority. Only direct
        # actions (including grouped mana, land and special actions) come here.
        members = self.current_priority_members(self.state, decision)
        if not set(members).issubset(self.host.active_seats):
            raise GameRuleError("Priority window changed")
        actions = [actor for actor, answer in decision.responses.items() if answer.get("action") != "pass"]
        if len(actions) > 1 or not actions and len(decision.responses) != len(members):
            raise GameRuleError("Incomplete or conflicting priority responses")
        seat = actions[0] if actions else members[0]
        if len(members) > 1 and not actions:
            plan = self.prepare_priority_pass(seat)
            for actor in members:
                clear_mana_undo_stack(self.state.players[actor].stats)
                self.set_yield(actor, decision.responses[actor].get("yield"))
            self._commit_current_pass(plan, False)
            return
        # Bind actor-specific payment and undo continuations after authorization.
        response = dict(decision.responses[seat])
        action = response.pop("action", None)
        if action is None:
            raise GameRuleError("Missing priority action")
        if len(members) > 1:
            holder = self.state.priority_player
            self.state.priority_player = seat
            try:
                return self._perform_priority_action(decision, seat, response, action)
            except Exception:
                self.state.priority_player = holder
                raise
        return self._perform_priority_action(decision, seat, response, action)

    def _perform_priority_action(self, decision, seat, response, action):
        if action in {"pass", "concede", "undo_mana"}:
            return self._dispatch_priority_action(decision, seat, response, action)
        from .semantic_runtime.action_permissions import hold_library_tops

        with hold_library_tops(self.state):
            self._dispatch_priority_action(decision, seat, response, action)

    def _dispatch_priority_action(self, decision, seat, response, action):
        if action == "pass":
            self._validate_pass_intent(decision, seat, response)
            clear_mana_undo_stack(self.state.players[seat].stats)
            self.set_yield(seat, response.get("yield"))
            self.pass_priority(seat)
        elif action == "play_land":
            execute_land_entry_priority_action(
                self.host,
                seat=seat,
                response=response,
                entry_action_id=decision.decision_id,
            )
        elif action == "roll_planar":
            from .planar import PlanarTable
            PlanarTable.commit_special(self.host, seat, response)
        elif action == "granted_special":
            from .rules.action_catalog import commit_granted_special
            commit_granted_special(self.host, seat=seat, response=response)
        elif action == "cast" and response.get("prepare_splice") is True:
            from .selection.splice_cast import begin_splice_cast
            begin_splice_cast(self.host, seat, response)
        elif action == "activate" and "mana_group_refs" in response:
            from .rules.activation.mana_group import commit_mana_group
            commit_mana_group(self.host, decision, seat, response)
        elif action in {
            "cast",
            "activate",
            "turn_face_up",
            "suspend",
            "stage_cast_lifecycle", "companion_to_hand",
            "unlock_room",
        }:
            execute_mana_choice_capable_priority_action(
                self.host,
                seat=seat,
                action=action,
                response=response,
                payment_id=decision.decision_id,
            )
        elif action == "undo_mana":
            try:
                undo_mana_activation(self.host, seat, response)
            except ManaUndoError as exc:
                raise GameRuleError(str(exc)) from exc
        elif action == "concede":
            self._concede_at_priority(seat, response)
        else:
            raise GameRuleError(f"Unsupported priority action {action}")

    def concede_out_of_turn(
        self, grant: Capability, response: Mapping[str, Any], *, finish_cleanup: Callable[[], None],
    ) -> None:
        """Resolve a session-authorized departure without answering another pilot's prompt."""
        decision = self.state.pending_decision
        seat = grant.actor
        if (decision is None or not decision.actors or seat is None
                or (decision.kind != "priority" and len(decision.actors) != 1)
                or grant.consumed or grant.allowed_actions != ["concede_self"]
                or grant.role != "pilot" or grant.principal != self.host.permissions.pilot_principal(seat)
                or grant.decision_id != decision.decision_id
                or grant.created_revision + 1 != self.state.revision
                or response.get("decision_id") != decision.decision_id):
            raise GameRuleError("Concession window changed")
        if decision.kind == "priority":
            self.current_priority_members(self.state, decision)
            if (self.state.post_resolution_priority_version != 1
                    or seat not in self.host.active_seats
                    or (seat in decision.actors and decision.responses.get(seat, {}).get("action") != "pass")
                    or self.state.priority_player != decision.actors[0]):
                raise GameRuleError("Priority window changed")
        grant.consumed = True
        actor = decision.actors[0]
        if decision.kind == "priority":
            # Rebuild offers and delegated authority after removal of controlled objects.
            self.host.permissions.invalidate_current()
            commit_confirmed_concession(self.host, seat, response)
            if not self.state.game_over and self.state.pending_decision is None:
                remaining = next((pilot for pilot in decision.actors if pilot in self.host.active_seats), None)
                recipient = remaining or self._live_recipient(actor)
                self.state.post_resolution_priority_seat = recipient
                self.grant_priority(recipient)
        elif decision.kind == "choice.apnap":
            from .selection.apnap import APNAP_OPERATION_ID

            selection = decision.continuation.get("selection", {})
            payload = selection.get("payload", {})
            state = payload.get("choice_state", {})
            effect = state.get("effect", {})
            item = next((obj for obj in self.state.stack if obj.ref == selection.get("stack_ref")), None)
            if (selection.get("operation_id") != APNAP_OPERATION_ID or item is None
                    or item.controller == seat or effect.get("zone") != "hand"
                    or effect.get("then") != "discard" or seat in state.get("player_order", ())
                    or seat == actor or effect.get("actor") == seat):
                raise GameRuleError("Concession would change the pending discard")
            self.host.permissions.invalidate_current()
            commit_confirmed_concession(self.host, seat, response)
            if self.state.game_over:
                return
            if (self.state.pending_decision is not None or item not in self.state.stack
                    or actor not in self.host.active_seats or item.controller not in self.host.active_seats):
                raise GameRuleError("Discard interrupted during concession")
            if "discard_obligations" in effect:
                snapshot = self.host._discard_bindings(state)
            else:
                self.host._validate_apnap_round(state)
                options = self.host._choice_options(actor, effect, resume=state["resume"])
                snapshot = self.host._apnap_private_snapshot(state, actor, options)
            if snapshot != payload.get("private_incarnations"):
                raise GameRuleError("Discard changed during concession")
            self.state.pending_decision = decision
            self.host.permissions.reissue_pending()
        elif decision.kind == "cleanup.discard":
            from .maximum_hand_size import effective_maximum_hand_size

            hand = tuple(self.state.players[actor].zones["hand"])
            self.host.permissions.invalidate_current()
            commit_confirmed_concession(self.host, seat, response)
            if self.state.game_over:
                return
            if self.state.pending_decision is not None:
                raise GameRuleError("Cleanup interrupted by another decision")
            if actor not in self.host.active_seats:
                finish_cleanup()
                return
            maximum = effective_maximum_hand_size(self.host, actor)
            excess = 0 if maximum is None else len(hand) - maximum
            if tuple(self.state.players[actor].zones["hand"]) != hand:
                raise GameRuleError("Cleanup hand changed during departure")
            if excess <= 0:
                finish_cleanup()
                return
            if decision.payload_by_actor[actor]["count"] != excess:
                self.host.permissions.issue(
                    kind=decision.kind, role=decision.role, actors=[actor],
                    allowed_actions=decision.allowed_actions,
                    payload_by_actor={actor: {**decision.payload_by_actor[actor], "count": excess}},
                )
                return
            self.state.pending_decision = decision
            self.host.permissions.reissue_pending()
        else:
            self.host._concede_in_pending_window(seat, response)

    def _concede_at_priority(self, seat: str, response: Mapping[str, Any]) -> None:
        commit_confirmed_concession(self.host, seat, response)
        if getattr(self.state, "priority_concession_stabilization_version", None) == 1:
            if not self.state.game_over:
                self.state.priority_concession_resume_from = seat
                if self.state.pending_decision is None:
                    self.host._stabilize()
        elif self.state.pending_trigger_batches and not self.state.game_over and (
            getattr(self.state, "initiative", None) is not None or pending_unattachment_snapshots(self.state)
        ):
            self.complete_special_action(self._live_recipient(seat))

    @staticmethod
    def validate_team_pass(state: GameState, decision: DecisionGroup, seat: str, response: Mapping[str, Any]) -> None:
        mode = response.get("yield")
        if mode is not None and (type(mode) is not str or mode not in ("none", *_YIELD_MODES)):
            raise GameRuleError("Unknown team yield mode")
        TurnPriorityDecisionOwner._check_pass_scope(state, decision, seat, response)

    def _validate_pass_intent(self, decision: DecisionGroup, seat: str, response: Mapping[str, Any]) -> None:
        self._check_pass_scope(self.state, decision, seat, response)

    @staticmethod
    def _check_pass_scope(state: GameState, decision: DecisionGroup, seat: str, response: Mapping[str, Any]) -> None:
        if "pass_turn_sequence" not in response and "ignored_activation_ids" not in response:
            return
        scope = response.get("pass_turn_sequence")
        if type(scope) is not int or scope != state.turn_sequence:
            raise GameRuleError("The current turn ended. Arm Pass turn again if needed.")
        ignored = response.get("ignored_activation_ids", [])
        if (
            not isinstance(ignored, list)
            or any(type(ref) is not str for ref in ignored)
            or len(set(ignored)) != len(ignored)
        ):
            raise GameRuleError("Choose distinct activation stops to ignore.")
        offered = decision.payload_by_actor[seat]["legal"]["actions"]
        allowed = {
            row["id"] for row in offered
            if row.get("action") == "activate" and row.get("mana_ability") is not True
        }
        if set(ignored) - allowed:
            raise GameRuleError("An ignored activation is no longer available.")

    def complete_special_action(self, seat: str) -> None:
        """Stabilize one committed no-stack action before restoring priority."""

        if seat not in self.host.active_seats:
            raise GameRuleError("Special-action seat is no longer active")
        from .semantic_runtime.action_permissions import finish_special_action_visibility

        finish_special_action_visibility(self.state)
        self.state.priority_player = None
        self.state.priority_passes = []
        if not self.host._stabilize():
            self.retain_priority_after_action(seat)

    def retain_priority_after_action(self, seat: str) -> None:
        """Restore post-stabilization priority under CR 117.3c and 800.4a.

        Keep the existing epoch: a surviving actor's reversible mana activation
        still belongs to the same priority window.
        """

        recipient = None
        if not self.state.game_over and self.host.active_seats:
            if getattr(self.state, "pending_decision", None) is not None:
                raise StateInvariantError("Priority precedes pending decision")
            self._require_quiet_window(self.state)
            recipient = self._live_recipient(seat)
        self.state.priority_passes = []
        self.state.priority_player = recipient

    def set_yield(self, seat: str, value: Any) -> None:
        mode = str(value or "none")
        if mode == "none":
            self.state.players[seat].yield_policy = YieldPolicy()
            return
        if mode not in _YIELD_MODES:
            raise GameRuleError(f"Unknown yield mode {mode}")
        signature = self.meaningful_action_signature(seat)
        self.state.players[seat].yield_policy = YieldPolicy(
            mode=mode,
            created_revision=self.state.revision,
            created_event_sequence=self.state.event_sequence,
            created_stack_change_epoch=self.yield_change_epoch("stack"),
            created_public_change_epoch=self.yield_change_epoch("public"),
            created_draw_epoch=self.yield_change_epoch("draw", seat),
            created_action_change_epoch=self.yield_change_epoch(
                "action", seat
            ),
            created_turn_sequence=self.state.turn_sequence,
            created_priority_epoch=self.state.priority_epoch,
            created_active_player=self.state.active_player,
            created_phase=self.state.phase,
            created_step=self.state.step,
            created_land_plays_remaining=len(
                land_play_permission_options(self.host, seat)
            ),
            action_signature=signature,
            stack_signature=self.stack_signature(),
            note="Pilot-issued priority yield",
        )

    @staticmethod
    def signature_hash(value: Any) -> str:
        return hashlib.sha256(stable_json(value).encode("utf-8")).hexdigest()

    def stack_signature(self) -> str:
        return self.signature_hash(
            [
                {
                    "ref": item.ref,
                    "kind": item.kind,
                    "controller": item.controller,
                    "source": item.source_object_id,
                    "card": item.card_object_id,
                    "semantic": item.semantic_key,
                    "targets": item.targets,
                    "modes": item.modes,
                    "x": item.x_value,
                }
                for item in self.state.stack
            ]
        )

    def meaningful_action_signature(
        self,
        seat: str,
        hints: Mapping[str, Any] | None = None,
    ) -> str:
        self._require_quiet_window(self.state)
        hints = dict(hints or self.host._priority_action_hints(seat))
        meaningful_actions = []
        ordinary_mana_ids = {
            f"activate:{item['s']}:{item['a']}"
            for item in hints.get("mana_abilities", [])
            if item not in hints.get("abilities", [])
        }
        for action in hints.get("actions", []):
            if action.get("id") in {"pass", "concede"} or action.get(
                "id"
            ) in ordinary_mana_ids:
                continue
            meaningful_actions.append(action_offer_signature_facts(action))
        payload: dict[str, Any] = {
            "algorithm": "meaningful-action-signature/v1",
            "actions": sorted(
                meaningful_actions,
                key=lambda item: stable_json(item),
            ),
        }
        decision = self.state.pending_decision
        if decision is not None and seat in decision.actors:
            payload["mandatory_or_optional_choice"] = {
                "kind": decision.kind,
                "allowed": list(decision.allowed_actions),
                "context": copy.deepcopy(
                    decision.payload_by_actor.get(seat, {})
                ),
            }
        return self.signature_hash(payload)

    def optimization_stats(self, seat: str) -> dict[str, Any]:
        # Both direct candidate counts and increment_optimization funnel through
        # here. Never even initialize a player's stats during private inspection.
        if _INSPECTION_STATE.get() is self.state:
            telemetry = {}
        else:
            telemetry = self.state.players[seat].stats.setdefault("decision_optimization", {})
        for key in (
            "priority_windows_considered",
            "pass_only_windows_skipped",
            "yield_covered_windows",
            "suppressed_empty_windows",
            "suppressed_meaningful_windows",
            "yields_invalidated_by_phase",
            "yields_invalidated_by_draw",
            "yields_invalidated_by_action_change",
            "yields_invalidated_by_stack",
            "yields_invalidated_by_public_change",
            "illegal_target_actions_prevented",
            "illegal_target_actions_advertised",
            "actions_removed_for_no_targets",
            "actions_removed_for_mode_target_failure",
            "target_candidates_generated",
            "target_submissions_rejected",
            "targets_became_illegal_on_resolution",
            "spells_countered_by_rules",
            "spells_countered_by_effect",
            "stack_interaction_windows_created",
            "stack_interaction_windows_auto_passed",
        ):
            telemetry.setdefault(key, 0)
        return telemetry

    def increment_optimization(self, seat: str, key: str) -> None:
        telemetry = self.optimization_stats(seat)
        telemetry[key] = int(telemetry.get(key, 0)) + 1

    def yield_stop_reason(
        self, seat: str, action_signature: str | None = None, *, has_actions: bool | None = None,
    ) -> YieldInvalidationReason | None:
        policy = self.state.players[seat].yield_policy
        if policy.mode == "none":
            return "none"
        if (
            policy.stop_phase is not None
            and self.state.phase == policy.stop_phase
            and (
                policy.stop_step is None
                or self.state.step == policy.stop_step
            )
        ):
            return "phase"
        active = seat in priority_members(self.state, self.state.active_player)
        if active and (
            policy.created_active_player != self.state.active_player
            or policy.created_turn_sequence != self.state.turn_sequence
            or policy.created_priority_epoch != self.state.priority_epoch
            or (
                self.state.phase
                in {"precombat_main", "postcombat_main"}
                and (
                    policy.created_phase != self.state.phase
                    or policy.created_step != "main"
                )
            )
        ):
            return "phase"
        if policy.mode == "until_my_turn" and active:
            return "phase"
        if policy.stack_signature != self.stack_signature():
            return "stack"
        if policy.created_stack_change_epoch != self.yield_change_epoch(
            "stack"
        ):
            return "stack"
        if policy.created_draw_epoch != self.yield_change_epoch("draw", seat):
            return "draw"
        if policy.created_action_change_epoch != self.yield_change_epoch(
            "action", seat
        ):
            return "action_change"
        if policy.created_public_change_epoch != self.yield_change_epoch(
            "public"
        ):
            return "public_change"
        if (
            policy.created_land_plays_remaining
            != len(land_play_permission_options(self.host, seat))
        ):
            return "action_change"
        current_signature = action_signature or self.meaningful_action_signature(
            seat
        )
        if policy.action_signature != current_signature:
            return "action_change"
        if policy.mode == "auto_if_no_response":
            if has_actions is None:
                has_actions = self.signature_has_actions(seat)
            if has_actions:
                return "action_change"
        return None

    def can_auto_pass(
        self,
        seat: str,
        *,
        action_signature: str,
        meaningful: bool,
    ) -> tuple[bool, YieldInvalidationReason | None]:
        policy = self.state.players[seat].yield_policy
        if policy.mode == "none":
            return False, None
        reason = self.yield_stop_reason(seat, action_signature, has_actions=meaningful)
        if reason is not None:
            self.state.players[seat].yield_policy = YieldPolicy()
            if reason != "none":
                self.increment_optimization(
                    seat, f"yields_invalidated_by_{reason}"
                )
            return False, reason
        return True, None

    def signature_has_actions(
        self, seat: str, hints: Mapping[str, Any] | None = None
    ) -> bool:
        self._require_quiet_window(self.state)
        hints = dict(hints or self.host._priority_action_hints(seat))
        return any(hints.get(key) for key in ("cast", "lands", "abilities")) or (
            self.state.config.priority_special_actions_version == 1
            and bool(hints.get("special_actions"))
        )

    def record_action_opportunity(
        self,
        seat: str,
        *,
        hints: Mapping[str, Any],
        action_signature: str,
        outcome: str,
        yield_invalidation: str | None = None,
        decision_id: str | None = None,
    ) -> dict[str, Any]:
        self.state.opportunity_sequence += 1
        meaningful_ids = [
            action["id"]
            for action in hints.get("actions", [])
            if action.get("id") not in {"pass", "concede"}
            and action.get("kind") != "mana"
            and (
                action.get("kind") != "activate"
                or any(
                    item.get("s") == action.get("source")
                    and item.get("a") == action.get("ability")
                    for item in hints.get("abilities", [])
                )
            )
        ]
        diagnostics = copy.deepcopy(hints.get("diagnostic") or {})
        meaningful = bool(meaningful_ids)
        row = {
            "sequence": self.state.opportunity_sequence,
            "revision": self.state.revision,
            "event_sequence": self.state.event_sequence,
            "turn_sequence": self.state.turn_sequence,
            "active_player": self.state.active_player,
            "phase": self.state.phase,
            "step": self.state.step,
            "priority_epoch": self.state.priority_epoch,
            "seat": seat,
            "action_signature": action_signature,
            "action_signature_algorithm": "meaningful-action-signature/v1",
            "meaningful_action_ids": meaningful_ids,
            "meaningful_action_count": len(meaningful_ids),
            "meaningful_actions_exist": meaningful,
            "pilot_task_issued": outcome == "pilot_task_issued",
            "safe_yield_covered": outcome == "safe_yield",
            "pass_only_auto_pass": outcome == "pass_only_auto_pass",
            "ordered_plan_covered": outcome == "ordered_plan",
            "incorrectly_suppressed": outcome == "incorrectly_suppressed",
            "outcome": outcome,
            "yield_invalidated_by": yield_invalidation,
            "diagnostic": diagnostics,
        }
        if decision_id is not None:
            row["decision_id"] = decision_id
        row = seal_journal_row(row)
        self.state.action_opportunities.append(row)
        return row

    def prepare_priority_pass(self, seat: str) -> PriorityPassPlan:
        if self.state.priority_player != seat:
            raise GameRuleError(f"{seat} does not have priority")
        rotation = self.host
        config = getattr(self.state, "config", None)
        if getattr(config, "giant_teams", None) or getattr(config, "archenemy_seat", None):
            rotation = PriorityRotation.read(self.state, self.host.active_seats, seat)
            previous = [priority_members(self.state, actor) for actor in self.state.priority_passes]
            represented = [next((a for a in rotation.active_seats if a in group), None)
                           for group in previous]
            if None in represented or seat in represented or len(set(represented)) != len(previous):
                raise StateInvariantError("Invalid team priority passes")
        plan = _native.prepare_priority_pass(
            rotation, self.state, seat, StateInvariantError, PriorityPassPlan,
        )
        # A completed pass round or a duel has the same successor after a flip.
        # Still reject any plan issued before that direction transition.
        count = getattr(self.state, "turn_reversal_count", 0)
        if count:
            from dataclasses import replace

            return replace(plan, turn_reversal_count=count)
        return plan

    def commit_priority_pass(
        self, plan: PriorityPassPlan, *, automatic: bool = False
    ) -> None:
        # A split prepare/commit can straddle a departure or stack change
        # without changing the holder. Recompute through the same Rust planner.
        if (self.state.priority_player != plan.seat or plan.seat not in self.host.active_seats
                or self.prepare_priority_pass(plan.seat) != plan):
            raise StateInvariantError("Priority pass plan is stale")
        if len(priority_members(self.state, plan.seat)) > 1:
            raise GameRuleError("Team priority requires every member to pass")
        self._commit_current_pass(plan, automatic)

    def _commit_current_pass(self, plan: PriorityPassPlan, automatic: bool) -> None:
        _native.commit_priority_pass(self.host, self.state, plan, automatic, StateInvariantError)

    def pass_priority(self, seat: str, *, automatic: bool = False) -> None:
        if len(priority_members(self.state, seat)) > 1:
            raise GameRuleError("Team priority requires every member to pass")
        self._commit_current_pass(
            self.prepare_priority_pass(seat),
            automatic=automatic,
        )

    def manual_active_main_phase_window(self, seat: str) -> bool:
        return manual_main_priority(self.state, seat)

    def _shortcut_priority_window(self, seat: str) -> bool:
        scope = self.shortcut_priority
        if scope is None or current_turn_controller(self.state, seat) is not None:
            return False
        if scope.permits_pass(self.state, seat):
            self.increment_optimization(seat, "priority_windows_considered")
            self.increment_optimization(seat, "shortcut_consent_passes")
            self.record_action_opportunity(
                seat, hints={}, action_signature="consented-shortcut/v1", outcome="consented_shortcut",
            )
            clear_mana_undo_stack(self.state.players[seat].stats)
            self.set_yield(seat, None)
            self.pass_priority(seat)
            return True
        if isinstance(scope, WitnessedPassRound) or type(scope) is WitnessedAnnouncementPass:
            return False
        recast = scope.next_recast(self.state, seat) if isinstance(scope, ObservedPriorityScope) else None
        if recast is not None:
            from .characteristic_read_frames import characteristic_read_frame
            from .rules.casting.proposal import build_cast_offer

            card = self.state.cards[recast]
            with characteristic_read_frame(self.host):
                result = build_cast_offer(self.host, seat, card)
            if result.status != "payable" or result.offer is None:
                raise GameRuleError("The approved recast is no longer available.")
            return self._issue_shortcut_priority(seat, {"actions": [result.offer.to_dict()], "cast": [card.ref]})
        activation = scope.next_activation(self.state, seat)
        if activation is None:
            return False
        source_id, ability_id = activation
        from .characteristic_read_frames import characteristic_read_frame
        from .rules.activation.proposal import build_activation_offer
        from .rules.activation.query import activation_actor_allowed

        source = self.state.cards.get(source_id)
        if source is None or source.zone != "battlefield" or source.controller != seat:
            raise GameRuleError("The approved activation source is no longer available.")
        with characteristic_read_frame(self.host):
            ability = next((ability for ability in self.host._activated_abilities(source)
                            if ability.ability_id == ability_id
                            and activation_actor_allowed(self.host, seat, source, ability)), None)
            if ability is None or (isinstance(scope, ObservedPriorityScope) and not scope.mana_followup and not ability.mana_ability):
                raise GameRuleError("The approved activation is no longer available.")
            result = build_activation_offer(self.host, seat, source, ability)
            if result.status != "payable" or result.offer is None:
                raise GameRuleError("The approved activation can no longer be paid.")
            hints = {"actions": [result.offer.to_dict()], "abilities": [{"s": source.ref, "a": ability.ability_id}]}
        return self._issue_shortcut_priority(seat, hints)

    def _issue_shortcut_priority(self, seat, hints):
        self.increment_optimization(seat, "priority_windows_considered")
        action_signature = self.meaningful_action_signature(seat, hints)
        decision = self.issue_priority(seat, hints)
        self.record_action_opportunity(
            seat, hints=hints, action_signature=action_signature,
            outcome="pilot_task_issued", decision_id=decision.decision_id,
        )
        return True

    def pump(self, *, max_transitions: int | None = None) -> None:
        remaining = _DEFAULT_TRANSITION_LIMIT if max_transitions is None else index(max_transitions)
        pass_depth = round_transitions = 0
        while True:
            # A completed pass round buys back only its own passes, and only
            # when it drains the stack. New stack work still costs a transition.
            if (max_transitions is None and not self.state.priority_passes
                    and len(self.state.stack) < pass_depth):
                remaining += round_transitions
            if remaining <= 0:
                raise StateInvariantError("Automatic transition limit exceeded")
            remaining -= 1
            pass_depth = 0
            round_transitions = min(round_transitions, len(self.state.priority_passes))
            resume_from = getattr(self.state, "priority_concession_resume_from", None)
            if self.state.game_over:
                if resume_from is not None:
                    self.state.priority_concession_resume_from = None
                self.state.post_resolution_priority_seat = None
                return
            if (
                self.state.pending_decision is not None
                or self.host._semantic_pause_annotation() is not None
            ):
                return
            if not self.state.started:
                return
            if getattr(self.state, "annotations", None):
                from .turn_step_owner import pending_ending_for
                if pending_ending_for(self.state) is not None:
                    self.host._enter_step()
                    continue
            if self.state.post_resolution_priority_seat is not None:
                self.grant_priority(self.state.post_resolution_priority_seat)
                continue
            if (
                self.state.priority_player is None
                and self.host._active_cleanup_frame() is not None
            ):
                self.grant_priority(self.state.active_player)
                continue
            if self.state.priority_player is not None:
                if resume_from is not None:
                    self.state.priority_player = self._live_recipient(resume_from)
                    self.state.priority_concession_resume_from = None
                seat = self.state.priority_player
                stack_depth = len(self.state.stack)
                # No individual yield, shortcut or empty catalog can waive another pilot's input.
                if len(priority_members(self.state, seat)) > 1:
                    self.issue_priority(seat)
                    return
                if self._shortcut_priority_window(seat):
                    if self.state.pending_decision is None:
                        pass_depth = stack_depth
                        round_transitions += 1
                    continue
                controller = current_turn_controller(self.state, seat) or seat
                holds = self.window_holds.get(controller)
                if (holds is not None and holds.concede_on_return
                        and controller == seat and holds.returned_turn(self.state, seat)):
                    self._concede_at_priority(seat, {"confirm_concede": True})
                    continue
                hints = self.host._priority_action_hints(seat)
                action_signature = self.meaningful_action_signature(seat, hints)
                meaningful = self.signature_has_actions(seat, hints)
                held = holds is not None and holds.matches(self.state, controller)
                self.increment_optimization(seat, "priority_windows_considered")
                if self.state.stack:
                    self.increment_optimization(
                        seat,
                        (
                            "stack_interaction_windows_created"
                            if meaningful or held
                            else "stack_interaction_windows_auto_passed"
                        ),
                    )
                can_yield, invalidation = self.can_auto_pass(
                    seat,
                    action_signature=action_signature,
                    meaningful=meaningful,
                )
                covered_activations = (meaningful and not held and controller == seat and holds is not None
                                       and not self.manual_active_main_phase_window(seat)
                                       and pass_turn_covered_activations(holds, self.state, hints))
                if (
                    self.state.config.auto_pass_empty_priority
                    and not meaningful
                    and not held
                    and not self.manual_active_main_phase_window(seat)
                ):
                    self.increment_optimization(
                        seat, "pass_only_windows_skipped"
                    )
                    self.increment_optimization(
                        seat, "suppressed_empty_windows"
                    )
                    self.record_action_opportunity(
                        seat,
                        hints=hints,
                        action_signature=action_signature,
                        outcome="pass_only_auto_pass",
                        yield_invalidation=invalidation,
                    )
                elif (can_yield or covered_activations) and not held:
                    self.increment_optimization(seat, "yield_covered_windows")
                    self.record_action_opportunity(
                        seat,
                        hints=hints,
                        action_signature=action_signature,
                        outcome="safe_yield",
                    )
                else:
                    decision = self.issue_priority(seat, hints)
                    self.record_action_opportunity(
                        seat,
                        hints=hints,
                        action_signature=action_signature,
                        outcome="pilot_task_issued",
                        yield_invalidation=invalidation,
                        decision_id=decision.decision_id,
                    )
                    return
                pass_depth = stack_depth
                round_transitions += 1
                self.pass_priority(seat, automatic=True)
                continue
            self.host._enter_step()


def commit_confirmed_concession(host, seat, response):
    """Commit the seat's confirmed departure through the game owner."""
    if response.get("confirm_concede") is not True:
        raise GameRuleError("Concession requires explicit confirmation")
    if host.state.game_over or seat not in host.active_seats:
        raise GameRuleError("Only a current participant may concede")
    from .state_based_execution import OutcomeRoster
    roster = OutcomeRoster.current(host)
    departing = roster.resolve(losses=(seat,)).losses
    for player in departing:
        clear_mana_undo_stack(host.state.players[player].stats)
    host.state.priority_passes = []
    host._eliminate_players(list(departing), reason="conceded")
