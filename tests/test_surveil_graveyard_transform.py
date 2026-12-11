import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.graveyard_threshold_transform import CAPABILITY
from scripts.build_test_database import build_fixture_database


class SurveilGraveyardTransformTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / "surveil-graveyard-transform.sqlite3"
        fixtures = ROOT / "tests/fixtures"
        build_fixture_database([
            fixtures / "bound-effect-program-cards.json", fixtures / "surveil-graveyard-transform-cards.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Search and transform", [
            DeckEntry("Generic Bound Commander", 1, "commander"),
            DeckEntry("Generic Bound Plains", 30),
        ], ["Generic Bound Commander"])

    def reach_search_upkeep(self, game, source):
        def ready(session):
            return ((session.state.active_player, session.state.step) == ("A", "upkeep")
                    and any(item.source_object_id == source.object_id for item in session.state.stack))

        def reached_or_cleanup(session):
            decision = session.state.pending_decision
            return ready(session) or (decision is not None and decision.kind == "cleanup.discard")

        for _ in range(len(game.state.turn_order) + 1):
            self.until(game, reached_or_cleanup)
            if ready(game):
                return
            seat, = game.state.pending_decision.actors
            context = game.packet("pilot:" + seat, full=True)["decision"]["ctx"]
            selected = [row["id"] for row in context["hand"][:context["count"]]]
            result = game.act("pilot:" + seat, {"action_id": "discard", "cards": selected})
            self.assertTrue(result.ok, result.summary)
        self.fail("Search for Azcanta did not trigger at its next ordinary upkeep")

    def test_search_checks_the_graveyard_after_the_surveil_choice(self):
        for mode in ("keep", "put", "departed"):
            with self.subTest(mode=mode):
                game = self.session(70127081)
                source = self.add(game.engine, "Search for Azcanta // Azcanta, the Sunken Ruin")
                for index in range(6):
                    self.add(game.engine, "Grizzly Bears", zone="graveyard", ref=f"azcanta-graveyard-{index}")
                if mode == "departed":
                    removal = self.add(game.engine, "Disenchant", seat="B", zone="hand")
                    for index in range(2):
                        self.add(game.engine, "Generic Bound Plains", seat="B", ref=f"azcanta-removal-mana-{index}")
                self.assert_closed(game, source)
                self.prepare(game, active="D", actor="D")
                top = self.add(game.engine, "Grizzly Bears", zone="library", ref="azcanta-current-top")
                self.checkpoint(game)
                self.reach_search_upkeep(game, source)
                if mode == "departed":
                    self.cast_for(game, "B", removal, [source.ref])
                    self.resolve_top(game)
                pending = self.resolve(game)
                self.assertEqual(("semantic.choice", ["A"]), (pending.kind, pending.actors))
                self.assertNotIn(top.ref, json.dumps(game.packet("pilot:B", full=True)))
                game = self.replay(game, load=True)
                top_refs, grave_refs = ([top.ref], []) if mode == "keep" else ([], [top.ref])
                command = {"action_id": "choose", "cards": {"top": top_refs, "graveyard": grave_refs}}
                self.assertTrue(game.act("pilot:A", command).ok)
                if mode == "put":
                    pending = game.state.pending_decision
                    self.assertEqual(("semantic.choice", ["A"]), (pending.kind, pending.actors))
                    self.assertEqual(7, len(game.state.players["A"].zones["graveyard"]))
                    game = self.replay(game, load=True)
                    decision = {"action_id": "choose", "choice": "apply"}
                    before = authoritative_state_hash(game.state)
                    self.assertFalse(game.act("pilot:B", decision).ok)
                    self.assertEqual(before, authoritative_state_hash(game.state))
                    result = game.act("pilot:A", decision)
                    self.assertTrue(result.ok, result.summary)
                else:
                    self.assertEqual("priority", game.state.pending_decision.kind)
                current = game.state.cards[source.object_id]
                self.assertEqual("graveyard" if mode == "departed" else "battlefield", current.zone)
                self.assertEqual(int(mode == "put"), current.transform_count)
                if mode == "put":
                    self.assertEqual("Azcanta, the Sunken Ruin", game.engine._effective_card_data(current)["name"])
                game = self.replay(game, load=True)

    def test_search_requires_the_exact_upkeep_and_transform_capability(self):
        record = self.db.by_oracle_id("f74c4d96-bc4a-4d32-9519-a753d192144e")
        options = {"capability_profile": "commander_review"}
        ir = compile_oracle_card(record, capability_registry=self.registry, **options)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        raw = json.loads((ROOT / "quorune/rules/capability-registry.json").read_bytes())
        raw["capabilities"] = [item for item in raw["capabilities"] if item["id"] != CAPABILITY]
        withheld = CapabilityRegistry(raw)
        withheld.mark_evidence_verified(self.registry.evidence_fingerprint)
        result = compile_oracle_card(record, capability_registry=withheld, **options)
        self.assertNotEqual("exact", result.status)

    def test_search_cannot_ignore_the_post_surveil_graveyard(self):
        test = type(self)("test_search_checks_the_graveyard_after_the_surveil_choice")
        with patch("_quorune_rules_native.native_surveil_graveyard_transform_ready", return_value=False):
            result = test.run()
        self.assertEqual(1, len(result.failures), result.errors)
        self.assertFalse(result.errors)
