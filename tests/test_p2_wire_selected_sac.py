from __future__ import annotations
from quorune.rules.capabilities import read_capability_registry_document

import json
from pathlib import Path
from types import SimpleNamespace
import unittest

from quorune.carddb import CardDatabase
from quorune.compiler.p2_face_registry import discover_p2_face_handlers

AUDACIOUS_RESHAPERS_CAPABILITY = "activation.sel_sac.reveal_until_artifact_damage"
GRIMOIRE_REANIMATE_CAPABILITY = "activation.sel_sac.reanimate_all_creatures_black_zombies"
MERCURIAL_DAMAGE_CAPABILITY = "activation.sel_discard.damage_target_creature_mv"
TURNTIMBER_PLANT_CAPABILITY = "trigger.gy_batch.land_cards_create_plant"
BAG_OF_DEVOURING_CAPABILITY = "trigger.sel_sac.linked_exile_d10_return"
from quorune.oracle_ir import compile_oracle_card, generated_programs
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.p2_selected_sac import (
    GRIMOIRE_BLACK_ZOMBIE_ANNOTATION,
    TARGET_CARDS,
    apply_bag_of_devouring_d10_return_activation,
    apply_bag_of_devouring_exile_trigger,
    apply_grimoire_reanimate_activation,
    apply_titan_hunter_gain_life_activation,
    discarded_card_mana_value,
    should_trigger_turntimber_sower_batch,
)
from quorune.zone_trigger_events import ZoneTransitionKind
from common import resolve_pinned_card_db

_PINNED_DB = resolve_pinned_card_db()
_DEFAULT_REGISTRY_PATH = (
    Path(__file__).resolve().parent.parent / "quorune" / "rules" / "capability-registry.json"
)

_WIRED_CAP_SPECS: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    (
        "Audacious Reshapers",
        AUDACIOUS_RESHAPERS_CAPABILITY,
        (
            "activation.selected_zone_change.fixed",
            "damage.amount.positive",
            "damage.result.player_life",
            "library.select.battlefield_controller",
            "library.select.reveal_until_controller",
            "zone.change.destination_replacement",
        ),
    ),
    (
        "Grimoire of the Dead",
        GRIMOIRE_REANIMATE_CAPABILITY,
        (
            "activation.source_zone_change.fixed",
            "counter.producer.fixed_effect",
            "zone.change.destination_replacement",
        ),
    ),
    (
        "Mercurial Chemister",
        MERCURIAL_DAMAGE_CAPABILITY,
        (
            "activation.selected_zone_change.fixed",
            "damage.amount.positive",
            "damage.result.creature_mark",
        ),
    ),
    (
        "Turntimber Sower",
        TURNTIMBER_PLANT_CAPABILITY,
        (
            "token.creation.fixed_definition",
            "trigger.event.normalized_zone_change",
            "trigger.placement.apnap",
        ),
    ),
    (
        "Bag of Devouring",
        BAG_OF_DEVOURING_CAPABILITY,
        (
            "activation.selected_zone_change.fixed",
            "activation.source_zone_change.fixed",
            "permanent.exile.effect",
            "trigger.event.normalized_zone_change",
            "trigger.placement.apnap",
            "zone.change.destination_replacement",
            "zone.draw.library_to_hand",
        ),
    ),
)

def _registry_with_fragment_caps() -> CapabilityRegistry:
    raw = read_capability_registry_document(_DEFAULT_REGISTRY_PATH)
    caps = list(raw["capabilities"])
    existing_ids = {entry["id"] for entry in caps}
    for card_name, cap_id, deps in _WIRED_CAP_SPECS:
        if cap_id in existing_ids:
            continue
        caps.append(
            {
                "id": cap_id,
                "version": 1,
                "status": "trusted",
                "official_rules": ["602.2", "603.2"],
                "supported_profiles": ["traditional", "commander_duel", "commander_review"],
                "dependencies": list(deps),
                "implementation_components": [
                    "quorune.compiler.p2_wire_selected_sac",
                    "quorune.rules.p2_selected_sac",
                ],
                "applicability": {
                    "summary": f"Dedicated p2-sel-sac lowering for {card_name}.",
                    "inputs": ["oracle text matching canonical p2-sel-sac clause"],
                    "outputs": ["exact non-lowerable OracleNode gated on capability closure"],
                    "exclusions": ["non-matching oracle text or untrusted capability"],
                },
                "required_evidence": [
                    "positive",
                    "negative",
                    "interaction",
                    "multiplayer",
                    "privacy",
                    "replay",
                ],
                "positive_tests": ["test_p2_wire_selected_sac_all_cards_exact_with_caps"],
                "negative_tests": ["test_p2_wire_selected_sac_fail_closed_without_caps_or_none"],
                "interaction_tests": [
                    "test_p2_wire_selected_sac_preserves_already_exact_nodes_and_marks_wired_non_lowerable"
                ],
                "multiplayer_tests": ["test_p2_wire_selected_sac_all_cards_exact_with_caps"],
                "privacy_tests": ["test_p2_wire_selected_sac_all_cards_exact_with_caps"],
                "replay_tests": ["test_p2_wire_selected_sac_all_cards_exact_with_caps"],
                "blockers": [],
                "dependency_fail_closed_status": "passed",
                "dependency_fail_closed_rationale": "Verified by explicit_capabilities_gate in p2_wire_selected_sac.",
                "implementation_mutation_status": "killed",
                "implementation_mutation_rationale": "Verified by fail-closed tests without capability.",
            }
        )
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


class _StubCard:
    def __init__(
        self,
        object_id: str,
        *,
        name: str,
        type_line: str,
        zone: str,
        owner: str = "p1",
        controller: str = "p1",
        mana_cost: str = "",
        cmc: int = 0,
        is_token: bool = False,
        tapped: bool = False,
        counters: dict[str, int] | None = None,
    ) -> None:
        self.object_id = object_id
        self.logical_object_id = f"log-{object_id}"
        self.ref = f"ref-{object_id}"
        self.name = name
        self.type_line = type_line
        self.zone = zone
        self.owner = owner
        self.controller = controller
        self.mana_cost = mana_cost
        self.cmc = cmc
        self.is_token = is_token
        self.tapped = tapped
        self.phased_out = False
        self.zone_timestamp = 1
        self.counters = dict(counters or {})
        self.annotations: dict[str, object] = {}


class _StubHost:
    def __init__(self, cards: list[_StubCard], players: tuple[str, ...] = ("p1", "p2")) -> None:
        player_map = {
            seat: SimpleNamespace(zones={"library": [], "hand": [], "graveyard": [], "battlefield": [], "exile": []})
            for seat in players
        }
        card_map: dict[str, _StubCard] = {}
        for card in cards:
            card_map[card.object_id] = card
            zone_owner = card.controller if card.zone == "battlefield" else card.owner
            if zone_owner in player_map and card.zone in player_map[zone_owner].zones:
                player_map[zone_owner].zones[card.zone].append(card.object_id)
        self.state = SimpleNamespace(
            cards=card_map,
            players=player_map,
            seed=42,
            turn_number=1,
            sacrifice_prohibitions=(),
        )
        self.effects_applied: list[dict[str, object]] = []
        self.exiled_records: list[dict[str, object]] = []

    def _effective_card_data(self, card: _StubCard) -> dict[str, object]:
        return {
            "name": card.name,
            "type_line": card.type_line,
            "mana_cost": card.mana_cost,
            "cmc": card.cmc,
        }

    def _type_parts(self, type_line: str) -> tuple[list[str], list[str], list[str]]:
        left = type_line.split("\u2014", 1)[0].split("-", 1)[0]
        return left.split(), [], []

    def apply_effect(self, effect: dict[str, object], *, actor: str) -> None:
        self.effects_applied.append({"effect": dict(effect), "actor": actor})

    def exile_cards_with_provenance(
        self,
        object_ids: list[str],
        *,
        source_object_id: str,
        pile_id: str,
        provenance_kind: object,
        source_logical_object_id: str,
        owner: str,
        instruction_id: str,
        face_down: bool,
        viewers: tuple[str, ...],
        reason: str,
    ) -> None:
        for oid in object_ids:
            card = self.state.cards[oid]
            src_zone = self.state.players[card.owner].zones.get(card.zone, [])
            if oid in src_zone:
                src_zone.remove(oid)
            card.zone = "exile"
            card.zone_timestamp += 1
            self.state.players[card.owner].zones["exile"].append(oid)
            card.annotations["exile_pile_tags"] = [
                {
                    "pile": {
                        "pile_id": pile_id,
                        "source_logical_object_id": source_logical_object_id,
                    },
                    "zone_timestamp": card.zone_timestamp,
                }
            ]
            self.exiled_records.append(
                {
                    "object_id": oid,
                    "pile_id": pile_id,
                    "source_logical_object_id": source_logical_object_id,
                    "instruction_id": instruction_id,
                    "reason": reason,
                }
            )


class _StubZoneTransitionOwner:
    def __init__(self, host: _StubHost) -> None:
        self._host = host

    def move_card(
        self,
        object_id: str,
        destination: str,
        *,
        controller: str | None = None,
        putting_player: str | None = None,
        reason: str = "",
        semantic_events: bool = True,
        transition_kind: ZoneTransitionKind | None = None,
    ) -> None:
        card = self._host.state.cards[object_id]
        old_zone_owner = card.controller if card.zone == "battlefield" else card.owner
        old_list = self._host.state.players[old_zone_owner].zones.get(card.zone, [])
        if object_id in old_list:
            old_list.remove(object_id)
        card.zone = destination
        if controller is not None:
            card.controller = controller
        new_zone_owner = card.controller if destination == "battlefield" else card.owner
        self._host.state.players[new_zone_owner].zones[destination].append(object_id)
        card.zone_timestamp += 1


class P2WireSelectedSacCompilerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(_PINNED_DB)
        cls.reg_with_caps = _registry_with_fragment_caps()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.db.close()

    def test_p2_wire_selected_sac_handlers_discovered(self) -> None:
        handlers = discover_p2_face_handlers(refresh=True)
        claimed = {
            name
            for handler in handlers
            if handler.source == "p2_wire_selected_sac"
            for name in handler.face_names
        }
        self.assertEqual(
            claimed,
            {
                "Audacious Reshapers",
                "Grimoire of the Dead",
                "Mercurial Chemister",
                "Turntimber Sower",
                "Bag of Devouring",
            },
        )

    def test_p2_wire_selected_sac_all_cards_exact_with_caps(self) -> None:
        for card_name in TARGET_CARDS:
            with self.subTest(card=card_name):
                record = self.db.lookup(card_name)
                ir = compile_oracle_card(
                    record,
                    capability_registry=self.reg_with_caps,
                    capability_profile="commander_review",
                )
                self.assertEqual(ir.status, "exact")
                self.assertEqual(ir.material_residuals, ())
                programs = generated_programs(
                    self.db,
                    record,
                    capability_registry=self.reg_with_caps,
                    capability_profile="commander_review",
                )
                self.assertIsInstance(programs, list)
                for face in ir.faces:
                    for node in face.nodes:
                        self.assertTrue(node.exact)
                        self.assertEqual(
                            node.capability_dependencies,
                            tuple(sorted(node.capability_dependencies)),
                        )

    def test_p2_wire_selected_sac_preserves_already_exact_nodes_and_marks_wired_non_lowerable(self) -> None:
        # Grimoire of the Dead: front:n1 exact/lowerable, front:n2 wired non-lowerable
        grimoire_ir = compile_oracle_card(
            self.db.lookup("Grimoire of the Dead"),
            capability_registry=self.reg_with_caps,
            capability_profile="commander_review",
        )
        g_nodes = grimoire_ir.faces[0].nodes
        self.assertEqual(g_nodes[0].template_id, "place-fixed-counter-source-permanent-v1")
        self.assertTrue(g_nodes[0].lowerable)
        self.assertFalse(g_nodes[1].lowerable)
        self.assertIn(GRIMOIRE_REANIMATE_CAPABILITY, g_nodes[1].capability_dependencies)

        # Mercurial Chemister: front:n1 exact/lowerable, front:n2 wired non-lowerable
        chem_ir = compile_oracle_card(
            self.db.lookup("Mercurial Chemister"),
            capability_registry=self.reg_with_caps,
            capability_profile="commander_review",
        )
        c_nodes = chem_ir.faces[0].nodes
        self.assertEqual(c_nodes[0].template_id, "draw-controller-v1")
        self.assertTrue(c_nodes[0].lowerable)
        self.assertFalse(c_nodes[1].lowerable)
        self.assertIn(MERCURIAL_DAMAGE_CAPABILITY, c_nodes[1].capability_dependencies)

        # Turntimber Sower: front:n1 wired non-lowerable, front:n2 exact/lowerable
        sower_ir = compile_oracle_card(
            self.db.lookup("Turntimber Sower"),
            capability_registry=self.reg_with_caps,
            capability_profile="commander_review",
        )
        s_nodes = sower_ir.faces[0].nodes
        self.assertFalse(s_nodes[0].lowerable)
        self.assertIn(TURNTIMBER_PLANT_CAPABILITY, s_nodes[0].capability_dependencies)
        self.assertEqual(s_nodes[1].template_id, "return-target-land-card-from-own-graveyard-v1")
        self.assertTrue(s_nodes[1].lowerable)

        # Bag of Devouring: front:n1 & front:n3 wired non-lowerable, front:n2 exact/lowerable
        bag_ir = compile_oracle_card(
            self.db.lookup("Bag of Devouring"),
            capability_registry=self.reg_with_caps,
            capability_profile="commander_review",
        )
        b_nodes = bag_ir.faces[0].nodes
        self.assertFalse(b_nodes[0].lowerable)
        self.assertIn(BAG_OF_DEVOURING_CAPABILITY, b_nodes[0].capability_dependencies)
        self.assertEqual(b_nodes[1].template_id, "draw-controller-v1")
        self.assertTrue(b_nodes[1].lowerable)
        self.assertFalse(b_nodes[2].lowerable)
        self.assertIn(BAG_OF_DEVOURING_CAPABILITY, b_nodes[2].capability_dependencies)

        # Titan Hunter: untouched, both already exact/lowerable
        titan_ir = compile_oracle_card(
            self.db.lookup("Titan Hunter"),
            capability_registry=self.reg_with_caps,
            capability_profile="commander_review",
        )
        t_nodes = titan_ir.faces[0].nodes
        self.assertEqual(t_nodes[0].template_id, "fixed-typed-effect-step-trigger-v1")
        self.assertTrue(t_nodes[0].lowerable)
        self.assertEqual(t_nodes[1].template_id, "gain-life-controller-v1")
        self.assertTrue(t_nodes[1].lowerable)

    def test_p2_wire_selected_sac_fail_closed_without_caps_or_none(self) -> None:
        for card_name, cap_id, _ in _WIRED_CAP_SPECS:
            record = self.db.lookup(card_name)
            with self.subTest(card=card_name, mode="without_cap"):
                reg_without = _registry_without_cap(cap_id)
                ir = compile_oracle_card(
                    record,
                    capability_registry=reg_without,
                    capability_profile="commander_review",
                )
                self.assertNotEqual(ir.status, "exact")
                self.assertTrue(ir.material_residuals)
                all_blockers = {b for r in ir.material_residuals for b in r.blockers}
                self.assertIn(f"capability:missing:{cap_id}", all_blockers)

            with self.subTest(card=card_name, mode="none_registry"):
                ir_none = compile_oracle_card(
                    record,
                    capability_registry=None,
                    capability_profile="commander_review",
                )
                self.assertNotEqual(ir_none.status, "exact")
                self.assertTrue(ir_none.material_residuals)
                none_blockers = {b for r in ir_none.material_residuals for b in r.blockers}
                self.assertIn(f"capability:{cap_id}", none_blockers)


class P2WireSelectedSacRulingsTests(unittest.TestCase):
    def test_p2_wire_selected_sac_ruling_grimoire_artifact_creature_reanimated(self) -> None:
        # Scryfall ruling 2011-09-22: "Creature cards" includes multitype e.g. Artifact Creature.
        import unittest.mock as mock

        grimoire = _StubCard(
            "g1",
            name="Grimoire of the Dead",
            type_line="Legendary Artifact \u2014 Book",
            zone="battlefield",
            counters={"study": 3},
        )
        art_creature = _StubCard(
            "c1",
            name="Solemn Simulacrum",
            type_line="Artifact Creature \u2014 Golem",
            zone="graveyard",
            owner="p2",
            controller="p2",
        )
        non_creature = _StubCard(
            "a1",
            name="Sol Ring",
            type_line="Artifact",
            zone="graveyard",
            owner="p2",
            controller="p2",
        )
        host = _StubHost([grimoire, art_creature, non_creature])
        with mock.patch("quorune.zone_transitions.ZoneTransitionOwner", _StubZoneTransitionOwner):
            result = apply_grimoire_reanimate_activation(host, source_object_id="g1", actor="p1")
        self.assertTrue(result["sacrificed"])
        self.assertEqual(result["reanimated_refs"], ("ref-c1",))
        self.assertEqual(art_creature.zone, "battlefield")
        self.assertEqual(art_creature.controller, "p1")
        self.assertIn(GRIMOIRE_BLACK_ZOMBIE_ANNOTATION, art_creature.annotations)
        self.assertEqual(non_creature.zone, "graveyard")

    def test_p2_wire_selected_sac_ruling_mercurial_land_and_x_mana_value(self) -> None:
        # Scryfall rulings 2012-10-01: land MV = 0; {X} counts as 0.
        land = _StubCard("l1", name="Island", type_line="Basic Land \u2014 Island", zone="hand", mana_cost="", cmc=0)
        x_spell = _StubCard("x1", name="Blaze", type_line="Sorcery", zone="hand", mana_cost="{X}{R}", cmc=1)
        x_only = _StubCard("x2", name="Walking Ballista", type_line="Artifact Creature", zone="hand", mana_cost="{X}{X}", cmc=0)
        hybrid_2 = _StubCard("h1", name="Beseech the Queen", type_line="Sorcery", zone="hand", mana_cost="{2/B}{2/B}{2/B}", cmc=6)
        host = _StubHost([land, x_spell, x_only, hybrid_2])
        self.assertEqual(discarded_card_mana_value(host, land), 0)
        self.assertEqual(discarded_card_mana_value(host, x_spell), 1)
        self.assertEqual(discarded_card_mana_value(host, x_only), 0)
        self.assertEqual(discarded_card_mana_value(host, hybrid_2), 6)

    def test_p2_wire_selected_sac_ruling_titan_hunter_self_sacrifice(self) -> None:
        # Scryfall ruling 2020-04-17: Titan Hunter may sacrifice itself.
        import unittest.mock as mock

        titan = _StubCard(
            "t1",
            name="Titan Hunter",
            type_line="Creature \u2014 Human Warrior",
            zone="battlefield",
        )
        host = _StubHost([titan])
        with mock.patch("quorune.zone_transitions.ZoneTransitionOwner", _StubZoneTransitionOwner):
            res = apply_titan_hunter_gain_life_activation(
                host,
                source_object_id="t1",
                sacrificed_object_id="t1",
                actor="p1",
            )
        self.assertTrue(res["sacrificed"])
        self.assertEqual(res["life_gained"], 4)
        self.assertEqual(titan.zone, "graveyard")

    def test_p2_wire_selected_sac_ruling_turntimber_sower_batch_once(self) -> None:
        # Scryfall ruling 2018-07-13: multiple simultaneous land entries trigger only once.
        host = _StubHost([])
        events = [
            {"destination": "graveyard", "owner": "p1", "types": ("land",)},
            {"destination": "graveyard", "owner": "p1", "types": ("land", "creature")},
        ]
        self.assertTrue(should_trigger_turntimber_sower_batch(host, events, controller="p1"))
        self.assertFalse(should_trigger_turntimber_sower_batch(host, events, controller="p2"))
        self.assertFalse(
            should_trigger_turntimber_sower_batch(
                host,
                [{"destination": "graveyard", "owner": "p1", "types": ("creature",)}],
                controller="p1",
            )
        )

    def test_p2_wire_selected_sac_ruling_bag_left_graveyard_not_exiled_or_linked(self) -> None:
        # Scryfall ruling 2021-07-23: if sacrificed card left graveyard before resolution, do not exile/link.
        import unittest.mock as mock

        bag = _StubCard("b1", name="Bag of Devouring", type_line="Artifact", zone="battlefield")
        gone = _StubCard("c1", name="Relic", type_line="Artifact", zone="hand")
        tok = _StubCard("tok1", name="Treasure", type_line="Artifact", zone="graveyard", is_token=True)
        host = _StubHost([bag, gone, tok])

        self.assertEqual(
            apply_bag_of_devouring_exile_trigger(host, source_object_id="b1", sacrificed_object_id="c1", actor="p1"),
            {"exiled": False, "reason": "left_graveyard"},
        )
        self.assertEqual(
            apply_bag_of_devouring_exile_trigger(host, source_object_id="b1", sacrificed_object_id="tok1", actor="p1"),
            {"exiled": False, "reason": "token"},
        )
        self.assertEqual(
            apply_bag_of_devouring_exile_trigger(host, source_object_id="b1", sacrificed_object_id="b1", actor="p1"),
            {"exiled": False, "reason": "self"},
        )
        self.assertEqual(host.exiled_records, [])

        with mock.patch("quorune.zone_transitions.ZoneTransitionOwner", _StubZoneTransitionOwner):
            d10_res = apply_bag_of_devouring_d10_return_activation(
                host,
                source_object_id="b1",
                actor="p1",
                roll_result=5,
            )
        self.assertTrue(d10_res["sacrificed"])
        self.assertEqual(d10_res["roll_result"], 5)
        self.assertEqual(d10_res["returned_refs"], ())


if __name__ == "__main__":
    unittest.main()
