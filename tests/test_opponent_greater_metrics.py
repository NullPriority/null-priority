"""Current per-opponent comparisons shared by conditions and activation rules."""
import json,unittest
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import patch
from quorune.player_maximum_model import PlayerMaximumSpec
from quorune.player_maximum import opponent_has_greater_metric,current_player_maximum
from quorune.compiler.player_maximum_templates import opponent_more_metric_condition
from quorune.continuous_conditions import FixedPublicStateConditionSpec
from quorune.object_query import ObjectQueryResult
import test_fixed_creature_power_damage as records
import test_recipient_control as recipients
import test_player_maximum_control as maximum_fixtures
from inherited_composition_fixture import InheritedNativeFixture
import scenario_protocol_fixture as scenario
from runtime_assertion_support import assert_rejected_action_preserves_state_hash
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import load_default_capability_registry


class OpponentGreaterMetricModelCompilerTests(unittest.TestCase):
    def world(self,counts=(3,2,2,0)):
        players={seat:SimpleNamespace(in_game=True,life=value,zones={'hand':list(range(value))}) for seat,value in zip('ABCD',counts)}
        cards={}
        for seat,value in zip('ABCD',counts):
            for i in range(value):
                key=seat+str(i);cards[key]=SimpleNamespace(object_id=key,ref=key,owner='D',controller=seat,zone='battlefield',phased_out=False)
        return SimpleNamespace(players=players,turn_order=list('ABCD'),cards=cards)

    def row(self,card):
        return ObjectQueryResult(card.object_id,card.ref,'Land','D',card.controller,'battlefield',types=('land',))

    def test_comparison_is_per_opponent_not_sum_tie_or_ownership(self):
        spec=PlayerMaximumSpec('land_count')
        for counts,expected in (((3,2,2,0),False),((3,3,0,0),False),((3,4,0,0),True),((0,0,0,0),False)):
            with self.subTest(counts=counts):
                state=self.world(counts)
                self.assertEqual(expected,opponent_has_greater_metric(state,'A',spec,public_object_resolver=self.row))
        state=self.world((3,4,0,0));state.players['B'].in_game=False
        self.assertFalse(opponent_has_greater_metric(state,'A',spec,public_object_resolver=self.row))
        state=self.world((3,4,0,0));state.cards['B0'].phased_out=True
        self.assertFalse(opponent_has_greater_metric(state,'A',spec,public_object_resolver=self.row))

    def test_public_life_hand_and_legacy_maximum_remain_distinct(self):
        state=self.world((3,2,2,0))
        for metric in ('life','hand_count'):
            spec=PlayerMaximumSpec(metric)
            self.assertFalse(opponent_has_greater_metric(state,'A',spec));self.assertEqual('A',current_player_maximum(state,spec))
            self.assertTrue(opponent_has_greater_metric(state,'B',spec))
        with self.assertRaises(ValueError):opponent_has_greater_metric(state,'Z',PlayerMaximumSpec('life'))
        with self.assertRaises(ValueError):opponent_has_greater_metric(state,'A',PlayerMaximumSpec('land_count'))

    def test_closed_boolean_codec_and_comparison_grammar(self):
        for text,metric in (('an opponent controls more lands than you','land_count'),('an opponent has more life than you','life'),
                ('an opponent has more cards in hand than you','hand_count'),('an opponent controls more creatures than you','creature_count')):
            condition=opponent_more_metric_condition(text);self.assertEqual(metric,condition.fact_parameter)
            self.assertEqual(condition,FixedPublicStateConditionSpec.from_dict(condition.to_dict()))
            for change in ({'amount':2},{'schema_version':True},{'fact_parameter':'unknown'}):
                with self.subTest(change=change),self.assertRaises(ValueError):FixedPublicStateConditionSpec.from_dict({**condition.to_dict(),**change})
        for text in ('opponents control more lands than you','an opponent controls as many lands as you','an opponent has more unknown things than you'):
            self.assertIsNone(opponent_more_metric_condition(text))
        text='When this creature enters, if an opponent controls more lands than you, create a Treasure token.'
        ir=compile_oracle_card(records.card_record(text,type_line='Creature — Scout'),capability_registry=load_default_capability_registry(),capability_profile='commander_review')
        self.assertEqual('exact',ir.status,ir.material_residuals)

    def test_fresh_comparison_witness_kills_summing_opponents(self):
        from quorune import player_maximum
        method='test_comparison_is_per_opponent_not_sum_tie_or_ownership';getattr(type(self)(method),method)()
        def wrong(state,actor,spec,**kwargs):
            values=dict(player_maximum.current_player_metric_values(state,spec,**kwargs))
            return sum(v for p,v in values.items() if p!=actor)>values[actor]
        with patch(__name__+'.opponent_has_greater_metric',wrong):
            with self.assertRaises(AssertionError):getattr(type(self)(method),method)()


PRIEST = "Priest of the Blessed Graf"
PRIEST_ID = "726dbbce-cd5e-4605-aa1d-ae5ec80cc8cf"


class OpponentGreaterMetricNativeTests(InheritedNativeFixture,unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from tempfile import TemporaryDirectory
        from pathlib import Path
        from common import ROOT
        from fixture_db_support import write_fixture_card_subset
        from native_database_fixture import finish_native_database
        from scripts.build_test_database import build_fixture_database

        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        fixtures = ROOT / "tests/fixtures"
        path = folder / "opponent-metrics.sqlite3"
        subset = [
            write_fixture_card_subset(fixtures, folder, file, names)
            for file, names in (
                ("bound-effect-program-cards.json", {"Generic Bound Plains"}),
                ("p2-support-catalog.json", {PRIEST, "Promise of Bunrei"}),
                ("shared-card-records.json", {"Stifle", "Time Warp", "Dryad Arbor", "Soul Warden", "Parallel Lives",
                                              "Vedalken Orrery"}),
                ("counter-then-phase-out-cards.json", {"Slip Out the Back"}),
                ("additional-end-step-cards.json", {"Y'shtola Rhul"}),
            )
        ]
        build_fixture_database([fixtures / "recipient-control-cards.json", *subset], path)
        finish_native_database(cls, path, deck_name="Control recipient roles", commander="Sliver Hivelord",
                               land="Generic Bound Plains")
    scene=recipients.RecipientControlNativeTests.scene
    reject=recipients.RecipientControlNativeTests.reject
    finish=recipients.RecipientControlNativeTests.finish
    finish_turn=recipients.RecipientControlNativeTests.finish_turn

    def prepare(self,s,*,mana):
        if getattr(self,'late_setup',False):maximum_fixtures.PlayerMaximumNativeTests.prepare(self,s,mana=mana)
        else:InheritedNativeFixture.prepare(self,s,mana=mana)

    def _priest_board(self, counts, *, seed=812100, late=False, mountains=0):
        game = self.session(seed)
        game.state.config.semantic_policy = "trusted_only"
        source = self.add(game.engine, PRIEST, zone="hand" if late else "battlefield")
        self.assertEqual(PRIEST_ID, source.oracle_id)
        self.assert_closed(game, source)
        private = self.add(game.engine, "Counterspell", seat="C", zone="hand", ref="kept-private-C")
        lands = {}
        for seat, count in zip("ABCD", counts):
            lands[seat] = [self.add(game.engine, "Mountain" if seat == "B" and i < mountains else "Island",
                                    seat=seat, ref=f"graf-{seat}-{i}") for i in range(count)]
        return game, source, lands, private

    def _enter_end_step(self, game, *, warp=None):
        from quorune.engine import TURN_STEPS

        self.prepare(game, mana={"C": 3, "U": 2} if warp else {})
        game.engine.permissions.invalidate_current()
        game.state.pending_decision = None
        game.state.phase, game.state.step = "postcombat_main", "main"
        game.state.phase_index = TURN_STEPS.index(("postcombat_main", "main"))
        game.state.priority_passes = []
        game.engine._grant_priority("A")
        game.engine.pump()
        self.checkpoint(game)
        if warp:
            self.cast_for(game, "A", warp, ["A"])
            self.assertIsNone(self.resolve(game))
        self.until(game, lambda s: s.state.step == "end_step")

    def _tap_lands(self, game, seat, lands):
        self.priority(game, seat)
        for land in lands:
            card = game.state.cards[land.object_id]
            ability, = game.engine._activated_abilities(card)
            scenario.accepted_action(self, game.act, "pilot:" + seat,
                                     {"action_id": f"activate:{card.ref}:{ability.ability_id}"})

    @staticmethod
    def _graf_tokens(game):
        return [card for card in game.state.cards.values()
                if card.zone == "battlefield" and card.is_token and "spirit" in game.engine._effective_type_parts(card)[1]]

    def test_end_step_land_comparison_triggers_before_any_count(self):
        for response in (None, "Unsummon", "Turn Against", "Stifle"):
            with self.subTest(response=response):
                game, source, lands, private = self._priest_board(
                    (0, 5 if response else 0, 0, 0), mountains=int(response == "Turn Against"),
                )
                if response:
                    reply = self.add(game.engine, response, seat="B", zone="hand")
                self._enter_end_step(game)
                trigger, = game.state.stack
                self.assertEqual((1, "A"), (self.trigger_count(game, source), trigger.controller))
                self.assertFalse(trigger.targets)
                if response:
                    self._tap_lands(game, "B", lands["B"][:5 if response == "Turn Against" else 1])
                    self.cast_for(game, "B", reply, [trigger.ref if response == "Stifle" else source.ref])
                    game = self.replay(game, load=True)
                    self.resolve_top(game)
                    self.assertEqual(int(response != "Stifle"), self.trigger_count(game, source))
                    if response == "Turn Against":
                        self.assertEqual("B", game.state.cards[source.object_id].controller)
                    if response == "Unsummon":
                        self.assertEqual("hand", game.state.cards[source.object_id].zone)
                self.assertIsNone(self.resolve(game))
                self.assertEqual(["A"] * int(response in ("Unsummon", "Turn Against")),
                                 [token.controller for token in self._graf_tokens(game)])
                self.finish(game, private)

        # Flash in after the boundary. There is no retroactive trigger or opponent-end-step trigger.
        game, source, lands, private = self._priest_board((2, 3, 0, 0), late=True)
        self.add(game.engine, "Vedalken Orrery")
        plains = self.add(game.engine, "Generic Bound Plains")
        self._enter_end_step(game)
        self._tap_lands(game, "A", [plains, *lands["A"]])
        self.cast_for(game, "A", source)
        self.resolve_top(game)
        self.assertEqual("battlefield", game.state.cards[source.object_id].zone)
        self.assertEqual(0, self.trigger_count(game, source))
        self.until(game, lambda s: s.state.active_player == "B" and s.state.step == "end_step")
        self.assertEqual(0, self.trigger_count(game, source))
        self.finish(game, private)

        game, source, _, private = self._priest_board((0, 1, 0, 0))
        warp = self.add(game.engine, "Time Warp", zone="hand")
        self._enter_end_step(game, warp=warp)
        sequence = game.state.turn_sequence
        self.assertEqual(1, self.trigger_count(game, source))
        self.assertIsNone(self.resolve(game))
        self.until(game, lambda s: s.state.turn_sequence > sequence and s.state.step == "end_step")
        self.assertEqual(("A", 1), (game.state.active_player, self.trigger_count(game, source)))
        self.assertIsNone(self.resolve(game))
        self.assertEqual(2, len(self._graf_tokens(game)))
        self.finish(game, private)

        from quorune.additional_end_step_model import current_end_step

        game, source, _, private = self._priest_board((0, 1, 0, 0))
        druid = self.add(game.engine, "Y'shtola Rhul")
        self._enter_end_step(game)
        turn = game.state.turn_sequence
        for ordinal in (1, 2):
            self.until(game, lambda s: (step := current_end_step(s.state)) is not None and step.ordinal == ordinal)
            self.until(game, lambda s: s.state.pending_decision.kind == "semantic.target")
            scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "choose", "targets": [druid.ref]})
            self.until(game, lambda s: s.state.pending_decision.kind == "priority")
            self.assertEqual((turn, 1), (game.state.turn_sequence, self.trigger_count(game, source)))
            self.assertIsNone(self.resolve(game))
            self.assertEqual(ordinal, len(self._graf_tokens(game)))
            druid = game.state.cards[druid.object_id]
        self.finish(game, private)

    def test_spirit_quantity_counts_current_opponents_strictly_ahead(self):
        for counts, expected in (((2, 2, 1, 0), 0), ((2, 5, 2, 0), 1), ((2, 3, 3, 1), 2), ((2, 4, 3, 4), 3)):
            with self.subTest(counts=counts):
                game, source, lands, private = self._priest_board(counts)
                self._enter_end_step(game)
                self.assertEqual(1, self.trigger_count(game, source))
                self.assertIsNone(self.resolve(game))
                self.assertEqual(expected, len(self._graf_tokens(game)))
                self.finish(game, private)

        for change, expected in (("unchanged", 3), ("bounce", 2), ("phased", 2), ("departure", 2)):
            with self.subTest(change=change):
                game, source, lands, private = self._priest_board((2, 3, 2, 2))
                lands["B"][0].owner = "A"
                tree = self.add(game.engine, "Dryad Arbor", seat="C")
                game.engine.create_token("D", name="Forest Token", characteristics={"type_line": "Token Land — Forest"})
                if change in ("bounce", "phased"):
                    spell = self.add(game.engine, "Boomerang" if change == "bounce" else "Slip Out the Back",
                                     seat="B", zone="hand")
                self._enter_end_step(game)
                self.assertEqual(1, self.trigger_count(game, source))
                if change == "departure":
                    trigger, = game.state.stack
                    self.priority(game, "D")
                    self.assertIn("pilot:D", game.pending_principals())
                    scenario.accepted_action(self, game.act, "pilot:D",
                                             {"action_id": "concede", "choices": {"confirm_concede": True}})
                    self.assertFalse(game.state.players["D"].in_game)
                    self.assertEqual([trigger.ref], [item.ref for item in game.state.stack])
                if change in ("bounce", "phased"):
                    self._tap_lands(game, "B", lands["B"][:2 if change == "bounce" else 1])
                    self.cast_for(game, "B", spell, [tree.ref if change == "phased" else lands["B"][2].ref])
                    game = self.replay(game, load=True)
                    self.resolve_top(game)
                    if change == "phased":
                        self.assertTrue(game.state.cards[tree.object_id].phased_out)
                self.assertIsNone(self.resolve(game))
                self.assertEqual(expected, len(self._graf_tokens(game)))
                if change == "departure":
                    self.replay(game, load=True)
                else:
                    self.finish(game, private)

        from quorune.player_maximum import count_opponents_with_more_lands
        from quorune.rules.variant_spec import Variant, VariantSpec

        game, _, _, _ = self._priest_board((1, 2, 5, 3))
        game.state.config.multiplayer = VariantSpec.resolve(
            Variant.ALTERNATING_TEAMS, tuple("ABCD"), teams=tuple("xyxy"), radius=None,
        )
        self.assertEqual(2, count_opponents_with_more_lands(
            game.state, "A", public_object_resolver=game.engine._public_object_query_result,
        ))

    def test_end_step_spirits_are_white_flying_and_enter_as_one_group(self):
        for doubled in (False, True):
            with self.subTest(doubled=doubled):
                game, source, _, private = self._priest_board((0, 1, 1, 0))
                # Keep a real blocking choice open alongside the illegal ground block.
                hawk = self.add(game.engine, "Scouting Hawk", seat="B")
                observer = self.add(game.engine, "Soul Warden", seat="B")
                bear = self.add(game.engine, "Grizzly Bears", seat="B")
                warp = self.add(game.engine, "Time Warp", zone="hand")
                if doubled:
                    self.add(game.engine, "Parallel Lives")
                self._enter_end_step(game, warp=warp)
                self.assertEqual(1, self.trigger_count(game, source))
                assert_rejected_action_preserves_state_hash(self, game, "pilot:B", {"action_id": "pass"})
                assert_rejected_action_preserves_state_hash(
                    self, game, "pilot:A", {"action_id": "choose", "quantity": 17},
                )
                game = self.replay(game, load=True)
                self.resolve_top(game)
                tokens = self._graf_tokens(game)
                count = 4 if doubled else 2
                self.assertEqual(count, len(tokens))
                self.assertEqual(1, len({token.zone_timestamp for token in tokens}))
                for token in tokens:
                    self.assertEqual(("A", "A"), (token.controller, token.owner))
                    self.assertEqual({"W"}, set(game.engine._effective_card_data(token)["colors"]))
                    self.assertIn("flying", game.engine._combat_keywords(token))
                    self.assertEqual((1, 1), tuple(game.engine._numeric_stat(token.object_id, stat)
                                                  for stat in ("power", "toughness")))
                self.until(game, lambda s: s.state.pending_decision.kind == "priority")
                self.assertEqual(count, self.trigger_count(game, observer))
                self.assertIsNone(self.resolve(game))
                self.assertEqual(40 + count, game.state.players["B"].life)
                self.attack(game, [(tokens[0], "B")])
                self.until(game, lambda s: s.state.pending_decision.kind == "combat.blockers")
                self.assertEqual("A", game.state.active_player)
                self.assertIn("pilot:B", game.pending_principals())
                legal = game.packet("pilot:B", full=True)["decision"]["ctx"]["legal_blocks"]
                self.assertIn(tokens[0].ref, legal[hawk.ref])
                self.assertNotIn(tokens[0].ref, legal.get(bear.ref, ()))
                assert_rejected_action_preserves_state_hash(
                    self, game, "pilot:B", {"action_id": "block", "blocks": {bear.ref: tokens[0].ref}},
                )
                scenario.accepted_action(self, game.act, "pilot:B", {"action_id": "block", "blocks": {}})
                self.until(game, lambda s: s.state.players["B"].life == 39 + count)
                self.finish(game, private)

    def test_spirit_trigger_pair_rejects_crossed_definitions_and_missing_producers(self):
        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.replacement.immutable import thaw_value
        from quorune.rules.scheduled_player_shapes import LAND_LEAD_TOKEN_CAPABILITY, land_lead_token_effect
        from quorune.source_sacrifice_model import (
            SACRIFICE_TOKEN_CAPABILITY, fixed_source_sacrifice_effect, sacrifice_for_spirits_effect,
        )

        def strict(program):
            return bind_semantic_program_runtime(
                program, capability_registry=self.registry, profile="commander_review",
            )["strict"]

        game, priest, _, _ = self._priest_board((0, 1, 0, 0))
        promise = self.add(game.engine, "Promise of Bunrei")
        self.assertEqual("6158ab85-a929-472c-9618-8e76d2d4b228", promise.oracle_id)
        self.assert_closed(game, promise)
        flying = land_lead_token_effect()
        sacrifice = sacrifice_for_spirits_effect()
        wrong_colors = {**flying, "characteristics": {**flying["characteristics"], "colors": []}}
        grounded = {**flying, "characteristics": {k: v for k, v in flying["characteristics"].items() if k != "keywords"}}
        for card, capability, effect, malformed in (
            (priest, LAND_LEAD_TOKEN_CAPABILITY, flying,
             (sacrifice, wrong_colors, grounded, {**flying, "quantity": 4})),
            (promise, SACRIFICE_TOKEN_CAPABILITY, sacrifice, (flying, fixed_source_sacrifice_effect())),
        ):
            with self.subTest(card=card.oracle_id):
                ability, = game.engine.semantics.programs_for_oracle(card.oracle_id)
                self.assertTrue(strict(ability))
                self.assertIn(capability, ability.capability_dependencies)
                self.assertEqual([effect], [thaw_value(value) for value in ability.effects])
                self.assertFalse(strict(replace(ability, event_condition=None)))
                for changed in malformed:
                    self.assertFalse(strict(replace(ability, effects=(changed,))))
                for dependency in ability.capability_dependencies:
                    self.assert_shared_capability_required(card.oracle_id, dependency)
                remaining = tuple(key for key in ability.capability_dependencies if key != capability)
                self.assertFalse(strict(replace(
                    ability, capability_dependencies=remaining, coverage=(),
                    capability_closure=self.registry.closure(remaining, profile="commander_review").to_dict(),
                )))
                original = self.db.by_oracle_id(card.oracle_id)
                for text in (original.oracle_text + " Then survey the moon.",
                             original.oracle_text.split(", where X")[0] + "." if card is priest
                             else original.oracle_text.replace("sacrifice this enchantment.", "")):
                    altered = replace(original, oracle_text=text, raw={**original.raw, "oracle_text": text},
                                      faces=tuple({**face, "oracle_text": text} for face in original.faces))
                    result = compile_oracle_card(altered, capability_registry=self.registry,
                                                 capability_profile="commander_review")
                    self.assertNotEqual("exact", result.status)

        # Run independent branches from the same recorded state, keeping the other producer live.
        for missing, expected in (
            ("quorune.rules.counted_sacrifice_tokens.committed_sacrifice_count", (0, 1)),
            ("quorune.player_maximum.count_opponents_with_more_lands", (4, 0)),
        ):
            with self.subTest(missing=missing):
                game, priest, _, private = self._priest_board((0, 1, 0, 0))
                promise = self.add(game.engine, "Promise of Bunrei")
                bear = self.add(game.engine, "Grizzly Bears")
                kill = self.add(game.engine, "Murder", zone="hand")
                scenario.prepare_checkpoint(self, game, priest, promise, kill, mana={"C": 1, "B": 2})
                self.cast_for(game, "A", kill, [bear.ref])
                self.resolve_top(game)
                self.assertEqual(1, self.trigger_count(game, promise))
                restored = self.replay(game, load=True)

                def results(branch):
                    self.assertIsNone(self.resolve(branch))
                    self.assertEqual("graveyard", branch.state.cards[promise.object_id].zone)
                    first = len(self._graf_tokens(branch))
                    self.until(branch, lambda s: s.state.step == "end_step")
                    self.assertEqual(1, self.trigger_count(branch, priest))
                    self.assertIsNone(self.resolve(branch))
                    return first, len(self._graf_tokens(branch)) - first

                with patch(missing, return_value=0) as omitted:
                    self.assertEqual(expected, results(game))
                    omitted.assert_called()
                self.assertEqual((4, 1), results(restored))
                self.finish(restored, private)

    def board(self,name,*,opponent=4,zone='hand',late=False):
        self.late_setup=late
        extra={}
        def before(s,source,gift):
            extra['lands']={}
            for seat,count in (('A',3),('B',opponent),('C',2)):
                extra['lands'][seat]=[self.add(s.engine,'Island',seat=seat,ref='comparison-land-'+seat+str(i)) for i in range(count)]
            extra['bounce']=self.add(s.engine,'Boomerang',seat='B',zone='hand');s.state.players['B'].mana_pool['U']=2
            extra['theft']=self.add(s.engine,'Turn Against',seat='B',zone='hand');s.state.players['B'].mana_pool.update({'C':4,'R':1})
            extra['tundra']=self.add(s.engine,'Tundra',zone='library')
            extra['forest']=self.add(s.engine,'Forest',zone='library')
        s,source,gift,private=self.scene(name,zone=zone,before=before)
        return s,source,gift,private,extra

    def test_original_ticket_tortoise_compares_each_opponent_and_rechecks_after_response(self):
        for opponent,bounce in ((2,False),(4,False),(4,True)):
            with self.subTest(opponent=opponent,bounce=bounce):
                s,source,gift,private,extra=self.board('Ticket Tortoise',opponent=opponent)
                self.cast(s,'A',source);self.resolve_top(s)
                self.assertEqual(0 if opponent==2 else 1,self.trigger_count(s,source))
                if bounce:self.cast(s,'B',extra['bounce'],[extra['lands']['B'][0].ref]);self.resolve_top(s)
                s=self.replay(s,load=True);self.assertIsNone(self.resolve(s))
                tokens=[c for c in s.state.cards.values() if c.is_token and c.zone=='battlefield']
                self.assertEqual(1 if opponent==4 and not bounce else 0,len(tokens))
                if tokens:self.assertEqual(('A','A'),(tokens[0].owner,tokens[0].controller))
                self.finish(s,private)

    def search(self,s):
        for _ in range(6):
            decision=self.resolve(s)
            if decision is not None and decision.kind=='semantic.search':return s.packet('pilot:A',full=True)['decision']
            self.assertIsNotNone(decision)
            self.assertEqual('semantic.choice',decision.kind)
            command={'action_id':'choose','choice':'apply'};self.reject(s,'B',command)
            result=s.act('pilot:A',command);self.assertTrue(result.ok,result.summary)
        self.fail('Library search did not become available')

    def select_search(self,s,refs):
        before=s.state.players['A'].stats.get('shuffle_count',0)
        command={'action_id':'choose','search_cards':list(refs)};self.reject(s,'B',command)
        s=self.replay(s,load=True);result=s.act('pilot:A',command);self.assertTrue(result.ok,result.summary)
        self.assertIsNone(self.resolve(s));self.assertEqual(before+1,s.state.players['A'].stats['shuffle_count'])
        return s

    def test_four_original_plains_search_entries_preserve_basic_filters_and_tappedness(self):
        for name,basic,tapped in (('Scouting Hawk',True,True),('Loyal Warhound',True,True),
                ('Knight of the White Orchid',False,False),('Space Marine Scout',False,True)):
            with self.subTest(name=name):
                s,source,gift,private,extra=self.board(name)
                self.cast(s,'A',source);decision=self.search(s)
                refs={r['id'] for r in decision['ctx']['search_cards']}
                self.assertNotIn(extra['forest'].ref,refs)
                self.assertEqual(not basic,extra['tundra'].ref in refs)
                selected=next(ref for ref in refs if ref!=extra['tundra'].ref) if basic else extra['tundra'].ref
                for viewer in 'BCD':self.assertNotIn(selected,json.dumps(s.packet('pilot:'+viewer,full=True)))
                self.reject(s,'A',{'action_id':'choose','search_cards':[extra['forest'].ref]})
                s=self.select_search(s,[selected]);chosen=next(c for c in s.state.cards.values() if c.ref==selected)
                self.assertEqual(('battlefield','A',tapped),(chosen.zone,chosen.controller,chosen.tapped))
                self.finish(s,private)

    def test_gift_and_tax_search_different_three_card_sets_and_reveal_the_results(self):
        for name in ('Gift of Estates','Land Tax'):
            with self.subTest(name=name):
                tax=name=='Land Tax';s,source,gift,private,extra=self.board(name,zone='battlefield' if tax else 'hand',late=tax)
                if tax:self.finish_turn(s);self.assertEqual(('A','upkeep'),(s.state.active_player,s.state.step))
                else:self.cast(s,'A',source)
                decision=self.search(s);refs={r['id'] for r in decision['ctx']['search_cards']}
                self.assertEqual(tax,extra['forest'].ref in refs);self.assertEqual(not tax,extra['tundra'].ref in refs)
                special=extra['forest'].ref if tax else extra['tundra'].ref
                selected=[special,*sorted(refs-{special,extra['forest'].ref,extra['tundra'].ref})[:2]]
                s=self.select_search(s,selected)
                for ref in selected:
                    card=next(c for c in s.state.cards.values() if c.ref==ref);self.assertEqual(('hand','A'),(card.zone,card.owner))
                    self.assertIn(ref,json.dumps(s.packet('pilot:C',full=True)))
                self.finish(s,private)

    def test_wayfarer_offer_acceptance_and_accepted_search_use_their_correct_timing(self):
        for opponent in (2,4):
            with self.subTest(opponent=opponent):
                s,source,gift,private,extra=self.board('Weathered Wayfarer',opponent=opponent,zone='battlefield')
                self.priority(s,'A');rows=[r for r in s.packet('pilot:A',full=True)['decision']['ctx']['legal']['actions'] if r['id'].startswith('activate:'+source.ref+':')]
                self.assertEqual(bool(rows),opponent==4)
                if not rows:
                    self.reject(s,'A',{'action_id':'activate:'+source.ref+':ab1','pay':'auto'});self.finish(s,private);continue
                command={'action_id':rows[0]['id'],'pay':'auto'};self.reject(s,'B',command)
                result=s.act('pilot:A',command);self.assertTrue(result.ok,result.summary);self.assertTrue(s.state.cards[source.object_id].tapped)
                self.cast(s,'B',extra['bounce'],[extra['lands']['B'][0].ref]);self.resolve_top(s)
                self.search(s);s=self.select_search(s,[extra['forest'].ref])
                self.assertEqual('hand',s.state.cards[extra['forest'].object_id].zone);self.finish(s,private)

    def test_lander_can_be_used_and_its_land_entry_triggers_the_original_landfall(self):
        s,source,gift,private,extra=self.board('Sunstar Expansionist')
        self.cast(s,'A',source);self.assertIsNone(self.resolve(s))
        token,=[c for c in s.state.cards.values() if c.is_token and c.zone=='battlefield']
        power=s.engine._numeric_stat(source.object_id,'power');self.priority(s,'A')
        row=next(r for r in s.packet('pilot:A',full=True)['decision']['ctx']['legal']['actions'] if r['id'].startswith('activate:'+token.ref+':'))
        command={'action_id':row['id'],'pay':'auto'};self.reject(s,'B',command)
        result=s.act('pilot:A',command);self.assertTrue(result.ok,result.summary)
        self.assertNotIn(token.object_id,s.state.players['A'].zones['battlefield'])
        decision=self.search(s);chosen=decision['ctx']['search_cards'][0]['id']
        s=self.select_search(s,[chosen]);card=next(c for c in s.state.cards.values() if c.ref==chosen)
        self.assertEqual(('battlefield',True),(card.zone,card.tapped))
        self.assertEqual(power+1,s.engine._numeric_stat(source.object_id,'power'));self.finish(s,private)

    def test_source_control_change_keeps_comparison_and_token_creation_on_the_locked_actor(self):
        s,source,gift,private,extra=self.board('Ticket Tortoise')
        self.cast(s,'A',source);self.resolve_top(s)
        self.cast(s,'B',extra['theft'],[source.ref]);self.resolve_top(s)
        self.assertEqual('B',s.state.cards[source.object_id].controller)
        s=self.replay(s,load=True);self.assertIsNone(self.resolve(s))
        token,=[c for c in s.state.cards.values() if c.is_token and c.zone=='battlefield']
        self.assertEqual(('A','A'),(token.owner,token.controller));self.finish(s,private)

    def test_comparison_authority_is_required_for_trigger_spell_and_activation_without_labels(self):
        from quorune.card_programs.binding import bind_semantic_program_runtime
        cap='condition.player.opponent_greater_metric'
        for name in ('Ticket Tortoise','Gift of Estates','Weathered Wayfarer'):
            with self.subTest(name=name):
                s,source,gift,private,extra=self.board(name)
                program=next(p for p in s.engine.semantics.programs_for_oracle(source.oracle_id) if cap in p.capability_dependencies)
                deps=tuple(c for c in program.capability_dependencies if c!=cap)
                stripped=replace(program,coverage=(),capability_dependencies=deps,capability_closure=self.registry.closure(deps,profile='commander_review').to_dict())
                bound=bind_semantic_program_runtime(stripped,capability_registry=self.registry,profile='commander_review')
                self.assertFalse(bound['strict']);self.assertIn('capability:undeclared_runtime_dependency:'+cap,bound['blockers'])
