"""Compiler, fail-closed, runtime, and replay tests for Bringer of the Last Gift (P1)."""
from __future__ import annotations
from quorune.rules.capabilities import read_capability_registry_document

import json
from pathlib import Path
import sqlite3
import tempfile
import unittest

from common import ROOT
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card, generated_programs
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.semantic_runtime.mass_sacrifice_reanimate_prior import (
    MASS_SAC_REANIMATE_PRIOR_CAPABILITY,
    MASS_SAC_REANIMATE_PRIOR_MECHANIC,
    MASS_SAC_REANIMATE_PRIOR_OPERATION,
    MASS_SAC_REANIMATE_PRIOR_TEMPLATE,
    mass_sac_reanimate_prior_node_capabilities,
)
from scripts.build_test_database import build_fixture_database
import test_compound_damage_recipients as controls

PINNED_DB = r"F:\NullPriority-development\Format-Readiness-20261215\candidate287\catalog\cards.sqlite3"
DEFAULT_REGISTRY = load_default_capability_registry()


def _build_extended_registry() -> CapabilityRegistry:
    raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
    template = next(c for c in raw["capabilities"] if c["id"] == "zone.shuffle.whole_graveyard")
    entry = {
        "id": MASS_SAC_REANIMATE_PRIOR_CAPABILITY,
        "version": 1,
        "status": "trusted",
        "blockers": [],
        "dependencies": [
            "trigger.condition.source_entry_cast",
            "zone.change.destination_replacement",
        ],
        "official_rules": ["101.4", "400.7", "608.2b", "701.17a"],
        "supported_profiles": ["traditional", "commander_duel", "commander_review"],
        "required_evidence": ["positive", "negative", "interaction", "multiplayer", "privacy", "replay"],
        "implementation_components": [
            "quorune.semantic_runtime.mass_sacrifice_reanimate_prior.MassSacrificeReanimatePriorHandler",
            "quorune.semantic_runtime.mass_sacrifice_reanimate_prior.execute_mass_sac_reanimate_prior",
            "quorune.semantic_runtime.mass_sacrifice_reanimate_prior.mass_sac_reanimate_prior_template",
        ],
    }
    for key, value in template.items():
        entry.setdefault(key, value)
    raw["capabilities"] = [c for c in raw["capabilities"] if c["id"] != MASS_SAC_REANIMATE_PRIOR_CAPABILITY]
    raw["capabilities"].append(entry)
    reg = CapabilityRegistry(raw)
    reg.mark_evidence_verified(DEFAULT_REGISTRY.evidence_fingerprint)
    return reg


def _load_card_fixture(name: str) -> dict:
    con = sqlite3.connect(PINNED_DB)
    con.row_factory = sqlite3.Row
    row = con.execute("SELECT * FROM cards WHERE name = ? LIMIT 1", (name,)).fetchone()
    con.close()
    cols = set(row.keys())
    card = dict(json.loads(row["raw_json"]))
    for key in ("oracle_id", "name", "mana_cost", "type_line", "oracle_text", "layout", "mana_value", "cmc", "power", "toughness", "loyalty"):
        if key in cols and row[key] is not None:
            card.setdefault(key, row[key])
    card.setdefault("cmc", float(row["mana_value"]) if "mana_value" in cols and row["mana_value"] is not None else 0.0)
    for key in ("colors", "color_identity", "keywords"):
        if key in cols and row[key] is not None:
            val = row[key]
            card.setdefault(key, json.loads(val) if isinstance(val, str) else list(val))
    card.setdefault("produced_mana", [])
    card.setdefault("legalities", {"commander": "legal"})
    return card


class BringerCompilerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.ext_reg = _build_extended_registry()
        cls.db = CardDatabase(PINNED_DB)
        cls.addClassCleanup(cls.db.close)

    def test_p1_bringer_default_registry_fails_closed(self) -> None:
        rec = self.db.lookup("Bringer of the Last Gift", fuzzy=False)
        default_ir = compile_oracle_card(
            rec, capability_registry=DEFAULT_REGISTRY, capability_profile="commander_review",
        )
        self.assertEqual(default_ir.status, "exact", [(r.kind, r.text) for f in default_ir.faces for r in f.residuals])
        raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        raw["capabilities"] = [c for c in raw["capabilities"] if c["id"] != MASS_SAC_REANIMATE_PRIOR_CAPABILITY]
        stripped = CapabilityRegistry(raw)
        stripped.mark_evidence_verified(DEFAULT_REGISTRY.evidence_fingerprint)
        ir = compile_oracle_card(
            rec, capability_registry=stripped, capability_profile="commander_review",
        )
        self.assertNotEqual(ir.status, "exact")
        self.assertTrue(any(r.kind == "dependency_contract" for f in ir.faces for r in f.residuals))

    def test_p1_bringer_extended_registry_exact_and_strict(self) -> None:
        rec = self.db.lookup("Bringer of the Last Gift", fuzzy=False)
        ir = compile_oracle_card(
            rec, capability_registry=self.ext_reg, capability_profile="commander_review",
        )
        self.assertEqual(ir.status, "exact", [(r.kind, r.text) for f in ir.faces for r in f.residuals])
        programs = generated_programs(
            self.db, rec, capability_registry=self.ext_reg, capability_profile="commander_review",
        )
        self.assertEqual(len(programs), 2)
        self.assertIn(MASS_SAC_REANIMATE_PRIOR_TEMPLATE, [p.provenance.get("template_id") for p in programs])
        for prog in programs:
            bound = bind_semantic_program_runtime(
                prog, capability_registry=self.ext_reg, profile="commander_review",
            )
            self.assertTrue(bound["strict"], bound)
            self.assertEqual(bound["blockers"], [])

    def test_p1_bringer_negative_shape_mutation_fails_closed(self) -> None:
        self.assertEqual(
            mass_sac_reanimate_prior_node_capabilities(
                effects=({"op": MASS_SAC_REANIMATE_PRIOR_OPERATION, "source": "$source"},),
                target_schema={"zones": ["player"], "categories": ["player"], "count": 1},
                mechanic_ids=(MASS_SAC_REANIMATE_PRIOR_MECHANIC,),
            ),
            (),
        )


class BringerRuntimeReplayTests(unittest.TestCase):
    register_fixture_cards_on_add = True
    session = controls.CompoundDamageRuntimeTests.session
    add = controls.CompoundDamageRuntimeTests.add
    prepare = controls.CompoundDamageRuntimeTests.prepare
    checkpoint = controls.CompoundDamageRuntimeTests.checkpoint
    resolve = controls.CompoundDamageRuntimeTests.resolve
    replay = controls.CompoundDamageRuntimeTests.replay
    binding = controls.CompoundDamageRuntimeTests.binding
    actions = controls.CompoundDamageRuntimeTests.actions

    @classmethod
    def setUpClass(cls) -> None:
        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / "p1-bringer.sqlite3"
        extra = Path(cls.temporary.name) / "p1-bringer-cards.json"
        cards = [_load_card_fixture(n) for n in ("Bringer of the Last Gift", "Hill Giant")]
        extra.write_text(json.dumps({"schema_version": 1, "cards": cards}), encoding="utf-8")
        build_fixture_database([ROOT / "tests/fixtures/bound-effect-program-cards.json", extra], path)
        cls.db = CardDatabase(path)
        cls.registry = _build_extended_registry()
        cls.deck = DeckDefinition(
            "P1 Bringer",
            [DeckEntry("Generic Bound Commander", 1, "commander"), DeckEntry("Generic Bound Plains", 30)],
            ["Generic Bound Commander"],
        )

    @classmethod
    def tearDownClass(cls) -> None:
        cls.db.close()
        cls.temporary.cleanup()

    def test_p1_bringer_cast_etb_sacrifices_others_returns_prior_gy_and_replays(self) -> None:
        session = self.session(740201)
        bringer = self.add(session.engine, "Bringer of the Last Gift", zone="hand", ref="br-hand")
        a_bf = self.add(session.engine, "Grizzly Bears", seat="A", ref="br-a-bf")
        b_bf = self.add(session.engine, "Grizzly Bears", seat="B", ref="br-b-bf")
        a_gy = self.add(session.engine, "Hill Giant", seat="A", zone="graveyard", ref="br-a-gy")
        b_gy = self.add(session.engine, "Hill Giant", seat="B", zone="graveyard", ref="br-b-gy")
        self.prepare(session, mana={"C": 6, "B": 2})
        self.checkpoint(session)
        br_binding = self.binding(session, bringer)
        self.assertTrue(br_binding["strict_capability_ready"], br_binding)

        cast_act = next(r for r in self.actions(session) if r["id"] == f"cast:{bringer.ref}")
        res = session.act("pilot:A", {"action_id": cast_act["id"], "pay": "auto"})
        self.assertTrue(res.ok, res.summary)
        session = self.replay(session, load=True)
        # Resolve Bringer spell -> ETB enters stack; resolve ETB
        self.assertIsNone(self.resolve(session))

        # Bringer survives on A's battlefield
        self.assertEqual(session.state.cards[bringer.object_id].zone, "battlefield")
        # Both previously-on-battlefield Grizzly Bears were sacrificed and stay in graveyard
        self.assertEqual(session.state.cards[a_bf.object_id].zone, "graveyard")
        self.assertEqual(session.state.cards[b_bf.object_id].zone, "graveyard")
        # Both previously-in-graveyard Hill Giants return under their owners' control
        self.assertEqual(session.state.cards[a_gy.object_id].zone, "battlefield")
        self.assertEqual(session.state.cards[a_gy.object_id].controller, "A")
        self.assertEqual(session.state.cards[b_gy.object_id].zone, "battlefield")
        self.assertEqual(session.state.cards[b_gy.object_id].controller, "B")
        self.replay(session, load=True)

    def test_p1_bringer_not_cast_does_not_trigger(self) -> None:
        session = self.session(740202)
        bringer = self.add(session.engine, "Bringer of the Last Gift", zone="battlefield", ref="br-bf")
        a_bf = self.add(session.engine, "Grizzly Bears", seat="A", ref="br-a-bf2")
        a_gy = self.add(session.engine, "Hill Giant", seat="A", zone="graveyard", ref="br-a-gy2")
        self.prepare(session)
        self.checkpoint(session)
        self.assertEqual(session.state.cards[bringer.object_id].zone, "battlefield")
        self.assertEqual(session.state.cards[a_bf.object_id].zone, "battlefield")
        self.assertEqual(session.state.cards[a_gy.object_id].zone, "graveyard")
        self.assertEqual(len(session.state.stack), 0)


if __name__ == "__main__":
    unittest.main()
