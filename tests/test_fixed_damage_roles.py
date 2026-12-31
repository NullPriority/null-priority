"""CR115.3/120.4/608.2b: printed shares resolve as one damage instruction."""
import json,tempfile,unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

from common import ROOT
import test_recipient_control as recipients
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition,DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.card_programs.adapters import _compile_best_available_card_program_from_ir
from quorune.card_programs.binding import bind_card_program_runtime,bind_semantic_program_runtime
from quorune.rules.capabilities import load_default_capability_registry
from quorune.semantics import SemanticRegistry
from quorune.fixed_damage_role_model import FixedDamageRoleSpec,fixed_damage_role_spec,FIXED_DAMAGE_ROLE_CAPABILITY as CAPABILITY
from quorune.compiler.fixed_damage_roles import fixed_damage_role_template
from quorune.rules.fixed_damage_roles import fixed_damage_role_node_capabilities
from scripts.compact_ci_dependencies import read_card_fixture
from scripts.build_test_database import build_fixture_database,compact_ci_fixture_paths
from native_database_fixture import native_database_teardown

NAMES=('Arc Trail','Boulder Dash','Lunge','Hungry Flames','Punish the Enemy','Shower of Sparks','Cone of Flame',
    'Cunning Strike','Explosive Welcome','Trick Shot','Conduct Electricity','Drakuseth, Maw of Flames',
    'Furious Reprisal', 'Pinnacle of Rage', 'Jagged Lightning', 'Storm of Steel', 'Swelter')
BOUNDED = ("Dual Shot", "Volcanic Salvo", "Fire Shrine Keeper", "Myojin of Roaring Blades",
           "Chandra, the Firebrand", "Smoldering Werewolf // Erupting Dreadwolf")


class FixedDamageRoleCompilerTests(unittest.TestCase):
    def compile(self,text):return fixed_damage_role_template(text,card_name='Witness',source_is_permanent=False)

    def test_roles_preserve_amounts_cardinality_distinctness_and_canonical_scalar_legality(self):
        r=self.compile('Witness deals 1 damage to any target, 2 damage to another target, and 3 damage to a third target.')
        effect,=r[1];spec=fixed_damage_role_spec(effect)
        self.assertEqual((1,2,3),spec.amounts);self.assertEqual(6,spec.total)
        self.assertEqual(['damage_role_0','damage_role_1'],r[2]['groups'][2]['different_from_groups'])
        self.assertIn(CAPABILITY,fixed_damage_role_node_capabilities(effects=r[1],target_schema=r[2],mechanic_ids=r[3]))
        optional=self.compile('Witness deals 4 damage to any target and 3 damage to each of up to two other targets.')
        spec=fixed_damage_role_spec(optional[1][0]);self.assertEqual((10,(1,0),(1,2)),(spec.total,spec.minimums,spec.maximums))
        self.assertEqual(spec,FixedDamageRoleSpec.from_dict(spec.to_dict()))
        for altered in ({'schema_version':True},{'amounts':[1,False]},{'amounts':[1]},
                {'maximums':[1,3]},{'minimums':[0,0]},{'extra':1}):
            with self.assertRaises((ValueError,TypeError)):FixedDamageRoleSpec.from_dict({**spec.to_dict(),**altered})
        for altered in ({'amount':True},{'amount':11},{'source':'$target.0'},{'extra':1}):
            with self.assertRaises(ValueError):fixed_damage_role_spec({**optional[1][0],**altered})
        bad={'groups':[dict(g) for g in optional[2]['groups']]};bad['groups'][1]['max']=3
        self.assertFalse(fixed_damage_role_node_capabilities(effects=optional[1],target_schema=bad,mechanic_ids=optional[3]))

    def test_equal_damage_pairs_require_distinct_recipients_and_preserve_the_printed_minimum(self):
        for count, low in (("two", 1), ("one or two", 0)):
            result = self.compile(f"Witness deals 2 damage to each of {count} targets.")
            spec = fixed_damage_role_spec(result[1][0])
            self.assertEqual(((2, 2), (1, low), (1, 1)), (spec.amounts, spec.minimums, spec.maximums))
            self.assertEqual(["damage_role_0"], result[2]["groups"][1]["different_from_groups"])
        for text in ("Witness deals 2 damage to each of up to X targets.",
                     "Witness deals 2 damage divided as you choose among two targets.",
                     "Witness deals 2 damage to each of two target creatures. Draw a card.",
                     "Another Source deals 2 damage to each of two targets."):
            self.assertIsNone(self.compile(text), text)

    def test_optional_set_has_one_printed_amount_and_a_versioned_bound(self):
        for word, maximum in (("two", 2), ("three", 3), ("six", 6)):
            result = self.compile(f"Witness deals 1 damage to each of up to {word} target creatures.")
            spec = fixed_damage_role_spec(result[1][0])
            self.assertEqual(((1,), (0,), (maximum,)), (spec.amounts, spec.minimums, spec.maximums))
            for patch in ({"schema_version": 1}, {"minimums": [1]}, {"maximums": [7]}, {"maximums": [True]}):
                with self.assertRaises(ValueError):
                    FixedDamageRoleSpec.from_dict({**spec.to_dict(), **patch})
        self.assertIsNone(self.compile("Witness deals 1 damage divided among up to two targets."))

    def test_unrepresented_amounts_choosers_recipients_ordinals_and_tails_stay_residual(self):
        for text in ('Witness deals X damage to any target and 1 damage to any other target.',
                "Witness deals 1 damage to any target and 1 damage to any target of an opponent's choice.",
                'Witness deals 1 damage to any target and 3 damage to itself.',
                'Witness deals 1 damage to any target and 2 damage to a third target.',
                'Witness deals 1 damage to any target and 2 damage to each of up to three other targets.',
                'Witness deals 1 damage to any target and 2 damage to any other target. Draw a card.'):
            self.assertIsNone(self.compile(text),text)


class FixedDamageRoleNativeTests(InheritedNativeFixture,unittest.TestCase):
    reject=recipients.RecipientControlNativeTests.reject
    finish=recipients.RecipientControlNativeTests.finish

    @classmethod
    def setUpClass(cls):
        names={*NAMES,*BOUNDED,'Sliver Hivelord','Generic Bound Plains','Counterspell','Darksteel Myr','Grizzly Bears',
            'Unsummon','Island','Fervor','Zulaport Cutthroat','Llanowar Elves','Cackling Counterpart',
            'Furnace of Rath','Dictate of the Twin Gods','Reverberate'}
        docs=[read_card_fixture(p) for p in (*compact_ci_fixture_paths(root=ROOT),ROOT/'tests/fixtures/bound-effect-program-cards.json',
            ROOT/'tests/fixtures/spell-paired-damage.json',ROOT/'tests/fixtures/bounded-print-damage.json')]
        cards={r['name']:r for d in docs for r in d['cards'] if r['name'] in names};assert set(cards)==names,names-set(cards)
        ids={r['oracle_id'] for r in cards.values()};rulings={tuple(sorted(r.items())):r for d in docs for r in d.get('rulings',[]) if r['oracle_id'] in ids}
        cls.temporary=tempfile.TemporaryDirectory();folder=Path(cls.temporary.name)
        doc=json.loads((ROOT/'tests/fixtures/recipient-control-cards.json').read_text(encoding='utf-8'));doc.update(cards=list(cards.values()),rulings=list(rulings.values()))
        fixture=folder/'roles.json';fixture.write_text(json.dumps(doc),encoding='utf-8');path=folder/'roles.sqlite3';build_fixture_database([fixture],path)
        cls.db=CardDatabase(path);cls.registry=load_default_capability_registry()
        cls.deck=DeckDefinition('Fixed damage roles',[DeckEntry('Sliver Hivelord',1,'commander'),DeckEntry('Generic Bound Plains',30)],['Sliver Hivelord'])

    tearDownClass = native_database_teardown()

    def scene(self,name,before=None,*,zone='hand'):
        s=self.session(2021037+len(name));source=self.add(s.engine,name,zone=zone)
        private=self.add(s.engine,'Counterspell',seat='C',zone='hand');self.add(s.engine,'Fervor')
        extra=before(s,source) if before else {}
        self.assert_closed(s,source);s.state.config.semantic_policy='trusted_only'
        self.prepare(s,mana={'C':40,**{c:10 for c in 'WUBRG'}});self.checkpoint(s)
        return s,source,private,extra

    def cast_roles(self,s,source,refs):
        row=self.action(s,'A',source);command={'action_id':row['id'],'targets':refs,'pay':'auto'}
        self.reject(s,'B',command);result=s.act('pilot:A',command);self.assertTrue(result.ok,result.summary)

    def test_originals_bind_normally_and_payload_authority_survives_removed_labels(self):
        for name in NAMES:
            with self.subTest(name=name):
                c=self.db.lookup(name,fuzzy=False);ir=compile_oracle_card(c,capability_registry=self.registry,capability_profile='commander_review')
                self.assertEqual('exact',ir.status,ir.material_residuals)
                p=_compile_best_available_card_program_from_ir(self.db,c,ir,semantic_registry=SemanticRegistry(),capability_registry=self.registry,capability_profile='commander_review')
                b=bind_card_program_runtime(p,capability_registry=self.registry,profile='commander_review')
                self.assertTrue(b['strict_capability_ready'],(name,b['blockers']));self.assertEqual('capability_closed',b['trust_basis'])
        s,source,private,extra=self.scene('Arc Trail')
        p,=[p for p in s.engine.semantics.programs_for_oracle(source.oracle_id) if p.effects]
        p=replace(p,coverage=[]);self.assertTrue(bind_semantic_program_runtime(p,capability_registry=self.registry,profile='commander_review')['strict'])
        deps=tuple(c for c in p.capability_dependencies if c!=CAPABILITY)
        p=replace(p,capability_dependencies=deps,capability_closure=self.registry.closure(deps,profile='commander_review').to_dict())
        b=bind_semantic_program_runtime(p,capability_registry=self.registry,profile='commander_review')
        self.assertFalse(b['strict']);self.assertIn('capability:undeclared_runtime_dependency:'+CAPABILITY,b['blockers'])

    def test_actual_equal_damage_pairs_use_distinct_legal_recipients(self):
        # CR 115.3 and the pinned Furious Reprisal, Swelter and Pinnacle rulings.
        def before(s, source):
            return {"first": self.add(s.engine, "Darksteel Myr", seat="B"),
                    "second": self.add(s.engine, "Darksteel Myr", seat="C", ref="second-durable-myr")}

        for name, amount, creatures in (("Furious Reprisal", 2, False), ("Pinnacle of Rage", 3, False),
                                        ("Jagged Lightning", 3, True), ("Swelter", 2, True),
                                        ("Storm of Steel", 2, False)):
            with self.subTest(name=name):
                s, source, private, extra = self.scene(name, before)
                first, second = extra["first"], extra["second"]
                command = {"action_id": self.action(s, "A", source)["id"], "pay": "auto"}
                self.reject(s, "A", {**command, "targets": [first.ref, first.ref]})
                if name != "Storm of Steel":
                    self.reject(s, "A", {**command, "targets": [first.ref]})
                if creatures:
                    self.reject(s, "A", {**command, "targets": [first.ref, "D"]})
                self.cast_roles(s, source, {"damage_role_0": [first.ref],
                                            "damage_role_1": [second.ref if creatures else "D"]})
                s = self.replay(s, load=True)
                self.assertIsNone(self.resolve(s))
                self.assertEqual(amount, s.state.cards[first.object_id].marked_damage)
                self.assertEqual(amount if creatures else 0, s.state.cards[second.object_id].marked_damage)
                self.assertEqual(40 if creatures else 40 - amount, s.state.players["D"].life)
                self.finish(s, private)

    def test_actual_one_or_two_targets_allows_only_one_share(self):
        s, source, private, _ = self.scene("Storm of Steel")
        self.cast_roles(s, source, {"damage_role_0": ["B"], "damage_role_1": []})
        s = self.replay(s, load=True)
        self.assertIsNone(self.resolve(s))
        self.assertEqual(38, s.state.players["B"].life)
        self.finish(s, private)

    def test_optional_equal_damage_sets_use_the_printed_bound_and_no_reallocation(self):
        # One occurrence of "target" (CR 115.3). A zero announcement is legal.
        def bodies(s, source):
            return [self.add(s.engine, "Darksteel Myr", seat=seat, ref=f"myr-{seat}") for seat in "BCD"]

        for name, amount in (("Dual Shot", 1), ("Volcanic Salvo", 6)):
            for count in (0, 1, 2):
                with self.subTest(name=name, count=count):
                    s, source, private, cards = self.scene(name, bodies)
                    refs = [c.ref for c in cards]
                    command = {"action_id": self.action(s, "A", source)["id"], "pay": "auto"}
                    for bad in (["B"], refs, [refs[0], refs[0]]):
                        self.reject(s, "A", {**command, "targets": bad})
                    self.cast_roles(s, source, refs[:count])
                    s = self.replay(s, load=True)
                    self.assertIsNone(self.resolve(s))
                    self.assertEqual([amount] * count + [0] * (3 - count),
                                     [s.state.cards[c.object_id].marked_damage for c in cards])
                    self.finish(s, private)

    def test_optional_damage_uses_the_same_roles_after_an_activation_or_entry(self):
        def targets(s, source):
            source.acquired_control_turn_count = -1
            if source.printed_name == "Chandra, the Firebrand":
                source.counters["loyalty"] = 7
            if source.printed_name == "Myojin of Roaring Blades":
                source.counters["indestructible"] = 1
            return [self.add(s.engine, "Darksteel Myr", seat=seat, ref=f"safe-{seat}") for seat in "BCD"]

        for name, amount, limit in zip(BOUNDED[2:], (3, 7, 6, 1), (2, 3, 6, 2), strict=True):
            with self.subTest(name=name):
                entering = name.startswith("Smoldering")
                s, source, private, cards = self.scene(name, targets, zone="hand" if entering else "battlefield")
                refs = [c.ref for c in cards[:2]]
                if entering:
                    self.cast(s, "A", source)
                    self.resolve_top(s)
                    self.until(s, lambda game: game.state.pending_decision.kind == "semantic.target")
                    command = {"action_id": "choose"}
                else:
                    activation, = [a for a in s.engine._activated_abilities(source)
                                   if a.loyalty_delta in (None, -6)]
                    command = {"action_id": f"activate:{source.ref}:{activation.ability_id}", "pay": "auto"}
                self.reject(s, "B", {**command, "targets": refs})
                self.reject(s, "A", {**command, "targets": [refs[0], refs[0]]})
                if limit > 2:
                    refs.append("D")
                result = s.act("pilot:A", {**command, "targets": refs})
                self.assertTrue(result.ok, result.summary)
                s = self.replay(s, load=True)
                self.assertIsNone(self.resolve(s))
                self.assertEqual([amount, amount, 0], [s.state.cards[c.object_id].marked_damage for c in cards])
                self.assertEqual(40 - (amount if limit > 2 else 0), s.state.players["D"].life)
                self.finish(s, private)

    def test_actual_cone_requires_three_distinct_targets_and_keeps_each_printed_amount(self):
        def before(s,source):return {'one':self.add(s.engine,'Darksteel Myr',seat='B'),
            'two':self.add(s.engine,'Darksteel Myr',seat='C',ref='second-durable-myr')}
        s,source,private,extra=self.scene('Cone of Flame',before);row=self.action(s,'A',source)
        for targets in ([extra['one'].ref,'D'],[extra['one'].ref,extra['one'].ref,'D']):
            self.reject(s,'A',{'action_id':row['id'],'targets':targets,'pay':'auto'})
        self.cast_roles(s,source,[extra['one'].ref,extra['two'].ref,'D']);s=self.replay(s,load=True);self.assertIsNone(self.resolve(s))
        self.assertEqual([1,2],[s.state.cards[extra[k].object_id].marked_damage for k in ('one','two')]);self.assertEqual(37,s.state.players['D'].life)
        self.finish(s,private)

    def test_actual_partial_role_loss_keeps_the_surviving_share_and_paid_cast(self):
        def before(s,source):
            self.add(s.engine,'Island',seat='B')
            return {'body':self.add(s.engine,'Grizzly Bears',seat='B'),'bounce':self.add(s.engine,'Unsummon',seat='B',zone='hand')}
        s,source,private,extra=self.scene('Hungry Flames',before)
        self.cast_roles(s,source,[extra['body'].ref,'D']);paid=dict(s.state.players['A'].mana_pool)
        self.cast(s,'B',extra['bounce'],[extra['body'].ref]);self.resolve_top(s)
        s=self.replay(s,load=True);self.assertIsNone(self.resolve(s));self.assertEqual(38,s.state.players['D'].life)
        self.assertEqual('hand',s.state.cards[extra['body'].object_id].zone);self.assertEqual(paid,s.state.players['A'].mana_pool);self.finish(s,private)

    def test_actual_optional_roles_allow_zero_and_combine_only_unqualified_reuse(self):
        for name,overlap in (('Conduct Electricity',True),('Trick Shot',False)):
            with self.subTest(name=name):
                def before(s,source):
                    return {'body':self.add(s.engine,'Darksteel Myr'),'copy':self.add(s.engine,'Cackling Counterpart',zone='hand')}
                s,source,private,extra=self.scene(name,before)
                self.assert_closed(s,extra['copy']);self.cast(s,'A',extra['copy'],[extra['body'].ref]);self.assertIsNone(self.resolve(s))
                token,=[c for c in s.state.cards.values() if c.is_token and c.zone=='battlefield']
                row=self.action(s,'A',source)
                targets={'damage_role_0':[token.ref],'damage_role_1':[token.ref]}
                if not overlap:
                    self.reject(s,'A',{'action_id':row['id'],'targets':targets,'pay':'auto'});targets['damage_role_1']=[]
                self.cast_roles(s,source,targets);s=self.replay(s,load=True);self.assertIsNone(self.resolve(s))
                self.assertEqual(8 if overlap else 6,s.state.cards[token.object_id].marked_damage);self.finish(s,private)

    def test_actual_companion_draw_and_mana_follow_the_complete_damage_instruction(self):
        for name,amount in (('Cunning Strike',2),('Explosive Welcome',5)):
            with self.subTest(name=name):
                def before(s,source):return {'body':self.add(s.engine,'Darksteel Myr',seat='B')}
                s,source,private,extra=self.scene(name,before);hand=len(s.state.players['A'].zones['hand']);mana=sum(s.state.players['A'].mana_pool.values())
                self.cast_roles(s,source,[extra['body'].ref,'D']);s=self.replay(s,load=True);self.assertIsNone(self.resolve(s))
                self.assertEqual(amount,s.state.cards[extra['body'].object_id].marked_damage);self.assertEqual(38 if name=='Cunning Strike' else 37,s.state.players['D'].life)
                self.assertEqual(hand if name=='Cunning Strike' else hand-1,len(s.state.players['A'].zones['hand']))
                if name=='Explosive Welcome':self.assertEqual(mana-5,sum(s.state.players['A'].mana_pool.values()))
                self.finish(s,private)

    def test_actual_attack_trigger_announces_optional_roles_then_uses_departed_source_facts(self):
        def before(s,source):
            source.acquired_control_turn_count=-1;self.add(s.engine,'Island',seat='B')
            return {'body':self.add(s.engine,'Darksteel Myr',seat='B'),'bounce':self.add(s.engine,'Unsummon',seat='B',zone='hand')}
        s,source,private,extra=self.scene('Drakuseth, Maw of Flames',before,zone='battlefield')
        self.attack(s,[(source,'B')]);self.assertEqual('semantic.target',s.state.pending_decision.kind)
        targets={'damage_role_0':[extra['body'].ref],'damage_role_1':['C','D']}
        command={'action_id':'choose','targets':targets};self.reject(s,'C',command)
        self.reject(s,'A',{'action_id':'choose','targets':{**targets,'damage_role_1':['A','C','D']}})
        result=s.act('pilot:A',command);self.assertTrue(result.ok,result.summary)
        self.cast(s,'B',extra['bounce'],[source.ref]);self.resolve_top(s)
        s=self.replay(s,load=True);self.assertIsNone(self.resolve(s))
        self.assertEqual('hand',s.state.cards[source.object_id].zone);self.assertEqual(4,s.state.cards[extra['body'].object_id].marked_damage)
        self.assertEqual((37,37),tuple(s.state.players[p].life for p in ('C','D')));self.finish(s,private)

    def test_actual_all_illegal_roles_fizzle_without_producing_the_printed_mana(self):
        def before(s,source):
            self.add(s.engine,'Island',seat='B');self.add(s.engine,'Island',seat='B',ref='second-bounce-island')
            return {'one':self.add(s.engine,'Grizzly Bears',seat='B'),'two':self.add(s.engine,'Llanowar Elves',seat='B'),
                'bounce_one':self.add(s.engine,'Unsummon',seat='B',zone='hand'),
                'bounce_two':self.add(s.engine,'Unsummon',seat='B',zone='hand',ref='second-bounce-spell')}
        s,source,private,extra=self.scene('Explosive Welcome',before)
        self.cast_roles(s,source,[extra[k].ref for k in ('one','two')]);paid=dict(s.state.players['A'].mana_pool)
        for key in ('one','two'):
            self.cast(s,'B',extra['bounce_'+key],[extra[key].ref]);self.resolve_top(s)
        s=self.replay(s,load=True);self.assertIsNone(self.resolve(s))
        self.assertEqual(paid,s.state.players['A'].mana_pool);self.assertEqual('graveyard',s.state.cards[source.object_id].zone)
        self.assertTrue(all(s.state.cards[extra[k].object_id].zone=='hand' for k in ('one','two')));self.finish(s,private)

    def test_actual_copy_changes_targets_without_changing_or_reallocating_printed_shares(self):
        def before(s,source):
            s.state.players['B'].mana_pool['R']=2
            return {'copy':self.add(s.engine,'Reverberate',seat='B',zone='hand')}
        s,source,private,extra=self.scene('Arc Trail',before)
        self.cast_roles(s,source,['B','D']);self.cast(s,'B',extra['copy'],[s.state.stack[-1].ref])
        self.assertEqual('semantic.choice',self.resolve(s).kind)
        self.reject(s,'B',{'action_id':'choose','targets':['A','A']})
        s=self.replay(s,load=True);command={'action_id':'choose','targets':['A','C']};self.reject(s,'C',command)
        result=s.act('pilot:B',command);self.assertTrue(result.ok,result.summary);self.assertIsNone(self.resolve(s))
        self.assertEqual((38,38,39,39),tuple(s.state.players[p].life for p in 'ABCD'));self.finish(s,private)

    def test_actual_simultaneous_damage_keeps_a_dying_observer_for_both_creatures(self):
        def before(s,source):return {'observer':self.add(s.engine,'Zulaport Cutthroat'),'victim':self.add(s.engine,'Llanowar Elves')}
        s,source,private,extra=self.scene('Arc Trail',before)
        self.cast_roles(s,source,[extra['observer'].ref,extra['victim'].ref]);s=self.replay(s,load=True)
        for _ in range(12):
            d=self.resolve(s)
            if d is None:break
            self.assertEqual('trigger.order',d.kind)
            refs=[item.ref for batch in s.state.pending_trigger_batches for item in batch.items if item.controller=='A']
            result=s.act('pilot:A',{'action_id':'order','triggers':refs});self.assertTrue(result.ok,result.summary)
        else:self.fail('Damage death triggers did not settle')
        self.assertEqual((42,38,38,38),tuple(s.state.players[p].life for p in 'ABCD'))
        self.assertTrue(all(s.state.cards[c.object_id].zone=='graveyard' for c in extra.values()));self.finish(s,private)

    def test_actual_fixed_shares_resume_one_atomic_replacement_batch_after_pending_reload(self):
        def before(s,source):
            return {'furnace':self.add(s.engine,'Furnace of Rath'),'dictate':self.add(s.engine,'Dictate of the Twin Gods')}
        s,source,private,extra=self.scene('Boulder Dash',before)
        for card in extra.values():self.assert_closed(s,card)
        self.cast_roles(s,source,['B','D']);self.assertEqual('replacement.order',self.resolve(s).kind)
        self.assertEqual((40,40),tuple(s.state.players[p].life for p in ('B','D')));s=self.replay(s,load=True)
        for _ in range(12):
            d=self.resolve(s)
            if d is None:break
            self.assertEqual('replacement.order',d.kind)
            self.assertEqual((40,40),tuple(s.state.players[p].life for p in ('B','D')))
            principal=s.pending_principals()[0];packet=s.packet(principal,full=True)
            option=packet['decision']['ctx']['options'][0]['id'];command={'action_id':'choose','choices':{'replacement':option}}
            self.reject(s,'C',command);result=s.act(principal,command);self.assertTrue(result.ok,result.summary)
        else:self.fail('Fixed damage replacement batch did not settle')
        self.assertEqual((32,36),tuple(s.state.players[p].life for p in ('B','D')));self.finish(s,private)

    def test_fresh_fixed_share_omission_is_killed_by_the_native_simultaneous_witness(self):
        from quorune.rules.fixed_damage_roles import bind_fixed_damage_roles
        def omit(host,effect,item):
            result=bind_fixed_damage_roles(host,effect,item);result['announced_allocation']=result['announced_allocation'][:1];return result
        with patch('quorune.rules.fixed_damage_roles.bind_fixed_damage_roles',side_effect=omit),self.assertRaises(AssertionError):
            type(self)('test_actual_simultaneous_damage_keeps_a_dying_observer_for_both_creatures').test_actual_simultaneous_damage_keeps_a_dying_observer_for_both_creatures()


class FixedDamageBlockNativeTests(InheritedNativeFixture, unittest.TestCase):
    """CR 608.2b, 611.2c and 509.1b. Damage recipients never redefine the chosen creatures."""

    CASES = (("Wrap in Flames", 3, 4), ("Sparkmage's Gambit", 2, 2))
    reject = FixedDamageRoleNativeTests.reject
    finish = FixedDamageRoleNativeTests.finish
    cast_roles = FixedDamageRoleNativeTests.cast_roles

    @classmethod
    def setUpClass(cls):
        from native_database_fixture import finish_bound_native_database

        cls.temporary = tempfile.TemporaryDirectory()
        folder = Path(cls.temporary.name)
        fixtures = ROOT / "tests/fixtures"
        shared = json.loads((fixtures / "shared-card-records.json").read_bytes())["cards"]
        support = ("Mountain", "Plains", "Cloudshift", "Safe Passage", "Palisade Giant",
                   "Reverberate", "Gladecover Scout")
        legalities = {
            "alchemy": "not_legal", "brawl": "legal", "commander": "legal", "competitivebrawl": "legal",
            "duel": "legal", "future": "not_legal", "gladiator": "legal", "historic": "legal",
            "legacy": "legal", "modern": "legal", "oathbreaker": "legal", "oldschool": "not_legal",
            "pauper": "legal", "paupercommander": "legal", "penny": "legal", "pioneer": "legal",
            "predh": "legal", "premodern": "not_legal", "standard": "not_legal", "standardbrawl": "not_legal",
            "timeless": "legal", "tlr": "not_legal", "vintage": "legal",
        }
        common = {
            "type_line": "Sorcery", "layout": "normal", "power": None, "toughness": None,
            "loyalty": None, "defense": None, "colors": ["R"], "color_identity": ["R"],
            "keywords": [], "produced_mana": [], "faces": [],
        }
        wrap = "b46efd59-eda7-4fe6-ace7-67ca8f6c088d"
        gambit = "c8df3d1f-130e-4391-9bec-3f2d345a13fb"
        cards = [
            {
                **common, "oracle_id": wrap, "name": "Wrap in Flames", "mana_cost": "{3}{R}", "cmc": 4.0,
                "oracle_text": "Wrap in Flames deals 1 damage to each of up to three target creatures. "
                               "Those creatures can't block this turn.",
                "released_at": "2015-05-22", "legalities": legalities,
            },
            {
                **common, "oracle_id": gambit, "name": "Sparkmage's Gambit", "mana_cost": "{1}{R}", "cmc": 2.0,
                "oracle_text": "Sparkmage's Gambit deals 1 damage to each of up to two target creatures. "
                               "Those creatures can't block this turn.",
                "released_at": "2016-01-22",
                "legalities": {**legalities, "brawl": "not_legal", "competitivebrawl": "not_legal",
                               "gladiator": "not_legal", "historic": "not_legal", "predh": "not_legal",
                               "timeless": "not_legal", "tlr": "legal"},
            },
        ]
        rulings = [
            {
                "oracle_id": wrap, "published_at": "2020-01-24", "source": "wotc",
                "comment": "If any of the targeted creatures is an illegal target by the time Wrap in Flames "
                           "resolves, it won’t be dealt damage and will be able to block. The other targeted "
                           "creatures will still be affected.",
            },
            {
                "oracle_id": wrap, "published_at": "2020-01-24", "source": "wotc",
                "comment": "The “can’t block” effect applies to each of the targeted creatures—and to only those "
                           "creatures—even if Wrap in Flames deals no damage to one or more of them (due to a "
                           "prevention effect, for example) or if Wrap in Flames deals damage to a different "
                           "creature (due to a redirection effect).",
            },
            {
                "oracle_id": gambit, "published_at": "2016-01-22", "source": "wotc",
                "comment": "If Sparkmage's Gambit has two targets, and one of them is illegal as Sparkmage's Gambit "
                           "resolves, only the remaining legal target will be affected. The illegal target won't be "
                           "dealt damage and will be able to block that turn. If both targets are illegal as "
                           "Sparkmage's Gambit tries to resolve, it won't resolve and none of its effects will happen.",
            },
            {
                "oracle_id": gambit, "published_at": "2016-01-22", "source": "wotc",
                "comment": "If Sparkmage's Gambit resolves, but the damage is prevented or redirected, the target "
                           "creatures still won't be able to block that turn.",
            },
        ]
        fixture = folder / "damage-block.json"
        fixture.write_text(json.dumps({
            "schema_version": 1, "source": "pinned Oracle 0ec26cce4105ca96083453d98cfa50974b149de096aeb276f4844394bfd9a813",
            "cards": [*cards, *(shared[name] for name in support)], "rulings": rulings,
        }), encoding="utf-8")
        path = folder / "damage-block.sqlite3"
        build_fixture_database([fixtures / "bound-effect-program-cards.json", fixture], path)
        finish_bound_native_database(cls, path, deck_name="Damage and blocking")

    def test_exact_shared_role_and_independent_damage_and_declaration_authority(self):
        for name, maximum, _ in self.CASES:
            with self.subTest(card=name):
                record = self.db.lookup(name, fuzzy=False)
                options = {"capability_registry": self.registry, "capability_profile": "commander_review"}
                ir = compile_oracle_card(record, **options)
                self.assertEqual("exact", ir.status, ir.material_residuals)
                self.assertEqual((), ir.material_residuals)
                face, = ir.faces
                node, = face.nodes
                self.assertEqual(("spell_ability", record.oracle_text), (node.kind, node.text))
                self.assertEqual("damage-fixed-creature-group-cant-block-v1", node.template_id)
                damage, rule = node.effects
                self.assertEqual(FixedDamageRoleSpec((1,), (0,), (maximum,)), fixed_damage_role_spec(damage))
                self.assertEqual({"op": "grant_declaration_restriction_until_end_of_turn",
                                  "cards": "$targets", "restriction": "cant_block"}, rule)
                group, = node.target_schema["groups"]
                self.assertEqual((0, maximum, ["creature"]), (group["min"], group["max"], group["types_any"]))
                for before, after in (("target creatures", "targets"), ("1 damage", "X damage"),
                                      ("Those creatures", "Creatures dealt damage this way"),
                                      ("this turn.", "next turn.")):
                    changed = replace(record, oracle_text=record.oracle_text.replace(before, after))
                    self.assertNotEqual("exact", compile_oracle_card(changed, **options).status)

                game = self.session(1204500 + maximum)
                source = self.add(game.engine, name, zone="hand")
                self.assert_closed(game, source)
                program, = game.engine.semantics.programs_for_oracle(source.oracle_id)
                self.assertTrue(game.engine.semantic_program_is_current_trusted(program))
                binding = {"capability_registry": self.registry, "profile": "commander_review"}
                self.assertTrue(bind_semantic_program_runtime(program, **binding)["strict"])
                for cap in (CAPABILITY, "damage.batch.fixed_set", "target.revalidate_resolution",
                            "combat.declaration.typed_components", "continuous.resolution.declaration_rules_until_end_of_turn"):
                    self.assertIn(cap, program.capability_dependencies)
                    deps = tuple(c for c in program.capability_dependencies if c != cap)
                    omitted = replace(program, capability_dependencies=deps,
                                      capability_closure=self.registry.closure(deps, profile="commander_review").to_dict())
                    denied = bind_semantic_program_runtime(omitted, **binding)
                    self.assertFalse(denied["strict"], denied)
                    self.assertIn("capability:undeclared_runtime_dependency:" + cap, denied["blockers"])
                for altered in (
                    replace(program, effects=[damage]),
                    replace(program, effects=[rule, damage]),
                    replace(program, effects=[damage, {**rule, "restriction": "cant_attack"}]),
                    replace(program, effects=[damage, {**rule, "cards": "$target.0"}]),
                    replace(program, target_schema={"groups": [{**group, "max": maximum + 1}]}),
                ):
                    self.assertFalse(bind_semantic_program_runtime(altered, **binding)["strict"])

    def _scene(self, seed, name, price, *, defenders="BBBB"):
        game = self.session(seed)
        game.state.config.semantic_policy = "trusted_only"
        source = self.add(game.engine, name, zone="hand")
        private = self.add(game.engine, "Generic Bound Growth", seat="C", zone="hand", ref="hidden-red-response")
        attacker = self.add(game.engine, "Generic Bound Body", ref="ordinary-attacker")
        attacker.acquired_control_turn_count = -1
        bodies = [self.add(game.engine, "Generic Bound Body", seat=seat, ref=f"defender-{i}")
                  for i, seat in enumerate(defenders)]
        for index in range(price):
            self.add(game.engine, "Mountain", ref=f"red-land-{index}")
        return game, source, private, attacker, bodies

    def _check(self, game, attacker, body, damage, forbidden):
        live = game.state.cards[body.object_id]
        self.assertEqual("battlefield", live.zone)
        self.assertEqual(damage, live.marked_damage, body.ref)
        expected = (False, "declaration_restriction:intrinsic-block-prohibition-v1") if forbidden else (True, None)
        self.assertEqual(expected, game.engine._can_block(game.state.cards[attacker.object_id], live), body.ref)

    def test_zero_and_maximum_announcements_and_illegal_target_rollback(self):
        from scenario_protocol_fixture import prepare_checkpoint

        for name, maximum, price in self.CASES:
            for count in (0, maximum):
                with self.subTest(card=name, count=count):
                    game, source, private, attacker, bodies = self._scene(
                        1204510 + price + count, name, price, defenders="BCDB",
                    )
                    scout = self.add(game.engine, "Gladecover Scout", seat="B")
                    prepare_checkpoint(self, game, source)
                    refs = [body.ref for body in bodies]
                    command = {"action_id": self.action(game, "A", source)["id"], "pay": "auto"}
                    for illegal in (["B"], [scout.ref], ["red-land-0"], refs[:1] * 2, refs[:maximum + 1]):
                        self.reject(game, "A", {**command, "targets": illegal})
                    self.cast_roles(game, source, refs[:count])
                    spell, = game.state.stack
                    game = self.replay(game, load=True)
                    self.assertIsNone(self.resolve(game))
                    self.assertTrue(any(e.code == "stack.resolve" and e.details.get("stack") == spell.ref
                                        for e in game.state.events))
                    for index, body in enumerate(bodies):
                        self._check(game, attacker, body, int(index < count), index < count)
                    self.finish(game, private)

    def test_returned_creatures_can_block_and_take_no_damage_and_total_target_loss_fizzles(self):
        from scenario_protocol_fixture import prepare_checkpoint

        for name, maximum, price in self.CASES:
            for lost in (1, 2):
                with self.subTest(card=name, lost=lost):
                    game, source, private, attacker, bodies = self._scene(1204520 + maximum * 3 + lost, name, price)
                    blinks = []
                    for i in range(lost):
                        self.add(game.engine, "Plains", seat="B", ref=f"blink-land-{i}")
                        blinks.append(self.add(game.engine, "Cloudshift", seat="B", zone="hand", ref=f"blink-{i}"))
                    prepare_checkpoint(self, game, source)
                    self.cast_roles(game, source, [c.ref for c in bodies[:2]])
                    spell, = game.state.stack
                    for blink, body in zip(blinks, bodies):
                        original = body.logical_object_id
                        self.cast_for(game, "B", blink, [body.ref])
                        self.resolve_top(game)
                        self.assertNotEqual(original, game.state.cards[body.object_id].logical_object_id)
                    game = self.replay(game, load=True)
                    self.assertIsNone(self.resolve(game))
                    events = [e for e in game.state.events if e.details.get("stack") == spell.ref]
                    self.assertEqual(lost == 1, any(e.code == "stack.resolve" for e in events))
                    self.assertEqual(lost == 2, any(e.details.get("reason") == "all targets illegal on resolution"
                                                    for e in events))
                    for i, body in enumerate(bodies):
                        affected = lost <= i < 2
                        self._check(game, attacker, body, int(affected), affected)
                    self.finish(game, private)

    def test_prevented_or_redirected_damage_keeps_the_target_restricted_through_combat_only(self):
        from scenario_protocol_fixture import prepare_checkpoint

        for name, maximum, price in self.CASES:
            for redirected in (False, True):
                with self.subTest(card=name, redirected=redirected):
                    game, source, private, attacker, bodies = self._scene(1204530 + maximum * 2 + redirected, name, price)
                    if redirected:
                        giant = self.add(game.engine, "Palisade Giant", seat="B")
                        self.assert_closed(game, giant)
                    else:
                        prevent = self.add(game.engine, "Safe Passage", seat="B", zone="hand")
                        self.assert_closed(game, prevent)
                        for i in range(3):
                            self.add(game.engine, "Plains", seat="B", ref=f"white-land-{i}")
                    prepare_checkpoint(self, game, source)
                    self.cast_roles(game, source, [bodies[0].ref])
                    if not redirected:
                        self.cast_for(game, "B", prevent)
                        self.resolve_top(game)
                    game = self.replay(game, load=True)
                    self.assertIsNone(self.resolve(game))
                    self._check(game, attacker, bodies[0], 0, True)
                    self._check(game, attacker, bodies[1], 0, False)
                    if redirected:
                        self._check(game, attacker, giant, 1, False)
                    self.attack(game, [(attacker, "B")])
                    self.until(game, lambda g: g.state.pending_decision is not None
                               and g.state.pending_decision.kind == "combat.blockers")
                    legal = game.packet("pilot:B", full=True)["decision"]["ctx"]["legal_blocks"]
                    self.assertNotIn(attacker.ref, legal.get(bodies[0].ref, ()))
                    self.assertIn(attacker.ref, legal[bodies[1].ref])
                    self.reject(game, "B", {"action_id": "block", "blocks": {bodies[0].ref: attacker.ref}})
                    accepted = game.act("pilot:B", {"action_id": "block", "blocks": {bodies[1].ref: attacker.ref}})
                    self.assertTrue(accepted.ok, accepted.summary)
                    turn = game.state.turn_sequence
                    self.until(game, lambda g: g.state.turn_sequence > turn)
                    self._check(game, attacker, bodies[0], 0, False)
                    self.finish(game, private)

    def test_retargeted_copy_keeps_both_instructions_on_its_new_group(self):
        from scenario_protocol_fixture import prepare_checkpoint

        for name, maximum, price in self.CASES:
            with self.subTest(card=name):
                game, source, private, attacker, bodies = self._scene(1204540 + maximum, name, price)
                copy = self.add(game.engine, "Reverberate", seat="B", zone="hand")
                for i in range(2):
                    self.add(game.engine, "Mountain", seat="B", ref=f"copy-land-{i}")
                prepare_checkpoint(self, game, source, copy)
                self.cast_roles(game, source, [card.ref for card in bodies[:2]])
                self.cast_for(game, "B", copy, [game.state.stack[-1].ref])
                self.assertEqual("semantic.choice", self.resolve(game).kind)
                self.reject(game, "B", {"action_id": "choose", "targets": [bodies[2].ref]})
                command = {"action_id": "choose", "targets": [card.ref for card in bodies[2:]]}
                self.reject(game, "D", command)
                game = self.replay(game, load=True)
                accepted = game.act("pilot:B", command)
                self.assertTrue(accepted.ok, accepted.summary)
                self.resolve_top(game)
                for i, body in enumerate(bodies):
                    self._check(game, attacker, body, int(i >= 2), i >= 2)
                self.assertIsNone(self.resolve(game))
                for body in bodies:
                    self._check(game, attacker, body, 1, True)
                self.finish(game, private)


if __name__=='__main__':unittest.main()
