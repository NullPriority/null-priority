"""Grouped Bestow and two-sided zone exchanges through their engine owners."""
import unittest
from unittest.mock import patch

from engine_advance_support import resolve_top_stack_item

import test_bestow_rules as bestow
from quorune.continuous_effect_model import ContinuousObjectIdentity
from quorune.errors import GameRuleError, StateInvariantError
from quorune.hand_library_redraw_model import HandLibraryArrivalOrder
from quorune.model import StackItem
from quorune.phasing import commit_untap_phasing, phase_out_permanent, plan_untap_phasing
from quorune.record import authoritative_state_hash
from quorune.rules.zone_exchange import ZoneExchangePlan
from quorune.selection.storm import StormCompletionContext
from quorune.storm import STORM_SEMANTIC_KEY, spell_copy_template


class ExchangeAndBestowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        fixture = bestow.FixedManaBestowRuntimeTests
        fixture.setUpClass()
        cls.addClassCleanup(fixture.tearDownClass)
        cls.runtime = fixture()

    def grouped(self, *, bestowed=True):
        session = self.runtime.session(2470701)
        engine = session.engine
        spell = self.runtime.add_card(engine, "Leafcrown Dryad")
        target = self.runtime.add_target(engine)
        if bestowed:
            self.runtime.cast_bestow(engine, spell, target)
        else:
            self.runtime.prepare_main(engine)
            engine.state.players["B"].mana_pool.update({"C": 1, "G": 1})
            engine._cast("B", {"card": spell.ref, "targets": [], "pay": "manual",
                               "payment": {"C": 1, "G": 1}})
        original = engine.state.stack[-1]
        template = spell_copy_template(engine, original, engine.semantics.get(original.semantic_key))
        # Inject only the occurrence. Grouped copy selection and publication
        # must use the same template as the trigger owner.
        ref = engine._next_ref("S")
        trigger = StackItem(
            stack_id=engine._stable_runtime_id("stack", ref), ref=ref, kind="triggered_ability",
            controller="B", label="Grouped copy", semantic_key=STORM_SEMANTIC_KEY,
            source_object_id=spell.object_id, visibility=list(engine.seats),
            context={"copy_template": template, "copy_count": 1},
        )
        engine.state.stack.append(trigger)
        return session, original, target, StormCompletionContext("B", {}, trigger, 1, template)

    def test_grouped_copy_retains_bestow_through_publication_and_phase_return(self):
        session, original, target, context = self.grouped()
        engine = session.engine
        before = dict(engine.state.players["B"].mana_pool)
        copies = engine._build_storm_copies(context)
        copy, = copies
        self.assertIsNone(copy.card_object_id)
        self.assertEqual("bestow", copy.context["cost_option"])
        self.assertIsNot(original.context["cast_option_effects"], copy.context["cast_option_effects"])
        self.assertIsNot(context.template["target_schema_override"], copy.context["target_schema_override"])
        engine._commit_storm_copies(context, copies)
        self.assertNotEqual(original.card_object_id, copy.card_object_id)
        self.runtime.assert_stack_form(engine, copy, bestowed=True)
        self.assertEqual(before, engine.state.players["B"].mana_pool)
        resolve_top_stack_item(engine)
        token = engine.state.cards[copy.card_object_id]
        self.assertTrue(token.is_token)
        self.assertEqual(target.object_id, token.attached_to)
        self.assertIn(token.object_id, target.attachments)
        resolve_top_stack_item(engine)
        identity = ContinuousObjectIdentity(token.object_id, token.logical_object_id)
        phase_out_permanent(engine, identity, actor="B", reason="direct")
        engine.move_card(target.object_id, "graveyard")
        self.assertTrue(token.annotations.get("bestowed"))
        self.assertIn(identity, commit_untap_phasing(engine, plan_untap_phasing(engine, "B")))
        self.assertIsNone(token.attached_to)
        self.assertNotIn("bestowed", token.annotations)
        self.assertIn("creature", engine._type_parts(engine._effective_card_data(token)["type_line"])[0])
        self.runtime.assert_bestow_replay(session, token)

    def test_corrupt_grouped_bestow_cannot_allocate_a_copy(self):
        session, original, _, context = self.grouped()
        engine = session.engine
        context.template["cast_option_effects"][0]["op"] = "draw"
        before = authoritative_state_hash(engine.state)
        with self.assertRaises(StateInvariantError):
            engine._build_storm_copies(context)
        self.assertEqual(before, authoritative_state_hash(engine.state))
        self.assertEqual("bestow_prepare", original.context["cast_option_effects"][0]["op"])

    def test_two_sided_exchange_rejects_redirect_even_with_full_result_count(self):
        engine = self.runtime.session(2470702).engine
        left, right = engine.state.players["A"].zones["hand"][:2]
        engine.move_card(right, "exile")
        plan = ZoneExchangePlan.hand_and_exile(engine.state, "A", (left,), (right,))
        move = engine._move_cards_simultaneously
        for index in (0, 1):
            def redirect(changes, **kwargs):
                batch = list(changes)
                batch[index] = (batch[index][0], "graveyard")
                return move(batch, **kwargs)

            before = authoritative_state_hash(engine.state)
            with patch.object(engine, "_move_cards_simultaneously", side_effect=redirect):
                self.assertFalse(plan.commit(engine, reason="redirected"))
            self.assertEqual(before, authoritative_state_hash(engine.state))
        self.assertTrue(plan.commit(engine, reason="exchange"))
        self.assertEqual("hand", engine.state.cards[right].zone)
        self.assertEqual("exile", engine.state.cards[left].zone)
        self.assertFalse(plan.commit(engine, reason="stale"))

    def test_empty_library_requires_owner_order_and_keeps_it_private(self):
        session = self.runtime.session(2470703)
        engine = session.engine
        zones = engine.state.players["A"].zones
        engine._move_cards_simultaneously(
            [(oid, "exile") for oid in zones["library"]], reason="empty library", log=False,
        )
        plan = ZoneExchangePlan.whole_hand_and_library(engine.state, "A")
        chosen = tuple(reversed(zones["hand"]))
        self.assertGreater(len(chosen), 1)
        before = authoritative_state_hash(engine.state)
        for order in (None, HandLibraryArrivalOrder("B", "bottom", chosen),
                      HandLibraryArrivalOrder("A", "bottom", chosen[1:])):
            with self.assertRaises(GameRuleError):
                plan.commit(engine, reason="invalid order", library_order=order)
            self.assertEqual(before, authoritative_state_hash(engine.state))
        order = HandLibraryArrivalOrder("A", "bottom", chosen)
        self.assertTrue(plan.commit(engine, reason="whole zones", library_order=order))
        self.assertEqual(chosen, tuple(engine.state.players["A"].zones["library"]))
        self.assertEqual([], engine.state.players["A"].zones["hand"])
        for seat in "BCD":
            rendered = str(session.projector._snapshot("pilot:" + seat))
            for oid in chosen:
                self.assertNotIn(oid, rendered)
                self.assertNotIn(engine.state.cards[oid].ref, rendered)

    def test_requested_kind_cannot_bypass_another_attachment_restriction(self):
        engine = self.runtime.session(2470704).engine

        def token(seat, name, line):
            ref, = engine.create_token(seat, name=name, characteristics={
                "type_line": line, "power": "2", "toughness": "2",
            })
            return engine._resolve_object("A", ref)

        def attach(source, target, kind):
            engine.apply_effect({"op": "attach", "source": source.ref,
                                 "target": target.ref, "attachment_kind": kind}, actor="A")

        both = token("A", "Bridge", "Token Artifact — Equipment Fortification")
        land = token("B", "Island home", "Token Land")
        creature = token("C", "Creature", "Token Creature — Bear")
        legal = token("D", "Grove", "Token Land Creature — Forest Dryad")
        attach(both, legal, "equipment")
        self.assertEqual(legal.object_id, both.attached_to)
        stamp = both.zone_timestamp
        for target, requested in ((land, "fortification"), (creature, "equipment"),
                                  (creature, None), (both, "equipment")):
            attach(both, target, requested)
            self.assertEqual((legal.object_id, stamp), (both.attached_to, both.zone_timestamp))
            self.assertEqual([both.object_id], legal.attachments)
            self.assertNotIn(both.object_id, target.attachments)
        animated = token("A", "Mobile fort", "Token Artifact Creature — Fortification")
        attach(animated, legal, "fortification")
        self.assertIsNone(animated.attached_to)
        gear = token("A", "Gear", "Token Artifact — Equipment")
        attach(gear, creature, "equipment")
        self.assertEqual(creature.object_id, gear.attached_to)
        self.assertEqual("C", creature.controller)
        self.assertEqual("A", gear.controller)

    def test_normal_grouped_spell_has_no_bestow_decision(self):
        session, original, _, context = self.grouped(bestowed=False)
        self.assertNotIn("cost_option", context.template)
        engine = session.engine
        copies = engine._build_storm_copies(context)
        engine._commit_storm_copies(context, copies)
        for item in (original, *copies):
            self.runtime.assert_stack_form(engine, item, bestowed=False)
            self.assertNotEqual("bestow", item.context.get("cost_option"))
            self.assertFalse(item.targets)

    def test_grouped_copy_loses_target_and_resolves_as_creature(self):
        session, original, target, context = self.grouped()
        engine = session.engine
        copies = engine._build_storm_copies(context)
        engine._commit_storm_copies(context, copies)
        copy, = copies
        engine.move_card(target.object_id, "graveyard")
        resolve_top_stack_item(engine)
        token = engine.state.cards[copy.card_object_id]
        self.assertEqual("battlefield", token.zone)
        self.assertTrue(token.is_token)
        self.assertIsNone(token.attached_to)
        self.assertNotIn("bestowed", token.annotations)
        self.assertIn("creature", engine._type_parts(engine._effective_card_data(token)["type_line"])[0])
        self.assertEqual([target.ref], original.targets)
        self.assertFalse(original.context["targets_revalidated"])
