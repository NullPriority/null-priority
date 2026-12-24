"""Unit tests for the ``p2-b28-reanim-gy`` shared-mechanic family."""
from __future__ import annotations

import unittest

from quorune.rules.p2_b28_reanim_gy import (
    ANGEL_OF_SANCTIONS_BASE_PROFILE,
    ANGEL_OF_SANCTIONS_EMBALM_COST,
    FAMILY_CARDS,
    FAMILY_ID,
    GENERAL_LEO_MAX_MANA_VALUE,
    P2B28Error,
    REANIM_GY_CAPABILITY_DEPENDENCIES,
    REANIM_GY_REUSED_OWNERS,
    activate_angel_of_sanctions_embalm,
    activate_cauldron_of_souls,
    activate_havengul_lich,
    angel_of_sanctions_embalm_copy_recipe,
    angel_of_sanctions_embalm_descriptor,
    apnap_order,
    build_p2_b28_manifest,
    can_cast_via_havengul_lich,
    card_mana_value,
    cast_via_havengul_lich,
    cleanup_dredge_the_mire_on_player_leave,
    cleanup_havengul_lich_eot,
    count_persist_triggers_on_death,
    detach_diabolic_servitude_link_on_zone_change,
    dredge_the_mire_choice_order,
    epochrasite_entry_plus_one_counters,
    epochrasite_haste_active,
    epochrasite_suspend_contract,
    expire_cauldron_persist_grants,
    extract_activated_abilities,
    has_creature_type,
    is_card_suspended,
    is_legal_angel_of_sanctions_target,
    is_legal_general_leo_target,
    order_persist_triggers_apnap,
    persist_owner_spec,
    remove_epochrasite_time_counters,
    resolve_angel_of_sanctions_embalm,
    resolve_angel_of_sanctions_etb,
    resolve_cauldron_of_souls,
    resolve_diabolic_servitude_creature_dies,
    resolve_diabolic_servitude_etb,
    resolve_diabolic_servitude_ltb,
    resolve_dredge_the_mire,
    resolve_epochrasite_death,
    resolve_epochrasite_suspend_cast_trigger,
    resolve_epochrasite_upkeep_trigger,
    resolve_general_leo_etb,
    resolve_grave_sifter_etb,
    resolve_havengul_lich_delayed_trigger,
    resolve_persist_trigger,
    return_angel_of_sanctions_exiled_on_ltb,
    state_replay_hash,
)


class P2B28ReanimGyTests(unittest.TestCase):
    # ------------------------------------------------------------------
    # Metadata, manifest, and shared helpers
    # ------------------------------------------------------------------

    def test_family_metadata_and_manifest_determinism(self) -> None:
        self.assertEqual(FAMILY_ID, "p2-b28-reanim-gy")
        self.assertEqual(
            FAMILY_CARDS,
            (
                "Angel of Sanctions",
                "Cauldron of Souls",
                "Diabolic Servitude",
                "Dredge the Mire",
                "Epochrasite",
                "General Leo Cristophe",
                "Grave Sifter",
                "Havengul Lich",
            ),
        )
        for card in FAMILY_CARDS:
            self.assertTrue(REANIM_GY_CAPABILITY_DEPENDENCIES[card])
            self.assertTrue(REANIM_GY_REUSED_OWNERS[card])
        m1 = build_p2_b28_manifest()
        m2 = build_p2_b28_manifest()
        self.assertEqual(m1, m2)
        self.assertEqual(state_replay_hash(m1), state_replay_hash(m2))

    def test_apnap_order_and_validation(self) -> None:
        self.assertEqual(apnap_order(("p1", "p2", "p3", "p4"), "p3"), ("p3", "p4", "p1", "p2"))
        with self.assertRaises(P2B28Error):
            apnap_order((), "p1")
        with self.assertRaises(P2B28Error):
            apnap_order(("p1", "p1"), "p1")
        with self.assertRaises(P2B28Error):
            apnap_order(("p1", "p2"), "p9")

    def test_card_mana_value_treats_x_as_zero(self) -> None:
        self.assertEqual(card_mana_value({"mana_cost": "{X}{1}{W}"}), 2)
        self.assertEqual(card_mana_value({"mana_cost": "{X}{X}{B}{B}"}), 2)
        self.assertEqual(card_mana_value({"mana_cost": "{X}{2}{W}{W}"}), 4)
        self.assertEqual(card_mana_value({"mana_cost": ""}), 0)
        self.assertEqual(card_mana_value({"mana_cost": None}), 0)
        self.assertEqual(card_mana_value({"mana_cost": "{3}{W}{W}"}), 5)
        self.assertEqual(card_mana_value({"mana_cost": "{2/W}{G}"}), 3)

    def test_has_creature_type_and_extract_activated_abilities(self) -> None:
        self.assertTrue(has_creature_type({"type_line": "Creature — Elf Druid"}, "elf"))
        self.assertTrue(has_creature_type({"type_line": "Kindred Instant — Elf"}, "Elf"))
        self.assertTrue(has_creature_type({"type_line": "Creature — Shapeshifter", "keywords": ("Changeling",)}, "Dragon"))
        self.assertTrue(has_creature_type({"type_line": "Creature — Human", "has_all_creature_types": True}, "Sliver"))
        self.assertFalse(has_creature_type({"type_line": "Instant"}, "Elf"))

        card = {
            "oracle_text": (
                "Flying\n"
                "{2}, {T}: Draw a card.\n"
                "When this creature enters, gain 2 life.\n"
                "Embalm {5}{W} ({5}{W}, Exile this card from your graveyard: Create a token copy.)"
            )
        }
        abilities = extract_activated_abilities(card)
        self.assertEqual(len(abilities), 2)
        self.assertIn("{2}, {T}: Draw a card.", abilities[0])
        self.assertTrue(abilities[1].startswith("Embalm {5}{W}"))

    # ------------------------------------------------------------------
    # 1. Angel of Sanctions
    # ------------------------------------------------------------------

    def test_angel_of_sanctions_canonical_owners(self) -> None:
        recipe = angel_of_sanctions_embalm_copy_recipe()
        self.assertEqual(recipe["origin"], "source")
        self.assertEqual(recipe["creation_origin"], "embalm")
        self.assertEqual(recipe["exception"]["add_subtypes"], ["zombie"])
        self.assertEqual(recipe["exception"]["colors"], ["W"])
        self.assertTrue(recipe["exception"]["remove_mana_cost"])

        desc = angel_of_sanctions_embalm_descriptor()
        self.assertEqual(desc["keyword"], "embalm")
        self.assertEqual(desc["capability_id"], "activation.graveyard_copy_keyword.fixed_mana")
        self.assertTrue(desc["requires_complete_card_program"])

    def test_angel_of_sanctions_etb_and_one_shot_ltb_return(self) -> None:
        angel = {"object_id": "a1", "zone": "battlefield", "owner": "p1", "controller": "p1", "zone_change_counter": 2}
        opp_perm = {
            "object_id": "t1",
            "zone": "battlefield",
            "owner": "p3",
            "controller": "p2",
            "type_line": "Artifact Creature — Golem",
            "zone_change_counter": 4,
            "attached_auras": ("aura1",),
            "attached_equipment": ("eq1",),
        }
        opp_token = {
            "object_id": "tok1",
            "zone": "battlefield",
            "owner": "p2",
            "controller": "p2",
            "type_line": "Token Creature — Goblin",
            "is_token": True,
            "zone_change_counter": 1,
        }
        opp_land = {"object_id": "l1", "zone": "battlefield", "controller": "p2", "type_line": "Artifact Land"}
        own_perm = {"object_id": "o1", "zone": "battlefield", "controller": "p1", "type_line": "Artifact"}

        self.assertEqual(is_legal_angel_of_sanctions_target(opp_land, controller_seat="p1"), (False, "target_is_land"))
        self.assertEqual(
            is_legal_angel_of_sanctions_target(own_perm, controller_seat="p1"),
            (False, "target_not_opponent_controlled"),
        )
        # Ruling 2017-04-18: leaving before resolution skips exile.
        left_res = resolve_angel_of_sanctions_etb(
            {**angel, "zone": "graveyard"}, opp_perm, controller_seat="p1", expected_source_zcc=2
        )
        self.assertFalse(left_res["exiled"])
        self.assertEqual(left_res["reason"], "source_left_battlefield")

        # Declining optional ETB.
        self.assertEqual(resolve_angel_of_sanctions_etb(angel, opp_perm, controller_seat="p1", decline=True)["reason"], "declined")

        # Exile both a nontoken card and a token under same incarnation.
        r1 = resolve_angel_of_sanctions_etb(angel, opp_perm, controller_seat="p1", expected_source_zcc=2)
        self.assertTrue(r1["exiled"])
        self.assertEqual(r1["attached_auras_to_graveyard"], ("aura1",))
        self.assertEqual(r1["attached_equipment_unattached"], ("eq1",))
        self.assertTrue(r1["counters_cleared"])

        r2 = resolve_angel_of_sanctions_etb(angel, opp_token, controller_seat="p1", expected_source_zcc=2)
        self.assertTrue(r2["exiled"])

        # Wrong incarnation leaves -> nothing returns.
        wrong = return_angel_of_sanctions_exiled_on_ltb(
            [r1["exile_link"], r2["exile_link"]], departing_object_id="a1", departing_zcc=99
        )
        self.assertEqual(wrong["returned"], ())
        self.assertEqual(len(wrong["remaining_links"]), 2)

        # Correct incarnation leaves (or owner leaves multiplayer game) -> one-shot return, no stack, no SBAs.
        ltb = return_angel_of_sanctions_exiled_on_ltb(
            [r1["exile_link"], r2["exile_link"]], departing_object_id="a1", departing_zcc=2, owner_left_game=True
        )
        self.assertFalse(ltb["uses_stack"])
        self.assertFalse(ltb["sbas_between"])
        self.assertTrue(ltb["owner_left_game"])
        self.assertEqual(ltb["ceased_to_exist"], ("tok1",))
        self.assertEqual(len(ltb["returned"]), 1)
        # Returned under owner (p3), NOT previous controller (p2).
        self.assertEqual(ltb["returned"][0]["object_id"], "t1")
        self.assertEqual(ltb["returned"][0]["controller"], "p3")
        self.assertEqual(ltb["remaining_links"], ())

    def test_angel_of_sanctions_embalm_activation_and_token_copy(self) -> None:
        card = {"object_id": "a1", "zone": "graveyard", "owner": "p1", "zone_change_counter": 3}
        # Must be sorcery speed.
        bad_timing = activate_angel_of_sanctions_embalm(
            card, actor_seat="p1", active_seat="p1", phase="combat", stack_empty=True, has_priority=True
        )
        self.assertFalse(bad_timing["activated"])
        self.assertEqual(bad_timing["reason"], "sorcery_speed_required")

        # Immediately exiles as cost (immune to graveyard hate response).
        act = activate_angel_of_sanctions_embalm(
            card, actor_seat="p1", active_seat="p1", phase="main1", stack_empty=True, has_priority=True
        )
        self.assertTrue(act["activated"])
        self.assertEqual(act["cost"], ANGEL_OF_SANCTIONS_EMBALM_COST)
        self.assertTrue(act["exiled_as_cost"])
        self.assertEqual(act["new_zone"], "exile")
        self.assertTrue(act["immune_to_graveyard_hate_response"])

        # Token copy is white Zombie Angel with no mana cost (MV 0), printed stats only, triggers ETB.
        tok = resolve_angel_of_sanctions_embalm(
            token_object_id="tok-angel",
            controller_seat="p1",
            source_printed={**ANGEL_OF_SANCTIONS_BASE_PROFILE, "counters": {"+1/+1": 5}},
        )
        self.assertTrue(tok["is_token"])
        self.assertEqual(tok["colors"], ("W",))
        self.assertEqual(tok["subtypes"], ("Angel", "Zombie"))
        self.assertEqual(tok["mana_cost"], "")
        self.assertEqual(tok["mana_value"], 0)
        self.assertEqual(tok["counters"], {})
        self.assertTrue(tok["triggers_etb"])

    # ------------------------------------------------------------------
    # 2. Cauldron of Souls
    # ------------------------------------------------------------------

    def test_cauldron_of_souls_persist_owner_and_rulings(self) -> None:
        spec = persist_owner_spec()
        self.assertEqual(spec.keyword, "persist")
        self.assertEqual(spec.prohibited_counter, "-1/-1")
        self.assertEqual(spec.entry_counter, "-1/-1")
        self.assertEqual(spec.capability_id, "counter.producer.persist")

        cauldron = {"object_id": "c1", "zone": "battlefield", "controller": "p1", "tapped": False, "type_line": "Artifact"}
        c1 = {"object_id": "cr1", "zone": "battlefield", "controller": "p1", "type_line": "Creature — Bear", "zone_change_counter": 1}
        c2 = {"object_id": "cr2", "zone": "battlefield", "controller": "p2", "type_line": "Creature — Elf", "zone_change_counter": 2}
        land = {"object_id": "l1", "zone": "battlefield", "controller": "p1", "type_line": "Land"}

        # Duplicate target rejected; non-creature rejected.
        self.assertFalse(activate_cauldron_of_souls(cauldron, [c1, c1], actor_seat="p1")["activated"])
        self.assertFalse(activate_cauldron_of_souls(cauldron, [land], actor_seat="p1")["activated"])
        # Zero targets is legal.
        zero_act = activate_cauldron_of_souls(cauldron, [], actor_seat="p1")
        self.assertTrue(zero_act["activated"])
        self.assertTrue(resolve_cauldron_of_souls(zero_act["target_refs"], {}, grant_id="g0")["resolved"])

        act = activate_cauldron_of_souls(cauldron, [c1, c2], actor_seat="p1")
        self.assertTrue(act["activated"])
        self.assertTrue(act["source_tapped"])
        res = resolve_cauldron_of_souls(act["target_refs"], {"cr1": c1, "cr2": c2}, grant_id="g1")
        self.assertEqual(res["granted_object_ids"], ("cr1", "cr2"))

        # Simultaneous +1/+1 and -1/-1 counters on LKI prevents persist trigger (ruling 2013-06-07).
        self.assertEqual(count_persist_triggers_on_death({"counters": {"+1/+1": 2, "-1/-1": 2}}, persist_instances=1), 0)
        # Stopped being a creature still triggers persist; multiple instances stack.
        self.assertEqual(count_persist_triggers_on_death({"type_line": "Artifact", "counters": {}}, persist_instances=2), 2)

        # Simultaneous death APNAP ordering: nonactive player returns first (LIFO).
        ordered = order_persist_triggers_apnap(
            [
                {"object_id": "cr1", "controller": "p1", "graveyard_zcc": 2},
                {"object_id": "cr2", "controller": "p2", "graveyard_zcc": 3},
            ],
            seats=("p1", "p2"),
            active_seat="p1",
        )
        self.assertEqual([t["object_id"] for t in ordered["stack_order"]], ["cr1", "cr2"])
        self.assertEqual([t["object_id"] for t in ordered["resolution_order"]], ["cr2", "cr1"])

        # Redundant persist instances only return once; tokens cease to exist.
        returned: set[tuple[str, int]] = set()
        gy = {"cr1": {"object_id": "cr1", "zone": "graveyard", "owner": "p3", "zone_change_counter": 2}}
        first = resolve_persist_trigger(
            {"object_id": "cr1", "controller": "p1", "graveyard_zcc": 2},
            graveyard_cards_by_id=gy,
            already_returned_keys=returned,
        )
        self.assertTrue(first["returned"])
        self.assertEqual(first["owner"], "p3")
        self.assertEqual(first["controller"], "p3")
        self.assertEqual(first["entry_counters"], {"-1/-1": 1})
        self.assertFalse(first["persist_retained"])

        second = resolve_persist_trigger(
            {"object_id": "cr1", "controller": "p1", "graveyard_zcc": 2},
            graveyard_cards_by_id=gy,
            already_returned_keys=returned,
        )
        self.assertFalse(second["returned"])
        self.assertEqual(second["reason"], "already_returned_by_prior_persist")

        tok_res = resolve_persist_trigger(
            {"object_id": "tok1", "controller": "p1", "graveyard_zcc": 1, "is_token": True},
            graveyard_cards_by_id={},
            already_returned_keys=returned,
        )
        self.assertFalse(tok_res["returned"])
        self.assertEqual(tok_res["reason"], "token_ceased_to_exist")

        expired = expire_cauldron_persist_grants([{"object_id": "cr1", "temporary_persist_grants": ("g1",)}])
        self.assertEqual(expired[0]["temporary_persist_grants"], ())

    # ------------------------------------------------------------------
    # 3. Diabolic Servitude
    # ------------------------------------------------------------------

    def test_diabolic_servitude_links_death_ltb_and_lost_track(self) -> None:
        ench = {"object_id": "ds1", "zone": "battlefield", "owner": "p1", "zone_change_counter": 1}
        gy_cr = {"object_id": "cr1", "zone": "graveyard", "owner": "p1", "type_line": "Creature — Zombie", "zone_change_counter": 2}

        etb = resolve_diabolic_servitude_etb(ench, gy_cr, controller_seat="p1")
        self.assertTrue(etb["returned"])
        link = etb["link"]
        self.assertTrue(link["active"])
        self.assertEqual(link["creature_zcc"], 3)

        # Linked creature dies -> exiled and Diabolic Servitude returns to owner's hand.
        died = resolve_diabolic_servitude_creature_dies(
            link, enchantment=ench, dying_creature_object_id="cr1", dying_creature_zcc=3, creature_graveyard_zcc=4
        )
        self.assertTrue(died["triggered"])
        self.assertTrue(died["creature_exiled"])
        self.assertTrue(died["enchantment_returned_to_hand"])
        self.assertEqual(died["returned_to_owner"], "p1")
        self.assertFalse(died["link"]["active"])

        # Bouncing creature causes Diabolic Servitude to lose track (ruling 2004-10-04).
        lost = detach_diabolic_servitude_link_on_zone_change(
            link, object_id="cr1", zcc=3, from_zone="battlefield", to_zone="hand"
        )
        self.assertTrue(lost["lost_track"])
        ltb_after_lost = resolve_diabolic_servitude_ltb(
            lost["link"],
            departing_object_id="ds1",
            departing_zcc=1,
            creature_on_battlefield={"object_id": "cr1", "zone": "battlefield", "zone_change_counter": 3},
        )
        self.assertFalse(ltb_after_lost["triggered"])
        self.assertFalse(ltb_after_lost["creature_exiled"])

        # Normal LTB exiles still-linked creature.
        ltb = resolve_diabolic_servitude_ltb(
            link,
            departing_object_id="ds1",
            departing_zcc=1,
            creature_on_battlefield={"object_id": "cr1", "zone": "battlefield", "zone_change_counter": 3},
        )
        self.assertTrue(ltb["triggered"])
        self.assertTrue(ltb["creature_exiled"])
        self.assertEqual(ltb["exiled_creature_object_id"], "cr1")

        # Enchantment already left before ETB resolved -> creature stays, no active link.
        late = resolve_diabolic_servitude_etb(ench, gy_cr, controller_seat="p1", enchantment_on_battlefield=False)
        self.assertTrue(late["returned"])
        self.assertIsNone(late["link"])

    # ------------------------------------------------------------------
    # 4. Dredge the Mire
    # ------------------------------------------------------------------

    def test_dredge_the_mire_order_visibility_simultaneous_and_leave(self) -> None:
        # On caster's turn: next opponent first.
        self.assertEqual(
            dredge_the_mire_choice_order(("p1", "p2", "p3", "p4"), caster_seat="p1", active_seat="p1"),
            ("p2", "p3", "p4"),
        )
        # On opponent p3's turn: p3 first, then p4, then p2.
        self.assertEqual(
            dredge_the_mire_choice_order(("p1", "p2", "p3", "p4"), caster_seat="p1", active_seat="p3"),
            ("p3", "p4", "p2"),
        )

        observed_priors: dict[str, tuple] = {}

        def chooser(opp, candidates, priors):
            observed_priors[opp] = priors
            return candidates[0]["object_id"] if candidates else None

        res = resolve_dredge_the_mire(
            "dtm-1",
            seats=("p1", "p2", "p3", "p4"),
            caster_seat="p1",
            active_seat="p3",
            graveyards={
                "p2": [{"object_id": "g2", "owner": "p2", "type_line": "Creature — Bear"}],
                "p3": [{"object_id": "g3", "owner": "p3", "type_line": "Creature — Elf"}],
                "p4": [{"object_id": "g4", "owner": "p4", "type_line": "Instant"}],  # non-creature
            },
            chooser=chooser,
        )
        self.assertEqual(res["choice_order"], ("p3", "p4", "p2"))
        self.assertEqual(observed_priors["p3"], ())
        self.assertEqual(observed_priors["p4"], ({"opponent": "p3", "object_id": "g3"},))
        self.assertEqual(
            observed_priors["p2"],
            ({"opponent": "p3", "object_id": "g3"}, {"opponent": "p4", "object_id": None}),
        )
        self.assertTrue(res["enters_simultaneously"])
        self.assertEqual([e["object_id"] for e in res["simultaneous_entries"]], ["g3", "g2"])
        self.assertTrue(all(e["controller"] == "p1" for e in res["simultaneous_entries"]))

        # Player-leaves cleanup (ruling 2020-04-17).
        perms = [
            {"object_id": "g3", "owner": "p3", "controller": "p1"},
            {"object_id": "g2", "owner": "p2", "controller": "p1"},
        ]
        owner_left = cleanup_dredge_the_mire_on_player_leave(perms, leaving_seat="p3", caster_seat="p1")
        self.assertEqual(owner_left["left_game"], ("g3",))
        self.assertEqual(owner_left["exiled"], ())
        caster_left = cleanup_dredge_the_mire_on_player_leave(perms, leaving_seat="p1", caster_seat="p1")
        self.assertEqual(caster_left["left_game"], ())
        self.assertEqual(caster_left["exiled"], ("g3", "g2"))

    # ------------------------------------------------------------------
    # 5. Epochrasite
    # ------------------------------------------------------------------

    def test_epochrasite_entry_counters_and_suspend_lifecycle(self) -> None:
        contract = epochrasite_suspend_contract()
        self.assertEqual(contract["exile_cast_producer"], "suspend")
        self.assertEqual(contract["time_counters"], 3)
        self.assertTrue(contract["face_up"])

        self.assertEqual(epochrasite_entry_plus_one_counters(cast_origin="hand"), 0)
        self.assertEqual(epochrasite_entry_plus_one_counters(cast_origin="exile"), 3)
        self.assertEqual(epochrasite_entry_plus_one_counters(cast_origin="graveyard"), 3)
        self.assertEqual(epochrasite_entry_plus_one_counters(cast_origin=None), 3)

        ep = {"object_id": "ep1", "owner": "p1", "zone": "graveyard", "zone_change_counter": 2}
        died = resolve_epochrasite_death(ep)
        self.assertTrue(died["exiled_with_suspend"])
        self.assertFalse(died["face_down"])
        self.assertEqual(died["time_counters"], 3)
        self.assertTrue(is_card_suspended(died))

        # Countered upkeep trigger removes no counter.
        c_up = resolve_epochrasite_upkeep_trigger(died, countered=True)
        self.assertEqual(c_up["removed"], 0)
        self.assertEqual(c_up["time_counters"], 3)

        # Removing counters down to 0 triggers cast regardless of source (ruling 2024-02-02).
        r1 = remove_epochrasite_time_counters(died, 2)
        self.assertEqual(r1["time_counters"], 1)
        self.assertFalse(r1["trigger_cast"])
        r2 = remove_epochrasite_time_counters({**died, "time_counters": 1}, 1)
        self.assertEqual(r2["time_counters"], 0)
        self.assertTrue(r2["trigger_cast"])

        # Declining leaves it exiled, not suspended.
        declined = resolve_epochrasite_suspend_cast_trigger(died, accept_cast=False)
        self.assertFalse(declined["cast"])
        self.assertFalse(declined["has_suspend"])
        # Alternative cost prohibited.
        with self.assertRaises(P2B28Error):
            resolve_epochrasite_suspend_cast_trigger(died, chose_alternative_cost=True)

        # Accepted cast enters with 3 +1/+1 counters and haste while owner controls it.
        cast_ok = resolve_epochrasite_suspend_cast_trigger(died, accept_cast=True)
        self.assertTrue(cast_ok["cast"])
        self.assertEqual(cast_ok["entry_plus_one_counters"], 3)
        self.assertTrue(cast_ok["has_haste"])
        self.assertTrue(cast_ok["ignores_type_timing"])
        self.assertTrue(epochrasite_haste_active(cast_ok))
        # Losing control strips haste (ruling 2024-02-02).
        self.assertFalse(epochrasite_haste_active({**cast_ok, "controller": "p2"}))

    # ------------------------------------------------------------------
    # 6. General Leo Cristophe
    # ------------------------------------------------------------------

    def test_general_leo_cristophe_targeting_x_zero_and_fizzle(self) -> None:
        self.assertEqual(GENERAL_LEO_MAX_MANA_VALUE, 3)
        leo = {"object_id": "leo1", "zone": "battlefield", "owner": "p1", "controller": "p1"}
        x_card = {"object_id": "x1", "zone": "graveyard", "owner": "p1", "type_line": "Creature — Hydra", "mana_cost": "{X}{1}{W}"}
        big_card = {"object_id": "b1", "zone": "graveyard", "owner": "p1", "type_line": "Creature — Giant", "mana_cost": "{2}{W}{W}"}

        self.assertEqual(is_legal_general_leo_target(None, controller_seat="p1"), (True, None))
        self.assertEqual(is_legal_general_leo_target(x_card, controller_seat="p1"), (True, None))
        self.assertEqual(is_legal_general_leo_target(big_card, controller_seat="p1"), (False, "mana_value_exceeds_3"))

        # No target chosen -> still puts counters for creatures controlled.
        no_tgt = resolve_general_leo_etb(leo, None, controller_seat="p1", controlled_creatures_before=2)
        self.assertTrue(no_tgt["resolved"])
        self.assertEqual(no_tgt["counters_added"], 2)

        # Target chosen and still legal -> returns target, THEN counts (including returned creature!).
        ok = resolve_general_leo_etb(leo, x_card, controller_seat="p1", controlled_creatures_before=2)
        self.assertTrue(ok["resolved"])
        self.assertEqual(ok["returned_object_id"], "x1")
        self.assertEqual(ok["counters_added"], 3)

        # Target becomes illegal -> entire ability fizzles, ZERO counters (ruling 2025-06-06).
        fizzled = resolve_general_leo_etb(leo, x_card, controller_seat="p1", controlled_creatures_before=2, target_still_legal=False)
        self.assertTrue(fizzled["fizzled"])
        self.assertEqual(fizzled["counters_added"], 0)
        self.assertIsNone(fizzled["returned_object_id"])

    # ------------------------------------------------------------------
    # 7. Grave Sifter
    # ------------------------------------------------------------------

    def test_grave_sifter_independent_per_player_type_choices(self) -> None:
        gys = {
            "p1": [
                {"object_id": "a1", "owner": "p1", "type_line": "Creature — Elf"},
                {"object_id": "a2", "owner": "p1", "type_line": "Kindred Instant — Elf"},
                {"object_id": "a3", "owner": "p1", "type_line": "Creature — Goblin"},
            ],
            "p2": [
                {"object_id": "b1", "owner": "p2", "type_line": "Creature — Elf"},
                {"object_id": "b2", "owner": "p2", "type_line": "Creature — Goblin"},
            ],
        }
        res = resolve_grave_sifter_etb(
            ("p1", "p2"),
            active_seat="p2",
            graveyards=gys,
            chooser=lambda seat, cards: ("Elf", ("a1", "a2")) if seat == "p1" else ("Goblin", ("b2",)),
        )
        self.assertEqual(res["apnap_order"], ("p2", "p1"))
        self.assertEqual(res["returned_to_hand"], {"p2": ("b2",), "p1": ("a1", "a2")})
        self.assertEqual(res["choice_scope"], "per_player_independent")

        # Attempting to return a card NOT matching that player's chosen type is rejected (ruling 2014-11-07).
        with self.assertRaises(P2B28Error):
            resolve_grave_sifter_etb(
                ("p1", "p2"),
                active_seat="p1",
                graveyards=gys,
                chooser=lambda seat, cards: ("Elf", ("a1",)) if seat == "p1" else ("Goblin", ("b1",)),
            )

    # ------------------------------------------------------------------
    # 8. Havengul Lich
    # ------------------------------------------------------------------

    def test_havengul_lich_timing_delayed_trigger_and_cleanup(self) -> None:
        lich = {"object_id": "hl1", "zone": "battlefield", "controller": "p1", "zone_change_counter": 1}
        opp_gy_card = {
            "object_id": "oc1",
            "zone": "graveyard",
            "owner": "p2",
            "type_line": "Creature — Wizard",
            "zone_change_counter": 3,
            "oracle_text": "Flying\n{U}, {T}: Draw a card.",
        }

        act = activate_havengul_lich(lich, opp_gy_card, actor_seat="p1", current_turn=5)
        self.assertTrue(act["activated"])
        perm = act["permission"]
        self.assertEqual(perm["captured_activated_abilities"], ("{U}, {T}: Draw a card.",))

        # Timing restrictions still apply without flash (ruling 2013-04-15).
        self.assertEqual(
            can_cast_via_havengul_lich(
                perm, opp_gy_card, actor_seat="p1", current_turn=5,
                is_own_main_phase=False, stack_empty=True, has_priority=True, has_flash=False,
            ),
            (False, "sorcery_timing_required"),
        )
        # Legal with flash at instant speed.
        cast_res = cast_via_havengul_lich(
            perm, opp_gy_card, actor_seat="p1", current_turn=5,
            is_own_main_phase=False, stack_empty=False, has_priority=True, has_flash=True,
        )
        self.assertTrue(cast_res["cast"])
        trig = cast_res["delayed_trigger"]
        self.assertEqual(trig["stack_position"], "above_creature_spell")
        self.assertTrue(trig["resolves_before_spell"])

        granted = resolve_havengul_lich_delayed_trigger(trig, lich, current_turn=5)
        self.assertTrue(granted["granted"])
        self.assertEqual(granted["granted_abilities"], ("{U}, {T}: Draw a card.",))
        self.assertEqual(granted["duration"], "until_end_of_turn")

        # Permission cannot be reused.
        self.assertEqual(
            can_cast_via_havengul_lich(
                cast_res["permission"], opp_gy_card, actor_seat="p1", current_turn=5,
                is_own_main_phase=True, stack_empty=True, has_priority=True,
            ),
            (False, "permission_already_used"),
        )

        # Cleanup expires unused permissions and grants no abilities.
        cleaned = cleanup_havengul_lich_eot([perm])
        self.assertTrue(cleaned["permissions"][0]["expired"])
        self.assertEqual(cleaned["granted_abilities_remaining"], ())


if __name__ == "__main__":
    unittest.main()
