"""Private variant setup plans. Inputs are trusted, catalog-resolved physical cards.

This stage runs before ordinary library shuffles. It neither admits a game
nor changes ordinary deck, opening hand, priority or commander rules.
"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field, replace
from enum import Enum
from random import Random
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .command_sources import CommandSource
    from .rules.attractions import AttractionDeckSpec, AttractionPrinting, CommandPile
    from .rules.variant_spec import TurnRoster, VariantSpec


class Profile(Enum):
    ARCHENEMY = "archenemy"
    RUMBLE = "supervillain_rumble"
    ARCHENEMY_COMMANDER = "archenemy_commander"
    PLANECHASE = "planechase"
    VANGUARD = "vanguard"
    LIMITED = "limited"
    CONSPIRACY_DRAFT = "conspiracy_draft"
    CONSTRUCTED = "constructed"
    COMMANDER = "commander"


class Kind(Enum):
    SCHEME = "scheme"
    PLANE = "plane"
    PHENOMENON = "phenomenon"
    VANGUARD = "vanguard"
    CONSPIRACY = "conspiracy"
    ORDINARY = "ordinary"


def _identifier(value: str) -> bool:
    return type(value) is str and bool(value) and value.strip() == value


@dataclass(frozen=True, slots=True, repr=False)
class Card:
    uid: str
    english_name: str
    kind: Kind
    nontraditional: bool = False
    hidden_agenda: bool = False
    life_modifier: int = 0
    hand_modifier: int = 0

    def __post_init__(self) -> None:
        if not _identifier(self.uid) or not _identifier(self.english_name):
            raise ValueError("Missing physical identity or English name")
        if not isinstance(self.kind, Kind):
            raise ValueError("Unknown card type")
        special = self.kind not in (Kind.ORDINARY, Kind.CONSPIRACY)
        if self.nontraditional is not special:
            raise ValueError("Incompatible card format")
        if type(self.hidden_agenda) is not bool or (
            self.hidden_agenda and self.kind is not Kind.CONSPIRACY
        ):
            raise ValueError("Invalid hidden agenda")
        if type(self.life_modifier) is not int or type(self.hand_modifier) is not int:
            raise ValueError("Invalid modifier")
        if self.kind is not Kind.VANGUARD and (self.life_modifier or self.hand_modifier):
            raise ValueError("Only vanguard cards may modify starting totals")

    @property
    def name_key(self) -> str:
        return self.english_name.casefold()


@dataclass(frozen=True, slots=True)
class Seat:
    name: str
    supplement: tuple[Card, ...] = field(default=(), repr=False)
    sideboard: tuple[Card, ...] = field(default=(), repr=False)
    selected: tuple[str, ...] = field(default=(), repr=False)
    attractions: AttractionDeckSpec | None = field(default=None, repr=False, kw_only=True)
    attraction_pool: tuple[AttractionPrinting, ...] | None = field(default=None, repr=False, kw_only=True)

    def partition(self, mode, copies, *, pool=None):
        """Return only ordinary copies for main-list validation and a staged seat."""
        from .rules.attractions import partition_attractions

        if self.attractions is not None or self.attraction_pool is not None:
            raise ValueError("Seat already has Attraction inputs")
        main, spec = partition_attractions(self.name, mode, copies)
        return main, replace(self, attractions=spec, attraction_pool=pool)


@dataclass(frozen=True, slots=True)
class CommandZone:
    owner: str
    deck: tuple[Card, ...] = field(repr=False)
    placed: tuple[Card, ...] = field(repr=False)
    remaining_sideboard: tuple[Card, ...] = field(repr=False)

    def source(self, uid: str) -> CommandSource | None:
        """Private setup identity. Runtime exposures retain their own generations."""
        from .command_sources import CommandSource

        if not _identifier(uid):
            return None
        found = None
        for cards, hidden in ((self.placed, False), (self.deck, True)):
            for card in cards:
                if card.uid != uid:
                    continue
                if (found is not None or card.kind is Kind.ORDINARY
                        or (hidden and card.kind in (Kind.VANGUARD, Kind.CONSPIRACY))
                        or any(side.uid == uid for side in self.remaining_sideboard)):
                    raise ValueError("Invalid command membership")
                found = CommandSource(card.kind, uid, "command", hidden or card.hidden_agenda)
        return found

    def controller(self, uid: str) -> str | None:
        """Only fixed controllers. Planar control follows PlanarState."""
        source = self.source(uid)
        if source is None:
            return None
        if source.role is Kind.CONSPIRACY or (
            source.role in (Kind.VANGUARD, Kind.SCHEME) and not source.face_down
        ):
            return self.owner
        return None

    def reveal_after(self, skipped: int) -> CommandZone:
        """Reveal one top card after bottoming any skipped cards in order."""
        if type(skipped) is not int or not 0 <= skipped < len(self.deck):
            raise ValueError("No such supplementary card")
        card = self.deck[skipped]
        source = self.source(card.uid)
        if source is None or not source.face_down:
            raise ValueError("Expected a concealed supplement")
        return replace(
            self, deck=self.deck[skipped + 1:] + self.deck[:skipped],
            placed=self.placed + (self.deck[skipped],),
        )

    def view(self, viewer: str | None = None) -> dict:
        if viewer is not None and not _identifier(viewer):
            raise ValueError("Invalid viewer")
        # The deck order is concealed even from its owner. Only cards already
        # placed individually have a controller at this stage.
        return {
            "owner": self.owner,
            "deck_size": len(self.deck),
            "placed": tuple(
                card.english_name if not card.hidden_agenda or (viewer is not None and viewer == self.controller(card.uid)) else None
                for card in self.placed
            ),
            "sideboard": tuple(
                card.english_name for card in self.remaining_sideboard
            ) if viewer == self.owner else None,
        }


def _placements(seat: Seat, limited: bool) -> tuple[tuple[Card, ...], tuple[Card, ...]]:
    if any(
        card.kind is not Kind.ORDINARY and not (limited and card.kind is Kind.CONSPIRACY)
        for card in seat.sideboard
    ):
        raise ValueError("Invalid sideboard type for profile")
    if any(not _identifier(uid) for uid in seat.selected):
        raise ValueError("Invalid selection")
    chosen = set(seat.selected)
    eligible = {c.uid: c for c in seat.sideboard if c.kind is Kind.CONSPIRACY}
    if len(chosen) != len(seat.selected) or not chosen <= eligible.keys():
        raise ValueError("Select distinct conspiracies from own sideboard")
    return (
        tuple(eligible[uid] for uid in seat.selected),
        tuple(c for c in seat.sideboard if c.uid not in chosen),
    )


def _schemes(deck: tuple[Card, ...], commander: bool) -> None:
    minimum, copies = (10, 1) if commander else (20, 2)
    if len(deck) < minimum or any(card.kind is not Kind.SCHEME for card in deck):
        raise ValueError("Missing or invalid scheme deck")
    if max(Counter(card.name_key for card in deck).values()) > copies:
        raise ValueError("Too many schemes with same English name")


def _validate_seats(profile: Profile, seats: tuple[Seat, ...]) -> tuple[str, ...]:
    if type(seats) is not tuple or len(seats) < 2 or any(
        not isinstance(s, Seat) or not _identifier(s.name) for s in seats
    ):
        raise ValueError("At least two named seats required")
    names = tuple(s.name for s in seats)
    if profile is Profile.CONSPIRACY_DRAFT and len(names) < 3:
        raise ValueError("Conspiracy Draft requires multiplayer")
    if len(set(names)) != len(names):
        raise ValueError("Duplicate seat")
    seen = set()
    for seat in seats:
        if any(type(items) is not tuple for items in (
            seat.supplement, seat.sideboard, seat.selected
        )):
            raise ValueError("Expected immutable card inputs")
        for card in seat.supplement + seat.sideboard:
            if not isinstance(card, Card) or card.uid in seen:
                raise ValueError("Invalid or reused physical card")
            seen.add(card.uid)
    return names


@dataclass(frozen=True, slots=True)
class FirstChoice:
    """Trusted match decision, before starting-player overrides."""

    chooser: str
    selected: str
    previous_chooser: str | None = None
    previous_loser: str | None = None

    def validate(self, names: tuple[str, ...]) -> None:
        for seat in (self.chooser, self.selected):
            if not _identifier(seat) or seat not in names:
                raise ValueError("Expected seated chooser and starter")
        for seat in (self.previous_chooser, self.previous_loser):
            if seat is not None and (not _identifier(seat) or seat not in names):
                raise ValueError("Unknown previous game participant")
        if self.previous_chooser is None:
            if self.previous_loser is not None:
                raise ValueError("Missing previous decision")
        elif self.chooser != (self.previous_loser or self.previous_chooser):
            raise ValueError("Unauthorized next game chooser")


def power_play_controller(staged) -> str | None:
    from .command_sources import Ability

    controllers = {
        zone.owner for zone in staged for card in zone.placed
        if card.kind is Kind.CONSPIRACY and card.name_key == "power play"
        and zone.source(card.uid).permits(Ability.STATIC)
    }
    if len(controllers) > 1:
        raise ValueError("Competing Power Play controllers require a separate ruling")
    return next(iter(controllers), None)


@dataclass(frozen=True, slots=True)
class VariantSetup:
    profile: Profile
    first: str
    villains: tuple[str, ...]
    teams: tuple[tuple[str, ...], ...]
    life_pools: tuple[tuple[tuple[str, ...], int], ...]
    hand_sizes: tuple[tuple[str, int], ...]
    command: tuple[CommandZone, ...]
    die: tuple[str, ...]
    decision: FirstChoice | None = field(default=None, kw_only=True, repr=False)

    attraction_piles: tuple[CommandPile, ...] = field(default=(), repr=False, kw_only=True)

    def bind_main_actions(self, host, ordered_ids=None):
        """Install private turn inputs only after validating every physical copy."""
        from .semantic_choices.attraction import AttractionTable
        from .turn_counter_coordination import MainActionSetup

        if (host.state.started or tuple(zone.owner for zone in self.command) != tuple(host.state.players)
                or getattr(host, "main_action_setup", None) is not None):
            raise ValueError("Expected an unbound game with matching seats")
        table = AttractionTable.bind(host, self.attraction_piles, ordered_ids)
        setup = MainActionSetup(host.state.game_id, self, table)
        host.main_action_setup = setup
        return setup

    def next_choice(self, chooser: str, selected: str, *, loser: str | None) -> FirstChoice:
        """A draw is recorded explicitly by passing loser=None."""
        if self.decision is None:
            raise ValueError("No ordinary previous decision")
        choice = FirstChoice(chooser, selected, self.decision.chooser, loser)
        choice.validate(self.turn_order)
        return choice

    def choice_groups(self, orders: tuple[tuple[str, ...], ...] = ()) -> tuple[tuple[str, ...], ...]:
        """Validate complete team-local permutations before exposing ordered choices."""
        groups = self.turn_groups
        if type(orders) is not tuple:
            raise ValueError("Expected immutable side orders")
        if not orders:
            return groups
        if len(orders) != len(groups) or any(
            type(order) is not tuple or len(order) != len(group)
            or any(type(s) is not str for s in order) or set(order) != set(group)
            for group, order in zip(groups, orders)
        ):
            raise ValueError("Choices must preserve team turns and membership")
        return orders

    @property
    def turn_groups(self) -> tuple[tuple[str, ...], ...]:
        """Rotate clockwise before grouping so a team spanning seat zero stays together."""
        order = self.turn_order
        if not self.shared_turns:
            return tuple((seat,) for seat in order)
        from .team import TeamLedger

        # Use the engine's opposition grouping. Physical rotation, not the
        # order in which players were registered, determines each primary.
        return TeamLedger(archenemy=self.first).opposition_groups(order)

    @property
    def turn_order(self) -> tuple[str, ...]:
        from .model import SeatingPlan

        names = tuple(zone.owner for zone in self.command)
        order = SeatingPlan.rotate(names, self.first)
        if self.profile in (Profile.ARCHENEMY, Profile.ARCHENEMY_COMMANDER):
            if (self.villains != (self.first,) or self.decision is not None
                    or self.teams != (self.villains, tuple(s for s in names if s != self.first))):
                raise ValueError("Shared opening must start with the designated archenemy")
        elif self.shared_turns:
            raise ValueError("Unexpected shared opening")
        return order

    def view(self, viewer: str | None = None) -> dict:
        """Public setup projection, including private details only for a seated viewer."""
        if viewer is not None and (not _identifier(viewer) or viewer not in self.turn_order):
            raise ValueError("Unknown viewer")
        projection = {
            "profile": self.profile.value,
            "turn_order": self.turn_order,
            "villains": self.villains,
            "teams": self.teams,
            "life_pools": self.life_pools,
            "hand_sizes": self.hand_sizes,
            "shared_turns": self.shared_turns,
            "die": self.die,
            "command": tuple(zone.view(viewer) for zone in self.command),
        }

        if self.attraction_piles:
            projection["attractions"] = tuple(p.public_view() for p in self.attraction_piles)
        if self.shared_turns:
            groups = self.choice_groups()
            projection["starting_team"] = groups[0]
            projection["primary_players"] = tuple(group[0] for group in groups)
        roster = self._opening_roster()
        if roster is None:
            projection.update(attack_multiple=self.attack_multiple, range_of_influence=self.range_of_influence)
            return projection
        from .rules.variant_spec import Attack

        projection["attack_multiple"] = roster.spec.attack is Attack.MULTIPLE
        projection.update(roster.spec.public_options())
        # A seat preview, never an authorization to declare attackers. Use
        # physical seating even when the first seat is chosen at random.
        if viewer is not None:
            from .rules.variant_spec import Variant

            if roster.spec.variant in (Variant.TEAM_VS_TEAM, Variant.ALTERNATING_TEAMS, Variant.EMPEROR):
                projection["team_access"] = roster.team_access(viewer)
            projection["opening_seating"] = {
                "opponents": roster.opponents(viewer),
                "attack_seats": roster.attack_seats(viewer),
                "in_range": (
                    roster.seats if roster.influence is None else roster.influence.scope(viewer)
                ),
            }
        return projection

    def _opening_roster(self) -> TurnRoster | None:
        # Keep the exact setup type required by ConspiracyPlacement. Physical
        # seating is independent of the seeded first player and secret choices.
        if len(self.command) < 3 or self.profile not in (
            Profile.COMMANDER, Profile.CONSPIRACY_DRAFT, Profile.PLANECHASE, Profile.RUMBLE,
        ):
            return None
        from .rules.variant_spec import TurnRoster, Variant, VariantSpec

        names = tuple(zone.owner for zone in self.command)
        spec = VariantSpec.resolve(Variant.FREE_FOR_ALL, names)
        return TurnRoster(spec, names, planechase=self.profile is Profile.PLANECHASE)

    def with_zone(self, zone: CommandZone) -> VariantSetup:
        if any(type(group) is not tuple for group in (zone.deck, zone.placed, zone.remaining_sideboard)):
            raise ValueError("Expected immutable command zone inputs")
        if self.profile is Profile.VANGUARD:
            current = next((z for z in self.command if z.owner == zone.owner), None)
            if current is None or zone.placed != current.placed or zone.deck:
                raise ValueError("Vanguard must remain in its original command zone")
        elif any(c.kind is Kind.VANGUARD for c in zone.placed + zone.deck):
            raise ValueError("Unexpected Vanguard supplement")
        if any(c.kind is Kind.VANGUARD for c in zone.remaining_sideboard):
            raise ValueError("Unexpected Vanguard sideboard card")
        if zone.owner not in self.turn_order:
            raise ValueError("Unknown command zone owner")
        updated = tuple(zone if old.owner == zone.owner else old for old in self.command)
        # Reuse setup's physical uniqueness check. An avatar cannot also
        # appear under an ordinary sideboard identity on another seat.
        _validate_seats(self.profile, tuple(
            Seat(z.owner, z.deck + z.placed, z.remaining_sideboard) for z in updated
        ))
        return replace(self, command=updated)

    def set_top_scheme_in_motion(self, actor: str) -> tuple[VariantSetup, Card]:
        """Move one scheme, returning the source for the caller's trigger processing.

        The turn or effect owner decides when to perform this action.
        """
        if not _identifier(actor) or actor not in self.villains:
            raise ValueError("Only an archenemy can set schemes in motion")
        zone = next(item for item in self.command if item.owner == actor)
        if not zone.deck or zone.deck[0].kind is not Kind.SCHEME:
            raise ValueError("No top scheme")
        revealed = zone.reveal_after(0)
        card = zone.deck[0]
        if revealed.controller(card.uid) != actor:
            raise ValueError("Missing scheme controller")
        return self.with_zone(revealed), card

    @property
    def shared_turns(self) -> bool:
        return bool(self.teams)

    @property
    def attack_multiple(self) -> bool:
        return bool(self.villains) or len(self.command) > 2

    @property
    def range_of_influence(self) -> int | None:
        return None

    @property
    def uses_commander_rules(self) -> bool:
        return self.profile in (Profile.COMMANDER, Profile.ARCHENEMY_COMMANDER)

    @classmethod
    def resolve(
        cls, profile: Profile, seats: tuple[Seat, ...], seed: int, *,
        archenemy: str | None = None, die: tuple[str, ...] = (),
        decision: FirstChoice | None = None, operations=(), communal_deck=(),
        _multiplayer: VariantSpec | None = None,
    ) -> VariantSetup:
        if not isinstance(profile, Profile) or type(seed) is not int:
            raise ValueError("Expected a known variant and integer replay seed")
        names = _validate_seats(profile, seats)
        if type(communal_deck) is not tuple:
            raise ValueError("Expected immutable communal deck")
        if communal_deck:
            if (profile is not Profile.PLANECHASE or _multiplayer is not None
                    or type(operations) is not tuple or operations):
                raise ValueError("Expected individual turns and no opposing communal deck")
            from .planar import PlanarSetup

            return PlanarSetup.communal_plan(seats, communal_deck, die, seed, decision=decision)
        overlay = profile is Profile.ARCHENEMY_COMMANDER
        teams = ()
        villains = ()
        if profile is Profile.ARCHENEMY or overlay:
            if archenemy is None or not _identifier(archenemy) or archenemy not in names:
                raise ValueError("Designate exactly one seated archenemy")
            villains = (archenemy,)
            teams = (villains, tuple(n for n in names if n != archenemy))
        elif archenemy is not None:
            raise ValueError("Unexpected archenemy designation")
        elif profile is Profile.RUMBLE:
            villains = names

        if profile is Profile.PLANECHASE:
            from .planar import PlanarSetup

            PlanarSetup.validate(seats, die)
        elif type(die) is not tuple or die:
            raise ValueError("Unexpected planar die")

        limited = profile in (Profile.LIMITED, Profile.CONSPIRACY_DRAFT)
        from .rules.attractions import AttractionDeckSpec, prepare_attractions

        mode = "limited" if limited else "constructed"
        decks = []
        attraction_pools = {}
        for seat in seats:
            spec = seat.attractions
            if spec is not None:
                if type(spec) is not AttractionDeckSpec or spec.owner != seat.name or spec.mode != mode:
                    raise ValueError("Attraction deck must match seat and profile")
                decks.append(spec)
            if seat.attraction_pool is not None:
                if not limited:
                    raise ValueError("Unexpected Limited pool")
                attraction_pools[seat.name] = seat.attraction_pool
        staged = []
        from .commander import StartingLife
        from .model import GameConfig

        modifiers = {}
        hands = []
        for seat in seats:
            placed, remaining = _placements(seat, limited)
            deck = seat.supplement
            hand = 7
            if seat.name in villains:
                _schemes(deck, overlay)
            elif profile is Profile.VANGUARD:
                if len(deck) != 1 or deck[0].kind is not Kind.VANGUARD:
                    raise ValueError("Expected one vanguard per seat")
                modifiers[seat.name] = deck[0].life_modifier
                hand += deck[0].hand_modifier
                placed, deck = deck, ()
            elif profile is not Profile.PLANECHASE and deck:
                raise ValueError("Supplement unavailable to seat")
            staged.append(CommandZone(seat.name, deck, placed, remaining))
            hands.append((seat.name, hand))

        # Preserve seat and team order for deterministic variant projections.
        ordinary = {Profile.CONSTRUCTED, Profile.LIMITED, Profile.CONSPIRACY_DRAFT, Profile.PLANECHASE}
        config = GameConfig(
            format_name="ordinary" if profile in ordinary else profile.value,
            archenemy_seat=archenemy,
            vanguard_modifiers=modifiers if profile is Profile.VANGUARD else None,
        )
        life = StartingLife.resolve(config, names)
        groups = teams if overlay else tuple((name,) for name in names)
        pools = tuple((group, life.for_player(group[0])) for group in groups)

        groups_for_shuffle = teams
        if _multiplayer is not None:
            from .rules.variant_spec import VariantSpec

            if (profile is not Profile.PLANECHASE or type(_multiplayer) is not VariantSpec
                    or _multiplayer.seats != names):
                raise ValueError("Invalid planar shuffle seating")
            groups_for_shuffle = _multiplayer.groups
        if decision is not None and _multiplayer is not None and _multiplayer.starting_candidates:
            raise ValueError("Starting side must be drawn by lot")
        # No draws or random choices precede complete validation. Independent
        # streams keep ordinary library permutations and pending actions intact.
        if decision is not None:
            if type(decision) is not FirstChoice:
                raise ValueError("Expected a first turn decision")
            decision.validate(names)
        if teams:
            # Archenemy bypasses ordinary determination, even across games.
            first, decision = villains[0], None
        else:
            first = None if _multiplayer is None else _multiplayer.first_by_lot(seed)
            if first is None and decision is None:
                # Legacy seeded agreement chooses the drawn seat to start itself.
                drawn = Random(f"{seed}|variant|first").choice(names)
                decision = FirstChoice(drawn, drawn)
            if decision is not None:
                first = decision.selected
        first = power_play_controller(staged) or first
        from .commander import shuffle_opening

        # A separate private stream keeps schemes, planes and ordinary draws stable.
        attraction_piles = prepare_attractions(
            players=names, decks=tuple(decks), pools=attraction_pools, main_ids=frozenset(),
            opponents={}, actions=(), rng=Random(f"{seed}|variant|attractions"),
        )
        piles = {zone.owner: list(zone.deck) for zone in staged if zone.deck}
        shuffle_opening(piles, names, seed, "supplement", operations, groups_for_shuffle)
        zones = [replace(zone, deck=tuple(piles.get(zone.owner, ()))) for zone in staged]
        return cls(profile, first, villains, teams, pools, tuple(hands), tuple(zones), die,
                   decision=decision, attraction_piles=attraction_piles)
