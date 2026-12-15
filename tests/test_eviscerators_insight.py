"""Both casting origins require the same artifact-or-creature sacrifice."""

import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.flashback import FLASHBACK_CAST_ANNOTATION, FLASHBACK_CAST_OPTION_ID
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database


INSIGHT = "Eviscerator's Insight"
COMMANDER = "Isamaru, Hound of Konda"


class EvisceratorsInsightTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        support = {
            "bound-effect-program-cards.json": {"Generic Bound Plains", "Grizzly Bears"},
            "source-attack-alone-cards.json": {COMMANDER},
            "activation-result-views-cards.json": {"Sol Ring"},
        }
        files = [ROOT / "tests/fixtures/eviscerators-insight-cards.json"]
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
        db = folder / "eviscerators-insight.sqlite3"
        build_fixture_database(files, db)
        cls.db = CardDatabase(db)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(INSIGHT, [
            DeckEntry(COMMANDER, 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], [COMMANDER])

    def test_eviscerators_insight_pays_sacrifice_on_both_origin_paths(self):
        game = self.session(4463335)
        spell = self.add(game.engine, INSIGHT, zone="hand", ref="insight-original")
        artifact = self.add(game.engine, "Sol Ring", ref="insight-artifact-price")
        creature = self.add(game.engine, "Grizzly Bears", ref="insight-creature-price")
        land = self.add(game.engine, "Generic Bound Plains", ref="insight-invalid-land")
        foreign = self.add(game.engine, "Grizzly Bears", seat="B", ref="insight-foreign-creature")
        self.assert_closed(game, spell)
        self.prepare(game, mana={"C": 5, "B": 2})
        self.checkpoint(game)
        for mode, price, amount, destination in (
            ("normal", artifact, 1, "graveyard"),
            (FLASHBACK_CAST_OPTION_ID, creature, 4, "exile"),
        ):
            self.priority(game, "A")
            current = game.state.cards[spell.object_id]
            actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
            offer, = (row for row in actions if row.get("card") == current.ref and
                      any(option["id"] == mode for option in row.get("cost_options", ())))
            option, = (entry for entry in offer["cost_options"] if entry["id"] == mode)
            legal = option["choice_schema"]["sacrifice_cards"]["legal_refs"]
            self.assertIn(price.ref, legal)
            self.assertNotIn(land.ref, legal)
            self.assertNotIn(foreign.ref, legal)
            command = {"action_id": offer["id"], "cost_option": mode, "sacrifice_cards": [price.ref],
                       "pay": "manual", "payment": {"C": amount, "B": 1}}
            before = authoritative_state_hash(game.state)
            for invalid in ([], [land.ref], [foreign.ref]):
                result = game.act("pilot:A", {**command, "sacrifice_cards": invalid})
                self.assertFalse(result.ok)
                self.assertEqual(before, authoritative_state_hash(game.state))
            result = game.act("pilot:A", command)
            self.assertTrue(result.ok, result.summary)
            self.assertEqual("graveyard", game.state.cards[price.object_id].zone)
            if mode == FLASHBACK_CAST_OPTION_ID:
                self.assertIs(True, game.state.cards[spell.object_id].annotations[FLASHBACK_CAST_ANNOTATION])
            hand = len(game.state.players["A"].zones["hand"])
            game = self.replay(game, load=True)
            self.settle(game)
            self.assertEqual(destination, game.state.cards[spell.object_id].zone)
            self.assertEqual(hand + 2, len(game.state.players["A"].zones["hand"]))
        self.replay(game, load=True)

    def test_eviscerators_insight_keeps_closed_flashback_and_sacrifice_surfaces(self):
        import _quorune_rules_native as native

        card = self.db.lookup(INSIGHT, fuzzy=False)
        options = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        ir = compile_oracle_card(card, **options)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        self.assertEqual(("resolve", "cast.cost"), tuple(node.event for node in ir.faces[0].nodes))
        matcher = native.native_sacrifice_with_mana_flashback_price
        self.assertFalse(matcher("As an additional cost to cast this spell, sacrifice a land."))
        with patch.object(native, "native_sacrifice_with_mana_flashback_price", return_value=False):
            self.assertNotEqual("exact", compile_oracle_card(card, **options).status)
