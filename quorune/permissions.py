from __future__ import annotations

import secrets
from dataclasses import dataclass
from typing import Any, Collection, Iterable, Iterator, Mapping

from .model import Capability, DecisionGroup, GameState
from .library_search_control import (
    RESULT_CHOICE, has_search_scope, matches_search_seat, offered_search_choice,
    pending_library_search_control,
)


def is_public_visibility(visibility: Collection[str], table_seats: Iterable[str]) -> bool:
    """Apply the public audience convention shared by stack items and events."""
    return not visibility or "spectator" in visibility or set(table_seats).issubset(visibility)


# These actions are present on the shared decision only when offered.
# A pilot's grant must still be restricted to their own catalog.
CATALOG_PRIORITY_ACTIONS = ("granted_special", "roll_planar")


class PermissionDenied(RuntimeError):
    """Raised when a principal attempts an action outside its issued capability."""


def current_turn_controller(state: GameState, actor: str) -> str | None:
    """Read a live controller without changing stored turn-control history."""
    player = state.players.get(actor)
    if player is None or not player.in_game:
        return None
    from .compensated_turn_control import ACTIVE_GRANTS, current_compensated_turn_controller

    # CR 805.8. The turn owner promotes and expires one grant per team.
    # Use the same live anchor for permissions and private projection.
    from .rules.team_combat import TeamCombat
    members = TeamCombat.turn_members(state, actor)
    anchor = members[0]
    # The grant belongs to the recorded turn, even when the original
    # representative has since left an Archenemy coalition.
    current = getattr(getattr(state, "current_turn", None), "player", None)
    if current in state.players and current == state.active_player and current != anchor:
        if current in members or (
            not state.players[current].in_game
            and actor in TeamCombat.turn_members(state, current)
        ):
            anchor = current
    if anchor != actor:
        turn = getattr(state, "current_turn", None)
        if getattr(turn, "player", None) != anchor or state.active_player != anchor:
            return None
        player = state.players[anchor]
    if state.game_over:
        return None
    if ACTIVE_GRANTS in player.stats:
        if player.stats.get("turn_controlled_by") is not None:
            raise ValueError("Active turn control has conflicting representations")
        return current_compensated_turn_controller(state, anchor, subject=actor)
    from .turn_priority_model import read_turn_control_lifetime_version
    if read_turn_control_lifetime_version(player.stats) is not None:
        if current != anchor or state.active_player != anchor:
            return None
    controller = player.stats.get("turn_controlled_by")
    if not isinstance(controller, str) or controller == actor:
        return None
    controlling_player = state.players.get(controller)
    return controller if controlling_player is not None and controlling_player.in_game else None


def turn_view_is_live(state: GameState, actor: str, viewer: str) -> bool:
    """A superseding library search must not expose the hand to a prior controller."""
    if current_turn_controller(state, actor) != viewer:
        return False
    from .library_search_control import CONTROL_FIELD, pending_library_search_control
    decision = state.pending_decision
    if decision is None or actor not in decision.actors or CONTROL_FIELD not in decision.continuation:
        return True
    search = pending_library_search_control(state, decision, actor)
    return search is not None and (
        search.controller is None or search.controller.controller == viewer
    )


@dataclass(frozen=True, slots=True)
class AuthorizedCommand:
    capability: Capability
    decision: DecisionGroup
    action: str
    payload: dict[str, Any]


# Closed catalog of rules prompts which can be answered on another seat's behalf.
# Scope this independently of the transport's own list of permitted operations.
_DELEGATED_PRIORITY = frozenset({
    "pass", "play_land", "cast", "activate", "turn_face_up", "suspend",
    "stage_cast_lifecycle", "companion_to_hand", "granted_special", "unlock_room", "undo_mana",
})
_DELEGATED_PROMPTS = {
    "combat.attackers": ("attack",), "combat.blockers": ("block",),
    "combat.damage": ("assign_damage",), "cleanup.discard": ("discard",),
    "draw.miracle_reveal": ("reveal", "decline"),
    "draw.team_order": ("order",),
    "draw.library_bottom": ("order",), "trigger.order": ("order",),
    "graveyard.order": ("order",),
    "permanent.timestamp_order": ("order",), "permanent.composition_order": ("order",),
    "replacement.order": ("choose",), "scheme.bottom": ("order",),
    **dict.fromkeys((
        "trigger.nominate", "semantic.choice", "semantic.storm", "semantic.target", "semantic.search",
        "choice.apnap", "battle.enter_protector", "state.battle_protector",
        "battle.siege_defeated", "state.legend", "state.sector", "state.commander_zone",
        "untap.optional_source", "opening.hand", "permanent.transform_opponent",
        "aura.entry", "draw.discard", "draw.library_kind", "cast.assist",
        "selection.splice_cast", "selection.exile_cast", "selection.cascade_action",
        "exile.pile_choice",
        "search.fetch", "search.exile_replacement", "combat.block_payment", "combat.block_entry",
    ), ("choose",)),
}


class CapabilityManager:
    """
    Opaque, single-use decision capabilities.

    The game server derives ``principal`` from the authenticated connection.  A
    local ChatGPT session passes it explicitly, but the same command envelope can
    be exposed through HTTP/WebSocket without changing the engine permission
    model.  Pilots never receive mutation or rules-resolution capabilities.
    """

    def __init__(self, state: GameState):
        self.state = state

    @staticmethod
    def pilot_principal(seat: str) -> str:
        return f"pilot:{seat}"

    def issue(
        self,
        *,
        kind: str,
        role: str,
        actors: Iterable[str],
        allowed_actions: Iterable[str],
        payload_by_actor: dict[str, dict[str, Any]] | None = None,
        simultaneous: bool = False,
        continuation: dict[str, Any] | None = None,
    ) -> DecisionGroup:
        if self.state.pending_decision is not None:
            raise RuntimeError("Cannot issue a new decision while another is pending")
        actor_list = list(actors)
        if kind == "priority" and len(actor_list) > 1:
            from .turn_priority_owner import TurnPriorityDecisionOwner
            from copy import deepcopy
            # The grant and its later authorization must see the same private catalog.
            payload_by_actor = deepcopy(payload_by_actor)
            continuation = {**(continuation or {}),
                            "team_window": TurnPriorityDecisionOwner._team_window(self.state)}
        decision_id = f"D{self.state.ref_counters.get('decision', 0) + 1}"
        self.state.ref_counters["decision"] = self.state.ref_counters.get("decision", 0) + 1
        decision = DecisionGroup(
            decision_id=decision_id,
            kind=kind,
            role=role,
            actors=actor_list,
            allowed_actions=list(allowed_actions),
            payload_by_actor=dict(payload_by_actor or {}),
            simultaneous=simultaneous,
            continuation=dict(continuation or {}),
            created_revision=self.state.revision,
        )
        self.state.pending_decision = decision

        for token, capability in self._decision_capabilities(
            decision, actor_list, occupied=self.state.capabilities,
        ).items():
            self.state.capabilities[token] = capability
        return decision

    @staticmethod
    def team_actions(decision: DecisionGroup, actor: str) -> list[str]:
        legal = decision.payload_by_actor.get(actor, {}).get("legal", {})
        offered = legal.get("actions", ())
        return [action for action in decision.allowed_actions if action not in CATALOG_PRIORITY_ACTIONS
                or any(isinstance(row, Mapping) and row.get("action") == action for row in offered)]

    def _actor_grants(
        self, decision: DecisionGroup, actor: str,
    ) -> Iterator[tuple[str, str | None, list[str]]]:
        search = pending_library_search_control(self.state, decision, actor)
        if has_search_scope(decision) and search is None:
            # An invalid retained instruction cannot become a normal pilot choice on reload.
            return
        if decision.role != "pilot":
            yield decision.role, None if actor == decision.role else actor, decision.allowed_actions
            return
        own_principal = self.pilot_principal(actor)
        if search is not None and search.controller is not None:
            yield self.pilot_principal(search.controller.controller), actor, ["choose"]
            return
        controller = current_turn_controller(self.state, actor)
        principal = self.pilot_principal(controller) if controller else own_principal
        actions = decision.allowed_actions
        if decision.kind == "priority" and len(decision.actors) > 1:
            actions = self.team_actions(decision, actor)
        delegated_concession = principal != own_principal and "concede" in actions
        if delegated_concession:
            actions = [action for action in actions if action != "concede"]
        if principal != own_principal:
            permitted = (_DELEGATED_PRIORITY if decision.kind == "priority"
                         else _DELEGATED_PROMPTS.get(decision.kind, ()))
            actions = [action for action in actions if action in permitted]
        if actions:
            yield principal, actor, actions
        if delegated_concession and decision.kind == "priority":
            yield own_principal, actor, ["concede"]

    def _decision_capabilities(
        self, decision: DecisionGroup, actors: Iterable[str], *, occupied: Collection[str] = (),
    ) -> dict[str, Capability]:
        proposed: dict[str, Capability] = {}
        for actor in actors:
            for principal, capability_actor, allowed_actions in self._actor_grants(decision, actor):
                token = self._new_token(occupied, proposed)
                proposed[token] = Capability(
                    token=token,
                    decision_id=decision.decision_id,
                    principal=principal,
                    role=decision.role,
                    actor=capability_actor,
                    allowed_actions=list(allowed_actions),
                    created_revision=self.state.revision,
                )
        return proposed

    @staticmethod
    def _new_token(occupied: Collection[str], proposed: Collection[str]) -> str:
        while True:
            # 32 random bytes provide 256 bits of bearer capability entropy.
            # The token remains short-lived and decision-scoped; this merely
            # makes guessing safe enough for a real network boundary.
            token = "c_" + secrets.token_urlsafe(32)
            if token not in occupied and token not in proposed:
                return token

    def _capability_actor_is_live(self, capability: Capability) -> bool:
        pending = self.state.pending_decision
        if pending is None or capability.role != pending.role:
            return False
        if capability.role != "pilot":
            return (capability.principal == pending.role
                    and not has_search_scope(pending))
        actor = capability.actor
        player = self.state.players.get(actor) if actor is not None else None
        if player is None or not player.in_game:
            return False
        decision = self.state.pending_decision
        if (decision is None or decision.role != "pilot" or player.seat not in decision.actors
                or player.seat in decision.responses):
            return False
        # Revalidate the same principal, actor and actions that issuance would grant now.
        return any(
            grant == (capability.principal, capability.actor, capability.allowed_actions)
            for grant in self._actor_grants(decision, player.seat)
        )

    def pending_capabilities(self) -> Iterator[Capability]:
        decision = self.state.pending_decision
        if not decision:
            return
        for capability in self.state.capabilities.values():
            if (
                capability.decision_id == decision.decision_id
                and not capability.consumed
                and self._capability_actor_is_live(capability)
            ):
                yield capability

    def supports_pending_concession(self, decision: DecisionGroup, seat: str) -> bool:
        """Only route unanswered prompts with a matching departure reconciler."""
        if decision.responses or len(decision.actors) != 1:
            return False
        saved = decision.continuation
        if decision.kind == "replacement.order":
            # Reconciliation must actually consume this proposal after departure.
            return saved.get("priority_seat") == seat == self.state.priority_player
        if decision.kind == "semantic.choice":
            from .rules.cast_trigger_life_payment import CAST_TRIGGER_LIFE_PAYMENT_FIELD

            effect = saved.get("effect")
            return (isinstance(effect, Mapping) and CAST_TRIGGER_LIFE_PAYMENT_FIELD in effect
                    and decision.actors == [seat] and effect.get("player") == seat)
        if decision.kind == "state.legend":
            from .state_based_legend_choices import LEGEND_BATCH_OPERATION_ID

            selection = saved.get("selection")
            return (isinstance(selection, Mapping)
                    and selection.get("operation_id") == LEGEND_BATCH_OPERATION_ID)
        return decision.kind in {
            "combat.damage", "trigger.nominate", "trigger.order",
            "permanent.timestamp_order", "permanent.transform_opponent",
        }

    def concession_capability(self, principal: str, decision_id: str) -> Capability | None:
        """Issue a one-command grant outside the pending response catalog.

        The caller supplies the authenticated principal. Never derive the
        conceding seat from a delegated decision, or publish its context.
        """
        decision = self.state.pending_decision
        if (decision is None or decision.decision_id != decision_id
                or self.state.game_over or not self.state.started
                or decision.role != "pilot" or not decision.actors
                or (decision.kind != "priority" and (len(decision.actors) != 1 or decision.responses))
                or (decision.kind not in {"priority", "cleanup.discard", "choice.apnap"}
                    and not self.supports_pending_concession(decision, principal.removeprefix("pilot:")))):
            return None
        seat = principal.removeprefix("pilot:")
        player = self.state.players.get(seat)
        if (principal != self.pilot_principal(seat) or player is None
                or not player.in_game
                or (decision.kind == "priority" and (
                    (seat in decision.actors and decision.responses.get(seat, {}).get("action") != "pass")
                    or self.state.post_resolution_priority_version != 1
                ))):
            return None
        return Capability(
            token=self._new_token(self.state.capabilities, ()),
            decision_id=decision_id, principal=principal, role="pilot",
            actor=seat, allowed_actions=["concede_self"],
            created_revision=self.state.revision,
        )

    def capability_for(self, principal: str, *, actor: str | None = None) -> Capability | None:
        """Route projection and session commands to the same outstanding actor.

        A pilot answers their own seat before delegated seats, regardless of
        issuance order. An explicit actor never falls back to another seat.
        """
        delegated = None
        for grant in self.pending_capabilities():
            if grant.principal != principal:
                continue
            if actor is not None:
                if grant.actor == actor:
                    return grant
                continue
            if principal == f"pilot:{grant.actor}":
                return grant
            if delegated is None:
                delegated = grant
        return delegated

    def authorize(
        self,
        *,
        token: str,
        principal: str,
        action: str,
        payload: dict[str, Any],
    ) -> AuthorizedCommand:
        decision = self.state.pending_decision
        if decision is None:
            raise PermissionDenied("No decision is currently pending")
        capability = self.state.capabilities.get(token)
        if capability is None:
            raise PermissionDenied("Unknown capability token")
        if capability.consumed:
            raise PermissionDenied("Capability has already been consumed")
        if capability.decision_id != decision.decision_id:
            raise PermissionDenied("Capability belongs to an expired decision")
        if capability.principal != principal:
            raise PermissionDenied("Capability was not issued to this principal")
        if not self._capability_actor_is_live(capability):
            raise PermissionDenied("Pilot no longer has live authority for this actor")
        if (
            action == "concede" and capability.role == "pilot"
            and principal != self.pilot_principal(capability.actor or "")
        ):
            raise PermissionDenied("Only the authenticated pilot for a seat can concede that seat")
        if action not in capability.allowed_actions:
            raise PermissionDenied(
                f"Action {action!r} is outside capability scope {capability.allowed_actions}"
            )
        if "action" in payload and payload["action"] != action:
            raise PermissionDenied("Payload action does not match the authorized action")
        if capability.role == "pilot" and (
            principal != self.pilot_principal(capability.actor or "") or has_search_scope(decision)
        ):
            if not matches_search_seat(payload, capability.actor):
                raise PermissionDenied("Delegated response cannot redirect its acting or paying seat")
        if decision.kind == RESULT_CHOICE and not offered_search_choice(decision, capability.actor, payload):
            raise PermissionDenied("Choose an offered search replacement")
        if decision.kind == "mulligan.declare" or (
            decision.kind == "mulligan.bottom" and not decision.simultaneous
        ):
            from .opening_hand_model import OpeningOrder
            OpeningOrder.read(self.state).validate_declaration(self.state, decision, capability.actor)
        from .rules.secret_number_choices import is_secret_number_decision, parse_secret_number_response
        from .semantic_runtime.p2_tokens_counters_04_runtime import (
            extract_vault11_legal_refs,
            is_vault11_secret_vote_decision,
            parse_vault11_vote_response,
        )

        if is_secret_number_decision(decision):
            parse_secret_number_response(payload)
        if is_vault11_secret_vote_decision(decision):
            try:
                parse_vault11_vote_response(payload, legal_refs=extract_vault11_legal_refs(decision))
            except ValueError as exc:
                raise PermissionDenied(str(exc)) from exc
        if decision.kind == "priority" and len(decision.actors) > 1:
            from .turn_priority_owner import TurnPriorityDecisionOwner
            # A partial decline can otherwise survive a changed holder until
            # another pilot answers. Reject before consuming either grant.
            members = TurnPriorityDecisionOwner.current_priority_members(self.state, decision)
            if capability.actor not in members or capability.actor in decision.responses:
                raise PermissionDenied("Priority actor is no longer outstanding")
            if action not in self.team_actions(decision, capability.actor):
                raise PermissionDenied("Team action was not offered to this pilot")
            if not matches_search_seat(payload, capability.actor):
                raise PermissionDenied("Team priority cannot redirect the acting or paying seat")
            if any(answer["action"] != "pass" for answer in decision.responses.values()):
                raise PermissionDenied("Team priority action already selected")
            if action == "pass":
                TurnPriorityDecisionOwner.validate_team_pass(self.state, decision, capability.actor, payload)
        capability.consumed = True
        return AuthorizedCommand(capability, decision, action, payload)

    def record_response(self, command: AuthorizedCommand) -> None:
        actor_key = command.capability.actor or command.capability.principal
        command.decision.responses[actor_key] = {
            **command.payload,
            "action": command.action,
        }

    def decision_complete(self) -> bool:
        decision = self.state.pending_decision
        if decision is None:
            return False
        if decision.kind == "priority" and decision.role == "pilot" and len(decision.actors) > 1:
            if any(response.get("action") != "pass" for response in decision.responses.values()):
                return True
        expected = set(decision.actors)
        if decision.role != "pilot":
            # Non-pilot actors are usually the principal name itself.
            expected = {
                cap.actor or cap.principal
                for cap in self.state.capabilities.values()
                if cap.decision_id == decision.decision_id
            }
        return expected.issubset(decision.responses)

    def close_decision(self) -> DecisionGroup:
        decision = self.state.pending_decision
        if decision is None:
            raise RuntimeError("No pending decision")
        for capability in self.state.capabilities.values():
            if capability.decision_id == decision.decision_id:
                capability.consumed = True
        self.state.pending_decision = None
        return decision

    def reissue_pending(self) -> None:
        """Replace persisted capability metadata with fresh opaque tokens.

        Capability tokens are transport credentials, not authoritative game
        state. Checkpoints deliberately omit them and reissue only the still
        unanswered actors when a record is loaded or replayed.
        """
        decision = self.state.pending_decision
        self.state.capabilities = (
            self._decision_capabilities(
                decision, (actor for actor in decision.actors if actor not in decision.responses),
                occupied=self.state.capabilities,
            )
            if decision is not None
            else {}
        )

    def invalidate_current(self) -> None:
        decision = self.state.pending_decision
        if not decision:
            return
        for capability in self.state.capabilities.values():
            if capability.decision_id == decision.decision_id:
                capability.consumed = True
        self.state.pending_decision = None


def decision_context_for_capability(
    decision: DecisionGroup, capability: Capability,
) -> dict[str, Any]:
    """Project a priority response catalog to the participant's authority."""
    context = decision.payload_by_actor.get(capability.actor or capability.principal, {})
    if decision.kind != "priority":
        return context
    legal = context.get("legal") or {}
    if capability.allowed_actions == ["concede"]:
        return {"legal": {"actions": [
            action for action in legal.get("actions", ())
            if action.get("action") == "concede"
        ]}}
    if capability.allowed_actions != decision.allowed_actions:
        return {
            **context,
            "legal": {
                **legal,
                "actions": [
                    action for action in legal.get("actions", ())
                    if action.get("action") in capability.allowed_actions
                ],
            },
        }
    return context
