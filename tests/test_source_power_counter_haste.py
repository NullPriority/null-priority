"""Native source-power counter placement followed by same-incarnation haste."""

from dataclasses import replace
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase
from quorune.counter_placement_sets import SOURCE_POWER_COMBAT_TARGET_HASTE_CAPABILITY
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database


NAME = "Halana and Alena, Partners"
PROFILE = "commander_review"


class SourcePowerCounterHasteTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        database = Path(cls.temporary.name) / "source-power-counter-haste.sqlite3"
        fixture = Path(os.environ.get("QUORUNE_HALANA_TEST_FIXTURE",
                                      ROOT / "tests/fixtures/source-power-counter-haste-cards.json"))
        build_fixture_database([fixture], database)
        cls.db = CardDatabase(database)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("Source power and haste",
                                  [DeckEntry(commander, 1, "commander"), DeckEntry("Plains", 30)],
                                  [commander])

    def act(self, game, seat, command, *, accepted=True):
        before = authoritative_state_hash(game.state)
        result = game.act("pilot:" + seat, command)
        self.assertEqual(accepted, result.ok, result.summary)
        if not accepted:
            self.assertEqual(before, authoritative_state_hash(game.state))

    def ready(self, game, source, target, *strict):
        game.state.config.semantic_policy = "trusted_only"
        for card in (source, target, *strict):
            self.assert_closed(game, card)
        self.prepare(game, mana={"G": 1, "C": 1})
        self.checkpoint(game)
        self.cast(game, "A", target)
        self.assertIsNone(self.resolve(game))
        self.assertNotIn("haste", self.keywords(game, target))
        self.assertEqual(game.state.players["A"].turns_begun,
                         game.state.cards[target.object_id].acquired_control_turn_count)

    def keywords(self, game, card):
        return set(game.engine._combat_keywords(game.state.cards[card.object_id]))

    def choose_target(self, game, source, target, *, reject_other=False):
        self.until(game, lambda current: current.state.pending_decision.kind == "semantic.target")
        self.assertEqual(("beginning_combat", ["A"]), (game.state.step, game.state.pending_decision.actors))
        card = game.packet("pilot:A", full=True)["decision"]["ctx"]["target_schema"]
        self.assertEqual([target.ref], card["legal_refs"])
        if reject_other:
            self.act(game, "A", {"action_id": "choose", "targets": [source.ref]}, accepted=False)
            self.act(game, "B", {"action_id": "choose", "targets": [target.ref]}, accepted=False)
        self.act(game, "A", {"action_id": "choose", "targets": [target.ref]})

    def attack_with(self, game, target):
        self.until(game, lambda current: current.state.pending_decision.kind == "combat.attackers")
        self.act(game, "A", {"action_id": "attack", "attackers": {target.ref: "D"}})
        self.assertIn(target.object_id, game.state.combat.attackers)

    def counters(self, game, card):
        return game.state.cards[card.object_id].counters.get("+1/+1", 0)

    def test_exact_source_reference_and_both_effects_require_closed_authority(self):
        row = self.db.lookup(NAME)
        settings = {"capability_registry": self.registry, "capability_profile": PROFILE}
        result = compile_oracle_card(row, **settings)
        self.assertEqual("exact", result.status, result.material_residuals)
        for old, new in (("Halana and Alena's power", "another creature's power"),
                         ("you control", "your opponent controls"),
                         ("gains haste", "gains flying")):
            mutated = replace(row, oracle_text=row.oracle_text.replace(old, new))
            self.assertNotEqual("exact", compile_oracle_card(mutated, **settings).status)

        game = self.session(206000)
        source = self.add(game.engine, NAME)
        self.assert_closed(game, source)
        cap = SOURCE_POWER_COMBAT_TARGET_HASTE_CAPABILITY
        program, = [program for program in game.engine.semantics.programs_for_oracle(source.oracle_id)
                    if cap in program.capability_dependencies]
        deps = tuple(value for value in program.capability_dependencies if value != cap)
        withdrawn = replace(program, capability_dependencies=deps,
                            capability_closure=self.registry.closure(deps, profile=PROFILE).to_dict())
        missing = bind_semantic_program_runtime(withdrawn, capability_registry=self.registry, profile=PROFILE)
        self.assertFalse(missing["strict"], missing)
        self.assertIn("capability:undeclared_runtime_dependency:" + cap, missing["blockers"])
        for effects in ((program.effects[1], program.effects[0]), program.effects[:1],
                        (program.effects[0], {**program.effects[1], "card": "$source"})):
            malformed = bind_semantic_program_runtime(replace(program, effects=effects),
                                                        capability_registry=self.registry, profile=PROFILE)
            self.assertFalse(malformed["strict"], malformed)

    def test_actual_live_power_and_departure_lki_feed_the_same_hasty_creature(self):
        for departed in (False, True):
            with self.subTest(departed=departed):
                game = self.session(206001 + departed)
                source = self.add(game.engine, NAME)
                target = self.add(game.engine, "Grizzly Bears", zone="hand")
                self.add(game.engine, "Grizzly Bears", seat="B", ref="foreign-creature")
                growth = self.add(game.engine, "Giant Growth", zone="hand")
                self.add(game.engine, "Forest")
                if departed:
                    bounce = self.add(game.engine, "Unsummon", seat="B", zone="hand")
                    self.add(game.engine, "Island", seat="B")
                self.ready(game, source, target, growth)
                self.assertTrue({"first strike", "reach"} <= self.keywords(game, source))
                self.choose_target(game, source, target, reject_other=True)
                self.cast(game, "A", growth, [source.ref])
                self.resolve_top(game)
                self.assertEqual(5, game.engine._numeric_stat(source.object_id, "power"))
                if departed:
                    self.cast(game, "B", bounce, [source.ref])
                    self.resolve_top(game)
                    self.assertEqual("hand", game.state.cards[source.object_id].zone)
                game = self.replay(game, load=True)
                self.assertIsNone(self.resolve(game))
                self.assertEqual(5, self.counters(game, target))
                self.assertIn("haste", self.keywords(game, target))
                self.attack_with(game, target)
                self.replay(game, load=True)

    def test_zero_negative_and_prohibited_counter_placement_still_grant_haste(self):
        for mode in ("zero", "negative", "prohibited"):
            with self.subTest(mode=mode):
                game = self.session(206010 + len(mode))
                source = self.add(game.engine, NAME)
                target = self.add(game.engine, "Grizzly Bears", zone="hand")
                if mode == "zero":
                    source.counters["-1/-1"] = 2
                if mode == "negative":
                    shrink = self.add(game.engine, "Shrink", seat="B", zone="hand")
                    self.add(game.engine, "Forest", seat="B")
                if mode == "prohibited":
                    prohibition = self.add(game.engine, "Solemnity", seat="C")
                    self.assert_closed(game, prohibition)
                self.ready(game, source, target)
                self.choose_target(game, source, target)
                if mode == "negative":
                    self.cast(game, "B", shrink, [source.ref])
                    self.resolve_top(game)
                    self.assertLess(game.engine._numeric_stat(source.object_id, "power"), 0)
                if mode == "zero":
                    self.assertEqual(0, game.engine._numeric_stat(source.object_id, "power"))
                if mode == "prohibited":
                    self.assertEqual(2, game.engine._numeric_stat(source.object_id, "power"))
                self.assertIsNone(self.resolve(game))
                self.assertEqual(0, self.counters(game, target))
                self.assertIn("haste", self.keywords(game, target))
                self.attack_with(game, target)
                self.replay(game, load=True)

    def test_blinked_original_target_gets_neither_instruction(self):
        game = self.session(206020)
        source = self.add(game.engine, NAME)
        target = self.add(game.engine, "Grizzly Bears", zone="hand")
        shift = self.add(game.engine, "Cloudshift", zone="hand")
        self.add(game.engine, "Plains")
        self.ready(game, source, target, shift)
        self.choose_target(game, source, target)
        original = game.state.cards[target.object_id].logical_object_id
        self.cast(game, "A", shift, [target.ref])
        self.resolve_top(game)
        self.assertEqual("battlefield", game.state.cards[target.object_id].zone)
        self.assertNotEqual(original, game.state.cards[target.object_id].logical_object_id)
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(0, self.counters(game, target))
        self.assertNotIn("haste", self.keywords(game, target))
        self.replay(game, load=True)

    def test_counter_order_finishes_before_haste_and_replays_pending_choice(self):
        game = self.session(206030)
        source = self.add(game.engine, NAME)
        target = self.add(game.engine, "Grizzly Bears", zone="hand")
        scales = self.add(game.engine, "Hardened Scales")
        season = self.add(game.engine, "Doubling Season")
        self.ready(game, source, target, scales, season)
        self.choose_target(game, source, target)
        pending = self.resolve(game)
        self.assertEqual(("replacement.order", ["A"]), (pending.kind, pending.actors))
        self.assertEqual(0, self.counters(game, target))
        self.assertNotIn("haste", self.keywords(game, target))
        decision = game.packet("pilot:A", full=True)["decision"]["ctx"]
        self.assertEqual({scales.ref, season.ref}, {row["source"] for row in decision["options"]})
        option, = [row["id"] for row in decision["options"] if row["source"] == scales.ref]
        game = self.replay(game, load=True)
        self.act(game, "A", {"action_id": "choose", "replacement": option})
        self.assertIsNone(self.resolve(game))
        self.assertEqual(6, self.counters(game, target))
        self.assertIn("haste", self.keywords(game, target))
        self.attack_with(game, target)
        self.replay(game, load=True)
