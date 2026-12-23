"""Public choices and simultaneous effects."""

import scenario_protocol_fixture as scenario
import tempfile
import unittest
from pathlib import Path
from common import ROOT
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.engine import TURN_STEPS
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database
import test_spree_mode_costs as spree


class TypeRestrictedUntapTests(unittest.TestCase):
    register_fixture_cards_on_add = True
    session = spree.SpreeModeCostRuntimeTests.session
    add = spree.SpreeModeCostRuntimeTests.add
    checkpoint = spree.SpreeModeCostRuntimeTests.checkpoint
    replay = spree.SpreeModeCostRuntimeTests.replay
    assert_closed = spree.SpreeModeCostRuntimeTests.assert_closed
    reject = spree.SpreeModeCostRuntimeTests.reject
    prepare = spree.SpreeModeCostRuntimeTests.prepare
    resolve = spree.SpreeModeCostRuntimeTests.resolve
    cast = spree.TieredModeCostNativeTests.cast

    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        path = Path(cls.temp.name) / "untap-limits.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures" / name for name in (
            "bound-effect-program-cards.json", "untap-selection-limit-cards.json", "type-restricted-untaps.json",
        )], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Untap limits", [
            DeckEntry("Generic Bound Commander", 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], ["Generic Bound Commander"])

    @classmethod
    def tearDownClass(cls):
        cls.db.close()
        cls.temp.cleanup()

    def enter(self, session, active="A"):
        engine = session.engine
        engine.permissions.invalidate_current()
        engine.state.pending_decision = None
        engine.state.priority_player = None
        engine.state.priority_passes = []
        engine.state.active_player = active
        engine.state.phase_index = TURN_STEPS.index(("beginning", "untap"))
        engine._enter_step()

    def test_choose_type_before_other_limits(self):
        game = self.session(5024401)
        source = self.add(game.engine, "Storage Matrix", seat="C")
        self.assert_closed(game, source)
        self.add(game.engine, "Winter Orb", seat="B")
        land = self.add(game.engine, "Generic Bound Plains")
        both = self.add(game.engine, "Generic Limit Animated Land")
        body = self.add(game.engine, "Generic Bound Body")
        land.tapped = both.tapped = body.tapped = True
        self.enter(game)
        self.reject(game, "choose", choices={"type_0": "enchantment"})
        self.checkpoint(game)
        game = self.replay(game, load=True)
        result = game.act("pilot:A", {"action_id": "choose", "choices": {"type_0": "land"}})
        self.assertTrue(result.ok, result.summary)
        self.reject(game, "choose", choices={"refs": [land.ref, both.ref]})
        result = game.act("pilot:A", {"action_id": "choose", "choices": {"refs": [both.ref]}})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual([True, False, True], [game.state.cards[c.object_id].tapped for c in (land, both, body)])
        self.replay(game, load=True)

    def test_one_random_survivor(self):
        game = self.session(5024402)
        spell = self.add(game.engine, "Last One Standing", zone="hand")
        self.assert_closed(game, spell)
        bodies = [self.add(game.engine, "Generic Bound Body", seat=s, ref="body-"+s) for s in "ABC"]
        scenario.prepare_checkpoint(self, game, mana={"R": 1, "B": 1, "C": 1})
        self.cast(game, spell)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(1, sum(c.zone == "battlefield" for c in bodies))
        self.replay(game, load=True)

    def test_mana_all_players_and_transform(self):
        game = self.session(5024403)
        source = self.add(game.engine, "Cryptolith Fragment // Aurora of Emrakul")
        self.assert_closed(game, source)
        for player in game.state.players.values():
            player.life = 11
        scenario.prepare_checkpoint(self, game, mana={})
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        offer = next((row for row in actions if row["id"].startswith("activate:" + source.ref + ":")), None)
        self.assertIsNotNone(offer, [row["id"] for row in actions])
        result = game.act("pilot:A", {"action_id": offer["id"], "mana_choice": "R"})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual([10]*4, [p.life for p in game.state.players.values()])
        self.assertTrue(source.tapped)
        self.assertEqual(1, game.state.players["A"].mana_pool["R"])
        self.replay(game, load=True)
        self.enter(game)
        game.engine.pump()
        self.assertEqual(1, len(game.state.stack))
        self.checkpoint(game)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(1, source.transform_count)
        self.replay(game, load=True)

    def test_active_creature_tap_damage_and_prevention(self):
        game = self.session(5024404)
        spell = self.add(game.engine, "Delirium", zone="hand")
        self.assert_closed(game, spell)
        body = self.add(game.engine, "Generic Bound Body", seat="B", ref="active-body")
        other = self.add(game.engine, "Generic Bound Body", seat="C", ref="other-body")
        body.tapped = True
        self.prepare(game, mana={"B": 1, "R": 1, "C": 1})
        self.reject(game, "cast:"+spell.ref, targets=[body.ref])
        self.prepare(game, active="B")
        self.reject(game, "cast:"+spell.ref, targets=[other.ref])
        life = game.state.players["B"].life
        power = int(game.engine._effective_card_data(body)["power"])
        self.checkpoint(game)
        self.cast(game, spell, targets=[body.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual(life-power, game.state.players["B"].life)
        self.assertEqual(2, len(game.state.damage_prevention_shields))
        self.replay(game, load=True)

    def test_upkeep_player_pays_per_creature(self):
        game = self.session(5024405)
        source = self.add(game.engine, "Mudslide", seat="C")
        self.assert_closed(game, source)
        # Reverse insertion order so checkpoint key sorting exercises choice projection order.
        bodies = [self.add(game.engine, "Generic Bound Body", ref=f"paid-{i}") for i in (3, 2, 1)]
        lands = [self.add(game.engine, "Generic Bound Plains", ref=f"mana-{i}") for i in (4, 3, 2, 1)]
        for body in bodies:
            body.tapped = True
        self.prepare(game)
        self.enter(game)
        game.engine.pump()
        self.assertTrue(all(body.tapped for body in bodies))
        self.checkpoint(game)
        choice = self.resolve(game)
        self.assertEqual(["A"], choice.actors)
        self.reject(game, "choose", objects=[body.ref for body in bodies])
        result = game.act("pilot:A", {"action_id": "choose", "objects": [body.ref for body in bodies[:2]]})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual([False, False, True], [game.state.cards[c.object_id].tapped for c in bodies])
        self.assertTrue(all(game.state.cards[c.object_id].tapped for c in lands))
        self.replay(game, load=True)

    def test_edge_tapped_source_is_inactive_before_untaps(self):
        game = self.session(5024406)
        source = self.add(game.engine, "Storage Matrix")
        land = self.add(game.engine, "Generic Bound Plains")
        body = self.add(game.engine, "Generic Bound Body")
        source.tapped = land.tapped = body.tapped = True
        self.enter(game)
        self.assertEqual("upkeep", game.state.step)
        self.assertTrue(all(not c.tapped for c in (source, land, body)))

    def test_edge_life_threshold_rechecked_at_resolution(self):
        game = self.session(5024407)
        source = self.add(game.engine, "Cryptolith Fragment // Aurora of Emrakul")
        for player in game.state.players.values():
            player.life = 10
        self.prepare(game)
        self.enter(game)
        game.engine.pump()
        self.assertEqual(1, len(game.state.stack))
        game.state.players["D"].life = 11
        self.checkpoint(game)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(0, source.transform_count)
        self.replay(game, load=True)
        self.enter(game)
        game.engine.pump()
        self.assertFalse(game.state.stack)

    def test_edge_empty_random_set_is_legal(self):
        game = self.session(5024408)
        spell = self.add(game.engine, "Last One Standing", zone="hand")
        scenario.prepare_checkpoint(self, game, mana={"R": 1, "B": 1, "C": 1})
        self.cast(game, spell)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("graveyard", game.state.cards[spell.object_id].zone)
        self.replay(game, load=True)
