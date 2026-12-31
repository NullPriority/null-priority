"""CR701.8/608.2h/903.3: fixed qualified simultaneous destruction sets."""
import scenario_protocol_fixture as scenario
from quorune.rules.capabilities import read_capability_registry_document
import unittest
from quorune.compiler.destruction_templates import fixed_affected_permanent_query,mass_destruction_effect_template
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import load_default_capability_registry
from test_qualified_zone_event_queries import query_record
from dataclasses import replace


WINDS_TEXT = "Destroy all creatures that aren't enchanted. They can't be regenerated."
ENTERED_THIS_TURN_TEXT = "Destroy all creatures that entered this turn."


class QualifiedDestructionCompilerTests(unittest.TestCase):
    def test_flying_anchor_is_the_only_target_of_the_simultaneous_equipment_set(self):
        from quorune.compiler.attached_destruction_sets import attached_destruction_set_template
        from quorune.rules.destruction_regeneration_capability_shapes import mass_destruction_node_capabilities

        text = "Destroy target creature with flying and all Equipment attached to that creature."
        _, (effect,), schema, mechanics = mass_destruction_effect_template(text).compiled()
        self.assertEqual({"zones": ["battlefield"], "categories": ["permanent"], "count": 1,
                          "types_all": ["creature"], "keywords_all": ["flying"]}, schema)
        self.assertEqual("destroy_all", effect["op"])
        self.assertEqual("flying_creature_and_equipment", effect["set"]["scope"])
        self.assertEqual("$target.0", effect["set"]["target_ref"])
        caps = mass_destruction_node_capabilities(effects=(effect,), target_schema=schema, mechanic_ids=mechanics)
        self.assertIn("permanent.destroy.attached_set", caps)
        self.assertIn("target.revalidate_resolution", caps)
        for malformed, target in (
            ({**effect, "source": "$target.0"}, schema),
            ({**effect, "set": {**effect["set"], "target_ref": "$target.1"}}, schema),
            (effect, {key: value for key, value in schema.items() if key != "keywords_all"}),
            (effect, {**schema, "keywords_all": ["reach"]}),
            (effect, {**schema, "count": True}),
            (effect, {**schema, "count": 1.0}),
            (effect, {**schema, "count": 2}),
        ):
            with self.subTest(effect=malformed, target=target):
                self.assertEqual((), mass_destruction_node_capabilities(
                    effects=(malformed,), target_schema=target, mechanic_ids=mechanics))
        for other in (text.replace("Equipment", "Auras"), text.replace("all Equipment", "target Equipment"),
                      text.replace("with flying", "without flying"), text + " Draw a card."):
            self.assertIsNone(attached_destruction_set_template(other))

    def test_entry_turn_destroy_reuses_the_public_state_predicate_and_ordinary_destroy(self):
        from quorune.card_programs.descriptor_requirements import typed_result_amount_runtime_dependencies
        from quorune.rules.capabilities import capability_dependencies_for_node

        template = mass_destruction_effect_template(ENTERED_THIS_TURN_TEXT)
        self.assertIsNotNone(template)
        self.assertIsNone(template.target_schema)
        self.assertEqual(("creature",), template.spec.query.types_all)
        self.assertTrue(template.spec.query.state_predicate.entered_this_turn)
        effect, = template.effects
        self.assertNotIn("regeneration_prohibited", effect)
        self.assertIn("permanent.destroy.fixed_set", capability_dependencies_for_node(
            effects=(effect,), target_schema=None, mechanic_ids=template.mechanics,
        ))
        self.assertIn("state_query.permanent.public_state_predicate", typed_result_amount_runtime_dependencies(effect))
        self.assertIsNone(mass_destruction_effect_template("Destroy all creatures that entered last turn."))
        self.assertIsNone(mass_destruction_effect_template("Destroy all creatures that entered this turn under your control."))

    def test_fixed_existing_query_fields_lower_to_one_simultaneous_set(self):
        cases={
            'Destroy all creatures with toughness 4 or greater.':('numeric_characteristic',{'characteristic':'toughness','comparison':'at_least','value':4}),
            'Destroy all creatures with power 4 or greater.':('numeric_characteristic',{'characteristic':'power','comparison':'at_least','value':4}),
            'Destroy all nonwhite creatures.':('colors_none',['W']),
            'Destroy all nonbasic lands.':('excluded_supertypes',['basic']),
            'Destroy all non-Aura enchantments.':('excluded_subtypes',['aura']),
            'Destroy all creatures and planeswalkers except for commanders.':('commander',False),
        }
        registry=load_default_capability_registry()
        for text,(field,value) in cases.items():
            with self.subTest(text=text):
                template=mass_destruction_effect_template(text);self.assertIsNotNone(template)
                self.assertEqual(value,template.spec.query.to_dict()[field])
                self.assertEqual(1,len(template.effects));self.assertEqual('destroy_all',template.effects[0]['op'])
                ir=compile_oracle_card(replace(query_record(text),type_line='Sorcery'),capability_registry=registry,capability_profile='commander_review')
                self.assertEqual('exact',ir.status,ir.material_residuals)

    def test_unenchanted_creatures_keep_the_exact_regeneration_prohibition(self):
        from quorune.card_programs.descriptor_requirements import typed_result_amount_runtime_dependencies
        from quorune.rules.capabilities import capability_dependencies_for_node

        template = mass_destruction_effect_template(WINDS_TEXT)
        self.assertIsNotNone(template)
        self.assertIsNone(template.target_schema)
        self.assertEqual(('creature',), template.spec.query.types_all)
        self.assertIs(False, template.spec.query.state_predicate.enchanted)
        effect, = template.effects
        self.assertEqual('destroy_all', effect['op'])
        self.assertIs(True, effect['regeneration_prohibited'])
        dependencies = capability_dependencies_for_node(
            effects=template.effects, target_schema=None, mechanic_ids=template.mechanics,
        )
        self.assertIn('permanent.destroy.regeneration_prohibition', dependencies)
        payload_dependencies = typed_result_amount_runtime_dependencies(effect)
        self.assertIn('permanent.destroy.qualified_fixed_set', payload_dependencies)
        self.assertIn('permanent.destroy.regeneration_prohibition', payload_dependencies)
        self.assertIsNone(fixed_affected_permanent_query("creatures that aren't enchanted"))
        ir = compile_oracle_card(replace(query_record(WINDS_TEXT), type_line='Sorcery'),
            capability_registry=load_default_capability_registry(), capability_profile='commander_review')
        self.assertEqual('exact', ir.status, ir.material_residuals)
        self.assertFalse(ir.material_residuals)

    def test_descriptor_owned_withdrawal_rejects_qualified_selection_and_keeps_plain_destroy(self):
        import json
        from common import ROOT
        from capability_evidence_support import build_verified_capability_registry
        from quorune.rules.evidence_storage import read_evidence_document
        from scripts.update_capability_evidence import discover_tests
        from quorune.rules.capabilities import capability_dependencies_for_node
        raw=read_capability_registry_document(ROOT/'quorune/rules/capability-registry.json')
        declarations=read_evidence_document(ROOT/'platform/capability-evidence-declarations.json');known=set(discover_tests(ROOT).values())
        template=mass_destruction_effect_template('Destroy all nonwhite creatures.')
        self.assertIn('permanent.destroy.qualified_fixed_set',capability_dependencies_for_node(
            effects=template.effects,target_schema=None,mechanic_ids=template.mechanics))
        from quorune.card_programs.descriptor_requirements import typed_result_amount_runtime_dependencies
        self.assertIn('permanent.destroy.qualified_fixed_set',typed_result_amount_runtime_dependencies(template.effects[0]))
        self.assertIn('state_query.permanent.negative_color',typed_result_amount_runtime_dependencies(template.effects[0]))
        next(c for c in raw['capabilities'] if c['id']=='permanent.destroy.qualified_fixed_set').update(status='blocked',blockers=['Qualified set authority withdrawn'])
        registry = build_verified_capability_registry(raw, declaration_source=declarations, discovered_test_ids=known)
        for text,expected in (('Destroy all nonwhite creatures.',False),('Destroy all creatures.',True)):
            ir=compile_oracle_card(replace(query_record(text),type_line='Sorcery'),capability_registry=registry,capability_profile='commander_review')
            self.assertEqual(expected,ir.status=='exact')

    def test_aura_equipment_union_retains_domains_and_plain_aura_is_not_all_enchantments(self):
        aura=mass_destruction_effect_template('Destroy all Auras.');self.assertIsNotNone(aura)
        self.assertEqual(('enchantment',),aura.spec.query.types_all)
        self.assertEqual(('aura',),aura.spec.query.subtypes_all)
        union=mass_destruction_effect_template('Destroy all Auras and Equipment.');self.assertIsNotNone(union)
        self.assertEqual(2,len(union.spec.query.any_of))
        self.assertEqual({(('enchantment',),('aura',)),(('artifact',),('equipment',))},
            {(part.types_all,part.subtypes_all) for part in union.spec.query.any_of})

    def test_unrepresented_siblings_and_open_queries_remain_residual(self):
        from quorune.attachment_destruction_model import AttachedDestructionScope

        for text, scope in (
            ('Destroy all creatures and all permanents attached to creatures.', AttachedDestructionScope.CREATURES_AND_ATTACHED),
            ('Destroy all Auras and Equipment attached to target creature.', AttachedDestructionScope.AURAS_EQUIPMENT_ON_CREATURE),
        ):
            with self.subTest(text=text):
                attached = mass_destruction_effect_template(text)
                self.assertIsNotNone(attached)
                self.assertIs(scope, attached.spec.scope)
        for text in ('Destroy all creatures with power X or greater.',
                'Destroy all creatures of the creature type of your choice.',
                "Destroy all creatures that aren't enchanted or equipped.",
                "Destroy all creatures that aren't enchanted. They can't be sacrificed.",
                'Destroy all creatures with the remembered quality.'):
            with self.subTest(text=text):self.assertIsNone(mass_destruction_effect_template(text))


class QualifiedDestructionSelectionTests(unittest.TestCase):
    def test_fixed_selection_distinguishes_numeric_color_subtype_basic_and_commander_facts(self):
        from quorune.object_query import ObjectQueryResult
        from quorune.affected_permanents import select_affected_permanents
        def row(ref,**fields):
            for field in ('power','toughness'):
                if field in fields:fields['effective_'+field]=fields.pop(field)
            return ObjectQueryResult(object_id=ref,logical_object_id=ref+'@0',ref=ref,printed_name='Generic '+ref,
                owner='A',controller=fields.pop('controller','A'),zone='battlefield',**fields)
        rows=(row('small',types=('creature',),power=3,toughness=3),
            row('equal',types=('creature',),power=4,toughness=4),
            row('white',types=('creature',),colors=('W','R'),power=5,toughness=5),
            row('commander',types=('creature',),commander=True,power=5,toughness=5),
            row('legendary',types=('creature',),supertypes=('legendary',),power=5,toughness=5),
            row('aura',types=('enchantment',),subtypes=('aura',)),
            row('equipment',types=('artifact',),subtypes=('equipment',)),
            row('enchantment',types=('enchantment',)),
            row('basic',types=('land',),supertypes=('basic',)),
            row('typed-land',types=('land',),subtypes=('plains',)))
        cases={
            'Destroy all creatures with power 4 or greater.':{'equal','white','commander','legendary'},
            'Destroy all nonwhite creatures.':{'small','equal','commander','legendary'},
            'Destroy all creatures and planeswalkers except for commanders.':{'small','equal','white','legendary'},
            'Destroy all Auras and Equipment.':{'aura','equipment'},
            'Destroy all non-Aura enchantments.':{'enchantment'},
            'Destroy all nonbasic lands.':{'typed-land'},
        }
        for text,expected in cases.items():
            with self.subTest(text=text):
                selected=select_affected_permanents(rows,mass_destruction_effect_template(text).spec,
                    actor='A',active_seats=tuple('ABCD'),apnap_order=tuple('CDAB'),source_ref='spell')
                self.assertEqual(expected,{r.ref for r in selected})

    def test_omitting_commander_exclusion_is_killed(self):
        from unittest.mock import patch
        from quorune.compiler import qualified_destruction_queries as owner
        original=owner.qualified_destruction_query
        def omit(phrase,**kwargs):
            result=original(phrase,**kwargs)
            return replace(result,commander=None) if result is not None and result.commander is False else result
        method='test_fixed_selection_distinguishes_numeric_color_subtype_basic_and_commander_facts'
        baseline=unittest.TestResult();QualifiedDestructionSelectionTests(method).run(baseline)
        self.assertTrue(baseline.wasSuccessful(),baseline.errors+baseline.failures)
        with patch.object(owner,'qualified_destruction_query',side_effect=omit):
            result=unittest.TestResult();QualifiedDestructionSelectionTests(method).run(result)
        self.assertFalse(result.errors,result.errors);self.assertEqual(1,len(result.failures))


import json,os,tempfile
from pathlib import Path
from common import ROOT
from inherited_composition_fixture import SelectedCatalogFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition,DeckEntry
from quorune.record import authoritative_state_hash,replay_record
from quorune.session import CommanderSession
from quorune.attachments import attach_objects
from scripts.build_test_database import build_fixture_database


class QualifiedDestructionNativeTests(SelectedCatalogFixture,unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary=tempfile.TemporaryDirectory();path=Path(cls.temporary.name)/'qualified-destruction.sqlite3'
        build_fixture_database([
            ROOT / "tests/fixtures/bound-effect-program-cards.json",
            ROOT / "tests/fixtures/qualified-destruction-cards.json",
            ROOT / "tests/fixtures/activation-public-state-cards.json",
            ROOT / "tests/fixtures/thespians-stage-cards.json",
            ROOT / "tests/fixtures/controlled-flying-resolution-stats-cards.json",
            ROOT / "tests/fixtures/attached-destruction-set-cards.json",
        ], path)
        cls.db=CardDatabase(path);cls.registry=load_default_capability_registry()
        cls.deck=DeckDefinition('Qualified destruction',[DeckEntry('Isamaru, Hound of Konda',1,'commander'),DeckEntry('Generic Bound Plains',20)],['Isamaru, Hound of Konda'])

    def test_force_of_despair_destroys_newly_animated_land_and_tokens_created_in_response(self):
        game = self.session(701800301)
        force = self.add(game.engine, "Force of Despair", zone="hand")
        land = self.add(game.engine, "Inkmoth Nexus", zone="hand")
        response = self.add(game.engine, "Raise the Alarm", seat="B", zone="hand")
        former_turn = self.add(game.engine, "Grizzly Bears", seat="C", ref="force-former-turn-creature")
        protected = self.add(game.engine, "Grizzly Bears", seat="D", ref="force-protected-creature")
        noncreature = self.add(game.engine, "Plains", seat="D", ref="force-current-noncreature")
        private = self.add(game.engine, "Generic Bound Growth", seat="D", zone="hand", ref="force-private")
        protected.temporary_keywords.append("indestructible")
        self.assert_closed(game, force)
        self.prepare(game, mana={"C": 2, "B": 2})
        former_turn.entered_battlefield_turn_sequence = game.state.turn_sequence - 1
        protected.entered_battlefield_turn_sequence = game.state.turn_sequence
        noncreature.entered_battlefield_turn_sequence = game.state.turn_sequence
        game.state.players["B"].mana_pool.update({"C": 1, "W": 1})
        self.checkpoint(game)

        played = scenario.accepted_action(self, game.act, "pilot:A", {"action_id": f"play-land:{land.ref}"})
        self.priority(game, "A")
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        animate, = [row for row in actions if row["id"].startswith(f"activate:{land.ref}:") and "becomes" in row["label"]]
        result = scenario.accepted_action(self, game.act, "pilot:A", {"action_id": animate["id"], "pay": "auto"})
        self.assertIsNone(self.resolve(game))
        self.assertIn("creature", game.engine._effective_type_parts(game.state.cards[land.object_id])[0])

        self.cast(game, "A", force)
        self.assertEqual([], game.state.stack[-1].targets)
        self.cast(game, "B", response)
        self.resolve_top(game)
        tokens = [row for row in game.state.cards.values() if row.zone == "battlefield" and row.is_token]
        self.assertEqual(2, len(tokens))
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("graveyard", game.state.cards[land.object_id].zone)
        self.assertFalse(any(row.zone == "battlefield" and row.is_token for row in game.state.cards.values()))
        for survivor in (former_turn, protected, noncreature):
            self.assertEqual("battlefield", game.state.cards[survivor.object_id].zone)
        for seat in "ABC":
            self.assertNotIn(private.ref, json.dumps(game.packet(f"pilot:{seat}", full=True)))
        self.replay(game, load=True)

    def test_flying_anchor_destroys_only_current_equipment_in_one_batch(self):
        self.use_selected_catalog()
        game = self.session(115060402)
        spell = self.add(game.engine, "Eaten by Spiders", zone="hand")
        self.assertEqual("d4c04cec-3a0d-4e86-95ed-8d367fe7220d", spell.oracle_id)
        record = self.db.by_oracle_id(spell.oracle_id)
        ir = compile_oracle_card(record, capability_registry=self.registry, capability_profile="commander_review")
        self.assertEqual("exact", ir.status, ir.material_residuals)
        program, = game.engine.semantics.programs_for_oracle(spell.oracle_id)
        self.assertTrue(game.engine.semantic_program_is_current_trusted(program))
        self.assertIn("permanent.destroy.attached_set", program.capability_dependencies)
        flier = self.add(game.engine, "Storm Crow", seat="B")
        grounded = self.add(game.engine, "Grizzly Bears", seat="B")
        squire = self.add(game.engine, "Brass Squire", seat="B")
        squire.acquired_control_turn_count = -1
        moving = self.add(game.engine, "Short Sword", seat="B")
        foreign = self.add(game.engine, "Short Sword", seat="C", ref="foreign-sword")
        second = self.add(game.engine, "Short Sword", seat="D", ref="second-sword")
        free = self.add(game.engine, "Short Sword", seat="A", ref="free-sword")
        private = self.add(game.engine, "Storm Crow", seat="D", zone="hand", ref="private-flier")
        for gear in (moving, foreign, second):
            attach_objects(game.state.cards, gear, flier, source_timestamp=gear.zone_timestamp,
                           players=game.state.players)
        scenario.prepare_checkpoint(self, game, spell, squire, active="D", actor="A", mana={"C": 2, "G": 1})
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        offer, = [row for row in actions if row["id"] == "cast:" + spell.ref]
        self.assertEqual([flier.ref], offer["target_schema"]["legal_refs"])
        for seat, source, refs in (("D", spell, [flier.ref]), ("A", private, [flier.ref]),
                                   ("A", spell, [grounded.ref]), ("A", spell, [moving.ref]),
                                   ("A", spell, [flier.ref, moving.ref])):
            before = authoritative_state_hash(game.state)
            command = {"action_id": "cast:" + source.ref, "targets": refs, "pay": "auto"}
            self.assertFalse(game.act("pilot:" + seat, command).ok)
            self.assertEqual(before, authoritative_state_hash(game.state))
        self.cast(game, "A", spell, [flier.ref])
        self.assertEqual(0, sum(game.state.players["A"].mana_pool.values()))
        self.priority(game, "B")
        actions = game.packet("pilot:B", full=True)["decision"]["ctx"]["legal"]["actions"]
        move = next(row for row in actions if row["id"].startswith("activate:" + squire.ref + ":"))
        scenario.accepted_action(self, game.act, "pilot:B", {
            "action_id": move["id"], "targets": {"target_0": [moving.ref], "target_1": [grounded.ref]},
            "pay": "auto",
        })
        self.resolve_top(game)
        game = self.replay(game, load=True)
        self.assertEqual(grounded.object_id, game.state.cards[moving.object_id].attached_to)
        self.assertIsNone(self.resolve(game))
        event, = [row for row in game.state.events if row.code == "effect.permanent.destroy_set"]
        self.assertEqual({flier.object_id, foreign.object_id, second.object_id}, set(event.changed_objects))
        self.assertEqual(3, event.details["affected_count"])
        for card in (spell, flier, foreign, second):
            self.assertEqual("graveyard", game.state.cards[card.object_id].zone)
        for card in (moving, grounded, free):
            self.assertEqual("battlefield", game.state.cards[card.object_id].zone)
        for principal in ("pilot:A", "pilot:B", "pilot:C", "spectator"):
            self.assertNotIn(private.ref, json.dumps(game.packet(principal, full=True)))
        self.replay(game, load=True)

    def test_flying_anchor_rechecks_identity_and_flying_before_destroying_any_equipment(self):
        self.use_selected_catalog()
        for index, (name, mana) in enumerate((("Turn to Frog", {"C": 1, "U": 1}), ("Cloudshift", {"W": 1}))):
            with self.subTest(response=name):
                game = self.session(115060403 + index)
                spell = self.add(game.engine, "Eaten by Spiders", zone="hand")
                flier = self.add(game.engine, "Storm Crow", seat="B")
                gear = self.add(game.engine, "Short Sword", seat="B")
                attach_objects(game.state.cards, gear, flier, source_timestamp=gear.zone_timestamp,
                               players=game.state.players)
                response = self.add(game.engine, name, seat="B", zone="hand")
                game.state.players["B"].mana_pool.update(mana)
                scenario.prepare_checkpoint(self, game, spell, response, mana={"C": 2, "G": 1})
                original = flier.logical_object_id
                self.cast(game, "A", spell, [flier.ref])
                self.cast(game, "B", response, [flier.ref])
                self.resolve_top(game)
                game = self.replay(game, load=True)
                current = game.state.cards[flier.object_id]
                self.assertEqual(name == "Cloudshift", current.logical_object_id != original)
                self.assertEqual(name == "Cloudshift", "flying" in game.engine._combat_keywords(current))
                self.assertIsNone(self.resolve(game))
                self.assertFalse(any(row.code == "effect.permanent.destroy_set" for row in game.state.events))
                self.assertEqual("graveyard", game.state.cards[spell.object_id].zone)
                for card in (gear, flier):
                    self.assertEqual("battlefield", game.state.cards[card.object_id].zone)
                self.replay(game, load=True)

    def test_flying_anchor_allows_no_equipment_and_keeps_aura_on_indestructible_creature(self):
        self.use_selected_catalog()
        for protected in (False, True):
            with self.subTest(indestructible=protected):
                game = self.session(115060405 + protected)
                spell = self.add(game.engine, "Eaten by Spiders", zone="hand")
                flier = self.add(game.engine, "Storm Crow", seat="B")
                if protected:
                    flier.temporary_keywords.append("indestructible")
                    aura = self.add(game.engine, "Unholy Strength", seat="C")
                    gear = self.add(game.engine, "Short Sword", seat="D")
                    for attachment in (aura, gear):
                        attach_objects(game.state.cards, attachment, flier, source_timestamp=attachment.zone_timestamp,
                                       players=game.state.players)
                scenario.prepare_checkpoint(self, game, spell, mana={"C": 2, "G": 1})
                self.cast(game, "A", spell, [flier.ref])
                self.assertIsNone(self.resolve(game))
                event, = [row for row in game.state.events if row.code == "effect.permanent.destroy_set"]
                self.assertEqual(1 + protected, event.details["affected_count"])
                self.assertEqual(int(protected), event.details["indestructible_count"])
                self.assertEqual("battlefield" if protected else "graveyard", game.state.cards[flier.object_id].zone)
                if protected:
                    self.assertEqual("graveyard", game.state.cards[gear.object_id].zone)
                    self.assertEqual("battlefield", game.state.cards[aura.object_id].zone)
                    self.assertEqual(flier.object_id, game.state.cards[aura.object_id].attached_to)
                self.replay(game, load=True)

    def test_broken_wings_revalidates_the_flying_branch_without_restricting_other_types(self):
        game = self.session(115060401)
        spell = self.add(game.engine, "Broken Wings", zone="hand")
        flier = self.add(game.engine, "Storm Crow", seat="B")
        response = self.add(game.engine, "Turn to Frog", seat="B", zone="hand")
        artifact = self.add(game.engine, "Sol Ring")
        enchantment = self.add(game.engine, "Glorious Anthem", seat="D")
        artifact_creature = self.add(game.engine, "Darksteel Myr", seat="C")
        grounded = self.add(game.engine, "Grizzly Bears", seat="B")
        grounded.temporary_keywords.append("reach")
        for card in (spell, response):
            self.assert_closed(game, card)
        self.prepare(game, mana={"C": 2, "G": 1})
        game.state.players["B"].mana_pool.update({"C": 1, "U": 1})
        self.checkpoint(game)

        self.priority(game, "A")
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        offer, = [row for row in actions if row["id"] == f"cast:{spell.ref}"]
        refs = offer["target_schema"]["legal_refs"]
        for target in (flier, artifact, enchantment, artifact_creature):
            self.assertEqual(1, refs.count(target.ref))
        self.assertNotIn(grounded.ref, refs)
        command = {"action_id": offer["id"], "targets": [grounded.ref], "pay": "auto"}
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:A", command).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.cast(game, "A", spell, [flier.ref])
        self.cast(game, "B", response, [flier.ref])
        self.resolve_top(game)
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("battlefield", game.state.cards[flier.object_id].zone)
        self.assertEqual("graveyard", game.state.cards[spell.object_id].zone)
        self.replay(game, load=True)

    def test_other_printed_destructions_use_the_same_target_scope(self):
        cases = (
            ("Return to the Earth", "Sol Ring", {"C": 3, "G": 1}),
            ("Airship Crash", "Glorious Anthem", {"C": 2, "G": 1}),
            ("Vivien Reid", "Storm Crow", {}),
        )
        for index, (name, target_name, mana) in enumerate(cases):
            with self.subTest(name=name):
                game = self.session(115060410 + index)
                is_loyalty = name == "Vivien Reid"
                source = self.add(game.engine, name, zone="battlefield" if is_loyalty else "hand")
                target = self.add(game.engine, target_name, seat="B")
                self.assert_closed(game, source)
                if is_loyalty:
                    source.counters["loyalty"] = 5
                scenario.prepare_checkpoint(self, game, mana=mana)
                if is_loyalty:
                    self.priority(game, "A")
                    actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
                    offer, = [row for row in actions if row["id"].startswith(f"activate:{source.ref}:")
                              and row.get("target_schema")]
                    result = game.act("pilot:A", {"action_id": offer["id"], "targets": [target.ref], "pay": "auto"})
                    self.assertTrue(result.ok, result.summary)
                    self.assertEqual(2, game.state.cards[source.object_id].counters["loyalty"])
                else:
                    self.cast(game, "A", source, [target.ref])
                self.assertIsNone(self.resolve(game))
                self.assertEqual("graveyard", game.state.cards[target.object_id].zone)
                self.replay(game, load=True)

    def test_flying_destruction_retains_private_scry_and_surveil(self):
        for index, (name, partition) in enumerate((("Shattered Wings", "graveyard"), ("Shower of Arrows", "bottom"))):
            with self.subTest(name=name):
                game = self.session(115060421 + index)
                spell = self.add(game.engine, name, zone="hand")
                target = self.add(game.engine, "Sol Ring", seat="B")
                top = self.add(game.engine, "Generic Bound Growth", zone="library")
                scenario.prepare_checkpoint(self, game, spell, mana={"C": 4, "G": 2})
                self.cast(game, "A", spell, [target.ref])
                self.assertEqual("semantic.choice", self.resolve(game).kind)
                self.assertEqual("graveyard", game.state.cards[target.object_id].zone)
                for seat in "BCD":
                    self.assertNotIn(top.ref, json.dumps(game.packet(f"pilot:{seat}", full=True)))
                game = self.replay(game, load=True)
                result = game.act("pilot:A", {"action_id": "choose", "cards": {"top": [], partition: [top.ref]}})
                self.assertTrue(result.ok, result.summary)
                self.assertIsNone(self.resolve(game))
                if partition == "graveyard":
                    self.assertEqual("graveyard", game.state.cards[top.object_id].zone)
                else:
                    self.assertEqual(top.object_id, game.state.players["A"].zones["library"][0])
                self.replay(game, load=True)

    def replay_winds(self, s, case, *, load=False):
        saved = os.environ.get('QUORUNE_WINDS_RECORD_PARENT')
        directory = Path(saved or self.temporary.name)
        if saved:
            fixture = directory / 'fixture-cards.sqlite3'
            if not fixture.exists():
                fixture.write_bytes(self.db.path.read_bytes())
        path = directory / ('winds-' + case)
        s.save(path)
        manifest = json.loads((path / 'manifest.json').read_bytes())
        self.assertEqual(3, manifest['schema_version'])
        result = replay_record(path, self.db, verify=True)
        expected = authoritative_state_hash(s.state)
        self.assertTrue(result['ok'], result)
        self.assertEqual('command_replay', result['mode'])
        self.assertEqual(expected, result['final_state_hash'])
        if saved:
            proof = directory / (path.name + '.verification.json')
            proof.write_text(json.dumps(result, indent=2) + '\n', encoding='utf-8')
        if load:
            resumed = CommanderSession.load(self.db, path)
            self.assertEqual(expected, authoritative_state_hash(resumed.state))
            return resumed

    def test_winds_destroys_only_unenchanted_creatures_with_ordinary_protections(self):
        from unittest.mock import patch
        from quorune import destruction as owner
        from quorune.destruction import DestructionError
        from quorune.regeneration import create_regeneration_shield

        s = self.session(701800225)
        wipe = self.add(s.engine, 'Winds of Rath', zone='hand')
        regenerating = self.add(s.engine, 'Grizzly Bears', ref='winds-regeneration')
        bearer = self.add(s.engine, 'Grizzly Bears', seat='B', ref='winds-aura-bearer')
        equipped = self.add(s.engine, 'Grizzly Bears', seat='B', ref='winds-equipment-only')
        shielded = self.add(s.engine, 'Grizzly Bears', seat='C', ref='winds-shield-counter')
        indestructible = self.add(s.engine, 'Grizzly Bears', seat='D', ref='winds-indestructible')
        aura = self.add(s.engine, 'Pacifism', seat='C', ref='winds-foreign-aura')
        equipment = self.add(s.engine, 'Bonesplitter', seat='D', ref='winds-equipment')
        enchantment = self.add(s.engine, 'Glorious Anthem', seat='C', ref='winds-unrelated-enchantment')
        secret = self.add(s.engine, 'Counterspell', seat='D', zone='hand', ref='winds-private')
        for source, target in ((aura, bearer), (equipment, equipped)):
            attach_objects(s.state.cards, source, target, source_timestamp=source.zone_timestamp, players=s.state.players)
        equipped.temporary_keywords.append('hexproof')
        indestructible.temporary_keywords.append('indestructible')
        shielded.counters['shield'] = 1
        for card in (regenerating, shielded):
            create_regeneration_shield(s.engine, card.ref, actor=card.controller,
                reason='Winds witness', logical_object_id=card.logical_object_id)
        scenario.prepare_checkpoint(self, s, wipe, mana={'C': 3, 'W': 2})
        wrong = s.act('pilot:D', {'action_id': 'cast:' + wipe.ref, 'pay': 'auto'})
        self.assertFalse(wrong.ok)
        self.cast(s, 'A', wipe, [])
        self.assertEqual([], s.state.stack[-1].targets)
        self.assertEqual(0, sum(s.state.players['A'].mana_pool.values()))
        for seat in 'ABC':
            self.assertNotIn(secret.ref, json.dumps(s.packet('pilot:' + seat, full=True)))

        commit = owner.commit_destruction_plan
        committed = []

        def fail_after_commit(host, plan, **kwargs):
            result = commit(host, plan, **kwargs)
            committed.append((set(result.destroyed_object_ids),
                tuple(host.state.cards[card.object_id].zone for card in (regenerating, equipped))))
            raise DestructionError('Injected failure after the Winds batch committed')

        failed_principal = None
        with patch.object(owner, 'commit_destruction_plan', fail_after_commit):
            for _ in range(8):
                principal = s.pending_principals()[0]
                before = authoritative_state_hash(s.state)
                result = s.act(principal, {'action_id': 'pass'})
                if not result.ok:
                    self.assertEqual(before, authoritative_state_hash(s.state))
                    failed_principal = principal
                    break
        destroyed = {regenerating.object_id, equipped.object_id}
        self.assertEqual([(destroyed, ('graveyard', 'graveyard'))], committed)
        self.assertIsNotNone(failed_principal)
        self.assertEqual(1, s.state.cards[shielded.object_id].counters['shield'])
        s = self.replay_winds(s, 'pre-destruction', load=True)
        result = scenario.accepted_action(self, s.act, failed_principal, {'action_id': 'pass'})
        self.assertIsNone(self.resolve(s))
        for card in (regenerating, equipped, wipe):
            self.assertEqual('graveyard', s.state.cards[card.object_id].zone)
        for card in (bearer, shielded, indestructible, aura, equipment, enchantment):
            self.assertEqual('battlefield', s.state.cards[card.object_id].zone)
        self.assertEqual(bearer.object_id, s.state.cards[aura.object_id].attached_to)
        self.assertIsNone(s.state.cards[equipment.object_id].attached_to)
        shield = s.state.cards[shielded.object_id]
        self.assertNotIn('shield', shield.counters)
        self.assertEqual(1, shield.regeneration_shields)
        destruction, = [event for event in s.state.events if event.code == 'effect.permanent.destroy_set']
        self.assertEqual(destroyed, set(destruction.changed_objects))
        self.assertEqual((4, 2, 1, 1), tuple(destruction.details[key] for key in (
            'affected_count', 'destroyed_count', 'shielded_count', 'indestructible_count',
        )))
        self.replay_winds(s, 'settled-protections')

    def test_winds_uses_current_aura_state_after_a_real_response(self):
        s = self.session(701800226)
        wipe = self.add(s.engine, 'Winds of Rath', zone='hand')
        bearer = self.add(s.engine, 'Grizzly Bears', seat='B', ref='winds-former-bearer')
        aura = self.add(s.engine, 'Pacifism', seat='C', ref='winds-removed-aura')
        heart = self.add(s.engine, 'Serene Heart', seat='B', zone='hand')
        attach_objects(s.state.cards, aura, bearer, source_timestamp=aura.zone_timestamp, players=s.state.players)
        for card in (wipe, heart):
            self.assert_closed(s, card)
        s.state.players['B'].mana_pool.update({'C': 1, 'G': 1})
        scenario.prepare_checkpoint(self, s, mana={'C': 3, 'W': 2})
        self.cast(s, 'A', wipe, [])
        self.cast(s, 'B', heart, [])
        self.resolve_top(s)
        self.assertEqual('graveyard', s.state.cards[aura.object_id].zone)
        self.assertEqual('battlefield', s.state.cards[bearer.object_id].zone)
        s = self.replay_winds(s, 'removed-aura-pending', load=True)
        self.assertIsNone(self.resolve(s))
        self.assertEqual('graveyard', s.state.cards[bearer.object_id].zone)
        self.replay_winds(s, 'removed-aura-settled')

    def test_actual_threshold_reads_current_toughness_after_response_and_replays(self):
        s=self.session(701800201)
        wipe=self.add(s.engine,'Citywide Bust',zone='hand')
        exact=self.add(s.engine,'Loxodon Smiter',seat='B')
        boosted=self.add(s.engine,'Grizzly Bears',seat='C',ref='threshold-boosted')
        below=self.add(s.engine,'Grizzly Bears',seat='D',ref='threshold-below')
        response=self.add(s.engine,'Giant Growth',seat='C',zone='hand')
        land=self.add(s.engine,'Forest',seat='C')
        private=self.add(s.engine,'Counterspell',seat='D',zone='hand')
        for card in (wipe,response):self.assert_closed(s,card)
        self.prepare(s,mana={'W':2,'C':1});self.checkpoint(s)
        self.cast(s,'A',wipe,[]);self.priority(s,'C')
        actions=s.packet('pilot:C',full=True)['decision']['ctx']['legal']['actions']
        mana=next(row for row in actions if row.get('mana_ability') and land.ref in row['id'])
        self.assertTrue(s.act('pilot:C',{'action_id':mana['id'],'pay':'auto'}).ok)
        self.cast(s,'C',response,[boosted.ref]);self.resolve_top(s)
        self.assertEqual(5,s.engine._numeric_stat(boosted.object_id,'toughness'))
        before=authoritative_state_hash(s.state)
        wrong=next(seat for seat in 'ABCD' if 'pilot:'+seat not in s.pending_principals())
        self.assertFalse(s.act('pilot:'+wrong,{'action_id':'pass'}).ok)
        self.assertEqual(before,authoritative_state_hash(s.state))
        s=self.replay(s,load=True);self.assertIsNone(self.resolve(s))
        self.assertEqual(['graveyard','graveyard','battlefield'],[s.state.cards[c.object_id].zone for c in (exact,boosted,below)])
        for viewer in 'ABC':self.assertNotIn(private.ref,json.dumps(s.packet('pilot:'+viewer,full=True)))
        self.replay(s,load=True)

    def test_actual_aura_equipment_union_nonwhite_and_nonbasic_keep_distinct_public_facts(self):
        s=self.session(701800203)
        bearer=self.add(s.engine,'Grizzly Bears',seat='B')
        aura=self.add(s.engine,'Pacifism',seat='C')
        equipment=self.add(s.engine,'Bonesplitter',seat='D')
        for source in (aura,equipment):attach_objects(s.state.cards,source,bearer,source_timestamp=s.state.turn_sequence+1,players=s.state.players)
        enchantment=self.add(s.engine,'Glorious Anthem')
        white=self.add(s.engine,'Elite Vanguard',seat='C')
        artifact=self.add(s.engine,'Memnite',seat='D')
        basic=self.add(s.engine,'Plains',seat='B')
        typed=self.add(s.engine,'Savannah',seat='C')
        simple=self.add(s.engine,'Pure // Simple',zone='hand')
        color=self.add(s.engine,'Mass Calcify',zone='hand')
        lands=self.add(s.engine,'Ruination',zone='hand')
        for card in (simple,color,lands):self.assert_closed(s,card)
        self.prepare(s,mana={'W':12,'G':6,'R':2,'C':20});self.checkpoint(s)
        self.priority(s,'A')
        rows=s.packet('pilot:A',full=True)['decision']['ctx']['legal']['actions']
        offered=next(row for row in rows if row.get('card')==simple.ref and row.get('face')=='Simple')
        self.assertTrue(s.act('pilot:A',{'action_id':offered['id'],'pay':'auto'}).ok)
        self.assertIsNone(self.resolve(s))
        self.assertEqual(['graveyard','graveyard','battlefield'],[s.state.cards[c.object_id].zone for c in (aura,equipment,enchantment)])
        self.cast(s,'A',color,[]);self.assertIsNone(self.resolve(s))
        self.assertEqual(['graveyard','graveyard','battlefield'],[s.state.cards[c.object_id].zone for c in (bearer,artifact,white)])
        self.cast(s,'A',lands,[]);self.assertIsNone(self.resolve(s))
        self.assertEqual(['battlefield','graveyard'],[s.state.cards[c.object_id].zone for c in (basic,typed)])
        self.replay(s,load=True)

    def test_actual_commander_exclusion_preserves_designation_and_destroys_ordinary_legendary(self):
        s=self.session(701800202)
        commanders=[next(c for c in s.state.cards.values() if c.owner==seat and c.is_commander) for seat in 'AB']
        for card in commanders:s.engine.move_card(card.object_id,'battlefield',controller=card.owner,log=False)
        ordinary=self.add(s.engine,'Isamaru, Hound of Konda',seat='C',ref='ordinary-legendary')
        body=self.add(s.engine,'Grizzly Bears',seat='D')
        planeswalker=self.add(s.engine,'Jace Beleren',seat='C')
        planeswalker.counters['loyalty']=3
        wipe=self.add(s.engine,'Slash the Ranks',zone='hand')
        self.assert_closed(s,wipe);self.prepare(s,mana={'W':2,'C':3});self.checkpoint(s)
        self.cast(s,'A',wipe,[]);s=self.replay(s,load=True);self.assertIsNone(self.resolve(s))
        self.assertEqual(['battlefield','battlefield'],[s.state.cards[c.object_id].zone for c in commanders])
        self.assertEqual(['graveyard']*3,[s.state.cards[c.object_id].zone for c in (ordinary,body,planeswalker)])
        self.replay(s,load=True)
