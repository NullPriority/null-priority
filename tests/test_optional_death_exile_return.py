"""Greenwarden returns an original target only after its optional source exile commits."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.optional_death_exile_return import CAPABILITY
from scripts.build_test_database import build_fixture_database


CARD = "Greenwarden of Murasa"


class OptionalDeathExileReturnTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "optional-death-exile-return.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/optional-death-exile-return-cards.json"], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("Optional death exile", [DeckEntry(commander, 1, "commander"),
                                                             DeckEntry("Plains", 30)], [commander])

    def test_exact_two_original_triggers_and_native_death_owner_in_each_profile(self):
        from _quorune_rules_native import GraveyardReturnChoiceCompiler

        record = self.db.lookup(CARD, fuzzy=False)
        for profile in ("traditional", "commander_duel", "commander_review"):
            with self.subTest(profile=profile):
                options = {"capability_registry": self.registry, "capability_profile": profile}
                ir = compile_oracle_card(record, **options)
                self.assertEqual("exact", ir.status, ir.material_residuals)
                self.assertEqual(2, len(ir.faces[0].nodes))
                death, = [node for node in ir.faces[0].nodes if CAPABILITY in node.capability_dependencies]
                self.assertEqual("creature.dies", death.event)
                with patch("_quorune_rules_native.GraveyardReturnChoiceCompiler", wraps=GraveyardReturnChoiceCompiler) as native:
                    native.is_optional_death_exile_owned_return_text.return_value = False
                    self.assertNotEqual("exact", compile_oracle_card(record, **options).status)

    def test_actual_death_target_and_optional_committed_exile_replay(self):
        for index, case in enumerate(("apply", "decline", "exiled_before", "self_target")):
            with self.subTest(case=case):
                game = self.session(62948500 + index)
                source = self.add(game.engine, CARD, ref="greenwarden-original")
                card = self.add(game.engine, "Plains", zone="graveyard", ref="greenwarden-other-card")
                foreign = self.add(game.engine, "Plains", zone="graveyard", seat="C", ref="greenwarden-foreign-card")
                kill = self.add(game.engine, "Murder", zone="hand", seat="B", ref="greenwarden-kill")
                burn = self.add(game.engine, "Cremate", zone="hand", seat="B", ref="greenwarden-graveyard-reply")
                self.assert_closed(game, source)
                self.prepare(game)
                game.state.players["B"].mana_pool.update({"C": 1, "B": 3})
                self.checkpoint(game)
                self.cast_for(game, "B", kill, [source.ref])
                self.resolve_top(game)
                self.until(game, lambda current: current.state.pending_decision is not None
                           and current.state.pending_decision.kind == "semantic.target")
                before = authoritative_state_hash(game.state)
                self.assertFalse(game.act("pilot:A", {"action_id": "choose", "targets": [foreign.ref]}).ok)
                self.assertEqual(before, authoritative_state_hash(game.state))
                selected = source.ref if case == "self_target" else card.ref
                self.target(game, "A", [selected])
                if case == "exiled_before":
                    self.cast_for(game, "B", burn, [source.ref])
                    self.resolve_top(game)
                    self.assertIsNone(self.resolve(game))
                else:
                    pending = self.resolve(game)
                    self.assertIsNotNone(pending)
                    self.assertEqual(("semantic.choice", ["A"]), (pending.kind, pending.actors))
                    game = self.replay(game, load=True)
                    result = game.act("pilot:A", {"action_id": "choose", "choice": "decline" if case == "decline" else "apply"})
                    self.assertTrue(result.ok, result.summary)
                    self.assertIsNone(self.resolve(game))
                self.assertEqual("graveyard" if case == "decline" else "exile", game.state.cards[source.object_id].zone)
                self.assertEqual("hand" if case == "apply" else "graveyard", game.state.cards[card.object_id].zone)
                self.assertEqual("graveyard", game.state.cards[foreign.object_id].zone)
                self.replay(game, load=True)
