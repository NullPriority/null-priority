"""The ordinary phase-out owner receives the original Equipment's attachment reference."""

import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture

from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.phasing_model import PHASE_OUT_CAPABILITY, equipped_creature_phase_out_effect
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.occurrence_object_results import phase_out_node_capabilities
from scripts.build_test_database import build_fixture_database


ROBE = "Robe of Stars"


class EquippedCreaturePhasingTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        support = {
            "bound-effect-program-cards.json": {"Generic Bound Plains"},
            "source-attack-alone-cards.json": {"Isamaru, Hound of Konda"},
        }
        files = [ROOT / "tests" / "fixtures" / "equipped-creature-phasing-cards.json"]
        for filename, names in support.items():
            document = json.loads((ROOT / "tests" / "fixtures" / filename).read_bytes())
            document["cards"] = [card for card in document["cards"] if card["name"] in names]
            assert names == {card["name"] for card in document["cards"]}
            ids = {card["oracle_id"] for card in document["cards"]}
            document["rulings"] = [row for row in document.get("rulings", ()) if row["oracle_id"] in ids]
            file = folder / filename
            file.write_text(json.dumps(document), encoding="utf-8")
            files.append(file)
        path = folder / "equipped-phasing.sqlite3"
        build_fixture_database(files, path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(ROBE, [
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"),
            DeckEntry("Generic Bound Plains", 30),
        ], ["Isamaru, Hound of Konda"])

    def test_robe_of_stars_phases_the_equipped_creature_through_current_and_last_known_attachment(self):
        for index, response in enumerate((None, "Disenchant", "Unsummon")):
            with self.subTest(response=response):
                game = self.session(311450 + index)
                robe = self.add(game.engine, ROBE, ref="robe-source")
                body = self.add(game.engine, "Grizzly Bears", ref="robe-equipped")
                rival = self.add(game.engine, "Grizzly Bears", seat="D", ref="robe-unrelated")
                initial_id = body.logical_object_id
                answer = self.add(game.engine, response, seat="B", zone="hand", ref="robe-answer") if response else None
                self.assert_closed(game, robe)
                self.prepare(game, mana={"C": 2, "W": 1})
                game.state.players["B"].mana_pool.update({"C": 1, "W": 1, "U": 1})
                self.checkpoint(game)

                def offer(*, targeted):
                    self.priority(game, "A")
                    rows = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
                    match, = (row for row in rows if row["id"].startswith(f"activate:{robe.ref}:")
                              and bool(row.get("target_schema")) == targeted)
                    return match

                equip = offer(targeted=True)
                equipped = game.act("pilot:A", {"action_id": equip["id"], "targets": [body.ref], "pay": "auto"})
                self.assertTrue(equipped.ok, equipped.summary)
                self.assertIsNone(self.resolve(game))
                self.assertEqual(body.object_id, game.state.cards[robe.object_id].attached_to)
                phase = offer(targeted=False)
                before = authoritative_state_hash(game.state)
                illegal = game.act("pilot:A", {"action_id": phase["id"], "targets": [rival.ref], "pay": "auto"})
                self.assertFalse(illegal.ok, illegal.summary)
                self.assertEqual(before, authoritative_state_hash(game.state))
                activated = game.act("pilot:A", {"action_id": phase["id"], "pay": "auto"})
                self.assertTrue(activated.ok, activated.summary)
                if answer:
                    subject = robe if response == "Disenchant" else body
                    self.cast_for(game, "B", answer, [subject.ref])
                    self.resolve_top(game)
                game = self.replay(game, load=True)
                self.assertIsNone(self.resolve(game))
                current_robe = game.state.cards[robe.object_id]
                current_body = game.state.cards[body.object_id]
                self.assertFalse(game.state.cards[rival.object_id].phased_out)
                if response == "Unsummon":
                    self.assertEqual("hand", current_body.zone)
                    self.assertFalse(current_body.phased_out)
                    self.assertFalse(current_robe.phased_out)
                else:
                    self.assertEqual(("battlefield", initial_id, True),
                                     (current_body.zone, current_body.logical_object_id, current_body.phased_out))
                    self.assertEqual("A", current_body.phasing_record.return_seat)
                    if response:
                        self.assertEqual("graveyard", current_robe.zone)
                        self.assertFalse(current_robe.phased_out)
                    else:
                        self.assertTrue(current_robe.phasing_record.indirect)
                        self.assertEqual(initial_id, current_robe.phasing_record.attached_object.logical_object_id)
                self.replay(game, load=True)

    def test_robe_of_stars_kills_omitted_native_clause_and_unbound_attachment_mutations(self):
        row = self.db.lookup(ROBE, fuzzy=False)

        def compile_card():
            return compile_oracle_card(row, capability_registry=self.registry, capability_profile="commander_review")

        self.assertEqual("exact", compile_card().status)
        with patch("_quorune_rules_native.native_equipped_creature_phase_out_text", return_value=False):
            self.assertNotEqual("exact", compile_card().status)
        instruction = equipped_creature_phase_out_effect()
        self.assertIn(PHASE_OUT_CAPABILITY, phase_out_node_capabilities((instruction,), None))
        for malformed in ({**instruction, "card": "$target.0"},
                          {**instruction, "card": {**instruction["card"], "schema_version": 1}}):
            self.assertEqual((), phase_out_node_capabilities((malformed,), None))
