from __future__ import annotations
from quorune.rules.capabilities import read_capability_registry_document

"""Focused unit, fail-closed, and replay tests for Sunderflock (p1_res2 row 2)."""

from dataclasses import replace
import json
import os
from pathlib import Path
import tempfile
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.object_predicate import ObjectQuerySpec
from quorune.oracle_ir import compile_oracle_card, generated_programs
from quorune.public_characteristic_aggregate_model import (
    CONTROLLED_SUBTYPE_MAXIMUM_MANA_VALUE_CAPABILITY,
    PUBLIC_STAT_AGGREGATE_CAPABILITY,
    PublicCharacteristicAggregateSpec,
)
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.self_cost_numeric_counts import self_cost_numeric_count_dependencies
from quorune.self_cast_reductions import CastReductionMetric, CastReductionMetricKind
from scripts.build_test_database import build_fixture_database

PINNED_DB = os.environ.get(
    "QUORUNE_PINNED_CARD_DB",
    r"F:\NullPriority-development\Format-Readiness-20261215\candidate287\catalog\cards.sqlite3",
)


def _extended_registry(base: CapabilityRegistry) -> CapabilityRegistry:
    raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
    template_cap = next(
        row for row in raw["capabilities"] if row["id"] == PUBLIC_STAT_AGGREGATE_CAPABILITY
    )
    raw["capabilities"] = [
        row for row in raw["capabilities"] if row["id"] != CONTROLLED_SUBTYPE_MAXIMUM_MANA_VALUE_CAPABILITY
    ]
    raw["capabilities"].append({
        **template_cap,
        "id": CONTROLLED_SUBTYPE_MAXIMUM_MANA_VALUE_CAPABILITY,
        "dependencies": [PUBLIC_STAT_AGGREGATE_CAPABILITY],
        "status": "trusted",
        "blockers": [],
    })
    extended = CapabilityRegistry(raw)
    extended.mark_evidence_verified(base.evidence_fingerprint)
    return extended


class SunderflockCompilerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.registry = load_default_capability_registry()
        cls.extended = _extended_registry(cls.registry)
        cls.db = CardDatabase(PINNED_DB)
        cls.addClassCleanup(cls.db.close)
        cls.record = cls.db.lookup("Sunderflock", fuzzy=False)

    def test_default_registry_fails_closed_on_missing_capability_and_trusts_bounce(self) -> None:
        default_ir = compile_oracle_card(
            self.record, capability_registry=self.registry, capability_profile="commander_review",
        )
        self.assertEqual("exact", default_ir.status, default_ir.material_residuals)
        raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        raw["capabilities"] = [
            row for row in raw["capabilities"] if row["id"] != CONTROLLED_SUBTYPE_MAXIMUM_MANA_VALUE_CAPABILITY
        ]
        stripped = CapabilityRegistry(raw)
        stripped.mark_evidence_verified(self.registry.evidence_fingerprint)
        ir = compile_oracle_card(
            self.record, capability_registry=stripped, capability_profile="commander_review",
        )
        self.assertEqual("partial", ir.status)
        n1, n2, n3 = ir.faces[0].nodes
        self.assertFalse(n1.exact)
        self.assertTrue(n2.exact)
        self.assertTrue(n3.exact)
        self.assertEqual(n3.template_id, "move-fixed-public-set-2ddf858f0f8d8379-v1")
        self.assertEqual(
            [r.blockers for r in ir.material_residuals],
            [(f"capability:missing:{CONTROLLED_SUBTYPE_MAXIMUM_MANA_VALUE_CAPABILITY}",)],
        )

    def test_sunderflock_extended_registry_compiles_and_binds_all_three_abilities(self) -> None:
        ir = compile_oracle_card(
            self.record, capability_registry=self.extended, capability_profile="commander_review",
        )
        self.assertEqual("exact", ir.status, ir.material_residuals)
        self.assertEqual((), ir.material_residuals)

        programs = generated_programs(
            self.db, self.record, capability_registry=self.extended, capability_profile="commander_review",
        )
        self.assertEqual(3, len(programs))
        for prog in programs:
            bound = bind_semantic_program_runtime(
                prog, capability_registry=self.extended, profile="commander_review",
            )
            self.assertTrue(bound["strict"], bound)
            self.assertEqual([], bound["blockers"])
        self.assertIn(CONTROLLED_SUBTYPE_MAXIMUM_MANA_VALUE_CAPABILITY, programs[0].capability_dependencies)
        self.assertIn(PUBLIC_STAT_AGGREGATE_CAPABILITY, programs[0].capability_dependencies)

    def test_schema_v6_aggregate_roundtrip_and_negative_mutations(self) -> None:
        query = ObjectQuerySpec(zones=("battlefield",), subtypes_all=("elemental",))
        spec = PublicCharacteristicAggregateSpec(
            "mana_value", "maximum", "source_controller", query, schema_version=6,
        )
        self.assertEqual(spec, PublicCharacteristicAggregateSpec.from_dict(spec.to_dict()))
        self.assertEqual(
            (PUBLIC_STAT_AGGREGATE_CAPABILITY, CONTROLLED_SUBTYPE_MAXIMUM_MANA_VALUE_CAPABILITY),
            spec.capability_dependencies,
        )
        metric = CastReductionMetric(
            kind=CastReductionMetricKind.PUBLIC_AGGREGATE, schema_version=3, aggregate=spec,
        )
        self.assertEqual(
            set(self_cost_numeric_count_dependencies(metric.to_dict())),
            {PUBLIC_STAT_AGGREGATE_CAPABILITY, CONTROLLED_SUBTYPE_MAXIMUM_MANA_VALUE_CAPABILITY},
        )
        for bad in (
            {"characteristic": "power"},
            {"reduction": "sum"},
            {"controller_relation": "source_opponents"},
            {"query": ObjectQuerySpec(zones=("battlefield",), types_all=("creature",)).to_dict()},
            {"query": ObjectQuerySpec(zones=("battlefield",), subtypes_all=("elemental",), types_all=("creature",)).to_dict()},
            {"query": ObjectQuerySpec(zones=("graveyard",), subtypes_all=("elemental",)).to_dict()},
        ):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                PublicCharacteristicAggregateSpec.from_dict({**spec.to_dict(), **bad})

    def test_sunderflock_adjacent_wordings_remain_unsupported(self) -> None:
        for old, new in (
            ("greatest mana value among Elementals you control", "total mana value among Elementals you control"),
            ("greatest mana value among Elementals you control", "greatest mana value among Elementals your opponents control"),
            ("return all non-Elemental creatures to their owners' hands", "return all non-Elemental permanents to their owners' hands"),
        ):
            with self.subTest(new=new):
                mut = replace(self.record, oracle_text=self.record.oracle_text.replace(old, new))
                ir = compile_oracle_card(
                    mut, capability_registry=self.extended, capability_profile="commander_review",
                )
                self.assertNotEqual("exact", ir.status)


class SunderflockReplayTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.temporary = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.temporary.cleanup)
        database = Path(cls.temporary.name) / "p1-res2a-sunderflock.sqlite3"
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
        cls.registry = _extended_registry(cls.base_registry)
        cls.deck = DeckDefinition(
            "Sunderflock Replay",
            [
                DeckEntry("Generic Bound Commander", 1, "commander"),
                DeckEntry("Generic Bound Plains", 20),
            ],
            ["Generic Bound Commander"],
        )

    def test_cast_uses_own_elemental_max_mv_bounces_non_elementals_and_replays(self) -> None:
        session = self.session(2026_1219_01)
        sunderflock = self.add(session.engine, "Sunderflock", zone="hand")
        own_elem = self.add(session.engine, "Tide Elemental Fixture", seat="A")
        opp_elem = self.add(session.engine, "Peak Elemental Fixture", seat="B")
        own_bear = self.add(session.engine, "Grizzly Bear Fixture", seat="A")
        opp_giant = self.add(session.engine, "Hill Giant Fixture", seat="B")
        self.assert_closed(session, sunderflock)

        # Own Elemental MV=4 reduces {7}{U}{U} to {3}{U}{U} (opponent's MV=7 must not reduce it).
        self.prepare(session, mana={"C": 3, "U": 2})
        self.checkpoint(session)
        self.cast(session, "A", sunderflock)
        self.assertEqual(0, sum(session.state.players["A"].mana_pool.values()))
        # Resolve creature spell (enters battlefield -> triggers cast-ETB) then trigger.
        self.assertIsNone(self.resolve_top(session))
        session = self.replay(session, load=True)
        self.assertIsNone(self.resolve(session))

        self.assertEqual("battlefield", session.state.cards[sunderflock.object_id].zone)
        self.assertEqual("battlefield", session.state.cards[own_elem.object_id].zone)
        self.assertEqual("battlefield", session.state.cards[opp_elem.object_id].zone)
        self.assertEqual("hand", session.state.cards[own_bear.object_id].zone)
        self.assertEqual("A", session.state.cards[own_bear.object_id].owner)
        self.assertEqual("hand", session.state.cards[opp_giant.object_id].zone)
        self.assertEqual("B", session.state.cards[opp_giant.object_id].owner)
        self.replay(session)

    def test_entering_without_casting_does_not_trigger_bounce(self) -> None:
        session = self.session(2026_1219_02)
        own_bear = self.add(session.engine, "Grizzly Bear Fixture", seat="A")
        sunderflock = self.add(session.engine, "Sunderflock", zone="battlefield")
        self.assert_closed(session, sunderflock)
        self.checkpoint(session)
        self.assertIsNone(self.resolve(session))
        self.assertEqual("battlefield", session.state.cards[own_bear.object_id].zone)
        self.replay(session)
