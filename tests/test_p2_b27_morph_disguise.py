"""Unit tests for ``quorune.rules.p2_b27_morph_disguise``."""

from __future__ import annotations

import unittest

from quorune.manifest import MANIFEST_CAPABILITY
from quorune.morph import MORPH_CAPABILITY_ID
from quorune.rules.p2_b27_morph_disguise import (
    FAMILY_CARDS,
    FAMILY_ID,
    HOODED_HYDRA_FACE_DOWN_CAST_COST,
    HOODED_HYDRA_MORPH_COST,
    HOODED_HYDRA_TURN_UP_COUNTERS,
    REUSED_OWNERS,
    TURNED_FACE_UP_PUMP_CAPABILITIES,
    activate_clay_golem_monstrosity,
    can_turn_up_manifested_card,
    hooded_hydra_dies_snake_tokens,
    hooded_hydra_etb_counters,
    hooded_hydra_face_down_characteristics,
    hooded_hydra_turn_up_replacement,
    project_ghastly_conscription_for_viewer,
    resolve_clay_golem_berserk,
    resolve_clay_golem_monstrosity,
    resolve_component_pouch_mana,
    resolve_component_pouch_roll,
    resolve_ghastly_conscription,
    resolve_yedora_return,
    state_replay_hash,
    trail_of_mystery_etb_search_decision,
    trail_of_mystery_turn_up_pump_spec,
    turn_up_yedora_forest,
    validate_turned_face_up_pump,
    yedora_death_trigger_eligible,
    yedora_face_down_forest_characteristics,
)


class TestP2B27Metadata(unittest.TestCase):
    def test_p2_b27_morph_disguise_family_metadata_and_reused_owners(self) -> None:
        self.assertEqual(FAMILY_ID, "p2-b27-morph-disguise")
        self.assertEqual(len(FAMILY_CARDS), 6)
        self.assertEqual(
            REUSED_OWNERS["Trail of Mystery"],
            TURNED_FACE_UP_PUMP_CAPABILITIES,
        )
        self.assertEqual(REUSED_OWNERS["Hooded Hydra"], (MORPH_CAPABILITY_ID,))
        self.assertEqual(REUSED_OWNERS["Ghastly Conscription"], (MANIFEST_CAPABILITY,))


class TestTrailOfMystery(unittest.TestCase):
    def test_turn_up_pump_reuses_canonical_effect(self) -> None:
        effect = trail_of_mystery_turn_up_pump_spec()
        self.assertEqual(validate_turned_face_up_pump(effect), (2, 2))

    def test_etb_basic_land_search_positive_and_negative(self) -> None:
        library = [
            {"ref": "l1", "type_line": "Basic Land — Forest"},
            {"ref": "l2", "type_line": "Land"},
            {"ref": "c1", "type_line": "Creature — Elf"},
        ]
        res = trail_of_mystery_etb_search_decision(
            source_controller="A",
            entering_controller="A",
            face_down=True,
            is_creature=True,
            library_cards=library,
            may_search=True,
            chosen_basic_ref="l1",
        )
        self.assertTrue(res["triggered"])
        self.assertTrue(res["searched"])
        self.assertEqual(res["found_ref"], "l1")
        self.assertTrue(res["revealed"])
        self.assertTrue(res["shuffled"])
        self.assertEqual(res["destination"], "hand")

        # Non-basic choice must be rejected.
        with self.assertRaises(ValueError):
            trail_of_mystery_etb_search_decision(
                source_controller="A",
                entering_controller="A",
                face_down=True,
                is_creature=True,
                library_cards=library,
                may_search=True,
                chosen_basic_ref="l2",
            )

        # Opponent's face-down creature does not trigger.
        opp = trail_of_mystery_etb_search_decision(
            source_controller="A",
            entering_controller="B",
            face_down=True,
            is_creature=True,
            library_cards=library,
        )
        self.assertFalse(opp["triggered"])
        self.assertFalse(opp["searched"])

        # Declined search does not shuffle.
        declined = trail_of_mystery_etb_search_decision(
            source_controller="A",
            entering_controller="A",
            face_down=True,
            is_creature=True,
            library_cards=library,
            may_search=False,
        )
        self.assertTrue(declined["triggered"])
        self.assertFalse(declined["searched"])
        self.assertFalse(declined["shuffled"])


class TestYedoraGraveGardener(unittest.TestCase):
    def test_eligibility_rules(self) -> None:
        self.assertTrue(
            yedora_death_trigger_eligible(
                yedora_object_id="y1",
                yedora_controller="A",
                dying_object_id="c1",
                dying_controller="A",
                is_token=False,
                is_creature=True,
            )
        )
        # Self does not trigger ("another").
        self.assertFalse(
            yedora_death_trigger_eligible(
                yedora_object_id="y1",
                yedora_controller="A",
                dying_object_id="y1",
                dying_controller="A",
                is_token=False,
                is_creature=True,
            )
        )
        # Tokens do not trigger.
        self.assertFalse(
            yedora_death_trigger_eligible(
                yedora_object_id="y1",
                yedora_controller="A",
                dying_object_id="t1",
                dying_controller="A",
                is_token=True,
                is_creature=True,
            )
        )

    def test_return_as_forest_under_owner_and_turn_up_expires_overlay(self) -> None:
        # Creature controlled by A, owned by B -> returns under B's control.
        returned = resolve_yedora_return(
            yedora_object_id="y1",
            yedora_controller="A",
            dying_card={
                "object_id": "c1",
                "name": "Den Protector",
                "controller": "A",
                "owner": "B",
                "is_token": False,
                "is_creature": True,
                "card_types": ("Creature",),
                "morph_cost": "{1}{G}",
            },
            may_return=True,
        )
        self.assertTrue(returned["returned"])
        self.assertEqual(returned["controller"], "B")
        chars = yedora_face_down_forest_characteristics()
        self.assertEqual(chars["card_types"], ["Land"])
        self.assertEqual(chars["subtypes"], ["Forest"])
        self.assertEqual(chars["colors"], [])
        self.assertEqual(chars["name"], "")
        self.assertEqual(chars["abilities"], ["{T}: Add {G}."])

        turned = turn_up_yedora_forest(returned, paid_morph_cost=True)
        self.assertFalse(turned["face_down"])
        self.assertFalse(turned["forest_land_overlay"])
        self.assertEqual(turned["restored_name"], "Den Protector")


class TestHoodedHydra(unittest.TestCase):
    def test_morph_etb_turn_up_and_dies_tokens(self) -> None:
        self.assertEqual(HOODED_HYDRA_MORPH_COST, "{3}{G}{G}")
        self.assertEqual(HOODED_HYDRA_FACE_DOWN_CAST_COST, "{3}")
        self.assertEqual(HOODED_HYDRA_TURN_UP_COUNTERS, 5)
        self.assertEqual(hooded_hydra_etb_counters(4), 4)
        self.assertEqual(hooded_hydra_face_down_characteristics()["power"], 2)

        # Replacement applies whether turned face up via morph or other effect.
        via_morph = hooded_hydra_turn_up_replacement(1, via_morph=True)
        self.assertFalse(via_morph["uses_stack"])
        self.assertTrue(via_morph["is_replacement"])
        self.assertEqual(via_morph["total_plus_one_counters"], 6)

        via_other = hooded_hydra_turn_up_replacement(0, via_morph=False)
        self.assertEqual(via_other["total_plus_one_counters"], 5)

        tokens = hooded_hydra_dies_snake_tokens(
            source_ref="hh1",
            controller="A",
            plus_one_counters_lki=6,
        )
        self.assertEqual(tokens["quantity"], 6)
        self.assertEqual(tokens["token"]["name"], "Snake")


class TestGhastlyConscription(unittest.TestCase):
    def test_exile_shuffle_manifest_privacy_and_replay(self) -> None:
        gy = [
            {"object_id": "g1", "name": "Bear", "owner": "B", "is_creature": True, "mana_cost": "{1}{G}"},
            {"object_id": "g2", "name": "Morphling", "owner": "B", "is_creature": True, "mana_cost": "{3}{U}{U}", "morph_cost": "{2}{U}"},
            {"object_id": "g3", "name": "Bolt", "owner": "B", "is_creature": False, "mana_cost": "{R}"},
        ]
        res1 = resolve_ghastly_conscription(caster_seat="A", target_player="B", graveyard_cards=gy, rng_seed=42)
        res2 = resolve_ghastly_conscription(caster_seat="A", target_player="B", graveyard_cards=gy, rng_seed=42)
        self.assertEqual(state_replay_hash(res1), state_replay_hash(res2))
        self.assertEqual(res1["exiled_count"], 2)
        self.assertEqual(res1["remaining_in_graveyard"], ("g3",))

        first = res1["manifested"][0]
        self.assertEqual(first["controller"], "A")
        self.assertEqual(first["owner"], "B")

        # Privacy: controller A can inspect; opponent B cannot.
        view_a = project_ghastly_conscription_for_viewer(first, "A")
        view_b = project_ghastly_conscription_for_viewer(first, "B")
        self.assertTrue(view_a["can_inspect"])
        self.assertIn("printed_name", view_a)
        self.assertFalse(view_b["can_inspect"])
        self.assertNotIn("printed_name", view_b)

        # Manifested creature can still turn up for mana cost even if it lost abilities.
        stripped = dict(first, printed_is_creature=True, morph_cost="{2}{U}", has_abilities=False)
        tu = can_turn_up_manifested_card(stripped)
        self.assertTrue(tu["can_turn_up"])
        self.assertEqual(tu["methods"], ("mana_cost",))


class TestComponentPouch(unittest.TestCase):
    def test_roll_table_advantage_and_mana_ability(self) -> None:
        low = resolve_component_pouch_roll(source_ref="cp1", tapped=False, component_counters=0, natural_roll=9)
        self.assertEqual(low["counters_added"], 1)
        self.assertEqual(low["component_counters_after"], 1)

        high = resolve_component_pouch_roll(
            source_ref="cp1",
            tapped=False,
            component_counters=1,
            natural_roll=4,
            extra_rolls=(15,),
        )
        self.assertEqual(high["roll"]["kept_natural"], 15)
        self.assertEqual(high["counters_added"], 2)
        self.assertEqual(high["component_counters_after"], 3)

        mana = resolve_component_pouch_mana(
            source_ref="cp1",
            tapped=False,
            component_counters=3,
            chosen_colors=("G", "U"),
        )
        self.assertEqual(mana["mana_added"], ("G", "U"))
        self.assertEqual(mana["component_counters_after"], 2)

        with self.assertRaises(ValueError):
            resolve_component_pouch_mana(
                source_ref="cp1",
                tapped=False,
                component_counters=2,
                chosen_colors=("G", "G"),
            )


class TestClayGolem(unittest.TestCase):
    def test_d8_cost_monstrosity_and_berserk(self) -> None:
        act = activate_clay_golem_monstrosity(
            source_ref="cg1",
            mana_paid=6,
            natural_roll=5,
            extra_rolls=(2,),
            already_monstrous=False,
        )
        self.assertTrue(act["die_rolled_as_cost"])
        self.assertEqual(act["rolled_x"], 5)

        res = resolve_clay_golem_monstrosity(
            source_ref="cg1",
            rolled_x=5,
            on_battlefield=True,
            is_monstrous=False,
            current_plus_one_counters=0,
        )
        self.assertTrue(res["became_monstrous"])
        self.assertTrue(res["berserk_triggered"])
        self.assertEqual(res["total_plus_one_counters"], 5)

        # Already monstrous -> still allowed to activate (die rolled as cost), but resolution does nothing.
        act2 = activate_clay_golem_monstrosity(
            source_ref="cg1",
            mana_paid=6,
            natural_roll=8,
            already_monstrous=True,
        )
        self.assertTrue(act2["activated_while_monstrous"])
        res2 = resolve_clay_golem_monstrosity(
            source_ref="cg1",
            rolled_x=act2["rolled_x"],
            on_battlefield=True,
            is_monstrous=True,
            current_plus_one_counters=5,
            previous_monstrous_value=5,
        )
        self.assertFalse(res2["became_monstrous"])
        self.assertFalse(res2["berserk_triggered"])
        self.assertEqual(res2["total_plus_one_counters"], 5)

        # Berserk destroys legal non-indestructible permanent.
        self.assertTrue(resolve_clay_golem_berserk(target_ref="t1", target_on_battlefield=True)["destroyed"])
        self.assertFalse(
            resolve_clay_golem_berserk(target_ref="t2", target_on_battlefield=True, target_indestructible=True)["destroyed"]
        )


if __name__ == "__main__":
    unittest.main()
