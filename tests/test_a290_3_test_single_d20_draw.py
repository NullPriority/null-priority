from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.random_selection import roll_fixed_die
from scripts.build_test_database import build_fixture_database


SOURCE = "Generic Storm Reckoner"


class SingleD20DrawTests(InheritedNativeFixture, unittest.TestCase):
    source_name = SOURCE

    expected_power = 3

    casting_mana = {"U": 1, "C": 1}

    haste_provider = None

    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        cls.addClassCleanup(cls.temporary.cleanup)
        path = Path(cls.temporary.name) / "single-d20-draw.sqlite3"
        fixtures = ROOT / "tests" / "fixtures"
        build_fixture_database([
            fixtures / "single-d20-draw-cards.json",
            fixtures / "night-shift-dice-cards.json",
            fixtures / "controller-hand-count-game-size-test-cards.json",
            fixtures / "draw-discard-replacement-cards.json",
            fixtures / "combat-damage-dealer-recipient-control-cards.json",
            fixtures / "source-keyword-choice-cards.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.addClassCleanup(cls.db.close)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("Single d20 draw", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Plains", 37),
        ], [commander])

    @classmethod
    def tearDownClass(cls):
        pass  # addClassCleanup also closes partial setup on failure.

    def roll_events(self, game):
        return tuple(event for event in game.state.events if event.code == "die.roll")

    def delina_attack(self, seed, *, bounce=False, adjustment=False):
        game = self.session(seed)
        if adjustment:
            self.add(game.engine, "Night Shift of the Living Dead", ref="night-shift")
        source = self.add(game.engine, "Delina, Wild Mage")
        original = self.add(game.engine, "Isamaru, Hound of Konda", ref="delina-controlled-legend")
        foreign = self.add(game.engine, "Isamaru, Hound of Konda", seat="B", ref="delina-opposing-legend")
        if bounce:
            self.add(game.engine, "Unsummon", seat="B", zone="hand", ref="delina-target-bounce")
            self.add(game.engine, "Island", seat="B", ref="delina-bounce-mana")
        self.assert_closed(game, source)
        self.prepare(game, mana={})
        self.checkpoint(game)
        self.attack(game, [(source, "D")])
        pending = game.state.pending_decision
        self.assertEqual(("semantic.target", ["A"]), (pending.kind, pending.actors))
        self.assertFalse(self.roll_events(game))
        before = authoritative_state_hash(game.state)
        result = game.act("pilot:A", {"action_id": "choose", "targets": [foreign.ref]})
        self.assertFalse(result.ok, result.summary)
        self.assertEqual(before, authoritative_state_hash(game.state))
        accepted = game.act("pilot:A", {"action_id": "choose", "targets": [original.ref]})
        self.assertTrue(accepted.ok, accepted.summary)
        return game, source, original

    def choose_delina_token_destination(self, game, seat):
        context = game.packet("pilot:A", full=True)["decision"]["ctx"]
        self.assertEqual("choose_fixed_attacking_token_destinations", context["operation"])
        self.assertIn(seat, context["destinations"])
        command = {"action_id": "choose", "attacking": {"attacking:0": seat}}
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:B", command).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        result = game.act("pilot:A", command)
        self.assertTrue(result.ok, result.summary)

    def test_delina_adjusted_results_outside_table_create_no_token_or_repeat(self):
        for face, delta in ((1, -1), (20, 1)):
            with self.subTest(natural=face):
                seed = next(n for n in range(706100, 707100)
                            if roll_fixed_die(20, seed=n, instruction_key="S1|0", seat="A") == face)
                game, _, _ = self.delina_attack(seed, adjustment=True)
                self.assertEqual("S1", game.state.stack[-1].ref)
                self.assertEqual("semantic.choice", self.resolve(game).kind)
                self.assertFalse(self.roll_events(game))
                paid = game.act("pilot:A", {"action_id": "choose", "choice": f"night-shift:die:1:{delta:+d}"})
                self.assertTrue(paid.ok, paid.summary)
                self.assertIsNone(self.resolve(game))
                event, = self.roll_events(game)
                self.assertEqual(face + delta, event.details["result"])
                self.assertFalse(any(card.is_token for card in game.state.cards.values()))
                self.replay(game, load=True)

    def test_delina_repeat_reoffers_unspent_adjustment_after_reload(self):
        game, _, _ = self.delina_attack(706005, adjustment=True)
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        self.assertFalse(self.roll_events(game))
        decline = game.act("pilot:A", {"action_id": "choose", "choice": "decline"})
        self.assertTrue(decline.ok, decline.summary)
        first, = self.roll_events(game)
        self.assertGreaterEqual(first.details["result"], 15)
        self.choose_delina_token_destination(game, "C")
        repeat = game.act("pilot:A", {"action_id": "choose", "choice": "apply"})
        self.assertTrue(repeat.ok, repeat.summary)
        self.assertEqual(1, len(self.roll_events(game)))
        self.assertEqual(["A"], game.state.pending_decision.actors)
        for viewer in "BCD":
            self.assertIsNone(game.packet("pilot:" + viewer, full=True)["decision"])
        game = self.replay(game, load=True)
        second = roll_fixed_die(20, seed=706005, instruction_key=f"{first.details['stack']}|0|roll:2", seat="A")
        delta = -1 if second == 20 else 1
        command = {"action_id": "choose", "choice": f"night-shift:die:1:{delta:+d}"}
        before = authoritative_state_hash(game.state)
        life = game.state.players["A"].life
        self.assertFalse(game.act("pilot:B", command).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        paid = game.act("pilot:A", command)
        self.assertTrue(paid.ok, paid.summary)
        self.assertEqual(life - 1, game.state.players["A"].life)
        self.assertEqual([first.details["result"], second + delta],
                         [event.details["result"] for event in self.roll_events(game)])
        self.choose_delina_token_destination(game, "D")
        self.replay(game, load=True)
