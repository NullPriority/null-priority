"""The Book's marker and lasting static ability are independent results."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card, generated_programs
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.granted_match_protection import CAPABILITY
from quorune.rules.match_outcome_restrictions import current_match_outcome_restrictions
from scripts.build_test_database import build_fixture_database


CARD = "The Book of Exalted Deeds"


class GrantedMatchProtectionTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "granted-match-protection.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/granted-match-protection-cards.json"], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("Granted match protection", [DeckEntry(commander, 1, "commander"),
                                                                DeckEntry("Plains", 30)], [commander])

    def test_exact_native_price_and_grant_under_each_supported_profile(self):
        from _quorune_rules_native import AbilityFragmentModels

        record = self.db.lookup(CARD, fuzzy=False)
        for profile in ("traditional", "commander_duel", "commander_review"):
            with self.subTest(profile=profile):
                options = {"capability_registry": self.registry, "capability_profile": profile}
                ir = compile_oracle_card(record, **options)
                self.assertEqual("exact", ir.status, ir.material_residuals)
                programs = generated_programs(self.db, record, **options)
                self.assertEqual(3, len({program.ability_id for program in programs}))
                parent, = [program for program in programs if CAPABILITY in program.capability_dependencies]
                self.assertEqual("activate", parent.event)
                self.assertTrue(parent.cost_schema["exile_source"])
                with patch("_quorune_rules_native.AbilityFragmentModels", wraps=AbilityFragmentModels) as native:
                    native.is_exiled_artifact_angel_match_protection.return_value = False
                    self.assertNotEqual("exact", compile_oracle_card(record, **options).status)

    def test_actual_exile_price_grants_protection_even_if_marker_is_prevented_and_ends_on_departure(self):
        for prevented in (False, True):
            with self.subTest(prevented=prevented):
                game = self.session(62948400 + int(prevented))
                book = self.add(game.engine, CARD, ref="outcome-book")
                angel = self.add(game.engine, "Serra Angel", ref="outcome-recipient")
                other = self.add(game.engine, "Grizzly Bears", ref="outcome-not-angel")
                destroy = self.add(game.engine, "Murder", zone="hand", seat="B", ref="outcome-destroy")
                if prevented:
                    prohibition = self.add(game.engine, "Solemnity", seat="B", ref="outcome-no-counters")
                    self.assert_closed(game, prohibition)
                self.assert_closed(game, book)
                self.assert_closed(game, destroy)
                self.prepare(game, mana={"W": 3})
                game.state.players["B"].mana_pool.update({"C": 1, "B": 2})
                self.checkpoint(game)

                actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
                action, = [row for row in actions if row["id"].startswith(f"activate:{book.ref}:")]
                command = {"action_id": action["id"], "pay": "auto", "targets": [angel.ref]}
                before = authoritative_state_hash(game.state)
                self.assertFalse(game.act("pilot:A", {**command, "targets": [other.ref]}).ok)
                self.assertEqual(before, authoritative_state_hash(game.state))
                result = game.act("pilot:A", command)
                self.assertTrue(result.ok, result.summary)
                self.assertEqual("exile", game.state.cards[book.object_id].zone)
                self.assertEqual(frozenset(), current_match_outcome_restrictions(game.engine).loss_prohibited)
                game = self.replay(game, load=True)
                self.resolve_top(game)

                self.assertEqual(0 if prevented else 1, game.state.cards[angel.object_id].counters.get("enlightened", 0))
                rules = current_match_outcome_restrictions(game.engine)
                self.assertEqual((frozenset({"A"}), frozenset("BCD")), (rules.loss_prohibited, rules.win_prohibited))
                self.cast_for(game, "B", destroy, [angel.ref])
                self.resolve_top(game)
                self.assertEqual("graveyard", game.state.cards[angel.object_id].zone)
                rules = current_match_outcome_restrictions(game.engine)
                self.assertEqual((frozenset(), frozenset()), (rules.loss_prohibited, rules.win_prohibited))
                self.replay(game, load=True)
