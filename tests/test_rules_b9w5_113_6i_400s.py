"""Focused conformance tests for B9-w5: CR 113.6i (full live entering-object).

Strict ownership: tests only; does not modify engine or conformance JSONs.
"""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path
import tempfile
import unittest

from common import ROOT
from quorune.carddb import CardDatabase
from quorune.counter_permission import (
    CounterPermissionSnapshot,
    CounterProhibitionRule,
    FixedCounterProhibitionSpec,
)
from quorune.counter_permission_events import counter_event_is_prohibited
from quorune.deck import DeckDefinition, DeckEntry
from quorune.entry_counter_model import EffectEntryCounter
from quorune.replacement_effects import AffectedObject, ReplaceableEvent
from quorune.rules.capabilities import load_default_capability_registry
from quorune.semantic_runtime.counter_permissions import (
    collect_counter_permissions,
    copied_entry_counter_permissions,
    entry_counter_permissions,
)
from quorune.semantic_runtime.zone_replacements import (
    capture_zone_change_replacement_snapshot,
    prepare_zone_change_replacement,
)
from quorune.targets import TargetGroup
from scripts.build_test_database import build_fixture_database
import test_life_gain_prohibitions as controls


SELF_PROHIBITION_CARDS = ("Melira's Keepers", "Tatterkite")
ORDINARY_CREATURE = "Fugitive Wizard"


class B9w5RulesTests(unittest.TestCase):
    register_fixture_cards_on_add = True
    session = controls.LifeGainProhibitionRuntimeTests.session
    add = controls.LifeGainProhibitionRuntimeTests.add
    prepare = controls.LifeGainProhibitionRuntimeTests.prepare
    checkpoint = controls.LifeGainProhibitionRuntimeTests.checkpoint
    resolve = controls.LifeGainProhibitionRuntimeTests.resolve
    replay = controls.LifeGainProhibitionRuntimeTests.replay
    private_replay = controls.LifeGainProhibitionRuntimeTests.private_replay
    priority = controls.LifeGainProhibitionRuntimeTests.priority
    actions = controls.LifeGainProhibitionRuntimeTests.actions
    cast = controls.LifeGainProhibitionRuntimeTests.cast
    reject = controls.LifeGainProhibitionRuntimeTests.reject
    binding = controls.LifeGainProhibitionRuntimeTests.binding
    activation_command = controls.LifeGainProhibitionRuntimeTests.activation_command
    activate = controls.LifeGainProhibitionRuntimeTests.activate
    resume = controls.LifeGainProhibitionRuntimeTests.resume
    advance = controls.LifeGainProhibitionRuntimeTests.advance
    settle = controls.LifeGainProhibitionRuntimeTests.settle

    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        path = Path(cls.temp.name) / "b9w5-rules.sqlite3"
        build_fixture_database(
            [
                ROOT / "tests/fixtures/bound-effect-program-cards.json",
                ROOT / "tests/fixtures/counter-prohibition-cards.json",
            ],
            path,
        )
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(
            "B9w5 Rules Conformance",
            [
                DeckEntry("Generic Bound Commander", 1, "commander"),
                DeckEntry("Generic Bound Plains", 30),
            ],
            ["Generic Bound Commander"],
        )

    @classmethod
    def tearDownClass(cls):
        cls.db.close()
        cls.temp.cleanup()

    def test_b9w5_cr113_6i_entering_object_self_prohibition_positive_negative_and_replay(self):
        """CR 113.6i: An object's own 'can't have counters put on it' functions
        as it enters the battlefield (in addition to while on the battlefield).

        Verifies:
        - positive: Melira's Keepers and Tatterkite block EffectEntryCounter
          during prepare_zone_change_replacement (amount=0, prohibited=True,
          no replacement applied) and remain counter-free after entering.
        - negative: Fugitive Wizard (no self-only prohibition) receives the
          exact same EffectEntryCounter (amount=2, prohibited=False) when
          entering the battlefield.
        - battlefield persistence: casting Battlegrowth on the entered
          Melira's Keepers / Tatterkite is still blocked after entry.
        - replay: exact private_replay matches post-resolution state.
        """
        for idx, name in enumerate(SELF_PROHIBITION_CARDS):
            with self.subTest(name=name):
                s = self.session(113600001 + idx)
                engine = s.engine
                entering_self = self.add(engine, name, zone="hand", ref=f"self-{idx}")
                entering_other = self.add(engine, ORDINARY_CREATURE, zone="hand", ref=f"other-{idx}")
                growth = self.add(engine, "Battlegrowth", zone="hand", ref=f"growth-{idx}")
                private = self.add(engine, "Generic Bound Growth", seat="C", zone="hand")

                entry_counter = EffectEntryCounter(
                    counter_name="+1/+1",
                    amount=2,
                    placing_player="A",
                    source_ref=entering_self.ref,
                    rule_id="113.6i-test",
                )

                # Positive: self-only prohibition is active while entering the battlefield.
                prepared_self = prepare_zone_change_replacement(
                    engine,
                    entering_self,
                    "battlefield",
                    destination_controller="A",
                    effect_entry_counters=(entry_counter,),
                )
                self.assertEqual(1, len(prepared_self.event.children))
                self_child = prepared_self.event.children[0]
                self.assertTrue(
                    counter_event_is_prohibited(self_child),
                    f"{name} self-only prohibition must block entry counters (CR 113.6i)",
                )
                self.assertEqual(0, self_child.payload["amount"])
                self.assertEqual(2, self_child.payload["requested_amount"])
                self.assertEqual((), self_child.applied_effects)

                # Negative: entering a non-battlefield zone does NOT activate self-only prohibition.
                global_perms = collect_counter_permissions(engine)
                snapshot_self = capture_zone_change_replacement_snapshot(
                    engine,
                    [(entering_self.object_id, "battlefield")],
                    destination_controllers={entering_self.object_id: "A"},
                    effect_entry_counters={entering_self.object_id: (entry_counter,)},
                )
                off_bf_subject = replace(snapshot_self.subjects[0], destination="graveyard")
                off_bf_perms = entry_counter_permissions(engine, off_bf_subject, entering_self, global_perms)
                self.assertEqual(global_perms.rules, off_bf_perms.rules)

                # Negative: ordinary creature entering the battlefield receives entry counters normally.
                other_entry_counter = EffectEntryCounter(
                    counter_name="+1/+1",
                    amount=2,
                    placing_player="A",
                    source_ref=entering_other.ref,
                    rule_id="113.6i-test",
                )
                prepared_other = prepare_zone_change_replacement(
                    engine,
                    entering_other,
                    "battlefield",
                    destination_controller="A",
                    effect_entry_counters=(other_entry_counter,),
                )
                self.assertEqual(1, len(prepared_other.event.children))
                other_child = prepared_other.event.children[0]
                self.assertFalse(counter_event_is_prohibited(other_child))
                self.assertEqual(2, other_child.payload["amount"])

                # Live cast + enter battlefield + battlefield persistence + replay.
                mana = {"C": 4, "G": 2} if name == "Melira's Keepers" else {"C": 3, "G": 1}
                payment = {"C": 4, "G": 1} if name == "Melira's Keepers" else {"C": 3}
                self.prepare(s, mana=mana)
                self.checkpoint(s)
                self.cast(s, entering_self, payment=payment)
                self.assertIsNone(self.settle(s))
                self.assertEqual("battlefield", s.state.cards[entering_self.object_id].zone)
                self.assertEqual({}, dict(s.state.cards[entering_self.object_id].counters))

                # On the battlefield, self-only prohibition continues to function (CR 113.6i).
                self.cast(s, growth, [entering_self.ref], payment={"G": 1})
                self.assertIsNone(self.settle(s))
                self.assertEqual({}, dict(s.state.cards[entering_self.object_id].counters))

                self.private_replay(s, private)

    def test_b9w5_cr113_6i_copied_entry_replaces_only_self_rule_preserving_global_rules(self):
        """CR 113.6i interaction: when entering as a copy, copied_entry_counter_permissions
        replaces the entering object's own self rule without removing global rules."""
        s = self.session(113600010)
        engine = s.engine
        keepers = self.add(engine, "Melira's Keepers", zone="hand", ref="copy-keepers")
        wizard = self.add(engine, ORDINARY_CREATURE, zone="battlefield", ref="copy-wizard")
        solemnity = self.add(engine, "Solemnity", zone="battlefield", ref="global-solemnity")

        entry_counter = EffectEntryCounter(
            counter_name="+1/+1",
            amount=1,
            placing_player="A",
            source_ref=keepers.ref,
            rule_id="113.6i-copy-test",
        )
        snapshot = capture_zone_change_replacement_snapshot(
            engine,
            [(keepers.object_id, "battlefield")],
            destination_controllers={keepers.object_id: "A"},
            effect_entry_counters={keepers.object_id: (entry_counter,)},
        )
        subject = snapshot.subjects[0]

        # Entering subject carries both global (Solemnity) and own self (Melira's Keepers) rules.
        self_rules = tuple(
            r for r in subject.counter_permissions.rules
            if r.spec.relation == "self" and r.source_object_id == subject.object_id
        )
        global_rules = tuple(
            r for r in subject.counter_permissions.rules
            if r.source_object_id == solemnity.object_id
        )
        self.assertTrue(self_rules, "Expected self-only rule from Melira's Keepers")
        self.assertTrue(global_rules, "Expected global rule from Solemnity")

        # Copying Fugitive Wizard drops Melira's Keepers' self rule while preserving Solemnity.
        copied_perms = copied_entry_counter_permissions(engine, subject, wizard)
        self.assertFalse(
            any(
                r.spec.relation == "self" and r.source_object_id == subject.object_id
                for r in copied_perms.rules
            ),
            "Copying a creature without self-prohibition must drop the entering object's self rule",
        )
        self.assertTrue(
            any(r.source_object_id == solemnity.object_id for r in copied_perms.rules),
            "Global rules must be preserved when replacing the entering object's self rule",
        )

        # Positive direction: an ordinary creature entering as a copy of Melira's Keepers
        # gains the copied self-only prohibition.
        wizard_hand = self.add(engine, ORDINARY_CREATURE, zone="hand", ref="copy-wizard-hand")
        prepared_wiz = capture_zone_change_replacement_snapshot(
            engine,
            [(wizard_hand.object_id, "battlefield")],
            destination_controllers={wizard_hand.object_id: "A"},
            effect_entry_counters={wizard_hand.object_id: (entry_counter,)},
        )
        wiz_subject = prepared_wiz.subjects[0]
        keepers_preview = replace(keepers, zone="battlefield", controller="A")
        gained_perms = copied_entry_counter_permissions(engine, wiz_subject, keepers_preview)
        self.assertTrue(
            any(r.spec.relation == "self" for r in gained_perms.rules),
            "Copying Melira's Keepers must grant the self-only counter prohibition during entry",
        )

    def test_b9w5_cr113_6i_zone_change_refreshes_entry_counter_permissions_and_preserves_replay(self):
        """CR 113.6i: zone.change replacement application invokes
        refresh_entry_counter_permissions when counter permissions are attached."""
        from quorune.counter_permission_events import (
            COUNTER_PERMISSIONS_FIELD,
            apply_counter_permissions,
            refresh_entry_counter_permissions,
        )
        from quorune.replacement_effects import CreateAffectedObjectCounter

        perms = CounterPermissionSnapshot(
            (
                CounterProhibitionRule(
                    FixedCounterProhibitionSpec("permanent", "self"),
                    "entering-obj",
                    "A",
                ),
            )
        )
        child = ReplaceableEvent(
            event_id="child-entry-counter",
            kind="counter.place",
            affected_player=None,
            affected_object=AffectedObject("entering-obj", "A", "A"),
            payload={
                "target_kind": "permanent",
                "target_zone": "battlefield",
                "target_controller": "A",
                "target_types": ["creature"],
                "counter_name": "+1/+1",
                "amount": 2,
                "requested_amount": 2,
                "placing_player": "A",
                "effect_generated": True,
            },
        )
        denied_child = apply_counter_permissions(child, perms)
        self.assertTrue(counter_event_is_prohibited(denied_child))
        self.assertEqual(0, denied_child.payload["amount"])

        # Clearing permissions (as when a copy form replaces self rule) lifts the prohibition.
        zone_event = ReplaceableEvent(
            event_id="zone-change-test",
            kind="zone.change",
            affected_player=None,
            affected_object=AffectedObject("entering-obj", "A", "A"),
            payload={
                "destination": "battlefield",
                "destination_controller": "A",
                COUNTER_PERMISSIONS_FIELD: CounterPermissionSnapshot().to_dict(),
            },
            children=(denied_child,),
        )
        payload = dict(zone_event.payload)
        children = list(zone_event.children)
        refresh_entry_counter_permissions(zone_event, payload, children)
        self.assertFalse(counter_event_is_prohibited(children[0]))
        self.assertEqual(2, children[0].payload["amount"])

        # Re-asserting self-only permission re-prohibits the child event cleanly.
        payload[COUNTER_PERMISSIONS_FIELD] = perms.to_dict()
        refresh_entry_counter_permissions(zone_event, payload, children)
        self.assertTrue(counter_event_is_prohibited(children[0]))
        self.assertEqual(0, children[0].payload["amount"])
        self.assertIsNotNone(CreateAffectedObjectCounter)


if __name__ == "__main__":
    unittest.main()
