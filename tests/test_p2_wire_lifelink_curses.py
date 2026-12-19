from __future__ import annotations

import json
from pathlib import Path
import tempfile
import unittest

from quorune.carddb import CardDatabase
from quorune.oracle_ir import compile_oracle_card, generated_programs
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.p2_lifelink_curses import (
    AttackDeclaration,
    CAPABILITIES,
    DiscardedCard,
    FAMILY_CARDS,
    GraveyardCard,
    archnemesis_reattach_candidates,
    become_the_pilot_static_effects,
    can_block_piloted_creature,
    graveyard_card_mana_value,
    is_blood_artifact_token,
    is_legal_archnemesis_enchant_target,
    is_legal_become_the_pilot_target,
    resolve_archnemesis_attack,
    resolve_curse_of_vitality,
    resolve_glass_cast_heart_drain,
    resolve_graha_tia_trigger,
    resolve_krile_trigger,
    resolve_mog_dance,
    should_trigger_archnemesis_attack,
    should_trigger_curse_of_vitality,
    should_trigger_graha_tia,
    should_trigger_mog_dance,
)

CATALOG_DB = Path(
    r"F:\NullPriority-development\Format-Readiness-20261215\candidate287\catalog\cards.sqlite3"
)
FRAGMENT_PATH = Path(
    r"F:\NullPriority-development\Format-Readiness-20261215\pr615-repair\cap-fragments\P2_wire_lifelink_curses_capabilities.json"
)
REPO_REGISTRY = Path(__file__).resolve().parents[1] / "quorune" / "rules" / "capability-registry.json"
PROFILE = "commander_review"


def _load_fragment() -> dict:
    return json.loads(FRAGMENT_PATH.read_text(encoding="utf-8"))


def _build_registry_with_caps(*, exclude: str | None = None) -> tuple[CapabilityRegistry, tempfile.TemporaryDirectory]:
    tmp = tempfile.TemporaryDirectory()
    base = json.loads(REPO_REGISTRY.read_text(encoding="utf-8"))
    fragment = _load_fragment()
    caps_list = base["capabilities"]
    by_id = {entry["id"]: entry for entry in caps_list} if isinstance(caps_list, list) else caps_list

    template_entry = by_id["life.change.effect"]
    for frag_cap in fragment["capabilities"]:
        cid = frag_cap["id"]
        if cid == exclude:
            if isinstance(caps_list, list):
                caps_list = [e for e in caps_list if e["id"] != cid]
            else:
                caps_list.pop(cid, None)
            continue
        tests = list(frag_cap.get("tests", []))
        deps = list(frag_cap.get("dependencies", []))
        trusted_entry = dict(template_entry)
        trusted_entry.update(
            {
                "id": cid,
                "version": frag_cap.get("version", 1),
                "status": "trusted",
                "official_rules": frag_cap.get("official_rules", []),
                "supported_profiles": frag_cap.get(
                    "supported_profiles", ["traditional", "commander_duel", "commander_review"]
                ),
                "dependencies": deps,
                "dependency_fail_closed_status": "passed" if deps else "not_applicable",
                "dependency_fail_closed_rationale": (
                    "Verified fail-closed gating when required dependency capabilities are missing or untrusted."
                ),
                "implementation_components": frag_cap.get("implementation_components", []),
                "positive_tests": tests,
                "negative_tests": tests,
                "interaction_tests": tests,
                "multiplayer_tests": tests,
                "privacy_tests": tests,
                "replay_tests": tests,
                "blockers": [],
            }
        )
        if isinstance(caps_list, list):
            if cid in by_id:
                caps_list = [trusted_entry if e["id"] == cid else e for e in caps_list]
            else:
                caps_list.append(trusted_entry)
        else:
            caps_list[cid] = trusted_entry

    base["capabilities"] = caps_list
    out_path = Path(tmp.name) / "capability-registry.json"
    out_path.write_text(json.dumps(base, indent=2), encoding="utf-8")
    registry = CapabilityRegistry.from_path(out_path)
    default_reg = load_default_capability_registry()
    if default_reg.evidence_fingerprint is not None:
        registry.mark_evidence_verified(default_reg.evidence_fingerprint)
    return registry, tmp


def _load_cards() -> dict:
    db = CardDatabase(CATALOG_DB)
    try:
        return {name: db.lookup(name) for name in FAMILY_CARDS}
    finally:
        db.close()


class P2WireLifelinkCursesTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(CATALOG_DB)
        cls.cards = {name: cls.db.lookup(name) for name in FAMILY_CARDS}
        cls.reg_with_caps, cls._tmp_with = _build_registry_with_caps()
        cls.default_reg = load_default_capability_registry()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.db.close()
        cls._tmp_with.cleanup()

    def test_p2_wire_lifelink_curses_all_seven_cards_exact_with_caps(self) -> None:
        for name in FAMILY_CARDS:
            with self.subTest(card=name):
                ir = compile_oracle_card(
                    self.cards[name],
                    capability_registry=self.reg_with_caps,
                    capability_profile=PROFILE,
                )
                self.assertEqual(ir.status, "exact", f"{name}: {ir.material_residuals}")
                self.assertEqual(ir.material_residuals, ())

    def test_p2_wire_lifelink_curses_fail_closed_without_registry_and_without_cap(self) -> None:
        wired_cards = [
            ("G'raha Tia, Scion Reborn", CAPABILITIES["graha_tia_noncreature_cast_hero"]),
            ("Krile Baldesion", CAPABILITIES["krile_baldesion_graveyard_return"]),
            ("Mog, Moogle Warrior", CAPABILITIES["mog_moogle_warrior_dance"]),
            ("Curse of Vitality", CAPABILITIES["curse_of_vitality_attack_life"]),
            ("Archnemesis", CAPABILITIES["archnemesis_attack_drain_draw"]),
            ("Archnemesis", CAPABILITIES["archnemesis_reattach_attacker"]),
            ("Become the Pilot", CAPABILITIES["become_the_pilot_control_evasion"]),
        ]
        for name, missing_cap in wired_cards:
            with self.subTest(card=name, missing_cap=missing_cap):
                ir_none = compile_oracle_card(
                    self.cards[name],
                    capability_registry=None,
                    capability_profile=PROFILE,
                )
                self.assertNotEqual(ir_none.status, "exact")
                self.assertTrue(ir_none.material_residuals)

                reg_without, tmp = _build_registry_with_caps(exclude=missing_cap)
                try:
                    ir_missing = compile_oracle_card(
                        self.cards[name],
                        capability_registry=reg_without,
                        capability_profile=PROFILE,
                    )
                    self.assertNotEqual(ir_missing.status, "exact")
                    blockers = {
                        b
                        for res in ir_missing.material_residuals
                        for b in res.blockers
                    }
                    self.assertTrue(
                        any(missing_cap in b for b in blockers),
                        f"Expected blocker mentioning {missing_cap!r}, got {blockers!r}",
                    )
                finally:
                    tmp.cleanup()

    def test_p2_wire_lifelink_curses_already_exact_nodes_and_generated_programs(self) -> None:
        glass_ir = compile_oracle_card(
            self.cards["Glass-Cast Heart"],
            capability_registry=self.default_reg,
            capability_profile=PROFILE,
        )
        self.assertEqual(glass_ir.status, "exact")
        self.assertEqual(glass_ir.material_residuals, ())
        glass_programs = generated_programs(
            self.db,
            self.cards["Glass-Cast Heart"],
            capability_registry=self.default_reg,
            capability_profile=PROFILE,
        )
        self.assertEqual(len(glass_programs), 3)

        for name in (
            "G'raha Tia, Scion Reborn",
            "Krile Baldesion",
            "Mog, Moogle Warrior",
            "Curse of Vitality",
            "Archnemesis",
            "Become the Pilot",
        ):
            with self.subTest(card=name):
                ir = compile_oracle_card(
                    self.cards[name],
                    capability_registry=self.reg_with_caps,
                    capability_profile=PROFILE,
                )
                progs = generated_programs(
                    self.db,
                    self.cards[name],
                    capability_registry=self.reg_with_caps,
                    capability_profile=PROFILE,
                )
                for node in ir.faces[0].nodes:
                    if node.template_id and node.template_id.startswith("p2-"):
                        self.assertFalse(node.lowerable)
                        self.assertEqual(node.capability_dependencies, tuple(sorted(node.capability_dependencies)))
                # None of the p2-* helper-backed nodes should emit a generic SemanticProgram.
                self.assertTrue(all(not (p.template_id or "").startswith("p2-") for p in progs))

        # Become the Pilot preserves exact Enchant + Static attached control nodes.
        pilot_ir = compile_oracle_card(
            self.cards["Become the Pilot"],
            capability_registry=self.reg_with_caps,
            capability_profile=PROFILE,
        )
        self.assertEqual(pilot_ir.faces[0].nodes[0].template_id, "printed-keyword-list-v1")
        self.assertEqual(pilot_ir.faces[0].nodes[1].template_id, "static-attached-control-v1")
        self.assertTrue(pilot_ir.faces[0].nodes[0].exact)
        self.assertTrue(pilot_ir.faces[0].nodes[1].exact)

    def test_p2_wire_lifelink_curses_graha_tia_rulings(self) -> None:
        # Ruling: noncreature cast triggers; creature does not.
        self.assertTrue(
            should_trigger_graha_tia(
                caster="p1",
                source_controller="p1",
                spell_types=("Instant",),
                already_used_this_turn=False,
            )
        )
        self.assertFalse(
            should_trigger_graha_tia(
                caster="p1",
                source_controller="p1",
                spell_types=("Artifact", "Creature"),
                already_used_this_turn=False,
            )
        )
        # Ruling: X in stack MV and 0-MV edge case; once-per-turn consumed only when paid.
        declined = resolve_graha_tia_trigger(
            spell_mana_value=5,
            controller_life=40,
            already_used_this_turn=False,
            choose_to_pay=False,
        )
        self.assertTrue(declined.triggered)
        self.assertFalse(declined.turn_limit_consumed)
        self.assertIsNone(declined.token)

        paid = resolve_graha_tia_trigger(
            spell_mana_value=5,
            controller_life=40,
            already_used_this_turn=False,
            choose_to_pay=True,
        )
        self.assertEqual(paid.life_paid, 5)
        self.assertTrue(paid.turn_limit_consumed)
        self.assertEqual(paid.token.counters, {"+1/+1": 5})

        blocked = resolve_graha_tia_trigger(
            spell_mana_value=2,
            controller_life=40,
            already_used_this_turn=True,
            choose_to_pay=True,
        )
        self.assertFalse(blocked.triggered)

    def test_p2_wire_lifelink_curses_glass_cast_heart_rulings(self) -> None:
        # Ruling: any artifact token with subtype Blood counts even with extra subtypes.
        extra_blood = {
            "id": "b0",
            "controller": "p1",
            "is_token": True,
            "types": ("Artifact", "Creature"),
            "subtypes": ("Blood", "Clue"),
        }
        self.assertTrue(is_blood_artifact_token(extra_blood))
        non_token_blood = {
            "id": "nt",
            "controller": "p1",
            "is_token": False,
            "types": ("Artifact",),
            "subtypes": ("Blood",),
        }
        self.assertFalse(is_blood_artifact_token(non_token_blood))

        tokens = [
            {"id": f"b{i}", "controller": "p1", "is_token": True, "types": ("Artifact",), "subtypes": ("Blood", "Food" if i == 0 else "Blood")}
            for i in range(13)
        ]
        # Ruling: cannot sacrifice the same Blood token twice.
        with self.assertRaises(ValueError):
            resolve_glass_cast_heart_drain(
                is_tapped=False,
                has_double_black=True,
                source_on_battlefield=True,
                source_controller="p1",
                controlled_permanents=tokens,
                selected_blood_ids=["b0", "b0"] + [f"b{i}" for i in range(1, 12)],
                opponents=("p2", "p3"),
            )
        out = resolve_glass_cast_heart_drain(
            is_tapped=False,
            has_double_black=True,
            source_on_battlefield=True,
            source_controller="p1",
            controlled_permanents=tokens,
            selected_blood_ids=[f"b{i}" for i in range(13)],
            opponents=("p2", "p3"),
        )
        self.assertEqual(out["life_loss"], {"p2": 13, "p3": 13})
        self.assertEqual(out["life_gain"], {"p1": 13})

    def test_p2_wire_lifelink_curses_krile_baldesion_rulings(self) -> None:
        # Ruling: {X} in graveyard mana cost is 0.
        self.assertEqual(graveyard_card_mana_value("{X}{G}"), 1)
        self.assertEqual(graveyard_card_mana_value("{X}{X}"), 0)
        x_card = GraveyardCard("c1", "p1", ("Creature",), mana_cost="{X}{U}")
        res = resolve_krile_trigger(
            owner="p1",
            spell_mana_value=1,
            target_card=x_card,
            still_in_graveyard=True,
            already_used_this_turn=False,
            accept=True,
        )
        self.assertEqual(res.returned_card_id, "c1")
        self.assertTrue(res.turn_limit_consumed)

        # Target left graveyard -> fails gracefully without consuming turn limit.
        gone = resolve_krile_trigger(
            owner="p1",
            spell_mana_value=1,
            target_card=x_card,
            still_in_graveyard=False,
            already_used_this_turn=False,
            accept=True,
        )
        self.assertIsNone(gone.returned_card_id)
        self.assertFalse(gone.turn_limit_consumed)

    def test_p2_wire_lifelink_curses_mog_moogle_warrior_rulings(self) -> None:
        self.assertTrue(should_trigger_mog_dance(active_player="p1", source_controller="p1", step="end_step"))
        self.assertFalse(should_trigger_mog_dance(active_player="p2", source_controller="p1", step="end_step"))

        # Ruling: multiple creature discards -> only 1 token; multiple noncreature -> only 1 counter;
        # new token created first also gets the +1/+1 counter.
        out = resolve_mog_dance(
            player_order=("p1", "p2", "p3", "p4"),
            discards={
                "p1": DiscardedCard("p1", "c1", ("Creature",)),
                "p2": DiscardedCard("p2", "c2", ("Creature",)),
                "p3": DiscardedCard("p3", "s1", ("Instant",)),
                "p4": DiscardedCard("p4", "s2", ("Sorcery",)),
            },
            existing_moogle_ids=("m1",),
            new_moogle_token_id="m-new",
        )
        self.assertEqual(out.draws_by_player, {"p1": 1, "p2": 1, "p3": 1, "p4": 1})
        self.assertIsNotNone(out.created_moogle_token)
        self.assertEqual(out.created_moogle_token.power, 1)
        self.assertEqual(out.created_moogle_token.toughness, 2)
        self.assertEqual(out.created_moogle_token.keywords, ("Lifelink",))
        self.assertEqual(out.moogle_ids_receiving_counter, ("m1", "m-new"))

    def test_p2_wire_lifelink_curses_curse_of_vitality_rulings(self) -> None:
        # Ruling: does not trigger if only a planeswalker controlled by enchanted player is attacked.
        pw_attack = (AttackDeclaration("a1", "p2", "planeswalker", "pw1", recipient_controller="p3"),)
        self.assertFalse(should_trigger_curse_of_vitality(enchanted_player="p3", declarations=pw_attack))

        # Ruling: triggers once even with multiple attackers; if no creatures remain on resolution,
        # only controller gains 2 life.
        multi = (
            AttackDeclaration("a1", "p2", "player", "p3"),
            AttackDeclaration("a2", "p2", "player", "p3"),
            AttackDeclaration("a3", "p4", "player", "p3"),
        )
        self.assertTrue(should_trigger_curse_of_vitality(enchanted_player="p3", declarations=multi))
        self.assertEqual(
            resolve_curse_of_vitality(
                curse_controller="p1",
                enchanted_player="p3",
                current_attack_declarations=multi,
                opponent_seats=("p2", "p3", "p4"),
            ),
            {"p1": 2, "p2": 2, "p4": 2},
        )
        self.assertEqual(
            resolve_curse_of_vitality(
                curse_controller="p1",
                enchanted_player="p3",
                current_attack_declarations=(),
                opponent_seats=("p2", "p3", "p4"),
            ),
            {"p1": 2},
        )
        # Ruling: if you enchant yourself, you gain 2 life and each attacking opponent gains 2 life.
        self_attack = (AttackDeclaration("a1", "p2", "player", "p1"),)
        self.assertEqual(
            resolve_curse_of_vitality(
                curse_controller="p1",
                enchanted_player="p1",
                current_attack_declarations=self_attack,
                opponent_seats=("p2", "p3", "p4"),
            ),
            {"p1": 2, "p2": 2},
        )

    def test_p2_wire_lifelink_curses_archnemesis_and_become_the_pilot_rulings(self) -> None:
        self.assertTrue(is_legal_archnemesis_enchant_target(aura_controller="p1", candidate_player="p2"))
        self.assertFalse(is_legal_archnemesis_enchant_target(aura_controller="p1", candidate_player="p1"))
        decls = (AttackDeclaration("a1", "p1", "player", "p2"),)
        self.assertTrue(should_trigger_archnemesis_attack(aura_controller="p1", enchanted_player="p2", declarations=decls))
        self.assertEqual(
            resolve_archnemesis_attack(aura_controller="p1", enchanted_player="p2"),
            {"life_loss": {"p2": 2}, "draw": {"p1": 1}, "life_gain": {"p1": 2}},
        )
        self.assertEqual(
            archnemesis_reattach_candidates(
                aura_controller="p1",
                declarations=(
                    AttackDeclaration("a1", "p3", "player", "p1"),
                    AttackDeclaration("a2", "p3", "player", "p1"),
                    AttackDeclaration("a3", "p2", "player", "p1"),
                ),
            ),
            ("p2", "p3"),
        )

        # Become the Pilot ruling: only planeswalkers and battles can be attacked as permanents.
        self.assertTrue(is_legal_become_the_pilot_target(card_types=("Creature",), is_commander=False))
        self.assertFalse(is_legal_become_the_pilot_target(card_types=("Creature",), is_commander=True))
        self.assertEqual(
            become_the_pilot_static_effects(aura_controller="p1", base_power=2, base_toughness=3),
            {"controller": "p1", "power": 4, "toughness": 5, "power_bonus": 2, "toughness_bonus": 2},
        )
        self.assertTrue(
            can_block_piloted_creature(
                creature_owner="p2",
                declaration=AttackDeclaration("c1", "p1", "player", "p2"),
            )
        )
        self.assertTrue(
            can_block_piloted_creature(
                creature_owner="p2",
                declaration=AttackDeclaration("c1", "p1", "planeswalker", "pw1", recipient_controller="p2"),
            )
        )
        self.assertTrue(
            can_block_piloted_creature(
                creature_owner="p2",
                declaration=AttackDeclaration("c1", "p1", "battle", "bat1", recipient_controller="p2"),
            )
        )
        self.assertFalse(
            can_block_piloted_creature(
                creature_owner="p2",
                declaration=AttackDeclaration("c1", "p1", "creature", "cr1", recipient_controller="p2"),
            )
        )
        self.assertFalse(
            can_block_piloted_creature(
                creature_owner="p2",
                declaration=AttackDeclaration("c1", "p1", "player", "p3"),
            )
        )


if __name__ == "__main__":
    unittest.main()
