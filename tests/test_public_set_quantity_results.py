"""Existing resolution-locked recipients compose with independently owned amounts."""
import scenario_protocol_fixture as scenario
from quorune.rules.capabilities import read_capability_registry_document
import unittest
from quorune.oracle_ir import _reviewed_effect_template


class PublicSetQuantityCompilerTests(unittest.TestCase):
    def test_public_counts_keep_one_set_result_and_independent_keyword(self):
        for text,coefficient,keyword in (
                ('All creatures get -1/-1 until end of turn for each Swamp you control.',-1,None),
                ('Until end of turn, creatures you control gain trample and get +1/+1 for each basic land type among lands you control.',1,'Trample'),
                ('Other creatures you control get +2/+2 until end of turn for each creature card in your graveyard.',2,None)):
            with self.subTest(text=text):
                template,effects,target,mechanics=_reviewed_effect_template(text,card_name='Quantity Set Fixture')
                self.assertIsNotNone(template);self.assertIsNone(target);self.assertEqual(1,len(effects))
                effect=effects[0];self.assertEqual('modify_all_matching_permanents_until_end_of_turn',effect['op'])
                for field in ('power','toughness'):
                    self.assertEqual('public_query_effect_amount',effect[field]['kind'])
                    self.assertEqual(coefficient,effect[field]['coefficient'])
                self.assertEqual([] if keyword is None else [keyword],effect.get('keywords',[]))

    def test_source_counter_results_keep_scalar_origin_and_each_field_coefficient(self):
        for text,power,toughness in (
                ('Until end of turn, other Elves you control gain vigilance and get +1/+1 for each +1/+1 counter on Quantity Set Fixture.',1,1),
                ('Target creature gets +2/-1 until end of turn for each lore counter on this artifact.',2,-1)):
            with self.subTest(text=text):
                template,effects,target,mechanics=_reviewed_effect_template(text,card_name='Quantity Set Fixture')
                self.assertIsNotNone(template)
                effect=next(row for row in effects if isinstance(row.get('power'),dict))
                for field,coefficient in (('power',power),('toughness',toughness)):
                    self.assertEqual('scalar_effect_amount',effect[field]['kind'])
                    self.assertEqual('source_characteristic',effect[field]['origin'])
                    self.assertEqual(coefficient,effect[field]['coefficient'])
                self.assertIn('scalar-effect-amount',mechanics)

    def test_unrepresented_counter_references_and_public_sets_stay_closed(self):
        for text in (
                'All creatures get -1/-1 until end of turn for each secret you remember.',
                'All creatures get -1/-1 until end of turn for each Swamp you control if you won the game.',
                'Until end of turn, creatures you control gain rewrite history and get +1/+1 for each land you control.',
                'Other creatures you control get +1/+1 until end of turn for each lore counter on that creature.',
                'All creatures get +1/+1 until your next turn for each land you control.'):
            with self.subTest(text=text):self.assertIsNone(_reviewed_effect_template(text,card_name='Quantity Set Fixture')[0])

    def test_source_counter_binding_distinguishes_coefficients_and_retains_zero_field(self):
        def result(stats):
            text=f'Target creature gets {stats} until end of turn for each lore counter on this artifact.'
            return _reviewed_effect_template(text,card_name='Quantity Set Fixture')[1][0]
        single=result('+1/+0');double=result('+2/+0')
        self.assertEqual(0,single['toughness']);self.assertEqual(0,double['toughness'])
        self.assertEqual(1,single['power']['coefficient']);self.assertEqual(2,double['power']['coefficient'])
        self.assertNotEqual(single['power']['binding_id'],double['power']['binding_id'])

    def test_existing_declared_source_counter_definition_keeps_its_owner_and_terminates(self):
        template,effects,target,mechanics=_reviewed_effect_template(
            'Target creature gets +X/+X until end of turn, where X is the number of lore counters on Fixture for each.',
            card_name='Fixture for each')
        self.assertIsNotNone(template);self.assertEqual('lore',effects[0]['power']['counter_name'])
        self.assertEqual('scalar_effect_amount',effects[0]['power']['kind'])

    def test_existing_declared_global_keeps_one_instruction_scoped_amount(self):
        for subject in ('Creatures you control','Each creature you control'):
            text=f'{subject} get +X/+X until end of turn, where X is the number of creatures you control.'
            template,effects,target,mechanics=_reviewed_effect_template(text,card_name='Quantity Set Fixture')
            self.assertIsNotNone(template);self.assertEqual(1,len(effects))
            effect=effects[0];self.assertEqual('modify_all_matching_permanents_until_end_of_turn',effect['op'])
            self.assertEqual(2,effect['power']['schema_version']);self.assertTrue(effect['power']['binding_id'])
            self.assertEqual(effect['power']['binding_id'],effect['toughness']['binding_id'])

    def test_amount_and_public_recipient_owners_are_independently_required(self):
        import json,copy
        from common import ROOT
        from test_public_query_effect_amounts import query_amount_record,_NoRulingsDatabase
        from quorune.card_programs import compile_card_program,bind_card_program_runtime
        from capability_evidence_support import build_verified_capability_registry
        from quorune.rules.capabilities import load_default_capability_registry
        from quorune.rules.evidence_storage import read_evidence_document
        from scripts.update_capability_evidence import discover_tests
        texts=(('All creatures get -1/-1 until end of turn for each Swamp you control.',
            'quantity_expression.public_query_effect_amount'),
            ('All creatures get -1/-1 until end of turn for each Swamp you control.',
            'continuous.resolution.fixed_characteristics_until_end_of_turn'),
            ('Other Elves you control get +1/+1 until end of turn for each lore counter on this artifact.',
            'quantity_expression.scalar_effect_amount'))
        raw=read_capability_registry_document(ROOT/'quorune/rules/capability-registry.json')
        declarations=read_evidence_document(ROOT/'platform/capability-evidence-declarations.json')
        known=set(discover_tests(ROOT).values());registry=load_default_capability_registry()
        for index,(text,cap) in enumerate(texts):
            with self.subTest(capability=cap):
                record=query_amount_record(text,suffix=365211200+index)
                program=compile_card_program(_NoRulingsDatabase(),record,capability_registry=registry,
                    capability_profile='commander_review',trust_level='trusted')
                self.assertTrue(bind_card_program_runtime(program,capability_registry=registry,profile='commander_review')['strict_capability_ready'])
                changed=copy.deepcopy(raw);next(row for row in changed['capabilities'] if row['id']==cap).update(status='blocked',blockers=['owner withdrawn'])
                blocked = build_verified_capability_registry(changed, declaration_source=declarations, discovered_test_ids=known)
                provisional=compile_card_program(_NoRulingsDatabase(),record,capability_registry=blocked,
                    capability_profile='commander_review',trust_level='provisional')
                self.assertFalse(bind_card_program_runtime(provisional,capability_registry=blocked,profile='commander_review')['strict_capability_ready'])

    def test_dropping_set_projection_source_counter_adapter_or_coefficient_is_killed(self):
        from unittest.mock import patch
        from quorune.compiler import public_query_effect_amounts as public
        from quorune.compiler import source_counter_modifiers as scalar
        def killed(method,changes):
            case=type(self)(method);baseline=unittest.TestResult();case.run(baseline)
            self.assertTrue(baseline.wasSuccessful())
            with changes:
                result=unittest.TestResult();case.run(result)
            self.assertFalse(result.wasSuccessful());self.assertFalse(result.errors)
        killed('test_public_counts_keep_one_set_result_and_independent_keyword',patch.object(public,'_CHARACTERISTIC_RESULT_OPERATIONS',
            public._CHARACTERISTIC_RESULT_OPERATIONS-{'modify_all_matching_permanents_until_end_of_turn'}))
        killed('test_source_counter_results_keep_scalar_origin_and_each_field_coefficient',patch.object(scalar,'source_counter_modifier_template',return_value=None))
        original=scalar.replace
        killed('test_source_counter_results_keep_scalar_origin_and_each_field_coefficient',patch.object(scalar,'replace',
            side_effect=lambda spec,**changes:original(spec,**{**changes,'coefficient':spec.coefficient})))


import json,tempfile
from pathlib import Path
from common import ROOT, resolve_pinned_card_db
from inherited_composition_fixture import InheritedNativeFixture
from native_database_fixture import native_database_teardown
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition,DeckEntry
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database


class PublicSetQuantityNativeTests(InheritedNativeFixture,unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary=tempfile.TemporaryDirectory();path=Path(cls.temporary.name)/'public-set-quantity.sqlite3'
        build_fixture_database([ROOT/'tests/fixtures/bound-effect-program-cards.json',ROOT/'tests/fixtures/public-set-quantity-cards.json'],path)
        cls.db=CardDatabase(path);cls.registry=load_default_capability_registry()
        cls.deck=DeckDefinition('Public set quantities',[DeckEntry('Isamaru, Hound of Konda',1,'commander'),DeckEntry('Generic Bound Plains',20)],['Isamaru, Hound of Konda'])

    def stats(self,s,card):
        return tuple(s.engine._numeric_stat(card.object_id,field) for field in ('power','toughness'))

    def keywords(self,s,card):return {word.casefold() for word in s.engine._combat_keywords(s.state.cards[card.object_id])}

    def load_pending(self,s):
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/'quantity-pending';s.save(path);loaded=type(s).load(self.db,path)
            self.assertEqual(authoritative_state_hash(s.state),authoritative_state_hash(loaded.state));return loaded

    def trim(self,s):
        for oid in list(s.state.players['A'].zones['hand']):s.engine.move_card(oid,'library',log=False)

    def test_actual_tromp_locks_resolved_quantity_recipients_and_keywords_through_combat_and_cleanup(self):
        s=self.session(111400401);self.trim(s)
        bear=self.add(s.engine,'Grizzly Bears');elf=self.add(s.engine,'Llanowar Elves')
        blocker=self.add(s.engine,'Grizzly Bears',seat='B',ref='tromp-blocker')
        self.add(s.engine,'Forest');island=self.add(s.engine,'Island')
        tromp=self.add(s.engine,'Tromp the Domains',zone='hand');later=self.add(s.engine,'Raise the Alarm',zone='hand')
        bounce=self.add(s.engine,'Boomerang',seat='B',zone='hand');private=self.add(s.engine,'Counterspell',seat='C',zone='hand')
        for card in (tromp,later,bounce):self.assert_closed(s,card)
        s.state.players['B'].mana_pool.update({'U':2});self.prepare(s,mana={'C':6,'G':1,'W':1});self.checkpoint(s)
        self.cast(s,'A',tromp);self.cast(s,'B',bounce,[island.ref]);self.resolve_top(s)
        self.assertEqual('hand',s.state.cards[island.object_id].zone);s=self.load_pending(s)
        self.assertIsNone(self.resolve(s));self.assertEqual((3,3),self.stats(s,bear));self.assertEqual((2,2),self.stats(s,elf))
        self.assertIn('trample',self.keywords(s,bear));self.assertIn('trample',self.keywords(s,elf))
        self.cast(s,'A',later);self.assertIsNone(self.resolve(s))
        tokens=[card for card in s.state.cards.values() if card.zone=='battlefield' and card.is_token and card.controller=='A']
        self.assertEqual(2,len(tokens))
        for token in tokens:self.assertEqual((1,1),self.stats(s,token));self.assertNotIn('trample',self.keywords(s,token))
        self.attack(s,[(s.state.cards[bear.object_id],'B'),(s.state.cards[elf.object_id],'C')])
        self.until(s,lambda game:game.state.pending_decision is not None and game.state.pending_decision.kind=='combat.blockers')
        accepted=s.act('pilot:B',{'action_id':'block','blocks':{blocker.ref:bear.ref}});self.assertTrue(accepted.ok,accepted.summary)
        self.until(s,lambda game:game.state.pending_decision is not None and game.state.pending_decision.kind=='combat.damage')
        command={'action_id':'assign_damage','assignments':[{'source':bear.ref,'target':blocker.ref,'amount':2},
            {'source':bear.ref,'target':'B','amount':1},{'source':elf.ref,'target':'C','amount':2}]}
        before=authoritative_state_hash(s.state);self.assertFalse(s.act('pilot:D',command).ok);self.assertEqual(before,authoritative_state_hash(s.state))
        accepted=s.act('pilot:A',command);self.assertTrue(accepted.ok,accepted.summary)
        self.until(s,lambda game:game.state.phase=='postcombat_main')
        self.assertEqual([40,39,38,40],[s.state.players[seat].life for seat in 'ABCD'])
        self.assertEqual('graveyard',s.state.cards[blocker.object_id].zone)
        self.until(s,lambda game:game.state.active_player=='B' and game.state.phase=='precombat_main')
        self.assertEqual((2,2),self.stats(s,bear));self.assertEqual((1,1),self.stats(s,elf));self.assertNotIn('trample',self.keywords(s,bear))
        for seat in 'ABD':self.assertNotIn(private.ref,json.dumps(s.packet('pilot:'+seat,full=True)))
        self.replay(s)

    def test_actual_zero_domain_keeps_keyword_grant_independent_from_numeric_zero(self):
        s=self.session(111400402);bear=self.add(s.engine,'Grizzly Bears');self.add(s.engine,'Wastes')
        tromp=self.add(s.engine,'Tromp the Domains',zone='hand');self.assert_closed(s,tromp)
        self.prepare(s,mana={'C':5,'G':1});self.checkpoint(s);self.cast(s,'A',tromp);self.assertIsNone(self.resolve(s))
        self.assertEqual((2,2),self.stats(s,bear));self.assertIn('trample',self.keywords(s,bear));self.replay(s)

    def test_actual_mutilate_simultaneous_deaths_preserve_triggers_and_later_spirit_is_not_affected(self):
        s=self.session(111400403);self.trim(s)
        bear=self.add(s.engine,'Grizzly Bears');other=self.add(s.engine,'Grizzly Bears',seat='C',ref='mutilate-other')
        traveler=self.add(s.engine,'Doomed Traveler',seat='B');celebrant=self.add(s.engine,'Cruel Celebrant',seat='B')
        survivor=self.add(s.engine,'Loxodon Smiter',seat='D')
        self.add(s.engine,'Swamp',ref='mutilate-swamp-one');self.add(s.engine,'Swamp',ref='mutilate-swamp-two')
        spell=self.add(s.engine,'Mutilate',zone='hand')
        for card in (spell,traveler,celebrant):self.assert_closed(s,card)
        self.prepare(s,mana={'C':2,'B':2});self.checkpoint(s);self.cast(s,'A',spell)
        self.until(s,lambda game:not game.state.stack and game.state.pending_decision is not None and game.state.pending_decision.kind=='priority')
        for card in (bear,other,traveler,celebrant):self.assertEqual('graveyard',s.state.cards[card.object_id].zone)
        self.assertEqual((2,2),self.stats(s,survivor));self.assertEqual([38,42,38,38],[s.state.players[seat].life for seat in 'ABCD'])
        tokens=[card for card in s.state.cards.values() if card.is_token and card.zone=='battlefield']
        self.assertEqual(1,len(tokens));self.assertEqual('B',tokens[0].controller);self.assertEqual((1,1),self.stats(s,tokens[0]))
        self.assertIn('flying',self.keywords(s,tokens[0]));self.replay(s)

    def test_actual_haldir_and_scroll_read_source_counters_after_responses_and_keep_resolved_results(self):
        s=self.session(111400404);self.trim(s)
        haldir=self.add(s.engine,'Haldir, Lórien Lieutenant');haldir.counters['+1/+1']=1
        scroll=self.add(s.engine,'Scroll of the Masters');elf=self.add(s.engine,'Elvish Visionary');bear=self.add(s.engine,'Grizzly Bears')
        for index in range(4):self.add(s.engine,'Forest',ref=f'source-counter-forest-{index}')
        first=self.add(s.engine,'Snakeskin Veil',zone='hand',ref='source-counter-first-veil')
        last=self.add(s.engine,'Snakeskin Veil',zone='hand',ref='source-counter-last-veil')
        growth=self.add(s.engine,'Giant Growth',zone='hand');private=self.add(s.engine,'Counterspell',seat='C',zone='hand')
        for card in (haldir,scroll,first,growth):self.assert_closed(s,card)
        self.prepare(s,mana={'C':8,'G':4});self.checkpoint(s)
        def activate(card,targets=()):
            self.priority(s,'A');rows=s.packet('pilot:A',full=True)['decision']['ctx']['legal']['actions']
            row=next(row for row in rows if row['id'].startswith('activate:') and card.ref in row['id'])
            command={'action_id':row['id'],'targets':list(targets),'pay':'auto'};before=authoritative_state_hash(s.state)
            self.assertFalse(s.act('pilot:D',command).ok);self.assertEqual(before,authoritative_state_hash(s.state))
            accepted=s.act('pilot:A',command);self.assertTrue(accepted.ok,accepted.summary)
        activate(haldir);self.cast(s,'A',first,[haldir.ref]);self.assertIsNone(self.resolve(s))
        self.assertEqual((2,2),self.stats(s,haldir));self.assertEqual((3,3),self.stats(s,elf));self.assertEqual((2,2),self.stats(s,bear))
        self.assertIn('vigilance',self.keywords(s,elf));self.assertEqual(1,s.state.cards[scroll.object_id].counters.get('lore'))
        activate(scroll,[bear.ref]);self.cast(s,'A',growth,[elf.ref]);self.resolve_top(s);s=self.load_pending(s)
        self.assertIsNone(self.resolve(s))
        self.assertEqual(2,s.state.cards[scroll.object_id].counters.get('lore'));self.assertEqual((4,4),self.stats(s,bear))
        self.cast(s,'A',last,[haldir.ref]);self.assertIsNone(self.resolve(s))
        self.assertEqual(3,s.state.cards[scroll.object_id].counters.get('lore'));self.assertEqual((3,3),self.stats(s,haldir))
        self.assertEqual((6,6),self.stats(s,elf));self.assertEqual((4,4),self.stats(s,bear))
        self.attack(s,[(s.state.cards[elf.object_id],'C'),(s.state.cards[bear.object_id],'B')]);self.assertFalse(s.state.cards[elf.object_id].tapped)
        self.until(s,lambda game:game.state.phase=='postcombat_main');self.assertEqual([40,36,34,40],[s.state.players[seat].life for seat in 'ABCD'])
        for seat in 'ABD':self.assertNotIn(private.ref,json.dumps(s.packet('pilot:'+seat,full=True)))
        self.replay(s)




class ResolutionLockedSetTests(InheritedNativeFixture, unittest.TestCase):
    """CR 608.2h, 611.2c and 613.4c. The counted and affected sets differ."""

    oracle_id = "bb203cf5-1545-43c7-8278-3720616c22f4"
    stats = PublicSetQuantityNativeTests.stats
    keywords = PublicSetQuantityNativeTests.keywords
    trim = PublicSetQuantityNativeTests.trim

    @classmethod
    def setUpClass(cls):
        cls.db = CardDatabase(resolve_pinned_card_db())
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Resolution quantities", [
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 30),
        ], ["Isamaru, Hound of Konda"])

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def _prepare_sweep(self, game, **extra):
        spell = self.add(game.engine, "Battle of Wolf 359", zone="hand")
        self.assertEqual(self.oracle_id, spell.oracle_id)
        self.assert_closed(game, spell)
        program, = game.engine.semantics.programs_for_oracle(spell.oracle_id)
        self.assertTrue(game.engine.semantic_program_is_current_trusted(program))
        self.assertIsNone(program.target_schema)
        self.prepare(game, mana={"B": 2, "C": 3, **extra})
        self.checkpoint(game)
        return spell

    def test_wolf_original(self):
        from quorune.characteristic_fragments import CharacteristicQuantityScope, CharacteristicQuantitySpec
        from quorune.object_predicate import ObjectQuerySpec
        from quorune.query_effect_amount_model import PublicQueryAmountSpec

        card = self.db.by_oracle_id(self.oracle_id)
        self.assertEqual("{3}{B}{B}", card.mana_cost)
        self.assertEqual(
            "All nonartifact creatures get -X/-X until end of turn, "
            "where X is the number of artifact creatures you control.", card.oracle_text,
        )
        for capability in (
            "quantity_expression.declared_effect_amount",
            "quantity_expression.public_query_effect_amount",
            "continuous.resolution.fixed_characteristics_until_end_of_turn",
        ):
            with self.subTest(withdrawn=capability):
                ir = self.assert_shared_capability_required(self.oracle_id, capability)
        node, = ir.faces[0].nodes
        self.assertTrue(node.lowerable)
        effect, = node.effects
        self.assertEqual("modify_all_matching_permanents_until_end_of_turn", effect["op"])
        self.assertEqual(
            ObjectQuerySpec(zones=("battlefield",), types_all=("creature",), excluded_types=("artifact",)),
            ObjectQuerySpec.from_dict(effect["predicate"]),
        )
        amount = PublicQueryAmountSpec.from_dict(effect["power"])
        self.assertEqual(amount, PublicQueryAmountSpec.from_dict(effect["toughness"]))
        self.assertTrue(amount.binding_id)
        self.assertEqual(-1, amount.coefficient)
        self.assertEqual(
            CharacteristicQuantitySpec(
                scope=CharacteristicQuantityScope.CONTROLLER_ZONE,
                query=ObjectQuerySpec(zones=("battlefield",), types_all=("artifact", "creature")),
            ),
            amount.quantity,
        )
        for changed in (
            card.oracle_text.replace(" until end of turn", ""),
            card.oracle_text.replace("until end of turn", "until your next upkeep"),
            card.oracle_text.replace("artifact creatures you control", "cards in target player's hand that are red"),
        ):
            with self.subTest(unsupported=changed):
                self.assertIsNone(_reviewed_effect_template(changed, card_name="Quantity Boundary")[0])

        game = self.session(359001)
        bear = self.add(game.engine, "Grizzly Bears")
        spell = self._prepare_sweep(game)
        offer = self.action(game, "A", spell)
        self.assertFalse(offer.get("target_schema"))
        before = authoritative_state_hash(game.state)
        for seat, targets in (("B", []), ("A", [bear.ref])):
            scenario.rejected_action(self, game.act, f"pilot:{seat}", {
                "action_id": offer["id"], "targets": targets, "pay": "auto",
            })
            self.assertEqual(before, authoritative_state_hash(game.state))
        self.cast(game, "A", spell)
        self.assertFalse(game.state.stack[-1].targets)
        self.assertFalse(any(game.state.players["A"].mana_pool.values()))
        self.assertIsNone(self.resolve(game))
        self.assertEqual((2, 2), self.stats(game, bear))
        self.replay(game)

    def test_wolf_response(self):
        for respond in (False, True):
            with self.subTest(shatter_before_resolution=respond):
                game = self.session(359002)
                memnite = self.add(game.engine, "Memnite")
                thopter = self.add(game.engine, "Ornithopter")
                ring = self.add(game.engine, "Sol Ring")
                wurm = self.add(game.engine, "Craw Wurm")
                myr = self.add(game.engine, "Darksteel Myr", seat="B")
                bear = self.add(game.engine, "Grizzly Bears", seat="B")
                response = self.add(game.engine, "Shatter", seat="B", zone="hand")
                game.state.players["B"].mana_pool.update({"R": 1, "C": 1})
                spell = self._prepare_sweep(game)
                self.assertNotIn(response.ref, str(game.packet("pilot:A", full=True)))
                self.cast(game, "A", spell)
                if respond:
                    self.cast(game, "B", response, [memnite.ref])
                    self.resolve_top(game)
                    self.assertEqual("graveyard", game.state.cards[memnite.object_id].zone)
                self.assertEqual((6, 4), self.stats(game, wurm))
                game = self.replay(game, load=True)
                self.assertIsNone(self.resolve(game))
                self.assertEqual((5, 3) if respond else (4, 2), self.stats(game, wurm))
                self.assertEqual("battlefield" if respond else "graveyard", game.state.cards[bear.object_id].zone)
                if respond:
                    self.assertEqual((1, 1), self.stats(game, bear))
                else:
                    self.assertEqual((1, 1), self.stats(game, memnite))
                self.assertEqual((0, 2), self.stats(game, thopter))
                self.assertEqual((0, 1), self.stats(game, myr))
                self.assertEqual("battlefield", game.state.cards[ring.object_id].zone)
                self.replay(game)

    def test_wolf_duration(self):
        game = self.session(359003)
        self.trim(game)
        contributor = self.add(game.engine, "Memnite")
        wurm = self.add(game.engine, "Craw Wurm")
        bear = self.add(game.engine, "Grizzly Bears", seat="B")
        later = self.add(game.engine, "Llanowar Elves", zone="hand")
        blink = self.add(game.engine, "Cloudshift", zone="hand")
        remove = self.add(game.engine, "Shatter", seat="B", zone="hand")
        game.state.players["B"].mana_pool.update({"R": 1, "C": 1})
        spell = self._prepare_sweep(game, G=1, W=1)
        self.cast(game, "A", spell)
        self.assertIsNone(self.resolve(game))
        self.assertEqual((5, 3), self.stats(game, wurm))
        self.cast(game, "B", remove, [contributor.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual("graveyard", game.state.cards[contributor.object_id].zone)
        self.assertEqual((5, 3), self.stats(game, wurm))
        self.cast(game, "A", later)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("battlefield", game.state.cards[later.object_id].zone)
        self.assertEqual((1, 1), self.stats(game, later))
        prior = game.state.cards[wurm.object_id].logical_object_id
        self.cast(game, "A", blink, [wurm.ref])
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertNotEqual(prior, game.state.cards[wurm.object_id].logical_object_id)
        self.assertEqual((6, 4), self.stats(game, wurm))
        self.until(game, lambda s: s.state.phase == "postcombat_main")
        self.assertEqual((1, 1), self.stats(game, bear))
        self.until(game, lambda s: s.state.active_player == "B" and s.state.phase == "precombat_main")
        self.assertEqual((2, 2), self.stats(game, bear))
        self.replay(game)

    def test_wolf_zero(self):
        game = self.session(359004)
        self.add(game.engine, "Sol Ring")
        self.add(game.engine, "Ornithopter", seat="C")
        bear = self.add(game.engine, "Grizzly Bears", seat="B")
        later = self.add(game.engine, "Memnite", zone="hand")
        spell = self._prepare_sweep(game)
        self.cast(game, "A", spell)
        self.assertIsNone(self.resolve(game))
        self.assertEqual((2, 2), self.stats(game, bear))
        self.cast(game, "A", later)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("battlefield", game.state.cards[later.object_id].zone)
        self.assertEqual((2, 2), self.stats(game, bear))
        self.replay(game)

    def test_wolf_omitting_negative_scaling_changes_deaths_then_restores_through_cleanup(self):
        from unittest.mock import patch
        from quorune.semantic_runtime import values

        game = self.session(359006)
        self.trim(game)
        artifact = self.add(game.engine, "Memnite")
        self.add(game.engine, "Ornithopter")
        bear = self.add(game.engine, "Grizzly Bears", seat="B")
        survivor = self.add(game.engine, "Craw Wurm")
        spell = self._prepare_sweep(game)
        self.cast(game, "A", spell)
        pending, = game.state.stack
        self.assertEqual(spell.object_id, pending.card_object_id)
        omitted = self.replay(game, load=True)
        restored = self.replay(game, load=True)

        def resolve_sweep(session):
            self.assertIsNone(self.resolve(session))
            self.assertEqual("graveyard", session.state.cards[spell.object_id].zone)
            self.assertEqual((1, 1), self.stats(session, artifact))
            return self.stats(session, survivor), session.state.cards[bear.object_id].zone

        def through_cleanup(session):
            self.until(session, lambda s: s.state.phase == "postcombat_main")
            before = self.stats(session, survivor)
            self.until(session, lambda s: s.state.active_player == "B" and s.state.phase == "precombat_main")
            self.assertEqual((6, 4), self.stats(session, survivor))
            return before, session.state.cards[bear.object_id].zone

        expected = ((4, 2), "graveyard")
        self.assertEqual(expected, resolve_sweep(game))
        self.assertEqual(expected, through_cleanup(game))
        original = values.resolve_public_query_amount
        reached = []

        def omit_minus(host, value, item, **kwargs):
            # Keep the actual count, binding and recipients. Lose only Wolf's negative sign.
            if item.ref == pending.ref and value.get("coefficient") == -1:
                reached.append(value["binding_id"])
                value = {**value, "coefficient": 1}
            return original(host, value, item, **kwargs)

        with patch.object(values, "resolve_public_query_amount", omit_minus):
            self.assertEqual(((8, 6), "battlefield"), resolve_sweep(omitted))
        self.assertTrue(reached)
        self.assertEqual(1, len(set(reached)))
        self.assertEqual((4, 4), self.stats(omitted, bear))
        self.assertEqual(((8, 6), "battlefield"), through_cleanup(omitted))
        self.assertEqual((2, 2), self.stats(omitted, bear))

        self.assertIs(values.resolve_public_query_amount, original)
        self.assertEqual(expected, resolve_sweep(restored))
        self.assertEqual(expected, through_cleanup(restored))
        self.assertEqual(authoritative_state_hash(game.state), authoritative_state_hash(restored.state))
        self.replay(restored, load=True)

    def test_wolf_verified_shared_authority_withdrawals_block_whole_card_binding(self):
        from copy import deepcopy
        from capability_evidence_support import build_verified_capability_registry
        from quorune.card_programs import bind_card_program_runtime
        from quorune.card_programs.adapters import compile_best_available_card_program
        from quorune.semantics import SemanticRegistry
        from quorune.oracle_ir import compile_oracle_card
        from quorune.rules.evidence_storage import read_evidence_document
        from scripts.update_capability_evidence import discover_tests

        card = self.db.by_oracle_id(self.oracle_id)
        profile = "commander_review"
        raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        declarations = read_evidence_document(ROOT / "platform/capability-evidence-declarations.json")
        known = set(discover_tests(ROOT).values())

        def strict(registry):
            program = compile_best_available_card_program(
                self.db, card, semantic_registry=SemanticRegistry(),
                capability_registry=registry, capability_profile=profile,
            )
            return bind_card_program_runtime(program, capability_registry=registry,
                                             profile=profile)["strict_capability_ready"]

        self.assertTrue(strict(self.registry))
        for owner in ("quantity_expression.declared_effect_amount",
                      "quantity_expression.public_query_effect_amount",
                      "continuous.resolution.fixed_characteristics_until_end_of_turn"):
            with self.subTest(withdrawn=owner):
                changed = deepcopy(raw)
                row = next(r for r in changed["capabilities"] if r["id"] == owner)
                self.assertEqual("trusted", row["status"])
                row.update(status="blocked", blockers=["One signed set-effect authority withdrawn"],
                           dependency_fail_closed_status="not_run")
                denied = build_verified_capability_registry(
                    changed, declaration_source=declarations, discovered_test_ids=known,
                )
                ir = compile_oracle_card(card, capability_registry=denied, capability_profile=profile)
                blockers = {b for residual in ir.material_residuals for b in residual.blockers}
                self.assertNotEqual("exact", ir.status)
                self.assertIn(f"capability:status:{owner}:blocked", blockers)
                self.assertFalse(any("evidence_index:unverified" in b for b in blockers), blockers)
                self.assertFalse(strict(denied))
        self.assertTrue(strict(self.registry))

    def test_wolf_sba(self):
        game = self.session(359005)
        self.add(game.engine, "Memnite")
        self.add(game.engine, "Ornithopter")
        first = self.add(game.engine, "Grizzly Bears", seat="B", ref="first-bear")
        second = self.add(game.engine, "Grizzly Bears", seat="C", ref="second-bear")
        traveler = self.add(game.engine, "Doomed Traveler", seat="D")
        survivor = self.add(game.engine, "Craw Wurm")
        aura = self.add(game.engine, "Indestructibility", zone="hand")
        spell = self._prepare_sweep(game, C=6, W=1)
        self.cast(game, "A", aura, [first.ref])
        self.assertIsNone(self.resolve(game))
        self.assertIn("indestructible", self.keywords(game, first))
        self.cast(game, "A", spell)
        self.resolve_top(game)
        # CR 704.5f puts even the indestructible creature in its graveyard.
        # The death trigger gets priority only after the whole spell and SBAs.
        for card in (first, second, traveler, spell, aura):
            self.assertIn(card.object_id, game.state.players[card.owner].zones["graveyard"])
        self.assertEqual((4, 2), self.stats(game, survivor))
        trigger, = game.state.stack
        self.assertEqual(("D", traveler.object_id), (trigger.controller, trigger.source_object_id))
        self.assertIsNone(self.resolve(game))
        spirit, = (c for c in game.state.cards.values() if c.is_token and c.zone == "battlefield")
        self.assertEqual("D", spirit.controller)
        self.assertEqual((1, 1), self.stats(game, spirit))
        self.replay(game)


class TappedArtifactCreatureUnionQuantityTests(InheritedNativeFixture, unittest.TestCase):
    OBSERVER = 'Tidemill Musterer'
    ARTIFACT = 'Tidemill Wheel'
    DUAL = 'Giltwood Scout'
    CREATURE = 'Moorline Scout'
    RESPONSE = 'Hold the Line'
    TEXT = ('Haste\nWhenever this creature enters or attacks, create X 1/1 white Scout creature tokens, '
            'where X is the number of tapped artifacts and/or creatures you control.')

    @classmethod
    def setUpClass(cls):
        import json
        from pathlib import Path
        import tempfile
        from common import ROOT
        from quorune.carddb import CardDatabase
        from quorune.deck import DeckDefinition, DeckEntry
        from quorune.rules.capabilities import load_default_capability_registry
        from scripts.build_test_database import build_fixture_database

        cls.temporary = tempfile.TemporaryDirectory()
        folder = Path(cls.temporary.name)
        base = json.loads((ROOT/'tests/fixtures/bound-effect-program-cards.json').read_bytes())

        def row(index,name,kind,text,keywords=()):
            creature = 'Creature' in kind
            return {**base['cards'][0],'oracle_id':f'00000000-0000-4000-8000-{995270+index:012d}',
                    'name':name,'type_line':kind,'oracle_text':text,'mana_cost':'{W}','cmc':1,
                    'colors':['W'],'color_identity':['W'],'power':'2' if creature else None,
                    'toughness':'3' if creature else None,'keywords':list(keywords)}

        rows = [row(0,cls.OBSERVER,'Creature — Scout',cls.TEXT,('Haste',)),row(1,cls.ARTIFACT,'Artifact',''),
                row(2,cls.DUAL,'Artifact Creature — Scout',''),row(3,cls.CREATURE,'Creature — Scout',''),
                row(4,cls.RESPONSE,'Instant','Tap target creature.')]
        fixture = folder/'original-tapped-union-quantity.json'
        fixture.write_text(json.dumps({**base,'cards':[*base['cards'][:2],*rows],'rulings':[]}),encoding='utf-8')
        path = folder/'original-tapped-union-quantity.sqlite3'
        build_fixture_database([fixture],path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = 'Generic Bound Commander'
        cls.deck = DeckDefinition('Independent tapped artifact-creature union',
                                  [DeckEntry(commander,1,'commander'),DeckEntry('Generic Bound Plains',30)],[commander])

    def test_union_shape_uses_existing_live_quantity_and_keeps_v1(self):
        from dataclasses import replace
        from quorune.oracle_ir import compile_oracle_card
        from quorune.compiler.live_battlefield_quantities import resolution_quantity
        from quorune.live_battlefield_quantity_model import LiveBattlefieldQuantitySpec
        from quorune.object_predicate import ObjectQuerySpec

        relation = resolution_quantity('tapped artifacts and/or creatures you control',source_name=self.OBSERVER)
        self.assertEqual(LiveBattlefieldQuantitySpec('source_controller',ObjectQuerySpec(
            zones=('battlefield',),types_any=('artifact','creature'),tapped=True)),relation)
        record = self.db.lookup(self.OBSERVER,fuzzy=False)
        options = {'capability_registry':self.registry,'capability_profile':'commander_review'}
        ir = compile_oracle_card(record,**options)
        self.assertEqual('exact',ir.status,ir.material_residuals)
        result, = [node for node in ir.faces[0].nodes if any(effect.get('op')=='create_token' for effect in node.effects)]
        self.assertEqual(1,result.effects[0]['quantity']['quantity']['schema_version'])
        self.assertIsNone(result.target_schema)
        for text in (self.TEXT.replace('and/or','and then'),self.TEXT.replace('tapped artifacts and/or creatures',
                         'tapped artifacts and/or cards in your hand')):
            with self.subTest(text=text):
                self.assertNotEqual('exact',compile_oracle_card(replace(record,oracle_text=text),**options).status)

    def test_live_union_enumerates_each_current_object_once_on_entry_and_attack(self):
        game = self.session(935270)
        source = self.add(game.engine,self.OBSERVER,zone='hand',ref='union-quantity-source')
        artifact = self.add(game.engine,self.ARTIFACT,ref='only-artifact-member')
        both = self.add(game.engine,self.DUAL,ref='both-types-once')
        later = self.add(game.engine,self.CREATURE,ref='tapped-in-response')
        excluded = self.add(game.engine,self.ARTIFACT,seat='B',ref='foreign-artifact')
        land = self.add(game.engine,'Generic Bound Plains',ref='tapped-unrelated-land')
        effect = self.add(game.engine,self.RESPONSE,zone='hand')
        for permanent in (artifact,both,excluded,land):
            permanent.tapped = True
        for original in (source,effect):
            self.assert_closed(game,original)
        scenario.prepare_checkpoint(self, game, mana={'W':2})
        self.cast(game,'A',source)
        self.resolve_top(game)
        self.assertEqual(1,self.trigger_count(game,source))
        self.cast(game,'A',effect,[later.ref])
        self.resolve_top(game)
        game = self.replay(game,load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(3,sum(card.is_token and card.zone=='battlefield' for card in game.state.cards.values()))
        self.attack(game,[(source,'B')])
        self.assertEqual(1,self.trigger_count(game,source))
        self.assertIsNone(self.resolve(game))
        self.assertEqual(7,sum(card.is_token and card.zone=='battlefield' for card in game.state.cards.values()))
        self.replay(game,load=True)
