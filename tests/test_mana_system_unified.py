"""Focused regression tests for Phases 0-6 of the unified mana system."""

from __future__ import annotations

import json
from pathlib import Path
import time
import unittest

from common import (
    add_fixture_permanent,
    load_assets,
    make_rules_fixture_session,
    prepare_fixture_main_phase,
)
from quorune.activation_mana_cost import ActivationManaCostOption
from quorune.activation_usage import record_permanent_activation
from quorune.fixed_mana_abilities import supports_fixed_mana_price
from quorune.mana import (
    ManaMode,
    ManaModePrice,
    ManaSource,
    auto_plan_payment,
)
from quorune.mana_provenance import (
    PlanningManaPool,
    add_mana,
    diff_consumed_lots,
    mana_origin_lots,
    reverse_mana_production_with_restore,
)
from quorune.mana_undo import (
    ReversibleManaActivation,
    mana_tag_for_ability,
    project_mana_undo_state,
    push_mana_undo,
)
from quorune.native_observer_interest import can_skip_plain_live_observer
from quorune.native_rules import native
from quorune.projection import _public_mana_detail
from quorune.protocol import PROTOCOL_VERSION
from quorune.rules.activation.mana_group import GROUP_REFS
from quorune.service import CommandEnvelope, GameService
from quorune.util import normalize_mana_bundle
from server.mana_preview_routes import compute_mana_preview


class ManaSystemUnifiedTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db, cls.mishra, cls.zimone = load_assets()

    @classmethod
    def tearDownClass(cls):
        cls.db.close()

    def test_native_mana_solver_abi_loaded(self):
        self.assertIsNotNone(native)
        self.assertEqual(native.MANA_SOLVER_ABI, 1)
        self.assertTrue(callable(native.solve_mana_plan))

    def test_phase0_benign_last_permanent_activation_skip(self):
        session = make_rules_fixture_session(self.db, self.mishra, self.zimone, seed=42, players=2)
        elf = add_fixture_permanent(session.engine, self.db, seat="A", name="Llanowar Elves", ref="e-0")
        prepare_fixture_main_phase(session, "A")
        self.assertTrue(can_skip_plain_live_observer(session.engine, elf, "permanent.tap"))
        record_permanent_activation(elf, elf.logical_object_id, session.state.turn_sequence)
        self.assertTrue(can_skip_plain_live_observer(session.engine, elf, "permanent.tap"))
        elf.annotations["custom_grant"] = True
        self.assertFalse(can_skip_plain_live_observer(session.engine, elf, "permanent.tap"))

    def test_phase1_batch_matches_sequential_activation(self):
        from dataclasses import replace
        from copy import deepcopy

        def make_board(count):
            s = make_rules_fixture_session(self.db, self.mishra, self.zimone, seed=77, players=2)
            first = add_fixture_permanent(s.engine, self.db, seat="A", name="Forest", ref="f-0")
            cards = [first]
            for i in range(1, count):
                c = replace(deepcopy(first), ref=f"f-{i}", object_id=f"fixture:f-{i}")
                s.state.cards[c.object_id] = c
                s.state.players["A"].zones["battlefield"].append(c.object_id)
                cards.append(c)
            prepare_fixture_main_phase(s, "A")
            return s, GameService(s), cards

        s_batch, svc_batch, c_batch = make_board(4)
        dec = s_batch.state.pending_decision
        cap = s_batch.engine.permissions.capability_for("pilot:A")
        act = next(r for r in dec.payload_by_actor["A"]["legal"]["actions"]
                   if r.get("source") == "f-0" and r["action"] == "activate")
        env = CommandEnvelope(PROTOCOL_VERSION, s_batch.state.game_id, "b1", dec.decision_id,
                              act["id"], cap.token, s_batch.state.revision,
                              {GROUP_REFS: [c.ref for c in c_batch]})
        rec = svc_batch.command(env, principal="pilot:A")
        self.assertTrue(rec.ok, rec.summary)

        s_seq, svc_seq, c_seq = make_board(4)
        for i, card in enumerate(c_seq):
            d = s_seq.state.pending_decision
            c = s_seq.engine.permissions.capability_for("pilot:A")
            a = next(r for r in d.payload_by_actor["A"]["legal"]["actions"]
                     if r.get("source") == card.ref and r["action"] == "activate")
            r = svc_seq.command(
                CommandEnvelope(PROTOCOL_VERSION, s_seq.state.game_id, f"s{i}", d.decision_id,
                                a["id"], c.token, s_seq.state.revision, {}),
                principal="pilot:A",
            )
            self.assertTrue(r.ok, r.summary)

        self.assertEqual(s_batch.state.players["A"].mana_pool, s_seq.state.players["A"].mana_pool)
        self.assertEqual(
            [
                {k: v for k, v in entry.items() if k != "priority_epoch"}
                for entry in s_batch.state.players["A"].stats.get("reversible_mana_activations", [])
            ],
            [
                {k: v for k, v in entry.items() if k != "priority_epoch"}
                for entry in s_seq.state.players["A"].stats.get("reversible_mana_activations", [])
            ],
        )
        self.assertEqual(
            s_batch.state.players["A"].stats.get("mana_provenance_v1"),
            s_seq.state.players["A"].stats.get("mana_provenance_v1"),
        )
        self.assertEqual(
            [s_batch.state.cards[c.object_id].annotations for c in c_batch],
            [s_seq.state.cards[c.object_id].annotations for c in c_seq],
        )
        self.assertEqual(
            [s_batch.state.cards[c.object_id].tapped for c in c_batch],
            [s_seq.state.cards[c.object_id].tapped for c in c_seq],
        )
        self.assertEqual(s_batch.state.players["A"].mana_pool["G"], 4)
        batch_mana_events = [e for e in s_batch.state.events if e.code == "mana.ability"]
        seq_mana_events = [e for e in s_seq.state.events if e.code == "mana.ability"]
        self.assertEqual(len(batch_mana_events), 4)
        self.assertEqual(
            [(e.summary, e.details) for e in batch_mana_events],
            [(e.summary, e.details) for e in seq_mana_events],
        )

    def test_phase2_dimir_signet_admitted(self):
        session = make_rules_fixture_session(self.db, self.mishra, self.zimone, seed=11, players=2)
        signet = add_fixture_permanent(session.engine, self.db, seat="A", name="Rakdos Signet", ref="ds-0")
        sol = add_fixture_permanent(session.engine, self.db, seat="A", name="Sol Ring", ref="sr-0")
        prepare_fixture_main_phase(session, "A")
        signet_abs = [a for a in session.engine._activated_abilities(signet) if a.mana_ability]
        sol_abs = [a for a in session.engine._activated_abilities(sol) if a.mana_ability]
        self.assertTrue(signet_abs)
        self.assertTrue(supports_fixed_mana_price(signet_abs[0]))
        tag_signet_v2 = mana_tag_for_ability(signet_abs[0], state=session.state)
        tag_sol_v2 = mana_tag_for_ability(sol_abs[0], state=session.state)
        self.assertEqual(tag_signet_v2["kind"], "filtered_tap")
        self.assertTrue(tag_signet_v2["spends_mana"])
        self.assertFalse(tag_signet_v2["self_funding"])
        self.assertEqual(tag_sol_v2["kind"], "pure_tap")
        self.assertTrue(tag_sol_v2["self_funding"])
        self.assertTrue(tag_sol_v2["reversible_if_unspent"])
        # Under legacy v1, Dimir Signet is NOT reversible.
        legacy = type("LegacyState", (), {"mana_undo_version": 1})()
        self.assertFalse(mana_tag_for_ability(signet_abs[0], state=legacy)["reversible_if_unspent"])

    def test_phase3_4_painland_prefers_colorless_for_generic(self):
        island = ManaSource(
            "o-island", "Island-1", "Island",
            (ManaMode(normalize_mana_bundle({"U": 1})),),
        )
        adarkar = ManaSource(
            "o-adarkar", "Adarkar-1", "Adarkar Wastes",
            (
                ManaMode(normalize_mana_bundle({"C": 1})),
                ManaMode(normalize_mana_bundle({"W": 1}), side_effects=({"op": "damage_self", "amount": 1},)),
                ManaMode(normalize_mana_bundle({"U": 1}), side_effects=({"op": "damage_self", "amount": 1},)),
            ),
        )
        plan = auto_plan_payment(
            {"GENERIC": 1},
            (island, adarkar),
            use_unified_solver=True,
            prefer_lower_life_cost=True,
        )
        self.assertEqual(len(plan.activations), 1)
        self.assertEqual(plan.activations[0]["source_ref"], "Adarkar-1")
        self.assertEqual(plan.activations[0]["bundle"], {"C": 1})

    def test_phase3_4_shark_typhoon_extort_and_dimir_signet_ordering(self):
        plains = ManaSource("o-w", "Plains-1", "Plains", (ManaMode(normalize_mana_bundle({"W": 1})),))
        swamp = ManaSource("o-b", "Swamp-1", "Swamp", (ManaMode(normalize_mana_bundle({"B": 1})),))
        sol = ManaSource("o-sr", "SolRing-1", "Sol Ring", (ManaMode(normalize_mana_bundle({"C": 2})),))
        signet_price = ManaModePrice(
            "ab1",
            ActivationManaCostOption("ordinary", {"GENERIC": 1, "W": 0, "U": 0, "B": 0, "R": 0, "G": 0, "C": 0}),
            "activate:ab1",
            None,
        )
        signet = ManaSource(
            "o-ds", "Signet-1", "Dimir Signet",
            (ManaMode(normalize_mana_bundle({"U": 1, "B": 1}), price=signet_price),),
        )
        extort_followup = ({
            "weight": 10,
            "options": [
                {"fixed": (1, 0, 0, 0, 0, 0), "generic": 0, "reserve": (0, 0, 0, 0, 0, 0)},
                {"fixed": (0, 0, 1, 0, 0, 0), "generic": 0, "reserve": (0, 0, 0, 0, 0, 0)},
            ],
        },)
        plan = auto_plan_payment(
            {"GENERIC": 1, "U": 1},
            (plains, swamp, sol, signet),
            use_unified_solver=True,
            followups=extort_followup,
            prefer_lower_life_cost=True,
        )
        refs = [step["source_ref"] for step in plan.activations]
        self.assertEqual(refs, ["SolRing-1", "Signet-1"])

    def test_phase3_prepared_mana_solver_quote_cache(self):
        sources = [{
            "id": 0,
            "ref_rank": 0,
            "class_id": 0,
            "snow": False,
            "treasure": False,
            "consumed_matters": False,
            "modes": [{"gain": (1, 0, 0, 0, 0, 0), "price": None, "life_loss": 0,
                       "life_payment_only": 0, "consumed": False, "conditional": False,
                       "flexibility_cost": 2}],
        }]
        quote = native.PreparedManaSolverQuote(sources, ["obj-0"])
        self.assertTrue(quote.payable((0, 0, 0, 0, 0, 0), {"fixed": (1, 0, 0, 0, 0, 0), "generic": 0}))
        self.assertTrue(quote.payable((0, 0, 0, 0, 0, 0), {"fixed": (1, 0, 0, 0, 0, 0), "generic": 0}))
        self.assertFalse(quote.payable((0, 0, 0, 0, 0, 0), {"fixed": (0, 1, 0, 0, 0, 0), "generic": 0}))
        self.assertFalse(quote.payable((0, 0, 0, 0, 0, 0), {"fixed": (1, 0, 0, 0, 0, 0)}, excluded=["obj-0"]))

    def test_phase5_mana_undo_v2_roundtrip_and_lot_restore(self):
        # Legacy v1 entry omits all v2 fields.
        v1 = ReversibleManaActivation.create(
            source_object_id="o1", source_logical_object_id="l1", source_ref="sr-1",
            ability_id="ab1", bundle={"C": 2}, turn_sequence=1, phase="main1",
            step="main1", priority_epoch=1,
        )
        self.assertNotIn("spent_allocation", v1.to_dict())
        self.assertNotIn("spent_lots", v1.to_dict())
        self.assertEqual(ReversibleManaActivation.from_dict(v1.to_dict()), v1)

        # Simulate Sol Ring -> Dimir Signet lot chain & reversal.
        pool = PlanningManaPool(normalize_mana_bundle(None), {})
        add_mana(pool, {"C": 2}, source_ref="sr-1", producer_identity=("o1", "l1"))
        before = mana_origin_lots(pool)
        # Spend {C:1} from Sol Ring into Dimir Signet, producing {U:1, B:1}.
        after_spend = PlanningManaPool(normalize_mana_bundle(None), {})
        add_mana(after_spend, {"C": 1}, source_ref="sr-1", producer_identity=("o1", "l1"))
        spent_lots = diff_consumed_lots(before, mana_origin_lots(after_spend))
        self.assertEqual(len(spent_lots), 1)
        self.assertEqual(spent_lots[0]["source_ref"], "sr-1")
        self.assertEqual(spent_lots[0]["bundle"], {"C": 1})

        add_mana(after_spend, {"U": 1, "B": 1}, source_ref="ds-1", producer_identity=("o2", "l2"))
        reverse_mana_production_with_restore(
            after_spend, "ds-1", {"U": 1, "B": 1},
            spent_allocation=(("C", 1),),
            spent_lots=spent_lots,
        )
        self.assertEqual(after_spend.mana_pool, normalize_mana_bundle({"C": 2}))
        restored = mana_origin_lots(after_spend)
        self.assertEqual(len(restored), 1)
        self.assertEqual(restored[0].source_ref, "sr-1")
        self.assertEqual(dict(restored[0].bundle), {"C": 2})

    def test_phase6_public_mana_detail_hides_private_source_ref(self):
        pool = PlanningManaPool(normalize_mana_bundle(None), {})
        add_mana(
            pool, {"G": 3}, snow=True, retention="indefinite",
            source_ref="SECRET-SOURCE", producer_identity=("oid", "lid"),
        )
        detail = _public_mana_detail(pool)
        self.assertEqual(len(detail), 1)
        self.assertEqual(detail[0]["color"], "G")
        self.assertEqual(detail[0]["amount"], 3)
        self.assertEqual(detail[0]["retention"], "indefinite")
        self.assertTrue(detail[0]["snow"])
        self.assertNotIn("source_ref", detail[0])
        self.assertNotIn("producer_identity", detail[0])

    def test_phase6_mana_undo_ctx_and_stale_preview(self):
        session = make_rules_fixture_session(self.db, self.mishra, self.zimone, seed=99, players=2)
        sol = add_fixture_permanent(session.engine, self.db, seat="A", name="Sol Ring", ref="sr-0")
        prepare_fixture_main_phase(session, "A")
        player = session.state.players["A"]
        add_mana(player, {"C": 2}, source_ref="sr-0", producer_identity=(sol.object_id, sol.logical_object_id))
        sol.tapped = True
        push_mana_undo(
            player.stats,
            ReversibleManaActivation.create(
                source_object_id=sol.object_id,
                source_logical_object_id=sol.logical_object_id,
                source_ref="sr-0",
                ability_id="ab1",
                bundle={"C": 2},
                turn_sequence=session.state.turn_sequence,
                phase=session.state.phase,
                step=session.state.step,
                priority_epoch=session.state.priority_epoch,
            ),
        )
        undo_ctx = project_mana_undo_state(
            session.state, "A", [{"id": "undo-mana:sr-0", "action": "undo_mana", "source": "sr-0"}],
        )
        self.assertIsNotNone(undo_ctx)
        self.assertFalse(undo_ctx["locked"])
        self.assertEqual(undo_ctx["undoable_depth"], 1)
        self.assertEqual(undo_ctx["chain"][0]["status"], "reversible")

        stale = compute_mana_preview(
            session.engine, "A",
            decision_id=session.state.pending_decision.decision_id,
            action_id="pass",
            expected_view_revision=session.state.revision + 99,
        )
        self.assertFalse(stale["ok"])
        self.assertEqual(stale["code"], "stale_revision")

    def test_phase6_closed_schemas_valid_json(self):
        root = Path(__file__).resolve().parents[1]
        for name in ("decision-packet.schema.json", "command-envelope.schema.json"):
            data = json.loads((root / "schemas" / name).read_text(encoding="utf-8"))
            self.assertIs(data.get("additionalProperties"), False)


if __name__ == "__main__":
    unittest.main()
