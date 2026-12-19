from __future__ import annotations

import unittest

from quorune.damage_modifier_state import chosen_permanent_successor
from quorune.rules.object_continuation import (
    ObjectContinuationError,
    StaticGrantedAbility,
    DamagePreventionBinding,
    carry_cast_cost_provenance,
    carry_cast_permission_to_stack,
    carry_damage_prevention_bindings,
    carry_land_play_permission_to_battlefield,
    carry_static_granted_abilities,
    format_logical_object_id,
    is_immediate_successor,
    match_aura_departure_continuation,
    parse_logical_object_id,
)


class ObjectContinuationCr4007Tests(unittest.TestCase):
    def test_identity_parsing_and_immediate_successor_contract(self) -> None:
        self.assertEqual(parse_logical_object_id("obj-1", "obj-1@0"), 0)
        self.assertEqual(parse_logical_object_id("obj-1", "obj-1@12"), 12)
        self.assertEqual(format_logical_object_id("obj-1", 3), "obj-1@3")
        self.assertTrue(is_immediate_successor("obj-1", "obj-1@2", "obj-1@3"))
        self.assertFalse(is_immediate_successor("obj-1", "obj-1@2", "obj-1@4"))
        self.assertFalse(is_immediate_successor("obj-1", "obj-1@2", "obj-1@2"))
        # Legacy identity version (None) preserves the stack counter.
        self.assertTrue(
            is_immediate_successor(
                "obj-1", "obj-1@2", "obj-1@2", identity_version=None
            )
        )
        self.assertFalse(
            is_immediate_successor(
                "obj-1", "obj-1@2", "obj-1@3", identity_version=None
            )
        )

        for bad_oid, bad_lid in (
            ("obj-1", "obj-2@1"),
            ("obj-1", "obj-1@01"),
            ("obj-1", "obj-1@-1"),
            ("obj-1", "obj-1"),
            ("", "@1"),
        ):
            with self.assertRaises(ObjectContinuationError):
                parse_logical_object_id(bad_oid, bad_lid)

    def test_400_7b_static_granted_abilities_positive_negative_and_reset(self) -> None:
        bf_ability = StaticGrantedAbility(
            effect_id="eff-blitz",
            source_ref="src-henzie",
            ability_key="blitz-haste-and-death-draw",
            applies_zones=("battlefield",),
        )
        unrestricted = StaticGrantedAbility(
            effect_id="eff-any",
            source_ref="src-static",
            ability_key="granted-hexproof",
            applies_zones=(),
        )
        stack_only = StaticGrantedAbility(
            effect_id="eff-stack",
            source_ref="src-stack",
            ability_key="cant-be-countered",
            applies_zones=("stack",),
        )

        # Positive: resolving permanent spell keeps battlefield-functioning & unrestricted abilities.
        carried = carry_static_granted_abilities(
            object_id="card-1",
            origin_zone="stack",
            destination_zone="battlefield",
            origin_logical_id="card-1@1",
            destination_logical_id="card-1@2",
            is_permanent_spell=True,
            abilities=(bf_ability, unrestricted, stack_only),
        )
        self.assertIsNotNone(carried)
        assert carried is not None
        self.assertEqual(carried.binding.rule_id, "400.7b")
        self.assertEqual(
            [a.ability_key for a in carried.abilities],
            ["blitz-haste-and-death-draw", "granted-hexproof"],
        )
        self.assertTrue(
            carried.binding.matches_current(
                object_id="card-1", zone="battlefield", logical_object_id="card-1@2"
            )
        )

        # Negative: stack-only ability alone does not carry onto the battlefield.
        self.assertIsNone(
            carry_static_granted_abilities(
                object_id="card-1",
                origin_zone="stack",
                destination_zone="battlefield",
                origin_logical_id="card-1@1",
                destination_logical_id="card-1@2",
                is_permanent_spell=True,
                abilities=(stack_only,),
            )
        )

        # Negative: non-permanent spell does not carry.
        self.assertIsNone(
            carry_static_granted_abilities(
                object_id="card-1",
                origin_zone="stack",
                destination_zone="battlefield",
                origin_logical_id="card-1@1",
                destination_logical_id="card-1@2",
                is_permanent_spell=False,
                abilities=(bf_ability,),
            )
        )

        # CR 400.7 reset: countered spell to graveyard or flickered permanent (n+2).
        self.assertIsNone(
            carry_static_granted_abilities(
                object_id="card-1",
                origin_zone="stack",
                destination_zone="graveyard",
                origin_logical_id="card-1@1",
                destination_logical_id="card-1@2",
                is_permanent_spell=True,
                abilities=(bf_ability,),
            )
        )
        self.assertIsNone(
            carry_static_granted_abilities(
                object_id="card-1",
                origin_zone="stack",
                destination_zone="battlefield",
                origin_logical_id="card-1@1",
                destination_logical_id="card-1@3",
                is_permanent_spell=True,
                abilities=(bf_ability,),
            )
        )
        self.assertFalse(
            carried.binding.matches_current(
                object_id="card-1", zone="battlefield", logical_object_id="card-1@3"
            )
        )

    def test_400_7c_damage_prevention_reuses_chosen_permanent_successor(self) -> None:
        prevention = DamagePreventionBinding("prev-1", "src-fog", shield_amount=3)
        expected = chosen_permanent_successor("card-2", "card-2@4")
        self.assertEqual(expected, "card-2@5")

        carried = carry_damage_prevention_bindings(
            object_id="card-2",
            origin_zone="stack",
            destination_zone="battlefield",
            origin_logical_id="card-2@4",
            destination_logical_id=expected,
            is_permanent_spell=True,
            preventions=(prevention,),
        )
        self.assertIsNotNone(carried)
        assert carried is not None
        self.assertEqual(carried.binding.rule_id, "400.7c")
        self.assertEqual(carried.preventions, (prevention,))

        # Negative / CR 400.7 reset: wrong destination, non-permanent, or skipped incarnation.
        self.assertIsNone(
            carry_damage_prevention_bindings(
                object_id="card-2",
                origin_zone="stack",
                destination_zone="graveyard",
                origin_logical_id="card-2@4",
                destination_logical_id="card-2@5",
                is_permanent_spell=True,
                preventions=(prevention,),
            )
        )
        self.assertIsNone(
            carry_damage_prevention_bindings(
                object_id="card-2",
                origin_zone="stack",
                destination_zone="battlefield",
                origin_logical_id="card-2@4",
                destination_logical_id="card-2@6",
                is_permanent_spell=True,
                preventions=(prevention,),
            )
        )
        self.assertIsNone(
            carry_damage_prevention_bindings(
                object_id="card-2",
                origin_zone="stack",
                destination_zone="battlefield",
                origin_logical_id="card-2@4",
                destination_logical_id="card-2@5",
                is_permanent_spell=False,
                preventions=(prevention,),
            )
        )

    def test_400_7d_cast_cost_and_spent_mana_provenance_positive_copy_and_reset(self) -> None:
        prov = carry_cast_cost_provenance(
            object_id="card-3",
            origin_zone="stack",
            destination_zone="battlefield",
            origin_logical_id="card-3@2",
            destination_logical_id="card-3@3",
            is_permanent_spell=True,
            caster="p1",
            cast_origin="hand",
            origin_owner="p1",
            stack_ref="stack:1",
            declared_costs={"bargain": True, "multikicker": 2},
            mana_spent={"G": 2, "R": 1, "C": 1},
            treasure_mana_spent=1,
        )
        self.assertIsNotNone(prov)
        assert prov is not None
        self.assertEqual(prov.binding.rule_id, "400.7d")
        self.assertEqual(prov.total_mana_spent, 4)
        self.assertEqual(
            prov.mana_spent_of_type(
                "G", object_id="card-3", zone="battlefield", logical_object_id="card-3@3"
            ),
            2,
        )
        self.assertTrue(
            prov.was_color_spent(
                "R", object_id="card-3", zone="battlefield", logical_object_id="card-3@3"
            )
        )
        self.assertFalse(
            prov.was_color_spent(
                "U", object_id="card-3", zone="battlefield", logical_object_id="card-3@3"
            )
        )
        self.assertTrue(
            prov.paid_with_treasure(
                object_id="card-3", zone="battlefield", logical_object_id="card-3@3"
            )
        )

        # CR 400.7 reset: querying a bounced/new incarnation fails closed.
        with self.assertRaises(ObjectContinuationError):
            prov.mana_spent_of_type(
                "G", object_id="card-3", zone="battlefield", logical_object_id="card-3@4"
            )
        with self.assertRaises(ObjectContinuationError):
            prov.paid_with_treasure(
                object_id="card-3", zone="exile", logical_object_id="card-3@3"
            )

        # Spell copies carry declared choices only, never paid mana or treasure mana.
        copy_prov = carry_cast_cost_provenance(
            object_id="copy-1",
            origin_zone="stack",
            destination_zone="battlefield",
            origin_logical_id="copy-1@0",
            destination_logical_id="copy-1@1",
            is_permanent_spell=True,
            caster="p1",
            cast_origin="stack",
            origin_owner="p1",
            stack_ref="stack:2",
            declared_costs={"multikicker": 2},
            mana_spent={"G": 2},
            treasure_mana_spent=2,
            is_spell_copy=True,
        )
        self.assertIsNotNone(copy_prov)
        assert copy_prov is not None
        self.assertEqual(copy_prov.declared_costs, (("multikicker", 2),))
        self.assertEqual(copy_prov.total_mana_spent, 0)
        self.assertFalse(
            copy_prov.paid_with_treasure(
                object_id="copy-1", zone="battlefield", logical_object_id="copy-1@1"
            )
        )

        # Negative: treasure mana > total mana fails closed.
        with self.assertRaises(ObjectContinuationError):
            carry_cast_cost_provenance(
                object_id="card-3",
                origin_zone="stack",
                destination_zone="battlefield",
                origin_logical_id="card-3@2",
                destination_logical_id="card-3@3",
                is_permanent_spell=True,
                caster="p1",
                cast_origin="hand",
                origin_owner="p1",
                stack_ref="stack:3",
                mana_spent={"G": 1},
                treasure_mana_spent=2,
            )

        # CR 400.7 reset: non-battlefield or non-immediate transition returns None.
        self.assertIsNone(
            carry_cast_cost_provenance(
                object_id="card-3",
                origin_zone="stack",
                destination_zone="graveyard",
                origin_logical_id="card-3@2",
                destination_logical_id="card-3@3",
                is_permanent_spell=True,
                caster="p1",
                cast_origin="hand",
                origin_owner="p1",
                stack_ref="stack:4",
                mana_spent={"G": 1},
            )
        )

    def test_400_7f_aura_departure_pairing(self) -> None:
        link = match_aura_departure_continuation(
            aura_object_id="aura-1",
            battlefield_logical_id="aura-1@5",
            destination_zone="graveyard",
            destination_logical_id="aura-1@6",
        )
        self.assertIsNotNone(link)
        assert link is not None
        self.assertEqual(link.rule_id, "400.7f")
        self.assertTrue(
            link.matches_current(
                object_id="aura-1", zone="graveyard", logical_object_id="aura-1@6"
            )
        )
        # Hidden destination (hand/library) or second move fails closed.
        self.assertIsNone(
            match_aura_departure_continuation(
                aura_object_id="aura-1",
                battlefield_logical_id="aura-1@5",
                destination_zone="hand",
                destination_logical_id="aura-1@6",
            )
        )
        self.assertIsNone(
            match_aura_departure_continuation(
                aura_object_id="aura-1",
                battlefield_logical_id="aura-1@5",
                destination_zone="exile",
                destination_logical_id="aura-1@7",
            )
        )

    def test_400_7g_and_400_7h_cast_permission_continuation_to_stack_and_battlefield(self) -> None:
        # CR 400.7g: granted ability only.
        perm_g = carry_cast_permission_to_stack(
            object_id="card-4",
            origin_zone="graveyard",
            destination_zone="stack",
            origin_logical_id="card-4@1",
            stack_logical_id="card-4@2",
            caster="p1",
            source_ref="src-gravecrawler",
            permission_kind="graveyard_cast",
            granted_ability_keys=("cast-from-graveyard-if-zombie",),
        )
        self.assertIsNotNone(perm_g)
        assert perm_g is not None
        self.assertEqual(perm_g.rule_id, "400.7g")

        # CR 400.7h: permission clause with entry counter rider follows stack -> battlefield.
        perm_h = carry_cast_permission_to_stack(
            object_id="card-5",
            origin_zone="graveyard",
            destination_zone="stack",
            origin_logical_id="card-5@3",
            stack_logical_id="card-5@4",
            caster="p1",
            source_ref="src-death-perm",
            permission_kind="qualified_death_cast",
            rider_kind="entry_counters",
            entry_counters={"+1/+1": 1},
        )
        self.assertIsNotNone(perm_h)
        assert perm_h is not None
        self.assertEqual(perm_h.rule_id, "400.7h")
        self.assertEqual(perm_h.entry_counters, (("+1/+1", 1),))

        bf_link = perm_h.follow_to_battlefield(
            destination_zone="battlefield",
            battlefield_logical_id="card-5@5",
            is_permanent_spell=True,
        )
        self.assertIsNotNone(bf_link)
        assert bf_link is not None
        self.assertEqual(bf_link.rule_id, "400.7h")
        self.assertTrue(
            bf_link.matches_current(
                object_id="card-5", zone="battlefield", logical_object_id="card-5@5"
            )
        )

        # Negative / CR 400.7 reset: hand origin, non-stack destination, stale incarnation.
        self.assertIsNone(
            carry_cast_permission_to_stack(
                object_id="card-5",
                origin_zone="hand",
                destination_zone="stack",
                origin_logical_id="card-5@3",
                stack_logical_id="card-5@4",
                caster="p1",
                source_ref="src-death-perm",
                permission_kind="qualified_death_cast",
            )
        )
        self.assertIsNone(
            carry_cast_permission_to_stack(
                object_id="card-5",
                origin_zone="graveyard",
                destination_zone="battlefield",
                origin_logical_id="card-5@3",
                stack_logical_id="card-5@4",
                caster="p1",
                source_ref="src-death-perm",
                permission_kind="qualified_death_cast",
            )
        )
        self.assertIsNone(
            perm_h.follow_to_battlefield(
                destination_zone="battlefield",
                battlefield_logical_id="card-5@6",
                is_permanent_spell=True,
            )
        )

    def test_400_7i_land_play_permission_continuation(self) -> None:
        land_link = carry_land_play_permission_to_battlefield(
            object_id="land-1",
            origin_zone="graveyard",
            destination_zone="battlefield",
            origin_logical_id="land-1@2",
            battlefield_logical_id="land-1@3",
            player="p1",
            source_ref="src-mole-man",
            permission_kind="graveyard_land_play",
            follow_up_clauses=("enters-tapped",),
        )
        self.assertIsNotNone(land_link)
        assert land_link is not None
        self.assertEqual(land_link.binding.rule_id, "400.7i")
        self.assertEqual(land_link.follow_up_clauses, ("enters-tapped",))
        self.assertTrue(
            land_link.binding.matches_current(
                object_id="land-1", zone="battlefield", logical_object_id="land-1@3"
            )
        )

        # Negative / CR 400.7 reset.
        self.assertIsNone(
            carry_land_play_permission_to_battlefield(
                object_id="land-1",
                origin_zone="hand",
                destination_zone="battlefield",
                origin_logical_id="land-1@2",
                battlefield_logical_id="land-1@3",
                player="p1",
                source_ref="src-mole-man",
                permission_kind="graveyard_land_play",
            )
        )
        self.assertIsNone(
            carry_land_play_permission_to_battlefield(
                object_id="land-1",
                origin_zone="graveyard",
                destination_zone="battlefield",
                origin_logical_id="land-1@2",
                battlefield_logical_id="land-1@4",
                player="p1",
                source_ref="src-mole-man",
                permission_kind="graveyard_land_play",
            )
        )
        self.assertFalse(
            land_link.binding.matches_current(
                object_id="land-1", zone="battlefield", logical_object_id="land-1@4"
            )
        )


if __name__ == "__main__":
    unittest.main()
