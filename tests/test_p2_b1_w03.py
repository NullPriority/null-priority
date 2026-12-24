from __future__ import annotations

import json
from pathlib import Path
import unittest

from common import resolve_pinned_card_db
from quorune.carddb import CardDatabase
from quorune.compiler.p2_face_registry import discover_p2_face_handlers
from quorune.oracle_ir import compile_oracle_card, generated_programs
from quorune.rules.capabilities import (
    CapabilityRegistry,
    load_default_capability_registry,
    read_capability_registry_document,
)
from quorune.rules.p2_b1_w03 import (
    CAP_LEGATE_LANIUS,
    CAP_MOIRA_BROWN,
    CAP_OVERSEER_VAULT_76,
    CAP_STRONG_RADIATION,
    CAP_THE_MASTER,
    CAP_VAULT_101,
    FAMILY_CARDS,
    RESIDUAL_CARDS,
    WASTELAND_SURVIVAL_GUIDE_EQUIP_COST,
    WASTELAND_SURVIVAL_GUIDE_NAME,
    WASTELAND_SURVIVAL_GUIDE_TYPE_LINE,
    apply_strong_life_change_replacement,
    build_bundle_replay_digest,
    build_strong_radiation_replacement_effect,
    create_wasteland_survival_guide_token,
    decimate_sacrifice_count,
    is_legal_master_transcendent_target,
    moira_brown_attack_valid_target,
    overseer_first_contact_trigger_count,
    resolve_legate_lanius_decimate,
    resolve_overseer_beginning_of_combat,
    resolve_radiation_trigger_with_strong,
    resolve_strong_enrage_damage,
    resolve_the_master_transcendent_activate,
    resolve_vault_101_chapter_2_or_3,
    wasteland_survival_guide_bonus,
)
from native_database_fixture import native_database_teardown

_ROOT = Path(__file__).resolve().parent.parent
_PINNED_DB = resolve_pinned_card_db()
_DEFAULT_REGISTRY_PATH = _ROOT / "quorune" / "rules" / "capability-registry.json"
_FRAGMENT_PATH = _ROOT / "local" / "cap-fragments" / "p2_b1_w03.json"

_WIRED_SPECS: tuple[tuple[str, str, int, str], ...] = (
    ("Legate Lanius, Caesar's Ace", CAP_LEGATE_LANIUS, 0, "p2-b1-w03-legate-lanius-decimate-v1"),
    ("Moira Brown, Guide Author", CAP_MOIRA_BROWN, 0, "p2-b1-w03-moira-brown-etb-v1"),
    ("Overseer of Vault 76", CAP_OVERSEER_VAULT_76, 1, "p2-b1-w03-overseer-of-vault-76-combat-v1"),
    ("Strong, the Brutish Thespian", CAP_STRONG_RADIATION, 2, "p2-b1-w03-strong-radiation-life-gain-v1"),
    ("The Master, Transcendent", CAP_THE_MASTER, 1, "p2-b1-w03-the-master-transcendent-reanimate-v1"),
    ("Vault 101: Birthday Party", CAP_VAULT_101, 1, "p2-b1-w03-vault-101-birthday-party-ch2-v1"),
)
_STAGE_B_CARDS: frozenset[str] = frozenset({
    "Overseer of Vault 76",
    "Strong, the Brutish Thespian",
    "Vault 101: Birthday Party",
})


def _load_fragment_capabilities() -> list[dict]:
    if not _FRAGMENT_PATH.exists():
        raise unittest.SkipTest(f"gitignored local fragment absent: {_FRAGMENT_PATH}")
    data = json.loads(_FRAGMENT_PATH.read_text(encoding="utf-8"))
    return list(data["capabilities"])


def _registry_with_fragment_caps(*, promote_to_trusted: bool = False) -> CapabilityRegistry:
    raw = read_capability_registry_document(_DEFAULT_REGISTRY_PATH)
    caps = list(raw["capabilities"])
    existing_ids = {entry["id"] for entry in caps}
    for entry in _load_fragment_capabilities():
        if entry["id"] not in existing_ids:
            clone = dict(entry)
            if promote_to_trusted:
                clone["status"] = "trusted"
                clone["blockers"] = []
            caps.append(clone)
    raw["capabilities"] = caps
    registry = CapabilityRegistry(raw, _owns_document=True)
    registry.mark_evidence_verified(load_default_capability_registry()._evidence_fingerprint)
    return registry


def _registry_without_cap(cap_id: str) -> CapabilityRegistry:
    raw = read_capability_registry_document(_DEFAULT_REGISTRY_PATH)
    raw["capabilities"] = [entry for entry in raw["capabilities"] if entry["id"] != cap_id]
    registry = CapabilityRegistry(raw, _owns_document=True)
    registry.mark_evidence_verified(load_default_capability_registry()._evidence_fingerprint)
    return registry


class P2B1W03CompilerAndRulesTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(_PINNED_DB)
        cls.default_reg = load_default_capability_registry()
        cls.reg_with_specified_caps = _registry_with_fragment_caps(promote_to_trusted=False)
        cls.reg_with_caps = _registry_with_fragment_caps(promote_to_trusted=True)

    tearDownClass = native_database_teardown(temporary_attribute=None)

    # ------------------------------------------------------------------
    # Compiler wiring, fail-closed gating, and fragment validation
    # ------------------------------------------------------------------

    def test_p2_b1_w03_handlers_discovered(self) -> None:
        handlers = discover_p2_face_handlers(refresh=True)
        claimed = {
            name
            for handler in handlers
            if handler.source.startswith("p2_wire_specs.p2_b1_w03:p2-b1-w03-")
            for name in handler.face_names
        }
        self.assertEqual(claimed, set(RESIDUAL_CARDS))

    def test_p2_b1_w03_fragment_deps_exist_and_trusted(self) -> None:
        raw = read_capability_registry_document(_DEFAULT_REGISTRY_PATH)
        by_id = {entry["id"]: entry["status"] for entry in raw["capabilities"]}
        fragment_caps = _load_fragment_capabilities()
        self.assertEqual(len(fragment_caps), 6)
        for entry in fragment_caps:
            with self.subTest(cap=entry["id"]):
                self.assertNotIn(entry["id"], by_id)
                self.assertEqual(entry["status"], "specified")
                self.assertTrue(entry["blockers"])
                self.assertTrue(entry["dependencies"])
                for dep in entry["dependencies"]:
                    self.assertEqual(by_id.get(dep), "trusted", f"Missing or untrusted dep: {dep}")
        # Stage A fragment caps (status=specified) must fail closed during compilation.
        for card_name, cap_id, _node_idx, _tpl in _WIRED_SPECS:
            with self.subTest(card=card_name, status="specified"):
                record = self.db.lookup(card_name)
                ir = compile_oracle_card(
                    record,
                    capability_registry=self.reg_with_specified_caps,
                    capability_profile="commander_review",
                )
                self.assertNotEqual(ir.status, "exact")
                self.assertTrue(ir.material_residuals)
                blockers = {b for r in ir.material_residuals for b in r.blockers}
                self.assertTrue(any(cap_id in b for b in blockers), blockers)

    def test_p2_b1_w03_all_cards_exact_with_caps(self) -> None:
        for card_name, cap_id, node_idx, expected_tpl in _WIRED_SPECS:
            with self.subTest(card=card_name):
                record = self.db.lookup(card_name)
                ir = compile_oracle_card(
                    record,
                    capability_registry=self.reg_with_caps,
                    capability_profile="commander_review",
                )
                self.assertEqual(ir.status, "exact")
                self.assertEqual(ir.material_residuals, ())
                node = ir.faces[0].nodes[node_idx]
                self.assertEqual(node.template_id, expected_tpl)
                self.assertTrue(node.exact)
                if card_name in _STAGE_B_CARDS:
                    self.assertTrue(node.lowerable)
                else:
                    self.assertFalse(node.lowerable)
                self.assertIn(cap_id, node.capability_closure)
                programs = generated_programs(
                    self.db,
                    record,
                    capability_registry=self.reg_with_caps,
                    capability_profile="commander_review",
                )
                self.assertIsInstance(programs, list)
                for prog in programs:
                    self.assertTrue(prog.key)

    def test_p2_b1_w03_fail_closed_missing_cap_and_none_registry(self) -> None:
        for card_name, cap_id, _node_idx, _tpl in _WIRED_SPECS:
            with self.subTest(card=card_name, cap=cap_id):
                record = self.db.lookup(card_name)
                reg_missing = _registry_without_cap(cap_id)
                ir_missing = compile_oracle_card(
                    record,
                    capability_registry=reg_missing,
                    capability_profile="commander_review",
                )
                self.assertNotEqual(ir_missing.status, "exact")
                blockers_missing = {
                    b for r in ir_missing.material_residuals for b in r.blockers
                }
                self.assertIn(f"capability:missing:{cap_id}", blockers_missing)

                ir_none = compile_oracle_card(
                    record,
                    capability_registry=None,
                    capability_profile="commander_review",
                )
                self.assertNotEqual(ir_none.status, "exact")
                blockers_none = {
                    b for r in ir_none.material_residuals for b in r.blockers
                }
                self.assertIn(f"capability:{cap_id}", blockers_none)

    def test_p2_b1_w03_preserves_already_exact_nodes(self) -> None:
        checks = (
            ("Legate Lanius, Caesar's Ace", 1, "fixed-counter-public-zone-trigger-v1"),
            ("Moira Brown, Guide Author", 1, "fixed-counter-public-attack-trigger-v1"),
            ("Overseer of Vault 76", 0, "fixed-counter-public-zone-trigger-v1"),
            ("Strong, the Brutish Thespian", 0, "printed-keyword-list-v1"),
            ("Strong, the Brutish Thespian", 1, "fixed-counter-source-received-damage-trigger-v1"),
            ("The Master, Transcendent", 0, "place-fixed-player-counter-target-any-v1"),
            ("Vault 101: Birthday Party", 0, "ordinary-saga-chapter-1-v1"),
        )
        for card_name, idx, expected_tpl in checks:
            with self.subTest(card=card_name, node_index=idx):
                record = self.db.lookup(card_name)
                ir = compile_oracle_card(
                    record,
                    capability_registry=self.reg_with_caps,
                    capability_profile="commander_review",
                )
                node = ir.faces[0].nodes[idx]
                self.assertEqual(node.template_id, expected_tpl)
                self.assertTrue(node.exact)
                self.assertTrue(node.lowerable)

    # ------------------------------------------------------------------
    # 1. Legate Lanius, Caesar's Ace
    # ------------------------------------------------------------------

    def test_p2_b1_w03_legate_lanius_decimate_and_counters(self) -> None:
        # Scryfall ruling (2024-03-08): 0->0, 1..10->1, 11..20->2, 21->3.
        self.assertEqual(decimate_sacrifice_count(0), 0)
        for n in range(1, 11):
            self.assertEqual(decimate_sacrifice_count(n), 1)
        for n in range(11, 21):
            self.assertEqual(decimate_sacrifice_count(n), 2)
        self.assertEqual(decimate_sacrifice_count(21), 3)

        creatures = [
            {"id": "p1-lanius", "controller": "p1", "type_line": "Legendary Creature — Human Soldier"},
            *[{"id": f"p2-c{i}", "controller": "p2", "type_line": "Creature — Token"} for i in range(1, 12)],
            {"id": "p3-c1", "controller": "p3", "type_line": "Creature — Goblin"},
            {"id": "p4-art", "controller": "p4", "type_line": "Artifact — Sol Ring"},
        ]
        res = resolve_legate_lanius_decimate(
            creatures,
            seats=("p1", "p2", "p3", "p4"),
            active_seat="p1",
            controller="p1",
            choices_by_opponent={"p2": ("p2-c1", "p2-c11"), "p3": ("p3-c1",), "p4": ()},
        )
        self.assertEqual(res.order, ("p2", "p3", "p4"))
        self.assertEqual(res.required_by_opponent, {"p2": 2, "p3": 1, "p4": 0})
        self.assertEqual(res.total_sacrificed, 3)
        self.assertEqual(res.counters_gained_by_lanius, 3)
        self.assertNotIn("p2-c1", res.remaining_creature_ids)
        self.assertNotIn("p3-c1", res.remaining_creature_ids)
        self.assertIn("p1-lanius", res.remaining_creature_ids)

        # If Legate Lanius left the battlefield before resolution, sacrifices still happen, 0 counters gained.
        res_gone = resolve_legate_lanius_decimate(
            creatures,
            seats=("p1", "p2", "p3", "p4"),
            active_seat="p1",
            controller="p1",
            choices_by_opponent={"p2": ("p2-c1", "p2-c2"), "p3": ("p3-c1",), "p4": ()},
            lanius_on_battlefield=False,
        )
        self.assertEqual(res_gone.total_sacrificed, 3)
        self.assertEqual(res_gone.counters_gained_by_lanius, 0)

        # Negative cases: wrong count, duplicate choice, opponent choosing another player's creature.
        with self.assertRaises(ValueError):
            resolve_legate_lanius_decimate(
                creatures,
                seats=("p1", "p2", "p3", "p4"),
                active_seat="p1",
                controller="p1",
                choices_by_opponent={"p2": ("p2-c1",), "p3": ("p3-c1",), "p4": ()},
            )
        with self.assertRaises(ValueError):
            resolve_legate_lanius_decimate(
                creatures,
                seats=("p1", "p2", "p3", "p4"),
                active_seat="p1",
                controller="p1",
                choices_by_opponent={"p2": ("p2-c1", "p2-c1"), "p3": ("p3-c1",), "p4": ()},
            )
        with self.assertRaises(ValueError):
            resolve_legate_lanius_decimate(
                creatures,
                seats=("p1", "p2", "p3", "p4"),
                active_seat="p1",
                controller="p1",
                choices_by_opponent={"p2": ("p2-c1", "p3-c1"), "p3": ("p3-c1",), "p4": ()},
            )

    # ------------------------------------------------------------------
    # 2. Moira Brown, Guide Author
    # ------------------------------------------------------------------

    def test_p2_b1_w03_moira_brown_token_and_quest_bonus(self) -> None:
        token = create_wasteland_survival_guide_token(token_id="tok-1", controller="p1")
        self.assertEqual(token.name, WASTELAND_SURVIVAL_GUIDE_NAME)
        self.assertEqual(token.colors, ())
        self.assertEqual(token.type_line, WASTELAND_SURVIVAL_GUIDE_TYPE_LINE)
        self.assertEqual(token.equip_cost, WASTELAND_SURVIVAL_GUIDE_EQUIP_COST)
        self.assertTrue(token.is_token)
        self.assertIsNone(token.attached_to)

        perms = [
            {"id": "moira", "controller": "p1", "type_line": "Legendary Creature", "counters": {"quest": 2, "+1/+1": 5}},
            {"id": "guide", "controller": "p1", "type_line": "Artifact — Book Equipment", "counters": {"quest": 1}},
            {"id": "land1", "controller": "p1", "type_line": "Land", "counters": {"quest": 1}},
            {"id": "opp1", "controller": "p2", "type_line": "Creature", "counters": {"quest": 9}},
        ]
        # Counts ALL quest counters among permanents you control (including lands & guide), ignores non-quest & opponents.
        self.assertEqual(wasteland_survival_guide_bonus(perms, controller="p1"), (4, 4))
        self.assertEqual(wasteland_survival_guide_bonus(perms, controller="p2"), (9, 9))

        # Attack trigger target validation: nonland permanent you control.
        self.assertTrue(moira_brown_attack_valid_target(perms[0], controller="p1"))
        self.assertTrue(moira_brown_attack_valid_target(perms[1], controller="p1"))
        self.assertFalse(moira_brown_attack_valid_target(perms[2], controller="p1"))
        self.assertFalse(moira_brown_attack_valid_target(perms[3], controller="p1"))

    # ------------------------------------------------------------------
    # 3. Overseer of Vault 76
    # ------------------------------------------------------------------

    def test_p2_b1_w03_overseer_of_vault_76_rulings(self) -> None:
        # Scryfall ruling (2024-03-08): simultaneous entry triggers for Overseer and each other power<=3 creature.
        batch = [
            {"id": "ov", "controller": "p1", "type_line": "Legendary Creature", "power": 3},
            {"id": "small", "controller": "p1", "type_line": "Creature", "power": 2},
            {"id": "edge", "controller": "p1", "type_line": "Creature", "power": 3},
            {"id": "big", "controller": "p1", "type_line": "Creature", "power": 4},
            {"id": "opp", "controller": "p2", "type_line": "Creature", "power": 1},
            {"id": "art", "controller": "p1", "type_line": "Artifact", "power": 0},
        ]
        self.assertEqual(
            overseer_first_contact_trigger_count(batch, overseer_id="ov", controller="p1"),
            3,
        )

        perms = [
            {"id": "ov", "controller": "p1", "type_line": "Creature", "counters": {"quest": 4}},
            {"id": "guide", "controller": "p1", "type_line": "Artifact — Book Equipment", "counters": {"quest": 2}},
            {"id": "ally", "controller": "p1", "type_line": "Creature", "counters": {}},
            {"id": "opp", "controller": "p2", "type_line": "Creature", "counters": {"quest": 5}},
        ]
        # Positive: remove exactly 3 across controlled permanents -> reflexive trigger buffs & grants vigilance.
        res = resolve_overseer_beginning_of_combat(
            perms,
            controller="p1",
            is_controllers_turn=True,
            removals={"ov": 2, "guide": 1},
        )
        self.assertTrue(res.paid)
        self.assertTrue(res.reflexive_triggered)
        self.assertEqual(res.quest_counters_removed, {"ov": 2, "guide": 1})
        self.assertEqual(res.buffed_creature_ids, ("ov", "ally"))
        self.assertEqual(res.vigilance_granted_ids, ("ov", "ally"))

        # Declining does not trigger reflexive effect.
        declined = resolve_overseer_beginning_of_combat(
            perms,
            controller="p1",
            is_controllers_turn=True,
            removals=None,
        )
        self.assertFalse(declined.paid)
        self.assertFalse(declined.reflexive_triggered)

        # Ruling: cannot remove >3 (e.g. 6) to multiply the effect, nor <3, nor from opponent, nor on opponent's turn.
        for bad_removals in ({"ov": 4, "guide": 2}, {"ov": 2}, {"opp": 3}):
            with self.assertRaises(ValueError):
                resolve_overseer_beginning_of_combat(
                    perms,
                    controller="p1",
                    is_controllers_turn=True,
                    removals=bad_removals,
                )
        with self.assertRaises(ValueError):
            resolve_overseer_beginning_of_combat(
                perms,
                controller="p1",
                is_controllers_turn=False,
                removals={"ov": 3},
            )

    # ------------------------------------------------------------------
    # 4. Strong, the Brutish Thespian
    # ------------------------------------------------------------------

    def test_p2_b1_w03_strong_enrage_and_radiation_rulings(self) -> None:
        # Ruling: multiple simultaneous damage sources trigger Enrage only once.
        res = resolve_strong_enrage_damage((2, 3, 1), strong_still_on_battlefield=True)
        self.assertEqual(res.triggers, 1)
        self.assertEqual(res.rad_counters_gained, 3)
        self.assertEqual(res.plus_one_counters_placed, 3)

        # Ruling: lethal damage -> leaves battlefield -> still 3 rad counters, 0 +1/+1 counters.
        lethal = resolve_strong_enrage_damage((7,), strong_still_on_battlefield=False)
        self.assertEqual(lethal.triggers, 1)
        self.assertEqual(lethal.rad_counters_gained, 3)
        self.assertEqual(lethal.plus_one_counters_placed, 0)

        self.assertEqual(resolve_strong_enrage_damage((0, 0)).triggers, 0)

        # Ruling: rad counter trigger mills all at once, removes 1 rad counter per nonland, GAINS life instead.
        lib = [
            {"id": "c1", "is_land": False},
            {"id": "c2", "is_land": True},
            {"id": "c3", "is_land": False},
            {"id": "c4", "is_land": False},
        ]
        with_strong = resolve_radiation_trigger_with_strong(
            lib,
            rad_counters=3,
            strong_active=True,
            starting_life=20,
        )
        self.assertEqual(with_strong["nonland_milled"], 2)
        self.assertEqual(with_strong["rad_counters_removed"], 2)
        self.assertEqual(with_strong["rad_counters_remaining"], 1)
        self.assertEqual(with_strong["life_delta"], 2)
        self.assertEqual(with_strong["ending_life"], 22)
        self.assertEqual(with_strong["nonland_mill_trigger_count"], 1)
        self.assertTrue(with_strong["replaced_by_strong"])

        # Without Strong, player loses life.
        no_strong = resolve_radiation_trigger_with_strong(
            lib,
            rad_counters=3,
            strong_active=False,
            starting_life=20,
        )
        self.assertEqual(no_strong["life_delta"], -2)
        self.assertEqual(no_strong["ending_life"], 18)

        # Ruling: fewer cards in library than rad counters -> mills as many as possible.
        short_lib = [{"id": "s1", "is_land": False}]
        short_res = resolve_radiation_trigger_with_strong(
            short_lib,
            rad_counters=4,
            strong_active=True,
            starting_life=10,
        )
        self.assertEqual(len(short_res["milled_cards"]), 1)
        self.assertEqual(short_res["ending_life"], 11)
        self.assertEqual(short_res["rad_counters_remaining"], 3)

        # Replacement only affects radiation-caused life loss (built via real from_radiation()).
        eff = build_strong_radiation_replacement_effect(source_ref="strong#1", source_controller="p1")
        self.assertEqual(eff.event_kind, "life.change")
        self.assertEqual(eff.conditions.get("cause"), {"eq": "radiation"})
        self.assertEqual(eff.conditions.get("direction"), {"eq": "loss"})
        self.assertEqual(eff.conditions.get("affected_player"), {"eq": "p1"})
        self.assertEqual(
            apply_strong_life_change_replacement(cause="radiation", direction="loss", amount=3, strong_active=True),
            ("gain", 3),
        )
        self.assertEqual(
            apply_strong_life_change_replacement(cause="combat", direction="loss", amount=3, strong_active=True),
            ("loss", 3),
        )
        self.assertEqual(
            apply_strong_life_change_replacement(cause="radiation", direction="loss", amount=3, strong_active=False),
            ("loss", 3),
        )

    # ------------------------------------------------------------------
    # 5. The Master, Transcendent
    # ------------------------------------------------------------------

    def test_p2_b1_w03_the_master_transcendent_rulings(self) -> None:
        cda_creature = {
            "id": "robobrain",
            "zone": "graveyard",
            "type_line": "Artifact Creature — Robot",
            "colors": ["U"],
            "milled_this_turn": True,
            "has_pt_cda": True,
        }
        self.assertTrue(is_legal_master_transcendent_target(cda_creature))
        res = resolve_the_master_transcendent_activate(
            cda_creature,
            controller="p1",
            plus_one_counters=2,
            temp_power_mod=1,
            temp_toughness_mod=-1,
        )
        self.assertEqual(res.zone, "battlefield")
        self.assertEqual(res.controller, "p1")
        self.assertEqual(res.colors, ("G",))
        self.assertEqual(res.card_types, ("artifact", "creature"))
        self.assertEqual(res.creature_subtypes, ("mutant",))
        self.assertEqual((res.base_power, res.base_toughness), (3, 3))
        self.assertTrue(res.cda_overridden)
        # Counters (+2/+2) and temp mod (+1/-1) still apply over base 3/3 -> 6/4.
        self.assertEqual((res.effective_power, res.effective_toughness), (6, 4))

        # Negative ruling: put in graveyard without the word "mill" -> NOT legal.
        non_milled = {**cda_creature, "id": "grim-search", "milled_this_turn": False}
        self.assertFalse(is_legal_master_transcendent_target(non_milled))
        with self.assertRaises(ValueError):
            resolve_the_master_transcendent_activate(non_milled, controller="p1")

        # Negative: non-creature milled card or card not in graveyard.
        non_creature = {
            "id": "sorc",
            "zone": "graveyard",
            "type_line": "Sorcery",
            "milled_this_turn": True,
        }
        self.assertFalse(is_legal_master_transcendent_target(non_creature))
        in_hand = {**cda_creature, "id": "hand-card", "zone": "hand"}
        self.assertFalse(is_legal_master_transcendent_target(in_hand))

    # ------------------------------------------------------------------
    # 6. Vault 101: Birthday Party
    # ------------------------------------------------------------------

    def test_p2_b1_w03_vault_101_birthday_party_rulings(self) -> None:
        battlefield = [
            {"id": "my-bear", "controller": "p1", "type_line": "Creature — Bear"},
            {"id": "opp-hex", "controller": "p2", "type_line": "Creature — Rogue", "hexproof": True},
            {"id": "opp-prot", "controller": "p2", "type_line": "Creature — Knight", "protection_from": ["white"]},
            {"id": "my-land", "controller": "p1", "type_line": "Land — Plains"},
        ]
        aura = {
            "id": "pacifism",
            "owner": "p1",
            "zone": "graveyard",
            "type_line": "Enchantment — Aura",
            "enchant_type": "creature",
            "colors": ["W"],
        }
        # Ruling: Aura does NOT target -> can attach to opponent's hexproof creature!
        aura_res = resolve_vault_101_chapter_2_or_3(
            chapter=2,
            controller="p1",
            chosen_card=aura,
            battlefield=battlefield,
            attach_to_id="opp-hex",
        )
        self.assertTrue(aura_res.put_onto_battlefield)
        self.assertFalse(aura_res.targeted)
        self.assertEqual(aura_res.attached_to, "opp-hex")
        self.assertEqual(aura_res.from_zone, "graveyard")

        # Protection still blocks attachment.
        with self.assertRaises(ValueError):
            resolve_vault_101_chapter_2_or_3(
                chapter=2,
                controller="p1",
                chosen_card=aura,
                battlefield=battlefield,
                attach_to_id="opp-prot",
            )

        # Ruling: if Aura cannot legally be attached to anything, cannot put it onto the battlefield at all.
        with self.assertRaises(ValueError):
            resolve_vault_101_chapter_2_or_3(
                chapter=3,
                controller="p1",
                chosen_card=aura,
                battlefield=[{"id": "only-land", "controller": "p1", "type_line": "Land"}],
                attach_to_id="only-land",
            )

        # Equipment from hand: optional attach to creature you control.
        equip = {
            "id": "sword",
            "owner": "p1",
            "zone": "hand",
            "type_line": "Artifact — Equipment",
        }
        eq_attached = resolve_vault_101_chapter_2_or_3(
            chapter=3,
            controller="p1",
            chosen_card=equip,
            battlefield=battlefield,
            attach_to_id="my-bear",
        )
        self.assertEqual(eq_attached.attached_to, "my-bear")
        self.assertEqual(eq_attached.card_kind, "equipment")

        eq_unattached = resolve_vault_101_chapter_2_or_3(
            chapter=3,
            controller="p1",
            chosen_card=equip,
            battlefield=battlefield,
            attach_to_id=None,
        )
        self.assertIsNone(eq_unattached.attached_to)

        # Cannot attach Equipment to opponent's creature.
        with self.assertRaises(ValueError):
            resolve_vault_101_chapter_2_or_3(
                chapter=3,
                controller="p1",
                chosen_card=equip,
                battlefield=battlefield,
                attach_to_id="opp-hex",
            )

        # Optional decline.
        declined = resolve_vault_101_chapter_2_or_3(
            chapter=2,
            controller="p1",
            chosen_card=None,
            battlefield=battlefield,
        )
        self.assertFalse(declined.put_onto_battlefield)

    # ------------------------------------------------------------------
    # Replay hash determinism
    # ------------------------------------------------------------------

    def test_p2_b1_w03_replay_hash_deterministic(self) -> None:
        payload = {
            "cards": list(FAMILY_CARDS),
            "decimate": decimate_sacrifice_count(11),
            "guide": create_wasteland_survival_guide_token(token_id="tok-1", controller="p1").to_dict(),
            "enrage": resolve_strong_enrage_damage((3, 4)).to_dict(),
        }
        self.assertEqual(build_bundle_replay_digest(payload), build_bundle_replay_digest(payload))


if __name__ == "__main__":
    unittest.main()
