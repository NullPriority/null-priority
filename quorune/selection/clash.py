"""Authenticated placements on a resolving clash trigger."""
from ..errors import GameRuleError
from ..replacement.immutable import FrozenMap, thaw_value
from ..rules.clash import (
    ClashRound, clash_runtime_dependencies, declared_clash_defender, validate_defender_clash,
)
from ..semantic_choices.clash import _reveal_details, commit_clash
from .model import SelectionContinuation, SelectionContract, SelectionModelError, decode_selection_continuation


OPERATION = "selection.nontarget.defending_player_clash.v1"


def _round(host, effect, resume):
    item = host.state.stack[-1] if host.state.stack else None
    if (item is None or item.ref != resume.get("stack_ref") or item.targets
            or item.context.get("currently_resolving") is not True or resume.get("effects")
            or resume["semantic_frame"]["instruction_pointer"] != 0):
        raise GameRuleError("Missing resolving clash trigger")
    host._validate_semantic_frame(resume["semantic_frame"], item)
    program = host.semantics.get(item.semantic_key)
    if (program is None or program.event != "creature.attacks"
            or not host.semantic_program_is_current_trusted(program)):
        raise GameRuleError("Clash requires the trusted attack program")
    try:
        if not clash_runtime_dependencies(program):
            raise ValueError("Missing clash dependencies")
        defender = declared_clash_defender(item)
        validate_defender_clash(effect, actor=item.controller, defender=defender)
    except (KeyError, ValueError, TypeError) as exc:
        raise GameRuleError("Clash lost its declared defending player or program") from exc
    return item, ClashRound.with_defender(host, item.controller, defender)


def _advance(host, item, current, effect, resume):
    seat = current.chooser
    if seat is None:
        commit_clash(host, current)
        host._continue_resolution(
            stack_ref=item.ref, effects=resume["effects"], destination=resume["destination"],
            note=resume["note"], instruction_pointer=resume["semantic_frame"]["instruction_pointer"] + 1,
        )
        return
    selection = SelectionContinuation(
        contract=SelectionContract.NONTARGET_CHOICE, operation_id=OPERATION, actor=seat,
        state_revision=host.state.revision, stack_ref=item.ref, source_ref=host._stack_source_ref(item),
        visibility="actor_private", payload=FrozenMap({
            "effect": effect, "resume": resume, "round": current.checkpoint(),
        }),
    )
    host.permissions.issue(
        kind="choice.apnap", role="pilot", actors=[seat], allowed_actions=["choose"],
        payload_by_actor={seat: {
            "prompt": "Leave your revealed card on top or put it on the bottom.",
            "options": ["top", "bottom"], "count": 1,
            "revealed": _reveal_details(current)["cards"],
            "prior_public_choices": {player: "bottom" if bottom else "top"
                                     for player, bottom in current.placements},
        }},
        continuation={"selection": selection.to_dict()},
    )


def begin_defender_clash(host, effect, resume):
    item, current = _round(host, effect, resume)
    if current.revealed:
        summary = ", ".join(f"{r.player} revealed {r.name} ({r.mana_value:g})" for r in current.revealed)
        host._log(current.actor, "clash.preview", summary + ".",
                  _reveal_details(current), changed_players=current.participants)
    _advance(host, item, current, effect, resume)


def complete_clash_placement(host, decision):
    try:
        selection = decode_selection_continuation(
            decision.continuation, expected_contract=SelectionContract.NONTARGET_CHOICE,
            expected_operation_id=OPERATION,
        )
        data = thaw_value(selection.payload)
        item, fresh = _round(host, data["effect"], data["resume"])
        current = fresh.resume(data["round"])
        seat = current.chooser
        if (tuple(decision.actors) != (seat,) or selection.actor != seat or selection.stack_ref != item.ref
                or selection.source_ref != host._stack_source_ref(item)
                or selection.state_revision != decision.created_revision
                or selection.visibility != "actor_private" or set(decision.responses) != {seat}):
            raise GameRuleError("Stale clash placement")
        response = decision.responses[seat]
        if (set(response) - {"action", "action_id", "cards"} or response["action"] != "choose"
                or response.get("action_id", "choose") != "choose"
                or response["cards"] not in (["top"], ["bottom"])):
            raise GameRuleError("Choose exactly top or bottom")
        next_round = current.decide(seat, response["cards"] == ["bottom"])
    except (SelectionModelError, KeyError, TypeError, ValueError) as exc:
        raise GameRuleError("Invalid clash placement") from exc
    _advance(host, item, next_round, data["effect"], data["resume"])
