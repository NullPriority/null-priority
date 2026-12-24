"""Pregame seating and options for CR 806-809 and 811.

Seat order proceeds leftward. A caller supplies a confirmed public seating,
never decks or hands. This value does not enable a variant in a live room.
"""
from __future__ import annotations

from dataclasses import dataclass, field, replace
from enum import Enum

from ..variant_setup import FirstChoice, Profile, Seat, VariantSetup
from .influence import influence_at_turn_start, opponents_for, team_sides
from .influence_snapshot import InfluenceSnapshot


class Variant(Enum):
    FREE_FOR_ALL = "free_for_all"
    GRAND_MELEE = "grand_melee"
    TEAM_VS_TEAM = "team_vs_team"
    EMPEROR = "emperor"
    ALTERNATING_TEAMS = "alternating_teams"


class Attack(Enum):
    LEFT = "left"
    RIGHT = "right"
    MULTIPLE = "multiple"


class Default(Enum):
    USE_VARIANT = "use_variant"


def _labels(values: tuple[str, ...]) -> bool:
    return type(values) is tuple and all(
        type(value) is str and value and value == value.strip() for value in values
    )


@dataclass(frozen=True, slots=True)
class VariantSpec:
    variant: Variant
    seats: tuple[str, ...]
    teams: tuple[str, ...]
    attack: Attack
    radius: int | None
    deploy: bool
    radii: tuple[int, ...] | None = None

    @classmethod
    def randomized(cls, variant, seats, *, starter, seed, **options):
        """Keep per-player choices attached to their original seat identities."""
        from ..model import SeatingPlan

        if variant in (Variant.TEAM_VS_TEAM, Variant.EMPEROR):
            raise ValueError("Use confirmed team seating and a team lottery")
        order = SeatingPlan.sample(seats, starter, seed).order
        for key in ("teams", "radii"):
            values = options.get(key)
            if type(values) is tuple and values:
                mapping = dict(zip(seats, values, strict=True))
                options[key] = tuple(mapping[seat] for seat in order)
        return cls.resolve(variant, order, **options)

    @classmethod
    def resolve(
        cls, variant: Variant, seats: tuple[str, ...], *,
        teams: tuple[str, ...] = (),
        attack: Attack | Default = Default.USE_VARIANT,
        radius: int | None | Default = Default.USE_VARIANT,
        deploy: bool | Default = Default.USE_VARIANT, radii: tuple[int, ...] | None = None,
    ) -> VariantSpec:
        """Seal agreed options. Explicit None means unrestricted influence.

        Exactly one attack option is represented. Omission selects the
        existing multiplayer default (multiple) except in Grand Melee.
        """
        if attack is Default.USE_VARIANT:
            attack = Attack.LEFT if variant is Variant.GRAND_MELEE else Attack.MULTIPLE
        if radius is Default.USE_VARIANT:
            if variant is Variant.GRAND_MELEE:
                radius = 1
            elif variant is Variant.ALTERNATING_TEAMS:
                radius = 2
            else:
                radius = None
        if deploy is Default.USE_VARIANT:
            deploy = variant is Variant.EMPEROR
        if variant is Variant.EMPEROR and radii is None:
            from .influence import emperor_layout

            radii = emperor_layout(seats, teams).radii
        return cls(variant, seats, teams, attack, radius, deploy, radii)

    def __post_init__(self) -> None:
        if type(self.variant) is not Variant or type(self.attack) is not Attack:
            raise ValueError("Select a variant and exactly one attack mode")
        if type(self.deploy) is not bool:
            raise ValueError("Expected an explicit deploy flag")
        minimum = 2 if self.variant is Variant.TEAM_VS_TEAM else 3
        if not _labels(self.seats) or len(self.seats) < minimum:
            raise ValueError("Multiplayer requires enough distinct seats")
        if self.radii is not None and (
            type(self.radii) is not tuple or self.variant is Variant.GRAND_MELEE
        ):
            raise ValueError("Invalid per-seat ranges")
        influence_at_turn_start(self.seats, self.radius, radii=self.ranges(self.seats))
        if not _labels(self.teams):
            raise ValueError("Invalid team labels")
        if self.variant is Variant.ALTERNATING_TEAMS:
            count = len(set(self.teams))
            if count < 2 or len(self.teams) != len(self.seats) or len(self.seats) % count:
                raise ValueError("Expected at least two equal teams")
            # Equal circular gaps imply a permutation of all teams repeated
            # once per member. This also checks the last-to-first boundary.
            if self.teams != self.teams[:count] * (len(self.seats) // count):
                raise ValueError("Expected uniformly spaced teams")
        elif self.variant is Variant.TEAM_VS_TEAM:
            team_sides(self.seats, self.teams)
        elif self.variant is Variant.EMPEROR:
            from .influence import emperor_layout

            layout = emperor_layout(self.seats, self.teams)
            if (self.radius is not None or self.radii != layout.radii
                    or self.attack is not Attack.MULTIPLE or not self.deploy):
                raise ValueError("Unsupported Emperor options")
        elif self.teams or self.deploy:
            raise ValueError("Individual competition forbids teams and deploy")
        if self.variant is Variant.GRAND_MELEE and (
            self.radius != 1 or self.attack is not Attack.LEFT
        ):
            raise ValueError("Grand Melee requires range one and attack left")

    @property
    def groups(self) -> tuple[tuple[str, ...], ...]:
        if self.variant in (Variant.TEAM_VS_TEAM, Variant.EMPEROR):
            return team_sides(self.seats, self.teams).groups
        return tuple(
            tuple(seat for seat, label in zip(self.seats, self.teams) if label == team)
            for team in dict.fromkeys(self.teams)
        )

    @property
    def starting_candidates(self) -> tuple[str, ...] | None:
        """One candidate per side. Seats increase to the left."""
        if self.variant in (Variant.TEAM_VS_TEAM, Variant.EMPEROR):
            return team_sides(self.seats, self.teams).starters
        return None

    def first_by_lot(self, seed: int | None) -> str | None:
        """CR 808.4 and 809.4. Draw one side, preserving the replay stream."""
        from random import Random

        candidates = self.starting_candidates
        if candidates is None:
            return None
        if type(seed) is not int:
            raise ValueError("Side lottery requires a recorded integer seed")
        return Random(f"{seed}|variant|first").choice(candidates)

    def ranges(self, live):
        if self.radii is None:
            return None
        return {seat: radius for seat, radius in zip(self.seats, self.radii, strict=True)
                if seat in live}

    def public_options(self) -> dict:
        return {
            "variant": self.variant.value,
            "attack": self.attack.value,
            "deploy": self.deploy,
            "range_of_influence": self.radius,
            **({"radii": self.radii} if self.radii is not None else {}),
        }

    def melee_turns(self, first: str, *, planechase: bool = False) -> MeleeTurns:
        return MeleeTurns.open(TurnRoster(self, self.seats, planechase), first)

    def turn_start(self, live: tuple[str, ...]) -> TurnRoster:
        """Take a fresh snapshot from live membership in original ring order."""
        return TurnRoster(self, live)


@dataclass(frozen=True, slots=True)
class TurnRoster:
    spec: VariantSpec
    seats: tuple[str, ...]
    planechase: bool = False
    influence: InfluenceSnapshot | None = field(init=False)

    def __post_init__(self) -> None:
        if type(self.spec) is not VariantSpec or not _labels(self.seats) or not self.seats:
            raise ValueError("Expected a sealed multiplayer setup and live members")
        if type(self.planechase) is not bool:
            raise ValueError("Invalid Planechase setting")
        ordered = tuple(seat for seat in self.spec.seats if seat in self.seats)
        if len(ordered) != len(self.seats):
            raise ValueError("Unknown or duplicate live seat")
        object.__setattr__(self, "seats", ordered)
        snapshot = influence_at_turn_start(ordered, self.spec.radius, radii=self.spec.ranges(ordered))
        if snapshot is not None:
            snapshot = replace(
                snapshot, planechase=self.planechase,
                grand_melee=self.spec.variant is Variant.GRAND_MELEE,
            )
        object.__setattr__(self, "influence", snapshot)

    def opponents(self, actor: str) -> tuple[str, ...]:
        return opponents_for(self.seats, actor, self.spec.groups)

    def team_access(self, actor: str) -> dict:
        """Hand inspection is read-only and independent of range."""
        index = self.seats.index(actor)
        adjacent = (self.seats[index - 1], self.seats[(index + 1) % len(self.seats)])
        allies = tuple(s for side in self.spec.groups if actor in side
                       for s in side if s in self.seats and s != actor)
        return {
            "discussion": allies,
            "inspect_hands": tuple(s for s in allies if
                                   self.spec.variant in (Variant.TEAM_VS_TEAM, Variant.EMPEROR) or s in adjacent),
        }

    def attack_seats(self, actor: str) -> tuple[str, ...]:
        """Opening seat restrictions only, before object-specific legality."""
        opponents = self.opponents(actor)
        index = self.seats.index(actor)
        left = self.seats[(index + 1) % len(self.seats)]
        right = self.seats[index - 1]
        if self.spec.attack is Attack.LEFT:
            allowed = (left,)
        elif self.spec.attack is Attack.RIGHT:
            allowed = (right,)
        elif self.spec.variant in (Variant.ALTERNATING_TEAMS, Variant.EMPEROR):
            allowed = (left, right)
        else:
            allowed = opponents
        reach = self.influence
        return tuple(
            seat for seat in opponents
            if seat in allowed and (reach is None or reach.reaches(actor, seat))
        )


@dataclass(frozen=True, slots=True, kw_only=True)
class MultiplayerSetup(VariantSetup):
    """An ordinary supplement plan with a sealed multiplayer seating."""

    opening: TurnRoster

    @property
    def multiplayer(self) -> VariantSpec:
        return self.opening.spec

    def __post_init__(self) -> None:
        if (
            self.profile is not Profile.PLANECHASE
            or type(self.opening) is not TurnRoster
            or not self.opening.planechase
            or self.opening.seats != self.multiplayer.seats
            or self.multiplayer.seats != tuple(zone.owner for zone in self.command)
            or self.teams != self.multiplayer.groups
            or self.villains
        ):
            raise ValueError("Options must match this seating")
        if self.multiplayer.variant is Variant.GRAND_MELEE:
            if type(self.decision) is not FirstChoice or self.decision.selected != self.first:
                raise ValueError("Marker one must match the recorded starter")
            self.decision.validate(self.opening.seats)
        # The existing PlanarSetup.finish_opening reveals for one seat.
        # A Grand Melee needs a starting plane per turn marker (901.14a).
        # Permit the sealed preflight but refuse to advance it as ordinary FFA.
        if self.multiplayer.variant is Variant.GRAND_MELEE and any(
            zone.placed for zone in self.command
        ):
            raise ValueError("Grand Melee opening requires turn-marker assignments")

    @property
    def shared_turns(self) -> bool:
        # This plan resolves individual turns even for contiguous teams.
        return False

    @property
    def attack_multiple(self) -> bool:
        return self.multiplayer.attack is Attack.MULTIPLE

    @property
    def range_of_influence(self) -> int | None:
        return self.multiplayer.radius

    def turn_start(self, live: tuple[str, ...]) -> TurnRoster:
        return TurnRoster(self.multiplayer, live, planechase=True)

    def melee_turns(self) -> MeleeTurns:
        return MeleeTurns.open(self.opening, self.first)

    def _opening_roster(self) -> TurnRoster:
        return self.opening


def resolve_setup(
    profile: Profile, seats: tuple[Seat, ...], seed: int, *,
    die: tuple[str, ...], multiplayer: VariantSpec | Variant | None = None,
    decision: FirstChoice | None = None, operations=(),
) -> VariantSetup:
    """Resolve Planechase options before the supplement owner draws randomness.

    CR 901.2 defaults to ordinary FFA above two seats. A request is bound to
    physical seat order, independent of the randomly chosen starting seat.
    """
    if profile is not Profile.PLANECHASE:
        raise ValueError("Expected Planechase")
    if type(seats) is not tuple or any(type(seat) is not Seat for seat in seats):
        raise ValueError("Expected immutable seating")
    names = tuple(seat.name for seat in seats)
    # The enum requests a new draw. A sealed spec already describes
    # confirmed seating and must never trigger a second shuffle.
    if (multiplayer is Variant.GRAND_MELEE or
            (type(multiplayer) is VariantSpec and multiplayer.variant is Variant.GRAND_MELEE)):
        if len(names) < 4:
            raise ValueError("Expected at least one marker")
    if multiplayer is Variant.GRAND_MELEE or multiplayer is Variant.FREE_FOR_ALL:
        from ..planar import PlanarSetup

        # Invalid equipment must fail before even the seating draw.
        PlanarSetup.validate(seats, die)
        if len(names) < 3:
            raise ValueError("Random multiplayer seating needs at least three seats")
        multiplayer = VariantSpec.randomized(
            multiplayer, names, starter=names[0], seed=seed)
        by_name = {seat.name: seat for seat in seats}
        names = multiplayer.seats
        seats = tuple(by_name[name] for name in names)
    if multiplayer is None and len(names) > 2:
        multiplayer = VariantSpec.resolve(Variant.FREE_FOR_ALL, names)
    if multiplayer is not None and (
        type(multiplayer) is not VariantSpec or multiplayer.seats != names
    ):
        raise ValueError("Multiplayer settings belong to another seating")
    plan = VariantSetup.resolve(
        profile, seats, seed, die=die, decision=decision,
        operations=operations, _multiplayer=multiplayer,
    )
    if multiplayer is None:
        return plan
    return MultiplayerSetup(
        plan.profile, plan.first, plan.villains, multiplayer.groups,
        plan.life_pools, plan.hand_sizes, plan.command, plan.die,
        decision=plan.decision, opening=TurnRoster(multiplayer, names, planechase=True),
    )


@dataclass(frozen=True, slots=True)
class TurnMarker:
    number: int
    holder: str
    turn: TurnRoster | None
    removals: int = 0
    sequence: int = 1
    extra: bool = False
    waiting_extra: bool = False
    normal_due: bool = False


@dataclass(frozen=True, slots=True)
class MeleeTurns:
    """Immutable marker scheduler. A waiting holder has no turn snapshot."""
    ring: tuple[str, ...]
    live: tuple[str, ...]
    markers: tuple[TurnMarker, ...]
    opening: TurnRoster
    deferred: tuple[tuple[str, int], ...]
    range_ring: tuple[str, ...]

    @classmethod
    def open(cls, opening: TurnRoster, first: str) -> MeleeTurns:
        from ..model import MarkerPlan, SeatingPlan

        if (type(opening) is not TurnRoster or opening.spec.variant is not Variant.GRAND_MELEE
                or opening.seats != opening.spec.seats):
            raise ValueError("Expected a complete Grand Melee")
        order = SeatingPlan.rotate(opening.seats, first)
        return cls._snapshot(opening, MarkerPlan.confirmed(order))

    @classmethod
    def _snapshot(cls, opening, plan, previous=()):
        prior = {m.number: m for m in previous}
        roster = TurnRoster(opening.spec, plan.range_ring, opening.planechase)
        markers = []
        for number, turn in plan.markers.items():
            marker = TurnMarker(number, turn.holder, roster if turn.active else None,
                                turn.removals, turn.sequence, turn.extra,
                                turn.waiting_extra, turn.normal_due)
            old = prior.get(number)
            markers.append(old if marker == old else marker)
        return cls(plan.seating.order, plan.live, tuple(markers), opening,
                   tuple(plan.deferred.items()), plan.range_ring)

    def marker_plan(self):
        """Fork a private scheduler from public turn data before any stack actions."""
        from ..model import MarkerPlan, MarkerTurn

        from ..model import SeatingPlan

        if (type(self.opening) is not TurnRoster
                or self.opening.spec.variant is not Variant.GRAND_MELEE
                or self.opening.seats != self.opening.spec.seats
                or type(self.ring) is not tuple or not self.ring
                or self.ring != SeatingPlan.rotate(self.opening.seats, self.ring[0])
                or type(self.markers) is not tuple
                or any(type(m) is not TurnMarker or type(m.holder) is not str
                       for m in self.markers)
                or type(self.deferred) is not tuple
                or any(type(pair) is not tuple or len(pair) != 2 or type(pair[0]) is not str
                       for pair in self.deferred)):
            raise ValueError("Marker data disagrees with sealed seating")
        plan = MarkerPlan.confirmed(self.ring)
        plan.live = self.live
        plan.range_ring = self.range_ring
        plan.deferred = dict(self.deferred)
        plan.markers = {
            m.number: MarkerTurn(m.holder, active=m.turn is not None,
                                 sequence=m.sequence, removals=m.removals,
                                 extra=m.extra, waiting_extra=m.waiting_extra,
                                 normal_due=m.normal_due)
            for m in self.markers
        }
        if len(plan.markers) != len(self.markers) or len(plan.deferred) != len(self.deferred):
            raise ValueError("Duplicate marker or deferred seat")
        plan.validate()
        # MarkerPlan carries activation flags, not the attack rosters. Compare
        # against its canonical projection before using any restored roster.
        if self != self._snapshot(self.opening, plan):
            raise ValueError("Stale marker roster")
        return plan

    @property
    def holders(self):
        return tuple(m.holder for m in self.marker_plan().markers.values())

    def defenders(self, number: int) -> tuple[str, ...]:
        self.marker_plan()
        marker = self._active(number)
        if marker.holder not in self.live:
            return ()
        return tuple(s for s in marker.turn.attack_seats(marker.holder) if s in self.live)

    def _active(self, number):
        for marker in self.markers:
            if type(number) is int and marker.number == number and marker.turn is not None:
                return marker
        raise ValueError("Expected an active marker")

    def depart(self, seats: tuple[str, ...]) -> MeleeTurns:
        if not _labels(seats):
            raise ValueError("Expected seat names")
        plan = self.marker_plan()
        plan.depart(seats)
        return self._snapshot(self.opening, plan, self.markers)

    def grant_extra(self, seat: str) -> MeleeTurns:
        plan = self.marker_plan()
        plan.grant_extra(seat)
        return self._snapshot(self.opening, plan, self.markers)

    def end(self, number: int) -> MeleeTurns:
        plan = self.marker_plan()
        plan.finish(number)
        return self._snapshot(self.opening, plan, self.markers)
