"""Pinned CR 303.4, 608.2b and 702.5: live fixed Enchant restrictions."""
from __future__ import annotations

import scenario_protocol_fixture as scenario
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import SelectedCatalogFixture
from quorune.aura import parse_enchant_line, TypedEnchantSpec
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from scripts.build_test_database import build_fixture_database
import test_scalar_mill_wording as controls
from native_database_fixture import native_database_setup, native_database_teardown, finish_bound_native_database
from runtime_assertion_support import assert_rejected_action_preserves_state_hash


class FixedCharacteristicEnchantCompilerTests(unittest.TestCase):
    def test_non_aura_exclusion_belongs_only_to_the_enchantment_alternative(self):
        spec = parse_enchant_line("Enchant artifact or non-Aura enchantment")
        self.assertIsInstance(spec, TypedEnchantSpec)
        self.assertEqual(spec, TypedEnchantSpec.from_dict(json.loads(json.dumps(spec.to_dict()))))
        artifact, enchantment = spec.characteristic_forms_any
        self.assertEqual(("artifact",), artifact.types_all)
        self.assertEqual(("enchantment",), enchantment.types_all)
        self.assertEqual(("aura",), enchantment.subtypes_none)
        for types, subtypes, expected in (
            ({"artifact", "enchantment"}, {"aura"}, True),
            ({"enchantment"}, {"aura"}, False),
            ({"enchantment"}, {"saga"}, True),
            ({"creature"}, {"construct"}, False),
        ):
            self.assertEqual(expected, any(form.matches(types=types, subtypes=subtypes, supertypes=set())
                                           for form in spec.characteristic_forms_any))
        for text in ("Enchant artifact or non-Aura creature", "Enchant artifact or non-Saga enchantment",
                     "Enchant artifact and non-Aura enchantment"):
            self.assertIsNone(parse_enchant_line(text))

    def test_fixed_restrictions_use_existing_target_predicates_and_closed_version(self):
        for text, field, expected in (
            ('Enchant creature without flying', 'keywords_none', ['flying']),
            ('Enchant creature with power 3 or less', 'numeric_characteristic',
                {'characteristic':'power', 'comparison':'at_most', 'value':3}),
            ('Enchant creature with mana value 2 or less', 'mana_value_max', 2),
        ):
            with self.subTest(text=text):
                spec = parse_enchant_line(text)
                self.assertIsNotNone(spec)
                self.assertEqual(3, spec.schema_version)
                self.assertEqual(expected, spec.target_schema()[field])
                if spec.numeric_characteristic is not None:
                    self.assertTrue(spec.numeric_characteristic.permits(power=3, toughness=2))
                    self.assertFalse(spec.numeric_characteristic.permits(power=4, toughness=2))
                self.assertEqual(spec, TypedEnchantSpec.from_dict(json.loads(json.dumps(spec.to_dict()))))
                legacy = parse_enchant_line('Enchant blue creature')
                self.assertEqual(2, legacy.schema_version)
                self.assertNotIn(field, legacy.to_dict())
                self.assertEqual(legacy, TypedEnchantSpec.from_dict(legacy.to_dict()))
                self.assertEqual('47c6810b12af136853e5b62e6afdc2494573b0cf2a46146ae98025f5e4432aea',
                    legacy.fingerprint)
                for changed in (
                    {**spec.to_dict(), 'schema_version':2},
                    {**spec.to_dict(), 'unexpected':True},
                    {**spec.to_dict(), 'subject':'player'},
                    {**spec.to_dict(), 'numeric_characteristic':{'characteristic':'power','comparison':'at_most','value':True}},
                    {**spec.to_dict(), 'mana_value_max':True},
                    {**spec.to_dict(), 'keywords_none':['flying','unowned ability']},
                    {**spec.to_dict(), 'keywords_none':None},
                ):
                    with self.assertRaises(ValueError):
                        TypedEnchantSpec.from_dict(changed)

    def test_nearby_unsupported_and_ambiguous_restrictions_stay_residual(self):
        for text in ('Enchant creature with two other Auras attached to it',
                'Enchant modified permanent', 'Enchant nonbasic land you control',
                'Enchant creature with power X or less',
                'Enchant creature with power less than this creature',
                'Enchant creature without flying or vigilance',
                'Enchant creature with power 3 or less and toughness 4 or greater'):
            with self.subTest(text=text):
                self.assertIsNone(parse_enchant_line(text))


class AlternativeEnchantRuntimeTests(SelectedCatalogFixture, unittest.TestCase):
    setUpClass = native_database_setup(
        filename="alternative-enchant.sqlite3", sources=("fixed-characteristic-enchant-cards.json",),
    )

    def setUp(self):
        self.use_selected_catalog()

    def source(self, game):
        card = self.add(game.engine, "Puppet Crafting", zone="hand")
        self.assertEqual("d13c111a-ebfc-48ac-b734-f203c7c29d21", card.oracle_id)
        self.assert_closed(game, card)
        return card

    def actions(self, game):
        self.priority(game, "A")
        return game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]

    def activation(self, game, card):
        prefix = "activate:" + game.state.cards[card.object_id].ref + ":"
        return [row["id"] for row in self.actions(game) if row["id"].startswith(prefix)]

    def characteristics(self, game, card):
        data = game.engine._effective_card_data(game.state.cards[card.object_id])
        return game.engine._type_parts(data["type_line"])[:2]

    def test_artifact_and_non_aura_hosts_keep_their_types_until_the_source_leaves(self):
        record = self.db.lookup("Puppet Crafting", fuzzy=False)
        ir = compile_oracle_card(record, capability_registry=self.registry)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        for seed, name, original in ((71013101, "Sol Ring", "artifact"), (71013102, "Fervor", "enchantment")):
            with self.subTest(host=name):
                game = self.session(seed)
                aura = self.source(game)
                sibling = self.add(game.engine, "Puppet Crafting", zone="graveyard", ref="older-aura")
                host = self.add(game.engine, name, seat="B")
                creature = self.add(game.engine, "Grizzly Bears", seat="B")
                other = self.add(game.engine, "Pacifism", zone="hand")
                remove = self.add(game.engine, "Disenchant", zone="hand")
                private = self.add(game.engine, "Counterspell", seat="D", zone="hand", ref="hidden-answer")
                scenario.prepare_checkpoint(self, game, other, remove, mana={"C": 7, "G": 2, "W": 2})
                self.cast_for(game, "A", other, [creature.ref])
                self.resolve_top(game)
                self.assertEqual(creature.object_id, game.state.cards[other.object_id].attached_to)
                action = self.action(game, "A", game.state.cards[aura.object_id])
                legal = action["target_schema"]["legal_refs"]
                self.assertIn(host.ref, legal)
                for invalid in (creature, other):
                    self.assertNotIn(invalid.ref, legal)
                    assert_rejected_action_preserves_state_hash(
                        self, game, "pilot:A", {"action_id": action["id"], "targets": [invalid.ref], "pay": "auto"},
                    )
                assert_rejected_action_preserves_state_hash(
                    self, game, "pilot:B", {"action_id": action["id"], "targets": [host.ref], "pay": "auto"},
                )
                self.cast_for(game, "A", aura, [host.ref])
                self.assertEqual({original}, self.characteristics(game, host)[0])
                self.resolve_top(game)
                self.assertEqual(host.object_id, game.state.cards[aura.object_id].attached_to)
                self.assertEqual("B", game.state.cards[host.object_id].controller)
                self.assertFalse(self.activation(game, aura))
                older_ability, = self.activation(game, sibling)
                wrong_zone = older_ability.replace(sibling.ref, game.state.cards[aura.object_id].ref, 1)
                assert_rejected_action_preserves_state_hash(
                    self, game, "pilot:A", {"action_id": wrong_zone, "pay": "auto"},
                )
                kinds, subtypes = self.characteristics(game, host)
                self.assertEqual({original, "creature"}, kinds)
                self.assertIn("construct", subtypes)
                self.assertEqual((5, 5), tuple(game.engine._numeric_stat(host.object_id, stat)
                                               for stat in ("power", "toughness")))
                self.assertNotIn("construct", self.characteristics(game, creature)[1])
                self.cast_for(game, "A", remove, [game.state.cards[aura.object_id].ref])
                self.resolve_top(game)
                self.assertEqual({original}, self.characteristics(game, host)[0])
                self.assertNotIn("construct", self.characteristics(game, host)[1])
                self.assertEqual("graveyard", game.state.cards[aura.object_id].zone)
                ability, = self.activation(game, aura)
                self.assertNotEqual(older_ability, ability)
                command = {"action_id": ability, "pay": "auto"}
                assert_rejected_action_preserves_state_hash(self, game, "pilot:B", command)
                scenario.accepted_action(self, game.act, "pilot:A", command)
                self.assertEqual("graveyard", game.state.cards[aura.object_id].zone)
                self.assertFalse(any(game.state.players["A"].mana_pool.values()))
                self.resolve_top(game)
                self.assertIn(aura.object_id, game.state.players["A"].zones["hand"])
                self.assertIn(sibling.object_id, game.state.players["A"].zones["graveyard"])
                self.assertEqual("graveyard", game.state.cards[remove.object_id].zone)
                self.assertFalse(self.activation(game, aura))
                for viewer in ("pilot:A", "pilot:B", "pilot:C", "spectator"):
                    self.assertNotIn(private.ref, json.dumps(game.packet(viewer, full=True)))
                self.replay(game, load=True)

    def test_target_removed_in_response_and_graveyard_activation_short_one_mana(self):
        game = self.session(71013103)
        aura = self.source(game)
        ring = self.add(game.engine, "Sol Ring", seat="B")
        answer = self.add(game.engine, "Disenchant", seat="B", zone="hand")
        game.state.players["B"].mana_pool.update({"C": 1, "W": 1})
        scenario.prepare_checkpoint(self, game, answer, mana={"C": 4, "G": 2})
        self.cast_for(game, "A", aura, [ring.ref])
        self.cast_for(game, "B", answer, [ring.ref])
        self.resolve_top(game)
        self.assertEqual("graveyard", game.state.cards[ring.object_id].zone)
        self.assertEqual("stack", game.state.cards[aura.object_id].zone)
        self.resolve_top(game)
        self.assertEqual("graveyard", game.state.cards[aura.object_id].zone)
        self.assertIsNone(game.state.cards[aura.object_id].attached_to)
        self.assertFalse(self.activation(game, aura))
        self.replay(game, load=True)

    def test_cleanup_removes_temporary_artifact_eligibility_and_the_aura(self):
        game = self.session(71013104)
        aura = self.source(game)
        coating = self.add(game.engine, "Liquimetal Coating")
        bear = self.add(game.engine, "Grizzly Bears", seat="B")
        scenario.prepare_checkpoint(self, game, coating, mana={"C": 1, "G": 1})
        activate, = self.activation(game, coating)
        scenario.accepted_action(self, game.act, "pilot:A",
                                 {"action_id": activate, "targets": [bear.ref], "pay": "auto"})
        self.resolve_top(game)
        self.cast_for(game, "A", aura, [bear.ref])
        self.resolve_top(game)
        self.assertEqual(bear.object_id, game.state.cards[aura.object_id].attached_to)
        self.assertEqual(({"artifact", "creature"}, {"bear", "construct"}), self.characteristics(game, bear))
        self.assertEqual(5, game.engine._numeric_stat(bear.object_id, "power"))
        turn = game.state.turn_sequence
        self.until(game, lambda s: s.state.turn_sequence > turn)
        self.assertEqual("graveyard", game.state.cards[aura.object_id].zone)
        self.assertEqual(({"creature"}, {"bear"}), self.characteristics(game, bear))
        self.assertEqual(2, game.engine._numeric_stat(bear.object_id, "power"))
        self.replay(game, load=True)


class FixedCharacteristicEnchantRuntimeTests(unittest.TestCase):
    register_fixture_cards_on_add = True
    session = controls.ScalarMillWordingRuntimeTests.session
    add = controls.ScalarMillWordingRuntimeTests.add
    prepare = controls.ScalarMillWordingRuntimeTests.prepare
    cast = controls.ScalarMillWordingRuntimeTests.cast
    checkpoint = controls.ScalarMillWordingRuntimeTests.checkpoint
    resolve = controls.ScalarMillWordingRuntimeTests.resolve
    replay = controls.ScalarMillWordingRuntimeTests.replay
    until = controls.ScalarMillWordingRuntimeTests.until
    resolve_spell = controls.ScalarMillWordingRuntimeTests.resolve_spell
    binding = controls.ScalarMillWordingRuntimeTests.binding

    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        path = Path(cls.temp.name) / 'fixed-enchant.sqlite3'
        build_fixture_database([ROOT/'tests/fixtures/bound-effect-program-cards.json',
            ROOT/'tests/fixtures/fixed-characteristic-enchant-cards.json'], path)
        finish_bound_native_database(cls, path, deck_name='Fixed Enchant', land_count=20)

    tearDownClass = native_database_teardown(temporary_attribute='temp')

    def fixture(self, name, seed):
        session = self.session(seed)
        aura = self.add(session.engine, name, zone='hand')
        bear = self.add(session.engine, 'Grizzly Bears', seat='B')
        private = self.add(session.engine, 'Generic Bound Growth', seat='C', zone='hand')
        self.prepare(session, mana={'U':5,'W':4,'G':4,'C':8})
        return session, aura, bear, private

    def check_private(self, session, private):
        for viewer in 'ABD':
            self.assertNotIn(private.ref, json.dumps(session.packet('pilot:'+viewer, full=True)))

    def test_actual_power_restriction_rechecks_resolution_and_attached_state(self):
        for pending in (False, True):
            with self.subTest(pending=pending):
                session, aura, bear, private = self.fixture("Runner's Bane", 71013001+pending)
                if not pending:
                    bear = self.add(session.engine, 'Centaur Courser', seat='B')
                initial_power = 2 if pending else 3
                growth = self.add(session.engine, 'Giant Growth', zone='hand')
                scenario.prepare_checkpoint(self, session, mana={'U':5,'G':4,'C':8})
                self.assertTrue(self.binding(session, aura)['strict_capability_ready'])
                command = {'action_id':'cast:'+aura.ref, 'targets':[bear.ref], 'pay':'auto'}
                assert_rejected_action_preserves_state_hash(self, session, 'pilot:D', command)
                self.cast(session, 'A', aura, [bear.ref])
                if not pending:
                    self.assertIsNone(self.resolve(session))
                    self.assertEqual(bear.object_id, session.state.cards[aura.object_id].attached_to)
                    self.assertTrue(session.state.cards[bear.object_id].tapped)
                self.cast(session, 'A', growth, [bear.ref])
                self.until(session, lambda s:s.engine._numeric_stat(bear.object_id,'power') == initial_power + 3)
                session = self.replay(session, load=True)
                self.assertIsNone(self.resolve(session))
                self.assertEqual('graveyard', session.state.cards[aura.object_id].zone)
                self.assertEqual('B', session.state.cards[bear.object_id].controller)
                self.assertEqual(not pending, session.state.cards[bear.object_id].tapped)
                self.check_private(session, private)
                self.replay(session, load=True)

    def test_actual_nonflying_restriction_uses_current_keyword_before_and_after_attachment(self):
        for name, pending in (('Roots',True), ('Trapped in the Tower',False)):
            with self.subTest(name=name, pending=pending):
                session, aura, bear, private = self.fixture(name, 71013010+pending)
                jump = self.add(session.engine, 'Jump', zone='hand')
                scenario.prepare_checkpoint(self, session, mana={'U':5,'W':4,'G':4,'C':8})
                self.assertTrue(self.binding(session, aura)['strict_capability_ready'])
                self.cast(session, 'A', aura, [bear.ref])
                if not pending:
                    self.assertIsNone(self.resolve(session))
                    self.assertEqual(bear.object_id, session.state.cards[aura.object_id].attached_to)
                self.cast(session, 'A', jump, [bear.ref])
                self.until(session, lambda s:s.state.cards[jump.object_id].zone == 'graveyard')
                session = self.replay(session, load=True)
                self.assertIsNone(self.resolve(session))
                self.assertEqual('graveyard', session.state.cards[aura.object_id].zone)
                self.assertEqual('battlefield', session.state.cards[bear.object_id].zone)
                self.check_private(session, private)
                self.replay(session, load=True)

    def test_actual_mana_value_restriction_changes_control_but_rejects_three_and_new_incarnations(self):
        session, aura, bear, private = self.fixture('Threads of Disloyalty',71013020)
        courser = self.add(session.engine, 'Centaur Courser', seat='B')
        bounce = self.add(session.engine, 'Unsummon', zone='hand')
        scenario.prepare_checkpoint(self, session, mana={'U':5,'C':8})
        self.assertTrue(self.binding(session, aura)['strict_capability_ready'])
        before = authoritative_state_hash(session.state)
        rejected = session.act('pilot:A',{'action_id':'cast:'+aura.ref,'targets':[courser.ref],'pay':'auto'})
        self.assertFalse(rejected.ok)
        self.assertEqual(before, authoritative_state_hash(session.state))
        self.cast(session, 'A', aura, [bear.ref])
        session = self.replay(session, load=True)
        self.assertIsNone(self.resolve(session))
        self.assertEqual('A', session.state.cards[bear.object_id].controller)
        self.assertEqual(bear.object_id, session.state.cards[aura.object_id].attached_to)
        identity = session.state.cards[bear.object_id].logical_object_id
        self.cast(session, 'A', bounce, [bear.ref])
        self.assertIsNone(self.resolve(session))
        self.assertEqual('graveyard', session.state.cards[aura.object_id].zone)
        self.assertEqual('hand', session.state.cards[bear.object_id].zone)
        self.assertEqual('B', session.state.cards[bear.object_id].owner)
        self.assertNotEqual(identity, session.state.cards[bear.object_id].logical_object_id)
        self.check_private(session, private)
        self.replay(session, load=True)

    def test_fixed_restriction_lowering_omission_is_killed_by_native_gameplay(self):
        method = 'test_actual_mana_value_restriction_changes_control_but_rejects_three_and_new_incarnations'
        with patch('quorune.aura.typed_grammar.parse_typed_enchant_line', return_value=None):
            with self.assertRaises(AssertionError):
                getattr(type(self)(method), method)()

    def test_actual_nonspell_entry_uses_untargeted_restriction_choice_despite_shroud(self):
        session = self.session(71013030)
        hand_aura = self.add(session.engine, 'Roots', zone='hand', ref='fixed-enchant-hand-roots')
        aura = self.add(session.engine, 'Roots', zone='graveyard', ref='fixed-enchant-grave-roots')
        entrant = self.add(session.engine, 'Generic Fixed Enchant Return', zone='hand')
        insect = self.add(session.engine, 'Deadly Insect', seat='B')
        private = self.add(session.engine, 'Generic Bound Growth', seat='C', zone='hand')
        scenario.prepare_checkpoint(self, session, mana={'U':5,'G':4,'C':8})
        for card in (aura, entrant, insect):
            self.assertTrue(self.binding(session, card)['strict_capability_ready'])
        assert_rejected_action_preserves_state_hash(self, session, 'pilot:A', {'action_id':'cast:'+hand_aura.ref,
            'targets':[insect.ref],'pay':'auto'})
        self.cast(session, 'A', entrant, [aura.ref])
        self.assertEqual('aura.entry', self.resolve(session).kind)
        self.assertEqual('graveyard', session.state.cards[aura.object_id].zone)
        session = self.replay(session, load=True)
        before = authoritative_state_hash(session.state)
        command = {'action_id':'choose','aura_target':insect.ref}
        self.assertFalse(session.act('pilot:B',command).ok)
        self.assertEqual(before, authoritative_state_hash(session.state))
        chosen = scenario.accepted_action(self, session.act, 'pilot:A',command)
        self.assertIsNone(self.resolve(session))
        self.assertEqual('battlefield', session.state.cards[aura.object_id].zone)
        self.assertEqual(insect.object_id, session.state.cards[aura.object_id].attached_to)
        self.assertTrue(session.state.cards[insect.object_id].tapped)
        self.assertEqual('B', session.state.cards[insect.object_id].controller)
        self.check_private(session, private)
        self.replay(session, load=True)
