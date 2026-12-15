from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.compiler.live_battlefield_quantities import resolution_quantity
from quorune.deck import DeckDefinition, DeckEntry
from quorune.live_battlefield_quantity_model import LiveBattlefieldQuantitySpec
from quorune.object_predicate import ObjectQuerySpec
from quorune.oracle_ir import compile_oracle_card
from quorune.query_effect_amount_model import PublicQueryAmountSpec
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database
from test_granted_skulk import record


CARD = "Hylda's Crown of Winter"


class HyldasCrownCountedDrawTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "hyldas-crown.sqlite3"
        fixtures = ROOT / "tests/fixtures"
        build_fixture_database([
            fixtures / "bound-effect-program-cards.json",
            fixtures / "qualified-attack-cards.json",
            fixtures / "hyldas-crown-counted-draw-cards.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("Crown counted draw", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], [commander])

    def test_exact_artifact_and_neighboring_quantity_boundaries(self):
        options = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        card = self.db.lookup(CARD, fuzzy=False)
        ir = compile_oracle_card(card, **options)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        draw, = (node for node in ir.faces[0].nodes if any(e["op"] == "draw" for e in node.effects))
        self.assertIsNone(draw.target_schema)
        self.assertEqual(LiveBattlefieldQuantitySpec("source_opponents", ObjectQuerySpec(
            zones=("battlefield",), types_all=("creature",), tapped=True,
        )), PublicQueryAmountSpec.from_dict(draw.effects[0]["count"]).quantity)
        self.assertEqual(LiveBattlefieldQuantitySpec("source_opponents", ObjectQuerySpec(
            zones=("battlefield",), types_all=("land",), tapped=True,
        )), resolution_quantity("tapped lands your opponents control", source_name=CARD))
        text = "Draw a card for each tapped creature your opponents control or own."
        ir = compile_oracle_card(record(text, "Sorcery"), **options)
        self.assertNotEqual("exact", ir.status)

    def test_paid_sacrifice_draws_from_live_opponent_count_and_replays(self):
        game = self.session(4_808_293_333)
        crown = self.add(game.engine, CARD)
        response = self.add(game.engine, "Unsummon", seat="B", zone="hand")
        self.add(game.engine, "Island", seat="B")
        departing = self.add(game.engine, "Generic Bound Body", seat="B", ref="crown-departing")
        staying = self.add(game.engine, "Generic Bound Body", seat="C", ref="crown-staying")
        own = self.add(game.engine, "Generic Bound Body", ref="crown-own-tapped")
        land = self.add(game.engine, "Generic Bound Plains", seat="D", ref="crown-tapped-land")
        self.add(game.engine, "Generic Bound Body", seat="D", ref="crown-untapped")
        for permanent in (departing, staying, own, land):
            permanent.tapped = True
        self.assert_closed(game, crown)
        self.assert_closed(game, response)
        self.prepare(game, mana={"C": 3})
        self.checkpoint(game)
        self.priority(game, "A")
        decision = game.packet("pilot:A", full=True)["decision"]
        action, = (row for row in decision["ctx"]["legal"]["actions"]
                   if row["id"].startswith(f"activate:{crown.ref}:") and not row.get("target_schema"))
        command = {"action_id": action["id"], "pay": "manual", "payment": {"C": 3}}
        snapshot = authoritative_state_hash(game.state)
        rejected = game.act("pilot:A", {**command, "payment": {"C": 2}})
        self.assertFalse(rejected.ok)
        self.assertEqual(snapshot, authoritative_state_hash(game.state))
        activated = game.act("pilot:A", command)
        self.assertTrue(activated.ok, activated.summary)
        self.assertEqual("graveyard", game.state.cards[crown.object_id].zone)
        self.assertEqual([], game.state.stack[-1].targets)
        before_hand = set(game.state.players["A"].zones["hand"])

        self.cast_for(game, "B", response, [departing.ref])
        game = self.replay(game, load=True)
        self.resolve_top(game)
        self.assertEqual("hand", game.state.cards[departing.object_id].zone)
        self.assertEqual(before_hand, set(game.state.players["A"].zones["hand"]))
        self.assertIsNone(self.resolve(game))
        drawn, = set(game.state.players["A"].zones["hand"]) - before_hand
        for seat in "BCD":
            self.assertNotIn(game.state.cards[drawn].ref, json.dumps(game.packet(f"pilot:{seat}", full=True)))
        self.replay(game, load=True)
