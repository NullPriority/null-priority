"""Shared public predicates govern activation offers and pre-payment legality."""
import scenario_protocol_fixture as scenario
from quorune.rules.capabilities import read_capability_registry_document

from copy import deepcopy
from dataclasses import replace
import json,tempfile,unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import SelectedCatalogFixture
from test_qualified_zone_event_queries import query_record
import test_cast_spell_mana_values as native
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition,DeckEntry
from quorune.abilities import parse_activated_abilities
from quorune.activation_condition_model import ActivationCondition,ActivationConditionKind,activation_restriction_spec,ACTIVATION_PUBLIC_STATE_CAPABILITY as CAPABILITY
from quorune.activation_condition_model import SHARED_LAND_NAME_ACTIVATION_CAPABILITY
from quorune.activation_usage import (
    ACTIVATION_TWICE_PER_TURN_CAPABILITY, ActivationLimit, ActivationUsageError,
    activation_usage_verdict, commit_activation_usage, reset_copied_activation_usage,
)
from quorune.compiler.activated_mana_nodes import _activated_effect_material
from quorune.compiler.public_state_queries import fixed_public_state_condition
from quorune.model import CardInstance,TurnHistory,TurnHistoryEvent
from quorune.object_query import object_query_result
from quorune.characteristic_evaluation import type_parts
from quorune.rules.activation.public_state_conditions import activation_public_state_status
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database
from native_database_fixture import native_database_teardown
from runtime_assertion_support import assert_rejected_action_preserves_state_hash as reject_unchanged


def state_host():
    players={s:SimpleNamespace(life=40,poison=0,in_game=True,stats={},zones={z:[] for z in ('hand','graveyard','battlefield','library','exile')}) for s in 'ABCD'}
    source=CardInstance(object_id='source',ref='source',oracle_id='generic-source',printed_name='Generic Source',owner='A',controller='A',zone='battlefield')
    state=SimpleNamespace(players=players,turn_order=list('ABCD'),turn_sequence=1,active_player='A',cards={'source':source},monarch=None,turn_history=TurnHistory(turn_sequence=1))
    class Host:
        def __init__(self):self.state=state;self.power='4';self.layers=[]
        def _public_object_query_result(self,card,*,_maximum_layer):
            self.layers.append(_maximum_layer);data={'type_line':'Creature — Soldier','power':self.power,'toughness':'4','colors':[],'keywords':[]}
            return object_query_result(card,data,type_parts=type_parts(data['type_line']),known_to_actor=True,attached_to_ref=None)
    return Host(),source


class ActivationPublicStateCompilerTests(unittest.TestCase):
    def test_two_per_turn_limit_closes_only_its_printed_scope(self):
        from quorune import activation_restriction_composition

        body = "This creature gets +1/+0 until end of turn."
        text = "{B}: " + body + " Activate no more than twice each turn."

        def keeps_the_typed_limit():
            ability, = parse_activated_abilities(card_name="Test Creature", oracle_text=text)
            self.assertIs(ActivationLimit.TWICE_PER_TURN, ability.activation_limit)

        keeps_the_typed_limit()
        native = activation_restriction_composition.native
        match = native.compiled_activation_restriction_suffix

        def omit_twice(text):
            result = match(text)
            return None if result is not None and result[0] == "twice" else result

        with patch.object(native, "compiled_activation_restriction_suffix", side_effect=omit_twice):
            with self.assertRaises(AssertionError):
                keeps_the_typed_limit()
        ability, = parse_activated_abilities(card_name="Test Creature", oracle_text=text)
        self.assertEqual(body, _activated_effect_material(ability))
        record = query_record(text)
        registry = load_default_capability_registry()
        exact = compile_oracle_card(record, capability_registry=registry, capability_profile="commander_review")
        self.assertEqual("exact", exact.status, exact.material_residuals)
        self.assertTrue(any(ACTIVATION_TWICE_PER_TURN_CAPABILITY in node.capability_dependencies
                            for node in exact.faces[0].nodes))
        malformed = replace(record, oracle_text=text.replace("twice", "three times"))
        refused = compile_oracle_card(malformed, capability_registry=registry, capability_profile="commander_review")
        self.assertNotEqual("exact", refused.status)

    def test_withdrawing_two_per_turn_authority_keeps_a_trusted_once_per_turn_activation(self):
        from capability_evidence_support import build_verified_capability_registry

        raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        next(row for row in raw["capabilities"] if row["id"] == ACTIVATION_TWICE_PER_TURN_CAPABILITY).update(
            status="blocked", blockers=["Two-use activation authority withdrawn"],
        )
        registry = build_verified_capability_registry(raw)
        body = "{B}: This creature gets +1/+0 until end of turn. "
        twice = compile_oracle_card(query_record(body + "Activate no more than twice each turn."),
                                  capability_registry=registry, capability_profile="commander_review")
        once = compile_oracle_card(query_record(body + "Activate only once each turn."),
                                 capability_registry=registry, capability_profile="commander_review")
        residual, = twice.material_residuals
        self.assertIn(f"capability:status:{ACTIVATION_TWICE_PER_TURN_CAPABILITY}:blocked", residual.blockers)
        self.assertEqual("exact", once.status, once.material_residuals)

    def test_second_use_is_per_turn_and_copy_reset_leaves_other_abilities_untouched(self):
        source = SimpleNamespace(annotations={}, controller="A")
        arguments = {"ability_id": "ab1", "limit": ActivationLimit.TWICE_PER_TURN, "turn_sequence": 4}
        self.assertTrue(activation_usage_verdict(source, **arguments).available)
        commit_activation_usage(source, **arguments)
        source.controller = "B"
        self.assertTrue(activation_usage_verdict(source, **arguments).available)
        commit_activation_usage(source, **arguments)
        self.assertFalse(activation_usage_verdict(source, **arguments).available)
        before = deepcopy(source.annotations)
        with self.assertRaisesRegex(ActivationUsageError, "already_activated_this_turn"):
            commit_activation_usage(source, **arguments)
        self.assertEqual(before, source.annotations)
        self.assertTrue(activation_usage_verdict(source, **{**arguments, "turn_sequence": 5}).available)
        reset_copied_activation_usage(source, ability_ids=("ab2",))
        self.assertFalse(activation_usage_verdict(source, **arguments).available)
        reset_copied_activation_usage(source, ability_ids=("ab1",))
        self.assertTrue(activation_usage_verdict(source, **arguments).available)

    def test_shared_land_name_restriction_requires_one_name_common_to_the_group(self):
        from quorune.rules.activation import conditions

        spec = activation_restriction_spec("if you control three or more lands with the same name")
        condition, = spec.conditions
        self.assertEqual(condition, ActivationCondition.from_dict(condition.to_dict()))
        self.assertIs(condition.kind, ActivationConditionKind.CONTROLS_THREE_SAME_NAMED_LANDS)
        with self.assertRaises(ValueError):
            replace(condition, minimum=2)
        self.assertIsNone(activation_restriction_spec("if you control three or more lands with the same type"))

        land_names = (("A", "B"), ("A", "C"), ("B", "C"), ("A",), ("A",), ())
        cards = {
            str(index): SimpleNamespace(
                controller="B" if index == 3 else "A", phased_out=index == 4, rules_names=names,
            )
            for index, names in enumerate(land_names)
        }
        player = SimpleNamespace(zones={"battlefield": tuple(cards)})
        host = SimpleNamespace(
            state=SimpleNamespace(cards=cards, players={"A": player}),
            _public_object_query_result=lambda card: SimpleNamespace(
                types=("land",), public_rules_names=card.rules_names,
            ),
        )

        def excludes_pairwise_overlap():
            self.assertEqual("unavailable", conditions._typed_condition_status(host, "A", condition, None)[0])

        excludes_pairwise_overlap()
        with patch.object(conditions, "_same_named_land_condition_status", return_value=("payable", None)):
            with self.assertRaises(AssertionError):
                excludes_pairwise_overlap()
        cards["2"].rules_names = ("A",)
        self.assertEqual(("payable", None), conditions._typed_condition_status(host, "A", condition, None))

    def test_new_condition_codec_round_trips_and_preserves_legacy_payloads(self):
        spec=activation_restriction_spec("if this creature's power is 4 or greater",source_name='Generic Source').conditions[0]
        self.assertEqual(spec,ActivationCondition.from_dict(spec.to_dict()));self.assertEqual(2,spec.to_dict()['schema_version'])
        old=ActivationCondition(ActivationConditionKind.CONTROLS_TYPE,minimum=1,card_type='land')
        self.assertEqual({'kind':'controls_type','minimum':1,'card_type':'land'},old.to_dict())
        for change in ({'schema_version':True},{'schema_version':1},{'kind':'controls_type'},{'extra':None}):
            with self.assertRaises(ValueError):ActivationCondition.from_dict({**spec.to_dict(),**change})
        with self.assertRaises(ValueError):replace(spec,minimum=1)

    def test_source_predicate_uses_complete_current_value_and_missing_is_unresolved(self):
        host,source=state_host();condition=activation_restriction_spec("if this creature's power is 4 or greater",source_name='Generic Source').conditions[0]
        self.assertEqual(('payable',None),activation_public_state_status(host,'A',source,condition));self.assertEqual([None],host.layers)
        self.assertEqual('unavailable',activation_public_state_status(host,'B',source,condition)[0])
        host.power='3';self.assertEqual('unavailable',activation_public_state_status(host,'A',source,condition)[0])
        host.power='*';self.assertEqual('unresolved',activation_public_state_status(host,'A',source,condition)[0])
        host.power='0';zero=ActivationCondition(ActivationConditionKind.FIXED_PUBLIC_STATE,public_state=fixed_public_state_condition("this creature's power is 0 or greater",source_name='Generic Source'))
        self.assertEqual(('payable',None),activation_public_state_status(host,'A',source,zero))

    def test_opponent_poison_is_not_sum_or_own_poison_and_history_is_current(self):
        host,source=state_host();host.state.players['A'].poison=4;host.state.players['B'].poison=1;host.state.players['C'].poison=2
        condition=activation_restriction_spec('if an opponent has three or more poison counters',source_name='Generic Source').conditions[0]
        self.assertEqual('unavailable',activation_public_state_status(host,'A',source,condition)[0])
        host.state.players['B'].poison=3;self.assertEqual(('payable',None),activation_public_state_status(host,'A',source,condition))
        host.state.players['B'].in_game=False;self.assertEqual('unavailable',activation_public_state_status(host,'A',source,condition)[0])
        condition=activation_restriction_spec('if five or more creatures died this turn',source_name='Generic Source').conditions[0]
        host.state.turn_history.events=[TurnHistoryEvent('creature_died',actor='C',object_incarnation=str(i),types=('creature',)) for i in range(5)]
        self.assertEqual(('payable',None),activation_public_state_status(host,'A',source,condition))
        host.state.turn_history=None;self.assertEqual('unresolved',activation_public_state_status(host,'A',source,condition)[0])

    def test_named_source_and_complete_suffix_composition_reuse_shared_grammar(self):
        text="{T}: Draw a card. Activate only if Kitsa's power is 3 or greater and only once each turn."
        ability=parse_activated_abilities(card_name='Kitsa, Otterball Elite',oracle_text=text,keywords=())[0]
        self.assertEqual('Draw a card.',_activated_effect_material(ability,source_name='Kitsa, Otterball Elite'))
        self.assertEqual('once_per_turn',ability.activation_limit.value)
        self.assertIsNone(activation_restriction_spec("if Another Card's power is 3 or greater",source_name='Kitsa, Otterball Elite'))
        for tail in ('if you will draw a card this turn','if you control a creature that fought this turn','if this creature is secretly chosen'):
            self.assertIsNone(activation_restriction_spec(tail,source_name='Generic Source'))

    def test_bypassing_current_predicate_mutant_is_killed(self):
        import quorune.rules.activation.public_state_conditions as owner
        host,source=state_host();host.power='3';condition=activation_restriction_spec("if this creature's power is 4 or greater",source_name='Generic Source').conditions[0]
        def witness():self.assertEqual('unavailable',owner.activation_public_state_status(host,'A',source,condition)[0])
        witness()
        with patch.object(owner,'activation_public_state_status',return_value=('payable',None)),self.assertRaises(AssertionError):witness()

    def test_verified_shared_activation_withdrawal_keeps_existing_basic_mana(self):
        from capability_evidence_support import build_verified_capability_registry
        record=query_record("{T}: Target creature gets +4/+4 until end of turn. Activate only if this creature's power is 4 or greater.")
        self.assertEqual('exact',compile_oracle_card(record,capability_registry=load_default_capability_registry()).status)
        raw=read_capability_registry_document(ROOT/'quorune/rules/capability-registry.json');next(r for r in raw['capabilities'] if r['id']==CAPABILITY).update(status='blocked',blockers=['activation predicate owner withdrawn'])
        registry = build_verified_capability_registry(raw)
        self.assertNotEqual('exact',compile_oracle_card(record,capability_registry=registry).status)
        self.assertEqual('exact',compile_oracle_card(replace(record,oracle_text='{T}: Add {G}.'),capability_registry=registry).status)


class ActivationPublicStateNativeTests(unittest.TestCase):
    register_fixture_cards_on_add=True
    use_selected_catalog = SelectedCatalogFixture.use_selected_catalog
    session=native.CastSpellManaValueNativeTests.session
    add=native.CastSpellManaValueNativeTests.add
    prepare=native.CastSpellManaValueNativeTests.prepare
    cast=native.CastSpellManaValueNativeTests.cast
    cast_for=native.CastSpellManaValueNativeTests.cast_for
    action=native.CastSpellManaValueNativeTests.action
    priority=native.CastSpellManaValueNativeTests.priority
    checkpoint=native.CastSpellManaValueNativeTests.checkpoint
    resolve=native.CastSpellManaValueNativeTests.resolve
    replay=native.CastSpellManaValueNativeTests.replay
    assert_closed=native.CastSpellManaValueNativeTests.assert_closed
    until=native.CastSpellManaValueNativeTests.until

    @classmethod
    def setUpClass(cls):
        cls.temporary=tempfile.TemporaryDirectory();path=Path(cls.temporary.name)/'activation-public-state.sqlite3'
        build_fixture_database([
            ROOT / "tests/fixtures/bound-effect-program-cards.json",
            ROOT / "tests/fixtures/activation-public-state-cards.json",
            ROOT / "tests/fixtures/distinct-land-names-cards.json",
            ROOT / "tests/fixtures/thespians-stage-cards.json",
        ], path)
        cls.db=CardDatabase(path);cls.registry=load_default_capability_registry()
        cls.deck=DeckDefinition('Activation predicates',[DeckEntry('Isamaru, Hound of Konda',1,'commander'),DeckEntry('Generic Bound Plains',30)],['Isamaru, Hound of Konda'])

    tearDownClass = native_database_teardown()

    def offered(self,session,source,ability_id):
        return next((r for r in session.packet('pilot:A',full=True)['decision']['ctx']['legal']['actions'] if r['id']=='activate:'+source.ref+':'+ability_id),None)

    def test_creature_entry_restriction_has_exact_controller_history(self):
        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.public_history_query_model import PUBLIC_HISTORY_QUERY_CAPABILITY, PublicHistoryQuerySpec

        self.use_selected_catalog()
        record = self.db.lookup("Zhalfirin Decoy", fuzzy=False)
        self.assertEqual(("b22e55ef-fb74-4991-a43b-9d3ce06c23e5", "{1}{W}", "Creature — Human Soldier", "1", "3"),
                         (record.oracle_id, record.mana_cost, record.type_line, record.power, record.toughness))
        clause = "you had a creature enter the battlefield under your control this turn"
        self.assertEqual("{T}: Tap target creature. Activate only if " + clause + ".", record.oracle_text)
        self.assertEqual(["Zhalfirin Decoy’s ability can be activated even if a creature entered the battlefield "
                          "under your control only before Zhalfirin Decoy entered the battlefield, and even if "
                          "that creature has left the battlefield."], [r.comment for r in self.db.rulings(record)])
        for options in ({}, {"capability_profile": "commander_review"}):
            ir = compile_oracle_card(record, capability_registry=self.registry, **options)
            self.assertEqual("exact", ir.status, ir.material_residuals)
            self.assertFalse(ir.material_residuals)
        condition, = activation_restriction_spec("if " + clause, source_name=record.name).conditions
        self.assertEqual(PublicHistoryQuerySpec("permanent_entered", relation="controller", types_all=("creature",)),
                         condition.public_state.history_query)
        self.assertEqual(1, condition.public_state.amount)
        self.assertEqual(condition.public_state, fixed_public_state_condition(
            "a creature entered the battlefield under your control this turn", source_name=record.name))
        for altered in ("last turn", "this combat"):
            near = replace(record, oracle_text=record.oracle_text.replace("this turn", altered))
            self.assertTrue(compile_oracle_card(near, capability_registry=self.registry).material_residuals)
        game = self.session(603637090)
        self.assertIs(game.engine.card_db, self.db)
        source = self.add(game.engine, record.name, zone="hand")
        self.assert_closed(game, source)
        ability, = [p for p in game.engine.semantics.programs_for_oracle(record.oracle_id)
                    if CAPABILITY in p.capability_dependencies]
        self.assertTrue(game.engine.semantic_program_is_current_trusted(ability))
        self.assertFalse(ability.requires_arbiter)
        for missing in (CAPABILITY, PUBLIC_HISTORY_QUERY_CAPABILITY):
            deps = tuple(dep for dep in ability.capability_dependencies if dep != missing)
            changed = replace(ability, capability_dependencies=deps,
                              capability_closure=self.registry.closure(deps, profile="commander_review").to_dict())
            denied = bind_semantic_program_runtime(changed, capability_registry=self.registry, profile="commander_review")
            self.assertFalse(denied["strict"])
            self.assertIn("capability:undeclared_runtime_dependency:" + missing, denied["blockers"])

    def test_creature_entry_restriction_prior_entry_survives_departure_then_resets(self):
        from runtime_assertion_support import advance_journey_until

        self.use_selected_catalog()
        game = self.session(603637091)
        source = self.add(game.engine, "Zhalfirin Decoy")
        source.acquired_control_turn_count = -1
        borrowed = self.add(game.engine, "Zhalfirin Decoy", seat="B", ref="borrowed-decoy")
        steal = self.add(game.engine, "Blind with Anger", zone="hand")
        target = self.add(game.engine, "Air Elemental", seat="C")
        tokens = self.add(game.engine, "Raise the Alarm", seat="C", zone="hand")
        bounce = self.add(game.engine, "Unsummon", seat="B", zone="hand")
        creature = self.add(game.engine, "Grizzly Bears", zone="hand")
        artifact = self.add(game.engine, "Sol Ring", zone="hand")
        game.state.players["C"].mana_pool.update({"C": 1, "W": 1})
        game.state.players["B"].mana_pool["U"] = 1
        scenario.prepare_checkpoint(self, game, source, mana={"C": 5, "G": 1, "R": 1})
        command = {"action_id": "activate:" + source.ref + ":ab1", "targets": [target.ref], "pay": "auto"}

        def unavailable():
            self.priority(game, "A")
            self.assertIsNone(self.offered(game, source, "ab1"))
            reject_unchanged(self, game, "pilot:A", command)
            self.assertFalse(game.state.cards[source.object_id].tapped)

        unavailable()
        self.cast(game, "C", tokens)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(2, sum(c.is_token and c.controller == "C" and c.zone == "battlefield"
                                for c in game.state.cards.values()))
        unavailable()
        self.cast_for(game, "A", artifact, reserve={"C": 4, "G": 1, "R": 1})
        self.assertIsNone(self.resolve(game))
        unavailable()
        self.cast_for(game, "A", creature, reserve={"C": 3, "R": 1})
        unavailable()
        self.assertIsNone(self.resolve(game))
        self.cast(game, "B", bounce, [creature.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual("hand", game.state.cards[creature.object_id].zone)
        game = self.replay(game, load=True)
        self.assertIs(game.engine.card_db, self.db)
        self.priority(game, "A")
        self.assertEqual(command["action_id"], self.offered(game, source, "ab1")["id"])
        # The earlier creature is gone before A gains this second Decoy.
        self.cast(game, "A", steal, [borrowed.ref])
        self.assertIsNone(self.resolve(game))
        self.priority(game, "A")
        current = game.state.cards[borrowed.object_id]
        self.assertEqual(("B", "A"), (current.owner, current.controller))
        borrowed_offer = self.offered(game, current, "ab1")
        scenario.accepted_action(self, game.act, "pilot:A", {**command, "action_id": borrowed_offer["id"]})
        self.assertIsNone(self.resolve(game))
        self.assertTrue(game.state.cards[target.object_id].tapped)
        self.assertFalse(game.state.cards[source.object_id].tapped)
        advance_journey_until(self, game, lambda s: s.state.active_player == "B" and s.state.phase == "precombat_main")
        unavailable()
        self.replay(game, load=True)

    def test_creature_entry_restriction_self_haste_tap_and_target_revalidation(self):
        self.use_selected_catalog()
        for index, answer in enumerate(("sick", "source", "target")):
            with self.subTest(answer=answer):
                game = self.session(603637092 + index)
                source = self.add(game.engine, "Zhalfirin Decoy", zone="hand")
                target = self.add(game.engine, "Grizzly Bears", seat="B")
                land = self.add(game.engine, "Island", seat="B")
                bounce = self.add(game.engine, "Unsummon", seat="B", zone="hand")
                private = self.add(game.engine, "Counterspell", seat="D", zone="hand", ref="decoy-private")
                if answer != "sick":
                    self.add(game.engine, "Fervor")
                scenario.prepare_checkpoint(self, game, source, mana={"W": 1, "C": 1})
                self.cast(game, "A", source)
                self.assertIsNone(self.resolve(game))
                self.priority(game, "A")
                live = game.state.cards[source.object_id]
                command = {"action_id": "activate:" + live.ref + ":ab1", "targets": [target.ref], "pay": "auto"}
                offer = self.offered(game, live, "ab1")
                if answer == "sick":
                    self.assertIsNone(offer)
                    reject_unchanged(self, game, "pilot:A", command)
                    self.assertFalse(game.state.cards[source.object_id].tapped)
                    continue
                self.assertEqual(command["action_id"], offer["id"])
                self.assertIn(target.ref, offer["target_schema"]["legal_refs"])
                self.assertNotIn(land.ref, offer["target_schema"]["legal_refs"])
                reject_unchanged(self, game, "pilot:B", command)
                reject_unchanged(self, game, "pilot:A", {**command, "action_id": "activate:" + target.ref + ":ab1"})
                for refs in ([], [land.ref], [target.ref, live.ref]):
                    reject_unchanged(self, game, "pilot:A", {**command, "targets": refs})
                scenario.accepted_action(self, game.act, "pilot:A", command)
                self.assertTrue(game.state.cards[source.object_id].tapped)
                self.assertFalse(game.state.cards[target.object_id].tapped)
                self.assertEqual(source.object_id, game.state.stack[-1].source_object_id)
                self.cast(game, "B", bounce, [live.ref if answer == "source" else target.ref])
                game = self.replay(game, load=True)
                self.assertIsNone(self.resolve(game))
                if answer == "source":
                    self.assertEqual("hand", game.state.cards[source.object_id].zone)
                    self.assertTrue(game.state.cards[target.object_id].tapped)
                else:
                    self.assertEqual("hand", game.state.cards[target.object_id].zone)
                    self.assertFalse(game.state.cards[target.object_id].tapped)
                    self.assertTrue(game.state.cards[source.object_id].tapped)
                for viewer in ("pilot:A", "pilot:B", "pilot:C", "spectator"):
                    self.assertNotIn(private.ref, json.dumps(game.packet(viewer, full=True)))
                self.assertIn(private.ref, json.dumps(game.packet("pilot:D", full=True)))
                self.replay(game, load=True)

    def test_printed_two_use_creature_activations_pay_twice_and_reject_the_third(self):
        names = ("Fire-Belly Changeling", "Roterothopter", "Vampire Bats", "Phyrexian Battleflies", "Pit Imp")
        for index, name in enumerate(names):
            with self.subTest(name=name):
                game = self.session(60222090 + index)
                source = self.add(game.engine, name)
                scenario.prepare_checkpoint(self, game, source, mana={"C": 6, "R": 3, "B": 3})
                ability, = [row for row in game.engine._activated_abilities(game.state.cards[source.object_id])
                            if row.activation_limit is ActivationLimit.TWICE_PER_TURN]
                original_power = game.engine._numeric_stat(source.object_id, "power")
                command = {"action_id": f"activate:{source.ref}:{ability.ability_id}", "pay": "auto"}
                for _ in range(2):
                    self.priority(game, "A")
                    self.assertIsNotNone(self.offered(game, source, ability.ability_id))
                    before = authoritative_state_hash(game.state)
                    self.assertFalse(game.act("pilot:B", command).ok)
                    self.assertEqual(before, authoritative_state_hash(game.state))
                    result = scenario.accepted_action(self, game.act, "pilot:A", command)
                self.priority(game, "A")
                self.assertIsNone(self.offered(game, source, ability.ability_id))
                before = authoritative_state_hash(game.state)
                self.assertFalse(game.act("pilot:A", command).ok)
                self.assertEqual(before, authoritative_state_hash(game.state))
                game = self.replay(game, load=True)
                self.assertIsNone(self.resolve(game))
                self.assertEqual(original_power + 2, game.engine._numeric_stat(source.object_id, "power"))
                self.replay(game, load=True)

    def test_sceptre_only_adds_three_of_one_color_with_three_matching_lands(self):
        game = self.session(60510680)
        source = self.add(game.engine, "Sceptre of Eternal Glory")
        for i in range(2):
            self.add(game.engine, "Plains", ref=f"sceptre-plains-{i}")
        self.add(game.engine, "Plains", seat="B", ref="sceptre-opposing-plains")
        self.add(game.engine, "Forest")
        third = self.add(game.engine, "Plains", zone="hand", ref="sceptre-third-plains")
        scenario.prepare_checkpoint(self, game, source)

        self.priority(game, "A")
        self.assertIsNotNone(self.offered(game, source, "ab1"))
        self.assertIsNone(self.offered(game, source, "ab2"))
        command = {"action_id": f"activate:{source.ref}:ab2", "mana_output": {"R": 3}}
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:A", command).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))

        played = scenario.accepted_action(self, game.act, "pilot:A", {"action_id": f"play-land:{third.ref}"})
        self.priority(game, "A")
        self.assertIsNotNone(self.offered(game, source, "ab2"))
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:B", command).ok)
        self.assertFalse(game.act("pilot:A", {**command, "mana_output": {"R": 2, "G": 1}}).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        added = scenario.accepted_action(self, game.act, "pilot:A", command)
        self.assertEqual(3, game.state.players["A"].mana_pool["R"])
        self.assertTrue(game.state.cards[source.object_id].tapped)
        self.assertFalse(game.state.stack)
        self.replay(game, load=True)

    def test_withdrawing_shared_land_name_authority_retains_sceptres_simple_mana(self):
        from capability_evidence_support import build_verified_capability_registry

        capability = SHARED_LAND_NAME_ACTIVATION_CAPABILITY
        raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        next(row for row in raw["capabilities"] if row["id"] == capability).update(
            status="blocked", blockers=["Shared land name applicability withdrawn"],
        )
        registry = build_verified_capability_registry(raw)
        for name in ("Sceptre of Eternal Glory", "Endless Atlas"):
            with self.subTest(name=name):
                original = self.db.lookup(name, fuzzy=False)
                exact = compile_oracle_card(original, capability_registry=self.registry, capability_profile="commander_review")
                self.assertEqual("exact", exact.status, exact.material_residuals)
                refused = compile_oracle_card(original, capability_registry=registry, capability_profile="commander_review")
                residual, = refused.material_residuals
                self.assertIn("capability:status:" + capability + ":blocked", residual.blockers)
                if name == "Sceptre of Eternal Glory":
                    self.assertTrue(any(node.exact and node.kind == "mana_ability" for node in refused.faces[0].nodes))

    def test_atlas_counts_a_land_copy_and_draws_after_losing_the_matching_set(self):
        game = self.session(60222071)
        atlas = self.add(game.engine, "Endless Atlas")
        stage = self.add(game.engine, "Thespian's Stage")
        forest = self.add(game.engine, "Forest", ref="atlas-copy-target")
        self.add(game.engine, "Forest", ref="atlas-second-forest")
        response = self.add(game.engine, "Beast Within", seat="B", zone="hand")
        draw = self.add(game.engine, "Forest", zone="library", ref="atlas-private-draw")
        for source in (atlas, stage, response):
            self.assert_closed(game, source)
        self.prepare(game, mana={"C": 4})
        game.state.players["B"].mana_pool.update({"C": 2, "G": 1})
        self.checkpoint(game)

        self.priority(game, "A")
        self.assertIsNone(self.offered(game, atlas, "ab1"))
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        copy, = [row for row in actions if row["id"].startswith(f"activate:{stage.ref}:") and row.get("target_schema")]
        receipt = game.act("pilot:A", {"action_id": copy["id"], "targets": [forest.ref], "pay": "auto"})
        self.assertTrue(receipt.ok, receipt.summary)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("Forest", game.engine.display_name(stage.object_id))
        self.priority(game, "A")
        offer = self.offered(game, atlas, "ab1")
        self.assertIsNotNone(offer)
        receipt = scenario.accepted_action(self, game.act, "pilot:A", {"action_id": offer["id"], "pay": "auto"})

        self.cast(game, "B", response, [forest.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual("graveyard", game.state.cards[forest.object_id].zone)
        self.assertEqual("hand", game.state.cards[draw.object_id].zone)
        for seat in "BCD":
            self.assertNotIn(draw.ref, json.dumps(game.packet(f"pilot:{seat}", full=True)))
        self.replay(game, load=True)

    def test_runtime_shared_activation_dependency_is_inferred_without_declaration(self):
        from quorune.card_programs.binding import bind_semantic_program_runtime
        session=self.session(603637001);source=self.add(session.engine,'Greenhilt Trainee');checked=0
        for program in session.engine.semantics.programs_for_oracle(source.oracle_id):
            if CAPABILITY not in program.capability_dependencies:continue
            checked+=1;deps=tuple(c for c in program.capability_dependencies if c!=CAPABILITY)
            changed=replace(program,capability_dependencies=deps,capability_closure=self.registry.closure(deps,profile='commander_review').to_dict())
            result=bind_semantic_program_runtime(changed,capability_registry=self.registry,profile='commander_review')
            self.assertFalse(result['strict']);self.assertIn('capability:undeclared_runtime_dependency:'+CAPABILITY,result['blockers'])
        self.assertGreater(checked,0)

    def test_actual_trainee_offers_and_commands_follow_power_but_queued_result_survives_departure(self):
        session=self.session(603637010);source=self.add(session.engine,'Greenhilt Trainee',zone='hand');target=self.add(session.engine,'Grizzly Bears');target.counters['+1/+1']=3
        self.add(session.engine,'Fervor');pump=self.add(session.engine,'Giant Growth',zone='hand');again=self.add(session.engine,'Giant Growth',zone='hand',ref='second-growth');self.add(session.engine,'Forest')
        weaken=self.add(session.engine,'Disfigure',seat='B',zone='hand');bounce=self.add(session.engine,'Unsummon',seat='B',zone='hand')
        private=session.state.cards[session.state.players['D'].zones['hand'][0]].ref
        self.assert_closed(session,source);self.prepare(session,mana={'C':3,'G':2});session.state.players['B'].mana_pool.update({'B':1,'U':1});self.checkpoint(session)
        self.cast_for(session,'A',source,reserve={'G':1});self.assertIsNone(self.resolve(session));self.priority(session,'A');self.assertIsNone(self.offered(session,source,'ab1'))
        self.cast(session,'A',pump,[source.ref]);self.assertIsNone(self.resolve(session));self.priority(session,'A');old=self.offered(session,source,'ab1');self.assertIsNotNone(old)
        self.cast(session,'B',weaken,[source.ref]);self.assertIsNone(self.resolve(session));self.priority(session,'A');self.assertIsNone(self.offered(session,source,'ab1'))
        before=authoritative_state_hash(session.state);command={'action_id':old['id'],'targets':[target.ref],'pay':'auto'}
        self.assertFalse(session.act('pilot:A',command).ok);self.assertEqual(before,authoritative_state_hash(session.state))
        self.cast(session,'A',again,[source.ref]);self.assertIsNone(self.resolve(session));self.priority(session,'A');self.assertIsNotNone(self.offered(session,source,'ab1'))
        result=session.act('pilot:A',command);self.assertTrue(result.ok,result.summary);self.assertTrue(session.state.cards[source.object_id].tapped)
        self.cast(session,'B',bounce,[source.ref]);session=self.replay(session,load=True);self.assertIsNone(self.resolve(session))
        self.assertEqual('hand',session.state.cards[source.object_id].zone);self.assertEqual(9,session.engine._numeric_stat(target.object_id,'power'))
        for seat in 'ABC':self.assertNotIn(private,json.dumps(session.packet('pilot:'+seat,full=True)))
        self.replay(session,load=True)

    def test_actual_shrine_counter_restriction_is_not_rechecked_after_accepted_activation(self):
        session=self.session(603637020);source=self.add(session.engine,'Luxa River Shrine');source.counters['brick']=3
        remover=self.add(session.engine,'Vampire Hexmage',seat='B');self.assert_closed(session,source);self.prepare(session);self.checkpoint(session)
        life=session.state.players['A'].life;self.priority(session,'A');offered=self.offered(session,source,'ab2');self.assertIsNotNone(offered)
        result=session.act('pilot:A',{'action_id':offered['id'],'pay':'auto'});self.assertTrue(result.ok,result.summary)
        self.priority(session,'B');remove=next(r for r in session.packet('pilot:B',full=True)['decision']['ctx']['legal']['actions'] if r['id'].startswith('activate:'+remover.ref+':'))
        result=session.act('pilot:B',{'action_id':remove['id'],'targets':[source.ref],'pay':'auto'});self.assertTrue(result.ok,result.summary)
        session=self.replay(session,load=True);self.assertIsNone(self.resolve(session));self.assertEqual({},session.state.cards[source.object_id].counters)
        self.assertEqual(life+2,session.state.players['A'].life);self.replay(session,load=True)

    def test_actual_sphere_uses_one_opponent_poison_threshold_and_closed_mana_output(self):
        session=self.session(603637030);source=self.add(session.engine,'Glistening Sphere');spell=self.add(session.engine,'Prologue to Phyresis',zone='hand')
        session.state.players['A'].poison=4;session.state.players['B'].poison=1;session.state.players['C'].poison=2
        self.assert_closed(session,source);self.assert_closed(session,spell);self.prepare(session,mana={'C':1,'U':1});self.checkpoint(session)
        self.priority(session,'A');self.assertIsNone(self.offered(session,source,'ab4'))
        expected=session.state.cards[session.state.players['A'].zones['library'][-1]].ref
        self.cast(session,'A',spell);self.assertIsNone(self.resolve(session));self.priority(session,'A')
        self.assertEqual(3,session.state.players['C'].poison);offered=self.offered(session,source,'ab4');self.assertIsNotNone(offered)
        before=authoritative_state_hash(session.state)
        self.assertFalse(session.act('pilot:B',{'action_id':offered['id'],'mana_output':{'G':3}}).ok);self.assertEqual(before,authoritative_state_hash(session.state))
        self.assertFalse(session.act('pilot:A',{'action_id':offered['id'],'mana_output':{'G':4}}).ok);self.assertEqual(before,authoritative_state_hash(session.state))
        result=session.act('pilot:A',{'action_id':offered['id'],'mana_output':{'G':3}});self.assertTrue(result.ok,result.summary)
        self.assertEqual(3,session.state.players['A'].mana_pool['G']);self.assertTrue(session.state.cards[source.object_id].tapped)
        for seat in 'BCD':self.assertNotIn(expected,json.dumps(session.packet('pilot:'+seat,full=True)))
        self.replay(session,load=True)

    def test_actual_flywheel_conditional_mana_is_shared_with_automatic_payment_after_crew(self):
        session=self.session(603637040);source=self.add(session.engine,'Flywheel Racer');source.acquired_control_turn_count=-1
        body=self.add(session.engine,'Grizzly Bears');spell=self.add(session.engine,'Giant Growth',zone='hand')
        self.assert_closed(session,source);self.prepare(session);self.checkpoint(session);self.priority(session,'A')
        self.assertIsNone(self.offered(session,source,'ab2'));before=authoritative_state_hash(session.state)
        self.assertFalse(session.act('pilot:A',{'action_id':'cast:'+spell.ref,'targets':[body.ref],'pay':'auto'}).ok);self.assertEqual(before,authoritative_state_hash(session.state));self.assertFalse(source.tapped)
        crew=next(a for a in session.engine._activated_abilities(session.state.cards[source.object_id]) if a.crew_threshold is not None)
        offered=self.offered(session,source,crew.ability_id);self.assertIsNotNone(offered)
        result=session.act('pilot:A',{'action_id':offered['id'],'cost_cards':[body.ref],'pay':'auto'});self.assertTrue(result.ok,result.summary)
        session=self.replay(session,load=True);self.assertIsNone(self.resolve(session));self.priority(session,'A');self.assertIsNotNone(self.offered(session,source,'ab2'))
        self.cast(session,'A',spell,[body.ref]);self.assertIsNone(self.resolve(session))
        self.assertTrue(session.state.cards[source.object_id].tapped);self.assertEqual(5,session.engine._numeric_stat(body.object_id,'power'));self.replay(session,load=True)

    def test_actual_scrounger_history_counts_foreign_token_death_and_excludes_exile(self):
        session=self.session(603637050);source=self.add(session.engine,'Undercity Scrounger',zone='hand');self.add(session.engine,'Fervor')
        create=self.add(session.engine,'Raise the Alarm',seat='B',zone='hand');exile=self.add(session.engine,'Final Reward',zone='hand');kill=self.add(session.engine,'Doom Blade',zone='hand')
        self.add(session.engine,'Vedalken Orrery',seat='B');self.assert_closed(session,source)
        self.prepare(session,mana={'C':7,'B':3});session.state.players['B'].mana_pool.update({'C':1,'W':1});self.checkpoint(session)
        self.cast_for(session,'A',source,reserve={'C':5,'B':2});self.assertIsNone(self.resolve(session));self.cast(session,'B',create);self.assertIsNone(self.resolve(session))
        tokens=[c for c in session.state.cards.values() if c.zone=='battlefield' and c.is_token];self.assertEqual(2,len(tokens));self.priority(session,'A');self.assertIsNone(self.offered(session,source,'ab1'))
        self.cast_for(session,'A',exile,[tokens[0].ref],reserve={'C':1,'B':1});self.assertIsNone(self.resolve(session));self.priority(session,'A');self.assertIsNone(self.offered(session,source,'ab1'))
        self.cast(session,'A',kill,[tokens[1].ref]);self.assertIsNone(self.resolve(session));self.priority(session,'A');offered=self.offered(session,source,'ab1');self.assertIsNotNone(offered)
        result=session.act('pilot:A',{'action_id':offered['id'],'pay':'auto'});self.assertTrue(result.ok,result.summary)
        session=self.replay(session,load=True);self.assertIsNone(self.resolve(session));self.assertEqual(1,sum(c.zone=='battlefield' and c.is_token and 'Treasure' in c.printed_name for c in session.state.cards.values()));self.replay(session,load=True)

    def test_dark_fortress_native_entry_or_current_basic_land_opens_its_colored_modes(self):
        for fresh_entry in (False, True):
            with self.subTest(fresh_entry=fresh_entry):
                game = self.session(60510020 + fresh_entry)
                dark = self.add(game.engine, "Dark Fortress", zone="hand" if fresh_entry else "battlefield")
                basic = self.add(game.engine, "Plains", zone="hand", ref="dark-fortress-own-basic")
                self.add(game.engine, "Plains", seat="B", ref="dark-fortress-opponent-basic")
                scenario.prepare_checkpoint(self, game, dark)
                if not fresh_entry:
                    self.assertIsNotNone(self.offered(game, dark, "ab1"))
                    self.assertIsNone(self.offered(game, dark, "ab2"))
                    denied = {"action_id": f"activate:{dark.ref}:ab2", "mana_output": {"B": 1}}
                    before = authoritative_state_hash(game.state)
                    self.assertFalse(game.act("pilot:A", denied).ok)
                    self.assertEqual(before, authoritative_state_hash(game.state))
                land = dark if fresh_entry else basic
                result = scenario.accepted_action(self, game.act, "pilot:A", {"action_id": f"play-land:{land.ref}"})
                self.priority(game, "A")
                offer = self.offered(game, dark, "ab2")
                self.assertIsNotNone(offer)
                color = "R" if fresh_entry else "B"
                result = game.act("pilot:A", {"action_id": offer["id"], "mana_output": {color: 1}})
                self.assertTrue(result.ok, result.summary)
                self.assertTrue(game.state.cards[dark.object_id].tapped)
                self.assertEqual(1, game.state.players["A"].mana_pool[color])
                self.assertFalse(game.state.stack)
                self.replay(game, load=True)

    def test_dark_fortress_automatic_payment_requires_the_same_typed_activation_condition(self):
        game = self.session(60510022)
        dark = self.add(game.engine, "Dark Fortress")
        basic = self.add(game.engine, "Plains", zone="hand")
        spell = self.add(game.engine, "Doom Blade", zone="hand")
        creature = self.add(game.engine, "Grizzly Bears", seat="B")
        scenario.prepare_checkpoint(self, game, dark, mana={"C": 1})
        command = {"action_id": f"cast:{spell.ref}", "targets": [creature.ref], "pay": "auto"}
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:A", command).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.assertFalse(game.state.cards[dark.object_id].tapped)
        played = scenario.accepted_action(self, game.act, "pilot:A", {"action_id": f"play-land:{basic.ref}"})
        self.priority(game, "A")
        result = scenario.accepted_action(self, game.act, "pilot:A", command)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("graveyard", game.state.cards[creature.object_id].zone)
        self.assertTrue(game.state.cards[dark.object_id].tapped)
        self.replay(game, load=True)

    def test_web_watch_exile_receipt_allows_direct_and_automatic_mana_only_for_that_cast(self):
        from quorune.mana_provenance import mana_provenance_lots
        from quorune.mana_spend_rules import EXILE_CAST_MANA_RESTRICTION

        for manual in (False, True):
            with self.subTest(manual=manual):
                game = self.session(60510640 + manual)
                watch = self.add(game.engine, "Interdimensional Web Watch", zone="hand")
                hand_spell = self.add(game.engine, "Doom Blade", zone="hand", ref="web-watch-hand-blade")
                exiled_spell = self.add(game.engine, "Doom Blade", zone="library", ref="web-watch-exiled-blade")
                self.add(game.engine, "Plains", zone="library", ref="web-watch-library-plains")
                victim = self.add(game.engine, "Grizzly Bears", seat="B")
                scenario.prepare_checkpoint(self, game, watch, mana={"C": 4})
                self.cast(game, "A", watch)
                self.assertIsNone(self.resolve(game))
                self.assertEqual("exile", game.state.cards[exiled_spell.object_id].zone)
                self.priority(game, "A")
                if manual:
                    ability = next(row for row in game.engine._activated_abilities(game.state.cards[watch.object_id])
                                   if row.mana_spend_restriction == EXILE_CAST_MANA_RESTRICTION)
                    offer = self.offered(game, watch, ability.ability_id)
                    self.assertIsNotNone(offer)
                    produced = game.act("pilot:A", {"action_id": offer["id"], "mana_output": {"B": 1, "R": 1}})
                    self.assertTrue(produced.ok, produced.summary)
                    lots = [lot.bundle for lot in mana_provenance_lots(game.state.players["A"])
                            if lot.restriction == EXILE_CAST_MANA_RESTRICTION]
                    self.assertEqual([(("B", 1), ("R", 1))], lots)
                hand = {"action_id": f"cast:{hand_spell.ref}", "targets": [victim.ref], "pay": "auto"}
                before = authoritative_state_hash(game.state)
                self.assertFalse(game.act("pilot:A", hand).ok)
                self.assertEqual(before, authoritative_state_hash(game.state))
                result = game.act("pilot:A", {**hand, "action_id": f"cast:{exiled_spell.ref}"})
                self.assertTrue(result.ok, result.summary)
                self.assertTrue(game.state.cards[watch.object_id].tapped)
                self.assertEqual("exile", game.state.stack[-1].context["cast_origin"])
                game = self.replay(game, load=True)
                self.assertIsNone(self.resolve(game))
                self.assertEqual("graveyard", game.state.cards[victim.object_id].zone)
                self.assertEqual("hand", game.state.cards[hand_spell.object_id].zone)
                self.replay(game, load=True)

    def test_cast_origin_mana_requires_the_sealed_typed_exile_context(self):
        from quorune.mana_restrictions import (
            ability_mana_spend_context, bind_exiled_spell_mana_spending, mana_restriction_allows,
            spell_mana_spend_context, with_exile_cast_origin, with_spell_spend_colors,
        )
        from quorune.mana_spend_rules import EXILE_CAST_MANA_RESTRICTION

        spell = spell_mana_spend_context("Instant")
        exact = with_exile_cast_origin(spell)
        for context in (None, spell, ability_mana_spend_context("Artifact"),
                        bind_exiled_spell_mana_spending(spell, payer="A"),
                        exact + ";cast-origin=hand", exact + ";cast-origin=exile"):
            with self.subTest(context=context):
                self.assertFalse(mana_restriction_allows(EXILE_CAST_MANA_RESTRICTION, context))
        for context in (exact, with_spell_spend_colors(exact, ("B",)),
                        bind_exiled_spell_mana_spending(exact, payer="A")):
            with self.subTest(context=context):
                self.assertTrue(mana_restriction_allows(EXILE_CAST_MANA_RESTRICTION, context))

        from quorune.mana_spend_rules import ManaSpendRule

        def rejects_original_hand_context():
            self.assertFalse(mana_restriction_allows(EXILE_CAST_MANA_RESTRICTION, spell))

        rejects_original_hand_context()
        with patch.object(ManaSpendRule, "allows", lambda _rule, action, *args, **kwargs: action == "spell"):
            with self.assertRaises(AssertionError):
                rejects_original_hand_context()

    def test_web_watch_spend_rule_withdrawal_keeps_the_exact_entry_sibling(self):
        from quorune.mana_spend_rules import EXILE_CAST_MANA_CAPABILITY
        from quorune.rules.capabilities import CapabilityRegistry

        original = self.db.lookup("Interdimensional Web Watch", fuzzy=False)
        good = compile_oracle_card(original, capability_registry=self.registry, capability_profile="commander_review")
        self.assertEqual("exact", good.status, good.material_residuals)
        raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        row = next(item for item in raw["capabilities"] if item["id"] == EXILE_CAST_MANA_CAPABILITY)
        row.update(status="blocked", blockers=["Exile cast payment authority is withheld"])
        registry = CapabilityRegistry(raw)
        registry.mark_evidence_verified(self.registry.evidence_fingerprint)
        refused = compile_oracle_card(original, capability_registry=registry, capability_profile="commander_review")
        self.assertEqual("partial", refused.status)
        self.assertIn(EXILE_CAST_MANA_CAPABILITY, str(refused.material_residuals))
        self.assertTrue(any(node.exact and node.kind == "triggered_ability" for face in refused.faces for node in face.nodes))

    def _use_catalog_for_activation_lands(self):
        from common import DB_PATH

        # Only these witnesses use the hub-selected catalog. The class fixture
        # supplies synthetic predicate records for the other tests.
        self.db = self.enterContext(CardDatabase(DB_PATH))
        commander = "Isamaru, Hound of Konda"
        self.deck = DeckDefinition("Land activation", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Plains", 30),
        ], [commander])

    def _play_tapped_activation_land(self, name, oracle_id, subtype, color):
        from common import keep_all, make_session
        from runtime_assertion_support import advance_journey_until

        game = make_session(self.db, self.deck, self.deck, players=2, seed=3056021)
        keep_all(game)
        source = self.add(game.engine, name, zone="hand", ref="threshold-land")
        self.assertEqual(oracle_id, source.oracle_id)
        programs = game.engine.semantics.programs_for_oracle(oracle_id)
        self.assertCountEqual(
            ["static:front:n2", f"static:front:intrinsic-mana-{subtype}", "ability:ab3"],
            [program.ability_id for program in programs],
        )
        scenario.prepare_checkpoint(self, game, source)
        self.assertNotIn(source.ref, json.dumps(game.packet("pilot:B", full=True)))
        play, = [row for row in game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
                 if row["id"] == f"play-land:{source.ref}"]
        scenario.accepted_action(self, game.act, "pilot:A", {"action_id": play["id"]})
        land = game.state.cards[source.object_id]
        self.assertEqual(("battlefield", "A", True), (land.zone, land.controller, land.tapped))
        self.assertFalse(game.state.stack)
        types, subtypes, supertypes = game.engine._effective_type_parts(land)
        self.assertEqual(({"land"}, {subtype}), (set(types), set(subtypes)))
        self.assertNotIn("basic", supertypes)
        self.assertFalse(game.engine._effective_card_data(land)["colors"])
        intrinsic = f"intrinsic_{subtype}"
        for ability in (intrinsic, "ab3"):
            self.assertIsNone(self.offered(game, land, ability))
            reject_unchanged(self, game, "pilot:A", {"action_id": f"activate:{land.ref}:{ability}"})
        turn = game.state.turn_sequence
        advance_journey_until(
            self, game, lambda s: s.state.turn_sequence > turn and s.state.active_player == "A"
            and s.state.phase == "precombat_main", decision_principal="pilot:A",
        )
        land = game.state.cards[source.object_id]
        self.assertFalse(land.tapped)
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        offer, = [row for row in actions if row.get("source") == land.ref and row["action"] == "activate"]
        self.assertEqual(intrinsic, offer["ability"])
        self.assertTrue(offer["mana_ability"])
        command = {"action_id": offer["id"]}
        reject_unchanged(self, game, "pilot:B", command)
        scenario.accepted_action(self, game.act, "pilot:A", command)
        self.assertTrue(game.state.cards[source.object_id].tapped)
        self.assertFalse(game.state.stack)
        self.assertEqual({color: 1}, {k: v for k, v in game.state.players["A"].mana_pool.items() if v})
        self.assertFalse(any(game.state.players["B"].mana_pool.values()))
        reject_unchanged(self, game, "pilot:A", command)
        self.replay(game, load=True)
        return source.oracle_id, color

    def _colored_permanent_activation(self, name, creatures, color, case):
        # Both permanents count by current color. The nonbasic land and an
        # opponent's matching permanent must never supply the missing second.
        game = self.session(6023050 + ("unpaid", "before", "after", "exile", "counter").index(case))
        engine = game.engine
        land = self.add(engine, name, ref="threshold-source")
        self.add(engine, creatures[0], ref="first-permanent")
        second = self.add(engine, creatures[1], ref="second-permanent")
        self.add(engine, creatures[0], seat="B", ref="foreign-permanent")
        target = self.add(engine, "Grizzly Bears", zone="graveyard", ref="own-grave")
        foreign = self.add(engine, "Grizzly Bears", zone="graveyard", seat="B", ref="foreign-grave")
        response_name = {"exile": "Cremate", "counter": "Stifle"}.get(case, "Unsummon")
        response = self.add(engine, response_name, seat="B", zone="hand")
        if color == "B":
            from quorune.damage_modifier_state import DamageModifierDuration, PreventionMode
            from quorune.damage_prevention_creation import (
                PreventionShieldCreationRequest, PreventionSubjectAllocation,
                commit_prevention_shield_creation, plan_prevention_shield_creation,
            )
            shield = PreventionShieldCreationRequest(
                source_id="fixture:opponent-shield", controller="B", mode=PreventionMode.AMOUNT,
                duration=DamageModifierDuration.UNTIL_END_OF_TURN,
                subjects=(PreventionSubjectAllocation("B", 1),), label="Prevent next point",
            )
            commit_prevention_shield_creation(engine, plan_prevention_shield_creation(engine, shield))
        game.state.players["B"].mana_pool["B" if case == "exile" else "U"] = 1
        scenario.prepare_checkpoint(self, game, land, mana={"C": 1} if case == "unpaid" else {color: 1})
        self.assertNotIn(response.ref, json.dumps(game.packet("pilot:A", full=True)))
        command = {"action_id": f"activate:{land.ref}:ab3", "pay": "auto"}
        if color == "W":
            command["targets"] = [target.ref]
        if case == "unpaid":
            reject_unchanged(self, game, "pilot:A", command)
            self.assertFalse(game.state.cards[land.object_id].tapped)
            self.assertEqual(1, game.state.players["A"].mana_pool["C"])
            self.replay(game, load=True)
            return land.oracle_id, case

        offer = self.offered(game, land, "ab3")
        self.assertIsNotNone(offer)
        self.assertEqual(command["action_id"], offer["id"])
        self.assertFalse(offer.get("mana_ability"))
        subtype = {"W": "plains", "B": "swamp", "G": "forest"}[color]
        self.assertIsNotNone(self.offered(game, land, f"intrinsic_{subtype}"))
        if color == "W":
            self.assertEqual([target.ref], offer["target_schema"]["legal_refs"])
            reject_unchanged(self, game, "pilot:A", {**command, "targets": [foreign.ref]})
        else:
            self.assertFalse(offer.get("target_schema"))
        reject_unchanged(self, game, "pilot:B", command)
        if case == "before":
            self.cast(game, "B", response, [second.ref])
            self.assertIsNone(self.resolve(game))
            self.priority(game, "A")
            self.assertEqual("hand", game.state.cards[second.object_id].zone)
            self.assertIsNone(self.offered(game, land, "ab3"))
            reject_unchanged(self, game, "pilot:A", command)
            self.assertFalse(game.state.cards[land.object_id].tapped)
            self.assertEqual(1, game.state.players["A"].mana_pool[color])
            self.replay(game, load=True)
            return land.oracle_id, case

        life = {seat: player.life for seat, player in game.state.players.items()}
        library = list(game.state.players["A"].zones["library"])
        scenario.accepted_action(self, game.act, "pilot:A", command)
        self.assertTrue(game.state.cards[land.object_id].tapped)
        self.assertFalse(any(game.state.players["A"].mana_pool.values()))
        item, = game.state.stack
        self.assertEqual(land.object_id, item.source_object_id)
        if color != "W":
            self.assertFalse(item.targets)
        self.assertEqual(life, {seat: player.life for seat, player in game.state.players.items()})
        self.assertEqual("graveyard", game.state.cards[target.object_id].zone)
        reject_unchanged(self, game, "pilot:A", command)
        answer = {"counter": item.ref, "exile": target.ref}.get(case, second.ref)
        self.cast(game, "B", response, [answer])
        self.assertIsNone(self.resolve(game))
        self.assertFalse(game.state.stack)
        self.assertTrue(game.state.cards[land.object_id].tapped)
        self.assertEqual("graveyard", game.state.cards[foreign.object_id].zone)
        if case == "counter":
            self.assertEqual("battlefield", game.state.cards[second.object_id].zone)
            self.assertEqual("graveyard", game.state.cards[target.object_id].zone)
            self.assertFalse(any(game.state.players["A"].mana_pool.values()))
        elif case == "exile":
            self.assertEqual("exile", game.state.cards[target.object_id].zone)
            self.assertEqual(library, game.state.players["A"].zones["library"])
        else:
            self.assertEqual("hand", game.state.cards[second.object_id].zone)
            if color == "W":
                self.assertEqual("library", game.state.cards[target.object_id].zone)
                self.assertEqual([target.object_id, *library], game.state.players["A"].zones["library"])
            elif color == "G":
                self.assertEqual("graveyard", game.state.cards[target.object_id].zone)
                life["A"] += 1
            else:
                self.assertEqual("graveyard", game.state.cards[target.object_id].zone)
                self.assertEqual(1, len(game.state.damage_prevention_shields))
                for seat in "BCD":
                    life[seat] -= 1
        self.assertEqual(life, {seat: player.life for seat, player in game.state.players.items()})
        self.replay(game, load=True)
        return land.oracle_id, case

    def test_mistveil_plains_white_threshold_owner_bottom_and_intrinsic_mana(self):
        oid = "bb5c1817-ac22-4779-9005-251bc354f181"
        self._use_catalog_for_activation_lands()
        exercised = {self._play_tapped_activation_land("Mistveil Plains", oid, "plains", "W")}
        for case in ("unpaid", "before", "after", "exile"):
            with self.subTest(case=case):
                exercised.add(self._colored_permanent_activation(
                    "Mistveil Plains", ("Savannah Lions", "Elite Vanguard"), "W", case,
                ))
        self.assertEqual({(oid, "W"), (oid, "unpaid"), (oid, "before"), (oid, "after"), (oid, "exile")}, exercised)

    def test_leechridden_swamp_black_threshold_each_opponent_and_intrinsic_mana(self):
        oid = "d83c86c1-126d-49e9-9b13-9e55784c49c5"
        self._use_catalog_for_activation_lands()
        exercised = {self._play_tapped_activation_land("Leechridden Swamp", oid, "swamp", "B")}
        for case in ("unpaid", "before", "after"):
            with self.subTest(case=case):
                exercised.add(self._colored_permanent_activation(
                    "Leechridden Swamp", ("Walking Corpse", "Scathe Zombies"), "B", case,
                ))
        self.assertEqual({(oid, "B"), (oid, "unpaid"), (oid, "before"), (oid, "after")}, exercised)

    def test_sapseep_forest_green_threshold_life_gain_and_intrinsic_mana(self):
        name, oid = "Sapseep Forest", "8d4dcab0-86e5-4ff8-a90f-78a062664e16"
        self._use_catalog_for_activation_lands()
        exercised = {self._play_tapped_activation_land(name, oid, "forest", "G")}
        creatures = ("Grizzly Bears", "Runeclaw Bear")
        for case in ("unpaid", "before", "after", "counter"):
            with self.subTest(case=case):
                exercised.add(self._colored_permanent_activation(name, creatures, "G", case))

        # The Forest is colorless. Neither its own G production nor another
        # player's green creature makes the controller's threshold one lower.
        for count in (0, 1, 2):
            with self.subTest(controlled_green=count):
                game = self.session(6023060 + count)
                land = self.add(game.engine, name, ref="sapseep")
                for index, body in enumerate(creatures[:count]):
                    self.add(game.engine, body, ref=f"green-{index}")
                self.add(game.engine, "Grizzly Bears", seat="B", ref="other-green")
                scenario.prepare_checkpoint(self, game, land, mana={"G": 1})
                gain = {"action_id": f"activate:{land.ref}:ab3", "pay": "auto"}
                life = game.state.players["A"].life
                if count < 2:
                    self.assertIsNone(self.offered(game, land, "ab3"))
                    reject_unchanged(self, game, "pilot:A", gain)
                else:
                    self.assertIsNotNone(self.offered(game, land, "ab3"))
                mana = self.offered(game, land, "intrinsic_forest")
                self.assertTrue(mana["mana_ability"])
                scenario.accepted_action(self, game.act, "pilot:A", {"action_id": mana["id"]})
                self.assertEqual(2, game.state.players["A"].mana_pool["G"])
                self.assertEqual(life, game.state.players["A"].life)
                self.assertTrue(game.state.cards[land.object_id].tapped)
                self.assertFalse(game.state.stack)
                reject_unchanged(self, game, "pilot:A", gain)
                self.replay(game, load=True)
                exercised.add((land.oracle_id, count))
        self.assertEqual({(oid, branch) for branch in ("G", "unpaid", "before", "after", "counter", 0, 1, 2)},
                         exercised)

    def test_actual_temple_fixed_mana_reuses_existing_control_count_after_land_play(self):
        session=self.session(603637060);source=self.add(session.engine,'Temple of the False God')
        for i in range(3):self.add(session.engine,'Plains',ref='existing-plains-'+str(i))
        fifth=self.add(session.engine,'Plains',zone='hand',ref='fifth-land')
        self.assert_closed(session,source);self.prepare(session);self.checkpoint(session);self.priority(session,'A');self.assertIsNone(self.offered(session,source,'ab1'))
        before=authoritative_state_hash(session.state)
        self.assertFalse(session.act('pilot:A',{'action_id':'activate:'+source.ref+':ab1','mana_output':{'C':2}}).ok);self.assertEqual(before,authoritative_state_hash(session.state))
        result=session.act('pilot:A',{'action_id':'play-land:'+fifth.ref});self.assertTrue(result.ok,result.summary)
        self.priority(session,'A');offered=self.offered(session,source,'ab1');self.assertIsNotNone(offered)
        result=session.act('pilot:A',{'action_id':offered['id'],'mana_output':{'C':2}});self.assertTrue(result.ok,result.summary)
        self.assertEqual(2,session.state.players['A'].mana_pool['C']);self.assertTrue(session.state.cards[source.object_id].tapped);self.replay(session,load=True)
