import unittest
from dataclasses import replace
from unittest.mock import patch

import test_slicer_native as slicer
from quorune.model import StackItem
from quorune.rules.casting import commit


class CommitTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        slicer.SlicerNativeTests.setUpClass()
        cls.addClassCleanup(slicer.SlicerNativeTests.tearDownClass)

    def test_exile_payment_dispatch(self):
        fixture = slicer.SlicerNativeTests()
        game = fixture.session(289702)
        card = fixture.add(game.engine, slicer.CARD, zone="exile", ref="converted")
        card.annotations["cast_from"] = ["exile"]
        fixture.ready(game, card, mana={"C": 2, "R": 1})
        fixture.priority(game, "A")
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        option = "more_than_meets_the_eye"
        action, = [a for a in actions if a.get("face") == slicer.BACK
                   and any(p["id"] == option for p in a.get("cost_options", ()))]
        command = {"action_id": action["id"], "face": slicer.BACK, "cost_option": option, "pay": "auto"}
        dispatch = commit._finish_cast_event_dispatch
        start = commit._commit_cast_costs_and_stack

        def seed_prior(host, proposal, response):
            host.state.stack.append(StackItem("prior", "prior", kind, "B", "prior",
                                              context={"mana_spent_total": 2}))
            return start(host, proposal, response)

        def change(host, *args, **kwargs):
            dispatch(host, *args, **kwargs)
            stack = host.state.stack
            row = stack[index]
            stack[index] = replace(row, context=dict(row.context, mana_spent_total=99))

        for kind, index in (("activated_ability", 0), ("spell", 0), ("activated_ability", 1)):
            with self.subTest(kind=kind, index=index), patch.object(
                commit, "_commit_cast_costs_and_stack", side_effect=seed_prior
            ), patch.object(commit, "_finish_cast_event_dispatch", side_effect=change) as reached:
                fixture.reject(game, "A", dict(command))
                reached.assert_called_once()
        fixture.cast_face(game, card, converted=True)
        loaded = fixture.replay(game, load=True)
        self.assertEqual(slicer.BACK, fixture.current(loaded, card).active_face)

    def test_rebuilt_history_retains_price_and_allows_new_targets(self):
        prior = StackItem("old", "old", "spell", "B", "old", context={"kicked": True})
        current = StackItem("new", "new", "spell", "C", "new")
        capture = commit._StackPayment.capture
        history = (capture(prior),)
        live = [current, replace(prior, targets=["D"])]
        commit._StackPayment.validate_stack(live, history, capture(current))
        live[1] = replace(prior, context={"kicked": False})
        with self.assertRaises(commit.CastProposalError):
            commit._StackPayment.validate_stack(live, history, capture(current))


class ActivationHistoryTests(unittest.TestCase):
    def test_crew_payment_survives_stifle_cast(self):
        from copy import deepcopy
        from test_impl241_37 import CrewPaymentTests

        CrewPaymentTests.setUpClass()
        self.addCleanup(CrewPaymentTests.tearDownClass)
        fixture = CrewPaymentTests()
        session = fixture.session(2896018)
        source = fixture.add(session.engine, "Mighty Servant of Leuk-o")
        payer = fixture.add(session.engine, "Hotshot Mechanic")
        counter = fixture.add(session.engine, "Stifle", seat="B", zone="hand")
        fixture.prepare(session)
        session.state.players["B"].mana_pool.update({"U": 1})
        fixture.checkpoint(session)
        receipt = fixture.activate(session, source, payer)
        prior = session.state.stack[-1]
        history = (commit._StackPayment.capture(prior),)
        fixture.cast(session, "B", counter, (receipt.activation_ref,))
        current = session.state.stack[-1]
        payment = commit._StackPayment.capture(current)
        validate = commit._StackPayment.validate_stack
        validate(session.state.stack, history, payment)
        for field, value in (("cost_objects", [source.ref]), ("cost_object_snapshots", []),
                             ("cost_mana_value_plus_one", 99)):
            with self.subTest(field=field):
                rebuilt = replace(prior, context=deepcopy(prior.context))
                rebuilt.context[field] = value
                with self.assertRaises(commit.CastProposalError):
                    validate([rebuilt, current], history, payment)

        alias = replace(prior, context=dict(prior.context))
        validate([alias, current], history, payment)
        alias.context["cost_object_snapshots"][0]["zone_change_counter"] += 1
        with self.assertRaises(commit.CastProposalError):
            validate([alias, current], history, payment)
