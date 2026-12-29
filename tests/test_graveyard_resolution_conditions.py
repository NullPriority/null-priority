from __future__ import annotations

import scenario_protocol_fixture as scenario
import json
from dataclasses import replace
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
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


_THRESHOLD_LEGALITIES = {
    "alchemy": "not_legal", "brawl": "not_legal", "commander": "legal", "competitivebrawl": "not_legal",
    "duel": "legal", "future": "not_legal", "gladiator": "not_legal", "historic": "not_legal", "legacy": "legal",
    "modern": "not_legal", "oathbreaker": "legal", "oldschool": "not_legal", "pauper": "not_legal",
    "paupercommander": "not_legal", "penny": "not_legal", "pioneer": "not_legal", "predh": "legal",
    "premodern": "legal", "standard": "not_legal", "standardbrawl": "not_legal", "timeless": "not_legal",
    "tlr": "not_legal", "vintage": "legal",
}


def _build_threshold_damage_database(cls, spell, targets, *, support=(), rulings=()):
    cls.temp = tempfile.TemporaryDirectory()
    folder = Path(cls.temp.name)
    fixtures = ROOT / "tests" / "fixtures"
    shared = json.loads((fixtures / "shared-card-records.json").read_bytes())["cards"]
    bound = json.loads((fixtures / "bound-effect-program-cards.json").read_bytes())
    base = [row for row in bound["cards"] if row["name"] in {
        "Generic Bound Commander", "Generic Bound Plains", "Generic Bound Growth",
    }]
    body = next(row for row in bound["cards"] if row["name"] == "Generic Bound Body")
    bodies = [
        {
            **body, "oracle_id": f"00000000-0000-4000-8000-{index:012d}", "name": name, "mana_cost": "{2}{G}",
            "cmc": 3.0, "type_line": "Creature — Beast", "oracle_text": "\n".join(keywords),
            "power": "2", "toughness": "6", "colors": ["G"], "color_identity": ["G"],
            "keywords": keywords, "faces": [],
        }
        for index, name, keywords in targets
    ]
    fixture = folder / "threshold-damage.json"
    fixture.write_text(json.dumps({
        "schema_version": 1,
        "source": "pinned Oracle 0ec26cce4105ca96083453d98cfa50974b149de096aeb276f4844394bfd9a813",
        "cards": [*base, spell, *bodies, shared["Mountain"], *(shared[name] for name in support)],
        "rulings": list(rulings),
    }), encoding="utf-8")
    path = folder / "threshold-damage.sqlite3"
    build_fixture_database([fixture], path)
    finish_bound_native_database(cls, path, deck_name=spell["name"], land_count=20)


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
        "legalities": {**_THRESHOLD_LEGALITIES, "pauper": "legal", "paupercommander": "legal"},
        "faces": [],
    }

    @classmethod
    def setUpClass(cls):
        _build_threshold_damage_database(
            cls, cls.SWIRLING_SANDSTORM,
            [(928101, "Test Ground Six", []), (928102, "Test Flyer Six", ["Flying"])],
            rulings=[{
                "oracle_id": cls.SWIRLING_SANDSTORM["oracle_id"], "published_at": "2004-10-04", "source": "wotc",
                "comment": "This card does nothing if you don’t have seven cards in your graveyard when it resolves.",
            }],
        )

    tearDownClass = native_database_teardown(temporary_attribute="temp")

    def test_swirling_sandstorm_compiles_with_threshold_guarded_fixed_set_damage(self):
        from quorune.resolution_conditions import RESOLUTION_CONDITION_OPERATION

        card = self.db.lookup("Swirling Sandstorm")
        ir = compile_oracle_card(card, capability_registry=self.registry, capability_profile="commander_review")
        self.assertEqual("exact", ir.status, ir.material_residuals)
        self.assertEqual((), ir.material_residuals)
        ruling, = self.db.rulings(card)
        self.assertIn("when it resolves", ruling.comment)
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
                for i in range(4):
                    self.add(session.engine, "Mountain", ref=f"sandstorm-land-{i}")
                scenario.prepare_checkpoint(self, session)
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


class WitheringCurseResolutionTests(unittest.TestCase):
    register_fixture_cards_on_add = True
    session = actions.SpreeModeCostRuntimeTests.session
    add = actions.SpreeModeCostRuntimeTests.add
    prepare = actions.SpreeModeCostRuntimeTests.prepare
    checkpoint = actions.SpreeModeCostRuntimeTests.checkpoint
    replay = actions.SpreeModeCostRuntimeTests.replay
    resolve = actions.SpreeModeCostRuntimeTests.resolve
    assert_closed = actions.SpreeModeCostRuntimeTests.assert_closed

    WITHERING_CURSE = {
        "oracle_id": "fddd1c39-bdf8-4aee-897c-666498cc4dd3",
        "name": "Withering Curse",
        "mana_cost": "{1}{B}{B}",
        "cmc": 3.0,
        "type_line": "Sorcery",
        "oracle_text": (
            "All creatures get -2/-2 until end of turn.\n"
            "Infusion \u2014 If you gained life this turn, destroy all creatures instead."
        ),
        "power": None,
        "toughness": None,
        "loyalty": None,
        "defense": None,
        "colors": ["B"],
        "color_identity": ["B"],
        "keywords": ["Infusion"],
        "produced_mana": [],
        "layout": "normal",
        "released_at": "2026-04-24",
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
        big_creature = {
            **keep[0],
            "oracle_id": "00000000-0000-4000-8000-000000933101",
            "name": "Test Big Five",
            "mana_cost": "{3}{G}",
            "cmc": 4.0,
            "type_line": "Creature — Beast",
            "oracle_text": "",
            "power": "5",
            "toughness": "5",
            "colors": ["G"],
            "color_identity": ["G"],
            "keywords": [],
            "faces": [],
        }
        cards = [
            *keep,
            {**cls.WITHERING_CURSE, "legalities": legalities},
            big_creature,
        ]
        fixture = folder / "withering-curse.json"
        fixture.write_text(json.dumps({**base, "cards": cards, "rulings": []}), encoding="utf-8")
        path = folder / "withering-curse.sqlite3"
        build_fixture_database([fixture], path)
        finish_bound_native_database(cls, path, deck_name="Withering Curse", land_count=20)

    tearDownClass = native_database_teardown(temporary_attribute="temp")

    def test_withering_curse_compiles_with_infusion_destroy_all_replacement(self):
        from quorune.resolution_conditions import RESOLUTION_CONDITION_OPERATION

        card = self.db.lookup("Withering Curse")
        ir = compile_oracle_card(card, capability_registry=self.registry, capability_profile="commander_review")
        self.assertEqual("exact", ir.status, ir.material_residuals)
        node, = ir.faces[0].nodes
        self.assertEqual("public-source-self-replacement-v1", node.template_id)
        wrapper, = node.effects
        self.assertEqual(RESOLUTION_CONDITION_OPERATION, wrapper["op"])
        self.assertEqual(9, wrapper["schema_version"])
        self.assertEqual("destroy_all", wrapper["effects"][0]["op"])
        self.assertEqual("modify_all_matching_permanents_until_end_of_turn", wrapper["otherwise_effects"][0]["op"])

    def test_withering_curse_runtime_infusion_false_vs_true_and_replay(self):
        from quorune.record import authoritative_state_hash

        for gained_life, expected_zone, expected_pt in (
            (False, "battlefield", (3, 3)),
            (True, "graveyard", None),
        ):
            with self.subTest(gained_life=gained_life):
                session = self.session(933100 + int(gained_life))
                spell = self.add(session.engine, "Withering Curse", zone="hand")
                big = self.add(session.engine, "Test Big Five", seat="B", ref="big-five")
                if gained_life:
                    session.engine._record_turn_history(
                        "player_gained_life", target="A", target_kind="player", amount=2,
                    )
                scenario.prepare_checkpoint(self, session, mana={"C": 1, "B": 2})
                self.assert_closed(session, spell)
                accepted = session.act("pilot:A", {"action_id": "cast:" + spell.ref, "pay": "auto"})
                self.assertTrue(accepted.ok, accepted.summary)
                self.resolve(session)
                self.assertEqual(expected_zone, session.state.cards[big.object_id].zone)
                if expected_pt is not None:
                    self.assertEqual(expected_pt, (
                        session.engine._numeric_stat(big.object_id, "power"),
                        session.engine._numeric_stat(big.object_id, "toughness"),
                    ))
                before = authoritative_state_hash(session.state)
                session = self.replay(session, load=True)
                self.assertEqual(before, authoritative_state_hash(session.state))


_VOID_LEGALITIES = {
    "alchemy": "legal", "brawl": "legal", "commander": "legal", "competitivebrawl": "legal",
    "duel": "legal", "future": "legal", "gladiator": "legal", "historic": "legal", "legacy": "legal",
    "modern": "legal", "oathbreaker": "legal", "oldschool": "not_legal", "penny": "not_legal",
    "pioneer": "legal", "predh": "not_legal", "premodern": "not_legal", "standard": "legal",
    "standardbrawl": "legal", "timeless": "legal", "tlr": "legal", "vintage": "legal",
}


class _VoidResolutionFixture:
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
        from fixture_db_support import write_fixture_card_subset

        cls.temp = tempfile.TemporaryDirectory()
        folder = Path(cls.temp.name)
        fixtures = ROOT / "tests/fixtures"
        fixture = folder / "void.json"
        fixture.write_text(json.dumps({
            "schema_version": 1,
            "source": "pinned Oracle 0ec26cce4105ca96083453d98cfa50974b149de096aeb276f4844394bfd9a813",
            "cards": [cls.CARD],
            "rulings": [],
        }), encoding="utf-8")
        path = folder / "void.sqlite3"
        build_fixture_database([
            fixture,
            write_fixture_card_subset(fixtures, folder, "bound-effect-program-cards.json",
                                      {"Generic Bound Commander", "Generic Bound Plains", "Generic Bound Body"}),
            write_fixture_card_subset(fixtures, folder, "public-history-query-cards.json", {"Swamp"}),
        ], path)
        finish_bound_native_database(cls, path, deck_name=cls.CARD["name"], land_count=20)

    tearDownClass = native_database_teardown(temporary_attribute="temp")

    def compiled_void_node(self):
        card = self.db.lookup(self.CARD["name"])
        ir = compile_oracle_card(card, capability_registry=self.registry, capability_profile="commander_review")
        self.assertEqual("exact", ir.status, ir.material_residuals)
        self.assertFalse(ir.material_residuals)
        node, = ir.faces[0].nodes
        self.assertEqual(card.oracle_text, node.text)
        self.assertEqual((0, len(card.oracle_text)), (node.span.start, node.span.end))
        unsupported = replace(card, oracle_text=card.oracle_text.replace("a nonland permanent", "a permanent"))
        rejected = compile_oracle_card(unsupported, capability_registry=self.registry, capability_profile="commander_review")
        self.assertNotEqual("exact", rejected.status)
        self.assertTrue(rejected.material_residuals)
        return node

    def cast_void_spell(self, session, history, land_count):
        spell = self.add(session.engine, self.CARD["name"], zone="hand")
        for index in range(land_count):
            self.add(session.engine, "Swamp", ref=f"void-mana-{index}")
        if history == "warp":
            session.engine._record_turn_history("spell_warped", actor="A", object_incarnation="fixture:warped")
        elif history in {"land", "nonland"}:
            permanent = "Generic Bound Plains" if history == "land" else "Generic Bound Body"
            other = self.add(session.engine, permanent, seat="C", ref="void-departure")
            session.engine.move_card(other.object_id, "hand", reason="Return permanent", semantic_events=True)
        scenario.prepare_checkpoint(self, session, spell)
        action = "cast:" + spell.ref
        self.reject(session, action, "B", pay="auto")
        scenario.accepted_action(self, session.act, "pilot:A", {"action_id": action, "pay": "auto"})

    def assert_private_draws_and_replay(self, session, hand, expected):
        from quorune.record import authoritative_state_hash

        actual = session.state.players["A"].zones["hand"]
        self.assertEqual(len(hand) + expected, len(actual))
        drawn = set(actual) - hand
        self.assertEqual(expected, len(drawn))
        before = authoritative_state_hash(session.state)
        resumed = self.replay(session, load=True)
        self.assertEqual(before, authoritative_state_hash(resumed.state))
        for viewer in ("pilot:B", "pilot:C", "pilot:D", "spectator"):
            packet = json.dumps(resumed.packet(viewer, full=True))
            for card_id in drawn:
                self.assertNotIn(resumed.state.cards[card_id].ref, packet)


class DecodeTransmissionsResolutionTests(_VoidResolutionFixture, unittest.TestCase):
    CARD = {
        "oracle_id": "42510758-6167-420b-bb70-65f914b7a259",
        "name": "Decode Transmissions",
        "mana_cost": "{2}{B}",
        "cmc": 3.0,
        "type_line": "Sorcery",
        "oracle_text": (
            "You draw two cards and lose 2 life.\n"
            "Void \u2014 If a nonland permanent left the battlefield this turn or a spell "
            "was warped this turn, instead you draw two cards and each opponent loses 2 life."
        ),
        "power": None,
        "toughness": None,
        "loyalty": None,
        "defense": None,
        "colors": ["B"],
        "color_identity": ["B"],
        "keywords": ["Void"],
        "produced_mana": [],
        "layout": "normal",
        "released_at": "2025-08-01",
        "faces": [],
        "legalities": {**_VOID_LEGALITIES, "pauper": "legal", "paupercommander": "legal"},
    }

    def test_decode_transmissions_compiles_with_void_replacement(self):
        from quorune.resolution_conditions import RESOLUTION_CONDITION_OPERATION

        node = self.compiled_void_node()
        self.assertEqual("fixed-public-self-replacement-v1", node.template_id)
        wrapper, = node.effects
        self.assertEqual(RESOLUTION_CONDITION_OPERATION, wrapper["op"])
        self.assertEqual(3, wrapper["schema_version"])
        self.assertEqual(["draw", "lose_life_each_opponent"], [e["op"] for e in wrapper["effects"]])
        self.assertEqual(["draw", "lose_life"], [e["op"] for e in wrapper["otherwise_effects"]])

    def test_decode_transmissions_runtime_void_false_vs_true_and_replay(self):
        cases = (("none", -2, 0), ("warp", 0, -2), ("land", -2, 0), ("nonland", 0, -2))
        for index, (history, own_delta, opponent_delta) in enumerate(cases):
            with self.subTest(history=history):
                session = self.session(933200 + index)
                hand = set(session.state.players["A"].zones["hand"])
                life = {seat: player.life for seat, player in session.state.players.items()}
                self.cast_void_spell(session, history, 3)
                self.assertIsNone(self.resolve(session))
                self.assertEqual(life["A"] + own_delta, session.state.players["A"].life)
                for opponent in "BCD":
                    self.assertEqual(life[opponent] + opponent_delta, session.state.players[opponent].life)
                self.assert_private_draws_and_replay(session, hand, 2)


class HymnOfTheFallerResolutionTests(_VoidResolutionFixture, unittest.TestCase):
    CARD = {
        "oracle_id": "ab1379b7-0016-4d2a-a83b-952666e43b89",
        "name": "Hymn of the Faller",
        "mana_cost": "{1}{B}",
        "cmc": 2.0,
        "type_line": "Sorcery",
        "oracle_text": (
            "Surveil 1, then you draw a card and lose 1 life. "
            "(To surveil 1, look at the top card of your library. You may put it into your graveyard.)\n"
            "Void \u2014 If a nonland permanent left the battlefield this turn or a spell was warped "
            "this turn, draw another card."
        ),
        "power": None,
        "toughness": None,
        "loyalty": None,
        "defense": None,
        "colors": ["B"],
        "color_identity": ["B"],
        "keywords": ["Surveil", "Void"],
        "produced_mana": [],
        "layout": "normal",
        "released_at": "2025-08-01",
        "faces": [],
        "legalities": {**_VOID_LEGALITIES, "pauper": "not_legal", "paupercommander": "not_legal"},
    }

    def test_hymn_of_the_faller_compiles_with_void_draw_condition(self):
        from quorune.resolution_conditions import RESOLUTION_CONDITION_OPERATION

        node = self.compiled_void_node()
        self.assertEqual("fixed-resolution-public-condition-v1", node.template_id)
        self.assertEqual("surveil", node.effects[0]["op"])
        wrapper = node.effects[-1]
        self.assertEqual(RESOLUTION_CONDITION_OPERATION, wrapper["op"])
        self.assertEqual(["draw"], [e["op"] for e in wrapper["effects"]])
        self.assertFalse(wrapper.get("otherwise_effects"))

    def test_hymn_of_the_faller_runtime_void_false_vs_true_and_replay(self):
        cases = (("none", 1), ("warp", 2), ("land", 1), ("nonland", 2))
        for index, (history, expected_draws) in enumerate(cases):
            with self.subTest(history=history):
                session = self.session(934100 + index)
                hand = set(session.state.players["A"].zones["hand"])
                life_before = session.state.players["A"].life
                top = session.state.players["A"].zones["library"][-1]
                self.cast_void_spell(session, history, 2)
                pending = self.resolve(session)
                self.assertIsNotNone(pending)
                self.assertEqual("semantic.choice", pending.kind)
                self.assertEqual(hand, set(session.state.players["A"].zones["hand"]))
                self.assertEqual(life_before, session.state.players["A"].life)
                top_ref, = pending.payload_by_actor["A"]["legal_actions"][0]["choice_schema"]["legal_refs"]
                self.assertEqual(session.state.cards[top].ref, top_ref)
                self.assertNotIn(top_ref, json.dumps(session.packet("pilot:B", full=True)))
                to_graveyard = history == "nonland"
                cards = {"top": [], "graveyard": [top_ref]} if to_graveyard else {"top": [top_ref], "graveyard": []}
                self.reject(session, "choose", "B", cards=cards)
                scenario.accepted_action(self, session.act, "pilot:A", {"action_id": "choose", "cards": cards})
                self.assertIsNone(self.resolve(session))
                self.assertEqual("graveyard" if to_graveyard else "hand", session.state.cards[top].zone)
                self.assertEqual(life_before - 1, session.state.players["A"].life)
                self.assert_private_draws_and_replay(session, hand, expected_draws)


class ShowerOfCoalsResolutionTests(unittest.TestCase):
    register_fixture_cards_on_add = True
    session = actions.SpreeModeCostRuntimeTests.session
    add = actions.SpreeModeCostRuntimeTests.add
    prepare = actions.SpreeModeCostRuntimeTests.prepare
    checkpoint = actions.SpreeModeCostRuntimeTests.checkpoint
    replay = actions.SpreeModeCostRuntimeTests.replay
    resolve = actions.SpreeModeCostRuntimeTests.resolve
    reject = actions.SpreeModeCostRuntimeTests.reject
    assert_closed = actions.SpreeModeCostRuntimeTests.assert_closed
    offered = GraveyardResolutionConditionTests.offered
    cast = InheritedNativeFixture.cast
    resolve_top = InheritedNativeFixture.resolve_top

    SHOWER_OF_COALS = {
        "oracle_id": "08261613-1af3-4bd7-9a4d-a366fd508d5f",
        "name": "Shower of Coals",
        "mana_cost": "{3}{R}{R}",
        "cmc": 5.0,
        "type_line": "Sorcery",
        "oracle_text": (
            "Shower of Coals deals 2 damage to each of up to three targets.\n"
            "Threshold \u2014 Shower of Coals deals 4 damage to each of those permanents "
            "and/or players instead if there are seven or more cards in your graveyard."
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
        "released_at": "2001-10-01",
        "legalities": _THRESHOLD_LEGALITIES,
        "faces": [],
    }

    @classmethod
    def setUpClass(cls):
        _build_threshold_damage_database(
            cls, cls.SHOWER_OF_COALS,
            [(931101, "Test Coals Target A", []), (931102, "Test Coals Target B", [])],
            support=("Shock", "Cremate", "Swamp", "Cloudshift", "Plains"),
        )

    tearDownClass = native_database_teardown(temporary_attribute="temp")

    def test_shower_of_coals_compiles_with_threshold_multi_target_replacement(self):
        from quorune.fixed_damage_role_model import FIXED_DAMAGE_ROLE_FIELD
        from quorune.resolution_conditions import RESOLUTION_CONDITION_OPERATION

        card = self.db.lookup("Shower of Coals")
        ir = compile_oracle_card(card, capability_registry=self.registry, capability_profile="commander_review")
        self.assertEqual("exact", ir.status, ir.material_residuals)
        self.assertEqual((), ir.material_residuals)
        node, = ir.faces[0].nodes
        self.assertEqual(card.oracle_text, node.text)
        self.assertEqual((0, len(card.oracle_text)), (node.span.start, node.span.end))
        self.assertEqual("public-same-target-self-replacement-v1", node.template_id)
        wrapper, = node.effects
        self.assertEqual(RESOLUTION_CONDITION_OPERATION, wrapper["op"])
        self.assertEqual(8, wrapper["schema_version"])
        self.assertEqual((4,), tuple(wrapper["effects"][0][FIXED_DAMAGE_ROLE_FIELD]["amounts"]))
        self.assertEqual((2,), tuple(wrapper["otherwise_effects"][0][FIXED_DAMAGE_ROLE_FIELD]["amounts"]))

        self.assertEqual(node.target_schema, wrapper["target_binding"])
        group, = node.target_schema["groups"]
        self.assertEqual(("damageable", 0, 3), (group["predicate"], group["min"], group["max"]))
        for branch in ("effects", "otherwise_effects"):
            role = wrapper[branch][0][FIXED_DAMAGE_ROLE_FIELD]
            self.assertEqual(((0,), (3,)), (tuple(role["minimums"]), tuple(role["maximums"])))
        for before, after in (("up to three targets", "up to seven targets"),
                              ("those permanents and/or players", "three other targets")):
            neighbor = replace(card, oracle_text=card.oracle_text.replace(before, after))
            rejected = compile_oracle_card(neighbor, capability_registry=self.registry, capability_profile="commander_review")
            self.assertNotEqual("exact", rejected.status)
            self.assertTrue(rejected.material_residuals)

    def test_damage_roles_and_resolution_condition_are_required_by_production_binding(self):
        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.fixed_damage_role_model import FIXED_DAMAGE_ROLE_CAPABILITY
        from quorune.resolution_conditions import PUBLIC_SAME_TARGET_SELF_REPLACEMENT_CAPABILITY

        game = self.session(931105)
        spell = self.add(game.engine, "Shower of Coals", zone="hand")
        self.assert_closed(game, spell)
        program, = game.engine.semantics.programs_for_oracle(spell.oracle_id)
        self.assertTrue(game.engine.semantic_program_is_current_trusted(program))
        options = {"capability_registry": self.registry, "profile": "commander_review"}
        binding = bind_semantic_program_runtime(program, **options)
        self.assertTrue(binding["strict"], binding)
        for capability in (FIXED_DAMAGE_ROLE_CAPABILITY, PUBLIC_SAME_TARGET_SELF_REPLACEMENT_CAPABILITY):
            self.assertIn(capability, program.capability_dependencies)
            deps = tuple(c for c in program.capability_dependencies if c != capability)
            reduced = replace(program, capability_dependencies=deps,
                              capability_closure=self.registry.closure(deps, profile="commander_review").to_dict())
            denied = bind_semantic_program_runtime(reduced, **options)
            self.assertFalse(denied["strict"], denied)
            self.assertIn("capability:undeclared_runtime_dependency:" + capability, denied["blockers"])

    def _scene(self, seed, count, *, mountains=5):
        session = self.session(seed)
        spell = self.add(session.engine, "Shower of Coals", zone="hand")
        first = self.add(session.engine, "Test Coals Target A", seat="B", ref="coals-a")
        second = self.add(session.engine, "Test Coals Target B", seat="C", ref="coals-b")
        for i in range(count):
            self.add(session.engine, "Generic Bound Growth", zone="graveyard", ref=f"gy-{i}")
        self.add(session.engine, "Generic Bound Growth", seat="D", zone="graveyard", ref="foreign-graveyard")
        private = self.add(session.engine, "Generic Bound Growth", seat="C", zone="hand", ref="coals-private")
        for i in range(mountains):
            self.add(session.engine, "Mountain", ref=f"coals-mana-{i}")
        return session, spell, first, second, private

    def _announce(self, session, spell, targets):
        scenario.prepare_checkpoint(self, session, spell)
        offer = self.offered(session, spell)
        self.assertIsNotNone(offer)
        self.reject(session, offer["id"], "B", targets=targets, pay="auto")
        accepted = session.act("pilot:A", {"action_id": offer["id"], "targets": targets, "pay": "auto"})
        self.assertTrue(accepted.ok, accepted.summary)
        item, = session.state.stack
        self.assertEqual(targets, item.targets)
        self.assertEqual(5, sum(session.state.cards[oid].tapped
                                for oid in session.state.players["A"].zones["battlefield"]))
        return item.ref

    def _finish(self, session, spell, private):
        from quorune.record import authoritative_state_hash

        self.assertFalse(session.state.stack)
        self.assertEqual("graveyard", session.state.cards[spell.object_id].zone)
        before = authoritative_state_hash(session.state)
        session = self.replay(session, load=True)
        self.assertEqual(before, authoritative_state_hash(session.state))
        for viewer in ("pilot:A", "pilot:B", "pilot:D", "spectator"):
            packet = json.dumps(session.packet(viewer, full=True))
            self.assertNotIn(private.ref, packet)
            self.assertNotIn(private.object_id, packet)

    def test_shower_of_coals_runtime_threshold_and_replay(self):
        for graveyard_count, expected_damage in ((6, 2), (7, 4)):
            with self.subTest(graveyard_count=graveyard_count):
                session, spell, first, second, private = self._scene(931100 + graveyard_count, graveyard_count)
                life_before = session.state.players["B"].life
                self._announce(session, spell, [first.ref, second.ref, "B"])
                self.assertIsNone(self.resolve(session))
                self.assertEqual(expected_damage, session.state.cards[first.object_id].marked_damage)
                self.assertEqual(expected_damage, session.state.cards[second.object_id].marked_damage)
                self.assertEqual(life_before - expected_damage, session.state.players["B"].life)
                self._finish(session, spell, private)

    def test_threshold_recounts_the_casters_graveyard_after_responses_in_both_directions(self):
        for initial, final, damage in ((6, 7, 4), (7, 6, 2)):
            with self.subTest(initial=initial, final=final):
                rising = initial < final
                session, spell, first, second, private = self._scene(931110 + initial, initial, mountains=6 if rising else 5)
                if rising:
                    response = self.add(session.engine, "Shock", zone="hand")
                else:
                    response = self.add(session.engine, "Cremate", seat="B", zone="hand")
                    self.add(session.engine, "Swamp", seat="B")
                self._announce(session, spell, [first.ref, "C"])
                self.assertEqual(initial, len(session.state.players["A"].zones["graveyard"]))
                self.cast(session, "A" if rising else "B", response, ["D" if rising else "gy-0"])
                self.resolve_top(session)
                self.assertEqual(final, len(session.state.players["A"].zones["graveyard"]))
                self.assertEqual("stack", session.state.cards[spell.object_id].zone)
                session = self.replay(session, load=True)
                self.assertIsNone(self.resolve(session))
                self.assertEqual(damage, session.state.cards[first.object_id].marked_damage)
                self.assertEqual(0, session.state.cards[second.object_id].marked_damage)
                self.assertEqual(40 - damage, session.state.players["C"].life)
                self.assertEqual(38 if rising else 40, session.state.players["D"].life)
                self._finish(session, spell, private)

    def test_illegal_announcements_rollback_and_zero_targets_resolve_normally(self):
        session, spell, first, second, private = self._scene(931120, 7)
        scenario.prepare_checkpoint(self, session, spell)
        action = self.offered(session, spell)["id"]
        for targets in ([first.ref, first.ref], ["B", "B"], ["B", "C", first.ref, second.ref], ["coals-mana-0"]):
            self.reject(session, action, targets=targets, pay="auto")
        self.reject(session, action, targets=[first.ref], pay="manual", payment={})
        scenario.accepted_action(self, session.act, "pilot:A", {"action_id": action, "targets": [], "pay": "auto"})
        item, = session.state.stack
        self.assertFalse(item.targets)
        session = self.replay(session, load=True)
        self.assertIsNone(self.resolve(session))
        self.assertTrue(any(e.code == "stack.resolve" and e.details.get("stack") == item.ref for e in session.state.events))
        self.assertFalse(any(e.code == "effect.damage" for e in session.state.events))
        self.assertEqual([40] * 4, [session.state.players[seat].life for seat in "ABCD"])
        self.assertEqual([0, 0], [session.state.cards[c.object_id].marked_damage for c in (first, second)])
        self._finish(session, spell, private)

    def test_returned_creature_is_illegal_and_only_surviving_targets_receive_their_share(self):
        for partial in (False, True):
            with self.subTest(partial=partial):
                session, spell, first, second, private = self._scene(931121 + partial, 7)
                blink = self.add(session.engine, "Cloudshift", seat="B", zone="hand")
                self.add(session.engine, "Plains", seat="B")
                before = first.logical_object_id
                stack_ref = self._announce(session, spell, ["D", first.ref, second.ref] if partial else [first.ref])
                self.cast(session, "B", blink, [first.ref])
                self.resolve_top(session)
                self.assertNotEqual(before, session.state.cards[first.object_id].logical_object_id)
                session = self.replay(session, load=True)
                self.assertIsNone(self.resolve(session))
                events = [event for event in session.state.events if event.details.get("stack") == stack_ref]
                self.assertEqual([first.ref], [e.details["target"] for e in events if e.code == "target.illegal"])
                self.assertEqual(partial, any(e.code == "stack.resolve" for e in events))
                self.assertEqual(not partial, any(e.details.get("reason") == "all targets illegal on resolution"
                                                  for e in events))
                self.assertEqual(0, session.state.cards[first.object_id].marked_damage)
                self.assertEqual(4 if partial else 0, session.state.cards[second.object_id].marked_damage)
                self.assertEqual(36 if partial else 40, session.state.players["D"].life)
                self._finish(session, spell, private)
