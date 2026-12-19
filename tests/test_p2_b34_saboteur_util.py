"""Tests for the ``p2-b34-saboteur-util`` shared-mechanic family."""
from __future__ import annotations

import unittest

from quorune.rules.p2_b34_saboteur_util import (
    DEEKAH_FRACTAL_TOKEN_DEFINITION,
    FAMILY_CARDS,
    FAMILY_ID,
    HEIDEGGER_SOLDIER_TOKEN_DEFINITION,
    activate_deekah_unblockable,
    apnap_order,
    can_block_fear,
    deekah_magecraft_batch,
    deekah_magecraft_triggers,
    expire_hunters_prowess_at_cleanup,
    fandaniel_life_loss_amount,
    fandaniel_surveil_triggers,
    guiltfeeder_triggers_unblocked,
    heidegger_end_step_token_count,
    heidegger_soldier_count,
    hunters_prowess_combat_damage_draw,
    is_legal_deekah_unblockable_target,
    is_legal_heidegger_pump_target,
    is_legal_hunters_prowess_target,
    opponent_turn_order,
    resolve_deekah_magecraft,
    resolve_fandaniel_end_step,
    resolve_fandaniel_surveil,
    resolve_guiltfeeder_trigger,
    resolve_heidegger_combat_trigger,
    resolve_heidegger_end_step,
    resolve_hunters_prowess,
    state_replay_hash,
)


class P2B34SaboteurUtilTests(unittest.TestCase):
    def test_p2_b34_saboteur_util_family_metadata_and_turn_order(self) -> None:
        self.assertEqual(FAMILY_ID, "p2-b34-saboteur-util")
        self.assertEqual(len(FAMILY_CARDS), 5)
        self.assertEqual(
            apnap_order(("p1", "p2", "p3", "p4"), "p2"),
            ("p2", "p3", "p4", "p1"),
        )
        self.assertEqual(
            opponent_turn_order(("p1", "p2", "p3", "p4"), "p2", "p2"),
            ("p3", "p4", "p1"),
        )

    def test_deekah_magecraft_cast_and_copy_rulings(self) -> None:
        cast_instant = {
            "controller": "p1",
            "event_kind": "cast_spell",
            "type_line": "Instant",
            "mana_value": 2,
            "spell_ref": "opt-1",
        }
        copy_on_stack = {
            "controller": "p1",
            "event_kind": "copy_spell",
            "zone": "stack",
            "type_line": "Sorcery",
            "mana_value": 4,
            "spell_ref": "copy-1",
        }
        copy_in_exile = {
            "controller": "p1",
            "event_kind": "copy_spell",
            "zone": "exile",
            "type_line": "Instant",
            "mana_value": 3,
            "spell_ref": "card-copy-1",
        }
        creature_cast = {
            "controller": "p1",
            "event_kind": "cast_spell",
            "type_line": "Creature — Wizard",
            "mana_value": 3,
        }
        opponent_cast = {
            "controller": "p2",
            "event_kind": "cast_spell",
            "type_line": "Instant",
            "mana_value": 1,
        }

        self.assertTrue(deekah_magecraft_triggers(cast_instant, "p1"))
        self.assertTrue(deekah_magecraft_triggers(copy_on_stack, "p1"))
        self.assertFalse(deekah_magecraft_triggers(copy_in_exile, "p1"))
        self.assertFalse(deekah_magecraft_triggers(creature_cast, "p1"))
        self.assertFalse(deekah_magecraft_triggers(opponent_cast, "p1"))

        batch = deekah_magecraft_batch(
            "deekah-1",
            "p1",
            [cast_instant, copy_on_stack, copy_on_stack, copy_in_exile, creature_cast, opponent_cast],
        )
        self.assertEqual(len(batch), 3)
        self.assertEqual([b["plus_one_counters"] for b in batch], [2, 4, 4])
        self.assertEqual(batch[0]["token"]["name"], DEEKAH_FRACTAL_TOKEN_DEFINITION["name"])
        self.assertEqual(batch[0]["token"]["characteristics"]["colors"], ["G", "U"])
        self.assertEqual(batch[0]["token"]["characteristics"]["power"], "0")
        self.assertEqual(batch[0]["token"]["characteristics"]["toughness"], "0")

        non_trigger = resolve_deekah_magecraft("deekah-1", "p1", copy_in_exile)
        self.assertFalse(non_trigger["triggered"])
        self.assertEqual(non_trigger["quantity"], 0)

    def test_deekah_unblockable_targets_only_creature_tokens(self) -> None:
        token_creature = {"id": "tok-1", "is_creature": True, "is_token": True}
        nontoken_creature = {"id": "cre-1", "is_creature": True, "is_token": False}
        treasure_token = {"id": "tr-1", "is_creature": False, "is_token": True}

        self.assertEqual(is_legal_deekah_unblockable_target(token_creature), (True, None))
        self.assertEqual(is_legal_deekah_unblockable_target(nontoken_creature), (False, "not_a_token"))
        self.assertEqual(is_legal_deekah_unblockable_target(treasure_token), (False, "not_a_creature"))

        ok = activate_deekah_unblockable("deekah-1", token_creature)
        self.assertTrue(ok["activated"])
        self.assertTrue(ok["cant_be_blocked"])
        self.assertEqual(ok["target_id"], "tok-1")
        self.assertEqual(ok["duration"], "until_end_of_turn")

        bad_mana = activate_deekah_unblockable("deekah-1", token_creature, mana_paid_ok=False)
        self.assertFalse(bad_mana["activated"])
        self.assertEqual(bad_mana["reason"], "insufficient_mana")

    def test_fandaniel_surveil_cast_only_and_end_step_simultaneous(self) -> None:
        cast_ev = {"controller": "p1", "event_kind": "cast_spell", "type_line": "Instant"}
        copy_ev = {"controller": "p1", "event_kind": "copy_spell", "zone": "stack", "type_line": "Instant"}
        self.assertTrue(fandaniel_surveil_triggers(cast_ev, "p1"))
        self.assertFalse(fandaniel_surveil_triggers(copy_ev, "p1"))

        surveil_res = resolve_fandaniel_surveil(
            "fan-1",
            "p1",
            {"id": "top-1"},
            destination="graveyard",
            spell_countered=True,
        )
        self.assertEqual(surveil_res["destination"], "graveyard")
        self.assertTrue(surveil_res["resolves_even_if_countered"])
        self.assertTrue(surveil_res["spell_countered"])

        empty_res = resolve_fandaniel_surveil("fan-1", "p1", None)
        self.assertIsNone(empty_res["card_id"])

        gy = [
            {"id": "g1", "type_line": "Instant"},
            {"id": "g2", "type_line": "Sorcery"},
            {"id": "g3", "type_line": "Creature — Zombie"},
            {"id": "g4", "type_line": "Instant"},
        ]
        self.assertEqual(fandaniel_life_loss_amount(gy), 6)

        battlefields = {
            "p2": [
                {"id": "p2-nt", "is_creature": True, "is_token": False},
                {"id": "p2-tok", "is_creature": True, "is_token": True},
            ],
            "p3": [
                {"id": "p3-tok", "is_creature": True, "is_token": True},
            ],
            "p4": [
                {"id": "p4-nt", "is_creature": True, "is_token": False},
            ],
        }
        # p2 picks valid nontoken, p3 tries to pick a token (rejected -> loses 6), p4 declines (loses 6).
        end_res = resolve_fandaniel_end_step(
            "fan-1",
            ("p1", "p2", "p3", "p4"),
            "p1",
            "p1",
            battlefields,
            {"p2": "p2-nt", "p3": "p3-tok", "p4": None},
            gy,
        )
        self.assertEqual(end_res["choice_order"], ("p2", "p3", "p4"))
        self.assertTrue(end_res["simultaneous_sacrifice"])
        self.assertEqual(end_res["sacrificed_ids"], ("p2-nt",))
        self.assertEqual(end_res["life_loss_by_seat"], {"p2": 0, "p3": 6, "p4": 6})
        self.assertEqual(state_replay_hash(end_res), state_replay_hash(end_res))

    def test_guiltfeeder_fear_and_unblocked_trigger(self) -> None:
        self.assertTrue(can_block_fear({"is_creature": True, "colors": ["B"]}))
        self.assertTrue(can_block_fear({"is_creature": True, "is_artifact": True, "colors": []}))
        self.assertFalse(can_block_fear({"is_creature": True, "colors": ["W", "G"]}))
        self.assertFalse(can_block_fear({"is_creature": False, "is_artifact": True}))

        self.assertTrue(guiltfeeder_triggers_unblocked(is_attacking=True, blockers_declared_count=0))
        self.assertFalse(guiltfeeder_triggers_unblocked(is_attacking=True, blockers_declared_count=1))
        self.assertFalse(guiltfeeder_triggers_unblocked(is_attacking=False, blockers_declared_count=0))
        self.assertFalse(
            guiltfeeder_triggers_unblocked(
                is_attacking=True,
                blockers_declared_count=0,
                step="declare_attackers",
            )
        )

        res = resolve_guiltfeeder_trigger("gf-1", "p2", [{"id": "c1"}, {"id": "c2"}, {"id": "c3"}])
        self.assertEqual(res["life_loss"], 3)

    def test_heidegger_locked_x_and_end_step_tokens(self) -> None:
        perms = [
            {"id": "h1", "controller": "p1", "is_creature": True, "subtypes": ["Human", "Soldier"]},
            {"id": "s1", "controller": "p1", "is_creature": True, "type_line": "Token Creature — Soldier"},
            {"id": "c1", "controller": "p1", "is_creature": True, "subtypes": ["Wizard"]},
            {"id": "os1", "controller": "p2", "is_creature": True, "subtypes": ["Soldier"]},
        ]
        self.assertEqual(heidegger_soldier_count(perms, "p1"), 2)
        self.assertEqual(is_legal_heidegger_pump_target(perms[0], "p1"), (True, None))
        self.assertEqual(is_legal_heidegger_pump_target(perms[3], "p1"), (False, "not_controlled_by_you"))

        pump = resolve_heidegger_combat_trigger("hd-1", "p1", perms[2], perms, active_seat="p1")
        self.assertTrue(pump["triggered"])
        self.assertEqual(pump["power_bonus"], 2)
        self.assertEqual(pump["toughness_bonus"], 0)
        self.assertTrue(pump["locked_at_resolution"])

        wrong_turn = resolve_heidegger_combat_trigger("hd-1", "p1", perms[2], perms, active_seat="p2")
        self.assertFalse(wrong_turn["triggered"])

        counts = {"p1": 2, "p2": 3, "p3": 2, "p4": 5}
        self.assertEqual(heidegger_end_step_token_count(("p2", "p3", "p4"), counts, "p1"), 2)
        end_res = resolve_heidegger_end_step("hd-1", "p1", ("p2", "p3", "p4"), counts, active_seat="p1")
        self.assertTrue(end_res["triggered"])
        self.assertEqual(end_res["quantity"], 2)
        self.assertEqual(end_res["token"]["name"], HEIDEGGER_SOLDIER_TOKEN_DEFINITION["name"])

    def test_hunters_prowess_grant_draw_and_expiry(self) -> None:
        creature = {"id": "bear-1", "is_creature": True}
        enchant = {"id": "enc-1", "is_creature": False}
        self.assertEqual(is_legal_hunters_prowess_target(creature), (True, None))
        self.assertEqual(is_legal_hunters_prowess_target(enchant), (False, "not_a_creature"))
        self.assertIsNone(resolve_hunters_prowess("hp-1", enchant, "p1"))

        grant = resolve_hunters_prowess("hp-1", creature, "p1")
        assert grant is not None
        self.assertEqual((grant.power_bonus, grant.toughness_bonus), (3, 3))
        self.assertTrue(grant.grants_trample)

        self.assertEqual(
            hunters_prowess_combat_damage_draw(
                grant,
                {"source_id": "bear-1", "is_combat_damage": True, "recipient_type": "player", "amount": 5},
            ),
            5,
        )
        # Noncombat damage does not draw.
        self.assertEqual(
            hunters_prowess_combat_damage_draw(
                grant,
                {"source_id": "bear-1", "is_combat_damage": False, "recipient_type": "player", "amount": 5},
            ),
            0,
        )
        # Combat damage to planeswalker does not draw.
        self.assertEqual(
            hunters_prowess_combat_damage_draw(
                grant,
                {"source_id": "bear-1", "is_combat_damage": True, "recipient_type": "planeswalker", "amount": 5},
            ),
            0,
        )

        expired = expire_hunters_prowess_at_cleanup(grant)
        self.assertFalse(expired.active_until_eot)
        self.assertEqual(
            hunters_prowess_combat_damage_draw(
                expired,
                {"source_id": "bear-1", "is_combat_damage": True, "recipient_type": "player", "amount": 5},
            ),
            0,
        )


if __name__ == "__main__":
    unittest.main()
