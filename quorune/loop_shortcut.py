from __future__ import annotations

from contextlib import nullcontext
from copy import deepcopy
from dataclasses import dataclass, field, fields, replace
from functools import partial
from itertools import chain
import logging
from typing import TYPE_CHECKING, Any, Callable, Iterator, Mapping, Sequence
from uuid import uuid4

from .card_overrides.shortcuts import find_ballista_roles, match_ballista_roles
from .characteristic_read_frames import pinned_oracle_program_reads
from .loop_blink_outcome import BLINK_CYCLE_EVENTS, public_blink_cycle_outcome, untap_return_trigger_boundary
from .loop_deferred_damage import DeferredDamage, deferred_damage_outcome
from .loop_entry_ping import EntryPing, observed_entry_ping
from .loop_draw_outcome import (
    DRAW_CYCLE_EVENTS, DrawCycleOutcome, public_draw_prefix_matches, public_draw_receipt, verify_draw_repeat,
)
from .loop_paid_mana_copy import (
    COPY_MANA_EVENTS, PaidManaCopy, paid_mana_copy_pass_bounds, public_paid_mana_copy, witnessed_paid_mana_copy,
)
from .loop_bounce_recast import (
    BOUNCE_RECAST_EVENTS, BounceRecast, bounce_recast_pass_bounds, verify_bounce_recast, witnessed_bounce_recast,
)
from .loop_linked_spell import LinkedSpellCycle, observed_linked_spell_cycle, replay_linked_spell_cycle
from .loop_sacrifice_tokens import (
    SacrificeTokenReceipt, current_sacrifice_token_witness, observed_sacrifice_token_cycle, replay_sacrifice_token_repeat,
)
from .loop_combat_outcome import COMBAT_CYCLE_EVENTS, CombatCycleOutcome, public_combat_cycle_outcome
from .loop_mill_outcome import (
    MILL_CYCLE_EVENTS, MillCycleOutcome, mill_choice_boundary, public_mill_cycle_outcome, public_mill_receipt,
)
from .loop_counter_token_outcome import COUNTER_TOKEN_EVENTS, CounterTokenOutcome, public_counter_token_outcome
from .loop_recharge_outcome import (
    RECHARGE_CYCLE_EVENTS, RechargeCycleOutcome, public_recharge_receipt, verify_recharge_cycle,
)
from .loop_recast_outcome import RECAST_CYCLE_EVENTS, public_recast_cycle_outcome
from .loop_extra_turn_copy import (
    EXTRA_TURN_COPY_EVENTS, ExtraTurnCopy, extra_turn_copy_pass_bounds, verify_extra_turn_copy, witnessed_extra_turn_copy,
)
from .loop_known_top_turn import (
    KNOWN_TOP_TURN_EVENTS, KnownTopTurn, known_top_turn_draw_ready, verify_known_top_turn, witnessed_known_top_turn,
)
from .loop_life_outcome import (
    LIFE_CYCLE_EVENTS, LifeCycleOutcome, public_life_cycle_outcome, public_life_receipt,
)
from .loop_token_spell_copy import (
    TOKEN_SPELL_COPY_EVENTS, TokenSpellCopy, public_token_spell_copy, token_spell_copy_boundary,
    token_spell_copy_pass_bounds, token_spell_copy_retarget_open, token_spell_copy_specimen, verify_token_spell_copy,
)
from .loop_token_outcome import TOKEN_CYCLE_EVENTS, TokenCycleOutcome, token_cycle_outcome
from .loop_transcript import collect_transcript, matching_suffix_sizes
from .loop_trigger_order import (
    PublicTriggerBatchOrder, TriggerIdentity, ordered_trigger_boundary, pending_trigger_target_boundary, public_trigger_catalog,
    rebind_public_batch_order, rebind_trigger_order, trigger_role_display_ref, trigger_role_source,
    witnessed_public_batch_order, witnessed_trigger_order,
)
from .card_programs.binding import deck_component_binding_snapshot
from .errors import GameRuleError
from .mana import MANA_COLORS, ManaPlanError
from .permissions import CapabilityManager, PermissionDenied, current_turn_controller, decision_context_for_capability
from .rules.evidence import _capability_validation_snapshot
from .shortcut_priority import (
    GRAVEYARD_SPELL, ObservedPriorityScope, ShortcutPriorityScope, WitnessedAnnouncementPass, WitnessedPassRound,
    observed_repeat_rollback, observed_stack_targets, priority_order_from,
)

if TYPE_CHECKING:
    from .loop_native_forecast import NativeLoopForecast
    from .model import Event, GameState
    from .session import CommanderSession
    from .turn_priority_model import PriorityWindowHolds


_COUNTER = "+1/+1"
_MAX_REPEATS = 40
_MAX_PLAN_REPEATS = 200
_MIN_COMPILED_REPEATS = 8
_LOG = logging.getLogger(__name__)
_ALLOWED_EVENTS = {
    "decision.response", "priority.pass", "stack.activate", "stack.resolve",
    "stack.trigger", "effect.damage", "counter.add", "counter.remove",
    "zone.move", "replacement.apply", "counter.removed",
}
_VOLATILE_OFFER_FIELDS = {"expiry_revision", "proposal_fingerprint"}
_MANA_EVENTS = {
    "priority.pass", "stack.activate", "stack.resolve", "counter.add",
    "replacement.apply", "mana.ability", "mana.triggered", "permanent.tap", "permanent.untap",
}
_CYCLE_JOURNAL_FIELDS = {
    "action_opportunities", "capabilities", "events", "event_sequence", "opportunity_sequence", "pending_decision",
    "priority_epoch", "ref_counters", "revision",
}


@dataclass(frozen=True, slots=True)
class _Pattern:
    turn: int
    proposer: str
    target: str
    ballista: str
    feeder: str
    mikaeus: str
    ping_action: str
    sacrifice_action: str
    target_group: str

    def key(self) -> tuple[int, str, str, str, str]:
        return self.turn, self.proposer, self.target, self.ballista, self.feeder


def _at_boundary(card_db, state: GameState, pattern: _Pattern) -> bool:
    if state.game_over or state.turn_sequence != pattern.turn:
        return False
    if state.pending_decision is None or state.pending_decision.kind != "priority":
        return False
    if state.priority_player != pattern.proposer:
        return False
    if any(current_turn_controller(state, seat) for seat in state.active_seats()):
        return False
    if pattern.target not in state.active_seats():
        return False
    if not match_ballista_roles(card_db, state, pattern.proposer, (pattern.ballista, pattern.feeder, pattern.mikaeus)):
        return False
    ballista = state.cards[pattern.ballista]
    return (ballista.owner == pattern.proposer and not ballista.attachments
            and ballista.counters == {_COUNTER: 1})


def _repeated_action_pairs(
    decisions: list[dict[str, Any]], state: GameState, seat: str, *, max_actions: int,
) -> Iterator[tuple[tuple[Mapping[str, Any], ...], tuple[Mapping[str, Any], ...]]]:
    """Find candidate pairs of consecutive ordered actions and choices."""
    recent = []
    for row in reversed(decisions[-90:]):
        if not row.get("accepted"):
            continue
        if (row["turn"], row["phase"], row["step"]) != (state.turn_sequence, state.phase, state.step):
            break
        if row["action"] == "pass":
            continue
        if row["actor"] != seat or not row["action_id"] or row["action"] in {"undo_mana", "concede"}:
            break
        recent.append(row)
        if len(recent) == 2 * max_actions:
            break
    catalog = public_trigger_catalog(state, seat, copy_roles=True) if any(
        row.get("kind") == "trigger.order" for row in recent
    ) else {}
    signatures = []
    for row in recent:
        if row.get("kind") == "trigger.order":
            choices = witnessed_trigger_order(row, catalog)
            if choices is None:
                break
        else:
            choices = _demonstrated_payload(row["payload"])
        signatures.append((row.get("kind"), row["action"], row["action_id"], choices))
    for size in matching_suffix_sizes(tuple(reversed(signatures))):
        yield tuple(reversed(recent[size:2 * size])), tuple(reversed(recent[:size]))


def _repeated_action_suffix(
    decisions: list[dict[str, Any]], state: GameState, seat: str, *, max_actions: int = 8,
) -> tuple[Mapping[str, Any], ...]:
    return next(_repeated_action_pairs(decisions, state, seat, max_actions=max_actions), ((), ()))[1]


def _stable_offer(offer: Mapping[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in offer.items() if key not in _VOLATILE_OFFER_FIELDS}


def _demonstrated_payload(payload: Mapping[str, Any]) -> dict[str, Any]:
    # A cycle can add new legal targets without changing the target that was
    # actually chosen. Ignore the offer's candidate inventory for detection
    # only. Submission still uses native offers and the exact chosen refs.
    def without_candidates(value: Any) -> Any:
        if isinstance(value, Mapping):
            return {key: without_candidates(child) for key, child in value.items() if key != "legal_refs"}
        if isinstance(value, list):
            return [without_candidates(child) for child in value]
        return value

    return {key: without_candidates(value) if key in {"target_schema", "cost_summary", "choice_schema", "cost_options"} else value
            for key, value in _stable_offer(payload).items()}


@dataclass(frozen=True, slots=True)
class _ObservedStep:
    seat: str
    action_id: str
    offer: Mapping[str, Any]
    choices: Mapping[str, Any]
    kind: str = "priority"
    trigger_order: tuple[TriggerIdentity, ...] = ()
    combat_step: str | None = None
    batch_order: PublicTriggerBatchOrder | None = None
    turn_clock: tuple[int, str, str] | None = None
    automatic: bool = False

    def matches_clock(self, state: GameState, initial_turn: int) -> bool:
        actual = (state.turn_sequence - initial_turn, state.phase, state.step)
        if self.turn_clock is not None:
            return actual == self.turn_clock
        return self.combat_step is None or actual == (0, "combat", self.combat_step)


@dataclass(frozen=True, slots=True)
class LoopIntervention:
    source_ref: str | None
    action_id: str | None
    next_repeat: bool = False


@dataclass(frozen=True, slots=True)
class _ManaCycle:
    turn: int
    proposer: str
    steps: tuple[_ObservedStep, ...]
    gain: tuple[tuple[str, int], ...] = ()
    paid_copy: PaidManaCopy | None = None

    def key(self) -> tuple[Any, ...]:
        return self.turn, self.proposer, "mana", tuple(step.action_id for step in self.steps), self.paid_copy


@dataclass(frozen=True, slots=True)
class _TokenCycle:
    turn: int
    proposer: str
    steps: tuple[_ObservedStep, ...]
    outcome: TokenCycleOutcome | None = None

    @property
    def ping(self) -> EntryPing | None:
        return self.outcome.ping if self.outcome is not None else None

    def key(self) -> tuple[Any, ...]:
        return self.turn, self.proposer, "tokens", tuple(step.action_id for step in self.steps)


@dataclass(frozen=True, slots=True)
class _RecastCycle:
    turn: int
    proposer: str
    steps: tuple[_ObservedStep, ...]
    object_id: str
    card_name: str
    outcome: str | None = None

    def key(self) -> tuple[Any, ...]:
        return self.turn, self.proposer, "recast", tuple(step.action_id for step in self.steps)


@dataclass(frozen=True, slots=True)
class _BounceCycle:
    turn: int
    proposer: str
    steps: tuple[_ObservedStep, ...]
    outcome: BounceRecast

    @property
    def gain(self) -> tuple[tuple[str, int], ...]:
        return self.outcome.gain

    def key(self) -> tuple[Any, ...]:
        return self.turn, self.proposer, "bounce-recast", self.outcome


@dataclass(frozen=True, slots=True)
class _LifeCycle:
    turn: int
    proposer: str
    steps: tuple[_ObservedStep, ...]
    target: str
    trigger_witness: tuple[tuple[str, str], ...]
    outcome: LifeCycleOutcome | None = None

    @property
    def starts_at_choice(self) -> bool:
        return self.steps[0].kind == "semantic.target"

    def key(self) -> tuple[Any, ...]:
        return self.turn, self.proposer, "life", self.target, self.trigger_witness


@dataclass(frozen=True, slots=True)
class _TokenSpellCopyCycle:
    turn: int
    proposer: str
    steps: tuple[_ObservedStep, ...]
    outcome: TokenSpellCopy

    def key(self) -> tuple[Any, ...]:
        return self.turn, self.proposer, "token-spell-copy", self.outcome


@dataclass(frozen=True, slots=True)
class _ExtraTurnCopyCycle:
    turn: int
    proposer: str
    steps: tuple[_ObservedStep, ...]
    outcome: ExtraTurnCopy

    def key(self) -> tuple[Any, ...]:
        return self.turn, self.proposer, "extra-turn-copy", self.outcome


@dataclass(frozen=True, slots=True)
class _KnownTopTurnCycle:
    turn: int
    proposer: str
    steps: tuple[_ObservedStep, ...]
    outcome: KnownTopTurn

    def key(self) -> tuple[Any, ...]:
        return self.proposer, "known-top-turn", self.outcome


@dataclass(frozen=True, slots=True)
class _DrawCycle:
    turn: int
    proposer: str
    steps: tuple[_ObservedStep, ...]
    outcome: DrawCycleOutcome

    def key(self) -> tuple[Any, ...]:
        return self.turn, self.proposer, "draw-damage", self.outcome


@dataclass(frozen=True, slots=True)
class _RechargeCycle:
    turn: int
    proposer: str
    steps: tuple[_ObservedStep, ...]
    outcome: RechargeCycleOutcome

    def key(self) -> tuple[Any, ...]:
        return self.turn, self.proposer, "counter-recharge", self.outcome


@dataclass(frozen=True, slots=True)
class _BlinkCycle:
    turn: int
    proposer: str
    steps: tuple[_ObservedStep, ...]
    object_id: str
    gain: tuple[tuple[str, int], ...] = ()
    outcome: tuple[str, tuple[str, ...]] | None = None
    ping: EntryPing | None = None

    def key(self) -> tuple[Any, ...]:
        return self.turn, self.proposer, "blink", self.object_id, tuple(step.action_id for step in self.steps)


@dataclass(frozen=True, slots=True)
class _CounterTokenCycle:
    turn: int
    proposer: str
    steps: tuple[_ObservedStep, ...]
    object_id: str
    trigger_witness: tuple[tuple[str, str], ...]
    outcome: CounterTokenOutcome | None = None

    def key(self) -> tuple[Any, ...]:
        return self.turn, self.proposer, "counter-tokens", self.object_id, self.trigger_witness


@dataclass(frozen=True, slots=True)
class _CombatCycle:
    turn: int
    proposer: str
    steps: tuple[_ObservedStep, ...]
    outcome: CombatCycleOutcome | None = None

    def key(self) -> tuple[Any, ...]:
        attack = next(step for step in self.steps if step.kind == "combat.attackers")
        return self.turn, self.proposer, "combat", tuple(sorted(attack.choices["attackers"].items())), tuple(
            step.action_id for step in self.steps if step.offer["action"] == "activate"
        )


@dataclass(frozen=True, slots=True)
class _MillCycle:
    turn: int
    proposer: str
    steps: tuple[_ObservedStep, ...]
    outcome: MillCycleOutcome

    def key(self) -> tuple[Any, ...]:
        return self.turn, self.proposer, "mill", self.outcome.target, self.outcome.drain, self.outcome.mill

    @property
    def starts_at_choice(self) -> bool:
        return self.steps[0].kind == "semantic.choice"


@dataclass(frozen=True, slots=True)
class _SacrificeTokenCycle:
    turn: int
    proposer: str
    witness: SacrificeTokenReceipt

    def key(self) -> tuple[Any, ...]:
        return self.turn, "sacrifice-token", self.witness.plan


@dataclass(frozen=True, slots=True)
class _LinkedSpellCycle:
    turn: int
    proposer: str
    plan: LinkedSpellCycle

    @property
    def gain(self) -> tuple[tuple[str, int], ...]:
        return self.plan.total_gain()

    def key(self) -> tuple[Any, ...]:
        return self.turn, "linked-copy", self.plan


@dataclass(frozen=True, slots=True)
class _DeferredDamageCycle:
    turn: int
    proposer: str
    steps: tuple[_ObservedStep, ...]
    target: str
    outcome: DeferredDamage | None = None

    def key(self) -> tuple[Any, ...]:
        return self.turn, "deferred-damage", self.proposer, self.target, self.steps


_ObservedCycle = (
    _ManaCycle | _TokenCycle | _RecastCycle | _LifeCycle | _BlinkCycle | _CounterTokenCycle | _CombatCycle | _MillCycle
    | _KnownTopTurnCycle
    | _TokenSpellCopyCycle
    | _ExtraTurnCopyCycle
    | _BounceCycle
    | _DrawCycle
    | _RechargeCycle
    | _SacrificeTokenCycle | _LinkedSpellCycle | _DeferredDamageCycle
)

_COMBAT_WINDOWS = {"beginning_combat": "before-attacks", "declare_blockers": "before-damage"}


def _observed_life_cycle(session: CommanderSession, seat: str) -> _LifeCycle | None:
    state = session.state
    if pending_trigger_target_boundary(state, seat):
        return _observed_life_target_choice(session, seat)
    if len(state.stack) != 1 or state.stack[0].kind != "triggered_ability":
        return None
    item = state.stack[0]
    if len(item.targets) != 1 or item.targets[0] not in state.active_seats() or item.targets[0] == seat:
        return None
    witness = _target_trigger_rotation(session, seat)
    return _LifeCycle(state.turn_sequence, seat, witness[0], item.targets[0], witness[1]) if witness else None


def _observed_life_target_choice(session: CommanderSession, seat: str) -> _LifeCycle | None:
    state = session.state
    item = state.stack[0]
    recent = [row for row in session.decisions[-90:] if row.get("accepted")]
    choices = [index for index, row in enumerate(recent) if row["kind"] == "semantic.target"]
    if len(choices) < 2:
        return None
    previous, current = choices[-2:]
    rows = (recent[previous], recent[current])
    if (any(row["actor"] != seat or row["action_id"] != "choose" for row in rows)
            or any((row["turn"], row["phase"], row["step"]) != (state.turn_sequence, state.phase, state.step)
                   or row["principal"] != f"pilot:{row['actor']}" for row in recent[previous:])
            or any(row["kind"] != "priority" or row["action_id"] != "pass"
                   for row in (*recent[previous + 1:current], *recent[current + 1:]))):
        return None
    prior, choice = (_observed_step(row, seat) for row in rows)
    if (choice is None or prior is None or _target_rotation_signature(prior) != _target_rotation_signature(choice)):
        return None
    targets = observed_stack_targets(choice.choices.get("targets"))
    if not targets or len(targets) != 1 or targets[0] == seat or targets[0] not in state.active_seats():
        return None
    target, = targets
    moves = tuple(row["decision_context"].get("stack") for row in rows)
    if any(not isinstance(ref, str) or not ref for ref in moves):
        return None
    events = state.events[-100:]
    ids = [row["decision_id"] for row in rows]
    anchors = [index for index, event in enumerate(events) if event.code == "decision.response"
               and event.actor == seat and event.details.get("decision") in ids]
    if len(anchors) != 2 or [events[index].details.get("decision") for index in anchors] != ids:
        return None
    first, second = anchors
    earlier, latest = events[first:second], events[second:]
    outcome = public_life_receipt(latest, seat, target, moves[1], item.ref)
    if outcome is None or public_life_receipt(earlier, seat, target, moves[0], moves[1]) != outcome:
        return None

    def witnessed_rounds(part):
        gain = next(event for event in part if event.code == "stack.trigger")
        resolutions = [event.event_id for event in part if event.code == "stack.resolve"]
        return _witnessed_priority_rounds(state, part, seat, (part[0].event_id, gain.event_id), resolutions)

    rounds = witnessed_rounds(latest)
    if not rounds or witnessed_rounds(earlier) != rounds:
        return None
    sources = {card.ref for card in state.cards.values() if card.zone == "battlefield"
               and card.controller == seat and not card.face_down and not card.phased_out}
    source = state.cards.get(item.source_object_id)
    if (source is None or (source.ref, item.semantic_key) != outcome.loss_trigger
            or not {outcome.loss_trigger[0], outcome.gain_trigger[0]} <= sources):
        return None
    offers = _actions(session, seat, decision_kind="semantic.target")
    if len(offers) != 1 or not any(
        _demonstrated_payload(offer) == _demonstrated_payload(choice.offer)
        and target in offer.get("target_schema", {}).get("legal_refs", ()) for offer in offers
    ):
        return None
    return _LifeCycle(state.turn_sequence, seat, (choice, *rounds[0], *rounds[1]), target,
                      (outcome.loss_trigger, outcome.gain_trigger), outcome)


def _observed_draw_cycle(session: CommanderSession, seat: str) -> _DrawCycle | None:
    state = session.state
    if not pending_trigger_target_boundary(state, seat) or not state.players[seat].zones["library"]:
        return None
    recent = [row for row in session.decisions[-90:] if row.get("accepted")]
    moves = [row for row in recent if row["kind"] != "priority"][-4:]
    if len(moves) != 4 or tuple(row["kind"] for row in moves) != ("semantic.target", "semantic.choice") * 2:
        return None
    first = next(index for index, row in enumerate(recent) if row is moves[0])
    if (any((row["turn"], row["phase"], row["step"]) != (state.turn_sequence, state.phase, state.step)
            or row["principal"] != f"pilot:{row['actor']}"
            or (row["action_id"] != "pass" if row["kind"] == "priority" else row["actor"] != seat or row["action_id"] != "choose")
            for row in recent[first:])
            or any(row["decision_context"].get("operation") != "offer_optional_effect" for row in moves[1::2])):
        return None
    steps = tuple(_observed_step(row, seat) for row in moves)
    if (any(step is None for step in steps)
            or tuple(map(_target_rotation_signature, steps[:2])) != tuple(map(_target_rotation_signature, steps[2:]))
            or steps[1].choices != {"choice": "apply"}):
        return None
    target_refs = observed_stack_targets(steps[2].choices.get("targets"))
    if not target_refs or len(target_refs) != 1 or target_refs[0] == seat or target_refs[0] not in state.active_seats():
        return None
    target, = target_refs
    ids = [row["decision_id"] for row in moves[::2]]
    events = state.events[-120:]
    starts = [index for index, event in enumerate(events) if event.code == "decision.response"
              and event.actor == seat and event.details.get("decision") in ids]
    if len(starts) != 2 or [events[index].details.get("decision") for index in starts] != ids:
        return None
    item = state.stack[0]
    expected = None
    rounds = ()
    for index, end in enumerate((*starts[1:], len(events))):
        begin = starts[index]
        part = events[begin:end]
        hit, draw = (row["decision_context"].get("stack") for row in moves[2 * index:2 * index + 2])
        next_hit = moves[2]["decision_context"].get("stack") if index == 0 else item.ref
        outcome = public_draw_receipt(part, seat, target, hit, draw, next_hit)
        if outcome is None or (expected is not None and expected != outcome):
            return None
        expected = outcome
        draw_event = next(event for event in part if event.code == "stack.trigger")
        optional = next((event for event in part if event.code == "decision.response"
                         and event.details.get("decision") == moves[2 * index + 1]["decision_id"]), None)
        if optional is None:
            return None
        damage_resolve = next(event for event in part if event.code == "stack.resolve")
        witness = _witnessed_priority_rounds(state, part, seat, (part[0].event_id, draw_event.event_id),
                                            (damage_resolve.event_id, optional.event_id))
        if not witness or (rounds and witness != rounds):
            return None
        rounds = witness
    assert expected is not None
    source = state.cards.get(item.source_object_id)
    visible = {card.ref for card in state.cards.values() if card.zone == "battlefield"
               and card.controller == seat and not card.face_down and not card.phased_out}
    if (source is None or (source.ref, item.semantic_key) != expected.source
            or not {expected.source[0], expected.draw[0]} <= visible
            or not any(_demonstrated_payload(offer) == _demonstrated_payload(steps[2].offer)
                       and target in offer.get("target_schema", {}).get("legal_refs", ())
                       for offer in _actions(session, seat, decision_kind="semantic.target"))):
        return None
    return _DrawCycle(state.turn_sequence, seat, (steps[2], *rounds[0], *rounds[1], steps[3]), expected)


def _observed_token_spell_copy(session: CommanderSession, seat: str) -> _TokenSpellCopyCycle | None:
    state = session.state
    if not token_spell_copy_boundary(state, seat):
        return None
    original, trigger = state.stack
    recent = [row for row in session.decisions[-90:] if row.get("accepted")]
    moves = [row for row in recent if row["kind"] != "priority"][-4:]
    if len(moves) != 4 or tuple(row["kind"] for row in moves) != ("semantic.target", "semantic.choice") * 2:
        return None
    beginning = next(index for index, row in enumerate(recent) if row is moves[0])
    if (any((row["turn"], row["phase"], row["step"]) != (state.turn_sequence, state.phase, state.step)
            or row["principal"] != f"pilot:{row['actor']}"
            or (row["action_id"] != "pass" if row["kind"] == "priority" else row["actor"] != seat or row["action_id"] != "choose")
            for row in recent[beginning:])
            or any(row["decision_context"].get("operation") != "copy_stack_item"
                   or row["decision_context"].get("target_stack") != original.ref for row in moves[1::2])):
        return None
    steps = tuple(_observed_step(row, seat) for row in moves)
    if (any(step is None for step in steps)
            or _target_rotation_signature(steps[0]) != _target_rotation_signature(steps[2])
            or observed_stack_targets(steps[2].choices.get("targets")) != (original.ref,)):
        return None
    previous_choice, current_choice = steps[1], steps[3]
    if _target_rotation_signature(replace(previous_choice, choices={
        key: value for key, value in previous_choice.choices.items() if key != "targets"
    })) != _target_rotation_signature(replace(current_choice, choices={
        key: value for key, value in current_choice.choices.items() if key != "targets"
    })):
        return None
    previous_targets = observed_stack_targets(previous_choice.choices.get("targets"))
    current_targets = observed_stack_targets(current_choice.choices.get("targets"))
    if not previous_targets or not current_targets or len(previous_targets) != 1 or len(current_targets) != 1:
        return None
    previous_specimen, = previous_targets
    specimen_ref, = current_targets
    chosen_specimen = next((card for card in state.cards.values() if card.ref == specimen_ref), None)
    current_token = state.cards.get(trigger.source_object_id)
    if (chosen_specimen is None or chosen_specimen.face_down or chosen_specimen.phased_out
            or chosen_specimen.zone != "battlefield" or chosen_specimen.controller != seat
            or current_token is None or not current_token.is_token or current_token.zone != "battlefield"
            or current_token.controller != seat or current_token.printed_name != chosen_specimen.printed_name
            or current_token.annotations.get("copied_from") != chosen_specimen.object_id):
        return None
    events = state.events[-120:]
    ids = [row["decision_id"] for row in moves[::2]]
    starts = [index for index, event in enumerate(events) if event.code == "decision.response"
              and event.actor == seat and event.details.get("decision") in ids]
    if len(starts) != 2 or [events[index].details.get("decision") for index in starts] != ids:
        return None
    first, second = starts
    earlier, latest = events[first:second], events[second:]
    old_ref, recent_ref = (row["decision_context"].get("stack") for row in moves[::2])
    follows_source = previous_specimen != specimen_ref
    if follows_source:
        catalog = public_trigger_catalog(state, seat)
        if (catalog.get(old_ref) != (previous_specimen, trigger.semantic_key, "permanent.enter")
                or catalog.get(recent_ref) != (specimen_ref, trigger.semantic_key, "permanent.enter")):
            return None
    previous = public_token_spell_copy(earlier, seat, original.ref, previous_specimen, old_ref, recent_ref)
    current = public_token_spell_copy(latest, seat, original.ref, specimen_ref, recent_ref, trigger.ref)
    if (previous is None or previous[1] != trigger.semantic_key or current != (current_token.ref, trigger.semantic_key)
            or (follows_source and previous[0] != specimen_ref)):
        return None
    previous_rounds, current_rounds = (
        _witnessed_priority_rounds(state, part, seat, *token_spell_copy_pass_bounds(part, part[0].event_id))
        for part in (earlier, latest)
    )
    if not current_rounds or previous_rounds != current_rounds:
        return None
    trigger_round, copy_round = current_rounds
    if follows_source:
        current_choice = replace(current_choice, choices={**current_choice.choices, "targets": [current_token.ref]})
    return _TokenSpellCopyCycle(
        state.turn_sequence, seat, (steps[2], *trigger_round, current_choice, *copy_round),
        TokenSpellCopy(original.ref, None if follows_source else specimen_ref, trigger.semantic_key, chosen_specimen.printed_name),
    )


def _observed_counter_token_cycle(session: CommanderSession, seat: str) -> _CounterTokenCycle | None:
    state = session.state
    if len(state.stack) != 1 or state.stack[0].kind != "triggered_ability" or len(state.stack[0].targets) != 1:
        return None
    if not any(event.code == "token.create" and event.actor == seat for event in state.events[-50:]):
        return None
    ref = state.stack[0].targets[0]
    card = next((entry for entry in state.cards.values() if entry.ref == ref), None)
    if card is None or card.zone != "battlefield" or card.controller != seat or card.face_down or card.phased_out:
        return None
    witness = _target_trigger_rotation(session, seat, optional_effect=True)
    if witness is None or sum(step.kind == "semantic.choice" for step in witness[0]) != 1:
        return None
    return _CounterTokenCycle(state.turn_sequence, seat, witness[0], card.object_id, witness[1])


def _target_trigger_rotation(
    session: CommanderSession, seat: str, *, optional_effect: bool = False,
) -> tuple[tuple[_ObservedStep, ...], tuple[tuple[str, str], ...]] | None:
    state = session.state
    item = state.stack[0]
    rows = [row for row in session.decisions[-90:] if row.get("accepted")]
    anchors = [index for index, row in enumerate(rows) if row["kind"] == "semantic.target"]
    if (len(anchors) < 3 or anchors[-1] != len(rows) - 1
            or rows[-1]["decision_context"].get("stack") != item.ref):
        return None
    first, middle, last = anchors[-3:]
    earlier_rows = rows[first + 1:middle + 1]
    latest_rows = rows[middle + 1:last + 1]
    previous = _target_rotation_steps(earlier_rows, state, seat, optional_effect=optional_effect)
    current = _target_rotation_steps(latest_rows, state, seat, optional_effect=optional_effect)
    first_step = _observed_step(rows[first], seat)
    if (not current or first_step is None or _target_rotation_signature(first_step) != _target_rotation_signature(current[-1])
            or tuple(map(_target_rotation_signature, previous)) != tuple(map(_target_rotation_signature, current))):
        return None
    triggers = {}
    for event in state.events[-240:]:
        if event.code != "stack.trigger" or event.actor != seat or "spectator" not in event.visibility:
            continue
        ref, source, program = (event.details.get(key) for key in ("stack", "source", "semantic_program"))
        if all(isinstance(value, str) and value for value in (ref, source, program)):
            triggers[ref] = (source, program)
    witnessed = _life_pass_sources(latest_rows, triggers)
    distinct = tuple(dict.fromkeys(witnessed))
    if len(distinct) != 2 or witnessed != _life_pass_sources(earlier_rows, triggers) or triggers.get(item.ref) != distinct[0]:
        return None
    return current, distinct


def _target_rotation_signature(step: _ObservedStep):
    return step.seat, step.kind, step.action_id, _demonstrated_payload(step.offer), step.choices


def _life_pass_sources(
    rows: Sequence[Mapping[str, Any]], triggers: Mapping[str, tuple[str, str]],
) -> tuple[tuple[str, str], ...]:
    result = []
    for row in rows:
        if row["kind"] != "priority":
            continue
        stack = row["decision_context"].get("stack")
        if not isinstance(stack, list) or len(stack) != 1 or not isinstance(stack[0], Mapping):
            return ()
        ref = stack[0].get("id")
        if not isinstance(ref, str) or ref not in triggers:
            return ()
        result.append(triggers[ref])
    return tuple(result)


def _target_rotation_steps(
    rows: Sequence[Mapping[str, Any]], state: GameState, seat: str, *, optional_effect: bool,
) -> tuple[_ObservedStep, ...]:
    steps = []
    for row in rows:
        actor, kind, action_id = row["actor"], row["kind"], row["action_id"]
        optional = (optional_effect and kind == "semantic.choice" and action_id == "choose" and actor == seat
                    and row["decision_context"].get("operation") == "offer_optional_effect")
        if ((row["turn"], row["phase"], row["step"]) != (state.turn_sequence, state.phase, state.step)
                or row["principal"] != f"pilot:{actor}"
                or not (kind == "priority" and action_id == "pass"
                        or kind == "semantic.target" and action_id == "choose" and actor == seat or optional)):
            return ()
        step = _observed_step(row, seat)
        if step is None or (action_id == "pass" and step.choices) or (optional and step.choices != {"choice": "apply"}):
            return ()
        steps.append(step)
    return tuple(steps)


def _observed_step(
    row: Mapping[str, Any], seat: str, trigger_catalog: Mapping[str, TriggerIdentity] | None = None,
) -> _ObservedStep | None:
    if row["kind"] == "trigger.order":
        if row["actor"] != seat or row["principal"] != f"pilot:{seat}" or row["action_id"] != "order":
            return None
        order = witnessed_trigger_order(row, trigger_catalog or {})
        return _ObservedStep(seat, "order", {"id": "order", "action": "order"}, {}, "trigger.order", order) if order else None
    context = row["decision_context"]
    catalog = (context.get("legal") or {}).get("actions") or context.get("legal_actions") or ()
    offer = next((entry for entry in catalog if entry.get("id") == row["action_id"]), None)
    if (row["kind"] not in {"priority", "semantic.target", "semantic.choice"} or offer is None
            or row["principal"] != f"pilot:{row['actor']}"
            or (row["kind"] != "priority" and row["actor"] != seat)):
        return None
    offer_fields = {key: value for key, value in offer.items() if key not in {"id", "action", "search_cards"}}
    payload = row["payload"]
    if any(payload.get(key) != value for key, value in offer_fields.items()):
        return None
    choices = {key: value for key, value in payload.items() if key not in offer_fields}
    return _ObservedStep(row["actor"], row["action_id"], _stable_offer(offer), choices, row["kind"])


def _observed_priority_cycle(session: CommanderSession) -> tuple[_ObservedStep, ...]:
    """Recover the accepted priority commands from the newest matching cycle."""
    state = session.state
    seat = state.priority_player
    if seat is None or state.pending_decision is None or state.pending_decision.kind != "priority":
        return ()
    recent = session.decisions[-90:]
    pairs = _repeated_action_pairs(recent, state, seat, max_actions=12)
    pair = next(pairs, None)
    if pair is None:
        return ()
    rows = tuple(row for row in recent if row.get("accepted"))
    indices = {id(row): index for index, row in enumerate(rows)}
    catalog = public_trigger_catalog(state, seat, copy_roles=True) if any(
        row["kind"] == "trigger.order" for row in rows
    ) else {}
    responses = {event.details.get("decision"): event.event_id
                 for event in state.events[-512:] if event.code == "decision.response"}
    opportunities = state.action_opportunities[-512:]

    def read(part, end_event, ending_decision_id):
        steps, signatures = [], []
        for entry in collect_transcript(
            part, responses, opportunities, first_turn=state.turn_sequence,
            end_event=end_event, ending_decision_id=ending_decision_id,
        ):
            if entry.response is None:
                signatures.append((entry.clock, entry.actor, "pass"))
                continue
            step = _observed_step(entry.response, seat, catalog)
            if step is None:
                return (), []
            steps.append(step)
            if step.kind == "priority" and step.action_id == "pass" and not step.choices:
                signatures.append((entry.clock, step.seat, "pass"))
            else:
                signatures.append((entry.clock, _target_rotation_signature(step), step.trigger_order))
        return tuple(steps), signatures

    for earlier, latest in chain((pair,), pairs):
        boundary = latest[0]["decision_id"]
        if boundary in responses:
            first, pivot = indices[id(earlier[0])], indices[id(latest[0])]
            _, older_signatures = read(rows[first:pivot], responses[boundary], boundary)
            steps, latest_signatures = read(rows[pivot:], state.event_sequence + 1, state.pending_decision.decision_id)
            if steps and latest_signatures == older_signatures:
                return steps
    return ()


def _observed_recharge_cycle(session: CommanderSession, seat: str) -> _RechargeCycle | None:
    state = session.state
    if state.stack or not any(event.code == "damage.lifelink" and event.actor == seat for event in state.events[-24:]):
        return None
    recent = state.events[-100:]
    activations = [index for index, event in enumerate(recent) if event.code == "stack.activate"]
    if len(activations) < 2:
        return None
    first, second = activations[-2:]
    outcome = public_recharge_receipt(recent[second:], seat)
    if (outcome is None or outcome != public_recharge_receipt(recent[first:second], seat)
            or outcome.target not in state.active_seats()):
        return None
    steps = _observed_priority_cycle(session)
    moves = tuple(step for step in steps if step.action_id != "pass")
    if len(moves) != 2:
        return None
    activate, target = moves
    if (activate != steps[0] or activate.seat != seat or activate.offer.get("action") != "activate"
            or activate.offer.get("source") != outcome.source or activate.offer.get("ability") != outcome.ability
            or observed_stack_targets(activate.choices.get("targets")) != (outcome.target,)
            or target.kind != "semantic.target" or observed_stack_targets(target.choices.get("targets")) != (outcome.source,)):
        return None
    first_rounds = _recharge_priority_rounds(state, recent[first:second], seat)
    rounds = _recharge_priority_rounds(state, recent[second:], seat)
    if not rounds or first_rounds != rounds:
        return None
    # Keep the priority windows in the transcript even if the rules owner
    # automatically passed them. A later vote can request one of those windows.
    steps = (activate, *rounds[0], target, *rounds[1])
    public = {card.ref for card in state.cards.values() if card.zone == "battlefield"
              and card.controller == seat and not card.face_down and not card.phased_out}
    if not {outcome.source, outcome.trigger} <= public or not any(
        offer.get("id") == activate.action_id and _demonstrated_payload(offer) == _demonstrated_payload(activate.offer)
        for offer in _actions(session, seat)
    ):
        return None
    return _RechargeCycle(state.turn_sequence, seat, steps, outcome)


def _recharge_priority_rounds(
    state: GameState, events: Sequence[Event], seat: str,
) -> tuple[tuple[_ObservedStep, ...], ...]:
    starts = [event.event_id for event in events if event.code in {"stack.activate", "stack.trigger"}]
    finishes = [event.event_id for event in events if event.code == "stack.resolve"]
    return _witnessed_priority_rounds(state, events, seat, starts, finishes)


def _witnessed_priority_rounds(
    state: GameState, events: Sequence[Event], seat: str, starts: Sequence[int], finishes: Sequence[int],
) -> tuple[tuple[_ObservedStep, ...], ...]:
    seats = tuple(state.active_seats())
    offset = seats.index(seat)
    order = (*seats[offset:], *seats[:offset])
    recent = state.action_opportunities[-100:]
    rounds = []
    for start, finish in zip(starts, finishes, strict=True):
        rows = [row for row in recent if start <= row["event_sequence"] < finish]
        if (tuple(row["seat"] for row in rows) != order
                or len({row["priority_epoch"] for row in rows}) != 1
                or any((row["turn_sequence"], row["phase"], row["step"]) != (state.turn_sequence, state.phase, state.step)
                       or not (row["outcome"] == "pilot_task_issued" or (
                           row["outcome"] == "pass_only_auto_pass" and not row["meaningful_actions_exist"]
                       )) for row in rows)):
            return ()
        observed_passes = tuple(event.actor for event in events if start <= event.event_id < finish
                                and event.code == "priority.pass")
        if observed_passes != tuple(row["seat"] for row in rows if row["outcome"] == "pilot_task_issued"):
            return ()
        rounds.append(tuple(_ObservedStep(actor, "pass", {"id": "pass", "action": "pass"}, {}) for actor in order))
    return tuple(rounds)


_KNOWN_TURN_PHASE_WINDOWS = {
    (0, "combat", "beginning_combat"): ("beginning-combat", "Beginning of combat."),
    (0, "combat", "declare_attackers"): ("after-attackers", "After attackers are declared."),
    (0, "combat", "declare_blockers"): ("after-blockers", "After blockers are declared."),
    (0, "combat", "combat_damage"): ("after-combat-damage", "After combat damage."),
    (0, "combat", "end_combat"): ("end-combat", "End of combat."),
    (0, "postcombat_main", "main"): ("second-main", "Second main phase."),
    (0, "ending", "end_step"): ("end-step", "End step."),
    (1, "beginning", "draw"): ("after-known-draw", "Draw step, after the known card is drawn."),
}


def _observed_known_top_turn(session: CommanderSession, seat: str) -> _KnownTopTurnCycle | None:
    state = session.state
    outcome = witnessed_known_top_turn(state, seat)
    if outcome is None:
        return None
    start_action = f"activate:{outcome.mana_source}:{outcome.mana_ability}"
    rows = [row for row in session.decisions[-140:] if row.get("accepted")]
    starts = [index for index, row in enumerate(rows) if row["action_id"] == start_action and row["actor"] == seat]
    if len(starts) < 2:
        return None
    first, last = starts[-2:]
    response_events = {event.details.get("decision"): event for event in state.events[-256:]
                       if event.code == "decision.response"}
    catalog = public_trigger_catalog(state, seat)
    primary = (f"cast:{outcome.turn_spell}", f"cast:{outcome.return_spell}")
    expected_nonpasses = (start_action, *primary, "order", "choose", "choose", "choose")
    opportunities = state.action_opportunities[-160:]

    response_event_ids = {decision_id: event.event_id for decision_id, event in response_events.items()
                          if event.active_player == seat}

    def transcript(part, first_turn, end_event, ending_decision_id):
        nonpasses = [row for row in part if row["action_id"] != "pass"]
        if (tuple(row["action_id"] for row in nonpasses) != expected_nonpasses
                or any(row["actor"] != seat for row in nonpasses)):
            return ()
        result = []
        for entry in collect_transcript(
            part, response_event_ids, opportunities, first_turn=first_turn, end_event=end_event,
            ending_decision_id=ending_decision_id,
        ):
            if entry.clock[0] not in (0, 1):
                return ()
            if entry.response is None:
                result.append(_ObservedStep(entry.actor, "pass", {"id": "pass", "action": "pass"}, {},
                                            turn_clock=entry.clock, automatic=True))
                continue
            step = _observed_step(entry.response, seat, catalog)
            if step is None:
                return ()
            if step.action_id == "pass":
                if step.kind != "priority" or step.choices:
                    return ()
                step = replace(step, offer={"id": "pass", "action": "pass"})
            result.append(replace(step, turn_clock=entry.clock))
        return tuple(result)

    later = response_events.get(rows[last]["decision_id"])
    if later is None:
        return None
    older = transcript(rows[first:last], state.turn_sequence - 2, later.event_id, rows[last]["decision_id"])
    latest = transcript(rows[last:], state.turn_sequence - 1, state.event_sequence + 1,
                        state.pending_decision.decision_id if state.pending_decision else None)
    signatures = tuple((_target_rotation_signature(step), step.trigger_order, step.turn_clock, step.automatic)
                       for step in (*older, *latest))
    if not latest or len(older) != len(latest) or next(matching_suffix_sizes(signatures, sizes=(len(latest),)), 0) == 0:
        return None
    _, cast_turn, cast_return, ordering, first_target, second_target, apply = (step for step in latest if step.action_id != "pass")
    selection_rows = [row for row in rows[last:] if row["kind"] == "semantic.target"]
    if len(selection_rows) != 2:
        return None
    targets = {
        catalog.get(row["decision_context"].get("stack"), ())[:2]: observed_stack_targets(step.choices.get("targets"))
        for row, step in zip(selection_rows, (first_target, second_target), strict=True)
    }
    if (observed_stack_targets(cast_turn.choices.get("targets")) != outcome.turn_targets
            or observed_stack_targets(cast_return.choices.get("targets")) != outcome.blink_targets
            or tuple(identity[:2] for identity in ordering.trigger_order) != (outcome.library_trigger, outcome.hand_trigger)
            or targets != {outcome.hand_trigger: (outcome.return_spell,), outcome.library_trigger: (outcome.turn_spell,)}
            or apply.kind != "semantic.choice" or apply.choices != {"choice": "apply"}):
        return None
    return _KnownTopTurnCycle(state.turn_sequence, seat, latest, outcome)


def _observed_extra_turn_copy(
    state: GameState, seat: str, steps: tuple[_ObservedStep, ...],
) -> _ExtraTurnCopyCycle | None:
    moves = tuple(step for step in steps if step.action_id != "pass")
    if (len(moves) != 2 or steps[0] != moves[0] or any(step.seat != seat for step in moves)
            or any(step.action_id == "pass" and (step.kind != "priority" or step.choices) for step in steps)):
        return None
    activation, choice = moves
    if (activation.kind != "priority" or activation.offer.get("action") != "activate" or activation.offer.get("mana_ability")
            or choice.kind != "semantic.choice" or choice.action_id != "choose" or choice.choices
            or (choice.offer.get("choice_schema") or {}).get("field") != "targets"):
        return None
    evidence = witnessed_extra_turn_copy(state, seat)
    if evidence is None:
        return None
    outcome, receipts = evidence
    if ((activation.offer.get("source"), activation.offer.get("ability")) != (outcome.source, outcome.ability)
            or observed_stack_targets(activation.choices.get("targets")) != (outcome.original,)
            or (choice.offer.get("choice_schema") or {}).get("default") != [outcome.target]):
        return None
    rounds = tuple(_witnessed_priority_rounds(state, events, seat, *extra_turn_copy_pass_bounds(events))
                   for events in receipts)
    if not rounds[0] or rounds[0] != rounds[1]:
        return None
    ability_round, copy_round = rounds[1]
    return _ExtraTurnCopyCycle(state.turn_sequence, seat, (activation, *ability_round, choice, *copy_round), outcome)


def _observed_bounce_cycle(
    state: GameState, seat: str, steps: tuple[_ObservedStep, ...],
) -> _BounceCycle | None:
    moves = tuple(step for step in steps if step.action_id != "pass")
    if (len(moves) != 5 or steps[:3] != moves[:3]
            or any(step.seat != seat for step in moves)
            or any(step.action_id == "pass" and (step.kind != "priority" or step.choices) for step in steps)):
        return None
    tap, first, bounce_first, second, bounce_second = moves
    if (tap.kind != "priority" or tap.offer.get("action") != "activate" or not tap.offer.get("mana_ability")
            or any(step.kind != "priority" or step.offer.get("action") != "cast" or step.offer.get("from") != "hand"
                   for step in (first, second))
            or any(step.kind != "semantic.target" or step.action_id != "choose" for step in (bounce_first, bounce_second))
            or not isinstance(bounce_first.choices.get("modes"), (list, tuple))
            or len(bounce_first.choices["modes"]) != 1 or bounce_first.choices["modes"] != bounce_second.choices.get("modes")):
        return None
    evidence = witnessed_bounce_recast(state, seat)
    if evidence is None:
        return None
    result, receipts = evidence
    if ((tap.offer.get("source"), tap.offer.get("ability")) != (result.source, result.mana_ability)
            or (first.offer.get("card"), second.offer.get("card")) != (result.alternate, result.source)
            or observed_stack_targets(bounce_first.choices.get("targets")) != (result.source,)
            or observed_stack_targets(bounce_second.choices.get("targets")) != (result.alternate,)):
        return None
    rounds = tuple(_witnessed_priority_rounds(state, events, seat, *bounce_recast_pass_bounds(events))
                   for events in receipts)
    if not rounds[0] or rounds[0] != rounds[1]:
        return None
    first_trigger, first_spell, second_trigger, second_spell = rounds[1]
    complete = (tap, first, bounce_first, *first_trigger, *first_spell,
                second, bounce_second, *second_trigger, *second_spell)
    return _BounceCycle(state.turn_sequence, seat, complete, result)


def _observed_paid_mana_cycle(
    state: GameState, seat: str, steps: tuple[_ObservedStep, ...],
) -> _ManaCycle | None:
    moves = tuple(step for step in steps if step.action_id != "pass")
    if len(moves) != 4:
        return None
    first, untap, payment, refill = moves
    if (steps[:2] != (first, untap)
            or payment.kind != "semantic.choice" or payment.action_id != "choose" or payment.choices != {"pay": True}
            or any(step.action_id == "pass" and (step.kind != "priority" or step.choices) for step in steps)
            or (payment.offer.get("choice_schema") or {}).get("field") != "pay" or first != refill
            or any(step.seat != seat for step in moves)
            or any(step.kind != "priority" or step.offer.get("action") != "activate"
                   for step in (first, untap, refill))
            or not first.offer.get("mana_ability") or untap.offer.get("mana_ability")):
        return None
    evidence = witnessed_paid_mana_copy(state, seat)
    if evidence is None:
        return None
    witness, receipts = evidence
    if (first.offer.get("source") != witness.source or untap.offer.get("source") != witness.source
            or (first.offer.get("ability"), untap.offer.get("ability")) != (witness.mana_ability, witness.untap_ability)):
        return None
    rounds = tuple(_witnessed_priority_rounds(state, events, seat, *paid_mana_copy_pass_bounds(events))
                   for events in receipts)
    if not rounds[0] or rounds[0] != rounds[1]:
        return None
    payment_round, copy_round, original_round = rounds[1]
    complete = (first, untap, *payment_round, payment, *copy_round, refill, *original_round)
    return _ManaCycle(state.turn_sequence, seat, complete, paid_copy=witness)


def _observed_growing_mill_witness(session: CommanderSession, seat: str) -> _MillCycle | None:
    """Recognize the same public drain and mill choices above a growing lower stack."""
    state = session.state
    at_choice = mill_choice_boundary(state, seat)
    at_priority = state.priority_player == seat and state.pending_decision is not None and state.pending_decision.kind == "priority"
    if (not (at_choice or at_priority) or not state.stack
            or not any(event.code == "card.mill" for event in state.events[-120:])):
        return None
    rows = [row for row in session.decisions[-100:] if row.get("accepted")]
    anchors = [index for index, row in enumerate(rows) if row["kind"] == "trigger.order" and row["actor"] == seat]
    if len(anchors) < 3 or anchors[-1] != len(rows) - 1:
        return None
    first, middle, final = anchors[-3:]
    selected = rows[first:final + 1]
    if len(session.commands) < len(selected) or any(
        (command.get("decision_id"), command.get("after_state_hash")) != (row["decision_id"], row["after_state_hash"])
        or command.get("rng", {}).get("consumed") is not False
        or (row["turn"], row["phase"], row["step"]) != (state.turn_sequence, state.phase, state.step)
        for row, command in zip(selected, session.commands[-len(selected):], strict=True)
    ):
        return None
    catalog = public_trigger_catalog(state, seat)
    orders = [witnessed_public_batch_order(rows[index], catalog) for index in (first, middle, final)]
    order = orders[0]
    if order is None or len(order.offered) != 2 or len(set(order.offered)) != 1 or any(other != order for other in orders):
        return None
    previous, current = rows[first + 1:middle], rows[middle + 1:final]
    if not previous or not current:
        return None

    def top_first(row):
        stack = row["decision_context"].get("stack")
        return tuple(item["id"] for item in stack) if isinstance(stack, list) and all(
            isinstance(item, Mapping) and isinstance(item.get("id"), str) for item in stack
        ) else ()

    left, center, right = top_first(previous[0]), top_first(current[0]), tuple(item.ref for item in reversed(state.stack))
    events = state.events[-240:]
    positions = {event.details.get("stack"): index for index, event in enumerate(events) if event.code == "stack.trigger"}
    batch_refs = [rows[index]["payload"]["triggers"] for index in (first, middle, final)]
    if any(ref not in positions for refs in batch_refs for ref in refs):
        return None
    boundaries = [max(positions[ref] for ref in refs) for refs in batch_refs]
    opportunities = state.action_opportunities[-100:]
    if at_choice:
        if any(len(part) != 1 or part[0]["kind"] != "semantic.choice" for part in (previous, current)):
            return None
        center = (batch_refs[1][-1], *right[2:])
        left = (batch_refs[0][-1], *center[2:])
        if any(part[0]["decision_context"].get("stack") != start[0]
               for part, start in ((previous, left), (current, center))):
            return None
        final_round = [entry for entry in opportunities if entry["event_sequence"] >= events[boundaries[-1]].event_id]
        if (len(final_round) != len(state.active_seats()) or not final_round or final_round[0]["seat"] != seat
                or {entry["seat"] for entry in final_round} != set(state.active_seats())
                or any(entry["outcome"] != "pass_only_auto_pass" or entry["meaningful_actions_exist"]
                       for entry in final_round)):
            return None
    observed = None
    steps = ()
    for start, finish, row, initial, last in (
        (left, center, rows[middle], boundaries[0], boundaries[1]),
        (center, right, rows[final], boundaries[1], boundaries[2]),
    ):
        if (not start or catalog.get(start[0]) != order.offered[0]
                or finish[:2] != tuple(reversed(row["payload"]["triggers"])) or finish[2:] != start[1:]):
            return None
        receipt = public_mill_receipt(events[initial + 1:last + 1], seat, start[0], finish[:2])
        if receipt is None or (observed is not None and observed != receipt[0]):
            return None
        window_rows = [entry for entry in opportunities
                       if events[initial].event_id <= entry["event_sequence"] < events[last].event_id]
        actions = previous if observed is None else current
        sequence = _growing_mill_steps(actions, window_rows, state, seat)
        if not sequence or (steps and sequence != steps):
            return None
        steps = sequence
        observed = receipt[0]
    top = state.stack[-1]
    sources = {card.ref for card in state.cards.values() if card.zone == "battlefield" and card.controller == seat
               and not card.face_down and not card.phased_out}
    if (observed is None or observed.target not in state.active_seats() or top.context.get("owner") != observed.target
            or any(identity[0] not in sources for identity in (observed.drain, observed.mill))):
        return None
    rebound = _ObservedStep(seat, "order", {"id": "order", "action": "order"}, {}, "trigger.order", batch_order=order)
    anchor = len(state.active_seats())
    ordered = (*steps[anchor:], rebound, *steps[:anchor]) if at_choice else (*steps, rebound)
    return _MillCycle(state.turn_sequence, seat, ordered, observed)


def _growing_mill_steps(rows, opportunities, state: GameState, seat: str) -> tuple[_ObservedStep, ...]:
    seats = tuple(state.active_seats())
    start = seats.index(seat)
    expected_order = (*seats[start:], *seats[:start])
    size = len(seats)
    if (len(opportunities) != 2 * size
            or tuple(row["seat"] for row in opportunities) != expected_order * 2
            or any((row["turn_sequence"], row["phase"], row["step"]) != (state.turn_sequence, state.phase, state.step)
                   for row in opportunities)):
        return ()
    epochs = tuple(dict.fromkeys(row["priority_epoch"] for row in opportunities))
    if len(epochs) != 2 or tuple(row["priority_epoch"] for row in opportunities) != (epochs[0],) * size + (epochs[1],) * size:
        return ()
    choices = [row for row in rows if row["kind"] == "semantic.choice"]
    if len(choices) != 1 or choices[0]["decision_context"].get("operation") != "offer_optional_effect":
        return ()
    choice = _observed_step(choices[0], seat)
    if choice is None or choice.choices != {"choice": "apply"}:
        return ()
    seen = []
    explicit = {row["decision_id"]: row for row in rows if row["kind"] == "priority"}
    passes = []
    for index, opportunity in enumerate(opportunities):
        if index == size:
            seen.append(choices[0]["decision_id"])
            passes.append(choice)
        if opportunity["outcome"] == "pilot_task_issued":
            decision_id = opportunity.get("decision_id")
            row = explicit.get(decision_id)
            step = _observed_step(row, seat) if row is not None else None
            if step is None or step.seat != opportunity["seat"] or step.action_id != "pass" or step.choices:
                return ()
            seen.append(decision_id)
        elif not (opportunity["outcome"] == "pass_only_auto_pass" and not opportunity["meaningful_actions_exist"]):
            return ()
        passes.append(_ObservedStep(opportunity["seat"], "pass", {"id": "pass", "action": "pass"}, {}))
    return tuple(passes) if seen == [row["decision_id"] for row in rows] else ()


def _observed_combat_witness(session: CommanderSession) -> tuple[_ObservedStep, ...]:
    """Find two identical public combat transcripts at the same priority boundary."""
    state = session.state
    seat, pending = state.active_player, state.pending_decision
    if (state.phase != "combat" or state.priority_player != seat or pending is None
            or pending.kind != "priority" or state.stack or state.extra_combat_phases != 1):
        return ()
    newest = []
    recent_commands = iter(reversed(session.commands[-160:]))
    for row in reversed(session.decisions[-160:]):
        if not row.get("accepted"):
            continue
        if (row["turn"], row["phase"]) != (state.turn_sequence, "combat"):
            break
        command = next(recent_commands, None)
        if (command is None or command["decision_id"] != row["decision_id"]
                or command["after_state_hash"] != row["after_state_hash"]
                or command["rng"]["consumed"]):
            break
        kind, actor, action = row["kind"], row["actor"], row["action"]
        if row["principal"] != f"pilot:{actor}":
            break
        if kind == "combat.attackers" and action == "attack" and actor == seat:
            attackers = row["payload"].get("attackers")
            if (set(row["payload"]) != {"attackers"} or not isinstance(attackers, Mapping)
                    or not attackers or any(target == seat or target not in state.active_seats()
                                            for target in attackers.values())):
                break
            decision = _ObservedStep(seat, "attack", {"id": "attack", "action": "attack"},
                                     {"attackers": attackers}, kind)
        elif (kind == "priority" and (action == "pass" or (action == "activate" and actor == seat))
                or kind == "semantic.choice" and actor == seat and row["payload"].get("choice") == "decline"):
            decision = _observed_step(row, seat)
            if decision is None:
                break
        else:
            # A manually declared block or an opponent response needs its own live decision.
            break
        newest.append(replace(decision, combat_step=row["step"]))
    chronological = tuple(reversed(newest))
    for length in matching_suffix_sizes(chronological):
        witness = chronological[-length:]
        if (witness[0].combat_step == state.step and witness[0].seat == seat
                and witness[0].action_id == "pass"
                and sum(step.kind == "combat.attackers" for step in witness) == 1
                and any(step.offer.get("action") == "activate" for step in witness)):
            return witness
    return ()


def _detect_damage_cycle(session: CommanderSession) -> _Pattern | None:
    state = session.state
    seat = state.priority_player
    if (seat is None or state.pending_decision is None
            or state.pending_decision.kind != "priority" or seat not in state.active_seats()):
        return None
    roles = find_ballista_roles(session.card_db, state, seat)
    if roles is None:
        return None
    ballista, feeder, mikaeus = roles
    cycle = _repeated_action_suffix(session.decisions, state, seat, max_actions=2)
    if len(cycle) != 2:
        return None
    ping, sacrifice = cycle
    if (ping["action"] != "activate" or ping["payload"].get("source") != ballista.ref
            or sacrifice["action"] != "activate" or sacrifice["payload"].get("source") != feeder.ref
            or sacrifice["payload"].get("cost_cards") != [ballista.ref]):
        return None
    targets = ping["payload"].get("targets")
    if not isinstance(targets, Mapping) or len(targets) != 1:
        return None
    group, selected = next(iter(targets.items()))
    if not isinstance(selected, list) or len(selected) != 1 or selected[0] not in state.active_seats():
        return None
    target = selected[0]
    if target == seat or state.players[target].life <= 0:
        return None
    pattern = _Pattern(state.turn_sequence, seat, target, ballista.object_id, feeder.object_id, mikaeus.object_id,
                       ping["action_id"], sacrifice["action_id"], group)
    return pattern if _at_boundary(session.card_db, state, pattern) else None


def _actions(
    session: CommanderSession, seat: str, *, decision_kind: str = "priority",
) -> tuple[Mapping[str, Any], ...]:
    capability = session.engine.permissions.capability_for(f"pilot:{seat}")
    decision = session.state.pending_decision
    if (capability is None or capability.actor != seat or decision is None
            or decision.kind != decision_kind):
        return ()
    context = decision_context_for_capability(decision, capability)
    actions = (context.get("legal") or {}).get("actions") or context.get("legal_actions")
    return tuple(actions or ({"id": action, "action": action} for action in capability.allowed_actions))


@dataclass(slots=True)
class _RollbackBoundary:
    state: GameState
    command_count: int
    decision_count: int
    plans: dict[str, Any]
    status: str
    pause_reason: dict[str, Any] | None

    @classmethod
    def capture(cls, session: CommanderSession) -> _RollbackBoundary:
        return cls(session.state.transaction_snapshot(), len(session.commands), len(session.decisions),
                   deepcopy(session.plans), session.record_status, session.pause_reason)

    def restore(self, session: CommanderSession) -> None:
        session.engine.state = self.state
        session.engine.permissions = CapabilityManager(self.state)
        session.projector.state = self.state
        del session.commands[self.command_count:]
        del session.decisions[self.decision_count:]
        session.plans = self.plans
        session.record_status, session.pause_reason = self.status, self.pause_reason


@dataclass(frozen=True, slots=True)
class _ObservedReplay:
    rollback: _RollbackBoundary
    narrowed_boundary: bool
    interrupted: bool = False
    held_seat: str | None = None


def _replay_observed_priority_cycle(
    session: CommanderSession, steps: tuple[_ObservedStep, ...],
    holds: Mapping[str, PriorityWindowHolds], *, consented: frozenset[str],
    verify: Callable[[GameState, GameState], bool], accelerate_passes: bool = False,
    allow_candidate_growth: bool = False, continue_repeat: bool = False,
    before_hash: str | None = None,
    leading_trigger_passes: bool = False,
    narrow_mana_followups: bool = False,
    at_window: Callable[[str, str], bool] | None = None,
    mill_outcome: MillCycleOutcome | None = None,
    allow_automatic_passes: bool = False,
    draw_outcome: DrawCycleOutcome | None = None,
    token_spell_copy: TokenSpellCopy | None = None,
    known_top_turn: KnownTopTurn | None = None,
    batch_pass_rounds: bool = False,
    batch_announcements: bool = True,
    turn_advance: int = 0,
) -> _ObservedReplay | None:
    """Apply one demonstrated cycle through fresh native offers or restore its boundary."""
    if not steps or not consented.issuperset(session.state.active_seats()) or any(
        step.seat not in consented for step in steps
    ):
        return None
    rollback = _RollbackBoundary.capture(session)
    before = rollback.state
    dynamic_specimen = None
    if token_spell_copy is not None and token_spell_copy.specimen is None:
        dynamic_specimen = token_spell_copy_specimen(before, token_spell_copy)
        if dynamic_specimen is None:
            return None
    choice_anchor = steps[0].kind == "semantic.choice" and steps[-1].action_id == "pass" and any(
        step.batch_order is not None for step in steps
    )
    target_choice_anchor = steps[0].kind == "semantic.target" and pending_trigger_target_boundary(before, steps[0].seat)
    clocked = any(step.turn_clock is not None for step in steps)
    accepted = False
    narrowed_boundary = False
    milled = False
    drawn = False

    def changed() -> _ObservedReplay | None:
        nonlocal accepted
        if (milled or drawn) and at_window is None:
            # The approved action has already changed card knowledge. Keep its
            # result and return to the engine's actual next decision.
            accepted = True
            return _ObservedReplay(rollback, False, interrupted=True)
        return None

    try:
        index = 0
        while index < len(steps):
            step = steps[index]
            state = session.state
            if not step.matches_clock(state, before.turn_sequence):
                return changed()
            if known_top_turn is not None and state.priority_player == step.seat and step.kind == "priority":
                hold = holds.get(step.seat)
                if hold is not None and hold.matches(state, step.seat):
                    accepted = True
                    return _ObservedReplay(rollback, False, interrupted=True, held_seat=step.seat)
            if step.automatic:
                return changed()
            if known_top_turn is not None and not known_top_turn_draw_ready(
                state, state.events[len(before.events):], steps[0].seat, known_top_turn,
            ):
                return changed()
            offer = next((row for row in _actions(session, step.seat, decision_kind=step.kind)
                          if row.get("id") == step.action_id), None)
            pass_offer = (offer is not None and offer.get("action") == "pass"
                          and step.offer == {"id": "pass", "action": "pass"} and not step.choices)
            if offer is None or (not pass_offer and _stable_offer(offer) != step.offer and (
                not allow_candidate_growth or _demonstrated_payload(offer) != _demonstrated_payload(step.offer)
            )):
                return changed()
            if at_window is not None and step.combat_step is not None:
                if any(event.code != "decision.response" and (
                    event.code not in COMBAT_CYCLE_EVENTS or "spectator" not in event.visibility
                ) for event in session.state.events[len(before.events):]):
                    return None
                window = _COMBAT_WINDOWS.get(step.combat_step)
                if (window and step.action_id == "pass" and not session.state.stack
                        and at_window(step.seat, window)):
                    accepted = True
                    return _ObservedReplay(rollback, False)
            if choice_anchor and step.action_id == "pass" and at_window is None:
                return changed()
            if mill_outcome is not None:
                if any(event.code != "decision.response" and (
                    event.code not in MILL_CYCLE_EVENTS or "spectator" not in event.visibility
                ) for event in session.state.events[len(before.events):]):
                    return changed()
                if step.action_id == "pass":
                    top = session.state.stack[-1] if session.state.stack else None
                    source = session.state.cards.get(top.source_object_id) if top is not None else None
                    if (source is None or source.face_down or source.phased_out or top.kind != "triggered_ability"
                            or top.controller != steps[0].seat or top.targets or top.modes
                            or session.state.stack[:-1] != before.stack[:-1]):
                        return None
                    identity = (source.ref, top.semantic_key)
                    drain = not choice_anchor and index < len(consented)
                    if identity != (mill_outcome.drain if drain else mill_outcome.mill):
                        return None
                    window = "before-drain" if drain else "before-mill"
                    if not drain and (
                        session.state.players[mill_outcome.target].life != before.players[mill_outcome.target].life - mill_outcome.loss
                        or session.state.players[steps[0].seat].life != before.players[steps[0].seat].life + mill_outcome.gain
                    ):
                        return None
                    if at_window is not None and at_window(step.seat, window):
                        accepted = True
                        return _ObservedReplay(rollback, False)
                    if at_window is not None and not drain and len(session.state.priority_passes) == len(consented) - 1:
                        return None
                elif step.kind == "semantic.choice":
                    context = session.state.pending_decision.payload_by_actor[step.seat]
                    if context.get("stack") != before.stack[-1].ref:
                        return None
            if draw_outcome is not None and step.kind == "semantic.choice":
                item = session.state.stack[-1] if len(session.state.stack) == 1 else None
                source = session.state.cards.get(item.source_object_id) if item is not None else None
                pending = session.state.pending_decision
                if (source is None or (source.ref, item.semantic_key) != draw_outcome.draw
                        or pending.payload_by_actor[step.seat].get("stack") != item.ref
                        or not public_draw_prefix_matches(session.state.events[len(before.events):],
                                                          steps[0].seat, draw_outcome, before.stack[0].ref, item.ref)
                        or session.state.players[draw_outcome.target].life
                        != before.players[draw_outcome.target].life - draw_outcome.damage):
                    return changed()
            scope = (
                _observed_pass_round(session.state, steps, index, continue_repeat=continue_repeat)
                if accelerate_passes else None
            )
            if accelerate_passes and leading_trigger_passes and step.action_id == "pass":
                scope = _observed_trigger_pass_round(session.state, steps, index)
            if accelerate_passes and leading_trigger_passes and step.kind == "semantic.choice":
                scope = _observed_untap_trigger_round(session.state, steps, index)
            if accelerate_passes and narrow_mana_followups and step.offer.get("mana_ability"):
                scope = _observed_mana_followup(session.state, steps, index)
            opportunities = len(session.state.action_opportunities)
            # Until a library result needs to be preserved, the repeat owns
            # every write and can roll back the entire sequence. Afterward
            # each command must be able to undo just its own failed attempt.
            repeat_owns_rollback = not (milled or drawn)
            choices = step.choices
            if token_spell_copy is not None and step.kind == "semantic.choice":
                if not token_spell_copy_retarget_open(session.state, step.seat, token_spell_copy):
                    return None
                if dynamic_specimen is not None:
                    choices = {**choices, "targets": [dynamic_specimen.ref]}
            if step.batch_order is not None:
                choices = rebind_public_batch_order(session.state, step.seat, step.batch_order)
                if choices is None:
                    return changed()
                if mill_outcome is not None:
                    receipt = public_mill_receipt(session.state.events[len(before.events):], steps[0].seat,
                                                  before.stack[-1].ref, (), pending_drain=mill_outcome.drain)
                    if receipt is None or receipt[0] != mill_outcome:
                        return changed()
            elif step.trigger_order:
                choices = rebind_trigger_order(session.state, step.seat, step.trigger_order)
                if choices is None:
                    return None
                if accelerate_passes:
                    scope = _observed_ordered_trigger_round(session.state, steps, index, choices["triggers"])
            before_passes = tuple(session.state.priority_passes)
            if scope is None and batch_pass_rounds:
                if offer.get("action") == "pass":
                    scope = _witnessed_pass_round(session.state, steps, index)
                elif step.kind == "semantic.target":
                    scope = _witnessed_trigger_target_pass(session.state, steps, index)
                elif batch_announcements:
                    scope = _witnessed_announcement_pass(session.state, steps, index)
            if isinstance(scope, ObservedPriorityScope) and scope.graveyard_spell and "cost_option" not in choices:
                options = offer.get("cost_options")
                if (isinstance(options, (list, tuple)) and len(options) == 1
                        and isinstance(options[0], Mapping) and options[0].get("id") == "normal"):
                    # The current offer matched the witnessed one. Submit its
                    # sole ordinary price explicitly, then let casting revalidate it.
                    choices = {**choices, "cost_option": "normal"}
            try:
                with observed_repeat_rollback(session.engine) if repeat_owns_rollback else nullcontext():
                    result = session.act(
                        f"pilot:{step.seat}", {"action_id": step.action_id, "choices": choices},
                        priority_window_holds=holds, shortcut_priority=scope,
                        _adjacent_state_hash=before_hash,
                    )
            except (GameRuleError, PermissionDenied, ValueError, ManaPlanError):
                if not repeat_owns_rollback:
                    raise
                return changed()
            if not result.ok:
                return changed()
            if mill_outcome is not None and not milled:
                milled = any(event.code == "card.mill" for event in session.state.events[len(before.events):])
            if (draw_outcome is not None or known_top_turn is not None) and not drawn:
                drawn = any(event.code in {"card.draw", "card.draw.private"}
                            for event in session.state.events[len(before.events):])
            # This private sequence owns all writes between native submissions.
            # The same state ends this command and starts the next one.
            before_hash = session.commands[-1]["after_state_hash"]
            index += 1
            if scope is not None:
                recorded = tuple(
                    row["seat"] for row in session.state.action_opportunities[opportunities:]
                    if row["outcome"] == "consented_shortcut"
                )
                if isinstance(scope, WitnessedPassRound):
                    expected = scope.order[len(before_passes) + 1:]
                elif isinstance(scope, WitnessedAnnouncementPass):
                    expected = scope.order
                else:
                    expected = () if scope.recast_card is not None or scope.mana_followup else scope.pass_order
                    if scope.leading_trigger_pass:
                        expected = expected[1:]
                if recorded != expected:
                    return changed()
                index += len(recorded)
                narrowed_boundary = (index == len(steps) and isinstance(scope, ObservedPriorityScope)
                                     and scope.next_ability is not None)
            if (mill_outcome is not None or choice_anchor or target_choice_anchor or token_spell_copy is not None
                    or clocked or allow_automatic_passes):
                automatic = [row for row in session.state.action_opportunities[opportunities:]
                             if row["outcome"] == "pass_only_auto_pass"]
                following = steps[index:index + len(automatic)]
                if (len(following) != len(automatic) or any(
                    row["meaningful_actions_exist"] or next_step.seat != row["seat"] or next_step.action_id != "pass"
                    or ((not next_step.automatic or
                         (row["turn_sequence"] - before.turn_sequence, row["phase"], row["step"]) != next_step.turn_clock)
                        if clocked else
                        (row["turn_sequence"], row["phase"], row["step"]) != (before.turn_sequence, before.phase, before.step))
                    for next_step, row in zip(following, automatic, strict=True)
                )):
                    return changed()
                index += len(automatic)
        after = session.state
        pending_matches = (mill_choice_boundary(after, steps[0].seat) if choice_anchor
                           else after.pending_decision is not None and after.pending_decision.kind == "priority")
        if target_choice_anchor:
            pending_matches = pending_trigger_target_boundary(after, steps[0].seat)
        if token_spell_copy is not None:
            pending_matches = token_spell_copy_boundary(after, steps[0].seat)
        accepted = (
            not after.game_over and pending_matches
            and (after.turn_sequence, after.phase, after.step, after.priority_player)
            == (before.turn_sequence + turn_advance, before.phase, before.step, before.priority_player)
            and after.active_seats() == before.active_seats()
            and not any(row["rng"]["consumed"] for row in session.commands[rollback.command_count:])
            and verify(before, after)
        )
        return _ObservedReplay(rollback, narrowed_boundary) if accepted else changed()
    finally:
        if not accepted:
            rollback.restore(session)


def _witnessed_announcement_pass(
    state: GameState, steps: tuple[_ObservedStep, ...], index: int,
) -> WitnessedAnnouncementPass | None:
    step = steps[index]
    action = step.offer.get("action")
    if step.kind != "priority" or action not in ("cast", "activate") or step.offer.get("mana_ability"):
        return None
    source = step.offer.get("card" if action == "cast" else "source")
    ability = step.offer.get("ability") if action == "activate" else None
    if type(source) is not str or not source or (action == "activate" and (type(ability) is not str or not ability)):
        return None
    order = _witnessed_pass_prefix(state, steps, index, step.seat)
    targets = observed_stack_targets(step.choices.get("targets"))
    if not order or targets is None:
        return None
    return WitnessedAnnouncementPass(
        order, action, source, ability, (state.turn_sequence, state.phase, state.step),
        state.priority_epoch, state.event_sequence, tuple(item.ref for item in state.stack), targets,
    )


def _witnessed_trigger_target_pass(
    state: GameState, steps: tuple[_ObservedStep, ...], index: int,
) -> ObservedPriorityScope | None:
    step = steps[index]
    if step.action_id != "choose" or not state.stack:
        return None
    item = state.stack[-1]
    if not item.source_object_id or not item.semantic_key or item.source_object_id not in state.cards:
        return None
    order = _witnessed_pass_prefix(state, steps, index, state.active_player)
    targets = observed_stack_targets(step.choices.get("targets"))
    if not order or targets is None:
        return None
    scope = ObservedPriorityScope(
        step.seat, order, state.turn_sequence, state.phase, state.step,
        tuple(entry.ref for entry in state.stack[:-1]), item.source_object_id,
        item.semantic_key, state.event_sequence, targets=targets, trigger_ref=item.ref, trigger_pass_prefix=True,
    )
    return scope if scope.matches_trigger_choice(state, step.seat, "choose", step.choices) else None


def _witnessed_pass_prefix(
    state: GameState, steps: tuple[_ObservedStep, ...], index: int, first_seat: str | None,
) -> tuple[str, ...]:
    natural_order = priority_order_from(state, first_seat)
    step = steps[index]
    order = []
    for seat, entry in zip(natural_order, steps[index + 1:]):
        if (entry.seat != seat or entry.action_id != "pass" or entry.kind != "priority" or entry.choices
                or entry.automatic or entry.turn_clock != step.turn_clock or entry.combat_step != step.combat_step):
            break
        order.append(seat)
    return tuple(order)


def _witnessed_pass_round(
    state: GameState, steps: tuple[_ObservedStep, ...], index: int,
) -> WitnessedPassRound | None:
    prior = tuple(state.priority_passes)
    remaining = len(state.active_seats()) - len(prior)
    following = steps[index:index + remaining]
    if remaining < 2 or len(following) != remaining:
        return None
    first = following[0]
    if any(step.kind != "priority" or step.action_id != "pass" or step.choices or step.automatic
           or step.turn_clock != first.turn_clock or step.combat_step != first.combat_step
           for step in following):
        return None
    order = (*prior, *(step.seat for step in following))
    if set(order) != set(state.active_seats()):
        return None
    return WitnessedPassRound(order, (state.turn_sequence, state.phase, state.step),
                              state.priority_epoch, tuple(item.ref for item in state.stack))


def _following_pass_order(
    state: GameState, steps: tuple[_ObservedStep, ...], first: int, seat: str,
) -> tuple[str, ...]:
    seats = state.active_seats()
    following = steps[first:first + len(seats)]
    order = tuple(entry.seat for entry in following)
    if (not order or order[0] != seat or set(order) != set(seats)
            or any(entry.action_id != "pass" or entry.choices for entry in following)):
        return ()
    return order


def _observed_untap_trigger_round(
    state: GameState, steps: tuple[_ObservedStep, ...], index: int,
) -> ObservedPriorityScope | None:
    step = steps[index]
    order = _following_pass_order(state, steps, index + 1, step.seat)
    boundary = untap_return_trigger_boundary(state, step.seat) if order else None
    if boundary is None:
        return None
    top, lower = boundary
    return ObservedPriorityScope(
        step.seat, order, state.turn_sequence, state.phase, state.step, lower,
        top.source_object_id, top.semantic_key, state.event_sequence,
        trigger_ref=top.ref, untap_trigger_pass=True,
    )


def _observed_ordered_trigger_round(
    state: GameState, steps: tuple[_ObservedStep, ...], index: int, refs: list[str],
) -> ObservedPriorityScope | None:
    step = steps[index]
    order = _following_pass_order(state, steps, index + 1, step.seat)
    boundary = ordered_trigger_boundary(state, step.seat, refs) if order else None
    if boundary is None:
        return None
    top, lower = boundary
    if not top.source_object_id or not top.source_ability_id:
        return None
    return ObservedPriorityScope(
        step.seat, order, state.turn_sequence, state.phase, state.step, lower,
        top.source_object_id, top.source_ability_id, state.event_sequence,
        trigger_ref=top.ref, ordered_trigger_pass=True,
    )


def _observed_mana_followup(
    state: GameState, steps: tuple[_ObservedStep, ...], index: int,
) -> ObservedPriorityScope | None:
    if state.stack or state.priority_passes or index + 1 >= len(steps):
        return None
    step, following = steps[index:index + 2]
    if (step.offer["action"] != "activate" or not step.offer.get("mana_ability")
            or step.seat != following.seat or following.kind != "priority" or following.offer["action"] != "activate"
            or not isinstance(step.offer.get("ability"), str) or not isinstance(following.offer.get("ability"), str)):
        return None
    sources = {card.ref: card.object_id for card in state.cards.values()
               if card.zone == "battlefield" and card.controller == step.seat and not card.face_down and not card.phased_out}
    source = sources.get(step.offer.get("source"))
    next_source = sources.get(following.offer.get("source"))
    if source is None or next_source is None:
        return None
    order = (step.seat, *(seat for seat in state.active_seats() if seat != step.seat))
    return ObservedPriorityScope(
        step.seat, order, state.turn_sequence, state.phase, state.step, (), source, step.offer["ability"],
        state.event_sequence, next_ability=following.offer["ability"], next_source=next_source, mana_followup=True,
    )


def _observed_trigger_pass_round(
    state: GameState, steps: tuple[_ObservedStep, ...], index: int,
) -> ObservedPriorityScope | None:
    if not state.stack or state.priority_passes:
        return None
    item = state.stack[-1]
    seats = state.active_seats()
    following = steps[index:index + len(seats)]
    order = tuple(step.seat for step in following)
    if (item.kind != "triggered_ability" or not item.source_object_id or not item.semantic_key
            or not order or order[0] != item.controller or set(order) != set(seats)
            or any(step.action_id != "pass" or step.choices for step in following)):
        return None
    return ObservedPriorityScope(
        item.controller, order, state.turn_sequence, state.phase, state.step,
        tuple(entry.ref for entry in state.stack[:-1]), item.source_object_id,
        item.semantic_key, state.event_sequence, targets=tuple(item.targets), trigger_ref=item.ref,
        leading_trigger_pass=True,
    )


def _observed_pass_round(
    state: GameState, steps: tuple[_ObservedStep, ...], index: int, *, continue_repeat: bool = False,
) -> ObservedPriorityScope | None:
    step = steps[index]
    cast = step.offer["action"] == "cast" and step.offer.get("from") == "graveyard"
    if step.offer.get("mana_ability"):
        return _observed_recast_followup(state, steps, index)
    if step.offer["action"] != "activate" and step.kind != "semantic.target" and not cast:
        return None
    targets = observed_stack_targets(step.choices.get("targets"))
    if targets is None:
        return None
    seats = set(state.active_seats())
    following = steps[index + 1:index + 1 + len(seats)]
    order = tuple(row.seat for row in following)
    if (not order or order[0] != step.seat or set(order) != seats
            or any(row.action_id != "pass" or row.choices for row in following)):
        return None
    if cast:
        source = next((card for card in state.cards.values() if card.ref == step.offer.get("card")), None)
        if targets or source is None or source.zone != "graveyard" or source.owner != step.seat or source.face_down:
            return None
        next_source = next_ability = None
        if continue_repeat and index + 1 + len(order) == len(steps):
            start = _observed_recast_followup(state, steps, 0, card_in_graveyard=True)
            if start is not None and start.recast_card == source.object_id:
                next_source, next_ability = start.source, start.ability
        return ObservedPriorityScope(
            step.seat, order, state.turn_sequence, state.phase, state.step,
            tuple(item.ref for item in state.stack), source.object_id, GRAVEYARD_SPELL,
            state.event_sequence, next_ability=next_ability, graveyard_spell=True, next_source=next_source,
        )
    if step.kind == "semantic.target":
        item = state.stack[-1] if state.stack else None
        decision = state.pending_decision
        if (item is None or decision is None or decision.payload_by_actor.get(step.seat, {}).get("stack") != item.ref
                or item.kind != "triggered_ability" or item.controller != step.seat
                or not item.source_object_id or not item.semantic_key or not item.context.get("trigger_target_selection_pending")):
            return None
        return ObservedPriorityScope(
            step.seat, order, state.turn_sequence, state.phase, state.step,
            tuple(entry.ref for entry in state.stack[:-1]), item.source_object_id,
            item.semantic_key, state.event_sequence, targets=targets, trigger_ref=item.ref,
        )
    source = next((card for card in state.cards.values() if card.ref == step.offer.get("source")), None)
    ability = step.offer.get("ability")
    if source is None or not isinstance(ability, str):
        return None
    next_ability = None
    next_index = index + 1 + len(order)
    if next_index < len(steps) or continue_repeat:
        following_activation = steps[next_index % len(steps)]
        if (following_activation.seat == step.seat and following_activation.offer.get("source") == source.ref
                and following_activation.offer.get("mana_ability") and not following_activation.choices.get("targets")):
            next_ability = following_activation.offer.get("ability")
    return ObservedPriorityScope(
        step.seat, order, state.turn_sequence, state.phase, state.step,
        tuple(item.ref for item in state.stack), source.object_id, ability, state.event_sequence, next_ability,
        targets=targets,
    )


def _observed_recast_followup(
    state: GameState, steps: tuple[_ObservedStep, ...], index: int, *, card_in_graveyard: bool = False,
) -> ObservedPriorityScope | None:
    if index + 1 >= len(steps):
        return None
    payment, cast = steps[index:index + 2]
    costs = payment.choices.get("cost_cards")
    if (
        payment.offer["action"] != "activate" or payment.kind != "priority"
        or cast.offer["action"] != "cast" or cast.offer.get("from") != "graveyard"
        or cast.seat != payment.seat or costs != [cast.offer.get("card")]
        or payment.choices.get("targets") or not isinstance(payment.offer.get("ability"), str)
    ):
        return None
    source = next((card for card in state.cards.values() if card.ref == payment.offer.get("source")), None)
    card = next((card for card in state.cards.values() if card.ref == cast.offer.get("card")), None)
    seats = state.active_seats()
    expected_zone = "graveyard" if card_in_graveyard else "battlefield"
    if (source is None or source.zone != "battlefield" or source.controller != payment.seat
            or card is None or card.zone != expected_zone or card.owner != payment.seat
            or (not card_in_graveyard and card.controller != payment.seat)
            or card.face_down or card.phased_out or card is source):
        return None
    return ObservedPriorityScope(
        payment.seat, (payment.seat, *(seat for seat in seats if seat != payment.seat)),
        state.turn_sequence, state.phase, state.step, tuple(item.ref for item in state.stack),
        source.object_id, payment.offer["ability"], state.event_sequence, recast_card=card.object_id,
    )


def _mana_cycle_gain(
    before: GameState, after: GameState, seat: str, *, paid_copy: PaidManaCopy | None = None,
) -> tuple[tuple[str, int], ...]:
    events = after.events[len(before.events):]
    if paid_copy is not None and public_paid_mana_copy(events, seat) != paid_copy:
        return ()
    if paid_copy is None and any(
        event.code != "decision.response" and (
            event.code not in _MANA_EVENTS or "spectator" not in event.visibility
        )
        for event in events
    ):
        return ()
    if any(
        getattr(before, field.name) != getattr(after, field.name)
        for field in fields(before) if field.name not in _CYCLE_JOURNAL_FIELDS and field.name != "players"
    ):
        return ()
    return _cycle_player_mana_gain(before, after, seat)


def _observed_mana_gain(before: GameState, after: GameState, cycle: _ManaCycle) -> tuple[tuple[str, int], ...]:
    if cycle.paid_copy is not None:
        return _mana_cycle_gain(before, after, cycle.proposer, paid_copy=cycle.paid_copy)
    return _mana_cycle_gain(before, after, cycle.proposer)


def _cycle_player_mana_gain(
    before: GameState, after: GameState, seat: str, *, ping: EntryPing | None = None,
) -> tuple[tuple[str, int], ...]:
    if before.players.keys() != after.players.keys():
        return ()
    gain = tuple(
        (color, after.players[seat].mana_pool[color] - before.players[seat].mana_pool[color])
        for color in MANA_COLORS if after.players[seat].mana_pool[color] != before.players[seat].mana_pool[color]
    )
    if not gain or any(amount <= 0 for _, amount in gain):
        return ()
    for player_seat, previous in before.players.items():
        latest = after.players[player_seat]
        if player_seat != seat and previous.mana_pool != latest.mana_pool:
            return ()
        loss = ping.amount if ping is not None and player_seat in ping.opponents else 0
        if latest.life != previous.life - loss:
            return ()
        if any(
            getattr(previous, field.name) != getattr(latest, field.name)
            for field in fields(previous) if field.name not in {"stats", "mana_pool", "life"}
        ):
            return ()
        if _cycle_player_stats(previous.stats, mana_owner=player_seat == seat) != _cycle_player_stats(
            latest.stats, mana_owner=player_seat == seat,
        ):
            return ()
    return gain


def _cycle_player_stats(stats: Mapping[str, Any], *, mana_owner: bool) -> dict[str, Any]:
    result = dict(stats)
    result.pop("decision_optimization", None)
    if mana_owner and "reversible_mana_activations" in result:
        result["reversible_mana_activations"] = [
            {key: value for key, value in row.items() if key != "priority_epoch"}
            for row in result["reversible_mana_activations"]
        ]
    return result


def _detached_session(session: CommanderSession, state: GameState | None = None) -> CommanderSession:
    from .engine import CommanderEngine
    from .session import _state_projector

    engine = CommanderEngine(session.card_db, (state or session.state).transaction_snapshot(), session.engine.semantics)
    return replace(session, engine=engine, projector=_state_projector(session.card_db, engine),
                   cursors={}, plans={}, commands=[], decisions=[])


def _certify_observed_cycle(
    session: CommanderSession, cycle: _ObservedCycle,
) -> _ObservedCycle | None:
    if isinstance(cycle, _KnownTopTurnCycle) or isinstance(cycle, _DeferredDamageCycle) and cycle.outcome is not None:
        return cycle
    if isinstance(cycle, _TokenSpellCopyCycle):
        return cycle
    if isinstance(cycle, _DrawCycle):
        return cycle
    if isinstance(cycle, _LifeCycle) and cycle.starts_at_choice:
        return cycle
    if isinstance(cycle, _RechargeCycle):
        # Offering the shortcut depends only on the two public receipts. Each
        # approved repeat is independently reproduced by the native engine.
        return cycle
    if isinstance(cycle, _MillCycle):
        # The two completed public receipts certify the offer. Inspecting a
        # future mill during certification could leak information via the offer.
        return cycle
    if isinstance(cycle, _SacrificeTokenCycle):
        reference = _detached_session(session)
        verified = replay_sacrifice_token_repeat(reference, cycle.witness, consented=frozenset(reference.state.active_seats()))
        return cycle if verified is not None else None
    if isinstance(cycle, _LinkedSpellCycle):
        reference = _detached_session(session)
        return cycle if replay_linked_spell_cycle(reference, cycle.plan, consented=frozenset(reference.state.active_seats())) else None
    reference = _detached_session(session)
    certified = None

    def verify(before: GameState, after: GameState) -> bool:
        nonlocal certified
        if isinstance(cycle, _ManaCycle):
            gain = _observed_mana_gain(before, after, cycle)
            if gain:
                certified = replace(cycle, gain=gain)
        elif isinstance(cycle, _TokenCycle):
            ping = observed_entry_ping(before, after, cycle.proposer)
            tokens = token_cycle_outcome(before, after, cycle.proposer, ping=ping)
            if tokens is not None:
                certified = replace(cycle, outcome=tokens)
        elif isinstance(cycle, _LifeCycle):
            life = public_life_cycle_outcome(before, after, cycle.proposer, cycle.target, _CYCLE_JOURNAL_FIELDS)
            if life is not None and (life.loss_trigger, life.gain_trigger) == cycle.trigger_witness:
                certified = replace(cycle, outcome=life)
        elif isinstance(cycle, _ExtraTurnCopyCycle):
            if verify_extra_turn_copy(before, after, cycle.proposer, cycle.outcome, _CYCLE_JOURNAL_FIELDS):
                certified = cycle
        elif isinstance(cycle, _BounceCycle):
            if verify_bounce_recast(before, after, cycle.proposer, cycle.outcome, _CYCLE_JOURNAL_FIELDS):
                certified = cycle
        elif isinstance(cycle, _BlinkCycle):
            ping = observed_entry_ping(before, after, cycle.proposer)
            blink = public_blink_cycle_outcome(
                before, after, cycle.proposer, cycle.object_id, _CYCLE_JOURNAL_FIELDS, ping,
            )
            gain = _cycle_player_mana_gain(before, after, cycle.proposer, ping=ping)
            if blink is not None and gain:
                certified = replace(cycle, gain=gain, outcome=blink, ping=ping)
        elif isinstance(cycle, _CounterTokenCycle):
            outcome = public_counter_token_outcome(
                before, after, cycle.proposer, cycle.object_id, _CYCLE_JOURNAL_FIELDS, cycle.trigger_witness,
            )
            if outcome is not None:
                certified = replace(cycle, outcome=outcome)
        elif isinstance(cycle, _DeferredDamageCycle):
            damage = deferred_damage_outcome(
                before, after, cycle.proposer, cycle.target, _CYCLE_JOURNAL_FIELDS, engine=reference.engine,
            )
            if damage is not None:
                certified = replace(cycle, outcome=damage)
        elif isinstance(cycle, _CombatCycle):
            combat = public_combat_cycle_outcome(before, after, cycle.proposer, _CYCLE_JOURNAL_FIELDS)
            if combat is not None:
                certified = replace(cycle, outcome=combat)
        else:
            recast = public_recast_cycle_outcome(before, after, cycle.proposer, cycle.object_id)
            if recast is not None:
                certified = replace(cycle, outcome=recast)
        return certified is not None

    if _replay_observed_priority_cycle(
        reference, cycle.steps, {}, consented=frozenset(reference.state.active_seats()), verify=verify,
        allow_candidate_growth=True,
        allow_automatic_passes=(isinstance(cycle, (_BounceCycle, _ExtraTurnCopyCycle))
                                or (isinstance(cycle, _ManaCycle) and cycle.paid_copy is not None)),
    ):
        return certified
    return None


def _activate_iteration(
    session: CommanderSession, proposal: _Proposal, iteration: int,
    holds: Mapping[str, PriorityWindowHolds], *, continuing: bool = False,
) -> _RollbackBoundary | None:
    pattern = proposal.pattern
    state = session.state
    if not _at_boundary(session.card_db, state, pattern):
        return None
    rollback = _RollbackBoundary.capture(session)
    before = rollback.state

    def act(seat: str, template: str, action: str, choices: dict[str, Any],
            *, scope: ShortcutPriorityScope | None = None) -> bool:
        if not any(row.get("id") == template and row.get("action") == action for row in _actions(session, seat)):
            return False
        return session.act(
            f"pilot:{seat}",
            {"action_id": template, "choices": choices, "reason": "Agreed loop shortcut"},
            client_command_id=f"loop-{proposal.id}-{iteration}-{len(session.commands)-rollback.command_count}",
            priority_window_holds=holds,
            shortcut_priority=scope,
        ).ok

    def matches_stack() -> bool:
        # Preserve the older stack exactly when the pilot demonstrates stacked iterations.
        stack = session.state.stack
        if stack[:len(before.stack)] != before.stack:
            return False
        return all(item.controller == pattern.proposer and (
            (item.kind == "activated_ability" and item.source_object_id in {pattern.ballista, pattern.feeder})
            or (item.kind == "triggered_ability" and item.source_object_id in {pattern.ballista, pattern.mikaeus})
        ) for item in stack[len(before.stack):])

    scope = ShortcutPriorityScope(
        pattern.proposer, tuple(state.active_seats()), before.turn_sequence, before.phase, before.step,
        tuple(item.ref for item in before.stack), pattern.ballista, pattern.feeder, pattern.mikaeus,
    )
    elimination_expected = before.players[pattern.target].life == 1
    accepted = False
    try:
        if not act(pattern.proposer, pattern.ping_action, "activate", {"targets": {pattern.target_group: [pattern.target]}},
                   scope=replace(scope, sacrifice_ability=pattern.sacrifice_action.rsplit(":", 1)[-1])):
            return None
        if not matches_stack() or not act(
            pattern.proposer, pattern.sacrifice_action, "activate",
            {"cost_cards": [session.state.cards[pattern.ballista].ref]},
            scope=replace(scope, next_ballista_ability=pattern.ping_action.rsplit(":", 1)[-1]) if continuing else scope,
        ):
            return None
        latest = session.state
        if not _iteration_boundary(session.card_db, before, latest, pattern, elimination_expected):
            return None
        if (latest.cards[pattern.feeder].counters.get(_COUNTER, 0)
                != before.cards[pattern.feeder].counters.get(_COUNTER, 0) + 1):
            return None
        events = latest.events[len(before.events):]
        damage = [event for event in events if event.code == "effect.damage"]
        allowed_events = _ALLOWED_EVENTS | ({"player.eliminated", "game.win", "control.change"} if elimination_expected else set())
        if (any(event.code not in allowed_events or "spectator" not in event.visibility
                for event in events if event.importance > 0)
                or len(damage) != 1 or damage[0].details.get("source") != latest.cards[pattern.ballista].ref
                or damage[0].details.get("target") != pattern.target):
            return None
        accepted = True
        return rollback
    finally:
        if not accepted:
            rollback.restore(session)


def _iteration_boundary(
    card_db, before: GameState, latest: GameState, pattern: _Pattern, elimination_expected: bool,
) -> bool:
    departed = {pattern.target} if elimination_expected else set()
    if set(latest.active_seats()) != set(before.active_seats()) - departed:
        return False
    def owned_by_departing_seat(object_id: str | None) -> bool:
        original = before.cards.get(object_id) if object_id is not None else None
        return original is not None and original.owner in departed

    changed_custody = {
        card.object_id for card in before.cards.values()
        if card.owner in departed or (card.zone == "battlefield" and card.controller in departed)
    }
    for object_id in changed_custody:
        card = latest.cards.get(object_id)
        if card is None:
            return False
        if owned_by_departing_seat(object_id):
            if card.zone != "outside":
                return False
        elif card.zone == "battlefield":
            if card.controller not in latest.active_seats() and not latest.game_over:
                return False
        elif card.zone != "exile":
            return False

    if latest.game_over:
        if not elimination_expected or latest.winner != pattern.proposer:
            return False
    else:
        older_stack = [
            item for item in before.stack
            if not owned_by_departing_seat(item.card_object_id)
            and (item.controller not in departed or item.card_object_id is not None)
        ]
        if latest.stack != older_stack or latest.phase != before.phase or latest.step != before.step:
            return False
        survivor = next(seat for seat in latest.active_seats() if seat != pattern.proposer)
        if not _at_boundary(card_db, latest, replace(pattern, target=survivor)):
            return False
    for seat, player in latest.players.items():
        previous = before.players[seat]
        if player.life != previous.life - (seat == pattern.target):
            return False
        if seat in departed:
            continue
        if player.mana_pool != previous.mana_pool:
            return False
        for zone, contents in player.zones.items():
            retained = [object_id for object_id in previous.zones[zone] if object_id not in changed_custody]
            unaffected = [object_id for object_id in contents if object_id not in changed_custody]
            if zone == "battlefield":
                if set(unaffected) != set(retained):
                    return False
            elif unaffected != retained:
                return False
    return True


@dataclass(frozen=True, slots=True)
class _Segment:
    target: str
    repeats: int


@dataclass(slots=True)
class _Proposal:
    pattern: _Pattern | _ObservedCycle
    revision: int
    maximum: int
    boundary: tuple[int, str | None]
    opponents: tuple[str, ...]
    eligible_targets: tuple[str, ...]
    display_steps: tuple[tuple[str, str, str | None], ...] = ()
    segments: tuple[_Segment, ...] = ()
    id: str = field(default_factory=lambda: uuid4().hex)
    repeat_count: int | None = None
    responses: dict[str, int] = field(default_factory=dict)
    wants_hold: set[str] = field(default_factory=set)
    hold_steps: dict[str, str] = field(default_factory=dict)
    reached_step: str | None = None
    stage: str = "offer"
    held: tuple[str, ...] = ()
    completed_repeats: int = 0
    reason: str | None = None
    intervention_checkpoint: tuple[int, dict[str, PriorityWindowHolds], GameState] | None = field(default=None, repr=False)
    library_interventions: dict[str, tuple[LoopIntervention, str | None]] = field(default_factory=dict, repr=False)

    def public(self) -> dict[str, Any]:
        pattern = self.pattern
        if isinstance(pattern, (_ManaCycle, _BlinkCycle, _LinkedSpellCycle, _BounceCycle)):
            outcome = {"kind": "mana", "mana_gain": dict(pattern.gain), "target": None}
            if isinstance(pattern, _LinkedSpellCycle) and pattern.plan.next_gain is not None:
                outcome["casts_per_repeat"] = 2
        elif isinstance(pattern, _TokenCycle):
            assert pattern.outcome is not None
            outcome = {"kind": "tokens", "tokens": list(pattern.outcome.names), "target": None}
        elif isinstance(pattern, _RecastCycle):
            outcome = {"kind": "recast", "recast_card": pattern.card_name, "target": None}
        elif isinstance(pattern, _LifeCycle):
            assert pattern.outcome is not None
            outcome = {"kind": "life", "target": pattern.target, "life_loss": pattern.outcome.loss,
                       "life_gain": pattern.outcome.gain}
        elif isinstance(pattern, _TokenSpellCopyCycle):
            outcome = {"kind": "tokens", "tokens": [pattern.outcome.token_name], "target": None}
        elif isinstance(pattern, _KnownTopTurnCycle):
            outcome = {"kind": "extra_turns", "target": pattern.proposer, "turns_per_repeat": 1, "advances_turns": True}
        elif isinstance(pattern, _ExtraTurnCopyCycle):
            outcome = {"kind": "extra_turns", "target": pattern.outcome.target, "turns_per_repeat": 1}
        elif isinstance(pattern, _DeferredDamageCycle):
            assert pattern.outcome is not None
            outcome = {"kind": "damage", "target": pattern.target, "life_loss": pattern.outcome.amount,
                       "deferred_abilities": len(pattern.outcome.pending), "queued_damage": pattern.outcome.queued_amount}
        elif isinstance(pattern, _DrawCycle):
            result = pattern.outcome
            outcome = {"kind": "draw", "target": result.target, "life_loss": result.damage, "draw_count": 1}
        elif isinstance(pattern, _RechargeCycle):
            result = pattern.outcome
            outcome = {"kind": "life", "target": result.target, "life_loss": result.damage, "life_gain": result.gain}
        elif isinstance(pattern, _CombatCycle):
            assert pattern.outcome is not None
            outcome = {"kind": "combat", "target": pattern.outcome.target, "life_loss": pattern.outcome.damage,
                       "life_gain": pattern.outcome.gain}
        elif isinstance(pattern, _MillCycle):
            outcome = {"kind": "mill", "target": pattern.outcome.target, "mill_count": pattern.outcome.count,
                       "life_loss": pattern.outcome.loss, "life_gain": pattern.outcome.gain}
        elif isinstance(pattern, _SacrificeTokenCycle):
            outcome = {"kind": "sacrifice_tokens", "target": None}
        elif isinstance(pattern, _CounterTokenCycle):
            assert pattern.outcome is not None
            outcome = {"kind": "counter_tokens", "tokens": [pattern.outcome.token_name], "target": None}
        else:
            outcome = {"target": pattern.target}
        if isinstance(pattern, (_BlinkCycle, _TokenCycle)) and pattern.ping is not None:
            outcome["entry_damage"] = {
                "source": pattern.ping.source, "amount": pattern.ping.amount,
                "opponents": list(pattern.ping.opponents),
            }
        return {
            "id": self.id, "revision": self.revision, "proposer": self.pattern.proposer,
            **outcome,
            "max_repeats": self.maximum,
            "repeat_count": self.repeat_count, "responses": dict(self.responses),
            "opponents": list(self.opponents), "eligible_targets": list(self.eligible_targets),
            "segments": [{"target": part.target, "repeats": part.repeats} for part in self.segments],
            "steps": [{"source": source, "description": description, **({"window": window} if window else {})}
                      for source, description, window in self.display_steps],
            "hold_steps": dict(self.hold_steps),
            "stage": self.stage, "held": list(self.held),
            "completed_repeats": self.completed_repeats, "reason": self.reason,
        }


class LoopShortcut:
    """Actor-owned consent and recording for a demonstrated priority sequence."""

    def __init__(self) -> None:
        self.version = 0
        self.proposal: _Proposal | None = None
        self._rejected: tuple[Any, ...] | None = None
        self._checked_revision: int | None = None

    def refresh(self, session: CommanderSession) -> None:
        if session.record_status not in {"created", "in_progress"}:
            if self.proposal is not None:
                self.proposal = None
                self.version += 1
            self._checked_revision = None
            return
        revision = session.state.revision
        current = session.state.pending_decision
        boundary = session.state.event_sequence, current.decision_id if current is not None else None
        if self.proposal is not None and (
            self.proposal.revision != revision or self.proposal.boundary != boundary
        ):
            self.proposal = None
            self.version += 1
        if self.proposal is None and self._checked_revision != revision:
            self._checked_revision = revision
            pattern = _detect_damage_cycle(session)
            if pattern is not None and pattern.key() == self._rejected:
                return
            if pattern is None:
                cycle = self._observed_candidate(session)
                if cycle is None:
                    return
                pattern = _certify_observed_cycle(session, cycle)
                if pattern is None:
                    return
            opponents = tuple(seat for seat in session.state.active_seats() if seat != pattern.proposer)
            if not isinstance(pattern, _Pattern):
                maximum, targets = _MAX_PLAN_REPEATS, ()
                if isinstance(pattern, _LifeCycle):
                    assert pattern.outcome is not None
                    maximum = min(maximum, (session.state.players[pattern.target].life - 1) // pattern.outcome.loss)
                    if maximum < 1:
                        return
                elif isinstance(pattern, _ExtraTurnCopyCycle):
                    maximum = min(maximum, pattern.outcome.safe_repeats(session.state, pattern.proposer))
                    if maximum < 1:
                        return
                elif isinstance(pattern, _DrawCycle):
                    maximum = min(maximum, pattern.outcome.safe_repeats(session.state, pattern.proposer))
                    if maximum < 1:
                        return
                elif isinstance(pattern, _DeferredDamageCycle):
                    assert pattern.outcome is not None
                    if pattern.outcome.amount:
                        maximum = min(maximum, (session.state.players[pattern.target].life - 1) // pattern.outcome.amount)
                        if maximum < 1:
                            return
                elif isinstance(pattern, _RechargeCycle):
                    result = pattern.outcome
                    maximum = min(maximum, (session.state.players[result.target].life - 1) // result.damage)
                    if maximum < 1:
                        return
                elif isinstance(pattern, (_BlinkCycle, _TokenCycle)) and pattern.ping is not None:
                    maximum = min(maximum, pattern.ping.safe_repeats(session.state))
                    if maximum < 1:
                        return
                elif isinstance(pattern, (_CombatCycle, _MillCycle)):
                    assert pattern.outcome is not None
                    maximum = min(maximum, pattern.outcome.safe_repeats(session.state))
                    if maximum < 1:
                        return
            else:
                maximum = min(_MAX_REPEATS, session.state.players[pattern.target].life)
                targets = self._eligible_targets(session, pattern, opponents)
            self.proposal = _Proposal(pattern, revision, maximum, boundary, opponents, targets,
                                      display_steps=self._display_steps(session.state, pattern))
            self.version += 1

    @staticmethod
    def _display_steps(state: GameState, pattern: _Pattern | _ObservedCycle) -> tuple[tuple[str, str, str | None], ...]:
        if isinstance(pattern, _DeferredDamageCycle):
            assert pattern.outcome is not None
            return tuple(
                (step.offer.get("source"), str(step.offer.get("label") or "Activate the demonstrated ability."), None)
                for step in pattern.steps if step.offer.get("action") == "activate"
            ) + (("", "Leave the newly queued abilities on the stack. Their choices remain open.", None),)
        if isinstance(pattern, _KnownTopTurnCycle):
            result = pattern.outcome
            return ((result.mana_source, "Produce the demonstrated mana.", None),
                    (result.turn_spell, "Resolve the spell to schedule the extra turn.", "before-turn-spell"),
                    (result.return_spell, "Resolve the spell to return the two permanents.", "before-return-spell"),
                    (result.hand_trigger[0], "Return the blink spell to hand.", "before-hand-return"),
                    (result.library_trigger[0], "Put the extra-turn spell on top of the library.", "before-top-return"),
                    (result.turn_spell, "Extra-turn upkeep, before drawing the known card.", "before-known-draw"),
                    *(("", label, window) for clock, (window, label) in _KNOWN_TURN_PHASE_WINDOWS.items()
                      if any(step.action_id == "pass" and step.turn_clock == clock for step in pattern.steps)))
        if isinstance(pattern, _TokenSpellCopyCycle):
            result = pattern.outcome
            spell = state.cards.get(state.stack[0].card_object_id)
            name = spell.printed_name if spell is not None else "the spell"
            specimen = token_spell_copy_specimen(state, result)
            target = "the creature that produced the trigger" if result.specimen is None else result.token_name
            return ((specimen.ref if specimen is not None else "", f"Copy {name} targeting {target}.", "before-token-spell-copy"),
                    (spell.ref if spell is not None else "", f"Create a hasty {result.token_name} token.",
                     "before-token-spell"))
        if isinstance(pattern, _ExtraTurnCopyCycle):
            result = pattern.outcome
            spell = state.cards.get(state.stack[0].card_object_id)
            name = spell.printed_name if spell is not None else "the spell"
            payment = "".join(f"{{{color}}}" * amount for color, amount in result.payment)
            return ((result.source, f"Spend {payment} to copy {name}.", "before-turn-copy"),
                    (spell.ref if spell is not None else "", f"Queue an extra turn for Seat {result.target}.", "before-extra-turn"))
        if isinstance(pattern, _BounceCycle):
            result = pattern.outcome
            names = {card.ref: card.printed_name for card in state.cards.values()
                     if card.ref in {result.source, result.alternate}}
            mana = "".join(f"{{{color}}}" * amount for color, amount in result.gain)
            return ((result.source, f"{{T}}: Add {mana}.", None),
                    (result.trigger_source, f"Return {names[result.source]} to its owner's hand.", "before-first-return"),
                    (result.alternate, f"Resolve {names[result.alternate]}.", "before-first-spell"),
                    (result.trigger_source, f"Return {names[result.alternate]} to its owner's hand.", "before-second-return"),
                    (result.source, f"Resolve {names[result.source]}.", "before-second-spell"))
        if isinstance(pattern, _ManaCycle) and pattern.paid_copy is not None:
            copy = pattern.paid_copy
            payment = "".join(f"{{{amount}}}" if color == "GENERIC" else f"{{{color}}}" * amount
                              for color, amount in copy.payment)
            mana = "".join(f"{{{color}}}" * amount for color, amount in copy.bundle)
            return ((copy.source, f"{{T}}: Add {mana}. Activate the untap ability.", None),
                    (copy.copier, f"Pay {payment} to copy the untap ability.", "before-copy-payment"),
                    (copy.source, f"Resolve the copy, then {{T}}: Add {mana}.", "before-copy"),
                    (copy.source, "Resolve the original untap ability.", "before-original"))
        if isinstance(pattern, _LinkedSpellCycle):
            original = state.cards[pattern.plan.original]
            mana = tuple((ref, f"Add {''.join(f'{{{color}}}' * amount for color, amount in bundle)}.", None)
                         for ref, _, bundle in pattern.plan.mana_actions)
            rows = (*mana, (pattern.plan.source, f"Activate to copy {original.printed_name}.", "before-copy"),
                    (original.ref, "Cast the linked copy. Resolve it to untap the demonstrated permanents.", "before-copied-spell"))
            if pattern.plan.next_gain is not None:
                rows += (*mana, (pattern.plan.source, f"Activate again to copy {original.printed_name}.", "before-copy-2"),
                         (original.ref, "Resolve the second copy to untap the demonstrated permanents.", "before-copied-spell-2"))
            return rows
        if isinstance(pattern, _SacrificeTokenCycle):
            plan = pattern.witness.plan
            visible = {card.ref: card.printed_name for card in state.cards.values() if card.zone == "battlefield"}
            if plan.auto_mana:
                return ((plan.source, f"Spend the Treasure for {{{plan.color}}} and sacrifice {visible[pattern.witness.replacement]}. "
                         f"Queue the ability targeting {visible[plan.target]}.", None),
                        (plan.trigger[0], "Create a new Treasure and replacement creature token.", "before-token-creation"))
            return ((plan.source, f"Spend {{{plan.color}}} and sacrifice {visible[pattern.witness.replacement]}. "
                      f"Queue the ability targeting {visible[plan.target]}.", None),
                    (plan.trigger[0], "Resolve the trigger and create a mana token and a replacement creature token.",
                     "before-token-creation"),
                    ("", f"Spend the mana token to restore {{{plan.color}}}. Leave the targeted ability on the stack.", None))
        if isinstance(pattern, _MillCycle):
            result = pattern.outcome
            return ((result.drain[0], f"Seat {result.target} loses {result.loss} life. "
                    f"Seat {pattern.proposer} gains {result.gain} life.", None if pattern.starts_at_choice else "before-drain"),
                    (result.mill[0], f"Mill {result.count} cards from Seat {result.target}'s library.", "before-mill"),
                    (result.drain[0], "Put the new triggers on the stack in the demonstrated order.", None))
        if isinstance(pattern, _CombatCycle):
            assert pattern.outcome is not None
            attack = next(step for step in pattern.steps if step.kind == "combat.attackers")
            attackers = tuple(attack.choices["attackers"])
            rows = []
            if any(step.combat_step == "beginning_combat" and step.action_id == "pass" for step in pattern.steps):
                rows.append(("", "Begin the extra combat phase.", "before-attacks"))
            rows.extend((ref, f"Attack Seat {pattern.outcome.target}.", None) for ref in attackers)
            rows.append((attackers[0], f"Deal {pattern.outcome.damage} combat damage.",
                         "before-damage" if any(step.combat_step == "declare_blockers" and step.action_id == "pass"
                                                for step in pattern.steps) else None))
            rows.extend((str(step.offer["source"]), str(step.offer["label"]).split(" — ", 1)[-1], None)
                        for step in pattern.steps if step.offer["action"] == "activate")
            return tuple(rows)
        if isinstance(pattern, _DrawCycle):
            result = pattern.outcome
            return ((result.source[0], f"Deal {result.damage} damage to Seat {result.target}.", "before-damage"),
                    (result.draw[0], f"Seat {pattern.proposer} draws a card.", "before-draw"))
        if isinstance(pattern, _RechargeCycle):
            result = pattern.outcome
            target_index = next(index for index, step in enumerate(pattern.steps) if step.kind == "semantic.target")
            source = next(card for card in state.cards.values() if card.ref == result.source)
            return ((result.source, f"Spend {result.count} {result.counter} counter to deal {result.damage} damage "
                     f"to Seat {result.target} and gain {result.gain} life.", "activation-0"),
                    (result.trigger, f"Restore {result.count} {result.counter} counter on {source.printed_name}.",
                     f"trigger-{target_index}"))
        if isinstance(pattern, _LifeCycle):
            assert pattern.outcome is not None
            outcome = pattern.outcome
            return ((outcome.loss_trigger[0], f"Seat {pattern.target} loses {outcome.loss} life.", "life-loss"),
                    (outcome.gain_trigger[0], f"Seat {pattern.proposer} gains {outcome.gain} life.", "life-gain"))
        if isinstance(pattern, _CounterTokenCycle):
            assert pattern.outcome is not None
            name = state.cards[pattern.object_id].printed_name
            return ((pattern.trigger_witness[0][0], f"Put a {pattern.outcome.counter} counter on {name}.", "counter-place"),
                    (pattern.trigger_witness[1][0], f"Create a {pattern.outcome.token_name}.", "counter-token"))
        if not isinstance(pattern, _Pattern):
            rows = []
            trigger_source = ""
            public_names = {card.ref: card.printed_name for card in state.cards.values()
                            if card.zone == "battlefield" and not card.face_down and not card.phased_out}
            for index, step in enumerate(pattern.steps):
                targets = step.choices.get("targets", [])
                groups = targets.values() if isinstance(targets, Mapping) else (targets,)
                chosen = tuple(ref for group in groups if isinstance(group, (list, tuple))
                               for ref in group if isinstance(ref, str))
                if step.offer["action"] == "activate":
                    source = str(step.offer["source"])
                    window = (f"activation-{index}" if not step.offer.get("mana_ability")
                              and index + 1 < len(pattern.steps) and pattern.steps[index + 1].action_id == "pass" else None)
                    label = str(step.offer["label"]).split(" — ", 1)[-1]
                    cost = step.offer.get("cost_summary") or {}
                    if isinstance(pattern, _RecastCycle) and step.choices.get("cost_cards"):
                        bundle = step.choices.get("mana_output")
                        mana = "".join(
                            f"{{{color}}}" * amount for color, amount in bundle.items()
                            if color in MANA_COLORS and type(amount) is int and amount > 0
                        ) if isinstance(bundle, Mapping) else ""
                        label = (
                            f"Sacrifice {pattern.card_name} to add {mana}."
                            if mana else f"Sacrifice {pattern.card_name}. {label}"
                        )
                    rows.append((source, f"{{T}}: {label}" if cost.get("tap") else label, window))
                    if isinstance(pattern, _TokenCycle) and pattern.outcome is not None:
                        trigger_source = next((ref for ref in chosen if public_names.get(ref) in pattern.outcome.names), source)
                elif isinstance(pattern, _RecastCycle) and step.offer["action"] == "cast":
                    rows.append((str(step.offer["card"]), "Cast from the graveyard.", f"cast-{index}"))
                elif isinstance(pattern, _TokenCycle) and step.kind == "semantic.target":
                    names = ", ".join(public_names[ref] for ref in chosen if ref in public_names)
                    window = f"trigger-{index}" if index + 1 < len(pattern.steps) and pattern.steps[index + 1].action_id == "pass" else None
                    rows.append((trigger_source, f"Target {names} with the trigger." if names else
                                 "Make the demonstrated target choice for the trigger.", window))
                elif step.trigger_order:
                    rows.append((trigger_role_display_ref(step.trigger_order[0][0]), "Order the demonstrated public triggers.", None))
                    if isinstance(pattern, _BlinkCycle) or (isinstance(pattern, _TokenCycle) and pattern.ping is not None):
                        for slot, identity in reversed(tuple(enumerate(step.trigger_order))):
                            description = ("Resolve the copied creature's trigger." if isinstance(pattern, _TokenCycle)
                                           else "Resolve the demonstrated return trigger.")
                            if pattern.ping is not None and identity[:2] == (pattern.ping.source, pattern.ping.program):
                                description = f"Deal {pattern.ping.amount} damage to each opponent."
                            rows.append((trigger_role_display_ref(identity[0]), description, f"return-trigger-{slot}"))
                elif isinstance(pattern, _BlinkCycle) and step.kind == "semantic.choice":
                    if "objects" in step.choices:
                        rows.append((state.cards[pattern.object_id].ref, "Untap the demonstrated lands.", None))
                    elif "cards" in step.choices:
                        assert pattern.outcome is not None
                        rows.append((pattern.outcome[0], "Restore the demonstrated creature pair.", None))
                elif isinstance(pattern, _TokenCycle) and step.kind == "semantic.choice":
                    option = step.choices.get("choice")
                    label = str(option).capitalize() if option in ("tap", "untap", "decline") else "Use the demonstrated option"
                    rows.append((trigger_source, f"{label}.", None))
            return tuple(rows)
        return (
            (state.cards[pattern.ballista].ref, "Put the damage ability on the stack.", None),
            (state.cards[pattern.feeder].ref, "Sacrifice Walking Ballista to activate the counter ability.", None),
            (state.cards[pattern.mikaeus].ref, "Resolve undying and return Walking Ballista with a +1/+1 counter.", "undying"),
            (state.cards[pattern.feeder].ref, "Resolve the counter ability.", "counter"),
            (state.cards[pattern.ballista].ref, "Resolve the damage ability and deal 1 damage.", "damage"),
        )

    def _observed_candidate(self, session: CommanderSession) -> _ObservedCycle | None:
        state = session.state
        seat = state.priority_player or (state.stack[-1].controller if state.stack else None)
        if seat is None or seat not in state.active_seats() or any(
            current_turn_controller(state, actor) for actor in state.active_seats()
        ):
            return None
        mill = _observed_growing_mill_witness(session, seat)
        if mill is not None:
            return mill if mill.key() != self._rejected else None
        if state.priority_player is None:
            cycle = (_observed_life_cycle(session, seat) or _observed_draw_cycle(session, seat)
                     or _observed_token_spell_copy(session, seat))
            return cycle if cycle is not None and cycle.key() != self._rejected else None
        linked = observed_linked_spell_cycle(session, seat)
        if linked is not None:
            cycle = _LinkedSpellCycle(state.turn_sequence, seat, linked)
            return cycle if cycle.key() != self._rejected else None
        sacrifice = observed_sacrifice_token_cycle(session, seat)
        if sacrifice is not None:
            cycle = _SacrificeTokenCycle(state.turn_sequence, seat, sacrifice)
            return cycle if cycle.key() != self._rejected else None
        if state.phase == "combat":
            combat = _observed_combat_witness(session)
            if combat:
                candidate = _CombatCycle(state.turn_sequence, seat, combat)
                return candidate if candidate.key() != self._rejected else None
        recharge = _observed_recharge_cycle(session, seat)
        if recharge is not None:
            return recharge if recharge.key() != self._rejected else None
        life = _observed_life_cycle(session, seat)
        if life is not None:
            return life if life.key() != self._rejected else None
        counter_tokens = _observed_counter_token_cycle(session, seat)
        if counter_tokens is not None:
            return counter_tokens if counter_tokens.key() != self._rejected else None
        full_turn = _observed_known_top_turn(session, seat)
        if full_turn is not None:
            return full_turn if full_turn.key() != self._rejected else None
        steps = _observed_priority_cycle(session)
        extra_turn = _observed_extra_turn_copy(state, seat, steps)
        if extra_turn is not None:
            return extra_turn if extra_turn.key() != self._rejected else None
        bounce = _observed_bounce_cycle(state, seat, steps)
        if bounce is not None:
            return bounce if bounce.key() != self._rejected else None
        paid_copy = _observed_paid_mana_cycle(state, seat, steps)
        if paid_copy is not None:
            return paid_copy if paid_copy.key() != self._rejected else None
        mana = any(step.offer.get("mana_ability") for step in steps)
        tokens = any(event.code == "token.create" and event.actor == seat for event in state.events[-50:])
        if (state.stack and state.stack[-1].kind == "activated_ability" and state.stack[-1].controller == seat
                and steps and all(step.kind == "priority" and step.offer.get("action") in {"activate", "pass"}
                                  for step in steps)):
            targets = set()
            for step in steps:
                groups = step.choices.get("targets")
                if isinstance(groups, Mapping):
                    targets.update(target for group in groups.values() if isinstance(group, (list, tuple))
                                   for target in group if type(target) is str and target in state.active_seats() and target != seat)
            if len(targets) == 1:
                candidate = _DeferredDamageCycle(state.turn_sequence, seat, steps, targets.pop())
                if candidate.key() != self._rejected and (verified := _certify_observed_cycle(session, candidate)):
                    return verified
        if not (mana or tokens):
            return None
        public_sources = {
            card.ref for card in state.cards.values()
            if card.zone == "battlefield" and not card.face_down and not card.phased_out
        }
        casts = [step for step in steps if step.offer["action"] == "cast"]
        if casts:
            if len(casts) != 1 or not mana or any(step.offer["action"] not in {"activate", "cast", "pass"}
                                                  for step in steps):
                return None
            cast, = casts
            card = next((card for card in state.cards.values() if card.ref == cast.offer.get("card")), None)
            if (cast.offer.get("from") != "graveyard" or card is None or card.ref not in public_sources
                    or any(step.offer["action"] == "activate" and step.offer.get("source") not in public_sources
                           for step in steps)):
                return None
            candidate = _RecastCycle(state.turn_sequence, seat, steps, card.object_id, card.printed_name)
            return candidate if candidate.key() != self._rejected else None
        if mana and any(step.trigger_order for step in steps):
            nonmana = [step for step in steps if step.offer["action"] == "activate" and not step.offer.get("mana_ability")]
            if len(nonmana) == 1:
                returning = next((card for card in state.cards.values()
                                  if card.ref in public_sources and card.ref == nonmana[0].offer.get("source")), None)
                if returning is not None:
                    candidate = _BlinkCycle(state.turn_sequence, seat, steps, returning.object_id)
                    return candidate if candidate.key() != self._rejected else None
        if not any(step.offer["action"] == "activate" for step in steps) or any(
            (step.offer["action"] == "activate" and step.offer.get("source") not in public_sources)
            or step.offer["action"] not in {"pass", "activate", "choose", "order"}
            or (step.trigger_order and not tokens)
            or (step.offer["action"] == "choose" and (not tokens or step.kind == "priority"))
            for step in steps
        ):
            return None
        candidate = _TokenCycle(state.turn_sequence, seat, steps) if tokens and not mana else _ManaCycle(
            state.turn_sequence, seat, steps,
        )
        return candidate if candidate.key() != self._rejected else None

    @staticmethod
    def _eligible_targets(session: CommanderSession, pattern: _Pattern, opponents: tuple[str, ...]) -> tuple[str, ...]:
        offer = next((row for row in _actions(session, pattern.proposer) if row.get("id") == pattern.ping_action), None)
        if offer is None:
            return ()
        target_groups = (offer.get("target_schema") or {}).get("groups") or []
        legal = next((group.get("legal_refs") or [] for group in target_groups if group.get("id") == pattern.target_group), [])
        return tuple(seat for seat in opponents if seat in legal and session.state.players[seat].life > 0)

    def view(self, session: CommanderSession, principal: str | None) -> dict[str, Any] | None:
        if principal is None or not principal.startswith("pilot:") or principal[6:] not in session.state.active_seats():
            return None
        self.refresh(session)
        return self.proposal.public() if self.proposal is not None else None

    def reject(self) -> None:
        if self.proposal is not None:
            self._rejected = self.proposal.pattern.key()
            self.proposal = None
            self.version += 1

    @staticmethod
    def _intervention_available(state: GameState, session: CommanderSession, seat: str, intervention: LoopIntervention) -> bool:
        from .engine import CommanderEngine
        from .rules.action_catalog import visible_decision_payload

        if (intervention.source_ref is None or seat not in state.active_seats()
                or current_turn_controller(state, seat) is not None):
            return False
        state = state.transaction_snapshot()
        state.priority_player = seat
        state.pending_decision = None
        engine = CommanderEngine(session.card_db, state, session.engine.semantics)
        hints = visible_decision_payload(state, seat, {"legal": engine._priority_action_hints(seat)})["legal"]
        strategic_activations = {(row["s"], row["a"]) for row in hints["abilities"]}
        matches = [
            offer for offer in hints["actions"]
            if intervention.source_ref in (offer.get("source"), offer.get("card"))
            and (intervention.action_id is None or offer["id"] == intervention.action_id)
            and offer["action"] not in {"pass", "concede", "undo_mana", "play_land"}
            and (offer["action"] != "activate" or (offer.get("source"), offer.get("ability")) in strategic_activations)
        ]
        return len(matches) == 1

    def _verify_intervention(
        self, session: CommanderSession, proposal: _Proposal, seat: str, count: int,
        intervention: LoopIntervention, holds: Mapping[str, PriorityWindowHolds], *, window: str | None = None,
    ) -> str | None:
        if (intervention.source_ref is None or count > min(proposal.responses.values(), default=proposal.repeat_count)
                or not any(card.ref == intervention.source_ref for card in session.state.cards.values())):
            return None
        if isinstance(proposal.pattern, (_MillCycle, _DrawCycle, _KnownTopTurnCycle)) and count:
            # A later library action can change what the pilot is allowed to know.
            return None
        next_repeat = intervention.next_repeat or window is not None
        if not next_repeat and isinstance(proposal.pattern, _TokenSpellCopyCycle):
            return None
        if not next_repeat and isinstance(proposal.pattern, _DrawCycle):
            return None
        if not next_repeat and isinstance(proposal.pattern, (_MillCycle, _LifeCycle)) and proposal.pattern.starts_at_choice:
            return None
        if not count and not next_repeat:
            return "boundary" if self._intervention_available(session.state, session, seat, intervention) else None
        if next_repeat and count >= proposal.repeat_count:
            return None
        checkpoint = proposal.intervention_checkpoint
        cached_state = checkpoint[2] if checkpoint is not None and checkpoint[:2] == (count, holds) else None
        reference = _detached_session(session, cached_state)
        if count and cached_state is None:
            prefix = replace(proposal, responses=dict.fromkeys(proposal.opponents, count),
                             wants_hold=set(), stage="executing")
            LoopShortcut().execute_approved(reference, prefix, holds)
            if prefix.completed_repeats != count or prefix.reason is not None:
                return None
            proposal.intervention_checkpoint = count, dict(holds), reference.state.transaction_snapshot()
        if not next_repeat:
            return "boundary" if self._intervention_available(reference.state, reference, seat, intervention) else None
        verified_window = None

        def verify_window(actor: str, candidate: str) -> bool:
            nonlocal verified_window
            if actor != seat or (window is not None and candidate != window) or not self._intervention_available(
                reference.state, reference, seat, intervention,
            ):
                return False
            verified_window = candidate
            return True

        self._walk_next_repeat(reference, proposal, count, verify_window)
        return verified_window

    @_capability_validation_snapshot()
    def _walk_next_repeat(
        self, reference: CommanderSession, proposal: _Proposal, count: int,
        at_window: Callable[[str, str], bool], *, allow_known_draw: bool = False,
    ) -> bool:
        from .turn_priority_model import PriorityWindowHolds

        preserve = {actor: PriorityWindowHolds((), True) for actor in reference.state.active_seats()}

        def act(actor: str, action_id: str, choices: Mapping[str, Any], *, kind: str = "priority") -> bool:
            return any(row["id"] == action_id for row in _actions(reference, actor, decision_kind=kind)) and reference.act(
                f"pilot:{actor}", {"action_id": action_id, "choices": choices}, priority_window_holds=preserve,
            ).ok

        pattern = proposal.pattern
        if isinstance(pattern, _LinkedSpellCycle):
            reached = False

            def stop_at_spell_window(actor: str, window: str) -> bool:
                nonlocal reached
                reached = at_window(actor, window)
                return reached

            replay_linked_spell_cycle(reference, pattern.plan, consented=frozenset(preserve), at_window=stop_at_spell_window)
            return reached
        if isinstance(pattern, _SacrificeTokenCycle):
            witness = current_sacrifice_token_witness(reference, pattern.witness)
            if witness is None:
                return False
            reached = False

            def stop_at_token_window(actor: str, window: str) -> bool:
                nonlocal reached
                reached = at_window(actor, window)
                return reached

            replay_sacrifice_token_repeat(reference, witness, consented=frozenset(preserve), at_window=stop_at_token_window)
            return reached
        if isinstance(pattern, (_CombatCycle, _MillCycle)):
            found = False

            def stop_at_window(actor: str, window: str) -> bool:
                nonlocal found
                found = at_window(actor, window)
                return found

            _replay_observed_priority_cycle(
                reference, pattern.steps, preserve, consented=frozenset(preserve), verify=lambda *_: False,
                at_window=stop_at_window, mill_outcome=pattern.outcome if isinstance(pattern, _MillCycle) else None,
            )
            return found
        if not isinstance(pattern, _Pattern):
            window = None
            announced_trigger = None
            lower_stack = tuple(item.ref for item in reference.state.stack)
            initial_events = len(reference.state.events)
            initial_turn = reference.state.turn_sequence
            copy_specimen = None
            if isinstance(pattern, _TokenSpellCopyCycle):
                copy_specimen = token_spell_copy_specimen(reference.state, pattern.outcome)
                if copy_specimen is None:
                    return False
            if isinstance(pattern, _RechargeCycle):
                result = pattern.outcome
                target_life = reference.state.players[result.target].life
                proposer_life = reference.state.players[pattern.proposer].life
            allowed_events = (
                (TOKEN_CYCLE_EVENTS | {"effect.damage"} if pattern.ping else TOKEN_CYCLE_EVENTS)
                if isinstance(pattern, _TokenCycle)
                else RECAST_CYCLE_EVENTS if isinstance(pattern, _RecastCycle)
                else LIFE_CYCLE_EVENTS if isinstance(pattern, _LifeCycle)
                else (BLINK_CYCLE_EVENTS | {"effect.damage"} if pattern.ping else BLINK_CYCLE_EVENTS)
                if isinstance(pattern, _BlinkCycle)
                else COUNTER_TOKEN_EVENTS if isinstance(pattern, _CounterTokenCycle)
                else DRAW_CYCLE_EVENTS if isinstance(pattern, _DrawCycle)
                else RECHARGE_CYCLE_EVENTS if isinstance(pattern, _RechargeCycle)
                else KNOWN_TOP_TURN_EVENTS if isinstance(pattern, _KnownTopTurnCycle)
                else TOKEN_SPELL_COPY_EVENTS if isinstance(pattern, _TokenSpellCopyCycle)
                else EXTRA_TURN_COPY_EVENTS if isinstance(pattern, _ExtraTurnCopyCycle)
                else BOUNCE_RECAST_EVENTS if isinstance(pattern, _BounceCycle)
                else COPY_MANA_EVENTS if isinstance(pattern, _ManaCycle) and pattern.paid_copy is not None
                else _MANA_EVENTS
            )
            stack_kind = "activated_ability"
            has_return_order = (isinstance(pattern, _BlinkCycle)
                                or (isinstance(pattern, _TokenCycle) and pattern.ping is not None))
            return_order = next((step.trigger_order for step in pattern.steps if step.trigger_order), ()) if has_return_order else ()
            for index, step in enumerate(pattern.steps):
                state = reference.state
                if not step.matches_clock(state, initial_turn):
                    return False
                if isinstance(pattern, _KnownTopTurnCycle) and not known_top_turn_draw_ready(
                    state, state.events[initial_events:], pattern.proposer, pattern.outcome,
                ):
                    return False
                offer = next((row for row in _actions(reference, step.seat, decision_kind=step.kind)
                              if row["id"] == step.action_id), None)
                pass_offer = (offer is not None and offer.get("action") == "pass"
                              and step.offer == {"id": "pass", "action": "pass"} and not step.choices)
                if offer is None or (not pass_offer and _demonstrated_payload(offer) != _demonstrated_payload(step.offer)):
                    return False
                ordered_trigger = None
                if return_order and step.action_id == "pass" and state.stack:
                    item = state.stack[-1]
                    source = state.cards.get(item.source_object_id)
                    identity = ((trigger_role_source(state, source), item.semantic_key, item.context.get("event"))
                                if source is not None else None)
                    if (item.kind == "triggered_ability" and item.controller == pattern.proposer
                            and not item.context.get("trigger_target_selection_pending") and identity in return_order
                            and tuple(item.ref for item in state.stack[:len(lower_stack)]) == lower_stack):
                        ordered_trigger = item.ref
                        if at_window(step.seat, f"return-trigger-{return_order.index(identity)}"):
                            return True
                if isinstance(pattern, _KnownTopTurnCycle) and step.action_id == "pass":
                    result = pattern.outcome
                    state = reference.state
                    name = None
                    if state.stack:
                        item = state.stack[-1]
                        if item.controller != pattern.proposer:
                            return False
                        if item.kind == "spell":
                            card = state.cards.get(item.card_object_id)
                            if card is not None and card.ref == result.turn_spell and tuple(item.targets) == result.turn_targets:
                                name = "before-turn-spell"
                            elif card is not None and card.ref == result.return_spell and item.targets == list(result.blink_targets):
                                name = "before-return-spell"
                        elif item.kind == "triggered_ability" and not item.context.get("trigger_target_selection_pending"):
                            card = state.cards.get(item.source_object_id)
                            identity = (card.ref, item.semantic_key) if card is not None else None
                            if identity == result.hand_trigger and item.targets == [result.return_spell]:
                                name = "before-hand-return"
                            elif identity == result.library_trigger and item.targets == [result.turn_spell]:
                                name = "before-top-return"
                    elif (state.turn_sequence == initial_turn + 1 and state.phase == "beginning" and state.step == "upkeep"
                          and state.current_turn.extra and state.current_turn.source == result.turn_spell):
                        name = "before-known-draw"
                    elif not state.stack:
                        phase_window = _KNOWN_TURN_PHASE_WINDOWS.get(step.turn_clock)
                        if phase_window is not None:
                            name = phase_window[0]
                    if name is not None and at_window(step.seat, name):
                        return True
                    if step.automatic:
                        opportunity = state.action_opportunities[-1] if state.action_opportunities else {}
                        if (state.pending_decision is None
                                or opportunity.get("decision_id") != state.pending_decision.decision_id
                                or opportunity.get("meaningful_actions_exist") is not False):
                            return False
                    if (not allow_known_draw and name == "before-known-draw"
                            and len(state.priority_passes) + 1 == len(state.active_seats())):
                        # This inspection ends at the last priority window
                        # before the draw. Leave the draw to approved play.
                        return False
                elif isinstance(pattern, _ManaCycle) and pattern.paid_copy is not None and step.action_id == "pass":
                    stack = reference.state.stack
                    copy = pattern.paid_copy
                    events = reference.state.events[initial_events:]
                    original = next((event.details for event in events if event.code == "stack.activate"), {})
                    if (not stack or stack[0].ref != original.get("stack")
                            or (original.get("source"), original.get("ability")) != (copy.source, copy.untap_ability)):
                        return False
                    if len(stack) == 1:
                        copy_window = "before-original"
                    elif len(stack) == 2 and stack[1].kind == "triggered_ability" and stack[1].semantic_key == copy.copy_program:
                        source = reference.state.cards.get(stack[1].source_object_id)
                        if source is None or source.ref != copy.copier:
                            return False
                        copy_window = "before-copy-payment"
                    elif len(stack) == 2 and any(event.code == "stack.copy" and event.details.get("source_stack") == stack[0].ref
                                                 and event.details.get("copy_stack") == stack[1].ref for event in events):
                        copy_window = "before-copy"
                    else:
                        return False
                    if at_window(step.seat, copy_window):
                        return True
                elif isinstance(pattern, _TokenSpellCopyCycle) and step.action_id == "pass":
                    result = pattern.outcome
                    stack = reference.state.stack
                    if len(stack) != 2 or stack[0].ref != result.original or stack[1].controller != pattern.proposer:
                        return False
                    item = stack[1]
                    if (item.kind == "triggered_ability" and item.semantic_key == result.trigger_program
                            and item.targets == [result.original] and not item.context.get("trigger_target_selection_pending")):
                        name = "before-token-spell-copy"
                    elif item.kind == "spell_copy" and item.targets == [copy_specimen.ref] and any(
                        event.code == "stack.copy" and event.details.get("source_stack") == result.original
                        and event.details.get("copy_stack") == item.ref for event in reference.state.events[initial_events:]
                    ):
                        name = "before-token-spell"
                    else:
                        return False
                    if at_window(step.seat, name):
                        return True
                elif isinstance(pattern, _ExtraTurnCopyCycle) and step.action_id == "pass":
                    outcome = pattern.outcome
                    stack = reference.state.stack
                    if len(stack) != 2 or stack[0].ref != outcome.original or stack[1].controller != pattern.proposer:
                        return False
                    item = stack[1]
                    if item.kind == "activated_ability":
                        card = reference.state.cards.get(item.source_object_id)
                        if card is None or card.ref != outcome.source or item.targets != [outcome.original]:
                            return False
                        name = "before-turn-copy"
                    elif item.kind == "spell_copy" and item.targets == [outcome.target] and any(
                        event.code == "stack.copy" and event.details.get("source_stack") == outcome.original
                        and event.details.get("copy_stack") == item.ref for event in reference.state.events[initial_events:]
                    ):
                        name = "before-extra-turn"
                    else:
                        return False
                    if at_window(step.seat, name):
                        return True
                elif isinstance(pattern, _BounceCycle) and step.action_id == "pass":
                    result = pattern.outcome
                    stack = reference.state.stack
                    if len(stack) not in (1, 2) or stack[0].kind != "spell" or stack[0].controller != pattern.proposer:
                        return False
                    spell = reference.state.cards.get(stack[0].card_object_id)
                    if spell is None or spell.ref not in (result.source, result.alternate):
                        return False
                    first = spell.ref == result.alternate
                    which = "first" if first else "second"
                    if len(stack) == 2:
                        trigger = stack[1]
                        origin = reference.state.cards.get(trigger.source_object_id)
                        target = result.source if first else result.alternate
                        if (origin is None or (origin.ref, trigger.semantic_key) != (result.trigger_source, result.trigger_program)
                                or trigger.kind != "triggered_ability" or trigger.controller != pattern.proposer
                                or trigger.targets != [target] or trigger.context.get("trigger_target_selection_pending")):
                            return False
                        name = f"before-{which}-return"
                    else:
                        name = f"before-{which}-spell"
                    if at_window(step.seat, name):
                        return True
                elif isinstance(pattern, _DrawCycle) and step.action_id == "pass":
                    if len(reference.state.stack) != 1:
                        return False
                    item = reference.state.stack[0]
                    source = reference.state.cards.get(item.source_object_id)
                    result = pattern.outcome
                    trigger = (source.ref, item.semantic_key) if source is not None else None
                    if (item.kind != "triggered_ability" or item.controller != pattern.proposer
                            or trigger not in (result.source, result.draw)
                            or (trigger == result.source and item.targets != [result.target])
                            or item.context.get("trigger_target_selection_pending")):
                        return False
                    if at_window(step.seat, "before-damage" if trigger == result.source else "before-draw"):
                        return True
                elif isinstance(pattern, (_LifeCycle, _CounterTokenCycle)) and step.action_id == "pass":
                    assert pattern.outcome is not None
                    if len(reference.state.stack) != 1:
                        return False
                    current = reference.state.stack[0]
                    source = reference.state.cards.get(current.source_object_id)
                    trigger = (source.ref, current.semantic_key) if source is not None else None
                    if (current.kind != "triggered_ability" or current.controller != pattern.proposer
                            or trigger not in pattern.trigger_witness):
                        return False
                    windows = ("life-loss", "life-gain") if isinstance(pattern, _LifeCycle) else ("counter-place", "counter-token")
                    if at_window(step.seat, windows[pattern.trigger_witness.index(trigger)]):
                        return True
                elif (step.action_id == "pass" and window is not None
                      and (ordered_trigger is None or ordered_trigger == announced_trigger)):
                    added = state.stack[len(lower_stack):]
                    top = added[-1] if added else None
                    if (tuple(item.ref for item in state.stack[:len(lower_stack)]) != lower_stack
                            or top is None or (len(added) != 1 and ordered_trigger is None)
                            or (announced_trigger is None and top.kind != stack_kind)
                            or (isinstance(pattern, _RecastCycle) and stack_kind == "spell"
                                and top.card_object_id != pattern.object_id)
                            or (announced_trigger is not None and (
                                top.kind != "triggered_ability" or top.ref != announced_trigger
                                or top.context.get("trigger_target_selection_pending")
                            ))
                            or top.controller != pattern.proposer):
                        return False
                    if isinstance(pattern, _RechargeCycle):
                        item = top
                        source = reference.state.cards.get(item.source_object_id)
                        outcome = pattern.outcome
                        if announced_trigger is None:
                            matches = source is not None and source.ref == outcome.source and item.targets == [outcome.target]
                        else:
                            matches = (source is not None and source.ref == outcome.trigger
                                       and item.semantic_key == outcome.program and item.targets == [outcome.source]
                                       and reference.state.players[outcome.target].life == target_life - outcome.damage
                                       and reference.state.players[pattern.proposer].life == proposer_life + outcome.gain)
                        if not matches:
                            return False
                    if at_window(step.seat, window):
                        return True
                elif step.action_id != "pass":
                    window = f"activation-{index}" if step.offer["action"] == "activate" and not step.offer.get("mana_ability") else None
                    announced_trigger = None
                    stack_kind = "activated_ability"
                    if isinstance(pattern, _RecastCycle) and step.offer["action"] == "cast":
                        window = f"cast-{index}"
                        stack_kind = "spell"
                    if isinstance(pattern, (_TokenCycle, _RechargeCycle)) and step.kind == "semantic.target":
                        decision = reference.state.pending_decision
                        announced_trigger = decision.payload_by_actor[step.seat].get("stack") if decision else None
                        if announced_trigger:
                            window = f"trigger-{index}"
                choices = rebind_trigger_order(reference.state, step.seat, step.trigger_order) if step.trigger_order else step.choices
                if isinstance(pattern, _TokenSpellCopyCycle) and step.kind == "semantic.choice":
                    if not token_spell_copy_retarget_open(reference.state, step.seat, pattern.outcome):
                        return False
                    if pattern.outcome.specimen is None:
                        choices = {**choices, "targets": [copy_specimen.ref]}
                if choices is None or not act(step.seat, step.action_id, choices, kind=step.kind):
                    return False
                for event in reference.state.events[initial_events:]:
                    if event.code == "decision.response":
                        continue
                    if (allow_known_draw and isinstance(pattern, _KnownTopTurnCycle)
                            and event.code == "card.draw.private" and event.actor == pattern.proposer
                            and event.details.get("objects") == [pattern.outcome.turn_spell]):
                        continue
                    if event.code not in allowed_events or "spectator" not in event.visibility:
                        return False
            return False

        for segment in proposal.segments:
            if count < segment.repeats:
                pattern = replace(pattern, target=segment.target)
                break
            count -= segment.repeats
        else:
            return False
        if not _at_boundary(reference.card_db, reference.state, pattern):
            return False
        phase_step = reference.state.phase, reference.state.step
        lower_stack = tuple(item.ref for item in reference.state.stack)
        initial_events = len(reference.state.events)
        if not act(pattern.proposer, pattern.ping_action, {"targets": {pattern.target_group: [pattern.target]}}):
            return False
        if not act(pattern.proposer, pattern.sacrifice_action, {"cost_cards": [reference.state.cards[pattern.ballista].ref]}):
            return False
        windows = {
            ("triggered_ability", pattern.mikaeus): "undying",
            ("triggered_ability", pattern.ballista): "undying",
            ("activated_ability", pattern.feeder): "counter",
            ("activated_ability", pattern.ballista): "damage",
        }
        # This cycle places at most three new stack objects. Never pass the older stack.
        for _ in range(3 * len(preserve)):
            current = reference.state
            if (len(current.stack) <= len(lower_stack)
                    or tuple(item.ref for item in current.stack[:len(lower_stack)]) != lower_stack
                    or current.turn_sequence != pattern.turn or (current.phase, current.step) != phase_step):
                return False
            if any(event.code not in _ALLOWED_EVENTS or "spectator" not in event.visibility
                   for event in current.events[initial_events:] if event.importance > 0):
                return False
            above = current.stack[len(lower_stack):]
            keys = [(item.kind, item.source_object_id) for item in above]
            if (tuple(windows.get(key) for key in keys) != ("damage", "counter", "undying")[:len(above)]
                    or any(item.controller != pattern.proposer for item in above)):
                return False
            actor = current.priority_player
            if actor is not None and _actions(reference, actor) and at_window(actor, windows[keys[-1]]):
                return True
            if actor is None or not act(actor, "pass", {}):
                return False
        return False

    def respond(
        self, session: CommanderSession, principal: str, data: Mapping[str, Any],
        *, intervention: LoopIntervention | None = None, holds: Mapping[str, PriorityWindowHolds] | None = None,
    ) -> _Proposal | None:
        self.refresh(session)
        proposal = self.proposal
        if (proposal is None or proposal.id != data.get("id") or proposal.stage not in {"offer", "consent"}
                or not principal.startswith("pilot:") or principal[6:] not in session.state.active_seats()):
            raise ValueError("The loop shortcut is no longer available.")
        seat = principal[6:]
        fields = set(data) - {"id"}
        if fields == {"cancel"} and data["cancel"] is True and seat == proposal.pattern.proposer:
            self.reject()
            return None
        if fields in ({"repeat_count"}, {"targets"}) and seat == proposal.pattern.proposer and proposal.stage == "offer":
            if "repeat_count" in data:
                count = data["repeat_count"]
                if type(count) is not int or not 1 <= count <= proposal.maximum:
                    raise ValueError("Choose a repeat count between 1 and the current limit.")
                if isinstance(proposal.pattern, _Pattern):
                    proposal.segments = (_Segment(proposal.pattern.target, count),)
            else:
                targets = data["targets"]
                if (not isinstance(targets, list) or not targets
                        or any(not isinstance(target, str) or target not in proposal.eligible_targets for target in targets)
                        or len(targets) != len(set(targets))):
                    raise ValueError("Choose distinct opponents in their intended elimination order.")
                proposal.segments = tuple(_Segment(target, session.state.players[target].life) for target in targets)
                count = sum(part.repeats for part in proposal.segments)
                if count > _MAX_PLAN_REPEATS:
                    raise ValueError("Choose a shorter elimination order.")
            proposal.repeat_count = count
            proposal.stage = "consent"
        elif (fields in ({"pass_repeats"}, {"pass_repeats", "hold_after"}, {"pass_repeats", "hold_step"})
                and seat in proposal.opponents
                and proposal.stage == "consent" and seat not in proposal.responses):
            count = data["pass_repeats"]
            if type(count) is not int or not 0 <= count <= proposal.repeat_count:
                raise ValueError("Choose when to hold between zero and the proposed repeat count.")
            if "hold_after" in data and data["hold_after"] is not True:
                raise ValueError("Hold at the chosen boundary or omit that option.")
            selected_step = data.get("hold_step")
            if "hold_step" in data and (
                not isinstance(selected_step, str) or count >= proposal.repeat_count
                or not any(window == selected_step for _, _, window in proposal.display_steps)
            ):
                raise ValueError("Choose an available priority window within the proposed repeats.")
            hold = count < proposal.repeat_count or data.get("hold_after") is True
            deferred = False
            if (isinstance(proposal.pattern, (_MillCycle, _DrawCycle, _KnownTopTurnCycle))
                    and intervention is not None and hold and 0 < count < proposal.repeat_count):
                visible_source = any(
                    card.ref == intervention.source_ref and card.zone not in {"library", "outside"}
                    and session.projector._card_visible(card, principal) for card in session.state.cards.values()
                )
                first_window = ("before-turn-spell" if isinstance(proposal.pattern, _KnownTopTurnCycle)
                                else "before-damage" if isinstance(proposal.pattern, _DrawCycle) else "before-drain")
                window = selected_step if selected_step is not None or intervention.next_repeat else first_window
                unavailable = (isinstance(proposal.pattern, _MillCycle) and proposal.pattern.starts_at_choice
                               and window == "before-drain")
                if visible_source and not unavailable:
                    proposal.library_interventions[seat] = intervention, window
                    deferred = True
            if intervention is not None and hold and not deferred:
                verified = self._verify_intervention(
                    session, proposal, seat, count, intervention, holds or {}, window=selected_step,
                )
                if verified is None:
                    _LOG.info("Codex passed an unverified loop hold (seat=%s revision=%d repeats=%d).",
                              seat, proposal.revision, count)
                    count, hold = proposal.repeat_count, False
                selected_step = None if verified == "boundary" else verified
            if hold and not deferred:
                proposal.wants_hold.add(seat)
                if isinstance(selected_step, str):
                    proposal.hold_steps[seat] = selected_step
            proposal.responses[seat] = count
            if (count == 0 and selected_step is None) or set(proposal.responses) == set(proposal.opponents):
                proposal.stage = "executing"
        else:
            raise ValueError("This loop shortcut response is unavailable.")
        _LOG.debug("Shortcut response revision=%d seat=%s stage=%s repeats=%s",
                   proposal.revision, seat, proposal.stage, proposal.responses.get(seat))
        self.version += 1
        return proposal

    def ballot_unavailable(
        self, session: CommanderSession, principal: str, proposal_id: str,
    ) -> _Proposal | None:
        """Close a failed model ballot without treating failure as a vote."""
        self.refresh(session)
        proposal = self.proposal
        if (proposal is None or proposal.id != proposal_id or proposal.stage not in {"offer", "consent"}
                or not principal.startswith("pilot:") or principal[6:] not in session.state.active_seats()):
            return None
        seat = principal[6:]
        if proposal.stage == "offer":
            if seat != proposal.pattern.proposer:
                return None
        elif seat not in proposal.opponents or seat in proposal.responses:
            return None
        proposal.reason = f"Seat {seat} could not answer the shortcut. No repeats ran."
        proposal.held = (seat,) if proposal.stage == "consent" else ()
        proposal.stage = "finished"
        proposal.intervention_checkpoint = None
        self._rejected = proposal.pattern.key()
        self.version += 1
        return proposal

    @_capability_validation_snapshot()
    def execute_approved(
        self, session: CommanderSession, proposal: _Proposal, holds: Mapping[str, PriorityWindowHolds],
        *, prepared: NativeLoopForecast | None = None,
    ) -> None:
        if isinstance(proposal.pattern, _LinkedSpellCycle) and proposal.responses and min(proposal.responses.values()) >= 3:
            from .loop_linked_spell_record import execute_with_compact_linked_spell_record

            if execute_with_compact_linked_spell_record(session, proposal, holds):
                self._complete_prefix(session, proposal, proposal.completed_repeats)
                return
        if isinstance(proposal.pattern, _SacrificeTokenCycle) and proposal.responses and min(proposal.responses.values()) >= 3:
            from .loop_sacrifice_token_record import execute_with_compact_sacrifice_record

            if execute_with_compact_sacrifice_record(session, proposal, holds):
                self._complete_prefix(session, proposal, proposal.completed_repeats)
                return
        if isinstance(proposal.pattern, _DeferredDamageCycle) and proposal.responses and min(proposal.responses.values()) >= 3:
            from .loop_deferred_damage_record import execute_deferred_damage_record

            if execute_deferred_damage_record(session, proposal, holds):
                self._complete_prefix(session, proposal, proposal.completed_repeats)
                return
        if isinstance(proposal.pattern, _RechargeCycle) and proposal.responses and min(proposal.responses.values()) >= 3:
            from .loop_recharge_record import execute_with_compact_recharge_record

            if execute_with_compact_recharge_record(session, proposal, holds):
                self._complete_prefix(session, proposal, proposal.completed_repeats)
                return
        if isinstance(proposal.pattern, (_DrawCycle, _MillCycle, _KnownTopTurnCycle)) and proposal.library_interventions:
            self._execute_deferred_library_holds(session, proposal, holds)
            return
        if isinstance(proposal.pattern, _KnownTopTurnCycle) and proposal.responses and min(proposal.responses.values()) >= 3:
            from .loop_known_top_turn_record import execute_with_compact_known_top_turn

            if execute_with_compact_known_top_turn(session, proposal, holds):
                self._complete_prefix(session, proposal, proposal.completed_repeats)
                return
        if isinstance(proposal.pattern, _ManaCycle) and proposal.responses and min(proposal.responses.values()) >= 3:
            from .loop_mana_record import execute_with_compact_mana_record

            if execute_with_compact_mana_record(session, proposal, holds):
                self._complete_prefix(session, proposal, proposal.completed_repeats)
                return
        if isinstance(proposal.pattern, _DrawCycle) and proposal.responses and (
            min(proposal.responses.values()) - proposal.completed_repeats >= 3
        ):
            from .loop_draw_record import execute_with_compact_draw_record

            if (execute_with_compact_draw_record(session, proposal, holds)
                    and proposal.completed_repeats == min(proposal.responses.values())):
                self._complete_prefix(session, proposal, proposal.completed_repeats)
                return
        if isinstance(proposal.pattern, _LifeCycle) and proposal.responses and min(proposal.responses.values()) >= 3:
            from .loop_life_record import execute_with_compact_life_record

            if execute_with_compact_life_record(session, proposal, holds):
                self._complete_prefix(session, proposal, proposal.completed_repeats)
                return
        if (isinstance(proposal.pattern, _MillCycle) and proposal.responses
                and min(proposal.responses.values()) - proposal.completed_repeats >= 3):
            from .loop_mill_record import execute_with_compact_mill_record

            if (execute_with_compact_mill_record(session, proposal, holds)
                    and proposal.completed_repeats == min(proposal.responses.values())):
                self._complete_prefix(session, proposal, proposal.completed_repeats)
                return
        if isinstance(proposal.pattern, _TokenSpellCopyCycle) and proposal.responses and min(proposal.responses.values()) >= 3:
            from .loop_token_spell_copy_record import execute_with_compact_token_spell_copy_record

            if execute_with_compact_token_spell_copy_record(session, proposal, holds):
                self._complete_prefix(session, proposal, proposal.completed_repeats)
                return
        if isinstance(proposal.pattern, _ExtraTurnCopyCycle) and proposal.responses and min(proposal.responses.values()) >= 3:
            from .loop_extra_turn_copy_record import execute_with_compact_extra_turn_copy_record

            if execute_with_compact_extra_turn_copy_record(session, proposal, holds):
                self._complete_prefix(session, proposal, proposal.completed_repeats)
                return
        if isinstance(proposal.pattern, _BounceCycle) and proposal.responses and min(proposal.responses.values()) >= 3:
            from .loop_bounce_recast_record import execute_with_compact_bounce_recast_record

            if execute_with_compact_bounce_recast_record(session, proposal, holds):
                self._complete_prefix(session, proposal, proposal.completed_repeats)
                return
        if isinstance(proposal.pattern, _CombatCycle) and proposal.responses and min(
            proposal.responses.values(),
        ) >= 3:
            from .loop_combat_record import execute_with_compact_combat_record

            if execute_with_compact_combat_record(session, proposal, holds):
                self._complete_prefix(session, proposal, proposal.completed_repeats)
                return
        if isinstance(proposal.pattern, _CounterTokenCycle) and proposal.responses and min(
            proposal.responses.values(),
        ) >= _MIN_COMPILED_REPEATS:
            from .loop_counter_token_record import execute_with_compact_counter_token_record

            if execute_with_compact_counter_token_record(session, proposal, holds):
                self._complete_prefix(session, proposal, proposal.completed_repeats)
                return
        if isinstance(proposal.pattern, _BlinkCycle) and proposal.responses and min(
            proposal.responses.values(),
        ) >= _MIN_COMPILED_REPEATS:
            from .loop_blink_record import execute_with_compact_blink_record

            if execute_with_compact_blink_record(session, proposal, holds):
                self._complete_prefix(session, proposal, proposal.completed_repeats)
                return
        if isinstance(proposal.pattern, _RecastCycle) and proposal.responses and min(
            proposal.responses.values(),
        ) >= _MIN_COMPILED_REPEATS:
            from .loop_recast_record import execute_with_compact_recast_record

            if execute_with_compact_recast_record(session, proposal, holds):
                self._complete_prefix(session, proposal, proposal.completed_repeats)
                return
        if isinstance(proposal.pattern, _TokenCycle) and proposal.responses and min(
            proposal.responses.values(),
        ) >= _MIN_COMPILED_REPEATS:
            from .loop_token_record import execute_with_compact_token_record

            if execute_with_compact_token_record(session, proposal, holds):
                self._complete_prefix(session, proposal, proposal.completed_repeats)
                return
        if (isinstance(proposal.pattern, _Pattern) and prepared is None and proposal.responses
                and set(proposal.responses) == set(proposal.opponents)
                and min(proposal.responses.values()) >= _MIN_COMPILED_REPEATS):
            from .loop_replay_command import execute_with_compiled_loop_record

            if execute_with_compiled_loop_record(self, session, proposal, holds):
                if proposal.hold_steps:
                    self._complete_prefix(session, proposal, proposal.completed_repeats)
                return
        self.execute(session, proposal, holds, prepared=prepared)

    def _execute_deferred_library_holds(
        self, session: CommanderSession, proposal: _Proposal, holds: Mapping[str, PriorityWindowHolds],
    ) -> None:
        from .loop_draw_record import execute_with_compact_draw_record
        from .loop_known_top_turn_record import execute_with_compact_known_top_turn
        from .loop_mill_record import execute_with_compact_mill_record

        pattern = proposal.pattern
        assert isinstance(pattern, (_DrawCycle, _MillCycle, _KnownTopTurnCycle)) and proposal.repeat_count is not None

        def verify(before, after):
            if isinstance(pattern, _KnownTopTurnCycle):
                return verify_known_top_turn(before, after, pattern.proposer, pattern.outcome, _CYCLE_JOURNAL_FIELDS)
            if isinstance(pattern, _DrawCycle):
                return verify_draw_repeat(before, after, pattern.proposer, pattern.outcome, _CYCLE_JOURNAL_FIELDS)
            return public_mill_cycle_outcome(before, after, pattern.proposer, _CYCLE_JOURNAL_FIELDS) == pattern.outcome

        compact = (execute_with_compact_draw_record if isinstance(pattern, _DrawCycle)
                   else execute_with_compact_mill_record if isinstance(pattern, _MillCycle)
                   else execute_with_compact_known_top_turn)
        while proposal.library_interventions:
            count = min(proposal.responses.values())
            due = {seat: intent for seat, intent in proposal.library_interventions.items()
                   if proposal.responses[seat] == count}
            if not due:
                break
            if count - proposal.completed_repeats >= 3:
                compact(session, proposal, holds)
            if proposal.completed_repeats < count:
                with pinned_oracle_program_reads(session.engine.semantics), deck_component_binding_snapshot():
                    self._execute_observed_prefix(session, proposal, holds, count, pattern,
                                                 frozenset((*proposal.opponents, pattern.proposer)), verify)
            if proposal.reason or session.state.game_over:
                self._finish(session, proposal, count)
                return
            if any(proposal.responses[seat] == count for seat in proposal.wants_hold):
                self._complete_prefix(session, proposal, count)
                return
            rollback = _RollbackBoundary.capture(session)

            def hold_at_window(seat: str, window: str) -> bool:
                intent = due.get(seat)
                if intent is None or (intent[1] is not None and intent[1] != window):
                    return False
                if not self._intervention_available(session.state, session, seat, intent[0]):
                    return False
                proposal.wants_hold.add(seat)
                proposal.hold_steps[seat] = window
                proposal.reached_step = window
                return True

            reached = False
            try:
                reached = self._walk_next_repeat(session, proposal, count, hold_at_window, allow_known_draw=True)
            finally:
                if not reached:
                    rollback.restore(session)
            if reached:
                description = next(description for _, description, window in proposal.display_steps
                                   if window == proposal.reached_step)
                proposal.reason = f"Reached the requested priority window. {description}"
                self._finish(session, proposal, count)
                return
            for seat in due:
                del proposal.library_interventions[seat]
                proposal.responses[seat] = proposal.repeat_count
                _LOG.info("Codex passed a library-loop hold without a legal action (seat=%s repeats=%d).", seat, count)

        proposal.library_interventions.clear()
        self.execute_approved(session, proposal, holds)

    @_capability_validation_snapshot()
    def execute(
        self, session: CommanderSession, proposal: _Proposal, holds: Mapping[str, PriorityWindowHolds],
        *, prepared: NativeLoopForecast | None = None,
        before_segment: Callable[[CommanderSession, _Pattern, int], None] | None = None,
    ) -> None:
        count = min(proposal.responses.values())
        if isinstance(proposal.pattern, _LinkedSpellCycle) and count:
            self._execute_linked_spell_prefix(session, proposal, count)
            self._complete_prefix(session, proposal, count)
            return
        if isinstance(proposal.pattern, _SacrificeTokenCycle) and count:
            self._execute_sacrifice_token_prefix(session, proposal, count)
            self._complete_prefix(session, proposal, count)
            return
        if not isinstance(proposal.pattern, _Pattern) and count:
            pattern = proposal.pattern
            consented = frozenset((*proposal.opponents, pattern.proposer))

            def verify(before: GameState, after: GameState) -> bool:
                if isinstance(pattern, _ManaCycle):
                    return _observed_mana_gain(before, after, pattern) == pattern.gain
                if isinstance(pattern, _TokenCycle):
                    return token_cycle_outcome(before, after, pattern.proposer, ping=pattern.ping) == pattern.outcome
                if isinstance(pattern, _LifeCycle):
                    return public_life_cycle_outcome(
                        before, after, pattern.proposer, pattern.target, _CYCLE_JOURNAL_FIELDS,
                    ) == pattern.outcome
                if isinstance(pattern, _KnownTopTurnCycle):
                    return verify_known_top_turn(before, after, pattern.proposer, pattern.outcome, _CYCLE_JOURNAL_FIELDS)
                if isinstance(pattern, _TokenSpellCopyCycle):
                    return verify_token_spell_copy(before, after, pattern.proposer, pattern.outcome, _CYCLE_JOURNAL_FIELDS)
                if isinstance(pattern, _ExtraTurnCopyCycle):
                    return verify_extra_turn_copy(before, after, pattern.proposer, pattern.outcome, _CYCLE_JOURNAL_FIELDS)
                if isinstance(pattern, _BounceCycle):
                    return verify_bounce_recast(before, after, pattern.proposer, pattern.outcome, _CYCLE_JOURNAL_FIELDS)
                if isinstance(pattern, _DrawCycle):
                    return verify_draw_repeat(before, after, pattern.proposer, pattern.outcome, _CYCLE_JOURNAL_FIELDS)
                if isinstance(pattern, _RechargeCycle):
                    return verify_recharge_cycle(before, after, pattern.proposer, pattern.outcome, _CYCLE_JOURNAL_FIELDS)
                if isinstance(pattern, _BlinkCycle):
                    return (public_blink_cycle_outcome(
                        before, after, pattern.proposer, pattern.object_id, _CYCLE_JOURNAL_FIELDS, pattern.ping,
                    ) == pattern.outcome
                            and _cycle_player_mana_gain(before, after, pattern.proposer, ping=pattern.ping) == pattern.gain)
                if isinstance(pattern, _CounterTokenCycle):
                    return public_counter_token_outcome(
                        before, after, pattern.proposer, pattern.object_id, _CYCLE_JOURNAL_FIELDS, pattern.trigger_witness,
                    ) == pattern.outcome
                if isinstance(pattern, _DeferredDamageCycle):
                    return deferred_damage_outcome(
                        before, after, pattern.proposer, pattern.target, _CYCLE_JOURNAL_FIELDS, engine=session.engine,
                    ) == pattern.outcome
                if isinstance(pattern, _CombatCycle):
                    return public_combat_cycle_outcome(before, after, pattern.proposer, _CYCLE_JOURNAL_FIELDS) == pattern.outcome
                if isinstance(pattern, _MillCycle):
                    return public_mill_cycle_outcome(before, after, pattern.proposer, _CYCLE_JOURNAL_FIELDS) == pattern.outcome
                return public_recast_cycle_outcome(before, after, pattern.proposer, pattern.object_id) == pattern.outcome

            with (
                pinned_oracle_program_reads(session.engine.semantics),
                deck_component_binding_snapshot(),
            ):
                self._execute_observed_prefix(session, proposal, holds, count, pattern, consented, verify)
            self._complete_prefix(session, proposal, count)
            return
        if prepared is not None and prepared.install(session, proposal):
            self._finish(session, proposal, count)
            return
        original = proposal.pattern
        initial = _RollbackBoundary.capture(session) if count else None
        last: tuple[_RollbackBoundary, _Pattern] | None = None
        for part in proposal.segments:
            if proposal.completed_repeats >= count or proposal.reason or session.state.game_over:
                break
            proposal.pattern = replace(original, target=part.target)
            try:
                repeats = min(part.repeats, count - proposal.completed_repeats)
                if before_segment is not None:
                    before_segment(session, proposal.pattern, repeats)
                for _ in range(repeats):
                    iteration = proposal.completed_repeats + 1
                    continuing = iteration < count
                    rollback = _activate_iteration(session, proposal, iteration, holds, continuing=continuing)
                    if rollback is None:
                        proposal.reason = "The next iteration changed. Continue with ordinary priority."
                        if last is not None:
                            checkpoint, previous = last
                            checkpoint.restore(session)
                            proposal.pattern = previous
                            if _activate_iteration(session, proposal, iteration - 1, holds) is None:
                                assert initial is not None
                                initial.restore(session)
                                proposal.completed_repeats = 0
                        break
                    last = (rollback, proposal.pattern) if continuing else None
                    proposal.completed_repeats += 1
            finally:
                proposal.pattern = original
        if count == 0 and any(
            response == 0 and seat not in proposal.hold_steps for seat, response in proposal.responses.items()
        ):
            holder = next(seat for seat, response in proposal.responses.items()
                          if response == 0 and seat not in proposal.hold_steps)
            proposal.reason = f"Seat {holder} requested ordinary priority before the shortcut."
        self._complete_prefix(session, proposal, count)

    @staticmethod
    def _execute_linked_spell_prefix(session: CommanderSession, proposal: _Proposal, count: int) -> None:
        pattern = proposal.pattern
        assert isinstance(pattern, _LinkedSpellCycle)
        consented = frozenset((*proposal.opponents, pattern.proposer))
        with pinned_oracle_program_reads(session.engine.semantics), deck_component_binding_snapshot():
            for index in range(proposal.completed_repeats, count):
                if not replay_linked_spell_cycle(session, pattern.plan, consented=consented,
                                                  before_hash=session.commands[-1]["after_state_hash"] if index else None):
                    proposal.reason = "The next linked copy changed. Continue with ordinary priority."
                    return
                proposal.completed_repeats += 1

    @staticmethod
    def _execute_sacrifice_token_prefix(session: CommanderSession, proposal: _Proposal, count: int) -> None:
        pattern = proposal.pattern
        assert isinstance(pattern, _SacrificeTokenCycle)
        consented = frozenset((*proposal.opponents, pattern.proposer))
        witness = current_sacrifice_token_witness(session, pattern.witness)
        with pinned_oracle_program_reads(session.engine.semantics), deck_component_binding_snapshot():
            for index in range(proposal.completed_repeats, count):
                if witness is not None:
                    witness = replay_sacrifice_token_repeat(
                        session, witness, consented=consented,
                        before_hash=session.commands[-1]["after_state_hash"] if index else None,
                    )
                if witness is None:
                    proposal.reason = "The next sacrifice or token result changed. Continue with ordinary priority."
                    return
                proposal.completed_repeats += 1

    @staticmethod
    def _execute_observed_prefix(
        session: CommanderSession, proposal: _Proposal, holds: Mapping[str, PriorityWindowHolds],
        count: int, pattern: _ObservedCycle, consented: frozenset[str],
        verify: Callable[[GameState, GameState], bool],
    ) -> None:
        paid_copy = isinstance(pattern, _ManaCycle) and pattern.paid_copy is not None
        legacy_scopes = not (isinstance(pattern, (
            _CombatCycle, _BounceCycle, _ExtraTurnCopyCycle, _TokenSpellCopyCycle, _KnownTopTurnCycle,
            _DeferredDamageCycle,
        )) or paid_copy)
        replay = partial(
            _replay_observed_priority_cycle,
            session, pattern.steps, holds, consented=consented, verify=verify,
            allow_candidate_growth=True,
            mill_outcome=pattern.outcome if isinstance(pattern, _MillCycle) else None,
            allow_automatic_passes=isinstance(pattern, (_RechargeCycle, _BounceCycle, _ExtraTurnCopyCycle)) or paid_copy,
            draw_outcome=pattern.outcome if isinstance(pattern, _DrawCycle) else None,
            token_spell_copy=pattern.outcome if isinstance(pattern, _TokenSpellCopyCycle) else None,
            known_top_turn=pattern.outcome if isinstance(pattern, _KnownTopTurnCycle) else None,
            turn_advance=int(isinstance(pattern, _KnownTopTurnCycle)),
            batch_announcements=not isinstance(pattern, _DeferredDamageCycle),
        )
        leading_trigger_passes = isinstance(pattern, (_LifeCycle, _BlinkCycle, _CounterTokenCycle, _MillCycle, _DrawCycle))
        narrow_mana_followups = isinstance(pattern, _BlinkCycle)
        batch_passes = not (isinstance(pattern, _KnownTopTurnCycle)
                            and any(hold.preserve_empty or hold.steps for hold in holds.values()))

        def play(*, continue_repeat: bool = False, before_hash: str | None = None) -> _ObservedReplay | None:
            return replay(
                batch_pass_rounds=batch_passes, accelerate_passes=legacy_scopes, continue_repeat=continue_repeat,
                before_hash=before_hash, leading_trigger_passes=leading_trigger_passes,
                narrow_mana_followups=narrow_mana_followups,
            ) or replay(before_hash=before_hash)

        initial = prior = None
        for index in range(proposal.completed_repeats, count):
            result = play(
                continue_repeat=isinstance(pattern, (_ManaCycle, _RecastCycle)) and index + 1 < count,
                before_hash=session.commands[-1]["after_state_hash"] if index else None,
            )
            if result is not None and result.held_seat is not None:
                seat = result.held_seat
                if seat in proposal.opponents:
                    proposal.responses[seat] = proposal.completed_repeats
                    proposal.wants_hold.add(seat)
                    proposal.hold_steps.pop(seat, None)
                phase = session.state.step.replace("_", " ")
                proposal.reason = f"Seat {seat} has a priority stop at {phase}."
                return
            if result is not None and result.interrupted:
                activity = "draw" if isinstance(pattern, (_DrawCycle, _KnownTopTurnCycle)) else "mill"
                proposal.reason = f"The {activity} led to a changed result. Continue with the current decision."
                return
            if result is None:
                if prior is not None and prior.narrowed_boundary:
                    # Restore the last successful repeat and finish it with a full action menu.
                    prior.rollback.restore(session)
                    if play() is None:
                        if index > 1:
                            assert initial is not None
                            initial.restore(session)
                        proposal.completed_repeats = 0
                proposal.reason = "The next iteration changed. Continue with ordinary priority."
                return
            if initial is None:
                initial = result.rollback
            prior = result
            proposal.completed_repeats += 1

    def _complete_prefix(self, session: CommanderSession, proposal: _Proposal, count: int) -> None:
        requested = {seat: proposal.hold_steps.get(seat) for seat in proposal.wants_hold
                     if proposal.responses[seat] == count and seat in session.state.active_seats()}
        if (requested and all(requested.values()) and proposal.completed_repeats == count
                and proposal.reason is None and not session.state.game_over):
            rollback = _RollbackBoundary.capture(session)

            def requested_window(seat: str, window: str) -> bool:
                if requested.get(seat) != window:
                    return False
                proposal.reached_step = window
                return True

            reached = False
            try:
                reached = self._walk_next_repeat(session, proposal, count, requested_window, allow_known_draw=True)
            finally:
                if not reached:
                    rollback.restore(session)
            if not reached:
                proposal.reason = "The chosen priority window changed. Continue with ordinary priority."
            else:
                description = next(description for _, description, window in proposal.display_steps
                                   if window == proposal.reached_step)
                proposal.reason = f"Reached the requested priority window. {description}"
        self._finish(session, proposal, count)

    def _finish(self, session: CommanderSession, proposal: _Proposal, count: int) -> None:
        _LOG.debug("Shortcut executed revision=%d agreed=%d completed=%d changed=%s",
                   proposal.revision, count, proposal.completed_repeats, proposal.reason is not None)
        holders = tuple(seat for seat in proposal.opponents if seat in proposal.wants_hold
                        and seat in session.state.active_seats()
                        and proposal.responses[seat] == proposal.completed_repeats)
        if proposal.reached_step is not None:
            proposal.held = tuple(seat for seat in holders if proposal.hold_steps.get(seat) == proposal.reached_step)
        else:
            proposal.held = tuple(seat for seat in holders if seat not in proposal.hold_steps) or holders
        proposal.stage = "finished"
        proposal.revision = session.state.revision
        proposal.intervention_checkpoint = None
        proposal.library_interventions.clear()
        current = session.state.pending_decision
        proposal.boundary = session.state.event_sequence, current.decision_id if current is not None else None
        self._rejected = proposal.pattern.key()
        self.version += 1
