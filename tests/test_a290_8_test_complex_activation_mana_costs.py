from __future__ import annotations
import unittest
import common
import test_complex_activation_mana_costs as fixtures
import json
from pathlib import Path
import tempfile
from unittest import mock
from quorune.projection import StateProjector
from quorune.record import authoritative_state_hash, checkpoint_envelope, replay_record
from quorune.rules.activation.commit import commit_activation
from quorune.rules.activation.model import ActivationProposalError, ActivationProposalRequest
from quorune.rules.activation.proposal import build_activation_proposal


class ComplexActivationManaRuntimeTests(unittest.TestCase):
    setUpClass = fixtures.ComplexActivationManaRuntimeTests.__dict__["setUpClass"]
    tearDownClass = fixtures.ComplexActivationManaRuntimeTests.__dict__["tearDownClass"]
    session = fixtures.ComplexActivationManaRuntimeTests.__dict__["session"]
    permanent = fixtures.ComplexActivationManaRuntimeTests.__dict__["permanent"]
    set_priority = fixtures.ComplexActivationManaRuntimeTests.__dict__["set_priority"]
    offers = fixtures.ComplexActivationManaRuntimeTests.__dict__["offers"]
    offer = fixtures.ComplexActivationManaRuntimeTests.__dict__["offer"]
    resolve = fixtures.ComplexActivationManaRuntimeTests.__dict__["resolve"]

    def test_tap_symbol_rechecks_state_and_controller_before_payment(self):
        for change, reason in (("tap", "tap_cost_unpayable"), ("control", "stale_source")):
            with self.subTest(change=change):
                session = self.session("Hybrid Channel", seed=174_010_023, players=4)
                engine = session.engine
                source = self.permanent(engine, "Hybrid Channel")
                engine.state.players["A"].mana_pool.update({"U": 1, "W": 1})
                self.set_priority(engine)
                ability = engine._activated_abilities(source)[0]
                option = next(p for p in ability.mana_cost_options if p.requirements["U"])
                request = ActivationProposalRequest.from_submission("A", {
                    "source": source.ref, "from": "battlefield", "ability": ability.ability_id,
                    "cost_option": option.option_id,
                })
                proposal = build_activation_proposal(engine, request)
                if change == "tap":
                    source.tapped = True
                else:
                    engine.change_control(source.object_id, "C", reason="Transfer before payment")
                before = authoritative_state_hash(engine.state)
                with self.assertRaises(ActivationProposalError) as blocked:
                    commit_activation(engine, proposal, {"pay": "manual", "payment": {"U": 1}})
                self.assertEqual(blocked.exception.reason, reason)
                self.assertEqual(authoritative_state_hash(engine.state), before)

    def test_untap_permission_precedes_stun_and_rejects_invalid_count(self):
        from quorune.rules.activation.availability import source_symbol_availability
        from quorune.rules.activation.proposal import validate_source_symbols

        session = self.session("Hybrid Untap Channel", seed=174_010_024)
        engine = session.engine
        source = self.permanent(engine, "Hybrid Untap Channel")
        source.tapped = True
        ability = engine._activated_abilities(source)[0]
        for count in (True, "1", -1, 1.5):
            source.counters["stun"] = count
            self.assertEqual(source_symbol_availability(engine, "A", source, ability),
                             ("unavailable", "untap_cost_unavailable"))
            with self.assertRaises(ActivationProposalError):
                validate_source_symbols(engine, "A", source, ability)
        source.counters["stun"] = 1
        before = authoritative_state_hash(engine.state)
        with mock.patch("quorune.rules.untap_permissions.untap_is_permitted", return_value=False):
            self.assertEqual(source_symbol_availability(engine, "A", source, ability),
                             ("unavailable", "untap_cost_prohibited"))
            with self.assertRaises(ActivationProposalError) as denied:
                validate_source_symbols(engine, "A", source, ability)
            self.assertEqual(denied.exception.reason, "untap_cost_prohibited")
        self.assertEqual(before, authoritative_state_hash(engine.state))
        self.assertIsNone(source_symbol_availability(engine, "A", source, ability))

    def test_stun_replaces_untap_cost_once_and_replays(self):
        session = self.session("Hybrid Untap Channel", seed=174_010_021, players=4)
        engine = session.engine
        source = self.permanent(engine, "Hybrid Untap Channel")
        source.tapped = True
        source.counters["stun"] = 2
        engine.state.players["A"].mana_pool.update({"U": 1, "C": 1})
        self.set_priority(engine)
        ability = engine._activated_abilities(source)[0]
        option = next(p for p in ability.mana_cost_options if p.requirements["U"])
        action = self.offer(session, source, ability)
        session.initial_checkpoint = checkpoint_envelope(engine.state)
        session.commands.clear()
        session.decisions.clear()
        before = {s: len(engine.state.players[s].zones["hand"]) for s in engine.seats}
        accepted = session.act("pilot:A", {
            "action_id": action["id"], "cost_option": option.option_id,
            "pay": "manual", "payment": {"U": 1, "C": 1},
        })
        self.assertTrue(accepted.ok, accepted.summary)
        self.assertTrue(source.tapped)
        self.assertEqual(source.counters["stun"], 1)
        self.assertFalse(any(engine.state.players["A"].mana_pool.values()))
        self.resolve(session)
        for opponent in ("B", "C", "D"):
            view = json.dumps(StateProjector(self.db, engine.state)._snapshot("pilot:" + opponent))
            self.assertNotIn(source.object_id, view)
        for seat in engine.seats:
            self.assertEqual(len(engine.state.players[seat].zones["hand"]), before[seat] + (seat == "A"))
        expected = authoritative_state_hash(engine.state)
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "stun-untap-cost"
            session.save(path)
            replay = replay_record(path, self.db, verify=True)
        self.assertTrue(replay["ok"], replay)
        self.assertEqual(expected, replay["final_state_hash"])

    def test_stale_untap_cost_does_not_spend_or_remove_stun(self):
        session = self.session("Hybrid Untap Channel", seed=174_010_022)
        engine = session.engine
        source = self.permanent(engine, "Hybrid Untap Channel")
        source.tapped = True
        source.counters["stun"] = 1
        engine.state.players["A"].mana_pool.update({"U": 1, "C": 1})
        self.set_priority(engine)
        ability = engine._activated_abilities(source)[0]
        option = next(p for p in ability.mana_cost_options if p.requirements["U"])
        request = ActivationProposalRequest.from_submission("A", {
            "source": source.ref, "from": "battlefield", "ability": ability.ability_id,
            "cost_option": option.option_id,
        })
        proposal = build_activation_proposal(engine, request)
        source.tapped = False
        before = authoritative_state_hash(engine.state)
        with self.assertRaises(ActivationProposalError):
            commit_activation(engine, proposal, {"pay": "manual", "payment": {"U": 1, "C": 1}})
        self.assertEqual(before, authoritative_state_hash(engine.state))
        self.assertEqual(engine.state.cards[source.object_id].counters["stun"], 1)
