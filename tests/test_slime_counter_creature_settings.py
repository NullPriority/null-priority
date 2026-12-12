from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.node_capability_shapes import fixed_counter_placement_target_set_node_capabilities
from scripts.build_test_database import build_fixture_database


CARD = "Sludge Monster"


class SlimeCounterCreatureSettingsTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "slime-counter-creature-settings.sqlite3"
        build_fixture_database([
            ROOT / "tests/fixtures/bound-effect-program-cards.json",
            ROOT / "tests/fixtures/slime-counter-creature-settings-cards.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("Non-Horrors with slime counters", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], [commander])

    def test_printed_slime_producer_and_non_horror_ability_loss_need_their_native_bindings(self):
        record = self.db.lookup(CARD, fuzzy=False)
        for profile in ("traditional", "commander_duel", "commander_review"):
            with self.subTest(profile=profile):
                options = {"capability_registry": self.registry, "capability_profile": profile}
                ir = compile_oracle_card(record, **options)
                self.assertEqual("exact", ir.status, ir.material_residuals)
                trigger, = (node for node in ir.faces[0].nodes if node.kind == "triggered_ability")
                self.assertEqual(1, trigger.target_schema["up_to"])
                self.assertTrue(trigger.target_schema["source_exclusion"])
                changed = {**trigger.effects[0], "amount": 2}
                self.assertEqual((), fixed_counter_placement_target_set_node_capabilities(
                    effects=(changed,), target_schema=trigger.target_schema, mechanic_ids=trigger.mechanics,
                ))
                setting, = (node for node in ir.faces[0].nodes if node.event == "characteristics.evaluate")
                predicate = setting.handlers[0]["target"]["predicate"]
                self.assertEqual(["horror"], predicate["excluded_subtypes"])
                self.assertEqual("slime", predicate["state_predicate"]["counter_name"])
                for method in ("is_slime_counter_creature_settings_text", "is_slime_counter_entry_attack_text"):
                    with patch(f"quorune.native_rules.native.{method}", return_value=False):
                        self.assertNotEqual("exact", compile_oracle_card(record, **options).status)

    def test_real_entry_and_attack_apply_slime_but_only_non_horror_settings_follow_the_source(self):
        game = self.session(34650009)
        monster = self.add(game.engine, CARD, zone="hand")
        spider = self.add(game.engine, "Giant Spider", seat="B", ref="sludge-non-horror")
        horror = self.add(game.engine, "Phyrexian Gargantua", seat="C", ref="sludge-horror")
        bounce = self.add(game.engine, "Unsummon", seat="B", zone="hand")
        self.add(game.engine, "Island", seat="B")
        self.add(game.engine, "Fervor")
        self.assert_closed(game, monster)
        self.prepare(game, mana={"C": 3, "U": 2})
        self.checkpoint(game)

        self.cast(game, "A", monster)
        self.until(game, lambda current: getattr(current.state.pending_decision, "kind", None) == "semantic.target")
        self.assertFalse(game.act("pilot:A", {"action_id": "choose", "targets": [monster.ref]}).ok)
        self.target(game, "A", [spider.ref])
        self.resolve_top(game)
        self.assertEqual(1, game.state.cards[spider.object_id].counters["slime"])
        self.assertEqual(2, game.engine._numeric_stat(spider.object_id, "toughness"))
        self.assertNotIn("reach", game.engine._combat_keywords(game.state.cards[spider.object_id]))

        self.attack(game, [(monster, "D")])
        self.target(game, "A", [horror.ref])
        game = self.replay(game, load=True)
        self.resolve_top(game)
        self.assertEqual(1, game.state.cards[horror.object_id].counters["slime"])
        self.assertEqual(4, game.engine._numeric_stat(horror.object_id, "toughness"))

        self.cast_for(game, "B", bounce, [monster.ref])
        self.resolve_top(game)
        self.assertEqual("hand", game.state.cards[monster.object_id].zone)
        self.assertEqual(1, game.state.cards[spider.object_id].counters["slime"])
        self.assertEqual(4, game.engine._numeric_stat(spider.object_id, "toughness"))
        self.assertIn("reach", game.engine._combat_keywords(game.state.cards[spider.object_id]))
        self.replay(game, load=True)


    def test_real_entry_can_choose_no_creatures(self):
        game = self.session(34650010)
        monster = self.add(game.engine, CARD, zone="hand")
        spider = self.add(game.engine, "Giant Spider", seat="B", ref="sludge-optional-target")
        self.prepare(game, mana={"C": 3, "U": 2})
        self.checkpoint(game)

        self.cast(game, "A", monster)
        self.target(game, "A", [])
        self.settle(game)
        self.assertEqual("battlefield", game.state.cards[monster.object_id].zone)
        self.assertEqual(0, game.state.cards[spider.object_id].counters.get("slime", 0))
        self.replay(game, load=True)
