"""Original death-occurrence toughness, target isolation and replay witnesses."""
import json
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch
from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database


TEXT = ('Reach, vigilance\nWhenever Colfenor or another creature you control dies, return up to one other '
        'target creature card with lesser toughness from your graveyard to your hand.')


class DeathToughnessReturnTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        folder = Path(cls.temporary.name)
        base = json.loads((ROOT/'tests/fixtures/bound-effect-program-cards.json').read_bytes())
        cards = [r for r in base['cards'] if r['name'] in {'Generic Bound Commander', 'Generic Bound Plains'}]
        def row(i, name, kind, cost, cmc, text='', power=None, toughness=None):
            return {**base['cards'][0], 'oracle_id': f'00000000-0000-4000-8000-{920600+i:012d}',
                    'name': name, 'type_line': kind, 'mana_cost': cost, 'cmc': cmc, 'oracle_text': text,
                    'power': power, 'toughness': toughness, 'colors': [], 'color_identity': [], 'keywords': []}
        source = row(0, 'Colfenor, the Last Yew', 'Legendary Creature — Treefolk Shaman', '{3}{W}{B}{G}', 6,
                     TEXT, '3', '7')
        source.update(oracle_id='90dd050d-f58d-4590-9fc7-af624ee4a13f', colors=['B','G','W'],
                      color_identity=['B','G','W'], keywords=['Reach','Vigilance'])
        cards.extend((source, row(1, 'Death Four', 'Creature — Bear', '{1}', 1, power='2', toughness='4'),
            row(2, 'Return Three', 'Creature — Bear', '{1}', 1, power='9', toughness='3'),
            row(3, 'Equal Four', 'Creature — Bear', '{1}', 1, power='1', toughness='4'),
            row(4, 'Death Test Removal', 'Instant', '{B}', 1, 'Destroy target creature.'),
            row(5, 'Death Test Sweep', 'Sorcery', '{2}{W}{W}', 4, 'Destroy all creatures.')))
        fixture = folder/'death-toughness.json'
        fixture.write_text(json.dumps({**base, 'cards': cards, 'rulings': []}), encoding='utf-8')
        database = folder/'death-toughness.sqlite3'
        build_fixture_database([fixture], database)
        cls.db = CardDatabase(database)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition('Death event target', [DeckEntry('Generic Bound Commander',1,'commander'),
                                  DeckEntry('Generic Bound Plains',30)], ['Generic Bound Commander'])

    def test_original_source_closed_and_native_grammar_mutation(self):
        source = self.db.lookup('Colfenor, the Last Yew', fuzzy=False)
        options = {'capability_registry': self.registry, 'capability_profile': 'commander_review'}
        original = compile_oracle_card(source, **options)
        self.assertEqual('exact', original.status, original.material_residuals)
        with patch('quorune.compiler.death_toughness_return.native_death_toughness_return_body', return_value=False):
            self.assertNotEqual('exact', compile_oracle_card(source, **options).status)
        changed = replace(source, oracle_text=TEXT.replace('lesser toughness', 'lesser power'))
        self.assertNotEqual('exact', compile_oracle_card(changed, **options).status)

    def test_other_death_uses_occurrence_toughness_and_replays(self):
        game = self.session(920601)
        source = self.add(game.engine, 'Colfenor, the Last Yew')
        dead = self.add(game.engine, 'Death Four', ref='four-toughness-occurrence')
        smaller = self.add(game.engine, 'Return Three', zone='graveyard', ref='three-toughness-choice')
        equal = self.add(game.engine, 'Equal Four', zone='graveyard', ref='equal-toughness-reject')
        foreign = self.add(game.engine, 'Return Three', seat='B', zone='graveyard', ref='foreign-choice')
        removal = self.add(game.engine, 'Death Test Removal', zone='hand')
        self.assert_closed(game, source)
        self.assert_closed(game, removal)
        self.prepare(game, mana={'B':1})
        self.checkpoint(game)
        self.cast(game, 'A', removal, [dead.ref])
        self.assertEqual('semantic.target', self.resolve(game).kind)
        schema = game.packet('pilot:A', full=True)['decision']['ctx']['target_schema']
        group, = schema['groups']
        self.assertIn(smaller.ref, group['legal_refs'])
        for card in (dead, equal, foreign):
            self.assertNotIn(card.ref, group['legal_refs'])
            before = authoritative_state_hash(game.state)
            self.assertFalse(game.act('pilot:A', {'action_id':'choose','targets':[card.ref]}).ok)
            self.assertEqual(before, authoritative_state_hash(game.state))
        game = self.replay(game, load=True)
        self.target(game, 'A', [smaller.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual('hand', game.state.cards[smaller.object_id].zone)
        self.assertEqual('graveyard', game.state.cards[dead.object_id].zone)
        self.replay(game, load=True)

    def test_simultaneous_deaths_can_target_a_different_dead_creature(self):
        game = self.session(920602)
        source = self.add(game.engine, 'Colfenor, the Last Yew')
        other = self.add(game.engine, 'Death Four', ref='simultaneous-other-death')
        sweep = self.add(game.engine, 'Death Test Sweep', zone='hand')
        self.assert_closed(game, source)
        self.prepare(game, mana={'C':2,'W':2})
        self.checkpoint(game)
        self.cast(game, 'A', sweep)
        order = self.resolve(game)
        self.assertEqual(("trigger.order", ["A"]), (order.kind, order.actors))
        batch, = game.state.pending_trigger_batches
        group, = batch.groups
        by_occurrence = {
            item.event_facts["target_schema_override"]["resolution_condition"]["occurrence_ref"]: item.ref
            for item in group.items
        }
        self.assertEqual({source.ref, other.ref}, set(by_occurrence))
        submit = game.act("pilot:A", {"action_id": "order", "triggers": [by_occurrence[source.ref], by_occurrence[other.ref]]})
        self.assertTrue(submit.ok, submit.summary)
        chosen = False
        while (decision := self.resolve(game)) is not None:
            self.assertEqual("semantic.target", decision.kind)
            schema = game.packet("pilot:A", full=True)["decision"]["ctx"]["target_schema"]
            group, = schema["groups"]
            self.assertNotIn(source.ref, group["legal_refs"])
            refs = [other.ref] if other.ref in group["legal_refs"] else []
            self.assertFalse(chosen and refs)
            self.target(game, "A", refs)
            chosen = chosen or bool(refs)
        self.assertTrue(chosen)
        self.assertEqual('hand', game.state.cards[other.object_id].zone)
        self.replay(game, load=True)

class DeathToughnessNativeMutationTests(unittest.TestCase):
    def test_strict_less_and_original_object_exclusion(self):
        from _quorune_rules_native import native_death_toughness_return_matches as match
        self.assertTrue(match('different', 'dead', 3, 4))
        self.assertTrue(match('different', 'dead', -3, -2))
        self.assertFalse(match('different', 'dead', 4, 4))
        self.assertFalse(match('different', 'dead', 5, 4))
        self.assertFalse(match('dead', 'dead', -10, 4))
        self.assertFalse(match('', 'dead', 1, 4))

    def test_runtime_admission_rejects_changed_source_frame(self):
        from types import SimpleNamespace
        from quorune.ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
        from quorune.rules.death_toughness_return import (
            CAPABILITY, EVENT, MECHANIC, TEMPLATE, death_toughness_condition, death_toughness_return_effect,
            death_toughness_runtime_dependencies, death_toughness_target_schema)
        program = SimpleNamespace(effects=(death_toughness_return_effect(),), target_schema=death_toughness_target_schema(),
            coverage=(MECHANIC, 'return-to-owner-hand', 'cr-115-targets', CURRENT_ABILITY_FRAGMENT_COVERAGE),
            event=EVENT, active_zone='battlefield', provenance={"template_id": TEMPLATE},
            ability_id='trigger:death', event_condition=death_toughness_condition(),
            cost_schema=None, handlers=(), capability_dependencies=(CAPABILITY,))
        self.assertIn(CAPABILITY, death_toughness_runtime_dependencies(program))
        for field, value in (('event','permanent.enter'), ('ability_id','spell:forged'), ('event_condition', None)):
            candidate = SimpleNamespace(**{**vars(program), field:value})
            with self.assertRaises(ValueError):
                death_toughness_runtime_dependencies(candidate)
