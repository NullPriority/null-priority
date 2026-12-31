"""Priority-pass, automatic-choice, and loop-shortcut protocol helpers for Codex seats."""

from __future__ import annotations

from dataclasses import dataclass, field
import logging
from typing import Any, Callable, Iterable, Mapping, Sequence

from quorune.choice_forms import build_action_form, delegated_choice_fields
from quorune.loop_shortcut import LoopIntervention
from quorune.rules.action_proposals import action_offer_signature_facts
from quorune.runtime import GameActor, PilotPriorityWindow
from quorune.util import stable_json

from .codex_seat_framing import _Decision, _PilotFrame

_logger = logging.getLogger("server.codex_seat_runner")


def _forced_action(decision: _Decision) -> str | None:
    # A form can turn one action into many distinct commands. Let the model decide
    # those cases and leave native automatic-passing rules in the engine.
    if len(decision.actions) != 1:
        return None
    action, = decision.actions
    if (decision.kind == "mulligan.declare" and action["id"] == action["action"] == "keep"
            and not delegated_choice_fields(action, decision_kind=decision.kind, context=decision.context)):
        return action["id"]
    return None


def _idle_main_phase_pass(decision: _Decision, packet: Mapping[str, Any], seat: str) -> str | None:
    state = packet.get("state")
    if decision.kind != "priority" or not isinstance(state, Mapping) or state.get("stack") != []:
        return None
    if (decision.context.get("manual_main_priority") or decision.context.get("stack", []) != []
            or decision.context.get("counterable_spells") or decision.context.get("counterable_abilities")
            or state.get("assist_cast")):
        return None
    turn = state.get("turn")
    if (not isinstance(turn, Mapping) or turn.get("active") != seat
            or turn.get("phase") not in {"precombat_main", "postcombat_main"}):
        return None
    pass_offer = next((offer for offer in decision.actions if offer["id"] == offer["action"] == "pass"), None)
    if not pass_offer:
        return None
    pass_fields = delegated_choice_fields(pass_offer, decision_kind=decision.kind, context=decision.context)
    if not pass_fields <= {"yield", "pass_turn_sequence", "ignored_activation_ids"}:
        return None
    actions = [offer for offer in decision.actions if offer["action"] not in {"pass", "concede"}]
    # Auto-payment already presents reachable spells and paid abilities in the menu.
    # With only ordinary mana taps available, spare the AI a decision that can only float mana.
    if actions and all(offer["action"] == "activate" and offer.get("mana_ability") is True
                       and offer.get("cost_summary") == {"tap": 1}
                       and not offer.get("form")
                       and not delegated_choice_fields(offer, decision_kind="priority", context=decision.context)
                       for offer in actions):
        return pass_offer["id"]
    return None


# Ordered priority windows within one opposing turn. Draw always gets a
# fresh decision. Changes in combat or an extra phase break the sequence.
_STOP_WINDOWS = (
    ("beginning", "draw"), ("precombat_main", "main"), ("combat", "beginning_combat"),
    ("combat", "declare_attackers"), ("combat", "end_combat"), ("postcombat_main", "main"),
    ("ending", "end_step"),
)
_STOP_ORDER = tuple(phase if step == "main" else step for phase, step in _STOP_WINDOWS)


@dataclass(frozen=True, slots=True)
class _PassOption:
    window: PilotPriorityWindow
    step: int
    facts: str = field(repr=False)
    pass_index: int

    @property
    def stops(self) -> tuple[str, ...]:
        return _STOP_ORDER[self.step + 1:]

    def prompt(self) -> dict[str, Any] | None:
        if len(self.stops) < 2:
            return None  # The very next window would already be the stop.
        return {
            "action_index": self.pass_index,
            "stops": self.stops,
            "instruction": (
                'If waiting this opponent turn, use {"pass_until":"end_step"} in choices_json or an earlier '
                'listed stop before your planned play. Holds, stack, board and offer changes interrupt. '
                'Use {} for one pass if unsure.'
            ),
        }


def _pass_option(
    window: PilotPriorityWindow | None, packet: Mapping[str, Any], decision: _Decision,
    definitions: Mapping[str, Any], talk: Sequence[Mapping[str, str]],
) -> _PassOption | None:
    """Compare only authorized facts. Never substitute a matching offer ID for an unchanged position."""
    if window is None or decision.kind != "priority" or window.revision != decision.revision:
        return None
    seat = window.seat
    try:
        state = packet["state"]
        turn = state["turn"]
        ctx = decision.context
        phase, step = turn["phase"], turn["step"]
        position = _STOP_WINDOWS.index((phase, step))
        if (position == len(_STOP_ORDER) - 1 or packet["principal"] != f"pilot:{seat}"
                or state["rev"] != window.revision or packet["decision"]["sim"] != 0
                or type(turn["seq"]) is not int or turn["seq"] < 1
                or state["stack"] != [] or ctx["stack"] != [] or state.get("assist_cast")
                or turn["active"] == seat or turn["active"] not in state["players"]
                or turn["priority"] != seat or turn["fast_empty_priority"] is not True
                or ctx.get("manual_main_priority") or ctx.get("counterable_spells") or ctx.get("counterable_abilities")
                or state["combat"]["atk"] or state["combat"]["blk"]):
            return None
        sources = {row["id"] for row in state["players"][seat]["bf"]}
        pass_index = None
        count = 0
        for index, offer in enumerate(decision.actions):
            name = offer["action"]
            if name == "pass" and offer["id"] == "pass":
                expected = build_action_form(offer, decision_kind="priority", context=ctx)
                if expected is None or stable_json(offer["form"]) != stable_json(expected):
                    return None
                pass_index = index
            elif name == "concede" and offer["id"] == "concede":
                continue
            elif (name in {"activate", "cast"} and offer["kind"] == name and offer["seat"] == seat
                  and offer["expiry_revision"] == window.revision
                  and ((name == "activate" and offer["from"] == "battlefield"
                        and offer["source"] in sources and offer["ability"])
                       or (name == "cast" and offer["from"] == "hand"
                           and any(card["id"] == offer["card"] for card in state["players"][seat]["hand"])))):
                count += 1
            else:
                return None
        if pass_index is None or not 1 <= count <= 64:
            return None
        # Keep the complete projected board (including reverse attachments),
        # turn, combat, exact forms, target sets, resources and card definitions.
        board = {key: value for key, value in state.items() if key not in {"rev", "event", "turn"}}
        board["turn"] = {key: value for key, value in turn.items() if key not in {"phase", "step"}}
        context = {key: value for key, value in ctx.items() if key not in {"legal", "legal_actions"}}
        offers = [action_offer_signature_facts(row) for row in decision.actions]
        facts = stable_json([board, context, offers, definitions, talk])
        return _PassOption(window, position, facts, pass_index)
    except (KeyError, TypeError, ValueError, AttributeError):
        return None


@dataclass(frozen=True, slots=True)
class _PilotPass:
    option: _PassOption
    stop: str
    thread: str = field(repr=False)
    used: int
    generation: int

    def covers(self, current: _PassOption | None, frame: _PilotFrame | None) -> bool:
        return (
            current is not None and frame is not None
            and self.thread == frame.thread_id and self.generation == frame.generation
            and self.option.window.seat == current.window.seat
            and self.option.window.policy_epoch is current.window.policy_epoch
            and self.option.window.loop_version == current.window.loop_version
            and self.option.window.revision < current.window.revision
            and self.option.step < current.step and self.stop in current.stops
            and self.option.facts == current.facts
        )


def _automatic_choice(
    decision: _Decision, packet: Mapping[str, Any], seat: str, window: PilotPriorityWindow | None,
    previous: _PilotPass | None, option: _PassOption | None, frame: _PilotFrame | None,
) -> tuple[str | None, _PilotPass | None]:
    # A reserved main phase or stack window may still have no playable
    # response. Never treat mana, a special action or a choice as a forced pass.
    if (window is not None and decision.kind == "priority" and window.seat == seat
            and window.revision == decision.revision and packet.get("principal") == "pilot:" + seat
            and not packet["state"].get("assist_cast") and not decision.context.get("counterable_spells")
            and not decision.context.get("counterable_abilities")):
        actions = [a for a in decision.actions if a["action"] != "concede"]
        if len(actions) == 1 and actions[0]["action"] == actions[0]["id"] == "pass":
            expected = build_action_form(actions[0], decision_kind="priority", context=decision.context)
            if actions[0].get("form") == expected and not any(
                row.get("required") for row in (expected or {}).get("fields", ())
            ):
                return "pass", None
    if previous is not None:
        if option is not None and previous.covers(option, frame):
            return "pass", _PilotPass(option, previous.stop, previous.thread, previous.used, previous.generation)
        # Any interruption hands this decision back to the pilot.
        return None, None
    if window is not None:
        return _idle_main_phase_pass(decision, packet, seat), None
    return _forced_action(decision), None


def _shortcut_decision(shortcut: Mapping[str, Any], seat: str) -> _Decision | None:
    stage = shortcut["stage"]
    if stage == "offer" and seat == shortcut["proposer"]:
        count_field, maximum = "repeat_count", shortcut["max_repeats"]
        title, fallback = "Present a loop shortcut", "Continue playing normally"
        minimum, actions = 1, ("repeat", "cancel")
    elif (stage == "consent" and seat in shortcut["opponents"]
          and seat not in shortcut["responses"]):
        count_field, maximum = "pass_repeats", shortcut["repeat_count"]
        title, fallback = "Pass the agreed repeats, then hold", "Pass every proposed repeat"
        minimum, actions = 0, ("hold", "pass")
    else:
        return None
    combo = (
        "The demonstrated native action sequence adds the listed mana each repeat."
        if shortcut.get("kind") == "mana"
        else "The demonstrated native action sequence creates the listed tokens each repeat."
        if shortcut.get("kind") == "tokens"
        else "The demonstrated sequence places a +1/+1 counter and creates one token each repeat."
        if shortcut.get("kind") == "counter_tokens"
        else "The demonstrated sequence sacrifices and recasts the same public creature each repeat."
        if shortcut.get("kind") == "recast"
        else f"The target loses {shortcut['life_loss']} life and the proposer gains {shortcut['life_gain']} life each repeat."
        if shortcut.get("kind") == "life"
        else f"Seat {shortcut['target']} takes {shortcut['life_loss']} combat damage in each extra combat."
        if shortcut.get("kind") == "combat"
        else f"Seat {shortcut['target']} mills {shortcut['mill_count']} cards and loses {shortcut['life_loss']} life each repeat."
        if shortcut.get("kind") == "mill"
        else "Each repeat replaces the sacrificed creature and restores the mana. The targeted ability stays on the stack."
        if shortcut.get("kind") == "sacrifice_tokens"
        else f"Each repeat queues {shortcut['deferred_abilities']} abilities and deals "
             f"{shortcut['life_loss']} damage immediately. The queued abilities stay on the stack."
        if shortcut.get("deferred_abilities")
        else "Each repeat follows the listed actions and resolves the demonstrated effects."
    )
    fields = [{"name": count_field, "control": "number", "required": True,
               "minimum": minimum, "maximum": maximum}]
    if stage == "consent":
        fields += [
            {"name": "intervention_ref", "control": "text", "label": "Visible card or ability source reference"},
            {"name": "intervention_action_id", "control": "text", "label": "Exact offer ID if the source is ambiguous"},
            {"name": "intervention_window", "control": "select", "options": ["boundary", "next_repeat"],
             "label": "Use next_repeat for a response that depends on the next repeat putting an object on the stack"},
        ]
        windows = [step["window"] for step in shortcut.get("steps", []) if step.get("window")]
        if windows:
            fields.append({"name": "intervention_step", "control": "select", "options": windows,
                           "label": "Named priority window if you need to wait for a specific ability"})
    return _Decision(
        shortcut["revision"], shortcut["id"], "", "loop.shortcut",
        {
            "combo": combo, "mana_gain": shortcut.get("mana_gain"), "tokens": shortcut.get("tokens"),
            "proposer": shortcut["proposer"], "target": shortcut["target"],
            "repeats": maximum, "segments": shortcut.get("segments", []),
            "steps": shortcut.get("steps", []),
            "approve_interval": shortcut.get("interval_consent", False),
            "instruction": "Offer a repeat count, or continue using normal actions." if stage == "offer"
                           else "Hold only if you plan to use a legal action at that repeat boundary. "
                                "Send intervention_ref from your projected game and intervention_action_id if needed. "
                                "If you have no concrete action, pass.",
        },
        (
            {"id": actions[0], "action": actions[0], "label": title,
             "form": {"fields": fields}},
            {"id": actions[1], "action": actions[1], "label": fallback},
        ),
    )


async def _available_shortcut(actor: GameActor, seats: Iterable[str]) -> Mapping[str, Any] | None:
    get_shortcut = getattr(actor, "loop_shortcut", None)
    if get_shortcut is not None:
        for seat in seats:
            shortcut = await get_shortcut(f"pilot:{seat}")
            if shortcut is not None and shortcut["stage"] in {"offer", "consent", "executing"}:
                return shortcut
    return None


async def _shortcut_current(actor: GameActor, principal: str, decision: _Decision) -> bool:
    shortcut = await actor.loop_shortcut(principal)
    return (shortcut is not None and shortcut["id"] == decision.decision_id
            and _shortcut_decision(shortcut, principal.removeprefix("pilot:")) == decision)


async def _answer_shortcut(
    actor: GameActor, principal: str, decision: _Decision, action: str, choices: Mapping[str, Any],
    admission: dict[str, Callable[[], None]],
) -> None:
    response = {"id": decision.decision_id}
    if action == "cancel":
        response["cancel"] = True
    elif action == "repeat":
        response["repeat_count"] = choices.get("repeat_count")
        response["approve_interval"] = True
    elif action == "hold":
        response["pass_repeats"] = choices.get("pass_repeats")
        if choices.get("intervention_step") is not None:
            response["hold_step"] = choices["intervention_step"]
        else:
            response["hold_after"] = True
    else:
        response["pass_repeats"] = decision.context["repeats"]
    if action in {"hold", "pass"} and decision.context.get("approve_interval"):
        response["approve_interval"] = True
    try:
        if action == "hold":
            await actor.loop_shortcut(principal, response, intervention=LoopIntervention(
                choices.get("intervention_ref"), choices.get("intervention_action_id"),
                choices.get("intervention_window") == "next_repeat",
            ), **admission)
        else:
            await actor.loop_shortcut(principal, response, **admission)
    except ValueError:
        if await _shortcut_current(actor, principal, decision):
            await actor.fail_loop_ballot(principal, decision.decision_id, **admission)


async def _open_proven_loop(
    actor: GameActor, shortcut: Mapping[str, Any], admission: dict[str, Callable[[], None]],
) -> None:
    # Present a proven sequence without asking the proposer to
    # choose between the shortcut and replaying the same moves.
    try:
        proposer = f"pilot:{shortcut['proposer']}"
        targets = shortcut.get("eligible_targets", [])
        original = shortcut["target"]
        preferred = shortcut.get("prepared_targets")
        ordered = (
            preferred if isinstance(preferred, list) and len(preferred) == len(targets)
            and set(preferred) == set(targets)
            else [original, *(target for target in targets if target != original)]
        )
        if len(targets) > 1 and original in targets:
            try:
                submitted = await actor.loop_shortcut(proposer, {"id": shortcut["id"], "targets": ordered}, **admission)
            except ValueError:
                submitted = await actor.loop_shortcut(proposer, {
                    "id": shortcut["id"], "repeat_count": shortcut["max_repeats"],
                }, **admission)
        else:
            submitted = await actor.loop_shortcut(proposer, {
                "id": shortcut["id"], "repeat_count": shortcut["max_repeats"],
            }, **admission)
    except ValueError:
        pass  # A normal move can retire the offer concurrently.
    else:
        _logger.debug(
            "Codex opened loop shortcut revision=%d repeats=%d",
            shortcut["revision"], (submitted or shortcut).get("repeat_count"),
        )
