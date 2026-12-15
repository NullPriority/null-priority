"""A chosen creature type snapshots the caster's creatures for the same-turn grant."""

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
from quorune.resolution_characteristic_model import CHOSEN_CREATURE_TYPE_RESULT_FIELD, ChosenCreatureTypeResult
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database


CARD = "And They Shall Know No Fear"
COMMANDER = "Isamaru, Hound of Konda"


class AndTheyShallKnowNoFearTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        support = {
            "bound-effect-program-cards.json": {"Generic Bound Plains", "Generic Bound Body", "Grizzly Bears", "Murder"},
            "source-attack-alone-cards.json": {COMMANDER},
        }
        files = [ROOT / "tests/fixtures/and-they-shall-know-no-fear-cards.json"]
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
        db = folder / "and-they-shall-know-no-fear.sqlite3"
        build_fixture_database(files, db)
        cls.db = CardDatabase(db)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(CARD, [
            DeckEntry(COMMANDER, 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], [COMMANDER])

    def test_no_fear_protects_the_original_controlled_bears_until_cleanup(self):
        game = self.session(7006246)
        source = self.add(game.engine, CARD, zone="hand", ref="no-fear-spell")
        recipient = self.add(game.engine, "Grizzly Bears", ref="no-fear-original-bear")
        later = self.add(game.engine, "Grizzly Bears", zone="hand", ref="no-fear-late-bear")
        other = self.add(game.engine, "Generic Bound Body", ref="no-fear-other-type")
        foreign = self.add(game.engine, "Grizzly Bears", seat="B", ref="no-fear-other-controller")
        destroy = self.add(game.engine, "Murder", seat="B", zone="hand", ref="no-fear-destroy-response")
        self.assert_closed(game, source)
        self.prepare(game, mana={"C": 2, "W": 1, "G": 1})
        game.state.players["B"].mana_pool.update({"B": 2, "C": 1})
        self.checkpoint(game)
        self.cast_for(game, "A", source, reserve={"C": 1, "G": 1})
        decision = self.resolve(game)
        self.assertEqual(("semantic.choice", ["A"]), (decision.kind, decision.actors))
        before = authoritative_state_hash(game.state)
        command = {"action_id": "choose", "creature_type": "Bear"}
        self.assertFalse(game.act("pilot:B", command).ok)
        self.assertFalse(game.act("pilot:A", {**command, "creature_type": "artifact"}).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        game = self.replay(game, load=True)
        result = game.act("pilot:A", command)
        self.assertTrue(result.ok, result.summary)
        self.assertEqual((3, 2), tuple(game.engine._numeric_stat(recipient.object_id, stat)
                                       for stat in ("power", "toughness")))
        for card in (other, foreign):
            self.assertNotIn("indestructible", game.engine._combat_keywords(game.state.cards[card.object_id]))
        self.cast_for(game, "A", later)
        self.cast_for(game, "B", destroy, [recipient.ref])
        self.settle(game)
        self.assertEqual("battlefield", game.state.cards[recipient.object_id].zone)
        self.assertIn("indestructible", game.engine._combat_keywords(game.state.cards[recipient.object_id]))
        self.assertEqual("battlefield", game.state.cards[later.object_id].zone)
        self.assertEqual(2, game.engine._numeric_stat(later.object_id, "power"))
        self.assertNotIn("indestructible", game.engine._combat_keywords(game.state.cards[later.object_id]))
        turn = game.state.turn_sequence
        self.until(game, lambda current: current.state.turn_sequence > turn)
        self.assertEqual(2, game.engine._numeric_stat(recipient.object_id, "power"))
        self.assertNotIn("indestructible", game.engine._combat_keywords(game.state.cards[recipient.object_id]))
        self.replay(game, load=True)

    def test_no_fear_requires_the_controlled_chosen_creatures_and_original_grant(self):
        import _quorune_rules_native as native

        card = self.db.lookup(CARD, fuzzy=False)
        options = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        ir = compile_oracle_card(card, **options)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        effect, = ir.faces[0].nodes[0].effects
        scope = ChosenCreatureTypeResult.CONTROLLED_CREATURE_POWER_INDESTRUCTIBLE
        self.assertEqual(scope, ChosenCreatureTypeResult.from_effect(effect))
        with self.assertRaises(ValueError):
            ChosenCreatureTypeResult.from_effect({**effect, CHOSEN_CREATURE_TYPE_RESULT_FIELD: {
                "schema_version": 4, "result": scope.value,
            }})
        for old, new in (("Creatures you control", "Creatures your opponents control"),
                         ("gain indestructible", "gain hexproof"), ("+1/+0", "+1/+1")):
            changed = replace(card, oracle_text=card.oracle_text.replace(old, new))
            self.assertNotEqual(card.oracle_text, changed.oracle_text)
            compiled = compile_oracle_card(changed, **options)
            self.assertFalse(any(effect in node.effects for face in compiled.faces for node in face.nodes))
        with patch.object(native, "native_chosen_creature_type_result", return_value=None):
            self.assertNotEqual("exact", compile_oracle_card(card, **options).status)
