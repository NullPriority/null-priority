"""Tests for P2 shared-mechanic family ``p2-equip-token``.

Covers:
- Assault Suit (#194)
- Conformer Shuriken
- Psychic Paper
- Astrologian's Planisphere
- Blue Mage's Cane
- Dancer's Chakrams

Includes positive, negative, multiplayer/privacy, replay-hash, and live
candidate287 catalog/owner-parity assertions.
"""
from __future__ import annotations

import os
import unittest

from quorune.carddb import CardDatabase
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.p2_equip_token import (
    FAMILY_ID,
    FAMILY_SPECS,
    JOB_SELECT_TOKEN_PROFILE,
    canonical_state_hash,
    choose_psychic_paper_identity,
    evaluate_assault_suit_static,
    evaluate_assault_suit_upkeep_trigger,
    evaluate_blue_mages_cane_attack,
    evaluate_blue_mages_cane_static,
    evaluate_conformer_shuriken_attack,
    evaluate_dancers_chakrams_static,
    evaluate_planisphere_static,
    evaluate_planisphere_trigger,
    evaluate_psychic_paper_static,
    get_family_spec,
    project_equip_token_public_state,
    validate_family_equip_owners,
)


class P2EquipTokenOwnerParityTests(unittest.TestCase):
    def test_all_six_cards_validate_through_existing_equip_owner(self):
        validated = validate_family_equip_owners()
        self.assertEqual(set(validated.keys()), set(FAMILY_SPECS.keys()))
        self.assertEqual(6, len(validated))
        self.assertEqual("{3}", validated["Assault Suit"].cost_text)
        self.assertEqual("{2}", validated["Conformer Shuriken"].cost_text)
        self.assertEqual("{2}", validated["Psychic Paper"].cost_text)
        self.assertEqual("{2}", validated["Astrologian's Planisphere"].cost_text)
        self.assertEqual("{2}", validated["Blue Mage's Cane"].cost_text)
        self.assertEqual("{3}", validated["Dancer's Chakrams"].cost_text)

    def test_unknown_card_rejected(self):
        with self.assertRaises(KeyError):
            get_family_spec("Not A Real Equipment")

    def test_pinned_catalog_equip_and_job_select_nodes_are_exact(self):
        pinned_db = os.environ.get("QUORUNE_PINNED_CARD_DB")
        if not pinned_db or not os.path.exists(pinned_db):
            self.skipTest("QUORUNE_PINNED_CARD_DB not configured")
        db = CardDatabase(pinned_db)
        registry = load_default_capability_registry()
        try:
            for name, spec in FAMILY_SPECS.items():
                card = db.lookup(name)
                ir = compile_oracle_card(card, capability_registry=registry)
                nodes = ir.faces[0].nodes
                with self.subTest(card=name):
                    equip_nodes = [n for n in nodes if "equip" in n.mechanics]
                    self.assertEqual(1, len(equip_nodes))
                    self.assertTrue(equip_nodes[0].exact)
                    self.assertEqual(spec.equip_line, equip_nodes[0].text)
                    job_nodes = [n for n in nodes if "job select" in n.mechanics]
                    if spec.has_job_select:
                        self.assertEqual(1, len(job_nodes))
                        self.assertTrue(job_nodes[0].exact)
                        self.assertEqual("create-attached-equipment-token-v2", job_nodes[0].template_id)
                    else:
                        self.assertEqual(0, len(job_nodes))
        finally:
            db.close()


class P2EquipTokenPositiveAndNegativeTests(unittest.TestCase):
    def test_assault_suit_static_and_upkeep_donation(self):
        # Positive: donated creature gets +2/+2, haste, cannot be sacrificed, cannot attack owner or their PW.
        res = evaluate_assault_suit_static(
            base_power=3,
            base_toughness=3,
            existing_keywords=("vigilance",),
            equipment_controller="A",
            creature_controller="B",
            attack_target_controller="A",
            attack_target_is_planeswalker=True,
        )
        self.assertEqual(5, res["power"])
        self.assertEqual(5, res["toughness"])
        self.assertIn("haste", res["keywords"])
        self.assertIn("vigilance", res["keywords"])
        self.assertFalse(res["can_be_sacrificed"])
        self.assertFalse(res["can_attack_target"])

        # Can attack a third opponent C.
        attack_c = evaluate_assault_suit_static(
            base_power=3,
            base_toughness=3,
            equipment_controller="A",
            creature_controller="B",
            attack_target_controller="C",
        )
        self.assertTrue(attack_c["can_attack_target"])

        # Upkeep donation positive & negative.
        donated = evaluate_assault_suit_upkeep_trigger(
            equipment_controller="A",
            active_player="B",
            equipped_creature_id="c1",
            equipped_creature_tapped=True,
            accept_donation=True,
        )
        self.assertTrue(donated["triggered"])
        self.assertTrue(donated["donated"])
        self.assertEqual("B", donated["new_controller"])
        self.assertEqual("until_end_of_turn", donated["duration"])
        self.assertFalse(donated["tapped_after"])

        declined = evaluate_assault_suit_upkeep_trigger(
            equipment_controller="A",
            active_player="B",
            equipped_creature_id="c1",
            equipped_creature_tapped=True,
            accept_donation=False,
        )
        self.assertTrue(declined["triggered"])
        self.assertFalse(declined["donated"])
        self.assertTrue(declined["tapped_after"])

        own_upkeep = evaluate_assault_suit_upkeep_trigger(
            equipment_controller="A",
            active_player="A",
            equipped_creature_id="c1",
            equipped_creature_tapped=False,
            accept_donation=True,
        )
        self.assertFalse(own_upkeep["triggered"])

        unattached = evaluate_assault_suit_upkeep_trigger(
            equipment_controller="A",
            active_player="B",
            equipped_creature_id=None,
            equipped_creature_tapped=False,
            accept_donation=True,
        )
        self.assertFalse(unattached["triggered"])

    def test_conformer_shuriken_attack_trigger(self):
        # Positive: target has greater power (5 > 2 -> 3 counters).
        pos = evaluate_conformer_shuriken_attack(
            attacker_id="a1",
            attacker_power=2,
            defending_player="B",
            target_creature_id="b1",
            target_controller="B",
            target_power=5,
        )
        self.assertTrue(pos["legal"])
        self.assertTrue(pos["tap_target"])
        self.assertEqual(3, pos["counters_added"])
        self.assertEqual(5, pos["new_power"])

        # Equal or smaller power still taps, adds 0 counters.
        eq = evaluate_conformer_shuriken_attack(
            attacker_id="a1",
            attacker_power=4,
            defending_player="B",
            target_creature_id="b2",
            target_controller="B",
            target_power=4,
        )
        self.assertTrue(eq["legal"])
        self.assertTrue(eq["tap_target"])
        self.assertEqual(0, eq["counters_added"])

        # Negative: wrong controller (seat C != defending player B).
        neg = evaluate_conformer_shuriken_attack(
            attacker_id="a1",
            attacker_power=2,
            defending_player="B",
            target_creature_id="c1",
            target_controller="C",
            target_power=6,
        )
        self.assertFalse(neg["legal"])
        self.assertEqual("target_not_controlled_by_defending_player", neg["reason"])

    def test_psychic_paper_choice_and_static_replacement(self):
        choice = choose_psychic_paper_identity(
            chosen_card_name="Snapcaster Mage",
            chosen_creature_type="wizard",
        )
        self.assertEqual("Snapcaster Mage", choice["chosen_name"])
        self.assertEqual("wizard", choice["chosen_creature_type"].casefold())

        static = evaluate_psychic_paper_static(
            chosen_name=choice["chosen_name"],
            chosen_creature_type=choice["chosen_creature_type"],
            existing_keywords=("flying",),
        )
        self.assertTrue(static["cant_be_blocked"])
        self.assertIn("ward {1}", static["keywords"])
        self.assertIn("flying", static["keywords"])
        self.assertEqual("Snapcaster Mage", static["name"])
        self.assertEqual(1, len(static["creature_types"]))

        # Negative cases.
        with self.assertRaises(ValueError):
            choose_psychic_paper_identity(chosen_card_name="   ", chosen_creature_type="Wizard")
        with self.assertRaises(ValueError):
            choose_psychic_paper_identity(chosen_card_name="Bear", chosen_creature_type="NotATypeXYZ")
        with self.assertRaises(ValueError):
            evaluate_psychic_paper_static(chosen_name=None, chosen_creature_type="Wizard")

    def test_astrologians_planisphere_static_and_triggers(self):
        static = evaluate_planisphere_static(existing_subtypes=("Hero",))
        self.assertEqual(("Hero", "Wizard"), static["subtypes"])
        self.assertEqual(JOB_SELECT_TOKEN_PROFILE, static["token_profile"])

        # Noncreature cast triggers; creature cast does not.
        self.assertTrue(evaluate_planisphere_trigger(
            event_kind="spell.cast", controller_seat="A", actor_seat="A", is_creature_spell=False
        )["triggered"])
        self.assertFalse(evaluate_planisphere_trigger(
            event_kind="spell.cast", controller_seat="A", actor_seat="A", is_creature_spell=True
        )["triggered"])

        # Only 3rd card drawn each turn triggers.
        for draw_num, expected in ((1, False), (2, False), (3, True), (4, False)):
            res = evaluate_planisphere_trigger(
                event_kind="card.draw",
                controller_seat="A",
                actor_seat="A",
                cards_drawn_this_turn=draw_num,
            )
            self.assertEqual(expected, res["triggered"])

        # Opponent actions never trigger.
        self.assertFalse(evaluate_planisphere_trigger(
            event_kind="spell.cast", controller_seat="A", actor_seat="B", is_creature_spell=False
        )["triggered"])

    def test_blue_mages_cane_static_and_attack_copy(self):
        static = evaluate_blue_mages_cane_static(base_power=1, base_toughness=1, existing_subtypes=("Hero",))
        self.assertEqual((1, 3), (static["power"], static["toughness"]))
        self.assertEqual(("Hero", "Wizard"), static["subtypes"])

        # Positive: exile, copy, and cast for {3}.
        pos = evaluate_blue_mages_cane_attack(
            defending_player="B",
            target_card_id="gy-1",
            target_owner="B",
            target_zone="graveyard",
            target_types=("Instant",),
            accept_cast_copy=True,
            available_generic_mana=3,
        )
        self.assertTrue(pos["legal"])
        self.assertTrue(pos["exiled"])
        self.assertTrue(pos["copied"])
        self.assertTrue(pos["cast_copy"])
        self.assertEqual("{3}", pos["mana_spent"])

        # Up to one: 0 targets is legal.
        zero = evaluate_blue_mages_cane_attack(
            defending_player="B",
            target_card_id=None,
            target_owner=None,
            target_zone=None,
        )
        self.assertTrue(zero["legal"])
        self.assertFalse(zero["exiled"])

        # Insufficient mana still exiles & copies, does not cast.
        low_mana = evaluate_blue_mages_cane_attack(
            defending_player="B",
            target_card_id="gy-1",
            target_owner="B",
            target_zone="graveyard",
            target_types=("Sorcery",),
            accept_cast_copy=True,
            available_generic_mana=2,
        )
        self.assertTrue(low_mana["exiled"])
        self.assertFalse(low_mana["cast_copy"])

        # Negative: wrong owner or wrong card type.
        self.assertFalse(evaluate_blue_mages_cane_attack(
            defending_player="B", target_card_id="gy-2", target_owner="C",
            target_zone="graveyard", target_types=("Instant",),
        )["legal"])
        self.assertFalse(evaluate_blue_mages_cane_attack(
            defending_player="B", target_card_id="gy-3", target_owner="B",
            target_zone="graveyard", target_types=("Creature",),
        )["legal"])

    def test_dancers_chakrams_static_and_other_commander_anthem(self):
        # Attached to a non-commander Hero token: still buffs OTHER commanders you control!
        res = evaluate_dancers_chakrams_static(
            equipped_id="hero-1",
            equipped_controller="A",
            base_power=1,
            base_toughness=1,
            existing_subtypes=("Hero",),
            battlefield_creatures=(
                {"id": "hero-1", "controller": "A", "is_commander": False},
                {"id": "cmd-a", "controller": "A", "is_commander": True},
                {"id": "cmd-b", "controller": "B", "is_commander": True},
                {"id": "norm-a", "controller": "A", "is_commander": False},
            ),
        )
        self.assertEqual((3, 3), (res["power"], res["toughness"]))
        self.assertEqual(("Hero", "Performer"), res["subtypes"])
        self.assertIn("lifelink", res["keywords"])
        self.assertEqual(("cmd-a",), res["buffed_other_commander_ids"])

        # Attached to a commander: does NOT double-buff itself; only buffs partner commander.
        res_cmd = evaluate_dancers_chakrams_static(
            equipped_id="cmd-a1",
            equipped_controller="A",
            base_power=2,
            base_toughness=2,
            battlefield_creatures=(
                {"id": "cmd-a1", "controller": "A", "is_commander": True},
                {"id": "cmd-a2", "controller": "A", "is_commander": True},
            ),
        )
        self.assertEqual(("cmd-a2",), res_cmd["buffed_other_commander_ids"])


class P2EquipTokenMultiplayerPrivacyReplayTests(unittest.TestCase):
    def _sample_state(self) -> dict:
        return {
            "family": FAMILY_ID,
            "hands": {
                "A": ["secret-a1", "secret-a2"],
                "B": ["secret-b1"],
                "C": ["secret-c1", "secret-c2", "secret-c3"],
                "D": [],
            },
            "attachments": {
                "eq-assault": {"card": "Assault Suit", "attached_to": "c1", "controller": "A"},
                "eq-paper": {
                    "card": "Psychic Paper",
                    "attached_to": "hero-1",
                    "controller": "A",
                    "chosen_name": "Snapcaster Mage",
                    "chosen_creature_type": "Wizard",
                },
            },
        }

    def test_four_seat_privacy_projection(self):
        state = self._sample_state()
        for seat in ("A", "B", "C", "D"):
            view = project_equip_token_public_state(state, seat)
            self.assertEqual(state["hands"][seat], view["own_hand"])
            self.assertEqual(state["attachments"], view["public_attachments"])
            self.assertNotIn(seat, view["opponent_hand_counts"])
            for other in ("A", "B", "C", "D"):
                if other != seat:
                    self.assertEqual(len(state["hands"][other]), view["opponent_hand_counts"][other])
                    for secret in state["hands"][other]:
                        self.assertNotIn(secret, repr(view))

    def test_replay_hash_is_deterministic_and_mutation_sensitive(self):
        s1 = self._sample_state()
        s2 = self._sample_state()
        h1 = canonical_state_hash(s1)
        h2 = canonical_state_hash(s2)
        self.assertEqual(h1, h2)
        self.assertEqual(64, len(h1))

        s2["attachments"]["eq-paper"]["chosen_name"] = "Ragavan, Nimble Pilferer"
        self.assertNotEqual(h1, canonical_state_hash(s2))


if __name__ == "__main__":
    unittest.main()
