"""Use the same Prototype source to control both sides of each selection."""

import json
import unittest

import test_prototype_rules as prototype_fixtures
from quorune.prototype_model import PROTOTYPE_ANNOTATION
from quorune.record import authoritative_state_hash
from quorune.rules.prototype import compiled_prototype_spec, prototype_cast_view


class PrototypeSelectionTests(unittest.TestCase):
    setUpClass = classmethod(prototype_fixtures.PrototypeRuntimeTests.setUpClass.__func__)
    tearDownClass = classmethod(prototype_fixtures.PrototypeRuntimeTests.tearDownClass.__func__)
    session = prototype_fixtures.PrototypeRuntimeTests.session
    add = prototype_fixtures.PrototypeRuntimeTests.add
    ready = prototype_fixtures.PrototypeRuntimeTests.ready
    checkpoint = prototype_fixtures.PrototypeRuntimeTests.checkpoint
    replay = prototype_fixtures.PrototypeRuntimeTests.replay
    resolve = prototype_fixtures.PrototypeRuntimeTests.resolve
    action = prototype_fixtures.PrototypeRuntimeTests.action

    def assert_form(self, engine, card, prototype):
        data = engine._effective_card_data(card)
        self.assertEqual(
            ("{2}{R}", 3, ["R"], "3", "2") if prototype else ("{7}", 7, [], "6", "4"),
            tuple(data[key] for key in ("mana_cost", "mana_value", "colors", "power", "toughness")),
        )
        self.assertEqual("Blitz Automaton", data["name"])
        self.assertIn("Artifact", data["type_line"])
        self.assertIn("Creature", data["type_line"])

    def test_prospective_values_are_detached_and_only_prototype_changes_price(self):
        s = self.session(719310)
        e = s.engine
        card = self.add(e, "Blitz Automaton", zone="hand")
        record = e.card_record(card)
        self.ready(s, card, {"R": 1, "C": 7})
        before = authoritative_state_hash(e.state)
        spec = compiled_prototype_spec(e, card)
        self.assertIsNotNone(spec)
        self.assertEqual(("{2}{R}", 3, 2), (spec.mana_cost, spec.power, spec.toughness))
        normal, normal_record = prototype_cast_view(e, card, record, None)
        proposed, selected = prototype_cast_view(e, card, record, "prototype")
        self.assertIs(card, normal)
        self.assertIs(record, normal_record)
        self.assertIsNot(card, proposed)
        self.assert_form(e, normal, False)
        self.assert_form(e, proposed, True)
        self.assertEqual(("Blitz Automaton", record.type_line, record.oracle_text, record.keywords),
                         (selected.name, selected.type_line, selected.oracle_text, selected.keywords))
        self.assertEqual(("{2}{R}", 3, ("R",), "3", "2"),
                         (selected.mana_cost, selected.mana_value, selected.colors, selected.power, selected.toughness))
        self.assertNotIn(PROTOTYPE_ANNOTATION, card.annotations)
        self.assertEqual(before, authoritative_state_hash(e.state))

    def test_normal_and_prototype_spell_copies_keep_only_the_selected_values(self):
        for use_prototype in (False, True):
            with self.subTest(prototype=use_prototype):
                s = self.session(719311 + use_prototype)
                e = s.engine
                card = self.add(e, "Blitz Automaton", zone="hand")
                self.ready(s, card, {"R": 1, "C": 7})
                self.checkpoint(s)
                self.assert_form(e, card, False)
                offer = self.action(s, card, use_prototype)
                self.assertEqual("{2}{R}" if use_prototype else "{7}", offer["cost"])
                command = {"action_id": offer["id"], "pay": "auto"}
                before = authoritative_state_hash(e.state)
                self.assertFalse(s.act("pilot:B", command).ok)
                self.assertEqual(before, authoritative_state_hash(e.state))
                result = s.act("pilot:A", command)
                self.assertTrue(result.ok, result.summary)
                s = self.replay(s, load=True)
                e = s.engine
                target = e.state.stack[-1]
                original = e.state.cards[target.card_object_id]
                self.assert_form(e, original, use_prototype)
                copy = e._copy_stack_item(
                    controller="B", target=target, targets=(), target_groups={},
                    reason="Prototype selection parity",
                )
                self.assertNotEqual(target.card_object_id, copy.card_object_id)
                self.assertEqual(("A", "B"), (target.controller, copy.controller))
                copied = e.state.cards[copy.card_object_id]
                self.assert_form(e, copied, use_prototype)
                self.assert_form(e, original, use_prototype)
                self.resolve(s)
                for obj, token in ((copied, True), (original, False)):
                    current = e.state.cards[obj.object_id]
                    self.assertEqual("battlefield", current.zone)
                    self.assertEqual(token, current.is_token)
                    self.assert_form(e, current, use_prototype)
                    self.assertIn("haste", e._combat_keywords(current))

    def test_permanent_copy_and_original_keep_matching_characteristics_after_replay(self):
        for use_prototype in (False, True):
            with self.subTest(prototype=use_prototype):
                s = self.session(719313 + use_prototype)
                e = s.engine
                card = self.add(e, "Blitz Automaton", zone="hand")
                copy = self.add(e, "Cackling Counterpart", zone="hand")
                self.ready(s, card, {"C": 10, "U": 2, "R": 1})
                self.checkpoint(s)
                for seat in "BCD":
                    self.assertNotIn(copy.ref, json.dumps(s.packet("pilot:" + seat, full=True)))
                action = self.action(s, card, use_prototype)
                result = s.act("pilot:A", {"action_id": action["id"], "pay": "auto"})
                self.assertTrue(result.ok, result.summary)
                self.resolve(s)
                prior = set(e.state.cards)
                action = self.action(s, copy)
                result = s.act("pilot:A", {"action_id": action["id"], "targets": [card.ref], "pay": "auto"})
                self.assertTrue(result.ok, result.summary)
                self.resolve(s)
                s = self.replay(s, load=True)
                token, = (value for key, value in s.state.cards.items()
                          if key not in prior and value.zone == "battlefield" and value.is_token)
                original = s.state.cards[card.object_id]
                self.assertNotEqual(original.logical_object_id, token.logical_object_id)
                for current in (original, token):
                    self.assert_form(s.engine, current, use_prototype)
                    self.assertIn("haste", s.engine._combat_keywords(current))

    def test_prospective_permission_uses_only_selected_cost_and_stats(self):
        from alternate_characteristic_permission import assert_exclusive_permission

        s = self.session(719315)
        card = self.add(s.engine, "Blitz Automaton", zone="exile")
        probe = self.add(s.engine, "Unsummon", zone="hand")
        self.add(s.engine, "Generic Bound Body")
        self.ready(s, probe, {"R": 1, "U": 1, "C": 7})
        assert_exclusive_permission(self, s.engine, card, (
            ({}, ("Blitz Automaton", "{7}", "6", "4")),
            ({"cast_method": "prototype"}, ("Blitz Automaton", "{2}{R}", "3", "2")),
        ))
