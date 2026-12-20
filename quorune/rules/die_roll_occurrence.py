from __future__ import annotations

"""Plan retained dice samples without changing the original instruction key."""

from dataclasses import dataclass, field, replace

from .random_selection import valid_die_size, roll_fixed_die


@dataclass(frozen=True, slots=True)
class PlanarRoll:
    """CR 901.9d. A roll occurrence without a numeric sample or result."""

    seat: str
    face: str

    def __post_init__(self) -> None:
        if (type(self.seat) is not str or not self.seat or type(self.face) is not str
                or self.face not in ("planeswalker", "chaos", "blank")):
            raise ValueError("Expected a roller and a planar symbol")

    @classmethod
    def sample(cls, die: tuple[str, ...], *, seed: int, instruction_key: str, seat: str) -> PlanarRoll:
        from ..planar import PlanarSetup

        PlanarSetup.validate_die(die)
        if type(seed) is not int or type(instruction_key) is not str or not instruction_key:
            raise ValueError("Expected a replay seed and instruction identity")
        index = roll_fixed_die(len(die), seed=seed, instruction_key=instruction_key, seat=seat)
        return cls(seat, die[index - 1])


def numeric_results(roll: FixedDieRollOccurrence | PlanarRoll) -> tuple[int, ...]:
    """Numeric observers receive no result at all for a planar roll."""
    if isinstance(roll, PlanarRoll):
        return ()
    if isinstance(roll, FixedDieRollOccurrence):
        return roll.results
    raise ValueError("Expected a die occurrence")


@dataclass(frozen=True, slots=True)
class FixedDieRollOccurrence:
    seat: str
    instruction_key: str
    sides: int
    samples: tuple[int, ...]
    ignored_indices: tuple[int, ...]
    results: tuple[int, ...]

    def __post_init__(self) -> None:
        if (type(self.seat) is not str or not self.seat
                or type(self.instruction_key) is not str or not self.instruction_key
                or not valid_die_size(self.sides)
                or not isinstance(self.samples, tuple) or not self.samples
                or any(type(value) is not int or not 1 <= value <= self.sides for value in self.samples)
                or not isinstance(self.ignored_indices, tuple)
                or any(type(index) is not int or not 0 <= index < len(self.samples) for index in self.ignored_indices)
                or self.ignored_indices != tuple(sorted(set(self.ignored_indices)))
                or not isinstance(self.results, tuple) or not self.results
                or len(self.results) != len(self.samples) - len(self.ignored_indices)
                or any(type(value) is not int for value in self.results)):
            raise ValueError("A die roll requires exact sample, retention, and result identities")

    @property
    def retained_natural_results(self) -> tuple[int, ...]:
        return tuple(value for index, value in enumerate(self.samples) if index not in self.ignored_indices)

    @property
    def ignored_natural_results(self) -> tuple[int, ...]:
        return tuple(self.samples[index] for index in self.ignored_indices)

    @property
    def rolled_doubles(self) -> bool:
        return len(self.results) == 2 and self.results[0] == self.results[1]

    @property
    def single_result(self) -> int:
        if len(self.results) != 1:
            raise ValueError("This instruction requires one retained die result")
        return self.results[0]


def plan_fixed_die_roll(sides: int, *, seed, instruction_key: str, seat: str,
                        rolls: int = 1, extra_rolls: int = 0,
                        ignore_lowest: int = 0) -> FixedDieRollOccurrence:
    """Sample the original die at its legacy key, then add keyed samples when required."""
    if (not valid_die_size(sides) or type(seat) is not str or not seat
            or type(instruction_key) is not str or not instruction_key):
        raise ValueError("Expected a numeric die and a resolving instruction")
    if (type(rolls) is not int or rolls < 1 or type(extra_rolls) is not int or extra_rolls < 0
            or type(ignore_lowest) is not int or not 0 <= ignore_lowest < rolls + extra_rolls):
        raise ValueError("A planned die instruction needs at least one retained sample")
    keys = (instruction_key, *(f"{instruction_key}|die:{index + 1}" for index in range(1, rolls + extra_rolls)))
    samples = tuple(roll_fixed_die(sides, seed=seed, instruction_key=key, seat=seat) for key in keys)
    by_value = sorted(range(len(samples)), key=lambda index: (samples[index], index))
    ignored = tuple(sorted(by_value[:ignore_lowest]))
    results = tuple(value for index, value in enumerate(samples) if index not in ignored)
    return FixedDieRollOccurrence(seat, instruction_key, sides, samples, ignored, results)


@dataclass(frozen=True, slots=True)
class DieModifier:
    """Trusted instruction or effect, bound to a retained position. None means reroll."""

    source: str
    index: int
    delta: int | None
    optional: bool = False
    life: int = 0
    generic_mana: int = 0

    def __post_init__(self):
        if (type(self.source) is not str or not self.source
                or type(self.index) is not int or self.index < 0
                or (self.delta is not None and (type(self.delta) is not int or not self.delta))
                or type(self.optional) is not bool
                or any(type(n) is not int or n < 0 for n in (self.life, self.generic_mana))
                or (self.life and self.generic_mana)):
            raise ValueError("Invalid die modifier or price")


@dataclass(frozen=True, slots=True)
class ModifierDecision:
    source: str
    accept: bool

    def __post_init__(self):
        if type(self.source) is not str or not self.source or type(self.accept) is not bool:
            raise ValueError("A modifier decision requires a source and an exact choice")


@dataclass(frozen=True, slots=True)
class ModifierPlan:
    """Server-owned replay of one occurrence. Never deserialize prices from a reply.

    Rebuild from trusted effects and committed decisions on resume. The seed and
    effect identities stay private. No future sample is drawn for an offer.
    """

    original: FixedDieRollOccurrence
    effects: tuple[DieModifier, ...]
    seed: int | None = field(repr=False)
    decisions: tuple[ModifierDecision, ...] = ()
    occurrence: FixedDieRollOccurrence = field(init=False)

    def __post_init__(self):
        if (not isinstance(self.original, FixedDieRollOccurrence)
                or self.original.results != self.original.retained_natural_results
                or not isinstance(self.effects, tuple)
                or not isinstance(self.decisions, tuple)
                or any(not isinstance(effect, DieModifier) or effect.index >= len(self.original.results)
                       for effect in self.effects)
                or (self.seed is not None and type(self.seed) is not int)
                or (self.seed is None and any(row.delta is None for row in self.effects))
                or len({effect.source for effect in self.effects}) != len(self.effects)):
            raise ValueError("Expected unique modifiers on an unmodified retained occurrence")
        remaining = self.effects
        for decision in self.decisions:
            self._selected(self._stage(remaining), decision)
            remaining = tuple(row for row in remaining if row.source != decision.source)
        object.__setattr__(self, "occurrence", self._replay())

    @staticmethod
    def _stage(pending):
        return tuple(effect for effect in pending if effect.delta is None) or pending

    @property
    def eligible(self) -> tuple[DieModifier, ...]:
        used = {row.source for row in self.decisions}
        pending = tuple(effect for effect in self.effects if effect.source not in used)
        return self._stage(pending)

    def choose(self, actor: str, decision: ModifierDecision) -> ModifierPlan:
        """Resolve a free choice. Accepted paid choices must go through the host."""
        effect = self.validate_choice(actor, decision)
        if decision.accept and (effect.life or effect.generic_mana):
            raise ValueError("A paid modifier requires payment before application")
        return replace(self, decisions=(*self.decisions, decision))

    def validate_choice(self, actor: str, decision: ModifierDecision) -> DieModifier:
        if type(actor) is not str or actor != self.original.seat:
            raise ValueError("Only the roller orders die modifiers")
        return self._selected(self.eligible, decision)

    @staticmethod
    def _selected(eligible, decision):
        if not isinstance(decision, ModifierDecision):
            raise ValueError("Invalid modifier decision")
        effect = next((row for row in eligible if row.source == decision.source), None)
        if effect is None or (not decision.accept and not effect.optional):
            raise ValueError("Unavailable or out-of-order die modifier")
        return effect

    def _replay(self) -> FixedDieRollOccurrence:
        occurrence = self.original
        effects = {row.source: row for row in self.effects}
        ordinal = 0
        for decision in self.decisions:
            if not decision.accept:
                continue
            effect = effects[decision.source]
            if effect.delta is None:
                ordinal += 1
                face = roll_fixed_die(
                    occurrence.sides, seed=self.seed, seat=occurrence.seat,
                    instruction_key=f"{occurrence.instruction_key}|reroll:{ordinal}",
                )
                # Replace the retained position in place. Extra dice and ignored
                # positions are unchanged. The original still holds all samples.
                retained = [i for i in range(len(occurrence.samples)) if i not in occurrence.ignored_indices]
                samples = list(occurrence.samples)
                samples[retained[effect.index]] = face
                values = list(occurrence.results)
                values[effect.index] = face
                occurrence = replace(occurrence, samples=tuple(samples), results=tuple(values))
            else:
                values = list(occurrence.results)
                values[effect.index] += effect.delta
                occurrence = replace(occurrence, results=tuple(values))
        return occurrence

    def finish(self) -> FixedDieRollOccurrence:
        if self.eligible:
            raise ValueError("Cannot publish a die before all modifier decisions")
        return self.occurrence


def publish_roll_event(host, occurrence):
    """One roll trigger per instruction, even when numerical observers see nothing."""
    numeric_results(occurrence)
    dispatch = getattr(host, "_dispatch_semantic_event", None)
    if dispatch is not None:
        dispatch("random.dice.rolled", {"player": occurrence.seat})
    from ..semantic_runtime.p2_combat_triggers_11_runtime import dispatch_numeric_die_results

    dispatch_numeric_die_results(host, occurrence)
