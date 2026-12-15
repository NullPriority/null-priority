"""Sorin's targeted +1 grants two keywords and checks the same creature for Vampire."""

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
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.loyalty_spell_results import VAMPIRE_COUNTER_FIELD
from scripts.build_test_database import build_fixture_database


SORIN = "Sorin, Imperious Bloodlord"
COMMANDER = "Isamaru, Hound of Konda"


class SorinImperiousBloodlordTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        support = {
            "bound-effect-program-cards.json": {"Generic Bound Plains", "Grizzly Bears"},
            "source-attack-alone-cards.json": {COMMANDER},
            "nonmana-kicker-cards.json": {"Vampire Interloper"},
        }
        files = [ROOT / "tests/fixtures/sorin-imperious-bloodlord-cards.json"]
        for basename, names in support.items():
            data = json.loads((ROOT / "tests/fixtures" / basename).read_bytes())
            cards = [row for row in data["cards"] if row.get("name") in names]
            assert names == {row["name"] for row in cards}
            ids = {row["oracle_id"] for row in cards}
            data["cards"] = cards
            data["rulings"] = [row for row in data.get("rulings", ()) if row["oracle_id"] in ids]
            path = folder / basename
            path.write_text(json.dumps(data), encoding="utf-8")
            files.append(path)
        db = folder / "sorin-imperious-bloodlord.sqlite3"
        build_fixture_database(files, db)
        cls.db = CardDatabase(db)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(SORIN, [
            DeckEntry(COMMANDER, 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], [COMMANDER])

    def test_sorin_pays_loyalty_grants_both_keywords_and_counts_only_the_chosen_vampire(self):
        for vampire in (False, True):
            with self.subTest(vampire=vampire):
                game = self.session(6843336 + vampire)
                sorin = self.add(game.engine, SORIN, ref="sorin-original")
                vampire_target = self.add(game.engine, "Vampire Interloper", ref="sorin-vampire-target")
                bear = self.add(game.engine, "Grizzly Bears", ref="sorin-normal-target")
                opponent = self.add(game.engine, "Grizzly Bears", seat="B", ref="sorin-foreign-creature")
                sorin.counters["loyalty"] = 4
                self.assert_closed(game, sorin)
                self.prepare(game)
                self.checkpoint(game)
                self.priority(game, "A")
                actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
                offer, = (entry for entry in actions if entry["id"].startswith("activate:" + sorin.ref + ":")
                          and entry.get("target_schema") is not None)
                receiving = vampire_target if vampire else bear
                other = bear if vampire else vampire_target
                command = {"action_id": offer["id"], "targets": [receiving.ref], "pay": "auto"}
                before = authoritative_state_hash(game.state)
                self.assertFalse(game.act("pilot:A", {**command, "targets": [opponent.ref]}).ok)
                self.assertEqual(before, authoritative_state_hash(game.state))
                result = game.act("pilot:A", command)
                self.assertTrue(result.ok, result.summary)
                self.assertEqual(5, game.state.cards[sorin.object_id].counters["loyalty"])
                game = self.replay(game, load=True)
                self.settle(game)
                current = game.state.cards[receiving.object_id]
                self.assertTrue({"deathtouch", "lifelink"} <= set(game.engine._combat_keywords(current)))
                self.assertEqual(int(vampire), current.counters.get("+1/+1", 0))
                original_other = game.state.cards[other.object_id]
                self.assertFalse({"deathtouch", "lifelink"} & set(game.engine._combat_keywords(original_other)))
                self.assertEqual(0, original_other.counters.get("+1/+1", 0))
                self.replay(game, load=True)

    def test_sorin_requires_the_original_vampire_counter_clause_and_shared_announcement(self):
        import _quorune_rules_native as native

        card = self.db.lookup(SORIN, fuzzy=False)
        options = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        ir = compile_oracle_card(card, **options)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        activation, = (node for node in ir.faces[0].nodes if any(VAMPIRE_COUNTER_FIELD in effect for effect in node.effects))
        self.assertEqual(("grant_keyword_until_end_of_turn", "grant_keyword_until_end_of_turn", "place_counters"),
                         tuple(effect["op"] for effect in activation.effects))
        self.assertEqual(("$target.0",) * 3, tuple(effect["card"] for effect in activation.effects))
        compiler = native.TemporaryInteractionCompiler

        class WithdrawLoyaltySubtype:
            def __getattr__(self, name):
                return getattr(compiler, name)

            def loyalty_vampire_grant_counter_text(self, _):
                return False

        with patch.object(native, "TemporaryInteractionCompiler", WithdrawLoyaltySubtype()):
            self.assertNotEqual("exact", compile_oracle_card(card, **options).status)
