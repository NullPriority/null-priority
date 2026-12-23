import scenario_protocol_fixture as scenario
import unittest
from copy import copy
from types import SimpleNamespace

import test_temporary_target_interactions as fixture
from quorune.errors import GameRuleError, StateInvariantError
from quorune.rules.casting import commit
from quorune.stack_resolution import complete_stack_resolution
from quorune.target_source import stack_targeting_source


class StackTests(fixture.InheritedNativeFixture, unittest.TestCase):
    setUpClass = classmethod(fixture.FixedTargetColorTests.setUpClass.__func__)

    def test_live_color(self):
        session = self.session(112304)
        engine = session.engine
        bear = self.add(engine, "Grizzly Bears", zone="hand")
        moon = self.add(engine, "Moonlace", zone="hand")
        self.add(engine, "Island", ref="current-spell-island")
        scenario.prepare_checkpoint(self, session, mana={"C": 1, "G": 1})
        self.cast(session, "A", bear)
        spell = session.state.stack[-1]
        self.assertEqual(stack_targeting_source(engine, spell).colors, frozenset("G"))
        self.cast(session, "A", moon, [spell.ref])
        self.resolve_top(session)
        spell = session.state.stack[-1]
        self.assertFalse(stack_targeting_source(session.engine, spell).colors)
        alias = copy(spell)
        alias.stack_id += "-alias"
        alias.ref += "-alias"
        session.state.stack.append(alias)
        with self.assertRaisesRegex(StateInvariantError, "Multiple spells"):
            complete_stack_resolution(session.engine, item=spell, destination="battlefield",
                                      prepared_replacement=None)
        self.assertIs(session.state.stack.pop(), alias)
        self.assertIsNone(self.resolve(session))
        entered = session.state.cards[bear.object_id]
        self.assertEqual(entered.zone, "battlefield")
        self.assertFalse(session.engine._effective_card_data(entered)["colors"])
        with self.assertRaises(GameRuleError):
            stack_targeting_source(session.engine, spell)
        self.replay(session, load=True)

    def test_explicit_targets(self):
        proposal = SimpleNamespace(targets=())
        item = SimpleNamespace(controller="A", targets=[])
        commit._validate_cast_targets(item, proposal)
        item.targets.append(item.controller)
        with self.assertRaises(commit.CastProposalError):
            commit._validate_cast_targets(item, proposal)
        proposal.targets = ("A",)
        commit._validate_cast_targets(item, proposal)
