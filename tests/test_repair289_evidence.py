import unittest
from dataclasses import replace
from types import SimpleNamespace as Row
from unittest.mock import patch

from quorune.continuous_effect_model import ContinuousObjectIdentity
from quorune.destruction_replacement_options import (
    DestructionReplacementSubject, destruction_replacement_options,
)
from quorune.errors import GameRuleError
from quorune.regeneration import RegenerationSource
from quorune.rules.opponent_blight import OpponentBlightSelection
from quorune.semantic_choices.blight import BlightCompleted, blight_candidates
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.umbra_armor_model import UmbraArmorProtection
from tests import test_blight, test_collect_evidence


class RoutedTests(unittest.TestCase):
    def test_armor_instances(self):
        aura = UmbraArmorProtection("p", "refp", "p1", "B", "c", "c1", "A", 0)
        for prohibited in (False, True):
            grant = RegenerationSource(ContinuousObjectIdentity("p", "p1"),
                                       ContinuousObjectIdentity("c", "c1"), prohibited)
            subject = DestructionReplacementSubject(
                "c", "refc", "c1", "A", "A", regeneration_sources=(grant,), regeneration_shields=1,
            )

            def options(other):
                return destruction_replacement_options(
                    (subject,), (aura, other), batch_id="b", apnap_order=("A", "B"), cause="effect",
                )

            self.assertEqual(len(options(replace(aura, instance=1)).effects), 2 if prohibited else 4)
            with self.assertRaises(ValueError):
                options(aura)
            with self.assertRaises(ValueError):
                options(replace(aura, instance=1, recipient_object_id="d", recipient_logical_object_id="d1"))

    def test_registry_alias(self):
        case = test_collect_evidence.CollectEvidenceTests()
        type(case).setUpClass()
        self.addCleanup(type(case).tearDownClass)
        self.addCleanup(case.doCleanups)
        case.setUp()
        card = case.add(case.engine, "Generic Bound Body", zone="hand")
        case.prepare(case.game, mana={"W": 1})
        case.checkpoint(case.game)
        case.cast(case.game, "A", card)
        state = case.engine.state
        spell = state.stack[-1]
        offer = case.offer(spell)
        refs = offer.choice_schema("A")["legal_refs"]
        state.cards["alias"] = state.cards[spell.card_object_id]
        self.assertIsNone(case.offer(spell))
        state.cards["alias"] = state.cards[case.two.object_id]
        with self.assertRaises(GameRuleError):
            offer.submit(case.engine, "A", refs, can_exile=case.allowed)
        del state.cards["alias"]
        self.assertTrue(offer.submit(case.engine, "A", refs, can_exile=case.allowed).matches(spell))

    def test_blight_other_controller(self):
        row = Row(ref="r", logical_object_id="i", controller="B", zone="battlefield",
                  phased_out=False, types=("creature",))
        rows = [row]
        query = Row(objects=lambda **kw: rows, object=lambda *a, **kw: row,
                    active_seats=("A", "B"), counter_placement_allowed=lambda *a: True)
        completion = BlightCompleted(OpponentBlightSelection("B", "r", "i"), 1)
        self.assertIs(completion.current_creature(query), row)
        rows.append(Row(**{**vars(row), "controller": "A", "ref": "alias"}))
        self.assertIsNone(completion.current_creature(query))
        with self.assertRaises(SemanticChoiceError):
            blight_candidates(query, "B", 1)

    def test_cast_dispatch(self):
        cls = test_blight.FixedBlightRuntimeTests
        cls.setUpClass()
        self.addCleanup(cls.tearDownClass)
        case = cls()
        self.addCleanup(case.doCleanups)
        session = case.session(740102)
        engine = session.engine
        spell = case.add(engine, "Bogslither's Embrace", zone="hand")
        enemy = case.add(engine, "Generic Bound Body", seat="B")
        scout = case.add(engine, "Gladecover Scout")
        case.prepare(session, mana={"B": 1, "C": 1})
        case.checkpoint(session)
        offer = case._blight_spell_offer(session, spell)
        option = next(o for o in offer["cost_options"] if o["label"] == "Blight 1")
        command = {"action_id": offer["id"], "cost_option": option["id"],
                   "targets": [enemy.ref], "counter_cost_card": scout.ref, "pay": "auto"}
        expected = BlightCompleted(OpponentBlightSelection("A", scout.ref, scout.logical_object_id), 1)
        seen = []
        original = engine._dispatch_semantic_event

        def observe(event, context, **kwargs):
            if event == "player.blight":
                seen.append((context.copy(), engine.state.cards[scout.object_id].counters.get("-1/-1")))
            return original(event, context, **kwargs)

        with patch.object(engine, "_dispatch_semantic_event", side_effect=observe):
            self.assertFalse(session.act("pilot:A", {**command, "counter_cost_card": enemy.ref}).ok)
            self.assertEqual(seen, [])
            accepted = session.act("pilot:A", command)
            self.assertTrue(accepted.ok, accepted.summary)
        self.assertEqual(seen, [(expected.context(), 1)])
