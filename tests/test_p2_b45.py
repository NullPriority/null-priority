"""Unit tests for the ``p2-b45`` rules helper batch."""
from __future__ import annotations

import random
import unittest

from quorune.rules.p2_b45 import (
    FAMILY_CARDS,
    FAMILY_ID,
    activate_warring_triad,
    apnap_order,
    can_activate_warring_triad,
    can_equip_sword_of_hours,
    can_turn_manifest_face_up,
    cast_surge_copy,
    create_theoretical_duplication_watcher,
    has_royal_guard_indestructible,
    is_legal_royal_guard_target,
    is_legal_surge_target,
    manifest_public_view,
    manifest_top_card,
    resolve_royal_guard_trigger,
    resolve_shaman_fight_trigger,
    resolve_surge_to_victory,
    resolve_sword_attack_trigger,
    resolve_sword_combat_damage_trigger,
    resolve_tempt_with_glory,
    resolve_thancred_noncreature_trigger,
    resolve_theoretical_duplication_trigger,
    roll_sword_d12,
    state_replay_hash,
    tempt_opponent_order,
    theoretical_duplication_triggers_on,
    trigger_surge_combat_damage,
    trigger_thancred_noncreature_cast,
    turn_permanent_face_up,
    update_warring_triad_combat_state,
    warring_triad_characteristics,
    warring_triad_is_creature_on_entry,
)


class P2B45Tests(unittest.TestCase):
    def test_p2_b45_family_metadata_and_replay_hash(self) -> None:
        self.assertEqual(FAMILY_ID, "p2-b45")
        self.assertEqual(len(FAMILY_CARDS), 7)
        self.assertEqual(apnap_order(("p1", "p2", "p3", "p4"), "p2"), ("p2", "p3", "p4", "p1"))
        self.assertEqual(state_replay_hash({"a": 1}), state_replay_hash({"a": 1}))

    def test_surge_to_victory_exile_buff_and_copy_cast_rules(self) -> None:
        target = {
            "id": "s1",
            "name": "Blaze",
            "zone": "graveyard",
            "owner": "p1",
            "type_line": "Sorcery",
            "mana_cost": "{X}{R}",
            "mana_value": 1,
            "mandatory_additional_costs": ["discard_1"],
            "optional_additional_costs": ["kicker_R"],
        }
        self.assertEqual(is_legal_surge_target(target, "p1"), (True, None))
        self.assertEqual(is_legal_surge_target({**target, "zone": "hand"}, "p1"), (False, "not_in_graveyard"))
        self.assertEqual(is_legal_surge_target({**target, "type_line": "Creature"}, "p1"), (False, "not_instant_or_sorcery"))

        creatures = [{"id": "c1"}, {"id": "c2"}]
        res, trigger = resolve_surge_to_victory("stv-1", "p1", 5, target, creatures)
        self.assertEqual(res["power_bonus"], 1)
        self.assertEqual(len(res["buffed_creatures"]), 2)
        self.assertTrue(trigger.has_x_cost)

        offers = trigger_surge_combat_damage(
            trigger,
            [
                {"turn_number": 5, "is_combat_damage": True, "damage_target_kind": "player", "source_controller": "p1", "source_id": "c1", "target_id": "p2", "amount": 3},
                {"turn_number": 5, "is_combat_damage": False, "damage_target_kind": "player", "source_controller": "p1", "source_id": "c1", "target_id": "p2", "amount": 2},
                {"turn_number": 5, "is_combat_damage": True, "damage_target_kind": "planeswalker", "source_controller": "p1", "source_id": "c2", "target_id": "pw1", "amount": 4},
                {"turn_number": 6, "is_combat_damage": True, "damage_target_kind": "player", "source_controller": "p1", "source_id": "c1", "target_id": "p2", "amount": 3},
            ],
        )
        self.assertEqual(len(offers), 1)
        self.assertFalse(offers[0]["triggers_magecraft_on_copy"])
        self.assertTrue(offers[0]["triggers_magecraft_on_cast"])
        self.assertEqual(offers[0]["forced_x"], 0)
        self.assertTrue(offers[0]["ignore_card_type_timing"])

        with self.assertRaises(ValueError):
            cast_surge_copy(trigger, chosen_x=3, paid_mandatory_costs=["discard_1"])
        with self.assertRaises(ValueError):
            cast_surge_copy(trigger, alternative_cost="overload", paid_mandatory_costs=["discard_1"])
        with self.assertRaises(ValueError):
            cast_surge_copy(trigger, paid_mandatory_costs=[])

        cast_res = cast_surge_copy(trigger, chosen_x=0, paid_mandatory_costs=["discard_1"], paid_optional_costs=["kicker_R"])
        self.assertTrue(cast_res["cast"])
        self.assertTrue(cast_res["triggers_magecraft"])
        self.assertEqual(cast_res["chosen_x"], 0)

    def test_sword_of_hours_attack_d12_advantage_and_lethal(self) -> None:
        creature = {"id": "c1", "controller": "p1", "zone": "battlefield", "type_line": "Creature", "plus_one_counters": 2}
        self.assertEqual(can_equip_sword_of_hours(creature, "p1", is_sorcery_timing=True), (True, None))
        self.assertEqual(can_equip_sword_of_hours(creature, "p1", is_sorcery_timing=False), (False, "not_sorcery_timing"))

        atk = resolve_sword_attack_trigger(creature, counter_multiplier=2)
        self.assertEqual(atk["counters_after"], 4)

        roll = roll_sword_d12(advantage_dice=2, result_modifier=1, fixed_rolls=[3, 9])
        self.assertEqual(roll["natural_result"], 9)
        self.assertEqual(roll["modified_result"], 10)
        self.assertEqual(roll["ignored_rolls"], [3])

        doubled = resolve_sword_combat_damage_trigger(creature, 5, fixed_rolls=[6])
        self.assertTrue(doubled["condition_met"])
        self.assertEqual(doubled["counters_after"], 4)

        # Result of 12 always doubles even if damage >= 12.
        nat12 = resolve_sword_combat_damage_trigger(creature, 15, fixed_rolls=[12])
        self.assertTrue(nat12["condition_met"])
        self.assertEqual(nat12["counters_after"], 4)

        # Lethal simultaneous damage still rolls d12 but cannot double counters.
        lethal = resolve_sword_combat_damage_trigger(creature, 3, creature_survived=False, fixed_rolls=[12])
        self.assertTrue(lethal["die_rolled"])
        self.assertTrue(lethal["condition_met"])
        self.assertEqual(lethal["counters_added"], 0)

        # RNG deterministic reproducibility.
        r1 = roll_sword_d12(random.Random(42))
        r2 = roll_sword_d12(random.Random(42))
        self.assertEqual(r1, r2)

    def test_tempt_with_glory_turn_order_and_bonus_counters(self) -> None:
        seats = ("p1", "p2", "p3", "p4")
        self.assertEqual(tempt_opponent_order(seats, "p2"), ("p3", "p4", "p1"))
        seen_history: list[tuple[str, tuple[tuple[str, bool], ...]]] = []

        def decide(opp: str, prior: tuple[tuple[str, bool], ...]) -> bool:
            seen_history.append((opp, prior))
            return opp in {"p3", "p1"}

        creatures = {
            "p1": [{"id": "c1", "plus_one_counters": 0}],
            "p2": [{"id": "c2", "plus_one_counters": 1}],
            "p3": [{"id": "c3", "plus_one_counters": 0}],
            "p4": [{"id": "c4", "plus_one_counters": 0}],
        }
        res = resolve_tempt_with_glory("twg-1", seats, "p2", creatures, decision_fn=decide)
        self.assertEqual(seen_history[0][0], "p3")
        self.assertEqual(seen_history[0][1], ())
        self.assertEqual(seen_history[1][1], (("p3", True),))
        self.assertEqual(seen_history[2][1], (("p3", True), ("p4", False)))
        self.assertEqual(res["caster_total_counters_per_creature"], 3)
        self.assertEqual(res["creature_updates"]["p2"][0]["counters_after"], 4)
        self.assertEqual(res["creature_updates"]["p3"][0]["counters_after"], 1)
        self.assertEqual(res["creature_updates"]["p4"][0]["counters_after"], 0)
        self.assertEqual(res["creature_updates"]["p1"][0]["counters_after"], 1)

    def test_temur_war_shaman_manifest_privacy_flip_and_fight(self) -> None:
        creature_card = {
            "id": "m1",
            "name": "Alpine Grizzly",
            "owner": "p1",
            "type_line": "Creature — Bear",
            "mana_cost": "{2}{G}",
            "mana_value": 3,
            "colors": ["G"],
            "power": 4,
            "toughness": 2,
        }
        perm = manifest_top_card("p1", creature_card, entry_ordinal=1)
        self.assertTrue(perm["face_down"])
        self.assertNotIn("actual_card", manifest_public_view(perm, "p2"))
        self.assertIn("actual_card", manifest_public_view(perm, "p1"))
        self.assertEqual(can_turn_manifest_face_up(perm), (True, None))

        perm["tapped"] = True
        flip = turn_permanent_face_up(perm, shaman_controller="p1")
        self.assertTrue(flip["turned_face_up"])
        self.assertTrue(flip["triggers_shaman"])
        self.assertFalse(flip["triggers_etb"])
        self.assertTrue(flip["permanent"]["tapped"])

        fight = resolve_shaman_fight_trigger(
            flip["permanent"],
            {"id": "opp1", "controller": "p2", "zone": "battlefield", "type_line": "Creature", "power": 3, "toughness": 3},
            shaman_controller="p1",
        )
        self.assertTrue(fight["fought"])
        self.assertEqual(fight["damage_to_target"], 4)
        self.assertEqual(fight["damage_to_fighter"], 3)

        # Instant manifested stays face down and does not trigger Shaman.
        instant_card = {"id": "m2", "name": "Opt", "owner": "p1", "type_line": "Instant"}
        inst_perm = manifest_top_card("p1", instant_card, entry_ordinal=2)
        self.assertEqual(can_turn_manifest_face_up(inst_perm), (False, "not_a_creature_card"))
        inst_flip = turn_permanent_face_up(inst_perm, shaman_controller="p1")
        self.assertFalse(inst_flip["turned_face_up"])
        self.assertFalse(inst_flip["triggers_shaman"])
        self.assertTrue(inst_flip["revealed_to_all"])

    def test_thancred_waters_royal_guard_and_noncreature_cast(self) -> None:
        thancred = {"id": "tw1", "controller": "p1", "zone": "battlefield", "type_line": "Legendary Creature — Human Warrior"}
        legend = {"id": "lg1", "controller": "p1", "zone": "battlefield", "type_line": "Legendary Artifact"}
        self.assertEqual(is_legal_royal_guard_target(legend, "tw1", "p1"), (True, None))
        self.assertEqual(is_legal_royal_guard_target(thancred, "tw1", "p1"), (False, "cannot_target_self"))

        grant = resolve_royal_guard_trigger(thancred, legend, "p1")
        self.assertTrue(grant["granted"])
        self.assertTrue(has_royal_guard_indestructible(grant, thancred))
        self.assertFalse(has_royal_guard_indestructible(grant, {**thancred, "controller": "p2"}))

        lost = resolve_royal_guard_trigger({**thancred, "zone": "graveyard"}, legend, "p1")
        self.assertFalse(lost["granted"])

        self.assertTrue(trigger_thancred_noncreature_cast({"type_line": "Instant"}, "p1", "p1"))
        self.assertFalse(trigger_thancred_noncreature_cast({"type_line": "Artifact Creature"}, "p1", "p1"))
        nc_res = resolve_thancred_noncreature_trigger(thancred, spell_countered=True)
        self.assertTrue(nc_res["granted"])
        self.assertTrue(nc_res["spell_countered"])

    def test_the_warring_triad_type_change_combat_and_activation(self) -> None:
        self.assertTrue(warring_triad_characteristics("hand", 0)["is_creature"])
        self.assertTrue(warring_triad_characteristics("stack", 0)["is_creature"])
        non_cr = warring_triad_characteristics("battlefield", 7)
        self.assertFalse(non_cr["is_creature"])
        self.assertEqual(non_cr["subtypes"], [])
        cr = warring_triad_characteristics("battlefield", 8)
        self.assertTrue(cr["is_creature"])
        self.assertEqual(cr["subtypes"], ["God"])
        # Still applies when abilities are removed.
        stripped = warring_triad_characteristics("battlefield", 3, abilities_removed=True)
        self.assertFalse(stripped["is_creature"])

        self.assertFalse(warring_triad_is_creature_on_entry(7))
        self.assertTrue(warring_triad_is_creature_on_entry(8))

        perm = {"id": "wt1", "zone": "battlefield", "attacking": True, "blocking": False, "tapped": False, "graveyard_count": 7}
        after = update_warring_triad_combat_state(perm, 7)
        self.assertFalse(after["attacking"])
        self.assertTrue(after["removed_from_combat"])

        self.assertEqual(can_activate_warring_triad(perm, 5), (True, None))
        act = activate_warring_triad(perm, "p1", "u", "mill1")
        self.assertFalse(act["is_mana_ability"])
        self.assertTrue(act["uses_stack"])
        self.assertEqual(act["mana_added"], "U")

    def test_theoretical_duplication_watcher_and_token_copy(self) -> None:
        watcher = create_theoretical_duplication_watcher("td-1", "p1", 4)
        evt = {
            "turn_number": 4,
            "permanent_id": "op-c1",
            "name": "Mulldrifter",
            "is_creature": True,
            "is_token": False,
            "controller": "p2",
            "characteristics": {"power": 2, "toughness": 2},
        }
        self.assertEqual(theoretical_duplication_triggers_on(watcher, evt), (True, None))
        self.assertEqual(theoretical_duplication_triggers_on(watcher, {**evt, "is_token": True}), (False, "is_a_token"))
        self.assertEqual(theoretical_duplication_triggers_on(watcher, {**evt, "controller": "p1"}), (False, "not_opponent_controlled"))
        self.assertEqual(theoretical_duplication_triggers_on(watcher, {**evt, "turn_number": 5}), (False, "wrong_turn"))

        copy = resolve_theoretical_duplication_trigger(watcher, evt)
        self.assertTrue(copy["is_token"])
        self.assertEqual(copy["controller"], "p1")
        self.assertEqual(copy["copy_of_permanent_id"], "op-c1")


if __name__ == "__main__":
    unittest.main()
