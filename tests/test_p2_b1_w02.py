"""Declarative compiler wiring, fail-closed gating, and Scryfall ruling tests for p2-w02 (p2-b1-08)."""

from __future__ import annotations

import json
from pathlib import Path
import unittest

from quorune.carddb import CardDatabase
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import (
    CapabilityRegistry,
    load_default_capability_registry,
    read_capability_registry_document,
)
from quorune.rules.p2_b1_w02 import (
    CAP_BREECHES_PIRATE_IMPULSE,
    CAP_DAVROS_DALEK_CREATOR,
    CAP_FATHOM_FLEET_CAPTAIN,
    CAP_HAVOC_EATER,
    CAP_TESAK_DOG_UNLEASH,
    CAP_ZARA_RENEGADE_RECRUITER,
    breeches_can_play_exiled,
    breeches_damage_event_triggers,
    davros_qualifying_opponents,
    fathom_fleet_captain_intervening_if,
    fathom_fleet_captain_should_trigger,
    resolve_breeches_trigger,
    resolve_davros_end_step,
    resolve_fathom_fleet_captain_trigger,
    resolve_havoc_eater_etb,
    resolve_tesak_attack_mana,
    resolve_zara_attack_trigger,
    resolve_zara_delayed_return,
    tesak_grants_unleash,
    tesak_unleash_can_block,
    tesak_unleash_entry_choice,
    zara_defending_player,
)
from common import resolve_pinned_card_db

REPO_ROOT = Path(__file__).resolve().parent.parent
FRAGMENT_PATH = REPO_ROOT / "local" / "cap-fragments" / "p2_b1_w02.json"
PROFILE = "commander_review"


def _registry_with_fragment_caps(base: CapabilityRegistry) -> CapabilityRegistry:
    raw = read_capability_registry_document(REPO_ROOT / "quorune" / "rules" / "capability-registry.json")
    if not FRAGMENT_PATH.exists():
        raise unittest.SkipTest(f"gitignored local fragment absent: {FRAGMENT_PATH}")
    frag = json.loads(FRAGMENT_PATH.read_text(encoding="utf-8"))
    caps = raw["capabilities"]
    template = next(
        c for c in (caps if isinstance(caps, list) else caps.values()) if c.get("status") == "trusted"
    )
    existing_ids = {entry["id"] for entry in caps} if isinstance(caps, list) else set(caps)
    for entry in frag["capabilities"]:
        promoted = dict(template)
        promoted["id"] = entry["id"]
        promoted["version"] = entry["version"]
        promoted["status"] = "trusted"
        promoted["official_rules"] = list(entry["official_rules"])
        promoted["supported_profiles"] = list(entry["supported_profiles"])
        promoted["dependencies"] = list(entry["dependencies"])
        promoted["implementation_components"] = list(entry["implementation_components"])
        promoted["blockers"] = []
        tests = list(entry["tests"])
        for field in (
            "positive_tests",
            "negative_tests",
            "interaction_tests",
            "multiplayer_tests",
            "privacy_tests",
            "replay_tests",
        ):
            promoted[field] = tests
        if entry["id"] in existing_ids:
            continue
        if isinstance(caps, list):
            caps.append(promoted)
        else:
            caps[entry["id"]] = promoted
        existing_ids.add(entry["id"])
    reg = CapabilityRegistry(raw)
    reg.mark_evidence_verified(base.evidence_fingerprint)
    return reg


class P2B1W02Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())
        cls.base_reg = load_default_capability_registry()
        cls.frag_reg = _registry_with_fragment_caps(cls.base_reg)

    def _compile(self, name: str, reg: CapabilityRegistry):
        card = self.db.lookup(name)
        return compile_oracle_card(card, capability_registry=reg, capability_profile=PROFILE)

    # ------------------------------------------------------------------
    # 1. Havoc Eater
    # ------------------------------------------------------------------

    def test_havoc_eater_compiler_and_fail_closed(self) -> None:
        base_ir = self._compile("Havoc Eater", self.base_reg)
        self.assertEqual(base_ir.status, "partial")
        nodes = base_ir.faces[0].nodes
        self.assertEqual(len(nodes), 2)
        self.assertTrue(nodes[0].exact)
        self.assertFalse(nodes[1].exact)
        self.assertEqual(nodes[1].template_id, "p2-b1-w02-havoc-eater-etb-v1")
        self.assertIn(CAP_HAVOC_EATER, nodes[1].capability_dependencies)

        frag_ir = self._compile("Havoc Eater", self.frag_reg)
        self.assertEqual(frag_ir.status, "exact")
        self.assertTrue(all(n.exact for n in frag_ir.faces[0].nodes))

    def test_havoc_eater_semantics(self) -> None:
        creatures = {
            "c_p2": {"id": "c_p2", "controller": "p2", "type_line": "Creature — Bear", "power": 2},
            "c_p3": {"id": "c_p3", "controller": "p3", "type_line": "Creature — Beast", "power": 5},
            "c_p4_gone": {
                "id": "c_p4_gone",
                "controller": "p4",
                "zone": "graveyard",
                "type_line": "Creature — Elf",
                "power": 4,
            },
            "c_hex": {
                "id": "c_hex",
                "controller": "p4",
                "type_line": "Creature — Wall",
                "power": 3,
                "can_be_targeted": False,
            },
            "c_neg": {"id": "c_neg", "controller": "p2", "type_line": "Creature — Plant", "power": -2},
        }
        # Positive: goads valid targets for p2 and p3; skips p4 target that left battlefield
        out = resolve_havoc_eater_etb(
            "p1",
            ("p1", "p2", "p3", "p4"),
            {"p2": "c_p2", "p3": "c_p3", "p4": "c_p4_gone"},
            creatures,
            current_turn=4,
        )
        self.assertEqual([g["creature_id"] for g in out["goaded"]], ["c_p2", "c_p3"])
        self.assertEqual(out["ignored_illegal"], ("c_p4_gone",))
        self.assertEqual(out["counters_added"], 7)

        # Negative: untargetable creature ignored; negative power clamps to 0 counters (CR 107.1b)
        out_neg = resolve_havoc_eater_etb(
            "p1",
            ("p1", "p2", "p4"),
            {"p2": "c_neg", "p4": "c_hex"},
            creatures,
        )
        self.assertEqual([g["creature_id"] for g in out_neg["goaded"]], ["c_neg"])
        self.assertEqual(out_neg["counters_added"], 0)
        self.assertEqual(out_neg["ignored_illegal"], ("c_hex",))

        # Interaction: choosing 0 targets for an opponent is legal; source left battlefield adds 0 counters
        out_left = resolve_havoc_eater_etb(
            "p1",
            ("p1", "p2", "p3"),
            {"p2": None, "p3": "c_p3"},
            creatures,
            source_on_battlefield=False,
        )
        self.assertEqual([g["creature_id"] for g in out_left["goaded"]], ["c_p3"])
        self.assertEqual(out_left["counters_added"], 0)

        # Negative: >1 target for a single opponent raises ValueError
        with self.assertRaises(ValueError):
            resolve_havoc_eater_etb("p1", ("p2",), {"p2": ["c_p2", "c_neg"]}, creatures)

    # ------------------------------------------------------------------
    # 2. Tesak, Judith's Hellhound
    # ------------------------------------------------------------------

    def test_tesak_compiler_and_fail_closed(self) -> None:
        base_ir = self._compile("Tesak, Judith's Hellhound", self.base_reg)
        self.assertEqual(base_ir.status, "partial")
        nodes = base_ir.faces[0].nodes
        self.assertEqual(len(nodes), 5)
        self.assertTrue(nodes[0].exact)
        self.assertTrue(nodes[1].exact)
        self.assertFalse(nodes[2].exact)
        self.assertEqual(nodes[2].template_id, "p2-b1-w02-tesak-other-dogs-unleash-v1")
        self.assertIn(CAP_TESAK_DOG_UNLEASH, nodes[2].capability_dependencies)
        self.assertTrue(nodes[3].exact)
        # node[4] depends only on already-trusted capabilities
        self.assertTrue(nodes[4].exact)
        self.assertTrue(nodes[4].lowerable)

        frag_ir = self._compile("Tesak, Judith's Hellhound", self.frag_reg)
        self.assertEqual(frag_ir.status, "exact")
        self.assertTrue(all(n.exact for n in frag_ir.faces[0].nodes))

    def test_tesak_rulings(self) -> None:
        # Other Dogs you control have unleash (not Tesak itself, not non-Dogs, not opponents' Dogs)
        self.assertTrue(
            tesak_grants_unleash("p1", {"id": "d1", "controller": "p1", "type_line": "Creature — Dog"})
        )
        self.assertFalse(
            tesak_grants_unleash("p1", {"id": "tesak", "controller": "p1", "type_line": "Creature — Dog"})
        )
        self.assertFalse(
            tesak_grants_unleash("p1", {"id": "c1", "controller": "p1", "type_line": "Creature — Cat"})
        )
        self.assertFalse(
            tesak_grants_unleash("p1", {"id": "d2", "controller": "p2", "type_line": "Creature — Dog"})
        )

        # Rulings 20742 & 20746: replacement choice applies regardless of origin zone, no response window
        entry = tesak_unleash_entry_choice(True, True, origin_zone="graveyard")
        self.assertTrue(entry["applied_as_replacement"])
        self.assertFalse(entry["can_respond_to_choice"])
        self.assertEqual(entry["plus_one_counters_added"], 1)

        # Ruling 20745: ANY +1/+1 counter prevents blocking
        self.assertFalse(tesak_unleash_can_block(True, 1, already_blocking=False))
        self.assertTrue(tesak_unleash_can_block(True, 0, already_blocking=False))
        # Ruling 20743: Adding a counter to an already-blocking creature does NOT remove it from combat
        self.assertTrue(tesak_unleash_can_block(True, 2, already_blocking=True))

        # Ruling 20744: Count attacking creatures at resolution, including Tesak if still on battlefield
        attackers = [
            {"id": "tesak", "type_line": "Creature — Dog", "attacking": True},
            {"id": "d1", "type_line": "Creature — Dog", "attacking": True},
            {"id": "d2", "type_line": "Creature — Dog", "attacking": False},
        ]
        self.assertEqual(resolve_tesak_attack_mana(attackers)["amount"], 2)
        self.assertEqual(resolve_tesak_attack_mana(attackers, source_on_battlefield=False)["amount"], 1)

    # ------------------------------------------------------------------
    # 3. Breeches, Brazen Plunderer
    # ------------------------------------------------------------------

    def test_breeches_compiler_and_fail_closed(self) -> None:
        base_ir = self._compile("Breeches, Brazen Plunderer", self.base_reg)
        self.assertEqual(base_ir.status, "partial")
        nodes = base_ir.faces[0].nodes
        self.assertEqual(len(nodes), 3)
        self.assertTrue(nodes[0].exact)
        self.assertFalse(nodes[1].exact)
        self.assertIn(CAP_BREECHES_PIRATE_IMPULSE, nodes[1].capability_dependencies)
        self.assertTrue(nodes[2].exact)

        frag_ir = self._compile("Breeches, Brazen Plunderer", self.frag_reg)
        self.assertEqual(frag_ir.status, "exact")

    def test_breeches_rulings(self) -> None:
        pirate1 = {"id": "pir1", "controller": "p1", "type_line": "Creature — Goblin Pirate"}
        pirate2 = {"id": "pir2", "controller": "p1", "type_line": "Creature — Human Pirate"}
        non_pirate = {"id": "np1", "controller": "p1", "type_line": "Creature — Goblin"}

        # Positive: multiple Pirates hitting p2 (combat + noncombat) and p3 triggers once covering both
        trig = breeches_damage_event_triggers(
            "p1",
            [
                {"source": pirate1, "recipient": "p2", "amount": 2, "is_combat": True},
                {"source": pirate2, "recipient": "p2", "amount": 1, "is_combat": False},
                {"source": pirate2, "recipient": "p3", "amount": 3, "is_combat": True},
                {"source": non_pirate, "recipient": "p4", "amount": 4, "is_combat": True},
            ],
        )
        self.assertTrue(trig["triggered"])
        self.assertEqual(trig["trigger_count"], 1)
        self.assertEqual(trig["damaged_opponents"], ("p2", "p3"))

        # Ruling 74340: only exile from damaged opponents (not p4)
        res = resolve_breeches_trigger(
            "p1",
            trig["damaged_opponents"],
            {
                "p2": [{"id": "c_p2_top"}],
                "p3": [{"id": "c_p3_top"}],
                "p4": [{"id": "c_p4_top"}],
            },
            turn_number=3,
        )
        self.assertEqual([p["owner"] for p in res["exiled_permissions"]], ["p2", "p3"])
        self.assertEqual(len(res["libraries"]["p4"]), 1)
        perm = res["exiled_permissions"][0]
        self.assertTrue(perm["any_color_mana"])
        self.assertTrue(perm["pay_all_costs"])

        # Ruling 74337: cannot play on future turns
        self.assertTrue(
            breeches_can_play_exiled(perm, current_turn=3, is_land_card=False, is_main_phase_empty_stack=True)
        )
        self.assertFalse(
            breeches_can_play_exiled(perm, current_turn=4, is_land_card=False, is_main_phase_empty_stack=True)
        )
        # Ruling 74338: lands require available land plays
        self.assertFalse(
            breeches_can_play_exiled(perm, current_turn=3, is_land_card=True, land_plays_remaining=0)
        )
        self.assertTrue(
            breeches_can_play_exiled(perm, current_turn=3, is_land_card=True, land_plays_remaining=1)
        )
        # Ruling 74341: departure revokes play permission
        self.assertFalse(
            breeches_can_play_exiled(perm, current_turn=3, is_land_card=False, controller_left_game=True)
        )
        self.assertFalse(
            breeches_can_play_exiled(perm, current_turn=3, is_land_card=False, owner_left_game=True)
        )

    # ------------------------------------------------------------------
    # 4. Fathom Fleet Captain
    # ------------------------------------------------------------------

    def test_fathom_fleet_captain_compiler_and_fail_closed(self) -> None:
        base_ir = self._compile("Fathom Fleet Captain", self.base_reg)
        self.assertEqual(base_ir.status, "partial")
        nodes = base_ir.faces[0].nodes
        self.assertTrue(nodes[0].exact)
        self.assertFalse(nodes[1].exact)
        self.assertIn(CAP_FATHOM_FLEET_CAPTAIN, nodes[1].capability_dependencies)

        frag_ir = self._compile("Fathom Fleet Captain", self.frag_reg)
        self.assertEqual(frag_ir.status, "exact")

    def test_fathom_fleet_captain_rulings(self) -> None:
        self_only = [{"id": "fathom_fleet_captain", "controller": "p1", "type_line": "Creature — Pirate"}]
        with_token = self_only + [
            {"id": "tok1", "controller": "p1", "type_line": "Creature — Pirate", "token": True}
        ]
        with_nontoken = self_only + [
            {"id": "pir1", "controller": "p1", "type_line": "Creature — Pirate", "token": False}
        ]

        # Ruling 39165: must control ANOTHER NONTOKEN Pirate to trigger
        self.assertFalse(fathom_fleet_captain_should_trigger("p1", self_only))
        self.assertFalse(fathom_fleet_captain_should_trigger("p1", with_token))
        self.assertTrue(fathom_fleet_captain_should_trigger("p1", with_nontoken))

        # Ruling 39165: if removed before resolution, cannot pay {2}
        lost_if = resolve_fathom_fleet_captain_trigger("p1", self_only, mana_available=6, choose_pay=True)
        self.assertFalse(lost_if["condition_met"])
        self.assertEqual(lost_if["mana_paid"], 0)
        self.assertEqual(lost_if["tokens_created"], ())

        # Ruling 39164: even with abundant mana, can only pay {2} once per trigger
        paid = resolve_fathom_fleet_captain_trigger("p1", with_nontoken, mana_available=10, choose_pay=True)
        self.assertTrue(paid["condition_met"])
        self.assertEqual(paid["mana_paid"], 2)
        self.assertEqual(len(paid["tokens_created"]), 1)
        tok = paid["tokens_created"][0]
        self.assertEqual((tok["power"], tok["toughness"], tok["keywords"]), (2, 2, ("menace",)))

        # Declining to pay creates no token
        declined = resolve_fathom_fleet_captain_trigger("p1", with_nontoken, mana_available=4, choose_pay=False)
        self.assertEqual(declined["tokens_created"], ())

    # ------------------------------------------------------------------
    # 5. Zara, Renegade Recruiter
    # ------------------------------------------------------------------

    def test_zara_compiler_and_fail_closed(self) -> None:
        base_ir = self._compile("Zara, Renegade Recruiter", self.base_reg)
        self.assertEqual(base_ir.status, "partial")
        nodes = base_ir.faces[0].nodes
        self.assertTrue(nodes[0].exact)
        self.assertFalse(nodes[1].exact)
        self.assertIn(CAP_ZARA_RENEGADE_RECRUITER, nodes[1].capability_dependencies)

        frag_ir = self._compile("Zara, Renegade Recruiter", self.frag_reg)
        self.assertEqual(frag_ir.status, "exact")

    def test_zara_rulings(self) -> None:
        # Ruling 65045: planeswalker controller is the defending player
        self.assertEqual(
            zara_defending_player({"kind": "planeswalker", "controller": "p3"}),
            "p3",
        )
        self.assertEqual(zara_defending_player({"kind": "player", "player": "p2"}), "p2")

        hand = [
            {
                "id": "wall1",
                "owner": "p2",
                "type_line": "Creature — Wall",
                "keywords": ("defender",),
            },
            {"id": "inst1", "owner": "p2", "type_line": "Instant"},
        ]

        # Negative: cannot choose a non-creature card
        with self.assertRaises(ValueError):
            resolve_zara_attack_trigger("p1", "p2", hand, chosen_card_id="inst1")

        # Rulings 65046 & 65047: defender creature enters tapped & attacking, no attack triggers
        res = resolve_zara_attack_trigger(
            "p1",
            "p2",
            hand,
            chosen_card_id="wall1",
            target_planeswalker_id="pw_jace",
        )
        entered = res["entered_permanent"]
        self.assertTrue(entered["tapped"])
        self.assertTrue(entered["attacking"])
        self.assertEqual(entered["attacking_target"], "pw_jace")
        self.assertFalse(entered["triggers_attack_abilities"])
        self.assertTrue(entered["ignores_cant_attack_restrictions"])

        # Rulings 65048 & 65049: delayed return handling
        delayed = res["delayed_return"]
        self.assertEqual(
            resolve_zara_delayed_return(delayed, still_on_battlefield=True)["action"],
            "return_to_owner_hand",
        )
        self.assertEqual(
            resolve_zara_delayed_return(delayed, still_on_battlefield=False)["action"],
            "no_op_left_battlefield",
        )
        self.assertEqual(
            resolve_zara_delayed_return(delayed, controller_left_game=True)["action"],
            "exile",
        )
        self.assertEqual(
            resolve_zara_delayed_return(delayed, owner_left_game=True)["action"],
            "leave_game_with_owner",
        )

    # ------------------------------------------------------------------
    # 6. Davros, Dalek Creator
    # ------------------------------------------------------------------

    def test_davros_compiler_and_fail_closed(self) -> None:
        base_ir = self._compile("Davros, Dalek Creator", self.base_reg)
        self.assertEqual(base_ir.status, "partial")
        nodes = base_ir.faces[0].nodes
        self.assertTrue(nodes[0].exact)
        self.assertFalse(nodes[1].exact)
        self.assertIn(CAP_DAVROS_DALEK_CREATOR, nodes[1].capability_dependencies)

        frag_ir = self._compile("Davros, Dalek Creator", self.frag_reg)
        self.assertEqual(frag_ir.status, "exact")

    def test_davros_rulings(self) -> None:
        seats = ("p1", "p2", "p3", "p4")
        # No opponent lost 3+ life -> no token, no villainous choice
        none_res = resolve_davros_end_step(
            "p1",
            seats,
            {"p2": 2, "p3": 0, "p4": 1},
            {},
        )
        self.assertEqual(none_res["tokens_created"], ())
        self.assertEqual(none_res["resolution_log"], ())

        # Rulings 12019, 12020, 12021: sequential in turn order, 1 token total even for 2+ opponents,
        # impossible discard choice (0 cards in hand) is still legal!
        qual = davros_qualifying_opponents("p1", seats, {"p2": 4, "p3": 2, "p4": 3})
        self.assertEqual(qual, ("p2", "p4"))

        res = resolve_davros_end_step(
            "p1",
            seats,
            {"p2": 4, "p3": 2, "p4": 3},
            {"p2": "draw", "p4": "discard"},
            opponent_hand_sizes={"p2": 3, "p4": 0},
        )
        self.assertEqual(len(res["tokens_created"]), 1)
        dalek = res["tokens_created"][0]
        self.assertEqual((dalek["power"], dalek["toughness"], dalek["subtypes"]), (3, 3, ("dalek",)))
        self.assertEqual(res["controller_draws"], 1)
        self.assertEqual(res["opponent_discards"], {"p4": 0})
        self.assertEqual(
            [step["opponent"] for step in res["resolution_log"]],
            ["p2", "p4"],
        )

        # Negative: invalid villainous choice rejected
        with self.assertRaises(ValueError):
            resolve_davros_end_step(
                "p1",
                seats,
                {"p2": 3},
                {"p2": "pass"},
            )


if __name__ == "__main__":
    unittest.main()
