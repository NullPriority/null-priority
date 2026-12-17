"""CR 115.9 and 115.9c across cast triggers, stack predicates and redirects."""

import json
import unittest
from copy import deepcopy
from types import SimpleNamespace

from common import make_rules_fixture_session
from inherited_composition_fixture import InheritedNativeFixture
import test_cast_target_copy as cast_fixture
from quorune.errors import GameRuleError
from quorune.model import CardInstance, StackItem
from quorune.record import authoritative_state_hash
from quorune.rules import cast_creature_set_spell_copy as creature_set
from quorune.rules import cast_source_spell_copy as fixed_source
from quorune.rules import cast_target_copy as token
from quorune.selection.target_query import TargetSlotQuery, target_snapshot
from quorune.stack_spell_targeting import StackSpellTargetPredicate as Predicate
from quorune.stack_target_change_model import (
    ANNOUNCED_STACK_TARGET, SINGLE_ANNOUNCED_STACK_TARGET, STACK_SPELL_CONTROL_CONTEXT,
    StackSpellControlHistory, matches_announced_stack_target, matches_single_announced_stack_target,
)
from quorune.target_predicates import target_predicate_matches
from quorune.token_copy_references import COPY_REFERENCE_CONTEXT


class CastSubjectTests(unittest.TestCase):
    def setUp(self):
        self.body = CardInstance("obj", "b", "id", "Body", "A", "A", "battlefield")
        self.source = CardInstance("src", "s", "id2", "Source", "A", "A", "battlefield")
        card = CardInstance("spell", "c", "id3", "Cast", "A", "A", "stack")
        self.spell = StackItem("id-1", "spell-ref", "spell", "A", "Cast", card_object_id=card.object_id)
        self.seats = ["A", "B", "C"]
        self.current_type = "Creature"
        self.host = SimpleNamespace(
            state=SimpleNamespace(
                players=dict.fromkeys(self.seats), active_seats=lambda: self.seats,
                cards={c.object_id: c for c in (self.body, self.source, card)}, stack=[self.spell],
            ),
            _effective_card_data=lambda c: {"type_line": self.current_type},
            _type_parts=lambda line: (set(line.lower().split()), set(), set()),
        )
        self.event = {
            "event": "spell.cast", "controller": "A", "stack": self.spell.ref,
            "logical_object_id": card.logical_object_id, "types": ["instant"],
        }

    def announce(self, *refs):
        self.event["targets"] = list(refs)
        self.spell.targets = list(refs)
        self.spell.context = {
            "target_groups": {str(i): [ref] for i, ref in enumerate(refs)},
            "target_snapshots": {ref: target_snapshot(self.host, ref) for ref in refs},
        }

    def matches(self, predicate, *, item=None, category="spell", zone="stack"):
        return target_predicate_matches(
            self.host, SimpleNamespace(predicate=getattr(predicate, "value", predicate)),
            {"zone": zone, "category": category, "stack_item": item or self.spell},
            types={"instant"}, supertypes=set(), colors=set(), derived={}, controller="A",
        )

    def token_matches(self):
        return token.cast_target_copy_condition_holds(
            self.host, token.cast_target_copy_condition(), self.event, self.source,
        )

    def test_one_incarnation_twice_reaches_all_three_cast_conditions(self):
        self.announce("b", "b")
        self.assertFalse(matches_single_announced_stack_target(self.spell))
        self.assertTrue(self.matches(Predicate.CREATURE))
        self.assertTrue(self.token_matches())
        self.assertTrue(fixed_source.source_cast_copy_condition_holds(
            self.host, fixed_source.source_cast_copy_condition(), self.event, self.source,
        ))
        self.assertFalse(fixed_source.source_cast_copy_condition_holds(
            self.host, fixed_source.source_cast_copy_condition(), self.event, self.body,
        ))
        scope = creature_set.ABILITY_CONTROLLER
        condition = creature_set.cast_creature_set_copy_condition(scope)
        self.assertEqual(scope, creature_set.cast_creature_set_copy_condition_value(
            self.host, condition, self.event, self.body,
        ))
        self.assertIsNone(creature_set.cast_creature_set_copy_condition_value(
            self.host, condition, self.event, self.source,
        ))
        self.body.controller = "C"
        self.assertFalse(self.token_matches())
        self.assertTrue(self.matches(Predicate.CREATURE))
        self.assertFalse(self.matches(Predicate.CONTROLLED_ARTIFACT_OR_CREATURE))
        self.body.controller = "A"
        self.current_type = "Artifact"
        self.assertTrue(self.token_matches())
        self.assertFalse(self.matches(Predicate.CREATURE))
        self.assertTrue(self.matches(Predicate.CONTROLLED_ARTIFACT_OR_CREATURE))
        self.current_type = "Land"
        self.assertFalse(self.token_matches())
        self.assertFalse(self.matches(Predicate.CONTROLLED_ARTIFACT_OR_CREATURE))

    def test_two_selected_with_one_departed_is_never_only(self):
        for second in ("s", "C"):
            with self.subTest(second=second):
                self.announce("b", second)
                if second == "s":
                    self.source.zone = "graveyard"
                    self.source.zone_change_counter += 1
                else:
                    self.seats.remove("C")
                self.spell.context["targets_revalidated"] = True
                self.spell.targets = ["b", None]
                self.assertTrue(self.matches(Predicate.CREATURE))
                self.assertFalse(self.matches(Predicate.PLAYER))
                self.assertFalse(self.token_matches())
                self.assertFalse(matches_single_announced_stack_target(self.spell))
                self.assertIsNone(token.sole_cast_target(self.host, self.event))
                self.assertFalse(TargetSlotQuery.for_item(self.spell).matches_only(
                    self.host, lambda subject: subject is self.body,
                ))

    def test_masked_slots_use_live_characteristics_without_blink_fallback(self):
        self.announce("b", "b")
        self.spell.context["targets_revalidated"] = True
        self.spell.targets = [None, None]
        self.assertTrue(self.token_matches())
        self.assertTrue(self.matches(Predicate.CREATURE))
        self.body.phased_out = True
        self.assertFalse(self.token_matches())
        self.body.phased_out = False
        self.body.zone_change_counter += 2
        self.assertFalse(self.token_matches())
        self.assertFalse(self.matches(Predicate.CREATURE))
        self.assertEqual(2, TargetSlotQuery.for_item(self.spell).count)
        self.announce("b", "b")
        self.assertTrue(self.token_matches())

    def test_stale_event_or_inconsistent_identity_never_matches(self):
        self.announce("b")
        self.assertTrue(self.token_matches())
        self.assertFalse(self.matches(Predicate.CREATURE, item=deepcopy(self.spell)))
        self.assertFalse(self.matches(Predicate.CREATURE, category="ability"))
        for change in ({"stack": "different"}, {"controller": "B"}, {"targets": ["b", "b"]},
                       {"logical_object_id": "spell@999"}, {"targets": []}, {"targets": [None]}):
            with self.subTest(change=change):
                self.assertIsNone(token.sole_cast_target(self.host, {**self.event, **change}))
        snapshots = self.spell.context["target_snapshots"]
        original = snapshots["b"]
        for change in ({"ref": "wrong"}, {"category": "card"}, {"object_id": "src"},
                       {"zone_change_counter": False}, {"zone_change_counter": None}):
            with self.subTest(change=change):
                snapshots["b"] = {**original, **change}
                self.assertFalse(self.token_matches())
                self.assertTrue(matches_single_announced_stack_target(self.spell))

    def test_partial_group_cannot_shrink_announcement_to_a_single_match(self):
        self.announce("b", "s")
        self.spell.context["targets_revalidated"] = True
        self.spell.targets = ["b", None]
        for groups in ({"0": ["b"]}, {"0": ["b"], "1": "s"}, {"0": ["b"], "1": [None]}):
            with self.subTest(groups=groups):
                self.spell.context["target_groups"] = groups
                with self.assertRaises(GameRuleError):
                    matches_single_announced_stack_target(self.spell)
                with self.assertRaises(GameRuleError):
                    self.matches(Predicate.CREATURE)

    def test_reordered_groups_preserve_the_multiset_but_forged_counts_fail(self):
        self.announce("b", "s", "s")
        self.spell.context["targets_revalidated"] = True
        self.spell.context["target_groups"] = {"second": ["s", "s"], "first": ["b"]}
        self.spell.targets = ["b", None, "s"]
        self.assertTrue(self.matches(ANNOUNCED_STACK_TARGET))
        self.assertFalse(self.matches(SINGLE_ANNOUNCED_STACK_TARGET))
        selected = TargetSlotQuery.for_item(self.spell)
        self.assertCountEqual(["b", "s", "s"], selected.refs)
        self.assertFalse(selected.matches_only(self.host, lambda subject: True))
        self.spell.targets = ["b", None, "b"]
        with self.assertRaises(GameRuleError):
            self.matches(ANNOUNCED_STACK_TARGET)

    def test_count_and_current_dispatch_on_live_spell_or_ability_rows(self):
        self.announce("A", "A")
        self.assertTrue(self.matches(ANNOUNCED_STACK_TARGET))
        self.assertFalse(self.matches(SINGLE_ANNOUNCED_STACK_TARGET))
        self.assertTrue(self.matches(Predicate.PLAYER))
        self.assertTrue(TargetSlotQuery.for_item(self.spell).matches_only(self.host, lambda p: p == "A"))
        for predicate in (ANNOUNCED_STACK_TARGET, Predicate.PLAYER):
            self.assertFalse(self.matches(predicate, category="ability"))
            self.assertFalse(self.matches(predicate, zone="hand"))
            self.assertFalse(self.matches(predicate, item=deepcopy(self.spell)))
        self.spell.kind = "activated_ability"
        self.spell.card_object_id = None
        self.spell.controller = "B"
        mixed = Predicate.STACK_CONTROLLER_OR_CONTROLLED_CREATURE
        self.assertFalse(self.matches(Predicate.PLAYER, category="ability"))
        self.assertTrue(self.matches(mixed, category="ability"))
        self.announce("A")
        self.seats.remove("A")
        self.assertTrue(self.matches(SINGLE_ANNOUNCED_STACK_TARGET, category="ability"))
        self.assertFalse(self.matches(mixed, category="ability"))
        self.assertFalse(TargetSlotQuery.for_item(self.spell).matches_only(self.host, lambda p: True))
        self.announce()
        self.assertFalse(self.matches(ANNOUNCED_STACK_TARGET, category="ability"))

    def test_trigger_reference_uses_cast_selections_even_when_controller_changes(self):
        self.announce("b", "b")
        trigger = StackItem("tr", "trigger", "triggered_ability", "B", "Copy", context=deepcopy(self.event))
        reference = {
            "ref": "b", "zone": "battlefield", "object_id": self.body.object_id,
            "logical_object_id": self.body.logical_object_id,
        }
        self.announce("s", "s")
        self.assertIsNone(token.sole_cast_target(self.host, trigger.context))
        self.assertIs(self.source, token.sole_cast_target(self.host, self.event))
        token.validate_cast_target_copy_reference(trigger, reference)
        with self.assertRaises(ValueError):
            token.validate_cast_target_copy_reference(trigger, {
                **reference, "ref": "s", "object_id": self.source.object_id,
                "logical_object_id": self.source.logical_object_id,
            })
        for malformed in ([], ["b", "s"], ["b", None], "bb", {"ref": "b"}):
            with self.subTest(selection=malformed):
                trigger.context["targets"] = malformed
                with self.assertRaises(ValueError):
                    token.validate_cast_target_copy_reference(trigger, reference)

    def test_count_only_projection_never_manufactures_a_current_subject(self):
        row = SimpleNamespace(kind="triggered_ability", targets=["A"])
        self.assertTrue(matches_single_announced_stack_target(row))
        self.assertTrue(matches_announced_stack_target(row))
        self.assertFalse(TargetSlotQuery.for_item(row).matches_only(self.host, lambda p: True))
        row.targets.clear()
        self.assertFalse(matches_announced_stack_target(row))

    def test_target_snapshot_keeps_copy_ownership_after_control_changes(self):
        self.spell.kind = "spell_copy"
        self.spell.card_object_id = None
        self.spell.controller = "C"
        history = StackSpellControlHistory("A").acquire("B").acquire("C")
        self.spell.context[STACK_SPELL_CONTROL_CONTEXT] = history.to_dict()
        snapshot = target_snapshot(self.host, self.spell.ref)
        self.assertEqual(("A", "C"), (snapshot["owner"], snapshot["controller"]))
        self.spell.kind = "activated_ability"
        self.spell.context.clear()
        self.assertEqual("C", target_snapshot(self.host, self.spell.ref)["owner"])

    def test_emblem_is_never_a_command_zone_card_even_for_legacy_snapshots(self):
        self.body.zone = "command"
        self.announce("b")
        self.assertEqual([self.body], list(TargetSlotQuery.for_item(self.spell).current(self.host)))
        self.body.object_kind = "emblem"
        self.assertEqual("emblem", target_snapshot(self.host, "b")["category"])
        self.assertEqual([], list(TargetSlotQuery.for_item(self.spell).current(self.host)))
        self.announce("b")
        self.assertEqual([], list(TargetSlotQuery.for_item(self.spell).current(self.host)))


class RedirectSubjectTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cast_fixture.CastTargetCopyTests.setUpClass.__func__(cls)

    def test_redirect_recomputes_distinct_identity_without_rewriting_cast_trigger(self):
        for split in (True, False):
            with self.subTest(split=split):
                game = make_rules_fixture_session(
                    self.db, self.deck, self.deck, players=3, seed=11590930 + int(split),
                )
                source = self.add(game.engine, "Vesuvan Duplimancy")
                first = self.add(game.engine, "Grizzly Bears", ref="original-target")
                second = self.add(game.engine, "Hill Giant", ref="redirect-target")
                glory = self.add(game.engine, "Martial Glory", zone="hand")
                redirect = self.add(game.engine, "Redirect", seat="C", zone="hand")
                secret = self.add(game.engine, "Giant Growth", seat="B", zone="hand", ref="hidden-growth")
                self.prepare(game, mana={"R": 1, "W": 1})
                game.state.players["C"].mana_pool.update({"U": 2})
                self.checkpoint(game)
                before = [first.ref, first.ref if split else second.ref]
                after = [first.ref if split else second.ref, second.ref]
                self.cast_for(game, "A", glory, before)
                original, = (item for item in game.state.stack if item.card_object_id == glory.object_id)
                self.assertEqual(int(split), self.trigger_count(game, source))
                self.assertFalse(matches_single_announced_stack_target(original))
                self.assertEqual(split, TargetSlotQuery.for_item(original).matches_only(
                    game.engine, lambda body: body.ref == first.ref,
                ))
                self.cast_for(game, "C", redirect, [original.ref])
                pending = self.resolve(game)
                self.assertEqual(("semantic.choice", ["C"]), (pending.kind, pending.actors))
                game = self.replay(game, load=True)
                digest = authoritative_state_hash(game.state)
                for seat, targets in (("A", after), ("C", after[:1]), ("C", [first.ref, secret.ref])):
                    denied = game.act("pilot:" + seat, {"action_id": "choose", "targets": targets})
                    self.assertFalse(denied.ok)
                    self.assertEqual(digest, authoritative_state_hash(game.state))
                for viewer in "AC":
                    self.assertNotIn(secret.ref, json.dumps(game.packet("pilot:" + viewer, full=True)))
                self.assertIn(secret.ref, json.dumps(game.packet("pilot:B", full=True)))
                result = game.act("pilot:C", {"action_id": "choose", "targets": after})
                self.assertTrue(result.ok, result.summary)
                replayed = self.replay(game, load=True)
                self.assertEqual(authoritative_state_hash(game.state), authoritative_state_hash(replayed.state))
                for session in (game, replayed):
                    spell, = (item for item in session.state.stack if item.ref == original.ref)
                    selected = TargetSlotQuery.for_item(spell)
                    self.assertEqual(tuple(after), selected.refs)
                    self.assertEqual(2, selected.count)
                    self.assertFalse(matches_single_announced_stack_target(spell))
                    self.assertEqual(after, [body.ref for body in selected.current(session.engine)])
                    self.assertEqual(not split, selected.matches_only(
                        session.engine, lambda body: body.logical_object_id == second.logical_object_id,
                    ))
                    triggers = [item for item in session.state.stack if item.kind == "triggered_ability"
                                and item.source_object_id == source.object_id]
                    self.assertEqual(int(split), len(triggers))
                    if split:
                        trigger, = triggers
                        self.assertEqual(before, list(trigger.context["targets"]))
                        retained = trigger.context[COPY_REFERENCE_CONTEXT]["event_object"]
                        self.assertEqual(first.logical_object_id, retained["logical_object_id"])
                    for viewer in "AC":
                        self.assertNotIn(secret.ref, json.dumps(session.packet("pilot:" + viewer, full=True)))
                self.assertIsNone(self.resolve(game))
                tokens = [c for c in game.state.cards.values() if c.is_token and c.zone == "battlefield"]
                self.assertEqual(int(split), len(tokens))
                if split:
                    self.assertEqual("Grizzly Bears", game.engine._effective_card_data(tokens[0])["name"])
                self.replay(game, load=True)
