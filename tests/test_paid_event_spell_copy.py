"""CR118.12/707.10: pay once on resolution to copy the referenced spell."""
from quorune.rules.capabilities import read_capability_registry_document
from copy import deepcopy
from dataclasses import replace
import json,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from common import ROOT
from test_qualified_zone_event_queries import query_record
import inherited_composition_fixture as fixtures
import scenario_protocol_fixture as scenario
from runtime_assertion_support import assert_rejected_action_preserves_state_hash
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition,DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database

COPY='stack.copy.cast_event_spell'
PAYMENT='effect.choice.optional_fixed_mana_payment'
TEXT='Whenever you cast an instant or sorcery spell, you may pay {3}. If you do, copy that spell. You may choose new targets for the copy.'


class PaidEventCopyCompilerTests(unittest.TestCase):
    def test_paid_copy_component_retains_exact_source_cost_and_target_boundaries(self):
        from quorune.event_spell_copy_model import event_spell_copy_effect
        from quorune.rules.fixed_effect_clause_shapes import closed_effect_component_capabilities
        registry=load_default_capability_registry()
        ir=compile_oracle_card(query_record(TEXT),capability_registry=registry);self.assertEqual('exact',ir.status,ir.material_residuals)
        node=ir.faces[0].nodes[0];self.assertTrue({COPY,PAYMENT}<=set(node.capability_dependencies));self.assertIsNone(node.target_schema);self.assertEqual(3,node.effects[0]['cost']['GENERIC'])
        targeted=compile_oracle_card(query_record('Whenever this creature attacks, you may pay {1}. If you do, copy target instant or sorcery spell. You may choose new targets for the copy.'),capability_registry=registry)
        self.assertEqual('exact',targeted.status,targeted.material_residuals);self.assertIsNotNone(targeted.faces[0].nodes[0].target_schema);self.assertIn('stack.copy.fixed_instant_or_sorcery',targeted.faces[0].nodes[0].capability_dependencies)
        for text in (TEXT.replace('{3}','{X}'),TEXT+' Rewrite history.',TEXT.replace('copy that spell','copy every spell'),TEXT.replace('copy that spell','you may pay {1}. If you do, copy that spell')):
            self.assertNotEqual('exact',compile_oracle_card(query_record(text),capability_registry=registry).status)
        for change in ({'stack':'$target.0'},{'copy_source':'$source'},{'extra':True}):
            self.assertEqual((),closed_effect_component_capabilities(({**event_spell_copy_effect(),**change},),target_schema=None,mechanics={'cast-event-spell-copy'}))

    def test_verified_copy_or_payment_withdrawal_keeps_unrelated_draw(self):
        from capability_evidence_support import build_verified_capability_registry
        from quorune.rules.evidence_storage import read_evidence_document
        from scripts.update_capability_evidence import discover_tests
        original=read_capability_registry_document(ROOT/'quorune/rules/capability-registry.json');declarations=read_evidence_document(ROOT/'platform/capability-evidence-declarations.json');known=set(discover_tests(ROOT).values())
        for owner in (COPY,PAYMENT):
            raw=deepcopy(original);next(r for r in raw['capabilities'] if r['id']==owner).update(status='blocked',blockers=['paid copy owner withdrawn'])
            registry = build_verified_capability_registry(raw, declaration_source=declarations, discovered_test_ids=known)
            self.assertNotEqual('exact',compile_oracle_card(query_record(TEXT),capability_registry=registry).status)
            self.assertEqual('exact',compile_oracle_card(replace(query_record('Draw a card.'),type_line='Sorcery'),capability_registry=registry).status)

    def test_omitted_copy_component_resolver_mutant_is_killed(self):
        import quorune.rules.fixed_effect_clause_shapes as owner
        from quorune.rules.stack_spell_copy_shapes import fixed_stack_spell_copy_node_capabilities
        def witness():self.assertEqual('exact',compile_oracle_card(query_record(TEXT),capability_registry=load_default_capability_registry()).status)
        witness()
        with patch.object(owner,'_COMPONENT_RESOLVERS',tuple(r for r in owner._COMPONENT_RESOLVERS if r is not fixed_stack_spell_copy_node_capabilities)),self.assertRaises(AssertionError):witness()


class PaidEventCopyNativeTests(fixtures.InheritedNativeFixture,unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary=tempfile.TemporaryDirectory();path=Path(cls.temporary.name)/'paid-event-copy.sqlite3'
        build_fixture_database([ROOT/'tests/fixtures/bound-effect-program-cards.json',ROOT/'tests/fixtures/paid-event-copy-cards.json'],path)
        cls.db=CardDatabase(path);cls.registry=load_default_capability_registry();cls.deck=DeckDefinition('Paid event copy',[DeckEntry('Isamaru, Hound of Konda',1,'commander'),DeckEntry('Generic Bound Plains',30)],['Isamaru, Hound of Konda'])

    def pay(self,session,value):
        self.assertEqual('semantic.choice',session.state.pending_decision.kind);command={'action_id':'choose','pay':value};before=authoritative_state_hash(session.state)
        self.assertFalse(session.act('pilot:C',command).ok);self.assertEqual(before,authoritative_state_hash(session.state))
        for seat in 'BCD':self.assertIsNone(session.packet('pilot:'+seat,full=True)['decision'])
        result=session.act('pilot:A',command);self.assertTrue(result.ok,result.summary)

    def retarget(self,session,targets):
        self.assertEqual('semantic.choice',session.state.pending_decision.kind);command={'action_id':'choose','targets':targets};before=authoritative_state_hash(session.state)
        self.assertFalse(session.act('pilot:D',command).ok);self.assertEqual(before,authoritative_state_hash(session.state));result=session.act('pilot:A',command);self.assertTrue(result.ok,result.summary)

    def test_actual_mirari_payment_resolution_decline_unaffordable_and_private_draw(self):
        for mode in ('pay','decline','unaffordable'):
            with self.subTest(mode=mode):
                session=self.session(609649001+len(mode));source=self.add(session.engine,'Mirari',zone='hand');spell=self.add(session.engine,'Divination',zone='hand');self.assert_closed(session,source)
                fee=0 if mode=='unaffordable' else 3;self.prepare(session,mana={'C':7+fee,'U':1});self.checkpoint(session);self.cast_for(session,'A',source,reserve={'C':2+fee,'U':1});self.settle(session);self.cast(session,'A',spell)
                self.assertEqual(1,self.trigger_count(session,source));self.assertEqual(fee,session.state.players['A'].mana_pool['C']);hand=len(session.state.players['A'].zones['hand']);expected=[session.state.cards[oid].ref for oid in session.state.players['A'].zones['library'][-4:]]
                self.assertEqual('semantic.choice',self.resolve(session).kind);session=self.replay(session,load=True)
                if mode=='unaffordable':
                    before=authoritative_state_hash(session.state);self.assertFalse(session.act('pilot:A',{'action_id':'choose','pay':True}).ok);self.assertEqual(before,authoritative_state_hash(session.state))
                self.pay(session,mode=='pay');copies=[i for i in session.state.stack if i.kind=='spell_copy'];self.assertEqual(1 if mode=='pay' else 0,len(copies));self.assertEqual(0,self.trigger_count(session,source))
                self.assertEqual(0 if mode=='pay' else fee,session.state.players['A'].mana_pool['C']);self.settle(session);self.assertEqual(hand+(4 if mode=='pay' else 2),len(session.state.players['A'].zones['hand']))
                for seat in 'BCD':
                    for ref in expected:self.assertNotIn(ref,json.dumps(session.packet('pilot:'+seat,full=True)))
                self.replay(session,load=True)

    def test_actual_mirari_copies_countered_x_spell_after_source_destruction_and_retargets(self):
        session=self.session(609649020);source=self.add(session.engine,'Mirari',zone='hand');spell=self.add(session.engine,'Blaze',zone='hand');counter=self.add(session.engine,'Counterspell',seat='B',zone='hand');destroy=self.add(session.engine,'Disenchant',seat='B',zone='hand');self.assert_closed(session,source)
        self.prepare(session,mana={'C':11,'R':1});session.state.players['B'].mana_pool.update({'U':2,'C':1,'W':1});self.checkpoint(session);self.cast_for(session,'A',source,reserve={'C':6,'R':1});self.settle(session);self.priority(session,'A');offered=self.action(session,'A',spell)
        result=session.act('pilot:A',{'action_id':offered['id'],'x':3,'targets':['B'],'pay':'auto'});self.assertTrue(result.ok,result.summary);original=next(i for i in session.state.stack if i.card_object_id==spell.object_id)
        self.cast_for(session,'B',counter,[original.ref],reserve={'C':1,'W':1});self.cast(session,'B',destroy,[source.ref]);self.assertEqual('semantic.choice',self.resolve(session).kind)
        self.assertEqual('graveyard',session.state.cards[spell.object_id].zone);self.assertEqual('graveyard',session.state.cards[source.object_id].zone);session=self.replay(session,load=True);self.pay(session,True);self.retarget(session,['C'])
        copied=next(i for i in session.state.stack if i.kind=='spell_copy');self.assertEqual(3,copied.x_value);self.assertEqual(['C'],copied.targets);self.assertIsNone(copied.mana_spent_counts);self.assertEqual((),copied.mana_colors_spent);life={s:session.state.players[s].life for s in 'BC'}
        session=self.replay(session,load=True);self.settle(session);self.assertEqual(life['B'],session.state.players['B'].life);self.assertEqual(life['C']-3,session.state.players['C'].life);self.replay(session,load=True)

    def test_actual_riku_keeps_modal_choice_and_uses_separate_entering_creature_copy(self):
        session=self.session(609649030);source=self.add(session.engine,'Riku of Two Reflections',zone='hand');modal=self.add(session.engine,'Healing Salve',zone='hand');body=self.add(session.engine,'Memnite',zone='hand');bounce=self.add(session.engine,'Unsummon',seat='B',zone='hand');foreign=self.add(session.engine,'Shock',seat='B',zone='hand');self.assert_closed(session,source)
        self.prepare(session,mana={'C':2,'G':2,'U':3,'R':2,'W':1});session.state.players['B'].mana_pool.update({'U':1,'R':1});self.checkpoint(session);self.cast_for(session,'A',source,reserve={'G':1,'U':2,'R':1,'W':1});self.settle(session);self.priority(session,'A');offered=self.action(session,'A',modal);life={s:session.state.players[s].life for s in 'CD'}
        result=session.act('pilot:A',{'action_id':offered['id'],'modes':['mode_1'],'targets':['C'],'pay':'auto'});self.assertTrue(result.ok,result.summary);self.assertEqual('semantic.choice',self.resolve(session).kind);self.pay(session,True);self.retarget(session,['D'])
        copied=next(i for i in session.state.stack if i.kind=='spell_copy');self.assertEqual(['mode_1'],copied.modes);self.settle(session);self.assertEqual(life['C']+3,session.state.players['C'].life);self.assertEqual(life['D']+3,session.state.players['D'].life)
        self.cast(session,'A',body);self.resolve_top(session);self.assertEqual(1,self.trigger_count(session,source));self.cast(session,'B',bounce,[body.ref]);self.resolve_top(session);self.assertEqual('hand',session.state.cards[body.object_id].zone);self.assertEqual('semantic.choice',self.resolve(session).kind)
        session=self.replay(session,load=True);self.pay(session,True);self.settle(session);tokens=[c for c in session.state.cards.values() if c.zone=='battlefield' and c.is_token];self.assertEqual(1,len(tokens));self.assertEqual('Memnite',tokens[0].printed_name);self.assertEqual(0,self.trigger_count(session,source))
        self.cast(session,'B',foreign,['A']);self.assertEqual(0,self.trigger_count(session,source));self.settle(session);self.replay(session,load=True)

    def test_actual_mendicant_requires_max_speed_and_resolves_one_artifact_spell_copy(self):
        from quorune.rules.player_speed_model import player_speed
        session=self.session(609649040);source=self.add(session.engine,'Mendicant Core, Guidelight',zone='hand');below=self.add(session.engine,'Memnite',zone='hand',ref='below-max-artifact');above=self.add(session.engine,'Memnite',zone='hand',ref='above-max-artifact');shock=self.add(session.engine,'Shock',zone='hand');self.assert_closed(session,source)
        self.prepare(session,mana={'W':1,'U':1,'R':1,'C':1});self.checkpoint(session);self.cast_for(session,'A',source,reserve={'R':1,'C':1});self.settle(session);self.assertEqual(1,player_speed(session.state.players['A']));self.assertEqual(1,session.engine._numeric_stat(source.object_id,'power'))
        session.state.players['A'].stats['speed']=3;self.checkpoint(session);self.cast(session,'A',below);self.assertEqual(0,self.trigger_count(session,source));self.settle(session);self.assertEqual(2,session.engine._numeric_stat(source.object_id,'power'))
        self.cast(session,'A',shock,['B']);self.settle(session);self.assertEqual(4,player_speed(session.state.players['A']));self.cast(session,'A',above);self.assertEqual(1,self.trigger_count(session,source));self.assertEqual(1,session.state.players['A'].mana_pool['C']);self.assertEqual('semantic.choice',self.resolve(session).kind)
        session=self.replay(session,load=True);self.pay(session,True);copies=[i for i in session.state.stack if i.kind=='spell_copy'];self.assertEqual(1,len(copies));self.assertEqual('A',copies[0].controller);self.assertNotEqual(copies[0].ref,next(i.ref for i in session.state.stack if i.card_object_id==above.object_id and i.kind=='spell'))
        self.settle(session);tokens=[c for c in session.state.cards.values() if c.zone=='battlefield' and c.is_token];self.assertEqual(1,len(tokens));self.assertEqual('token',tokens[0].object_kind);self.assertEqual('battlefield',session.state.cards[above.object_id].zone);self.assertEqual(4,session.engine._numeric_stat(source.object_id,'power'));self.replay(session,load=True)

    def test_paid_runtime_copy_owner_is_inferred_without_annotations(self):
        from quorune.card_programs.binding import bind_semantic_program_runtime
        session=self.session(609649050);checked=0
        for name in ('Mirari','Riku of Two Reflections','Mendicant Core, Guidelight'):
            source=self.add(session.engine,name)
            for program in session.engine.semantics.programs_for_oracle(source.oracle_id):
                if program.event!='spell.cast' or COPY not in program.capability_dependencies:continue
                deps=tuple(c for c in program.capability_dependencies if c!=COPY);changed=replace(program,coverage=[],capability_dependencies=deps,capability_closure=self.registry.closure(deps,profile='commander_review').to_dict())
                result=bind_semantic_program_runtime(changed,capability_registry=self.registry,profile='commander_review');self.assertFalse(result['strict']);self.assertIn('capability:undeclared_runtime_dependency:'+COPY,result['blockers']);checked+=1
        self.assertEqual(3,checked)


MICA = "Mica, Reader of Ruins"
AZIZA = "Aziza, Mage Tower Captain"


def permanent_copy_fixture():
    legalities = dict.fromkeys(
        "alchemy brawl commander competitivebrawl duel future gladiator historic legacy modern "
        "oathbreaker pioneer standard standardbrawl timeless vintage".split(), "legal",
    )
    legalities.update(dict.fromkeys("oldschool pauper paupercommander predh premodern".split(), "not_legal"))
    common = {
        "layout": "normal", "released_at": "2026-04-24", "loyalty": None, "defense": None,
        "produced_mana": [], "faces": [],
    }
    cards = [
        {
            **common, "oracle_id": "fc90f74d-11f3-4bd4-b8a1-1cf2ffcd5b73", "name": MICA,
            "type_line": "Legendary Creature — Human Artificer", "mana_cost": "{3}{R}", "cmc": 4,
            "colors": ["R"], "color_identity": ["R"], "power": "4", "toughness": "4", "keywords": ["Ward"],
            "legalities": dict(legalities, penny="not_legal", tlr="not_legal"),
            "oracle_text": (
                "Ward—Pay 3 life. (Whenever this creature becomes the target of a spell or ability an opponent "
                "controls, counter it unless that player pays 3 life.)\n"
                "Whenever you cast an instant or sorcery spell, you may sacrifice an artifact. If you do, "
                "copy that spell and you may choose new targets for the copy."
            ),
        },
        {
            **common, "oracle_id": "70e10cb9-ae27-4dba-9a0d-34a78f924774", "name": AZIZA,
            "type_line": "Legendary Creature — Djinn Sorcerer", "mana_cost": "{R}{W}", "cmc": 2,
            "colors": ["R", "W"], "color_identity": ["R", "W"], "power": "2", "toughness": "2", "keywords": [],
            "legalities": dict(legalities, penny="legal", tlr="legal"),
            "oracle_text": (
                "Whenever you cast an instant or sorcery spell, you may tap three untapped creatures you control. "
                "If you do, copy that spell. You may choose new targets for the copy."
            ),
        },
    ]
    shared = (
        "Any choices made when the spell resolves won't have been made yet when it's copied. Any such choices will be made separately when the copy resolves.",
        "If a spell with a converge ability is copied, no mana was spent to cast the copy, so the number of colors of mana spent to cast the spell will be zero. The number of colors spent to cast the original spell is not copied.",
        "If the copied spell divides damage or distributes counters among a number of targets, the division and number of targets can't be changed. If you choose new targets, you must choose the same number of targets.",
        "If the spell that's copied has an X whose value was determined as it was cast, the copy has the same value of X.",
        "If the spell that's copied is modal (that is, it says \"Choose one —\" or the like), the copy will have the same mode or modes. You can't choose different ones.",
        "The copy is created on the stack, so it's not \"cast.\" Abilities that trigger when a player casts a spell won't trigger.",
        "The copy will have the same targets as the spell it's copying unless you choose new ones. You may change any number of the targets, including all of them or none of them. If, for one of the targets, you can't choose a new legal target, then it remains unchanged (even if the current target is illegal).",
        "You can't choose to pay any additional costs for a copied spell. However, effects based on any additional costs that were paid for the original spell are copied as though those same costs were paid for the copy too.",
    )
    timing = (
        "Mica's last ability resolves before the spell that caused it to trigger. It resolves even if that spell is countered or otherwise leaves the stack.",
        "Aziza's ability and the copy it creates both resolve before the spell that caused the ability to trigger. They resolve even if the spell is countered before the copy is created.",
    )
    rulings = [
        {"oracle_id": card["oracle_id"], "published_at": "2026-03-20", "source": "wotc", "comment": comment}
        for card, specific in zip(cards, timing, strict=True) for comment in sorted((*shared, specific))
    ]
    return {
        "schema_version": 1, "source": "pinned Oracle 0ec26cce4105ca96083453d98cfa50974b149de096aeb276f4844394bfd9a813",
        "cards": cards, "rulings": rulings,
    }


class PermanentPaidEventCopyTests(fixtures.InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from fixture_db_support import write_fixture_card_subset
        from native_database_fixture import finish_bound_native_database

        cls.temporary = tempfile.TemporaryDirectory()
        folder = Path(cls.temporary.name)
        source = folder / "permanent-paid-copy.json"
        source.write_text(json.dumps(permanent_copy_fixture()), encoding="utf-8")
        fixtures_dir = ROOT / "tests" / "fixtures"
        path = folder / "paid-copy.sqlite3"
        build_fixture_database([
            fixtures_dir / "bound-effect-program-cards.json", fixtures_dir / "paid-event-copy-cards.json",
            write_fixture_card_subset(fixtures_dir, folder, "all-kind-counter-cards.json", {"Mountain"}),
            source,
        ], path)
        finish_bound_native_database(cls, path, deck_name="Permanent copy payments")

    def test_bound_copy_has_one_exact_payment_and_no_target_at_placement(self):
        from quorune.compiler.fixed_effect_payment_templates import fixed_effect_payment_template
        from quorune.event_spell_copy_model import event_spell_copy_effect
        from quorune.fixed_effect_payment import FixedEffectPaymentSpec
        from test_controller_creature_keyword_absence import register_card

        for name, kind, amount in ((MICA, "sacrifice", 1), (AZIZA, "tap", 3)):
            with self.subTest(name=name):
                card = self.db.lookup(name, fuzzy=False)
                ir = compile_oracle_card(card, capability_registry=self.registry, capability_profile="commander_review")
                self.assertEqual("exact", ir.status, ir.material_residuals)
                self.assertEqual((), ir.material_residuals)
                node, = (n for n in ir.faces[0].nodes if n.event == "spell.cast")
                trigger = card.oracle_text.splitlines()[-1]
                self.assertEqual(trigger, card.oracle_text[node.span.start:node.span.end])
                self.assertTrue({COPY, PAYMENT} <= set(node.capability_dependencies))
                self.assertIsNone(node.target_schema)
                wrapper, = node.effects
                self.assertEqual(("offer_optional_mana_payment", "$controller"), (wrapper["op"], wrapper["player"]))
                self.assertEqual((event_spell_copy_effect(),), tuple(wrapper["effects"]))
                price = FixedEffectPaymentSpec.from_dict(wrapper["payment"])
                self.assertEqual((kind, amount, "$controller"), (price.kind, price.amount, price.predicate.controller))
                if kind == "tap":
                    self.assertIn("cost.tap.controlled_untapped_resolution", node.capability_dependencies)
                    self.assertIs(price.predicate.tapped, False)
                    renamed = compile_oracle_card(
                        query_record(trigger.replace("three untapped", "two untapped")), capability_registry=self.registry,
                    )
                    self.assertEqual("exact", renamed.status, renamed.material_residuals)
                    self.assertEqual(2, renamed.faces[0].nodes[0].effects[0]["payment"]["amount"])
                binding, _ = register_card(self.db, self.registry, name)
                self.assertTrue(binding["strict_capability_ready"], binding)
                self.assertEqual("capability_closed", binding["trust_basis"])
                sentence = "copy that spell. You may choose new targets for the copy."
                joined = "copy that spell and you may choose new targets for the copy."
                before, after = (sentence, joined) if sentence in trigger else (joined, sentence)
                self.assertIn(before, trigger)
                alternate = replace(card, oracle_text=card.oracle_text.replace(before, after))
                equivalent = compile_oracle_card(
                    alternate, capability_registry=self.registry, capability_profile="commander_review",
                )
                self.assertEqual("exact", equivalent.status, equivalent.material_residuals)
                self.assertEqual((), equivalent.material_residuals)
                sibling, = (n for n in equivalent.faces[0].nodes if n.event == "spell.cast")
                self.assertEqual(trigger.replace(before, after), alternate.oracle_text[sibling.span.start:sibling.span.end])
                self.assertEqual(node.event_condition, sibling.event_condition)
                self.assertIsNone(sibling.target_schema)
                self.assertEqual(node.effects, sibling.effects)
                self.assertEqual(set(node.capability_dependencies), set(sibling.capability_dependencies))
                body = trigger.split(", ", 1)[1]
                self.assertIsNone(fixed_effect_payment_template(body, compile_effect=self.fail, source_is_permanent=True))
                for malformed in (
                    trigger.replace("Whenever you cast an instant or sorcery spell", "Whenever this creature attacks"),
                    trigger.replace("that spell", "each spell"), trigger + " Draw a card.",
                    trigger.replace("choose new targets for the copy", "draw a card"),
                    trigger.replace("three untapped creatures", "X untapped creatures").replace(
                        "sacrifice an artifact", "sacrifice an artifact and pay {1}"),
                ):
                    self.assertNotEqual(trigger, malformed)
                    self.assertNotEqual("exact", compile_oracle_card(
                        query_record(malformed), capability_registry=self.registry,
                    ).status, malformed)

    def choice(self, game, seat, **response):
        pending = game.state.pending_decision
        self.assertEqual(("semantic.choice", [seat]), (pending.kind, pending.actors))
        for other in set("ABCD") - {seat}:
            self.assertIsNone(game.packet("pilot:" + other, full=True)["decision"])
        command = {"action_id": "choose", **response}
        wrong = "A" if seat != "A" else "B"
        assert_rejected_action_preserves_state_hash(self, game, "pilot:" + wrong, command)
        scenario.accepted_action(self, game.act, "pilot:" + seat, command)

    def test_aziza_pays_three_current_creatures_or_declines_before_private_draw(self):
        for index, mode in enumerate(("pay", "decline", "bounce")):
            with self.subTest(mode=mode):
                game = self.session(609649061 + index)
                source = self.add(game.engine, AZIZA)
                ally = self.add(game.engine, "Grizzly Bears", ref="ally")
                fresh = self.add(game.engine, "Memnite", zone="hand")
                tapped = self.add(game.engine, "Grizzly Bears", ref="tapped")
                tapped.tapped = True
                foreign = self.add(game.engine, "Grizzly Bears", ref="foreign", seat="B")
                spell = self.add(game.engine, "Divination", zone="hand")
                bounce = self.add(game.engine, "Unsummon", seat="B", zone="hand")
                for i in range(4):
                    self.add(game.engine, "Island", seat="A" if i < 3 else "B", ref=f"island-{i}")
                scenario.prepare_checkpoint(self, game, source, spell, bounce)
                self.cast(game, "A", fresh)
                self.assertEqual(0, self.trigger_count(game, source))
                self.settle(game)
                self.cast(game, "A", spell)
                self.assertEqual(1, self.trigger_count(game, source))
                selected = [game.state.cards[c.object_id].ref for c in (source, ally, fresh)]
                if mode == "bounce":
                    self.cast(game, "B", bounce, [selected[-1]])
                self.assertEqual("semantic.choice", self.resolve(game).kind)
                game = self.replay(game, load=True)
                offer, = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal_actions"]
                legal = set(offer["choice_schema"]["legal_refs"])
                self.assertEqual(set(selected[:2] if mode == "bounce" else selected), legal)
                for invalid in (selected[:2], selected[:2] + [source.ref], selected[:2] + [foreign.ref],
                                selected[:2] + [tapped.ref]):
                    assert_rejected_action_preserves_state_hash(
                        self, game, "pilot:A", {"action_id": "choose", "cards": invalid})
                if mode == "bounce":
                    assert_rejected_action_preserves_state_hash(
                        self, game, "pilot:A", {"action_id": "choose", "cards": selected})
                zones = game.state.players["A"].zones
                hand = len(zones["hand"])
                private = [game.state.cards[oid].ref for oid in zones["library"][-4:]]
                paid = mode == "pay"
                self.choice(game, "A", cards=selected if paid else [])
                self.assertEqual(["spell", "spell_copy"] if paid else ["spell"], [i.kind for i in game.state.stack])
                for card in (source, ally, fresh):
                    self.assertEqual(paid, game.state.cards[card.object_id].tapped)
                self.assertFalse(game.state.cards[foreign.object_id].tapped)
                if paid:
                    self.resolve_top(game)
                    self.assertEqual(hand + 2, len(game.state.players["A"].zones["hand"]))
                    self.assertEqual("stack", game.state.cards[spell.object_id].zone)
                self.settle(game)
                self.assertEqual(hand + (4 if paid else 2), len(game.state.players["A"].zones["hand"]))
                for other in "BCD":
                    packet = json.dumps(game.packet("pilot:" + other, full=True))
                    for ref in private:
                        self.assertNotIn(ref, packet)
                self.replay(game, load=True)

    def test_mica_sacrifices_only_controlled_artifact_to_retarget_departed_x_spell(self):
        game = self.session(609649065)
        source = self.add(game.engine, MICA)
        artifact = self.add(game.engine, "Memnite")
        foreign = self.add(game.engine, "Memnite", seat="B", ref="foreign")
        spell = self.add(game.engine, "Blaze", zone="hand")
        counter = self.add(game.engine, "Counterspell", seat="B", zone="hand")
        for i in range(4):
            self.add(game.engine, "Mountain", ref=f"mountain-{i}")
        for i in range(2):
            self.add(game.engine, "Island", seat="B", ref=f"island-{i}")
        scenario.prepare_checkpoint(self, game, source, spell, counter)
        offered = self.action(game, "A", spell)
        scenario.accepted_action(self, game.act, "pilot:A", {
            "action_id": offered["id"], "x": 3, "targets": ["B"], "pay": "auto",
        })
        original, = (i for i in game.state.stack if i.kind == "spell")
        self.cast(game, "B", counter, [original.ref])
        self.assertEqual(1, self.trigger_count(game, source))
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        self.assertEqual("graveyard", game.state.cards[spell.object_id].zone)
        game = self.replay(game, load=True)
        for ref in (source.ref, foreign.ref):
            assert_rejected_action_preserves_state_hash(self, game, "pilot:A", {"action_id": "choose", "cards": [ref]})
        self.choice(game, "A", cards=[artifact.ref])
        self.assertEqual("graveyard", game.state.cards[artifact.object_id].zone)
        self.assertEqual("battlefield", game.state.cards[foreign.object_id].zone)
        game = self.replay(game, load=True)
        assert_rejected_action_preserves_state_hash(self, game, "pilot:A", {"action_id": "choose", "targets": ["C", "D"]})
        self.choice(game, "A", targets=["C"])
        copied, = game.state.stack
        self.assertEqual(("spell_copy", ["C"], 3), (copied.kind, copied.targets, copied.x_value))
        self.assertIsNone(copied.mana_spent_counts)
        self.assertEqual((), copied.mana_colors_spent)
        self.settle(game)
        self.assertEqual((40, 37), tuple(game.state.players[s].life for s in "BC"))
        self.replay(game, load=True)

    def test_mica_ward_counters_unpaid_bounce_then_accepts_three_life_from_targeter(self):
        game = self.session(609649066)
        source = self.add(game.engine, MICA)
        spells = [self.add(game.engine, "Unsummon", seat="B", zone="hand", ref=f"bounce-{i}") for i in range(2)]
        for i in range(2):
            self.add(game.engine, "Island", seat="B", ref=f"island-{i}")
        scenario.prepare_checkpoint(self, game, source, *spells)
        for pay, spell in zip((False, True), spells, strict=True):
            self.cast(game, "B", spell, [source.ref])
            self.assertEqual(["builtin:ward"], [i.semantic_key for i in game.state.stack if i.kind == "triggered_ability"])
            self.assertEqual("semantic.choice", self.resolve(game).kind)
            game = self.replay(game, load=True)
            self.choice(game, "B", pay=pay, plan="RULES_CHOICE")
            self.settle(game)
            self.assertEqual("hand" if pay else "battlefield", game.state.cards[source.object_id].zone)
            self.assertEqual(37 if pay else 40, game.state.players["B"].life)
            self.assertEqual(40, game.state.players["A"].life)
        self.replay(game, load=True)
