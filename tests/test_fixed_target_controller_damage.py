"""Pinned CR120.4/608.2b: one target and its controller-side damage share."""
from quorune.rules.capabilities import read_capability_registry_document
from dataclasses import replace
import json
from pathlib import Path
from types import SimpleNamespace
import tempfile
import unittest
from unittest.mock import patch

from common import ROOT, packet_without_decision_capability
import scenario_protocol_fixture as scenario
from native_database_fixture import finish_bound_native_database
from quorune.preflight import card_semantic_status
from runtime_assertion_support import assert_rejected_action_preserves_state_hash as reject_unchanged
from inherited_composition_fixture import InheritedNativeFixture
from test_qualified_zone_event_queries import query_record
from quorune.carddb import CardDatabase
from quorune.compiler.fixed_dual_damage_templates import fixed_dual_damage_template
from quorune.deck import DeckDefinition,DeckEntry
from quorune.fixed_dual_damage_model import (FixedTargetControllerDamageSpec,FIXED_DUAL_DAMAGE_FIELD as FIELD,
    FIXED_DUAL_DAMAGE_CAPABILITY as CAPABILITY,FIXED_DUAL_DAMAGE_MECHANIC as MECHANIC)
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.fixed_dual_damage import (bound_fixed_dual_damage_recipients,
    bind_fixed_dual_damage,fixed_dual_damage_node_capabilities,fixed_dual_damage_payload_dependencies)
from quorune.semantic_runtime import default_semantic_interpreter
from scripts.build_test_database import build_fixture_database


class FixedDualDamageCompilerTests(unittest.TestCase):
    def test_single_instruction_composes_existing_target_authority_and_fixed_amounts(self):
        registry = load_default_capability_registry()
        for text,kind in (('Generic Query Observer deals 4 damage to any target and 2 damage to you.','Instant'),
                ('{T}: This creature deals 2 damage to any target and 3 damage to you.','Creature'),
                ('When this artifact enters, it deals 4 damage to any target and 3 damage to you.','Artifact')):
            ir = compile_oracle_card(replace(query_record(text),type_line=kind),capability_registry=registry)
            self.assertEqual('exact',ir.status,ir.material_residuals)
            node = ir.faces[0].nodes[0];self.assertEqual(1,len(node.effects))
            effect = node.effects[0];spec = FixedTargetControllerDamageSpec.from_dict(effect[FIELD])
            self.assertEqual(spec.total,effect['amount']);self.assertEqual('damage_fixed_set',effect['op'])
            self.assertIn(CAPABILITY,node.capability_dependencies)
            self.assertIn('damage.batch.fixed_set',node.capability_dependencies)
            self.assertEqual(1,node.target_schema['count'])

    def test_bound_controller_collision_is_one_combined_damage_event(self):
        spec = FixedTargetControllerDamageSpec(4,2)
        value = {**spec.to_dict(),'recipients':[{'ref':'A','logical_object_id':None,'amount':6}]}
        effect = {'op':'damage_fixed_set','source':'spell-ref','amount':6,FIELD:value}
        plan = default_semantic_interpreter().lower_for_seats(effect,actor='A',default_reason='fixed dual damage',
            seats=('A','B','C','D'),active_seats=('A','B','C','D'),apnap_order=('A','B','C','D'))
        intent, = plan.intents
        self.assertIsNone(intent.spec);self.assertEqual((('A',6),),tuple((row.ref,row.amount) for row in intent.allocated_recipients))
        retained = {**effect,'_replacement_selections':[]}
        item = SimpleNamespace(controller='A',targets=['A'],context={'targets_revalidated':True})
        self.assertEqual(value,bind_fixed_dual_damage(None,retained,item),'a pending continuation retains its sealed recipients without querying again')
        for targets in (['D'],[],[None]):
            with self.assertRaises(ValueError):
                bind_fixed_dual_damage(None,retained,SimpleNamespace(controller='A',targets=targets,context=item.context))
        for bad in ({'schema_version':True},{'target_amount':True},{'controller_amount':0},{'extra':1}):
            with self.subTest(bad=bad),self.assertRaises(ValueError):FixedTargetControllerDamageSpec.from_dict({**spec.to_dict(),**bad})
        for rows in ([{'ref':'B','logical_object_id':None,'amount':6}],
                [{'ref':'D','logical_object_id':None,'amount':4},{'ref':'B','logical_object_id':None,'amount':2}],
                [{'ref':'A','logical_object_id':None,'amount':4},{'ref':'A','logical_object_id':None,'amount':2}]):
            with self.assertRaises(ValueError):bound_fixed_dual_damage_recipients({**spec.to_dict(),'recipients':rows},actor='A',amount=6)
        with self.assertRaises(ValueError):
            default_semantic_interpreter().lower_for_seats({**effect,'groups':[]},actor='A',default_reason='mixed',
                seats=('A','B'),active_seats=('A','B'),apnap_order=('A','B'))

    def test_unbound_source_variable_amounts_unknown_riders_and_malformed_descriptors_reject(self):
        for text in ('It deals 4 damage to any target and 2 damage to you.',
                'Generic Query Observer deals X damage to any target and 2 damage to you.',
                'Generic Query Observer deals 4 damage to each opponent and 2 damage to you.',
                'Generic Query Observer deals 4 damage to any target and X damage to you.',
                'Generic Query Observer deals 4 damage to any target and 2 damage to you. Rewrite history.'):
            self.assertIsNone(fixed_dual_damage_template(text,card_name='Generic Query Observer',source_is_permanent=False))
        template = fixed_dual_damage_template('Generic Query Observer deals 4 damage to any target and 2 damage to you.',
            card_name='Generic Query Observer',source_is_permanent=False)
        _,effects,schema,mechanics = template.compiled()
        for changed in ({'amount':True},{'amount':4},{'source':'$controller'},{'groups':[]}):
            altered = {**effects[0],**changed}
            self.assertEqual((),fixed_dual_damage_node_capabilities(effects=(altered,),target_schema=schema,mechanic_ids=mechanics))
            with self.assertRaises(ValueError):fixed_dual_damage_payload_dependencies(altered,mechanics=mechanics)
        with self.assertRaises(ValueError):fixed_dual_damage_payload_dependencies(effects[0],mechanics=tuple(m for m in mechanics if m!=MECHANIC))

    def test_verified_dual_owner_withdrawal_keeps_plain_damage_available(self):
        from capability_evidence_support import build_verified_capability_registry
        raw = read_capability_registry_document(ROOT/'quorune/rules/capability-registry.json')
        next(row for row in raw['capabilities'] if row['id']==CAPABILITY).update(status='blocked',blockers=['dual owner withdrawn'])
        registry = build_verified_capability_registry(raw)
        for text,expected in (('Generic Query Observer deals 4 damage to any target and 2 damage to you.',False),
                ('Generic Query Observer deals 4 damage to any target.',True),('Draw a card.',True)):
            self.assertEqual(expected,compile_oracle_card(replace(query_record(text),type_line='Instant'),capability_registry=registry).status=='exact')


class FixedDualDamageNativeTests(InheritedNativeFixture,unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory();path = Path(cls.temporary.name)/'fixed-dual-damage.sqlite3'
        base = json.loads((ROOT/'tests/fixtures/bound-effect-program-cards.json').read_text(encoding='utf-8'))
        base['cards'] = [row for row in base['cards'] if row['name']=='Generic Bound Plains'];base['rulings'] = []
        basic = Path(cls.temporary.name)/'basic.json';basic.write_text(json.dumps(base),encoding='utf-8')
        build_fixture_database([basic,ROOT/'tests/fixtures/fixed-target-controller-damage-cards.json'],path)
        cls.db = CardDatabase(path);cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition('Fixed dual damage',[DeckEntry('Sliver Hivelord',1,'commander'),DeckEntry('Generic Bound Plains',30)],['Sliver Hivelord'])

    def private_finish(self,session,private):
        for seat in 'ABD':self.assertNotIn(private.ref,json.dumps(session.packet('pilot:'+seat,full=True)))
        self.replay(session,load=True)

    def test_actual_char_self_target_is_one_six_damage_event_and_illegal_target_prevents_self_damage(self):
        import quorune.fixed_damage_set as owner
        original = owner.resolve_damage_batch
        for invalid in (False,True):
            with self.subTest(invalid=invalid):
                session = self.session(994100+invalid);source = self.add(session.engine,'Char',zone='hand')
                target = self.add(session.engine,'Grizzly Bears',seat='B')
                bounce = self.add(session.engine,'Unsummon',seat='B',zone='hand');self.add(session.engine,'Island',seat='B')
                private = self.add(session.engine,'Counterspell',seat='C',zone='hand',ref='char-dual-private')
                self.assert_closed(session,source);self.prepare(session,mana={'C':2,'R':1});self.checkpoint(session)
                self.cast(session,'A',source,targets=[target.ref if invalid else 'A'])
                if invalid:self.cast(session,'B',bounce,targets=[target.ref]);self.resolve_top(session)
                session = self.replay(session,load=True);observed = []
                def capture(host,proposals,**kwargs):
                    observed.append(tuple((p.recipient.ref,p.amount) for p in proposals))
                    return original(host,proposals,**kwargs)
                with patch.object(owner,'resolve_damage_batch',capture):self.assertIsNone(self.resolve(session))
                self.assertEqual([] if invalid else [(('A',6),)],observed)
                self.assertEqual(40 if invalid else 34,session.state.players['A'].life)
                self.assertEqual(40,session.state.players['B'].life);self.private_finish(session,private)

    def borrowed_artillery_witness(self,seed):
        session = self.session(seed);source = self.add(session.engine,'Goblin Artillery');source.owner = 'B';source.acquired_control_turn_count = -1
        bounce = self.add(session.engine,'Unsummon',seat='B',zone='hand');self.add(session.engine,'Island',seat='B')
        private = self.add(session.engine,'Counterspell',seat='C',zone='hand',ref='artillery-dual-private')
        self.assert_closed(session,source);self.prepare(session);self.checkpoint(session)
        self.priority(session,'A')
        action = next(row for row in session.packet('pilot:A',full=True)['decision']['ctx']['legal']['actions']
            if row['id'].startswith('activate:'+source.ref+':'))
        command = {'action_id':action['id'],'targets':['D'],'pay':'auto'}
        before = authoritative_state_hash(session.state)
        self.assertFalse(session.act('pilot:C',command).ok);self.assertEqual(before,authoritative_state_hash(session.state))
        result = session.act('pilot:A',command);self.assertTrue(result.ok,result.summary);self.assertTrue(session.state.cards[source.object_id].tapped)
        self.cast(session,'B',bounce,targets=[source.ref]);self.resolve_top(session)
        self.assertEqual('hand',session.state.cards[source.object_id].zone);self.assertIn(source.object_id,session.state.players['B'].zones['hand'])
        session = self.replay(session,load=True);self.assertIsNone(self.resolve(session))
        self.assertEqual(37,session.state.players['A'].life,'ability controller damage must survive source departure')
        self.assertEqual(38,session.state.players['D'].life);self.assertEqual(40,session.state.players['B'].life)
        self.private_finish(session,private)

    def test_actual_borrowed_artillery_damage_uses_ability_controller_after_source_bounce(self):
        self.borrowed_artillery_witness(994110)

    def test_actual_cannonade_deals_both_amounts_then_draws_once(self):
        session = self.session(994120);source = self.add(session.engine,'Orcish Cannonade',zone='hand')
        target = self.add(session.engine,'Grizzly Bears',seat='B')
        private = self.add(session.engine,'Counterspell',seat='C',zone='hand',ref='cannonade-dual-private')
        self.assert_closed(session,source);self.prepare(session,mana={'C':1,'R':2});self.checkpoint(session)
        self.cast(session,'A',source,targets=[target.ref]);hand = len(session.state.players['A'].zones['hand'])
        session = self.replay(session,load=True);self.assertIsNone(self.resolve(session))
        self.assertEqual('graveyard',session.state.cards[target.object_id].zone);self.assertEqual(37,session.state.players['A'].life)
        self.assertEqual(hand+1,len(session.state.players['A'].zones['hand']));self.private_finish(session,private)

    def test_actual_pizza_entry_target_choice_deals_to_target_and_controller(self):
        session = self.session(994130);source = self.add(session.engine,'Spicy Oatmeal Pizza',zone='hand')
        private = self.add(session.engine,'Counterspell',seat='C',zone='hand',ref='pizza-dual-private')
        self.assert_closed(session,source);self.prepare(session,mana={'C':20,'R':5,'G':5,'W':5,'U':5,'B':5});self.checkpoint(session)
        self.cast(session,'A',source);self.assertEqual('semantic.target',self.resolve(session).kind)
        session = self.replay(session,load=True);self.target(session,'A',['D']);self.assertIsNone(self.resolve(session))
        self.assertEqual('battlefield',session.state.cards[source.object_id].zone)
        self.assertEqual(36,session.state.players['D'].life);self.assertEqual(37,session.state.players['A'].life)
        self.private_finish(session,private)

    def test_actual_competing_replacements_remain_precommit_and_replay_for_both_recipients(self):
        session = self.session(994140);source = self.add(session.engine,'Char',zone='hand')
        first = self.add(session.engine,'Furnace of Rath',ref='first-dual-furnace')
        second = self.add(session.engine,'Furnace of Rath',seat='C',ref='second-dual-furnace')
        private = self.add(session.engine,'Counterspell',seat='C',zone='hand',ref='replacement-dual-private')
        self.assert_closed(session,source)
        for card in (first,second):
            programs = [program for program in session.engine.semantics.programs_for_oracle(card.oracle_id) if program.handlers]
            self.assertTrue(programs)
            self.assertTrue(all(session.engine.semantic_program_is_current_trusted(program) for program in programs),
                'replacement controls use their actual reviewed trust basis, without a whole-card closure claim')
        self.prepare(session,mana={'C':2,'R':1});self.checkpoint(session);self.cast(session,'A',source,targets=['D'])
        self.assertEqual('replacement.order',self.resolve(session).kind)
        for actor in ('A','D'):
            self.assertEqual([actor],session.state.pending_decision.actors)
            self.assertEqual((40,40),(session.state.players['A'].life,session.state.players['D'].life),'damage batch must remain entirely precommit')
            packet = session.packet('pilot:'+actor,full=True);choice = packet['decision']['ctx']['options'][0]['id']
            before = authoritative_state_hash(session.state)
            for principal,selection in (('B',choice),(actor,'not-an-option')):
                self.assertFalse(session.act('pilot:'+principal,{'action_id':'choose','choices':{'replacement':selection}}).ok)
                self.assertEqual(before,authoritative_state_hash(session.state))
            session = self.replay(session,load=True)
            result = session.act('pilot:'+actor,{'action_id':'choose','choices':{'replacement':choice}});self.assertTrue(result.ok,result.summary)
        self.assertIsNone(self.resolve(session));self.assertEqual(32,session.state.players['A'].life);self.assertEqual(24,session.state.players['D'].life)
        self.private_finish(session,private)

    def test_normal_binding_cannot_omit_dual_batch_controller_or_target_authority(self):
        from quorune.card_programs.binding import bind_semantic_program_runtime
        session = self.session(994150);source = self.add(session.engine,'Goblin Artillery');self.assert_closed(session,source)
        program, = [program for program in session.engine.semantics.programs_for_oracle(source.oracle_id)
            if any(FIELD in effect for effect in program.effects)]
        for cap in (CAPABILITY,'damage.batch.fixed_set','damage.result.player_life','damage.result.multitype_permanent','damage.source.stack_current_or_lki'):
            dependencies = tuple(value for value in program.capability_dependencies if value!=cap)
            missing = replace(program,capability_dependencies=dependencies,capability_closure=self.registry.closure(dependencies,profile='commander_review').to_dict())
            bound = bind_semantic_program_runtime(missing,capability_registry=self.registry,profile='commander_review')
            self.assertFalse(bound['strict']);self.assertIn('capability:undeclared_runtime_dependency:'+cap,bound['blockers'])

    def test_fresh_controller_commit_omission_is_killed_by_actual_borrowed_activation(self):
        import quorune.fixed_damage_set as owner
        original = owner.resolve_damage_batch;observed = []
        def omitted(host,proposals,**kwargs):
            observed.append(True)
            return original(host,tuple(p for p in proposals if p.recipient.ref!='A'),**kwargs)
        with patch.object(owner,'resolve_damage_batch',omitted):
            with self.assertRaisesRegex(AssertionError,'ability controller damage must survive'):
                self.borrowed_artillery_witness(994160)
        self.assertTrue(observed)


_BELLOWING_FIEND_FIXTURE = {
    "oracle_id": "37331d0e-edda-4791-8bcc-fb457f984877",
    "name": "Bellowing Fiend",
    "mana_cost": "{4}{B}",
    "cmc": 5.0,
    "type_line": "Creature \u2014 Spirit",
    "oracle_text": "Flying\nWhenever this creature deals damage to a creature, this creature deals 3 damage to that creature's controller and 3 damage to you.",
    "power": "3",
    "toughness": "3",
    "loyalty": None,
    "defense": None,
    "colors": ["B"],
    "color_identity": ["B"],
    "keywords": ["Flying"],
    "produced_mana": [],
    "layout": "normal",
    "released_at": "1997-10-14",
    "legalities": {
        "alchemy": "not_legal",
        "brawl": "not_legal",
        "commander": "legal",
        "competitivebrawl": "not_legal",
        "duel": "legal",
        "future": "not_legal",
        "gladiator": "not_legal",
        "historic": "not_legal",
        "legacy": "legal",
        "modern": "not_legal",
        "oathbreaker": "legal",
        "oldschool": "not_legal",
        "pauper": "not_legal",
        "paupercommander": "not_legal",
        "penny": "not_legal",
        "pioneer": "not_legal",
        "predh": "legal",
        "premodern": "legal",
        "standard": "not_legal",
        "standardbrawl": "not_legal",
        "timeless": "not_legal",
        "tlr": "not_legal",
        "vintage": "legal",
    },
}


class BellowingFiendDualDamageTests(unittest.TestCase):
    def test_damaged_controller_result_requires_a_real_source_and_both_shares(self):
        from types import SimpleNamespace
        from quorune.rules.damage_permanent_recipients import damage_permanent_runtime_dependencies

        _, effects, target, mechanics = fixed_dual_damage_template(
            "This creature deals 3 damage to that creature's controller and 3 damage to you.",
            card_name="Damage source", source_is_permanent=True,
        ).compiled()
        conditions = [
            {"field": "source", "op": "eq", "value": "$source.ref"},
            {"field": "source_logical_object_id", "op": "eq", "value": "$source.logical_object_id"},
            {"field": "target_kind", "op": "eq", "value": "permanent"},
            {"field": "target_types", "op": "contains_any", "value": ["creature"]},
        ]
        valid = dict(
            effects=effects, coverage=mechanics, event="damage.dealt", active_zone="battlefield",
            event_condition={"all": conditions}, handlers=(), cost_schema=None,
            target_schema=target, trigger_limit=None, destination=None,
        )
        required = damage_permanent_runtime_dependencies(SimpleNamespace(**valid))
        self.assertIn(CAPABILITY, required)
        self.assertIn("trigger.event.damage_permanent_recipient", required)
        for fields in (
            {"event_condition": {"all": conditions[1:]}},
            {"event_condition": {"all": conditions[:-1]}},
            {"effects": (*effects, *effects)},
            {"effects": ({**effects[0], "amount": 5},)},
            {"target_schema": {"count": 1}},
        ):
            with self.subTest(fields=fields), self.assertRaises(ValueError):
                damage_permanent_runtime_dependencies(SimpleNamespace(**{**valid, **fields}))

    def test_schema_v3_compiler_and_descriptor_validation(self):
        from quorune.damage_recipient_model import DAMAGE_PERMANENT_CAPABILITY, DAMAGE_PERMANENT_OBJECT
        template = fixed_dual_damage_template(
            "This creature deals 3 damage to that creature's controller and 3 damage to you.",
            card_name="Bellowing Fiend",
            source_is_permanent=True,
        )
        self.assertIsNotNone(template)
        template_id, effects, target_schema, mechanics = template.compiled()
        self.assertEqual("damage-fixed-damaged-creature-controller-v1", template_id)
        self.assertIsNone(target_schema)
        self.assertEqual(1, len(effects))
        effect = effects[0]
        self.assertEqual("damage_fixed_set", effect["op"])
        self.assertEqual(6, effect["amount"])
        descriptor = effect[FIELD]
        self.assertEqual(3, descriptor["schema_version"])
        self.assertEqual("damaged_creature_controller", descriptor["recipient"])
        self.assertEqual(DAMAGE_PERMANENT_OBJECT, descriptor["damaged_object"])
        caps = fixed_dual_damage_node_capabilities(effects=effects, target_schema=None, mechanic_ids=mechanics)
        self.assertIn(CAPABILITY, caps)
        self.assertIn(DAMAGE_PERMANENT_CAPABILITY, caps)
        self.assertIn("damage.batch.fixed_set", caps)
        self.assertIn("damage.result.player_life", caps)
        self.assertIsNone(fixed_dual_damage_template(
            "This creature deals 3 damage to that creature's controller and 3 damage to you.",
            card_name="Bellowing Fiend",
            source_is_permanent=False,
        ))
        for bad in (
            {"schema_version": 3, "target_amount": 3, "controller_amount": 3, "recipient": "wrong", "damaged_object": DAMAGE_PERMANENT_OBJECT},
            {"schema_version": 3, "target_amount": 3, "controller_amount": 3, "recipient": "damaged_creature_controller", "damaged_object": "$target.0"},
            {"schema_version": 3, "target_amount": 3, "controller_amount": 3, "recipient": "damaged_creature_controller"},
        ):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                FixedTargetControllerDamageSpec.from_dict(bad)
        with self.assertRaises(ValueError):
            FixedTargetControllerDamageSpec(3, 3, target_controller=True, damaged_creature_controller=True)

    def test_schema_v3_binding_handles_opponent_self_collision_and_missing_context(self):
        from quorune.damage_recipient_model import DAMAGE_PERMANENT_CONTEXT
        spec = FixedTargetControllerDamageSpec(3, 3, damaged_creature_controller=True)
        effect = {"op": "damage_fixed_set", "source": "$source", "amount": 6, FIELD: spec.to_dict()}
        opp_card = SimpleNamespace(ref="OPP_CREATURE", logical_object_id="opp@1", zone="battlefield", controller="B")
        own_card = SimpleNamespace(ref="OWN_CREATURE", logical_object_id="own@1", zone="battlefield", controller="A")
        host = SimpleNamespace(
            state=SimpleNamespace(cards={"opp": opp_card, "own": own_card}, players={"A": object(), "B": object()}),
            _effective_card_data=lambda card: {"controller": card.controller},
        )
        # Opponent's creature -> two player recipients (3 to B, 3 to A)
        opp_item = SimpleNamespace(controller="A", targets=[], context={
            DAMAGE_PERMANENT_CONTEXT: {"reference": "OPP_CREATURE", "logical_object_id": "opp@1"},
        })
        bound_opp = bind_fixed_dual_damage(host, effect, opp_item)
        self.assertEqual(
            [("B", None, 3), ("A", None, 3)],
            [(r["ref"], r["logical_object_id"], r["amount"]) for r in bound_opp["recipients"]],
        )
        # Pending continuation retains sealed recipients without targets_revalidated
        self.assertEqual(bound_opp, bind_fixed_dual_damage(host, {**effect, FIELD: bound_opp}, opp_item))
        for damaged in (None, "OPP_CREATURE", "$target.0"):
            with self.subTest(damaged=damaged), self.assertRaisesRegex(ValueError, "version-three descriptor"):
                bind_fixed_dual_damage(
                    host, {**effect, FIELD: {**bound_opp, "damaged_object": damaged}}, opp_item,
                )
        # Own creature -> single combined 6-damage event to A (CR 120.4)
        own_item = SimpleNamespace(controller="A", targets=[], context={
            DAMAGE_PERMANENT_CONTEXT: {"reference": "OWN_CREATURE", "logical_object_id": "own@1"},
        })
        bound_own = bind_fixed_dual_damage(host, effect, own_item)
        self.assertEqual(
            [("A", None, 6)],
            [(r["ref"], r["logical_object_id"], r["amount"]) for r in bound_own["recipients"]],
        )
        # Departed creature uses target_controller LKI fallback
        dead_item = SimpleNamespace(controller="A", targets=[], context={
            DAMAGE_PERMANENT_CONTEXT: {"reference": "DEAD_CREATURE", "logical_object_id": "dead@1"},
            "target_controller": "B",
        })
        bound_dead = bind_fixed_dual_damage(host, effect, dead_item)
        self.assertEqual(
            [("B", None, 3), ("A", None, 3)],
            [(r["ref"], r["logical_object_id"], r["amount"]) for r in bound_dead["recipients"]],
        )
        # Missing damaged creature context fails closed
        with self.assertRaises(ValueError):
            bind_fixed_dual_damage(host, effect, SimpleNamespace(controller="A", targets=[], context={}))
        # Malformed bound recipients rejected
        for rows in (
            [{"ref": "B", "logical_object_id": None, "amount": 6}],
            [{"ref": "B", "logical_object_id": "opp@1", "amount": 3}, {"ref": "A", "logical_object_id": None, "amount": 3}],
            [{"ref": "A", "logical_object_id": None, "amount": 3}, {"ref": "A", "logical_object_id": None, "amount": 3}],
        ):
            with self.subTest(rows=rows), self.assertRaises(ValueError):
                bound_fixed_dual_damage_recipients({**spec.to_dict(), "recipients": rows}, actor="A", amount=6)

class BellowingFiendNativeTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / "bellowing-fiend.sqlite3"
        base = json.loads((ROOT / "tests/fixtures/bound-effect-program-cards.json").read_text(encoding="utf-8"))
        base["cards"] = [row for row in base["cards"] if row["name"] == "Generic Bound Plains"]
        base["rulings"] = []
        basic = Path(cls.temporary.name) / "basic.json"
        basic.write_text(json.dumps(base), encoding="utf-8")
        fiend_doc = Path(cls.temporary.name) / "bellowing-fiend.json"
        support = json.loads((ROOT / "tests/fixtures/grouped-trample-damage-cards.json").read_text(encoding="utf-8"))
        fire, = (card for card in support["cards"] if card.get("name") == "Soul's Fire")
        support["cards"] = [_BELLOWING_FIEND_FIXTURE, fire]
        support["rulings"] = [row for row in support["rulings"] if row["oracle_id"] == fire["oracle_id"]]
        fiend_doc.write_text(json.dumps(support), encoding="utf-8")
        build_fixture_database(
            [basic, ROOT / "tests/fixtures/fixed-target-controller-damage-cards.json", fiend_doc],
            path,
        )
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(
            "Bellowing Fiend deck",
            [DeckEntry("Sliver Hivelord", 1, "commander"), DeckEntry("Generic Bound Plains", 30)],
            ["Sliver Hivelord"],
        )

    def test_bellowing_fiend_compiles_exact_and_resolves_via_engine_with_replay(self):
        record = self.db.lookup("Bellowing Fiend")
        ir = compile_oracle_card(record, capability_registry=self.registry)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        session = self.session(994170)
        fiend = self.add(session.engine, "Bellowing Fiend")
        bear = self.add(session.engine, "Grizzly Bears", seat="B")
        first = self.add(session.engine, "Soul's Fire", zone="hand", ref="fire-at-creature")
        second = self.add(session.engine, "Soul's Fire", zone="hand", ref="fire-at-player")
        for card in (fiend, first, second):
            self.assert_closed(session, card)
        self.prepare(session, mana={"C": 4, "R": 2})
        self.checkpoint(session)
        self.cast_for(session, "A", first, [fiend.ref, bear.ref])
        self.resolve_top(session)
        self.assertEqual("graveyard", session.state.cards[bear.object_id].zone)
        self.assertEqual((40, 40), tuple(session.state.players[s].life for s in "AB"))
        self.assertEqual(1, len(session.state.stack))
        self.assertEqual("triggered_ability", session.state.stack[-1].kind)
        session = self.replay(session, load=True)
        self.assertIsNone(self.resolve(session))
        self.assertEqual(37, session.state.players["B"].life)
        self.assertEqual(37, session.state.players["A"].life)
        # Negative: damage directly to player B does NOT trigger creature-damage ability
        second = session.state.cards[second.object_id]
        self.cast_for(session, "A", second, [fiend.ref, "B"])
        self.assertIsNone(self.resolve(session))
        self.assertEqual([], session.state.stack)
        self.assertEqual(34, session.state.players["B"].life)
        self.assertEqual(37, session.state.players["A"].life)
        self.replay(session, load=True)


_DAMAGE_AND_CARDS = {
    "schema_version": 1,
    "source": "pinned Oracle 0ec26cce4105ca96083453d98cfa50974b149de096aeb276f4844394bfd9a813",
    "cards": [
        {
            "oracle_id": "721aeedc-1de5-40d0-a04c-a2ebc056d06a",
            "name": "Neonate's Rush", "mana_cost": "{2}{R}", "cmc": 3.0, "type_line": "Instant",
            "oracle_text": (
                "This spell costs {1} less to cast if you control a Vampire.\n"
                "Neonate's Rush deals 1 damage to target creature and 1 damage to its controller. Draw a "
                "card."
            ),
            "power": None, "toughness": None, "loyalty": None, "defense": None,
            "layout": "normal", "released_at": "2025-01-24", "faces": [],
            "colors": ["R"], "color_identity": ["R"], "keywords": [], "produced_mana": [],
            "legalities": {
                "alchemy": "not_legal", "brawl": "legal", "commander": "legal",
                "competitivebrawl": "legal", "duel": "legal", "future": "not_legal",
                "gladiator": "legal", "historic": "legal", "legacy": "legal",
                "modern": "legal", "oathbreaker": "legal", "oldschool": "not_legal",
                "pauper": "legal", "paupercommander": "legal", "penny": "not_legal",
                "pioneer": "legal", "predh": "not_legal", "premodern": "not_legal",
                "standard": "not_legal", "standardbrawl": "not_legal", "timeless": "legal",
                "tlr": "legal", "vintage": "legal",
            },
        },
        {
            "oracle_id": "52124954-b0b6-492c-8d03-fe54c220facc",
            "name": "Stress Dream", "mana_cost": "{3}{U}{R}", "cmc": 5.0, "type_line": "Instant",
            "oracle_text": (
                "Stress Dream deals 5 damage to up to one target creature. Look at the top two cards of "
                "your library. Put one of those cards into your hand and the other on the bottom of your "
                "library."
            ),
            "power": None, "toughness": None, "loyalty": None, "defense": None,
            "layout": "normal", "released_at": "2026-04-24", "faces": [],
            "colors": ["R", "U"], "color_identity": ["R", "U"], "keywords": [], "produced_mana": [],
            "legalities": {
                "alchemy": "legal", "brawl": "legal", "commander": "legal",
                "competitivebrawl": "legal", "duel": "legal", "future": "legal",
                "gladiator": "legal", "historic": "legal", "legacy": "legal",
                "modern": "legal", "oathbreaker": "legal", "oldschool": "not_legal",
                "pauper": "not_legal", "paupercommander": "not_legal", "penny": "not_legal",
                "pioneer": "legal", "predh": "not_legal", "premodern": "not_legal",
                "standard": "legal", "standardbrawl": "legal", "timeless": "legal",
                "tlr": "not_legal", "vintage": "legal",
            },
        },
    ],
    "rulings": [
        {
            "oracle_id": "52124954-b0b6-492c-8d03-fe54c220facc",
            "published_at": "2026-03-20", "source": "wotc",
            "comment": (
                "If there is only one card in your library, you put it into your hand."
            ),
        },
        {
            "oracle_id": "52124954-b0b6-492c-8d03-fe54c220facc",
            "published_at": "2026-03-20", "source": "wotc",
            "comment": (
                "You don't have to choose a target for Stress Dream. However, if you do and the target "
                "creature is an illegal target as Stress Dream tries to resolve, it won't resolve and "
                "none of its effects will happen. You won't look at any cards in your library."
            ),
        },
    ],
}


class DamageThenCardTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        folder = Path(cls.temporary.name)
        fixtures = ROOT / "tests/fixtures"
        shared = json.loads((fixtures / "shared-card-records.json").read_bytes())["cards"]
        support = [shared[name] for name in (
            "Plains", "Mountain", "Island", "Flicker of Fate", "Reverberate", "Word of Seizing",
            "Child of Night", "Colossal Dreadmaw",
        )]
        extra = folder / "damage-and-cards.json"
        extra.write_text(json.dumps({
            **_DAMAGE_AND_CARDS, "cards": [*_DAMAGE_AND_CARDS["cards"], *support],
        }), encoding="utf-8")
        path = folder / "damage-and-cards.sqlite3"
        build_fixture_database([fixtures / "bound-effect-program-cards.json", extra], path)
        finish_bound_native_database(cls, path, deck_name="Damage and cards")

    def lands(self, game, seat, symbols):
        basics = {"R": "Mountain", "U": "Island", "W": "Plains"}
        return [self.add(game.engine, basics[symbol], seat=seat, ref=f"land-{seat}-{i}")
                for i, symbol in enumerate(symbols)]

    def test_exact_damage_and_card_components_require_their_original_target_and_result_owners(self):
        from quorune.compiler.fixed_library_selection_templates import fixed_library_selection_effect_template

        options = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        for index, name in enumerate(("Neonate's Rush", "Stress Dream")):
            with self.subTest(name=name):
                game = self.session(994300 + index)
                spell = self.add(game.engine, name, zone="hand")
                card = self.db.by_oracle_id(spell.oracle_id)
                self.assertEqual(_DAMAGE_AND_CARDS["cards"][index]["oracle_id"], card.oracle_id)
                ir = compile_oracle_card(card, **options)
                self.assertEqual("exact", ir.status, ir.material_residuals)
                self.assertFalse(ir.material_residuals)
                damage, acquire = (node for node in ir.faces[0].nodes if node.kind == "spell_ability")
                self.assertEqual(card.oracle_text.splitlines()[-1], damage.text + " " + acquire.text)
                for node in ir.faces[0].nodes:
                    self.assertEqual(node.text, card.oracle_text[node.span.start:node.span.end])
                self.assertIsNone(acquire.target_schema)
                self.assertEqual(["creature"], damage.target_schema["types_any"])
                effect, = damage.effects
                result, = acquire.effects
                if name == "Neonate's Rush":
                    self.assertEqual(1, damage.target_schema["count"])
                    self.assertEqual(FixedTargetControllerDamageSpec(1, 1, target_controller=True),
                                     FixedTargetControllerDamageSpec.from_dict(effect[FIELD]))
                    self.assertEqual(("damage_fixed_set", 2), (effect["op"], effect["amount"]))
                    self.assertEqual({"op": "draw", "player": "$controller", "count": 1, "private": True}, result)
                    equivalent = fixed_dual_damage_template(
                        damage.text.replace("its controller", "that creature's controller"),
                        card_name=name, source_is_permanent=False)
                    self.assertEqual(equivalent.compiled()[1], damage.effects)
                    owner = CAPABILITY
                    malformed = card.oracle_text.replace("its controller", "its owner")
                else:
                    self.assertEqual(1, damage.target_schema["up_to"])
                    self.assertEqual(("damage", "$source", "$target.0", 5),
                                     tuple(effect[key] for key in ("op", "source", "target", "amount")))
                    self.assertEqual(("fixed_library_selection", "$controller", 2, 1, 1, "library_bottom", False, False),
                        tuple(result[key] for key in ("op", "player", "look_count", "minimum", "maximum",
                                                      "remainder_destination", "public_reveal", "selected_reveal")))
                    equivalent = fixed_library_selection_effect_template(
                        acquire.text.replace("one of those cards", "one of them"))
                    self.assertEqual(equivalent.compiled()[1], acquire.effects)
                    owner = "library.select.fixed_controller"
                    malformed = card.oracle_text.replace("the other on the bottom", "both on the bottom")
                self.assert_closed(game, spell)
                status = card_semantic_status(card, game.engine.semantics, db=self.db, **options)
                self.assertEqual("fully_playable", status["status"], status["unresolved"])
                program, = (p for p in game.engine.semantics.programs_for_oracle(spell.oracle_id) if p.event == "resolve")
                self.assertEqual("composed-spell-effect-sequence-v1", program.provenance["template_id"])
                self.assertIn(owner, program.capability_dependencies)
                self.assertIn("target.revalidate_resolution", program.capability_dependencies)
                self.assertTrue(compile_oracle_card(replace(card, oracle_text=malformed), **options).material_residuals)
        for alternate in ("any target", "up to one target creature", "target creature or planeswalker"):
            self.assertIsNone(fixed_dual_damage_template(
                f"Generic Source deals 1 damage to {alternate} and 1 damage to its controller.",
                card_name="Generic Source", source_is_permanent=False))

    def test_rush_charges_only_for_the_casters_vampire_and_uses_the_live_controller_before_drawing(self):
        for index, (discount, reply) in enumerate(((False, None), (True, None), (True, "Word of Seizing"),
                                                   (False, "Flicker of Fate"))):
            with self.subTest(discount=discount, reply=reply):
                game = self.session(994310 + index)
                spell = self.add(game.engine, "Neonate's Rush", zone="hand")
                self.add(game.engine, "Child of Night", seat="A" if discount else "B")
                initial = "A" if discount and not reply else "B"
                target = self.add(game.engine, "Grizzly Bears", seat=initial)
                original = target.logical_object_id
                top = self.add(game.engine, "Generic Bound Growth", zone="library", ref="private-rush-card")
                lands = self.lands(game, "A", "RRR")
                if reply:
                    answer = self.add(game.engine, reply, seat="C", zone="hand")
                    self.lands(game, "C", "RRRRR" if reply == "Word of Seizing" else "WW")
                scenario.prepare_checkpoint(self, game, spell)
                offer = self.action(game, "A", spell)
                for invalid in ([], ["B"], [lands[0].ref]):
                    reject_unchanged(self, game, "pilot:A", {"action_id": offer["id"], "targets": invalid, "pay": "auto"})
                self.cast_for(game, "A", spell, [target.ref])
                self.assertEqual(2 if discount else 3, sum(game.state.cards[c.object_id].tapped for c in lands))
                hand = len(game.state.players["A"].zones["hand"])
                if reply:
                    self.cast_for(game, "C", answer, [target.ref])
                    self.resolve_top(game)
                game = self.replay(game, load=True)
                self.assertIsNone(self.resolve(game))
                fizzled = reply == "Flicker of Fate"
                current = game.state.cards[target.object_id]
                self.assertEqual("C" if reply == "Word of Seizing" else initial, current.controller)
                if fizzled:
                    self.assertNotEqual(original, current.logical_object_id)
                self.assertEqual(0 if fizzled else 1, current.marked_damage)
                for seat in "ABCD":
                    self.assertEqual(39 if not fizzled and seat == current.controller else 40, game.state.players[seat].life)
                self.assertEqual(hand + int(not fizzled), len(game.state.players["A"].zones["hand"]))
                self.assertEqual("library" if fizzled else "hand", game.state.cards[top.object_id].zone)
                for seat in "BCD":
                    packet = packet_without_decision_capability(game.packet("pilot:" + seat, full=True))
                    self.assertNotIn(top.ref, json.dumps(packet))
                self.replay(game, load=True)

    def private_pair(self, game, seat):
        return [self.add(game.engine, name, seat=seat, zone="library", ref=f"secret-{seat}-{i}")
                for i, name in enumerate(("Generic Bound Growth", "Generic Bound Body"))]

    def choose_one(self, game, seat, cards):
        self.assertEqual(("semantic.choice", ["pilot:" + seat]),
                         (game.state.pending_decision.kind, game.pending_principals()))
        chooser = "pilot:" + seat
        refs = [row["id"] for row in game.packet(chooser, full=True)["decision"]["ctx"]["objects"]]
        self.assertCountEqual([card.ref for card in cards], refs)
        for observer in "ABCD":
            if observer != seat:
                packet = packet_without_decision_capability(game.packet("pilot:" + observer, full=True))
                for ref in refs:
                    self.assertNotIn(ref, json.dumps(packet))
        selected, bottom = cards
        command = {"action_id": "choose", "cards": {"hand": [selected.ref], "bottom": [bottom.ref]}}
        reject_unchanged(self, game, "pilot:D", command)
        reject_unchanged(self, game, chooser, {
            "action_id": "choose", "cards": {"hand": [selected.ref], "bottom": [selected.ref]},
        })
        game = self.replay(game, load=True)
        scenario.accepted_action(self, game.act, chooser, command)
        self.assertIn(selected.object_id, game.state.players[seat].zones["hand"])
        self.assertEqual(bottom.object_id, game.state.players[seat].zones["library"][0])
        return game

    def test_stress_dream_zero_targets_still_looks_but_losing_the_only_target_stops_everything(self):
        for index, mode in enumerate(("none", "creature", "blink")):
            with self.subTest(mode=mode):
                game = self.session(994320 + index)
                spell = self.add(game.engine, "Stress Dream", zone="hand")
                target = self.add(game.engine, "Colossal Dreadmaw", seat="B")
                second = self.add(game.engine, "Grizzly Bears")
                cards = self.private_pair(game, "A")
                self.lands(game, "A", "RRRUU")
                if mode == "blink":
                    answer = self.add(game.engine, "Flicker of Fate", seat="B", zone="hand")
                    self.lands(game, "B", "WW")
                scenario.prepare_checkpoint(self, game, spell)
                offer = self.action(game, "A", spell)
                for invalid in (["C"], [target.ref, second.ref]):
                    reject_unchanged(self, game, "pilot:A", {"action_id": offer["id"], "pay": "auto", "targets": invalid})
                targets = [] if mode == "none" else [target.ref]
                self.cast_for(game, "A", spell, targets)
                self.assertEqual(targets, game.state.stack[-1].targets)
                hand = list(game.state.players["A"].zones["hand"])
                library = list(game.state.players["A"].zones["library"])
                if mode == "blink":
                    original = target.logical_object_id
                    self.cast_for(game, "B", answer, [target.ref])
                    self.resolve_top(game)
                    self.assertNotEqual(original, game.state.cards[target.object_id].logical_object_id)
                pending = self.resolve(game)
                self.assertEqual(5 if mode == "creature" else 0, game.state.cards[target.object_id].marked_damage)
                if mode == "blink":
                    self.assertIsNone(pending)
                    self.assertEqual(hand, game.state.players["A"].zones["hand"])
                    self.assertEqual(library, game.state.players["A"].zones["library"])
                else:
                    self.assertEqual("semantic.choice", pending.kind)
                    game = self.choose_one(game, "A", cards)
                    self.assertIsNone(self.resolve(game))
                    self.assertEqual(len(hand) + 1, len(game.state.players["A"].zones["hand"]))
                self.assertEqual("graveyard", game.state.cards[spell.object_id].zone)
                self.replay(game, load=True)

    def test_stress_dream_moves_the_only_available_card_to_hand(self):
        game = self.session(994330)
        spell = self.add(game.engine, "Stress Dream", zone="hand")
        for oid in tuple(game.state.players["A"].zones["library"]):
            game.engine.move_card(oid, "outside", log=False)
        only = self.add(game.engine, "Generic Bound Growth", zone="library", ref="only-available")
        self.lands(game, "A", "RRRUU")
        scenario.prepare_checkpoint(self, game, spell)
        self.cast_for(game, "A", spell)
        pending = self.resolve(game)
        if pending is not None:
            self.assertEqual(("semantic.choice", ["A"]), (pending.kind, pending.actors))
            scenario.accepted_action(self, game.act, "pilot:A",
                {"action_id": "choose", "cards": {"hand": [only.ref], "bottom": []}})
            self.assertIsNone(self.resolve(game))
        self.assertIn(only.object_id, game.state.players["A"].zones["hand"])
        self.assertEqual([], game.state.players["A"].zones["library"])
        self.assertTrue(game.state.players["A"].in_game)
        self.replay(game, load=True)

    def test_retargeted_copy_and_original_each_finish_their_own_private_partition(self):
        game = self.session(994331)
        spell = self.add(game.engine, "Stress Dream", zone="hand")
        copy = self.add(game.engine, "Reverberate", seat="B", zone="hand")
        first = self.add(game.engine, "Colossal Dreadmaw", seat="C", ref="original-target")
        other = self.add(game.engine, "Colossal Dreadmaw", seat="D", ref="copy-target")
        cards = {seat: self.private_pair(game, seat) for seat in "AB"}
        self.lands(game, "A", "RRRUU")
        self.lands(game, "B", "RR")
        scenario.prepare_checkpoint(self, game, spell, copy)
        self.cast_for(game, "A", spell, [first.ref])
        self.cast_for(game, "B", copy, [game.state.stack[-1].ref])
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        command = {"action_id": "choose", "targets": [other.ref]}
        reject_unchanged(self, game, "pilot:A", command)
        scenario.accepted_action(self, game.act, "pilot:B", command)
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        self.assertEqual([0, 5], [game.state.cards[c.object_id].marked_damage for c in (first, other)])
        game = self.choose_one(game, "B", cards["B"])
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        self.assertEqual([5, 5], [game.state.cards[c.object_id].marked_damage for c in (first, other)])
        game = self.choose_one(game, "A", cards["A"])
        self.assertIsNone(self.resolve(game))
        self.replay(game, load=True)
