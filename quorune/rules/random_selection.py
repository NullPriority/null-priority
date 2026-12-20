from __future__ import annotations

"""Instruction-keyed sampling of distinct physical identities."""

import json
import random
from collections.abc import Mapping
from dataclasses import dataclass, replace


def _instruction_randomizer(*, seed, instruction_key, namespace, seat):
    return random.Random(f'{seed}|{instruction_key}|{namespace}|{seat}')


def valid_die_size(sides: object) -> bool:
    """CR 706.1a specifies positive integer N, including a deterministic d1."""
    return type(sides) is int and sides > 0


def public_roll_batch(host, occurrence):
    """Use the first journal ID, never an RNG key. Standalone numeric sinks have no cursor."""
    cursor = getattr(host.state, "event_sequence", None)
    return cursor + 1 if type(cursor) is int and len(occurrence.results) > 1 else None


def log_numeric_result(host, *, controller, stack_ref, sides, result, batch=None):
    """Public result only. Samples, ignored positions and seed stay private."""
    host._log(
        controller, "die.roll", f"{controller} rolled {result} on a d{sides}.",
        {"player": controller, "sides": sides, "result": result, "stack": stack_ref,
         **({"batch_v1": batch} if batch is not None else {})},
        importance=2,
    )


def roll_fixed_die(sides: int, *, seed, instruction_key: str, seat: str) -> int:
    if not valid_die_size(sides):
        raise ValueError("A fixed die requires a positive integer side count")
    return _instruction_randomizer(
        seed=seed, instruction_key=instruction_key, namespace="die-roll", seat=seat,
    ).randint(1, sides)


def flip_fixed_coin(*, seed, instruction_key: str, seat: str) -> bool:
    return bool(_instruction_randomizer(
        seed=seed, instruction_key=instruction_key, namespace="coin-flip", seat=seat,
    ).getrandbits(1))


@dataclass(frozen=True, slots=True)
class RandomMethodAgreement:
    """Trusted setup data for equal-weight digital outcomes, in sampler order."""

    approvals: tuple[str, ...]
    outcomes: tuple[int | str, ...]
    weights: tuple[int, ...]

    @classmethod
    def unanimous(cls, participants, votes, outcomes):
        """Trusted setup votes on the fixed uniform sampler, ordered by seat."""
        if (type(votes) is not dict or not participants or any(
                type(key) is not str or vote is not True for key, vote in votes.items()
        ) or set(votes) != set(participants)):
            raise ValueError("Missing or dissenting random method vote")
        agreement = cls(participants, outcomes, (1,) * len(outcomes))
        agreement.require(participants, participants[0], outcomes)
        return agreement

    def require(self, participants, actor, expected):
        if (type(participants) is not tuple or type(self.approvals) is not tuple
                or any(type(p) is not str or not p for p in participants + self.approvals)
                or len(set(participants)) != len(participants)
                or sorted(participants) != sorted(self.approvals) or actor not in participants
                or type(self.outcomes) is not tuple or not self.outcomes or len(self.outcomes) != len(expected)
                or any(type(a) is not type(b) or a != b for a, b in zip(self.outcomes, expected))
                or type(self.weights) is not tuple or len(self.weights) != len(expected)
                or any(type(w) is not int or w <= 0 or w != self.weights[0] for w in self.weights)):
            raise ValueError("Substitution requires unanimous consent and exact equiprobable outcomes")


@dataclass(frozen=True, slots=True)
class CoinOccurrence:
    flipper: str
    call: str | None
    natural: str
    face: str
    winner: str | None
    loser: str | None

    @property
    def flipper_won(self) -> bool | None:
        '''None means neither branch applies, including another player's award.'''
        if self.winner is not None:
            return True if self.winner == self.flipper else None
        return False if self.loser == self.flipper else None


def resolve_coin(*, seed, instruction_key, seat, participants, call, caller=None,
                 forced_face=None, forced_winner=None, agreement=None, sampler=flip_fixed_coin):
    """Called and face-only flips. Overrides come from the resolving effect."""
    faces = ("tails", "heads")
    if (type(instruction_key) is not str or not instruction_key or type(seat) is not str
            or any(type(value) is not str for value in (caller, call, forced_face, forced_winner)
                   if value is not None)
            or type(participants) is not tuple or any(type(p) is not str or not p for p in participants)
            or len(set(participants)) != len(participants) or seat not in participants
            or (caller is not None if call is None else caller != seat or call not in faces)
            or forced_face is not None and forced_face not in faces
            or forced_winner is not None and forced_winner not in participants):
        raise ValueError("Invalid coin participants, call or effect override")
    if agreement is not None:
        if type(agreement) is not RandomMethodAgreement:
            raise ValueError("Invalid coin agreement")
        # Sampler order is the agreed designation of the two sides.
        # Only the built-in method fixes zero to tails for v1 replay.
        if agreement.outcomes == faces[::-1]:
            faces = faces[::-1]
        agreement.require(participants, seat, faces)
    bit = sampler(seed=seed, instruction_key=instruction_key, seat=seat)
    if type(bit) is not bool:
        raise ValueError("Expected a binary coin sample")
    natural = faces[bit]
    face = forced_face or natural
    return _score_coin(seat, call, natural, face, forced_winner)


def _score_coin(seat, call, natural, face, winner):
    loser = None
    if call is not None and winner is None:
        if call == face:
            winner = seat
        else:
            loser = seat
    return CoinOccurrence(seat, call, natural, face, winner, loser)


@dataclass(frozen=True, slots=True)
class CoinDecision:
    """Server-owned instruction input. Never deserialize this from a player reply."""

    stack: str
    flipper: str
    caller: str | None
    call: str | None
    agreement: RandomMethodAgreement
    forced_face: str | None = None
    forced_winner: str | None = None


def _require_receipt(stored, expected):
    # Mapping equality alone accepts 1 for True and integral floats for IDs.
    if (not isinstance(stored, Mapping) or set(stored) != set(expected)
            or any(type(stored[k]) is not type(v) or stored[k] != v for k, v in expected.items())):
        raise ValueError("The committed coin flip changed its original identity or outcome")


def bind_coin_receipt(host, item, field: str, *, sampler, first_step: bool, target=None,
                      decision: CoinDecision | None = None, scored: bool = True) -> CoinOccurrence:
    """Revalidate trusted inputs at each step, retaining v1 for legacy heads flips."""
    original = field in item.context
    if type(first_step) is not bool or type(scored) is not bool or (not first_step and not original):
        raise ValueError("Missing committed coin flip or invalid coin mode")
    participants = tuple(host.state.players)
    if decision is None:
        if not scored:
            raise ValueError("Face observations require an explicit instruction")
        inputs = dict(call="heads", caller=item.controller)
    else:
        if (type(decision) is not CoinDecision or type(decision.stack) is not str
                or decision.stack != item.ref or type(decision.flipper) is not str
                or decision.flipper != item.controller or scored != (decision.call is not None)
                or type(decision.agreement) is not RandomMethodAgreement):
            raise ValueError("Missing agreement, stale coin instruction or incorrect scoring mode")
        inputs = dict(call=decision.call, caller=decision.caller, agreement=decision.agreement,
                      forced_face=decision.forced_face, forced_winner=decision.forced_winner)
    identity = ({"stack": item.ref} if target is None else
                {"source": item.ref, "target": target.ref, "target_stack_id": target.stack_id})
    if original:
        committed = item.context[field]
        expected = {"schema_version": 1 if decision is None else 2, **identity, "player": item.controller}
        if decision is not None:
            expected["call"] = decision.call
            method = decision.agreement
            prefix = [method.approvals, method.outcomes, method.weights,
                      decision.forced_face, decision.forced_winner]
            witnesses = {json.dumps([*prefix, face], separators=(",", ":")): face
                         for face in ("heads", "tails")}
            witness = committed.get("witness") if isinstance(committed, Mapping) else None
            if type(witness) is not str or witness not in witnesses:
                raise ValueError("The committed coin flip changed its original identity or outcome")
            natural = witnesses[witness]
            prior = _score_coin(item.controller, decision.call, natural,
                                decision.forced_face or natural, decision.forced_winner)
            expected.update(witness=witness, face=prior.face, winner=prior.winner, loser=prior.loser)
        elif isinstance(committed, Mapping) and type(committed.get("won")) is bool:
            expected["won"] = committed["won"]
        else:
            raise ValueError("The committed coin flip changed its original identity or outcome")
        _require_receipt(committed, expected)
    outcome = resolve_coin(
        seed=host.state.config.seed, instruction_key=f"{item.ref}|0", seat=item.controller,
        participants=participants, sampler=sampler, **inputs,
    )
    won = outcome.flipper_won is True
    receipt = {"schema_version": 1, **identity, "player": outcome.flipper, "won": won}
    message = "won" if won else "lost"
    public = receipt
    if decision is not None:
        public = {"schema_version": 2, **identity, "player": outcome.flipper,
                  "call": outcome.call, "face": outcome.face,
                  "winner": outcome.winner, "loser": outcome.loser}
        method = decision.agreement
        # JSON text keeps comparisons scalar and type-strict across persistence.
        witness = json.dumps([method.approvals, method.outcomes, method.weights,
                              decision.forced_face, decision.forced_winner, outcome.natural],
                             separators=(",", ":"))
        receipt = {**public, "witness": witness}
        if outcome.winner is not None:
            message = f"flipped {outcome.face}. {outcome.winner} won"
        elif outcome.loser is None:
            message = f"flipped {outcome.face} on"
    if original:
        _require_receipt(item.context[field], receipt)
    else:
        item.context[field] = receipt.copy()
        host._log(outcome.flipper, "coin.flip", f"{outcome.flipper} {message} the coin flip.",
                  public, importance=2)
    return outcome


@dataclass(frozen=True, slots=True)
class DieRow:
    low: int
    high: int | None
    effect: str

    def __post_init__(self):
        if (type(self.low) is not int or type(self.effect) is not str or not self.effect
                or self.high is not None and (type(self.high) is not int or self.high < self.low)):
            raise ValueError("Invalid die table interval")


@dataclass(frozen=True, slots=True)
class DieTable:
    rows: tuple[DieRow, ...]

    def __post_init__(self):
        if type(self.rows) is not tuple or not self.rows or any(type(r) is not DieRow for r in self.rows):
            raise ValueError("A results table needs printed rows")
        ordered = sorted(self.rows, key=lambda row: row.low)
        for previous, current in zip(ordered, ordered[1:]):
            if previous.high is None or previous.high >= current.low:
                raise ValueError("Overlapping die table intervals")

    def select(self, result: int) -> str | None:
        if type(result) is not int:
            raise ValueError("Expected a numerical die result")
        for row in self.rows:
            if row.low <= result and (row.high is None or result <= row.high):
                return row.effect
        return None


@dataclass(frozen=True, slots=True)
class RollPlan:
    """One printed instruction. A repeat changes only the sampling ordinal."""

    sides: int
    count: int = 1
    adjustment: int = 0
    table: DieTable | None = None

    def __post_init__(self):
        if (not valid_die_size(self.sides) or type(self.count) is not int or self.count < 1
                or type(self.adjustment) is not int or self.table is not None and type(self.table) is not DieTable):
            raise ValueError("Invalid numerical roll instruction")

    def require_method(self, host, controller, agreement):
        if agreement is not None:
            if type(agreement) is not RandomMethodAgreement:
                raise ValueError("Invalid die agreement")
            # Reject a mismatched declaration before constructing or sampling any faces.
            if type(agreement.outcomes) is not tuple or len(agreement.outcomes) != self.sides:
                raise ValueError("The substitute must match the printed die size")
            agreement.require(tuple(host.state.players), controller, range(1, self.sides + 1))

    def resolve(self, host, item, *, instruction_pointer, ordinal=1, agreement=None):
        """Reapply the printed specification through all live replacement stages."""
        from .night_shift_dice import roll_adjusted_game_die

        return roll_adjusted_game_die(
            host, item, sides=self.sides, instruction_pointer=instruction_pointer,
            ordinal=ordinal, count=self.count, adjustment=self.adjustment, agreement=agreement,
        )

    def publish(self, host, **instruction):
        return self.publish_occurrence(host, **instruction).results

    def publish_occurrence(self, host, *, controller, stack_ref, instruction_pointer,
                           roll_ordinal=1, agreement=None):
        from .die_roll_occurrence import plan_fixed_die_roll

        if (type(stack_ref) is not str or not stack_ref or type(controller) is not str or not controller
                or type(instruction_pointer) is not int or instruction_pointer < 0
                or type(roll_ordinal) is not int or roll_ordinal < 1):
            raise ValueError("A resolution die roll requires its stack, controller and positive roll ordinal")
        self.require_method(host, controller, agreement)
        key = f"{stack_ref}|{instruction_pointer}"
        if roll_ordinal != 1:
            key += f"|roll:{roll_ordinal}"
        occurrence = plan_fixed_die_roll(
            self.sides, seed=host.state.config.seed, instruction_key=key, seat=controller, rolls=self.count,
        )
        if self.adjustment:
            occurrence = replace(occurrence, results=tuple(
                face + self.adjustment for face in occurrence.results
            ))
        from .die_roll_occurrence import publish_roll_event
        publish_roll_event(host, occurrence)
        batch = public_roll_batch(host, occurrence)
        for result in occurrence.results:
            log_numeric_result(host, controller=controller, stack_ref=stack_ref,
                               sides=self.sides, result=result, batch=batch)
        return occurrence


def publish_resolution_die_roll(
    host, *, controller: str, stack_ref: str, instruction_pointer: int, sides: int, roll_ordinal: int = 1,
) -> int:
    return RollPlan(sides).publish(
        host, controller=controller, stack_ref=stack_ref, instruction_pointer=instruction_pointer,
        roll_ordinal=roll_ordinal,
    )[0]


def choose_random_integer(minimum: int, maximum: int, *, seed, instruction_key: str, seat: str) -> int:
    if type(minimum) is not int or type(maximum) is not int or minimum >= maximum:
        raise ValueError("A random integer interval needs two ordered integer bounds")
    return _instruction_randomizer(
        seed=seed, instruction_key=instruction_key, namespace="integer-selection", seat=seat,
    ).randint(minimum, maximum)


def sample_identity_rows(rows, count, *, seed, instruction_key, namespace, seat):
    if type(count) is not int or count < 0:
        raise ValueError('Random selection count must be a nonnegative integer')
    members = sorted(rows,key=lambda row:row['object_id'])
    identities = [row['object_id'] for row in members]
    if any(type(oid) is not str or not oid for oid in identities) or len(identities)!=len(set(identities)):
        raise ValueError('Random selection requires distinct physical identities')
    randomizer = _instruction_randomizer(
        seed=seed, instruction_key=instruction_key, namespace=namespace, seat=seat,
    )
    return tuple(randomizer.sample(members,min(count,len(members))))
