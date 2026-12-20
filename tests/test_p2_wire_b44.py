from __future__ import annotations
from quorune.rules.capabilities import read_capability_registry_document

"""Compiler wiring and Scryfall rulings tests for ``quorune/compiler/p2_wire_b44.py``."""

import json
from pathlib import Path
from typing import Any
import unittest

from quorune.carddb import CardDatabase
from quorune.compiler.p2_face_registry import discover_p2_face_handlers
# Constants migrated from retired quorune.compiler.p2_wire_b44 handlers to p2_wire_specs/sb_2.json.
KUJATA_CH3_TEMPLATE_ID = 'summon-kujata-chapter-3-v1'
MOG_XII_CH23_TEMPLATE_ID = 'summon-good-king-mog-xii-chapter-23-v1'
P2_WIRE_B44_CAPABILITIES = {'Suffer the Past': 'spell.graveyard.exile_x_target_life_swing', 'Summon: Esper Valigarmanda': 'saga.valigarmanda.linked_exile_mana_cast', 'Summon: Good King Mog XII': 'saga.good_king_mog_xii.delayed_copy_non_saga_token', 'Summon: Kujata': 'saga.kujata.chapters_and_reflexive_discard_burn', 'Summon: Magus Sisters': 'saga.magus_sisters.random_modal_shield_fight', 'Summon: Valefor': 'saga.valefor.turn_order_greatest_mv_bounce_stun', "Summoner's Sending": 'trigger.end_step.exile_creature_gy_spirit_mv4'}
P2_WIRE_B44_ORACLE_IDS = {'Suffer the Past': 'edf46ef0-159d-4f0b-ae14-14e0c8446382', 'Summon: Esper Valigarmanda': 'cecd2f49-8ccb-472d-9cf1-fd0f4d93546d', 'Summon: Good King Mog XII': '2148820c-85b6-4598-adf2-10873001a779', 'Summon: Kujata': '9fe77f70-85cf-4a18-9451-2fad4c341f07', 'Summon: Magus Sisters': '06f11ff8-cc99-411d-b00b-464ba4b7b87d', 'Summon: Valefor': '67d29e56-9ca8-46bc-9ee0-20184e867ce4', "Summoner's Sending": '46b01055-4839-4b95-aa53-b954e9669e03'}
SUFFER_THE_PAST_CAPABILITY = 'spell.graveyard.exile_x_target_life_swing'
SUFFER_THE_PAST_NAME = 'Suffer the Past'
SUFFER_THE_PAST_TEMPLATE_ID = 'suffer-the-past-exile-x-life-swing-v1'
SUMMONERS_SENDING_CAPABILITY = 'trigger.end_step.exile_creature_gy_spirit_mv4'
SUMMONERS_SENDING_NAME = "Summoner's Sending"
SUMMONERS_SENDING_TEMPLATE_ID = 'summoners-sending-end-step-spirit-v1'
SUMMON_ESPER_VALIGARMANDA_CAPABILITY = 'saga.valigarmanda.linked_exile_mana_cast'
SUMMON_ESPER_VALIGARMANDA_NAME = 'Summon: Esper Valigarmanda'
SUMMON_GOOD_KING_MOG_XII_CAPABILITY = 'saga.good_king_mog_xii.delayed_copy_non_saga_token'
SUMMON_GOOD_KING_MOG_XII_NAME = 'Summon: Good King Mog XII'
SUMMON_KUJATA_CAPABILITY = 'saga.kujata.chapters_and_reflexive_discard_burn'
SUMMON_KUJATA_NAME = 'Summon: Kujata'
SUMMON_VALEFOR_CAPABILITY = 'saga.valefor.turn_order_greatest_mv_bounce_stun'
SUMMON_VALEFOR_NAME = 'Summon: Valefor'
VALEFOR_CH1_TEMPLATE_ID = 'summon-valefor-chapter-1-v1'
VALIGARMANDA_CH1_TEMPLATE_ID = 'summon-esper-valigarmanda-chapter-1-v1'
VALIGARMANDA_CH234_TEMPLATE_ID = 'summon-esper-valigarmanda-chapter-234-v1'
from quorune.compiler.p2_wire_b44 import (
    MAGUS_SISTERS_MODAL_TEMPLATE_ID,
    SUMMON_MAGUS_SISTERS_CAPABILITY,
    SUMMON_MAGUS_SISTERS_NAME,
)
from quorune.oracle_ir import compile_oracle_card, generated_programs
from quorune.rules.capabilities import CapabilityRegistry
from quorune.rules.p2_b44 import (
    MogXIIState,
    ValigarmandaState,
    apply_shield_counter_damage,
    apply_shield_counter_destroy,
    copy_non_saga_token,
    eligible_magus_modes,
    resolve_kujata_chapter_3,
    resolve_magus_sisters_mode,
    resolve_mog_xii_chapter_23,
    resolve_suffer_the_past,
    resolve_summoners_sending_trigger,
    resolve_valefor_chapter_1,
    resolve_valigarmanda_chapter_1,
    resolve_valigarmanda_chapter_234,
    trigger_mog_xii_on_spell_cast,
)
from common import resolve_pinned_card_db

_DB_PATH = resolve_pinned_card_db()
_REGISTRY_PATH = (
    Path(__file__).resolve().parent.parent / "quorune" / "rules" / "capability-registry.json"
)
_PROFILES = ["traditional", "commander_duel", "commander_review"]
_ALL_CAPS = tuple(sorted(set(P2_WIRE_B44_CAPABILITIES.values())))
_CAP_DEPS: dict[str, list[str]] = {
    SUFFER_THE_PAST_CAPABILITY: [],
    SUMMON_ESPER_VALIGARMANDA_CAPABILITY: ["trigger.placement.apnap"],
    SUMMON_GOOD_KING_MOG_XII_CAPABILITY: ["trigger.placement.apnap"],
    SUMMON_KUJATA_CAPABILITY: ["trigger.placement.apnap"],
    SUMMON_MAGUS_SISTERS_CAPABILITY: ["trigger.placement.apnap"],
    SUMMON_VALEFOR_CAPABILITY: ["trigger.placement.apnap"],
    SUMMONERS_SENDING_CAPABILITY: ["trigger.placement.apnap"],
}


def _cap_entry(cap_id: str) -> dict[str, Any]:
    return {
        "id": cap_id,
        "version": 1,
        "status": "trusted",
        "supported_profiles": list(_PROFILES),
        "official_rules": ["122.1c", "603.2", "607.2a", "608.2", "707.2", "714.3"],
        "dependencies": list(_CAP_DEPS.get(cap_id, [])),
        "implementation_components": [
            "quorune.rules.p2_b44",
            "quorune.compiler.p2_wire_b44",
        ],
        "applicability": {
            "summary": f"Bounded contract for {cap_id}.",
            "inputs": ["card state"],
            "outputs": ["updated state"],
            "exclusions": ["unsupported variants"],
        },
        "required_evidence": [
            "positive",
            "negative",
            "interaction",
            "multiplayer",
            "privacy",
            "replay",
        ],
        "positive_tests": ["test_p2_wire_b44_all_cards_compile_exact"],
        "negative_tests": ["test_p2_wire_b44_fail_closed_missing_capability"],
        "interaction_tests": ["test_p2_wire_b44_all_cards_compile_exact"],
        "multiplayer_tests": ["test_p2_wire_b44_valefor_and_valigarmanda_rulings"],
        "privacy_tests": ["test_p2_wire_b44_all_cards_compile_exact"],
        "replay_tests": ["test_p2_wire_b44_all_cards_compile_exact"],
        "implementation_mutation_status": "killed",
        "implementation_mutation_rationale": "Fail-closed capability gate verified by negative tests.",
        "dependency_fail_closed_status": "passed",
        "dependency_fail_closed_rationale": "Missing capabilities emit capability:missing blockers.",
        "blockers": [],
    }


def _build_registry(*, include_caps: tuple[str, ...] = _ALL_CAPS) -> CapabilityRegistry:
    raw = read_capability_registry_document(_REGISTRY_PATH)
    keep = set(include_caps)
    existing = [c for c in raw["capabilities"] if c["id"] not in set(_ALL_CAPS)]
    added = [_cap_entry(cid) for cid in _ALL_CAPS if cid in keep]
    raw["capabilities"] = existing + added
    reg = CapabilityRegistry(raw)
    reg.mark_evidence_verified("0" * 64)
    return reg


def _registry_without_cap(cap_id: str) -> CapabilityRegistry:
    return _build_registry(include_caps=tuple(c for c in _ALL_CAPS if c != cap_id))


class TestP2WireB44Compiler(unittest.TestCase):
    """Compiler discovery, exact compilation, program generation, and fail-closed tests."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.catalog = CardDatabase(_DB_PATH)
        cls.reg_with_caps = _build_registry()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.catalog.close()

    def test_p2_wire_b44_handlers_autodiscovered(self) -> None:
        handlers = discover_p2_face_handlers()
        wired_faces: set[str] = set()
        for handler in handlers:
            if handler.source == "p2_wire_b44":
                wired_faces.update(handler.face_names)
        self.assertEqual(wired_faces, set(P2_WIRE_B44_ORACLE_IDS.keys()))

    def test_p2_wire_b44_all_cards_compile_exact(self) -> None:
        expected_templates = {
            SUFFER_THE_PAST_NAME: {SUFFER_THE_PAST_TEMPLATE_ID},
            SUMMON_ESPER_VALIGARMANDA_NAME: {
                VALIGARMANDA_CH1_TEMPLATE_ID,
                VALIGARMANDA_CH234_TEMPLATE_ID,
            },
            SUMMON_GOOD_KING_MOG_XII_NAME: {MOG_XII_CH23_TEMPLATE_ID},
            SUMMON_KUJATA_NAME: {KUJATA_CH3_TEMPLATE_ID},
            SUMMON_MAGUS_SISTERS_NAME: {MAGUS_SISTERS_MODAL_TEMPLATE_ID},
            SUMMON_VALEFOR_NAME: {VALEFOR_CH1_TEMPLATE_ID},
            SUMMONERS_SENDING_NAME: {SUMMONERS_SENDING_TEMPLATE_ID},
        }
        for name, oid in P2_WIRE_B44_ORACLE_IDS.items():
            record = self.catalog.by_oracle_id(oid)
            ir = compile_oracle_card(
                record,
                capability_registry=self.reg_with_caps,
                capability_profile="commander_review",
            )
            self.assertEqual(ir.status, "exact", msg=f"{name}: {ir.material_residuals}")
            self.assertEqual(ir.material_residuals, (), msg=name)
            templates = {
                node.template_id
                for face in ir.faces
                for node in face.nodes
                if node.template_id in expected_templates[name]
            }
            self.assertEqual(templates, expected_templates[name], msg=name)
            for face in ir.faces:
                self.assertTrue(face.exact, msg=name)
                self.assertEqual(face.residuals, (), msg=name)
                for node in face.nodes:
                    if node.template_id in expected_templates[name]:
                        self.assertFalse(node.lowerable, msg=f"{name}: {node.template_id}")
                        self.assertTrue(node.exact, msg=f"{name}: {node.template_id}")
                        self.assertEqual(
                            node.capability_dependencies,
                            (P2_WIRE_B44_CAPABILITIES[name],),
                            msg=name,
                        )
            programs = generated_programs(
                self.catalog,
                record,
                capability_registry=self.reg_with_caps,
                capability_profile="commander_review",
            )
            self.assertIsInstance(programs, list)
            for prog in programs:
                self.assertEqual(prog.oracle_id, oid)
                self.assertTrue(prog.key)

    def test_p2_wire_b44_preserves_already_exact_nodes(self) -> None:
        mog = compile_oracle_card(
            self.catalog.by_oracle_id(P2_WIRE_B44_ORACLE_IDS[SUMMON_GOOD_KING_MOG_XII_NAME]),
            capability_registry=self.reg_with_caps,
            capability_profile="commander_review",
        )
        self.assertEqual(mog.faces[0].nodes[0].template_id, "ordinary-saga-chapter-1-v1")
        self.assertEqual(mog.faces[0].nodes[2].template_id, "ordinary-saga-chapter-4-v1")
        self.assertEqual(mog.faces[0].nodes[3].template_id, "printed-keyword-list-v1")

        kujata = compile_oracle_card(
            self.catalog.by_oracle_id(P2_WIRE_B44_ORACLE_IDS[SUMMON_KUJATA_NAME]),
            capability_registry=self.reg_with_caps,
            capability_profile="commander_review",
        )
        self.assertEqual(kujata.faces[0].nodes[0].template_id, "ordinary-saga-chapter-1-v1")
        self.assertEqual(kujata.faces[0].nodes[1].template_id, "ordinary-saga-chapter-2-v1")
        self.assertEqual(kujata.faces[0].nodes[3].template_id, "printed-keyword-list-v1")

        valefor = compile_oracle_card(
            self.catalog.by_oracle_id(P2_WIRE_B44_ORACLE_IDS[SUMMON_VALEFOR_NAME]),
            capability_registry=self.reg_with_caps,
            capability_profile="commander_review",
        )
        self.assertEqual(valefor.faces[0].nodes[1].template_id, "ordinary-saga-chapter-2-v1")
        self.assertEqual(valefor.faces[0].nodes[2].template_id, "ordinary-saga-chapter-3-v1")
        self.assertEqual(valefor.faces[0].nodes[3].template_id, "ordinary-saga-chapter-4-v1")
        self.assertEqual(valefor.faces[0].nodes[4].template_id, "printed-keyword-list-v1")

    def test_p2_wire_b44_fail_closed_none_registry(self) -> None:
        for name, oid in P2_WIRE_B44_ORACLE_IDS.items():
            cap_id = P2_WIRE_B44_CAPABILITIES[name]
            record = self.catalog.by_oracle_id(oid)
            ir = compile_oracle_card(
                record,
                capability_registry=None,
                capability_profile="commander_review",
            )
            self.assertNotEqual(ir.status, "exact", msg=name)
            blockers = {b for r in ir.material_residuals for b in r.blockers}
            self.assertIn(f"capability:{cap_id}", blockers, msg=name)

    def test_p2_wire_b44_fail_closed_missing_capability(self) -> None:
        for name, oid in P2_WIRE_B44_ORACLE_IDS.items():
            cap_id = P2_WIRE_B44_CAPABILITIES[name]
            reg_without = _registry_without_cap(cap_id)
            record = self.catalog.by_oracle_id(oid)
            ir = compile_oracle_card(
                record,
                capability_registry=reg_without,
                capability_profile="commander_review",
            )
            self.assertNotEqual(ir.status, "exact", msg=name)
            blockers = {b for r in ir.material_residuals for b in r.blockers}
            self.assertIn(f"capability:missing:{cap_id}", blockers, msg=name)


class TestP2WireB44Rulings(unittest.TestCase):
    """Focused Scryfall ruling tests for ``quorune/rules/p2_b44.py``."""

    def test_p2_wire_b44_suffer_the_past_rulings(self) -> None:
        res = resolve_suffer_the_past(
            "stp1",
            "p1",
            "p2",
            3,
            ("c1", "c2", "c3"),
            target_player_legal=False,
            graveyard_card_ids=("c1", "c3"),
        )
        self.assertFalse(res["fizzled"])
        self.assertEqual(res["exiled_count"], 2)
        self.assertEqual(res["target_player_life_loss"], 0)
        self.assertEqual(res["controller_life_gain"], 2)
        self.assertEqual(res["life_gain_event_count"], 1)

    def test_p2_wire_b44_valefor_and_valigarmanda_rulings(self) -> None:
        state = ValigarmandaState(source_ref="val1", controller="p1", lore_counters=2)
        state, _ = resolve_valigarmanda_chapter_1(
            state,
            {"p1": [{"card_id": "i1", "card_types": ["Instant"]}]},
            {"p1": "i1"},
        )
        state, res = resolve_valigarmanda_chapter_234(state, cast_card_id="i1")
        self.assertTrue(res["uses_stack"])
        self.assertFalse(res["is_mana_ability"])
        self.assertEqual(res["cast_window"], "during_resolution")
        self.assertEqual(res["mana_added"], {"R": 2})

        bounced = resolve_valefor_chapter_1(
            "vf1",
            "p1",
            ("p1", "p2", "p3"),
            {
                "p2": [{"object_id": "a", "mana_value": 5, "owner": "p2"}],
                "p3": [{"object_id": "b", "mana_value": 4, "owner": "p1"}],
            },
            {"p2": "a", "p3": "b"},
        )
        self.assertEqual(bounced["choice_order"], ["p2", "p3"])
        self.assertTrue(bounced["simultaneous_return"])

    def test_p2_wire_b44_mog_kujata_magus_sending_rulings(self) -> None:
        mog = resolve_mog_xii_chapter_23(MogXIIState("m1", "p1", turn_number=3))
        triggers = trigger_mog_xii_on_spell_cast(
            mog, caster="p1", spell={"card_types": ["Instant"]}, current_turn=3
        )
        self.assertEqual(len(triggers), 1)
        self.assertTrue(triggers[0]["resolves_before_spell"])
        self.assertTrue(triggers[0]["resolves_if_spell_countered"])
        copied = copy_non_saga_token(
            "m1",
            "p1",
            {"object_id": "t1", "is_token": True, "controller": "p1", "copiable_characteristics": {"name": "Moogle"}},
        )
        self.assertFalse(copied["copies_non_copy_effects"])
        self.assertEqual(copied["counters"], {})

        kujata = resolve_kujata_chapter_3(
            "k1", "p1", ("p2", "p3"), {"card_id": "x1", "mana_value": 0}
        )
        self.assertEqual(kujata["reflexive_trigger"]["amount"], 0)

        self.assertEqual(eligible_magus_modes(False), ("fight",))
        self.assertEqual(
            resolve_magus_sisters_mode("ms1", "p1", "defense", target_creature_id="c1", target_on_battlefield=False)["events"],
            [],
        )
        self.assertEqual(apply_shield_counter_damage(2, 5, preventable=True)["shield_counters_remaining"], 1)
        self.assertEqual(apply_shield_counter_damage(1, 5, preventable=False)["damage_dealt"], 5)
        self.assertTrue(apply_shield_counter_destroy(1, reason="sacrifice")["destroyed"])

        sending = resolve_summoners_sending_trigger(
            "ss1",
            "p1",
            "p1",
            choose_to_exile=True,
            target_card={"card_id": "c4", "card_types": ["Creature"], "mana_value": 4},
        )
        self.assertEqual(sending["plus_one_counters"], 1)


if __name__ == "__main__":
    unittest.main()
