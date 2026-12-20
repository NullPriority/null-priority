"""Private Archenemy turn dispatch. No public admission or record codec.

The supplement owns command-zone membership. Public stack sources are fresh
per exposure, never the private physical IDs or positions in that supplement.
"""
from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field, replace
from enum import Enum

from .engine import CommanderEngine
from .model import CardInstance, OwnerControlledCommandCard, StackItem
from .vanguard import _LIFE
from .trigger_processing import enqueue_trigger_batch
from .command_sources import Ability
from .variant_setup import Profile, VariantSetup, Seat


_ACTIVE_SCHEME_STEP: ContextVar[object | None] = ContextVar("_ACTIVE_SCHEME_STEP", default=None)


def _in_scheme_step(host) -> bool:
    return _ACTIVE_SCHEME_STEP.get() is host


class Function(Enum):
    STATIC = "static"
    MOTION = "motion"
    OTHER_MOTION = "other_motion"
    ACTIVATED = "activated"


@dataclass(frozen=True, slots=True)
class SchemeText:
    """Trusted catalog descriptors. A missing entry is never a vanilla card."""

    ongoing: bool
    abilities: tuple[tuple[Function, str], ...]

    # Explicit closed forms supplied only by the trusted supplement.
    # Descriptive keys alone never grant executable abilities.
    oracle_id: str | None = None
    extra_maximum: int = 0
    life_activation: str | None = None

    def __post_init__(self):
        if type(self.ongoing) is not bool or type(self.abilities) is not tuple:
            raise ValueError("Invalid scheme text")
        keys = set()
        for pair in self.abilities:
            if type(pair) is not tuple or len(pair) != 2:
                raise ValueError("Malformed scheme ability")
            function, key = pair
            if (not isinstance(function, Function) or type(key) is not str
                    or not key.strip() or key in keys):
                raise ValueError("Invalid or duplicate scheme ability")
            keys.add(key)
        if (type(self.extra_maximum) is not int or self.extra_maximum < 0
                or (self.extra_maximum and not any(f is Function.STATIC for f, _ in self.abilities))
                or (self.life_activation is not None and
                    (Function.ACTIVATED, self.life_activation) not in self.abilities)
                or ((self.life_activation is not None or self.extra_maximum)
                    and (type(self.oracle_id) is not str or not self.oracle_id.strip()))):
            raise ValueError("Invalid executable scheme binding")

    def projection(self, face, name):
        if not self.extra_maximum and self.life_activation is None:
            return None
        card = OwnerControlledCommandCard(
            face.source, face.source, self.oracle_id, name,
            face.controller, face.controller, "command",
            zone_timestamp=0 if face.timestamp is None else face.timestamp,
        )
        characteristics = {"type_line": "Scheme"}
        if self.life_activation is not None:
            ability = replace(_LIFE, ability_id=self.life_activation)
            characteristics["activated_abilities"] = [ability.to_dict()]
        card.annotations["object_characteristics"] = characteristics
        return card


@dataclass(frozen=True, slots=True)
class Exposure:
    source: str
    controller: str
    uid: str = field(repr=False)
    timestamp: int | None = None

    def __post_init__(self) -> None:
        if self.timestamp is not None and (type(self.timestamp) is not int or self.timestamp < 1):
            raise ValueError("Invalid scheme timestamp")


@dataclass(frozen=True, slots=True)
class SchemeState:
    plan: VariantSetup
    exposed: tuple[Exposure, ...] = ()
    # A pending trigger retains its source even after abandonment.
    sources: frozenset[str] = frozenset()

    def bottom(self, face: Exposure) -> SchemeState:
        zone = next(z for z in self.plan.command if z.owner == face.controller)
        card = next(c for c in zone.placed if c.uid == face.uid)
        updated = replace(zone, deck=zone.deck + (card,),
                          placed=tuple(c for c in zone.placed if c != card))
        return replace(self, plan=self.plan.with_zone(updated),
                       exposed=tuple(f for f in self.exposed if f != face))


class SchemeEngine(CommanderEngine):
    """Scoped kernel for a resolved supplement and a matching private game.

    Use only from trusted variant preparation. Descriptors identify programs
    for the effect owner. They confer no permissions or semantic trust.
    """

    @staticmethod
    def validate_registration(state, plan: VariantSetup) -> None:
        """Bind the supplement to the pre-draw game in physical seat order."""
        expected = SchemeEngine._opening_policy(state, plan)
        if plan.turn_order != expected.turn_order:
            raise ValueError("Invalid scheme turn order")
        seats = tuple(zone.owner for zone in plan.command)
        if (state._scheme_registration != plan.command
                or set(state.deck_names) != set(seats) or set(state.players) != set(seats)
                or tuple(state.players) != (seats if plan.teams else plan.turn_order)
                or state.current_turn is not None or state.active_player is not None
                or any(state.players[seat].seat != seat
                       or type(state.players[seat].life) is not int
                       or state.players[seat].life != life
                       for group, life in plan.life_pools for seat in group)):
            raise ValueError("Scheme setup disagrees with registered game")

    @staticmethod
    def _opening_policy(state, plan: VariantSetup) -> VariantSetup:
        if (type(plan) is not VariantSetup or plan.profile not in (Profile.ARCHENEMY, Profile.ARCHENEMY_COMMANDER, Profile.RUMBLE)
                or not plan.villains or tuple(state.turn_order) != plan.turn_order
                or set(state.players) != set(plan.turn_order)
                or state.config.format_name != plan.profile.value
                or state.config.archenemy_seat != (None if plan.profile is Profile.RUMBLE else plan.first)):
            raise ValueError("Wrong scheme profile or table")
        if state.config.multiplayer is not None:
            raise ValueError("Unexpected multiplayer options in scheme game")
        owners = tuple(zone.owner for zone in plan.command)
        if (type(plan.profile) is not Profile or len(owners) != len(state.players)
                or set(owners) != set(state.players)
                or any(type(z.deck) is not tuple or z.placed != () for z in plan.command)):
            raise ValueError("Invalid scheme owners or initial roster")
        # Ledger enumerates groups in physical order, but the supplement
        # always lists the villain first. Keep order *within* the coalition.
        from .team import TeamLedger
        ledger = TeamLedger.from_config(state.config, state.players)
        if (set(ledger.opposition_groups(owners)) != set(plan.teams)
                or state.config.vanguard_modifiers is not None):
            raise ValueError("Invalid scheme opening policy")
        # Reuse setup policy for deck limits, coalition, pools and seeded choice.
        # Preserve the supplied shuffle (which can include opponent operations).
        expected = VariantSetup.resolve(
            plan.profile, tuple(Seat(z.owner, z.deck, z.remaining_sideboard) for z in plan.command),
            state.config.seed, archenemy=state.config.archenemy_seat,
        )
        if (plan.villains != expected.villains or plan.teams != expected.teams
                or plan.life_pools != expected.life_pools or plan.hand_sizes != expected.hand_sizes
                or plan.first != expected.first or plan.decision != expected.decision
                or plan.die != expected.die or plan.attraction_piles != expected.attraction_piles
                or any(type(life) is not int for _, life in plan.life_pools)
                or any(type(size) is not int for _, size in plan.hand_sizes)):
            raise ValueError("Invalid scheme opening policy")
        return expected

    def __init__(self, card_db, state, semantics=None, *, plan: VariantSetup,
                 catalog: dict[str, SchemeText]):
        # Detached kernels may model a turn without any registered decks.
        if state.deck_names or state.cards or state._scheme_registration is not None:
            self.validate_registration(state, plan)
        else:
            self._opening_policy(state, plan)
            if plan.teams and tuple(z.owner for z in plan.command) != tuple(state.players):
                raise ValueError("Wrong physical scheme seating")
        cards = [c for zone in plan.command for c in zone.deck]
        ids = {c.uid for c in cards}
        if (len(ids) != len(cards) or ids.intersection(state.cards)
                or any(c.ref in ids or c.object_id in ids for c in state.cards.values())
                or set(catalog) != ids or any(type(v) is not SchemeText for v in catalog.values())):
            raise ValueError("Require complete initial scheme definitions")
        self._owners = {c.uid: z.owner for z in plan.command for c in z.deck}
        self._texts = dict(catalog)
        self.schemes = SchemeState(plan)
        super().__init__(card_db, state, semantics)

    def _assert_invariants(self):
        super()._assert_invariants()
        self._validate_supplement()

    def _validate_supplement(self):
        scheme = self.schemes
        membership = [(card.uid, zone.owner) for zone in scheme.plan.command
                      for card in zone.deck + zone.placed]
        placed = {(c.uid, z.owner) for z in scheme.plan.command for c in z.placed}
        active = {face.source for face in scheme.exposed}
        if (len(membership) != len(self._owners) or dict(membership) != self._owners
                or set(self._owners).intersection(self.state.cards)
                or any(card.ref in self._owners or card.object_id in self._owners
                       for card in self.state.cards.values())
                or len(active) != len(scheme.exposed) or len(placed) != len(active)
                or not active <= scheme.sources
                or placed != {(f.uid, f.controller) for f in scheme.exposed}):
            raise ValueError("Scheme command membership or controller changed")
        projections = set()
        seen_timestamps: set[int] = set()
        for face in scheme.exposed:
            text = self._texts[face.uid]
            self._validate_face(face, Ability.STATIC)
            if face.timestamp is not None:
                if (face.timestamp in seen_timestamps
                        or type(self.state.timestamp_sequence) is not int
                        or face.timestamp > self.state.timestamp_sequence):
                    raise ValueError("Invalid or duplicate scheme timestamp")
                seen_timestamps.add(face.timestamp)
            if text.extra_maximum or text.life_activation is not None:
                projections.add(face.source)
        if scheme.sources.intersection(self.state.cards) != projections:
            raise ValueError("Scheme command membership or controller changed")

    def save(self, path: str) -> None:
        raise ValueError("Scheme supplement has no game-record codec")

    @classmethod
    def load(cls, card_db, path, semantics=None):
        raise ValueError("Scheme supplement has no game-record codec")

    @contextmanager
    def transaction(self):
        saved = self.schemes
        try:
            with super().transaction():
                yield
        except Exception:
            self.schemes = saved
            raise

    def scheme_abilities(self, function: Function):
        """Single dispatch filter for static, event and activation consumers."""
        if not isinstance(function, Function):
            raise ValueError("Unknown scheme ability kind")
        path = {Function.STATIC: Ability.STATIC, Function.ACTIVATED: Ability.ACTIVATED}.get(
            function, Ability.TRIGGERED)
        grants = []
        for face in self.schemes.exposed:
            self._validate_face(face, path)
            grants.extend((face.source, face.controller, key)
                          for kind, key in self._texts[face.uid].abilities if kind is function)
        return tuple(grants)

    def scheme_view(self, viewer=None):
        """Attach current source handles without disclosing deck IDs or retired handles."""
        self._validate_supplement()
        view = self.schemes.plan.view(viewer)
        visible = {face.uid: face.source for face in self.schemes.exposed}
        for public, zone in zip(view["command"], self.schemes.plan.command, strict=True):
            public["sources"] = tuple(visible[c.uid] for c in zone.placed)
        return view

    def _motion_trigger(self, source, controller, key, subject):
        # "This scheme" denotes the exposing source, even when the event
        # concerns another scheme. Reject stale handles before allocating a ref.
        face = self._face(source)
        self._face(subject)
        function = Function.MOTION if subject == source else Function.OTHER_MOTION
        if face.controller != controller or (function, key) not in self._texts[face.uid].abilities:
            raise ValueError("Mismatched scheme trigger")
        ref = self._next_ref("S")
        return StackItem(
            stack_id=self._stable_runtime_id("stack", ref), ref=ref, kind="triggered_ability",
            controller=controller, label=key, semantic_key=key,
            source_object_id=source, visibility=list(self.seats),
            context={"event": "scheme.motion", "subject": subject, "source_zone": "command"},
        )

    def activation_candidate(self, actor, source, key):
        """Read-only discovery before the ordinary costs and priority checks."""
        return (source, actor, key) in self.scheme_abilities(Function.ACTIVATED)

    def _enter_step(self, *, held_triggers=(), phase=None, step=None, active=None):
        # TurnStepOwner callbacks alone carry all three fields. The initial
        # parameterless delegation must not expose an additional scheme.
        if (phase, step) == ("precombat_main", "main"):
            if active is None:
                raise ValueError("A step callback requires phase, step, and active player")
            if getattr(self, "main_action_setup", None) is not None:
                raise ValueError("Conflicting main action setup in SchemeEngine")
            if active in self.schemes.plan.villains and active in self.active_seats:
                if (phase, step, active) != (self.state.phase, self.state.step, self.state.active_player):
                    raise ValueError("Stale scheme phase callback")
                if self.state.pending_decision is not None:
                    raise ValueError("Unfinished decision at scheme step")
                zone = next(z for z in self.schemes.plan.command if z.owner == active)
                if zone.deck:
                    with self.transaction():
                        self._motion(active)
                        token = _ACTIVE_SCHEME_STEP.set(self)
                        try:
                            return super()._enter_step(held_triggers=held_triggers, phase=phase,
                                                       step=step, active=active)
                        finally:
                            _ACTIVE_SCHEME_STEP.reset(token)
            token = _ACTIVE_SCHEME_STEP.set(self)
            try:
                return super()._enter_step(held_triggers=held_triggers, phase=phase,
                                           step=step, active=active)
            finally:
                _ACTIVE_SCHEME_STEP.reset(token)
        return super()._enter_step(held_triggers=held_triggers, phase=phase, step=step, active=active)

    def _validate_face(self, face: Exposure, path: Ability) -> None:
        zone = next((z for z in self.schemes.plan.command if z.owner == face.controller), None)
        source = zone.source(face.uid) if zone is not None else None
        if (face.source not in self.schemes.sources or self._owners.get(face.uid) != face.controller
                or source is None or zone.controller(face.uid) != face.controller
                or not source.permits(path)):
            raise ValueError("Unavailable scheme command source")

        text = self._texts[face.uid]
        if text.extra_maximum or text.life_activation is not None:
            card = self.state.cards.get(face.source)
            name = next(c.english_name for z in self.schemes.plan.command for c in z.placed if c.uid == face.uid)
            expected = text.projection(face, name)
            if (card is None or card.object_kind != "card" or card.is_commander or card.is_token
                    or self.state.players[face.controller].zones["command"].count(face.source) != 1
                    or card.zone != "command" or card.face_down or card.zone_change_counter
                    or card.owner != face.controller or card.controller != face.controller
                    or card.object_id != face.source or card.ref != face.source
                    or card.oracle_id != text.oracle_id or card.printed_name != name
                    or card.zone_timestamp != (0 if face.timestamp is None else face.timestamp)
                    or card.annotations.get("object_characteristics") !=
                    expected.annotations.get("object_characteristics")):
                raise ValueError("Scheme projection changed")

    def _scheme_hand_adjustment(self, seat):
        total = 0
        for face in self.schemes.exposed:
            if face.controller == seat:
                self._validate_face(face, Ability.STATIC)
                total += self._texts[face.uid].extra_maximum
        return total

    def _scheme_command_bound(self, card, path=Ability.STATIC):
        if card.object_id not in self.schemes.sources:
            return False
        face = self._face(card.object_id, path)
        if self.state.cards.get(face.source) is not card:
            raise ValueError("Detached scheme projection")
        return True

    def _cast(self, seat, response, **options):
        from .errors import GameRuleError
        ref = str(response.get("card") or response.get("id") or "")
        if ref in self.schemes.sources:
            raise GameRuleError("Cannot cast a scheme")
        return super()._cast(seat, response, **options)

    def _stack_source_ref(self, item):
        # A retired exposure must never fall through to the stack object's
        # own ref or a new projection of the same printed scheme.
        source = item.source_object_id
        if source in self.schemes.sources:
            if not any(face.source == source for face in self.schemes.exposed):
                return None
            return self._face(source).source
        return super()._stack_source_ref(item)

    def card_record(self, value):
        card = value if isinstance(value, CardInstance) else self.state.cards[value]
        if card.object_id in self.schemes.sources and card.zone == "command":
            return None
        return super().card_record(value)

    def _activated_abilities(self, card):
        self._scheme_command_bound(card, Ability.ACTIVATED)
        return super()._activated_abilities(card)

    def _face(self, source: str, path: Ability = Ability.TRIGGERED) -> Exposure:
        if type(source) is str and sum(f.source == source for f in self.schemes.exposed) == 1:
            for face in self.schemes.exposed:
                if face.source == source:
                    self._validate_face(face, path)
                    return face
        raise ValueError("Expected a face-up scheme source")

    def set_scheme_in_motion(self, actor, *, source: str | None = None):
        """Resolve top-card or explicit face-up motion (701.32b)."""
        if self.state.pending_decision is not None:
            raise ValueError("Unfinished decision at motion")
        if actor not in self.active_seats or actor not in self.schemes.plan.villains:
            raise ValueError("Expected an active archenemy")
        with self.transaction():
            if source is None:
                self._motion(actor)
            else:
                face = self._face(source)
                if face.controller != actor:
                    raise ValueError("Wrong scheme controller")
                self._dispatch_motion(face.source)

    def _motion(self, actor):
        current = self.schemes
        plan, card = current.plan.set_top_scheme_in_motion(actor)
        owner = next(z for z in plan.command if z.owner == actor).controller(card.uid)
        if owner != actor:
            raise ValueError("Invalid scheme controller")
        source = self._stable_runtime_id("scheme", self._next_ref("SC"))
        if source in current.sources or source in self.state.cards or source in self._owners:
            raise ValueError("Scheme identity collision")
        timestamp = self._next_zone_timestamp()
        if type(timestamp) is not int or timestamp < 1:
            raise ValueError("Invalid scheme timestamp")
        face = Exposure(source, owner, card.uid, timestamp=timestamp)
        self.schemes = SchemeState(plan, current.exposed + (face,), current.sources | {source})
        text = self._texts[card.uid]
        projection = text.projection(face, card.english_name)
        if projection is not None:
            if any(c.ref == source for c in self.state.cards.values()):
                raise ValueError("Scheme ref collision")
            self.state.cards[source] = projection
            player = self.state.players[owner]
            player.zones["command"].append(source)
        self._dispatch_motion(source)

    def scheme_timestamp(self, source: str) -> int:
        """Return the CR 613.7h timestamp of a face-up scheme exposure."""
        face = self._face(source, Ability.STATIC)
        if type(face.timestamp) is not int or face.timestamp < 1:
            raise ValueError("Missing scheme timestamp")
        return face.timestamp

    def exposed_in_timestamp_order(self) -> tuple[Exposure, ...]:
        """Return active face-up scheme exposures ordered ascending by CR 613.7h timestamp."""
        seen: set[int] = set()
        validated: list[Exposure] = []
        for face in self.schemes.exposed:
            self._validate_face(face, Ability.STATIC)
            if type(face.timestamp) is not int or face.timestamp < 1:
                raise ValueError("Missing scheme timestamp")
            if face.timestamp in seen:
                raise ValueError("Duplicate scheme timestamp")
            seen.add(face.timestamp)
            validated.append(face)
        validated.sort(key=lambda face: (face.timestamp, face.source))
        return tuple(validated)

    def _activate(self, seat, response):
        source = response.get("source")
        if isinstance(source, str) and source in self.schemes.sources:
            face = self._face(source)
            key = response.get("ability")
            if (not self.activation_candidate(seat, source, key)
                    or self._texts[face.uid].life_activation != key):
                raise ValueError("Unavailable scheme activation")
        return super()._activate(seat, response)

    def _bottom(self, face):
        text = self._texts[face.uid]
        if text.extra_maximum or text.life_activation is not None:
            player = self.state.players[face.controller]
            player.zones["command"].remove(face.source)
            del self.state.cards[face.source]
        self.schemes = self.schemes.bottom(face)

    def _dispatch_motion(self, source: str) -> None:
        # The action never goes on the stack. Only actual motion text can
        # create an occurrence. Other face-up motion text is not retriggered.
        triggers = []
        for function in (Function.MOTION, Function.OTHER_MOTION):
            for ref, controller, key in self.scheme_abilities(function):
                if (ref == source) == (function is Function.MOTION):
                    triggers.append(self._motion_trigger(ref, controller, key, source))
        enqueue_trigger_batch(self, triggers)

    def abandon_scheme(self, source):
        """Effect instruction, never a player action."""
        face = self._face(source)
        if not self._texts[face.uid].ongoing:
            raise ValueError("Expected a face-up ongoing scheme")
        with self.transaction():
            self._bottom(face)

    def _returns(self):
        known = self.schemes.sources
        if (self.state.game_over or self.state.pending_decision is not None
                or any(item.source_object_id in known
                       for batch in self.state.pending_trigger_batches for item in batch.items)
                or any(item.source_object_id in known and "triggered" in item.kind.casefold()
                       for item in self.state.stack)):
            return {}
        groups = {}
        for face in self.schemes.exposed:
            if not self._texts[face.uid].ongoing:
                groups.setdefault(face.controller, []).append(face.source)
        if len(groups) < 2:
            return groups
        # Simultaneous private ordering choices follow APNAP, independently
        # of the order in which the different players exposed their schemes.
        ordered = {seat: groups[seat] for seat in self.apnap_order() if seat in groups}
        if len(ordered) != len(groups):
            raise ValueError("Unavailable scheme owner")
        return ordered

    def _grant_priority(self, seat):
        previous = getattr(self, "_scheme_priority", None)
        self._scheme_priority = seat
        try:
            return super()._grant_priority(seat)
        finally:
            self._scheme_priority = previous

    def _bottom_groups(self, groups, orders, priority):
        for owner, sources in groups.items():
            if len(sources) > 1 and owner not in orders:
                if owner not in self.active_seats:
                    raise ValueError("Unavailable scheme owner")
                names = {c.uid: c.english_name for z in self.schemes.plan.command for c in z.placed}
                objects = [
                    {"id": source, "name": f"{index}. {names[self._face(source).uid]}"}
                    for index, source in enumerate(sources, 1)
                ]
                self.permissions.issue(
                    kind="scheme.bottom", role="pilot", actors=[owner], allowed_actions=["order"],
                    payload_by_actor={owner: {"sources": sources.copy(), "objects": objects,
                                              "instruction": "Order from nearest the top to bottom."}},
                    continuation={"groups": groups, "orders": orders, "priority": priority},
                )
                return True
        for owner, sources in groups.items():
            for source in orders.get(owner, sources):
                self._bottom(self._face(source))
        return False

    def _dispatch_completed_decision(self, decision):
        if decision.kind != "scheme.bottom":
            return super()._dispatch_completed_decision(decision)
        owner, = decision.actors
        data = decision.continuation
        groups = self._returns()
        order = decision.responses[owner].get("order")
        if (groups != data["groups"] or owner not in groups or type(order) is not list
                or any(type(ref) is not str for ref in order)
                or sorted(order) != sorted(groups[owner])):
            raise ValueError("Expected an exact order of current face-up schemes")
        orders = {**data["orders"], owner: order.copy()}
        if any(seat not in groups or type(values) is not list
               or any(type(ref) is not str for ref in values)
               or sorted(values) != sorted(groups[seat]) for seat, values in orders.items()):
            raise ValueError("Stale scheme bottom order")
        if not self._bottom_groups(groups, orders, data["priority"]):
            self._grant_priority(data["priority"])

    def _stabilize(self, *, priority_check=None):
        if self.state.pending_decision is not None:
            return True
        with self.transaction():
            while True:
                groups = self._returns()
                priority = (getattr(self, "_scheme_priority", None)
                            or self.state.post_resolution_priority_seat or self.state.active_player)
                if groups and self._bottom_groups(groups, {}, priority):
                    return True
                if super()._stabilize(priority_check=priority_check):
                    return True
                if not self._returns():
                    return False
