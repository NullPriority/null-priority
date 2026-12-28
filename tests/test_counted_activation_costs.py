from __future__ import annotations
import native_database_fixture as native_fixture
import scenario_protocol_fixture as scenario
from quorune.rules.capabilities import read_capability_registry_document

from copy import deepcopy
from dataclasses import replace
from pathlib import Path
import json
import tempfile
import unittest
from unittest import mock

from common import ROOT, keep_all
from quorune.model import CardInstance, GameConfig, TurnEntry
from quorune.oracle_ir import compile_oracle_card, register_generated_programs
from quorune.record import authoritative_state_hash, checkpoint_envelope, replay_record
from quorune.rules.capabilities import load_default_capability_registry
from quorune.session import CommanderSession
from native_database_fixture import native_database_teardown


class CountedActivationCompilerTests(unittest.TestCase):
    def test_fixed_counted_costs_preserve_query_count_and_siblings(self):
        from test_fixed_activated_zone_change_costs import fixture_card
        registry = load_default_capability_registry()
        for cost, count, operation, subtype in (
            ('Sacrifice three Treasures', 3, 'sacrifice_one', 'treasure'),
            ('Sacrifice two other Goblins', 2, 'sacrifice_one', 'goblin'),
            ('Discard two cards', 2, 'discard_one', None),
            ('Exile two creature cards from your graveyard', 2, 'exile_one_from_graveyard', None),
            ("Return three lands you control to their owner's hand", 3, 'return_one_to_owner_hand', None),
        ):
            with self.subTest(cost=cost):
                record = fixture_card('Counted cost witness', cost + ': Draw a card.')
                ir = compile_oracle_card(record, capability_registry=registry, capability_profile='commander_review')
                self.assertEqual('exact', ir.status)
                choice = ir.faces[0].nodes[0].cost['choices'][0]
                self.assertEqual(count, choice['n']); self.assertEqual(operation, choice['k'])
                self.assertEqual([subtype] if subtype else [], choice['q']['subtypes_all'])
                self.assertEqual(cost + ': Draw a card.', ir.faces[0].nodes[0].text)
        ir = compile_oracle_card(fixture_card('Sibling witness', 'Sacrifice three Treasures: Draw a card.\nWhenever a player sneezes, draw a card.'), capability_registry=registry)
        self.assertTrue(ir.faces[0].nodes[0].exact); self.assertNotEqual('exact', ir.status)

    def test_counted_cost_rejects_open_qualities_partial_groups_and_unknown_counts(self):
        from test_fixed_activated_zone_change_costs import fixture_card
        registry = load_default_capability_registry()
        promoted = compile_oracle_card(fixture_card('Fixed random cost witness',
            'Discard two cards at random: Draw a card.'), capability_registry=registry,
            capability_profile='commander_review')
        self.assertEqual('exact', promoted.status, promoted.material_residuals)
        self.assertEqual(2, promoted.faces[0].nodes[0].cost['random_discard_payment'])
        self.assertIn('activation.random_discard.fixed', promoted.faces[0].nodes[0].capability_dependencies)
        for cost in (
            'Sacrifice eleven Goblins', 'Sacrifice any number of Goblins',
            'Discard two creature cards at random', 'Sacrifice two creatures and an artifact',
            'Sacrifice two creatures with total power 4', 'Sacrifice two Boguses',
            'Exile two other cards from your graveyard', 'Return two target lands to their owners hands',
        ):
            with self.subTest(cost=cost):
                ir = compile_oracle_card(fixture_card('Boundary witness', cost + ': Draw a card.'), capability_registry=registry)
                self.assertNotEqual('exact', ir.status)

    def test_counted_cost_compiler_and_dependency_mutants_fail_closed(self):
        from test_fixed_activated_zone_change_costs import fixture_card
        import json
        from quorune.rules.capabilities import CapabilityRegistry
        registry = load_default_capability_registry()
        record = fixture_card('Counted cost witness', 'Sacrifice three Treasures: Draw a card.')
        from quorune.compiler import spell_additional_cost_templates as owner
        with mock.patch.object(owner, 'fixed_counted_zone_change_cost_clause', return_value=None):
            self.assertNotEqual('exact', compile_oracle_card(record, capability_registry=registry).status)
        raw = read_capability_registry_document(ROOT / 'quorune/rules/capability-registry.json')
        capability = next(row for row in raw['capabilities'] if row['id'] == 'activation.selected_zone_change.fixed')
        capability['status'] = 'blocked'; capability['blockers'] = ['Independent counted-cost dependency mutation']
        self.assertNotEqual('exact', compile_oracle_card(record, capability_registry=CapabilityRegistry(raw)).status)

    def test_counted_replacement_sequence_rejects_unselected_objects_and_open_fields(self):
        from quorune.rules.activation_zone_change_costs import counted_activation_replacement_selections
        from quorune.replacement.model import ReplacementEffectError
        for row in (
            {'object_ref': 'OTHER', 'selection': 'replacement'},
            {'object_ref': 'FIRST', 'selection': {'effect_id': 'replacement', 'event_id': 'zone.change:1:1:OTHER'}},
            {'object_ref': 'FIRST', 'selection': 'replacement', 'unknown': True},
            {'object_ref': 'FIRST', 'selection': {'effect_id': '', 'event_id': 'zone.change:1:1:FIRST'}},
        ):
            with self.subTest(row=row), self.assertRaises(ReplacementEffectError):
                counted_activation_replacement_selections({'_counted_cost_replacement_sequence': [row]}, ('FIRST', 'SECOND'))


class CountedActivationActionTests(unittest.TestCase):
    # Independent CR 118.3/601.2h/602.2b contract: the complete fixed cost is
    # paid before the stack ability; 701.21a sacrifices controlled objects to
    # their owners' graveyards. One instruction moves the set simultaneously.
    setUpClass = native_fixture.native_database_setup(
        filename='counted-cost.sqlite3',
        sources=('fixed-resolution-payment-cards.json', 'scryfall-exact-lists.json', 'counted-activation-costs.json'),
        deck_name='Counted payment deck',
        commander='Generic Payment Commander',
        land='Generic Payment Plains',
    )

    tearDownClass = native_database_teardown()

    def session(self, seed):
        session = CommanderSession.create(self.db, {seat: deepcopy(self.deck) for seat in 'ABCD'}, first_player='A', seed=seed, config=GameConfig(seed=seed, auto_pass_empty_priority=False))
        keep_all(session); engine = session.engine
        engine.permissions.invalidate_current(); engine.state.pending_decision = None
        engine.state.priority_player = None; engine.state.priority_passes = []
        records = tuple(record for record in self.db.iter_cards() if compile_oracle_card(
            record, capability_registry=self.registry, capability_profile='commander_review',
        ).status == 'exact')
        register_generated_programs(self.db, engine.semantics, records, trust_level='provisional', capability_registry=self.registry, capability_profile='commander_review', promote_exact_runtime_handlers=True, promote_exact_trigger_programs=True, promote_exact_effect_programs=True, promote_exact_capability_declarations=True)
        return session

    def add(self, engine, name, *, ref, zone='battlefield', owner='A', controller=None):
        record = self.db.lookup(name); controller = controller or owner
        card = CardInstance(object_id='counted:' + ref, ref=ref, oracle_id=record.oracle_id, printed_name=record.name, owner=owner, controller=controller, zone=zone, zone_timestamp=engine._next_zone_timestamp(), acquired_control_turn_count=-1, known_to=[owner] if zone in {'hand', 'library'} else list(engine.seats), revealed_to=[] if zone in {'hand', 'library'} else list(engine.seats))
        engine.state.cards[card.object_id] = card
        engine.state.players[controller if zone == 'battlefield' else owner].zones[zone].append(card.object_id)
        return card

    def ready(self, session, source, mana=None):
        engine = session.engine; engine.state.started = True
        engine.state.active_player = 'A'; engine.state.phase = 'precombat_main'; engine.state.step = 'main'
        engine.state.players['A'].mana_pool.update(mana or {'C': 8, 'R': 1})
        engine.permissions.invalidate_current(); engine.state.pending_decision = None
        engine._grant_priority('A'); engine.pump()
        programs = engine.semantics.programs_for_oracle(source.oracle_id)
        self.assertTrue(programs); self.assertTrue(all(engine.semantic_program_is_current_trusted(p) for p in programs))
        return session.packet('pilot:A', full=True)['decision']['ctx']['legal']['actions']

    def checkpoint(self, session):
        session.initial_checkpoint = checkpoint_envelope(session.state)
        session.commands.clear(); session.decisions.clear()

    def resolve(self, session):
        for _ in range(28):
            if session.state.pending_decision and session.state.pending_decision.kind != 'priority': return
            if not session.state.stack: return
            result = session.act(session.pending_principals()[0], {'action_id': 'pass'})
            self.assertTrue(result.ok, result.summary)
        self.fail('Counted cost stack did not resolve')

    def replay(self, session):
        expected = authoritative_state_hash(session.state)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'counted-cost-record'; session.save(path)
            self.assertEqual(expected, authoritative_state_hash(CommanderSession.load(self.db, path).state))
            result = replay_record(path, self.db, verify=True)
        self.assertTrue(result['ok'], {key: value for key, value in result.items() if key != 'events'})
        self.assertEqual(expected, result['final_state_hash'])

    def test_real_lavamancer_full_graveyard_payment_and_action_rollback_replay(self):
        session = self.session(6020201); engine = session.engine
        source = self.add(engine, 'Grim Lavamancer', ref='LAVAMANCER')
        cards = [self.add(engine, 'Generic Payment Plains', ref=ref, zone='graveyard') for ref in ('FIRST', 'SECOND')]
        other = self.add(engine, 'Generic Payment Plains', ref='OTHER', zone='graveyard', owner='B')
        action = next(row for row in self.ready(session, source) if row['id'].startswith('activate:LAVAMANCER:'))
        self.assertEqual(2, action['cost_summary']['choose_cost'][0]['n'])
        self.assertEqual({'FIRST', 'SECOND'}, set(action['cost_summary']['choose_cost'][0]['legal_refs']))
        self.checkpoint(session); before = authoritative_state_hash(engine.state)
        for principal, refs in (('pilot:A', ['FIRST']), ('pilot:A', ['FIRST', 'FIRST']), ('pilot:A', ['FIRST', 'OTHER']), ('pilot:B', ['FIRST', 'SECOND'])):
            bad = session.act(principal, {'action_id': action['id'], 'cost_cards': refs, 'targets': ['B'], 'pay': 'auto'})
            self.assertFalse(bad.ok); self.assertEqual(before, authoritative_state_hash(engine.state))
        result = session.act('pilot:A', {'action_id': action['id'], 'cost_cards': [card.ref for card in cards], 'targets': ['B'], 'pay': 'auto'})
        self.assertTrue(result.ok, result.summary)
        self.assertTrue(all(session.state.cards[card.object_id].zone == 'exile' for card in cards))
        self.assertEqual('graveyard', session.state.cards[other.object_id].zone)
        self.resolve(session); self.assertEqual(38, session.state.players['B'].life)
        self.replay(session)

    def test_real_goblin_warrens_sacrifices_one_simultaneous_controlled_set(self):
        session = self.session(6020202); engine = session.engine
        source = self.add(engine, 'Goblin Warrens', ref='WARRENS')
        self.add(engine, 'Ruthless Knave', ref='GOBLIN-SEED')
        # Independently authored generic creature tokens are cost state, while
        # the printed Warrens ability is admitted through real registration.
        engine.create_token('A', name='Goblin', characteristics={'type_line': 'Creature — Goblin', 'power': '1', 'toughness': '1', 'colors': ['R']}, quantity=2)
        tokens = [card for card in engine.state.cards.values() if card.is_token and card.zone == 'battlefield']
        action = next(row for row in self.ready(session, source) if row['id'].startswith('activate:WARRENS:'))
        self.assertEqual(2, action['cost_summary']['choose_cost'][0]['n'])
        self.checkpoint(session)
        with mock.patch.object(engine, '_move_cards_simultaneously', wraps=engine._move_cards_simultaneously) as movement:
            result = session.act('pilot:A', {'action_id': action['id'], 'cost_cards': [card.ref for card in tokens], 'pay': 'auto'})
        self.assertTrue(result.ok, result.summary)
        self.assertTrue(any({object_id for object_id, _ in call.args[0]} == {card.object_id for card in tokens} for call in movement.call_args_list))
        self.resolve(session)
        current = [card for card in engine.state.cards.values() if card.is_token and card.zone == 'battlefield' and card.controller == 'A']
        self.assertEqual(3, len(current)); self.replay(session)

    def test_counted_sacrifice_replacements_suspend_whole_cost_load_and_resume_once(self):
        session = self.session(6020203); engine = session.engine
        source = self.add(engine, 'Eater of Hope', ref='EATER')
        cards = [self.add(engine, 'Llanowar Elves', ref=ref) for ref in ('FIRST', 'SECOND')]
        target = self.add(engine, 'Llanowar Elves', owner='B', ref='TARGET')
        self.add(engine, 'Generic Payment Destination Replacement', owner='B', ref='EXILE-ONE')
        self.add(engine, 'Generic Payment Competing Replacement', owner='C', ref='EXILE-TWO')
        action = next(row for row in self.ready(session, source, {'B': 1, 'C': 2}) if row['id'].startswith('activate:EATER:') and row['cost_summary'].get('choose_cost', [{}])[0].get('n') == 2)
        self.checkpoint(session)
        result = session.act('pilot:A', {'action_id': action['id'], 'cost_cards': [card.ref for card in reversed(cards)], 'targets': [target.ref], 'pay': 'auto'})
        self.assertTrue(result.ok, result.summary)
        self.assertIn('replacement', session.state.pending_decision.kind)
        self.assertTrue(all(session.state.cards[card.object_id].zone == 'battlefield' for card in cards))
        self.assertFalse(session.state.stack)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'pending-counted-cost'; session.save(path)
            session = CommanderSession.load(self.db, path)
        for _ in range(8):
            decision = session.state.pending_decision
            if decision is None or 'replacement' not in decision.kind: break
            principal = session.pending_principals()[0]; packet = session.packet(principal, full=True)['decision']
            result = session.act(principal, {'action_id': 'choose', 'replacement': packet['ctx']['options'][0]['id']})
            self.assertTrue(result.ok, result.summary)
        for card in cards:
            current = session.state.cards[card.object_id]
            self.assertEqual('exile', current.zone); self.assertEqual(1, sum(current.counters.values()))
        self.assertEqual(1, len(session.state.stack)); self.resolve(session)
        self.assertEqual('exile', session.state.cards[target.object_id].zone)
        self.replay(session)

    def test_counted_discard_activation_is_private_complete_and_replays(self):
        session = self.session(6020204); engine = session.engine
        source = self.add(engine, 'Zombie Infestation', ref='INFESTATION')
        cards = [self.add(engine, 'Generic Payment Plains', ref=ref, zone='hand') for ref in ('FIRST', 'SECOND')]
        self.add(engine, 'Generic Payment Plains', ref='OTHER', zone='hand', owner='B')
        action = next(row for row in self.ready(session, source) if row['id'].startswith('activate:INFESTATION:'))
        choice = action['cost_summary']['choose_cost'][0]
        self.assertEqual(2, choice['n']); self.assertNotIn('OTHER', choice['legal_refs'])
        for seat in 'BCD':
            self.assertNotIn('FIRST', str(session.packet('pilot:' + seat, full=True)))
            self.assertNotIn('SECOND', str(session.packet('pilot:' + seat, full=True)))
        self.checkpoint(session); before = authoritative_state_hash(engine.state)
        for refs in (['FIRST'], ['FIRST', 'FIRST'], ['FIRST', 'OTHER']):
            result = session.act('pilot:A', {'action_id': action['id'], 'cost_cards': refs})
            self.assertFalse(result.ok)
            self.assertEqual(before, authoritative_state_hash(engine.state))
        with mock.patch.object(engine, '_move_cards_simultaneously', wraps=engine._move_cards_simultaneously) as movement:
            result = session.act('pilot:A', {'action_id': action['id'], 'cost_cards': [card.ref for card in cards]})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual(1, movement.call_count)
        self.assertTrue(all(session.state.cards[card.object_id].zone == 'graveyard' for card in cards))
        self.resolve(session)
        zombies = [card for card in session.state.cards.values() if card.is_token and card.zone == 'battlefield' and card.controller == 'A']
        self.assertEqual(1, len(zombies)); self.replay(session)

    def test_counted_cost_sequential_movement_mutant_is_killed(self):
        from quorune.engine import CommanderEngine
        def sequential(host, changes, *, reason, transition_kinds=None, **kwargs):
            result = []
            for object_id, destination in changes:
                host.move_card(object_id, destination, reason=reason, transition_kind=transition_kinds[object_id])
                result.append(host.state.cards[object_id])
            return result
        with mock.patch.object(CommanderEngine, '_move_cards_simultaneously', sequential):
            with self.assertRaises(AssertionError):
                self.test_simultaneous_sacrifice_seals_each_departure_observers_before_either_leaves()

    def test_simultaneous_sacrifice_seals_each_departure_observers_before_either_leaves(self):
        session = self.session(6020205); engine = session.engine
        source = self.add(engine, 'Goblin Warrens', ref='WARRENS')
        first = self.add(engine, 'Pashalik Mons', ref='FIRST')
        second = self.add(engine, 'Pashalik Mons', ref='SECOND')
        # Two same-name legendary objects are initially present only until this
        # paid cost; no priority is granted before they are sacrificed together.
        ability = next(a for a in engine._activated_abilities(source) if a.choices and a.choices[0].count == 2)
        from quorune.rules.activation_costs import pay_counted_zone_change_activation_cost
        paid = pay_counted_zone_change_activation_cost(engine, actor='A', source=source, choice=ability.choices[0], response={'cost_cards': [first.ref, second.ref]})
        self.assertEqual([first.object_id, second.object_id], paid)
        triggers = [item for batch in engine.state.pending_trigger_batches for item in batch.items]
        triggers.extend(engine.state.stack)
        self.assertEqual(4, len(triggers), 'Each departing source must observe both simultaneous Goblin deaths')

    def test_real_counted_return_cost_uses_current_control_and_owner_hand(self):
        session = self.session(6020206); engine = session.engine
        source = self.add(engine, 'Soratami Mirror-Mage', ref='MIRROR-MAGE')
        lands = [self.add(engine, 'Island', ref=ref, owner='B' if index == 0 else 'A', controller='A') for index, ref in enumerate(('FIRST', 'SECOND', 'THIRD'))]
        target = self.add(engine, 'Llanowar Elves', ref='TARGET', owner='B')
        opposing = self.add(engine, 'Island', ref='OPPONENT', owner='B')
        action = next(row for row in self.ready(session, source, {'C': 3}) if row['id'].startswith('activate:MIRROR-MAGE:'))
        legal = action['cost_summary']['choose_cost'][0]['legal_refs']
        self.assertIn('FIRST', legal); self.assertNotIn(opposing.ref, legal)
        self.checkpoint(session); before = authoritative_state_hash(engine.state)
        bad = session.act('pilot:A', {'action_id': action['id'], 'cost_cards': ['FIRST', 'SECOND', 'OPPONENT'], 'targets': [target.ref], 'pay': 'auto'})
        self.assertFalse(bad.ok); self.assertEqual(before, authoritative_state_hash(engine.state))
        result = session.act('pilot:A', {'action_id': action['id'], 'cost_cards': [card.ref for card in lands], 'targets': [target.ref], 'pay': 'auto'})
        self.assertTrue(result.ok, result.summary)
        for card in lands:
            current = session.state.cards[card.object_id]
            self.assertEqual('hand', current.zone)
            self.assertIn(card.object_id, session.state.players[card.owner].zones['hand'])
        self.resolve(session); self.assertEqual('hand', session.state.cards[target.object_id].zone)
        self.replay(session)

from inherited_composition_fixture import InheritedNativeFixture, SelectedCatalogFixture
import test_source_attack_alone as combat


class GraveyardSelfReturnCostTests(SelectedCatalogFixture, unittest.TestCase):
    name = "Bone Dragon"
    _reject = combat.SourceAttackAloneNativeTests._reject
    _flying_block = combat.SourceAttackAloneNativeTests._flying_block

    def setUp(self):
        self.use_selected_catalog()

    def test_counted_unrestricted_other_cards_requires_graveyard_source(self):
        from capability_registry_support import registry_downgrading
        from quorune.abilities import activation_origin_allowed, parse_activated_abilities

        card = self.db.lookup(self.name, fuzzy=False)
        self.assertEqual("51926430-b98a-424d-9347-c36938132825", card.oracle_id)
        ability, = parse_activated_abilities(card_name=card.name, oracle_text=card.oracle_text)
        self.assertEqual(("graveyard",), ability.zones)
        self.assertTrue(activation_origin_allowed(ability, "graveyard"))
        widened = replace(ability, zones=("graveyard", "battlefield", "hand"))
        self.assertFalse(activation_origin_allowed(widened, "battlefield"))
        self.assertFalse(activation_origin_allowed(widened, "hand"))
        options = dict(capability_registry=self.registry, capability_profile="commander_review")
        ir = compile_oracle_card(card, **options)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        flying, activation = ir.faces[0].nodes
        self.assertIn("combat.block.flying", flying.capability_dependencies)
        self.assertEqual(card.oracle_text.splitlines()[1], card.oracle_text[activation.span.start:activation.span.end])
        self.assertEqual("graveyard", activation.active_zone)
        self.assertIn("activation.selected_zone_change.fixed", activation.capability_dependencies)
        choice, = activation.cost["choices"]
        self.assertEqual(("exile_one_from_graveyard", 7, 1), (choice["k"], choice["n"], choice["other"]))
        self.assertEqual("$actor", choice["q"]["owner"])
        self.assertFalse(choice["q"]["types_all"])
        self.assertFalse(choice["q"]["types_any"])
        for dependency in ("activation.selected_zone_change.fixed", "combat.block.flying"):
            registry = registry_downgrading(dependency, verified_fingerprint=self.registry.evidence_fingerprint)
            incomplete = compile_oracle_card(card, capability_registry=registry, capability_profile="commander_review")
            self.assertNotEqual("exact", incomplete.status)
            self.assertTrue(incomplete.material_residuals)
        for old, new in (("seven other cards", "eleven other cards"),
                         ("seven other cards", "seven other cards at random"),
                         ("Return this card from your graveyard to the battlefield tapped.", "Draw a card.")):
            with self.subTest(new=new):
                other = replace(card, oracle_text=card.oracle_text.replace(old, new))
                self.assertNotEqual("exact", compile_oracle_card(other, **options).status)

    def graveyard(self, game, *, count=7, prefix="cost"):
        names = ("Grizzly Bears", "Island", "Sol Ring", "Dark Ritual", "Fervor", "Disenchant", self.name)
        return [self.add(game.engine, name, zone="graveyard", ref=f"{prefix}-{i}")
                for i, name in enumerate(names[:count])]

    def offers(self, game, source):
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        return [row for row in actions if row["id"].startswith(f"activate:{source.ref}:")]

    def test_no_offer_without_seven_others_two_black_and_a_graveyard_source(self):
        for index, (count, black, zone) in enumerate(((6, 2, "graveyard"), (7, 1, "graveyard"),
                                                     (7, 2, "battlefield"), (7, 2, "hand"))):
            with self.subTest(count=count, black=black, zone=zone):
                game = self.session(6020280 + index)
                source = self.add(game.engine, self.name, zone=zone)
                self.graveyard(game, count=count)
                self.add(game.engine, "Swamp", seat="B", zone="graveyard")
                scenario.prepare_checkpoint(self, game, source, mana={"B": black, "C": 5 - black})
                self.assertFalse(self.offers(game, source))

    def test_seven_other_cards_paid_before_return_tapped_then_flying_blocks(self):
        game = self.session(6020284)
        source = self.add(game.engine, self.name, zone="graveyard")
        original = source.logical_object_id
        cards = self.graveyard(game)
        foreign = self.add(game.engine, "Swamp", seat="B", zone="graveyard")
        hidden = self.add(game.engine, "Counterspell", zone="hand", ref="private-dragon-hand")
        ground = self.add(game.engine, "Grizzly Bears", seat="B")
        reach = self.add(game.engine, "Giant Spider", seat="B")
        game.state.current_turn = TurnEntry("before-dragon-untap", "D")
        game.state.last_normal_turn_player = "D"
        scenario.prepare_checkpoint(self, game, source, active="D", actor="A", mana={"C": 3, "B": 2})
        action, = self.offers(game, source)
        refs = [card.ref for card in cards]
        selection, = action["cost_summary"]["choose_cost"]
        self.assertEqual(7, selection["n"])
        self.assertEqual(set(refs), set(selection["legal_refs"]))
        command = {"action_id": action["id"], "pay": "auto", "cost_cards": refs}
        for invalid in (refs[:-1], refs[:-1] + [refs[0]], refs[:-1] + [foreign.ref],
                        refs[:-1] + [source.ref], refs[:-1] + [hidden.ref], refs + [source.ref]):
            self._reject(game, "pilot:A", {**command, "cost_cards": invalid})
        self._reject(game, "pilot:B", command)
        scenario.accepted_action(self, game.act, "pilot:A", command)
        self.assertEqual(0, sum(game.state.players["A"].mana_pool.values()))
        self.assertEqual({card.object_id for card in cards}, set(game.state.players["A"].zones["exile"]))
        self.assertEqual("graveyard", game.state.cards[foreign.object_id].zone)
        self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
        ability, = game.state.stack
        self.assertEqual(("activated_ability", source.object_id), (ability.kind, ability.source_object_id))
        for seat in "BCD":
            self.assertNotIn(hidden.ref, json.dumps(game.packet("pilot:" + seat, full=True)))
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        returned = game.state.cards[source.object_id]
        self.assertNotEqual(original, returned.logical_object_id)
        self.assertEqual(("battlefield", "A", True), (returned.zone, returned.controller, returned.tapped))
        self.assertEqual((5, 4), tuple(game.engine._numeric_stat(returned.object_id, stat)
                                       for stat in ("power", "toughness")))
        self.until(game, lambda s: s.state.active_player == "A" and s.state.phase == "precombat_main")
        self.assertFalse(game.state.cards[source.object_id].tapped)
        self.attack(game, [(returned, "B")])
        self._flying_block(game, returned, ground, reach)
        self.replay(game, load=True)

    def test_earlier_activation_cannot_reanimate_a_later_graveyard_incarnation(self):
        game = self.session(6020285)
        source = self.add(game.engine, self.name, zone="graveyard")
        original = source.logical_object_id
        first = self.graveyard(game, prefix="first")
        second = self.graveyard(game, prefix="second")
        removal = self.add(game.engine, "Murder", zone="hand", seat="B")
        self.assert_closed(game, source)
        self.prepare(game, mana={"C": 6, "B": 4})
        game.state.players["B"].mana_pool.update({"C": 1, "B": 2})
        self.checkpoint(game)
        for group in (first, second):
            self.priority(game, "A")
            action, = self.offers(game, source)
            scenario.accepted_action(self, game.act, "pilot:A", {
                "action_id": action["id"], "cost_cards": [card.ref for card in group], "pay": "auto",
            })
        self.assertEqual(2, len(game.state.stack))
        self.resolve_top(game)
        returned = game.state.cards[source.object_id]
        self.assertEqual("battlefield", returned.zone)
        self.assertTrue(returned.tapped)
        self.cast_for(game, "B", removal, [returned.ref])
        self.resolve_top(game)
        departed = game.state.cards[source.object_id]
        self.assertEqual("graveyard", departed.zone)
        self.assertNotEqual(original, departed.logical_object_id)
        self.assertEqual(1, len(game.state.stack))
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
        self.assertEqual({c.object_id for c in first + second}, set(game.state.players["A"].zones["exile"]))
        self.replay(game, load=True)


class ForageNativeTests(InheritedNativeFixture, unittest.TestCase):
    setUpClass = native_fixture.bound_native_database_setup(
        filename="forage-costs.sqlite3",
        sources=(
            "bound-effect-program-cards.json",
            "counted-activation-costs.json",
        ),
        deck_name="Flourishing Squirrels",
    )

    def _forage_action(self, session, source):
        self.priority(session, "A")
        actions = session.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        action, = [row for row in actions if row["id"].startswith(f"activate:{source.ref}:")]
        return action

    def _rejected(self, session, principal, command):
        before = authoritative_state_hash(session.state)
        failed = scenario.rejected_action(self, session.act, f"pilot:{principal}", command)
        self.assertEqual(before, authoritative_state_hash(session.state))

    def _token_squirrels(self, session, seat):
        return [card for card in session.state.cards.values()
                if card.zone == "battlefield" and card.controller == seat and card.is_token
                and "squirrel" in session.engine._effective_type_parts(card)[1]]

    def test_camellia_food_payment_uses_current_control_and_counters_the_new_squirrel(self):
        session = self.session(106000270)
        engine = session.engine
        source = self.add(engine, "Camellia, the Seedmiser", ref="FORAGE-CAMELLIA")
        meal = self.add(engine, "Forage Food Witness", seat="B", ref="FORAGE-BORROWED")
        opponent_meal = self.add(engine, "Forage Food Witness", seat="C", ref="FORAGE-OPPONENT")
        wrong_type = self.add(engine, "Forage Nonfood Witness", ref="FORAGE-NONFOOD")
        own = self.add(engine, "Forage Squirrel Witness", ref="FORAGE-SQUIRREL")
        foreign = self.add(engine, "Forage Squirrel Witness", seat="B", ref="FORAGE-FOREIGN-SQUIRREL")
        graveyard = [self.add(engine, "Forage Squirrel Witness", zone="graveyard", ref=f"FORAGE-GRAVE-{index}")
                     for index in range(3)]
        foreign_graveyard = self.add(engine, "Forage Squirrel Witness", seat="B", zone="graveyard", ref="FORAGE-FOREIGN-GRAVE")
        forest = self.add(engine, "Forest", ref="FORAGE-FOREST")
        engine.change_control(meal.object_id, "A", reason="Seed a borrowed Food")
        meal.acquired_control_turn_count = -1
        for card in (source, meal):
            self.assert_closed(session, card)
        self.assertIn("menace", engine._combat_keywords(source))
        self.assertIn("menace", engine._combat_keywords(own))
        self.assertNotIn("menace", engine._combat_keywords(foreign))
        scenario.prepare_checkpoint(self, session, mana={})
        action = self._forage_action(session, source)
        field = action["choice_schema"]["cost_cards"]
        self.assertEqual([1, 3], field["allowed_counts"])
        self.assertEqual({meal.ref, *(card.ref for card in graveyard)}, set(field["legal_refs"]))
        offer = {"action_id": action["id"], "pay": "auto"}
        for actor, refs in (
            ("B", [meal.ref]), ("A", [wrong_type.ref]), ("A", [opponent_meal.ref]),
            ("A", [graveyard[0].ref]), ("A", [meal.ref, graveyard[0].ref, graveyard[1].ref]),
            ("A", [graveyard[0].ref, graveyard[1].ref, foreign_graveyard.ref]),
        ):
            self._rejected(session, actor, {**offer, "cost_cards": refs})
        accepted = scenario.accepted_action(self, session.act, "pilot:A", {**offer, "cost_cards": [meal.ref]})
        self.assertTrue(session.state.cards[forest.object_id].tapped)
        self.assertEqual(0, sum(session.state.players["A"].mana_pool.values()))
        self.assertIn(meal.object_id, session.state.players["B"].zones["graveyard"])
        self.assertEqual(("activated_ability", "triggered_ability"),
                         tuple(item.kind for item in session.state.stack))
        self.assertEqual((), tuple(self._token_squirrels(session, "A")))
        session = self.replay(session, load=True)
        self.assertIsNone(self.resolve(session))
        token, = self._token_squirrels(session, "A")
        self.assertEqual(1, token.counters.get("+1/+1"))
        self.assertEqual(1, session.state.cards[own.object_id].counters.get("+1/+1"))
        self.assertFalse(session.state.cards[source.object_id].counters)
        self.assertFalse(session.state.cards[foreign.object_id].counters)
        self.replay(session, load=True)

    def test_camellia_forage_exiles_three_owned_cards_and_keeps_food_trigger_idle(self):
        session = self.session(106000271)
        engine = session.engine
        source = self.add(engine, "Camellia, the Seedmiser")
        own = self.add(engine, "Forage Squirrel Witness", ref="FORAGE-EXILE-SQUIRREL")
        graveyard = [self.add(engine, "Forage Squirrel Witness", zone="graveyard", ref=f"FORAGE-EXILE-{index}")
                     for index in range(3)]
        foreign = self.add(engine, "Forage Squirrel Witness", seat="C", zone="graveyard", ref="FORAGE-EXILE-FOREIGN")
        self.add(engine, "Forage Food Witness", seat="D", ref="FORAGE-EXILE-OTHER-FOOD")
        scenario.prepare_checkpoint(self, session, source, mana={"C": 2})
        action = self._forage_action(session, source)
        field = action["choice_schema"]["cost_cards"]
        self.assertEqual([3], field["allowed_counts"])
        self.assertEqual({card.ref for card in graveyard}, set(field["legal_refs"]))
        offer = {"action_id": action["id"], "pay": "auto"}
        for refs in ([graveyard[0].ref, graveyard[1].ref],
                     [graveyard[0].ref, graveyard[0].ref, graveyard[2].ref],
                     [graveyard[0].ref, graveyard[1].ref, foreign.ref]):
            self._rejected(session, "A", {**offer, "cost_cards": refs})
        accepted = session.act("pilot:A", {**offer, "cost_cards": [card.ref for card in graveyard]})
        self.assertTrue(accepted.ok, accepted.summary)
        self.assertEqual(("activated_ability",), tuple(item.kind for item in session.state.stack))
        self.assertIsNone(self.resolve(session))
        self.assertEqual({card.object_id for card in graveyard}, set(session.state.players["A"].zones["exile"]))
        self.assertEqual("graveyard", session.state.cards[foreign.object_id].zone)
        self.assertEqual(1, session.state.cards[own.object_id].counters.get("+1/+1"))
        self.assertFalse(self._token_squirrels(session, "A"))
        self.replay(session, load=True)

    def test_camellia_groups_foods_in_one_sacrifice_batch_and_excludes_nonfood_or_other_player(self):
        for actor, foods in (("A", 2), ("A", 1), ("A", 0), ("B", 2)):
            with self.subTest(actor=actor, foods=foods):
                session = self.session(106000272 + foods)
                engine = session.engine
                source = self.add(engine, "Camellia, the Seedmiser")
                warrens = self.add(engine, "Goblin Warrens", seat=actor, ref="FORAGE-BATCH-WARRENS")
                selected = [self.add(engine, "Forage Food Witness" if rank < foods else "Forage Nonfood Witness",
                                     seat=actor, ref=f"FORAGE-BATCH-{rank}") for rank in range(2)]
                self.assert_closed(session, source)
                self.assert_closed(session, warrens)
                mana = {"C": 2, "R": 1}
                self.prepare(session, mana=mana if actor == "A" else {})
                if actor != "A":
                    session.state.players[actor].mana_pool.update(mana)
                self.checkpoint(session)
                self.priority(session, actor)
                actions = session.packet(f"pilot:{actor}", full=True)["decision"]["ctx"]["legal"]["actions"]
                action, = [row for row in actions if row["id"].startswith(f"activate:{warrens.ref}:")]
                executed = scenario.accepted_action(self, session.act, f"pilot:{actor}", {
                    "action_id": action["id"], "pay": "auto",
                    "cost_cards": [card.ref for card in selected],
                })
                expected = int(actor == "A" and foods > 0)
                self.assertEqual(expected, sum(item.kind == "triggered_ability" for item in session.state.stack))
                self.assertIsNone(self.resolve(session))
                self.assertEqual(expected, len(self._token_squirrels(session, "A")))
                self.replay(session, load=True)

    def test_camellia_requires_typed_forage_and_actual_food_sacrifice_group(self):
        from copy import deepcopy
        from dataclasses import replace
        from quorune.abilities import CostChoice
        from quorune.rules.capabilities import CapabilityRegistry
        from quorune.rules.event_subscriptions import (
            CONTROLLER_FOOD_SACRIFICE_GROUP_CAPABILITY, controller_food_sacrifice_group_dependencies,
        )
        from quorune.rules.forage import FORAGE_ACTIVATION_CAPABILITY, forage_activation_runtime_dependencies

        record = self.db.lookup("Camellia, the Seedmiser")
        ir = compile_oracle_card(record, capability_registry=self.registry, capability_profile="commander_review")
        self.assertEqual("exact", ir.status, ir.material_residuals)
        for text in (
            record.oracle_text.replace("sacrifice one or more Foods", "sacrifice one or more objects of an unknown type"),
            record.oracle_text.replace("{2}, Forage", "{2}, Forage twice"),
        ):
            with self.subTest(text=text):
                candidate = compile_oracle_card(replace(record, oracle_text=text), capability_registry=self.registry,
                                                capability_profile="commander_review")
                self.assertNotEqual("exact", candidate.status)
        for updates in ({"count": 2}, {"zone": "graveyard"}, {"card_type": "artifact"}):
            with self.subTest(updates=updates), self.assertRaises(ValueError):
                CostChoice(kind="forage", **updates)

        session = self.session(106000279)
        source = self.add(session.engine, "Camellia, the Seedmiser")
        self.assert_closed(session, source)
        programs = session.engine.semantics.programs_for_oracle(source.oracle_id)
        activated, = (p for p in programs if p.event == "activate")
        triggered, = (p for p in programs if p.event == "permanent.sacrificed")
        self.assertIn(FORAGE_ACTIVATION_CAPABILITY, forage_activation_runtime_dependencies(activated))
        self.assertIn(CONTROLLER_FOOD_SACRIFICE_GROUP_CAPABILITY, controller_food_sacrifice_group_dependencies(triggered))
        invalid = replace(triggered, coverage=tuple(coverage for coverage in triggered.coverage if coverage != "one_or_more_event_batch"))
        with self.assertRaises(ValueError):
            controller_food_sacrifice_group_dependencies(invalid)
        invalid = replace(activated, cost_schema={**activated.cost_schema, "choices": []})
        with self.assertRaises(ValueError):
            forage_activation_runtime_dependencies(invalid)

        raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        for dependency in (FORAGE_ACTIVATION_CAPABILITY, CONTROLLER_FOOD_SACRIFICE_GROUP_CAPABILITY,
                           "activation.selected_zone_change.fixed", "trigger.event.normalized_zone_change"):
            with self.subTest(dependency=dependency):
                blocked = deepcopy(raw)
                authority = next(row for row in blocked["capabilities"] if row["id"] == dependency)
                authority.update(status="blocked", blockers=["Required Forage or Food group authority withdrawn"])
                candidate = compile_oracle_card(record, capability_registry=CapabilityRegistry(blocked),
                                                capability_profile="commander_review")
                self.assertNotEqual("exact", candidate.status)
