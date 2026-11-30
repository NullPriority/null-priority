from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.multikicker_model import MULTIKICKER_FIELD
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.multikicker_target_shapes import CAPABILITY, RESULT_FIELD, TARGET_FIELD
from scripts.build_test_database import build_fixture_database


class MultikickerDistinctTargetTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "multikicker-targets.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/multikicker-distinct-target-cards.json"], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("Distinct Multikicker targets", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Plains", 30),
        ], [commander])

    def reject(self, game, seat, command):
        before = authoritative_state_hash(game.state)
        result = game.act("pilot:" + seat, command)
        self.assertFalse(result.ok, result.summary)
        self.assertEqual(before, authoritative_state_hash(game.state))

    def submit(self, game, seat, command):
        result = game.act("pilot:" + seat, command)
        self.assertTrue(result.ok, result.summary)

    def cast_offer(self, game, source, seat="A"):
        self.priority(game, seat)
        return next(row for row in game.packet("pilot:" + seat, full=True)["decision"]["ctx"]["legal"]["actions"]
                    if row["id"] == "cast:" + source.ref)

    def kick_option(self, offer, count):
        option, = (row for row in offer["cost_options"]
                   if row.get("choice_schema", {}).get("multikicker_count", {}).get("default", 0) == count)
        group, = option["target_schema"]["groups"]
        self.assertEqual((count + 1, count + 1, True), (group["min"], group["max"], group["distinct"]))
        return option

    def command(self, offer, option, *, count, x, targets):
        return {
            "action_id": offer["id"], "cost_option": option["id"], "multikicker_count": count,
            "x": x, "targets": targets, "pay": "auto",
        }

    def test_comet_storm_quotes_and_pays_for_distinct_targets_then_resolves_remaining_at_x(self):
        game = self.session(107607801)
        source = self.add(game.engine, "Comet Storm", zone="hand")
        bear = self.add(game.engine, "Grizzly Bears", seat="B", ref="comet-bear")
        bounce = self.add(game.engine, "Unsummon", zone="hand", seat="B")
        self.add(game.engine, "Island", seat="B")
        self.assert_closed(game, source)
        self.prepare(game, mana={"R": 8})
        game.state.config.semantic_policy = "trusted_only"
        self.checkpoint(game)
        offer = self.cast_offer(game, source)
        for count in range(3):
            option = self.kick_option(offer, count)
            self.assertEqual((count, 6 - count),
                             (option["requirements"]["GENERIC"], option["choice_schema"]["x"]["maximum"]))
            if count:
                field = option["choice_schema"]["multikicker_count"]
                self.assertEqual((count, count), (field["minimum"], field["maximum"]))
        option = self.kick_option(offer, 2)
        refs = [bear.ref, "C", "D"]
        original = self.command(offer, option, count=2, x=4, targets=refs)
        for changed in (
            {"targets": refs[:2]}, {"targets": [bear.ref, "C", "C"]},
            {"targets": [*refs, "A"]}, {"multikicker_count": 1},
            {"multikicker_count": True}, {"x": 5},
        ):
            self.reject(game, "A", {**original, **changed})
        self.submit(game, "A", original)
        spell = game.state.stack[-1]
        self.assertEqual((4, 2, refs), (spell.x_value, spell.context[MULTIKICKER_FIELD]["count"], spell.targets))
        self.assertEqual(0, game.state.players["A"].mana_pool["R"])
        self.cast(game, "B", bounce, [bear.ref])
        self.resolve_top(game)
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual([40, 40, 36, 36], [game.state.players[seat].life for seat in "ABCD"])
        self.assertEqual("hand", game.state.cards[bear.object_id].zone)
        self.replay(game, load=True)

    def test_comet_storm_copy_retains_x_and_paid_target_count_when_targets_change(self):
        game = self.session(107607802)
        source = self.add(game.engine, "Comet Storm", zone="hand")
        copier = self.add(game.engine, "Reverberate", zone="hand", seat="B")
        bear = self.add(game.engine, "Grizzly Bears", seat="B", ref="comet-copy-replacement")
        self.assert_closed(game, source)
        self.assert_closed(game, copier)
        self.prepare(game, mana={"R": 6})
        game.state.players["B"].mana_pool["R"] = 2
        game.state.config.semantic_policy = "trusted_only"
        self.checkpoint(game)
        offer = self.cast_offer(game, source)
        self.submit(game, "A", self.command(offer, self.kick_option(offer, 3), count=3, x=1,
                                                targets=["A", "B", "C", "D"]))
        original = game.state.stack[-1]
        self.cast(game, "B", copier, [original.ref])
        pending = self.resolve(game)
        self.assertEqual(("semantic.choice", ["B"]), (pending.kind, pending.actors))
        game = self.replay(game, load=True)
        for invalid in (["A"], ["A", "A", "C", "D"], ["A", "B", "C", "D", bear.ref]):
            self.reject(game, "B", {"action_id": "choose", "targets": invalid})
        changed = ["A", bear.ref, "C", "D"]
        self.submit(game, "B", {"action_id": "choose", "targets": changed})
        copied = game.state.stack[-1]
        self.assertEqual(("spell_copy", "B", 1, changed),
                         (copied.kind, copied.controller, copied.x_value, copied.targets))
        self.assertEqual(original.context[MULTIKICKER_FIELD], copied.context[MULTIKICKER_FIELD])
        self.assertEqual(original.context["target_schema_override"], copied.context["target_schema_override"])
        self.assertEqual(0, game.state.players["B"].mana_pool["R"])
        self.assertIsNone(self.resolve(game))
        self.assertEqual([38, 39, 38, 38], [game.state.players[seat].life for seat in "ABCD"])
        self.assertEqual(1, game.state.cards[bear.object_id].marked_damage)
        self.replay(game, load=True)

    def test_comet_storm_zero_kicks_and_zero_x_still_require_one_target_and_can_lose_it(self):
        game = self.session(107607803)
        source = self.add(game.engine, "Comet Storm", zone="hand")
        bear = self.add(game.engine, "Grizzly Bears", seat="B")
        bounce = self.add(game.engine, "Unsummon", zone="hand", seat="B")
        self.add(game.engine, "Island", seat="B")
        self.assert_closed(game, source)
        self.prepare(game, mana={"R": 2})
        game.state.config.semantic_policy = "trusted_only"
        self.checkpoint(game)
        offer = self.cast_offer(game, source)
        option, = offer["cost_options"]
        self.assertEqual(option, self.kick_option(offer, 0))
        command = self.command(offer, option, count=0, x=0, targets=[bear.ref])
        self.reject(game, "A", {**command, "targets": []})
        self.submit(game, "A", command)
        self.assertNotIn(MULTIKICKER_FIELD, game.state.stack[-1].context)
        removed = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("battlefield", game.state.cards[bear.object_id].zone)
        self.replay(game, load=True)
        self.cast(removed, "B", bounce, [bear.ref])
        self.resolve_top(removed)
        self.assertIsNone(self.resolve(removed))
        self.assertTrue(any(event.code == "target.illegal" for event in removed.state.events))
        self.assertEqual([40] * 4, [removed.state.players[seat].life for seat in "ABCD"])
        self.replay(removed, load=True)

    def test_strength_of_the_tajuru_uses_same_paid_count_and_places_x_on_each_remaining_creature(self):
        game = self.session(107607804)
        source = self.add(game.engine, "Strength of the Tajuru", zone="hand")
        alive = self.add(game.engine, "Grizzly Bears", ref="tajuru-a")
        removed = self.add(game.engine, "Grizzly Bears", seat="B", ref="tajuru-b")
        second = self.add(game.engine, "Grizzly Bears", seat="C", ref="tajuru-c")
        scales = self.add(game.engine, "Hardened Scales")
        bounce = self.add(game.engine, "Unsummon", zone="hand", seat="B")
        self.add(game.engine, "Island", seat="B")
        for card in (source, scales):
            self.assert_closed(game, card)
        self.prepare(game, mana={"G": 6})
        game.state.config.semantic_policy = "trusted_only"
        self.checkpoint(game)
        offer = self.cast_offer(game, source)
        option = self.kick_option(offer, 2)
        self.assertEqual(2, option["choice_schema"]["x"]["maximum"])
        self.assertEqual({alive.ref, removed.ref, second.ref}, set(option["target_schema"]["legal_refs"]))
        command = self.command(offer, option, count=2, x=2, targets=[alive.ref, removed.ref, second.ref])
        self.reject(game, "A", {**command, "targets": [alive.ref, removed.ref, "C"]})
        zero = self.replay(game, load=True)
        self.submit(zero, "A", {**command, "x": 0})
        self.assertIsNone(self.resolve(zero))
        self.assertFalse(zero.state.cards[alive.object_id].counters)
        self.replay(zero, load=True)
        self.submit(game, "A", command)
        self.cast(game, "B", bounce, [removed.ref])
        self.resolve_top(game)
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(3, game.state.cards[alive.object_id].counters["+1/+1"])
        self.assertEqual(2, game.state.cards[second.object_id].counters["+1/+1"])
        self.assertFalse(game.state.cards[removed.object_id].counters)
        self.replay(game, load=True)

    def test_multikicker_targets_require_the_exact_source_count_result_and_capability(self):
        game = self.session(107607805)
        for name in ("Comet Storm", "Strength of the Tajuru"):
            source = self.add(game.engine, name, zone="hand")
            self.assert_closed(game, source)
            program, = (row for row in game.engine.semantics.programs_for_oracle(source.oracle_id)
                        if CAPABILITY in row.capability_dependencies)
            effect, = program.effects
            deps = [cap for cap in program.capability_dependencies if cap != CAPABILITY]
            for changed in (
                replace(program, capability_dependencies=deps,
                        capability_closure=self.registry.closure(deps, profile="commander_review").to_dict()),
                replace(program, effects=[{**effect, RESULT_FIELD: True}]),
                replace(program, target_schema={**program.target_schema, "count": 1}),
            ):
                with self.subTest(name=name, mutation=changed):
                    self.assertFalse(bind_semantic_program_runtime(
                        changed, capability_registry=self.registry, profile="commander_review",
                    )["strict"])
            self.assertIn(TARGET_FIELD, program.target_schema)
            record = self.db.lookup(name)
            changed = replace(record, oracle_text=record.oracle_text.replace("another target", "a target"))
            self.assertTrue(compile_oracle_card(changed, capability_registry=self.registry).material_residuals)
