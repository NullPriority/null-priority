"""CR 601.2h/602.2b: automatic mana never omits its source-counter cost."""
import scenario_protocol_fixture as scenario
from quorune.rules.capabilities import read_capability_registry_document
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from common import ROOT,packet_without_decision_capability
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition,DeckEntry
from quorune.errors import GameRuleError
from quorune.mana_mode_effects import compile_mana_mode_effects,RemoveManaSourceCounters
from quorune.mana_source_counter_payment_model import (
    MANA_SOURCE_COUNTER_PAYMENT_VERSION_FIELD as FIELD,mana_source_counter_payment_fields,
    read_mana_source_counter_payment_version,
    MANA_COST_ORDER_VERSION_FIELD as ORDER_FIELD,mana_cost_order_fields,read_mana_cost_order_version,
)
from quorune.model import GameState
from quorune.record import authoritative_state_hash
from quorune.record_state_provenance import format_state_versions,validate_state_versions
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database
import test_fixed_mana_abilities as mana_actions
import quorune.mana_mode_effects as mode_effects
import quorune.rules.activation.commit as activation_commit
from native_database_fixture import native_database_teardown


class ManaSourceCounterModelTests(unittest.TestCase):
    def test_version_and_counter_cost_codecs_reject_malformed_or_ambiguous_data(self):
        self.assertEqual({},mana_source_counter_payment_fields(None))
        self.assertEqual(1,read_mana_source_counter_payment_version({FIELD:1}))
        self.assertIsNone(read_mana_source_counter_payment_version({}))
        self.assertEqual({},mana_cost_order_fields(None))
        self.assertIsNone(read_mana_cost_order_version({}))
        self.assertEqual(1,read_mana_cost_order_version({ORDER_FIELD:1}))
        for value in (0,2,True,None,'1'):
            with self.subTest(value=value),self.assertRaises(ValueError):read_mana_source_counter_payment_version({FIELD:value})
            with self.subTest(cost_order=value),self.assertRaises(ValueError):read_mana_cost_order_version({ORDER_FIELD:value})
        cost={'schema_version':1,'counter_name':'charge','amount':1}
        effect,=compile_mana_mode_effects([{'op':'remove_source_counters','cost':cost}])
        self.assertIsInstance(effect,RemoveManaSourceCounters);self.assertEqual(1,effect.cost.amount)
        for changed in ({**cost,'amount':True},{**cost,'amount':0},{**cost,'extra':1},
                {'schema_version':2,'counter_name':None,'amount':1}):
            with self.subTest(cost=changed),self.assertRaises(GameRuleError):
                compile_mana_mode_effects([{'op':'remove_source_counters','cost':changed}])


class ManaSourceCounterPaymentTests(unittest.TestCase):
    register_fixture_cards_on_add=True
    session=mana_actions.FixedManaResultRuntimeTests.session
    add=mana_actions.FixedManaResultRuntimeTests.add
    ready=mana_actions.FixedManaResultRuntimeTests.ready
    checkpoint=mana_actions.FixedManaResultRuntimeTests.checkpoint
    replay=mana_actions.FixedManaResultRuntimeTests.replay

    @classmethod
    def setUpClass(cls):
        cls.temporary=tempfile.TemporaryDirectory();path=Path(cls.temporary.name)/'source-counter-mana.sqlite3'
        base=json.loads((ROOT/'tests/fixtures/bound-effect-program-cards.json').read_text(encoding='utf-8'))
        base['cards']=[row for row in base['cards'] if row['name']=='Generic Bound Plains'];base['rulings']=[]
        basic=Path(cls.temporary.name)/'basic.json';basic.write_text(json.dumps(base),encoding='utf-8')
        build_fixture_database([basic,ROOT/'tests/fixtures/mana-source-counter-payment-cards.json',
                                ROOT/'tests/fixtures/precons-finish-cards.json'],path)
        cls.db=CardDatabase(path);cls.registry=load_default_capability_registry()
        cls.deck=DeckDefinition('Mana source counter costs',[DeckEntry('Sliver Hivelord',1,'commander'),
            DeckEntry('Generic Bound Plains',30)],['Sliver Hivelord'])

    tearDownClass = native_database_teardown()

    def scene(self,count,*,vivid=False,legacy=False):
        s=self.session(831100+count+10*vivid+100*legacy)
        if vivid:land=self.add(s.engine,'Vivid Creek')
        else:land=self.add(s.engine,'Tendo Ice Bridge')
        land.counters['charge']=count;land.tapped=False
        body=self.add(s.engine,'Grizzly Bears');spell=self.add(s.engine,'Giant Growth',zone='hand')
        private=self.add(s.engine,'Counterspell',seat='C',zone='hand',ref='counter-mana-private-hand')
        s.state.config.semantic_policy='trusted_only'
        if legacy:
            s.state.mana_source_counter_payment_version=None;s.state.mana_cost_order_version=None
        self.ready(s,land);self.checkpoint(s)
        return s,land,body,spell,private

    storage_lands = (("Molten Slagheap", "BR"), ("Dreadship Reef", "UB"),
                     ("Saltcrusted Steppe", "GW"), ("Fungal Reaches", "RG"))

    def storage_scene(self, name):
        s = self.session(834100)
        land = self.add(s.engine, name)
        land.counters.update(storage=3, charge=1)
        private = self.add(s.engine, "Counterspell", seat="C", zone="hand", ref="storage-private")
        body = self.add(s.engine, "Grizzly Bears")
        spell = self.add(s.engine, "Giant Growth", zone="hand")
        s.state.config.semantic_policy = "trusted_only"
        self.ready(s, land)
        land.tapped = True
        s.state.players["A"].mana_pool["C"] = 1
        self.checkpoint(s)
        ability = next(a for a in s.engine._activated_abilities(land) if a.source_counter_removal_cost)
        decision = s.packet("pilot:A", full=True)["decision"]
        offer, = (r for r in decision["ctx"]["legal"]["actions"]
                  if r.get("source") == land.ref and r.get("ability") == ability.ability_id)
        action = offer["id"]
        self.assertEqual(3, offer["choice_schema"]["x"]["maximum"])
        fields = next(r["form"]["fields"] for r in decision["legal_actions"] if r["id"] == action)
        output = next(field for field in fields if field["name"] == "mana_output")
        self.assertEqual("x", output["count_parameter"])
        self.assertEqual(list(dict(self.storage_lands)[name]), output["allowed_colors"])
        self.assertNotIn("total", output)
        return s, land, action, private, body, spell

    def test_storage_two_color_explicit_and_automatic(self):
        for name, (a, b) in self.storage_lands:
            with self.subTest(name=name):
                s, land, action, private, _, _ = self.storage_scene(name)
                command = {"action_id": action, "pay": "auto", "x": 3, "mana_output": {a: 2, b: 1}}
                accepted = scenario.accepted_action(self, s.act, "pilot:A", command)
                self.assertEqual({"charge": 1}, s.state.cards[land.object_id].counters)
                self.assertEqual({a: 2, b: 1}, {k: n for k, n in s.state.players["A"].mana_pool.items() if n})
                self.finish(s, private)
        s, land, _, private, body, spell = self.storage_scene("Fungal Reaches")
        result = s.act("pilot:A", {"action_id": "cast:" + spell.ref, "targets": [body.ref], "pay": "auto"})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual(2, s.state.cards[land.object_id].counters["storage"])
        self.assertEqual(0, s.state.players["A"].mana_pool.get("C", 0))
        self.finish(s, private)

    def test_storage_wrong_amount_color_and_rollback(self):
        for name, (a, b) in self.storage_lands:
            s, _, action, private, _, _ = self.storage_scene(name)
            before = authoritative_state_hash(s.state)
            for actor, x, output in (("D", 1, {a: 1}), ("A", 4, {b: 4}), ("A", 2, {a: 1}),
                                     ("A", 1, {"C": 1}), ("A", 1, {a: True})):
                with self.subTest(name=name, actor=actor, x=x, output=output):
                    result = s.act("pilot:" + actor, {"action_id": action, "x": x, "mana_output": output, "pay": "auto"})
                    self.assertFalse(result.ok)
                    self.assertEqual(before, authoritative_state_hash(s.state))
            self.finish(s, private)

    def test_storage_repeat_and_frontier(self):
        from quorune.rules.storage_mana import payable_modes

        for name, (a, b) in self.storage_lands:
            s, land, action, private, _, _ = self.storage_scene(name)
            self.assertEqual(6, len(payable_modes(s.engine, "A", land)))
            for color, remaining in ((a, 2), (b, 1)):
                rows = s.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
                action = next(row["id"] for row in rows if row.get("source") == land.ref
                              and "mana_output" in (row.get("choice_schema") or {}))
                accepted = s.act("pilot:A", {"action_id": action, "pay": "auto", "x": 1,
                                             "mana_output": {color: 1}})
                self.assertTrue(accepted.ok, accepted.summary)
                self.assertEqual(remaining, s.state.cards[land.object_id].counters["storage"])
                self.assertEqual(1, s.state.players["A"].mana_pool[color])
            self.finish(s, private)

    def test_storage_replay(self):
        s, land, action, private, _, _ = self.storage_scene("Molten Slagheap")
        result = s.act("pilot:A", {"action_id": action, "pay": "auto", "x": 0, "mana_output": {}})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual(3, s.state.cards[land.object_id].counters["storage"])
        self.assertFalse(any(s.state.players["A"].mana_pool.values()))
        self.finish(s, private)

    def test_native_storage_split_parity(self):
        from quorune.rules.storage_mana import split

        for _, pair in self.storage_lands:
            for x in (0, 1, 3, 1000000):
                expected = {pair[0]: x // 2, pair[1]: x - x // 2}
                self.assertEqual({**dict.fromkeys("WUBRGC", 0), **expected}, split(pair, x, expected))
                with self.assertRaises(GameRuleError):
                    split(pair, x + 1, expected)

    def test_storage_withdrawal(self):
        from quorune.oracle_ir import compile_oracle_card
        from quorune.rules.capabilities import CapabilityRegistry
        from quorune.rules.storage_mana import CAPABILITY

        data = read_capability_registry_document(ROOT/"quorune/rules/capability-registry.json")
        next(row for row in data["capabilities"] if row["id"] == CAPABILITY).update(
            status="blocked", blockers=["withdraw storage split"])
        registry = CapabilityRegistry(data)
        for name, _ in self.storage_lands:
            record = self.db.lookup(name, fuzzy=False)
            self.assertEqual("exact", compile_oracle_card(record, capability_registry=self.registry).status)
            self.assertNotEqual("exact", compile_oracle_card(record, capability_registry=registry).status)

    def test_storage_mutation(self):
        with patch("_quorune_rules_native.storage_split", side_effect=lambda pair, x, amounts: amounts):
            with self.assertRaises(AssertionError):
                self.test_native_storage_split_parity()

    def finish(self,s,private):
        for seat in 'ABCD':
            text=json.dumps(packet_without_decision_capability(s.packet('pilot:'+seat,full=True)))
            if seat=='C':self.assertIn(private.ref,text)
            else:self.assertNotIn(private.ref,text)
        self.replay(s,load=True)

    def test_original_automatic_colored_payment_removes_one_named_counter_and_replays(self):
        for vivid in (False,True):
            with self.subTest(vivid=vivid):
                s,land,body,spell,private=self.scene(2,vivid=vivid)
                command={'action_id':'cast:'+spell.ref,'targets':[body.ref],'pay':'auto'}
                before=authoritative_state_hash(s.state);self.assertFalse(s.act('pilot:D',command).ok)
                self.assertEqual(before,authoritative_state_hash(s.state))
                accepted=s.act('pilot:A',command);self.assertTrue(accepted.ok,accepted.summary)
                self.assertEqual(1,s.state.cards[land.object_id].counters.get('charge',0))
                self.assertTrue(s.state.cards[land.object_id].tapped);self.assertEqual(1,len(s.state.stack))
                self.assertEqual('stack',s.state.cards[spell.object_id].zone)
                self.assertEqual(0,sum(s.state.players['A'].mana_pool.values()));self.finish(s,private)

    def test_zero_counter_source_cannot_offer_or_accept_a_colored_auto_cast(self):
        for vivid in (False,True):
            with self.subTest(vivid=vivid):
                s,land,body,spell,private=self.scene(0,vivid=vivid)
                rows=s.packet('pilot:A',full=True)['decision']['ctx']['legal']['actions']
                self.assertFalse(any(row['id']=='cast:'+spell.ref for row in rows))
                before=authoritative_state_hash(s.state)
                rejected=s.act('pilot:A',{'action_id':'cast:'+spell.ref,'targets':[body.ref],'pay':'auto'})
                self.assertFalse(rejected.ok);self.assertEqual(before,authoritative_state_hash(s.state))
                self.assertFalse(s.state.cards[land.object_id].tapped);self.finish(s,private)

    def test_explicit_activation_pays_once_and_zero_cost_mode_still_works(self):
        s,land,body,spell,private=self.scene(1)
        named=next(ability.ability_id for ability in s.engine._activated_abilities(land) if ability.source_counter_removal_cost is not None)
        rows=s.packet('pilot:A',full=True)['decision']['ctx']['legal']['actions']
        colored=next(row for row in rows if row.get('source')==land.ref and row.get('ability')==named)
        accepted = scenario.accepted_action(self, s.act, 'pilot:A',{'action_id':colored['id'],'mana_output':{'G':1}})
        self.assertEqual(0,s.state.cards[land.object_id].counters.get('charge',0))
        self.assertEqual(1,s.state.players['A'].mana_pool['G'])
        self.assertFalse(any(row['id']=='undo_mana' for row in s.packet('pilot:A',full=True)['decision']['ctx']['legal']['actions']))
        self.finish(s,private)
        s,land,body,spell,private=self.scene(0)
        free_id=next(ability.ability_id for ability in s.engine._activated_abilities(land)
            if ability.mana_ability and ability.source_counter_removal_cost is None)
        free=next(row for row in s.packet('pilot:A',full=True)['decision']['ctx']['legal']['actions']
            if row.get('source')==land.ref and row.get('ability')==free_id)
        accepted=s.act('pilot:A',{'action_id':free['id']});self.assertTrue(accepted.ok,accepted.summary)
        self.assertEqual(1,s.state.players['A'].mana_pool['C']);self.finish(s,private)

    def test_state_and_manifest_versions_are_strict_and_historical_absence_replays(self):
        s,land,body,spell,private=self.scene(1)
        data=s.state.to_dict();self.assertEqual(1,data[FIELD]);self.assertEqual(1,GameState.from_dict(data).mana_source_counter_payment_version)
        self.assertEqual(1,data[ORDER_FIELD]);self.assertEqual(1,GameState.from_dict(data).mana_cost_order_version)
        declared=format_state_versions(s.state);validate_state_versions({'format':declared},s.state)
        for value in (None,0,2,True):
            bad=dict(data);bad[FIELD]=value
            with self.assertRaises(ValueError):GameState.from_dict(bad)
            bad=dict(data);bad[ORDER_FIELD]=value
            with self.assertRaises(ValueError):GameState.from_dict(bad)
        bad=dict(declared);bad.pop(FIELD)
        with self.assertRaises(ValueError):validate_state_versions({'format':bad},s.state)
        bad=dict(declared);bad.pop(ORDER_FIELD)
        with self.assertRaises(ValueError):validate_state_versions({'format':bad},s.state)
        s,land,body,spell,private=self.scene(1,legacy=True)
        data=s.state.to_dict();self.assertNotIn(FIELD,data);self.assertIsNone(GameState.from_dict(data).mana_source_counter_payment_version)
        self.assertNotIn(ORDER_FIELD,data);self.assertIsNone(GameState.from_dict(data).mana_cost_order_version)
        self.assertNotIn(FIELD,format_state_versions(s.state))
        accepted=s.act('pilot:A',{'action_id':'cast:'+spell.ref,'targets':[body.ref],'pay':'auto'})
        self.assertTrue(accepted.ok,accepted.summary);self.assertEqual(1,s.state.cards[land.object_id].counters['charge'])
        self.finish(s,private)

    def life_scene(self,name,legacy):
        s=self.session(832000+int(legacy)+10*(name=='Shivan Reef'))
        land=self.add(s.engine,name);body=self.add(s.engine,'Grizzly Bears')
        spell=self.add(s.engine,'Unsummon',zone='hand')
        private=self.add(s.engine,'Counterspell',seat='C',zone='hand',ref='mana-cost-order-private-hand')
        if legacy:s.state.mana_cost_order_version=None
        s.state.config.semantic_policy='trusted_only';self.ready(s,land);self.checkpoint(s)
        return s,land,body,spell,private

    def test_automatic_life_cost_precedes_mana_but_damage_result_follows_it_and_legacy_order_replays(self):
        for name,legacy in (('Mana Confluence',False),('Mana Confluence',True),('Shivan Reef',False)):
            with self.subTest(name=name,legacy=legacy):
                s,land,body,spell,private=self.life_scene(name,legacy);observed=[]
                pay=mode_effects.pay_life_cost;damage=mode_effects.resolve_damage_batch
                def observe_pay(host, seat, amount, *, source_ref=None, recorded_by_caller=False):
                    observed.append(('cost',host.state.players[seat].mana_pool['U']))
                    return pay(host, seat, amount, source_ref=source_ref, recorded_by_caller=recorded_by_caller)
                def observe_damage(host,*args,**kwargs):
                    observed.append(('result',host.state.players['A'].mana_pool['U']))
                    return damage(host,*args,**kwargs)
                command={'action_id':'cast:'+spell.ref,'targets':[body.ref],'pay':'auto'}
                before=authoritative_state_hash(s.state);self.assertFalse(s.act('pilot:D',command).ok)
                self.assertEqual(before,authoritative_state_hash(s.state))
                with patch.object(mode_effects,'pay_life_cost',side_effect=observe_pay),patch.object(mode_effects,'resolve_damage_batch',side_effect=observe_damage):
                    accepted=s.act('pilot:A',command)
                self.assertTrue(accepted.ok,accepted.summary)
                expected=[('result',1)] if name=='Shivan Reef' else [('cost',int(legacy))]
                self.assertEqual(expected,observed);self.assertEqual(39,s.state.players['A'].life)
                self.assertEqual(0,sum(s.state.players['A'].mana_pool.values()));self.assertTrue(s.state.cards[land.object_id].tapped)
                self.finish(s,private)

    def test_explicit_life_cost_already_precedes_mana_and_invalid_output_rolls_back(self):
        for legacy in (False,True):
            with self.subTest(legacy=legacy):
                s,land,body,spell,private=self.life_scene('Mana Confluence',legacy)
                row=next(row for row in s.packet('pilot:A',full=True)['decision']['ctx']['legal']['actions']
                    if row.get('source')==land.ref and row.get('action')=='activate')
                before=authoritative_state_hash(s.state)
                rejected=s.act('pilot:A',{'action_id':row['id'],'mana_output':{'C':1}})
                self.assertFalse(rejected.ok);self.assertEqual(before,authoritative_state_hash(s.state))
                observed=[];pay=activation_commit.pay_life_cost
                def observe_pay(host, seat, amount, *, source_ref=None, recorded_by_caller=False):
                    observed.append(host.state.players[seat].mana_pool['U'])
                    return pay(host, seat, amount, source_ref=source_ref, recorded_by_caller=recorded_by_caller)
                with patch.object(activation_commit,'pay_life_cost',side_effect=observe_pay):
                    accepted=s.act('pilot:A',{'action_id':row['id'],'mana_output':{'U':1}})
                self.assertTrue(accepted.ok,accepted.summary);self.assertEqual([0],observed)
                self.assertEqual(39,s.state.players['A'].life);self.assertEqual(1,s.state.players['A'].mana_pool['U'])
                self.finish(s,private)
