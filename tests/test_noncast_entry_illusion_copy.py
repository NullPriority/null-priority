from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.native_rules import native
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.noncast_entry_illusion_copy import CAPABILITY
from quorune.token_copy_recipes import TokenCopyRecipeError, TokenCopyRecipeSpec
from quorune.token_copy_references import COPY_REFERENCE_CONTEXT, copy_reference_snapshot
from scripts.build_test_database import build_fixture_database


CARD = "Preston, the Vanisher"


class NoncastEntryIllusionCopyTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "noncast-entry-illusion-copy.sqlite3"
        build_fixture_database([
            ROOT / "tests/fixtures/bound-effect-program-cards.json",
            ROOT / "tests/fixtures/noncast-entry-illusion-copy-cards.json",
            ROOT / "tests/fixtures/counter-then-phase-out-cards.json",
            ROOT / "tests/fixtures/conditional-copy-value-cards.json",
            ROOT / "tests/fixtures/temporary-creature-copy-set-cards.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("Uncast entry Illusion copy", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], [commander])

    def test_printed_illusion_entry_requires_the_exact_native_qualifier_and_exception(self):
        record = self.db.lookup(CARD, fuzzy=False)
        for profile in ("traditional", "commander_duel", "commander_review"):
            with self.subTest(profile=profile):
                options = {"capability_registry": self.registry, "capability_profile": profile}
                ir = compile_oracle_card(record, **options)
                self.assertEqual("exact", ir.status, ir.material_residuals)
                trigger, = (node for node in ir.faces[0].nodes if node.event == "creature.enter")
                self.assertIn(CAPABILITY, trigger.capability_dependencies)
                self.assertIsNone(trigger.target_schema)
                altered = replace(record, oracle_text=record.oracle_text.replace("0/1 white Illusion", "0/2 white Illusion"))
                self.assertNotEqual("exact", compile_oracle_card(altered, **options).status)
                with patch.object(native, "TokenCopyCompiler", wraps=native.TokenCopyCompiler) as owner:
                    owner.is_noncast_illusion_entry_copy_text.return_value = False
                    self.assertNotEqual("exact", compile_oracle_card(record, **options).status)

    def test_normal_cast_is_excluded_and_reanimated_entrant_keeps_its_bounced_copy_values(self):
        game = self.session(34040012)
        game.state.config.semantic_policy = "trusted_only"
        source = self.add(game.engine, CARD)
        cast = self.add(game.engine, "Grizzly Bears", zone="hand", ref="preston-cast-bear")
        entry = self.add(game.engine, "Grizzly Bears", zone="graveyard", ref="preston-uncast-bear")
        spell = self.add(game.engine, "Reanimate", zone="hand")
        bounce = self.add(game.engine, "Unsummon", seat="B", zone="hand")
        self.add(game.engine, "Island", seat="B")
        for card in (source, cast, entry, spell, bounce):
            self.assert_closed(game, card)
        self.prepare(game, mana={"C": 1, "G": 1, "B": 1})
        self.checkpoint(game)

        self.cast(game, "A", cast)
        self.resolve_top(game)
        self.assertEqual("battlefield", game.state.cards[cast.object_id].zone)
        self.assertEqual(0, self.trigger_count(game, source))

        self.cast(game, "A", spell, [entry.ref])
        self.resolve_top(game)
        self.assertEqual("battlefield", game.state.cards[entry.object_id].zone)
        self.assertEqual(1, self.trigger_count(game, source))
        self.cast_for(game, "B", bounce, [entry.ref])
        self.resolve_top(game)
        self.assertEqual("hand", game.state.cards[entry.object_id].zone)
        game = self.replay(game, load=True)
        self.resolve_top(game)
        self.assert_illusion(game, "Grizzly Bears")
        self.assertEqual(0, self.trigger_count(game, source))
        self.replay(game, load=True)

    def assert_illusion(self, game, model_name):
        token, = (card for card in game.state.cards.values() if card.is_token and card.zone == "battlefield")
        self.assertEqual(("A", model_name), (token.controller, game.engine.display_name(token.object_id)))
        types, subtypes, _ = game.engine._effective_type_parts(token)
        self.assertIn("creature", types)
        self.assertEqual({"illusion"}, set(subtypes))
        self.assertEqual({"W"}, set(game.engine._effective_card_data(token).get("colors", ())))
        self.assertEqual((0, 1), tuple(game.engine._numeric_stat(token.object_id, field)
                                       for field in ("power", "toughness")))
        self.assertEqual({}, token.counters)

    def setup_entry(self, seed, *, copy_model=False):
        game = self.session(seed)
        game.state.config.semantic_policy = "trusted_only"
        source = self.add(game.engine, CARD)
        entry = self.add(game.engine, "Grizzly Bears", zone="graveyard")
        reanimate = self.add(game.engine, "Reanimate", zone="hand")
        phase = self.add(game.engine, "Slip Out the Back", seat="B", zone="hand")
        cards = [source, entry, reanimate, phase]
        if copy_model:
            weave = self.add(game.engine, "Mirrorweave", zone="hand")
            model = self.add(game.engine, "Young Wolf", seat="C")
            cards.extend((weave, model))
        self.prepare(game, mana={"B": 1, "C": 2, "U": 2})
        game.state.players["B"].mana_pool["U"] = 1
        for card in cards:
            self.assert_closed(game, card)
        self.checkpoint(game)
        self.cast_for(game, "A", reanimate, [entry.ref])
        self.resolve_top(game)
        self.assertEqual(1, self.trigger_count(game, source))
        if copy_model:
            self.cast_for(game, "A", weave, [model.ref])
            self.resolve_top(game)
            self.assertEqual("Young Wolf", game.engine.display_name(entry.object_id))
        return game, entry, phase

    def test_live_entrant_uses_its_current_copiable_values(self):
        game, _, _ = self.setup_entry(34040013, copy_model=True)
        self.resolve_top(game)
        self.assert_illusion(game, "Young Wolf")
        self.replay(game, load=True)

    def test_phased_entrant_uses_its_last_copiable_values(self):
        game, entry, phase = self.setup_entry(34040014, copy_model=True)
        original = game.state.cards[entry.object_id].logical_object_id
        self.cast_for(game, "B", phase, [entry.ref])
        self.resolve_top(game)
        entrant = game.state.cards[entry.object_id]
        self.assertEqual(("battlefield", True, original, {"+1/+1": 1}),
                         (entrant.zone, entrant.phased_out, entrant.logical_object_id, entrant.counters))
        game = self.replay(game, load=True)
        item = game.state.stack[-1]
        recipe = TokenCopyRecipeSpec("event_object")
        receipts = item.context[COPY_REFERENCE_CONTEXT]
        original_receipt = receipts["event_object"]
        self.assertEqual(original, original_receipt["logical_object_id"])
        malformed = (None, {**original_receipt, "ref": "another-entrant"}, {**original_receipt, "snapshot": 42})
        for receipt in malformed:
            with self.subTest(receipt=receipt):
                receipts["event_object"] = receipt
                try:
                    with self.assertRaises(TokenCopyRecipeError):
                        copy_reference_snapshot(game.engine, item, recipe)
                finally:
                    receipts["event_object"] = original_receipt
        self.resolve_top(game)
        self.assert_illusion(game, "Young Wolf")
        self.replay(game, load=True)

    def test_targeted_copy_loses_its_target_when_the_creature_phases_out(self):
        game = self.session(34040015)
        game.state.config.semantic_policy = "trusted_only"
        entry = self.add(game.engine, "Grizzly Bears")
        copy_spell = self.add(game.engine, "Cackling Counterpart", zone="hand")
        phase = self.add(game.engine, "Slip Out the Back", seat="B", zone="hand")
        self.prepare(game, mana={"C": 1, "U": 2})
        game.state.players["B"].mana_pool["U"] = 1
        for card in (entry, copy_spell, phase):
            self.assert_closed(game, card)
        self.checkpoint(game)
        self.cast_for(game, "A", copy_spell, [entry.ref])
        self.cast_for(game, "B", phase, [entry.ref])
        self.resolve_top(game)
        self.assertTrue(game.state.cards[entry.object_id].phased_out)
        self.resolve_top(game)
        self.assertFalse(game.state.stack)
        self.assertEqual("graveyard", game.state.cards[copy_spell.object_id].zone)
        self.assertFalse(any(card.is_token for card in game.state.cards.values()))
        self.replay(game, load=True)
