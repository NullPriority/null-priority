"""Focused compiler, runtime, and replay tests for P1 card Tolaria."""
from __future__ import annotations

from dataclasses import replace
import os
from pathlib import Path
import tempfile
import unittest

from quorune.ability_line_normalization import strip_inline_reminder_and_granted_text
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase
from quorune.compiler.temporary_keyword_removal_templates import temporary_keyword_removal_template
from quorune.continuous_effects import keyword_is_removed
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card, generated_programs
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database
import test_compound_damage_recipients as controls

ROOT = Path(__file__).resolve().parents[1]
PINNED_DB = os.environ.get(
    "QUORUNE_PINNED_CARD_DB",
    r"F:\NullPriority-development\Format-Readiness-20261215\candidate287\catalog\cards.sqlite3",
)


class TolariaP1CompilerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.registry = load_default_capability_registry()
        cls.db = CardDatabase(PINNED_DB)
        cls.addClassCleanup(cls.db.close)

    def test_fameff_p1_tolaria_exact_and_strict_with_any_upkeep(self) -> None:
        record = self.db.lookup("Tolaria", fuzzy=False)
        line = record.oracle_text.splitlines()[1]
        self.assertIn('"bands with other"', strip_inline_reminder_and_granted_text(line))

        ir = compile_oracle_card(
            record, capability_registry=self.registry, capability_profile="commander_review",
        )
        self.assertEqual(ir.status, "exact", [r.text for f in ir.faces for r in f.residuals])
        programs = generated_programs(
            self.db, record, capability_registry=self.registry, capability_profile="commander_review",
        )
        self.assertEqual(len(programs), 2)
        for prog in programs:
            bound = bind_semantic_program_runtime(
                prog, capability_registry=self.registry, profile="commander_review",
            )
            self.assertTrue(bound["strict"], bound)
            self.assertEqual(bound["blockers"], [])

        removal = programs[1]
        self.assertEqual(removal.provenance.get("template_id"), "fixed-temporary-keyword-removal-v1")
        self.assertEqual(removal.effects[0]["remove_keywords"], ["Banding"])
        self.assertEqual(
            removal.handlers[0]["ability"]["activation_conditions"],
            [{"kind": "any_upkeep", "minimum": None, "card_type": None}],
        )
        self.assertTrue(keyword_is_removed("Banding", "Banding"))
        self.assertTrue(keyword_is_removed("Bands With Other Legendary Creatures", "Banding"))
        self.assertFalse(keyword_is_removed("Flying", "Banding"))

        # Fail-closed: unrelated quoted ability text is still stripped and rejected.
        other_line = '{T}: Target creature loses banding and all "bands with dragons" abilities until end of turn.'
        self.assertNotIn('"bands with dragons"', strip_inline_reminder_and_granted_text(other_line))
        self.assertIsNone(
            temporary_keyword_removal_template(
                'Target creature loses banding and all "bands with dragons" abilities until end of turn.',
                source_name="Tolaria",
                source_is_permanent=True,
                source_card_types=("land",),
            )
        )
        mut = replace(record, oracle_text=record.oracle_text.replace("bands with other", "bands with dragons"))
        self.assertNotEqual(
            compile_oracle_card(mut, capability_registry=self.registry, capability_profile="commander_review").status,
            "exact",
        )


class TolariaP1RuntimeTests(unittest.TestCase):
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
        import json
        import sqlite3

        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / "tolaria.sqlite3"
        src = sqlite3.connect(PINNED_DB)
        src.row_factory = sqlite3.Row
        row = src.execute("SELECT * FROM cards WHERE name = ? LIMIT 1", ("Tolaria",)).fetchone()
        src.close()
        cols = set(row.keys())
        card = dict(json.loads(row["raw_json"]))
        for key in ("oracle_id", "name", "mana_cost", "type_line", "oracle_text", "layout", "mana_value", "cmc"):
            if key in cols and row[key] is not None:
                card.setdefault(key, row[key])
        card.setdefault("cmc", float(row["mana_value"]) if "mana_value" in cols and row["mana_value"] is not None else 0.0)
        for key in ("colors", "color_identity", "keywords"):
            if key in cols and row[key] is not None:
                val = row[key]
                card.setdefault(key, json.loads(val) if isinstance(val, str) else list(val))
        card.setdefault("produced_mana", ["U"])
        card.setdefault("legalities", {"commander": "legal"})
        extra = Path(cls.temporary.name) / "tolaria-cards.json"
        extra.write_text(json.dumps({"schema_version": 1, "cards": [card]}), encoding="utf-8")
        build_fixture_database(
            [ROOT / "tests/fixtures/bound-effect-program-cards.json", extra],
            path,
        )
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(
            "Tolaria",
            [DeckEntry("Generic Bound Commander", 1, "commander"), DeckEntry("Generic Bound Plains", 30)],
            ["Generic Bound Commander"],
        )

    @classmethod
    def tearDownClass(cls) -> None:
        cls.db.close()
        cls.temporary.cleanup()

    advance = lambda self, session, pred: _advance(self, session, pred)

    def test_fameff_p1_tolaria_upkeep_timing_removes_banding_and_replays(self) -> None:
        session = self.session(740177)
        land = self.add(session.engine, "Tolaria")
        target = self.add(session.engine, "Generic Bound Body", seat="B", ref="tolaria-target")
        target.counters["banding"] = 1
        target.counters["flying"] = 1
        self.prepare(session)
        self.checkpoint(session)
        self.assertTrue(self.binding(session, land)["strict_capability_ready"])

        # Advance cleanly to A's priority outside upkeep: non-mana ability MUST NOT be offered.
        self.advance(
            session,
            lambda s: s.state.priority_player == "A" and s.state.step != "upkeep",
        )
        main_acts = [
            row for row in self.actions(session)
            if row["id"].startswith(f"activate:{land.ref}:") and not row.get("mana_ability")
        ]
        self.assertEqual(main_acts, [])

        # Advance cleanly to A's priority during an upkeep step: Tolaria CAN activate and remove banding.
        self.advance(
            session,
            lambda s: s.state.priority_player == "A" and s.state.step == "upkeep",
        )
        upkeep_acts = [
            row for row in self.actions(session)
            if row["id"].startswith(f"activate:{land.ref}:") and not row.get("mana_ability")
        ]
        self.assertEqual(len(upkeep_acts), 1)
        result = session.act("pilot:A", {"action_id": upkeep_acts[0]["id"], "targets": [target.ref], "pay": "auto"})
        self.assertTrue(result.ok, result.summary)
        session = self.replay(session, load=True)
        self.assertIsNone(self.resolve(session))
        keywords = {k.casefold() for k in session.engine._combat_keywords(session.state.cards[target.object_id])}
        self.assertNotIn("banding", keywords)
        self.assertIn("flying", keywords)
        # Verify replay consistency after resolution.
        self.replay(session, load=True)


def _advance(test_case, session, predicate):
    for _ in range(120):
        session.engine.pump()
        if predicate(session) and session.packet("pilot:A", full=True)["decision"] is not None:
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
            test_case.fail("Unexpected Tolaria journey decision " + decision.kind)
        result = session.act(principal, command)
        test_case.assertTrue(result.ok, result.summary)
    test_case.fail("Tolaria journey did not reach expected state")


if __name__ == "__main__":
    unittest.main()
