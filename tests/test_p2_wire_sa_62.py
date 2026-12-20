"""Compiler wiring, fail-closed gating, and Scryfall ruling tests for Stage A ``sa-62``."""

from __future__ import annotations
from quorune.rules.capabilities import read_capability_registry_document

import json
import os
from pathlib import Path
import unittest

from quorune.carddb import CardDatabase
from quorune.oracle_ir import compile_oracle_card, generated_programs
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.p2_sa_62 import (
    AGGRESSIVE_BIOMANCY_FIGHT_TEXT,
    CAP_AETHER_REFINERY_DOUBLE_ENERGY,
    CAP_AETHER_REFINERY_TOKEN,
    CAP_AETHERSTORM_ROC_ATTACK,
    CAP_AGGRESSIVE_BIOMANCY,
    CAP_TAMIYO_COMBAT_DRAW,
    CAP_TAMIYO_OMNISCIENCE_EMBLEM,
    CAP_TENUOUS_TRUCE_END_STEP,
    CAP_TENUOUS_TRUCE_SACRIFICE,
    CAP_ZINNIA_BASE_POWER_PUMP,
    CAP_ZINNIA_OFFSPRING_GRANT,
    apply_aether_refinery_energy_replacement,
    compute_zinnia_power_bonus,
    create_tamiyo_combat_draw_trigger,
    evaluate_tamiyo_emblem_cast,
    evaluate_zinnia_offspring_cast,
    resolve_aether_refinery_activation,
    resolve_aetherstorm_roc_attack,
    resolve_aggressive_biomancy,
    resolve_biomancy_token_etb_fight,
    resolve_tamiyo_combat_damage_events,
    resolve_tamiyo_ultimate,
    resolve_tenuous_truce_end_step,
    resolve_zinnia_offspring_token,
    tenuous_truce_should_sacrifice,
)

PINNED_DB = Path(
    os.environ.get(
        "QUORUNE_PINNED_CARD_DB",
        r"F:\NullPriority-development\Format-Readiness-20261215\candidate287\catalog\cards.sqlite3",
    )
)
FRAGMENT_PATH = Path(
    r"F:\NullPriority-development\Format-Readiness-20261215\pr615-repair\cap-fragments\P2_wire_sa_62_capabilities.json"
)
PROFILE = "commander_review"


def _load_raw_registry() -> dict:
    return read_capability_registry_document(Path("quorune/rules/capability-registry.json"))


def _registry_with_fragment_caps(base: CapabilityRegistry) -> CapabilityRegistry:
    raw = _load_raw_registry()
    frag = json.loads(FRAGMENT_PATH.read_text(encoding="utf-8"))
    caps = raw["capabilities"]
    template = next(c for c in (caps if isinstance(caps, list) else caps.values()) if c.get("status") == "trusted")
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
        if isinstance(caps, list):
            if promoted["id"] in existing_ids:
                caps[:] = [promoted if c["id"] == promoted["id"] else c for c in caps]
            else:
                caps.append(promoted)
                existing_ids.add(promoted["id"])
        else:
            caps[promoted["id"]] = promoted
    reg = CapabilityRegistry(raw)
    reg.mark_evidence_verified(base.evidence_fingerprint)
    return reg


def _registry_without(base: CapabilityRegistry, *cap_ids: str) -> CapabilityRegistry:
    removed = set(cap_ids)
    raw = _load_raw_registry()
    caps = raw["capabilities"]
    if isinstance(caps, dict):
        for cap_id in removed:
            caps.pop(cap_id, None)
        entries = caps.values()
    else:
        raw["capabilities"] = [entry for entry in caps if entry.get("id") not in removed]
        entries = raw["capabilities"]
    for entry in entries:
        deps = entry.get("dependencies")
        if deps:
            entry["dependencies"] = [dep for dep in deps if dep not in removed]
    stripped = CapabilityRegistry(raw)
    stripped.mark_evidence_verified(base.evidence_fingerprint)
    return stripped


def _all_blockers(ir) -> set[str]:
    return {
        blocker
        for face in ir.faces
        for residual in face.residuals
        for blocker in residual.blockers
    }


class P2WireSa62Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(PINNED_DB)
        cls.base_reg = load_default_capability_registry()
        cls.reg_with_caps = _registry_with_fragment_caps(cls.base_reg)

    def _assert_exact_and_fail_closed(
        self,
        card_name: str,
        cap_ids: tuple[str, ...],
        *,
        expected_node_count: int,
        preserved_templates: dict[int, str] | None = None,
    ) -> None:
        card = self.db.lookup(card_name)

        ir = compile_oracle_card(card, capability_registry=self.reg_with_caps, capability_profile=PROFILE)
        self.assertEqual(ir.status, "exact", f"{card_name} expected exact, got {ir.status} ({ir.material_residuals})")
        self.assertEqual(len(ir.material_residuals), 0)
        face = ir.faces[0]
        self.assertTrue(face.exact)
        self.assertEqual(len(face.nodes), expected_node_count)
        if preserved_templates:
            for idx, tpl in preserved_templates.items():
                self.assertEqual(face.nodes[idx].template_id, tpl)
                self.assertTrue(face.nodes[idx].exact)
                self.assertTrue(face.nodes[idx].lowerable)

        progs = generated_programs(
            self.db,
            card,
            capability_registry=self.reg_with_caps,
            capability_profile=PROFILE,
        )
        self.assertIsInstance(progs, list)

        for cap_id in cap_ids:
            stripped = _registry_without(self.reg_with_caps, cap_id)
            bad_ir = compile_oracle_card(card, capability_registry=stripped, capability_profile=PROFILE)
            self.assertNotEqual(bad_ir.status, "exact")
            self.assertIn(f"capability:missing:{cap_id}", _all_blockers(bad_ir))

        none_ir = compile_oracle_card(card, capability_registry=None, capability_profile=PROFILE)
        self.assertNotEqual(none_ir.status, "exact")
        none_blockers = _all_blockers(none_ir)
        for cap_id in cap_ids:
            self.assertIn(f"capability:{cap_id}", none_blockers)

    def test_p2_wire_sa_62_tamiyo_exact_and_fail_closed(self) -> None:
        self._assert_exact_and_fail_closed(
            "Tamiyo, Field Researcher",
            (CAP_TAMIYO_COMBAT_DRAW, CAP_TAMIYO_OMNISCIENCE_EMBLEM),
            expected_node_count=3,
            preserved_templates={1: "tap-target-set-next-controller-untap-v1"},
        )

    def test_p2_wire_sa_62_tamiyo_rulings(self) -> None:
        # Ruling 2025-01-24: max 2 targets; can target opponent's creatures; persists after Tamiyo leaves; triggers twice if both deal combat damage.
        with self.assertRaises(ValueError):
            create_tamiyo_combat_draw_trigger("p1", ("c1", "c2", "c3"))
        trig = create_tamiyo_combat_draw_trigger("p1", ("opp_c1", "own_c2"))
        res = resolve_tamiyo_combat_damage_events(
            trig,
            [
                {"source_id": "opp_c1", "amount": 2, "is_combat_damage": True},
                {"source_id": "own_c2", "amount": 3, "is_combat_damage": True},
                {"source_id": "opp_c1", "amount": 1, "is_combat_damage": False},
            ],
            tamiyo_on_battlefield=False,
        )
        self.assertEqual(res["draws"], 2)
        self.assertEqual(res["drawer"], "p1")
        self.assertFalse(res["expired"])

        expired = resolve_tamiyo_combat_damage_events(
            trig,
            [{"source_id": "opp_c1", "amount": 2, "is_combat_damage": True}],
            is_controller_next_turn_started=True,
        )
        self.assertEqual(expired["draws"], 0)
        self.assertTrue(expired["expired"])

        # -7 emblem rulings: hand only, X=0, cannot combine with other alternative costs, mandatory additional costs still required.
        ult = resolve_tamiyo_ultimate("p1")
        self.assertEqual(ult["draw_count"], 3)
        emblem = ult["emblem"]
        self.assertTrue(
            evaluate_tamiyo_emblem_cast(emblem, caster="p1", zone="hand", has_x_in_mana_cost=True, chosen_x=0)["allowed"]
        )
        self.assertFalse(
            evaluate_tamiyo_emblem_cast(emblem, caster="p1", zone="hand", has_x_in_mana_cost=True, chosen_x=4)["allowed"]
        )
        self.assertFalse(
            evaluate_tamiyo_emblem_cast(emblem, caster="p1", zone="hand", chosen_alternative_cost="overload")["allowed"]
        )
        self.assertFalse(
            evaluate_tamiyo_emblem_cast(emblem, caster="p1", zone="graveyard")["allowed"]
        )
        self.assertFalse(
            evaluate_tamiyo_emblem_cast(emblem, caster="p1", zone="hand", mandatory_additional_costs_paid=False)["allowed"]
        )

    def test_p2_wire_sa_62_tenuous_truce_exact_and_fail_closed(self) -> None:
        self._assert_exact_and_fail_closed(
            "Tenuous Truce",
            (CAP_TENUOUS_TRUCE_END_STEP, CAP_TENUOUS_TRUCE_SACRIFICE),
            expected_node_count=3,
            preserved_templates={0: "printed-keyword-list-v1"},
        )

    def test_p2_wire_sa_62_tenuous_truce_rulings(self) -> None:
        self.assertEqual(
            resolve_tenuous_truce_end_step("p1", "p2", active_player="p2"),
            {"p1": 1, "p2": 1},
        )
        self.assertEqual(resolve_tenuous_truce_end_step("p1", "p2", active_player="p1"), {})
        self.assertEqual(resolve_tenuous_truce_end_step("p1", "p2", active_player="p3"), {})

        self.assertTrue(tenuous_truce_should_sacrifice("p1", "p2", attacker="p1", defending_player="p2"))
        self.assertTrue(
            tenuous_truce_should_sacrifice("p1", "p2", attacker="p2", defending_planeswalker_controller="p1")
        )
        self.assertFalse(tenuous_truce_should_sacrifice("p1", "p2", attacker="p1", defending_player="p3"))
        self.assertFalse(tenuous_truce_should_sacrifice("p1", "p2", attacker="p3", defending_player="p1"))

    def test_p2_wire_sa_62_zinnia_exact_and_fail_closed(self) -> None:
        self._assert_exact_and_fail_closed(
            "Zinnia, Valley's Voice",
            (CAP_ZINNIA_BASE_POWER_PUMP, CAP_ZINNIA_OFFSPRING_GRANT),
            expected_node_count=3,
            preserved_templates={0: "printed-keyword-list-v1"},
        )

    def test_p2_wire_sa_62_zinnia_rulings(self) -> None:
        # Ruling 2024-07-26: base power ignores non-setting bonuses, honors overrides & CDAs, excludes Zinnia.
        bonus = compute_zinnia_power_bonus(
            "zinnia",
            "p1",
            [
                {"object_id": "zinnia", "controller": "p1", "printed_power": 1},
                {"object_id": "c1", "controller": "p1", "printed_power": 1, "power": 5},
                {"object_id": "c2", "controller": "p1", "printed_power": 3, "base_power_override": 1},
                {"object_id": "c3", "controller": "p1", "printed_power": 0, "cda_power": 1},
                {"object_id": "c4", "controller": "p1", "printed_power": 0, "power": 1},  # 0/0 w/ bonus
                {"object_id": "c5", "controller": "p2", "printed_power": 1},
            ],
        )
        self.assertEqual(bonus, 3)

        with self.assertRaises(ValueError):
            evaluate_zinnia_offspring_cast(is_creature_spell=True, offspring_payments=2)
        self.assertFalse(evaluate_zinnia_offspring_cast(is_creature_spell=False, offspring_payments=0)["has_offspring"])
        self.assertTrue(evaluate_zinnia_offspring_cast(is_creature_spell=True, offspring_payments=1)["offspring_paid"])

        self.assertIsNone(
            resolve_zinnia_offspring_token(
                controller="p1",
                offspring_paid=True,
                spell_countered=True,
                has_offspring_on_entry=True,
                copiable_values={"name": "Bear", "power": 2, "toughness": 2},
            )
        )
        self.assertIsNone(
            resolve_zinnia_offspring_token(
                controller="p1",
                offspring_paid=True,
                spell_countered=False,
                has_offspring_on_entry=False,
                copiable_values={"name": "Bear", "power": 2, "toughness": 2},
            )
        )
        tok = resolve_zinnia_offspring_token(
            controller="p1",
            offspring_paid=True,
            spell_countered=False,
            has_offspring_on_entry=True,
            copiable_values={
                "name": "Bear",
                "power": 2,
                "toughness": 2,
                "counters": {"+1/+1": 2},
                "tapped": True,
            },
        )
        self.assertIsNotNone(tok)
        self.assertEqual((tok["power"], tok["toughness"], tok["is_cast"], tok["is_token"]), (1, 1, False, True))
        self.assertNotIn("counters", tok)
        self.assertNotIn("tapped", tok)

    def test_p2_wire_sa_62_aether_refinery_exact_and_fail_closed(self) -> None:
        self._assert_exact_and_fail_closed(
            "Aether Refinery",
            (CAP_AETHER_REFINERY_DOUBLE_ENERGY, CAP_AETHER_REFINERY_TOKEN),
            expected_node_count=2,
        )

    def test_p2_wire_sa_62_aether_refinery_rulings(self) -> None:
        # Ruling 2024-06-07: multiple refineries multiply by 2^n; 0 stays 0.
        self.assertEqual(apply_aether_refinery_energy_replacement(0, 2), 0)
        self.assertEqual(apply_aether_refinery_energy_replacement(3, 1), 6)
        self.assertEqual(apply_aether_refinery_energy_replacement(3, 2), 12)
        self.assertEqual(apply_aether_refinery_energy_replacement(3, 3), 24)

        res = resolve_aether_refinery_activation("p1", current_energy=1, refinery_count=1, energy_to_pay=3)
        self.assertEqual(res["energy_gained"], 2)
        self.assertEqual(res["energy_after"], 0)
        self.assertEqual(res["token"]["name"], "Aetherborn")
        self.assertEqual((res["token"]["power"], res["token"]["toughness"]), (3, 3))

        no_tok = resolve_aether_refinery_activation("p1", current_energy=0, refinery_count=1, energy_to_pay=0)
        self.assertIsNone(no_tok["token"])
        self.assertEqual(no_tok["energy_after"], 2)

        with self.assertRaises(ValueError):
            resolve_aether_refinery_activation("p1", current_energy=0, refinery_count=1, energy_to_pay=5)

    def test_p2_wire_sa_62_aetherstorm_roc_exact_and_fail_closed(self) -> None:
        self._assert_exact_and_fail_closed(
            "Aetherstorm Roc",
            (CAP_AETHERSTORM_ROC_ATTACK,),
            expected_node_count=3,
            preserved_templates={
                0: "printed-keyword-list-v1",
                1: "fixed-counter-creature-entry-trigger-v1",
            },
        )

    def test_p2_wire_sa_62_aetherstorm_roc_rulings(self) -> None:
        # Ruling 2016-09-20: if chosen target becomes illegal, entire ability fizzles and cannot pay {E}{E}.
        fizz = resolve_aetherstorm_roc_attack(
            current_energy=4,
            pay_energy=True,
            defending_player="p2",
            target_creature_id="c1",
            target_controller="p2",
            target_is_legal=False,
        )
        self.assertTrue(fizz["fizzled"])
        self.assertFalse(fizz["paid_energy"])
        self.assertEqual(fizz["energy_after"], 4)
        self.assertEqual(fizz["plus_one_counters_added"], 0)

        # No target chosen: still legal to pay {E}{E} for +1/+1 counter.
        no_tgt = resolve_aetherstorm_roc_attack(
            current_energy=2,
            pay_energy=True,
            defending_player="p2",
            target_creature_id=None,
        )
        self.assertFalse(no_tgt["fizzled"])
        self.assertTrue(no_tgt["paid_energy"])
        self.assertEqual(no_tgt["energy_after"], 0)
        self.assertEqual(no_tgt["plus_one_counters_added"], 1)
        self.assertIsNone(no_tgt["tapped_target_id"])

        # Legal target + pay {E}{E}: both counter and tap.
        ok = resolve_aetherstorm_roc_attack(
            current_energy=3,
            pay_energy=True,
            defending_player="p2",
            target_creature_id="c2",
            target_controller="p2",
            target_is_legal=True,
        )
        self.assertEqual(ok["tapped_target_id"], "c2")
        self.assertEqual(ok["energy_after"], 1)

        with self.assertRaises(ValueError):
            resolve_aetherstorm_roc_attack(
                current_energy=2,
                pay_energy=True,
                defending_player="p2",
                target_creature_id="own",
                target_controller="p1",
            )

    def test_p2_wire_sa_62_aggressive_biomancy_exact_and_fail_closed(self) -> None:
        self._assert_exact_and_fail_closed(
            "Aggressive Biomancy",
            (CAP_AGGRESSIVE_BIOMANCY,),
            expected_node_count=1,
        )

    def test_p2_wire_sa_62_aggressive_biomancy_rulings(self) -> None:
        # Ruling 2024-06-07: strips non-copy state, sets X=0 in mana cost, grants ETB fight trigger.
        toks = resolve_aggressive_biomancy(
            x_value=2,
            controller="p1",
            target_is_legal=True,
            copiable_values={
                "name": "Hydra",
                "has_x_in_mana_cost": True,
                "power": 0,
                "toughness": 0,
                "counters": {"+1/+1": 5},
                "tapped": True,
            },
        )
        self.assertEqual(len(toks), 2)
        for tok in toks:
            self.assertEqual(tok["mana_cost_x_value"], 0)
            self.assertNotIn("counters", tok)
            self.assertNotIn("tapped", tok)
            self.assertIn(AGGRESSIVE_BIOMANCY_FIGHT_TEXT, tok["triggered_abilities"])

        self.assertEqual(
            resolve_aggressive_biomancy(x_value=3, controller="p1", target_is_legal=False, copiable_values={"name": "Bear"}),
            (),
        )
        self.assertFalse(resolve_biomancy_token_etb_fight(token_id="t1", token_controller="p1")["fought"])
        self.assertTrue(
            resolve_biomancy_token_etb_fight(
                token_id="t1",
                token_controller="p1",
                fight_target_id="opp1",
                fight_target_controller="p2",
            )["fought"]
        )
        with self.assertRaises(ValueError):
            resolve_biomancy_token_etb_fight(
                token_id="t1",
                token_controller="p1",
                fight_target_id="own1",
                fight_target_controller="p1",
            )


if __name__ == "__main__":
    unittest.main()
