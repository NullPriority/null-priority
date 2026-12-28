from __future__ import annotations
import scenario_protocol_fixture as scenario
from quorune.rules.capabilities import read_capability_registry_document

from dataclasses import replace
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from quorune.compiler.direct_target import DirectPermanentTargetSpec,direct_permanent_target_spec
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import load_default_capability_registry
from quorune.target_characteristics import TargetCharacteristicSnapshot
from quorune.target_forms import TargetCharacteristicForm
from quorune.targets import TargetGroup
from test_fixed_direct_target_predicates import record
from common import ROOT
from fixture_db_support import assert_selected_card_matches_fixture, verified_original_fixture, write_fixture_card_subset
from inherited_composition_fixture import SelectedCatalogFixture
from quorune.attachments import attach_objects
from scripts.build_test_database import build_fixture_database
import test_life_gain_prohibitions as native
from native_database_fixture import native_database_teardown, finish_bound_native_database


class MixedPermanentTargetModelTests(unittest.TestCase):
    def test_equal_pair_requires_both_current_stats(self):
        spec = direct_permanent_target_spec("target 1/1 creature")
        wire = spec.to_target_schema()
        self.assertEqual(spec, DirectPermanentTargetSpec.from_target_schema(wire))
        group = TargetGroup.from_mapping(wire)
        for power, toughness in ((1, 1), (2, 1), (1, 2), (0, 1), (1, None), (None, 1)):
            snapshot = TargetCharacteristicSnapshot(types=frozenset({"creature"}), power=power, toughness=toughness)
            self.assertEqual((power, toughness) == (1, 1), snapshot.matches(group))
        self.assertIsNone(direct_permanent_target_spec("target 1/2 creature"))
        for field, value in (("comparison", "at_most"), ("characteristic", "power")):
            changed = json.loads(json.dumps(wire))
            changed["numeric_characteristic"][field] = value
            with self.assertRaises(ValueError):
                TargetGroup.from_mapping(changed)

    def test_creature_color_does_not_leak_to_the_other_branch(self):
        for subject, expected in (
            ("land or nonblack creature", (True, True, False, True, False)),
            ("artifact creature or black creature", (False, False, True, True, False)),
        ):
            spec = direct_permanent_target_spec("target " + subject)
            wire = spec.to_target_schema()
            self.assertEqual(spec, DirectPermanentTargetSpec.from_target_schema(wire))
            group = TargetGroup.from_mapping(wire)
            for (types, colors), legal in zip((
                (("land",), "B"), (("creature",), ""), (("creature",), "BG"),
                (("artifact", "creature"), ""), (("artifact",), "B"),
            ), expected, strict=True):
                current = TargetCharacteristicSnapshot(types=frozenset(types), colors=frozenset(colors))
                self.assertEqual(legal, current.matches(group))
            leaf = next(form for form in wire["characteristic_forms_any"] if "black" in form)
            for bad in (None, 0, "yes"):
                with self.assertRaises(ValueError):
                    TargetCharacteristicForm.from_mapping({**leaf, "black": bad})
            leaf["black"] = not leaf["black"]
            with self.assertRaises(ValueError):
                DirectPermanentTargetSpec.from_target_schema(wire)

    def test_minimum_power_applies_only_to_the_creature_alternative(self):
        spec = direct_permanent_target_spec("target artifact, enchantment, or creature with power 4 or greater")
        wire = spec.to_target_schema()
        self.assertEqual(spec, DirectPermanentTargetSpec.from_target_schema(wire))
        group = TargetGroup.from_mapping(wire)
        for types, power, legal in (
            ({"artifact"}, None, True), ({"enchantment"}, None, True), ({"artifact", "creature"}, 1, True),
            ({"creature"}, None, False), ({"creature"}, 3, False), ({"creature"}, 4, True), ({"land"}, 7, False),
        ):
            self.assertEqual(legal, TargetCharacteristicSnapshot(types=frozenset(types), power=power).matches(group))
        for malformed in (True, -1, "4"):
            mutation = json.loads(json.dumps(wire))
            mutation["characteristic_forms_any"][1]["numeric_characteristic"]["value"] = malformed
            with self.assertRaises(ValueError):
                TargetGroup.from_mapping(mutation)

    def test_color_pair_qualifies_both_types_and_flying_qualifies_only_creatures(self):
        for phrase, colors in (("white or blue", {"W", "U"}), ("black or red", {"B", "R"}),
                               ("green or blue", {"G", "U"}), ("green or white", {"G", "W"})):
            spec = direct_permanent_target_spec("target creature or planeswalker that's " + phrase)
            self.assertEqual(colors, set(spec.colors_any))
            self.assertEqual(("creature", "planeswalker"), spec.types_any)
            self.assertEqual(spec, DirectPermanentTargetSpec.from_target_schema(spec.to_target_schema()))
        for suffix in ("white or white", "red and green", "red or green or blue", "white or blue with flying"):
            self.assertIsNone(direct_permanent_target_spec("target creature or planeswalker that's " + suffix))
        subject = "target artifact, battle, enchantment, or creature with flying"
        spec = direct_permanent_target_spec(subject)
        group = TargetGroup.from_mapping(spec.to_target_schema())
        for kind in ("artifact", "battle", "enchantment", "creature", "land"):
            for flying in (True, False):
                current = TargetCharacteristicSnapshot(
                    types=frozenset({kind}), keywords=frozenset({"flying"} if flying else ()),
                )
                self.assertEqual(kind in ("artifact", "battle", "enchantment") or kind == "creature" and flying,
                                 current.matches(group))

    def test_enchanted_target_forms_keep_current_state_and_reject_compound_mutations(self):
        from quorune.object_predicate import PermanentStatePredicateSpec

        for subject, enchanted in (("target enchanted permanent", True),
                                   ("target creature that isn't enchanted", False)):
            spec = direct_permanent_target_spec(subject)
            self.assertIs(spec.state_predicate.enchanted, enchanted)
            self.assertEqual(spec, DirectPermanentTargetSpec.from_target_schema(spec.to_target_schema()))
            with self.assertRaises(ValueError):
                replace(spec, state_predicate=PermanentStatePredicateSpec(enchanted=enchanted, tapped=True))
        self.assertIsNone(direct_permanent_target_spec("target enchanted permanent you own"))

    def test_mixed_domains_keep_card_types_and_subtypes_as_alternatives(self):
        cases=(
            ('target creature or Vehicle',('Creature — Human','Artifact — Vehicle','Artifact Creature — Vehicle'),
                ('Artifact','Enchantment — Aura','Land')),
            ('target Spirit or enchantment',('Creature — Spirit','Enchantment — Aura','Enchantment — Spirit'),
                ('Creature — Human','Artifact','Land')),
            ('target artifact, creature, or Vehicle',('Artifact','Creature — Human','Artifact — Vehicle'),
                ('Enchantment','Land')),
        )
        for subject,allowed,rejected in cases:
            spec=direct_permanent_target_spec(subject);self.assertIsNotNone(spec,subject)
            schema=spec.to_target_schema();group=TargetGroup.from_mapping(schema)
            self.assertEqual(1,schema['count'])
            self.assertEqual(spec,DirectPermanentTargetSpec.from_target_schema(schema))
            self.assertTrue(spec.uses_compound_characteristics)
            for type_line in (*allowed,*rejected):
                with self.subTest(subject=subject,type_line=type_line):
                    facts=TargetCharacteristicSnapshot.from_effective_data({'type_line':type_line})
                    self.assertEqual(type_line in allowed,facts.matches(group))

    def test_nonbasic_exclusion_belongs_to_the_land_alternative(self):
        subject = "target artifact, enchantment, or nonbasic land an opponent controls"
        spec = direct_permanent_target_spec(subject)
        self.assertIsNotNone(spec)
        schema = spec.to_target_schema()
        self.assertEqual("opponent", schema["controller_relation"])
        self.assertEqual(spec, DirectPermanentTargetSpec.from_target_schema(schema))
        land, = (form for form in schema["characteristic_forms_any"] if form["types_all"] == ["land"])
        self.assertEqual(["basic"], land["supertypes_none"])
        group = TargetGroup.from_mapping(schema)
        for type_line, legal in (
            ("Basic Land — Mountain", False), ("Basic Artifact Land — Mountain", True),
            ("Land — Forest Island", True), ("Artifact", True), ("Enchantment", True), ("Creature", False),
        ):
            with self.subTest(type_line=type_line):
                facts = TargetCharacteristicSnapshot.from_effective_data({"type_line": type_line})
                self.assertEqual(legal, facts.matches(group))
        with self.assertRaises(ValueError):
            TargetCharacteristicForm.from_mapping({**land, "supertypes_none": ["legendary"]})

    def test_shared_scope_and_canonical_alternatives_do_not_change_branch_meaning(self):
        spec=direct_permanent_target_spec('another target creature or Vehicle you control')
        self.assertIsNotNone(spec)
        self.assertEqual('you',spec.controller_relation);self.assertTrue(spec.source_exclusion)
        reversed_spec=direct_permanent_target_spec('another target Vehicle or creature you control')
        self.assertEqual(spec,reversed_spec)
        group=TargetGroup.from_mapping(spec.to_target_schema())
        for type_line,expected in (('Artifact — Vehicle',True),('Artifact Creature — Vehicle',True),
                ('Creature',True),('Land — Forest',False)):
            self.assertEqual(expected,TargetCharacteristicSnapshot.from_effective_data({'type_line':type_line}).matches(group))

    def test_mixed_target_grammar_retains_unowned_and_malformed_boundaries(self):
        for subject in ('target creature or Spaceship','target creature or unknown-subtype',
                'target creature or Vehicle,','target creature or Vehicle or','target creature or creature or Vehicle',
                'target creature you control or Vehicle','target creature or tapped Vehicle',
                'target legendary creature or Vehicle','target creature or Vehicle with flying',
                'target creature or Vehicle with mana value 2','target creature or Vehicle card',
                'target creature or Aura spell','target creature or Vehicle in your graveyard'):
            with self.subTest(subject=subject):self.assertIsNone(direct_permanent_target_spec(subject))
        spec=direct_permanent_target_spec('target creature or Vehicle');self.assertIsNotNone(spec)
        for forms in ((),(TargetCharacteristicForm(types_all=('creature',)),),
                (TargetCharacteristicForm(types_all=('creature',)),)*2,
                (TargetCharacteristicForm(types_all=('creature',)),TargetCharacteristicForm(types_all=('artifact',))),
                (TargetCharacteristicForm(types_all=('creature',)),TargetCharacteristicForm(subtypes_any=('unknown-subtype',))),
                (TargetCharacteristicForm(types_all=('creature',)),TargetCharacteristicForm(types_all=('artifact',),subtypes_any=('vehicle',)))):
            if not forms:continue
            with self.subTest(forms=forms),self.assertRaises(ValueError):replace(spec,characteristic_forms_any=forms)
        with self.assertRaises(ValueError):replace(spec,types_any=('creature',))
        with self.assertRaises(ValueError):replace(spec,characteristic_forms_any=True)
        schema=spec.to_target_schema();schema['characteristic_forms_any'][0]['unknown']=True
        with self.assertRaises(ValueError):DirectPermanentTargetSpec.from_target_schema(schema)

    def test_shared_direct_effect_lowering_keeps_source_spans_and_target_authority(self):
        caps=load_default_capability_registry()
        texts=('Destroy target creature or Vehicle.','Exile target Spirit or enchantment.',
            'Put a +1/+1 counter on target creature or Spacecraft you control.',
            'Target creature or Vehicle gets +2/+0 until end of turn.')
        for i,text in enumerate(texts):
            with self.subTest(text=text):
                ir=compile_oracle_card(record(text,suffix=815000+i),capability_registry=caps,capability_profile='commander_review')
                self.assertFalse(ir.material_residuals)
                nodes=[n for face in ir.faces for n in face.nodes if n.target_schema]
                self.assertEqual(1,len(nodes))
                self.assertTrue(nodes[0].exact)
                self.assertEqual(text,nodes[0].text)
                self.assertIn('target.permanent.characteristic_predicate',nodes[0].capability_dependencies)
                self.assertTrue(nodes[0].target_schema.get('characteristic_forms_any'))

    def test_accepting_every_characteristic_alternative_is_detected(self):
        method='test_mixed_domains_keep_card_types_and_subtypes_as_alternatives'
        with patch.object(TargetCharacteristicForm,'matches',return_value=True):
            with self.assertRaises(AssertionError):getattr(type(self)(method),method)()

    def test_flat_alternative_limits_and_common_scope_roundtrip(self):
        subject='another target artifact, creature, Vehicle, or Spacecraft an opponent controls'
        spec=direct_permanent_target_spec(subject);self.assertIsNotNone(spec)
        self.assertEqual(4,len(spec.characteristic_forms_any))
        self.assertEqual('opponent',spec.controller_relation);self.assertTrue(spec.source_exclusion)
        self.assertEqual(spec,DirectPermanentTargetSpec.from_target_schema(spec.to_target_schema()))
        self.assertIsNone(direct_permanent_target_spec('target artifact, creature, Vehicle, Spacecraft, or Spirit'))
        for fields in ({'count':True},{'zones':['hand']},{'categories':['spell']},{'unknown':True}):
            with self.assertRaises(ValueError):DirectPermanentTargetSpec.from_target_schema({**spec.to_target_schema(),**fields})


class MixedPermanentTargetRuntimeTests(unittest.TestCase):
    use_selected_catalog = SelectedCatalogFixture.use_selected_catalog
    register_fixture_cards_on_add=True
    session=native.LifeGainProhibitionRuntimeTests.session
    add=native.LifeGainProhibitionRuntimeTests.add
    prepare=native.LifeGainProhibitionRuntimeTests.prepare
    checkpoint=native.LifeGainProhibitionRuntimeTests.checkpoint
    resolve=native.LifeGainProhibitionRuntimeTests.resolve
    replay=native.LifeGainProhibitionRuntimeTests.replay
    private_replay=native.LifeGainProhibitionRuntimeTests.private_replay
    priority=native.LifeGainProhibitionRuntimeTests.priority
    actions=native.LifeGainProhibitionRuntimeTests.actions
    reject=native.LifeGainProhibitionRuntimeTests.reject
    binding=native.LifeGainProhibitionRuntimeTests.binding
    activation_command=native.LifeGainProhibitionRuntimeTests.activation_command
    activate=native.LifeGainProhibitionRuntimeTests.activate
    resume=native.LifeGainProhibitionRuntimeTests.resume
    settle=native.LifeGainProhibitionRuntimeTests.settle
    advance=native.LifeGainProhibitionRuntimeTests.advance

    @classmethod
    def setUpClass(cls):
        cls.temp=tempfile.TemporaryDirectory();path=Path(cls.temp.name)/'mixed-permanent-targets.sqlite3'
        mixed, _ = verified_original_fixture(
            ROOT/'tests/fixtures/mixed-permanent-target-cards.json', path.parent, 'Focus Fire',
            '6c4514be-fda7-45e8-83fe-04d49e2b932c', keep_support=True,
        )
        basics = write_fixture_card_subset(
            ROOT/'tests/fixtures', path.parent, 'query-bounded-library-search-cards.json', {'Plains', 'Island'},
        )
        build_fixture_database([ROOT/'tests/fixtures/bound-effect-program-cards.json',
            mixed, basics,
            ROOT/'tests/fixtures/spell-enchanted-target.json',
            ROOT/'tests/fixtures/color-pair-removal.json'],path)
        finish_bound_native_database(cls, path, deck_name='Mixed permanent target alternatives')

    tearDownClass = native_database_teardown(temporary_attribute='temp')

    def fixture(self,seed,name):
        s=self.session(seed);source=self.add(s.engine,name,zone='hand')
        private=self.add(s.engine,'Generic Bound Growth',seat='C',zone='hand')
        return s,source,private

    def pay_cast(self,s,source,targets=(),*,payment,seat='A',**fields):
        self.priority(s,seat)
        row=next((r for r in self.actions(s,seat) if r['id']=='cast:'+source.ref),None)
        self.assertIsNotNone(row,source.printed_name)
        self.assertTrue(self.binding(s,source)['strict_capability_ready'])
        command=dict(action_id=row['id'],targets=list(targets),pay='manual',payment=payment,**fields)
        self.reject(s,command,seat='D' if seat!='D' else 'C')
        result=s.act('pilot:'+seat,command);self.assertTrue(result.ok,result.summary)

    def private_draws(self,s,before,*,seat='A'):
        drawn=set(s.state.players[seat].zones['hand'])-before
        for oid in drawn:
            for other in 'ABCD':
                if other!=seat:self.assertNotIn(s.state.cards[oid].ref,json.dumps(s.packet('pilot:'+other,full=True)))
        return drawn

    def crew_vehicle(self, s, vehicle, pilot, *, seat='A'):
        self.priority(s, seat)
        vehicle = s.state.cards[vehicle.object_id]
        pilot = s.state.cards[pilot.object_id]
        ability, = [ability for ability in s.engine._activated_abilities(vehicle)
            if ability.crew_threshold is not None]
        action_id = f'activate:{vehicle.ref}:{ability.ability_id}'
        self.assertTrue(any(row['id'] == action_id for row in
            s.packet('pilot:' + seat, full=True)['decision']['ctx']['legal']['actions']))
        command = {'action_id': action_id, 'cost_cards': [pilot.ref], 'pay': 'auto'}
        self.reject(s, command, seat='D')
        accepted = scenario.accepted_action(self, s.act, 'pilot:' + seat, command)
        self.assertTrue(s.state.cards[pilot.object_id].tapped)
        self.assertIsNone(self.settle(s))
        self.assertIn('creature', s.engine._type_parts(s.engine._effective_card_data(
            s.state.cards[vehicle.object_id])['type_line'])[0])

    def test_color_pair_removal_resolves_its_followup_only_with_a_legal_target(self):
        # CR 115.1a and 608.2b. Check the color on either permanent type.
        cases = (
            ("Noxious Grasp", "Grizzly Bears", "B", "graveyard", None),
            ("Terminal Criticism", "Nahiri, the Unforgiving", "B", "graveyard", None),
            ("Devout Decree", "Fire Nation Engineer", "W", "exile", "bottom"),
            ("Refute Destiny", "Grizzly Bears", "W", "exile", "graveyard"),
            ("Atraxa's Fall", "Geist of the Moors", "G", "graveyard", None),
        )
        for index, (name, victim, color, zone, choice) in enumerate(cases):
            with self.subTest(name=name):
                s, spell, private = self.fixture(595390 + index, name)
                target = self.add(s.engine, victim, seat="B")
                if victim == "Nahiri, the Unforgiving":
                    target.counters["loyalty"] = 5
                wrong = self.add(s.engine, "Grizzly Bears" if color == "G" else "Sol Ring", seat="D")
                payment = {"C": 1, color: 1}
                scenario.prepare_checkpoint(self, s, mana=payment)
                life = s.state.players["A"].life
                top = s.state.players["A"].zones["library"][-1]
                self.reject(s, {"action_id": "cast:" + spell.ref, "targets": [wrong.ref], "pay": "auto"})
                self.pay_cast(s, spell, [target.ref], payment=payment)
                pending = self.settle(s)
                if choice:
                    self.assertEqual("semantic.choice", pending.kind)
                    s = self.resume(s)
                    for seat in ("B", "C", "D"):
                        self.assertIsNone(s.packet("pilot:" + seat, full=True)["decision"])
                    answer = scenario.accepted_action(self, s.act, "pilot:A", {"action_id": "choose",
                                               "cards": {"top": [], choice: [s.state.cards[top].ref]}})
                    if choice == "bottom":
                        self.assertEqual(top, s.state.players["A"].zones["library"][0])
                    else:
                        self.assertEqual("graveyard", s.state.cards[top].zone)
                    pending = self.settle(s)
                self.assertIsNone(pending)
                self.assertEqual(zone, s.state.cards[target.object_id].zone)
                self.assertEqual(life + int(color == "B"), s.state.players["A"].life)
                self.private_replay(s, private)

    def test_color_pair_illegal_target_stops_life_gain(self):
        s, spell, private = self.fixture(595399, "Noxious Grasp")
        target = self.add(s.engine, "Grizzly Bears", seat="B")
        reply = self.add(s.engine, "Unsummon", seat="B", zone="hand")
        self.prepare(s, mana={"C": 1, "B": 1})
        s.state.players["B"].mana_pool["U"] = 1
        self.checkpoint(s)
        life = s.state.players["A"].life
        self.pay_cast(s, spell, [target.ref], payment={"C": 1, "B": 1})
        self.pay_cast(s, reply, [target.ref], payment={"U": 1}, seat="B")
        self.assertIsNone(self.settle(s))
        self.assertEqual("hand", s.state.cards[target.object_id].zone)
        self.assertEqual(life, s.state.players["A"].life)
        self.private_replay(s, private)

    def test_loyalty_activations_require_the_printed_planeswalker_subtype(self):
        for index, (name, color, planeswalker, other) in enumerate((
            ("Gideon's Company", "W", "Gideon, Ally of Zendikar", "Jace Beleren"),
            ("Jace's Projection", "U", "Jace Beleren", "Gideon, Ally of Zendikar"),
        )):
            with self.subTest(name=name):
                game = self.session(595325 + index)
                source = self.add(game.engine, name)
                target = self.add(game.engine, planeswalker, seat="B")
                wrong = self.add(game.engine, other)
                target.counters["loyalty"] = wrong.counters["loyalty"] = 3
                self.assertTrue(self.binding(game, source)["strict_capability_ready"])
                scenario.prepare_checkpoint(self, game, mana={"C": 3, color: 1})
                action, = [r for r in self.actions(game) if r["id"].startswith("activate:" + source.ref + ":")]
                command = {"action_id": action["id"], "pay": "auto"}
                self.reject(game, {**command, "targets": [wrong.ref]})
                accepted = scenario.accepted_action(self, game.act, "pilot:A", {**command, "targets": [target.ref]})
                self.assertIsNone(self.settle(game))
                self.assertEqual(4, game.state.cards[target.object_id].counters["loyalty"])
                self.assertEqual(3, game.state.cards[wrong.object_id].counters["loyalty"])
                self.replay(game, load=True)

    def test_stat_pair_is_rechecked_after_response_changes_both_stats(self):
        for index, first in enumerate(("Pendelhaven", "Aegis of the Meek")):
            with self.subTest(first=first):
                s = self.session(595330 + index)
                target = self.add(s.engine, "Llanowar Elves", seat="B")
                wrong = self.add(s.engine, "Grizzly Bears", seat="C")
                sources = [self.add(s.engine, name) for name in ("Pendelhaven", "Aegis of the Meek")]
                scenario.prepare_checkpoint(self, s, mana={"C": 1})
                for source in sorted(sources, key=lambda card: card.printed_name != first):
                    self.assertTrue(self.binding(s, source)["strict_capability_ready"])
                    self.priority(s, "A")
                    offer, = [r for r in self.actions(s) if r["id"].startswith("activate:" + source.ref + ":")
                              and r.get("target_schema")]
                    command = {"action_id": offer["id"], "pay": "auto"}
                    self.reject(s, {**command, "targets": [wrong.ref]})
                    accepted = scenario.accepted_action(self, s.act, "pilot:A", {**command, "targets": [target.ref]})
                s = self.resume(s)
                self.assertIsNone(self.settle(s))
                self.assertTrue(all(s.state.cards[c.object_id].tapped for c in sources))
                self.assertEqual((2, 3), tuple(s.engine._numeric_stat(target.object_id, key)
                                               for key in ("power", "toughness")))
                self.replay(s)

    def test_actual_color_alternatives_validate_targets_and_replay_destruction(self):
        for index, (name, victim, wrong, payment) in enumerate((
            ("Stream of Acid", "Forest", "Putrid Goblin", {"C": 2, "B": 2}),
            ("Befoul", "Grizzly Bears", "Putrid Goblin", {"C": 2, "B": 2}),
            ("Purge", "Putrid Goblin", "Sol Ring", {"C": 1, "W": 1}),
            ("Purge", "Memnite", "Grizzly Bears", {"C": 1, "W": 1}),
        )):
            with self.subTest(name=name, victim=victim):
                s, source, private = self.fixture(595320 + index, name)
                target = self.add(s.engine, victim, seat="B")
                if victim == "Putrid Goblin":
                    target.counters["-1/-1"] = 1
                illegal = self.add(s.engine, wrong, seat="D")
                scenario.prepare_checkpoint(self, s, mana=payment)
                self.reject(s, {"action_id": "cast:" + source.ref, "targets": [illegal.ref], "pay": "auto"})
                self.pay_cast(s, source, [target.ref], payment=payment)
                s = self.resume(s)
                self.assertIsNone(self.settle(s))
                self.assertEqual("graveyard", s.state.cards[target.object_id].zone)
                self.assertEqual("battlefield", s.state.cards[illegal.object_id].zone)
                self.private_replay(s, private)

    def test_power_qualified_creature_union_handles_low_power_artifacts_and_current_power(self):
        for index, (spell_name, cost, destination) in enumerate((
            ("Exorcise", {"C": 1, "W": 1}, "exile"),
            ("Make Your Move", {"C": 2, "W": 1}, "graveyard"),
        )):
            for valid in ("Sol Ring", "Grizzly Bears"):
                with self.subTest(name=spell_name, valid=valid):
                    s, source, private = self.fixture(595380 + index, spell_name)
                    target = self.add(s.engine, valid, seat="D")
                    if valid == "Grizzly Bears":
                        target.counters["+1/+1"] = 2
                    small = self.add(s.engine, "Grizzly Bears", ref="below-threshold", seat="B")
                    small.counters["+1/+1"] = 1
                    scenario.prepare_checkpoint(self, s, mana=cost)
                    self.reject(s, {"action_id": "cast:" + source.ref, "targets": [small.ref], "pay": "auto"})
                    self.pay_cast(s, source, [target.ref], payment=cost)
                    s = self.resume(s)
                    self.assertIsNone(self.settle(s))
                    self.assertEqual(destination, s.state.cards[target.object_id].zone)
                    self.assertEqual("battlefield", s.state.cards[small.object_id].zone)
                    self.private_replay(s, private)

    def test_actual_enchanted_target_spells_require_current_aura_status(self):
        # CR 303.4b and 608.2b. An Aura enchants the object it is attached to.
        for i, (name, cost, destination) in enumerate((
            ("Cut the Earthly Bond", {"U": 1}, "hand"),
            ("Venomous Vines", {"C": 2, "G": 2}, "graveyard"),
            ("Brainspoil", {"C": 3, "B": 2}, "graveyard"),
        )):
            with self.subTest(name=name):
                s, source, private = self.fixture(595370 + i, name)
                attached = self.add(s.engine, "Grizzly Bears", seat="B", ref="enchanted-bear")
                bare = self.add(s.engine, "Grizzly Bears", seat="B", ref="bare-bear")
                aura = self.add(s.engine, "Pacifism")
                attach_objects(s.state.cards, aura, attached, source_timestamp=s.engine._next_zone_timestamp())
                target, other = (bare, attached) if name == "Brainspoil" else (attached, bare)
                scenario.prepare_checkpoint(self, s, mana=cost)
                row = next(r for r in self.actions(s, "A") if r["id"] == "cast:" + source.ref)
                self.assertIn(target.ref, row["target_schema"]["legal_refs"])
                self.assertNotIn(other.ref, row["target_schema"]["legal_refs"])
                self.reject(s, dict(action_id=row["id"], targets=[other.ref], pay="manual", payment=cost))
                self.pay_cast(s, source, [target.ref], payment=cost)
                s = self.resume(s)
                self.assertIsNone(self.settle(s))
                self.assertEqual(destination, s.state.cards[target.object_id].zone)
                self.assertEqual("battlefield", s.state.cards[other.object_id].zone)
                self.assertEqual("battlefield" if name == "Brainspoil" else "graveyard",
                                 s.state.cards[aura.object_id].zone)
                self.private_replay(s, private)

    def test_actual_enchanted_target_is_illegal_after_disenchant(self):
        s, source, private = self.fixture(595374, "Cut the Earthly Bond")
        target = self.add(s.engine, "Grizzly Bears", seat="B")
        aura = self.add(s.engine, "Pacifism")
        attach_objects(s.state.cards, aura, target, source_timestamp=s.engine._next_zone_timestamp())
        reply = self.add(s.engine, "Disenchant", seat="B", zone="hand")
        self.prepare(s, mana={"U": 1})
        s.state.players["B"].mana_pool.update({"C": 1, "W": 1})
        self.checkpoint(s)
        self.pay_cast(s, source, [target.ref], payment={"U": 1})
        self.pay_cast(s, reply, [aura.ref], payment={"C": 1, "W": 1}, seat="B")
        s = self.resume(s)
        self.assertIsNone(self.settle(s))
        self.assertEqual("graveyard", s.state.cards[aura.object_id].zone)
        self.assertEqual("battlefield", s.state.cards[target.object_id].zone)
        self.assertTrue(any(e.code == "target.illegal" and e.details.get("target") == target.ref
                            for e in s.state.events))
        self.private_replay(s, private)

    def test_paid_destruction_and_exile_originals_keep_each_branch_and_reject_plain_artifacts(self):
        cases=(('Daring Demolition','Sky Skiff',{'C':2,'B':2},'graveyard'),
            ('Spin Out','Geist of the Moors',{'C':1,'B':2},'graveyard'),
            ('Gravkill','Generic Mixed Target Spacecraft',{'C':3,'B':1},'exile'),
            ('Urgent Exorcism','Geist of the Moors',{'C':1,'W':1},'graveyard'),
            ('Urgent Exorcism','Pacifism',{'C':1,'W':1},'graveyard'))
        for i,(name,target_name,payment,destination) in enumerate(cases):
            with self.subTest(name=name,target=target_name):
                s,source,private=self.fixture(595100+i,name)
                target=self.add(s.engine,target_name,seat='B');wrong=self.add(s.engine,'Sol Ring',seat='B')
                if target_name=='Pacifism':
                    creature=self.add(s.engine,'Geist of the Moors',seat='B')
                    target.attached_to=creature.object_id;creature.attachments.append(target.object_id)
                self.assertTrue(self.binding(s,target)['strict_capability_ready'])
                self.prepare(s,mana=payment);self.checkpoint(s)
                self.reject(s,dict(action_id='cast:'+source.ref,targets=[wrong.ref],pay='manual',payment=payment))
                self.pay_cast(s,source,[target.ref],payment=payment)
                s=self.resume(s);self.assertIsNone(self.settle(s))
                self.assertEqual(destination,s.state.cards[target.object_id].zone)
                self.assertEqual('battlefield',s.state.cards[wrong.object_id].zone)
                self.assertEqual('graveyard',s.state.cards[source.object_id].zone)
                self.private_replay(s,private)

    def test_embrace_oblivion_pays_actual_sacrifice_only_for_a_legal_union_target(self):
        s,source,private=self.fixture(595110,'Embrace Oblivion')
        cost=self.add(s.engine,'Sol Ring');target=self.add(s.engine,'Generic Mixed Target Spacecraft',seat='B')
        self.prepare(s,mana={'B':1});self.checkpoint(s)
        self.reject(s,dict(action_id='cast:'+source.ref,targets=[cost.ref],pay='manual',payment={'B':1},sacrifice_cards=[cost.ref]))
        self.pay_cast(s,source,[target.ref],payment={'B':1},sacrifice_cards=[cost.ref])
        self.assertEqual('graveyard',s.state.cards[cost.object_id].zone)
        s=self.resume(s);self.assertIsNone(self.settle(s))
        self.assertEqual('graveyard',s.state.cards[target.object_id].zone)
        self.assertEqual('graveyard',s.state.cards[source.object_id].zone)
        self.private_replay(s,private)

    def test_road_rage_declares_union_authority_and_counts_at_resolution(self):
        s, rage, private = self.fixture(595190, "Road Rage")
        mount = self.add(s.engine, "Generic Bound Body", ref="road-rage-mount")
        mount.annotations["copy_overrides"] = {"type_line": "Creature — Mount"}
        opposing = self.add(s.engine, "Generic Bound Body", seat="B", ref="opposing-mount")
        opposing.annotations["copy_overrides"] = {"type_line": "Creature — Mount"}
        vehicle = self.add(s.engine, "Cultivator's Caravan")
        dual = self.add(s.engine, "Cultivator's Caravan", ref="road-rage-dual-subtype")
        dual.annotations["copy_overrides"] = {"type_line": "Artifact Creature — Mount Vehicle"}
        self.add(s.engine, "Sol Ring")
        target = self.add(s.engine, "Generic Bound Body", seat="B", ref="road-rage-target")
        target.counters["+1/+1"] = 6
        bounce = self.add(s.engine, "Unsummon", seat="B", zone="hand")
        bound = self.binding(s, rage)
        self.assertTrue(bound["strict_capability_ready"], bound["blockers"])
        ability, = bound["ability_bindings"]
        self.assertIn("state_query.permanent.receiver_union", ability["declared_capabilities"])

        self.prepare(s, mana={"R": 1})
        s.state.players["B"].mana_pool["U"] = 1
        self.checkpoint(s)
        self.reject(s, {"action_id": f"cast:{rage.ref}", "targets": [vehicle.ref],
            "pay": "manual", "payment": {"R": 1}})
        self.pay_cast(s, rage, [target.ref], payment={"R": 1})
        self.pay_cast(s, bounce, [mount.ref], payment={"U": 1}, seat="B")
        self.assertIsNone(self.settle(s))
        self.assertEqual("hand", s.state.cards[mount.object_id].zone)
        self.assertEqual(4, s.state.cards[target.object_id].marked_damage)
        self.private_replay(s, private)

    def test_spacecraft_union_requires_a_closed_count_and_combat_target(self):
        from quorune.compiler.query_characteristic_templates import query_characteristic_value

        assert_selected_card_matches_fixture(self, "Focus Fire")
        self.use_selected_catalog()
        card = self.db.lookup("Focus Fire", fuzzy=False)
        self.assertEqual(("6c4514be-fda7-45e8-83fe-04d49e2b932c", "{W}", "Instant"),
                         (card.oracle_id, card.mana_cost, card.type_line))
        self.assertEqual(2, len(tuple(self.db.rulings(card))))
        for profile in ("traditional", "commander_review"):
            ir = compile_oracle_card(card, capability_registry=self.registry, capability_profile=profile)
            self.assertEqual("exact", ir.status, ir.material_residuals)
            node, = ir.faces[0].nodes
            self.assertEqual(card.oracle_text, card.oracle_text[node.span.start:node.span.end])
            self.assertEqual("attacking_or_blocking", node.target_schema["combat_state"])
            self.assertIn("state_query.permanent.receiver_union", node.capability_dependencies)
            self.assertEqual("damage", node.effects[0]["op"])

        quantity = query_characteristic_value(
            "2 plus the number of creatures and/or Spacecraft you control", source_name="Union witness")
        self.assertEqual(2, quantity.offset)
        creature, spacecraft = quantity.query.any_of
        self.assertEqual(("creature",), creature.types_all)
        self.assertEqual((("artifact",), ("spacecraft",)), (spacecraft.types_all, spacecraft.subtypes_all))
        for old, new in (("Focus Fire deals", "Unrelated source deals"),
                         ("and/or Spacecraft", "and/or Spacecraft with flying"),
                         ("you control", "in your hand")):
            with self.subTest(change=new):
                changed = replace(card, oracle_text=card.oracle_text.replace(old, new))
                self.assertNotEqual("exact", compile_oracle_card(
                    changed, capability_registry=self.registry, capability_profile="commander_review").status)
        with patch("quorune.compiler.receiver_union_queries.characteristic_quantity_union", return_value=None):
            self.assertNotEqual("exact", compile_oracle_card(
                card, capability_registry=self.registry, capability_profile="commander_review").status)

    def test_spacecraft_union_live_damage_to_attacker_or_blocker_and_lost_target(self):
        self.use_selected_catalog()
        for index, case in enumerate(("attacker", "blocker", "lost", "empty")):
            with self.subTest(case=case):
                s = self.session(595250 + index)
                self.assertIs(s.engine.card_db, self.db)
                caster = "B" if case == "empty" else "A"
                spell = self.add(s.engine, "Focus Fire", seat=caster, zone="hand")
                private = self.add(s.engine, "Unsummon", seat="C", zone="hand", ref="union-private")
                plains = self.add(s.engine, "Plains", seat=caster)
                attacker = self.add(s.engine, "Grizzly Bears", ref="union-attacker")
                attacker.counters["+1/+1"] = 4
                attacker.acquired_control_turn_count = -1
                bystander = self.add(s.engine, "Grizzly Bears", ref="union-bystander")
                craft = self.add(s.engine, "Sol Ring", ref="union-artifact")
                craft.annotations["copy_overrides"] = {"type_line": "Artifact — Spacecraft"}
                dual = self.add(s.engine, "Grizzly Bears", ref="union-dual")
                dual.annotations["copy_overrides"] = {"type_line": "Artifact Creature — Spacecraft"}
                self.add(s.engine, "Sol Ring", ref="union-ordinary-artifact")
                if case != "empty":
                    blocker = self.add(s.engine, "Grizzly Bears", seat="B", ref="union-blocker")
                    blocker.counters["+1/+1"] = 4
                    opposing = self.add(s.engine, "Sol Ring", seat="B", ref="union-opposing")
                    opposing.annotations["copy_overrides"] = {"type_line": "Artifact — Spacecraft"}
                    bounce = self.add(s.engine, "Unsummon", seat="B", zone="hand")
                    island = self.add(s.engine, "Island", seat="B")
                target = blocker if case == "blocker" else attacker
                bound = self.binding(s, spell)
                self.assertTrue(bound["strict_capability_ready"], bound["blockers"])
                self.assertEqual("capability_closed", bound["trust_basis"])
                ability, = bound["ability_bindings"]
                self.assertIn("state_query.permanent.receiver_union", ability["declared_capabilities"])
                self.prepare(s, mana={})
                self.checkpoint(s)
                self.reject(s, {"action_id": "cast:" + spell.ref, "targets": [attacker.ref], "pay": "auto"}, seat=caster)
                self.advance(s, lambda game: getattr(game.state.pending_decision, "kind", None) == "combat.attackers")
                scenario.accepted_action(self, s.act, "pilot:A", {"action_id": "attack", "atk": {attacker.ref: "B"}})
                if case == "blocker":
                    self.advance(s, lambda game: getattr(game.state.pending_decision, "kind", None) == "combat.blockers")
                    scenario.accepted_action(self, s.act, "pilot:B", {"action_id": "block", "blocks": {blocker.ref: attacker.ref}})
                self.activate(s, plains, seat=caster)
                for invalid in (bystander.ref, craft.ref, "B"):
                    self.reject(s, {"action_id": "cast:" + spell.ref, "targets": [invalid],
                                    "pay": "manual", "payment": {"W": 1}}, seat=caster)
                self.pay_cast(s, spell, [target.ref], payment={"W": 1}, seat=caster)
                self.assertEqual(0, s.state.players[caster].mana_pool.get("W", 0))
                self.assertEqual(0, s.state.cards[target.object_id].marked_damage)
                if case != "empty":
                    self.activate(s, island, seat="B")
                    response_target = target if case == "lost" else bystander
                    self.pay_cast(s, bounce, [response_target.ref], payment={"U": 1}, seat="B")
                s = self.resume(s)
                self.assertIs(s.engine.card_db, self.db)
                self.assertIsNone(self.settle(s))
                if case != "empty":
                    self.assertEqual("hand", s.state.cards[response_target.object_id].zone)
                # The live union after Unsummon consists of the attacker, the artifact
                # Spacecraft and the creature Spacecraft. The dual member counts once.
                expected = {"lost": 0, "empty": 2, "attacker": 5, "blocker": 5}[case]
                self.assertEqual(expected, s.state.cards[target.object_id].marked_damage)
                self.assertEqual("graveyard", s.state.cards[spell.object_id].zone)
                restored = self.private_replay(s, private)
                self.assertIs(restored.engine.card_db, self.db)

    def test_roadside_uses_actual_target_discount_and_keeps_private_draw(self):
        for i,cheap in enumerate((False,True)):
            with self.subTest(cheap=cheap):
                s,source,private=self.fixture(595120+i,'Roadside Blowout')
                target=self.add(s.engine,'Llanowar Elves' if cheap else 'Sky Skiff',seat='B')
                wrong=self.add(s.engine,'Sol Ring',seat='B')
                payment={'U':1} if cheap else {'C':2,'U':1}
                self.prepare(s,mana=payment);self.checkpoint(s)
                self.reject(s,dict(action_id='cast:'+source.ref,targets=[wrong.ref],pay='manual',payment=payment))
                if not cheap:self.reject(s,dict(action_id='cast:'+source.ref,targets=[target.ref],pay='manual',payment={'U':1}))
                self.pay_cast(s,source,[target.ref],payment=payment)
                before=set(s.state.players['A'].zones['hand'])
                s=self.resume(s);self.assertIsNone(self.settle(s))
                self.assertEqual('hand',s.state.cards[target.object_id].zone)
                self.assertEqual(1,len(self.private_draws(s,before)))
                self.assertEqual(0,s.state.players['A'].mana_pool['U'])
                self.private_replay(s,private)

    def test_actual_type_change_invalidates_both_branches_and_skips_roadside_draw(self):
        s,source,private=self.fixture(595130,'Roadside Blowout')
        target=self.add(s.engine,'Sky Skiff',seat='B')
        self.add(s.engine,'Vedalken Orrery',seat='B');change=self.add(s.engine,'Song of the Dryads',seat='B',zone='hand')
        s.state.players['B'].mana_pool.update({'C':2,'G':1})
        self.prepare(s,mana={'C':2,'U':1});self.checkpoint(s)
        self.pay_cast(s,source,[target.ref],payment={'C':2,'U':1})
        before=set(s.state.players['A'].zones['hand'])
        self.pay_cast(s,change,[target.ref],payment={'C':2,'G':1},seat='B')
        s=self.resume(s);self.assertIsNone(self.settle(s))
        self.assertEqual('battlefield',s.state.cards[target.object_id].zone)
        self.assertEqual(before,set(s.state.players['A'].zones['hand']))
        self.assertEqual({'land'},s.engine._type_parts(s.engine._effective_card_data(s.state.cards[target.object_id])['type_line'])[0])
        self.assertEqual('graveyard',s.state.cards[source.object_id].zone)
        self.private_replay(s,private)

    def test_suit_up_animates_the_noncreature_vehicle_and_draws_privately(self):
        s,source,private=self.fixture(595140,'Suit Up')
        target=self.add(s.engine,'Sky Skiff')
        self.prepare(s,mana={'C':2,'U':1});self.checkpoint(s)
        self.pay_cast(s,source,[target.ref],payment={'C':2,'U':1})
        before=set(s.state.players['A'].zones['hand'])
        s=self.resume(s);self.assertIsNone(self.settle(s))
        card=s.state.cards[target.object_id]
        types,subtypes,_=s.engine._type_parts(s.engine._effective_card_data(card)['type_line'])
        self.assertTrue({'artifact','creature'}<=types);self.assertIn('vehicle',subtypes)
        self.assertEqual((4,5),tuple(s.engine._numeric_stat(card.object_id,key) for key in ('power','toughness')))
        self.assertEqual(1,len(self.private_draws(s,before)))
        self.private_replay(s,private)

    def test_light_the_way_keeps_counter_untap_and_return_modes(self):
        for i,mode in enumerate(('mode_1','mode_2')):
            with self.subTest(mode=mode):
                s,source,private=self.fixture(595150+i,'Light the Way')
                target=self.add(s.engine,'Sky Skiff');target.tapped=True
                self.prepare(s,mana={'W':1});self.checkpoint(s)
                self.pay_cast(s,source,[target.ref],payment={'W':1},modes=[mode])
                s=self.resume(s);self.assertIsNone(self.settle(s))
                card=s.state.cards[target.object_id]
                if i:self.assertEqual('hand',card.zone)
                else:
                    self.assertEqual('battlefield',card.zone);self.assertFalse(card.tapped)
                    self.assertEqual(1,card.counters.get('+1/+1',0))
                self.private_replay(s,private)

    def test_actual_entry_grants_accept_noncreature_vehicles_and_keep_shared_scope(self):
        cases=(('Lotusguard Disciple',{'C':2,'W':1}),
            ("Captain America's Motorcycle",{'C':1,'R':1}),('Fang Guardian',{'C':3,'G':1}))
        for i,(name,payment) in enumerate(cases):
            with self.subTest(name=name):
                s,source,private=self.fixture(595160+i,name)
                target=self.add(s.engine,'Sky Skiff');wrong=self.add(s.engine,'Sol Ring')
                pilot=self.add(s.engine,'Generic Bound Body',ref='union-grant-crew-pilot')
                self.prepare(s,mana=payment);self.checkpoint(s)
                self.pay_cast(s,source,payment=payment)
                decision=self.resolve(s);self.assertEqual('semantic.target',decision.kind)
                self.reject(s,{'action_id':'choose','targets':[wrong.ref]})
                if name=='Fang Guardian':self.reject(s,{'action_id':'choose','targets':[source.ref]})
                s=self.resume(s);self.assertIsNone(self.settle(s,target=target.ref))
                card=s.state.cards[target.object_id]
                self.assertEqual((0,0),tuple(s.engine._numeric_stat(card.object_id,key) for key in ('power','toughness')))
                if name=='Lotusguard Disciple':
                    self.assertTrue({'lifelink','indestructible'}<=s.engine._combat_keywords(card))
                else:
                    self.crew_vehicle(s,target,pilot)
                    expected=(4,3) if i==1 else (4,5)
                    self.assertEqual(expected,tuple(s.engine._numeric_stat(card.object_id,key) for key in ('power','toughness')))
                self.assertEqual('battlefield',s.state.cards[source.object_id].zone)
                self.private_replay(s,private)

    def test_seven_tail_entry_and_actual_death_each_counter_the_same_vehicle_once(self):
        s,source,private=self.fixture(595170,'Seven-Tail Mentor')
        target=self.add(s.engine,'Sky Skiff');removal=self.add(s.engine,'Murder',seat='B',zone='hand')
        s.state.players['B'].mana_pool.update({'C':1,'B':2})
        self.prepare(s,mana={'C':3,'W':1});self.checkpoint(s)
        self.pay_cast(s,source,payment={'C':3,'W':1})
        self.assertIsNone(self.settle(s,target=target.ref))
        self.assertEqual(1,s.state.cards[target.object_id].counters.get('+1/+1',0))
        self.pay_cast(s,removal,[source.ref],payment={'C':1,'B':2},seat='B')
        s=self.resume(s);self.assertIsNone(self.settle(s,target=target.ref))
        self.assertEqual('graveyard',s.state.cards[source.object_id].zone)
        self.assertEqual(2,s.state.cards[target.object_id].counters.get('+1/+1',0))
        self.private_replay(s,private)

    def test_grafted_growth_keeps_aura_land_and_vehicle_trigger_references_distinct(self):
        s,source,private=self.fixture(595180,'Grafted Growth')
        land=self.add(s.engine,'Forest');target=self.add(s.engine,'Sky Skiff')
        self.prepare(s,mana={'C':2,'G':1});self.checkpoint(s)
        self.pay_cast(s,source,[land.ref],payment={'C':2,'G':1})
        s=self.resume(s);self.assertIsNone(self.settle(s,target=target.ref))
        self.assertEqual(land.object_id,s.state.cards[source.object_id].attached_to)
        self.assertEqual(1,s.state.cards[target.object_id].counters.get('+1/+1',0))
        self.assertEqual(0,s.state.cards[land.object_id].counters.get('+1/+1',0))
        self.private_replay(s,private)

    def test_scrap_compactor_keeps_its_two_target_domains_and_sacrificed_ability(self):
        s,source,private=self.fixture(595190,'Scrap Compactor')
        target=self.add(s.engine,'Sky Skiff',seat='B');wrong=self.add(s.engine,'Sol Ring',seat='B')
        self.add(s.engine,'Geist of the Moors',seat='B')
        self.prepare(s,mana={'C':7});self.checkpoint(s)
        self.pay_cast(s,source,payment={'C':1});self.assertIsNone(self.settle(s))
        self.priority(s,'A')
        rows=[r for r in self.actions(s) if r['id'].startswith('activate:'+source.ref+':')]
        damage=next(r for r in rows if 'damage' in json.dumps(r).casefold())
        destroy=next(r for r in rows if 'destroy' in json.dumps(r).casefold())
        self.reject(s,dict(action_id=damage['id'],targets=[target.ref],pay='manual',payment={'C':3}))
        self.reject(s,dict(action_id=destroy['id'],targets=[wrong.ref],pay='manual',payment={'C':6}))
        command=dict(action_id=destroy['id'],targets=[target.ref],pay='manual',payment={'C':6})
        self.reject(s,command,seat='D')
        result=s.act('pilot:A',command);self.assertTrue(result.ok,result.summary)
        self.assertEqual('graveyard',s.state.cards[source.object_id].zone)
        s=self.resume(s);self.assertIsNone(self.settle(s))
        self.assertEqual('graveyard',s.state.cards[target.object_id].zone)
        self.assertEqual('battlefield',s.state.cards[wrong.object_id].zone)
        self.assertEqual(0,s.state.players['A'].mana_pool['C'])
        self.private_replay(s,private)

    def test_actual_cycling_trigger_targets_opposing_vehicle_before_private_draw(self):
        s,source,private=self.fixture(595200,"Howler's Heavy")
        target=self.add(s.engine,'Sky Skiff',seat='B')
        pilot=self.add(s.engine,'Generic Bound Body',seat='B',ref='cycling-vehicle-crew-pilot')
        self.prepare(s,mana={'C':1,'U':1});self.checkpoint(s)
        row=next(r for r in self.actions(s) if r['id'].startswith('activate:'+source.ref+':') and 'draw' in json.dumps(r).casefold())
        command=dict(action_id=row['id'],pay='manual',payment={'C':1,'U':1})
        self.reject(s,command,seat='D')
        result=s.act('pilot:A',command);self.assertTrue(result.ok,result.summary)
        self.assertEqual('graveyard',s.state.cards[source.object_id].zone)
        before=set(s.state.players['A'].zones['hand'])
        s=self.resume(s);self.assertIsNone(self.settle(s,target=target.ref))
        card=s.state.cards[target.object_id]
        self.assertEqual((0,0),tuple(s.engine._numeric_stat(card.object_id,key) for key in ('power','toughness')))
        self.crew_vehicle(s,target,pilot,seat='B')
        self.assertEqual((-1,3),tuple(s.engine._numeric_stat(card.object_id,key) for key in ('power','toughness')))
        self.assertEqual(1,len(self.private_draws(s,before)))
        self.assertEqual('battlefield',card.zone)
        self.private_replay(s,private)

    def test_pride_of_the_road_requires_actual_max_speed_and_expires_its_grant(self):
        for i,increase in enumerate((False,True)):
            with self.subTest(increase=increase):
                s,source,private=self.fixture(595210+i,'Pride of the Road')
                target=self.add(s.engine,'Sky Skiff');wrong=self.add(s.engine,'Sol Ring')
                damage=self.add(s.engine,'Shock',zone='hand');s.state.players['A'].stats['speed']=3
                self.prepare(s,mana={'C':3,'W':1,'R':1});self.checkpoint(s)
                self.pay_cast(s,source,payment={'C':3,'W':1});self.assertIsNone(self.settle(s))
                self.assertEqual(3,s.state.players['A'].stats['speed'])
                if increase:
                    self.pay_cast(s,damage,['B'],payment={'R':1});self.assertIsNone(self.settle(s))
                    self.assertEqual(4,s.state.players['A'].stats['speed'])
                self.advance(s,lambda x:getattr(x.state.pending_decision,'kind',None) in {'semantic.target','combat.attackers'})
                if increase:
                    self.assertEqual('semantic.target',s.state.pending_decision.kind)
                    self.reject(s,{'action_id':'choose','targets':[wrong.ref]})
                    s=self.resume(s);self.assertIsNone(self.settle(s,target=target.ref))
                else:self.assertEqual('combat.attackers',s.state.pending_decision.kind)
                keywords=s.engine._combat_keywords(s.state.cards[target.object_id])
                self.assertEqual(increase,any(k.replace('_',' ')=='double strike' for k in keywords))
                self.advance(s,lambda x:x.state.active_player=='B')
                self.assertFalse(any(k.replace('_',' ')=='double strike' for k in s.engine._combat_keywords(s.state.cards[target.object_id])))
                self.private_replay(s,private)

    def test_fire_nation_engineer_uses_actual_attack_history_and_excludes_itself(self):
        for i,attacked in enumerate((False,True)):
            with self.subTest(attacked=attacked):
                s,source,private=self.fixture(595220+i,'Fire Nation Engineer')
                target=self.add(s.engine,'Sky Skiff');attacker=self.add(s.engine,'Memnite')
                attacker.acquired_control_turn_count=-1
                self.prepare(s,mana={'C':2,'B':1});self.checkpoint(s)
                self.pay_cast(s,source,payment={'C':2,'B':1});self.assertIsNone(self.settle(s))
                self.advance(s,lambda x:getattr(x.state.pending_decision,'kind',None)=='combat.attackers')
                command={'action_id':'attack','atk':{attacker.ref:'B'} if attacked else {}}
                self.reject(s,command,seat='D')
                result=s.act('pilot:A',command);self.assertTrue(result.ok,result.summary)
                self.advance(s,lambda x:getattr(x.state.pending_decision,'kind',None)=='semantic.target' or x.state.active_player=='B')
                if attacked:
                    self.assertEqual('semantic.target',s.state.pending_decision.kind)
                    self.reject(s,{'action_id':'choose','targets':[source.ref]})
                    s=self.resume(s);self.assertIsNone(self.settle(s,target=target.ref))
                    self.assertEqual(39,s.state.players['B'].life)
                else:self.assertEqual('B',s.state.active_player)
                self.assertEqual(1 if attacked else 0,s.state.cards[target.object_id].counters.get('+1/+1',0))
                self.assertEqual(0,s.state.cards[source.object_id].counters.get('+1/+1',0))
                self.private_replay(s,private)

    def test_perilous_snare_keeps_entry_exile_and_max_speed_vehicle_activation(self):
        s,source,private=self.fixture(595230,'Perilous Snare')
        target=self.add(s.engine,'Sky Skiff');opposing=self.add(s.engine,'Sky Skiff',seat='B',ref='opposing-skiff')
        victim=self.add(s.engine,'Sol Ring',seat='B');damage=self.add(s.engine,'Shock',zone='hand')
        bounce=self.add(s.engine,'Boomerang',seat='B',zone='hand');s.state.players['B'].mana_pool['U']=2
        s.state.players['A'].stats['speed']=3
        self.prepare(s,mana={'C':2,'W':1,'R':1});self.checkpoint(s)
        self.pay_cast(s,source,payment={'C':2,'W':1});self.assertIsNone(self.settle(s,target=victim.ref))
        self.assertEqual('exile',s.state.cards[victim.object_id].zone)
        self.priority(s,'A')
        self.assertFalse(any(r['id'].startswith('activate:'+source.ref+':') for r in self.actions(s)))
        self.pay_cast(s,damage,['B'],payment={'R':1});self.assertIsNone(self.settle(s))
        self.assertEqual(4,s.state.players['A'].stats['speed'])
        self.priority(s,'A');row=next(r for r in self.actions(s) if r['id'].startswith('activate:'+source.ref+':'))
        self.reject(s,dict(action_id=row['id'],targets=[opposing.ref],pay='auto'))
        command=dict(action_id=row['id'],targets=[target.ref],pay='auto')
        self.reject(s,command,seat='D');result=s.act('pilot:A',command);self.assertTrue(result.ok,result.summary)
        self.pay_cast(s,bounce,[source.ref],payment={'U':2},seat='B')
        s=self.resume(s);self.assertIsNone(self.settle(s))
        self.assertEqual(1,s.state.cards[target.object_id].counters.get('+1/+1',0))
        self.assertEqual('hand',s.state.cards[source.object_id].zone)
        self.assertEqual('battlefield',s.state.cards[victim.object_id].zone)
        self.assertEqual('B',s.state.cards[victim.object_id].controller)
        self.assertEqual(4,s.state.players['A'].stats['speed'])
        self.private_replay(s,private)

    def test_mixed_target_authority_withdrawals_are_specific_canonical_blocks(self):
        from copy import deepcopy
        from capability_evidence_support import build_verified_capability_registry
        from quorune.rules.evidence_storage import read_evidence_document
        from scripts.update_capability_evidence import discover_tests
        raw=read_capability_registry_document(ROOT/'quorune/rules/capability-registry.json')
        declarations=read_evidence_document(ROOT/'platform/capability-evidence-declarations.json')
        tests=set(discover_tests(ROOT).values())
        names=('Roadside Blowout','Embrace Oblivion','Lotusguard Disciple','Gravkill',"Captain America's Motorcycle",
            'Fang Guardian','Suit Up','Pride of the Road','Urgent Exorcism','Seven-Tail Mentor','Scrap Compactor',
            'Light the Way',"Howler's Heavy",'Daring Demolition','Fire Nation Engineer','Spin Out','Grafted Growth','Perilous Snare')
        for cap in ('target.permanent.characteristic_predicate','target.revalidate_resolution'):
            changed=deepcopy(raw)
            next(row for row in changed['capabilities'] if row['id']==cap).update(status='blocked',
                blockers=['withdrawn mixed permanent target authority'],dependency_fail_closed_status='not_run')
            registry = build_verified_capability_registry(changed, declaration_source=declarations, discovered_test_ids=tests)
            for name in names:
                ir=compile_oracle_card(self.db.lookup(name),capability_registry=registry,capability_profile='commander_review')
                blockers=[b for residual in ir.material_residuals for b in residual.blockers]
                self.assertTrue(any('status:'+cap+':blocked' in b for b in blockers),(name,blockers))
                self.assertFalse(any('evidence_index:unverified' in b for b in blockers),(name,blockers))


if __name__=='__main__':unittest.main()
