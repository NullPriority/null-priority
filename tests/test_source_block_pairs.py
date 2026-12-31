from __future__ import annotations
import scenario_protocol_fixture as scenario
from quorune.rules.capabilities import read_capability_registry_document

"""CR 509.1b/400.7: one blocker is restricted against one source incarnation."""

from copy import deepcopy
from dataclasses import replace
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from common import ROOT, packet_without_decision_capability
from inherited_composition_fixture import InheritedNativeFixture
from quorune.preflight import card_semantic_status
from runtime_assertion_support import assert_rejected_action_preserves_state_hash as reject_unchanged
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from scripts.build_test_database import build_fixture_database
import test_provoke_rules as controls
from native_database_fixture import native_database_teardown, finish_bound_native_database

NAMES = ('Duct Crawler', "Kozilek's Pathfinder", 'Screeching Griffin', 'Spin Engine')
CAPABILITY = 'combat.declaration.source_block_pair'


class SourceBlockPairTests(unittest.TestCase):
    register_fixture_cards_on_add = True
    session = controls.ProvokeTests.session
    add = controls.ProvokeTests.add
    prepare = controls.ProvokeTests.prepare
    checkpoint = controls.ProvokeTests.checkpoint
    resolve = controls.ProvokeTests.resolve
    replay = controls.ProvokeTests.replay
    binding = controls.ProvokeTests.binding
    private_replay = controls.ProvokeTests.private_replay
    priority = controls.ProvokeTests.priority
    advance = controls.ProvokeTests.advance
    attack = controls.ProvokeTests.attack
    blockers = controls.ProvokeTests.blockers
    block = controls.ProvokeTests.block

    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        path = Path(cls.temp.name)/'source-block-pairs.sqlite3'
        build_fixture_database([ROOT/'tests/fixtures/bound-effect-program-cards.json',
            ROOT/'tests/fixtures/source-specific-blocking-cards.json'], path)
        finish_bound_native_database(cls, path, deck_name='Source-specific blockers')

    tearDownClass = native_database_teardown(temporary_attribute='temp')

    def legal(self, session, seat='A'):
        return session.packet('pilot:'+seat, full=True)['decision']['ctx']['legal']['actions']

    def cast(self, session, seat, card, payment, targets=()):
        self.priority(session, seat)
        actions = [r for r in self.legal(session, seat) if r['id'] == 'cast:'+card.ref]
        self.assertEqual(1, len(actions), card.printed_name)
        result = session.act('pilot:'+seat, {'action_id': actions[0]['id'], 'pay': 'manual',
            'payment': payment, 'targets': list(targets)})
        self.assertTrue(result.ok, result.summary)

    def activate(self, session, source, target, payment, *, valid=True):
        self.priority(session, 'A')
        actions = [r for r in self.legal(session) if r['id'].startswith('activate:'+source.ref+':')]
        self.assertEqual(1, len(actions), source.printed_name)
        self.assertIn(target.ref, actions[0]['target_schema']['legal_refs'])
        command = {'action_id': actions[0]['id'], 'targets': [target.ref], 'pay': 'manual', 'payment': payment}
        before = authoritative_state_hash(session.state)
        self.assertFalse(session.act('pilot:D', command).ok)
        self.assertEqual(before, authoritative_state_hash(session.state))
        result = session.act('pilot:A', command)
        self.assertEqual(valid, result.ok, result.summary)
        if not valid:self.assertEqual(before, authoritative_state_hash(session.state))

    def scene(self, name, seed, *, zone='battlefield'):
        session = self.session(seed)
        source = self.add(session.engine, name, zone=zone)
        source.acquired_control_turn_count = -1
        chosen = self.add(session.engine, 'Generic Pair Blocker', seat='B')
        unchosen = self.add(session.engine, 'Generic Pair Other Blocker', seat='B')
        other = self.add(session.engine, 'Generic Pair Other Attacker')
        other.acquired_control_turn_count = -1
        return session, source, chosen, unchosen, other

    def top(self, session, remaining=1):
        for _ in range(24):
            if len(session.state.stack) <= remaining:return
            self.assertEqual('priority', session.state.pending_decision.kind)
            result = session.act(session.pending_principals()[0], {'action_id': 'pass'})
            self.assertTrue(result.ok, result.summary)
        self.fail('Top response did not resolve')

    def pairs(self, session):
        from quorune.source_block_pair_model import ResolvedSourceBlockPair
        return [r for r in session.state.continuous_effects if isinstance(r, ResolvedSourceBlockPair)]

    def test_complete_originals_bind_the_source_specific_pair_program(self):
        for i, name in enumerate(NAMES):
            session = self.session(756010+i)
            source = self.add(session.engine, name)
            ir = compile_oracle_card(self.db.lookup(name), capability_registry=self.registry, capability_profile='commander_review')
            self.assertEqual('exact', ir.status, ir.material_residuals)
            self.assertTrue(self.binding(session, source)['strict_capability_ready'])
            programs = [p for p in session.engine.semantics.programs_for_oracle(source.oracle_id) if CAPABILITY in p.capability_dependencies]
            self.assertEqual(1, len(programs))
            self.assertEqual({'schema_version': 1, 'kind': 'source_block_pair'}, programs[0].effects[0]['restriction'])

    def test_required_pair_only_scores_the_selected_blocker_against_its_source(self):
        from quorune.source_block_pair_model import SourceBlockPairSpec, ResolvedSourceBlockPair

        for i, (name, generic) in enumerate((
            ("Trumpeting Armodon", 1), ("Tangle Angler", 0), ("Matsu-Tribe Decoy", 2),
            ("Burning-Tree Bloodscale", 2), ("Rampant Elephant", 0),
        )):
            with self.subTest(name=name):
                game, source, chosen, free, other = self.scene(name, 756210+i)
                self.assertTrue(self.binding(game, source)["strict_capability_ready"])
                payment = {"G": 1, **({"C": generic} if generic else {})}
                scenario.prepare_checkpoint(self, game, mana=payment)
                self.activate(game, source, chosen, payment)
                self.assertIsNone(self.resolve(game))
                pair, = self.pairs(game)
                self.assertTrue(pair.required)
                self.assertEqual(pair, ResolvedSourceBlockPair.from_dict(pair.to_dict()))
                with self.assertRaises(ValueError):
                    SourceBlockPairSpec.from_dict({"kind": "source_block_pair", "schema_version": 2, "required": 1})
                game = self.replay(game, load=True)
                self.attack(game, {source.ref: "B", other.ref: "B"})
                self.blockers(game)
                self.block(game, {}, valid=False)
                self.block(game, {chosen.ref: [other.ref], free.ref: [source.ref]}, valid=False)
                self.block(game, {chosen.ref: [source.ref], free.ref: [other.ref]})
                self.replay(game, load=True)

    def test_required_pair_cannot_override_a_prohibition_or_follow_a_blinked_blocker(self):
        for blink in (False, True):
            with self.subTest(blink=blink):
                game, source, chosen, free, other = self.scene("Burning-Tree Bloodscale", 756221+blink)
                if blink:
                    answer = self.add(game.engine, "Cloudshift", seat="B", zone="hand")
                    game.state.players["B"].mana_pool["W"] = 1
                scenario.prepare_checkpoint(self, game, mana={"G": 1, "C": 4, "R": 1})
                for color in (("G",) if blink else ("G", "R")):
                    self.priority(game, "A")
                    ability = next(a for a in game.engine._activated_abilities(source) if a.mana[color])
                    command = {"action_id": "activate:" + source.ref + ":" + ability.ability_id,
                               "pay": "manual", "payment": {color: 1, "C": 2}, "targets": [chosen.ref]}
                    result = scenario.accepted_action(self, game.act, "pilot:A", command)
                    self.assertIsNone(self.resolve(game))
                if blink:
                    self.cast(game, "B", answer, {"W": 1}, [chosen.ref])
                    self.assertIsNone(self.resolve(game))
                game = self.replay(game, load=True)
                self.attack(game, {source.ref: "B", other.ref: "B"})
                self.blockers(game)
                self.block(game, {chosen.ref: [other.ref]})
                self.replay(game, load=True)

    def test_must_be_blocked_accepts_any_one_blocker_and_preserves_the_other_effect(self):
        for index, (name, price, bonus) in enumerate((
            ("Compelled Duel", {"G": 1, "C": 1}, 3), ("Emergent Growth", {"G": 1, "C": 3}, 5),
            ("Deadly Allure", {"B": 1}, 0), ("Irresistible Prey", {"G": 1}, 0),
            ("Satyr Piper", {"G": 1, "C": 3}, 0), ("Loathsome Catoblepas", {"G": 1, "C": 2}, 0),
        )):
            with self.subTest(name=name):
                spell = index < 4
                game, source, chosen, free, other = self.scene(name, 756230+index, zone="hand" if spell else "battlefield")
                self.assertTrue(self.binding(game, source)["strict_capability_ready"])
                subject = source if name == "Loathsome Catoblepas" else other
                scenario.prepare_checkpoint(self, game, mana=price)
                base = game.engine._numeric_stat(subject.object_id, "power")
                hand = len(game.state.players["A"].zones["hand"])
                if spell:
                    self.cast(game, "A", source, price, [subject.ref])
                elif subject == source:
                    action = next(a for a in self.legal(game) if a["id"].startswith("activate:" + source.ref + ":"))
                    paid = game.act("pilot:A", {"action_id": action["id"], "pay": "manual", "payment": price})
                    self.assertTrue(paid.ok, paid.summary)
                else:
                    self.activate(game, source, other, price)
                self.assertIsNone(self.resolve(game))
                self.assertEqual(hand - int(spell) + int(name == "Irresistible Prey"),
                                 len(game.state.players["A"].zones["hand"]))
                self.assertEqual(base + bonus, game.engine._numeric_stat(subject.object_id, "power"))
                if name == "Deadly Allure":
                    self.assertIn("deathtouch", game.engine._combat_keywords(game.state.cards[subject.object_id]))
                game = self.replay(game, load=True)
                self.attack(game, {subject.ref: "B"})
                self.blockers(game)
                self.block(game, {}, valid=False)
                self.block(game, {free.ref: [subject.ref]})
                self.replay(game, load=True)

    def test_required_blocker_can_choose_which_attacker_to_block(self):
        for index, (name, price) in enumerate((
            ("Culling Mark", {"G": 1, "C": 2}), ("Nacatl Hunt-Pride", {"G": 1}), ("Courtly Provocateur", {}),
        )):
            with self.subTest(name=name):
                game, source, chosen, free, other = self.scene(
                    name, 756250+index, zone="hand" if not index else "battlefield",
                )
                attacker = self.add(game.engine, "Generic Bound Body")
                attacker.acquired_control_turn_count = -1
                self.assertTrue(self.binding(game, source)["strict_capability_ready"])
                scenario.prepare_checkpoint(self, game, mana=price)
                if not index:
                    self.cast(game, "A", source, price, [chosen.ref])
                else:
                    ability = next(a for a in game.engine._activated_abilities(source)
                                   if a.effect_text.casefold() == "target creature blocks this turn if able.")
                    command = {"action_id": "activate:" + source.ref + ":" + ability.ability_id,
                               "targets": [chosen.ref], "pay": "auto"}
                    paid = scenario.accepted_action(self, game.act, "pilot:A", command)
                    self.assertTrue(game.state.cards[source.object_id].tapped)
                self.assertIsNone(self.resolve(game))
                game = self.replay(game, load=True)
                self.attack(game, {attacker.ref: "B", other.ref: "B"})
                self.blockers(game)
                self.block(game, {free.ref: [other.ref]}, valid=False)
                self.block(game, {chosen.ref: [other.ref if index else attacker.ref]})
                self.replay(game, load=True)

    def test_all_four_actual_casts_and_pairs_restrict_only_the_selected_match(self):
        cases = ((NAMES[0], {'R': 1}, {'R': 1, 'C': 1}),
            (NAMES[1], {'C': 6}, {'C': 1}), (NAMES[2], {'W': 1, 'C': 3}, {'R': 1}),
            (NAMES[3], {'C': 3}, {'R': 1}))
        for i, (name, cast_price, activation_price) in enumerate(cases):
            session, source, chosen, unchosen, other = self.scene(name, 756020+i, zone='hand')
            haste = self.add(session.engine, 'Expedite', zone='hand')
            private = self.add(session.engine, 'Generic Bound Growth', seat='C', zone='hand', ref='pair-private-C')
            mana = {c: cast_price.get(c, 0)+activation_price.get(c, 0)+int(c == 'R') for c in 'WUBRGC'}
            scenario.prepare_checkpoint(self, session, mana=mana)
            self.cast(session, 'A', source, cast_price)
            self.assertIsNone(self.resolve(session))
            self.assertEqual('battlefield', session.state.cards[source.object_id].zone)
            record = self.db.lookup(name)
            self.assertEqual((int(record.power), int(record.toughness)),
                (session.engine._numeric_stat(source.object_id, 'power'), session.engine._numeric_stat(source.object_id, 'toughness')))
            hand = set(session.state.players['A'].zones['hand'])
            self.cast(session, 'A', haste, {'R': 1}, [source.ref])
            self.assertIsNone(self.resolve(session))
            drawn = set(session.state.players['A'].zones['hand'])-hand
            self.assertEqual(1, len(drawn))
            for oid in drawn:
                for viewer in 'BCD':self.assertNotIn(session.state.cards[oid].ref, json.dumps(session.packet('pilot:'+viewer, full=True)))
            self.activate(session, source, chosen, activation_price)
            self.assertFalse(any(session.state.players['A'].mana_pool.values()))
            if i == 0:session = self.replay(session, load=True)
            self.assertIsNone(self.resolve(session))
            self.assertEqual(1, len(self.pairs(session)))
            self.attack(session, {source.ref: 'B', other.ref: 'B'})
            self.blockers(session)
            self.block(session, {chosen.ref: [source.ref]}, valid=False)
            self.assertTrue(session.engine._can_block(session.state.cards[source.object_id], session.state.cards[unchosen.object_id])[0])
            self.block(session, {chosen.ref: [other.ref]})
            self.advance(session, lambda s: s.state.phase == 'postcombat_main')
            self.assertEqual(40-int(record.power), session.state.players['B'].life)
            self.assertEqual(('battlefield', 2, 2), (session.state.cards[source.object_id].zone,
                session.state.cards[chosen.object_id].marked_damage, session.state.cards[other.object_id].marked_damage))
            for viewer in 'ABD':self.assertNotIn(private.ref, json.dumps(session.packet('pilot:'+viewer, full=True)))
            self.assertIn(private.ref, json.dumps(session.packet('pilot:C', full=True)))
            if i == 0:self.replay(session, load=True)

    def test_pathfinder_requires_colorless_and_self_targeting_remains_legal(self):
        session, source, chosen, unchosen, other = self.scene(NAMES[1], 756030)
        scenario.prepare_checkpoint(self, session, mana={'R': 1, 'C': 1})
        self.activate(session, source, source, {'R': 1}, valid=False)
        self.activate(session, source, source, {'C': 1})
        session = self.replay(session, load=True)
        self.assertIsNone(self.resolve(session))
        self.assertEqual((0, 1), (session.state.players['A'].mana_pool['C'], session.state.players['A'].mana_pool['R']))
        pairs = self.pairs(session)
        self.assertEqual(1, len(pairs))
        self.assertEqual(pairs[0].attacker, pairs[0].blocker)
        self.assertTrue(session.engine._can_block(session.state.cards[source.object_id], session.state.cards[chosen.object_id])[0])
        self.replay(session)

    def test_source_blink_before_or_after_resolution_does_not_follow_the_returned_source(self):
        for i, before in enumerate((True, False)):
            session, source, chosen, unchosen, other = self.scene(NAMES[0], 756040+i)
            blink = self.add(session.engine, 'Cloudshift', zone='hand')
            haste = self.add(session.engine, 'Expedite', zone='hand')
            scenario.prepare_checkpoint(self, session, mana={'R': 2, 'C': 1, 'W': 1})
            old = source.logical_object_id
            self.activate(session, source, chosen, {'R': 1, 'C': 1})
            if not before:self.assertIsNone(self.resolve(session))
            self.cast(session, 'A', blink, {'W': 1}, [source.ref])
            if before:self.top(session)
            else:self.assertIsNone(self.resolve(session))
            self.assertNotEqual(old, session.state.cards[source.object_id].logical_object_id)
            session = self.replay(session, load=True)
            self.assertIsNone(self.resolve(session))
            pairs = self.pairs(session)
            self.assertEqual(1, len(pairs))
            self.assertEqual(old, pairs[0].attacker.logical_object_id)
            self.cast(session, 'A', haste, {'R': 1}, [source.ref])
            self.assertIsNone(self.resolve(session))
            self.attack(session, {source.ref: 'B'})
            self.blockers(session)
            self.block(session, {chosen.ref: [source.ref]})
            self.advance(session, lambda s: s.state.phase == 'postcombat_main')
            self.assertEqual(('graveyard', 40), (session.state.cards[source.object_id].zone, session.state.players['B'].life))
            self.replay(session)

    def test_selected_blocker_blink_before_or_after_resolution_never_restricts_the_new_blocker(self):
        for i, before in enumerate((True, False)):
            session, source, chosen, unchosen, other = self.scene(NAMES[0], 756050+i)
            blink = self.add(session.engine, 'Cloudshift', seat='B', zone='hand')
            session.state.players['B'].mana_pool['W'] = 1
            scenario.prepare_checkpoint(self, session, mana={'R': 1, 'C': 1})
            old = chosen.logical_object_id
            self.activate(session, source, chosen, {'R': 1, 'C': 1})
            if not before:self.assertIsNone(self.resolve(session))
            self.cast(session, 'B', blink, {'W': 1}, [chosen.ref])
            session = self.replay(session, load=True)
            self.assertIsNone(self.resolve(session))
            self.assertNotEqual(old, session.state.cards[chosen.object_id].logical_object_id)
            self.assertEqual(0 if before else 1, len(self.pairs(session)))
            self.attack(session, {source.ref: 'B'})
            self.blockers(session)
            self.block(session, {chosen.ref: [source.ref]})
            self.advance(session, lambda s: s.state.phase == 'postcombat_main')
            self.assertEqual(('graveyard', 40), (session.state.cards[source.object_id].zone, session.state.players['B'].life))
            self.replay(session)

    def test_pair_survives_ability_loss_and_blocker_control_changes_then_expires(self):
        session, source, chosen, unchosen, other = self.scene(NAMES[0], 756060)
        humble = self.add(session.engine, 'Humble', zone='hand')
        steal_a = self.add(session.engine, 'Word of Seizing', zone='hand', ref='pair-steal-A')
        steal_b = self.add(session.engine, 'Word of Seizing', seat='B', zone='hand', ref='pair-steal-B')
        private = self.add(session.engine, 'Generic Bound Growth', seat='C', zone='hand', ref='pair-control-private-C')
        session.state.players['B'].mana_pool.update({'R': 2, 'C': 3})
        scenario.prepare_checkpoint(self, session, mana={'R': 3, 'C': 5, 'W': 1})
        old = chosen.logical_object_id
        self.activate(session, source, chosen, {'R': 1, 'C': 1})
        self.assertIsNone(self.resolve(session))
        self.cast(session, 'A', humble, {'W': 1, 'C': 1}, [source.ref])
        self.assertIsNone(self.resolve(session))
        self.cast(session, 'A', steal_a, {'R': 2, 'C': 3}, [chosen.ref])
        self.assertIsNone(self.resolve(session))
        self.assertEqual('A', session.state.cards[chosen.object_id].controller)
        session = self.replay(session, load=True)
        self.cast(session, 'B', steal_b, {'R': 2, 'C': 3}, [chosen.ref])
        self.assertIsNone(self.resolve(session))
        self.assertEqual(('B', old), (session.state.cards[chosen.object_id].controller, session.state.cards[chosen.object_id].logical_object_id))
        self.attack(session, {source.ref: 'B', other.ref: 'B'})
        self.blockers(session)
        self.block(session, {chosen.ref: [source.ref]}, valid=False)
        self.block(session, {chosen.ref: [other.ref]})
        self.advance(session, lambda s: s.state.phase == 'postcombat_main')
        self.assertEqual(40, session.state.players['B'].life)
        turn = session.state.turn_sequence
        self.advance(session, lambda s: s.state.turn_sequence > turn)
        self.assertEqual(0, len(self.pairs(session)))
        self.assertTrue(session.engine._can_block(session.state.cards[source.object_id], session.state.cards[chosen.object_id])[0])
        self.assertEqual(1, session.engine._numeric_stat(source.object_id, 'power'))
        self.private_replay(session, private)

    def test_pair_created_after_blocks_does_not_remove_the_existing_block(self):
        session, source, chosen, unchosen, other = self.scene(NAMES[3], 756070)
        land = self.add(session.engine, 'Mountain')
        scenario.prepare_checkpoint(self, session)
        self.attack(session, {source.ref: 'B'})
        self.blockers(session)
        self.block(session, {chosen.ref: [source.ref]})
        self.priority(session, 'A')
        mana = [r for r in self.legal(session) if r['id'].startswith('activate:'+land.ref+':')]
        self.assertEqual(1, len(mana))
        result = scenario.accepted_action(self, session.act, 'pilot:A', {'action_id': mana[0]['id'], 'pay': 'auto'})
        self.assertEqual(1, session.state.players['A'].mana_pool['R'])
        self.assertTrue(session.state.cards[land.object_id].tapped)
        self.activate(session, source, chosen, {'R': 1})
        session = self.replay(session, load=True)
        self.assertIsNone(self.resolve(session))
        self.advance(session, lambda s: s.state.phase == 'postcombat_main')
        self.assertEqual(('graveyard', 40), (session.state.cards[source.object_id].zone, session.state.players['B'].life))
        self.assertEqual(3, session.state.cards[chosen.object_id].marked_damage)
        self.replay(session)

    def test_pair_descriptor_and_journal_have_closed_immutable_schemas(self):
        from quorune.continuous_effect_model import ContinuousObjectIdentity
        from quorune.source_block_pair_model import SourceBlockPairSpec, ResolvedSourceBlockPair
        spec = SourceBlockPairSpec()
        self.assertEqual(spec, SourceBlockPairSpec.from_dict(spec.to_dict()))
        for change in ({'schema_version': True}, {'schema_version': 2}, {'kind': 'global_cant_block'}, {'attacker': 'client-picked'}):
            with self.assertRaises(ValueError):SourceBlockPairSpec.from_dict({**spec.to_dict(), **change})
        attacker = ContinuousObjectIdentity('source', 'source@0')
        blocker = ContinuousObjectIdentity('blocker', 'blocker@0')
        rule = ResolvedSourceBlockPair('pair', 'source', 1, attacker, blocker)
        self.assertEqual(rule, ResolvedSourceBlockPair.from_dict(rule.to_dict()))
        for change in ({'schema_version': True}, {'duration': 'permanent'}, {'timestamp': True}, {'source_id': 'other'}, {'extra': 1}):
            with self.assertRaises(ValueError):ResolvedSourceBlockPair.from_dict({**rule.to_dict(), **change})
        from quorune.compiler.source_block_pairs import source_block_pair_template
        text = "Target creature can't block this creature this turn."
        self.assertIsNone(source_block_pair_template(text, allow_source=False))
        for text in ("Target creature can't block another creature this turn.",
                "Target creature can't block this creature until your next turn.",
                "Up to two target creatures can't block this creature this turn."):
            self.assertIsNone(source_block_pair_template(text, allow_source=True))

    def test_missing_runtime_source_rejects_before_any_mutation(self):
        from quorune.errors import GameRuleError
        from quorune.rules.source_block_pairs import apply_source_block_pair
        session, source, chosen, unchosen, other = self.scene(NAMES[0], 756080)
        self.prepare(session)
        before = authoritative_state_hash(session.state)
        with self.assertRaises(GameRuleError):
            apply_source_block_pair(session.engine, {'op': 'grant_declaration_restriction_until_end_of_turn',
                'card': chosen.ref, 'restriction': {'schema_version': 1, 'kind': 'source_block_pair'}}, actor='A', reason='Missing source control')
        self.assertEqual(before, authoritative_state_hash(session.state))

    def test_runtime_minimum_cannot_be_stripped_and_malformed_pairs_reject(self):
        for i, name in enumerate(NAMES):
            session = self.session(756090+i)
            source = self.add(session.engine, name)
            programs = [p for p in session.engine.semantics.programs_for_oracle(source.oracle_id) if CAPABILITY in p.capability_dependencies]
            self.assertEqual(1, len(programs))
            program = programs[0]
            deps = tuple(c for c in program.capability_dependencies if c != CAPABILITY)
            stripped = replace(program, capability_dependencies=deps,
                capability_closure=self.registry.closure(deps, profile='commander_review').to_dict() if deps else None)
            bound = bind_semantic_program_runtime(stripped, capability_registry=self.registry, profile='commander_review')
            self.assertFalse(bound['strict'])
            self.assertIn('capability:undeclared_runtime_dependency:'+CAPABILITY, bound['blockers'])
            effect = deepcopy(program.effects[0])
            effect['restriction']['schema_version'] = True
            bound = bind_semantic_program_runtime(replace(program, effects=(effect,)), capability_registry=self.registry, profile='commander_review')
            self.assertFalse(bound['strict'])
            self.assertTrue(any(b.startswith('runtime_source_block_pair:invalid:') for b in bound['blockers']), bound['blockers'])

    def test_canonically_verified_pair_owner_withdrawal_leaves_all_originals_residual(self):
        from capability_evidence_support import build_verified_capability_registry
        raw = read_capability_registry_document(ROOT/'quorune/rules/capability-registry.json')
        next(r for r in raw['capabilities'] if r['id'] == CAPABILITY).update(status='blocked', blockers=['withdrawn source-pair authority'])
        registry = build_verified_capability_registry(raw)
        for name in NAMES:
            ir = compile_oracle_card(self.db.lookup(name), capability_registry=registry, capability_profile='commander_review')
            self.assertNotEqual('exact', ir.status)
            blockers = [b for r in ir.material_residuals for b in r.blockers]
            self.assertTrue(any('status:'+CAPABILITY+':blocked' in b for b in blockers), blockers)
            self.assertFalse(any('evidence_index:unverified' in b for b in blockers))

    def test_fresh_producer_commit_and_logical_incarnation_omissions_are_killed(self):
        cases = (('quorune.compiler.temporary_declaration_templates.source_block_pair_template', None,
                    'test_complete_originals_bind_the_source_specific_pair_program'),
                 ('quorune.rules.source_block_pairs.commit_continuous_effect', None,
                    'test_all_four_actual_casts_and_pairs_restrict_only_the_selected_match'))
        for owner, value, method in cases:
            with patch(owner, return_value=value):
                with self.assertRaises(AssertionError):getattr(type(self)(method), method)()
        method = 'test_source_blink_before_or_after_resolution_does_not_follow_the_returned_source'
        with patch('quorune.rules.source_block_pairs.pair_identity_matches', side_effect=lambda identity,card: identity.object_id == card.object_id):
            with self.assertRaises(AssertionError):getattr(type(self)(method), method)()


_LANDFALL_PAIR_FIXTURE = {
    "schema_version": 1,
    "source": "pinned Oracle 0ec26cce4105ca96083453d98cfa50974b149de096aeb276f4844394bfd9a813",
    "cards": [{
        "oracle_id": "661a99ef-8d5b-4aac-98f6-52b17a8ecf52",
        "name": "Turntimber Basilisk", "mana_cost": "{1}{G}{G}", "cmc": 3.0, "type_line": "Creature — Basilisk",
        "oracle_text": (
            "Deathtouch (Any amount of damage this deals to a creature is enough to destroy "
            "it.)\nLandfall — Whenever a land you control enters, you may have target creature block this "
            "creature this turn if able."
        ),
        "power": "2", "toughness": "1", "loyalty": None, "defense": None,
        "layout": "normal", "released_at": "2019-11-07", "faces": [],
        "colors": ["G"], "color_identity": ["G"], "keywords": ["Deathtouch", "Landfall"], "produced_mana": [],
        "legalities": {
            "alchemy": "not_legal", "brawl": "not_legal", "commander": "legal",
            "competitivebrawl": "not_legal", "duel": "legal", "future": "not_legal",
            "gladiator": "not_legal", "historic": "not_legal", "legacy": "legal",
            "modern": "legal", "oathbreaker": "legal", "oldschool": "not_legal",
            "pauper": "not_legal", "paupercommander": "not_legal", "penny": "legal",
            "pioneer": "not_legal", "predh": "legal", "premodern": "not_legal",
            "standard": "not_legal", "standardbrawl": "not_legal", "timeless": "not_legal",
            "tlr": "legal", "vintage": "legal",
        },
    }],
    "rulings": [
        {
            "oracle_id": "661a99ef-8d5b-4aac-98f6-52b17a8ecf52",
            "published_at": "2009-10-01", "source": "wotc",
            "comment": (
                "Deciding to have the targeted creature block doesn't force you to attack with Turntimber "
                "Basilisk that turn. If Turntimber Basilisk doesn't attack, the targeted creature is free to "
                "block whichever creature its controller chooses, or block no creatures at all."
            ),
        },
        {
            "oracle_id": "661a99ef-8d5b-4aac-98f6-52b17a8ecf52",
            "published_at": "2009-10-01", "source": "wotc",
            "comment": (
                "If Turntimber Basilisk's landfall ability triggers multiple times during the same turn, you "
                "can have multiple creatures block it that turn if able."
            ),
        },
        {
            "oracle_id": "661a99ef-8d5b-4aac-98f6-52b17a8ecf52",
            "published_at": "2009-10-01", "source": "wotc",
            "comment": (
                "If you choose to have the targeted creature block but that creature isn't able to block "
                "Turntimber Basilisk (for example, because the targeted creature can block only creatures "
                "with flying), the requirement to block does nothing. The targeted creature is free to block "
                "whichever creature its controller chooses, or block no creatures at all."
            ),
        },
        {
            "oracle_id": "661a99ef-8d5b-4aac-98f6-52b17a8ecf52",
            "published_at": "2009-10-01", "source": "wotc",
            "comment": (
                "Tapped creatures, creatures that can't block as the result of an effect, creatures with "
                "unpaid costs to block (such as those from War Cadence), and creatures that aren't "
                "controlled by the defending player are exempt from effects that would require them to "
                "block. Such creatures can be targeted by Turntimber Basilisk's landfall ability, but the "
                "requirement to block does nothing."
            ),
        },
        {
            "oracle_id": "661a99ef-8d5b-4aac-98f6-52b17a8ecf52",
            "published_at": "2009-10-01", "source": "wotc",
            "comment": (
                "You decide whether to have the targeted creature block Turntimber Basilisk this turn if "
                "able at the time the landfall ability resolves, not at the time Turntimber Basilisk attacks."
            ),
        },
        {
            "oracle_id": "661a99ef-8d5b-4aac-98f6-52b17a8ecf52",
            "published_at": "2024-11-08", "source": "wotc",
            "comment": (
                "A landfall ability doesn't trigger if a permanent already on the battlefield becomes a land."
            ),
        },
        {
            "oracle_id": "661a99ef-8d5b-4aac-98f6-52b17a8ecf52",
            "published_at": "2024-11-08", "source": "wotc",
            "comment": (
                "A landfall ability triggers whenever a land you control enters for any reason. It triggers "
                "whenever you play a land, as well as whenever a spell or ability puts a land onto the "
                "battlefield under your control."
            ),
        },
        {
            "oracle_id": "661a99ef-8d5b-4aac-98f6-52b17a8ecf52",
            "published_at": "2024-11-08", "source": "wotc",
            "comment": (
                "Whenever a land you control enters, each landfall ability of the permanents you control "
                "will trigger. You can put them \u00a0\u00a0on the stack in any order. The last ability you put on the "
                "stack will be the first one to resolve (As a result, you can have those abilities resolve "
                "in the order of your choosing.)."
            ),
        },
    ],
}


class LandfallSourceBlockPairTests(InheritedNativeFixture, unittest.TestCase):
    scene = SourceBlockPairTests.scene
    pairs = SourceBlockPairTests.pairs
    attack = SourceBlockPairTests.attack
    blockers = SourceBlockPairTests.blockers
    block = SourceBlockPairTests.block
    advance = InheritedNativeFixture.until

    @classmethod
    def setUpClass(cls):
        from fixture_db_support import write_fixture_card_subset

        cls.temporary = tempfile.TemporaryDirectory()
        root = Path(cls.temporary.name)
        fixtures = ROOT / "tests/fixtures"
        shared = json.loads((fixtures / "shared-card-records.json").read_bytes())["cards"]
        support = [shared[n] for n in (
            "Plains", "Rampant Growth", "Icy Manipulator", "Pacifism", "Song of the Dryads", "Wind Drake",
        )]
        support.append({
            **shared["Pacifism"], "name": "Block Cost Rule", "oracle_id": "fixture:landfall-block-cost",
            "type_line": "Enchantment", "keywords": [],
            "oracle_text": "Creatures can't block unless their controller pays {1} for each of those creatures.",
        })
        flyer = write_fixture_card_subset(fixtures, root, "activated-source-damage-pairs.json", ["Stormcloud Djinn"])
        extra = root / "landfall-blocking.json"
        extra.write_text(json.dumps({
            **_LANDFALL_PAIR_FIXTURE, "cards": [*_LANDFALL_PAIR_FIXTURE["cards"], *support],
        }), encoding="utf-8")
        path = root / "landfall-blocking.sqlite3"
        build_fixture_database([fixtures / "bound-effect-program-cards.json",
                                fixtures / "source-specific-blocking-cards.json", extra, flyer], path)
        finish_bound_native_database(cls, path, deck_name="Optional landfall blocking")

    def test_landfall_keeps_a_mandatory_creature_target_and_one_optional_required_pair(self):
        from types import SimpleNamespace
        from quorune.compiler.source_block_defender import source_block_defender_result

        game = self.session(756300)
        source = self.add(game.engine, "Turntimber Basilisk")
        card = self.db.by_oracle_id(source.oracle_id)
        self.assertEqual("661a99ef-8d5b-4aac-98f6-52b17a8ecf52", card.oracle_id)
        options = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        ir = compile_oracle_card(card, **options)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        self.assertFalse(ir.material_residuals)
        node, = (node for node in ir.faces[0].nodes if node.event == "land.enter")
        self.assertEqual(node.text, card.oracle_text[node.span.start:node.span.end])
        self.assertEqual({"field": "controller", "op": "eq", "value": "$source.controller"}, node.event_condition)
        self.assertEqual((1, ["creature"]), (node.target_schema["count"], node.target_schema["types_any"]))
        wrapper, = node.effects
        self.assertEqual(("offer_optional_effect", "$controller"), (wrapper["op"], wrapper["player"]))
        child, = wrapper["effects"]
        self.assertEqual({"op": "grant_declaration_restriction_until_end_of_turn", "card": "$target.0",
                          "restriction": {"kind": "source_block_pair", "schema_version": 2, "required": True}}, child)
        self.assert_closed(game, source)
        status = card_semantic_status(card, game.engine.semantics, db=self.db, **options)
        self.assertEqual("fully_playable", status["status"], status["unresolved"])
        program, = (p for p in game.engine.semantics.programs_for_oracle(card.oracle_id) if p.event == "land.enter")
        self.assertIn("effect.choice.optional_fixed", program.capability_dependencies)
        self.assertIn(CAPABILITY, program.capability_dependencies)
        deps = tuple(dep for dep in program.capability_dependencies if dep != CAPABILITY)
        changed = replace(program, capability_dependencies=deps,
                          capability_closure=self.registry.closure(deps, profile="commander_review").to_dict())
        denied = bind_semantic_program_runtime(changed, capability_registry=self.registry, profile="commander_review")
        self.assertFalse(denied["strict"])
        self.assertIn("capability:undeclared_runtime_dependency:" + CAPABILITY, denied["blockers"])
        for old, new in (("a land you control", "a land an opponent controls"),
                         ("block this creature", "block it"), ("block this creature", "block equipped creature"),
                         ("this turn if able", "next turn if able"), ("target creature", "up to one target creature")):
            changed = replace(card, oracle_text=card.oracle_text.replace(old, new))
            self.assertTrue(compile_oracle_card(changed, **options).material_residuals, new)
        pronoun = "you may have target creature block it this turn if able."
        for event, variant in (("permanent.enter.self", "source_enters"), ("creature.attacks", "equipped_attacks")):
            binding = SimpleNamespace(event=SimpleNamespace(value=event), variant=variant,
                                      active_zone="battlefield", body=pronoun)
            self.assertIsNone(source_block_defender_result(binding, pronoun))

    def play_land(self, game, land, seat="A"):
        self.priority(game, seat)
        actions = game.packet("pilot:" + seat, full=True)["decision"]["ctx"]["legal"]["actions"]
        offer, = (r for r in actions if r.get("card") == land.ref and r["action"] == "play_land")
        scenario.accepted_action(self, game.act, "pilot:" + seat, {"action_id": offer["id"]})
        self.assertEqual("battlefield", game.state.cards[land.object_id].zone)

    def decide(self, game, *, apply=True):
        pending = self.resolve(game)
        self.assertEqual(("semantic.choice", ["A"]), (pending.kind, pending.actors))
        command = {"action_id": "choose", "choice": "apply" if apply else "decline"}
        reject_unchanged(self, game, "pilot:B", command)
        scenario.accepted_action(self, game.act, "pilot:A", command)
        self.assertIsNone(self.resolve(game))

    def test_played_land_requires_the_announced_blocker_against_the_source_and_deathtouch_kills_it(self):
        game, source, chosen, free, other = self.scene("Turntimber Basilisk", 756301, zone="hand")
        land = self.add(game.engine, "Forest", zone="hand", ref="played-forest")
        haste = self.add(game.engine, "Expedite", zone="hand")
        hidden = self.add(game.engine, "Generic Bound Growth", seat="C", zone="hand", ref="private-growth")
        for i in range(4):
            self.add(game.engine, "Forest", ref=f"green-{i}")
        self.add(game.engine, "Mountain")
        self.add(game.engine, "Mountain", ref="spare-mountain")
        scenario.prepare_checkpoint(self, game, source)
        self.cast_for(game, "A", source)
        self.assertIsNone(self.resolve(game))
        self.cast_for(game, "A", haste, [source.ref])
        self.assertIsNone(self.resolve(game))
        self.play_land(game, land)
        self.assertEqual(("semantic.target", ["pilot:A"]), (game.state.pending_decision.kind, game.pending_principals()))
        for refs in ([], [land.ref], [chosen.ref, free.ref]):
            reject_unchanged(self, game, "pilot:A", {"action_id": "choose", "targets": refs})
        game = self.replay(game, load=True)
        self.target(game, "A", [chosen.ref])
        self.assertEqual([chosen.ref], game.state.stack[-1].targets)
        self.assertFalse(self.pairs(game))
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        self.assertFalse(self.pairs(game))
        for seat in "ABCD":
            packet = packet_without_decision_capability(game.packet("pilot:" + seat, full=True))
            self.assertEqual(seat == "C", hidden.ref in json.dumps(packet))
        game = self.replay(game, load=True)
        self.decide(game)
        pair, = self.pairs(game)
        self.assertTrue(pair.required)
        self.assertEqual((source.object_id, chosen.object_id), (pair.attacker.object_id, pair.blocker.object_id))
        self.attack(game, {source.ref: "B", other.ref: "B"})
        self.blockers(game)
        self.block(game, {}, valid=False)
        self.block(game, {chosen.ref: [other.ref], free.ref: [source.ref]}, valid=False)
        self.block(game, {chosen.ref: [source.ref]})
        self.advance(game, lambda s: s.state.phase == "postcombat_main")
        self.assertEqual(["graveyard", "graveyard", "battlefield"],
                         [game.state.cards[c.object_id].zone for c in (chosen, source, free)])
        self.replay(game, load=True)

    def test_spell_arrival_adds_a_second_required_blocker_without_erasing_the_first(self):
        game, source, first, second, _ = self.scene("Turntimber Basilisk", 756302)
        land = self.add(game.engine, "Forest", zone="hand", ref="played-forest")
        self.add(game.engine, "Forest", ref="starting-forest")
        growth = self.add(game.engine, "Rampant Growth", zone="hand")
        found = self.add(game.engine, "Plains", zone="library", ref="searched-plains")
        scenario.prepare_checkpoint(self, game, source, growth)
        self.play_land(game, land)
        self.target(game, "A", [first.ref])
        self.decide(game)
        self.cast_for(game, "A", growth)
        self.assertEqual("semantic.search", self.resolve(game).kind)
        scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "choose", "search_cards": [found.ref]})
        self.assertTrue(game.state.cards[found.object_id].tapped)
        self.target(game, "A", [second.ref])
        self.decide(game)
        self.assertEqual({first.object_id, second.object_id}, {r.blocker.object_id for r in self.pairs(game)})
        game = self.replay(game, load=True)
        self.attack(game, {source.ref: "B"})
        self.blockers(game)
        self.block(game, {first.ref: [source.ref]}, valid=False)
        self.block(game, {first.ref: [source.ref], second.ref: [source.ref]})
        self.replay(game, load=True)

    def test_decline_inability_and_not_attacking_leave_the_defender_free_and_expire(self):
        cases = ("decline", "stay home", "already tapped", "retap", "pacified", "flying only", "foreign", "cost")
        for i, case in enumerate(cases):
            with self.subTest(case=case):
                game, source, chosen, _, other = self.scene("Turntimber Basilisk", 756310 + i)
                land = self.add(game.engine, "Forest", zone="hand")
                if case == "already tapped":
                    chosen.tapped = True
                if case == "retap":
                    device = self.add(game.engine, "Icy Manipulator")
                if case == "pacified":
                    answer = self.add(game.engine, "Pacifism", zone="hand")
                    self.add(game.engine, "Plains")
                if case == "flying only":
                    chosen = self.add(game.engine, "Stormcloud Djinn", seat="B")
                    other = self.add(game.engine, "Wind Drake")
                    other.acquired_control_turn_count = -1
                if case == "foreign":
                    chosen = self.add(game.engine, "Grizzly Bears", seat="C")
                if case == "cost":
                    price = self.add(game.engine, "Block Cost Rule")
                    self.assert_closed(game, price)
                    self.add(game.engine, "Plains", seat="B")
                scenario.prepare_checkpoint(self, game, source)
                self.play_land(game, land)
                self.target(game, "A", [chosen.ref])
                self.decide(game, apply=case != "decline")
                self.assertEqual(0 if case == "decline" else 1, len(self.pairs(game)))
                if case == "retap":
                    self.priority(game, "A")
                    rows = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
                    ability, = (row for row in rows if row["id"].startswith(f"activate:{device.ref}:"))
                    scenario.accepted_action(self, game.act, "pilot:A",
                        {"action_id": ability["id"], "targets": [chosen.ref], "pay": "auto"})
                    self.assertIsNone(self.resolve(game))
                    self.assertTrue(game.state.cards[chosen.object_id].tapped)
                if case == "pacified":
                    self.cast_for(game, "A", answer, [chosen.ref])
                    self.assertIsNone(self.resolve(game))
                attacks = {other.ref: "B"}
                if case != "stay home":
                    attacks[source.ref] = "B"
                self.attack(game, attacks)
                self.blockers(game)
                if case in ("already tapped", "retap", "pacified", "foreign", "flying only"):
                    self.block(game, {chosen.ref: [source.ref]}, valid=False)
                free = case in ("stay home", "decline", "flying only")
                self.block(game, {chosen.ref: [other.ref]} if free else {})
                if case == "stay home":
                    turn = game.state.turn_sequence
                    self.advance(game, lambda current: current.state.turn_sequence > turn)
                    self.assertFalse(self.pairs(game))
                self.replay(game, load=True)

    def test_blink_cannot_transfer_the_requirement_to_the_returned_attacker_or_blocker(self):
        for i, role in enumerate(("target in response", "blocker", "source")):
            with self.subTest(role=role):
                game, source, chosen, _, other = self.scene("Turntimber Basilisk", 756330 + i)
                land = self.add(game.engine, "Forest", zone="hand")
                changed, seat = (source, "A") if role == "source" else (chosen, "B")
                original = changed.logical_object_id
                blink = self.add(game.engine, "Cloudshift", seat=seat, zone="hand")
                self.add(game.engine, "Plains", seat=seat)
                if role == "source":
                    haste = self.add(game.engine, "Expedite", zone="hand")
                    self.add(game.engine, "Mountain")
                scenario.prepare_checkpoint(self, game, source, blink)
                self.play_land(game, land)
                self.target(game, "A", [chosen.ref])
                if role != "target in response":
                    self.decide(game)
                self.cast_for(game, seat, blink, [changed.ref])
                self.assertIsNone(self.resolve(game))
                self.assertNotEqual(original, game.state.cards[changed.object_id].logical_object_id)
                if role == "target in response":
                    self.assertFalse(self.pairs(game))
                else:
                    pair, = self.pairs(game)
                    identity = pair.attacker if role == "source" else pair.blocker
                    self.assertEqual(original, identity.logical_object_id)
                if role == "source":
                    self.cast_for(game, "A", haste, [game.state.cards[source.object_id].ref])
                    self.assertIsNone(self.resolve(game))
                game = self.replay(game, load=True)
                self.attack(game, {source.ref: "B", other.ref: "B"})
                self.blockers(game)
                self.block(game, {chosen.ref: [other.ref]})
                self.replay(game, load=True)

    def test_an_opponents_land_and_an_existing_permanent_becoming_a_land_do_not_trigger(self):
        game, source, _, _, _ = self.scene("Turntimber Basilisk", 756340)
        land = self.add(game.engine, "Forest", seat="B", zone="hand")
        self.prepare(game, actor="B", active="B")
        game.state.current_turn = replace(game.state.current_turn, player="B")
        game.state.last_normal_turn_player = "B"
        self.checkpoint(game)
        self.play_land(game, land, seat="B")
        self.assertEqual(0, self.trigger_count(game, source))
        self.assertIsNone(self.resolve(game))
        self.replay(game, load=True)

        game, source, _, _, other = self.scene("Turntimber Basilisk", 756341)
        change = self.add(game.engine, "Song of the Dryads", zone="hand")
        for i in range(3):
            self.add(game.engine, "Forest", ref=f"forest-{i}")
        scenario.prepare_checkpoint(self, game, source, change)
        self.cast_for(game, "A", change, [other.ref])
        self.assertIsNone(self.resolve(game))
        self.assertIn("Land", game.engine._effective_card_data(game.state.cards[other.object_id])["type_line"])
        self.assertEqual(0, self.trigger_count(game, source))
        self.assertFalse(self.pairs(game))
        self.replay(game, load=True)

    def test_two_landfall_sources_are_ordered_then_targeted_and_resolve_in_reverse_order(self):
        game, source, first, second, _ = self.scene("Turntimber Basilisk", 756342)
        another = self.add(game.engine, "Turntimber Basilisk", ref="second-basilisk")
        land = self.add(game.engine, "Forest", zone="hand")
        scenario.prepare_checkpoint(self, game, source, another)
        self.play_land(game, land)
        decision = game.state.pending_decision
        self.assertEqual(("trigger.order", ["A"]), (decision.kind, decision.actors))
        refs = [row["id"] for row in reversed(decision.payload_by_actor["A"]["triggers"])]
        self.assertEqual(2, len(refs))
        command = {"action_id": "order", "triggers": refs}
        reject_unchanged(self, game, "pilot:B", command)
        scenario.accepted_action(self, game.act, "pilot:A", command)
        self.target(game, "A", [first.ref])
        self.target(game, "A", [second.ref])
        self.assertEqual(refs, [item.ref for item in game.state.stack])
        bottom, top = game.state.stack
        self.assertEqual({source.object_id, another.object_id}, {bottom.source_object_id, top.source_object_id})
        self.assertEqual({first.ref, second.ref}, {bottom.targets[0], top.targets[0]})
        game = self.replay(game, load=True)
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "choose", "choice": "apply"})
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        pair, = self.pairs(game)
        expected = first if top.targets == [first.ref] else second
        self.assertEqual((top.source_object_id, expected.object_id), (pair.attacker.object_id, pair.blocker.object_id))
        self.decide(game, apply=False)
        self.assertEqual([pair], self.pairs(game))
        self.replay(game, load=True)
