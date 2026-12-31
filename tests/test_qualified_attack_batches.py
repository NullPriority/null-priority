"""Pinned CR508/603: qualified declaration counts and recipient grouping."""
import scenario_protocol_fixture as scenario
from quorune.rules.capabilities import read_capability_registry_document

from copy import deepcopy
from dataclasses import replace
import json,tempfile,unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from common import ROOT
from test_qualified_zone_event_queries import query_record
import test_qualified_attack_subjects as native
from quorune.attack_batch_model import (QualifiedAttackBatchSpec,ATTACK_BATCH_CONDITION,
    ATTACK_BATCH_CONTEXT,QUALIFIED_ATTACK_BATCH_CAPABILITY as CAPABILITY)
from quorune.attack_batch_model import DECLARED_ATTACK_POWER_CAPABILITY, DECLARED_ATTACK_POWER_COVERAGE
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition,DeckEntry
from quorune.object_predicate import ObjectQuerySpec
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.attack_batches import qualified_attack_match_count,attack_batch_aggregation_scope
from quorune.rules.qualified_attacks import attack_characteristic_context
from quorune.object_query import ObjectQueryResult
from scripts.build_test_database import build_fixture_database
from native_database_fixture import native_database_teardown


class QualifiedAttackBatchCompilerTests(unittest.TestCase):
    def test_defended_attack_filter_binds_recipient_kind_and_source_controller(self):
        from quorune.qualified_attack_model import QUALIFIED_ATTACK_CAPABILITY
        from quorune.rules.qualified_attacks import qualified_attack_runtime_dependencies

        text = 'Whenever a creature attacks you or a planeswalker you control, draw a card.'
        registry = load_default_capability_registry()
        ir = compile_oracle_card(query_record(text), capability_registry=registry)
        self.assertEqual('exact', ir.status, ir.material_residuals)
        node, = ir.faces[0].nodes
        defender = {'field': 'defending_player', 'op': 'eq', 'value': '$source.controller'}
        kind = {'field': 'attacked_recipient_kind', 'op': 'in', 'value': ['player', 'planeswalker']}
        self.assertEqual({'all': [defender, kind]}, node.event_condition)
        self.assertIn(QUALIFIED_ATTACK_CAPABILITY, node.capability_dependencies)
        program = SimpleNamespace(event=node.event, event_condition=node.event_condition)
        self.assertEqual((QUALIFIED_ATTACK_CAPABILITY,), qualified_attack_runtime_dependencies(program))
        for invalid in (kind, {'any': [defender, kind]}, {'all': [defender, {**kind, 'value': ['battle']}]}):
            with self.assertRaises(ValueError):
                qualified_attack_runtime_dependencies(SimpleNamespace(event=node.event, event_condition=invalid))

    def test_batch_subjects_and_explicit_grouping_are_closed_and_versioned(self):
        registry=load_default_capability_registry()
        for head,minimum,group in (
            ('Whenever you attack with one or more Lizards',1,'declaration'),
            ('Whenever one or more nontoken Vampires you control attack',1,'declaration'),
            ('Whenever you attack with two or more creatures with flying',2,'declaration'),
            ('Whenever you attack with one or more creatures with counters on them',1,'declaration'),
            ('Whenever you attack with five or more Soldiers',5,'declaration'),
            ('Whenever you attack with one or more creatures with power 4 or greater',1,'declaration'),
            ('Whenever one or more Halflings you control attack a player',1,'player'),
            ('Whenever two or more creatures you control attack a player',2,'player'),
            ('Whenever you attack a player or planeswalker with one or more creatures with power 1 or less',1,'player_or_planeswalker')):
            text=head+', draw a card.';ir=compile_oracle_card(query_record(text),capability_registry=registry)
            self.assertEqual('exact',ir.status,(text,ir.material_residuals))
            node=ir.faces[0].nodes[0];self.assertIn('one_or_more_event_batch',node.runtime_coverage);self.assertIn(CAPABILITY,node.capability_dependencies)
            from quorune.attack_batch_model import attack_batch_conditions
            spec=attack_batch_conditions(node.event_condition)[0]
            self.assertEqual((minimum,group),(spec.minimum,spec.grouping));self.assertEqual(spec,QualifiedAttackBatchSpec.from_dict(spec.to_dict()))
        for text in ('Whenever you attack with X or more creatures, draw a card.',
                'Whenever one or more chosen creatures you control attack, draw a card.',
                'Whenever one or more Halflings you control attack a battle, draw a card.',
                'Whenever one or more Dragons you control attack, it gets +1/+1 until end of turn.',
                'Whenever two or more creatures you control attack a player, rewrite history.'):
            self.assertNotEqual('exact',compile_oracle_card(query_record(text),capability_registry=registry).status,text)

    def row(self,ref,recipient='B',kind='player',*,flying=True,counters=None,power=1,subtypes=('bird',)):
        public=ObjectQueryResult(ref,ref,'Attacker','A','A','battlefield',types=('creature',),subtypes=subtypes,
            keywords=('flying',) if flying else (),counters=counters or {},effective_power=power,effective_toughness=2,attacking=True,tapped=True)
        host=SimpleNamespace(state=SimpleNamespace(qualified_attack_facts_version=1),_public_object_query_result=lambda card:public)
        return {'reference':ref,'logical_object_id':ref+'@1','controller':'A','recipient_kind':kind,'recipient':recipient,
            'recipient_logical_object_id':None if kind=='player' else recipient+'@1',
            'defending_player':'B' if kind!='player' else recipient,'characteristics':attack_characteristic_context(host,None)}

    def condition(self,query,minimum=1,grouping='declaration'):
        spec=QualifiedAttackBatchSpec(query,minimum,grouping)
        return {'field':ATTACK_BATCH_CONDITION,'op':'gte','value':minimum,'attack_batch':spec.to_dict()}

    def test_matching_minimum_and_recipient_matrix_use_sealed_values_without_mutation(self):
        source=SimpleNamespace(ref='observer',controller='A');query=ObjectQuerySpec(zones=('battlefield',),types_all=('creature',),keywords_all=('flying',))
        rows=[self.row('a'),self.row('b','C'),self.row('c','walker-1','planeswalker'),self.row('d','walker-2','planeswalker'),self.row('e','battle-1','battle'),self.row('f',flying=False)]
        context={'card':'a','defender':'B','attacked_recipient_kind':'player',ATTACK_BATCH_CONTEXT:rows};before=deepcopy(context)
        self.assertEqual(5,qualified_attack_match_count(source,self.condition(query,2),context));self.assertEqual(before,context)
        self.assertEqual(1,qualified_attack_match_count(source,self.condition(query,2,'player'),context))
        for ref,target,kind in (('b','C','player'),('c','walker-1','planeswalker'),('d','walker-2','planeswalker')):
            current={**context,'card':ref,'defender':target,'attacked_recipient_kind':kind}
            condition=self.condition(query,1,'player_or_planeswalker')
            self.assertEqual(1,qualified_attack_match_count(source,condition,current))
            program=SimpleNamespace(event_condition=condition)
            self.assertEqual(target,attack_batch_aggregation_scope(program,current)['attacked_recipient'])
        battle={**context,'card':'e','defender':'battle-1','attacked_recipient_kind':'battle'}
        self.assertEqual(0,qualified_attack_match_count(source,self.condition(query,1,'player_or_planeswalker'),battle))
        nonmatching={**context,'card':'f'}
        self.assertEqual(0,qualified_attack_match_count(source,self.condition(query,2),nonmatching))
        for change in ({'minimum':True},{'schema_version':True},{'grouping':'defending_controller'},{'exclude_source':'yes'}):
            with self.assertRaises(ValueError):QualifiedAttackBatchSpec.from_dict({**QualifiedAttackBatchSpec(query).to_dict(),**change})
        for altered in ({**context,ATTACK_BATCH_CONTEXT:rows+[rows[0]]},{**context,ATTACK_BATCH_CONTEXT:[]},
                {**context,'defender':'C'}):
            with self.assertRaises(ValueError):qualified_attack_match_count(source,self.condition(query,1,'player'),altered)

    def test_snapshot_codec_rejects_contradictory_facts_and_counts_total_counters(self):
        from quorune.object_predicate import PermanentStatePredicateSpec
        source=SimpleNamespace(ref='observer',controller='A')
        query=ObjectQuerySpec(zones=('battlefield',),types_all=('creature',),state_predicate=PermanentStatePredicateSpec(minimum_total_counter_count=3))
        row=self.row('a',counters={'charge':4});context={'card':'a','defender':'B','attacked_recipient_kind':'player',ATTACK_BATCH_CONTEXT:[row]}
        self.assertEqual(1,qualified_attack_match_count(source,self.condition(query),context))
        for mutate in (lambda r:r['characteristics'].update(attacker_characteristics_version=True),
                lambda r:r['characteristics'].update(attacker_characteristics_token=1),
                lambda r:r['characteristics'].update(attacker_characteristics_total_counters=0),
                lambda r:r.update(defending_player='C'),lambda r:r.update(extra=None)):
            altered=deepcopy(context);mutate(altered[ATTACK_BATCH_CONTEXT][0])
            with self.assertRaises(ValueError):qualified_attack_match_count(source,self.condition(query),altered)
        from quorune.attack_batch_model import attack_batch_conditions
        condition=self.condition(query)
        with self.assertRaises(ValueError):attack_batch_conditions({**condition,'value':True})
        with self.assertRaises(ValueError):attack_batch_conditions({**condition,'value':2})

    def attack_event(self, *recipients):
        from test_attack_transitions import _Query, _participant
        from quorune.attack_transition_model import build_attack_transition

        query = _Query()
        query.attackers = tuple(f"attacker-{i}" for i in range(len(recipients)))
        query.sources = query.attackers
        query.participants = {key: _participant(key, f"A0{i}") for i, key in enumerate(query.attackers)}
        query.recipients = dict(zip(query.attackers, recipients))
        return build_attack_transition(query)

    def test_declared_keyword_instances_survive_removal_and_exclude_withdrawn_payer(self):
        from test_attack_transitions import _Query, _participant, _spec
        from quorune.ability_fragments import CombatKeywordTriggerKind
        from quorune.attack_transition_model import (
            AttackTransitionEvent, build_attack_transition, derive_attack_keyword_trigger_occurrences,
        )

        query = _Query()
        spec = _spec(CombatKeywordTriggerKind.DECAYED)
        query.participants["attacker-a"] = _participant("attacker-a", "A01", spec, spec)
        query.participants["payer"] = _participant("payer", "A02", spec)
        query.attackers = query.sources = ("attacker-a", "payer")
        query.recipients["payer"] = query.recipients["attacker-a"]
        from quorune.combat_relationship_state import AttackDeclarationAssignment, commit_attack_declaration
        from quorune.model import CombatState

        cards = {key: SimpleNamespace(zone="battlefield", controller="A", phased_out=False, attacking=None)
                 for key in query.attackers}
        proposed = tuple(AttackDeclarationAssignment(key, "B", "player", "B") for key in query.attackers)
        cards["payer"].zone = "graveyard"
        combat = CombatState()
        committed = commit_attack_declaration(combat, cards, controller="A", assignments=proposed)
        self.assertEqual({"attacker-a": "B"}, combat.attackers)
        self.assertIsNone(cards["payer"].attacking)
        query.attackers = tuple(a.attacker_object_id for a in committed)
        query.sources = tuple(key for key in query.sources if cards[key].zone == "battlefield")
        event = build_attack_transition(query)
        query.participants.clear()
        query.attackers = query.sources = ()
        for declaration in (event, AttackTransitionEvent.from_dict(event.to_dict())):
            triggers = derive_attack_keyword_trigger_occurrences(declaration)
            self.assertEqual([("attacker-a", 0), ("attacker-a", 1)],
                             [(t.source.object_id, t.instance_index) for t in triggers])
        self.assertIsNone(build_attack_transition(query))

    def test_dispatch_preserves_original_attacker_after_capture_and_rejects_stale_capture(self):
        from test_attack_transitions import _Query, _participant, _spec
        from quorune import attack_transition_engine_adapter as adapter
        from quorune.ability_fragments import CombatKeywordTriggerKind
        from quorune.attack_counter_triggers import AttackPlayerLifeSnapshot, PlayerLifeTotal
        from quorune.errors import StateInvariantError

        query = _Query()
        spec = _spec(CombatKeywordTriggerKind.DECAYED)
        original = _participant("attacker-a", "A01", spec, spec)
        query.participants["attacker-a"] = original
        seats = tuple("ABCD")
        query.player_life_snapshot = lambda: AttackPlayerLifeSnapshot(
            tuple(PlayerLifeTotal(p, 40) for p in seats))
        refs, events = [], []
        cards = {original.object_id: SimpleNamespace(
            ref=original.reference, logical_object_id="new", zone="battlefield",
            phased_out=False, annotations={}, hidden="private hand marker",
        )}

        def next_ref(prefix):
            refs.append(prefix + str(len(refs)))
            return refs[-1]

        def dispatch(name, payload, **kwargs):
            events.append((name, payload))
            return ()

        def remove_after_capture(*args):
            cards.clear()
            return (), ()

        host = SimpleNamespace(
            state=SimpleNamespace(cards=cards, players={}, monarch=None), seats=seats,
            semantics=SimpleNamespace(programs_for_event=lambda event: ()),
            _next_ref=next_ref, _stable_runtime_id=lambda kind, ref: kind + ref,
            _dispatch_semantic_event=dispatch, _log=lambda *args, **kwargs: None,
        )
        with (patch.object(adapter, "EngineAttackTransitionQuery", return_value=query),
              patch.object(adapter, "_begin_attack_event_discovery", side_effect=remove_after_capture),
              patch("quorune.ring_triggers.ring_attack_stack_items", return_value=()),
              patch("quorune.rules.attack_trigger_copy.append_attack_trigger_observers")):
            with self.assertRaises(StateInvariantError):
                adapter.attack_transition_stack_items(host)
            self.assertEqual(([], []), (refs, events))
            cards[original.object_id].logical_object_id = original.logical_object_id
            items = adapter.attack_transition_stack_items(host)
        self.assertEqual({}, cards)
        self.assertEqual(["attacker-a", "attacker-a"], [item.source_object_id for item in items])
        self.assertEqual([0, 1], [item.context["attack_keyword_trigger"]["instance_index"] for item in items])
        self.assertEqual([("creature.attacks", "A01", "B")],
                         [(name, data["card"], data["defender"]) for name, data in events])
        self.assertNotIn("private hand marker", repr((events, items)))

    def test_attacks_with_matches_declared_walker_and_excludes_entries(self):
        from quorune.attack_recipient_model import AttackRecipient, AttackRecipientKind
        from quorune.rules.attack_batches import declared_attack_groups

        walker = AttackRecipient(AttackRecipientKind.PLANESWALKER, "W", "B", "W@1")
        other = replace(walker, reference="V", logical_object_id="V@1")
        event = self.attack_event(walker, other)
        groups = declared_attack_groups(event)
        self.assertEqual((event.assignments[0],), groups.attacks_with("A", walker))
        self.assertEqual((), groups.attacks_with("A", replace(walker, logical_object_id="W@2")))
        self.assertEqual((), declared_attack_groups(self.attack_event()).attacks_with("A", walker))

    def test_attacked_battle_occurs_once_and_conflicting_incarnations_fail(self):
        from quorune.attack_recipient_model import AttackRecipient, AttackRecipientKind
        from quorune.rules.attack_batches import declared_attack_groups

        battle = AttackRecipient(AttackRecipientKind.BATTLE, "siege", "D", "siege@1")
        event = self.attack_event(battle, battle)
        self.assertEqual(((battle, event.assignments),), declared_attack_groups(event).by_recipient)
        self.assertEqual((), declared_attack_groups(None).by_recipient)
        for invalid in (replace(battle, logical_object_id="siege@2"),
                        replace(battle, defending_player="C"), replace(battle, reference="alias")):
            with self.assertRaises(ValueError):
                declared_attack_groups(self.attack_event(battle, invalid))

    def test_live_entry_relationships_never_extend_or_start_a_declaration(self):
        from quorune.attack_recipient_model import AttackRecipient, AttackRecipientKind
        from quorune.combat_relationship_state import AttackDeclarationAssignment, commit_attack_declaration
        from quorune.model import CombatState
        from quorune.rules.attack_batches import declared_attack_groups, direct_player_attack_facts

        direct = AttackRecipient(AttackRecipientKind.PLAYER, "D", "D")
        targets = (direct, AttackRecipient(AttackRecipientKind.PLANESWALKER, "W", "B", "W@1"),
                   AttackRecipient(AttackRecipientKind.BATTLE, "S", "C", "S@1"))
        for target in targets:
            with self.subTest(kind=target.kind):
                combat = CombatState()
                late = SimpleNamespace(zone="battlefield", controller="A", phased_out=False, attacking=None)
                empty = self.attack_event()
                declaration = self.attack_event(target)
                assignment = AttackDeclarationAssignment(
                    "entrant", target.reference, target.kind.value, target.defending_player,
                    target.logical_object_id,
                )
                commit_attack_declaration(
                    combat, {"entrant": late}, controller="A", assignments=(assignment,), preserve_bands=True,
                )
                self.assertEqual(target.reference, late.attacking)
                self.assertEqual({"entrant": target.reference}, combat.attackers)
                self.assertEqual((), declared_attack_groups(empty).by_recipient)
                self.assertEqual((), direct_player_attack_facts(empty, None))
                self.assertEqual(declaration.assignments, declared_attack_groups(declaration).attacks_with("A", target))
                self.assertEqual(["attacker-0"], [a.attacker_object_id for a in declaration.assignments])
                self.assertEqual([1] if target == direct else [], [
                    row["attacker_count"] for row in direct_player_attack_facts(declaration, None)
                ])

    def test_each_matching_creature_occurs_only_for_its_attacking_controller(self):
        from quorune.attack_recipient_model import AttackRecipient, AttackRecipientKind
        from quorune.rules.attack_batches import declared_attack_groups

        player = AttackRecipient(AttackRecipientKind.PLAYER, "C", "C")
        groups = declared_attack_groups(self.attack_event(player, player))
        self.assertEqual(["attacker-0", "attacker-1"],
                         [a.attacker_object_id for a in groups.attacks_with("A")])
        self.assertEqual((), groups.attacks_with("B"))

    def test_one_attacking_player_across_split_defenders_and_none_without_declaration(self):
        from quorune.attack_recipient_model import AttackRecipient, AttackRecipientKind
        from quorune.rules.attack_batches import declared_attack_groups

        event = self.attack_event(*(AttackRecipient(AttackRecipientKind.PLAYER, p, p) for p in "BCD"))
        self.assertEqual(("A",), declared_attack_groups(event).attacking_players)
        self.assertEqual((), declared_attack_groups(self.attack_event()).attacking_players)

    def test_direct_player_groups_replay_in_seat_order_without_permanent_or_entry_leaks(self):
        from quorune.attack_transition_model import AttackRecipient, AttackRecipientKind, AttackTransitionEvent
        from quorune.rules.attack_batches import direct_player_attack_facts

        walker = AttackRecipient(AttackRecipientKind.PLANESWALKER, "W", "D", "W@1")
        battle = AttackRecipient(AttackRecipientKind.BATTLE, "S", "B", "S@1")
        b = AttackRecipient(AttackRecipientKind.PLAYER, "B", "B")
        c = AttackRecipient(AttackRecipientKind.PLAYER, "C", "C")
        event = self.attack_event(c, b, walker, battle, c)
        expected = [
            {"player": "A", "defender": "B", "attacker_count": 1, "defender_has_initiative": False},
            {"player": "A", "defender": "C", "attacker_count": 2, "defender_has_initiative": True},
        ]
        for snapshot in (event, AttackTransitionEvent.from_dict(event.to_dict())):
            self.assertEqual(expected, [dict(row) for row in direct_player_attack_facts(snapshot, "C")])
        self.assertEqual((), direct_player_attack_facts(self.attack_event(walker, battle), "B"))
        self.assertEqual((), direct_player_attack_facts(self.attack_event(), "B"))

    def test_trigger_keys_coalesce_per_recipient_or_across_the_declaration(self):
        from quorune.attack_transition_model import AttackRecipient, AttackRecipientKind, AttackTransitionEvent
        from quorune.rules.aggregated_arrival_counters import capture_trigger_aggregation_context
        from quorune.rules.attack_batches import seal_attack_declaration

        walker = AttackRecipient(AttackRecipientKind.PLANESWALKER, "W", "B", "W@1")
        second = replace(walker, reference="V", logical_object_id="V@1")
        direct = AttackRecipient(AttackRecipientKind.PLAYER, "C", "C")
        event = self.attack_event(walker, direct, walker, second)
        query = ObjectQuerySpec(zones=("battlefield",), types_all=("creature",))
        source = SimpleNamespace(controller="A", ref="observer", logical_object_id="observer@1")

        def keys(snapshot, grouping):
            condition = self.condition(query, 1, grouping)
            program = SimpleNamespace(event_condition=condition, effects=(), key="test-trigger",
                                      coverage=("one_or_more_event_batch",))
            facts = {p.object_id: self.row(p.reference)["characteristics"] for p in snapshot.participants}
            rows = seal_attack_declaration(snapshot, facts)
            result = []
            for row in rows:
                context = {
                    "attack_transition": snapshot.to_dict(), "event_id": snapshot.transition_id,
                    "card": row["reference"], "defender": row["recipient"],
                    "attacked_recipient_kind": row["recipient_kind"], ATTACK_BATCH_CONTEXT: rows,
                }
                if qualified_attack_match_count(source, condition, context):
                    stack = {}
                    capture_trigger_aggregation_context(stack, program, source, "creature.attacks", context)
                    result.append(stack["one_or_more_aggregation_id"])
            return result

        grouped = keys(event, "player_or_planeswalker")
        self.assertEqual(4, len(grouped))
        self.assertEqual(grouped[0], grouped[2])
        self.assertEqual(3, len(set(grouped)))
        self.assertEqual(grouped, keys(AttackTransitionEvent.from_dict(event.to_dict()), "player_or_planeswalker"))
        self.assertEqual([grouped[1]], keys(event, "player"))
        whole = keys(event, "declaration")
        self.assertEqual([whole[0]] * 4, whole)
        self.assertNotIn(whole[0], grouped)

    def recipient_contexts(self, snapshot):
        from quorune.rules.attack_batches import seal_attack_declaration

        facts = {p.object_id: self.row(p.reference)["characteristics"] for p in snapshot.participants}
        rows = seal_attack_declaration(snapshot, facts)
        return tuple({
            "attack_transition": snapshot.to_dict(), "event_id": snapshot.transition_id,
            "card": row["reference"], "controller": row["controller"],
            "defender": row["recipient"], "defending_player": row["defending_player"],
            "attacked_recipient_kind": row["recipient_kind"], ATTACK_BATCH_CONTEXT: rows,
        } for row in rows)

    def test_qualified_occurrence_selects_only_specified_walker_assignments(self):
        from quorune.attack_recipient_model import AttackRecipient, AttackRecipientKind
        from quorune.attack_transition_model import AttackTransitionEvent
        from quorune.rules.attack_batches import qualified_attack_incarnations

        walker = AttackRecipient(AttackRecipientKind.PLANESWALKER, "W", "B", "W@1")
        adjacent = replace(walker, reference="V", logical_object_id="V@1")
        player = AttackRecipient(AttackRecipientKind.PLAYER, "B", "B")
        battle = AttackRecipient(AttackRecipientKind.BATTLE, "S", "B", "S@1")
        event = self.attack_event(walker, adjacent, player, walker, battle)
        condition = self.condition(ObjectQuerySpec(zones=("battlefield",), types_all=("creature",)),
                                   grouping="player_or_planeswalker")
        source = SimpleNamespace(controller="A", ref="observer")
        for snapshot in (event, AttackTransitionEvent.from_dict(event.to_dict())):
            contexts = self.recipient_contexts(snapshot)
            before = repr(contexts)
            matches = [tuple(ref for ref, _ in qualified_attack_incarnations(source, condition, ctx))
                       for ctx in contexts]
            self.assertEqual([("A00", "A03"), ("A01",), ("A02",), ("A00", "A03"), ()], matches)
            self.assertEqual((), qualified_attack_incarnations(
                SimpleNamespace(controller="D", ref="observer"), condition, contexts[0],
            ))
            for changed in ({"card": "late-entrant"}, {"defender": "V"},
                            {"attacked_recipient_logical_object_id": "W@2"},
                            {"defending_player": "C"}, {"controller": "D"}):
                with self.subTest(changed=changed, round_trip=snapshot is not event), self.assertRaises(ValueError):
                    qualified_attack_incarnations(source, condition, {**contexts[0], **changed})
            self.assertEqual(before, repr(contexts))

    def attacked_source_binding(self, kind, *, grouped):
        from quorune.attack_batch_model import ATTACKED_PERMANENT_CAPABILITY, QUALIFIED_ATTACK_BATCH_VARIANT
        from quorune.compiler.fixed_public_action_event_bindings import fixed_public_action_event_binding_spec
        from quorune.qualified_attack_model import QUALIFIED_ATTACK_VARIANT

        head = f"this {kind} is attacked" if grouped else f"a creature attacks this {kind}"
        binding = fixed_public_action_event_binding_spec(f"Whenever {head}, draw a card.")
        self.assertIsNotNone(binding)
        self.assertEqual("creature.attacks", binding.event)
        self.assertEqual(QUALIFIED_ATTACK_BATCH_VARIANT if grouped else QUALIFIED_ATTACK_VARIANT, binding.variant)
        self.assertEqual((ATTACKED_PERMANENT_CAPABILITY,), binding.capabilities)
        return binding

    def attacked_source_program(self, binding):
        from quorune.ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
        from quorune.attack_batch_model import QUALIFIED_ATTACK_BATCH_VARIANT

        coverage = [CURRENT_ABILITY_FRAGMENT_COVERAGE]
        if binding.variant == QUALIFIED_ATTACK_BATCH_VARIANT:
            coverage.append("one_or_more_event_batch")
        return SimpleNamespace(
            key="on-source-attack", event=binding.event, active_zone=binding.active_zone,
            provenance={},
            event_condition=binding.condition, coverage=tuple(coverage), capability_dependencies=binding.capabilities,
            effects=({"op": "draw", "player": "$controller", "count": 1, "private": True},),
            target_schema=None, cost_schema=None, handlers=(), trigger_limit=None,
        )

    def test_attacked_source_fires_once_per_creature_or_once_per_recipient(self):
        from quorune.attack_recipient_model import AttackRecipient, AttackRecipientKind
        from quorune.attack_transition_model import AttackTransitionEvent
        from quorune.rules.aggregated_arrival_counters import (
            capture_trigger_aggregation_context, coalesce_trigger_aggregation,
        )
        from quorune.trigger_discovery import semantic_event_condition_matches

        for kind in (AttackRecipientKind.PLANESWALKER, AttackRecipientKind.BATTLE):
            target = AttackRecipient(kind, "X", "B", "X@1")
            neighbor = replace(target, reference="Y", logical_object_id="Y@1")
            player = AttackRecipient(AttackRecipientKind.PLAYER, "B", "B")
            event = self.attack_event(target, neighbor, target, player)
            # A battle's controller need not protect it or control the attackers.
            controller = "C" if kind is AttackRecipientKind.BATTLE else "B"
            source = SimpleNamespace(ref="X", logical_object_id="X@1", controller=controller,
                                     owner=controller, object_id="source")
            host = SimpleNamespace(state=SimpleNamespace(active_player="A"))
            for grouped in (False, True):
                with self.subTest(kind=kind, grouped=grouped):
                    program = self.attacked_source_program(self.attacked_source_binding(kind.value, grouped=grouped))
                    replay = []
                    for snapshot in (event, AttackTransitionEvent.from_dict(event.to_dict())):
                        pending = []
                        for ctx in self.recipient_contexts(snapshot):
                            matches = semantic_event_condition_matches(
                                host, program.event_condition, source=source, context=ctx,
                            )
                            self.assertEqual(ctx["card"] in ("A00", "A02"), matches)
                            if matches:
                                stack = {"card": ctx["card"]}
                                capture_trigger_aggregation_context(stack, program, source, program.event, ctx)
                                item = SimpleNamespace(context=stack, source_object_id="source", semantic_key=program.key)
                                if not coalesce_trigger_aggregation(item, pending):
                                    pending.append(item)
                        self.assertEqual(["A00"] if grouped else ["A00", "A02"],
                                         [item.context["card"] for item in pending])
                        self.assertEqual(grouped, "one_or_more_aggregation_id" in pending[0].context)
                        replay.append([item.context for item in pending])
                    self.assertEqual(*replay)

    def test_attacked_battle_aggregation_keeps_incarnations_and_ability_instances_distinct(self):
        from quorune.attack_recipient_model import AttackRecipient, AttackRecipientKind
        from quorune.rules.aggregated_arrival_counters import (
            capture_trigger_aggregation_context, coalesce_trigger_aggregation,
        )

        battle = AttackRecipient(AttackRecipientKind.BATTLE, "siege", "B", "siege@1")
        neighbor = replace(battle, reference="other", logical_object_id="other@1")
        player = AttackRecipient(AttackRecipientKind.PLAYER, "B", "B")
        event = self.attack_event(battle, neighbor, battle, player)
        first, adjacent, second, direct = self.recipient_contexts(event)
        program = self.attacked_source_program(self.attacked_source_binding("battle", grouped=True))
        expected = {"attacked_recipient_kind": "battle", "attacked_recipient": "siege",
                    "attacked_recipient_logical_object_id": "siege@1"}
        self.assertEqual(expected, attack_batch_aggregation_scope(program, first))
        self.assertEqual(expected, attack_batch_aggregation_scope(program, second))
        self.assertEqual("other@1", attack_batch_aggregation_scope(
            program, adjacent)["attacked_recipient_logical_object_id"])
        individual = self.attacked_source_program(self.attacked_source_binding("battle", grouped=False))
        for subscription, ctx in ((individual, first), (program, direct),
                                  (program, {**first, "attacked_recipient_logical_object_id": "siege@2"})):
            with self.assertRaises(ValueError):
                attack_batch_aggregation_scope(subscription, ctx)

        source = SimpleNamespace(ref="siege", logical_object_id="siege@1", controller="C")
        pending = []
        for ctx in (first, second):
            for key in ("printed", "granted"):
                ability = SimpleNamespace(**{**vars(program), "key": key})
                stack = {}
                capture_trigger_aggregation_context(stack, ability, source, ability.event, ctx)
                item = SimpleNamespace(context=stack, source_object_id="battle", semantic_key=key)
                if not coalesce_trigger_aggregation(item, pending):
                    pending.append(item)
        self.assertEqual(["printed", "granted"], [item.semantic_key for item in pending])
        self.assertEqual(2, len({item.context["one_or_more_aggregation_id"] for item in pending}))

    def test_attacked_source_rejects_entry_only_and_stale_incarnations(self):
        from quorune.attack_recipient_model import AttackRecipient, AttackRecipientKind
        from quorune.rules.attack_batches import attack_declaration_condition_actual

        target = AttackRecipient(AttackRecipientKind.BATTLE, "X", "B", "X@1")
        ctx, = self.recipient_contexts(self.attack_event(target))
        source = SimpleNamespace(ref="X", logical_object_id="X@1", controller="A")
        for grouped in (False, True):
            condition = self.attacked_source_binding("battle", grouped=grouped).condition
            for ref, logical in (("X", "X@2"), ("alias", "X@1"), ("B", "B@1")):
                observer = SimpleNamespace(ref=ref, logical_object_id=logical, controller="A")
                self.assertEqual((True, False), attack_declaration_condition_actual(
                    None, condition, source=observer, context=ctx,
                ))
            walker = self.attacked_source_binding("planeswalker", grouped=grouped).condition
            self.assertEqual((True, False), attack_declaration_condition_actual(
                None, walker, source=source, context=ctx,
            ))
            unbound = {key: value for key, value in ctx.items() if key not in {"attack_transition", "event_id"}}
            for altered in (unbound, {**ctx, "event": "permanent.enter"}, {**ctx, "card": "entrant"},
                            {**ctx, "attacked_recipient_logical_object_id": "X@2"},
                            {**ctx, "defending_player": "A"}, {**ctx, "event_id": "previous"}):
                with self.assertRaises(ValueError):
                    attack_declaration_condition_actual(None, condition, source=source, context=altered)
            self.assertEqual((True, True), attack_declaration_condition_actual(
                None, condition, source=source, context=ctx,
            ))

    def test_attacked_source_requires_separate_review_and_exact_subscription(self):
        from quorune.attack_batch_model import ATTACKED_PERMANENT_CAPABILITY
        from quorune.compiler.qualified_attack_batches import qualified_attack_batch_binding_spec
        from quorune.rules.attack_batches import qualified_attack_batch_runtime_dependencies

        registry = load_default_capability_registry()
        for grouped in (True, False):
            binding = self.attacked_source_binding("battle", grouped=grouped)
            program = self.attacked_source_program(binding)
            required = qualified_attack_batch_runtime_dependencies(program)
            self.assertIn(ATTACKED_PERMANENT_CAPABILITY, required)
            self.assertIn("missing:" + ATTACKED_PERMANENT_CAPABILITY,
                          registry.closure(required, profile="commander_review").blockers)
            text = ("Whenever this battle is attacked, draw a card." if grouped
                    else "Whenever a creature attacks this battle, draw a card.")
            ir = compile_oracle_card(query_record(text), capability_registry=registry)
            self.assertNotEqual("exact", ir.status)
            condition = binding.condition
            for bad in ({"grouped": 1}, {"value": 1}, {"recipient_kind": "player"}, {"op": "ne"},
                        {"schema_version": True}, {"schema_version": 2}, {"optional": True}):
                with self.subTest(bad=bad, grouped=grouped), self.assertRaises(ValueError):
                    qualified_attack_batch_runtime_dependencies(SimpleNamespace(
                        **{**vars(program), "event_condition": {**condition, **bad}},
                    ))
            wrong = self.attacked_source_program(self.attacked_source_binding("battle", grouped=not grouped))
            for mutation in (
                {"event_condition": {"all": [condition]}}, {"event_condition": None},
                {"event": "permanent.enter"}, {"active_zone": "graveyard"}, {"coverage": wrong.coverage},
                {"trigger_limit": 1}, {"target_schema": {}}, {"cost_schema": {}},
                {"effects": ({**program.effects[0], "private": 1},)},
                {"effects": ({**program.effects[0], "count": True},)},
            ):
                with self.subTest(mutation=mutation, grouped=grouped), self.assertRaises(ValueError):
                    qualified_attack_batch_runtime_dependencies(SimpleNamespace(**{**vars(program), **mutation}))
        for text in (
            "Whenever a battle is attacked, draw a card.",
            "Whenever a creature attacks a planeswalker, draw a card.",
            "Whenever this battle is attacked, draw two cards.",
            "Whenever this battle becomes a creature, draw a card.",
            "Whenever one or more Halflings you control attack a battle, draw a card.",
        ):
            self.assertIsNone(qualified_attack_batch_binding_spec(text), text)

    def test_dispatch_only_declared_members_to_attacked_source_after_live_entry(self):
        from test_attack_transitions import _Query, _participant
        from quorune import attack_transition_engine_adapter as adapter
        from quorune.attack_counter_triggers import AttackPlayerLifeSnapshot, PlayerLifeTotal
        from quorune.attack_recipient_model import AttackRecipient, AttackRecipientKind
        from quorune.attack_batch_model import DIRECT_PLAYER_ATTACK_EVENT
        from quorune.qualified_attack_model import defended_player_condition
        from quorune.trigger_discovery import semantic_event_condition_matches

        seats = tuple("ABCD")
        target = AttackRecipient(AttackRecipientKind.PLANESWALKER, "X", "D", "X@1")
        other = replace(target, reference="Y", logical_object_id="Y@1")
        query = _Query()
        query.player_life_snapshot = lambda: AttackPlayerLifeSnapshot(
            tuple(PlayerLifeTotal(seat, 40) for seat in seats))
        direct = AttackRecipient(AttackRecipientKind.PLAYER, "D", "D")
        battle = AttackRecipient(AttackRecipientKind.BATTLE, "S", "D", "S@1")
        query.recipients = {"original": target, "different": other, "first": direct, "second": direct,
                            "siege": battle, "second-siege": battle}
        query.attackers = query.sources = tuple(query.recipients)
        query.participants = {key: _participant(key, f"A0{i}") for i, key in enumerate(query.attackers, 1)}
        cards = {p.object_id: SimpleNamespace(
            ref=p.reference, logical_object_id=p.logical_object_id, zone="battlefield",
            phased_out=False, annotations={}, private="unpublished card",
        ) for p in query.participants.values()}
        source = SimpleNamespace(ref="X", object_id="walker", logical_object_id="X@1", owner="D", controller="D")
        binding = self.attacked_source_binding("planeswalker", grouped=False)
        siege = SimpleNamespace(ref="S", object_id="battle", logical_object_id="S@1", owner="C", controller="C")
        battle_binding = self.attacked_source_binding("battle", grouped=False)
        events = []
        direct_events = []
        on_player = []
        on_battle = []
        fired = []

        def discover(*args):
            cards["late"] = SimpleNamespace(ref="LATE", attacking="X", logical_object_id="entrant")
            cards.pop("original")
            return (source, siege), ()

        def dispatch(name, payload, **kwargs):
            self.assertEqual((source, siege), kwargs["sources"])
            if name == DIRECT_PLAYER_ATTACK_EVENT:
                direct_events.append(dict(payload))
                return ()
            self.assertEqual("creature.attacks", name)
            events.append((name, payload))
            if semantic_event_condition_matches(host, battle_binding.condition, source=siege, context=payload):
                on_battle.append(payload["card"])
            if semantic_event_condition_matches(host, defended_player_condition(), source=source, context=payload):
                on_player.append(payload["card"])
            if semantic_event_condition_matches(host, binding.condition, source=source, context=payload):
                fired.append(payload["card"])
            return ()

        host = SimpleNamespace(
            state=SimpleNamespace(cards=cards, players={}, active_player="A", monarch=None), seats=seats,
            semantics=SimpleNamespace(programs_for_event=lambda event: (binding,) if event == DIRECT_PLAYER_ATTACK_EVENT else ()),
            _dispatch_semantic_event=dispatch, _log=lambda *args, **kwargs: None,
        )
        with (patch.object(adapter, "EngineAttackTransitionQuery", return_value=query),
              patch.object(adapter, "_begin_attack_event_discovery", side_effect=discover),
              patch("quorune.rules.qualified_attacks.attack_characteristic_context",
                    side_effect=lambda host, card: self.row(card.ref)["characteristics"]),
              patch("quorune.ring_triggers.ring_attack_stack_items", return_value=()),
              patch("quorune.rules.attack_trigger_copy.append_attack_trigger_observers")):
            self.assertEqual((), adapter.attack_transition_stack_items(host))
            self.assertEqual(["A01"], fired)
            self.assertCountEqual(["A03", "A04"], on_player)
            self.assertCountEqual(["A05", "A06"], on_battle)
            self.assertEqual([{"player": "A", "defender": "D", "attacker_count": 2,
                               "defender_has_initiative": False}], direct_events)
            self.assertEqual(6, len(events))
            self.assertNotIn("unpublished card", repr(events))
            self.assertNotIn("LATE", repr(events))
            query.attackers = query.sources = ()
            self.assertEqual((), adapter.attack_transition_stack_items(host))
            self.assertEqual(6, len(events))
            self.assertEqual(1, len(direct_events))
            self.assertEqual(["A01"], fired)

    def test_grouped_attack_cannot_rebind_sealed_member_or_recipient(self):
        from quorune.attack_transition_model import AttackRecipient, AttackRecipientKind
        from quorune.rules.attack_batches import seal_attack_declaration

        walker = AttackRecipient(AttackRecipientKind.PLANESWALKER, "W", "B", "W@1")
        event = self.attack_event(walker, walker)
        facts = {p.object_id: self.row(p.reference)["characteristics"] for p in event.participants}
        rows = seal_attack_declaration(event, facts)
        context = {
            "attack_transition": event.to_dict(), "event_id": event.transition_id, "card": "A00",
            "defender": "W", "attacked_recipient_kind": "planeswalker", ATTACK_BATCH_CONTEXT: rows,
        }
        query = ObjectQuerySpec(zones=("battlefield",), types_all=("creature",))
        condition = self.condition(query, 1, "player_or_planeswalker")
        source = SimpleNamespace(controller="A", ref="observer")
        program = SimpleNamespace(event_condition=condition)
        self.assertEqual(2, qualified_attack_match_count(source, condition, context))
        scope = attack_batch_aggregation_scope(program, context)
        self.assertEqual("W@1", scope["attacked_recipient_logical_object_id"])
        for mutation in (
            {"defender": "V"}, {"attacked_recipient_logical_object_id": "W@2"},
            {"event_id": "later"}, {ATTACK_BATCH_CONTEXT: rows[:1]},
            {ATTACK_BATCH_CONTEXT: [dict(row, recipient_logical_object_id="W@2") for row in rows]},
            {ATTACK_BATCH_CONTEXT: [rows[0], dict(rows[1], logical_object_id="returned")]},
        ):
            altered = {**context, **mutation}
            with self.assertRaises(ValueError):
                qualified_attack_match_count(source, condition, altered)
            with self.assertRaises(ValueError):
                attack_batch_aggregation_scope(program, altered)
        for omitted in ("event_id", "attack_transition"):
            incomplete = {key: value for key, value in context.items() if key != omitted}
            with self.assertRaises(ValueError):
                qualified_attack_match_count(source, condition, incomplete)
            with self.assertRaises(ValueError):
                attack_batch_aggregation_scope(program, incomplete)
        legacy = {key: value for key, value in context.items() if key not in {"event_id", "attack_transition"}}
        self.assertEqual(scope, attack_batch_aggregation_scope(program, legacy))
        mixed = {**legacy, ATTACK_BATCH_CONTEXT: [rows[0], dict(rows[1], recipient_logical_object_id="W@2")]}
        with self.assertRaises(ValueError):
            qualified_attack_match_count(source, condition, mixed)
        self.assertEqual(scope, attack_batch_aggregation_scope(program, context))

    def test_declaration_collection_is_immutable_and_legacy_context_stays_omitted(self):
        from quorune.rules.attack_batches import seal_attack_declaration
        from quorune.rules.qualified_attacks import attack_characteristic_context
        from quorune.attack_transition_model import AttackRecipient, AttackRecipientKind
        event = self.attack_event(AttackRecipient(AttackRecipientKind.PLAYER, "B", "B"))
        facts = self.row("a")["characteristics"]
        sealed = seal_attack_declaration(event, {"attacker-0": facts})
        facts['attacker_characteristics_keywords'].clear()
        self.assertEqual(('flying',),sealed[0]['characteristics']['attacker_characteristics_keywords'])
        with self.assertRaises(TypeError):sealed[0]['controller']='B'
        self.assertEqual({},attack_characteristic_context(SimpleNamespace(state=SimpleNamespace(qualified_attack_facts_version=None)),None))

    def test_verified_batch_owner_withdrawal_keeps_singular_attack_control(self):
        from capability_evidence_support import build_verified_capability_registry
        raw=read_capability_registry_document(ROOT/'quorune/rules/capability-registry.json');next(r for r in raw['capabilities'] if r['id']==CAPABILITY).update(status='blocked',blockers=['attack batch owner withdrawn'])
        registry = build_verified_capability_registry(raw)
        self.assertNotEqual('exact',compile_oracle_card(query_record('Whenever you attack with two or more creatures with flying, draw a card.'),capability_registry=registry).status)
        self.assertEqual('exact',compile_oracle_card(query_record('Whenever a Dragon you control attacks, draw a card.'),capability_registry=registry).status)

    def test_total_attacker_proxy_mutant_is_killed_by_a_nonmatching_second_creature(self):
        source=SimpleNamespace(ref='observer',controller='A');query=ObjectQuerySpec(zones=('battlefield',),types_all=('creature',),keywords_all=('flying',))
        context={'card':'a','defender':'B','attacked_recipient_kind':'player',ATTACK_BATCH_CONTEXT:[self.row('a'),self.row('b',flying=False)]}
        import quorune.rules.attack_batches as owner
        def witness():self.assertLess(owner.qualified_attack_match_count(source,self.condition(query,2),context),2)
        witness()
        with patch.object(owner,'qualified_attack_match_count',return_value=2),self.assertRaises(AssertionError):witness()


class QualifiedAttackBatchNativeTests(unittest.TestCase):
    register_fixture_cards_on_add=True
    session=native.QualifiedAttackNativeTests.session
    add=native.QualifiedAttackNativeTests.add
    prepare=native.QualifiedAttackNativeTests.prepare
    cast=native.QualifiedAttackNativeTests.cast
    cast_for=native.QualifiedAttackNativeTests.cast_for
    action=native.QualifiedAttackNativeTests.action
    priority=native.QualifiedAttackNativeTests.priority
    checkpoint=native.QualifiedAttackNativeTests.checkpoint
    resolve=native.QualifiedAttackNativeTests.resolve
    replay=native.QualifiedAttackNativeTests.replay
    assert_closed=native.QualifiedAttackNativeTests.assert_closed
    until=native.QualifiedAttackNativeTests.until
    attack=native.QualifiedAttackNativeTests.attack
    trigger_count=native.QualifiedAttackNativeTests.trigger_count
    activate=native.QualifiedAttackNativeTests.activate

    @classmethod
    def setUpClass(cls):
        cls.temporary=tempfile.TemporaryDirectory();path=Path(cls.temporary.name)/'qualified-attack-batches.sqlite3'
        from fixture_db_support import verified_original_fixture, write_fixture_card_subset

        fixtures = ROOT / "tests/fixtures"
        original, _ = verified_original_fixture(
            fixtures / "pinned-ci-backfill-part-01-cards.json", path.parent,
            "Okoye, Mighty and Adored", "8fbfc5b1-2146-4d07-a5fe-5f025da31bd6",
        )
        support = [
            original,
            write_fixture_card_subset(fixtures, path.parent, "pinned-ci-backfill-part-01-cards.json",
                                      {"Love on the Battlefield", "Odric, Master Tactician"}),
            write_fixture_card_subset(fixtures, path.parent, "discard-result-negative-offset-cards.json",
                                      {"Dakmor Salvage"}),
        ]
        build_fixture_database([*support, ROOT/'tests/fixtures/bound-effect-program-cards.json',
            ROOT/'tests/fixtures/power-toughness-switch-cards.json',
            ROOT/'tests/fixtures/precons-wave5-cards.json',
            ROOT/'tests/fixtures/qualified-attack-batch-cards.json',
            ROOT/'tests/fixtures/defender-declaration-numeric-cards.json',
            ROOT/'tests/fixtures/attack-declaration-power-cards.json'],path)
        cls.db=CardDatabase(path);cls.registry=load_default_capability_registry()
        cls.deck=DeckDefinition('Attack batches',[DeckEntry('Isamaru, Hound of Konda',1,'commander'),DeckEntry('Generic Bound Plains',30)],['Isamaru, Hound of Konda'])

    tearDownClass = native_database_teardown()

    def test_frontier_warmonger_opposing_attackers_split_by_recipient(self):
        session = self.session(508631106)
        source = self.add(session.engine, 'Frontier Warmonger', seat='C')
        walker = self.add(session.engine, 'Jace Beleren', seat='B')
        walker.counters['loyalty'] = 3
        battle = self.add(session.engine, 'Invasion of Zendikar')
        battle.battle_protector = 'B'
        battle.counters['defense'] = 3
        bodies = [self.add(session.engine, 'Grizzly Bears', ref=f'menace-{i}') for i in range(5)]
        for card in bodies:
            card.acquired_control_turn_count = -1
        scenario.prepare_checkpoint(self, session, source)
        self.attack(session, list(zip(bodies, ('B', 'B', walker.ref, 'C', battle.ref))))
        self.assertEqual(2, self.trigger_count(session, source))
        self.assertIsNone(self.resolve(session))
        for index, card in enumerate(bodies):
            self.assertEqual(index < 3, 'menace' in session.engine._combat_keywords(session.state.cards[card.object_id]))
        self.replay(session, load=True)

    def test_search_the_premises_ignores_protected_siege_attacks(self):
        session = self.session(508631100)
        source = self.add(session.engine, 'Search the Premises', seat='B')
        walker = self.add(session.engine, 'Jace Beleren', seat='B')
        walker.counters['loyalty'] = 3
        battle = self.add(session.engine, 'Invasion of Zendikar')
        battle.battle_protector = 'B'
        battle.counters['defense'] = 3
        recipients = ('B', walker.ref, battle.ref, 'C')
        attackers = [self.add(session.engine, 'Grizzly Bears', ref=f'investigate-attacker-{i}') for i in range(4)]
        for attacker in attackers:
            attacker.acquired_control_turn_count = -1
        scenario.prepare_checkpoint(self, session, source)
        self.attack(session, list(zip(attackers, recipients, strict=True)))
        triggered = [item for item in session.state.stack if item.source_object_id == source.object_id]
        self.assertEqual(2, len(triggered))
        self.assertEqual({attacker.ref for attacker in attackers[:2]}, {item.context['card'] for item in triggered})
        self.assertTrue(all(item.controller == 'B' and not item.targets for item in triggered))
        self.assertIsNone(self.resolve(session))
        clues = [card for card in session.state.cards.values()
                 if card.is_token and card.zone == 'battlefield' and card.controller == 'B'
                 and 'clue' in session.engine._type_parts(session.engine._effective_card_data(card)['type_line'])[1]]
        self.assertEqual(2, len(clues))
        self.replay(session)

    def test_runtime_batch_capability_and_coverage_cannot_be_omitted(self):
        from quorune.card_programs.binding import bind_semantic_program_runtime
        session=self.session(508631001);source=self.add(session.engine,'Tide Skimmer');checked=0
        for program in session.engine.semantics.programs_for_oracle(source.oracle_id):
            if CAPABILITY not in program.capability_dependencies:continue
            checked+=1;deps=tuple(c for c in program.capability_dependencies if c!=CAPABILITY)
            stripped=replace(program,capability_dependencies=deps,capability_closure=self.registry.closure(deps,profile='commander_review').to_dict())
            self.assertFalse(bind_semantic_program_runtime(stripped,capability_registry=self.registry,profile='commander_review')['strict'])
            changed=replace(program,coverage=tuple(c for c in program.coverage if c!='one_or_more_event_batch'))
            self.assertFalse(bind_semantic_program_runtime(changed,capability_registry=self.registry,profile='commander_review')['strict'])
        self.assertGreater(checked,0)

    def test_actual_mavren_fires_once_across_defenders_and_queued_token_survives_giver_departure(self):
        session=self.session(508631010);source=self.add(session.engine,'Mavren Fein, Dusk Apostle',zone='hand')
        first=self.add(session.engine,'Universal Automaton',ref='nontoken-vampire-one');second=self.add(session.engine,'Universal Automaton',ref='nontoken-vampire-two')
        token=self.add(session.engine,'Universal Automaton',ref='token-vampire');token.is_token=True;token.object_kind='token'
        removal=self.add(session.engine,'Unsummon',seat='B',zone='hand');self.add(session.engine,'Island',seat='B')
        for card in (first,second,token):card.acquired_control_turn_count=-1
        self.assert_closed(session,source);self.prepare(session,mana={'C':2,'W':1});self.checkpoint(session)
        self.cast(session,'A',source);self.assertIsNone(self.resolve(session))
        self.attack(session,[(first,'B'),(second,'C'),(token,'D')]);self.assertEqual(1,self.trigger_count(session,source))
        self.cast(session,'B',removal,[source.ref]);session=self.replay(session,load=True);self.assertIsNone(self.resolve(session))
        created=[c for c in session.state.cards.values() if c.zone=='battlefield' and c.is_token and c.object_id!=token.object_id]
        self.assertEqual(1,len(created));self.assertEqual('hand',session.state.cards[source.object_id].zone)
        self.assertIn('lifelink',session.engine._combat_keywords(created[0]));self.assertNotIn(created[0].object_id,session.state.combat.attackers)
        self.replay(session,load=True)

    def test_actual_mavren_token_only_declaration_does_not_qualify(self):
        session=self.session(508631020);source=self.add(session.engine,'Mavren Fein, Dusk Apostle',zone='hand')
        token=self.add(session.engine,'Universal Automaton');token.is_token=True;token.object_kind='token';token.acquired_control_turn_count=-1
        self.assert_closed(session,source);self.prepare(session,mana={'C':2,'W':1});self.checkpoint(session)
        self.cast(session,'A',source);self.assertIsNone(self.resolve(session));self.attack(session,[(token,'B')])
        self.assertEqual(0,self.trigger_count(session,source));self.assertEqual(1,sum(c.is_token and c.zone=='battlefield' for c in session.state.cards.values()))
        self.replay(session,load=True)

    def test_actual_tide_minimum_counts_fliers_and_keeps_queued_draw_after_they_leave(self):
        for qualifies in (False,True):
            session=self.session(508631030+int(qualifies));source=self.add(session.engine,'Tide Skimmer',zone='hand')
            first=self.add(session.engine,'Wind Drake');second=self.add(session.engine,'Wind Drake' if qualifies else 'Grizzly Bears',ref='second-tide-attacker')
            removal=self.add(session.engine,'Unsummon',seat='B',zone='hand');self.add(session.engine,'Island',seat='B')
            for card in (first,second):card.acquired_control_turn_count=-1
            self.assert_closed(session,source);self.prepare(session,mana={'C':3,'U':1});self.checkpoint(session)
            self.cast(session,'A',source);self.assertIsNone(self.resolve(session));hand=len(session.state.players['A'].zones['hand'])
            self.attack(session,[(first,'B'),(second,'C')]);self.assertEqual(int(qualifies),self.trigger_count(session,source))
            if qualifies:
                self.cast(session,'B',removal,[first.ref]);session=self.replay(session,load=True)
                self.assertIsNone(self.resolve(session));self.assertEqual(hand+2,len(session.state.players['A'].zones['hand']))
                drawn=session.state.cards[session.state.players['A'].zones['hand'][-1]].ref
                session=self.replay(session,load=True)
                for seat in 'BCD':self.assertNotIn(drawn,json.dumps(session.packet('pilot:'+seat,full=True)))
            else:self.replay(session,load=True)

    def test_actual_meriadoc_groups_by_player_and_excludes_a_planeswalker_recipient(self):
        session=self.session(508631040);source=self.add(session.engine,'Meriadoc Brandybuck',zone='hand')
        bodies=[self.add(session.engine,'Universal Automaton',ref='halfling-'+str(i)) for i in range(5)]
        walker=self.add(session.engine,'Jace Beleren',seat='B');walker.counters['loyalty']=3
        battle=self.add(session.engine,'Invasion of Zendikar');battle.battle_protector='B';battle.counters['defense']=3
        for card in bodies:card.acquired_control_turn_count=-1
        self.assert_closed(session,source);self.prepare(session,mana={'C':1,'G':1});self.checkpoint(session)
        self.cast(session,'A',source);self.assertIsNone(self.resolve(session))
        self.attack(session,[(bodies[0],'B'),(bodies[1],'B'),(bodies[2],'C'),(bodies[3],walker.ref),(bodies[4],battle.ref)])
        self.assertEqual(2,self.trigger_count(session,source));session=self.replay(session,load=True);self.assertIsNone(self.resolve(session))
        tokens=[c for c in session.state.cards.values() if c.zone=='battlefield' and c.is_token]
        self.assertEqual(2,len(tokens))
        for card in tokens:self.assertIn('food',session.engine._type_parts(session.engine._effective_card_data(card)['type_line'])[1])
        self.replay(session,load=True)

    def test_actual_rigo_keeps_two_planeswalkers_and_their_controller_as_three_recipients(self):
        session=self.session(508631050);source=self.add(session.engine,'Rigo, Streetwise Mentor',zone='hand')
        bodies=[self.add(session.engine,'Memnite',ref='rigo-small-'+str(i)) for i in range(4)]
        big=self.add(session.engine,'Grizzly Bears');first=self.add(session.engine,'Jace Beleren',seat='B');second=self.add(session.engine,'Ajani Goldmane',seat='B')
        first.counters['loyalty']=3;second.counters['loyalty']=4
        for card in (*bodies,big):card.acquired_control_turn_count=-1
        self.assert_closed(session,source);self.prepare(session,mana={'W':3});self.checkpoint(session)
        self.cast(session,'A',source);self.assertIsNone(self.resolve(session));hand=len(session.state.players['A'].zones['hand'])
        self.attack(session,[(bodies[0],'B'),(bodies[1],first.ref),(bodies[2],first.ref),(bodies[3],second.ref),(big,'C')])
        self.assertEqual(3,self.trigger_count(session,source));session=self.replay(session,load=True);self.assertIsNone(self.resolve(session))
        self.assertEqual(hand+3,len(session.state.players['A'].zones['hand']));self.replay(session,load=True)

    def test_actual_landroval_minimum_is_per_player_and_planeswalker_attack_does_not_complete_it(self):
        for qualifies in (False,True):
            session=self.session(508631060+int(qualifies));source=self.add(session.engine,'Landroval, Horizon Witness',zone='hand')
            bodies=[self.add(session.engine,'Grizzly Bears',ref='landroval-attacker-'+str(i)) for i in range(3)]
            walker=self.add(session.engine,'Jace Beleren',seat='B');walker.counters['loyalty']=3
            for card in bodies:card.acquired_control_turn_count=-1
            self.assert_closed(session,source);self.prepare(session,mana={'C':4,'W':1});self.checkpoint(session)
            self.cast(session,'A',source);self.assertIsNone(self.resolve(session))
            self.attack(session,[(bodies[0],'B'),(bodies[1],'B' if qualifies else 'C'),(bodies[2],walker.ref)])
            if qualifies:
                self.assertIsNotNone(self.resolve(session))
                result=session.act('pilot:A',{'action_id':'choose','targets':[bodies[0].ref]});self.assertTrue(result.ok,result.summary)
                self.assertEqual(1,self.trigger_count(session,source));self.assertIsNone(self.resolve(session))
            else:self.assertEqual(0,self.trigger_count(session,source));self.assertIsNone(self.resolve(session))
            self.assertEqual(qualifies,'flying' in session.engine._combat_keywords(session.state.cards[bodies[0].object_id]))
            self.replay(session,load=True)

    def test_actual_jolene_numeric_qualification_survives_later_power_reduction(self):
        session=self.session(508631070);source=self.add(session.engine,'Jolene, Plundering Pugilist',zone='hand')
        large=self.add(session.engine,'Shivan Dragon');small=self.add(session.engine,'Grizzly Bears')
        self.add(session.engine,'Wastes',seat='B')
        # Humility changes power after the declaration through an actual flash cast.
        shrink=self.add(session.engine,'Humility',seat='B',zone='hand');self.add(session.engine,'Vedalken Orrery',seat='B')
        self.add(session.engine,'Plains',seat='B',ref='shrink-white-1');self.add(session.engine,'Plains',seat='B',ref='shrink-white-2');self.add(session.engine,'Wastes',seat='B',ref='shrink-generic-2')
        for card in (large,small):card.acquired_control_turn_count=-1
        self.assert_closed(session,source);self.prepare(session,mana={'C':1,'R':1,'G':1});self.checkpoint(session)
        self.cast(session,'A',source);self.assertIsNone(self.resolve(session));self.attack(session,[(large,'B'),(small,'C')])
        self.assertEqual(1,self.trigger_count(session,source));self.cast(session,'B',shrink)
        session=self.replay(session,load=True);self.assertIsNone(self.resolve(session))
        self.assertEqual(1,session.engine._numeric_stat(large.object_id,'power'))
        self.assertEqual(1,sum(c.zone=='battlefield' and c.is_token for c in session.state.cards.values()))
        self.replay(session,load=True)

    def test_jolene_uses_precombat_growth_and_preserves_version_one_replay(self):
        from quorune.qualified_attack_model import ATTACK_FACT_PREFIX

        for version in (1, 2):
            with self.subTest(version=version):
                session = self.session(508631070 + version)
                engine = session.engine
                observer = self.add(engine, "Jolene, Plundering Pugilist")
                attacker = self.add(engine, "Goblin Piker")
                attacker.acquired_control_turn_count = -1
                pump = self.add(engine, "Giant Growth", zone="hand")
                self.assert_closed(session, observer)
                self.assert_closed(session, pump)
                session.state.qualified_attack_facts_version = version
                self.assertEqual(version, session.state.qualified_attack_facts_version)
                scenario.prepare_checkpoint(self, session, mana={"G": 1})
                self.cast(session, "A", pump, [attacker.ref])
                self.assertIsNone(self.resolve(session))
                self.assertEqual(5, engine._numeric_stat(attacker.object_id, "power"))
                self.attack(session, [(attacker, "B")])
                self.assertEqual(int(version == 2), self.trigger_count(session, observer))
                if version == 2:
                    trigger = next(item for item in session.state.stack if item.source_object_id == observer.object_id)
                    facts = trigger.context
                    self.assertEqual((1, 5, 4), tuple(facts[ATTACK_FACT_PREFIX + field]
                        for field in ("version", "power", "toughness")))
                session = self.replay(session, load=True)
                self.assertIsNone(self.resolve(session))
                treasures = [card for card in session.state.cards.values()
                    if card.is_token and card.zone == "battlefield"]
                self.assertEqual(int(version == 2), len(treasures))
                for treasure in treasures:
                    type_line = session.engine._effective_card_data(treasure)["type_line"]
                    self.assertIn("treasure", session.engine._type_parts(type_line)[1])
                self.replay(session, load=True)

    def test_actual_metropolis_accepts_any_counter_and_keeps_one_draw_after_counter_removal(self):
        session=self.session(508631080);source=self.add(session.engine,'Metropolis Angel',zone='hand')
        counted=self.add(session.engine,'Grizzly Bears');counted.counters['charge']=1
        plain=self.add(session.engine,'Grizzly Bears',ref='uncounted-attacker');remover=self.add(session.engine,'Vampire Hexmage',seat='B')
        for card in (counted,plain):card.acquired_control_turn_count=-1
        self.assert_closed(session,source);self.prepare(session,mana={'C':2,'W':1,'U':1});self.checkpoint(session)
        self.cast(session,'A',source);self.assertIsNone(self.resolve(session));hand=len(session.state.players['A'].zones['hand'])
        self.attack(session,[(counted,'B'),(plain,'C')]);self.assertEqual(1,self.trigger_count(session,source))
        self.activate(session,'B',remover,[counted]);session=self.replay(session,load=True);self.assertIsNone(self.resolve(session))
        self.assertFalse(session.state.cards[counted.object_id].counters);self.assertEqual(hand+1,len(session.state.players['A'].zones['hand']))
        self.replay(session,load=True)

    def test_actual_ancestor_keeps_one_trigger_but_counts_current_attackers_at_resolution(self):
        session=self.session(508631090);source=self.add(session.engine,'Ancestor Dragon',zone='hand')
        bodies=[self.add(session.engine,'Grizzly Bears',ref='ancestor-attacker-'+str(i)) for i in range(3)]
        removal=self.add(session.engine,'Unsummon',seat='B',zone='hand');self.add(session.engine,'Island',seat='B')
        for card in bodies:card.acquired_control_turn_count=-1
        self.assert_closed(session,source);self.prepare(session,mana={'C':4,'W':2});self.checkpoint(session)
        self.cast(session,'A',source);self.assertIsNone(self.resolve(session));life=session.state.players['A'].life
        self.attack(session,[(bodies[0],'B'),(bodies[1],'C'),(bodies[2],'D')]);self.assertEqual(1,self.trigger_count(session,source))
        self.cast(session,'B',removal,[bodies[0].ref]);session=self.replay(session,load=True);self.assertIsNone(self.resolve(session))
        self.assertEqual(life+2,session.state.players['A'].life);self.replay(session,load=True)

    def _ready_attackers(self, session, *names):
        cards = tuple(self.add(session.engine, name) for name in names)
        for card in cards:
            card.acquired_control_turn_count = -1
        return cards

    def test_pack_tactics_rechecks_original_six_power_across_defenders(self):
        from quorune.rules.attack_batches import declared_attack_power_recheck

        session = self.session(50890101)
        hunter, bear, goblin = self._ready_attackers(session, "Gnoll Hunter", "Grizzly Bears", "Goblin Piker")
        removal = self.add(session.engine, "Unsummon", seat="B", zone="hand")
        self.add(session.engine, "Island", seat="B")
        scenario.prepare_checkpoint(self, session, hunter)
        self.attack(session, [(hunter, "B"), (bear, "C"), (goblin, "D")])
        self.assertEqual(1, self.trigger_count(session, hunter))
        item = next(item for item in session.state.stack if item.source_object_id == hunter.object_id)
        program = session.engine.semantics.get(item.semantic_key)
        self.assertTrue(declared_attack_power_recheck(
            program, item.context, source_object_id=hunter.object_id, controller="A",
        ))
        incomplete = deepcopy(item.context["attack_transition"])
        del next(row for row in incomplete["participants"] if row["object_id"] == hunter.object_id)["power"]
        for changed in (
            {"defender": "C"},
            {"source_logical_object_id": "unrelated-incarnation"},
            {"attack_transition": incomplete},
        ):
            with self.subTest(changed=tuple(changed)), self.assertRaises(ValueError):
                declared_attack_power_recheck(program, {**item.context, **changed},
                    source_object_id=hunter.object_id, controller="A")
        self.cast(session, "B", removal, [bear.ref])
        session = self.replay(session, load=True)
        self.assertIsNone(self.resolve(session))
        self.assertEqual("hand", session.state.cards[bear.object_id].zone)
        self.assertEqual({"+1/+1": 1}, session.state.cards[hunter.object_id].counters)
        self.replay(session, load=True)

    def _attack_with_negative_power(self):
        session = self.session(50890102)
        hunter, bear, goblin, rumbler = self._ready_attackers(
            session, "Gnoll Hunter", "Grizzly Bears", "Goblin Piker", "Char-Rumbler",
        )
        self.assert_closed(session, hunter)
        self.assertEqual(-1, session.engine._numeric_stat(rumbler.object_id, "power"))
        scenario.prepare_checkpoint(self, session)
        self.attack(session, [(hunter, "B"), (bear, "C"), (goblin, "D"), (rumbler, "B")])
        return session, hunter

    def test_pack_tactics_counts_negative_power(self):
        session, hunter = self._attack_with_negative_power()
        self.assertEqual(0, self.trigger_count(session, hunter))
        self.replay(session, load=True)

    def test_pack_tactics_reads_power_after_a_precombat_pump(self):
        session = self.session(50890107)
        hunter, automaton = self._ready_attackers(session, "Gnoll Hunter", "Universal Automaton")
        pump = self.add(session.engine, "Infuriate", zone="hand")
        scenario.prepare_checkpoint(self, session, hunter, mana={"R": 1})
        self.cast(session, "A", pump, [automaton.ref])
        self.assertIsNone(self.resolve(session))
        self.assertEqual(4, session.engine._numeric_stat(automaton.object_id, "power"))
        self.attack(session, [(hunter, "B"), (automaton, "C")])
        self.assertEqual(1, self.trigger_count(session, hunter))
        self.assertIsNone(self.resolve(session))
        self.assertEqual({"+1/+1": 1}, session.state.cards[hunter.object_id].counters)
        self.replay(session, load=True)

    def test_pack_tactics_negative_power_control_kills_clamped_sum(self):
        with patch("quorune.rules.attack_batches.sum", lambda powers: sum(max(0, power) for power in powers), create=True):
            session, hunter = self._attack_with_negative_power()
        self.assertEqual(1, self.trigger_count(session, hunter))

    def test_pack_tactics_two_distinct_sources_grant_first_strike_and_put_a_token_attacking(self):
        session = self.session(50890103)
        captain, goblin, automaton = self._ready_attackers(
            session, "Hobgoblin Captain", "Battle Cry Goblin", "Universal Automaton",
        )
        for card in (captain, goblin):
            self.assert_closed(session, card)
        scenario.prepare_checkpoint(self, session)
        self.attack(session, [(captain, "B"), (goblin, "C"), (automaton, "D")])
        self.assertEqual((1, 1), (self.trigger_count(session, captain), self.trigger_count(session, goblin)))
        self.assertEqual("semantic.choice", self.resolve(session).kind)
        result = session.act("pilot:A", {"action_id": "choose", "attacking": {"attacking:0": "D"}})
        self.assertTrue(result.ok, result.summary)
        self.assertIsNone(self.resolve(session))
        token, = (card for card in session.state.cards.values() if card.zone == "battlefield" and card.is_token)
        self.assertTrue(token.tapped)
        self.assertEqual("D", session.state.combat.attackers[token.object_id])
        self.assertIn("first strike", session.engine._combat_keywords(session.state.cards[captain.object_id]))
        self.replay(session, load=True)

    def test_pack_tactics_minion_offers_only_private_dragons_and_enters_attacking(self):
        session = self.session(50890104)
        minion, bear, goblin = self._ready_attackers(session, "Minion of the Mighty", "Grizzly Bears", "Goblin Piker")
        bear.counters["+1/+1"] = 2
        dragon = self.add(session.engine, "Shivan Dragon", zone="hand", ref="pack-tactics-private-dragon")
        other = self.add(session.engine, "Generic Bound Body", zone="hand", ref="pack-tactics-private-nondragon")
        scenario.prepare_checkpoint(self, session, minion)
        self.attack(session, [(minion, "B"), (bear, "C"), (goblin, "D")])
        self.assertEqual("semantic.choice", self.resolve(session).kind)
        offers = session.packet("pilot:A", full=True)["decision"]["ctx"]["objects"]
        self.assertEqual({dragon.ref}, {row["id"] for row in offers})
        self.assertNotIn(dragon.ref, json.dumps(session.packet("pilot:D", full=True)))
        command = {"action_id": "choose", "card": dragon.ref}
        before = authoritative_state_hash(session.state)
        self.assertFalse(session.act("pilot:D", command).ok)
        self.assertFalse(session.act("pilot:A", {**command, "card": other.ref}).ok)
        self.assertEqual(before, authoritative_state_hash(session.state))
        selected = scenario.accepted_action(self, session.act, "pilot:A", command)
        session = self.replay(session, load=True)
        entered = scenario.accepted_action(self, session.act, "pilot:A", {"action_id": "choose", "choice": "C"})
        self.assertTrue(session.state.cards[dragon.object_id].tapped)
        self.assertEqual("C", session.state.combat.attackers[dragon.object_id])
        self.assertEqual(0, self.trigger_count(session, minion))
        self.replay(session, load=True)

    def test_pack_tactics_tiger_chooses_a_creature_target_after_the_sacrifice(self):
        session = self.session(50890105)
        hunter, bear = self._ready_attackers(session, "Tiger-Tribe Hunter", "Grizzly Bears")
        target = self.add(session.engine, "Goblin Piker", seat="B")
        scenario.prepare_checkpoint(self, session, hunter)
        self.attack(session, [(hunter, "B"), (bear, "C")])
        self.assertEqual("semantic.choice", self.resolve(session).kind)
        parent = session.state.stack[-1]
        self.assertFalse(parent.targets)
        before = authoritative_state_hash(session.state)
        self.assertFalse(session.act("pilot:A", {"action_id": "choose", "cards": [hunter.ref]}).ok)
        self.assertEqual(before, authoritative_state_hash(session.state))
        paid = scenario.accepted_action(self, session.act, "pilot:A", {"action_id": "choose", "cards": [bear.ref]})
        self.assertEqual("graveyard", session.state.cards[bear.object_id].zone)
        self.assertEqual("semantic.target", session.state.pending_decision.kind)
        self.assertEqual(parent.ref, session.state.stack[-1].context["reflexive_parent"])
        session = self.replay(session, load=True)
        selected = session.act("pilot:A", {"action_id": "choose", "targets": [target.ref]})
        self.assertTrue(selected.ok, selected.summary)
        self.assertIsNone(self.resolve(session))
        self.assertEqual("graveyard", session.state.cards[target.object_id].zone)
        self.replay(session, load=True)

    def test_pack_tactics_runtime_requires_the_capability_and_closed_recheck(self):
        from quorune.card_programs.binding import bind_semantic_program_runtime

        session = self.session(50890106)
        card = self.add(session.engine, "Gnoll Hunter")
        self.assert_closed(session, card)
        program = next(p for p in session.engine.semantics.programs_for_oracle(card.oracle_id)
            if DECLARED_ATTACK_POWER_CAPABILITY in p.capability_dependencies)
        deps = tuple(dep for dep in program.capability_dependencies if dep != DECLARED_ATTACK_POWER_CAPABILITY)
        variants = (
            replace(program, capability_dependencies=deps,
                capability_closure=self.registry.closure(deps, profile="commander_review").to_dict()),
            replace(program, coverage=[tag for tag in program.coverage if tag != DECLARED_ATTACK_POWER_COVERAGE]),
            replace(program, event_condition={"not": program.event_condition}),
        )
        for variant in variants:
            binding = bind_semantic_program_runtime(variant, capability_registry=self.registry, profile="commander_review")
            self.assertFalse(binding["strict"])
        original = self.db.lookup("Gnoll Hunter")
        compiler_options = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        malformed = replace(original, oracle_text=original.oracle_text.replace("6 or greater", "X or greater"))
        self.assertTrue(compile_oracle_card(malformed, **compiler_options).material_residuals)
        with patch("quorune.compiler.public_trigger_conditions._DECLARED_POWER_CONDITION") as grammar:
            grammar.fullmatch.return_value = None
            self.assertTrue(compile_oracle_card(original, **compiler_options).material_residuals)

    def test_b9w6_mordor_trebuchet_goblins_orcs_attack_batch_and_replay(self):
        from quorune.card_programs.adapters import compile_best_available_card_program
        from quorune.card_programs.binding import bind_card_program_runtime
        from quorune.semantics import SemanticRegistry

        mordor_record = {
            "oracle_id": "8a8e0d0a-1101-45b6-8f70-1de2c07bc369",
            "name": "Mordor Trebuchet",
            "mana_cost": "{2}{B}",
            "cmc": 3.0,
            "type_line": "Artifact Creature \u2014 Wall",
            "oracle_text": (
                "Defender\nWhenever you attack with one or more Goblins and/or Orcs, create a 2/1 colorless "
                "Construct artifact creature token with flying named Ballistic Boulder that's tapped and attacking. "
                "Sacrifice that token at end of combat."
            ),
            "power": "1",
            "toughness": "4",
            "loyalty": None,
            "defense": None,
            "colors": ["B"],
            "color_identity": ["B"],
            "keywords": ["Defender"],
            "produced_mana": [],
            "layout": "normal",
            "legalities": {"commander": "legal"},
            "released_at": "2023-11-03",
        }
        orc_record = {
            "oracle_id": "00000000-0000-4000-8000-00000000b906",
            "name": "Fixture Orc",
            "mana_cost": "{1}{B}",
            "cmc": 2.0,
            "type_line": "Creature \u2014 Orc",
            "oracle_text": "",
            "power": "2",
            "toughness": "2",
            "loyalty": None,
            "defense": None,
            "colors": ["B"],
            "color_identity": ["B"],
            "keywords": [],
            "produced_mana": [],
            "layout": "normal",
            "legalities": {"commander": "legal"},
            "released_at": "2023-11-03",
        }
        with tempfile.TemporaryDirectory() as tmp:
            fixture_json = Path(tmp) / "mordor-trebuchet.json"
            fixture_json.write_text(json.dumps({
                "fixture_kind": "public_exact-list_card_data",
                "schema_version": 1,
                "cards": [mordor_record, orc_record],
                "rulings": [],
            }), encoding="utf-8")
            db_path = Path(tmp) / "mordor-trebuchet.sqlite3"
            build_fixture_database([
                ROOT / "tests/fixtures/bound-effect-program-cards.json",
                ROOT / "tests/fixtures/power-toughness-switch-cards.json",
                ROOT / "tests/fixtures/precons-wave5-cards.json",
                ROOT / "tests/fixtures/qualified-attack-batch-cards.json",
                ROOT / "tests/fixtures/defender-declaration-numeric-cards.json",
                ROOT / "tests/fixtures/attack-declaration-power-cards.json",
                fixture_json,
            ], db_path)
            local_db = CardDatabase(db_path)
            try:
                original = local_db.lookup("Mordor Trebuchet")
                compiler_options = {"capability_registry": self.registry, "capability_profile": "commander_review"}
                ir = compile_oracle_card(original, **compiler_options)
                self.assertEqual("exact", ir.status, ir.material_residuals)
                for bad in (
                    "Goblins and Orcs",
                    "Goblins and/or Unknownthings",
                ):
                    malformed = replace(original, oracle_text=original.oracle_text.replace("Goblins and/or Orcs", bad))
                    self.assertNotEqual("exact", compile_oracle_card(malformed, **compiler_options).status, bad)

                program = compile_best_available_card_program(
                    local_db, original, semantic_registry=SemanticRegistry(), **compiler_options,
                )
                binding = bind_card_program_runtime(program, capability_registry=self.registry, profile="commander_review")
                self.assertTrue(binding["strict_capability_ready"], binding)
                self.assertEqual("capability_closed", binding["trust_basis"])
                self.assertEqual([], binding["blockers"])

                with patch.object(self, "db", local_db):
                    # Non-Goblin/Orc attack must NOT trigger.
                    miss = self.session(50890601)
                    miss_trebuchet = self.add(miss.engine, "Mordor Trebuchet")
                    (bear,) = self._ready_attackers(miss, "Grizzly Bears")
                    scenario.prepare_checkpoint(self, miss, miss_trebuchet)
                    self.attack(miss, [(bear, "B")])
                    self.assertEqual(0, self.trigger_count(miss, miss_trebuchet))
                    self.assertIsNone(self.resolve(miss))

                    # Attacking with a Goblin and an Orc triggers ONCE, creating Ballistic Boulder tapped & attacking,
                    # and sacrifices it at end of combat.
                    hit = self.session(50890602)
                    trebuchet = self.add(hit.engine, "Mordor Trebuchet")
                    goblin, orc = self._ready_attackers(hit, "Goblin Piker", "Fixture Orc")
                    scenario.prepare_checkpoint(self, hit, trebuchet)
                    self.attack(hit, [(goblin, "B"), (orc, "C")])
                    self.assertEqual(1, self.trigger_count(hit, trebuchet))
                    self.assertEqual("semantic.choice", self.resolve(hit).kind)
                    chosen = hit.act("pilot:A", {"action_id": "choose", "attacking": {"attacking:0": "D"}})
                    self.assertTrue(chosen.ok, chosen.summary)
                    self.assertIsNone(self.resolve(hit))
                    token, = (card for card in hit.state.cards.values() if card.zone == "battlefield" and card.is_token)
                    self.assertEqual("Ballistic Boulder", token.printed_name)
                    self.assertTrue(token.tapped)
                    self.assertEqual("D", hit.state.combat.attackers[token.object_id])
                    self.assertIn("flying", hit.engine._combat_keywords(token))
                    self.assertEqual((2, 1), (
                        hit.engine._numeric_stat(token.object_id, "power"),
                        hit.engine._numeric_stat(token.object_id, "toughness"),
                    ))
                    hit = self.replay(hit, load=True)
                    self.until(hit, lambda s: s.state.phase == "postcombat_main")
                    self.assertNotIn(token.object_id, {c.object_id for c in hit.state.cards.values() if c.zone == "battlefield"})
                    self.replay(hit, load=True)
            finally:
                local_db.close()

    def _monarch_combat_scene(self, *, seat="A", cast=False, blocker=False):
        game = self.session(965203)
        source = self.add(game.engine, "Okoye, Mighty and Adored", ref="warrior",
                          zone="hand" if cast else "battlefield")
        watched = self.add(game.engine, "Grizzly Bears", ref="watched", seat=seat)
        watched.acquired_control_turn_count = -1
        private = self.add(game.engine, "Unsummon", seat="D", zone="hand", ref="secret-bounce")
        if blocker:
            guard = self.add(game.engine, "Grizzly Bears", ref="guard", seat="B")
        for oid in list(game.state.players["A"].zones["hand"])[4:]:
            if oid != source.object_id:
                game.engine.move_card(oid, "graveyard", reason="setup")
        game.engine.become_monarch("B", reason="preexisting monarch")
        scenario.prepare_checkpoint(self, game, source, mana={"C": 2, "G": 1, "W": 1} if cast else None)
        if cast:
            self.cast(game, "A", source)
            self.assertIsNone(self.resolve(game))
            self.assertEqual("A", game.state.monarch)
        self.until(game, lambda g: g.state.pending_decision.kind == "semantic.target")
        self.assertEqual(("beginning_combat", ["pilot:A"]), (game.state.step, game.pending_principals()))
        for actor, targets in (("C", [watched.ref]), ("A", []), ("A", [private.ref]),
                               ("A", [watched.ref, source.ref])):
            before = authoritative_state_hash(game.state), len(game.commands)
            scenario.rejected_action(self, game.act, "pilot:" + actor, {"action_id": "choose", "targets": targets})
            self.assertEqual(before, (authoritative_state_hash(game.state), len(game.commands)))
        scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "choose", "targets": [watched.ref]})
        return game, source, watched, private, guard if blocker else None

    def _monarch_watches(self, game):
        return [row for row in game.state.delayed_triggers if row.active and "watched_attack_on_monarch" in row.condition]

    def _watch_one(self, game, watched):
        self.assertIsNone(self.resolve(game))
        self.assertEqual(1, game.state.cards[watched.object_id].counters["+1/+1"])
        row, = self._monarch_watches(game)
        self.assertEqual(watched.logical_object_id, row.condition["logical_object_id"])
        self.assertFalse(row.once)
        self.assertEqual(game.state.turn_sequence, row.expires_turn_sequence)
        return row

    def test_monarch_watch_source_and_binding(self):
        import os
        from scripts.build_test_database import export_fixture
        from scripts.compact_ci_dependencies import read_card_fixture
        from quorune.card_programs.adapters import compile_best_available_card_program
        from quorune.card_programs.binding import bind_card_program_runtime
        from quorune.semantics import SemanticRegistry

        name = "Okoye, Mighty and Adored"
        card = self.db.lookup(name)
        self.assertEqual("8fbfc5b1-2146-4d07-a5fe-5f025da31bd6", card.oracle_id)
        self.assertFalse(card.faces)
        self.assertFalse(list(self.db.rulings(card)))
        self.assertEqual("When Okoye enters, you become the monarch.\n"
                         "At the beginning of combat on your turn, put a +1/+1 counter on target creature. "
                         "Whenever that creature attacks the monarch this turn, it gains double strike and trample "
                         "until end of turn.", card.oracle_text)
        if "QUORUNE_PINNED_CARD_DB" in os.environ:
            path = Path(os.environ["QUORUNE_PINNED_CARD_DB"])
            self.assertTrue(path.is_file())
            export = Path(self.temporary.name) / "monarch-watch.json"
            export_fixture(path, export, [], [name])
            exact = read_card_fixture(export)
            compact = read_card_fixture(ROOT / "tests/fixtures/pinned-ci-backfill-part-01-cards.json")
            for key in ("cards", "rulings"):
                self.assertEqual(exact[key], [r for r in compact[key] if r["oracle_id"] == card.oracle_id])
        options = dict(capability_registry=self.registry, capability_profile="commander_review")
        ir = compile_oracle_card(card, **options)
        self.assertEqual("exact", ir.status)
        enter, combat = ir.faces[0].nodes
        self.assertTrue(enter.lowerable and combat.lowerable)
        self.assertEqual(("become-monarch-controller-v1", "combat-target-counter-watch-monarch-attack-v1"),
                         (enter.template_id, combat.template_id))
        self.assertEqual(["place_counters", "delayed_trigger"], [e["op"] for e in combat.effects])
        self.assertEqual({"zones": ["battlefield"], "categories": ["permanent"], "types_any": ["creature"],
                          "count": 1}, combat.target_schema)
        program = compile_best_available_card_program(self.db, card, semantic_registry=SemanticRegistry(), **options)
        binding = bind_card_program_runtime(program, capability_registry=self.registry, profile="commander_review")
        self.assertTrue(binding["strict_capability_ready"], binding)
        self.assertFalse(binding["blockers"])
        self.assertEqual(2, len(binding["ability_bindings"]))
        for changed in ("attacks a player", "attacks the monarch next turn", "blocks the monarch"):
            text = card.oracle_text.replace("attacks the monarch", changed)
            self.assertNotEqual("exact", compile_oracle_card(replace(card, oracle_text=text), **options).status)

    def test_monarch_watch_paid_entry_and_foreign_target(self):
        game, source, watched, _, _ = self._monarch_combat_scene(seat="C", cast=True)
        row = self._watch_one(game, watched)
        self.assertEqual(("A", source.object_id), (row.controller, row.source_object_id))
        self.replay(game, load=True)

    def test_monarch_watch_trample_strike_and_cleanup(self):
        game, source, watched, private, guard = self._monarch_combat_scene(blocker=True)
        row = self._watch_one(game, watched)
        self.attack(game, [(watched, "B")])
        item, = game.state.stack
        self.assertEqual(row.ref, item.context["delayed_trigger_ref"])
        self.assertFalse(item.targets)
        for seat in "ABC":
            public = json.dumps(game.packet("pilot:" + seat, full=True))
            for hidden in (private.ref, watched.object_id, watched.logical_object_id, source.object_id):
                self.assertNotIn(hidden, public)
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        granted = {"double strike", "trample"}
        self.assertTrue(granted <= game.engine._combat_keywords(game.state.cards[watched.object_id]))
        self.until(game, lambda g: g.state.pending_decision.kind == "combat.blockers")
        scenario.accepted_action(self, game.act, "pilot:B", {"action_id": "block", "blocks": {guard.ref: watched.ref}})
        self.until(game, lambda g: g.state.pending_decision.kind == "combat.damage")
        for lethal in (1, 2):
            command = {"action_id": "assign_damage", "assignments": [
                {"source": watched.ref, "target": guard.ref, "amount": lethal},
                {"source": watched.ref, "target": "B", "amount": 3 - lethal}]}
            before = authoritative_state_hash(game.state)
            if lethal == 1:
                scenario.rejected_action(self, game.act, "pilot:A", command)
                self.assertEqual(before, authoritative_state_hash(game.state))
            else:
                scenario.accepted_action(self, game.act, "pilot:A", command)
        self.until(game, lambda g: g.state.phase == "postcombat_main")
        self.assertEqual(36, game.state.players["B"].life)
        self.assertEqual("graveyard", game.state.cards[guard.object_id].zone)
        self.assertEqual("A", game.state.monarch)
        self.assertEqual(1, len(self._monarch_watches(game)))
        self.until(game, lambda g: g.state.active_player != "A")
        self.assertFalse(self._monarch_watches(game))
        current = game.state.cards[watched.object_id]
        self.assertFalse(granted.intersection(game.engine._combat_keywords(current)))
        self.assertEqual(1, current.counters["+1/+1"])
        self.replay(game, load=True)

    def test_monarch_watch_declaration_time_and_source_loss(self):
        for recipient in ("B", "C"):
            with self.subTest(recipient=recipient):
                game, source, watched, _, _ = self._monarch_combat_scene()
                self._watch_one(game, watched)
                game.engine.move_card(source.object_id, "graveyard", reason="source leaves")
                game.engine.become_monarch("C", reason="before declaration")
                self.checkpoint(game)
                self.attack(game, [(watched, recipient)])
                self.assertEqual(int(recipient == "C"), len(game.state.stack))
                game.engine.become_monarch("B", reason="after declaration")
                self.checkpoint(game)
                if recipient == "C":
                    self.assertIsNone(self.resolve(game))
                keywords = game.engine._combat_keywords(game.state.cards[watched.object_id])
                self.assertEqual(recipient == "C", "double strike" in keywords)
                self.assertEqual(recipient == "C", "trample" in keywords)
                self.replay(game, load=True)

    def test_monarch_watch_returned_target(self):
        for stage in ("before counter", "before declaration", "before grant"):
            with self.subTest(stage=stage):
                game, source, watched, _, _ = self._monarch_combat_scene()
                if stage != "before counter":
                    self._watch_one(game, watched)
                if stage == "before grant":
                    self.attack(game, [(watched, "B")])
                    self.assertEqual(1, len(game.state.stack))
                old = watched.logical_object_id
                game.engine.move_card(watched.object_id, "exile", reason="leave")
                game.engine.move_card(watched.object_id, "battlefield", reason="return")
                current = game.state.cards[watched.object_id]
                current.acquired_control_turn_count = -1
                self.assertNotEqual(old, current.logical_object_id)
                self.checkpoint(game)
                if stage == "before declaration":
                    self.attack(game, [(current, "B")])
                    self.assertFalse(game.state.stack)
                else:
                    self.assertIsNone(self.resolve(game))
                if stage == "before counter":
                    self.assertFalse(self._monarch_watches(game))
                current = game.state.cards[watched.object_id]
                self.assertFalse(current.counters.get("+1/+1"))
                self.assertFalse({"trample", "double strike"}.intersection(game.engine._combat_keywords(current)))
                self.replay(game, load=True)

    def test_monarch_watch_dependency_withdrawal(self):
        from capability_evidence_support import build_verified_capability_registry
        from quorune.rules.evidence_storage import read_evidence_document
        from scripts.update_capability_evidence import discover_tests
        from quorune.rules.delayed_counter_shapes import MONARCH_DEPENDENCIES
        from quorune.card_programs.binding import bind_semantic_program_runtime

        game, source, _, _, _ = self._monarch_combat_scene()
        card = self.db.by_oracle_id(source.oracle_id)
        program, = [p for p in game.engine.semantics.programs_for_oracle(card.oracle_id) if p.event == "step.begin"]
        profile = "commander_review"
        registry = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        declarations = read_evidence_document(ROOT / "platform/capability-evidence-declarations.json")
        known = set(discover_tests(ROOT).values())
        baseline = build_verified_capability_registry(
            registry, declaration_source=declarations, discovered_test_ids=known,
        )
        self.assertEqual((self.registry.fingerprint, self.registry.evidence_fingerprint),
                         (baseline.fingerprint, baseline.evidence_fingerprint))
        original = compile_oracle_card(card, capability_registry=self.registry, capability_profile=profile)
        self.assertEqual("exact", original.status, original.material_residuals)
        self.assertCountEqual(MONARCH_DEPENDENCIES, program.capability_dependencies)
        current = bind_semantic_program_runtime(program, capability_registry=self.registry, profile=profile)
        self.assertTrue(current["strict"], current["blockers"])
        for key in MONARCH_DEPENDENCIES:
            with self.subTest(key=key):
                changed = deepcopy(registry)
                row, = [item for item in changed["capabilities"] if item["id"] == key]
                self.assertEqual(self.registry.capability(key), row)
                self.assertEqual("trusted", row["status"])
                row["status"] = "implemented"
                withdrawn = build_verified_capability_registry(
                    changed, declaration_source=declarations, discovered_test_ids=known,
                )
                self.assertNotEqual(withdrawn.evidence_fingerprint, self.registry.evidence_fingerprint)
                ir = compile_oracle_card(card, capability_registry=withdrawn, capability_profile=profile)
                self.assertNotEqual("exact", ir.status)
                designation, delayed = ir.faces[0].nodes
                self.assertFalse(delayed.exact)
                blockers = {b for r in ir.material_residuals if r.residual_id in delayed.residual_ids
                            for b in r.blockers}
                self.assertIn(f"capability:status:{key}:implemented", blockers)
                self.assertFalse(any("unverified" in b for b in blockers))
                if key not in original.faces[0].nodes[0].capability_closure:
                    self.assertTrue(designation.exact, ir.material_residuals)
                kept = tuple(k for k in program.capability_dependencies if k != key)
                closure = self.registry.closure(kept, profile=profile).to_dict()
                self.assertTrue(closure["trusted"], closure)
                omitted = replace(
                    program, capability_dependencies=kept, capability_closure=closure,
                    provenance={**program.provenance, "capability_closure_fingerprint": closure["fingerprint"]},
                )
                self.assertEqual(closure["fingerprint"], omitted.provenance["capability_closure_fingerprint"])
                result = bind_semantic_program_runtime(omitted, capability_registry=self.registry, profile=profile)
                self.assertFalse(result["strict"])
                self.assertIn("capability:undeclared_runtime_dependency:" + key, result["blockers"])
                self.assertNotIn("capability:closure_binding_mismatch", result["blockers"])
                self.assertNotIn("capability:closure_untrusted", result["blockers"])
        from quorune.ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
        from quorune.rules.delayed_counter_shapes import monarch_attack_dependencies

        self.assertTrue(monarch_attack_dependencies(program))
        for label, fields in (
            ("current fragment", {"coverage": [c for c in program.coverage if c != CURRENT_ABILITY_FRAGMENT_COVERAGE]}),
            ("granted child", {"provenance": {**program.provenance, "granted_only": True}}),
            ("grant coverage", {"coverage": [*program.coverage, "granted_triggered_ability"]}),
            ("trigger identity", {"ability_id": "spell:front"}),
            ("template", {"provenance": {**program.provenance, "template_id": "wrong-template"}}),
            ("destination", {"destination": "exile"}),
            ("batch", {"coverage": [*program.coverage, "one_or_more_event_batch"]}),
        ):
            with self.subTest(event=program.event, field=label):
                changed = replace(program, **fields)
                with self.assertRaises(ValueError):
                    monarch_attack_dependencies(changed)
                self.assertFalse(bind_semantic_program_runtime(
                    changed, capability_registry=self.registry, profile="commander_review")["strict"])

        for bad in (replace(program, effects=program.effects[:1]),
                    replace(program, effects=tuple(reversed(program.effects))),
                    replace(program, effects=(program.effects[0], {"op": "delayed_trigger",
                                                                   "watched_attack_on_monarch": True})),
                    replace(program, target_schema={**program.target_schema, "controller_relation": "you"})):
            self.assertFalse(bind_semantic_program_runtime(
                bad, capability_registry=self.registry, profile="commander_review")["strict"])

    def test_monarch_watch_malformed_and_mutation(self):
        from quorune.rules.delayed_counter_shapes import validate_monarch_attack_item

        game, _, watched, _, _ = self._monarch_combat_scene()
        row = self._watch_one(game, watched)
        for bad in ({"once": True}, {"expires_turn_sequence": row.created_turn_sequence + 1},
                    {"condition": {**row.condition, "watched_attack_on_monarch": True}}):
            with self.assertRaises(ValueError):
                replace(row, **bad)
        self.attack(game, [(watched, "B")])
        item, = game.state.stack
        with self.assertRaises(ValueError):
            validate_monarch_attack_item(row, replace(item, context={**item.context, "declared_monarch": "C"}))
        def witness():
            current, _, creature, _, _ = self._monarch_combat_scene()
            self._watch_one(current, creature)
            self.attack(current, [(creature, "C")])
            self.assertFalse(current.state.stack)
        witness()
        with patch("quorune.rules.attack_batches.attacks_current_monarch", return_value=True):
            with self.assertRaises(AssertionError):
                witness()

    def test_monarch_watch_repeat_and_player_only(self):
        game, source, watched, _, _ = self._monarch_combat_scene()
        row = self._watch_one(game, watched)
        game.engine.move_card(source.object_id, "graveyard", reason="remove later combat producer")
        game.engine.turn_steps.schedule_extra_combat("A", source=source.ref)
        self.checkpoint(game)
        self.attack(game, [(watched, "B")])
        first, = game.state.stack
        self.assertEqual(row.ref, first.context["delayed_trigger_ref"])
        self.until(game, lambda g: g.state.step == "end_combat" and not g.state.stack)
        game.engine.become_monarch("C", reason="new defender")
        current = game.state.cards[watched.object_id]
        current.tapped = False
        self.checkpoint(game)
        self.attack(game, [(current, "C")])
        second, = game.state.stack
        self.assertEqual(row.ref, second.context["delayed_trigger_ref"])
        self.assertNotEqual(first.ref, second.ref)
        self.assertIsNone(self.resolve(game))
        self.replay(game, load=True)

        game, source, watched, _, _ = self._monarch_combat_scene()
        self._watch_one(game, watched)
        walker = self.add(game.engine, "Jace Beleren", seat="B")
        walker.counters["loyalty"] = 3
        other = self.add(game.engine, "Goblin Piker", ref="unwatched")
        other.acquired_control_turn_count = -1
        self.checkpoint(game)
        self.attack(game, [(watched, walker.ref), (other, "B")])
        self.assertFalse(game.state.stack)
        self.replay(game, load=True)

    def test_monarch_watch_foreign_turn(self):
        game = self.session(965204)
        source = self.add(game.engine, "Okoye, Mighty and Adored", seat="C")
        # With no eligible attackers the engine skips the declaration decision.
        self._ready_attackers(game, "Grizzly Bears")
        scenario.prepare_checkpoint(self, game, source)
        turn = game.state.turn_sequence
        self.until(game, lambda g: g.state.turn_sequence != turn or g.state.stack
                   or g.state.pending_decision.kind == "combat.attackers")
        self.assertEqual((turn, "A"), (game.state.turn_sequence, game.state.active_player))
        self.assertFalse(game.state.stack)
        self.assertEqual(("combat.attackers", ["pilot:A"]),
                         (game.state.pending_decision.kind, game.pending_principals()))
        self.assertFalse(self._monarch_watches(game))
        self.replay(game, load=True)

    def _pair_scene(self, *, count=2, sources=1, seat="A", cast=False):
        game = self.session(50860307)
        enchantments = [
            self.add(game.engine, "Love on the Battlefield", ref=f"pair-source-{i}",
                     zone="hand" if cast else "battlefield", seat=seat)
            for i in range(sources)
        ]
        creatures = [self.add(game.engine, "Grizzly Bears", ref=f"pair-bear-{i}") for i in range(count)]
        for creature in creatures:
            creature.acquired_control_turn_count = -1
        return game, enchantments, creatures

    def _declare_pair(self, game, enchantments, creatures, *, recipients=None):
        casting = enchantments[0].zone == "hand"
        scenario.prepare_checkpoint(self, game, *enchantments, mana={"C": 1, "U": 1, "R": 1} if casting else None)
        if casting:
            self.cast(game, "A", enchantments[0])
            self.assertIsNone(self.resolve(game))
        hand = len(game.state.players["A"].zones["hand"])
        self.attack(game, list(zip(creatures, recipients or ["B"] * len(creatures), strict=True)))
        return hand

    def _pair_watches(self, game):
        return [row for row in game.state.delayed_triggers if row.active and "declared_combat_counter" in row.condition]

    def _has_strike(self, game, card):
        return "first strike" in game.engine._combat_keywords(game.state.cards[card.object_id])

    def test_attackpair_original_binding(self):
        from common import resolve_pinned_card_db
        from quorune.card_programs.adapters import compile_best_available_card_program
        from quorune.card_programs.binding import bind_card_program_runtime
        from quorune.rules.delayed_counter_shapes import PAIR_TEMPLATE, attack_pair_effects
        from quorune.semantics import SemanticRegistry

        db = CardDatabase(resolve_pinned_card_db())
        self.addCleanup(db.close)
        original = db.lookup("Love on the Battlefield")
        self.assertEqual("645dbd86-fe30-4897-a3ca-633f07ec5b54", original.oracle_id)
        self.assertEqual(self.db.lookup(original.name).oracle_text, original.oracle_text)
        options = dict(capability_registry=self.registry, capability_profile="commander_review")
        ir = compile_oracle_card(original, **options)
        node, = ir.faces[0].nodes
        self.assertEqual(("exact", "front:n1", PAIR_TEMPLATE), (ir.status, node.node_id, node.template_id))
        self.assertTrue(node.lowerable)
        self.assertEqual(original.oracle_text, original.oracle_text[node.span.start:node.span.end])
        self.assertEqual(attack_pair_effects(), tuple(node.effects))
        program = compile_best_available_card_program(db, original, semantic_registry=SemanticRegistry(), **options)
        result = bind_card_program_runtime(program, capability_registry=self.registry, profile="commander_review")
        self.assertTrue(result["strict_capability_ready"], result)
        self.assertEqual([], result["blockers"])
        self.assertEqual(1, len(result["ability_bindings"]))

    def test_attackpair_grammar(self):
        from quorune.compiler.qualified_attack_batches import qualified_attack_batch_binding_spec

        text = self.db.lookup("Love on the Battlefield").oracle_text
        for clause_index, altered in enumerate((text.split(". Whenever")[0] + ".", text.replace("then draw", "then you may draw"),
                        text.replace("this combat", "this turn"), text.replace("exactly two", "at least two"),
                        text.replace("those creatures gain", "draw a card, then those creatures gain")
                            .replace(", then draw a card", ""))):
            with self.subTest(clause_index=clause_index):
                self.assertIsNone(qualified_attack_batch_binding_spec(altered))

    def test_attackpair_renamed(self):
        from quorune.rules.delayed_counter_shapes import PAIR_TEMPLATE

        record = self.db.lookup("Love on the Battlefield")
        for source in (replace(record, name="Declaration witness"),
                       self.db.lookup("Tide Skimmer")):
            ir = compile_oracle_card(source, capability_registry=self.registry, capability_profile="commander_review")
            self.assertEqual("exact", ir.status)
            self.assertEqual(source.name == "Declaration witness",
                             any(node.template_id == PAIR_TEMPLATE for node in ir.faces[0].nodes))

    def test_attackpair_positive_resolution(self):
        game, sources, bodies = self._pair_scene(cast=True)
        hand = self._declare_pair(game, sources, bodies)
        self.assertEqual(1, self.trigger_count(game, sources[0]))
        self.assertFalse(self._pair_watches(game))
        self.assertIsNone(self.resolve(game))
        self.assertTrue(all(self._has_strike(game, body) for body in bodies))
        self.assertEqual(hand + 1, len(game.state.players["A"].zones["hand"]))
        self.assertCountEqual([body.object_id for body in bodies],
                              [row.condition["source_object_id"] for row in self._pair_watches(game)])
        self.replay(game, load=True)

    def test_attackpair_negative_boundary(self):
        for size in (0, 1, 3):
            with self.subTest(size=size):
                game, sources, bodies = self._pair_scene(count=size)
                if not bodies:
                    self._ready_attackers(game, "Goblin Piker")
                hand = self._declare_pair(game, sources, bodies)
                if size == 3:
                    game.engine.move_card(bodies[-1].object_id, "hand", reason="response")
                self.assertEqual(0, self.trigger_count(game, sources[0]))
                self.assertFalse(self._pair_watches(game))
                self.assertFalse(any(self._has_strike(game, card) for card in bodies if card.zone == "battlefield"))
                self.assertEqual(hand + int(size == 3), len(game.state.players["A"].zones["hand"]))

    def test_attackpair_split_defenders(self):
        for recipient in ("player", "walker", "battle"):
            with self.subTest(recipient=recipient):
                game, sources, bodies = self._pair_scene()
                target = "C"
                if recipient == "walker":
                    walker = self.add(game.engine, "Jace Beleren", seat="C")
                    walker.counters["loyalty"] = 3
                    target = walker.ref
                elif recipient == "battle":
                    battle = self.add(game.engine, "Invasion of Zendikar")
                    battle.battle_protector = "C"
                    battle.counters["defense"] = 3
                    target = battle.ref
                self._declare_pair(game, sources, bodies, recipients=("B", target))
                self.assertEqual(1, self.trigger_count(game, sources[0]))
                self.assertIsNone(self.resolve(game))
                self.assertEqual(2, len(self._pair_watches(game)))

    def test_attackpair_entries(self):
        from quorune.combat_relationship_state import AttackDeclarationAssignment, commit_attack_declaration

        for count in (1, 2):
            game, sources, bodies = self._pair_scene(count=count)
            self._declare_pair(game, sources, bodies)
            late = self.add(game.engine, "Goblin Piker", ref="late-token")
            late.is_token = True
            late.object_kind = "token"
            assignment = AttackDeclarationAssignment(late.object_id, "B", "player", "B", None)
            commit_attack_declaration(game.state.combat, game.state.cards, controller="A",
                                      assignments=(assignment,), preserve_bands=True)
            self.assertEqual(int(count == 2), self.trigger_count(game, sources[0]))
            if count == 2:
                self.assertIsNone(self.resolve(game))
            self.assertFalse(self._has_strike(game, late))
            self.assertNotIn(late.object_id, [row.condition["source_object_id"] for row in self._pair_watches(game)])

    def test_attackpair_controller_and_incarnation(self):
        game, sources, bodies = self._pair_scene(seat="B")
        self._declare_pair(game, sources, bodies)
        self.assertEqual(0, self.trigger_count(game, sources[0]))
        game, sources, bodies = self._pair_scene()
        bodies[0].is_token = True
        bodies[0].object_kind = "token"
        self._declare_pair(game, sources, bodies)
        self.assertIsNone(self.resolve(game))
        self.assertTrue(self._has_strike(game, bodies[0]))
        self.assertIn(bodies[0].logical_object_id,
                      [row.condition["source_logical_object_id"] for row in self._pair_watches(game)])

    def test_attackpair_source_attacks(self):
        from quorune.rules.attack_batches import attack_pair_condition, qualified_attack_incarnations

        game, sources, bodies = self._pair_scene()
        self._declare_pair(game, sources, bodies)
        item, = game.state.stack
        # The exact declaration predicate must include the source when it is itself an attacker.
        condition = attack_pair_condition()["all"][1]
        members = qualified_attack_incarnations(bodies[0], condition, item.context)
        self.assertCountEqual([(card.ref, card.logical_object_id) for card in bodies], members)

    def test_attackpair_no_target(self):
        game, sources, bodies = self._pair_scene()
        for card, keyword in zip(bodies, ("Shroud", "Hexproof"), strict=True):
            card.temporary_keywords.append(keyword)
        self._declare_pair(game, sources, bodies)
        item, = game.state.stack
        self.assertFalse(item.targets)
        self.assertIsNone(self.resolve(game))
        self.assertTrue(all(self._has_strike(game, body) for body in bodies))

    def test_attackpair_order(self):
        game, sources, bodies = self._pair_scene(sources=2)
        hand = self._declare_pair(game, sources, bodies)
        self.assertCountEqual([source.object_id for source in sources], [item.source_object_id for item in game.state.stack])
        self.assertIsNone(self.resolve(game))
        self.assertEqual(hand + 2, len(game.state.players["A"].zones["hand"]))
        self.assertEqual(4, len(self._pair_watches(game)))
        self.replay(game, load=True)

    def test_attackpair_countered(self):
        game, sources, bodies = self._pair_scene()
        hand = self._declare_pair(game, sources, bodies)
        item, = game.state.stack
        game.engine._counter_stack_item(item.ref, reason="counter triggered ability")
        self.assertFalse(game.state.stack)
        self.assertFalse(self._pair_watches(game))
        self.assertEqual(hand, len(game.state.players["A"].zones["hand"]))
        self.assertFalse(any(self._has_strike(game, card) for card in bodies))

    def test_attackpair_partial(self):
        game, sources, bodies = self._pair_scene()
        hand = self._declare_pair(game, sources, bodies)
        original = bodies[0].logical_object_id
        game.engine.move_card(bodies[0].object_id, "exile", reason="blink")
        game.engine.move_card(bodies[0].object_id, "battlefield", controller="A", reason="return")
        self.assertNotEqual(original, game.state.cards[bodies[0].object_id].logical_object_id)
        self.assertIsNone(self.resolve(game))
        self.assertFalse(self._has_strike(game, bodies[0]))
        self.assertTrue(self._has_strike(game, bodies[1]))
        self.assertEqual(hand + 1, len(game.state.players["A"].zones["hand"]))
        self.assertIn(original, [row.condition["source_logical_object_id"] for row in self._pair_watches(game)])

    def test_attackpair_none(self):
        game, sources, bodies = self._pair_scene()
        hand = self._declare_pair(game, sources, bodies)
        for card in bodies:
            game.engine.move_card(card.object_id, "graveyard", reason="response")
        self.assertIsNone(self.resolve(game))
        self.assertEqual(hand + 1, len(game.state.players["A"].zones["hand"]))
        self.assertFalse(any(card.counters for card in bodies))

    def test_attackpair_source_loss(self):
        game, sources, bodies = self._pair_scene()
        hand = self._declare_pair(game, sources, bodies)
        original = sources[0].logical_object_id
        game.engine.move_card(sources[0].object_id, "graveyard", reason="response")
        self.assertIsNone(self.resolve(game))
        self.assertEqual(hand + 1, len(game.state.players["A"].zones["hand"]))
        self.assertTrue(all(self._has_strike(game, card) for card in bodies))
        self.assertEqual([("A", original)] * 2,
                         [(row.controller, row.source_logical_object_id) for row in self._pair_watches(game)])

    def _pair_pending_dredge(self):
        game, sources, bodies = self._pair_scene()
        dredger = self.add(game.engine, "Dakmor Salvage", zone="graveyard")
        self.assert_closed(game, dredger)
        self._declare_pair(game, sources, bodies)
        self.assertEqual("draw.replacement", self.resolve(game).kind)
        return game, bodies, dredger

    def test_attackpair_strike_order(self):
        game, bodies, _ = self._pair_pending_dredge()
        self.assertTrue(all(self._has_strike(game, card) for card in bodies))
        self.assertFalse(self._pair_watches(game))
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:B", {"action_id": "pass"}).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))

    def test_attackpair_combat_steps(self):
        game, sources, bodies = self._pair_scene()
        blocker = self.add(game.engine, "Grizzly Bears", seat="B", ref="defending-bear")
        self._declare_pair(game, sources, bodies)
        self.assertIsNone(self.resolve(game))
        self.until(game, lambda current: current.state.pending_decision is not None
                   and current.state.pending_decision.kind == "combat.blockers")
        scenario.accepted_action(self, game.act, "pilot:B", {"action_id": "block",
                                                           "blocks": {blocker.ref: bodies[0].ref}})
        self.until(game, lambda current: current.state.phase == "postcombat_main")
        self.assertEqual("graveyard", game.state.cards[blocker.object_id].zone)
        self.assertEqual("battlefield", game.state.cards[bodies[0].object_id].zone)
        self.assertEqual(0, game.state.cards[bodies[0].object_id].counters.get("+1/+1", 0))
        self.assertEqual(1, game.state.cards[bodies[1].object_id].counters.get("+1/+1", 0))

    def test_attackpair_cleanup(self):
        game, sources, bodies = self._pair_scene(count=1)
        bodies.extend(self._ready_attackers(game, "Odric, Master Tactician"))
        self.assertTrue(self._has_strike(game, bodies[1]))
        # Keep the post-draw hand below the cleanup discard threshold.
        for oid in list(game.state.players["A"].zones["hand"])[4:]:
            game.engine.move_card(oid, "graveyard", reason="setup")
        self._declare_pair(game, sources, bodies)
        self.until(game, lambda current: current.state.phase == "postcombat_main")
        self.assertTrue(all(self._has_strike(game, card) for card in bodies))
        self.assertFalse(self._pair_watches(game))
        self.until(game, lambda current: current.state.active_player != "A")
        self.assertFalse(self._has_strike(game, bodies[0]))
        self.assertTrue(self._has_strike(game, bodies[1]))

    def test_attackpair_draw_once(self):
        from quorune.drawing.restrictions import drawn_this_turn

        for block in (True, False):
            game, sources, bodies = self._pair_scene()
            blockers = [self.add(game.engine, "Grizzly Bears", seat="B", ref=f"block-{i}") for i in range(2)]
            self._declare_pair(game, sources, bodies)
            self.assertIsNone(self.resolve(game))
            self.until(game, lambda g: g.state.pending_decision is not None
                       and g.state.pending_decision.kind == "combat.blockers")
            assignments = {b.ref: a.ref for b, a in zip(blockers, bodies, strict=True)} if block else {}
            scenario.accepted_action(self, game.act, "pilot:B", {"action_id": "block", "blocks": assignments})
            self.until(game, lambda current: current.state.phase == "postcombat_main")
            self.assertEqual(1, drawn_this_turn(game.engine, "A"))
            self.assertEqual([int(not block)] * 2,
                             [game.state.cards[c.object_id].counters.get("+1/+1", 0) for c in bodies])

    def test_attackpair_draw_replacement(self):
        from quorune.drawing.restrictions import drawn_this_turn

        game, bodies, dredger = self._pair_pending_dredge()
        game = self.replay(game, load=True)
        options = game.packet("pilot:A", full=True)["decision"]["ctx"]["options"]
        choice, = [option for option in options if "Dredge" in option["label"]]
        scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "choose", "choice": choice["id"]})
        self.assertIsNone(self.resolve(game))
        self.assertEqual("hand", game.state.cards[dredger.object_id].zone)
        self.assertEqual(0, drawn_this_turn(game.engine, "A"))
        self.assertEqual(2, len(self._pair_watches(game)))
        self.until(game, lambda current: current.state.phase == "postcombat_main")
        self.assertTrue(all(game.state.cards[card.object_id].counters.get("+1/+1") == 1 for card in bodies))
        self.replay(game, load=True)

    def test_attackpair_empty_library(self):
        game, sources, bodies = self._pair_scene()
        for oid in list(game.state.players["A"].zones["library"]):
            game.engine.move_card(oid, "graveyard", reason="empty library")
        self._declare_pair(game, sources, bodies)
        self.assertEqual(1, self.trigger_count(game, sources[0]))
        self.resolve(game)
        self.assertNotIn("A", game.state.active_seats())

    def test_attackpair_dependency_withdrawal(self):
        from capability_registry_support import registry_downgrading, registry_without_cap
        from quorune.rules.delayed_counter_shapes import PAIR_CAPABILITY, PAIR_DEPENDENCIES
        from runtime_assertion_support import assert_p2_wire_fail_closed_without_caps

        original = self.db.lookup("Love on the Battlefield")
        assert_p2_wire_fail_closed_without_caps(
            self, [(original.name, original, PAIR_CAPABILITY)],
            ROOT / "quorune/rules/capability-registry.json",
            compile_fn=compile_oracle_card, registry_without_cap_fn=registry_without_cap, assert_residuals=True,
        )
        # Keep shared registry rows and their aggregate references intact while withdrawing trust.
        for dep in PAIR_DEPENDENCIES:
            with self.subTest(dependency=dep):
                registry = registry_downgrading(dep, verified_fingerprint=self.registry.evidence_fingerprint)
                ir = compile_oracle_card(original, capability_registry=registry, capability_profile="commander_review")
                self.assertNotEqual("exact", ir.status)
                blockers = {item for residual in ir.material_residuals for item in residual.blockers}
                self.assertIn(f"capability:status:{dep}:implemented", blockers)

    def test_attackpair_bypass(self):
        from quorune.rules.delayed_counter_shapes import attack_pair_effects

        game, sources, bodies = self._pair_scene()
        self._declare_pair(game, sources, bodies)
        for command in ({"action_id": "effect", "effect": attack_pair_effects()[0]},
                        {"action_id": "trigger", "source": sources[0].ref, "effects": list(attack_pair_effects())}):
            before = authoritative_state_hash(game.state), len(game.commands)
            scenario.rejected_action(self, game.act, game.pending_principals()[0], command)
            self.assertEqual(before, (authoritative_state_hash(game.state), len(game.commands)))

    def test_attackpair_privacy_rollback_replay(self):
        game, sources, bodies = self._pair_scene(cast=True)
        bodies[0].temporary_keywords.append("Double strike")
        self._declare_pair(game, sources, bodies)
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.until(game, lambda current: current.state.phase == "postcombat_main")
        self.assertEqual([2, 1], [game.state.cards[body.object_id].counters.get("+1/+1", 0) for body in bodies])
        self.assertFalse(self._pair_watches(game))
        self.replay(game, load=True)

    def test_attackpair_visibility(self):
        game, sources, bodies = self._pair_scene()
        self._declare_pair(game, sources, bodies)
        self.assertIsNone(self.resolve(game))
        drawn = game.state.cards[game.state.players["A"].zones["hand"][-1]].ref
        for current in (game, self.replay(game, load=True)):
            self.assertIn(drawn, json.dumps(current.packet("pilot:A", full=True)))
            for principal in ("pilot:B", "pilot:C", "pilot:D", "spectator"):
                packet = json.dumps(current.packet(principal, full=True))
                self.assertNotIn(drawn, packet)
                self.assertNotIn("declared_attack_pair", packet)
