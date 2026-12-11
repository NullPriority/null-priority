"""A spell's legal creature target is independent of its later revolt outcome."""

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
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.revolt_destruction import CAPABILITY, FIELD, TEMPLATE, revolt_destruction_node_capabilities
from scripts.build_test_database import build_fixture_database


PUSH = "Fatal Push"


class RevoltDestructionTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        support = {
            "bound-effect-program-cards.json": {"Generic Bound Plains"},
            "source-attack-alone-cards.json": {"Isamaru, Hound of Konda"},
        }
        files = [ROOT / "tests" / "fixtures" / "revolt-destruction-cards.json"]
        for filename, names in support.items():
            document = json.loads((ROOT / "tests" / "fixtures" / filename).read_bytes())
            document["cards"] = [card for card in document["cards"] if card["name"] in names]
            assert names == {card["name"] for card in document["cards"]}
            ids = {card["oracle_id"] for card in document["cards"]}
            document["rulings"] = [row for row in document.get("rulings", ()) if row["oracle_id"] in ids]
            file = folder / filename
            file.write_text(json.dumps(document), encoding="utf-8")
            files.append(file)
        path = folder / "revolt-destruction.sqlite3"
        build_fixture_database(files, path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(PUSH, [
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"),
            DeckEntry("Generic Bound Plains", 30),
        ], ["Isamaru, Hound of Konda"])

    def test_fatal_push_keeps_all_creatures_targetable_and_reads_only_the_controllers_revolt_at_resolution(self):
        cases = (
            ("Grizzly Bears", None, "graveyard"),
            ("Hill Giant", None, "battlefield"),
            ("Hill Giant", "A", "graveyard"),
            ("Hill Giant", "B", "battlefield"),
            ("Colossapede", "A", "battlefield"),
        )
        for index, (target_name, departure, result_zone) in enumerate(cases):
            with self.subTest(target=target_name, departure=departure):
                game = self.session(311479 + index)
                push = self.add(game.engine, PUSH, zone="hand", ref="push-card")
                target = self.add(game.engine, target_name, seat="C", ref="push-target")
                land = self.add(game.engine, "Generic Bound Plains", seat="C", ref="push-not-creature")
                response = self.add(game.engine, "Unsummon", zone="hand", ref="push-response")
                offered_departure = self.add(game.engine, "Grizzly Bears", seat=departure or "A", ref="push-departure")
                self.assert_closed(game, push)
                self.prepare(game, mana={"B": 1, "U": 1})
                self.checkpoint(game)
                offer = self.action(game, "A", push)
                before = authoritative_state_hash(game.state)
                result = game.act("pilot:A", {"action_id": offer["id"], "targets": [land.ref], "pay": "auto"})
                self.assertFalse(result.ok, result.summary)
                self.assertEqual(before, authoritative_state_hash(game.state))
                result = game.act("pilot:A", {"action_id": offer["id"], "targets": [target.ref], "pay": "auto"})
                self.assertTrue(result.ok, result.summary)
                self.assertEqual([target.ref], game.state.stack[-1].targets)
                if departure:
                    self.cast_for(game, "A", response, [offered_departure.ref])
                    self.resolve_top(game)
                    self.assertEqual("hand", game.state.cards[offered_departure.object_id].zone)
                game = self.replay(game, load=True)
                self.assertIsNone(self.resolve(game))
                self.assertEqual(result_zone, game.state.cards[target.object_id].zone)
                self.assertEqual("graveyard", game.state.cards[push.object_id].zone)
                self.replay(game, load=True)

    def test_fatal_push_kills_ceiling_and_cast_target_mutations(self):
        card = self.db.lookup(PUSH, fuzzy=False)

        def compile_record(record):
            return compile_oracle_card(record, capability_registry=self.registry, capability_profile="commander_review")

        ir = compile_record(card)
        self.assertEqual("exact", ir.status)
        node, = ir.faces[0].nodes
        self.assertEqual(TEMPLATE, node.template_id)
        self.assertIn(CAPABILITY, node.capability_dependencies)
        self.assertIn("Revolt", node.text)
        self.assertNotEqual("exact", compile_record(replace(
            card, oracle_text=card.oracle_text.replace("4 or less", "5 or less"),
        )).status)
        for effect, schema in (({**node.effects[0], FIELD: True}, node.target_schema),
                               (node.effects[0], {**node.target_schema, "mana_value": {"maximum": 4}})):
            self.assertEqual((), revolt_destruction_node_capabilities((effect,), schema, node.mechanics))
