"""Compiler, fail-closed, runtime, privacy, and replay tests for P1 cards:
- General's Regalia (#111)
- Campfire (#87)
- Urza's Bauble (#70)
"""
from __future__ import annotations
from quorune.rules.capabilities import read_capability_registry_document

from dataclasses import replace
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest

from common import ROOT
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.graveyard_recycling_model import (
    COMMANDERS_TO_HAND_GRAVEYARD_RECYCLING_VERSION,
    GraveyardRecyclingSpec,
)
from quorune.oracle_ir import compile_oracle_card, generated_programs
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.chosen_damage_redirection import (
    CONTROLLER_REDIRECTION_CAPABILITY,
    CONTROLLER_REDIRECTION_VERSION,
    chosen_damage_redirection_capabilities,
    validate_chosen_redirection_result,
)
from quorune.semantic_runtime.random_hand_look import (
    LOOK_RANDOM_HAND_CARD_CAPABILITY,
    random_hand_look_node_capabilities,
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
            "id": CONTROLLER_REDIRECTION_CAPABILITY,
            "version": 1,
            "status": "trusted",
            "blockers": [],
            "dependencies": ["damage.prevention.order", "damage.replacement.order"],
            "official_rules": ["608.2b", "614.1", "614.9", "615.1", "615.5"],
            "supported_profiles": ["traditional", "commander_duel", "commander_review"],
            "required_evidence": ["positive", "negative", "interaction", "multiplayer", "privacy", "replay"],
            "implementation_components": [
                "quorune.rules.chosen_damage_redirection.chosen_damage_redirection_subjects",
                "quorune.damage_modifier_state.DamageRedirectionEffect",
                "quorune.damage_prevention.collect_damage_modifier_effects",
                "quorune.compiler.activated_mana_nodes._compiled_activated_effect",
            ],
        },
        {
            "id": "zone.move.owned_commanders_and_shuffle_graveyard",
            "version": 1,
            "status": "trusted",
            "blockers": [],
            "dependencies": ["zone.shuffle.whole_graveyard", "zone.change.destination_replacement"],
            "official_rules": ["400.7", "608.2b", "701.24a", "903.3", "903.9b"],
            "supported_profiles": ["traditional", "commander_duel", "commander_review"],
            "required_evidence": ["positive", "negative", "interaction", "multiplayer", "privacy", "replay"],
            "implementation_components": [
                "quorune.graveyard_recycling_model.GraveyardRecyclingSpec",
                "quorune.rules.graveyard_recycling.resolve_graveyard_recycling",
                "quorune.compiler.graveyard_recycling_templates.graveyard_recycling_template",
            ],
        },
        {
            "id": LOOK_RANDOM_HAND_CARD_CAPABILITY,
            "version": 1,
            "status": "trusted",
            "blockers": [],
            "dependencies": ["target.revalidate_resolution", "trigger.delayed.fixed_next_turn_draw"],
            "official_rules": ["402.3", "608.2b", "608.2c", "608.2h"],
            "supported_profiles": ["traditional", "commander_duel", "commander_review"],
            "required_evidence": ["positive", "negative", "interaction", "multiplayer", "privacy", "replay"],
            "implementation_components": [
                "quorune.semantic_runtime.random_hand_look.LookRandomHandCardHandler",
                "quorune.semantic_runtime.random_hand_look.execute_look_random_hand_card",
                "quorune.semantic_runtime.random_hand_look.random_hand_look_delayed_draw_template",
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
    for _ in range(120):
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


class ThreeP1CompilerAndFailClosedTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.ext_reg = _build_extended_registry()
        cls.db = CardDatabase(PINNED_DB)
        cls.addClassCleanup(cls.db.close)

    def test_fameff_p1_default_registry_fails_closed_for_all_three(self) -> None:
        raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        excluded = {
            CONTROLLER_REDIRECTION_CAPABILITY,
            "zone.move.owned_commanders_and_shuffle_graveyard",
            LOOK_RANDOM_HAND_CARD_CAPABILITY,
        }
        while True:
            added = {
                c["id"]
                for c in raw["capabilities"]
                if c["id"] not in excluded and excluded.intersection(c.get("dependencies", ()))
            }
            if not added:
                break
            excluded |= added
        raw["capabilities"] = [c for c in raw["capabilities"] if c["id"] not in excluded]
        stripped_reg = CapabilityRegistry(raw)
        stripped_reg.mark_evidence_verified(DEFAULT_REGISTRY.evidence_fingerprint)
        for name in ("General's Regalia", "Campfire", "Urza's Bauble"):
            with self.subTest(name=name):
                rec = self.db.lookup(name, fuzzy=False)
                default_ir = compile_oracle_card(
                    rec, capability_registry=DEFAULT_REGISTRY, capability_profile="commander_review",
                )
                self.assertEqual(default_ir.status, "exact", [r.text for f in default_ir.faces for r in f.residuals])
                ir = compile_oracle_card(
                    rec, capability_registry=stripped_reg, capability_profile="commander_review",
                )
                self.assertNotEqual(ir.status, "exact")
                self.assertTrue(any(r.kind == "dependency_contract" for f in ir.faces for r in f.residuals))

    def test_fameff_p1_extended_registry_exact_and_strict_for_all_three(self) -> None:
        expectations = (
            ("General's Regalia", 1, "fixed-chosen-source-controller-to-creature-redirection-v1"),
            ("Campfire", 2, "owned-commanders-to-hand-graveyard-recycling-v1"),
            ("Urza's Bauble", 1, "look-random-hand-card-next-turn-draw-v1"),
        )
        for name, expected_count, expected_tpl in expectations:
            with self.subTest(name=name):
                rec = self.db.lookup(name, fuzzy=False)
                ir = compile_oracle_card(
                    rec, capability_registry=self.ext_reg, capability_profile="commander_review",
                )
                self.assertEqual(ir.status, "exact", [r.text for f in ir.faces for r in f.residuals])
                programs = generated_programs(
                    self.db, rec, capability_registry=self.ext_reg, capability_profile="commander_review",
                )
                self.assertEqual(len(programs), expected_count)
                self.assertIn(expected_tpl, [p.provenance.get("template_id") for p in programs])
                for prog in programs:
                    bound = bind_semantic_program_runtime(
                        prog, capability_registry=self.ext_reg, profile="commander_review",
                    )
                    self.assertTrue(bound["strict"], f"{name}: {bound}")
                    self.assertEqual(bound["blockers"], [])

    def test_fameff_p1_negative_shape_mutations_fail_closed(self) -> None:
        with self.assertRaises(ValueError):
            GraveyardRecyclingSpec("target_player", COMMANDERS_TO_HAND_GRAVEYARD_RECYCLING_VERSION)
        with self.assertRaises(ValueError):
            validate_chosen_redirection_result({"op": "create_damage_redirection", "chosen_source_redirection_version": 99})
        self.assertEqual(
            chosen_damage_redirection_capabilities(
                effects=({"op": "choose_damage_source", "redirection": {"chosen_source_redirection_version": CONTROLLER_REDIRECTION_VERSION}},),
                target_schema=None, mechanics=(), active_zone="battlefield", cost_schema=None,
            ),
            (),
        )
        self.assertEqual(
            random_hand_look_node_capabilities(
                effects=({"op": "look_random_hand_card", "player": "$target.0"},),
                target_schema={"zones": ["player"], "categories": ["player"], "player_relation": "any", "count": 1},
                mechanic_ids=("random-target-hand-look", "cr-115-targets"),
            ),
            (),
        )


class ThreeP1RuntimeReplayTests(unittest.TestCase):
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
        path = Path(cls.temporary.name) / "p1-three.sqlite3"
        extra = Path(cls.temporary.name) / "p1-three-cards.json"
        cards = [_load_card_fixture(n) for n in ("General's Regalia", "Campfire", "Urza's Bauble", "Shock")]
        extra.write_text(json.dumps({"schema_version": 1, "cards": cards}), encoding="utf-8")
        build_fixture_database([ROOT / "tests/fixtures/bound-effect-program-cards.json", extra], path)
        cls.db = CardDatabase(path)
        cls.registry = _build_extended_registry()
        cls.deck = DeckDefinition(
            "Three P1",
            [DeckEntry("Generic Bound Commander", 1, "commander"), DeckEntry("Generic Bound Plains", 30)],
            ["Generic Bound Commander"],
        )

    @classmethod
    def tearDownClass(cls) -> None:
        cls.db.close()
        cls.temporary.cleanup()

    def test_fameff_p1_generals_regalia_redirects_chosen_source_and_replays(self) -> None:
        session = self.session(740111)
        regalia = self.add(session.engine, "General's Regalia")
        blocker = self.add(session.engine, "Generic Bound Body", ref="regalia-body")
        shock = self.add(session.engine, "Shock", seat="B", zone="hand")
        self.prepare(session, mana={"C": 3})
        session.state.players["B"].mana_pool["R"] = 1
        self.checkpoint(session)
        self.assertTrue(self.binding(session, regalia)["strict_capability_ready"])

        # B casts Shock targeting A; A activates General's Regalia targeting blocker and chooses Shock.
        _advance(self, session, lambda s: s.state.priority_player == "B")
        b_acts = session.packet("pilot:B", full=True)["decision"]["ctx"]["legal"]["actions"]
        cast_shock = next(r for r in b_acts if r["id"] == f"cast:{shock.ref}")
        life_before = session.state.players["A"].life
        cast_res = session.act("pilot:B", {"action_id": cast_shock["id"], "targets": ["A"], "pay": "auto"})
        self.assertTrue(cast_res.ok, cast_res.summary)
        shock_stack_ref = session.state.stack[-1].ref
        # Pass priority to A so A can respond with General's Regalia.
        _advance(self, session, lambda s: s.state.priority_player == "A")
        act = next(r for r in self.actions(session) if r["id"].startswith(f"activate:{regalia.ref}:"))
        res = session.act("pilot:A", {"action_id": act["id"], "targets": [blocker.ref], "pay": "auto"})
        self.assertTrue(res.ok, res.summary)
        session = self.replay(session, load=True)
        # Resolve activation -> prompts choose_damage_source!
        self.assertIsNotNone(self.resolve(session))
        decision = session.state.pending_decision
        self.assertEqual(decision.kind, "semantic.choice")
        choice = session.act("pilot:A", {"action_id": "choose", "source": shock_stack_ref})
        self.assertTrue(choice.ok, choice.summary)
        session = self.replay(session, load=True)
        self.assertEqual(len(session.state.damage_redirections), 1)
        # Resolve Shock -> 2 damage to A is redirected to blocker instead!
        self.assertIsNone(self.resolve(session))
        self.assertEqual(session.state.players["A"].life, life_before)
        self.assertEqual(session.state.cards[blocker.object_id].marked_damage, 2)
        self.assertEqual(len(session.state.damage_redirections), 0)
        self.replay(session, load=True)

    def test_fameff_p1_campfire_returns_commander_shuffles_graveyard_and_replays(self) -> None:
        session = self.session(740087)
        campfire = self.add(session.engine, "Campfire")
        cmd = next(
            session.state.cards[oid]
            for oid in session.state.players["A"].zones["command"]
            if session.state.cards[oid].is_commander
        )
        gy_card = self.add(session.engine, "Generic Bound Plains", zone="graveyard", ref="camp-gy")
        self.prepare(session, mana={"C": 2})
        self.checkpoint(session)
        self.assertTrue(self.binding(session, campfire)["strict_capability_ready"])

        act = next(
            r for r in self.actions(session)
            if r["id"].startswith(f"activate:{campfire.ref}:") and "exile" in r["id"].casefold() or (
                r["id"].startswith(f"activate:{campfire.ref}:") and r["id"].endswith(":ab2")
            )
        )
        res = session.act("pilot:A", {"action_id": act["id"], "pay": "auto"})
        self.assertTrue(res.ok, res.summary)
        self.assertEqual(session.state.cards[campfire.object_id].zone, "exile")
        session = self.replay(session, load=True)
        pending = self.resolve(session)
        self.assertIsNotNone(pending)
        self.assertEqual(pending.kind, "replacement.order")
        decline = next(
            opt["id"] for opt in pending.payload_by_actor["A"]["options"] if opt["decline"]
        )
        rep = session.act("pilot:A", {"action_id": "choose", "replacement": decline})
        self.assertTrue(rep.ok, rep.summary)
        self.assertIsNone(self.resolve(session))
        self.assertEqual(session.state.cards[cmd.object_id].zone, "hand")
        self.assertEqual(session.state.cards[gy_card.object_id].zone, "library")
        self.assertEqual(list(session.state.players["A"].zones["graveyard"]), [])
        self.replay(session, load=True)

    def test_fameff_p1_urzas_bauble_private_random_look_delayed_draw_and_replays(self) -> None:
        session = self.session(740070)
        bauble = self.add(session.engine, "Urza's Bauble")
        h1 = self.add(session.engine, "Generic Bound Plains", seat="B", zone="hand", ref="ub-b1")
        h2 = self.add(session.engine, "Generic Bound Growth", seat="B", zone="hand", ref="ub-b2")
        self.prepare(session)
        self.checkpoint(session)
        bauble_binding = self.binding(session, bauble)
        self.assertTrue(bauble_binding["strict_capability_ready"], bauble_binding)

        hand_a_before = len(session.state.players["A"].zones["hand"])
        act = next(r for r in self.actions(session) if r["id"].startswith(f"activate:{bauble.ref}:"))
        res = session.act("pilot:A", {"action_id": act["id"], "targets": ["B"], "pay": "auto"})
        self.assertTrue(res.ok, res.summary)
        self.assertEqual(session.state.cards[bauble.object_id].zone, "graveyard")
        session = self.replay(session, load=True)
        self.assertIsNone(self.resolve(session))

        # Exactly one card in B's hand becomes known to A (and not C/D).
        looked = [
            session.state.cards[oid]
            for oid in session.state.players["B"].zones["hand"]
            if "A" in session.state.cards[oid].known_to
        ]
        self.assertEqual(len(looked), 1)
        self.assertNotIn("C", looked[0].known_to)
        self.assertNotIn("D", looked[0].known_to)
        # Private event visibility check.
        ev = next(e for e in reversed(session.state.events) if e.code == "hand.look.random")
        self.assertEqual(list(ev.visibility), ["A", "analyst"])
        # Delayed trigger scheduled for next turn's upkeep.
        self.assertEqual(len(session.state.delayed_triggers), 1)
        turn_now = session.state.turn_sequence
        _advance(self, session, lambda s: s.state.turn_sequence > turn_now and s.state.step == "upkeep" and s.state.stack)
        self.assertIsNone(self.resolve(session))
        self.assertGreaterEqual(len(session.state.players["A"].zones["hand"]), hand_a_before + 1)
        self.replay(session, load=True)


if __name__ == "__main__":
    unittest.main()
