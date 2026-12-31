"""Current predicates gate preparation while the following fight remains unconditional."""
from copy import deepcopy
from dataclasses import replace
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import test_recipient_control as recipients
import test_fixed_creature_power_damage as compiler_controls
from inherited_composition_fixture import InheritedNativeFixture
from quorune.conditional_target_preparation import (
    CONDITIONAL_PREPARATION_CAPABILITY as CAP, PreparationCondition, validate_preparation_instruction,
)
from quorune.compiler.conditional_target_preparation import conditional_prepared_power_template
from quorune.oracle_ir import compile_oracle_card, _reviewed_atomic_effect_template
from quorune.rules.conditional_target_preparation import conditional_prepared_power_capabilities, conditional_preparation_runtime_dependencies
from quorune.rules.capabilities import load_default_capability_registry
from quorune.replacement.immutable import freeze_value

BODY = "Put a +1/+1 counter on target creature you control if it's legendary. Then it fights target creature an opponent controls."


class ConditionalPreparationModelTests(unittest.TestCase):
    def template(self, text=BODY):
        return conditional_prepared_power_template(text, source_name='Witness',
            compile_atomic=lambda text:_reviewed_atomic_effect_template(text, card_name='Witness'))

    def test_complete_conditional_pair_and_frozen_payload_keep_target_roles(self):
        template = self.template();wrapper, damage = template[1]
        self.assertEqual(('$target.0', '$target.0', '$target.1'), (wrapper['condition_target'], damage['source'], damage['target']))
        self.assertEqual('fight', damage['kind']);self.assertEqual('target', wrapper['condition']['scope'])
        self.assertEqual(validate_preparation_instruction(wrapper)[0], validate_preparation_instruction(freeze_value(wrapper))[0])
        self.assertIn(CAP, conditional_prepared_power_capabilities(effects=template[1], target_schema=template[2], mechanic_ids=template[3]))
        self.assertIn(CAP, conditional_preparation_runtime_dependencies(SimpleNamespace(effects=template[1], target_schema=template[2])))
        for field, value in (('schema_version', 16.0), ('condition_target', '$target.1'), ('player', '$active'),
                ('otherwise_effects', [{'op': 'draw'}]), ('unknown', True)):
            effects = deepcopy(template[1]);effects[0][field] = value
            self.assertEqual((), conditional_prepared_power_capabilities(effects=effects, target_schema=template[2], mechanic_ids=template[3]), field)
        for change in ({'source': '$target.1'}, {'target': '$target.0'}, {'kind': 'unknown'}):
            effects = (wrapper, {**damage, **change})
            self.assertEqual((), conditional_prepared_power_capabilities(effects=effects, target_schema=template[2], mechanic_ids=template[3]))
        changed = deepcopy(wrapper);changed['effects'][0]['card'] = '$target.1'
        with self.assertRaises(ValueError):validate_preparation_instruction(changed)

    def test_bonus_conditions_do_not_become_target_requirements_or_consume_unknown_siblings(self):
        registry = load_default_capability_registry()
        ir = compile_oracle_card(compiler_controls.card_record(BODY), capability_registry=registry, capability_profile='commander_review')
        self.assertEqual('exact', ir.status, ir.material_residuals)
        first = ir.faces[0].nodes[0].target_schema['groups'][0]
        self.assertNotIn('supertypes_any', first);self.assertNotIn('supertypes_all', first)
        for text in (BODY + ' Draw a card.', BODY.replace('legendary', 'equipped with a named object'),
                BODY.replace('it fights', 'another creature fights'), BODY.replace('a +1/+1 counter', 'a charge counter'),
                BODY.replace("it's legendary", 'you cast this spell during your main phase')):
            self.assertIsNone(self.template(text), text)
        for change in ({'scope': 'unknown'}, {'schema_version': True}, {'condition': None}):
            value = {**self.template()[1][0]['condition'], **change}
            with self.assertRaises(ValueError):PreparationCondition.from_dict(value)


class ConditionalPreparationNativeTests(InheritedNativeFixture, unittest.TestCase):
    setUpClass = classmethod(recipients.RecipientControlNativeTests.setUpClass.__func__)
    scene = recipients.RecipientControlNativeTests.scene
    reject = recipients.RecipientControlNativeTests.reject
    finish = recipients.RecipientControlNativeTests.finish
    finish_turn = recipients.RecipientControlNativeTests.finish_turn

    def board(self, name, *, applies=True, prohibit=False):
        extra = {}
        fighters = {'Ancient Animus': ('Isamaru, Hound of Konda', 'Grizzly Bears'),
            'Hog-Monkey Rampage': ('Rumbling Baloth', 'Hill Giant'), 'Joust': ('Knight of the White Orchid', 'Grizzly Bears'),
            'Savage Swipe': ('Grizzly Bears', 'Hill Giant'), 'Throw from the Saddle': ('Gloryheath Lynx', 'Grizzly Bears')}
        def before(s, spell, gift):
            fighter = fighters.get(name, ('Grizzly Bears', 'Grizzly Bears'))[0 if applies else 1]
            extra['first'] = self.add(s.engine, fighter, ref='conditional-preparation-first')
            extra['second'] = self.add(s.engine, 'Hill Giant' if name == 'Blizzard Brawl' else 'Wall of Stone', seat='B', ref='conditional-preparation-second')
            if name == 'Blizzard Brawl':
                extra['snow'] = []
                for seat, count in (('A', 3 if applies else 2), ('B', 3)):
                    for i in range(count):
                        land = self.add(s.engine, 'Snow-Covered Plains', seat=seat, ref=f'condition-snow-{seat}-{i}')
                        if seat == 'A':extra['snow'].append(land)
            if name == 'Duel for Dominance':
                self.add(s.engine, 'Fugitive Wizard', ref='coven-one')
                self.add(s.engine, 'Hill Giant' if applies else 'Grizzly Bears', ref='coven-third')
            if name == 'Wolf Strike':s.state.day_night = 'night' if applies else 'day'
            if prohibit:self.add(s.engine, 'Solemnity', seat='B')
            extra['bounce'] = self.add(s.engine, 'Boomerang', seat='B', zone='hand', ref='conditional-preparation-bounce')
            extra['blink'] = self.add(s.engine, 'Cloudshift', zone='hand', ref='conditional-preparation-blink')
            extra['growth'] = self.add(s.engine, 'Giant Growth', zone='hand', ref='conditional-preparation-growth')
            s.state.players['B'].mana_pool['U'] = 10
            for c in (extra['first'], extra['second']):self.assert_closed(s, c)
        s, spell, gift, private = self.scene(name, before=before)
        return s, spell, private, extra

    def cast_preparation(self, s, spell, extra):
        self.priority(s, 'A');row = self.action(s, 'A', spell)
        command = {'action_id': row['id'], 'targets': [extra['first'].ref, extra['second'].ref], 'pay': 'auto'}
        if row.get('cost_options'):command['cost_option'] = row['cost_options'][0]['id']
        self.reject(s, 'B', command)
        self.reject(s, 'A', {**command, 'targets': [extra['second'].ref, extra['first'].ref]})
        self.reject(s, 'A', {**command, 'targets': [extra['first'].ref]})
        result = s.act('pilot:A', command);self.assertTrue(result.ok, result.summary)

    def damage(self, s):
        return [n for e in s.state.events if e.code == 'effect.creature_power_damage' for n in e.details['dealt_amounts']]

    def original_pair(self, name, applies):
        s, spell, private, extra = self.board(name, applies=applies)
        first = extra['first'];base = s.engine._numeric_stat(first.object_id, 'power')
        bonus = (2 if name in {'Joust', 'Savage Swipe', 'Wolf Strike'} else 1) if applies else (1 if name == 'Throw from the Saddle' else 0)
        counter = applies and name in {'Ancient Animus', 'Duel for Dominance', 'Hog-Monkey Rampage', 'Throw from the Saddle'}
        self.cast_preparation(s, spell, extra);s = self.replay(s, load=True);self.assertIsNone(self.resolve(s))
        own = s.state.cards[first.object_id];other = s.state.cards[extra['second'].object_id]
        self.assertEqual([base + bonus, 3] if name == 'Blizzard Brawl' else [base + bonus], self.damage(s), name)
        if name == 'Blizzard Brawl':
            self.assertEqual(('battlefield', 'graveyard') if applies else ('graveyard', 'battlefield'), (own.zone, other.zone))
            if applies:self.assertIn('indestructible', s.engine._combat_keywords(own))
        else:
            self.assertEqual(base + bonus, other.marked_damage)
            self.assertEqual(0, own.marked_damage)
            self.assertEqual(int(counter), own.counters.get('+1/+1', 0))
        if name == 'Throw from the Saddle':
            self.finish_turn(s)
            self.assertEqual(base + int(counter), s.engine._numeric_stat(first.object_id, 'power'))
        self.finish(s, private)

    def test_original_legendary_snow_coven_and_power_threshold_preserve_both_outcomes(self):
        for name in ('Ancient Animus', 'Blizzard Brawl', 'Duel for Dominance', 'Hog-Monkey Rampage'):
            for applies in (False, True):
                with self.subTest(card=name, applies=applies):self.original_pair(name, applies)

    def test_original_subtype_exact_power_mount_alternative_and_night_preserve_both_outcomes(self):
        for name in ('Joust', 'Savage Swipe', 'Throw from the Saddle', 'Wolf Strike'):
            for applies in (False, True):
                with self.subTest(card=name, applies=applies):self.original_pair(name, applies)

    def changed_power(self):
        s, spell, private, extra = self.board('Savage Swipe')
        self.cast_preparation(s, spell, extra)
        self.cast(s, 'A', extra['growth'], [extra['first'].ref]);self.resolve_top(s)
        s = self.replay(s, load=True);self.assertIsNone(self.resolve(s))
        self.assertEqual([5], self.damage(s), 'current-preparation-predicate')
        self.assertEqual(5, s.state.cards[extra['second'].object_id].marked_damage);self.finish(s, private)

    def test_response_changes_current_power_and_snow_condition_before_preparation(self):
        self.changed_power()
        s, spell, private, extra = self.board('Blizzard Brawl')
        self.cast_preparation(s, spell, extra)
        self.cast(s, 'B', extra['bounce'], [extra['snow'][0].ref]);self.resolve_top(s)
        s = self.replay(s, load=True);self.assertIsNone(self.resolve(s))
        self.assertEqual([2, 3], self.damage(s));self.assertEqual('graveyard', s.state.cards[extra['first'].object_id].zone)
        self.finish(s, private)

    def test_partial_target_legality_keeps_bonus_and_does_not_touch_new_source_incarnation(self):
        for first_invalid in (False, True):
            with self.subTest(first_invalid=first_invalid):
                s, spell, private, extra = self.board('Ancient Animus')
                self.cast_preparation(s, spell, extra)
                if first_invalid:
                    old = extra['first'].logical_object_id
                    self.cast(s, 'A', extra['blink'], [extra['first'].ref]);self.resolve_top(s)
                    self.assertNotEqual(old, s.state.cards[extra['first'].object_id].logical_object_id)
                else:
                    self.cast(s, 'B', extra['bounce'], [extra['second'].ref]);self.resolve_top(s)
                s = self.replay(s, load=True);self.assertIsNone(self.resolve(s))
                self.assertEqual([], self.damage(s))
                self.assertEqual(0 if first_invalid else 1, s.state.cards[extra['first'].object_id].counters.get('+1/+1', 0))
                self.finish(s, private)

    def test_prohibited_counter_does_not_inflate_following_fight_power(self):
        s, spell, private, extra = self.board('Hog-Monkey Rampage', prohibit=True)
        self.cast_preparation(s, spell, extra);s = self.replay(s, load=True);self.assertIsNone(self.resolve(s))
        self.assertEqual(0, s.state.cards[extra['first'].object_id].counters.get('+1/+1', 0))
        self.assertEqual([4], self.damage(s));self.finish(s, private)

    def test_payload_minimum_requires_preparation_and_distinct_power_authority_without_coverage(self):
        from quorune.card_programs.binding import bind_semantic_program_runtime
        s, spell, private, extra = self.board('Duel for Dominance')
        p = next(p for p in s.engine.semantics.programs_for_oracle(spell.oracle_id) if CAP in p.capability_dependencies)
        for missing in (CAP, 'condition.characteristics.public_power_aggregate'):
            deps = tuple(c for c in p.capability_dependencies if c != missing)
            changed = replace(p, coverage=(), capability_dependencies=deps, capability_closure=self.registry.closure(deps, profile='commander_review').to_dict())
            result = bind_semantic_program_runtime(changed, capability_registry=self.registry, profile='commander_review')
            self.assertFalse(result['strict']);self.assertIn('capability:undeclared_runtime_dependency:' + missing, result['blockers'])

    def test_fresh_changed_power_witness_kills_forcing_the_initial_true_branch(self):
        self.changed_power()
        with patch('quorune.conditional_target_preparation.preparation_condition_matches', return_value=True):
            with self.assertRaisesRegex(AssertionError, 'current-preparation-predicate'):self.changed_power()


MALAMET_BATTLE_GLYPH_CARD = {
    'oracle_id': '483a0caa-e912-41e9-aaa3-bcea9369ec06',
    'name': 'Malamet Battle Glyph',
    'mana_cost': '{G}',
    'mana_value': 1.0,
    'cmc': 1.0,
    'type_line': 'Sorcery',
    'oracle_text': (
        "Choose target creature you control and target creature you don't control. "
        "If the creature you control entered this turn, put a +1/+1 counter on it. "
        "Then those creatures fight each other."
    ),
    'power': None,
    'toughness': None,
    'loyalty': None,
    'defense': None,
    'layout': 'normal',
    'released_at': '2023-11-17',
    'colors': ['G'],
    'color_identity': ['G'],
    'keywords': ['Fight'],
    'produced_mana': [],
    'legalities': {
        'alchemy': 'not_legal',
        'brawl': 'legal',
        'commander': 'legal',
        'competitivebrawl': 'legal',
        'duel': 'legal',
        'future': 'not_legal',
        'gladiator': 'legal',
        'historic': 'legal',
        'legacy': 'legal',
        'modern': 'legal',
        'oathbreaker': 'legal',
        'oldschool': 'not_legal',
        'pauper': 'not_legal',
        'paupercommander': 'not_legal',
        'penny': 'not_legal',
        'pioneer': 'legal',
        'predh': 'not_legal',
        'premodern': 'not_legal',
        'standard': 'legal',
        'standardbrawl': 'legal',
        'timeless': 'legal',
        'tlr': 'legal',
        'vintage': 'legal',
    },
    'faces': [],
    'rulings': [
        {
            'published_at': '2023-11-10',
            'source': 'wotc',
            'comment': (
                "If the target creature you control entered the battlefield this turn and is still a legal target "
                "as Malamet Battle Glyph resolves but the target creature you don't control isn't, you will still "
                "put a +1/+1 counter on the creature you control. The creatures will not fight each other."
            ),
        }
    ],
}


class EnteredThisTurnPreparationTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import json, tempfile
        from pathlib import Path
        from common import ROOT
        from quorune.carddb import CardDatabase
        from quorune.deck import DeckDefinition, DeckEntry
        from quorune.record import authoritative_state_hash
        from scripts.build_test_database import build_fixture_database

        cls._authoritative_state_hash = staticmethod(authoritative_state_hash)
        cls._tmpdir = tempfile.TemporaryDirectory()
        root = Path(cls._tmpdir.name)
        cards = [MALAMET_BATTLE_GLYPH_CARD]
        fixture_path = ROOT / 'tests' / 'fixtures' / 'prepared-power-damage-cards.json'
        existing = json.loads(fixture_path.read_text(encoding='utf-8'))['cards']
        needed = {'Grizzly Bears', 'Wall of Stone', 'Boomerang', 'Cloudshift', 'Sliver Hivelord', 'Generic Bound Plains'}
        cards.extend(c for c in existing if c.get('name') in needed)
        present = {c['name'] for c in cards}
        for name in ('recipient-control-cards.json', 'bound-effect-program-cards.json', 'power-damage-recipient-cards.json'):
            extra_path = ROOT / 'tests' / 'fixtures' / name
            if extra_path.exists():
                for c in json.loads(extra_path.read_text(encoding='utf-8')).get('cards', ()):
                    if c.get('name') in needed - present:
                        cards.append(c)
                        present.add(c['name'])
        db_path = root / 'malamet-battle-glyph.sqlite3'
        cards_path = root / 'malamet-battle-glyph-cards.json'
        cards_path.write_text(
            json.dumps({
                'schema_version': 1,
                'source': 'Pinned Malamet Battle Glyph',
                'cards': cards,
                'rulings': [],
            }),
            encoding='utf-8',
        )
        build_fixture_database([cards_path], db_path)
        cls.db = CardDatabase(db_path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(
            'Entered this turn preparation',
            [DeckEntry('Sliver Hivelord', 1, 'commander'), DeckEntry('Generic Bound Plains', 30)],
            ['Sliver Hivelord'],
        )
        cls.temporary = cls._tmpdir

    @classmethod
    def tearDownClass(cls):
        cls.db.close()
        cls._tmpdir.cleanup()

    def test_malamet_battle_glyph_compiles_exact_with_entry_turn_target_scope(self):
        ir = compile_oracle_card(
            self.db.lookup('Malamet Battle Glyph', fuzzy=False),
            capability_registry=self.registry,
            capability_profile='commander_review',
        )
        self.assertEqual('exact', ir.status, ir.material_residuals)
        node = ir.faces[0].nodes[0]
        wrapper, damage = node.effects
        self.assertEqual('target', wrapper['condition']['scope'])
        self.assertEqual('source_entered_this_turn', wrapper['condition']['condition']['kind'])
        self.assertEqual('$target.0', wrapper['condition_target'])
        self.assertEqual('fight', damage['kind'])
        self.assertEqual(('$target.0', '$target.1'), (damage['source'], damage['target']))
        self.assertEqual(validate_preparation_instruction(wrapper)[0], validate_preparation_instruction(freeze_value(wrapper))[0])
        self.assertIn(CAP, conditional_prepared_power_capabilities(effects=node.effects, target_schema=node.target_schema, mechanic_ids=node.mechanics))
        self.assertIn(CAP, conditional_preparation_runtime_dependencies(SimpleNamespace(effects=node.effects, target_schema=node.target_schema)))
        with self.assertRaises(ValueError):
            PreparationCondition.from_dict({
                'kind': 'bound_preparation_condition',
                'schema_version': 1,
                'scope': 'controller',
                'condition': {'kind': 'source_entered_this_turn'},
            })

    def _board(self, *, entered_this_turn):
        s = self.session(17 if entered_this_turn else 18)
        spell = self.add(s.engine, 'Malamet Battle Glyph', zone='hand', ref='malamet-glyph')
        own = self.add(s.engine, 'Grizzly Bears', ref='malamet-own')
        other = self.add(s.engine, 'Wall of Stone', seat='B', ref='malamet-other')
        bounce = self.add(s.engine, 'Boomerang', seat='B', zone='hand', ref='malamet-bounce')
        blink = self.add(s.engine, 'Cloudshift', zone='hand', ref='malamet-blink')
        own.entered_battlefield_turn_sequence = s.state.turn_sequence if entered_this_turn else max(0, s.state.turn_sequence - 1)
        self.assert_closed(s, spell)
        self.prepare(s, mana={'G': 4, 'W': 4})
        s.state.players['B'].mana_pool['U'] = 4
        self.checkpoint(s)
        return s, spell, own, other, bounce, blink

    def _cast(self, s, spell, own, other):
        self.priority(s, 'A')
        row = self.action(s, 'A', spell)
        command = {'action_id': row['id'], 'targets': [own.ref, other.ref], 'pay': 'auto'}
        before = self._authoritative_state_hash(s.state)
        self.assertFalse(s.act('pilot:B', command).ok)
        self.assertEqual(before, self._authoritative_state_hash(s.state))
        self.assertFalse(s.act('pilot:A', {**command, 'targets': [other.ref, own.ref]}).ok)
        self.assertEqual(before, self._authoritative_state_hash(s.state))
        self.assertFalse(s.act('pilot:A', {**command, 'targets': [own.ref]}).ok)
        self.assertEqual(before, self._authoritative_state_hash(s.state))
        result = s.act('pilot:A', command)
        self.assertTrue(result.ok, result.summary)

    def test_malamet_battle_glyph_entered_this_turn_true_and_false_paths(self):
        for entered_this_turn in (False, True):
            with self.subTest(entered_this_turn=entered_this_turn):
                s, spell, own, other, _bounce, _blink = self._board(entered_this_turn=entered_this_turn)
                self._cast(s, spell, own, other)
                s = self.replay(s, load=True)
                self.assertIsNone(self.resolve(s))
                live_own = s.state.cards[own.object_id]
                live_other = s.state.cards[other.object_id]
                expected_power = 3 if entered_this_turn else 2
                self.assertEqual(int(entered_this_turn), live_own.counters.get('+1/+1', 0))
                self.assertEqual(expected_power, live_other.marked_damage)
                self.assertEqual(0, live_own.marked_damage)
                self.assertEqual([expected_power], [n for e in s.state.events if e.code == 'effect.creature_power_damage' for n in e.details['dealt_amounts']])
                self.assertEqual(self._authoritative_state_hash(s.state), self._authoritative_state_hash(self.replay(s, load=True).state))

    def test_malamet_battle_glyph_partial_target_legality_keeps_counter_when_opponent_leaves(self):
        for first_invalid in (False, True):
            with self.subTest(first_invalid=first_invalid):
                s, spell, own, other, bounce, blink = self._board(entered_this_turn=True)
                self._cast(s, spell, own, other)
                if first_invalid:
                    old = own.logical_object_id
                    self.cast(s, 'A', blink, [own.ref])
                    self.resolve_top(s)
                    self.assertNotEqual(old, s.state.cards[own.object_id].logical_object_id)
                else:
                    self.cast(s, 'B', bounce, [other.ref])
                    self.resolve_top(s)
                s = self.replay(s, load=True)
                self.assertIsNone(self.resolve(s))
                self.assertEqual([], [n for e in s.state.events if e.code == 'effect.creature_power_damage' for n in e.details['dealt_amounts']])
                self.assertEqual(0 if first_invalid else 1, s.state.cards[own.object_id].counters.get('+1/+1', 0))
                self.assertEqual(self._authoritative_state_hash(s.state), self._authoritative_state_hash(self.replay(s, load=True).state))


class ConditionalFightTimingTests(InheritedNativeFixture, unittest.TestCase):
    """CR 608.2b, 701.14. Bonus eligibility and the two legal fighters are separate checks."""

    cast_preparation = ConditionalPreparationNativeTests.cast_preparation
    reject = ConditionalPreparationNativeTests.reject
    damage = ConditionalPreparationNativeTests.damage
    finish = ConditionalPreparationNativeTests.finish
    finish_turn = ConditionalPreparationNativeTests.finish_turn

    @classmethod
    def setUpClass(cls):
        import json
        from pathlib import Path
        import tempfile
        from common import ROOT
        from fixture_db_support import write_fixture_card_subset
        from native_database_fixture import finish_bound_native_database
        from scripts.build_test_database import build_fixture_database

        cls.temporary = tempfile.TemporaryDirectory()
        root = Path(cls.temporary.name)
        fixtures = ROOT / "tests/fixtures"
        path = root / "before-fight.json"
        punch = "3ca58e01-21c6-4314-ab3d-280ba6f9f509"
        swipe = "c74c87f7-3120-4fd7-8735-1d7a7a429643"
        common = {
            "type_line": "Sorcery", "colors": ["G"], "color_identity": ["G"], "produced_mana": [],
            "power": None, "toughness": None, "loyalty": None, "defense": None, "layout": "normal", "faces": [],
        }
        legalities = {
            "alchemy": "not_legal", "brawl": "legal", "commander": "legal", "competitivebrawl": "legal",
            "duel": "legal", "future": "not_legal", "gladiator": "legal", "historic": "legal", "legacy": "legal",
            "modern": "legal", "oathbreaker": "legal", "oldschool": "not_legal", "pauper": "legal",
            "paupercommander": "legal", "penny": "not_legal", "predh": "not_legal", "premodern": "not_legal",
            "standard": "not_legal", "standardbrawl": "not_legal", "timeless": "legal", "tlr": "legal", "vintage": "legal",
        }
        cards = [
            {
                **common, "oracle_id": punch, "name": "Savage Punch", "mana_cost": "{1}{G}", "cmc": 2.0,
                "released_at": "2022-12-02", "legalities": {**legalities, "pioneer": "legal"},
                "keywords": ["Ferocious", "Fight"],
                "oracle_text": (
                    "Target creature you control fights target creature you don't control.\n"
                    "Ferocious — The creature you control gets +2/+2 until end of turn before it fights "
                    "if you control a creature with power 4 or greater."
                ),
            },
            {
                **common, "oracle_id": swipe, "name": "Savage Swipe", "mana_cost": "{G}", "cmc": 1.0,
                "released_at": "2021-08-26", "legalities": {**legalities, "pioneer": "not_legal"},
                "keywords": ["Fight"],
                "oracle_text": (
                    "Target creature you control gets +2/+2 until end of turn if its power is 2. "
                    "Then it fights target creature you don't control. (Each deals damage equal to its power to the other.)"
                ),
            },
        ]
        rulings = [
            {
                "oracle_id": punch, "published_at": "2014-09-20", "source": "wotc",
                "comment": (
                    "Assuming the ferocious ability applies, if just the creature you control is an illegal "
                    "target when Savage Punch tries to resolve, it won’t get +2/+2 until end of turn. If the "
                    "creature you control is a legal target but the creature you don’t control isn’t, the "
                    "creature you control will get +2/+2 until end of turn."
                ),
            },
            {
                "oracle_id": punch, "published_at": "2014-09-20", "source": "wotc",
                "comment": (
                    "Ferocious abilities of instants and sorceries that don’t use the word “instead” will "
                    "provide an additional effect if you control a creature with power 4 or greater as they "
                    "resolve."
                ),
            },
            {
                "oracle_id": punch, "published_at": "2014-09-20", "source": "wotc",
                "comment": (
                    "If either target is an illegal target when Savage Punch tries to resolve, neither creature "
                    "will deal or be dealt damage."
                ),
            },
            {
                "oracle_id": punch, "published_at": "2014-09-20", "source": "wotc",
                "comment": (
                    "Some ferocious abilities that appear on instants and sorceries use the word “instead.” "
                    "These spells have an upgraded effect if you control a creature with power 4 or greater as "
                    "they resolve. For these, you only get the upgraded effect, not both effects."
                ),
            },
            {
                "oracle_id": punch, "published_at": "2014-09-20", "source": "wotc",
                "comment": (
                    "You can’t cast Savage Punch unless you target both a creature you control and a creature "
                    "you don’t control."
                ),
            },
            {
                "oracle_id": swipe, "published_at": "2019-06-14", "source": "wotc",
                "comment": (
                    "If either target is an illegal target as Savage Swipe tries to resolve, neither creature "
                    "will deal or be dealt damage."
                ),
            },
            {
                "oracle_id": swipe, "published_at": "2019-06-14", "source": "wotc",
                "comment": (
                    "If the creature you control is an illegal target as Savage Swipe tries to resolve, no "
                    "creature gets +2/+2. If that creature is a legal target but the creature you don’t control "
                    "isn’t, it still gets +2/+2 until end of turn if its power is 2."
                ),
            },
            {
                "oracle_id": swipe, "published_at": "2019-06-14", "source": "wotc",
                "comment": (
                    "The target creature you control gets +2/+2 only if its power is exactly 2 as Savage Swipe "
                    "resolves. It’ll still fight if it doesn’t get +2/+2."
                ),
            },
            {
                "oracle_id": swipe, "published_at": "2019-06-14", "source": "wotc",
                "comment": (
                    "You can’t cast Savage Swipe unless you choose both a creature you control and a creature "
                    "you don’t control as targets."
                ),
            },
        ]
        payload = {
            "schema_version": 1, "source": "pinned Oracle 0ec26cce4105ca96083453d98cfa50974b149de096aeb276f4844394bfd9a813",
            "cards": cards, "rulings": rulings,
        }
        path.write_text(json.dumps(payload), encoding="utf-8")
        witnesses = write_fixture_card_subset(fixtures, root, "recipient-control-cards.json", [
            "Cloudshift", "Giant Growth", "Island", "Rumbling Baloth",
        ])
        database = root / "before-fight.sqlite3"
        build_fixture_database([fixtures / "bound-effect-program-cards.json", witnesses, path], database)
        finish_bound_native_database(cls, database, deck_name="Conditional fights")

    def test_original_rows_bind_one_conditional_bonus_then_the_required_fight(self):
        from quorune.rules.ferocious_keyword_append import ferocious_creature_condition

        for name, scope in (("Savage Punch", "controller"), ("Savage Swipe", "target")):
            with self.subTest(name=name):
                card = self.db.lookup(name, fuzzy=False)
                ir = self.assert_shared_capability_required(card.oracle_id, CAP)
                self.assertEqual((), ir.material_residuals)
                node, = ir.faces[0].nodes
                self.assertEqual("conditional-target-power-preparation-v1", node.template_id)
                self.assertEqual((0, len(card.oracle_text), card.oracle_text), (node.span.start, node.span.end, node.text))
                self.assertEqual(["you", "opponent"], [g["controller_relation"] for g in node.target_schema["groups"]])
                self.assertTrue(node.target_schema["globally_distinct"])
                wrapper, damage = node.effects
                self.assertEqual((scope, "$target.0"), (wrapper["condition"]["scope"], wrapper["condition_target"]))
                self.assertEqual([{"op": "modify_stats_until_end_of_turn", "card": "$target.0",
                                   "power": 2, "toughness": 2}], wrapper["effects"])
                self.assertEqual([], wrapper["otherwise_effects"])
                self.assertEqual(("fight", "$target.0", "$target.1"), (damage["kind"], damage["source"], damage["target"]))
                if scope == "controller":
                    self.assertEqual(ferocious_creature_condition().to_dict(), wrapper["condition"]["condition"])
                    numeric = "condition.creature.fixed_numeric_exists"
                    self.assert_shared_capability_required(card.oracle_id, numeric)
                    self.assertIn(numeric, conditional_preparation_runtime_dependencies(
                        SimpleNamespace(effects=node.effects, target_schema=node.target_schema)))

    def test_different_timing_or_target_and_unowned_tail_remain_residual(self):
        text = self.db.lookup("Savage Punch", fuzzy=False).oracle_text
        for changed in (text.replace("before it fights", "after it fights"),
                        text.replace("before it fights if", "before it fights instead if"),
                        text.replace("you don't control", "an opponent controls"),
                        text.replace("The creature you control", "The other creature"),
                        text.replace("power 4", "power X"), text + " Draw a card."):
            with self.subTest(text=changed):
                ir = compile_oracle_card(compiler_controls.card_record(changed), capability_registry=self.registry)
                self.assertNotEqual("exact", ir.status)
                self.assertTrue(ir.material_residuals)

    def _fight(self, seed, name, *, power=2, qualifies=False, response=None, teams=False):
        import scenario_protocol_fixture as scenario
        from quorune.rules.variant_spec import Variant, VariantSpec

        game = self.session(seed)
        spell = self.add(game.engine, name, zone="hand")
        own = self.add(game.engine, "Generic Bound Body")
        if power > 2:
            own.counters["+1/+1"] = power - 2
        rival = self.add(game.engine, "Generic Bound Mentor", seat="B")
        qualifier = self.add(game.engine, "Rumbling Baloth", seat="A" if qualifies else "C")
        private = self.add(game.engine, "Murder", seat="C", zone="hand", ref="private-fight-answer")
        for index in range(3 if response == "grow" else 2):
            self.add(game.engine, "Forest", ref=f"fight-land-{index}")
        if response == "grow":
            reply = self.add(game.engine, "Giant Growth", zone="hand")
        elif response == "blink":
            reply = self.add(game.engine, "Cloudshift", zone="hand")
            # Leave a white source available whichever land auto-payment uses for {1}.
            self.add(game.engine, "Generic Bound Plains", ref="blink-left")
            self.add(game.engine, "Generic Bound Plains", ref="blink-right")
        elif response in ("remove", "bounce"):
            reply = self.add(game.engine, "Unsummon", seat="B", zone="hand")
            self.add(game.engine, "Island", seat="B")
        if teams:
            order = tuple(game.state.turn_order)
            variant = VariantSpec.resolve(Variant.TEAM_VS_TEAM, order, teams=("blue", "blue", "red", "red"))
            game.state.config.multiplayer = variant
            game.state.influence_snapshot = variant.turn_start(order).influence
        scenario.prepare_checkpoint(self, game, spell)
        self.cast_preparation(game, spell, {"first": own, "second": rival})
        if response:
            target = {"remove": qualifier, "bounce": rival, "grow": own, "blink": own}[response]
            incarnation = target.logical_object_id
            self.cast(game, reply.owner, reply, [target.ref])
            self.resolve_top(game)
            if response == "blink":
                self.assertNotEqual(incarnation, game.state.cards[own.object_id].logical_object_id)
            if response in ("remove", "bounce"):
                self.assertEqual("hand", game.state.cards[target.object_id].zone)
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("graveyard", game.state.cards[spell.object_id].zone)
        return game, game.state.cards[own.object_id], game.state.cards[rival.object_id], private

    def test_live_ferocious_and_exact_fighter_power_distinguish_the_two_bonuses(self):
        cases = (
            ("Savage Punch", 2, False, 2),
            ("Savage Punch", 3, False, 3),
            ("Savage Punch", 3, True, 5),
            ("Savage Swipe", 2, False, 4),
            ("Savage Swipe", 3, True, 3),
        )
        for index, (name, power, qualifies, dealt) in enumerate(cases):
            with self.subTest(name=name, power=power):
                game, own, rival, private = self._fight(7011410 + index, name, power=power, qualifies=qualifies)
                self.assertEqual([dealt, 2], self.damage(game))
                self.assertEqual((2, dealt), (own.marked_damage, rival.marked_damage))
                self.assertEqual((dealt, dealt + 4), tuple(game.engine._numeric_stat(own.object_id, stat)
                                                         for stat in ("power", "toughness")))
                self.finish_turn(game)
                self.assertEqual(power, game.engine._numeric_stat(own.object_id, "power"))
                self.finish(game, private)

    def test_responses_can_remove_the_qualifier_or_make_the_fighter_itself_qualify(self):
        for index, (name, response, dealt) in enumerate((
            ("Savage Punch", "remove", 2), ("Savage Punch", "grow", 7), ("Savage Swipe", "grow", 5),
        )):
            with self.subTest(name=name, response=response):
                game, own, rival, private = self._fight(
                    7011420 + index, name, response=response, qualifies=response == "remove",
                )
                self.assertEqual([dealt, 2], self.damage(game))
                self.assertEqual(2, own.marked_damage)
                self.assertEqual("graveyard" if dealt >= 6 else "battlefield", rival.zone)
                self.finish(game, private)

    def test_partial_legality_preserves_only_the_legal_first_target_bonus(self):
        for index, name in enumerate(("Savage Punch", "Savage Swipe")):
            for answer in ("blink", "bounce"):
                with self.subTest(name=name, answer=answer):
                    game, own, rival, private = self._fight(
                        7011430 + index, name, qualifies=True, response=answer,
                    )
                    self.assertEqual([], self.damage(game))
                    self.assertEqual((0, 0), (own.marked_damage, rival.marked_damage))
                    self.assertEqual(4 if answer == "bounce" else 2, game.engine._numeric_stat(own.object_id, "power"))
                    self.finish(game, private)

    def test_creature_you_do_not_control_includes_a_teammates_creature(self):
        import json
        from common import packet_without_decision_capability

        game, own, ally, private = self._fight(7011440, "Savage Punch", teams=True)
        self.assertEqual(("A", "B"), (own.controller, ally.controller))
        self.assertEqual((2, 2), (own.marked_damage, ally.marked_damage))
        for session in (game, self.replay(game, load=True)):
            for principal, field in (("pilot:C", "hand"), ("pilot:D", "known_hand"),
                                     ("pilot:A", None), ("pilot:B", None), ("spectator", None)):
                packet = packet_without_decision_capability(session.packet(principal, full=True))
                owner = packet["state"]["players"]["C"]
                self.assertEqual({field} if field else set(), {"hand", "known_hand"} & owner.keys(), principal)
                if field:
                    self.assertIn(private.ref, {card["id"] for card in owner[field]}, principal)
                else:
                    self.assertNotIn(private.ref, json.dumps(packet), principal)
