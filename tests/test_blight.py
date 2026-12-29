from __future__ import annotations
import native_database_fixture as native_fixture
import scenario_protocol_fixture as scenario
from quorune.rules.capabilities import read_capability_registry_document

from copy import deepcopy
import json
import unittest
from unittest.mock import patch

from common import ROOT
from quorune.abilities import CostChoice
from quorune.compiler.blight_templates import fixed_blight_effect_template
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.replacement.model import ReplacementEffectError
from quorune.replacement.replay import ReplacementContinuation
from quorune.rules.blight_model import BLIGHT_CAPABILITY, BLIGHT_CASTING_COST_CAPABILITY
from quorune.rules.blight_shapes import fixed_blight_node_capabilities
from quorune.rules.capabilities import CapabilityRegistry
from quorune.rules.selected_counter_costs import BLIGHT_ACTIVATION_COST_CAPABILITY, BLIGHT_ACTIVATION_COST_KIND
import test_fixed_counter_additional_costs as counter_witnesses
import test_reflexive_payments as reflexive_witnesses
from native_database_fixture import native_database_teardown


class FixedBlightCompilerTests(unittest.TestCase):
    def test_fixed_blight_requires_one_bound_controller_and_positive_amount(self):
        _, effects, schema, mechanics = fixed_blight_effect_template("Blight 2.")
        self.assertEqual((BLIGHT_CAPABILITY,), fixed_blight_node_capabilities(
            effects=effects, target_schema=schema, mechanic_ids=mechanics,
        ))
        for text in ("Blight 0.", "Blight X.", "Target creature blights 2.", "Blight 2, then draw a card."):
            with self.subTest(text=text):
                self.assertIsNone(fixed_blight_effect_template(text))
        for fields in ({"player": "$target.0"}, {"amount": True}, {"schema_version": 2}, {"target": "$target.0"}):
            with self.subTest(fields=fields):
                self.assertEqual((), fixed_blight_node_capabilities(
                    effects=({**effects[0], **fields},), target_schema=None, mechanic_ids=mechanics,
                ))


    def test_blight_activation_choice_round_trips_and_rejects_malformed_shapes(self):
        choice = CostChoice(BLIGHT_ACTIVATION_COST_KIND, card_type="creature", counter_amount=2)
        self.assertEqual(choice, CostChoice.from_dict(choice.to_dict()))
        self.assertEqual({"k": "blight", "n": 1, "z": "battlefield", "t": "creature", "amount": 2}, choice.compact())
        for changes in (
            {"counter_amount": True}, {"counter_amount": None}, {"counter_amount": 0}, {"count": 2},
            {"card_type": "land"}, {"zone": "graveyard"}, {"another": True}, {"kind": "sacrifice"},
        ):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                CostChoice.from_dict({**choice.to_dict(), **changes})


def _blight_contexts(dispatch):
    """Inspect dispatch without swallowing other events or skipping real discovery."""
    contexts = []
    for call in dispatch.call_args_list:
        event = call.args[0] if call.args else call.kwargs["event"]
        if event == "player.blight":
            contexts.append(call.args[1] if len(call.args) > 1 else call.kwargs["context"])
    return contexts


class FixedBlightRuntimeTests(unittest.TestCase):
    register_fixture_cards_on_add = True
    Witnesses = reflexive_witnesses.ReflexivePaymentRuntimeTests
    session = Witnesses.session
    add = Witnesses.add
    prepare = Witnesses.prepare
    advance_to = Witnesses.advance_to
    choose = Witnesses.choose
    checkpoint = Witnesses.checkpoint
    resolve = Witnesses.resolve
    replay = Witnesses.replay
    assert_normal_admission = counter_witnesses.CounterCostReplacementChainTests.assert_normal_admission

    setUpClass = native_fixture.bound_native_database_setup(
        filename='blight.sqlite3',
        sources=(
            'bound-effect-program-cards.json',
            'counter-prohibition-cards.json',
            'counter-replacement-cards.json',
            'blight-cards.json',
            'ward-sacrifice-cards.json',
            'fixed-mana-result-cards.json',
            'fixed-self-cost-surface-cards.json',
        ),
        deck_name='Blight',
        land_count=16,
    )

    tearDownClass = native_database_teardown()

    def _cast(self, session, card):
        actions = session.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        action = next(row for row in actions if row.get("card") == card.ref)
        accepted = scenario.accepted_action(self, session.act, "pilot:A", {
            "action_id": action["id"], "cost_option": action["cost_options"][0]["id"], "pay": "auto",
        })

    def _choice_schema(self, session):
        self.assertEqual(["pilot:A"], session.pending_principals())
        return session.packet("pilot:A", full=True)["decision"]["ctx"]["legal_actions"][0]["choice_schema"]

    def test_actual_sourbread_blight_is_one_nontargeted_cost_and_resolves_before_lethal_stabilization(self):
        session = self.session(734101)
        engine = session.engine
        source = self.add(engine, "Sourbread Auntie", zone="hand")
        small = self.add(engine, "Gladecover Scout")
        rival = self.add(engine, "Generic Bound Body", seat="B")
        season = self.add(engine, "Doubling Season")
        private = self.add(engine, "Generic Bound Growth", seat="D", zone="hand")
        for card in (source, small, rival, season):
            self.assert_normal_admission(session, card)
        scenario.prepare_checkpoint(self, session, mana={"C": 20, "B": 4, "R": 4})
        self._cast(session, source)
        self.assertEqual("semantic.choice", self.resolve(session).kind)
        self.assertFalse(session.state.stack[-1].targets)
        offered = self._choice_schema(session)
        self.assertEqual({small.ref, source.ref}, set(offered["legal_refs"]))
        self.assertEqual(1, offered["maximum"])
        before = authoritative_state_hash(session.state)
        for principal, refs in (("pilot:B", [small.ref]), ("pilot:A", [rival.ref]), ("pilot:A", [small.ref, source.ref])):
            rejected = session.act(principal, {"action_id": "choose", "cards": refs})
            self.assertFalse(rejected.ok)
            self.assertEqual(before, authoritative_state_hash(session.state))
        packet = session.packet("pilot:B", full=True)
        self.assertIsNone(packet["decision"])
        self.assertNotIn(private.ref, json.dumps(packet))
        session = self.replay(session, load=True)
        declined = self.replay(session, load=True)
        with patch.object(declined.engine, "_dispatch_semantic_event",
                          wraps=declined.engine._dispatch_semantic_event) as events:
            self.choose(declined, cards=[])
            self.assertIsNone(self.resolve(declined))
            self.assertEqual([], _blight_contexts(events))
        self.assertEqual({}, declined.state.cards[small.object_id].counters)
        self.replay(declined)
        event_start = len(session.state.events)
        original_identity = session.state.cards[small.object_id].logical_object_id
        with patch.object(session.engine, "_dispatch_semantic_event",
                          wraps=session.engine._dispatch_semantic_event) as events:
            self.choose(session, cards=[small.ref])
            self.assertEqual([{"player": "A", "card": small.ref, "amount": 2,
                               "card_object_identity": original_identity}], _blight_contexts(events))
        self.assertIsNone(self.resolve(session))
        events = [event for event in session.state.events[event_start:]
                  if event.code in {"counter.add", "token.create", "state.creatures_died"}]
        self.assertEqual(["counter.add", "token.create", "state.creatures_died"], [event.code for event in events])
        self.assertEqual((small.ref, 2), (events[0].details["object"], events[0].details["placed"]))
        self.assertEqual([small.ref], events[2].details["objects"])
        self.assertEqual("graveyard", session.state.cards[small.object_id].zone)
        goblins = [card for card in session.state.cards.values() if card.is_token and card.zone == "battlefield"]
        self.assertEqual(4, len(goblins))
        for goblin in goblins:
            self.assertEqual("Goblin Token", session.engine.display_name(goblin.object_id))
            self.assertEqual("Goblin Token", session.engine._copyable_characteristics(goblin)["name"])
        self.replay(session)

    def test_actual_blight_payment_is_unavailable_under_counter_prohibition(self):
        session = self.session(734110)
        source = self.add(session.engine, "Sourbread Auntie", zone="hand")
        solemnity = self.add(session.engine, "Solemnity", seat="B")
        for card in (source, solemnity):
            self.assert_normal_admission(session, card)
        scenario.prepare_checkpoint(self, session, mana={"C": 20, "B": 4, "R": 4})
        self._cast(session, source)
        self.assertEqual("semantic.choice", self.resolve(session).kind)
        self.assertEqual([], self._choice_schema(session)["legal_refs"])
        before = authoritative_state_hash(session.state)
        rejected = session.act("pilot:A", {"action_id": "choose", "cards": [source.ref]})
        self.assertFalse(rejected.ok)
        self.assertEqual(before, authoritative_state_hash(session.state))
        self.choose(session, cards=[])
        self.assertIsNone(self.resolve(session))
        self.assertFalse(any(card.is_token for card in session.state.cards.values()))
        self.replay(session)

    def test_actual_warren_blight_pays_before_the_reflexive_target_is_offered(self):
        session = self.session(734120)
        engine = session.engine
        source = self.add(engine, "Warren Torchmaster")
        price = self.add(engine, "Gladecover Scout")
        recipient = self.add(engine, "Generic Bound Body", ref="blight-haste-recipient")
        for card in (source, price, recipient):
            self.assert_normal_admission(session, card)
        scenario.prepare_checkpoint(self, session)
        self.advance_to(session, "semantic.choice")
        parent = session.state.stack[-1]
        self.assertFalse(parent.targets)
        self.assertIn(price.ref, self._choice_schema(session)["legal_refs"])
        original_identity = price.logical_object_id
        with patch.object(engine, "_dispatch_semantic_event", wraps=engine._dispatch_semantic_event) as events:
            self.choose(session, cards=[price.ref])
            self.assertEqual([{"player": "A", "card": price.ref, "amount": 1,
                               "card_object_identity": original_identity}], _blight_contexts(events))
        self.assertEqual("semantic.target", session.state.pending_decision.kind)
        child = session.state.stack[-1]
        self.assertEqual(parent.ref, child.context["reflexive_parent"])
        self.assertFalse(any(item.ref == parent.ref for item in session.state.stack))
        self.assertEqual("graveyard", session.state.cards[price.object_id].zone)
        legal = session.packet("pilot:A", full=True)["decision"]["ctx"]["target_schema"]["legal_refs"]
        self.assertNotIn(price.ref, legal)
        self.assertIn(recipient.ref, legal)
        session = self.replay(session, load=True)
        self.choose(session, targets=[recipient.ref])
        self.assertIsNone(self.resolve(session))
        self.assertIn("haste", session.engine._combat_keywords(session.state.cards[recipient.object_id]))
        self.replay(session)

    def test_blight_control_single_choice_privacy_and_replay(self):
        session = self.session(734131)
        engine = session.engine
        source = self.add(engine, "Chaos Spewer", zone="hand")
        borrowed = self.add(engine, "Ancient Brontodon", seat="B", zone="hand")
        engine.move_card(borrowed.object_id, "battlefield", controller="A", semantic_events=False)
        other = self.add(engine, "Ancient Brontodon", ref="other-brontodon")
        private = self.add(engine, "Ancient Brontodon", zone="hand", ref="private-brontodon")
        scenario.prepare_checkpoint(self, session, mana={"C": 20, "B": 4, "R": 4})
        self._cast(session, source)
        self.assertEqual("semantic.choice", self.resolve(session).kind)
        self.choose(session, pay=False)
        self.assertEqual("semantic.choice", self.resolve(session).kind)
        self.assertIn(borrowed.ref, self._choice_schema(session)["legal_refs"])
        before = authoritative_state_hash(session.state)
        for refs in ([borrowed.ref, other.ref], [other.ref, other.ref], [private.ref]):
            self.assertFalse(session.act("pilot:A", {"action_id": "choose", "cards": refs}).ok)
            self.assertEqual(before, authoritative_state_hash(session.state))
        for seat in "BCD":
            packet = session.packet("pilot:" + seat, full=True)
            self.assertIsNone(packet["decision"])
            self.assertNotIn(private.ref, json.dumps(packet))
        self.choose(session, cards=[borrowed.ref])
        self.assertIsNone(self.resolve(session))
        recipient = session.state.cards[borrowed.object_id]
        self.assertEqual(("B", "A"), (recipient.owner, recipient.controller))
        self.assertEqual({"-1/-1": 2}, recipient.counters)
        self.assertEqual({}, session.state.cards[other.object_id].counters)
        for seat in "BCD":
            self.assertNotIn(private.ref, json.dumps(session.packet("pilot:" + seat, full=True)))
        self.replay(session)

    def test_blight_remaining_candidate_and_stale_incarnation(self):
        from types import SimpleNamespace
        from quorune.semantic_choices.blight import FixedBlightChoiceHandler
        from quorune.semantic_choices.model import SemanticChoiceError

        session = self.session(734132)
        engine = session.engine
        card = self.add(engine, "Ancient Brontodon")
        self.add(engine, "Ancient Brontodon", seat="B", ref="opposing")
        self.prepare(session, mana={})
        effect = {"op": "blight", "player": "A", "amount": 2, "schema_version": 1}
        handler = FixedBlightChoiceHandler()

        def context():
            return SimpleNamespace(actor="A", query=engine._semantic_choice_query("A", effect=effect),
                                   stack_ref="stack-1", stack_label="Blight 2")

        prepared = handler.prepare(effect, context())
        self.assertEqual((card.ref,), prepared.request.choice.legal_refs)
        saved = SimpleNamespace(effect=prepared.continuation_effect)
        answer = {"cards": [card.ref]}
        intent, = handler.complete(saved, answer, context().query).intents
        self.assertEqual(((card.ref,), 2, "-1/-1"), (intent.object_refs, intent.amount, intent.counter_name))
        engine.move_card(card.object_id, "exile", semantic_events=False)
        engine.move_card(card.object_id, "battlefield", controller="A", semantic_events=False)
        self.assertIn(card.ref, handler.prepare(effect, context()).request.choice.legal_refs)
        before = authoritative_state_hash(session.state)
        with self.assertRaises(SemanticChoiceError):
            handler.complete(saved, answer, context().query)
        self.assertEqual(before, authoritative_state_hash(session.state))
        self.add(engine, "Solemnity", seat="C")
        engine.permissions.invalidate_current()
        blocked = handler.prepare(effect, context())
        self.assertIsNone(blocked.request)
        self.assertIsNotNone(blocked.auto_continue)

    def test_blight_batch_requires_all_eligible_and_dispatches_original_choices(self):
        from quorune.errors import GameRuleError
        from quorune.rules.opponent_blight import OpponentBlightBatchIntent, OpponentBlightSelection
        from quorune.semantic_choices.blight import BlightCompleted, commit_opponent_blight_batch

        session = self.session(734133)
        engine = session.engine
        source = self.add(engine, "Ancient Brontodon")
        cards = [self.add(engine, "Ancient Brontodon", seat=seat, ref="body-" + seat) for seat in "BC"]
        self.prepare(session, mana={})
        choices = tuple(OpponentBlightSelection(card.controller, card.ref, card.logical_object_id)
                        for card in cards)
        before = authoritative_state_hash(session.state)
        with patch.object(engine, "_dispatch_semantic_event") as dispatch:
            with self.assertRaises(GameRuleError):
                commit_opponent_blight_batch(engine, OpponentBlightBatchIntent("A", source.ref, choices[:1]))
            dispatch.assert_not_called()
        self.assertEqual(before, authoritative_state_hash(session.state))

        # Simulate a committed replacement with no surviving counter leaves.
        calls = []
        with patch("quorune.counter_placement.place_counters",
                   side_effect=lambda *a, **kw: calls.append("committed") or ()), patch.object(
                       engine, "_dispatch_semantic_event",
                       side_effect=lambda event, ctx, **kw: calls.append((event, ctx))):
            refs = commit_opponent_blight_batch(engine, OpponentBlightBatchIntent("A", source.ref, choices))
        self.assertEqual(tuple(card.ref for card in cards), refs)
        self.assertEqual(["committed", *[
            ("player.blight", {"player": card.controller, "card": card.ref,
                               "card_object_identity": card.logical_object_id, "amount": 1})
            for card in cards
        ]], calls)
        completed = BlightCompleted(choices[0], 1)
        self.assertEqual(cards[0].object_id, completed.current_creature(engine._semantic_choice_query("B")).object_id)
        engine.move_card(cards[0].object_id, "exile", semantic_events=False)
        engine.move_card(cards[0].object_id, "battlefield", controller="B", semantic_events=False)
        self.assertIsNone(completed.current_creature(engine._semantic_choice_query("B")))

    def test_actual_chaos_declined_mana_runs_mandatory_effect_blight(self):
        session = self.session(734130)
        engine = session.engine
        source = self.add(engine, "Chaos Spewer", zone="hand")
        payer = self.add(engine, "Generic Bound Body")
        season = self.add(engine, "Doubling Season")
        for card in (source, payer, season):
            self.assert_normal_admission(session, card)
        scenario.prepare_checkpoint(self, session, mana={"C": 20, "B": 4, "R": 4})
        self._cast(session, source)
        self.assertEqual("semantic.choice", self.resolve(session).kind)
        self.choose(session, pay=False)
        self.assertEqual("semantic.choice", self.resolve(session).kind)
        offered = self._choice_schema(session)
        self.assertEqual("cards", offered["field"])
        self.assertIn(payer.ref, offered["legal_refs"])
        before = authoritative_state_hash(session.state)
        observed = []
        original = engine._dispatch_semantic_event

        from quorune.errors import GameRuleError

        def reject_after_placement(event, context, **kwargs):
            if event == "player.blight":
                self.assertEqual({"-1/-1": 4}, session.state.cards[payer.object_id].counters)
                raise GameRuleError("Injected Blight trigger discovery failure")
            return original(event, context, **kwargs)

        with patch.object(engine, "_dispatch_semantic_event", side_effect=reject_after_placement):
            denied = session.act("pilot:A", {"action_id": "choose", "cards": [payer.ref]})
        self.assertFalse(denied.ok)
        self.assertIn("Injected Blight trigger discovery failure", denied.summary)
        self.assertEqual(before, authoritative_state_hash(session.state))
        self.assertEqual({}, session.state.cards[payer.object_id].counters)

        def observe(event, context, **kwargs):
            if event == "player.blight":
                observed.append((dict(context), dict(session.state.cards[payer.object_id].counters)))
            return original(event, context, **kwargs)

        with patch.object(engine, "_dispatch_semantic_event", side_effect=observe):
            self.assertFalse(session.act("pilot:A", {"action_id": "choose", "cards": []}).ok)
            self.assertEqual(before, authoritative_state_hash(session.state))
            self.assertEqual([], observed)
            self.choose(session, cards=[payer.ref])
            self.assertIsNone(self.resolve(session))
        self.assertEqual([(
            {"player": "A", "card": payer.ref, "card_object_identity": payer.logical_object_id, "amount": 2},
            {"-1/-1": 4},
        )], observed)
        self.assertEqual(4, session.state.cards[payer.object_id].counters["-1/-1"])
        self.replay(session)

    def test_fixed_blight_replacement_waits_for_resume_and_dispatches_once(self):
        session = self.session(734135)
        engine = session.engine
        source = self.add(engine, "Chaos Spewer", zone="hand")
        payer = self.add(engine, "Generic Bound Body")
        private = self.add(engine, "Generic Bound Growth", zone="hand", ref="hidden-growth")
        # Successive opposing halves reduce two counters to one, then zero.
        self.add(engine, "Vorinclex, Monstrous Raider", seat="B", ref="halver-b")
        self.add(engine, "Vorinclex, Monstrous Raider", seat="C", ref="halver-c")
        scenario.prepare_checkpoint(self, session, mana={"C": 20, "B": 4, "R": 4})
        self._cast(session, source)
        self.assertEqual("semantic.choice", self.resolve(session).kind)
        self.choose(session, pay=False)
        self.assertEqual("semantic.choice", self.resolve(session).kind)
        expected = {"player": "A", "card": payer.ref,
                    "card_object_identity": payer.logical_object_id, "amount": 2}
        with patch.object(engine, "_dispatch_semantic_event", wraps=engine._dispatch_semantic_event) as events:
            self.choose(session, cards=[payer.ref])
            self.assertEqual("replacement.order", self.resolve(session).kind)
            self.assertEqual([], _blight_contexts(events))
        self.assertEqual({}, session.state.cards[payer.object_id].counters)
        options = session.packet("pilot:A", full=True)["decision"]["ctx"]["options"]
        self.assertEqual(2, len(options))
        for seat in "BCD":
            packet = session.packet("pilot:" + seat, full=True)
            self.assertIsNone(packet["decision"])
            self.assertNotIn(private.ref, json.dumps(packet))
        session = self.replay(session, load=True)
        engine = session.engine
        before = authoritative_state_hash(session.state)
        with patch.object(engine, "_dispatch_semantic_event", wraps=engine._dispatch_semantic_event) as events:
            for principal, choice in (("pilot:B", options[0]["id"]), ("pilot:A", "not-offered")):
                action = {"action_id": "choose", "replacement": choice}
                self.assertFalse(session.act(principal, action).ok)
                self.assertEqual(before, authoritative_state_hash(session.state))
            self.assertEqual([], _blight_contexts(events))
            self.choose(session, replacement=options[0]["id"])
            self.assertIsNone(self.resolve(session))
            self.assertEqual([expected], _blight_contexts(events))
        self.assertEqual({}, session.state.cards[payer.object_id].counters)
        for seat in "BCD":
            self.assertNotIn(private.ref, json.dumps(session.packet("pilot:" + seat, full=True)))
        self.replay(session)

    def test_warren_blight_replaced_to_zero_still_creates_exactly_one_reflexive_child(self):
        session = self.session(734139)
        engine = session.engine
        self.add(engine, "Warren Torchmaster")
        price = self.add(engine, "Gladecover Scout")
        self.add(engine, "Vorinclex, Monstrous Raider", seat="B")
        scenario.prepare_checkpoint(self, session)
        self.advance_to(session, "semantic.choice")
        parent = session.state.stack[-1].ref
        self.assertIn(price.ref, self._choice_schema(session)["legal_refs"])
        declined = self.replay(session, load=True)
        with patch.object(declined.engine, "_dispatch_semantic_event",
                          wraps=declined.engine._dispatch_semantic_event) as events:
            self.choose(declined, cards=[])
            self.assertEqual([], _blight_contexts(events))
        self.assertFalse(any(item.context.get("reflexive_parent") == parent for item in declined.state.stack))
        self.replay(declined)
        identity = price.logical_object_id
        start = len(session.state.events)
        with patch.object(engine, "_dispatch_semantic_event", wraps=engine._dispatch_semantic_event) as events:
            self.choose(session, cards=[price.ref])
            self.assertEqual([{"player": "A", "card": price.ref, "amount": 1,
                               "card_object_identity": identity}], _blight_contexts(events))
        self.assertEqual({}, session.state.cards[price.object_id].counters)
        self.assertFalse(any(
            event.code == "counter.add" and (
                event.details.get("placed") != 0
                or event.details.get("before") != 0
                or event.details.get("after") != 0
            )
            for event in session.state.events[start:]
        ))
        self.assertEqual("semantic.target", session.state.pending_decision.kind)
        child, = [item for item in session.state.stack if item.context.get("reflexive_parent") == parent]
        self.assertEqual(child.ref, session.state.stack[-1].ref)
        legal = session.packet("pilot:A", full=True)["decision"]["ctx"]["target_schema"]["legal_refs"]
        self.assertIn(price.ref, legal)
        session = self.replay(session, load=True)
        self.choose(session, targets=[price.ref])
        self.assertIsNone(self.resolve(session))
        self.assertIn("haste", session.engine._combat_keywords(session.state.cards[price.object_id]))
        self.replay(session)

    def test_ward_blight_uses_the_payer_and_decline_has_no_completion(self):
        session = self.session(734138)
        engine = session.engine
        ward = self.add(engine, "Auntie Ool, Cursewretch", seat="B")
        cost = self.add(engine, "Trial Empty Vessel", seat="C")
        engine.change_control(cost.object_id, "A", reason="Ward payer controls the selected creature")
        spell = self.add(engine, "Trial Ward Mark", zone="hand")
        scenario.prepare_checkpoint(self, session, mana={"G": 1})
        actions = session.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        cast = next(row for row in actions if row.get("card") == spell.ref)
        accepted = session.act("pilot:A", {"action_id": cast["id"], "targets": [ward.ref], "pay": "auto"})
        self.assertTrue(accepted.ok, accepted.summary)
        self.assertEqual("semantic.choice", self.resolve(session).kind)
        self.assertEqual([cost.ref], list(self._choice_schema(session)["legal_refs"]))
        declined = self.replay(session, load=True)
        with patch.object(declined.engine, "_dispatch_semantic_event",
                          wraps=declined.engine._dispatch_semantic_event) as events:
            self.choose(declined, cards=[])
            self.assertEqual([], _blight_contexts(events))
        self.assertEqual("battlefield", declined.state.cards[cost.object_id].zone)
        self.replay(declined)
        identity = cost.logical_object_id
        with patch.object(engine, "_dispatch_semantic_event", wraps=engine._dispatch_semantic_event) as events:
            self.choose(session, cards=[cost.ref])
            self.assertEqual([{"player": "A", "card": cost.ref, "amount": 2,
                               "card_object_identity": identity}], _blight_contexts(events))
        self.assertIn(cost.object_id, session.state.players["C"].zones["graveyard"])
        self.assertEqual(1, sum(item.context.get("event") == "counter.put" for item in session.state.stack))
        self.replay(session)

    def test_fixed_blight_skipped_by_mana_payment_emits_nothing(self):
        session = self.session(734136)
        engine = session.engine
        source = self.add(engine, "Chaos Spewer", zone="hand")
        payer = self.add(engine, "Generic Bound Body")
        scenario.prepare_checkpoint(self, session, mana={"C": 20, "B": 4, "R": 4})
        self._cast(session, source)
        self.assertEqual("semantic.choice", self.resolve(session).kind)
        with patch.object(engine, "_dispatch_semantic_event", wraps=engine._dispatch_semantic_event) as events:
            self.choose(session, pay=True)
            self.assertIsNone(self.resolve(session))
            self.assertEqual([], _blight_contexts(events))
        self.assertEqual({}, session.state.cards[payer.object_id].counters)
        self.assertEqual({}, session.state.cards[source.object_id].counters)
        self.replay(session)

    def test_fixed_blight_commit_rejects_changed_placement_and_blink_before_mutation(self):
        from dataclasses import replace
        from types import SimpleNamespace
        from quorune.semantic_choices.blight import FixedBlightChoiceHandler, pending_blight_selection
        from quorune.semantic_choices.model import SemanticChoiceError

        session = self.session(734134)
        engine = session.engine
        card = self.add(engine, "Ancient Brontodon")
        other = self.add(engine, "Ancient Brontodon", ref="alternate")
        self.prepare(session, mana={})
        handler = FixedBlightChoiceHandler()
        effect = {"op": "blight", "player": "A", "amount": 1, "schema_version": 1}
        query = engine._semantic_choice_query("A", effect=effect)
        prepared = handler.prepare(effect, SimpleNamespace(
            actor="A", query=query, stack_ref="stack-1", stack_label="Blight 1",
        ))
        saved = SimpleNamespace(handler_id=handler.handler_id, handler_version=handler.schema_version,
                                effect=prepared.continuation_effect)
        response = {"cards": [card.ref]}
        intent, = handler.complete(saved, response, query).intents

        def bind(*intents, actor="A"):
            return pending_blight_selection(
                lambda: engine._semantic_choice_query(actor, effect=effect), saved, actor, response, intents,
            )

        before = authoritative_state_hash(session.state)
        self.assertEqual(card.logical_object_id, bind(intent).logical_object_id)
        for changed in (
            replace(intent, object_refs=(other.ref,)), replace(intent, amount=True),
            replace(intent, amount=2), replace(intent, counter_name="+1/+1"),
            replace(intent, effect_generated=False), replace(intent, actor="B"),
        ):
            with self.subTest(intent=changed), self.assertRaises(SemanticChoiceError):
                bind(changed)
        with self.assertRaises(SemanticChoiceError):
            bind(intent, intent)
        with self.assertRaises(SemanticChoiceError):
            bind(intent, actor="B")
        for version in (True, 2):
            saved.handler_version = version
            with self.assertRaises(SemanticChoiceError):
                bind(intent)
        saved.handler_version = handler.schema_version
        ordinary = SimpleNamespace(handler_id="choice.permanent.other", effect={"op": "other"})
        self.assertIsNone(pending_blight_selection(
            lambda: self.fail("Unrelated counter placement queried Blight"), ordinary, "A", response, (intent,),
        ))
        with self.assertRaises(SemanticChoiceError):
            pending_blight_selection(lambda: query, saved, "A", {"cards": [other.ref]}, (intent,))
        with self.assertRaises(SemanticChoiceError):
            pending_blight_selection(lambda: query, saved, "A", response, (replace(intent, reason="changed"),))
        self.assertEqual(before, authoritative_state_hash(session.state))
        engine.move_card(card.object_id, "exile", semantic_events=False)
        engine.move_card(card.object_id, "battlefield", controller="A", semantic_events=False)
        before = authoritative_state_hash(session.state)
        with self.assertRaises(SemanticChoiceError):
            bind(intent)
        self.assertEqual(before, authoritative_state_hash(session.state))

    def test_opponent_blight_offer_and_commit_share_control_and_identity(self):
        from quorune.rules.blight_model import blight_creature_predicate
        from quorune.rules.casting_additional_costs import (
            FixedCounterPlacementAdditionalCost, fixed_counter_cost_candidates,
        )
        from quorune.rules.opponent_blight import OpponentBlightSelection
        from quorune.rules.selected_counter_costs import selected_counter_cost_candidates
        from quorune.selection.opponent_blight import opponent_blight_candidates
        from quorune.semantic_choices.blight import BlightCompleted, blight_candidates

        session = self.session(734137)
        engine = session.engine
        borrowed = self.add(engine, "Ancient Brontodon", seat="A", zone="hand")
        engine.move_card(borrowed.object_id, "battlefield", controller="B", semantic_events=False)
        other = self.add(engine, "Ancient Brontodon", seat="B", ref="other-body")
        self.add(engine, "Doubling Season", seat="B")
        self.add(engine, "Ancient Brontodon", seat="C", ref="foreign")
        self.prepare(session, mana={})
        expected = {card.ref: card.logical_object_id for card in (borrowed, other)}
        offered = opponent_blight_candidates(engine, "B")
        self.assertEqual(expected, offered)
        self.assertEqual(sorted(expected), list(offered))
        self.assertEqual(offered, blight_candidates(engine._semantic_choice_query("B"), "B", 1))
        self.assertEqual({}, opponent_blight_candidates(engine, "A"))
        casting = FixedCounterPlacementAdditionalCost(
            "-1/-1", 1, "counter_cost_card", blight_creature_predicate("$actor"), schema_version=2,
        )
        activation = CostChoice(BLIGHT_ACTIVATION_COST_KIND, card_type="creature", counter_amount=1)
        self.assertEqual(set(expected), set(fixed_counter_cost_candidates(engine, actor="B", cost=casting)))
        self.assertEqual(set(expected), set(selected_counter_cost_candidates(engine, "B", activation)))
        chosen = OpponentBlightSelection("B", borrowed.ref, offered[borrowed.ref])
        completed = BlightCompleted(chosen, 1)
        self.add(engine, "Solemnity", seat="D")
        engine.permissions.invalidate_current()
        self.assertEqual({}, opponent_blight_candidates(engine, "B"))
        self.assertEqual((), fixed_counter_cost_candidates(engine, actor="B", cost=casting))
        self.assertEqual((), selected_counter_cost_candidates(engine, "B", activation))
        self.assertEqual(borrowed.object_id, completed.current_creature(
            engine._semantic_choice_query("B")).object_id)
        engine.change_control(borrowed.object_id, "C", reason="Control changed after Blight")
        current = completed.current_creature(engine._semantic_choice_query("B"))
        self.assertEqual(("C", borrowed.object_id), (current.controller, current.object_id))
        self.assertEqual("B", completed.context()["player"])
        engine.move_card(borrowed.object_id, "exile", semantic_events=False)
        engine.move_card(borrowed.object_id, "battlefield", controller="B", semantic_events=False)
        self.assertIsNone(completed.current_creature(engine._semantic_choice_query("B")))
        self.assertEqual(offered[borrowed.ref], completed.context()["card_object_identity"])
        self.assertNotEqual(session.state.cards[borrowed.object_id].logical_object_id,
                            completed.context()["card_object_identity"])

    def test_original_blight_producer_and_capability_withdrawal_keep_residuals(self):
        card = self.db.lookup("Sourbread Auntie", fuzzy=False)

        def compile_with(registry):
            return compile_oracle_card(card, capability_registry=registry, capability_profile="commander_review")

        self.assertEqual("exact", compile_with(self.registry).status)
        with patch("quorune.compiler.fixed_effect_payment_templates.fixed_blight_effect_template", return_value=None):
            self.assertTrue(compile_with(self.registry).material_residuals)
        value = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        capability = next(row for row in value["capabilities"] if row["id"] == BLIGHT_CAPABILITY)
        capability.update(status="blocked", blockers=["test capability withdrawal"])
        registry = CapabilityRegistry(value)
        registry.mark_evidence_verified("0" * 64)
        self.assertTrue(compile_with(registry).material_residuals)


    def _activation_offer(self, session, source):
        actions = session.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        return next((row for row in actions if row.get("source") == source.ref and row["id"].startswith("activate:")), None)

    def test_original_blight_activation_cost_closes_and_capability_withdrawal_blocks(self):
        value = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        capability = next(row for row in value["capabilities"] if row["id"] == BLIGHT_ACTIVATION_COST_CAPABILITY)
        capability.update(status="blocked", blockers=["test activation cost capability withdrawal"])
        withdrawn = CapabilityRegistry(value)
        withdrawn.mark_evidence_verified("0" * 64)
        for name in ("Sting-Slinger", "Evershrike's Gift", "Gristle Glutton"):
            with self.subTest(name=name):
                card = self.db.lookup(name, fuzzy=False)
                ir = compile_oracle_card(card, capability_registry=self.registry, capability_profile="commander_review")
                self.assertEqual("exact", ir.status, ir.material_residuals)
                node, = [node for face in ir.faces for node in face.nodes if node.kind == "activated_ability"]
                self.assertIn(BLIGHT_ACTIVATION_COST_CAPABILITY, node.capability_dependencies)
                self.assertEqual(1, node.cost["choices"][0]["n"])
                blocked = compile_oracle_card(card, capability_registry=withdrawn, capability_profile="commander_review")
                self.assertNotEqual("exact", blocked.status)

    def test_actual_sting_slinger_blight_replacement_preserves_unpaid_frame_and_replays(self):
        from quorune.damage_modifier_state import DamageModifierDuration, PreventionMode
        from quorune.damage_prevention_creation import (
            PreventionShieldCreationRequest, PreventionSubjectAllocation,
            commit_prevention_shield_creation, plan_prevention_shield_creation,
        )

        session = self.session(737101)
        engine = session.engine
        source = self.add(engine, "Sting-Slinger")
        payer = self.add(engine, "Generic Bound Body")
        foreign = self.add(engine, "Generic Bound Body", seat="B")
        private = self.add(engine, "Generic Bound Growth", seat="C", zone="hand")
        doc = self.add(engine, "Doc Samson, Super Psychiatrist")
        vorinclex = self.add(engine, "Vorinclex, Monstrous Raider")
        season = self.add(engine, "Doubling Season")
        reef = self.add(engine, "Shivan Reef")
        for card in (source, doc, season, reef):
            self.assert_normal_admission(session, card)
        replacements = engine.semantics.runtime_handler_programs_for_oracle(
            vorinclex.oracle_id, active_zone="battlefield", event="counter.place",
        )
        replacement, = [program for program in replacements if any(
            handler["handler_id"] == "replacement.counter.quantity.v2" for handler in program.handlers
        )]
        self.assertTrue(engine.semantic_program_is_current_trusted(replacement))
        self.assertIn("counter.placement.quantity_replacement", replacement.capability_dependencies)
        for label in ("one", "two"):
            request = PreventionShieldCreationRequest(
                source_id=f"fixture:blight-mana:{label}", controller="A",
                mode=PreventionMode.AMOUNT, duration=DamageModifierDuration.UNTIL_END_OF_TURN,
                subjects=(PreventionSubjectAllocation("A", 1),), label=f"Prevent {label}",
            )
            commit_prevention_shield_creation(engine, plan_prevention_shield_creation(engine, request))
        scenario.prepare_checkpoint(self, session, mana={"C": 1})
        action = self._activation_offer(session, source)
        self.assertIsNotNone(action)
        self.assertEqual({"GENERIC": 1, "R": 1}, action["cost_summary"]["m"])
        offer = action["choice_schema"]["cost_cards"]
        self.assertEqual((1, 1), (offer["minimum"], offer["maximum"]))
        self.assertIn(payer.ref, offer["legal_refs"])
        self.assertIn(source.ref, offer["legal_refs"])
        self.assertNotIn(foreign.ref, offer["legal_refs"])
        before = authoritative_state_hash(session.state)
        # Select Reef's red mode to exercise its damage replacement before Blight.
        command = {
            "action_id": action["id"], "cost_cards": [payer.ref], "pay": "manual",
            "mana": [{"source": reef.ref, "bundle": {"R": 1}}], "payment": {"C": 1, "R": 1},
        }
        for principal, change in (
            ("pilot:B", {}),
            ("pilot:A", {"cost_cards": [foreign.ref]}),
            ("pilot:A", {"cost_cards": [source.ref, payer.ref]}),
            ("pilot:A", {"mana": [], "payment": {"C": 1}}),
        ):
            denied = scenario.rejected_action(self, session.act, principal, {**command, **change})
            self.assertEqual(before, authoritative_state_hash(session.state))
        life = {seat: player.life for seat, player in session.state.players.items()}
        accepted = scenario.accepted_action(self, session.act, "pilot:A", command)
        self.assertEqual("replacement.order", session.state.pending_decision.kind)
        first = ReplacementContinuation.from_dict(session.state.pending_decision.continuation)
        self.assertEqual("mana_payment", first.resume_kind)
        self.assertFalse(session.state.cards[reef.object_id].tapped)
        self.assertFalse(session.state.cards[source.object_id].tapped)
        mana_options = session.packet("pilot:A", full=True)["decision"]["ctx"]["options"]
        self.assertEqual(2, len(mana_options))
        session = self.replay(session, load=True)
        self.choose(session, replacement=mana_options[0]["id"])
        self.assertEqual("replacement.order", session.state.pending_decision.kind)
        self.assertEqual(["pilot:A"], session.pending_principals())
        self.assertFalse(session.state.cards[reef.object_id].tapped)
        self.assertFalse(session.state.cards[source.object_id].tapped)
        self.assertEqual({}, session.state.cards[payer.object_id].counters)
        self.assertEqual(1, sum(session.state.players["A"].mana_pool.values()))
        self.assertFalse(session.state.stack)
        options = session.packet("pilot:A", full=True)["decision"]["ctx"]["options"]
        self.assertEqual(2, len(options))
        choice = next(row["id"] for row in options if doc.ref in row["id"])
        packet = session.packet("pilot:B", full=True)
        self.assertIsNone(packet["decision"])
        self.assertNotIn(private.ref, json.dumps(packet))
        continuation = session.state.pending_decision.continuation
        restored = ReplacementContinuation.from_dict(continuation)
        self.assertEqual("priority_action_cost", restored.resume_kind)
        for change in ("amount", "creature", "counter_kind"):
            forged = deepcopy(continuation)
            if change == "amount":
                forged["replacement_batch"]["events"][0]["payload"]["amount"] = 2
            elif change == "counter_kind":
                forged["replacement_batch"]["events"][0]["payload"]["counter_name"] = "loyalty"
            else:
                forged["priority_response"]["cost_cards"] = [source.ref]
            with self.subTest(change=change), self.assertRaises(ReplacementEffectError):
                ReplacementContinuation.from_dict(forged)

        session = self.replay(session, load=True)
        before = authoritative_state_hash(session.state)
        for principal, selection in (("pilot:B", choice), ("pilot:A", "unknown-replacement")):
            denied = session.act(principal, {"action_id": "choose", "replacement": selection})
            self.assertFalse(denied.ok, denied.summary)
            self.assertEqual(before, authoritative_state_hash(session.state))
        self.choose(session, replacement=choice)
        # CR 614.16: the changed payment now also admits effect-only doubling.
        self.assertEqual("replacement.order", session.state.pending_decision.kind)
        self.assertFalse(session.state.cards[source.object_id].tapped)
        self.assertEqual({}, session.state.cards[payer.object_id].counters)
        self.assertEqual(1, sum(session.state.players["A"].mana_pool.values()))
        self.assertFalse(session.state.cards[reef.object_id].tapped)
        self.assertFalse(session.state.stack)
        options = session.packet("pilot:A", full=True)["decision"]["ctx"]["options"]
        self.assertEqual(2, len(options))
        second_choice = next(row["id"] for row in options if season.ref in row["id"])
        self.assertTrue(any(vorinclex.ref in row["id"] for row in options))
        forged = deepcopy(session.state.pending_decision.continuation)
        forged["replacement_batch"]["events"][0]["payload"]["amount"] = 3
        with self.assertRaises(ReplacementEffectError):
            ReplacementContinuation.from_dict(forged)
        session = self.replay(session, load=True)
        self.choose(session, replacement=second_choice)
        self.assertTrue(session.state.cards[reef.object_id].tapped)
        self.assertTrue(session.state.cards[source.object_id].tapped)
        self.assertEqual(8, session.state.cards[payer.object_id].counters["-1/-1"])
        self.assertEqual(0, sum(session.state.players["A"].mana_pool.values()))
        item, = session.state.stack
        self.assertFalse(item.targets)
        self.assertEqual(life, {seat: player.life for seat, player in session.state.players.items()})
        self.assertIsNone(self.resolve(session))
        self.assertEqual({seat: amount if seat == "A" else amount - 2 for seat, amount in life.items()},
                         {seat: player.life for seat, player in session.state.players.items()})
        self.replay(session)

    def test_actual_evershrikes_gift_requires_legal_payer_and_can_pay_lethally(self):
        session = self.session(737102)
        engine = session.engine
        source = self.add(engine, "Evershrike's Gift", zone="graveyard")
        cantor = self.add(engine, "Wild Cantor")
        for card in (source, cantor):
            self.assert_normal_admission(session, card)
        self.prepare(session, mana={"C": 1})
        self.assertIsNone(self._activation_offer(session, source), "Cantor cannot fund mana and Blight")
        payer = self.add(engine, "Gladecover Scout")
        solemnity = self.add(engine, "Solemnity", seat="B")
        for card in (payer, solemnity):
            self.assert_normal_admission(session, card)
        self.prepare(session, mana={"C": 1})
        self.assertIsNone(self._activation_offer(session, source))
        engine.move_card(solemnity.object_id, "graveyard", reason="test removes counter prohibition")
        scenario.prepare_checkpoint(self, session, mana={"C": 1})
        action = self._activation_offer(session, source)
        self.assertIsNotNone(action)
        self.assertEqual([payer.ref], action["choice_schema"]["cost_cards"]["legal_refs"])
        accepted = session.act("pilot:A", {"action_id": action["id"], "cost_cards": [payer.ref], "pay": "auto"})
        self.assertTrue(accepted.ok, accepted.summary)
        self.assertEqual("graveyard", session.state.cards[cantor.object_id].zone)
        self.assertEqual("graveyard", session.state.cards[payer.object_id].zone)
        self.assertEqual("graveyard", session.state.cards[source.object_id].zone)
        added = next(event for event in reversed(session.state.events) if event.code == "counter.add")
        self.assertEqual((payer.ref, 2, 2), (added.details["object"], added.details["requested"], added.details["placed"]))
        self.assertIsNone(self.resolve(session))
        self.assertEqual("hand", session.state.cards[source.object_id].zone)
        self.replay(session)

    def test_actual_gristle_glutton_pays_on_its_tapped_source_before_private_result(self):
        session = self.session(737103)
        source = self.add(session.engine, "Gristle Glutton")
        discard = self.add(session.engine, "Generic Bound Growth", zone="hand")
        self.assert_normal_admission(session, source)
        scenario.prepare_checkpoint(self, session)
        action = self._activation_offer(session, source)
        self.assertIsNotNone(action)
        self.assertIn(source.ref, action["choice_schema"]["cost_cards"]["legal_refs"])
        drawn = session.state.players["A"].zones["library"][-1]
        accepted = session.act("pilot:A", {"action_id": action["id"], "cost_cards": [source.ref]})
        self.assertTrue(accepted.ok, accepted.summary)
        current = session.state.cards[source.object_id]
        self.assertTrue(current.tapped)
        self.assertEqual(1, current.counters.get("-1/-1", 0), "The activation must commit its Blight payment")
        self.assertEqual("hand", session.state.cards[discard.object_id].zone)
        self.assertEqual("library", session.state.cards[drawn].zone)
        self.assertEqual("semantic.choice", self.resolve(session).kind)
        self.assertIsNone(session.packet("pilot:B", full=True)["decision"])
        self.choose(session, cards=[discard.ref])
        self.assertIsNone(self.resolve(session))
        self.assertEqual("graveyard", session.state.cards[discard.object_id].zone)
        self.assertEqual("hand", session.state.cards[drawn].zone)
        self.replay(session)

    def test_native_blight_activation_detects_omitted_counter_commit(self):
        with patch("quorune.counter_placement.commit_prepared_counter_placements", return_value=()):
            with self.assertRaisesRegex(AssertionError, "must commit its Blight payment"):
                self.test_actual_gristle_glutton_pays_on_its_tapped_source_before_private_result()


    def _blight_spell_offer(self, session, source, seat="A"):
        actions = session.packet(f"pilot:{seat}", full=True)["decision"]["ctx"]["legal"]["actions"]
        return next((row for row in actions if row.get("card") == source.ref), None)

    def test_original_blight_casts_require_the_closed_price_capability(self):
        from quorune.compiler.spell_additional_cost_templates import fixed_alternative_additional_cost_template

        registry = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        capability = next(row for row in registry["capabilities"] if row["id"] == BLIGHT_CASTING_COST_CAPABILITY)
        capability.update(status="blocked", blockers=["test withdrawal"])
        withdrawn = CapabilityRegistry(registry)
        withdrawn.mark_evidence_verified("0" * 64)
        for name in ("Bogslither's Embrace", "Wild Unraveling"):
            with self.subTest(name=name):
                card = self.db.lookup(name, fuzzy=False)
                result = compile_oracle_card(card, capability_registry=self.registry, capability_profile="commander_review")
                self.assertEqual("exact", result.status, result.material_residuals)
                node, = [node for face in result.faces for node in face.nodes if node.cost]
                self.assertIn(BLIGHT_CASTING_COST_CAPABILITY, node.capability_dependencies)
                blocked = compile_oracle_card(card, capability_registry=withdrawn, capability_profile="commander_review")
                self.assertNotEqual("exact", blocked.status)
        for fragment in ("blight 0 or pay {1}", "blight X or pay {1}", "blight 1 or pay {B}",
                         "you may blight 1 or pay {1}", "blight 1 or discard a card"):
            with self.subTest(fragment=fragment):
                self.assertIsNone(fixed_alternative_additional_cost_template(
                    f"As an additional cost to cast this spell, {fragment}.",
                ))

    def test_actual_bogslithers_embrace_reserves_one_payer_and_exiles(self):
        session = self.session(740102)
        engine = session.engine
        spell = self.add(engine, "Bogslither's Embrace", zone="hand")
        cantor = self.add(engine, "Wild Cantor")
        enemy = self.add(engine, "Generic Bound Body", seat="B")
        for card in (spell, cantor, enemy):
            self.assert_normal_admission(session, card)
        self.prepare(session, mana={"C": 1})
        self.assertIsNone(self._blight_spell_offer(session, spell))
        scout = self.add(engine, "Gladecover Scout")
        scenario.prepare_checkpoint(self, session, mana={"C": 1})
        action = self._blight_spell_offer(session, spell)
        self.assertIsNotNone(action)
        option, = action["cost_options"]
        self.assertEqual("Blight 1", option["label"])
        self.assertEqual([scout.ref], option["choice_schema"]["counter_cost_card"]["legal_refs"])
        command = {"action_id": action["id"], "cost_option": option["id"],
                   "targets": [enemy.ref], "counter_cost_card": scout.ref, "pay": "auto"}
        before = authoritative_state_hash(session.state)
        for principal, changes in (
            ("pilot:B", {}), ("pilot:A", {"counter_cost_card": cantor.ref}),
            ("pilot:A", {"counter_cost_card": [scout.ref, enemy.ref]}),
            ("pilot:A", {"counter_cost_card": enemy.ref}),
            ("pilot:A", {"cost_option": "forged-branch"}),
            ("pilot:A", {"_blight_cast_payment": {"amount": 0}}),
        ):
            rejected = scenario.rejected_action(self, session.act, principal, {**command, **changes})
            self.assertEqual(before, authoritative_state_hash(session.state))
        accepted = scenario.accepted_action(self, session.act, "pilot:A", command)
        self.assertEqual("graveyard", session.state.cards[cantor.object_id].zone)
        self.assertEqual("graveyard", session.state.cards[scout.object_id].zone,
                         "The chosen creature must pay Blight")
        paid = next(event for event in reversed(session.state.events) if event.code == "cost.counter_placement")
        self.assertEqual((scout.ref, 1, 1), (paid.details["object"], paid.details["requested"], paid.details["placed"]))
        self.assertIsNone(self.resolve(session))
        self.assertEqual("exile", session.state.cards[enemy.object_id].zone)
        self.replay(session, load=True)

    def test_actual_bogslithers_embrace_pays_fixed_mana_with_no_creature(self):
        session = self.session(740103)
        engine = session.engine
        spell = self.add(engine, "Bogslither's Embrace", zone="hand")
        enemy = self.add(engine, "Generic Bound Body", seat="B")
        self.assert_normal_admission(session, spell)
        scenario.prepare_checkpoint(self, session, mana={"B": 1, "C": 4})
        action = self._blight_spell_offer(session, spell)
        self.assertIsNotNone(action)
        option, = action["cost_options"]
        self.assertEqual("Pay {3}", option["label"])
        self.assertEqual((4, 1), (option["requirements"]["GENERIC"], option["requirements"]["B"]))
        command = {"action_id": action["id"], "cost_option": option["id"], "targets": [enemy.ref], "pay": "auto"}
        before = authoritative_state_hash(session.state)
        denied = scenario.rejected_action(self, session.act, "pilot:A", {**command, "counter_cost_card": enemy.ref})
        self.assertEqual(before, authoritative_state_hash(session.state))
        accepted = scenario.accepted_action(self, session.act, "pilot:A", command)
        self.assertFalse(any(session.state.players["A"].mana_pool.values()))
        self.assertFalse(any(event.code == "cost.counter_placement" for event in session.state.events))
        self.assertIsNone(self.resolve(session))
        self.assertEqual("exile", session.state.cards[enemy.object_id].zone)
        self.replay(session, load=True)

    def test_actual_wild_unraveling_resumes_mana_and_blight_before_countering(self):
        from quorune.additional_cost_vocabulary import BLIGHT_CAST_PAYMENT_FIELD
        from quorune.damage_modifier_state import DamageModifierDuration, PreventionMode
        from quorune.damage_prevention_creation import (
            PreventionShieldCreationRequest, PreventionSubjectAllocation,
            commit_prevention_shield_creation, plan_prevention_shield_creation,
        )

        session = self.session(740104)
        engine = session.engine
        spell = self.add(engine, "Wild Unraveling", zone="hand")
        payer = self.add(engine, "Generic Bound Body")
        reef = self.add(engine, "Shivan Reef")
        doc = self.add(engine, "Doc Samson, Super Psychiatrist")
        self.add(engine, "Vorinclex, Monstrous Raider")
        opponent_spell = self.add(engine, "Generic Bound Growth", seat="B", zone="hand")
        opponent_target = self.add(engine, "Generic Bound Body", seat="B")
        hidden = self.add(engine, "Generic Bound Growth", seat="C", zone="hand", ref="blight-cast-private")
        for card in (spell, reef, doc, opponent_spell):
            self.assert_normal_admission(session, card)
        for label in ("one", "two"):
            request = PreventionShieldCreationRequest(
                source_id=f"fixture:blight-cast-mana:{label}", controller="A",
                mode=PreventionMode.AMOUNT, duration=DamageModifierDuration.UNTIL_END_OF_TURN,
                subjects=(PreventionSubjectAllocation("A", 1),), label=f"Prevent {label}",
            )
            commit_prevention_shield_creation(engine, plan_prevention_shield_creation(engine, request))
        self.prepare(session, actor="B", active="A", mana={"G": 1})
        session.state.players["A"].mana_pool["U"] = 1
        self.checkpoint(session)
        action = self._blight_spell_offer(session, opponent_spell, "B")
        cast = session.act("pilot:B", {"action_id": action["id"], "targets": [opponent_target.ref], "pay": "auto"})
        self.assertTrue(cast.ok, cast.summary)
        opponent_stack_ref = session.state.stack[-1].ref
        for _ in range(4):
            if session.pending_principals() == ["pilot:A"]:
                break
            result = session.act(session.pending_principals()[0], {"action_id": "pass"})
            self.assertTrue(result.ok, result.summary)
        self.assertEqual(["pilot:A"], session.pending_principals())
        action = self._blight_spell_offer(session, spell)
        self.assertIsNotNone(action)
        options = {option["label"]: option for option in action["cost_options"]}
        self.assertEqual({"Blight 2", "Pay {1}"}, set(options))
        life = session.state.players["A"].life
        command = {
            "action_id": action["id"], "targets": [opponent_stack_ref],
            "counter_cost_card": payer.ref, "pay": "manual",
            "mana": [{"source": reef.ref, "bundle": {"U": 1}}], "payment": {"U": 2},
        }
        before = authoritative_state_hash(session.state)
        denied = scenario.rejected_action(self, session.act, "pilot:A", command)
        self.assertEqual(before, authoritative_state_hash(session.state))
        result = session.act("pilot:A", {**command, "cost_option": options["Blight 2"]["id"]})
        self.assertTrue(result.ok, result.summary)
        first = ReplacementContinuation.from_dict(session.state.pending_decision.continuation)
        self.assertEqual("mana_payment", first.resume_kind)
        self.assertFalse(session.state.cards[reef.object_id].tapped)
        option = session.packet("pilot:A", full=True)["decision"]["ctx"]["options"][0]["id"]
        session = self.replay(session, load=True)
        self.choose(session, replacement=option)
        second = ReplacementContinuation.from_dict(session.state.pending_decision.continuation)
        self.assertEqual("priority_action_cost", second.resume_kind)
        self.assertEqual("hand", session.state.cards[spell.object_id].zone)
        self.assertEqual([opponent_stack_ref], [item.ref for item in session.state.stack])
        self.assertFalse(session.state.cards[reef.object_id].tapped)
        self.assertEqual({}, session.state.cards[payer.object_id].counters)
        self.assertEqual(life, session.state.players["A"].life)
        self.assertIsNone(session.packet("pilot:B", full=True)["decision"])
        self.assertNotIn(hidden.ref, json.dumps(session.packet("pilot:A", full=True)))
        for mutate in ("amount", "payer", "kind", "binding"):
            forged = deepcopy(session.state.pending_decision.continuation)
            if mutate == "amount":
                forged["priority_response"][BLIGHT_CAST_PAYMENT_FIELD]["amount"] = 1
            elif mutate == "payer":
                forged["priority_response"][BLIGHT_CAST_PAYMENT_FIELD]["payer_ref"] = doc.ref
            elif mutate == "kind":
                forged["replacement_batch"]["events"][0]["payload"]["counter_name"] = "loyalty"
            else:
                del forged["priority_response"][BLIGHT_CAST_PAYMENT_FIELD]
            with self.subTest(mutate=mutate), self.assertRaises(ReplacementEffectError):
                ReplacementContinuation.from_dict(forged)
        options = session.packet("pilot:A", full=True)["decision"]["ctx"]["options"]
        selected = next(row["id"] for row in options if doc.ref in row["id"])
        session = self.replay(session, load=True)
        before = authoritative_state_hash(session.state)
        for principal, value in (("pilot:B", selected), ("pilot:A", "invalid-replacement")):
            rejected = session.act(principal, {"action_id": "choose", "replacement": value})
            self.assertFalse(rejected.ok, rejected.summary)
            self.assertEqual(before, authoritative_state_hash(session.state))
        self.choose(session, replacement=selected)
        self.assertTrue(session.state.cards[reef.object_id].tapped)
        self.assertEqual(6, session.state.cards[payer.object_id].counters["-1/-1"])
        self.assertEqual(life, session.state.players["A"].life)
        self.assertFalse(any(session.state.players["A"].mana_pool.values()))
        self.assertIsNone(self.resolve(session))
        self.assertEqual("graveyard", session.state.cards[opponent_spell.object_id].zone)
        self.assertEqual("graveyard", session.state.cards[spell.object_id].zone)
        self.replay(session, load=True)

    def test_blight_cast_witness_detects_omitted_counter_payment(self):
        def omit_payment(*args):
            return args[5]["card"]

        with patch("quorune.rules.casting.commit._commit_counter_placement_additional_cost", side_effect=omit_payment):
            with self.assertRaisesRegex(AssertionError, "chosen creature must pay Blight"):
                self.test_actual_bogslithers_embrace_reserves_one_payer_and_exiles()


_SPIRAL_INTO_SOLITUDE = {
    "oracle_id": "d8599f06-f030-4575-8497-307a4d7ec182",
    "name": "Spiral into Solitude",
    "mana_cost": "{1}{W}",
    "cmc": 2.0,
    "type_line": "Enchantment \u2014 Aura",
    "oracle_text": (
        "Enchant creature\n"
        "Enchanted creature can't attack or block.\n"
        "{1}{W}, Blight 1, Sacrifice this Aura: Exile enchanted creature. "
        "(To blight 1, put a -1/-1 counter on a creature you control.)"
    ),
    "power": None,
    "toughness": None,
    "loyalty": None,
    "defense": None,
    "colors": ["W"],
    "color_identity": ["W"],
    "keywords": ["Blight", "Enchant"],
    "produced_mana": [],
    "layout": "normal",
    "released_at": "2026-01-23",
    "legalities": {
        "alchemy": "legal",
        "brawl": "legal",
        "commander": "legal",
        "competitivebrawl": "legal",
        "duel": "legal",
        "future": "legal",
        "gladiator": "legal",
        "historic": "legal",
        "legacy": "legal",
        "modern": "legal",
        "oathbreaker": "legal",
        "oldschool": "not_legal",
        "pauper": "legal",
        "paupercommander": "legal",
        "penny": "not_legal",
        "pioneer": "legal",
        "predh": "not_legal",
        "premodern": "not_legal",
        "standard": "legal",
        "standardbrawl": "legal",
        "timeless": "legal",
        "tlr": "legal",
        "vintage": "legal",
    },
}

_SPIRAL_INTO_SOLITUDE_RULINGS = [
    {
        "oracle_id": "d8599f06-f030-4575-8497-307a4d7ec182",
        "published_at": "2025-11-17",
        "source": "wotc",
        "comment": "All of the -1/-1 counters must be put on a single creature. You can't choose to split them up between multiple creatures.",
    },
    {
        "oracle_id": "d8599f06-f030-4575-8497-307a4d7ec182",
        "published_at": "2025-11-17",
        "source": "wotc",
        "comment": "Once you've announced that you're casting a spell or activating an ability, players can't take actions until you've finished doing so. Notably, opponents can't try to destroy or otherwise remove your creatures to stop you from blighting as part of paying the cost of that spell or ability.",
    },
    {
        "oracle_id": "d8599f06-f030-4575-8497-307a4d7ec182",
        "published_at": "2025-11-17",
        "source": "wotc",
        "comment": "The creature you choose to put -1/-1 counters on doesn't have to have enough toughness to survive the process. For example, if you blight 2, you can choose to put the counters on a 1/1 creature you control.",
    },
    {
        "oracle_id": "d8599f06-f030-4575-8497-307a4d7ec182",
        "published_at": "2025-11-17",
        "source": "wotc",
        "comment": "If a creature has +1/+1 counters and -1/-1 counters on it, state-based actions remove the same number of each so that it has only one kind of those counters on it. For example, if a creature has three +1/+1 counters on it and two -1/-1 counters are put on it, state-based actions will remove two of each of those kinds of counters, leaving the creature with just one +1/+1 counter.",
    },
    {
        "oracle_id": "d8599f06-f030-4575-8497-307a4d7ec182",
        "published_at": "2025-11-17",
        "source": "wotc",
        "comment": "If you can't place -1/-1 counters on any creatures you control (probably because you control no creatures), you can't choose to blight.",
    },
    {
        "oracle_id": "d8599f06-f030-4575-8497-307a4d7ec182",
        "published_at": "2025-11-17",
        "source": "wotc",
        "comment": "If a creature that has +1/+1 counters on it receives enough -1/-1 counters to cause it to be destroyed by lethal damage or put into its owner's graveyard for having 0 or less toughness, effects that refer to the counters on that creature when it died will see all of those +1/+1 and -1/-1 counters.",
    },
]


class SpiralIntoSolitudeTests(unittest.TestCase):
    register_fixture_cards_on_add = True
    Witnesses = reflexive_witnesses.ReflexivePaymentRuntimeTests
    session = Witnesses.session
    add = Witnesses.add
    prepare = Witnesses.prepare
    checkpoint = Witnesses.checkpoint
    resolve = Witnesses.resolve
    replay = Witnesses.replay
    assert_normal_admission = counter_witnesses.CounterCostReplacementChainTests.assert_normal_admission

    @classmethod
    def setUpClass(cls):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from scripts.build_test_database import build_fixture_database

        cls.temporary = TemporaryDirectory()
        cls.addClassCleanup(cls.temporary.cleanup)
        root = Path(cls.temporary.name)
        extra = root / "spiral-into-solitude.json"
        extra.write_text(json.dumps({
            "cards": [_SPIRAL_INTO_SOLITUDE],
            "rulings": _SPIRAL_INTO_SOLITUDE_RULINGS,
            "schema_version": 1,
            "source": "Scryfall Oracle/rulings subset for offline tests",
        }), encoding="utf-8")
        db_path = root / "spiral-into-solitude.sqlite3"
        build_fixture_database([
            ROOT / "tests/fixtures/bound-effect-program-cards.json",
            ROOT / "tests/fixtures/counter-prohibition-cards.json",
            ROOT / "tests/fixtures/blight-cards.json",
            extra,
        ], db_path)
        native_fixture.finish_native_database(
            cls, db_path, deck_name="SpiralIntoSolitude",
            commander="Generic Bound Commander", land="Generic Bound Plains",
            land_count=16, cleanup_database=True,
        )

    def _activation_offer(self, session, source):
        actions = session.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        return next((row for row in actions if row.get("source") == source.ref and row["id"].startswith("activate:")), None)

    def _cast_aura(self, session, aura, target):
        actions = session.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        action = next(row for row in actions if row.get("card") == aura.ref)
        scenario.accepted_action(self, session.act, "pilot:A", {
            "action_id": action["id"], "targets": [target.ref], "pay": "auto",
        })
        self.assertIsNone(self.resolve(session))

    def test_spiral_into_solitude_compiles_with_blight_and_sacrifice_source(self):
        from types import SimpleNamespace
        from quorune.abilities import ActivatedAbility
        from quorune.rules.selected_counter_costs import (
            blight_activation_cost_is_closed,
            selected_counter_runtime_dependencies,
        )

        card = self.db.lookup("Spiral into Solitude", fuzzy=False)
        ir = compile_oracle_card(card, capability_registry=self.registry, capability_profile="commander_review")
        self.assertEqual("exact", ir.status, ir.material_residuals)
        node, = [node for face in ir.faces for node in face.nodes if node.kind == "activated_ability"]
        self.assertIn(BLIGHT_ACTIVATION_COST_CAPABILITY, node.capability_dependencies)
        self.assertTrue(node.cost.get("sacrifice_source"))
        self.assertEqual("blight", node.cost["choices"][0]["k"])
        self.assertEqual(1, node.cost["choices"][0]["amount"])

        value = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        capability = next(row for row in value["capabilities"] if row["id"] == BLIGHT_ACTIVATION_COST_CAPABILITY)
        capability.update(status="blocked", blockers=["test activation cost capability withdrawal"])
        withdrawn = CapabilityRegistry(value)
        withdrawn.mark_evidence_verified("0" * 64)
        self.assertNotEqual("exact", compile_oracle_card(
            card, capability_registry=withdrawn, capability_profile="commander_review",
        ).status)

        choice = CostChoice(BLIGHT_ACTIVATION_COST_KIND, card_type="creature", counter_amount=1)
        battlefield_ability = ActivatedAbility(
            ability_id="test_bf", line_index=0,
            oracle_line="{1}{W}, Blight 1, Sacrifice this Aura: Exile enchanted creature.",
            cost_text="{1}{W}, Blight 1, Sacrifice this Aura",
            effect_text="Exile enchanted creature.", zones=("battlefield",),
            mana={"GENERIC": 1, "W": 1}, sacrifice_source=True,
            choices=(choice,),
        )
        graveyard_ability = ActivatedAbility(
            ability_id="test_gy", line_index=0,
            oracle_line="{1}{W}, Blight 1, Sacrifice this Aura: Exile enchanted creature.",
            cost_text="{1}{W}, Blight 1, Sacrifice this Aura",
            effect_text="Exile enchanted creature.", zones=("graveyard",),
            mana={"GENERIC": 1, "W": 1}, sacrifice_source=True,
            choices=(choice,),
        )
        self.assertTrue(blight_activation_cost_is_closed(battlefield_ability))
        self.assertFalse(blight_activation_cost_is_closed(graveyard_ability))
        graveyard_program = SimpleNamespace(
            event="activate", active_zone="graveyard", capability_dependencies=(BLIGHT_ACTIVATION_COST_CAPABILITY,),
            cost_schema={"sacrifice_source": True, "choices": [{"k": "blight", "n": 1, "z": "battlefield", "t": "creature", "amount": 1}]},
        )
        with self.assertRaises(ValueError):
            selected_counter_runtime_dependencies(graveyard_program)

    def test_spiral_into_solitude_blight_and_sacrifice_exiles_enchanted_creature(self):
        session = self.session(741201)
        engine = session.engine
        aura = self.add(engine, "Spiral into Solitude", zone="hand")
        payer = self.add(engine, "Generic Bound Body", ref="spiral-payer")
        enemy = self.add(engine, "Generic Bound Body", seat="B", ref="spiral-enemy")
        for card in (aura, payer, enemy):
            self.assert_normal_admission(session, card)
        scenario.prepare_checkpoint(self, session, mana={"C": 2, "W": 2})
        self._cast_aura(session, aura, enemy)
        self.assertEqual(enemy.object_id, session.state.cards[aura.object_id].attached_to)
        action = self._activation_offer(session, aura)
        self.assertIsNotNone(action)
        self.assertEqual({"GENERIC": 1, "W": 1}, action["cost_summary"]["m"])
        offer = action["choice_schema"]["cost_cards"]
        self.assertEqual([payer.ref], offer["legal_refs"])
        before = authoritative_state_hash(session.state)
        for principal, changes in (
            ("pilot:B", {"cost_cards": [payer.ref]}),
            ("pilot:A", {"cost_cards": [enemy.ref]}),
            ("pilot:A", {"cost_cards": []}),
        ):
            scenario.rejected_action(self, session.act, principal, {"action_id": action["id"], "pay": "auto", **changes})
            self.assertEqual(before, authoritative_state_hash(session.state))
        accepted = scenario.accepted_action(self, session.act, "pilot:A", {
            "action_id": action["id"], "cost_cards": [payer.ref], "pay": "auto",
        })
        self.assertEqual("graveyard", session.state.cards[aura.object_id].zone)
        self.assertEqual(1, session.state.cards[payer.object_id].counters.get("-1/-1", 0))
        self.assertIsNone(self.resolve(session))
        self.assertEqual("exile", session.state.cards[enemy.object_id].zone)
        self.replay(session, load=True)

    def test_spiral_into_solitude_unpayable_without_eligible_blight_creature(self):
        session = self.session(741202)
        engine = session.engine
        aura = self.add(engine, "Spiral into Solitude", zone="hand")
        enemy = self.add(engine, "Generic Bound Body", seat="B")
        self.assert_normal_admission(session, aura)
        scenario.prepare_checkpoint(self, session, mana={"C": 2, "W": 2})
        self._cast_aura(session, aura, enemy)
        self.assertIsNone(self._activation_offer(session, aura))
        payer = self.add(engine, "Generic Bound Body", ref="spiral-solemnity-payer")
        self.add(engine, "Solemnity", seat="B")
        engine.permissions.invalidate_current()
        scenario.prepare_checkpoint(self, session, mana={"C": 1, "W": 1})
        self.assertIsNone(self._activation_offer(session, aura))
        self.assertEqual("battlefield", session.state.cards[aura.object_id].zone)
        self.assertEqual({}, session.state.cards[payer.object_id].counters)
        self.replay(session, load=True)
