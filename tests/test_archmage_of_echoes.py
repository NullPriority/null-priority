"""Controller Faerie or Wizard permanent spells are copied as spells."""

import scenario_protocol_fixture as scenario
import json
import unittest
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.event_spell_copy import permanent_subtype_cast_copy_condition
from scripts.build_test_database import build_fixture_database


ARCHMAGE = "Archmage of Echoes"
WIZARD = "Prodigal Sorcerer"
FAERIE = "Bitterblossom"
TRICKERY = "Faerie Trickery"
COMMANDER = "Generic Bound Commander"
FILLER = "Generic Bound Plains"


class ArchmageOfEchoesTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        support = json.loads((ROOT / "tests/fixtures/bound-effect-program-cards.json").read_bytes())
        support["cards"] = [row for row in support["cards"] if row["name"] in {COMMANDER, FILLER}]
        support["rulings"] = []
        filtered = folder / "bound-support.json"
        filtered.write_text(json.dumps(support), encoding="utf-8")
        db = folder / "archmage.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/archmage-of-echoes-cards.json", filtered], db)
        cls.db = CardDatabase(db)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(ARCHMAGE, [DeckEntry(COMMANDER, 1, "commander"),
                                             DeckEntry(FILLER, 30)], [COMMANDER])

    def test_archmage_copies_a_wizard_and_kindred_faerie_as_spells_then_tokens(self):
        game = self.session(7113635)
        archmage = self.add(game.engine, ARCHMAGE, ref="echoes-observer")
        wizard = self.add(game.engine, WIZARD, zone="hand", ref="echoes-wizard")
        faerie = self.add(game.engine, FAERIE, zone="hand", ref="echoes-kindred-faerie")
        for card in (archmage, wizard, faerie):
            self.assert_closed(game, card)
        scenario.prepare_checkpoint(self, game, mana={"C": 3, "U": 1, "B": 1})
        for spell, subtype in ((wizard, "wizard"), (faerie, "faerie")):
            with self.subTest(spell=spell.printed_name):
                self.cast_for(game, "A", spell, reserve={"B": 1} if subtype == "wizard" else {})
                self.assertEqual(1, self.trigger_count(game, archmage))
                self.resolve_top(game)
                game = self.replay(game, load=True)
                self.assertEqual(0, self.trigger_count(game, archmage))
                copied, = (item for item in game.state.stack if item.kind == "spell_copy")
                original, = (item for item in game.state.stack if item.kind == "spell")
                self.assertEqual(spell.object_id, original.card_object_id)
                self.assertEqual(original.targets, copied.targets)
                copy_card = game.state.cards[copied.card_object_id]
                self.assertEqual("stack", copy_card.zone)
                self.settle(game)
                token = game.state.cards[copied.card_object_id]
                self.assertEqual(("battlefield", True, "A"), (token.zone, token.is_token, token.controller))
                card_data = game.engine._effective_card_data(token)
                self.assertIn(subtype, game.engine._type_parts(card_data["type_line"])[1])
                self.assertEqual("battlefield", game.state.cards[spell.object_id].zone)
        self.replay(game, load=True)

    def test_archmage_ignores_foreign_permanents_and_the_controllers_kindred_instant(self):
        game = self.session(7113636)
        archmage = self.add(game.engine, ARCHMAGE, ref="echoes-negative-observer")
        foreign = self.add(game.engine, WIZARD, seat="B", zone="hand", ref="echoes-negative-wizard")
        trickery = self.add(game.engine, TRICKERY, zone="hand", ref="echoes-kindred-instant")
        self.assert_closed(game, trickery)
        self.prepare(game, active="B", mana={"C": 1, "U": 2})
        game.state.players["B"].mana_pool.update({"C": 2, "U": 1})
        self.checkpoint(game)
        self.cast_for(game, "B", foreign)
        self.assertEqual(0, self.trigger_count(game, archmage))
        original, = game.state.stack
        self.cast_for(game, "A", trickery, [original.ref])
        self.assertEqual(0, self.trigger_count(game, archmage))
        self.settle(game)
        self.assertEqual("exile", game.state.cards[foreign.object_id].zone)
        self.replay(game, load=True)

    def test_archmage_uses_the_exact_permanent_subtype_matcher_and_retains_targets(self):
        import _quorune_rules_native as native

        card = self.db.lookup(ARCHMAGE, fuzzy=False)
        options = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        ir = compile_oracle_card(card, **options)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        trigger, = (node for node in ir.faces[0].nodes if node.event == "spell.cast")
        self.assertEqual(permanent_subtype_cast_copy_condition(), trigger.event_condition)
        self.assertTrue(trigger.effects[0]["retain_targets_only"])
        unrestricted = replace(card, oracle_text=card.oracle_text.replace(" permanent spell", " spell"))
        alternate = compile_oracle_card(unrestricted, **options)
        self.assertNotIn(trigger.template_id, {node.template_id for node in alternate.faces[0].nodes})
        compiler = native.OutcomeTemplates

        class WithdrawPermanentSubtypeCopy:
            def __getattr__(self, name):
                return getattr(compiler, name)

            def faerie_or_wizard_permanent_cast_copy_text(self, _):
                return False

        with patch.object(native, "OutcomeTemplates", WithdrawPermanentSubtypeCopy()):
            self.assertNotEqual("exact", compile_oracle_card(card, **options).status)
