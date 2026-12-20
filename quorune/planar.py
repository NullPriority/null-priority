"""Private per-seat and communal Planechase supplements."""
from collections import Counter
from copy import deepcopy
from dataclasses import dataclass, field, replace

from .model import GameState, MarkerPlan, StackItem
from .rules.die_roll_occurrence import PlanarRoll, numeric_results
from .rules.main_phase_combat_model import MAIN_PHASES
from .rules.planes import (
    Ability, Chaos, PlanarAbility, PlanarAbilitySource, PlanarGrant, PlanarRef, PlanarState, Position,
)
from .rules.random_selection import RandomMethodAgreement
from .team import TeamLedger
from .util import pay_mana_from_pool
from .variant_setup import Card, CommandZone, Kind, Profile, Seat, VariantSetup


def _stage_host(host):
    """Copy the game and its bound owners together, retaining the catalog service."""
    # CardDatabase owns thread-local connections and locks. Memoize only that
    # read dependency so permissions, priority and mutable caches stay detached.
    catalog = getattr(host, "card_db", None)
    memo = {} if catalog is None else {id(catalog): catalog}
    return deepcopy(host, memo)


class PlanarSetup:
    @staticmethod
    def validate_die(die: tuple[str, ...]) -> None:
        if (
            type(die) is not tuple
            or len(die) != 6
            or any(type(face) is not str for face in die)
            or Counter(die) != {"planeswalker": 1, "chaos": 1, "blank": 4}
        ):
            raise ValueError("Expected one six-sided planar die")

    @staticmethod
    def validate(seats: tuple[Seat, ...], die: tuple[str, ...]) -> None:
        PlanarSetup.validate_die(die)
        for seat in seats:
            PlanarSetup._validate_deck(seat.supplement, 1)

    @staticmethod
    def _validate_deck(deck, players):
        if (type(deck) is not tuple or len(deck) < min(40, 10 * players)
                or any(type(c) is not Card or c.kind not in (Kind.PLANE, Kind.PHENOMENON)
                       for c in deck)):
            raise ValueError("Insufficient or invalid planar cards")
        if sum(c.kind is Kind.PHENOMENON for c in deck) > 2 * players:
            raise ValueError("Too many phenomena")
        if len({c.name_key for c in deck}) != len(deck):
            raise ValueError("Duplicate English name in planar deck")
        if len({c.uid for c in deck}) != len(deck):
            raise ValueError("Duplicate planar object")

    @staticmethod
    def communal_plan(seats, deck, die, seed, *, decision=None):
        """Resolve ordinary seating once, then shuffle a single independent queue."""
        from random import Random

        PlanarSetup.validate_die(die)
        PlanarSetup._validate_deck(deck, len(seats))
        plan = VariantSetup.resolve(Profile.CONSTRUCTED, seats, seed, decision=decision)
        ids = {c.uid for c in deck}
        if any(
            card.uid in ids for zone in plan.command for card in zone.remaining_sideboard
        ):
            raise ValueError("Reused communal object")
        cards = list(deck)
        Random(f"{seed}|communal|supplement").shuffle(cards)
        first = next(z for z in plan.command if z.owner == plan.first)
        plan = replace(plan.with_zone(replace(first, deck=tuple(cards))),
                       profile=Profile.PLANECHASE, die=die)
        return plan

    @staticmethod
    def open_communal(seats, deck, die, state, *, decision=None, printed=None):
        plan = VariantSetup.resolve(Profile.PLANECHASE, seats, state.config.seed,
                                    die=die, decision=decision, communal_deck=deck)
        return PlanarSetup.open_table(plan, state, printed=printed, communal=True)

    @staticmethod
    def finish_opening(plan: VariantSetup, state: GameState) -> VariantSetup:
        """At start_first_turn, after the opening actions owner is finished.

        This is a silent setup transition, not a planeswalk. The state is
        borrowed read-only. The caller owns committing the returned plan.
        """
        PlanarSetup._check_opening(plan, state)
        return plan.with_zone(PlanarSetup._start(next(
            zone for zone in plan.command if zone.owner == plan.first
        )))

    @staticmethod
    def require_start(state):
        """Both opening-hand continuations must have committed a silent reveal."""
        from .errors import GameRuleError

        table = state.planar_table
        if (type(table) is not PlanarTable or table.game_id != state.game_id
                or table.seed != state.config.seed or table.events or table.walks
                or table.plan.turn_order != tuple(state.turn_order)
                or table.plan.first != state.turn_order[0]
                or state.current_turn is not None or state.pending_decision is not None
                or any(player.mulligan_status != "kept" for player in state.players.values())):
            raise GameRuleError("Incomplete Planechase opening")
        try:
            PlanarSetup._validate_layout(table.plan, table.ledger, table.communal)
            table._check_queues(state)
            if table.opening is not None and table.opening != (table.plan, table.planes):
                raise ValueError("Changed planar opening")
            # Reconcile the hidden queue with the typed command objects at
            # the actual first-turn boundary, including ownership and generation.
            initial = PlanarState.from_opening(table.plan).begin_turn(table.ledger.owner(table.plan.first))
            if (state.config.format_name != "planechase" or initial.control != table.planes.control
                    or initial.cards != tuple(replace(c, printed=None, timestamp=None) for c in table.planes.cards)):
                raise ValueError("Inconsistent planar objects")
        except ValueError as exc:
            raise GameRuleError("Invalid starting plane") from exc
        zone = table.deck_for(table.plan.first)
        visible = tuple(c for c in table.planes.cards if c.position is Position.FACE_UP)
        if (len(zone.placed) != 1 or len(visible) != 1 or visible[0].phenomenon
                or visible[0].ref.uid != zone.placed[0].uid
                or type(visible[0].timestamp) is not int or visible[0].timestamp < 1
                or visible[0].timestamp > state.timestamp_sequence
                or table.planes.control.seat != table.ledger.owner(table.plan.first)):
            raise GameRuleError("Invalid starting plane")

    @staticmethod
    def _check_opening(plan, state):
        if plan.profile is not Profile.PLANECHASE:
            raise ValueError("Expected Planechase")
        if state.started or state.current_turn is not None or state.pending_decision is not None:
            raise ValueError("Cannot set the starting plane now")
        owners = tuple(zone.owner for zone in plan.command)
        if (len(owners) != len(plan.turn_order) or len(set(owners)) != len(owners)
                or set(owners) != set(plan.turn_order) or plan.first not in owners):
            raise ValueError("Expected one planar zone per player")
        if any(zone.placed for zone in plan.command):
            raise ValueError("Starting plane already set")
        if tuple(state.turn_order) != plan.turn_order or set(state.players) != set(plan.turn_order):
            raise ValueError("Unexpected opening seat order")
        if any(player.mulligan_status != "kept" for player in state.players.values()):
            raise ValueError("All players must keep first")

    @staticmethod
    def _check_objects(plan, cards):
        # Command supplements must never alias a castable / movable host object.
        ids = [card.uid for zone in plan.command for card in zone.deck + zone.placed]
        distinct = set(ids)
        if (len(ids) != len(distinct) or not distinct.isdisjoint(cards)
                or any(getattr(obj, key, None) in distinct
                       for obj in cards.values() for key in ("object_id", "ref"))
                or any(card.uid in distinct
                       for zone in plan.command for card in zone.remaining_sideboard)):
            raise ValueError("Reused planar object")

    @staticmethod
    def open_melee(plan, state):
        from .rules.variant_spec import MultiplayerSetup, Variant

        if not isinstance(plan, MultiplayerSetup) or plan.multiplayer.variant is not Variant.GRAND_MELEE:
            raise ValueError("Expected Grand Melee")
        PlanarSetup._check_opening(plan, state)
        PlanarSetup.validate_die(plan.die)
        for zone in plan.command:
            PlanarSetup._validate_deck(zone.deck, 1)
        PlanarSetup._check_objects(plan, getattr(state, "cards", {}))
        markers = plan.melee_turns()
        scheduler = markers.marker_plan()
        order = scheduler.live
        holders = scheduler.live_holders()
        if not holders:
            raise ValueError("Missing melee markers")
        zones = tuple(PlanarSetup._start(z) if z.owner in holders else z for z in plan.command)
        opening = MeleeOpening(order, holders, zones, scheduler)
        opening.sources()
        return opening

    @staticmethod
    def _start(first):
        # Deck tuples use top-first order. Each skipped phenomenon moves to
        # the bottom in encounter order without queuing any triggered ability.
        for index, card in enumerate(first.deck):
            if card.kind is Kind.PHENOMENON:
                continue
            if card.kind is not Kind.PLANE:
                raise ValueError("Invalid planar card")
            return first.reveal_after(index)
        raise ValueError("No starting plane available")

    @staticmethod
    def _validate_layout(plan, ledger, communal):
        if (type(ledger) is not TeamLedger or ledger.alliances or ledger.departed_allies
                or type(ledger.pairs) is not tuple
                or any(type(pair) is not tuple or any(type(s) is not str for s in pair)
                       for pair in ledger.pairs)):
            raise ValueError("Invalid planar ledger")
        if ledger.coalition or ledger.archenemy is not None or (ledger.pairs and (
            plan.teams or any(len(pair) != 2 for pair in ledger.pairs)
            or len(ledger.pairs) * 2 != len(plan.command)
            or {seat for pair in ledger.pairs for seat in pair} != set(plan.turn_order)
        )):
            raise ValueError("Invalid planar team seating")
        if type(communal) is not bool:
            raise ValueError("Invalid planar option")
        if communal:
            if ledger.pairs or any(z.deck or z.placed for z in plan.command if z.owner != plan.first):
                raise ValueError("Expected one communal queue and individual turns")
            deck = next(z.placed + z.deck for z in plan.command if z.owner == plan.first)
            PlanarSetup._validate_deck(deck, len(plan.command))
        else:
            for zone in plan.command:
                PlanarSetup._validate_deck(zone.placed + zone.deck, 1)

    @staticmethod
    def open_table(plan: VariantSetup, state: GameState, *, ledger: TeamLedger = TeamLedger(),
                   printed=None, communal=False, die_votes=None) -> "PlanarTable":
        """Private setup handoff after the host finishes all opening decisions."""
        if state.config.format_name != "planechase" or type(state.config.seed) is not int:
            raise ValueError("Expected a seeded Planechase game")
        PlanarSetup.validate_die(plan.die)
        PlanarSetup._validate_layout(plan, ledger, communal)
        PlanarSetup._check_objects(plan, state.cards)
        # The six possible outcomes are physical positions, including four
        # distinct blank positions. Never expose their indices as roll results.
        method = None if die_votes is None else RandomMethodAgreement.unanimous(
            plan.turn_order, die_votes, tuple(range(1, len(plan.die) + 1)))
        opened = PlanarSetup.finish_opening(plan, state)
        saved_clock = getattr(state, "timestamp_sequence", None)
        try:
            planes = PlanarState.from_opening(opened, printed=printed, state=state).begin_turn(ledger.owner(plan.first))
        except Exception:
            if saved_clock is not None:
                state.timestamp_sequence = saved_clock
            raise
        return PlanarTable(opened, planes, state.game_id, state.config.seed,
                           ledger=ledger, communal=communal, die_method=method,
                           opening=(opened, planes) if printed is not None else None)


@dataclass(frozen=True, slots=True)
class RollEvent:
    occurrence: PlanarRoll
    # None identifies effect rolls, including a free forced first roll.
    price: int | None
    chaos: tuple[PlanarAbilitySource, ...]
    trigger_id: str | None
    resolved: bool = False

    @property
    def results(self) -> tuple[int, ...]:
        return numeric_results(self.occurrence)


_ENCOUNTER_SLOT = PlanarAbility("encounter", Ability.TRIGGERED)
_AWAY_SLOT = PlanarAbility("planeswalk_away", Ability.TRIGGERED)


@dataclass(frozen=True, slots=True)
class PlanarTransition:
    """Private ordered event. Source generations refer to pre-concealment objects."""
    controller: str
    cause: str
    origins: tuple[PlanarRef, ...]
    destination: PlanarRef
    encounter: bool
    bottom: tuple[str, ...] = field(default=(), repr=False)
    encounter_grant: PlanarGrant | None = field(default=None, repr=False)
    away_grants: tuple[PlanarGrant, ...] = field(default=(), repr=False)

    @property
    def planeswalked_to(self) -> PlanarRef:
        """CR 701.31d: the plane or phenomenon card turned face up."""
        return self.destination

    @property
    def planeswalked_away_from(self) -> tuple[PlanarRef, ...]:
        """CR 701.31d: planes or phenomena turned face down or that left the game."""
        return self.origins

    @staticmethod
    def capture(card, controller, ref, *, away: bool = False):
        # Only explicitly bound encounter / planeswalk_away slots can identify
        # printed programs. Other triggered slots need their own event match.
        if card.printed is None:
            return None
        if away:
            if _AWAY_SLOT in card.printed:
                return PlanarGrant(PlanarAbilitySource(ref, controller), _AWAY_SLOT)
            return None
        if card.phenomenon and _ENCOUNTER_SLOT in card.printed:
            return PlanarGrant(PlanarAbilitySource(ref, controller), _ENCOUNTER_SLOT)
        return None

    @staticmethod
    def capture_away(cards_by_uid, controller, origins):
        # CR 603.10g / 701.31d: look back at pre-event planes and phenomena
        # turned face down or removed when their owner leaves the game.
        captured = []
        for ref in origins:
            grant = PlanarTransition.capture(cards_by_uid[ref.uid], controller, ref, away=True)
            if grant is not None:
                captured.append(grant)
        return tuple(captured)


@dataclass(frozen=True, slots=True)
class PlanarTable:
    """Private planar decks and roll ledger for a single turn marker.

    The caller supplies the current trusted priority host. Stage a roll on
    a detached host so a failed stabilization cannot consume mana, random
    samples or a special action. Commit both returned snapshots together.
    """

    plan: VariantSetup = field(repr=False)
    planes: PlanarState
    game_id: str
    seed: int = field(repr=False)
    turn: int = 0
    events: tuple[RollEvent, ...] = ()

    ledger: TeamLedger = TeamLedger()

    communal: bool = False
    walks: tuple[PlanarTransition, ...] = field(default=(), repr=False)

    # Catalog-backed sessions retain immutable setup references across rollback.
    opening: tuple[VariantSetup, PlanarState] | None = field(default=None, repr=False)

    die_method: RandomMethodAgreement | None = field(default=None, repr=False)

    def deck_for(self, seat):
        if seat not in self.planes.control.order:
            raise ValueError("Unknown planar player")
        owner = self.planes.control.seat if self.communal else seat
        return next(z for z in self.plan.command if z.owner == owner)

    def _designate(self, seat):
        if seat == self.planes.control.seat:
            return self
        planes = self.planes.begin_turn(seat)
        plan = self.plan
        if self.communal:
            previous = self.deck_for(seat)
            target = next(z for z in plan.command if z.owner == seat)
            if target.deck or target.placed:
                raise ValueError("Competing communal queues")
            plan = plan.with_zone(replace(previous, deck=(), placed=())).with_zone(
                replace(target, deck=previous.deck, placed=previous.placed))
            planes = replace(planes, cards=tuple(replace(c, owner=seat) for c in planes.cards))
        return replace(self, plan=plan, planes=planes)

    def begin_turn(self, state):
        self._check(state, self.planes.control.seat)
        if state.active_player not in self.planes.control.order:
            return self
        return self._designate(self.ledger.owner(state.active_player))

    def grants(self, state, path):
        current = self.begin_turn(state)
        grants = current.planes.grants(path)
        if path is not Ability.TRIGGERED:
            return grants
        # Control can rotate between the reveal and processing waiting triggers.
        # Preserve the original encounter controller across that boundary.
        captured = {event.destination: event.encounter_grant for event in current.walks
                    if event.encounter_grant is not None}
        return tuple(captured[g.source.ref] if g.source.ref in captured
                     and g.ability == captured[g.source.ref].ability else g for g in grants)

    def instruct_walk(self, host, seat, *, orders=None):
        current = self.begin_turn(host.state)
        if seat != current.planes.control.seat:
            raise ValueError("Only the planar controller can planeswalk")
        return self._bind_result(host.state, current._walk("instruction", orders, state=host.state))

    def recipients(self, grant):
        """Resolve a planar ‘you’ from the captured controller only."""
        if (type(grant) is not PlanarGrant or type(grant.source) is not PlanarAbilitySource
                or type(grant.source.ref) is not PlanarRef or type(grant.ability) is not PlanarAbility
                or grant.source.controller not in self.planes.control.order
                or self.ledger.owner(grant.source.controller) != grant.source.controller):
            raise ValueError("Invalid planar controller")
        ref = grant.source.ref
        source = next((c for c in self.planes.cards if c.ref.uid == ref.uid), None)
        departed_away = False
        if source is None and self.opening is not None and grant.ability == _AWAY_SLOT:
            if any(event.cause == "departure" and grant in event.away_grants for event in self.walks):
                source = next((c for c in self.opening[1].cards if c.ref.uid == ref.uid), None)
                departed_away = source is not None
        if source is None or (not departed_away and not self._was_visible(source, ref)):
            raise ValueError("Invalid pending planar source")
        if (source.printed is not None and grant.ability not in source.printed
                and not source.has_chaos_trigger(grant.ability)):
            raise ValueError("Unknown planar trigger")
        if (source.phenomenon and source.printed is not None
                and grant.ability == _ENCOUNTER_SLOT
                and not any(event.encounter_grant == grant for event in self.walks)):
            raise ValueError("Missing encounter or incorrect trigger controller")
        if (source.printed is not None
                and grant.ability == _AWAY_SLOT
                and not any(grant in event.away_grants for event in self.walks)):
            raise ValueError("Missing planeswalk-away or incorrect trigger controller")
        return self.ledger.members(grant.source.controller)

    def _was_visible(self, card, ref):
        if ref == card.ref:
            return card.position is Position.FACE_UP
        return ref.generation < card.ref.generation and any(
            ref in event.origins for event in self.walks
        )

    def _phenomenon_ref(self, card, item, stack):
        if (type(item.stack_id) is not str or not item.stack_id or type(item.ref) is not str
                or not item.ref or type(item.context) is not dict
                or any(len(self._walk_matches(stack, key)) != 1 for key in (item.stack_id, item.ref))):
            raise ValueError("Ambiguous phenomenon stack identity")
        generation = item.context.get("planar_generation")
        if item.card_object_id is not None or type(generation) is not int or generation < 0:
            raise ValueError("Missing or invalid planar generation")
        ref = PlanarRef(card.ref.uid, generation)
        if not self._was_visible(card, ref):
            raise ValueError("Invalid departing phenomenon source")
        if card.printed is not None:
            path = {"triggered_ability": Ability.TRIGGERED,
                    "activated_ability": Ability.ACTIVATED}[item.kind]
            source = PlanarAbilitySource(ref, item.controller)
            grant = PlanarGrant(source, PlanarAbility(item.semantic_key, path))
            self.recipients(grant)
        return ref

    def _replay_queues(self, plan, planes):
        """Replay physical top and chosen bottom order without resampling the die."""
        cards = {c.ref.uid: c for c in planes.cards}
        generations = Counter()
        if (self.plan.turn_order != plan.turn_order or self.plan.die != plan.die
                or tuple(z.owner for z in self.plan.command) != tuple(z.owner for z in plan.command)):
            raise ValueError("Changed planar setup")
        shared = planes.control.seat if self.communal else None
        decks = {z.owner: [c.uid for c in z.deck] for z in plan.command}
        visible = {c.ref.uid for c in planes.cards if c.position is Position.FACE_UP}

        def reveal_extra(ids):
            # A separate effect can expose additional top cards between walks.
            if not visible <= ids or not ids <= cards.keys():
                raise ValueError("Missing or foreign planar origin")
            extra = ids - visible
            for queue in decks.values():
                while queue and queue[0] in extra:
                    extra.remove(queue.pop(0))
            if extra:
                raise ValueError("Unexpected planar reveal")

        for event in self.walks:
            if (type(event) is not PlanarTransition or event.controller not in decks
                    or self.ledger.owner(event.controller) != event.controller
                    or event.cause not in ("instruction", "trigger", "departure", "phenomenon")
                    or type(event.origins) is not tuple or type(event.bottom) is not tuple
                    or any(type(r) is not PlanarRef for r in event.origins)
                    or type(event.destination) is not PlanarRef):
                raise ValueError("Invalid planar history")
            ids = {r.uid for r in event.origins}
            reveal_extra(ids)
            bottom = set(event.bottom)
            lost = ids - bottom
            if (len(ids) != len(event.origins) or not bottom <= ids
                    or len(bottom) != len(event.bottom) or bool(lost) != (event.cause == "departure")
                    or any(self.communal or cards[u].owner in self.planes.control.order for u in lost)
                    or (event.cause == "phenomenon" and not any(cards[u].phenomenon for u in ids))):
                raise ValueError("Invalid planar bottom order")
            for ref in event.origins:
                if ref.generation != generations[ref.uid]:
                    raise ValueError("Discontinuous planar history")
                generations[ref.uid] += 1
            expected_away = PlanarTransition.capture_away(cards, event.controller, event.origins)
            if event.away_grants != expected_away:
                raise ValueError("Changed planeswalk-away binding")
            for uid in event.bottom:
                decks[shared or cards[uid].owner].append(uid)
            queue = decks[shared or event.controller]
            if (not queue or queue.pop(0) != event.destination.uid
                    or event.destination.generation != generations[event.destination.uid]
                    or event.encounter is not cards[event.destination.uid].phenomenon):
                raise ValueError("Invalid planar destination")
            captured = PlanarTransition.capture(cards[event.destination.uid], event.controller,
                                                event.destination)
            if event.encounter_grant != captured:
                raise ValueError("Changed encounter binding")
            visible = {event.destination.uid}

        reveal_extra({c.ref.uid for c in self.planes.cards if c.position is Position.FACE_UP})
        for zone in self.plan.command:
            if zone.owner not in self.planes.control.order:
                continue
            expected = decks[shared or zone.owner]
            if self.communal and zone.owner != self.planes.control.seat:
                expected = []
            if [c.uid for c in zone.deck] != expected:
                raise ValueError("Changed planar deck order")
        return generations

    def _check_queues(self, state):
        """Reconcile live command ownership before staging any host mutation."""
        PlanarSetup._check_objects(self.plan, state.cards)
        remaining = {card.ref.uid: card for card in self.planes.cards}
        if self.opening is None and any(c.printed is not None for c in remaining.values()):
            raise ValueError("Missing planar catalog history")
        if self.opening is not None:
            plan, planes = self.opening
            expected = {c.ref.uid: c for c in planes.cards
                        if self.communal or c.owner in self.planes.control.order}
            if remaining.keys() != expected.keys():
                raise ValueError("Changed planar membership")
            originals = {c.uid: c for z in plan.command for c in z.deck + z.placed}
            generations = self._replay_queues(plan, planes)
            for uid, original in expected.items():
                live = remaining[uid]
                owner = self.planes.control.seat if self.communal else original.owner
                if (live.owner != owner or live.printed != original.printed
                        or live.ref.generation != generations[uid]):
                    raise ValueError("Changed planar owner or abilities")
        for zone in self.plan.command:
            for group, position in ((zone.placed, Position.FACE_UP), (zone.deck, Position.DECK)):
                for entry in group:
                    if self.opening is not None and originals.get(entry.uid) != entry:
                        raise ValueError("Changed planar card")
                    card = remaining.pop(entry.uid, None)
                    if (card is None or card.owner != zone.owner or (card.position is Position.FACE_UP) != (position is Position.FACE_UP)
                            or entry.kind is not (Kind.PHENOMENON if card.phenomenon else Kind.PLANE)):
                        raise ValueError("Inconsistent planar queue")
        if remaining:
            raise ValueError("Missing planar queue entries")

    def _check(self, state: GameState, seat: str) -> Counter:
        attached = getattr(state, "planar_table", None)
        if attached is not None and attached != self:
            raise ValueError("Stale planar transition")
        if (state.game_id != self.game_id or state.config.format_name != "planechase"
                or type(state.config.seed) is not int or state.config.seed != self.seed
                or not state.started or state.game_over or state.current_turn is None
                or state.current_turn.player != state.active_player
                or (state.active_player not in self.planes.control.order and (
                    state.active_player not in self.plan.turn_order
                    or (state.active_player in state.players and state.players[state.active_player].in_game)))
                or type(state.turn_sequence) is not int or state.turn_sequence < max(1, self.turn)
                or tuple(state.turn_order) not in (self.plan.turn_order, self.planes.control.order)
                or type(seat) is not str or seat not in self.planes.control.order
                or state.pending_decision is not None
                or any(s not in state.players or not state.players[s].in_game for s in self.planes.control.order)):
            raise ValueError("Unavailable Planechase game or player")
        self._check_queues(state)
        return self._roll_history()[1]

    def _price(self, state: GameState, seat: str, team: tuple[str, ...]) -> int:
        counts = self._check(state, seat)
        # The shared-turn owner supplies the active team, never the client.
        if (type(team) is not tuple or any(type(s) is not str or s not in self.plan.turn_order for s in team)
                or len(set(team)) != len(team) or (team and state.active_player not in team)):
            raise ValueError("Invalid active team")
        if self.ledger.pairs:
            members = self.ledger.members(state.active_player)
            if team and team != members:
                raise ValueError("Unexpected planar team")
            team = members
        elif team and getattr(state, "planar_table", None) is not None:
            raise ValueError("Attached games require a registered planar team")
        active = team or (state.active_player,)
        if (seat not in active or state.priority_player not in active or state.stack
                or state.phase not in MAIN_PHASES or state.step != "main"):
            raise ValueError("Planar roll requires active main-phase priority and an empty stack")
        if self.turn != state.turn_sequence:
            return 0
        return counts[seat]

    def offer(self, state: GameState, seat: str, *, team: tuple[str, ...] = ()) -> int | None:
        try:
            price = self._price(state, seat, team)
            pay_mana_from_pool(state.players[seat].mana_pool, {"GENERIC": price})
        except ValueError:
            return None
        return price

    def _proposal(self, host, seat, revision):
        from .rules.action_proposals import ActionOffer

        state = host.state
        price = self._price(state, seat, ())
        # Advertise only spendable floating mana. The pilot may activate
        # mana abilities first, without authorizing implicit source taps.
        pay_mana_from_pool(host._spendable_mana_pool(seat, None), {"GENERIC": price})
        return ActionOffer(
            action_id=f"roll_planar:{state.turn_sequence}:{seat}:{price}",
            action="roll_planar", seat=seat, label="Roll the planar die",
            expiry_revision=revision, payload={"turn": state.turn_sequence, "price": price},
        ).to_dict()

    @staticmethod
    def with_offer(host, seat, hints):
        table = host.state.planar_table
        if type(table) is not PlanarTable:
            return hints
        try:
            row = table._proposal(host, seat, host.state.revision)
        except ValueError:
            return hints
        return {**hints, "actions": [*hints["actions"], row],
                "special_actions": [*hints["special_actions"], row["id"]]}

    @staticmethod
    def commit_special(host, seat, response):
        """Run under submit's transaction after capability consumption."""
        from .errors import GameRuleError
        from .mana_undo import clear_mana_undo_stack
        from .util import stable_json

        state = host.state
        table = state.planar_table
        revision = response.get("expiry_revision")
        if (type(table) is not PlanarTable or type(revision) is not int or revision < 0
                or state.revision != revision + 1):
            raise GameRuleError("Stale planar action")
        host._check_priority(seat)
        try:
            row = table._proposal(host, seat, revision)
        except ValueError as exc:
            raise GameRuleError("Unavailable planar action") from exc
        del row["id"], row["action"]
        if stable_json(dict(response)) != stable_json(row):
            raise GameRuleError("Invalid planar action")
        price = row["price"]
        if price:
            host._pay_for_cost(seat, {"GENERIC": price},
                               {"pay": "manual", "allow_mana_abilities": False}, spend_context=None)
        clear_mana_undo_stack(state.players[seat].stats)
        table._finish_special(host, seat, price)

    def _finish_special(self, host, seat, price):
        from .turn_priority_owner import TurnPriorityDecisionOwner

        holder = host.state.priority_player
        table = self._roll(host, seat, price)
        TurnPriorityDecisionOwner(host).complete_special_action(holder)
        return getattr(host.state, "planar_table", None) or table

    def special(self, host, seat: str, *, team: tuple[str, ...] = (), payment=None):
        price = self._price(host.state, seat, team)
        pool, _ = pay_mana_from_pool(
            host.state.players[seat].mana_pool, {"GENERIC": price}, payment=payment,
        )
        staged = _stage_host(host)
        staged.state.players[seat].mana_pool = pool
        return self._finish_special(staged, seat, price), staged

    def forced(self, host, seat: str):
        """Trusted resolving instruction. Leave priority to the resolution owner."""
        self._check(host.state, seat)
        staged = _stage_host(host)
        return self._roll(staged, seat, None), staged

    def forced_with_batch(
        self,
        host,
        seat: str,
        *,
        base_count: int = 1,
        extra_ignore_one: int = 0,
        chooser: str | None = None,
        ignored_indices: tuple[int, ...] | None = None,
    ):
        """Trusted resolving planar-die roll with Ichor Elixir ignore-one replacements.

        Returns ``(new_table, staged_host, batch)``. Only retained occurrences
        are committed to ``events`` and may trigger chaos or Planeswalk.
        """
        from .rules.p2_planar_mana import (
            apply_planar_die_ignore_choice,
            sample_planar_die_batch,
        )

        self._check(host.state, seat)
        if base_count != 1:
            raise ValueError("Single planar-die resolution requires base_count == 1")
        effective_chooser = seat if chooser is None else chooser
        if effective_chooser != seat:
            raise ValueError("Only the rolling player may choose which planar dice to ignore")
        staged = _stage_host(host)
        state = staged.state
        events = self.events if self.turn == state.turn_sequence else ()
        key = f"planar:{state.turn_sequence}:{len(events) + 1}"
        if self.die_method is not None:
            if type(self.die_method) is not RandomMethodAgreement:
                raise ValueError("Invalid planar substitute")
            self.die_method.require(self.plan.turn_order, seat, range(1, len(self.plan.die) + 1))
        samples = sample_planar_die_batch(
            self.plan.die,
            seed=self.seed,
            instruction_key=key,
            seat=seat,
            base_count=base_count,
            extra_ignore_one=extra_ignore_one,
        )
        batch = apply_planar_die_ignore_choice(
            samples,
            seat=seat,
            chooser=effective_chooser,
            base_count=base_count,
            extra_ignore_one=extra_ignore_one,
            ignored_indices=ignored_indices,
        )
        result = self._commit_roll(staged, seat, None, key, events, batch.retained[0])
        return result, staged, batch

    @staticmethod
    def _walk_matches(stack, key):
        return tuple(item for item in stack if key in (item.stack_id, item.ref))

    def _roll(self, host, seat: str, price: int | None) -> "PlanarTable":
        state = host.state
        events = self.events if self.turn == state.turn_sequence else ()
        key = f"planar:{state.turn_sequence}:{len(events) + 1}"
        if self.die_method is not None:
            if type(self.die_method) is not RandomMethodAgreement:
                raise ValueError("Invalid planar substitute")
            self.die_method.require(self.plan.turn_order, seat, range(1, len(self.plan.die) + 1))
        occurrence = PlanarRoll.sample(self.plan.die, seed=self.seed, instruction_key=key, seat=seat)
        return self._commit_roll(host, seat, price, key, events, occurrence)

    def _commit_roll(self, host, seat: str, price: int | None, key: str, events, occurrence: PlanarRoll) -> "PlanarTable":
        from .rules.die_roll_occurrence import publish_roll_event

        state = host.state
        current = self.begin_turn(state)
        planes = current.planes
        chaos = ()
        trigger_id = None
        if self._walk_matches(state.stack, key):
            raise ValueError("Ambiguous planar roll identity")
        if occurrence.face == "chaos":
            chaos = planes.chaos(Chaos.SYMBOL_ROLLED)
        elif occurrence.face == "planeswalker":
            trigger_id = key
            state.stack.append(StackItem(
                stack_id=key, ref=key, kind="triggered_ability", controller=seat,
                label="Planeswalk", semantic_key="planechase.planeswalk",
                visibility=list(self.planes.control.order),
            ))
        event = RollEvent(occurrence, price, chaos, trigger_id)
        result = replace(current, turn=state.turn_sequence, events=(*events, event))
        # Event consumers must see this roll and its updated special-action
        # cost. The host is detached, so failed publication discards both.
        self._bind_result(state, result)
        publish_roll_event(host, occurrence)
        return getattr(state, "planar_table", None) or result

    def _bind_result(self, state, result):
        """Keep a detached host coherent without attaching standalone fixtures."""
        if getattr(state, "planar_table", None) is not None:
            if state.planar_table != self:
                raise ValueError("Stale planar transition")
            state.planar_table = result
        return result

    def commit_walk(self, host, item):
        state = host.state
        if (state.planar_table is not self or not state.stack
                or state.stack[-1] is not item):
            raise ValueError("Stale planeswalking ability")
        result, staged = self.resolve_walk(host, item.stack_id)
        state.stack.pop()
        state.timestamp_sequence = max(state.timestamp_sequence, staged.state.timestamp_sequence)
        state.planar_table = result

    @staticmethod
    def _walk_item(item, trigger_id):
        return (type(trigger_id) is str and item.stack_id == item.ref == trigger_id
                and item.kind == "triggered_ability" and item.semantic_key == "planechase.planeswalk"
                and item.source_object_id is None and item.card_object_id is None)

    def _walk_rollers(self):
        return self._roll_history()[0]

    def _roll_history(self):
        """Reconcile per-player special costs and trigger identities in one pass."""
        if type(self.events) is not tuple or (self.events and self.turn < 1):
            raise ValueError("Invalid roll log")
        rollers, counts = {}, Counter()
        for index, event in enumerate(self.events, 1):
            if (type(event) is not RollEvent or type(event.occurrence) is not PlanarRoll
                    or event.occurrence.seat not in self.plan.turn_order
                    or type(event.chaos) is not tuple
                    or (event.occurrence.face != "chaos" and event.chaos)):
                raise ValueError("Invalid planar occurrence")
            seat = event.occurrence.seat
            if event.price is not None:
                if type(event.price) is not int or event.price != counts[seat]:
                    raise ValueError("Incorrect planar special-action cost")
                counts[seat] += 1
            seen = set()
            for source in event.chaos:
                if (type(source) is not PlanarAbilitySource or type(source.ref) is not PlanarRef
                        or source.controller not in self.plan.turn_order
                        or self.ledger.owner(source.controller) != source.controller
                        or source.ref.uid in seen or source.controller != event.chaos[0].controller):
                    raise ValueError("Invalid chaos source")
                seen.add(source.ref.uid)
            key = f"planar:{self.turn}:{index}" if event.occurrence.face == "planeswalker" else None
            if event.trigger_id != key or type(event.resolved) is not bool:
                raise ValueError("Inconsistent planar roll identity")
            if key is not None and not event.resolved:
                rollers[key] = event.occurrence.seat
        return rollers, counts

    def resolve_walk(self, host, trigger_id: str, *, orders=None):
        """Resolve a represented top trigger under CR 701.31a-b."""
        state = host.state
        if not state.stack:
            raise ValueError("Missing planeswalking ability")
        top = state.stack[-1]
        self._check(state, top.controller)
        if (self.turn != state.turn_sequence or not self._walk_item(top, trigger_id)
                or len(self._walk_matches(state.stack, trigger_id)) != 1
                or self._walk_rollers().get(trigger_id) != top.controller):
            raise ValueError("Expected the current planeswalking ability")
        staged = _stage_host(host)
        staged.state.stack.pop()
        consumed = replace(self.begin_turn(state), events=tuple(
            replace(event, resolved=True) if event.trigger_id == trigger_id else event
            for event in self.events
        ))
        if top.controller == consumed.planes.control.seat:
            consumed = consumed._walk("trigger", orders, state=staged.state)
        self._bind_result(staged.state, consumed)
        return consumed, staged

    def stabilize_phenomena(self, host) -> bool:
        """Run a single CR 704.6f pass after ordinary waiting trigger placement."""
        state = host.state
        if state.planar_table is not self:
            raise ValueError("Stale planar priority")
        if (not state.started or state.current_turn is None or state.game_over
                or state.pending_decision is not None or state.pending_trigger_batches):
            return False
        if not any(c.phenomenon and c.position is Position.FACE_UP for c in self.planes.cards):
            # Priority is also a control boundary when no phenomenon is present.
            self._bind_result(state, self.begin_turn(state))
            return False
        result = self.before_priority(host, pending=())
        return len(result.walks) != len(self.walks)

    def before_priority(self, host, *, pending, orders=None):
        """One 312.7 pass. Host provides pending PlanarGrant snapshots."""
        state = host.state
        current = self.begin_turn(state)
        if type(pending) is not tuple or any(
            type(g) is not PlanarGrant for g in pending
        ):
            raise ValueError("Invalid pending planar triggers")
        waiting = set()
        for grant in pending:
            current.recipients(grant)
            if grant.ability.path is not Ability.TRIGGERED:
                raise ValueError("Expected a triggered planar ability")
            waiting.add(grant.source.ref)
        for card in self.planes.cards:
            if not card.phenomenon or card.position is not Position.FACE_UP or card.ref in waiting:
                continue
            for item in state.stack:
                if item.kind != "triggered_ability" or item.source_object_id != card.ref.uid:
                    continue
                if self._phenomenon_ref(card, item, state.stack) == card.ref:
                    waiting.add(card.ref)
            if card.ref not in waiting:
                return self._bind_result(state, current._walk("phenomenon", orders, state=state))
        return self._bind_result(state, current)

    def _departing(self, seats):
        if (type(seats) is not tuple or not seats
                or any(type(s) is not str or s not in self.planes.control.order for s in seats)
                or len(set(seats)) != len(seats)):
            raise ValueError("Invalid planar departure")
        return {member for seat in seats for member in self.ledger.members(seat)}

    def commit_departure(self, host, seats):
        state = host.state
        if state.planar_table is not self:
            raise ValueError("Stale planar departure")
        leaving = self._departing(seats)
        if leaving == set(self.planes.control.order):
            self._check_queues(state)
            state.planar_table = None
            return
        result, staged = self.depart(host, seats)
        # Keep retained stack objects stable for the active resolution frame.
        if len({item.stack_id for item in state.stack}) != len(state.stack):
            raise ValueError("Ambiguous planar stack identity")
        retained = iter(staged.state.stack)
        pending = next(retained, None)
        survivors = []
        for item in state.stack:
            if pending is not None and item.stack_id == pending.stack_id:
                item.controller = pending.controller
                survivors.append(item)
                pending = next(retained, None)
        state.stack[:] = survivors
        state.timestamp_sequence = max(state.timestamp_sequence, staged.state.timestamp_sequence)
        state.planar_table = result

    def depart(self, host, seats, *, orders=None):
        """Stage planar cleanup before the ordinary elimination owner prunes objects."""
        self._check(host.state, self.planes.control.seat)
        leaving = self._departing(seats)
        current = self.begin_turn(host.state)
        control = current.planes.control.before_departure(tuple(sorted(leaving)))
        if not control.order:
            raise ValueError("Terminal departure requires game-end cleanup")
        successor = control.seat
        if self.ledger.pairs and current.planes.control.seat in leaving:
            # A secondary seat can occur before another team's primary in the
            # physical ring. Advance once per team, using only primary seats.
            ring = current.planes.control
            primaries = tuple(s for s in ring.order if self.ledger.owner(s) == s)
            departing = tuple(s for s in primaries if s in leaving)
            successor = replace(ring, order=primaries).before_departure(departing).seat
        current = current._designate(successor)
        planes = current.planes.before_departure(tuple(sorted(leaving)))
        plan = current.plan
        lost = {c.ref.uid: c for c in current.planes.cards if c.owner in leaving}
        for zone in plan.command:
            if zone.owner in leaving:
                plan = plan.with_zone(replace(zone, placed=(), deck=(), remaining_sideboard=()))
        result = replace(current, plan=plan, planes=planes)
        origins = tuple(c.ref for c in lost.values() if c.position is Position.FACE_UP)
        staged = _stage_host(host)
        if origins:
            # Departed objects are already absent. All remaining face-up
            # objects follow the same owner ordering and generation rules.
            result = result._walk(
                "departure", orders, departed=origins, departed_cards=lost, state=staged.state
            )
        elif orders is not None:
            raise ValueError("No departure walk to order")
        remove_walks = any(not card.phenomenon and card.position is Position.FACE_UP for card in lost.values())
        walks = self._walk_rollers()
        if remove_walks:
            for key in walks:
                entries = self._walk_matches(staged.state.stack, key)
                if len(entries) > 1 or (entries and entries[0].stack_id != key):
                    raise ValueError("Ambiguous departing planeswalking ability")
        retained = []
        for item in staged.state.stack:
            if item.stack_id in walks:
                if not self._walk_item(item, item.stack_id) or item.controller != walks[item.stack_id]:
                    raise ValueError("Invalid departing planeswalking ability")
                if remove_walks:
                    continue
            origin = lost.get(item.source_object_id)
            if origin and origin.phenomenon and item.kind in ("triggered_ability", "activated_ability"):
                # A spell or a foreign generation cannot inherit an exception
                # to the generic departing-controller pruning pass.
                current._phenomenon_ref(origin, item, staged.state.stack)
                item.controller = successor
            retained.append(item)
        staged.state.stack[:] = retained
        if remove_walks:
            result = replace(result, events=tuple(
                replace(e, resolved=True) if e.trigger_id in walks else e for e in result.events
            ))
        self._bind_result(staged.state, result)
        return result, staged

    def _walk(self, cause, orders=None, *, departed=(), departed_cards=None, state=None):
        plan, planes = self.plan, self.planes
        origins = tuple(c.ref for c in planes.cards if c.position is Position.FACE_UP)
        required = {z.owner for z in plan.command if len(z.placed) > 1}
        if orders is None:
            orders = {}
        if type(orders) is not dict or set(orders) != required:
            raise ValueError("Expected exact planar bottom-order choices")
        ordered = []
        for zone in plan.command:
            if not zone.placed:
                continue
            cards = {card.uid: card for card in zone.placed}
            order = orders.get(zone.owner, tuple(cards))
            if (type(order) is not tuple or any(type(uid) is not str for uid in order)
                    or len(order) != len(zone.placed) or set(order) != set(cards)):
                raise ValueError("Invalid planar bottom order")
            for uid in order:
                ref = self._ref(uid, Position.FACE_UP)
                planes = planes.transition(ref, Position.DECK)
            ordered.extend(order)
            bottom = tuple(cards[uid] for uid in order)
            plan = plan.with_zone(_bottom_zone(zone, bottom))
        if any(c.position is Position.FACE_UP for c in planes.cards):
            raise ValueError("Unplaced planar object")
        return replace(self, plan=plan, planes=planes)._reveal(
            cause, departed + origins, tuple(ordered), departed_cards=departed_cards, state=state
        )

    def _reveal(self, cause, origins, bottom, *, departed_cards=None, state=None):
        seat = self.planes.control.seat
        destination = self.deck_for(seat)
        revealed = destination.reveal_after(0)
        card = destination.deck[0]
        ref = self._ref(card.uid, Position.DECK)
        cards_by_uid = {c.ref.uid: c for c in self.planes.cards}
        if departed_cards:
            cards_by_uid.update(departed_cards)
        source = cards_by_uid[ref.uid]
        encounter_grant = PlanarTransition.capture(source, seat, ref)
        away_grants = PlanarTransition.capture_away(cards_by_uid, seat, origins)
        event = PlanarTransition(seat, cause, origins, ref, source.phenomenon, bottom,
                                 encounter_grant, away_grants)
        return replace(self, plan=self.plan.with_zone(revealed), walks=self.walks + (event,),
                       planes=self.planes.turn_face_up(ref, state=state))

    def _ref(self, uid: str, position: Position):
        for card in self.planes.cards:
            if card.ref.uid == uid and card.position is position:
                return card.ref
        raise ValueError("Planar command membership mismatch")


def _bottom_zone(zone: CommandZone, bottom: tuple[Card, ...]) -> CommandZone:
    return replace(zone, placed=(), deck=zone.deck + bottom)


@dataclass(frozen=True, slots=True)
class MeleeOpening:
    """Private opening snapshot, separate from single-marker roll dispatch."""
    order: tuple[str, ...]
    holders: tuple[str, ...]
    zones: tuple[CommandZone, ...] = field(repr=False)

    marker_plan: MarkerPlan | None = field(default=None, repr=False, compare=False)

    # Parallel to holders. Passing a marker changes control, never ownership.
    owners: tuple[str, ...] | None = field(default=None, repr=False)

    def _owners(self):
        return self.holders if self.owners is None else self.owners

    def sources(self):
        if self.marker_plan is not None:
            live = self.marker_plan.live_holders()
            if self.marker_plan.live != self.order or live != self.holders:
                raise ValueError("Stale planar marker assignment")

        by_owner = {zone.owner: zone for zone in self.zones}
        if (len(by_owner) != len(self.zones) or set(by_owner) != set(self.order)
                or len(set(self.order)) != len(self.order)
                or len(self.holders) != len(set(self.holders))
                or not set(self.holders).issubset(self.order)
                or len(self._owners()) != len(self.holders)
                or len(set(self._owners())) != len(self.holders)
                or set(self._owners()) != {z.owner for z in self.zones if z.placed}
                or any(len(z.placed) > 1 or any(c.kind is not Kind.PLANE for c in z.placed)
                       for z in self.zones)):
            raise ValueError("Invalid starting marker sources")
        return tuple(PlanarAbilitySource(PlanarRef(card.uid), seat)
                     for seat, owner in zip(self.holders, self._owners())
                     for card in by_owner[owner].placed)

    def finish_marker(self, number):
        """Pass control with the scheduler on an isolated copy of the table."""
        self.sources()
        scheduler = deepcopy(self.marker_plan)
        if scheduler is None or any(m.removals or m.holder not in self.order
                                    for m in scheduler.markers.values()):
            raise ValueError("Expected a settled marker plan")
        scheduler.finish(number)
        holders = scheduler.live_holders()
        result = replace(self, marker_plan=scheduler, holders=holders, owners=self._owners())
        result.sources()
        return result

    def reduce_on_exit(self, seat):
        """901.14b returns a controlled foreign plane without a walk."""
        self.sources()
        if seat not in self.holders or len(self.order) % 4 or len(self.holders) != len(self.order) // 4:
            raise ValueError("Expected a marker-reducing departure")
        owner = self._owners()[self.holders.index(seat)]
        if seat != owner and seat in self._owners():
            raise ValueError("Another marker loses its source with the departing owner")
        zones = tuple(_bottom_zone(z, z.placed) if z.owner == owner else z
                      for z in self.zones if z.owner != seat)
        scheduler = deepcopy(self.marker_plan)
        if scheduler is not None:
            scheduler.depart((seat,))
            holders = scheduler.live_holders()
            remaining_numbers = {
                number for number, turn in scheduler.markers.items()
                if turn.holder in scheduler.live
            }
            previous_numbers = tuple(
                number for number, turn in self.marker_plan.markers.items()
                if turn.holder in self.marker_plan.live
            )
            owners = tuple(
                owner_seat for number, owner_seat in zip(previous_numbers, self._owners())
                if number in remaining_numbers
            )
            if len(owners) != len(holders):
                raise ValueError("Departed active marker retained its planar source")
            retained_owners = set(owners)
            zones = tuple(_bottom_zone(z, z.placed) if z.owner not in retained_owners else z
                          for z in self.zones if z.owner != seat)
        else:
            holders = tuple(s for s in self.holders if s != seat)
            owners = tuple(s for s in self._owners() if s != owner)
        result = MeleeOpening(tuple(s for s in self.order if s != seat),
                              holders, zones, scheduler, owners)
        result.sources()
        return result
