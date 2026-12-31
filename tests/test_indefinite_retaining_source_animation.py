"""Keep the animated enchantment's original types and its current zone duration."""

import scenario_protocol_fixture as scenario
import json
import unittest

from inherited_composition_fixture import InheritedNativeFixture, SelectedCatalogFixture
from native_database_fixture import bound_native_database_setup
from runtime_assertion_support import assert_rejected_action_preserves_state_hash


class IndefiniteRetainingSourceAnimationTests(InheritedNativeFixture, unittest.TestCase):
    setUpClass = bound_native_database_setup(
        filename="indefinite-retaining-source-animation.sqlite3",
        sources=(
            "bound-effect-program-cards.json",
            "indefinite-retaining-source-animation-cards.json",
        ),
        deck_name="Retaining source animation",
    )

    def test_shoopuf_retains_enchantment_and_landfall_until_it_changes_zones(self):
        game = self.session(60367740)
        source = self.add(game.engine, "Ride the Shoopuf")
        blink = self.add(game.engine, "Cloudshift", zone="hand")
        land = self.add(game.engine, "Generic Bound Plains", zone="hand", ref="landfall-play")
        self.assert_closed(game, source)
        self.assert_closed(game, blink)
        # Leave room for the two scenario cards through ordinary cleanup after playing the land.
        hand = game.state.players["A"].zones["hand"]
        spare = next(object_id for object_id in hand if object_id not in {land.object_id, blink.object_id})
        game.engine.move_card(spare, "library", log=False, semantic_events=False)
        scenario.prepare_checkpoint(self, game, mana={"C": 5, "G": 2})
        offered = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        activation, = (row for row in offered if row["id"].startswith(f"activate:{source.ref}:"))
        result = scenario.accepted_action(self, game.act, "pilot:A", {"action_id": activation["id"], "pay": "auto"})
        self.resolve_top(game)
        self.assertEqual(({"enchantment", "creature"}, {"beast"}),
                         game.engine._effective_type_parts(game.state.cards[source.object_id])[:2])
        self.assertEqual((7, 7), tuple(
            game.engine._numeric_stat(source.object_id, stat) for stat in ("power", "toughness")
        ))
        self.priority(game, "A")
        result = scenario.accepted_action(self, game.act, "pilot:A", {"action_id": f"play-land:{land.ref}"})
        self.target(game, "A", [source.ref])
        self.resolve_top(game)
        self.assertEqual(8, game.engine._numeric_stat(source.object_id, "power"))
        turn = game.state.turn_sequence
        self.until(game, lambda session: session.state.turn_sequence > turn
                   and session.state.pending_decision is not None
                   and session.state.pending_decision.kind == "priority")
        game = self.replay(game, load=True)
        current = game.state.cards[source.object_id]
        self.assertEqual(({"enchantment", "creature"}, {"beast"}), game.engine._effective_type_parts(current)[:2])
        prior_incarnation = current.logical_object_id
        self.cast_for(game, "A", blink, [current.ref])
        self.resolve_top(game)
        returned = game.state.cards[source.object_id]
        self.assertNotEqual(prior_incarnation, returned.logical_object_id)
        self.assertEqual({"enchantment"}, game.engine._effective_type_parts(returned)[0])
        self.assertFalse(returned.counters)
        self.replay(game, load=True)


class RetainingArtifactLandTests(SelectedCatalogFixture, unittest.TestCase):
    oracle_id = "f3658894-3d3d-4cd4-b0ac-c53e1d08747c"

    def setUp(self):
        self.use_selected_catalog()
        self.record = self.db.by_oracle_id(self.oracle_id)
        self.assertEqual("Stalking Stones", self.record.name)

    def test_indefinite_artifact_land_requires_a_retaining_source_and_closed_registration(self):
        from quorune.card_programs.binding import bind_card_program_runtime
        from quorune.card_programs.trust import FORMAT_INVENTORY_PINS, FORMAT_PROFILE_CAPABILITIES
        from quorune.compiler.fixed_resolution_characteristics import fixed_resolution_characteristics_effect_template
        from quorune.deck import DeckDefinition, DeckEntry
        from quorune.preflight import semantic_preflight
        from quorune.resolution_characteristic_model import (
            INDEFINITE_SOURCE_ANIMATION_CAPABILITY, fixed_resolution_characteristic_instruction,
        )
        from quorune.semantics import SemanticRegistry

        registry = SemanticRegistry()
        deck = DeckDefinition("Retained land", [DeckEntry(self.record.name)], [])
        report = semantic_preflight(self.db, deck, registry=registry, collect_source_diagnostics=True)
        row, = report["cards"]
        self.assertEqual(("fully_playable", "trusted", [], True),
                         (row["status"], row["trust_level"], row["unresolved"], row["source_hash_match"]))
        self.assertEqual(("exact", 0), (row["oracle_ir"]["status"], row["oracle_ir"]["material_residual_count"]))
        self.assertFalse(report["data_integrity_blockers"])
        self.assertTrue(report["card_rules_ready"], row)
        self.assertTrue(row["card_program_strict_capability_ready"])
        program = registry.card_program_for_oracle(self.oracle_id)
        self.assertEqual(row["card_program_fingerprint"], program.fingerprint)
        profile = "commander_review"
        binding = bind_card_program_runtime(program, capability_registry=self.registry, profile=profile)
        self.assertTrue(binding["strict_capability_ready"], binding["blockers"])
        self.assertEqual(binding, row["card_program_runtime_binding"])
        self.assertEqual((), FORMAT_PROFILE_CAPABILITIES[profile])
        self.assertNotIn(profile, FORMAT_INVENTORY_PINS)
        self.assertEqual(["format_profile:capability_inventory_incomplete:commander_review"],
                         report["strict_binding_blockers"])
        self.assertFalse(report["trusted_only_ready"])
        self.assert_requires_capability(self.oracle_id, INDEFINITE_SOURCE_ANIMATION_CAPABILITY)

        body = self.record.oracle_text.splitlines()[1].split(": ", 1)[1]
        context = dict(source_name="Witness", source_is_permanent=True, source_card_types=("land",))
        compiled = fixed_resolution_characteristics_effect_template(body, **context)
        _, (effect,), schema, _ = compiled
        self.assertIsNone(schema)
        spec, identity = fixed_resolution_characteristic_instruction(effect)
        self.assertEqual("$source.zone_object", identity)
        self.assertEqual(("Artifact", "Creature"), spec.settings.card_types)
        self.assertTrue(spec.settings.retain_types and spec.settings.retain_creature_subtypes)
        self.assertEqual(("Elemental",), spec.settings.creature_subtypes)
        malformed = spec.to_dict()
        malformed["settings"]["retain_creature_subtypes"] = False
        for altered in ({"card": "$target.0"}, {"characteristics": malformed}, {"duration": "end_of_turn"}):
            with self.assertRaises(ValueError):
                fixed_resolution_characteristic_instruction({**effect, **altered})
        for old, new in (("This land", "Target land"), ("still a land", "still an artifact"),
                         ("Elemental", "blue Elemental"), ("indefinitely", "until your next turn")):
            self.assertIsNone(fixed_resolution_characteristics_effect_template(body.replace(old, new), **context))

    def _actions(self, game):
        self.priority(game, "A")
        return {row["id"] for row in game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]}

    def _animate(self, game, source):
        action = f"activate:{source.ref}:ab2"
        self.assertIn(action, self._actions(game))
        command = {"action_id": action, "pay": "manual", "payment": {"C": 6}}
        assert_rejected_action_preserves_state_hash(self, game, "pilot:B", command)
        before = game.state.players["A"].mana_pool["C"]
        scenario.accepted_action(self, game.act, "pilot:A", command)
        self.assertEqual(before - 6, game.state.players["A"].mana_pool.get("C", 0))
        self.assertEqual(1, len(game.state.stack))

    def _assert_form(self, game, source, size):
        current = game.state.cards[source.object_id]
        self.assertEqual(({"land", "artifact", "creature"}, {"elemental"}),
                         game.engine._effective_type_parts(current)[:2])
        self.assertEqual((size, size), tuple(
            game.engine._numeric_stat(source.object_id, stat) for stat in ("power", "toughness")
        ))

    def test_new_land_animates_only_on_resolution_and_cannot_tap_or_attack_that_turn(self):
        game = self.session(6126101)
        game.state.config.semantic_policy = "trusted_only"
        source = self.add(game.engine, self.record.name, zone="hand", ref="land-play")
        other = self.add(game.engine, "Grizzly Bears", ref="existing-attacker")
        other.acquired_control_turn_count = -1
        hidden = self.add(game.engine, "Forest", seat="C", zone="hand", ref="private-land")
        scenario.prepare_checkpoint(self, game, source, mana={"C": 6})
        play = "play-land:" + source.ref
        self.assertIn(play, self._actions(game))
        scenario.accepted_action(self, game.act, "pilot:A", {"action_id": play})
        source = game.state.cards[source.object_id]
        mana = f"activate:{source.ref}:ab1"
        self.assertIn(mana, self._actions(game))
        self._animate(game, source)
        self.assertEqual({"land"}, game.engine._effective_type_parts(game.state.cards[source.object_id])[0])
        self.resolve_top(game)
        self._assert_form(game, source, 3)
        self.assertFalse(game.state.cards[source.object_id].tapped)
        self.assertNotIn(mana, self._actions(game))
        assert_rejected_action_preserves_state_hash(self, game, "pilot:A", {"action_id": mana})
        self.until(game, lambda s: s.state.pending_decision is not None
                   and s.state.pending_decision.kind == "combat.attackers")
        assert_rejected_action_preserves_state_hash(self, game, "pilot:A",
                                                    {"action_id": "attack", "attackers": {source.ref: "B"}})
        self.until(game, lambda s: s.state.active_player == "B" and s.state.step == "upkeep")
        game = self.replay(game, load=True)
        self._assert_form(game, source, 3)
        self.assertNotIn(hidden.ref, json.dumps(game.packet("pilot:A", full=True)))

    def test_prior_control_allows_an_immediate_attack_with_only_the_animated_land(self):
        game = self.session(6126103)
        game.state.config.semantic_policy = "trusted_only"
        source = self.add(game.engine, self.record.name)
        source.acquired_control_turn_count = -1
        other = self.add(game.engine, "Forest")
        scenario.prepare_checkpoint(self, game, source, mana={"C": 6})
        self._animate(game, source)
        self.resolve_top(game)
        self._assert_form(game, source, 3)
        self.assertEqual({"land"}, game.engine._effective_type_parts(game.state.cards[other.object_id])[0])
        self.attack(game, [(source, "B")])
        self.assertTrue(game.state.cards[source.object_id].tapped)
        self.until(game, lambda s: s.state.phase == "postcombat_main")
        self.assertEqual(37, game.state.players["B"].life)
        self.replay(game, load=True)

    def test_prior_control_allows_mana_and_reactivation_resets_base_but_keeps_counter(self):
        game = self.session(6126102)
        game.state.config.semantic_policy = "trusted_only"
        source = self.add(game.engine, self.record.name)
        source.acquired_control_turn_count = -1
        source.counters["+1/+1"] = 1
        original = source.logical_object_id
        diminish = self.add(game.engine, "Diminish", seat="B", zone="hand")
        blink = self.add(game.engine, "Cloudshift", zone="hand")
        game.state.players["B"].mana_pool["U"] = 1
        scenario.prepare_checkpoint(self, game, source, diminish, blink, mana={"C": 11, "W": 1})
        self._animate(game, source)
        self.resolve_top(game)
        self._assert_form(game, source, 4)
        mana = f"activate:{source.ref}:ab1"
        self.assertIn(mana, self._actions(game))
        scenario.accepted_action(self, game.act, "pilot:A", {"action_id": mana})
        self.assertTrue(game.state.cards[source.object_id].tapped)
        self.assertFalse(game.state.stack)
        self.assertEqual(6, game.state.players["A"].mana_pool["C"])
        self.cast_for(game, "B", diminish, [source.ref])
        self.resolve_top(game)
        self._assert_form(game, source, 2)
        self._animate(game, source)
        game = self.replay(game, load=True)
        self.resolve_top(game)
        self._assert_form(game, source, 4)
        self.assertTrue(game.state.cards[source.object_id].tapped)
        self.assertNotIn(f"activate:{source.ref}:ab2", self._actions(game))
        assert_rejected_action_preserves_state_hash(self, game, "pilot:A",
                                                    {"action_id": f"activate:{source.ref}:ab2", "pay": "auto"})
        self.cast_for(game, "A", blink, [source.ref])
        self.resolve_top(game)
        fresh = game.state.cards[source.object_id]
        self.assertNotEqual(original, fresh.logical_object_id)
        self.assertEqual({"land"}, game.engine._effective_type_parts(fresh)[0])
        self.assertFalse(fresh.counters)
        self.replay(game, load=True)
