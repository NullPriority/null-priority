"""One normal search selection, then reached conditional placement and shuffle."""
from copy import deepcopy
from dataclasses import replace
import json,unittest
from types import SimpleNamespace
from unittest.mock import patch
import test_recipient_control as recipients
import test_opponent_greater_metrics as search_fixtures
from inherited_composition_fixture import InheritedNativeFixture
from quorune.conditional_search_model import (
    ConditionalSearchSpec, CONDITIONAL_SEARCH_CAPABILITY as CAP,
    REVEALED_DESTINATION_SEARCH_CAPABILITY, REVEALED_DESTINATION_SEARCH_VERSION,
)
from quorune.compiler.conditional_search_templates import conditional_search_effect_template
from quorune.library_search_model import FixedCountedLibrarySearchTemplate,counted_search_bound_dependencies
from quorune.record import authoritative_state_hash
from quorune.replacement.immutable import freeze_value

STOIC='Search your library for a basic Plains card and reveal it. If an opponent controls more lands than you, put it onto the battlefield tapped. Otherwise, put it into your hand. Then shuffle.'
REVEALED_DESTINATION = "Search your library for a creature card, reveal it, put it into your hand or graveyard, then shuffle."
DINA = "Dina's Guidance"


class ConditionalSearchModelTests(unittest.TestCase):
    def test_revealed_creature_destination_is_a_closed_search_with_its_own_authority(self):
        _name, (effect,), targets, _mechanics = conditional_search_effect_template(
            REVEALED_DESTINATION, source_name="Independent search fixture",
        )
        spec = ConditionalSearchSpec.from_effect(freeze_value(effect))
        self.assertIsNone(targets)
        self.assertEqual(REVEALED_DESTINATION_SEARCH_VERSION, effect["schema_version"])
        self.assertEqual(("hand", "graveyard"), spec.chosen_destinations())
        self.assertEqual(effect, spec.effect())
        self.assertIn(REVEALED_DESTINATION_SEARCH_CAPABILITY, counted_search_bound_dependencies(effect))
        for change in (
            {"schema_version": 4}, {"schema_version": 61}, {"shuffle_after": False},
            {"reveal": False}, {"destination": "graveyard"}, {"selector": {"types": ["land"]}},
            {"count": {"minimum": 0, "maximum": 1}},
            {"conditional_placement": {"kind": "hand_or_graveyard", "enters_tapped": True}},
        ):
            with self.subTest(change=change), self.assertRaises(ValueError):
                ConditionalSearchSpec.from_effect({**effect, **change})
        for text in (
            REVEALED_DESTINATION.replace("creature", "land"),
            REVEALED_DESTINATION.replace("your library", "an opponent's library"),
            REVEALED_DESTINATION.replace(", reveal it", ""),
            REVEALED_DESTINATION.replace("hand or graveyard", "hand or exile"),
            REVEALED_DESTINATION.replace(", then shuffle", ""),
        ):
            with self.subTest(text=text):
                self.assertIsNone(conditional_search_effect_template(text, source_name="Independent search fixture"))

    def test_conditional_payload_round_trips_and_old_search_versions_remain_closed(self):
        compiled=conditional_search_effect_template(STOIC,source_name='Witness');effect,=compiled[1]
        spec=ConditionalSearchSpec.from_effect(effect);self.assertEqual(effect,spec.effect())
        self.assertEqual(spec.search,FixedCountedLibrarySearchTemplate.from_effect(effect))
        self.assertEqual(spec,ConditionalSearchSpec.from_effect(freeze_value(effect)))
        self.assertEqual(spec.search,FixedCountedLibrarySearchTemplate.from_effect(freeze_value(effect)))
        self.assertIn(CAP,counted_search_bound_dependencies(effect))
        for change in ({'schema_version':2},{'schema_version':3},{'schema_version':True},{'count':{'minimum':0,'maximum':2}},
                {'reveal':False},{'destination':'battlefield'},{'extra':True}):
            with self.subTest(change=change),self.assertRaises(ValueError):FixedCountedLibrarySearchTemplate.from_effect({**effect,**change})
        for change in ({'kind':'unknown'},{'enters_tapped':1},{'condition':{'schema_version':True}},{'maximum':2}):
            changed=deepcopy(effect);changed['conditional_placement'].update(change)
            with self.subTest(change=change),self.assertRaises(ValueError):ConditionalSearchSpec.from_effect(changed)

    def test_selected_card_predicates_and_unknown_search_siblings_are_closed(self):
        for tail,kind in (("Put it onto the battlefield if its mana value is 2 or less. Otherwise, put it into your hand. If you search your library this way, shuffle.",'mana_value_at_most'),
                ("Put it onto the battlefield tapped if it's a land card. Otherwise, put it into your hand. Then shuffle.",'card_type')):
            result=conditional_search_effect_template('Search your library for an artifact card and reveal it. '+tail,source_name='Witness')
            self.assertEqual(kind,result[1][0]['conditional_placement']['kind'])
        self.assertIsNone(conditional_search_effect_template(STOIC+' Draw a card.',source_name='Witness'))


class ConditionalSearchNativeTests(InheritedNativeFixture,unittest.TestCase):
    setUpClass=classmethod(recipients.RecipientControlNativeTests.setUpClass.__func__)
    scene=recipients.RecipientControlNativeTests.scene
    reject=recipients.RecipientControlNativeTests.reject
    finish=recipients.RecipientControlNativeTests.finish
    search=search_fixtures.OpponentGreaterMetricNativeTests.search
    select_search=search_fixtures.OpponentGreaterMetricNativeTests.select_search

    def dina(self, seed, *, rest_in_peace=False):
        game = self.session(seed)
        game.state.config.semantic_policy = "trusted_only"
        spell = self.add(game.engine, DINA, zone="hand")
        found = self.add(game.engine, "Grizzly Bears", zone="library", ref="dina-found")
        other = self.add(game.engine, "Hill Giant", zone="library", ref="dina-unselected")
        land = self.add(game.engine, "Island", zone="library", ref="dina-land")
        foreign = self.add(game.engine, "Hill Giant", zone="library", seat="B", ref="dina-foreign")
        if rest_in_peace:
            replacement = self.add(game.engine, "Rest in Peace", seat="B")
            self.assert_closed(game, replacement)
        self.assert_closed(game, spell)
        self.prepare(game, mana={"B": 1, "G": 1, "C": 1})
        self.checkpoint(game)
        shuffle_before = game.state.players["A"].stats.get("shuffle_count", 0)
        self.cast(game, "A", spell)
        decision = self.resolve(game)
        self.assertEqual(("semantic.search", ["A"]), (decision.kind, decision.actors))
        return game, spell, found, other, land, foreign, shuffle_before

    def found_dina_destination(self, game, found):
        result = game.act("pilot:A", {"action_id": "choose", "search_cards": [found.ref]})
        self.assertTrue(result.ok, result.summary)
        pending = game.state.pending_decision
        self.assertEqual(("semantic.choice", ["A"]), (pending.kind, pending.actors))
        decision = game.packet("pilot:A", full=True)["decision"]
        legal_values = decision["legal_actions"][0]["choice_schema"]["legal_values"]
        self.assertEqual(["hand", "graveyard"], legal_values)

    def test_dina_reveals_only_the_selected_creature_and_replays_both_destinations(self):
        for destination in ("hand", "graveyard"):
            with self.subTest(destination=destination):
                game, spell, found, other, land, foreign, shuffles = self.dina(423001 + (destination == "graveyard"))
                own = game.packet("pilot:A", full=True)["decision"]["ctx"]["search_cards"]
                self.assertEqual({found.ref, other.ref}, {row["id"] for row in own})
                for observer in ("pilot:B", "pilot:C", "pilot:D", "spectator"):
                    packet = json.dumps(game.packet(observer, full=True))
                    self.assertNotIn(found.ref, packet)
                    self.assertNotIn(other.ref, packet)
                search = {"action_id": "choose", "search_cards": [found.ref]}
                self.reject(game, "B", search)
                self.reject(game, "A", {**search, "search_cards": [land.ref]})
                self.reject(game, "A", {**search, "search_cards": [foreign.ref]})
                self.reject(game, "A", {**search, "search_cards": [found.ref, other.ref]})
                self.found_dina_destination(game, found)
                self.assertEqual("library", game.state.cards[found.object_id].zone)
                self.assertEqual(shuffles, game.state.players["A"].stats.get("shuffle_count", 0))
                for observer in ("pilot:B", "pilot:C", "pilot:D", "spectator"):
                    packet = json.dumps(game.packet(observer, full=True))
                    self.assertIn(found.ref, packet)
                    self.assertNotIn(other.ref, packet)
                    self.assertNotIn(land.ref, packet)
                game = self.replay(game, load=True)
                command = {"action_id": "choose", "choice": destination}
                self.reject(game, "B", command)
                self.reject(game, "A", {**command, "choice": "battlefield"})
                applied = game.act("pilot:A", command)
                self.assertTrue(applied.ok, applied.summary)
                self.assertIsNone(self.resolve(game))
                self.assertEqual(destination, game.state.cards[found.object_id].zone)
                self.assertEqual("library", game.state.cards[other.object_id].zone)
                self.assertEqual("graveyard", game.state.cards[spell.object_id].zone)
                self.assertEqual(shuffles + 1, game.state.players["A"].stats["shuffle_count"])
                self.replay(game, load=True)

    def test_dina_may_fail_to_find_and_shuffles_without_a_public_choice(self):
        game, spell, found, other, _land, _foreign, shuffles = self.dina(423003)
        applied = game.act("pilot:A", {"action_id": "choose", "search_cards": []})
        self.assertTrue(applied.ok, applied.summary)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("graveyard", game.state.cards[spell.object_id].zone)
        self.assertEqual(shuffles + 1, game.state.players["A"].stats["shuffle_count"])
        for card in (found, other):
            self.assertEqual("library", game.state.cards[card.object_id].zone)
            self.assertNotIn(card.ref, json.dumps(game.packet("pilot:B", full=True)))
        self.replay(game, load=True)

    def test_dina_graveyard_placement_obeys_the_ordinary_replacement_and_shuffles(self):
        game, spell, found, other, _land, _foreign, shuffles = self.dina(423004, rest_in_peace=True)
        self.found_dina_destination(game, found)
        result = game.act("pilot:A", {"action_id": "choose", "choice": "graveyard"})
        self.assertTrue(result.ok, result.summary)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("exile", game.state.cards[found.object_id].zone)
        self.assertEqual("exile", game.state.cards[spell.object_id].zone)
        self.assertEqual("library", game.state.cards[other.object_id].zone)
        self.assertEqual(shuffles + 1, game.state.players["A"].stats["shuffle_count"])
        self.replay(game, load=True)

    def test_dina_choice_requires_the_typed_authority_and_catches_an_omitted_destination(self):
        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.conditional_search_placement import materialize_optional_search_completion
        from quorune.errors import GameRuleError

        game, spell, found, *_ = self.dina(423005)
        program, = game.engine.semantics.programs_for_oracle(spell.oracle_id)
        deps = tuple(value for value in program.capability_dependencies
                     if value != REVEALED_DESTINATION_SEARCH_CAPABILITY)
        self.assertNotEqual(deps, program.capability_dependencies)
        changed = replace(program, capability_dependencies=deps,
                          capability_closure=self.registry.closure(deps, profile="commander_review").to_dict())
        bound = bind_semantic_program_runtime(changed, capability_registry=self.registry, profile="commander_review")
        self.assertFalse(bound["strict"])
        self.assertIn("capability:undeclared_runtime_dependency:" + REVEALED_DESTINATION_SEARCH_CAPABILITY,
                      bound["blockers"])
        before = authoritative_state_hash(game.state)
        with self.assertRaisesRegex(GameRuleError, "originally revealed search result"):
            materialize_optional_search_completion(
                game.engine, program.effects[0],
                {"destination": "graveyard", "object_id": found.object_id,
                 "logical_object_id": found.logical_object_id},
                [found.ref], "A",
            )
        self.assertEqual(before, authoritative_state_hash(game.state))
        with patch.object(ConditionalSearchSpec, "chosen_destinations", return_value=("hand",)):
            with self.assertRaisesRegex(AssertionError, "graveyard"):
                self.found_dina_destination(game, found)

    def board(self,name,*,more=True):
        extra={}
        def before(s,source,gift):
            for seat,count in (('A',3),('B',4 if more else 2),('C',2)):
                for i in range(count):self.add(s.engine,'Island',seat=seat,ref='conditional-land-'+seat+str(i))
            extra['plains']=self.add(s.engine,'Generic Bound Plains',zone='library',ref='conditional-basic-plains')
            extra['tundra']=self.add(s.engine,'Tundra',zone='library',ref='conditional-nonbasic-plains')
            extra['small']=self.add(s.engine,'Mind Stone',zone='library',ref='conditional-small-artifact')
            extra['large']=self.add(s.engine,'Darksteel Ingot',zone='library',ref='conditional-large-artifact')
            extra['creature']=self.add(s.engine,'Grizzly Bears',zone='library',ref='conditional-found-creature')
            extra['opponent']=self.add(s.engine,'Hill Giant',seat='B',ref='conditional-opponent')
            extra['artifact']=self.add(s.engine,'Mind Stone',seat='B',ref='conditional-opponent-artifact')
            extra['remove']=self.add(s.engine,'Boomerang',seat='B',zone='hand');s.state.players['B'].mana_pool['U']=2
            extra['theft']=self.add(s.engine,'Turn Against',seat='B',zone='hand');s.state.players['B'].mana_pool.update({'C':4,'R':1})
        s,source,gift,private=self.scene(name,before=before)
        return s,source,gift,private,extra

    def stoic(self,more):
        s,source,gift,private,extra=self.board('Stoic Farmer',more=more)
        self.cast(s,'A',source);decision=self.search(s)
        refs={r['id'] for r in decision['ctx']['search_cards']};self.assertIn(extra['plains'].ref,refs);self.assertNotIn(extra['tundra'].ref,refs)
        for viewer in 'BCD':self.assertNotIn(extra['plains'].ref,json.dumps(s.packet('pilot:'+viewer,full=True)))
        self.reject(s,'A',{'action_id':'choose','search_cards':[extra['tundra'].ref]})
        s=self.select_search(s,[extra['plains'].ref]);card=s.state.cards[extra['plains'].object_id]
        self.assertEqual(('battlefield' if more else 'hand','A',more),(card.zone,card.controller,card.tapped))
        self.assertIn(card.ref,json.dumps(s.packet('pilot:C',full=True)));self.finish(s,private)


    def scholar(self, seed, *, behind, pay_self=False):
        from quorune.record import authoritative_state_hash

        game = self.session(seed)
        game.state.config.semantic_policy = "trusted_only"
        source = self.add(game.engine, "Scholar of New Horizons", ref="scholar-source")
        source.counters["+1/+1"] = 1
        source.acquired_control_turn_count = -1
        if pay_self:
            source.marked_damage = 1
        payer = self.add(game.engine, "Mind Stone", ref="scholar-artifact")
        payer.counters["charge"] = 1
        enemy = self.add(game.engine, "Mind Stone", seat="B", ref="scholar-foreign-artifact")
        enemy.counters["charge"] = 2
        for seat, count in (("A", 2), ("B", 3 if behind else 2), ("C", 1)):
            for index in range(count):
                self.add(game.engine, "Island", seat=seat, ref=f"scholar-land-{seat}{index}")
        plains = self.add(game.engine, "Tundra", zone="library", ref="scholar-unrevealed-plains")
        other = self.add(game.engine, "Island", zone="library", ref="scholar-unrevealed-island")
        self.assert_closed(game, source)
        self.prepare(game)
        self.checkpoint(game)
        before = game.state.players["A"].stats.get("shuffle_count", 0)
        rows = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        offer, = (row for row in rows if row["id"].startswith(f"activate:{source.ref}:"))
        choice = offer["choice_schema"]["source_counter_payment"]
        self.assertEqual(2, len(choice["legal_values"]))
        self.assertFalse(any("foreign" in label.casefold() for label in choice["option_labels"].values()))
        payment, = (key for key, label in choice["option_labels"].items()
                    if ("+1/+1" if pay_self else "charge") in label)
        command = {"action_id": offer["id"], "source_counter_payment": payment, "pay": "auto"}
        saved = authoritative_state_hash(game.state)
        for actor, forged in (("B", command), ("A", {**command, "source_counter_payment": "not-a-payment"})):
            self.assertFalse(game.act("pilot:" + actor, forged).ok)
            self.assertEqual(saved, authoritative_state_hash(game.state))
        paid = game.act("pilot:A", command)
        self.assertTrue(paid.ok, paid.summary)
        self.assertEqual(2, game.state.cards[enemy.object_id].counters["charge"])
        if pay_self:
            self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
            self.assertEqual(1, game.state.cards[payer.object_id].counters["charge"])
        else:
            self.assertTrue(game.state.cards[source.object_id].tapped)
            self.assertFalse(game.state.cards[payer.object_id].counters.get("charge", 0))
        pending = self.resolve(game)
        self.assertEqual(("semantic.search", ["A"]), (pending.kind, list(pending.actors)))
        refs = pending.payload_by_actor["A"]["legal_actions"][0]["choice_schema"]["legal_refs"]
        self.assertIn(plains.ref, refs)
        self.assertNotIn(other.ref, refs)
        self.assertNotIn(plains.ref, json.dumps(game.packet("pilot:B", full=True)))
        return game, plains, other, before

    def test_scholar_reveals_a_nonbasic_plains_before_the_optional_replayed_destination(self):
        for destination in ("battlefield", "hand"):
            with self.subTest(destination=destination):
                game, plains, other, before = self.scholar(278010 + (destination == "hand"), behind=True)
                game = self.replay(game, load=True)
                found = game.act("pilot:A", {"action_id": "choose", "search_cards": [plains.ref]})
                self.assertTrue(found.ok, found.summary)
                self.assertEqual("semantic.choice", game.state.pending_decision.kind)
                self.assertEqual("library", game.state.cards[plains.object_id].zone)
                self.assertEqual(before, game.state.players["A"].stats.get("shuffle_count", 0))
                opponent = json.dumps(game.packet("pilot:B", full=True))
                self.assertIn(plains.ref, opponent)
                self.assertNotIn(other.ref, opponent)
                game = self.replay(game, load=True)
                command = {"action_id": "choose", "choice": destination}
                self.reject(game, "B", command)
                self.reject(game, "A", {"action_id": "choose", "choice": "graveyard"})
                result = game.act("pilot:A", command)
                self.assertTrue(result.ok, result.summary)
                self.assertIsNone(self.resolve(game))
                card = game.state.cards[plains.object_id]
                self.assertEqual((destination, destination == "battlefield"), (card.zone, card.tapped))
                self.assertEqual(before + 1, game.state.players["A"].stats["shuffle_count"])
                self.replay(game, load=True)

    def test_scholar_tie_moves_directly_and_paid_source_departure_keeps_the_empty_search(self):
        for find in (True, False):
            with self.subTest(find=find):
                game, plains, other, before = self.scholar(278020 + int(find), behind=False, pay_self=not find)
                result = game.act("pilot:A", {"action_id": "choose", "search_cards": [plains.ref] if find else []})
                self.assertTrue(result.ok, result.summary)
                self.assertIsNone(self.resolve(game))
                self.assertEqual("hand" if find else "library", game.state.cards[plains.object_id].zone)
                self.assertEqual(before + 1, game.state.players["A"].stats["shuffle_count"])
                self.assertNotIn(other.ref, json.dumps(game.packet("pilot:B", full=True)))
                self.replay(game, load=True)

    def test_scholar_cost_and_optional_search_independently_reject_changed_authority(self):
        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.conditional_search_model import OPTIONAL_CONDITIONAL_SEARCH_CAPABILITY, OPTIONAL_CONDITIONAL_SEARCH_VERSION
        from quorune.oracle_ir import compile_oracle_card
        from quorune.rules.selected_counter_costs import SELECTED_PERMANENT_COUNTER_COST_CAPABILITY

        game = self.session(278029)
        card = self.add(game.engine, "Scholar of New Horizons")
        self.assert_closed(game, card)
        program, = (program for program in game.engine.semantics.programs_for_oracle(card.oracle_id)
                    if any(effect.get("schema_version") == OPTIONAL_CONDITIONAL_SEARCH_VERSION for effect in program.effects))
        for capability in (OPTIONAL_CONDITIONAL_SEARCH_CAPABILITY, SELECTED_PERMANENT_COUNTER_COST_CAPABILITY):
            kept = tuple(value for value in program.capability_dependencies if value != capability)
            changed = replace(program, capability_dependencies=kept,
                              capability_closure=self.registry.closure(kept, profile="commander_review").to_dict())
            bound = bind_semantic_program_runtime(changed, capability_registry=self.registry, profile="commander_review")
            self.assertFalse(bound["strict"])
            self.assertIn("capability:undeclared_runtime_dependency:" + capability, bound["blockers"])
        effect = ConditionalSearchSpec.from_effect(program.effects[0]).effect()
        for changed in ({**effect, "schema_version": 4}, {**effect, "reveal": False}):
            with self.subTest(changed=changed), self.assertRaises(ValueError):
                ConditionalSearchSpec.from_effect(changed)
        oracle = self.db.lookup("Scholar of New Horizons", fuzzy=False)
        with (
            patch("quorune.compiler.activated_counter_costs.fixed_selected_counter_activation",
                  side_effect=lambda ability: ability) as omitted,
            patch("quorune.compiler.activated_ability_catalog.fixed_selected_counter_activation",
                  side_effect=lambda ability: ability),
        ):
            self.assertNotEqual("exact", compile_oracle_card(oracle, capability_registry=self.registry).status)
            omitted.assert_called()
        with patch("quorune.compiler.conditional_search_templates.fixed_public_state_condition", return_value=None):
            self.assertNotEqual("exact", compile_oracle_card(oracle, capability_registry=self.registry).status)

    def test_original_stoic_farmer_searches_even_when_condition_false_and_preserves_both_destinations(self):
        for more in (False,True):
            with self.subTest(more=more):self.stoic(more)

    def test_current_placement_is_read_after_response_and_uses_the_original_actor(self):
        for control in (False,True):
            with self.subTest(control=control):
                s,source,gift,private,extra=self.board('Stoic Farmer')
                self.cast(s,'A',source);self.resolve_top(s)
                self.cast(s,'B',extra['theft'] if control else extra['remove'],[source.ref if control else 'conditional-land-B0']);self.resolve_top(s)
                self.search(s);s=self.select_search(s,[extra['plains'].ref])
                card=s.state.cards[extra['plains'].object_id]
                self.assertEqual(('battlefield' if control else 'hand','A'),(card.zone,card.controller))
                self.finish(s,private)

    def test_original_guidelight_found_mana_value_two_vs_three_controls_placement(self):
        for small in (False,True):
            with self.subTest(small=small):
                s,source,gift,private,extra=self.board('Guidelight Pathmaker')
                self.cast(s,'A',source);self.search(s);target=extra['small' if small else 'large']
                s=self.select_search(s,[target.ref]);card=s.state.cards[target.object_id]
                self.assertEqual(('battlefield' if small else 'hand','A',False),(card.zone,card.controller,card.tapped))
                self.assertIn(card.ref,json.dumps(s.packet('pilot:C',full=True)));self.finish(s,private)

    def test_optional_decline_and_failure_to_find_have_different_shuffle_results(self):
        for decline in (False,True):
            with self.subTest(decline=decline):
                s,source,gift,private,extra=self.board('Guidelight Pathmaker');before=s.state.players['A'].stats.get('shuffle_count',0)
                self.cast(s,'A',source)
                if decline:
                    self.assertEqual('semantic.choice',self.resolve(s).kind);command={'action_id':'choose','choice':'decline'};self.reject(s,'B',command)
                    s=self.replay(s,load=True);result=s.act('pilot:A',command);self.assertTrue(result.ok,result.summary);self.assertIsNone(self.resolve(s))
                else:self.search(s);s=self.select_search(s,[])
                self.assertEqual(before+(not decline),s.state.players['A'].stats.get('shuffle_count',0))
                self.assertEqual('library',s.state.cards[extra['small'].object_id].zone);self.finish(s,private)

    def test_conditional_search_authority_and_comparator_are_required_without_coverage(self):
        from quorune.card_programs.binding import bind_semantic_program_runtime
        for name in ('Stoic Farmer','Guidelight Pathmaker'):
            s,source,gift,private,extra=self.board(name)
            p=next(p for p in s.engine.semantics.programs_for_oracle(source.oracle_id) if CAP in p.capability_dependencies)
            for cap in (CAP,*(['condition.player.opponent_greater_metric'] if name=='Stoic Farmer' else [])):
                deps=tuple(c for c in p.capability_dependencies if c!=cap)
                changed=replace(p,coverage=(),capability_dependencies=deps,capability_closure=self.registry.closure(deps,profile='commander_review').to_dict())
                bound=bind_semantic_program_runtime(changed,capability_registry=self.registry,profile='commander_review')
                self.assertFalse(bound['strict']);self.assertIn('capability:undeclared_runtime_dependency:'+cap,bound['blockers'])

    def test_fresh_stoic_witness_kills_always_putting_the_revealed_card_into_hand(self):
        from quorune.conditional_search_placement import materialize_conditional_search
        method='test_original_stoic_farmer_searches_even_when_condition_false_and_preserves_both_destinations'
        type(self)(method).stoic(True)
        def wrong(host,context,values):
            result=materialize_conditional_search(host,context,values)
            if context.effect.get('schema_version')==4:
                effect={**result.effect,'destination':'hand'};effect.pop('enters_tapped_override',None)
                return replace(result,effect=effect)
            return result
        with patch('quorune.conditional_search_placement.materialize_conditional_search',wrong):
            with self.assertRaises(AssertionError):type(self)(method).stoic(True)

    def cast_mode(self,s,source,mode,targets=()):
        self.priority(s,'A');row=self.action(s,'A',source)
        command={'action_id':row['id'],'modes':[mode],'targets':list(targets),'pay':'auto'};self.reject(s,'B',command)
        result=s.act('pilot:A',command);self.assertTrue(result.ok,result.summary)

    def test_original_archdruid_search_mode_places_land_tapped_and_creature_in_hand(self):
        for land in (False,True):
            with self.subTest(land=land):
                s,source,gift,private,extra=self.board("Archdruid's Charm")
                self.cast_mode(s,source,'mode_1');decision=self.search(s)
                refs={r['id'] for r in decision['ctx']['search_cards']}
                self.assertIn(extra['creature'].ref,refs);self.assertIn(extra['tundra'].ref,refs);self.assertNotIn(extra['small'].ref,refs)
                target=extra['tundra' if land else 'creature'];s=self.select_search(s,[target.ref]);card=s.state.cards[target.object_id]
                self.assertEqual(('battlefield' if land else 'hand','A',land),(card.zone,card.controller,card.tapped));self.finish(s,private)

    def test_original_archdruid_other_modes_keep_counter_current_power_damage_and_exile(self):
        for damage in (False,True):
            with self.subTest(damage=damage):
                s,source,gift,private,extra=self.board("Archdruid's Charm")
                if damage:
                    self.cast_mode(s,source,'mode_2',[gift.ref,extra['opponent'].ref]);s=self.replay(s,load=True);self.assertIsNone(self.resolve(s))
                    self.assertEqual(1,s.state.cards[gift.object_id].counters.get('+1/+1'))
                    self.assertEqual(0,s.state.cards[gift.object_id].marked_damage);self.assertEqual('graveyard',s.state.cards[extra['opponent'].object_id].zone)
                else:
                    self.cast_mode(s,source,'mode_3',[extra['artifact'].ref]);s=self.replay(s,load=True);self.assertIsNone(self.resolve(s))
                    self.assertEqual('exile',s.state.cards[extra['artifact'].object_id].zone);self.assertFalse(s.state.cards[gift.object_id].counters)
                self.finish(s,private)


class ClaimJumperNativeTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from os import environ
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from common import ROOT
        from quorune.carddb import CardDatabase
        from quorune.deck import DeckDefinition, DeckEntry
        from quorune.rules.capabilities import load_default_capability_registry
        from scripts.build_test_database import build_fixture_database

        cls.temporary = TemporaryDirectory()
        fixtures = ROOT / 'tests/fixtures'
        path = Path(cls.temporary.name) / 'claim-jumper.sqlite3'
        build_fixture_database([
            fixtures / 'bound-effect-program-cards.json',
            fixtures / 'dealt-damage-recipient-cards.json',
            Path(environ.get('QUORUNE_CLAIM_JUMPER_TEST_FIXTURE', fixtures / 'claim-jumper-cards.json')),
            fixtures / 'precons-finish-cards.json',
            fixtures / 'ability-label-composition-cards.json',
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition('Optional repeated Plains search', [
            DeckEntry('Isamaru, Hound of Konda', 1, 'commander'), DeckEntry('Generic Bound Plains', 30),
        ], ['Isamaru, Hound of Konda'])

    def scene(self, seed, *, opponents=(4, 5, 3)):
        game = self.session(seed)
        game.state.config.semantic_policy = 'trusted_only'
        source = self.add(game.engine, 'Claim Jumper', zone='hand')
        for seat, count in zip('ABCD', (3, *opponents), strict=True):
            for index in range(count):
                self.add(game.engine, 'Mountain', seat=seat, ref=f'land-{seat}-{index}')
        plains = self.add(game.engine, 'Plateau', zone='library', ref='private-plains-subtype-dual')
        other = self.add(game.engine, 'Mountain', zone='library', ref='private-non-plains-library-card')
        self.assert_closed(game, source)
        return game, source, plains, other

    def begin(self, game, source):
        self.cast(game, 'A', source)
        self.resolve_top(game)
        self.assertEqual('battlefield', game.state.cards[source.object_id].zone)

    def search_events(self, game):
        return [event.code for event in game.state.events
                if event.actor == 'A' and event.code in ('library.search', 'library.shuffle')]

    def optional(self, game, *, accept):
        self.assertEqual('semantic.choice', self.resolve(game).kind)
        self.assertEqual(['pilot:A'], list(game.pending_principals()))
        payload = game.packet('pilot:A', full=True)['decision']['ctx']
        self.assertNotIn('search_cards', payload)
        command = {'action_id': 'choose', 'choice': 'apply' if accept else 'decline'}
        result = game.act('pilot:A', command)
        self.assertTrue(result.ok, result.summary)

    def search(self, game, *, ref=None):
        self.assertEqual('semantic.search', game.state.pending_decision.kind)
        self.assertEqual(['pilot:A'], list(game.pending_principals()))
        result = game.act('pilot:A', {'action_id': 'choose', 'search_cards': [ref] if ref else []})
        self.assertTrue(result.ok, result.summary)

    def test_combat_return_dependency_withdrawal(self):
        from quorune.rules.combat_return_search import CAPABILITY
        self.assert_requires_capability('ac8cf699-f67b-44da-bb79-eb95cfc0026d', CAPABILITY)

    def test_combat_return_shape_and_compiler_mutation(self):
        from quorune.oracle_ir import compile_oracle_card
        from quorune.rules.combat_return_search import CAPABILITY, FIELD, program_dependencies

        card = self.db.lookup("Cartographer's Hawk")
        result = compile_oracle_card(card, capability_registry=self.registry, capability_profile="commander_review")
        self.assertEqual('exact', result.status, result.material_residuals)
        node, = (n for n in result.faces[0].nodes if CAPABILITY in n.capability_dependencies)
        self.assertEqual(1, len(node.effects))
        self.assertIn('fixed-event-player-result', node.mechanics)
        self.assertNotIn('closed-effect-program', node.mechanics)
        fields = dict(event=node.event, active_zone=node.active_zone, event_condition=node.event_condition,
                      target_schema=None, cost_schema=None, handlers=(), effects=node.effects,
                      trigger_limit=None, coverage=node.runtime_coverage,
                      capability_dependencies=node.capability_dependencies)
        self.assertIn(CAPABILITY, program_dependencies(SimpleNamespace(**fields)))
        for change in ({'effects': ({**node.effects[0], FIELD: True},)}, {'event_condition': None},
                       {'event': 'damage.dealt'}, {'effects': ({'op': 'bounce', 'card': '$source.zone_object'},)}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                program_dependencies(SimpleNamespace(**{**fields, **change}))
        for text in (card.oracle_text.replace('more lands', 'fewer lands'),
                     card.oracle_text.replace('Plains card', 'basic Plains card')):
            altered = compile_oracle_card(replace(card, oracle_text=text), capability_registry=self.registry, capability_profile="commander_review")
            self.assertFalse(any(CAPABILITY in n.capability_dependencies for f in altered.faces for n in f.nodes))
        with patch('quorune.rules.combat_return_search.source_return_search_node', return_value=None):
            self.assertNotEqual('exact', compile_oracle_card(card, capability_registry=self.registry, capability_profile="commander_review").status)

    def test_combat_source_return_optional_plains(self):
        for index, mode in enumerate(('search', 'tie', 'departed', 'decline', 'catch_up')):
            with self.subTest(mode=mode):
                game, _, plains, other = self.scene(70123621 + index, opponents=(3 if mode == 'tie' else 4, 6, 3))
                source = self.add(game.engine, "Cartographer's Hawk")
                self.assert_closed(game, source)
                source.acquired_control_turn_count = -1
                bounce = self.add(game.engine, 'Boomerang', seat='C', zone='hand')
                for index_island in range(2):
                    self.add(game.engine, 'Island', seat='C', ref=f'blue-{index_island}')
                self.prepare(game, mana={})
                self.assertIn('flying', game.engine._combat_keywords(source))
                self.checkpoint(game)
                before = self.search_events(game)
                self.attack(game, [(source, 'B')])
                self.until(game, lambda current: bool(current.state.stack) or current.state.phase == 'postcombat_main')
                if mode == 'tie':
                    self.assertFalse(game.state.stack)
                    self.assertEqual('battlefield', game.state.cards[source.object_id].zone)
                else:
                    self.assertEqual(1, self.trigger_count(game, source))
                    if mode in ('departed', 'catch_up'):
                        self.cast_for(game, 'C', bounce, [source.ref if mode == 'departed' else 'land-B-0'])
                        self.resolve_top(game)
                    if mode == 'departed':
                        self.assertIsNone(self.resolve(game))
                    else:
                        self.optional(game, accept=mode != 'decline')
                        self.assertEqual('hand', game.state.cards[source.object_id].zone)
                        if mode != 'decline':
                            state = authoritative_state_hash(game.state)
                            for seat, ref in (('C', plains.ref), ('A', other.ref)):
                                self.assertFalse(game.act('pilot:' + seat, {'action_id': 'choose', 'search_cards': [ref]}).ok)
                                self.assertEqual(state, authoritative_state_hash(game.state))
                            for seat in 'BCD':
                                packet = json.dumps(game.packet('pilot:' + seat, full=True))
                                self.assertNotIn(plains.ref, packet)
                                self.assertNotIn(other.ref, packet)
                            game = self.replay(game, load=True)
                            self.search(game, ref=plains.ref)
                            land = game.state.cards[plains.object_id]
                            self.assertEqual(('battlefield', True), (land.zone, land.tapped))
                            before += ['library.search', 'library.shuffle']
                    self.assertEqual('hand', game.state.cards[source.object_id].zone)
                self.assertEqual(before, self.search_events(game))
                self.replay(game, load=True)

    def test_actual_claim_jumper_two_private_plains_searches_and_one_terminal_shuffle(self):
        game, source, plains, other = self.scene(70123101)
        haste = self.add(game.engine, 'Fervor')
        self.assert_closed(game, haste)
        self.prepare(game, mana={'C': 2, 'W': 1})
        self.checkpoint(game)
        before = self.search_events(game)
        self.begin(game, source)
        trigger, = game.state.stack
        self.assertEqual(('A', source.object_id, []), (trigger.controller, trigger.source_object_id, trigger.targets))
        self.assertEqual(0, sum(game.state.players['A'].mana_pool.values()))
        self.optional(game, accept=True)
        ctx = game.packet('pilot:A', full=True)['decision']['ctx']
        self.assertIn(plains.ref, {row['id'] for row in ctx['search_cards']})
        self.assertNotIn(other.ref, {row['id'] for row in ctx['search_cards']})
        for seat in 'BCD':
            packet = json.dumps(game.packet('pilot:' + seat, full=True))
            self.assertNotIn(plains.ref, packet)
            self.assertNotIn(other.ref, packet)
        state = authoritative_state_hash(game.state)
        for seat, card in (('C', plains), ('A', other)):
            self.assertFalse(game.act('pilot:' + seat, {'action_id': 'choose', 'search_cards': [card.ref]}).ok)
            self.assertEqual(state, authoritative_state_hash(game.state))
        game = self.replay(game, load=True)
        self.search(game, ref=plains.ref)
        land = game.state.cards[plains.object_id]
        self.assertEqual(('battlefield', 'A', True), (land.zone, land.controller, land.tapped))
        self.assertEqual([*before, 'library.search'], self.search_events(game))
        self.optional(game, accept=True)
        rows = game.packet('pilot:A', full=True)['decision']['ctx']['search_cards']
        second = next(row['id'] for row in rows)
        game = self.replay(game, load=True)
        self.search(game, ref=second)
        lands = [game.state.cards[oid] for oid in game.state.players['A'].zones['battlefield']
                 if 'land' in game.engine._type_parts(game.engine._effective_card_data(game.state.cards[oid])['type_line'])[0]]
        self.assertEqual(5, len(lands))
        self.assertTrue(next(card for card in lands if card.ref == second).tapped)
        self.assertEqual([*before, 'library.search', 'library.search', 'library.shuffle'], self.search_events(game))
        self.attack(game, [(source, 'B')])
        self.assertFalse(game.state.cards[source.object_id].tapped)
        self.replay(game, load=True)

    def test_actual_claim_jumper_first_plains_reaches_tie_and_stops_repeat(self):
        game, source, plains, _other = self.scene(70123102, opponents=(4, 4, 3))
        self.prepare(game, mana={'C': 2, 'W': 1})
        self.checkpoint(game)
        before = self.search_events(game)
        self.begin(game, source)
        self.optional(game, accept=True)
        self.search(game, ref=plains.ref)
        self.assertIsNone(self.resolve(game))
        self.assertEqual([*before, 'library.search', 'library.shuffle'], self.search_events(game))
        self.assertTrue(game.state.cards[plains.object_id].tapped)
        self.replay(game, load=True)

    def test_actual_claim_jumper_decline_and_completed_failure_to_find_are_distinct(self):
        for mode in ('decline_then_miss', 'miss_then_decline', 'decline_both'):
            with self.subTest(mode=mode):
                game, source, _, _ = self.scene(70123120 + len(mode))
                bounce = self.add(game.engine, 'Unsummon', seat='D', zone='hand')
                self.prepare(game, mana={'C': 2, 'W': 1})
                game.state.players['D'].mana_pool['U'] = 1
                self.checkpoint(game)
                before = self.search_events(game)
                self.begin(game, source)
                if mode == 'decline_then_miss':
                    self.cast(game, 'D', bounce, [source.ref])
                    self.resolve_top(game)
                    self.assertEqual('hand', game.state.cards[source.object_id].zone)
                first_search = mode == 'miss_then_decline'
                self.optional(game, accept=first_search)
                if first_search:
                    self.search(game)
                self.assertEqual([*before, *(['library.search'] if first_search else [])], self.search_events(game))
                second_search = mode == 'decline_then_miss'
                self.optional(game, accept=second_search)
                if second_search:
                    self.search(game)
                self.assertIsNone(self.resolve(game))
                suffix = ['library.search', 'library.shuffle'] if first_search or second_search else []
                self.assertEqual([*before, *suffix], self.search_events(game))
                self.replay(game, load=True)

    def test_actual_claim_jumper_checks_entry_and_resolution_land_comparison(self):
        for mode in ('never_behind', 'ties_on_resolution'):
            with self.subTest(mode=mode):
                game, source, _, _ = self.scene(70123137 + len(mode),
                    opponents=(4, 3, 3) if mode == 'ties_on_resolution' else (3, 3, 3))
                bounce = self.add(game.engine, 'Boomerang', seat='C', zone='hand')
                target = next(card for card in game.state.cards.values() if card.ref == 'land-B-0')
                self.prepare(game, mana={'C': 2, 'W': 1})
                game.state.players['C'].mana_pool['U'] = 2
                self.checkpoint(game)
                before = self.search_events(game)
                self.begin(game, source)
                if mode == 'ties_on_resolution':
                    trigger, = game.state.stack
                    self.assertEqual(source.object_id, trigger.source_object_id)
                    self.cast(game, 'C', bounce, [target.ref])
                    self.resolve_top(game)
                    self.assertEqual('hand', game.state.cards[target.object_id].zone)
                    self.resolve_top(game)
                self.assertFalse(game.state.stack)
                self.assertEqual(before, self.search_events(game))
                self.replay(game, load=True)

    def test_actual_claim_jumper_honors_search_prohibition_and_replacement_window(self):
        for mode in ('prohibited', 'top'):
            with self.subTest(mode=mode):
                game, source, _, _ = self.scene(70123158 + len(mode))
                lock = self.add(game.engine, 'Mindlock Orb' if mode == 'prohibited' else 'Aven Mindcensor', seat='B')
                self.assert_closed(game, lock)
                self.prepare(game, mana={'C': 2, 'W': 1})
                self.checkpoint(game)
                before = self.search_events(game)
                self.begin(game, source)
                if mode == 'prohibited':
                    self.assertIsNone(self.resolve(game))
                    self.assertEqual(before, self.search_events(game))
                else:
                    self.optional(game, accept=True)
                    view = game.packet('pilot:A', full=True)['decision']['ctx']
                    window = {row['id'] for row in view['search_window']}
                    self.assertEqual(4, len(window))
                    self.assertTrue({row['id'] for row in view['search_cards']} <= window)
                    outside = next(game.state.cards[oid].ref for oid in game.state.players['A'].zones['library']
                                   if game.state.cards[oid].ref not in window)
                    state = authoritative_state_hash(game.state)
                    self.assertFalse(game.act('pilot:A', {'action_id': 'choose', 'search_cards': [outside]}).ok)
                    self.assertEqual(state, authoritative_state_hash(game.state))
                    self.search(game)
                    self.optional(game, accept=False)
                    self.assertEqual([*before, 'library.search', 'library.shuffle'], self.search_events(game))
                self.replay(game, load=True)

    def test_repeated_plains_search_rejects_reordered_slots_and_unknown_variants(self):
        from quorune.library_search_model import REPEAT_PLAINS_SEARCH_CAPABILITY, repeat_plains_search_leaf, validate_repeat_plains_search_leaf
        from quorune.oracle_ir import compile_oracle_card
        from quorune.rules.library_search_rules import repeat_plains_search_program_dependencies

        card = self.db.lookup('Claim Jumper')
        result = compile_oracle_card(card, capability_registry=self.registry)
        self.assertEqual('exact', result.status, result.material_residuals)
        node, = (node for node in result.faces[0].nodes if REPEAT_PLAINS_SEARCH_CAPABILITY in node.capability_dependencies)
        fields = dict(event=node.event, active_zone=node.active_zone, event_condition=node.event_condition,
                      target_schema=None, cost_schema=None, handlers=(), effects=node.effects,
                      capability_dependencies=node.capability_dependencies)
        self.assertIn(REPEAT_PLAINS_SEARCH_CAPABILITY, repeat_plains_search_program_dependencies(SimpleNamespace(**fields)))
        for mutation in ({'effects': tuple(reversed(node.effects))}, {'event_condition': None},
                         {'event': 'permanent.leave.self'}):
            with self.subTest(mutation=mutation), self.assertRaises(ValueError):
                repeat_plains_search_program_dependencies(SimpleNamespace(**{**fields, **mutation}))
        for false_leaf in ({'repeated_plains_search_slot': True}, {'shuffle_after': True}, {'count': {'minimum': 0, 'maximum': 1}}):
            with self.subTest(false_leaf=false_leaf), self.assertRaises(ValueError):
                validate_repeat_plains_search_leaf({**repeat_plains_search_leaf(1), **false_leaf})
        for text in (card.oracle_text.replace('once.', 'twice.'), card.oracle_text.replace('Plains card', 'basic Plains card')):
            altered = compile_oracle_card(replace(card, oracle_text=text), capability_registry=self.registry)
            self.assertFalse(any(REPEAT_PLAINS_SEARCH_CAPABILITY in node.capability_dependencies
                                 for face in altered.faces for node in face.nodes))
        with patch('quorune.compiler.conditional_search_templates.repeat_plains_search_entry_node', return_value=None):
            self.assertNotEqual('exact', compile_oracle_card(card, capability_registry=self.registry).status)
