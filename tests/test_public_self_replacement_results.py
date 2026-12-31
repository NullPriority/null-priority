from __future__ import annotations
import scenario_protocol_fixture as scenario
from quorune.rules.capabilities import read_capability_registry_document
from tests.engine_card_fixture_support import bind_witness_methods

"""CR 608.2c/614.15: fixed self-replacements precede ordinary replacements."""

import json
from pathlib import Path
import tempfile
import unittest

from common import ROOT, packet_without_decision_capability
from dataclasses import replace
from inherited_composition_fixture import InheritedNativeFixture
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.characteristic_fragments import CharacteristicQuantityScope
from quorune.continuous_conditions import FixedPublicStateConditionSpec
from quorune.preflight import card_semantic_status
from quorune.resolution_conditions import PUBLIC_SAME_TARGET_SELF_REPLACEMENT_CAPABILITY
from runtime_assertion_support import assert_rejected_action_preserves_state_hash as reject_unchanged
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database
from test_granted_skulk import record
import test_bound_effect_programs as actions
import test_ascend_city_blessing as ascend_actions
import test_self_public_zone_casting as zone_actions
from native_database_fixture import native_database_teardown, finish_bound_native_database


class PublicSelfReplacementCompilerTests(unittest.TestCase):
    def test_replacement_schema_requires_owned_otherwise_shape_and_preserves_old_variants(self):
        from copy import deepcopy
        from quorune.resolution_conditions import validate_resolution_condition_instruction
        from quorune.rules.resolution_condition_shapes import resolution_condition_node_capabilities
        text="Draw two cards. If you have the city's blessing, draw three cards instead."
        ir=compile_oracle_card(record(text,'Sorcery'),capability_registry=load_default_capability_registry(),capability_profile='commander_review')
        node=ir.faces[0].nodes[0];effect=json.loads(json.dumps(node.effects[0]))
        self.assertEqual(3,effect['schema_version']);validate_resolution_condition_instruction(effect)
        for change in ({'schema_version':True},{'otherwise_effects':[]},
                {'otherwise_mechanic_ids':[]},{'unrepresented':'extra'}):
            with self.subTest(change=tuple(change)),self.assertRaises(ValueError):
                validate_resolution_condition_instruction({**effect,**change})
        changed=deepcopy(effect);changed['otherwise_effects'][0]['op']='unowned_effect'
        self.assertFalse(resolution_condition_node_capabilities(effects=(changed,),target_schema=None,mechanic_ids=node.mechanics))
        old={k:v for k,v in effect.items() if k not in {'schema_version','otherwise_effects','otherwise_mechanic_ids'}}
        before=deepcopy(old);validate_resolution_condition_instruction(old);self.assertEqual(before,old)
        kicked={**old,'schema_version':2,'condition':{'kind':'kicked_cast','schema_version':1},'cast_fact':False}
        before=deepcopy(kicked);validate_resolution_condition_instruction(kicked);self.assertEqual(before,kicked)

    def test_withdrawn_self_replacement_capability_prevents_admission(self):
        from quorune.rules.capabilities import CapabilityRegistry
        raw=read_capability_registry_document(ROOT/'quorune/rules/capability-registry.json')
        next(cap for cap in raw['capabilities'] if cap['id']=='resolution.effect.fixed_public_self_replacement').update(
            status='blocked',blockers=['withdrawn'])
        ir=compile_oracle_card(record("Draw two cards. If you have the city's blessing, draw three cards instead.",'Sorcery'),
            capability_registry=CapabilityRegistry(raw),capability_profile='commander_review')
        self.assertNotEqual('exact',ir.status)

    def test_fixed_default_and_alternative_are_typed_independent_complete_branches(self):
        registry=load_default_capability_registry()
        for text in (
                "Draw two cards. If you have the city's blessing, draw three cards instead.",
                "Each player draws a card. If you have the city's blessing, instead only you draw a card.",
                "All creatures get -2/-2 until end of turn. If you have the city's blessing, instead only creatures your opponents control get -2/-2 until end of turn.",
                "Creatures you control get +1/+1 until end of turn. If you have the city's blessing, those creatures get +2/+2 until end of turn instead.",
                "Put a +1/+1 counter on each creature you control. If you have the city's blessing, put two +1/+1 counters on each creature you control instead."):
            with self.subTest(text=text):
                ir=compile_oracle_card(record(text,'Sorcery'),capability_registry=registry,capability_profile='commander_review')
                self.assertEqual('exact',ir.status,ir.material_residuals)
                node=ir.faces[0].nodes[0];wrapper=node.effects[-1]
                self.assertEqual(('apply_if_public_condition',3),(wrapper['op'],wrapper['schema_version']))
                self.assertEqual('$controller',wrapper['player']);self.assertTrue(wrapper['effects']);self.assertTrue(wrapper['otherwise_effects'])
                self.assertIn('resolution.effect.fixed_public_self_replacement',node.capability_dependencies)
                self.assertIsNone(node.target_schema)

    def test_optional_ambiguous_target_and_variable_self_replacements_remain_residual(self):
        registry=load_default_capability_registry()
        for text in (
                "Draw two cards. If you have the city's blessing, you may draw three cards instead.",
                "You may draw two cards. If you have the city's blessing, draw three cards instead.",
                "Target player draws two cards. If you have the city's blessing, another target player draws three cards instead.",
                "Draw two cards. If you have the city's blessing, draw X cards instead."):
            with self.subTest(text=text):
                ir=compile_oracle_card(record(text,'Sorcery'),capability_registry=registry,capability_profile='commander_review')
                self.assertNotEqual('exact',ir.status)


@bind_witness_methods(actions.BoundEffectProgramRuntimeTests, "session", "add", "checkpoint", "resolve", "replay")
class PublicSelfReplacementRuntimeTests(unittest.TestCase):
    register_fixture_cards_on_add=True
    prepare=zone_actions.SelfPublicZoneRuntimeTests.prepare
    cast=zone_actions.SelfPublicZoneRuntimeTests.cast
    assert_closed=zone_actions.SelfPublicZoneRuntimeTests.assert_closed
    lands=ascend_actions.AscendRuntimeTests.lands
    blessed=ascend_actions.AscendRuntimeTests.blessed

    @classmethod
    def setUpClass(cls):
        cls.temp=tempfile.TemporaryDirectory()
        path=Path(cls.temp.name)/'public-self-replacement.sqlite3'
        build_fixture_database([ROOT/'tests/fixtures/bound-effect-program-cards.json',
            ROOT/'tests/fixtures/event-player-subject-cards.json',
            ROOT/'tests/fixtures/ascend-city-blessing-cards.json',
            ROOT/'tests/fixtures/public-self-replacement-cards.json'],path)
        finish_bound_native_database(cls, path, deck_name='Public replacement witness')

    tearDownClass = native_database_teardown(temporary_attribute='temp')

    def test_actual_secrets_selects_self_replacement_before_external_draw_doubling(self):
        for blessed in (False,True):
            with self.subTest(blessed=blessed):
                session=self.session(410000+blessed);engine=session.engine
                self.lands(engine,9 if blessed else 8)
                reflection=self.add(engine,'Thought Reflection',ref='self-replacement-external-draw')
                source=self.add(engine,'Secrets of the Golden City',zone='hand',ref='actual-city-secrets')
                scenario.prepare_checkpoint(self, session, source, reflection, mana={'C':1,'U':2})
                hand=len(session.state.players['A'].zones['hand'])
                self.cast(session,'A',source);session=self.replay(session,load=True);self.resolve(session)
                self.assertEqual(blessed,self.blessed(session))
                self.assertEqual(hand-1+(6 if blessed else 4),len(session.state.players['A'].zones['hand']))
                drawn=[session.state.cards[oid].ref for oid in session.state.players['A'].zones['hand'][-(6 if blessed else 4):]]
                for viewer in 'BCD':
                    packet=json.dumps(session.packet('pilot:'+viewer,full=True))
                    for ref in drawn:self.assertNotIn(ref,packet)
                self.replay(session,load=True)

    def test_actual_demise_and_pride_replace_the_whole_fixed_modifier_once(self):
        for name in ('Golden Demise','Pride of Conquerors'):
            for blessed in (False,True):
                with self.subTest(name=name,blessed=blessed):
                    session=self.session(410010+blessed+len(name));engine=session.engine
                    self.lands(engine,9 if blessed else 8)
                    own=self.add(engine,'Memnite',ref='self-replacement-own-creature')
                    other=self.add(engine,'Memnite',seat='B',ref='self-replacement-opponent-creature')
                    source=self.add(engine,name,zone='hand',ref='actual-public-replacement-modifier')
                    mana={'C':1,'B':2} if name=='Golden Demise' else {'C':1,'W':1}
                    self.assert_closed(session,source);self.prepare(session,mana=mana);self.checkpoint(session)
                    self.cast(session,'A',source);session=self.replay(session,load=True);self.resolve(session)
                    if name=='Golden Demise':
                        self.assertEqual('battlefield' if blessed else 'graveyard',session.state.cards[own.object_id].zone)
                        self.assertEqual('graveyard',session.state.cards[other.object_id].zone)
                    else:
                        self.assertEqual(3 if blessed else 2,session.engine._numeric_stat(own.object_id,'power'))
                        self.assertEqual(1,session.engine._numeric_stat(other.object_id,'power'))
                    self.replay(session,load=True)

    def test_pending_self_replacement_uses_locked_controller_after_real_control_change(self):
        session=self.session(410030);engine=session.engine
        self.lands(engine,9)
        source=self.add(engine,'Generic City Replacement Enterer',zone='hand',ref='public-replacement-enterer')
        control=self.add(engine,'Generic Event Subject Control',seat='D',zone='hand',ref='public-replacement-control')
        self.assert_closed(session,source);self.prepare(session);engine.state.players['D'].mana_pool['W']=1
        self.checkpoint(session);self.cast(session,'A',source)
        for _ in range(16):
            if session.state.stack and session.state.stack[-1].kind=='triggered_ability':break
            self.assertTrue(session.act(session.pending_principals()[0],{'action_id':'pass'}).ok)
        else:self.fail('Actual entering source did not create its trigger')
        self.assertTrue(self.blessed(session));self.assertFalse(self.blessed(session,'D'))
        hand=len(session.state.players['A'].zones['hand'])
        self.cast(session,'D',control,[source.ref]);session=self.replay(session,load=True);self.resolve(session)
        self.assertEqual('D',session.state.cards[source.object_id].controller)
        self.assertEqual(hand+3,len(session.state.players['A'].zones['hand']))
        self.assertFalse(self.blessed(session,'D'));self.replay(session,load=True)

    def test_mandatory_earlier_life_prefix_survives_and_condition_precedes_default_draw(self):
        session=self.session(410040);engine=session.engine
        source=self.add(engine,'Generic Public Replacement Prefix',zone='hand',ref='public-replacement-prefix')
        player=session.state.players['A']
        for oid in list(player.zones['hand']):
            if oid!=source.object_id and len(player.zones['hand'])>3:
                player.zones['hand'].remove(oid);player.zones['library'].append(oid);session.state.cards[oid].zone='library'
        self.assert_closed(session,source);self.prepare(session);self.checkpoint(session)
        self.cast(session,'A',source);session=self.replay(session,load=True);self.resolve(session)
        self.assertEqual((41,3),(session.state.players['A'].life,len(session.state.players['A'].zones['hand'])))
        self.replay(session,load=True)


_SUBTYPE_DAMAGE_FIXTURE = {
    "schema_version": 1,
    "source": "pinned Oracle 0ec26cce4105ca96083453d98cfa50974b149de096aeb276f4844394bfd9a813",
    "cards": [
        {
            "oracle_id": "4c376349-1a50-4215-8a40-f702da81eb7b",
            "name": "Invasive Maneuvers", "mana_cost": "{1}{R}", "cmc": 2.0, "type_line": "Instant",
            "oracle_text": (
                "Invasive Maneuvers deals 3 damage to target creature. It deals 5 damage instead if you "
                "control a Spacecraft."
            ),
            "power": None, "toughness": None, "loyalty": None, "defense": None,
            "layout": "normal", "released_at": "2025-08-01", "faces": [],
            "colors": ["R"], "color_identity": ["R"], "keywords": [], "produced_mana": [],
            "legalities": {
                "alchemy": "legal", "brawl": "legal", "commander": "legal",
                "competitivebrawl": "legal", "duel": "legal", "future": "legal",
                "gladiator": "legal", "historic": "legal", "legacy": "legal",
                "modern": "legal", "oathbreaker": "legal", "oldschool": "not_legal",
                "pauper": "not_legal", "paupercommander": "not_legal", "penny": "not_legal",
                "pioneer": "legal", "predh": "not_legal", "premodern": "not_legal",
                "standard": "legal", "standardbrawl": "legal", "timeless": "legal",
                "tlr": "legal", "vintage": "legal",
            },
        },
        {
            "oracle_id": "c0cc881c-b63b-44dd-8157-67680c65fc3d",
            "name": "Chandra's Triumph", "mana_cost": "{1}{R}", "cmc": 2.0, "type_line": "Instant",
            "oracle_text": (
                "Chandra's Triumph deals 3 damage to target creature or planeswalker an opponent "
                "controls. Chandra's Triumph deals 5 damage instead if you control a Chandra "
                "planeswalker."
            ),
            "power": None, "toughness": None, "loyalty": None, "defense": None,
            "layout": "normal", "released_at": "2019-05-03", "faces": [],
            "colors": ["R"], "color_identity": ["R"], "keywords": [], "produced_mana": [],
            "legalities": {
                "alchemy": "not_legal", "brawl": "legal", "commander": "legal",
                "competitivebrawl": "legal", "duel": "legal", "future": "not_legal",
                "gladiator": "legal", "historic": "legal", "legacy": "legal",
                "modern": "legal", "oathbreaker": "legal", "oldschool": "not_legal",
                "pauper": "not_legal", "paupercommander": "not_legal", "penny": "legal",
                "pioneer": "legal", "predh": "not_legal", "premodern": "not_legal",
                "standard": "not_legal", "standardbrawl": "not_legal", "timeless": "legal",
                "tlr": "legal", "vintage": "legal",
            },
        },
    ],
    "rulings": [
        {
            "oracle_id": "4c376349-1a50-4215-8a40-f702da81eb7b",
            "published_at": "2025-07-25", "source": "wotc",
            "comment": (
                "Check whether you control a Spacecraft at the time Invasive Maneuvers resolves to "
                "determine how much damage it deals."
            ),
        },
        {
            "oracle_id": "c0cc881c-b63b-44dd-8157-67680c65fc3d",
            "published_at": "2019-05-03", "source": "wotc",
            "comment": (
                "Controlling more than one planeswalker of the appropriate type won’t have any more of a "
                "benefit than just controlling one."
            ),
        },
        {
            "oracle_id": "c0cc881c-b63b-44dd-8157-67680c65fc3d",
            "published_at": "2019-05-03", "source": "wotc",
            "comment": (
                "Whether you control an appropriate planeswalker is checked only as the spell resolves."
            ),
        },
    ],
}


class SubtypeDamageReplacementTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from fixture_db_support import write_fixture_card_subset

        cls.temporary = tempfile.TemporaryDirectory()
        folder = Path(cls.temporary.name)
        fixtures = ROOT / "tests/fixtures"
        shared = json.loads((fixtures / "shared-card-records.json").read_bytes())["cards"]
        support = [shared[name] for name in (
            "Mountain", "Plains", "Swamp", "Reverberate", "Flicker of Fate", "Hero's Downfall", "Ornithopter",
        )]
        spells = folder / "subtype-damage.json"
        spells.write_text(json.dumps({
            **_SUBTYPE_DAMAGE_FIXTURE, "cards": [*_SUBTYPE_DAMAGE_FIXTURE["cards"], *support],
        }), encoding="utf-8")
        targets = write_fixture_card_subset(fixtures, folder, "public-condition-self-replacement-cards.json",
            ["Generic Public Replacement Target", "Generic Public Replacement Chandra"])
        craft = write_fixture_card_subset(fixtures, folder, "mixed-permanent-target-cards.json",
                                          ["Generic Mixed Target Spacecraft"])
        path = folder / "subtype-damage.sqlite3"
        build_fixture_database([fixtures / "bound-effect-program-cards.json", spells, targets, craft], path)
        finish_bound_native_database(cls, path, deck_name="Subtype damage")

    def lands(self, game, seat, name, count):
        return [self.add(game.engine, name, seat=seat, ref=f"payment-{seat}-{i}") for i in range(count)]

    def test_whole_spells_bind_a_single_target_and_live_controller_subtype_count(self):
        for index, (name, kind, subtype) in enumerate((
            ("Invasive Maneuvers", "artifact", "spacecraft"),
            ("Chandra's Triumph", "planeswalker", "chandra"),
        )):
            with self.subTest(name=name):
                game = self.session(410100 + index)
                source = self.add(game.engine, name, zone="hand")
                card = self.db.by_oracle_id(source.oracle_id)
                self.assertEqual(_SUBTYPE_DAMAGE_FIXTURE["cards"][index]["oracle_id"], card.oracle_id)
                ir = compile_oracle_card(card, capability_registry=self.registry, capability_profile="commander_review")
                self.assertEqual("exact", ir.status, ir.material_residuals)
                self.assertFalse(ir.material_residuals)
                node, = ir.faces[0].nodes
                self.assertEqual(node.text, card.oracle_text[node.span.start:node.span.end])
                wrapper, = node.effects
                self.assertEqual(("apply_if_public_condition", 8, "$controller"),
                                 (wrapper["op"], wrapper["schema_version"], wrapper["player"]))
                self.assertEqual(node.target_schema, wrapper["target_binding"])
                self.assertEqual(1, node.target_schema["count"])
                for field, amount in (("effects", 5), ("otherwise_effects", 3)):
                    child, = wrapper[field]
                    self.assertEqual(("damage", "$source", "$target.0", amount),
                                     (child["op"], child["source"], child["target"], child["amount"]))
                condition = FixedPublicStateConditionSpec.from_dict(wrapper["condition"])
                self.assertEqual(("query_count_at_least", 1), (condition.kind.value, condition.amount))
                quantity = condition.quantity
                self.assertEqual((1, CharacteristicQuantityScope.CONTROLLER_ZONE),
                                 (quantity.schema_version, quantity.scope))
                self.assertEqual((("battlefield",), (kind,), (subtype,)),
                                 (quantity.query.zones, quantity.query.types_all, quantity.query.subtypes_all))
                self.assert_closed(game, source)
                status = card_semantic_status(card, game.engine.semantics, db=self.db,
                    capability_registry=self.registry, capability_profile="commander_review")
                self.assertEqual("fully_playable", status["status"], status["unresolved"])
                program, = (p for p in game.engine.semantics.programs_for_oracle(card.oracle_id) if p.event == "resolve")
                owner = PUBLIC_SAME_TARGET_SELF_REPLACEMENT_CAPABILITY
                self.assertIn(owner, program.capability_dependencies)
                deps = tuple(c for c in program.capability_dependencies if c != owner)
                changed = replace(program, capability_dependencies=deps,
                    capability_closure=self.registry.closure(deps, profile="commander_review").to_dict())
                bound = bind_semantic_program_runtime(changed, capability_registry=self.registry,
                                                      profile="commander_review")
                self.assertFalse(bound["strict"])
                self.assertIn("capability:undeclared_runtime_dependency:" + owner, bound["blockers"])
                for altered in (card.oracle_text.replace("5 damage", "5 damage to another target creature"),
                                card.oracle_text.replace("if you control", "if you controlled")):
                    unsupported = compile_oracle_card(replace(card, oracle_text=altered),
                        capability_registry=self.registry, capability_profile="commander_review")
                    self.assertTrue(unsupported.material_residuals, altered)

    def test_spacecraft_is_checked_at_resolution_and_the_announced_creature_must_still_exist(self):
        for index, response in enumerate((None, "Disenchant", "Flicker of Fate")):
            with self.subTest(response=response):
                game = self.session(410110 + index)
                spell = self.add(game.engine, "Invasive Maneuvers", zone="hand")
                target = self.add(game.engine, "Generic Public Replacement Target")
                ship = self.add(game.engine, "Generic Mixed Target Spacecraft", ref="own-ship")
                self.add(game.engine, "Generic Mixed Target Spacecraft", seat="B", ref="foreign-ship")
                self.add(game.engine, "Ornithopter")
                walker = self.add(game.engine, "Generic Public Replacement Chandra", seat="B")
                walker.counters["loyalty"] = 4
                lands = self.lands(game, "A", "Mountain", 2)
                if response:
                    reply = self.add(game.engine, response, seat="B", zone="hand")
                    self.lands(game, "B", "Plains", 2)
                scenario.prepare_checkpoint(self, game, spell)
                offer = self.action(game, "A", spell)
                self.assertIn(target.ref, offer["target_schema"]["legal_refs"])
                command = {"action_id": offer["id"], "targets": [target.ref], "pay": "auto"}
                for illegal in (ship.ref, walker.ref, "B"):
                    self.assertNotIn(illegal, offer["target_schema"]["legal_refs"])
                    reject_unchanged(self, game, "pilot:A", {**command, "targets": [illegal]})
                reject_unchanged(self, game, "pilot:A", {**command, "pay": "manual", "payment": {}})
                scenario.accepted_action(self, game.act, "pilot:A", command)
                self.assertEqual([True, True], [game.state.cards[land.object_id].tapped for land in lands])
                original = target.logical_object_id
                if response:
                    self.cast_for(game, "B", reply, [ship.ref if response == "Disenchant" else target.ref])
                    self.resolve_top(game)
                    if response == "Disenchant":
                        self.assertEqual("graveyard", game.state.cards[ship.object_id].zone)
                    else:
                        self.assertNotEqual(original, game.state.cards[target.object_id].logical_object_id)
                game = self.replay(game, load=True)
                self.assertIsNone(self.resolve(game))
                expected = {None: 5, "Disenchant": 3, "Flicker of Fate": 0}[response]
                self.assertEqual(expected, game.state.cards[target.object_id].marked_damage)
                self.assertEqual("graveyard", game.state.cards[spell.object_id].zone)
                self.replay(game, load=True)

    def test_copy_uses_its_own_controller_and_new_target_without_changing_the_original(self):
        game = self.session(410120)
        spell = self.add(game.engine, "Invasive Maneuvers", zone="hand")
        copy = self.add(game.engine, "Reverberate", seat="B", zone="hand")
        self.add(game.engine, "Ornithopter")
        ship = self.add(game.engine, "Generic Mixed Target Spacecraft", seat="B")
        first = self.add(game.engine, "Generic Public Replacement Target", seat="C", ref="first-target")
        second = self.add(game.engine, "Generic Public Replacement Target", seat="D", ref="second-target")
        hidden = self.add(game.engine, "Generic Bound Growth", seat="C", zone="hand", ref="private-growth")
        for seat in "AB":
            self.lands(game, seat, "Mountain", 2)
        scenario.prepare_checkpoint(self, game, spell, copy)
        self.cast_for(game, "A", spell, [first.ref])
        self.cast_for(game, "B", copy, [game.state.stack[-1].ref])
        pending = self.resolve(game)
        self.assertEqual(("semantic.choice", ["pilot:B"]), (pending.kind, game.pending_principals()))
        command = {"action_id": "choose", "targets": [second.ref]}
        reject_unchanged(self, game, "pilot:A", command)
        reject_unchanged(self, game, "pilot:B", {**command, "targets": [ship.ref]})
        game = self.replay(game, load=True)
        scenario.accepted_action(self, game.act, "pilot:B", command)
        self.assertIsNone(self.resolve(game))
        self.assertEqual([3, 5], [game.state.cards[c.object_id].marked_damage for c in (first, second)])
        for seat in "ABCD":
            packet = packet_without_decision_capability(game.packet("pilot:" + seat, full=True))
            self.assertEqual(seat == "C", hidden.ref in json.dumps(packet))
        self.replay(game, load=True)

    def test_planeswalker_control_keeps_opponent_targets_and_a_single_five_damage_alternative(self):
        for count in (0, 1, 2):
            with self.subTest(count=count):
                game = self.session(410130 + count)
                spell = self.add(game.engine, "Chandra's Triumph", zone="hand")
                own = self.add(game.engine, "Generic Public Replacement Target", ref="friendly-target")
                creature = self.add(game.engine, "Generic Public Replacement Target", seat="B", ref="enemy-target")
                opposing = self.add(game.engine, "Generic Public Replacement Chandra", seat="B", ref="foreign-walker")
                opposing.counters["loyalty"] = 4
                for i in range(count):
                    walker = self.add(game.engine, "Generic Public Replacement Chandra", ref=f"walker-{i}")
                    walker.counters["loyalty"] = 4
                if count == 1:
                    response = self.add(game.engine, "Hero's Downfall", seat="B", zone="hand")
                    self.lands(game, "B", "Swamp", 3)
                self.lands(game, "A", "Mountain", 2)
                scenario.prepare_checkpoint(self, game, spell)
                offer = self.action(game, "A", spell)
                self.assertNotIn(own.ref, offer["target_schema"]["legal_refs"])
                reject_unchanged(self, game, "pilot:A", {"action_id": offer["id"], "targets": [own.ref], "pay": "auto"})
                self.cast_for(game, "A", spell, [creature.ref if count else opposing.ref])
                if count == 1:
                    self.cast_for(game, "B", response, [walker.ref])
                    self.resolve_top(game)
                    self.assertEqual("graveyard", game.state.cards[walker.object_id].zone)
                self.assertIsNone(self.resolve(game))
                self.assertEqual(1 if not count else 4, game.state.cards[opposing.object_id].counters["loyalty"])
                self.assertEqual((0, 3, 5)[count], game.state.cards[creature.object_id].marked_damage)
                self.replay(game, load=True)


if __name__=='__main__':unittest.main()
