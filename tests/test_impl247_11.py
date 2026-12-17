"""Announcement identity and mandatory versus optional retargeting."""

from copy import deepcopy
from types import SimpleNamespace
from pathlib import Path
import tempfile

import test_activated_tap_cost_target as tap
import test_bound_effect_programs as bound
from common import ROOT
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database
import unittest

from quorune.errors import GameRuleError
from quorune.pawprint_modes import FixedRepeatableModeChoices, PawprintModeBudget
from quorune.selection.copy_targets import (
    copy_target_public_schema,
    materialize_optional_stack_target_change,
    materialize_single_stack_target_change,
    prepare_copy_targets,
)
from quorune.selection.targeting import TargetSelectionOwnerMixin
from quorune.targets import target_plan


class Host(TargetSelectionOwnerMixin):
    def __init__(self, schema, refs, groups):
        self.schema = schema
        self.semantics = {}
        self.item = SimpleNamespace(
            ref="stack-one", controller="B", semantic_key="spell", kind="spell",
            card_object_id=None, source_object_id=None, targets=list(refs), modes=(),
            context={"target_groups": groups, "target_snapshots": {
                ref: {"ref": ref, "category": "player"} for ref in refs
            }},
        )
        self.state = SimpleNamespace(cards={}, players=dict.fromkeys("ABC"), stack=[self.item])
        self.queries = []

    def _stack_target_schema(self, item, program):
        return self.schema

    def _stack_source_ref(self, item):
        return None

    def _target_candidate_map(self, actor, plan, **kwargs):
        self.queries.append(actor)
        return {group.group_id: [seat for seat in "ABC" if seat != actor] for group in plan.groups}

    def _target_snapshot(self, ref):
        return {"ref": ref, "category": "player"}

    def _increment_optimization(self, actor, counter):
        pass


class AnnouncementTests(unittest.TestCase):
    effect = {"stack": "stack-one"}

    def test_mandatory_change_uses_subject_controller_and_fresh_reference(self):
        host = Host({"groups": [{"id": "seat", "selector": "opponent"}]}, ["A"], {"seat": ["A"]})
        before = deepcopy(host.item)
        change = materialize_single_stack_target_change
        bundle, _ = change(host, self.effect, None)
        self.assertEqual(["C"], bundle["B:stack-one"]["public"]["legal_refs"])
        for value in ("A", "B", {"group": "seat", "ref": "C", "target": "A"},
                      {"group": "seat", "group_id": "foreign", "ref": "C"}):
            with self.subTest(value=value), self.assertRaises(GameRuleError):
                change(host, self.effect, {"targets": [value]})
        _, changed = change(host, self.effect, {"targets": [{"group": "seat", "ref": "C"}]})
        self.assertEqual({"targets": ["C"], "groups": {"seat": ["C"]}}, changed["B:stack-one"])
        self.assertEqual({"B"}, set(host.queries))
        self.assertEqual(before, host.item)

    def test_masked_slot_uses_paid_order_and_original_snapshot(self):
        schema = {"groups": [{"id": name, "selector": "opponent"} for name in ("z", "a")]}
        host = Host(schema, ["B", "A"], {"a": ["A"], "z": ["B"]})
        host.item.targets[0] = None
        host.item.context["targets_revalidated"] = True
        before = deepcopy(host.item)
        change = materialize_optional_stack_target_change
        response = {"targets": [{"retain": 0}, {"ref": "C"}]}
        first = change(host, self.effect, response)
        self.assertEqual(first, change(host, self.effect, response))
        chosen = first[1]["B:stack-one"]
        self.assertEqual(["B", "C"], chosen["targets"])
        self.assertEqual("B", chosen["snapshots"]["B"]["ref"])
        for targets in ([{"retain": 1}, {"retain": 0}],
                        [{"group": "a", "ref": "C"}, {"group": "z", "ref": "A"}],
                        [{"ref": "B"}, {"ref": "A"}]):
            with self.subTest(targets=targets), self.assertRaises(GameRuleError):
                change(host, self.effect, {"targets": targets})
        self.assertEqual(before, host.item)
        host.item.targets[1] = "C"
        with self.assertRaisesRegex(GameRuleError, "disagree"):
            change(host, self.effect, None)

    def test_offer_and_commit_share_the_same_original_cardinality(self):
        schema = {"groups": [{"id": "seat", "selector": "opponent", "count": 1}]}
        host = Host(schema, ["A", "C"], {"seat": ["A", "C"]})
        for groups in ({"seat": ["A", "C"]}, {"seat": "AC"}):
            with self.subTest(groups=groups):
                with self.assertRaises(GameRuleError):
                    copy_target_public_schema(host, "B", schema, (), ["A", "C"], groups, None)
                with self.assertRaises(GameRuleError):
                    prepare_copy_targets(
                        host, actor="B", schema=schema, modes=(), source_ref=None,
                        original_targets=["A", "C"], original_groups=groups,
                        original_snapshots=host.item.context["target_snapshots"], submitted=None,
                    )
        self.assertEqual([], host.queries)

    def test_expanded_modes_cannot_drop_a_paid_branch_by_changing_bounds(self):
        schema = {"mode_count": 1, "min_modes": 1, "max_modes": 3, "modes": {
            mode: {"groups": [{"id": mode + "_target_1", "count": 1, "selector": "opponent"}],
                   "effects": [], "mechanics": []}
            for mode in ("mode_1", "mode_2", "mode_3")
        }}
        for owner in (PawprintModeBudget(), FixedRepeatableModeChoices()):
            instances = owner.selection(("mode_1", "mode_1", "mode_2"))
            expanded = owner.selected_schema(schema, instances)
            aliases = tuple(alias for alias, _ in instances)
            plan = target_plan(expanded, aliases)
            self.assertEqual([alias + "_target_1" for alias in aliases],
                             [group.group_id for group in plan.groups])
            with self.assertRaisesRegex(ValueError, "paid announcement"):
                target_plan({**expanded, "min_modes": 2}, aliases[:2])

    def test_any_number_offer_and_commit_keep_two_seats(self):
        schema = {"id": "seats", "zones": ["player"], "categories": ["player"],
                  "count_parameter": {"schema_version": 2, "parameter": "any_number", "selection": "up_to"}}
        groups = {"seats": ["A", "C"]}
        host = Host(schema, groups["seats"], groups)
        public = copy_target_public_schema(host, "B", schema, (), host.item.targets, groups, None)
        group, = public["groups"]
        self.assertEqual((2, 2), (group["min"], group["max"]))
        prepared = prepare_copy_targets(
            host, actor="B", schema=schema, modes=(), source_ref=None,
            original_targets=host.item.targets, original_groups=groups,
            original_snapshots=host.item.context["target_snapshots"], submitted=[{"ref": "C"}, {"ref": "A"}],
        )
        self.assertEqual(("C", "A"), prepared.targets)
        self.assertEqual({"C", "A"}, set(prepared.snapshots))


class PlayerWordingTests(unittest.TestCase):
    session = bound.BoundEffectProgramRuntimeTests.session
    add = bound.BoundEffectProgramRuntimeTests.add
    ready = bound.BoundEffectProgramRuntimeTests.ready
    checkpoint = bound.BoundEffectProgramRuntimeTests.checkpoint
    resolve = bound.BoundEffectProgramRuntimeTests.resolve
    replay = bound.BoundEffectProgramRuntimeTests.replay
    register_fixture_cards_on_add = True

    def test_you_draw_under_shroud_but_target_player_cannot_be_you(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        path = Path(temporary.name) / "player-wording.sqlite3"
        fixtures = ROOT / "tests/fixtures"
        build_fixture_database([
            fixtures / "bound-effect-program-cards.json",
            fixtures / "player-target-protection-cards.json",
            fixtures / "controller-life-loss-draw-cards.json",
        ], path)
        self.db = CardDatabase(path)
        self.addCleanup(self.db.close)
        self.registry = load_default_capability_registry()
        self.deck = DeckDefinition("Player wording", [
            DeckEntry("Generic Bound Commander", 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], ["Generic Bound Commander"])
        for targeted in (False, True):
            with self.subTest(targeted=targeted):
                game = self.session(2471101 + int(targeted))
                self.add(game.engine, "True Believer")
                name = "Generic Bound Draw Loss" if targeted else "Night's Whisper"
                spell = self.add(game.engine, name, zone="hand")
                action = self.ready(game, spell, {"B": 2})
                self.checkpoint(game)
                original = authoritative_state_hash(game.state)
                command = {"action_id": action["id"], "pay": "auto"}
                if targeted:
                    self.assertNotIn("A", action["target_schema"]["legal_refs"])
                    self.assertIn("C", action["target_schema"]["legal_refs"])
                    denied = game.act("pilot:A", {**command, "targets": ["A"]})
                    self.assertFalse(denied.ok)
                    self.assertEqual(original, authoritative_state_hash(game.state))
                    command["targets"] = ["C"]
                accepted = game.act("pilot:A", command)
                self.assertTrue(accepted.ok, accepted.summary)
                self.assertEqual(["C"] if targeted else [], game.state.stack[-1].targets)
                recipient = "C" if targeted else "A"
                before = len(game.state.players[recipient].zones["hand"])
                self.resolve(game)
                self.assertEqual(before + 2, len(game.state.players[recipient].zones["hand"]))
                self.assertEqual(38, game.state.players[recipient].life)
                self.assertEqual(40, game.state.players["A" if targeted else "C"].life)
                self.replay(game, load=True)


class ActivationTests(tap.InheritedNativeFixture, unittest.TestCase):
    setUpClass = classmethod(tap.ActivatedTapCostTargetNativeTests.setUpClass.__func__)
    actions = tap.ActivatedTapCostTargetNativeTests.actions
    stone_offer = tap.ActivatedTapCostTargetNativeTests.stone_offer
    assert_private_projection = tap.ActivatedTapCostTargetNativeTests.assert_private_projection

    def test_activation_requires_target_before_payment_and_pins_incarnation(self):
        game = self.session(2471103)
        stone = self.add(game.engine, tap.STONE)
        elf = self.add(game.engine, "Llanowar Elves", seat="B")
        hidden = self.add(game.engine, "Llanowar Elves", seat="D", zone="hand", ref="private-elf")
        self.add(game.engine, "Master Decoy", seat="C")
        elf.tapped = True
        self.prepare(game, mana={"C": 1})
        action = self.stone_offer(game, stone)
        self.checkpoint(game)
        self.assert_private_projection(game, hidden)
        before = authoritative_state_hash(game.state)
        command = {"action_id": action["id"], "pay": "auto"}
        for extra in ({}, {"targets": []}, {"targets": [elf.ref, elf.ref]}, {"targets": [hidden.ref]}):
            rejected = game.act("pilot:A", {**command, **extra})
            self.assertFalse(rejected.ok)
            self.assertEqual(before, authoritative_state_hash(game.state))
            self.assertFalse(game.state.cards[stone.object_id].tapped)
            self.assertEqual(1, game.state.players["A"].mana_pool["C"])
            self.assertEqual(0, len(game.commands))
        accepted = game.act("pilot:A", {**command, "targets": [elf.ref]})
        self.assertTrue(accepted.ok, accepted.summary)
        item, = game.state.stack
        self.assertEqual(("activated_ability", "A", [elf.ref]), (item.kind, item.controller, item.targets))
        snapshot = item.context["target_snapshots"][elf.ref]
        self.assertEqual(elf.object_id, snapshot["object_id"])
        self.assertEqual(elf.zone_change_counter, snapshot["zone_change_counter"])
        self.assertTrue(game.state.cards[stone.object_id].tapped)
        self.assertTrue(game.state.cards[elf.object_id].tapped)
        resumed = self.replay(game, load=True)
        self.assertEqual(snapshot, resumed.state.stack[-1].context["target_snapshots"][elf.ref])
        self.assertIsNone(self.resolve(resumed))
        self.assertFalse(resumed.state.cards[elf.object_id].tapped)
        self.assert_private_projection(resumed, hidden)
        self.replay(resumed, load=True)
