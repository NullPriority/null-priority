"""Public team topology. Individual events keep their affected player."""
from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Any, Mapping


@dataclass(frozen=True, slots=True)
class GiantLimits:
    """CR 810.11 preflight arithmetic, independent of profile admission."""
    starting_life: int
    poison_to_lose: int

    @classmethod
    def for_sides(cls, sides) -> GiantLimits:
        if (type(sides) is not tuple or len(sides) != 2
                or any(type(side) is not tuple for side in sides)
                or len(sides[0]) != len(sides[1]) or len(sides[0]) < 2):
            raise ValueError("Expected two equal Giant teams")
        seats = sides[0] + sides[1]
        if (any(type(s) is not str or not s.strip() for s in seats)
                or len(set(seats)) != len(seats)):
            raise ValueError("Expected distinct Giant seats")
        extra = len(sides[0]) - 2
        return cls(30 + 15 * extra, 15 + 5 * extra)


@dataclass(frozen=True, slots=True)
class TeamLedger:
    pairs: tuple[tuple[str, str], ...] = ()
    archenemy: str | None = None
    coalition: tuple[str, ...] = ()

    departed_allies: frozenset[str] = frozenset()
    alliances: tuple[tuple[str, ...], ...] = ()

    @property
    def shared_life(self) -> bool:
        return bool(self.pairs or self.coalition)

    @classmethod
    def from_config(cls, config: Any, players: Mapping) -> TeamLedger:
        ledger = cls._profile_ledger(config, players)
        spec = getattr(config, "multiplayer", None)
        if spec is not None:
            from .rules.variant_spec import VariantSpec

            if (type(spec) is not VariantSpec or set(spec.seats) != set(players)
                    or ledger.pairs or ledger.archenemy is not None):
                raise ValueError("Conflicting multiplayer seating or variant")
            ledger = replace(ledger, alliances=spec.groups)
        return ledger

    @classmethod
    def _profile_ledger(cls, config: Any, players: Mapping) -> TeamLedger:
        teams = getattr(config, "giant_teams", None)
        profile = str(getattr(config, "format_name", "")).strip().casefold()
        order = getattr(config, "giant_order", None)
        if order is not None and profile != "two_headed_giant":
            raise ValueError("Only Two-Headed Giant uses paired seating")
        role = getattr(config, "archenemy_seat", None)
        if profile in {"two_headed_giant", "archenemy", "archenemy_commander"}:
            if getattr(config, "vanguard_modifiers", None) is not None:
                raise ValueError("Unexpected Vanguard modifiers in a team game")
            if any(type(s) is not str or not s.strip() for s in players):
                raise ValueError("Expected named team seats")
        if profile in {"archenemy", "archenemy_commander"}:
            if (teams is not None or type(role) is not str or role not in players
                    or len(players) < 2):
                raise ValueError("Expected one archenemy opposing a seated coalition")
            if profile == "archenemy":
                return cls(archenemy=role)
            return cls(archenemy=role, coalition=tuple(sorted(s for s in players if s != role)))
        if profile != "two_headed_giant":
            if teams is not None:
                raise ValueError("Only Two-Headed Giant uses shared pairs")
            if role is not None:
                raise ValueError("Unexpected archenemy designation")
            return cls()
        if (role is not None or not isinstance(teams, dict) or len(players) != 4
                or set(teams) != set(players)
                or any(type(x) is not str or not x.strip() for x in (*teams, *teams.values()))):
            raise ValueError("Expected four seats with explicit team identities")
        pairs = tuple(sorted(tuple(sorted(s for s in teams if teams[s] == group))
                             for group in set(teams.values())))
        GiantLimits.for_sides(pairs)
        if order is not None:
            if (type(order) is not tuple
                    or any(type(pair) is not tuple or len(pair) != 2
                           or any(type(seat) is not str for seat in pair) for pair in order)
                    or tuple(sorted(tuple(sorted(pair)) for pair in order)) != pairs):
                raise ValueError("Giant seating must order each complete team once")
            pairs = tuple(sorted(order, key=sorted))
        return cls(pairs)

    @classmethod
    def read(cls, state: Any) -> TeamLedger:
        config = getattr(state, "config", None)
        players = getattr(state, "players", {})
        ledger = cls.from_config(config, players)
        # Preserve coalition identity for historical queries, but prevent
        # later pool writes from rewriting a departed ally's retained life.
        if ledger.coalition:
            gone = frozenset(s for s in ledger.coalition if getattr(players[s], "in_game", True) is False)
            if gone:
                ledger = replace(ledger, departed_allies=gone)
        return ledger

    def members(self, seat: str) -> tuple[str, ...]:
        """Life pool membership, independent of opponent and poison scopes."""
        if self.coalition:
            if seat == self.archenemy:
                return (seat,)
            if seat in self.coalition:
                if seat in self.departed_allies:
                    return (seat,)
                return tuple(s for s in self.coalition if s not in self.departed_allies)
            raise ValueError("Seat outside shared ledger")
        if not self.pairs:
            return (seat,)
        for pair in self.pairs:
            if seat in pair:
                return pair
        raise ValueError("Seat outside shared ledger")

    def owner(self, seat: str) -> str:
        return self.members(seat)[0]

    def are_opponents(self, first: str, second: str) -> bool:
        # Ordinary Archenemy allies have individual life and poison.
        if self.archenemy is not None:
            return (first == self.archenemy) != (second == self.archenemy)
        if self.alliances:
            return not any(first in group and second in group for group in self.alliances)
        return self.owner(first) != self.owner(second)

    def your_team(self, actor: str, seats: tuple[str, ...]) -> tuple[str, ...]:
        """CR 102.4. Preserve supplied seat order, independently of shared resources."""
        return tuple(other for other in seats if not self.are_opponents(actor, other))

    def opposition_groups(self, seats: tuple[str, ...]) -> tuple[tuple[str, ...], ...]:
        """Preserve original seating within alliances even after a departure."""
        if self.archenemy is None and not self.pairs and not self.alliances:
            return ()
        return tuple(
            self.your_team(first, seats)
            for index, first in enumerate(seats)
            if all(self.are_opponents(first, earlier) for earlier in seats[:index])
        )

    def may_review_hand(self, state, viewer: str | None, owner: str) -> bool:
        if (not (self.pairs or self.alliances) or viewer not in state.players or owner not in state.players
                or viewer == owner or state.players[viewer].in_game is not True
                or state.players[owner].in_game is not True):
            return False
        if self.pairs:
            return owner in self.members(viewer)
        spec = state.config.multiplayer
        roster = spec.turn_start(tuple(s for s in spec.seats if state.players[s].in_game is True))
        return owner in roster.team_access(viewer)["inspect_hands"]

    def poison_members(self, seat: str) -> tuple[str, ...]:
        # CR 904.13c explicitly overrides the shared-life topology.
        return self.members(seat) if self.pairs else (seat,)

    def poison_threshold(self, config) -> int:
        if self.pairs:
            return GiantLimits.for_sides(self.pairs).poison_to_lose
        return 10 if self.coalition else config.poison_to_lose

    def value(self, state, seat: str, field: str) -> int:
        # Existing views and checkpoints expose a copy at each seat. Reject
        # divergence rather than arbitrarily accepting one copy on replay.
        members = self.poison_members(seat) if field == "poison" else self.members(seat)
        values = [getattr(state.players[s], field) for s in members]
        if any(type(v) is not int or v != values[0] for v in values):
            raise ValueError("Inconsistent team " + field)
        if field == "poison" and values[0] < 0:
            raise ValueError("Negative poison count")
        return values[0]

    def poison_total(self, state, seats) -> int:
        return sum(self.value(state, owner, "poison") for owner in
                   sorted({self.poison_members(s)[0] for s in seats}))

    def life_permissions(self, permissions):
        if not self.shared_life:
            return permissions

        def expand(denied):
            return tuple(sorted({member for seat in denied for member in self.members(seat)}))

        return replace(permissions, denied_players=expand(permissions.denied_players),
                       denied_loss_players=expand(permissions.denied_loss_players))

    def poison_permissions(self, event, permissions):
        # Resolve opponent scopes before applying poison immunity. Other
        # counter kinds and coalition immunity remain seat-local.
        if ((not self.pairs and self.archenemy is None and not self.alliances) or event.affected_player is None
                or event.kind != "counter.place" or event.payload.get("target_kind") != "player"):
            return permissions
        rules = []
        for rule in permissions.rules:
            spec = rule.spec
            if spec.target_kind == "player":
                same = not self.are_opponents(rule.source_controller, event.affected_player)
                if spec.relation == "opponent" and same:
                    continue
                if (self.pairs and event.payload.get("counter_name") == "poison"
                        and spec.counter_name in (None, "poison") and spec.relation == "you"):
                    if not same:
                        continue
                    rule = replace(rule, spec=replace(spec, relation="any", counter_name="poison"))
            rules.append(rule)
        return replace(permissions, rules=tuple(rules))
