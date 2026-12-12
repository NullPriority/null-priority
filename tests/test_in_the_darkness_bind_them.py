"""Saga IV changes the selected opponent creatures before the ordinary Ring choice."""

import json
import unittest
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
from quorune.rules.targeted_control_set import saga_control_and_ring_effects, targeted_control_set_schema
from scripts.build_test_database import build_fixture_database


SAGA = "In the Darkness Bind Them"
COMMANDER = "Isamaru, Hound of Konda"


class InTheDarknessBindThemTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        support = {
            "bound-effect-program-cards.json": {"Generic Bound Plains", "Grizzly Bears"},
            "source-attack-alone-cards.json": {COMMANDER},
            "shared-card-records.json": {"Generic Reflexive Lore"},
        }
        files = [ROOT / "tests/fixtures/in-the-darkness-bind-them-cards.json"]
        for basename, names in support.items():
            data = json.loads((ROOT / "tests/fixtures" / basename).read_bytes())
            rows = data["cards"]
            if isinstance(rows, dict):
                rows = rows.values()
            cards = [row for row in rows if row.get("name") in names]
            assert names == {row["name"] for row in cards}
            ids = {row["oracle_id"] for row in cards}
            data["cards"] = cards
            data["rulings"] = [row for row in data.get("rulings", ()) if row["oracle_id"] in ids]
            path = folder / basename
            path.write_text(json.dumps(data), encoding="utf-8")
            files.append(path)
        db = folder / "in-the-darkness-bind-them.sqlite3"
        build_fixture_database(files, db)
        cls.db = CardDatabase(db)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(SAGA, [
            DeckEntry(COMMANDER, 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], [COMMANDER])

    def test_saga_iv_per_opponent_targets_are_controlled_and_untapped_before_the_ring(self):
        for select in (False, True):
            with self.subTest(select=select):
                game = self.session(1843423 + select)
                saga = self.add(game.engine, SAGA, ref="darkness-saga")
                saga.counters["lore"] = 3
                lore = self.add(game.engine, "Generic Reflexive Lore", zone="hand", ref="darkness-lore-spell")
                own = self.add(game.engine, "Grizzly Bears", ref="darkness-controlled-creature")
                from_b = self.add(game.engine, "Grizzly Bears", seat="B", ref="darkness-opponent-b")
                other_b = self.add(game.engine, "Grizzly Bears", seat="B", ref="darkness-opponent-b-second")
                from_c = self.add(game.engine, "Grizzly Bears", seat="C", ref="darkness-opponent-c")
                from_b.tapped = from_c.tapped = True
                self.assert_closed(game, saga)
                self.prepare(game)
                self.checkpoint(game)
                self.cast_for(game, "A", lore, [saga.ref])
                self.resolve_top(game)
                self.until(game, lambda current: current.state.pending_decision.kind == "semantic.target")
                self.assertEqual(4, game.state.cards[saga.object_id].counters["lore"])
                before = authoritative_state_hash(game.state)
                for invalid in ([own.ref], [from_b.ref, other_b.ref]):
                    result = game.act("pilot:A", {"action_id": "choose", "targets": invalid})
                    self.assertFalse(result.ok)
                    self.assertEqual(before, authoritative_state_hash(game.state))
                self.target(game, "A", [from_b.ref, from_c.ref] if select else [])
                game = self.replay(game, load=True)
                decision = self.resolve(game)
                self.assertEqual(("semantic.choice", ["A"]), (decision.kind, decision.actors))
                for source, original in ((from_b, "B"), (from_c, "C")):
                    current = game.state.cards[source.object_id]
                    self.assertEqual("A" if select else original, current.controller)
                    self.assertEqual(not select, current.tapped)
                    self.assertEqual(select, "haste" in game.engine._combat_keywords(current))
                chosen = from_b if select else own
                result = game.act("pilot:A", {"action_id": "choose", "objects": [chosen.ref]})
                self.assertTrue(result.ok, result.summary)
                self.settle(game)
                self.assertEqual("graveyard", game.state.cards[saga.object_id].zone)
                self.replay(game, load=True)

    def test_saga_iv_preserves_its_targeted_control_set_and_terminal_ring_result(self):
        import _quorune_rules_native as native

        card = self.db.lookup(SAGA, fuzzy=False)
        options = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        ir = compile_oracle_card(card, **options)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        fourth, = (node for node in ir.faces[0].nodes if node.event == "saga.chapter.4")
        self.assertEqual((saga_control_and_ring_effects(), targeted_control_set_schema(per_opponent=True)),
                         (fourth.effects, fourth.target_schema))
        compiler = native.OutcomeTemplates

        class WithdrawSagaControl:
            def __getattr__(self, name):
                return getattr(compiler, name)

            def saga_control_each_opponent_ring_text(self, _):
                return False

        with patch.object(native, "OutcomeTemplates", WithdrawSagaControl()):
            self.assertNotEqual("exact", compile_oracle_card(card, **options).status)
