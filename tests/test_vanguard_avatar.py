import unittest
from dataclasses import replace
from unittest.mock import patch

from quorune.engine import CommanderEngine
from quorune.errors import GameRuleError
from quorune.maximum_hand_size import effective_maximum_hand_size
from quorune.model import CardInstance, GameConfig, GameState, PlayerState, TurnEntry
from quorune.variant_setup import Card, Kind, Profile, Seat, VariantSetup
from quorune.vanguard import Avatar, VanguardTable


class EmptyCatalog:
    def by_oracle_id(self, oracle_id):
        return None


def fixture(names="ABC", *, abilities=False):
    seats = tuple(Seat(s, (Card(
        "v" + s, "Avatar " + s, Kind.VANGUARD, True,
        life_modifier=3 if s == "A" else -2, hand_modifier=2 if s == "A" else -1,
    ),), (Card("side" + s, "Secret " + s, Kind.ORDINARY),)) for s in names)
    plan = VariantSetup.resolve(Profile.VANGUARD, seats, 27)
    bindings = tuple(Avatar("v" + s, "oracle-" + s, int(abilities), abilities, abilities)
                     for s in names)
    state = GameState(
        "test-vanguard", GameConfig(format_name="vanguard", seed=27, auto_pass_empty_priority=False),
        {s: PlayerState(s, s) for s in names}, {}, {s: s for s in names},
        {s: [] for s in names}, list(plan.turn_order), None, None,
    )
    for seat in names:
        for n in range(20):
            uid = f"{seat}-{n}"
            state.cards[uid] = CardInstance(uid, uid, "ordinary", f"Private {uid}", seat, seat, "library")
            state.players[seat].zones["library"].append(uid)
    return plan, bindings, state


def open_game(names="ABC", *, abilities=False):
    plan, bindings, state = fixture(names, abilities=abilities)
    return VanguardTable.open_table(plan, bindings, CommanderEngine(EmptyCatalog(), state))


def enter(host, seat, phase, step):
    host.permissions.invalidate_current()
    state = host.state
    state.pending_decision = None
    state.started = True
    state.turn_sequence = 1
    state.current_turn = TurnEntry("T1", seat)
    state.active_player = seat
    state.phase, state.step = phase, step


class VanguardTests(unittest.TestCase):
    def test_placement_precedes_draw_and_stays_public(self):
        original = CommanderEngine.draw
        seen = []

        def observe(host, seat, count=1, **kwargs):
            seen.append((seat, count, kwargs["private"], tuple(host.state.players[s].zones['command'][0] for s in host.seats)))
            return original(host, seat, count, **kwargs)

        for names in ("AB", "ABC"):
            seen.clear()
            with patch.object(CommanderEngine, "draw", observe):
                table = open_game(names)
                host = table.host
            public = table.public_avatars()
            self.assertEqual(len(public), len(names))
            self.assertEqual(seen, [(s, 9 if s == "A" else 6, True, tuple('v' + x for x in host.seats))
                                    for s in host.seats])
            for row in public:
                s = row["owner"]
                self.assertEqual(row, {
                    "owner": s, "controller": s, "name": "Avatar " + s, "ref": "avatar:v" + s,
                    "beside_library": s, "face_up": True, "zone": "command",
                })
                player = host.state.players[s]
                self.assertEqual(player.life, 23 if s == "A" else 18)
                self.assertEqual(len(player.zones["hand"]), 9 if s == "A" else 6)
                self.assertEqual(player.zones["command"], ["v" + s])
                self.assertNotIn("Secret", str(public))
                self.assertNotIn("Private", str(public))
            self.assertEqual(host.state.to_dict(include_ephemeral=False),
                             open_game(names).state.to_dict(include_ephemeral=False))
            for event in host.state.events:
                for seat in names:
                    if "Private " + seat + "-" in event.summary:
                        self.assertFalse((set(names) - {seat}) & set(event.visibility))

    def test_incomplete_or_corrupt_placement_is_atomic(self):
        plan, bindings, state = fixture("AB")
        first, second = plan.command
        with self.assertRaises(ValueError):
            fixture("A")
        original = state.to_dict()
        for invalid in (
            replace(plan, command=(replace(first, placed=()), second)),
            replace(plan, command=(replace(first, placed=first.placed * 2), second)),
            replace(plan, command=(first, replace(second, placed=first.placed))),
            replace(plan, hand_sizes=(("A", 7), ("B", 7))),
            replace(plan, profile=Profile.COMMANDER),
        ):
            with self.assertRaises(ValueError):
                VanguardTable.open_table(invalid, bindings, CommanderEngine(EmptyCatalog(), state))
        for invalid in (bindings[:1], bindings + bindings[:1]):
            with self.assertRaises(ValueError):
                VanguardTable.open_table(plan, invalid, CommanderEngine(EmptyCatalog(), state))
        self.assertEqual(state.to_dict(), original)

    def test_owner_controller_and_zone_survive_rollback(self):
        table = open_game()
        host = table.host
        enter(host, "B", "precombat_main", "main")
        before = host.state.to_dict()
        for key, value in (("owner", "B"), ("controller", "B"), ("face_down", True),
                           ("zone_change_counter", 2)):
            with self.assertRaises(RuntimeError), table.transaction():
                setattr(host.state.cards["vA"], key, value)
            self.assertEqual(host.state.to_dict(), before)
        with self.assertRaises(GameRuleError), table.transaction():
            host.move_card("vA", "hand")
        self.assertEqual(host.state.to_dict(), before)

    def test_cleanup_limit(self):
        table = open_game("AB")
        host = table.host
        self.assertEqual(effective_maximum_hand_size(host, "B"), 6)
        enter(host, "B", "ending", "cleanup")
        host.draw("B", 1, private=True)
        host._enter_step(phase="ending", step="cleanup", active="B")
        decision = host.state.pending_decision
        self.assertEqual(decision.kind, "cleanup.discard")
        self.assertEqual(decision.payload_by_actor["B"]["count"], 1)

    def test_command_activation_payment_and_owner(self):
        table = open_game(abilities=True)
        host = table.host
        enter(host, "B", "precombat_main", "main")
        self.assertEqual(effective_maximum_hand_size(host, "A"), 10)
        self.assertEqual(len(host.state.players["A"].zones["hand"]), 9)
        for seat in ("B", "A"):
            host.state.priority_player = seat
            before = host.state.to_dict()
            with self.assertRaises(GameRuleError):
                table.activate(seat, "avatar:vA")
            self.assertEqual(host.state.to_dict(), before)
        host.state.players["A"].mana_pool["C"] = 1
        table.activate("A", "avatar:vA")
        item, = host.state.stack
        self.assertEqual((item.controller, item.source_object_id, item.semantic_key),
                         ("A", "vA", "builtin:gain-life:1"))
        self.assertEqual(host.state.players["A"].mana_pool.get("C", 0), 0)

    def test_upkeep_draw_uses_ordinary_trigger_stack(self):
        table = open_game(abilities=True)
        host = table.host
        enter(host, "A", "beginning", "upkeep")
        host._log(None, "step.begin", "Upkeep")
        table.enter_upkeep()
        host.permissions.invalidate_current()
        host.state.pending_decision = None
        host.state.priority_player = None
        with self.assertRaises(GameRuleError):
            table.enter_upkeep()
        trigger, = host.state.stack
        self.assertEqual((trigger.source_object_id, trigger.controller, trigger.semantic_key),
                         ("vA", "A", "builtin:draw:1"))
        host._prepare_stack_resolution()
        self.assertEqual(len(host.state.players["A"].zones["hand"]), 10)
        self.assertFalse(host.state.stack)
        self.assertEqual(host.state.players["A"].zones["command"], ["vA"])
