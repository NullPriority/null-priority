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
from quorune.rules.attachment_actions import OPTIONAL_CREATED_TOKEN_ATTACHMENT_CAPABILITY
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database


CARD = "Cori-Steel Cutter"


class SecondCastCreatedEquipmentChoiceTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "second-cast-created-equipment-choice.sqlite3"
        build_fixture_database([
            ROOT / "tests/fixtures/bound-effect-program-cards.json",
            ROOT / "tests/fixtures/second-cast-created-equipment-choice-cards.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("Second spell and an optional attachment", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], [commander])

    def test_printed_flurry_needs_exact_second_cast_and_optional_created_token_attachment(self):
        record = self.db.lookup(CARD, fuzzy=False)
        for profile in ("traditional", "commander_duel", "commander_review"):
            with self.subTest(profile=profile):
                options = {"capability_registry": self.registry, "capability_profile": profile}
                ir = compile_oracle_card(record, **options)
                self.assertEqual("exact", ir.status, ir.material_residuals)
                trigger, = (node for node in ir.faces[0].nodes if node.event == "spell.cast")
                self.assertIn(OPTIONAL_CREATED_TOKEN_ATTACHMENT_CAPABILITY, trigger.capability_dependencies)
                self.assertIn({"field": "caster_spell_number", "op": "eq", "value": 2}, trigger.event_condition["all"])
                self.assertIsNone(trigger.target_schema)
                with patch("quorune.native_rules.native.is_second_cast_prowess_attachment_text", return_value=False):
                    self.assertNotEqual("exact", compile_oracle_card(record, **options).status)

    def test_actual_second_spell_creates_one_prowess_token_before_attach_or_decline(self):
        for attach in (False, True):
            with self.subTest(attach=attach):
                game = self.session(34070001 + int(attach))
                source = self.add(game.engine, CARD)
                outsider = self.add(game.engine, "Grizzly Bears", ref="cori-unrelated-recipient")
                spells = [self.add(game.engine, "Shock", zone="hand", ref=f"cori-cast-{i}") for i in range(3)]
                foreign = self.add(game.engine, "Shock", zone="hand", seat="B", ref="cori-foreign-cast")
                self.assert_closed(game, source)
                self.prepare(game, mana={"R": 3})
                game.state.players["B"].mana_pool["R"] = 1
                self.checkpoint(game)

                self.cast(game, "A", spells[0], ["B"])
                self.assertIsNone(self.resolve(game))
                self.cast_for(game, "B", foreign, ["C"])
                self.assertIsNone(self.resolve(game))
                self.assertFalse(any(card.is_token for card in game.state.cards.values()))

                self.cast(game, "A", spells[1], ["B"])
                self.assertEqual(1, self.trigger_count(game, source))
                decision = self.resolve(game)
                self.assertEqual("semantic.choice", decision.kind)
                monk, = (card for card in game.state.cards.values() if card.is_token and card.zone == "battlefield")
                self.assertEqual("A", monk.controller)
                self.assertIsNone(game.state.cards[source.object_id].attached_to)
                before = authoritative_state_hash(game.state)
                for seat, refs in (("B", [monk.ref]), ("A", [outsider.ref])):
                    self.assertFalse(game.act(f"pilot:{seat}", {"action_id": "choose", "objects": refs}).ok)
                    self.assertEqual(before, authoritative_state_hash(game.state))
                game = self.replay(game, load=True)
                result = game.act("pilot:A", {"action_id": "choose", "objects": [monk.ref] if attach else []})
                self.assertTrue(result.ok, result.summary)
                self.assertEqual(monk.object_id if attach else None, game.state.cards[source.object_id].attached_to)
                self.assertIsNone(self.resolve(game))

                self.cast(game, "A", spells[2], ["B"])
                self.assertIsNone(self.resolve(game))
                self.assertEqual(1, sum(card.is_token and card.zone == "battlefield" for card in game.state.cards.values()))
                self.assertEqual(3 if attach else 2, game.engine._numeric_stat(monk.object_id, "power"))
                self.replay(game, load=True)
