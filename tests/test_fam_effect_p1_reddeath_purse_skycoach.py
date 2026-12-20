"""Compiler, fail-closed, runtime, and replay tests for P1 cards:
- Red Death, Shipwrecker (#47)
- Bucknard's Everfull Purse (#64)
- Skycoach Waypoint (#159)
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
from quorune.preparation_model import PREPARED_FIELD
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.semantic_runtime.goad_draw_mana import (
    GOAD_DRAW_ADD_RED_CAPABILITY,
    GOAD_DRAW_ADD_RED_MECHANIC,
    GOAD_DRAW_ADD_RED_OPERATION,
    GOAD_DRAW_ADD_RED_TEMPLATE,
    goad_draw_add_red_node_capabilities,
)
from quorune.semantic_runtime.roll_d4_treasure_pass_right import (
    ROLL_D4_TREASURES_PASS_RIGHT_CAPABILITY,
    ROLL_D4_TREASURES_PASS_RIGHT_MECHANIC,
    ROLL_D4_TREASURES_PASS_RIGHT_OPERATION,
    ROLL_D4_TREASURES_PASS_RIGHT_TEMPLATE,
    player_to_right,
    roll_d4_treasures_pass_right_node_capabilities,
)
from quorune.semantic_runtime.target_become_prepared import (
    TARGET_BECOME_PREPARED_CAPABILITY,
    TARGET_BECOME_PREPARED_MECHANIC,
    TARGET_BECOME_PREPARED_OPERATION,
    TARGET_BECOME_PREPARED_TEMPLATE,
    target_become_prepared_node_capabilities,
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
            "id": GOAD_DRAW_ADD_RED_CAPABILITY,
            "version": 1,
            "status": "trusted",
            "blockers": [],
            "dependencies": [
                "combat.goad.fixed_instruction",
                "mana.activated.fixed_output",
                "target.revalidate_resolution",
                "zone.draw.library_to_hand",
            ],
            "official_rules": ["106.1", "121.1", "605.1a", "608.2b", "701.38"],
            "supported_profiles": ["traditional", "commander_duel", "commander_review"],
            "required_evidence": ["positive", "negative", "interaction", "multiplayer", "privacy", "replay"],
            "implementation_components": [
                "quorune.semantic_runtime.goad_draw_mana.GoadDrawAddRedHandler",
                "quorune.semantic_runtime.goad_draw_mana.execute_goad_draw_add_red",
                "quorune.semantic_runtime.goad_draw_mana.goad_draw_add_red_template",
            ],
        },
        {
            "id": ROLL_D4_TREASURES_PASS_RIGHT_CAPABILITY,
            "version": 1,
            "status": "trusted",
            "blockers": [],
            "dependencies": [
                "continuous.control.fixed_resolution",
                "token.creation.fixed_definition",
            ],
            "official_rules": ["111.10a", "608.2b", "613.1b", "706.2", "800.4a"],
            "supported_profiles": ["traditional", "commander_duel", "commander_review"],
            "required_evidence": ["positive", "negative", "interaction", "multiplayer", "privacy", "replay"],
            "implementation_components": [
                "quorune.semantic_runtime.roll_d4_treasure_pass_right.RollD4TreasuresPassRightHandler",
                "quorune.semantic_runtime.roll_d4_treasure_pass_right.execute_roll_d4_treasures_pass_right",
                "quorune.semantic_runtime.roll_d4_treasure_pass_right.player_to_right",
                "quorune.semantic_runtime.roll_d4_treasure_pass_right.roll_d4_treasures_pass_right_template",
            ],
        },
        {
            "id": TARGET_BECOME_PREPARED_CAPABILITY,
            "version": 1,
            "status": "trusted",
            "blockers": [],
            "dependencies": [
                "card.preparation.source_result",
                "target.revalidate_resolution",
            ],
            "official_rules": ["608.2b", "723.2a", "723.2b"],
            "supported_profiles": ["traditional", "commander_duel", "commander_review"],
            "required_evidence": ["positive", "negative", "interaction", "multiplayer", "privacy", "replay"],
            "implementation_components": [
                "quorune.semantic_runtime.target_become_prepared.TargetBecomePreparedHandler",
                "quorune.semantic_runtime.target_become_prepared.execute_target_become_prepared",
                "quorune.semantic_runtime.target_become_prepared.target_become_prepared_template",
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


def _prepare_fixture_card() -> dict:
    front = {
        "object": "card_face",
        "name": "Generic Preparation Creature",
        "mana_cost": "{2}{B}",
        "type_line": "Creature — Human",
        "oracle_text": "This creature enters prepared.",
        "power": "2",
        "toughness": "3",
        "colors": ["B"],
    }
    inset = {
        "object": "card_face",
        "name": "Generic Preparation Spell",
        "mana_cost": "{B}",
        "type_line": "Sorcery",
        "oracle_text": "Draw a card.",
        "colors": ["B"],
    }
    return {
        "oracle_id": "fixture:preparation-skycoach",
        "name": "Generic Preparation Creature // Generic Preparation Spell",
        "mana_cost": "{2}{B}",
        "cmc": 3.0,
        "type_line": front["type_line"],
        "oracle_text": front["oracle_text"],
        "power": "2",
        "toughness": "3",
        "colors": ["B"],
        "color_identity": ["B"],
        "keywords": [],
        "produced_mana": [],
        "layout": "prepare",
        "released_at": "2026-01-01",
        "legalities": {"commander": "legal"},
        "card_faces": [front, inset],
    }


class ThreeP1RedDeathPurseSkycoachCompilerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.ext_reg = _build_extended_registry()
        cls.db = CardDatabase(PINNED_DB)
        cls.addClassCleanup(cls.db.close)

    def test_fameff_p1_reddeath_purse_skycoach_default_registry_fails_closed(self) -> None:
        raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        excluded = {
            GOAD_DRAW_ADD_RED_CAPABILITY,
            ROLL_D4_TREASURES_PASS_RIGHT_CAPABILITY,
            TARGET_BECOME_PREPARED_CAPABILITY,
        }
        raw["capabilities"] = [c for c in raw["capabilities"] if c["id"] not in excluded]
        stripped_reg = CapabilityRegistry(raw)
        stripped_reg.mark_evidence_verified(DEFAULT_REGISTRY.evidence_fingerprint)
        for name in ("Red Death, Shipwrecker", "Bucknard's Everfull Purse", "Skycoach Waypoint"):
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

    def test_fameff_p1_reddeath_purse_skycoach_extended_registry_exact_and_strict(self) -> None:
        expectations = (
            ("Red Death, Shipwrecker", 1, GOAD_DRAW_ADD_RED_TEMPLATE),
            ("Bucknard's Everfull Purse", 1, ROLL_D4_TREASURES_PASS_RIGHT_TEMPLATE),
            ("Skycoach Waypoint", 2, TARGET_BECOME_PREPARED_TEMPLATE),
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

    def test_fameff_p1_reddeath_purse_skycoach_negative_shape_mutations_fail_closed(self) -> None:
        self.assertEqual(
            goad_draw_add_red_node_capabilities(
                effects=({"op": GOAD_DRAW_ADD_RED_OPERATION, "card": "$target.0"},),
                target_schema={"zones": ["battlefield"], "categories": ["permanent"], "types_any": ["creature"], "count": 1},
                mechanic_ids=(GOAD_DRAW_ADD_RED_MECHANIC,),
            ),
            (),
        )
        self.assertEqual(
            roll_d4_treasures_pass_right_node_capabilities(
                effects=({"op": ROLL_D4_TREASURES_PASS_RIGHT_OPERATION, "source": "$source"},),
                target_schema={"zones": ["player"], "categories": ["player"], "count": 1},
                mechanic_ids=(ROLL_D4_TREASURES_PASS_RIGHT_MECHANIC,),
            ),
            (),
        )
        self.assertEqual(
            target_become_prepared_node_capabilities(
                effects=({"op": TARGET_BECOME_PREPARED_OPERATION, "card": "$target.0"},),
                target_schema={"zones": ["battlefield"], "categories": ["permanent"], "types_any": ["artifact"], "count": 1},
                mechanic_ids=(TARGET_BECOME_PREPARED_MECHANIC,),
            ),
            (),
        )


class ThreeP1RedDeathPurseSkycoachRuntimeReplayTests(unittest.TestCase):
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
        path = Path(cls.temporary.name) / "p1-rd-purse-sky.sqlite3"
        extra = Path(cls.temporary.name) / "p1-rd-purse-sky-cards.json"
        cards = [
            _load_card_fixture(n)
            for n in ("Red Death, Shipwrecker", "Bucknard's Everfull Purse", "Skycoach Waypoint")
        ]
        cards.append(_prepare_fixture_card())
        extra.write_text(json.dumps({"schema_version": 1, "cards": cards}), encoding="utf-8")
        build_fixture_database([ROOT / "tests/fixtures/bound-effect-program-cards.json", extra], path)
        cls.db = CardDatabase(path)
        cls.registry = _build_extended_registry()
        cls.deck = DeckDefinition(
            "Three P1 Red Death Purse Skycoach",
            [DeckEntry("Generic Bound Commander", 1, "commander"), DeckEntry("Generic Bound Plains", 30)],
            ["Generic Bound Commander"],
        )

    @classmethod
    def tearDownClass(cls) -> None:
        cls.db.close()
        cls.temporary.cleanup()

    def test_fameff_p1_red_death_goads_draws_adds_red_and_replays(self) -> None:
        session = self.session(740047)
        rd = self.add(session.engine, "Red Death, Shipwrecker")
        own_bear = self.add(session.engine, "Grizzly Bears", seat="A", ref="rd-own")
        opp_bear = self.add(session.engine, "Grizzly Bears", seat="B", ref="rd-opp")
        self.prepare(session)
        self.checkpoint(session)
        rd_binding = self.binding(session, rd)
        self.assertTrue(rd_binding["strict_capability_ready"], rd_binding)

        act = next(r for r in self.actions(session) if r["id"].startswith(f"activate:{rd.ref}:"))
        # Negative: own creature is illegal target
        bad = session.act("pilot:A", {"action_id": act["id"], "targets": [own_bear.ref], "pay": "auto"})
        self.assertFalse(bad.ok)

        b_hand_before = len(session.state.players["B"].zones["hand"])
        a_red_before = session.state.players["A"].mana_pool.get("R", 0)
        res = session.act("pilot:A", {"action_id": act["id"], "targets": [opp_bear.ref], "pay": "auto"})
        self.assertTrue(res.ok, res.summary)
        session = self.replay(session, load=True)
        self.assertIsNone(self.resolve(session))

        opp_card = session.state.cards[opp_bear.object_id]
        self.assertEqual([g.player for g in opp_card.goaded_by], ["A"])
        self.assertEqual(len(session.state.players["B"].zones["hand"]), b_hand_before + 1)
        self.assertEqual(session.state.players["A"].mana_pool.get("R", 0), a_red_before + 1)
        self.replay(session, load=True)

    def test_fameff_p1_bucknards_purse_rolls_d4_treasures_passes_right_and_replays(self) -> None:
        session = self.session(740064)
        purse = self.add(session.engine, "Bucknard's Everfull Purse")
        self.prepare(session, mana={"C": 1})
        self.checkpoint(session)
        purse_binding = self.binding(session, purse)
        self.assertTrue(purse_binding["strict_capability_ready"], purse_binding)

        expected_right = player_to_right(session.engine, "A")
        self.assertEqual(expected_right, session.state.turn_order[-1])
        self.assertNotEqual(expected_right, session.state.turn_order[1])

        treasures_before = [
            oid for oid in session.state.players["A"].zones["battlefield"]
            if session.state.cards[oid].is_token
        ]
        act = next(r for r in self.actions(session) if r["id"].startswith(f"activate:{purse.ref}:"))
        res = session.act("pilot:A", {"action_id": act["id"], "pay": "auto"})
        self.assertTrue(res.ok, res.summary)
        session = self.replay(session, load=True)
        self.assertIsNone(self.resolve(session))

        treasures_after = [
            oid for oid in session.state.players["A"].zones["battlefield"]
            if session.state.cards[oid].is_token
        ]
        created = len(treasures_after) - len(treasures_before)
        self.assertGreaterEqual(created, 1)
        self.assertLessEqual(created, 4)
        self.assertEqual(session.state.cards[purse.object_id].controller, expected_right)
        self.replay(session, load=True)

    def test_fameff_p1_skycoach_waypoint_prepares_only_prepare_creature_and_replays(self) -> None:
        session = self.session(740159)
        waypoint = self.add(session.engine, "Skycoach Waypoint", ref="sky-wp1")
        waypoint2 = self.add(session.engine, "Skycoach Waypoint", ref="sky-wp2")
        bear = self.add(session.engine, "Grizzly Bears", ref="sky-bear")
        prep_creature = self.add(
            session.engine,
            "Generic Preparation Creature // Generic Preparation Spell",
            ref="sky-prep",
        )
        # Ensure prep_creature is currently unprepared (remove any prepared state from direct add)
        prep_creature.annotations.pop(PREPARED_FIELD, None)
        self.prepare(session, mana={"C": 6})
        self.checkpoint(session)
        wp_binding = self.binding(session, waypoint)
        self.assertTrue(wp_binding["strict_capability_ready"], wp_binding)

        # Target non-prepare creature -> legal, resolves as no-op
        act = next(
            r for r in self.actions(session)
            if r["id"].startswith(f"activate:{waypoint.ref}:") and ":ab2" in r["id"]
        )
        res_noop = session.act("pilot:A", {"action_id": act["id"], "targets": [bear.ref], "pay": "auto"})
        self.assertTrue(res_noop.ok, res_noop.summary)
        self.assertIsNone(self.resolve(session))
        self.assertNotIn(PREPARED_FIELD, session.state.cards[bear.object_id].annotations)

        # Target prepare creature with second waypoint -> becomes prepared + exiled copy created!
        exile_before = len(session.state.players["A"].zones["exile"])
        act2 = next(
            r for r in self.actions(session)
            if r["id"].startswith(f"activate:{waypoint2.ref}:") and ":ab2" in r["id"]
        )
        res_ok = session.act("pilot:A", {"action_id": act2["id"], "targets": [prep_creature.ref], "pay": "auto"})
        self.assertTrue(res_ok.ok, res_ok.summary)
        session = self.replay(session, load=True)
        self.assertIsNone(self.resolve(session))
        self.assertIn(PREPARED_FIELD, session.state.cards[prep_creature.object_id].annotations)
        self.assertEqual(len(session.state.players["A"].zones["exile"]), exile_before + 1)
        self.replay(session, load=True)


if __name__ == "__main__":
    unittest.main()
