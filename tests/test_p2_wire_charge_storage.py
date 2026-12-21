"""Compiler-wiring and Scryfall-ruling tests for the P2 ``p2-charge-ctr`` family."""

from __future__ import annotations
from quorune.rules.capabilities import read_capability_registry_document

import json
import os
from pathlib import Path
import unittest

from quorune.carddb import CardDatabase
from quorune.compiler.p2_face_registry import discover_p2_face_handlers
# Constants migrated from retired quorune.compiler.p2_wire_charge_storage to p2_wire_specs/sb_3.json.
ASHAD_CASUALTY_CAPABILITY = 'static.spell_grant.first_nonlegendary_artifact_casualty_2'
ASHAD_CASUALTY_DEPENDENCIES = ('static.spell_grant.first_nonlegendary_artifact_casualty_2', 'casting.additional_cost.casualty_fixed', 'trigger.event.normalized_spell_cast', 'trigger.placement.apnap')
ASHAD_NAME = 'Ashad, the Lone Cyberman'
ELENA_ETB_CAPABILITY = 'trigger.etb.return_non_assassin_historic_graveyard_to_hand'
ELENA_ETB_DEPENDENCIES = ('trigger.etb.return_non_assassin_historic_graveyard_to_hand', 'card.return.own_graveyard_to_owner_hand', 'trigger.event.normalized_zone_change', 'trigger.placement.apnap')
ELENA_NAME = 'Elena, Turk Recruit'
MAGE_RING_CAPABILITY = 'mana.activated.remove_any_storage_counters_colorless'
MAGE_RING_DEPENDENCIES = ('mana.activated.remove_any_storage_counters_colorless', 'activation.source_counter_removal.announced_named', 'mana.activated.storage_split')
MAGE_RING_NAME = 'Mage-Ring Network'
WIRED_CAPABILITIES = ('trigger.etb.return_non_assassin_historic_graveyard_to_hand', 'mana.activated.remove_any_storage_counters_colorless', 'static.spell_grant.first_nonlegendary_artifact_casualty_2')
from quorune.errors import GameRuleError
from quorune.oracle_ir import compile_oracle_card, generated_programs
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.p2_charge_storage import (
    P2_CHARGE_STORAGE_CARDS,
    RESTRICTION_DRAGON_SPELL_OR_ABILITY,
    RESTRICTION_X_COST_ONLY,
    ashad_casualty_sacrifice_valid,
    ashad_gains_casualty_2,
    ashad_sacrifice_counter_gain,
    charge_storage_land_step,
    elementalists_palette_mana_output,
    elementalists_palette_trigger_counters,
    elena_cast_counter_gain,
    elena_etb_target_valid,
    is_historic,
    mana_spend_allowed,
    remove_storage_counters_mana,
)
from common import resolve_pinned_card_db

PINNED_CATALOG = Path(os.environ.get("QUORUNE_CATALOG_PATH") or resolve_pinned_card_db())
REGISTRY_PATH = Path(__file__).resolve().parents[1] / "quorune" / "rules" / "capability-registry.json"

def _reg_with_caps() -> CapabilityRegistry:
    return load_default_capability_registry()


def _reg_without_cap(cap_id: str) -> CapabilityRegistry:
    from tests.common import registry_without_capability
    return registry_without_capability(cap_id)


class P2WireChargeStorageCatalogTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        if not Path(PINNED_CATALOG).exists():
            raise unittest.SkipTest(f"Pinned catalog not available: {PINNED_CATALOG}")
        cls.db = CardDatabase(PINNED_CATALOG)
        cls.reg_with_caps = _reg_with_caps()

    def test_p2_wire_charge_storage_handler_autodiscovery(self) -> None:
        handlers = discover_p2_face_handlers(refresh=True)
        ours = [h for h in handlers if h.source == "p2_wire_charge_storage"]
        self.assertEqual(len(ours), 3)
        by_face = {next(iter(h.face_names)): h for h in ours}
        self.assertEqual(set(by_face), {ELENA_NAME, MAGE_RING_NAME, ASHAD_NAME})
        self.assertEqual(by_face[ELENA_NAME].required_capabilities, tuple(sorted(ELENA_ETB_DEPENDENCIES)))
        self.assertEqual(by_face[MAGE_RING_NAME].required_capabilities, tuple(sorted(MAGE_RING_DEPENDENCIES)))
        self.assertEqual(by_face[ASHAD_NAME].required_capabilities, tuple(sorted(ASHAD_CASUALTY_DEPENDENCIES)))

    def test_p2_wire_charge_storage_all_five_cards_exact(self) -> None:
        for name, spec in P2_CHARGE_STORAGE_CARDS.items():
            with self.subTest(card=name):
                record = self.db.lookup(name, fuzzy=False)
                self.assertEqual(record.oracle_id, spec.oracle_id)
                ir = compile_oracle_card(
                    record,
                    capability_registry=self.reg_with_caps,
                    capability_profile="commander_review",
                )
                self.assertEqual(ir.status, "exact")
                self.assertEqual(ir.material_residuals, ())
                self.assertTrue(ir.faces[0].exact)
                for node in ir.faces[0].nodes:
                    self.assertTrue(node.exact)
                    self.assertEqual(node.residual_ids, ())
                    self.assertEqual(
                        node.capability_dependencies,
                        tuple(sorted(node.capability_dependencies)),
                    )

    def test_p2_wire_charge_storage_already_exact_nodes_untouched(self) -> None:
        crucible = compile_oracle_card(
            self.db.lookup("Crucible of the Spirit Dragon", fuzzy=False),
            capability_registry=self.reg_with_caps,
            capability_profile="commander_review",
        )
        self.assertEqual(
            [n.template_id for n in crucible.faces[0].nodes],
            [
                "activated-mana-fixed-output-v1",
                "place-fixed-counter-source-land-v1",
                "storage-split-mana-v1",
            ],
        )

        palette = compile_oracle_card(
            self.db.lookup("Elementalist's Palette", fuzzy=False),
            capability_registry=self.reg_with_caps,
            capability_profile="commander_review",
        )
        self.assertEqual(
            [n.template_id for n in palette.faces[0].nodes],
            [
                "fixed-counter-spell-cast-trigger-v1",
                "activated-mana-fixed-output-v1",
                "activated-mana-public-quantity-v1",
            ],
        )

        elena = compile_oracle_card(
            self.db.lookup(ELENA_NAME, fuzzy=False),
            capability_registry=self.reg_with_caps,
            capability_profile="commander_review",
        )
        self.assertFalse(elena.faces[0].nodes[0].lowerable)
        self.assertTrue(elena.faces[0].nodes[1].lowerable)
        self.assertEqual(
            elena.faces[0].nodes[1].template_id,
            "fixed-counter-spell-cast-characteristic-trigger-v1",
        )

        mage_ring = compile_oracle_card(
            self.db.lookup(MAGE_RING_NAME, fuzzy=False),
            capability_registry=self.reg_with_caps,
            capability_profile="commander_review",
        )
        self.assertTrue(mage_ring.faces[0].nodes[0].lowerable)
        self.assertTrue(mage_ring.faces[0].nodes[1].lowerable)
        self.assertFalse(mage_ring.faces[0].nodes[2].lowerable)

        ashad = compile_oracle_card(
            self.db.lookup(ASHAD_NAME, fuzzy=False),
            capability_registry=self.reg_with_caps,
            capability_profile="commander_review",
        )
        self.assertFalse(ashad.faces[0].nodes[0].lowerable)
        self.assertTrue(ashad.faces[0].nodes[1].lowerable)
        self.assertEqual(
            ashad.faces[0].nodes[1].template_id,
            "fixed-counter-public-zone-trigger-v1",
        )

    def test_p2_wire_charge_storage_fail_closed_missing_cap_and_none(self) -> None:
        checks = (
            (ELENA_NAME, ELENA_ETB_CAPABILITY),
            (MAGE_RING_NAME, MAGE_RING_CAPABILITY),
            (ASHAD_NAME, ASHAD_CASUALTY_CAPABILITY),
        )
        for name, cap_id in checks:
            record = self.db.lookup(name, fuzzy=False)
            with self.subTest(card=name, mode="missing_cap"):
                ir = compile_oracle_card(
                    record,
                    capability_registry=_reg_without_cap(cap_id),
                    capability_profile="commander_review",
                )
                self.assertNotEqual(ir.status, "exact")
                self.assertTrue(ir.material_residuals)
                blockers = {b for r in ir.material_residuals for b in r.blockers}
                self.assertIn(f"capability:missing:{cap_id}", blockers)

            with self.subTest(card=name, mode="none_registry"):
                ir_none = compile_oracle_card(
                    record,
                    capability_registry=None,
                    capability_profile="commander_review",
                )
                self.assertNotEqual(ir_none.status, "exact")
                self.assertTrue(ir_none.material_residuals)
                blockers_none = {b for r in ir_none.material_residuals for b in r.blockers}
                self.assertIn(f"capability:{cap_id}", blockers_none)

    def test_p2_wire_charge_storage_generated_programs(self) -> None:
        for name in P2_CHARGE_STORAGE_CARDS:
            with self.subTest(card=name):
                record = self.db.lookup(name, fuzzy=False)
                programs = generated_programs(
                    self.db,
                    record,
                    capability_registry=self.reg_with_caps,
                    capability_profile="commander_review",
                )
                self.assertIsInstance(programs, list)
                for program in programs:
                    self.assertTrue(program.key)


class P2WireChargeStorageRulingsTests(unittest.TestCase):
    def test_p2_wire_charge_storage_crucible_rulings(self) -> None:
        # 2014-11-24: alternative/additional costs for Dragon spells are allowed.
        self.assertTrue(
            mana_spend_allowed(
                RESTRICTION_DRAGON_SPELL_OR_ABILITY,
                is_spell=True,
                subtypes=("Dragon",),
            )
        )
        # 2014-11-24: abilities of Dragon sources on the battlefield are allowed.
        self.assertTrue(
            mana_spend_allowed(
                RESTRICTION_DRAGON_SPELL_OR_ABILITY,
                is_ability=True,
                subtypes=("Dragon",),
                is_on_battlefield=True,
            )
        )
        # 2014-11-24: abilities of Dragon sources NOT on the battlefield are disallowed.
        self.assertFalse(
            mana_spend_allowed(
                RESTRICTION_DRAGON_SPELL_OR_ABILITY,
                is_ability=True,
                subtypes=("Dragon",),
                is_on_battlefield=False,
            )
        )
        # 2014-11-24: turning a face-down Dragon face up is a special action, not an activated ability.
        self.assertFalse(
            mana_spend_allowed(
                RESTRICTION_DRAGON_SPELL_OR_ABILITY,
                is_spell=False,
                is_ability=False,
                subtypes=("Dragon",),
            )
        )
        self.assertEqual(charge_storage_land_step(0, mana_available=1, tapped=False), 1)
        out = remove_storage_counters_mana(
            2,
            2,
            tapped=False,
            allowed="WUBRG",
            allocation={"R": 1, "G": 1},
            restriction=RESTRICTION_DRAGON_SPELL_OR_ABILITY,
        )
        self.assertEqual(out.remaining_counters, 0)
        self.assertEqual(out.mana_pool["R"], 1)
        self.assertEqual(out.mana_pool["G"], 1)

    def test_p2_wire_charge_storage_elementalists_palette_rulings(self) -> None:
        # 2021-04-16: spell with multiple {X} symbols triggers only once (+2 counters).
        self.assertEqual(
            elementalists_palette_trigger_counters(
                1,
                has_x_in_mana_cost=True,
                controller_is_caster=True,
            ),
            3,
        )
        self.assertEqual(
            elementalists_palette_trigger_counters(
                1,
                has_x_in_mana_cost=True,
                controller_is_caster=False,
            ),
            1,
        )
        # 2021-04-16: charge mana spendable on any cost containing {X} (spell or ability).
        self.assertTrue(
            mana_spend_allowed(RESTRICTION_X_COST_ONLY, is_spell=True, has_x_in_cost=True)
        )
        self.assertTrue(
            mana_spend_allowed(RESTRICTION_X_COST_ONLY, is_ability=True, has_x_in_cost=True)
        )
        self.assertFalse(
            mana_spend_allowed(RESTRICTION_X_COST_ONLY, is_spell=True, has_x_in_cost=False)
        )
        out_c = elementalists_palette_mana_output(3, mode="charge_colorless")
        self.assertEqual(out_c.mana_pool["C"], 3)
        self.assertEqual(out_c.restriction, RESTRICTION_X_COST_ONLY)
        out_any = elementalists_palette_mana_output(3, mode="any_color", color="U")
        self.assertEqual(out_any.mana_pool["U"], 1)
        self.assertEqual(out_any.restriction, "")

    def test_p2_wire_charge_storage_elena_rulings(self) -> None:
        # 2025-06-06: historic = artifact, legendary, or Saga.
        self.assertTrue(is_historic(supertypes=("Legendary",), types=("Land",)))
        self.assertTrue(is_historic(types=("Artifact",)))
        self.assertTrue(is_historic(subtypes=("Saga",)))
        # ETB target excludes Assassins and opponent graveyards.
        self.assertTrue(
            elena_etb_target_valid(
                owner_is_controller=True,
                in_graveyard=True,
                supertypes=("Legendary",),
                types=("Creature",),
                subtypes=("Human",),
            )
        )
        self.assertFalse(
            elena_etb_target_valid(
                owner_is_controller=True,
                in_graveyard=True,
                supertypes=("Legendary",),
                types=("Creature",),
                subtypes=("Human", "Assassin"),
            )
        )
        # 2025-06-06: lands are never cast, so legendary lands never trigger Elena's cast trigger.
        self.assertEqual(
            elena_cast_counter_gain(
                controller_is_caster=True,
                supertypes=("Legendary",),
                types=("Land",),
            ),
            0,
        )
        # 2025-06-06: put onto battlefield without being cast does not trigger.
        self.assertEqual(
            elena_cast_counter_gain(
                controller_is_caster=False,
                types=("Artifact",),
            ),
            0,
        )
        self.assertEqual(
            elena_cast_counter_gain(
                controller_is_caster=True,
                subtypes=("Saga",),
            ),
            1,
        )

    def test_p2_wire_charge_storage_mage_ring_network(self) -> None:
        zero_out = remove_storage_counters_mana(3, 0, tapped=False, allowed="C")
        self.assertEqual(zero_out.remaining_counters, 3)
        self.assertEqual(zero_out.mana_pool["C"], 0)
        out = remove_storage_counters_mana(3, 2, tapped=False, allowed="C")
        self.assertEqual(out.remaining_counters, 1)
        self.assertEqual(out.mana_pool["C"], 2)
        with self.assertRaises(GameRuleError):
            remove_storage_counters_mana(1, 2, tapped=False, allowed="C")

    def test_p2_wire_charge_storage_ashad_rulings(self) -> None:
        # 2023-10-13: only first nonlegendary artifact spell cast each turn gets casualty 2.
        self.assertTrue(
            ashad_gains_casualty_2(
                controller_is_caster=True,
                is_artifact_spell=True,
                is_legendary=False,
                nonlegendary_artifact_spells_cast_this_turn_before=0,
            )
        )
        self.assertFalse(
            ashad_gains_casualty_2(
                controller_is_caster=True,
                is_artifact_spell=True,
                is_legendary=False,
                nonlegendary_artifact_spells_cast_this_turn_before=1,
            )
        )
        self.assertFalse(
            ashad_gains_casualty_2(
                controller_is_caster=True,
                is_artifact_spell=True,
                is_legendary=True,
                nonlegendary_artifact_spells_cast_this_turn_before=0,
            )
        )
        # 2023-10-13: casualty 2 requires sacrificing a creature with power >= 2.
        self.assertTrue(
            ashad_casualty_sacrifice_valid(
                controller_is_sacrificer=True,
                is_creature=True,
                power=2,
            )
        )
        self.assertFalse(
            ashad_casualty_sacrifice_valid(
                controller_is_sacrificer=True,
                is_creature=True,
                power=1,
            )
        )
        # Second ability: sacrificing another creature puts a +1/+1 counter on Ashad.
        self.assertEqual(
            ashad_sacrifice_counter_gain(
                controller_is_sacrificer=True,
                is_creature=True,
                is_ashad_itself=False,
            ),
            1,
        )
        self.assertEqual(
            ashad_sacrifice_counter_gain(
                controller_is_sacrificer=True,
                is_creature=True,
                is_ashad_itself=True,
            ),
            0,
        )


if __name__ == "__main__":
    unittest.main()
