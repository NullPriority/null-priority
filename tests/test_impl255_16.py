"""CR 702.1a–d. Printed instances, family queries and exact share boundaries.

November 6, 2026. Source SHA-256
524f5195a1e5f54bb13c735edf399ac717a4458e2713f398d1a3e6877186b829
"""

from dataclasses import replace
from types import SimpleNamespace
import unittest

from common import ROOT  # noqa: F401
from quorune.ability_fragments import ability_fragment_from_dict
from quorune.compiler.ability_keyword_fragments import lower_ability_keyword_fragments
from quorune.compiler.keyword_templates import (
    keyword_mechanics, keyword_query_qualifier, printed_keyword_parts,
)
from quorune.compiler.public_state_queries import fixed_battlefield_query_subject
from quorune.cycling_abilities import CyclingActivation, compile_ordinary_cycling_ability
from quorune.keyword_counters import KeywordCounterError, keyword_counter_abilities
from quorune.object_query import ObjectQueryResult, query_objects
from quorune.rules.combat_keyword_share import shared_creature_keywords
from quorune.rules.ward_experience import ward_price_on_resolution
from quorune.trigger_participation import WardSpec


class KeywordInstanceTests(unittest.TestCase):
    def test_compact_variants_survive_adjacent_keywords_without_unqualified_grant(self):
        clause = "Hexproof from artifacts, creatures, and enchantments"
        text = f"Flying, {clause}, first strike"
        self.assertEqual(("Flying", clause, "first strike"), printed_keyword_parts(text))
        expected = (
            "flying", "hexproof from artifacts", "hexproof from creatures",
            "hexproof from enchantments", "first strike",
        )
        self.assertEqual(expected, keyword_mechanics(text, ("Hexproof",)))
        self.assertEqual(expected, keyword_mechanics(f"Flying; {clause}; first strike", ("Hexproof",)))
        for bad in ("artifacts, artifacts, and lands", "artifacts, creatures, and players",
                    "artifacts, creatures, and enchantments except Auras"):
            with self.subTest(bad=bad):
                self.assertIsNone(keyword_mechanics(f"Flying, hexproof from {bad}, haste", ("Hexproof",)))

    def test_exact_share_is_deterministic_for_compact_and_counter_sources(self):
        printed = keyword_mechanics(
            "Hexproof from white and from black, flying, shroud", ("Hexproof",),
        )
        counters = keyword_counter_abilities({
            "hexproof from black": 3, "hexproof from white": 1,
            "hexproof from red": 0, "shadow": 1,
        })
        self.assertEqual(
            {"hexproof from black", "hexproof from white", "shadow"},
            {label.casefold() for label in counters},
        )
        with self.assertRaises(KeywordCounterError):
            keyword_counter_abilities({"hexproof from black": True})
        host = SimpleNamespace(_effective_card_data=lambda labels, **kw: {"keywords": labels})
        expected = ("Flying", "Hexproof From Black", "Hexproof From White")
        for donors in ((printed,), (printed, counters), (counters, printed, counters)):
            self.assertEqual(expected, shared_creature_keywords(host, donors))
        self.assertEqual(expected[1:], shared_creature_keywords(host, (counters,)))
        self.assertEqual((), shared_creature_keywords(host, (("Shroud", "Shadow"),)))
        for unsupported in ("Trample over planeswalkers", "Hexproof from purple"):
            with self.subTest(unsupported=unsupported), self.assertRaises(ValueError):
                shared_creature_keywords(host, (printed, (unsupported,)))

    def test_public_family_phrasings_match_qualified_abilities_in_both_query_paths(self):
        labels = (
            ("Hexproof from black",), ("Shroud",), ("Hexproof",),
            ("Hexproof from white",), (), ("Hexproof from unknown",),
            ("Flying",), keyword_counter_abilities({"hexproof from blue": 1}),
        )
        rows = tuple(
            ObjectQueryResult(
                object_id=f"id{i}", ref=f"ref{i}", printed_name="Donor", owner="A",
                controller="A", zone="battlefield", types=("creature",), keywords=keywords,
            )
            for i, keywords in enumerate(labels)
        )
        for phrase in (
            "creature with hexproof", "creature with a hexproof ability",
            "creature that has hexproof", "creature that has a hexproof ability",
            "creatures that have a hexproof ability",
        ):
            with self.subTest(phrase=phrase):
                relation, query, exclude = fixed_battlefield_query_subject(phrase)
                self.assertEqual(("any", ("hexproof",), False), (relation, query.keywords_all, exclude))
                expected = (rows[0], rows[2], rows[3], rows[7])
                self.assertEqual(expected, query_objects(rows, query))
                self.assertEqual(expected, query_objects(iter(rows), query))
                lost = replace(rows[0], keywords=("Shroud",))
                self.assertEqual((), query_objects((lost,), query))
        _, exact, _ = fixed_battlefield_query_subject("creatures with hexproof from black")
        self.assertEqual((rows[0],), query_objects(rows, exact))
        _, negative, _ = fixed_battlefield_query_subject("creatures without hexproof")
        self.assertEqual((rows[1], rows[4], rows[5], rows[6]), query_objects(rows, negative))

    def test_keyword_clause_preserves_scope_and_rejects_unknown_abilities(self):
        self.assertEqual(
            ("Other Creatures", "keywords_all", "first strike"),
            keyword_query_qualifier("Other Creatures WITH a First Strike ability"),
        )
        relation, query, exclude = fixed_battlefield_query_subject(
            "Other creatures you control that have an indestructible ability"
        )
        self.assertEqual(("source_controller", ("indestructible",), True),
                         (relation, query.keywords_all, exclude))
        for tail in ("with an invented ability", "that has hexproof except on Tuesdays",
                     "with a hexproof ability or flying", "that has a hexproof",
                     "with a hexproof ability ability", "without hexproof from purple"):
            with self.subTest(tail=tail):
                with self.assertRaises(ValueError):
                    keyword_query_qualifier("creature " + tail)
                self.assertIsNone(fixed_battlefield_query_subject("creature " + tail))

    def test_mixed_ward_instances_keep_live_and_fixed_quotes_separate(self):
        variable = "Ward {X}, where X is the number of experience counters you have"
        combined = "Ward—{1}, Pay 2 life"
        text = f"Flying, {variable}, Ward {{2}}, {combined}"
        self.assertEqual(("Flying", variable, "Ward {2}", combined), printed_keyword_parts(text))
        mechanics = keyword_mechanics(text, ("Ward",))
        self.assertEqual(("flying", "ward", "ward", "ward"), mechanics)
        lowered = lower_ability_keyword_fragments(text, mechanics)
        self.assertIsNone(lowered.residual_kind)
        live, fixed, both = (ability_fragment_from_dict(item["fragment"]) for item in lowered.handlers)
        self.assertTrue(live.experience_cost)
        self.assertEqual((1, 2), (both.generic_cost, both.life_payment))
        players = {"A": SimpleNamespace(counters={}), "B": SimpleNamespace(counters={"experience": 7})}
        trigger = SimpleNamespace(controller="A", context={"ward_spec": live.to_dict()})
        printed = SimpleNamespace(controller="A", context={"ward_spec": fixed.to_dict()})
        for count in (1, 4, 0):
            players["A"].counters["experience"] = count
            self.assertEqual(WardSpec(generic_cost=count).to_dict(), ward_price_on_resolution(players, trigger))
            self.assertEqual(WardSpec(generic_cost=2).to_dict(), ward_price_on_resolution(players, printed))
        self.assertEqual(live.to_dict(), trigger.context["ward_spec"])
        self.assertIsNone(keyword_mechanics("Flying, Ward {X}, where X is its power", ("Ward",)))

    def test_cycling_variable_price_excludes_mandatory_source_discard(self):
        for price in ("{X}{1}{U}", "{X}{2}{W}"):
            text = f"Cycling {price}"
            spec = compile_ordinary_cycling_ability(material_line=text, oracle_line=text, line_index=0)
            self.assertEqual(price, spec.cost_text)
            activation = CyclingActivation(spec).to_activated_ability()
            self.assertTrue(activation.discard_source)
            self.assertEqual(1, activation.announced_x_symbols)
            self.assertEqual(price + ", Discard this card", activation.cost_text)
            self.assertIsNone(compile_ordinary_cycling_ability(
                material_line=activation.cost_text, oracle_line=text, line_index=0,
            ))

    def test_relative_clause_grants_follow_live_qualified_hexproof_and_removal(self):
        from quorune.compiler.continuous_templates import fixed_query_keyword_grant_handler
        from quorune.continuous_effects import (
            CharacteristicState, ContinuousEffect, ContinuousOperation, Layer, evaluate_continuous_effects,
        )
        from quorune.object_predicate import ObjectQuerySpec
        from quorune.semantic_runtime import (
            ContinuousEffectSourceContext, default_continuous_effect_component_registry,
        )

        standard = fixed_query_keyword_grant_handler("Creatures with hexproof have menace.")
        self.assertIsNotNone(standard)
        for text in (
            "Creatures with a hexproof ability have menace.",
            "Creatures that have hexproof have menace.",
            "Each creature that has a hexproof ability has menace.",
        ):
            with self.subTest(text=text):
                self.assertEqual(standard, fixed_query_keyword_grant_handler(text))
        self.assertIsNone(fixed_query_keyword_grant_handler("Each creature that has shroud or hexproof has menace."))
        self.assertIsNone(fixed_query_keyword_grant_handler("Each creature that has a hexproof ability."))
        conditional, = default_continuous_effect_component_registry().lower(
            standard[1], ContinuousEffectSourceContext(
                source_object_id="source", source_ref="SOURCE", source_controller="A",
                source_timestamp=1, component_id="source:0",
            ),
        )
        context = {
            "object_id": "recipient", "logical_object_id": "recipient@0", "ref": "RECIPIENT",
            "zone": "battlefield", "owner": "B", "controller": "B",
        }
        for initial, operation, label, expected in (
            ([], "add_ability", "Hexproof From Black", True),
            ([], "add_ability", "Shroud", False),
            (["Hexproof From Black"], "remove_ability", "Hexproof", False),
        ):
            with self.subTest(operation=operation, label=label):
                change = ContinuousEffect(
                    effect_id="later", source_id="other", layer=Layer.ABILITY, sublayer="6",
                    timestamp=2, applies=ObjectQuerySpec(zones=("battlefield",), types_all=("creature",)),
                    operations=(ContinuousOperation(operation, label),),
                )
                base = CharacteristicState(
                    name="Recipient", controller="B", card_types={"Creature"},
                    abilities=initial, power=2, toughness=2,
                )
                result = evaluate_continuous_effects(base, (conditional, change), context=context)
                self.assertEqual(expected, "Menace" in result.characteristics["abilities"])
                self.assertNotIn("Hexproof", result.characteristics["abilities"])
