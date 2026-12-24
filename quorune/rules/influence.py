"""CR 801.2 and 801.4–6. Restrict otherwise legal choices, never grant permissions."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from enum import Enum

from .influence_snapshot import EffectCause, EffectOrigin, InfluenceError, InfluenceSnapshot, in_scope, influence_snapshot


def influence_at_turn_start(
    seats: tuple[str, ...], radius: int | None, *, radii: Mapping[str, int] | None = None,
) -> InfluenceSnapshot | None:
    """Seats increase to the left. Unlimited games have no range restriction."""
    if type(seats) is not tuple:
        raise InfluenceError("Expected an ordered turn-start seat tuple")
    if radii is not None:
        # Align by identity before freezing. Mapping iteration order is irrelevant.
        if (not isinstance(radii, Mapping)
                or any(type(s) is not str for s in seats)
                or any(type(s) is not str for s in radii)
                or set(radii) != set(seats)
                or (radius is not None and (type(radius) is not int or radius < 0))):
            raise InfluenceError("Expected a radius for each turn-start seat")
        return InfluenceSnapshot(seats, tuple(radii[s] for s in seats))
    if radius is None:
        # Use the same ring validation even in unrestricted games.
        InfluenceSnapshot(seats, (0,) * len(seats))
        return None
    return InfluenceSnapshot(seats, (radius,) * len(seats))


class ChoiceKind(Enum):
    PLAYER = "player"
    OBJECT = "object"
    OPTION = "option"
    TARGET_PLAYER = "target_player"
    TARGET_OBJECT = "target_object"
    ACTIVATION = "activation"


@dataclass(frozen=True, slots=True)
class InfluenceChoice:
    """Controller belongs to the spell/effect. Chooser is the actual decision maker."""

    controller: str
    chooser: str
    kind: ChoiceKind

    def authorize(self, snapshot: InfluenceSnapshot | None, subject: object) -> bool:
        if type(self.kind) is not ChoiceKind:
            raise InfluenceError("Missing choice classification")
        if self.kind is ChoiceKind.ACTIVATION and self.controller != self.chooser:
            raise InfluenceError("The activator must control the proposed ability")
        if snapshot is None:
            return True
        if type(snapshot) is not InfluenceSnapshot:
            raise InfluenceError("Expected a typed influence snapshot")
        chooser_scope = snapshot.scope(self.chooser)
        controller_scope = snapshot.scope(self.controller)
        if self.kind is ChoiceKind.OPTION:
            # The option's consequences are checked on resolution, not here.
            return True
        if self.kind in (ChoiceKind.PLAYER, ChoiceKind.TARGET_PLAYER):
            if type(subject) is not str:
                raise InfluenceError("Expected a player seat")
            return snapshot.reaches(self.chooser, subject) and (
                self.kind is ChoiceKind.PLAYER or subject in controller_scope
            )
        # Subject must be a current engine object, never a submitted reference.
        from .influence_snapshot import object_controller

        controller = object_controller(subject)
        if controller is None:
            raise InfluenceError("Missing object controller information")
        snapshot.scope(controller)
        protector = getattr(subject, "battle_protector", None)
        if protector is not None:
            snapshot.scope(protector)
        return in_scope(subject, chooser_scope) and (
            self.kind is not ChoiceKind.TARGET_OBJECT or in_scope(subject, controller_scope)
        )


def opponents_for(
    active: tuple[str, ...], actor: str, groups: tuple[tuple[str, ...], ...],
) -> tuple[str, ...]:
    """Filter live seats by original team membership before applying range."""
    if (type(active) is not tuple or type(actor) is not str or actor not in active
            or any(type(s) is not str or not s.strip() for s in active)
            or len(set(active)) != len(active)):
        raise InfluenceError("Unknown active player or invalid active order")
    if type(groups) is not tuple or any(type(team) is not tuple or not team for team in groups):
        raise InfluenceError("Invalid team assignment")
    if not groups:
        return tuple(seat for seat in active if seat != actor)
    members = tuple(seat for team in groups for seat in team)
    if (any(type(s) is not str or not s.strip() for s in members)
            or len(members) != len(set(members)) or not set(active) <= set(members)):
        raise InfluenceError("Team membership must be unambiguous and cover every active seat")
    allies = next(team for team in groups if actor in team)
    return tuple(seat for seat in active if seat not in allies)


def eligible_choosers(
    snapshot: InfluenceSnapshot | None, controller: str, appropriate: tuple[str, ...],
) -> tuple[str, ...]:
    """801.5c. Only a required chooser role gets a fallback, never a target.

    The effect supplies live, role-eligible seats with team restrictions applied.
    Preserve its order locally. Use turn-start leftward order only for fallback.
    """
    if (type(appropriate) is not tuple or type(controller) is not str or not controller.strip()
            or any(type(s) is not str or not s.strip() for s in appropriate)
            or len(set(appropriate)) != len(appropriate)):
        raise InfluenceError("Invalid eligible chooser seats")
    if snapshot is None:
        return appropriate
    if type(snapshot) is not InfluenceSnapshot:
        raise InfluenceError("Expected a typed influence snapshot")
    # Validate membership and uniqueness against the frozen ring before fallback.
    local = snapshot.participants(controller, appropriate)
    if local or not appropriate:
        return local
    start = snapshot.seats.index(controller)
    for seat in snapshot.seats[start + 1:] + snapshot.seats[:start]:
        if seat in appropriate:
            return (seat,)
    raise InfluenceError("No appropriate seat in the turn-start ring")


@dataclass(frozen=True, slots=True)
class EmperorLayout:
    emperors: tuple[str, ...]
    radii: tuple[int, ...]


@dataclass(frozen=True, slots=True)
class TeamSides:
    groups: tuple[tuple[str, ...], ...]

    @property
    def starters(self) -> tuple[str, ...]:
        """Seats progress leftward, so even sides use the later middle seat."""
        return tuple(side[len(side) // 2] for side in self.groups)


def team_sides(seats: tuple[str, ...], teams: tuple[str, ...]) -> TeamSides:
    """Unwrap each contiguous side, preserving first-seen team order for the lottery."""
    if (type(teams) is not tuple or len(teams) != len(seats)
            or any(type(t) is not str or not t or t != t.strip() for t in teams)
            or len(set(teams)) < 2):
        raise InfluenceError("Expected two or more confirmed sides")
    sides: dict[str, list[str]] = {}
    # Start at the right edge of the first seat's side, even across index zero.
    start = 0
    while teams[start - 1] == teams[0]:
        start -= 1
    for index in range(start, start + len(seats)):
        team = teams[index]
        if team != teams[index - 1]:
            if team in sides:
                raise InfluenceError("Each team must sit together")
            sides[team] = []
        sides[team].append(seats[index])
    return TeamSides(tuple(tuple(side) for side in sides.values()))


def emperor_layout(seats: tuple[str, ...], teams: tuple[str, ...]) -> EmperorLayout:
    """CR 809.2, 809.6a. Resolve once, before anyone leaves the ring."""
    influence_at_turn_start(seats, None)
    sides = team_sides(seats, teams)
    width = len(sides.groups[0])
    if width < 3 or width % 2 == 0 or any(len(side) != width for side in sides.groups):
        raise InfluenceError("Expected equal sides with an unambiguous middle seat")
    emperors = set(sides.starters)
    centers = [i for i, seat in enumerate(seats) if seat in emperors]

    def distance(i, j):
        gap = abs(i - j)
        return min(gap, len(seats) - gap)

    radii = []
    for i, team in enumerate(teams):
        generals = sorted(distance(i, j) for j, other in enumerate(teams)
                          if other != team and j not in centers)
        # Equal distances still identify distinct opposing generals.
        radius = generals[1 if i in centers else 0]
        if i in centers and any(j != i and distance(i, j) <= radius for j in centers):
            raise InfluenceError("Opposing emperors must begin outside one another's reach")
        radii.append(radius)
    return EmperorLayout(tuple(seats[i] for i in centers), tuple(radii))



@dataclass(frozen=True, slots=True)
class TriggerSubject:
    """Controller and battle exception from the same side of a move."""
    controller: str
    battle_protector: str | None = None


@dataclass(frozen=True, slots=True)
class TriggerRange:
    snapshot: InfluenceSnapshot | None
    live: frozenset[str]

    @classmethod
    def current(cls, host):
        return cls(influence_snapshot(host.state), frozenset(host.active_seats))

    def allows(self, controller: str, *participants: str | TriggerSubject) -> bool:
        if not participants:
            raise InfluenceError("Expected an event participant")
        if controller not in self.live:
            return False
        return self.snapshot is None or all(
            self.includes(self.snapshot.scope(controller), subject)
            for subject in participants
        )


    def includes(self, seats, subject):
        if isinstance(subject, TriggerSubject):
            self.snapshot.scope(subject.controller)
            return in_scope(subject, seats)
        self.snapshot.scope(subject)
        return subject in seats


def trigger_observers(host, sources, *participants: str | TriggerSubject, source_zones=None):
    """CR 801.7. Use sealed event controllers, never the destination zone.

    Callers supply battlefield observers in event order (pre-move for leaves).
    An attacker becoming blocked is one subject. A block pair names both.
    """
    scope = TriggerRange.current(host)
    def visible(source):
        if scope.allows(source.controller, *participants):
            return True
        ring = scope.snapshot
        if (ring is None or not ring.planechase or ring.grand_melee
                or source.controller not in scope.live):
            return False
        zone = (source_zones or {}).get(source.object_id, source.zone)
        origin = EffectCause.public_origin(host, source, zone)
        if origin is not EffectOrigin.PLANAR:
            return False
        seats = ring.scope(source.controller, origin)
        return all(scope.includes(seats, subject) for subject in participants)

    return tuple(source for source in sources if visible(source))
