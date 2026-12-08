"""Unverified source witnesses for the self-entry paid opponent-target child."""
import unittest


from quorune.compiler.entry_opponents_destroy_reflexive import BODY
from quorune.compiler.per_player_target_sets import per_player_target_set_template
from quorune.reflexive_trigger_model import BOUND_REFLEXIVE_PROGRAM_VERSION, ReflexiveTriggerProgram
from quorune.rules.entry_opponents_destroy_reflexive import entry_opponents_destroy_child_capabilities


class EntryOpponentsDestroyShapeTests(unittest.TestCase):
    def test_child_has_one_optional_public_target_per_opponent(self):
        compiled = per_player_target_set_template(BODY)
        self.assertIsNotNone(compiled)
        _, effects, schema, mechanics = compiled
        child = ReflexiveTriggerProgram(effects, schema, mechanics, schema_version=BOUND_REFLEXIVE_PROGRAM_VERSION)
        self.assertTrue(entry_opponents_destroy_child_capabilities(child))
        self.assertEqual(schema['controller_relation'], 'opponent')
        self.assertIs(schema['distinct_controllers'], True)
        self.assertIs(schema['retain_controller'], True)
        self.assertEqual(set(schema['types_any']), {'creature', 'planeswalker'})

    def test_changed_target_or_operation_has_no_authority(self):
        _, effects, schema, mechanics = per_player_target_set_template(BODY)
        for altered in ({**schema, 'controller_relation': 'any'}, {**schema, 'retain_controller': False}):
            child = ReflexiveTriggerProgram(effects, altered, mechanics, schema_version=BOUND_REFLEXIVE_PROGRAM_VERSION)
            self.assertFalse(entry_opponents_destroy_child_capabilities(child))
        child = ReflexiveTriggerProgram(({**effects[0], 'op': 'exile_permanent_targets'},), schema,
                                        mechanics, schema_version=BOUND_REFLEXIVE_PROGRAM_VERSION)
        self.assertFalse(entry_opponents_destroy_child_capabilities(child))

    def test_runtime_frame_and_exact_price_are_independently_bound(self):
        from types import SimpleNamespace
        from quorune.compiler.fixed_effect_payment_templates import fixed_effect_payment_spec
        from quorune.rules.entry_opponents_destroy_reflexive import validate_entry_opponents_destroy_parent
        _, effects, schema, mechanics = per_player_target_set_template(BODY)
        child = ReflexiveTriggerProgram(effects, schema, mechanics, schema_version=BOUND_REFLEXIVE_PROGRAM_VERSION)
        program = SimpleNamespace(event='permanent.enter.self', active_zone='battlefield', ability_id='trigger:entry',
            event_condition=None, cost_schema=None, handlers=(), capability_dependencies=())
        validate_entry_opponents_destroy_parent(program, fixed_effect_payment_spec('pay {2}'), child)
        for mutated in (SimpleNamespace(**{**vars(program), 'event':'creature.attacks'}),
                        SimpleNamespace(**{**vars(program), 'ability_id':'spell:forged'})):
            with self.assertRaises(ValueError):
                validate_entry_opponents_destroy_parent(mutated, fixed_effect_payment_spec('pay {2}'), child)
        with self.assertRaises(ValueError):
            validate_entry_opponents_destroy_parent(program, fixed_effect_payment_spec('pay {1}'), child)
    def test_native_grammar_rejects_neighboring_price_and_scope(self):
        from _quorune_rules_native import native_entry_opponents_destroy_reflexive_body as accepts
        text = 'You may pay {2}. When you do, ' + BODY
        self.assertTrue(accepts(text))
        for other in (text.replace('{2}', '{1}'), text.replace('opponent', 'player'),
                      text.replace('destroy', 'exile'), text.replace('planeswalker', 'artifact')):
            self.assertFalse(accepts(other))

class EntryOpponentsDestroyGameplayTests(__import__('inherited_composition_fixture').InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import json
        import tempfile
        from pathlib import Path
        from common import ROOT
        from quorune.carddb import CardDatabase
        from quorune.deck import DeckDefinition, DeckEntry
        from quorune.rules.capabilities import load_default_capability_registry
        from scripts.build_test_database import build_fixture_database

        cls.temporary = tempfile.TemporaryDirectory()
        folder = Path(cls.temporary.name)
        base = json.loads((ROOT / 'tests/fixtures/bound-effect-program-cards.json').read_bytes())
        cards = [row for row in base['cards'] if row['name'] in {'Generic Bound Commander', 'Generic Bound Plains', 'Generic Bound Body'}]
        source = {**base['cards'][0], 'oracle_id': '0540eaca-0e03-4831-955a-192ae2b87d35',
                  'name': "Lich's Relic", 'type_line': 'Artifact — Equipment', 'mana_cost': '{B}', 'cmc': 1,
                  'oracle_text': ('When this Equipment enters, you may pay {2}. When you do, for each opponent, '
                                  'destroy up to one target creature or planeswalker that player controls.\n'
                                  'Equipped creature gets +2/+1.\nEquip {2}'),
                  'power': None, 'toughness': None, 'colors': ['B'], 'color_identity': ['B'], 'keywords': ['Equip']}
        cards.append(source)
        fixture = folder / 'entry-opponents-destroy.json'
        fixture.write_text(json.dumps({**base, 'cards': cards, 'rulings': []}), encoding='utf-8')
        database = folder / 'entry-opponents-destroy.sqlite3'
        build_fixture_database([fixture], database)
        cls.db = CardDatabase(database)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition('Entry opponent choices', [DeckEntry('Generic Bound Commander', 1, 'commander'),
            DeckEntry('Generic Bound Plains', 30)], ['Generic Bound Commander'])

    def test_original_entry_payment_compiles_and_mutated_native_ingress_rejects(self):
        from unittest.mock import patch
        from quorune.oracle_ir import compile_oracle_card
        source = self.db.lookup("Lich's Relic", fuzzy=False)
        options = {'capability_registry': self.registry, 'capability_profile': 'commander_review'}
        result = compile_oracle_card(source, **options)
        self.assertEqual('exact', result.status, result.material_residuals)
        node = next(node for node in result.faces[0].nodes if node.event == 'permanent.enter.self')
        self.assertIsNone(node.target_schema)
        self.assertIsNotNone(node.effects[0]['reflexive_program']['target_schema'])
        from quorune.rules.entry_opponents_destroy_reflexive import CAPABILITY
        from quorune.rules.reflexive_payment_shapes import reflexive_payment_parts

        _, child = reflexive_payment_parts(node.effects[0])
        self.assertIn(CAPABILITY, entry_opponents_destroy_child_capabilities(child))
        with patch('quorune.rules.entry_opponents_destroy_reflexive.native_entry_opponents_destroy_child_matches',
                   return_value=False):
            self.assertFalse(entry_opponents_destroy_child_capabilities(child))
    def test_payment_precedes_independent_multiplayer_targets_and_replay(self):
        from quorune.record import authoritative_state_hash
        for pay in (False, True):
            with self.subTest(pay=pay):
                game = self.session(923600 + int(pay))
                source = self.add(game.engine, "Lich's Relic", zone='hand')
                own = self.add(game.engine, 'Generic Bound Body', ref='own-body')
                first = self.add(game.engine, 'Generic Bound Body', seat='B', ref='first-opponent-body')
                same = self.add(game.engine, 'Generic Bound Body', seat='B', ref='same-opponent-body')
                second = self.add(game.engine, 'Generic Bound Body', seat='C', ref='second-opponent-body')
                self.assert_closed(game, source)
                self.prepare(game, mana={'B': 1, 'C': 2})
                self.checkpoint(game)
                self.cast(game, 'A', source)
                self.assertEqual('semantic.choice', self.resolve(game).kind)
                parent = game.state.stack[-1]
                self.assertEqual(source.object_id, parent.source_object_id)
                self.assertFalse(parent.targets)
                before = authoritative_state_hash(game.state)
                self.assertFalse(game.act('pilot:B', {'action_id': 'choose', 'pay': pay}).ok)
                self.assertEqual(before, authoritative_state_hash(game.state))
                result = game.act('pilot:A', {'action_id': 'choose', 'pay': pay})
                self.assertTrue(result.ok, result.summary)
                if not pay:
                    self.assertFalse(any(item.context.get('reflexive_parent') == parent.ref for item in game.state.stack))
                else:
                    self.assertEqual('semantic.target', game.state.pending_decision.kind)
                    for bad in ([own.ref], [first.ref, same.ref]):
                        before = authoritative_state_hash(game.state)
                        self.assertFalse(game.act('pilot:A', {'action_id': 'choose', 'targets': bad}).ok)
                        self.assertEqual(before, authoritative_state_hash(game.state))
                    game = self.replay(game, load=True)
                    self.target(game, 'A', [first.ref, second.ref])
                    self.assertIsNone(self.resolve(game))
                    self.assertEqual('graveyard', game.state.cards[first.object_id].zone)
                    self.assertEqual('graveyard', game.state.cards[second.object_id].zone)
                    self.assertEqual('battlefield', game.state.cards[same.object_id].zone)
                self.assertEqual('battlefield', game.state.cards[own.object_id].zone)
                self.replay(game, load=True)
