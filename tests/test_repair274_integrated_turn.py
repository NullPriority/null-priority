import json
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from quorune.model import GameState, GameConfig
from quorune.rules.influence_snapshot import influence_snapshot, in_scope
from quorune.rules.next_turn_attack_restrictions import attack_declaration_targets
from quorune.rules.variant_spec import VariantSpec, Attack, Variant
from quorune.turn_step_owner import TurnStepOwner
from tests.test_next_turn_duration import TurnBoundaryHost


class RuntimeRange(TestCase):
    def start(self, attack=Attack.LEFT):
        host = TurnBoundaryHost()
        host.state.config.multiplayer = VariantSpec.resolve(
            Variant.FREE_FOR_ALL, tuple("ABCD"), attack=attack, radius=1, radii=(1, 0, 2, 1))
        self.advance(host)
        return host

    def advance(self, host):
        owner = TurnStepOwner(host)
        with patch.object(owner, "enter_step"):
            owner.begin_turn(owner.select_next_turn())

    def test_freeze(self):
        host = self.start()
        ring = influence_snapshot(host.state)
        self.assertEqual(ring.scope("B"), ("B",))
        self.assertFalse(ring.reaches("A", "C"))
        self.assertTrue(ring.reaches("C", "A"))
        battle = SimpleNamespace(controller="C", battle_protector="D", types=("battle",))
        self.assertTrue(in_scope(battle, ring.scope("A")))
        battle.types = ("creature",)
        self.assertFalse(in_scope(battle, ring.scope("A")))
        host.state.players["B"].in_game = False
        raw = json.loads(json.dumps(host.state.to_dict()))
        host.state = GameState.from_dict(raw)
        self.assertEqual(influence_snapshot(host.state), ring)
        self.assertEqual(attack_declaration_targets(host, "A", [], []), [])
        self.advance(host)
        self.assertEqual(influence_snapshot(host.state).radii, (1, 2, 1))
        self.assertEqual(attack_declaration_targets(host, "A", [], []), ["C"])

    def test_direction(self):
        for mode, seat in ((Attack.LEFT, "B"), (Attack.RIGHT, "D")):
            host = self.start(mode)
            walkers = [{"id": "w" + s, "controller": s} for s in "BCD"]
            battles = [{"id": "b" + s, "controller": s, "protector": s} for s in "BCD"]
            self.assertEqual(attack_declaration_targets(host, "A", walkers, battles),
                             [seat, "w" + seat, "b" + seat])
            self.assertEqual(attack_declaration_targets(host, "B", walkers, battles), [])

    def test_replay(self):
        old = TurnBoundaryHost().state.to_dict()
        self.assertNotIn("multiplayer", old["config"])
        self.assertNotIn("influence_seats", old)
        self.assertIsNone(GameState.from_dict(old).influence_snapshot)
        raw = self.start().state.to_dict()
        for seats in (None, list("ABC"), list("ACBD"), list("ABBD")):
            with self.assertRaises(ValueError):
                GameState.from_dict(dict(raw, influence_seats=seats))
        del raw["influence_seats"]
        with self.assertRaises(ValueError):
            GameState.from_dict(raw)
        raw["config"]["multiplayer"]["radii"][0] = True
        with self.assertRaises(ValueError):
            GameConfig.from_dict(raw["config"])
