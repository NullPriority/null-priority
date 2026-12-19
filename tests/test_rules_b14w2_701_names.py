from __future__ import annotations

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.amass import FixedAmassSpec
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.effect_runtime.zones_and_attachments import _apply_attach
from quorune.model import CardInstance
from quorune.permanent_transform import transform_permanent
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.semantic_choices.amass import (
    AMASS_COMPLETED,
    AmassCompletion,
    commit_amass_completion,
)
from quorune.tap_state import set_permanent_tapped, untap_permanent
from scripts.build_test_database import build_fixture_database
import test_bounded_hand_casts as hand_cast


SLICER_FRONT = "Slicer, Hired Muscle"
SLICER_BACK = "Slicer, High-Speed Antagonist"
SLICER_CARD = SLICER_FRONT + " // " + SLICER_BACK


class RulesB14W2Tests(InheritedNativeFixture, unittest.TestCase):
    register_fixture_cards_on_add = False

    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "b14w2_rules.sqlite3"
        fixtures = ROOT / "tests/fixtures"
        build_fixture_database(
            [
                fixtures / "bound-effect-program-cards.json",
                fixtures / "fixed-attachment-actions-cards.json",
            ],
            path,
        )
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(
            "Rules B14-w2",
            [
                DeckEntry("Generic Bound Commander", 1, "commander"),
                DeckEntry("Generic Bound Plains", 30),
            ],
            ["Generic Bound Commander"],
        )

    @classmethod
    def tearDownClass(cls):
        cls.db.close()
        cls.temporary.cleanup()

    def test_b14w2_701_3b_attach_noop_for_illegal_same_and_non_attachment(self):
        game = self.session(7010302)
        engine = game.engine

        equipment = self.add(engine, "Entry Harness Fixture", ref="b14w2-equip")
        creature = self.add(engine, "Generic Bound Body", ref="b14w2-bear")
        land = self.add(engine, "Generic Bound Plains", ref="b14w2-plains")
        other_creature = self.add(engine, "Generic Bound Commander", ref="b14w2-other-creature")

        # Attach Equipment legally to creature first.
        first = _apply_attach(
            engine,
            {"op": "attach", "source": equipment.ref, "target": creature.ref},
            actor="A",
            operation="attach",
            reason="b14w2_setup",
        )
        self.assertEqual(creature.ref, first)
        self.assertEqual(creature.object_id, equipment.attached_to)
        self.assertIn(equipment.object_id, creature.attachments)
        ts_after_first = equipment.zone_timestamp
        events_after_first = len(engine.state.events)

        # 1. Illegal destination (Equipment -> land): does not move.
        illegal = _apply_attach(
            engine,
            {"op": "attach", "source": equipment.ref, "target": land.ref},
            actor="A",
            operation="attach",
            reason="b14w2_illegal",
        )
        self.assertIsNone(illegal)
        self.assertEqual(creature.object_id, equipment.attached_to)
        self.assertNotIn(equipment.object_id, land.attachments)
        self.assertEqual(ts_after_first, equipment.zone_timestamp)

        # 2. Already attached to the same object: does nothing (same timestamp, no new attach event).
        events_before_same = len(engine.state.events)
        same = _apply_attach(
            engine,
            {"op": "attach", "source": equipment.ref, "target": creature.ref},
            actor="A",
            operation="attach",
            reason="b14w2_same",
        )
        self.assertEqual(creature.ref, same)
        self.assertEqual(creature.object_id, equipment.attached_to)
        self.assertEqual(ts_after_first, equipment.zone_timestamp)
        self.assertEqual(events_before_same, len(engine.state.events))
        self.assertGreaterEqual(len(engine.state.events), events_after_first)

        # 3. Non-Aura / non-Equipment / non-Fortification object: does nothing and doesn't move.
        before_hash = authoritative_state_hash(engine.state)
        non_attach = _apply_attach(
            engine,
            {"op": "attach", "source": other_creature.ref, "target": creature.ref},
            actor="A",
            operation="attach",
            reason="b14w2_non_attach",
        )
        self.assertIsNone(non_attach)
        self.assertIsNone(other_creature.attached_to)
        self.assertNotIn(other_creature.object_id, creature.attachments)
        self.assertEqual(before_hash, authoritative_state_hash(engine.state))

    def test_b14w2_701_26a_tap_only_taps_untapped_permanent(self):
        game = self.session(7012601)
        engine = game.engine
        bear = self.add(engine, "Generic Bound Body", ref="b14w2-tap-bear")
        self.assertFalse(bear.tapped)

        result = set_permanent_tapped(engine, bear.ref, tapped=True, actor="A", reason="b14w2_tap")
        self.assertEqual(bear.ref, result)
        self.assertTrue(bear.tapped)
        events_after_tap = len(engine.state.events)
        hash_after_tap = authoritative_state_hash(engine.state)

        result_again = set_permanent_tapped(engine, bear.ref, tapped=True, actor="A", reason="b14w2_tap_again")
        self.assertEqual(bear.ref, result_again)
        self.assertTrue(bear.tapped)
        self.assertEqual(events_after_tap, len(engine.state.events))
        self.assertEqual(hash_after_tap, authoritative_state_hash(engine.state))

    def test_b14w2_701_26b_untap_only_untaps_tapped_permanent(self):
        game = self.session(7012602)
        engine = game.engine
        bear = self.add(engine, "Generic Bound Body", ref="b14w2-untap-bear")
        bear.tapped = True

        changed = untap_permanent(engine, bear, actor="A", reason="b14w2_untap")
        self.assertTrue(changed)
        self.assertFalse(bear.tapped)
        events_after_untap = len(engine.state.events)
        hash_after_untap = authoritative_state_hash(engine.state)

        changed_again = untap_permanent(engine, bear, actor="A", reason="b14w2_untap_again")
        self.assertFalse(changed_again)
        self.assertFalse(bear.tapped)
        self.assertEqual(events_after_untap, len(engine.state.events))
        self.assertEqual(hash_after_untap, authoritative_state_hash(engine.state))

    def test_b14w2_701_47b_amass_completes_with_no_army_or_zero_amount(self):
        game = self.session(7014702)
        engine = game.engine
        dispatched = []
        original_dispatch = type(engine)._dispatch_semantic_event

        def spy(host, event, context, **kwargs):
            if event == "player.amasses":
                dispatched.append(dict(context))
            return original_dispatch(host, event, context, **kwargs)

        with patch.object(type(engine), "_dispatch_semantic_event", autospec=True, side_effect=spy):
            # Case 1: no Army remains after preparation (army=None)
            completion_no_army = AmassCompletion(
                actor="A",
                stack="stack:1",
                spec=FixedAmassSpec(subtype="Orc", amount=2),
                army=None,
                army_object_id=None,
                army_logical_object_id=None,
            )
            commit_amass_completion(engine, completion_no_army.record())

            # Case 2: Army chosen, 0 counters placed (amount=0)
            bear = self.add(engine, "Generic Bound Body", ref="b14w2-amass-army")
            completion_zero = AmassCompletion(
                actor="A",
                stack="stack:2",
                spec=FixedAmassSpec(subtype="Zombie", amount=0, allow_zero=True),
                army=bear.ref,
                army_object_id=bear.object_id,
                army_logical_object_id=bear.logical_object_id,
            )
            commit_amass_completion(engine, completion_zero.record())

        self.assertEqual(2, len(dispatched))
        self.assertEqual(
            (None, "Orc", 2),
            (dispatched[0]["army"], dispatched[0]["subtype"], dispatched[0]["amount"]),
        )
        self.assertEqual(
            (bear.ref, "Zombie", 0),
            (dispatched[1]["army"], dispatched[1]["subtype"], dispatched[1]["amount"]),
        )
        amass_logs = [ev for ev in engine.state.events if ev.code == AMASS_COMPLETED]
        self.assertEqual(2, len(amass_logs))


class RulesB14W2SlicerDelayedConversionTests(InheritedNativeFixture, unittest.TestCase):
    start = hand_cast.BoundedHandCastRuntimeTests.start

    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "b14w2_slicer.sqlite3"
        fixtures = ROOT / "tests/fixtures"
        build_fixture_database(
            [
                fixtures / "slicer-hired-muscle-cards.json",
                fixtures / "bound-effect-program-cards.json",
                fixtures / "bounded-hand-cast-cards.json",
                fixtures / "damage-triggered-extra-combat-cards.json",
                fixtures / "delayed-object-action-cards.json",
            ],
            path,
        )
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(
            "Slicer b14w2 delayed conversion",
            [DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 30)],
            ["Isamaru, Hound of Konda"],
        )

    @classmethod
    def tearDownClass(cls):
        cls.db.close()
        cls.temporary.cleanup()

    def test_b14w2_701_28f_delayed_conversion_rejects_post_placement_change_and_replays(self):
        game = self.session(70128099)
        source = self.add(game.engine, SLICER_CARD, zone="hand", ref="b14w2-slicer")
        self.assert_closed(game, source)
        game.state.config.semantic_policy = "trusted_only"
        self.prepare(game, mana={"C": 2, "R": 1})
        self.checkpoint(game)

        self.priority(game, "A")
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        choices = [
            (action, price)
            for action in actions
            if action.get("card") == source.ref or action["id"] == "cast:" + source.ref
            for price in action.get("cost_options", ())
            if price["id"] == "more_than_meets_the_eye"
        ]
        (action, price), = choices
        res = game.act("pilot:A", {"action_id": action["id"], "cost_option": price["id"], "pay": "auto", "face": action["face"]})
        self.assertTrue(res.ok, res.summary)
        self.assertIsNone(self.resolve(game))

        self.until(
            game,
            lambda g: g.state.active_player == "A"
            and g.state.pending_decision is not None
            and g.state.pending_decision.kind == "combat.attackers",
        )
        res = game.act("pilot:A", {"action_id": "attack", "attackers": {source.ref: "B"}})
        self.assertTrue(res.ok, res.summary)

        # Wait until delayed trigger is placed on the stack at end of combat.
        self.until(
            game,
            lambda g: g.state.step == "end_combat"
            and len(g.state.stack) == 1
            and g.state.pending_decision is not None
            and g.state.pending_decision.kind == "priority",
        )
        current = game.state.cards[source.object_id]
        epoch = current.transform_count
        item, = game.state.stack
        effect, = item.context["dynamic_effects"]
        self.assertEqual(("convert", epoch), (effect["action"], effect["expected_transform_count"]))

        # Two intervening transforms AFTER stack placement return it to SLICER_BACK
        # with transform_count = epoch + 2; delayed conversion must still ignore it.
        for offset in range(2):
            self.assertIsNotNone(
                transform_permanent(
                    game.engine,
                    current,
                    expected_transform_count=epoch + offset,
                    day_night_instruction=False,
                )
            )
        self.assertEqual((SLICER_BACK, epoch + 2), (current.active_face, current.transform_count))

        self.assertIsNone(self.resolve(game))
        after = game.state.cards[source.object_id]
        self.assertEqual((SLICER_BACK, epoch + 2), (after.active_face, after.transform_count))


if __name__ == "__main__":
    unittest.main()
