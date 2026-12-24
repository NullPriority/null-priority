import unittest
from types import SimpleNamespace
from unittest.mock import patch

import test_casting_spells_rules as fixture
from quorune.record import authoritative_state_hash
from quorune.rules.casting import commit
from quorune.rules.random_discard_additional_cost import FixedRandomDiscardAdditionalCost


class JoinCommit(unittest.TestCase):
    setUpClass = classmethod(fixture.CastingSpellRuleTests.setUpClass.__func__)
    tearDownClass = classmethod(fixture.CastingSpellRuleTests.tearDownClass.__func__)
    make_session = fixture.CastingSpellRuleTests.make_session
    card = staticmethod(fixture.CastingSpellRuleTests.card)

    def test_identity(self):
        for replace in (False, True):
            session = self.make_session(60101)
            engine = session.engine
            island = self.card(session, "A", "Island")
            ring = self.card(session, "A", "Sol Ring")
            engine.move_card(island.object_id, "battlefield", controller="A", log=False)
            engine.move_card(ring.object_id, "hand", log=False)
            decision = engine._issue_priority("A")
            capability = engine.permissions.capability_for("pilot:A")
            self.assertEqual(decision.decision_id, capability.decision_id)
            before = authoritative_state_hash(engine.state)
            seen = []
            pay = commit._commit_cast_mana

            def observe(host, *args, **kwargs):
                from copy import deepcopy
                seen.append(host.state.stack[-1])
                result = pay(host, *args, **kwargs)
                if replace:
                    host.state.stack[-1] = deepcopy(seen[-1])
                return result

            with patch.object(commit, "_commit_cast_mana", observe):
                result = engine.try_submit(token=capability.token, principal="pilot:A",
                                           action="cast", payload={"card": ring.ref, "pay": "auto"})
            self.assertEqual(len(seen), 1)
            self.assertEqual(result.ok, not replace)
            if replace:
                self.assertEqual(before, authoritative_state_hash(engine.state))
            else:
                self.assertIs(engine.state.stack[-1], seen[0])
                self.assertEqual(seen[0].mana_colors_spent, ("U",))
                self.assertEqual(seen[0].context["mana_spent_total"], 1)

    def test_random(self):
        leaf = {"kind": "random_discard", "cost_position": 0}
        option = {"additional_costs": [FixedRandomDiscardAdditionalCost().to_descriptor()]}
        commit._validate_random_leaf(dict(option, selected_additional_costs=[leaf]))
        for rows in ([], [leaf, leaf], [dict(leaf, cost_position=False)]):
            with self.assertRaises(commit.CastProposalError):
                commit._validate_random_leaf(dict(option, selected_additional_costs=rows))
        with self.assertRaises(commit.CastProposalError):
            commit._validate_random_leaf({"selected_additional_costs": [leaf]})

    def test_reveal(self):
        host = SimpleNamespace(seats=["A", "B", "C", "D"])
        card = SimpleNamespace(zone="exile", object_kind="card", face_down=True, known_to=["A"], annotations={})
        with patch.object(commit, "_face_down_method_spec_from_details", return_value=object()):
            commit._reveal_cast_source(host, card, {})
        self.assertTrue(card.face_down)
        self.assertEqual(card.known_to, ["A"])
        commit._reveal_cast_source(host, card, {})
        self.assertFalse(card.face_down)
        self.assertEqual(card.revealed_to, host.seats)

    def test_converted(self):
        from quorune.disturb_model import MORE_THAN_MEETS_THE_EYE_COST_ID
        from quorune.rules.casting import disturb_costs

        proposal = SimpleNamespace(seat="A", face="Back", origin="hand", cost_option_id="wrapped",
                                   type_line="Creature")
        details = {"selected_cost_option": {"kind": "alternate", "id": "wrapped"}}
        with patch.object(commit, "prospective_cast_card", return_value=object()), \
                patch.object(commit, "underlying_cast_cost_option_id", return_value=MORE_THAN_MEETS_THE_EYE_COST_ID), \
                patch.object(disturb_costs, "more_than_meets_the_eye_back_face", return_value=None):
            with self.assertRaises(commit.CastProposalError) as error:
                commit._revalidate_cast_contracts(None, proposal, None, None, None, details, {})
            self.assertEqual(error.exception.reason, "stale_converted_cast")
