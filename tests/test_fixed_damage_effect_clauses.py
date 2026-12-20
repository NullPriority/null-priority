from __future__ import annotations
from quorune.rules.capabilities import read_capability_registry_document

import copy
import json
from dataclasses import replace
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from common import DB_PATH, keep_all, load_assets, make_session, pass_fixture_stack
from quorune.carddb import CardDatabase, CardRecord
from quorune.compiler.damage_templates import (
    FixedDamageEffectTemplate,
    FixedDamageRecipient,
    activated_source_damage_effect_template,
    fixed_damage_effect_template,
    source_pronoun_damage_effect_template,
)
from quorune.compiler.direct_target import DirectPermanentTargetSpec
from quorune.compiler import damage_templates
from quorune.compiler.program_generation import _is_closed_effect_program
from quorune.oracle_ir import (
    compile_oracle_card,
    generated_programs,
    register_generated_programs,
)
from quorune.model import StackItem
from quorune.record import (
    authoritative_state_hash,
    checkpoint_envelope,
    replay_record,
)
from quorune.rules.capabilities import (
    capability_dependencies_for_node,
    load_default_capability_registry,
)
from quorune.rules import damage_capability_shapes
from quorune.semantics import SemanticProgram, SemanticRegistry


class FixedDamageEffectTemplateTests(unittest.TestCase):
    def test_nontarget_damage_to_you_binds_resolving_controller_and_preserves_damage(self):
        value=fixed_damage_effect_template('This creature deals 2 damage to you.',card_name='Constructed source')
        self.assertIsNotNone(value)
        self.assertIsNone(value.target_schema)
        self.assertEqual({'op':'damage','source':'$source','target':'$controller','amount':2},dict(value.effects[0]))
        self.assertNotIn('cr-115-targets',value.mechanics)
        required=capability_dependencies_for_node(effects=value.effects,target_schema=None,mechanic_ids=value.mechanics)
        self.assertIn('damage.result.player_life',required)

    def test_controller_damage_has_no_arbitrary_recipient_or_zero_amount_shape(self):
        for tail in ('you if you attacked this turn.','you. Draw a card.','its controller.'):
            self.assertIsNone(fixed_damage_effect_template('This creature deals 2 damage to '+tail,card_name='Constructed source'))
        effect={'op':'damage','source':'$source','target':'$controller','amount':2}
        for wrong in ({**effect,'amount':0},{**effect,'amount':True},{**effect,'target':'$owner'},{**effect,'extra':True}):
            self.assertFalse(damage_capability_shapes.fixed_damage_node_capabilities(effects=(wrong,),target_schema=None,mechanic_ids=('cr-120-damage',)))

    def test_typed_template_is_immutable_canonical_and_copy_isolated(self):
        template = FixedDamageEffectTemplate(
            amount=3,
            recipient=FixedDamageRecipient.CREATURE_OR_PLANESWALKER,
            source_kind="spell",
        )

        self.assertEqual("damage-creature-or-planeswalker-v1", template.template_id)
        self.assertEqual(
            (
                {
                    "op": "damage",
                    "source": "$source",
                    "target": "$target.0",
                    "amount": 3,
                },
            ),
            template.effects,
        )
        schema = template.target_schema
        self.assertIsNotNone(schema)
        schema["types_any"].append("battle")
        self.assertEqual(
            ["creature", "planeswalker"],
            template.target_schema["types_any"],
        )
        with self.assertRaisesRegex(ValueError, "positive"):
            FixedDamageEffectTemplate(
                amount=0,
                recipient=FixedDamageRecipient.CREATURE,
            )
        with self.assertRaisesRegex(ValueError, "source kind"):
            FixedDamageEffectTemplate(
                amount=1,
                recipient=FixedDamageRecipient.CREATURE,
                source_kind="arbitrary",
            )

    def test_whole_clause_parser_rejects_riders_and_open_grammar(self):
        accepted = fixed_damage_effect_template(
            "This land deals 2 damage to target opponent or planeswalker.",
            card_name="Fixture Land",
        )
        self.assertIsNotNone(accepted)
        self.assertEqual(
            FixedDamageRecipient.OPPONENT_OR_PLANESWALKER,
            accepted.recipient,
        )
        for text in (
            "Fixture deals 0 damage to target creature.",
            "Fixture deals X damage to target creature.",
            "Fixture deals 3 damage divided as you choose among two targets.",
            "Fixture deals 3 damage to target creature and you gain 3 life.",
            "If you control a Mountain, Fixture deals 3 damage to any target.",
            "Deal 3 damage to target creature.",
        ):
            with self.subTest(text=text):
                self.assertIsNone(
                    fixed_damage_effect_template(text, card_name="Fixture")
                )

    def test_combat_state_recipient_uses_shared_direct_target_schema(self):
        template = fixed_damage_effect_template(
            "Fixture deals 4 damage to target attacking or blocking creature.",
            card_name="Fixture",
        )

        self.assertIsNotNone(template)
        assert isinstance(template, FixedDamageEffectTemplate)
        self.assertEqual(
            DirectPermanentTargetSpec(
                types_any=("creature",),
                combat_state="attacking_or_blocking",
            ),
            template.target_spec,
        )
        self.assertEqual(
            "damage-creature-attacking-or-blocking-v1",
            template.template_id,
        )
        self.assertEqual(
            "attacking_or_blocking", template.target_schema["combat_state"]
        )

    def test_public_damage_predicates_share_the_direct_target_owner(self):
        cases = (
            (
                "target white or blue creature",
                {"colors_any": ["U", "W"], "types_any": ["creature"]},
            ),
            (
                "target creature or planeswalker that's white or blue",
                {
                    "colors_any": ["U", "W"],
                    "types_any": ["creature", "planeswalker"],
                },
            ),
            (
                "target creature without flying that's attacking you",
                {
                    "types_all": ["creature"],
                    "keywords_none": ["flying"],
                    "combat_state": "attacking_actor",
                },
            ),
            (
                "target attacking or blocking Spirit",
                {
                    "subtypes_any": ["spirit"],
                    "combat_state": "attacking_or_blocking",
                },
            ),
            (
                "target creature blocking it",
                {
                    "types_any": ["creature"],
                    "combat_state": "blocking_source",
                },
            ),
            (
                "target creature it's blocking",
                {
                    "types_any": ["creature"],
                    "combat_state": "blocked_by_source",
                },
            ),
        )
        for recipient, expected in cases:
            with self.subTest(recipient=recipient):
                template = fixed_damage_effect_template(
                    f"Fixture deals 3 damage to {recipient}.",
                    card_name="Fixture",
                )
                self.assertIsInstance(template, FixedDamageEffectTemplate)
                assert isinstance(template, FixedDamageEffectTemplate)
                for key, value in expected.items():
                    self.assertEqual(value, template.target_schema[key])

        aura = fixed_damage_effect_template(
            "This Aura deals 2 damage to any target.",
            card_name="Damage Aura",
        )
        self.assertIsInstance(aura, FixedDamageEffectTemplate)
        assert isinstance(aura, FixedDamageEffectTemplate)
        self.assertEqual("aura", aura.source_kind)

    def test_source_pronoun_has_one_closed_contextual_parser(self):
        template = source_pronoun_damage_effect_template(
            "It deals 2 damage to any target."
        )

        self.assertIsNotNone(template)
        self.assertEqual(FixedDamageRecipient.ANY_TARGET, template.recipient)
        self.assertEqual("damage-any-target-v1", template.template_id)
        self.assertEqual(
            template,
            activated_source_damage_effect_template(
                "It deals 2 damage to any target."
            ),
        )
        self.assertIsNone(
            fixed_damage_effect_template(
                "It deals 2 damage to any target.",
                card_name="Fixture",
            )
        )
        for text in (
            "It deals 0 damage to any target.",
            "It deals X damage to any target.",
            "It deals 2 damage divided as you choose among two targets.",
            "It deals 2 damage to itself.",
            "It deals 2 damage to target player or battle.",
            "It deals 2 damage to any target and you gain 2 life.",
        ):
            with self.subTest(text=text):
                self.assertIsNone(
                    source_pronoun_damage_effect_template(text)
                )

    def test_recipient_and_positive_amount_mutants_are_killed(self):
        def assert_exact_recipient() -> None:
            template = fixed_damage_effect_template(
                "Fixture deals 2 damage to any target.",
                card_name="Fixture",
            )
            self.assertIsNotNone(template)
            self.assertEqual(FixedDamageRecipient.ANY_TARGET, template.recipient)

        assert_exact_recipient()
        mutated_recipients = tuple(
            (
                phrase,
                (
                    FixedDamageRecipient.PLAYER
                    if phrase == "any target"
                    else recipient
                ),
            )
            for phrase, recipient in damage_templates._FIXED_DAMAGE_RECIPIENTS
        )
        with patch.object(
            damage_templates,
            "_FIXED_DAMAGE_RECIPIENTS",
            mutated_recipients,
        ):
            with self.assertRaises(AssertionError):
                assert_exact_recipient()

        effect = {
            "op": "damage",
            "source": "$source",
            "target": "$target.0",
            "amount": 0,
        }
        schema = FixedDamageEffectTemplate(
            amount=1,
            recipient=FixedDamageRecipient.CREATURE,
        ).target_schema

        def assert_zero_is_untrusted() -> None:
            dependencies = capability_dependencies_for_node(
                effects=(effect,),
                target_schema=schema,
                mechanic_ids=("cr-120-damage", "cr-115-targets"),
            )
            self.assertNotIn("damage.amount.positive", dependencies)

        assert_zero_is_untrusted()
        with patch.object(
            damage_capability_shapes,
            "_positive_int",
            lambda _value: True,
        ):
            with self.assertRaises(AssertionError):
                assert_zero_is_untrusted()


    def test_whole_source_damage_life_composition_preserves_source_and_controller_roles(self):
        registry=load_default_capability_registry()
        record=CardRecord(oracle_id='fixture:source-damage-life',name='Constructed Source Damage Life',
            mana_cost='{R}',mana_value=1,type_line='Creature — Goblin',oracle_text='',power='1',toughness='1',
            loyalty=None,defense=None,colors=('R',),color_identity=('R',),keywords=(),produced_mana=(),
            layout='normal',released_at='2026-01-01',legalities={'commander':'legal'},faces=(),raw={})
        body='It deals 2 damage to any target and you gain 2 life.'
        self.assertIsNone(source_pronoun_damage_effect_template(body))
        for prefix,event in (('Sacrifice this creature: ','activate'),
                ('When this creature enters, ','permanent.enter.self')):
            with self.subTest(event=event):
                ir=compile_oracle_card(replace(record,oracle_text=prefix+body),
                    capability_registry=registry,capability_profile='commander_review')
                self.assertEqual('exact',ir.status,ir.material_residuals)
                node,=ir.faces[0].nodes;self.assertEqual(event,node.event)
                self.assertEqual([{'op':'damage','source':'$source','target':'$target.0','amount':2},
                    {'op':'life','player':'$controller','delta':2}],list(node.effects))
                self.assertEqual(1,node.target_schema['count'])
                blocked=compile_oracle_card(replace(record,oracle_text=prefix+body.replace('gain 2 life','gain X life')),
                    capability_registry=registry,capability_profile='commander_review')
                self.assertNotEqual('exact',blocked.status);self.assertTrue(blocked.material_residuals)


class FixedDamageEffectCompilerTests(unittest.TestCase):
    def test_source_action_pronoun_damage_dependency_and_omission_fail_closed(self):
        from quorune.rules.capabilities import CapabilityRegistry
        text='Whenever this creature attacks, it deals 1 damage to any target.'
        record=replace(self.base,name='Fixture',oracle_text=text,type_line='Creature — Dinosaur',keywords=())
        self.assertEqual('exact',self.compile(text,type_line='Creature — Dinosaur').status)
        raw=read_capability_registry_document(Path(__file__).parents[1]/'quorune/rules/capability-registry.json')
        next(row for row in raw['capabilities'] if row['id']=='damage.amount.positive').update(status='blocked',blockers=['bound damage leaf withdrawn'])
        self.assertNotEqual('exact',compile_oracle_card(record,capability_registry=CapabilityRegistry(raw)).status)
        with patch('quorune.compiler.damage_templates._fixed_damage_instruction_template',return_value=None) as omitted:
            self.assertNotEqual('exact',self.compile(text,type_line='Creature — Dinosaur').status)
            self.assertEqual('exact',self.compile('When this creature enters, draw a card.',
                                                type_line='Creature — Dinosaur').status)
        self.assertTrue(omitted.called)

    def test_source_entry_return_declares_registered_bounce_dependency(self):
        from quorune.card_programs import bind_card_program_runtime
        from quorune.card_programs.adapters import compile_best_available_card_program
        from quorune.semantics import SemanticRegistry
        record=self.db.lookup('Trial of Zeal')
        program=compile_best_available_card_program(self.db,record,semantic_registry=SemanticRegistry(),
            capability_registry=self.capabilities,capability_profile='commander_review')
        binding=bind_card_program_runtime(program,capability_registry=self.capabilities,profile='commander_review')
        self.assertTrue(binding['strict_capability_ready'],binding['blockers'])
        from quorune.rules.entry_return_capability_shapes import fixed_entry_return_node_capabilities
        from quorune.compiler.fixed_entry_return_requirements import FIXED_ENTRY_RETURN_MECHANIC
        caps=fixed_entry_return_node_capabilities(effects=({'op':'bounce','card':'$source.zone_object'},),
            target_schema=None,mechanic_ids=(FIXED_ENTRY_RETURN_MECHANIC,'return-to-owner-hand'))
        self.assertEqual(('choice.controller.fixed_return_owner_hand','permanent.return.owner_hand'),caps)
        self.assertFalse(fixed_entry_return_node_capabilities(effects=({'op':'bounce','card':'$target.0'},),
            target_schema=None,mechanic_ids=(FIXED_ENTRY_RETURN_MECHANIC,)))

    def test_source_action_pronoun_damage_reuses_closed_target_leaf(self):
        for event in ('attacks','blocks','becomes blocked','deals combat damage to a player'):
            text='Whenever this creature '+event+', it deals 1 damage to any target.'
            ir=self.compile(text,type_line='Creature — Dinosaur')
            self.assertEqual('exact',ir.status,ir.material_residuals)
            node=ir.faces[0].nodes[0]
            self.assertEqual({'op':'damage','source':'$source','target':'$target.0','amount':1},node.effects[0])
            self.assertIsNotNone(node.target_schema)
        from quorune.event_damage_source_model import EventDamageSourceReference

        event = self.compile('Whenever a creature attacks, it deals 1 damage to any target.',
            type_line='Creature — Dinosaur')
        self.assertEqual('exact', event.status, event.material_residuals)
        self.assertEqual(EventDamageSourceReference('creature.attacks').to_dict(),
            event.faces[0].nodes[0].effects[0]['source'])
        for text in (
            'Whenever this creature attacks, create a token. It deals 1 damage to any target.',
            'Whenever this creature attacks, it deals X damage to any target.',
        ):
            self.assertNotEqual('exact',self.compile(text,type_line='Creature — Dinosaur').status)

    @classmethod
    def setUpClass(cls):
        cls.db = CardDatabase(DB_PATH)
        cls.base = cls.db.lookup("Lightning Bolt")
        cls.capabilities = load_default_capability_registry()

    @classmethod
    def tearDownClass(cls):
        cls.db.close()

    def compile(self, oracle_text: str, *, type_line: str = "Instant"):
        record = replace(
            self.base,
            name="Fixture",
            oracle_text=oracle_text,
            type_line=type_line,
            keywords=(),
        )
        return compile_oracle_card(
            record,
            capability_registry=self.capabilities,
            capability_profile="commander_review",
        )

    def test_closed_target_domains_lower_with_precise_capabilities(self):
        cases = {
            "target creature": (
                "damage-creature-v1",
                {
                    "zones": ["battlefield"],
                    "categories": ["permanent"],
                    "types_any": ["creature"],
                    "count": 1,
                },
                {
                    "damage.source.stack_current_or_lki",
                    "damage.amount.positive",
                    "damage.result.multitype_permanent",
                    "target.revalidate_resolution",
                },
            ),
            "target creature or planeswalker": (
                "damage-creature-or-planeswalker-v1",
                {
                    "zones": ["battlefield"],
                    "categories": ["permanent"],
                    "types_any": ["creature", "planeswalker"],
                    "count": 1,
                },
                {
                    "damage.source.stack_current_or_lki",
                    "damage.amount.positive",
                    "damage.result.multitype_permanent",
                    "target.revalidate_resolution",
                },
            ),
            "target player or planeswalker": (
                "damage-player-or-planeswalker-v1",
                {
                    "zones": ["player", "battlefield"],
                    "categories": ["player", "permanent"],
                    "predicate": "player_or_planeswalker",
                    "count": 1,
                },
                {
                    "damage.source.stack_current_or_lki",
                    "damage.amount.positive",
                    "damage.result.multitype_permanent",
                    "damage.result.player_life",
                    "target.revalidate_resolution",
                },
            ),
            "target opponent or planeswalker": (
                "damage-opponent-or-planeswalker-v1",
                {
                    "zones": ["player", "battlefield"],
                    "categories": ["player", "permanent"],
                    "predicate": "player_or_planeswalker",
                    "count": 1,
                    "player_relation": "opponent",
                },
                {
                    "damage.source.stack_current_or_lki",
                    "damage.amount.positive",
                    "damage.result.multitype_permanent",
                    "damage.result.player_life",
                    "target.revalidate_resolution",
                },
            ),
            "target player": (
                "damage-player-v1",
                {
                    "zones": ["player"],
                    "categories": ["player"],
                    "count": 1,
                },
                {
                    "damage.source.stack_current_or_lki",
                    "damage.amount.positive",
                    "damage.result.player_life",
                    "target.revalidate_resolution",
                },
            ),
            "target opponent": (
                "damage-opponent-v1",
                {
                    "zones": ["player"],
                    "categories": ["player"],
                    "count": 1,
                    "player_relation": "opponent",
                },
                {
                    "damage.source.stack_current_or_lki",
                    "damage.amount.positive",
                    "damage.result.player_life",
                    "target.revalidate_resolution",
                },
            ),
        }
        for phrase, (template_id, schema, dependencies) in cases.items():
            text = f"Fixture deals 3 damage to {phrase}."
            with self.subTest(phrase=phrase):
                ir = self.compile(text)
                node = ir.faces[0].nodes[0]
                self.assertEqual("exact", ir.status)
                self.assertTrue(node.exact)
                self.assertEqual(template_id, node.template_id)
                self.assertEqual(schema, node.target_schema)
                self.assertEqual(dependencies, set(node.capability_dependencies))
                self.assertEqual(
                    text,
                    ir.faces[0].oracle_text[node.span.start : node.span.end],
                )

    def test_each_opponent_is_untargeted_and_capability_closed(self):
        text = "Fixture deals 3 damage to each opponent."
        ir = self.compile(text)
        node = ir.faces[0].nodes[0]

        self.assertEqual("exact", ir.status)
        self.assertEqual("damage-each-opponent-v1", node.template_id)
        self.assertIsNone(node.target_schema)
        self.assertEqual(
            (
                {
                    "op": "damage_each_opponent",
                    "source": "$source",
                    "amount": 3,
                },
            ),
            node.effects,
        )
        self.assertEqual(
            {"damage.source.stack_current_or_lki", "damage.amount.positive", "damage.result.player_life"},
            set(node.capability_dependencies),
        )

    def test_spell_trigger_and_activated_contexts_share_one_lowering(self):
        contexts = (
            (
                "Fixture deals 2 damage to target creature.",
                "Instant",
                "spell_ability",
            ),
            (
                "When this creature enters, this creature deals 2 damage "
                "to target creature.",
                "Creature — Test",
                "triggered_ability",
            ),
            (
                "{1}, {T}: This creature deals 2 damage to target creature.",
                "Creature — Test",
                "activated_ability",
            ),
        )
        for text, type_line, kind in contexts:
            with self.subTest(kind=kind):
                ir = self.compile(text, type_line=type_line)
                node = ir.faces[0].nodes[0]
                self.assertEqual("exact", ir.status)
                self.assertEqual(kind, node.kind)
                self.assertEqual("damage-creature-v1", node.template_id)
                self.assertEqual(
                    {
                        "damage.source.stack_current_or_lki",
                        "damage.amount.positive",
                        "damage.result.multitype_permanent",
                        "target.revalidate_resolution",
                    },
                    set(node.capability_dependencies)
                    - {
                        "trigger.event.normalized_zone_change",
                        "trigger.placement.apnap",
                    },
                )

    def test_source_pronoun_reuses_damage_lowering_in_bound_source_contexts(self):
        cases = (
            (
                "Sacrifice this creature: It deals 1 damage to any target.",
                "Creature — Goblin",
                "activated_ability",
                None,
            ),
            (
                "When this creature enters, it deals 1 damage to any target.",
                "Creature — Archer",
                "triggered_ability",
                "permanent.enter.self",
            ),
            (
                "When this creature dies, it deals 1 damage to any target.",
                "Creature — Construct",
                "triggered_ability",
                "creature.dies.self",
            ),
        )
        for text, type_line, kind, event in cases:
            with self.subTest(kind=kind, event=event):
                ir = self.compile(text, type_line=type_line)
                node = ir.faces[0].nodes[0]
                self.assertEqual("exact", ir.status)
                self.assertEqual(kind, node.kind)
                self.assertEqual(event or "activate", node.event)
                self.assertEqual("damage-any-target-v1", node.template_id)
                self.assertEqual(
                    (
                        {
                            "op": "damage",
                            "source": "$source",
                            "target": "$target.0",
                            "amount": 1,
                        },
                    ),
                    node.effects,
                )
                if kind == "activated_ability":
                    self.assertTrue(node.cost["sacrifice_source"])

        unsupported = self.compile(
            "It deals 1 damage to any target.",
            type_line="Instant",
        )
        self.assertNotEqual("exact", unsupported.status)
        self.assertIsNone(unsupported.faces[0].nodes[0].template_id)

    def test_source_trigger_pronoun_rejects_unbounded_contexts_and_grammar(self):
        promoted = self.compile('When this creature leaves the battlefield, it deals 1 damage to any target.',
                                type_line='Creature — Goblin')
        self.assertEqual('exact', promoted.status, promoted.material_residuals)
        from quorune.event_damage_source_model import EventDamageSourceReference

        entry = self.compile("When another creature enters, it deals 1 damage to any target.",
            type_line="Creature — Goblin")
        self.assertEqual("exact", entry.status, entry.material_residuals)
        node, = entry.faces[0].nodes
        self.assertEqual({"all": [
            {"field": "types", "op": "contains_any", "value": ["creature"]},
            {"field": "card", "op": "ne", "value": "$source.ref"},
        ]}, node.event_condition)
        self.assertEqual("permanent.enter", node.event)
        self.assertEqual(EventDamageSourceReference("permanent.enter").to_dict(), node.effects[0]["source"])
        variants = (
            "When this creature enters, it deals X damage to any target.",
            "When this creature dies, it deals 2 damage divided as you choose "
            "among two targets.",
            "When this creature enters, it deals 2 damage to any target and "
            "you gain X life.",
        )
        for text in variants:
            with self.subTest(text=text):
                ir = self.compile(text, type_line="Creature — Goblin")
                self.assertNotEqual("exact", ir.status)
                self.assertIsNone(ir.faces[0].nodes[0].template_id)
                self.assertTrue(ir.material_residuals)

    def test_source_trigger_damage_handoff_mutant_is_killed(self):
        text = "When this creature dies, it deals 2 damage to any target."

        self.assertEqual(
            "exact",
            self.compile(text, type_line="Creature — Construct").status,
        )
        with patch(
            "quorune.compiler.source_self_effect_templates."
            "source_pronoun_damage_effect_template",
            return_value=None,
        ):
            mutated = self.compile(text, type_line="Creature — Construct")

        self.assertNotEqual("exact", mutated.status)
        self.assertIsNone(mutated.faces[0].nodes[0].template_id)
        self.assertTrue(mutated.material_residuals)

    def test_activated_source_pronoun_rejects_open_damage_grammar(self):
        for effect in (
            "It deals X damage to any target.",
            "It deals 2 damage divided as you choose among two targets.",
            "It deals 2 damage to itself.",
            "It deals 2 damage to target player or battle.",
            "It deals 2 damage to any target and you gain X life.",
        ):
            with self.subTest(effect=effect):
                ir = self.compile(
                    f"Sacrifice this creature: {effect}",
                    type_line="Creature — Goblin",
                )
                self.assertNotEqual("exact", ir.status)
                self.assertIsNone(ir.faces[0].nodes[0].template_id)
                self.assertTrue(ir.material_residuals)

    def test_unsupported_damage_variants_remain_material_residuals(self):
        composed = (
            "Fixture deals 3 damage to target creature and you gain 3 life."
        )
        self.assertIsNone(
            fixed_damage_effect_template(composed, card_name="Fixture")
        )
        for text in (
            "Fixture deals 0 damage to target creature.",
            "Fixture deals X damage to target creature.",
            "Fixture deals 3 damage divided as you choose among two targets.",
            "If you control a Mountain, Fixture deals 3 damage to any target.",
        ):
            with self.subTest(text=text):
                ir = self.compile(text)
                node = ir.faces[0].nodes[0]
                self.assertNotEqual("exact", ir.status)
                self.assertIsNone(node.template_id)
                self.assertTrue(ir.material_residuals)

    def test_capability_shape_matching_fails_closed(self):
        template = FixedDamageEffectTemplate(
            amount=3,
            recipient=FixedDamageRecipient.CREATURE,
            source_kind="named",
        )
        mechanics = template.mechanics
        schema = template.target_schema
        expected = {
            "damage.source.stack_current_or_lki",
            "damage.amount.positive",
            "damage.result.multitype_permanent",
            "target.revalidate_resolution",
        }
        self.assertEqual(
            expected,
            set(
                capability_dependencies_for_node(
                    effects=template.effects,
                    target_schema=schema,
                    mechanic_ids=mechanics,
                )
            ),
        )
        malformed_effects = (
            ({**template.effects[0], "amount": 0},),
            ({**template.effects[0], "amount": True},),
            ({**template.effects[0], "target": "$target.1"},),
            ({**template.effects[0], "unknown": 1},),
        )
        for effects in malformed_effects:
            with self.subTest(effects=effects):
                dependencies = capability_dependencies_for_node(
                    effects=effects,
                    target_schema=schema,
                    mechanic_ids=mechanics,
                )
                self.assertNotIn("damage.amount.positive", dependencies)
        self.assertNotIn(
            "damage.amount.positive",
            capability_dependencies_for_node(
                effects=template.effects,
                target_schema={**schema, "zones": ["hand"]},
                mechanic_ids=mechanics,
            ),
        )

    def test_exact_effect_promotion_is_unique_key_and_fail_closed(self):
        registry = SemanticRegistry(include_builtin_packs=False)
        result = register_generated_programs(
            self.db,
            registry,
            (
                self.db.lookup("Flame Slash"),
                self.db.lookup("Blood Cultist"),
                self.db.lookup("Mogg Fanatic"),
            ),
            capability_registry=self.capabilities,
            capability_profile="commander_review",
            promote_exact_effect_programs=True,
        )
        effect_programs = [
            program
            for program in registry.programs()
            if program.effects and not str(program.ability_id).startswith('trigger:')
        ]
        # Only effect promotion is enabled here. A newly compiled whole-card
        # trigger remains provisional until the separate trigger path is enabled.
        trigger_programs = [program for program in registry.programs()
            if str(program.ability_id).startswith('trigger:')]
        self.assertEqual(1, len(trigger_programs))
        self.assertEqual('provisional', trigger_programs[0].trust_level)
        self.assertEqual(
            3,
            result["exact_fixed_damage_programs_promoted"],
        )
        self.assertEqual(
            {"trusted"},
            {program.trust_level for program in effect_programs},
        )
        self.assertEqual(
            {"spell:front", "ability:ab1"},
            {program.ability_id for program in effect_programs},
        )

        duplicate_registry = SemanticRegistry(include_builtin_packs=False)
        duplicate = register_generated_programs(
            self.db,
            duplicate_registry,
            (self.db.lookup("Resupply"),),
            capability_registry=self.capabilities,
            capability_profile="commander_review",
            promote_exact_effect_programs=True,
        )
        self.assertEqual(
            0,
            duplicate["exact_fixed_damage_programs_promoted"],
        )
        self.assertEqual(1, duplicate["exact_effect_programs_promoted"])
        duplicate_programs = duplicate_registry.programs()
        self.assertEqual(1, len(duplicate_programs))
        self.assertEqual(
            ("life", "draw"),
            tuple(effect["op"] for effect in duplicate_programs[0].effects),
        )
        self.assertEqual("trusted", duplicate_programs[0].trust_level)
        self.assertFalse(duplicate_programs[0].requires_arbiter)

        unrelated_record = replace(
            self.base,
            name="Unrelated Fixture",
            oracle_text="Destroy target creature.",
            type_line="Instant",
            keywords=(),
        )
        unrelated_registry = SemanticRegistry(include_builtin_packs=False)
        unrelated = register_generated_programs(
            self.db,
            unrelated_registry,
            (unrelated_record,),
            capability_registry=self.capabilities,
            capability_profile="commander_review",
            promote_exact_effect_programs=True,
        )
        self.assertEqual(
            0,
            unrelated["exact_fixed_damage_programs_promoted"],
        )
        self.assertEqual(
            {"trusted"},
            {
                program.trust_level
                for program in unrelated_registry.programs()
            },
        )
        self.assertFalse(unrelated_registry.programs()[0].requires_arbiter)


class FixedDamageEffectRuntimeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db, cls.mishra, cls.zimone = load_assets()

    @classmethod
    def tearDownClass(cls):
        cls.db.close()

    def session_with_card(self, card_name: str, *, players: int, seed: int):
        deck = copy.deepcopy(self.mishra)
        replaceable_entry = next(
            entry for entry in deck.entries if entry.board == "mainboard"
        )
        replaceable_entry.name = card_name
        session = make_session(
            self.db,
            deck,
            self.zimone,
            players=players,
            seed=seed,
            auto_pass_empty=False,
        )
        keep_all(session)
        engine = session.engine
        engine.permissions.invalidate_current()
        engine.state.pending_decision = None
        engine.state.priority_player = None
        engine.state.priority_passes = []
        session.commands.clear()
        session.decisions.clear()
        return session

    @staticmethod
    def stage_spell(session, source, program, *, targets=()):
        engine = session.engine
        engine._remove_from_zone(source)
        engine._reset_zone_change(source, "stack")
        source.zone = "stack"
        source.controller = "A"
        engine.state.stack.append(
            StackItem(
                stack_id=f"stack:{source.ref}",
                ref=f"S-{source.ref}",
                kind="spell",
                controller="A",
                label=source.printed_name,
                card_object_id=source.object_id,
                source_object_id=source.object_id,
                semantic_key=program.key,
                targets=list(targets),
                default_destination="graveyard",
                visibility=list(engine.seats),
                context={"targets_chosen_at_creation": True},
            )
        )
        engine.state.active_player = "A"
        engine.state.started = True
        engine.state.phase = "precombat_main"
        engine.state.step = "main"
        engine._grant_priority("A")
        engine._issue_priority("A")
        session.initial_checkpoint = checkpoint_envelope(engine.state)
        session.commands.clear()
        session.decisions.clear()

    @staticmethod
    def pass_stack(session):
        pass_fixture_stack(session)

    def assert_replays(self, session):
        expected_hash = authoritative_state_hash(session.state)
        with tempfile.TemporaryDirectory() as temporary:
            record_dir = Path(temporary) / "fixed-damage-effect-record"
            session.save(record_dir)
            replay = replay_record(record_dir, self.db, verify=True)
        self.assertTrue(replay["ok"], replay)
        self.assertEqual(expected_hash, replay["final_state_hash"])

    def test_same_spell_clauses_compile_as_one_canonical_program(self):
        record = self.db.lookup("Playful Shove")
        programs = generated_programs(
            self.db,
            record,
            trust_level="trusted",
            capability_registry=load_default_capability_registry(),
            capability_profile="commander_review",
        )

        self.assertEqual(1, len(programs))
        program = programs[0]
        self.assertEqual(f"{record.oracle_id}:spell:front", program.key)
        self.assertEqual(
            ["damage", "draw"],
            [row["op"] for row in program.effects],
        )
        self.assertEqual(
            "composed-spell-effect-sequence-v1",
            program.provenance["template_id"],
        )
        self.assertEqual(
            ["damage-any-target-v1", "draw-controller-v1"],
            [
                row["template_id"]
                for row in program.provenance["components"]
            ],
        )
        self.assertEqual(
            [
                {"start": 0, "end": 43, "line": 1},
                {"start": 44, "end": 56, "line": 2},
            ],
            program.provenance["source_spans"],
        )
        self.assertEqual(
            {
                "damage.source.stack_current_or_lki",
                "damage.amount.positive",
                "damage.result.multitype_permanent",
                "damage.result.player_life",
                "target.public.player_or_damageable_permanent",
                "zone.draw.library_to_hand",
            },
            set(program.capability_dependencies),
        )

    def test_same_spell_composition_fails_closed_for_two_target_contracts(self):
        original = self.db.lookup("Playful Shove")
        unsupported = replace(
            original,
            oracle_id="00000000-0000-4000-8000-000000001205",
            name="Two Independent Targets",
            oracle_text=(
                "Two Independent Targets deals 1 damage to any target.\n"
                "Two Independent Targets deals 1 damage to any target."
            ),
        )

        self.assertEqual(
            [],
            generated_programs(
                self.db,
                unsupported,
                capability_registry=load_default_capability_registry(),
                capability_profile="commander_review",
            ),
        )

    def test_same_spell_composition_fails_closed_for_unresolved_clause(self):
        original = self.db.lookup("Playful Shove")
        unsupported = replace(
            original,
            oracle_id="00000000-0000-4000-8000-000000001206",
            name="Partially Understood Spell",
            oracle_text=(
                "Partially Understood Spell deals 1 damage to any target.\n"
                "Perform an unrepresented impossible instruction."
            ),
        )

        self.assertEqual(
            [],
            generated_programs(
                self.db,
                unsupported,
                capability_registry=load_default_capability_registry(),
                capability_profile="commander_review",
            ),
        )

    def test_same_spell_composition_round_trips_and_rejects_tampering(self):
        record = self.db.lookup("Playful Shove")
        program = generated_programs(
            self.db,
            record,
            trust_level="trusted",
            capability_registry=load_default_capability_registry(),
            capability_profile="commander_review",
        )[0]
        serialized = program.to_dict()
        reconstructed = SemanticProgram.from_dict(copy.deepcopy(serialized))

        self.assertEqual(serialized, reconstructed.to_dict())
        self.assertTrue(_is_closed_effect_program(reconstructed))

        tampered = copy.deepcopy(serialized)
        tampered["provenance"]["components"][1]["effect_count"] = 2
        self.assertFalse(
            _is_closed_effect_program(SemanticProgram.from_dict(tampered))
        )

        malformed = SemanticProgram.from_dict(copy.deepcopy(serialized))
        malformed.provenance["components"][0][
            "capability_dependencies"
        ] = [{}]
        self.assertFalse(_is_closed_effect_program(malformed))

        unknown = copy.deepcopy(serialized)
        unknown["provenance"]["components"][0]["unexpected"] = True
        self.assertFalse(
            _is_closed_effect_program(SemanticProgram.from_dict(unknown))
        )

    def test_compiled_target_offer_resolves_and_replays_exactly(self):
        session = self.session_with_card(
            "Flame Slash",
            players=2,
            seed=12011501,
        )
        engine = session.engine
        source = next(
            card
            for card in engine.state.cards.values()
            if card.owner == "A" and card.printed_name == "Flame Slash"
        )
        target = next(
            card
            for card in engine.state.cards.values()
            if card.owner == "B"
            and (
                record := engine.card_record(card)
            ) is not None
            and "creature" in record.type_line.casefold()
        )
        engine.move_card(
            target.object_id,
            "battlefield",
            controller="B",
            log=False,
        )
        target.counters["+1/+1"] = 10
        program = next(
            candidate
            for candidate in engine.semantics.programs_for_oracle(
                source.oracle_id
            )
            if candidate.event == "resolve"
        )

        self.assertEqual("trusted", program.trust_level)
        self.assertFalse(program.requires_arbiter)
        public_schema = engine._public_target_schema(
            "A",
            program.target_schema,
            source_ref=source.ref,
        )
        self.assertIn(target.ref, public_schema["legal_refs"])
        self.assertNotIn("B", public_schema["legal_refs"])

        self.stage_spell(session, source, program, targets=(target.ref,))
        self.pass_stack(session)

        self.assertEqual(4, target.marked_damage)
        self.assertEqual("graveyard", source.zone)
        self.assert_replays(session)

    def test_any_target_damage_then_draw_revalidates_and_draws_privately(self):
        session = self.session_with_card(
            "Playful Shove",
            players=2,
            seed=12011505,
        )
        engine = session.engine
        source = next(
            card
            for card in engine.state.cards.values()
            if card.owner == "A" and card.printed_name == "Playful Shove"
        )
        target = next(
            card
            for card in engine.state.cards.values()
            if card.owner == "B"
            and (record := engine.card_record(card)) is not None
            and "creature" in record.type_line.casefold()
        )
        engine.move_card(
            target.object_id,
            "battlefield",
            controller="B",
            log=False,
        )
        target.counters["+1/+1"] = 10
        program = next(
            candidate
            for candidate in engine.semantics.programs_for_oracle(
                source.oracle_id
            )
            if candidate.event == "resolve"
        )
        top = engine.state.players["A"].zones["library"][-1]
        top_ref = engine.state.cards[top].ref
        hand_before = len(engine.state.players["A"].zones["hand"])

        self.assertEqual("trusted", program.trust_level)
        self.assertFalse(program.requires_arbiter)
        self.assertEqual(
            ["damage", "draw"],
            [effect["op"] for effect in program.effects],
        )
        public_schema = engine._public_target_schema(
            "A",
            program.target_schema,
            source_ref=source.ref,
        )
        self.assertIn(target.ref, public_schema["legal_refs"])
        self.assertIn("B", public_schema["legal_refs"])

        self.stage_spell(session, source, program, targets=(target.ref,))
        self.pass_stack(session)

        self.assertEqual(1, target.marked_damage)
        self.assertEqual(
            hand_before + 1,
            len(engine.state.players["A"].zones["hand"]),
        )
        self.assertIn(top, engine.state.players["A"].zones["hand"])
        self.assertNotIn(
            top_ref,
            {
                card["id"]
                for card in session.packet("pilot:B", full=True)["state"][
                    "players"
                ]["A"].get("hand", [])
            },
        )
        self.assertEqual("graveyard", source.zone)
        self.assert_replays(session)

    def test_compiled_each_opponent_is_simultaneous_and_replays(self):
        session = self.session_with_card(
            "Breath of Malfegor",
            players=4,
            seed=12011502,
        )
        engine = session.engine
        source = next(
            card
            for card in engine.state.cards.values()
            if card.owner == "A"
            and card.printed_name == "Breath of Malfegor"
        )
        program = next(
            candidate
            for candidate in engine.semantics.programs_for_oracle(
                source.oracle_id
            )
            if candidate.event == "resolve"
        )
        self.assertEqual("trusted", program.trust_level)
        self.assertIsNone(program.target_schema)

        self.stage_spell(session, source, program)
        self.pass_stack(session)

        self.assertEqual(40, engine.state.players["A"].life)
        self.assertEqual(
            {"B": 35, "C": 35, "D": 35},
            {
                seat: engine.state.players[seat].life
                for seat in ("B", "C", "D")
            },
        )
        damage_events = [
            event
            for event in engine.state.events
            if event.code == "effect.damage"
        ]
        self.assertTrue(damage_events)
        self.assertEqual(
            ["B", "C", "D"],
            damage_events[-1].details["opponents"],
        )
        self.assert_replays(session)

    def test_compiled_activation_offer_executes_and_replays(self):
        session = self.session_with_card(
            "Blood Cultist",
            players=2,
            seed=12011504,
        )
        engine = session.engine
        source = next(
            card
            for card in engine.state.cards.values()
            if card.owner == "A" and card.printed_name == "Blood Cultist"
        )
        target = next(
            card
            for card in engine.state.cards.values()
            if card.owner == "B"
            and (
                record := engine.card_record(card)
            ) is not None
            and "creature" in record.type_line.casefold()
        )
        engine.move_card(
            source.object_id,
            "battlefield",
            controller="A",
            tapped=False,
            log=False,
        )
        engine.move_card(
            target.object_id,
            "battlefield",
            controller="B",
            tapped=False,
            log=False,
        )
        target.counters["+1/+1"] = 10
        engine.state.players["A"].turns_begun = 1
        source.acquired_control_turn_count = 0
        engine._grant_priority("A")
        engine.pump()
        packet = session.packet("pilot:A", full=True)
        action = next(
            row
            for row in packet["decision"]["ctx"]["legal"]["actions"]
            if row["id"] == f"activate:{source.ref}:ab1"
        )
        session.initial_checkpoint = checkpoint_envelope(engine.state)
        session.commands.clear()
        session.decisions.clear()

        self.assertIn(target.ref, action["target_schema"]["legal_refs"])
        self.assertNotIn("B", action["target_schema"]["legal_refs"])
        before_rejection = authoritative_state_hash(engine.state)
        rejected = session.act(
            "pilot:A",
            {
                "action_id": action["id"],
                "targets": ["B"],
            },
        )
        self.assertFalse(rejected.ok)
        self.assertFalse(source.tapped)
        self.assertFalse(engine.state.stack)
        self.assertEqual(before_rejection, authoritative_state_hash(engine.state))
        source = engine.state.cards[source.object_id]
        target = engine.state.cards[target.object_id]

        result = session.act(
            "pilot:A",
            {
                "action_id": action["id"],
                "targets": [target.ref],
            },
        )
        self.assertTrue(result.ok, result.summary)
        self.assertTrue(source.tapped)
        self.assertEqual(source.object_id, engine.state.stack[-1].source_object_id)

        self.pass_stack(session)

        self.assertEqual(1, target.marked_damage)
        self.assert_replays(session)

    def test_activated_source_pronoun_survives_sacrifice_and_replays(self):
        session = self.session_with_card(
            "Mogg Fanatic",
            players=2,
            seed=12011505,
        )
        engine = session.engine
        source = next(
            card
            for card in engine.state.cards.values()
            if card.owner == "A" and card.printed_name == "Mogg Fanatic"
        )
        target = next(
            card
            for card in engine.state.cards.values()
            if card.owner == "B"
            and (
                record := engine.card_record(card)
            ) is not None
            and "creature" in record.type_line.casefold()
        )
        engine.move_card(
            source.object_id,
            "battlefield",
            controller="A",
            tapped=False,
            log=False,
        )
        engine.move_card(
            target.object_id,
            "battlefield",
            controller="B",
            tapped=False,
            log=False,
        )
        target.counters["+1/+1"] = 10
        engine.state.players["A"].turns_begun = 1
        source.acquired_control_turn_count = 0
        engine._grant_priority("A")
        engine.pump()
        packet = session.packet("pilot:A", full=True)
        action = next(
            row
            for row in packet["decision"]["ctx"]["legal"]["actions"]
            if row["id"] == f"activate:{source.ref}:ab1"
        )
        session.initial_checkpoint = checkpoint_envelope(engine.state)
        session.commands.clear()
        session.decisions.clear()

        self.assertIn(target.ref, action["target_schema"]["legal_refs"])
        before_rejection = authoritative_state_hash(engine.state)
        rejected = session.act(
            "pilot:A",
            {"action_id": action["id"], "targets": ["missing-target"]},
        )
        self.assertFalse(rejected.ok)
        self.assertEqual("battlefield", source.zone)
        self.assertFalse(engine.state.stack)
        self.assertEqual(before_rejection, authoritative_state_hash(engine.state))
        source = engine.state.cards[source.object_id]
        target = engine.state.cards[target.object_id]

        result = session.act(
            "pilot:A",
            {"action_id": action["id"], "targets": [target.ref]},
        )
        self.assertTrue(result.ok, result.summary)
        self.assertEqual("graveyard", source.zone)
        self.assertTrue(engine.state.stack)
        self.assertEqual(
            source.object_id,
            engine.state.stack[-1].source_object_id,
        )

        self.pass_stack(session)

        self.assertEqual(1, target.marked_damage)
        self.assert_replays(session)

    def test_source_death_damage_trigger_uses_last_known_source_and_replays(self):
        session = self.session_with_card(
            "Perilous Myr",
            players=2,
            seed=12011507,
        )
        engine = session.engine
        source = next(
            card
            for card in engine.state.cards.values()
            if card.owner == "A" and card.printed_name == "Perilous Myr"
        )
        target = next(
            card
            for card in engine.state.cards.values()
            if card.owner == "B"
            and (record := engine.card_record(card)) is not None
            and "creature" in record.type_line.casefold()
        )
        engine.move_card(
            source.object_id,
            "battlefield",
            controller="A",
            semantic_events=False,
            log=False,
        )
        engine.move_card(
            target.object_id,
            "battlefield",
            controller="B",
            semantic_events=False,
            log=False,
        )
        target.counters["+1/+1"] = 10
        program = next(
            candidate
            for candidate in engine.semantics.programs_for_oracle(
                source.oracle_id
            )
            if candidate.event == "creature.dies.self"
        )
        self.assertEqual("trusted", program.trust_level)
        previous_identity = source.logical_object_id
        engine.move_card(
            source.object_id,
            "graveyard",
            reason="fixed source-pronoun damage trigger witness",
            semantic_events=True,
        )
        engine._stabilize()

        item = next(
            value
            for value in engine.state.stack
            if value.semantic_key == program.key
        )
        self.assertEqual(source.object_id, item.source_object_id)
        self.assertEqual(previous_identity, item.context["card_object_identity"])
        self.assertEqual("semantic.target", engine.state.pending_decision.kind)
        self.assertIsNone(session.packet("pilot:B", full=True)["decision"])
        session.initial_checkpoint = checkpoint_envelope(engine.state)
        session.commands.clear()
        session.decisions.clear()
        selected = session.act(
            "pilot:A",
            {"action_id": "choose", "targets": [target.ref]},
        )
        self.assertTrue(selected.ok, selected.summary)

        self.pass_stack(session)

        self.assertEqual("graveyard", source.zone)
        self.assertEqual(2, target.marked_damage)
        self.assert_replays(session)

    def test_sacrificed_source_target_fizzles_after_revalidation(self):
        session = self.session_with_card(
            "Mogg Fanatic",
            players=2,
            seed=12011506,
        )
        engine = session.engine
        source = next(
            card
            for card in engine.state.cards.values()
            if card.owner == "A" and card.printed_name == "Mogg Fanatic"
        )
        engine.move_card(
            source.object_id,
            "battlefield",
            controller="A",
            tapped=False,
            log=False,
        )
        engine.state.players["A"].turns_begun = 1
        source.acquired_control_turn_count = 0
        engine._grant_priority("A")
        engine.pump()
        packet = session.packet("pilot:A", full=True)
        action = next(
            row
            for row in packet["decision"]["ctx"]["legal"]["actions"]
            if row["id"] == f"activate:{source.ref}:ab1"
        )
        source_ref = source.ref
        session.initial_checkpoint = checkpoint_envelope(engine.state)
        session.commands.clear()
        session.decisions.clear()

        self.assertIn(source_ref, action["target_schema"]["legal_refs"])
        result = session.act(
            "pilot:A",
            {"action_id": action["id"], "targets": [source_ref]},
        )
        self.assertTrue(result.ok, result.summary)
        self.assertEqual("graveyard", source.zone)

        self.pass_stack(session)

        self.assertFalse(engine.state.stack)
        self.assertFalse(
            any(event.code == "effect.damage" for event in engine.state.events)
        )
        self.assert_replays(session)

    def test_opponent_or_planeswalker_relation_is_multiplayer_exact(self):
        session = self.session_with_card(
            "Burning Fields",
            players=4,
            seed=12011503,
        )
        engine = session.engine
        source = next(
            card
            for card in engine.state.cards.values()
            if card.owner == "A" and card.printed_name == "Burning Fields"
        )
        planeswalker = next(
            card
            for card in engine.state.cards.values()
            if (
                record := engine.card_record(card)
            ) is not None
            and "planeswalker" in record.type_line.casefold()
        )
        ordinary_creature = next(
            card
            for card in engine.state.cards.values()
            if (
                record := engine.card_record(card)
            ) is not None
            and "creature" in record.type_line.casefold()
            and "planeswalker" not in record.type_line.casefold()
        )
        engine.move_card(
            planeswalker.object_id,
            "battlefield",
            controller="A",
            log=False,
        )
        engine.move_card(
            ordinary_creature.object_id,
            "battlefield",
            controller="B",
            log=False,
        )
        program = next(
            candidate
            for candidate in engine.semantics.programs_for_oracle(
                source.oracle_id
            )
            if candidate.event == "resolve"
        )

        public_schema = engine._public_target_schema(
            "A",
            program.target_schema,
            source_ref=source.ref,
        )
        legal_refs = set(public_schema["legal_refs"])
        self.assertTrue({"B", "C", "D"}.issubset(legal_refs))
        self.assertNotIn("A", legal_refs)
        self.assertIn(planeswalker.ref, legal_refs)
        self.assertNotIn(ordinary_creature.ref, legal_refs)


if __name__ == "__main__":
    unittest.main()


class ControllerDamageRuntimeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from common import ROOT
        from scripts.build_test_database import build_fixture_database
        from quorune.deck import DeckDefinition,DeckEntry
        cls.temporary=tempfile.TemporaryDirectory();path=Path(cls.temporary.name)/'controller-damage.sqlite3'
        build_fixture_database([ROOT/'tests/fixtures/bound-effect-program-cards.json',ROOT/'tests/fixtures/controller-damage-cards.json'],path)
        cls.db=CardDatabase(path);cls.registry=load_default_capability_registry()
        cls.deck=DeckDefinition('Controller damage',[DeckEntry('Generic Bound Commander',1,'commander'),DeckEntry('Generic Bound Plains',30)],['Generic Bound Commander'])
    @classmethod
    def tearDownClass(cls):cls.db.close();cls.temporary.cleanup()
    from test_bound_effect_programs import BoundEffectProgramRuntimeTests as _Witnesses
    session=_Witnesses.session
    add=_Witnesses.add
    checkpoint=_Witnesses.checkpoint
    replay=_Witnesses.replay
    ready=_Witnesses.ready
    resolve=_Witnesses.resolve

    def test_original_lava_hounds_entry_damage_keeps_locked_trigger_controller_and_replays(self):
        from quorune.card_programs.adapters import compile_best_available_card_program
        from quorune.card_programs import bind_card_program_runtime
        s=self.session(361001);e=s.engine;source=self.add(e,'Lava Hounds',zone='hand')
        p=compile_best_available_card_program(self.db,self.db.lookup('Lava Hounds'),semantic_registry=e.semantics,capability_registry=self.registry,capability_profile='commander_review')
        self.assertTrue(bind_card_program_runtime(p,capability_registry=self.registry,profile='commander_review')['strict_capability_ready'])
        action=self.ready(s,source,{'R':2,'C':2});self.checkpoint(s)
        life={seat:e.state.players[seat].life for seat in 'ABCD'}
        accepted=s.act('pilot:A',{'action_id':action['id'],'pay':'auto'});self.assertTrue(accepted.ok,accepted.summary)
        for _ in range(16):
            if e.state.cards[source.object_id].zone=='battlefield':break
            accepted=s.act(s.pending_principals()[0],{'action_id':'pass'});self.assertTrue(accepted.ok,accepted.summary)
        self.assertEqual('battlefield',e.state.cards[source.object_id].zone);self.assertEqual(1,len(e.state.stack))
        self.replay(s,load=True);e.change_control(source.object_id,'B',reason='locked damage trigger controller');self.checkpoint(s)
        self.resolve(s);self.assertEqual(life['A']-4,e.state.players['A'].life)
        for seat in 'BCD':self.assertEqual(life[seat],e.state.players[seat].life)
        projection=json.dumps(s.projector._snapshot('pilot:D'),sort_keys=True)
        for seat in 'ABC':
            for oid in e.state.players[seat].zones['hand']:self.assertNotIn(e.state.cards[oid].ref,projection)
        self.replay(s,load=True)

    def test_original_city_of_brass_tap_trigger_is_separate_from_immediate_mana_and_replays(self):
        s=self.session(361002);e=s.engine;source=self.add(e,'City of Brass')
        self.ready(s,source,{});actions=s.packet('pilot:A',full=True)['decision']['ctx']['legal']['actions']
        action=next(row for row in actions if row.get('source')==source.ref);self.checkpoint(s);life=e.state.players['A'].life
        accepted=s.act('pilot:A',{'action_id':action['id'],'mana_output':{'U':1}});self.assertTrue(accepted.ok,accepted.summary)
        self.assertEqual(1,e.state.players['A'].mana_pool['U']);self.assertEqual(life,e.state.players['A'].life)
        self.assertTrue(e.state.cards[source.object_id].tapped);self.assertEqual(1,len(e.state.stack))
        self.resolve(s);self.assertEqual(life-1,e.state.players['A'].life);self.replay(s,load=True)

    def test_original_aftershock_target_destruction_and_controller_damage_resolve_in_order(self):
        s=self.session(361003);e=s.engine;source=self.add(e,'Aftershock',zone='hand');target=self.add(e,'Generic Bound Body',seat='B')
        action=self.ready(s,source,{'R':2,'C':2});self.checkpoint(s);life=e.state.players['A'].life
        accepted=s.act('pilot:A',{'action_id':action['id'],'targets':[target.ref],'pay':'auto'})
        self.assertTrue(accepted.ok,accepted.summary);self.resolve(s)
        self.assertEqual('graveyard',e.state.cards[target.object_id].zone);self.assertEqual(life-3,e.state.players['A'].life)
        self.assertEqual('graveyard',e.state.cards[source.object_id].zone);self.replay(s,load=True)

    def test_controller_damage_lowering_omission_mutant_is_killed(self):
        from quorune.compiler.damage_templates import FixedDamageEffectTemplate,FixedDamageRecipient
        original=FixedDamageEffectTemplate.effects.fget
        def mutated(value):
            if value.recipient is FixedDamageRecipient.CONTROLLER:
                return ({'op':'damage','source':'$source','target':'$controller','amount':0},)
            return original(value)
        with patch.object(FixedDamageEffectTemplate,'effects',property(mutated)):
            with self.assertRaises(AssertionError):
                self.test_original_lava_hounds_entry_damage_keeps_locked_trigger_controller_and_replays()
