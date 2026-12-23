"""Exercise both announced-X token results through the actual sorcery cast."""

import scenario_protocol_fixture as scenario
import json
import unittest
from collections import Counter
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture

from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.announced_x_token_threshold import (
    CAPABILITY, TEMPLATE, announced_x_token_threshold_effect,
    announced_x_token_threshold_payload_dependencies, bound_announced_x_token_threshold_branch,
)
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database


FINALE = "Finale of Glory"


class AnnouncedXTokenThresholdTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        support = {
            "bound-effect-program-cards.json": {"Generic Bound Plains", "Generic Bound Growth"},
            "source-attack-alone-cards.json": {"Isamaru, Hound of Konda"},
        }
        files = [ROOT / "tests" / "fixtures" / "announced-x-token-threshold-cards.json"]
        for filename, names in support.items():
            document = json.loads((ROOT / "tests" / "fixtures" / filename).read_bytes())
            document["cards"] = [card for card in document["cards"] if card["name"] in names]
            assert names == {card["name"] for card in document["cards"]}
            ids = {card["oracle_id"] for card in document["cards"]}
            document["rulings"] = [row for row in document.get("rulings", ()) if row["oracle_id"] in ids]
            file = folder / filename
            file.write_text(json.dumps(document), encoding="utf-8")
            files.append(file)
        path = folder / "announced-x-tokens.sqlite3"
        build_fixture_database(files, path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Announced token threshold", [
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"),
            DeckEntry("Generic Bound Plains", 30),
        ], ["Isamaru, Hound of Konda"])

    def test_finale_of_glory_uses_the_announced_x_at_zero_nine_and_ten(self):
        from quorune.record import authoritative_state_hash

        for x in (0, 9, 10):
            with self.subTest(x=x):
                game = self.session(311150 + x)
                spell = self.add(game.engine, FINALE, zone="hand", ref="glory-spell")
                private = self.add(game.engine, "Generic Bound Growth", seat="B", zone="hand", ref="glory-private")
                self.assert_closed(game, spell)
                mana = {"W": 2, **({"C": x} if x else {})}
                scenario.prepare_checkpoint(self, game, mana=mana)
                offer = self.action(game, "A", spell)
                state_hash = authoritative_state_hash(game.state)
                rejected = game.act("pilot:A", {"action_id": offer["id"], "x": x + 1, "pay": "auto"})
                self.assertFalse(rejected.ok)
                self.assertEqual(state_hash, authoritative_state_hash(game.state))
                cast = game.act("pilot:A", {"action_id": offer["id"], "x": x, "pay": "auto"})
                self.assertTrue(cast.ok, cast.summary)
                item, = game.state.stack
                self.assertEqual((x, []), (item.x_value, item.targets))
                self.assertNotIn(private.ref, json.dumps(game.packet("pilot:A", full=True)))
                game = self.replay(game, load=True)
                self.resolve(game)
                tokens = [card for card in game.state.cards.values() if card.is_token and card.zone == "battlefield"]
                expected = Counter()
                if x:
                    expected["Soldier Token"] = x
                if x >= 10:
                    expected["Angel Token"] = x
                self.assertEqual(expected, Counter(card.printed_name for card in tokens))
                self.assertTrue(all(card.controller == "A" for card in tokens))
                for token in tokens:
                    data = game.engine._effective_card_data(token)
                    self.assertIn("Vigilance", data["keywords"])
                    self.assertEqual(token.printed_name == "Angel Token", "Flying" in data["keywords"])
                self.assertEqual("graveyard", game.state.cards[spell.object_id].zone)
                self.replay(game, load=True)

    def test_finale_of_glory_kills_the_threshold_and_missing_bonus_mutations(self):
        original = self.db.lookup(FINALE, fuzzy=False)

        def compile_record(record):
            return compile_oracle_card(record, capability_registry=self.registry, capability_profile="commander_review")

        ir = compile_record(original)
        self.assertEqual("exact", ir.status)
        node, = ir.faces[0].nodes
        self.assertEqual(TEMPLATE, node.template_id)
        self.assertIn(CAPABILITY, node.capability_dependencies)
        for replacement in ("9 or more", "exactly 10"):
            self.assertNotEqual("exact", compile_record(replace(
                original, oracle_text=original.oracle_text.replace("10 or more", replacement),
            )).status)
        with patch("_quorune_rules_native.native_announced_token_threshold_match", return_value=False):
            self.assertNotEqual("exact", compile_record(original).status)
        payload = announced_x_token_threshold_effect()
        for mutated in ({**payload, "minimum": 9}, {**payload, "effects": payload["effects"][:1]}):
            with self.assertRaises(ValueError):
                announced_x_token_threshold_payload_dependencies(mutated)
        for x, expected in ((0, ()), (9, ("Soldier Token",)), (10, ("Soldier Token", "Angel Token"))):
            bound = announced_x_token_threshold_effect(player="A", x=x)
            children = bound_announced_x_token_threshold_branch(bound, "A", "A")
            self.assertEqual(expected, tuple(child["name"] for child in children))
