from __future__ import annotations
from quorune.rules.capabilities import read_capability_registry_document

import json
from pathlib import Path
import tempfile
import unittest
from unittest import mock

from common import keep_all, load_assets, make_session
from quorune.ability_fragments import ability_fragment_to_dict
from quorune.card_programs import bind_card_program_runtime, compile_card_program
from quorune.carddb import CardRecord
from quorune.characteristic_evaluation import evaluate_card_characteristics
from quorune.characteristic_fragments import (
    CharacteristicQuantityScope,
    CharacteristicQuantitySpec,
    PowerToughnessCalculation,
    QueryCharacteristicModifierSpec,
)
from quorune.compiler.query_characteristic_templates import (
    query_self_characteristics_handler,
)
from quorune.continuous_effects import (
    ContinuousEffect,
    ContinuousEffectDuration,
    ContinuousOperation,
    Layer,
)
from quorune.model import CardInstance
from quorune.object_predicate import ObjectQuerySpec
from quorune.oracle_ir import register_generated_programs
from quorune.record import (
    authoritative_state_hash,
    checkpoint_envelope,
    replay_record,
)
from quorune.rules.capabilities import load_default_capability_registry
from quorune.semantic_runtime.ability_fragments import (
    default_ability_fragment_registry,
)
from quorune.semantic_runtime.context import SemanticNodeError


QUERY_HANDLER = "ability.static.query-characteristic-modifier.v1"
QUERY_CAPABILITY = "continuous.characteristics.query_count_modifier"


DEFENDER_LAND_MODIFIER = (
    "While this creature is attacking, it gets +X/+0, "
    "where X is the number of lands the defending player controls."
)


class QueryCharacteristicPrefilterTests(unittest.TestCase):
    def test_markers_preserve_named_prefix_suffix_and_definition_grammar(self):
        from quorune.compiler.query_characteristic_templates import (
            query_power_toughness_definition_handler,
        )

        for name in ("Query (Source)+", "Query, Source", "\u0130mage"):
            with self.subTest(name=name):
                texts = (
                    f"{name} gets +1/+1 for each artifact you control.",
                    f"{name} gets +1/+1 as long as you control an artifact.",
                    f"As long as you control an artifact, {name} gets +1/+1.",
                    "Domain \u2014 This creature gets +1/+1 for each basic land type among lands you control. (A reminder.)",
                )
                for text in texts:
                    self.assertIsNotNone(query_self_characteristics_handler(text, source_name=name))
                definition = "This creature's power and toughness are each equal to the number of creature cards in your graveyard."
                self.assertIsNotNone(query_power_toughness_definition_handler(definition, source_name=name))
                self.assertIsNotNone(query_self_characteristics_handler(
                    "AS LONG AS you control an artifact, This creature gets +1/+1.", source_name=name))
                self.assertIsNotNone(query_self_characteristics_handler(
                    "This creature has flying as long as you control an artifact.", source_name=name))
        self.assertIsNone(query_self_characteristics_handler(
            "Line\nName gets +1/+1 for each artifact you control.", source_name="Line\nName"))
        self.assertIsNone(query_self_characteristics_handler(
            "\u0130mage has flying as long as you control an artifact.", source_name="\u0130mage"))

    def test_impossible_lines_skip_named_regex_without_admitting_wrong_subjects(self):
        from quorune.compiler import query_characteristic_templates as owner

        with mock.patch.object(owner, "_self_subject_pattern", side_effect=AssertionError("unneeded named pattern")):
            for text in ("Draw a card.", "This creature gets +1/+1.", "As long as you control an artifact."):
                self.assertIsNone(owner.query_power_toughness_definition_handler(text, source_name="Query Source"))
            for text in ("Draw a card.", "This creature gets +1/+1.", "This creature has flying."):
                self.assertIsNone(owner.query_self_characteristics_handler(text, source_name="Query Source"))
        self.assertIsNone(owner.query_self_characteristics_handler(
            "Another Source gets +1/+1 for each artifact you control.", source_name="Query Source"))
        self.assertIsNone(owner.query_power_toughness_definition_handler(
            "Another Source's power is equal to the number of creature cards in your graveyard.", source_name="Query Source"))


class _NoRulingsDatabase:
    @staticmethod
    def rulings(record):
        del record
        return ()


def permanent(text: str, *, suffix: int, name: str = "Query Source") -> CardRecord:
    return CardRecord(
        oracle_id=f"00000000-0000-4000-8000-{suffix:012d}",
        name=name,
        mana_cost="{1}",
        mana_value=1.0,
        type_line="Creature — Shapeshifter",
        oracle_text=text,
        power="1",
        toughness="2",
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


def transforming_query_saga(
    *,
    suffix: int,
    front_name: str,
    back_name: str,
    back_keyword: str,
    query_text: str,
    color: str,
) -> CardRecord:
    front_text = (
        "(As this Saga enters and after your draw step, add a lore counter.)\n"
        "III — Exile this Saga, then return it to the battlefield transformed "
        "under your control."
    )
    back_text = f"{back_keyword}\n{query_text}"
    return CardRecord(
        oracle_id=f"00000000-0000-4000-8000-{suffix:012d}",
        name=f"{front_name} // {back_name}",
        mana_cost=f"{{3}}{{{color}}} // ",
        mana_value=4.0,
        type_line="Enchantment — Saga // Enchantment Creature — Spirit",
        oracle_text=(
            f"{front_name}: {front_text}\n//\n{back_name}: {back_text}"
        ),
        power=None,
        toughness=None,
        loyalty=None,
        defense=None,
        colors=(),
        color_identity=(color,),
        keywords=(back_keyword, "Transform"),
        produced_mana=(),
        layout="transform",
        released_at="2026-01-01",
        legalities={"commander": "legal"},
        faces=(
            {
                "name": front_name,
                "mana_cost": f"{{3}}{{{color}}}",
                "type_line": "Enchantment — Saga",
                "oracle_text": front_text,
                "colors": [color],
                "power": None,
                "toughness": None,
                "loyalty": None,
                "defense": None,
            },
            {
                "name": back_name,
                "mana_cost": "",
                "type_line": "Enchantment Creature — Spirit",
                "oracle_text": back_text,
                "colors": [color],
                "power": "0",
                "toughness": "0",
                "loyalty": None,
                "defense": None,
            },
        ),
        raw={},
    )


def query_fragment(
    *,
    scope: CharacteristicQuantityScope,
    zone: str = "battlefield",
    types: tuple[str, ...] = (),
    subtypes: tuple[str, ...] = (),
    exclude_source: bool = False,
    counter_name: str | None = None,
    power: int = 1,
    toughness: int = 1,
    minimum_count: int = 0,
    abilities: tuple[str, ...] = (),
) -> dict[str, object]:
    quantity = CharacteristicQuantitySpec(
        scope=scope,
        query=(
            None
            if scope is CharacteristicQuantityScope.SOURCE_COUNTER
            else ObjectQuerySpec(
                zones=(zone,),
                types_all=types,
                subtypes_all=subtypes,
            )
        ),
        counter_name=counter_name,
        exclude_source=exclude_source,
    )
    return ability_fragment_to_dict(
        QueryCharacteristicModifierSpec(
            quantity=quantity,
            calculation=(
                PowerToughnessCalculation.FIXED_IF_THRESHOLD
                if minimum_count
                else PowerToughnessCalculation.PER_MATCHING_OBJECT
            ),
            power=power,
            toughness=toughness,
            minimum_count=minimum_count,
            add_abilities=abilities,
        )
    )


class TypedQuerySelfCharacteristicCompilerTests(unittest.TestCase):
    def test_attacking_defender_quantity_has_a_closed_power_layer(self):
        from dataclasses import replace

        from quorune.ability_fragments import ability_fragment_from_dict
        from quorune.characteristic_fragments import (
            ATTACKING_DEFENDER_LAND_COUNT_CAPABILITY,
            QueryPowerToughnessDefinitionSpec,
            characteristic_quantity_capabilities,
        )

        compiled = query_self_characteristics_handler(DEFENDER_LAND_MODIFIER, source_name="Attacker fixture")
        self.assertIsNotNone(compiled)
        fragment = ability_fragment_from_dict(compiled[1]["fragment"])
        self.assertEqual((1, 0), (fragment.power, fragment.toughness))
        quantity = fragment.quantity
        self.assertIs(CharacteristicQuantityScope.ATTACKING_DEFENDER_ZONE, quantity.scope)
        self.assertEqual(quantity, CharacteristicQuantitySpec.from_dict(quantity.to_dict()))
        self.assertIn(ATTACKING_DEFENDER_LAND_COUNT_CAPABILITY, characteristic_quantity_capabilities(quantity))
        for change in (
            {"query": ObjectQuerySpec(zones=("graveyard",), types_all=("land",))},
            {"query": ObjectQuerySpec(zones=("battlefield",), types_all=("creature",))},
            {"multiplier": 2},
            {"exclude_source": True},
            {"terms": (quantity,)},
        ):
            with self.subTest(change=change), self.assertRaisesRegex(ValueError, "closed current land count"):
                replace(quantity, **change)
        with self.assertRaisesRegex(ValueError, "one additive power modifier"):
            replace(fragment, toughness=1)
        with self.assertRaisesRegex(ValueError, "layer 7a"):
            QueryPowerToughnessDefinitionSpec(quantity, define_power=True, define_toughness=False)
        for wrong in (
            DEFENDER_LAND_MODIFIER.replace("attacking", "blocking"),
            DEFENDER_LAND_MODIFIER.replace("lands", "creatures"),
            DEFENDER_LAND_MODIFIER.replace("+X/+0", "+X/+X"),
            DEFENDER_LAND_MODIFIER.replace("the defending player", "all defending players"),
        ):
            with self.subTest(wrong=wrong):
                self.assertIsNone(query_self_characteristics_handler(wrong, source_name="Attacker fixture"))

    def test_self_modifiers_compose_existing_collection_values_without_repeating_dual_type_cards(self):
        cases=(
            ('This creature gets +1/+0 for each artifact and/or enchantment card in your graveyard.',1,0),
            ('This creature gets +1/+1 for each land you control and each land card in your graveyard.',1,1),
            ('This creature gets +X/+0, where X is the greatest mana value among other artifacts you control.',1,0),
        )
        for index,(text,power,toughness) in enumerate(cases):
            lowered=query_self_characteristics_handler(text,source_name='Query Source')
            self.assertIsNotNone(lowered,text)
            fragment=lowered[1]['fragment']['value']
            self.assertEqual((power,toughness),(fragment['power'],fragment['toughness']))
            self.assertFalse(self.compile(permanent(text,suffix=388100+index),trust_level='provisional').residuals)
        for text in ('This creature gets +X/+X, where X is the chosen creature\'s power.',
                     'This creature gets +1/+1 for each land you control and each card revealed this way.'):
            self.assertIsNone(query_self_characteristics_handler(text,source_name='Query Source'))

    def test_self_collection_quantity_requires_precise_owner_and_complete_producer(self):
        from copy import deepcopy
        from quorune.oracle_ir import compile_oracle_card
        from quorune.rules.capabilities import CapabilityRegistry
        card=permanent('This creature gets +1/+1 for each creature you control and each creature card in your graveyard.',
                       suffix=388110)
        self.assertEqual('exact',compile_oracle_card(card,capability_registry=self.capabilities).status)
        raw=read_capability_registry_document(Path(__file__).parents[1]/'quorune/rules/capability-registry.json')
        for row in raw['capabilities']:
            if row['id']==QUERY_CAPABILITY:row['status']='blocked';row['blockers']=['fixture dependency withdrawal']
        self.assertNotEqual('exact',compile_oracle_card(card,capability_registry=CapabilityRegistry(raw)).status)
        with mock.patch('quorune.compiler.query_characteristic_templates._self_collection_quantity',return_value=None):
            self.assertNotEqual('exact',compile_oracle_card(card,capability_registry=self.capabilities).status)
    def setUp(self):
        self.capabilities = load_default_capability_registry()

    def compile(self, record: CardRecord, *, trust_level: str = "trusted"):
        return compile_card_program(
            _NoRulingsDatabase(),
            record,
            capability_registry=self.capabilities,
            capability_profile="commander_review",
            trust_level=trust_level,
        )

    def test_query_characteristic_grammar_compiles_closed_fragments(self):
        cases = (
            ("This creature gets +1/+1 for each artifact you control.", "Fixture"),
            ("This creature gets +1/+0 for each card in your hand.", "Fixture"),
            ("This creature gets +2/+2 for each Aura attached to it.", "Fixture"),
            ("This creature gets +1/+1 for each oil counter on it.", "Fixture"),
            ("This creature gets +1/+1 for each creature card in your opponents' graveyards.", "Fixture"),
            ("This creature gets -1/-1 for each other creature on the battlefield.", "Fixture"),
            ("This creature gets +2/+2 as long as you control three or more artifacts.", "Fixture"),
            ("This creature gets +1/+1 as long as you control a Forest.", "Fixture"),
            ("This creature gets +1/+1 as long as an opponent controls an Island.", "Fixture"),
            ("Threshold — This creature gets +1/+1 and has deathtouch as long as there are seven or more cards in your graveyard.", "Fixture"),
            ("Named Source gets +1/+0 for each other Rat you control.", "Named Source"),
        )
        for index, (text, name) in enumerate(cases):
            with self.subTest(text=text):
                program = self.compile(
                    permanent(text, suffix=122_000_000 + index, name=name)
                )
                descriptor = next(
                    descriptor
                    for ability in program.abilities
                    for descriptor in ability.handlers
                    if descriptor.get("handler_id") == QUERY_HANDLER
                )
                self.assertEqual(
                    "query_characteristic_modifier",
                    descriptor["fragment"]["kind"],
                )
                self.assertIn(
                    QUERY_CAPABILITY,
                    next(
                        ability.capability_dependencies
                        for ability in program.abilities
                        if descriptor in ability.handlers
                    ),
                )
                self.assertEqual((), program.residuals)

    def test_query_characteristic_grammar_keeps_ambiguous_families_residual(self):
        promoted = 'This creature gets +1/+1 for each creature you control with flying.'
        compiled = query_self_characteristics_handler(promoted, source_name='Query Source')
        self.assertIsNotNone(compiled)
        quantity = compiled[1]['fragment']['value']['quantity']
        self.assertEqual(6, quantity['schema_version'])
        self.assertEqual(['flying'], list(quantity['query']['keywords_all']))
        program = self.compile(permanent(promoted, suffix=122_000_999), trust_level='provisional')
        self.assertEqual((), program.residuals)
        named = 'This creature gets +1/+1 for each creature named Query Source you control.'
        compiled_named = query_self_characteristics_handler(named, source_name='Query Source')
        self.assertIsNotNone(compiled_named)
        named_quantity = compiled_named[1]['fragment']['value']['quantity']
        self.assertEqual(7, named_quantity['schema_version'])
        self.assertEqual('Query Source', named_quantity['literal_name'])
        self.assertEqual((), self.compile(permanent(named, suffix=122_000_998), trust_level='provisional').residuals)
        excluded = (
            "Domain — This creature gets +1/+1 for each basic land type among lands in the chosen player's graveyard.",
            "This creature gets +1/+1 for each card type among cards in your hand.",
            "This creature gets +1/+1 for each creature named Query Source you control that attacked this turn.",
            "This creature gets +1/+1 for each creature you control with flying and has flying.",
            "This creature gets +1/+1 for each color among permanents with the chosen name.",
            "This creature gets +1/+1 for each artifact you control and has flying.",
            "{2}: This creature gets +1/+1 for each artifact you control.",
        )
        for index, text in enumerate(excluded):
            with self.subTest(text=text):
                self.assertIsNone(
                    query_self_characteristics_handler(
                        text, source_name="Query Source"
                    )
                )
                program = self.compile(
                    permanent(text, suffix=122_001_000 + index),
                    trust_level="provisional",
                )
                self.assertTrue(program.residuals)
                self.assertFalse(
                    any(
                        descriptor.get("handler_id") == QUERY_HANDLER
                        for ability in program.abilities
                        for descriptor in ability.handlers
                    )
                )

    def test_collection_self_modifiers_promote_closed_former_exclusions(self):
        for text, reduction in (
            ("Domain — This creature gets +1/+1 for each basic land type among lands you control.", "distinct_basic_land_types"),
            ("This creature gets +1/+1 for each card type among cards in your graveyard.", "distinct_card_types"),
            ("This creature gets +1/+1 for each color among permanents you control.", "distinct_colors"),
        ):
            with self.subTest(text=text):
                lowered = query_self_characteristics_handler(text, source_name="Query Source")
                self.assertIsNotNone(lowered)
                quantity = lowered[1]["fragment"]["value"]["quantity"]
                self.assertEqual(2, quantity["schema_version"])
                self.assertEqual(reduction, quantity["reduction"])
                program = self.compile(permanent(text, suffix=122_001_100), trust_level="provisional")
                self.assertFalse(program.residuals)

    def test_query_gated_prefix_and_keyword_only_grammar_is_closed(self):
        cases = (
            (
                "As long as you control an artifact, this creature gets "
                "+2/+0 and has flying.",
                2,
                0,
                ["Flying"],
            ),
            (
                "This creature has first strike and trample as long as "
                "there are seven or more cards in your graveyard.",
                0,
                0,
                ["First Strike", "Trample"],
            ),
            (
                "As long as an opponent controls an Island, Named Source "
                "gets +1/+1.",
                1,
                1,
                [],
            ),
        )
        for index, (text, power, toughness, abilities) in enumerate(cases):
            with self.subTest(text=text):
                program = self.compile(
                    permanent(
                        text,
                        suffix=122_000_100 + index,
                        name="Named Source",
                    )
                )
                descriptor = next(
                    descriptor
                    for ability in program.abilities
                    for descriptor in ability.handlers
                    if descriptor.get("handler_id") == QUERY_HANDLER
                )
                value = descriptor["fragment"]["value"]
                self.assertEqual("fixed_if_threshold", value["calculation"])
                self.assertEqual(power, value["power"])
                self.assertEqual(toughness, value["toughness"])
                self.assertEqual(abilities, value["add_abilities"])
                self.assertEqual((), program.residuals)

    def test_query_gated_grammar_rejects_nonquery_and_open_modifiers(self):
        excluded = (
            "As long as this creature has three or more +1/+1 counters on "
            "it, it has flying.",
            "This creature has flying as long as it's attacking.",
            "This creature has flying as long as an artifact card is in your "
            "graveyard.",
            "As long as you control an artifact, this creature has ward {2}.",
            "As long as you control an artifact, this creature has "
            '"{T}: Draw a card."',
            "As long as you control an artifact, equipped creature has flying.",
            "As long as you control an artifact, this creature loses all "
            "abilities.",
        )
        for text in excluded:
            with self.subTest(text=text):
                self.assertIsNone(
                    query_self_characteristics_handler(
                        text,
                        source_name="Query Source",
                    )
                )

    def test_query_characteristic_descriptors_fail_closed_without_behavior(self):
        descriptor = query_self_characteristics_handler(
            "This creature gets +1/+1 for each artifact you control.",
            source_name="Query Source",
        )[1]
        registry = default_ability_fragment_registry()
        registry.validate(descriptor)
        malformed = (
            {**descriptor, "unknown": True},
            {
                **descriptor,
                "fragment": {
                    **descriptor["fragment"],
                    "value": {
                        **descriptor["fragment"]["value"],
                        "add_abilities": True,
                    },
                },
            },
            {
                **descriptor,
                "fragment": {
                    **descriptor["fragment"],
                    "value": {
                        **descriptor["fragment"]["value"],
                        "quantity": {
                            **descriptor["fragment"]["value"]["quantity"],
                            "scope": "chosen_player_zone",
                        },
                    },
                },
            },
        )
        for value in malformed:
            with self.subTest(value=value):
                with self.assertRaises(SemanticNodeError):
                    registry.validate(value)

    def test_query_characteristic_compiler_mutant_is_killed(self):
        record = permanent(
            "As long as you control an artifact, this creature has flying.",
            suffix=122_002_000,
        )

        def assert_compiled() -> None:
            program = self.compile(record, trust_level="provisional")
            self.assertTrue(
                any(
                    descriptor.get("handler_id") == QUERY_HANDLER
                    for ability in program.abilities
                    for descriptor in ability.handlers
                )
            )

        assert_compiled()
        with mock.patch(
            "quorune.compiler.runtime_templates.query_self_characteristics_handler",
            return_value=None,
        ):
            with self.assertRaises(AssertionError):
                assert_compiled()

    def test_query_ability_removal_sibling_withholds_runtime_admission(self):
        supported = self.compile(permanent(
            "As long as you control an artifact, this creature has flying.\n"
            "This creature loses all abilities.", suffix=122_002_002,
        ))
        self.assertFalse(supported.residuals)
        self.assertTrue(bind_card_program_runtime(
            supported, capability_registry=self.capabilities,
            profile="commander_review",
        )["strict_capability_ready"])
        program = self.compile(
            permanent(
                "As long as you control an artifact, this creature has flying.\n"
                "As long as a chosen player controls a creature, this creature loses all abilities.",
                suffix=122_002_001,
            ),
            trust_level="provisional",
        )
        self.assertTrue(
            any(
                descriptor.get("handler_id") == QUERY_HANDLER
                for ability in program.abilities
                for descriptor in ability.handlers
            )
        )
        self.assertTrue(program.residuals)
        binding = bind_card_program_runtime(
            program,
            capability_registry=self.capabilities,
            profile="commander_review",
        )
        self.assertFalse(binding["strict_capability_ready"])
        self.assertFalse(binding["compatible_ready"])


class SelfCollectionQuantityRuntimeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from quorune.carddb import CardDatabase
        from quorune.deck import DeckDefinition,DeckEntry
        from scripts.build_test_database import build_fixture_database
        cls.temporary=tempfile.TemporaryDirectory();root=Path(__file__).parents[1]
        path=Path(cls.temporary.name)/'self-quantity.sqlite3'
        build_fixture_database([root/'tests/fixtures/bound-effect-program-cards.json',
                                root/'tests/fixtures/self-collection-quantity-cards.json'],path)
        cls.db=CardDatabase(path);cls.registry=load_default_capability_registry()
        cls.deck=DeckDefinition('Generic Quantity Deck',[DeckEntry('Generic Bound Commander',1,'commander'),
            DeckEntry('Generic Bound Plains',30)],['Generic Bound Commander'])

    @classmethod
    def tearDownClass(cls):cls.db.close();cls.temporary.cleanup()

    from test_bound_effect_programs import BoundEffectProgramRuntimeTests as _Actions
    add=_Actions.add
    ready=_Actions.ready
    checkpoint=_Actions.checkpoint
    resolve=_Actions.resolve
    replay=_Actions.replay

    def session(self,seed):
        from quorune.semantics import SemanticRegistry
        session=self._Actions.session(self,seed);engine=session.engine
        engine.semantics=SemanticRegistry(include_builtin_packs=False)
        register_generated_programs(self.db,engine.semantics,tuple(self.db.iter_cards()),trust_level='provisional',
            capability_registry=self.registry,capability_profile='commander_review',promote_exact_runtime_handlers=True,
            promote_exact_trigger_programs=True,promote_exact_effect_programs=True,promote_exact_capability_declarations=True)
        return session


    def test_combat_land_definition_uses_committed_player_walker_and_battle_roles(self):
        from quorune.card_programs.adapters import compile_best_available_card_program
        from quorune.engine import TURN_STEPS
        from test_scalar_effect_amounts import EventPlayerSubjectActionTests

        session = self.session(388108)
        engine = session.engine
        a = self.add(engine, "Harbor Grove Keeper", zone="hand", ref="grove-player")
        b = self.add(engine, "Harbor Grove Keeper", ref="grove-walker")
        c = self.add(engine, "Harbor Grove Keeper", ref="grove-battle")
        for seat, count in (("A", 2), ("B", 1), ("C", 2), ("D", 3)):
            for n in range(count):
                card_name = "Harbor Junction" if n == 0 else "Harbor Forest"
                self.add(engine, card_name, seat=seat, ref=f"grove-land-{seat}-{n}")
            self.add(engine, "Generic Bound Plains", seat=seat, ref=f"grove-plain-{seat}")
        walker = self.add(engine, "Harbor Beacon", seat="C", ref="grove-beacon")
        walker.counters["loyalty"] = 5
        battle = self.add(engine, "Harbor Siege", seat="C", ref="grove-siege")
        battle.battle_protector = "D"
        battle.counters["defense"] = 5

        program = compile_best_available_card_program(
            self.db, self.db.lookup(a.printed_name), semantic_registry=engine.semantics,
            capability_registry=self.registry, capability_profile="commander_review",
        )
        binding = bind_card_program_runtime(program, capability_registry=self.registry, profile="commander_review")
        self.assertTrue(binding["strict_capability_ready"], binding["blockers"])

        def stats(live, card):
            return tuple(live.engine._numeric_stat(card.object_id, key) for key in ("power", "toughness"))

        self.assertEqual((2, 2), stats(session, a))
        self.assertIn(a.ref, json.dumps(session.packet("pilot:A", full=True)))
        self.assertNotIn(a.ref, json.dumps(session.packet("pilot:B", full=True)))

        action = self.ready(session, a, {"C": 2})
        engine.state.phase_index = TURN_STEPS.index(("precombat_main", "main"))
        self.checkpoint(session)
        cast = session.act("pilot:A", {"action_id": action["id"], "pay": "auto"})
        self.assertTrue(cast.ok, cast.summary)
        self.assertIsNone(self.resolve(session))
        until = EventPlayerSubjectActionTests.until
        until(self, session, lambda live: live.state.pending_decision is not None
              and live.state.pending_decision.kind == "combat.attackers")

        self.assertEqual(((2, 2),) * 3, tuple(stats(session, card) for card in (a, b, c)))
        attack = {"action_id": "attack", "attackers": {a.ref: "B", b.ref: walker.ref, c.ref: battle.ref}}
        before = authoritative_state_hash(session.state)
        self.assertFalse(session.act("pilot:C", attack).ok)
        self.assertEqual(before, authoritative_state_hash(session.state))
        life = session.state.players["B"].life
        result = session.act("pilot:A", attack)
        self.assertTrue(result.ok, result.summary)
        expected = ((1, 1), (2, 2), (3, 3))
        self.assertEqual(expected, tuple(stats(session, card) for card in (a, b, c)))
        session = self.replay(session, load=True)
        self.assertEqual(expected, tuple(stats(session, card) for card in (a, b, c)))

        until(self, session, lambda live: live.state.phase == "postcombat_main")
        self.assertEqual(life - 1, session.state.players["B"].life)
        self.assertEqual(3, session.state.cards[walker.object_id].counters["loyalty"])
        self.assertEqual(2, session.state.cards[battle.object_id].counters["defense"])
        self.assertEqual(((2, 2),) * 3, tuple(stats(session, card) for card in (a, b, c)))
        self.replay(session)

    def test_combat_land_definition_withdrawal_leaves_the_legacy_additive_owner_available(self):
        from quorune.characteristic_fragments import COMBAT_STATE_BASIC_LAND_COUNT_CAPABILITY
        from quorune.oracle_ir import compile_oracle_card
        from quorune.rules.capabilities import CapabilityRegistry
        from quorune.rules.evidence import validate_capability_evidence_index
        from quorune.rules.evidence_storage import read_evidence_document
        from scripts.update_capability_evidence import build_index, discover_tests

        from quorune.rules.capabilities import read_capability_registry_document
        root = Path(__file__).parents[1]
        path = root / "quorune/rules/capability-registry.json"
        raw = read_capability_registry_document(path)
        next(row for row in raw["capabilities"] if row["id"] == COMBAT_STATE_BASIC_LAND_COUNT_CAPABILITY).update(
            status="blocked", blockers=["Withhold the paired source and defender count"],
        )
        source = self.db.lookup("Harbor Grove Keeper")
        ordinary = self.db.lookup("Generic Border Surveyor")
        profile = "commander_review"
        self.assertEqual("exact", compile_oracle_card(
            source, capability_registry=self.registry, capability_profile=profile,
        ).status)
        changed = CapabilityRegistry(raw)
        index = build_index(
            registry_value=raw,
            declaration_source=read_evidence_document(root / "platform/capability-evidence-declarations.json"),
            discovered_test_ids=set(discover_tests(root).values()),
        )
        changed.mark_evidence_verified(validate_capability_evidence_index(index, registry=changed))
        blocked = compile_oracle_card(source, capability_registry=changed, capability_profile=profile)
        self.assertNotEqual("exact", blocked.status)
        self.assertTrue(any(COMBAT_STATE_BASIC_LAND_COUNT_CAPABILITY in value
                            for residual in blocked.material_residuals for value in residual.blockers))
        self.assertEqual("exact", compile_oracle_card(
            ordinary, capability_registry=changed, capability_profile=profile,
        ).status)
        with mock.patch("quorune.compiler.query_characteristic_templates._combat_land_count_definition", return_value=None):
            mutated = compile_oracle_card(source, capability_registry=self.registry, capability_profile=profile)
        self.assertNotEqual("exact", mutated.status)

    def test_registered_defender_count_casts_attacks_and_replays_through_combat_damage(self):
        from quorune.card_programs.adapters import compile_best_available_card_program
        from quorune.engine import TURN_STEPS
        from test_scalar_effect_amounts import EventPlayerSubjectActionTests

        session = self.session(388107)
        engine = session.engine
        source = self.add(engine, "Generic Border Surveyor", zone="hand")
        self.add(engine, "Generic Bound Plains", seat="B", ref="defender-land-one")
        self.add(engine, "Generic Bound Plains", seat="B", ref="defender-land-two")
        self.add(engine, "Generic Bound Plains", seat="C", ref="unrelated-land")
        private = self.add(engine, "Generic Bound Growth", seat="C", zone="hand", ref="defender-count-private")
        program = compile_best_available_card_program(self.db, self.db.lookup(source.printed_name),
            semantic_registry=engine.semantics, capability_registry=self.registry, capability_profile="commander_review")
        self.assertTrue(bind_card_program_runtime(program, capability_registry=self.registry,
            profile="commander_review")["strict_capability_ready"])

        action = self.ready(session, source, {"C": 2})
        engine.state.phase_index = TURN_STEPS.index(("precombat_main", "main"))
        self.checkpoint(session)
        cast = session.act("pilot:A", {"action_id": action["id"], "pay": "auto"})
        self.assertTrue(cast.ok, cast.summary)
        self.assertIsNone(self.resolve(session))
        self.assertEqual(2, engine._numeric_stat(source.object_id, "power"))
        until = EventPlayerSubjectActionTests.until
        until(self, session, lambda live: live.state.pending_decision is not None
            and live.state.pending_decision.kind == "combat.attackers")

        command = {"action_id": "attack", "attackers": {source.ref: "B"}}
        before = authoritative_state_hash(session.state)
        self.assertFalse(session.act("pilot:C", command).ok)
        self.assertEqual(before, authoritative_state_hash(session.state))
        life = session.state.players["B"].life
        accepted = session.act("pilot:A", command)
        self.assertTrue(accepted.ok, accepted.summary)
        self.assertEqual(4, engine._numeric_stat(source.object_id, "power"))
        session = self.replay(session, load=True)
        self.assertEqual(4, session.engine._numeric_stat(source.object_id, "power"))
        until(self, session, lambda live: live.state.phase == "postcombat_main")
        self.assertEqual(life - 4, session.state.players["B"].life)
        self.assertEqual(2, session.engine._numeric_stat(source.object_id, "power"))
        self.assertNotIn(private.ref, json.dumps(session.packet("pilot:B", full=True)))
        self.assertIn(private.ref, json.dumps(session.packet("pilot:C", full=True)))
        self.replay(session)

    def test_defender_count_registry_withdrawal_and_lowering_omission_block_admission(self):
        from quorune.characteristic_fragments import ATTACKING_DEFENDER_LAND_COUNT_CAPABILITY
        from quorune.oracle_ir import compile_oracle_card
        from quorune.rules.capabilities import CapabilityRegistry, read_capability_registry_document

        path = Path(__file__).parents[1] / "quorune/rules/capability-registry.json"
        raw = read_capability_registry_document(path)
        owner = next(row for row in raw["capabilities"] if row["id"] == ATTACKING_DEFENDER_LAND_COUNT_CAPABILITY)
        owner.update(status="blocked", blockers=["Test withdrawal of the current attacking defender quantity"])
        source = self.db.lookup("Generic Border Surveyor")
        profile = "commander_review"
        normal = compile_oracle_card(source, capability_registry=self.registry, capability_profile=profile)
        self.assertEqual("exact", normal.status)
        withdrawn = compile_oracle_card(source, capability_registry=CapabilityRegistry(raw), capability_profile=profile)
        self.assertNotEqual("exact", withdrawn.status)
        self.assertTrue(any(ATTACKING_DEFENDER_LAND_COUNT_CAPABILITY in blocker
            for residual in withdrawn.material_residuals for blocker in residual.blockers))
        with mock.patch("quorune.compiler.runtime_templates.query_self_characteristics_handler", return_value=None):
            omitted = compile_oracle_card(source, capability_registry=self.registry, capability_profile=profile)
        self.assertNotEqual("exact", omitted.status)
        self.assertTrue(omitted.material_residuals)

    def test_original_self_collection_stats_track_union_sum_and_maximum_with_real_casts(self):
        from quorune.card_programs.adapters import compile_best_available_card_program
        cases=(('Runaway Trash-Bot',{'C':3},388101),('Moon-Vigil Adherents',{'G':2,'C':2},388102),
               ('Emissary Escort',{'U':1,'C':1},388103))
        for name,mana,seed in cases:
            with self.subTest(name=name):
                session=self.session(seed);engine=session.engine
                source=self.add(engine,name,zone='hand')
                dual=self.add(engine,'Generic Artifact Enchantment',zone='graveyard',ref='one-dual-card')
                ownbody=self.add(engine,'Generic Bound Body')
                own_dead=self.add(engine,'Generic Bound Body',zone='graveyard',ref='dead-creature')
                artifact=self.add(engine,'Darksteel Ingot')
                foreign=self.add(engine,'Generic Bound Body',seat='B',ref='foreign-counted-never')
                action=self.ready(session,source,mana)
                program=compile_best_available_card_program(self.db,self.db.lookup(name),semantic_registry=engine.semantics,
                    capability_registry=self.registry,capability_profile='commander_review')
                self.assertTrue(bind_card_program_runtime(program,capability_registry=self.registry,profile='commander_review')['strict_capability_ready'])
                self.checkpoint(session)
                accepted=session.act('pilot:A',{'action_id':action['id'],'pay':'auto'})
                self.assertTrue(accepted.ok,accepted.summary);self.resolve(session)
                current=engine.state.cards[source.object_id];base=self.db.lookup(name)
                expected=1 if name=='Runaway Trash-Bot' else 3
                self.assertEqual(int(base.power)+expected,engine._numeric_stat(current.object_id,'power'))
                self.assertEqual(int(base.toughness)+(expected if name=='Moon-Vigil Adherents' else 0),engine._numeric_stat(current.object_id,'toughness'))
                self.replay(session)
                if name=='Runaway Trash-Bot':
                    engine.move_card(dual.object_id,'exile',reason='fixture live union decrement')
                    self.assertEqual(int(base.power),engine._numeric_stat(current.object_id,'power'))
                elif name=='Moon-Vigil Adherents':
                    engine.move_card(ownbody.object_id,'graveyard',reason='fixture sum moves between terms')
                    self.assertEqual(int(base.power)+3,engine._numeric_stat(current.object_id,'power'))
                    engine.change_control(current.object_id,'B',reason='fixture quantity controller')
                    self.assertEqual(int(base.power)+2,engine._numeric_stat(current.object_id,'power'))
                else:
                    engine.move_card(artifact.object_id,'graveyard',reason='fixture maximum removed')
                    self.assertEqual(int(base.power),engine._numeric_stat(current.object_id,'power'))


class TypedQuerySelfCharacteristicRuntimeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db, cls.mishra, cls.zimone = load_assets()

    @classmethod
    def tearDownClass(cls):
        cls.db.close()

    def session(self, seed: int):
        session = make_session(
            self.db,
            self.mishra,
            self.zimone,
            players=4,
            seed=seed,
        )
        keep_all(session)
        session.engine.permissions.invalidate_current()
        return session

    def test_transforming_query_characteristics_keep_replacement_siblings_fail_closed(self):
        from dataclasses import replace
        capabilities = load_default_capability_registry()
        cases = (
            transforming_query_saga(
                suffix=122_002_002,
                front_name="Behold the Unspeakable",
                back_name="Vision of the Unspeakable",
                back_keyword="Flying",
                query_text="This creature gets +1/+1 for each card in your hand.",
                color="U",
            ),
            transforming_query_saga(
                suffix=122_002_003,
                front_name="Boseiju Reaches Skyward",
                back_name="Branch of Boseiju",
                back_keyword="Reach",
                query_text="This creature gets +1/+1 for each land you control.",
                color="G",
            ),
        )
        from high_risk_interaction_support import CONDITIONAL_DRAW_STEP_REPLACEMENT
        boundary=replace(cases[0],oracle_id='fixture:query-self-replacement-boundary',
            name='Generic Query Modifier Replacement Boundary',layout='normal',faces=(),
            type_line='Creature — Spirit',keywords=(),oracle_text=(
                f'This creature gets +1/+1 for each land you control.\n{CONDITIONAL_DRAW_STEP_REPLACEMENT}'))
        for record in (*cases,boundary):
            with self.subTest(name=record.name):
                program = compile_card_program(
                    _NoRulingsDatabase(),
                    record,
                    capability_registry=capabilities,
                    capability_profile="commander_review",
                    trust_level="provisional",
                )
                self.assertTrue(
                    any(
                        descriptor.get("handler_id") == QUERY_HANDLER
                        for ability in program.abilities
                        for descriptor in ability.handlers
                    )
                )
                blockers = {
                    blocker
                    for residual in program.residuals
                    for blocker in residual["blockers"]
                }
                expected=({'ordinary Saga chapter event binding','exact typed chapter effect body'} if record.faces else
                    {'replacement applicability','self-replacement and prevention ordering'})
                self.assertGreaterEqual(blockers,expected)
                binding = bind_card_program_runtime(
                    program,
                    capability_registry=capabilities,
                    profile="commander_review",
                )
                self.assertFalse(binding["strict_capability_ready"])
                self.assertFalse(binding["compatible_ready"])

    @staticmethod
    def source(engine, *, seat: str, fragments, power: int = 1, toughness: int = 1):
        ref = engine.create_token(
            seat,
            name="Query Source",
            characteristics={
                "type_line": "Token Creature — Shapeshifter",
                "power": str(power),
                "toughness": str(toughness),
                "ability_fragments": list(fragments),
            },
            reason="typed query-characteristic fixture",
        )[0]
        return engine._resolve_object(seat, ref, zones={"battlefield"})

    @staticmethod
    def token(engine, seat: str, *, type_line: str, name: str):
        ref = engine.create_token(
            seat,
            name=name,
            characteristics={"type_line": type_line, "power": "1", "toughness": "1"},
            reason="typed query-characteristic counted object",
        )[0]
        return engine._resolve_object(seat, ref, zones={"battlefield"})

    def test_defender_land_modifier_uses_each_current_attacker_and_live_types(self):
        from dataclasses import replace

        from quorune.ability_fragments import ability_fragment_from_dict
        from quorune.dynamic_characteristics import query_characteristic_count
        from quorune.engine import TURN_STEPS

        session = self.session(122_003_018)
        engine = session.engine
        compiled = query_self_characteristics_handler(DEFENDER_LAND_MODIFIER, source_name="Attacker fixture")
        raw = compiled[1]["fragment"]
        fragment = ability_fragment_from_dict(raw)
        first = self.source(engine, seat="A", fragments=(raw,), power=2, toughness=5)
        second = self.source(engine, seat="A", fragments=(raw,), power=2, toughness=5)
        land = self.token(engine, "B", type_line="Token Land — Plains", name="Defender land")
        animated = self.token(engine, "B", type_line="Token Creature — Citizen", name="Defender type change")
        animated.annotations["continuous_add_types"] = ["Land"]
        phased = self.token(engine, "B", type_line="Token Land — Forest", name="Phased defender land")
        phased.phased_out = True
        self.token(engine, "C", type_line="Token Land — Island", name="Other defender land")
        self.token(engine, "D", type_line="Token Land — Mountain", name="Unrelated opponent land")
        walker_ref = engine.create_token("B", name="Defended walker fixture", characteristics={
            "type_line": "Token Planeswalker",
            "loyalty": "5",
        })[0]
        walker = engine._resolve_object("B", walker_ref, zones={"battlefield"})

        def powers():
            return tuple(engine._effective_card_data(card)["power"] for card in (first, second))

        self.assertEqual(("2", "2"), powers())
        first.acquired_control_turn_count = -1
        second.acquired_control_turn_count = -1
        for step in ("beginning_combat", "declare_attackers"):
            engine.permissions.invalidate_current()
            engine.state.pending_decision = None
            engine.state.phase_index = TURN_STEPS.index(("combat", step))
            engine._enter_step()
        self.assertEqual("combat.attackers", session.state.pending_decision.kind)
        session.initial_checkpoint = checkpoint_envelope(engine.state)
        session.commands.clear()
        session.decisions.clear()
        attacked = session.act("pilot:A", {
            "action_id": "attack", "attackers": {first.ref: walker.ref, second.ref: "C"},
        })
        self.assertTrue(attacked.ok, attacked.summary)
        self.assertEqual(("4", "3"), powers())
        self.assertEqual("2", engine._effective_card_data(first, maximum_layer=Layer.ABILITY)["power"])
        stale = replace(first, zone_change_counter=first.zone_change_counter + 1)
        self.assertEqual(0, query_characteristic_count(engine, stale, fragment.quantity))

        with tempfile.TemporaryDirectory() as directory:
            record_dir = Path(directory) / "attacking-defender-land-count"
            session.save(record_dir, include_review=False)
            replay = replay_record(record_dir, self.db, verify=True)
            self.assertTrue(replay["ok"], replay)
            self.assertEqual(1, replay["commands"])

        engine.move_card(walker.object_id, "graveyard", log=False)
        self.assertEqual(("4", "3"), powers())
        engine.change_control(land.object_id, "C", reason="Defender land control witness")
        self.assertEqual(("3", "4"), powers())
        engine.change_control(first.object_id, "C", reason="Attacker leaves combat")
        self.assertEqual(("2", "4"), powers())

    def test_query_quantities_recompute_controller_correct_characteristics(self):
        session = self.session(122_003_000)
        engine = session.engine
        source = self.source(
            engine,
            seat="A",
            fragments=(
                query_fragment(
                    scope=CharacteristicQuantityScope.CONTROLLER_ZONE,
                    types=("artifact",),
                ),
            ),
        )
        own = self.token(engine, "A", type_line="Token Artifact — Clue", name="A Clue")
        opposing = self.token(engine, "B", type_line="Token Artifact — Food", name="B Food")
        self.assertEqual("2", engine._effective_card_data(source)["power"])

        engine.change_control(source.object_id, "B", reason="query controller witness")
        self.assertEqual("2", engine._effective_card_data(source)["power"])
        engine.move_card(opposing.object_id, "graveyard", log=False)
        self.assertEqual("1", engine._effective_card_data(source)["power"])
        self.assertEqual("battlefield", own.zone)

        opponent_source = self.source(
            engine,
            seat="A",
            fragments=(
                query_fragment(
                    scope=CharacteristicQuantityScope.OPPONENT_ZONES,
                    types=("creature",),
                    power=1,
                    toughness=0,
                ),
            ),
        )
        for seat in ("B", "C", "D"):
            self.token(
                engine,
                seat,
                type_line="Token Creature — Citizen",
                name=f"{seat} Citizen",
            )
        self.assertEqual("5", engine._effective_card_data(opponent_source)["power"])

        graveyard_source = self.source(
            engine,
            seat="A",
            fragments=(
                query_fragment(
                    scope=CharacteristicQuantityScope.CONTROLLER_ZONE,
                    zone="graveyard",
                    types=("creature",),
                ),
            ),
        )
        engine.change_control(
            graveyard_source.object_id,
            "B",
            reason="query graveyard controller witness",
        )

        def creature_from_library(seat: str):
            return next(
                engine.state.cards[object_id]
                for object_id in engine.state.players[seat].zones["library"]
                if "creature"
                in engine._type_parts(
                    engine.card_record(engine.state.cards[object_id]).type_line
                )[0]
            )

        b_creature = creature_from_library("B")
        engine.move_card(b_creature.object_id, "graveyard", log=False)
        a_creatures = []
        for _ in range(2):
            candidate = creature_from_library("A")
            a_creatures.append(candidate)
            engine.move_card(candidate.object_id, "graveyard", log=False)
        self.assertEqual(
            "2", engine._effective_card_data(graveyard_source)["power"]
        )
        self.assertEqual(2, len(a_creatures))

    def test_query_counts_use_layer_five_types_and_compose_in_layer_seven_c(self):
        session = self.session(122_003_001)
        engine = session.engine
        source = self.source(
            engine,
            seat="A",
            fragments=(
                query_fragment(
                    scope=CharacteristicQuantityScope.CONTROLLER_ZONE,
                    types=("artifact",),
                    power=1,
                    toughness=0,
                ),
            ),
            power=2,
            toughness=5,
        )
        counted = self.token(
            engine,
            "A",
            type_line="Token Creature — Citizen",
            name="Layer Four Artifact",
        )
        counted.annotations["continuous_add_types"] = ["Artifact"]
        self.assertEqual("3", engine._effective_card_data(source)["power"])

        card = CardInstance(
            object_id="layered-source",
            ref="LAYERED-SOURCE",
            oracle_id="custom-token:layered-source",
            printed_name="Layered Source",
            owner="A",
            controller="A",
            zone="battlefield",
            is_token=True,
        )
        base = {
            "name": "Layered Source",
            "type_line": "Creature — Shapeshifter",
            "power": "1",
            "toughness": "1",
            "ability_fragments": [
                query_fragment(
                    scope=CharacteristicQuantityScope.CONTROLLER_ZONE,
                    types=("artifact",),
                    power=1,
                    toughness=0,
                )
            ],
        }
        effects = (
            ContinuousEffect(
                effect_id="set-base",
                source_id="set-base",
                layer=Layer.POWER_TOUGHNESS,
                sublayer="7b",
                timestamp=0,
                operations=(ContinuousOperation("set_power_toughness", [2, 5]),),
                duration=ContinuousEffectDuration.ZONE_OBJECT,
            ),
            ContinuousEffect(
                effect_id="switch",
                source_id="switch",
                layer=Layer.POWER_TOUGHNESS,
                sublayer="7d",
                timestamp=1,
                operations=(ContinuousOperation("switch_power_toughness"),),
                duration=ContinuousEffectDuration.ZONE_OBJECT,
            ),
        )
        current = evaluate_card_characteristics(
            card,
            base,
            runtime_effects=effects,
            query_count_resolver=lambda _quantity: 2,
        )
        self.assertEqual("5", current["power"])
        self.assertEqual("4", current["toughness"])

    def test_query_gate_recomputes_layer_six_and_seven_characteristics(self):
        session = self.session(122_003_004)
        engine = session.engine
        source = self.source(
            engine,
            seat="A",
            fragments=(
                query_fragment(
                    scope=CharacteristicQuantityScope.CONTROLLER_ZONE,
                    types=("artifact",),
                    power=2,
                    toughness=1,
                    minimum_count=2,
                    abilities=("Flying",),
                ),
            ),
        )
        first = self.token(
            engine,
            "A",
            type_line="Token Artifact — Clue",
            name="First Artifact",
        )
        below = engine._effective_card_data(source)
        self.assertEqual(("1", "1"), (below["power"], below["toughness"]))
        self.assertNotIn("Flying", below.get("keywords", ()))

        second = self.token(
            engine,
            "A",
            type_line="Token Creature — Citizen",
            name="Layer Four Artifact",
        )
        second.annotations["continuous_add_types"] = ["Artifact"]
        active = engine._effective_card_data(source)
        self.assertEqual(("3", "2"), (active["power"], active["toughness"]))
        self.assertIn("Flying", active["keywords"])

        engine.move_card(first.object_id, "graveyard", log=False)
        inactive = engine._effective_card_data(source)
        self.assertEqual(
            ("1", "1"),
            (inactive["power"], inactive["toughness"]),
        )
        self.assertNotIn("Flying", inactive.get("keywords", ()))

    def test_query_gated_hexproof_and_selected_tap_draw_compose_and_replay(self):
        session = make_session(
            self.db,
            self.mishra,
            self.zimone,
            players=4,
            seed=122_003_005,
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

        record = self.db.lookup("Shimmer Dragon")
        capabilities = load_default_capability_registry()
        register_generated_programs(
            self.db,
            engine.semantics,
            (record,),
            trust_level="provisional",
            capability_registry=capabilities,
            capability_profile=engine.state.config.review_profile,
            promote_exact_runtime_handlers=True,
            promote_exact_effect_programs=True,
        )
        source = CardInstance(
            object_id="fixture:shimmer-dragon",
            ref="A-shimmer-dragon",
            oracle_id=record.oracle_id,
            printed_name=record.name,
            owner="A",
            controller="A",
            zone="battlefield",
            zone_timestamp=engine.state.event_sequence + 1,
            acquired_control_turn_count=engine.state.players["A"].turns_begun,
            known_to=list(engine.seats),
            revealed_to=list(engine.seats),
        )
        engine.state.cards[source.object_id] = source
        engine.state.players["A"].zones["battlefield"].append(source.object_id)
        artifacts = tuple(
            self.token(
                engine,
                "A",
                type_line="Token Artifact — Clue",
                name=f"Shimmer Artifact {index}",
            )
            for index in range(4)
        )
        opposing_ref = engine.create_token(
            "B",
            name="Opposing Target Source",
            characteristics={"type_line": "Token Artifact"},
        )[0]

        self.assertIn("Hexproof", engine._effective_card_data(source)["keywords"])
        schema = engine._public_target_schema(
            "B",
            {
                "zones": ["battlefield"],
                "categories": ["permanent"],
                "count": 1,
            },
            source_ref=opposing_ref,
        )
        self.assertIsNotNone(schema)
        self.assertNotIn(source.ref, schema["legal_refs"])

        engine.state.active_player = "A"
        engine.state.started = True
        engine.state.phase = "precombat_main"
        engine.state.step = "main"
        engine.state.stack.clear()
        engine.state.players["A"].turns_begun = 1
        engine.state.priority_passes = []
        engine.state.pending_decision = None
        engine.state.priority_player = None
        engine.permissions.invalidate_current()
        engine._grant_priority("A")
        engine.pump()
        ability = next(
            ability
            for ability in engine._activated_abilities(source)
            if any(choice.fixed_tap_cost() is not None for choice in ability.choices)
        )
        action_id = f"activate:{source.ref}:{ability.ability_id}"
        action = next(
            action
            for action in session.packet("pilot:A", full=True)["decision"]["ctx"][
                "legal"
            ]["actions"]
            if action["id"] == action_id
        )
        self.assertEqual(
            {artifact.ref for artifact in artifacts},
            set(action["cost_summary"]["choose_cost"][0]["legal_refs"]),
        )
        top = engine.state.players["A"].zones["library"][-1]
        hand_before = len(engine.state.players["A"].zones["hand"])
        session.initial_checkpoint = checkpoint_envelope(engine.state)
        session.commands.clear()
        session.decisions.clear()

        result = session.act(
            "pilot:A",
            {
                "action_id": action_id,
                "cost_cards": [artifacts[0].ref, artifacts[1].ref],
            },
        )
        self.assertTrue(result.ok, result.summary)
        for _ in range(48):
            if not engine.state.stack:
                break
            principals = session.pending_principals()
            self.assertTrue(principals)
            passed = session.act(principals[0], {"action_id": "pass"})
            self.assertTrue(passed.ok, passed.summary)
        else:
            self.fail("Selected-tap draw resolution did not converge")

        self.assertTrue(artifacts[0].tapped)
        self.assertTrue(artifacts[1].tapped)
        self.assertFalse(artifacts[2].tapped)
        self.assertFalse(artifacts[3].tapped)
        self.assertEqual(
            hand_before + 1,
            len(engine.state.players["A"].zones["hand"]),
        )
        self.assertIn(top, engine.state.players["A"].zones["hand"])
        self.assertIn("Hexproof", engine._effective_card_data(source)["keywords"])
        self.assertNotIn(
            engine.state.cards[top].ref,
            json.dumps(session.packet("pilot:B", full=True), sort_keys=True),
        )
        expected_hash = authoritative_state_hash(engine.state)
        with tempfile.TemporaryDirectory() as directory:
            record_dir = Path(directory) / "query-gated-draw-replay"
            session.save(record_dir)
            replay = replay_record(record_dir, self.db, verify=True)
        self.assertTrue(replay["ok"], replay)
        self.assertEqual(expected_hash, replay["final_state_hash"])

    def test_query_fragment_copy_uses_current_source_and_controller(self):
        session = self.session(122_003_002)
        engine = session.engine
        source = self.source(
            engine,
            seat="A",
            fragments=(
                query_fragment(
                    scope=CharacteristicQuantityScope.SOURCE_COUNTER,
                    counter_name="oil",
                ),
                query_fragment(
                    scope=CharacteristicQuantityScope.ATTACHED_TO_SOURCE,
                    types=("artifact",),
                    subtypes=("equipment",),
                ),
            ),
        )
        source.counters["oil"] = 2
        equipment = self.token(
            engine,
            "A",
            type_line="Token Artifact — Equipment",
            name="Attached Equipment",
        )
        equipment.attached_to = source.object_id
        source.attachments.append(equipment.object_id)
        self.assertEqual("4", engine._effective_card_data(source)["power"])

        copied_ref = engine.create_token(
            "B",
            name="",
            copy_of=source.ref,
            reason="query fragment copy witness",
        )[0]
        copied = engine._resolve_object("B", copied_ref, zones={"battlefield"})
        copied.counters["oil"] = 1
        copied_data = engine._effective_card_data(copied)
        self.assertEqual("2", copied_data["power"])
        self.assertTrue(
            any(
                fragment.get("kind") == "query_characteristic_modifier"
                for fragment in copied_data["ability_fragments"]
            )
        )

    def test_query_hand_count_projects_and_replays_without_hidden_identity(self):
        session = self.session(122_003_003)
        engine = session.engine
        source = self.source(
            engine,
            seat="A",
            fragments=(
                query_fragment(
                    scope=CharacteristicQuantityScope.CONTROLLER_ZONE,
                    zone="hand",
                    power=1,
                    toughness=0,
                ),
            ),
        )
        hand = list(engine.state.players["A"].zones["hand"])
        hidden = engine.state.cards[hand[0]]
        self.assertEqual(
            1 + len(hand), int(engine._effective_card_data(source)["power"])
        )
        projected = session.projector._snapshot("pilot:B")
        rendered = json.dumps(projected, sort_keys=True)
        self.assertNotIn(hidden.object_id, rendered)
        self.assertNotIn(hidden.ref, rendered)
        self.assertNotIn(hidden.printed_name, rendered)

        engine.state.pending_decision = None
        engine.state.priority_player = None
        engine.state.priority_passes = []
        engine._grant_priority("A")
        engine._issue_priority("A")
        session.initial_checkpoint = checkpoint_envelope(engine.state)
        session.commands.clear()
        session.decisions.clear()
        for principal in ("pilot:A", "pilot:B"):
            result = session.act(principal, {"a": "pass"})
            self.assertTrue(result.ok, result.summary)
        with tempfile.TemporaryDirectory() as directory:
            record_dir = Path(directory) / "query-characteristic-replay"
            session.save(record_dir)
            replay = replay_record(record_dir, self.db, verify=True)
        self.assertTrue(replay["ok"], replay)


if __name__ == "__main__":
    unittest.main()
