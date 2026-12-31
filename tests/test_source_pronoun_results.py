from __future__ import annotations
from quorune.rules.capabilities import read_capability_registry_document

import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from common import ROOT
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database
from test_qualified_zone_event_queries import query_record
import test_bound_effect_programs as witnesses
import test_counter_placement_events as counter_witnesses
from native_database_fixture import native_database_teardown, finish_bound_native_database
from engine_advance_support import clear_engine_priority
from tests.engine_card_fixture_support import bind_witness_methods
from inherited_composition_fixture import InheritedNativeFixture
import scenario_protocol_fixture as scenario


class SourcePronounCompilerTests(unittest.TestCase):
    def test_exact_self_event_body_keeps_original_span_and_source_reference(self):
        for text in ('When this creature enters, it gets +2/+2 until end of turn.',
                     'When this creature dies, it deals 2 damage to each opponent and you gain 2 life.',
                     'Whenever this creature becomes tapped, you may put a +1/+1 counter on it.',
                     'Whenever this creature attacks, you may put a +1/+1 counter on it.',
                     'Whenever this creature attacks, put two +1/+1 counters on it.',
                     'Whenever this creature attacks, put a charge counter on it.'):
            ir=compile_oracle_card(query_record(text),capability_registry=load_default_capability_registry())
            self.assertEqual('exact',ir.status,ir.material_residuals)
            node=ir.faces[0].nodes[0];self.assertEqual((0,len(text)),(node.span.start,node.span.end));self.assertEqual(text,node.text)

    def test_self_action_characteristics_reuse_closed_keyword_and_scalar_leaves(self):
        registry = load_default_capability_registry()
        for text in (
            'Whenever this creature becomes blocked, it gets +3/+0 and gains trample until end of turn.',
            'Whenever this creature blocks, it gets +1/+0 and gains first strike until end of turn.',
            'Whenever this creature attacks, it gets +X/+0 until end of turn, where X is the greatest power among creatures you control.',
            'Whenever this creature attacks, it gets +X/+0 until end of turn, where X is the greatest power among tapped creatures your opponents control.',
        ):
            with self.subTest(text=text):
                ir = compile_oracle_card(query_record(text), capability_registry=registry)
                self.assertEqual('exact', ir.status, ir.material_residuals)
                node = ir.faces[0].nodes[0]
                self.assertEqual(text, node.text)
                self.assertEqual((0, len(text)), (node.span.start, node.span.end))
                self.assertEqual('$source.zone_object', node.effects[0]['card'])
        text = 'Whenever this creature blocks, it gets +1/+0 and gains first strike until end of turn.'
        with patch('quorune.compiler.source_self_effect_templates.normalized_source_result_body', return_value=None):
            self.assertNotEqual('exact', compile_oracle_card(query_record(text), capability_registry=registry).status)
        from quorune.rules.capabilities import CapabilityRegistry
        raw = read_capability_registry_document(ROOT / 'quorune/rules/capability-registry.json')
        next(row for row in raw['capabilities'] if row['id'] ==
            'continuous.resolution.fixed_source_characteristics_until_end_of_turn').update(
                status='blocked', blockers=['source characteristic authority withdrawn'])
        self.assertNotEqual('exact', compile_oracle_card(query_record(text),
            capability_registry=CapabilityRegistry(raw)).status)
        for text in (
            'Whenever a creature blocks, it gets +1/+0 and gains first strike until end of turn.',
            'Whenever this creature blocks, it gets +1/+0 and gains bands with other green creatures until end of turn.',
        ):
            self.assertNotEqual('exact', compile_oracle_card(query_record(text), capability_registry=registry).status)

    def test_new_token_or_target_pronoun_is_not_rebound_to_source(self):
        from quorune.compiler.source_self_effect_templates import normalized_source_result_body
        for text in ('Create a 0/0 green Fractal creature token. Put three +1/+1 counters on it.',
                     'Target creature gets +2/+2 until end of turn. Put a counter on it.',
                     'Choose a creature. It gets +2/+2 until end of turn.'):
            self.assertIsNone(normalized_source_result_body(text))
        text='When this creature enters, create a 0/0 green Fractal creature token. Put three +1/+1 counters on it.'
        ir=compile_oracle_card(query_record(text),capability_registry=load_default_capability_registry())
        self.assertFalse(any(n.exact and any(e.get('card')=='$source.zone_object' for e in n.effects) for f in ir.faces for n in f.nodes))


@bind_witness_methods(witnesses.BoundEffectProgramRuntimeTests, "session", "add", "ready", "checkpoint", "replay")
class SourcePronounRuntimeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary=tempfile.TemporaryDirectory();path=Path(cls.temporary.name)/'source-pronouns.sqlite3'
        build_fixture_database([ROOT/'tests/fixtures/bound-effect-program-cards.json',ROOT/'tests/fixtures/repeatable-object-action-triggers.json',
            ROOT/'tests/fixtures/source-pronoun-results.json'],path)
        finish_bound_native_database(cls, path, deck_name='Source pronouns')
    tearDownClass = native_database_teardown()
    resolve=counter_witnesses.CounterPlacementEventRuntimeTests.resolve
    order_triggers=counter_witnesses.CounterPlacementEventRuntimeTests.order_triggers

    def test_actual_scorpion_death_deals_damage_and_gains_life_for_trigger_controller(self):
        session=self.session(311001);engine=session.engine
        source=self.add(engine,'Serrated Scorpion');feeder=self.add(engine,'Carrion Feeder')
        action=self.ready(session,feeder,{});self.checkpoint(session)
        before=authoritative_state_hash(session.state)
        rejected=session.act('pilot:B',{'action_id':action['id'],'cost_cards':[source.ref]});self.assertFalse(rejected.ok)
        self.assertEqual(before,authoritative_state_hash(session.state))
        accepted=session.act('pilot:A',{'action_id':action['id'],'cost_cards':[source.ref]});self.assertTrue(accepted.ok,accepted.summary)
        self.resolve(session)
        self.assertEqual(42,session.state.players['A'].life)
        for seat in 'BCD':self.assertEqual(38,session.state.players[seat].life)
        self.replay(session,load=True)

    def test_actual_firstblade_entry_modifies_its_own_original_object(self):
        session=self.session(311002);engine=session.engine
        source=self.add(engine,'Viashino Firstblade',zone='hand')
        other=self.add(engine,'Generic Bound Body')
        action=self.ready(session,source,{'W':1,'R':1,'C':1});self.checkpoint(session)
        accepted=session.act('pilot:A',{'action_id':action['id'],'pay':'auto'});self.assertTrue(accepted.ok,accepted.summary);self.resolve(session)
        self.assertEqual((4,4),(engine._numeric_stat(source.object_id,'power'),engine._numeric_stat(source.object_id,'toughness')))
        self.assertEqual(2,engine._numeric_stat(other.object_id,'power'));self.replay(session)

    def test_actual_veteran_tap_issues_optional_counter_and_replays(self):
        session=self.session(311003);engine=session.engine
        source=self.add(engine,'Veteran of the Depths')
        spell=self.add(engine,'Generic Source Pronoun Tap',zone='hand')
        action=self.ready(session,spell,{});self.checkpoint(session)
        accepted=session.act('pilot:A',{'action_id':action['id'],'targets':[source.ref],'pay':'auto'});self.assertTrue(accepted.ok,accepted.summary)
        for _ in range(48):
            if session.state.pending_decision and session.state.pending_decision.kind=='semantic.choice':break
            if session.state.pending_decision and session.state.pending_decision.kind=='trigger.order':self.order_triggers(session);continue
            accepted=session.act(session.pending_principals()[0],{'action_id':'pass'});self.assertTrue(accepted.ok,accepted.summary)
        self.assertEqual('semantic.choice',session.state.pending_decision.kind)
        resumed=self.replay(session,load=True)
        chosen=resumed.act('pilot:A',{'action_id':'choose','choice':'put'});self.assertTrue(chosen.ok,chosen.summary);self.resolve(resumed)
        self.assertEqual(1,resumed.state.cards[source.object_id].counters['+1/+1']);self.replay(resumed)

    def test_blinked_firstblade_does_not_receive_old_source_trigger_twice(self):
        session=self.session(311004);engine=session.engine
        source=self.add(engine,'Viashino Firstblade',zone='hand');blink=self.add(engine,'Cloudshift',zone='hand')
        action=self.ready(session,source,{'W':3,'R':1,'C':6});self.checkpoint(session)
        accepted=session.act('pilot:A',{'action_id':action['id'],'pay':'auto'});self.assertTrue(accepted.ok,accepted.summary)
        for _ in range(24):
            if any(i.kind=='triggered_ability' and i.source_object_id==source.object_id for i in session.state.stack):break
            accepted=session.act(session.pending_principals()[0],{'action_id':'pass'});self.assertTrue(accepted.ok,accepted.summary)
        old=session.state.cards[source.object_id].logical_object_id
        for _ in range(8):
            if session.pending_principals()[0]=='pilot:A':break
            accepted=session.act(session.pending_principals()[0],{'action_id':'pass'});self.assertTrue(accepted.ok,accepted.summary)
        action=next(a for a in session.packet('pilot:A',full=True)['decision']['ctx']['legal']['actions'] if a.get('card')==blink.ref)
        accepted=session.act('pilot:A',{'action_id':action['id'],'targets':[source.ref],'pay':'auto'});self.assertTrue(accepted.ok,accepted.summary);self.resolve(session)
        self.assertNotEqual(old,session.state.cards[source.object_id].logical_object_id)
        self.assertEqual(4,engine._numeric_stat(source.object_id,'power'));self.replay(session)

    def assert_original_strict(self, session, source):
        from quorune.card_programs.adapters import compile_best_available_card_program
        from quorune.card_programs import bind_card_program_runtime
        program = compile_best_available_card_program(self.db, self.db.lookup(source.printed_name),
            semantic_registry=session.engine.semantics, capability_registry=self.registry,
            capability_profile='commander_review')
        self.assertTrue(bind_card_program_runtime(program, capability_registry=self.registry,
            profile='commander_review')['strict_capability_ready'])

    def start_source_combat(self, session, *, active='A'):
        from quorune.model import CombatState
        engine = session.engine
        clear_engine_priority(engine, clear_passes=True)
        engine.state.active_player = active
        engine.state.started = True
        engine.state.phase = 'combat'
        engine.state.step = 'declare_attackers'
        engine.state.phase_index = 5
        engine.state.combat = CombatState()
        for card in engine.state.cards.values():
            if card.zone == 'battlefield':
                card.acquired_control_turn_count = -1
        engine._issue_attackers()

    def test_original_rioters_attack_uses_resolution_power_and_ignores_returned_incarnation(self):
        for blink_source in (False, True):
            with self.subTest(blink_source=blink_source):
                session = self.session(311011 + int(blink_source))
                engine = session.engine
                source = self.add(engine, 'Rubblebelt Rioters', zone='hand')
                giant = self.add(engine, 'Orcish Siegemaster', ref='source-pronoun-greatest')
                giant.counters['+1/+1'] = 4
                blink = self.add(engine, 'Cloudshift', zone='hand')
                growth = self.add(engine, 'Giant Growth', zone='hand')
                self.assert_original_strict(session, source)
                offered = self.ready(session, source, {'R': 1, 'G': 2, 'C': 8, 'W': 2})
                self.checkpoint(session)
                accepted = session.act('pilot:A', {'action_id': offered['id'], 'pay': 'auto'})
                self.assertTrue(accepted.ok, accepted.summary)
                self.resolve(session)
                self.replay(session)
                self.start_source_combat(session)
                self.checkpoint(session)
                before = authoritative_state_hash(session.state)
                denied = session.act('pilot:D', {'action_id': 'attack', 'attackers': {source.ref: 'B'}})
                self.assertFalse(denied.ok)
                self.assertEqual(before, authoritative_state_hash(session.state))
                accepted = session.act('pilot:A', {'action_id': 'attack', 'attackers': {source.ref: 'B'}})
                self.assertTrue(accepted.ok, accepted.summary)
                self.assertEqual(1, sum(item.source_object_id == source.object_id for item in engine.state.stack))
                session = self.replay(session, load=True)
                engine = session.engine
                if blink_source:
                    old = engine.state.cards[source.object_id].logical_object_id
                    actions = session.packet('pilot:A', full=True)['decision']['ctx']['legal']['actions']
                    offered = next(a for a in actions if a.get('card') == blink.ref)
                    accepted = session.act('pilot:A', {'action_id': offered['id'], 'targets': [source.ref], 'pay': 'auto'})
                    self.assertTrue(accepted.ok, accepted.summary)
                    self.resolve(session)
                    self.assertNotEqual(old, engine.state.cards[source.object_id].logical_object_id)
                else:
                    actions = session.packet('pilot:A', full=True)['decision']['ctx']['legal']['actions']
                    offered = next(a for a in actions if a.get('card') == growth.ref)
                    accepted = session.act('pilot:A', {'action_id': offered['id'], 'targets': [giant.ref], 'pay': 'auto'})
                    self.assertTrue(accepted.ok, accepted.summary)
                    self.resolve(session)
                self.assertEqual(0 if blink_source else 7, engine._numeric_stat(source.object_id, 'power'))
                self.assertEqual(4 if blink_source else 7, engine._numeric_stat(giant.object_id, 'power'))
                projected = json.dumps(session.projector._snapshot('pilot:D'), sort_keys=True)
                for seat in 'ABC':
                    for object_id in engine.state.players[seat].zones['hand']:
                        self.assertNotIn(engine.state.cards[object_id].ref, projected)
                self.replay(session)

    def test_original_root_spider_block_adds_first_strike_to_only_source_and_replays(self):
        session = self.session(311013)
        engine = session.engine
        source = self.add(engine, 'Root Spider', zone='hand')
        other = self.add(engine, 'Generic Bound Body', ref='source-pronoun-other')
        attacker = self.add(engine, 'Generic Bound Body', seat='B', ref='source-pronoun-attacker')
        self.assert_original_strict(session, source)
        offered = self.ready(session, source, {'G': 1, 'C': 3})
        self.checkpoint(session)
        accepted = session.act('pilot:A', {'action_id': offered['id'], 'pay': 'auto'})
        self.assertTrue(accepted.ok, accepted.summary)
        self.resolve(session)
        self.replay(session)
        self.start_source_combat(session, active='B')
        self.checkpoint(session)
        accepted = session.act('pilot:B', {'action_id': 'attack', 'attackers': {attacker.ref: 'A'}})
        self.assertTrue(accepted.ok, accepted.summary)
        for _ in range(30):
            if session.state.pending_decision.kind == 'combat.blockers':
                break
            accepted = session.act(session.pending_principals()[0], {'action_id': 'pass'})
            self.assertTrue(accepted.ok, accepted.summary)
        before = authoritative_state_hash(session.state)
        denied = session.act('pilot:C', {'action_id': 'block', 'blocks': {source.ref: attacker.ref}})
        self.assertFalse(denied.ok)
        self.assertEqual(before, authoritative_state_hash(session.state))
        accepted = session.act('pilot:A', {'action_id': 'block', 'blocks': {source.ref: attacker.ref}})
        self.assertTrue(accepted.ok, accepted.summary)
        session = self.replay(session, load=True)
        self.resolve(session)
        engine = session.engine
        self.assertEqual(3, engine._numeric_stat(source.object_id, 'power'))
        self.assertEqual(2, engine._numeric_stat(other.object_id, 'power'))
        self.assertIn('first strike', [k.casefold() for k in engine._effective_card_data(engine.state.cards[source.object_id])['keywords']])
        self.assertNotIn('first strike', [k.casefold() for k in engine._effective_card_data(engine.state.cards[other.object_id])['keywords']])
        self.replay(session)

    def test_source_body_normalization_omission_mutant_is_killed_by_original_firstblade(self):
        c=self.db.lookup('Viashino Firstblade')
        with patch('quorune.compiler.source_self_effect_templates.normalized_source_result_body',return_value=None):
            ir=compile_oracle_card(c,capability_registry=self.registry)
            with self.assertRaises(AssertionError):self.assertEqual('exact',ir.status)


class OtherCreatureGrowthTests(InheritedNativeFixture, unittest.TestCase):
    """A single resolution-time maximum applies to both stats of the original creature."""

    TUYA = "Tuya Bearclaw"
    MUSCLE = "Freelance Muscle"

    @classmethod
    def setUpClass(cls):
        from fixture_db_support import write_fixture_card_subset

        cls.temporary = tempfile.TemporaryDirectory()
        folder = Path(cls.temporary.name)
        common = {
            "layout": "normal", "loyalty": None, "defense": None, "keywords": [], "faces": [], "produced_mana": [],
        }
        formats = {
            "alchemy": "not_legal", "commander": "legal", "duel": "legal", "future": "not_legal",
            "legacy": "legal", "oathbreaker": "legal",
            "oldschool": "not_legal", "pauper": "not_legal", "paupercommander": "not_legal", "penny": "not_legal",
            "predh": "not_legal", "premodern": "not_legal", "standard": "not_legal",
            "standardbrawl": "not_legal", "vintage": "legal",
        }
        tuya = "63e8ac70-0ec3-4bef-832f-e3f4c8a692ad"
        ruling = {"oracle_id": tuya, "source": "wotc", "published_at": "2020-11-10"}
        fixture = folder / "other-creatures.json"
        fixture.write_text(json.dumps({
            "schema_version": 1,
            "source": "pinned Oracle 0ec26cce4105ca96083453d98cfa50974b149de096aeb276f4844394bfd9a813",
            "cards": [
                {**common, "name": cls.TUYA, "oracle_id": tuya, "mana_cost": "{1}{R}{G}", "cmc": 3.0,
                 "type_line": "Legendary Creature — Human Warrior", "power": "2", "toughness": "2",
                 "colors": ["G", "R"], "color_identity": ["G", "R"], "released_at": "2020-11-20",
                 "legalities": {**formats, "brawl": "not_legal", "competitivebrawl": "not_legal",
                                "modern": "not_legal", "pioneer": "not_legal", "gladiator": "not_legal",
                                "historic": "not_legal", "timeless": "not_legal", "tlr": "legal"},
                 "oracle_text": "Whenever Tuya Bearclaw attacks, it gets +X/+X until end of turn, "
                                "where X is the greatest power among other creatures you control."},
                {**common, "name": cls.MUSCLE, "oracle_id": "8a749efc-e333-448e-8652-2dc4e6633e6b",
                 "mana_cost": "{4}{G}", "cmc": 5.0, "type_line": "Creature — Rhino Warrior",
                 "power": "4", "toughness": "4", "colors": ["G"], "color_identity": ["G"],
                 "released_at": "2022-04-29", "legalities": {**formats, "brawl": "legal", "competitivebrawl": "legal",
                                                           "modern": "legal", "pioneer": "legal",
                                                           "gladiator": "legal", "historic": "legal",
                                                           "timeless": "legal", "tlr": "not_legal"},
                 "oracle_text": "Whenever this creature attacks or blocks, it gets +X/+X until end of turn, "
                                "where X is the greatest power and/or toughness among other creatures you control."},
            ],
            "rulings": [
                {**ruling, "comment": "Once the ability resolves and the bonus is applied, that bonus won't change, "
                                      "even if the greatest power among other creatures you control does."},
                {**ruling, "comment": "The value of X is calculated as Tuya Bearclaw's ability resolves. If you control "
                                      "no other creatures at that time or if the greatest power among other creatures "
                                      "you control is 0 or less, X will be 0."},
            ],
        }), encoding="utf-8")
        support = {
            "bound-effect-program-cards.json": {
                "Generic Bound Commander", "Generic Bound Plains", "Generic Bound Body", "Generic Bound Growth",
                "Forest", "Grizzly Bears", "Unsummon",
            },
            "fixed-direct-phasing-cards.json": {"Cloudshift", "Reality Ripple", "Island"},
            "fixed-emblem-event-cards.json": {"Mountain", "Plains", "Fervor"},
            "controlled-land-mana-value-search-cards.json": {"Giant Growth"},
            "combat-damage-dealer-recipient-control-cards.json": {"Word of Seizing"},
            "untapped-target-tap-and-controller-power-damage-cards.json": {"Goblin Piker"},
            "declared-attacker-keyword-grants-cards.json": {"Disfigure"},
            "announced-x-public-damage-set-cards.json": {"Swamp"},
            "rampage-cards.json": {"Wall of Omens"},
        }
        pieces = [write_fixture_card_subset(ROOT / "tests/fixtures", folder, filename, names)
                  for filename, names in support.items()]
        database = folder / "other-creatures.sqlite3"
        build_fixture_database([fixture, *pieces], database)
        finish_bound_native_database(cls, database, deck_name="Other creature growth")

    def _lands(self, game, name, count, *, seat="A"):
        for index in range(count):
            self.add(game.engine, name, seat=seat, ref=f"{seat}-{name}-{index}")

    def _stats(self, game, source):
        return tuple(game.engine._numeric_stat(source.object_id, field) for field in ("power", "toughness"))

    def test_other_creature_growth_excludes_only_the_sealed_incarnation_and_keeps_signed_values(self):
        from dataclasses import replace
        from types import SimpleNamespace
        from quorune.scalar_effect_amount_model import ScalarEffectAmountSpec
        from quorune.scalar_effect_amounts import resolve_scalar_effect_amount
        from quorune.characteristic_evaluation import type_parts
        from quorune.compiler.public_characteristic_aggregates import other_creature_growth_amount
        from quorune.continuous_effect_model import ContinuousObjectIdentity
        from quorune.model import CardInstance
        from quorune.public_characteristic_aggregates import current_public_characteristic_aggregate

        source = CardInstance("body", "body-ref", "fixture:body", "Source", "A", "A", "battlefield")
        other = CardInstance("other", "other-ref", "fixture:other", "Ally", "A", "A", "battlefield")
        identity = ContinuousObjectIdentity(source.object_id, source.logical_object_id)
        values = {source.object_id: ("8", "9"), other.object_id: ("-2", "3")}

        def current(card):
            power, toughness = values[card.object_id]
            return {"type_line": "Creature — Wolf", "power": power, "toughness": toughness,
                    "mana_value": 2, "colors": [], "keywords": []}

        host = SimpleNamespace(state=SimpleNamespace(cards={c.object_id: c for c in (source, other)},
                                                    players={"A": object()}),
                               _effective_card_data=current, _type_parts=type_parts)
        for phrase, signed, reentered in (("power", -2, 8), ("power and/or toughness", 3, 9)):
            with self.subTest(phrase=phrase):
                spec = other_creature_growth_amount(f"the greatest {phrase} among other creatures you control")
                self.assertEqual(spec, ScalarEffectAmountSpec.from_dict(spec.to_dict()))
                aggregate = spec.aggregate
                with self.assertRaises(ValueError):
                    current_public_characteristic_aggregate(host, "A", aggregate)
                for change in ({"schema_version": True}, {"schema_version": 5}, {"characteristic": "toughness"},
                               {"reduction": "sum"}, {"controller_relation": "any"},
                               {"query": replace(aggregate.query, token=True)}):
                    with self.assertRaises(ValueError):
                        replace(aggregate, **change)
                self.assertEqual(signed, current_public_characteristic_aggregate(
                    host, "A", aggregate, excluded_source=identity,
                ))
                item = SimpleNamespace(controller="A", source_object_id=source.object_id,
                                       context={"source_logical_object_id": identity.logical_object_id})
                self.assertEqual(max(0, signed), resolve_scalar_effect_amount(host, spec.to_dict(), item))
                returned = replace(source, zone_change_counter=source.zone_change_counter + 2)
                host.state.cards[source.object_id] = returned
                self.assertEqual(reentered, resolve_scalar_effect_amount(host, spec.to_dict(), item))
                host.state.cards[source.object_id] = source
        values[other.object_id] = ("2", None)
        with self.assertRaises(ValueError):
            current_public_characteristic_aggregate(host, "A", aggregate, excluded_source=identity)

    def test_original_trigger_subscriptions_and_scalar_authority(self):
        from dataclasses import replace
        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.rules.event_subscriptions import FixedEventSubscriptionSet
        from quorune.scalar_effect_amount_model import ScalarEffectAmountSpec

        game = self.session(311040)
        for name, characteristic in ((self.TUYA, "power"), (self.MUSCLE, "power_or_toughness")):
            with self.subTest(name=name):
                card = self.db.lookup(name, fuzzy=False)
                source = self.add(game.engine, name, zone="hand")
                self.assert_closed(game, source)
                ir = compile_oracle_card(card, capability_registry=self.registry, capability_profile="commander_review")
                self.assertEqual("exact", ir.status, ir.material_residuals)
                self.assertFalse(ir.material_residuals)
                node, = ir.faces[0].nodes
                self.assertEqual(card.oracle_text, node.text)
                self.assertEqual("creature.attacks", node.event)
                self.assertIsNone(node.target_schema)
                condition = {"field": "card", "op": "eq", "value": "$source.ref"}
                if name == self.MUSCLE:
                    events = FixedEventSubscriptionSet.from_condition(node.event_condition).subscriptions
                    self.assertEqual([("creature.attacks", condition), ("creature.blocks", condition)],
                                     [(row.event, row.condition) for row in events])
                else:
                    self.assertEqual(condition, node.event_condition)
                effect, = node.effects
                self.assertEqual("$source.zone_object", effect["card"])
                self.assertEqual(effect["power"], effect["toughness"])
                spec = ScalarEffectAmountSpec.from_dict(effect["power"])
                self.assertTrue(spec.binding_id)
                self.assertEqual((7, characteristic, "maximum", True), (
                    spec.aggregate.schema_version, spec.aggregate.characteristic,
                    spec.aggregate.reduction, spec.aggregate.excludes_source,
                ))
                program, = (p for p in game.engine.semantics.programs_for_oracle(card.oracle_id)
                            if p.ability_id.startswith("trigger:"))
                self.assertEqual("trusted", program.trust_level)
                self.assertFalse(program.requires_arbiter)
                self.assert_shared_capability_required(
                    card.oracle_id, "continuous.resolution.fixed_source_characteristics_until_end_of_turn",
                )
                for owner in ("quantity_expression.public_characteristic_aggregate",
                              "quantity_expression.scalar_effect_amount"):
                    self.assertIn(owner, program.capability_dependencies)
                    deps = [key for key in program.capability_dependencies if key != owner]
                    stripped = replace(program, capability_dependencies=deps,
                                       capability_closure=self.registry.closure(deps, profile="commander_review").to_dict())
                    result = bind_semantic_program_runtime(stripped, capability_registry=self.registry,
                                                           profile="commander_review")
                    self.assertFalse(result["strict"])
                    self.assertIn("capability:undeclared_runtime_dependency:" + owner, result["blockers"])
                for text in (card.oracle_text.replace("other creatures", "other attacking creatures"),
                             card.oracle_text.replace("you control", "an opponent controls"),
                             card.oracle_text.replace("it gets", "target creature gets")):
                    adjacent = compile_oracle_card(replace(card, oracle_text=text), capability_registry=self.registry,
                                                   capability_profile="commander_review")
                    self.assertTrue(adjacent.material_residuals, text)

    def test_paid_attack_reads_the_live_maximum_once_then_expires_at_cleanup(self):
        for index, (name, base, bonus) in enumerate(((self.TUYA, 2, 5), (self.MUSCLE, 4, 9))):
            with self.subTest(name=name):
                game = self.session(311041 + index)
                for oid in tuple(game.state.players["A"].zones["hand"][4:]):
                    game.engine.move_card(oid, "library", log=False)
                source = self.add(game.engine, name, zone="hand")
                body = self.add(game.engine, "Generic Bound Body")
                self.add(game.engine, "Fervor")
                growth = self.add(game.engine, "Giant Growth", zone="hand")
                phase = self.add(game.engine, "Reality Ripple", seat="C", zone="hand")
                secret = self.add(game.engine, "Generic Bound Growth", seat="D", zone="hand", ref="growth-private")
                self._lands(game, "Forest", 5)
                self._lands(game, "Mountain", 1)
                self._lands(game, "Island", 2, seat="C")
                scenario.prepare_checkpoint(self, game, source)
                self.cast_for(game, "A", source)
                self.assertIsNone(self.resolve(game))
                self.attack(game, [(source, "B")])
                self.assertEqual(1, self.trigger_count(game, source))
                self.cast_for(game, "A", growth, [body.ref])
                self.resolve_top(game)
                self.assertEqual((5, 9), self._stats(game, body))
                game = self.replay(game, load=True)
                self.assertIsNone(self.resolve(game))
                self.assertEqual((base + bonus,) * 2, self._stats(game, source))
                self.cast_for(game, "C", phase, [body.ref])
                self.assertIsNone(self.resolve(game))
                self.assertTrue(game.state.cards[body.object_id].phased_out)
                self.assertEqual((base + bonus,) * 2, self._stats(game, source))
                self.assertNotIn(secret.ref, json.dumps(game.packet("pilot:B", full=True)))
                turn = game.state.turn_sequence
                self.until(game, lambda s: s.state.turn_sequence > turn)
                self.assertEqual((base, base), self._stats(game, source))
                self.assertEqual(40 - base - bonus, game.state.players["B"].life)
                self.replay(game, load=True)

    def test_last_other_creature_leaves_or_has_nonpositive_power(self):
        for index, (name, base, removal) in enumerate(((self.TUYA, 2, "Unsummon"),
                                                      (self.TUYA, 2, "Disfigure"),
                                                      (self.MUSCLE, 4, "Unsummon"))):
            with self.subTest(name=name, response=removal):
                game = self.session(311044 + index)
                source = self.add(game.engine, name)
                source.acquired_control_turn_count = -1
                body = self.add(game.engine, "Wall of Omens" if removal == "Disfigure" else "Generic Bound Body")
                foreign = self.add(game.engine, "Grizzly Bears", seat="C")
                foreign.counters["+1/+1"] = 10
                reply = self.add(game.engine, removal, seat="C", zone="hand")
                self._lands(game, "Swamp" if removal == "Disfigure" else "Island", 1, seat="C")
                scenario.prepare_checkpoint(self, game, source)
                self.attack(game, [(source, "B")])
                self.cast_for(game, "C", reply, [body.ref])
                self.resolve_top(game)
                if removal == "Disfigure":
                    self.assertEqual((-2, 2), self._stats(game, body))
                else:
                    self.assertEqual("hand", game.state.cards[body.object_id].zone)
                self.assertIsNone(self.resolve(game))
                self.assertEqual((base, base), self._stats(game, source))
                self.replay(game, load=True)

    def test_control_change_keeps_trigger_controller_and_blink_loses_source(self):
        for index, (name, base, bonus) in enumerate(((self.TUYA, 2, 2), (self.MUSCLE, 4, 6))):
            for blink in (False, True):
                with self.subTest(name=name, blink=blink):
                    game = self.session(311048 + 2 * index + blink)
                    source = self.add(game.engine, name)
                    source.acquired_control_turn_count = -1
                    identity = source.logical_object_id
                    self.add(game.engine, "Generic Bound Body")
                    foreign = self.add(game.engine, "Grizzly Bears", seat="C")
                    foreign.counters["+1/+1"] = 10
                    actor = "A" if blink else "C"
                    response = self.add(game.engine, "Cloudshift" if blink else "Word of Seizing", zone="hand", seat=actor)
                    self._lands(game, "Plains" if blink else "Mountain", 1 if blink else 5, seat=actor)
                    scenario.prepare_checkpoint(self, game, source, response)
                    self.attack(game, [(source, "B")])
                    self.cast_for(game, actor, response, [source.ref])
                    self.resolve_top(game)
                    current = game.state.cards[source.object_id]
                    self.assertEqual(blink, current.logical_object_id != identity)
                    self.assertEqual(actor, current.controller)
                    self.assertEqual("A", game.state.stack[-1].controller)
                    game = self.replay(game, load=True)
                    self.assertIsNone(self.resolve(game))
                    self.assertEqual((base if blink else base + bonus,) * 2, self._stats(game, source))
                    self.replay(game, load=True)

    def test_blocking_compares_power_against_toughness_and_excludes_the_blocker(self):
        from runtime_assertion_support import assert_rejected_action_preserves_state_hash

        for counters in (0, 3):
            with self.subTest(counters=counters):
                game = self.session(311052 + counters)
                attacker = self.add(game.engine, "Grizzly Bears")
                attacker.acquired_control_turn_count = -1
                blocker = self.add(game.engine, self.MUSCLE, seat="B")
                ally = self.add(game.engine, "Goblin Piker", seat="B")
                if counters:
                    ally.counters["+1/+1"] = counters
                scenario.prepare_checkpoint(self, game, blocker)
                self.attack(game, [(attacker, "B")])
                self.assertEqual(0, self.trigger_count(game, blocker))
                self.until(game, lambda s: s.state.pending_decision.kind == "combat.blockers")
                command = {"action_id": "block", "blocks": {blocker.ref: attacker.ref}}
                assert_rejected_action_preserves_state_hash(self, game, "pilot:C", command)
                scenario.accepted_action(self, game.act, "pilot:B", command)
                self.assertEqual(1, self.trigger_count(game, blocker))
                game = self.replay(game, load=True)
                self.assertIsNone(self.resolve(game))
                self.assertEqual((6 + counters,) * 2, self._stats(game, blocker))
                self.replay(game, load=True)


_ATTACKING_COLOR_CARDS = {
    "schema_version": 1,
    "source": "pinned Oracle 0ec26cce4105ca96083453d98cfa50974b149de096aeb276f4844394bfd9a813",
    "cards": [
        {
            "oracle_id": "e758aecd-6ce1-42f6-9716-32871e3bfa41",
            "name": "Agrus Kos, Wojek Veteran", "mana_cost": "{3}{R}{W}",
            "type_line": "Legendary Creature — Human Soldier",
            "oracle_text": "Whenever Agrus Kos attacks, attacking red creatures get +2/+0 and attacking white creatures get +0/+2 until end of turn.",
            "power": "3", "toughness": "3", "loyalty": None, "defense": None,
            "layout": "normal", "released_at": "2005-10-07", "cmc": 5.0,
            "colors": ["R", "W"], "color_identity": ["R", "W"], "keywords": [], "produced_mana": [], "faces": [],
            "legalities": {
                "alchemy": "not_legal", "brawl": "not_legal", "commander": "legal", "competitivebrawl": "not_legal",
                "duel": "legal", "future": "not_legal", "gladiator": "not_legal", "historic": "not_legal",
                "legacy": "legal", "modern": "legal", "oathbreaker": "legal", "oldschool": "not_legal",
                "pauper": "not_legal", "paupercommander": "not_legal", "penny": "legal", "pioneer": "not_legal",
                "predh": "legal", "premodern": "not_legal", "standard": "not_legal", "standardbrawl": "not_legal",
                "timeless": "not_legal", "tlr": "not_legal", "vintage": "legal",
            },
        },
        {
            "oracle_id": "754d5009-7887-4293-b554-b3decddb33f7",
            "name": "Glorious Charge", "mana_cost": "{1}{W}",
            "type_line": "Instant",
            "oracle_text": "Creatures you control get +1/+1 until end of turn.",
            "power": None, "toughness": None, "loyalty": None, "defense": None,
            "layout": "normal", "released_at": "2009-07-17", "cmc": 2.0,
            "colors": ["W"], "color_identity": ["W"], "keywords": [], "produced_mana": [], "faces": [],
            "legalities": {
                "alchemy": "not_legal", "brawl": "not_legal", "commander": "legal", "competitivebrawl": "not_legal",
                "duel": "legal", "future": "not_legal", "gladiator": "not_legal", "historic": "not_legal",
                "legacy": "legal", "modern": "legal", "oathbreaker": "legal", "oldschool": "not_legal",
                "pauper": "legal", "paupercommander": "legal", "penny": "legal", "pioneer": "not_legal",
                "predh": "legal", "premodern": "not_legal", "standard": "not_legal", "standardbrawl": "not_legal",
                "timeless": "not_legal", "tlr": "legal", "vintage": "legal",
            },
        },
    ],
    "rulings": [
        {
            "oracle_id": "e758aecd-6ce1-42f6-9716-32871e3bfa41",
            "published_at": "2005-10-01", "source": "wotc",
            "comment": "Attacking creatures (including Agrus Kos) that are both red and white get +2/+2 until end of turn.",
        },
        {
            "oracle_id": "754d5009-7887-4293-b554-b3decddb33f7",
            "published_at": "2009-10-01", "source": "wotc",
            "comment": "Glorious Charge affects only creatures you control at the time it resolves. It won’t affect creatures that come under your control later in the turn. It won’t affect permanents that become creatures later in the turn.",
        },
    ],
}


@bind_witness_methods(OtherCreatureGrowthTests, "_stats", "_lands")
class AttackingColorBonusTests(InheritedNativeFixture, unittest.TestCase):
    SOURCE = "Agrus Kos, Wojek Veteran"
    CHARGE = "Glorious Charge"

    @classmethod
    def setUpClass(cls):
        from fixture_db_support import write_fixture_card_subset

        cls.temporary = tempfile.TemporaryDirectory()
        folder = Path(cls.temporary.name)
        fixtures = ROOT / "tests/fixtures"
        shared = json.loads((fixtures / "shared-card-records.json").read_bytes())["cards"]
        names = ("Island", "Plains", "Mountain", "Fervor", "Goblin Piker", "Savannah Lions", "Grizzly Bears",
                 "Viashino Firstblade", "Memnite", "Cloudshift", "Act of Treason", "Mishra's Factory")
        source = folder / "attacking-colors.json"
        source.write_text(json.dumps({
            **_ATTACKING_COLOR_CARDS, "cards": [*_ATTACKING_COLOR_CARDS["cards"], *(shared[n] for n in names)],
        }), encoding="utf-8")
        support = {
            "bound-effect-program-cards.json": {"Generic Bound Commander", "Generic Bound Plains", "Unsummon"},
            "target-choice-color-cards.json": {"Distorting Lens"},
            "attacking-token-result-cards.json": {"Skyknight Vanguard"},
        }
        parts = [write_fixture_card_subset(fixtures, folder, filename, names) for filename, names in support.items()]
        path = folder / "attacking-colors.sqlite3"
        build_fixture_database([source, *parts], path)
        finish_bound_native_database(cls, path, deck_name="Attacking colors")

    def _ready(self, game, name, **kwargs):
        card = self.add(game.engine, name, **kwargs)
        card.acquired_control_turn_count = -1
        return card

    def test_legal_pass_resolves_the_original_attack_once_and_cleanup_expires_both_bonuses(self):
        game = self.session(508367)
        game.state.config.semantic_policy = "trusted_only"
        source = self._ready(game, self.SOURCE)
        scenario.prepare_checkpoint(self, game)
        self.attack(game, [(source, "B")])
        self.assertEqual(1, self.trigger_count(game, source))
        self.assertEqual((3, 3), self._stats(game, source))
        self.assertIsNone(self.resolve(game))
        self.assertEqual((5, 5), self._stats(game, source))
        self.assert_closed(game, source)
        game = self.replay(game, load=True)
        self.until(game, lambda s: s.state.step == "end_combat")
        self.assertEqual(35, game.state.players["B"].life)
        self.assertEqual((5, 5), self._stats(game, source))
        self.until(game, lambda s: s.state.active_player == "B")
        self.assertEqual((3, 3), self._stats(game, source))
        self.replay(game, load=True)

    def test_paid_source_counts_each_attacking_color_once_across_defenders(self):
        game = self.session(508368)
        source = self.add(game.engine, self.SOURCE, zone="hand")
        red = self._ready(game, "Goblin Piker")
        white = self._ready(game, "Savannah Lions")
        dual = self._ready(game, "Viashino Firstblade")
        green = self._ready(game, "Grizzly Bears")
        idle = self.add(game.engine, "Viashino Firstblade", ref="idle")
        enemy = self.add(game.engine, "Goblin Piker", ref="enemy", seat="B")
        secret = self.add(game.engine, "Unsummon", seat="C", zone="hand", ref="private-response")
        self.add(game.engine, "Fervor")
        self._lands(game, "Mountain", 2)
        self._lands(game, "Plains", 3)
        scenario.prepare_checkpoint(self, game, source)
        self.cast_for(game, "A", source)
        self.assertIsNone(self.resolve(game))
        self.attack(game, [(source, "B"), (red, "B"), (white, "C"), (dual, "D"), (green, "D")])
        trigger, = game.state.stack
        self.assertEqual((source.object_id, "creature.attacks", []),
                         (trigger.source_object_id, trigger.context["event"], trigger.targets))
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual([(5, 5), (4, 1), (2, 3), (4, 4), (2, 2), (2, 2), (2, 1)],
                         [self._stats(game, c) for c in (source, red, white, dual, green, idle, enemy)])
        self.assertNotIn(secret.ref, json.dumps(game.packet("pilot:B", full=True)))
        self.until(game, lambda s: s.state.active_player == "B")
        self.assertEqual([31, 38, 34], [game.state.players[seat].life for seat in "BCD"])
        self.assertEqual([(3, 3), (2, 1), (2, 1), (2, 2)],
                         [self._stats(game, c) for c in (source, red, white, dual)])
        self.replay(game, load=True)

    def _color(self, game, lens, target, color):
        from runtime_assertion_support import assert_rejected_action_preserves_state_hash as reject

        self.priority(game, "A")
        rows = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        offer, = (row for row in rows if row["id"].startswith("activate:" + lens.ref + ":"))
        scenario.accepted_action(self, game.act, "pilot:A",
                                 {"action_id": offer["id"], "targets": [target.ref], "pay": "auto"})
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        command = {"action_id": "choose", "choice": color}
        reject(self, game, "pilot:D", command)
        reject(self, game, "pilot:A", {**command, "choice": "C"})
        scenario.accepted_action(self, game.act, "pilot:A", command)
        self.assertEqual({color}, set(game.engine._effective_card_data(game.state.cards[target.object_id])["colors"]))

    def test_new_color_in_response_is_locked_and_removed_or_returned_source_stays_out(self):
        for index, blink in enumerate((False, True)):
            with self.subTest(blink=blink):
                game = self.session(508369 + index)
                source = self._ready(game, self.SOURCE)
                recipient = self._ready(game, "Memnite")
                lenses = [self.add(game.engine, "Distorting Lens", ref=f"lens-{j}") for j in range(2)]
                spell = self.add(game.engine, "Cloudshift" if blink else "Unsummon", zone="hand")
                self._lands(game, "Plains" if blink else "Island", 1)
                scenario.prepare_checkpoint(self, game, source, spell, lenses[0])
                self.attack(game, [(source, "B"), (recipient, "C")])
                original = game.state.cards[source.object_id].logical_object_id
                self.cast_for(game, "A", spell, [source.ref])
                self.resolve_top(game)
                current = game.state.cards[source.object_id]
                self.assertEqual("battlefield" if blink else "hand", current.zone)
                self.assertNotEqual(original, current.logical_object_id)
                self.assertNotIn(source.object_id, game.state.combat.attackers)
                self._color(game, lenses[0], recipient, "R")
                self.assertEqual(1, self.trigger_count(game, source))
                game = self.replay(game, load=True)
                self.assertIsNone(self.resolve(game))
                self.assertEqual((3, 1), self._stats(game, recipient))
                if blink:
                    self.assertEqual((3, 3), self._stats(game, source))
                self._color(game, lenses[1], recipient, "W")
                self.assertEqual((3, 1), self._stats(game, recipient))
                self.replay(game, load=True)

    def test_attacking_token_gets_toughness_only_if_it_enters_before_the_bonus(self):
        from runtime_assertion_support import assert_rejected_action_preserves_state_hash as reject

        for index, token_first in enumerate((True, False)):
            with self.subTest(token_first=token_first):
                game = self.session(508371 + index)
                source = self._ready(game, self.SOURCE)
                vanguard = self._ready(game, "Skyknight Vanguard")
                scenario.prepare_checkpoint(self, game, source, vanguard)
                self.until(game, lambda s: s.state.pending_decision.kind == "combat.attackers")
                command = {"action_id": "attack", "attackers": {source.ref: "B", vanguard.ref: "C"}}
                scenario.accepted_action(self, game.act, "pilot:A", command)
                self.assertEqual("trigger.order", game.state.pending_decision.kind)
                refs = {item.get("source_object_id"): item.ref for batch in game.state.pending_trigger_batches
                        for item in batch.items}
                order = [refs[source.object_id], refs[vanguard.object_id]]
                if not token_first:
                    order.reverse()
                scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "order", "triggers": order})
                self.assertEqual(order, [t.ref for t in game.state.stack])
                self.assertEqual("semantic.choice", self.resolve(game).kind)
                game = self.replay(game, load=True)
                schema = game.state.pending_decision.payload_by_actor["A"]["legal_actions"][0]["choice_schema"]
                ref, = schema["legal_refs"]
                reject(self, game, "pilot:A", {"action_id": "choose", "attacking": {ref: "A"}})
                scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "choose", "attacking": {ref: "D"}})
                self.assertIsNone(self.resolve(game))
                soldier, = (c for c in game.state.cards.values() if c.is_token and c.zone == "battlefield")
                self.assertEqual("D", soldier.attacking)
                self.assertEqual((1, 3 if token_first else 1), self._stats(game, soldier))
                self.assertEqual((3, 4), self._stats(game, vanguard))
                self.until(game, lambda s: s.state.active_player == "B")
                self.assertEqual((1, 1), self._stats(game, soldier))
                self.assertEqual((1, 2), self._stats(game, vanguard))
                self.replay(game, load=True)

    def test_charge_excludes_later_control_and_animation_and_idle_source_does_not_trigger(self):
        game = self.session(508373)
        source = self._ready(game, self.SOURCE)
        attacker = self._ready(game, "Goblin Piker")
        opposing = self.add(game.engine, "Savannah Lions", seat="B")
        factory = self.add(game.engine, "Mishra's Factory")
        charge = self.add(game.engine, self.CHARGE, zone="hand")
        theft = self.add(game.engine, "Act of Treason", zone="hand")
        self._lands(game, "Mountain", 4)
        self._lands(game, "Plains", 3)
        scenario.prepare_checkpoint(self, game, source, charge, theft, factory)
        self.cast_for(game, "A", charge)
        self.assertIsNone(self.resolve(game))
        self.assertEqual((4, 4), self._stats(game, source))
        self.assertEqual((3, 2), self._stats(game, attacker))
        self.cast_for(game, "A", theft, [opposing.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual("A", game.state.cards[opposing.object_id].controller)
        self.assertEqual((2, 1), self._stats(game, opposing))
        self.priority(game, "A")
        animation, = (ability for ability in game.engine._activated_abilities(game.state.cards[factory.object_id])
                      if "becomes" in ability.effect_text.casefold())
        scenario.accepted_action(self, game.act, "pilot:A",
                                 {"action_id": f"activate:{factory.ref}:{animation.ability_id}", "pay": "auto"})
        self.assertIsNone(self.resolve(game))
        self.assertEqual((2, 2), self._stats(game, factory))
        self.attack(game, [(attacker, "B"), (opposing, "C")])
        self.assertFalse(game.state.stack)
        self.until(game, lambda s: s.state.active_player == "B")
        self.assertEqual((3, 3), self._stats(game, source))
        self.assertEqual((2, 1), self._stats(game, attacker))
        self.assertEqual("B", game.state.cards[opposing.object_id].controller)
        self.replay(game, load=True)

    def test_original_records_and_rulings_and_independent_source_text(self):
        from dataclasses import asdict
        from scripts.build_test_database import _card_payload

        for expected in _ATTACKING_COLOR_CARDS["cards"]:
            card = self.db.lookup(expected["name"], fuzzy=False)
            self.assertEqual(expected, {**_card_payload(card), "faces": list(card.faces)})
            self.assertCountEqual([row for row in _ATTACKING_COLOR_CARDS["rulings"] if row["oracle_id"] == card.oracle_id],
                                  [asdict(row) for row in self.db.rulings(card)])
        original = self.db.lookup(self.SOURCE, fuzzy=False)
        options = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        printed, = compile_oracle_card(original, **options).faces[0].nodes
        for subject in ("this creature", "Generic Query Observer"):
            renamed = query_record(original.oracle_text.replace("Agrus Kos", subject))
            self.assertNotEqual(original.oracle_id, renamed.oracle_id)
            ir = compile_oracle_card(renamed, **options)
            self.assertEqual("exact", ir.status, ir.material_residuals)
            node, = ir.faces[0].nodes
            self.assertEqual("fixed-typed-effect-source-attacks-trigger-v1", node.template_id)
            self.assertEqual((printed.template_id, printed.event, printed.event_condition, printed.effects),
                             (node.template_id, node.event, node.event_condition, node.effects))

    def test_exact_attack_pair_withdraws_each_authority_and_rejects_changed_domains(self):
        from dataclasses import replace
        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.object_predicate import ObjectQuerySpec, PermanentStatePredicateSpec

        game = self.session(508374)
        options = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        for name in (self.CHARGE, self.SOURCE):
            source = self.add(game.engine, name, zone="hand")
            self.assert_closed(game, source)
            card = self.db.lookup(name, fuzzy=False)
            ir = compile_oracle_card(card, **options)
            self.assertEqual("exact", ir.status, ir.material_residuals)
            self.assertFalse(ir.material_residuals)
            node, = ir.faces[0].nodes
            self.assertEqual(card.oracle_text, node.text)
            self.assertIsNone(node.target_schema)
            if name == self.CHARGE:
                self.assertEqual("resolve", node.event)
                bonus, = node.effects
                self.assertEqual((1, 1), (bonus["power"], bonus["toughness"]))
                self.assertEqual(ObjectQuerySpec(zones=("battlefield",), types_all=("creature",), controller="$controller"),
                                 ObjectQuerySpec.from_dict(bonus["predicate"]))
                continue
            self.assertEqual(("creature.attacks", "battlefield"), (node.event, node.active_zone))
            self.assertEqual({"field": "card", "op": "eq", "value": "$source.ref"}, node.event_condition)
            self.assertEqual(2, len(node.effects))
            for effect, color, stats in zip(node.effects, ("R", "W"), ((2, 0), (0, 2)), strict=True):
                query = ObjectQuerySpec(zones=("battlefield",), types_all=("creature",), colors_all=(color,),
                                        state_predicate=PermanentStatePredicateSpec(attacking=True))
                self.assertEqual("modify_all_matching_permanents_until_end_of_turn", effect["op"])
                self.assertEqual(query, ObjectQuerySpec.from_dict(effect["predicate"]))
                self.assertEqual(stats, (effect["power"], effect["toughness"]))
            for before, after in (("attacking red", "blocking red"), ("attacking white", "other attacking white"),
                                  ("end of turn", "your next turn")):
                changed = replace(card, oracle_text=card.oracle_text.replace(before, after))
                self.assertTrue(compile_oracle_card(changed, **options).material_residuals, after)

        def binding(program):
            return bind_semantic_program_runtime(program, capability_registry=self.registry, profile="commander_review")

        program, = (p for p in game.engine.semantics.programs_for_oracle(source.oracle_id)
                    if p.event == "creature.attacks")
        self.assertEqual("trusted", program.trust_level)
        self.assertFalse(program.requires_arbiter)
        expected = {"trigger.event.normalized_self_attack", "trigger.effect.fixed_event", "trigger.placement.apnap",
                    "state_query.permanent.public_state_predicate", "resolution.effect_program.closed_components",
                    "continuous.resolution.fixed_characteristics_until_end_of_turn"}
        self.assertLessEqual(expected, set(program.capability_dependencies))
        self.assertEqual(set(program.capability_dependencies), set(binding(program)["required_registered_capabilities"]))
        for missing in program.capability_dependencies:
            with self.subTest(missing=missing):
                kept = [cap for cap in program.capability_dependencies if cap != missing]
                closure = self.registry.closure(kept, profile="commander_review")
                stripped = replace(program, capability_dependencies=kept, capability_closure=closure.to_dict(),
                                   provenance={**program.provenance, "capability_closure_fingerprint": closure.fingerprint})
                result = binding(stripped)
                self.assertFalse(result["strict"])
                self.assertIn("capability:undeclared_runtime_dependency:" + missing, result["blockers"])
                self.assertNotIn("capability:closure_binding_mismatch", result["blockers"])
        red, white = program.effects
        for changed in (
            replace(program, event_condition=None), replace(program, event="creature.blocks"),
            replace(program, effects=[white, red]),
            replace(program, effects=[red]), replace(program, effects=[red, {**white, "toughness": 1}]),
            replace(program, effects=[{**red, "predicate": {**red["predicate"], "controller": "$controller"}}, white]),
        ):
            self.assertFalse(binding(changed)["strict"])


if __name__=='__main__':unittest.main()
