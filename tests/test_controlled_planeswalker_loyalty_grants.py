"""Native controlled planeswalker loyalty grants and a public counter-kind choice."""
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.granted_activation_model import (
    CONTROLLED_PLANESWALKER_LOYALTY_GRANT_CAPABILITY, GrantedActivatedAbilitySpec,
)
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.chosen_counter_placement import CAST_CHOSEN_COUNTER_CAPABILITY
from scripts.build_test_database import build_fixture_database


SOURCE = "Ichormoon Gauntlet"
WALKER = "Nissa, Vital Force"
PROFILE = "commander_review"


class ControlledPlaneswalkerLoyaltyGrantTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        db = Path(cls.temporary.name) / "controlled-loyalty.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/controlled-planeswalker-loyalty-grant-cards.json"], db)
        cls.db = CardDatabase(db)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("Controlled walkers", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Plains", 30),
        ], [commander])

    def act(self, game, seat, command, *, accepted=True):
        before = authoritative_state_hash(game.state)
        result = game.act(f"pilot:{seat}", command)
        self.assertEqual(accepted, result.ok, result.summary)
        if not accepted:
            self.assertEqual(before, authoritative_state_hash(game.state))

    def actions(self, game, seat="A"):
        self.priority(game, seat)
        return game.packet("pilot:" + seat, full=True)["decision"]["ctx"]["legal"]["actions"]

    def abilities(self, game, card):
        return {a.loyalty_delta: a for a in game.engine._activated_abilities(game.state.cards[card.object_id])
                if a.loyalty_delta is not None}

    def action_id(self, game, card, delta):
        current = game.state.cards[card.object_id]
        return f"activate:{current.ref}:{self.abilities(game, card)[delta].ability_id}"

    def offers(self, game, card):
        active = {row["id"] for row in self.actions(game)}
        return {delta for delta in self.abilities(game, card) if self.action_id(game, card, delta) in active}

    def ready(self, game, source, mana=None):
        game.state.config.semantic_policy = "trusted_only"
        self.assert_closed(game, source)
        self.prepare(game, mana=mana or {"C": 0})
        self.checkpoint(game)

    def test_exact_grant_and_counter_shape_reject_unsupported_operands(self):
        row = self.db.lookup(SOURCE, fuzzy=False)
        def compile_row(record):
            return compile_oracle_card(record, capability_registry=self.registry, capability_profile=PROFILE)

        ir = compile_row(row)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        for before, after in (("Planeswalkers you control", "Planeswalkers opponents control"),
                              ("[−12]", "[−11]"), ("a noncreature spell", "a creature spell"),
                              ("target permanent", "target player")):
            self.assertNotEqual("exact", compile_row(replace(row, oracle_text=row.oracle_text.replace(before, after))).status)
        with patch("quorune.compiler.composite_grant_nodes._compiled_loyalty_quotes", return_value=None):
            self.assertNotEqual("exact", compile_row(row).status)
        with patch("quorune.rules.chosen_counter_placement.cast_chosen_counter_result", return_value=None):
            self.assertNotEqual("exact", compile_row(row).status)

        reified = GrantedActivatedAbilitySpec("ability:granted:front:n1", "fixture:ability:granted:front:n1",
                                             "0", "Proliferate.", schema_version=11, loyalty_delta=0)
        self.assertEqual(reified, GrantedActivatedAbilitySpec.from_dict(reified.to_dict()))
        for bad in ({"loyalty_delta": False}, {"schema_version": 1}, {"cost_text": "{0}"}):
            with self.assertRaises(ValueError):
                GrantedActivatedAbilitySpec.from_dict({**reified.to_dict(), **bad})
        game = self.session(171001)
        source = self.add(game.engine, SOURCE)
        trigger, = [p for p in game.engine.semantics.programs_for_oracle(source.oracle_id) if p.event == "spell.cast"]
        self.assertIn(CAST_CHOSEN_COUNTER_CAPABILITY, trigger.capability_dependencies)
        removed = tuple(c for c in trigger.capability_dependencies if c != CAST_CHOSEN_COUNTER_CAPABILITY)
        result = bind_semantic_program_runtime(replace(trigger, capability_dependencies=removed,
            capability_closure=self.registry.closure(removed, profile=PROFILE).to_dict()),
            capability_registry=self.registry, profile=PROFILE)
        self.assertFalse(result["strict"], result)

    def test_zero_grant_uses_the_walker_and_survives_losing_the_gauntlet(self):
        game = self.session(171010)
        source = self.add(game.engine, SOURCE)
        walker = self.add(game.engine, WALKER, ref="controlled-walker")
        walker.counters["loyalty"] = 11
        foreign = self.add(game.engine, WALKER, seat="B", ref="opponent-walker")
        foreign.counters["loyalty"] = 12
        creature = self.add(game.engine, "Memnite")
        creature.counters["+1/+1"] = 1
        bounce = self.add(game.engine, "Boomerang", seat="B", zone="hand")
        game.state.players["B"].mana_pool.update({"U": 2})
        self.ready(game, source)
        self.assertTrue({0, -12}.issubset(self.abilities(game, walker)))
        self.assertTrue({0, -12}.isdisjoint(self.abilities(game, foreign)))
        self.assertFalse(self.abilities(game, creature))
        self.assertIn(0, self.offers(game, walker))
        self.assertNotIn(-12, self.offers(game, walker))
        forged = {"action_id": self.action_id(game, walker, -12), "pay": "auto"}
        self.act(game, "A", forged, accepted=False)
        self.act(game, "A", {"action_id": self.action_id(game, walker, 0), "pay": "auto"})
        self.assertEqual(11, game.state.cards[walker.object_id].counters["loyalty"])
        self.assertEqual(game.state.turn_sequence,
                         game.state.cards[walker.object_id].annotations["loyalty_activated_turn_sequence"])
        self.cast(game, "B", bounce, [source.ref])
        game = self.replay(game, load=True)
        pending = self.resolve(game)
        self.assertEqual("semantic.choice", pending.kind)
        context = game.packet("pilot:A", full=True)["decision"]["ctx"]
        self.assertEqual("proliferate", context["operation"])
        game = self.replay(game, load=True)
        self.act(game, "A", {"action_id": "choose", "objects": [walker.ref, creature.ref]})
        self.assertEqual(12, game.state.cards[walker.object_id].counters["loyalty"])
        self.assertEqual(2, game.state.cards[creature.object_id].counters["+1/+1"])
        self.assertEqual("hand", game.state.cards[source.object_id].zone)
        self.assertTrue({0, -12}.isdisjoint(self.abilities(game, walker)))
        self.assertFalse(self.offers(game, walker))
        self.replay(game, load=True)

    def test_printed_loyalty_and_both_grants_share_one_use_but_reentry_resets_it(self):
        game = self.session(171011)
        source = self.add(game.engine, SOURCE)
        walker = self.add(game.engine, WALKER)
        walker.counters["loyalty"] = 12
        forest = self.add(game.engine, "Forest", ref="printed-loyalty-target")
        bounce = self.add(game.engine, "Boomerang", seat="B", zone="hand")
        game.state.players["B"].mana_pool.update({"U": 2})
        self.ready(game, source, {"C": 3, "G": 2})
        self.assertTrue({1, 0, -12}.issubset(self.offers(game, walker)))
        self.act(game, "A", {"action_id": self.action_id(game, walker, 1), "targets": [forest.ref], "pay": "auto"})
        self.assertIsNone(self.resolve(game))
        self.assertEqual(13, game.state.cards[walker.object_id].counters["loyalty"])
        self.assertTrue({0, -12}.isdisjoint(self.offers(game, walker)))
        old_identity = game.state.cards[walker.object_id].logical_object_id
        self.cast(game, "B", bounce, [game.state.cards[walker.object_id].ref])
        self.assertIsNone(self.resolve(game))
        self.cast(game, "A", game.state.cards[walker.object_id])
        self.target(game, "A", [source.ref])
        self.assertIsNone(self.resolve(game))
        self.assertNotEqual(old_identity, game.state.cards[walker.object_id].logical_object_id)
        game = self.replay(game, load=True)
        self.assertIn(0, self.offers(game, walker))
        self.act(game, "A", {"action_id": self.action_id(game, walker, 0), "pay": "auto"})
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        self.act(game, "A", {"action_id": "choose", "objects": []})
        self.assertFalse(self.offers(game, walker))
        self.replay(game, load=True)

    def test_minus_twelve_commits_real_loyalty_and_queues_turn_after_both_sources_leave(self):
        game = self.session(171012)
        source = self.add(game.engine, SOURCE)
        walker = self.add(game.engine, WALKER)
        walker.counters["loyalty"] = 12
        bounce = self.add(game.engine, "Boomerang", seat="B", zone="hand")
        game.state.players["B"].mana_pool.update({"U": 2})
        self.ready(game, source)
        self.assertIn(-12, self.offers(game, walker))
        self.act(game, "A", {"action_id": self.action_id(game, walker, -12), "pay": "auto"})
        self.assertEqual(0, game.state.cards[walker.object_id].counters.get("loyalty", 0))
        self.assertFalse(game.state.extra_turns)
        self.cast(game, "B", bounce, [source.ref])
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("graveyard", game.state.cards[walker.object_id].zone)
        self.assertEqual("hand", game.state.cards[source.object_id].zone)
        self.assertEqual(["A"], [turn.player for turn in game.state.extra_turns])
        self.replay(game, load=True)

    def trigger_scene(self, seed, *, target_has_counters):
        game = self.session(seed)
        source = self.add(game.engine, SOURCE)
        target = self.add(game.engine, "Memnite", seat="C", ref="cast-trigger-target")
        if target_has_counters:
            target.counters.update({"+1/+1": 1, "charge": 2})
        own = self.add(game.engine, "Reach Through Mists", zone="hand", ref="own-noncreature")
        other = self.add(game.engine, "Reach Through Mists", seat="B", zone="hand", ref="other-noncreature")
        wrong = self.add(game.engine, "Memnite", zone="hand", ref="own-creature")
        bounce = self.add(game.engine, "Boomerang", seat="B", zone="hand")
        game.state.players["B"].mana_pool.update({"U": 3})
        self.ready(game, source, {"U": 1})
        self.cast(game, "A", wrong)
        self.assertIsNone(self.resolve(game))
        self.cast(game, "B", other)
        self.assertIsNone(self.resolve(game))
        self.cast(game, "A", own)
        self.target(game, "A", [target.ref])
        return game, source, target, bounce

    def test_actual_noncreature_cast_targets_then_chooses_one_existing_kind(self):
        game, source, target, bounce = self.trigger_scene(171020, target_has_counters=True)
        self.cast(game, "B", bounce, [source.ref])
        game = self.replay(game, load=True)
        pending = self.resolve(game)
        self.assertEqual(("semantic.choice", ["A"]), (pending.kind, pending.actors))
        ctx = game.packet("pilot:A", full=True)["decision"]["ctx"]
        schema = ctx["legal_actions"][0]["choice_schema"]
        self.assertEqual(("+1/+1", "charge"), tuple(schema["legal_values"]))
        self.act(game, "A", {"action_id": "choose", "counter_kind": "shield"}, accepted=False)
        self.act(game, "B", {"action_id": "choose", "counter_kind": "charge"}, accepted=False)
        game = self.replay(game, load=True)
        self.act(game, "A", {"action_id": "choose", "counter_kind": "charge"})
        self.assertIsNone(self.resolve(game))
        self.assertEqual({"+1/+1": 1, "charge": 3}, game.state.cards[target.object_id].counters)
        self.replay(game, load=True)

    def test_counterless_and_lost_targets_complete_without_placement(self):
        for loses_target in (False, True):
            with self.subTest(loses_target=loses_target):
                game, source, target, bounce = self.trigger_scene(171021 + loses_target,
                                                                  target_has_counters=loses_target)
                if loses_target:
                    self.cast(game, "B", bounce, [target.ref])
                game = self.replay(game, load=True)
                self.assertIsNone(self.resolve(game))
                current = game.state.cards[target.object_id]
                self.assertEqual("hand" if loses_target else "battlefield", current.zone)
                self.assertFalse(current.counters)
                self.replay(game, load=True)
