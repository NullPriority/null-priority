"""Seal one public counter-at-combat fact and retain each original draw trigger."""

from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase
from quorune.damage_source import DamageError, DamageSourceSnapshot
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.permanent_event_state_model import (
    COUNTERED_DAMAGE_SOURCE_CAPABILITY,
    CREATURE_TOKEN_DAMAGE_CAPABILITY,
    CREATURE_TOKEN_DAMAGE_FIELD,
    SOURCE_PLUS_ONE_COUNTER_FIELD,
    countered_creature_combat_damage_condition,
    creature_token_combat_damage_condition,
)
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.damage_snapshots import source_snapshot
from scripts.build_test_database import build_fixture_database
from test_controller_creature_keyword_absence import register_card


class CounteredCreatureCombatDrawTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "countered-creature-combat-draw.sqlite3"
        fixtures = ROOT / "tests/fixtures"
        build_fixture_database([
            fixtures / "nonartifact-nonblack-mass-destruction-cards.json",
            fixtures / "countered-creature-combat-draw-cards.json",
            fixtures / "creature-token-combat-draw-cards.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Countered creature damage", [
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"),
            DeckEntry("Plains", 30),
        ], ["Isamaru, Hound of Konda"])

    def test_countered_creature_draw_requires_the_full_sealed_condition(self):
        record = self.db.lookup("Bred for the Hunt", fuzzy=False)
        ir = compile_oracle_card(record, capability_registry=self.registry, capability_profile="commander_review")
        self.assertEqual("exact", ir.status, ir.material_residuals)
        binding, semantics = register_card(self.db, self.registry, "Bred for the Hunt")
        self.assertTrue(binding["strict_capability_ready"], binding["blockers"])
        program, = semantics.programs_for_oracle(record.oracle_id)
        self.assertEqual("damage.dealt", program.event)
        self.assertEqual(countered_creature_combat_damage_condition(), program.event_condition)
        self.assertEqual([{"op": "offer_draw", "player": "$controller", "drawer": "$controller",
                           "count": 1, "private": True}], program.effects)
        self.assertIn(COUNTERED_DAMAGE_SOURCE_CAPABILITY, program.capability_dependencies)
        weak_condition = {"all": [node for node in program.event_condition["all"]
                                  if node["field"] != SOURCE_PLUS_ONE_COUNTER_FIELD]}
        weak_dependencies = tuple(dep for dep in program.capability_dependencies
                                  if dep != COUNTERED_DAMAGE_SOURCE_CAPABILITY)
        weakened = (
            replace(program, event_condition=weak_condition),
            replace(program, capability_dependencies=weak_dependencies,
                    capability_closure=self.registry.closure(weak_dependencies, profile="commander_review").to_dict()),
        )
        for changed in weakened:
            self.assertFalse(bind_semantic_program_runtime(
                changed, capability_registry=self.registry, profile="commander_review",
            )["strict"])
        for printed, different in (
            ("+1/+1", "charge"),
            ("combat damage", "damage"),
            ("to a player", "to a creature"),
            ("a creature you control", "a creature"),
        ):
            with self.subTest(different=different):
                changed = replace(record, oracle_text=record.oracle_text.replace(printed, different))
                self.assertNotEqual("exact", compile_oracle_card(
                    changed, capability_registry=self.registry, capability_profile="commander_review",
                ).status)

    def test_oonas_blackguard_countered_combat_discard_compiles_closed_and_enforces_guards(self):
        from quorune.card_programs.adapters import _compile_best_available_card_program_from_ir
        from quorune.card_programs.binding import bind_card_program_runtime
        from quorune.semantics import SemanticRegistry

        base = self.db.lookup("Bred for the Hunt", fuzzy=False)
        record = replace(
            base,
            oracle_id="fixture:oonas-blackguard",
            name="Oona's Blackguard",
            mana_cost="{1}{B}", mana_value=2.0,
            type_line="Creature — Faerie Rogue",
            oracle_text=(
                "Flying\n"
                "Each other Rogue creature you control enters with an additional +1/+1 counter on it.\n"
                "Whenever a creature you control with a +1/+1 counter on it deals combat damage to a player, "
                "that player discards a card."
            ),
            power="1", toughness="1", colors=("B",), color_identity=("B",),
            keywords=("Flying",),
        )
        ir = compile_oracle_card(record, capability_registry=self.registry, capability_profile="commander_review")
        self.assertEqual("exact", ir.status, ir.material_residuals)
        class NoRulings:
            def rulings(self, card): return ()
        program = _compile_best_available_card_program_from_ir(
            NoRulings(), record, ir, semantic_registry=SemanticRegistry(),
            capability_registry=self.registry, capability_profile="commander_review",
        )
        bound = bind_card_program_runtime(program, capability_registry=self.registry, profile="commander_review")
        self.assertTrue(bound["strict_capability_ready"], bound["blockers"])
        trigger, = (a for a in program.abilities if a.event == "damage.dealt")
        self.assertEqual(countered_creature_combat_damage_condition(), trigger.event_condition)
        self.assertIn(COUNTERED_DAMAGE_SOURCE_CAPABILITY, trigger.capability_dependencies)
        self.assertEqual("choose_cards_apnap", trigger.effects[0]["op"])
        self.assertEqual(["$context.target"], trigger.effects[0]["players"])
        self.assertEqual("discard", trigger.effects[0]["then"])
        # Negative: changing the discard actor/count/target or dropping counter capability fails closed.
        for bad_effect in (
            {**trigger.effects[0], "players": ["$controller"]},
            {**trigger.effects[0], "count": 2},
        ):
            bad = replace(trigger, effects=[bad_effect])
            self.assertFalse(bind_semantic_program_runtime(
                bad, capability_registry=self.registry, profile="commander_review",
            )["strict"])
        weak_deps = tuple(d for d in trigger.capability_dependencies if d != COUNTERED_DAMAGE_SOURCE_CAPABILITY)
        weak = replace(
            trigger, capability_dependencies=weak_deps,
            capability_closure=self.registry.closure(weak_deps, profile="commander_review").to_dict(),
        )
        self.assertFalse(bind_semantic_program_runtime(
            weak, capability_registry=self.registry, profile="commander_review",
        )["strict"])

    def test_damage_source_counter_presence_is_optional_and_preserves_legacy_snapshots(self):
        game = self.session(74492010)
        bearer = self.add(game.engine, "Grizzly Bears")
        bearer.counters["charge"] = 1

        def captured():
            return source_snapshot(game.engine, bearer.ref, controller="A", source_card=bearer, combat=True)

        old = captured().to_dict()
        self.assertNotIn("had_plus_one_counter", old)
        self.assertEqual(old, DamageSourceSnapshot.from_dict(old).to_dict())
        self.add(game.engine, "Bred for the Hunt")
        self.assertIs(captured().had_plus_one_counter, False)
        noncombat = source_snapshot(game.engine, bearer.ref, controller="A", source_card=bearer)
        self.assertNotIn("had_plus_one_counter", noncombat.to_dict())
        bearer.counters["+1/+1"] = 1
        sealed = captured()
        self.assertIs(sealed.had_plus_one_counter, True)
        self.assertEqual(sealed, DamageSourceSnapshot.from_dict(sealed.to_dict()))
        for value in (None, 1, "true"):
            with self.subTest(value=value), self.assertRaises(DamageError):
                DamageSourceSnapshot.from_dict({**old, "had_plus_one_counter": value})
        bearer.counters.pop("+1/+1")
        self.assertIs(sealed.had_plus_one_counter, True)
        self.assertIs(captured().had_plus_one_counter, False)
        with patch("quorune.rules.damage_snapshots._source_counter_presence", return_value=True):
            with self.assertRaises(AssertionError):
                self.assertIs(captured().had_plus_one_counter, False)

    def remove_counters(self, game, seat, hexmage, card):
        self.priority(game, seat)
        actions = game.packet(f"pilot:{seat}", full=True)["decision"]["ctx"]["legal"]["actions"]
        activation, = (action for action in actions if action["id"].startswith("activate:" + hexmage.ref + ":"))
        result = game.act(f"pilot:{seat}", {"action_id": activation["id"], "targets": [card.ref], "pay": "auto"})
        self.assertTrue(result.ok, result.summary)
        self.resolve_top(game)
        self.assertFalse(game.state.cards[card.object_id].counters)

    def creature_token(self, game, owner, name):
        ref, = game.engine.create_token(owner, name=name, characteristics={
            "type_line": "Token Creature — Soldier", "power": "2", "toughness": "2",
        })
        return next(card for card in game.state.cards.values() if card.ref == ref)

    def test_crafter_compiles_the_exact_singular_token_draw(self):
        record = self.db.lookup("Curiosity Crafter", fuzzy=False)
        ir = compile_oracle_card(record, capability_registry=self.registry, capability_profile="commander_review")
        self.assertEqual("exact", ir.status, ir.material_residuals)
        binding, semantics = register_card(self.db, self.registry, record.name)
        self.assertTrue(binding["strict_capability_ready"], binding["blockers"])
        program, = [item for item in semantics.programs_for_oracle(record.oracle_id) if item.event == "damage.dealt"]
        self.assertEqual(creature_token_combat_damage_condition(), program.event_condition)
        self.assertIn(CREATURE_TOKEN_DAMAGE_CAPABILITY, program.capability_dependencies)
        without_token = {"all": [leaf for leaf in program.event_condition["all"]
                                  if leaf["field"] != CREATURE_TOKEN_DAMAGE_FIELD]}
        changed = replace(program, event_condition=without_token)
        self.assertFalse(bind_semantic_program_runtime(
            changed, capability_registry=self.registry, profile="commander_review",
        )["strict"])

    def test_crafter_requires_the_sealed_token_fact_and_preserves_old_source_records(self):
        game = self.session(154001)
        token = self.creature_token(game, "A", "Snapshot Soldier")
        bear = self.add(game.engine, "Grizzly Bears")

        def capture(card, *, combat=True):
            return source_snapshot(game.engine, card.ref, controller="A", source_card=card, combat=combat)

        old = capture(token).to_dict()
        self.assertNotIn("is_creature_token", old)
        self.assertEqual(old, DamageSourceSnapshot.from_dict(old).to_dict())
        self.add(game.engine, "Curiosity Crafter")
        known = capture(token)
        self.assertIs(known.is_creature_token, True, "sealed creature token fact")
        self.assertEqual(known, DamageSourceSnapshot.from_dict(known.to_dict()))
        self.assertIs(capture(bear).is_creature_token, False)
        self.assertNotIn("is_creature_token", capture(token, combat=False).to_dict())
        for value in (None, 1, "true"):
            with self.subTest(value=value), self.assertRaises(DamageError):
                DamageSourceSnapshot.from_dict({**old, "is_creature_token": value})

    def test_crafter_snapshot_mutation_removing_token_fact_is_detected(self):
        with patch("quorune.rules.damage_snapshots._source_creature_token", return_value=None):
            with self.assertRaisesRegex(AssertionError, "sealed creature token fact"):
                self.test_crafter_requires_the_sealed_token_fact_and_preserves_old_source_records()

    def crafter_scene(self, seed, *, fog=False):
        game = self.session(seed)
        game.state.config.semantic_policy = "trusted_only"
        source = self.add(game.engine, "Curiosity Crafter")
        first = self.creature_token(game, "B", "Borrowed Soldier")
        game.engine.change_control(first.object_id, "A", reason="Fixture gives A control before combat")
        second = self.creature_token(game, "A", "Owned Soldier")
        bear = self.add(game.engine, "Grizzly Bears", ref="ordinary-striker")
        tucked = self.add(game.engine, "Mending Touch", zone="library", ref="crafter-private-draw")
        fog_spell = self.add(game.engine, "Fog", seat="B", zone="hand") if fog else None
        if fog_spell is not None:
            self.add(game.engine, "Forest", seat="B", ref="crafter-fog-forest")
        for attacker in (first, second, bear):
            attacker.acquired_control_turn_count = -1
        self.assert_closed(game, source)
        self.prepare(game)
        self.checkpoint(game)
        return game, source, first, second, bear, tucked, fog_spell

    def test_crafter_draws_for_each_actual_creature_token_and_replays(self):
        game, source, first, second, bear, tucked, _ = self.crafter_scene(154002)
        before = len(game.state.players["A"].zones["hand"])
        self.attack(game, [(first, "B"), (second, "C"), (bear, "D")])
        self.until(game, lambda s: s.state.pending_decision.kind == "trigger.order" or self.trigger_count(s, source) == 2)
        if game.state.pending_decision.kind == "trigger.order":
            offered = [item.ref for batch in game.state.pending_trigger_batches for item in batch.items]
            outcome = game.act("pilot:A", {"action_id": "order", "triggers": offered})
            self.assertTrue(outcome.ok, outcome.summary)
        items = [item for item in game.state.stack if item.source_object_id == source.object_id]
        self.assertEqual(2, len(items))
        self.assertEqual({(first.ref, "B", True), (second.ref, "C", True)}, {
            (item.context["source"], item.context["target"], item.context[CREATURE_TOKEN_DAMAGE_FIELD])
            for item in items
        })
        self.assertEqual([38, 38, 38], [game.state.players[seat].life for seat in "BCD"])
        game = self.replay(game, load=True)
        self.settle(game)
        self.assertEqual(before + 2, len(game.state.players["A"].zones["hand"]))
        self.assertIn(tucked.object_id, game.state.players["A"].zones["hand"])
        drawn_ref = game.state.cards[tucked.object_id].ref
        self.assertIn(json.dumps(drawn_ref), json.dumps(game.packet("pilot:A", full=True)))
        for viewer in ("pilot:B", "pilot:C", "pilot:D", "spectator"):
            self.assertNotIn(json.dumps(drawn_ref), json.dumps(game.packet(viewer, full=True)))
        self.replay(game, load=True)

    def test_crafter_creature_tokens_with_prevented_combat_damage_do_not_draw(self):
        game, source, first, second, bear, _, fog = self.crafter_scene(154003, fog=True)
        before = len(game.state.players["A"].zones["hand"])
        self.assert_closed(game, fog)
        self.attack(game, [(first, "B"), (second, "C"), (bear, "D")])
        self.cast_for(game, "B", fog)
        self.resolve_top(game)
        self.until(game, lambda s: s.state.step == "end_combat" or s.state.phase == "postcombat_main")
        self.assertEqual([40, 40, 40], [game.state.players[seat].life for seat in "BCD"])
        self.assertEqual(0, self.trigger_count(game, source))
        self.assertEqual(before, len(game.state.players["A"].zones["hand"]))
        self.replay(game, load=True)

    def test_actual_combat_pins_each_source_counter_before_optional_draws(self):
        game = self.session(74492020)
        enchantment = self.add(game.engine, "Bred for the Hunt", zone="hand")
        first = self.add(game.engine, "Grizzly Bears", ref="first-countered-striker")
        second = self.add(game.engine, "Grizzly Bears", ref="second-countered-striker")
        stripped = self.add(game.engine, "Grizzly Bears", ref="counter-removed-before-damage")
        charged = self.add(game.engine, "Grizzly Bears", ref="charge-only-striker")
        before_damage = self.add(game.engine, "Vampire Hexmage", seat="B", ref="pre-damage-hexmage")
        after_damage = self.add(game.engine, "Vampire Hexmage", seat="C", ref="post-damage-hexmage")
        tucked = self.add(game.engine, "Mending Touch", zone="library", ref="combat-draw-private-card")
        for attacker in (first, second, stripped, charged):
            attacker.acquired_control_turn_count = -1
            attacker.counters["charge" if attacker is charged else "+1/+1"] = 1
        self.assert_closed(game, enchantment)
        self.prepare(game, mana={"B": 1, "G": 1, "U": 1})
        self.checkpoint(game)
        self.cast_for(game, "A", enchantment)
        self.resolve_top(game)
        self.attack(game, [(first, "B"), (second, "C"), (stripped, "B"), (charged, "D")])
        self.remove_counters(game, "B", before_damage, stripped)

        self.until(game, lambda s: s.state.pending_decision.kind == "trigger.order" or self.trigger_count(s, enchantment) == 2)
        if game.state.pending_decision.kind == "trigger.order":
            offered = [item.ref for batch in game.state.pending_trigger_batches for item in batch.items]
            result = game.act("pilot:A", {"action_id": "order", "triggers": offered})
            self.assertTrue(result.ok, result.summary)
        triggered = [item for item in game.state.stack if item.source_object_id == enchantment.object_id]
        self.assertEqual(2, len(triggered))
        self.assertEqual({(first.ref, "B", True), (second.ref, "C", True)}, {
            (item.context["source"], item.context["target"], item.context[SOURCE_PLUS_ONE_COUNTER_FIELD])
            for item in triggered
        })
        self.assertEqual([35, 37, 38], [game.state.players[seat].life for seat in "BCD"])
        self.remove_counters(game, "C", after_damage, second)
        self.assertEqual(2, self.trigger_count(game, enchantment))

        decision = self.resolve(game)
        self.assertEqual(("semantic.choice", ["A"]), (decision.kind, decision.actors))
        command = {"action_id": "choose", "choice": "draw"}
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:C", command).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        game = self.replay(game, load=True)
        hand_count = len(game.state.players["A"].zones["hand"])
        result = game.act("pilot:A", command)
        self.assertTrue(result.ok, result.summary)
        self.assertIn(tucked.object_id, game.state.players["A"].zones["hand"])
        for viewer in ("pilot:B", "pilot:C", "pilot:D", "spectator"):
            self.assertNotIn(tucked.ref, json.dumps(game.packet(viewer, full=True)))
        decision = self.resolve(game)
        self.assertEqual(("semantic.choice", ["A"]), (decision.kind, decision.actors))
        result = game.act("pilot:A", {"action_id": "choose", "choice": "decline"})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual(hand_count + 1, len(game.state.players["A"].zones["hand"]))
        self.replay(game, load=True)
