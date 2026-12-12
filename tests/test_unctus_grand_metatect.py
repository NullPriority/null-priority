"""Unctus adds its artifact type and blue color without replacing printed values."""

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
from quorune.record import authoritative_state_hash
from quorune.resolution_characteristic_model import TARGET_CARD_TYPE_ADDITION_VERSION, fixed_resolution_characteristic_instruction
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database


UNCTUS = "Unctus, Grand Metatect"
COMMANDER = "Isamaru, Hound of Konda"


class UnctusGrandMetatectTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        support = {
            "bound-effect-program-cards.json": {"Generic Bound Plains", "Grizzly Bears"},
            "source-attack-alone-cards.json": {COMMANDER},
        }
        files = [ROOT / "tests/fixtures/unctus-grand-metatect-cards.json"]
        for basename, names in support.items():
            data = json.loads((ROOT / "tests/fixtures" / basename).read_bytes())
            cards = [row for row in data["cards"] if row["name"] in names]
            assert names == {row["name"] for row in cards}
            ids = {row["oracle_id"] for row in cards}
            data["cards"] = cards
            data["rulings"] = [row for row in data.get("rulings", ()) if row["oracle_id"] in ids]
            path = folder / basename
            path.write_text(json.dumps(data), encoding="utf-8")
            files.append(path)
        db = folder / "unctus-grand-metatect.sqlite3"
        build_fixture_database(files, db)
        cls.db = CardDatabase(db)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(UNCTUS, [
            DeckEntry(COMMANDER, 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], [COMMANDER])

    def test_unctus_preserves_original_type_and_color_and_grants_the_actual_tap_trigger(self):
        for life_payment in (False, True):
            with self.subTest(life_payment=life_payment):
                game = self.session(7733343 + life_payment)
                source = self.add(game.engine, UNCTUS, ref="unctus-source")
                recipient = self.add(game.engine, "Grizzly Bears", ref="unctus-target")
                foreign = self.add(game.engine, "Grizzly Bears", seat="C", ref="unctus-forbidden-target")
                recipient.acquired_control_turn_count = -1
                self.assert_closed(game, source)
                self.prepare(game, mana={"U": 1})
                self.checkpoint(game)
                self.priority(game, "A")
                actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
                offered, = (action for action in actions if action["id"].startswith("activate:" + source.ref + ":"))
                price, = (option["id"] for option in offered["cost_options"]
                          if option["id"] == ("complex-2" if life_payment else "complex-1"))
                command = {"action_id": offered["id"], "cost_option": price, "pay": "auto",
                           "targets": [recipient.ref]}
                before = authoritative_state_hash(game.state)
                self.assertFalse(game.act("pilot:A", {**command, "targets": [foreign.ref]}).ok)
                self.assertEqual(before, authoritative_state_hash(game.state))
                life = game.state.players["A"].life
                result = game.act("pilot:A", command)
                self.assertTrue(result.ok, result.summary)
                self.assertEqual(life - (2 if life_payment else 0), game.state.players["A"].life)
                self.assertEqual(int(life_payment), game.state.players["A"].mana_pool.get("U", 0))
                self.settle(game)
                game = self.replay(game, load=True)
                current = game.state.cards[recipient.object_id]
                types, subtypes, _ = game.engine._effective_type_parts(current)
                self.assertEqual(({"artifact", "creature"}, {"bear"}), (types, subtypes))
                self.assertEqual({"G", "U"}, set(game.engine._effective_card_data(current)["colors"]))
                self.assertEqual(3, game.engine._numeric_stat(current.object_id, "power"))
                self.attack(game, [(current, "B")])
                self.assertEqual(1, self.trigger_count(game, recipient))
                hand = len(game.state.players["A"].zones["hand"])
                decision = self.resolve(game)
                self.assertEqual(("choice.apnap", ["A"]), (decision.kind, decision.actors))
                self.assertEqual(hand + 1, len(game.state.players["A"].zones["hand"]))
                discard = game.state.cards[game.state.players["A"].zones["hand"][0]]
                result = game.act("pilot:A", {"action_id": "choose", "cards": [discard.ref]})
                self.assertTrue(result.ok, result.summary)
                self.assertEqual(hand, len(game.state.players["A"].zones["hand"]))
                self.replay(game, load=True)

    def test_unctus_uses_a_versioned_blue_artifact_addition_with_split_layers(self):
        import _quorune_rules_native as native

        card = self.db.lookup(UNCTUS, fuzzy=False)
        options = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        ir = compile_oracle_card(card, **options)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        activation, = (node for node in ir.faces[0].nodes if node.event == "activate")
        effect, = activation.effects
        decoded, target = fixed_resolution_characteristic_instruction(effect)
        self.assertEqual("$target.0", target)
        self.assertEqual(("4", "5"), tuple(sublayer for _, sublayer, _ in decoded.layer_operations()))
        with self.assertRaises(ValueError):
            fixed_resolution_characteristic_instruction({**effect, "schema_version": TARGET_CARD_TYPE_ADDITION_VERSION})
        compiler = native.TemporaryInteractionCompiler

        class WithdrawBlueArtifact:
            def __getattr__(self, name):
                return getattr(compiler, name)

            def controlled_blue_artifact_addition_text(self, _):
                return False

        with patch.object(native, "TemporaryInteractionCompiler", WithdrawBlueArtifact()):
            self.assertNotEqual("exact", compile_oracle_card(card, **options).status)
