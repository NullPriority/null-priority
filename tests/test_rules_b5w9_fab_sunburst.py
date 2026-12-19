from __future__ import annotations

from dataclasses import replace
import json
from pathlib import Path
from unittest.mock import patch
import unittest

from common import DB_PATH, keep_all, load_assets, make_session
from quorune.carddb import CardDatabase, CardRecord
from quorune.modular import ModularSpec
from quorune.oracle_ir import compile_oracle_card, generated_programs
from quorune.rules.capabilities import (
    CapabilityRegistry,
    load_default_capability_registry,
)
from quorune.semantic_runtime.sunburst import SunburstValue


ROOT = Path(__file__).resolve().parents[1]
REGISTRY_PATH = ROOT / "quorune" / "rules" / "capability-registry.json"
FRAGMENT_PATH = ROOT / "scratch" / "B5w9_capabilities.json"


def _record(
    text: str,
    *,
    keywords: tuple[str, ...],
    type_line: str = "Artifact Creature — Artificer",
    suffix: int = 1,
) -> CardRecord:
    return CardRecord(
        oracle_id=f"00000000-0000-4000-8000-b509{suffix:08d}",
        name="B5w9 Fixture",
        mana_cost="{2}",
        mana_value=2.0,
        type_line=type_line,
        oracle_text=text,
        power="2",
        toughness="2",
        loyalty=None,
        defense=None,
        colors=(),
        color_identity=(),
        keywords=keywords,
        produced_mana=(),
        layout="normal",
        released_at="2026-01-01",
        legalities={"commander": "legal"},
        faces=(),
        raw={},
    )


def _overlay_registry(*, mutate_id: str | None = None) -> CapabilityRegistry:
    base = json.loads(REGISTRY_PATH.read_text(encoding="utf-8"))
    fragment = json.loads(FRAGMENT_PATH.read_text(encoding="utf-8"))
    base["capabilities"] = list(base["capabilities"]) + list(fragment["capabilities"])
    if mutate_id is not None:
        target = next(c for c in base["capabilities"] if c["id"] == mutate_id)
        target["status"] = "blocked"
        target["blockers"] = ["b5w9 test mutation"]
    return CapabilityRegistry(base)


class MultiFabricateCompilerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db = CardDatabase(DB_PATH)
        cls.capabilities = load_default_capability_registry()

    @classmethod
    def tearDownClass(cls):
        cls.db.close()

    def test_multiple_fabricate_instances_compile_independently_with_exact_spans(self):
        text = "Fabricate 1, fabricate 2"
        record = _record(text, keywords=("Fabricate",), suffix=1)
        ir = compile_oracle_card(
            record,
            capability_registry=self.capabilities,
            capability_profile="commander_review",
        )
        self.assertEqual("exact", ir.status)
        self.assertEqual((), ir.material_residuals)
        nodes = [node for face in ir.faces for node in face.nodes]
        self.assertEqual(2, len(nodes))
        self.assertEqual(
            [
                ("front:n1:fabricate:1", "Fabricate 1", 1),
                ("front:n1:fabricate:2", "fabricate 2", 2),
            ],
            [
                (
                    node.node_id,
                    text[node.span.start : node.span.end],
                    node.effects[0]["amount"],
                )
                for node in nodes
            ],
        )
        for node in nodes:
            self.assertTrue(node.exact)
            self.assertEqual("triggered_ability", node.kind)
            self.assertEqual("permanent.enter.self", node.event)
            self.assertEqual("fabricate-enter-choice-v1", node.template_id)
            self.assertEqual(("counter.producer.fabricate",), node.capability_dependencies)

        programs = generated_programs(
            self.db,
            record,
            trust_level="trusted",
            capability_registry=self.capabilities,
            capability_profile="commander_review",
        )
        self.assertEqual(2, len(programs))
        self.assertEqual(2, len({p.key for p in programs}))
        self.assertTrue(all(p.trust_level == "trusted" for p in programs))
        self.assertTrue(all(p.capability_closure["trusted"] for p in programs))
        self.assertEqual([1, 2], [p.effects[0]["amount"] for p in programs])

    def test_flying_plus_multiple_fabricate_instances_compile_exact(self):
        text = "Flying, fabricate 1, fabricate 2"
        record = _record(text, keywords=("Flying", "Fabricate"), suffix=2)
        ir = compile_oracle_card(
            record,
            capability_registry=self.capabilities,
            capability_profile="commander_review",
        )
        self.assertEqual("exact", ir.status)
        self.assertEqual((), ir.material_residuals)
        nodes = [node for face in ir.faces for node in face.nodes]
        fab_nodes = [n for n in nodes if n.template_id == "fabricate-enter-choice-v1"]
        self.assertEqual(2, len(fab_nodes))
        self.assertEqual(
            ["fabricate 1", "fabricate 2"],
            [text[n.span.start : n.span.end] for n in fab_nodes],
        )
        self.assertEqual([1, 2], [n.effects[0]["amount"] for n in fab_nodes])
        self.assertEqual(1, len([n for n in nodes if n.mechanics == ("flying",)]))

    def test_mixed_valid_and_invalid_fabricate_fails_closed_on_invalid_instance(self):
        text = "Fabricate 1, fabricate X"
        record = _record(text, keywords=("Fabricate",), suffix=3)
        ir = compile_oracle_card(
            record,
            capability_registry=self.capabilities,
            capability_profile="commander_review",
        )
        self.assertNotEqual("exact", ir.status)
        self.assertTrue(
            any(
                "mechanic:fabricate-unsupported-wording" in blocker
                for residual in ir.material_residuals
                for blocker in residual.blockers
            )
        )
        nodes = [node for face in ir.faces for node in face.nodes]
        exact_fabs = [n for n in nodes if n.template_id == "fabricate-enter-choice-v1"]
        self.assertEqual(1, len(exact_fabs))
        self.assertEqual(1, exact_fabs[0].effects[0]["amount"])


class MultiFabricateRuntimeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db, cls.mishra, cls.zimone = load_assets()
        cls.capabilities = load_default_capability_registry()

    @classmethod
    def tearDownClass(cls):
        cls.db.close()

    def test_multiple_fabricate_triggers_stack_and_resolve_independently(self):
        session = make_session(
            self.db,
            self.mishra,
            self.zimone,
            players=2,
            seed=70212399,
            auto_pass_empty=False,
        )
        keep_all(session)
        engine = session.engine
        engine.permissions.invalidate_current()
        engine.state.pending_decision = None
        engine.state.priority_player = None
        engine.state.priority_passes = []

        apprentice = next(
            card
            for card in engine.state.cards.values()
            if card.owner == "A" and card.printed_name == "Marionette Apprentice"
        )
        real_record = self.db.lookup("Marionette Apprentice")
        for program in tuple(engine.semantics.programs_for_oracle(real_record.oracle_id)):
            engine.semantics.remove(program.key)

        dual_record = replace(
            _record("Fabricate 1, fabricate 2", keywords=("Fabricate",), suffix=99),
            oracle_id=real_record.oracle_id,
            name=real_record.name,
        )
        programs = generated_programs(
            self.db,
            dual_record,
            trust_level="trusted",
            capability_registry=self.capabilities,
            capability_profile="commander_review",
        )
        self.assertEqual(2, len(programs))
        for program in programs:
            engine.semantics.put(program)
        prog_keys = {p.key for p in programs}
        real_trusted = engine.semantic_program_is_current_trusted

        def _dual_fixture_trusted(program):
            if program.key in prog_keys:
                return True
            return real_trusted(program)

        with patch.object(
            engine,
            "semantic_program_is_current_trusted",
            side_effect=_dual_fixture_trusted,
        ):
            engine.move_card(
                apprentice.object_id,
                "battlefield",
                controller="A",
                semantic_events=True,
            )
            self.assertTrue(engine._stabilize())
            # Two simultaneous Fabricate triggers create one APNAP batch so the
            # controller orders them independently onto the stack (CR 702.123b).
            self.assertEqual(1, len(engine.state.pending_trigger_batches))
            batch = engine.state.pending_trigger_batches[0]
            self.assertEqual(2, len(batch.items))
            self.assertEqual(
                prog_keys,
                {item.source_ability_id for item in batch.items},
            )
            # Order them onto the stack using the pending trigger.order decision.
            decision = engine.state.pending_decision
            self.assertIsNotNone(decision)
            self.assertEqual("trigger.order", decision.kind)
            self.assertEqual(["pilot:A"], session.pending_principals())
            refs = [
                value["id"]
                for value in decision.payload_by_actor["A"]["triggers"]
            ]
            order_result = session.act(
                "pilot:A",
                {"action_id": "order", "triggers": refs},
            )
            self.assertTrue(order_result.ok, order_result.summary)
            keys = [item.semantic_key for item in engine.state.stack]
            self.assertEqual(2, len(keys))
            self.assertEqual(prog_keys, set(keys))

            # Resolve first trigger choosing counter, second choosing token.
            amounts_by_key = {p.key: p.effects[0]["amount"] for p in programs}
            first_amount = amounts_by_key[engine.state.stack[-1].semantic_key]
            second_amount = amounts_by_key[engine.state.stack[0].semantic_key]

            for choice in ("counter", "token"):
                engine.permissions.invalidate_current()
                engine.state.pending_decision = None
                engine.state.priority_player = None
                engine._prepare_stack_resolution()
                result = session.act(
                    "pilot:A",
                    {
                        "action_id": "choose",
                        "choice": choice,
                        "plan": "DEVELOP_BOARD",
                        "reason": f"Resolve Fabricate trigger with {choice}.",
                    },
                )
                self.assertTrue(result.ok, result.summary)

            self.assertEqual(first_amount, apprentice.counters.get("+1/+1", 0))
            servos = [
                card
                for card in engine.state.cards.values()
                if card.zone == "battlefield"
                and card.controller == "A"
                and card.is_token
                and "Servo" in card.printed_name
            ]
            self.assertEqual(second_amount, len(servos))


class ModularSunburstOverlayTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db = CardDatabase(DB_PATH)
        cls.overlay = _overlay_registry()

    @classmethod
    def tearDownClass(cls):
        cls.db.close()

    def test_modular_sunburst_compiles_exact_with_overlay_registry(self):
        spec = ModularSpec(SunburstValue())
        for suffix, text in enumerate(("Modular—Sunburst", "Modular — Sunburst"), start=20):
            with self.subTest(text=text):
                record = _record(
                    text,
                    keywords=("Modular",),
                    type_line="Artifact",
                    suffix=suffix,
                )
                ir = compile_oracle_card(
                    record,
                    capability_registry=self.overlay,
                    capability_profile="commander_review",
                )
                # An in-memory CapabilityRegistry overlay has no verified
                # evidence index on disk; assert that is the ONLY residual
                # blocker until the coordinator registers the fragment.
                blockers = tuple(
                    b
                    for residual in ir.material_residuals
                    for b in residual.blockers
                )
                self.assertEqual({"capability:evidence_index:unverified"}, set(blockers))
                nodes = [node for face in ir.faces for node in face.nodes]
                entries = [n for n in nodes if n.event == "zone.change"]
                departures = [n for n in nodes if n.template_id == "modular-lki-counter-transfer-v1"]
                self.assertEqual(1, len(entries))
                self.assertEqual(1, len(departures))
                self.assertTrue(entries[0].lowerable)
                self.assertTrue(departures[0].lowerable)
                self.assertEqual((spec.entry_handler_descriptor(),), entries[0].handlers)
                self.assertIn("counter.producer.modular_sunburst", entries[0].capability_dependencies)

                programs = generated_programs(
                    self.db,
                    record,
                    trust_level="provisional",
                    capability_registry=self.overlay,
                    capability_profile="commander_review",
                )
                self.assertEqual(2, len(programs))
                entry_program = next(
                    p for p in programs if p.provenance.get("template_id") == "modular-sunburst-entry-counter-v1"
                )
                SunburstValue.validate_entry_program(entry_program)

    def test_mixed_fixed_and_modular_sunburst_compile_independently(self):
        text = "Modular 1, modular—sunburst"
        record = _record(
            text,
            keywords=("Modular",),
            type_line="Artifact Creature — Construct",
            suffix=25,
        )
        ir = compile_oracle_card(
            record,
            capability_registry=self.overlay,
            capability_profile="commander_review",
        )
        blockers = tuple(
            b
            for residual in ir.material_residuals
            for b in residual.blockers
        )
        self.assertEqual({"capability:evidence_index:unverified"}, set(blockers))
        nodes = [node for face in ir.faces for node in face.nodes]
        self.assertEqual(4, len(nodes))
        templates = {n.template_id for n in nodes}
        self.assertIn("modular-sunburst-entry-counter-v1", templates)
        self.assertIn("modular-lki-counter-transfer-v1", templates)

    def test_modular_sunburst_dependency_mutation_fails_closed(self):
        record = _record(
            "Modular—Sunburst",
            keywords=("Modular",),
            type_line="Artifact Creature — Construct",
            suffix=30,
        )
        for dep in (
            "counter.producer.modular_sunburst",
            "counter.producer.modular",
            "counter.producer.sunburst",
            "counter.placement.quantity_replacement",
        ):
            with self.subTest(dep=dep):
                mutated = _overlay_registry(mutate_id=dep)
                ir = compile_oracle_card(
                    record,
                    capability_registry=mutated,
                    capability_profile="commander_review",
                )
                self.assertNotEqual("exact", ir.status)
                self.assertTrue(
                    any(
                        dep in blocker
                        for residual in ir.material_residuals
                        for blocker in residual.blockers
                    )
                )


if __name__ == "__main__":
    unittest.main()
