from __future__ import annotations
from quorune.rules.capabilities import read_capability_registry_document

"""Focused unit, fail-closed, and replay tests for Rottenmouth Viper (p1_res2 row 1)."""

from dataclasses import replace
import json
import os
from pathlib import Path
import tempfile
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.card_programs.adapters import compile_best_available_card_program
from quorune.card_programs.binding import bind_card_program_runtime
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.rottenmouth_viper import (
    BLIGHT_PUNISHER_CAPABILITY,
    NONLAND_SACRIFICE_CREDIT_CAPABILITY,
)
from quorune.semantics import SemanticRegistry
from scripts.build_test_database import build_fixture_database

PINNED_DB = os.environ.get(
    "QUORUNE_PINNED_CARD_DB",
    r"F:\NullPriority-development\Format-Readiness-20261215\candidate287\catalog\cards.sqlite3",
)
FIXTURE_JSON = ROOT / "tests" / "fixtures" / "p1-res2a-cards.json"


def _viper_extended_registry(base: CapabilityRegistry) -> CapabilityRegistry:
    raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
    t1 = next(row for row in raw["capabilities"] if row["id"] == "casting.additional_cost.optional_creature_sacrifice_credit")
    t2 = next(row for row in raw["capabilities"] if row["id"] == "counter.producer.fixed_effect")
    drop = {NONLAND_SACRIFICE_CREDIT_CAPABILITY, BLIGHT_PUNISHER_CAPABILITY}
    raw["capabilities"] = [row for row in raw["capabilities"] if row["id"] not in drop]
    raw["capabilities"].append({**t1, "id": NONLAND_SACRIFICE_CREDIT_CAPABILITY, "status": "trusted", "blockers": []})
    raw["capabilities"].append({**t2, "id": BLIGHT_PUNISHER_CAPABILITY, "status": "trusted", "blockers": []})
    extended = CapabilityRegistry(raw)
    extended.mark_evidence_verified(base.evidence_fingerprint)
    return extended


class RottenmouthViperCompilerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.registry = load_default_capability_registry()
        cls.extended = _viper_extended_registry(cls.registry)
        cls.db = CardDatabase(PINNED_DB)
        cls.addClassCleanup(cls.db.close)
        cls.record = cls.db.lookup("Rottenmouth Viper", fuzzy=False)

    def test_rottenmouth_default_registry_fails_closed(self) -> None:
        registered_ir = compile_oracle_card(
            self.record, capability_registry=self.registry, capability_profile="commander_review",
        )
        self.assertEqual("exact", registered_ir.status, registered_ir.material_residuals)
        raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        drop = {NONLAND_SACRIFICE_CREDIT_CAPABILITY, BLIGHT_PUNISHER_CAPABILITY}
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
                f"capability:missing:{NONLAND_SACRIFICE_CREDIT_CAPABILITY}",
                f"capability:missing:{BLIGHT_PUNISHER_CAPABILITY}",
            },
            blockers,
        )

    def test_rottenmouth_extended_registry_compiles_and_binds_strictly(self) -> None:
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

    def test_rottenmouth_adjacent_wordings_remain_unsupported(self) -> None:
        for old, new in (
            ("costs {1} less", "costs {2} less"),
            ("nonland permanents", "creatures"),
            ("loses 4 life", "loses 3 life"),
        ):
            mutated = replace(self.record, oracle_text=self.record.oracle_text.replace(old, new))
            ir = compile_oracle_card(
                mutated, capability_registry=self.extended, capability_profile="commander_review",
            )
            self.assertNotEqual("exact", ir.status, f"Unexpectedly compiled mutation: {old!r} -> {new!r}")


class RottenmouthViperReplayTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.temporary = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.temporary.cleanup)
        database = Path(cls.temporary.name) / "p1-res2a-viper.sqlite3"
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
        cls.registry = _viper_extended_registry(cls.base_registry)
        cls.deck = DeckDefinition(
            "Viper Replay",
            [
                DeckEntry("Generic Bound Commander", 1, "commander"),
                DeckEntry("Generic Bound Plains", 20),
            ],
            ["Generic Bound Commander"],
        )

    def _clear_hand(self, session, seat: str, keep_object_id: str | None = None) -> None:
        player = session.state.players[seat]
        for oid in list(player.zones["hand"]):
            if oid != keep_object_id:
                player.zones["hand"].remove(oid)
                player.zones["library"].append(oid)
                session.state.cards[oid].zone = "library"

    def _drain_stack(self, session, strategy: dict[str, str], picks: dict[str, str] | None = None) -> None:
        for _ in range(60):
            session.engine.pump()
            decision = session.state.pending_decision
            if decision is None:
                if not session.state.stack:
                    return
                continue
            principal = session.pending_principals()[0]
            actor = decision.actors[0]
            if decision.kind == "priority":
                if not session.state.stack:
                    return
                res = session.act(principal, {"action_id": "pass"})
                self.assertTrue(res.ok, f"pass failed for {principal}: {res.summary} actions={decision.payload_by_actor.get(actor)}")
            elif decision.kind == "semantic.choice":
                payload = decision.payload_by_actor[actor]
                legal = payload["legal_actions"][0]["choice_schema"]["legal_values"]
                preferred = strategy.get(actor, "lose_life")
                choice = preferred if preferred in legal else "lose_life"
                res = session.act(principal, {"action_id": "choose", "choice": choice})
                self.assertTrue(res.ok, res.summary)
            elif decision.kind == "choice.apnap":
                chosen_ref = (picks or {})[actor]
                res = session.act(principal, {"action_id": "choose", "cards": [chosen_ref]})
                self.assertTrue(res.ok, res.summary)
            else:
                self.fail(f"Unexpected decision kind={decision.kind} actor={actor}")
        self.fail("Stack did not finish draining")

    def test_rottenmouth_sacrifice_discount_and_etb_all_three_branches_replay(self) -> None:
        session = self.session(2026_1219_51)
        viper = self.add(session.engine, "Rottenmouth Viper", seat="A", zone="hand", ref="viper")
        bauble_a1 = self.add(session.engine, "Bauble Artifact Fixture", seat="A", ref="bauble-a1")
        bauble_a2 = self.add(session.engine, "Bauble Artifact Fixture", seat="A", ref="bauble-a2")
        bauble_b = self.add(session.engine, "Bauble Artifact Fixture", seat="B", ref="bauble-b")
        hand_c = self.add(session.engine, "Bauble Artifact Fixture", seat="C", zone="hand", ref="hand-c")
        self._clear_hand(session, "B")
        self._clear_hand(session, "C", keep_object_id=hand_c.object_id)
        self._clear_hand(session, "D")
        self.assert_closed(session, viper)
        self.prepare(session, mana={"B": 4})  # {3}{B} total after sacrificing 2 baubles!
        life_b0 = session.state.players["B"].life
        life_c0 = session.state.players["C"].life
        life_d0 = session.state.players["D"].life
        self.checkpoint(session)

        pkt = session.packet("pilot:A", full=True)
        cast_act = next(
            a for a in pkt["decision"]["ctx"]["legal"]["actions"]
            if a.get("id") == f"cast:{viper.ref}"
        )
        sac2 = next(opt for opt in cast_act["cost_options"] if opt["id"].endswith("+nonland-sacrifice-credit:2"))
        self.assertEqual(3, sac2["requirements"]["GENERIC"])
        self.assertEqual(1, sac2["requirements"]["B"])
        res = session.act("pilot:A", {
            "action_id": cast_act["id"],
            "cost_option": sac2["id"],
            "sacrifice_cards": [bauble_a1.ref, bauble_a2.ref],
            "pay": "auto",
        })
        self.assertTrue(res.ok, res.summary)
        self._drain_stack(
            session,
            {"B": "sacrifice", "C": "discard", "D": "lose_life"},
            picks={"B": bauble_b.ref, "C": hand_c.ref},
        )

        self.assertEqual("battlefield", viper.zone)
        self.assertEqual(1, viper.counters.get("blight", 0))
        self.assertEqual("graveyard", bauble_a1.zone)
        self.assertEqual("graveyard", bauble_a2.zone)
        self.assertEqual("graveyard", bauble_b.zone)
        self.assertEqual("graveyard", hand_c.zone)
        self.assertEqual(life_b0, session.state.players["B"].life)
        self.assertEqual(life_c0, session.state.players["C"].life)
        self.assertEqual(life_d0 - 4, session.state.players["D"].life)
        self.replay(session)

    def test_rottenmouth_attack_trigger_repeats_per_blight_counter_replay(self) -> None:
        session = self.session(2026_1219_52)
        viper = self.add(session.engine, "Rottenmouth Viper", seat="A", ref="viper-atk")
        viper.counters["blight"] = 1
        viper.entered_battlefield_turn_sequence = 0
        viper.acquired_control_turn_count = 0
        self._clear_hand(session, "B")
        self._clear_hand(session, "C")
        self._clear_hand(session, "D")
        self.assert_closed(session, viper)
        self.prepare(session)
        life_b0 = session.state.players["B"].life
        life_c0 = session.state.players["C"].life
        life_d0 = session.state.players["D"].life
        self.checkpoint(session)

        for _ in range(40):
            session.engine.pump()
            decision = session.state.pending_decision
            if decision is None:
                continue
            principal = session.pending_principals()[0]
            if decision.kind == "combat.attackers":
                self.assertTrue(session.act(principal, {"action_id": "attack", "attackers": {viper.ref: "B"}}).ok)
                break
            if decision.kind == "priority":
                self.assertTrue(session.act(principal, {"action_id": "pass"}).ok)
        self._drain_stack(session, {})

        # Started at 1 blight -> attack adds 2nd blight -> each opponent loses 4 life TWICE (8 total)!
        self.assertEqual(2, viper.counters.get("blight", 0))
        self.assertEqual(life_b0 - 8, session.state.players["B"].life)
        self.assertEqual(life_c0 - 8, session.state.players["C"].life)
        self.assertEqual(life_d0 - 8, session.state.players["D"].life)
        self.replay(session)
