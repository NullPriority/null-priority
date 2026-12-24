from __future__ import annotations
from pathlib import Path
import tempfile
import unittest
from common import ROOT, keep_all, make_session, load_fixture_decks
from quorune.carddb import CardDatabase
from quorune.model import CardInstance, CombatState
from quorune.oracle_ir import register_generated_programs
from quorune.rules.capabilities import load_default_capability_registry
from quorune.record import authoritative_state_hash
from scripts.build_test_database import build_fixture_database
FIXTURE_PATH = ROOT / 'tests' / 'fixtures' / 'fixed-combat-entry-keyword-lifecycle-cards.json'

def focused_database(directory: str) -> CardDatabase:
    database = Path(directory) / 'fixed-combat-entry-keyword-lifecycles.sqlite3'
    build_fixture_database([ROOT / 'tests' / 'fixtures' / 'scryfall-exact-lists.json', ROOT / 'tests' / 'fixtures' / 'counter-replacement-cards.json', ROOT / 'tests' / 'fixtures' / 'fixed-typed-event-trigger-cards.json', FIXTURE_PATH], database)
    return CardDatabase(database)

class FixedCombatEntryKeywordLifecycleRuntimeTests(unittest.TestCase):

    @classmethod
    def setUpClass(cls) -> None:
        cls.temporary = tempfile.TemporaryDirectory()
        cls.db = focused_database(cls.temporary.name)
        cls.mishra, cls.zimone = load_fixture_decks(cls.db)
        cls.capabilities = load_default_capability_registry()
        cls.prepared_rules_by_players = {}

    @classmethod
    def tearDownClass(cls) -> None:
        cls.prepared_rules_by_players.clear()
        cls.db.close()
        cls.temporary.cleanup()

    def session(self, seed: int, *, players: int=2):
        session = make_session(self.db, self.mishra, self.zimone, players=players, seed=seed, auto_pass_empty=False, prepared_rules_by_players=self.prepared_rules_by_players)
        keep_all(session)
        engine = session.engine
        engine.permissions.invalidate_current()
        engine.state.pending_decision = None
        engine.state.priority_player = None
        engine.state.priority_passes = []
        engine.state.stack.clear()
        engine.state.pending_trigger_batches.clear()
        session.commands.clear()
        session.decisions.clear()
        return session

    def add_card(self, engine, *, name: str, ref: str, seat: str='A', zone: str='hand', is_commander: bool=False) -> CardInstance:
        record = self.db.lookup(name)
        card = CardInstance(object_id=f'fixture:{ref}', ref=ref, oracle_id=record.oracle_id, printed_name=record.name, owner=seat, controller=seat, zone=zone, is_commander=is_commander, commander_designation_id=f'commander:{seat}:{ref}' if is_commander else None, zone_timestamp=engine.state.event_sequence + 1, acquired_control_turn_count=-1, known_to=[seat] if zone in {'hand', 'library'} else list(engine.seats), revealed_to=[] if zone in {'hand', 'library'} else list(engine.seats))
        engine.state.cards[card.object_id] = card
        engine.state.players[seat].zones[zone].append(card.object_id)
        register_generated_programs(self.db, engine.semantics, (record,), capability_registry=self.capabilities, capability_profile='commander_review', promote_exact_runtime_handlers=True, promote_exact_trigger_programs=True, promote_exact_effect_programs=True)
        return card

    @staticmethod
    def resolve_stack_with_passes(session) -> None:
        for _ in range(16):
            if not session.engine.state.stack:
                return
            principal = session.pending_principals()[0]
            result = session.act(principal, {'action_id': 'pass'})
            if not result.ok:
                raise AssertionError(result.summary)
        raise AssertionError('Combat-entry lifecycle stack did not resolve')

    def test_ninjutsu_two_defenders_return_cost_and_command_zone_authority(self):
        from quorune.record import authoritative_state_hash
        for index, (commander, zone, permitted) in enumerate(((False, 'hand', True), (True, 'hand', True), (True, 'command', True), (False, 'command', False))):
            with self.subTest(commander=commander, zone=zone):
                session = self.session(70249110 + index, players=4)
                engine = session.engine
                state = engine.state
                source = self.add_card(engine, name='Generic Commander Ninjutsu Adept' if commander else 'Generic Ninjutsu Adept', ref='multi-defender-ninja', zone=zone, is_commander=zone == 'command')
                attackers = [self.add_card(engine, name='Generic Returning Attacker', ref=f'return-{seat}', zone='battlefield') for seat in ('B', 'D')]
                assignments = tuple(zip(attackers, ('B', 'D')))
                for card, defender in assignments:
                    card.attacking = defender
                state.started = True
                state.active_player = 'A'
                state.phase_index = 5
                state.phase = 'combat'
                state.step = 'declare_blockers'
                state.combat = CombatState(attackers_declared=True, blockers_declared=True, had_attacking_creature=True, attackers={card.object_id: seat for card, seat in assignments}, attack_target_context={card.object_id: {'target': seat, 'kind': 'player', 'defending_player': seat} for card, seat in assignments}, defending_players=['B', 'D'])
                state.players['A'].mana_pool.update({'U': 1, 'B': 1, 'C': 1})
                engine.permissions.invalidate_current()
                engine._grant_priority('A')
                engine.pump()
                action_id = f'activate:{source.ref}:ab1'
                actions = session.packet('pilot:A', full=True)['decision']['ctx']['legal']['actions']
                self.assertEqual(any((a['id'] == action_id for a in actions)), permitted)
                command = {'action_id': action_id, 'pay': 'auto', 'cost_objects': [attackers[1].ref]}
                before = authoritative_state_hash(session.state)
                self.assertFalse(session.act('pilot:C', command).ok)
                self.assertFalse(session.act('pilot:A', {**command, 'cost_objects': [source.ref]}).ok)
                self.assertEqual(before, authoritative_state_hash(session.state))
                result = session.act('pilot:A', command)
                self.assertEqual(result.ok, permitted, result.summary)
                if not permitted:
                    self.assertEqual(before, authoritative_state_hash(session.state))
                    continue
                cards = session.state.cards
                self.assertEqual(cards[attackers[1].object_id].zone, 'hand')
                self.assertEqual(cards[attackers[0].object_id].attacking, 'B')
                self.assertEqual(cards[source.object_id].zone, zone)
                self.assertEqual(set(cards[source.object_id].revealed_to), set(engine.seats))
                self.resolve_stack_with_passes(session)
                entered = session.state.cards[source.object_id]
                self.assertEqual((entered.zone, entered.tapped, entered.attacking), ('battlefield', True, 'D'))
                self.assertEqual(session.state.cards[attackers[0].object_id].attacking, 'B')

    def test_ninjutsu_reveal_version_requires_matching_checkpoint_and_manifest(self):
        from quorune.record_state_provenance import format_state_versions, validate_state_versions
        state = self.session(70249050).state
        key = 'ninjutsu_reveal_version'
        for marker in (1, None):
            state.ninjutsu_reveal_version = marker
            snapshot = state.to_dict()
            manifest = format_state_versions(state)
            self.assertEqual(marker is not None, key in snapshot)
            self.assertEqual(marker is not None, key in manifest)
            validate_state_versions({'format': manifest}, state)
            altered = dict(manifest)
            if marker is None:
                altered[key] = 1
            else:
                del altered[key]
            with self.assertRaisesRegex(ValueError, 'Ninjutsu reveal provenance'):
                validate_state_versions({'format': altered}, state)
            for invalid in (True, 0, 2, '1', None):
                with self.assertRaisesRegex(ValueError, 'Ninjutsu reveal version'):
                    validate_state_versions({'format': {**manifest, key: invalid}}, state)
                with self.assertRaisesRegex(ValueError, 'Ninjutsu reveal version'):
                    type(state).from_dict({**snapshot, key: invalid})
