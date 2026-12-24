from types import SimpleNamespace as NS
from unittest import TestCase
from unittest.mock import patch

import test_fixed_overload as fixtures
from quorune.casualty_model import CASUALTY_HANDLER
from quorune.compiler.casualty_nodes import printed_casualty_specs
from quorune.rules.casting import casualty_costs as costs
from quorune.session import _state_projector


class Projection(TestCase):
    @classmethod
    def setUpClass(cls):
        fixture = fixtures.FixedOverloadRuntimeTests
        fixture.setUpClass()
        cls.addClassCleanup(fixture.tearDownClass)
        cls.actions = fixture()

    def test_public_text(self):
        actions = self.actions
        for paid in (True, False):
            session = actions.session(70296088 + int(paid))
            source = actions.add(session.engine, 'Electrickery', zone='hand', ref='rewrite')
            target = actions.add(session.engine, 'Llanowar Elves', seat='B', ref='opposing')
            actions.assert_closed(session, source)
            actions.prepare(session, mana={'R': 1, 'C': int(paid)})
            actions.checkpoint(session)
            if paid:
                actions.cast_overloaded(session, source)
            else:
                actions.cast(session, 'A', source, [target.ref])
            for current in (session, actions.replay(session, load=True)):
                projector = _state_projector(actions.db, current.engine)
                for viewer in ('pilot:A', 'pilot:B', 'pilot:C', 'pilot:D', 'spectator'):
                    row = projector._stack_snapshot(viewer)[0]
                    if paid:
                        self.assertIn('to each creature', row['o'])
                    else:
                        self.assertNotIn('o', row)
                    self.assertEqual([] if paid else [target.ref], row.get('targets', []))
                self.assertIn('to target creature', current.engine.card_record(
                    current.state.cards[source.object_id]).oracle_text)


class Declarations(TestCase):
    def test_casualty(self):
        record = NS(oracle_id='id', layout='normal', faces=(), type_line='Sorcery',
                    oracle_text='Casualty 2\nCasualty 1\nDraw a card.')
        first, second = printed_casualty_specs(record).values()
        rows = [NS(handlers=[{'handler_id': CASUALTY_HANDLER, 'spec': spec}], trusted=True)
                for spec in (second, first)]
        host = NS(card_record=lambda _: record, semantic_program_is_current_trusted=lambda p: p.trusted,
                  semantics=NS(runtime_handler_programs_for_oracle=lambda *a, **k: rows))
        registry = NS(lower=lambda desc, _: (desc['spec'],))
        base = [{'id': 'normal'}]

        def offer():
            return costs.expand_casualty_options(host, 'A', NS(annotations={}), base,
                suppress_source_costs=False, mechanics=(), mandatory=False)

        with patch.object(costs, 'default_cast_cost_component_registry', return_value=registry), \
                patch.object(costs, 'program_has_complete_card_program_admission', return_value=True), \
                patch.object(costs, '_eligible', return_value=['one', 'two']):
            options = offer()
            self.assertEqual(5, len(options))
            self.assertEqual([first.to_dict(), second.to_dict()], options[3]['casualty_spec'])
            rows[0].trusted = False
            self.assertEqual([], offer())
            rows.pop(0)
            self.assertEqual([], offer())
            rows.append(rows[0])
            self.assertEqual([], offer())
            self.assertEqual([{'id': 'normal'}], base)
