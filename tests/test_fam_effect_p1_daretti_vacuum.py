"""Compiler, fail-closed, runtime, and replay tests for P1 cards:
- Daretti, Ingenious Iconoclast (#101)
- Ghost Vacuum (#26)
"""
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
from quorune.semantic_runtime.ghost_vacuum import (
    GHOST_VACUUM_CAPABILITY,
    GHOST_VACUUM_EXILE_MECHANIC,
    GHOST_VACUUM_EXILE_OPERATION,
    GHOST_VACUUM_EXILE_TEMPLATE,
    GHOST_VACUUM_RETURN_MECHANIC,
    GHOST_VACUUM_RETURN_OPERATION,
    GHOST_VACUUM_RETURN_TEMPLATE,
    ghost_vacuum_node_capabilities,
)
from quorune.semantic_runtime.multi_zone_artifact_copy import (
    MULTI_ZONE_ARTIFACT_COPY_CAPABILITY,
    MULTI_ZONE_ARTIFACT_COPY_MECHANIC,
    MULTI_ZONE_ARTIFACT_COPY_OPERATION,
    MULTI_ZONE_ARTIFACT_COPY_TEMPLATE,
    multi_zone_artifact_copy_node_capabilities,
)
from scripts.build_test_database import build_fixture_database
import test_compound_damage_recipients as controls

PINNED_DB = r"F:\NullPriority-development\Format-Readiness-20261215\candidate287\catalog\cards.sqlite3"
DEFAULT_REGISTRY = load_default_capability_registry()


def _build_extended_registry() -> CapabilityRegistry:
    raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
    template = next(c for c in raw["capabilities"] if c["id"] == "zone.shuffle.whole_graveyard")
    new_entries = [
        {
            "id": MULTI_ZONE_ARTIFACT_COPY_CAPABILITY,
            "version": 1,
            "status": "trusted",
            "blockers": [],
            "dependencies": [
                "target.revalidate_resolution",
                "token.creation.fixed_copy",
            ],
            "official_rules": ["111.1", "608.2b", "707.2"],
            "supported_profiles": ["traditional", "commander_duel", "commander_review"],
            "required_evidence": ["positive", "negative", "interaction", "multiplayer", "privacy", "replay"],
            "implementation_components": [
                "quorune.semantic_runtime.multi_zone_artifact_copy.MultiZoneArtifactCopyHandler",
                "quorune.semantic_runtime.multi_zone_artifact_copy.execute_multi_zone_artifact_copy",
                "quorune.semantic_runtime.multi_zone_artifact_copy.multi_zone_artifact_copy_template",
            ],
        },
        {
            "id": GHOST_VACUUM_CAPABILITY,
            "version": 1,
            "status": "trusted",
            "blockers": [],
            "dependencies": [
                "activation.source_zone_change.fixed",
                "target.revalidate_resolution",
                "zone.change.destination_replacement",
            ],
            "official_rules": ["122.1b", "406.1", "607.2a", "608.2b", "613.1d", "613.4b"],
            "supported_profiles": ["traditional", "commander_duel", "commander_review"],
            "required_evidence": ["positive", "negative", "interaction", "multiplayer", "privacy", "replay"],
            "implementation_components": [
                "quorune.semantic_runtime.ghost_vacuum.ExileGraveyardCardForGhostVacuumHandler",
                "quorune.semantic_runtime.ghost_vacuum.ReturnGhostVacuumCreaturesHandler",
                "quorune.semantic_runtime.ghost_vacuum.paired_ghost_vacuum_exile",
                "quorune.semantic_runtime.ghost_vacuum.execute_ghost_vacuum_exile",
                "quorune.semantic_runtime.ghost_vacuum.execute_ghost_vacuum_return",
            ],
        },
    ]
    for entry in new_entries:
        for key, value in template.items():
            entry.setdefault(key, value)
    new_ids = {entry["id"] for entry in new_entries}
    raw["capabilities"] = [c for c in raw["capabilities"] if c["id"] not in new_ids]
    raw["capabilities"].extend(new_entries)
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


def _advance(test_case, session, predicate):
    for _ in range(400):
        session.engine.pump()
        if predicate(session) and session.state.pending_decision is not None:
            return
        decision = session.state.pending_decision
        test_case.assertIsNotNone(decision)
        principal = session.pending_principals()[0]
        if decision.kind == "priority":
            command = {"action_id": "pass"}
        elif decision.kind == "combat.attackers":
            command = {"action_id": "attack", "attacks": {}}
        elif decision.kind == "combat.blockers":
            command = {"action_id": "block", "blocks": {}}
        elif decision.kind == "trigger.order":
            command = {"action_id": "order", "triggers": [item.ref for item in session.state.pending_trigger_batches[0].items]}
        elif decision.kind == "cleanup.discard":
            ctx = session.packet(principal, full=True)["decision"]["ctx"]
            command = {"a": "discard", "cards": [row["id"] for row in ctx["hand"][:ctx["count"]]]}
        else:
            test_case.fail("Unexpected journey decision " + decision.kind)
        result = session.act(principal, command)
        test_case.assertTrue(result.ok, result.summary)
    test_case.fail("Journey did not reach expected state")


class TwoP1DarettiVacuumCompilerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.ext_reg = _build_extended_registry()
        cls.db = CardDatabase(PINNED_DB)
        cls.addClassCleanup(cls.db.close)

    def test_fameff_p1_daretti_vacuum_default_registry_fails_closed(self) -> None:
        raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        excluded = {MULTI_ZONE_ARTIFACT_COPY_CAPABILITY, GHOST_VACUUM_CAPABILITY}
        raw["capabilities"] = [c for c in raw["capabilities"] if c["id"] not in excluded]
        stripped_reg = CapabilityRegistry(raw)
        stripped_reg.mark_evidence_verified(DEFAULT_REGISTRY.evidence_fingerprint)
        for name in ("Daretti, Ingenious Iconoclast", "Ghost Vacuum"):
            with self.subTest(name=name):
                rec = self.db.lookup(name, fuzzy=False)
                default_ir = compile_oracle_card(
                    rec, capability_registry=DEFAULT_REGISTRY, capability_profile="commander_review",
                )
                self.assertEqual(default_ir.status, "exact", [(r.kind, r.text) for f in default_ir.faces for r in f.residuals])
                ir = compile_oracle_card(
                    rec, capability_registry=stripped_reg, capability_profile="commander_review",
                )
                self.assertNotEqual(ir.status, "exact")
                self.assertTrue(any(r.kind == "dependency_contract" for f in ir.faces for r in f.residuals))

    def test_fameff_p1_daretti_vacuum_extended_registry_exact_and_strict(self) -> None:
        expectations = (
            ("Daretti, Ingenious Iconoclast", 3, (MULTI_ZONE_ARTIFACT_COPY_TEMPLATE,)),
            ("Ghost Vacuum", 2, (GHOST_VACUUM_EXILE_TEMPLATE, GHOST_VACUUM_RETURN_TEMPLATE)),
        )
        for name, expected_count, expected_tpls in expectations:
            with self.subTest(name=name):
                rec = self.db.lookup(name, fuzzy=False)
                ir = compile_oracle_card(
                    rec, capability_registry=self.ext_reg, capability_profile="commander_review",
                )
                self.assertEqual(ir.status, "exact", [(r.kind, r.text) for f in ir.faces for r in f.residuals])
                programs = generated_programs(
                    self.db, rec, capability_registry=self.ext_reg, capability_profile="commander_review",
                )
                self.assertEqual(len(programs), expected_count)
                tpls = [p.provenance.get("template_id") for p in programs]
                for tpl in expected_tpls:
                    self.assertIn(tpl, tpls)
                for prog in programs:
                    bound = bind_semantic_program_runtime(
                        prog, capability_registry=self.ext_reg, profile="commander_review",
                    )
                    self.assertTrue(bound["strict"], f"{name}: {bound}")
                    self.assertEqual(bound["blockers"], [])

    def test_fameff_p1_daretti_vacuum_negative_shape_mutations_fail_closed(self) -> None:
        self.assertEqual(
            multi_zone_artifact_copy_node_capabilities(
                effects=({"op": MULTI_ZONE_ARTIFACT_COPY_OPERATION, "copy_of": "$target.0", "quantity": 2},),
                target_schema={"zones": ["graveyard", "battlefield"], "categories": ["card", "permanent"], "types_any": ["artifact"], "count": 1},
                mechanic_ids=(MULTI_ZONE_ARTIFACT_COPY_MECHANIC,),
            ),
            (),
        )
        self.assertEqual(
            ghost_vacuum_node_capabilities(
                effects=({"op": GHOST_VACUUM_EXILE_OPERATION, "card": "$target.0"},),
                target_schema={"zones": ["battlefield"], "categories": ["permanent"], "count": 1},
                mechanic_ids=(GHOST_VACUUM_EXILE_MECHANIC,),
            ),
            (),
        )
        self.assertEqual(
            ghost_vacuum_node_capabilities(
                effects=({"op": GHOST_VACUUM_RETURN_OPERATION, "source": "$source"},),
                target_schema={"zones": ["player"], "categories": ["player"], "count": 1},
                mechanic_ids=(GHOST_VACUUM_RETURN_MECHANIC,),
            ),
            (),
        )


class TwoP1DarettiVacuumRuntimeReplayTests(unittest.TestCase):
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
        path = Path(cls.temporary.name) / "p1-daretti-vacuum.sqlite3"
        extra = Path(cls.temporary.name) / "p1-daretti-vacuum-cards.json"
        cards = [
            _load_card_fixture(n)
            for n in ("Daretti, Ingenious Iconoclast", "Ghost Vacuum", "Sol Ring", "Hill Giant")
        ]
        extra.write_text(json.dumps({"schema_version": 1, "cards": cards}), encoding="utf-8")
        build_fixture_database([ROOT / "tests/fixtures/bound-effect-program-cards.json", extra], path)
        cls.db = CardDatabase(path)
        cls.registry = _build_extended_registry()
        cls.deck = DeckDefinition(
            "Three P1 Daretti Vacuum",
            [DeckEntry("Generic Bound Commander", 1, "commander"), DeckEntry("Generic Bound Plains", 30)],
            ["Generic Bound Commander"],
        )

    @classmethod
    def tearDownClass(cls) -> None:
        cls.db.close()
        cls.temporary.cleanup()

    def test_fameff_p1_daretti_ultimate_copies_graveyard_artifact_and_replays(self) -> None:
        session = self.session(740101)
        daretti = self.add(session.engine, "Daretti, Ingenious Iconoclast")
        daretti.counters["loyalty"] = 6
        gy_ring = self.add(session.engine, "Sol Ring", seat="B", zone="graveyard", ref="dar-gy-ring")
        bear = self.add(session.engine, "Grizzly Bears", seat="B", ref="dar-bear")
        self.prepare(session)
        self.checkpoint(session)
        dar_binding = self.binding(session, daretti)
        self.assertTrue(dar_binding["strict_capability_ready"], dar_binding)

        ult = next(
            r for r in self.actions(session)
            if r["id"].startswith(f"activate:{daretti.ref}:") and ":ab3" in r["id"]
        )
        # Negative: non-artifact creature rejected
        bad = session.act("pilot:A", {"action_id": ult["id"], "targets": [bear.ref], "pay": "auto"})
        self.assertFalse(bad.ok)
        # Positive: graveyard artifact copied 3 times under A's control
        res = session.act("pilot:A", {"action_id": ult["id"], "targets": [gy_ring.ref], "pay": "auto"})
        self.assertTrue(res.ok, res.summary)
        session = self.replay(session, load=True)
        self.assertIsNone(self.resolve(session))
        tokens = [
            session.state.cards[oid]
            for oid in session.state.players["A"].zones["battlefield"]
            if session.state.cards[oid].is_token and session.engine.display_name(oid) == "Sol Ring"
        ]
        self.assertEqual(len(tokens), 3)
        self.replay(session, load=True)

    def test_fameff_p1_daretti_ultimate_copies_battlefield_artifact_and_replays(self) -> None:
        session = self.session(740102)
        daretti = self.add(session.engine, "Daretti, Ingenious Iconoclast")
        daretti.counters["loyalty"] = 6
        bf_ring = self.add(session.engine, "Sol Ring", seat="B", zone="battlefield", ref="dar-bf-ring")
        self.prepare(session)
        self.checkpoint(session)

        ult = next(
            r for r in self.actions(session)
            if r["id"].startswith(f"activate:{daretti.ref}:") and ":ab3" in r["id"]
        )
        res = session.act("pilot:A", {"action_id": ult["id"], "targets": [bf_ring.ref], "pay": "auto"})
        self.assertTrue(res.ok, res.summary)
        session = self.replay(session, load=True)
        self.assertIsNone(self.resolve(session))
        tokens = [
            session.state.cards[oid]
            for oid in session.state.players["A"].zones["battlefield"]
            if session.state.cards[oid].is_token and session.engine.display_name(oid) == "Sol Ring"
        ]
        self.assertEqual(len(tokens), 3)
        self.replay(session, load=True)

    def test_fameff_p1_ghost_vacuum_links_exile_returns_1_1_flying_spirit_and_replays(self) -> None:
        session = self.session(740026)
        vacuum = self.add(session.engine, "Ghost Vacuum", ref="gv-src")
        mana_rings = [self.add(session.engine, "Sol Ring", ref=f"gv-mana-{i}") for i in range(3)]
        giant = self.add(session.engine, "Hill Giant", seat="B", zone="graveyard", ref="gv-giant")
        ring = self.add(session.engine, "Sol Ring", seat="B", zone="graveyard", ref="gv-ring")
        self.prepare(session)
        main_phase = session.state.phase
        self.checkpoint(session)
        gv_binding = self.binding(session, vacuum)
        self.assertTrue(gv_binding["strict_capability_ready"], gv_binding)

        # Turn 1: exile Hill Giant from B's graveyard
        ex1 = next(
            r for r in self.actions(session)
            if r["id"].startswith(f"activate:{vacuum.ref}:") and ":ab1" in r["id"]
        )
        r1 = session.act("pilot:A", {"action_id": ex1["id"], "targets": [giant.ref], "pay": "auto"})
        self.assertTrue(r1.ok, r1.summary)
        session = self.replay(session, load=True)
        self.assertIsNone(self.resolve(session))
        self.assertEqual(session.state.cards[giant.object_id].zone, "exile")

        # Advance to A's next main phase so Ghost Vacuum untaps naturally
        turn_now = session.state.turn_sequence
        _advance(
            self,
            session,
            lambda s: s.state.turn_sequence > turn_now and s.state.active_player == "A" and s.state.phase == main_phase and s.state.priority_player == "A" and not s.state.stack,
        )
        ex2 = next(
            r for r in self.actions(session)
            if r["id"].startswith(f"activate:{vacuum.ref}:") and ":ab1" in r["id"]
        )
        r2 = session.act("pilot:A", {"action_id": ex2["id"], "targets": [ring.ref], "pay": "auto"})
        self.assertTrue(r2.ok, r2.summary)
        self.assertIsNone(self.resolve(session))
        self.assertEqual(session.state.cards[ring.object_id].zone, "exile")

        # Advance to A's next main phase, tap the 3 Sol Rings for {6}, activate Ability 2!
        turn_now2 = session.state.turn_sequence
        _advance(
            self,
            session,
            lambda s: s.state.turn_sequence > turn_now2 and s.state.active_player == "A" and s.state.phase == main_phase and s.state.priority_player == "A" and not s.state.stack,
        )
        for mring in mana_rings:
            tap_act = next(r for r in self.actions(session) if r["id"].startswith(f"activate:{mring.ref}:"))
            tr = session.act("pilot:A", {"action_id": tap_act["id"]})
            self.assertTrue(tr.ok, tr.summary)
        acts = self.actions(session)
        ret = next(
            (r for r in acts if r["id"].startswith(f"activate:{vacuum.ref}:") and ":ab2" in r["id"]),
            None,
        )
        self.assertIsNotNone(
            ret,
            f"ab2 missing; phase={session.state.phase} step={session.state.step} prio={session.state.priority_player} "
            f"tapped={session.state.cards[vacuum.object_id].tapped} mana={session.state.players['A'].mana_pool} acts={acts}",
        )
        r3 = session.act("pilot:A", {"action_id": ret["id"], "pay": "auto"})
        self.assertTrue(r3.ok, r3.summary)
        self.assertEqual(session.state.cards[vacuum.object_id].zone, "graveyard")
        session = self.replay(session, load=True)
        self.assertIsNone(self.resolve(session))

        # Hill Giant returned under A's control with 1 flying counter, 1/1 Spirit in addition to Giant!
        returned_giant = session.state.cards[giant.object_id]
        self.assertEqual(returned_giant.zone, "battlefield")
        self.assertEqual(returned_giant.controller, "A")
        self.assertEqual(returned_giant.counters.get("flying", 0), 1)
        eff = session.engine._effective_card_data(returned_giant)
        types, subtypes, _ = session.engine._type_parts(str(eff.get("type_line") or ""))
        self.assertIn("creature", types)
        self.assertIn("giant", subtypes)
        self.assertIn("spirit", subtypes)
        self.assertEqual(str(eff.get("power")), "1")
        self.assertEqual(str(eff.get("toughness")), "1")
        # Noncreature Sol Ring stays in exile
        self.assertEqual(session.state.cards[ring.object_id].zone, "exile")
        self.replay(session, load=True)


if __name__ == "__main__":
    unittest.main()
