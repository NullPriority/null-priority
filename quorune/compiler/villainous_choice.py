"""Closed, seat-bound instructions for CR 701.55. No Oracle-text admission."""

from collections.abc import Mapping
from dataclasses import dataclass
from enum import Enum

from ..object_predicate import ObjectQuerySpec
from ..replacement.immutable import FrozenMap


OPERATION = "face_villainous_choice"


class Action(Enum):
    DRAW = "draw a card"
    LOSE_LIFE = "lose 1 life"
    SACRIFICE = "sacrifice a creature"

    def bind(self, player: str, *, controller: str) -> FrozenMap:
        if self is Action.DRAW:
            return FrozenMap({"op": "draw", "player": player, "count": 1, "private": True})
        if self is Action.LOSE_LIFE:
            return FrozenMap({"op": "life", "player": player, "delta": -1})
        if self is Action.SACRIFICE:
            # The ordinary single-seat quota owner considers legal objects
            # at execution time and does as much as possible (including zero).
            return FrozenMap({
                "op": "choose_cards_apnap", "actor": controller, "players": [player],
                "zone": "battlefield", "count": 1, "then": "sacrifice",
                "predicate": ObjectQuerySpec(zones=("battlefield",), types_all=("creature",)).to_dict(),
                "prompt": "Choose a creature to sacrifice.",
            })
        raise ValueError("Unsupported villainous action")


def _additional_counts(additional):
    extra = {} if additional is None else additional
    if (not isinstance(extra, Mapping)
            or any(type(p) is not str or not p or p.startswith("$") for p in extra)
            or any(type(n) is not int or n < 0 for n in extra.values())):
        raise ValueError("Invalid additional villainous choice count")
    return extra


@dataclass(frozen=True, slots=True)
class VillainousProgram:
    first: tuple[Action, ...]
    second: tuple[Action, ...]

    def __post_init__(self):
        for branch in (self.first, self.second):
            if type(branch) is not tuple or not branch or any(type(step) is not Action for step in branch):
                raise ValueError("Both villainous options require closed action programs")

    def compile(self, players, *, additional: Mapping[str, int] | None = None) -> dict:
        """Consume already resolved replacement counts, never client choices."""
        if (not isinstance(players, (tuple, list)) or not players
                or any(type(p) is not str or not p or p.startswith("$") for p in players)
                or len(set(players)) != len(players)):
            raise ValueError("Expected distinct bound players")
        extra = _additional_counts(additional)
        if not set(extra) <= set(players):
            raise ValueError("Invalid additional villainous choice count")
        return {
            "op": OPERATION,
            "branches": self.branches(),
            "counts": {player: 1 + extra.get(player, 0) for player in players},
        }

    def branches(self):
        return [[step.value for step in branch] for branch in (self.first, self.second)]

    @classmethod
    def from_branches(cls, branches):
        if (not isinstance(branches, (tuple, list)) or len(branches) != 2
                or any(not isinstance(row, (tuple, list)) for row in branches)
                or any(type(step) is not str for row in branches for step in row)):
            raise ValueError("Malformed villainous choice branches")
        return cls(*(tuple(Action(step) for step in row) for row in branches))

    @classmethod
    def decode(cls, effect):
        counts = effect.get("counts")
        if (effect.get("op") != OPERATION or not isinstance(counts, Mapping) or not counts
                or any(type(p) is not str or not p or p.startswith("$") for p in counts)
                or any(type(n) is not int or n < 1 for n in counts.values())):
            raise ValueError("Malformed villainous choice program")
        return cls.from_branches(effect.get("branches"))


# No admission hook. This lowering is for a complete instruction supplied
# by a trusted resolver. It deliberately does not guess at opponents,
# targets, replacement sources, or an unrecognized part of a branch.
@dataclass(frozen=True, slots=True)
class VillainousInstruction:
    program: VillainousProgram
    each_player: bool

    def __post_init__(self):
        if type(self.program) is not VillainousProgram or type(self.each_player) is not bool:
            raise ValueError("Malformed villainous instruction")

    @classmethod
    def parse(cls, text: str):
        subject, dash, options = text.strip().lower().removesuffix(".").partition(" — ")
        subjects = {"you face a villainous choice": False, "each player faces a villainous choice": True}
        parts = options.split(", or ")
        if not dash or subject not in subjects or len(parts) != 2:
            raise ValueError("Expected a closed two-option villainous choice")
        each = subjects[subject]
        vocabulary = {
            "that player draws a card": Action.DRAW,
            "that player loses 1 life": Action.LOSE_LIFE,
            "that player sacrifices a creature": Action.SACRIFICE,
        } if each else {action.value: action for action in Action}
        try:
            branches = tuple(tuple(vocabulary[step] for step in part.split(", then ")) for part in parts)
        except KeyError as exc:
            raise ValueError("Unsupported villainous consequence") from exc
        return cls(VillainousProgram(*branches), each)

    def compile(self, *, additional: Mapping[str, int] | None = None):
        """Keep the player scope unresolved until instruction execution."""
        return {
            "op": OPERATION, "schema_version": 1,
            "scope": "each" if self.each_player else "controller",
            "branches": self.program.branches(),
            "additional": dict(_additional_counts(additional)),
        }

    @classmethod
    def bind(cls, effect, *, controller, seats):
        """Resolve subjects once. Only bound rounds can survive suspension."""
        if (set(effect) != {"op", "schema_version", "scope", "branches", "additional"}
                or effect["op"] != OPERATION or type(effect["schema_version"]) is not int
                or effect["schema_version"] != 1 or effect["scope"] not in ("controller", "each")
                or not isinstance(effect["additional"], Mapping)):
            raise ValueError("Malformed villainous instruction")
        program = VillainousProgram.from_branches(effect["branches"])
        players = seats if effect["scope"] == "each" else (controller,)
        return program.compile(players, additional=effect["additional"])
