from quorune.rules.capabilities import read_capability_registry_document
import unittest
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.multikicker_entry_return import TEMPLATE
from scripts.build_test_database import build_fixture_database


class AnthemTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = TemporaryDirectory()
        cls.temporary = tmp
        path = Path(tmp.name) / "anthem.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/precons-finish-cards.json",
                                ROOT / "tests/fixtures/multikicker-distinct-target-cards.json"], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        name = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("Anthem", [DeckEntry(name, 1, "commander"),
                                             DeckEntry("Plains", 30)], [name])

    def test_entry(self):
        for count in (0, 1, 2):
            game = self.session(390271 + count)
            source = self.add(game.engine, "Marshal's Anthem", zone="hand")
            cards = [self.add(game.engine, "Grizzly Bears", zone="graveyard", ref=f"bear-{i}")
                     for i in range(3)]
            foreign = self.add(game.engine, "Grizzly Bears", seat="B", zone="graveyard")
            self.assert_closed(game, source)
            self.prepare(game, mana={"W": 4 + 2 * count})
            game.state.config.semantic_policy = "trusted_only"
            self.checkpoint(game)
            self.priority(game, "A")
            offer = next(a for a in game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
                         if a["id"] == "cast:" + source.ref)
            option = next(o for o in offer["cost_options"] if ("+multikicker:" in o["id"]) == bool(count))
            result = game.act("pilot:A", {"action_id": offer["id"], "cost_option": option["id"],
                                          "multikicker_count": count, "pay": "auto"})
            self.assertTrue(result.ok, result.summary)
            pending = self.resolve(game)
            if count or pending:
                self.assertEqual("semantic.target", pending.kind)
                game = self.replay(game, load=True)
                for invalid in ([foreign.ref], [cards[0].ref] * 2, [c.ref for c in cards[:count + 1]]):
                    before = authoritative_state_hash(game.state)
                    self.assertFalse(game.act("pilot:A", {"action_id": "choose", "targets": invalid}).ok)
                    self.assertEqual(before, authoritative_state_hash(game.state))
                self.target(game, "A", [c.ref for c in cards[:count]])
                self.assertIsNone(self.resolve(game))
            self.assertEqual(["battlefield"] * count + ["graveyard"] * (3 - count),
                             [game.state.cards[c.object_id].zone for c in cards])
            self.replay(game, load=True)

    def test_multikicker_entry_limit_withdrawal(self):
        game = self.session(390274)
        card = self.add(game.engine, "Marshal's Anthem", zone="hand")
        import json
        from quorune.rules.capabilities import CapabilityRegistry
        capability = "casting.multikicker.fixed_mana"
        record = self.db.by_oracle_id(card.oracle_id)
        exact = compile_oracle_card(record, capability_registry=self.registry, capability_profile="commander_review")
        self.assertEqual("exact", exact.status, exact.material_residuals)
        self.assertIn(capability, {key for face in exact.faces for node in face.nodes
                                   for key in node.capability_closure})
        # Other readers reference this authority, so retain its graph identity.
        raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        row = next(entry for entry in raw["capabilities"] if entry["id"] == capability)
        row.update(status="blocked", blockers=["test withdrawal"])
        withheld = CapabilityRegistry(raw)
        withheld.mark_evidence_verified(self.registry.evidence_fingerprint)
        denied = compile_oracle_card(record, capability_registry=withheld, capability_profile="commander_review")
        self.assertNotEqual("exact", denied.status, (record.name, capability))
        changed = replace(record, oracle_text=record.oracle_text.replace("creature cards", "artifact cards"))
        self.assertTrue(compile_oracle_card(changed, capability_registry=self.registry).material_residuals)
        unlinked = replace(record, oracle_text=record.oracle_text.split("\n", 1)[1])
        self.assertTrue(compile_oracle_card(unlinked, capability_registry=self.registry).material_residuals)
        program, = (p for p in game.engine.semantics.programs_for_oracle(card.oracle_id)
                    if p.provenance.get("template_id") == TEMPLATE)
        deps = [d for d in program.capability_dependencies if d != "casting.multikicker.fixed_mana"]
        for mutation in (replace(program, target_schema={**program.target_schema, "owner_relation": "any"}),
                         replace(program, capability_dependencies=deps,
                                 capability_closure=self.registry.closure(deps, profile="commander_review").to_dict())):
            self.assertFalse(bind_semantic_program_runtime(
                mutation, capability_registry=self.registry, profile="commander_review")["strict"])
