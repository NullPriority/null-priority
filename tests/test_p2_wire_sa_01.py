from __future__ import annotations
from quorune.rules.capabilities import read_capability_registry_document

import json
from pathlib import Path
import unittest

from quorune.carddb import CardDatabase
from quorune.compiler.p2_face_registry import discover_p2_face_handlers
# Inlined from declarative spec p2_wire_specs/sa_01_14.json
ALEXANDER_CAPABILITY = 'activation.reveal_top_each_player_draw_random_opponent_max_mv_damage'
ALEXANDER_CAPS = ('activation.reveal_top_each_player_draw_random_opponent_max_mv_damage', 'damage.result.random_opponent_creature', 'zone.draw.library_to_hand')
ASSIMILATE_THE_WOUNDED_CAPABILITY = 'spell.assimilate.each_opponent_graveyard_died_this_turn'
ASSIMILATE_THE_WOUNDED_CAPS = ('spell.assimilate.each_opponent_graveyard_died_this_turn', 'zone.reanimate.entry_counters', 'zone.reanimate.fixed_target_set')
ASSIMILATION_ASSESSOR_CAPABILITY = 'trigger.attack.assimilate_linked_exiled_creature'
ASSIMILATION_ASSESSOR_CAPS = ('trigger.attack.assimilate_linked_exiled_creature', 'trigger.event.normalized_public_action', 'trigger.placement.apnap', 'zone.reanimate.entry_counters')
BATTLE_OF_WOLF_359_CAPABILITY = 'spell.pump.nonartifact_creatures_minus_controlled_artifact_creatures'
BATTLE_OF_WOLF_359_CAPS = ('spell.pump.nonartifact_creatures_minus_controlled_artifact_creatures',)
BELANNA_TORRES_CAPABILITY = 'activation.surveil_two_optional_reveal_artifact_draw_or_counters'
BELANNA_TORRES_CAPS = ('activation.surveil_two_optional_reveal_artifact_draw_or_counters', 'counter.producer.fixed_effect', 'library.surveil.fixed_controller', 'zone.draw.library_to_hand')
from quorune.oracle_ir import compile_oracle_card, generated_programs
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.p2_sa_01 import (
    ALREADY_EXACT_CARDS,
    FAMILY_CARDS,
    RESIDUAL_CARDS,
    apply_assimilate_type_change,
    card_mana_value_in_library,
    is_assimilate_the_wounded_legal_target,
    resolve_alexander_ships_fool,
    resolve_assimilate_the_wounded,
    resolve_assimilation_assessor_attack,
    resolve_battle_of_wolf_359,
    resolve_belanna_torres_activation,
    state_replay_hash,
)
from common import resolve_pinned_card_db

_PINNED_DB = resolve_pinned_card_db()
_DEFAULT_REGISTRY_PATH = (
    Path(__file__).resolve().parent.parent / "quorune" / "rules" / "capability-registry.json"
)

_WIRED_CAP_SPECS: tuple[tuple[str, str, tuple[str, ...], tuple[str, ...]], ...] = (
    (
        "Alexander, Ship's Fool",
        ALEXANDER_CAPABILITY,
        tuple(c for c in ALEXANDER_CAPS if c != ALEXANDER_CAPABILITY),
        ("107.3g", "120.1", "121.1", "202.3", "202.3e", "401.3", "602.2", "701.20"),
    ),
    (
        "Assimilate the Wounded",
        ASSIMILATE_THE_WOUNDED_CAPABILITY,
        tuple(c for c in ASSIMILATE_THE_WOUNDED_CAPS if c != ASSIMILATE_THE_WOUNDED_CAPABILITY),
        ("205.1a", "205.1b", "205.3m", "404.1", "608.2", "608.2b", "613.1d", "614.1c", "701.72"),
    ),
    (
        "Assimilation Assessor",
        ASSIMILATION_ASSESSOR_CAPABILITY,
        tuple(c for c in ASSIMILATION_ASSESSOR_CAPS if c != ASSIMILATION_ASSESSOR_CAPABILITY),
        ("205.1a", "205.1b", "205.3m", "406.2", "603.2", "607.2a", "613.1d", "614.1c", "701.72"),
    ),
    (
        "B'Elanna Torres, Scrapper",
        BELANNA_TORRES_CAPABILITY,
        tuple(c for c in BELANNA_TORRES_CAPS if c != BELANNA_TORRES_CAPABILITY),
        ("121.1", "122.1a", "401.3", "602.2", "701.20", "701.25"),
    ),
    (
        "Battle of Wolf 359",
        BATTLE_OF_WOLF_359_CAPABILITY,
        tuple(c for c in BATTLE_OF_WOLF_359_CAPS if c != BATTLE_OF_WOLF_359_CAPABILITY),
        ("608.2", "611.2c", "613.4c"),
    ),
)


def _registry_with_fragment_caps() -> CapabilityRegistry:
    raw = read_capability_registry_document(_DEFAULT_REGISTRY_PATH)
    caps = list(raw["capabilities"])
    existing_ids = {entry["id"] for entry in caps}
    for _card_name, cap_id, deps, official_rules in _WIRED_CAP_SPECS:
        if cap_id in existing_ids:
            continue
        caps.append(
            {
                "id": cap_id,
                "version": 1,
                "status": "trusted",
                "official_rules": list(official_rules),
                "supported_profiles": ["traditional", "commander_duel", "commander_review"],
                "dependencies": list(deps),
                "implementation_components": [
                    "quorune/compiler/p2_wire_specs/sa_01_14.json",
                    "quorune.rules.p2_sa_01",
                ],
                "applicability": {
                    "summary": f"Dedicated sa-01 lowering for {_card_name}.",
                    "inputs": ["oracle text matching canonical sa-01 clause"],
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
                "positive_tests": ["test_p2_wire_sa_01_all_cards_exact_with_caps"],
                "negative_tests": ["test_p2_wire_sa_01_fail_closed_missing_cap_and_none_registry"],
                "interaction_tests": ["test_p2_wire_sa_01_preserves_already_exact_nodes"],
                "multiplayer_tests": ["test_p2_wire_sa_01_alexander_x_mana_value_and_draw_ruling"],
                "privacy_tests": ["test_p2_wire_sa_01_belanna_torres_already_revealed_ruling"],
                "replay_tests": ["test_p2_wire_sa_01_all_cards_exact_with_caps"],
                "blockers": [],
                "dependency_fail_closed_status": "passed",
                "dependency_fail_closed_rationale": "Verified by explicit_capabilities_gate in p2_wire_specs/sa_01_14.json.",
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


class P2WireSa01CompilerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(_PINNED_DB)
        cls.reg_with_caps = _registry_with_fragment_caps()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.db.close()

    def test_p2_wire_sa_01_handlers_discovered(self) -> None:
        handlers = discover_p2_face_handlers(refresh=True)
        claimed = {
            name
            for handler in handlers
            if handler.source.startswith("p2_wire_specs.sa_01_14:sa-01-")
            for name in handler.face_names
        }
        self.assertEqual(claimed, set(RESIDUAL_CARDS))
        for exact_card in ALREADY_EXACT_CARDS:
            self.assertNotIn(exact_card, claimed)

    def test_p2_wire_sa_01_all_cards_exact_with_caps(self) -> None:
        for card_name in FAMILY_CARDS:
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
                for prog in programs:
                    self.assertTrue(prog.key)

    def test_p2_wire_sa_01_fail_closed_missing_cap_and_none_registry(self) -> None:
        for card_name, cap_id, _deps, _rules in _WIRED_CAP_SPECS:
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

    def test_p2_wire_sa_01_preserves_already_exact_nodes(self) -> None:
        for card_name, expected_exact_tpl in (
            ("Alexander, Ship's Fool", "printed-keyword-list-v1"),
            ("Assimilation Assessor", "move-fixed-public-set-79de76f31ffb4602-v1"),
            ("B'Elanna Torres, Scrapper", "printed-keyword-list-v1"),
        ):
            record = self.db.lookup(card_name)
            ir = compile_oracle_card(
                record,
                capability_registry=self.reg_with_caps,
                capability_profile="commander_review",
            )
            self.assertEqual(ir.faces[0].nodes[0].template_id, expected_exact_tpl)
            self.assertTrue(ir.faces[0].nodes[0].exact)
            self.assertEqual(card_name != "Assimilation Assessor", ir.faces[0].nodes[1].lowerable)

        amanda = self.db.lookup("Amanda Grayson, Logic's Link")
        ir_amanda = compile_oracle_card(
            amanda,
            capability_registry=load_default_capability_registry(),
            capability_profile="commander_review",
        )
        self.assertEqual(ir_amanda.status, "exact")
        self.assertEqual(ir_amanda.material_residuals, ())


from inherited_composition_fixture import InheritedNativeFixture


class RevealedMaximumDamageTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from quorune.deck import DeckDefinition, DeckEntry

        cls.db = CardDatabase(_PINNED_DB)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Library maximum", [
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 30),
        ], ["Isamaru, Hound of Konda"])

    @classmethod
    def tearDownClass(cls):
        cls.db.close()

    def test_reveal_draw_then_damage_one_opponent(self):
        from quorune.record import authoritative_state_hash

        # CR 202.3e, 701.20, 121.2c. X is zero in a library. Each player draws
        # the revealed card absent replacement. Random damage is not targeted.
        for fourth, maximum in (("Plains", 0), ("Banefire", 1), ("Serra Angel", 5)):
            with self.subTest(fourth=fourth):
                game = self.session(20230101)
                source = self.add(game.engine, "Alexander, Ship's Fool")
                self.assert_closed(game, source)
                tops = {}
                for seat in "ABCD":
                    name = fourth if seat == "D" else "Banefire" if seat == "C" and maximum else "Plains"
                    tops[seat] = self.add(game.engine, name, seat=seat, ref="top-" + seat, zone="library")
                self.prepare(game)
                self.checkpoint(game)
                self.priority(game, "A")
                packet = game.packet("pilot:A", full=True)
                action, = [row for row in packet["decision"]["legal_actions"]
                           if row["id"].startswith("activate:" + source.ref + ":")]
                command = {"action_id": action["id"], "pay": "auto"}
                before = authoritative_state_hash(game.state)
                self.assertFalse(game.act("pilot:B", command).ok)
                self.assertEqual(before, authoritative_state_hash(game.state))
                result = game.act("pilot:A", command)
                self.assertTrue(result.ok, result.summary)
                self.assertTrue(game.state.cards[source.object_id].tapped)
                self.assertFalse(game.state.stack[-1].targets)
                for principal in ("pilot:A", "pilot:C", "spectator"):
                    view = json.dumps(game.packet(principal, full=True))
                    self.assertNotIn(tops["D"].ref, view)
                life = {s: game.state.players[s].life for s in tops}
                game = self.replay(game, load=True)
                self.assertIsNone(self.resolve(game))
                for seat, top in tops.items():
                    self.assertIn(top.object_id, game.state.players[seat].zones["hand"])
                    hidden = game.state.players[seat].zones["library"][-1]
                    self.assertNotIn(game.state.cards[hidden].ref, json.dumps(game.packet("spectator", full=True)))
                self.assertEqual(life["A"], game.state.players["A"].life)
                self.assertEqual([0, 0, maximum],
                                 sorted(life[s] - game.state.players[s].life for s in "BCD"))
                self.replay(game, load=True)

    def test_reveal_damage_dependencies(self):
        self.assert_shared_capability_required("d629311f-a7fc-4af5-91ce-5bf506a3cdb3",
                                               "library.top.reveal_each_player_result")


class P2WireSa01RulingsTests(unittest.TestCase):
    def test_p2_wire_sa_01_alexander_x_mana_value_and_draw_ruling(self) -> None:
        # Scryfall ruling (2026-10-07): {X} in library counts as 0 for mana value.
        self.assertEqual(card_mana_value_in_library({"mana_cost": "{X}{R}{R}"}), 2)
        self.assertEqual(card_mana_value_in_library({"mana_cost": "{X}{X}{G}"}), 1)
        self.assertEqual(card_mana_value_in_library({"mana_cost": ""}), 0)

        players = [
            {"player_id": "p1", "library": [{"card_id": "c1", "mana_cost": "{X}{U}"}]},
            {"player_id": "p2", "library": [{"card_id": "c2", "mana_cost": "{3}{B}{B}"}]},
            {"player_id": "p3", "library": []},
        ]
        result = resolve_alexander_ships_fool(
            players, source_controller="p1", random_opponent_index=1
        )
        self.assertEqual(result.revealed_by_player, {"p1": "c1", "p2": "c2", "p3": None})
        self.assertEqual(result.drawn_by_player, {"p1": "c1", "p2": "c2", "p3": None})
        self.assertEqual(result.max_mana_value, 5)
        self.assertEqual(result.chosen_opponent, "p3")
        self.assertEqual(result.damage_dealt, 5)
        self.assertEqual(len(state_replay_hash(result.to_dict())), 64)

        with self.assertRaises(ValueError):
            resolve_alexander_ships_fool(
                players, source_controller="p1", random_opponent_index=5
            )

    def test_p2_wire_sa_01_assimilate_dryad_arbor_ruling_and_linked_exile(self) -> None:
        # Scryfall ruling (2026-10-07): Dryad Arbor becomes Artifact Land Creature — Forest Borg.
        dryad_arbor = {
            "card_id": "dryad_arbor",
            "name": "Dryad Arbor",
            "zone": "graveyard",
            "owner": "p2",
            "supertypes": [],
            "card_types": ["Land", "Creature"],
            "non_creature_subtypes": ["Forest"],
            "creature_subtypes": ["Dryad"],
            "put_into_graveyard_from_battlefield_turn": 4,
        }
        self.assertTrue(
            is_assimilate_the_wounded_legal_target(dryad_arbor, owner="p2", current_turn=4)
        )
        self.assertFalse(
            is_assimilate_the_wounded_legal_target(dryad_arbor, owner="p2", current_turn=5)
        )
        assimilated = apply_assimilate_type_change(dryad_arbor, controller="p1")
        self.assertEqual(assimilated["card_types"], ["Artifact", "Land", "Creature"])
        self.assertEqual(assimilated["non_creature_subtypes"], ["Forest"])
        self.assertEqual(assimilated["creature_subtypes"], ["Borg"])
        self.assertEqual(assimilated["counters"], {"+1/+1": 1})

        # Partial resolution across opponents skips illegal targets (CR 608.2b).
        stale_creature = {
            "card_id": "stale",
            "owner": "p3",
            "zone": "graveyard",
            "card_types": ["Creature"],
            "put_into_graveyard_from_battlefield_turn": 2,
        }
        res_wounded = resolve_assimilate_the_wounded(
            {"p2": dryad_arbor, "p3": stale_creature, "p4": None},
            controller="p1",
            current_turn=4,
        )
        self.assertEqual(len(res_wounded["assimilated"]), 1)
        self.assertEqual(res_wounded["skipped_illegal"], ["stale"])

        # Assimilation Assessor linked exile (CR 607.2a).
        exiled = [
            {
                "card_id": "other_incarnation",
                "zone": "exile",
                "exiled_by_incarnation_id": "assessor-old",
                "card_types": ["Creature"],
            },
            {
                "card_id": "linked_dryad",
                "zone": "exile",
                "exiled_by_incarnation_id": "assessor-cur",
                "card_types": ["Land", "Creature"],
                "non_creature_subtypes": ["Forest"],
                "creature_subtypes": ["Dryad"],
            },
        ]
        res_assessor = resolve_assimilation_assessor_attack(
            exiled,
            source_incarnation_id="assessor-cur",
            chosen_card_id="linked_dryad",
            controller="p1",
        )
        self.assertEqual(res_assessor["eligible_count"], 1)
        self.assertEqual(res_assessor["assimilated"]["creature_subtypes"], ["Borg"])
        self.assertEqual(res_assessor["assimilated"]["non_creature_subtypes"], ["Forest"])
        with self.assertRaises(ValueError):
            resolve_assimilation_assessor_attack(
                exiled,
                source_incarnation_id="assessor-cur",
                chosen_card_id="other_incarnation",
                controller="p1",
            )

    def test_p2_wire_sa_01_belanna_torres_already_revealed_ruling(self) -> None:
        # Scryfall ruling (2026-10-07): declining to reveal while top card is already
        # revealed still counts as NOT revealing/drawing this way -> adds two +1/+1 counters.
        lib = [
            {"card_id": "a1", "card_types": ["Artifact"]},
            {"card_id": "l1", "card_types": ["Land"]},
        ]
        declined = resolve_belanna_torres_activation(
            lib,
            choose_to_reveal=False,
            top_already_revealed=True,
        )
        self.assertIsNone(declined["revealed_this_way"])
        self.assertIsNone(declined["drew_card"])
        self.assertEqual(declined["counters_added"], 2)

        accepted = resolve_belanna_torres_activation(
            lib,
            surveil_to_graveyard_indices=(1,),
            choose_to_reveal=True,
            top_already_revealed=True,
        )
        self.assertEqual(accepted["surveilled_to_graveyard"], ["l1"])
        self.assertEqual(accepted["revealed_this_way"], "a1")
        self.assertEqual(accepted["drew_card"], "a1")
        self.assertEqual(accepted["counters_added"], 0)

    def test_p2_wire_sa_01_battle_of_wolf_359_locks_x_on_resolution(self) -> None:
        # Scryfall ruling (2026-10-07): X is calculated only once on resolution.
        board = [
            {"object_id": "ac1", "controller": "p1", "card_types": ["Artifact", "Creature"]},
            {"object_id": "ac2", "controller": "p1", "card_types": ["Artifact", "Creature"]},
            {"object_id": "opp_ac", "controller": "p2", "card_types": ["Artifact", "Creature"]},
            {"object_id": "c1", "controller": "p1", "card_types": ["Creature"]},
            {"object_id": "c2", "controller": "p2", "card_types": ["Creature"]},
        ]
        res = resolve_battle_of_wolf_359(board, controller="p1")
        self.assertEqual(res["x_locked"], 2)
        self.assertEqual(res["power_delta"], -2)
        self.assertEqual(res["toughness_delta"], -2)
        self.assertEqual(res["affected_object_ids"], ["c1", "c2"])
        self.assertEqual(res["duration"], "until_end_of_turn")


if __name__ == "__main__":
    unittest.main()
