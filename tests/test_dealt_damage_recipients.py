"""CR120/603.7: the damaged creature and damage source have distinct roles."""
from quorune.rules.capabilities import read_capability_registry_document
import unittest
import json
from types import SimpleNamespace
from unittest.mock import patch
from common import ROOT
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import load_default_capability_registry
from test_granted_skulk import record


class DealtDamageRecipientTests(unittest.TestCase):
    @staticmethod
    def _filtered_damage_originals():
        """Minimal compiler records from the pinned Oracle snapshot."""
        from quorune.carddb import CardRecord

        rows = (
            (
                '5c58f2eb-2617-4d10-a393-6e4a9eddd1dd', 'Dinosaur Hunter',
                '{1}{B}', 2.0, 'Creature — Human Pirate',
                'Whenever this creature deals damage to a Dinosaur, destroy that creature.',
                '2', '2', ('B',), ('B',), (),
                '2018-01-19', ('dinosaur',),
            ),
            (
                'bae41d41-9dbe-4d6b-bf5d-8a7d7041462c', 'Vampire Slayer',
                '{1}{W}', 2.0, 'Creature — Human Soldier',
                'Whenever this creature deals damage to a Vampire, destroy that creature.',
                '2', '2', ('W',), ('W',), (),
                '2022-01-28', ('vampire',),
            ),
            (
                '884d08bf-7e97-40cc-864e-445ae0bd1646', 'East-Mark Cavalier',
                '{1}{W}', 2.0, 'Creature — Human Knight',
                'Vigilance\nWhenever this creature deals damage to a Goblin or Orc, destroy that creature.',
                '2', '2', ('W',), ('W',), ('Vigilance',),
                '2023-06-23', ('goblin', 'orc'),
            ),
            (
                'ca68f436-2522-4007-87bf-2669c7743db0', 'Spider-Slayer, Hatred Honed',
                '{2}', 2.0, 'Legendary Artifact Creature — Human Villain',
                'Whenever Spider-Slayer deals damage to a Spider, destroy that creature.\n{6}, Exile this card from your graveyard: Create two tapped 1/1 colorless Robot artifact creature tokens with flying.',
                '2', '1', (), (), (),
                '2025-09-23', ('spider',),
            ),
            (
                'a1ee715e-bab5-4edc-89ba-610cf71bb048', 'Venomous Fangs',
                '{2}{G}', 3.0, 'Enchantment — Aura',
                'Enchant creature\nWhenever enchanted creature deals damage to a creature, destroy the other creature.',
                None, None, ('G',), ('G',), ('Enchant',),
                '1998-10-12', (),
            ),
        )
        for identity, name, mana, value, kind, text, power, toughness, colors, identity_colors, keywords, released, subtypes in rows:
            yield CardRecord(
                oracle_id=identity, name=name, mana_cost=mana, mana_value=value, type_line=kind, oracle_text=text,
                power=power, toughness=toughness, loyalty=None, defense=None, colors=colors,
                color_identity=identity_colors, keywords=keywords, produced_mana=(), layout="normal",
                released_at=released, legalities={"commander": "legal"}, faces=(), raw={},
            ), subtypes

    def test_damage_recipient_filtered_originals_preserve_occurrence_and_body(self):
        from quorune.ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
        from quorune.rules.damage_permanent_recipients import (
            DAMAGED_CREATURE_DESTROY_CAPABILITY, FILTERED_DAMAGE_DEPENDENCIES,
            FILTERED_DAMAGE_DESTROY_CAPABILITY, FILTERED_DAMAGE_MECHANIC,
        )

        registry = load_default_capability_registry()
        for card, subtypes in self._filtered_damage_originals():
            with self.subTest(oracle_id=card.oracle_id):
                ir = compile_oracle_card(card, capability_registry=registry, capability_profile="commander_review")
                line, = [text for text in card.oracle_text.splitlines() if text.startswith("Whenever ")]
                node, = [item for item in ir.faces[0].nodes if item.text == line]
                self.assertEqual(line, card.oracle_text[node.span.start:node.span.end])
                self.assertEqual(("damage.dealt", "battlefield", None), (node.event, node.active_zone, node.target_schema))
                self.assertEqual(({"op": "destroy", "card": "$event.damaged_permanent"},), node.effects)
                self.assertIn(CURRENT_ABILITY_FRAGMENT_COVERAGE, node.runtime_coverage)
                self.assertIn(FILTERED_DAMAGE_MECHANIC, node.mechanics)
                self.assertEqual("fixed-typed-effect-public-damage-trigger-v1", node.template_id)
                expected = {*FILTERED_DAMAGE_DEPENDENCIES, "trigger.effect.fixed_event", "trigger.placement.apnap"}
                if not subtypes:
                    expected.add("attachment.reference.current_or_lki")
                self.assertCountEqual(expected, node.capability_dependencies)
                self.assertNotIn(DAMAGED_CREATURE_DESTROY_CAPABILITY, node.capability_dependencies)
                terms = [
                    {"field": "target_kind", "op": "eq", "value": "permanent"},
                    {"field": "target_types", "op": "contains_any", "value": ["creature"]},
                    {"field": "amount", "op": "gt", "value": 0},
                ]
                if subtypes:
                    terms = [
                        {"field": "source", "op": "eq", "value": "$source.ref"},
                        {"field": "source_logical_object_id", "op": "eq", "value": "$source.logical_object_id"},
                        *terms, {"field": "target_subtypes", "op": "contains_any", "value": list(subtypes)},
                    ]
                else:
                    self.assertIn("attachment.reference.current_or_lki", node.capability_dependencies)
                    terms = [
                        {"field": "source_attachment_target_ref", "op": "eq", "value": "$context.source"},
                        {"field": "source_attachment_target_logical_id", "op": "eq",
                         "value": "$context.source_logical_object_id"},
                        {"field": "source_types", "op": "contains_any", "value": ["creature"]},
                        *terms, {"field": "target", "op": "ne", "value": "$context.source"},
                    ]
                self.assertEqual({"all": terms}, node.event_condition)
                for sibling in ir.faces[0].nodes:
                    if sibling is not node:
                        self.assertNotIn(FILTERED_DAMAGE_DESTROY_CAPABILITY, sibling.capability_dependencies)
                if "Exile this card from your graveyard" in card.oracle_text:
                    activation, = [item for item in ir.faces[0].nodes if item is not node]
                    self.assertEqual("graveyard", activation.active_zone)
                    self.assertEqual(card.oracle_text.splitlines()[1], activation.text)

    def test_damage_recipient_filtered_authority_cannot_be_replaced_by_mechanics(self):
        from quorune.rules.damage_permanent_recipients import FILTERED_DAMAGE_DESTROY_CAPABILITY as owner

        registry = load_default_capability_registry()
        for card, _ in self._filtered_damage_originals():
            with self.subTest(oracle_id=card.oracle_id):
                installed = compile_oracle_card(card, capability_registry=registry, capability_profile="commander_review")
                blockers = {reason for item in installed.material_residuals for reason in item.blockers}
                row = registry.capability(owner)
                if row is None:
                    self.assertIn("capability:missing:" + owner, blockers)
                elif row["status"] == "trusted":
                    self.assertEqual("exact", installed.status, installed.material_residuals)
                else:
                    self.assertIn("capability:status:" + owner + ":" + row["status"], blockers)
                trigger, = (n for n in installed.faces[0].nodes if n.event == "damage.dealt")
                self.assertTrue(all(n.exact for n in installed.faces[0].nodes if n is not trigger))
                if not trigger.exact:
                    from quorune.card_programs.binding import bind_semantic_program_runtime
                    from quorune.compiler.program_generation import generated_programs

                    provisional, = (p for p in generated_programs(
                        SimpleNamespace(rulings=lambda _card: ()), card, trust_level="provisional",
                        capability_registry=registry, capability_profile="commander_review",
                    ) if p.event == "damage.dealt")
                    self.assertIs(provisional.requires_arbiter, True)
                    binding = bind_semantic_program_runtime(
                        provisional, capability_registry=registry, profile="commander_review",
                    )
                    self.assertFalse(binding["strict"])
                    self.assertEqual(["capability:closure_untrusted"], binding["blockers"])
                    self.assertCountEqual(trigger.capability_dependencies, binding["declared_capabilities"])
                    self.assertCountEqual(trigger.capability_dependencies, binding["required_registered_capabilities"])
                for profile in ("traditional", "commander_duel"):
                    other = compile_oracle_card(card, capability_registry=registry, capability_profile=profile)
                    refused, = (n for n in other.faces[0].nodes if n.node_id == trigger.node_id)
                    self.assertFalse(refused.exact)
                    self.assertEqual((trigger.span, trigger.template_id), (refused.span, refused.template_id))
                    self.assertCountEqual(trigger.capability_dependencies, refused.capability_dependencies)
                    reasons = {b for issue in other.material_residuals if issue.residual_id in refused.residual_ids
                               for b in issue.blockers}
                    expected = "missing:" + owner if row is None else f"profile:{owner}:{profile}"
                    self.assertIn("capability:" + expected, reasons)
                    self.assertFalse(any("evidence_index:unverified" in reason for reason in reasons))
                allowed = {key for node in installed.faces[0].nodes for key in node.mechanics}
                denied = compile_oracle_card(card, trusted_mechanics=allowed, capability_registry=None,
                                              capability_profile="commander_review")
                self.assertNotEqual("exact", denied.status)
                self.assertIn("capability:" + owner, {b for item in denied.material_residuals for b in item.blockers})

    def test_damage_recipient_filtered_near_misses_do_not_gain_authority(self):
        from dataclasses import replace
        from quorune.compiler.damage_permanent_event_bindings import damage_permanent_binding_spec
        from quorune.rules.damage_permanent_recipients import FILTERED_DAMAGE_DESTROY_CAPABILITY as owner

        registry = load_default_capability_registry()
        originals = list(self._filtered_damage_originals())
        for index, before, after in (
            (0, "a Dinosaur", "a Dinosaur with flying"),
            (0, "a Dinosaur", "a Dinosaursaurus"),
            (0, "this creature", "a creature you control"),
            (0, "deals damage", "deals noncombat damage"),
            (0, "that creature.", "that creature at end of combat."),
            (0, "that creature.", "target creature."),
            (0, "that creature.", "that creature. Draw a card."),
            (2, "Goblin or Orc", "Goblin and Orc"),
            (2, "Goblin or Orc", "Goblin or Goblin"),
            (2, "Goblin or Orc", "Goblin or Orc or Elf"),
            (3, "Spider-Slayer", "Spider-Slayer Impostor"),
            (4, "enchanted creature", "equipped creature"),
            (4, "the other creature", "that creature"),
            (4, "a creature,", "a Goblin,"),
        ):
            with self.subTest(replacement=after):
                card, _ = originals[index]
                text = card.oracle_text.replace(before, after, 1)
                self.assertNotEqual(card.oracle_text, text)
                line, = [part for part in text.splitlines() if part.startswith("Whenever ")]
                self.assertIsNone(damage_permanent_binding_spec(line, card_name=card.name))
                ir = compile_oracle_card(replace(card, oracle_text=text), capability_registry=registry,
                                         capability_profile="commander_review")
                self.assertFalse(any(owner in node.capability_dependencies for node in ir.faces[0].nodes))

    def test_self_damage_head_does_not_follow_a_returned_source_with_the_same_reference(self):
        from quorune.trigger_discovery import semantic_event_condition_matches
        registry=load_default_capability_registry()
        ir=compile_oracle_card(record('Whenever this creature deals damage to a creature, destroy that creature at end of combat.','Creature — Snake'),capability_registry=registry)
        self.assertEqual('exact',ir.status,ir.material_residuals)
        source=SimpleNamespace(ref='source',object_id='source-id',logical_object_id='source@1',controller='A',owner='A')
        context={'source':'source','source_logical_object_id':'source@0','target_kind':'permanent','target_types':['creature'],'amount':1}
        host=SimpleNamespace(state=SimpleNamespace(active_player='A'))
        self.assertFalse(semantic_event_condition_matches(host,ir.faces[0].nodes[0].event_condition,source=source,context=context))
        source.logical_object_id='source@0'
        self.assertTrue(semantic_event_condition_matches(host,ir.faces[0].nodes[0].event_condition,source=source,context=context))

    def test_damage_permanent_heads_preserve_source_scope_combat_and_recipient(self):
        registry=load_default_capability_registry()
        for head,combat in (('this creature deals combat damage to a creature',True),
                ('this creature deals damage to a creature',False),('a Warrior you control deals combat damage to a creature',True),
                ('a creature you control deals damage to a creature',False)):
            with self.subTest(head=head):
                ir=compile_oracle_card(record('Whenever '+head+', destroy that creature at end of combat.','Creature — Snake'),
                    capability_registry=registry,capability_profile='commander_review')
                self.assertEqual('exact',ir.status,ir.material_residuals)
                node=ir.faces[0].nodes[0];self.assertEqual('damage.dealt',node.event);self.assertIsNone(node.target_schema)
                self.assertEqual('$event.damaged_permanent',node.effects[0]['object'])
                terms=node.event_condition['all']
                self.assertIn({'field':'target_kind','op':'eq','value':'permanent'},terms)
                self.assertIn({'field':'target_types','op':'contains_any','value':['creature']},terms)
                self.assertEqual(combat,{'field':'combat','op':'truthy','value':True} in terms)
                source_terms=terms[0].get('all',[terms[0]])
                if head.startswith('a '):
                    self.assertIn({'field':'source_controller','op':'eq','value':'$source.controller'},source_terms)
                    self.assertIn({'field':'source_subtypes' if head.startswith('a Warrior') else 'source_types',
                        'op':'contains_any','value':['warrior' if head.startswith('a Warrior') else 'creature']},source_terms)
                else:
                    self.assertIn({'field':'source','op':'eq','value':'$source.ref'},source_terms)
                    self.assertIn({'field':'source_logical_object_id','op':'eq','value':'$source.logical_object_id'},source_terms)

    def test_damage_next_untap_pair_requires_the_same_sealed_recipient_and_event(self):
        from quorune.rules.damage_permanent_recipients import damage_permanent_runtime_dependencies

        registry = load_default_capability_registry()
        reference = '$event.damaged_permanent'
        effects = ({'op': 'tap', 'card': reference}, {'op': 'prohibit_next_untap', 'card': reference})
        for head, body in (
            ('deals combat damage', "tap that creature and it doesn't untap during its controller's next untap step."),
            ('deals damage', "tap that creature. That creature doesn't untap during its controller's next untap step."),
        ):
            with self.subTest(head=head):
                oracle = f'Whenever this creature {head} to a creature, {body}'
                ir = compile_oracle_card(record(oracle, 'Creature — Snake'), capability_registry=registry)
                self.assertEqual('exact', ir.status, ir.material_residuals)
                node, = ir.faces[0].nodes
                self.assertEqual('damage.dealt', node.event)
                self.assertIsNone(node.target_schema)
                self.assertEqual(effects, node.effects)
                program = dict(event=node.event, active_zone='battlefield', target_schema=node.target_schema,
                               effects=node.effects, coverage=('tap-and-untap',), event_condition=node.event_condition)
                dependencies = damage_permanent_runtime_dependencies(SimpleNamespace(**program))
                self.assertIn('untap.step.prohibit_next_controller', dependencies)
                self.assertIn('trigger.event.damage_permanent_recipient', dependencies)
                for change in (
                    {'event': 'damage.received'},
                    {'effects': tuple(reversed(effects))},
                    {'effects': (effects[0], {**effects[1], 'card': '$event.block_counterpart'})},
                    {'event_condition': {'all': [term for term in node.event_condition['all']
                                                 if term.get('field') != 'target_types']}},
                ):
                    with self.subTest(change=change), self.assertRaises(ValueError):
                        damage_permanent_runtime_dependencies(SimpleNamespace(**{**program, **change}))

    def test_unrepresented_damage_source_groups_and_linked_recipient_bodies_stay_residual(self):
        registry=load_default_capability_registry()
        for text in ('Whenever one or more creatures you control deal damage to one or more creatures, destroy those creatures at end of combat.',
                'Whenever another creature deals damage to a creature, destroy that creature at end of combat.',
                'Whenever this creature deals damage to a creature with a counter on it, destroy that creature at end of combat.',
                'Whenever this creature deals damage to a creature, destroy that creature at end of combat. Draw a card.'):
            with self.subTest(text=text):
                self.assertNotEqual('exact',compile_oracle_card(record(text,'Creature — Snake'),capability_registry=registry).status)

    def test_recipient_capture_uses_the_damaged_creature_and_rejects_bad_public_facts(self):
        from quorune import damage_recipient_model as owner
        from quorune.delayed_object_actions import bind_delayed_object_instruction
        from quorune.event_counter_reference import resolve_sealed_event_object_value
        context={'source':'source','source_object_id':'source-id','source_logical_object_id':'source@0',
            'target':'recipient','target_object_id':'recipient-id','target_logical_object_id':'recipient@0',
            'target_kind':'permanent','target_types':['creature'],'amount':1}
        captured=owner.capture_damaged_permanent('damage.dealt',context)
        self.assertEqual({'reference':'recipient','logical_object_id':'recipient@0'},captured[owner.DAMAGE_PERMANENT_CONTEXT])
        card=SimpleNamespace(ref='recipient',logical_object_id='recipient@0',zone='battlefield',phased_out=False)
        host=SimpleNamespace(state=SimpleNamespace(cards={'recipient-id':card}),_stack_source_ref=lambda item:'source')
        item=SimpleNamespace(context={**captured,'source_logical_object_id':'source@0'})
        self.assertEqual((True,'recipient'),resolve_sealed_event_object_value(host,item,owner.DAMAGE_PERMANENT_OBJECT))
        card.logical_object_id='recipient@1'
        self.assertEqual((True,None),resolve_sealed_event_object_value(host,item,owner.DAMAGE_PERMANENT_OBJECT))
        effect={'op':'schedule_fixed_object_action','schema_version':1,'object':owner.DAMAGE_PERMANENT_OBJECT,
            'action':'destroy','timing':'end_of_combat'}
        self.assertEqual({'reference':'recipient','logical_object_id':'recipient@0'},bind_delayed_object_instruction(host,effect,item)['object'])
        for change in ({'target_kind':'player'},{'target_types':['land']},{'target_logical_object_id':None},
                {'target_object_id':''},{'target':''},{'amount':0},{'amount':True}):
            with self.subTest(change=change),self.assertRaises(ValueError):owner.capture_damaged_permanent('damage.dealt',{**context,**change})
        with self.assertRaises(ValueError):owner.capture_damaged_permanent('damage.received',context)

    def test_runtime_recipient_binding_rejects_wrong_event_unproved_subjects_and_unowned_bodies(self):
        from quorune.rules.damage_permanent_recipients import damage_permanent_runtime_dependencies
        conditions=[{'field':'source','op':'eq','value':'$source.ref'},
            {'field':'source_logical_object_id','op':'eq','value':'$source.logical_object_id'},
            {'field':'target_kind','op':'eq','value':'permanent'},
            {'field':'target_types','op':'contains_any','value':['creature']}]
        effect={'op':'schedule_fixed_object_action','schema_version':1,'object':'$event.damaged_permanent',
            'action':'destroy','timing':'end_of_combat'}
        program=SimpleNamespace(event='damage.dealt',active_zone='battlefield',target_schema=None,
            effects=(effect,),coverage=('fixed-delayed-object-action',),event_condition={'all':conditions})
        self.assertIn('trigger.event.damage_permanent_recipient',damage_permanent_runtime_dependencies(program))
        for change in ({'event':'damage.received'},{'active_zone':'hand'},{'target_schema':{'count':1}},
                {'event_condition':{'all':conditions[1:]}},{'event_condition':{'all':conditions[:2]}},
                {'event_condition':{'any':[{'all':conditions},conditions[0]]}},
                {'event_condition':{'all':[{'field':'source_controller','op':'eq','value':'$source.controller'},*conditions[1:]]}},
                {'effects':({'op':'execute','card':'$event.damaged_permanent'},)},{'coverage':()}):
            with self.subTest(change=change),self.assertRaises(ValueError):damage_permanent_runtime_dependencies(SimpleNamespace(**{**vars(program),**change}))

    def test_verified_recipient_capability_withdrawal_keeps_existing_player_damage(self):
        from capability_evidence_support import build_verified_capability_registry
        raw=read_capability_registry_document(ROOT/'quorune/rules/capability-registry.json')
        next(c for c in raw['capabilities'] if c['id']=='trigger.event.damage_permanent_recipient').update(status='blocked',blockers=['recipient authority withdrawn'])
        registry = build_verified_capability_registry(raw)
        self.assertNotEqual('exact',compile_oracle_card(record('Whenever this creature deals combat damage to a creature, destroy that creature at end of combat.','Creature — Snake'),capability_registry=registry).status)
        old=compile_oracle_card(record('Whenever this creature deals combat damage to a player, draw a card.','Creature — Snake'),capability_registry=registry)
        self.assertEqual('exact',old.status,old.material_residuals)

    def test_substituting_the_damage_source_for_the_recipient_is_killed(self):
        from quorune import damage_recipient_model as owner
        original=owner.capture_damaged_permanent
        def swapped(event,context):
            value=original(event,context)
            value[owner.DAMAGE_PERMANENT_CONTEXT]={'reference':context['source'],'logical_object_id':context['source_logical_object_id']}
            return value
        with patch.object(owner,'capture_damaged_permanent',side_effect=swapped):
            result=unittest.TestResult();DealtDamageRecipientTests('test_recipient_capture_uses_the_damaged_creature_and_rejects_bad_public_facts').run(result)
        self.assertFalse(result.errors,result.errors);self.assertTrue(result.failures)


class DamagedCreatureExileCompilerTests(unittest.TestCase):
    def test_damaged_creature_exile_requires_anchored_combat_and_one_immediate_instruction(self):
        from quorune.rules.damage_permanent_recipients import (
            DAMAGED_CREATURE_EXILE_CAPABILITY, damaged_creature_exile_effect,
            damage_permanent_runtime_dependencies,
        )

        text = 'Whenever this creature deals combat damage to a creature, exile that creature.'
        registry = load_default_capability_registry()

        def compile_text(material):
            return compile_oracle_card(record(material, 'Creature — Snake'), capability_registry=registry)

        ir = compile_text(text)
        self.assertEqual('exact', ir.status, ir.material_residuals)
        node, = ir.faces[0].nodes
        self.assertEqual((damaged_creature_exile_effect(),), node.effects)
        self.assertIsNone(node.target_schema)
        self.assertIn(DAMAGED_CREATURE_EXILE_CAPABILITY, node.capability_dependencies)
        program = dict(event=node.event, active_zone=node.active_zone, target_schema=None,
                       effects=node.effects, coverage=node.mechanics, event_condition=node.event_condition,
                       cost_schema=None, handlers=())
        self.assertIn(DAMAGED_CREATURE_EXILE_CAPABILITY,
                      damage_permanent_runtime_dependencies(SimpleNamespace(**program)))

        without_combat = {'all': [pred for pred in node.event_condition['all'] if pred.get('field') != 'combat']}
        with self.assertRaisesRegex(ValueError, "source's own combat damage"):
            damage_permanent_runtime_dependencies(SimpleNamespace(**{**program, 'event_condition': without_combat}))
        for material in (
            text.replace('combat damage', 'damage'),
            text.replace('this creature', 'a creature you control'),
            text.replace('to a creature', 'to a player'),
            text.replace('that creature', 'target creature'),
            text.replace('that creature.', 'that creature until end of turn.'),
            text + ' Draw a card.',
        ):
            with self.subTest(material=material):
                compiled = compile_text(material)
                self.assertFalse(any(
                    DAMAGED_CREATURE_EXILE_CAPABILITY in candidate.capability_dependencies
                    for face in compiled.faces for candidate in face.nodes
                ))

    def test_damaged_creature_exile_capability_withdrawal_and_omitted_combat_mutation(self):
        from copy import deepcopy
        from capability_evidence_support import build_verified_capability_registry
        from quorune.rules.damage_permanent_recipients import DAMAGED_CREATURE_EXILE_CAPABILITY

        text = 'Whenever this creature deals combat damage to a creature, exile that creature.'
        original = read_capability_registry_document(ROOT / 'quorune/rules/capability-registry.json')
        raw = deepcopy(original)
        next(row for row in raw['capabilities'] if row['id'] == DAMAGED_CREATURE_EXILE_CAPABILITY).update(
            status='blocked', blockers=['damaged creature exile authority withdrawn'],
        )
        registry = build_verified_capability_registry(raw)
        self.assertNotEqual('exact', compile_oracle_card(record(text, 'Creature — Snake'), capability_registry=registry).status)
        omitted_combat = 'quorune.rules.damage_permanent_recipients.is_source_combat_damage_to_creature'
        with patch(omitted_combat, return_value=True), self.assertRaises(AssertionError):
            self.test_damaged_creature_exile_requires_anchored_combat_and_one_immediate_instruction()
