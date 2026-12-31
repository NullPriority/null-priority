from __future__ import annotations

from dataclasses import dataclass

from ..turn_skip_model import (
    TURN_SKIP_CAPABILITY, TURN_SKIP_OPERATION, ScheduleTurnSkipIntent, decode_resolving_turn_skip,
    UPKEEP_SKIP_BOUNDARIES, UPKEEP_SKIP_CAPABILITY, UPKEEP_SKIP_FIELD, TurnBoundary,
    TurnSkipScope, TurnSkipSpec, upkeep_skip_choice,
)
from .context import SemanticNodeError
from .intents import IntentPlan


def _skip_branch(item, player, turn_sequence, boundary):
    return {
        "op": TURN_SKIP_OPERATION, UPKEEP_SKIP_FIELD: 1, "player": player,
        "turn_sequence": turn_sequence, "stack": item.ref, "boundary": boundary.value,
    }


def _authorized_upkeep_copy(state, item, player):
    """A new copy controller does not alter the recorded upkeep participant."""
    parent = item.context.get("copied_from_stack")
    if type(parent) is not str or not parent.strip() or parent == item.ref:
        return False
    live = state.stack[-1]
    if (live.controller != item.controller or live.semantic_key != item.semantic_key
            or live.source_object_id != item.source_object_id or live.context.get("copied_from_stack") != parent):
        return False
    # A parent may already have been countered. Require the engine's exact
    # copy action in this upkeep, never a caller-supplied parent marker alone.
    for event in reversed(state.events):
        if event.turn_sequence != state.turn_sequence:
            break
        if event.code == "stack.copy" and event.details.get("copy_stack") == item.ref:
            return (event.actor == item.controller and event.active_player == player
                    and event.phase == "beginning" and event.step == "upkeep"
                    and event.details.get("source_stack") == parent)
    return False


def prepare_upkeep_skip(host, item, raw_effect, instruction_pointer):
    """Offer one scalar choice, then bind its recorded answer to this same occurrence."""
    from ..replacement.immutable import FrozenMap
    from ..rules.scheduled_turn_skip_shapes import is_closed_scheduled_turn_skip_program

    state = host.state
    program = host.semantics.get(item.semantic_key) if item.semantic_key else None
    player = item.context.get("player")
    if (program is None or program.trust_level != "trusted"
            or UPKEEP_SKIP_CAPABILITY not in program.capability_dependencies
            or not is_closed_scheduled_turn_skip_program(program)
            or not program.effects or UPKEEP_SKIP_FIELD not in program.effects[0]
            or item.kind != "triggered_ability" or item.targets or item.modes
            or not item.source_object_id or item.controller not in host.active_seats
            or not state.stack or state.stack[-1].ref != item.ref or state.stack[-1].stack_id != item.stack_id
            or item.context.get("currently_resolving") is not True
            or item.context.get("event") != "step.begin" or item.context.get("source_zone") != "battlefield"
            or (item.context.get("phase"), item.context.get("step")) != ("beginning", "upkeep")
            or (state.phase, state.step) != ("beginning", "upkeep")
            or type(player) is not str or player not in state.players or player != state.active_player
            or (player == item.controller and not _authorized_upkeep_copy(state, item, player))
            or type(instruction_pointer) is not int or type(raw_effect.get(UPKEEP_SKIP_FIELD)) is not int):
        raise SemanticNodeError("An upkeep skip requires the sealed resolving trigger and its active participant")

    if instruction_pointer == 0 and FrozenMap(raw_effect) == FrozenMap(upkeep_skip_choice()):
        if player not in host.active_seats:
            return None
        # The trigger is independent of subsequent changes to the permanent.
        return {
            "op": "choose_option", "player": player,
            "prompt": "Choose a step or phase to skip every time it occurs this turn.",
            "options": upkeep_skip_choice()["options"],
            "then_by_choice": {
                boundary.value: [_skip_branch(item, player, state.turn_sequence, boundary)]
                for boundary in UPKEEP_SKIP_BOUNDARIES
            },
        }

    # The scalar owner records the answer just before resuming. Check it against
    # the original stack identity so altered continuation branches cannot redirect it.
    answer = state.events[-1] if state.events else None
    if (instruction_pointer != 1 or player not in host.active_seats
            or type(raw_effect.get("turn_sequence")) is not int
            or answer is None or answer.code != "semantic.option.chosen"
            or answer.actor != player or answer.turn_sequence != state.turn_sequence
            or answer.details.get("stack") != item.ref
            or answer.details.get("choice") not in UPKEEP_SKIP_BOUNDARIES):
        raise SemanticNodeError("An upkeep skip requires the original player's recorded choice")
    boundary = TurnBoundary(answer.details["choice"])
    if raw_effect != _skip_branch(item, player, state.turn_sequence, boundary):
        raise SemanticNodeError("An upkeep skip cannot change its choice, player or turn")
    # This transient typed value never appears in a descriptor or a saved choice.
    return {"op": TURN_SKIP_OPERATION, "player": player,
            "spec": TurnSkipSpec(boundary, TurnSkipScope.ALL_OF_THIS_TURN)}


def require_upkeep_skip_resume(host, item, decision, continuation, handler):
    """Rebuild the authoritative scalar offer even if all saved branch markers were removed."""
    program = host.semantics.get(item.semantic_key) if item.semantic_key else None
    if program is None:
        return
    if (UPKEEP_SKIP_CAPABILITY not in program.capability_dependencies
            and not any(UPKEEP_SKIP_FIELD in effect for effect in program.effects)):
        return
    from ..replacement.immutable import immutable_fingerprint

    player = item.context.get("player")
    frame = continuation.semantic_frame
    if (handler.operation != "choose_option" or frame.instruction_pointer != 0
            or frame.pending_choice_id != decision.decision_id or frame.locals
            or tuple(decision.actors) != (player,) or tuple(decision.responses) != (player,)
            or continuation.remaining or len(program.effects) != 1):
        raise SemanticNodeError("Only the original upkeep participant may answer this choice")
    offer = prepare_upkeep_skip(host, item, program.effects[0], 0)
    if offer is None:
        raise SemanticNodeError("The upkeep participant has left the game")
    expected = handler.prepare(offer, host._semantic_choice_context(item, player, offer))
    if immutable_fingerprint(expected.continuation_effect) != immutable_fingerprint(continuation.effect):
        raise SemanticNodeError("The saved upkeep skip choices or branches changed")


@dataclass(frozen=True, slots=True)
class ScheduledTurnSkipHandler:
    operation: str = TURN_SKIP_OPERATION
    handler_id: str = "generic.scheduled-turn-skip.v1"
    schema_version: int = 1
    family: str = TURN_SKIP_CAPABILITY
    rule_references: tuple[str, ...] = ("500.11", "614.10", "614.10a", "616.1")
    capability_dependencies: tuple[str, ...] = (TURN_SKIP_CAPABILITY,)

    def lower(self, effect, context):
        if context.source is None:
            raise SemanticNodeError("Scheduled skip requires a resolving stack source")
        try:
            spec = effect.get("spec")
            if type(spec) is TurnSkipSpec:
                if (set(effect) != {"op", "player", "spec"} or effect["op"] != self.operation
                        or spec.scope is not TurnSkipScope.ALL_OF_THIS_TURN
                        or context.source.instruction_pointer != 1):
                    raise ValueError("Invalid resolved upkeep skip")
                context.query.require_active_seat(effect["player"])
            else:
                spec = decode_resolving_turn_skip(effect)
            actor = context.query.require_active_seat(context.actor)
            opponents = effect.get("players") == "opponents"
            players = (
                tuple(seat for seat in context.query.apnap_order if seat != actor)
                if opponents
                else (context.query.require_known_seat(effect["player"]),)
            )
            intent = ScheduleTurnSkipIntent(
                actor, tuple(seat for seat in players if seat in context.query.active_seats), spec,
                opponents=opponents,
            )
        except (TypeError, ValueError) as exc:
            raise SemanticNodeError(str(exc)) from exc
        return IntentPlan(operation=self.operation, handler_id=self.handler_id, intents=(intent,))
