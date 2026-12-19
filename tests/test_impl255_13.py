"""CR 721.2a–b. Closed public pricing must distinguish dormant alternatives."""

import unittest

from common import ROOT
from quorune.cast_cost_modifiers import PublicCastCostModifierV2Spec
from quorune.compiler.cast_cost_modifier_templates import static_fixed_spell_cost_reduction_handler
from quorune.rules.public_value_costs import public_value_cost_dependencies
from quorune.semantic_runtime.cast_costs import FixedSpellCostReductionHandler


class OmenQualificationTests(unittest.TestCase):
    def test_versioned_discount_requires_its_own_capability_and_exact_noun(self):
        for noun, version, key in (("Omen", 5, "omen_permanent"), ("Adventure", 3, "adventure_permanent")):
            with self.subTest(noun=noun):
                text = f"Permanent spells you cast that have an {noun} cost {{1}} less to cast."
                _, descriptor, dependencies = static_fixed_spell_cost_reduction_handler(text)
                self.assertEqual(3, descriptor["schema_version"])
                raw = descriptor["modifier"]
                self.assertEqual(version, raw["schema_version"])
                self.assertEqual(key, raw["spell_qualification"])
                capability = "casting.cost.modifier." + key
                self.assertIn(capability, dependencies)
                self.assertEqual((capability,), public_value_cost_dependencies(descriptor))
                spec = FixedSpellCostReductionHandler().validate(descriptor)
                self.assertEqual(raw, spec.to_dict())
                self.assertEqual(1, spec.generic_reduction)
                self.assertEqual(("artifact", "battle", "creature", "enchantment", "planeswalker"),
                                 spec.predicates_any[0].types_any)

    def test_unregistered_omen_modifier_stays_out_of_strict_admission(self):
        from quorune.rules.capabilities import load_default_capability_registry

        _, descriptor, dependencies = static_fixed_spell_cost_reduction_handler(
            "Permanent spells you cast that have an Omen cost {1} less to cast."
        )
        registry = load_default_capability_registry()
        for profile in ("traditional", "commander_review"):
            for required in (dependencies, public_value_cost_dependencies((descriptor,))):
                with self.subTest(profile=profile, required=required):
                    closure = registry.closure(required, profile=profile)
                    self.assertFalse(closure.trusted)
                    self.assertIn("missing:casting.cost.modifier.omen_permanent", closure.blockers)

    def test_altered_qualification_or_legacy_version_cannot_borrow_authority(self):
        _, descriptor, _ = static_fixed_spell_cost_reduction_handler(
            "Permanent spells you cast that have an Omen cost {1} less to cast."
        )
        raw = descriptor["modifier"]
        for mutation in (
            {"schema_version": True}, {"schema_version": 3}, {"schema_version": 4},
            {"schema_version": 6}, {"spell_qualification": "adventure_permanent"},
            {"spell_qualification": None}, {"spell_qualification": "omen"},
            {"mana_adjustment": {"GENERIC": -2}}, {"minimum_spell_power": 0},
            {"minimum_mana_value": 1}, {"predicates_any": []},
            {"affected_controller": "all_players"}, {"cast_origin_zones": ["hand"]},
        ):
            changed = {**raw, **mutation}
            with self.subTest(mutation=mutation):
                with self.assertRaises(ValueError):
                    PublicCastCostModifierV2Spec.from_dict(changed)
                with self.assertRaises(ValueError):
                    public_value_cost_dependencies({"modifier": changed})
        with self.assertRaises(ValueError):
            PublicCastCostModifierV2Spec.from_dict({k: v for k, v in raw.items() if k != "spell_qualification"})
