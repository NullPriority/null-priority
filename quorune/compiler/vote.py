"""Recognize the vote instruction alone. Outcome clauses need their own admission."""

from dataclasses import dataclass
import re
from typing import Literal

from ..replacement.immutable import FrozenMap


VOTE_OPERATION = "cast_vote"
_START = re.compile(r"Starting with (you|target player), each player votes for (.+)\.")
_OBJECT = "a nonland permanent you don't control"
_PAIR = re.compile(r"([a-z]+|0|[1-9][0-9]*) or ([a-z]+|0|[1-9][0-9]*)")


@dataclass(frozen=True, slots=True)
class VoteInstruction:
    starter: Literal["you", "target player"]
    kind: Literal["word", "number", "object"]
    values: tuple[str | int, ...] = ()

    def resolve_starter(self, controller, target_player):
        if self.starter == "target player":
            if type(target_player) is not str or not target_player:
                raise ValueError("Vote needs the resolved starting player")
            return target_player
        if target_player is not None:
            raise ValueError("Cannot override a controller-first vote")
        return controller


def parse_vote(text: str) -> VoteInstruction | None:
    match = _START.fullmatch(text) if type(text) is str else None
    if match is None:
        return None
    starter, body = match.groups()
    if body == _OBJECT:
        return VoteInstruction(starter, "object")
    pair = _PAIR.fullmatch(body)
    if pair is None:
        return None
    left, right = pair.groups()
    if left == right or left.isdigit() != right.isdigit():
        return None
    if left.isdigit():
        if max(len(left), len(right)) > 9:
            return None
        return VoteInstruction(starter, "number", (int(left), int(right)))
    return VoteInstruction(starter, "word", (left, right))


def compile_vote(text: str, *, controller: str, target_player: str | None = None,
                 vote_counts: dict[str, int] | None = None):
    """Bind after controller and additional vote effects have been resolved."""
    instruction = parse_vote(text)
    if instruction is None:
        return None
    counts = {} if vote_counts is None else vote_counts
    if type(controller) is not str or not controller or not isinstance(counts, dict):
        raise ValueError("Voting needs a controller and per-seat vote counts")
    first = instruction.resolve_starter(controller, target_player)
    return FrozenMap({"op": VOTE_OPERATION, "schema_version": 1, "player": first, "controller": controller,
                      "target_player": target_player,
                      "instruction": text, "vote_counts": counts})
