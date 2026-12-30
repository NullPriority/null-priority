from __future__ import annotations
import scenario_protocol_fixture as scenario
from quorune.rules.capabilities import read_capability_registry_document

from dataclasses import replace
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from common import ROOT, change_permanent_counter, make_rules_fixture_session
from common import add_fixture_permanent
from common import load_fixture_decks
from common import minimal_card_record
from quorune.carddb import CardDatabase, CardRecord
from quorune.compiler.fixed_target_effect_sequences import (
    FIXED_TARGET_CHARACTERISTIC_KEYWORDS,
    fixed_target_effect_sequence_template,
    fixed_target_zone_object_keyword_sequence_template,
)
from quorune.compiler.direct_target import DIRECT_NONCREATURE_SUBTYPES
from quorune.continuous_effect_model import ContinuousEffectDuration
from quorune.continuous_effect_state import (
    expire_end_of_turn_continuous_effects,
)
from quorune.compiler.target_effect_corpus_assurance import (
    REJECTION_CATEGORIES,
    SEQUENCE_TEMPLATE_ID,
    STANDALONE_TEMPLATE_ID,
    SUPPORTED_CONTEXTS,
    TargetEffectAssuranceError,
    TargetEffectCorpusCollector,
    synthetic_target_effect_contract,
    validate_target_effect_assurance,
)
from quorune.flashback import FLASHBACK_CAST_OPTION_ID
from quorune.model import CardInstance, StackItem
from quorune.keyword_counters import (
    KEYWORD_COUNTER_MECHANICS,
    KeywordCounterError,
    keyword_counter_abilities,
    keyword_counter_mechanic,
)
from quorune.zone_object_keyword_model import ZONE_OBJECT_KEYWORDS
from quorune.oracle_ir import compile_oracle_card, register_generated_programs
from quorune.projection import StateProjector
from quorune.record import (
    authoritative_state_hash,
    checkpoint_envelope,
    replay_record,
)
from quorune.rules.capabilities import (
    CapabilityRegistry,
    capability_dependencies_for_node,
    load_default_capability_registry,
)
from quorune.session import CommanderSession
from quorune.semantic_runtime import (
    GrantZoneObjectKeywordHandler,
    ReadOnlyHandlerContext,
    SemanticSourceContext,
    SemanticNodeError,
)
from quorune.semantics import SemanticProgram
from fixture_db_support import build_fixture_card_database
from inherited_composition_fixture import InheritedNativeFixture
from native_database_fixture import finish_native_database, native_database_teardown
from runtime_assertion_support import assert_rejected_action_preserves_state_hash
from scripts.build_test_database import build_fixture_database
from common import assert_saved_fixture_replay
from engine_advance_support import (
    enter_main_grant_and_reset_checkpoint,
    reset_session_checkpoint_and_logs,
    start_precombat_main,
)


REGISTRY_PATH = ROOT / "quorune" / "rules" / "capability-registry.json"
SEQUENCE_CAPABILITY = "resolution.effect_sequence.fixed_target"


def focused_card_database(directory: str) -> CardDatabase:
    return build_fixture_card_database(directory, "fixed-target-sequences.sqlite3", ('scryfall-exact-lists.json', 'counter-replacement-cards.json', 'qualified-target-characteristic-cards.json', 'angelfire-ignition-cards.json'))


class FixedTargetEffectSequenceCompilerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.capabilities = load_default_capability_registry()

    def record(self, text: str, *, type_line: str = "Instant") -> CardRecord:
        return minimal_card_record(
            oracle_id="fixed-target-compiler-fixture",
            name="Fixture",
            mana_cost="{1}",
            mana_value=1.0,
            type_line=type_line,
            oracle_text=text,
            power="1" if "Creature" in type_line else None,
            toughness="1" if "Creature" in type_line else None,
            released_at="2000-01-01",
        )

    def compile(self, text: str, *, type_line: str = "Instant"):
        return compile_oracle_card(
            self.record(text, type_line=type_line),
            capability_registry=self.capabilities,
            capability_profile="commander_review",
        )

    def test_corpus_assurance_contract_covers_every_closed_dimension(self):
        contract = synthetic_target_effect_contract(
            self.capabilities,
            capability_profile="commander_review",
        )

        self.assertEqual(list(SUPPORTED_CONTEXTS), contract["contexts"])
        self.assertEqual(
            sorted(FIXED_TARGET_CHARACTERISTIC_KEYWORDS),
            contract["supported_keywords"],
        )
        self.assertEqual([1, 2, 3], contract["clause_counts"])
        self.assertEqual(
            ["any", "opponent", "you"],
            contract["controller_relations"],
        )
        self.assertIn("counter_first", contract["operation_orders"])
        self.assertIn("target_first", contract["operation_orders"])
        self.assertEqual(
            [False, True], contract["source_exclusion_values"]
        )
        self.assertEqual(
            {
                "artifact-or-creature",
                "bird-or-cat",
                "creature",
                "creature-enchantment",
                "creature-with-flying",
                "forest",
                "gate",
                "vehicle",
            } | set(DIRECT_NONCREATURE_SUBTYPES),
            set(contract["target_predicates"]),
        )
        self.assertEqual(
            list(REJECTION_CATEGORIES),
            contract["rejection_categories"],
        )
        self.assertGreater(contract["accepted_case_count"], 0)
        self.assertGreater(contract["rejected_case_count"], 0)

    def test_keyword_counter_vocabulary_is_closed_and_strict(self):
        self.assertEqual("flying", keyword_counter_mechanic(" Flying "))
        self.assertEqual(
            "double-strike",
            keyword_counter_mechanic("double   strike"),
        )
        self.assertIsNone(keyword_counter_mechanic("ward {2}"))
        self.assertEqual(
            ("Flying", "Double Strike"),
            keyword_counter_abilities(
                {"double strike": 2, "flying": 1, "charge": 8}
            ),
        )
        for amount in (True, -1, 1.5, "1"):
            with self.subTest(amount=amount):
                with self.assertRaises(KeywordCounterError):
                    keyword_counter_abilities({"flying": amount})

    def test_spell_trigger_and_activated_contexts_share_target_threaded_sequence_lowering(
        self,
    ):
        cases = (
            (
                "Target creature you control gets +1/+1 until end of turn. "
                "Put a flying counter on it.",
                "Instant",
                "spell_ability",
                {"combat.block.flying", "counter.characteristic.keyword"},
            ),
            (
                "When this creature enters, put a +1/+1 counter on target "
                "creature. It gains haste until end of turn.",
                "Creature — Test",
                "triggered_ability",
                {"combat.attack.haste", "activation.tap_untap_cost.haste"},
            ),
            (
                "{1}: Target creature gets +2/+0 and gains vigilance until end "
                "of turn. Put a +1/+1 counter on it.",
                "Creature — Test",
                "activated_ability",
                {"combat.attack.vigilance"},
            ),
        )
        for text, type_line, kind, keyword_capabilities in cases:
            with self.subTest(kind=kind):
                ir = self.compile(text, type_line=type_line)
                node = next(
                    value
                    for value in ir.faces[0].nodes
                    if value.template_id
                    == "fixed-target-counter-characteristics-sequence-v1"
                )
                self.assertEqual("exact", ir.status)
                self.assertTrue(node.exact)
                self.assertEqual(kind, node.kind)
                self.assertEqual(
                    {
                        "continuous.resolution.fixed_characteristics_until_end_of_turn",
                        "counter.producer.fixed_effect",
                        SEQUENCE_CAPABILITY,
                        "target.revalidate_resolution",
                    }
                    | keyword_capabilities,
                    set(node.capability_dependencies)
                    - {
                        "trigger.event.normalized_zone_change",
                        "trigger.placement.apnap",
                    },
                )
                self.assertEqual(
                    text[node.span.start : node.span.end],
                    ir.faces[0].oracle_text[node.span.start : node.span.end],
                )

    def test_target_threaded_sequence_preserves_printed_effect_order(self):
        first = fixed_target_effect_sequence_template(
            "Target creature gets +2/+0 until end of turn. "
            "Put a +1/+1 counter on it. It gains flying until end of turn.",
            card_name="Fixture",
        )
        second = fixed_target_effect_sequence_template(
            "Put a +1/+1 counter on target creature. "
            "It gets +2/+0 until end of turn. It gains flying until end of turn.",
            card_name="Fixture",
        )
        self.assertIsNotNone(first)
        self.assertIsNotNone(second)
        assert first is not None and second is not None
        self.assertEqual(
            [
                "modify_stats_until_end_of_turn",
                "place_counters",
                "grant_keyword_until_end_of_turn",
            ],
            [effect["op"] for effect in first.effects],
        )
        self.assertEqual(
            [
                "place_counters",
                "modify_stats_until_end_of_turn",
                "grant_keyword_until_end_of_turn",
            ],
            [effect["op"] for effect in second.effects],
        )
        self.assertNotEqual(first.effects, second.effects)

    def test_indefinite_keyword_sequence_compiles_the_closed_family(self):
        expected = {
            "flying": "combat.block.flying",
            "first strike": "combat.damage.participation.strike_steps",
            "trample": "combat.damage.assignment.trample",
            "vigilance": "combat.attack.vigilance",
        }
        for keyword, capability in expected.items():
            text = (
                "Sacrifice this creature: Put a +2/+2 counter on target "
                f"Chimera creature. It gains {keyword}. "
                "(This effect lasts indefinitely.)"
            )
            with self.subTest(keyword=keyword):
                template = fixed_target_zone_object_keyword_sequence_template(
                    text.split(": ", 1)[1],
                    card_name="Fixture",
                )
                self.assertIsNotNone(template)
                assert template is not None
                self.assertEqual(
                    ["place_counters", "grant_zone_object_keyword"],
                    [effect["op"] for effect in template.effects],
                )
                self.assertEqual(
                    ["chimera"],
                    template.target_schema["subtypes_any"],
                )
                ir = self.compile(
                    text,
                    type_line="Artifact Creature — Chimera",
                )
                node = ir.faces[0].nodes[0]
                self.assertEqual("exact", ir.status)
                self.assertEqual("activated_ability", node.kind)
                self.assertEqual(
                    "fixed-target-counter-zone-object-keyword-sequence-v1",
                    node.template_id,
                )
                self.assertEqual(
                    node.text,
                    text[node.span.start : node.span.end],
                )
                self.assertEqual(
                    {
                        "activation.source_zone_change.fixed",
                        "continuous.resolution.fixed_keyword_zone_object",
                        "counter.producer.fixed_effect",
                        SEQUENCE_CAPABILITY,
                        "target.permanent.characteristic_predicate",
                        "target.revalidate_resolution",
                        capability,
                    },
                    set(node.capability_dependencies),
                )

    def test_indefinite_keyword_sequence_rejects_open_variants(self):
        variants = (
            "Put a +1/+1 counter on target creature. It gains ward {2}.",
            "Put a +1/+1 counter on target creature. It gains flying and haste.",
            "Put a +1/+1 counter on up to one target creature. It gains flying.",
            "You may put a +1/+1 counter on target creature. It gains flying.",
            "Put a +1/+1 counter on target creature. It gains flying while you control it.",
            "Put a +1/+1 counter on target creature. It has flying.",
        )
        for text in variants:
            with self.subTest(text=text):
                self.assertIsNone(
                    fixed_target_zone_object_keyword_sequence_template(
                        text,
                        card_name="Fixture",
                    )
                )
                ir = self.compile(text)
                self.assertNotEqual("exact", ir.status)
                self.assertTrue(ir.material_residuals)

        for keyword in sorted(
            set(KEYWORD_COUNTER_MECHANICS).difference(ZONE_OBJECT_KEYWORDS)
        ):
            text = (
                "Put a +1/+1 counter on target creature. "
                f"It gains {keyword}."
            )
            with self.subTest(unrepresented_keyword=keyword):
                self.assertIsNone(
                    fixed_target_zone_object_keyword_sequence_template(
                        text,
                        card_name="Fixture",
                    )
                )
                ir = self.compile(text)
                self.assertNotEqual("exact", ir.status)
                self.assertTrue(ir.material_residuals)

    def test_zone_object_sequence_shape_and_dependency_mutants_fail_closed(self):
        template = fixed_target_zone_object_keyword_sequence_template(
            "Put a +2/+2 counter on target Chimera creature. It gains flying.",
            card_name="Fixture",
        )
        self.assertIsNotNone(template)
        assert template is not None
        mechanics = template.compiled()[3]
        expected = {
            "combat.block.flying",
            "continuous.resolution.fixed_keyword_zone_object",
            "counter.producer.fixed_effect",
            SEQUENCE_CAPABILITY,
            "target.permanent.characteristic_predicate",
            "target.revalidate_resolution",
        }
        self.assertEqual(
            expected,
            set(
                capability_dependencies_for_node(
                    effects=template.effects,
                    target_schema=template.target_schema,
                    mechanic_ids=mechanics,
                )
            ),
        )
        malformed = (
            ({**template.effects[0], "amount": True}, template.effects[1]),
            (template.effects[0], {**template.effects[1], "card": "$target.1"}),
            (template.effects[0], {**template.effects[1], "keyword": "Ward"}),
            (template.effects[0], {**template.effects[1], "duration": "forever"}),
        )
        for effects in malformed:
            with self.subTest(effects=effects):
                self.assertNotIn(
                    SEQUENCE_CAPABILITY,
                    capability_dependencies_for_node(
                        effects=effects,
                        target_schema=template.target_schema,
                        mechanic_ids=mechanics,
                    ),
                )

        raw = read_capability_registry_document(REGISTRY_PATH)
        dependency = next(
            row
            for row in raw["capabilities"]
            if row["id"]
            == "continuous.resolution.fixed_keyword_zone_object"
        )
        dependency["status"] = "blocked"
        dependency["blockers"] = ["test mutation"]
        ir = compile_oracle_card(
            self.record(
                "Sacrifice this creature: Put a +2/+2 counter on target "
                "Chimera creature. It gains flying. "
                "(This effect lasts indefinitely.)",
                type_line="Artifact Creature — Chimera",
            ),
            capability_registry=CapabilityRegistry(raw),
            capability_profile="commander_review",
        )
        self.assertNotEqual("exact", ir.status)
        self.assertTrue(ir.material_residuals)

    def test_zone_object_keyword_handler_rejects_malformed_effects(self):
        handler = GrantZoneObjectKeywordHandler()
        source_context = ReadOnlyHandlerContext.from_sequences(
            actor="A",
            default_reason="test",
            seats=("A", "B"),
            active_seats=("A", "B"),
            apnap_order=("A", "B"),
            source=SemanticSourceContext(stack_ref="S1"),
        )
        plan = handler.lower(
            {
                "op": "grant_zone_object_keyword",
                "card": "$target.0",
                "keyword": " Flying ",
            },
            source_context,
        )
        self.assertEqual("flying", plan.intents[0].keyword)
        self.assertEqual("S1", plan.intents[0].source.stack_ref)

        for effect in (
            {
                "op": "grant_zone_object_keyword",
                "card": "$target.0",
                "keyword": "flying",
                "extra": True,
            },
            {
                "op": "grant_zone_object_keyword",
                "card": "$target.0",
                "keyword": "ward {2}",
            },
            {
                "op": "grant_zone_object_keyword",
                "card": "$target.0",
                "keyword": "hexproof",
            },
        ):
            with self.subTest(effect=effect):
                with self.assertRaises(SemanticNodeError):
                    handler.lower(effect, source_context)

        no_source = ReadOnlyHandlerContext.from_sequences(
            actor="A",
            default_reason="test",
            seats=("A", "B"),
            active_seats=("A", "B"),
            apnap_order=("A", "B"),
            source=None,
        )
        with self.assertRaises(SemanticNodeError):
            handler.lower(
                {
                    "op": "grant_zone_object_keyword",
                    "card": "$target.0",
                    "keyword": "flying",
                },
                no_source,
            )

    def test_standalone_target_characteristics_are_target_revalidated(self):
        for text in (
            "Target creature gets -2/+3 until end of turn.",
            "Target creature an opponent controls gains flying until end of turn.",
            "Target creature you control gets +1/+1 and gains haste until end of turn.",
        ):
            with self.subTest(text=text):
                ir = self.compile(text)
                node = ir.faces[0].nodes[0]
                self.assertEqual("exact", ir.status)
                expected = {
                        "continuous.resolution.fixed_characteristics_until_end_of_turn",
                        "target.revalidate_resolution",
                }
                if "flying" in text.casefold():
                    expected.add("combat.block.flying")
                if "haste" in text.casefold():
                    expected.update(
                        {
                            "combat.attack.haste",
                            "activation.tap_untap_cost.haste",
                        }
                    )
                self.assertEqual(expected, set(node.capability_dependencies))

    def test_qualified_standalone_targets_share_direct_target_contract(self):
        cases = (
            (
                "Target Dwarf creature gets +1/+0 until end of turn.",
                {"types_all": ["creature"], "subtypes_any": ["dwarf"]},
            ),
            (
                "Another target creature you control gains flying until end "
                "of turn.",
                {"controller_relation": "you", "source_exclusion": True},
            ),
            (
                "Target legendary creature gains first strike until end of "
                "turn.",
                {"types_any": ["creature"], "supertypes_any": ["legendary"]},
            ),
            (
                "Target black or red creature gets -2/-0 until end of turn.",
                {"types_any": ["creature"], "colors_any": ["B", "R"]},
            ),
            (
                "Target artifact creature gets +2/+0 until end of turn.",
                {"types_all": ["artifact", "creature"]},
            ),
            (
                "Target nonblack creature gets -1/-1 until end of turn.",
                {"types_any": ["creature"], "colors_none": ["B"]},
            ),
        )
        for text, expected in cases:
            with self.subTest(text=text):
                ir = self.compile(text)
                self.assertEqual("exact", ir.status)
                node = ir.faces[0].nodes[0]
                self.assertEqual(
                    "fixed-target-characteristics-until-end-of-turn-v1",
                    node.template_id,
                )
                for field, value in expected.items():
                    self.assertEqual(value, node.target_schema[field])
                if text.startswith("Another target creature"):
                    self.assertIn(
                        "target.revalidate_resolution",
                        node.capability_dependencies,
                    )
                else:
                    self.assertIn(
                        "target.permanent.characteristic_predicate",
                        node.capability_dependencies,
                    )

    def test_qualified_target_characteristics_compile_across_contexts(self):
        cases = (
            (
                "When this creature enters, another target creature you "
                "control gets +1/+1 and gains vigilance until end of turn.",
                "Creature — Human Soldier",
                "triggered_ability",
            ),
            (
                "{1}: Target Elf creature gets +2/+0 until end of turn.",
                "Creature — Human Druid",
                "activated_ability",
            ),
            (
                "Choose one —\n"
                "• Target legendary creature gains first strike until end of "
                "turn.\n"
                "• Target artifact creature gains indestructible until end of "
                "turn.",
                "Instant",
                "spell_ability",
            ),
            (
                "All Slivers have \"{1}, Sacrifice this permanent: Target "
                "Sliver creature gets +2/+2 until end of turn.\"",
                "Creature — Sliver",
                "granted_activated_ability",
            ),
        )
        for text, type_line, kind in cases:
            with self.subTest(kind=kind):
                ir = self.compile(text, type_line=type_line)
                self.assertEqual("exact", ir.status)
                self.assertTrue(
                    any(node.kind == kind and node.exact for node in ir.faces[0].nodes)
                )

    def test_open_qualified_target_variants_remain_material_residuals(self):
        for text in (
            "Target attacking historic creature gets +1/+1 until end of turn.",
            "Target creature you control other than enchanted creature gets "
            "+1/+1 until end of turn.",
            "Target creature gains protection from the card type of your choice "
            "until end of turn.",
        ):
            with self.subTest(text=text):
                ir = self.compile(text)
                self.assertNotEqual("exact", ir.status)
                self.assertTrue(ir.material_residuals)

    def test_qualified_target_characteristic_compiler_mutant_is_killed(self):
        text = (
            "Another target Elf creature you control gets +1/+1 and gains "
            "vigilance until end of turn."
        )

        def exact() -> None:
            self.assertEqual("exact", self.compile(text).status)

        exact()
        with patch(
            "quorune.compiler.fixed_target_effect_sequences."
            "direct_permanent_target_spec",
            return_value=None,
        ):
            with self.assertRaises(AssertionError):
                exact()

    def test_unsupported_target_threaded_variants_remain_material_residuals(
        self,
    ):
        texts = (
            "Up to one target creature gets +1/+1 until end of turn. Put a +1/+1 counter on it.",
            "Target creature gets +X/+X until end of turn. Put a +1/+1 counter on it.",
            "Target creature gets +1/+1 until end of turn. You may put a +1/+1 counter on it.",
            "Target creature gains protection from the card type of your choice until end of turn. Put a +1/+1 counter on it.",
            "Target creature gets +1/+1 until end of turn. Scry X. Put a +1/+1 counter on it.",
            "Target creature gets +1/+1 until end of turn. Another target creature gets -1/-1 until end of turn. Another target creature gains flying until end of turn.",
            "Put a +1/+1 counter on it. It gains flying until end of turn.",
            "Target creature gains flying or reach until end of turn. Put a +1/+1 counter on it.",
            "Target creature gets +1/+1 until end of turn. Put a counter of your choice on it.",
        )
        for text in texts:
            with self.subTest(text=text):
                self.assertIsNone(
                    fixed_target_effect_sequence_template(
                        text,
                        card_name="Fixture",
                    )
                )
                ir = self.compile(text)
                self.assertNotEqual("exact", ir.status)
                self.assertTrue(ir.material_residuals)

    def test_bound_composition_promotes_leaf_only_residuals(self):
        texts = (
            "Target creature gains protection from the color of your choice until end of turn. Put a +1/+1 counter on it.",
            "Target creature gets +1/+1 until end of turn. Scry 1. Put a +1/+1 counter on it.",
            "Target creature gets +1/+1 until end of turn. Put a +1/+1 counter and a flying counter on it.",
        )
        for text in texts:
            with self.subTest(text=text):
                self.assertIsNone(fixed_target_effect_sequence_template(text, card_name="Fixture"))
                ir = self.compile(text)
                self.assertEqual("exact", ir.status, ir.material_residuals)
                self.assertTrue(any("resolution.effect_program.bound_references" in node.capability_dependencies
                                    for face in ir.faces for node in face.nodes))

    def test_trusted_hexproof_behavior_promotes_exact_sequence(self):
        text = (
            "Target creature gains hexproof until end of turn. "
            "Put a +1/+1 counter on it."
        )
        self.assertIsNotNone(
            fixed_target_effect_sequence_template(text, card_name="Fixture")
        )

        ir = self.compile(text)

        self.assertEqual("exact", ir.status)
        self.assertFalse(ir.material_residuals)
        self.assertIn(
            "target.protection.hexproof_permanent",
            ir.faces[0].nodes[0].capability_dependencies,
        )

    def test_trusted_indestructible_behavior_promotes_exact_sequence(
        self,
    ):
        text = (
            "Target creature gains indestructible until end of turn. "
            "Put a +1/+1 counter on it."
        )
        self.assertIsNotNone(
            fixed_target_effect_sequence_template(text, card_name="Fixture")
        )

        ir = self.compile(text)

        self.assertEqual("exact", ir.status)
        self.assertFalse(ir.material_residuals)
        self.assertIn(
            "permanent.indestructible.ordinary",
            ir.faces[0].nodes[0].capability_dependencies,
        )

    def test_five_fixed_keyword_grants_require_one_unrestricted_creature_target(self):
        counter = "Put two +1/+1 counters on target creature"
        grant = "It gains vigilance, trample, lifelink, indestructible, and haste until end of turn."
        text = f"{counter}. {grant}"
        ir = self.compile(text, type_line="Sorcery")
        self.assertEqual("exact", ir.status, ir.material_residuals)
        node, = ir.faces[0].nodes
        self.assertEqual(2, node.effects[0]["amount"])
        self.assertEqual(
            ["Vigilance", "Trample", "Lifelink", "Indestructible", "Haste"],
            [effect["keyword"] for effect in node.effects[1:]],
        )
        for invalid in (
            text.replace("target creature", "target creature an opponent controls"),
            text.replace("indestructible", "ward"),
            text.replace(", and haste", ", haste, and flying"),
        ):
            with self.subTest(invalid=invalid):
                self.assertNotEqual("exact", self.compile(invalid, type_line="Sorcery").status)

    def test_target_threaded_sequence_shape_mutants_fail_closed(self):
        template = fixed_target_effect_sequence_template(
            "Target creature gets +1/+1 until end of turn. "
            "Put a +1/+1 counter on it. It gains flying until end of turn.",
            card_name="Fixture",
        )
        self.assertIsNotNone(template)
        assert template is not None
        expected = {
            "combat.block.flying",
            "continuous.resolution.fixed_characteristics_until_end_of_turn",
            "counter.producer.fixed_effect",
            SEQUENCE_CAPABILITY,
            "target.revalidate_resolution",
        }
        self.assertEqual(
            expected,
            set(
                capability_dependencies_for_node(
                    effects=template.effects,
                    target_schema=template.target_schema,
                    mechanic_ids=template.compiled()[3],
                )
            ),
        )
        malformed = (
            ({**template.effects[0], "power": True}, *template.effects[1:]),
            (template.effects[0], {**template.effects[1], "amount": True}, template.effects[2]),
            (template.effects[0], {**template.effects[1], "card": "$target.1"}, template.effects[2]),
            (template.effects[0], template.effects[1], {**template.effects[2], "keyword": "Flying", "extra": True}),
            (template.effects[0], template.effects[1], template.effects[2], template.effects[2]),
        )
        for effects in malformed:
            with self.subTest(effects=effects):
                dependencies = capability_dependencies_for_node(
                    effects=effects,
                    target_schema=template.target_schema,
                    mechanic_ids=template.compiled()[3],
                )
                self.assertNotIn(SEQUENCE_CAPABILITY, dependencies)
        self.assertNotIn(
            SEQUENCE_CAPABILITY,
            capability_dependencies_for_node(
                effects=template.effects,
                target_schema={**template.target_schema, "count": 2},
                mechanic_ids=template.compiled()[3],
            ),
        )

    def test_target_threaded_sequence_dependencies_fail_closed(self):
        raw = read_capability_registry_document(REGISTRY_PATH)
        dependency = next(
            row
            for row in raw["capabilities"]
            if row["id"] == "counter.producer.fixed_effect"
        )
        dependency["status"] = "blocked"
        dependency["blockers"] = ["test mutation"]
        ir = compile_oracle_card(
            self.record(
                "Put a +1/+1 counter on target creature. "
                "It gains flying until end of turn."
            ),
            capability_registry=CapabilityRegistry(raw),
            capability_profile="commander_review",
        )
        self.assertNotEqual("exact", ir.status)
        self.assertTrue(ir.material_residuals)

    def test_target_threaded_sequence_compiler_mutant_is_killed(self):
        text = (
            "Put a +1/+1 counter on target creature. "
            "It gains flying until end of turn."
        )

        def exact() -> None:
            ir = self.compile(text)
            self.assertEqual("exact", ir.status)
            # A valid generic fallback must not hide loss of the specialized
            # owner's stable identity in this owner-removal mutation.
            self.assertEqual(SEQUENCE_TEMPLATE_ID, ir.faces[0].nodes[0].template_id)

        exact()
        with patch(
            "quorune.compiler.resolution_effect_templates."
            "fixed_target_effect_sequence_template",
            return_value=None,
        ):
            with self.assertRaises(AssertionError):
                exact()

    def test_corpus_assurance_rejects_semantic_and_capability_mutants(self):
        record = self.record(
            "Target creature gets +1/+1 until end of turn. "
            "Put a +1/+1 counter on it."
        )
        ir = compile_oracle_card(
            record,
            capability_registry=self.capabilities,
            capability_profile="commander_review",
        )
        node = ir.faces[0].nodes[0]
        self.assertEqual(SEQUENCE_TEMPLATE_ID, node.template_id)

        lost_capability = replace(
            node,
            capability_dependencies=tuple(
                value
                for value in node.capability_dependencies
                if value != SEQUENCE_CAPABILITY
            ),
        )
        mutated_ir = replace(
            ir,
            faces=(
                replace(ir.faces[0], nodes=(lost_capability,)),
            ),
        )
        with self.assertRaisesRegex(
            TargetEffectAssuranceError,
            "lost required capabilities",
        ):
            TargetEffectCorpusCollector().observe(record, mutated_ir)

        malformed_effect = replace(
            node,
            effects=({**node.effects[0], "power": True}, *node.effects[1:]),
        )
        mutated_ir = replace(
            ir,
            faces=(replace(ir.faces[0], nodes=(malformed_effect,)),),
        )
        with self.assertRaises(TargetEffectAssuranceError):
            TargetEffectCorpusCollector().observe(record, mutated_ir)

    def test_corpus_assurance_checks_transform_target_effect_and_printed_event(self):
        for trigger in ("enters or transforms into", "transforms into"):
            with self.subTest(trigger=trigger):
                text = f"Whenever this creature {trigger} Fixture, target creature gets +4/+4 until end of turn."
                record = self.record(text, type_line="Creature — Human")
                ir = compile_oracle_card(
                    record, capability_registry=self.capabilities, capability_profile="commander_review",
                )
                self.assertEqual("exact", ir.status, ir.material_residuals)
                face, = ir.faces
                node, = face.nodes
                collector = TargetEffectCorpusCollector()
                collector.observe(record, ir)
                self.assertEqual(1, len(collector._observations))

                def mutated_ir(changed):
                    return replace(ir, faces=(replace(face, nodes=(changed,)),))

                changed_event = replace(node, event_condition={"field": "card", "op": "eq", "value": "$source.ref"})
                with self.assertRaisesRegex(TargetEffectAssuranceError, "lost its printed event binding"):
                    TargetEffectCorpusCollector().observe(record, mutated_ir(changed_event))
                missing_authority = replace(node, capability_dependencies=tuple(
                    value for value in node.capability_dependencies if value != "permanent.transform.face_change"
                ))
                with self.assertRaisesRegex(TargetEffectAssuranceError, "lost required capabilities"):
                    TargetEffectCorpusCollector().observe(record, mutated_ir(missing_authority))

    def test_corpus_assurance_validates_both_source_bound_paid_spell_variants(self):
        collector = TargetEffectCorpusCollector()
        for keyword, body, cost in (
                ('Overload', 'Target creature you control gets +2/+2 until end of turn.', '{5}{W}'),
                ('Cleave', 'Target creature [you control] gets +2/+2 until end of turn.', '{2}{W}'),
                ('Cleave', 'Target creature [you control] gets +2/+2 until end of turn.\nPut a +1/+1 counter on it.', '{2}{W}')):
            with self.subTest(keyword=keyword):
                text = body + '\n' + keyword + ' ' + cost
                if keyword == 'Overload':
                    text += ' (You may cast this spell for its overload cost. If you do, change "target" in its text to "each.")'
                record = replace(self.record(text), keywords=(keyword,))
                ir = compile_oracle_card(record, capability_registry=self.capabilities, capability_profile='commander_review')
                self.assertEqual('exact', ir.status, ir.material_residuals)
                self.assertEqual(2, len(ir.faces[0].nodes))
                self.assertTrue(all(node.text==text for node in ir.faces[0].nodes))
                collector.observe(record, ir)
                node = ir.faces[0].nodes[0]
                malformed_cost = json.loads(json.dumps(node.cost))
                malformed_cost[keyword.lower()]['requirements']['GENERIC'] += 1
                mutations = (
                    replace(node, cost=malformed_cost),
                    replace(node, text=text.replace(cost, '{9}{W}')),
                    replace(node, kind='spell_variant'),
                    replace(node, runtime_coverage=()),
                    replace(node, capability_dependencies=tuple(cap for cap in node.capability_dependencies
                        if cap != 'casting.alternative_cost.' + keyword.lower() + '_fixed_mana')),
                    replace(node, effects=({**node.effects[0], 'power': 3}, *node.effects[1:])),
                )
                for changed in mutations:
                    with self.subTest(changed=changed), self.assertRaises(TargetEffectAssuranceError):
                        mutant = replace(ir, faces=(replace(ir.faces[0], nodes=(changed,*ir.faces[0].nodes[1:])),))
                        TargetEffectCorpusCollector().observe(record, mutant)
        text = "This spell can't be countered.\nCounter target spell you don't control.\nOverload {1}{U}{U}{R}"
        record = replace(self.record(text), mana_cost="{U}{U}{R}", keywords=("Overload",))
        ir = compile_oracle_card(record, capability_registry=self.capabilities, capability_profile="commander_review")
        self.assertEqual("exact", ir.status, ir.material_residuals)
        face, = ir.faces
        prefix, normal, paid = face.nodes
        self.assertEqual(("front:n1", "front:n2", "front:overload"), tuple(node.node_id for node in face.nodes))
        self.assertEqual(text.index("Counter target"), normal.span.start)
        self.assertEqual(normal.span, paid.span)
        self.assertEqual("front:overload:line:3", normal.cost["overload"]["instance_id"])
        collector.observe(record, ir)
        for nodes in (
            (normal, paid),
            (replace(prefix, capability_dependencies=()), normal, paid),
            (replace(prefix, text="Unrelated text."), normal, paid),
            (prefix, replace(normal, span=replace(normal.span, line=1)), paid),
            (prefix, replace(normal, span=replace(normal.span, start=0)), paid),
            (prefix, normal, replace(paid, span=replace(paid.span, start=paid.span.start + 1))),
        ):
            with self.subTest(nodes=nodes), self.assertRaises(TargetEffectAssuranceError):
                TargetEffectCorpusCollector().observe(record, replace(ir, faces=(replace(face, nodes=nodes),)))
        report = collector.report(compiler_version='paired-source-assurance', capability_registry=self.capabilities,
            capability_profile='commander_review', card_data_snapshot={'oracle_source_sha256':'a'*64}, commander_legal_only=True)
        self.assertEqual(5, report['total_nodes'])
        self.assertEqual({'spell_ability':5}, report['dimensions']['contexts'])

    def test_corpus_assurance_report_is_canonical_and_stratified(self):
        collector = TargetEffectCorpusCollector()
        for text in (
            "Target creature an opponent controls gains flying until end of turn.",
            "Put a +1/+1 counter on target creature you control. "
            "It gets +2/+0 until end of turn.",
        ):
            record = self.record(text)
            collector.observe(
                record,
                compile_oracle_card(
                    record,
                    capability_registry=self.capabilities,
                    capability_profile="commander_review",
                ),
            )
        snapshot = {"oracle_source_sha256": "a" * 64}
        report = collector.report(
            compiler_version="assurance-test",
            capability_registry=self.capabilities,
            capability_profile="commander_review",
            card_data_snapshot=snapshot,
            commander_legal_only=True,
        )

        validate_target_effect_assurance(
            report,
            compiler_version="assurance-test",
            capability_registry=self.capabilities,
            capability_profile="commander_review",
            card_data_snapshot=snapshot,
            commander_legal_only=True,
        )
        self.assertEqual(2, report["total_nodes"])
        self.assertEqual(2, report["shape_count"])
        self.assertEqual(
            {STANDALONE_TEMPLATE_ID, SEQUENCE_TEMPLATE_ID},
            set(report["dimensions"]["templates"]),
        )


class FixedTargetEffectSequenceRuntimeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        cls.db = focused_card_database(cls.temporary.name)
        cls.mishra, cls.zimone = load_fixture_decks(cls.db)

    tearDownClass = native_database_teardown()

    def session(self, seed: int, *, players: int = 2):
        return make_rules_fixture_session(self.db, self.mishra, self.zimone, seed=seed, players=players)

    def add_permanent(
        self,
        engine,
        *,
        seat: str,
        name: str,
        ref: str,
    ) -> CardInstance:
        return add_fixture_permanent(engine, self.db, seat=seat, name=name, ref=ref)

    def stage_sequence(
        self,
        session,
        *,
        target: CardInstance,
        effects: list[dict[str, object]],
        key: str,
        target_schema: dict[str, object] | None = None,
        source: CardInstance | None = None,
    ) -> StackItem:
        engine = session.engine
        program = SemanticProgram(
            key=key,
            label="Fixed target effect sequence",
            effects=effects,
            target_schema=target_schema
            or {
                "zones": ["battlefield"],
                "categories": ["permanent"],
                "types_any": ["creature"],
                "count": 1,
            },
            trust_level="provisional",
        )
        engine.semantics.put(program)
        item = StackItem(
            stack_id=key,
            ref=f"S-{key}",
            kind="triggered_ability",
            controller="A",
            label=program.label,
            source_object_id=source.object_id if source is not None else None,
            semantic_key=program.key,
            targets=[target.ref],
            visibility=list(engine.seats),
        )
        engine.state.stack.append(item)
        enter_main_grant_and_reset_checkpoint(session, 'A', checkpoint_fn=checkpoint_envelope)
        return item

    def compiled_characteristic_program(
        self,
        text: str,
        *,
        key: str,
    ) -> SemanticProgram:
        record = minimal_card_record(
            oracle_id=f"fixture:{key}",
            name="Qualified Target Fixture",
            mana_cost="{1}",
            mana_value=1.0,
            type_line="Instant",
            oracle_text=text,
            released_at="2000-01-01",
        )
        ir = compile_oracle_card(
            record,
            capability_registry=load_default_capability_registry(),
            capability_profile="commander_review",
        )
        self.assertEqual("exact", ir.status)
        node = ir.faces[0].nodes[0]
        return SemanticProgram(
            key=key,
            label="Qualified target characteristic effect",
            effects=[dict(effect) for effect in node.effects],
            target_schema=dict(node.target_schema or {}),
            trust_level="provisional",
        )

    def test_qualified_target_effect_applies_and_replays_with_source_exclusion(
        self,
    ):
        session = self.session(60812207, players=4)
        engine = session.engine
        source = self.add_permanent(
            engine,
            seat="A",
            name="Elves of Deep Shadow",
            ref="qualified-source-elf",
        )
        target = self.add_permanent(
            engine,
            seat="A",
            name="Elves of Deep Shadow",
            ref="qualified-target-elf",
        )
        opponent_elf = self.add_permanent(
            engine,
            seat="B",
            name="Elves of Deep Shadow",
            ref="qualified-opponent-elf",
        )
        nonelf = self.add_permanent(
            engine,
            seat="A",
            name="Scute Swarm",
            ref="qualified-nonelf",
        )
        program = self.compiled_characteristic_program(
            "Another target Elf creature you control gets +2/+1 and gains "
            "vigilance until end of turn.",
            key="qualified-target-characteristics-replay",
        )
        options = engine._semantic_target_options(
            "A",
            program.target_schema,
            source_ref=source.ref,
        )
        self.assertNotIn(source.ref, options)
        self.assertIn(target.ref, options)
        self.assertNotIn(opponent_elf.ref, options)
        self.assertNotIn(nonelf.ref, options)
        self.stage_sequence(
            session,
            target=target,
            effects=[dict(effect) for effect in program.effects],
            key=program.key,
            target_schema=dict(program.target_schema or {}),
            source=source,
        )

        self.pass_priority(session)

        self.assertEqual(3, engine._numeric_stat(target.object_id, "power"))
        self.assertEqual(2, engine._numeric_stat(target.object_id, "toughness"))
        self.assertIn("vigilance", engine._combat_keywords(target))
        self.assertEqual(1, engine._numeric_stat(source.object_id, "power"))
        expected_hash = authoritative_state_hash(engine.state)
        for seat in engine.seats:
            self.assertNotIn(
                source.object_id,
                json.dumps(session.packet(f"pilot:{seat}", full=True)),
            )

        replay = assert_saved_fixture_replay(self, session, "qualified-target-replay")
        self.assertEqual(expected_hash, replay["final_state_hash"])

    def test_qualified_target_revalidates_current_characteristics(self):
        session = self.session(60812208)
        engine = session.engine
        target = self.add_permanent(
            engine,
            seat="B",
            name="Mishra, Eminent One",
            ref="qualified-stale-target",
        )
        program = self.compiled_characteristic_program(
            "Target black or red creature gets -2/-0 until end of turn.",
            key="qualified-target-characteristics-stale",
        )
        selected, _grouped = engine._validate_semantic_targets(
            "A",
            None,
            [target.ref],
            source_ref=None,
            target_schema=program.target_schema,
        )
        self.assertEqual([target.ref], selected)
        item = self.stage_sequence(
            session,
            target=target,
            effects=[dict(effect) for effect in program.effects],
            key=program.key,
            target_schema=dict(program.target_schema or {}),
        )
        target.annotations["copy_overrides"] = {"colors": ["G"]}
        continuous_before = list(engine.state.continuous_effects)
        counters_before = dict(target.counters)
        zone_before = target.zone

        engine._begin_resolve_item(
            item,
            [dict(effect) for effect in program.effects],
            None,
        )

        self.assertNotIn(item, engine.state.stack)
        self.assertEqual(continuous_before, engine.state.continuous_effects)
        self.assertEqual(counters_before, target.counters)
        self.assertEqual(zone_before, target.zone)
        self.assertEqual(5, engine._numeric_stat(target.object_id, "power"))

    def test_actual_angelfire_ignition_targets_opposing_creature_from_both_zones(self):
        session = self.session(60812307, players=4)
        engine = session.engine
        record = self.db.lookup("Angelfire Ignition")
        card = CardInstance(
            object_id="angelfire-source",
            ref="angelfire-source",
            oracle_id=record.oracle_id,
            printed_name=record.name,
            owner="A",
            controller="A",
            zone="hand",
            known_to=["A"],
        )
        engine.state.cards[card.object_id] = card
        engine.state.players["A"].zones["hand"].append(card.object_id)
        register_generated_programs(
            self.db,
            engine.semantics,
            (record,),
            trust_level="trusted",
            capability_registry=load_default_capability_registry(),
            capability_profile="commander_review",
            promote_exact_runtime_handlers=True,
            promote_exact_trigger_programs=True,
            promote_exact_effect_programs=True,
            promote_exact_capability_declarations=True,
        )
        target = self.add_permanent(
            engine, seat="B", name="Elves of Deep Shadow", ref="angelfire-opposing-target",
        )
        engine.state.players["A"].mana_pool.update({"C": 3, "R": 2, "W": 2})
        start_precombat_main(engine)
        engine.state.phase_index = 3
        engine._grant_priority("A")
        engine.pump()
        reset_session_checkpoint_and_logs(session, engine.state, checkpoint_envelope)

        granted = {"vigilance", "trample", "lifelink", "indestructible", "haste"}
        for index, (option, destination, reserve) in enumerate((
            ("normal", "graveyard", {"C": 2, "R": 1, "W": 1}),
            (FLASHBACK_CAST_OPTION_ID, "exile", {}),
        ), start=1):
            packet = session.packet("pilot:A", full=True)
            source_ref = engine.state.cards[card.object_id].ref
            target_ref = engine.state.cards[target.object_id].ref
            action = next(
                row for row in packet["decision"]["ctx"]["legal"]["actions"]
                if row.get("action") == "cast" and row.get("card") == source_ref
            )
            self.assertIn(target_ref, action["target_schema"]["legal_refs"])
            self.assertIn(option, {row["id"] for row in action["cost_options"]})
            before = authoritative_state_hash(engine.state)
            rejected = scenario.rejected_action_without_message(self, session.act,
                "pilot:A", {"action_id": action["id"], "targets": [source_ref], "cost_option": option},
            )
            self.assertEqual(before, authoritative_state_hash(engine.state))
            result = scenario.accepted_action(self, session.act,
                "pilot:A", {
                    "action_id": action["id"], "targets": [target_ref],
                    "cost_option": option, "reserve": reserve,
                },
            )
            self.pass_priority(session)
            self.assertEqual(destination, engine.state.cards[card.object_id].zone)
            current_target = engine.state.cards[target.object_id]
            self.assertEqual(2 * index, current_target.counters["+1/+1"])
            self.assertTrue(granted.issubset(engine._combat_keywords(current_target)))

        expected_hash = authoritative_state_hash(engine.state)
        replay = assert_saved_fixture_replay(self, session, "angelfire-ignition")
        self.assertEqual(expected_hash, replay["final_state_hash"])
        self.assertGreater(expire_end_of_turn_continuous_effects(engine.state), 0)
        current_target = engine.state.cards[target.object_id]
        self.assertTrue(granted.isdisjoint(engine._combat_keywords(current_target)))
        self.assertEqual(4, current_target.counters["+1/+1"])

    def test_trusted_qualified_activation_uses_real_action_path_and_replays(self):
        session = self.session(60812210, players=4)
        engine = session.engine
        source = self.add_permanent(
            engine,
            seat="A",
            name="Qualified Elf Mentor Fixture",
            ref="trusted-qualified-source",
        )
        target = self.add_permanent(
            engine,
            seat="A",
            name="Elves of Deep Shadow",
            ref="trusted-qualified-target",
        )
        opponent_elf = self.add_permanent(
            engine,
            seat="B",
            name="Elves of Deep Shadow",
            ref="trusted-qualified-opponent",
        )
        nonelf = self.add_permanent(
            engine,
            seat="A",
            name="Scute Swarm",
            ref="trusted-qualified-nonelf",
        )
        record = self.db.lookup("Qualified Elf Mentor Fixture")
        before_registration = [program.to_dict() for program in engine.semantics.programs_for_oracle(record.oracle_id)]
        registration = register_generated_programs(
            self.db,
            engine.semantics,
            (record,),
            trust_level="trusted",
            capability_registry=load_default_capability_registry(),
            capability_profile="commander_review",
            promote_exact_runtime_handlers=True,
            promote_exact_trigger_programs=True,
            promote_exact_effect_programs=True,
            promote_exact_capability_declarations=True,
        )
        self.assertEqual(0, registration["programs_generated"])
        programs = engine.semantics.programs_for_oracle(record.oracle_id)
        self.assertEqual(before_registration, [program.to_dict() for program in programs])
        self.assertTrue(programs)
        self.assertTrue(
            all(
                engine.semantic_program_is_current_trusted(program)
                for program in programs
            )
        )
        engine.state.players["A"].mana_pool["C"] = 1
        start_precombat_main(engine)
        engine._grant_priority("A")
        engine.pump()
        action_id = f"activate:{source.ref}:ab1"
        decision = session.packet("pilot:A", full=True)["decision"]
        action = next(
            row
            for row in decision["ctx"]["legal"]["actions"]
            if row["id"] == action_id
        )
        legal_refs = set(action["target_schema"]["legal_refs"])
        self.assertNotIn(source.ref, legal_refs)
        self.assertIn(target.ref, legal_refs)
        self.assertNotIn(opponent_elf.ref, legal_refs)
        self.assertNotIn(nonelf.ref, legal_refs)
        for seat in ("B", "C", "D"):
            self.assertIsNone(session.packet(f"pilot:{seat}", full=True)["decision"])

        before_rejection = authoritative_state_hash(engine.state)
        rejected = scenario.rejected_action_without_message(self, session.act,
            "pilot:A",
            {"action_id": action_id, "targets": [source.ref]},
        )
        self.assertEqual(before_rejection, authoritative_state_hash(engine.state))
        self.assertEqual(1, engine.state.players["A"].mana_pool["C"])

        reset_session_checkpoint_and_logs(session, engine.state, checkpoint_envelope)
        activated = scenario.accepted_action(self, session.act,
            "pilot:A",
            {"action_id": action_id, "targets": [target.ref], "pay": "auto"},
        )
        self.assertEqual(
            0,
            sum(engine.state.players["A"].mana_pool.values()),
        )
        self.pass_priority(session)
        self.assertEqual(3, engine._numeric_stat(target.object_id, "power"))
        self.assertEqual(2, engine._numeric_stat(target.object_id, "toughness"))
        self.assertIn("vigilance", engine._combat_keywords(target))
        expected_hash = authoritative_state_hash(engine.state)
        replay = assert_saved_fixture_replay(self, session, "trusted-qualified-action")
        self.assertEqual(expected_hash, replay["final_state_hash"])
        self.assertGreater(expire_end_of_turn_continuous_effects(engine.state), 0)
        self.assertEqual(1, engine._numeric_stat(target.object_id, "power"))
        self.assertEqual(1, engine._numeric_stat(target.object_id, "toughness"))
        self.assertNotIn("vigilance", engine._combat_keywords(target))

        stale = self.session(60812211, players=4)
        stale_engine = stale.engine
        stale_source = self.add_permanent(
            stale_engine,
            seat="A",
            name="Qualified Elf Mentor Fixture",
            ref="trusted-qualified-stale-source",
        )
        stale_target = self.add_permanent(
            stale_engine,
            seat="A",
            name="Elves of Deep Shadow",
            ref="trusted-qualified-stale-target",
        )
        register_generated_programs(
            self.db,
            stale_engine.semantics,
            (record,),
            trust_level="trusted",
            capability_registry=load_default_capability_registry(),
            capability_profile="commander_review",
            promote_exact_runtime_handlers=True,
            promote_exact_trigger_programs=True,
            promote_exact_effect_programs=True,
            promote_exact_capability_declarations=True,
        )
        stale_engine.state.players["A"].mana_pool["C"] = 1
        start_precombat_main(stale_engine)
        stale_engine._grant_priority("A")
        stale_engine.pump()
        stale_action = f"activate:{stale_source.ref}:ab1"
        committed = scenario.accepted_action(self, stale.act,
            "pilot:A",
            {
                "action_id": stale_action,
                "targets": [stale_target.ref],
                "pay": "auto",
            },
        )
        stale_target.annotations["copy_overrides"] = {
            "type_line": "Creature — Human"
        }
        self.pass_priority(stale)
        self.assertEqual(1, stale_engine._numeric_stat(stale_target.object_id, "power"))
        self.assertNotIn("vigilance", stale_engine._combat_keywords(stale_target))

    @staticmethod
    def pass_priority(session) -> None:
        for seat in session.engine.seats:
            result = session.act(f"pilot:{seat}", {"action_id": "pass"})
            if not result.ok:
                raise AssertionError(result.summary)

    def choose_replacements(self, session) -> None:
        for _ in range(8):
            decision = session.engine.state.pending_decision
            if decision is None or decision.kind != "replacement.order":
                return
            projected = StateProjector(
                self.db,
                session.engine.state,
            )._decision("pilot:A")
            selected = projected["ctx"]["options"][0]["id"]
            result = scenario.accepted_action(self, session.act,
                "pilot:A",
                {
                    "action_id": "choose",
                    "choices": {"replacement": selected},
                },
            )
        self.fail("Replacement sequence did not converge")

    def test_counter_replacement_suspends_and_resumes_remaining_sequence_exactly(
        self,
    ):
        session = self.session(60812201)
        engine = session.engine
        target = self.add_permanent(
            engine,
            seat="A",
            name="Elves of Deep Shadow",
            ref="sequence-target",
        )
        self.add_permanent(
            engine,
            seat="A",
            name="Doubling Season",
            ref="sequence-doubling",
        )
        self.add_permanent(
            engine,
            seat="A",
            name="Doc Samson, Super Psychiatrist",
            ref="sequence-doc",
        )
        self.stage_sequence(
            session,
            target=target,
            key="counter-sequence-replay",
            effects=[
                {
                    "op": "modify_stats_until_end_of_turn",
                    "card": "$target.0",
                    "power": 2,
                    "toughness": 1,
                },
                {
                    "op": "place_counters",
                    "card": "$target.0",
                    "counter": "flying",
                    "amount": 1,
                    "source": "$source",
                },
                {
                    "op": "grant_keyword_until_end_of_turn",
                    "card": "$target.0",
                    "keyword": "Hexproof",
                },
            ],
        )
        self.pass_priority(session)
        self.assertEqual("replacement.order", engine.state.pending_decision.kind)
        self.assertEqual(3, engine._numeric_stat(target.object_id, "power"))
        self.assertNotIn("hexproof", engine._combat_keywords(target))
        self.assertNotIn("flying", target.counters)

        self.choose_replacements(session)
        self.assertGreater(target.counters["flying"], 1)
        self.assertIn("flying", engine._combat_keywords(target))
        self.assertIn("hexproof", engine._combat_keywords(target))
        self.assertEqual(2, len(engine.state.continuous_effects))
        expected_hash = authoritative_state_hash(engine.state)

        replay = assert_saved_fixture_replay(self, session, "counter-sequence-record")
        self.assertEqual(expected_hash, replay["final_state_hash"])
        change_permanent_counter(
            engine,
            target,
            "flying",
            -target.counters["flying"],
        )
        self.assertNotIn("flying", engine._combat_keywords(target))

    def test_four_player_sequence_choice_is_seat_scoped_and_replays(self):
        session = self.session(60812202, players=4)
        engine = session.engine
        target = self.add_permanent(
            engine,
            seat="A",
            name="Elves of Deep Shadow",
            ref="four-player-sequence-target",
        )
        self.add_permanent(
            engine,
            seat="A",
            name="Doubling Season",
            ref="four-player-sequence-doubling",
        )
        self.add_permanent(
            engine,
            seat="A",
            name="Doc Samson, Super Psychiatrist",
            ref="four-player-sequence-doc",
        )
        self.stage_sequence(
            session,
            target=target,
            key="four-player-counter-sequence",
            effects=[
                {
                    "op": "place_counters",
                    "card": "$target.0",
                    "counter": "+1/+1",
                    "amount": 1,
                    "source": "$source",
                },
                {
                    "op": "modify_stats_until_end_of_turn",
                    "card": "$target.0",
                    "power": 1,
                    "toughness": 1,
                },
            ],
        )
        self.pass_priority(session)
        projector = StateProjector(self.db, engine.state)
        projected = projector._decision("pilot:A")
        self.assertIsNotNone(projected)
        for seat in ("B", "C", "D"):
            self.assertIsNone(projector._decision(f"pilot:{seat}"))
        rendered = json.dumps(projected, sort_keys=True)
        self.assertNotIn(target.object_id, rendered)
        self.choose_replacements(session)
        expected_hash = authoritative_state_hash(engine.state)

        replay = assert_saved_fixture_replay(self, session, "four-player-sequence-record")
        self.assertEqual(expected_hash, replay["final_state_hash"])

    def test_zone_object_keyword_survives_cleanup_and_source_departure_but_not_target_reentry(
        self,
    ):
        session = self.session(60812205)
        engine = session.engine
        source = self.add_permanent(
            engine,
            seat="A",
            name="Sensei's Divining Top",
            ref="zone-object-keyword-source",
        )
        target = self.add_permanent(
            engine,
            seat="A",
            name="Elves of Deep Shadow",
            ref="zone-object-keyword-target",
        )
        self.stage_sequence(
            session,
            target=target,
            key="zone-object-keyword-sequence",
            effects=[
                {
                    "op": "place_counters",
                    "card": "$target.0",
                    "counter": "+1/+1",
                    "amount": 1,
                    "source": "$source",
                },
                {
                    "op": "grant_zone_object_keyword",
                    "card": "$target.0",
                    "keyword": "Flying",
                },
            ],
        )
        stack_item = engine.state.stack[-1]
        stack_item.source_object_id = source.object_id
        stack_item.context["source_logical_object_id"] = (
            source.logical_object_id
        )
        self.pass_priority(session)

        self.assertEqual(1, target.counters["+1/+1"])
        self.assertIn("flying", engine._combat_keywords(target))
        grant = next(
            effect
            for effect in engine.state.continuous_effects
            if effect.duration is ContinuousEffectDuration.ZONE_OBJECT
            and effect.locked_objects
            and effect.locked_objects[0].object_id == target.object_id
        )
        self.assertEqual(source.object_id, grant.source_id)
        self.assertEqual(0, expire_end_of_turn_continuous_effects(engine.state))
        self.assertIn("flying", engine._combat_keywords(target))

        engine.move_card(source.object_id, "graveyard", reason="source left")
        self.assertIn("flying", engine._combat_keywords(target))
        original_logical_id = target.logical_object_id
        engine.move_card(target.object_id, "graveyard", reason="target left")
        engine.move_card(target.object_id, "battlefield", reason="target returned")
        self.assertNotEqual(original_logical_id, target.logical_object_id)
        self.assertNotIn("flying", engine._combat_keywords(target))

    def test_four_player_zone_object_keyword_sequence_is_private_and_replays(
        self,
    ):
        session = self.session(60812206, players=4)
        engine = session.engine
        target = self.add_permanent(
            engine,
            seat="A",
            name="Elves of Deep Shadow",
            ref="four-player-zone-object-target",
        )
        self.add_permanent(
            engine,
            seat="A",
            name="Doubling Season",
            ref="four-player-zone-object-doubling",
        )
        self.add_permanent(
            engine,
            seat="A",
            name="Doc Samson, Super Psychiatrist",
            ref="four-player-zone-object-doc",
        )
        self.stage_sequence(
            session,
            target=target,
            key="four-player-zone-object-sequence",
            effects=[
                {
                    "op": "place_counters",
                    "card": "$target.0",
                    "counter": "+1/+1",
                    "amount": 1,
                    "source": "$source",
                },
                {
                    "op": "grant_zone_object_keyword",
                    "card": "$target.0",
                    "keyword": "Trample",
                },
            ],
        )
        self.pass_priority(session)
        projector = StateProjector(self.db, engine.state)
        projected = projector._decision("pilot:A")
        self.assertIsNotNone(projected)
        self.assertNotIn(target.object_id, json.dumps(projected, sort_keys=True))
        for seat in ("B", "C", "D"):
            self.assertIsNone(projector._decision(f"pilot:{seat}"))
        self.choose_replacements(session)

        self.assertGreater(target.counters["+1/+1"], 1)
        self.assertIn("trample", engine._combat_keywords(target))
        expected_hash = authoritative_state_hash(engine.state)
        replay = assert_saved_fixture_replay(self, session, "zone-object-sequence-record")
        self.assertEqual(expected_hash, replay["final_state_hash"])

    def test_zone_object_keyword_replacement_continuation_survives_restart(self):
        session = self.session(60812208, players=4)
        engine = session.engine
        target = self.add_permanent(
            engine,
            seat="A",
            name="Elves of Deep Shadow",
            ref="restart-zone-object-target",
        )
        self.add_permanent(
            engine,
            seat="A",
            name="Doubling Season",
            ref="restart-zone-object-doubling",
        )
        self.add_permanent(
            engine,
            seat="A",
            name="Doc Samson, Super Psychiatrist",
            ref="restart-zone-object-doc",
        )
        self.stage_sequence(
            session,
            target=target,
            key="restart-zone-object-sequence",
            effects=[
                {
                    "op": "place_counters",
                    "card": "$target.0",
                    "counter": "+1/+1",
                    "amount": 1,
                    "source": "$source",
                },
                {
                    "op": "grant_zone_object_keyword",
                    "card": "$target.0",
                    "keyword": "Vigilance",
                },
            ],
        )
        self.pass_priority(session)
        self.assertEqual("replacement.order", engine.state.pending_decision.kind)

        with tempfile.TemporaryDirectory() as temporary:
            record_dir = Path(temporary) / "zone-object-restart"
            session.save(record_dir)
            restarted = CommanderSession.load(self.db, record_dir)
            projector = StateProjector(self.db, restarted.engine.state)
            packet = projector._decision("pilot:A")
            self.assertIsNotNone(packet)
            for seat in ("B", "C", "D"):
                self.assertIsNone(projector._decision(f"pilot:{seat}"))
            selection = packet["ctx"]["options"][0]["id"]
            result = scenario.accepted_action(self, restarted.act,
                "pilot:A",
                {
                    "action_id": "choose",
                    "choices": {"replacement": selection},
                },
            )
            restarted_target = restarted.engine.state.cards[target.object_id]
            self.assertGreater(restarted_target.counters["+1/+1"], 1)
            self.assertIn(
                "vigilance",
                restarted.engine._combat_keywords(restarted_target),
            )
            restarted.save(record_dir)
            replay = replay_record(record_dir, self.db, verify=True)

        self.assertTrue(replay["ok"], replay)
        self.assertEqual(
            authoritative_state_hash(restarted.engine.state),
            replay["final_state_hash"],
        )

    def test_zone_object_keyword_continuation_rejects_stale_target_identity(self):
        session = self.session(60812209)
        engine = session.engine
        target = self.add_permanent(
            engine,
            seat="A",
            name="Elves of Deep Shadow",
            ref="stale-zone-object-target",
        )
        self.add_permanent(
            engine,
            seat="A",
            name="Doubling Season",
            ref="stale-zone-object-doubling",
        )
        self.add_permanent(
            engine,
            seat="A",
            name="Doc Samson, Super Psychiatrist",
            ref="stale-zone-object-doc",
        )
        self.stage_sequence(
            session,
            target=target,
            key="stale-zone-object-sequence",
            effects=[
                {
                    "op": "place_counters",
                    "card": "$target.0",
                    "counter": "+1/+1",
                    "amount": 1,
                    "source": "$source",
                },
                {
                    "op": "grant_zone_object_keyword",
                    "card": "$target.0",
                    "keyword": "Flying",
                },
            ],
        )
        self.pass_priority(session)
        self.assertEqual("replacement.order", engine.state.pending_decision.kind)
        packet = StateProjector(self.db, engine.state)._decision("pilot:A")
        self.assertIsNotNone(packet)
        selection = packet["ctx"]["options"][0]["id"]

        original_logical_id = target.logical_object_id
        engine.move_card(target.object_id, "graveyard", reason="stale target left")
        engine.move_card(target.object_id, "battlefield", reason="stale target returned")
        self.assertNotEqual(original_logical_id, target.logical_object_id)
        result = scenario.rejected_action_without_message(self, session.act,
            "pilot:A",
            {
                "action_id": "choose",
                "choices": {"replacement": selection},
            },
        )
        current = engine.state.cards[target.object_id]
        self.assertEqual({}, current.counters)
        self.assertNotIn("flying", engine._combat_keywords(current))
        self.assertFalse(engine.state.continuous_effects)

    def test_zone_object_keyword_commit_mutant_is_killed(self):
        session = self.session(60812207)
        target = self.add_permanent(
            session.engine,
            seat="A",
            name="Elves of Deep Shadow",
            ref="zone-object-keyword-mutation-target",
        )
        self.stage_sequence(
            session,
            target=target,
            key="zone-object-keyword-mutation",
            effects=[
                {
                    "op": "place_counters",
                    "card": "$target.0",
                    "counter": "+1/+1",
                    "amount": 1,
                    "source": "$source",
                },
                {
                    "op": "grant_zone_object_keyword",
                    "card": "$target.0",
                    "keyword": "Flying",
                },
            ],
        )
        first = scenario.accepted_action(self, session.act, "pilot:A", {"action_id": "pass"})
        with patch(
            "quorune.zone_object_keyword_grants."
            "create_resolution_continuous_effect",
            return_value=None,
        ):
            result = session.act("pilot:B", {"action_id": "pass"})
        self.assertFalse(result.ok)
        current = session.engine.state.cards[target.object_id]
        self.assertEqual({}, current.counters)
        self.assertNotIn("flying", session.engine._combat_keywords(current))
        self.assertFalse(session.engine.state.continuous_effects)

    def test_stale_target_rolls_back_before_sequence_mutation(self):
        session = self.session(60812203)
        engine = session.engine
        target = self.add_permanent(
            engine,
            seat="A",
            name="Elves of Deep Shadow",
            ref="stale-sequence-target",
        )
        self.stage_sequence(
            session,
            target=target,
            key="stale-counter-sequence",
            effects=[
                {
                    "op": "modify_stats_until_end_of_turn",
                    "card": "$target.0",
                    "power": 2,
                    "toughness": 2,
                },
                {
                    "op": "place_counters",
                    "card": "$target.0",
                    "counter": "+1/+1",
                    "amount": 1,
                    "source": "$source",
                },
            ],
        )
        engine.move_card(target.object_id, "graveyard", reason="stale target")
        self.pass_priority(session)

        self.assertEqual({}, target.counters)
        self.assertFalse(engine.state.continuous_effects)
        self.assertFalse(
            any(item.ref == "S-stale-counter-sequence" for item in engine.state.stack)
        )

    def test_keyword_counter_characteristic_mutant_is_killed(self):
        session = self.session(60812204)
        target = self.add_permanent(
            session.engine,
            seat="A",
            name="Elves of Deep Shadow",
            ref="keyword-counter-mutation-target",
        )
        target.counters["flying"] = 1

        def exact() -> None:
            self.assertIn("flying", session.engine._combat_keywords(target))

        exact()
        with patch(
            "quorune.characteristic_evaluation.keyword_counter_abilities",
            return_value=(),
        ):
            with self.assertRaises(AssertionError):
                exact()


_SOURCE_EXCLUDED_TARGETS = {
    "schema_version": 1,
    "source": "pinned Oracle 0ec26cce4105ca96083453d98cfa50974b149de096aeb276f4844394bfd9a813",
    "cards": [
        {
            "oracle_id": "40e8ade9-9cec-4983-ab11-d9e6278fb29f",
            "name": "Weed-Pruner Poplar", "mana_cost": "{4}{B}", "cmc": 5.0,
            "type_line": "Creature — Treefolk Assassin",
            "oracle_text": (
                "At the beginning of your upkeep, target creature other than this creature gets -1/-1 "
                "until end of turn."
            ),
            "power": "3", "toughness": "3", "loyalty": None, "defense": None, "layout": "normal",
            "released_at": "2008-02-01", "colors": ["B"], "color_identity": ["B"], "keywords": [], "faces": [],
            "produced_mana": [],
            "legalities": {
                "alchemy": "not_legal", "brawl": "not_legal", "commander": "legal",
                "competitivebrawl": "not_legal", "duel": "legal", "future": "not_legal",
                "gladiator": "not_legal", "historic": "not_legal", "legacy": "legal", "modern": "legal",
                "oathbreaker": "legal", "oldschool": "not_legal", "pauper": "legal",
                "paupercommander": "legal", "penny": "legal", "pioneer": "not_legal", "predh": "legal",
                "premodern": "not_legal", "standard": "not_legal", "standardbrawl": "not_legal",
                "timeless": "not_legal", "tlr": "not_legal", "vintage": "legal",
            },
        },
        {
            "oracle_id": "e049eb22-a01a-463e-8de9-705d6eaf84e2",
            "name": "Elegant Entourage", "mana_cost": "{3}{G}", "cmc": 4.0,
            "type_line": "Creature — Elf Druid",
            "oracle_text": (
                "Alliance — Whenever another creature you control enters, target creature other than this "
                "creature gets +1/+1 and gains trample until end of turn."
            ),
            "power": "4", "toughness": "4", "loyalty": None, "defense": None, "layout": "normal",
            "released_at": "2022-04-29", "colors": ["G"], "color_identity": ["G"], "keywords": ["Alliance"],
            "faces": [], "produced_mana": [],
            "legalities": {
                "alchemy": "not_legal", "brawl": "legal", "commander": "legal", "competitivebrawl": "legal",
                "duel": "legal", "future": "not_legal", "gladiator": "legal", "historic": "legal",
                "legacy": "legal", "modern": "legal", "oathbreaker": "legal", "oldschool": "not_legal",
                "pauper": "not_legal", "paupercommander": "not_legal", "penny": "not_legal",
                "pioneer": "legal", "predh": "not_legal", "premodern": "not_legal", "standard": "not_legal",
                "standardbrawl": "not_legal", "timeless": "legal", "tlr": "not_legal", "vintage": "legal",
            },
        },
    ],
    "rulings": [
        {
            "oracle_id": "40e8ade9-9cec-4983-ab11-d9e6278fb29f",
            "published_at": "2008-04-01", "source": "wotc",
            "comment": (
                "The ability is mandatory. If you’re the only player who controls any other creatures, you "
                "must target one of your own creatures with the ability."
            ),
        },
    ],
}


class SourceExcludedTargetTriggerTests(InheritedNativeFixture, unittest.TestCase):
    """CR 603.3d, 608.2b and 514.2. Choose another creature on placement, then revalidate."""

    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        directory = Path(cls.temporary.name)
        fixture = directory / "source-excluded-targets.json"
        fixture.write_text(json.dumps(_SOURCE_EXCLUDED_TARGETS), encoding="utf-8")
        database = directory / "source-excluded-targets.sqlite3"
        build_fixture_database([
            ROOT / "tests/fixtures/source-upkeep-targeted-transfer-cards.json", fixture,
        ], database)
        finish_native_database(cls, database, deck_name="Source-excluding triggers",
                               commander="Isamaru, Hound of Konda", land="Plains")

    def test_both_printed_triggers_bind_a_single_source_excluding_creature(self):
        for name, event, amount in (
            ("Weed-Pruner Poplar", "step.begin", -1),
            ("Elegant Entourage", "creature.enter", 1),
        ):
            with self.subTest(name=name):
                record = self.db.lookup(name, fuzzy=False)
                settings = {"capability_registry": self.registry, "capability_profile": "commander_review"}
                ir = compile_oracle_card(record, **settings)
                self.assertEqual("exact", ir.status, ir.material_residuals)
                self.assertFalse(ir.material_residuals)
                face, = ir.faces
                node, = face.nodes
                self.assertEqual(("triggered_ability", event), (node.kind, node.event))
                self.assertEqual((0, len(record.oracle_text)), (node.span.start, node.span.end))
                self.assertEqual(record.oracle_text, node.text)
                self.assertEqual({
                    "zones": ["battlefield"], "categories": ["permanent"], "types_any": ["creature"],
                    "count": 1, "source_exclusion": True,
                }, node.target_schema)
                self.assertIn("target.revalidate_resolution", node.capability_closure)
                self.assertIn("trigger.placement.apnap", node.capability_closure)
                expected = [{"op": "modify_stats_until_end_of_turn", "card": "$target.0",
                             "power": amount, "toughness": amount}]
                if event == "creature.enter":
                    expected.append({"op": "grant_keyword_until_end_of_turn", "card": "$target.0",
                                     "keyword": "Trample"})
                self.assertEqual(expected, list(node.effects))
                for changed in ("other than that creature", "other than enchanted creature"):
                    text = record.oracle_text.replace("other than this creature", changed)
                    rejected = compile_oracle_card(replace(record, oracle_text=text), **settings)
                    self.assertTrue(rejected.material_residuals, text)

    def choose_creature(self, game, source, selected, legal):
        self.assertEqual(("semantic.target", ["pilot:A"]),
                         (game.state.pending_decision.kind, list(game.pending_principals())))
        schema = game.packet("pilot:A", full=True)["decision"]["ctx"]["target_schema"]
        self.assertCountEqual([card.ref for card in legal], schema["legal_refs"])
        for refs in ([], [source.ref], [selected.ref, selected.ref]):
            assert_rejected_action_preserves_state_hash(
                self, game, "pilot:A", {"action_id": "choose", "targets": refs},
            )
        game = self.replay(game, load=True)
        self.target(game, "A", [selected.ref])
        trigger, = game.state.stack
        self.assertEqual((source.object_id, "A", [selected.ref]),
                         (trigger.source_object_id, trigger.controller, trigger.targets))
        return game

    def assert_creature(self, game, creature, size, *, trample=False):
        live = game.state.cards[creature.object_id]
        self.assertEqual("battlefield", live.zone)
        stats = tuple(game.engine._numeric_stat(live.object_id, stat) for stat in ("power", "toughness"))
        self.assertEqual((size, size), stats)
        self.assertEqual(trample, "trample" in game.engine._combat_keywords(live))

    def test_upkeep_requires_even_the_only_friendly_creature_then_expires(self):
        for index, owner in enumerate(("A", "B", None)):
            with self.subTest(owner=owner):
                game = self.session(60339100 + index)
                game.state.config.semantic_policy = "trusted_only"
                source = self.add(game.engine, "Weed-Pruner Poplar")
                self.assert_closed(game, source)
                bear = self.add(game.engine, "Grizzly Bears", seat=owner) if owner else None
                private = self.add(game.engine, "Unsummon", seat="C", zone="hand", ref="private-upkeep-card")
                game.engine.move_card(game.state.players["A"].zones["hand"][0], "library", log=False)
                self.enter_owner_upkeep(game)
                if bear is None:
                    self.assertFalse(game.state.stack)
                    self.assertEqual("priority", game.state.pending_decision.kind)
                else:
                    game = self.choose_creature(game, source, bear, [bear])
                    self.assert_creature(game, bear, 2)
                    self.assertIsNone(self.resolve(game))
                    self.assert_creature(game, bear, 1)
                    self.assert_creature(game, source, 3)
                    self.until(game, lambda g: g.state.active_player != "A" and g.state.step == "upkeep")
                    self.assertFalse(game.state.stack)
                    self.assertEqual("priority", game.state.pending_decision.kind)
                    self.assert_creature(game, bear, 2)
                loaded = self.replay(game, load=True)
                self.assertEqual(authoritative_state_hash(game.state), authoritative_state_hash(loaded.state))
                for seat in "ABD":
                    self.assertNotIn(private.ref, json.dumps(loaded.packet("pilot:" + seat, full=True)))

    def test_alliance_can_target_the_entrant_or_an_opponent_and_rechecks_at_resolution(self):
        for index, target in enumerate(("entrant", "opponent", "departed")):
            with self.subTest(target=target):
                game = self.session(60339110 + index)
                game.state.config.semantic_policy = "trusted_only"
                source = self.add(game.engine, "Elegant Entourage", zone="hand")
                entrant = self.add(game.engine, "Grizzly Bears", zone="hand")
                opponent = self.add(game.engine, "Grizzly Bears", seat="B", ref="opposing-bear")
                for number in range(5):
                    self.add(game.engine, "Forest", ref=f"alliance-land-{number}")
                land = self.add(game.engine, "Forest", zone="hand")
                response = self.add(game.engine, "Unsummon", seat="B", zone="hand", ref="private-response")
                self.add(game.engine, "Island", seat="B")
                scenario.prepare_checkpoint(self, game, source, response)
                self.cast_for(game, "A", source)
                self.assertIsNone(self.resolve(game))
                self.assertFalse(game.state.stack)
                self.priority(game, "A")
                scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "play-land:" + land.ref})
                self.assertFalse(game.state.stack)
                self.cast_for(game, "A", entrant)
                self.assertEqual("semantic.target", self.resolve(game).kind)
                chosen, other = (opponent, entrant) if target == "opponent" else (entrant, opponent)
                game = self.choose_creature(game, source, chosen, [entrant, opponent])
                for seat in "ACD":
                    self.assertNotIn(response.ref, json.dumps(game.packet("pilot:" + seat, full=True)))
                if target == "departed":
                    self.cast_for(game, "B", response, [chosen.ref])
                    self.resolve_top(game)
                    self.assertEqual("hand", game.state.cards[chosen.object_id].zone)
                self.assertIsNone(self.resolve(game))
                self.assert_creature(game, other, 2)
                self.assert_creature(game, source, 4)
                if target == "departed":
                    self.assertEqual("hand", game.state.cards[chosen.object_id].zone)
                else:
                    self.assert_creature(game, chosen, 3, trample=True)
                    self.until(game, lambda g: g.state.active_player != "A" and g.state.step == "upkeep")
                    self.assert_creature(game, chosen, 2)
                self.replay(game, load=True)

    def test_opponents_creature_entry_does_not_trigger_alliance(self):
        game = self.session(60339120)
        game.state.config.semantic_policy = "trusted_only"
        source = self.add(game.engine, "Elegant Entourage")
        other = self.add(game.engine, "Grizzly Bears", seat="B", zone="hand")
        for number in range(2):
            self.add(game.engine, "Forest", seat="B", ref=f"opposing-land-{number}")
        scenario.prepare_checkpoint(self, game, source, actor="B", active="B")
        self.cast_for(game, "B", other)
        self.assertIsNone(self.resolve(game))
        self.assertFalse(game.state.stack)
        self.assert_creature(game, other, 2)
        self.replay(game, load=True)


if __name__ == "__main__":
    unittest.main()
