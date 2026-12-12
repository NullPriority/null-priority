"""A committed Station unlocks Inspirit's one-target combat counter choice."""

import json
import unittest
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from common import ROOT
from station_symbol_fixture import StationSymbolFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.combat_artifact_counter_choice import CAPABILITY, artifact_counter_choice_schema
from scripts.build_test_database import build_fixture_database


SOURCE = "Inspirit, Flagship Vessel"
COMMANDER = "Generic Bound Commander"
FILLER = "Generic Bound Plains"


class InspiritFlagshipVesselTests(StationSymbolFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        support = json.loads((ROOT / "tests/fixtures/bound-effect-program-cards.json").read_bytes())
        support["cards"] = [row for row in support["cards"] if row["name"] in {COMMANDER, FILLER}]
        support["rulings"] = []
        filtered = folder / "bound-support.json"
        filtered.write_text(json.dumps(support), encoding="utf-8")
        db = folder / "inspirit.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/inspirit-flagship-vessel-cards.json", filtered], db)
        cls.db = CardDatabase(db)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(SOURCE, [DeckEntry(COMMANDER, 1, "commander"),
                                             DeckEntry(FILLER, 30)], [COMMANDER])

    def test_inspirit_committed_station_offers_an_other_artifact_and_resolves_both_counter_choices(self):
        for mode in ("no_station", "no_target", "plus", "charge"):
            with self.subTest(mode=mode):
                game = self.session(7163640 + len(mode))
                source = self.add(game.engine, SOURCE, ref="inspirit-ship")
                worker = self.add(game.engine, "Grizzly Bears", ref="inspirit-worker")
                artifact = self.add(game.engine, "Sol Ring", seat="B", ref="inspirit-foreign-artifact")
                self.assert_closed(game, source)
                self.prepare(game)
                self.checkpoint(game)
                if mode != "no_station":
                    self.station(game, source, worker)
                    self.assertEqual(2, game.state.cards[source.object_id].counters["charge"])

                self.until(game, lambda state: state.state.step == "beginning_combat")
                if mode == "no_station":
                    self.assertEqual(0, self.trigger_count(game, source))
                    self.assertEqual("priority", game.state.pending_decision.kind)
                    self.replay(game, load=True)
                    continue

                self.until(game, lambda state: state.state.pending_decision is not None
                           and state.state.pending_decision.kind == "semantic.target")
                before = authoritative_state_hash(game.state)
                result = game.act("pilot:A", {"action_id": "choose", "targets": [source.ref]})
                self.assertFalse(result.ok)
                self.assertEqual(before, authoritative_state_hash(game.state))
                self.target(game, "A", [] if mode == "no_target" else [artifact.ref])
                decision = self.resolve(game)
                if mode == "no_target":
                    self.assertIsNone(decision)
                    self.assertEqual({}, game.state.cards[artifact.object_id].counters)
                    self.replay(game, load=True)
                    continue

                self.assertIsNotNone(decision)
                self.assertEqual(("semantic.choice", ["A"]), (decision.kind, decision.actors))
                options = game.packet("pilot:A", full=True)["decision"]["ctx"]["options"]
                self.assertEqual({"plus", "charge"}, {option["id"] for option in options})
                game = self.replay(game, load=True)
                self.choose(game, choice=mode)
                self.settle(game)
                expected = {"+1/+1": 1} if mode == "plus" else {"charge": 2}
                self.assertEqual(expected, game.state.cards[artifact.object_id].counters)
                self.assertEqual({"charge": 2}, game.state.cards[source.object_id].counters)
                self.replay(game, load=True)

    def test_inspirit_requires_the_exact_optional_artifact_and_printed_counter_modes(self):
        import _quorune_rules_native as native

        card = self.db.lookup(SOURCE, fuzzy=False)
        options = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        ir = compile_oracle_card(card, **options)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        trigger, = (node for node in ir.faces[0].nodes if CAPABILITY in node.capability_dependencies)
        self.assertEqual(artifact_counter_choice_schema(), trigger.target_schema)
        changed = replace(card, oracle_text=card.oracle_text.replace("two charge counters", "three charge counters"))
        mutated = compile_oracle_card(changed, **options)
        self.assertFalse(any(CAPABILITY in node.capability_dependencies for node in mutated.faces[0].nodes))
        compiler = native.OutcomeTemplates

        class WithdrawCombatArtifactCounterChoice:
            def __getattr__(self, name):
                return getattr(compiler, name)

            def combat_other_artifact_counter_choice_text(self, _):
                return False

        with patch.object(native, "OutcomeTemplates", WithdrawCombatArtifactCounterChoice()):
            self.assertNotEqual("exact", compile_oracle_card(card, **options).status)
