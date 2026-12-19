"""Tests for the ``p2-b39`` shared-mechanic family."""
from __future__ import annotations

import unittest

from quorune.rules.p2_b39 import (
    FAMILY_CARDS,
    FAMILY_ID,
    HandSizeModifier,
    OONA_FAERIE_ROGUE_TOKEN,
    PARAPET_THRASHER_MODES,
    ParapetThrasherTurnState,
    PredatorsHourExiledCard,
    apply_predators_hour_grant,
    available_parapet_thrasher_modes,
    can_cast_patron_with_offering,
    can_play_predators_hour_exiled_card,
    compute_effective_max_hand_size,
    compute_rat_offering_cost,
    oros_trigger_fires,
    parapet_thrasher_trigger_batches,
    parting_thoughts_counter_count,
    predators_hour_public_view,
    resolve_oona_ability,
    resolve_oros_trigger,
    resolve_parapet_thrasher_trigger,
    resolve_parting_thoughts,
    resolve_patron_nezumi_triggers,
    resolve_praetors_counsel,
    resolve_predators_hour_combat_damage,
    state_replay_hash,
    validate_oona_activation,
    validate_parting_thoughts_target,
)


class P2B39Tests(unittest.TestCase):
    def test_p2_b39_family_metadata(self) -> None:
        self.assertEqual(FAMILY_ID, "p2-b39")
        self.assertEqual(
            FAMILY_CARDS,
            (
                "Oona, Queen of the Fae",
                "Oros, the Avenger",
                "Parapet Thrasher",
                "Parting Thoughts",
                "Patron of the Nezumi",
                "Praetor's Counsel",
                "Predators' Hour",
            ),
        )

    def test_oona_queen_of_the_fae(self) -> None:
        seats = ("p1", "p2", "p3")
        # Activation targets opponent (not self), color is chosen at resolution.
        self.assertEqual(validate_oona_activation("p1", "p2", seats, 3), (True, None))
        self.assertEqual(
            validate_oona_activation("p1", "p1", seats, 3),
            (False, "target_must_be_opponent"),
        )
        self.assertEqual(
            validate_oona_activation("p1", "p2", seats, -1),
            (False, "invalid_x_value"),
        )
        self.assertEqual(
            validate_oona_activation("p1", "p2", seats, True),
            (False, "invalid_x_value"),
        )
        self.assertEqual(
            validate_oona_activation("p1", "p2", seats, 2, target_has_hexproof=True),
            (False, "target_has_hexproof"),
        )

        # Invalid color at resolution.
        ok_bad, reason_bad, _ = resolve_oona_ability("oona-1", "p1", "p2", 2, (), "C")
        self.assertFalse(ok_bad)
        self.assertEqual(reason_bad, "invalid_chosen_color")

        # Resolution: multicolor card counts once, library shorter than X exiles all remaining.
        lib = [
            {"id": "c1", "colors": ["U", "B"]},
            {"id": "c2", "colors": ["R"]},
            {"id": "c3", "colors": ["B", "B"]},
            {"id": "c4", "colors": []},
        ]
        ok, status, res = resolve_oona_ability("oona-1", "p1", "p2", 6, lib, "b")
        self.assertTrue(ok)
        self.assertEqual(status, "resolved")
        self.assertEqual(len(res["exiled_cards"]), 4)
        self.assertEqual(res["remaining_library"], [])
        self.assertEqual(res["matching_count"], 2)
        self.assertEqual(len(res["tokens_created"]), 2)
        for tok in res["tokens_created"]:
            self.assertEqual(tok["controller"], "p1")
            self.assertEqual(tok["name"], OONA_FAERIE_ROGUE_TOKEN["name"])
            self.assertEqual(tok["power"], 1)
            self.assertEqual(tok["toughness"], 1)
            self.assertEqual(tok["colors"], ("U", "B"))
            self.assertEqual(tok["keywords"], ("Flying",))

    def test_oros_the_avenger(self) -> None:
        self.assertTrue(
            oros_trigger_fires({"is_combat_damage": True, "target_type": "player", "amount": 6})
        )
        self.assertFalse(
            oros_trigger_fires({"is_combat_damage": False, "target_type": "player", "amount": 3})
        )
        self.assertFalse(
            oros_trigger_fires({"is_combat_damage": True, "target_type": "planeswalker", "amount": 6})
        )

        creatures = [
            {"id": "oros", "colors": ["R", "W", "B"]},
            {"id": "white_knight", "colors": ["W"]},
            {"id": "azorius", "colors": ["W", "U"]},
            {"id": "goblin", "colors": ["R"]},
            {"id": "golem", "colors": []},
            {"id": "prevented", "colors": ["G"], "damage_prevented": True},
        ]
        declined = resolve_oros_trigger("oros-1", "p1", creatures, paid_cost=False)
        self.assertEqual(declined["status"], "declined")
        self.assertEqual(declined["damage_events"], [])

        paid = resolve_oros_trigger(
            "oros-1", "p1", creatures, paid_cost=True, oros_has_lifelink=True
        )
        self.assertEqual(paid["status"], "resolved")
        hit_ids = [ev["target_id"] for ev in paid["damage_events"]]
        self.assertEqual(hit_ids, ["goblin", "golem"])
        self.assertEqual(paid["life_gain"], 6)

    def test_parapet_thrasher(self) -> None:
        seats = ("p1", "p2", "p3", "p4")
        events = [
            {
                "is_combat_damage": True,
                "amount": 4,
                "source_controller": "p1",
                "source_subtypes": ("Dragon",),
                "target_player": "p2",
            },
            {
                "is_combat_damage": True,
                "amount": 5,
                "source_controller": "p1",
                "source_subtypes": ("Dragon",),
                "target_player": "p2",
            },
            {
                "is_combat_damage": True,
                "amount": 3,
                "source_controller": "p1",
                "source_subtypes": ("Goblin",),
                "target_player": "p3",
            },
            {
                "is_combat_damage": True,
                "amount": 4,
                "source_controller": "p1",
                "source_subtypes": ("Dragon",),
                "target_player": "p4",
            },
        ]
        self.assertEqual(parapet_thrasher_trigger_batches(events, "p1", seats), ("p2", "p4"))

        st = ParapetThrasherTurnState(source_ref="pt-1", controller="p1", turn_number=5)
        self.assertEqual(available_parapet_thrasher_modes(st), PARAPET_THRASHER_MODES)

        # Round-trip & closed schema check.
        self.assertEqual(ParapetThrasherTurnState.from_dict(st.to_dict()), st)
        self.assertEqual(
            state_replay_hash(st.to_dict()),
            state_replay_hash(ParapetThrasherTurnState.from_dict(st.to_dict()).to_dict()),
        )
        with self.assertRaises(ValueError):
            bad = st.to_dict()
            bad["unexpected"] = 1
            ParapetThrasherTurnState.from_dict(bad)

        # Mode 1: destroy artifact controlled by damaged opponent.
        st, status, out = resolve_parapet_thrasher_trigger(
            st,
            damaged_opponent="p2",
            seats=seats,
            chosen_mode="destroy_artifact",
            target_artifact={"id": "sol-ring", "is_artifact": True, "controller": "p2"},
        )
        self.assertEqual(status, "resolved")
        self.assertTrue(out["destroyed"])

        # Duplicate mode rejected this turn.
        st_same, status_dup, _ = resolve_parapet_thrasher_trigger(
            st,
            damaged_opponent="p2",
            seats=seats,
            chosen_mode="destroy_artifact",
            target_artifact={"id": "other", "is_artifact": True, "controller": "p2"},
        )
        self.assertEqual(status_dup, "mode_already_chosen_this_turn")
        self.assertEqual(st_same, st)

        # Mode 2: 4 damage to each OTHER opponent (not controller, not damaged_opponent).
        st, status, out = resolve_parapet_thrasher_trigger(
            st,
            damaged_opponent="p2",
            seats=seats,
            chosen_mode="damage_other_opponents",
        )
        self.assertEqual(status, "resolved")
        self.assertEqual(
            [(e["target_player"], e["amount"]) for e in out["damage_events"]],
            [("p3", 4), ("p4", 4)],
        )

        # Mode 3: exile top card for impulse play this turn.
        st, status, out = resolve_parapet_thrasher_trigger(
            st,
            damaged_opponent="p2",
            seats=seats,
            chosen_mode="impulse_exile",
            controller_library=[{"id": "top-1"}, {"id": "top-2"}],
        )
        self.assertEqual(status, "resolved")
        self.assertEqual(out["exiled_card"], {"id": "top-1"})
        self.assertEqual(out["play_grant"]["expires_turn"], 5)
        self.assertTrue(out["play_grant"]["respects_timing_rules"])

        # 4th trigger in same turn: no modes left, removed from stack.
        st_after, status_4, out_4 = resolve_parapet_thrasher_trigger(
            st,
            damaged_opponent="p3",
            seats=seats,
            chosen_mode="impulse_exile",
        )
        self.assertEqual(status_4, "no_modes_available")
        self.assertTrue(out_4["removed_from_stack"])
        self.assertEqual(st_after, st)

    def test_parting_thoughts(self) -> None:
        # SBA cancels equal +1/+1 and -1/-1 counters, counts all other kinds.
        creature = {
            "id": "cr-1",
            "is_creature": True,
            "controller": "p2",
            "counters": {"+1/+1": 3, "-1/-1": 2, "shield": 1, "age": 2},
            "auras": ["aura-1"],
        }
        self.assertEqual(parting_thoughts_counter_count(creature), 4)

        ok, status, out = resolve_parting_thoughts("pt-spell", "p1", creature)
        self.assertTrue(ok)
        self.assertEqual(status, "resolved")
        self.assertTrue(out["destroyed"])
        self.assertEqual(out["draw_cards"], 4)
        self.assertEqual(out["lose_life"], 4)

        # Zero counters legal: draw 0, lose 0.
        ok0, _, out0 = resolve_parting_thoughts(
            "pt-spell-0", "p1", {"id": "cr-0", "is_creature": True, "controller": "p2"}
        )
        self.assertTrue(ok0)
        self.assertEqual(out0["draw_cards"], 0)
        self.assertEqual(out0["lose_life"], 0)

        # Indestructible: not destroyed, still draws X and loses X life.
        ok_ind, _, out_ind = resolve_parting_thoughts(
            "pt-spell-ind",
            "p1",
            {
                "id": "cr-ind",
                "is_creature": True,
                "controller": "p2",
                "indestructible": True,
                "counters": {"divinity": 1, "+1/+1": 2},
            },
        )
        self.assertTrue(ok_ind)
        self.assertFalse(out_ind["destroyed"])
        self.assertEqual(out_ind["draw_cards"], 3)
        self.assertEqual(out_ind["lose_life"], 3)

        # Hexproof opponent creature illegal.
        self.assertEqual(
            validate_parting_thoughts_target(
                {"id": "cr-h", "is_creature": True, "controller": "p2", "hexproof": True},
                "p1",
            ),
            (False, "target_has_hexproof"),
        )

    def test_patron_of_the_nezumi(self) -> None:
        # CR 702.48a offering cost calculations.
        self.assertEqual(compute_rat_offering_cost({"generic": 1, "B": 1}), {"generic": 4, "B": 1})
        self.assertEqual(compute_rat_offering_cost({"B": 3}), {"generic": 4, "B": 0})
        self.assertEqual(compute_rat_offering_cost({"generic": 2, "R": 1}), {"generic": 2, "B": 2})
        self.assertEqual(compute_rat_offering_cost({"generic": 5, "B": 3}), {"generic": 0, "B": 0})

        self.assertEqual(
            can_cast_patron_with_offering({"type_line": "Creature — Rat Rogue"}),
            (True, None),
        )
        self.assertEqual(
            can_cast_patron_with_offering({"type_line": "Creature — Elf"}),
            (False, "not_a_rat"),
        )

        # Simultaneous board wipe including Patron itself still triggers for opponent permanents.
        events = [
            {"id": "patron-1", "from_zone": "battlefield", "to_zone": "graveyard", "is_permanent": True, "owner": "p1"},
            {"id": "opp-c1", "from_zone": "battlefield", "to_zone": "graveyard", "is_permanent": True, "owner": "p2"},
            {"id": "opp-art", "from_zone": "battlefield", "to_zone": "graveyard", "is_permanent": True, "owner": "p2"},
            {"id": "opp-tok", "from_zone": "battlefield", "to_zone": "graveyard", "is_permanent": True, "owner": "p3"},
            {"id": "opp-mill", "from_zone": "library", "to_zone": "graveyard", "is_permanent": True, "owner": "p2"},
            {"id": "opp-sorc", "from_zone": "stack", "to_zone": "graveyard", "is_permanent": False, "owner": "p3"},
        ]
        res = resolve_patron_nezumi_triggers("p1", events, source_id="patron-1")
        self.assertTrue(res["patron_died_in_batch"])
        self.assertEqual(res["trigger_count"], 3)
        self.assertEqual(res["life_loss_by_opponent"], {"p2": 2, "p3": 1})

    def test_praetors_counsel(self) -> None:
        res = resolve_praetors_counsel(
            "pc-1",
            "p1",
            graveyard=[{"id": "g1"}, {"id": "g2"}],
            hand=[{"id": "h1"}],
            timestamp=10,
        )
        self.assertEqual(res["new_graveyard"], [])
        self.assertEqual([c["id"] for c in res["new_hand"]], ["h1", "g1", "g2"])
        self.assertTrue(res["exiled_self"])
        pc_mod = res["hand_size_modifier"]
        self.assertEqual(HandSizeModifier.from_dict(pc_mod.to_dict()), pc_mod)

        # 2011-06-01 timestamp ordering: Null Profusion (set 2) BEFORE Counsel -> no max.
        null_early = HandSizeModifier(source_ref="np-1", kind="set", value=2, timestamp=5)
        self.assertIsNone(compute_effective_max_hand_size([pc_mod, null_early]))

        # Null Profusion (set 2) AFTER Counsel -> 2.
        null_late = HandSizeModifier(source_ref="np-2", kind="set", value=2, timestamp=15)
        self.assertEqual(compute_effective_max_hand_size([pc_mod, null_late]), 2)

        # Delta modifier after Counsel has no effect.
        delta_late = HandSizeModifier(source_ref="d-1", kind="delta", value=-3, timestamp=12)
        self.assertIsNone(compute_effective_max_hand_size([pc_mod, delta_late]))

    def test_predators_hour(self) -> None:
        creatures = [
            {"id": "c1", "controller": "p1", "is_creature": True},
            {"id": "c2", "controller": "p2", "is_creature": True},
        ]
        grant = apply_predators_hour_grant("ph-1", "p1", creatures, turn_number=3)
        self.assertEqual(grant["affected_creature_ids"], ("c1",))
        self.assertEqual(grant["granted_keyword"], "Menace")
        self.assertEqual(grant["expires_turn"], 3)

        # Creature that wasn't controlled at resolution doesn't trigger.
        none_ex, unchanged = resolve_predators_hour_combat_damage(
            grant, "late-creature", "p2", [{"id": "opp-top"}]
        )
        self.assertIsNone(none_ex)
        self.assertEqual(len(unchanged), 1)

        # Granted creature exiles top card face down.
        exiled, rem = resolve_predators_hour_combat_damage(
            grant, "c1", "p2", [{"id": "opp-top"}, {"id": "opp-next"}]
        )
        assert exiled is not None
        self.assertEqual(rem, [{"id": "opp-next"}])
        self.assertEqual(PredatorsHourExiledCard.from_dict(exiled.to_dict()), exiled)

        # Privacy: controller sees card; owner/opponents do not.
        ctrl_view = predators_hour_public_view(exiled, "p1", {"name": "Counterspell"})
        self.assertTrue(ctrl_view["visible_to_viewer"])
        self.assertEqual(ctrl_view["card_id"], "opp-top")
        self.assertEqual(ctrl_view["card_info"], {"name": "Counterspell"})

        owner_view = predators_hour_public_view(exiled, "p2", {"name": "Counterspell"})
        self.assertFalse(owner_view["visible_to_viewer"])
        self.assertIsNone(owner_view["card_id"])
        self.assertIsNone(owner_view["card_info"])

        # Timing and cost rules (2021-11-19 ruling).
        self.assertEqual(
            can_play_predators_hour_exiled_card(
                exiled,
                "p2",
                is_active_player=True,
                is_main_phase=True,
                stack_empty=True,
                mana_available=5,
                mana_cost_total=2,
            ),
            (False, "not_permitted_player"),
        )
        self.assertEqual(
            can_play_predators_hour_exiled_card(
                exiled,
                "p1",
                is_land=True,
                is_active_player=True,
                is_main_phase=True,
                stack_empty=True,
                land_plays_remaining=0,
            ),
            (False, "no_land_plays_remaining"),
        )
        self.assertEqual(
            can_play_predators_hour_exiled_card(
                exiled,
                "p1",
                is_land=True,
                is_active_player=True,
                is_main_phase=True,
                stack_empty=True,
                land_plays_remaining=1,
            ),
            (True, None),
        )
        self.assertEqual(
            can_play_predators_hour_exiled_card(
                exiled,
                "p1",
                is_land=False,
                has_instant_timing=True,
                mana_available=1,
                mana_cost_total=2,
            ),
            (False, "insufficient_mana"),
        )
        self.assertEqual(
            can_play_predators_hour_exiled_card(
                exiled,
                "p1",
                is_land=False,
                has_instant_timing=True,
                mana_available=2,
                mana_cost_total=2,
            ),
            (True, None),
        )


if __name__ == "__main__":
    unittest.main()
