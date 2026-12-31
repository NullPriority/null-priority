"""Authenticated placements on a resolving clash trigger."""
from ..errors import GameRuleError
from ..replacement.immutable import FrozenMap, immutable_fingerprint, thaw_value
from ..rules.clash import (
    ClashRound, clash_opponents, clash_runtime_dependencies, declared_clash_defender,
    validate_defender_clash, validate_entry_clash,
)
from ..semantic_choices.clash import _reveal_details, commit_clash
from .model import SelectionContinuation, SelectionContract, SelectionModelError, decode_selection_continuation


OPERATION = "selection.nontarget.defending_player_clash.v1"
OPPONENT = "selection.nontarget.clash_opponent.v1"
ENTRY_PLACEMENT = "selection.nontarget.entry_clash_placement.v1"
CLASH_OPERATIONS = (OPERATION, OPPONENT, ENTRY_PLACEMENT)


def _trigger(host, effect, resume, *, entry):
    """Recheck the exact instruction and its unexecuted tail at every suspension."""
    item = host.state.stack[-1] if host.state.stack else None
    if (item is None or item.ref != resume.get("stack_ref") or item.targets
            or item.context.get("currently_resolving") is not True
            or resume["semantic_frame"]["instruction_pointer"] != 0):
        raise GameRuleError("Missing resolving clash trigger")
    host._validate_semantic_frame(resume["semantic_frame"], item)
    program = host.semantics.get(item.semantic_key)
    event = "permanent.enter.self" if entry else "creature.attacks"
    if (program is None or program.event != event or item.context.get("event") != event.removesuffix(".self")
            or not host.semantic_program_is_current_trusted(program)):
        raise GameRuleError("Clash requires the original trusted trigger")
    try:
        if not clash_runtime_dependencies(program):
            raise ValueError("Missing clash dependencies")
        if immutable_fingerprint(resume["effects"]) != immutable_fingerprint(program.effects[1:]):
            raise ValueError("Clash continuation changed")
        if entry:
            if (item.kind not in {"triggered_ability", "triggered_ability_copy"}
                    or not item.source_object_id or not item.context.get("source_logical_object_id")):
                raise ValueError("Missing the entering permanent's incarnation")
            validate_entry_clash(effect, actor=item.controller)
        else:
            validate_defender_clash(effect, actor=item.controller, defender=declared_clash_defender(item))
    except (KeyError, ValueError, TypeError) as exc:
        raise GameRuleError("Clash lost its original trigger or instructions") from exc
    return item


def begin_entry_clash(host, effect, resume):
    item = _trigger(host, effect, resume, entry=True)
    seats = clash_opponents(host, item.controller)
    if not seats:
        # No legal pair. Do not turn an impossible opponent choice into a solo win.
        host._continue_resolution(stack_ref=item.ref, effects=[], destination=resume["destination"],
                                  note=resume["note"], instruction_pointer=2)
        return
    _offer(host, item, item.controller, OPPONENT,
           {"effect": effect, "resume": resume, "opponents": list(seats)},
           {"prompt": "Choose an opponent to clash with.", "options": list(seats), "count": 1})


def _advance(host, item, current, effect, resume):
    seat = current.chooser
    if seat is None:
        outcome = commit_clash(host, current)
        # The trusted tail is empty for an attack. An entry may run it exactly once.
        remaining = resume["effects"] if outcome.winner == item.controller else []
        host._continue_resolution(
            stack_ref=item.ref, effects=remaining, destination=resume["destination"],
            note=resume["note"], instruction_pointer=resume["semantic_frame"]["instruction_pointer"] + 1,
        )
        return
    operation = ENTRY_PLACEMENT if "entry_clash" in effect else OPERATION
    _offer(host, item, seat, operation, {"effect": effect, "resume": resume, "round": current.checkpoint()}, {
        "prompt": "Leave your revealed card on top or put it on the bottom.",
        "options": ["top", "bottom"], "count": 1,
        "revealed": _reveal_details(current)["cards"],
        "prior_public_choices": {player: "bottom" if bottom else "top"
                                 for player, bottom in current.placements},
    })


def _offer(host, item, seat, operation, payload, prompt):
    selection = SelectionContinuation(
        contract=SelectionContract.NONTARGET_CHOICE, operation_id=operation, actor=seat,
        state_revision=host.state.revision, stack_ref=item.ref, source_ref=host._stack_source_ref(item),
        visibility="actor_private", payload=FrozenMap(payload),
    )
    host.permissions.issue(
        kind="choice.apnap", role="pilot", actors=[seat], allowed_actions=["choose"],
        payload_by_actor={seat: prompt},
        continuation={"selection": selection.to_dict()},
    )


def begin_defender_clash(host, effect, resume):
    item = _trigger(host, effect, resume, entry=False)
    current = ClashRound.with_defender(host, item.controller, declared_clash_defender(item))
    _reveal(host, item, current, effect, resume)


def _reveal(host, item, current, effect, resume):
    if current.revealed:
        summary = ", ".join(f"{r.player} revealed {r.name} ({r.mana_value:g})" for r in current.revealed)
        host._log(current.actor, "clash.preview", summary + ".",
                  _reveal_details(current), changed_players=current.participants)
    _advance(host, item, current, effect, resume)


def _answer(selection, item, decision, host, seat):
    if (tuple(decision.actors) != (seat,) or selection.actor != seat or selection.stack_ref != item.ref
            or selection.source_ref != host._stack_source_ref(item)
            or selection.state_revision != decision.created_revision
            or selection.visibility != "actor_private" or set(decision.responses) != {seat}):
        raise GameRuleError("Stale clash decision")
    response = decision.responses[seat]
    cards = response.get("cards")
    if (set(response) - {"action", "action_id", "cards"} or response["action"] != "choose"
            or response.get("action_id", "choose") != "choose"
            or type(cards) is not list or len(cards) != 1 or type(cards[0]) is not str):
        raise GameRuleError("Expected exactly one clash choice")
    return cards[0]


def complete_clash_placement(host, decision, operation=OPERATION):
    try:
        selection = decode_selection_continuation(
            decision.continuation, expected_contract=SelectionContract.NONTARGET_CHOICE,
            expected_operation_id=operation,
        )
        data = thaw_value(selection.payload)
        effect, resume = data["effect"], data["resume"]
        item = _trigger(host, effect, resume, entry=operation != OPERATION)
        if operation == OPPONENT:
            choice = _answer(selection, item, decision, host, item.controller)
            seats = clash_opponents(host, item.controller)
            if tuple(data["opponents"]) != seats or choice not in seats:
                raise GameRuleError("Choose a currently eligible opponent")
            current = ClashRound.begin(host, item.controller, choice)
        else:
            if operation == ENTRY_PLACEMENT:
                opponent, = (seat for seat in data["round"]["participants"] if seat != item.controller)
                fresh = ClashRound.begin(host, item.controller, opponent)
            else:
                fresh = ClashRound.with_defender(host, item.controller, declared_clash_defender(item))
            current = fresh.resume(data["round"])
            seat = current.chooser
            choice = _answer(selection, item, decision, host, seat)
            if choice not in ("top", "bottom"):
                raise GameRuleError("Choose exactly top or bottom")
            current = current.decide(seat, choice == "bottom")
    except (SelectionModelError, KeyError, TypeError, ValueError) as exc:
        raise GameRuleError("Invalid clash choice") from exc
    if operation == OPPONENT:
        _reveal(host, item, current, effect, resume)
    else:
        _advance(host, item, current, effect, resume)
