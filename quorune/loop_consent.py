"""Explicit authority for a loop prefix and its first ordinary priority stop."""

from dataclasses import dataclass, replace

from .loop_execution import execute_loop_prefix


@dataclass(frozen=True, slots=True)
class RepeatPasses:
    count: int
    body: tuple


@dataclass(frozen=True, slots=True)
class TapMana:
    seat: str
    source: str
    ability: str
    color: str
    amount: int

    def __post_init__(self):
        if (any(type(x) is not str or not x for x in (self.seat, self.source, self.ability, self.color))
                or self.color not in tuple("WUBRGC") or type(self.amount) is not int or self.amount <= 0):
            raise ValueError("Invalid public mana choice.")

    def wire(self):
        return {"seat": self.seat, "source": self.source, "ability": self.ability,
                "color": self.color, "amount": self.amount}

    def _mode(self, session):
        from .loop_mana_record import _default_cost_and_conditions

        for card in session.state.cards.values():
            if (card.ref != self.source or card.controller != self.seat or card.zone != "battlefield"
                    or card.face_down or card.phased_out):
                continue
            for mode in session.engine._activated_abilities(card):
                if (mode.ability_id == self.ability and mode.tap_source and mode.mana_ability
                        and _default_cost_and_conditions(mode, {"tap_source", "mana_ability", "fixed_mana_outputs"})
                        and any({k: n for k, n in output.bundle.items() if n}
                                == {self.color: self.amount} for output in mode.fixed_mana_outputs)):
                    return card, mode
        raise ValueError("Expected a public fixed tap ability.")

    def command(self, session):
        self._mode(session)
        return {"action_id": f"activate:{self.source}:{self.ability}",
                "mana_output": {self.color: self.amount}}

    def unchanged(self, session, action, payload):
        from .errors import GameRuleError
        from .triggered_mana import triggered_mana_base_response

        if (action != "activate" or payload.get("source") != self.source
                or payload.get("ability") != self.ability):
            return False
        card, mode = self._mode(session)
        # Compare the selected arm before triggered production or multipliers.
        try:
            output = session.engine._mana_output_for_ability(
                self.seat, card, mode, triggered_mana_base_response(payload),
            )
        except GameRuleError as error:
            raise ValueError("Invalid replacement mana output.") from error
        return {k: n for k, n in output.items() if n} == {self.color: self.amount}


def _actor(choice):
    return choice.seat if type(choice) is TapMana else choice


def _pass_sequence(parts, depth=0):
    """Only seated passes and public fixed mana taps. No predicates or hidden payloads."""
    if type(parts) is not tuple or not parts or depth > 8:
        raise ValueError("Expected a finite, nonempty pass sequence.")
    result = []
    for part in parts:
        if type(part) is TapMana or (type(part) is str and part):
            result.append(part)
        elif type(part) is RepeatPasses and type(part.count) is int and 1 <= part.count <= 512:
            body = _pass_sequence(part.body, depth + 1)
            if len(result) + part.count * len(body) > 512:
                raise ValueError("Too many priority choices.")
            result.extend(body * part.count)
        else:
            raise ValueError("Ambiguous shortcut choice.")
        if len(result) > 512:
            raise ValueError("Too many priority choices.")
    return tuple(result)


def _approved_prefix(limit, responses):
    if (not responses or type(limit) is not int or limit < 1
            or any(type(n) is not int or not 0 <= n <= limit for n in responses.values())):
        raise ValueError("The loop has no valid approved prefix.")
    return min(responses.values())


def _priority_seat(session):
    from .permissions import current_turn_controller

    state = session.state
    decision = state.pending_decision
    seat = state.priority_player
    if (session.record_status not in {"created", "in_progress"}
            or decision is None or decision.kind != "priority"
            or decision.actors != [seat] or decision.simultaneous or decision.responses
            # Local tickets identify seats directly. A controller cannot be
            # represented by a vote from the controlled seat, even off priority.
            or any(current_turn_controller(state, player) is not None for player in state.active_seats())
            or seat not in state.active_seats() or session.pending_principals() != [f"pilot:{seat}"]):
        raise ValueError("The shortcut must end at ordinary priority.")
    return seat


def _pass_preview(session, choices):
    from copy import deepcopy

    from .loop_shortcut import _detached_session
    from .turn_priority_model import PriorityWindowHolds

    reference = _detached_session(session)
    reference.commands = list(session.commands)
    reference.decisions = list(session.decisions)
    reference.plans = deepcopy(session.plans)
    holds = {seat: PriorityWindowHolds((), True) for seat in session.state.active_seats()}
    electorate = tuple(session.state.active_seats())
    for choice in choices:
        seat = _actor(choice)
        command = {"action_id": "pass"}
        if type(choice) is TapMana:
            # Never let an offer probe future hidden sources.
            choice.command(session)
            command = choice.command(reference)
        if _priority_seat(reference) != seat or not reference.act(
            f"pilot:{seat}", command, priority_window_holds=holds,
        ).ok:
            raise ValueError("The proposed priority sequence is unavailable.")
        if tuple(reference.state.active_seats()) != electorate:
            raise ValueError("Priority passes cannot change the voting table.")
    _priority_seat(reference)
    return reference


@dataclass(frozen=True, slots=True)
class OfferPasses:
    revision: int
    parts: tuple


@dataclass(frozen=True, slots=True)
class ReviewPasses:
    ticket: object


@dataclass(frozen=True, slots=True)
class VotePasses:
    ticket: object
    understood: tuple | None
    stop: int | None = None


@dataclass(frozen=True, slots=True)
class ReplacePass:
    ticket: object
    response: dict


@dataclass(frozen=True, slots=True)
class PollPasses:
    """Ask for this local pilot's next decision without sharing the proposer's ticket."""


@dataclass(frozen=True, slots=True)
class PassPrompt:
    ticket: object
    prefix: tuple[str | TapMana, ...]
    replacement: bool


PassRequest = PollPasses | OfferPasses | ReviewPasses | VotePasses | ReplacePass


@dataclass(frozen=True, slots=True)
class WireReview:
    key: str


def _wire_parts(parts, depth=0):
    if type(parts) is not list or not 1 <= len(parts) <= 512 or depth > 8:
        raise ValueError("Invalid pass list.")
    result = []
    for part in parts:
        if type(part) is str:
            result.append(part)
        elif type(part) is dict and set(part) == {"seat", "source", "ability", "color", "amount"}:
            result.append(TapMana(**part))
        elif type(part) is dict and set(part) == {"count", "body"}:
            result.append(RepeatPasses(part["count"], _wire_parts(part["body"], depth + 1)))
        else:
            raise ValueError("Invalid pass part.")
    return tuple(result)


def read_pass_review(data, ticket):
    """Decode the pass_review variant of POST loop-shortcut inside the actor."""
    op = data["pass_review"]
    if op == "poll" and set(data) == {"pass_review"}:
        return PollPasses()
    if op == "offer" and set(data) == {"pass_review", "revision", "parts"}:
        return OfferPasses(data["revision"], _wire_parts(data["parts"]))
    if type(ticket) is not WireReview or data.get("review") != ticket.key:
        raise ValueError("Unknown pass review.")
    keys = set(data) - {"pass_review", "review"}
    if op == "vote" and keys in ({"prefix"}, {"prefix", "stop"}):
        prefix = data["prefix"]
        return VotePasses(ticket, None if prefix is None else _wire_parts(prefix), data.get("stop"))
    if op == "replace" and keys == {"response"} and type(data["response"]) is dict:
        return ReplacePass(ticket, data["response"])
    raise ValueError("Invalid pass review.")


class ShortcutPlan:
    """Server-owned pass ballot. Never deserialize the ballot or its preview from a client.

    The changed choice arrives privately *after* voting. Install it with the prefix
    so a shortened shortcut never leaves unrestricted live priority at its stop.
    """

    def __init__(self, session, principal, parts):
        from .loop_native_forecast import ObservedRepeatWitness, catalog_checkpoint_identity
        from .record import authoritative_state_hash

        proposer = _priority_seat(session)
        choices = _pass_sequence(parts)
        if principal != f"pilot:{proposer}" or _actor(choices[0]) != proposer:
            raise ValueError("Only the priority holder may propose passes.")
        order = session.state.active_seats()
        start = order.index(proposer)
        voters = tuple(order[start + 1:] + order[:start])
        if not voters:
            raise ValueError("No other players can approve this shortcut.")
        anchor = authoritative_state_hash(session.state)
        catalog = catalog_checkpoint_identity(session.card_db)
        reference = _pass_preview(session, choices)
        # A first command can transition created -> in_progress. Match the
        # original lifecycle while retaining the outcome for installation.
        self._status = reference.record_status
        reference.record_status = session.record_status
        self._witness = ObservedRepeatWitness.capture(session, anchor, catalog, reference)
        self._boundary = (session.state.revision, session.state.event_sequence)
        self._choices = choices
        self._voters = voters
        self._responses = {}
        self._closed = False
        self._check(session)

    def current(self, session):
        return (not self._closed and self._witness is not None
                and self._boundary == (session.state.revision, session.state.event_sequence)
                and self._witness.matches(session))

    def _check(self, session):
        if not self.current(session):
            self._closed = True
            raise ValueError("The shortcut is closed or stale.")

    @property
    def stop(self):
        return _approved_prefix(len(self._choices), self._responses) if self._responses else len(self._choices)

    def ballot(self, session, principal):
        """Return only the public prefix, never a speculative decision or the future action."""
        self._check(session)
        cursor = len(self._responses)
        if cursor == len(self._voters) or principal != f"pilot:{self._voters[cursor]}":
            return None
        return self._choices[:self.stop]

    def prompt(self, session, principal, ticket):
        offered = self.ballot(session, principal)
        if offered is not None:
            return PassPrompt(ticket, offered, False)
        if self.complete and self.shortened and principal == f"pilot:{_actor(self._choices[self.stop])}":
            return PassPrompt(ticket, self._choices[:self.stop], True)
        return None

    def vote(self, session, principal, understood, *, stop=None):
        """Confirm the exact current meaning or shorten before one's own pass."""
        offered = self.ballot(session, principal)
        if offered is None:
            raise ValueError("Out of turn shortcut vote.")
        seat = self._voters[len(self._responses)]
        limit = len(offered)
        if understood is None:
            if stop is not None:
                raise ValueError("A refusal cannot also shorten the shortcut.")
            self._closed = True
            return
        if _pass_sequence(understood) != offered:
            raise ValueError("Shortcut interpretations differ.")
        if stop is not None and (
            type(stop) is not int or not 0 <= stop < limit or _actor(self._choices[stop]) != seat
        ):
            raise ValueError("Shorten only at your earlier priority choice.")
        self._responses[seat] = limit if stop is None else stop

    @property
    def complete(self):
        return tuple(self._responses) == self._voters

    @property
    def shortened(self):
        return self.stop < len(self._choices)

    def commit(self, session, *, principal=None, response=None, holds=None):
        self._check(session)
        if not self.complete:
            raise ValueError("Waiting for the remaining votes.")
        witness = self._witness
        status = self._status
        stop = self.stop
        if self.shortened:
            if principal != f"pilot:{_actor(self._choices[stop])}" or type(response) is not dict:
                raise ValueError("Waiting for the shortening player's choice.")
            reference = _pass_preview(session, self._choices[:stop])
            if _priority_seat(reference) != _actor(self._choices[stop]):
                raise ValueError("The shortening player's priority has changed.")
            action, payload, _ = reference._expand_action_id(principal, response)
            original = self._choices[stop]
            unchanged = (original.unchanged(reference, action, payload)
                         if type(original) is TapMana else action == "pass")
            if unchanged or not reference.act(principal, response, priority_window_holds=holds).ok:
                raise ValueError("A different legal action is required.")
            status = reference.record_status
            witness = replace(witness, reference=reference)
        elif principal is not None or response is not None:
            raise ValueError("No replacement choice was requested.")
        self._check(session)
        from .loop_shortcut import _RollbackBoundary

        # Installation swaps the state before copying plans. A partial copy
        # must never leave new history or a reusable unanimous ticket behind.
        self._closed = True
        boundary = _RollbackBoundary.capture(session)
        try:
            witness.install(session)
            session.record_status = status
            session.pause_reason = witness.reference.pause_reason
        except BaseException:
            boundary.restore(session)
            raise


def read_interval_ballot(payload):
    fields = set(payload) - {"id"}
    if "approve_interval" not in fields:
        return fields, False
    fields.remove("approve_interval")
    if payload["approve_interval"] is not True or not fields.intersection(
        {"repeat_count", "targets", "pass_repeats"},
    ):
        raise ValueError("An interval approval must accompany a loop offer or ballot.")
    return fields, True


def execute_loop_consent(owner, session, proposal, saved_holds, *, prepared=None, compact_prepared=None):
    """Apply only the complete repeats unanimously approved before the first stop."""
    count = _approved_prefix(proposal.repeat_count, proposal.responses)
    opponents = set(proposal.opponents)
    interval = proposal.interval_requested and proposal.interval_voters == opponents
    # Refusal before the first action can close an incomplete ballot. A named
    # window after zero repeats still needs every vote to start that action.
    refused = any(n == 0 and seat not in proposal.hold_steps for seat, n in proposal.responses.items())
    current = session.state.pending_decision
    boundary = session.state.event_sequence, current.decision_id if current else None
    expected = {proposal.pattern.proposer, *proposal.opponents}
    # The ordinary library owner can re-enter here after retaining a draw or
    # mill and checking a deferred intervention on that same private session.
    resuming = False
    if proposal.completed_repeats and not interval:
        from .loop_shortcut import _DrawCycle, _KnownTopTurnCycle, _MillCycle

        resuming = isinstance(proposal.pattern, (_DrawCycle, _KnownTopTurnCycle, _MillCycle))
    if (proposal.stage != "executing" or session.record_status not in {"created", "in_progress"}
            or expected != set(session.state.active_seats())
            or proposal.opponents != tuple(s for s in session.state.active_seats() if s != proposal.pattern.proposer)
            or not proposal.interval_voters <= proposal.responses.keys()
            or not proposal.wants_hold <= proposal.responses.keys()
            or not proposal.hold_steps.keys() <= proposal.wants_hold
            or not proposal.responses.keys() <= opponents
            or (not refused and set(proposal.responses) != opponents)
            or (not resuming and (proposal.completed_repeats or proposal.revision != session.state.revision
                                  or proposal.boundary != boundary))):
        proposal.reason = "The table changed before the approved loop could begin."
        proposal.wants_hold.clear()
        owner._finish(session, proposal, count)
        return

    # A boundary refusal outranks a named stop in the same repeat.
    # Never start a speculative record or walk a partial repeat for it.
    if refused:
        owner._finish(session, proposal, 0)
        return

    if not interval:
        execute_loop_prefix(owner, session, proposal, saved_holds, prepared=prepared)
        return

    if proposal.library_interventions:
        # Library decisions can change what is known and need to choose the
        # first actual intervention before committing any subsequent prefix.
        execute_loop_prefix(owner, session, proposal, {}, prepared=prepared)
        return

    if count == 0:
        owner._complete_prefix(session, proposal, count)
        return

    # The named stop belongs to the partial repeat after this prefix. The
    # latest permitted full repeat is still encoded in every recorded ballot.
    prefix = replace(proposal, hold_steps={}, wants_hold=set(proposal.wants_hold))
    if compact_prepared is None or not compact_prepared.install(session, prefix):
        execute_loop_prefix(owner, session, prefix, {})
    proposal.completed_repeats = prefix.completed_repeats
    proposal.reason = prefix.reason
    owner._complete_prefix(session, proposal, count)


def walk_bound_priority_window(session, pattern, holds, at_window):
    """Dispatch native tails whose individual rules owner can bind the cutoff."""
    from .loop_deferred_damage import walk_deferred_return_window
    from .loop_shortcut import (
        _DeferredDamageCycle, _LinkedSpellCycle, _SacrificeTokenCycle,
        current_sacrifice_token_witness, replay_linked_spell_cycle, replay_sacrifice_token_repeat,
    )
    if isinstance(pattern, _DeferredDamageCycle):
        return walk_deferred_return_window(session, pattern, at_window)
    if not isinstance(pattern, (_LinkedSpellCycle, _SacrificeTokenCycle)):
        return None

    reached = False

    def stop_at_window(seat, window):
        nonlocal reached
        reached = at_window(seat, window)
        return reached

    if isinstance(pattern, _LinkedSpellCycle):
        replay_linked_spell_cycle(session, pattern.plan, consented=frozenset(holds), at_window=stop_at_window)
    else:
        witness = current_sacrifice_token_witness(session, pattern.witness)
        if witness is not None:
            replay_sacrifice_token_repeat(session, witness, consented=frozenset(holds), at_window=stop_at_window)
    return reached
