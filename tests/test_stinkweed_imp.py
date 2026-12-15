"""Positive committed combat damage destroys its original creature recipient."""

import json
import unittest
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture

from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.damage_permanent_recipients import (
    DAMAGED_CREATURE_DESTROY_CAPABILITY, DAMAGED_CREATURE_DESTROY_TEMPLATE, damaged_creature_destroy_effect,
)
from scripts.build_test_database import build_fixture_database


IMP = "Stinkweed Imp"


class StinkweedImpTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        support = {
            "bound-effect-program-cards.json": {"Generic Bound Plains"},
            "source-attack-alone-cards.json": {"Isamaru, Hound of Konda"},
        }
        files = [ROOT / "tests" / "fixtures" / "stinkweed-imp-cards.json"]
        for filename, names in support.items():
            document = json.loads((ROOT / "tests" / "fixtures" / filename).read_bytes())
            document["cards"] = [card for card in document["cards"] if card["name"] in names]
            assert names == {card["name"] for card in document["cards"]}
            ids = {card["oracle_id"] for card in document["cards"]}
            document["rulings"] = [row for row in document.get("rulings", ()) if row["oracle_id"] in ids]
            file = folder / filename
            file.write_text(json.dumps(document), encoding="utf-8")
            files.append(file)
        path = folder / "stinkweed-imp.sqlite3"
        build_fixture_database(files, path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(IMP, [
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"),
            DeckEntry("Generic Bound Plains", 30),
        ], ["Isamaru, Hound of Konda"])

    def test_stinkweed_imp_destroys_only_the_original_combat_recipient_after_its_own_death(self):
        for blink in (False, True):
            with self.subTest(blink=blink):
                game = self.session(311647 + int(blink))
                imp = self.add(game.engine, IMP, ref="imp-attacker")
                imp.acquired_control_turn_count = -1
                blocker = self.add(game.engine, "Giant Spider", seat="B", ref="imp-recipient")
                decoy = self.add(game.engine, "Giant Spider", seat="C", ref="imp-other-creature")
                original_incarnation = blocker.logical_object_id
                answer = self.add(game.engine, "Cloudshift", seat="B", zone="hand", ref="imp-answer")
                plains = self.add(game.engine, "Plains", seat="B", ref="imp-white-mana")
                self.assert_closed(game, imp)
                self.prepare(game, mana={})
                self.checkpoint(game)
                self.attack(game, [(imp, "B")])
                self.until(game, lambda state: state.state.pending_decision is not None
                           and state.state.pending_decision.kind == "combat.blockers")
                result = game.act("pilot:B", {"action_id": "block", "blocks": {blocker.ref: [imp.ref]}})
                self.assertTrue(result.ok, result.summary)
                self.until(game, lambda state: self.trigger_count(state, imp) == 1)
                ability = game.state.stack[-1]
                self.assertEqual([], ability.targets)
                self.assertEqual("graveyard", game.state.cards[imp.object_id].zone)
                self.assertEqual("battlefield", game.state.cards[blocker.object_id].zone)
                if blink:
                    self.priority(game, "B")
                    rows = game.packet("pilot:B", full=True)["decision"]["ctx"]["legal"]["actions"]
                    mana, = (row for row in rows if plains.ref in row["id"] and row.get("mana_ability"))
                    result = game.act("pilot:B", {"action_id": mana["id"], "pay": "auto"})
                    self.assertTrue(result.ok, result.summary)
                    self.cast_for(game, "B", answer, [blocker.ref])
                    self.resolve_top(game)
                    self.assertNotEqual(original_incarnation, game.state.cards[blocker.object_id].logical_object_id)
                game = self.replay(game, load=True)
                self.assertIsNone(self.resolve(game))
                self.assertEqual("battlefield" if blink else "graveyard", game.state.cards[blocker.object_id].zone)
                self.assertEqual("battlefield", game.state.cards[decoy.object_id].zone)
                self.replay(game, load=True)

    def test_stinkweed_imp_rejects_noncombat_and_other_recipient_mutations(self):
        row = self.db.lookup(IMP, fuzzy=False)

        def compile_card(record):
            return compile_oracle_card(record, capability_registry=self.registry, capability_profile="commander_review")

        ir = compile_card(row)
        self.assertEqual("exact", ir.status)
        trigger, = (node for node in ir.faces[0].nodes if node.event == "damage.dealt")
        self.assertIn(DAMAGED_CREATURE_DESTROY_CAPABILITY, trigger.capability_dependencies)
        self.assertIsNone(trigger.target_schema)
        self.assertEqual((damaged_creature_destroy_effect(),), trigger.effects)
        for mutated in (row.oracle_text.replace("combat damage", "damage"),
                        row.oracle_text.replace("destroy that creature", "destroy target creature")):
            other = compile_card(replace(row, oracle_text=mutated))
            self.assertFalse(any(DAMAGED_CREATURE_DESTROY_CAPABILITY in node.capability_dependencies
                                 for face in other.faces for node in face.nodes))
