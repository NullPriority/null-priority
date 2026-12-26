"""CR608.2c-h: source mutation before independent result-quantity evaluation."""
import scenario_protocol_fixture as scenario
from dataclasses import replace
import unittest
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import load_default_capability_registry
from test_qualified_zone_event_queries import query_record


class SourceCounterQuantityCompilerTests(unittest.TestCase):
    def test_omitting_prefix_preservation_is_killed(self):
        from unittest.mock import patch
        from quorune.compiler import source_counter_quantity_sequences as owner
        text="Whenever this creature attacks, put a +1/+1 counter on it, then create a number of 1/1 red Goblin creature tokens equal to this creature's power."
        def witness():
            ir=compile_oracle_card(query_record(text),capability_registry=load_default_capability_registry(),capability_profile='commander_review')
            self.assertEqual('exact',ir.status,ir.material_residuals)
            self.assertEqual('place_counters',ir.faces[0].nodes[0].effects[0]['op'])
        witness()
        with patch.object(owner,'source_counter_quantity_sequence',return_value=None),self.assertRaises(AssertionError):witness()
    def test_source_counter_prefix_keeps_scalar_quantity_and_printed_order(self):
        for text in ("Whenever this creature attacks, put a +1/+1 counter on it, then create a number of 1/1 red Goblin creature tokens equal to this creature's power.",
                'At the beginning of your upkeep, put a muster counter on this enchantment. Then create a 1/1 red and white Soldier creature token with haste for each muster counter on this enchantment.',
                '{2}, {T}: Put a charge counter on this artifact, then draw a card for each charge counter on it.'):
            with self.subTest(text=text):
                ir=compile_oracle_card(replace(query_record(text),type_line='Artifact Creature — Goblin'),capability_registry=load_default_capability_registry(),capability_profile='commander_review')
                self.assertEqual('exact',ir.status,ir.material_residuals)
                effects=ir.faces[0].nodes[0].effects
                self.assertEqual(2,len(effects));self.assertEqual('place_counters',effects[0]['op'])
                self.assertEqual('$source.zone_object',effects[0]['card'])
                self.assertIn(effects[1]['op'],{'draw','create_token'})

    def test_shared_counter_results_preserve_order_binding_and_closed_source(self):
        from unittest.mock import patch
        from quorune.compiler import source_counter_quantity_sequences as owner

        prefix = "At the beginning of your upkeep, put two omen counters on this enchantment. Then "
        result = ("each player creates X Treasure tokens and this enchantment deals X damage to each player, "
                  "where X is the number of omen counters on this enchantment.")

        def compile_text(text):
            return compile_oracle_card(
                replace(query_record(text), type_line="Enchantment"),
                capability_registry=load_default_capability_registry(),
            )

        def witness():
            ir = compile_text(prefix + result)
            self.assertEqual("exact", ir.status, ir.material_residuals)
            placement, tokens, damage = ir.faces[0].nodes[0].effects
            self.assertEqual("place_counters", placement["op"])
            self.assertEqual("create_distributed_tokens", tokens["op"])
            self.assertEqual("damage_fixed_set", damage["op"])
            self.assertEqual(tokens["token"]["quantity"], damage["amount"])
            self.assertIsNotNone(damage["amount"]["binding_id"])

        witness()
        original = owner._shared_all_player_results

        def reordered(*args, **kwargs):
            identifier, (counter, tokens, damage), schema, mechanics = original(*args, **kwargs)
            return identifier, (counter, damage, tokens), schema, mechanics

        with patch.object(owner, "_shared_all_player_results", side_effect=reordered) as mutation:
            with self.assertRaises(AssertionError):
                witness()
        self.assertGreater(mutation.call_count, 0)
        for boundary in (
            result.replace("number of omen", "number of charge"),
            result.replace("damage to each player", "damage to target player"),
            result.replace("this enchantment deals", "that creature deals"),
        ):
            with self.subTest(boundary=boundary):
                self.assertNotEqual("exact", compile_text(prefix + boundary).status)

    def test_open_context_and_linked_result_do_not_gain_source_reference(self):
        for text in ('Whenever another creature attacks, put a +1/+1 counter on it, then draw a card for each counter on it.',
                'Whenever this creature attacks, put a +1/+1 counter on it, then create the remembered token.',
                "Whenever this creature attacks, put a +1/+1 counter on it, then create a token with power equal to the counter's remembered value."):
            ir=compile_oracle_card(query_record(text),capability_registry=load_default_capability_registry(),capability_profile='commander_review')
            self.assertNotEqual('exact',ir.status)


import json,tempfile
from pathlib import Path
from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from native_database_fixture import native_database_teardown
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition,DeckEntry
from quorune.record import authoritative_state_hash
from scripts.build_test_database import build_fixture_database


class SourceCounterQuantityNativeTests(InheritedNativeFixture,unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary=tempfile.TemporaryDirectory();path=Path(cls.temporary.name)/'source-counter-quantity.sqlite3'
        build_fixture_database([ROOT/'tests/fixtures/bound-effect-program-cards.json',ROOT/'tests/fixtures/source-counter-quantity-cards.json'],path)
        cls.db=CardDatabase(path);cls.registry=load_default_capability_registry()
        cls.deck=DeckDefinition('Source counter quantity',[DeckEntry('Isamaru, Hound of Konda',1,'commander'),DeckEntry('Generic Bound Plains',20)],['Isamaru, Hound of Konda'])

    def test_actual_krenko_reads_after_replaced_counter_and_keeps_old_source_after_blink(self):
        for blinked in (False,True):
            with self.subTest(blinked=blinked):
                s=self.session(608200401+int(blinked))
                source=self.add(s.engine,'Krenko, Tin Street Kingpin');source.acquired_control_turn_count=-1
                self.add(s.engine,'Hardened Scales')
                blink=self.add(s.engine,'Cloudshift',zone='hand') if blinked else None
                land=self.add(s.engine,'Plains') if blinked else None
                self.assert_closed(s,source);self.prepare(s,mana={});self.checkpoint(s)
                original=source.logical_object_id;self.attack(s,[(source,'B')])
                if blinked:
                    self.priority(s,'A');rows=s.packet('pilot:A',full=True)['decision']['ctx']['legal']['actions']
                    mana=next(row for row in rows if row.get('mana_ability') and land.ref in row['id'])
                    self.assertTrue(s.act('pilot:A',{'action_id':mana['id'],'pay':'auto'}).ok)
                    self.cast(s,'A',blink,[source.ref]);self.resolve_top(s)
                    self.assertNotEqual(original,s.state.cards[source.object_id].logical_object_id)
                s=self.replay(s,load=True);self.assertIsNone(self.resolve(s))
                current=s.state.cards[source.object_id]
                self.assertEqual(0 if blinked else 2,current.counters.get('+1/+1',0))
                goblins=[c for c in s.state.cards.values() if c.zone=='battlefield' and c.is_token and c.printed_name=='Goblin Token']
                self.assertEqual(1 if blinked else 3,len(goblins));self.replay(s,load=True)

    def test_actual_insight_engine_draws_from_postcounter_amount_and_keeps_cards_private(self):
        s=self.session(608200403);source=self.add(s.engine,'Insight Engine');source.counters['charge']=2
        self.assert_closed(s,source);self.prepare(s,mana={'C':2});self.checkpoint(s)
        hand=set(s.state.players['A'].zones['hand']);rows=s.packet('pilot:A',full=True)['decision']['ctx']['legal']['actions']
        offered=next(row for row in rows if row['id'].startswith('activate:'+source.ref+':') and not row.get('mana_ability'))
        command={'action_id':offered['id'],'pay':'auto'};before=authoritative_state_hash(s.state)
        self.assertFalse(s.act('pilot:B',command).ok);self.assertEqual(before,authoritative_state_hash(s.state))
        self.assertTrue(s.act('pilot:A',command).ok);s=self.replay(s,load=True);self.assertIsNone(self.resolve(s))
        self.assertEqual(3,s.state.cards[source.object_id].counters['charge'])
        self.assertEqual(len(hand)+3,len(s.state.players['A'].zones['hand']))
        drawn=set(s.state.players['A'].zones['hand'])-hand
        for seat in 'BCD':
            packet=json.dumps(s.packet('pilot:'+seat,full=True))
            for uid in drawn:self.assertNotIn(s.state.cards[uid].ref,packet)
        self.replay(s,load=True)

    def test_actual_aligned_heart_second_spell_creates_postcounter_tokens_with_prowess(self):
        s=self.session(608200404)
        source=self.add(s.engine,'Aligned Heart');source.counters['rally']=1
        spells=[self.add(s.engine,'Memnite',zone='hand',ref='aligned-cast-'+str(i)) for i in range(2)]
        draw=self.add(s.engine,"Chaplain's Blessing",zone='hand');land=self.add(s.engine,'Plains')
        scenario.prepare_checkpoint(self, s, source, draw, mana={})
        self.cast(s,'A',spells[0],[]);self.assertIsNone(self.resolve(s))
        self.assertEqual(1,s.state.cards[source.object_id].counters['rally'])
        self.cast(s,'A',spells[1],[]);s=self.replay(s,load=True);self.assertIsNone(self.resolve(s))
        tokens=[c for c in s.state.cards.values() if c.zone=='battlefield' and c.is_token and c.printed_name=='Monk Token']
        self.assertEqual(2,len(tokens));self.assertEqual(2,s.state.cards[source.object_id].counters['rally'])
        self.priority(s,'A');rows=s.packet('pilot:A',full=True)['decision']['ctx']['legal']['actions']
        mana=next(row for row in rows if row.get('mana_ability') and land.ref in row['id'])
        self.assertTrue(s.act('pilot:A',{'action_id':mana['id'],'pay':'auto'}).ok)
        self.cast(s,'A',draw,[])
        self.assertEqual('trigger.order',s.state.pending_decision.kind)
        ctx=s.packet('pilot:A',full=True)['decision']['ctx']
        self.assertEqual(2,len(ctx['triggers']))
        self.assertTrue(s.act('pilot:A',{'action_id':'order','triggers':[row['id'] for row in ctx['triggers']]}).ok)
        self.assertIsNone(self.resolve(s))
        self.assertTrue(all(s.engine._numeric_stat(token.object_id,'power')==2 for token in tokens))
        self.assertEqual(2,s.state.cards[source.object_id].counters['rally']);self.replay(s,load=True)


    def start_upkeep(self, session, source):
        self.assert_closed(session, source)
        self.prepare(session, mana={})
        from special_trigger_fixture import SpecialTriggerFixture

        SpecialTriggerFixture.begin_prepared_turn(self, session, "A")
        self.until(session, lambda game: game.state.step == "upkeep" and bool(game.state.stack))
        trigger = session.state.stack[-1]
        self.assertEqual(source.object_id, trigger.source_object_id)
        self.assertFalse(trigger.targets)

    def treasure_counts(self, session):
        return {
            seat: sum(card.zone == "battlefield" and card.is_token
                      and card.printed_name == "Treasure Token" and card.controller == seat
                      for card in session.state.cards.values())
            for seat in "ABCD"
        }

    def test_actual_descent_uses_committed_replaced_counter_count_for_treasure_first_and_damage(self):
        from unittest.mock import patch

        session = self.session(608200410)
        source = self.add(session.engine, "Descent into Avernus")
        source.counters["descent"] = 1
        replacement = self.add(session.engine, "Doubling Season")
        self.assert_closed(session, replacement)
        self.start_upkeep(session, source)
        life = {seat: session.state.players[seat].life for seat in "ABCD"}
        expected = {"A": 10, "B": 5, "C": 5, "D": 5}
        actual_at_damage = []
        actual_damage = session.engine.deal_fixed_damage_set_intent

        def observe(*args, **kwargs):
            actual_at_damage.append(self.treasure_counts(session))
            return actual_damage(*args, **kwargs)

        with patch.object(session.engine, "deal_fixed_damage_set_intent", side_effect=observe):
            self.assertIsNone(self.resolve(session))
        self.assertEqual([expected], actual_at_damage)
        self.assertEqual(expected, self.treasure_counts(session))
        self.assertEqual(5, session.state.cards[source.object_id].counters["descent"])
        self.assertEqual({seat: total - 5 for seat, total in life.items()},
                         {seat: session.state.players[seat].life for seat in "ABCD"})
        self.replay(session, load=True)

    def test_actual_descent_departure_uses_last_known_counters_and_zero_makes_no_events(self):
        for counters in (0, 3):
            with self.subTest(counters=counters):
                session = self.session(608200411 + counters)
                source = self.add(session.engine, "Descent into Avernus")
                if counters:
                    source.counters["descent"] = counters
                removal = self.add(session.engine, "Disenchant", zone="hand")
                self.assert_closed(session, removal)
                lands = [self.add(session.engine, "Plains", ref=f"descent-plains-{i}") for i in range(2)]
                self.start_upkeep(session, source)
                life = {seat: session.state.players[seat].life for seat in "ABCD"}
                self.priority(session, "A")
                for land in lands:
                    rows = session.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
                    action = next(row for row in rows if row.get("mana_ability") and land.ref in row["id"])
                    self.assertTrue(session.act("pilot:A", {"action_id": action["id"], "pay": "auto"}).ok)
                self.cast(session, "A", removal, [source.ref])
                self.resolve_top(session)
                self.assertEqual("graveyard", session.state.cards[source.object_id].zone)
                session = self.replay(session, load=True)
                self.assertIsNone(self.resolve(session))
                self.assertEqual(dict.fromkeys("ABCD", counters), self.treasure_counts(session))
                self.assertEqual({seat: total - counters for seat, total in life.items()},
                                 {seat: session.state.players[seat].life for seat in "ABCD"})
                self.replay(session, load=True)

    def test_actual_descent_uses_last_known_counters_when_phased_out(self):
        session = self.session(608200419)
        source = self.add(session.engine, "Descent into Avernus")
        source.counters["descent"] = 2
        phase = self.add(session.engine, "Clever Concealment", zone="hand")
        self.assert_closed(session, phase)
        lands = [self.add(session.engine, "Plains", ref=f"descent-phase-plains-{i}") for i in range(4)]
        self.start_upkeep(session, source)
        self.priority(session, "A")
        life = {seat: session.state.players[seat].life for seat in "ABCD"}
        for land in lands:
            rows = session.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
            action = next(row for row in rows if row.get("mana_ability") and land.ref in row["id"])
            self.assertTrue(session.act("pilot:A", {"action_id": action["id"], "pay": "auto"}).ok)
        self.cast(session, "A", phase, [source.ref])
        self.resolve_top(session)
        self.assertTrue(session.state.cards[source.object_id].phased_out)
        session = self.replay(session, load=True)
        self.assertIsNone(self.resolve(session))
        self.assertEqual(dict.fromkeys("ABCD", 2), self.treasure_counts(session))
        self.assertEqual(2, session.state.cards[source.object_id].counters["descent"])
        self.assertEqual({seat: total - 2 for seat, total in life.items()},
                         {seat: session.state.players[seat].life for seat in "ABCD"})
        self.replay(session, load=True)


class CounterThresholdTokenTests(InheritedNativeFixture, unittest.TestCase):
    """A replacement changes only its own instruction, never the predicate's source."""

    oracle_id = "35906166-71d1-4089-bbe4-4055edb81fb0"
    tearDownClass = native_database_teardown(temporary_attribute=None)

    @classmethod
    def setUpClass(cls):
        from common import DB_PATH

        cls.db = CardDatabase(DB_PATH)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Counter threshold", [
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 30),
        ], ["Isamaru, Hound of Konda"])

    def mission(self, game, count=0, *, seat="A", zone="battlefield"):
        source = self.add(game.engine, "Conquest Mission", seat=seat, zone=zone, ref=f"mission-{seat}")
        self.assertEqual(self.oracle_id, source.oracle_id)
        if count:
            source.counters["quest"] = count
        return source

    def pending(self, game, source, *strict, mana=None):
        entrant = self.add(game.engine, "Memnite", zone="hand")
        scenario.prepare_checkpoint(self, game, source, *strict, mana=mana)
        self.cast(game, "A", entrant)
        self.assertEqual(0, self.trigger_count(game, source))
        self.resolve_top(game)
        self.assertEqual(1, self.trigger_count(game, source))
        self.assertEqual(source.object_id, game.state.stack[-1].source_object_id)
        self.assertEqual("A", game.state.stack[-1].controller)

    def borg(self, game, seat="A"):
        return [card for card in game.state.cards.values() if card.zone == "battlefield"
                and card.is_token and card.printed_name == "Borg Token" and card.controller == seat]

    def quantities(self, game):
        return [(event.details["base_quantity"], len(event.details["objects"]))
                for event in game.state.events if event.code == "token.create"]

    def result(self, game, source, counters, base, *, created=None):
        self.assertIsNone(self.resolve(game))
        self.assertFalse(game.state.stack)
        self.assertFalse(game.state.pending_trigger_batches)
        self.assertEqual(counters, game.state.cards[source.object_id].counters.get("quest", 0))
        actual = base if created is None else created
        self.assertEqual(actual, len(self.borg(game)))
        self.assertEqual([(base, actual)] if base else [], self.quantities(game))

    def test_mission_original_and_entry_scope(self):
        from quorune.rules import source_counter_token_threshold as threshold

        record = self.db.by_oracle_id(self.oracle_id)
        ir = compile_oracle_card(record, capability_registry=self.registry, capability_profile="commander_review")
        self.assertEqual("exact", ir.status, ir.material_residuals)
        node, = ir.faces[0].nodes
        self.assertTrue(node.lowerable and node.exact)
        self.assertEqual((0, len(record.oracle_text)), (node.span.start, node.span.end))
        self.assertEqual(("artifact.enter", "battlefield"), (node.event, node.active_zone))
        self.assertNotIn("one_or_more_event_batch", node.runtime_coverage)
        self.assertIn("current_ability_fragment_required", node.runtime_coverage)
        self.assertTrue(set(threshold.DEPENDENCIES) <= set(node.capability_closure))
        placement, creation = node.effects
        self.assertEqual(("place_counters", "$source.zone_object", "quest", 1),
                         tuple(placement[key] for key in ("op", "card", "counter", "amount")))
        self.assertEqual(("create_token", "$controller"), (creation["op"], creation["controller"]))
        self.assertEqual((6, 1, 2), tuple(creation["quantity"][key] for key in ("minimum", "below", "at_least")))

        game = self.session(6110901)
        source = self.mission(game, zone="hand")
        entrant = self.add(game.engine, "Memnite", zone="hand")
        copy = self.add(game.engine, "Double Major", zone="hand")
        ordinary = self.add(game.engine, "Grizzly Bears", zone="hand")
        scenario.prepare_checkpoint(self, game, source, copy, mana={"W": 1, "C": 3, "G": 2, "U": 1})
        self.cast_for(game, "A", source, reserve={"C": 1, "G": 2, "U": 1})
        self.assertIsNone(self.resolve(game))
        self.cast_for(game, "A", ordinary, reserve={"G": 1, "U": 1})
        self.result(game, source, 0, 0)
        self.cast(game, "A", entrant)
        self.cast(game, "A", copy, [game.state.stack[-1].ref])
        self.resolve_top(game)
        spell_copy = game.state.stack[-1]
        self.assertEqual("spell_copy", spell_copy.kind)
        self.resolve_top(game)
        self.assertTrue(game.state.cards[spell_copy.card_object_id].is_token)
        self.assertEqual(0, self.trigger_count(game, source))
        self.resolve_top(game)
        self.assertEqual(1, self.trigger_count(game, source))
        self.result(game, source, 1, 1)
        self.replay(game, load=True)

        for steal in (False, True):
            with self.subTest(take_control_of_spell=steal):
                game = self.session(6110902 + int(steal))
                source = self.mission(game, seat="B")
                ring = self.add(game.engine, "Sol Ring", zone="hand")
                control = self.add(game.engine, "Aethersnatch", seat="B", zone="hand")
                game.state.players["B"].mana_pool.update({"C": 4, "U": 2})
                scenario.prepare_checkpoint(self, game, source, control, mana={"C": 1})
                self.cast(game, "A", ring)
                if steal:
                    self.cast(game, "B", control, [game.state.stack[-1].ref])
                    self.resolve_top(game)
                self.resolve_top(game)
                current = game.state.cards[ring.object_id]
                self.assertEqual(("A", "B" if steal else "A"), (current.owner, current.controller))
                self.assertEqual(int(steal), self.trigger_count(game, source))
                self.assertIsNone(self.resolve(game))
                self.assertEqual(int(steal), len(self.borg(game, "B")))
                self.assertEqual(int(steal), game.state.cards[source.object_id].counters.get("quest", 0))
                self.replay(game, load=True)

        game = self.session(6110904)
        lattice = self.add(game.engine, "Encroaching Mycosynth")
        source = self.mission(game, zone="hand")
        scenario.prepare_checkpoint(self, game, source, lattice, mana={"W": 1, "C": 2})
        self.cast(game, "A", source)
        self.resolve_top(game)
        self.assertIn("artifact", game.engine._effective_type_parts(game.state.cards[source.object_id])[0])
        self.assertEqual(1, self.trigger_count(game, source))
        self.result(game, source, 1, 1)
        self.replay(game, load=True)

        game = self.session(6110905)
        source = self.mission(game)
        song = self.add(game.engine, "Song of the Dryads", zone="hand")
        ring = self.add(game.engine, "Sol Ring", zone="hand")
        scenario.prepare_checkpoint(self, game, source, song, mana={"G": 1, "C": 3})
        self.cast(game, "A", song, [source.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual({"land"}, game.engine._effective_type_parts(game.state.cards[source.object_id])[0])
        self.cast(game, "A", ring)
        self.result(game, source, 0, 0)
        self.replay(game, load=True)

    def test_mission_postplacement_threshold(self):
        for start, expected in ((0, 1), (4, 1), (5, 2), (6, 2)):
            with self.subTest(start=start):
                game = self.session(6110910 + start)
                source = self.mission(game, start)
                source.counters["charge"] = 9
                self.pending(game, source)
                self.result(game, source, start + 1, expected)
                self.assertEqual(9, game.state.cards[source.object_id].counters["charge"])
                self.replay(game, load=True)

        game = self.session(6110917)
        source = self.mission(game, 5)
        counter = self.add(game.engine, "Stifle", seat="B", zone="hand")
        game.state.players["B"].mana_pool.update({"U": 1})
        self.pending(game, source, counter)
        self.cast(game, "B", counter, [game.state.stack[-1].ref])
        self.result(game, source, 5, 0)
        self.replay(game, load=True)

    def test_mission_counter_replacements_and_rollback(self):
        from runtime_assertion_support import assert_rejected_action_preserves_state_hash

        cases = (("Solemnity", 5, 5, 1), ("Solemnity", 6, 6, 2),
                 ("Vorinclex, Monstrous Raider", 4, 6, 2))
        for index, (name, start, final, quantity) in enumerate(cases):
            with self.subTest(replacement=name, start=start):
                game = self.session(6110920 + index)
                source = self.mission(game, start)
                replacement = (self.add(game.engine, "Solemnity") if name == "Solemnity"
                               else self.add(game.engine, "Vorinclex, Monstrous Raider"))
                self.pending(game, source, replacement)
                self.result(game, source, final, quantity)
                self.replay(game, load=True)

        game = self.session(6110923)
        source = self.mission(game, 2)
        first = self.add(game.engine, "Vorinclex, Monstrous Raider")
        second = self.add(game.engine, "Doubling Season")
        private = self.add(game.engine, "Disenchant", zone="hand", ref="hidden-counter-response")
        self.pending(game, source, first, second)
        self.assertEqual("replacement.order", self.resolve(game).kind)
        self.assertEqual(2, game.state.cards[source.object_id].counters["quest"])
        self.assertFalse(self.quantities(game))
        self.assertIsNone(game.packet("pilot:B", full=True)["decision"])
        self.assertNotIn(private.ref, json.dumps(game.packet("pilot:C", full=True)))
        options = game.packet("pilot:A", full=True)["decision"]["ctx"]["options"]
        self.assertEqual(2, len(options))
        choose = {"action_id": "choose", "replacement": options[0]["id"]}
        assert_rejected_action_preserves_state_hash(self, game, "pilot:B", choose)
        assert_rejected_action_preserves_state_hash(self, game, "pilot:A", {**choose, "replacement": "unknown"})
        game = self.replay(game, load=True)
        self.assertEqual(options, game.packet("pilot:A", full=True)["decision"]["ctx"]["options"])
        scenario.accepted_action(self, game.act, "pilot:A", choose)
        self.result(game, source, 6, 2, created=4)
        self.replay(game, load=True)

    def test_mission_departure_and_reentry(self):
        for index, (spell, count, quantity) in enumerate((
            ("Disenchant", 5, 1), ("Disenchant", 6, 2), ("Flicker of Fate", 6, 2),
        )):
            with self.subTest(response=spell, original=count):
                game = self.session(6110930 + index)
                source = self.mission(game, count)
                unrelated = self.mission(game, 0 if count == 6 else 8, seat="C")
                response = (self.add(game.engine, "Disenchant", seat="B", zone="hand") if spell == "Disenchant"
                            else self.add(game.engine, "Flicker of Fate", seat="B", zone="hand"))
                game.state.players["B"].mana_pool.update({"W": 1, "C": 1})
                self.pending(game, source, response)
                incarnation = game.state.cards[source.object_id].logical_object_id
                self.cast(game, "B", response, [source.ref])
                self.resolve_top(game)
                current = game.state.cards[source.object_id]
                self.assertNotEqual(incarnation, current.logical_object_id)
                self.assertEqual("graveyard" if spell == "Disenchant" else "battlefield", current.zone)
                game = self.replay(game, load=True)
                self.result(game, source, 0, quantity)
                self.assertEqual(0 if count == 6 else 8, game.state.cards[unrelated.object_id].counters.get("quest", 0))
                self.replay(game, load=True)

        game = self.session(6110933)
        source = self.mission(game, 5)
        theft = self.add(game.engine, "Word of Seizing", zone="hand", seat="B")
        game.state.players["B"].mana_pool.update({"R": 2, "C": 3})
        self.pending(game, source, theft)
        self.cast(game, "B", theft, [source.ref])
        self.resolve_top(game)
        self.assertEqual("B", game.state.cards[source.object_id].controller)
        self.assertEqual("A", game.state.stack[-1].controller)
        self.result(game, source, 6, 2)
        self.assertFalse(self.borg(game, "B"))
        self.replay(game, load=True)

        for remove in (False, True):
            with self.subTest(depart_after_response=remove):
                game = self.session(6110934 + int(remove))
                source = self.mission(game, 6)
                hexmage = self.add(game.engine, "Vampire Hexmage", seat="B")
                spell = self.add(game.engine, "Disenchant", zone="hand", seat="B")
                game.state.players["B"].mana_pool.update({"W": 1, "C": 1})
                self.pending(game, source, hexmage, spell)
                self.priority(game, "B")
                actions = game.packet("pilot:B", full=True)["decision"]["ctx"]["legal"]["actions"]
                ability, = [a for a in actions if a["id"].startswith("activate:" + hexmage.ref + ":")]
                scenario.accepted_action(self, game.act, "pilot:B",
                                         {"action_id": ability["id"], "targets": [source.ref], "pay": "auto"})
                self.resolve_top(game)
                self.assertFalse(game.state.cards[source.object_id].counters)
                if remove:
                    self.cast(game, "B", spell, [source.ref])
                    self.resolve_top(game)
                game = self.replay(game, load=True)
                self.result(game, source, 0 if remove else 1, 1)
                self.replay(game, load=True)

    def test_mission_simultaneous_entries_and_order(self):
        from runtime_assertion_support import assert_rejected_action_preserves_state_hash

        game = self.session(6110940)
        source = self.mission(game, 4)
        other = self.mission(game, seat="B")
        self.add(game.engine, "Memnite", zone="graveyard")
        self.add(game.engine, "Ornithopter", zone="graveyard")
        self.add(game.engine, "Sol Ring", zone="graveyard", seat="B")
        hidden = self.add(game.engine, "Disenchant", zone="hand", ref="mission-private-removal")
        return_all = self.add(game.engine, "Open the Vaults", zone="hand")
        scenario.prepare_checkpoint(self, game, source, other, return_all, mana={"C": 4, "W": 2})
        self.cast(game, "A", return_all)
        self.assertEqual("trigger.order", self.resolve(game).kind)
        self.assertIsNone(game.packet("pilot:B", full=True)["decision"])
        for seat in "BCD":
            self.assertNotIn(hidden.ref, json.dumps(game.packet("pilot:" + seat, full=True)))
        rows = game.packet("pilot:A", full=True)["decision"]["ctx"]["triggers"]
        refs = [row["id"] for row in rows]
        self.assertEqual(2, len(set(refs)))
        order = {"action_id": "order", "triggers": refs[::-1]}
        assert_rejected_action_preserves_state_hash(self, game, "pilot:B", order)
        assert_rejected_action_preserves_state_hash(self, game, "pilot:A", {**order, "triggers": [refs[0]] * 2})
        game = self.replay(game, load=True)
        scenario.accepted_action(self, game.act, "pilot:A", order)
        self.assertEqual(["A", "A", "B"], [item.controller for item in game.state.stack])
        self.assertEqual(2, self.trigger_count(game, source))
        self.assertEqual(1, self.trigger_count(game, other))
        self.resolve_top(game)
        self.assertEqual((0, 1), (len(self.borg(game)), len(self.borg(game, "B"))))
        for total, count in ((5, 1), (6, 3)):
            self.resolve_top(game)
            self.assertEqual(total, game.state.cards[source.object_id].counters["quest"])
            self.assertEqual(count, len(self.borg(game)))
        self.assertEqual([(1, 1), (1, 1), (2, 2)], self.quantities(game))
        self.assertFalse(game.state.stack)
        self.replay(game, load=True)

    def test_mission_token_replacements_and_no_loop(self):
        for start, base in ((4, 1), (5, 2)):
            with self.subTest(start=start):
                game = self.session(6110950 + start)
                source = self.mission(game, start)
                multiplier = self.add(game.engine, "Parallel Lives")
                anthems = [self.add(game.engine, "Glorious Anthem", ref=f"anthem-{n}") for n in range(2)]
                self.pending(game, source, multiplier, *anthems)
                self.result(game, source, start + 1, base, created=base * 2)
                for token in self.borg(game):
                    self.assertEqual("A", token.owner)
                    printed = game.engine._copyable_characteristics(token)
                    self.assertEqual("Token Artifact Creature — Borg", printed["type_line"])
                    self.assertFalse(printed.get("colors"))
                    self.assertFalse(printed.get("keywords"))
                    self.assertFalse(printed.get("ability_fragments"))
                    self.assertEqual(("1", "1"), (printed["power"], printed["toughness"]))
                    self.assertEqual((3, 3), tuple(game.engine._numeric_stat(token.object_id, stat)
                                                   for stat in ("power", "toughness")))
                self.replay(game, load=True)

    def test_mission_missing_lki_and_schema_withdrawal(self):
        from copy import deepcopy
        from unittest.mock import patch
        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.card_programs.descriptor_requirements import typed_result_amount_runtime_dependencies
        from quorune.rules import source_counter_token_threshold as threshold

        self.assert_shared_capability_required(self.oracle_id, threshold.CAPABILITY)
        self.assert_shared_capability_required(self.oracle_id, "quantity_expression.scalar_effect_amount")
        game = self.session(6110960)
        source = self.mission(game)
        spell = self.add(game.engine, "Disenchant", zone="hand")
        self.pending(game, source, spell, mana={"W": 1, "C": 1})
        self.cast(game, "A", spell, [source.ref])
        self.resolve_top(game)
        self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
        item = game.state.stack[-1]
        program, = game.engine.semantics.programs_for_oracle(self.oracle_id)
        placement, token = program.effects
        quantity = token["quantity"]
        with self.assertRaises(ValueError):
            typed_result_amount_runtime_dependencies(quantity, mechanics=())
        self.assertEqual(1, threshold.resolve(game.engine, quantity, item))
        incomplete = deepcopy(item)
        incomplete.context["scalar_reference_snapshots"]["source"].pop("counters")
        with self.assertRaises(ValueError):
            threshold.resolve(game.engine, quantity, incomplete)
        self.result(game, source, 0, 1)
        self.replay(game, load=True)

        def bind(candidate):
            return bind_semantic_program_runtime(candidate, capability_registry=self.registry,
                                                 profile="commander_review")

        self.assertTrue(bind(program)["strict"])
        keep = tuple(cap for cap in program.capability_dependencies if cap != threshold.CAPABILITY)
        missing = replace(program, capability_dependencies=keep,
                          capability_closure=self.registry.closure(keep, profile="commander_review").to_dict())
        self.assertIn("capability:undeclared_runtime_dependency:" + threshold.CAPABILITY, bind(missing)["blockers"])
        no_token_check = {"all": [{"field": "controller", "op": "eq", "value": "$source.controller"}]}
        for changed in (
            replace(program, event_condition=no_token_check),
            replace(program, coverage=[key for key in program.coverage if key != threshold.MECHANIC]),
            replace(program, coverage=[*program.coverage, "one_or_more_event_batch"]),
            replace(program, coverage=[*program.coverage, "intervening_condition"]),
            replace(program, effects=[token, placement]),
            replace(program, effects=[token]),
            replace(program, effects=[placement, token, token]),
            replace(program, effects=[{**placement, "counter": "charge"}, token]),
            replace(program, effects=[{**placement, "card": "$source"}, token]),
            replace(program, effects=[{**placement, "amount": True}, token]),
            replace(program, effects=[placement, {**token, "controller": "$source.controller"}]),
            replace(program, effects=[placement, {**token, "quantity": {**quantity, "minimum": 5}}]),
            replace(program, effects=[placement, {**token, "quantity": {**quantity, "count": "$context.amount"}}]),
        ):
            with self.subTest(program=changed):
                self.assertFalse(bind(changed)["strict"])

        record = self.db.by_oracle_id(self.oracle_id)
        for old, new in (("a nontoken", "another nontoken"), ("you control", "an opponent controls"),
                         ("six or more", "five or more"), ("quest", "charge"),
                         ("Borg artifact", "Borg"), ("two of those", "three of those")):
            changed = replace(record, oracle_text=record.oracle_text.replace(old, new))
            ir = compile_oracle_card(changed, capability_registry=self.registry, capability_profile="commander_review")
            self.assertNotEqual("exact", ir.status, new)

        def witness():
            match = self.session(6110961)
            original = self.mission(match, 5)
            self.pending(match, original)
            self.result(match, original, 6, 2)

        witness()
        with patch.object(threshold, "resolve", return_value=1) as omitted:
            with self.assertRaises(AssertionError):
                witness()
            omitted.assert_called()
