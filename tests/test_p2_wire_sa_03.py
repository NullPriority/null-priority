from __future__ import annotations
import scenario_protocol_fixture as scenario

import json
from dataclasses import replace
from pathlib import Path
import unittest
from inherited_composition_fixture import InheritedNativeFixture

from quorune.carddb import CardDatabase
from quorune.compiler.p2_face_registry import discover_p2_face_handlers
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.shared_type_library import land_count_reveal_program_dependencies
from quorune.rules.shared_type_library_model import (
    LAND_COUNT_TRIGGER_CAPABILITY as COMMANDER_SPOCK_CAPABILITY,
    LAND_COUNT_RESULT_CAPABILITY,
)
from capability_registry_support import registry_without_cap, build_wired_capability_registry
# Inlined from declarative spec p2_wire_specs/sa_01_14.json
COMMAND_CHAIR_CAPABILITY = 'mana.activated.any_color_greatest_commander_mv'
COMMAND_CHAIR_CAPS = ('mana.activated.any_color_greatest_commander_mv', 'mana.activated.fixed_output')
CONCERTED_EFFORT_CAPABILITY = 'trigger.upkeep.share_keywords_until_eot'
CONCERTED_EFFORT_CAPS = ('combat.block.landwalk.basic_type', 'continuous.ability.fixed_query_keyword_grant', 'trigger.placement.apnap', 'trigger.upkeep.share_keywords_until_eot')
CONQUEST_MISSION_CAPABILITY = 'trigger.nontoken_artifact_etb.quest_counter_borg_tokens'
CONQUEST_MISSION_CAPS = ('token.creation.fixed_definition', 'trigger.event.normalized_zone_change', 'trigger.nontoken_artifact_etb.quest_counter_borg_tokens', 'trigger.placement.apnap')
ENSIGN_HARRY_KIM_CAPABILITY = 'trigger.other_creature_etb.intervening_if_greater_power_counter'
ENSIGN_HARRY_KIM_CAPS = ('trigger.event.normalized_zone_change', 'trigger.other_creature_etb.intervening_if_greater_power_counter', 'trigger.placement.apnap')
from quorune.oracle_ir import compile_oracle_card, generated_programs
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.p2_sa_03 import (
    ALREADY_EXACT_CARDS,
    BORG_TOKEN_SPEC,
    RESIDUAL_CARDS,
    command_chair_x_value,
    count_differently_named_lands,
    effective_mana_value_x_zero,
    is_concerted_effort_keyword,
    resolve_command_chair_mana,
    resolve_commander_spock_trigger,
    resolve_concerted_effort_upkeep,
    resolve_conquest_mission_trigger,
    resolve_ensign_kim_trigger,
    should_trigger_ensign_kim,
)
from common import resolve_pinned_card_db
from native_database_fixture import native_database_teardown

_PINNED_DB = resolve_pinned_card_db()
_DEFAULT_REGISTRY_PATH = (
    Path(__file__).resolve().parent.parent / "quorune" / "rules" / "capability-registry.json"
)

_WIRED_CAP_SPECS: tuple[tuple[str, str, tuple[str, ...], tuple[str, ...]], ...] = (
    (
        "Command Chair",
        COMMAND_CHAIR_CAPABILITY,
        tuple(c for c in COMMAND_CHAIR_CAPS if c != COMMAND_CHAIR_CAPABILITY),
        ("106.1a", "106.4", "605.1a", "605.3", "903.3"),
    ),
    (
        "Commander Spock",
        COMMANDER_SPOCK_CAPABILITY,
        (LAND_COUNT_RESULT_CAPABILITY, "trigger.subscription.fixed_multi_event", "trigger.effect.fixed_event",
         "trigger.event.normalized_public_action", "trigger.event.normalized_zone_change", "trigger.placement.apnap"),
        ("107.3b", "118.9", "118.9d", "201.2", "202.3e", "603.2"),
    ),
    (
        "Concerted Effort",
        CONCERTED_EFFORT_CAPABILITY,
        tuple(c for c in CONCERTED_EFFORT_CAPS if c != CONCERTED_EFFORT_CAPABILITY),
        ("503.1", "603.2", "611.2c", "613.1f", "702.14", "702.16", "702.36"),
    ),
    (
        "Conquest Mission",
        CONQUEST_MISSION_CAPABILITY,
        tuple(c for c in CONQUEST_MISSION_CAPS if c != CONQUEST_MISSION_CAPABILITY),
        ("111.1", "122.1a", "603.2", "608.2h"),
    ),
    (
        "Ensign Harry Kim, Operations",
        ENSIGN_HARRY_KIM_CAPABILITY,
        tuple(c for c in ENSIGN_HARRY_KIM_CAPS if c != ENSIGN_HARRY_KIM_CAPABILITY),
        ("122.1a", "603.4", "608.2b", "608.2h"),
    ),
)


def _registry_with_fragment_caps() -> CapabilityRegistry:
    return build_wired_capability_registry(
        _DEFAULT_REGISTRY_PATH,
        _WIRED_CAP_SPECS,
        implementation_components=['quorune/compiler/p2_wire_specs/sa_01_14.json', 'quorune.rules.p2_sa_03'],
        summary_template='Dedicated p2-sa-03 lowering for {card_name}.',
        inputs=['oracle text matching canonical p2-sa-03 clause'],
        positive_tests=['test_p2_wire_sa_03_all_cards_exact_with_caps'],
        negative_tests=['test_p2_wire_sa_03_fail_closed_without_caps_or_none'],
        interaction_tests=['test_p2_wire_sa_03_preserves_exact_nodes_untouched'],
        multiplayer_tests=['test_p2_wire_sa_03_ruling_concerted_effort_and_command_chair'],
        privacy_tests=['test_p2_wire_sa_03_ruling_commander_spock_and_curzon_dax'],
        replay_tests=['test_p2_wire_sa_03_all_cards_exact_with_caps'],
        dependency_fail_closed_rationale='Verified by explicit_capabilities_gate in p2_wire_specs/sa_01_14.json.',
    )


class TestP2WireSa03Compiler(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(_PINNED_DB)
        cls.reg_with_caps = _registry_with_fragment_caps()

    def test_p2_wire_sa_03_handlers_discovered_without_already_exact(self) -> None:
        handlers = discover_p2_face_handlers(refresh=True)
        claimed = {name for h in handlers if h.source.startswith("p2_wire_specs.sa_01_14:sa-03-") for name in h.face_names}
        self.assertEqual(claimed, set(RESIDUAL_CARDS) - {"Concerted Effort", "Commander Spock", "Conquest Mission"})
        for card_name in ALREADY_EXACT_CARDS:
            self.assertNotIn(card_name, claimed)

    def test_p2_wire_sa_03_all_cards_exact_with_caps(self) -> None:
        for card_name in (*RESIDUAL_CARDS, *ALREADY_EXACT_CARDS):
            card = self.db.lookup(card_name)
            ir = compile_oracle_card(
                card,
                capability_registry=self.reg_with_caps,
                capability_profile="commander_duel",
            )
            self.assertEqual(ir.status, "exact", f"{card_name} should compile exact, got {ir.status}")
            self.assertTrue(all(face.exact for face in ir.faces))
            self.assertTrue(all(not face.residuals for face in ir.faces))

    def test_p2_wire_sa_03_preserves_exact_nodes_untouched(self) -> None:
        chair = self.db.lookup("Command Chair")
        chair_ir = compile_oracle_card(
            chair,
            capability_registry=self.reg_with_caps,
            capability_profile="commander_duel",
        )
        chair_nodes = chair_ir.faces[0].nodes
        self.assertEqual(len(chair_nodes), 3)
        self.assertEqual(chair_nodes[0].template_id, "zone-entry-state-self-tapped-v1")
        self.assertTrue(chair_nodes[0].lowerable)
        self.assertEqual(chair_nodes[1].template_id, "activated-mana-fixed-output-v1")
        self.assertTrue(chair_nodes[1].lowerable)
        self.assertEqual(chair_nodes[2].template_id, "activated-mana-public-quantity-v1")
        self.assertTrue(chair_nodes[2].lowerable)
        self.assertIn(COMMAND_CHAIR_CAPABILITY, chair_nodes[2].capability_dependencies)

        kim = self.db.lookup("Ensign Harry Kim, Operations")
        kim_ir = compile_oracle_card(
            kim,
            capability_registry=self.reg_with_caps,
            capability_profile="commander_duel",
        )
        kim_nodes = kim_ir.faces[0].nodes
        self.assertEqual(len(kim_nodes), 2)
        self.assertEqual(kim_nodes[0].template_id, "p2-sa-03-ensign-harry-kim-intervening-if-v1")
        self.assertTrue(kim_nodes[0].lowerable)
        self.assertEqual(kim_nodes[1].template_id, "draw-controller-v1")
        self.assertTrue(kim_nodes[1].lowerable)

    def test_p2_wire_sa_03_fail_closed_without_caps_or_none(self) -> None:
        for card_name, cap_id, _deps, _rules in _WIRED_CAP_SPECS:
            card = self.db.lookup(card_name)

            ir_missing = compile_oracle_card(
                card,
                capability_registry=registry_without_cap(_DEFAULT_REGISTRY_PATH, cap_id),
                capability_profile="commander_duel",
            )
            blockers_missing = {
                b
                for face in ir_missing.faces
                for res in face.residuals
                for b in res.blockers
            }
            self.assertNotEqual(ir_missing.status, "exact")
            self.assertIn(f"capability:missing:{cap_id}", blockers_missing)

            ir_none = compile_oracle_card(
                card,
                capability_registry=None,
                capability_profile="commander_duel",
            )
            blockers_none = {
                b
                for face in ir_none.faces
                for res in face.residuals
                for b in res.blockers
            }
            self.assertNotEqual(ir_none.status, "exact")
            if cap_id in {CONCERTED_EFFORT_CAPABILITY, COMMANDER_SPOCK_CAPABILITY}:
                self.assertIn("mechanic:fixed-typed-event-effect-trigger", blockers_none)
                if cap_id == CONCERTED_EFFORT_CAPABILITY:
                    self.assertIn("mechanic:cr-611-continuous-effects", blockers_none)
            elif cap_id == CONQUEST_MISSION_CAPABILITY:
                self.assertIn("mechanic:fixed-typed-event-effect-trigger", blockers_none)
                self.assertIn("mechanic:source-counter-token-threshold", blockers_none)
            else:
                self.assertIn(f"capability:{cap_id}", blockers_none)

    def test_p2_wire_sa_03_generated_programs_smoke(self) -> None:
        expected_counts = {
            "Command Chair": 3,
            "Commander Spock": 1,
            "Concerted Effort": 1,
            "Conquest Mission": 1,
            "Curzon Dax, Bound by Blood": 2,
            "Ensign Harry Kim, Operations": 2,
        }
        for card_name, expected in expected_counts.items():
            card = self.db.lookup(card_name)
            programs = generated_programs(
                self.db,
                card,
                capability_registry=load_default_capability_registry() if card_name == "Commander Spock" else self.reg_with_caps,
                capability_profile="commander_duel",
            )
            self.assertEqual(len(programs), expected, card_name)
            if card_name == "Commander Spock":
                program, = programs
                required = set(land_count_reveal_program_dependencies(program))
                self.assertTrue(required <= set(program.capability_dependencies))
                self.assertTrue({
                    COMMANDER_SPOCK_CAPABILITY, LAND_COUNT_RESULT_CAPABILITY,
                    "trigger.subscription.fixed_multi_event", "quantity_expression.distinct_public_names",
                    "zone.entry.tapped_state", "zone.draw.library_to_hand",
                } <= required)
                self.assertNotIn("casting.permission.one_shot_exile_without_mana", program.capability_dependencies)
                self._assert_registered_revealed_top_guards(card)
                with self.assertRaises(ValueError):
                    land_count_reveal_program_dependencies(replace(program, event_condition=None))
                for original, changed in (
                    ("equal to or less than", "less than"), ("differently named lands", "lands"),
                    ("onto the battlefield tapped", "onto the battlefield"),
                    ("If that card is still on top of your library, draw a card.", "Draw a card."),
                ):
                    with self.subTest(changed=changed):
                        self.assertIn(original, card.oracle_text)
                        altered = replace(card, oracle_text=card.oracle_text.replace(original, changed))
                        denied = compile_oracle_card(altered, capability_registry=load_default_capability_registry(),
                                                     capability_profile="commander_review")
                        self.assertNotEqual("exact", denied.status)


    def _assert_registered_revealed_top_guards(self, card):
        from unittest.mock import patch
        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.rules import shared_type_library as owner, shared_type_library_model as model

        profile = "commander_review"
        registry = load_default_capability_registry()
        kwargs = {"capability_registry": registry, "capability_profile": profile}
        program, = generated_programs(self.db, card, trust_level="trusted", **kwargs)

        def bind(value):
            return bind_semantic_program_runtime(value, capability_registry=registry, profile=profile)

        baseline = bind(program)
        self.assertTrue(baseline["strict"], baseline["blockers"])
        required = {
            COMMANDER_SPOCK_CAPABILITY, LAND_COUNT_RESULT_CAPABILITY, "trigger.subscription.fixed_multi_event",
            "trigger.effect.fixed_event", "trigger.placement.apnap", "trigger.event.normalized_zone_change",
            "trigger.event.normalized_public_action", "library.select.fixed_controller",
            "quantity_expression.distinct_public_names", "target.revalidate_resolution",
            "zone.entry.tapped_state", "zone.change.destination_replacement", "zone.draw.library_to_hand",
        }
        self.assertTrue(required <= set(baseline["required_registered_capabilities"]))
        checked = set()
        for cap in sorted(required):
            remaining = sorted(set(program.capability_dependencies) - {cap})
            closure = registry.closure(remaining, profile=profile)
            self.assertTrue(closure.trusted, closure.blockers)
            denied = bind(replace(program, capability_dependencies=remaining, capability_closure=closure.to_dict()))
            self.assertFalse(denied["strict"], cap)
            self.assertEqual([f"capability:undeclared_runtime_dependency:{cap}"], denied["blockers"])
            checked.add(cap)
        self.assertEqual(required, checked)

        self.assertTrue(owner.is_closed_shared_type_library_program(program))
        with patch.object(owner, "land_count_reveal_program_dependencies", return_value=()) as omitted:
            self.assertFalse(owner.is_closed_shared_type_library_program(program))
            omitted.assert_called_once_with(program)
        self.assertTrue(owner.is_closed_shared_type_library_program(program))

        # Feed the unchanged original to the actual compiler with the distinct-land
        # producer replaced by the older creature-type result. No registry is edited.
        normal = compile_oracle_card(card, **kwargs)
        self.assertEqual("exact", normal.status)
        observed, = normal.faces[0].nodes
        self.assertEqual(3, observed.effects[0]["result"]["schema_version"])
        older = model.SharedTypeLibraryResult(
            ({"op": model.SHARED_TYPE_PLAY_OPERATION},), (model.SHARED_TYPE_PLAY_MECHANIC,), 2,
        )
        with patch.object(model, "revealed_land_count_result", return_value=older) as substituted:
            rejected = compile_oracle_card(card, **kwargs)
            self.assertGreater(substituted.call_count, 0)
            self.assertNotEqual("exact", rejected.status)
            self.assertTrue(rejected.material_residuals)
            changed, = rejected.faces[0].nodes
            self.assertEqual(2, changed.effects[0]["result"]["schema_version"])
        restored = compile_oracle_card(card, **kwargs)
        self.assertEqual("exact", restored.status)
        self.assertEqual(observed.effects, restored.faces[0].nodes[0].effects)
        self.assertEqual(baseline["fingerprint"], bind(program)["fingerprint"])


class TestP2WireSa03Rulings(unittest.TestCase):
    def test_p2_wire_sa_03_ruling_concerted_effort_and_command_chair(self) -> None:
        # Command Chair: considers ANY commander you control, including stolen opponent commanders.
        battlefield = [
            {"controller": "p1", "is_commander": True, "owner": "p1", "mana_value": 4},
            {"controller": "p1", "is_commander": True, "owner": "p2", "mana_value": 7},
            {"controller": "p1", "is_commander": False, "owner": "p1", "mana_value": 10},
            {"controller": "p2", "is_commander": True, "owner": "p2", "mana_value": 9},
        ]
        self.assertEqual(command_chair_x_value(battlefield, "p1"), 7)
        mana = resolve_command_chair_mana(battlefield, "p1", "u")
        self.assertEqual(mana.color, "U")
        self.assertEqual(mana.amount, 7)
        self.assertTrue(mana.is_mana_ability)
        self.assertFalse(mana.uses_stack)
        self.assertEqual(command_chair_x_value([], "p1"), 0)

        # Concerted Effort: 2005-10-01 example & persistence + 2HG single trigger per upkeep.
        creatures = [
            {"object_id": "c1", "keywords": ["flying", "protection from red"]},
            {"object_id": "c2", "keywords": ["islandwalk", "protection from green"]},
            {"object_id": "c3", "keywords": ["vigilance"]},
        ]
        result = resolve_concerted_effort_upkeep(creatures)
        expected_shared = (
            "flying",
            "islandwalk",
            "protection from green",
            "protection from red",
            "vigilance",
        )
        self.assertEqual(result.shared_keywords, expected_shared)
        for cid in ("c1", "c2", "c3"):
            self.assertEqual(result.granted_by_object_id[cid], expected_shared)
        self.assertTrue(result.persists_if_source_leaves)
        self.assertEqual(result.duration, "until_end_of_turn")
        self.assertEqual(result.triggers_per_upkeep, 1)
        self.assertFalse(is_concerted_effort_keyword("hexproof"))
        self.assertTrue(is_concerted_effort_keyword("nonbasic landwalk"))
        self.assertTrue(is_concerted_effort_keyword("protection from artifacts"))

    def test_p2_wire_sa_03_ruling_commander_spock_and_curzon_dax(self) -> None:
        # Differently named lands ruling: exact English name deduplication.
        lands = [
            {"controller": "p1", "type_line": "Basic Land — Island", "english_name": "Island"},
            {"controller": "p1", "type_line": "Basic Land — Island", "english_name": "Island"},
            {"controller": "p1", "type_line": "Land", "english_name": "Command Tower"},
            {"controller": "p2", "type_line": "Basic Land — Forest", "english_name": "Forest"},
        ]
        self.assertEqual(count_differently_named_lands(lands, "p1"), 2)

        # Free cast with X=0 ruling, ignoring type timing, while resolving, no alt cost, mandatory additional cost.
        x_spell = {
            "name": "March of Swirling Mist",
            "type_line": "Instant",
            "mana_value": 1,
            "has_x_in_cost": True,
        }
        cast_res = resolve_commander_spock_trigger(
            x_spell,
            lands,
            "p1",
            cast_choice=True,
            mandatory_additional_costs=("discard_card",),
            paid_additional_costs=("discard_card",),
        )
        self.assertEqual(cast_res.action, "cast_without_paying_mana_cost")
        self.assertEqual(cast_res.chosen_x, 0)
        self.assertTrue(cast_res.ignores_type_timing)
        self.assertTrue(cast_res.while_resolving)
        self.assertFalse(cast_res.drew_card)

        with self.assertRaises(ValueError):
            resolve_commander_spock_trigger(
                x_spell,
                lands,
                "p1",
                cast_choice=True,
                alternative_cost="overload",
            )
        with self.assertRaises(ValueError):
            resolve_commander_spock_trigger(
                x_spell,
                lands,
                "p1",
                cast_choice=True,
                mandatory_additional_costs=("sacrifice_creature",),
            )

        # Land card -> put onto battlefield tapped.
        land_card = {"name": "Plains", "type_line": "Basic Land — Plains", "mana_value": 0}
        land_res = resolve_commander_spock_trigger(land_card, lands, "p1", put_land_choice=True)
        self.assertEqual(land_res.action, "put_land_tapped")
        self.assertTrue(land_res.tapped)
        self.assertFalse(land_res.still_on_top)

        # Declined / ineligible -> still on top -> draw a card.
        expensive = {"name": "Apex Devastator", "type_line": "Creature", "mana_value": 10}
        draw_res = resolve_commander_spock_trigger(expensive, lands, "p1")
        self.assertEqual(draw_res.action, "draw_card")
        self.assertTrue(draw_res.still_on_top)
        self.assertTrue(draw_res.drew_card)

        # Curzon Dax ruling: X in mana cost in hand is 0 when evaluating mana value <= 3.
        self.assertEqual(effective_mana_value_x_zero({"mana_value": 2, "has_x_in_cost": True}), 2)

    def test_p2_wire_sa_03_ruling_conquest_mission_and_ensign_kim(self) -> None:
        # Conquest Mission: ignores tokens; adds counter on battlefield; creates 2 Borg at 6+.
        self.assertFalse(
            resolve_conquest_mission_trigger(
                {"type_line": "Artifact Creature", "is_token": True},
                current_quest_counters=5,
            ).triggered
        )
        on_bf = resolve_conquest_mission_trigger(
            {"type_line": "Artifact", "is_token": False},
            source_on_battlefield=True,
            current_quest_counters=5,
        )
        self.assertTrue(on_bf.triggered)
        self.assertTrue(on_bf.counter_added)
        self.assertEqual(on_bf.quest_counters, 6)
        self.assertEqual(on_bf.tokens_created, 2)
        self.assertEqual(on_bf.token_spec, BORG_TOKEN_SPEC)

        # LKI ruling: if Conquest Mission left the battlefield, cannot add a counter, uses LKI counters.
        off_bf = resolve_conquest_mission_trigger(
            {"type_line": "Artifact", "is_token": False},
            source_on_battlefield=False,
            lki_quest_counters=6,
        )
        self.assertTrue(off_bf.triggered)
        self.assertFalse(off_bf.counter_added)
        self.assertEqual(off_bf.quest_counters, 6)
        self.assertEqual(off_bf.tokens_created, 2)

        # Ensign Harry Kim: intervening-if doesn't trigger if power <= Ensign Kim's power.
        self.assertFalse(should_trigger_ensign_kim(2, 2))
        self.assertFalse(should_trigger_ensign_kim(3, 1, is_self=True))
        self.assertTrue(should_trigger_ensign_kim(3, 2))

        # Re-check fails on resolution if creature's power dropped or Kim's grew.
        fizzled = resolve_ensign_kim_trigger(
            initial_entering_power=3,
            initial_ensign_power=1,
            current_entering_power=2,
            current_ensign_power=2,
        )
        self.assertTrue(fizzled.triggered)
        self.assertFalse(fizzled.resolved)
        self.assertEqual(fizzled.counters_added, 0)

        # LKI ruling: entering creature left the battlefield while trigger was on the stack.
        lki_ok = resolve_ensign_kim_trigger(
            initial_entering_power=4,
            initial_ensign_power=1,
            entering_on_battlefield=False,
            lki_entering_power=4,
            current_ensign_power=2,
        )
        self.assertTrue(lki_ok.triggered)
        self.assertTrue(lki_ok.resolved)
        self.assertEqual(lki_ok.counters_added, 1)




class UpkeepShareTests(InheritedNativeFixture, unittest.TestCase):
    import test_qualified_public_history as _history
    until = _history.QualifiedPublicHistoryNativeTests.until

    @classmethod
    def setUpClass(cls):
        from quorune.deck import DeckDefinition, DeckEntry
        cls.db = CardDatabase(_PINNED_DB)
        cls.registry = load_default_capability_registry()
        leader = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("Upkeep share", [DeckEntry(leader, 1, "commander"),
                                  DeckEntry("Plains", 30)], [leader])

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def test_each_upkeep_locks_keywords_and_protection_until_cleanup(self):
        from quorune.ability_fragments import canonical_ability_fragments, protection_specs
        from quorune.deck import DeckDefinition, DeckEntry
        from quorune.preflight import semantic_preflight
        name = "Concerted Effort"
        row, = semantic_preflight(self.db, DeckDefinition(name, [DeckEntry(name)], []))["cards"]
        self.assertEqual(("fully_playable", "trusted", True),
                         (row["status"], row["trust_level"], row["source_hash_match"]))
        game = self.session(61124001)
        engine = game.engine
        source = self.add(engine, name, zone="hand", ref="sharing")
        recipient = self.add(engine, "Grizzly Bears", ref="receiver")
        foreign = self.add(engine, "Memnite", seat="B", ref="foreign")
        late = self.add(engine, "Memnite", zone="hand", ref="private-late")
        donors = [self.add(engine, card, ref="donor-" + str(i)) for i, card in enumerate((
            "White Knight", "Black Knight", "Serra Angel", "River Boa", "Severed Legion", "War Mammoth", "Fencing Ace",
        ))]
        scenario.prepare_checkpoint(self, game, source, mana={"W": 4})
        self.cast(game, "A", source)
        self.assertIsNone(self.resolve(game))
        self.until(game, lambda s: s.state.active_player == "B" and s.state.step == "upkeep"
                   and self.trigger_count(s, source) > 0)
        self.assertEqual(1, self.trigger_count(game, source))
        self.assertFalse(engine._combat_keywords(recipient))
        self.assertIsNone(self.resolve(game))
        expected = {"flying", "vigilance", "first strike", "double strike", "islandwalk", "fear", "trample"}
        self.assertTrue(expected <= set(engine._combat_keywords(recipient)), engine._combat_keywords(recipient))
        self.assertFalse(engine._combat_keywords(foreign))
        def qualities(card):
            data = engine._effective_card_data(card)
            return {spec.quality for spec in protection_specs(canonical_ability_fragments(data["ability_fragments"]))}
        self.assertEqual({"W", "B"}, qualities(recipient))
        self.assertNotIn(late.ref, json.dumps(game.packet("spectator", full=True)))
        self.replay(game)
        for card in (source, *donors):
            engine.move_card(card.object_id, "graveyard", reason="Donor departure")
        engine.move_card(late.object_id, "battlefield", reason="Late arrival")
        self.assertFalse(engine._combat_keywords(late))
        self.assertTrue(expected <= set(engine._combat_keywords(recipient)))
        self.assertEqual({"W", "B"}, qualities(recipient))
        engine._finish_cleanup()
        self.assertFalse(engine._combat_keywords(recipient))
        self.assertFalse(qualities(recipient))


if __name__ == "__main__":
    unittest.main()
