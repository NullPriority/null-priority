"""Unit tests for quorune.rules.p2_b44 (7-card Final Fantasy Summon / graveyard batch)."""

from __future__ import annotations

import unittest

from quorune.rules import p2_b44


class TestP2B44ModuleMetadata(unittest.TestCase):
    def test_family_cards(self) -> None:
        self.assertEqual(p2_b44.FAMILY_ID, "p2-b44")
        self.assertEqual(
            p2_b44.FAMILY_CARDS,
            (
                "Suffer the Past",
                "Summon: Esper Valigarmanda",
                "Summon: Good King Mog XII",
                "Summon: Kujata",
                "Summon: Magus Sisters",
                "Summon: Valefor",
                "Summoner's Sending",
            ),
        )


class TestSufferThePast(unittest.TestCase):
    def test_normal_resolution_single_life_gain_event(self) -> None:
        res = p2_b44.resolve_suffer_the_past(
            "spell-1",
            "p1",
            "p2",
            3,
            ["c1", "c2", "c3"],
            target_player_legal=True,
            graveyard_card_ids=["c1", "c2", "c3", "c4"],
        )
        self.assertFalse(res["fizzled"])
        self.assertEqual(res["exiled_cards"], ["c1", "c2", "c3"])
        self.assertEqual(res["target_player_life_loss"], 3)
        self.assertEqual(res["controller_life_gain"], 3)
        self.assertEqual(res["life_gain_event_count"], 1)
        lg = [e for e in res["events"] if e["kind"] == "life_gain"]
        self.assertEqual(len(lg), 1)
        self.assertEqual(lg[0]["amount"], 3)

    def test_counts_actually_exiled_not_x(self) -> None:
        res = p2_b44.resolve_suffer_the_past(
            "spell-2",
            "p1",
            "p2",
            3,
            ["c1", "c2", "c3"],
            target_player_legal=True,
            graveyard_card_ids=["c1", "c3"],
        )
        self.assertFalse(res["fizzled"])
        self.assertEqual(res["exiled_count"], 2)
        self.assertEqual(res["target_player_life_loss"], 2)
        self.assertEqual(res["controller_life_gain"], 2)
        self.assertEqual(res["life_gain_event_count"], 1)

    def test_illegal_player_still_exiles_and_gains_life_no_loss(self) -> None:
        res = p2_b44.resolve_suffer_the_past(
            "spell-3",
            "p1",
            "p2",
            2,
            ["c1", "c2"],
            target_player_legal=False,
            graveyard_card_ids=["c1", "c2"],
        )
        self.assertFalse(res["fizzled"])
        self.assertEqual(res["exiled_count"], 2)
        self.assertEqual(res["target_player_life_loss"], 0)
        self.assertEqual(res["controller_life_gain"], 2)
        self.assertEqual(res["life_gain_event_count"], 1)
        self.assertFalse(any(e["kind"] == "life_loss" for e in res["events"]))

    def test_all_targets_illegal_fizzles(self) -> None:
        res = p2_b44.resolve_suffer_the_past(
            "spell-4",
            "p1",
            "p2",
            2,
            ["c1", "c2"],
            target_player_legal=False,
            graveyard_card_ids=[],
        )
        self.assertTrue(res["fizzled"])
        self.assertEqual(res["events"], [])


class TestValigarmanda(unittest.TestCase):
    def test_ch1_exile_and_ch234_non_mana_ability_linked_cast(self) -> None:
        state = p2_b44.ValigarmandaState("val-1", "p1", lore_counters=1)
        graveyards = {
            "p1": [
                {"card_id": "g1", "type_line": "Instant"},
                {"card_id": "g2", "type_line": "Creature — Bear"},
            ],
            "p2": [
                {"card_id": "g3", "type_line": "Sorcery"},
            ],
            "p3": [
                {"card_id": "g4", "type_line": "Artifact"},
            ],
        }
        state, ch1 = p2_b44.resolve_valigarmanda_chapter_1(
            state, graveyards, {"p1": "g1", "p2": "g3"}
        )
        self.assertEqual(ch1["exiled_cards"], ["g1", "g3"])
        self.assertEqual(state.exiled_card_ids, ("g1", "g3"))

        roundtrip = p2_b44.ValigarmandaState.from_dict(state.to_dict())
        self.assertEqual(roundtrip, state)

        # Advance to lore counter 2 and cast g1 during resolution
        state2 = p2_b44.ValigarmandaState(
            state.source_ref, state.controller, lore_counters=2, exiled_card_ids=state.exiled_card_ids
        )
        state3, ch2 = p2_b44.resolve_valigarmanda_chapter_234(state2, cast_card_id="g1")
        self.assertTrue(ch2["uses_stack"])
        self.assertFalse(ch2["is_mana_ability"])
        self.assertEqual(ch2["mana_added"], {"R": 2})
        self.assertEqual(ch2["cast_window"], "during_resolution")
        self.assertTrue(ch2["spend_any_mana_type"])
        self.assertEqual(state3.exiled_card_ids, ("g3",))

    def test_ch234_rejects_unlinked_card(self) -> None:
        state = p2_b44.ValigarmandaState("val-2", "p1", lore_counters=2, exiled_card_ids=("g1",))
        with self.assertRaises(ValueError):
            p2_b44.resolve_valigarmanda_chapter_234(state, cast_card_id="not-exiled")


class TestGoodKingMogXII(unittest.TestCase):
    def test_ch1_tokens_and_ch23_delayed_trigger(self) -> None:
        ch1 = p2_b44.resolve_mog_xii_chapter_1("mog-1", "p1")
        self.assertEqual(ch1["quantity"], 2)
        self.assertEqual(ch1["token"]["name"], "Moogle")
        self.assertIn("Lifelink", ch1["token"]["characteristics"]["keywords"])

        state = p2_b44.MogXIIState("mog-1", "p1", turn_number=4)
        state = p2_b44.resolve_mog_xii_chapter_23(state)
        state = p2_b44.resolve_mog_xii_chapter_23(state)
        self.assertEqual(p2_b44.MogXIIState.from_dict(state.to_dict()), state)

        # Noncreature spell fires both delayed triggers; creature spell fires none
        fired = p2_b44.trigger_mog_xii_on_spell_cast(
            state, caster="p1", spell={"type_line": "Instant"}, current_turn=4
        )
        self.assertEqual(len(fired), 2)
        self.assertTrue(fired[0]["resolves_before_spell"])
        self.assertTrue(fired[0]["resolves_if_spell_countered"])

        self.assertEqual(
            p2_b44.trigger_mog_xii_on_spell_cast(
                state, caster="p1", spell={"type_line": "Creature — Bear"}, current_turn=4
            ),
            [],
        )
        self.assertEqual(
            p2_b44.trigger_mog_xii_on_spell_cast(
                state, caster="p1", spell={"type_line": "Instant"}, current_turn=5
            ),
            [],
        )

    def test_copy_non_saga_token_strips_state_and_rejects_saga(self) -> None:
        token = {
            "object_id": "tok-1",
            "controller": "p1",
            "is_token": True,
            "type_line": "Token Creature — Moogle",
            "copiable_characteristics": {
                "name": "Moogle",
                "type_line": "Token Creature — Moogle",
                "power": "1",
                "toughness": "2",
                "colors": ["W"],
                "keywords": ["Lifelink"],
            },
            "tapped": True,
            "counters": {"+1/+1": 3},
            "attachments": ["aura-1"],
        }
        copy_res = p2_b44.copy_non_saga_token("mog-1", "p1", token)
        self.assertFalse(copy_res["tapped"])
        self.assertEqual(copy_res["counters"], {})
        self.assertEqual(copy_res["attachments"], [])
        self.assertFalse(copy_res["copies_non_copy_effects"])

        saga_token = {**token, "type_line": "Token Enchantment Creature — Saga Moogle"}
        with self.assertRaises(ValueError):
            p2_b44.copy_non_saga_token("mog-1", "p1", saga_token)

    def test_ch4_only_other_controlled_moogles(self) -> None:
        perms = [
            {"object_id": "mog-1", "controller": "p1", "type_line": "Enchantment Creature — Saga Moogle"},
            {"object_id": "m-tok-1", "controller": "p1", "type_line": "Token Creature — Moogle"},
            {"object_id": "m-opp", "controller": "p2", "type_line": "Creature — Moogle"},
            {"object_id": "bear-1", "controller": "p1", "type_line": "Creature — Bear"},
        ]
        res = p2_b44.resolve_mog_xii_chapter_4("mog-1", "p1", perms)
        self.assertEqual(res["affected_moogles"], ["m-tok-1"])
        self.assertEqual(res["events"][0]["amount"], 2)


class TestKujata(unittest.TestCase):
    def test_chapters_1_2_3(self) -> None:
        c1 = p2_b44.resolve_kujata_chapter_1("kuj-1", ["t1", "t2"])
        self.assertEqual(len(c1["events"]), 2)
        self.assertEqual(c1["events"][0]["amount"], 3)
        with self.assertRaises(ValueError):
            p2_b44.resolve_kujata_chapter_1("kuj-1", ["t1", "t2", "t3"])

        c2 = p2_b44.resolve_kujata_chapter_2("kuj-1", ["t1", "t2", "t3"])
        self.assertEqual(len(c2["events"]), 3)
        with self.assertRaises(ValueError):
            p2_b44.resolve_kujata_chapter_2("kuj-1", ["t1", "t2", "t3", "t4"])

        # Chapter 3 with discard (X=0 MV=1 card)
        c3 = p2_b44.resolve_kujata_chapter_3(
            "kuj-1",
            "p1",
            ["p2", "p3"],
            {"card_id": "x-spell", "mana_value": 1},
        )
        self.assertEqual(c3["cards_drawn"], 2)
        self.assertIsNotNone(c3["reflexive_trigger"])
        self.assertEqual(c3["reflexive_trigger"]["amount"], 1)
        self.assertEqual(len(c3["reflexive_trigger"]["events"]), 2)

        # Chapter 3 empty hand: still draws 2, no reflexive trigger
        c3_empty = p2_b44.resolve_kujata_chapter_3("kuj-1", "p1", ["p2", "p3"], None)
        self.assertEqual(c3_empty["cards_drawn"], 2)
        self.assertIsNone(c3_empty["reflexive_trigger"])


class TestMagusSisters(unittest.TestCase):
    def test_random_mode_eligibility_and_determinism(self) -> None:
        self.assertEqual(p2_b44.eligible_magus_modes(False), ("fight",))
        self.assertEqual(
            p2_b44.eligible_magus_modes(True),
            ("combine_powers", "defense", "fight"),
        )
        self.assertEqual(p2_b44.choose_magus_sisters_mode(False, seed=42), "fight")
        m1 = p2_b44.choose_magus_sisters_mode(True, seed=12345)
        m2 = p2_b44.choose_magus_sisters_mode(True, seed=12345)
        self.assertEqual(m1, m2)

    def test_modes_and_shield_counter_rules(self) -> None:
        comb = p2_b44.resolve_magus_sisters_mode(
            "ms-1", "p1", "combine_powers", target_creature_id="c1"
        )
        self.assertEqual(comb["events"][0]["counter_type"], "+1/+1")
        self.assertEqual(comb["events"][0]["amount"], 3)

        defn = p2_b44.resolve_magus_sisters_mode(
            "ms-1", "p1", "defense", target_creature_id="c1"
        )
        self.assertEqual(defn["events"][0]["counter_type"], "shield")
        self.assertEqual(defn["events"][1]["amount"], 3)

        fight = p2_b44.resolve_magus_sisters_mode(
            "ms-1", "p1", "fight", target_creature_id="opp-c", source_power=5, target_power=4
        )
        self.assertTrue(fight["fought"])
        self.assertEqual(len(fight["events"]), 2)

        # Shield counter damage: removes only 1 even with 2 counters
        s1 = p2_b44.apply_shield_counter_damage(2, 5, preventable=True)
        self.assertEqual(s1["damage_dealt"], 0)
        self.assertEqual(s1["shield_counters_removed"], 1)
        self.assertEqual(s1["shield_counters_remaining"], 1)

        # Unpreventable damage: still dealt AND removes 1 shield counter
        s2 = p2_b44.apply_shield_counter_damage(1, 3, preventable=False)
        self.assertEqual(s2["damage_dealt"], 3)
        self.assertEqual(s2["shield_counters_removed"], 1)
        self.assertEqual(s2["shield_counters_remaining"], 0)

        # Sacrifice is NOT prevented by shield counters
        d1 = p2_b44.apply_shield_counter_destroy(2, reason="destroy")
        self.assertFalse(d1["destroyed"])
        self.assertEqual(d1["shield_counters_remaining"], 1)
        d2 = p2_b44.apply_shield_counter_destroy(2, reason="sacrifice")
        self.assertTrue(d2["destroyed"])
        self.assertEqual(d2["shield_counters_remaining"], 2)


class TestValefor(unittest.TestCase):
    def test_ch1_turn_order_and_simultaneous_bounce(self) -> None:
        creatures = {
            "p2": [
                {"object_id": "a1", "mana_value": 2, "owner": "p2"},
                {"object_id": "a2", "mana_value": 5, "owner": "p1"},
            ],
            "p3": [],
            "p4": [
                {"object_id": "d1", "mana_value": 4, "owner": "p4"},
                {"object_id": "d2", "mana_value": 4, "owner": "p4"},
            ],
        }
        res = p2_b44.resolve_valefor_chapter_1(
            "valf-1",
            "p1",
            ["p1", "p2", "p3", "p4"],
            creatures,
            {"p2": "a2", "p4": "d2"},
        )
        self.assertEqual(res["choice_order"], ["p2", "p3", "p4"])
        self.assertTrue(res["simultaneous_return"])
        self.assertEqual([e["object_id"] for e in res["events"]], ["a2", "d2"])
        self.assertEqual(res["events"][0]["owner"], "p1")

        with self.assertRaises(ValueError):
            p2_b44.resolve_valefor_chapter_1(
                "valf-1",
                "p1",
                ["p1", "p2", "p3", "p4"],
                creatures,
                {"p2": "a1", "p4": "d2"},
            )

    def test_ch234_tap_and_stun_counter(self) -> None:
        res = p2_b44.resolve_valefor_chapter_234("valf-1", "opp-1")
        self.assertEqual(res["events"][0]["kind"], "tap_permanent")
        self.assertEqual(res["events"][1]["counter_type"], "stun")
        self.assertEqual(res["events"][1]["amount"], 1)
        self.assertEqual(p2_b44.resolve_valefor_chapter_234("valf-1", None)["events"], [])


class TestSummonersSending(unittest.TestCase):
    def test_mv_threshold_and_may_decline(self) -> None:
        low = p2_b44.resolve_summoners_sending_trigger(
            "ss-1",
            "p1",
            "p1",
            choose_to_exile=True,
            target_card={"card_id": "c-low", "type_line": "Creature — Elf", "mana_value": 3},
        )
        self.assertTrue(low["token_created"])
        self.assertEqual(low["plus_one_counters"], 0)

        high = p2_b44.resolve_summoners_sending_trigger(
            "ss-1",
            "p1",
            "p1",
            choose_to_exile=True,
            target_card={"card_id": "c-high", "type_line": "Creature — Dragon", "mana_value": 4},
        )
        self.assertTrue(high["token_created"])
        self.assertEqual(high["plus_one_counters"], 1)

        declined = p2_b44.resolve_summoners_sending_trigger(
            "ss-1",
            "p1",
            "p1",
            choose_to_exile=False,
            target_card={"card_id": "c-high", "type_line": "Creature — Dragon", "mana_value": 4},
        )
        self.assertFalse(declined["token_created"])

    def test_p2_b44_replay_hash_deterministic(self) -> None:
        r1 = p2_b44.resolve_summoners_sending_trigger(
            "ss-1",
            "p1",
            "p1",
            choose_to_exile=True,
            target_card={"card_id": "c-high", "type_line": "Creature — Dragon", "mana_value": 5},
        )
        self.assertEqual(p2_b44.state_replay_hash(r1), p2_b44.state_replay_hash(r1))


if __name__ == "__main__":
    unittest.main()
