"""Class-level restricted mana and the original cast spell as damage source."""
import scenario_protocol_fixture as scenario
import json,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition,DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database


class SorcererClassC8Tests(InheritedNativeFixture,unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary=tempfile.TemporaryDirectory();folder=Path(cls.temporary.name)
        base=json.loads((ROOT/'tests/fixtures/bound-effect-program-cards.json').read_bytes())
        cards=[r for r in base['cards'] if r['name'] in {'Generic Bound Commander','Generic Bound Plains','Generic Bound Body'}]
        def row(i,name,oracle):return {**base['cards'][0],'oracle_id':f'00000000-0000-4000-8000-{928246+i:012d}',
            'name':name,'type_line':'Instant','mana_cost':'{1}','cmc':1,'oracle_text':oracle,'power':None,'toughness':None,
            'colors':[],'color_identity':[],'keywords':[]}
        cards.extend((row(1,'Class Cast Witness','Draw a card.'),row(2,'Class Counter Witness','Counter target spell.')))
        cards.append(row(4, "Bar Counter Witness", "Counter target activated ability from an artifact source."))
        cards.append({
            **row(3, "Ordinary Draw Witness", "{U}: Draw a card."), "type_line": "Enchantment",
        })
        fixture=folder/'sorcerer.json';fixture.write_text(json.dumps({**base,'cards':cards,'rulings':[]},ensure_ascii=False),encoding='utf8')
        db=folder/'sorcerer.sqlite3';build_fixture_database([fixture, ROOT/'tests/fixtures/edhrec-c08-original-cards.json'], db);cls.db=CardDatabase(db);cls.registry=load_default_capability_registry()
        cls.deck=DeckDefinition('Sorcerer Class',[DeckEntry('Generic Bound Commander',1,'commander'),DeckEntry('Generic Bound Plains',30)],['Generic Bound Commander'])

    def test_original_class_and_native_damage_mutation(self):
        record=self.db.lookup('Sorcerer Class',fuzzy=False);opts={'capability_registry':self.registry,'capability_profile':'commander_review'}
        ir=compile_oracle_card(record,**opts);self.assertEqual('exact',ir.status,ir.material_residuals)
        with patch('quorune.compiler.sorcerer_class_cast_damage.native_sorcerer_cast_damage',return_value=False):
            self.assertNotEqual('exact',compile_oracle_card(record,**opts).status)

    def test_restricted_mana_allows_spell_and_class_level_but_not_creatures_or_other_abilities(self):
        from quorune.rules.class_level_restricted_mana import RESTRICTION,CONTEXT
        from quorune.mana_restrictions import mana_restriction_allows,spell_mana_spend_context
        self.assertTrue(mana_restriction_allows(RESTRICTION,CONTEXT))
        self.assertTrue(mana_restriction_allows(RESTRICTION,spell_mana_spend_context('Instant')))
        self.assertTrue(mana_restriction_allows(RESTRICTION,spell_mana_spend_context('Sorcery')))
        self.assertFalse(mana_restriction_allows(RESTRICTION,spell_mana_spend_context('Creature — Human')))
        self.assertFalse(mana_restriction_allows(RESTRICTION,'ability'))

    def test_level_two_creatures_pay_genuine_class_level_with_replay(self):
        game=self.session(928246);source=self.add(game.engine,'Sorcerer Class');source.class_level=2
        elves=[self.add(game.engine,'Generic Bound Body',ref='class-mana-'+str(i)) for i in range(2)]
        for elf in elves:elf.acquired_control_turn_count=-1
        self.assert_closed(game,source);self.prepare(game,mana={'C':3});self.checkpoint(game)
        for card,color in zip(elves,('U','R')):
            self.priority(game,'A');action=next(a for a in game.packet('pilot:A',full=True)['decision']['ctx']['legal']['actions']
                if a['id'].startswith('activate:'+card.ref+':') and a.get('mana_ability'))
            result=game.act('pilot:A',{'action_id':action['id'],'mana_output':{color:1}});self.assertTrue(result.ok,result.summary)
        self.priority(game,'A');ability,=[a for a in game.engine._activated_abilities(game.state.cards[source.object_id]) if a.effect_text=='Level 3']
        game=self.replay(game,load=True);result=game.act('pilot:A',{'action_id':f'activate:{source.ref}:{ability.ability_id}','pay':'auto'})
        self.assertTrue(result.ok,result.summary);self.assertIsNone(self.resolve(game));self.assertEqual(3,game.state.cards[source.object_id].class_level)
        self.replay(game,load=True)

    def _change_class_types(self, game, source, types, subtypes):
        from quorune.continuous_effect_state import commit_continuous_effect
        from quorune.continuous_effects import (
            ContinuousEffect, ContinuousEffectDuration, ContinuousEffectOrigin,
            ContinuousObjectIdentity, ContinuousOperation, Layer,
        )

        commit_continuous_effect(game.state, ContinuousEffect(
            effect_id="fixture:bar-types", source_id="fixture:bar-types",
            layer=Layer.TYPE, sublayer="4", timestamp=game.engine._next_zone_timestamp(),
            operations=(
                ContinuousOperation("set_types", types, field="card_types"),
                ContinuousOperation("set_types", subtypes, field="subtypes"),
            ),
            origin=ContinuousEffectOrigin.RESOLUTION,
            duration=ContinuousEffectDuration.UNTIL_END_OF_TURN,
            locked_objects=(ContinuousObjectIdentity(source.object_id, source.logical_object_id),),
        ))
        line = game.engine._effective_card_data(source)["type_line"]
        current, subs, _ = game.engine._type_parts(line)
        self.assertEqual({v.lower() for v in types}, current)
        self.assertEqual({v.lower() for v in subtypes}, subs)

    def test_retained_bar_spends_before_counter_and_replays_privately(self):
        from quorune.mana_provenance import restricted_mana
        from quorune.rules.class_level_restricted_mana import RESTRICTION

        game = self.session(928250)
        source = self.add(game.engine, "Sorcerer Class")
        source.class_level = 2
        private = self.add(game.engine, "Class Cast Witness", zone="hand", ref="private-alternative")
        counter = self.add(game.engine, "Bar Counter Witness", seat="B", zone="hand")
        self.assert_closed(game, counter)
        self.assert_closed(game, source)
        self._change_class_types(game, source, ["Artifact"], [])
        game.engine._add_mana_to_pool("A", {"U": 1, "R": 1}, restriction=RESTRICTION)
        game.engine._add_mana_to_pool("B", {"C": 1})
        scenario.prepare_checkpoint(self, game, mana={"C": 3})
        self.priority(game, "A")
        bar, = (a for a in game.engine._activated_abilities(source) if a.effect_text == "Level 3")
        action = f"activate:{source.ref}:{bar.ability_id}"
        legal = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        offered = {a["id"] for a in legal}
        self.assertIn(action, offered)
        self.assertIn("cast:" + private.ref, offered)
        for viewer in ("pilot:B", "pilot:C", "pilot:D", "spectator"):
            self.assertNotIn(private.ref, json.dumps(game.packet(viewer, full=True)))
        self.assertEqual(2, sum(restricted_mana(game.state.players["A"])[RESTRICTION].values()))
        result = game.act("pilot:A", {"action_id": action, "pay": "auto"})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual(1, len(game.state.stack))
        self.assertFalse(restricted_mana(game.state.players["A"]))
        self.assertFalse(any(game.state.players["A"].mana_pool.values()))
        game = self.replay(game, load=True)
        self.assertEqual(2, game.state.cards[source.object_id].class_level)
        for viewer in ("pilot:B", "pilot:C", "pilot:D", "spectator"):
            self.assertNotIn(private.ref, json.dumps(game.packet(viewer, full=True)))
        self.cast(game, "B", game.state.cards[counter.object_id], [game.state.stack[-1].ref])
        self.assertEqual(2, len(game.state.stack))
        self.assertIsNone(self.resolve(game))
        game = self.replay(game, load=True)
        self.assertEqual("graveyard", game.state.cards[counter.object_id].zone)
        self.assertFalse(game.state.stack)
        self.assertEqual(2, game.state.cards[source.object_id].class_level)
        self.assertFalse(restricted_mana(game.state.players["A"]))
        self.assertFalse(any(game.state.players["A"].mana_pool.values()))

    def test_ordinary_activation_on_class_rejects_restricted_payment_atomically(self):
        from dataclasses import replace
        from quorune.rules.class_level_restricted_mana import RESTRICTION, class_level_context

        for restricted in (True, False):
            with self.subTest(restricted=restricted):
                game = self.session(928251)
                source = self.add(game.engine, "Ordinary Draw Witness")
                self.assert_closed(game, source)
                self._change_class_types(game, source, ["Enchantment"], ["Class"])
                game.engine._add_mana_to_pool("A", {"U": 1}, restriction=RESTRICTION if restricted else None)
                scenario.prepare_checkpoint(self, game)
                self.priority(game, "A")
                ability, = game.engine._activated_abilities(source)
                decoy = replace(ability, effect_text="Level 3")
                self.assertEqual("ability", class_level_context(game.engine, source, decoy, "ability"))
                action = f"activate:{source.ref}:{ability.ability_id}"
                before = authoritative_state_hash(game.state)
                result = game.act("pilot:A", {"action_id": action, "pay": "auto"})
                if restricted:
                    self.assertFalse(result.ok)
                    self.assertEqual(before, authoritative_state_hash(game.state))
                else:
                    self.assertTrue(result.ok, result.summary)
                    self.assertEqual(1, len(game.state.stack))

    def test_bar_identity_rejects_another_level_and_changed_origin(self):
        from dataclasses import replace
        from quorune.rules.class_level_restricted_mana import CONTEXT, class_level_context

        game = self.session(928252)
        source = self.add(game.engine, "Sorcerer Class")
        source.class_level = 2
        self.prepare(game, mana={"C": 3, "U": 1, "R": 1})
        bar, = (a for a in game.engine._activated_abilities(source) if a.effect_text == "Level 3")
        self.assertEqual(CONTEXT, class_level_context(game.engine, source, bar, "ability"))
        for change in ({"effect_text": "Level 2"}, {"line_index": bar.line_index + 1},
                       {"sorcery_speed": False}, {"zones": ("hand",)}, {"activation_conditions": ()}):
            with self.subTest(change=change):
                decoy = replace(bar, **change)
                self.assertEqual("ability", class_level_context(game.engine, source, decoy, "ability"))

    def test_retained_bar_native_compatibility_and_trust_withdrawal(self):
        from dataclasses import replace
        from types import SimpleNamespace
        from unittest.mock import Mock
        from _quorune_rules_native import native_class_payment_profile
        from quorune.rules.class_level_restricted_mana import CONTEXT, class_level_context
        from quorune.semantic_runtime.class_levels import class_level_specs_from_descriptors

        game = self.session(928253)
        source = self.add(game.engine, "Sorcerer Class")
        self.prepare(game, mana={"U": 1, "R": 1})
        bar, = (a for a in game.engine._activated_abilities(source) if a.effect_text == "Level 2")
        key = game.engine._semantic_key_for_ability(source, bar)
        program = game.engine.semantics.get(key)
        self.assertTrue(game.engine.semantic_program_is_current_trusted(program))
        spec, = class_level_specs_from_descriptors(program.handlers)
        expected = spec.to_activated_ability()
        wrong = replace(bar, effect_text="Level 3")
        for types, subtypes in ((["enchantment"], ["class"]), (["artifact"], []), ([], [])):
            with self.subTest(types=types):
                self.assertTrue(native_class_payment_profile(bar, expected, types, subtypes))
                self.assertFalse(native_class_payment_profile(wrong, expected, types, subtypes))

        # Offer and commit must recheck trust even for an unchanged printed bar.
        host = SimpleNamespace(
            semantics={key: program},
            _semantic_key_for_ability=game.engine._semantic_key_for_ability,
            semantic_program_is_current_trusted=Mock(side_effect=[True, False]),
        )
        self.assertEqual(CONTEXT, class_level_context(host, source, bar, "ability"))
        self.assertEqual("ability", class_level_context(host, source, bar, "ability"))
        self.assertEqual(2, host.semantic_program_is_current_trusted.call_count)

        # The identity check also fails closed if a provider returns ambiguous
        # or malformed descriptors despite reporting the program as trusted.
        host.semantic_program_is_current_trusted = Mock(return_value=True)
        for descriptors in ((), tuple(program.handlers) * 2, (None,)):
            with self.subTest(descriptors=descriptors):
                host.semantics[key] = SimpleNamespace(handlers=descriptors)
                self.assertEqual("ability", class_level_context(host, source, bar, "ability"))

    def test_level_three_uses_original_spell_lki_if_it_is_countered_before_trigger(self):
        game=self.session(928247);source=self.add(game.engine,'Sorcerer Class');source.class_level=3
        spell=self.add(game.engine,'Class Cast Witness',zone='hand');counter=self.add(game.engine,'Class Counter Witness',seat='B',zone='hand')
        hidden=self.add(game.engine,'Generic Bound Body',seat='D',zone='hand',ref='sorcerer-private')
        for card in (source,spell,counter):self.assert_closed(game,card)
        self.prepare(game,mana={'C':1});game.state.players['B'].mana_pool['C']=1;self.checkpoint(game)
        life={p:game.state.players[p].life for p in 'BCD'};self.cast(game,'A',spell)
        original=next(item.ref for item in game.state.stack if item.card_object_id==spell.object_id)
        self.cast(game,'B',counter,[original]);self.resolve_top(game);game=self.replay(game,load=True)
        self.assertIsNone(self.resolve(game));self.assertEqual('graveyard',game.state.cards[spell.object_id].zone)
        for p in 'BCD':self.assertEqual(life[p]-1,game.state.players[p].life)
        for principal in ('pilot:A','pilot:B','pilot:C','spectator'):
            self.assertNotIn(hidden.ref,json.dumps(game.packet(principal,full=True)))
        self.replay(game,load=True)

    def test_entering_draws_two_before_discarding_two_and_replays(self):
        game=self.session(928249);source=self.add(game.engine,'Sorcerer Class',zone='hand')
        first=self.add(game.engine,'Generic Bound Body',zone='hand',ref='class-discard-one')
        second=self.add(game.engine,'Generic Bound Body',zone='hand',ref='class-discard-two')
        self.assert_closed(game,source);self.prepare(game,mana={'U':1,'R':1});self.checkpoint(game)
        hand=len(game.state.players['A'].zones['hand']);self.cast(game,'A',source)
        decision=self.resolve(game);self.assertIsNotNone(decision);self.assertEqual('choice.apnap',decision.kind)
        self.assertEqual(hand-1+2,len(game.state.players['A'].zones['hand']))
        command={'action_id':'choose','cards':[first.ref,second.ref]};before=authoritative_state_hash(game.state)
        self.assertFalse(game.act('pilot:B',command).ok);self.assertEqual(before,authoritative_state_hash(game.state))
        game=self.replay(game,load=True);self.assertTrue(game.act('pilot:A',command).ok);self.assertIsNone(self.resolve(game))
        self.assertEqual('graveyard',game.state.cards[first.object_id].zone);self.assertEqual('graveyard',game.state.cards[second.object_id].zone)
        self.assertEqual(hand-1,len(game.state.players['A'].zones['hand']));self.replay(game,load=True)
