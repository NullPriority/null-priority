"""Tests for the ``p2-b33-control-steal`` shared-mechanic family."""
from __future__ import annotations

import unittest

from quorune.rules.p2_b33_control_steal import (
    CLUE_TOKEN_DEFINITION,
    FAMILY_CARDS,
    FAMILY_ID,
    apply_humiliator_layer_pt,
    can_be_forced_to_block,
    confiscation_coup_energy_cost,
    count_controlled_artifacts,
    handle_multiplayer_departure_control,
    is_legal_confiscation_coup_target,
    is_legal_domineering_creature_target,
    resolve_confiscation_coup,
    resolve_disorder_end_step_return,
    resolve_disorder_in_the_court,
    resolve_domineering_will,
    resolve_dreamborn_muse_upkeep,
    resolve_espers_to_magicite_exile,
    resolve_espers_to_magicite_reflexive,
    resolve_vedalken_humiliator,
    should_trigger_vedalken_humiliator,
    state_replay_hash,
    validate_disorder_targets,
)


class P2B33ControlStealTests(unittest.TestCase):
    def test_p2_b33_control_steal_family_metadata_and_replay_hash(self) -> None:
        self.assertEqual(FAMILY_ID, "p2-b33-control-steal")
        self.assertEqual(len(FAMILY_CARDS), 6)
        h1 = state_replay_hash({"b": 2, "a": 1})
        h2 = state_replay_hash({"a": 1, "b": 2})
        self.assertEqual(h1, h2)

    def test_vedalken_humiliator_metalcraft_snapshot_and_layers(self) -> None:
        board = [
            {"id": "a1", "controller": "p1", "type_line": "Artifact", "zone": "battlefield"},
            {"id": "a2", "controller": "p1", "type_line": "Artifact Creature", "zone": "battlefield"},
            {"id": "a3", "controller": "p1", "type_line": "Artifact — Equipment", "zone": "battlefield"},
            {"id": "own_c", "controller": "p1", "type_line": "Creature — Wizard", "zone": "battlefield"},
            {"id": "op2_c", "controller": "p2", "type_line": "Creature — Dragon", "zone": "battlefield"},
            {"id": "op3_c", "controller": "p3", "type_line": "Creature — Angel", "zone": "battlefield"},
        ]
        self.assertEqual(count_controlled_artifacts(board, "p1"), 3)
        self.assertTrue(should_trigger_vedalken_humiliator(board, "p1"))
        eff = resolve_vedalken_humiliator("vh-1", "p1", board, timestamp=10)
        self.assertIsNotNone(eff)
        assert eff is not None
        # Affects ALL opponents' creatures, not just defending player's, and not own.
        self.assertEqual(eff.affected_creature_ids, ("op2_c", "op3_c"))
        self.assertTrue(eff.layer_6_lose_all_abilities)
        self.assertEqual((eff.layer_7b_base_power, eff.layer_7b_base_toughness), (1, 1))
        # Layer 7c/7d modifiers apply on top of 1/1 base.
        self.assertEqual(
            apply_humiliator_layer_pt(eff, "op2_c", 5, 5, pt_modifiers=(2, 0), counters_pt=(1, 1)),
            (4, 2),
        )
        # Later 7b setter overrides 1/1.
        self.assertEqual(
            apply_humiliator_layer_pt(eff, "op2_c", 5, 5, later_7b_override=(4, 4), counters_pt=(1, 1)),
            (5, 5),
        )
        # Creature entering later is unaffected.
        self.assertEqual(apply_humiliator_layer_pt(eff, "late_c", 3, 6), (3, 6))
        # Failing intervening-if on resolution -> None.
        self.assertIsNone(resolve_vedalken_humiliator("vh-2", "p1", board[1:]))

    def test_confiscation_coup_energy_and_control_change(self) -> None:
        self.assertFalse(is_legal_confiscation_coup_target(None))
        self.assertFalse(
            is_legal_confiscation_coup_target({"id": "l1", "type_line": "Land", "zone": "battlefield"})
        )
        # Fizzle gives zero energy.
        fizz = resolve_confiscation_coup(
            "cc-1", "p1", {"id": "l1", "type_line": "Land", "zone": "battlefield"}, starting_energy=2
        )
        self.assertTrue(fizz["fizzled"])
        self.assertEqual(fizz["energy_gained"], 0)
        self.assertEqual(fizz["ending_energy"], 2)

        # Gains 4 energy, combines with existing energy to pay MV 5.
        target = {"id": "c1", "type_line": "Creature", "zone": "battlefield", "mana_value": 5, "controller": "p2", "owner": "p2"}
        res = resolve_confiscation_coup("cc-2", "p1", target, starting_energy=1, pay_energy=True)
        self.assertFalse(res["fizzled"])
        self.assertTrue(res["gained_control"])
        self.assertEqual(res["energy_gained"], 4)
        self.assertEqual(res["energy_paid"], 5)
        self.assertEqual(res["ending_energy"], 0)
        self.assertEqual(res["new_controller"], "p1")
        self.assertFalse(res["reflexive"])

        # Token non-copy has MV 0, can pay 0 to steal.
        tok = {"id": "t1", "type_line": "Artifact", "zone": "battlefield", "is_token": True, "is_copy": False, "mana_value": 9, "controller": "p2", "owner": "p2"}
        self.assertEqual(confiscation_coup_energy_cost(tok), 0)
        tok_res = resolve_confiscation_coup("cc-3", "p1", tok, starting_energy=0, pay_energy=True)
        self.assertTrue(tok_res["gained_control"])
        self.assertEqual(tok_res["energy_paid"], 0)
        self.assertEqual(tok_res["ending_energy"], 4)

        # Multiplayer leave-game semantics.
        self.assertEqual(handle_multiplayer_departure_control("p2", "p1", "p2"), "leaves_game")
        self.assertEqual(handle_multiplayer_departure_control("p2", "p1", "p1"), "revert_to_owner")
        self.assertEqual(handle_multiplayer_departure_control("p2", "p1", "p3"), "unchanged")

    def test_disorder_in_the_court_exile_investigate_and_return(self) -> None:
        c1 = {"id": "c1", "type_line": "Creature", "zone": "battlefield", "owner": "p2", "is_token": False}
        t1 = {"id": "t1", "type_line": "Creature", "zone": "battlefield", "owner": "p3", "is_token": True}
        self.assertEqual(validate_disorder_targets(2, [c1, t1]), (True, None))
        self.assertEqual(validate_disorder_targets(2, [c1, c1])[0], False)

        # Partial fizzle still investigates X times.
        dead = {"id": "c2", "type_line": "Creature", "zone": "graveyard", "owner": "p2"}
        res = resolve_disorder_in_the_court("dc-1", "p1", 2, [c1, dead])
        self.assertFalse(res["fizzled"])
        self.assertEqual(res["exiled_ids"], ("c1",))
        self.assertEqual(res["clues_created"], 2)
        self.assertEqual(res["clue_token"]["name"], CLUE_TOKEN_DEFINITION["name"])

        # All targets illegal when X > 0 -> fizzle (0 Clues).
        fizz = resolve_disorder_in_the_court("dc-2", "p1", 1, [dead])
        self.assertTrue(fizz["fizzled"])
        self.assertEqual(fizz["clues_created"], 0)

        # Token exiled does not return; nontoken returns tapped under owner's control.
        both = resolve_disorder_in_the_court("dc-3", "p1", 2, [c1, t1])
        self.assertEqual(len(both["return_at_end_step"]), 1)
        returned = resolve_disorder_end_step_return(both["return_at_end_step"], ["c1"])
        self.assertEqual(returned, [{"id": "c1", "zone": "battlefield", "controller": "p2", "owner": "p2", "tapped": True}])

    def test_domineering_will_targets_and_blocking_rule(self) -> None:
        c_ok = {"id": "c1", "type_line": "Creature", "zone": "battlefield", "attacking": False}
        c_atk = {"id": "c2", "type_line": "Creature", "zone": "battlefield", "attacking": True}
        self.assertTrue(is_legal_domineering_creature_target(c_ok))
        self.assertFalse(is_legal_domineering_creature_target(c_atk))

        res = resolve_domineering_will("dw-1", "p1", [c_ok, c_atk])
        self.assertFalse(res["fizzled"])
        self.assertEqual(res["affected_creature_ids"], ("c1",))
        self.assertFalse(res["grants_haste"])
        self.assertEqual(res["duration"], "until_end_of_turn")

        with self.assertRaises(ValueError):
            resolve_domineering_will("dw-2", "p1", [c_ok, c_ok])

        self.assertTrue(can_be_forced_to_block({"tapped": False, "cant_block": False}, attackers_targeting_controller_or_pw=1))
        self.assertFalse(can_be_forced_to_block({"tapped": True}, attackers_targeting_controller_or_pw=1))
        self.assertFalse(can_be_forced_to_block({"cant_block": True}, attackers_targeting_controller_or_pw=1))
        self.assertFalse(can_be_forced_to_block({}, attackers_targeting_controller_or_pw=0))
        self.assertFalse(can_be_forced_to_block({}, attackers_targeting_controller_or_pw=1, has_blocking_cost=True))

    def test_dreamborn_muse_upkeep_mill(self) -> None:
        res = resolve_dreamborn_muse_upkeep("dm-1", "p2", 4, ("k1", "k2", "k3"))
        self.assertEqual(res["requested_mill"], 4)
        self.assertEqual(res["actual_mill"], 3)
        self.assertEqual(res["milled_cards"], ("k1", "k2", "k3"))
        self.assertEqual(res["remaining_library"], ())
        self.assertFalse(res["causes_empty_library_loss"])

    def test_espers_to_magicite_exile_and_reflexive_copy(self) -> None:
        gys = {
            "p1": [{"id": "own_c", "name": "Own Creature", "type_line": "Creature"}],
            "p2": [
                {"id": "op_c", "name": "Bahamut", "type_line": "Creature — Dragon", "mana_cost": "{6}{W}", "mana_value": 7, "colors": ["W"], "abilities": ["When this enters, draw a card."]},
                {"id": "op_s", "name": "Opt", "type_line": "Instant"},
            ],
        }
        step1 = resolve_espers_to_magicite_exile("em-1", "p1", gys)
        self.assertTrue(step1["reflexive_trigger_pending"])
        self.assertEqual(len(step1["remaining_graveyards"]["p1"]), 1)
        self.assertEqual(len(step1["remaining_graveyards"]["p2"]), 0)
        self.assertEqual(len(step1["exiled_cards"]), 2)

        # Cannot target non-creature exiled card.
        bad = resolve_espers_to_magicite_reflexive("em-1", "p1", step1["exiled_cards"], "op_s")
        self.assertTrue(bad["fizzled"])
        # May choose no target.
        none_res = resolve_espers_to_magicite_reflexive("em-1", "p1", step1["exiled_cards"], None)
        self.assertFalse(none_res["fizzled"])
        self.assertFalse(none_res["token_created"])
        # Valid creature target creates artifact-only token copy with ETB abilities preserved.
        ok = resolve_espers_to_magicite_reflexive("em-1", "p1", step1["exiled_cards"], "op_c")
        self.assertTrue(ok["token_created"])
        self.assertEqual(ok["token"]["types"], ("Artifact",))
        self.assertEqual(ok["token"]["copiable_type_override"], ("Artifact",))
        self.assertEqual(ok["token"]["abilities"], ["When this enters, draw a card."])
        self.assertFalse(ok["token"]["copies_prior_state"])
        self.assertTrue(ok["token"]["copies_etb_abilities"])


if __name__ == "__main__":
    unittest.main()
