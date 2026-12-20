from __future__ import annotations
from quorune.rules.capabilities import read_capability_registry_document

from dataclasses import replace
import json
from pathlib import Path
from types import SimpleNamespace
import tempfile
import unittest
from unittest import mock

from common import ROOT, keep_all, load_assets, make_session, load_fixture_decks
from inherited_composition_fixture import InheritedNativeFixture
from quorune.card_programs import compile_card_program
from quorune.carddb import CardDatabase, CardRecord
from quorune.characteristic_fragments import (
    CharacteristicFragmentError,
    CharacteristicQuantityScope,
    CharacteristicQuantitySpec,
)
from quorune.damage_prevention import (
    DamageModifierDuration,
    DamagePreventionShield,
    DamageSubject,
    PreventionMode,
)
from quorune.continuous_effect_state import (
    expire_end_of_turn_continuous_effects,
)
from quorune.deck import DeckDefinition, DeckEntry, DeckLoader
from quorune.model import CardInstance, StackItem
from quorune.object_predicate import ObjectQuerySpec, PermanentStatePredicateSpec
from quorune.oracle_ir import generated_programs, register_generated_programs
from quorune.projection import StateProjector
from quorune.query_effect_amount_model import (
    PUBLIC_QUERY_AMOUNT_CAPABILITY,
    PUBLIC_QUERY_AMOUNT_KIND,
    PublicQueryAmountError,
    PublicQueryAmountSpec,
)
from quorune.compiler.public_query_effect_amounts import (
    PUBLIC_QUERY_EFFECT_AMOUNT_MECHANIC,
)
from quorune.record import (
    authoritative_state_hash,
    checkpoint_envelope,
    load_record_state,
    replay_record,
)
from quorune.rules.capabilities import (
    capability_dependencies_for_node,
    load_default_capability_registry,
)
from quorune.semantic_runtime.context import SemanticNodeError
from quorune.semantic_runtime.query_effect_amounts import resolve_public_query_amount
from quorune.semantic_runtime.values import resolve_semantic_value
from quorune.trigger_processing import collect_trigger_items, enqueue_trigger_batch
from scripts.build_test_database import _card_payload, build_fixture_database


class _NoRulingsDatabase:
    @staticmethod
    def rulings(record):
        del record
        return ()


def query_amount_record(
    text: str,
    *,
    suffix: int,
    name: str = "Generic Query Amount",
    type_line: str = "Sorcery",
) -> CardRecord:
    return CardRecord(
        oracle_id=f"00000000-0000-4000-8000-{suffix:012d}",
        name=name,
        mana_cost="{2}",
        mana_value=2.0,
        type_line=type_line,
        oracle_text=text,
        power="2" if "Creature" in type_line else None,
        toughness="2" if "Creature" in type_line else None,
        loyalty=None,
        defense=None,
        colors=(),
        color_identity=(),
        keywords=(),
        produced_mana=(),
        layout="normal",
        released_at="2026-01-01",
        legalities={"commander": "legal"},
        faces=(),
        raw={},
    )


def focused_query_characteristic_database(directory: str) -> CardDatabase:
    database = Path(directory) / "public-query-characteristics.sqlite3"
    build_fixture_database(
        [
            ROOT / "tests" / "fixtures" / "scryfall-exact-lists.json",
            ROOT / "tests" / "fixtures" / "counter-replacement-cards.json",
            ROOT
            / "tests"
            / "fixtures"
            / "public-query-characteristic-cards.json",
        ],
        database,
    )
    return CardDatabase(database)


def _query_amount_descriptors(value):
    if isinstance(value, dict):
        if value.get("kind") == PUBLIC_QUERY_AMOUNT_KIND:
            yield value
            return
        for child in value.values():
            yield from _query_amount_descriptors(child)
    elif isinstance(value, (list, tuple)):
        for child in value:
            yield from _query_amount_descriptors(child)


def _contains_query_amount(value) -> bool:
    return next(_query_amount_descriptors(value), None) is not None


class PublicQuantityBoundaryTests(unittest.TestCase):
    """CR 613.1e/f: layer-5 quantities cannot query current keywords."""

    @staticmethod
    def descriptor(*, negative: bool, zone: str = "battlefield"):
        query = ObjectQuerySpec(zones=(zone,), types_all=("creature",))
        quantity = CharacteristicQuantitySpec(
            scope=CharacteristicQuantityScope.CONTROLLER_ZONE, query=query)
        result = PublicQueryAmountSpec(quantity=quantity).to_dict()
        if negative:
            # A complete schema-v5 query, not an extra key on an older schema.
            result["quantity"]["query"] = replace(
                query, keywords_none=("flying",)).to_dict()
        return result

    def test_quantity_constructor_rejects_all_late_keyword_polarities(self):
        for zone in ("battlefield", "graveyard"):
            for field in ("keywords_all", "keywords_none"):
                with self.subTest(zone=zone, field=field):
                    query = ObjectQuerySpec(zones=(zone,), **{field: ("flying",)})
                    with self.assertRaises(CharacteristicFragmentError):
                        CharacteristicQuantitySpec(
                            scope=CharacteristicQuantityScope.CONTROLLER_ZONE,
                            query=query)

    def test_public_amount_decoder_rejects_negative_keyword_queries(self):
        for zone in ("battlefield", "graveyard"):
            with self.subTest(zone=zone):
                with self.assertRaises(PublicQueryAmountError):
                    PublicQueryAmountSpec.from_dict(self.descriptor(negative=True, zone=zone))

    def test_resolver_rejects_negative_keyword_even_for_known_empty_zone(self):
        host = SimpleNamespace(state=SimpleNamespace(
            players={"A": SimpleNamespace(zones={"battlefield": [], "graveyard": []})},
            cards={}))
        item = SimpleNamespace(controller="A", ref="generic:stack-source")
        for zone in ("battlefield", "graveyard"):
            with self.subTest(zone=zone):
                with self.assertRaises(PublicQueryAmountError):
                    resolve_public_query_amount(host, self.descriptor(negative=True, zone=zone), item)
                self.assertEqual(0, resolve_public_query_amount(
                    host, self.descriptor(negative=False, zone=zone), item))

    def test_supported_layer5_query_and_legacy_scalar_round_trip(self):
        for zone in ("battlefield", "graveyard"):
            with self.subTest(zone=zone):
                value = self.descriptor(negative=False, zone=zone)
                self.assertEqual(value, PublicQueryAmountSpec.from_dict(value).to_dict())


class PublicQueryEffectAmountCompilerTests(unittest.TestCase):
    def test_controller_energy_count_uses_closed_resolution_battlefield_quantity(self):
        from quorune.oracle_ir import compile_oracle_card
        from quorune.query_effect_amount_model import PublicQueryAmountSpec

        text = ('When this creature enters, you get an amount of {E} (energy counters) '
                'equal to the number of artifact creatures you control.')
        card = query_amount_record(text, suffix=687000001, type_line='Artifact Creature — Robot')
        registry = load_default_capability_registry()
        ir = compile_oracle_card(card, capability_registry=registry, capability_profile='commander_review')
        self.assertEqual('exact', ir.status, ir.material_residuals)
        effect, = ir.faces[0].nodes[0].effects
        self.assertEqual(('place_player_counters', 'controller', 'energy'),
                         (effect['op'], effect['subjects'], effect['counter']))
        self.assertIs(effect['zero_is_noop'], True)
        amount = PublicQueryAmountSpec.from_dict(effect['amount'])
        self.assertEqual(1, amount.coefficient)
        self.assertEqual('source_controller', amount.quantity.controller_relation)
        self.assertEqual(('artifact', 'creature'), amount.quantity.query.types_all)
        for changed in (text.replace('you control', 'opponents control'),
                        text.replace('artifact creatures you control', 'cards in your hand'),
                        text + ' Then do something unrepresented.'):
            rejected = compile_oracle_card(query_amount_record(changed, suffix=687000002,
                type_line='Artifact Creature — Robot'), capability_registry=registry,
                capability_profile='commander_review')
            self.assertTrue(rejected.material_residuals)

    def test_opponent_token_quantity_has_explicit_player_count_dependency(self):
        from quorune.card_programs import bind_card_program_runtime
        from quorune.oracle_ir import compile_oracle_card
        from quorune.rules.capabilities import CapabilityRegistry
        import copy
        text='Create a number of 3/3 green Warrior creature tokens with trample equal to the number of opponents you have.'
        record=query_amount_record(text,suffix=363140001)
        program=self.compile(record)
        self.assertEqual((),program.residuals)
        ability=next(a for a in program.abilities if a.effects)
        self.assertIn('quantity_expression.public_player_count',ability.capability_dependencies)
        trusted=compile_card_program(_NoRulingsDatabase(),record,capability_registry=self.capabilities,
            capability_profile='commander_review',trust_level='trusted')
        self.assertTrue(bind_card_program_runtime(trusted,capability_registry=self.capabilities,
            profile='commander_review')['strict_capability_ready'])
        raw=read_capability_registry_document(ROOT/'quorune/rules/capability-registry.json')
        changed=copy.deepcopy(raw)
        next(row for row in changed['capabilities'] if row['id']=='quantity_expression.public_player_count').update(status='blocked',blockers=['public roster producer withdrawn'])
        self.assertNotEqual('exact',compile_oracle_card(record,capability_registry=CapabilityRegistry(changed)).status)

    def test_fixed_token_doubler_is_compiled_with_current_source_ability_coverage(self):
        from quorune.card_programs import bind_card_program_runtime
        text='If an effect would create one or more tokens under your control, it creates twice that many of those tokens instead.'
        record=query_amount_record(text,suffix=363130009,type_line='Enchantment')
        program=self.compile(record)
        self.assertEqual((),program.residuals)
        ability=next(a for a in program.abilities if a.handlers)
        self.assertEqual('replacement.token.quantity.v1',ability.handlers[0]['handler_id'])
        self.assertIn('current_ability_fragment_required',ability.coverage)
        trusted=compile_card_program(_NoRulingsDatabase(),record,capability_registry=self.capabilities,
            capability_profile='commander_review',trust_level='trusted')
        self.assertTrue(bind_card_program_runtime(trusted,capability_registry=self.capabilities,
            profile='commander_review')['strict_capability_ready'])
        from quorune.compiler.token_templates import static_token_quantity_replacement_handler
        from quorune.semantic_runtime.token_replacements import TokenQuantityReplacementHandler
        with self.assertRaises(SemanticNodeError):
            TokenQuantityReplacementHandler().validate({**ability.handlers[0],'schema_version':True})
        for altered in (text.replace('twice','three times'),text.replace('under your control','under any player\'s control'),text+' Draw a card.'):
            self.assertIsNone(static_token_quantity_replacement_handler(altered))
        with mock.patch('quorune.compiler.token_templates.static_token_quantity_replacement_handler',return_value=None):
            self.assertTrue(self.compile(record).residuals)

    def test_number_of_tokens_complete_value_rejects_unknown_quantity_definition_and_missing_producer(self):
        import copy
        from quorune.oracle_ir import compile_oracle_card
        from quorune.rules.capabilities import CapabilityRegistry
        text='Create a number of 1/1 blue Bird creature tokens with flying equal to your devotion to blue.'
        for altered in (
            text.replace('your devotion to blue','the chosen number'),
            text.replace('with flying','with an unrepresented ability'),
            text.replace('1/1 blue Bird creature','copies of target creature'),
            text+' Then create copies of those tokens.',
        ):
            self.assertTrue(self.compile(query_amount_record(altered,suffix=363130008)).residuals,altered)
        raw=read_capability_registry_document(ROOT/'quorune/rules/capability-registry.json')
        for cap in ('state_query.devotion.current',PUBLIC_QUERY_AMOUNT_CAPABILITY,'token.creation.fixed_definition'):
            changed=copy.deepcopy(raw)
            next(row for row in changed['capabilities'] if row['id']==cap).update(status='blocked',blockers=['counted token dependency withdrawal'])
            self.assertNotEqual('exact',compile_oracle_card(query_amount_record(text,suffix=363130008),capability_registry=CapabilityRegistry(changed)).status)
        with mock.patch('quorune.compiler.public_query_effect_amounts._TOKEN_COMPLETE_VALUE', __import__('re').compile(r'(?!)')):
            self.assertTrue(self.compile(query_amount_record(text,suffix=363130008)).residuals)

    def test_number_of_tokens_complete_value_keeps_definition_and_quantity_authority(self):
        from quorune.card_programs import bind_card_program_runtime
        for index,text in enumerate((
            'Create a number of 1/1 blue Bird creature tokens with flying equal to your devotion to blue.',
            'Create a number of 2/2 green Wolf creature tokens equal to the number of creatures you control.',
        )):
            with self.subTest(text=text):
                record=query_amount_record(text,suffix=363130001+index)
                program=self.compile(record)
                self.assertEqual((),program.residuals)
                ability=next(a for a in program.abilities if a.effects)
                token=next(e for e in ability.effects if e['op']=='create_token')
                self.assertEqual('public_query_effect_amount',token['quantity']['kind'])
                if index==0:
                    self.assertEqual('devotion',token['quantity']['quantity']['reduction'])
                    self.assertIn('state_query.devotion.current',ability.capability_dependencies)
                trusted=compile_card_program(_NoRulingsDatabase(),record,capability_registry=self.capabilities,
                    capability_profile='commander_review',trust_level='trusted')
                self.assertTrue(bind_card_program_runtime(trusted,capability_registry=self.capabilities,
                    profile='commander_review')['strict_capability_ready'])

    @classmethod
    def setUpClass(cls):
        cls.db, cls.mishra, cls.zimone = load_assets()
        cls.capabilities = load_default_capability_registry()

    @classmethod
    def tearDownClass(cls):
        cls.db.close()

    def compile(self, record: CardRecord):
        return compile_card_program(
            _NoRulingsDatabase(),
            record,
            capability_registry=self.capabilities,
            capability_profile="commander_review",
            trust_level="provisional",
        )

    def test_compiler_lowers_public_query_amounts_across_contexts(self):
        cases = (
            (
                "Generic Damage deals damage to target attacking creature "
                "equal to the number of Equipment you control.",
                "Generic Damage",
                "Instant",
                "damage",
            ),
            (
                "You gain 2 life for each creature you control.",
                "Generic Life",
                "Sorcery",
                "life",
            ),
            (
                "Draw a card for each Spirit you control.",
                "Generic Draw",
                "Sorcery",
                "draw",
            ),
            (
                "Create X 1/1 red Goblin creature tokens, where X is the "
                "number of Goblins you control.",
                "Generic Tokens",
                "Sorcery",
                "create_token",
            ),
            (
                "{T}: You gain 1 life for each artifact you control.",
                "Generic Activation",
                "Artifact Creature — Construct",
                "life",
            ),
            (
                "At the beginning of your upkeep, you gain 1 life for each "
                "card in your hand.",
                "Generic Trigger",
                "Enchantment",
                "life",
            ),
        )
        for index, (text, name, type_line, operation) in enumerate(cases):
            with self.subTest(text=text):
                program = self.compile(
                    query_amount_record(
                        text,
                        suffix=172_000_000 + index,
                        name=name,
                        type_line=type_line,
                    )
                )
                self.assertEqual((), program.residuals)
                ability = next(
                    ability
                    for ability in program.abilities
                    if any(effect.get("op") == operation for effect in ability.effects)
                )
                self.assertIn(
                    PUBLIC_QUERY_AMOUNT_CAPABILITY,
                    ability.capability_dependencies,
                )
                self.assertTrue(_contains_query_amount(ability.effects))
                self.assertTrue(ability.capability_closure["trusted"])

    def test_compiler_lowers_query_scaled_characteristics_across_contexts(self):
        cases = (
            (
                "Target creature gets +X/+0 until end of turn, where X is "
                "the number of creature cards in your graveyard.",
                "Generic Query Spell",
                "Instant",
                "$target.0",
                1,
                0,
            ),
            (
                "{1}: This creature gets +X/+X until end of turn, where X "
                "is the number of creatures you control.",
                "Generic Query Activation",
                "Creature — Elf",
                "$source.zone_object",
                1,
                1,
            ),
            (
                "Whenever this creature attacks, it gets +X/+X until end "
                "of turn, where X is the number of creatures you control.",
                "Generic Query Trigger",
                "Creature — Elf",
                "$source.zone_object",
                1,
                1,
            ),
            (
                "Target creature gains vigilance and gets +2/+1 until end "
                "of turn for each creature you control.",
                "Generic Query Compound",
                "Instant",
                "$target.0",
                2,
                1,
            ),
            (
                "All Elves have \"{T}: Target Elf creature gets +X/+0 until "
                "end of turn, where X is the number of Elves on the "
                "battlefield.\"",
                "Generic Query Grant",
                "Creature — Elf",
                "$target.0",
                1,
                0,
            ),
        )
        for index, (
            text,
            name,
            type_line,
            reference,
            power_coefficient,
            toughness_coefficient,
        ) in enumerate(cases):
            with self.subTest(text=text):
                program = self.compile(
                    query_amount_record(
                        text,
                        suffix=172_000_100 + index,
                        name=name,
                        type_line=type_line,
                    )
                )
                self.assertEqual((), program.residuals)
                expected_operation = (
                    "apply_source_characteristics_until_end_of_turn"
                    if reference == "$source.zone_object"
                    else "modify_stats_until_end_of_turn"
                )
                ability = next(
                    ability
                    for ability in program.abilities
                    if any(
                        effect.get("op") == expected_operation
                        for effect in ability.effects
                    )
                )
                modifier = next(
                    effect
                    for effect in ability.effects
                    if effect.get("op") == expected_operation
                )
                self.assertEqual(reference, modifier["card"])
                for field, coefficient in (
                    ("power", power_coefficient),
                    ("toughness", toughness_coefficient),
                ):
                    if coefficient == 0:
                        self.assertEqual(0, modifier[field])
                    else:
                        self.assertEqual(
                            coefficient,
                            modifier[field]["coefficient"],
                        )
                self.assertIn(
                    PUBLIC_QUERY_AMOUNT_CAPABILITY,
                    ability.capability_dependencies,
                )
                self.assertIn(
                    (
                        "continuous.resolution.fixed_source_characteristics_until_end_of_turn"
                        if reference == "$source.zone_object"
                        else "continuous.resolution.fixed_characteristics_until_end_of_turn"
                    ),
                    ability.capability_dependencies,
                )
                self.assertTrue(ability.capability_closure["trusted"])

    def test_ordered_query_and_target_set_compositions_keep_meaning_bearing_fields(self):
        cases=(
            ('You gain 1 life for each creature you control, then draw a card.',['life','draw'],None),
            ('Up to two target creatures each get +X/+X until end of turn, where X is the number of creatures you control.',
             ['apply_source_characteristics_until_end_of_turn'],2),
            ('Target creature gets +X/+X until end of turn, where X is the number of creatures you control, then draw a card.',
             ['modify_stats_until_end_of_turn','draw'],1),
        )
        for index,(text,operations,count) in enumerate(cases):
            with self.subTest(text=text):
                program=self.compile(query_amount_record(text,suffix=172009000+index))
                self.assertEqual((),program.residuals)
                ability=next(a for a in program.abilities if _contains_query_amount(a.effects))
                self.assertEqual(operations,[e['op'] for e in ability.effects])
                self.assertIn(PUBLIC_QUERY_AMOUNT_CAPABILITY,ability.capability_dependencies)
                self.assertTrue(ability.capability_closure['trusted'])
                if count==2:
                    self.assertEqual(2,ability.target_schema['up_to'])
                    self.assertEqual(6,ability.effects[0]['schema_version'])
                    self.assertEqual('$targets',ability.effects[0]['cards'])
                    self.assertEqual(ability.effects[0]['power'],ability.effects[0]['toughness'])
                elif count==1:self.assertEqual(1,ability.target_schema['count'])
                else:self.assertIsNone(ability.target_schema)

    def test_current_battlefield_query_composition_promotes_complete_result_slots(self):
        cases = (
            ('You gain 1 life for each attacking creature you control.', ['life'], False, (), True),
            ('You gain 1 life for each creature with flying you control.', ['life'], False, ('flying',), None),
            ('You gain 1 life for each other creature you control.', ['life'], True, (), None),
            ('Target creature gets +1/+1 until end of turn for each other creature you control.',
             ['modify_stats_until_end_of_turn'], True, (), None),
            ('Up to two target creatures each get +X/+X until end of turn, where X is the number of attacking creatures you control.',
             ['apply_source_characteristics_until_end_of_turn'], False, (), True),
            ('Target creature gets +X/+X until end of turn, where X is the number of other creatures you control, then draw a card.',
             ['modify_stats_until_end_of_turn', 'draw'], True, (), None),
        )
        for index, (text, operations, excluded, keywords, attacking) in enumerate(cases):
            with self.subTest(text=text):
                program = self.compile(query_amount_record(text, suffix=365210100 + index))
                self.assertEqual((), program.residuals)
                ability = next(row for row in program.abilities if _contains_query_amount(row.effects))
                self.assertEqual(operations, [effect['op'] for effect in ability.effects])
                self.assertTrue(ability.capability_closure['trusted'])
                quantities = tuple(
                    PublicQueryAmountSpec.from_dict(amount).quantity
                    for amount in _query_amount_descriptors(ability.effects)
                )
                self.assertTrue(quantities)
                for quantity in quantities:
                    if isinstance(quantity, CharacteristicQuantitySpec):
                        self.assertIs(CharacteristicQuantityScope.CONTROLLER_ZONE, quantity.scope)
                    else:
                        self.assertEqual('source_controller', quantity.controller_relation)
                    self.assertEqual(excluded, quantity.exclude_source)
                    self.assertEqual(keywords, quantity.query.keywords_all)
                    if attacking is not None:
                        self.assertIs(attacking, quantity.query.state_predicate.attacking)
                if text.startswith('Up to two'):
                    self.assertEqual(2, ability.target_schema['up_to'])
                    self.assertEqual('$targets', ability.effects[0]['cards'])

    def test_public_query_amount_grammar_and_schema_fail_closed(self):
        excluded = (
            "You gain life equal to your life total.",
            "You gain 1 life for each creature an opponent controls.",
            "You gain 1 life for each card in an opponent's hand.",
            "You gain 1 life for each creature that became tapped this turn.",
            "You gain 1 life for each creature that attacked this turn you control.",
            "You gain 1 life for each creature with an unrepresented ability you control.",
            "You gain 1 life for each other creature of the chosen type you control.",
            "You gain 1 life for each charge counter on Generic Query Amount.",
            "You gain 1 life for each Aura attached to Generic Query Amount.",
            "You gain that much life.",
            "You gain 1 life for each different power among creatures you control, then draw a card.",
            "You may gain 1 life for each creature you control.",
            "Choose one —\n• You gain 1 life for each creature you control.\n"
            "• Draw a card.",
            "Creatures you control have \"Whenever this creature attacks, you "
            "gain 1 life for each artifact you control.\"",
            "Target creature gets +X/+X until end of turn, where X is its power.",
            "Target creature gets +X/+X until end of turn, where X is the "
            "number of creatures an opponent controls.",
            "Target creature gets +1/+1 until end of turn for each tapped "
            "creature card in your hand.",
            "Target creature gets +1/+1 until end of turn for each other "
            "creature of the chosen type you control.",
            "Target creature gets +X/+X until your next end step, where X is the "
            "number of creatures you control.",
            "Up to two target creatures each get +X/+X until end of turn, "
            "where X is the number of creatures that attacked this turn you control.",
            "Target creature gets +X/+X until end of turn, where X is the "
            "number of other creatures of the chosen type you control, then draw a card.",
        )
        for index, text in enumerate(excluded):
            with self.subTest(text=text):
                program = self.compile(
                    query_amount_record(text, suffix=172_001_000 + index)
                )
                self.assertFalse(
                    any(
                        _contains_query_amount(ability.effects)
                        for ability in program.abilities
                    )
                )

        valid = PublicQueryAmountSpec(
            quantity=CharacteristicQuantitySpec(
                scope=CharacteristicQuantityScope.CONTROLLER_ZONE,
                query=ObjectQuerySpec(
                    zones=("battlefield",), types_all=("creature",)
                ),
            ),
            coefficient=2,
        ).to_dict()
        self.assertEqual(
            valid,
            PublicQueryAmountSpec.from_dict(valid).to_dict(),
        )
        malformed = (
            {**valid, "coefficient": 0},
            {**valid, "unknown": True},
            {
                **valid,
                "quantity": CharacteristicQuantitySpec(
                    scope=CharacteristicQuantityScope.OPPONENT_ZONES,
                    query=ObjectQuerySpec(
                        zones=("battlefield",), types_all=("creature",)
                    ),
                ).to_dict(),
            },
            {
                **valid,
                "quantity": {
                    **valid["quantity"],
                    "query": {
                        **valid["quantity"]["query"],
                        "keywords_all": ["flying"],
                    },
                },
            },
            {
                **valid,
                "quantity": {
                    **valid["quantity"],
                    "query": {
                        **valid["quantity"]["query"],
                        "state_predicate": PermanentStatePredicateSpec(
                            tapped=True
                        ).to_dict(),
                    },
                },
            },
        )
        for value in malformed:
            with self.subTest(value=value):
                with self.assertRaises(PublicQueryAmountError):
                    PublicQueryAmountSpec.from_dict(value)

        for effects in (
            ({"op": "life", "delta": 1},),
            (
                {"op": "life", "delta": valid},
                {"op": "draw", "count": valid},
            ),
            (
                {
                    "op": "modify_stats_until_end_of_turn",
                    "card": "$target.0",
                    "power": valid,
                    "toughness": valid,
                },
                {"op": "draw", "count": 1},
            ),
        ):
            with self.subTest(effects=effects):
                self.assertEqual(
                    (),
                    capability_dependencies_for_node(
                        effects=effects,
                        target_schema=None,
                        mechanic_ids=(PUBLIC_QUERY_EFFECT_AMOUNT_MECHANIC,),
                    ),
                )

    def test_public_query_amount_compiler_and_resolver_mutants_are_killed(self):
        records = (
            query_amount_record(
                "You gain 1 life for each creature you control.",
                suffix=172_002_000,
            ),
            query_amount_record(
                "Target creature gets +X/+X until end of turn, where X is "
                "the number of creatures you control.",
                suffix=172_002_001,
            ),
        )

        def assert_compiled() -> None:
            for record in records:
                program = self.compile(record)
                self.assertEqual((), program.residuals)
                self.assertTrue(
                    any(
                        _contains_query_amount(ability.effects)
                        for ability in program.abilities
                    )
                )

        assert_compiled()
        with mock.patch(
            "quorune.compiler.effect_template_composition."
            "public_query_effect_amount_template",
            return_value=None,
        ):
            with self.assertRaises(AssertionError):
                assert_compiled()

    def test_optional_public_count_requires_one_closed_controller_result(self):
        from quorune.compiler.public_query_effect_amounts import public_query_amount_shape_context
        from quorune.oracle_ir import compile_oracle_card

        record = query_amount_record(
            "When this creature enters, you may have it deal damage to target "
            "creature equal to the number of Goblins you control.",
            suffix=172_003_000,
            type_line="Creature — Goblin",
        )
        ir = compile_oracle_card(record, capability_registry=self.capabilities, capability_profile="commander_review")
        self.assertEqual("exact", ir.status, ir.material_residuals)
        node, = ir.faces[0].nodes
        self.assertIn(PUBLIC_QUERY_AMOUNT_CAPABILITY, node.capability_dependencies)
        self.assertIn("effect.choice.optional_fixed", node.capability_dependencies)
        wrapper, = node.effects
        child, = wrapper["effects"]
        self.assertEqual(PUBLIC_QUERY_AMOUNT_KIND, child["amount"]["kind"])
        mechanics = {PUBLIC_QUERY_EFFECT_AMOUNT_MECHANIC, "fixed-optional-effect-choice"}
        projected, projected_mechanics = public_query_amount_shape_context(
            node.effects, mechanics, target_schema=node.target_schema,
        )
        self.assertEqual(1, projected[0]["effects"][0]["amount"])
        self.assertEqual({"fixed-optional-effect-choice"}, projected_mechanics)
        self.assertEqual(PUBLIC_QUERY_AMOUNT_KIND, child["amount"]["kind"])
        for malformed in (
            {**wrapper, "player": "$target.0"},
            {**wrapper, "effects": []},
            {**wrapper, "effects": [child, child]},
            {**wrapper, "effects": [wrapper]},
            {**wrapper, "effects": [{**child, "amount": {**child["amount"], "coefficient": 0}}]},
            {**wrapper, "extra": True},
        ):
            with self.subTest(malformed=malformed):
                self.assertIsNone(public_query_amount_shape_context(
                    (malformed,), mechanics, target_schema=node.target_schema,
                ))


class PublicQueryEffectAmountRuntimeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db, cls.mishra, cls.zimone = load_assets()
        cls.capabilities = load_default_capability_registry()

    @classmethod
    def tearDownClass(cls):
        cls.db.close()

    def session(self, seed: int, *, players: int = 4, assets=None):
        database, mishra, zimone = (self.db, self.mishra, self.zimone) if assets is None else assets
        session = make_session(
            database,
            mishra,
            zimone,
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

    def program(
        self,
        text: str,
        *,
        suffix: int,
        type_line: str = "Sorcery",
        name: str = "Generic Query Amount",
    ):
        programs = generated_programs(
            self.db,
            query_amount_record(
                text,
                suffix=suffix,
                type_line=type_line,
                name=name,
            ),
            trust_level="trusted",
            capability_registry=self.capabilities,
            capability_profile="commander_review",
        )
        candidates = [program for program in programs if program.effects]
        self.assertEqual(1, len(candidates))
        self.assertEqual("trusted", candidates[0].trust_level)
        return candidates[0]

    def spell_session(self, seed, text, *, suffix, players=4):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        directory = Path(temporary.name)
        fixture = directory / "query-spell.json"
        record = query_amount_record(text, suffix=suffix)
        fixture.write_text(json.dumps({"schema_version": 1, "cards": [_card_payload(record)], "rulings": []}),
                           encoding="utf-8")
        path = directory / "query-spell.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/scryfall-exact-lists.json", fixture], path)
        database = CardDatabase(path)
        self.addCleanup(database.close)
        loader = DeckLoader(database)
        assets = (database, loader.load(ROOT / "examples/mishra-eminent-one.txt", commander="Mishra, Eminent One"),
                  loader.load(ROOT / "examples/zimone-and-dina.txt", commander="Zimone and Dina"))
        return self.session(seed, players=players, assets=assets), self.program(text, suffix=suffix)

    @staticmethod
    def token(engine, seat: str, *, name: str, type_line: str):
        ref = engine.create_token(
            seat,
            name=name,
            characteristics={
                "type_line": type_line,
                "power": "1",
                "toughness": "1",
            },
            reason="public query amount fixture",
        )[0]
        return engine._resolve_object(seat, ref, zones={"battlefield"})

    @staticmethod
    def stack_program(
        engine,
        program,
        *,
        suffix: int,
        controller: str,
        source=None,
        targets=(),
        kind: str = "triggered_ability",
    ):
        engine.semantics.put(program)
        item = StackItem(
            stack_id=f"query-amount-{suffix}",
            ref=f"S-query-amount-{suffix}",
            kind=kind,
            controller=controller,
            label=program.label,
            source_object_id=(source.object_id if source is not None else None),
            card_object_id=(source.object_id if kind == "spell" and source is not None else None),
            semantic_key=program.key,
            targets=list(targets),
            visibility=list(engine.active_seats),
            context={
                "targets_chosen_at_creation": True,
                **(
                    {"source_logical_object_id": source.logical_object_id}
                    if source is not None
                    else {}
                ),
            },
        )
        engine.state.stack.append(item)
        return item

    def stack_printed_spell(self, engine, program, *, suffix, controller, targets=()):
        record = engine.card_db.by_oracle_id(program.oracle_id)
        card = CardInstance(
            object_id=f"query-spell-{suffix}", ref=engine._next_ref("P"),
            oracle_id=record.oracle_id, printed_name=record.name,
            owner=controller, controller=controller, zone="stack",
            zone_timestamp=engine._next_zone_timestamp(),
            known_to=list(engine.active_seats), revealed_to=list(engine.active_seats),
        )
        engine.state.cards[card.object_id] = card
        return self.stack_program(engine, program, suffix=suffix, controller=controller,
                                  source=card, targets=targets, kind="spell")

    @staticmethod
    def resolve(engine, item, program):
        engine._continue_resolution(
            stack_ref=item.ref,
            effects=[dict(effect) for effect in program.effects],
            destination=program.destination,
            note=program.notes,
        )

    def test_query_amounts_use_current_layer_five_state_and_locked_controller(self):
        session = self.session(172_003_000)
        engine = session.engine
        for index in range(3):
            self.token(
                engine,
                "A",
                name=f"A Creature {index}",
                type_line="Token Creature — Citizen",
            )
        changed = self.token(
            engine,
            "A",
            name="Layer Four Device",
            type_line="Token Artifact — Device",
        )
        engine.apply_effect(
            {"op": "add_type", "card": changed.ref, "type": "Creature"},
            actor="A",
        )
        self.assertIn("Creature", engine._effective_card_data(changed)["type_line"])
        source = self.token(
            engine,
            "A",
            name="Ability Source",
            type_line="Token Creature — Wizard",
        )
        life = self.program(
            "{T}: You gain 1 life for each creature you control.",
            suffix=172_003_001,
            type_line="Artifact Creature — Wizard",
        )
        item = self.stack_program(
            engine,
            life,
            suffix=172_003_001,
            controller="A",
            source=source,
        )
        self.token(
            engine,
            "A",
            name="Late Resolution Creature",
            type_line="Token Creature — Citizen",
        )
        engine.change_control(source.object_id, "B", reason="locked controller test")
        a_before = engine.state.players["A"].life
        self.resolve(engine, item, life)
        self.assertEqual(a_before + 5, engine.state.players["A"].life)

        b_before = engine.state.players["B"].life
        copied = self.stack_program(
            engine,
            life,
            suffix=172_003_002,
            controller="B",
            kind="copy",
        )
        self.resolve(engine, copied, life)
        self.assertEqual(b_before + 1, engine.state.players["B"].life)

        damage = self.program(
            "Generic Damage deals damage to target player or planeswalker "
            "equal to the number of creatures you control.",
            suffix=172_003_003,
            name="Generic Damage",
        )
        damage_item = self.stack_program(
            engine,
            damage,
            suffix=172_003_003,
            controller="A",
            targets=("B",),
            kind="spell",
        )
        engine.state.damage_prevention_shields.append(
            DamagePreventionShield(
                shield_id="query-amount-prevention",
                source_id="fixture:query-amount-prevention",
                controller="B",
                subject=DamageSubject(ref="B", kind="player", controller="B"),
                mode=PreventionMode.AMOUNT,
                remaining=2,
                duration=DamageModifierDuration.UNTIL_END_OF_TURN,
                created_turn_sequence=engine.state.turn_sequence,
                label="Query amount prevention fixture",
            )
        )
        b_before = engine.state.players["B"].life
        self.resolve(engine, damage_item, damage)
        self.assertEqual(b_before - 3, engine.state.players["B"].life)

    def test_zero_query_amount_and_stale_target_use_existing_target_owner(self):
        session = self.session(172_003_050, players=2)
        engine = session.engine
        target = engine.state.cards[
            engine.state.players["B"].zones["library"][-1]
        ]
        engine.move_card(
            target.object_id,
            "battlefield",
            controller="B",
            log=False,
        )
        target.annotations["object_characteristics"] = {
            "type_line": "Creature — Citizen",
            "power": "2",
            "toughness": "2",
        }
        target.attacking = "A"
        program = self.program(
            "Generic Damage deals damage to target attacking creature equal to the "
            "number of artifacts you control.",
            suffix=172_003_051,
            name="Generic Damage",
        )
        zero = self.stack_program(
            engine,
            program,
            suffix=172_003_051,
            controller="A",
            targets=(target.ref,),
            kind="spell",
        )
        self.resolve(engine, zero, program)
        self.assertEqual(0, target.marked_damage)

        stale = self.stack_program(
            engine,
            program,
            suffix=172_003_052,
            controller="A",
            targets=(target.ref,),
            kind="spell",
        )
        engine.move_card(target.object_id, "graveyard", log=False)
        before = authoritative_state_hash(engine.state)
        engine._begin_resolve_item(
            stale,
            [dict(effect) for effect in program.effects],
            program.destination,
            note=program.notes,
        )
        self.assertFalse(any(item.ref == stale.ref for item in engine.state.stack))
        self.assertEqual("graveyard", target.zone)
        self.assertNotEqual(before, authoritative_state_hash(engine.state))

    def test_query_amounts_delegate_to_draw_and_token_owners(self):
        session = self.session(172_003_100, players=2)
        engine = session.engine
        for index in range(2):
            self.token(
                engine,
                "A",
                name=f"Spirit {index}",
                type_line="Token Creature — Spirit",
            )
        draw = self.program(
            "Draw a card for each Spirit you control.",
            suffix=172_003_101,
        )
        draw_item = self.stack_program(
            engine,
            draw,
            suffix=172_003_101,
            controller="A",
            kind="spell",
        )
        hand_before = len(engine.state.players["A"].zones["hand"])
        self.resolve(engine, draw_item, draw)
        self.assertEqual(
            hand_before + 2,
            len(engine.state.players["A"].zones["hand"]),
        )

        for index in range(2):
            self.token(
                engine,
                "A",
                name=f"Goblin {index}",
                type_line="Token Creature — Goblin",
            )
        tokens = self.program(
            "Create X 1/1 red Goblin creature tokens, where X is the "
            "number of Goblins you control.",
            suffix=172_003_102,
        )
        token_item = self.stack_program(
            engine,
            tokens,
            suffix=172_003_102,
            controller="A",
            kind="spell",
        )
        before = sum(
            card.zone == "battlefield"
            and card.controller == "A"
            and "goblin" in engine._type_parts(
                engine._effective_card_data(card)["type_line"]
            )[1]
            for card in engine.state.cards.values()
        )
        self.resolve(engine, token_item, tokens)
        after = sum(
            card.zone == "battlefield"
            and card.controller == "A"
            and "goblin" in engine._type_parts(
                engine._effective_card_data(card)["type_line"]
            )[1]
            for card in engine.state.cards.values()
        )
        self.assertEqual(before + 2, after)

        replacement_source = next(
            card
            for card in engine.state.cards.values()
            if card.owner == "A"
            and card.printed_name == "Stridehangar Automaton"
        )
        engine.move_card(
            replacement_source.object_id,
            "battlefield",
            controller="A",
            log=False,
        )
        artifact_tokens = self.program(
            "Create X 1/1 colorless Thopter artifact creature tokens, where "
            "X is the number of artifacts you control.",
            suffix=172_003_103,
        )
        artifact_item = self.stack_program(
            engine,
            artifact_tokens,
            suffix=172_003_103,
            controller="A",
            kind="spell",
        )
        thopters_before = sum(
            card.zone == "battlefield" and card.printed_name == "Thopter Token"
            for card in engine.state.cards.values()
        )
        self.resolve(engine, artifact_item, artifact_tokens)
        thopters_after = sum(
            card.zone == "battlefield" and card.printed_name == "Thopter Token"
            for card in engine.state.cards.values()
        )
        self.assertEqual(thopters_before + 2, thopters_after)
        event = next(
            event
            for event in reversed(engine.state.events)
            if event.code == "token.create"
        )
        self.assertEqual(1, event.details["base_quantity"])
        self.assertEqual(1, event.details["replacement_count"])

    def test_query_scaled_characteristics_use_resolution_state_and_cleanup(self):
        session, program = self.spell_session(
            172_003_150,
            "Target creature gains vigilance and gets +2/+1 until end of "
            "turn for each creature you control.",
            suffix=172_003_151,
            players=2,
        )
        engine = session.engine
        target = self.token(
            engine,
            "B",
            name="Query Characteristic Target",
            type_line="Token Creature — Citizen",
        )
        for index in range(2):
            self.token(
                engine,
                "A",
                name=f"Query Characteristic Counter {index}",
                type_line="Token Creature — Citizen",
            )
        changed = self.token(
            engine,
            "A",
            name="Query Characteristic Device",
            type_line="Token Artifact — Device",
        )
        engine.apply_effect(
            {"op": "add_type", "card": changed.ref, "type": "Creature"},
            actor="A",
        )
        item = self.stack_printed_spell(
            engine,
            program,
            suffix=172_003_151,
            controller="A",
            targets=(target.ref,),
        )
        self.token(
            engine,
            "A",
            name="Late Query Characteristic Creature",
            type_line="Token Creature — Citizen",
        )

        engine._begin_resolve_item(
            item,
            [dict(effect) for effect in program.effects],
            program.destination,
            note=program.notes,
        )

        self.assertEqual(9, engine._numeric_stat(target.object_id, "power"))
        self.assertEqual(5, engine._numeric_stat(target.object_id, "toughness"))
        self.assertIn("vigilance", engine._combat_keywords(target))
        self.assertGreater(expire_end_of_turn_continuous_effects(engine.state), 0)
        self.assertEqual(1, engine._numeric_stat(target.object_id, "power"))
        self.assertEqual(1, engine._numeric_stat(target.object_id, "toughness"))
        self.assertNotIn("vigilance", engine._combat_keywords(target))

        stale = self.stack_printed_spell(
            engine,
            program,
            suffix=172_003_152,
            controller="A",
            targets=(target.ref,),
        )
        engine.move_card(target.object_id, "graveyard", log=False)
        engine.move_card(
            target.object_id,
            "battlefield",
            controller="B",
            log=False,
        )
        continuous_before = list(engine.state.continuous_effects or ())
        engine._begin_resolve_item(
            stale,
            [dict(effect) for effect in program.effects],
            program.destination,
            note=program.notes,
        )
        self.assertEqual(continuous_before, engine.state.continuous_effects)
        self.assertEqual(1, engine._numeric_stat(target.object_id, "power"))

    def test_query_amounts_trigger_uses_normalized_event_and_apnap_owner(self):
        session = self.session(172_003_200)
        engine = session.engine
        record = replace(
            self.db.lookup("Boon Reflection"),
            oracle_id="00000000-0000-4000-8000-000172003200",
            name="Generic End Step Query",
            oracle_text=(
                "At the beginning of your end step, you lose 2 life for each "
                "card in your hand."
            ),
        )
        from unittest.mock import patch
        by_oracle_id = self.db.by_oracle_id
        self.enterContext(patch.object(self.db, 'by_oracle_id', side_effect=lambda identity:
            record if identity == record.oracle_id else by_oracle_id(identity)))
        result = register_generated_programs(
            self.db,
            engine.semantics,
            (record,),
            trust_level="provisional",
            capability_registry=self.capabilities,
            capability_profile="commander_review",
            promote_exact_runtime_handlers=True,
            promote_exact_trigger_programs=True,
            promote_exact_effect_programs=True,
            promote_exact_capability_declarations=True,
        )
        self.assertGreaterEqual(result["exact_programs_promoted"], 1)
        source = CardInstance(
            object_id="fixture:query-amount-trigger",
            ref="query-amount-trigger",
            oracle_id=record.oracle_id,
            printed_name=record.name,
            owner="A",
            controller="A",
            zone="battlefield",
            zone_timestamp=engine._next_zone_timestamp(),
            known_to=list(engine.seats),
            revealed_to=list(engine.seats),
        )
        engine.state.cards[source.object_id] = source
        engine.state.players["A"].zones["battlefield"].append(source.object_id)
        items = collect_trigger_items(
            engine,
            "step.begin",
            {"phase": "ending", "step": "end_step", "player": "A"},
        )
        matching = [
            item
            for item in items
            if item.source_object_id == source.object_id
            and item.context.get("event") == "step.begin"
        ]
        self.assertEqual(1, len(matching))
        enqueue_trigger_batch(engine, matching)
        self.assertEqual(
            ["A", "B", "C", "D"],
            list(engine.state.pending_trigger_batches[0].apnap_order),
        )
        engine._stabilize()
        item = engine.state.stack[-1]
        program = engine.semantics.get(item.semantic_key)
        self.assertIsNotNone(program)
        hand_count = len(engine.state.players["A"].zones["hand"])
        life_before = engine.state.players["A"].life
        self.resolve(engine, item, program)
        self.assertEqual(
            life_before - 2 * hand_count,
            engine.state.players["A"].life,
        )

    def test_query_amounts_life_use_existing_replacement_owner(self):
        session = self.session(172_003_250, players=2)
        engine = session.engine
        record = self.db.lookup("Boon Reflection")
        register_generated_programs(
            self.db,
            engine.semantics,
            (record,),
            trust_level="provisional",
            capability_registry=self.capabilities,
            capability_profile="commander_review",
            promote_exact_runtime_handlers=True,
            promote_exact_trigger_programs=True,
            promote_exact_effect_programs=True,
            promote_exact_capability_declarations=True,
        )
        source = CardInstance(
            object_id="fixture:query-amount-life-replacement",
            ref="query-amount-life-replacement",
            oracle_id=record.oracle_id,
            printed_name=record.name,
            owner="A",
            controller="A",
            zone="battlefield",
            zone_timestamp=engine._next_zone_timestamp(),
            known_to=list(engine.seats),
            revealed_to=list(engine.seats),
        )
        engine.state.cards[source.object_id] = source
        engine.state.players["A"].zones["battlefield"].append(source.object_id)
        for index in range(2):
            self.token(
                engine,
                "A",
                name=f"Life Creature {index}",
                type_line="Token Creature — Citizen",
            )
        program = self.program(
            "You gain 1 life for each creature you control.",
            suffix=172_003_251,
        )
        item = self.stack_program(
            engine,
            program,
            suffix=172_003_251,
            controller="A",
            kind="spell",
        )
        life_before = engine.state.players["A"].life
        self.resolve(engine, item, program)
        self.assertEqual(life_before + 4, engine.state.players["A"].life)
        self.assertTrue(
            any(
                event.code == "replacement.apply"
                and "life.gain.multiplier" in str(event.details.get("effect_id"))
                for event in engine.state.events
            )
        )

    def test_query_amount_four_player_projection_save_load_and_replay(self):
        session, program = self.spell_session(
            172_004_000,
            "You gain 2 life for each card in your hand.",
            suffix=172_004_001,
        )
        engine = session.engine
        database = engine.card_db
        item = self.stack_printed_spell(
            engine,
            program,
            suffix=172_004_001,
            controller="A",
        )
        hand_refs = {
            engine.state.cards[object_id].ref
            for object_id in engine.state.players["A"].zones["hand"]
        }
        projected = json.dumps(
            StateProjector(database, engine.state)._snapshot("pilot:B")
        )
        self.assertTrue(all(ref not in projected for ref in hand_refs))
        expected_gain = 2 * len(hand_refs)
        life_before = engine.state.players["A"].life
        engine.state.active_player = "A"
        engine.state.started = True
        engine.state.phase = "precombat_main"
        engine.state.step = "main"
        engine._grant_priority("A")
        engine._issue_priority("A")
        session.initial_checkpoint = checkpoint_envelope(engine.state)
        session.commands.clear()
        session.decisions.clear()

        for _ in range(20):
            if not engine.state.stack:
                break
            principals = session.pending_principals()
            self.assertTrue(principals)
            result = session.act(principals[0], {"action_id": "pass"})
            self.assertTrue(result.ok, result.summary)
        self.assertFalse(engine.state.stack)
        self.assertEqual(
            life_before + expected_gain,
            engine.state.players["A"].life,
        )
        projected = json.dumps(
            StateProjector(database, engine.state)._snapshot("pilot:B")
        )
        self.assertTrue(all(ref not in projected for ref in hand_refs))

        expected_hash = authoritative_state_hash(engine.state)
        with tempfile.TemporaryDirectory() as temporary:
            record_dir = Path(temporary) / "public-query-amount-record"
            session.save(record_dir)
            loaded = load_record_state(record_dir)
            replay = replay_record(record_dir, database, verify=True)
        self.assertEqual(expected_hash, authoritative_state_hash(loaded))
        self.assertTrue(replay["ok"], replay)
        self.assertEqual(expected_hash, replay["final_state_hash"])

    def test_public_query_amount_resolver_mutant_is_killed(self):
        def assert_runtime() -> None:
            session = self.session(172_005_000, players=2)
            engine = session.engine
            for index in range(3):
                self.token(
                    engine,
                    "A",
                    name=f"Mutation Creature {index}",
                    type_line="Token Creature — Citizen",
                )
            program = self.program(
                "You gain 1 life for each creature you control.",
                suffix=172_005_001,
            )
            item = self.stack_program(
                engine,
                program,
                suffix=172_005_001,
                controller="A",
            )
            before = engine.state.players["A"].life
            self.resolve(engine, item, program)
            self.assertEqual(before + 3, engine.state.players["A"].life)

        assert_runtime()
        with mock.patch(
            "quorune.semantic_runtime.values.resolve_public_query_amount",
            return_value=1,
        ):
            with self.assertRaises(AssertionError):
                assert_runtime()

        session = self.session(172_005_002, players=2)
        engine = session.engine
        malformed_program = self.program(
            "You gain 1 life for each creature you control.",
            suffix=172_005_003,
        )
        effect = dict(malformed_program.effects[0])
        effect["delta"] = {**effect["delta"], "coefficient": 0}
        item = self.stack_program(
            engine,
            malformed_program,
            suffix=172_005_003,
            controller="A",
        )
        before = authoritative_state_hash(engine.state)
        with self.assertRaises(SemanticNodeError):
            resolve_semantic_value(engine, effect, item)
        self.assertEqual(before, authoritative_state_hash(engine.state))


class PublicQueryCharacteristicActionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        cls.db = focused_query_characteristic_database(cls.temporary.name)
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
            players=4,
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

    def add_permanent(
        self,
        engine,
        *,
        seat: str,
        name: str,
        ref: str,
    ) -> CardInstance:
        record = self.db.lookup(name)
        card = CardInstance(
            object_id=f"fixture:{ref}",
            ref=ref,
            oracle_id=record.oracle_id,
            printed_name=record.name,
            owner=seat,
            controller=seat,
            zone="battlefield",
            zone_timestamp=engine._next_zone_timestamp(),
            known_to=list(engine.seats),
            revealed_to=list(engine.seats),
        )
        engine.state.cards[card.object_id] = card
        engine.state.players[seat].zones["battlefield"].append(card.object_id)
        return card

    @staticmethod
    def resolve_priority(session) -> None:
        for _ in range(20):
            if not session.engine.state.stack:
                return
            principals = session.pending_principals()
            if not principals:
                session.engine.pump()
                principals = session.pending_principals()
            assert principals
            result = session.act(principals[0], {"action_id": "pass"})
            assert result.ok, result.summary
        raise AssertionError("Query-scaled activation did not resolve")

    def test_trusted_query_scaled_activation_uses_real_action_path_and_replays(self):
        session = self.session(172_006_000)
        engine = session.engine
        source = self.add_permanent(
            engine,
            seat="A",
            name="Query-Scaled Mentor Fixture",
            ref="query-scaled-source",
        )
        target = self.add_permanent(
            engine,
            seat="A",
            name="Elves of Deep Shadow",
            ref="query-scaled-target",
        )
        opponent = self.add_permanent(
            engine,
            seat="B",
            name="Elves of Deep Shadow",
            ref="query-scaled-opponent",
        )
        record = self.db.lookup("Query-Scaled Mentor Fixture")
        registration = register_generated_programs(
            self.db,
            engine.semantics,
            (record,),
            trust_level="trusted",
            capability_registry=self.capabilities,
            capability_profile="commander_review",
            promote_exact_runtime_handlers=True,
            promote_exact_trigger_programs=True,
            promote_exact_effect_programs=True,
            promote_exact_capability_declarations=True,
        )
        self.assertGreaterEqual(registration["programs_generated"], 1)
        self.assertTrue(
            all(
                engine.semantic_program_is_current_trusted(program)
                for program in engine.semantics.programs_for_oracle(
                    record.oracle_id
                )
            )
        )
        engine.state.players["A"].mana_pool["C"] = 1
        engine.state.active_player = "A"
        engine.state.started = True
        engine.state.phase = "precombat_main"
        engine.state.step = "main"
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
        self.assertIn(source.ref, legal_refs)
        self.assertIn(target.ref, legal_refs)
        self.assertNotIn(opponent.ref, legal_refs)
        for seat in ("B", "C", "D"):
            self.assertIsNone(
                session.packet(f"pilot:{seat}", full=True)["decision"]
            )

        before_rejection = authoritative_state_hash(engine.state)
        rejected = session.act(
            "pilot:A",
            {"action_id": action_id, "targets": [opponent.ref]},
        )
        self.assertFalse(rejected.ok)
        self.assertEqual(before_rejection, authoritative_state_hash(engine.state))
        self.assertEqual(1, engine.state.players["A"].mana_pool["C"])

        session.initial_checkpoint = checkpoint_envelope(engine.state)
        session.commands.clear()
        session.decisions.clear()
        activated = session.act(
            "pilot:A",
            {
                "action_id": action_id,
                "targets": [target.ref],
                "pay": "auto",
            },
        )
        self.assertTrue(activated.ok, activated.summary)
        self.resolve_priority(session)
        self.assertEqual(3, engine._numeric_stat(target.object_id, "power"))
        self.assertEqual(3, engine._numeric_stat(target.object_id, "toughness"))
        self.assertIn("vigilance", engine._combat_keywords(target))
        expected_hash = authoritative_state_hash(engine.state)
        with tempfile.TemporaryDirectory() as temporary:
            record_dir = Path(temporary) / "query-scaled-action"
            session.save(record_dir)
            replay = replay_record(record_dir, self.db, verify=True)
        self.assertTrue(replay["ok"], replay)
        self.assertEqual(expected_hash, replay["final_state_hash"])
        self.assertGreater(expire_end_of_turn_continuous_effects(engine.state), 0)
        self.assertEqual(1, engine._numeric_stat(target.object_id, "power"))
        self.assertEqual(1, engine._numeric_stat(target.object_id, "toughness"))
        self.assertNotIn("vigilance", engine._combat_keywords(target))


class PublicCollectionQuantityActionTests(unittest.TestCase):
    """Real offered commands with canonical exact promotion, never trust mocks."""

    from test_linked_exile_return import LinkedExileReturnActionTests as _helpers
    session = _helpers.session
    add = _helpers.add
    seal = _helpers.seal
    cast = _helpers.cast
    finish = _helpers.finish
    replay = _helpers.replay

    @classmethod
    def setUpClass(cls):
        from quorune.deck import DeckDefinition, DeckEntry
        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / "collection-quantity.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/linked-exile-return-cards.json",
                                ROOT / "tests/fixtures/public-collection-quantity-cards.json"], path)
        cls.db = CardDatabase(path)
        cls.deck = DeckDefinition("Generic collection", [DeckEntry("Generic Blink Commander", 1, "commander"),
            DeckEntry("Generic Blink Plains", 15)], ["Generic Blink Commander"])

    @classmethod
    def tearDownClass(cls):
        cls.db.close()
        cls.temporary.cleanup()

    def register(self, session):
        register_generated_programs(
            self.db, session.engine.semantics,
            tuple(card for card in self.db.iter_cards() if card.oracle_text),
            trust_level="provisional", capability_registry=load_default_capability_registry(),
            capability_profile="commander_review", promote_exact_runtime_handlers=True,
            promote_exact_trigger_programs=True, promote_exact_effect_programs=True,
            promote_exact_capability_declarations=True,
        )
        for name in ("Generic Collection Maximum Draw", "Generic Collection Domain Definition", "Generic Collection Pair Definition", "Generic Collection Self Modifier", "Generic Collection Card Type Draw"):
            programs = session.engine.semantics.programs_for_oracle(self.db.lookup(name).oracle_id)
            self.assertTrue(programs)
            self.assertTrue(all(session.engine.semantic_program_is_current_trusted(program) for program in programs))

    def test_trusted_collection_draw_activation_characteristics_privacy_and_replay(self):
        session = self.session(24900601)
        self.register(session)
        definition = self.add(session, "Generic Collection Domain Definition", "DOMAIN", zone="battlefield")
        self.add(session, "Generic Blink Plains", "PLAIN", zone="battlefield")
        self.add(session, "Generic Collection Dual Land", "DUAL", zone="battlefield")
        self.add(session, "Generic Collection Body", "BODY", zone="battlefield")
        self.add(session, "Generic Collection Body", "GRAVE", zone="graveyard")
        self.add(session, "Generic Collection Body", "GRAVE_B", owner="B", zone="graveyard")
        paired = self.add(session, "Generic Collection Pair Definition", "PAIRED", zone="battlefield")
        modifier = self.add(session, "Generic Collection Self Modifier", "MODIFIER", zone="battlefield")
        activation = self.add(session, "Generic Collection Card Type Draw", "DRAW_SOURCE", zone="battlefield")
        spell = self.add(session, "Generic Collection Maximum Draw", "MAX_DRAW")
        self.seal(session)
        self.assertEqual(3, session.engine._numeric_stat(definition.object_id, "power"))
        self.assertEqual((4, 5), (session.engine._numeric_stat(modifier.object_id, "power"), session.engine._numeric_stat(modifier.object_id, "toughness")))
        self.assertEqual((2, 3), (session.engine._numeric_stat(paired.object_id, "power"), session.engine._numeric_stat(paired.object_id, "toughness")))
        before = len(session.state.players["A"].zones["hand"])
        self.cast(session, spell, [])
        self.finish(session)
        self.assertEqual(before + 4, len(session.state.players["A"].zones["hand"]))
        self.assertEqual((3, 4), (session.engine._numeric_stat(paired.object_id, "power"), session.engine._numeric_stat(paired.object_id, "toughness")))
        drawn = session.state.cards[session.state.players["A"].zones["hand"][-1]]
        for seat in "BCD":
            self.assertNotIn(drawn.ref, json.dumps(session.packet(f"pilot:{seat}", full=True)))
        decision = session.packet("pilot:A", full=True)["decision"]
        action = next(value for value in decision["ctx"]["legal"]["actions"]
                      if value.get("source") == activation.ref and value["id"].startswith("activate:"))
        before = len(session.state.players["A"].zones["hand"])
        result = session.act("pilot:A", {"action_id": action["id"], "pay": "auto"})
        self.assertTrue(result.ok, result.summary)
        self.finish(session)
        self.assertEqual(before + 3, len(session.state.players["A"].zones["hand"]))
        self.replay(session)

    def test_trusted_domain_resolution_reads_current_membership_and_rolls_back_bad_target(self):
        session = self.session(24900602)
        self.register(session)
        self.add(session, "Generic Blink Plains", "PLAIN", zone="battlefield")
        dual = self.add(session, "Generic Collection Dual Land", "DUAL", zone="battlefield")
        damage = self.add(session, "Generic Collection Domain Damage", "DOMAIN_DAMAGE")
        returning = self.add(session, "Generic Collection Land Return", "RETURN")
        definition = self.add(session, "Generic Collection Domain Definition", "DOMAIN", zone="battlefield")
        self.seal(session)
        before_life = session.state.players["B"].life
        decision = session.packet("pilot:A", full=True)["decision"]
        action = next(value for value in decision["ctx"]["legal"]["actions"] if value["id"] == "cast:" + damage.ref)
        before_hash = authoritative_state_hash(session.state)
        rejected = session.act("pilot:A", {"action_id": action["id"], "targets": ["missing-object"], "pay": "auto"})
        self.assertFalse(rejected.ok)
        self.assertEqual(before_hash, authoritative_state_hash(session.state))
        self.cast(session, damage, ["B"])
        self.cast(session, returning, [dual.ref])
        self.finish(session)
        self.assertEqual("hand", session.state.cards[dual.object_id].zone)
        self.assertEqual(1, session.engine._numeric_stat(definition.object_id, "power"))
        self.assertEqual(before_life - 1, session.state.players["B"].life)
        self.replay(session)

    def test_trusted_domain_tokens_and_chroma_cost_symbols_resolve_and_replay(self):
        session = self.session(24900603)
        self.register(session)
        self.add(session, "Generic Blink Plains", "PLAIN", zone="battlefield")
        self.add(session, "Generic Collection Dual Land", "DUAL", zone="battlefield")
        self.add(session, "Generic Collection Chroma Body", "HYBRID", zone="battlefield")
        token_spell = self.add(session, "Generic Collection Domain Tokens", "TOKENS")
        life_spell = self.add(session, "Generic Collection Chroma Life", "CHROMA")
        self.seal(session)
        before_life = session.state.players["A"].life
        self.cast(session, token_spell, [])
        self.finish(session)
        tokens = [card for card in session.state.cards.values()
                  if card.is_token and card.zone == "battlefield"]
        self.assertEqual(3, len(tokens), "Three basic types, not two lands")
        self.assertTrue(all(card.controller == "A" for card in tokens))
        self.assertTrue(all(session.engine._numeric_stat(card.object_id, "power") == 1
                            and session.engine._numeric_stat(card.object_id, "toughness") == 1
                            for card in tokens))
        self.cast(session, life_spell, [])
        self.finish(session)
        self.assertEqual(before_life + 3, session.state.players["A"].life,
                         "Three red hybrid symbols, not colors or mana value")
        self.replay(session)


class OptionalPublicCountTriggerNativeTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / "optional-public-count.sqlite3"
        build_fixture_database(
            [ROOT / "tests/fixtures" / name for name in (
                "bound-effect-program-cards.json",
                "life-gain-prohibition-cards.json",
                "public-query-action-cards.json",
                "shared-creature-type-cards.json",
            )],
            path,
        )
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(
            "Optional public counts",
            [DeckEntry("Generic Bound Commander", 1, "commander"), DeckEntry("Generic Bound Plains", 14)],
            ["Generic Bound Commander"],
        )

    def choose_optional_result(self, session, choice):
        decision = self.resolve(session)
        self.assertEqual("semantic.choice", decision.kind)
        self.assertEqual(["A"], decision.actors)
        command = {"action_id": "choose", "choice": choice}
        before = authoritative_state_hash(session.state)
        self.assertFalse(session.act("pilot:D", command).ok)
        self.assertEqual(before, authoritative_state_hash(session.state))
        accepted = session.act("pilot:A", command)
        self.assertTrue(accepted.ok, accepted.summary)

    def test_original_optional_damage_reads_live_count_and_keeps_departed_source(self):
        session = self.session(172_003_010)
        engine = session.engine
        source = self.add(engine, "Munitions Expert", zone="hand")
        self.add(engine, "Goblin Piker")
        target = self.add(engine, "Grizzly Bears", seat="B")
        shock = self.add(engine, "Shock", seat="B", zone="hand")
        private = self.add(engine, "Walking Corpse", seat="D", zone="hand")
        self.assert_closed(session, source)
        self.assert_closed(session, shock)
        self.prepare(session, mana={"B": 1, "R": 1})
        session.state.players["B"].mana_pool["R"] = 1
        self.checkpoint(session)

        self.cast(session, "A", source)
        self.target(session, "A", [target.ref])
        self.assertEqual([target.ref], session.state.stack[-1].targets)
        original = session.state.cards[source.object_id].logical_object_id
        self.cast(session, "B", shock, [source.ref])
        self.resolve_top(session)
        self.assertEqual("graveyard", session.state.cards[source.object_id].zone)
        self.assertEqual(0, session.state.cards[target.object_id].marked_damage)
        with mock.patch.object(engine, "_dispatch_semantic_event", wraps=engine._dispatch_semantic_event) as dispatch:
            self.choose_optional_result(session, "apply")
            self.assertIsNone(self.resolve(session))
            events = [call.args[1] for call in dispatch.call_args_list
                      if len(call.args) >= 2 and call.args[0] == "damage.dealt"]
        self.assertEqual(1, len(events))
        self.assertEqual(original, events[0]["source_logical_object_id"])
        self.assertEqual("battlefield", session.state.cards[target.object_id].zone)
        self.assertEqual(1, session.state.cards[target.object_id].marked_damage)
        self.assertNotIn(private.ref, json.dumps(session.packet("pilot:A", full=True)))
        self.replay(session)

    def test_original_cycling_optional_count_accepts_zero_and_decline_before_draw(self):
        for apply_zero in (False, True):
            with self.subTest(apply_zero=apply_zero):
                session = self.session(172_003_020 + int(apply_zero))
                source = self.add(session.engine, "Gempalm Polluter", zone="hand")
                if not apply_zero:
                    self.add(session.engine, "Walking Corpse", seat="C")
                self.assert_closed(session, source)
                self.prepare(session, mana={"B": 2})
                self.checkpoint(session)
                starting_life = session.state.players["B"].life
                before_draws = len(session.state.players["A"].draw_history)
                offers = session.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
                offered = next(row for row in offers if row["id"].startswith("activate:" + source.ref + ":"))
                cycled = session.act("pilot:A", {"action_id": offered["id"], "pay": "auto"})
                self.assertTrue(cycled.ok, cycled.summary)
                self.assertEqual("graveyard", session.state.cards[source.object_id].zone)
                self.target(session, "A", ["B"])
                self.assertEqual(2, len(session.state.stack))
                self.choose_optional_result(session, "apply" if apply_zero else "decline")
                self.assertEqual(before_draws, len(session.state.players["A"].draw_history))
                self.assertIsNone(self.resolve(session))
                self.assertEqual(before_draws + 1, len(session.state.players["A"].draw_history))
                self.assertEqual(starting_life, session.state.players["B"].life)
                self.replay(session)


class PrefixedCountTokenNativeTests(InheritedNativeFixture, unittest.TestCase):
    NAME = "Brass's Bounty"

    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        folder = Path(cls.temporary.name)
        source = ROOT / "tests" / "fixtures"
        files = [source / "public-collection-quantity-cards.json"]
        support = {
            "bound-effect-program-cards.json": {"Generic Bound Plains", "Generic Bound Growth", "Putrid Goblin", "Unsummon"},
            "fixed-created-token-haste-cards.json": {"Island"},
            "attacking-token-result-cards.json": {"Parallel Lives"},
            "source-attack-alone-cards.json": {"Isamaru, Hound of Konda"},
        }
        for filename, names in support.items():
            doc = json.loads((source / filename).read_bytes())
            doc["cards"] = [row for row in doc["cards"] if row["name"] in names]
            assert names == {row["name"] for row in doc["cards"]}, filename
            oracle_ids = {row["oracle_id"] for row in doc["cards"]}
            doc["rulings"] = [row for row in doc.get("rulings", ()) if row["oracle_id"] in oracle_ids]
            path = folder / filename
            path.write_text(json.dumps(doc), encoding="utf-8")
            files.append(path)
        db = folder / "prefixed-token-count.sqlite3"
        build_fixture_database(files, db)
        cls.db = CardDatabase(db)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Prefixed token count", [
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], ["Isamaru, Hound of Konda"])

    @staticmethod
    def treasures(game):
        return tuple(card for card in game.state.cards.values()
                     if card.is_token and card.zone == "battlefield" and card.printed_name == "Treasure Token")

    def begin(self, game, source):
        self.assert_closed(game, source)
        self.prepare(game, mana={"C": 6, "R": 1})
        self.checkpoint(game)
        self.cast_for(game, "A", source)
        self.assertEqual([], game.state.stack[-1].targets)

    def test_endless_ranks_rounds_the_live_controlled_zombie_count_down(self):
        # 603.2, 608.2c and 608.2h: the upkeep trigger reads the set on resolution.
        # The printed rounding clause yields one from three, regardless of ownership.
        game = self.session(7010710)
        source = self.add(game.engine, "Endless Ranks of the Dead")
        response = self.add(game.engine, "Unsummon", seat="B", zone="hand")
        self.add(game.engine, "Island", seat="B")
        zombies = [self.add(game.engine, "Putrid Goblin", ref=f"ranks-zombie-{index}") for index in range(3)]
        borrowed = self.add(game.engine, "Putrid Goblin", seat="D", ref="ranks-borrowed-zombie")
        game.engine.change_control(borrowed.object_id, "A")
        self.add(game.engine, "Putrid Goblin", seat="C", ref="ranks-opponent-zombie")
        self.add(game.engine, "Generic Bound Plains")
        self.assert_closed(game, source)
        self.assert_closed(game, response)
        # Start one turn boundary before A's upkeep with the enchantment already admitted.
        for player in game.state.players.values():
            for object_id in tuple(player.zones["hand"]):
                if object_id != response.object_id:
                    game.engine.move_card(object_id, "outside", log=False, semantic_events=False)
        game.state.config.auto_pass_empty_priority = False
        self.prepare(game, actor="D", active="D")
        game.state.last_normal_turn_player = "D"
        self.checkpoint(game)
        self.until(game, lambda current: current.state.active_player == "A"
                   and current.state.step == "upkeep" and current.state.priority_player == "A"
                   and any(item.source_object_id == source.object_id for item in current.state.stack))
        trigger, = game.state.stack
        self.assertEqual(["pilot:A"], game.pending_principals())
        passed = game.act("pilot:A", {"action_id": "pass"})
        self.assertTrue(passed.ok, passed.summary)
        self.assertEqual(["pilot:B"], game.pending_principals())
        self.assertEqual([trigger.ref], [item.ref for item in game.state.stack])
        self.cast_for(game, "B", response, [zombies[0].ref])
        self.resolve_top(game)
        self.assertEqual("hand", game.state.cards[zombies[0].object_id].zone)
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        token, = (card for card in game.state.cards.values() if card.zone == "battlefield" and card.is_token)
        self.assertEqual(("Zombie Token", "A"), (token.printed_name, token.controller))
        self.assertEqual((2, 2), (game.engine._numeric_stat(token.object_id, "power"),
                                  game.engine._numeric_stat(token.object_id, "toughness")))
        self.replay(game, load=True)

    def test_rounded_public_subtype_query_rejects_another_rounding_rule(self):
        from quorune.oracle_ir import compile_oracle_card

        record = self.db.lookup("Endless Ranks of the Dead", fuzzy=False)
        options = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        ir = compile_oracle_card(record, **options)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        for phrase in ("rounded up", "rounded down by two"):
            mutant = replace(record, oracle_text=record.oracle_text.replace("rounded down", phrase))
            self.assertNotEqual("exact", compile_oracle_card(mutant, **options).status)

    def test_actual_land_count_changes_before_one_replacement_aware_creation_batch(self):
        game = self.session(7010701)
        source = self.add(game.engine, self.NAME, zone="hand", ref="bounty-original")
        bounce = self.add(game.engine, "Generic Collection Land Return", seat="B", zone="hand")
        doubled = self.add(game.engine, "Parallel Lives", ref="bounty-token-replacement")
        own = self.add(game.engine, "Generic Bound Plains", ref="bounty-tapped-land")
        own.tapped = True
        leaving = self.add(game.engine, "Generic Bound Plains", ref="bounty-leaving-land")
        borrowed = self.add(game.engine, "Generic Collection Dual Land", seat="B", ref="bounty-borrowed-land")
        lent = self.add(game.engine, "Generic Bound Plains", ref="bounty-lent-land")
        game.engine.change_control(borrowed.object_id, "A")
        game.engine.change_control(lent.object_id, "B")
        private = self.add(game.engine, "Generic Bound Growth", seat="D", zone="hand", ref="bounty-private-card")
        for card in (bounce, doubled):
            self.assert_closed(game, card)
        game.state.players["B"].mana_pool["W"] = 1
        self.begin(game, source)
        self.cast_for(game, "B", bounce, [leaving.ref])
        self.resolve_top(game)
        self.assertEqual("hand", game.state.cards[leaving.object_id].zone)
        self.assertEqual((), self.treasures(game))
        game = self.replay(game, load=True)
        pulse = []
        dispatch = game.engine._dispatch_semantic_event

        def observe(event, context, **fields):
            if event in {"token.created", "tokens.created"}:
                pulse.append((event, context.copy(), len(self.treasures(game))))
            return dispatch(event, context, **fields)

        with mock.patch.object(game.engine, "_dispatch_semantic_event", side_effect=observe):
            self.assertIsNone(self.resolve(game))
        tokens = self.treasures(game)
        self.assertEqual(4, len(tokens))
        self.assertEqual({"A"}, {token.controller for token in tokens})
        self.assertTrue(all("artifact" in game.engine._type_parts(game.engine._effective_card_data(token)["type_line"])[0]
                            for token in tokens))
        created, = (context for event, context, _count in pulse if event == "tokens.created")
        self.assertEqual(("A", 4, 0), (created["creator"], created["quantity"], created["creature_quantity"]))
        self.assertEqual(5, len(pulse))
        self.assertTrue(all(count == 4 for _event, _context, count in pulse))
        batch, = (event for event in game.state.events if event.code == "token.create")
        self.assertEqual((2, 2), (batch.details["base_quantity"], batch.details["replacement_count"]))
        self.assertEqual({card.ref for card in tokens}, set(batch.details["objects"]))
        self.assertNotIn(private.ref, json.dumps(game.packet("pilot:A", full=True)))
        self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
        self.replay(game, load=True)

    def test_actual_zero_controlled_lands_have_no_token_or_creation_event(self):
        game = self.session(7010702)
        source = self.add(game.engine, self.NAME, zone="hand")
        self.add(game.engine, "Generic Bound Plains", seat="B")
        doubled = self.add(game.engine, "Parallel Lives")
        self.assert_closed(game, doubled)
        self.begin(game, source)
        with mock.patch.object(game.engine, "_dispatch_semantic_event", wraps=game.engine._dispatch_semantic_event) as dispatch:
            self.assertIsNone(self.resolve(game))
        self.assertFalse(self.treasures(game))
        self.assertTrue({"token.created", "tokens.created", "artifact.enter"}.isdisjoint(
            call.args[0] for call in dispatch.call_args_list))
        journal, = (event for event in game.state.events if event.code == "token.create")
        self.assertEqual((0, []), (journal.details["base_quantity"], journal.details["objects"]))
        self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
        self.replay(game, load=True)

    def test_prefix_reuses_the_suffix_amount_definition_and_unsupported_boundaries(self):
        from quorune.oracle_ir import compile_oracle_card
        from test_granted_skulk import record

        front = record("For each land you control, create a Treasure token.", "Sorcery")
        suffix = replace(front, oracle_text="Create a Treasure token for each land you control.")
        prefixed, suffixed = (compile_oracle_card(card, capability_registry=self.registry, capability_profile="commander_review")
                             for card in (front, suffix))
        for ir in (prefixed, suffixed):
            self.assertEqual("exact", ir.status, ir.material_residuals)
            self.assertIsNone(ir.faces[0].nodes[0].target_schema)
        a, b = (ir.faces[0].nodes[0] for ir in (prefixed, suffixed))
        self.assertEqual(a.effects, b.effects)
        self.assertEqual(a.capability_dependencies, b.capability_dependencies)
        self.assertEqual((0, len(front.oracle_text)), (a.span.start, a.span.end))
        for text in ("For each land in an opponent's hand, create a Treasure token.",
                     "For each land you control, create an undefined flying Treasure token.",
                     "For each land you control, create a Treasure token. Rewrite the library."):
            altered = compile_oracle_card(replace(front, oracle_text=text), capability_registry=self.registry)
            self.assertNotEqual("exact", altered.status)


if __name__ == "__main__":
    unittest.main()


class _CastCountWitnessCatalog(_NoRulingsDatabase):
    def __init__(self, *records):
        leader = query_amount_record(
            "", suffix=356600004, name="Synthetic Quarry Speaker",
            type_line="Legendary Creature — Construct",
        )
        self.leader = replace(
            leader, oracle_id="fixture:quarry-speaker", mana_cost="{W}", mana_value=1,
            toughness="6", colors=("W",), color_identity=("W",),
        )
        self.land = replace(
            self.leader, oracle_id="fixture:quarry-ground", name="Synthetic Quarry Ground",
            type_line="Basic Land — Plains", mana_cost="", mana_value=0,
            colors=(), power=None, toughness=None, produced_mana=("W",),
        )
        self.records = (self.leader, self.land, *records)

    def lookup(self, name, *, fuzzy=True):
        folded = name.casefold()
        return next(card for card in self.records if card.name.casefold() == folded)

    def by_oracle_id(self, oracle_id):
        return next(card for card in self.records if card.oracle_id == oracle_id)

    def require_oracle_id(self, oracle_id):
        self.by_oracle_id(oracle_id)

    def metadata(self):
        return {"test_catalog": "original-synthetic-quarry-v1"}


class ControllerEndStepCastCountTokenTests(unittest.TestCase):
    register_fixture_cards_on_add = True
    session = InheritedNativeFixture.session
    add = InheritedNativeFixture.add
    prepare = InheritedNativeFixture.prepare
    cast_for = InheritedNativeFixture.cast_for
    action = InheritedNativeFixture.action
    priority = InheritedNativeFixture.priority
    checkpoint = InheritedNativeFixture.checkpoint
    until = InheritedNativeFixture.until
    resolve = InheritedNativeFixture.resolve
    replay = InheritedNativeFixture.replay
    assert_closed = InheritedNativeFixture.assert_closed
    text = (
        "At the beginning of your end step, create a 2/3 red Lizard creature token with haste "
        "for each spell you've cast this turn."
    )
    named_prefix_text = (
        "At the beginning of your end step, for each spell you've cast this turn, "
        "create a 2/3 red Lizard creature token with haste named Ember Newt."
    )

    def test_full_token_definition_and_controller_cast_history_lower_together(self):
        from quorune.oracle_ir import compile_oracle_card
        from quorune.scalar_effect_amount_model import ScalarAmountOrigin, ScalarEffectAmountSpec

        registry = load_default_capability_registry()

        def compile_text(text):
            record = query_amount_record(text, suffix=356600001, name="Synthetic Sundown Kiln", type_line="Enchantment")
            return compile_oracle_card(record, capability_registry=registry, capability_profile="commander_review")

        for text, expected_name in ((self.text, "Lizard Token"), (self.named_prefix_text, "Ember Newt")):
            with self.subTest(token_name=expected_name):
                ir = compile_text(text)
                self.assertEqual("exact", ir.status, ir.material_residuals)
                node, = ir.faces[0].nodes
                effect, = node.effects
                self.assertEqual(("step.begin", None, "$controller"), (node.event, node.target_schema, effect["controller"]))
                self.assertEqual("create_token", effect["op"])
                self.assertEqual(expected_name, effect["name"])
                self.assertEqual(["R"], effect["characteristics"]["colors"])
                self.assertEqual(("2", "3", ["Haste"]), tuple(effect["characteristics"][key] for key in ("power", "toughness", "keywords")))
                quantity = ScalarEffectAmountSpec.from_dict(effect["quantity"])
                self.assertEqual((ScalarAmountOrigin.HISTORY, "spells_cast", 1),
                                 (quantity.origin, quantity.history_fact, quantity.coefficient))
        for text in (
            self.text.replace("your end step", "each end step"),
            self.text.replace("you've cast", "an opponent has cast"),
            self.text.replace("this turn.", "this turn, then draw a card."),
            self.text.replace("a 2/3", "two 2/3").replace("token with", "tokens with"),
            self.named_prefix_text.replace("you've cast", "an opponent has cast"),
            self.named_prefix_text.replace("Ember Newt.", "Ember Newt, then draw a card."),
        ):
            with self.subTest(text=text):
                self.assertNotEqual("exact", compile_text(text).status)

    def test_casts_are_counted_at_resolution_and_uncast_spell_copies_are_excluded(self):
        from quorune.rules.evidence import _capability_validation_snapshot

        source_record = query_amount_record(
            self.named_prefix_text, suffix=356600001, name="Synthetic Sundown Kiln", type_line="Enchantment",
        )
        signal = replace(
            query_amount_record("You gain 1 life.", suffix=356600002, name="Synthetic Ridge Signal", type_line="Instant"),
            mana_cost="{0}", mana_value=0,
        )
        echo = query_amount_record("Copy target instant or sorcery spell. You may choose new targets for the copy.",
                                   suffix=356600003, name="Synthetic Ridge Echo", type_line="Instant")
        self.db = _CastCountWitnessCatalog(source_record, signal, echo)
        self.deck = DeckDefinition("Original cast-count witness", [
            DeckEntry(self.db.leader.name, 1, "commander"), DeckEntry(self.db.land.name, 30),
        ], [self.db.leader.name])
        with _capability_validation_snapshot(), mock.patch(
            "quorune.semantics.BUILTIN_PACK_DIRECTORY", ROOT / "tests" / "absent-synthetic-cast-count-packs",
        ):
            self.registry = load_default_capability_registry()
            for with_casts in (False, True):
                with self.subTest(with_casts=with_casts):
                    game = self.session(356600100 + with_casts)
                    source = self.add(game.engine, source_record.name)
                    self.assert_closed(game, source)
                    if with_casts:
                        opening = self.add(game.engine, signal.name, zone="hand", ref="ridge-opening")
                        foreign = self.add(game.engine, signal.name, seat="B", zone="hand", ref="ridge-foreign")
                        response = self.add(game.engine, echo.name, zone="hand", ref="ridge-response")
                        for ref in ("ridge-land-one", "ridge-land-two"):
                            self.add(game.engine, self.db.land.name, ref=ref)
                    self.prepare(game)
                    self.checkpoint(game)
                    life = {seat: player.life for seat, player in game.state.players.items()}
                    if with_casts:
                        self.cast_for(game, "A", opening)
                        self.assertIsNone(self.resolve(game))
                    self.until(game, lambda s: s.state.step == "end_step" and any(
                        item.source_object_id == source.object_id for item in s.state.stack
                    ))
                    if with_casts:
                        self.cast_for(game, "B", foreign)
                        foreign_stack = next(item.ref for item in game.state.stack if item.card_object_id == foreign.object_id)
                        self.cast_for(game, "A", response, (foreign_stack,))
                        life["A"] += 2
                        life["B"] += 1
                    self.assertIsNone(self.resolve(game))
                    self.assertEqual(life, {seat: player.life for seat, player in game.state.players.items()})
                    tokens = [card for card in game.state.cards.values() if card.is_token]
                    self.assertEqual(2 if with_casts else 0, len(tokens))
                    for token in tokens:
                        self.assertEqual(("A", "battlefield", "Ember Newt"), (token.controller, token.zone, token.printed_name))
                        self.assertIn("haste", game.engine._combat_keywords(token))
                    self.replay(game, load=True)


class FewerCreaturesTests(unittest.TestCase):
    def test_current_membership_and_departed_seat(self):
        players = [('a', True), ('b', True), ('c', True), ('d', False), ('e', True)]
        from quorune.native_rules import native
        count = native.opponents_with_fewer_creatures
        self.assertEqual(2, count('a', players, ['a', 'a', 'b', 'c', 'c']))
        self.assertEqual(1, count('a', players, ['a', 'b', 'c', 'c']))
        self.assertEqual(0, count('a', players, ['b', 'c', 'c']))

    def test_closed_comparison(self):
        from quorune.oracle_ir import compile_oracle_card
        phrase = 'opponent who controls fewer creatures than you'
        from quorune.compiler.live_battlefield_quantities import resolution_quantity
        from dataclasses import replace
        spec = resolution_quantity(phrase, source_name='Anonymous')
        self.assertEqual(spec, type(spec).from_dict(spec.to_dict()))
        with self.assertRaises(ValueError):
            replace(spec, exclude_source=True)
        for suffix, subject in enumerate((phrase, phrase.replace('fewer', 'no more'))):
            record = query_amount_record(f'When this creature enters, draw a card for each {subject}.',
                                         suffix=1238110 + suffix, type_line='Creature — Elf Druid')
            ir = compile_oracle_card(record, capability_registry=load_default_capability_registry())
            self.assertEqual(suffix == 0, ir.status == 'exact', ir.material_residuals)

    def test_pronoun_for_each_damage_compiles_lotleth_giant_and_soulhunter_rakshasa_closed(self):
        from quorune.card_programs.adapters import _compile_best_available_card_program_from_ir
        from quorune.card_programs.binding import bind_card_program_runtime
        from quorune.oracle_ir import compile_oracle_card
        from quorune.semantics import SemanticRegistry

        registry = load_default_capability_registry()
        class NoRulings:
            def rulings(self, card): return ()
        cases = (
            (
                "Lotleth Giant",
                "Undergrowth — When this creature enters, it deals 1 damage to target opponent "
                "for each creature card in your graveyard.",
                "Creature — Zombie Giant",
            ),
            (
                "Soulhunter Rakshasa",
                "When this creature enters, if you cast it from your hand, "
                "it deals 1 damage to target opponent for each Swamp you control.",
                "Creature — Cat Demon",
            ),
        )
        for index, (name, text, type_line) in enumerate(cases):
            with self.subTest(name=name):
                record = replace(
                    query_amount_record(text, suffix=1238200 + index, type_line=type_line),
                    name=name,
                )
                ir = compile_oracle_card(record, capability_registry=registry, capability_profile="commander_review")
                self.assertEqual("exact", ir.status, ir.material_residuals)
                program = _compile_best_available_card_program_from_ir(
                    NoRulings(), record, ir, semantic_registry=SemanticRegistry(),
                    capability_registry=registry, capability_profile="commander_review",
                )
                bound = bind_card_program_runtime(program, capability_registry=registry, profile="commander_review")
                self.assertTrue(bound["strict_capability_ready"], bound["blockers"])
                node, = (a for a in program.abilities if a.event == "permanent.enter.self")
                self.assertEqual("damage", node.effects[0]["op"])
                self.assertEqual("$source", node.effects[0]["source"])
                self.assertEqual("$target.0", node.effects[0]["target"])
                self.assertEqual("public_query_effect_amount", node.effects[0]["amount"]["kind"])
