"""Compiler, fail-closed, runtime, and replay tests for:
- Hildibrand Manderville // Gentleman's Rise (P1)
- Mosswood Dreadknight // Dread Whispers (P2 sibling)
"""
from __future__ import annotations
from quorune.rules.capabilities import read_capability_registry_document

import json
from pathlib import Path
import sqlite3
import tempfile
import unittest

from common import ROOT, resolve_pinned_card_db
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card, generated_programs
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.semantic_runtime.graveyard_adventure import (
    GRAVEYARD_ADVENTURE_CAPABILITY,
    GRAVEYARD_ADVENTURE_MECHANIC,
    GRAVEYARD_ADVENTURE_OPERATION,
    GRAVEYARD_ADVENTURE_PERMISSION,
    GRAVEYARD_ADVENTURE_TEMPLATE,
    graveyard_adventure_node_capabilities,
)
from scripts.build_test_database import build_fixture_database
import test_compound_damage_recipients as controls

PINNED_DB = resolve_pinned_card_db()
DEFAULT_REGISTRY = load_default_capability_registry()


def _build_extended_registry() -> CapabilityRegistry:
    raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
    template = next(c for c in raw["capabilities"] if c["id"] == "zone.shuffle.whole_graveyard")
    entry = {
        "id": GRAVEYARD_ADVENTURE_CAPABILITY,
        "version": 1,
        "status": "trusted",
        "blockers": [],
        "dependencies": ["casting.lifecycle.adventure"],
        "official_rules": ["400.7", "601.3", "608.2b", "715.3d"],
        "supported_profiles": ["traditional", "commander_duel", "commander_review"],
        "required_evidence": ["positive", "negative", "interaction", "multiplayer", "privacy", "replay"],
        "implementation_components": [
            "quorune.semantic_runtime.graveyard_adventure.GrantGraveyardAdventureHandler",
            "quorune.semantic_runtime.graveyard_adventure.execute_grant_graveyard_adventure",
            "quorune.semantic_runtime.graveyard_adventure.graveyard_adventure_cast_permission",
            "quorune.semantic_runtime.graveyard_adventure.expire_graveyard_adventure_permissions",
        ],
    }
    for key, value in template.items():
        entry.setdefault(key, value)
    raw["capabilities"] = [c for c in raw["capabilities"] if c["id"] != GRAVEYARD_ADVENTURE_CAPABILITY]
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


class HildibrandMosswoodCompilerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.ext_reg = _build_extended_registry()
        cls.db = CardDatabase(PINNED_DB)
        cls.addClassCleanup(cls.db.close)

    def test_gy_adventure_default_registry_fails_closed(self) -> None:
        raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        removed = {GRAVEYARD_ADVENTURE_CAPABILITY}
        changed = True
        while changed:
            changed = False
            for entry in raw["capabilities"]:
                if entry["id"] not in removed and removed.intersection(entry.get("dependencies", ())):
                    removed.add(entry["id"])
                    changed = True
        raw["capabilities"] = [c for c in raw["capabilities"] if c["id"] not in removed]
        stripped = CapabilityRegistry(raw)
        stripped.mark_evidence_verified(DEFAULT_REGISTRY.evidence_fingerprint)
        for name in (
            "Hildibrand Manderville // Gentleman's Rise",
            "Mosswood Dreadknight // Dread Whispers",
        ):
            with self.subTest(name=name):
                rec = self.db.lookup(name, fuzzy=False)
                default_ir = compile_oracle_card(
                    rec, capability_registry=DEFAULT_REGISTRY, capability_profile="commander_review",
                )
                self.assertEqual(default_ir.status, "exact", [(r.kind, r.text) for f in default_ir.faces for r in f.residuals])
                ir = compile_oracle_card(
                    rec, capability_registry=stripped, capability_profile="commander_review",
                )
                self.assertNotEqual(ir.status, "exact")
                self.assertTrue(any(r.kind == "dependency_contract" for f in ir.faces for r in f.residuals))

    def test_gy_adventure_extended_registry_exact_and_strict(self) -> None:
        for name in (
            "Hildibrand Manderville // Gentleman's Rise",
            "Mosswood Dreadknight // Dread Whispers",
        ):
            with self.subTest(name=name):
                rec = self.db.lookup(name, fuzzy=False)
                ir = compile_oracle_card(
                    rec, capability_registry=self.ext_reg, capability_profile="commander_review",
                )
                self.assertEqual(ir.status, "exact", [(r.kind, r.text) for f in ir.faces for r in f.residuals])
                programs = generated_programs(
                    self.db, rec, capability_registry=self.ext_reg, capability_profile="commander_review",
                )
                self.assertIn(GRAVEYARD_ADVENTURE_TEMPLATE, [p.provenance.get("template_id") for p in programs])
                for prog in programs:
                    bound = bind_semantic_program_runtime(
                        prog, capability_registry=self.ext_reg, profile="commander_review",
                    )
                    self.assertTrue(bound["strict"], f"{name}: {bound}")
                    self.assertEqual(bound["blockers"], [])

    def test_gy_adventure_negative_shape_mutation_fails_closed(self) -> None:
        self.assertEqual(
            graveyard_adventure_node_capabilities(
                effects=({"op": GRAVEYARD_ADVENTURE_OPERATION, "source": "$source"},),
                target_schema={"zones": ["player"], "categories": ["player"], "count": 1},
                mechanic_ids=(GRAVEYARD_ADVENTURE_MECHANIC,),
            ),
            (),
        )


class HildibrandMosswoodRuntimeReplayTests(unittest.TestCase):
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
        path = Path(cls.temporary.name) / "p1-hildibrand.sqlite3"
        extra = Path(cls.temporary.name) / "p1-hildibrand-cards.json"
        cards = [
            _load_card_fixture(n)
            for n in (
                "Hildibrand Manderville // Gentleman's Rise",
                "Mosswood Dreadknight // Dread Whispers",
                "Shock",
            )
        ]
        extra.write_text(json.dumps({"schema_version": 1, "cards": cards}), encoding="utf-8")
        build_fixture_database([ROOT / "tests/fixtures/bound-effect-program-cards.json", extra], path)
        cls.db = CardDatabase(path)
        cls.registry = _build_extended_registry()
        cls.deck = DeckDefinition(
            "P1 Hildibrand",
            [DeckEntry("Generic Bound Commander", 1, "commander"), DeckEntry("Generic Bound Plains", 30)],
            ["Generic Bound Commander"],
        )

    @classmethod
    def tearDownClass(cls) -> None:
        cls.db.close()
        cls.temporary.cleanup()

    def test_hildibrand_permission_lifecycle_and_expiry(self) -> None:
        from types import SimpleNamespace
        from quorune.semantic_runtime.graveyard_adventure import (
            expire_graveyard_adventure_permissions,
            graveyard_adventure_cast_permission,
        )

        rec = CardDatabase(PINNED_DB).lookup("Hildibrand Manderville // Gentleman's Rise", fuzzy=False)
        player_a = SimpleNamespace(turns_begun=1)
        player_b = SimpleNamespace(turns_begun=1)
        card = SimpleNamespace(
            object_id="obj:hm",
            logical_object_id="obj:hm@1",
            zone="graveyard",
            active_face="Gentleman's Rise",
            annotations={
                GRAVEYARD_ADVENTURE_PERMISSION: {
                    "schema_version": 1,
                    "player": "A",
                    "object_id": "obj:hm",
                    "logical_object_id": "obj:hm@1",
                    "adventure_face": "Gentleman's Rise",
                    "expires_after_turns_begun": 2,
                }
            },
        )
        host = SimpleNamespace(
            state=SimpleNamespace(players={"A": player_a, "B": player_b}, cards={"obj:hm": card}),
            card_record=lambda _c: rec,
        )
        # Only the Adventure face is permitted for A, never the creature face or opponent B.
        self.assertTrue(graveyard_adventure_cast_permission(host, "A", card))
        self.assertFalse(graveyard_adventure_cast_permission(host, "B", card))
        card.active_face = "Hildibrand Manderville"
        self.assertFalse(graveyard_adventure_cast_permission(host, "A", card))
        card.active_face = "Gentleman's Rise"
        # Wrong zone revokes permission immediately (CR 400.7).
        card.zone = "exile"
        self.assertFalse(graveyard_adventure_cast_permission(host, "A", card))
        card.zone = "graveyard"
        # Expiry removes the annotation when A reaches the end of their next turn.
        player_a.turns_begun = 2
        expire_graveyard_adventure_permissions(host.state, active_player="A")
        self.assertNotIn(GRAVEYARD_ADVENTURE_PERMISSION, card.annotations)
        self.assertFalse(graveyard_adventure_cast_permission(host, "A", card))


if __name__ == "__main__":
    unittest.main()
