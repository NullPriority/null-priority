from __future__ import annotations

import scenario_protocol_fixture as scenario
from tests.engine_card_fixture_support import bind_witness_methods
"""Pinned CR122.6/603.2c: committed quantities and counter multiplicity."""

from dataclasses import replace
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from common import ROOT
from fixture_db_support import write_fixture_card_subset
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition,DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database
from test_qualified_zone_event_queries import query_record
import test_bound_effect_programs as witnesses
from native_database_fixture import native_database_teardown, finish_bound_native_database


class CounterPlacementEventCompilerTests(unittest.TestCase):
    def test_counter_occurrence_producer_reads_actual_counts_and_rejects_stale_identity(self):
        from types import SimpleNamespace
        from quorune.counter_placement_events import capture_counter_placement_occurrences
        card=SimpleNamespace(object_id='body',logical_object_id='body@1',ref='BODY',zone='battlefield',controller='B',owner='C',object_kind='card',zone_change_counter=1)
        host=SimpleNamespace(active_seats=['A','B','C'],state=SimpleNamespace(cards={'body':card}),_effective_card_data=lambda c:{'type_line':'Creature — Human','power':'2','toughness':'3','colors':['G'],'mana_value':2})
        def event(amount,identity='body@1'):
            return SimpleNamespace(kind='counter.place',children=(),affected_object=SimpleNamespace(object_id='body'),
                event_id='placement1',payload={'amount':amount,'requested_amount':1,'counter_name':'+1/+1','placing_player':'A','target_logical_object_id':identity})
        occurrence=capture_counter_placement_occurrences(host,(event(4),),reason='Actual replacement amount')[0]
        self.assertEqual(4,occurrence.context['amount']);self.assertEqual('A',occurrence.context['placing_player'])
        self.assertEqual('B',occurrence.context['controller']);self.assertEqual('C',occurrence.context['owner'])
        self.assertEqual((),capture_counter_placement_occurrences(host,(event(0),),reason='Prevented placement'))
        with self.assertRaises(ValueError):capture_counter_placement_occurrences(host,(event(2,'body@0'),),reason='Stale')

    def test_counter_occurrence_compiler_preserves_multiplicity_actor_and_subject(self):
        for text,event in [
            ('Whenever a +1/+1 counter is put on this creature, draw a card.','counter.single_put'),
            ('Whenever one or more +1/+1 counters are put on this creature, draw a card.','counter.put'),
            ('Whenever you put one or more -1/-1 counters on a creature, create a 1/1 green Snake creature token with deathtouch.','counter.put'),
            ('Whenever you put one or more counters on a creature you don\'t control, draw a card.','counter.put'),
            ('Whenever you put a counter on a creature you control, draw a card.', 'counter.single_put'),
            ('Whenever you put one +1/+1 counter on another creature, draw a card.', 'counter.single_put'),
            ('Whenever you put one or more -1/-1 counters on a creature, create that many 1/1 black Insect creature tokens.', 'counter.put'),
            ('Whenever one or more +1/+1 counters are put on another non-Hydra creature you control, put a +1/+1 counter on this creature.','counter.put')]:
            with self.subTest(text=text):
                ir=compile_oracle_card(query_record(text),capability_registry=load_default_capability_registry(),capability_profile='commander_review')
                self.assertEqual('exact',ir.status)
                node=ir.faces[0].nodes[0];self.assertEqual(event,node.event)
                self.assertIn('trigger.event.normalized_counter_placement',node.capability_dependencies)
                self.assertEqual((0,len(text)),(node.span.start,node.span.end))
        ir=compile_oracle_card(query_record("Whenever you put one or more counters on a creature you don't control, draw a card."),capability_registry=load_default_capability_registry())
        conditions=str(ir.faces[0].nodes[0].event_condition)
        self.assertIn('placing_player',conditions);self.assertIn('controller',conditions)

    def test_counter_occurrence_unsupported_threshold_removal_and_aggregation_stay_residual(self):
        from quorune.compiler.counter_placement_event_bindings import counter_placement_event_binding_spec
        for text in ('When the tenth +1/+1 counter is put on this creature, draw a card.',
            'Whenever a time counter is removed from this card while it\'s exiled, draw a card.',
            'Whenever one or more +1/+1 counters are put on this creature for the first time each turn, draw a card.',
            'Whenever you put a +1/+1 counters on a creature, draw a card.',
            'Whenever you put one or more +1/+1 counters on one or more creatures, draw a card.'):
            self.assertIsNone(counter_placement_event_binding_spec(text,card_name='Generic Counter Observer'))
        text='Whenever one or more +1/+1 counters are put on this creature, you win the game.'
        ir=compile_oracle_card(query_record(text),capability_registry=load_default_capability_registry())
        self.assertNotEqual('exact',ir.status)
        for incomplete in ('Whenever you put a +1/+1 counter on a creature, draw that many cards.',
                           'Whenever you put one or more counters on a creature, draw that many cards.'):
            ir = compile_oracle_card(query_record(incomplete), capability_registry=load_default_capability_registry())
            self.assertNotEqual('exact', ir.status)


@bind_witness_methods(witnesses.BoundEffectProgramRuntimeTests, "session", "add", "ready", "checkpoint", "replay")
@bind_witness_methods(InheritedNativeFixture, "prepare", "cast", "assert_closed", "until", "attack")
class CounterPlacementEventRuntimeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary=tempfile.TemporaryDirectory();path=Path(cls.temporary.name)/'events.sqlite3'
        import os
        from scripts.build_test_database import export_fixture

        fixtures = ROOT / "tests/fixtures"
        if pinned := os.environ.get("QUORUNE_PINNED_CARD_DB"):
            observer = path.with_name("pinned-observer.json")
            export_fixture(Path(pinned), observer, [], ["Captain Marvel, Apex Avenger", "Strionic Resonator"])
            sources = [observer]
        else:
            sources = [
                write_fixture_card_subset(fixtures, cls.temporary.name, "pinned-ci-backfill-part-01-cards.json",
                                          {"Captain Marvel, Apex Avenger"}),
                write_fixture_card_subset(fixtures, cls.temporary.name, "event-spell-copy-cards.json",
                                          {"Strionic Resonator"}),
            ]
        sources.extend([
            write_fixture_card_subset(fixtures, cls.temporary.name, "counter-prohibition-cards.json", {"Humble"}),
            write_fixture_card_subset(fixtures, cls.temporary.name, "attacking-player-quantity-cards.json",
                                      {"Giant Spider"}),
        ])
        build_fixture_database([*sources, ROOT/'tests/fixtures/bound-effect-program-cards.json',
            ROOT/'tests/fixtures/counter-replacement-cards.json',ROOT/'tests/fixtures/counter-doubling-cards.json',
            ROOT/'tests/fixtures/counter-placement-event-cards.json'],path)
        finish_bound_native_database(cls, path, deck_name='Counter occurrence witness')
    tearDownClass = native_database_teardown()

    def order_triggers(self,session):
        while session.state.pending_decision is not None and session.state.pending_decision.kind=='trigger.order':
            principal=session.pending_principals()[0]
            packet=session.packet(principal,full=True)['decision']
            refs=[row['id'] for row in packet['ctx']['triggers']]
            result = scenario.accepted_action(self, session.act, principal,{'action_id':'order','triggers':refs})

    def resolve(self,session):
        for _ in range(96):
            decision=session.state.pending_decision
            if decision is not None and decision.kind=='trigger.order':
                self.order_triggers(session);continue
            if decision is not None and decision.kind=='semantic.choice':
                packet=session.packet(session.pending_principals()[0],full=True)['decision']
                operation=packet['ctx'].get('operation')
                if operation=='offer_draw':choice='draw'
                elif operation=='offer_optional_effect':choice='apply'
                else:return decision
                result=session.act(session.pending_principals()[0],{'action_id':'choose','choice':choice})
                self.assertTrue(result.ok,result.summary);continue
            if decision is not None and decision.kind!='priority':
                return decision
            if not session.state.stack:return None
            result = scenario.accepted_action(self, session.act, session.pending_principals()[0],{'action_id':'pass'})
        self.fail('Counter trigger sequence did not finish')

    def test_counterkinds_current_choice_owner(self):
        from runtime_assertion_support import assert_trigger_choice_owner

        assert_trigger_choice_owner(
            self, 'Captain Marvel, Apex Avenger', 'trigger:front:n2',
            'offer_optional_counter_placement', 'choice.counter.optional-placement.v1',
            (
                'counter.producer.optional_fixed_event_trigger',
            ),
        )

    def test_counterkinds_original_binding(self):
        record = self.db.lookup("Captain Marvel, Apex Avenger")
        self.assertEqual("6d86d783-7116-4426-8c0f-718c2d904887", record.oracle_id)
        self.assertEqual(("{5}{R}{W}", "normal", "4", "4"),
                         (record.mana_cost, record.layout, record.power, record.toughness))
        self.assertFalse(self.db.rulings(record))
        ir = compile_oracle_card(record, capability_registry=self.registry, capability_profile="commander_review")
        self.assertEqual("exact", ir.status, ir.material_residuals)
        keywords, ability = ir.faces[0].nodes
        self.assertEqual("Flying, double strike, indestructible", keywords.text)
        self.assertEqual("counter.put", ability.event)
        self.assertTrue(ability.lowerable and keywords.lowerable)
        self.assertEqual((len(keywords.text) + 1, len(record.oracle_text)),
                         (ability.span.start, ability.span.end))
        self.assertEqual("offer_optional_counter_placement", ability.effects[0]["op"])
        self.assertIsNone(ability.target_schema)
        self.assertTrue({"counter.producer.optional_fixed_event_trigger", "counter.producer.fixed_multikind_effect",
                         "trigger.event.normalized_counter_placement", "counter.placement.quantity_replacement"}
                        <= set(ability.capability_dependencies))

    def test_counterkinds_negative_boundary(self):
        record = self.db.lookup("Captain Marvel, Apex Avenger")
        for original, changed in (("on Captain Marvel.", "on another target creature."),
                                  ("same number and kind", "same number or kind"),
                                  ("not a Kree", "not a Kree or Hero")):
            with self.subTest(changed=changed):
                mutated = replace(record, oracle_text=record.oracle_text.replace(original, changed))
                self.assertNotEqual("exact", compile_oracle_card(mutated, capability_registry=self.registry).status)

    def test_counterkinds_privacy_rollback_replay(self):
        game = self.session(286171)
        source = self.add(game.engine, "Captain Marvel, Apex Avenger")
        self.assert_closed(game, source)
        body = self.add(game.engine, "Generic Bound Body", seat="C")
        body.counters["+1/+1"] = 3
        hidden = self.add(game.engine, "Generic Bound Growth", seat="D", zone="hand")
        spell = self.add(game.engine, "Generic Counter Event Mixed Kinds", zone="hand")
        scenario.prepare_checkpoint(self, game)
        self.cast(game, "A", spell, [body.ref])
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        self.assertEqual(["pilot:A"], list(game.pending_principals()))
        self.assertNotIn(hidden.ref, str(game.packet("pilot:A", full=True)))
        self.assertNotIn(hidden.ref, str(game.packet("pilot:B", full=True)))
        put = {"action_id": "choose", "choice": "put"}
        before = authoritative_state_hash(game.state)
        self.assertNotIn(hidden.ref, str(game.packet("spectator", full=True)))
        for seat, command in (
            ("B", put), ("A", {**put, "choice": "vigilance"}),
            ("A", {**put, "placement_source_identity": body.logical_object_id}),
            ("A", {**put, "placements": [{"counter": "charge", "amount": 99}]}),
        ):
            self.assertFalse(game.act("pilot:" + seat, command).ok)
            self.assertEqual(before, authoritative_state_hash(game.state))
        game = self.replay(game, load=True)
        scenario.accepted_action(self, game.act, "pilot:A", put)
        self.assertIsNone(self.resolve(game))
        self.assertEqual({"+1/+1": 4, "vigilance": 1}, game.state.cards[body.object_id].counters)
        self.assertEqual({"+1/+1": 1, "vigilance": 1}, game.state.cards[source.object_id].counters)
        after = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:A", put).ok)
        self.assertEqual(after, authoritative_state_hash(game.state))
        self.replay(game, load=True)

    def test_counterkinds_decline_vector(self):
        game = self.session(286172)
        source = self.add(game.engine, "Captain Marvel, Apex Avenger")
        body = self.add(game.engine, "Generic Bound Body")
        spell = self.add(game.engine, "Generic Counter Event Mixed Kinds", zone="hand")
        scenario.prepare_checkpoint(self, game)
        self.cast(game, "A", spell, [body.ref])
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "choose", "choice": "decline"})
        self.assertIsNone(self.resolve(game))
        self.assertFalse(game.state.cards[source.object_id].counters)
        self.assertEqual({"+1/+1": 1, "vigilance": 1}, game.state.cards[body.object_id].counters)
        self.replay(game)

    def test_counterkinds_one_kind_many(self):
        game = self.session(286173)
        source = self.add(game.engine, "Captain Marvel, Apex Avenger")
        body = self.add(game.engine, "Generic Bound Body")
        self.add(game.engine, "Branching Evolution")
        spell = self.add(game.engine, "Generic Counter Event Two", zone="hand")
        scenario.prepare_checkpoint(self, game)
        self.cast(game, "A", spell, [body.ref])
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        self.assertEqual({"+1/+1": 4}, game.state.cards[body.object_id].counters)
        scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "choose", "choice": "put"})
        self.assertIsNone(self.resolve(game))
        self.assertEqual({"+1/+1": 8}, game.state.cards[source.object_id].counters)
        self.replay(game)

    def test_counterkinds_another_creature(self):
        game = self.session(286174)
        source = self.add(game.engine, "Captain Marvel, Apex Avenger")
        opposing = self.add(game.engine, "Captain Marvel, Apex Avenger", seat="B", ref="opposing-kree")
        body = self.add(game.engine, "Generic Bound Body")
        self.add(game.engine, "Forest", seat="B")
        foreign = self.add(game.engine, "Battlegrowth", seat="B", zone="hand")
        spells = [self.add(game.engine, "Generic Counter Event Two", zone="hand", ref=ref)
                  for ref in ("on-source", "on-other-kree")]
        scenario.prepare_checkpoint(self, game)
        self.cast(game, "B", foreign, [body.ref])
        # The opposing observer sees its own placement. A never receives a choice.
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        self.assertEqual(["pilot:B"], list(game.pending_principals()))
        scenario.accepted_action(self, game.act, "pilot:B", {"action_id": "choose", "choice": "decline"})
        self.assertIsNone(self.resolve(game))
        for spell, target in zip(spells, (source, opposing)):
            self.cast(game, "A", spell, [target.ref])
            self.assertIsNone(self.resolve(game))
            self.assertEqual({"+1/+1": 2}, game.state.cards[target.object_id].counters)
        self.replay(game)

    def test_counterkinds_separate_recipients(self):
        game = self.session(286175)
        source = self.add(game.engine, "Captain Marvel, Apex Avenger")
        for ref in ("first-recipient", "second-recipient"):
            self.add(game.engine, "Generic Bound Body", ref=ref)
        spell = self.add(game.engine, "Generic Counter Event All", zone="hand")
        scenario.prepare_checkpoint(self, game)
        self.cast(game, "A", spell, [])
        for choice in ("put", "decline"):
            self.assertEqual("semantic.choice", self.resolve(game).kind)
            scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "choose", "choice": choice})
        self.assertIsNone(self.resolve(game))
        self.assertEqual({"+1/+1": 4}, game.state.cards[source.object_id].counters)
        self.replay(game)

    def test_counterkinds_positive_resolution(self):
        game = self.session(286176)
        source = self.add(game.engine, "Captain Marvel, Apex Avenger", zone="hand")
        entrant = self.add(game.engine, "Generic Counter Put Entry Observer", zone="hand")
        scenario.prepare_checkpoint(self, game, mana={"C": 5, "R": 1, "W": 1})
        self.cast(game, "A", source, [])
        self.assertIsNone(self.resolve(game))
        self.assertEqual("battlefield", game.state.cards[source.object_id].zone)
        self.assertFalse(sum(game.state.players["A"].mana_pool.values()))
        self.cast(game, "A", entrant, [])
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "choose", "choice": "put"})
        self.assertIsNone(self.resolve(game))
        self.assertEqual({"+1/+1": 2}, game.state.cards[source.object_id].counters)
        self.assertEqual({"+1/+1": 2}, game.state.cards[entrant.object_id].counters)
        self.replay(game, load=True)

    def test_counterkinds_controller_and_incarnation(self):
        for index, change in enumerate(("becomes Kree", "leaves as Kree", "recipient returns", "source returns")):
            with self.subTest(change=change):
                game = self.session(286177 + index)
                source = self.add(game.engine, "Captain Marvel, Apex Avenger")
                body = self.add(game.engine, "Generic Bound Body", seat="B")
                spell = self.add(game.engine, "Generic Counter Event Two", zone="hand")
                scenario.prepare_checkpoint(self, game)
                self.cast(game, "A", spell, [body.ref])
                while any(item.card_object_id == spell.object_id for item in game.state.stack):
                    scenario.accepted_action(self, game.act, game.pending_principals()[0], {"action_id": "pass"})
                trigger, = game.state.stack
                self.assertEqual(("A", source.object_id), (trigger.controller, trigger.source_object_id))
                # Exercise the second check independently of the original trigger filter.
                if change.endswith("Kree"):
                    game.state.cards[body.object_id].annotations["continuous_add_subtypes"] = ["Kree"]
                if change != "becomes Kree":
                    card = source if change == "source returns" else body
                    game.engine.move_card(card.object_id, "exile", log=False)
                    game.engine.move_card(card.object_id, "battlefield", controller=card.owner, log=False)
                if change == "recipient returns":
                    game.state.cards[body.object_id].annotations["continuous_add_subtypes"] = ["Kree"]
                    self.assertEqual("semantic.choice", self.resolve(game).kind)
                    scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "choose", "choice": "put"})
                self.assertIsNone(self.resolve(game))
                expected = {"+1/+1": 2} if change == "recipient returns" else {}
                self.assertEqual(expected, game.state.cards[source.object_id].counters)

    def test_counterkinds_printed_combat(self):
        for block in (False, True):
            with self.subTest(block=block):
                game = self.session(286187 + int(block))
                source = self.add(game.engine, "Captain Marvel, Apex Avenger", ref="double-striker")
                source.acquired_control_turn_count = -1
                ground = self.add(game.engine, "Generic Bound Body", seat="B")
                spider = self.add(game.engine, "Giant Spider", seat="B")
                murder = self.add(game.engine, "Murder", zone="hand")
                scenario.prepare_checkpoint(self, game, source, mana={"C": 1, "B": 2})
                self.cast(game, "A", murder, [source.ref])
                self.assertIsNone(self.resolve(game))
                self.assertEqual("battlefield", game.state.cards[source.object_id].zone)
                self.attack(game, [(source, "B")])
                self.until(game, lambda s: s.state.pending_decision.kind == "combat.blockers")
                before = authoritative_state_hash(game.state)
                self.assertFalse(game.act("pilot:B", {"action_id": "block",
                                                      "blocks": {ground.ref: source.ref}}).ok)
                self.assertEqual(before, authoritative_state_hash(game.state))
                scenario.accepted_action(self, game.act, "pilot:B", {
                    "action_id": "block", "blocks": {spider.ref: source.ref} if block else {},
                })
                if not block:
                    self.until(game, lambda s: s.state.players["B"].life == 36)
                    self.assertEqual("combat", game.state.phase)
                self.until(game, lambda s: s.state.phase == "postcombat_main")
                self.assertEqual(40 if block else 32, game.state.players["B"].life)
                self.assertEqual("graveyard" if block else "battlefield", game.state.cards[spider.object_id].zone)
                self.assertEqual("battlefield", game.state.cards[source.object_id].zone)
                self.replay(game, load=True)

    def test_counterkinds_lost_keyword(self):
        game = self.session(286189)
        source = self.add(game.engine, "Captain Marvel, Apex Avenger")
        humble = self.add(game.engine, "Humble", zone="hand")
        murder = self.add(game.engine, "Murder", zone="hand")
        target = self.add(game.engine, "Generic Bound Body")
        spell = self.add(game.engine, "Generic Counter Event Two", zone="hand")
        scenario.prepare_checkpoint(self, game, source, mana={"C": 2, "W": 1, "B": 2})
        self.cast(game, "A", humble, [source.ref])
        self.assertIsNone(self.resolve(game))
        current = game.state.cards[source.object_id]
        self.assertFalse({"flying", "double strike", "indestructible"} & game.engine._combat_keywords(current))
        self.cast(game, "A", spell, [target.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual({"+1/+1": 2}, game.state.cards[target.object_id].counters)
        self.assertFalse(game.state.cards[source.object_id].counters)
        self.cast(game, "A", murder, [source.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
        self.replay(game, load=True)

    def test_counterkinds_token_and_trigger_order(self):
        game = self.session(286190)
        source = self.add(game.engine, "Captain Marvel, Apex Avenger")
        observer = self.add(game.engine, "Herd Baloth", seat="B")
        token_ref, = game.engine.create_token("B", name="", copy_of=observer.ref)
        first = self.add(game.engine, "Generic Counter Event Two", zone="hand")
        scenario.prepare_checkpoint(self, game, source, observer)
        self.cast(game, "A", first, [token_ref])
        while any(item.card_object_id == first.object_id for item in game.state.stack):
            scenario.accepted_action(self, game.act, game.pending_principals()[0], {"action_id": "pass"})
        self.assertEqual(["A", "B"], [item.controller for item in game.state.stack])
        self.assertEqual(token_ref, game.state.stack[0].context["card"])
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        self.assertEqual(["pilot:A"], list(game.pending_principals()))
        scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "choose", "choice": "put"})
        self.assertIsNone(self.resolve(game))
        self.assertEqual({"+1/+1": 2}, game.state.cards[source.object_id].counters)
        self.replay(game, load=True)

    def test_counterkinds_dependency_withdrawal(self):
        from capability_evidence_support import build_verified_capability_registry
        from quorune.rules.capability_registry_storage import read_capability_registry_document

        oid = "6d86d783-7116-4426-8c0f-718c2d904887"
        record = self.db.by_oracle_id(oid)
        oracle = ("Flying, double strike, indestructible\n"
                  "Whenever you put one or more counters on another creature, if it's not a Kree, "
                  "you may put the same number and kind of counters on Captain Marvel.")
        expected = ("Captain Marvel, Apex Avenger", "{5}{R}{W}", "Legendary Creature — Human Kree Hero", oracle)
        from scripts.compact_ci_dependencies import read_card_fixture
        compact = read_card_fixture(ROOT / "tests/fixtures/pinned-ci-backfill-part-01-cards.json")
        original, = [c for c in compact["cards"] if c["oracle_id"] == oid]
        self.assertEqual(expected, tuple(original[k] for k in ("name", "mana_cost", "type_line", "oracle_text")))
        self.assertFalse([r for r in compact["rulings"] if r["oracle_id"] == oid])
        self.assertFalse(self.db.rulings(record))
        self.assertEqual(expected, (record.name, record.mana_cost, record.type_line, record.oracle_text))
        for capability in (
            "trigger.counters.copy_non_kree_creature_counters_optional",
            "trigger.event.normalized_counter_placement", "trigger.placement.apnap",
            "counter.producer.optional_fixed_event_trigger", "counter.producer.fixed_multikind_effect",
            "counter.placement.quantity_replacement",
        ):
            with self.subTest(withdrawn=capability):
                value = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
                row = next(row for row in value["capabilities"] if row["id"] == capability)
                self.assertEqual("trusted", row["status"])
                row.update(status="blocked", blockers=["Placement capability withheld"])
                registry = build_verified_capability_registry(value)
                ir = compile_oracle_card(record, capability_registry=registry, capability_profile="commander_review")
                self.assertNotEqual("exact", ir.status)
                printed, copy = ir.faces[0].nodes
                self.assertTrue(printed.exact)
                self.assertFalse(copy.exact)
                blockers = [b for r in ir.material_residuals for b in r.blockers]
                self.assertTrue(any("status:" + capability + ":blocked" in b for b in blockers), blockers)
                self.assertFalse(any("evidence_index:unverified" in b for b in blockers), blockers)

    def test_counterkinds_source_bound_batch(self):
        from quorune.semantic_runtime import SemanticNodeError, default_semantic_interpreter
        from quorune.semantic_runtime.context import SemanticSourceContext

        source = SemanticSourceContext("stack", "source", "source@1", "observer")
        batch = {"op": "place_counter_batch", "card": "observer", "source": "observer",
                 "placement_source_identity": "source@1", "placements": [
                     {"counter": name, "amount": count}
                     for name, count in (("+1/+1", 3), ("charge", 2), ("shield", 1), ("vigilance", 1))
                 ]}

        def lower(effect, origin):
            return default_semantic_interpreter().lower_for_seats(
                effect, actor="A", default_reason="Copied placement", source=origin,
                seats=("A", "B"), active_seats=("A", "B"), apnap_order=("A", "B"),
            )

        intent, = lower(batch, source).intents
        self.assertEqual(("A", "observer", "source@1"), (intent.actor, intent.object_ref, intent.recipient_identity))
        self.assertEqual([("+1/+1", 3), ("charge", 2), ("shield", 1), ("vigilance", 1)],
                         [(p.counter_name, p.amount) for p in intent.placements])
        for case, change, origin in (
            ("unbound", {}, None),
            ("prior incarnation", {"placement_source_identity": "source@0"}, source),
            ("forged source and recipient", {"card": "other", "source": "other",
                                              "placement_source_identity": "other@2"}, source),
            ("forged refs", {"card": "other", "source": "other"}, source),
            ("different source", {"source": "other"}, source),
            ("duplicate kind", {"placements": batch["placements"][:1] * 2}, source),
            ("unmarked ordinary batch", {"placement_source_identity": None}, source),
        ):
            with self.subTest(case=case), self.assertRaises(SemanticNodeError):
                candidate = {**batch, **change}
                if case == "unmarked ordinary batch":
                    del candidate["placement_source_identity"]
                lower(candidate, origin)

    def test_counterkinds_owner_mutant_killed(self):
        def witness():
            game = self.session(286181)
            source = self.add(game.engine, "Captain Marvel, Apex Avenger")
            body = self.add(game.engine, "Generic Bound Body")
            spell = self.add(game.engine, "Generic Counter Event Two", zone="hand")
            scenario.prepare_checkpoint(self, game)
            self.cast(game, "A", spell, [body.ref])
            pending = self.resolve(game)
            self.assertEqual({"+1/+1": 2}, game.state.cards[body.object_id].counters)
            self.assertFalse(game.state.cards[source.object_id].counters)
            self.assertEqual("semantic.choice", getattr(pending, "kind", None), "Missing optional copy")
            scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "choose", "choice": "put"})
            self.assertIsNone(self.resolve(game))
            self.assertEqual({"+1/+1": 2}, game.state.cards[source.object_id].counters)

        witness()
        with patch("quorune.counter_placement_events.bind_placement_copy", return_value=None) as omitted:
            with self.assertRaisesRegex(AssertionError, "Missing optional copy"):
                witness()
            omitted.assert_called_once()

    def test_counterkinds_trigger_control_and_frozen_recipient(self):
        game = self.session(286182)
        source = self.add(game.engine, "Captain Marvel, Apex Avenger", ref="copy-source")
        body = self.add(game.engine, "Generic Bound Body", seat="C", ref="original-recipient")
        first = self.add(game.engine, "Generic Counter Event Two", zone="hand")
        self.add(game.engine, "Forest", seat="B", ref="growth-land")
        second = self.add(game.engine, "Battlegrowth", zone="hand", seat="B", ref="later-placement")
        control = self.add(game.engine, "Generic Counter Event Control", zone="hand", seat="B")
        scenario.prepare_checkpoint(self, game)
        self.cast(game, "A", first, [body.ref])
        while any(item.card_object_id == first.object_id for item in game.state.stack):
            scenario.accepted_action(self, game.act, game.pending_principals()[0], {"action_id": "pass"})
        trigger, = game.state.stack
        self.assertEqual((source.object_id, "A", "A", body.ref, "C"),
                         (trigger.source_object_id, trigger.controller, trigger.context["placing_player"],
                          trigger.context["card"], trigger.context["controller"]))
        self.cast(game, "B", second, [body.ref])
        while any(item.card_object_id == second.object_id for item in game.state.stack):
            scenario.accepted_action(self, game.act, game.pending_principals()[0], {"action_id": "pass"})
        self.assertEqual({"+1/+1": 3}, game.state.cards[body.object_id].counters)
        self.cast(game, "B", control, [source.ref])
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        self.assertEqual("B", game.state.cards[source.object_id].controller)
        self.assertEqual(["pilot:A"], list(game.pending_principals()))
        command = {"action_id": "choose", "choice": "put"}
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:B", command).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        scenario.accepted_action(self, game.act, "pilot:A", command)
        self.assertIsNone(self.resolve(game))
        self.assertEqual({"+1/+1": 2}, game.state.cards[source.object_id].counters)
        self.assertEqual({"+1/+1": 3}, game.state.cards[body.object_id].counters)
        self.replay(game, load=True)

    def test_counterkinds_denied_trigger_binding(self):
        from quorune.counter_placement_events import bind_placement_copy
        from quorune.counter_placement_event_model import placement_copy_dependencies

        game = self.session(286185)
        source = self.add(game.engine, "Captain Marvel, Apex Avenger")
        body = self.add(game.engine, "Generic Bound Body", seat="C")
        spell = self.add(game.engine, "Generic Counter Event Two", zone="hand")
        scenario.prepare_checkpoint(self, game)
        self.cast(game, "A", spell, [body.ref])
        while any(item.card_object_id == spell.object_id for item in game.state.stack):
            scenario.accepted_action(self, game.act, game.pending_principals()[0], {"action_id": "pass"})
        trigger, = game.state.stack
        resolving = replace(trigger, context=dict(trigger.context, currently_resolving=True))
        program = game.engine.semantics.get(trigger.semantic_key)
        instruction, = program.effects
        before = authoritative_state_hash(game.state)
        positive = bind_placement_copy(game.engine, resolving, instruction)
        self.assertEqual(("A", source.ref, source.logical_object_id),
                         (positive["player"], positive["effect"]["card"],
                          positive["effect"]["placement_source_identity"]))
        for key, bad in (
            ("placing_player", "B"), ("card", source.ref), ("counter_kind_index", True),
            ("source_logical_object_id", body.logical_object_id), ("card_object_identity", source.logical_object_id),
            ("placed_counter_kinds", {"+1/+1": 2, "shield": 0}), ("currently_resolving", False),
        ):
            with self.subTest(field=key), self.assertRaises(ValueError):
                forged = replace(resolving, context={**resolving.context, key: bad})
                bind_placement_copy(game.engine, forged, instruction)
        with patch.object(game.engine, "semantic_program_is_current_trusted", return_value=False):
            with self.assertRaises(ValueError):
                bind_placement_copy(game.engine, resolving, instruction)
        from quorune.replacement.immutable import FrozenMap, thaw_value

        for field, replacement in (("counter_kind_index", True), ("amount", True), ("counter_kind_index", 1.0)):
            condition = thaw_value(FrozenMap(program.event_condition))
            term, = [c for c in condition["all"] if c.get("field") == field]
            term["value"] = replacement
            with self.subTest(field=field, value_type=type(replacement).__name__), self.assertRaises(ValueError):
                placement_copy_dependencies(replace(program, event_condition=condition))
        for label, copied_from in (("missing", None), ("boolean", True), ("empty", ""), ("self", resolving.ref)):
            forged = replace(resolving, kind="triggered_ability_copy",
                             context=dict(resolving.context, copied_from_stack=copied_from))
            with self.subTest(copied_from=label), self.assertRaises(ValueError):
                bind_placement_copy(game.engine, forged, instruction)
        for version in (True, 2):
            batch = dict(instruction["effect"])
            batch["copy_committed_counters"] = {"version": version, "excluded_subtype": "kree"}
            malformed = replace(program, effects=({**instruction, "effect": batch},))
            with self.subTest(version=version), self.assertRaises(ValueError):
                placement_copy_dependencies(malformed)
        self.assertEqual(before, authoritative_state_hash(game.state))

    def test_counterkinds_copied_trigger_and_ordinary_observer(self):
        game = self.session(286186)
        source = self.add(game.engine, "Captain Marvel, Apex Avenger", ref="copy-observer")
        patron = self.add(game.engine, "Generous Patron", ref="draw-observer")
        body = self.add(game.engine, "Generic Bound Body", seat="C")
        spell = self.add(game.engine, "Generic Counter Event Two", zone="hand")
        resonator = self.add(game.engine, "Strionic Resonator")
        scenario.prepare_checkpoint(self, game, source, patron, resonator, mana={"C": 2})
        self.cast(game, "A", spell, [body.ref])
        while any(item.card_object_id == spell.object_id for item in game.state.stack):
            scenario.accepted_action(self, game.act, game.pending_principals()[0], {"action_id": "pass"})
        self.order_triggers(game)
        original, = [i for i in game.state.stack if i.source_object_id == source.object_id]
        self.assertEqual(1, sum(i.source_object_id == patron.object_id for i in game.state.stack))
        offered = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        activation, = [a for a in offered if a["id"].startswith("activate:" + resonator.ref + ":")]
        scenario.accepted_action(self, game.act, "pilot:A", {
            "action_id": activation["id"], "targets": [original.ref], "pay": "auto",
        })
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        copy = game.state.stack[-1]
        # CR 707.10. A copied ability retains its kind. Its stack reference and
        # the recorded parent distinguish it from the still-pending original.
        def assert_pending_copy(session):
            parent, = [item for item in session.state.stack if item.ref == original.ref]
            current = session.state.stack[-1]
            self.assertEqual(("triggered_ability", "triggered_ability"), (parent.kind, current.kind))
            self.assertNotEqual(parent.ref, current.ref)
            self.assertNotIn("copied_from_stack", parent.context)
            self.assertEqual((copy.ref, original.ref, source.object_id, original.semantic_key, "A"),
                             (current.ref, current.context["copied_from_stack"], current.source_object_id,
                              current.semantic_key, current.controller))
            self.assertEqual((source.logical_object_id, body.logical_object_id, {"+1/+1": 2}),
                             (current.context["source_logical_object_id"], current.context["card_object_identity"],
                              current.context["placed_counter_kinds"]))
            self.assertEqual(parent.context["placed_counter_kinds"], current.context["placed_counter_kinds"])
            self.assertEqual(current.ref, session.state.pending_decision.continuation["stack_ref"])
            self.assertEqual(["pilot:A"], session.pending_principals())

        assert_pending_copy(game)
        game = self.replay(game, load=True)
        assert_pending_copy(game)
        scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "choose", "choice": "decline"})
        self.assertFalse(game.state.cards[source.object_id].counters)
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        self.assertEqual(original.ref, game.state.stack[-1].ref)
        self.assertEqual(original.ref, game.state.pending_decision.continuation["stack_ref"])
        self.assertNotIn(copy.ref, [item.ref for item in game.state.stack])
        scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "choose", "choice": "put"})
        self.assertIsNone(self.resolve(game))
        self.assertEqual({"+1/+1": 2}, game.state.cards[source.object_id].counters)
        self.assertEqual({"+1/+1": 2}, game.state.cards[body.object_id].counters)
        self.assertEqual(8, len(game.state.players["A"].zones["hand"]))
        self.replay(game, load=True)

    def test_counterkinds_fault_and_resume(self):
        from quorune import counter_placement
        from quorune.errors import GameRuleError

        game = self.session(286183)
        source = self.add(game.engine, "Captain Marvel, Apex Avenger", ref="rollback-observer")
        body = self.add(game.engine, "Generic Bound Body", seat="C")
        spell = self.add(game.engine, "Generic Counter Event Mixed Kinds", zone="hand")
        scenario.prepare_checkpoint(self, game)
        self.cast(game, "A", spell, [body.ref])
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        command = {"action_id": "choose", "choice": "put"}
        game = self.replay(game, load=True)
        actual = counter_placement.apply_counter_changes
        vector = {"+1/+1": 1, "vigilance": 1}
        for after_write in (False, True):
            with self.subTest(after_write=after_write):
                seen = []

                def fail(host, plan):
                    if after_write:
                        actual(host, plan)
                    seen.append(dict(host.state.cards[source.object_id].counters))
                    raise GameRuleError("Interrupted placement copy")

                before = authoritative_state_hash(game.state)
                commands = len(game.commands)
                with patch.object(counter_placement, "apply_counter_changes", side_effect=fail):
                    result = game.act("pilot:A", command)
                self.assertFalse(result.ok)
                self.assertEqual([vector if after_write else {}], seen)
                self.assertEqual(before, authoritative_state_hash(game.state))
                self.assertEqual(commands, len(game.commands))
                self.assertEqual(["pilot:A"], list(game.pending_principals()))
                self.assertEqual(vector, game.state.cards[body.object_id].counters)
                self.assertFalse(game.state.cards[source.object_id].counters)
        scenario.accepted_action(self, game.act, "pilot:A", command)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(vector, game.state.cards[source.object_id].counters)
        self.replay(game, load=True)

    def test_counterkinds_pending_replacement(self):
        game = self.session(286184)
        source = self.add(game.engine, "Captain Marvel, Apex Avenger")
        body = self.add(game.engine, "Generic Bound Body", seat="C")
        self.add(game.engine, "Hardened Scales")
        self.add(game.engine, "Branching Evolution")
        spell = self.add(game.engine, "Generic Counter Event Two", zone="hand")
        scenario.prepare_checkpoint(self, game)
        self.cast(game, "A", spell, [body.ref])
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        put = {"action_id": "choose", "choice": "put"}
        scenario.accepted_action(self, game.act, "pilot:A", put)
        self.assertEqual("replacement.order", game.state.pending_decision.kind)
        game = self.replay(game, load=True)
        self.assertEqual({"+1/+1": 2}, game.state.cards[body.object_id].counters)
        self.assertFalse(game.state.cards[source.object_id].counters)
        packet = game.packet("pilot:A", full=True)["decision"]
        choice = {"action_id": "choose", "replacement": packet["ctx"]["options"][0]["id"]}
        before = authoritative_state_hash(game.state)
        for seat, attempt in (("B", choice), ("A", put), ("A", {**choice, "replacement": "invalid"})):
            self.assertFalse(game.act("pilot:" + seat, attempt).ok)
            self.assertEqual(before, authoritative_state_hash(game.state))
        while game.state.pending_decision is not None and game.state.pending_decision.kind == "replacement.order":
            options = game.packet("pilot:A", full=True)["decision"]["ctx"]["options"]
            scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "choose", "replacement": options[0]["id"]})
        self.assertIsNone(self.resolve(game))
        self.assertIn(game.state.cards[source.object_id].counters["+1/+1"], (5, 6))
        self.assertEqual({"+1/+1": 2}, game.state.cards[body.object_id].counters)
        self.replay(game, load=True)

    def test_counter_subscribers_share_reads_then_refresh_after_ability_change(self):
        from types import SimpleNamespace

        from quorune.counter_placement_event_model import COUNTER_PLACEMENT_EVENT, SINGLE_COUNTER_EVENT
        from quorune.counter_placement_events import counter_event_subscribers
        from quorune.recipient_counter_occurrences import RECIPIENT_COUNTER_EVENT

        source = SimpleNamespace(object_id="counter-source")
        host = SimpleNamespace(state=SimpleNamespace(), _semantic_event_sources=lambda **_: (source,))
        enabled = True
        reads = []
        event_visits = []

        def read_characteristics():
            reads.append(enabled)
            return {"subscribed": enabled}

        def program_views(owner, card, event, *, source_zones, source_characteristics):
            self.assertIs(source, card)
            self.assertIsNone(source_zones)
            event_visits.append(event)
            facts = source_characteristics.get(card.object_id)
            if facts is None:
                facts = read_characteristics()
            program = SimpleNamespace(event=event, event_condition=None)
            subscribed = facts["subscribed"] and event != SINGLE_COUNTER_EVENT
            return "battlefield", facts, [(program, None)] if subscribed else []

        with patch("quorune.trigger_discovery._event_programs_for_source", side_effect=program_views):
            events = (COUNTER_PLACEMENT_EVENT, SINGLE_COUNTER_EVENT, RECIPIENT_COUNTER_EVENT)
            from quorune import characteristic_read_frames as frames
            with patch.object(frames, "characteristic_read_frame", wraps=frames.characteristic_read_frame) as frame:
                first = counter_event_subscribers(host)
            frame.assert_called_once_with(host)
            self.assertFalse(first.needs_placement_vector)
            self.assertEqual(([source], [], [source]), tuple(first[event] for event in events))
            self.assertEqual([True], reads)
            enabled = False
            second = counter_event_subscribers(host)
            self.assertEqual(([], [], []), tuple(second[event] for event in events))
            self.assertEqual([True, False], reads)
            self.assertEqual(list(events) * 2, event_visits)

    def test_counter_subscribers_reuse_only_proven_empty_current_sources(self):
        import sys

        from quorune.counter_placement_events import counter_event_subscribers
        from quorune.semantics import SemanticProgram, SemanticRegistry
        from quorune.trigger_discovery import _event_programs_for_source

        engine = self.session(2679).engine
        source = self.add(engine, "Generic Bound Plains")
        engine.semantics = SemanticRegistry(include_builtin_packs=False)

        def reads():
            visited = []

            def profile(frame, event, _argument):
                if (event == "call" and frame.f_code is _event_programs_for_source.__code__
                        and frame.f_locals["source"] is source):
                    visited.append(frame.f_locals["event"])

            previous = sys.getprofile()
            try:
                sys.setprofile(profile)
                selected = counter_event_subscribers(engine)
            finally:
                sys.setprofile(previous)
            self.assertFalse(any(selected.values()))
            return visited, tuple(selected)

        visited, events = reads()
        self.assertEqual(list(events[:1]), visited)

        # An empty battlefield selection does not prove that this Oracle has
        # no program. Replay and callbacks retain the ordinary reader.
        program = SemanticProgram(
            key="fixture:counter-hand",
            label="Fixture hand observer",
            oracle_id=source.oracle_id,
            ability_id="trigger:fixture:counter-hand",
            active_zone="hand",
            event=events[0],
        )
        engine.semantics.put(program)
        visited, events = reads()
        self.assertEqual(list(events), visited)

        engine.semantics.remove(program.key)
        source.annotations["copy_overrides"] = {"name": "Fixture copy"}
        visited, events = reads()
        self.assertEqual(list(events), visited)

    def test_actual_fathom_and_herd_distinguish_replaced_quantity_from_one_occurrence(self):
        session=self.session(286001);engine=session.engine
        fathom=self.add(engine,'Fathom Mage')
        self.add(engine,'Branching Evolution')
        spell=self.add(engine,'Generic Counter Event Two',zone='hand')
        herd=self.add(engine,'Herd Baloth');second=self.add(engine,'Generic Counter Event Two',zone='hand',ref='second-counter-event')
        action=self.ready(session,spell,{});self.checkpoint(session)
        accepted=session.act('pilot:A',{'action_id':action['id'],'targets':[fathom.ref],'pay':'auto'})
        self.assertTrue(accepted.ok,accepted.summary)
        # Stop after the physical spell's resolution, before optional triggers.
        while any(item.card_object_id==spell.object_id for item in engine.state.stack):
            result=session.act(session.pending_principals()[0],{'action_id':'pass'});self.assertTrue(result.ok,result.summary)
        self.order_triggers(session)
        self.assertEqual(4,engine.state.cards[fathom.object_id].counters['+1/+1'])
        self.assertEqual(4,sum(item.source_object_id==fathom.object_id for item in engine.state.stack))
        self.resolve(session)
        actions=session.packet('pilot:A',full=True)['decision']['ctx']['legal']['actions']
        action=next(row for row in actions if row.get('card')==second.ref)
        accepted=session.act('pilot:A',{'action_id':action['id'],'targets':[herd.ref],'pay':'auto'})
        self.assertTrue(accepted.ok,accepted.summary)
        while any(item.card_object_id==second.object_id for item in engine.state.stack):
            result=session.act(session.pending_principals()[0],{'action_id':'pass'});self.assertTrue(result.ok,result.summary)
        self.order_triggers(session)
        self.assertEqual(4,engine.state.cards[herd.object_id].counters['+1/+1'])
        self.assertEqual(1,sum(item.source_object_id==herd.object_id for item in engine.state.stack))
        self.resolve(session)
        beasts=[card for card in session.state.cards.values() if card.object_kind=='token' and card.zone=='battlefield'
            and 'beast' in engine._type_parts(engine._effective_card_data(card)['type_line'])[1]]
        self.assertEqual(1,len(beasts))
        self.replay(session,load=True)

    def test_actual_placing_player_and_recipient_controller_are_distinct(self):
        session=self.session(286002);engine=session.engine
        patron=self.add(engine,'Generous Patron');body=self.add(engine,'Generic Bound Body',seat='B')
        private=self.add(engine,'Generic Bound Growth',seat='C',zone='hand',ref='private-counter-event-c')
        spell=self.add(engine,'Generic Counter Event Two',zone='hand')
        action=self.ready(session,spell,{});self.checkpoint(session);before=authoritative_state_hash(session.state)
        wrong=session.act('pilot:C',{'action_id':action['id'],'targets':[body.ref],'pay':'auto'})
        self.assertFalse(wrong.ok);self.assertEqual(before,authoritative_state_hash(session.state))
        self.assertNotIn(private.ref,str(session.packet('pilot:B',full=True)))
        accepted=session.act('pilot:A',{'action_id':action['id'],'targets':[body.ref],'pay':'auto'})
        self.assertTrue(accepted.ok,accepted.summary);self.resolve(session)
        self.assertEqual(8,len(session.state.players['A'].zones['hand']))
        self.assertEqual(2,session.state.cards[body.object_id].counters['+1/+1'])
        self.replay(session,load=True)

    def test_counter_entry_occurrences_observe_complete_new_permanents_and_replay(self):
        session=self.session(286003);engine=session.engine
        source=self.add(engine,'Generic Counter Put Entry Observer',zone='hand')
        action=self.ready(session,source,{});self.checkpoint(session)
        accepted=session.act('pilot:A',{'action_id':action['id'],'pay':'auto'})
        self.assertTrue(accepted.ok,accepted.summary);self.resolve(session)
        self.assertEqual(2,session.state.cards[source.object_id].counters['+1/+1'])
        self.assertEqual(9,len(session.state.players['A'].zones['hand']))
        self.replay(session,load=True)

    def test_entry_controller_and_explicit_opponent_credit_distinct_placements(self):
        from quorune.entry_counter_model import EffectEntryCounter
        from quorune.zone_transitions import ZoneTransitionOwner

        session = self.session(286058)
        engine = session.engine
        patron = self.add(engine, "Generous Patron")
        default = self.add(engine, "Generic Counter Put Entry Observer", seat="C", zone="hand")
        explicit = self.add(engine, "Generic Bound Body", seat="C", zone="hand")
        ZoneTransitionOwner(engine).move_cards_simultaneously(
            ((default.object_id, "battlefield"), (explicit.object_id, "battlefield")),
            reason="Check counter placement attribution on entry",
            destination_controllers={default.object_id: "B", explicit.object_id: "B"},
            effect_entry_counters={
                explicit.object_id: (EffectEntryCounter("+1/+1", 2, "A", patron.ref, "122.6a"),),
            },
        )
        queued = [
            item for batch in session.state.pending_trigger_batches
            for group in batch.groups for item in group.items
            if item.normalized_event_id in {"counter.put", "counter.single_put"}
        ]
        self.assertCountEqual([
            (default.object_id, default.ref, "B", "B"),
            (default.object_id, default.ref, "B", "B"),
            (patron.object_id, explicit.ref, "A", "B"),
        ], [
            (item["source_object_id"], item.event_facts["card"],
             item.event_facts["placing_player"], item.event_facts["controller"])
            for item in queued
        ])
        for card in (default, explicit):
            self.assertEqual(2, session.state.cards[card.object_id].counters["+1/+1"])

    def test_entry_and_later_addition_each_draw_twice_on_one_replay(self):
        session = self.session(286057)
        source = self.add(session.engine, "Generic Counter Put Entry Observer", zone="hand")
        later = self.add(session.engine, "Generic Counter Event Two", zone="hand")
        entry = self.ready(session, source, {})
        self.checkpoint(session)
        initial = len(session.state.players["A"].zones["hand"])
        accepted = scenario.accepted_action(self, session.act, "pilot:A", {"action_id": entry["id"], "pay": "auto"})
        self.assertIsNone(self.resolve(session))
        self.assertEqual(initial + 1, len(session.state.players["A"].zones["hand"]))
        self.assertEqual(2, session.state.cards[source.object_id].counters["+1/+1"])
        actions = session.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        action = next(row for row in actions if row.get("card") == later.ref)
        request = {"action_id": action["id"], "pay": "auto", "targets": [source.ref]}
        before = authoritative_state_hash(session.state)
        self.assertFalse(session.act("pilot:C", dict(request)).ok)
        self.assertEqual(before, authoritative_state_hash(session.state))
        self.assertNotIn(later.ref, str(session.packet("pilot:C", full=True)))
        accepted = scenario.accepted_action(self, session.act, "pilot:A", request)
        self.assertIsNone(self.resolve(session))
        self.assertEqual(initial + 2, len(session.state.players["A"].zones["hand"]))
        self.assertEqual(4, session.state.cards[source.object_id].counters["+1/+1"])
        resumed = self.replay(session, load=True)
        self.assertEqual(initial + 2, len(resumed.state.players["A"].zones["hand"]))
        self.assertEqual(4, resumed.state.cards[source.object_id].counters["+1/+1"])

    def test_counter_occurrences_pending_replacement_save_load_and_stale_subject(self):
        session=self.session(286004);engine=session.engine
        source=self.add(engine,'Fathom Mage');self.add(engine,'Branching Evolution');self.add(engine,'Hardened Scales')
        spell=self.add(engine,'Generic Counter Event Two',zone='hand')
        action=self.ready(session,spell,{});self.checkpoint(session)
        accepted=session.act('pilot:A',{'action_id':action['id'],'targets':[source.ref],'pay':'auto'})
        self.assertTrue(accepted.ok,accepted.summary)
        pending=self.resolve(session);self.assertEqual('replacement.order',pending.kind)
        self.assertEqual(0,session.state.cards[source.object_id].counters.get('+1/+1',0))
        resumed=self.replay(session,load=True)
        before=authoritative_state_hash(resumed.state)
        packet=resumed.packet('pilot:A',full=True)['decision'];choice=packet['ctx']['options'][0]['id']
        wrong=resumed.act('pilot:B',{'action_id':'choose','replacement':choice})
        self.assertFalse(wrong.ok);self.assertEqual(before,authoritative_state_hash(resumed.state))
        wrong=resumed.act('pilot:A',{'action_id':'choose','replacement':'not-a-replacement'})
        self.assertFalse(wrong.ok);self.assertEqual(before,authoritative_state_hash(resumed.state))
        while resumed.state.pending_decision is not None and resumed.state.pending_decision.kind=='replacement.order':
            packet=resumed.packet('pilot:A',full=True)['decision']
            result=resumed.act('pilot:A',{'action_id':'choose','replacement':packet['ctx']['options'][0]['id']})
            self.assertTrue(result.ok,result.summary)
        self.order_triggers(resumed)
        amount=resumed.state.cards[source.object_id].counters['+1/+1'];self.assertIn(amount,(5,6))
        self.assertEqual(amount,sum(item.source_object_id==source.object_id for item in resumed.state.stack))
        self.resolve(resumed);self.replay(resumed,load=True)

    def test_actual_two_creature_batch_has_two_one_or_more_occurrences(self):
        session=self.session(286005);engine=session.engine
        first=self.add(engine,'Herd Baloth',ref='first-herd');second=self.add(engine,'Herd Baloth',ref='second-herd')
        spell=self.add(engine,'Generic Counter Event All',zone='hand')
        action=self.ready(session,spell,{});self.checkpoint(session)
        accepted=session.act('pilot:A',{'action_id':action['id'],'pay':'auto'});self.assertTrue(accepted.ok,accepted.summary)
        while any(item.card_object_id==spell.object_id for item in engine.state.stack):
            result=session.act(session.pending_principals()[0],{'action_id':'pass'});self.assertTrue(result.ok,result.summary)
        self.order_triggers(session)
        self.assertEqual(2,sum(item.source_object_id in {first.object_id,second.object_id} for item in engine.state.stack))
        self.resolve(session);self.replay(session,load=True)

    def test_actual_hapatra_committed_negative_counters_create_one_snake(self):
        session=self.session(286006);engine=session.engine
        source=self.add(engine,'Hapatra, Vizier of Poisons');body=self.add(engine,'Generic Bound Body',seat='B')
        spell=self.add(engine,'Generic Counter Event Negative',zone='hand')
        action=self.ready(session,spell,{});self.checkpoint(session)
        accepted=session.act('pilot:A',{'action_id':action['id'],'targets':[body.ref],'pay':'auto'})
        self.assertTrue(accepted.ok,accepted.summary);self.resolve(session)
        snakes=[card for card in session.state.cards.values() if card.object_kind=='token' and card.zone=='battlefield'
            and 'snake' in engine._type_parts(engine._effective_card_data(card)['type_line'])[1]]
        self.assertEqual(1,len(snakes));self.assertIn('Deathtouch',engine._effective_card_data(snakes[0])['keywords'])
        self.replay(session,load=True)

    def test_actual_infect_counter_damage_triggers_after_committed_result(self):
        session=self.session(286007);engine=session.engine
        self.add(engine,'Hapatra, Vizier of Poisons');source=self.add(engine,'Generic Counter Damage Source')
        body=self.add(engine,'Generic Bound Body',seat='B')
        action=self.ready(session,source,{});self.checkpoint(session)
        accepted=session.act('pilot:A',{'action_id':action['id'],'targets':[body.ref],'pay':'auto'})
        self.assertTrue(accepted.ok,accepted.summary);self.resolve(session)
        self.assertEqual(2,session.state.cards[body.object_id].counters['-1/-1'])
        self.assertEqual(0,session.state.cards[body.object_id].marked_damage)
        snakes=[c for c in session.state.cards.values() if c.object_kind=='token' and c.zone=='battlefield'
            and 'snake' in engine._type_parts(engine._effective_card_data(c)['type_line'])[1]]
        self.assertEqual(1,len(snakes));self.replay(session,load=True)

    def test_actual_copied_entry_observers_get_own_counters_and_triggers(self):
        session=self.session(286008);engine=session.engine
        body=self.add(engine,'Generic Counter Put Entry Observer');body.counters['+1/+1']=7
        spell=self.add(engine,'Generic Counter Entry Copies',zone='hand')
        action=self.ready(session,spell,{});self.checkpoint(session)
        accepted=session.act('pilot:A',{'action_id':action['id'],'targets':[body.ref],'pay':'auto'})
        self.assertTrue(accepted.ok,accepted.summary);self.resolve(session)
        copies=[card for card in session.state.cards.values() if card.object_kind=='token' and card.zone=='battlefield']
        self.assertEqual(2,len(copies));self.assertEqual([2,2],sorted(c.counters['+1/+1'] for c in copies))
        self.assertEqual(11,len(session.state.players['A'].zones['hand']))
        self.assertEqual(7,session.state.cards[body.object_id].counters['+1/+1'])
        self.replay(session,load=True)

    def test_resolved_zero_counter_owner_creates_no_occurrence(self):
        from types import SimpleNamespace
        from quorune.counter_placement_events import dispatch_prepared_counter_events
        from unittest.mock import Mock
        event=SimpleNamespace(kind='counter.place',children=(),affected_object=SimpleNamespace(object_id='unneeded'),
            payload={'amount':0},event_id='prevented-counter')
        host=SimpleNamespace(state=SimpleNamespace(cards={}),_dispatch_semantic_event=Mock())
        dispatch_prepared_counter_events(host,SimpleNamespace(events=(event,)),reason='Resolved zero owner diagnostic')
        host._dispatch_semantic_event.assert_not_called()

    def test_counter_event_pending_source_new_incarnation_rejects_unchanged_hash(self):
        session=self.session(286010);engine=session.engine
        source=self.add(engine,'Fathom Mage');self.add(engine,'Branching Evolution');self.add(engine,'Hardened Scales')
        spell=self.add(engine,'Generic Counter Event Two',zone='hand')
        action=self.ready(session,spell,{})
        accepted=session.act('pilot:A',{'action_id':action['id'],'targets':[source.ref],'pay':'auto'})
        self.assertTrue(accepted.ok,accepted.summary)
        pending=self.resolve(session);self.assertEqual('replacement.order',pending.kind)
        packet=session.packet('pilot:A',full=True)['decision'];choice=packet['ctx']['options'][0]['id']
        engine.move_card(source.object_id,'exile',log=False)
        engine.move_card(source.object_id,'battlefield',controller='A',log=False)
        before=authoritative_state_hash(session.state)
        result=session.act('pilot:A',{'action_id':'choose','replacement':choice})
        self.assertFalse(result.ok);self.assertEqual(before,authoritative_state_hash(session.state))

    def test_simultaneous_entry_owner_seals_full_counter_set_before_discovery(self):
        session=self.session(286011);engine=session.engine
        first=self.add(engine,'Generic Counter Put Entry Observer',zone='hand',ref='entry-first')
        second=self.add(engine,'Generic Counter Put Entry Observer',zone='hand',ref='entry-second')
        self.ready(session,first,{})
        before=authoritative_state_hash(session.state)
        original=engine._dispatch_semantic_event;seen=[]
        def observe(event,context,**kwargs):
            if event in {'counter.put','counter.single_put'}:
                self.assertEqual('battlefield',session.state.cards[first.object_id].zone)
                self.assertEqual('battlefield',session.state.cards[second.object_id].zone)
                self.assertEqual(2,session.state.cards[first.object_id].counters['+1/+1'])
                self.assertEqual(2,session.state.cards[second.object_id].counters['+1/+1'])
                seen.append((event,context['card']))
            return original(event,context,**kwargs)
        with patch.object(engine,'_dispatch_semantic_event',side_effect=observe):
            engine._move_cards_simultaneously([(first.object_id,'battlefield'),(second.object_id,'battlefield')],
                reason='Simultaneous entry owner diagnostic')
        self.assertEqual(4,sum(event=='counter.single_put' for event,_ in seen))

    def test_actual_queued_counter_trigger_keeps_controller_after_source_control_change(self):
        session=self.session(286012);engine=session.engine
        source=self.add(engine,'Generous Patron');body=self.add(engine,'Generic Bound Body',seat='C')
        counter=self.add(engine,'Generic Counter Event Two',zone='hand')
        control=self.add(engine,'Generic Counter Event Control',seat='B',zone='hand')
        action=self.ready(session,counter,{});self.checkpoint(session)
        accepted=session.act('pilot:A',{'action_id':action['id'],'targets':[body.ref],'pay':'auto'})
        self.assertTrue(accepted.ok,accepted.summary)
        while any(i.card_object_id==counter.object_id for i in engine.state.stack):
            result=session.act(session.pending_principals()[0],{'action_id':'pass'});self.assertTrue(result.ok,result.summary)
        self.order_triggers(session)
        trigger=next(i for i in engine.state.stack if i.source_object_id==source.object_id)
        self.assertEqual('A',trigger.controller)
        while session.pending_principals()[0]!='pilot:B':
            result=session.act(session.pending_principals()[0],{'action_id':'pass'});self.assertTrue(result.ok,result.summary)
        actions=session.packet('pilot:B',full=True)['decision']['ctx']['legal']['actions']
        action=next(row for row in actions if row.get('card')==control.ref)
        accepted=session.act('pilot:B',{'action_id':action['id'],'targets':[source.ref],'pay':'auto'})
        self.assertTrue(accepted.ok,accepted.summary);self.resolve(session)
        self.assertEqual('B',session.state.cards[source.object_id].controller)
        self.assertEqual(8,len(session.state.players['A'].zones['hand']))
        self.assertEqual(7,len(session.state.players['B'].zones['hand']))
        self.replay(session,load=True)

    def test_counter_dispatch_without_subscribers_skips_per_counter_iteration(self):
        session=self.session(286013);engine=session.engine
        body=self.add(engine,'Generic Bound Body')
        from quorune.counter_placement_event_model import CounterPlacementOccurrence
        from quorune.replacement.immutable import FrozenMap
        from quorune.counter_placement_events import dispatch_counter_placement_occurrences
        occurrence=CounterPlacementOccurrence(FrozenMap({'card':body.ref,'card_object_identity':body.logical_object_id,
            'event_id':'large-known-placement','placing_player':'A','controller':'A','owner':'A',
            'counter':'+1/+1','amount':1000000000}))
        with patch.object(engine,'_dispatch_semantic_event') as dispatched:
            dispatch_counter_placement_occurrences(engine,(occurrence,))
        dispatched.assert_not_called()

    def test_actual_any_kind_trigger_observes_one_multikind_instruction_once(self):
        session=self.session(286014);engine=session.engine
        source=self.add(engine,'Generous Patron');body=self.add(engine,'Generic Bound Body',seat='B')
        spell=self.add(engine,'Generic Counter Event Mixed Kinds',zone='hand')
        action=self.ready(session,spell,{});self.checkpoint(session)
        accepted=session.act('pilot:A',{'action_id':action['id'],'targets':[body.ref],'pay':'auto'})
        self.assertTrue(accepted.ok,accepted.summary);self.resolve(session)
        self.assertEqual(1,session.state.cards[body.object_id].counters['+1/+1'])
        self.assertEqual(1,session.state.cards[body.object_id].counters['vigilance'])
        self.assertEqual(8,len(session.state.players['A'].zones['hand']))
        self.replay(session,load=True)

    def test_counter_occurrence_omitted_dispatch_mutant_is_killed(self):
        from quorune import counter_placement_events as owner
        with patch.object(owner,'dispatch_prepared_counter_events',return_value=None):
            with self.assertRaises(AssertionError):self.test_actual_fathom_and_herd_distinguish_replaced_quantity_from_one_occurrence()

    def test_active_singular_placement_uses_the_caster_through_replacement_and_turn_limits(self):
        session = self.session(122824001)
        ant_man = self.add(session.engine, "Ant-Man, Colony Commander")
        knight = self.add(session.engine, "Knight of Wundagore")
        own = self.add(session.engine, "Generic Bound Body", ref="own-counter-recipient")
        foreign = self.add(session.engine, "Generic Bound Body", seat="B", ref="foreign-counter-recipient")
        doubler = self.add(session.engine, "Branching Evolution", seat="B")
        opponent_spell = self.add(session.engine, "Battlegrowth", seat="B", zone="hand", ref="opponent-placement")
        self_spell = self.add(session.engine, "Battlegrowth", zone="hand", ref="self-placement")
        foreign_spell = self.add(session.engine, "Battlegrowth", zone="hand", ref="foreign-placement")
        self.add(session.engine, "Forest", seat="B", ref="opponent-payment")
        for card in (ant_man, knight, doubler, opponent_spell):
            self.assert_closed(session, card)
        scenario.prepare_checkpoint(self, session, mana={"G": 3})

        self.cast(session, "B", opponent_spell, [own.ref])
        self.assertIsNone(self.resolve(session))
        self.assertEqual(1, session.state.cards[own.object_id].counters.get("+1/+1"))
        self.assertFalse(session.state.cards[knight.object_id].counters)
        self.assertFalse(any(card.is_token for card in session.state.cards.values()))

        self.cast(session, "A", self_spell, [knight.ref])
        self.assertIsNone(self.resolve(session))
        self.assertEqual(1, session.state.cards[knight.object_id].counters.get("+1/+1"))
        insects = [card for card in session.state.cards.values() if card.is_token and card.zone == "battlefield"]
        self.assertEqual(1, len(insects))
        self.assertEqual("A", insects[0].controller)

        session = self.replay(session, load=True)
        self.cast(session, "A", foreign_spell, [foreign.ref])
        self.assertIsNone(self.resolve(session))
        self.assertEqual(2, session.state.cards[foreign.object_id].counters.get("+1/+1"))
        self.assertEqual(2, session.state.cards[knight.object_id].counters.get("+1/+1"))
        self.assertEqual(1, sum(card.is_token and card.zone == "battlefield" for card in session.state.cards.values()))
        self.replay(session, load=True)

    def test_active_singular_any_counter_preserves_recipient_controller(self):
        session = self.session(122824002)
        watcher = self.add(session.engine, "Mikey & Leo, Chaos & Order")
        own = self.add(session.engine, "Generic Bound Body", ref="own-scar-recipient")
        foreign = self.add(session.engine, "Generic Bound Body", seat="B", ref="foreign-scar-recipient")
        first = self.add(session.engine, "Scar", zone="hand", ref="scar-foreign")
        second = self.add(session.engine, "Scar", zone="hand", ref="scar-own")
        scenario.prepare_checkpoint(self, session, watcher, first, mana={"B": 3, "R": 3})
        draws = len(session.state.players["A"].draw_history)
        for spell, target, expected_draws in ((first, foreign, draws), (second, own, draws + 1)):
            actions = session.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
            offer = next(action for action in actions if action["id"] == f"cast:{spell.ref}")
            black = next(option for option in offer["cost_options"] if option["requirements"]["B"] == 1)
            result = scenario.accepted_action(self, session.act, "pilot:A", {
                "action_id": offer["id"], "cost_option": black["id"], "targets": [target.ref], "pay": "auto",
            })
            self.assertIsNone(self.resolve(session))
            self.assertEqual(1, session.state.cards[target.object_id].counters.get("-1/-1"))
            self.assertEqual(expected_draws, len(session.state.players["A"].draw_history))
        self.replay(session, load=True)

    def test_existing_singular_subscription_derives_placement_runtime_authority(self):
        from quorune.card_programs import bind_semantic_program_runtime

        session = self.session(122824003)
        source = self.add(session.engine, "Fathom Mage")
        witness, = (entry for entry in session.engine.semantics.programs_for_oracle(source.oracle_id)
                    if entry.event == "counter.single_put")
        self.assertTrue(bind_semantic_program_runtime(
            witness, capability_registry=self.registry, profile="commander_review",
        )["strict"])
        capability = "trigger.event.normalized_counter_placement"
        dependencies = tuple(value for value in witness.capability_dependencies if value != capability)
        withdrawn = replace(witness, capability_dependencies=dependencies,
                            capability_closure=self.registry.closure(dependencies, profile="commander_review").to_dict())
        bound = bind_semantic_program_runtime(withdrawn, capability_registry=self.registry, profile="commander_review")
        self.assertFalse(bound["strict"])
        self.assertIn(f"capability:undeclared_runtime_dependency:{capability}", bound["blockers"])

    def test_grouped_counter_quantity_drives_damage_and_repeated_investigation(self):
        session = self.session(122824004)
        casey = self.add(session.engine, "Casey Jones, Back Alley Brute")
        lonis = self.add(session.engine, "Lonis, Genetics Expert")
        self.add(session.engine, "Branching Evolution")
        foreign = self.add(session.engine, "Generic Bound Body", seat="B")
        opponent = self.add(session.engine, "Battlegrowth", seat="B", zone="hand", ref="grouped-opponent")
        outside = self.add(session.engine, "Battlegrowth", zone="hand", ref="grouped-foreign-target")
        actual = self.add(session.engine, "Battlegrowth", zone="hand", ref="grouped-owned-target")
        self.add(session.engine, "Forest", seat="B", ref="grouped-opponent-mana")
        for card in (casey, lonis):
            self.assert_closed(session, card)
        scenario.prepare_checkpoint(self, session, mana={"G": 3})
        life = session.state.players["B"].life

        def clues():
            return sum(card.is_token and card.zone == "battlefield" and
                       "clue" in session.engine._effective_type_parts(card)[1]
                       for card in session.state.cards.values())

        self.cast(session, "B", opponent, [lonis.ref])
        self.assertIsNone(self.resolve(session))
        self.assertEqual(2, clues())
        self.assertEqual(life, session.state.players["B"].life)
        self.cast(session, "A", outside, [foreign.ref])
        self.assertIsNone(self.resolve(session))
        self.assertEqual(2, clues())
        self.assertEqual(life, session.state.players["B"].life)

        self.cast(session, "A", actual, [lonis.ref])
        self.assertEqual("semantic.target", self.resolve(session).kind)
        before = authoritative_state_hash(session.state)
        self.assertFalse(session.act("pilot:A", {"action_id": "choose", "targets": ["A"]}).ok)
        self.assertEqual(before, authoritative_state_hash(session.state))
        session = self.replay(session, load=True)
        selected = scenario.accepted_action(self, session.act, "pilot:A", {"action_id": "choose", "targets": ["B"]})
        self.assertIsNone(self.resolve(session))
        self.assertEqual(4, session.state.cards[lonis.object_id].counters.get("+1/+1"))
        self.assertEqual(4, clues())
        self.assertEqual(life - 2, session.state.players["B"].life)
        self.replay(session, load=True)

    def test_nest_reads_grouped_wither_counters_before_the_recipient_dies(self):
        from quorune.card_programs import bind_semantic_program_runtime

        session = self.session(122824005)
        nest = self.add(session.engine, "Nest of Scarabs")
        target = self.add(session.engine, "Grizzly Bears", seat="B")
        blast = self.add(session.engine, "Puncture Blast", zone="hand")
        for card in (nest, blast):
            self.assert_closed(session, card)
        witness, = (entry for entry in session.engine.semantics.programs_for_oracle(nest.oracle_id)
                    if entry.event == "counter.put")
        unnamed = {"all": [clause for clause in witness.event_condition["all"] if clause.get("field") != "counter"]}
        for malformed in (replace(witness, event="counter.single_put"), replace(witness, event_condition=unnamed)):
            rejected = bind_semantic_program_runtime(malformed, capability_registry=self.registry, profile="commander_review")
            self.assertFalse(rejected["strict"])
            self.assertTrue(any("Counter amounts require a grouped placement event" in reason for reason in rejected["blockers"]))

        scenario.prepare_checkpoint(self, session, mana={"C": 3, "R": 2})
        self.cast(session, "A", blast, [target.ref])
        self.assertIsNone(self.resolve(session))
        self.assertEqual("graveyard", session.state.cards[target.object_id].zone)
        insects = [card for card in session.state.cards.values() if card.is_token and card.zone == "battlefield"]
        self.assertEqual(3, len(insects))
        self.assertTrue(all(card.controller == "A" for card in insects))
        self.replay(session, load=True)


@bind_witness_methods(CounterPlacementEventRuntimeTests, "order_triggers")
class RecipientCounterDamageNativeTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / "recipient-counter-damage.sqlite3"
        fixtures = ROOT / "tests" / "fixtures"
        build_fixture_database([fixtures / name for name in (
            "bound-effect-program-cards.json", "counter-replacement-cards.json", "counter-doubling-cards.json",
            "counter-placement-event-cards.json", "optional-draw-attack-restriction-cards.json",
            "target-player-sequence-cards.json", "event-spell-copy-cards.json", "damage-result-cards.json",
            "revealed-top-card-mana-value-cards.json", "counter-prohibition-cards.json",
        )], path)
        finish_bound_native_database(cls, path, deck_name="Recipient counter damage")


    def _source(self, seed):
        game = self.session(seed)
        source = self.add(game.engine, "All Will Be One")
        self.assert_closed(game, source)
        return game, source

    def _targets(self, game, targets):
        for ref in targets:
            self.order_triggers(game)
            self.assertEqual("semantic.target", game.state.pending_decision.kind)
            result = scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "choose", "targets": [ref]})

    def test_all_will_be_one_exact_compiler_pins_the_recipient_and_target_roles(self):
        from quorune.recipient_counter_occurrences import RECIPIENT_COUNTER_EVENT
        from quorune.rules.recipient_counter_damage import RECIPIENT_COUNTER_DAMAGE_CAPABILITY

        record = self.db.lookup("All Will Be One", fuzzy=False)
        def witness():
            ir = compile_oracle_card(record, capability_registry=self.registry)
            self.assertEqual("exact", ir.status, ir.material_residuals)
            node = ir.faces[0].nodes[0]
            self.assertEqual(RECIPIENT_COUNTER_EVENT, node.event)
            self.assertEqual("opponent", node.target_schema["controller_relation"])
            self.assertIn(RECIPIENT_COUNTER_DAMAGE_CAPABILITY, node.capability_dependencies)
        witness()
        with patch("quorune.compiler.event_counter_results.recipient_counter_damage_result", return_value=None):
            with self.assertRaises(AssertionError):
                witness()

    def test_all_will_be_one_preserves_post_replacement_amount_target_roles_and_departed_source(self):
        game, source = self._source(286101)
        body = self.add(game.engine, "Generic Bound Body")
        self.add(game.engine, "Branching Evolution")
        self.add(game.engine, "Hardened Scales")
        spell = self.add(game.engine, "Generic Counter Event Two", zone="hand")
        opponent_body = self.add(game.engine, "Generic Bound Body", seat="C", ref="awbo-opposing-creature")
        walker = self.add(game.engine, "Generic Protected Walker", seat="B", ref="awbo-opposing-walker")
        walker.counters["loyalty"] = 9
        own_walker = self.add(game.engine, "Generic Protected Walker", ref="awbo-own-walker")
        own_walker.counters["loyalty"] = 9
        battle = self.add(game.engine, "Generic Protected Battle", seat="B")
        battle.counters["defense"] = 4
        battle.battle_protector = "C"
        land = self.add(game.engine, "Karn's Bastion", seat="D")
        removal = self.add(game.engine, "Disenchant", seat="B", zone="hand", ref="awbo-hidden-removal")
        for i in range(2):
            self.add(game.engine, "Generic Bound Plains", seat="B", ref=f"awbo-b-land-{i}")
        scenario.prepare_checkpoint(self, game)
        self.cast(game, "A", spell, [body.ref])
        pending = self.resolve(game)
        self.assertEqual("replacement.order", pending.kind)
        self.assertEqual({}, game.state.cards[body.object_id].counters)
        game = self.replay(game, load=True)
        while game.state.pending_decision.kind == "replacement.order":
            options = game.packet("pilot:A", full=True)["decision"]["ctx"]["options"]
            result = game.act("pilot:A", {"action_id": "choose", "replacement": options[0]["id"]})
            self.assertTrue(result.ok, result.summary)
        self.assertEqual("semantic.target", self.resolve(game).kind)
        packet = game.packet("pilot:A", full=True)["decision"]
        self.assertNotIn(removal.ref, str(packet))
        legal = packet["ctx"]["target_schema"]["groups"][0]["legal_refs"]
        self.assertEqual({"B", "C", "D", opponent_body.ref, walker.ref}, set(legal))
        before = authoritative_state_hash(game.state)
        for wrong in ("A", body.ref, own_walker.ref, battle.ref, land.ref):
            result = game.act("pilot:A", {"action_id": "choose", "targets": [wrong]})
            self.assertFalse(result.ok, wrong)
            self.assertEqual(before, authoritative_state_hash(game.state))
        game = self.replay(game, load=True)
        self._targets(game, [walker.ref])
        dealt = game.state.cards[body.object_id].counters["+1/+1"]
        self.assertIn(dealt, (5, 6))
        pending = next(item for item in game.state.stack if item.source_object_id == source.object_id)
        self.assertEqual(dealt, pending.context["amount"])
        self.cast(game, "B", removal, [source.ref])
        self.resolve_top(game)
        self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
        pending = next(item for item in game.state.stack if item.source_object_id == source.object_id)
        self.assertEqual("battlefield", pending.context["source_damage_snapshot"]["zone"])
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(9 - dealt, game.state.cards[walker.object_id].counters["loyalty"])
        self.assertEqual(9, game.state.cards[own_walker.object_id].counters["loyalty"])
        self.replay(game, load=True)

    def test_all_will_be_one_counts_counters_from_the_actual_battlefield_entry(self):
        game, source = self._source(286105)
        card = self.add(game.engine, "Feral Hydra", zone="hand")
        scenario.prepare_checkpoint(self, game, mana={"C": 2, "G": 1})
        action = self.action(game, "A", card)
        result = game.act("pilot:A", {"action_id": action["id"], "x": 2, "pay": "auto"})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual("semantic.target", self.resolve(game).kind)
        self._targets(game, ["C"])
        occurrence, = (item.context for item in game.state.stack if item.source_object_id == source.object_id)
        current = game.state.cards[card.object_id]
        self.assertEqual(("battlefield", 2), (current.zone, current.counters["+1/+1"]))
        self.assertEqual((current.ref, current.logical_object_id, "A", 2),
                         tuple(occurrence[k] for k in ("recipient", "recipient_logical_id", "placing_player", "amount")))
        before = game.state.players["C"].life
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(before - 2, game.state.players["C"].life)
        self.replay(game, load=True)

    def test_all_will_be_one_does_not_trigger_for_prohibited_counter_placements(self):
        game, source = self._source(286106)
        self.add(game.engine, "Solemnity", seat="B")
        body = self.add(game.engine, "Generic Bound Body")
        spell = self.add(game.engine, "Generic Counter Event Two", zone="hand")
        scenario.prepare_checkpoint(self, game)
        self.cast(game, "A", spell, [body.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual({}, game.state.cards[body.object_id].counters)
        self.assertFalse(any(item.source_object_id == source.object_id for item in game.state.stack))
        self.replay(game, load=True)

    def _proliferate(self, game, seat, bastion, refs):
        self.priority(game, seat)
        actions = game.packet(f"pilot:{seat}", full=True)["decision"]["ctx"]["legal"]["actions"]
        action, = (row for row in actions if row["id"].startswith(f"activate:{bastion.ref}:")
                   and "proliferate" in row["label"].casefold())
        result = scenario.accepted_action(self, game.act, f"pilot:{seat}", {"action_id": action["id"], "pay": "auto"})
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        result = scenario.accepted_action(self, game.act, f"pilot:{seat}", {"action_id": "choose", "objects": refs})

    def test_all_will_be_one_groups_counter_kinds_per_recipient_and_checks_the_placing_player(self):
        game, source = self._source(286102)
        first = self.add(game.engine, "Karn's Bastion", ref="awbo-a-bastion")
        second = self.add(game.engine, "Karn's Bastion", seat="B", ref="awbo-b-bastion")
        body = self.add(game.engine, "Generic Bound Body", ref="awbo-mixed-recipient")
        body.counters.update({"charge": 1, "+1/+1": 1})
        game.state.players["B"].poison = 1
        for seat in "AB":
            for i in range(4):
                self.add(game.engine, "Generic Bound Plains", seat=seat, ref=f"awbo-{seat}-bastion-land-{i}")
        scenario.prepare_checkpoint(self, game)
        self._proliferate(game, "B", second, [body.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual({"charge": 2, "+1/+1": 2}, game.state.cards[body.object_id].counters)
        before = game.state.players["C"].life
        self._proliferate(game, "A", first, [body.ref, "B"])
        game = self.replay(game, load=True)
        self._targets(game, ["C", "C"])
        events = [item.context for item in game.state.stack if item.source_object_id == source.object_id]
        self.assertEqual({(body.ref, 2), ("B", 1)}, {(event["recipient"], event["amount"]) for event in events})
        self.assertEqual({"A"}, {event["placing_player"] for event in events})
        by_ref = {event["recipient"]: event["counter_kinds"] for event in events}
        self.assertEqual({"charge": 1, "+1/+1": 1}, by_ref[body.ref])
        self.assertEqual({"poison": 1}, by_ref["B"])
        self.assertIsNone(self.resolve(game))
        self.assertEqual(before - 3, game.state.players["C"].life)
        self.replay(game, load=True)

    def test_all_will_be_one_groups_simultaneous_toxic_on_one_player(self):
        game, source = self._source(286103)
        attackers = [self.add(game.engine, "Crawling Chorus", ref=f"awbo-toxic-{i}") for i in range(2)]
        for card in attackers:
            card.acquired_control_turn_count = -1
        game.state.players["C"].life = 25
        scenario.prepare_checkpoint(self, game)
        self.attack(game, [(card, "B") for card in attackers])
        for _ in range(28):
            decision = game.state.pending_decision
            if decision.kind == "semantic.target":
                break
            if decision.kind == "priority":
                command = {"action_id": "pass"}
            elif decision.kind == "combat.blockers":
                command = {"action_id": "block", "blocks": {}}
            else:
                self.fail(f"Expected a combat decision, got {decision.kind}")
            result = scenario.accepted_action(self, game.act, game.pending_principals()[0], command)
        self.assertEqual(2, game.state.players["B"].poison)
        self._targets(game, ["C"])
        trigger, = (item for item in game.state.stack if item.source_object_id == source.object_id)
        self.assertEqual(("B", "A", 2), tuple(trigger.context[key] for key in ("recipient", "placing_player", "amount")))
        self.assertEqual(2, len(trigger.context["counter_event_ids"]))
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(23, game.state.players["C"].life)
        self.replay(game, load=True)


if __name__=='__main__':unittest.main()
