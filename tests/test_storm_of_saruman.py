"""The controller's second actual cast gets a retargetable nonlegendary copy."""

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
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database


STORM = "Storm of Saruman"
COMMANDER = "Isamaru, Hound of Konda"


class StormOfSarumanTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        support = {
            "bound-effect-program-cards.json": {"Generic Bound Plains"},
            "source-attack-alone-cards.json": {COMMANDER},
            "fixed-stack-spell-copy-cards.json": {"Shock"},
            "activation-result-views-cards.json": {"Memnite"},
        }
        files = [ROOT / "tests/fixtures/storm-of-saruman-cards.json"]
        for basename, names in support.items():
            document = json.loads((ROOT / "tests/fixtures" / basename).read_bytes())
            cards = [row for row in document["cards"] if row["name"] in names]
            assert names == {row["name"] for row in cards}
            ids = {row["oracle_id"] for row in cards}
            document["cards"] = cards
            document["rulings"] = [row for row in document.get("rulings", ()) if row["oracle_id"] in ids]
            path = folder / basename
            path.write_text(json.dumps(document), encoding="utf-8")
            files.append(path)
        db = folder / "storm-of-saruman.sqlite3"
        build_fixture_database(files, db)
        cls.db = CardDatabase(db)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(STORM, [
            DeckEntry(COMMANDER, 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], [COMMANDER])

    def _cast_enchantment(self, game, storm):
        self.assert_closed(game, storm)
        self.cast_for(game, "A", storm, reserve={"W": 1, "R": 1})
        self.settle(game)
        self.assertEqual("battlefield", game.state.cards[storm.object_id].zone)

    def _legendary_witness(self):
        game = self.session(7207319)
        storm = self.add(game.engine, STORM, zone="hand", ref="saruman-enchantment")
        third = self.add(game.engine, "Memnite", zone="hand", ref="saruman-third-spell")
        commander, = (card for card in game.state.cards.values() if card.owner == "A" and card.is_commander)
        self.prepare(game, mana={"C": 4, "U": 2, "W": 1, "R": 1})
        self.checkpoint(game)
        self._cast_enchantment(game, storm)
        self.cast_for(game, "A", commander, reserve={"R": 1})
        self.assertEqual(1, self.trigger_count(game, storm))
        self.resolve_top(game)
        game = self.replay(game, load=True)
        copied, = (item for item in game.state.stack if item.kind == "spell_copy")
        copiable = game.engine._spell_copy_characteristics(game.state.cards[copied.card_object_id])
        self.assertNotIn("Legendary", copiable["type_line"].split())
        self.settle(game)
        self.assertEqual("battlefield", game.state.cards[commander.object_id].zone)
        self.assertEqual("battlefield", game.state.cards[copied.card_object_id].zone)
        self.assertTrue(game.state.cards[copied.card_object_id].is_token)
        self.priority(game, "A")
        self.cast_for(game, "A", third)
        self.assertEqual(0, self.trigger_count(game, storm))
        self.settle(game)
        self.replay(game, load=True)

    def test_saruman_keeps_both_legendary_original_and_plain_token_on_the_second_cast(self):
        self._legendary_witness()

    def test_saruman_retargets_one_copy_without_counting_the_other_seats_cast(self):
        game = self.session(7207320)
        storm = self.add(game.engine, STORM, zone="hand", ref="saruman-retarget-source")
        spell = self.add(game.engine, "Shock", zone="hand", ref="saruman-controller-instant")
        foreign = self.add(game.engine, "Shock", seat="B", zone="hand", ref="saruman-opponent-instant")
        self.prepare(game, mana={"C": 4, "U": 2, "W": 1, "R": 1})
        game.state.players["B"].mana_pool["R"] = 1
        self.checkpoint(game)
        self._cast_enchantment(game, storm)
        self.cast_for(game, "B", foreign, ["D"])
        self.assertEqual(0, self.trigger_count(game, storm))
        self.settle(game)
        life = {seat: game.state.players[seat].life for seat in "BC"}
        self.cast_for(game, "A", spell, ["B"])
        self.assertEqual(1, self.trigger_count(game, storm))
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        game = self.replay(game, load=True)
        for seat in "BCD":
            self.assertIsNone(game.packet("pilot:" + seat, full=True)["decision"])
        choice = {"action_id": "choose", "targets": ["C"]}
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:D", choice).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        accepted = game.act("pilot:A", choice)
        self.assertTrue(accepted.ok, accepted.summary)
        copied, = (item for item in game.state.stack if item.kind == "spell_copy")
        self.assertEqual(["C"], copied.targets)
        self.settle(game)
        self.assertEqual({seat: total - 2 for seat, total in life.items()},
                         {seat: game.state.players[seat].life for seat in "BC"})
        self.replay(game, load=True)

    def test_saruman_requires_second_cast_and_nonlegendary_exception(self):
        from quorune.rules import stack_spell_copy_shapes
        from quorune.stack_spell_copy_model import PermanentSpellCopySpec

        exception = PermanentSpellCopySpec("second_cast_nonlegendary", schema_version=3)
        for original, expected in (("Instant", "Instant"), ("Legendary Sorcery", "Sorcery"),
                                   ("Kindred Instant — Shapeshifter", "Kindred Instant — Shapeshifter")):
            changed_type = stack_spell_copy_shapes.apply_permanent_spell_copy_exception(
                exception, {"type_line": original}
            )["type_line"]
            self.assertEqual(expected, changed_type)
        card = self.db.lookup(STORM, fuzzy=False)
        options = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        ir = compile_oracle_card(card, **options)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        trigger, = (node for node in ir.faces[0].nodes if node.event == "spell.cast")
        self.assertIn("stack.copy.permanent_spell.fixed_exception", trigger.capability_dependencies)
        changed = replace(card, oracle_text=card.oracle_text.replace("your second spell", "your third spell"))
        self.assertNotEqual("exact", compile_oracle_card(changed, **options).status)
        with patch.object(stack_spell_copy_shapes, "apply_permanent_spell_copy_exception", lambda spec, value: value):
            with self.assertRaisesRegex(AssertionError, "Legendary"):
                self._legendary_witness()
