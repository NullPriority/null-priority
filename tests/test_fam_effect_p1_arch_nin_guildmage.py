"""Compiler, fail-closed, runtime, and replay tests for P1 cards:
- Runed Arch (#49)
- Nin, the Pain Artist (#45)
- Duskmantle Guildmage (#33)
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
from quorune.semantic_runtime.announced_unblockable_power import (
    ANNOUNCED_UNBLOCKABLE_POWER2_CAPABILITY,
    ANNOUNCED_UNBLOCKABLE_POWER2_MECHANIC,
    ANNOUNCED_UNBLOCKABLE_POWER2_OPERATION,
    ANNOUNCED_UNBLOCKABLE_POWER2_TEMPLATE,
    announced_unblockable_power2_node_capabilities,
)
from quorune.semantic_runtime.damage_and_controller_draw_x import (
    DAMAGE_AND_DRAW_X_CAPABILITY,
    DAMAGE_AND_DRAW_X_MECHANIC,
    DAMAGE_AND_DRAW_X_OPERATION,
    DAMAGE_AND_DRAW_X_TEMPLATE,
    damage_and_draw_x_node_capabilities,
)
from quorune.semantic_runtime.turn_graveyard_loss import (
    TURN_GRAVEYARD_LOSS_CAPABILITY,
    TURN_GRAVEYARD_LOSS_MECHANIC,
    TURN_GRAVEYARD_LOSS_OPERATION,
    TURN_GRAVEYARD_LOSS_TEMPLATE,
    turn_graveyard_loss_node_capabilities,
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
            "id": ANNOUNCED_UNBLOCKABLE_POWER2_CAPABILITY,
            "version": 1,
            "status": "trusted",
            "blockers": [],
            "dependencies": [
                "activation.mana_cost.announced_x",
                "combat.declaration.typed_components",
                "continuous.resolution.declaration_rules_until_end_of_turn",
                "quantity_expression.declared_effect_amount",
                "target.revalidate_resolution",
            ],
            "official_rules": ["509.1b", "601.2b", "601.2c", "608.2b", "611.2c"],
            "supported_profiles": ["traditional", "commander_duel", "commander_review"],
            "required_evidence": ["positive", "negative", "interaction", "multiplayer", "privacy", "replay"],
            "implementation_components": [
                "quorune.semantic_runtime.announced_unblockable_power.AnnouncedUnblockablePower2Handler",
                "quorune.semantic_runtime.announced_unblockable_power.execute_announced_unblockable_power2",
                "quorune.semantic_runtime.announced_unblockable_power.announced_unblockable_power2_template",
            ],
        },
        {
            "id": DAMAGE_AND_DRAW_X_CAPABILITY,
            "version": 1,
            "status": "trusted",
            "blockers": [],
            "dependencies": [
                "activation.mana_cost.announced_x",
                "damage.amount.positive",
                "target.revalidate_resolution",
                "zone.draw.library_to_hand",
            ],
            "official_rules": ["120.3", "121.1", "601.2b", "608.2b", "608.2h"],
            "supported_profiles": ["traditional", "commander_duel", "commander_review"],
            "required_evidence": ["positive", "negative", "interaction", "multiplayer", "privacy", "replay"],
            "implementation_components": [
                "quorune.semantic_runtime.damage_and_controller_draw_x.DamageTargetAndControllerDrawXHandler",
                "quorune.semantic_runtime.damage_and_controller_draw_x.execute_damage_and_draw_x",
                "quorune.semantic_runtime.damage_and_controller_draw_x.damage_and_draw_x_template",
            ],
        },
        {
            "id": TURN_GRAVEYARD_LOSS_CAPABILITY,
            "version": 1,
            "status": "trusted",
            "blockers": [],
            "dependencies": [
                "life.change.effect",
                "trigger.event.normalized_zone_change",
                "trigger.placement.apnap",
            ],
            "official_rules": ["119.3", "404.1", "603.7", "603.7a", "603.7c", "608.2b"],
            "supported_profiles": ["traditional", "commander_duel", "commander_review"],
            "required_evidence": ["positive", "negative", "interaction", "multiplayer", "privacy", "replay"],
            "implementation_components": [
                "quorune.semantic_runtime.turn_graveyard_loss.ScheduleTurnGraveyardLossHandler",
                "quorune.semantic_runtime.turn_graveyard_loss.execute_schedule_turn_graveyard_loss",
                "quorune.semantic_runtime.turn_graveyard_loss.collect_turn_opponent_graveyard_losses",
                "quorune.semantic_runtime.turn_graveyard_loss.expire_turn_opponent_graveyard_losses",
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


class ThreeP1ArchNinGuildmageCompilerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.ext_reg = _build_extended_registry()
        cls.db = CardDatabase(PINNED_DB)
        cls.addClassCleanup(cls.db.close)

    def test_fameff_p1_arch_nin_guildmage_default_registry_fails_closed(self) -> None:
        raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        excluded = {
            ANNOUNCED_UNBLOCKABLE_POWER2_CAPABILITY,
            DAMAGE_AND_DRAW_X_CAPABILITY,
            TURN_GRAVEYARD_LOSS_CAPABILITY,
        }
        raw["capabilities"] = [c for c in raw["capabilities"] if c["id"] not in excluded]
        stripped_reg = CapabilityRegistry(raw)
        stripped_reg.mark_evidence_verified(DEFAULT_REGISTRY.evidence_fingerprint)
        for name in ("Runed Arch", "Nin, the Pain Artist", "Duskmantle Guildmage"):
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

    def test_fameff_p1_arch_nin_guildmage_extended_registry_exact_and_strict(self) -> None:
        expectations = (
            ("Runed Arch", 2, ANNOUNCED_UNBLOCKABLE_POWER2_TEMPLATE),
            ("Nin, the Pain Artist", 1, DAMAGE_AND_DRAW_X_TEMPLATE),
            ("Duskmantle Guildmage", 2, TURN_GRAVEYARD_LOSS_TEMPLATE),
        )
        for name, expected_count, expected_tpl in expectations:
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
                self.assertIn(expected_tpl, [p.provenance.get("template_id") for p in programs])
                for prog in programs:
                    bound = bind_semantic_program_runtime(
                        prog, capability_registry=self.ext_reg, profile="commander_review",
                    )
                    self.assertTrue(bound["strict"], f"{name}: {bound}")
                    self.assertEqual(bound["blockers"], [])

    def test_fameff_p1_arch_nin_guildmage_negative_shape_mutations_fail_closed(self) -> None:
        self.assertEqual(
            announced_unblockable_power2_node_capabilities(
                effects=({"op": ANNOUNCED_UNBLOCKABLE_POWER2_OPERATION, "cards": "$targets"},),
                target_schema={"zones": ["battlefield"], "categories": ["permanent"], "types_any": ["creature"]},
                mechanic_ids=(ANNOUNCED_UNBLOCKABLE_POWER2_MECHANIC,),
            ),
            (),
        )
        self.assertEqual(
            damage_and_draw_x_node_capabilities(
                effects=({"op": DAMAGE_AND_DRAW_X_OPERATION, "source": "$source", "target": "$target.0", "amount": 2},),
                target_schema={"zones": ["battlefield"], "categories": ["permanent"], "types_any": ["creature"], "count": 1},
                mechanic_ids=(DAMAGE_AND_DRAW_X_MECHANIC,),
            ),
            (),
        )
        self.assertEqual(
            turn_graveyard_loss_node_capabilities(
                effects=({"op": TURN_GRAVEYARD_LOSS_OPERATION},),
                target_schema={"zones": ["player"], "categories": ["player"], "count": 1},
                mechanic_ids=(TURN_GRAVEYARD_LOSS_MECHANIC,),
            ),
            (),
        )


class ThreeP1ArchNinGuildmageRuntimeReplayTests(unittest.TestCase):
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
        path = Path(cls.temporary.name) / "p1-arch-nin-gm.sqlite3"
        extra = Path(cls.temporary.name) / "p1-arch-nin-gm-cards.json"
        cards = [
            _load_card_fixture(n)
            for n in ("Runed Arch", "Nin, the Pain Artist", "Duskmantle Guildmage", "Hill Giant")
        ]
        extra.write_text(json.dumps({"schema_version": 1, "cards": cards}), encoding="utf-8")
        build_fixture_database([ROOT / "tests/fixtures/bound-effect-program-cards.json", extra], path)
        cls.db = CardDatabase(path)
        cls.registry = _build_extended_registry()
        cls.deck = DeckDefinition(
            "Three P1 Arch Nin GM",
            [DeckEntry("Generic Bound Commander", 1, "commander"), DeckEntry("Generic Bound Plains", 30)],
            ["Generic Bound Commander"],
        )

    @classmethod
    def tearDownClass(cls) -> None:
        cls.db.close()
        cls.temporary.cleanup()

    def test_fameff_p1_runed_arch_announced_x_unblockable_power2_and_replays(self) -> None:
        session = self.session(740049)
        arch = self.add(session.engine, "Runed Arch")
        b1 = self.add(session.engine, "Grizzly Bears", ref="arch-b1")
        b2 = self.add(session.engine, "Grizzly Bears", ref="arch-b2")
        big = self.add(session.engine, "Hill Giant", ref="arch-big")
        self.prepare(session, mana={"C": 2})
        self.checkpoint(session)
        arch_binding = self.binding(session, arch)
        self.assertTrue(arch_binding["strict_capability_ready"], arch_binding)

        act = next(r for r in self.actions(session) if r["id"].startswith(f"activate:{arch.ref}:"))
        # Negative: power > 2 target rejected
        bad = session.act("pilot:A", {"action_id": act["id"], "x": 1, "targets": [big.ref], "pay": "auto"})
        self.assertFalse(bad.ok)
        # Positive: X=2 targeting two power-2 creatures
        res = session.act("pilot:A", {"action_id": act["id"], "x": 2, "targets": [b1.ref, b2.ref], "pay": "auto"})
        self.assertTrue(res.ok, res.summary)
        self.assertEqual(session.state.cards[arch.object_id].zone, "graveyard")
        session = self.replay(session, load=True)
        self.assertIsNone(self.resolve(session))

        rules = [
            e for e in session.state.continuous_effects
            if type(e).__name__ == "ResolutionDeclarationRuleEffect"
        ]
        self.assertTrue(rules, session.state.continuous_effects)
        self.assertEqual(
            [obj.object_id for obj in rules[-1].locked_objects],
            [b1.object_id, b2.object_id],
        )
        ev = next(e for e in reversed(session.state.events) if e.code == "combat.declaration_restriction")
        self.assertEqual(ev.details["restriction"], "unblockable")
        self.assertEqual(ev.details["targets"], [b1.ref, b2.ref])
        self.replay(session, load=True)

    def test_fameff_p1_nin_pain_artist_damage_and_controller_draw_x_and_replays(self) -> None:
        session = self.session(740045)
        nin = self.add(session.engine, "Nin, the Pain Artist")
        bear = self.add(session.engine, "Grizzly Bears", seat="B", ref="nin-bear")
        self.prepare(session, mana={"C": 2, "U": 1, "R": 1})
        self.checkpoint(session)
        nin_binding = self.binding(session, nin)
        self.assertTrue(nin_binding["strict_capability_ready"], nin_binding)

        b_hand_before = len(session.state.players["B"].zones["hand"])
        act = next(r for r in self.actions(session) if r["id"].startswith(f"activate:{nin.ref}:"))
        res = session.act("pilot:A", {"action_id": act["id"], "x": 2, "targets": [bear.ref], "pay": "auto"})
        self.assertTrue(res.ok, res.summary)
        session = self.replay(session, load=True)
        self.assertIsNone(self.resolve(session))

        self.assertEqual(session.state.cards[bear.object_id].zone, "graveyard")
        self.assertEqual(len(session.state.players["B"].zones["hand"]), b_hand_before + 2)
        self.replay(session, load=True)

    def test_fameff_p1_duskmantle_guildmage_turn_graveyard_loss_expires_and_replays(self) -> None:
        session = self.session(740033)
        gm = self.add(session.engine, "Duskmantle Guildmage")
        self.prepare(session, mana={"C": 3, "U": 2, "B": 2})
        self.checkpoint(session)
        gm_binding = self.binding(session, gm)
        self.assertTrue(gm_binding["strict_capability_ready"], gm_binding)

        acts = [r for r in self.actions(session) if r["id"].startswith(f"activate:{gm.ref}:")]
        self.assertEqual(len(acts), 2, acts)
        ab_loss = next(r for r in acts if "opponent's graveyard" in r.get("label", "").casefold() or r["id"].endswith(":ab1"))
        ab_mill = next(r for r in acts if r["id"] != ab_loss["id"])

        b_life_before = session.state.players["B"].life
        a_life_before = session.state.players["A"].life
        res = session.act("pilot:A", {"action_id": ab_loss["id"], "pay": "auto"})
        self.assertTrue(res.ok, res.summary)
        session = self.replay(session, load=True)
        self.assertIsNone(self.resolve(session))
        self.assertEqual(len(session.state.delayed_triggers), 1)

        # Mill 2 cards from B -> triggers twice, B loses 2 life
        res_mill = session.act("pilot:A", {"action_id": ab_mill["id"], "targets": ["B"], "pay": "auto"})
        self.assertTrue(res_mill.ok, res_mill.summary)
        order_decision = self.resolve(session)
        self.assertIsNotNone(order_decision)
        self.assertEqual(order_decision.kind, "trigger.order")
        trig_ids = [t["id"] for t in order_decision.payload_by_actor["A"]["triggers"]]
        self.assertEqual(len(trig_ids), 2)
        ord_res = session.act("pilot:A", {"action_id": "order", "triggers": trig_ids})
        self.assertTrue(ord_res.ok, ord_res.summary)
        self.assertIsNone(self.resolve(session))
        self.assertEqual(session.state.players["B"].life, b_life_before - 2)
        self.assertEqual(session.state.players["A"].life, a_life_before)
        self.replay(session, load=True)

        # Advance to next turn -> delayed trigger expires
        turn_now = session.state.turn_sequence
        _advance(self, session, lambda s: s.state.turn_sequence > turn_now and s.state.step == "upkeep")
        self.assertFalse(any(t.active for t in session.state.delayed_triggers))
        self.replay(session, load=True)


if __name__ == "__main__":
    unittest.main()
