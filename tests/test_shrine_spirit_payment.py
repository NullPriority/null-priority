from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from dataclasses import replace

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import load_default_capability_registry
from quorune.record import authoritative_state_hash
from quorune.turn_step_owner import TURN_STEPS
from scripts.build_test_database import build_fixture_database


class ShrineSpiritPaymentTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "shrine-spirit-payment.sqlite3"
        build_fixture_database([
            ROOT / "tests/fixtures/bound-effect-program-cards.json",
            ROOT / "tests/fixtures/legendary-coattacker-draw-cards.json",
            ROOT / "tests/fixtures/shrine-spirit-payment-cards.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("Shrine spirit payment", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], [commander])

    def test_query_projection_preserves_payment_and_rejects_unbound_counts(self):
        from copy import deepcopy
        from quorune.compiler.public_query_effect_amounts import _fixed_shape_effects

        record = self.db.lookup("Go-Shintai of Shared Purpose", fuzzy=False)
        options = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        ir = compile_oracle_card(record, **options)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        node, = (n for n in ir.faces[0].nodes if n.event == "step.begin")
        raw, = node.effects
        projected, = _fixed_shape_effects(node.effects)
        self.assertEqual(raw["cost"], projected["cost"])
        self.assertEqual(1, projected["effects"][0]["quantity"])
        self.assertEqual(["shrine"], raw["effects"][0]["quantity"]["quantity"]["query"]["subtypes_all"])
        for key, value in (("coefficient", -1), ("schema_version", True)):
            with self.subTest(key=key):
                changed = deepcopy(raw)
                changed["effects"][0]["quantity"][key] = value
                self.assertIsNone(_fixed_shape_effects((changed,)))
        modified = replace(record, oracle_text=record.oracle_text.replace("Shrine you control", "Shrine you own"))
        self.assertTrue(compile_oracle_card(modified, **options).material_residuals)

    def test_decline_or_pay_and_count_controlled_shrines_on_resolution(self):
        for index, mode in enumerate(("decline", "pay", "removed")):
            with self.subTest(mode=mode):
                game = self.session(935531 + index)
                source = self.add(game.engine, "Go-Shintai of Shared Purpose")
                other = self.add(game.engine, "Honden of Infinite Rage")
                self.add(game.engine, "Honden of Infinite Rage", seat="C", ref="opponent-shrine")
                remove = self.add(game.engine, "Disenchant", seat="B", zone="hand")
                self.add(game.engine, "Generic Bound Plains", ref="payer-land")
                for i in range(2):
                    self.add(game.engine, "Generic Bound Plains", seat="B", ref=f"removal-land-{i}")
                self.assert_closed(game, source)
                self.prepare(game)
                game.state.phase, game.state.step = "postcombat_main", "main"
                game.state.phase_index = TURN_STEPS.index(("postcombat_main", "main"))
                self.checkpoint(game)
                self.until(game, lambda current: self.trigger_count(current, source) == 1)
                if mode == "removed":
                    self.cast_for(game, "B", remove, [other.ref])
                    self.resolve_top(game)
                    self.assertEqual("graveyard", game.state.cards[other.object_id].zone)
                decision = self.resolve(game)
                self.assertEqual(("semantic.choice", ["A"]), (decision.kind, decision.actors))
                game = self.replay(game, load=True)
                response = {"action_id": "choose", "pay": mode != "decline"}
                before = authoritative_state_hash(game.state)
                self.assertFalse(game.act("pilot:B", response).ok)
                self.assertEqual(before, authoritative_state_hash(game.state))
                result = game.act("pilot:A", response)
                self.assertTrue(result.ok, result.summary)
                self.assertIsNone(self.resolve(game))
                tokens = [card for card in game.state.cards.values() if card.zone == "battlefield" and card.is_token]
                self.assertEqual({"decline": 0, "pay": 2, "removed": 1}[mode], len(tokens))
                self.assertTrue(all(card.controller == "A" and card.printed_name == "Spirit Token" for card in tokens))
                self.replay(game, load=True)
