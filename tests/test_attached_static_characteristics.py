from __future__ import annotations

import copy
from contextlib import nullcontext
from dataclasses import replace
import json
from pathlib import Path
import tempfile
import unittest
from unittest import mock

from common import keep_all, load_assets, make_session, pass_current, load_fixture_decks
from inherited_composition_fixture import InheritedNativeFixture
from quorune.ability_fragments import (
    StaticComponentSpec,
    ability_fragment_to_dict,
    canonical_ability_fragments,
    granted_triggered_specs,
)
from quorune.abilities import parse_activated_abilities
from quorune.attachments import (
    AttachmentRelationError,
    attach_objects,
    attached_object_identity,
    detach_object,
)
from quorune.card_programs.runtime import (
    collect_card_program_continuous_effects,
)
from quorune.card_programs.validation import canonical_program_fingerprint, program_source_is_current
from quorune.carddb import CardDatabase, CardRecord
from quorune.characteristic_read_frames import CharacteristicReadHost
from quorune.compiler.continuous_templates import (
    attached_fixed_characteristics_handler,
)
from quorune.compiler.target_effect_corpus_assurance import (
    TargetEffectCorpusCollector,
)
from quorune.continuous_effect_model import (
    ContinuousEffect,
    ContinuousEffectDuration,
    ContinuousEffectError,
    ContinuousEffectOrigin,
    ContinuousEffectRelation,
    ContinuousObjectIdentity,
    ContinuousOperation,
    Layer,
)
from quorune.continuous_effect_state import (
    commit_continuous_effect,
    expire_end_of_turn_continuous_effects,
)
from quorune.continuous_effects import (
    CharacteristicState,
    evaluate_continuous_effects,
)
from quorune.deck import DeckDefinition, DeckEntry
from quorune.errors import GameRuleError
from quorune.model import CardInstance, CombatState, StackItem
from quorune.oracle_ir import (
    compile_oracle_card,
    generated_programs,
    register_generated_programs,
)
from quorune.record import authoritative_state_hash, checkpoint_envelope, replay_record
from quorune.rules.capabilities import (
    load_default_capability_registry,
)
from quorune.semantic_runtime import (
    AttachedFixedCharacteristicsHandler,
    ContinuousEffectSourceContext,
    SemanticNodeError,
)
from quorune.semantics import SemanticProgram
from quorune.trigger_participation import WardSpec
from scripts.build_test_database import build_fixture_database


ROOT = Path(__file__).resolve().parents[1]
ATTACHED_GRANT_FIXTURE = (
    ROOT / "tests" / "fixtures" / "attached-quoted-ability-grants.json"
)


def attached_grant_record(
    oracle_text: str,
    *,
    type_line: str = "Enchantment — Aura",
) -> CardRecord:
    return CardRecord(
        oracle_id="fixture:attached-grant",
        name="Attached Grant Fixture",
        mana_cost="{1}{U}",
        mana_value=2.0,
        type_line=type_line,
        oracle_text=oracle_text,
        power=None,
        toughness=None,
        loyalty=None,
        defense=None,
        colors=("U",),
        color_identity=("U",),
        keywords=(),
        produced_mana=(),
        layout="normal",
        released_at="2026-09-01",
        legalities={"commander": "legal"},
        faces=(),
        raw={},
    )


class RulinglessCardDatabase:
    @staticmethod
    def rulings(_record):
        return ()


def descriptor(line: str) -> dict:
    compiled = attached_fixed_characteristics_handler(line)
    if compiled is None:
        raise AssertionError(f"fixture did not compile: {line}")
    return copy.deepcopy(dict(compiled[1]))


def card(
    object_id: str,
    *,
    zone: str = "battlefield",
    controller: str = "A",
    zone_change_counter: int = 0,
    zone_timestamp: int = 1,
) -> CardInstance:
    return CardInstance(
        object_id=object_id,
        ref=object_id,
        oracle_id=f"oracle:{object_id}",
        printed_name=object_id,
        owner=controller,
        controller=controller,
        zone=zone,
        zone_change_counter=zone_change_counter,
        zone_timestamp=zone_timestamp,
    )


class AttachmentRelationTests(unittest.TestCase):
    def test_attach_reattach_and_detach_own_reciprocal_timestamped_relation(self):
        source = card("equipment", zone_timestamp=3)
        first = card("first")
        second = card("second")
        cards = {value.object_id: value for value in (source, first, second)}

        first_transition = attach_objects(
            cards, source, first, source_timestamp=7
        )
        self.assertTrue(first_transition.changed)
        self.assertEqual(7, source.zone_timestamp)
        self.assertEqual(first.object_id, source.attached_to)
        self.assertEqual([source.object_id], first.attachments)
        self.assertEqual(
            ContinuousObjectIdentity(
                object_id=first.object_id,
                logical_object_id=first.logical_object_id,
            ),
            attached_object_identity(cards, source),
        )

        second_transition = attach_objects(
            cards, source, second, source_timestamp=11
        )
        self.assertEqual(first.object_id, second_transition.previous_target_id)
        self.assertEqual(11, source.zone_timestamp)
        self.assertEqual([], first.attachments)
        self.assertEqual([source.object_id], second.attachments)

        detached = detach_object(cards, source)
        self.assertTrue(detached.changed)
        self.assertIsNone(source.attached_to)
        self.assertEqual([], second.attachments)
        self.assertEqual(11, source.zone_timestamp)

    def test_reattaching_to_same_object_preserves_timestamp(self):
        source = card("aura", zone_timestamp=3)
        target = card("target")
        cards = {source.object_id: source, target.object_id: target}
        attach_objects(cards, source, target, source_timestamp=7)
        transition = attach_objects(
            cards, source, target, source_timestamp=99
        )
        self.assertFalse(transition.changed)
        self.assertEqual(7, source.zone_timestamp)

    def test_malformed_relation_fails_before_mutation(self):
        source = card("equipment")
        previous = card("previous")
        target = card("target")
        cards = {value.object_id: value for value in (source, previous, target)}
        source.attached_to = previous.object_id
        before = {
            key: value.to_dict() for key, value in cards.items()
        }
        with self.assertRaisesRegex(
            AttachmentRelationError, "not reciprocal"
        ):
            attach_objects(cards, source, target, source_timestamp=9)
        self.assertEqual(
            before, {key: value.to_dict() for key, value in cards.items()}
        )

    def test_identity_requires_live_reciprocal_phased_in_battlefield_objects(self):
        source = card("aura")
        target = card("target")
        cards = {source.object_id: source, target.object_id: target}
        source.attached_to = target.object_id
        self.assertIsNone(attached_object_identity(cards, source))
        target.attachments.append(source.object_id)
        self.assertIsNotNone(attached_object_identity(cards, source))
        target.phased_out = True
        self.assertIsNone(attached_object_identity(cards, source))


class AttachedContinuousModelTests(unittest.TestCase):
    @staticmethod
    def context(
        *, logical_object_id: str = "target@0"
    ) -> ContinuousEffectSourceContext:
        return ContinuousEffectSourceContext(
            source_object_id="source",
            source_ref="S1",
            source_controller="A",
            source_timestamp=5,
            component_id="test:attached:0",
            attached_object=ContinuousObjectIdentity(
                object_id="target",
                logical_object_id=logical_object_id,
            ),
        )

    @staticmethod
    def base() -> CharacteristicState:
        return CharacteristicState(
            name="Target",
            controller="B",
            card_types={"Creature"},
            subtypes={"Human"},
            abilities=[],
            power=1,
            toughness=1,
        )

    def test_fixed_modifier_and_keyword_apply_only_to_exact_logical_object(self):
        effects = AttachedFixedCharacteristicsHandler().lower(
            descriptor(
                "Equipped creature gets +2/+1 and has flying and vigilance."
            ),
            self.context(),
        )
        applied = evaluate_continuous_effects(
            self.base(),
            effects,
            context={
                "object_id": "target",
                "logical_object_id": "target@0",
                "zone": "battlefield",
                "owner": "B",
            },
        )
        self.assertEqual(3, applied.characteristics["power"])
        self.assertEqual(2, applied.characteristics["toughness"])
        self.assertEqual(
            {"Flying", "Vigilance"},
            set(applied.characteristics["abilities"]),
        )

        returned = evaluate_continuous_effects(
            self.base(),
            effects,
            context={
                "object_id": "target",
                "logical_object_id": "target@1",
                "zone": "battlefield",
                "owner": "B",
            },
        )
        self.assertEqual(1, returned.characteristics["power"])
        self.assertFalse(returned.applied_effects)

    def test_attached_subject_type_is_rechecked_before_modifier_layers(self):
        descriptor_value = descriptor(
            "Enchanted creature gets -4/-0."
        )
        self.assertEqual(
            ["creature"],
            descriptor_value["condition"]["types_all"],
        )
        effects = AttachedFixedCharacteristicsHandler().lower(
            descriptor_value,
            self.context(),
        )
        vehicle = CharacteristicState(
            name="Vehicle",
            controller="B",
            card_types={"Artifact"},
            subtypes={"Vehicle"},
            abilities=[],
            power=4,
            toughness=4,
        )
        result = evaluate_continuous_effects(
            vehicle,
            effects,
            context={
                "object_id": "target",
                "logical_object_id": "target@0",
                "zone": "battlefield",
                "owner": "B",
            },
        )
        self.assertEqual(4, result.characteristics["power"])
        self.assertFalse(result.applied_effects)

        legacy = copy.deepcopy(descriptor_value)
        legacy["condition"].pop("types_all")
        legacy_effects = AttachedFixedCharacteristicsHandler().lower(
            legacy,
            self.context(),
        )
        legacy_result = evaluate_continuous_effects(
            vehicle,
            legacy_effects,
            context={
                "object_id": "target",
                "logical_object_id": "target@0",
                "zone": "battlefield",
                "owner": "B",
            },
        )
        self.assertEqual(0, legacy_result.characteristics["power"])

    def test_type_and_ability_removal_use_their_canonical_layers(self):
        type_effect = AttachedFixedCharacteristicsHandler().lower(
            descriptor(
                "Enchanted creature is a Zombie in addition to its other types."
            ),
            self.context(),
        )
        removal = AttachedFixedCharacteristicsHandler().lower(
            descriptor("Enchanted creature loses flying."),
            ContinuousEffectSourceContext(
                source_object_id="second-source",
                source_ref="S2",
                source_controller="C",
                source_timestamp=8,
                component_id="test:attached:1",
                attached_object=self.context().attached_object,
            ),
        )
        base = self.base()
        base.abilities.append("Flying")
        result = evaluate_continuous_effects(
            base,
            (*type_effect, *removal),
            context={
                "object_id": "target",
                "logical_object_id": "target@0",
                "zone": "battlefield",
                "owner": "B",
            },
        )
        self.assertEqual({"human", "zombie"}, {
            value.casefold() for value in result.characteristics["subtypes"]
        })
        self.assertNotIn("Flying", result.characteristics["abilities"])

    def test_dynamic_transform_and_remove_then_grant_use_canonical_layers(self):
        dynamic = AttachedFixedCharacteristicsHandler().lower(
            descriptor(
                "Enchanted creature gets +1/+1 for each artifact you control."
            ),
            replace(self.context(), resolved_quantity=3),
        )
        scaled = evaluate_continuous_effects(
            self.base(),
            dynamic,
            context={
                "object_id": "target",
                "logical_object_id": "target@0",
                "zone": "battlefield",
                "owner": "B",
            },
        )
        self.assertEqual(4, scaled.characteristics["power"])
        self.assertEqual(4, scaled.characteristics["toughness"])

        transformed = AttachedFixedCharacteristicsHandler().lower(
            descriptor(
                "Enchanted creature loses all abilities and is a blue Frog "
                "creature with base power and toughness 1/1."
            ),
            self.context(),
        )
        base = self.base()
        base.card_types.add("Artifact")
        base.colors.add("R")
        base.abilities.append("Flying")
        frog = evaluate_continuous_effects(
            base,
            transformed,
            context={
                "object_id": "target",
                "logical_object_id": "target@0",
                "zone": "battlefield",
                "owner": "B",
            },
        ).characteristics
        self.assertEqual(["Creature"], frog["card_types"])
        self.assertEqual(["Frog"], frog["subtypes"])
        self.assertEqual(["U"], frog["colors"])
        self.assertEqual([], frog["abilities"])
        self.assertEqual((1, 1), (frog["power"], frog["toughness"]))

        darksteel = AttachedFixedCharacteristicsHandler().lower(
            descriptor(
                "Enchanted creature is an Insect artifact creature with base "
                "power and toughness 0/1 and has indestructible, and it loses "
                "all other abilities, card types, and creature types."
            ),
            self.context(),
        )
        mutation = evaluate_continuous_effects(
            self.base(),
            darksteel,
            context={
                "object_id": "target",
                "logical_object_id": "target@0",
                "zone": "battlefield",
                "owner": "B",
            },
        ).characteristics
        self.assertEqual({"Artifact", "Creature"}, set(mutation["card_types"]))
        self.assertEqual(["Insect"], mutation["subtypes"])
        self.assertEqual(["Indestructible"], mutation["abilities"])
        self.assertEqual((0, 1), (mutation["power"], mutation["toughness"]))

        all_types_base = self.base()
        all_types_base.subtypes.add("Equipment")
        all_types = evaluate_continuous_effects(
            all_types_base,
            AttachedFixedCharacteristicsHandler().lower(
                descriptor(
                    "Equipped creature gets +1/+1 and is every creature type."
                ),
                self.context(),
            ),
            context={
                "object_id": "target",
                "logical_object_id": "target@0",
                "zone": "battlefield",
                "owner": "B",
            },
        ).characteristics["subtypes"]
        self.assertIn("Equipment", all_types)
        self.assertIn("Goblin", all_types)

    def test_attached_fixed_ward_uses_current_fragment(self):
        effects = AttachedFixedCharacteristicsHandler().lower(
            descriptor(
                "Enchanted creature gets +3/+3 and has ward {2}."
            ),
            self.context(),
        )
        result = evaluate_continuous_effects(
            self.base(),
            effects,
            context={
                "object_id": "target",
                "logical_object_id": "target@0",
                "zone": "battlefield",
                "owner": "B",
            },
        )
        self.assertEqual(4, result.characteristics["power"])
        self.assertEqual(["Ward {2}"], result.characteristics["abilities"])
        self.assertEqual(
            [
                {
                    "kind": "ward",
                    "value": {"schema_version": 1, "generic_cost": 2},
                }
            ],
            result.characteristics["ability_fragments"],
        )

    def test_relation_round_trip_is_canonical_and_legacy_shape_stays_stable(self):
        effect = AttachedFixedCharacteristicsHandler().lower(
            descriptor("Enchanted creature gets -1/-0."),
            self.context(),
        )[0]
        payload = effect.to_dict()
        self.assertEqual(
            "source_attached_to_object", payload["relation"]
        )
        restored = ContinuousEffect.from_dict(payload)
        self.assertEqual(effect.fingerprint, restored.fingerprint)

        legacy = dict(payload)
        legacy.pop("relation")
        legacy.pop("related_object")
        legacy["origin"] = "object"
        legacy_effect = ContinuousEffect.from_dict(legacy)
        self.assertEqual(legacy, legacy_effect.to_dict())

    def test_relation_model_and_descriptor_fail_closed(self):
        effect = AttachedFixedCharacteristicsHandler().lower(
            descriptor("Equipped creature has shroud."),
            self.context(),
        )[0]
        malformed = effect.to_dict()
        malformed["related_object"] = None
        with self.assertRaises(ContinuousEffectError):
            ContinuousEffect.from_dict(malformed)

        bad_descriptor = descriptor("Equipped creature has shroud.")
        bad_descriptor["modifier"]["power"] = True
        with self.assertRaisesRegex(SemanticNodeError, "integers"):
            AttachedFixedCharacteristicsHandler().validate(bad_descriptor)

        unrelated = copy.deepcopy(effect.to_dict())
        unrelated["relation"] = ContinuousEffectRelation.NONE.value
        with self.assertRaisesRegex(
            ContinuousEffectError, "cannot name a related object"
        ):
            ContinuousEffect.from_dict(unrelated)

    def test_unattached_source_lowers_no_effect(self):
        effects = AttachedFixedCharacteristicsHandler().lower(
            descriptor("Equipped creature has haste."),
            ContinuousEffectSourceContext(
                source_object_id="source",
                source_ref="S1",
                source_controller="A",
                source_timestamp=5,
                component_id="test:unattached",
            ),
        )
        self.assertEqual((), effects)


class AttachedContinuousCompilerTests(unittest.TestCase):
    def test_recipient_attachment_quantity_rejects_legacy_scope_and_open_queries(self):
        from quorune.characteristic_fragments import CharacteristicQuantitySpec, CharacteristicFragmentError
        quantity = descriptor('Equipped creature gets +1/+0 for each Equipment attached to it.')['modifier']['quantity']
        for field, value in (('schema_version', 1), ('exclude_source', True), ('scope', 'unrepresented')):
            with self.assertRaises(CharacteristicFragmentError):
                CharacteristicQuantitySpec.from_dict({**quantity, field:value})
        for text in (
            'Equipped creature gets +1/+0 for each Equipment attached to it with flying.',
            'Equipped creature gets +1/+1 for each color of cards in its controller\'s hand.',
            'Equipped creature gets +X/+X for each Equipment attached to it.',
        ):
            self.assertIsNone(attached_fixed_characteristics_handler(text))
        with mock.patch('quorune.compiler.continuous_templates.recipient_attachment_quantity', return_value=None):
            self.assertIsNone(attached_fixed_characteristics_handler('Equipped creature gets +1/+0 for each Equipment attached to it.'))

    def test_recipient_attachment_quantity_keeps_relative_object_and_live_query(self):
        from quorune.card_programs import compile_card_program, bind_card_program_runtime
        capabilities = load_default_capability_registry()
        for text, types_any, types_all in (
            ('Equipped creature gets +1/+0 for each Equipment attached to it.', [], ['artifact']),
            ('Equipped creature gets +1/+1 for each Aura and Equipment attached to it and has ward {2}.', ['artifact','enchantment'], []),
        ):
            with self.subTest(text=text):
                record = attached_grant_record(text, type_line='Artifact — Equipment')
                ir = compile_oracle_card(record, capability_registry=capabilities, capability_profile='commander_review')
                self.assertEqual('exact', ir.status, ir.material_residuals)
                node = next(node for node in ir.faces[0].nodes if node.kind == 'static_ability')
                self.assertEqual(text, node.text)
                quantity = node.handlers[0]['modifier']['quantity']
                self.assertEqual('attached_to_recipient', quantity['scope'])
                self.assertEqual(2, quantity['schema_version'])
                self.assertEqual(types_any, quantity['query']['types_any'])
                self.assertEqual(types_all, quantity['query']['types_all'])
                AttachedFixedCharacteristicsHandler().validate(node.handlers[0])
                program = compile_card_program(RulinglessCardDatabase(), record, capability_registry=capabilities,
                    capability_profile='commander_review', trust_level='trusted')
                self.assertTrue(bind_card_program_runtime(program, capability_registry=capabilities,
                    profile='commander_review')['strict_capability_ready'])

    @classmethod
    def setUpClass(cls):
        cls.db, _, _ = load_assets()

    @classmethod
    def tearDownClass(cls):
        cls.db.close()

    def test_compiler_lowers_fixed_attached_characteristic_families(self):
        fixtures = {
            "Enchanted creature gets +1/+1.": (1, 1, [], []),
            "Equipped creature has haste and shroud.": (
                0,
                0,
                ["Haste", "Shroud"],
                [],
            ),
            "Fortified land loses indestructible.": (
                0,
                0,
                [],
                ["Indestructible"],
            ),
        }
        for line, expected in fixtures.items():
            with self.subTest(line=line):
                value = descriptor(line)["modifier"]
                self.assertEqual(expected[0], value["power"])
                self.assertEqual(expected[1], value["toughness"])
                self.assertEqual(expected[2], value["add_abilities"])
                self.assertEqual(expected[3], value["remove_abilities"])

    def test_compiler_rejects_conditional_and_unrepresented_text(self):
        for line in (
            "Equipped creature gets +X/+X.",
            "Enchanted creature can't attack.",
            'Equipped creature has "{T}: Draw a card."',
            "As long as enchanted creature is red, it gets +1/+1.",
            (
                "Enchanted creature loses all abilities and is a green and "
                "white Citizen creature with base power and toughness 1/1 "
                "named Legitimate Businessperson and gains haste."
            ),
            (
                "Enchanted creature is a Turtle with base power and toughness "
                "0/1. It can't attack and loses all abilities."
            ),
            (
                "Equipped creature gets +1/+0 for each Equipment that was attached to it this turn."
            ),
        ):
            with self.subTest(line=line):
                self.assertIsNone(
                    attached_fixed_characteristics_handler(line)
                )
        modifier = descriptor(
            "Equipped creature gets +1/+0 for each Equipment attached to it."
        )["modifier"]
        self.assertEqual("attached_to_recipient", modifier["quantity"]["scope"])
        self.assertEqual(["equipment"], modifier["quantity"]["query"]["subtypes_all"])
        self.assertEqual(1, modifier["quantity_power"])
        self.assertEqual(0, modifier["quantity_toughness"])

    def test_compiler_lowers_closed_dynamic_compound_and_transform_forms(self):
        fixtures = {
            "Equipped creature gets +1/+0 for each Gate you control and has vigilance and menace.": (
                1,
                0,
                ["Vigilance", "Menace"],
            ),
            "Enchanted creature gets +2/+2, has first strike, and is a Knight in addition to its other types.": (
                0,
                0,
                ["First Strike"],
            ),
            "Equipped creature has base power and toughness 10/10.": (
                0,
                0,
                [],
            ),
        }
        for line, expected in fixtures.items():
            with self.subTest(line=line):
                modifier = descriptor(line)["modifier"]
                self.assertEqual(expected[0], modifier["quantity_power"])
                self.assertEqual(expected[1], modifier["quantity_toughness"])
                self.assertEqual(expected[2], modifier["add_abilities"])

        other = descriptor(
            "Enchanted creature gets +1/+1 for each other creature you control."
        )["modifier"]["quantity"]
        self.assertFalse(other["exclude_source"])
        self.assertTrue(other["exclude_attached_object"])

    def test_measured_attached_characteristic_cohort_is_capability_closed(self):
        fixture = json.loads(
            (
                Path(__file__).parent
                / "fixtures"
                / "attached-characteristic-closure-cards.json"
            ).read_text(encoding="utf-8")
        )
        self.assertEqual(69, len(fixture["cards"]))
        capabilities = load_default_capability_registry()
        for card_data in fixture["cards"]:
            name = card_data["name"]
            with self.subTest(name=name):
                ir = compile_oracle_card(
                    self.db.lookup(name),
                    capability_registry=capabilities,
                    capability_profile="commander_review",
                )
                self.assertEqual("exact", ir.status)
                self.assertTrue(
                    any(
                        descriptor.get("handler_id")
                        == "continuous.attached.fixed-characteristics.v1"
                        for face in ir.faces
                        for node in face.nodes
                        for descriptor in node.handlers
                    )
                )

    def test_compiler_lowers_granted_protection_to_a_typed_fragment(self):
        result = attached_fixed_characteristics_handler(
            "Enchanted creature has protection from red."
        )
        self.assertIsNotNone(result)
        modifier = result[1]["modifier"]
        self.assertEqual(["Protection"], modifier["add_abilities"])
        self.assertEqual([], modifier["add_rules_text"])
        self.assertEqual(
            [
                {
                    "kind": "protection",
                    "value": {
                        "schema_version": 1,
                        "quality_kind": "color",
                        "quality": "R",
                    },
                }
            ],
            modifier["add_ability_fragments"],
        )

    def test_compiler_lowers_coupled_protection_and_fixed_ward_grants(self):
        protection = attached_fixed_characteristics_handler(
            (
                "Equipped creature gets +2/+2 and has protection from red "
                "and from blue."
            )
        )
        self.assertIsNotNone(protection)
        self.assertEqual(
            ["Protection"], protection[1]["modifier"]["add_abilities"]
        )
        self.assertEqual(
            2,
            len(protection[1]["modifier"]["add_ability_fragments"]),
        )
        self.assertIn("protection.typed.debt", protection[2])

        ward = attached_fixed_characteristics_handler(
            (
                "Enchanted creature gets +3/+3 and has ward {2}. "
                "(Whenever it becomes the target of a spell or ability an "
                "opponent controls, counter it unless that player pays {2}.)"
            )
        )
        self.assertIsNotNone(ward)
        self.assertEqual(
            ["Ward {2}"], ward[1]["modifier"]["add_abilities"]
        )
        self.assertEqual(
            [
                {
                    "kind": "ward",
                    "value": {"schema_version": 1, "generic_cost": 2},
                }
            ],
            ward[1]["modifier"]["add_ability_fragments"],
        )
        self.assertIn("trigger.keyword.ward.fixed_generic", ward[2])
        self.assertIsNone(
            attached_fixed_characteristics_handler(
                "Enchanted creature gets +3/+3 and has ward—Pay 3 life."
            )
        )

    def test_compiler_lowers_granted_toxic_to_a_typed_fragment(self):
        result = attached_fixed_characteristics_handler(
            "Equipped creature has toxic 2."
        )
        self.assertIsNotNone(result)
        modifier = result[1]["modifier"]
        self.assertEqual(["Toxic 2"], modifier["add_abilities"])
        self.assertEqual(
            [
                {
                    "kind": "toxic",
                    "value": {"schema_version": 1, "value": 2},
                }
            ],
            modifier["add_ability_fragments"],
        )
        self.assertIsNone(
            attached_fixed_characteristics_handler(
                "Equipped creature loses toxic 2."
            )
        )

    def test_compiler_lowers_attached_quoted_abilities_to_typed_programs(self):
        fixtures = (
            (
                'Enchanted creature has "{T}: This creature deals 1 damage '
                'to any target."',
                "Enchantment — Aura",
                "granted_activated_ability",
                "granted_activated",
            ),
            (
                'Equipped creature gets +1/+1 and has "Whenever this '
                'creature attacks, you gain 2 life."',
                "Artifact — Equipment",
                "granted_triggered_ability",
                "granted_triggered",
            ),
            (
                'Enchanted creature has "{T}: Add {G}."',
                "Enchantment — Aura",
                "granted_mana_ability",
                "granted_activated",
            ),
            (
                'Enchanted creature has "Sacrifice this creature: You gain 2 life."',
                "Enchantment — Aura",
                "granted_activated_ability",
                "granted_activated",
            ),
            (
                'Equipped creature has "Discard a card: Draw a card."',
                "Artifact — Equipment",
                "granted_activated_ability",
                "granted_activated",
            ),
            (
                'Enchanted creature has "Pay 2 life: Draw a card."',
                "Enchantment — Aura",
                "granted_activated_ability",
                "granted_activated",
            ),
        )
        capabilities = load_default_capability_registry()
        for text, type_line, inner_kind, fragment_kind in fixtures:
            with self.subTest(text=text):
                record = attached_grant_record(text, type_line=type_line)
                ir = compile_oracle_card(
                    record,
                    capability_registry=capabilities,
                    capability_profile="commander_review",
                )
                self.assertEqual("exact", ir.status, ir.to_dict())
                TargetEffectCorpusCollector().observe(record, ir)
                outer = next(
                    node
                    for node in ir.faces[0].nodes
                    if node.template_id
                    == "continuous-attached-fixed-characteristics-"
                    "granted-ability-v1"
                )
                inner = next(
                    node for node in ir.faces[0].nodes if node.kind == inner_kind
                )
                fragment = outer.handlers[0]["modifier"][
                    "add_ability_fragments"
                ][0]
                self.assertEqual(fragment_kind, fragment["kind"])
                self.assertEqual(
                    inner.text,
                    text[text.index('"') + 1 : text.rindex('"')],
                )
                self.assertNotIn("Flying", outer.handlers[0]["modifier"]["add_abilities"])

                programs = generated_programs(
                    RulinglessCardDatabase(),
                    record,
                    trust_level="trusted",
                    capability_registry=capabilities,
                    capability_profile="commander_review",
                )
                inner_program = next(
                    program
                    for program in programs
                    if program.ability_id == fragment["value"]["ability_id"]
                )
                self.assertEqual(inner_program.key, fragment["value"]["semantic_key"])
                self.assertTrue(inner_program.provenance["granted_only"])
                self.assertEqual("battlefield", inner_program.active_zone)

    def test_compiler_keeps_unsupported_attached_grants_residual(self):
        promoted = 'Enchanted creature has "{T}: Draw a card." and "{T}: Add {G}."'
        ir = compile_oracle_card(attached_grant_record(promoted), capability_registry=load_default_capability_registry(),
            capability_profile='commander_review')
        self.assertEqual('exact', ir.status, ir.material_residuals)
        self.assertEqual(2, len([node for node in ir.faces[0].nodes if node.kind.startswith('granted_')]))
        fixtures = (
            'Enchanted creature has "Exile this creature: You gain 2 life."',
            'Enchanted creature has "Pay {E}: Draw a card."',
            'Enchanted creature has "This creature has flying."',
            'Enchanted creature has "{T}: Tap this Aura."',
            'Enchanted creature has "{T}: Draw a card." and "{T}: Draw a card with the chosen name."',
        )
        capabilities = load_default_capability_registry()
        for text in fixtures:
            with self.subTest(text=text):
                ir = compile_oracle_card(
                    attached_grant_record(text),
                    capability_registry=capabilities,
                    capability_profile="commander_review",
                )
                self.assertNotEqual("exact", ir.status)
                self.assertFalse(
                    any(
                        node.kind.startswith("granted_")
                        for node in ir.faces[0].nodes
                    )
                )

    def test_attached_granted_departure_triggers_keep_closed_and_linked_boundaries(self):
        capabilities = load_default_capability_registry()
        from quorune.card_programs import bind_card_program_runtime
        from quorune.card_programs.adapters import compile_best_available_card_program
        from quorune.semantics import SemanticRegistry
        for event_text in (
            "When this creature dies, you gain 2 life.",
            "When this creature leaves the battlefield, you gain 2 life.",
        ):
            with self.subTest(event_text=event_text):
                record = attached_grant_record(
                    f'Enchanted creature has "{event_text}"'
                )
                ir = compile_oracle_card(
                    record,
                    capability_registry=capabilities,
                    capability_profile="commander_review",
                )
                self.assertEqual("exact", ir.status)
                self.assertFalse(ir.material_residuals)
                self.assertTrue(
                    any(
                        node.kind == "granted_triggered_ability"
                        for node in ir.faces[0].nodes
                    )
                )
                program = compile_best_available_card_program(
                    self.db, record, semantic_registry=SemanticRegistry(),
                    capability_registry=capabilities, capability_profile="commander_review",
                )
                binding = bind_card_program_runtime(
                    program, capability_registry=capabilities, profile="commander_review",
                )
                self.assertTrue(binding["strict_capability_ready"], binding)
        for event_text in (
            "When this creature dies, return it to the battlefield under your control.",
            "When this creature leaves the battlefield, draw a card for each counter on it.",
        ):
            with self.subTest(unrepresented_event_text=event_text):
                ir = compile_oracle_card(
                    attached_grant_record(f'Enchanted creature has "{event_text}"'),
                    capability_registry=capabilities, capability_profile="commander_review",
                )
                self.assertNotEqual("exact", ir.status)
                self.assertTrue(ir.material_residuals)

    def test_fixed_equip_keyword_has_exact_bounded_capability(self):
        greaves = self.db.lookup("Lightning Greaves")
        ir = compile_oracle_card(
            greaves,
            capability_registry=load_default_capability_registry(),
            capability_profile="commander_review",
        )
        equip = next(
            node
            for node in ir.faces[0].nodes
            if node.text.casefold().startswith("equip ")
        )
        self.assertTrue(equip.exact)
        self.assertEqual(
            ("attachment.equip.fixed_mana",),
            equip.capability_dependencies,
        )

        variable = replace(
            greaves, oracle_text="Equip {X}", keywords=("Equip",)
        )
        unresolved = compile_oracle_card(
            variable,
            capability_registry=load_default_capability_registry(),
            capability_profile="commander_review",
        )
        self.assertEqual("partial", unresolved.status)
        self.assertIn(
            "mechanic:equip",
            next(
                residual
                for residual in unresolved.material_residuals
                if residual.text == "Equip {X}"
            ).blockers,
        )

    def test_fixed_equip_parser_exposes_only_executable_target_contract(self):
        ability = parse_activated_abilities(
            card_name="Review Equipment",
            oracle_text="Equip {2}",
            keywords=("Equip",),
        )[0]
        self.assertTrue(ability.compiled_cost)
        self.assertTrue(ability.sorcery_speed)
        self.assertEqual("builtin:equip", ability.builtin_semantic_key)
        self.assertEqual(
            {
                "zones": ("battlefield",),
                "categories": ("permanent",),
                "controller": "you",
                "creature": True,
                "count": 1,
            },
            dict(ability.target_schema),
        )

        variable = parse_activated_abilities(
            card_name="Unresolved Equipment",
            oracle_text="Equip {X}",
            keywords=("Equip",),
        )[0]
        self.assertFalse(variable.compiled_cost)


class AttachedStaticEngineTests(unittest.TestCase):
    def test_recipient_quantity_counts_reciprocal_union_once_and_follows_control_phasing_reattachment(self):
        from types import SimpleNamespace
        from quorune.dynamic_characteristics import query_characteristic_count
        quantity = descriptor('Equipped creature gets +1/+1 for each Aura and Equipment attached to it.')['modifier']['quantity']
        from quorune.characteristic_fragments import CharacteristicQuantitySpec
        quantity = CharacteristicQuantitySpec.from_dict(quantity)
        source = card('attachment-source')
        recipient = card('attachment-recipient', controller='B')
        equipment = card('attachment-equipment', controller='C')
        dual = card('attachment-dual', controller='D')
        elsewhere = card('attachment-elsewhere')
        cards = {value.object_id:value for value in (source,recipient,equipment,dual,elsewhere)}
        for value in (source,equipment,dual):
            attach_objects(cards, value, recipient, source_timestamp=2)
        types = {source.object_id:'Artifact — Equipment', equipment.object_id:'Artifact — Equipment',
            dual.object_id:'Artifact Enchantment — Aura Equipment', elsewhere.object_id:'Artifact — Equipment'}
        host = SimpleNamespace(state=SimpleNamespace(cards=cards,players={}),
            _effective_card_data=lambda value, **kwargs:{'type_line':types[value.object_id], 'colors':[]},
            _type_parts=lambda line:({'artifact','enchantment'} if line.startswith('Artifact Enchantment') else {'artifact'},
                {'aura','equipment'} if 'Aura' in line else {'equipment'}, set()))
        self.assertEqual(3, query_characteristic_count(host,source,quantity))
        recipient.attachments.append(dual.object_id)
        self.assertEqual(3, query_characteristic_count(host,source,quantity))
        source.controller='C'
        self.assertEqual(3, query_characteristic_count(host,source,quantity))
        dual.phased_out=True
        self.assertEqual(2, query_characteristic_count(host,source,quantity))
        dual.phased_out=False
        recipient.attachments.append(elsewhere.object_id)
        self.assertEqual(3, query_characteristic_count(host,source,quantity))
        attach_objects(cards,source,elsewhere,source_timestamp=3)
        self.assertEqual(1, query_characteristic_count(host,source,quantity))
        detach_object(cards,source)
        self.assertEqual(0, query_characteristic_count(host,source,quantity))

    @classmethod
    def setUpClass(cls):
        cls.db, cls.mishra, cls.zimone = load_assets()

    @classmethod
    def tearDownClass(cls):
        cls.db.close()

    def session(self, seed: int, *, players: int = 2):
        session = make_session(
            self.db,
            self.mishra,
            self.zimone,
            players=players,
            seed=seed,
            auto_pass_empty=False,
        )
        keep_all(session)
        return session

    @staticmethod
    def find(engine, seat: str, name: str):
        return next(
            card
            for card in engine.state.cards.values()
            if card.owner == seat and card.printed_name == name
        )

    def put_on_battlefield(self, engine, *cards):
        for value in cards:
            engine.move_card(
                value.object_id,
                "battlefield",
                controller=value.controller,
                log=False,
            )

    def test_static_component_applicability_batches_battlefield_scan(self):
        session = self.session(6131008)
        engine = session.engine
        for index in range(12):
            engine.create_token(
                "A",
                name=f"Component Presence Witness {index}",
                characteristics={
                    "type_line": "Token Artifact Creature — Thopter",
                    "power": "1",
                    "toughness": "1",
                    "keywords": [],
                },
                reason="static-component batching assurance",
            )

        with mock.patch(
            "quorune.characteristic_evaluation_host."
            "collect_card_program_continuous_effects",
            wraps=collect_card_program_continuous_effects,
        ) as collector:
            component_keys = engine._effective_static_component_key_map()

        self.assertEqual(1, collector.call_count)
        self.assertEqual(12, len(component_keys))
        self.assertTrue(all(not keys for keys in component_keys.values()))

    def test_current_semantic_trust_cache_tracks_registry_identity(self):
        session = self.session(6131009)
        engine = session.engine
        record = self.db.lookup("Lightning Greaves")
        register_generated_programs(
            self.db,
            engine.semantics,
            (record,),
            capability_registry=load_default_capability_registry(),
            capability_profile="commander_review",
            promote_exact_runtime_handlers=True,
        )
        program = next(
            value
            for value in engine.semantics.programs_for_oracle(
                record.oracle_id
            )
            if value.ability_id.startswith("static:")
        )
        engine._semantic_trust_cache.clear()
        engine._current_semantic_trust_cache.clear()
        engine._semantic_trust_catalog_versions.clear()
        detached = CharacteristicReadHost(CharacteristicReadHost(engine, engine.state), engine.state)

        with mock.patch(
            "quorune.engine.canonical_program_fingerprint",
            wraps=canonical_program_fingerprint,
        ) as fingerprint:
            self.assertTrue(detached.semantic_program_is_current_trusted(program))
            self.assertTrue(engine.semantic_program_is_current_trusted(program))
            self.assertEqual(1, fingerprint.call_count)

            replacement = replace(program, label=f"{program.label} updated")
            engine.semantics.put(replacement)
            self.assertTrue(
                engine.semantic_program_is_current_trusted(replacement)
            )
            self.assertEqual(2, fingerprint.call_count)

    def test_semantic_trust_reuses_each_connection_and_rechecks_external_catalog_changes(self):
        from concurrent.futures import ThreadPoolExecutor
        from contextlib import closing
        import sqlite3

        session = self.session(6131010)
        engine = session.engine
        card = self.add_card(engine, seat="A", name="Lightning Greaves", ref="trust-source", zone="battlefield")
        program = next(
            row for row in engine.semantics.programs_for_oracle(card.oracle_id) if row.ability_id.startswith("static:")
        )
        path = Path(self.enterContext(tempfile.TemporaryDirectory())) / "catalog.sqlite3"
        with closing(sqlite3.connect(path)) as writer:
            self.db.connection.backup(writer)
            with (
                CardDatabase(path) as catalog,
                ThreadPoolExecutor(max_workers=1) as workers,
                mock.patch("quorune.engine.program_source_is_current", wraps=program_source_is_current) as check,
            ):
                engine.card_db = catalog

                def trusted():
                    with catalog.pinned_reads():
                        return engine.semantic_program_is_current_trusted(program)

                for _ in range(2):
                    self.assertTrue(trusted())
                    self.assertTrue(workers.submit(trusted).result())
                self.assertEqual(2, check.call_count)

                with writer:
                    writer.execute(
                        "INSERT INTO rulings (oracle_id, published_at, source, comment) VALUES (?, ?, ?, ?)",
                        (card.oracle_id, "2000-01-01", "fixture", "Changed source evidence"),
                    )
                self.assertFalse(trusted())
                self.assertFalse(workers.submit(trusted).result())
                self.assertEqual(4, check.call_count)

    def add_card(
        self,
        engine,
        *,
        seat: str,
        name: str,
        ref: str,
        zone: str,
    ) -> CardInstance:
        record = self.db.lookup(name)
        self.assertIsNotNone(record, name)
        register_generated_programs(
            self.db,
            engine.semantics,
            (record,),
            capability_registry=load_default_capability_registry(),
            capability_profile="commander_review",
            promote_exact_runtime_handlers=True,
            promote_exact_trigger_programs=True,
            promote_exact_effect_programs=True,
            promote_exact_capability_declarations=True,
        )
        value = CardInstance(
            object_id=f"attachment-assurance:{ref}",
            ref=ref,
            oracle_id=record.oracle_id,
            printed_name=record.name,
            owner=seat,
            controller=seat,
            zone=zone,
            zone_timestamp=engine.state.timestamp_sequence + 1,
            known_to=(
                [seat]
                if zone in {"hand", "library"}
                else list(engine.seats)
            ),
            revealed_to=(
                []
                if zone in {"hand", "library"}
                else list(engine.seats)
            ),
        )
        engine.state.cards[value.object_id] = value
        engine.state.players[seat].zones[zone].append(value.object_id)
        return value

    @staticmethod
    def resolve_top(engine):
        engine.permissions.invalidate_current()
        engine.state.pending_decision = None
        engine.state.priority_player = None
        engine._prepare_stack_resolution()

    def test_generic_fixed_equip_activation_attaches_and_applies_characteristics(self):
        session = self.session(6131000)
        engine = session.engine
        greaves = self.find(engine, "A", "Lightning Greaves")
        mishra = self.find(engine, "A", "Mishra, Eminent One")
        opponent = self.find(engine, "B", "Zimone and Dina")
        self.put_on_battlefield(engine, greaves, mishra, opponent)
        engine.permissions.invalidate_current()
        engine.state.pending_decision = None
        engine.state.active_player = "A"
        engine.state.phase = "precombat_main"
        engine.state.step = "main"
        engine.state.priority_player = "A"

        with self.assertRaisesRegex(GameRuleError, "target"):
            engine._activate(
                "A",
                {
                    "source": greaves.ref,
                    "ability": "ab2",
                    "targets": [opponent.ref],
                },
            )
        self.assertIsNone(greaves.attached_to)

        engine._activate(
            "A",
            {
                "source": greaves.ref,
                "ability": "ab2",
                "targets": [mishra.ref],
            },
        )
        self.assertEqual("builtin:equip", engine.state.stack[-1].semantic_key)
        self.resolve_top(engine)
        self.assertEqual(mishra.object_id, greaves.attached_to)
        self.assertEqual(
            {"Haste", "Shroud"},
            {"Haste", "Shroud"}.intersection(
                engine._effective_card_data(mishra)["keywords"]
            ),
        )

    def test_live_generic_equipment_effect_moves_detaches_and_tracks_control(self):
        session = self.session(6131001)
        engine = session.engine
        greaves = self.find(engine, "A", "Lightning Greaves")
        mishra = self.find(engine, "A", "Mishra, Eminent One")
        engineer = self.find(engine, "A", "Goblin Engineer")
        self.put_on_battlefield(engine, greaves, mishra, engineer)

        attach_objects(
            engine.state.cards,
            greaves,
            mishra,
            source_timestamp=engine._next_zone_timestamp(),
        )
        self.assertEqual(
            {"Haste", "Shroud"},
            {"Haste", "Shroud"}.intersection(
                engine._effective_card_data(mishra)["keywords"]
            ),
        )
        bf = session.packet("spectator", full=True)["state"]["players"]["A"]["bf"]
        grants = next(row for row in bf if row["id"] == mishra.ref)["display_v1"]["changes"]
        self.assertEqual({"Haste", "Shroud"}, {row["value"] for row in grants
                         if row.get("source_ref") == greaves.ref and row["operation"] == "add_ability"})
        engine.change_control(
            mishra.object_id, "B", reason="attached target control witness"
        )
        self.assertIn(
            "Shroud", engine._effective_card_data(mishra)["keywords"]
        )
        engine.change_control(
            greaves.object_id, "B", reason="attachment control witness"
        )
        self.assertIn(
            "Shroud", engine._effective_card_data(mishra)["keywords"]
        )

        first_timestamp = greaves.zone_timestamp
        attach_objects(
            engine.state.cards,
            greaves,
            engineer,
            source_timestamp=engine._next_zone_timestamp(),
        )
        self.assertGreater(greaves.zone_timestamp, first_timestamp)
        self.assertNotIn(
            "Shroud", engine._effective_card_data(mishra)["keywords"]
        )
        self.assertIn(
            "Shroud", engine._effective_card_data(engineer)["keywords"]
        )
        detach_object(engine.state.cards, greaves)
        self.assertNotIn(
            "Shroud", engine._effective_card_data(engineer)["keywords"]
        )

    def test_shared_static_component_query_owns_removal_and_typed_grant(self):
        session = self.session(6131007)
        engine = session.engine
        greaves = self.find(engine, "A", "Lightning Greaves")
        first = self.find(engine, "A", "Mishra, Eminent One")
        second = self.find(engine, "A", "Goblin Engineer")
        self.put_on_battlefield(engine, greaves, first, second)
        attach_objects(
            engine.state.cards,
            greaves,
            first,
            source_timestamp=engine._next_zone_timestamp(),
        )
        program = next(
            value
            for value in engine.semantics.runtime_handler_programs_for_oracle(
                greaves.oracle_id,
                active_zone="battlefield",
                event="characteristics.evaluate",
            )
            if value.ability_id.startswith("static:")
        )
        self.assertIn(
            program.key,
            engine._effective_static_component_keys(greaves),
        )
        self.assertIn("Haste", engine._effective_card_data(first)["keywords"])

        removal = ContinuousEffect(
            effect_id="test:remove-static-component",
            source_id="test:removal",
            layer=Layer.ABILITY,
            sublayer="6",
            timestamp=engine._next_zone_timestamp(),
            operations=(ContinuousOperation("remove_all_abilities"),),
            origin=ContinuousEffectOrigin.RESOLUTION,
            duration=ContinuousEffectDuration.UNTIL_END_OF_TURN,
            locked_objects=(
                ContinuousObjectIdentity(
                    object_id=greaves.object_id,
                    logical_object_id=greaves.logical_object_id,
                ),
            ),
        )
        commit_continuous_effect(engine.state, removal)
        self.assertNotIn(
            program.key,
            engine._effective_static_component_keys(greaves),
        )
        self.assertNotIn(
            "Haste", engine._effective_card_data(first)["keywords"]
        )

        granted = card("granted-equipment", zone_timestamp=99)
        granted.oracle_id = second.oracle_id
        granted.annotations["object_characteristics"] = {
            "name": "Granted Equipment",
            "type_line": "Artifact — Equipment",
            "oracle_text": "",
            "display_text": "",
            "keywords": [],
            "colors": [],
            "ability_fragments": [],
        }
        granted.annotations["granted_ability_fragments"] = [
            ability_fragment_to_dict(StaticComponentSpec(program.key))
        ]
        engine.state.cards[granted.object_id] = granted
        engine.state.players["A"].zones["battlefield"].append(
            granted.object_id
        )
        attach_objects(
            engine.state.cards,
            granted,
            second,
            source_timestamp=engine._next_zone_timestamp(),
        )
        self.assertEqual(
            {"Haste", "Shroud"},
            {"Haste", "Shroud"}.intersection(
                engine._effective_card_data(second)["keywords"]
            ),
        )
        granted.annotations["granted_ability_fragments"] = [
            ability_fragment_to_dict(
                StaticComponentSpec("missing:static:component")
            )
        ]
        self.assertNotIn(
            "Haste", engine._effective_card_data(second)["keywords"]
        )

    def test_dynamic_quantities_use_source_controller_and_attached_exclusion(self):
        session = self.session(6131008)
        engine = session.engine
        target = self.find(engine, "A", "Mishra, Eminent One")
        other = self.find(engine, "A", "Goblin Engineer")
        self.put_on_battlefield(engine, target)
        base_power = engine._numeric_stat(target.object_id, "power")

        glitter = self.add_card(
            engine,
            seat="A",
            name="All That Glitters",
            ref="DYNAMIC-GLITTER",
            zone="battlefield",
        )
        attach_objects(
            engine.state.cards,
            glitter,
            target,
            source_timestamp=engine._next_zone_timestamp(),
        )
        self.assertEqual(
            base_power + 1,
            engine._numeric_stat(target.object_id, "power"),
        )
        engine.create_token(
            "A",
            name="Counted Clue",
            characteristics={
                "type_line": "Token Artifact — Clue",
                "colors": [],
                "keywords": [],
            },
        )
        self.assertEqual(
            base_power + 2,
            engine._numeric_stat(target.object_id, "power"),
        )
        engine.change_control(
            glitter.object_id,
            "B",
            reason="dynamic attached source-controller witness",
        )
        self.assertEqual(
            base_power + 1,
            engine._numeric_stat(target.object_id, "power"),
        )

        engine.move_card(glitter.object_id, "graveyard", log=False)
        bravado = self.add_card(
            engine,
            seat="A",
            name="Bravado",
            ref="DYNAMIC-VAMPIRISM",
            zone="battlefield",
        )
        attach_objects(
            engine.state.cards,
            bravado,
            target,
            source_timestamp=engine._next_zone_timestamp(),
        )
        self.assertEqual(
            base_power,
            engine._numeric_stat(target.object_id, "power"),
        )
        self.put_on_battlefield(engine, other)
        self.assertEqual(
            base_power + 1,
            engine._numeric_stat(target.object_id, "power"),
        )

    def test_animate_dead_and_bestow_modifiers_use_generic_attached_handler(self):
        session = self.session(6131002)
        engine = session.engine
        aura = self.find(engine, "B", "Animate Dead")
        nantuko = self.find(engine, "B", "Springheart Nantuko")
        target = self.find(engine, "B", "Birds of Paradise")
        self.put_on_battlefield(engine, nantuko, target)
        # Animate Dead's graveyard-card restriction is intentionally outside
        # the bounded simple-object Aura grammar.  Preserve this legacy
        # semantic-component fixture by supplying its already-selected target.
        aura.annotations["pending_aura_target"] = target.ref
        self.put_on_battlefield(engine, aura)
        nantuko.annotations["bestowed"] = True

        attach_objects(
            engine.state.cards,
            aura,
            target,
            source_timestamp=engine._next_zone_timestamp(),
        )
        attach_objects(
            engine.state.cards,
            nantuko,
            target,
            source_timestamp=engine._next_zone_timestamp(),
        )
        self.assertEqual(0, engine._numeric_stat(target.object_id, "power"))
        self.assertEqual(2, engine._numeric_stat(target.object_id, "toughness"))

        aura.phased_out = True
        self.assertEqual(1, engine._numeric_stat(target.object_id, "power"))
        target.phased_out = True
        self.assertIsNone(
            attached_object_identity(engine.state.cards, nantuko)
        )

    def test_target_departure_and_source_departure_end_effect_without_stale_identity(self):
        session = self.session(6131003)
        engine = session.engine
        greaves = self.find(engine, "A", "Lightning Greaves")
        target = self.find(engine, "A", "Goblin Engineer")
        self.put_on_battlefield(engine, greaves, target)
        attach_objects(
            engine.state.cards,
            greaves,
            target,
            source_timestamp=engine._next_zone_timestamp(),
        )
        self.assertIn(
            "Haste", engine._effective_card_data(target)["keywords"]
        )
        engine.move_card(target.object_id, "graveyard", log=False)
        engine.move_card(
            target.object_id, "battlefield", controller="A", log=False
        )
        self.assertIsNone(greaves.attached_to)
        self.assertNotIn(
            "Haste", engine._effective_card_data(target)["keywords"]
        )
        attach_objects(
            engine.state.cards,
            greaves,
            target,
            source_timestamp=engine._next_zone_timestamp(),
        )
        engine.move_card(greaves.object_id, "graveyard", log=False)
        self.assertNotIn(
            "Haste", engine._effective_card_data(target)["keywords"]
        )

    def test_multiple_sources_apply_independently_in_four_player_game(self):
        session = self.session(6131004, players=4)
        engine = session.engine
        greaves = self.find(engine, "A", "Lightning Greaves")
        skullclamp = self.find(engine, "D", "Skullclamp")
        target = self.find(engine, "B", "Zimone and Dina")
        self.put_on_battlefield(engine, greaves, skullclamp, target)
        for source in (greaves, skullclamp):
            attach_objects(
                engine.state.cards,
                source,
                target,
                source_timestamp=engine._next_zone_timestamp(),
            )
        data = engine._effective_card_data(target)
        self.assertEqual("4", data["power"])
        self.assertEqual("3", data["toughness"])
        self.assertIn("Shroud", data["keywords"])

    def test_aura_equipment_anthem_temporary_effect_and_draw_compose(self):
        session = self.session(6131006)
        engine = session.engine
        target_ref = engine.create_token(
            "A",
            name="Assurance Thopter",
            characteristics={
                "type_line": "Token Artifact Creature — Thopter",
                "colors": ["B"],
                "power": "3",
                "toughness": "3",
                "keywords": [],
            },
        )[0]
        target = engine._resolve_object(
            "A", target_ref, zones={"battlefield"}
        )
        anthem = self.find(engine, "A", "Stridehangar Automaton")
        self.put_on_battlefield(engine, anthem)
        equipment = self.add_card(
            engine,
            seat="A",
            name="Skullclamp",
            ref="ASSURANCE-EQUIPMENT",
            zone="battlefield",
        )
        aura = self.add_card(
            engine,
            seat="A",
            name="Scavenged Weaponry",
            ref="ASSURANCE-AURA",
            zone="hand",
        )
        engine.permissions.invalidate_current()
        engine.state.pending_decision = None
        engine.state.active_player = "A"
        engine.state.phase = "precombat_main"
        engine.state.step = "main"
        engine.state.priority_player = "A"
        engine.state.priority_passes = []
        engine.state.players["A"].mana_pool["C"] = 1

        engine._activate(
            "A",
            {
                "source": equipment.ref,
                "ability": "ab3",
                "targets": [target.ref],
            },
        )
        self.resolve_top(engine)
        self.assertEqual(target.object_id, equipment.attached_to)

        engine.apply_effect(
            {
                "op": "modify_stats_until_end_of_turn",
                "card": target.ref,
                "power": 1,
                "toughness": 1,
            },
            actor="A",
        )
        engine.state.players["A"].mana_pool["B"] = 3
        library_before = len(engine.state.players["A"].zones["library"])
        engine._cast(
            "A",
            {
                "card": aura.ref,
                "targets": [target.ref],
                "pay": "manual",
                "payment": {"B": 3},
            },
        )
        self.resolve_top(engine)
        self.assertEqual("battlefield", aura.zone)
        self.assertEqual(target.object_id, aura.attached_to)
        self.assertTrue(engine.state.stack)
        for _ in range(3):
            if not engine.state.stack:
                break
            self.resolve_top(engine)
        self.assertEqual(library_before - 1, len(engine.state.players["A"].zones["library"]))
        engine.apply_effect(
            {"op": "draw", "player": "A", "count": 1},
            actor="A",
        )

        characteristics = engine._effective_card_data(target)
        self.assertEqual("7", characteristics["power"])
        self.assertEqual("5", characteristics["toughness"])
        self.assertEqual(
            library_before - 2,
            len(engine.state.players["A"].zones["library"]),
        )

    def test_projection_hides_relation_identity_and_replay_is_exact(self):
        from quorune.card_programs import runtime

        session = self.session(6131005)
        engine = session.engine
        greaves = self.find(engine, "A", "Lightning Greaves")
        target = self.find(engine, "A", "Mishra, Eminent One")
        self.put_on_battlefield(engine, greaves, target)
        component = next(
            value for value in engine.semantics.runtime_handler_programs_for_oracle(
                greaves.oracle_id, active_zone="battlefield", event="characteristics.evaluate",
            ) if value.ability_id.startswith("static:")
        )
        grant = ability_fragment_to_dict(StaticComponentSpec(component.key))
        greaves.annotations["granted_ability_fragments"] = [grant]
        program = SemanticProgram(
            key="test:attached-replay",
            label="Attach replay witness",
            effects=[
                {
                    "op": "attach",
                    "equipment": greaves.ref,
                    "creature": target.ref,
                }
            ],
            trust_level="provisional",
        )
        engine.semantics.put(program)
        engine.state.stack.append(
            StackItem(
                stack_id="attached-replay",
                ref="S-attached-replay",
                kind="activated_ability",
                controller="A",
                label=program.label,
                semantic_key=program.key,
                source_object_id=greaves.object_id,
                visibility=["A", "B"],
            )
        )
        engine.state.active_player = "A"
        engine.state.phase = "precombat_main"
        engine.state.step = "main"
        engine.permissions.invalidate_current()
        engine.state.pending_decision = None
        engine.state.priority_player = None
        engine.state.priority_passes = []
        engine._grant_priority("A")
        engine._issue_priority("A")
        session.initial_checkpoint = checkpoint_envelope(engine.state)
        session.commands.clear()
        session.decisions.clear()
        for principal in ("pilot:A", "pilot:B"):
            result = session.act(principal, {"action_id": "pass"})
            self.assertTrue(result.ok, result.summary)
        self.assertEqual(target.object_id, greaves.attached_to)
        projected = session.projector._snapshot("pilot:B")
        rendered = json.dumps(projected, sort_keys=True)
        self.assertNotIn("continuous_effects", rendered)
        self.assertNotIn("granted_ability_fragments", rendered)
        self.assertNotIn(target.object_id, rendered)

        native = runtime._NATIVE_ANNOTATED_STATIC_FRAGMENTS
        observed = []

        def record_fragments(annotations):
            fragments = native(annotations)
            if fragments and grant in fragments:
                observed.append(True)
            return fragments

        with tempfile.TemporaryDirectory() as temporary:
            record_dir = Path(temporary) / "attached-static-replay"
            session.save(record_dir)
            read = (mock.patch.object(runtime, "_NATIVE_ANNOTATED_STATIC_FRAGMENTS", record_fragments)
                if native is not None else nullcontext())
            with read:
                replay = replay_record(record_dir, self.db, verify=True)
        self.assertTrue(replay["ok"], replay)
        self.assertEqual(2, replay["commands"])
        if native is not None:
            self.assertTrue(observed, "Replay must read the live annotated grant through the native reader")


class AttachedQuotedAbilityRuntimeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        database = Path(cls.temporary.name) / "attached-grants.sqlite3"
        build_fixture_database(
            [
                ROOT / "tests" / "fixtures" / "scryfall-exact-lists.json",
                ATTACHED_GRANT_FIXTURE,
            ],
            database,
        )
        cls.db = CardDatabase(database)
        cls.mishra, cls.zimone = load_fixture_decks(cls.db)
        cls.capabilities = load_default_capability_registry()

    @classmethod
    def tearDownClass(cls):
        cls.db.close()
        cls.temporary.cleanup()

    def session(self, seed: int):
        session = make_session(
            self.db,
            self.mishra,
            self.zimone,
            players=2,
            seed=seed,
            auto_pass_empty=False,
        )
        keep_all(session)
        engine = session.engine
        for name in (
            "Attached Grant Sacrifice Fixture",
            "Attached Grant Damage Fixture",
            "Attached Grant Trigger Fixture",
            "Attached Grant Mana Fixture",
            "Attached Grant Mill Equipment Fixture",
            "Attached Grant Draw Discard Equipment Fixture",
            "Attached Grant Return Aura Fixture",
        ):
            record = self.db.lookup(name)
            for program in generated_programs(
                self.db,
                record,
                trust_level="trusted",
                capability_registry=self.capabilities,
                capability_profile="commander_review",
            ):
                engine.semantics.put(program)
        engine.permissions.invalidate_current()
        engine.state.pending_decision = None
        engine.state.pending_trigger_batches.clear()
        engine.state.stack.clear()
        engine.state.active_player = "A"
        engine.state.phase = "precombat_main"
        engine.state.step = "main"
        engine.state.priority_player = "A"
        engine.state.priority_passes = []
        return session

    def add_fixture(
        self,
        engine,
        *,
        name: str,
        ref: str,
        seat: str = "A",
    ) -> CardInstance:
        record = self.db.lookup(name)
        value = CardInstance(
            object_id=f"attached-grant:{ref}",
            ref=ref,
            oracle_id=record.oracle_id,
            printed_name=record.name,
            owner=seat,
            controller=seat,
            zone="battlefield",
            zone_timestamp=engine._next_zone_timestamp(),
            known_to=list(engine.seats),
            revealed_to=list(engine.seats),
            entered_battlefield_turn_sequence=(
                engine.state.turn_sequence - 1
            ),
        )
        engine.state.cards[value.object_id] = value
        engine.state.players[seat].zones["battlefield"].append(value.object_id)
        return value

    @staticmethod
    def creature(engine, *, ref: str, seat: str = "A") -> CardInstance:
        created = engine.create_token(
            seat,
            name=f"Grant recipient {ref}",
            characteristics={
                "type_line": "Token Creature — Test",
                "power": "2",
                "toughness": "2",
                "keywords": [],
            },
        )[0]
        value = engine._resolve_object(
            seat,
            created,
            zones={"battlefield"},
        )
        value.entered_battlefield_turn_sequence = (
            engine.state.turn_sequence - 1
        )
        value.acquired_control_turn_count = -1
        return value

    @staticmethod
    def resolve_top(engine):
        engine.permissions.invalidate_current()
        engine.state.pending_decision = None
        engine.state.priority_player = None
        engine._prepare_stack_resolution()

    def equip(self, engine, equipment: CardInstance, recipient: CardInstance):
        ability = next(
            ability
            for ability in engine._activated_abilities(equipment)
            if ability.builtin_semantic_key == "builtin:equip"
        )
        engine.state.players[equipment.controller].mana_pool["C"] += 1
        engine.state.priority_player = equipment.controller
        engine._activate(
            equipment.controller,
            {
                "source": equipment.ref,
                "ability": ability.ability_id,
                "targets": [recipient.ref],
            },
        )
        self.resolve_top(engine)
        self.assertEqual(recipient.object_id, equipment.attached_to)

    @staticmethod
    def remove_all_abilities(engine, recipient: CardInstance, *, suffix: str):
        return commit_continuous_effect(
            engine.state,
            ContinuousEffect(
                effect_id=f"test:recipient-ability-removal:{suffix}",
                source_id=f"test:recipient-ability-removal-source:{suffix}",
                layer=Layer.ABILITY,
                sublayer="6",
                timestamp=engine._next_zone_timestamp(),
                operations=(ContinuousOperation("remove_all_abilities"),),
                origin=ContinuousEffectOrigin.RESOLUTION,
                duration=ContinuousEffectDuration.UNTIL_END_OF_TURN,
                locked_objects=(
                    ContinuousObjectIdentity(
                        object_id=recipient.object_id,
                        logical_object_id=recipient.logical_object_id,
                    ),
                ),
            ),
        )

    def declare_attached_grant_attacker(
        self,
        session,
        recipient: CardInstance,
        *,
        defender: str,
    ):
        engine = session.engine
        actor = recipient.controller
        engine.state.active_player = actor
        engine.state.phase_index = 5
        engine.state.phase = "combat"
        engine.state.step = "declare_attackers"
        engine.state.combat = CombatState()
        engine.state.priority_player = actor
        engine._issue_attackers()
        result = session.act(
            f"pilot:{actor}",
            {"a": "attack", "atk": {recipient.ref: defender}},
        )
        self.assertTrue(result.ok, result.summary)
        return result

    def test_attached_granted_activated_ability_is_controlled_by_recipient_controller(self):
        session = self.session(6131020)
        engine = session.engine
        aura = self.add_fixture(
            engine,
            name="Attached Grant Damage Fixture",
            ref="cross-controller-damage-aura",
            seat="A",
        )
        recipient = self.creature(
            engine,
            ref="cross-controller-damage-recipient",
            seat="B",
        )
        attach_objects(
            engine.state.cards,
            aura,
            recipient,
            source_timestamp=engine._next_zone_timestamp(),
        )
        granted = next(
            ability
            for ability in engine._activated_abilities(recipient)
            if ability.builtin_semantic_key
            == "fixture-attached-grant-damage:ability:granted:front:n2"
        )
        engine.state.priority_player = "B"
        hints = engine._priority_action_hints("B")
        self.assertTrue(
            any(
                offer["s"] == recipient.ref
                and offer["a"] == granted.ability_id
                for offer in hints["abilities"]
            ),
            hints,
        )
        life_before = engine.state.players["A"].life
        engine._activate(
            "B",
            {
                "source": recipient.ref,
                "ability": granted.ability_id,
                "targets": ["A"],
            },
        )
        self.assertEqual("B", engine.state.stack[-1].controller)
        a_stack = session.packet("pilot:A", full=True)["state"]["stack"]
        b_stack = session.packet("pilot:B", full=True)["state"]["stack"]
        self.assertEqual(a_stack, b_stack)
        self.resolve_top(engine)
        self.assertEqual(life_before - 1, engine.state.players["A"].life)

    def test_attached_granted_source_sacrifice_uses_recipient_and_lki_program(self):
        session = self.session(6131033)
        engine = session.engine
        aura = self.add_fixture(
            engine,
            name="Attached Grant Sacrifice Fixture",
            ref="source-cost-aura",
        )
        recipient = self.creature(engine, ref="source-cost-recipient")
        attach_objects(
            engine.state.cards,
            aura,
            recipient,
            source_timestamp=engine._next_zone_timestamp(),
        )
        semantic_key = (
            "fixture-attached-grant-sacrifice:ability:granted:front:n2"
        )
        granted = next(
            ability
            for ability in engine._activated_abilities(recipient)
            if ability.builtin_semantic_key == semantic_key
        )
        self.assertTrue(granted.sacrifice_source)
        engine.state.players["A"].mana_pool["C"] = 1
        life_before = engine.state.players["A"].life

        engine._activate(
            "A",
            {
                "source": recipient.ref,
                "ability": granted.ability_id,
                "pay": "manual",
                "payment": {"C": 1},
            },
        )

        self.assertEqual("outside", recipient.zone)
        self.assertEqual(semantic_key, engine.state.stack[-1].semantic_key)
        self.resolve_top(engine)
        self.assertEqual(life_before + 2, engine.state.players["A"].life)

    def test_attachment_controller_cannot_activate_ability_granted_to_opponents_creature(self):
        session = self.session(6131021)
        engine = session.engine
        aura = self.add_fixture(
            engine,
            name="Attached Grant Damage Fixture",
            ref="opponent-grant-aura",
            seat="A",
        )
        recipient = self.creature(
            engine,
            ref="opponent-grant-recipient",
            seat="B",
        )
        attach_objects(
            engine.state.cards,
            aura,
            recipient,
            source_timestamp=engine._next_zone_timestamp(),
        )
        granted = next(
            ability
            for ability in engine._activated_abilities(recipient)
            if ability.builtin_semantic_key
            == "fixture-attached-grant-damage:ability:granted:front:n2"
        )
        stack_before = list(engine.state.stack)
        with self.assertRaises(GameRuleError):
            engine._activate(
                "A",
                {
                    "source": recipient.ref,
                    "ability": granted.ability_id,
                    "targets": ["B"],
                },
            )
        self.assertFalse(recipient.tapped)
        self.assertEqual(stack_before, engine.state.stack)

    def test_attached_granted_trigger_uses_recipient_controller_at_trigger_time(self):
        session = self.session(6131022)
        engine = session.engine
        equipment = self.add_fixture(
            engine,
            name="Attached Grant Trigger Fixture",
            ref="cross-controller-trigger-equipment",
            seat="A",
        )
        recipient = self.creature(
            engine,
            ref="cross-controller-trigger-recipient",
            seat="B",
        )
        attach_objects(
            engine.state.cards,
            equipment,
            recipient,
            source_timestamp=engine._next_zone_timestamp(),
        )
        self.declare_attached_grant_attacker(
            session,
            recipient,
            defender="A",
        )
        program_key = (
            "fixture-attached-grant-trigger:trigger:front:n1:granted"
        )
        triggered = [
            item for item in engine.state.stack if item.semantic_key == program_key
        ]
        self.assertEqual(1, len(triggered))
        self.assertEqual("B", triggered[0].controller)
        self.assertEqual(recipient.object_id, triggered[0].source_object_id)
        self.assertEqual(
            session.packet("pilot:A", full=True)["state"]["stack"],
            session.packet("pilot:B", full=True)["state"]["stack"],
        )

    def test_attached_granted_trigger_controller_does_not_change_after_stack_placement(self):
        session = self.session(6131023)
        engine = session.engine
        equipment = self.add_fixture(
            engine,
            name="Attached Grant Trigger Fixture",
            ref="locked-trigger-equipment",
            seat="A",
        )
        recipient = self.creature(
            engine,
            ref="locked-trigger-recipient",
            seat="B",
        )
        attach_objects(
            engine.state.cards,
            equipment,
            recipient,
            source_timestamp=engine._next_zone_timestamp(),
        )
        life_before = {
            seat: engine.state.players[seat].life for seat in ("A", "B")
        }
        self.declare_attached_grant_attacker(
            session,
            recipient,
            defender="A",
        )
        triggered = engine.state.stack[-1]
        self.assertEqual("B", triggered.controller)
        engine.change_control(
            recipient.object_id,
            "A",
            reason="attached grant controller-lock witness",
        )
        self.assertEqual("B", triggered.controller)
        self.resolve_top(engine)
        self.assertEqual(life_before["B"] + 2, engine.state.players["B"].life)
        self.assertEqual(life_before["A"], engine.state.players["A"].life)

    def test_attached_granted_trigger_apnap_uses_recipient_controller(self):
        session = self.session(6131024)
        engine = session.engine
        recipient = self.creature(
            engine,
            ref="apnap-trigger-recipient",
            seat="A",
        )
        for index in range(2):
            equipment = self.add_fixture(
                engine,
                name="Attached Grant Trigger Fixture",
                ref=f"opponent-trigger-equipment-{index}",
                seat="B",
            )
            attach_objects(
                engine.state.cards,
                equipment,
                recipient,
                source_timestamp=engine._next_zone_timestamp(),
            )
        life_before = engine.state.players["A"].life
        self.declare_attached_grant_attacker(
            session,
            recipient,
            defender="B",
        )
        decision = engine.state.pending_decision
        self.assertEqual(("priority", ["A"]), (decision.kind, decision.actors))
        self.assertEqual(
            "priority",
            session.packet("pilot:A", full=True)["decision"]["kind"],
        )
        self.assertIsNone(session.packet("pilot:B", full=True)["decision"])
        self.assertFalse(engine.state.pending_trigger_batches)
        self.assertEqual(2, len(engine.state.stack))
        self.assertEqual(2, len({item.ref for item in engine.state.stack}))
        self.assertEqual(
            {("A", recipient.object_id)},
            {(item.controller, item.source_object_id) for item in engine.state.stack},
        )
        for _ in range(16):
            if not engine.state.stack:
                break
            pass_current(session)
        self.assertEqual(life_before + 4, engine.state.players["A"].life)

    def test_recipient_that_loses_all_abilities_cannot_activate_attached_grant(self):
        session = self.session(6131025)
        engine = session.engine
        aura = self.add_fixture(
            engine,
            name="Attached Grant Damage Fixture",
            ref="removed-activation-aura",
        )
        recipient = self.creature(engine, ref="removed-activation-recipient")
        attach_objects(
            engine.state.cards,
            aura,
            recipient,
            source_timestamp=engine._next_zone_timestamp(),
        )
        self.remove_all_abilities(
            engine,
            recipient,
            suffix="activation",
        )
        self.assertFalse(
            any(
                ability.builtin_semantic_key
                == "fixture-attached-grant-damage:ability:granted:front:n2"
                for ability in engine._activated_abilities(recipient)
            )
        )

    def test_recipient_that_loses_all_abilities_does_not_emit_attached_granted_trigger(self):
        session = self.session(6131026)
        engine = session.engine
        equipment = self.add_fixture(
            engine,
            name="Attached Grant Trigger Fixture",
            ref="removed-trigger-equipment",
        )
        recipient = self.creature(engine, ref="removed-trigger-recipient")
        attach_objects(
            engine.state.cards,
            equipment,
            recipient,
            source_timestamp=engine._next_zone_timestamp(),
        )
        self.remove_all_abilities(
            engine,
            recipient,
            suffix="trigger",
        )
        self.declare_attached_grant_attacker(
            session,
            recipient,
            defender="B",
        )
        program_key = (
            "fixture-attached-grant-trigger:trigger:front:n1:granted"
        )
        self.assertFalse(
            any(item.semantic_key == program_key for item in engine.state.stack)
        )
        self.assertFalse(
            any(
                item.semantic_key == program_key
                for batch in engine.state.pending_trigger_batches
                for item in batch.items
            )
        )

    def test_restoring_attached_grant_does_not_replay_missed_event(self):
        session = self.session(6131027)
        engine = session.engine
        equipment = self.add_fixture(
            engine,
            name="Attached Grant Trigger Fixture",
            ref="restored-trigger-equipment",
        )
        recipient = self.creature(engine, ref="restored-trigger-recipient")
        attach_objects(
            engine.state.cards,
            equipment,
            recipient,
            source_timestamp=engine._next_zone_timestamp(),
        )
        self.remove_all_abilities(
            engine,
            recipient,
            suffix="restoration",
        )
        self.declare_attached_grant_attacker(
            session,
            recipient,
            defender="B",
        )
        program_key = (
            "fixture-attached-grant-trigger:trigger:front:n1:granted"
        )
        self.assertFalse(
            any(item.semantic_key == program_key for item in engine.state.stack)
        )
        self.assertEqual(1, expire_end_of_turn_continuous_effects(engine.state))
        fragments = canonical_ability_fragments(
            engine._effective_card_data(recipient).get(
                "ability_fragments", ()
            )
        )
        self.assertTrue(
            any(
                spec.semantic_key == program_key
                for spec in granted_triggered_specs(fragments)
            )
        )
        self.assertFalse(
            any(item.semantic_key == program_key for item in engine.state.stack)
        )
        self.assertFalse(engine.state.pending_trigger_batches)

    def test_granted_activation_shares_offer_commit_lifetime_and_rollback(self):
        session = self.session(6131010)
        engine = session.engine
        aura = self.add_fixture(
            engine,
            name="Attached Grant Damage Fixture",
            ref="damage-aura",
        )
        recipient = self.creature(engine, ref="damage-recipient")
        attach_objects(
            engine.state.cards,
            aura,
            recipient,
            source_timestamp=engine._next_zone_timestamp(),
        )
        abilities = engine._activated_abilities(recipient)
        granted = next(
            ability
            for ability in abilities
            if ability.builtin_semantic_key
            == "fixture-attached-grant-damage:"
            "ability:granted:front:n2"
        )
        self.assertFalse(
            any(
                ability.builtin_semantic_key == granted.builtin_semantic_key
                for ability in engine._activated_abilities(aura)
            )
        )
        hints = engine._priority_action_hints("A")
        offers = hints["abilities"]
        self.assertTrue(
            any(
                offer["s"] == recipient.ref
                and offer["a"] == granted.ability_id
                for offer in offers
            ),
            hints,
        )

        stack_before = list(engine.state.stack)
        with self.assertRaises(GameRuleError):
            engine._activate(
                "A",
                {
                    "source": recipient.ref,
                    "ability": granted.ability_id,
                    "targets": ["missing-target"],
                },
            )
        self.assertFalse(recipient.tapped)
        self.assertEqual(stack_before, engine.state.stack)

        life_before = engine.state.players["B"].life
        engine._activate(
            "A",
            {
                "source": recipient.ref,
                "ability": granted.ability_id,
                "targets": ["B"],
            },
        )
        self.assertTrue(recipient.tapped)
        self.assertEqual(recipient.object_id, engine.state.stack[-1].source_object_id)
        self.assertEqual(granted.builtin_semantic_key, engine.state.stack[-1].semantic_key)
        self.resolve_top(engine)
        self.assertEqual(life_before - 1, engine.state.players["B"].life)

        detach_object(engine.state.cards, aura)
        self.assertFalse(
            any(
                ability.builtin_semantic_key == granted.builtin_semantic_key
                for ability in engine._activated_abilities(recipient)
            )
        )
        attach_objects(
            engine.state.cards,
            aura,
            recipient,
            source_timestamp=engine._next_zone_timestamp(),
        )
        commit_continuous_effect(
            engine.state,
            ContinuousEffect(
                effect_id="test:remove-grant-source-abilities",
                source_id="test:ability-removal",
                layer=Layer.ABILITY,
                sublayer="6",
                timestamp=engine._next_zone_timestamp(),
                operations=(ContinuousOperation("remove_all_abilities"),),
                origin=ContinuousEffectOrigin.RESOLUTION,
                duration=ContinuousEffectDuration.UNTIL_END_OF_TURN,
                locked_objects=(
                    ContinuousObjectIdentity(
                        object_id=aura.object_id,
                        logical_object_id=aura.logical_object_id,
                    ),
                ),
            ),
        )
        self.assertFalse(
            any(
                ability.builtin_semantic_key == granted.builtin_semantic_key
                for ability in engine._activated_abilities(recipient)
            )
        )

    def test_granted_mana_ability_is_recipient_bound_and_ends_on_departure(self):
        session = self.session(6131011)
        engine = session.engine
        aura = self.add_fixture(
            engine,
            name="Attached Grant Mana Fixture",
            ref="mana-aura",
        )
        recipient = self.creature(engine, ref="mana-recipient")
        attach_objects(
            engine.state.cards,
            aura,
            recipient,
            source_timestamp=engine._next_zone_timestamp(),
        )
        granted = next(
            ability
            for ability in engine._activated_abilities(recipient)
            if ability.mana_ability
            and ability.builtin_semantic_key
            == "fixture-attached-grant-mana:ability:granted:front:n2"
        )
        self.assertFalse(
            any(
                ability.builtin_semantic_key == granted.builtin_semantic_key
                for ability in engine._activated_abilities(aura)
            )
        )
        before = engine.state.players["A"].mana_pool["G"]
        engine._activate(
            "A",
            {
                "source": recipient.ref,
                "ability": granted.ability_id,
            },
        )
        self.assertTrue(recipient.tapped)
        self.assertEqual(before + 1, engine.state.players["A"].mana_pool["G"])

        engine.move_card(aura.object_id, "graveyard", log=False)
        self.assertFalse(
            any(
                ability.builtin_semantic_key == granted.builtin_semantic_key
                for ability in engine._activated_abilities(recipient)
            )
        )

    def test_granted_triggers_preserve_multiplicity_and_replay(self):
        session = self.session(6131012)
        engine = session.engine
        recipient = self.creature(engine, ref="trigger-recipient")
        for index in range(2):
            equipment = self.add_fixture(
                engine,
                name="Attached Grant Trigger Fixture",
                ref=f"trigger-equipment-{index}",
            )
            attach_objects(
                engine.state.cards,
                equipment,
                recipient,
                source_timestamp=engine._next_zone_timestamp(),
            )
        program = engine.semantics.get(
            "fixture-attached-grant-trigger:trigger:front:n1:granted"
        )
        self.assertIsNotNone(program)
        self.assertTrue(program.provenance["granted_only"])

        engine.state.phase_index = 5
        engine.state.phase = "combat"
        engine.state.step = "declare_attackers"
        engine.state.combat = CombatState()
        engine._issue_attackers()
        session.initial_checkpoint = checkpoint_envelope(engine.state)
        session.commands.clear()
        session.decisions.clear()
        life_before = engine.state.players["A"].life
        declared = session.act(
            "pilot:A",
            {"a": "attack", "atk": {recipient.ref: "B"}},
        )
        self.assertTrue(declared.ok, declared.summary)
        self.assertEqual("priority", engine.state.pending_decision.kind)
        self.assertFalse(engine.state.pending_trigger_batches)
        triggered = [
            item for item in engine.state.stack if item.semantic_key == program.key
        ]
        self.assertEqual(2, len(triggered))
        self.assertEqual(2, len({item.ref for item in triggered}))
        self.assertEqual(
            {("A", recipient.object_id)},
            {(item.controller, item.source_object_id) for item in triggered},
        )
        for _ in range(16):
            if not engine.state.stack:
                break
            pass_current(session)
        self.assertFalse(engine.state.stack)
        self.assertEqual(life_before + 4, engine.state.players["A"].life)

        with tempfile.TemporaryDirectory() as temporary:
            record_dir = Path(temporary) / "attached-grant-trigger-replay"
            session.save(record_dir)
            replay = replay_record(record_dir, self.db, verify=True)
        self.assertTrue(replay["ok"], replay)

    def test_equipped_granted_mill_uses_activation_and_zone_owners(self):
        session = self.session(6131013)
        engine = session.engine
        equipment = self.add_fixture(
            engine,
            name="Attached Grant Mill Equipment Fixture",
            ref="mill-equipment",
        )
        recipient = self.creature(engine, ref="mill-recipient")
        self.equip(engine, equipment, recipient)
        granted = next(
            ability
            for ability in engine._activated_abilities(recipient)
            if ability.builtin_semantic_key
            == "fixture-attached-grant-mill-equipment:"
            "ability:granted:front:n1"
        )
        engine.state.players["A"].mana_pool["C"] = 2
        engine.state.priority_player = "A"
        library_before = len(engine.state.players["B"].zones["library"])
        graveyard_before = len(engine.state.players["B"].zones["graveyard"])
        engine._activate(
            "A",
            {
                "source": recipient.ref,
                "ability": granted.ability_id,
                "targets": ["B"],
            },
        )
        self.resolve_top(engine)
        self.assertEqual(
            library_before - 3,
            len(engine.state.players["B"].zones["library"]),
        )
        self.assertEqual(
            graveyard_before + 3,
            len(engine.state.players["B"].zones["graveyard"]),
        )
        self.assertEqual(recipient.object_id, equipment.attached_to)

    def test_equipped_granted_discard_obeys_destination_replacement(self):
        session = self.session(6131014)
        engine = session.engine
        equipment = self.add_fixture(
            engine,
            name="Attached Grant Draw Discard Equipment Fixture",
            ref="discard-equipment",
        )
        recipient = self.creature(engine, ref="discard-recipient")
        recipient.annotations["token_characteristics"]["type_line"] = (
            "Token Creature — Pirate"
        )
        recipient.annotations["copy_overrides"]["type_line"] = (
            "Token Creature — Pirate"
        )
        self.equip(engine, equipment, recipient)
        replacement = self.add_fixture(
            engine,
            name="Dauthi Voidwalker",
            ref="discard-replacement",
            seat="B",
        )
        self.assertTrue(
            engine.semantics.programs_for_oracle(replacement.oracle_id)
        )
        chosen = engine.state.cards[
            engine.state.players["A"].zones["hand"][0]
        ]
        engine.state.phase_index = 5
        engine.state.phase = "combat"
        engine.state.step = "declare_attackers"
        engine.state.combat = CombatState()
        engine._issue_attackers()
        attacked = session.act(
            "pilot:A",
            {"a": "attack", "atk": {recipient.ref: "B"}},
        )
        self.assertTrue(attacked.ok, attacked.summary)
        self.assertTrue(
            any(
                item.semantic_key
                == "fixture-attached-grant-draw-discard-equipment:"
                "trigger:front:n1:granted"
                for item in engine.state.stack
            )
        )
        self.resolve_top(engine)
        self.assertEqual("choice.apnap", engine.state.pending_decision.kind)
        discarded = session.act(
            "pilot:A",
            {"action_id": "choose", "cards": [chosen.ref]},
        )
        self.assertTrue(discarded.ok, discarded.summary)
        while (
            engine.state.pending_decision is not None
            and engine.state.pending_decision.kind == "replacement.order"
        ):
            decision = session.packet("pilot:A", full=True)["decision"]
            selected = decision["ctx"]["options"][0]["id"]
            ordered = session.act(
                "pilot:A",
                {
                    "action_id": "choose",
                    "replacement": selected,
                    "plan": "ORDER_REPLACEMENTS",
                },
            )
            self.assertTrue(ordered.ok, ordered.summary)
        self.assertEqual("exile", chosen.zone)
        self.assertEqual(1, chosen.counters["void"])
        self.assertEqual(recipient.object_id, equipment.attached_to)

    def test_granted_target_activation_survives_granting_aura_self_return(self):
        session = self.session(6131015)
        engine = session.engine
        aura = self.add_fixture(
            engine,
            name="Attached Grant Return Aura Fixture",
            ref="return-aura",
        )
        recipient = self.creature(engine, ref="return-recipient")
        attach_objects(
            engine.state.cards,
            aura,
            recipient,
            source_timestamp=engine._next_zone_timestamp(),
        )
        granted = next(
            ability
            for ability in engine._activated_abilities(recipient)
            if ability.builtin_semantic_key
            == "fixture-attached-grant-return-aura:"
            "ability:granted:front:n2"
        )
        return_ability = next(
            ability
            for ability in engine._activated_abilities(aura)
            if ability.builtin_semantic_key
            == "fixture-attached-grant-return-aura:ability:ab3"
        )
        life_before = engine.state.players["B"].life
        engine._activate(
            "A",
            {
                "source": recipient.ref,
                "ability": granted.ability_id,
                "targets": ["B"],
            },
        )
        engine.state.players["A"].mana_pool["C"] = 1
        engine.state.players["A"].mana_pool["U"] = 1
        engine.state.priority_player = "A"
        engine._activate(
            "A",
            {
                "source": aura.ref,
                "ability": return_ability.ability_id,
            },
        )
        self.resolve_top(engine)
        self.assertEqual("hand", aura.zone)
        self.assertFalse(
            any(
                ability.builtin_semantic_key == granted.builtin_semantic_key
                for ability in engine._activated_abilities(recipient)
            )
        )
        self.resolve_top(engine)
        self.assertEqual(life_before - 1, engine.state.players["B"].life)



class BrotherhoodRegaliaTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        folder = Path(cls.temporary.name)
        fixtures = ROOT / "tests" / "fixtures"
        support = json.loads((fixtures / "source-attack-alone-cards.json").read_bytes())
        names = {"Disenchant", "Grizzly Bears", "Isamaru, Hound of Konda", "Plains", "Unsummon"}
        support["cards"] = [row for row in support["cards"] if row["name"] in names]
        assert {row["name"] for row in support["cards"]} == names
        ids = {row["oracle_id"] for row in support["cards"]}
        support["rulings"] = [row for row in support["rulings"] if row["oracle_id"] in ids]
        subset = folder / "support.json"
        subset.write_text(json.dumps(support), encoding="utf-8")
        path = folder / "regalia.sqlite3"
        build_fixture_database([
            fixtures / "bound-effect-program-cards.json",
            fixtures / "brotherhood-regalia-cards.json",
            subset,
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("Brotherhood Regalia", [
            DeckEntry(commander, 1, "commander"),
            DeckEntry("Generic Bound Plains", 30),
        ], [commander])

    def test_regalia_static_series_keeps_only_the_closed_owners(self):
        from quorune.compiler.declaration_nodes import fixed_static_declaration_grant_handler

        record = self.db.lookup("Brotherhood Regalia", fuzzy=False)
        result = compile_oracle_card(record, capability_registry=self.registry, capability_profile="commander_review")
        self.assertEqual("exact", result.status, result.material_residuals)
        static, *_ = result.faces[0].nodes
        self.assertEqual("static-attached-characteristics-bound-rules-v1", static.template_id)
        characteristic, declaration = static.handlers
        modifier = characteristic["modifier"]
        self.assertEqual([{"op": "add_types", "field": "subtypes", "values": ["Assassin"]}],
                         modifier["type_operations"])
        self.assertEqual([ability_fragment_to_dict(WardSpec(generic_cost=2))], modifier["add_ability_fragments"])
        self.assertEqual("attached_option", declaration["fragment"]["value"]["scope"])
        line = record.oracle_text.splitlines()[0]
        for unrepresented in (
            line.replace("ward {2}", "ward {X}"),
            line.replace("an Assassin", "an Unrepresentedkind"),
            line.replace("can't be blocked", "can't be blocked by chosen objects"),
            line + " It also has shroud.",
        ):
            with self.subTest(unrepresented=unrepresented):
                self.assertIsNone(fixed_static_declaration_grant_handler(unrepresented))

    def reject(self, game, seat, command):
        before = authoritative_state_hash(game.state)
        result = game.act("pilot:" + seat, command)
        self.assertFalse(result.ok, result.summary)
        self.assertEqual(before, authoritative_state_hash(game.state))

    def equip_offers(self, game, equipment):
        self.priority(game, "A")
        legal_actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        current = game.state.cards[equipment.object_id]
        prefix = f"activate:{current.ref}:"
        for ability in game.engine._activated_abilities(current):
            action_id = prefix + ability.ability_id
            for offer in legal_actions:
                if offer["id"] == action_id:
                    yield ability.cost_text, offer

    def equip(self, game, offer, card, price):
        result = game.act("pilot:A", {
            "action_id": offer["id"], "targets": [card.ref], "pay": "manual", "payment": {"C": price},
        })
        self.assertTrue(result.ok, result.summary)
        self.assertIsNone(self.resolve(game))

    def subtypes(self, game, card):
        _, subtypes, _ = game.engine._effective_type_parts(game.state.cards[card.object_id])
        return subtypes

    def scene(self, seed):
        game = self.session(seed)
        equipment = self.add(game.engine, "Brotherhood Regalia", zone="hand")
        legendary = self.add(game.engine, "Isamaru, Hound of Konda", ref="REGALIA-LEGENDARY")
        regular = self.add(game.engine, "Grizzly Bears", ref="REGALIA-REGULAR")
        blocker = self.add(game.engine, "Grizzly Bears", seat="B", ref="REGALIA-BLOCKER")
        foreign = self.add(game.engine, "Isamaru, Hound of Konda", seat="B", ref="REGALIA-FOREIGN")
        bounce = self.add(game.engine, "Unsummon", seat="B", zone="hand")
        destroy = self.add(game.engine, "Disenchant", seat="B", zone="hand")
        self.add(game.engine, "Plains", seat="B", ref="REGALIA-PLAINS-1")
        self.add(game.engine, "Plains", seat="B", ref="REGALIA-PLAINS-2")
        for card in (legendary, regular):
            card.acquired_control_turn_count = -1
        self.assert_closed(game, equipment)
        game.state.config.semantic_policy = "trusted_only"
        self.prepare(game, mana={"C": 6})
        game.state.players["B"].mana_pool.update({"C": 2, "U": 1})
        self.checkpoint(game)
        self.cast(game, "A", equipment)
        self.assertIsNone(self.resolve(game))
        return game, equipment, legendary, regular, blocker, foreign, bounce, destroy

    def ward_choice(self, game, creature, targeting_spell):
        self.cast(game, "B", targeting_spell, [creature.ref])
        spell, trigger = game.state.stack
        self.assertEqual("builtin:ward", trigger.semantic_key)
        self.assertEqual(creature.object_id, trigger.source_object_id)
        self.assertEqual(spell.ref, trigger.context["target_stack"])
        self.assertEqual(WardSpec(generic_cost=2), WardSpec.from_dict(trigger.context["ward_spec"]))
        pending = self.resolve(game)
        self.assertEqual(("semantic.choice", ["B"]), (pending.kind, list(pending.actors)))
        self.assertEqual({"GENERIC": 2}, pending.payload_by_actor["B"]["cost"])
        self.reject(game, "C", {"action_id": "choose", "pay": True, "plan": "auto"})
        return self.replay(game, load=True)

    def test_actual_regalia_equip_modes_ward_and_blocker_domain_follow_reattachment(self):
        game, equipment, legendary, regular, blocker, foreign, bounce, _ = self.scene(301_502_108)
        offers = dict(self.equip_offers(game, equipment))
        self.assertEqual({"{1}", "{3}"}, set(offers))
        self.assertEqual({legendary.ref}, set(offers["{1}"]["target_schema"]["legal_refs"]))
        self.assertEqual({legendary.ref, regular.ref}, set(offers["{3}"]["target_schema"]["legal_refs"]))
        for target in (regular, foreign):
            self.reject(game, "A", {"action_id": offers["{1}"]["id"], "targets": [target.ref], "pay": "auto"})
        self.reject(game, "A", {"action_id": offers["{3}"]["id"], "targets": [regular.ref],
                                 "pay": "manual", "payment": {"C": 1}})

        self.equip(game, offers["{1}"], legendary, 1)
        self.assertEqual(legendary.object_id, game.state.cards[equipment.object_id].attached_to)
        self.assertEqual({"dog", "assassin"}, self.subtypes(game, legendary))
        self.assertEqual({"bear"}, self.subtypes(game, regular))
        offers = dict(self.equip_offers(game, equipment))
        self.equip(game, offers["{3}"], regular, 3)
        self.assertEqual(0, game.state.players["A"].mana_pool["C"])
        self.assertEqual(regular.object_id, game.state.cards[equipment.object_id].attached_to)
        self.assertEqual({"dog"}, self.subtypes(game, legendary))
        self.assertEqual({"bear", "assassin"}, self.subtypes(game, regular))
        game = self.ward_choice(game, regular, bounce)
        response = game.act("pilot:B", {"action_id": "choose", "pay": False, "plan": "DECLINE_WARD"})
        self.assertTrue(response.ok, response.summary)
        self.assertEqual("graveyard", game.state.cards[bounce.object_id].zone)
        self.assertEqual("battlefield", game.state.cards[regular.object_id].zone)

        self.attack(game, [(legendary, "B"), (regular, "B")])
        self.until(game, lambda s: s.state.pending_decision is not None and s.state.pending_decision.kind == "combat.blockers")
        domains = game.state.pending_decision.payload_by_actor["B"]["declaration_constraints"]["domains"]
        self.assertEqual([legendary.ref], domains[blocker.ref])
        self.reject(game, "B", {"action_id": "block", "blocks": {blocker.ref: regular.ref}})
        accepted = game.act("pilot:B", {"action_id": "block", "blocks": {blocker.ref: legendary.ref}})
        self.assertTrue(accepted.ok, accepted.summary)
        self.replay(game, load=True)

    def test_actual_regalia_ward_payment_and_equipment_removal_replay(self):
        game, equipment, legendary, regular, blocker, _, bounce, destroy = self.scene(301_502_109)
        offers = dict(self.equip_offers(game, equipment))
        self.equip(game, offers["{1}"], legendary, 1)
        game = self.ward_choice(game, legendary, bounce)
        response = game.act("pilot:B", {"action_id": "choose", "pay": True, "plan": "auto"})
        self.assertTrue(response.ok, response.summary)
        self.assertEqual(0, game.state.players["B"].mana_pool["C"])
        self.assertEqual("stack", game.state.cards[bounce.object_id].zone)
        self.resolve_top(game)
        self.assertEqual("hand", game.state.cards[legendary.object_id].zone)
        self.assertIsNone(game.state.cards[equipment.object_id].attached_to)

        offers = dict(self.equip_offers(game, equipment))
        self.equip(game, offers["{3}"], regular, 3)
        self.assertEqual({"bear", "assassin"}, self.subtypes(game, regular))
        self.attack(game, [(regular, "B")])
        # The original Equipment leaves before blockers, so the live restriction is gone.
        self.cast(game, "B", destroy, [equipment.ref])
        self.resolve_top(game)
        self.assertEqual("graveyard", game.state.cards[equipment.object_id].zone)
        self.assertEqual({"bear"}, self.subtypes(game, regular))
        self.until(game, lambda s: s.state.pending_decision is not None and s.state.pending_decision.kind == "combat.blockers")
        accepted = game.act("pilot:B", {"action_id": "block", "blocks": {blocker.ref: regular.ref}})
        self.assertTrue(accepted.ok, accepted.summary)
        self.replay(game, load=True)


class EquippedControllerLifeBaseTests(InheritedNativeFixture, unittest.TestCase):
    equipment_name = "Aettir and Priwen"

    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        local = Path(cls.temporary.name)
        fixtures = ROOT / "tests/fixtures"
        base = json.loads((fixtures / "bound-effect-program-cards.json").read_bytes())
        base["cards"] = [row for row in base["cards"] if row["name"] in {"Generic Bound Commander", "Generic Bound Plains"}]
        base["rulings"] = []
        basics = local / "basics.json"
        basics.write_text(json.dumps(base), encoding="utf-8")
        database = local / "attached-controller-life.sqlite3"
        build_fixture_database([basics, fixtures / "attached-controller-life-base-cards.json"], database)
        cls.db = CardDatabase(database)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Equipped live controller life", [
            DeckEntry("Generic Bound Commander", 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], ["Generic Bound Commander"])

    @staticmethod
    def current(game, card):
        return game.state.cards[card.object_id]

    def stats(self, game, card):
        return tuple(game.engine._numeric_stat(card.object_id, stat) for stat in ("power", "toughness"))

    def equip(self, game, actor, equipment, recipient):
        self.priority(game, actor)
        source = self.current(game, equipment)
        equip, = [ability for ability in game.engine._activated_abilities(source) if ability.cost_text == "{5}"]
        action_id = f"activate:{source.ref}:{equip.ability_id}"
        actions = game.packet("pilot:" + actor, full=True)["decision"]["ctx"]["legal"]["actions"]
        offer, = [row for row in actions if row["id"] == action_id]
        before = game.state.players[actor].mana_pool["C"]
        response = {"action_id": offer["id"], "targets": [recipient.ref],
                    "pay": "manual", "payment": {"C": 5}}
        result = game.act("pilot:" + actor, response)
        self.assertTrue(result.ok, result.summary)
        self.assertEqual(before - 5, game.state.players[actor].mana_pool["C"])
        self.assertIsNone(self.resolve(game))
        self.assertEqual(recipient.object_id, self.current(game, equipment).attached_to)

    def test_compiler_and_runtime_close_only_signed_equipped_base_setting(self):
        text = "Equipped creature has base power and toughness X/X, where X is your life total."
        compiled = attached_fixed_characteristics_handler(text)
        self.assertIsNotNone(compiled)
        _, payload, _ = compiled
        handler = AttachedFixedCharacteristicsHandler()
        node = handler.validate(payload)
        self.assertTrue(node.base_stats_from_quantity)
        self.assertEqual("defining_life_total", node.quantity.scope.value)
        self.assertIsNone(node.base_power)
        self.assertEqual((0, 0), (node.quantity_power, node.quantity_toughness))
        identity = ContinuousObjectIdentity("target", "target@1")
        (effect,) = handler.lower(payload, ContinuousEffectSourceContext(
            source_object_id="source", source_ref="EQUIPMENT", source_controller="B",
            source_timestamp=4, component_id="life-setting", attached_object=identity,
            source_logical_object_id="source@1", resolved_base_stat_quantity=-2,
        ))
        self.assertEqual((Layer.POWER_TOUGHNESS, "7b", identity), (effect.layer, effect.sublayer, effect.related_object))
        self.assertEqual(("set_power_toughness", (-2, -2)),
                         (effect.operations[0].op, tuple(effect.operations[0].value)))
        for invalid in ({"base_stats_from_quantity": 1}, {"quantity_power": 1}, {"power": 1}):
            with self.subTest(invalid=invalid), self.assertRaises(SemanticNodeError):
                handler.validate({**payload, "modifier": {**payload["modifier"], **invalid}})
        for unrepresented in (
            text.replace("your life total", "its controller's life total"),
            text.replace("your life total", "twice your life total"),
            text.replace("X/X", "X/4"),
        ):
            self.assertIsNone(attached_fixed_characteristics_handler(unrepresented))

    def test_actual_printed_cost_equip_and_life_drop_make_marked_damage_lethal(self):
        game = self.session(613041480)
        equipment = self.add(game.engine, self.equipment_name, zone="hand")
        bear = self.add(game.engine, "Grizzly Bears")
        first = self.add(game.engine, "Lightning Bolt", seat="B", zone="hand", ref="aettir-mark-damage")
        second = self.add(game.engine, "Lightning Bolt", seat="B", zone="hand", ref="aettir-lower-life")
        for card in (equipment, first):
            self.assert_closed(game, card)
        game.state.players["A"].life = 4
        self.prepare(game, mana={"C": 11})
        game.state.players["B"].mana_pool["R"] = 2
        self.checkpoint(game)
        normal, = [row for row in self.action(game, "A", equipment)["cost_options"] if row["id"] == "normal"]
        self.assertEqual({"GENERIC": 6}, {key: value for key, value in normal["requirements"].items() if value})
        self.cast_for(game, "A", equipment)
        self.assertIsNone(self.resolve(game))
        self.equip(game, "A", equipment, bear)
        self.assertEqual((4, 4), self.stats(game, bear))
        self.cast_for(game, "B", first, [bear.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual(("battlefield", 3), (self.current(game, bear).zone, self.current(game, bear).marked_damage))
        game = self.replay(game, load=True)
        self.cast_for(game, "B", second, ["A"])
        self.assertIsNone(self.resolve(game))
        self.assertEqual(1, game.state.players["A"].life)
        self.assertEqual("graveyard", self.current(game, bear).zone)
        self.assertIsNone(self.current(game, equipment).attached_to)
        self.replay(game, load=True)

    def test_actual_borrowed_equipment_reads_its_controller_not_its_bearer(self):
        game = self.session(613041481)
        equipment = self.add(game.engine, self.equipment_name)
        bearer = self.add(game.engine, "Grizzly Bears")
        other = self.add(game.engine, "Grizzly Bears", seat="B", ref="aettir-borrower-bear")
        theft = self.add(game.engine, "Steal Artifact", seat="B", zone="hand")
        gain = self.add(game.engine, "Revitalize", seat="B", zone="hand")
        anthem = self.add(game.engine, "Glorious Anthem")
        bearer.counters["+1/+1"] = 1
        attach_objects(game.state.cards, equipment, bearer, source_timestamp=equipment.zone_timestamp, players=game.state.players)
        for card in (equipment, theft, gain, anthem):
            self.assert_closed(game, card)
        game.state.players["A"].life = 10
        game.state.players["B"].life = 17
        self.prepare(game, actor="B", active="B", mana={"C": 8, "U": 2, "W": 1})
        self.checkpoint(game)
        self.assertEqual((12, 12), self.stats(game, bearer))
        self.cast_for(game, "B", theft, [equipment.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual(("B", "A", bearer.object_id),
                         (self.current(game, equipment).controller, self.current(game, bearer).controller,
                          self.current(game, equipment).attached_to))
        self.assertEqual((19, 19), self.stats(game, bearer))
        self.cast_for(game, "B", gain)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(20, game.state.players["B"].life)
        self.assertEqual((22, 22), self.stats(game, bearer))
        game = self.replay(game, load=True)
        self.equip(game, "B", equipment, other)
        self.assertEqual((4, 4), self.stats(game, bearer))
        self.assertEqual((20, 20), self.stats(game, other))
        self.replay(game, load=True)

    def test_actual_reattachment_timestamp_and_new_bearer_incarnation(self):
        game = self.session(613041482)
        equipment = self.add(game.engine, self.equipment_name)
        first = self.add(game.engine, "Grizzly Bears", ref="aettir-first-bearer")
        second = self.add(game.engine, "Grizzly Bears", ref="aettir-second-bearer")
        frog = self.add(game.engine, "Turn to Frog", seat="B", zone="hand")
        blink = self.add(game.engine, "Flicker of Fate", seat="B", zone="hand")
        anthem = self.add(game.engine, "Glorious Anthem")
        first.counters["+1/+1"] = 1
        for card in (equipment, frog, blink, anthem):
            self.assert_closed(game, card)
        game.state.players["A"].life = 10
        self.prepare(game, mana={"C": 15})
        game.state.players["B"].mana_pool.update({"C": 2, "U": 1, "W": 1})
        self.checkpoint(game)
        self.equip(game, "A", equipment, first)
        timestamp = self.current(game, equipment).zone_timestamp
        self.assertEqual((12, 12), self.stats(game, first))
        self.cast_for(game, "B", frog, [first.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual((3, 3), self.stats(game, first))
        self.equip(game, "A", equipment, second)
        self.assertEqual((11, 11), self.stats(game, second))
        self.equip(game, "A", equipment, first)
        self.assertGreater(self.current(game, equipment).zone_timestamp, timestamp)
        self.assertEqual((12, 12), self.stats(game, first))
        identity = self.current(game, first).logical_object_id
        game = self.replay(game, load=True)
        self.cast_for(game, "B", blink, [first.ref])
        self.assertIsNone(self.resolve(game))
        self.assertNotEqual(identity, self.current(game, first).logical_object_id)
        self.assertEqual((3, 3), self.stats(game, first))
        self.assertIsNone(self.current(game, equipment).attached_to)
        self.replay(game, load=True)

    def test_actual_copied_equipment_uses_its_own_controller_and_attachment(self):
        game = self.session(613041483)
        equipment = self.add(game.engine, self.equipment_name)
        a = self.add(game.engine, "Grizzly Bears", ref="aettir-original-subject")
        b = self.add(game.engine, "Grizzly Bears", seat="B", ref="aettir-copy-subject")
        copy_spell = self.add(game.engine, "Sculpting Steel", seat="B", zone="hand")
        attach_objects(game.state.cards, equipment, a, source_timestamp=equipment.zone_timestamp, players=game.state.players)
        for card in (equipment, copy_spell):
            self.assert_closed(game, card)
        game.state.players["A"].life = 8
        game.state.players["B"].life = 13
        self.prepare(game, actor="B", active="B", mana={"C": 8})
        self.checkpoint(game)
        self.cast_for(game, "B", copy_spell)
        pending = self.resolve(game)
        self.assertEqual(("replacement.order", ["B"]), (pending.kind, pending.actors))
        for seat in "ACD":
            self.assertIsNone(game.packet("pilot:" + seat, full=True)["decision"])
        options = game.packet("pilot:B", full=True)["decision"]["ctx"]["options"]
        copied, = [item["id"] for item in options if equipment.ref in item["id"] and not item["id"].startswith("decline:")]
        game = self.replay(game, load=True)
        result = game.act("pilot:B", {"action_id": "choose", "replacement": copied})
        self.assertTrue(result.ok, result.summary)
        self.assertIsNone(self.resolve(game))
        self.equip(game, "B", copy_spell, b)
        self.assertEqual((8, 8), self.stats(game, a))
        self.assertEqual((13, 13), self.stats(game, b))
        self.replay(game, load=True)

    def test_actual_negative_life_sets_negative_base_before_other_modifiers(self):
        game = self.session(107011484)
        equipment = self.add(game.engine, self.equipment_name)
        bear = self.add(game.engine, "Grizzly Bears")
        angel = self.add(game.engine, "Platinum Angel")
        for card in (equipment, angel):
            self.assert_closed(game, card)
        game.state.players["A"].life = -2
        bear.counters["+1/+1"] = 3
        self.prepare(game, mana={"C": 5})
        self.checkpoint(game)
        self.equip(game, "A", equipment, bear)
        self.assertEqual((1, 1), self.stats(game, bear))
        self.assertTrue(game.state.players["A"].in_game)
        self.replay(game, load=True)


if __name__ == "__main__":
    unittest.main()


class WitnessProtectionNativeTests(InheritedNativeFixture, unittest.TestCase):
    NAME = "Witness Protection"
    ALIAS = "Legitimate Businessperson"

    @classmethod
    def setUpClass(cls):
        from os import environ

        from common import ROOT
        from quorune.carddb import CardDatabase
        from quorune.deck import DeckDefinition, DeckEntry
        from scripts.build_test_database import build_fixture_database

        cls.temporary = tempfile.TemporaryDirectory()
        fixtures = ROOT / "tests/fixtures"
        chosen = Path(environ.get("QUORUNE_WITNESS_PROTECTION_FIXTURE", fixtures / "witness-protection-cards.json"))
        path = Path(cls.temporary.name) / "named-transformation.sqlite3"
        build_fixture_database([fixtures / "bound-effect-program-cards.json", chosen], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Named creature transformation", [
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], ["Isamaru, Hound of Konda"])

    def world(self, seed):
        game = self.session(seed)
        game.state.config.semantic_policy = "trusted_only"
        source = self.add(game.engine, self.NAME, zone="hand")
        private = self.add(game.engine, "Memnite", seat="D", zone="hand", ref="witness-fourth-seat-private")
        self.assertEqual("a5f5e71e-83a7-468d-829a-6392b764c76e", source.oracle_id)
        self.assert_closed(game, source)
        return game, source, private

    def prepare_main(self, game):
        self.prepare(game, mana={"C": 15, "U": 5, "W": 5, "G": 3, "R": 2})
        self.checkpoint(game)

    def current(self, game, card):
        return game.state.cards[card.object_id]

    def values(self, game, card):
        return game.engine._effective_card_data(self.current(game, card))

    def stats(self, game, card):
        return tuple(game.engine._numeric_stat(card.object_id, field) for field in ("power", "toughness"))

    def act_ok(self, game, seat, action):
        result = game.act("pilot:" + seat, action)
        self.assertTrue(result.ok, result.summary)

    def reject(self, game, seat, command):
        from quorune.projection import StateProjector
        from quorune.record import authoritative_state_hash

        before = authoritative_state_hash(game.state)
        views = {actor: StateProjector(self.db, game.state)._snapshot("pilot:" + actor) for actor in "ABCD"}
        rejected = game.act("pilot:" + seat, command)
        self.assertFalse(rejected.ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        for actor, view in views.items():
            self.assertEqual(view, StateProjector(self.db, game.state)._snapshot("pilot:" + actor))

    def cast_resolve(self, game, seat, spell, targets=()):
        self.cast_for(game, seat, spell, targets)
        self.resolve_top(game)

    def assert_transformed(self, game, card, *, stats=(1, 1)):
        current = self.current(game, card)
        data = self.values(game, card)
        types, subtypes, _ = game.engine._effective_type_parts(current)
        self.assertEqual(self.ALIAS, data["name"])
        self.assertEqual(({"creature"}, {"citizen"}), (types, subtypes))
        self.assertEqual({"G", "W"}, set(data["colors"]))
        self.assertFalse(game.engine._combat_keywords(current))
        self.assertFalse(game.engine._activated_abilities(current))
        self.assertEqual(stats, self.stats(game, card))

    def assert_observer_views(self, game, private, *, renamed=True):
        for seat in "ABC":
            view = json.dumps(game.packet("pilot:" + seat, full=True))
            self.assertNotIn(private.ref, view)
            if renamed:
                self.assertIn(self.ALIAS, view)
        self.assertIn(private.ref, json.dumps(game.packet("pilot:D", full=True)))

    def finish_turn_keeping(self, game, *reserved):
        player = game.state.active_player
        turn = game.state.turn_sequence
        self.until(game, lambda s: s.state.turn_sequence > turn or
                   (s.state.pending_decision is not None and s.state.pending_decision.kind == "cleanup.discard"))
        if game.state.turn_sequence == turn:
            ctx = game.packet("pilot:" + player, full=True)["decision"]["ctx"]
            exclude = {card.ref for card in reserved}
            chosen = [entry["id"] for entry in ctx["hand"] if entry["id"] not in exclude][:ctx["count"]]
            self.act_ok(game, player, {"action_id": "discard", "cards": chosen})
        self.until(game, lambda s: s.state.turn_sequence > turn)

    def test_actual_witness_type_color_loss_stats_timestamps_and_removal(self):
        game, aura, private = self.world(61308001)
        target = self.add(game.engine, "Rabbit Battery", seat="B")
        equipment = self.add(game.engine, "Bonesplitter", seat="B")
        attach_objects(game.state.cards, equipment, target,
                       source_timestamp=game.engine._next_zone_timestamp(), players=game.state.players)
        growth = self.add(game.engine, "Giant Growth", zone="hand")
        counter = self.add(game.engine, "Battlegrowth", zone="hand")
        prior = self.add(game.engine, "Humble", zone="hand", ref="witness-prior-base-set")
        later = self.add(game.engine, "Humble", zone="hand", ref="witness-later-base-set")
        switch = self.add(game.engine, "Twisted Image", zone="hand")
        destroy = self.add(game.engine, "Disenchant", seat="C", zone="hand")
        self.add(game.engine, "Plains", seat="C")
        self.add(game.engine, "Wastes", seat="C")
        self.prepare_main(game)
        original_types, original_subtypes, _ = game.engine._effective_type_parts(self.current(game, target))
        self.assertEqual(({"artifact", "creature"}, {"rabbit", "equipment"}), (original_types, original_subtypes))
        self.assertTrue(game.engine._activated_abilities(self.current(game, target)))
        self.cast_resolve(game, "A", counter, [target.ref])
        self.cast_resolve(game, "A", growth, [target.ref])
        self.cast_resolve(game, "A", prior, [target.ref])
        self.assertEqual((6, 5), self.stats(game, target))
        self.cast_resolve(game, "A", aura, [target.ref])
        self.assert_transformed(game, target, stats=(7, 5))
        bf = game.packet("spectator", full=True)["state"]["players"]["B"]["bf"]
        inspection = next(row for row in bf if row["id"] == target.ref)["display_v1"]
        self.assertEqual("", inspection["text"])
        self.assertTrue(any(row.get("source_ref") == aura.ref and row["operation"] == "remove_all_abilities"
                            for row in inspection["changes"]))
        self.assertTrue(any(row.get("source_ref") == equipment.ref for row in inspection["stats"]["reasons"]))
        self.assert_observer_views(game, private)
        game = self.replay(game, load=True)

        self.cast_resolve(game, "A", switch, [target.ref])
        self.assert_transformed(game, target, stats=(5, 7))
        self.cast_resolve(game, "A", later, [target.ref])
        self.assert_transformed(game, target, stats=(5, 6))
        self.cast_resolve(game, "C", destroy, [aura.ref])
        self.assertEqual("graveyard", self.current(game, aura).zone)
        self.assertEqual("Rabbit Battery", self.values(game, target)["name"])
        self.assertEqual((5, 6), self.stats(game, target))
        self.finish_turn_keeping(game)
        self.assertEqual((4, 2), self.stats(game, target))
        self.assertEqual(1, self.current(game, target).counters["+1/+1"])
        restored_types, restored_subtypes, _ = game.engine._effective_type_parts(self.current(game, target))
        self.assertEqual((original_types, original_subtypes), (restored_types, restored_subtypes))
        self.assertIn("haste", game.engine._combat_keywords(self.current(game, target)))
        self.assertTrue(game.engine._activated_abilities(self.current(game, target)))
        self.assert_observer_views(game, private, renamed=False)
        self.replay(game, load=True)

    def test_actual_witness_keeps_animated_attachment_and_moves_to_new_creature(self):
        game, aura, private = self.world(61308002)
        village = self.add(game.engine, "Treetop Village", seat="B")
        later = self.add(game.engine, "Grizzly Bears", seat="C")
        no_creature = self.add(game.engine, "Sol Ring", seat="C")
        self.add(game.engine, "Forest", seat="B")
        self.add(game.engine, "Wastes", seat="B", ref="witness-animation-mana")
        self.add(game.engine, "Plains")
        self.add(game.engine, "Wastes", ref="witness-flicker-mana")
        revoker = self.add(game.engine, "Phyrexian Revoker", zone="hand")
        flicker = self.add(game.engine, "Flicker of Fate", zone="hand")
        self.prepare_main(game)

        self.priority(game, "B")
        actions = game.packet("pilot:B", full=True)["decision"]["ctx"]["legal"]["actions"]
        animate, = [row for row in actions if row["id"].startswith("activate:" + village.ref + ":")
                    and row.get("cost_summary", {}).get("m")]
        self.act_ok(game, "B", {"action_id": animate["id"], "pay": "auto"})
        self.resolve_top(game)
        self.assertEqual((3, 3), self.stats(game, village))
        self.assertIn("trample", game.engine._combat_keywords(self.current(game, village)))
        self.cast_resolve(game, "A", aura, [village.ref])
        self.assert_transformed(game, village)
        old_aura = self.current(game, aura).logical_object_id
        old_timestamp = self.current(game, aura).zone_timestamp

        self.cast_for(game, "A", revoker)
        name_decision = self.resolve(game)
        self.assertEqual(("replacement.order", ["A"]), (name_decision.kind, name_decision.actors))
        choices = game.packet("pilot:A", full=True)["decision"]["ctx"]["card_name_choices"]
        replacement_id, = choices
        self.assertEqual({"nonland": True}, choices[replacement_id])
        name_command = {"action_id": "choose", "replacement": replacement_id, "card_name": self.ALIAS}
        self.reject(game, "D", name_command)
        self.reject(game, "A", name_command)
        self.reject(game, "A", {**name_command, "card_name": "Treetop Village"})
        self.act_ok(game, "A", {**name_command, "card_name": "Grizzly Bears"})
        self.assertEqual("Grizzly Bears", self.current(game, revoker).annotations["chosen_name"])

        self.finish_turn_keeping(game, flicker)
        self.assert_transformed(game, village)
        self.cast_for(game, "A", flicker, [aura.ref])
        decision = self.resolve(game)
        self.assertEqual(("aura.entry", ["A"]), (decision.kind, decision.actors))
        self.assertEqual("Treetop Village", self.values(game, village)["name"])
        self.assertEqual({"land"}, game.engine._effective_type_parts(self.current(game, village))[0])
        self.reject(game, "C", {"action_id": "choose", "aura_target": later.ref})
        self.reject(game, "A", {"action_id": "choose", "aura_target": no_creature.ref})
        game = self.replay(game, load=True)
        self.act_ok(game, "A", {"action_id": "choose", "aura_target": later.ref})
        self.assertIsNone(self.resolve(game))
        returned = self.current(game, aura)
        self.assertEqual(("battlefield", later.object_id), (returned.zone, returned.attached_to))
        self.assertNotEqual(old_aura, returned.logical_object_id)
        self.assertGreater(returned.zone_timestamp, old_timestamp)
        self.assert_transformed(game, later)
        self.assert_observer_views(game, private)
        self.replay(game, load=True)

    def test_actual_witness_rejects_hexproof_and_announced_target_incarnation_loss(self):
        game, aura, private = self.world(61308003)
        bogle = self.add(game.engine, "Slippery Bogle", seat="B")
        target = self.add(game.engine, "Grizzly Bears", seat="B")
        cloudshift = self.add(game.engine, "Cloudshift", seat="B", zone="hand")
        self.add(game.engine, "Plains", seat="B")
        self.prepare_main(game)
        old = self.current(game, target).logical_object_id
        self.priority(game, "A")
        offer = self.action(game, "A", aura)
        self.assertIn(target.ref, offer["target_schema"]["legal_refs"])
        self.assertNotIn(bogle.ref, offer["target_schema"]["legal_refs"])
        self.reject(game, "A", {"action_id": offer["id"], "targets": [bogle.ref], "pay": "auto"})
        self.cast_for(game, "A", aura, [target.ref])
        self.cast_resolve(game, "B", cloudshift, [target.ref])
        self.assertNotEqual(old, self.current(game, target).logical_object_id)
        self.resolve_top(game)
        self.assertEqual("graveyard", self.current(game, aura).zone)
        self.assertEqual(("Grizzly Bears", (2, 2)), (self.values(game, target)["name"], self.stats(game, target)))
        self.assertIn("hexproof", game.engine._combat_keywords(self.current(game, bogle)))
        self.assert_observer_views(game, private, renamed=False)
        self.replay(game, load=True)

    def test_named_aura_requires_closed_literal_scope_and_explicit_layer_authority(self):
        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.oracle_ir import compile_oracle_card
        from quorune.semantic_runtime.attached_continuous import ATTACHED_NAME_SETTING_CAPABILITY

        record = self.db.lookup(self.NAME)
        def compiled(card):
            return compile_oracle_card(card, capability_registry=self.registry, capability_profile="commander_review")
        original = compiled(record)
        self.assertEqual("exact", original.status, original.material_residuals)
        for old, wrong in (("Enchant creature", "Enchant permanent"),
                           ("named Legitimate Businessperson", "named that card"),
                           ("named Legitimate Businessperson", "named Legitimate Businessperson and gains haste")):
            with self.subTest(phrase=wrong):
                changed = replace(record, oracle_text=record.oracle_text.replace(old, wrong))
                self.assertNotEqual("exact", compiled(changed).status)
        with mock.patch("quorune.compiler.continuous_templates._attached_transformation_modifier", return_value=None):
            self.assertNotEqual("exact", compiled(record).status)

        game, source, _ = self.world(61308006)
        program, = [row for row in game.engine.semantics.programs_for_oracle(source.oracle_id)
                    if ATTACHED_NAME_SETTING_CAPABILITY in row.capability_dependencies]
        deps = tuple(cap for cap in program.capability_dependencies if cap != ATTACHED_NAME_SETTING_CAPABILITY)
        forged = replace(program, capability_dependencies=deps,
                         capability_closure=self.registry.closure(deps, profile="commander_review").to_dict())
        verdict = bind_semantic_program_runtime(forged, capability_registry=self.registry, profile="commander_review")
        self.assertFalse(verdict["strict"])
        self.assertIn("capability:undeclared_runtime_dependency:" + ATTACHED_NAME_SETTING_CAPABILITY, verdict["blockers"])

        literal = program.handlers[0]["modifier"]["set_name"]
        renamed = ContinuousEffect(
            "fixture:name", "aura", Layer.TEXT, "3", 2,
            (ContinuousOperation("set_name", literal),),
        )
        sticker = ContinuousEffect(
            "fixture:sticker", "sticker", Layer.TEXT, "3", 1,
            (ContinuousOperation("insert_name_sticker", {"text": "Hot Dog", "position": 0}),),
        )
        old = evaluate_continuous_effects(CharacteristicState("Rabbit Battery"), (renamed, sticker))
        new = evaluate_continuous_effects(CharacteristicState("Rabbit Battery"), (renamed, replace(sticker, timestamp=3)))
        self.assertEqual(literal, old.characteristics["name"])
        self.assertEqual("Hot Dog " + literal, new.characteristics["name"])
