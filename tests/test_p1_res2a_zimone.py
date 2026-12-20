from __future__ import annotations
from quorune.rules.capabilities import read_capability_registry_document

"""Focused unit, fail-closed, and replay tests for Zimone, Infinite Analyst (p1_res2 row 4)."""

from dataclasses import replace
import json
import os
from pathlib import Path
import tempfile
import unittest

from common import ROOT, resolve_pinned_card_db
from inherited_composition_fixture import InheritedNativeFixture
from quorune.card_programs.adapters import compile_best_available_card_program
from quorune.card_programs.binding import bind_card_program_runtime
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.x_cost_spell_history import (
    FIRST_X_COST_STATIC_CAPABILITY,
    FIRST_X_COST_TRIGGER_CAPABILITY,
    record_x_cost_spell_cast,
    x_cost_spells_cast_this_turn,
)
from quorune.semantics import SemanticRegistry
from scripts.build_test_database import build_fixture_database

PINNED_DB = resolve_pinned_card_db()
FIXTURE_JSON = ROOT / "tests" / "fixtures" / "p1-res2a-cards.json"


def _zimone_extended_registry(base: CapabilityRegistry) -> CapabilityRegistry:
    raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
    t1 = next(row for row in raw["capabilities"] if row["id"] == "casting.cost.modifier.minimum_spell_power")
    t2 = next(row for row in raw["capabilities"] if row["id"] == "trigger.event.qualified_spell_ordinal")
    drop = {FIRST_X_COST_STATIC_CAPABILITY, FIRST_X_COST_TRIGGER_CAPABILITY}
    raw["capabilities"] = [row for row in raw["capabilities"] if row["id"] not in drop]
    raw["capabilities"].append({**t1, "id": FIRST_X_COST_STATIC_CAPABILITY, "status": "trusted", "blockers": []})
    raw["capabilities"].append({**t2, "id": FIRST_X_COST_TRIGGER_CAPABILITY, "status": "trusted", "blockers": []})
    extended = CapabilityRegistry(raw)
    extended.mark_evidence_verified(base.evidence_fingerprint)
    return extended


class ZimoneInfiniteAnalystCompilerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.registry = load_default_capability_registry()
        cls.extended = _zimone_extended_registry(cls.registry)
        cls.db = CardDatabase(PINNED_DB)
        cls.addClassCleanup(cls.db.close)
        cls.record = cls.db.lookup("Zimone, Infinite Analyst", fuzzy=False)

    def test_zimone_default_registry_fails_closed(self) -> None:
        registered_ir = compile_oracle_card(
            self.record, capability_registry=self.registry, capability_profile="commander_review",
        )
        self.assertEqual("exact", registered_ir.status, registered_ir.material_residuals)
        raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        drop = {FIRST_X_COST_STATIC_CAPABILITY, FIRST_X_COST_TRIGGER_CAPABILITY}
        changed = True
        while changed:
            changed = False
            for row in raw["capabilities"]:
                cid = row["id"]
                if cid not in drop and drop.intersection(row.get("dependencies", ())):
                    drop.add(cid)
                    changed = True
        raw["capabilities"] = [row for row in raw["capabilities"] if row["id"] not in drop]
        stripped = CapabilityRegistry(raw)
        stripped.mark_evidence_verified(self.registry.evidence_fingerprint)
        ir = compile_oracle_card(
            self.record, capability_registry=stripped, capability_profile="commander_review",
        )
        self.assertEqual("partial", ir.status)
        self.assertEqual(2, len(ir.faces[0].nodes))
        self.assertTrue(all(not n.exact for n in ir.faces[0].nodes))
        blockers = {b for r in ir.material_residuals for b in r.blockers}
        self.assertEqual(
            {
                f"capability:missing:{FIRST_X_COST_STATIC_CAPABILITY}",
                f"capability:missing:{FIRST_X_COST_TRIGGER_CAPABILITY}",
            },
            blockers,
        )

    def test_zimone_extended_registry_compiles_and_binds_strictly(self) -> None:
        ir = compile_oracle_card(
            self.record, capability_registry=self.extended, capability_profile="commander_review",
        )
        self.assertEqual("exact", ir.status, ir.material_residuals)
        cp = compile_best_available_card_program(
            self.db,
            self.record,
            semantic_registry=SemanticRegistry(include_builtin_packs=False),
            capability_registry=self.extended,
            capability_profile="commander_review",
        )
        binding = bind_card_program_runtime(cp, capability_registry=self.extended, profile="commander_review")
        self.assertTrue(binding["strict_capability_ready"], binding)
        self.assertEqual("capability_closed", binding["trust_basis"])

    def test_zimone_adjacent_wordings_remain_unsupported(self) -> None:
        for old, new in (
            ("on Zimone.", "on Alice."),
            ("costs {1} less", "costs {2} less"),
            ("for each +1/+1 counter on Zimone", "for each -1/-1 counter on Zimone"),
        ):
            mutated = replace(self.record, oracle_text=self.record.oracle_text.replace(old, new))
            ir = compile_oracle_card(
                mutated, capability_registry=self.extended, capability_profile="commander_review",
            )
            self.assertNotEqual("exact", ir.status, f"Unexpectedly compiled mutation: {old!r} -> {new!r}")


class ZimoneInfiniteAnalystReplayTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.temporary = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.temporary.cleanup)
        database = Path(cls.temporary.name) / "p1-res2a-zimone.sqlite3"
        build_fixture_database(
            [
                ROOT / "tests/fixtures/bound-effect-program-cards.json",
                ROOT / "tests/fixtures/p1-res2a-cards.json",
            ],
            database,
        )
        cls.db = CardDatabase(database)
        cls.addClassCleanup(cls.db.close)
        cls.base_registry = load_default_capability_registry()
        cls.registry = _zimone_extended_registry(cls.base_registry)
        cls.deck = DeckDefinition(
            "Zimone Replay",
            [
                DeckEntry("Generic Bound Commander", 1, "commander"),
                DeckEntry("Generic Bound Plains", 20),
            ],
            ["Generic Bound Commander"],
        )

    def _cast_action(self, session, seat: str, card_ref: str):
        pkt = session.packet(f"pilot:{seat}", full=True)
        for act in pkt["decision"]["ctx"]["legal"]["actions"]:
            if act.get("id") == f"cast:{card_ref}":
                return act
        return None

    def test_zimone_first_x_spell_reduction_trigger_and_non_x_independence_replay(self) -> None:
        session = self.session(2026_1219_41)
        zimone = self.add(session.engine, "Zimone, Infinite Analyst", seat="A", ref="zimone")
        zimone.counters["+1/+1"] = 2
        plain = self.add(session.engine, "Plain Sorcery Fixture", seat="A", zone="hand", ref="plain")
        first_x = self.add(session.engine, "X Hydra Fixture", seat="A", zone="hand", ref="hydra-1")
        second_x = self.add(session.engine, "X Hydra Fixture", seat="A", zone="hand", ref="hydra-2")
        self.assert_closed(session, zimone)
        self.prepare(session, mana={"U": 2, "G": 10})
        self.checkpoint(session)

        # 1. Non-{X} spell does NOT consume "first {X} spell" and does NOT trigger Zimone.
        cast_plain = self._cast_action(session, "A", plain.ref)
        self.assertIsNotNone(cast_plain)
        self.assertTrue(session.act("pilot:A", {
            "action_id": cast_plain["id"],
            "cost_option": cast_plain["cost_options"][0]["id"], "pay": "auto",
        }).ok)
        self.assertIsNone(self.resolve_top(session))
        self.assertEqual(0, x_cost_spells_cast_this_turn(session.state, "A"))
        self.assertEqual(2, zimone.counters.get("+1/+1", 0))

        # 2. First {X} spell gets {2} generic reduction from Zimone's 2 +1/+1 counters AND triggers +2 counters.
        cast_first = self._cast_action(session, "A", first_x.ref)
        self.assertIsNotNone(cast_first)
        g_before_first = session.state.players["A"].mana_pool.get("G", 0)
        res = session.act("pilot:A", {
            "action_id": cast_first["id"],
            "cost_option": cast_first["cost_options"][0]["id"],
            "x": 3, "pay": "auto",
        })
        self.assertTrue(res.ok, res.summary)
        # X=3 + {G} = {3}{G}, reduced by {2} from Zimone's 2 +1/+1 counters -> spends only 2 G (not 4 G)!
        self.assertEqual(g_before_first - 2, session.state.players["A"].mana_pool.get("G", 0))
        self.assertIsNone(self.resolve_top(session))
        self.assertIsNone(self.resolve_top(session))
        self.assertEqual(1, x_cost_spells_cast_this_turn(session.state, "A"))
        self.assertEqual(4, zimone.counters.get("+1/+1", 0))

        # 3. Second {X} spell the SAME turn gets NO reduction and does NOT trigger Zimone.
        cast_second = self._cast_action(session, "A", second_x.ref)
        self.assertIsNotNone(cast_second)
        g_before_second = session.state.players["A"].mana_pool.get("G", 0)
        res2 = session.act("pilot:A", {
            "action_id": cast_second["id"],
            "cost_option": cast_second["cost_options"][0]["id"],
            "x": 1, "pay": "auto",
        })
        self.assertTrue(res2.ok, res2.summary)
        # X=1 + {G} = {1}{G} with NO reduction -> spends full 2 G!
        self.assertEqual(g_before_second - 2, session.state.players["A"].mana_pool.get("G", 0))
        self.assertIsNone(self.resolve_top(session))
        self.assertEqual(2, x_cost_spells_cast_this_turn(session.state, "A"))
        self.assertEqual(4, zimone.counters.get("+1/+1", 0))
        self.replay(session)

    def test_zimone_mid_turn_entry_respects_prior_x_spell_cast(self) -> None:
        session = self.session(2026_1219_42)
        self.assertEqual(1, record_x_cost_spell_cast(session.state, "A", "{X}{G}"))
        zimone = self.add(session.engine, "Zimone, Infinite Analyst", seat="A", ref="zimone-late")
        zimone.counters["+1/+1"] = 3
        second_x = self.add(session.engine, "X Hydra Fixture", seat="A", zone="hand", ref="hydra-late")
        self.prepare(session, mana={"G": 6})
        self.checkpoint(session)

        cast_second = self._cast_action(session, "A", second_x.ref)
        self.assertIsNotNone(cast_second)
        self.assertFalse(cast_second["cost_options"][0].get("cost_reductions"))
        res = session.act("pilot:A", {
            "action_id": cast_second["id"],
            "cost_option": cast_second["cost_options"][0]["id"],
            "x": 1, "pay": "auto",
        })
        self.assertTrue(res.ok, res.summary)
        self.assertIsNone(self.resolve_top(session))
        self.assertEqual(3, zimone.counters.get("+1/+1", 0))
        self.replay(session)
