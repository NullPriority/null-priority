"""CR602.2b/605.3: a filtering mana ability must pay its own mana cost."""
from __future__ import annotations

import scenario_protocol_fixture as scenario
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from common import ROOT
from quorune.card_programs import bind_card_program_runtime
from quorune.card_programs.adapters import compile_best_available_card_program
from quorune.errors import GameRuleError
from quorune.mana_activation import complete_mana_plan_activations
from quorune.record import authoritative_state_hash
from scripts.build_test_database import build_fixture_database
import test_bound_effect_programs as actions
import test_self_public_zone_casting as zones
from native_database_fixture import native_database_teardown, finish_bound_native_database
from tests.engine_card_fixture_support import bind_witness_methods


@bind_witness_methods(actions.BoundEffectProgramRuntimeTests, "session", "add", "checkpoint", "resolve", "replay")
class PricedManaSourceRuntimeTests(unittest.TestCase):
    register_fixture_cards_on_add=True
    prepare=zones.SelfPublicZoneRuntimeTests.prepare
    cast=zones.SelfPublicZoneRuntimeTests.cast

    @classmethod
    def setUpClass(cls):
        cls.temp=tempfile.TemporaryDirectory();path=Path(cls.temp.name)/'priced-mana.sqlite3'
        build_fixture_database([ROOT/'tests/fixtures/bound-effect-program-cards.json',
            ROOT/'tests/fixtures/priced-mana-source-cards.json'],path)
        finish_bound_native_database(cls, path, deck_name='Priced mana', land_count=20)

    tearDownClass = native_database_teardown(temporary_attribute='temp')

    def assert_closed(self,session,card):
        program=compile_best_available_card_program(self.db,self.db.lookup(card.printed_name),
            semantic_registry=session.engine.semantics,capability_registry=self.registry,
            capability_profile='commander_review')
        binding=bind_card_program_runtime(program,capability_registry=self.registry,profile='commander_review')
        self.assertTrue(binding['strict_capability_ready'],binding)

    def private_replay(self,session,private):
        for viewer in 'ABD':self.assertNotIn(private.ref,json.dumps(session.packet('pilot:'+viewer,full=True)))
        self.assertIn(private.ref,json.dumps(session.packet('pilot:C',full=True)))
        return self.replay(session,load=True)

    def hybrid_input(self, session, source, color):
        ability, = [ability for ability in session.engine._activated_abilities(source) if ability.mana_cost_options]
        option, = [option for option in ability.mana_cost_options if option.requirements[color]]
        return {"ability_id": ability.ability_id, "cost_option": option.option_id, "payment": {color: 1}}

    def test_hybrid_filter_chooses_input_and_output_independently_and_consumes_undo_history(self):
        session = self.session(820010)
        source = self.add(session.engine, "Fetid Heath", ref="hybrid-explicit")
        plains = self.add(session.engine, "Generic Bound Plains", ref="hybrid-seed")
        private = self.add(session.engine, "Generic Bound Growth", seat="C", zone="hand")
        scenario.prepare_checkpoint(self, session, source)
        legacy = self.replay(session, load=True)
        legacy.state.mana_undo_version = 1
        self.checkpoint(legacy)
        rows = legacy.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        legacy_seed, = [row["id"] for row in rows if row["id"].startswith("activate:" + plains.ref + ":")]
        self.assertTrue(legacy.act("pilot:A", {"action_id": legacy_seed}).ok)
        legacy_rows = legacy.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        self.assertTrue(any(row.get("action") == "undo_mana" for row in legacy_rows))
        cost = self.hybrid_input(legacy, source, "W")
        action = "activate:" + source.ref + ":" + cost["ability_id"]
        command = {"action_id": action, "cost_option": cost["cost_option"], "mana_output": {"B": 2}, "pay": "auto"}
        self.assertTrue(legacy.act("pilot:A", command).ok)
        legacy_rows = legacy.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        self.assertFalse(any(row.get("action") == "undo_mana" for row in legacy_rows))
        self.private_replay(legacy, private)

        # CR 734.1 mana_undo_version = 2 preserves LIFO chain undo across filter activations.
        rows = session.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        seed, = [row["id"] for row in rows if row["id"].startswith("activate:" + plains.ref + ":")]
        result = scenario.accepted_action(self, session.act, "pilot:A", {"action_id": seed})
        rows = session.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        self.assertTrue(any(row.get("action") == "undo_mana" for row in rows))
        cost = self.hybrid_input(session, source, "W")
        action = "activate:" + source.ref + ":" + cost["ability_id"]
        self.assertIn(action, {row["id"] for row in rows})
        command = {"action_id": action, "cost_option": cost["cost_option"], "mana_output": {"B": 2}, "pay": "auto"}
        before = authoritative_state_hash(session.state)
        for principal, submitted in (("pilot:D", command), ("pilot:A", {**command, "mana_output": {"G": 2}})):
            self.assertFalse(session.act(principal, submitted).ok)
            self.assertEqual(before, authoritative_state_hash(session.state))
        result = scenario.accepted_action(self, session.act, "pilot:A", command)
        self.assertTrue(session.state.cards[source.object_id].tapped)
        self.assertFalse(session.state.stack)
        self.assertEqual({"B": 2}, {key: value for key, value in session.state.players["A"].mana_pool.items() if value})
        rows = session.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        undo_filter, = [row["id"] for row in rows if row.get("action") == "undo_mana"]
        self.assertTrue(undo_filter.endswith(":" + source.ref))
        result = scenario.accepted_action(self, session.act, "pilot:A", {"action_id": undo_filter})
        self.assertFalse(session.state.cards[source.object_id].tapped)
        self.assertEqual({"W": 1}, {key: value for key, value in session.state.players["A"].mana_pool.items() if value})
        rows = session.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        undo_seed, = [row["id"] for row in rows if row.get("action") == "undo_mana"]
        self.assertTrue(undo_seed.endswith(":" + plains.ref))
        result = scenario.accepted_action(self, session.act, "pilot:A", {"action_id": undo_seed})
        self.assertFalse(session.state.cards[plains.object_id].tapped)
        self.assertEqual({}, {key: value for key, value in session.state.players["A"].mana_pool.items() if value})
        self.private_replay(session, private)

    def test_auto_and_explicit_plans_chain_filters_and_reject_a_bad_later_input_atomically(self):
        session = self.session(820011)
        plains = self.add(session.engine, "Generic Bound Plains", ref="chain-seed")
        first = self.add(session.engine, "Fetid Heath", ref="chain-first")
        second = self.add(session.engine, "Twilight Mire", ref="chain-second")
        spell = self.add(session.engine, "Elvish Warrior", zone="hand", ref="chain-spell")
        private = self.add(session.engine, "Generic Bound Growth", seat="C", zone="hand")
        for card in (first, second, spell):
            self.assert_closed(session, card)
        scenario.prepare_checkpoint(self, session)
        manual = self.replay(session, load=True)
        action = "cast:" + spell.ref
        offered = session.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        self.assertIn(action, {row["id"] for row in offered})

        first_input = self.hybrid_input(manual, first, "W")
        second_input = self.hybrid_input(manual, second, "B")
        prefix = [{"source": plains.ref, "bundle": {"W": 1}},
                  {"source": first.ref, "bundle": {"B": 2}, "input": first_input}]
        final = {"source": second.ref, "bundle": {"G": 2}, "input": second_input}
        command = {"action_id": action, "pay": "manual", "payment": {"G": 2}}
        before = authoritative_state_hash(manual.state)
        for invalid in ({key: value for key, value in final.items() if key != "input"},
                        {**final, "input": {**second_input, "payment": {"W": 1}}}):
            result = scenario.rejected_action(self, manual.act, "pilot:A", {**command, "mana": [*prefix, invalid]})
            self.assertEqual(before, authoritative_state_hash(manual.state))

        for game, accepted in ((manual, {**command, "mana": [*prefix, final]}),
                               (session, {"action_id": action, "pay": "auto"})):
            result = scenario.accepted_action(self, game.act, "pilot:A", accepted)
            self.assertTrue(all(game.state.cards[card.object_id].tapped for card in (plains, first, second)))
            self.assertEqual([plains.ref, first.ref, second.ref], [
                event.details["source"] for event in game.state.events if event.code == "mana.produce"
            ])
            self.assertEqual(1, sum(game.state.players["A"].mana_pool.values()))
            self.assertEqual(0, game.state.players["A"].mana_pool["G"])
            game = self.private_replay(game, private)
            self.assertIsNone(self.resolve(game))
            self.assertEqual("battlefield", game.state.cards[spell.object_id].zone)
            self.private_replay(game, private)

    def test_natural_order_leaves_green_for_safekeeping_and_replays(self):
        session = self.session(820016)
        pathway = self.add(session.engine, "Darkbore Pathway", ref="auto-1")
        pathway.active_face = "Slitherbore Pathway"
        self.add(session.engine, "Bojuka Bog", ref="auto-2")
        filter_land = self.add(session.engine, "Twilight Mire", ref="auto-3")
        peatland = self.add(session.engine, "Nurturing Peatland", ref="auto-4")
        self.add(session.engine, "Takenuma, Abandoned Mire", ref="auto-5")
        creature = self.add(session.engine, "Elvish Warrior")
        order = self.add(session.engine, "Natural Order", zone="hand")
        response = self.add(session.engine, "Tamiyo's Safekeeping", zone="hand")
        scenario.prepare_checkpoint(self, session)
        action = {"action_id": "cast:" + order.ref, "pay": "auto", "cost_cards": [creature.ref]}

        historical = self.replay(session, load=True)
        historical.state.mana_auto_payment_preference_version = 1
        self.checkpoint(historical)
        result = scenario.accepted_action(self, historical.act, "pilot:A", action)
        self.assertTrue(historical.state.cards[pathway.object_id].tapped)
        self.replay(historical)

        result = scenario.accepted_action(self, session.act, "pilot:A", action)
        self.assertFalse(session.state.cards[pathway.object_id].tapped)
        self.assertTrue(session.state.cards[filter_land.object_id].tapped)
        self.assertTrue(session.state.cards[peatland.object_id].tapped)
        result = scenario.accepted_action(self, session.act, "pilot:A", {
            "action_id": "cast:" + response.ref, "pay": "auto", "targets": [pathway.ref],
        })
        self.replay(session)

    def test_unseeded_filters_cannot_fund_each_other_or_their_own_tap(self):
        session = self.session(820012)
        first = self.add(session.engine, "Fetid Heath", ref="unseeded-first")
        second = self.add(session.engine, "Twilight Mire", ref="unseeded-second")
        spell = self.add(session.engine, "Elvish Warrior", zone="hand", ref="unseeded-spell")
        scenario.prepare_checkpoint(self, session)
        rows = session.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        ids = {row["id"] for row in rows}
        self.assertNotIn("cast:" + spell.ref, ids)
        before = authoritative_state_hash(session.state)
        for source, color in ((first, "W"), (second, "B")):
            price = self.hybrid_input(session, source, color)
            self.assertEqual(1, sum(value.startswith("activate:" + source.ref + ":") for value in ids))
            command = {"action_id": "activate:" + source.ref + ":" + price["ability_id"],
                       "cost_option": price["cost_option"], "mana_output": {color: 2}, "pay": "auto"}
            self.assertFalse(session.act("pilot:A", command).ok)
            self.assertEqual(before, authoritative_state_hash(session.state))

    def test_creature_spell_only_mana_cannot_seed_a_filter_for_that_spell(self):
        session = self.session(820013)
        producer = self.add(session.engine, "Ancient Ziggurat", ref="restricted-seed")
        source = self.add(session.engine, "Twilight Mire", ref="restricted-filter")
        spell = self.add(session.engine, "Elvish Warrior", zone="hand", ref="restricted-spell")
        scenario.prepare_checkpoint(self, session, producer, source)
        rows = session.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        seed, = [row["id"] for row in rows if row["id"].startswith("activate:" + producer.ref + ":")]
        result = scenario.accepted_action(self, session.act, "pilot:A", {"action_id": seed, "mana_choice": "B"})
        self.assertEqual(1, session.engine._restricted_mana("A")["creature_spell_only"]["B"])
        rows = session.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        self.assertNotIn("cast:" + spell.ref, {row["id"] for row in rows})
        before = authoritative_state_hash(session.state)
        cost = self.hybrid_input(session, source, "B")
        command = {"action_id": "cast:" + spell.ref, "pay": "manual", "payment": {"G": 2},
                   "mana": [{"source": source.ref, "bundle": {"G": 2}, "input": cost}]}
        self.assertFalse(session.act("pilot:A", command).ok)
        self.assertEqual(before, authoritative_state_hash(session.state))
        self.replay(session, load=True)

    def test_resolving_optional_payment_can_use_the_same_filter_chain(self):
        session = self.session(820014)
        plains = self.add(session.engine, "Generic Bound Plains", ref="resolution-seed")
        first = self.add(session.engine, "Fetid Heath", ref="resolution-first")
        second = self.add(session.engine, "Twilight Mire", ref="resolution-second")
        artifact = self.add(session.engine, "Lifecrafter's Bestiary", ref="resolution-payment-source")
        creature = self.add(session.engine, "Phyrexian Walker", zone="hand", ref="resolution-creature")
        for card in (first, second, artifact, creature):
            self.assert_closed(session, card)
        scenario.prepare_checkpoint(self, session)
        before = len(session.state.players["A"].zones["hand"])
        self.cast(session, "A", creature)
        decision = self.resolve(session)
        self.assertIsNotNone(decision)
        self.assertEqual("semantic.choice", decision.kind)
        self.assertFalse(any(session.state.cards[card.object_id].tapped for card in (plains, first, second)))
        session = self.replay(session, load=True)
        result = scenario.accepted_action(self, session.act, "pilot:A", {"action_id": "choose", "pay": True})
        self.assertIsNone(self.resolve(session))
        self.assertTrue(all(session.state.cards[card.object_id].tapped for card in (plains, first, second)))
        self.assertEqual(before, len(session.state.players["A"].zones["hand"]))
        self.assertEqual("battlefield", session.state.cards[creature.object_id].zone)
        self.replay(session, load=True)

    def filtering_fixture(self,name,seed,*,mana=None):
        session=self.session(seed);source=self.add(session.engine,name)
        spell=self.add(session.engine,'Generic Bound Growth',zone='hand')
        target=self.add(session.engine,'Generic Bound Body')
        private=self.add(session.engine,'Generic Bound Growth',seat='C',zone='hand',ref='foreign-private')
        self.prepare(session,mana=mana);self.checkpoint(session)
        self.assert_closed(session,source);self.assert_closed(session,spell)
        return session,source,spell,target,private

    def assert_unfunded_filter_rejected(self,name,seed):
        session,source,spell,target,private=self.filtering_fixture(name,seed)
        actions=session.packet('pilot:A',full=True)['decision']['ctx']['legal']['actions']
        self.assertFalse(any(row['id']=='cast:'+spell.ref for row in actions))
        before=authoritative_state_hash(session.state)
        command={'action_id':'cast:'+spell.ref,'targets':[target.ref],'pay':'auto'}
        for principal in ('pilot:D','pilot:A'):
            result = scenario.rejected_action(self, session.act, principal,command)
            self.assertEqual(before,authoritative_state_hash(session.state))
        self.assertFalse(session.state.cards[source.object_id].tapped)
        self.assertEqual('hand',session.state.cards[spell.object_id].zone)
        self.assertEqual(2,session.engine._numeric_stat(target.object_id,'power'))
        self.private_replay(session,private)

    def test_original_prism_cannot_filter_green_from_zero_mana_for_an_automatic_cast(self):
        self.assert_unfunded_filter_rejected('Mana Prism',71402001)

    def test_original_filter_lands_do_not_skip_their_mana_price(self):
        for i,name in enumerate(('Shimmering Grotto','Unknown Shores')):
            self.assert_unfunded_filter_rejected(name,71402010+i)

    def test_free_colorless_mode_of_each_original_remains_available_for_automatic_payment(self):
        for i,name in enumerate(('Mana Prism','Shimmering Grotto','Unknown Shores')):
            session=self.session(71402020+i);source=self.add(session.engine,name)
            spell=self.add(session.engine,'Sol Ring',zone='hand')
            private=self.add(session.engine,'Generic Bound Growth',seat='C',zone='hand')
            self.prepare(session);self.checkpoint(session)
            self.assert_closed(session,source);self.assert_closed(session,spell)
            actions=session.packet('pilot:A',full=True)['decision']['ctx']['legal']['actions']
            offered=next(row for row in actions if row['id']=='cast:'+spell.ref)
            result = scenario.accepted_action(self, session.act, 'pilot:A',{'action_id':offered['id'],'pay':'auto'})
            self.assertTrue(session.state.cards[source.object_id].tapped)
            session=self.replay(session,load=True);self.assertIsNone(self.resolve(session))
            self.assertEqual('battlefield',session.state.cards[spell.object_id].zone)
            self.assertEqual(0,sum(session.state.players['A'].mana_pool.values()))
            self.private_replay(session,private)


    def test_four_mana_filter_offers_all_and_only_exact_colored_distributions(self):
        from itertools import product

        session, source, _, _, private = self.filtering_fixture("Baxter Building", 71402039, mana={"C": 4})
        actions = session.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        priced, = [row for row in actions if row["id"].startswith(f"activate:{source.ref}:")
                   and "mana_output" in row.get("choice_schema", {})]
        modes = priced["choice_schema"]["mana_output"]["options"]
        expected = {counts for counts in product(range(5), repeat=5) if sum(counts) == 4}
        self.assertEqual(len(expected), len(modes))
        self.assertEqual(expected, {tuple(mode["value"].get(color, 0) for color in "WUBRG") for mode in modes})
        command = {"action_id": priced["id"], "pay": "auto"}
        before = authoritative_state_hash(session.state)
        for invalid in ({"W": 4, "G": 1}, {"R": 3}, {"G": 3, "C": 1}, {"G": True, "W": 3}):
            self.assertFalse(session.act("pilot:A", {**command, "mana_output": invalid}).ok)
            self.assertEqual(before, authoritative_state_hash(session.state))
        output = {"W": 1, "U": 2, "R": 1}
        result = scenario.accepted_action(self, session.act, "pilot:A", {**command, "mana_output": output})
        self.assertTrue(session.state.cards[source.object_id].tapped)
        self.assertEqual(output, {key: value for key, value in session.state.players["A"].mana_pool.items() if value})
        self.private_replay(session, private)

    def test_cataracts_offer_and_manual_payment_share_all_five_color_bundles(self):
        from itertools import product

        session, source, _, _, private = self.filtering_fixture(
            "Cascading Cataracts", 71402040, mana={"C": 5},
        )
        actions = session.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        priced, = (
            row for row in actions if row["id"].startswith(f"activate:{source.ref}:")
            and row.get("cost_summary", {}).get("m", {}).get("GENERIC") == 5
        )
        modes = priced["choice_schema"]["mana_output"]["options"]
        expected = {counts for counts in product(range(6), repeat=5) if sum(counts) == 5}
        self.assertEqual(126, len(modes))
        self.assertEqual(expected, {tuple(mode["value"].get(color, 0) for color in "WUBRG") for mode in modes})
        self.assertTrue(all("C" not in mode["value"] for mode in modes))
        self.assertIn("indestructible", session.engine._combat_keywords(source))
        self.assertEqual(2, sum(row["id"].startswith(f"activate:{source.ref}:") for row in actions))
        output = {"W": 2, "U": 1, "B": 1, "G": 1}
        command = {"action_id": priced["id"], "mana_output": output, "pay": "auto"}
        before = authoritative_state_hash(session.state)
        for actor, invalid in (
            ("D", command),
            ("A", {**command, "mana_output": {"W": 4, "C": 1}}),
            ("A", {**command, "mana_output": {"G": 4}}),
            ("A", {**command, "mana_output": {"G": True, "W": 4}}),
        ):
            result = scenario.rejected_action(self, session.act, "pilot:" + actor, invalid)
            self.assertEqual(before, authoritative_state_hash(session.state))
        result = scenario.accepted_action(self, session.act, "pilot:A", command)
        self.assertTrue(session.state.cards[source.object_id].tapped)
        self.assertFalse(session.state.stack)
        self.assertEqual(output, {color: amount for color, amount in session.state.players["A"].mana_pool.items() if amount})
        self.private_replay(session, private)

    def test_cataracts_paid_plan_funds_a_spell_and_cannot_use_its_own_free_tap(self):
        for quantity in (4, 5):
            with self.subTest(quantity=quantity):
                session, source, spell, target, private = self.filtering_fixture(
                    "Cascading Cataracts", 71402042 + quantity, mana={"C": quantity},
                )
                rows = session.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
                offers = {row["id"] for row in rows}
                cast = f"cast:{spell.ref}"
                abilities = session.engine._activated_abilities(source)
                free, = (a for a in abilities if not sum(a.mana.values()))
                priced, = (a for a in abilities if a.mana["GENERIC"] == 5)
                self.assertIn(f"activate:{source.ref}:{free.ability_id}", offers)
                self.assertEqual(quantity == 5, cast in offers)
                self.assertEqual(quantity == 5, f"activate:{source.ref}:{priced.ability_id}" in offers)
                result = session.act("pilot:A", {"action_id": cast, "targets": [target.ref], "pay": "auto"})
                self.assertEqual(quantity == 5, result.ok, result.summary)
                self.assertEqual(quantity == 5, session.state.cards[source.object_id].tapped)
                if quantity == 4:
                    self.assertEqual("hand", session.state.cards[spell.object_id].zone)
                    self.assertEqual(4, session.state.players["A"].mana_pool["C"])
                else:
                    self.assertEqual("stack", session.state.cards[spell.object_id].zone)
                    self.assertEqual(0, session.state.players["A"].mana_pool["C"])
                    self.assertEqual(4, sum(session.state.players["A"].mana_pool.values()))
                    session = self.replay(session, load=True)
                    self.assertIsNone(self.resolve(session))
                    self.assertEqual(4, session.engine._numeric_stat(target.object_id, "power"))
                self.private_replay(session, private)

    def test_cataracts_fixed_grammar_and_paid_bundle_mutants_fail_closed(self):
        from dataclasses import replace
        from itertools import product
        from quorune.fixed_mana_abilities import fixed_mana_modes_from_effect, supports_paid_five_color_combination
        from quorune.oracle_ir import compile_oracle_card

        card = self.db.lookup("Cascading Cataracts", fuzzy=False)
        body = "Add five mana in any combination of colors."
        expected = {counts for counts in product(range(6), repeat=5) if sum(counts) == 5}

        def witness():
            modes = fixed_mana_modes_from_effect(body)
            self.assertEqual(expected, {tuple(mode.bundle[color] for color in "WUBRG") for mode in modes})
            return modes

        modes = witness()
        with patch("quorune.fixed_mana_abilities._five_colored_mana_modes", return_value=modes[:-1]):
            with self.assertRaises(AssertionError):
                witness()
        for changed in (
            card.oracle_text.replace("five mana", "six mana"),
            card.oracle_text.replace("combination of colors", "combination of types"),
        ):
            self.assertNotEqual("exact", compile_oracle_card(
                replace(card, oracle_text=changed), capability_registry=self.registry,
            ).status)
        session = self.session(71402048)
        source = self.add(session.engine, card.name)
        ability, = (a for a in session.engine._activated_abilities(source) if a.mana["GENERIC"] == 5)
        self.assertTrue(supports_paid_five_color_combination(ability))
        for malformed in (
            replace(ability, tap_source=False), replace(ability, life_payment=1),
            replace(ability, untap_source=True), replace(ability, energy_payment=1),
            replace(ability, fixed_mana_outputs=modes[:-1]),
        ):
            self.assertFalse(supports_paid_five_color_combination(malformed))

    def test_original_prism_can_pay_its_filter_cost_explicitly_then_cast_and_replay(self):
        session,source,spell,target,private=self.filtering_fixture('Mana Prism',71402030,mana={'C':1})
        actions=session.packet('pilot:A',full=True)['decision']['ctx']['legal']['actions']
        offered=next(row for row in actions if row['id'].startswith('activate:'+source.ref+':')
            and row.get('cost_summary',{}).get('m',{}).get('GENERIC')==1)
        before=authoritative_state_hash(session.state)
        command={'action_id':offered['id'],'mana_choice':'G','pay':'auto'}
        self.assertFalse(session.act('pilot:D',command).ok)
        self.assertEqual(before,authoritative_state_hash(session.state))
        result=session.act('pilot:A',command);self.assertTrue(result.ok,result.summary)
        self.assertTrue(session.state.cards[source.object_id].tapped)
        self.assertEqual((0,1),tuple(session.state.players['A'].mana_pool[c] for c in ('C','G')))
        session=self.replay(session,load=True)
        self.cast(session,'A',spell,[target.ref])
        session=self.replay(session,load=True);self.assertIsNone(self.resolve(session))
        self.assertEqual(4,session.engine._numeric_stat(target.object_id,'power'))
        self.assertEqual(0,sum(session.state.players['A'].mana_pool.values()))
        self.private_replay(session,private)

    def test_original_prism_cannot_tap_for_its_own_filter_payment(self):
        session,source,spell,target,private=self.filtering_fixture('Mana Prism',71402031)
        abilities=session.engine._activated_abilities(source)
        priced=next(a for a in abilities if a.mana.get('GENERIC')==1)
        before=authoritative_state_hash(session.state)
        result=session.act('pilot:A',{'action_id':'activate:'+source.ref+':'+priced.ability_id,
            'mana_choice':'G','pay':'auto'})
        self.assertFalse(result.ok,result.summary)
        self.assertEqual(before,authoritative_state_hash(session.state))
        self.assertFalse(session.state.cards[source.object_id].tapped)
        self.private_replay(session,private)

    def test_prepared_filter_plan_rejects_a_paid_mode_before_any_write(self):
        session,source,spell,target,private=self.filtering_fixture('Mana Prism',71402032)
        before=authoritative_state_hash(session.state)
        with self.assertRaises(GameRuleError):
            complete_mana_plan_activations(session.engine,'A',[{'source':source.ref,'bundle':{'G':1}}])
        self.assertEqual(before,authoritative_state_hash(session.state))

    def test_omitting_the_price_guard_is_killed_by_a_fresh_native_cast_witness(self):
        method='test_original_prism_cannot_filter_green_from_zero_mana_for_an_automatic_cast'
        with (patch('quorune.mana_source_discovery._mana_plan_cost_is_supported',return_value=True),
              patch('quorune.mana_ability_runtime.has_ordinary_mana_mode_price',return_value=False)):
            with self.assertRaises(AssertionError):getattr(type(self)(method),method)()


class OrderedHybridManaPlannerTests(unittest.TestCase):
    def test_quote_bounds_combined_life_payments_by_budget_and_current_life(self):
        from quorune import cost_payments as costs
        from quorune.mana import ManaMode, ManaSource, normalize_mana_bundle

        paid = ManaMode({"G": 1}, side_effects=({"op": "pay_life", "amount": 2},))
        first = ManaSource("first", "first", "First", (paid,))
        second = ManaSource("second", "second", "Second", (paid,))
        pool = normalize_mana_bundle(None)
        player = SimpleNamespace(stats={}, mana_pool=pool, life=4)
        host = SimpleNamespace(
            state=SimpleNamespace(players={"A": player}, active_seats=lambda: ("A",)),
            _spendable_mana_pool=lambda *_: pool,
            _snow_mana_pool=lambda *_: pool,
            _mana_restriction_allows=lambda *_: True,
            available_mana_sources=lambda *_args, **_kwargs: (first, second),
        )
        with patch.object(costs, "current_mana_spending_policy", return_value=None):
            quote = costs.cost_affordability_quote(host, "A", spend_context=None)
            self.assertTrue(quote({"G": 2}))
            self.assertFalse(quote({"G": 2}, 2))
            self.assertTrue(quote({"G": 2}, 4))
            self.assertFalse(quote({"G": 2}, 4, exclude_sources={"second"}))
            self.assertFalse(quote({"G": 1}, True))
            self.assertFalse(quote({"G": 1}, -1))
            self.assertTrue(quote({}, 0))
            self.assertEqual(4, player.life)
            player.life = 3
            self.assertFalse(quote({"G": 2}, 4))
            self.assertTrue(costs.cost_is_affordable(host, "A", {"G": 1}, life_budget=3))
            self.assertEqual(3, player.life)
            self.assertEqual(normalize_mana_bundle(None), player.mana_pool)

    def test_maximum_x_counts_each_treasure_once_and_pays_for_filtering(self):
        from quorune import mana_planning as planner
        from quorune.activation_mana_cost import ActivationManaCostOption
        from quorune.mana import ManaMode, ManaModePrice, ManaPlanError, ManaSource, auto_plan_payment
        from quorune.mana_provenance import PlanningManaPool

        pool = PlanningManaPool.capture(SimpleNamespace(mana_pool={}, stats={}))
        funding = planner.ManaPlanFunding(pool, lambda *_: True, None)
        price = ManaModePrice("filter", ActivationManaCostOption("black", {"B": 1}), "activation", None)
        lands = [ManaSource(str(i), str(i), "Land", (ManaMode({"B": 1}),)) for i in range(7)]
        lands.append(ManaSource("filter", "filter", "Filter", (ManaMode({"R": 2}, price=price),)))
        modes = tuple(ManaMode({color: 1}) for color in "WUBRG")
        treasures = [ManaSource(f"T{i}", f"T{i}", "Treasure", modes, treasure=True) for i in range(5)]
        sources = lands + treasures
        with patch.object(planner, "_pool_after_step", side_effect=AssertionError("impossible search")):
            with self.assertRaises(ManaPlanError):
                auto_plan_payment({"GENERIC": 12, "R": 2}, sources, funding=funding)
        auto_plan_payment({"GENERIC": 11, "R": 2}, sources, funding=funding)

    def test_source_count_budget_proves_unreachable_prices_and_keeps_reachable_chains(self):
        from quorune import mana_planning as planner
        from quorune.activation_mana_cost import ActivationManaCostOption
        from quorune.mana import ManaMode, ManaModePrice, ManaPlanError, ManaSource, auto_plan_payment
        from quorune.mana_provenance import PlanningManaPool

        def filter_source(name, cost, output):
            price = ManaModePrice(name, ActivationManaCostOption(name, cost), "activation", None)
            return ManaSource(name, name, name, (ManaMode(output, price=price),))

        pool = PlanningManaPool.capture(SimpleNamespace(mana_pool={}, stats={}))
        blue = filter_source("blue", {"U": 1}, {"C": 3})
        for count in (12, 30):
            candidates = [ManaSource(str(i), str(i), "Artifact", (ManaMode({"C": 1}),))
                          for i in range(count)]
            ids = frozenset(s.object_id for s in candidates)
            maximum = count // 2 - 1
            funding = planner.ManaPlanFunding(pool, lambda *_: True, None, source_budget=(ids, maximum))
            with self.subTest(count=count), patch.object(
                planner, "_pool_after_step", side_effect=AssertionError("unreachable blue filter entered search"),
            ), self.assertRaises(ManaPlanError):
                auto_plan_payment({"GENERIC": maximum + 2}, [*candidates, blue], funding=funding)
            # A single object cannot make U with one mode and then
            # spend that U on its own alternative three-mana mode.
            for choices in ((ManaMode({"U": 1}), *blue.modes), (*blue.modes, ManaMode({"U": 1}))):
                dual = ManaSource("dual", "dual", "Dual", choices)
                with self.subTest(self_seed=count), patch.object(
                    planner, "_pool_after_step", side_effect=AssertionError("alternative funded its own price"),
                ), self.assertRaises(ManaPlanError):
                    auto_plan_payment({"GENERIC": maximum + 2}, [*candidates, dual], funding=funding)
                external = ManaSource("external", "external", "External", (ManaMode({"U": 1}),))
                result = auto_plan_payment({"GENERIC": maximum + 3}, [*candidates, dual, external], funding=funding)
                paid = [step["source"] for step in result.activations]
                self.assertLess(paid.index("external"), paid.index("dual"))
                self.assertEqual(maximum, len(set(paid) & ids))
                self.assertEqual(len(paid), len(set(paid)))
        black = filter_source("black", {"B": 1}, {"U": 1})
        seed = ManaSource("seed", "seed", "Seed", (ManaMode({"B": 1}),))
        result = auto_plan_payment({"GENERIC": 3}, [blue, black, seed], funding=funding)
        self.assertEqual(["seed", "black", "blue"], [step["source"] for step in result.activations])
        with self.assertRaises(ManaPlanError):
            auto_plan_payment({"GENERIC": 3}, [blue, black], funding=funding)

    def test_source_budget_and_life_budget_are_independent(self):
        from quorune.mana import ManaMode, ManaPlanError, ManaSource, auto_plan_payment
        from quorune.mana_planning import ManaPlanFunding
        from quorune.mana_provenance import PlanningManaPool

        pool = PlanningManaPool.capture(SimpleNamespace(mana_pool={}, stats={}))
        free = ManaSource("other", "other", "Other", (ManaMode({"R": 1}),))
        paid = ManaSource("payer", "payer", "Payer",
                          (ManaMode({"C": 2}, side_effects=({"op": "pay_life", "amount": 2},)),))
        ids = frozenset({"payer"})

        def funding(quota, life):
            return ManaPlanFunding(pool, lambda *_: True, None, life_budget=life, source_budget=(ids, quota))

        for invalid in (-1, True, 2):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                funding(invalid, 2)
        for quota, life in ((1, 1), (0, 2)):
            with self.subTest(quota=quota, life=life), self.assertRaises(ManaPlanError):
                auto_plan_payment({"GENERIC": 3}, [free, paid], funding=funding(quota, life))
        result = auto_plan_payment({"GENERIC": 3}, [free, paid], funding=funding(1, 2))
        self.assertEqual({"other", "payer"}, {step["source"] for step in result.activations})
        alternate = auto_plan_payment({"GENERIC": 1}, [paid, free], funding=funding(0, 2))
        self.assertEqual(["other"], [step["source"] for step in alternate.activations])
        with self.assertRaises(ManaPlanError):
            auto_plan_payment({"GENERIC": 3}, [paid, paid], funding=funding(1, 4))
        self.assertFalse(any(pool.mana_pool.values()))

    def test_native_and_host_mana_plans_keep_life_for_a_later_activation_price(self):
        from quorune import mana_planning as planner
        from quorune.activation_mana_cost import ActivationManaCostOption
        from quorune.mana import ManaMode, ManaModePrice, ManaPlanError, ManaSource, auto_plan_payment
        from quorune.mana_provenance import PlanningManaPool

        seed = ManaSource("seed", "seed", "Seed", (
            ManaMode({"W": 1}, side_effects=({"op": "pay_life", "amount": 2},)),
            ManaMode({"W": 1}),
        ))
        price = ManaModePrice(
            "filter", ActivationManaCostOption("white", {"W": 1}, life_payment=2), "activation", None,
        )
        filtered = ManaSource("filter", "filter", "Filter", (ManaMode({"G": 1}, price=price),))
        pool = PlanningManaPool.capture(SimpleNamespace(mana_pool={}, stats={}))

        def plan(budget):
            funding = planner.ManaPlanFunding(pool, lambda *_: True, None, life_budget=budget)
            return auto_plan_payment({"G": 1}, (seed, filtered), funding=funding)

        native = planner._quorune_rules_native
        with patch.object(native, "ordered_fixed_mana_from_fields", wraps=native.ordered_fixed_mana_from_fields) as ordered:
            actual = plan(2)
            with self.assertRaises(ManaPlanError):
                plan(1)
            self.assertEqual([2, 1], [call.kwargs["life_available"] for call in ordered.call_args_list])
        with patch.object(planner, "_prepare_ordered_fixed_mana", return_value=None):
            self.assertEqual(actual, plan(2))
            with self.assertRaises(ManaPlanError):
                plan(1)
            wide_plan = plan(2**90)
        self.assertEqual(wide_plan, plan(2**90))

        self.assertEqual(["seed", "filter"], [step["source"] for step in actual.activations])
        self.assertEqual([], actual.activations[0]["side_effects"])
        self.assertEqual(1, actual.payment["G"])
        self.assertFalse(any(pool.mana_pool.values()))

    def test_fixed_affordability_quote_reuses_priced_sources_and_respects_exclusions(self):
        from quorune import cost_payments as costs
        from quorune.activation_mana_cost import ActivationManaCostOption
        from quorune.mana import ManaMode, ManaModePrice, ManaSource, normalize_mana_bundle
        from quorune.native_rules import native

        if not hasattr(native, "prepare_fixed_mana_quote"):
            self.skipTest("The installed extension has no prepared fixed quote")
        price = ManaModePrice("filter", ActivationManaCostOption("blue", {"U": 1}), "activation", None)
        seed = ManaSource("seed", "seed", "Seed", (ManaMode({"U": 1}),))
        filtered = ManaSource("filter", "filter", "Filter", (ManaMode({"G": 2}, price=price),))
        pool = normalize_mana_bundle(None)
        host = SimpleNamespace(
            state=SimpleNamespace(players={"A": SimpleNamespace(stats={}, mana_pool=pool)}),
            _spendable_mana_pool=lambda *_: pool, _snow_mana_pool=lambda *_: pool,
            available_mana_sources=lambda *_args, **_kwargs: (seed, filtered),
        )
        with (patch.object(costs, "current_mana_spending_policy", return_value=None),
              patch.object(native, "prepare_fixed_mana_quote", wraps=native.prepare_fixed_mana_quote) as prepare,
              patch.object(costs, "deepcopy", side_effect=AssertionError("Copied fixed quote sources"))):
            quote = costs.cost_affordability_quote(host, "A", spend_context=None)
            self.assertTrue(quote({"G": 2}))
            self.assertFalse(quote({"G": 2}, exclude_sources={"seed"}))
            self.assertFalse(quote({"G": 2}, exclude_sources=frozenset({"filter"})))
            self.assertFalse(quote({"G": 3}))
            prepare.assert_called_once()

    def test_shared_fields_keep_exact_bundle_and_ordered_payment_choices(self):
        from quorune import mana_planning as planner
        from quorune.activation_mana_cost import ActivationManaCostOption
        from quorune.mana import ManaMode, ManaModePrice, ManaSource, normalize_mana_bundle
        from quorune.mana_provenance import PlanningManaPool

        price = ManaModePrice("fixture:filter", ActivationManaCostOption("blue", {"U": 1, "GENERIC": 1}), "activation", None)
        output = {"G": 2}
        mode = ManaMode(output, price=price)
        source = ManaSource("filter", "F", "Filter", (mode,))
        groups = ((source, source.modes),)
        pool = PlanningManaPool.capture(SimpleNamespace(mana_pool={"W": 1, "U": 1, "B": 1}, stats={}))
        demand = (normalize_mana_bundle({"G": 2}), 0, normalize_mana_bundle({"B": 1}))
        allows = lambda *_: True

        native = planner._quorune_rules_native
        with (patch.object(native, "exact_mana_payments_from_demand", None, create=True),
              patch.object(native, "ordered_fixed_mana_from_fields", None, create=True)):
            legacy_payments = list(planner.available_mode_payments(mode, pool, allows))
            legacy_order = planner._prepare_ordered_fixed_mana(groups, pool, demand)
        self.assertEqual([{"U": 1, "W": 1}, {"B": 1, "U": 1}], legacy_payments)
        self.assertEqual(legacy_payments, list(planner.available_mode_payments(mode, pool, allows)))
        self.assertEqual([("U", "W"), ("B", "U")], [tuple(bundle) for bundle in legacy_payments])
        self.assertTrue(legacy_order[0])
        self.assertEqual(legacy_order, planner._prepare_ordered_fixed_mana(groups, pool, demand))
        if hasattr(native, "ordered_fixed_mana_from_fields"):
            with (patch.object(native, "exact_mana_payments", side_effect=AssertionError("repacked price")),
                  patch.object(native, "ordered_fixed_mana", side_effect=AssertionError("repacked plan"))):
                self.assertEqual(legacy_payments, list(planner.available_mode_payments(mode, pool, allows)))
                self.assertEqual(legacy_order, planner._prepare_ordered_fixed_mana(groups, pool, demand))
        output["G"] = 1
        self.assertFalse(planner._prepare_ordered_fixed_mana(groups, pool, demand)[0])

    def test_priced_fields_fall_back_to_live_accessors_and_wide_quantities(self):
        from quorune.activation_mana_cost import ActivationManaCostOption
        from quorune.mana import ManaMode, ManaModePrice
        from quorune.mana_planning import available_mode_payments
        from quorune.mana_provenance import PlanningManaPool
        from quorune.replacement.immutable import FrozenMap

        price = ManaModePrice("filter", ActivationManaCostOption("blue", {"U": 1}), "activation", None)
        mode = ManaMode({"G": 1}, price=price)
        pool = PlanningManaPool.capture(SimpleNamespace(mana_pool={"U": 1}, stats={}))
        allows = lambda *_: True
        self.assertEqual([{"U": 1}], list(available_mode_payments(mode, pool, allows)))
        original_get = FrozenMap.__getitem__

        def read(mapping, key):
            return 2 if mapping is price.option.requirements and key == "U" else original_get(mapping, key)

        with patch.object(FrozenMap, "__getitem__", read):
            self.assertEqual([], list(available_mode_payments(mode, pool, allows)))
        pool.mana_pool["U"] = 2**90
        self.assertEqual([{"U": 1}], list(available_mode_payments(mode, pool, allows)))

    def test_granted_cost_reuses_canonical_pairs_without_changing_wire(self):
        from quorune import granted_activation_model as grants
        from quorune.rules.activation.query import _typed_granted_abilities

        pairs = (("GENERIC", 2), ("U", 1))
        spec = grants.GrantedActivatedAbilitySpec("fixture:ability", "fixture:program", "{2}{U}", "Fixture", mana=pairs)
        self.assertIs(pairs, spec.mana)
        activation, = _typed_granted_abilities(SimpleNamespace(), (spec,))
        self.assertEqual({"GENERIC": 2, "W": 0, "U": 1, "B": 0, "R": 0, "G": 0, "C": 0}, activation.mana)
        self.assertEqual(["B", "C", "G", "GENERIC", "R", "U", "W"], list(activation.mana))
        self.assertEqual(dict(pairs), spec.to_dict()["mana"])
        self.assertEqual(spec, grants.GrantedActivatedAbilitySpec.from_dict(spec.to_dict()))
        self.assertEqual((("U", 3),), grants._mana_pairs((("u", 2), ("U", 3), ("u", 0))))
        self.assertEqual((("U", 2**90),), grants._mana_pairs((("U", 2**90),)))
        with self.assertRaisesRegex(grants.AbilityFragmentError, "Unsupported granted-ability mana key"):
            grants._mana_pairs((("ſ", 1),))
        with self.assertRaisesRegex(grants.AbilityFragmentError, "must be nonnegative integers"):
            grants._mana_pairs((("U", True),))

    def test_optional_native_search_preserves_a_required_mana_provider(self):
        from quorune import mana
        from quorune.triggered_mana import FixedManaMode, TriggeredManaOutput

        native = mana._quorune_rules_native
        consume = mana.ManaMode({"G": 2}, side_effects=({"op": "sacrifice_source"},))
        preserve = mana.ManaMode({"G": 2}, side_effects=({"op": "pay_life", "amount": 2},))
        provider = mana.ManaSource("provider", "provider", "Provider", (consume, preserve))
        extra = TriggeredManaOutput("provider", "provider", FixedManaMode.from_bundle({"U": 1}), False)
        snow_mode = mana.ManaMode({"W": 1}, triggered_mana=(extra,))
        snow_source = mana.ManaSource("snow", "snow", "Snow source", (snow_mode,), snow=True)
        grouped = [(provider, provider.modes), (snow_source, snow_source.modes)]
        empty = mana.normalize_mana_bundle(None)
        options = dict(
            starting_pool=empty, starting_snow_pool=empty,
            fixed_need=mana.normalize_mana_bundle({"G": 2, "U": 1}), generic_need=0,
            reserve=empty, snow_required=1, prefer_lower_life_cost=True,
        )

        with patch.object(native, "select_mana_sources", wraps=native.select_mana_sources) as search:
            actual = mana._select_payment_sources(grouped, **options)
        search.assert_called_once()
        self.assertEqual(actual, [(provider, preserve), (snow_source, snow_mode)])

    def test_single_unit_sources_keep_native_minimum_and_tie_breaks(self):
        from itertools import product

        from quorune.mana import ManaMode, ManaPlanError, ManaSource, auto_plan_payment

        def plan(requirements, sources, reserve, pool):
            try:
                return auto_plan_payment(requirements, sources, reserve=reserve, starting_pool=pool)
            except ManaPlanError as error:
                return str(error)

        for colors in product("WU", repeat=4):
            sources = [ManaSource(str(i), f"S{i}", f"Source {i}", (ManaMode({color: 1}),))
                       for i, color in enumerate(colors)]
            for white, blue, generic, have_white, keep_blue in product(range(3), range(3), range(4), range(2), range(2)):
                cost = {"W": white, "U": blue, "GENERIC": generic}
                reserve, pool = {"U": keep_blue}, {"W": have_white}
                actual = plan(cost, sources, reserve, pool)
                with patch("quorune.mana._unit_mana_colors", return_value=None):
                    native = plan(cost, sources, reserve, pool)
                self.assertEqual(native, actual, (colors, cost, reserve, pool))

    def test_equivalent_search_states_preserve_first_tie_and_allow_lower_life_plan(self):
        from quorune.mana import ManaMode, ManaSource, auto_plan_payment

        sources = (
            ManaSource("pain", "A", "Pain", (ManaMode({"U": 2}, side_effects=({"op": "damage_self", "amount": 1},)),)),
            ManaSource("free", "B", "Free", (ManaMode({"U": 2}),)),
            ManaSource("white", "C", "White", (ManaMode({"W": 1}),)),
        )
        cost = {"W": 1, "U": 2}
        earlier = auto_plan_payment(cost, sources)
        cheaper = auto_plan_payment(cost, sources, prefer_lower_life_cost=True)

        self.assertEqual(["pain", "white"], [step["source"] for step in earlier.activations])
        self.assertEqual(["free", "white"], [step["source"] for step in cheaper.activations])
        self.assertEqual(earlier.payment, cheaper.payment)

    def test_filter_input_uses_its_own_spending_context_and_consumes_snow_provenance(self):
        from quorune.activation_mana_cost import ActivationManaCostOption
        from quorune.mana import ManaMode, ManaModePrice, ManaPlanError, ManaSource, auto_plan_payment
        from quorune.mana_planning import ManaPlanFunding
        from quorune.mana_provenance import PlanningManaPool, add_mana
        from quorune.replacement.immutable import FrozenMap

        price = ManaModePrice("ab2", ActivationManaCostOption("black", FrozenMap({"B": 1})), "activation", None)
        filter_source = ManaSource("filter", "F", "Filter", (ManaMode({"G": 2}, price=price),))
        def allows(restriction, context):
            return (restriction, context) == ("activation-only", "activation")

        pool = PlanningManaPool.capture(SimpleNamespace(mana_pool={}, stats={}))
        add_mana(pool, {"B": 1}, snow=True, restriction="activation-only")
        funding = ManaPlanFunding(pool, allows, "spell")
        plan = auto_plan_payment({"G": 2}, [filter_source], funding=funding)
        self.assertEqual({"B": 1}, plan.activations[0]["input"]["payment"])
        self.assertEqual(2, plan.payment["G"])
        self.assertEqual(1, pool.mana_pool["B"])
        intermediate = ManaSource("seed", "S", "Seed", (
            ManaMode({"B": 1}, restriction="activation-only", conditional=True, intermediate_only=True),
        ))
        unseeded = ManaPlanFunding(PlanningManaPool.capture(SimpleNamespace(mana_pool={}, stats={})), allows, "spell")
        plan = auto_plan_payment({"G": 2}, [filter_source, intermediate], funding=unseeded)
        self.assertEqual(["seed", "filter"], [step["source"] for step in plan.activations])
        with self.assertRaises(ManaPlanError):
            auto_plan_payment({"G": 1}, [filter_source], funding=funding, snow_required=1)
        add_mana(pool, {"C": 1}, snow=True)
        plan = auto_plan_payment({"G": 1}, [filter_source], funding=funding, snow_required=1,
                                 starting_pool={"C": 1}, starting_snow_pool={"C": 1})
        self.assertEqual(1, plan.snow_payment["C"])
