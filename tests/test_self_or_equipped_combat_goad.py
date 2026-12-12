from dataclasses import replace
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
from quorune.rules.combat_recipient_goad import EQUIPMENT_CAPABILITY
from scripts.build_test_database import build_fixture_database


CARD = "Komainu Battle Armor"


class SelfOrEquippedCombatGoadTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "self-or-equipped-combat-goad.sqlite3"
        build_fixture_database([
            ROOT / "tests/fixtures/bound-effect-program-cards.json",
            ROOT / "tests/fixtures/self-or-equipped-combat-goad-cards.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("Self or equipped combat", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], [commander])

    def test_closed_printed_subscription_rejects_an_unrelated_dealer_and_native_omission(self):
        record = self.db.lookup(CARD, fuzzy=False)
        from quorune.rules import combat_recipient_goad

        for profile in ("traditional", "commander_duel", "commander_review"):
            with self.subTest(profile=profile):
                options = {"capability_registry": self.registry, "capability_profile": profile}
                ir = compile_oracle_card(record, **options)
                self.assertEqual("exact", ir.status, ir.material_residuals)
                node, = (node for node in ir.faces[0].nodes if node.event == "damage.dealt")
                self.assertIn(EQUIPMENT_CAPABILITY, node.capability_dependencies)
                self.assertIsNone(node.target_schema)
                changed = replace(record, oracle_text=record.oracle_text.replace("equipped creature deals", "another creature deals"))
                self.assertNotEqual("exact", compile_oracle_card(changed, **options).status)
                with patch.object(combat_recipient_goad, "CombatRecipientGoad",
                                  wraps=combat_recipient_goad.CombatRecipientGoad) as native:
                    native.equipment_binding_condition.return_value = None
                    self.assertNotEqual("exact", compile_oracle_card(record, **options).status)

    def test_normal_self_and_attached_hits_each_goad_only_that_player_after_equipment_leaves(self):
        for equipped in (False, True):
            with self.subTest(equipped=equipped):
                game = self.session(31140015 + int(equipped))
                source = self.add(game.engine, CARD, ref="combat-goad-equipment")
                body = self.add(game.engine, "Grizzly Bears", ref="combat-goad-equipped-creature")
                unrelated = self.add(game.engine, "Grizzly Bears", ref="combat-goad-unrelated-attacker")
                victim = self.add(game.engine, "Grizzly Bears", seat="B", ref="combat-goad-victim-creature")
                other = self.add(game.engine, "Grizzly Bears", seat="C", ref="combat-goad-other-creature")
                remove = self.add(game.engine, "Disenchant", seat="B", zone="hand")
                self.add(game.engine, "Plains", seat="B")
                self.add(game.engine, "Wastes", seat="B")
                victim.tapped = other.tapped = True
                for creature in (source, body, unrelated):
                    creature.acquired_control_turn_count = -1
                self.assert_closed(game, source)
                self.prepare(game, mana={"C": 4})
                self.checkpoint(game)

                if equipped:
                    rows = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
                    attachment, = (row for row in rows if row["id"].startswith(f"activate:{source.ref}:")
                                   and row["id"].endswith("-reconfigure-attach"))
                    attached = game.act("pilot:A", {"action_id": attachment["id"], "targets": [body.ref], "pay": "auto"})
                    self.assertTrue(attached.ok, attached.summary)
                    self.resolve_top(game)
                    self.assertEqual(body.object_id, game.state.cards[source.object_id].attached_to)

                attacker = body if equipped else source
                self.attack(game, [(attacker, "B"), (unrelated, "C")])
                self.until(game, lambda current: self.trigger_count(current, source) > 0)
                trigger, = (item for item in game.state.stack if item.source_object_id == source.object_id)
                self.assertFalse(trigger.targets)
                self.assertEqual("B", trigger.context["target"])
                self.assertEqual(attacker.ref, trigger.context["source"])
                self.assertEqual((36 if equipped else 38, 38),
                                 (game.state.players["B"].life, game.state.players["C"].life))
                self.cast_for(game, "B", remove, [source.ref])
                self.resolve_top(game)
                self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
                game = self.replay(game, load=True)
                self.resolve_top(game)
                self.assertEqual(["A"], [entry.player for entry in game.state.cards[victim.object_id].goaded_by])
                self.assertFalse(game.state.cards[other.object_id].goaded_by)
                self.replay(game, load=True)
