from __future__ import annotations
import scenario_protocol_fixture as scenario

import json
from pathlib import Path
import unittest

from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.compiler.p2_face_registry import discover_p2_face_handlers
from capability_registry_support import registry_without_cap, build_wired_capability_registry
from runtime_assertion_support import assert_rejected_action_preserves_state_hash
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
VOX_CAPS = (
    VOX_CAPABILITY,
    'casting.cost.next_eligible_spell_reduction',
    'casting.cost.undaunted',
    'casting.cost.self_public_reduction',
    'trigger.subscription.fixed_multi_event',
    'trigger.event.normalized_zone_change',
    'trigger.event.normalized_public_action',
    'trigger.effect.fixed_event',
    'trigger.placement.apnap',
)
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
from p2_wire_compiler_assertions import (
    assert_wire_card_exact,
    assert_wire_card_missing_capability,
)
from common import resolve_pinned_card_db
from native_database_fixture import native_database_teardown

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
    return build_wired_capability_registry(
        _DEFAULT_REGISTRY_PATH,
        _WIRED_CAP_SPECS,
        official_rules=['603.2', '608.2c', '613.1f'],
        implementation_components=['quorune/compiler/p2_wire_specs/sa_01_14.json', 'quorune.rules.p2_sa_11'],
        summary_template='Dedicated sa-11 lowering for {card_name}.',
        inputs=['oracle text matching canonical sa-11 clause'],
        positive_tests=['test_p2_wire_sa_11_all_cards_exact_with_caps'],
        negative_tests=['test_p2_wire_sa_11_fail_closed_without_caps_or_none'],
        interaction_tests=['test_p2_wire_sa_11_preserves_exact_nodes_untouched'],
        multiplayer_tests=['test_p2_wire_sa_11_ruling_vox_and_world_at_war'],
        privacy_tests=['test_p2_wire_sa_11_farragut_and_unification_helpers'],
        replay_tests=['test_p2_wire_sa_11_all_cards_exact_with_caps'],
        dependency_fail_closed_rationale='Verified by explicit_capabilities_gate in p2_wire_specs/sa_01_14.json.',
    )


class P2WireSA11CompilerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(_PINNED_DB)
        cls.reg_with_caps = _registry_with_fragment_caps()

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def test_p2_wire_sa_11_handlers_discovered(self) -> None:
        handlers = discover_p2_face_handlers(refresh=True)
        claimed = {
            name
            for handler in handlers
            if handler.source.startswith("p2_wire_specs.sa_01_14:sa-11-")
            for name in handler.face_names
        }
        self.assertEqual(claimed, set(WIRED_CARDS) - {"U.S.S. Stargazer, Here and There", "U.S.S. Farragut, Bold Explorer", "Võx, Child of the Collective"})
        self.assertNotIn("U.S.S. Prometheus, Prototype", claimed)

    def test_p2_wire_sa_11_all_cards_exact_with_caps(self) -> None:
        for card_name in FAMILY_CARDS:
            with self.subTest(card=card_name):
                record = self.db.lookup(card_name)
                assert_wire_card_exact(
                    self, record, lambda: compile_oracle_card, lambda: generated_programs,
                )

    def test_p2_wire_sa_11_preserves_exact_nodes_untouched(self) -> None:
        paired = compile_oracle_card(
            self.db.lookup("Võx, Child of the Collective", fuzzy=False),
            capability_registry=load_default_capability_registry(), capability_profile="commander_review",
        )
        self.assertEqual("exact", paired.status, paired.material_residuals)
        grant, = paired.faces[0].nodes
        self.assertTrue(grant.lowerable)
        self.assertTrue(set(VOX_CAPS) <= set(grant.capability_dependencies))
        self.assertEqual(["permanent.enter", "step.begin"],
                         [entry["event"] for entry in grant.event_condition["event_subscriptions"]])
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
        self.assertEqual(farragut_nodes["front:n1"].template_id, "controlled-land-entry-hand-creature-haste-bottom-draw-v1")
        self.assertTrue(farragut_nodes["front:n1"].lowerable)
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
                if cap_id == VOX_CAPABILITY:
                    # The ordinary typed trigger uses mechanic blockers without a registry.
                    for registry, blocker in (
                        (None, "mechanic:next-eligible-spell-cost-reduction"),
                        (registry_without_cap(_DEFAULT_REGISTRY_PATH, cap_id), f"capability:missing:{cap_id}"),
                    ):
                        denied = compile_oracle_card(record, capability_registry=registry,
                                                     capability_profile="commander_review")
                        self.assertNotEqual("exact", denied.status)
                        self.assertIn(blocker, {b for r in denied.material_residuals for b in r.blockers})
                    continue
                assert_wire_card_missing_capability(
                    self, record, cap_id,
                    lambda: compile_oracle_card, lambda: (lambda missing_cap: registry_without_cap(_DEFAULT_REGISTRY_PATH, missing_cap)),
                )

    def test_farragut_binds_landfall_and_independent_station_siblings(self):
        from dataclasses import replace
        from capability_registry_support import registry_downgrading
        from unittest.mock import patch
        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.rules.hand_entry_followup import landfall_hand_entry_dependencies
        from quorune.rules.reanimation_followup import landfall_entry_dependencies

        card = self.db.lookup("U.S.S. Farragut, Bold Explorer", fuzzy=False)
        self.assertEqual("3b2e3deb-1f21-4311-b8a9-4153089ac5ff", card.oracle_id)
        registry = load_default_capability_registry()
        opts = {"capability_registry": registry, "capability_profile": "commander_review"}
        ir = compile_oracle_card(card, **opts)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        node = next(n for n in ir.faces[0].nodes if n.node_id == "front:n1")
        self.assertEqual(node.text, card.oracle_text[node.span.start:node.span.end])
        self.assertTrue(set(landfall_entry_dependencies()) <= set(node.capability_dependencies))
        programs = generated_programs(self.db, card, **opts)
        self.assertCountEqual(["trigger:front:n1", "ability:ab2", "static:front:n3",
                               "static:front:n3:station-symbol-scope"], [p.ability_id for p in programs])
        for program in programs:
            self.assertTrue(bind_semantic_program_runtime(
                program, capability_registry=registry, profile="commander_review",
            )["strict"])
        trigger, = (p for p in programs if p.event == "land.enter")
        self.assertTrue(landfall_hand_entry_dependencies(trigger))
        for key in ("zone.move.fixed_private_hand_choice", "trigger.delayed.fixed_object_action",
                    "trigger.reflexive.fixed_action_result", "counter.producer.station",
                    "combat.block.flying", "continuous.characteristics.station_symbols"):
            with self.subTest(withdrawn=key):
                # These shared suppliers have other consumers and aggregate references.
                # Withhold only this authority while keeping the dependency graph intact.
                self.assertEqual("trusted", registry.capability(key)["status"])
                other = registry_downgrading(
                    key, registry_path=_DEFAULT_REGISTRY_PATH, verified_fingerprint=registry.evidence_fingerprint,
                )
                self.assertEqual("implemented", other.capability(key)["status"])
                denied = compile_oracle_card(card, capability_registry=other, capability_profile="commander_review")
                self.assertNotEqual("exact", denied.status)

                affected = set()
                for sibling in programs:
                    declared = sibling.capability_dependencies
                    original = registry.closure(declared, profile="commander_review")
                    withdrawn = other.closure(declared, profile="commander_review")
                    self.assertEqual(original.reachable, withdrawn.reachable)
                    depends = key in original.reachable
                    if depends:
                        affected.add(sibling.ability_id)
                        self.assertIn(f"status:{key}:implemented", withdrawn.blockers)
                    # Rebind the same program body against the new registry fingerprint.
                    # A stale closure would reject even an unrelated station sibling.
                    rebound = bind_semantic_program_runtime(
                        replace(sibling, capability_closure=withdrawn.to_dict() if declared else None),
                        capability_registry=other, profile="commander_review",
                    )
                    self.assertNotIn("capability:closure_binding_mismatch", rebound["blockers"])
                    self.assertEqual(not depends, rebound["strict"], (sibling.ability_id, rebound["blockers"]))
                    if depends:
                        self.assertIn("capability:closure_untrusted", rebound["blockers"])
                self.assertTrue(affected)
                self.assertLess(len(affected), len(programs))
                self.assertEqual(key in landfall_entry_dependencies(), trigger.ability_id in affected)
        self.assertEqual("exact", compile_oracle_card(card, **opts).status)
        with patch("quorune.compiler.hand_entry_templates.landfall_hand_entry_node", return_value=None):
            self.assertNotEqual("exact", compile_oracle_card(card, **opts).status)
        for text, replacement in (("a creature card", "an artifact card"), ("the next", "your next"),
                                  ("bottom", "top"), ("gains haste.", "gains haste until end of turn."),
                                  ("When you do", "If you do")):
            with self.subTest(replacement=replacement):
                mutated = replace(card, oracle_text=card.oracle_text.replace(text, replacement))
                self.assertNotEqual("exact", compile_oracle_card(mutated, **opts).status)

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

    tearDownClass = native_database_teardown(temporary_attribute=None)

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
        scenario.prepare_checkpoint(self, game, first, mana={"C": 3, "R": 2})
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

        game = self.session(70302181)
        spell = self.add(game.engine, "World at War", zone="hand", ref="rebound")
        scenario.prepare_checkpoint(self, game, mana={"C": 3, "R": 2})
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
        assert_rejected_action_preserves_state_hash(self, game, "pilot:B", command)
        game = self.replay(game, load=True)
        result = scenario.accepted_action(self, game.act, "pilot:A", command)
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
