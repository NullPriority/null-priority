"""Titania permits Forest land plays from the controller's own graveyard."""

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
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.semantic_runtime.action_permissions import (
    FOREST_PLAY_FROM_OWN_GRAVEYARD_HANDLER_ID, LAND_PLAY_FROM_OWN_GRAVEYARD_HANDLER_ID,
)
from scripts.build_test_database import build_fixture_database


SOURCE = "Titania, Nature's Force"
COMMANDER = "Generic Bound Commander"
FILLER = "Generic Bound Plains"


class TitaniaNaturesForceTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        support = json.loads((ROOT / "tests/fixtures/bound-effect-program-cards.json").read_bytes())
        support["cards"] = [row for row in support["cards"] if row["name"] in {COMMANDER, FILLER}]
        support["rulings"] = []
        filtered = folder / "bound-support.json"
        filtered.write_text(json.dumps(support), encoding="utf-8")
        db = folder / "titania.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/titania-natures-force-cards.json", filtered], db)
        cls.db = CardDatabase(db)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(SOURCE, [DeckEntry(COMMANDER, 1, "commander"),
                                             DeckEntry(FILLER, 30)], [COMMANDER])

    def _land_actions(self, game):
        self.priority(game, "A")
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        return {row["card"]: row["id"] for row in actions if row["id"].startswith("play-land:")}

    def test_titania_plays_an_owned_dual_forest_with_normal_quota_and_creates_the_elemental(self):
        game = self.session(7143756)
        source = self.add(game.engine, SOURCE, ref="titania-active-source")
        basic = self.add(game.engine, "Forest", zone="graveyard", ref="titania-own-forest")
        dual = self.add(game.engine, "Tropical Island", zone="graveyard", ref="titania-dual-forest")
        wrong = self.add(game.engine, "Island", zone="graveyard", ref="titania-nonforest")
        foreign = self.add(game.engine, "Forest", seat="B", zone="graveyard", ref="titania-opponent-forest")
        scenario.prepare_checkpoint(self, game, source)
        offered = self._land_actions(game)
        self.assertTrue({basic.ref, dual.ref} <= offered.keys())
        self.assertNotIn(wrong.ref, offered)
        self.assertNotIn(foreign.ref, offered)
        before = authoritative_state_hash(game.state)
        forged = {"action_id": f"play-land:{wrong.ref}", "from": "graveyard"}
        self.assertFalse(game.act("pilot:A", forged).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        accepted = game.act("pilot:A", {"action_id": offered[dual.ref]})
        self.assertTrue(accepted.ok, accepted.summary)
        self.assertEqual("battlefield", game.state.cards[dual.object_id].zone)
        self.assertEqual(1, self.trigger_count(game, source))
        game = self.replay(game, load=True)
        self.resolve_top(game)
        token, = (card for card in game.state.cards.values() if card.zone == "battlefield" and card.is_token)
        self.assertEqual("A", token.controller)
        self.assertEqual((5, 3), tuple(game.engine._numeric_stat(token.object_id, stat)
                                      for stat in ("power", "toughness")))
        self.assertNotIn(basic.ref, self._land_actions(game))
        self.replay(game, load=True)

    def test_titania_removal_withdraws_a_live_forest_offer_before_use(self):
        game = self.session(7143757)
        source = self.add(game.engine, SOURCE, ref="titania-removed-source")
        forest = self.add(game.engine, "Forest", zone="graveyard", ref="titania-withdrawn-forest")
        removal = self.add(game.engine, "Murder", seat="B", zone="hand", ref="titania-removal")
        self.prepare(game)
        game.state.players["B"].mana_pool.update({"C": 1, "B": 2})
        self.checkpoint(game)
        command = {"action_id": self._land_actions(game)[forest.ref]}
        self.cast_for(game, "B", removal, [source.ref])
        self.resolve_top(game)
        self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
        self.assertNotIn(forest.ref, self._land_actions(game))
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:A", command).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.replay(game, load=True)

    def test_titania_uses_the_distinct_forest_handler_and_exact_native_matcher(self):
        import _quorune_rules_native as native

        options = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        record = self.db.lookup(SOURCE, fuzzy=False)
        ir = compile_oracle_card(record, **options)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        handler, = (entry for node in ir.faces[0].nodes for entry in node.handlers)
        self.assertEqual(FOREST_PLAY_FROM_OWN_GRAVEYARD_HANDLER_ID, handler["handler_id"])
        changed = replace(record, oracle_text=record.oracle_text.replace("play Forests", "play lands"))
        broader = compile_oracle_card(changed, **options)
        self.assertTrue(any(entry["handler_id"] == LAND_PLAY_FROM_OWN_GRAVEYARD_HANDLER_ID
                            for node in broader.faces[0].nodes for entry in node.handlers))
        compiler = native.OutcomeTemplates

        class WithdrawForestPermission:
            def __getattr__(self, name):
                return getattr(compiler, name)

            def forest_play_from_own_graveyard_text(self, _):
                return False

        with patch.object(native, "OutcomeTemplates", WithdrawForestPermission()):
            self.assertNotEqual("exact", compile_oracle_card(record, **options).status)
