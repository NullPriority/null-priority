from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.attachments import attach_objects
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database


CARD = "Blacksmith's Talent"
GRANTED = {"haste", "double strike"}


class EquippedClassKeywordsTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "equipped-class-keywords.sqlite3"
        build_fixture_database([
            ROOT / "tests/fixtures/bound-effect-program-cards.json",
            ROOT / "tests/fixtures/equipped-class-keywords-cards.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("Class level equipped keywords", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], [commander])

    def test_class_keyword_child_requires_the_exact_native_clause(self):
        record = self.db.lookup(CARD, fuzzy=False)
        for profile in ("traditional", "commander_duel", "commander_review"):
            with self.subTest(profile=profile):
                options = {"capability_registry": self.registry, "capability_profile": profile}
                ir = compile_oracle_card(record, **options)
                self.assertEqual("exact", ir.status, ir.material_residuals)
                child, = (node for node in ir.faces[0].nodes
                          if node.template_id == "class-turn-equipped-creature-keywords-v1")
                query = child.handlers[0]["target"]["predicate"]
                self.assertTrue(query["state_predicate"]["equipped"])
                self.assertIn("permanent.class.fixed_lifecycle", child.capability_dependencies)
                with patch("quorune.native_rules.native.is_class_turn_equipped_creature_keywords_text", return_value=False):
                    self.assertNotEqual("exact", compile_oracle_card(record, **options).status)

    def test_paid_class_levels_and_live_equipment_set_apply_only_during_the_controllers_turn(self):
        game = self.session(32860001)
        source = self.add(game.engine, CARD, zone="hand")
        body = self.add(game.engine, "Grizzly Bears", ref="class-equipped-creature")
        other = self.add(game.engine, "Grizzly Bears", ref="class-unequipped-creature")
        foreign = self.add(game.engine, "Grizzly Bears", seat="B", ref="class-opposing-equipped-creature")
        equipment = self.add(game.engine, "Short Sword", seat="B", ref="class-opposing-equipment")
        attach_objects(game.state.cards, equipment, foreign, source_timestamp=equipment.zone_timestamp,
                       players=game.state.players)
        other.acquired_control_turn_count = -1
        foreign.tapped = True
        self.prepare(game, mana={"C": 7, "R": 3})
        self.assert_closed(game, source)
        self.checkpoint(game)
        self.cast(game, "A", source)
        self.assertIsNone(self.resolve(game))
        sword, = (card for card in game.state.cards.values()
                  if card.is_token and card.printed_name == "Sword" and card.zone == "battlefield")
        self.priority(game, "A")
        ability, = (row for row in game.engine._activated_abilities(sword) if row.sorcery_speed)
        result = game.act("pilot:A", {
            "action_id": f"activate:{sword.ref}:{ability.ability_id}", "targets": [body.ref], "pay": "auto",
        })
        self.assertTrue(result.ok, result.summary)
        self.resolve_top(game)
        self.assertEqual(body.object_id, game.state.cards[sword.object_id].attached_to)
        self.assertFalse(GRANTED.intersection(game.engine._combat_keywords(body)))

        for level in (2, 3):
            self.priority(game, "A")
            ability, = (ability for ability in game.engine._activated_abilities(game.state.cards[source.object_id])
                        if ability.effect_text == f"Level {level}")
            accepted = game.act("pilot:A", {"action_id": f"activate:{source.ref}:{ability.ability_id}"})
            self.assertTrue(accepted.ok, accepted.summary)
            self.resolve_top(game)
            self.assertEqual(level, game.state.cards[source.object_id].class_level)
            self.assertEqual(GRANTED if level == 3 else set(),
                             GRANTED.intersection(game.engine._combat_keywords(body)))

        self.assertFalse(GRANTED.intersection(game.engine._combat_keywords(other)))
        self.assertFalse(GRANTED.intersection(game.engine._combat_keywords(foreign)))
        self.until(game, lambda current: current.state.pending_decision.kind == "semantic.target")
        attachment = game.act("pilot:A", {"action_id": "choose", "targets": [
            {"group": "target_0", "ref": sword.ref},
            {"group": "target_1", "ref": body.ref},
        ]})
        self.assertTrue(attachment.ok, attachment.summary)
        self.resolve_top(game)
        self.attack(game, [(body, "B"), (other, "C")])
        self.until(game, lambda current: current.state.players["B"].life == 34 and current.state.players["C"].life == 38)
        turn = game.state.turn_sequence
        game = self.replay(game, load=True)
        self.until(game, lambda current: current.state.turn_sequence > turn and current.state.active_player == "B")
        self.assertFalse(GRANTED.intersection(game.engine._combat_keywords(game.state.cards[body.object_id])))
        self.assertEqual(body.object_id, game.state.cards[sword.object_id].attached_to)
        self.replay(game, load=True)
