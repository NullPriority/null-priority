"""CR 701.38. One complete ballot is the unit of validation and publication."""

from collections.abc import Mapping
from dataclasses import dataclass

from ..compiler.vote import VOTE_OPERATION, compile_vote, parse_vote
from ..replacement.immutable import FrozenMap
from ..semantic_runtime.intents import RecordChoiceIntent
from .registry import SemanticChoiceRegistry
from .context import round_checkpoint, require_private_checkpoint, round_answer, round_binding
from .model import (
    DecisionMapChoice, SemanticChoiceError,
)
from .model import intent_completion, requested_preparation


_BASE = {"op", "schema_version", "controller", "player", "target_player", "instruction", "vote_counts"}
_PROGRESS = {"_order", "_bindings", "_ballots", "_stack", "_sizes", "_digest", "_source_bound", "_checkpoint_version"}


def _bindings(instruction, query, controller):
    if instruction.kind != "object":
        return tuple((str(value), value) for value in instruction.values)
    # Use public references only. Never project a physical id or printed identity.
    rows = tuple(row for row in query.objects(zones=("battlefield",))
                 if not row.phased_out and row.controller != controller and not any(
                     kind.casefold() == "land" for kind in row.types))
    if (not rows or any(type(value) is not str or not value.strip()
                        for row in rows for value in (row.ref, row.logical_object_id))
            or len({row.logical_object_id for row in rows}) != len(rows)
            or len({row.ref for row in rows}) != len(rows)):
        raise SemanticChoiceError("Vote requires distinct current nonland permanent references")
    return tuple(sorted((row.ref, row.logical_object_id) for row in rows))


@dataclass(frozen=True, slots=True)
class VotePlan:
    order: tuple[str, ...]
    counts: tuple[int, ...]
    bindings: tuple[tuple[str, str | int], ...]
    kind: str
    ballots: tuple[tuple[str, tuple[str, ...]], ...]
    source_binding: str | bool = False

    @property
    def voter(self):
        return self.order[len(self.ballots)]

    @property
    def slots(self):
        return tuple(f"vote:{i}" for i in range(self.counts[len(self.ballots)]))

    @classmethod
    def restore(cls, effect, controller, stack, query, program, *, pending=False):
        fields = set(effect)
        if pending or fields & _PROGRESS:
            require_private_checkpoint(effect)
        saved = fields == _BASE | _PROGRESS
        if (not saved and (pending or fields != _BASE)
                or effect["op"] != VOTE_OPERATION or effect["controller"] != controller
                or type(effect["schema_version"]) is not int or effect["schema_version"] != 1):
            raise SemanticChoiceError("Expected a complete vote instruction")
        if saved and round_checkpoint(effect, program)["_digest"] != effect["_digest"]:
            raise SemanticChoiceError("Vote history or program changed since preparation")
        instruction = parse_vote(effect["instruction"])
        if instruction is None:
            raise SemanticChoiceError("Only an explicit vote instruction can collect ballots")
        source, bound = round_binding(query, stack, controller, program[0])
        if (saved and effect["_source_bound"] != bound
                or source is not None and (source.semantic_key != program[0]
                    or instruction.starter == "target player"
                    and source.targets != (effect["target_player"],))):
            raise SemanticChoiceError("Vote lost its resolving source or starting target")
        seats = tuple(query.apnap_order)
        if (any(type(seat) is not str or not seat.strip() for seat in seats)
                or controller not in seats or len(set(seats)) != len(seats)
                or len(seats) != len(query.active_seats)
                or set(seats) != set(query.active_seats)):
            raise SemanticChoiceError("Voting requires current turn order and a live starter")
        try:
            starter = instruction.resolve_starter(controller, effect["target_player"])
            start = seats.index(starter)
        except ValueError as exc:
            raise SemanticChoiceError("Invalid vote starter") from exc
        order = seats[start:] + seats[:start]
        counts = effect["vote_counts"]
        if (not isinstance(counts, Mapping) or set(counts) - set(order)
                or any(type(n) is not int or n < 1 for n in counts.values())):
            raise SemanticChoiceError("Vote counts must be positive integers for current players")
        sizes = tuple(counts.get(seat, 1) for seat in order)
        bindings = _bindings(instruction, query, controller)
        if saved and (effect["_order"] != order or effect["_stack"] != stack
                      or effect["_sizes"] != sizes or effect["_bindings"] != bindings):
            raise SemanticChoiceError("Vote order, source, or alternative binding changed")
        ballots = effect.get("_ballots", ())
        if type(ballots) is not tuple or len(ballots) >= len(order):
            raise SemanticChoiceError("Invalid vote cursor")
        for index, row in enumerate(ballots):
            if type(row) is not tuple or len(row) != 2 or row[0] != order[index]:
                raise SemanticChoiceError("Saved ballot is out of turn")
            cls._validate(row[1], sizes[index], bindings)
        plan = cls(order, sizes, bindings, instruction.kind, ballots, bound)
        if effect["player"] != plan.voter:
            raise SemanticChoiceError("Another player must vote first")
        return plan

    @staticmethod
    def _validate(picks, count, bindings):
        options = dict(bindings)
        if (type(picks) is not tuple or len(picks) != count
                or any(type(key) is not str or key not in options for key in picks)):
            raise SemanticChoiceError("A ballot must contain exactly the granted votes for listed options")

    def tally(self, ballots):
        """Keep numeric alternatives typed and expose only public object keys."""
        totals = dict.fromkeys((key for key, _ in self.bindings), 0)
        for _, ballot in ballots:
            for key in ballot:
                totals[key] += 1
        return tuple((value if self.kind == "number" else key, totals[key])
                     for key, value in self.bindings)

    def choice(self) -> DecisionMapChoice:
        return DecisionMapChoice("votes", self.slots, len(self.slots),
                                 tuple(key for key, _ in self.bindings),
                                 companion_schema=FrozenMap({"voter": self.voter}))

    def cast(self, response):
        votes = round_answer(response, self.choice())
        if not isinstance(votes, Mapping) or set(votes) != set(self.slots):
            raise SemanticChoiceError("Submit every vote together")
        picks = tuple(votes[slot] for slot in self.slots)
        self._validate(picks, len(self.slots), self.bindings)
        return (*self.ballots, (self.voter, picks))


@dataclass(frozen=True, slots=True)
class VoteChoiceHandler:
    requires_round_responder = True
    operation: str = VOTE_OPERATION
    handler_id: str = "choice.vote.public.v1"
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("701.38a", "701.38b", "701.38c", "701.38d")
    capability_dependencies: tuple[str, ...] = ()
    continuation_fields: tuple[str, ...] = tuple(sorted((_BASE | _PROGRESS) - {"op"}))
    private_data: tuple[str, ...] = ("Object incarnation bindings",)
    projected_fields: tuple[str, ...] = ("prompt", "ballots", "legal_actions.choice_schema")
    mutation_path: tuple[str, ...] = ("RecordChoiceIntent",)
    replay_fixture: str = "vote-second-voter"
    test_modules: tuple[str, ...] = ("tests.test_vote",)

    def prepare(self, effect, context):
        program = (context.semantic_program_id, context.semantic_program_version)
        plan = VotePlan.restore(effect, context.stack_controller, context.stack_ref, context.query, program)
        if context.actor != plan.voter:
            raise SemanticChoiceError("Only the current voter can receive the ballot")
        choice = plan.choice()
        public = FrozenMap({"stack": context.stack_ref, "ballots": plan.ballots, "kind": plan.kind})
        saved = round_checkpoint({
            **effect, "_order": plan.order, "_bindings": plan.bindings,
            "_source_bound": plan.source_binding,
            "_stack": context.stack_ref, "_sizes": plan.counts, "_ballots": plan.ballots,
        }, program)
        return requested_preparation(
            prompt="Cast all your votes together.",
            choice=choice,
            public_context=public,
            continuation_effect=saved,
        )

    def complete(self, continuation, response, query):
        frame = continuation.semantic_frame
        if (continuation.handler_id != self.handler_id or type(continuation.handler_version) is not int
                or continuation.handler_version != self.schema_version
                or frame.stack_object != continuation.stack_ref):
            raise SemanticChoiceError("Vote continuation lost its handler or stack source")
        effect = continuation.effect
        program = (frame.semantic_program_id, frame.semantic_program_version)
        plan = VotePlan.restore(effect, frame.controller, continuation.stack_ref, query, program, pending=True)
        ballots = plan.cast(response)
        picks = ballots[-1][1]
        # Object refs are public. Incarnations remain internal to pending state.
        values = dict(plan.bindings)
        outcomes = tuple(values[key] for key in picks) if plan.kind == "number" else picks
        details = {"stack": continuation.stack_ref, "player": plan.voter,
                   "kind": plan.kind, "votes": outcomes}
        following = ()
        if len(ballots) < len(plan.order):
            following = (round_checkpoint({
                **effect, "_ballots": ballots, "player": plan.order[len(ballots)],
            }, program),)
        else:
            tally = plan.tally(ballots)
            details["tally"] = tally
            details["totals"] = {str(key): count for key, count in tally}
        event = RecordChoiceIntent(plan.voter, "vote.cast", f"{plan.voter} voted.", FrozenMap(details))
        return intent_completion(intent=event, prepend_effects=following)


# Adding a handler to defaults would make the operation pass semantic support
# discovery before its card-specific outcome and dependency checks exist.
VOTE_REGISTRY = SemanticChoiceRegistry((VoteChoiceHandler(),)).freeze()


def councils_dilemma_vote_totals(
    details: Mapping[str, object],
    options: tuple[str, str],
) -> tuple[int, int]:
    """Validate and extract additive (first, second) vote totals from a completed vote."""
    if (
        not isinstance(options, tuple)
        or len(options) != 2
        or any(type(option) is not str or not option for option in options)
        or options[0] == options[1]
    ):
        raise SemanticChoiceError("Council's dilemma requires two distinct option names")
    if not isinstance(details, Mapping):
        raise SemanticChoiceError("Vote completion details must be a mapping")
    totals = details.get("totals")
    if not isinstance(totals, Mapping) or set(totals) != set(options):
        raise SemanticChoiceError("Vote totals must match the exact two dilemma options")
    first = totals[options[0]]
    second = totals[options[1]]
    if type(first) is not int or first < 0 or type(second) is not int or second < 0:
        raise SemanticChoiceError("Vote totals must be nonnegative integers")
    return first, second


def prepare_vote(text, context, *, target_player=None, vote_counts=None):
    """Start a bound public vote, leaving unrelated instructions to their owners."""
    instruction = parse_vote(text)
    if instruction is None:
        return None
    if instruction.starter == "target player" and target_player is None:
        source, _ = round_binding(context.query, context.stack_ref, context.stack_controller,
                              context.semantic_program_id)
        if source is None or len(source.targets) != 1 or type(source.targets[0]) is not str:
            raise SemanticChoiceError("Expected one resolved starting player")
        target_player, = source.targets
    effect = compile_vote(text, controller=context.stack_controller,
                          target_player=target_player, vote_counts=vote_counts)
    if effect is None:
        return None
    return VOTE_REGISTRY.handler_for_operation(effect["op"]).prepare(effect, context)
