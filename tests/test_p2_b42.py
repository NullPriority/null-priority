"""Tests for the ``p2-b42`` Commander staple batch."""

from __future__ import annotations

import unittest

from quorune.rules.p2_b42 import (
    FAMILY_CARDS,
    FAMILY_ID,
    SLIPPERY_BOGBONDER_KEYWORDS,
    SOLDIER_MODE_BUFF,
    SOLDIER_MODE_CREATE,
    SOLDIER_TOKEN_DEFINITION,
    SPECTACULAR_SHOWDOWN_MANA_COST,
    SPECTACULAR_SHOWDOWN_MANA_VALUE,
    SPECTACULAR_SHOWDOWN_OVERLOAD_COST,
    CounterMove,
    GoadDirective,
    ShieldBrokerControlEffect,
    apply_shield_damage_replacement,
    apply_shield_destroy_replacement,
    can_sacrifice_with_shield,
    can_use_overload,
    compute_spectacular_showdown_cost,
    controls_a_commander,
    evaluate_goad_attack,
    evaluate_shield_broker_control,
    grants_demonstrate,
    is_legal_shield_broker_target,
    is_modified_creature,
    resolve_demonstrate_trigger,
    resolve_shared_trauma,
    resolve_shield_broker_etb,
    resolve_silkguard,
    resolve_slippery_bogbonder_etb,
    resolve_soldier_military_program,
    resolve_spectacular_showdown,
    seating_order_from,
    should_trigger_soldier_program,
    state_replay_hash,
)


class P2B42Tests(unittest.TestCase):
    def test_family_metadata_and_seating(self) -> None:
        self.assertEqual(FAMILY_ID, "p2-b42")
        self.assertEqual(len(FAMILY_CARDS), 7)
        self.assertEqual(
            seating_order_from(("p1", "p2", "p3", "p4"), "p3"),
            ("p3", "p4", "p1", "p2"),
        )
        with self.assertRaises(ValueError):
            seating_order_from((), "p1")
        with self.assertRaises(ValueError):
            seating_order_from(("p1", "p2"), "p9")

    # 1. Shared Trauma
    def test_shared_trauma_join_forces_mill(self) -> None:
        libs = {
            "p1": ["a1", "a2", "a3", "a4", "a5"],
            "p2": ["b1", "b2"],
            "p3": ["c1", "c2", "c3", "c4"],
        }
        res = resolve_shared_trauma(
            "st-1",
            ("p1", "p2", "p3"),
            "p2",
            {"p2": 1, "p3": 2, "p1": 1},
            libs,
        )
        self.assertEqual(res["join_forces_order"], ["p2", "p3", "p1"])
        self.assertEqual(res["total_mana_paid"], 4)
        self.assertEqual(res["milled_by_seat"]["p1"], ["a1", "a2", "a3", "a4"])
        self.assertEqual(res["remaining_libraries"]["p1"], ["a5"])
        # Library smaller than X mills all remaining cards.
        self.assertEqual(res["milled_by_seat"]["p2"], ["b1", "b2"])
        self.assertEqual(res["remaining_libraries"]["p2"], [])
        self.assertEqual(res["milled_by_seat"]["p3"], ["c1", "c2", "c3", "c4"])
        # Input not mutated.
        self.assertEqual(len(libs["p1"]), 5)
        # Deterministic replay hash.
        self.assertEqual(state_replay_hash(res), state_replay_hash(res))

    def test_shared_trauma_zero_and_validation(self) -> None:
        res = resolve_shared_trauma(
            "st-2",
            ("p1", "p2"),
            "p1",
            {},
            {"p1": ["a1"], "p2": ["b1"]},
        )
        self.assertEqual(res["total_mana_paid"], 0)
        self.assertEqual(res["milled_by_seat"]["p1"], [])
        with self.assertRaises(ValueError):
            resolve_shared_trauma("st-3", ("p1", "p2"), "p1", {"p1": -1}, {})
        with self.assertRaises(ValueError):
            resolve_shared_trauma("st-4", ("p1", "p2"), "p1", {"p9": 1}, {})
        with self.assertRaises(ValueError):
            resolve_shared_trauma("st-5", ("p1", "p2"), "p1", {"p1": True}, {})

    # 2. Shield Broker
    def test_shield_broker_targeting_and_control_duration(self) -> None:
        self.assertEqual(
            is_legal_shield_broker_target(
                {"id": "c1", "type_line": "Creature — Bear", "controller": "p2"}, "p1"
            ),
            (True, None),
        )
        self.assertEqual(
            is_legal_shield_broker_target(
                {"id": "c2", "type_line": "Legendary Creature", "controller": "p2", "is_commander": True},
                "p1",
            ),
            (False, "is_commander"),
        )
        self.assertEqual(
            is_legal_shield_broker_target(
                {"id": "c3", "type_line": "Creature — Elf", "controller": "p1"}, "p1"
            ),
            (False, "controlled_by_caster"),
        )
        self.assertEqual(
            is_legal_shield_broker_target(
                {"id": "a1", "type_line": "Artifact", "controller": "p2"}, "p1"
            ),
            (False, "not_a_creature"),
        )

        counters, effect = resolve_shield_broker_etb(
            "sb-1",
            "p1",
            {"id": "c1", "type_line": "Creature — Bear", "controller": "p2", "counters": {"+1/+1": 1}},
        )
        self.assertEqual(counters, {"+1/+1": 1, "shield": 1})
        self.assertEqual(ShieldBrokerControlEffect.from_dict(effect.to_dict()), effect)

        # Still has shield counter -> p1 still controls it.
        still = evaluate_shield_broker_control(effect, counters, target_in_combat=True)
        self.assertTrue(still["active"])
        self.assertEqual(still["current_controller"], "p1")
        self.assertFalse(still["removed_from_combat"])

        # Damage replaces with removing 1 shield counter.
        dmg = apply_shield_damage_replacement(counters, 5)
        self.assertEqual(dmg["damage_dealt"], 0)
        self.assertEqual(dmg["damage_prevented"], 5)
        self.assertTrue(dmg["shield_removed"])
        self.assertNotIn("shield", dmg["counters"])

        # Losing last shield counter during combat before damage removes from combat.
        lost = evaluate_shield_broker_control(
            effect, dmg["counters"], target_in_combat=True, combat_damage_assigned=False
        )
        self.assertFalse(lost["active"])
        self.assertEqual(lost["current_controller"], "p2")
        self.assertTrue(lost["removed_from_combat"])

    def test_shield_counter_rulings(self) -> None:
        # Unpreventable damage still deals damage and still removes 1 shield counter.
        res = apply_shield_damage_replacement({"shield": 2}, 4, unpreventable=True)
        self.assertEqual(res["damage_dealt"], 4)
        self.assertEqual(res["damage_prevented"], 0)
        self.assertTrue(res["shield_removed"])
        self.assertEqual(res["counters"], {"shield": 1})

        # Destroy replacement removes 1 shield counter.
        dest = apply_shield_destroy_replacement({"shield": 1})
        self.assertFalse(dest["destroyed"])
        self.assertEqual(dest["counters"], {})
        dest2 = apply_shield_destroy_replacement({})
        self.assertTrue(dest2["destroyed"])

        # Sacrifice is never prevented.
        self.assertTrue(can_sacrifice_with_shield({"shield": 3}))

    # 3. Silkguard
    def test_silkguard_counters_and_modified_hexproof(self) -> None:
        perms = [
            {"id": "c1", "type_line": "Creature — Elf", "controller": "p1", "counters": {}},
            {
                "id": "c2",
                "type_line": "Creature — Human",
                "controller": "p1",
                "counters": {},
                "attached_auras": [{"id": "opp-aura", "controller": "p2"}],
            },
            {
                "id": "c3",
                "type_line": "Creature — Goblin",
                "controller": "p1",
                "counters": {},
                "attached_equipment": [{"id": "opp-eq", "controller": "p2"}],
            },
            {"id": "c4", "type_line": "Creature — Wolf", "controller": "p1", "counters": {"-1/-1": 1}},
            {"id": "a1", "type_line": "Enchantment — Aura", "controller": "p1"},
            {"id": "e1", "type_line": "Artifact — Equipment", "controller": "p1"},
            {"id": "opp", "type_line": "Creature — Bear", "controller": "p2", "counters": {"+1/+1": 2}},
        ]
        # Opponent's Aura does NOT modify c2; opponent's Equipment DOES modify c3.
        self.assertFalse(is_modified_creature(perms[1], "p1"))
        self.assertTrue(is_modified_creature(perms[2], "p1"))
        self.assertTrue(is_modified_creature(perms[3], "p1"))

        res = resolve_silkguard("sg-1", "p1", 1, ["c1"], perms)
        self.assertEqual(res["countered_ids"], ["c1"])
        # c1 became modified after counter placement; c2 did not.
        self.assertEqual(res["hexproof_until_eot_ids"], ["c1", "c3", "c4", "a1", "e1"])
        with self.assertRaises(ValueError):
            resolve_silkguard("sg-2", "p1", 1, ["c1", "c2"], perms)
        with self.assertRaises(ValueError):
            resolve_silkguard("sg-3", "p1", 1, ["opp"], perms)

    # 4. Silverquill Lecturer
    def test_silverquill_lecturer_demonstrate(self) -> None:
        creature_spell = {
            "id": "sp-1",
            "name": "Hydra",
            "type_line": "Creature — Hydra",
            "x_value": 4,
            "kicked": True,
            "additional_costs": ["sacrifice_artifact"],
            "targets": [],
        }
        instant_spell = {"id": "sp-2", "name": "Opt", "type_line": "Instant"}
        self.assertTrue(grants_demonstrate(creature_spell, "p1", "p1"))
        self.assertFalse(grants_demonstrate(creature_spell, "p2", "p1"))
        self.assertFalse(grants_demonstrate(instant_spell, "p1", "p1"))

        # Declining to copy means opponent cannot copy either.
        declined = resolve_demonstrate_trigger(
            creature_spell, "p1", ("p1", "p2", "p3"), controller_copies=False, chosen_opponent="p2", opponent_copies=True
        )
        self.assertFalse(declined["controller_copied"])
        self.assertFalse(declined["opponent_copied"])
        self.assertEqual(declined["resolution_order"], ["original"])

        # Both copy -> opponent's copy resolves first, then controller's, then original.
        both = resolve_demonstrate_trigger(
            creature_spell, "p1", ("p1", "p2", "p3"), controller_copies=True, chosen_opponent="p2", opponent_copies=True
        )
        self.assertEqual(both["resolution_order"], ["opponent_copy", "controller_copy", "original"])
        opp_copy = both["stack_bottom_to_top"][2]
        self.assertEqual(opp_copy["controller"], "p2")
        self.assertEqual(opp_copy["x_value"], 4)
        self.assertTrue(opp_copy["kicked"])
        self.assertTrue(opp_copy["becomes_token_on_etb"])
        self.assertFalse(opp_copy["is_created_token"])

    # 5. Slippery Bogbonder
    def test_slippery_bogbonder_etb(self) -> None:
        self.assertEqual(SLIPPERY_BOGBONDER_KEYWORDS, ("Flash", "Hexproof"))
        creatures = [
            {"id": "c1", "type_line": "Creature — Elf", "controller": "p1", "counters": {"+1/+1": 3, "flying": 1}},
            {"id": "c2", "type_line": "Creature — Bear", "controller": "p1", "counters": {"+1/+1": 2}},
            {"id": "opp", "type_line": "Creature — Dragon", "controller": "p2", "counters": {"shield": 1}},
        ]
        # Can move 0 counters.
        zero = resolve_slippery_bogbonder_etb("sb-1", "p1", "c2", creatures)
        by_id = {c["id"]: c for c in zero["creatures"]}
        self.assertEqual(by_id["c2"]["counters"], {"+1/+1": 2, "hexproof": 1})

        # Can move from multiple creatures you control onto an opponent's creature.
        res = resolve_slippery_bogbonder_etb(
            "sb-2",
            "p1",
            "opp",
            creatures,
            [
                CounterMove("c1", "+1/+1", 2),
                CounterMove("c1", "flying", 1),
                {"from_creature_id": "c2", "counter_type": "+1/+1", "count": 2},
            ],
        )
        by_id = {c["id"]: c for c in res["creatures"]}
        self.assertEqual(by_id["c1"]["counters"], {"+1/+1": 1})
        self.assertEqual(by_id["c2"]["counters"], {})
        self.assertEqual(by_id["opp"]["counters"], {"shield": 1, "hexproof": 1, "+1/+1": 4, "flying": 1})

        # Cannot move counters from target to itself.
        with self.assertRaises(ValueError):
            resolve_slippery_bogbonder_etb(
                "sb-3", "p1", "c1", creatures, [CounterMove("c1", "+1/+1", 1)]
            )
        # Cannot move from opponent's creature.
        with self.assertRaises(ValueError):
            resolve_slippery_bogbonder_etb(
                "sb-4", "p1", "c1", creatures, [CounterMove("opp", "shield", 1)]
            )

    # 6. SOLDIER Military Program
    def test_soldier_military_program(self) -> None:
        self.assertTrue(should_trigger_soldier_program("beginning_of_combat", "p1", "p1"))
        self.assertFalse(should_trigger_soldier_program("beginning_of_combat", "p2", "p1"))
        self.assertFalse(should_trigger_soldier_program("declare_attackers", "p1", "p1"))

        no_cmdr = [
            {"id": "s1", "type_line": "Creature — Soldier", "controller": "p1"},
            {"id": "s2", "type_line": "Creature — Human Soldier", "controller": "p1"},
            {"id": "e1", "type_line": "Creature — Elf", "controller": "p1"},
        ]
        self.assertFalse(controls_a_commander(no_cmdr, "p1"))
        with self.assertRaises(ValueError):
            resolve_soldier_military_program(
                "smp-1", "p1", [SOLDIER_MODE_CREATE, SOLDIER_MODE_BUFF], no_cmdr, buff_target_ids=["s1"]
            )
        one = resolve_soldier_military_program(
            "smp-2", "p1", [SOLDIER_MODE_BUFF], no_cmdr, buff_target_ids=["s1", "s2"]
        )
        self.assertEqual(one["buffed_soldier_ids"], ["s1", "s2"])
        self.assertEqual(one["tokens_created"], [])

        # Controlling another player's commander still enables choosing both modes.
        with_cmdr = no_cmdr + [
            {"id": "cmdr", "type_line": "Legendary Creature", "controller": "p1", "owner": "p2", "is_commander": True}
        ]
        self.assertTrue(controls_a_commander(with_cmdr, "p1"))
        both = resolve_soldier_military_program(
            "smp-3", "p1", [SOLDIER_MODE_CREATE, SOLDIER_MODE_BUFF], with_cmdr, buff_target_ids=["s1"]
        )
        self.assertEqual(len(both["tokens_created"]), 1)
        self.assertEqual(both["tokens_created"][0]["token"]["name"], SOLDIER_TOKEN_DEFINITION["name"])
        self.assertEqual(both["buffed_soldier_ids"], ["s1"])

        # Illegal non-soldier buff target.
        with self.assertRaises(ValueError):
            resolve_soldier_military_program("smp-4", "p1", [SOLDIER_MODE_BUFF], with_cmdr, buff_target_ids=["e1"])

    # 7. Spectacular Showdown
    def test_spectacular_showdown_targeted_and_overload(self) -> None:
        self.assertEqual(SPECTACULAR_SHOWDOWN_MANA_COST, "{1}{R}")
        self.assertEqual(SPECTACULAR_SHOWDOWN_MANA_VALUE, 2)
        self.assertEqual(SPECTACULAR_SHOWDOWN_OVERLOAD_COST, "{4}{R}{R}{R}")
        self.assertFalse(can_use_overload(without_paying_mana_cost=True))
        self.assertTrue(can_use_overload(without_paying_mana_cost=False))

        cost = compute_spectacular_showdown_cost(overloaded=True, cost_increases=1, cost_reductions=2)
        self.assertEqual(cost["total_cost"], "{3}{R}{R}{R}")
        self.assertEqual(cost["mana_value"], 2)

        creatures = [
            {"id": "c1", "type_line": "Creature — Goblin", "controller": "p2"},
            {"id": "c2", "type_line": "Creature — Elf", "controller": "p2", "keywords": ["hexproof"]},
            {"id": "c3", "type_line": "Creature — Knight", "controller": "p3", "keywords": ["protection from red"]},
            {"id": "c4", "type_line": "Creature — Wall", "controller": "p2", "prevent_counters": True},
        ]
        # Non-overloaded cannot target hexproof or protection from red.
        with self.assertRaises(ValueError):
            resolve_spectacular_showdown("ss-1", "p1", creatures, overloaded=False, target_id="c2")
        with self.assertRaises(ValueError):
            resolve_spectacular_showdown("ss-2", "p1", creatures, overloaded=False, target_id="c3")

        # Overloaded affects hexproof and protection from red, skips c4 (no counter placed -> not goaded).
        res = resolve_spectacular_showdown("ss-3", "p1", creatures, overloaded=True)
        self.assertEqual(res["counter_added_ids"], ["c1", "c2", "c3"])
        self.assertEqual(res["goaded_ids"], ["c1", "c2", "c3"])

        # Cannot overload for free.
        with self.assertRaises(ValueError):
            resolve_spectacular_showdown(
                "ss-4", "p1", creatures, overloaded=True, without_paying_mana_cost=True
            )

        # Goad evaluation.
        directive = GoadDirective(goaded_by="p1", creature_id="c1", until_next_turn_of="p1")
        self.assertEqual(
            evaluate_goad_attack(directive, "p1", ("p1", "p3")),
            (False, "must_attack_other_player_if_able"),
        )
        self.assertEqual(
            evaluate_goad_attack(directive, "p3", ("p1", "p3")),
            (True, None),
        )
        self.assertEqual(
            evaluate_goad_attack(directive, "p1", ("p1",)),
            (True, None),
        )


if __name__ == "__main__":
    unittest.main()
