"""Focused tests for Batch 8 Wave 3 zero-new-capability exact card unlocks."""
from __future__ import annotations

from dataclasses import replace
import os
import unittest

from quorune.attachment_references import AttachmentReferenceKind
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase
from quorune.compiler.fixed_attachment_templates import fixed_source_attachment_effect_template
from quorune.compiler.fixed_effect_clause_sequences import _source_counter_and_source_action_clauses
from quorune.compiler.fixed_owner_zone_move_templates import _source_or_attachment_owner_move
from quorune.oracle_ir import compile_oracle_card, generated_programs
from quorune.rules.capabilities import load_default_capability_registry

PINNED_DB = os.environ.get(
    "QUORUNE_PINNED_CARD_DB",
    r"F:\NullPriority-development\Format-Readiness-20261215\candidate287\catalog\cards.sqlite3",
)


class Batch8Wave3CardTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.registry = load_default_capability_registry()
        cls.db = CardDatabase(PINNED_DB)
        cls.addClassCleanup(cls.db.close)

    def _compile_and_bind_strict(self, name: str, expected_programs: int):
        record = self.db.lookup(name, fuzzy=False)
        ir = compile_oracle_card(
            record, capability_registry=self.registry, capability_profile="commander_review",
        )
        self.assertEqual(ir.status, "exact", f"{name}: {[r.text for f in ir.faces for r in f.residuals]}")
        for face in ir.faces:
            self.assertEqual(face.residuals, ())
        programs = generated_programs(
            self.db, record, capability_registry=self.registry, capability_profile="commander_review",
        )
        self.assertEqual(len(programs), expected_programs)
        for prog in programs:
            bound = bind_semantic_program_runtime(
                prog, capability_registry=self.registry, profile="commander_review",
            )
            self.assertTrue(bound["strict"], f"{name}: {bound}")
            self.assertEqual(bound["blockers"], [])
        return record, ir, programs

    def test_b8_w3_felidar_umbra_controlled_aura_attach(self) -> None:
        record, _ir, programs = self._compile_and_bind_strict("Felidar Umbra", 4)
        attach = next(p for p in programs if p.provenance.get("template_id") == "fixed-source-aura-attach-v1")
        self.assertEqual(attach.effects[0]["op"], "attach")
        self.assertEqual(attach.effects[0]["attachment_kind"], "aura")
        self.assertEqual(attach.target_schema["controller"], "you")
        self.assertEqual(attach.target_schema["creature"], True)
        self.assertIn("attachment.action.fixed_source", attach.capability_dependencies)
        self.assertIn("target.revalidate_resolution", attach.capability_dependencies)

        # Fail-closed: non-ENCHANTED attachment relation or opponent controller must not match.
        self.assertIsNone(
            fixed_source_attachment_effect_template(
                "Attach this Aura to target creature you control.",
                source_attachment_relation=AttachmentReferenceKind.EQUIPPED,
            )
        )
        self.assertIsNone(
            fixed_source_attachment_effect_template(
                "Attach this Aura to target creature you control.",
                source_attachment_relation=None,
            )
        )
        self.assertIsNone(
            fixed_source_attachment_effect_template(
                "Attach this Aura to target creature an opponent controls.",
                source_attachment_relation=AttachmentReferenceKind.ENCHANTED,
            )
        )
        # Negative compiler mutation.
        mut = replace(record, oracle_text=record.oracle_text.replace("you control", "an opponent controls"))
        self.assertNotEqual(
            compile_oracle_card(mut, capability_registry=self.registry, capability_profile="commander_review").status,
            "exact",
        )

    def test_b8_w3_watery_grasp_enchanted_owner_shuffle(self) -> None:
        record, _ir, programs = self._compile_and_bind_strict("Watery Grasp", 3)
        shuffle = programs[2]
        self.assertEqual([e["op"] for e in shuffle.effects], ["shuffle_into_library"])
        self.assertEqual(
            shuffle.effects[0]["card"],
            {
                "kind": "source_attachment",
                "relation": "enchanted_object",
                "required_card_type": "creature",
                "schema_version": 1,
            },
        )
        self.assertIn("attachment.reference.current_or_lki", shuffle.capability_dependencies)
        self.assertIn("cost.waterbend.fixed", shuffle.capability_dependencies)
        self.assertIn("zone.single_owner_move.fixed_destination", shuffle.capability_dependencies)

        # Fail-closed: requires ENCHANTED attachment relation and exact verb.
        self.assertIsNone(
            _source_or_attachment_owner_move(
                "Enchanted creature's owner shuffles it into their library.",
                card_name="Watery Grasp",
                source_is_permanent=True,
                source_attachment_relation=AttachmentReferenceKind.EQUIPPED,
            )
        )
        self.assertIsNone(
            _source_or_attachment_owner_move(
                "Enchanted creature's owner puts it on the bottom of their library.",
                card_name="Watery Grasp",
                source_is_permanent=True,
                source_attachment_relation=AttachmentReferenceKind.ENCHANTED,
            )
        )
        # Negative compiler mutation.
        mut = replace(
            record,
            oracle_text=record.oracle_text.replace("shuffles it into their library", "puts it on the bottom of their library"),
        )
        self.assertNotEqual(
            compile_oracle_card(mut, capability_registry=self.registry, capability_profile="commander_review").status,
            "exact",
        )

    def test_b8_w3_extremis_elite_counter_then_damage(self) -> None:
        record, _ir, programs = self._compile_and_bind_strict("Extremis Elite", 1)
        prog = programs[0]
        self.assertEqual(prog.provenance.get("template_id"), "fixed-effect-clause-sequence-v1")
        self.assertEqual([e["op"] for e in prog.effects], ["place_counters", "damage"])
        self.assertEqual(prog.effects[0]["amount"], 2)
        self.assertEqual(prog.effects[1]["amount"], 1)
        self.assertEqual(prog.effects[1]["target"], "$target.0")
        self.assertIn("counter.producer.fixed_effect", prog.capability_dependencies)
        self.assertIn("damage.result.multitype_permanent", prog.capability_dependencies)
        self.assertIn("activation.power_up.entered_turn_cost", prog.capability_dependencies)

        # Fail-closed: wrong card reference or unowned action verb rejected.
        self.assertIsNone(
            _source_counter_and_source_action_clauses(
                "Put two +1/+1 counters on Other Creature. It deals 1 damage to any target.",
                lambda t: (None, (), None, ()),
                "Extremis Elite",
            )
        )
        self.assertIsNone(
            _source_counter_and_source_action_clauses(
                "Put two +1/+1 counters on this creature. It exiles target creature.",
                lambda t: (None, (), None, ()),
                "Extremis Elite",
            )
        )
        # Negative compiler mutation.
        mut = replace(record, oracle_text=record.oracle_text.replace("It deals 1 damage to any target", "It exiles target creature"))
        self.assertNotEqual(
            compile_oracle_card(mut, capability_registry=self.registry, capability_profile="commander_review").status,
            "exact",
        )

    def test_b8_w3_abomination_terrifying_titan_counter_then_fight(self) -> None:
        record, _ir, programs = self._compile_and_bind_strict("Abomination, Terrifying Titan", 2)
        power_up = programs[1]
        self.assertEqual(power_up.provenance.get("template_id"), "fixed-effect-clause-sequence-v1")
        self.assertEqual([e["op"] for e in power_up.effects], ["place_counters", "creature_power_damage"])
        self.assertEqual(power_up.effects[0]["amount"], 1)
        self.assertEqual(power_up.effects[1]["kind"], "fight")
        self.assertIn("counter.producer.fixed_effect", power_up.capability_dependencies)
        self.assertIn("damage.creature_power.fixed_interaction", power_up.capability_dependencies)
        self.assertIn("activation.power_up.entered_turn_cost", power_up.capability_dependencies)

        # Fail-closed: mismatched source name does not normalize pronoun back-reference.
        self.assertIsNone(
            _source_counter_and_source_action_clauses(
                "Put a +1/+1 counter on Abomination. He fights up to one target creature an opponent controls.",
                lambda t: (None, (), None, ()),
                "Other Legend, Test",
            )
        )
        # Negative compiler mutation.
        mut = replace(record, oracle_text=record.oracle_text.replace("He fights up to one target creature", "He destroys up to one target creature"))
        self.assertNotEqual(
            compile_oracle_card(mut, capability_registry=self.registry, capability_profile="commander_review").status,
            "exact",
        )


if __name__ == "__main__":
    unittest.main()
