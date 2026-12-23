"""CR608.2c: fixed life gain is independent of damage actually dealt."""
import scenario_protocol_fixture as scenario
from quorune.rules.capabilities import read_capability_registry_document
import json,tempfile,unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

from common import ROOT
import test_bound_effect_programs as records
import test_recipient_control as recipients
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition,DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.card_programs.adapters import _compile_best_available_card_program_from_ir
from quorune.card_programs.binding import bind_card_program_runtime
from quorune.rules.capabilities import load_default_capability_registry
from quorune.semantics import SemanticRegistry
from quorune.compiler.fixed_damage_life_sequences import fixed_damage_life_clauses
from quorune.compiler.fixed_effect_clause_sequences import FIXED_EFFECT_CLAUSE_SEQUENCE_MECHANIC
from scripts.compact_ci_dependencies import read_card_fixture
from scripts.build_test_database import build_fixture_database,compact_ci_fixture_paths
from native_database_fixture import native_database_teardown

CAPABILITY='resolution.effect_sequence.fixed_clauses'
NAMES=('Lavabelly Sliver','Fear of Lost Teeth','Ill-Gotten Inheritance','Snapdax, Apex of the Hunt',
    'Boomerang, Blade Flinger','Gastal Thrillseeker','Momo, Rambunctious Rascal','The Wasp, Janet Van Dyne',
    'Locutus, the One Who Speaks')


class DamageLifeCompilerTests(unittest.TestCase):
    def test_literal_conjunction_keeps_two_closed_instructions_and_source_pronouns_stay_bound(self):
        reg=load_default_capability_registry()
        for pronoun in ('it','he','she'):
            text=f'When this creature enters, {pronoun} deals 2 damage to any target and you gain 3 life.'
            ir=compile_oracle_card(records.record(text,'Creature — Human'),capability_registry=reg,capability_profile='commander_review')
            self.assertEqual('exact',ir.status,ir.material_residuals);node,=ir.faces[0].nodes
            self.assertEqual(('damage','life'),tuple(e['op'] for e in node.effects))
            self.assertEqual(('$source',2,'$controller',3),(node.effects[0]['source'],node.effects[0]['amount'],node.effects[1]['player'],node.effects[1]['delta']))
            self.assertIn(CAPABILITY,node.capability_dependencies)
            self.assertIn(FIXED_EFFECT_CLAUSE_SEQUENCE_MECHANIC,node.mechanics)
        text='It deals 2 damage to any target and you gain 3 life.'
        self.assertEqual(('It deals 2 damage to any target.','You gain 3 life.'),fixed_damage_life_clauses(text))
        bare=compile_oracle_card(records.record(text,'Instant'),capability_registry=reg,capability_profile='commander_review')
        self.assertNotEqual('exact',bare.status)

    def test_unknown_linked_amounts_nested_text_and_extra_tails_are_not_reinterpreted(self):
        for text in ('This creature deals X damage to any target and you gain X life.',
                'This creature deals 2 damage to any target and you gain that much life.',
                'This creature deals 2 damage to any target and you gain 2 life for each opponent.',
                'This creature deals 2 damage to any target and you gain 2 life. Draw a card.',
                'Create a token with "This token deals 2 damage to any target and you gain 2 life."',
                'This creature deals 2 damage to any target (and you gain 2 life).'):
            self.assertIsNone(fixed_damage_life_clauses(text),text)

    def test_independent_damage_and_life_sentences_require_the_native_activation_grammar(self):
        from quorune.native_rules import native

        registry = load_default_capability_registry()
        options = {'capability_registry': registry, 'capability_profile': 'commander_review'}
        source = records.record(
            '{W}{B}, Discard this card: It deals 2 damage to target creature. You gain 3 life.',
            'Creature — Human',
        )
        result = compile_oracle_card(source, **options)
        self.assertEqual('exact', result.status, result.material_residuals)
        node, = result.faces[0].nodes
        self.assertEqual('hand', node.active_zone)
        self.assertEqual(['creature'], node.target_schema['types_any'])
        self.assertEqual(('damage', 'life'), tuple(effect['op'] for effect in node.effects))
        self.assertEqual((2, 3), (node.effects[0]['amount'], node.effects[1]['delta']))
        with patch.object(native, 'split_fixed_damage_life_clauses', return_value=None):
            self.assertNotEqual('exact', compile_oracle_card(source, **options).status)
        linked = replace(source, oracle_text=source.oracle_text.replace('3 life.', 'that much life.'))
        self.assertNotEqual('exact', compile_oracle_card(linked, **options).status)


class DamageLifeNativeTests(InheritedNativeFixture,unittest.TestCase):
    reject=recipients.RecipientControlNativeTests.reject
    finish=recipients.RecipientControlNativeTests.finish
    finish_turn=recipients.RecipientControlNativeTests.finish_turn

    @classmethod
    def setUpClass(cls):
        names={*NAMES,'Sliver Hivelord','Generic Bound Plains','Counterspell','Fervor','Murder','Healing Salve',
            'Giant Cindermaw','Grizzly Bears','Darksteel Myr','Unsummon','Island','Metallic Sliver','Wrong Turn',
            'Magnetic Theft','Basilisk Collar','Furnace of Rath','Dictate of the Twin Gods'}
        docs=[read_card_fixture(p) for p in (*compact_ci_fixture_paths(root=ROOT),
            ROOT/'tests/fixtures/bound-effect-program-cards.json', ROOT/'tests/fixtures/fixed-damage-life-activation-card.json')]
        cards={r['name']:r for d in docs for r in d['cards'] if r['name'] in names};assert set(cards)==names,names-set(cards)
        ids={r['oracle_id'] for r in cards.values()};rulings={tuple(sorted(r.items())):r for d in docs for r in d.get('rulings',[]) if r['oracle_id'] in ids}
        cls.temporary=tempfile.TemporaryDirectory();folder=Path(cls.temporary.name)
        doc=json.loads((ROOT/'tests/fixtures/recipient-control-cards.json').read_text(encoding='utf-8'));doc.update(cards=list(cards.values()),rulings=list(rulings.values()))
        fixture=folder/'damage-life.json';fixture.write_text(json.dumps(doc),encoding='utf-8');path=folder/'damage-life.sqlite3';build_fixture_database([fixture],path)
        cls.db=CardDatabase(path);cls.registry=load_default_capability_registry()
        cls.deck=DeckDefinition('Independent fixed life gain',[DeckEntry('Sliver Hivelord',1,'commander'),DeckEntry('Generic Bound Plains',30)],['Sliver Hivelord'])

    tearDownClass = native_database_teardown()

    def scene(self,name,before=None,*,zone='hand'):
        s=self.session(2021038+len(name));source=self.add(s.engine,name,zone=zone)
        private=self.add(s.engine,'Counterspell',seat='C',zone='hand');self.add(s.engine,'Fervor')
        extra=before(s,source) if before else {}
        self.assert_closed(s,source);s.state.config.semantic_policy='trusted_only'
        self.prepare(s,mana={'C':30,**{c:10 for c in 'WUBRG'}});self.checkpoint(s)
        return s,source,private,extra

    def choose_target(self,s,targets,*,actor='A'):
        self.assertEqual('semantic.target',self.resolve(s).kind)
        command={'action_id':'choose','targets':targets};self.reject(s,'D',command)
        result=s.act('pilot:'+actor,command);self.assertTrue(result.ok,result.summary)

    def activate(self,s,source,targets):
        self.priority(s,'A');row=next(r for r in s.packet('pilot:A',full=True)['decision']['ctx']['legal']['actions'] if r['id'].startswith('activate:'+source.ref+':'))
        command={'action_id':row['id'],'targets':targets,'pay':'auto'};self.reject(s,'B',command)
        result=s.act('pilot:A',command);self.assertTrue(result.ok,result.summary)

    def test_originals_bind_normally_and_sequence_authority_cannot_be_omitted(self):
        for name in NAMES:
            with self.subTest(name=name):
                c=self.db.lookup(name,fuzzy=False);ir=compile_oracle_card(c,capability_registry=self.registry,capability_profile='commander_review')
                self.assertEqual('exact',ir.status,ir.material_residuals)
                p=_compile_best_available_card_program_from_ir(self.db,c,ir,semantic_registry=SemanticRegistry(),capability_registry=self.registry,capability_profile='commander_review')
                b=bind_card_program_runtime(p,capability_registry=self.registry,profile='commander_review');self.assertTrue(b['strict_capability_ready'],(name,b['blockers']));self.assertEqual('capability_closed',b['trust_basis'])
        s,source,private,extra=self.scene('Fear of Lost Teeth',zone='battlefield')
        p,=[p for p in s.engine.semantics.programs_for_oracle(source.oracle_id) if p.effects]
        self.assertIn(CAPABILITY,p.capability_dependencies)
        from quorune.rules.capabilities import CapabilityRegistry
        from quorune.rules.evidence import validate_capability_evidence_index
        from quorune.rules.evidence_storage import read_evidence_document
        from scripts.update_capability_evidence import build_index,discover_tests
        raw=read_capability_registry_document(ROOT/'quorune/rules/capability-registry.json')
        next(c for c in raw['capabilities'] if c['id']==CAPABILITY).update(status='blocked',blockers=['sequence owner withdrawn'])
        withheld=CapabilityRegistry(raw)
        index=build_index(registry_value=raw,declaration_source=read_evidence_document(ROOT/'platform/capability-evidence-declarations.json'),
            discovered_test_ids=set(discover_tests(ROOT).values()))
        withheld.mark_evidence_verified(validate_capability_evidence_index(index,registry=withheld))
        text='When this creature enters, it deals 2 damage to any target and you gain 3 life.'
        self.assertNotEqual('exact',compile_oracle_card(records.record(text,'Creature — Human'),capability_registry=withheld,capability_profile='commander_review').status)
        self.assertEqual('exact',compile_oracle_card(records.record('Draw a card.','Instant'),capability_registry=withheld,capability_profile='commander_review').status)

    def test_actual_source_dies_then_prevented_damage_still_gains_the_fixed_life_once(self):
        def before(s,source):
            s.state.players['B'].mana_pool.update({'C':1,'B':2,'W':2})
            return {'kill':self.add(s.engine,'Murder',seat='B',zone='hand'),'salve':self.add(s.engine,'Healing Salve',seat='B',zone='hand')}
        s,source,private,extra=self.scene('Fear of Lost Teeth',before,zone='battlefield')
        self.cast(s,'B',extra['kill'],[source.ref]);self.choose_target(s,['B'])
        self.priority(s,'B');row=self.action(s,'B',extra['salve'])
        result=s.act('pilot:B',{'action_id':row['id'],'modes':['mode_2'],'targets':['B'],'pay':'auto'});self.assertTrue(result.ok,result.summary)
        self.resolve_top(s);s=self.replay(s,load=True);self.assertIsNone(self.resolve(s))
        self.assertEqual('graveyard',s.state.cards[source.object_id].zone)
        self.assertEqual((41,40),tuple(s.state.players[p].life for p in ('A','B')));self.finish(s,private)

    def test_actual_entry_damage_and_life_gain_prohibition_are_independent(self):
        for prohibited in (False,True):
            with self.subTest(prohibited=prohibited):
                def before(s,source):
                    if prohibited:self.add(s.engine,'Giant Cindermaw',seat='D')
                s,source,private,extra=self.scene('Gastal Thrillseeker',before)
                self.cast(s,'A',source);self.choose_target(s,['B']);s=self.replay(s,load=True);self.assertIsNone(self.resolve(s))
                self.assertEqual((40 if prohibited else 41,39),tuple(s.state.players[p].life for p in ('A','B')));self.finish(s,private)

    def test_actual_illegal_death_trigger_target_prevents_both_instructions(self):
        def before(s,source):
            s.state.players['B'].mana_pool.update({'C':1,'B':2,'U':2})
            return {'kill':self.add(s.engine,'Murder',seat='B',zone='hand'),
                'body':self.add(s.engine,'Grizzly Bears',seat='B'),'bounce':self.add(s.engine,'Unsummon',seat='B',zone='hand')}
        s,source,private,extra=self.scene('Fear of Lost Teeth',before,zone='battlefield')
        self.cast(s,'B',extra['kill'],[source.ref]);self.choose_target(s,[extra['body'].ref])
        self.cast(s,'B',extra['bounce'],[extra['body'].ref]);self.resolve_top(s)
        s=self.replay(s,load=True);self.assertIsNone(self.resolve(s))
        self.assertEqual('hand',s.state.cards[extra['body'].object_id].zone)
        self.assertEqual((40,40),tuple(s.state.players[p].life for p in ('A','B')));self.finish(s,private)

    def test_actual_granted_receiver_damage_and_fixed_gain_keep_separate_controllers(self):
        def before(s,source):return {'body':self.add(s.engine,'Metallic Sliver',zone='hand'),
            'gift':self.add(s.engine,'Wrong Turn',zone='hand'),'collar':self.add(s.engine,'Basilisk Collar'),
            'attach':self.add(s.engine,'Magnetic Theft',zone='hand')}
        s,source,private,extra=self.scene('Lavabelly Sliver',before,zone='battlefield')
        self.cast(s,'A',extra['body']);self.choose_target(s,['B'])
        self.assertEqual(extra['body'].object_id,s.state.stack[-1].source_object_id)
        self.cast(s,'A',extra['attach'],[extra['collar'].ref,extra['body'].ref]);self.resolve_top(s)
        self.cast(s,'A',extra['gift'],['D',extra['body'].ref]);self.resolve_top(s)
        s=self.replay(s,load=True);self.assertIsNone(self.resolve(s))
        self.assertEqual('D',s.state.cards[extra['body'].object_id].controller)
        self.assertEqual((41,39,40,41),tuple(s.state.players[p].life for p in 'ABCD'));self.finish(s,private)

    def test_actual_attack_hits_each_opponent_but_gains_only_one_life(self):
        s,source,private,extra=self.scene('Boomerang, Blade Flinger',zone='battlefield')
        self.attack(s,[(source,'B')]);s=self.replay(s,load=True);self.assertIsNone(self.resolve(s))
        self.assertEqual((41,39,39,39),tuple(s.state.players[p].life for p in 'ABCD'));self.finish(s,private)

    def test_actual_hybrid_mutation_uses_its_merged_source_and_fixed_gain(self):
        def before(s,source):return {'host':self.add(s.engine,'Grizzly Bears'),'target':self.add(s.engine,'Darksteel Myr',seat='B')}
        s,source,private,extra=self.scene('Snapdax, Apex of the Hunt',before)
        row=self.action(s,'A',source);option=next(o for o in row['cost_options'] if o['id'].startswith('mutate') and o['requirements'].get('B')==1)
        command={'action_id':row['id'],'cost_option':option['id'],'targets':[extra['host'].ref],'pay':'auto'}
        self.reject(s,'B',command);result=s.act('pilot:A',command);self.assertTrue(result.ok,result.summary)
        self.assertEqual('semantic.choice',self.resolve(s).kind);s=self.replay(s,load=True)
        result=s.act('pilot:A',{'action_id':'choose','choice':'top'});self.assertTrue(result.ok,result.summary)
        self.choose_target(s,[extra['target'].ref]);self.assertIsNone(self.resolve(s))
        self.assertEqual(4,s.state.cards[extra['target'].object_id].marked_damage);self.assertEqual(44,s.state.players['A'].life)
        self.assertEqual(1,s.state.cards[extra['host'].object_id].permanent_composition.topology.mutation_count);self.finish(s,private)

    def test_actual_gendered_entry_sources_keep_the_tapped_opponent_predicate(self):
        for name in ('Momo, Rambunctious Rascal','The Wasp, Janet Van Dyne'):
            with self.subTest(name=name):
                def before(s,source):
                    body=self.add(s.engine,'Darksteel Myr',seat='B');body.tapped=True
                    return {'body':body,'untapped':self.add(s.engine,'Darksteel Myr',seat='B',ref='untapped-entry-boundary')}
                s,source,private,extra=self.scene(name,before);self.cast(s,'A',source)
                self.assertEqual('semantic.target',self.resolve(s).kind)
                self.reject(s,'A',{'action_id':'choose','targets':[extra['untapped'].ref]})
                result=s.act('pilot:A',{'action_id':'choose','targets':[extra['body'].ref]});self.assertTrue(result.ok,result.summary)
                s=self.replay(s,load=True);self.assertIsNone(self.resolve(s));self.assertEqual(4,s.state.cards[extra['body'].object_id].marked_damage)
                self.assertEqual(40,s.state.players['A'].life);self.finish(s,private)

    def test_actual_sacrificed_activation_resumes_damage_replacements_then_gains_once(self):
        def before(s,source):return {'furnace':self.add(s.engine,'Furnace of Rath'),'dictate':self.add(s.engine,'Dictate of the Twin Gods')}
        s,source,private,extra=self.scene('Ill-Gotten Inheritance',before,zone='battlefield')
        self.activate(s,source,['B']);self.assertEqual('graveyard',s.state.cards[source.object_id].zone)
        self.assertEqual('replacement.order',self.resolve(s).kind);s=self.replay(s,load=True)
        for _ in range(12):
            d=self.resolve(s)
            if d is None:break
            self.assertEqual('replacement.order',d.kind);self.assertEqual((40,40),tuple(s.state.players[p].life for p in ('A','B')))
            principal=s.pending_principals()[0];option=s.packet(principal,full=True)['decision']['ctx']['options'][0]['id']
            command={'action_id':'choose','choices':{'replacement':option}};self.reject(s,'D',command)
            result=s.act(principal,command);self.assertTrue(result.ok,result.summary)
        else:self.fail('Damage/life continuation did not settle')
        self.assertEqual((44,24),tuple(s.state.players[p].life for p in ('A','B')));self.finish(s,private)

    def test_original_discard_activation_keeps_its_paid_cost_and_requires_a_legal_creature(self):
        for lose_target in (False, True):
            with self.subTest(lose_target=lose_target):
                def before(s, source):
                    s.state.players['B'].mana_pool['U'] = 1
                    return {
                        'creature': self.add(s.engine, 'Darksteel Myr', seat='B'),
                        'bounce': self.add(s.engine, 'Unsummon', seat='B', zone='hand'),
                    }

                s, source, private, extra = self.scene('Locutus, the One Who Speaks', before)
                self.priority(s, 'A')
                row = next(action for action in s.packet('pilot:A', full=True)['decision']['ctx']['legal']['actions']
                           if action['id'].startswith(f'activate:{source.ref}:'))
                self.reject(s, 'A', {'action_id': row['id'], 'targets': ['B'], 'pay': 'auto'})
                self.assertEqual('hand', s.state.cards[source.object_id].zone)
                target = extra['creature']
                payer = s.state.players['A']
                white, black = (payer.mana_pool[color] for color in 'WB')
                self.activate(s, source, [target.ref])
                self.assertEqual('graveyard', s.state.cards[source.object_id].zone)
                self.assertEqual((white - 1, black - 1), tuple(payer.mana_pool[color] for color in 'WB'))
                self.assertEqual(40, payer.life)
                if lose_target:
                    self.cast(s, 'B', extra['bounce'], [target.ref])
                    self.resolve_top(s)
                s = self.replay(s, load=True)
                self.assertIsNone(self.resolve(s))
                self.assertEqual('graveyard', s.state.cards[source.object_id].zone)
                self.assertEqual(40 if lose_target else 42, s.state.players['A'].life)
                creature = s.state.cards[target.object_id]
                self.assertEqual('hand' if lose_target else 'battlefield', creature.zone)
                self.assertEqual(0 if lose_target else 2, creature.marked_damage)
                self.finish(s, private)

    def test_fresh_conjunction_omission_is_killed_by_the_native_controller_witness(self):
        with patch('quorune.compiler.fixed_damage_life_sequences.fixed_damage_life_clauses',return_value=None),self.assertRaises(AssertionError):
            type(self)('test_actual_granted_receiver_damage_and_fixed_gain_keep_separate_controllers').test_actual_granted_receiver_damage_and_fixed_gain_keep_separate_controllers()


if __name__=='__main__':unittest.main()


HISTORIC_ENTRY_TEXT = (
    "Whenever this creature or another nontoken historic permanent you control enters, "
    "this creature deals 2 damage to each opponent and you gain 3 life."
)


class QualifiedHistoricEntryCompilerTests(unittest.TestCase):
    def test_historic_observer_composes_the_existing_untargeted_damage_and_life(self):
        registry = load_default_capability_registry()
        options = {"capability_registry": registry, "capability_profile": "commander_review"}
        original = records.record(HISTORIC_ENTRY_TEXT, "Creature — Scout")
        compiled = compile_oracle_card(original, **options)
        self.assertEqual("exact", compiled.status, compiled.material_residuals)
        node, = compiled.faces[0].nodes
        self.assertEqual("permanent.enter", node.event)
        self.assertIsNone(node.target_schema)
        self.assertEqual(("damage_each_opponent", "life"), tuple(effect["op"] for effect in node.effects))
        self.assertEqual((2, 3), (node.effects[0]["amount"], node.effects[1]["delta"]))
        self.assertIn("trigger.event.normalized_zone_change", node.capability_dependencies)

        source, other = node.event_condition["any"]
        self.assertEqual({"field": "card", "op": "eq", "value": "$source.ref"}, source)
        card, controller, token, historic = other["all"]
        self.assertEqual({"field": "card", "op": "ne", "value": "$source.ref"}, card)
        self.assertEqual({"field": "controller", "op": "eq", "value": "$source.controller"}, controller)
        self.assertEqual({"field": "token", "op": "eq", "value": False}, token)
        self.assertEqual({("types", "artifact"), ("supertypes", "legendary"), ("subtypes", "saga")},
                         {(row["field"], row["value"][0]) for row in historic["any"]})

        for altered in (
            HISTORIC_ENTRY_TEXT.replace("this creature or another", "a named visitor or another", 1),
            HISTORIC_ENTRY_TEXT.replace("historic", "historic or enchanted", 1),
            HISTORIC_ENTRY_TEXT + " Take another turn if it dealt damage.",
        ):
            with self.subTest(altered=altered):
                result = compile_oracle_card(records.record(altered, "Creature — Scout"), **options)
                self.assertNotEqual("exact", result.status)


class QualifiedHistoricEntryNativeTests(InheritedNativeFixture, unittest.TestCase):
    OBSERVER = "Cinder Shelf Observer"
    OVERLAPPING_ENTRY = "Gilded Register"
    NONHISTORIC = "Tern Witness"
    FOREIGN_ENTRY = "Visitor's Instrument"
    TOKEN_SPELL = "Survey Supply"

    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        folder = Path(cls.temporary.name)
        base = json.loads((ROOT / "tests/fixtures/bound-effect-program-cards.json").read_bytes())

        def card(number, name, type_line, text):
            creature = "Creature" in type_line.split(" — ", 1)[0].split()
            return {
                **base["cards"][0], "oracle_id": f"00000000-0000-4000-8000-{number:012d}", "name": name,
                "mana_cost": "{W}", "cmc": 1, "type_line": type_line, "oracle_text": text,
                "power": "2" if creature else None, "toughness": "4" if creature else None,
                "keywords": ["Flash"] if text == "Flash" else [],
            }

        additions = [
            card(99171, cls.OBSERVER, "Creature — Scout", HISTORIC_ENTRY_TEXT),
            card(99172, cls.OVERLAPPING_ENTRY, "Legendary Artifact Creature — Scout", ""),
            card(99173, cls.NONHISTORIC, "Creature — Scout", ""),
            card(99174, cls.FOREIGN_ENTRY, "Artifact", "Flash"),
            card(99175, cls.TOKEN_SPELL, "Instant", "Create a 1/1 colorless Scout artifact creature token."),
        ]
        fixture = folder / "historic-entry.json"
        fixture.write_text(json.dumps({**base, "cards": [*base["cards"][:2], *additions], "rulings": []}), encoding="utf-8")
        database = folder / "historic-entry.sqlite3"
        build_fixture_database([fixture], database)
        cls.db = CardDatabase(database)
        cls.registry = load_default_capability_registry()
        commander = "Generic Bound Commander"
        cls.deck = DeckDefinition("Original historic entry", [DeckEntry(commander, 1, "commander"),
                                   DeckEntry("Generic Bound Plains", 30)], [commander])

    def test_source_and_one_overlapping_historic_entry_resolve_once_and_replay(self):
        game = self.session(933247)
        source = self.add(game.engine, self.OBSERVER, zone="hand")
        historic = self.add(game.engine, self.OVERLAPPING_ENTRY, zone="hand")
        ordinary = self.add(game.engine, self.NONHISTORIC, zone="hand")
        foreign = self.add(game.engine, self.FOREIGN_ENTRY, seat="B", zone="hand")
        token = self.add(game.engine, self.TOKEN_SPELL, zone="hand")
        private = self.add(game.engine, self.NONHISTORIC, seat="C", zone="hand", ref="historic-packet-private")
        game.state.players["B"].mana_pool["W"] = 1
        self.prepare(game, mana={"W": 4})
        for subject in (source, historic, ordinary, foreign, token):
            self.assert_closed(game, subject)
        self.checkpoint(game)

        def life(session):
            return tuple(session.state.players[seat].life for seat in "ABCD")

        self.cast(game, "A", source)
        self.assertIsNone(self.resolve(game))
        self.assertEqual((43, 38, 38, 38), life(game), "the source enters independently of historic membership")
        self.cast(game, "A", historic)
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual((46, 36, 36, 36), life(game), "one object matching two historic categories triggers once")

        for seat, subject in (("A", ordinary), ("B", foreign), ("A", token)):
            self.cast(game, seat, subject)
            self.assertIsNone(self.resolve(game))
            self.assertEqual((46, 36, 36, 36), life(game), "unqualified arrivals produce no damage or life")
        self.assertEqual("battlefield", game.state.cards[foreign.object_id].zone)
        self.assertTrue(any(card.is_token and card.zone == "battlefield" for card in game.state.cards.values()))
        self.assertNotIn(private.ref, json.dumps(game.packet("pilot:A", full=True)))
        self.replay(game, load=True)


class CombatDealerCharacteristicsTests(InheritedNativeFixture, unittest.TestCase):
    SIGNAL = 'Marshbridge Signal'
    CREATURE = 'Reedbed Envoy'
    PUMP = 'Reedbed Windbreak'
    BOUNCE = 'Siltwater Passage'
    TEXT = ('Whenever a creature you control deals combat damage to a player, '
            'you gain life equal to the toughness of that creature.')

    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        directory = Path(cls.temporary.name)
        base = json.loads((ROOT / 'tests/fixtures/bound-effect-program-cards.json').read_bytes())

        def row(index, name, type_line, text, *, flash=False):
            creature = type_line.startswith('Creature')
            return {**base['cards'][0], 'oracle_id': f'00000000-0000-4000-8000-{993235 + index:012d}',
                    'name': name, 'type_line': type_line, 'oracle_text': text,
                    'mana_cost': '{W}', 'cmc': 1, 'colors': ['W'], 'color_identity': ['W'],
                    'power': '2' if creature else None, 'toughness': '3' if creature else None,
                    'keywords': ['Flash'] if flash else []}

        cards = [row(0, cls.SIGNAL, 'Enchantment', cls.TEXT),
                 row(1, cls.CREATURE, 'Creature — Scout', 'Flash', flash=True),
                 row(2, cls.PUMP, 'Instant', 'Target creature gets +0/+4 until end of turn.'),
                 row(3, cls.BOUNCE, 'Instant', 'Return target creature to its owner\'s hand.')]
        fixture = directory / 'committed-damage-dealer.json'
        fixture.write_text(json.dumps({**base, 'cards': [*base['cards'][:2], *cards], 'rulings': []}), encoding='utf-8')
        path = directory / 'committed-damage-dealer.sqlite3'
        build_fixture_database([fixture], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = 'Generic Bound Commander'
        cls.deck = DeckDefinition('Original committed combat characteristic',
                                  [DeckEntry(commander, 1, 'commander'), DeckEntry('Generic Bound Plains', 30)],
                                  [commander])

    def test_combat_dealer_program_requires_original_public_creature_subject(self):
        from dataclasses import replace
        from quorune.rules.event_damage_sources import combat_dealer_toughness_condition, combat_dealer_toughness_effect

        row = self.db.lookup(self.SIGNAL, fuzzy=False)
        options = {'capability_registry': self.registry, 'capability_profile': 'commander_review'}
        ir = compile_oracle_card(row, **options)
        self.assertEqual('exact', ir.status, ir.material_residuals)
        node, = ir.faces[0].nodes
        self.assertEqual(combat_dealer_toughness_condition(), node.event_condition)
        self.assertEqual(combat_dealer_toughness_effect(), node.effects[0])
        program = _compile_best_available_card_program_from_ir(self.db, row, ir, semantic_registry=SemanticRegistry(),
                                                              **options)
        bound = bind_card_program_runtime(program, capability_registry=self.registry, profile='commander_review')
        self.assertTrue(bound['strict_capability_ready'], bound['blockers'])
        for text in (self.TEXT.replace('combat damage', 'damage'), self.TEXT.replace('a player', 'an opponent'),
                     self.TEXT.replace('a creature you control', 'an artifact creature you control'),
                     self.TEXT.replace('a creature you control', 'a Scout you control'),
                     self.TEXT.replace('toughness', 'mana value')):
            with self.subTest(text=text):
                changed = compile_oracle_card(replace(row, oracle_text=text), **options)
                self.assertFalse(any('combat_dealer_toughness_life' in effect for face in changed.faces
                                     for node in face.nodes for effect in node.effects))

    def test_signed_native_dealer_toughness_preserves_the_legacy_wire(self):
        from dataclasses import replace
        from quorune.damage_source import DamageSourceSnapshot
        from quorune.event_damage_source_model import EventDamageSourceInformation

        source = DamageSourceSnapshot('envoy', 'fighter', 'fighter@1', 'A', 'A', 'battlefield', types=('creature',))
        legacy = EventDamageSourceInformation('damage.dealt', source, event_id='match:hit', dealt_amount=2, damaged_player='B')
        raw = legacy.to_dict()
        self.assertEqual(('schema_version', 'event', 'source_snapshot', 'event_id', 'received_amount',
                          'dealt_amount', 'damaged_player'), tuple(raw))
        self.assertEqual(raw, EventDamageSourceInformation.from_dict(raw).to_dict())
        current = replace(legacy, schema_version=2, dealer_toughness=-2)
        self.assertEqual(current, EventDamageSourceInformation.from_dict(current.to_dict()))
        for invalid in (raw | {'schema_version': 2}, raw | {'dealer_toughness': 7},
                        current.to_dict() | {'dealer_toughness': True}, current.to_dict() | {'dealt_amount': 0}):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                EventDamageSourceInformation.from_dict(invalid)

    def _combat_case(self, *, reenter=False, replay=True):
        from _quorune_rules_native import native_combat_dealer_occurrence
        from quorune.event_damage_source_model import EVENT_DAMAGE_SOURCE_CONTEXT, EventDamageSourceInformation

        game = self.session(933235 + int(reenter))
        source = self.add(game.engine, self.SIGNAL, ref='original-combat-observer')
        excluded = self.add(game.engine, self.SIGNAL, seat='D', ref='foreign-combat-observer')
        attacker = self.add(game.engine, self.CREATURE, ref='original-dealing-creature')
        attacker.acquired_control_turn_count = -1
        pump = self.add(game.engine, self.PUMP, zone='hand')
        bounce = self.add(game.engine, self.BOUNCE, seat='B', zone='hand')
        self.add(game.engine, 'Generic Bound Plains', ref='combat-pump-mana')
        self.add(game.engine, 'Generic Bound Plains', ref='combat-recast-mana')
        self.add(game.engine, 'Generic Bound Plains', seat='B', ref='combat-bounce-mana')
        for card in (source, excluded, attacker, pump, bounce):
            self.assert_closed(game, card)
        scenario.prepare_checkpoint(self, game)
        initial = {seat: player.life for seat, player in game.state.players.items()}
        self.attack(game, [(attacker, 'B')])
        self.until(game, lambda s: self.trigger_count(s, source) == 1)
        self.assertEqual(0, self.trigger_count(game, excluded))
        trigger = game.state.stack[-1]
        info = EventDamageSourceInformation.from_dict(trigger.context[EVENT_DAMAGE_SOURCE_CONTEXT])
        origin = info.source_snapshot.logical_object_id
        self.assertEqual(attacker.logical_object_id, origin)
        self.assertEqual(3, info.dealer_toughness)
        self.assertFalse(native_combat_dealer_occurrence(dict(trigger.context) | {'combat': False}, 'A',
                                                       'triggered_ability', info.schema_version))
        self.cast(game, 'A', pump, [attacker.ref])
        self.resolve_top(game)
        self.assertEqual(7, game.engine._numeric_stat(attacker.object_id, 'toughness'))
        if reenter:
            self.cast(game, 'B', bounce, [attacker.ref])
            self.resolve_top(game)
            returned = game.state.cards[attacker.object_id]
            self.assertEqual('hand', returned.zone)
            self.cast(game, 'A', returned)
            self.resolve_top(game)
            returned = game.state.cards[attacker.object_id]
            self.assertNotEqual(origin, returned.logical_object_id)
            self.assertEqual(3, game.engine._numeric_stat(attacker.object_id, 'toughness'))
            departure = EventDamageSourceInformation.from_dict(game.state.stack[-1].context[EVENT_DAMAGE_SOURCE_CONTEXT])
            self.assertEqual(origin, departure.source_snapshot.logical_object_id)
            self.assertEqual(7, departure.dealer_toughness)
        if replay:
            game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(initial['A'] + 7, game.state.players['A'].life,
                         'life follows the live or departing dealer and ignores a later incarnation')
        self.assertEqual(initial['B'] - 2, game.state.players['B'].life)
        self.assertEqual(initial['D'], game.state.players['D'].life)
        if replay:
            self.replay(game, load=True)

    def test_live_toughness_and_departure_lki_are_distinct_from_damage_or_reentry(self):
        for reenter in (False, True):
            with self.subTest(reenter=reenter):
                self._combat_case(reenter=reenter)

    def test_mutating_the_live_incarnation_decision_is_killed(self):
        with patch('quorune.rules.event_damage_sources.native_combat_dealer_is_live', return_value=False):
            with self.assertRaisesRegex(AssertionError, 'life follows the live or departing dealer'):
                self._combat_case(replay=False)


class EquippedAttackerPowerDamageTests(InheritedNativeFixture, unittest.TestCase):
    EQUIPMENT = 'Ferryblade Harness'
    ATTACKER = 'Ferryblade Scout'
    WARDEN = 'Avenor, Lantern Warden'
    PUMP = 'Updraft Hook'
    MOVE = 'Change the Rigging'
    RETREAT = 'Draw the Mooring'
    TEXT = ('Whenever equipped creature attacks, it deals damage equal to its power to the player or planeswalker '
            'it’s attacking.\nEquip {2}')

    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        folder = Path(cls.temporary.name)
        base = json.loads((ROOT/'tests/fixtures/bound-effect-program-cards.json').read_bytes())

        def row(index,name,kind,text,**extra):
            return {**base['cards'][0],'oracle_id':f'00000000-0000-4000-8000-{994275+index:012d}',
                    'name':name,'type_line':kind,'oracle_text':text,'mana_cost':'{W}','cmc':1,
                    'colors':['W'],'color_identity':['W'],'power':None,'toughness':None,'keywords':[],**extra}

        rows = [row(0,cls.EQUIPMENT,'Artifact — Equipment',cls.TEXT),
                row(1,cls.ATTACKER,'Creature — Scout','',power='2',toughness='4'),
                row(2,cls.WARDEN,'Legendary Planeswalker — Avenor','Flash',loyalty='7',keywords=['Flash']),
                row(3,cls.PUMP,'Instant','Target creature gets +3/+0 until end of turn.'),
                row(4,cls.MOVE,'Instant','Attach target Equipment to target creature.'),
                row(5,cls.RETREAT,'Instant',"Return target permanent to its owner's hand.")]
        fixture = folder / 'original-equipment-attacker-damage.json'
        fixture.write_text(json.dumps({**base,'cards':[*base['cards'][:2],*rows],'rulings':[]}),encoding='utf-8')
        path = folder / 'original-equipment-attacker-damage.sqlite3'
        build_fixture_database([fixture],path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = 'Generic Bound Commander'
        cls.deck = DeckDefinition('Original equipment and attacker power delivery',
                                  [DeckEntry(commander,1,'commander'),DeckEntry('Generic Bound Plains',30)],[commander])

    def _assert_closed_compiler(self):
        from quorune.rules.event_damage_sources import EQUIPPED_ATTACK_POWER_CAPABILITY, EQUIPPED_ATTACK_POWER_FIELD

        row = self.db.lookup(self.EQUIPMENT,fuzzy=False)
        options = {'capability_registry':self.registry,'capability_profile':'commander_review'}
        result = compile_oracle_card(row,**options)
        self.assertEqual('exact',result.status,result.material_residuals)
        node, = [node for node in result.faces[0].nodes if node.event == 'creature.attacks']
        self.assertIn(EQUIPPED_ATTACK_POWER_CAPABILITY,node.capability_dependencies)
        self.assertEqual(1,node.effects[0][EQUIPPED_ATTACK_POWER_FIELD])
        self.assertIsNone(node.target_schema)
        from quorune.rules.capabilities import CapabilityRegistry

        raw = read_capability_registry_document(ROOT/'quorune/rules/capability-registry.json')
        raw['capabilities'] = [entry for entry in raw['capabilities'] if entry['id'] != EQUIPPED_ATTACK_POWER_CAPABILITY]
        withheld = CapabilityRegistry(raw)
        withheld.mark_evidence_verified(self.registry.evidence_fingerprint)
        self.assertNotEqual('exact',compile_oracle_card(row,**(options|{'capability_registry':withheld})).status)
        for changed in (self.TEXT.replace('equipped creature','a creature you control'),
                        self.TEXT.replace('player or planeswalker','player or battle'),
                        self.TEXT.replace('its power','its toughness')):
            with self.subTest(text=changed):
                other = compile_oracle_card(replace(row,oracle_text=changed),**options)
                self.assertFalse(any(EQUIPPED_ATTACK_POWER_CAPABILITY in n.capability_dependencies
                                     for face in other.faces for n in face.nodes))

    def test_equipped_attack_power_is_closed_to_the_actual_defended_player_or_planeswalker(self):
        self._assert_closed_compiler()

    def test_mutating_the_native_equipped_attack_recognition_is_killed(self):
        with patch('_quorune_rules_native.native_equipped_attacker_damage_text',return_value=False):
            with self.assertRaises(AssertionError):
                self._assert_closed_compiler()

    def _attack_case(self, case):
        from quorune.attachments import attach_objects
        from quorune.event_damage_source_model import EVENT_DAMAGE_SOURCE_CONTEXT, EventDamageSourceInformation

        game = self.session(934275)
        equipment = self.add(game.engine,self.EQUIPMENT,ref='declaration-equipment')
        attacker = self.add(game.engine,self.ATTACKER,ref='original-equipment-attacker')
        attacker.acquired_control_turn_count = -1
        other = self.add(game.engine,self.ATTACKER,ref='later-equipped-object')
        walker = self.add(game.engine,self.WARDEN,seat='B',ref='original-defended-walker')
        walker.counters['loyalty'] = 7
        pump = self.add(game.engine,self.PUMP,zone='hand')
        move = self.add(game.engine,self.MOVE,zone='hand')
        retreat = self.add(game.engine,self.RETREAT,seat='B',zone='hand')
        for seat in ('A','B'):
            for i in range(3):
                self.add(game.engine,'Generic Bound Plains',seat=seat,ref=f'attack-damage-{seat}-mana-{i}')
        attach_objects(game.state.cards,equipment,attacker,source_timestamp=equipment.zone_timestamp,players=game.state.players)
        for card in (equipment,attacker,walker,pump,move,retreat):
            self.assert_closed(game,card)
        scenario.prepare_checkpoint(self, game)
        target = walker.ref if case in {'walker','walker-removed','walker-reentered'} else 'B'
        self.attack(game,[(attacker,target)])
        self.assertEqual(1,self.trigger_count(game,equipment))
        top = game.state.stack[-1]
        observation = EventDamageSourceInformation.from_dict(top.context[EVENT_DAMAGE_SOURCE_CONTEXT])
        self.assertEqual(attacker.logical_object_id,observation.source_snapshot.logical_object_id)
        self.assertEqual(2,observation.dealer_power)
        self.cast(game,'A',pump,[attacker.ref])
        self.resolve_top(game)
        if case == 'moved-equipment':
            self.cast(game,'A',move,[equipment.ref,other.ref])
            self.resolve_top(game)
            self.assertEqual(other.object_id,game.state.cards[equipment.object_id].attached_to)
        if case in {'walker-removed','walker-reentered','departed-attacker'}:
            removed = attacker if case == 'departed-attacker' else walker
            original = removed.logical_object_id
            self.cast(game,'B',retreat,[removed.ref])
            self.resolve_top(game)
            self.assertEqual('hand',game.state.cards[removed.object_id].zone)
            if case == 'walker-reentered':
                self.cast(game,'B',game.state.cards[removed.object_id])
                self.resolve_top(game)
                self.assertNotEqual(original,game.state.cards[removed.object_id].logical_object_id)
            elif case == 'departed-attacker':
                receipt = EventDamageSourceInformation.from_dict(game.state.stack[-1].context[EVENT_DAMAGE_SOURCE_CONTEXT])
                self.assertEqual(5,receipt.dealer_power)
        before = game.state.players['B'].life
        game = self.replay(game,load=True)
        self.assertIsNone(self.resolve(game))
        if case in {'moved-equipment','departed-attacker'}:
            self.assertEqual(before-5,game.state.players['B'].life)
        else:
            self.assertEqual(before,game.state.players['B'].life)
            current = game.state.cards[walker.object_id]
            self.assertEqual(2 if case == 'walker' else 7 if case == 'walker-reentered' else 0,
                             current.counters.get('loyalty',0))
        events = [event for event in game.state.turn_history.events
                  if event.kind in {'player_damaged','permanent_damaged'}]
        if case in {'moved-equipment','departed-attacker','walker'}:
            dealt, = events
            self.assertEqual(5,dealt.amount)
            self.assertEqual(observation.source_snapshot.logical_object_id,dealt.object_incarnation)
            self.assertNotIn('history:combat',dealt.types)
        else:
            self.assertEqual([],events)
        self.replay(game,load=True)

    def test_actual_attacker_ignores_new_attachment_and_stale_defender_incarnations(self):
        for case in ('moved-equipment','departed-attacker','walker','walker-removed','walker-reentered'):
            with self.subTest(case=case):
                self._attack_case(case)
