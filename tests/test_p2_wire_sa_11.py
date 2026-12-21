from __future__ import annotations
from quorune.rules.capabilities import read_capability_registry_document

import json
from pathlib import Path
import unittest

from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.compiler.p2_face_registry import discover_p2_face_handlers
# Inlined from declarative spec p2_wire_specs/sa_01_14.json
UNIFICATION_CH1_CAPABILITY = 'saga.chapter.target_owner_draws_two_then_shuffles_into_library'
UNIFICATION_CH1_CAPS = ('counter.producer.saga_lore', 'saga.chapter.target_owner_draws_two_then_shuffles_into_library', 'trigger.event.normalized_public_action', 'trigger.placement.apnap')
UNIFICATION_CH2_CAPABILITY = 'saga.chapter.optional_put_spacecraft_from_hand_or_graveyard'
UNIFICATION_CH2_CAPS = ('counter.producer.saga_lore', 'saga.chapter.optional_put_spacecraft_from_hand_or_graveyard', 'trigger.event.normalized_public_action', 'trigger.placement.apnap', 'zone.reanimate.fixed_target_set')
USS_FARRAGUT_CAPABILITY = 'trigger.landfall.optional_hand_creature_haste_delayed_bottom_draw'
USS_FARRAGUT_CAPS = ('combat.attack.haste', 'library.move.bottom_committed_creature_result', 'trigger.event.normalized_public_action', 'trigger.landfall.optional_hand_creature_haste_delayed_bottom_draw', 'trigger.placement.apnap')
USS_STARGAZER_CAPABILITY = 'trigger.attack.create_tapped_attacking_spacecraft_illusion_exile_eoc'
USS_STARGAZER_CAPS = ('token.creation.fixed_definition', 'trigger.attack.create_tapped_attacking_legendary_token_exile_eoc', 'trigger.attack.create_tapped_attacking_spacecraft_illusion_exile_eoc', 'trigger.event.normalized_public_action', 'trigger.placement.apnap')
VOX_CAPABILITY = 'trigger.etb_or_main.grant_undaunted_next_artifact_creature_and_spacecraft'
VOX_CAPS = ('casting.cost.undaunted', 'trigger.etb_or_main.grant_undaunted_next_artifact_creature_and_spacecraft', 'trigger.event.normalized_public_action', 'trigger.placement.apnap')
WORLD_AT_WAR_CAPABILITY = 'spell.extra_combat_and_main_after_second_main_delayed_untap_attackers'
WORLD_AT_WAR_CAPS = ('spell.extra_combat_and_main_after_second_main_delayed_untap_attackers', 'trigger.event.normalized_public_action', 'trigger.placement.apnap', 'turn.phase.extra_combat_and_main_after_main')
from quorune.oracle_ir import compile_oracle_card, generated_programs
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.p2_sa_11 import (
    BASE_TURN_PHASES,
    FAMILY_CARDS,
    WIRED_CARDS,
    VoxUndauntedGrant,
    apply_vox_undaunted_to_spell,
    insert_world_at_war_phases,
    landfall_triggers_on_event,
    resolve_unification_chapter_1,
    resolve_unification_chapter_2,
    resolve_uss_farragut_delayed_end_step,
    resolve_uss_farragut_landfall,
    resolve_uss_stargazer_attack_trigger,
    resolve_uss_stargazer_end_of_combat,
    resolve_world_at_war_combat_begin_untap,
    vox_triggers_on_event,
)
from common import resolve_pinned_card_db

_PINNED_DB = resolve_pinned_card_db()
_DEFAULT_REGISTRY_PATH = (
    Path(__file__).resolve().parent.parent / "quorune" / "rules" / "capability-registry.json"
)
_FRAGMENT_PATH = (Path(__file__).resolve().parent / "fixtures" / "cap-fragments" / "P2_wire_sa_11_capabilities.json")

_WIRED_CAP_SPECS: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    (
        "U.S.S. Farragut, Bold Explorer",
        USS_FARRAGUT_CAPABILITY,
        tuple(c for c in USS_FARRAGUT_CAPS if c != USS_FARRAGUT_CAPABILITY),
    ),
    (
        "U.S.S. Stargazer, Here and There",
        USS_STARGAZER_CAPABILITY,
        tuple(c for c in USS_STARGAZER_CAPS if c != USS_STARGAZER_CAPABILITY),
    ),
    (
        "Unification",
        UNIFICATION_CH1_CAPABILITY,
        tuple(c for c in UNIFICATION_CH1_CAPS if c != UNIFICATION_CH1_CAPABILITY),
    ),
    (
        "Unification",
        UNIFICATION_CH2_CAPABILITY,
        tuple(c for c in UNIFICATION_CH2_CAPS if c != UNIFICATION_CH2_CAPABILITY),
    ),
    (
        "Võx, Child of the Collective",
        VOX_CAPABILITY,
        tuple(c for c in VOX_CAPS if c != VOX_CAPABILITY),
    ),
    (
        "World at War",
        WORLD_AT_WAR_CAPABILITY,
        tuple(c for c in WORLD_AT_WAR_CAPS if c != WORLD_AT_WAR_CAPABILITY),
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
                "official_rules": ["603.2", "608.2c", "613.1f"],
                "supported_profiles": ["traditional", "commander_duel", "commander_review"],
                "dependencies": list(deps),
                "implementation_components": [
                    "quorune/compiler/p2_wire_specs/sa_01_14.json",
                    "quorune.rules.p2_sa_11",
                ],
                "applicability": {
                    "summary": f"Dedicated sa-11 lowering for {card_name}.",
                    "inputs": ["oracle text matching canonical sa-11 clause"],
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
                "positive_tests": ["test_p2_wire_sa_11_all_cards_exact_with_caps"],
                "negative_tests": ["test_p2_wire_sa_11_fail_closed_without_caps_or_none"],
                "interaction_tests": ["test_p2_wire_sa_11_preserves_exact_nodes_untouched"],
                "multiplayer_tests": ["test_p2_wire_sa_11_ruling_vox_and_world_at_war"],
                "privacy_tests": ["test_p2_wire_sa_11_farragut_and_unification_helpers"],
                "replay_tests": ["test_p2_wire_sa_11_all_cards_exact_with_caps"],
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


class P2WireSA11CompilerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(_PINNED_DB)
        cls.reg_with_caps = _registry_with_fragment_caps()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.db.close()

    def test_p2_wire_sa_11_handlers_discovered(self) -> None:
        handlers = discover_p2_face_handlers(refresh=True)
        claimed = {
            name
            for handler in handlers
            if handler.source.startswith("p2_wire_specs.sa_01_14:sa-11-")
            for name in handler.face_names
        }
        self.assertEqual(claimed, set(WIRED_CARDS) - {"U.S.S. Stargazer, Here and There"})
        self.assertNotIn("U.S.S. Prometheus, Prototype", claimed)

    def test_p2_wire_sa_11_all_cards_exact_with_caps(self) -> None:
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
                    self.assertTrue(prog.oracle_id)
                for face in ir.faces:
                    for node in face.nodes:
                        self.assertTrue(node.exact)
                        self.assertEqual(
                            node.capability_dependencies,
                            tuple(sorted(node.capability_dependencies)),
                        )

    def test_p2_wire_sa_11_preserves_exact_nodes_untouched(self) -> None:
        prom_ir = compile_oracle_card(
            self.db.lookup("U.S.S. Prometheus, Prototype"),
            capability_registry=load_default_capability_registry(),
            capability_profile="commander_review",
        )
        self.assertEqual(prom_ir.status, "exact")
        prom_nodes = {n.node_id: n for n in prom_ir.faces[0].nodes}
        self.assertEqual(
            prom_nodes["front:n3"].template_id,
            "fixed-typed-effect-source-combat-damage-other-opponents-v1",
        )

        farragut_ir = compile_oracle_card(
            self.db.lookup("U.S.S. Farragut, Bold Explorer"),
            capability_registry=self.reg_with_caps,
            capability_profile="commander_review",
        )
        farragut_nodes = {n.node_id: n for n in farragut_ir.faces[0].nodes}
        self.assertEqual(farragut_nodes["front:n1"].template_id, "p2-sa-11-uss-farragut-landfall-v1")
        self.assertFalse(farragut_nodes["front:n1"].lowerable)
        self.assertEqual(farragut_nodes["front:n2"].template_id, "ordinary-station-activation-v1")
        self.assertEqual(farragut_nodes["front:n3"].template_id, "printed-keyword-list-v1")
        self.assertEqual(farragut_nodes["front:station-symbol-scope"].template_id, "station-symbol-scopes-v1")

        stargazer_ir = compile_oracle_card(
            self.db.lookup("U.S.S. Stargazer, Here and There"),
            capability_registry=self.reg_with_caps,
            capability_profile="commander_review",
        )
        stargazer_nodes = {n.node_id: n for n in stargazer_ir.faces[0].nodes}
        self.assertEqual(stargazer_nodes["front:n1"].template_id, "ordinary-station-activation-v1")
        self.assertEqual(stargazer_nodes["front:n2"].template_id, "printed-keyword-list-v1")
        self.assertEqual(stargazer_nodes["front:station-symbol-scope"].template_id, "station-symbol-scopes-v1")
        self.assertEqual(stargazer_nodes["front:n3"].template_id, "station-attack-fixed-token-cleanup-v1")
        self.assertTrue(stargazer_nodes["front:n3"].lowerable)

        unif_ir = compile_oracle_card(
            self.db.lookup("Unification"),
            capability_registry=self.reg_with_caps,
            capability_profile="commander_review",
        )
        unif_nodes = {n.node_id: n for n in unif_ir.faces[0].nodes}
        self.assertEqual(unif_nodes["front:n1"].template_id, "p2-sa-11-unification-ch1-v1")
        self.assertTrue(unif_nodes["front:n1"].lowerable)
        self.assertEqual(unif_nodes["front:n2"].template_id, "p2-sa-11-unification-ch2-v1")
        self.assertTrue(unif_nodes["front:n2"].lowerable)
        self.assertEqual(unif_nodes["front:n3"].template_id, "ordinary-saga-chapter-3-v1")
        self.assertTrue(unif_nodes["front:n3"].lowerable)

        waw_ir = compile_oracle_card(
            self.db.lookup("World at War"),
            capability_registry=self.reg_with_caps,
            capability_profile="commander_review",
        )
        waw_nodes = {n.node_id: n for n in waw_ir.faces[0].nodes}
        self.assertEqual(waw_nodes["front:n1"].template_id, "p2-sa-11-world-at-war-v1")
        self.assertTrue(waw_nodes["front:n1"].lowerable)
        self.assertEqual(waw_nodes["front:n2"].template_id, "fixed-public-cast-lifecycle-v1")
        self.assertTrue(waw_nodes["front:n2"].lowerable)

    def test_p2_wire_sa_11_fail_closed_without_caps_or_none(self) -> None:
        for card_name, cap_id, _deps in _WIRED_CAP_SPECS:
            with self.subTest(card=card_name, cap=cap_id):
                record = self.db.lookup(card_name)
                ir_missing = compile_oracle_card(
                    record,
                    capability_registry=_registry_without_cap(cap_id),
                    capability_profile="commander_review",
                )
                self.assertNotEqual(ir_missing.status, "exact")
                blockers_missing = {
                    b for res in ir_missing.material_residuals for b in res.blockers
                }
                self.assertIn(f"capability:missing:{cap_id}", blockers_missing)

                ir_none = compile_oracle_card(
                    record,
                    capability_registry=None,
                    capability_profile="commander_review",
                )
                self.assertNotEqual(ir_none.status, "exact")
                blockers_none = {
                    b for res in ir_none.material_residuals for b in res.blockers
                }
                self.assertIn(f"capability:{cap_id}", blockers_none)

    def test_p2_wire_sa_11_fragment_matches_schema(self) -> None:
        frag = json.loads(_FRAGMENT_PATH.read_text(encoding="utf-8"))
        self.assertEqual(frag["status"], "ready-to-wire")
        frag_ids = {cap["id"] for cap in frag["capabilities"]}
        expected_ids = {cap_id for _card, cap_id, _deps in _WIRED_CAP_SPECS}
        self.assertEqual(frag_ids, expected_ids)
        for cap in frag["capabilities"]:
            self.assertEqual(cap["status"], "ready-to-wire")
            self.assertEqual(cap["blockers"], [])
            self.assertTrue(cap["tests"])


class RegisteredSecondMainCombatTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from quorune.deck import DeckDefinition, DeckEntry

        cls.db = CardDatabase(_PINNED_DB)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Second main", [
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 30),
        ], ["Isamaru, Hound of Konda"])

    @classmethod
    def tearDownClass(cls):
        cls.db.close()

    def test_world_at_war_stacks_after_second_main_only(self):
        from quorune.deck import DeckDefinition, DeckEntry
        from quorune.preflight import semantic_preflight

        name = "World at War"
        row, = semantic_preflight(self.db, DeckDefinition("Combat", [DeckEntry(name)], []))["cards"]
        self.assertEqual("fully_playable", row["status"], row)
        self.assertTrue(row["card_program_strict_capability_ready"])
        game = self.session(70302180)
        first, second, late = [self.add(game.engine, name, ref=f"war-{i}", zone="hand") for i in range(3)]
        bear = self.add(game.engine, "Grizzly Bears", ref="attacking")
        bear.acquired_control_turn_count = -1
        idle = self.add(game.engine, "Grizzly Bears", ref="idle")
        idle.tapped = True
        for i in range(10):
            self.add(game.engine, "Mountain", ref=f"land-{i}")
        self.assert_closed(game, first)
        self.prepare(game, mana={"C": 3, "R": 2})
        self.checkpoint(game)
        self.cast(game, "A", first)
        first_grant = game.state.stack[-1].ref
        self.assertIsNone(self.resolve(game))
        self.assertEqual("exile", first.zone)
        self.until(game, lambda g: g.state.step == "beginning_combat")
        self.assertFalse(game.state.stack)
        self.attack(game, [(bear, "B")])
        self.until(game, lambda g: g.state.phase == "postcombat_main")
        self.cast(game, "A", second)
        second_grant = game.state.stack[-1].ref
        self.assertIsNone(self.resolve(game))
        self.assertTrue(game.state.cards[bear.object_id].tapped)
        for index, grant in enumerate((second_grant, first_grant)):
            self.until(game, lambda g: g.state.step == "beginning_combat")
            self.assertEqual(grant, game.state.main_phase_combat_schedule.combat_grant)
            self.assertEqual(1, len(game.state.stack))
            self.assertTrue(game.state.cards[bear.object_id].tapped)
            game = self.replay(game, load=True)
            self.assertIsNone(self.resolve(game))
            self.assertFalse(game.state.cards[bear.object_id].tapped)
            self.assertTrue(game.state.cards[idle.object_id].tapped)
            self.attack(game, [(bear, "B")] if not index else [])
            self.until(game, lambda g: g.state.phase == "postcombat_main")
            if not index:
                self.cast(game, "A", late)
                self.assertIsNone(self.resolve(game))
                self.assertEqual("exile", game.state.cards[late.object_id].zone)
        self.until(game, lambda g: g.state.step in {"beginning_combat", "end_step"})
        self.assertEqual("end_step", game.state.step)
        self.assertEqual(36, game.state.players["B"].life)
        self.replay(game, load=True)

    def test_world_at_war_rebound_cast_on_upkeep_does_not_rebound_again(self):
        from quorune.record import authoritative_state_hash

        game = self.session(70302181)
        spell = self.add(game.engine, "World at War", zone="hand", ref="rebound")
        self.prepare(game, mana={"C": 3, "R": 2})
        self.checkpoint(game)
        self.cast(game, "A", spell)
        self.assertIsNone(self.resolve(game))
        first_turn = game.state.turn_sequence
        from test_qualified_public_history import QualifiedPublicHistoryNativeTests

        QualifiedPublicHistoryNativeTests.until(
            self, game, lambda g: g.state.turn_sequence > first_turn and g.state.active_player == "A"
            and g.state.step == "upkeep" and bool(g.state.stack),
        )
        self.assertEqual("selection.exile_cast", self.resolve(game).kind)
        command = {"action_id": "cast", "choice": "cast"}
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:B", command).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        game = self.replay(game, load=True)
        result = game.act("pilot:A", command)
        self.assertTrue(result.ok, result.summary)
        self.assertEqual("exile", game.state.stack[-1].context["cast_origin"])
        self.assertIsNone(self.resolve(game))
        self.assertEqual("graveyard", game.state.cards[spell.object_id].zone)
        self.until(game, lambda g: g.state.phase == "postcombat_main")
        self.until(game, lambda g: g.state.step in {"beginning_combat", "end_step"})
        self.assertEqual("beginning_combat", game.state.step)
        self.assertEqual(1, len(game.state.stack))
        self.replay(game, load=True)


class P2WireSA11RulingsTests(unittest.TestCase):
    def test_p2_wire_sa_11_farragut_and_unification_helpers(self) -> None:
        self.assertTrue(landfall_triggers_on_event("land.enter", controller="p1", land_controller="p1"))
        self.assertFalse(landfall_triggers_on_event("land.enter", controller="p1", land_controller="p2"))
        self.assertFalse(landfall_triggers_on_event("permanent.becomes_land", controller="p1", land_controller="p1"))

        hand = [
            {"object_id": "c1", "owner": "p1", "type_line": "Creature — Human"},
            {"object_id": "s1", "owner": "p1", "type_line": "Instant"},
        ]
        res = resolve_uss_farragut_landfall(hand, controller="p1", chosen_card_id="c1", incarnation_id="inc-1")
        self.assertEqual(res.put_onto_battlefield_id, "c1")
        self.assertTrue(res.granted_haste)
        self.assertEqual(res.delayed_end_step_incarnation_id, "inc-1")

        # Reflexive draw fires only when matching incarnation is put on bottom.
        end_hit = resolve_uss_farragut_delayed_end_step(
            [{"object_id": "c1", "incarnation_id": "inc-1"}],
            incarnation_id="inc-1",
        )
        self.assertEqual(end_hit.moved_to_bottom_id, "c1")
        self.assertEqual(end_hit.reflexive_draw_count, 1)
        end_miss = resolve_uss_farragut_delayed_end_step(
            [{"object_id": "c1", "incarnation_id": "inc-2"}],
            incarnation_id="inc-1",
        )
        self.assertIsNone(end_miss.moved_to_bottom_id)
        self.assertEqual(end_miss.reflexive_draw_count, 0)

        # Unification chapter I ruling: no target -> no one draws cards.
        ch1_none = resolve_unification_chapter_1(
            [{"object_id": "c1", "owner": "p2", "type_line": "Creature — Elf"}],
            target_id=None,
        )
        self.assertEqual(ch1_none.cards_drawn, 0)
        self.assertIsNone(ch1_none.shuffled_creature_id)

        ch1_hit = resolve_unification_chapter_1(
            [{"object_id": "c1", "owner": "p2", "type_line": "Creature — Elf"}],
            target_id="c1",
        )
        self.assertEqual(ch1_hit.owner, "p2")
        self.assertEqual(ch1_hit.cards_drawn, 2)
        self.assertEqual(ch1_hit.shuffled_creature_id, "c1")

        ch2 = resolve_unification_chapter_2(
            hand=[],
            graveyard=[{"object_id": "sc1", "owner": "p1", "type_line": "Legendary Artifact — Spacecraft"}],
            controller="p1",
            chosen_card_id="sc1",
            source_zone="graveyard",
        )
        self.assertEqual(ch2.put_onto_battlefield_id, "sc1")
        self.assertEqual(ch2.source_zone, "graveyard")

    def test_p2_wire_sa_11_stargazer_token_and_eoc_exile(self) -> None:
        tok = resolve_uss_stargazer_attack_trigger(controller="p1", defender="p2", token_id="tok-1")
        self.assertEqual((tok.power, tok.toughness), (4, 3))
        self.assertEqual(tok.colors, ())
        self.assertEqual(tok.subtypes, ("spacecraft", "illusion"))
        self.assertIn("flying", tok.keywords)
        self.assertTrue(tok.tapped)
        self.assertTrue(tok.attacking)
        self.assertTrue(tok.exile_at_end_of_combat)
        self.assertEqual(
            resolve_uss_stargazer_end_of_combat([{"object_id": "tok-1"}], token_id="tok-1"),
            "tok-1",
        )
        self.assertIsNone(resolve_uss_stargazer_end_of_combat([], token_id="tok-1"))

    def test_p2_wire_sa_11_ruling_vox_and_world_at_war(self) -> None:
        self.assertTrue(vox_triggers_on_event("permanent.enter", controller="p1", active_player="p2"))
        self.assertTrue(vox_triggers_on_event("phase.main.begin", controller="p1", active_player="p1", main_phase_number=1))
        self.assertFalse(vox_triggers_on_event("phase.main.begin", controller="p1", active_player="p1", main_phase_number=2))

        grant = VoxUndauntedGrant()
        art_cost = apply_vox_undaunted_to_spell(
            grant,
            {"type_line": "Artifact Creature — Construct"},
            opponent_count=3,
            base_generic_cost=5,
            mana_value=5,
            cost_increases=1,
        )
        self.assertTrue(art_cost.undaunted_applied)
        self.assertEqual(art_cost.total_generic_cost, 3)
        self.assertEqual(art_cost.mana_value, 5)
        self.assertFalse(art_cost.remaining_grant.artifact_creature_available)
        self.assertTrue(art_cost.remaining_grant.spacecraft_available)

        # World at War: cumulative insertion before first postcombat main ends, no-op after.
        first = insert_world_at_war_phases(BASE_TURN_PHASES, current_phase_index=1)
        self.assertTrue(first.inserted)
        self.assertEqual(
            first.phases,
            ("beginning", "precombat_main", "combat", "postcombat_main", "extra_combat", "extra_main", "ending"),
        )
        second = insert_world_at_war_phases(first.phases, current_phase_index=3)
        self.assertTrue(second.inserted)
        self.assertEqual(second.phases.count("extra_combat"), 2)
        too_late = insert_world_at_war_phases(first.phases, current_phase_index=5)
        self.assertFalse(too_late.inserted)
        self.assertEqual(too_late.phases, first.phases)

        untapped = resolve_world_at_war_combat_begin_untap(
            [
                {"object_id": "a1", "controller": "p1"},
                {"object_id": "a2", "controller": "p2"},
                {"object_id": "b1", "controller": "p1"},
            ],
            attacked_this_turn_ids={"a1", "a2"},
        )
        self.assertEqual(untapped, ("a1", "a2"))


if __name__ == "__main__":
    unittest.main()
