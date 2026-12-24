"""Private CR 902 host for trusted, preloaded ordinary libraries.

Only the explicit ability forms below are represented. No deck admission,
catalog discovery or automatic conversion from a Commander session.
"""
from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass, field, replace

from .abilities import ActivatedAbility
from .command_sources import Ability
from .engine import CommanderEngine
from .errors import GameRuleError
from .model import CardInstance, OwnerControlledCommandCard, StackItem
from .variant_setup import Profile, Seat, VariantSetup


@dataclass(frozen=True, slots=True)
class Avatar:
    """Server-side binding of a physical card to its complete supported text."""

    uid: str
    oracle_id: str
    extra_maximum: int = 0
    upkeep_draw: bool = False
    mana_for_life: bool = False

    def __post_init__(self):
        if (any(type(s) is not str or not s.strip() or s.strip() != s
                for s in (self.uid, self.oracle_id))
                or type(self.extra_maximum) is not int or self.extra_maximum < 0
                or type(self.upkeep_draw) is not bool or type(self.mana_for_life) is not bool):
            raise ValueError("Invalid Vanguard binding")


_LIFE = ActivatedAbility(
    ability_id="avatar-life", line_index=0, oracle_line="{1}: You gain 1 life. Activate only from the command zone.",
    cost_text="{1}", effect_text="You gain 1 life.", zones=("command",),
    mana={"GENERIC": 1}, builtin_semantic_key="builtin:gain-life:1",
)


@dataclass(frozen=True, slots=True)
class VanguardTable:
    """Private setup handoff. The session owner must retain the plan with the game."""

    plan: VariantSetup = field(repr=False)
    bindings: tuple[Avatar, ...] = field(repr=False)
    host: CommanderEngine = field(repr=False)

    @property
    def state(self):
        return self.host.state

    @classmethod
    def open_table(cls, plan: VariantSetup, bindings: tuple[Avatar, ...],
                   host: CommanderEngine, *, first=None) -> VanguardTable:
        initial = host.state
        config = initial.config
        if (plan.profile is not Profile.VANGUARD or config.format_name != "vanguard"
                or type(config.seed) is not int
                or initial.started or initial.game_over or initial.pending_decision
                or initial.stack or initial.current_turn or initial.mulligan_round
                or (initial.phase, initial.step) != ("setup", "mulligan")):
            raise ValueError("Expected fresh seeded Vanguard setup")
        table = cls(plan, bindings, host)
        by_uid, modifiers = table.validate_binding(first=first, opening=True)
        if (any(c.uid in initial.cards for z in plan.command for c in z.placed + z.remaining_sideboard)
                or any(c.zone != "library" or c.is_commander for c in initial.cards.values())):
            raise ValueError("Missing, conflicting or reused avatar")
        state = initial
        with host.transaction():
            if type(state.timestamp_sequence) is not int or state.timestamp_sequence < 0:
                raise ValueError("Invalid timestamp sequence")
            state.config.vanguard_modifiers = modifiers
            state.config.mulligan_bottom_on_keep_version = 1
            refs = {card.ref for card in state.cards.values()}
            # CR 613.7i / 613.7m: allocate start-of-game timestamps in APNAP turn order.
            timestamps = {seat: host._next_zone_timestamp() for seat in plan.turn_order}
            for zone in plan.command:
                seat = zone.owner
                card, = zone.placed
                player = state.players[seat]
                hand = dict(plan.hand_sizes)[seat]
                ref = f"avatar:{card.uid}"
                if (ref in refs or hand < 0 or player.seat != seat or not player.in_game
                        or player.kept_hand or player.mulligans_taken or player.mulligan_penalty
                        or player.mulligan_status != "pending" or len(player.zones["library"]) < hand):
                    raise ValueError("Invalid Vanguard opening seat")
                player.life = dict(plan.life_pools)[(seat,)]
                player.max_hand_size = hand + by_uid[card.uid].extra_maximum
                state.cards[card.uid] = OwnerControlledCommandCard(
                    card.uid, ref, by_uid[card.uid].oracle_id, card.english_name, seat, seat, "command",
                    zone_timestamp=timestamps[seat],
                )
                if by_uid[card.uid].mana_for_life:
                    state.cards[card.uid].annotations["object_characteristics"] = {
                        "activated_abilities": [_LIFE.to_dict()],
                    }
                player.zones["command"].append(card.uid)
            table.public_avatars()
            for seat in plan.turn_order:
                host.draw(seat, dict(plan.hand_sizes)[seat], reason="opening hand", private=True)
            table.public_avatars()
        return table

    def validate_binding(self, *, first=None, opening=False):
        state, plan, config = self.state, self.plan, self.state.config
        seats = tuple(Seat(z.owner, z.placed, z.remaining_sideboard) for z in plan.command)
        expected = VariantSetup.resolve(Profile.VANGUARD, seats, config.seed)
        if not opening or first is not None:
            expected = replace(expected, first=plan.first if not opening else first)
        if (expected != plan or tuple(state.turn_order) != plan.turn_order
                or set(state.players) != set(plan.turn_order) or config.format_name != "vanguard"
                or config.profile != "auto" or config.free_mulligans is not None
                or config.giant_teams is not None or config.archenemy_seat is not None
                or set(state.commander_oracle_ids) != set(state.players)
                or any(state.commander_oracle_ids.values())):
            raise ValueError("Inconsistent Vanguard plan")
        if type(self.bindings) is not tuple or any(type(b) is not Avatar for b in self.bindings):
            raise ValueError("Expected immutable avatar bindings")
        by_uid = {b.uid: b for b in self.bindings}
        modifiers = {z.owner: z.placed[0].life_modifier for z in plan.command}
        if (len(by_uid) != len(self.bindings)
                or set(by_uid) != {z.placed[0].uid for z in plan.command}
                or (config.vanguard_modifiers != modifiers
                    and not (opening and config.vanguard_modifiers is None))
                or (not opening and config.mulligan_bottom_on_keep_version != 1)):
            raise ValueError("Missing or conflicting avatar binding")
        return by_uid, modifiers

    def _avatar(self, seat, ability: Ability = Ability.STATIC):
        zone = next(z for z in self.plan.command if z.owner == seat)
        card, = zone.placed
        source = self.state.cards.get(card.uid)
        binding = next(b for b in self.bindings if b.uid == card.uid)
        placed = zone.source(card.uid)
        if (source is None or source.object_id != card.uid or source.object_kind != "card"
                or placed is None or zone.controller(card.uid) != seat
                or not replace(placed, zone=source.zone, face_down=source.face_down,
                               logical_object_id=source.logical_object_id).permits(ability)
                or source.owner != seat or source.controller != seat or source.face_down
                or source.zone_change_counter or source.is_commander or source.is_token
                or source.oracle_id != binding.oracle_id or source.printed_name != card.english_name
                or source.ref != f"avatar:{card.uid}"
                or self.state.players[seat].zones["command"].count(card.uid) != 1):
            raise GameRuleError("Vanguard must remain face up under its original owner's control")
        expected = {"activated_abilities": [_LIFE.to_dict()]} if binding.mana_for_life else None
        if source.annotations.get("object_characteristics") != expected:
            raise GameRuleError("Vanguard abilities changed")
        return source, binding

    @contextmanager
    def transaction(self):
        """Check command residency on both sides of a private host transition."""
        with self.host.transaction():
            self.public_avatars()
            yield
            self.public_avatars()

    def public_avatars(self):
        """Only command information is public, including placement beside the library."""
        result = []
        for seat in self.plan.turn_order:
            source, _ = self._avatar(seat)
            result.append({"name": source.printed_name, "ref": source.ref, "owner": seat,
                           "controller": seat, "beside_library": seat, "face_up": True,
                           "zone": source.zone})
        return tuple(result)

    def avatar_timestamp(self, seat: str) -> int:
        """Return the CR 613.7i start-of-game timestamp for a seat's vanguard card."""
        source, _ = self._avatar(seat)
        if type(source.zone_timestamp) is not int or source.zone_timestamp < 1:
            raise GameRuleError("Missing vanguard start-of-game timestamp")
        return source.zone_timestamp

    def avatars_in_timestamp_order(self) -> tuple[OwnerControlledCommandCard, ...]:
        """Return active vanguard cards ordered ascending by CR 613.7i timestamp."""
        seen: set[int] = set()
        cards: list[OwnerControlledCommandCard] = []
        for seat in self.plan.turn_order:
            source, _ = self._avatar(seat)
            if type(source.zone_timestamp) is not int or source.zone_timestamp < 1:
                raise GameRuleError("Missing vanguard start-of-game timestamp")
            if source.zone_timestamp in seen:
                raise GameRuleError("Duplicate vanguard timestamp")
            seen.add(source.zone_timestamp)
            cards.append(source)
        cards.sort(key=lambda card: (card.zone_timestamp, card.owner))
        return tuple(cards)

    def activate(self, seat, ref, *, payment=None):
        """Called by a trusted priority owner after the decision has closed."""
        with self.transaction():
            source, binding = self._avatar(seat, Ability.ACTIVATED)
            if (not self.state.started or self.state.game_over or self.state.pending_decision
                    or seat not in self.host.active_seats or not binding.mana_for_life
                    or ref != source.ref or source.controller != seat):
                raise GameRuleError("Unavailable avatar activation")
            response = {"from": "command", "source": ref, "ability": _LIFE.ability_id}
            if payment is not None:
                response["payment"] = payment
            self.host._activate(seat, response)

    def enter_upkeep(self, *, held_triggers=()):
        """Use the ordinary APNAP step owner for a trusted upkeep entry."""
        state = self.state
        with self.transaction():
            active = state.active_player
            if (not state.started or state.game_over or state.pending_decision or state.priority_player
                    or state.current_turn is None or state.current_turn.player != active
                    or active not in self.host.active_seats
                    or (state.phase, state.step) != ("beginning", "upkeep")):
                raise GameRuleError("Expected a pending upkeep entry")
            source, binding = self._avatar(active, Ability.TRIGGERED)
            event = next((e for e in reversed(state.events) if e.code == "step.begin"), None)
            if (event is None or event.turn_sequence != state.turn_sequence
                    or event.active_player != active or (event.phase, event.step) != ("beginning", "upkeep")
                    or source.annotations.get("vanguard_upkeep") == event.event_id):
                raise GameRuleError("Missing or repeated Vanguard upkeep")
            held_triggers = tuple(held_triggers)
            if binding.upkeep_draw and any(
                    item.source_object_id == source.object_id
                    and item.semantic_key == "builtin:draw:1" for item in held_triggers):
                raise GameRuleError("Duplicate held Vanguard upkeep")
            source.annotations["vanguard_upkeep"] = event.event_id
            if binding.upkeep_draw:
                ref = self.host._next_ref("S")
                trigger = StackItem(
                    stack_id=self.host._stable_runtime_id("stack", ref), ref=ref,
                    kind="triggered_ability", controller=active, label=source.printed_name,
                    source_object_id=source.object_id, visibility=list(self.host.seats),
                    semantic_key="builtin:draw:1",
                    context={"event": "step.begin", "phase": "beginning", "step": "upkeep",
                             "player": active, "source_logical_object_id": source.logical_object_id},
                )
                held_triggers = (*held_triggers, trigger)
            CommanderEngine._enter_step(self.host, held_triggers=held_triggers,
                                        phase="beginning", step="upkeep", active=active)


class VanguardEngine(CommanderEngine):
    """Private game owner. A restore requires the original trusted supplement."""

    def __init__(self, card_db, state, semantics=None, *, plan, bindings, opening=False, first=None):
        self.table = None
        super().__init__(card_db, state, semantics)
        if opening:
            with self.transaction():
                self.table = VanguardTable.open_table(plan, bindings, self, first=first)
                self._issue_mulligan_declaration()
        else:
            self.table = VanguardTable(plan, bindings, self)
            self._assert_invariants()
            self.permissions.reissue_pending()

    @classmethod
    def deal(cls, card_db, state, semantics=None, *, plan, bindings, first=None):
        return cls(card_db, state, semantics, plan=plan, bindings=bindings, opening=True, first=first)

    @classmethod
    def load(cls, card_db, path, semantics=None, *, plan, bindings):
        from .model import GameState
        return cls(card_db, GameState.load(path), semantics, plan=plan, bindings=bindings)

    def _assert_invariants(self):
        super()._assert_invariants()
        if self.table is None:
            return
        self.table.validate_binding()
        self.table.public_avatars()
        for seat in self.seats:
            _, binding = self.table._avatar(seat)
            if self.state.players[seat].max_hand_size != self._opening_hand_size(seat) + binding.extra_maximum:
                raise GameRuleError("Vanguard maximum hand size changed")

    def _opening_hand_size(self, seat):
        return dict(self.table.plan.hand_sizes)[seat]

    def _enter_step(self, *, held_triggers=(), phase=None, step=None, active=None):
        if (phase, step) == ("beginning", "upkeep"):
            if active != self.state.active_player:
                raise GameRuleError("Stale Vanguard upkeep")
            return self.table.enter_upkeep(held_triggers=held_triggers)
        return super()._enter_step(held_triggers=held_triggers, phase=phase, step=step, active=active)
