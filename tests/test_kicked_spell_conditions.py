from __future__ import annotations
from quorune.rules.capabilities import read_capability_registry_document

from copy import deepcopy
from dataclasses import replace
import json
from pathlib import Path
import tempfile
import unittest
from unittest import mock

from common import ROOT, keep_all, packet_without_decision_capability
from inherited_composition_fixture import SelectedCatalogFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.model import CardInstance, GameConfig
from quorune.oracle_ir import compile_oracle_card, register_generated_programs
from quorune.record import authoritative_state_hash, checkpoint_envelope, replay_record
from quorune.rules.capabilities import load_default_capability_registry
from quorune.session import CommanderSession
from scripts.build_test_database import _card_payload, build_fixture_database

from quorune.compiler.kicked_spell_conditions import kicked_spell_condition_template
from quorune.oracle_ir import _reviewed_effect_template
from quorune.resolution_conditions import validate_resolution_condition_instruction
from quorune.semantic_choices.resolution_condition import PublicResolutionConditionHandler
from quorune.semantic_choices import SemanticChoiceContext, SnapshotSemanticChoiceQuery, SemanticChoiceError
from native_database_fixture import native_database_teardown


class KickedSpellConditionTests(unittest.TestCase):
    def test_kicked_full_program_survives_numeric_condition_dependency_consumer(self):
        from test_bound_effect_programs import record
        text='Kicker {1}\nDraw a card. If this spell was kicked, draw a card.'
        ir=compile_oracle_card(replace(record(text),keywords=('Kicker',)),capability_registry=load_default_capability_registry(),capability_profile='commander_review')
        self.assertEqual('exact',ir.status,ir.material_residuals)
        node=next(n for n in ir.faces[0].nodes if n.effects)
        self.assertIn('resolution.effect.fixed_cast_fact',node.capability_dependencies)
        self.assertNotIn('condition.creature.fixed_numeric_exists',node.capability_dependencies)
        numeric=compile_oracle_card(record('If you control a creature with power 4 or greater, draw a card.'),
            capability_registry=load_default_capability_registry(),capability_profile='commander_review')
        self.assertEqual('exact',numeric.status,numeric.material_residuals)
        self.assertIn('condition.creature.fixed_numeric_exists',numeric.faces[0].nodes[0].capability_dependencies)

    def test_kicked_result_is_separate_from_mandatory_prefix(self):
        result = kicked_spell_condition_template(
            "Return target nonland permanent to its owner's hand. If this spell was kicked, draw a card.",
            compile_component=lambda text: _reviewed_effect_template(text, card_name='Witness'),
        )
        self.assertIsNotNone(result)
        effects = result[1]
        self.assertEqual('bounce', effects[0]['op'])
        self.assertEqual('$context.kicked', effects[1]['cast_fact'])
        self.assertEqual('draw', effects[1]['effects'][0]['op'])
        self.assertIsNotNone(result[2])

    def test_runtime_cast_fact_accepts_only_sealed_boolean_and_locked_controller(self):
        result = kicked_spell_condition_template('If this spell was kicked, draw a card.', compile_component=lambda text: _reviewed_effect_template(text, card_name='Witness'))
        effect = {**result[1][0], 'player': 'A', 'effects': [{'op': 'draw', 'player': 'A', 'count': 1, 'private': True}]}
        query = SnapshotSemanticChoiceQuery(seat_order=('A', 'B'), active_order=('A', 'B'))
        context = SemanticChoiceContext(actor='A', stack_ref='STACK', stack_controller='A', stack_label='Witness', source_ref=None, card_ref=None, semantic_program_id='Witness', semantic_program_version=1, query=query)
        handler = PublicResolutionConditionHandler()
        for paid in (False, True):
            prepared = handler.prepare({**effect, 'cast_fact': paid}, context)
            self.assertEqual(1 if paid else 0, len(prepared.auto_continue.prepend_effects))
        for value in (None, 1, 'yes', '$context.kicked'):
            with self.subTest(value=value), self.assertRaises((ValueError, SemanticChoiceError)):
                handler.prepare({**effect, 'cast_fact': value}, context)
        with self.assertRaises(SemanticChoiceError):
            handler.prepare({**effect, 'player': 'B', 'cast_fact': True}, context)

    def test_cast_condition_rejects_self_replacement_open_targets_and_unknown_fields(self):
        for text in ('If this spell was kicked, instead draw two cards.', 'If this spell was kicked, destroy another target creature.', 'If this spell was kicked, draw X cards.'):
            with self.subTest(text=text):
                self.assertIsNone(kicked_spell_condition_template(text, compile_component=lambda body: _reviewed_effect_template(body, card_name='Witness')))
        result = kicked_spell_condition_template('If this spell was kicked, draw a card.', compile_component=lambda text: _reviewed_effect_template(text, card_name='Witness'))
        with self.assertRaises(ValueError):
            validate_resolution_condition_instruction({**result[1][0], 'unknown': True})

    def test_kicked_cast_fact_dependency_mutants_fail_closed(self):
        import json
        from test_fixed_optional_mana_payment_triggers import payment_record
        from quorune.rules.capabilities import CapabilityRegistry
        record = payment_record('Kicker {1}{U}\nDraw two cards. If this spell was kicked, you gain 3 life.', type_line='Sorcery')
        raw = read_capability_registry_document(ROOT / 'quorune/rules/capability-registry.json')
        for id in ('resolution.effect.fixed_cast_fact', 'resolution.effect.public_condition', 'casting.kicker.fixed_mana'):
            value = deepcopy(raw); cap = next(r for r in value['capabilities'] if r['id'] == id)
            cap.update(status='blocked', blockers=['Independent cast-fact mutation'])
            with self.subTest(id=id):
                self.assertNotEqual('exact', compile_oracle_card(record, capability_registry=CapabilityRegistry(value)).status)


class KickedCreatureSetTests(SelectedCatalogFixture, unittest.TestCase):
    def setUp(self):
        self.use_selected_catalog()

    def test_printed_pairs_bind_one_closed_no_target_set_per_cast_choice(self):
        fixture = json.loads((ROOT / "tests/fixtures/kicked-spell-conditions.json").read_bytes())
        for name, count in (("Heroic Charge", 6), ("Savage Offensive", 7)):
            with self.subTest(name=name):
                card = self.db.lookup(name, fuzzy=False)
                expected, = (row for row in fixture["cards"] if row.get("name") == name)
                self.assertEqual(expected, _card_payload(card))
                rulings = [row for row in fixture["rulings"] if row["oracle_id"] == card.oracle_id]
                self.assertEqual(count, len(rulings))
                self.assertCountEqual(rulings, [
                    dict(oracle_id=r.oracle_id, published_at=r.published_at, source=r.source, comment=r.comment)
                    for r in self.db.rulings(card)
                ])
                ir = compile_oracle_card(card, capability_registry=self.registry, capability_profile="commander_review")
                self.assertEqual("exact", ir.status, ir.material_residuals)
                self.assertFalse(ir.material_residuals)
                self.assertEqual(card.oracle_text.splitlines(), [node.text for node in ir.faces[0].nodes])
                result, = (node for node in ir.faces[0].nodes if node.effects)
                self.assertIsNone(result.target_schema)
                self.assertIn("resolution.effect.fixed_cast_fact", result.capability_dependencies)
                wrapper, = result.effects
                self.assertEqual((4, "$context.kicked"), (wrapper["schema_version"], wrapper["cast_fact"]))
                normal, = wrapper["otherwise_effects"]
                paid, = wrapper["effects"]
                self.assertEqual(normal["predicate"], paid["predicate"])
                self.assertEqual("$controller", paid["predicate"]["controller"])

    def test_unrelated_recipients_and_durations_cannot_bind_the_rider(self):
        for body in (
            "a different creature gains trample until end of turn.",
            "those creatures also gain trample until your next turn.",
            "those creatures also gain trample until end of turn instead.",
            "they gain trample until end of turn. Draw a card.",
        ):
            with self.subTest(body=body):
                text = "Creatures you control get +2/+1 until end of turn. If this spell was kicked, " + body
                self.assertIsNone(kicked_spell_condition_template(
                    text, compile_component=lambda line: _reviewed_effect_template(line, card_name="Witness"),
                ))

    def reject(self, game, seat, command):
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:" + seat, command).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))

    def test_kicker_requires_its_own_colored_mana(self):
        for name, mana in (("Heroic Charge", {"W": 2, "C": 4}), ("Savage Offensive", {"R": 1, "C": 2})):
            with self.subTest(name=name):
                game = self.session(7023361)
                spell = self.add(game.engine, name, zone="hand")
                self.prepare(game, mana=mana)
                self.checkpoint(game)
                action = self.action(game, "A", spell)
                self.reject(game, "A", {"action_id": action["id"], "cost_option": "kicked", "pay": "auto"})
                result = game.act("pilot:A", {"action_id": action["id"], "cost_option": "normal", "pay": "auto"})
                self.assertTrue(result.ok, result.summary)
                self.assertIs(False, game.state.stack[-1].context["kicked"])
                self.assertIsNone(self.resolve(game))
                self.assertEqual("graveyard", game.state.cards[spell.object_id].zone)
                self.replay(game, load=True)

    def assert_bear(self, game, card, power=2, toughness=2, *, strike=False, trample=False):
        self.assertEqual((power, toughness), tuple(
            game.engine._numeric_stat(card.object_id, stat) for stat in ("power", "toughness")
        ))
        keywords = game.engine._combat_keywords(game.state.cards[card.object_id])
        self.assertEqual(strike, "first strike" in keywords)
        self.assertEqual(trample, "trample" in keywords)

    def test_opposite_kicker_facts_on_stack_lock_their_own_sets_until_cleanup(self):
        for charge_paid in (False, True):
            with self.subTest(charge_paid=charge_paid):
                game = self.session(7023362 + charge_paid)
                engine = game.engine
                offensive = self.add(engine, "Savage Offensive", zone="hand")
                charge = self.add(engine, "Heroic Charge", zone="hand")
                own = self.add(engine, "Grizzly Bears")
                enemy = self.add(engine, "Grizzly Bears", seat="B", ref="enemy-bear")
                response = self.add(engine, "Ashcoat Bear", zone="hand")
                later = self.add(engine, "Runeclaw Bear", zone="hand")
                private = self.add(engine, "Counterspell", seat="C", zone="hand", ref="private-kicker-control")
                self.prepare(game, mana={"C": 10, "W": 2, "R": 3, "G": 4})
                self.checkpoint(game)
                for spell, paid, cost in (
                    (offensive, not charge_paid, 2 if charge_paid else 3),
                    (charge, charge_paid, 6 if charge_paid else 4),
                ):
                    self.assert_closed(game, spell)
                    programs = engine.semantics.programs_for_oracle(spell.oracle_id)
                    self.assertTrue(programs)
                    self.assertTrue(all(engine.semantic_program_is_current_trusted(p) for p in programs))
                    self.priority(game, "A")
                    action = self.action(game, "A", spell)
                    option = "kicked" if paid else "normal"
                    self.assertIn(option, [row["id"] for row in action["cost_options"]])
                    command = {"action_id": action["id"], "cost_option": option, "pay": "auto"}
                    self.reject(game, "B", command)
                    before = sum(game.state.players["A"].mana_pool.values())
                    result = game.act("pilot:A", command)
                    self.assertTrue(result.ok, result.summary)
                    self.assertEqual(before - cost, sum(game.state.players["A"].mana_pool.values()))
                    self.assertIs(paid, game.state.stack[-1].context["kicked"])
                    self.assertFalse(game.state.stack[-1].targets)
                    self.assert_bear(game, own)
                game = self.replay(game, load=True)
                self.resolve_top(game)
                self.assertEqual("graveyard", game.state.cards[charge.object_id].zone)
                self.assertIs(not charge_paid, game.state.stack[-1].context["kicked"])
                self.assert_bear(game, own, 4, 3, trample=charge_paid)
                self.assert_bear(game, enemy)
                self.cast(game, "A", response)
                self.resolve_top(game)
                self.assert_bear(game, response)
                self.assertIsNone(self.resolve(game))
                self.assertEqual("graveyard", game.state.cards[offensive.object_id].zone)
                bonus = int(not charge_paid)
                self.assert_bear(game, own, 4 + bonus, 3 + bonus, strike=True, trample=charge_paid)
                self.assert_bear(game, response, 2 + bonus, 2 + bonus, strike=True)
                self.assert_bear(game, enemy)
                self.cast(game, "A", later)
                self.assertIsNone(self.resolve(game))
                self.assert_bear(game, later)
                turn = game.state.turn_sequence
                self.until(game, lambda s: s.state.turn_sequence > turn)
                for bear in (own, enemy, response, later):
                    self.assert_bear(game, bear)
                for seat in "ABCD":
                    packet = packet_without_decision_capability(game.packet("pilot:" + seat, full=True))
                    self.assertEqual(seat == "C", private.ref in json.dumps(packet))
                self.replay(game, load=True)


class KickedSpellActionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / 'kicked-spell.sqlite3'
        fixtures = ROOT / "tests/fixtures"
        build_fixture_database([
            fixtures / "fixed-resolution-payment-cards.json", fixtures / "kicked-spell-conditions.json",
            fixtures / "consult-star-charts-cards.json",
        ], path)
        cls.db = CardDatabase(path); cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition('Kicked spell deck', [DeckEntry('Generic Payment Commander', 1, 'commander'), DeckEntry('Generic Payment Plains', 30)], ['Generic Payment Commander'])

    tearDownClass = native_database_teardown()

    def session(self, seed):
        session = CommanderSession.create(self.db, {seat: deepcopy(self.deck) for seat in 'ABCD'}, first_player='A', seed=seed, config=GameConfig(seed=seed, auto_pass_empty_priority=False))
        keep_all(session); engine = session.engine
        engine.permissions.invalidate_current(); engine.state.pending_decision = None
        engine.state.priority_player = None; engine.state.priority_passes = []
        records = tuple(record for record in self.db.iter_cards() if compile_oracle_card(record, capability_registry=self.registry, capability_profile='commander_review').status == 'exact')
        register_generated_programs(self.db, engine.semantics, records, trust_level='trusted', capability_registry=self.registry, capability_profile='commander_review', promote_exact_runtime_handlers=True, promote_exact_trigger_programs=True, promote_exact_effect_programs=True, promote_exact_capability_declarations=True)
        return session

    def add(self, engine, name, *, ref, zone='hand', seat='A'):
        record = self.db.lookup(name)
        card = CardInstance(object_id='kicked-spell:' + ref, ref=ref, oracle_id=record.oracle_id, printed_name=record.name, owner=seat, controller=seat, zone=zone, zone_timestamp=engine._next_zone_timestamp(), known_to=[seat] if zone in {'hand', 'library'} else list(engine.seats), revealed_to=[] if zone in {'hand', 'library'} else list(engine.seats))
        engine.state.cards[card.object_id] = card; engine.state.players[seat].zones[zone].append(card.object_id)
        return card

    def ready(self, session, source, mana):
        engine = session.engine; engine.state.started = True; engine.state.active_player = 'A'
        engine.state.phase = 'precombat_main'; engine.state.step = 'main'
        engine.state.players['A'].mana_pool.update(mana)
        engine.permissions.invalidate_current(); engine.state.pending_decision = None
        engine._grant_priority('A'); engine.pump()
        self.assertTrue(all(engine.semantic_program_is_current_trusted(p) for p in engine.semantics.programs_for_oracle(source.oracle_id)))
        return next(row for row in session.packet('pilot:A', full=True)['decision']['ctx']['legal']['actions'] if row['id'] == 'cast:' + source.ref)

    def checkpoint(self, session):
        session.initial_checkpoint = checkpoint_envelope(session.state); session.commands.clear(); session.decisions.clear()

    def resolve(self, session):
        for _ in range(28):
            if session.state.pending_decision and session.state.pending_decision.kind != 'priority': return
            if not session.state.stack: return
            result = session.act(session.pending_principals()[0], {'action_id': 'pass'})
            self.assertTrue(result.ok, result.summary)
        self.fail('Kicked spell did not finish')

    def replay(self, session):
        expected = authoritative_state_hash(session.state)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'kicked-spell-record'; session.save(path)
            self.assertEqual(expected, authoritative_state_hash(CommanderSession.load(self.db, path).state))
            result = replay_record(path, self.db, verify=True)
        self.assertTrue(result['ok'], {key: value for key, value in result.items() if key != 'events'})
        self.assertEqual(expected, result['final_state_hash'])

    def test_real_roil_normal_and_kicked_cast_keep_prefix_and_optional_result_scope(self):
        for kicked in (False, True):
            with self.subTest(kicked=kicked):
                session = self.session(7023320 + int(kicked)); engine = session.engine
                spell = self.add(engine, 'Into the Roil', ref='ROIL')
                target = self.add(engine, 'Generic Payment Commander', ref='TARGET', zone='battlefield', seat='B')
                action = self.ready(session, spell, {'U': 2, 'C': 2})
                hand_before = len(session.state.players['A'].zones['hand']); self.checkpoint(session)
                result = session.act('pilot:A', {'action_id': action['id'], 'targets': [target.ref], 'cost_option': 'kicked' if kicked else 'normal', 'pay': 'auto'})
                self.assertTrue(result.ok, result.summary)
                self.assertIs(session.state.stack[-1].context['kicked'], kicked)
                self.resolve(session)
                self.assertEqual('hand', session.state.cards[target.object_id].zone)
                self.assertEqual(hand_before if kicked else hand_before - 1, len(session.state.players['A'].zones['hand']))
                self.replay(session)

    def test_consult_the_star_charts_keeps_one_or_two_from_the_current_lands_private_window(self):
        for kicked in (False, True):
            with self.subTest(kicked=kicked):
                game = self.session(7023330 + int(kicked))
                spell = self.add(game.engine, "Consult the Star Charts", ref="consult-spell")
                for index in range(3):
                    self.add(game.engine, "Generic Payment Plains", zone="battlefield", ref=f"consult-land-{index}")
                self.add(game.engine, "Generic Payment Plains", zone="battlefield", seat="B", ref="consult-foreign-land")
                private = [self.add(game.engine, "Generic Payment Plains", zone="library", ref=f"consult-top-{index}")
                           for index in range(3)]
                action = self.ready(game, spell, {"C": 2, "U": 2})
                self.checkpoint(game)
                cast = game.act("pilot:A", {"action_id": action["id"], "pay": "auto",
                                            "cost_option": "kicked" if kicked else "normal"})
                self.assertTrue(cast.ok, cast.summary)
                self.assertIs(kicked, game.state.stack[-1].context["kicked"])
                self.resolve(game)
                pending = game.state.pending_decision
                self.assertEqual(("semantic.choice", ["A"]), (pending.kind, pending.actors))
                context = game.packet("pilot:A", full=True)["decision"]["ctx"]
                self.assertEqual("fixed_library_selection", context["operation"])
                refs = [value["id"] for value in context["objects"]]
                self.assertEqual([card.ref for card in reversed(private)], refs)
                self.assertIsNone(game.packet("pilot:B", full=True)["decision"])

                keep = 2 if kicked else 1
                bad = {"action_id": "choose", "cards": refs[:3 - keep]}
                before = authoritative_state_hash(game.state)
                self.assertFalse(game.act("pilot:A", bad).ok)
                self.assertEqual(before, authoritative_state_hash(game.state))
                with tempfile.TemporaryDirectory() as directory:
                    loaded_path = Path(directory) / "consult-private-pending"
                    game.save(loaded_path)
                    game = CommanderSession.load(self.db, loaded_path)
                self.assertEqual(before, authoritative_state_hash(game.state))
                chosen = game.act("pilot:A", {"action_id": "choose", "cards": refs[:keep]})
                self.assertTrue(chosen.ok, chosen.summary)
                self.resolve(game)
                order = list(reversed(private))
                self.assertTrue(all(game.state.cards[card.object_id].zone == "hand" for card in order[:keep]))
                library = game.state.players["A"].zones["library"]
                self.assertEqual({card.object_id for card in order[keep:]}, set(library[:3 - keep]))
                self.replay(game)

    def test_illegal_roil_target_skips_kicked_draw_even_though_fact_is_paid(self):
        session = self.session(7023322); engine = session.engine
        spell = self.add(engine, 'Into the Roil', ref='ROIL')
        target = self.add(engine, 'Generic Payment Commander', ref='TARGET', zone='battlefield', seat='B')
        action = self.ready(session, spell, {'U': 2, 'C': 2})
        result = session.act('pilot:A', {'action_id': action['id'], 'targets': [target.ref], 'cost_option': 'kicked', 'pay': 'auto'})
        self.assertTrue(result.ok, result.summary)
        engine.move_card(target.object_id, 'graveyard', reason='Independent invalid-target boundary')
        hand_before = len(session.state.players['A'].zones['hand']); self.checkpoint(session)
        self.resolve(session)
        self.assertEqual(hand_before, len(session.state.players['A'].zones['hand'])); self.replay(session)

    def test_real_espionage_private_discard_after_prefix_pending_load_and_replay(self):
        session = self.session(7023323); engine = session.engine
        spell = self.add(engine, 'Phyrexian Espionage', ref='ESPIONAGE')
        action = self.ready(session, spell, {'U': 1, 'B': 1, 'C': 3})
        before = len(session.state.players['A'].zones['hand']); self.checkpoint(session)
        result = session.act('pilot:A', {'action_id': action['id'], 'cost_option': 'kicked', 'pay': 'auto'})
        self.assertTrue(result.ok, result.summary); self.resolve(session)
        self.assertEqual(before + 1, len(session.state.players['A'].zones['hand']))
        self.assertEqual(['B'], session.state.pending_decision.actors)
        for seat in 'ACD': self.assertIsNone(session.packet('pilot:' + seat, full=True)['decision'])
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'pending-espionage'; session.save(path)
            session = CommanderSession.load(self.db, path)
        for _ in range(4):
            if not session.state.pending_decision or session.state.pending_decision.kind == 'priority': break
            principal = session.pending_principals()[0]; seat = principal.rsplit(':', 1)[1]
            card = session.state.cards[session.state.players[seat].zones['hand'][0]]
            result = session.act(principal, {'action_id': 'choose', 'cards': [card.ref]})
            self.assertTrue(result.ok, result.summary)
        self.assertEqual(before + 1, len(session.state.players['A'].zones['hand']))
        self.replay(session)

    def test_missing_cast_fact_is_rejected_before_conditional_result(self):
        session = self.session(7023324); engine = session.engine
        spell = self.add(engine, 'Phyrexian Espionage', ref='ESPIONAGE')
        action = self.ready(session, spell, {'U': 1, 'C': 2})
        result = session.act('pilot:A', {'action_id': action['id'], 'cost_option': 'normal', 'pay': 'auto'})
        self.assertTrue(result.ok, result.summary)
        item = session.state.stack[-1]; item.context.pop('kicked')
        # The missing-fact behavior is verified directly at the registered
        # owner, without representing absence as an unpaid choice.
        handler = PublicResolutionConditionHandler()
        context = engine._semantic_choice_context(item, 'A', {})
        wrapper = {'op': 'apply_if_public_condition', 'schema_version': 2, 'player': 'A', 'condition': {'schema_version': 1, 'kind': 'kicked_cast'}, 'cast_fact': None, 'effects': [{'op': 'draw', 'player': 'A', 'count': 1, 'private': True}], 'mechanic_ids': ['cr-121-drawing-a-card'], 'prefix_mechanic_ids': []}
        with self.assertRaises(SemanticChoiceError): handler.prepare(wrapper, context)

    def test_actual_kicked_counter_result_keeps_source_attribution_after_prefix(self):
        session = self.session(7023325); engine = session.engine
        spell = self.add(engine, 'Strength of the Coalition', ref='COALITION')
        creature = self.add(engine, 'Generic Payment Commander', ref='CREATURE', zone='battlefield')
        other = self.add(engine, 'Generic Payment Commander', ref='OTHER', zone='battlefield', seat='B')
        action = self.ready(session, spell, {'G': 1, 'W': 1, 'C': 2})
        self.checkpoint(session)
        result = session.act('pilot:A', {'action_id': action['id'], 'targets': [creature.ref], 'cost_option': 'kicked', 'pay': 'auto'})
        self.assertTrue(result.ok, result.summary); self.resolve(session)
        self.assertEqual(1, session.state.cards[creature.object_id].counters.get('+1/+1'))
        self.assertFalse(session.state.cards[other.object_id].counters)
        self.replay(session)

    def test_copy_retains_kicked_fact_without_repaying_cost_owner(self):
        session = self.session(7023326); engine = session.engine
        spell = self.add(engine, 'Into the Roil', ref='ROIL')
        first = self.add(engine, 'Generic Payment Commander', ref='FIRST', zone='battlefield', seat='B')
        second = self.add(engine, 'Generic Payment Commander', ref='SECOND', zone='battlefield', seat='C')
        action = self.ready(session, spell, {'U': 2, 'C': 2})
        result = session.act('pilot:A', {'action_id': action['id'], 'targets': [first.ref], 'cost_option': 'kicked', 'pay': 'auto'})
        self.assertTrue(result.ok, result.summary)
        original = session.state.stack[-1]
        copied = engine._copy_stack_item(controller='A', target=original, targets=[second.ref], target_groups={}, reason='Independent copied Kicker choice witness')
        self.assertIs(True, copied.context['kicked'])
        self.checkpoint(session); hand_before = len(session.state.players['A'].zones['hand'])
        self.resolve(session)
        self.assertEqual(hand_before + 2, len(session.state.players['A'].zones['hand']))
        self.assertEqual('hand', session.state.cards[first.object_id].zone)
        self.assertEqual('hand', session.state.cards[second.object_id].zone)
        self.replay(session)

    def test_unconditional_cast_result_mutant_is_killed_by_actual_unpaid_cast(self):
        original = PublicResolutionConditionHandler.prepare
        def unconditional(handler, effect, context):
            return original(handler, {**effect, 'cast_fact': True} if effect.get('schema_version') == 2 else effect, context)
        with mock.patch.object(PublicResolutionConditionHandler, 'prepare', unconditional):
            session = self.session(7023327); engine = session.engine
            spell = self.add(engine, 'Into the Roil', ref='ROIL')
            target = self.add(engine, 'Generic Payment Commander', ref='TARGET', zone='battlefield', seat='B')
            action = self.ready(session, spell, {'U': 1, 'C': 1})
            before = len(session.state.players['A'].zones['hand'])
            result = session.act('pilot:A', {'action_id': action['id'], 'targets': [target.ref], 'cost_option': 'normal', 'pay': 'auto'})
            self.assertTrue(result.ok, result.summary); self.resolve(session)
            with self.assertRaises(AssertionError):
                self.assertEqual(before - 1, len(session.state.players['A'].zones['hand']))

    def test_actual_scalar_counter_quantity_reads_current_power_and_replays(self):
        session = self.session(1070301); engine = session.engine
        spell = self.add(engine, "Soul's Might", ref='MIGHT')
        target = self.add(engine, 'Generic Payment Commander', ref='TARGET', zone='battlefield')
        target.counters['+1/+1'] = 1
        action = self.ready(session, spell, {'G': 1, 'C': 4})
        self.checkpoint(session)
        result = session.act('pilot:A', {'action_id': action['id'], 'targets': [target.ref], 'pay': 'auto'})
        self.assertTrue(result.ok, result.summary); self.resolve(session)
        self.assertEqual(4, session.state.cards[target.object_id].counters['+1/+1'], 'Current power 3 adds three counters')
        self.replay(session)

    def test_zero_scalar_counter_quantity_commits_price_and_places_no_counters(self):
        session = self.session(1070302); engine = session.engine
        spell = self.add(engine, "Soul's Might", ref='ZERO-MIGHT')
        target = self.add(engine, 'Generic Payment Commander', ref='ZERO-TARGET', zone='battlefield')
        target.annotations['continuous_power'] = 0
        action = self.ready(session, spell, {'G': 1, 'C': 4})
        self.checkpoint(session)
        result = session.act('pilot:A', {'action_id': action['id'], 'targets': [target.ref], 'pay': 'auto'})
        self.assertTrue(result.ok, result.summary); self.resolve(session)
        self.assertFalse(session.state.cards[target.object_id].counters)
        self.assertEqual(0, session.state.players['A'].mana_pool['G']); self.replay(session)
