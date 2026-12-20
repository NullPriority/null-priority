"""Ominous Cemetery costs and owner-directed movement."""
from quorune.rules.capabilities import read_capability_registry_document
import json
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.target_recipient_results import target_recipient_result_runtime_dependencies
from scripts.build_test_database import build_fixture_database


class CemeteryTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / "cemetery.sqlite3"
        fixtures = ROOT / "tests/fixtures"
        build_fixture_database([fixtures / "bound-effect-program-cards.json",
                                fixtures / "precons-wave3-cards.json"], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Cemetery", [DeckEntry("Generic Bound Commander", 1, "commander"),
                                              DeckEntry("Generic Bound Plains", 30)], ["Generic Bound Commander"])

    def test_owner_dependency(self):
        card = self.db.lookup("Ominous Cemetery")
        self.assertEqual("d002391f-1dad-4966-ac36-56cc3ec015b2", card.oracle_id)
        dependency = "zone.single_owner_move.fixed_destination"
        ir = compile_oracle_card(card, capability_registry=self.registry, capability_profile="commander_review")
        self.assertEqual("exact", ir.status, ir.material_residuals)
        self.assertIn(dependency, ir.faces[0].nodes[1].capability_closure)
        raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        owner = next(row for row in raw["capabilities"] if row["id"] == dependency)
        self.assertEqual("trusted", owner["status"])
        owner["status"] = "blocked"
        withheld = CapabilityRegistry(raw)
        withheld.mark_evidence_verified(self.registry.evidence_fingerprint)
        denied = compile_oracle_card(card, capability_registry=withheld, capability_profile="commander_review")
        self.assertNotEqual("exact", denied.status, dependency)
        mana, shuffle = ir.faces[0].nodes
        self.assertEqual("mana_ability", mana.kind)
        self.assertEqual([{"op": "shuffle_into_library", "card": "$target.0"}], list(shuffle.effects))
        changed = replace(card, oracle_text=card.oracle_text.replace("owner shuffles", "controller shuffles"))
        self.assertNotEqual("exact", compile_oracle_card(changed, capability_registry=self.registry,
                                                       capability_profile="commander_review").status)

    def test_exile_and_shuffle(self):
        game = self.session(327291)
        game.state.config.semantic_policy = "trusted_only"
        land = self.add(game.engine, "Ominous Cemetery")
        bear = self.add(game.engine, "Generic Bound Body", seat="B")
        game.engine.change_control(bear.object_id, "C", reason="Separate owner from controller")
        self.assert_closed(game, land)
        self.prepare(game, mana={"C": 5})
        self.checkpoint(game)
        command = {"action_id": f"activate:{land.ref}:ab2", "targets": [bear.ref], "pay": "auto"}
        for pilot, attempt in (("B", command), ("A", dict(command, targets=[land.ref])),
                               ("A", dict(command, pay="manual", payment={"C": 4}))):
            before = authoritative_state_hash(game.state)
            self.assertFalse(game.act("pilot:" + pilot, attempt).ok)
            self.assertEqual(before, authoritative_state_hash(game.state))
        result = game.act("pilot:A", command)
        self.assertTrue(result.ok, result.summary)
        self.assertEqual("exile", game.state.cards[land.object_id].zone)
        self.assertEqual("battlefield", game.state.cards[bear.object_id].zone)
        program = game.engine.semantics.get(game.state.stack[-1].semantic_key)
        with self.assertRaises(ValueError):
            target_recipient_result_runtime_dependencies(replace(program, handlers=()))
        self.resolve(game)
        moved = game.state.cards[bear.object_id]
        self.assertEqual(("B", "library"), (moved.owner, moved.zone))
        self.assertIn(bear.object_id, game.state.players["B"].zones["library"])
        self.replay(game, load=True)
