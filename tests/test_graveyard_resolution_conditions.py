from __future__ import annotations

import scenario_protocol_fixture as scenario
import json
from dataclasses import replace
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from common import ROOT
from quorune.oracle_ir import compile_oracle_card
from quorune.compiler.public_state_queries import fixed_public_state_condition
from quorune.resolution_conditions import resolution_condition_is_closed
from scripts.build_test_database import build_fixture_database
import test_spree_mode_costs as actions
from native_database_fixture import native_database_teardown, finish_bound_native_database


class GraveyardResolutionConditionTests(unittest.TestCase):
    register_fixture_cards_on_add = True
    session = actions.SpreeModeCostRuntimeTests.session
    add = actions.SpreeModeCostRuntimeTests.add
    prepare = actions.SpreeModeCostRuntimeTests.prepare
    checkpoint = actions.SpreeModeCostRuntimeTests.checkpoint
    replay = actions.SpreeModeCostRuntimeTests.replay
    resolve = actions.SpreeModeCostRuntimeTests.resolve
    reject = actions.SpreeModeCostRuntimeTests.reject
    assert_closed = actions.SpreeModeCostRuntimeTests.assert_closed

    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        path = Path(cls.temp.name) / 'graveyard-resolution.sqlite3'
        build_fixture_database([ROOT / 'tests/fixtures/bound-effect-program-cards.json',
            ROOT / 'tests/fixtures/graveyard-resolution-condition-cards.json'], path)
        finish_bound_native_database(cls, path, deck_name='Graveyard conditions', land_count=20)

    tearDownClass = native_database_teardown(temporary_attribute='temp')

    def test_four_originals_and_card_only_condition_keep_complete_admission(self):
        for name in ('Demoralize', 'Calculated Dismissal', 'Unholy Hunger', "Gideon's Phalanx"):
            card = self.db.lookup(name)
            ir = compile_oracle_card(card, capability_registry=self.registry, capability_profile='commander_review')
            with self.subTest(name=name):
                self.assertEqual('exact', ir.status, ir.material_residuals)
                for face in ir.faces:
                    for node in face.nodes:
                        self.assertEqual(node.text, card.oracle_text[node.span.start:node.span.end])
                session = self.session(60824000)
                self.assert_closed(session, self.add(session.engine, name, zone='hand'))
        condition = fixed_public_state_condition(
            'there are two or more instant and/or sorcery cards in your graveyard', source_name='Fixture')
        self.assertEqual(2, condition.quantity.schema_version)
        self.assertIs(condition.quantity.query.token, False)
        self.assertTrue(resolution_condition_is_closed(condition))

    def offered(self, session, card):
        return next((row for row in session.packet('pilot:A', full=True)['decision']['ctx']['legal']['actions']
            if row['id'] == 'cast:' + session.state.cards[card.object_id].ref), None)

    def test_legacy_card_queries_remain_closed_but_other_v2_quantities_stay_excluded(self):
        condition = fixed_public_state_condition('there are seven or more cards in your graveyard', source_name='Fixture')
        quantity = condition.quantity
        legacy = replace(quantity, schema_version=1, query=replace(quantity.query, token=None))
        self.assertTrue(resolution_condition_is_closed(replace(condition, quantity=legacy)))
        for changed in (replace(quantity, multiplier=2), replace(quantity, offset=1),
                replace(quantity, query=replace(quantity.query, token=None)),
                replace(quantity, query=replace(quantity.query, token=True)), replace(quantity, exclude_source=True)):
            self.assertFalse(resolution_condition_is_closed(replace(condition, quantity=changed)))
        for text in ('this creature entered this turn', 'this creature has a +1/+1 counter on it'):
            source_bound = fixed_public_state_condition(text, source_name='Fixture')
            self.assertIsNotNone(source_bound)
            self.assertFalse(resolution_condition_is_closed(source_bound))

    def test_original_unholy_hunger_reads_resolution_time_own_cards_with_private_replay(self):
        session = self.session(60824001)
        spell = self.add(session.engine, 'Unholy Hunger', zone='hand')
        response = self.add(session.engine, 'Generic Bound Growth', zone='hand', ref='spell-mastery-response')
        self.add(session.engine, 'Generic Bound Growth', zone='graveyard', ref='spell-mastery-first-card')
        target = self.add(session.engine, 'Generic Bound Body', seat='B', ref='unholy-target')
        friendly = self.add(session.engine, 'Generic Bound Body', ref='mastery-response-target')
        self.add(session.engine, 'Forest', ref='mastery-response-mana')
        private = self.add(session.engine, 'Generic Bound Growth', seat='C', zone='hand', ref='mastery-private')
        scenario.prepare_checkpoint(self, session, mana={'C':3, 'B':2})
        offer = self.offered(session, spell)
        self.assertIsNotNone(offer, 'The previously supported conditional original must remain castable')
        self.assert_closed(session, spell)
        self.reject(session, offer['id'], 'B', targets=[target.ref], pay='auto')
        self.reject(session, offer['id'], targets=[target.ref], pay='manual', payment={'C':3, 'B':1})
        accepted = session.act('pilot:A', {'action_id':offer['id'], 'targets':[target.ref], 'pay':'auto'})
        self.assertTrue(accepted.ok, accepted.summary)
        session = self.replay(session, load=True)
        self.assertEqual(1, len(session.state.players['A'].zones['graveyard']))
        response_offer = self.offered(session, response)
        self.assertIsNotNone(response_offer)
        accepted = session.act('pilot:A', {'action_id':response_offer['id'], 'targets':[friendly.ref], 'pay':'auto'})
        self.assertTrue(accepted.ok, accepted.summary)
        session = self.replay(session, load=True)
        self.resolve(session)
        self.assertEqual(42, session.state.players['A'].life)
        self.assertEqual('graveyard', session.state.cards[target.object_id].zone)
        self.assertEqual('graveyard', session.state.cards[spell.object_id].zone)
        self.assertEqual('graveyard', session.state.cards[response.object_id].zone)
        self.assertEqual('battlefield', session.state.cards[friendly.object_id].zone)
        for viewer in 'ABD':
            self.assertNotIn(private.ref, json.dumps(session.packet('pilot:' + viewer, full=True)))
        self.replay(session, load=True)

    def test_card_only_consumer_omission_is_killed_by_native_original(self):
        with patch('quorune.resolution_conditions._card_only_graveyard_count', return_value=False):
            with self.assertRaises(AssertionError):
                type(self)('test_original_unholy_hunger_reads_resolution_time_own_cards_with_private_replay').test_original_unholy_hunger_reads_resolution_time_own_cards_with_private_replay()

    def test_original_unholy_hunger_excludes_opponent_cards_and_resolving_spell(self):
        session = self.session(60824002)
        spell = self.add(session.engine, 'Unholy Hunger', zone='hand')
        self.add(session.engine, 'Generic Bound Growth', zone='graveyard', ref='one-own-mastery-card')
        for index in range(2):
            self.add(session.engine, 'Generic Bound Growth', seat='B', zone='graveyard', ref='foreign-mastery-' + str(index))
        target = self.add(session.engine, 'Generic Bound Body', seat='C', ref='false-mastery-target')
        scenario.prepare_checkpoint(self, session, mana={'C':3, 'B':2})
        self.assert_closed(session, spell)
        accepted = session.act('pilot:A', {'action_id':'cast:' + spell.ref, 'targets':[target.ref], 'pay':'auto'})
        self.assertTrue(accepted.ok, accepted.summary)
        self.resolve(session)
        self.assertEqual('graveyard', session.state.cards[target.object_id].zone)
        self.assertEqual(40, session.state.players['A'].life)
        self.assertEqual(2, len(session.state.players['A'].zones['graveyard']))
        self.replay(session, load=True)


class SwirlingSandstormResolutionTests(unittest.TestCase):
    register_fixture_cards_on_add = True
    session = actions.SpreeModeCostRuntimeTests.session
    add = actions.SpreeModeCostRuntimeTests.add
    prepare = actions.SpreeModeCostRuntimeTests.prepare
    checkpoint = actions.SpreeModeCostRuntimeTests.checkpoint
    replay = actions.SpreeModeCostRuntimeTests.replay
    resolve = actions.SpreeModeCostRuntimeTests.resolve
    assert_closed = actions.SpreeModeCostRuntimeTests.assert_closed

    SWIRLING_SANDSTORM = {
        "oracle_id": "dc5cb229-82c9-4a87-9a10-490350cbdfc0",
        "name": "Swirling Sandstorm",
        "mana_cost": "{3}{R}",
        "cmc": 4.0,
        "type_line": "Sorcery",
        "oracle_text": (
            "Threshold \u2014 Swirling Sandstorm deals 5 damage to each creature without flying "
            "if there are seven or more cards in your graveyard."
        ),
        "power": None,
        "toughness": None,
        "loyalty": None,
        "defense": None,
        "colors": ["R"],
        "color_identity": ["R"],
        "keywords": ["Threshold"],
        "produced_mana": [],
        "layout": "normal",
        "released_at": "2002-05-27",
        "faces": [],
    }

    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        folder = Path(cls.temp.name)
        base = json.loads((ROOT / "tests/fixtures/bound-effect-program-cards.json").read_bytes())
        keep = [row for row in base["cards"] if row["name"] in {
            "Generic Bound Commander", "Generic Bound Plains", "Generic Bound Growth",
        }]
        legalities = keep[0]["legalities"]

        def creature(index, name, keywords):
            return {
                **keep[0],
                "oracle_id": f"00000000-0000-4000-8000-{928100 + index:012d}",
                "name": name,
                "mana_cost": "{2}{G}",
                "cmc": 3.0,
                "type_line": "Creature — Beast",
                "oracle_text": "\n".join(keywords),
                "power": "2",
                "toughness": "6",
                "colors": ["G"],
                "color_identity": ["G"],
                "keywords": list(keywords),
                "faces": [],
            }

        cards = [
            *keep,
            {**cls.SWIRLING_SANDSTORM, "legalities": legalities},
            creature(1, "Test Ground Six", []),
            creature(2, "Test Flyer Six", ["Flying"]),
        ]
        fixture = folder / "swirling-sandstorm.json"
        fixture.write_text(json.dumps({**base, "cards": cards, "rulings": []}), encoding="utf-8")
        path = folder / "swirling-sandstorm.sqlite3"
        build_fixture_database([fixture], path)
        finish_bound_native_database(cls, path, deck_name="Swirling Sandstorm", land_count=20)

    tearDownClass = native_database_teardown(temporary_attribute="temp")

    def test_swirling_sandstorm_compiles_with_threshold_guarded_fixed_set_damage(self):
        from quorune.resolution_conditions import RESOLUTION_CONDITION_OPERATION

        card = self.db.lookup("Swirling Sandstorm")
        ir = compile_oracle_card(card, capability_registry=self.registry, capability_profile="commander_review")
        self.assertEqual("exact", ir.status, ir.material_residuals)
        node, = ir.faces[0].nodes
        self.assertEqual("fixed-resolution-public-condition-v1", node.template_id)
        wrapper, = node.effects
        self.assertEqual(RESOLUTION_CONDITION_OPERATION, wrapper["op"])
        damage, = wrapper["effects"]
        self.assertEqual("damage_fixed_set", damage["op"])
        self.assertEqual("$source", damage["source"])
        self.assertEqual(5, damage["amount"])

    def test_swirling_sandstorm_runtime_threshold_and_flying_controls_and_replay(self):
        from quorune.record import authoritative_state_hash

        for graveyard_count, expected_ground_damage in ((6, 0), (7, 5)):
            with self.subTest(graveyard_count=graveyard_count):
                session = self.session(928100 + graveyard_count)
                spell = self.add(session.engine, "Swirling Sandstorm", zone="hand")
                ground = self.add(session.engine, "Test Ground Six", seat="B", ref="ground-target")
                flyer = self.add(session.engine, "Test Flyer Six", seat="B", ref="flyer-target")
                for i in range(graveyard_count):
                    self.add(session.engine, "Generic Bound Growth", zone="graveyard", ref=f"gy-{i}")
                scenario.prepare_checkpoint(self, session, mana={"C": 3, "R": 1})
                self.assert_closed(session, spell)
                accepted = session.act("pilot:A", {"action_id": "cast:" + spell.ref, "pay": "auto"})
                self.assertTrue(accepted.ok, accepted.summary)
                self.resolve(session)
                self.assertEqual(expected_ground_damage, session.state.cards[ground.object_id].marked_damage)
                self.assertEqual(0, session.state.cards[flyer.object_id].marked_damage)
                before = authoritative_state_hash(session.state)
                session = self.replay(session, load=True)
                self.assertEqual(before, authoritative_state_hash(session.state))


class CalmingVerseResolutionTests(unittest.TestCase):
    register_fixture_cards_on_add = True
    session = actions.SpreeModeCostRuntimeTests.session
    add = actions.SpreeModeCostRuntimeTests.add
    prepare = actions.SpreeModeCostRuntimeTests.prepare
    checkpoint = actions.SpreeModeCostRuntimeTests.checkpoint
    replay = actions.SpreeModeCostRuntimeTests.replay
    resolve = actions.SpreeModeCostRuntimeTests.resolve
    assert_closed = actions.SpreeModeCostRuntimeTests.assert_closed

    CALMING_VERSE = {
        "oracle_id": "c70ae479-0bd1-481c-885f-16bfa096cf58",
        "name": "Calming Verse",
        "mana_cost": "{3}{G}",
        "cmc": 4.0,
        "type_line": "Sorcery",
        "oracle_text": (
            "Destroy all enchantments you don't control. "
            "Then if you control an untapped land, destroy all enchantments you control."
        ),
        "power": None,
        "toughness": None,
        "loyalty": None,
        "defense": None,
        "colors": ["G"],
        "color_identity": ["G"],
        "keywords": [],
        "produced_mana": [],
        "layout": "normal",
        "released_at": "2000-06-05",
        "faces": [],
    }

    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        folder = Path(cls.temp.name)
        base = json.loads((ROOT / "tests/fixtures/bound-effect-program-cards.json").read_bytes())
        keep = [row for row in base["cards"] if row["name"] in {
            "Generic Bound Commander", "Generic Bound Plains",
        }]
        legalities = keep[0]["legalities"]

        def enchantment(index, name):
            return {
                **keep[0],
                "oracle_id": f"00000000-0000-4000-8000-{929100 + index:012d}",
                "name": name,
                "mana_cost": "{W}",
                "cmc": 1.0,
                "type_line": "Enchantment",
                "oracle_text": "",
                "power": None,
                "toughness": None,
                "colors": ["W"],
                "color_identity": ["W"],
                "keywords": [],
                "faces": [],
            }

        cards = [
            *keep,
            {**cls.CALMING_VERSE, "legalities": {**legalities, "penny": "not_legal", "tlr": "not_legal"}},
            enchantment(1, "Test Own Enchantment"),
            enchantment(2, "Test Opp Enchantment"),
        ]
        fixture = folder / "calming-verse.json"
        fixture.write_text(json.dumps({**base, "cards": cards, "rulings": []}), encoding="utf-8")
        path = folder / "calming-verse.sqlite3"
        build_fixture_database([fixture], path)
        finish_bound_native_database(cls, path, deck_name="Calming Verse", land_count=20)

    tearDownClass = native_database_teardown(temporary_attribute="temp")

    def test_calming_verse_compiles_with_prefix_and_untapped_land_condition(self):
        from quorune.resolution_conditions import RESOLUTION_CONDITION_OPERATION

        card = self.db.lookup("Calming Verse")
        ir = compile_oracle_card(card, capability_registry=self.registry, capability_profile="commander_review")
        self.assertEqual("exact", ir.status, ir.material_residuals)
        node, = ir.faces[0].nodes
        self.assertEqual("fixed-resolution-public-condition-v1", node.template_id)
        prefix, wrapper = node.effects
        self.assertEqual("destroy_all", prefix["op"])
        self.assertEqual(RESOLUTION_CONDITION_OPERATION, wrapper["op"])
        child, = wrapper["effects"]
        self.assertEqual("destroy_all", child["op"])
        self.assertEqual(False, wrapper["condition"]["quantity"]["query"]["state_predicate"]["tapped"])

    def test_calming_verse_runtime_tapped_vs_untapped_land_and_replay(self):
        from quorune.record import authoritative_state_hash

        for land_tapped, expected_own_zone in ((True, "battlefield"), (False, "graveyard")):
            with self.subTest(land_tapped=land_tapped):
                session = self.session(929100 + int(land_tapped))
                spell = self.add(session.engine, "Calming Verse", zone="hand")
                own_ench = self.add(session.engine, "Test Own Enchantment", seat="A", ref="own-ench")
                opp_ench = self.add(session.engine, "Test Opp Enchantment", seat="B", ref="opp-ench")
                land = self.add(session.engine, "Generic Bound Plains", seat="A", ref="cond-land")
                land.tapped = land_tapped
                scenario.prepare_checkpoint(self, session, mana={"C": 3, "G": 1})
                self.assert_closed(session, spell)
                accepted = session.act("pilot:A", {"action_id": "cast:" + spell.ref, "pay": "auto"})
                self.assertTrue(accepted.ok, accepted.summary)
                self.resolve(session)
                self.assertEqual("graveyard", session.state.cards[opp_ench.object_id].zone)
                self.assertEqual(expected_own_zone, session.state.cards[own_ench.object_id].zone)
                before = authoritative_state_hash(session.state)
                session = self.replay(session, load=True)
                self.assertEqual(before, authoritative_state_hash(session.state))


class ArrowStormResolutionTests(unittest.TestCase):
    register_fixture_cards_on_add = True
    session = actions.SpreeModeCostRuntimeTests.session
    add = actions.SpreeModeCostRuntimeTests.add
    prepare = actions.SpreeModeCostRuntimeTests.prepare
    checkpoint = actions.SpreeModeCostRuntimeTests.checkpoint
    replay = actions.SpreeModeCostRuntimeTests.replay
    resolve = actions.SpreeModeCostRuntimeTests.resolve
    assert_closed = actions.SpreeModeCostRuntimeTests.assert_closed

    ARROW_STORM = {
        "oracle_id": "a0ce2f5a-9c0b-4801-9105-72f84d8a4a1f",
        "name": "Arrow Storm",
        "mana_cost": "{3}{R}{R}",
        "cmc": 5.0,
        "type_line": "Sorcery",
        "oracle_text": (
            "Arrow Storm deals 4 damage to any target.\n"
            "Raid \u2014 If you attacked this turn, instead Arrow Storm deals 5 damage "
            "to that permanent or player and the damage can't be prevented."
        ),
        "power": None,
        "toughness": None,
        "loyalty": None,
        "defense": None,
        "colors": ["R"],
        "color_identity": ["R"],
        "keywords": ["Raid"],
        "produced_mana": [],
        "layout": "normal",
        "released_at": "2019-11-07",
        "faces": [],
    }

    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        folder = Path(cls.temp.name)
        base = json.loads((ROOT / "tests/fixtures/bound-effect-program-cards.json").read_bytes())
        keep = [row for row in base["cards"] if row["name"] in {
            "Generic Bound Commander", "Generic Bound Plains",
        }]
        legalities = keep[0]["legalities"]
        cards = [
            *keep,
            {**cls.ARROW_STORM, "legalities": legalities},
        ]
        fixture = folder / "arrow-storm.json"
        fixture.write_text(json.dumps({**base, "cards": cards, "rulings": []}), encoding="utf-8")
        path = folder / "arrow-storm.sqlite3"
        build_fixture_database([fixture], path)
        finish_bound_native_database(cls, path, deck_name="Arrow Storm", land_count=20)

    tearDownClass = native_database_teardown(temporary_attribute="temp")

    def test_arrow_storm_compiles_with_raid_unpreventable_replacement(self):
        from quorune.resolution_conditions import RESOLUTION_CONDITION_OPERATION

        card = self.db.lookup("Arrow Storm")
        ir = compile_oracle_card(card, capability_registry=self.registry, capability_profile="commander_review")
        self.assertEqual("exact", ir.status, ir.material_residuals)
        node, = ir.faces[0].nodes
        self.assertEqual("public-same-target-self-replacement-v1", node.template_id)
        wrapper, = node.effects
        self.assertEqual(RESOLUTION_CONDITION_OPERATION, wrapper["op"])
        self.assertEqual(8, wrapper["schema_version"])
        self.assertEqual(5, wrapper["effects"][0]["amount"])
        self.assertIs(True, wrapper["effects"][0]["unpreventable"])
        self.assertEqual(4, wrapper["otherwise_effects"][0]["amount"])
        self.assertNotIn("unpreventable", wrapper["otherwise_effects"][0])

    def test_arrow_storm_runtime_raid_false_vs_true_and_replay(self):
        from quorune.record import authoritative_state_hash

        for attacked, expected_damage in ((False, 4), (True, 5)):
            with self.subTest(attacked=attacked):
                session = self.session(932100 + int(attacked))
                spell = self.add(session.engine, "Arrow Storm", zone="hand")
                if attacked:
                    session.engine._record_turn_history(
                        "creature_attacked",
                        actor="A",
                        object_incarnation="fixture:attacker",
                        target="B",
                        target_kind="player",
                    )
                life_before = session.state.players["B"].life
                scenario.prepare_checkpoint(self, session, mana={"C": 3, "R": 2})
                self.assert_closed(session, spell)
                accepted = session.act("pilot:A", {
                    "action_id": "cast:" + spell.ref,
                    "targets": ["B"],
                    "pay": "auto",
                })
                self.assertTrue(accepted.ok, accepted.summary)
                self.resolve(session)
                self.assertEqual(life_before - expected_damage, session.state.players["B"].life)
                before = authoritative_state_hash(session.state)
                session = self.replay(session, load=True)
                self.assertEqual(before, authoritative_state_hash(session.state))
