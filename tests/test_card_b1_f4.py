"""Focused tests for Early Card Batch 1 (F4) shared-owner additions."""
from __future__ import annotations

import os
import unittest

from quorune.carddb import CardDatabase
from quorune.compiler.crew_nodes import self_vehicle_animation_template
from quorune.declaration_restrictions import parse_declaration_restriction_line
from quorune.oracle_ir import compile_oracle_card, generated_programs
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.crew_capability_shapes import (
    SELF_VEHICLE_ANIMATION_MECHANIC,
    is_closed_vehicle_animation_program,
    self_vehicle_animation_effect,
    self_vehicle_animation_node_capabilities,
)

PINNED_DB = os.environ.get(
    "QUORUNE_PINNED_CARD_DB",
    r"F:\NullPriority-development\Format-Readiness-20261215\candidate287\catalog\cards.sqlite3",
)


class Batch1F4Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.registry = load_default_capability_registry()
        cls.db = CardDatabase(PINNED_DB)
        cls.addClassCleanup(cls.db.close)

    def test_security_bypass_compiles_exact_and_reuses_attached_evasion(self) -> None:
        canonical = parse_declaration_restriction_line(
            "Enchanted creature can't be blocked as long as it's attacking alone."
        )
        inverted = parse_declaration_restriction_line(
            "As long as enchanted creature is attacking alone, it can't be blocked."
        )
        self.assertTrue(canonical.exact)
        self.assertTrue(inverted.exact)
        self.assertEqual(canonical.template, inverted.template)
        self.assertEqual(inverted.template.template_id, "attached-attacking-alone-evasion-v1")

        # Negative: different combat condition must not match.
        other = parse_declaration_restriction_line(
            "As long as enchanted creature is attacking with another creature, it can't be blocked."
        )
        self.assertFalse(other.exact)

        record = self.db.lookup("Security Bypass")
        ir = compile_oracle_card(record, capability_registry=self.registry)
        self.assertEqual(ir.status, "exact")
        self.assertEqual(ir.faces[0].residuals, ())
        programs = generated_programs(self.db, record, capability_registry=self.registry)
        self.assertEqual(len(programs), 4)
        self.assertEqual(
            [p.provenance.get("template_id") for p in programs],
            [
                "printed-keyword-list-v1",
                "attached-attacking-alone-evasion-v1",
                "continuous-attached-fixed-characteristics-granted-ability-v1",
                "fixed-typed-effect-source-combat-damage-player-trigger-v1",
            ],
        )

    def test_self_vehicle_animation_template_and_capabilities(self) -> None:
        parsed = self_vehicle_animation_template(
            "This Vehicle becomes an artifact creature until end of turn."
        )
        self.assertIsNotNone(parsed)
        template_id, effects, target_schema, mechanics = parsed
        self.assertEqual(template_id, "self-vehicle-animation-v1")
        self.assertEqual(effects, (self_vehicle_animation_effect(),))
        self.assertIsNone(target_schema)
        self.assertIn(SELF_VEHICLE_ANIMATION_MECHANIC, mechanics)

        # Negative phrasings must not match self-Vehicle animation.
        self.assertIsNone(
            self_vehicle_animation_template("Target Vehicle becomes an artifact creature until end of turn.")
        )
        self.assertIsNone(
            self_vehicle_animation_template("This creature becomes an artifact creature until end of turn.")
        )

        # Shape validation rejects unexpected target_schema or altered effects.
        self.assertEqual(
            self_vehicle_animation_node_capabilities(
                effects=effects, target_schema=None, mechanic_ids=mechanics,
            ),
            ("continuous.resolution.fixed_characteristics_until_end_of_turn",),
        )
        self.assertEqual(
            self_vehicle_animation_node_capabilities(
                effects=effects, target_schema={"count": 1}, mechanic_ids=mechanics,
            ),
            (),
        )
        self.assertEqual(
            self_vehicle_animation_node_capabilities(
                effects=({"op": "add_types_until_end_of_turn", "card": "$target.0", "types": ["Artifact", "Creature"]},),
                target_schema=None,
                mechanic_ids=mechanics,
            ),
            (),
        )

    def test_bespoke_battlewagon_compiles_exact_and_closes_program(self) -> None:
        record = self.db.lookup("Bespoke Battlewagon")
        ir = compile_oracle_card(record, capability_registry=self.registry)
        self.assertEqual(ir.status, "exact")
        self.assertEqual(ir.faces[0].residuals, ())
        programs = generated_programs(self.db, record, capability_registry=self.registry)
        self.assertEqual(len(programs), 5)
        self.assertEqual(
            [p.provenance.get("template_id") for p in programs],
            [
                "place-fixed-player-counter-controller-v1",
                "tap-target-creature-v3",
                "draw-controller-v1",
                "self-vehicle-animation-v1",
                "ordinary-crew-activation-v1",
            ],
        )
        animation_program = programs[3]
        self.assertTrue(is_closed_vehicle_animation_program(animation_program))
        self.assertEqual(
            set(animation_program.capability_dependencies),
            {
                "activation.energy.fixed_payment",
                "continuous.resolution.fixed_characteristics_until_end_of_turn",
            },
        )

    def test_global_subtype_attack_prohibition_matches_combat_calligrapher(self) -> None:
        parsed = parse_declaration_restriction_line(
            "Inklings can't attack you or planeswalkers you control."
        )
        self.assertTrue(parsed.exact)
        self.assertEqual(parsed.template.template_id, "global-source-controller-attack-v1")
        self.assertEqual(parsed.template.scope, "global")
        self.assertEqual(parsed.template.option_relation, "source_controller")
        self.assertTrue(parsed.template.includes_planeswalkers)
        self.assertEqual(parsed.template.subject.subtypes_any, ("Inkling",))

        # Generic plural creature subtype works without planeswalkers clause.
        goblins = parse_declaration_restriction_line("Goblins can't attack you.")
        self.assertTrue(goblins.exact)
        self.assertFalse(goblins.template.includes_planeswalkers)
        self.assertEqual(goblins.template.subject.subtypes_any, ("Goblin",))

        # Negative: non-creature-type nouns and extra filters must fail closed.
        for rejected in (
            "Artifacts can't attack you.",
            "Planeswalkers can't attack you.",
            "Potatoes can't attack you.",
            "Inklings with flying can't attack you.",
        ):
            with self.subTest(line=rejected):
                self.assertFalse(parse_declaration_restriction_line(rejected).exact)

        # Combat Calligrapher's static line compiles exact while its attack trigger remains explicit.
        record = self.db.lookup("Combat Calligrapher")
        ir = compile_oracle_card(record, capability_registry=self.registry)
        static_nodes = [n for n in ir.faces[0].nodes if n.kind == "static_ability"]
        self.assertEqual(len(static_nodes), 1)
        self.assertTrue(static_nodes[0].exact)
        self.assertEqual(static_nodes[0].template_id, "global-source-controller-attack-v1")
        self.assertEqual(len(ir.faces[0].residuals), 1)
        self.assertEqual(ir.faces[0].residuals[0].kind, "trigger")

    def test_self_entry_equipment_attachment_pronoun_matches_cloud(self) -> None:
        from quorune.compiler.source_self_effect_templates import normalized_source_result_body

        self.assertEqual(
            normalized_source_result_body("attach up to one target Equipment you control to it."),
            "attach up to one target Equipment you control to this creature.",
        )
        self.assertEqual(
            normalized_source_result_body("Attach target Equipment an opponent controls to him."),
            "Attach target Equipment an opponent controls to this creature.",
        )
        # Negative: must not rewrite new-object or unrelated attach clauses.
        self.assertIsNone(normalized_source_result_body("Attach target Aura you control to it."))
        self.assertIsNone(normalized_source_result_body("Attach it to target creature you control."))

        record = self.db.lookup("Cloud, Ex-SOLDIER")
        ir = compile_oracle_card(record, capability_registry=self.registry)
        etb_node = next(n for n in ir.faces[0].nodes if n.kind == "triggered_ability" and "enters" in n.text)
        self.assertTrue(etb_node.exact)
        self.assertEqual(etb_node.template_id, "fixed-targeted-equipment-attachment-v1")
        self.assertEqual(etb_node.effects[0]["target"], "$source.zone_object")
        self.assertEqual(etb_node.effects[0]["source"], "$target_group.target_0")
        self.assertIn("attachment.action.targeted_equipment", etb_node.capability_dependencies)
        self.assertEqual(len(ir.faces[0].residuals), 1)


if __name__ == "__main__":
    unittest.main()
