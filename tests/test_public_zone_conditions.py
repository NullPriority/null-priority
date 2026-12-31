from __future__ import annotations
import scenario_protocol_fixture as scenario
from quorune.rules.capabilities import read_capability_registry_document

import json
from dataclasses import replace
from types import SimpleNamespace
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from common import ROOT, resolve_pinned_card_db
from fixture_db_support import attach_fixture_db_deck
from inherited_composition_fixture import SelectedCatalogFixture
from runtime_assertion_support import advance_journey_until, assert_rejected_action_preserves_state_hash as reject
from quorune.record import authoritative_state_hash
from quorune.compiler.public_zone_conditions import public_zone_condition
from quorune.public_zone_condition_model import public_zone_fact_value, public_zone_condition_capabilities, PUBLIC_ZONE_CONDITION_CAPABILITY as CAPABILITY
from quorune.continuous_conditions import FixedPublicStateConditionSpec
from scripts.build_test_database import build_fixture_database
import test_receiver_query_unions as controls
from quorune.rules.evidence_storage import read_evidence_document
from native_database_fixture import native_database_teardown, finish_bound_native_database


class PublicZoneConditionModelTests(unittest.TestCase):
    def state(self):
        players = {s: SimpleNamespace(in_game=True, zones={'hand': [s+'hand'], 'library': list(range(21))}) for s in 'ABCD'}
        return SimpleNamespace(turn_order=list('ABCD'), players=players, cards={})

    def test_zone_facts_preserve_player_owner_and_single_library_quantifiers(self):
        state = self.state()
        state.players['A'].zones['hand'] = []
        self.assertEqual(0, public_zone_fact_value(state, 'A', 'opponent_hand_empty', None))
        state.players['C'].zones['hand'] = []
        self.assertEqual(1, public_zone_fact_value(state, 'A', 'opponent_hand_empty', None))
        state.players['C'].in_game = False
        self.assertEqual(0, public_zone_fact_value(state, 'A', 'opponent_hand_empty', None))
        state.players['A'].zones['library'] = list(range(20))
        self.assertEqual(1, public_zone_fact_value(state, 'A', 'any_library_count_at_most', '20'))
        state.players['A'].zones['library'] = list(range(21))
        self.assertEqual(0, public_zone_fact_value(state, 'A', 'any_library_count_at_most', '20'))
        state.cards['hidden'] = SimpleNamespace(zone='exile', owner='B', controller='A', is_token=False)
        self.assertEqual(1, public_zone_fact_value(state, 'A', 'opponent_owns_exiled_card', None))
        state.cards['hidden'].is_token = True
        self.assertEqual(0, public_zone_fact_value(state, 'A', 'opponent_owns_exiled_card', None))
        state.cards['hidden'].is_token = False
        self.assertEqual(0, public_zone_fact_value(state, 'B', 'opponent_owns_exiled_card', None))

    def test_closed_fact_wire_rejects_identity_and_threshold_scope_drift(self):
        for text in ('an opponent has no cards in hand', 'an opponent owns a card in exile', 'you own a card in exile',
                     'a library has twenty or fewer cards in it',
                     'a graveyard has twenty or more cards in it', 'there are ten or more cards in a single graveyard'):
            condition = public_zone_condition(text)
            self.assertEqual(condition, FixedPublicStateConditionSpec.from_dict(json.loads(json.dumps(condition.to_dict()))))
            self.assertEqual((CAPABILITY,), public_zone_condition_capabilities(condition.to_dict()))
            for change in ({'amount': 2}, {'amount': True}, {'schema_version': 3}, {'fact_parameter': 'private identity'}):
                with self.assertRaises(ValueError):
                    FixedPublicStateConditionSpec.from_dict({**condition.to_dict(), **change})
        library = public_zone_condition('a library has twenty or fewer cards in it')
        for value in (None, '020', '-1', '2147483648', True, '20.0'):
            with self.assertRaises(ValueError):
                FixedPublicStateConditionSpec.from_dict({**library.to_dict(), 'fact_parameter': value})
        for text in ('all libraries have twenty or fewer cards in them',
                'libraries have twenty or fewer cards total', 'an opponent has a red card in hand',
                'you own a named card in exile', 'a library has X or fewer cards in it'):
            self.assertIsNone(public_zone_condition(text), text)

    def test_controller_owns_exiled_card_uses_owner_and_physical_card_only(self):
        state = self.state()
        fact = 'controller_owns_exiled_card'
        self.assertEqual(fact, public_zone_condition('you own a card in exile').fact.value)
        state.cards = {
            'token': SimpleNamespace(owner='A', zone='exile', is_card_object=False),
            'copy': SimpleNamespace(owner='A', zone='exile', is_card_object=False),
            'outside': SimpleNamespace(owner='A', zone='graveyard', is_card_object=True),
            'hidden': SimpleNamespace(owner='B', controller='A', zone='exile', is_card_object=True),
        }
        self.assertEqual(0, public_zone_fact_value(state, 'A', fact, None))
        self.assertEqual(1, public_zone_fact_value(state, 'B', fact, None))

    def test_single_graveyard_excludes_noncards_and_does_not_pool_seats(self):
        state = self.state()
        for player in state.players.values():
            player.zones["graveyard"] = []
        state.cards = {
            object_id: SimpleNamespace(is_card_object=object_id not in {"token", "copy"})
            for object_id in ("a", "b", "c", "d", "token", "copy")
        }
        state.players["A"].zones["graveyard"] = ["a", "b", "token", "copy"]
        state.players["B"].zones["graveyard"] = ["c", "d"]
        fact = "any_graveyard_count_at_least"
        self.assertEqual(0, public_zone_fact_value(state, "A", fact, "3"))
        state.players["A"].zones["graveyard"].append(state.players["B"].zones["graveyard"].pop())
        self.assertEqual(1, public_zone_fact_value(state, "B", fact, "3"))
        state.players["A"].in_game = False
        self.assertEqual(0, public_zone_fact_value(state, "B", fact, "3"))


NAMES = ('Warden of the Beyond', 'Guul Draz Specter', 'Isleback Spawn')


class OwnedExileActivationTests(SelectedCatalogFixture, unittest.TestCase):
    """CR 108.3, 406.3, 602.2, 509.1b, 702.21. The source controller must own a card in exile."""

    name = "Dreadlight Monstrosity"

    @classmethod
    def setUpClass(cls):
        attach_fixture_db_deck(cls, resolve_pinned_card_db(), "Owned exile activation",
                               commander="Isamaru, Hound of Konda", land="Plains")

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def setUp(self):
        self.assertTrue(self.db.path.samefile(resolve_pinned_card_db()))

    def test_complete_ward_and_exile_gate_registration(self):
        from quorune.activation_condition_model import ACTIVATION_PUBLIC_STATE_CAPABILITY
        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.oracle_ir import compile_oracle_card

        card = self.db.lookup(self.name, fuzzy=False)
        self.assertEqual("068b9586-53e3-4791-a26c-a6b38d038f66", card.oracle_id)
        self.assertEqual(("{4}{U}{U}", "Creature — Crab Horror", "5", "5"),
                         (card.mana_cost, card.type_line, card.power, card.toughness))
        self.assertTrue(card.oracle_text.startswith("Ward {2} ("))
        self.assertEqual("{3}{U}{U}: This creature can't be blocked this turn. "
                         "Activate only if you own a card in exile.", card.oracle_text.splitlines()[1])
        self.assertFalse(self.db.rulings(card))
        for options in ({}, {"capability_profile": "commander_review"}):
            ir = compile_oracle_card(card, capability_registry=self.registry, **options)
            self.assertEqual("exact", ir.status, ir.material_residuals)
            self.assertFalse(ir.material_residuals)
        near = replace(card, oracle_text=card.oracle_text.replace("a card in exile", "a named card in exile"))
        self.assertTrue(compile_oracle_card(near, capability_registry=self.registry).material_residuals)
        game = self.session(754130)
        source = self.add(game.engine, self.name, zone="hand")
        self.assert_closed(game, source)
        program, = [p for p in game.engine.semantics.programs_for_oracle(card.oracle_id)
                    if CAPABILITY in p.capability_dependencies]
        self.assertTrue(game.engine.semantic_program_is_current_trusted(program))
        self.assertFalse(program.requires_arbiter)
        for missing in (CAPABILITY, ACTIVATION_PUBLIC_STATE_CAPABILITY):
            deps = tuple(dep for dep in program.capability_dependencies if dep != missing)
            changed = replace(program, capability_dependencies=deps,
                              capability_closure=self.registry.closure(deps, profile="commander_review").to_dict())
            denied = bind_semantic_program_runtime(changed, capability_registry=self.registry, profile="commander_review")
            self.assertFalse(denied["strict"])
            self.assertIn("capability:undeclared_runtime_dependency:" + missing, denied["blockers"])
        scenario.prepare_checkpoint(self, game, source, mana={"C": 4, "U": 2})
        self.cast(game, "A", source)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("battlefield", game.state.cards[source.object_id].zone)
        self.assertFalse(any(game.state.players["A"].mana_pool.values()))
        self.replay(game, load=True)

    def offer(self, game, card):
        self.priority(game, "A")
        rows = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        return next((row for row in rows if row["id"].startswith("activate:" + card.ref + ":")), None)

    def test_ownership_face_down_privacy_and_exact_payment(self):
        for i, (owner, mana, allowed) in enumerate((
            ("B", {"C": 3, "U": 2}, False), ("A", {"C": 4, "U": 1}, False),
            ("A", {"C": 2, "U": 2}, False), ("A", {"C": 3, "U": 2}, True),
        )):
            with self.subTest(owner=owner, mana=mana):
                game = self.session(754131 + i)
                source = self.add(game.engine, self.name)
                source.owner = "B"
                hidden = self.add(game.engine, "Counterspell", seat=owner, zone="exile", ref="hidden-exile")
                hidden.face_down = True
                hidden.controller = "B" if owner == "A" else "A"
                scenario.prepare_checkpoint(self, game, source, mana=mana, active="C")
                ability, = game.engine._activated_abilities(source)
                command = {"action_id": f"activate:{source.ref}:{ability.ability_id}", "pay": "auto"}
                offer = self.offer(game, source)
                if not allowed:
                    if owner == "B":
                        self.assertIsNone(offer)
                    reject(self, game, "pilot:A", command)
                    continue
                self.assertEqual(command["action_id"], offer["id"])
                reject(self, game, "pilot:B", command)
                reject(self, game, "pilot:A", {**command, "action_id": f"activate:{hidden.ref}:{ability.ability_id}"})
                scenario.accepted_action(self, game.act, "pilot:A", command)
                self.assertEqual(source.object_id, game.state.stack[-1].source_object_id)
                self.assertFalse(game.state.stack[-1].targets)
                self.assertFalse(any(game.state.players["A"].mana_pool.values()))
                game = self.replay(game, load=True)
                self.assertIsNone(self.resolve(game))
                self.assertEqual("exile", game.state.cards[hidden.object_id].zone)
                for viewer in ("pilot:B", "pilot:C", "pilot:D", "spectator"):
                    packet = game.packet(viewer, full=True)
                    view = next(c for c in packet["state"]["players"]["A"]["ex"] if c["id"] == hidden.ref)
                    self.assertEqual("?", view["n"])
                    self.assertNotIn("cid", view)
                self.replay(game, load=True)

    def test_last_card_departure_before_payment_or_in_response_and_expiry(self):
        from quorune.rules.temporary_declaration_restrictions import current_declaration_restrictions

        def restricted(game):
            return {rule.source.ref for rule in current_declaration_restrictions(game.engine)
                    if rule.template.template_id == "intrinsic-unblockable-v1"}

        for before in (True, False):
            with self.subTest(before_payment=before):
                game = self.session(754140 + before)
                source = self.add(game.engine, self.name)
                other = self.add(game.engine, "Grizzly Bears")
                source.acquired_control_turn_count = other.acquired_control_turn_count = -1
                blocker = self.add(game.engine, "Hill Giant", seat="B")
                victim = self.add(game.engine, "Memnite")
                exile = self.add(game.engine, "Swords to Plowshares", zone="hand")
                pull = self.add(game.engine, "Pull from Eternity", seat="B", zone="hand")
                game.state.players["B"].mana_pool["W"] = 1
                scenario.prepare_checkpoint(self, game, source, mana={"C": 3, "U": 2, "W": 1})
                self.assertIsNone(self.offer(game, source))
                self.cast(game, "A", exile, [victim.ref])
                self.assertIsNone(self.resolve(game))
                self.assertEqual("exile", game.state.cards[victim.object_id].zone)
                command = {"action_id": self.offer(game, source)["id"], "pay": "auto"}
                if not before:
                    scenario.accepted_action(self, game.act, "pilot:A", command)
                    self.assertFalse(restricted(game))
                self.cast(game, "B", pull, [game.state.cards[victim.object_id].ref])
                game = self.replay(game, load=True)
                self.assertIsNone(self.resolve(game))
                self.assertEqual("graveyard", game.state.cards[victim.object_id].zone)
                if before:
                    self.assertIsNone(self.offer(game, source))
                    reject(self, game, "pilot:A", command)
                    self.assertEqual(5, sum(game.state.players["A"].mana_pool.values()))
                    self.assertFalse(restricted(game))
                else:
                    self.assertEqual({source.ref}, restricted(game))
                self.attack(game, [(source, "B"), (other, "B")])
                self.until(game, lambda g: g.state.pending_decision.kind == "combat.blockers")
                block = {"action_id": "block", "blocks": {blocker.ref: source.ref}}
                if not before:
                    reject(self, game, "pilot:B", block)
                    block["blocks"] = {blocker.ref: other.ref}
                scenario.accepted_action(self, game.act, "pilot:B", block)
                advance_journey_until(self, game, lambda g: g.state.phase == "postcombat_main")
                self.assertEqual(38 if before else 35, game.state.players["B"].life)
                advance_journey_until(self, game, lambda g: g.state.active_player == "B")
                self.assertFalse(restricted(game))
                self.replay(game, load=True)

    def test_late_activation_does_not_remove_declared_blocker(self):
        game = self.session(754142)
        source = self.add(game.engine, self.name)
        source.acquired_control_turn_count = -1
        blocker = self.add(game.engine, "Grizzly Bears", seat="B")
        self.add(game.engine, "Counterspell", zone="exile")
        for i in range(5):
            self.add(game.engine, "Island", ref=f"late-island-{i}")
        scenario.prepare_checkpoint(self, game, source)
        self.attack(game, [(source, "B")])
        self.until(game, lambda g: g.state.pending_decision.kind == "combat.blockers")
        scenario.accepted_action(self, game.act, "pilot:B", {"action_id": "block", "blocks": {blocker.ref: source.ref}})
        command = {"action_id": self.offer(game, source)["id"], "pay": "auto"}
        scenario.accepted_action(self, game.act, "pilot:A", command)
        self.assertIsNone(self.resolve(game))
        advance_journey_until(self, game, lambda g: g.state.phase == "postcombat_main")
        self.assertEqual(40, game.state.players["B"].life)
        self.assertEqual(2, game.state.cards[source.object_id].marked_damage)
        self.assertEqual("graveyard", game.state.cards[blocker.object_id].zone)
        self.replay(game, load=True)

    def test_ward_two_opponent_payment_decline_and_friendly_target(self):
        for i, (controller, pay) in enumerate((("B", False), ("B", True), ("A", False))):
            with self.subTest(controller=controller, pay=pay):
                game = self.session(754150 + i)
                source = self.add(game.engine, self.name, seat=controller)
                spell = self.add(game.engine, "Unsummon", zone="hand")
                scenario.prepare_checkpoint(self, game, source, spell, mana={"C": 2, "U": 1})
                self.cast_for(game, "A", spell, [source.ref], reserve={"C": 2})
                if controller == "B":
                    original, ward = game.state.stack
                    self.assertEqual(spell.object_id, original.card_object_id)
                    self.assertEqual(("builtin:ward", "B", source.object_id),
                                     (ward.semantic_key, ward.controller, ward.source_object_id))
                    decision = self.resolve(game)
                    self.assertEqual(("semantic.choice", ["A"]), (decision.kind, decision.actors))
                    self.assertIsNone(game.packet("pilot:B", full=True)["decision"])
                    command = {"action_id": "choose", "pay": pay}
                    reject(self, game, "pilot:B", command)
                    game = self.replay(game, load=True)
                    scenario.accepted_action(self, game.act, "pilot:A", command)
                else:
                    self.assertEqual(["spell"], [item.kind for item in game.state.stack])
                self.settle(game)
                self.assertEqual("hand" if pay or controller == "A" else "battlefield",
                                 game.state.cards[source.object_id].zone)
                self.assertEqual("graveyard", game.state.cards[spell.object_id].zone)
                self.assertEqual(0 if pay else 2, sum(game.state.players["A"].mana_pool.values()))
                self.replay(game, load=True)

    def test_ward_counters_hostile_ability_without_refunding_its_tap(self):
        game = self.session(754153)
        source = self.add(game.engine, self.name, seat="B")
        pinger = self.add(game.engine, "Prodigal Pyromancer")
        pinger.acquired_control_turn_count = -1
        scenario.prepare_checkpoint(self, game, source, pinger, mana={"C": 2})
        command = {"action_id": self.offer(game, pinger)["id"], "targets": [source.ref], "pay": "auto"}
        scenario.accepted_action(self, game.act, "pilot:A", command)
        ability, ward = game.state.stack
        self.assertEqual(pinger.object_id, ability.source_object_id)
        self.assertEqual(("builtin:ward", source.object_id, ability.ref),
                         (ward.semantic_key, ward.source_object_id, ward.context["target_stack"]))
        self.assertEqual(["A"], self.resolve(game).actors)
        scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "choose", "pay": False})
        self.settle(game)
        self.assertEqual(0, game.state.cards[source.object_id].marked_damage)
        self.assertTrue(game.state.cards[pinger.object_id].tapped)
        self.replay(game, load=True)


class PublicZoneConditionRuntimeTests(unittest.TestCase):
    register_fixture_cards_on_add = True
    session = controls.ReceiverQueryUnionRuntimeTests.session
    add = controls.ReceiverQueryUnionRuntimeTests.add
    prepare = controls.ReceiverQueryUnionRuntimeTests.prepare
    checkpoint = controls.ReceiverQueryUnionRuntimeTests.checkpoint
    resolve = controls.ReceiverQueryUnionRuntimeTests.resolve
    replay = controls.ReceiverQueryUnionRuntimeTests.replay
    binding = controls.ReceiverQueryUnionRuntimeTests.binding
    priority = controls.ReceiverQueryUnionRuntimeTests.priority
    private_replay = controls.ReceiverQueryUnionRuntimeTests.private_replay
    cast = controls.ReceiverQueryUnionRuntimeTests.cast
    stats = controls.ReceiverQueryUnionRuntimeTests.stats
    advance = controls.ReceiverQueryUnionRuntimeTests.advance
    attack = controls.ReceiverQueryUnionRuntimeTests.attack
    blockers = controls.ReceiverQueryUnionRuntimeTests.blockers
    block = controls.ReceiverQueryUnionRuntimeTests.block

    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        path = Path(cls.temp.name)/'public-zone-conditions.sqlite3'
        build_fixture_database([ROOT/'tests/fixtures/bound-effect-program-cards.json',
            ROOT/'tests/fixtures/public-zone-condition-cards.json'], path)
        finish_bound_native_database(cls, path, deck_name='Public zone conditions', land_count=40)

    tearDownClass = native_database_teardown(temporary_attribute='temp')

    def hand_size(self, s, seat, count):
        player = s.state.players[seat]
        while len(player.zones['hand']) > count:
            s.engine.move_card(player.zones['hand'][-1], 'library', reason='public count fixture boundary', log=False)
        while len(player.zones['hand']) < count:
            s.engine.move_card(player.zones['library'][-1], 'hand', reason='public count fixture boundary', log=False)

    def library_size(self, s, seat, count):
        player = s.state.players[seat]
        while len(player.zones['library']) > count:
            s.engine.move_card(player.zones['library'][-1], 'graveyard', reason='public library count fixture boundary', log=False)
        while len(player.zones['library']) < count:
            s.engine.move_card(player.zones['graveyard'][-1], 'library', reason='public library count fixture boundary', log=False)

    def test_three_originals_have_complete_admission_and_independent_zone_fact_minimum(self):
        from quorune.oracle_ir import compile_oracle_card
        from quorune.card_programs.binding import bind_semantic_program_runtime
        for i, name in enumerate(NAMES):
            s = self.session(754100+i)
            source = self.add(s.engine, name, zone='hand')
            self.assertTrue(self.binding(s, source)['strict_capability_ready'], name)
            ir = compile_oracle_card(self.db.lookup(name), capability_registry=self.registry, capability_profile='commander_review')
            self.assertEqual('exact', ir.status, (name, ir.material_residuals))
            program = next(p for p in s.engine.semantics.programs_for_oracle(source.oracle_id) if CAPABILITY in p.capability_dependencies)
            deps = tuple(c for c in program.capability_dependencies if c != CAPABILITY)
            missing = replace(program, capability_dependencies=deps,
                capability_closure=self.registry.closure(deps, profile='commander_review').to_dict())
            bound = bind_semantic_program_runtime(missing, capability_registry=self.registry, profile='commander_review')
            self.assertFalse(bound['strict'])
            self.assertIn('capability:undeclared_runtime_dependency:'+CAPABILITY, bound['blockers'])

    def test_actual_warden_cast_exile_and_return_recompute_bonus_once(self):
        s = self.session(754110)
        source = self.add(s.engine, 'Warden of the Beyond', zone='hand')
        victim = self.add(s.engine, 'Grizzly Bears', seat='B')
        second = self.add(s.engine, 'Grizzly Bears', seat='C', ref='second-exiled-owner')
        swords = self.add(s.engine, 'Generic Zone Condition Exile', zone='hand')
        swords2 = self.add(s.engine, 'Generic Zone Condition Exile', zone='hand', ref='second-exile-spell')
        back = self.add(s.engine, 'Pull from Eternity', zone='hand')
        back2 = self.add(s.engine, 'Pull from Eternity', zone='hand', ref='second-return-spell')
        private = self.add(s.engine, 'Generic Bound Growth', seat='C', zone='hand')
        scenario.prepare_checkpoint(self, s, mana={'C': 2, 'W': 5})
        self.cast(s, source, payment={'C': 2, 'W': 1})
        self.assertIsNone(self.resolve(s))
        self.assertEqual((2, 2), self.stats(s, source))
        self.cast(s, swords, [victim.ref])
        self.assertIsNone(self.resolve(s))
        self.assertEqual('exile', s.state.cards[victim.object_id].zone)
        self.assertEqual((4, 4), self.stats(s, source))
        self.assertEqual(40, s.state.players['B'].life)
        self.cast(s, swords2, [second.ref])
        self.assertIsNone(self.resolve(s))
        self.assertEqual((4, 4), self.stats(s, source))
        self.cast(s, back, [victim.ref])
        self.assertIsNone(self.resolve(s))
        self.assertEqual((4, 4), self.stats(s, source))
        self.cast(s, back2, [second.ref])
        s = self.replay(s, load=True)
        self.assertIsNone(self.resolve(s))
        self.assertEqual((2, 2), self.stats(s, source))
        self.assertEqual('graveyard', s.state.cards[victim.object_id].zone)
        self.assertIn('vigilance', s.engine._combat_keywords(s.state.cards[source.object_id]))
        self.private_replay(s, private)

    def test_actual_specter_combat_discard_opens_bonus_and_private_draw_closes_it(self):
        s = self.session(754111)
        source = self.add(s.engine, 'Guul Draz Specter', zone='hand')
        draw = self.add(s.engine, 'Sign in Blood', zone='hand')
        blocker = self.add(s.engine, 'Grizzly Bears', seat='B')
        for seat in 'BCD':
            self.hand_size(s, seat, 1)
        private = self.add(s.engine, 'Generic Bound Growth', seat='C', zone='hand')
        scenario.prepare_checkpoint(self, s, mana={'C': 2, 'B': 4})
        self.cast(s, source, payment={'C': 2, 'B': 2})
        self.assertIsNone(self.resolve(s))
        self.assertEqual((2, 2), self.stats(s, source))
        source = s.state.cards[source.object_id]
        source.acquired_control_turn_count = -1
        scenario.prepare_checkpoint(self, s)
        self.attack(s, {source.ref: 'B'})
        for _ in range(40):
            decision = s.state.pending_decision
            if decision is not None and decision.kind == 'choice.apnap':
                break
            self.assertIsNotNone(decision)
            self.assertEqual('priority', decision.kind)
            result = scenario.accepted_action(self, s.act, s.pending_principals()[0], {'action_id': 'pass'})
        self.assertEqual('choice.apnap', s.state.pending_decision.kind)
        selected = s.state.cards[s.state.players['B'].zones['hand'][0]].ref
        before = authoritative_state_hash(s.state)
        self.assertFalse(s.act('pilot:D', {'action_id': 'choose', 'cards': [selected]}).ok)
        self.assertEqual(before, authoritative_state_hash(s.state))
        s = self.replay(s, load=True)
        result = scenario.accepted_action(self, s.act, 'pilot:B', {'action_id': 'choose', 'cards': [selected]})
        self.assertIsNone(self.resolve(s))
        self.assertEqual((5, 5), self.stats(s, source))
        self.advance(s, lambda current: current.state.phase == 'postcombat_main')
        self.assertEqual(38, s.state.players['B'].life)
        scenario.prepare_checkpoint(self, s, mana={'B': 2})
        self.cast(s, draw, ['B'], payment={'B': 2})
        self.assertIsNone(self.resolve(s))
        self.assertEqual((2, 2), self.stats(s, source))
        self.assertEqual(36, s.state.players['B'].life)
        self.private_replay(s, private)

    def test_face_down_exile_counts_owner_without_revealing_identity_or_counting_tokens(self):
        s = self.session(754113)
        source = self.add(s.engine, 'Warden of the Beyond')
        hidden = self.add(s.engine, 'Generic Bound Growth', seat='B', zone='exile', ref='private-facedown-exile')
        hidden.face_down = True
        hidden.controller = 'A'
        private = self.add(s.engine, 'Generic Bound Growth', seat='C', zone='hand')
        scenario.prepare_checkpoint(self, s)
        self.assertEqual((4, 4), self.stats(s, source))
        self.assertEqual((['B'], ['B']), (hidden.known_to, hidden.revealed_to))
        for principal in ('pilot:A', 'pilot:C', 'pilot:D', 'spectator'):
            packet = s.packet(principal, full=True)
            view = next(card for card in packet['state']['players']['B']['ex'] if card['id'] == hidden.ref)
            self.assertEqual('?', view['n'])
            self.assertNotIn('cid', view)
        packet = s.packet('pilot:B', full=True)
        view = next(card for card in packet['state']['players']['B']['ex'] if card['id'] == hidden.ref)
        self.assertEqual(hidden.printed_name, view['n'])
        self.assertEqual(hidden.oracle_id[:8], view['cid'])
        s.engine.change_control(source.object_id, 'B', reason='exile condition current controller boundary')
        self.assertEqual((2, 2), self.stats(s, source))
        s.engine.change_control(source.object_id, 'A', reason='exile condition restored controller')
        self.assertEqual((4, 4), self.stats(s, source))
        s.engine.move_card(hidden.object_id, 'graveyard', reason='exile condition departure')
        token_ref = s.engine.create_token('B', name='Public token control',
            characteristics={'type_line': 'Token Creature — Bear', 'power': '2', 'toughness': '2'}, reason='exile token boundary')[0]
        token = next(c for c in s.state.cards.values() if c.ref == token_ref)
        s.engine.move_card(token.object_id, 'exile', reason='token is not a card')
        self.assertEqual((2, 2), self.stats(s, source))
        scenario.prepare_checkpoint(self, s)
        self.private_replay(s, private)

    def test_library_threshold_and_empty_hand_use_current_seats_without_private_identity(self):
        s = self.session(754114)
        source = self.add(s.engine, 'Isleback Spawn')
        specter = self.add(s.engine, 'Guul Draz Specter')
        for seat in 'ABCD':
            self.library_size(s, seat, 21)
            self.hand_size(s, seat, 1)
        private = self.add(s.engine, 'Generic Bound Growth', seat='C', zone='hand')
        self.assertEqual((4, 8), self.stats(s, source))
        self.library_size(s, 'A', 20)
        self.assertEqual((8, 16), self.stats(s, source))
        self.library_size(s, 'B', 20)
        self.assertEqual((8, 16), self.stats(s, source))
        self.library_size(s, 'A', 21)
        self.assertEqual((8, 16), self.stats(s, source))
        self.library_size(s, 'B', 21)
        self.assertEqual((4, 8), self.stats(s, source))
        self.hand_size(s, 'A', 0)
        self.assertEqual((2, 2), self.stats(s, specter))
        self.hand_size(s, 'D', 0)
        self.assertEqual((5, 5), self.stats(s, specter))
        s.engine.change_control(specter.object_id, 'D', reason='empty hand relation current controller boundary')
        self.assertEqual((5, 5), self.stats(s, specter))
        self.hand_size(s, 'A', 1)
        self.assertEqual((2, 2), self.stats(s, specter))
        scenario.prepare_checkpoint(self, s)
        self.private_replay(s, private)

    def test_actual_source_ability_loss_and_bounce_recompute_zone_bonus(self):
        s = self.session(754115)
        source = self.add(s.engine, 'Warden of the Beyond')
        self.add(s.engine, 'Grizzly Bears', seat='B', zone='exile')
        humble = self.add(s.engine, 'Humble', zone='hand')
        bounce = self.add(s.engine, 'Unsummon', zone='hand')
        private = self.add(s.engine, 'Generic Bound Growth', seat='C', zone='hand')
        scenario.prepare_checkpoint(self, s, mana={'C': 1, 'W': 1, 'U': 1})
        self.assertEqual((4, 4), self.stats(s, source))
        self.cast(s, humble, [source.ref], payment={'C': 1, 'W': 1})
        self.assertIsNone(self.resolve(s))
        self.assertEqual((0, 1), self.stats(s, source))
        self.cast(s, bounce, [source.ref])
        s = self.replay(s, load=True)
        self.assertIsNone(self.resolve(s))
        self.assertEqual('hand', s.state.cards[source.object_id].zone)
        self.private_replay(s, private)

    def test_canonically_verified_zone_condition_withdrawal_blocks_all_new_originals(self):
        from copy import deepcopy
        from capability_evidence_support import build_verified_capability_registry
        from quorune.oracle_ir import compile_oracle_card
        raw = read_capability_registry_document(ROOT/'quorune/rules/capability-registry.json')
        declarations = read_evidence_document(ROOT/'platform/capability-evidence-declarations.json')
        value = deepcopy(raw)
        next(c for c in value['capabilities'] if c['id'] == CAPABILITY).update(status='blocked', blockers=['withdrawn public zone condition'])
        registry = build_verified_capability_registry(value, declaration_source=declarations)
        for name in NAMES:
            ir = compile_oracle_card(self.db.lookup(name), capability_registry=registry, capability_profile='commander_review')
            self.assertNotEqual('exact', ir.status, name)
            blockers = [b for residual in ir.material_residuals for b in residual.blockers]
            self.assertTrue(any('status:'+CAPABILITY+':blocked' in b for b in blockers), blockers)
            self.assertFalse(any('evidence_index:unverified' in b for b in blockers), blockers)

    def test_fresh_original_witnesses_kill_public_zone_producer_and_fact_omissions(self):
        method = 'test_three_originals_have_complete_admission_and_independent_zone_fact_minimum'
        with patch('quorune.compiler.public_zone_conditions.public_zone_condition', return_value=None):
            with self.assertRaises(AssertionError):
                getattr(type(self)(method), method)()
        method = 'test_actual_warden_cast_exile_and_return_recompute_bonus_once'
        with patch('quorune.public_zone_condition_model.public_zone_fact_value', return_value=0):
            with self.assertRaises(AssertionError):
                getattr(type(self)(method), method)()

    def test_actual_spawn_cast_and_mill_cross_a_single_library_boundary(self):
        s = self.session(754112)
        source = self.add(s.engine, 'Isleback Spawn', zone='hand')
        mill = self.add(s.engine, 'Tome Scour', zone='hand')
        private = self.add(s.engine, 'Generic Bound Growth', seat='C', zone='hand')
        for seat in 'ABCD':
            self.library_size(s, seat, 21 if seat == 'B' else 26)
        scenario.prepare_checkpoint(self, s, mana={'C': 5, 'U': 3})
        self.cast(s, source, payment={'C': 5, 'U': 2})
        self.assertIsNone(self.resolve(s))
        self.assertEqual((4, 8), self.stats(s, source))
        self.cast(s, mill, ['B'])
        s = self.replay(s, load=True)
        self.assertIsNone(self.resolve(s))
        self.assertEqual(16, len(s.state.players['B'].zones['library']))
        self.assertEqual((8, 16), self.stats(s, source))
        self.assertIn('shroud', s.engine._combat_keywords(s.state.cards[source.object_id]))
        self.private_replay(s, private)

    def test_actual_swimmer_and_visions_use_separate_live_graveyard_thresholds(self):
        session = self.session(716004)
        session.state.config.semantic_policy = "trusted_only"
        swimmer = self.add(session.engine, "Swimmer in Nightmares")
        first = self.add(session.engine, "Visions of Beyond", zone="hand", ref="visions-first")
        second = self.add(session.engine, "Visions of Beyond", zone="hand", ref="visions-second")
        mills = [self.add(session.engine, "Tome Scour", zone="hand", ref=f"visions-mill-{i}") for i in range(2)]
        for card in (swimmer, first, *mills):
            self.assertTrue(self.binding(session, card)["strict_capability_ready"])
        for seat, count in (("A", 9), ("B", 9), ("C", 2)):
            for object_id in tuple(session.state.players[seat].zones["library"][-count:]):
                session.engine.move_card(object_id, "graveyard", log=False)
        scenario.prepare_checkpoint(self, session, mana={"U": 4})

        self.assertEqual(1, self.stats(session, swimmer)[0])
        before = set(session.state.players["A"].zones["hand"])
        self.cast(session, first)
        self.assertIsNone(self.resolve(session))
        self.assertEqual(1, len(set(session.state.players["A"].zones["hand"]) - before))
        self.assertEqual(10, len(session.state.players["A"].zones["graveyard"]))
        self.assertEqual(4, self.stats(session, swimmer)[0])
        for mill in mills:
            self.cast(session, mill, ["A"])
            self.assertIsNone(self.resolve(session))
        self.assertGreaterEqual(len(session.state.players["A"].zones["graveyard"]), 20)
        self.assertEqual(4, self.stats(session, swimmer)[0])
        before = set(session.state.players["A"].zones["hand"])
        self.cast(session, second)
        session = self.replay(session, load=True)
        self.assertIsNone(self.resolve(session))
        drawn = set(session.state.players["A"].zones["hand"]) - before
        self.assertEqual(3, len(drawn))
        for object_id in drawn:
            self.assertNotIn(session.state.cards[object_id].ref, json.dumps(
                session.packet("pilot:D", full=True)["state"],
            ))
        self.replay(session, load=True)

    def test_existing_avatar_retains_full_support_and_unowned_carriers_remain_residual(self):
        from quorune.oracle_ir import compile_oracle_card
        s = self.session(754116)
        avatar = self.add(s.engine, 'Avatar of Will', zone='hand')
        self.assertTrue(self.binding(s, avatar)['strict_capability_ready'])
        flame=self.add(s.engine,'Rekindled Flame',zone='hand')
        flame_ir=compile_oracle_card(self.db.lookup(flame.printed_name),capability_registry=self.registry,capability_profile='commander_review')
        self.assertEqual('exact',flame_ir.status,flame_ir.material_residuals)
        self.assertTrue(self.binding(s,flame)['strict_capability_ready'])
        for name in ('Shelldock Isle',):
            ir = compile_oracle_card(self.db.lookup(name), capability_registry=self.registry, capability_profile='commander_review')
            self.assertNotEqual('exact', ir.status, name)
            self.assertTrue(ir.material_residuals)
