"""Focused compiler, guard, behavioral, and replay tests for Batch 10 Wave 9 (Blastfire Bolt, Turn to Slag, Domri, City Smasher)."""

from __future__ import annotations

import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.affected_permanents import AffectedPermanentSetError
from quorune.attachment_destruction_model import (
    AttachedDestructionScope,
    AttachmentDestructionSetSpec,
    current_attachment_destruction_rows,
    select_attachment_destruction_rows,
)
from quorune.attachments import attach_objects
from quorune.card_programs.adapters import compile_best_available_card_program
from quorune.card_programs.binding import bind_card_program_runtime
from quorune.carddb import CardDatabase
from quorune.compiler.destruction_followup_templates import _damage_target_creature_destroy_equipment
from quorune.continuous_effect_state import ResolutionEffectSource
from quorune.deck import DeckDefinition, DeckEntry
from quorune import destruction
from quorune.effect_runtime.captured_draw_keyword_grant import apply_captured_draw_keyword_grant
from quorune.errors import GameRuleError
from quorune.model import StackItem
from quorune.object_query import ObjectQueryResult, object_query_result
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.captured_counter_keyword_grant import (
    CAPTURED_COUNTER_KEYWORD_GRANT_FIELD,
    CAPTURED_COUNTER_TRAMPLE_VERSION,
    captured_counter_keyword_instruction,
    decode_captured_counter_keyword_instruction,
)
from quorune.rules.captured_draw_keyword_grant import retained_keyword_grant_effect
from quorune.semantic_choices.captured_draw_keyword_grant import CapturedCounterKeywordGrantHandler
from quorune.semantics import SemanticRegistry
from scripts.build_test_database import build_fixture_database

PINNED_DB = r"F:\NullPriority-development\Format-Readiness-20261215\candidate287\catalog\cards.sqlite3"
WAVE9_CARDS = ("Blastfire Bolt", "Turn to Slag", "Domri, City Smasher")


def _row(ref: str, *, types=("creature",), subtypes=(), attached=None, seat="A"):
    return ObjectQueryResult(
        object_id=f"object:{ref}",
        logical_object_id=f"logical:{ref}",
        ref=ref,
        printed_name=f"Synthetic {ref}",
        owner=seat,
        controller=seat,
        zone="battlefield",
        types=types,
        subtypes=subtypes,
        attached_to_ref=attached,
        phased_out=False,
    )


class Batch10Wave9Tests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "b10-w9.sqlite3"
        build_fixture_database([
            ROOT / "tests/fixtures/bound-effect-program-cards.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.pinned_db = CardDatabase(PINNED_DB)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Bound", [
            DeckEntry("Generic Bound Commander", 1),
            DeckEntry("Generic Bound Body", 29),
            DeckEntry("Generic Bound Plains", 30),
        ], ["Generic Bound Commander"])

    @classmethod
    def tearDownClass(cls):
        cls.pinned_db.close()
        cls.db.close()
        cls.temporary.cleanup()

    def test_b10w9_cards_compile_exact_and_bind_strictly(self):
        for name in WAVE9_CARDS:
            with self.subTest(card=name):
                record = self.pinned_db.lookup(name, fuzzy=False)
                ir = compile_oracle_card(
                    record, capability_registry=self.registry, capability_profile="commander_review",
                )
                self.assertEqual("exact", ir.status, (name, ir.material_residuals))
                self.assertEqual((), ir.material_residuals, name)
                program = compile_best_available_card_program(
                    self.pinned_db, record,
                    semantic_registry=SemanticRegistry(),
                    capability_registry=self.registry,
                    capability_profile="commander_review",
                )
                self.assertEqual("capability_closed", program.trust_closure.get("trust_basis"), name)
                self.assertEqual([], program.trust_closure.get("blockers"), name)
                bound = bind_card_program_runtime(
                    program, capability_registry=self.registry, profile="commander_review",
                )
                self.assertEqual([], bound.get("blockers"), name)

    def test_b10w9_equipment_destruction_scope_and_guard_fail_closed(self):
        spec = AttachmentDestructionSetSpec(AttachedDestructionScope.EQUIPMENT_ON_CREATURE, "$target.0")
        self.assertEqual(spec, AttachmentDestructionSetSpec.from_dict(json.loads(json.dumps(spec.to_dict()))))
        with self.assertRaises(AffectedPermanentSetError):
            AttachmentDestructionSetSpec(AttachedDestructionScope.EQUIPMENT_ON_CREATURE)
        rows = (
            _row("body", seat="B"),
            _row("other", seat="B"),
            _row("sword", types=("artifact",), subtypes=("equipment",), attached="body", seat="C"),
            _row("aura", types=("enchantment",), subtypes=("aura",), attached="body", seat="D"),
            _row("fort", types=("artifact",), subtypes=("fortification",), attached="body", seat="B"),
            _row("loose", types=("artifact",), subtypes=("equipment",), seat="C"),
            _row("other_sword", types=("artifact",), subtypes=("equipment",), attached="other", seat="B"),
        )
        selected = select_attachment_destruction_rows(
            rows,
            AttachmentDestructionSetSpec(AttachedDestructionScope.EQUIPMENT_ON_CREATURE, "body"),
            actor="A",
        )
        self.assertEqual(("sword",), tuple(r.ref for r in selected))
        with self.assertRaises(AffectedPermanentSetError):
            select_attachment_destruction_rows(
                rows[1:],
                AttachmentDestructionSetSpec(AttachedDestructionScope.EQUIPMENT_ON_CREATURE, "body"),
                actor="A",
            )
        # Wrong source name must fail closed.
        self.assertIsNone(_damage_target_creature_destroy_equipment(
            "Other Spell deals 5 damage to target creature. Destroy all Equipment attached to that creature.",
            compile_literal=lambda _s: (None, (), None, ()),
            source_name="Blastfire Bolt",
        ))

    def test_b10w9_blastfire_bolt_damages_and_destroys_attached_equipment_with_replay(self):
        game = self.session(20261091)
        engine = game.engine
        body = self.add(engine, "Generic Bound Body", seat="B", zone="battlefield", ref="BODY")
        sword = self.add(engine, "Generic Bound Body", seat="B", zone="battlefield", ref="SWORD")
        aura = self.add(engine, "Generic Bound Body", seat="B", zone="battlefield", ref="AURA")
        attach_objects(engine.state.cards, sword, body, source_timestamp=engine._next_zone_timestamp(), players=engine.state.players)
        attach_objects(engine.state.cards, aura, body, source_timestamp=engine._next_zone_timestamp(), players=engine.state.players)

        orig_effective = engine._effective_card_data

        def patched_effective(card, *args, **kwargs):
            data = orig_effective(card, *args, **kwargs)
            if card.object_id == sword.object_id:
                return {**data, "type_line": "Artifact — Equipment"}
            if card.object_id == aura.object_id:
                return {**data, "type_line": "Enchantment — Aura"}
            return data

        engine._effective_card_data = patched_effective
        try:
            record = self.pinned_db.lookup("Blastfire Bolt", fuzzy=False)
            ir = compile_oracle_card(record, capability_registry=self.registry, capability_profile="commander_review")
            effects = ir.faces[0].nodes[0].effects
            self.assertEqual(2, len(effects))
            self.assertEqual("damage", effects[0]["op"])
            self.assertEqual(5, effects[0]["amount"])
            self.assertEqual("destroy_all", effects[1]["op"])
            body.marked_damage += effects[0]["amount"]
            raw_set = {**effects[1]["set"], "target_ref": body.ref}
            spec = AttachmentDestructionSetSpec.from_dict(raw_set)
            rows = tuple(
                object_query_result(
                    card,
                    engine._effective_card_data(card),
                    type_parts=engine._type_parts(str(engine._effective_card_data(card).get("type_line") or "")),
                    known_to_actor=True,
                    attached_to_ref=None,
                )
                for card in (body, sword, aura)
            )
            projected = current_attachment_destruction_rows(engine, rows)
            chosen = select_attachment_destruction_rows(projected, spec, actor="A")
            self.assertEqual(("SWORD",), tuple(r.ref for r in chosen))
            destruction.destroy_permanent_refs(
                engine, tuple(r.ref for r in chosen), actor="A", reason="Blastfire Bolt",
            )
        finally:
            engine._effective_card_data = orig_effective

        self.assertEqual(5, body.marked_damage)
        self.assertEqual("graveyard", sword.zone)
        self.assertEqual("battlefield", aura.zone)
        self.assertEqual("battlefield", body.zone)

        self.checkpoint(game)
        expected = authoritative_state_hash(engine.state)
        replayed = self.replay(game, load=True)
        self.assertEqual(expected, authoritative_state_hash(replayed.state))

    def test_b10w9_domri_city_smasher_captured_counter_trample_and_fail_closed(self):
        instruction = captured_counter_keyword_instruction(version=CAPTURED_COUNTER_TRAMPLE_VERSION)
        self.assertEqual(5, instruction["schema_version"])
        decoded = decode_captured_counter_keyword_instruction(instruction)
        self.assertEqual(("creature",), decoded.types_all)

        # Tampered instruction must fail closed.
        with self.assertRaises(ValueError):
            decode_captured_counter_keyword_instruction({**instruction, "player": "B"})
        with self.assertRaises(ValueError):
            decode_captured_counter_keyword_instruction({**instruction, "schema_version": 99})

        game = self.session(20261092)
        engine = game.engine
        c1 = self.add(engine, "Generic Bound Body", seat="A", zone="battlefield", ref="C1")
        c2 = self.add(engine, "Generic Bound Body", seat="B", zone="battlefield", ref="C2")
        domri = self.add(engine, "Generic Bound Body", seat="A", zone="battlefield", ref="DOMRI")

        query_view = SimpleNamespace(
            active_seats=("A", "B"),
            objects=lambda *, zones, controller: (
                ObjectQueryResult(
                    object_id=c1.object_id, logical_object_id=c1.logical_object_id, ref=c1.ref,
                    printed_name="Generic Bound Body", owner="A", controller="A", zone="battlefield",
                    types=("creature",), subtypes=(), attached_to_ref=None, phased_out=False,
                ),
            ) if controller == "A" else (),
        )
        ctx = SimpleNamespace(
            actor="A",
            stack_controller="A",
            stack_label="Domri, City Smasher",
            source_ref=domri.ref,
            query=query_view,
        )
        prep = CapturedCounterKeywordGrantHandler().prepare(
            captured_counter_keyword_instruction(player="A", version=CAPTURED_COUNTER_TRAMPLE_VERSION), ctx,
        )
        self.assertEqual(1, len(prep.preparation_intents))
        self.assertEqual(3, prep.preparation_intents[0].amount)
        self.assertEqual("+1/+1", prep.preparation_intents[0].counter_name)
        self.assertEqual(("C1",), prep.preparation_intents[0].object_refs)
        self.assertEqual(1, len(prep.auto_continue.prepend_effects))
        grant_effect = dict(prep.auto_continue.prepend_effects[0])
        self.assertEqual(5, grant_effect[CAPTURED_COUNTER_KEYWORD_GRANT_FIELD]["schema_version"])

        # Applying grant requires an activated_ability stack item; spell kind fails closed.
        bad_item = StackItem(
            stack_id="stack-bad", ref="STACK-BAD", kind="spell", controller="A",
            label="Domri", source_object_id=domri.object_id,
            context={"currently_resolving": True},
        )
        engine.state.stack.append(bad_item)
        with self.assertRaises(GameRuleError):
            apply_captured_draw_keyword_grant(
                engine,
                {**grant_effect, "_runtime_source": ResolutionEffectSource(
                    stack_ref=bad_item.ref, object_id=domri.object_id,
                    logical_object_id=domri.logical_object_id, card_ref=domri.ref,
                ).to_dict()},
                actor="A", reason="Domri, City Smasher",
            )
        engine.state.stack.remove(bad_item)

        good_item = StackItem(
            stack_id="stack-domri", ref="STACK-DOMRI", kind="activated_ability", controller="A",
            label="Domri, City Smasher", source_object_id=domri.object_id,
            context={"currently_resolving": True},
        )
        engine.state.stack.append(good_item)
        apply_captured_draw_keyword_grant(
            engine,
            {**grant_effect, "_runtime_source": ResolutionEffectSource(
                stack_ref=good_item.ref, object_id=domri.object_id,
                logical_object_id=domri.logical_object_id, card_ref=domri.ref,
            ).to_dict()},
            actor="A", reason="Domri, City Smasher",
        )
        engine.state.stack.remove(good_item)

        self.assertIn("Trample", engine._effective_card_data(c1)["keywords"])
        self.assertNotIn("Trample", engine._effective_card_data(c2)["keywords"])
        self.assertNotIn("Flying", engine._effective_card_data(c1)["keywords"])
        self.assertEqual(1, len(engine.state.continuous_effects))
        self.assertIsNone(engine.state.continuous_effects[0].expires_on_next_turn_of)
