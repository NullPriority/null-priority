"""Unit tests for P2 shared-mechanic family: p2-x-sinks.

Cards covered:
  - Geth, Lord of the Vault
  - Heroes' Podium
  - Hydra Broodmaster
  - Killer Service
  - Urianger Augurelt
  - Avenge
"""

from __future__ import annotations

import json
from pathlib import Path
import unittest

from quorune.errors import GameRuleError
from quorune.rules.p2_x_sinks import (
    ALL_CAPABILITIES,
    AVENGE_BASE_COST,
    DEPENDENCIES,
    FAMILY_NAME,
    announced_x_mana_cost,
    apply_generic_cost_reduction,
    avenge_effect_spec,
    avenge_effective_cost,
    card_mana_value_in_non_stack_zone,
    execute_geth_ability,
    execute_heroes_podium_look,
    geth_activation_cost,
    geth_effect_spec,
    heroes_podium_activation_cost,
    heroes_podium_bonus,
    heroes_podium_effect_spec,
    hydra_broodmaster_activation_cost,
    hydra_broodmaster_effect_spec,
    killer_service_end_step_effect_spec,
    killer_service_etb_effect_spec,
    resolve_avenge,
    resolve_hydra_broodmaster_monstrosity,
    resolve_killer_service_end_step,
    resolve_killer_service_etb,
    resolve_urianger_draw_arcanum,
    resolve_urianger_exile_play_trigger,
    resolve_urianger_play_arcanum,
    urianger_cast_cost_from_arcanum,
    urianger_draw_arcanum_effect_spec,
    urianger_play_arcanum_effect_spec,
    validate_announced_x,
    validate_geth_target,
)


FRAGMENT_PATH = Path(__file__).resolve().parent.parent / "scratch" / "P2_x_sinks_capabilities.json"


class P2XSinksTests(unittest.TestCase):
    # ------------------------------------------------------------------
    # Shared helpers & capability fragment
    # ------------------------------------------------------------------

    def test_fragment_matches_module_capabilities(self) -> None:
        self.assertEqual(FAMILY_NAME, "p2-x-sinks")
        self.assertEqual(set(DEPENDENCIES.keys()), set(ALL_CAPABILITIES))
        if not FRAGMENT_PATH.exists():
            self.skipTest(f"Optional local fragment not present: {FRAGMENT_PATH}")
        data = json.loads(FRAGMENT_PATH.read_text(encoding="utf-8"))
        frag_ids = tuple(entry["id"] for entry in data["capabilities"])
        self.assertEqual(frag_ids, ALL_CAPABILITIES)

    def test_announced_x_validation_and_cost_math(self) -> None:
        self.assertEqual(validate_announced_x(0), 0)
        self.assertEqual(validate_announced_x(5), 5)
        for bad in (-1, True, False, 1.5, "2", None):
            with self.assertRaises(GameRuleError):
                validate_announced_x(bad)

        cost = announced_x_mana_cost(generic_base=1, x_count=2, x_value=3, colored={"G": 1})
        self.assertEqual(cost["GENERIC"], 7)
        self.assertEqual(cost["G"], 1)
        self.assertEqual(cost["B"], 0)

        reduced = apply_generic_cost_reduction({"GENERIC": 1, "W": 2, "U": 0, "B": 0, "R": 0, "G": 0, "C": 0}, 2)
        self.assertEqual(reduced["GENERIC"], 0)
        self.assertEqual(reduced["W"], 2)

    # ------------------------------------------------------------------
    # 1. Geth, Lord of the Vault
    # ------------------------------------------------------------------

    def test_geth_reanimates_tapped_and_mills_exact_x(self) -> None:
        self.assertEqual(geth_activation_cost(3)["GENERIC"], 3)
        self.assertEqual(geth_activation_cost(3)["B"], 1)
        target = {
            "ref": "card:sol_ring_x",
            "owner": "p2",
            "zone": "graveyard",
            "types": ("artifact",),
            "mana_cost": {"X": 1, "GENERIC": 2, "B": 1},
        }
        # CR 202.3e: {X} in graveyard counts as 0 -> mana value is 3.
        self.assertEqual(card_mana_value_in_non_stack_zone(target), 3)
        validate_geth_target(
            activator="p1",
            x_value=3,
            target_card=target,
            active_opponents=("p2", "p3", "p4"),
        )
        spec = geth_effect_spec(x_value=3, target_ref="card:sol_ring_x", target_owner="p2")
        self.assertTrue(spec["tapped"])
        res = execute_geth_ability(
            activator="p1",
            x_value=3,
            target_card=target,
            active_opponents=("p2", "p3", "p4"),
            opponent_library=("lib1", "lib2", "lib3", "lib4"),
        )
        self.assertFalse(res["fizzled"])
        self.assertEqual(res["reanimated_ref"], "card:sol_ring_x")
        self.assertEqual(res["new_controller"], "p1")
        self.assertTrue(res["tapped"])
        self.assertEqual(res["milled_player"], "p2")
        self.assertEqual(res["milled_cards"], ("lib1", "lib2", "lib3"))
        self.assertEqual(res["remaining_library"], ("lib4",))

    def test_geth_rejects_overpay_own_graveyard_and_wrong_type(self) -> None:
        artifact = {"ref": "a1", "owner": "p2", "zone": "graveyard", "types": ("artifact",), "mana_value": 2}
        with self.assertRaises(GameRuleError):
            validate_geth_target(activator="p1", x_value=3, target_card=artifact, active_opponents=("p2",))

        own_gy = {"ref": "c1", "owner": "p1", "zone": "graveyard", "types": ("creature",), "mana_value": 2}
        with self.assertRaises(GameRuleError):
            validate_geth_target(activator="p1", x_value=2, target_card=own_gy, active_opponents=("p2",))

        sorcery = {"ref": "s1", "owner": "p2", "zone": "graveyard", "types": ("sorcery",), "mana_value": 2}
        with self.assertRaises(GameRuleError):
            validate_geth_target(activator="p1", x_value=2, target_card=sorcery, active_opponents=("p2",))

    def test_geth_fizzles_when_target_leaves_graveyard(self) -> None:
        exiled = {"ref": "a1", "owner": "p2", "zone": "exile", "types": ("artifact",), "mana_value": 2}
        res = execute_geth_ability(
            activator="p1",
            x_value=2,
            target_card=exiled,
            active_opponents=("p2",),
            opponent_library=("lib1", "lib2", "lib3"),
        )
        self.assertTrue(res["fizzled"])
        self.assertIsNone(res["reanimated_ref"])
        self.assertEqual(res["milled_cards"], ())
        self.assertEqual(res["remaining_library"], ("lib1", "lib2", "lib3"))

    # ------------------------------------------------------------------
    # 2. Heroes' Podium
    # ------------------------------------------------------------------

    def test_heroes_podium_bonus_and_look_reveal(self) -> None:
        self.assertEqual(heroes_podium_activation_cost(4)["GENERIC"], 4)
        self.assertEqual(heroes_podium_effect_spec(x_value=4)["bottom_order"], "random")
        battlefield = (
            {"ref": "podium", "controller": "p1", "supertypes": ("legendary",), "types": ("artifact",)},
            {"ref": "leg1", "controller": "p1", "supertypes": ("legendary",), "types": ("creature",)},
            {"ref": "leg2", "controller": "p1", "supertypes": ("legendary",), "types": ("creature",)},
            {"ref": "leg3", "controller": "p1", "supertypes": ("legendary",), "types": ("creature",)},
            {"ref": "nonleg", "controller": "p1", "supertypes": (), "types": ("creature",)},
            {"ref": "opp_leg", "controller": "p2", "supertypes": ("legendary",), "types": ("creature",)},
        )
        bonuses = heroes_podium_bonus(controller="p1", battlefield=battlefield)
        self.assertEqual(bonuses, {"leg1": 2, "leg2": 2, "leg3": 2})

        library = (
            {"ref": "c1", "supertypes": (), "types": ("land",)},
            {"ref": "c2", "supertypes": ("legendary",), "types": ("creature",)},
            {"ref": "c3", "supertypes": (), "types": ("instant",)},
            {"ref": "c4", "supertypes": (), "types": ("sorcery",)},
        )
        res = execute_heroes_podium_look(x_value=3, library=library, chosen_ref="c2", seed="turn-5")
        self.assertEqual(res["looked_refs"], ("c1", "c2", "c3"))
        self.assertEqual(res["revealed_to_hand"], "c2")
        self.assertEqual(set(res["bottomed_refs_random"]), {"c1", "c3"})
        self.assertEqual(res["new_library"][0], "c4")
        self.assertEqual(set(res["new_library"][1:]), {"c1", "c3"})

    def test_heroes_podium_counts_self_only_when_animated(self) -> None:
        battlefield = (
            {"ref": "podium", "controller": "p1", "supertypes": ("legendary",), "types": ("artifact", "creature")},
            {"ref": "leg1", "controller": "p1", "supertypes": ("legendary",), "types": ("creature",)},
        )
        self.assertEqual(heroes_podium_bonus(controller="p1", battlefield=battlefield), {"podium": 1, "leg1": 1})

    def test_heroes_podium_rejects_non_legendary_reveal(self) -> None:
        library = (
            {"ref": "c1", "supertypes": (), "types": ("creature",)},
            {"ref": "c2", "supertypes": ("legendary",), "types": ("artifact",)},
        )
        with self.assertRaises(GameRuleError):
            execute_heroes_podium_look(x_value=2, library=library, chosen_ref="c1", seed="s1")
        with self.assertRaises(GameRuleError):
            execute_heroes_podium_look(x_value=2, library=library, chosen_ref="c2", seed="s1")
        with self.assertRaises(GameRuleError):
            execute_heroes_podium_look(x_value=1, library=library, chosen_ref="c2", seed="s1")

    # ------------------------------------------------------------------
    # 3. Hydra Broodmaster
    # ------------------------------------------------------------------

    def test_hydra_broodmaster_monstrosity_and_tokens(self) -> None:
        cost = hydra_broodmaster_activation_cost(3)
        self.assertEqual(cost["GENERIC"], 6)
        self.assertEqual(cost["G"], 1)
        self.assertEqual(hydra_broodmaster_effect_spec(x_value=3)["x_value"], 3)

        res = resolve_hydra_broodmaster_monstrosity(
            x_value=3,
            on_battlefield=True,
            already_monstrous=False,
            controller="p1",
        )
        self.assertTrue(res["became_monstrous"])
        self.assertTrue(res["monstrous"])
        self.assertEqual(res["counters_added"], 3)
        self.assertTrue(res["triggered"])
        self.assertEqual(res["trigger_x"], 3)
        self.assertEqual(len(res["tokens_created"]), 3)
        for tok in res["tokens_created"]:
            self.assertEqual((tok["power"], tok["toughness"]), (3, 3))
            self.assertEqual(tok["colors"], ("G",))
            self.assertEqual(tok["subtypes"], ("Hydra",))

    def test_hydra_broodmaster_noop_when_already_monstrous_or_gone(self) -> None:
        gone = resolve_hydra_broodmaster_monstrosity(
            x_value=4, on_battlefield=False, already_monstrous=False, controller="p1"
        )
        self.assertFalse(gone["became_monstrous"])
        self.assertFalse(gone["triggered"])
        self.assertEqual(gone["tokens_created"], ())

        repeat = resolve_hydra_broodmaster_monstrosity(
            x_value=4, on_battlefield=True, already_monstrous=True, controller="p1"
        )
        self.assertFalse(repeat["became_monstrous"])
        self.assertTrue(repeat["monstrous"])
        self.assertEqual(repeat["counters_added"], 0)
        self.assertFalse(repeat["triggered"])

    def test_hydra_broodmaster_uses_announced_x_not_replaced_counters(self) -> None:
        res = resolve_hydra_broodmaster_monstrosity(
            x_value=2,
            on_battlefield=True,
            already_monstrous=False,
            controller="p1",
            counter_multiplier=2,
        )
        self.assertEqual(res["counters_added"], 4)
        self.assertEqual(res["trigger_x"], 2)
        self.assertEqual(len(res["tokens_created"]), 2)
        self.assertEqual((res["tokens_created"][0]["power"], res["tokens_created"][0]["toughness"]), (2, 2))

    # ------------------------------------------------------------------
    # 4. Killer Service
    # ------------------------------------------------------------------

    def test_killer_service_etb_and_end_step_rhino(self) -> None:
        self.assertEqual(killer_service_etb_effect_spec()["token_kind"], "food")
        self.assertTrue(killer_service_end_step_effect_spec()["optional"])

        etb = resolve_killer_service_etb(controller="p1", active_opponents=("p2", "p3", "p4"))
        self.assertEqual(etb["opponent_count"], 3)
        self.assertEqual(len(etb["tokens_created"]), 3)
        self.assertEqual(etb["tokens_created"][0]["subtypes"], ("Food",))

        declined = resolve_killer_service_end_step(
            controller="p1", pay=False, available_mana=5, sacrifice_token=None
        )
        self.assertFalse(declined["paid"])
        self.assertIsNone(declined["token_created"])

        food_tok = {"ref": "tok:food1", "controller": "p1", "is_token": True, "zone": "battlefield"}
        paid = resolve_killer_service_end_step(
            controller="p1", pay=True, available_mana=2, sacrifice_token=food_tok
        )
        self.assertTrue(paid["paid"])
        self.assertEqual(paid["mana_spent"], 2)
        self.assertEqual(paid["sacrificed_ref"], "tok:food1")
        self.assertEqual(paid["token_created"]["subtypes"], ("Rhino", "Warrior"))
        self.assertEqual((paid["token_created"]["power"], paid["token_created"]["toughness"]), (4, 4))

    def test_killer_service_accepts_any_controlled_token(self) -> None:
        treasure = {"ref": "tok:treasure1", "controller": "p1", "is_token": True, "zone": "battlefield"}
        res = resolve_killer_service_end_step(
            controller="p1", pay=True, available_mana=3, sacrifice_token=treasure
        )
        self.assertTrue(res["paid"])
        self.assertEqual(res["sacrificed_ref"], "tok:treasure1")

    def test_killer_service_rejects_nontoken_or_insufficient_mana(self) -> None:
        nontoken = {"ref": "perm:bear", "controller": "p1", "is_token": False, "zone": "battlefield"}
        with self.assertRaises(GameRuleError):
            resolve_killer_service_end_step(
                controller="p1", pay=True, available_mana=2, sacrifice_token=nontoken
            )
        opp_token = {"ref": "tok:opp", "controller": "p2", "is_token": True, "zone": "battlefield"}
        with self.assertRaises(GameRuleError):
            resolve_killer_service_end_step(
                controller="p1", pay=True, available_mana=2, sacrifice_token=opp_token
            )
        own_token = {"ref": "tok:own", "controller": "p1", "is_token": True, "zone": "battlefield"}
        with self.assertRaises(GameRuleError):
            resolve_killer_service_end_step(
                controller="p1", pay=True, available_mana=1, sacrifice_token=own_token
            )

    # ------------------------------------------------------------------
    # 5. Urianger Augurelt
    # ------------------------------------------------------------------

    def test_urianger_draw_play_arcanum_and_life_trigger(self) -> None:
        self.assertTrue(urianger_draw_arcanum_effect_spec()["face_down"])
        self.assertEqual(urianger_play_arcanum_effect_spec()["generic_discount"], 2)

        drawn = resolve_urianger_draw_arcanum(
            source_incarnation="uri:1",
            controller="p1",
            library=("card:spell1", "card:land1"),
            exile_card=True,
        )
        self.assertEqual(drawn["exiled_ref"], "card:spell1")
        self.assertTrue(drawn["face_down"])
        self.assertEqual(drawn["visible_to"], ("p1",))
        self.assertEqual(drawn["remaining_library"], ("card:land1",))

        perm = resolve_urianger_play_arcanum(
            source_incarnation="uri:1",
            controller="p1",
            turn_number=4,
            linked_exile=drawn["linked_exile"],
        )
        self.assertEqual(perm["permitted_refs"], ("card:spell1",))

        trig = resolve_urianger_exile_play_trigger(
            controller="p1", origin_zone="exile", action="cast_spell"
        )
        self.assertTrue(trig["triggered"])
        self.assertEqual(trig["life_gained"], 2)

        trig_hand = resolve_urianger_exile_play_trigger(
            controller="p1", origin_zone="hand", action="cast_spell"
        )
        self.assertFalse(trig_hand["triggered"])

    def test_urianger_generic_discount_preserves_colored_mana(self) -> None:
        perm = resolve_urianger_play_arcanum(
            source_incarnation="uri:1",
            controller="p1",
            turn_number=3,
            linked_exile={"uri:1": ("s1", "l1")},
        )
        cast = urianger_cast_cost_from_arcanum(
            {"GENERIC": 1, "W": 1, "U": 1, "B": 0, "R": 0, "G": 0, "C": 0},
            card_ref="s1",
            permission=perm,
            current_turn=3,
        )
        self.assertEqual(cast["effective_cost"]["GENERIC"], 0)
        self.assertEqual(cast["effective_cost"]["W"], 1)
        self.assertEqual(cast["effective_cost"]["U"], 1)
        self.assertTrue(cast["triggers_life_gain"])

        land_play = urianger_cast_cost_from_arcanum(
            {}, card_ref="l1", permission=perm, current_turn=3, is_land=True
        )
        self.assertTrue(land_play["allowed"])
        self.assertIsNone(land_play["effective_cost"])

    def test_urianger_rejects_expired_or_unlinked_incarnation_card(self) -> None:
        perm_old = resolve_urianger_play_arcanum(
            source_incarnation="uri:2",
            controller="p1",
            turn_number=3,
            linked_exile={"uri:1": ("old_card",)},
        )
        with self.assertRaises(GameRuleError):
            urianger_cast_cost_from_arcanum(
                {"GENERIC": 3, "W": 0, "U": 0, "B": 0, "R": 0, "G": 0, "C": 0},
                card_ref="old_card",
                permission=perm_old,
                current_turn=3,
            )
        perm = resolve_urianger_play_arcanum(
            source_incarnation="uri:1",
            controller="p1",
            turn_number=3,
            linked_exile={"uri:1": ("s1",)},
        )
        with self.assertRaises(GameRuleError):
            urianger_cast_cost_from_arcanum(
                {"GENERIC": 3, "W": 0, "U": 0, "B": 0, "R": 0, "G": 0, "C": 0},
                card_ref="s1",
                permission=perm,
                current_turn=4,
            )

    # ------------------------------------------------------------------
    # 6. Avenge
    # ------------------------------------------------------------------

    def test_avenge_cost_discount_and_destroy_life_gain(self) -> None:
        self.assertEqual(avenge_effect_spec()["self_generic_discount"], 2)
        self.assertEqual(
            avenge_effective_cost(caster="p1", attacked_you_on_last_turn={"p2": False, "p3": False}),
            AVENGE_BASE_COST,
        )
        discounted = avenge_effective_cost(
            caster="p1", attacked_you_on_last_turn={"p2": False, "p3": True, "p4": False}
        )
        self.assertEqual(discounted["GENERIC"], 2)
        self.assertEqual(discounted["W"], 2)

        battlefield = (
            {"ref": "c1", "types": ("creature",)},
            {"ref": "c2", "types": ("artifact", "creature")},
            {"ref": "c3", "types": ("creature",)},
            {"ref": "a1", "types": ("artifact",)},
        )
        res = resolve_avenge(controller="p1", battlefield=battlefield)
        self.assertEqual(res["destroyed_refs"], ("c1", "c2", "c3"))
        self.assertEqual(res["life_gained"], 3)

    def test_avenge_excludes_indestructible_regenerated_and_noncreatures(self) -> None:
        battlefield = (
            {"ref": "normal", "types": ("creature",)},
            {"ref": "indestruct", "types": ("creature",), "indestructible": True},
            {"ref": "regen", "types": ("creature",), "regeneration_shield": True},
            {"ref": "prevented", "types": ("creature",), "destroy_prevented": True},
            {"ref": "enchant", "types": ("enchantment",)},
        )
        res = resolve_avenge(controller="p1", battlefield=battlefield)
        self.assertEqual(res["destroyed_refs"], ("normal",))
        self.assertEqual(res["regenerated_refs"], ("regen",))
        self.assertEqual(set(res["survived_refs"]), {"indestruct", "regen", "prevented"})
        self.assertEqual(res["life_gained"], 1)

    # ------------------------------------------------------------------
    # Replay / determinism
    # ------------------------------------------------------------------

    def test_p2_x_sinks_determinism(self) -> None:
        library = tuple({"ref": f"c{i}", "supertypes": (), "types": ("instant",)} for i in range(6))
        a = execute_heroes_podium_look(x_value=5, library=library, chosen_ref=None, seed="replay-42")
        b = execute_heroes_podium_look(x_value=5, library=library, chosen_ref=None, seed="replay-42")
        self.assertEqual(a, b)


if __name__ == "__main__":
    unittest.main()
