"""CR 702.16a and 702.5c native producer, binding and live Aura regressions."""

from types import SimpleNamespace
import unittest

import test_typed_ability_fragments as typed
from quorune.ability_fragments import (
    ProtectionQualityKind, ProtectionSpec, ability_fragment_from_dict,
    ability_fragment_to_dict, parse_protection_line,
)
from quorune.aura.compiler import keyword_target_schema
from quorune.aura.grammar import enchant_spec_from_oracle
from quorune.compiled_ability_fragments import compiled_enchant_spec
from quorune.compiler.ability_keyword_fragments import lower_ability_keyword_fragments
from quorune.damage_source import DamageSourceSnapshot
from quorune.enchant_spec import (
    AuraControllerRelation, AuraEnchantSubject, SimpleEnchantSpec, TypedEnchantSpec,
    enchant_spec_from_dict, enchant_spec_to_dict, intersect_enchant_specs,
)
from quorune.protection import (
    ProtectionSource, ProtectionVerdict as Verdict, protection_verdict,
    protection_verdict_for_damage, protection_verdict_for_ref,
)
from quorune.replacement.immutable import FrozenMap
from quorune.rules.static_prevention_trigger import (
    HANDLER, other_damage_target_schema, targeted_prevention_source_binding,
)
from quorune.semantic_runtime.components import validate_runtime_handler_descriptors
from quorune.target_source import TARGETING_SOURCE_CONTEXT, TargetingSourceBinding


def protected(spec):
    return {"ability_fragments": [ability_fragment_to_dict(spec)]}


class PrintedProtectionTests(unittest.TestCase):
    def test_only_explicit_names_bind_and_round_trip(self):
        for text, name in (
            ("Protection from sources named Goblin", "Goblin"),
            ('Protection from sources named "Snow, and from Red".', "Snow, and from Red"),
        ):
            spec, = parse_protection_line(text)
            self.assertEqual(ProtectionSpec(ProtectionQualityKind.NAME, name, schema_version=6), spec)
            self.assertEqual(spec, ability_fragment_from_dict(ability_fragment_to_dict(spec)))
            for actual, expected in ((name.swapcase(), Verdict.BLOCKED), ("Other", Verdict.ALLOWED),
                                     ("", Verdict.ALLOWED), (None, Verdict.UNRESOLVED)):
                source = ProtectionSource(name=actual, subtypes=frozenset({"goblin"}))
                self.assertIs(expected, protection_verdict(protected(spec), source))
        lowered = lower_ability_keyword_fragments("Protection from sources named Goblin", ("protection",))
        self.assertIsNone(lowered.residual_kind)
        handler, = lowered.handlers
        validate_runtime_handler_descriptors(lowered.handlers)
        self.assertEqual(parse_protection_line("Protection from sources named Goblin")[0],
                         ability_fragment_from_dict(handler["fragment"]))
        subtype, = parse_protection_line("Protection from Goblins")
        self.assertIsNot(ProtectionQualityKind.NAME, subtype.quality_kind)
        for tail in ('""', '"Unfinished', '" Goblin"', 'Goblin and red', 'Goblin; draw a card',
                     '"Goblin" and from red', '"Goblin\nChief"'):
            self.assertIsNone(parse_protection_line("Protection from sources named " + tail))

    def test_prevention_trigger_retains_exact_snapshot_name(self):
        spec, = parse_protection_line("Protection from sources named Goblin")
        for name, expected in (("Goblin", Verdict.BLOCKED), ("", Verdict.ALLOWED),
                               (None, Verdict.UNRESOLVED)):
            snapshot = DamageSourceSnapshot("ref", "obj", "first", "B", "A",
                                            zone="battlefield", types=("Creature",), name=name)
            ability = SimpleNamespace(source=snapshot, target_schema=FrozenMap(other_damage_target_schema()))
            occurrence = SimpleNamespace(ability=ability, effect_id=HANDLER + ":obj")
            wire = targeted_prevention_source_binding(occurrence)[TARGETING_SOURCE_CONTEXT]
            self.assertEqual(name is not None, "name" in wire)
            binding = TargetingSourceBinding.from_dict(wire)
            self.assertEqual(wire, binding.to_dict())
            source = binding.facts().protection_source
            self.assertIs(expected, protection_verdict(protected(spec), source))
            self.assertIs(expected, protection_verdict_for_damage(protected(spec), snapshot))

    def test_unbound_actor_does_not_replace_borrowed_source_controller(self):
        source = SimpleNamespace(ref="s", controller="B", owner="C", zone="battlefield")
        host = SimpleNamespace(state=SimpleNamespace(cards={"id": source}, stack=[]),
                               _effective_card_data=lambda card: {"type_line": "Creature"})
        for zone, blocked in (("battlefield", "AB"), ("graveyard", "AC")):
            source.zone = zone
            for seat in "ABC":
                grant = ProtectionSpec(ProtectionQualityKind.PLAYER, seat, schema_version=4)
                result = protection_verdict_for_ref(host, protected(grant), "s", source_player="A")
                self.assertIs(Verdict.BLOCKED if seat in blocked else Verdict.ALLOWED, result)


class EnchantIntersectionTests(unittest.TestCase):
    def test_compiler_and_custom_fragments_share_an_order_independent_group(self):
        expected = TypedEnchantSpec(AuraEnchantSubject.PERMANENT, types_all=("artifact", "creature"))
        host = SimpleNamespace(card_record=lambda card: None)
        for kinds in (("artifact", "creature"), ("creature", "artifact")):
            text = "\n".join("Enchant " + kind for kind in kinds)
            self.assertEqual(expected.target_schema(), keyword_target_schema(text, ["enchant"] * 2))
            self.assertEqual(expected, enchant_spec_from_oracle(text))
            for mechanics in (("enchant",), ("enchant", "enchant")):
                lowered = lower_ability_keyword_fragments(text, mechanics)
                self.assertIsNone(lowered.residual_kind)
                handler, = lowered.handlers
                validate_runtime_handler_descriptors(lowered.handlers)
                self.assertEqual("ability.static.enchant.typed.v2", handler["handler_id"])
                self.assertEqual(expected, ability_fragment_from_dict(handler["fragment"]))
            fragments = [ability_fragment_to_dict(SimpleEnchantSpec(kind)) for kind in kinds]
            card = SimpleNamespace(zone="stack", annotations={
                "object_characteristics": {"ability_fragments": fragments},
            })
            merged = compiled_enchant_spec(host, card)
            self.assertEqual(expected, merged)
            self.assertEqual(merged, enchant_spec_from_dict(enchant_spec_to_dict(merged)))
            self.assertEqual(2, len(fragments))

    def test_mixed_domains_and_inexpressible_disjunctions_remain_closed(self):
        creature = SimpleEnchantSpec("creature")
        opponent = AuraControllerRelation.OPPONENT
        player = TypedEnchantSpec(AuraEnchantSubject.PLAYER)
        opponent_player = TypedEnchantSpec(AuraEnchantSubject.PLAYER, player_relation=opponent)
        self.assertEqual(opponent_player, intersect_enchant_specs((player, opponent_player)))
        self.assertIs(creature, intersect_enchant_specs((creature, creature)))
        for pair in (
            (creature, player),
            (SimpleEnchantSpec("land"), SimpleEnchantSpec("nonland permanent")),
            (SimpleEnchantSpec("artifact", opponent), SimpleEnchantSpec("creature", AuraControllerRelation.YOU)),
            (SimpleEnchantSpec("artifact or creature"),
             TypedEnchantSpec(AuraEnchantSubject.PERMANENT, types_any=("land", "artifact"))),
        ):
            self.assertIsNone(intersect_enchant_specs(pair))
            self.assertIsNone(intersect_enchant_specs(pair[::-1]))
        for text in ("Enchant creature\nDraw a card.", "Enchant creature\nEnchant player"):
            self.assertIsNone(keyword_target_schema(text, ["enchant"]))
            lowered = lower_ability_keyword_fragments(text, ("enchant",))
            self.assertEqual("unsupported_enchant_restriction", lowered.residual_kind)


class AuraEntryTests(unittest.TestCase):
    setUpClass = classmethod(typed.TypedProtectionEngineTests.setUpClass.__func__)
    tearDownClass = classmethod(typed.TypedProtectionEngineTests.tearDownClass.__func__)
    session = typed.TypedProtectionEngineTests.session
    creature = staticmethod(typed.TypedProtectionEngineTests.creature)

    def test_entry_requires_both_types_and_attachment_rechecks_after_loss(self):
        engine = self.session(2553601).engine
        plain = self.creature(engine, "A", "Plain")
        both = self.creature(engine, "B", "Both", type_line="Token Artifact Creature — Test")
        aura = {
            "type_line": "Token Enchantment — Aura", "colors": [],
            "oracle_text": "Enchant creature\nEnchant artifact",
            "ability_fragments": [ability_fragment_to_dict(SimpleEnchantSpec(kind))
                                  for kind in ("artifact", "creature")],
        }
        before = set(engine.state.cards)
        self.assertEqual([], engine.create_token("A", name="Double", characteristics=aura,
                                                 aura_target_ref=plain.ref))
        self.assertEqual(before, set(engine.state.cards))
        ref, = engine.create_token("A", name="Double", characteristics=aura, aura_target_ref=both.ref)
        attached = engine._resolve_object("A", ref, zones={"battlefield"})
        self.assertEqual(both.object_id, attached.attached_to)
        self.assertTrue(engine._attachment_is_legal(attached, subtypes={"aura"}))
        for key in ("token_characteristics", "copy_overrides"):
            both.annotations[key]["type_line"] = "Token Creature — Test"
        self.assertFalse(engine._attachment_is_legal(attached, subtypes={"aura"}))
        engine._stabilize()
        self.assertNotIn(attached.object_id, engine.state.players["A"].zones["battlefield"])
