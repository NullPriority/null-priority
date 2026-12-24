"""Private game transitions for a resolved instruction (CR 728 and 730).

A GameState holds traditional objects. VariantSetup owns the supplementary
decks, exposed nontraditional cards and vanguards. Keep both halves private.
Only the active pair is handed to the turn owner. No card admission here.
"""
from __future__ import annotations

from collections.abc import Callable
from copy import deepcopy
from dataclasses import dataclass, field, replace
from hashlib import sha256
from json import dumps
from random import Random

from .model import CardInstance, GameState, PlayerState, StackItem
from .variant_setup import Card, CommandZone, Kind, Profile, VariantSetup


def _physical(card: CardInstance) -> tuple:
    return (card.object_id, card.ref, card.owner, card.oracle_id, card.printed_name,
            card.printing, card.initial_identity, card.is_commander, card.commander_designation_id)


def _fresh(card: CardInstance, zone: str, seats: list[str]) -> CardInstance:
    # Each crossing creates a new object. Preserve the card, never current
    # control, counters, phasing, continuous effects or private knowledge.
    return CardInstance(
        object_id=card.object_id, ref=card.ref, oracle_id=card.oracle_id,
        printed_name=card.printed_name, printing=card.printing, initial_identity=card.initial_identity,
        owner=card.owner, controller=card.owner, zone=zone,
        is_commander=card.is_commander,
        commander_designation_id=card.commander_designation_id,
        zone_change_counter=card.zone_change_counter + 1,
        known_to=list(seats) if zone in {"command", "exile"} else [],
        revealed_to=list(seats) if zone in {"command", "exile"} else [],
    )


def _check(state: GameState, setup: VariantSetup, revision: int) -> None:
    if (type(revision) is not int or revision < 0 or type(state.revision) is not int
            or revision != state.revision):
        raise ValueError("Stale frame revision")
    if not isinstance(setup.profile, Profile):
        raise ValueError("Unsupported setup")
    names = tuple(z.owner for z in setup.command)
    if (len(set(names)) != len(names) or set(names) != set(state.players)
            or set(state.turn_order) != set(names) or len(state.turn_order) != len(names)):
        raise ValueError("Frame roster mismatch")
    hands = dict(setup.hand_sizes)
    if (set(hands) != set(names) or len(setup.hand_sizes) != len(names)
            or any(type(size) is not int for size in hands.values())):
        raise ValueError("Invalid frame hand sizes")
    seen = set(state.cards)
    for zone in setup.command:
        avatars = [c for c in zone.placed if c.kind is Kind.VANGUARD]
        if (len(avatars) != int(setup.profile is Profile.VANGUARD)
                or hands[zone.owner] != 7 + sum(c.hand_modifier for c in avatars)):
            raise ValueError("Invalid vanguard hand setup")
        if zone.owner in setup.villains:
            allowed = {Kind.SCHEME}
        elif setup.profile is Profile.PLANECHASE:
            allowed = {Kind.PLANE, Kind.PHENOMENON}
        else:
            allowed = set()
        if any(card.kind not in allowed for card in zone.deck):
            raise ValueError("Mismatched supplementary deck")
        for card in zone.deck + zone.placed + zone.remaining_sideboard:
            if card.uid in seen:
                raise ValueError("Duplicate physical identity")
            seen.add(card.uid)
    indexed = set()
    for seat, player in state.players.items():
        for zone, ids in player.zones.items():
            for uid in ids:
                card = state.cards.get(uid)
                if (zone in {"stack", "outside"} or uid in indexed or card is None or card.zone != zone
                        or (card.controller if zone == "battlefield" else card.owner) != seat):
                    raise ValueError("Inconsistent zone membership")
                indexed.add(uid)
    sources = [item.card_object_id for item in state.stack if item.card_object_id]
    stack = set(sources)
    if (len(stack) != len(sources)
            or any(uid not in state.cards or state.cards[uid].zone != "stack" for uid in stack)):
        raise ValueError("Unknown physical stack source")
    for uid, card in state.cards.items():
        if (card.object_id != uid or card.owner not in state.players
                or (card.zone == "stack" and uid not in stack)
                or (card.zone not in {"stack", "outside"} and uid not in indexed)):
            raise ValueError("Invalid frame object")
        if card.permanent_composition is not None:
            raise ValueError("Composed physical cards need a component ledger")
        if card.zone not in {"command", "outside", "hand", "library", "graveyard",
                             "battlefield", "stack", "exile"}:
            raise ValueError("Unrecognized physical zone")
        if card.is_commander and not setup.uses_commander_rules:
            raise ValueError("Unexpected commander designation")


def _split(zone: CommandZone, restart: bool) -> tuple[CommandZone, CommandZone]:
    # Only face-down members still in the main deck cross on subgame
    # entry. A restart instead recollects exposed deck members as well.
    vanguards = tuple(c for c in zone.placed if c.kind is Kind.VANGUARD)
    exposed = tuple(c for c in zone.placed if c.kind is not Kind.VANGUARD)
    if restart and any(c.kind not in {Kind.PLANE, Kind.PHENOMENON, Kind.SCHEME} for c in exposed):
        raise ValueError("Cannot infer restart placement")
    deck = zone.deck + (exposed if restart else ())
    return (replace(zone, deck=(), placed=vanguards + exposed),
            CommandZone(zone.owner, deck, vanguards, ()))


def _collect(initial: CommandZone, end: CommandZone, exposed: tuple[Card, ...]) -> tuple[Card, ...]:
    # Deck tuples are face down and top first. A face-up card counts only
    # if this exact physical card started in this seat's child deck.
    members = {c.uid: c for c in initial.deck}
    # Control of an exposed card may have changed. Its original deck
    # is selected by physical membership, never by its current controller.
    fallen = tuple(c for c in exposed if c.uid in members)
    restored = end.deck + fallen
    if (end.remaining_sideboard or len(restored) != len(members) or {c.uid: c for c in restored} != members
            or tuple(c for c in end.placed if c.kind is Kind.VANGUARD) != initial.placed):
        raise ValueError("Stale supplementary manifest")
    return restored


def _shuffle(cards: tuple[Card, ...], seed: int, owner: str, phase: str) -> tuple[Card, ...]:
    order = list(cards)
    Random(f"{seed}|{owner}|{phase}").shuffle(order)
    return tuple(order)


@dataclass(frozen=True, slots=True, repr=False)
class RestartInstruction:
    """Trusted driver signal only. The child owns the position and the controller."""
    stack_id: str
    revision: int
    seed: int
    reserved: tuple[str, ...] = ()
    tail: Callable | None = None


@dataclass(frozen=True, slots=True, repr=False)
class Position:
    state: GameState
    setup: VariantSetup

    @classmethod
    def completed_vanguard(cls, engine) -> Position:
        """Collapse validated runtime avatars into their private setup entries."""
        from .vanguard import VanguardEngine

        if not isinstance(engine, VanguardEngine) or engine.state.game_over is not True:
            raise ValueError("Expected completed Vanguard child")
        engine._assert_invariants()
        plan = engine.table.plan
        state = engine.state.transaction_snapshot()
        for zone in plan.command:
            avatar, = zone.placed
            state.players[zone.owner].zones["command"].remove(avatar.uid)
            del state.cards[avatar.uid]
        _check(state, plan, state.revision)
        return cls(state, plan)


@dataclass(frozen=True, slots=True, repr=False)
class GameFrame:
    opening: Position
    _suspended: Position | None
    _instruction: StackItem
    _manifest: tuple[tuple, ...]
    _identity: str
    _seed: int
    _opening_digest: bytes
    _restart_instruction: StackItem | None = None
    _reserved: tuple[str, ...] = ()
    _closed: bool = field(default=False, compare=False, init=False)
    _nested: GameFrame | None = field(default=None, compare=False, init=False)
    _resuming: bool = field(default=False, compare=False, init=False)

    def current(self) -> GameFrame:
        """Follow replacements of this frame only, never descend into a live subgame."""
        return self._nested.current() if self._closed and self._nested is not None else self

    def _finished(self) -> bool:
        return self._closed and (self._nested is None or self._nested._finished())

    def _require_active(self) -> None:
        if self._closed or self._resuming or self._nested is not None and not self._nested._finished():
            raise ValueError("Consumed or suspended game frame")

    def _verify_child(self, position: Position, revision: int) -> None:
        self._require_active()
        state = position.state
        _check(state, position.setup, revision)
        initial = self.opening.setup
        if (state.game_id != self._identity
                or replace(position.setup, command=initial.command) != initial
                or tuple(z.owner for z in position.setup.command) != tuple(z.owner for z in initial.command)):
            raise ValueError("Foreign child position")
        if {uid: _physical(c) for uid, c in state.cards.items() if c.is_card_object} != {
                row[0]: row for row in self._manifest}:
            raise ValueError("Child physical ledger mismatch")

    def push(self, position: Position, *, stack_id: str, revision: int, seed: int) -> GameFrame:
        self._verify_child(position, revision)
        child = type(self).begin(position, stack_id=stack_id, revision=revision, seed=seed)
        object.__setattr__(self, "_nested", child)
        return child

    def restart(self, position: Position, *, stack_id: str, revision: int, seed: int,
                reserved: tuple[str, ...] = ()) -> GameFrame:
        """Replace this child without completing its parent's saved instruction."""
        self._verify_child(position, revision)
        # Current control of a face-up card does not identify its original deck.
        zones = position.setup.command
        exposed = tuple(c for zone in zones for c in zone.placed)
        collected = tuple(
            replace(zone, deck=_collect(start, zone, exposed), placed=start.placed)
            for start, zone in zip(self.opening.setup.command, zones, strict=True)
        )
        if sum(len(z.deck) + len(z.placed) for z in collected) != sum(
                len(z.deck) + len(z.placed) for z in zones):
            raise ValueError("Cannot infer ownership for new supplementary cards")
        position = Position(position.state, replace(position.setup, command=collected))
        new = type(self).begin(position, stack_id=stack_id, revision=revision, seed=seed,
                               restart=True, reserved=reserved)
        if self._suspended is not None:
            if (sorted(new._manifest) != sorted(self._manifest)
                    or len(new.opening.setup.command) != len(self.opening.setup.command)
                    or any(old.owner != fresh.owner or old.placed != fresh.placed
                           or old.remaining_sideboard != fresh.remaining_sideboard
                           or {c.uid: c for c in old.deck} != {c.uid: c for c in fresh.deck}
                           for old, fresh in zip(self.opening.setup.command,
                                                 new.opening.setup.command, strict=True))):
                raise ValueError("Restart requires an unchanged parent transfer manifest")
            new = replace(new, _suspended=self._suspended, _instruction=self._instruction,
                          _seed=self._seed)
        # Keep an outer frame suspended across any number of replacements.
        object.__setattr__(self, "_nested", new)
        object.__setattr__(self, "_closed", True)
        return new

    def outside(self, position: Position, uid: str, *, player: bool = False) -> bool:
        self._verify_child(position, position.state.revision)
        if player:
            return uid not in position.state.active_seats()
        if uid in position.state.cards:
            return position.state.cards[uid].zone == "outside"
        return all(card.uid != uid for zone in position.setup.command
                   for card in zone.deck + zone.placed)

    def bring_in(self, position: Position, card: CardInstance, *, revision: int,
                 leave: Callable[[GameState, CardInstance], None] | None = None) -> Position:
        """Stage a physical import into hand. Parent triggers stay pending until resume."""
        self._verify_child(position, revision)
        uid = card.object_id
        if (not card.is_card_object or card.owner not in position.state.active_seats()
                or not self.outside(position, uid) or uid in position.state.cards
                or position.state.game_over):
            raise ValueError("Invalid outside card")
        saved = self._suspended
        if saved is not None and uid in saved.state.cards:
            parent = saved.state.transaction_snapshot()
            source = parent.cards[uid]
            if (source != card or source.zone in {"stack", "outside"} or leave is None):
                raise ValueError("Expected a current parent card and leave collector")
            old_stack = deepcopy(parent.stack)
            object.__setattr__(self, "_resuming", True)
            try:
                leave(parent, deepcopy(source))
            finally:
                object.__setattr__(self, "_resuming", False)
            if (parent.game_id != saved.state.game_id or parent.game_over
                    or parent.players != saved.state.players or parent.cards != saved.state.cards):
                raise ValueError("Leave collection changed suspended game objects")
            if (parent.stack != old_stack or parent.revision != saved.state.revision
                    or parent.priority_player is not None
                    or parent.pending_decision or parent.cards.get(uid) != card):
                raise ValueError("Parent leave triggers must stay deferred")
            seat = source.controller if source.zone == "battlefield" else source.owner
            parent.players[seat].zones[source.zone].remove(uid)
            del parent.cards[uid]
            _check(parent, saved.setup, parent.revision)
            saved = Position(parent, saved.setup)
        elif card.zone != "outside" or leave is not None or card.is_commander:
            raise ValueError("Unverified external card")
        if saved is not None and any(
                c.uid == uid for z in saved.setup.command for c in z.deck + z.placed + z.remaining_sideboard):
            raise ValueError("Outside card aliases a suspended supplementary card")
        child = position.state.transaction_snapshot()
        child.cards[uid] = _fresh(card, "hand", child.turn_order)
        child.cards[uid].known_to = [card.owner]
        child.players[card.owner].zones["hand"].append(uid)
        if card.is_commander:
            child.commander_oracle_ids[card.owner].append(card.oracle_id)
        _check(child, position.setup, revision)
        object.__setattr__(self, "_suspended", saved)
        object.__setattr__(self, "_manifest", self._manifest + (_physical(card),))
        return Position(child, position.setup)

    @staticmethod
    def _digest(state: GameState) -> bytes:
        # The opening is mutable for play, but dealing must start from
        # exactly the generated position, including private library order.
        return sha256(dumps(state.to_dict(copy_journal_context=False), sort_keys=True).encode()).digest()

    @classmethod
    def begin(
        cls, position: Position, *, stack_id: str, revision: int, seed: int,
        restart: bool = False, reserved: tuple[str, ...] = (),
    ) -> GameFrame:
        state, setup = position.state, position.setup
        _check(state, setup, revision)
        if (type(seed) is not int or type(restart) is not bool or state.game_over
                or state.pending_decision is not None or not state.stack
                or not stack_id or state.stack[-1].stack_id != stack_id
                or sum(item.stack_id == stack_id for item in state.stack) != 1
                or state.stack[-1].context.get("currently_resolving") is not True):
            raise ValueError("Expected a current resolving instruction")
        instruction = deepcopy(state.stack[-1])
        seats = state.active_seats()
        if len(seats) < 2 or instruction.controller not in seats:
            raise ValueError("Invalid active roster")
        if setup.teams or state.config.giant_teams:
            raise ValueError("Team transfer requires shared pool support")
        if (type(reserved) is not tuple or any(type(uid) is not str or not uid for uid in reserved)
                or len(set(reserved)) != len(reserved) or reserved and not restart):
            raise ValueError("Expected distinct restart exemptions")
        for uid in reserved:
            card = state.cards.get(uid)
            if (card is None or not card.is_card_object or card.zone != "exile"
                    or card.owner not in seats or card.face_down):
                raise ValueError("Expected a current face-up exiled card")
        first = instruction.controller if restart else Random(f"{seed}|variant|first").choice(seats)
        parent = None if restart else state.transaction_snapshot()
        if parent is not None:
            parent.priority_player = None
        saved = setup
        command = []
        for zone in setup.command:
            if zone.owner in seats:
                left, moved = _split(zone, restart)
                saved = saved.with_zone(left)
                command.append(replace(moved, deck=_shuffle(moved.deck, seed, zone.owner, "supplement")))
        extra_plan: dict = {}
        from .rules.variant_spec import MultiplayerSetup, TurnRoster, Variant

        if isinstance(setup, MultiplayerSetup) and setup.opening.seats != tuple(z.owner for z in command):
            live = tuple(z.owner for z in command)
            spec = setup.multiplayer
            if spec.variant is Variant.FREE_FOR_ALL and not setup.teams and len(live) >= 3:
                radii = (
                    tuple(r for s, r in zip(spec.seats, spec.radii, strict=True) if s in live)
                    if spec.radii is not None else None
                )
                extra_plan["opening"] = TurnRoster(
                    replace(spec, seats=live, radii=radii), live, planechase=True,
                )
        plan = replace(
            setup, first=first, command=tuple(command),
            villains=tuple(s for s in setup.villains if s in seats),
            hand_sizes=tuple(row for row in setup.hand_sizes if row[0] in seats),
            life_pools=tuple(row for row in setup.life_pools if row[0][0] in seats),
            **extra_plan,
        )
        totals = dict(plan.life_pools)
        players = {
            s: PlayerState(s, state.players[s].name, life=totals[(s,)],
                           commander_pairing=state.players[s].commander_pairing)
            for s in plan.turn_order
        }
        origin = (state.game_id, revision, stack_id, seed, restart, instruction.controller,
                  plan.profile.value, plan.turn_order) + ((tuple(sorted(reserved)),) if reserved else ())
        identity = sha256(repr(origin).encode()).hexdigest()
        child = GameState(
            game_id=identity, config=replace(deepcopy(state.config), seed=seed),
            players=players, cards={}, deck_names={s: state.deck_names[s] for s in seats},
            commander_oracle_ids={s: [] for s in seats}, turn_order=list(plan.turn_order),
            current_turn=None, last_normal_turn_player=None,
            commander_damage_identity_version=state.commander_damage_identity_version,
            control_history_version=state.control_history_version,
            tap_state_event_version=state.tap_state_event_version,
        )
        if plan.profile is Profile.VANGUARD:
            child.config.vanguard_modifiers = {
                zone.owner: zone.placed[0].life_modifier for zone in plan.command
            }
        for card in state.cards.values():
            if not card.is_card_object or card.owner not in players or card.zone == "outside":
                continue
            command_card = card.is_commander and (restart or card.zone == "command")
            if not restart and card.zone != "library" and not command_card:
                continue
            zone = "exile" if card.object_id in reserved else "command" if command_card else "library"
            uid = card.object_id
            if parent is not None:
                parent.players[card.owner].zones[card.zone].remove(uid)
                del parent.cards[uid]
            child.cards[uid] = _fresh(card, zone, child.turn_order)
            players[card.owner].zones[zone].append(uid)
            if card.is_commander:
                child.commander_oracle_ids[card.owner].append(card.oracle_id)
        for seat, player in players.items():
            library = player.zones["library"]
            # Use stable physical refs rather than dict or UUID order on replay.
            library.sort(key=lambda uid: child.cards[uid].ref)
            Random(f"{seed}|{seat}|initial").shuffle(library)
        return cls(Position(child, plan), None if parent is None else Position(parent, saved),
                   instruction, tuple(_physical(c) for c in child.cards.values()), identity, seed, cls._digest(child),
                   instruction if restart else None, reserved)

    def _finish_restart(self, host, tail) -> None:
        self._require_active()
        current = host.state
        if (current.game_id != self._identity or current.started or current.priority_player is not None
                or current.stack or self._restart_instruction is None):
            raise ValueError("Invalid restart boundary")
        if (current.game_over or current.pending_decision is not None
                or current.turn_order != list(self.opening.setup.turn_order)
                or current.turn_order[0] != self._restart_instruction.controller
                or any(uid not in current.cards or current.cards[uid].zone != "exile"
                       or current.cards[uid].face_down for uid in self._reserved)):
            raise ValueError("Stale restart controller or exemptions")
        self._verify_child(Position(current, self.opening.setup), current.revision)
        if tail is None:
            return
        object.__setattr__(self, "_resuming", True)
        try:
            tail(host, deepcopy(self._restart_instruction), self._reserved)
        finally:
            object.__setattr__(self, "_resuming", False)
        self._verify_child(Position(current, self.opening.setup), current.revision)
        if (host.state is not current or current.game_id != self._identity
                or current.turn_order != list(self.opening.setup.turn_order)
                or current.started or current.game_over or current.stack or current.priority_player is not None
                or current.pending_decision is not None):
            raise ValueError("Restart triggers must wait for first priority")

    def drive(self, card_db, semantics, driver, *, bindings=None) -> Position:
        """Continue each resolving restart on its own host, preserving the suspended parent."""
        from .errors import GameRuleError

        frame = self
        child = frame.deal(card_db, semantics, bindings=bindings)
        while True:
            result = driver(child)
            if result is None:
                if frame.opening.setup.profile is Profile.VANGUARD:
                    return Position.completed_vanguard(child)
                child._assert_invariants()
                return Position(child.state, frame.opening.setup)
            if type(result) is not RestartInstruction or frame.opening.setup.profile is not Profile.COMMANDER:
                raise GameRuleError("Unexpected subgame driver result")
            # No result snapshots, seat overrides or client-provided replacement positions.
            child._assert_invariants()
            frame = frame.restart(
                Position(child.state, frame.opening.setup), stack_id=result.stack_id,
                revision=result.revision, seed=result.seed, reserved=result.reserved,
            )
            child = frame.deal(card_db, semantics, tail=result.tail)

    def deal(self, card_db, semantics=None, *, bindings=None, tail=None):
        """Use the normal draw transactions and mulligan owner on a detached game."""
        from .engine import CommanderEngine

        self._require_active()
        if ((tail is not None and (not callable(tail) or self._restart_instruction is None))
                or self._reserved and tail is None):
            raise ValueError("Expected the resolving restart continuation")
        state = self.opening.state.transaction_snapshot()
        _check(state, self.opening.setup, 0)
        if (state.game_id != self._identity or state.started or state.game_over
                or state.pending_decision is not None
                or {uid: _physical(c) for uid, c in state.cards.items()}
                != {row[0]: row for row in self._manifest}
                or self._digest(state) != self._opening_digest
                or any(c.zone not in {"library", "command"} and c.object_id not in self._reserved
                       for c in state.cards.values())):
            raise ValueError("Stale opening game")
        if self.opening.setup.profile is Profile.VANGUARD:
            from .vanguard import VanguardEngine

            if state.config.format_name != "vanguard" or not bindings or tail is not None:
                raise ValueError("Vanguard requires a matching host and private avatar bindings")
            return VanguardEngine.deal(card_db, state, semantics, plan=self.opening.setup,
                                       bindings=bindings, first=self.opening.setup.first)
        if (self.opening.setup.profile is not Profile.COMMANDER or bindings is not None
                or state.config.format_name.casefold() != "commander"):
            raise ValueError("No opening host for this variant")
        sizes = dict(self.opening.setup.hand_sizes)
        if any(value != state.config.opening_hand_size for value in sizes.values()):
            raise ValueError("Per-seat mulligan hand sizes are unavailable")
        engine = CommanderEngine(card_db, state, semantics)
        short = tuple(seat for seat, player in state.players.items()
                      if len(player.zones["library"]) < sizes[seat])
        if self._restart_instruction is not None or short:
            from .turn_step_owner import TurnStepOwner

            frame = self

            class FrameOpeningTurnOwner(TurnStepOwner):
                def start_first_turn(self):
                    # All mulligans and opening hand actions have completed.
                    if frame._restart_instruction is not None:
                        frame._finish_restart(self._host, tail)
                    # CR 728.3 and CR 730.3: preserve opening draw failures across
                    # mulligan resets until the first upkeep state-based action check.
                    for seat in short:
                        self.state.players[seat].attempted_empty_draw = True
                    super().start_first_turn()

            engine.turn_steps = FrameOpeningTurnOwner(engine)
        engine._deal_opening_hands()
        return engine

    def resume(
        self, end: Position, *, revision: int,
        finish: Callable[[GameState, StackItem, str | None], None],
        release: Callable[[GameState], None],
    ) -> Position:
        """Prepare the resumed parent atomically, with resolution ahead of triggers.

        Both continuations are trusted transaction owners acting on the new
        snapshot. Nothing is published until the caller commits the result.
        """
        if self._suspended is None:
            raise ValueError("A restarted game has no predecessor to resume")
        if self.opening.setup.profile is Profile.VANGUARD and not isinstance(end, Position):
            end = Position.completed_vanguard(end)
        state, setup = end.state, end.setup
        self._verify_child(end, revision)
        initial = self.opening.setup
        if (state.game_id != self._identity or state.game_over is not True
                or type(state.draw) is not bool
                or state.pending_decision is not None
                or (state.winner is None) != state.draw
                or (state.winner is not None and state.winner not in state.players)
                or state.winner is not None and not state.players[state.winner].in_game):
            raise ValueError("Expected this frame's completed game")
        manifest = {row[0]: row for row in self._manifest}
        saved = self._suspended.setup
        zones = {zone.owner: zone for zone in saved.command}
        exposed = tuple(c for zone in setup.command for c in zone.placed)
        for start, final in zip(initial.command, setup.command, strict=True):
            original = zones[start.owner]
            restored = _collect(start, final, exposed)
            returned = tuple(c for c in start.placed if c.kind is not Kind.VANGUARD)
            saved = saved.with_zone(replace(
                original, deck=_shuffle(restored, self._seed, original.owner, "return"),
                placed=original.placed + returned,
            ))
        parent = self._suspended.state.transaction_snapshot()
        for uid in manifest:
            card = state.cards[uid]
            if card.zone == "command" and not card.is_commander:
                continue
            zone = "command" if card.zone == "command" else "library"
            parent.cards[uid] = _fresh(card, zone, parent.turn_order)
            parent.players[card.owner].zones[zone].append(uid)
        for seat in initial.turn_order:
            library = parent.players[seat].zones["library"]
            library.sort(key=lambda uid: parent.cards[uid].ref)
            Random(f"{self._seed}|{seat}|return-library").shuffle(library)
        _check(parent, saved, parent.revision)
        # Resolution is tied to the saved instruction, not a new stack lookup.
        object.__setattr__(self, "_resuming", True)
        try:
            finish(parent, deepcopy(self._instruction), state.winner)
            if parent.game_id != self._suspended.state.game_id or parent.pending_decision is not None or any(
                item.stack_id == self._instruction.stack_id for item in parent.stack
            ):
                raise ValueError("Parent resolution did not finish")
            _check(parent, saved, parent.revision)
            release(parent)
            if parent.game_id != self._suspended.state.game_id or any(
                item.stack_id == self._instruction.stack_id for item in parent.stack
            ):
                raise ValueError("Invalid resumed game")
            _check(parent, saved, parent.revision)
        finally:
            object.__setattr__(self, "_resuming", False)
        object.__setattr__(self, "_nested", None)
        object.__setattr__(self, "_closed", True)
        return Position(parent, saved)
