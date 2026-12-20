from __future__ import annotations
from quorune.rules.capabilities import read_capability_registry_document

import json
from dataclasses import replace
from pathlib import Path
import tempfile
import unittest
from unittest import mock

from common import ROOT, make_rules_fixture_session, load_fixture_decks, prepare_fixture_main_phase
from inherited_composition_fixture import InheritedNativeFixture
from quorune.card_programs import bind_card_program_runtime
from quorune.card_programs.adapters import compile_best_available_card_program
from quorune.carddb import CardDatabase, CardRecord
from quorune.cast_cost_modifiers import MINIMUM_SPELL_POWER_COST_CAPABILITY
from quorune.compiler.cast_cost_modifier_templates import (
    self_spell_cost_reduction_handler,
    static_fixed_spell_cost_reduction_handler,
)
from quorune.deck import DeckDefinition, DeckEntry
from quorune.errors import GameRuleError
from quorune.life_state import (
    LifeChange,
    commit_life_changes,
    plan_life_changes,
)
from quorune.model import CardInstance
from quorune.event_player_result_values import (
    DAMAGED_PLAYER_ARTIFACT_TREASURE_CAPABILITY, DAMAGED_PLAYER_ARTIFACT_TREASURE_CONTEXT,
)
from quorune.rules.self_cost_numeric_counts import OPPONENT_MAXIMUM_ARTIFACT_COST_CAPABILITY
from quorune.object_predicate import ObjectQuerySpec, PermanentStatePredicateSpec
from quorune.oracle_ir import compile_oracle_card, register_generated_programs
from quorune.record import (
    authoritative_state_hash,
    checkpoint_envelope,
    replay_record,
)
from inherited_composition_fixture import InheritedNativeFixture
from test_controller_creature_keyword_absence import register_card
from quorune.rules.capabilities import load_default_capability_registry
from quorune.self_cast_reductions import (
    CastReductionMetric,
    CastReductionMetricKind,
    CastReductionObjectQuery,
    CastReductionQueryScope,
    PartyRoles,
    SelfCastReductionError,
    cast_reduction_multiplier,
)
from quorune.semantic_runtime.cast_costs import (
    FIXED_SPELL_COST_REDUCTION_CAPABILITY_ID,
    FIXED_SPELL_COST_REDUCTION_EVENT,
    FIXED_SPELL_COST_REDUCTION_HANDLER_ID,
    FixedSpellCostReductionHandler,
    SELF_SPELL_COST_REDUCTION_HANDLER_ID,
    SelfSpellCostReductionHandler,
    active_fixed_spell_cost_reductions,
)
from quorune.semantic_runtime.context import SemanticNodeError
from quorune.semantics import SemanticRegistry
from quorune.zone_trigger_events import ZoneTransitionKind
from scripts.build_test_database import build_fixture_database


FIXTURE_PATH = (
    ROOT / "tests" / "fixtures" / "fixed-spell-cost-reduction-cards.json"
)
SELF_REDUCTION_FIXTURE_PATH = (
    ROOT / "tests" / "fixtures" / "self-spell-cost-reduction-cards.json"
)


def _record(text: str, suffix: int) -> CardRecord:
    return CardRecord(
        oracle_id=f"00000000-0000-4000-8000-{suffix:012d}",
        name="Fixed Spell Cost Fixture",
        mana_cost="{2}",
        mana_value=2.0,
        type_line="Artifact",
        oracle_text=text,
        power=None,
        toughness=None,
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


CAVERN_HOARD_DRAGON = "Cavern-Hoard Dragon"
PROFILE = "commander_review"


class CavernHoardDragonTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from quorune.deck import DeckDefinition, DeckEntry

        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / "cavern-hoard-dragon.sqlite3"
        fixtures = ROOT / "tests/fixtures"
        build_fixture_database([
            fixtures / "bound-effect-program-cards.json",
            fixtures / "event-damage-source-cards.json",
            fixtures / "cavern-hoard-dragon-cards.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Cavern-Hoard Dragon", [
            DeckEntry("Generic Bound Commander", 1, "commander"),
            DeckEntry("Generic Bound Plains", 30),
        ], ["Generic Bound Commander"])

    def add_artifacts(self, game, counts):
        return {
            seat: [self.add(game.engine, "Generic Bound Mentor", seat=seat, ref=f"hoard-{seat}-{index}")
                   for index in range(count)]
            for seat, count in zip("ABCD", counts)
        }

    def cast_dragon(self, game, dragon, generic):
        action = self.action(game, "A", dragon)
        option = next(item for item in action["cost_options"] if item["id"] == "normal")
        self.assertEqual({"GENERIC": generic, "R": 2},
                         {symbol: option["requirements"].get(symbol, 0) for symbol in ("GENERIC", "R")})
        payment = {"R": 2}
        if generic:
            payment["C"] = generic
        denied = {**payment, "R": 1}
        before = authoritative_state_hash(game.state)
        result = game.act("pilot:A", {"action_id": action["id"], "pay": "manual", "payment": denied})
        self.assertFalse(result.ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        result = game.act("pilot:A", {"action_id": action["id"], "pay": "manual", "payment": payment})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual(0, sum(game.state.players["A"].mana_pool.values()))
        self.assertIsNone(self.resolve(game))
        self.assertEqual("battlefield", game.state.cards[dragon.object_id].zone)

    def treasures(self, game):
        return [card for card in game.state.cards.values() if card.zone == "battlefield"
                and card.is_token and card.controller == "A"
                and "treasure" in game.engine._type_parts(game.engine._effective_card_data(card)["type_line"])[1]]

    def test_dragon_closes_printed_clauses_and_rejects_wrong_metric_or_occurrence(self):
        from dataclasses import replace
        from quorune.card_programs.binding import bind_semantic_program_runtime

        record = self.db.lookup(CAVERN_HOARD_DRAGON)
        ir = compile_oracle_card(record, capability_registry=self.registry, capability_profile=PROFILE)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        face, = ir.faces
        self.assertEqual({1, 2, 3}, {node.span.line for node in face.nodes})
        pricing, = (node for node in face.nodes if node.span.line == 1)
        trigger, = (node for node in face.nodes if node.span.line == 3)
        self.assertIn(OPPONENT_MAXIMUM_ARTIFACT_COST_CAPABILITY, pricing.capability_dependencies)
        self.assertIn(DAMAGED_PLAYER_ARTIFACT_TREASURE_CAPABILITY, trigger.capability_dependencies)
        bound, registry = register_card(self.db, self.registry, CAVERN_HOARD_DRAGON)
        self.assertTrue(bound["strict_capability_ready"], bound)
        programs = registry.programs_for_oracle(record.oracle_id)
        for capability in (OPPONENT_MAXIMUM_ARTIFACT_COST_CAPABILITY, DAMAGED_PLAYER_ARTIFACT_TREASURE_CAPABILITY):
            program, = (row for row in programs if capability in row.capability_dependencies)
            dependencies = tuple(dep for dep in program.capability_dependencies if dep != capability)
            omitted = replace(program, capability_dependencies=dependencies,
                              capability_closure=self.registry.closure(dependencies, profile=PROFILE).to_dict())
            refused = bind_semantic_program_runtime(omitted, capability_registry=self.registry, profile=PROFILE)
            self.assertIn("capability:undeclared_runtime_dependency:" + capability, refused["blockers"])
        program, = (row for row in programs if DAMAGED_PLAYER_ARTIFACT_TREASURE_CAPABILITY in row.capability_dependencies)
        for mutation in ({"event": "damage.dealt"}, {"event_condition": None}):
            bad = bind_semantic_program_runtime(replace(program, **mutation),
                                                 capability_registry=self.registry, profile=PROFILE)
            self.assertFalse(bad["strict"], bad)
        for old, new in (
            ("the greatest number of artifacts an opponent controls", "the greatest number of artifacts players combined control"),
            ("that player controls", "you control jointly with that player"),
        ):
            changed = replace(record, oracle_text=record.oracle_text.replace(old, new))
            compiled = compile_oracle_card(changed, capability_registry=self.registry, capability_profile=PROFILE)
            self.assertTrue(compiled.material_residuals)
        with mock.patch("quorune.compiler.cast_cost_modifier_templates._variable_reduction_metric", return_value=None):
            omitted = compile_oracle_card(record, capability_registry=self.registry, capability_profile=PROFILE)
            self.assertTrue(omitted.material_residuals)
        with mock.patch("quorune.rules.event_player_result_shapes._damaged_player_artifact_treasure_capabilities", return_value=()):
            omitted = compile_oracle_card(record, capability_registry=self.registry, capability_profile=PROFILE)
            self.assertTrue(omitted.material_residuals)

    def test_dragon_pays_the_largest_opponent_count_and_reads_live_damaged_player_artifacts(self):
        game = self.session(997_120_063)
        dragon = self.add(game.engine, CAVERN_HOARD_DRAGON, zone="hand")
        artifacts = self.add_artifacts(game, (6, 2, 4, 3))
        donate = self.add(game.engine, "Donate", zone="hand")
        bounce = self.add(game.engine, "Unsummon", seat="B", zone="hand")
        self.add(game.engine, "Vedalken Orrery")
        secret = self.add(game.engine, "Unsummon", seat="D", zone="hand", ref="hoard-private-d")
        for index in range(3):
            self.add(game.engine, "Island", ref=f"hoard-donate-island-{index}")
        self.add(game.engine, "Island", seat="B", ref="hoard-bounce-island")
        for card in (dragon, donate, bounce):
            self.assert_closed(game, card)
        self.prepare(game, mana={"C": 3, "R": 2})
        self.checkpoint(game)
        self.assertNotIn(secret.ref, str(game.packet("pilot:A", full=True)))
        self.cast_dragon(game, dragon, 3)
        keywords = game.engine._combat_keywords(game.state.cards[dragon.object_id])
        self.assertTrue({"flying", "trample", "haste"}.issubset(keywords), keywords)
        self.assertFalse(self.treasures(game))
        self.attack(game, [(dragon, "B")])
        self.until(game, lambda current: self.trigger_count(current, dragon) == 1)
        trigger, = game.state.stack
        observation = trigger.context[DAMAGED_PLAYER_ARTIFACT_TREASURE_CONTEXT]
        self.assertEqual(("B", 6, None), (observation["player"], trigger.context["amount"],
                                         observation["last_known_count"]))
        self.assertFalse(self.treasures(game))

        gift = artifacts["A"][0]
        self.cast(game, "A", donate, ["B", gift.ref])
        self.resolve_top(game)
        self.assertEqual(("A", "B"), (game.state.cards[gift.object_id].owner,
                                     game.state.cards[gift.object_id].controller))
        self.cast(game, "B", bounce, [dragon.ref])
        self.resolve_top(game)
        self.assertEqual("hand", game.state.cards[dragon.object_id].zone)
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(3, len(self.treasures(game)))
        self.assertEqual((34, 40, 40), tuple(game.state.players[seat].life for seat in "BCD"))
        self.replay(game, load=True)

    def test_dragon_tie_uses_the_count_once_and_preserves_red_payment(self):
        game = self.session(997_601_063)
        dragon = self.add(game.engine, CAVERN_HOARD_DRAGON, zone="hand")
        self.add_artifacts(game, (5, 2, 3, 3))
        self.prepare(game, mana={"C": 4, "R": 2})
        self.checkpoint(game)
        self.cast_dragon(game, dragon, 4)
        self.replay(game, load=True)

    def test_dragon_uses_last_count_after_lethal_damage_eliminates_original_player(self):
        game = self.session(997_800_063)
        dragon = self.add(game.engine, CAVERN_HOARD_DRAGON, zone="hand")
        artifacts = self.add_artifacts(game, (1, 1, 8, 1))
        foreign = artifacts["A"][0]
        game.engine.change_control(foreign.object_id, "B")
        game.state.players["B"].life = 5
        self.prepare(game, mana={"R": 2})
        self.checkpoint(game)
        self.cast_dragon(game, dragon, 0)
        self.attack(game, [(dragon, "B")])
        self.until(game, lambda current: self.trigger_count(current, dragon) == 1)
        self.assertFalse(game.state.players["B"].in_game)
        self.assertTrue(all(card.controller != "B" or card.zone != "battlefield"
                            for card in game.state.cards.values()))
        trigger, = game.state.stack
        observation = trigger.context[DAMAGED_PLAYER_ARTIFACT_TREASURE_CONTEXT]
        self.assertEqual(("B", 2), (observation["player"], observation["last_known_count"]))
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(2, len(self.treasures(game)))
        self.replay(game, load=True)


class FixedSpellCostReductionCompilerTests(unittest.TestCase):
    def test_public_stat_aggregate_cost_codec_and_dependency_gate(self):
        import copy
        from quorune.card_programs import compile_card_program, bind_card_program_runtime
        from quorune.rules.capabilities import CapabilityRegistry
        text='This spell costs {X} less to cast, where X is the total power of creatures you control.'
        ir=self.compile(text,363160101)
        self.assertEqual('exact',ir.status,ir.material_residuals)
        node=ir.faces[0].nodes[0]
        self.assertIn('quantity_expression.public_characteristic_aggregate',node.capability_dependencies)
        payload=node.handlers[0]['reduction']['terms'][0]['metric']
        metric=CastReductionMetric.from_dict(payload)
        self.assertEqual(3,metric.schema_version)
        self.assertEqual('sum',metric.aggregate.reduction)
        self.assertEqual(payload,metric.to_dict())
        for field,value in (('schema_version',True),('aggregate',{}),('color','G'),('kind','object_count')):
            with self.assertRaises(ValueError):CastReductionMetric.from_dict({**payload,field:value})
        database=type('NoRulings',(),{'rulings':lambda self,record:()})()
        program=compile_card_program(database,_record(text,363160101),capability_registry=self.capabilities,
            capability_profile='commander_review',trust_level='trusted')
        self.assertTrue(bind_card_program_runtime(program,capability_registry=self.capabilities,profile='commander_review')['strict_capability_ready'])
        raw=read_capability_registry_document(ROOT/'quorune/rules/capability-registry.json')
        altered=copy.deepcopy(raw)
        next(row for row in altered['capabilities'] if row['id']=='quantity_expression.public_characteristic_aggregate').update(status='blocked',blockers=['aggregate withdrawn'])
        self.assertNotEqual('exact',compile_oracle_card(_record(text,363160101),capability_registry=CapabilityRegistry(altered)).status)

    def test_conditional_spell_cost_schema_and_dependencies_fail_closed(self):
        import copy
        from quorune.rules.capabilities import CapabilityRegistry
        from quorune.semantic_runtime.cast_costs import ConditionalSpellCostModifierHandler
        text = 'As long as this artifact is tapped, creature spells you cast cost {2} less to cast.'
        compiled = static_fixed_spell_cost_reduction_handler(text)
        self.assertIsNotNone(compiled)
        descriptor = compiled[1]
        handler = ConditionalSpellCostModifierHandler()
        handler.validate(descriptor)
        for field, value in (('schema_version', True), ('unknown', True)):
            with self.assertRaises(SemanticNodeError):
                handler.validate({**descriptor, field:value})
        for altered in (
            text.replace('this artifact is tapped', 'the top card of your library is blue'),
            text.replace('{2}', '{X}'), text.replace('creature spells', 'spells of the chosen type'),
            text+' Draw a card.',
            text.replace('creature spells', 'As long as you have no cards in hand, creature spells'),
        ):
            self.assertIsNone(static_fixed_spell_cost_reduction_handler(altered))
        raw = read_capability_registry_document(ROOT/'quorune/rules/capability-registry.json')
        for capability in (FIXED_SPELL_COST_REDUCTION_CAPABILITY_ID, 'continuous.characteristics.fixed_public_state'):
            altered = copy.deepcopy(raw)
            next(row for row in altered['capabilities'] if row['id']==capability).update(status='blocked', blockers=['conditional cost dependency withdrawal'])
            self.assertNotEqual('exact', compile_oracle_card(_record(text,363080004), capability_registry=CapabilityRegistry(altered)).status)
        with mock.patch('quorune.compiler.public_state_queries.fixed_public_state_parts', return_value=None):
            self.assertIsNone(static_fixed_spell_cost_reduction_handler(text))

    def test_conditional_spell_cost_keeps_public_condition_and_existing_modifier(self):
        from quorune.card_programs import compile_card_program, bind_card_program_runtime
        from quorune.semantic_runtime.cast_costs import default_cast_cost_component_registry
        legacy = static_fixed_spell_cost_reduction_handler('During your turn, spells you cast cost {1} less to cast.')
        self.assertIsNotNone(legacy)
        self.assertEqual(FIXED_SPELL_COST_REDUCTION_HANDLER_ID, legacy[1]['handler_id'])
        self.assertNotIn('source_condition', legacy[1])
        cases = (
            ('As long as this artifact is tapped, creature spells you cast cost {2} less to cast.', 'source_matches_query'),
            ('Noncreature spells you cast cost {1} less to cast as long as there are three or more Lesson cards in your graveyard.', 'query_count_at_least'),
            ('As long as you have no cards in hand, spells your opponents cast cost {1} more to cast.', 'controller_hand_count_at_most'),
        )
        for index, (text, condition_kind) in enumerate(cases):
            with self.subTest(text=text):
                card = _record(text, 363080001+index)
                ir = compile_oracle_card(card, capability_registry=self.capabilities, capability_profile='commander_review')
                self.assertEqual('exact', ir.status, ir.material_residuals)
                node = ir.faces[0].nodes[0]
                self.assertEqual(text, node.text)
                descriptor = node.handlers[0]
                self.assertEqual('modification.cast-cost.public-state.v1', descriptor['handler_id'])
                self.assertEqual(condition_kind, descriptor['source_condition']['kind'])
                self.assertIn('current_ability_fragment_required', node.runtime_coverage)
                default_cast_cost_component_registry().validate(descriptor)
                program = compile_card_program(type('NoRulings', (), {'rulings':lambda self, record:()})(), card,
                    capability_registry=self.capabilities, capability_profile='commander_review', trust_level='trusted')
                self.assertTrue(bind_card_program_runtime(program, capability_registry=self.capabilities,
                    profile='commander_review')['strict_capability_ready'])

    @classmethod
    def setUpClass(cls):
        cls.capabilities = load_default_capability_registry()

    def compile(self, text: str, suffix: int):
        return compile_oracle_card(
            _record(text, suffix),
            capability_registry=self.capabilities,
            capability_profile="commander_review",
        )

    def test_current_fixed_reducer_descriptor_binds_registered_schema(self):
        from quorune.card_programs.adapters import compile_best_available_card_program
        from quorune.card_programs import bind_card_program_runtime
        from quorune.semantics import SemanticRegistry
        generic=_record('Red creature spells you cast cost {1} less to cast.',23711812)
        database=type('Rulings',(),{'rulings':lambda self,record:()})()
        program=compile_best_available_card_program(database,generic,semantic_registry=SemanticRegistry(),capability_registry=self.capabilities,capability_profile='commander_review')
        binding=bind_card_program_runtime(program,capability_registry=self.capabilities,profile='commander_review')
        self.assertTrue(binding['strict_capability_ready'],binding['blockers'])

    def test_fixed_spell_reducers_compile_typed_query_descriptors(self):
        cases = (
            (
                "Instant and sorcery spells you cast cost {1} less to cast.",
                {"types_any": ["instant", "sorcery"]},
            ),
            (
                "White spells and black spells you cast cost {1} less to cast.",
                {"colors_any": ["B", "W"]},
            ),
            (
                "Cleric, Rogue, Warrior, and Wizard spells you cast cost {1} less to cast.",
                {"subtypes_any": ["cleric", "rogue", "warrior", "wizard"]},
            ),
            (
                "Colorless Eldrazi spells you cast cost {2} less to cast.",
                {"colorless": True, "subtypes_all": ["eldrazi"]},
            ),
            (
                "Noncreature spells you cast cost {1} less to cast.",
                {"excluded_types": ["creature"]},
            ),
            (
                "Spells you cast cost {1} less to cast.",
                {},
            ),
        )
        for index, (text, expected) in enumerate(cases, 1):
            with self.subTest(text=text):
                ir = self.compile(text, 601_500_000 + index)
                self.assertEqual("exact", ir.status, ir.material_residuals)
                node = ir.faces[0].nodes[0]
                self.assertEqual(
                    "public-fixed-spell-cost-modifier-v1",
                    node.template_id,
                )
                self.assertEqual(FIXED_SPELL_COST_REDUCTION_EVENT, node.event)
                self.assertEqual(
                    (FIXED_SPELL_COST_REDUCTION_CAPABILITY_ID,),
                    node.capability_dependencies,
                )
                self.assertEqual(
                    (
                        "static_ability",
                        "current_ability_fragment_required",
                    ),
                    node.runtime_coverage,
                )
                descriptor = node.handlers[0]
                self.assertEqual(
                    FIXED_SPELL_COST_REDUCTION_HANDLER_ID,
                    descriptor["handler_id"],
                )
                predicate = descriptor["modifier"]["predicates_any"][0]
                for field, value in expected.items():
                    self.assertEqual(value, predicate[field])

    def test_unsupported_spell_reduction_grammar_remains_residual(self):
        unsupported = (
            "This spell costs {2} less to cast if it targets a creature with power X or greater.",
            "This spell costs {1} less to cast for each card you've scried this turn.",
            "This spell costs {X} less to cast, where X is the total power of creature cards in your hand.",
            "This spell costs {1} less to cast for each card with an Adventure in your graveyard.",
            "Spells you cast of the chosen type cost {1} less to cast for each opponent.",
        )
        for index, text in enumerate(unsupported, 1):
            with self.subTest(text=text):
                ir = self.compile(text, 601_501_000 + index)
                self.assertNotEqual("exact", ir.status)
                self.assertTrue(ir.material_residuals)
                self.assertFalse(
                    any(
                        node.event == FIXED_SPELL_COST_REDUCTION_EVENT
                        for node in ir.faces[0].nodes
                    )
                )

    def test_self_reducers_compile_closed_public_metrics(self):
        cases = (
            (
                "This spell costs {2} less to cast if you control a Wizard.",
                "fixed_public_threshold",
                {"GENERIC": 2},
            ),
            (
                "This spell costs {1} less to cast for each creature card in your graveyard.",
                "object_count",
                {"GENERIC": 1},
            ),
            (
                "This spell costs {X} less to cast, where X is the total mana value of noncreature artifacts you control.",
                "total_mana_value",
                {"GENERIC": 1},
            ),
            (
                "This spell costs {3} less to cast if a creature died this turn.",
                "turn_fact",
                {"GENERIC": 3},
            ),
            (
                "This spell costs {X} less to cast, where X is your devotion to blue. (Each {U} in the mana costs of permanents you control counts toward your devotion to blue.)",
                "devotion",
                {"GENERIC": 1},
            ),
            (
                "This spell costs {G} less to cast for each green creature you control.",
                "object_count",
                {"G": 1},
            ),
            (
                "Domain — This spell costs {1} less to cast for each basic "
                "land type among lands you control.",
                "domain",
                {"GENERIC": 1},
            ),
        )
        for index, (text, metric, reduction) in enumerate(cases, 1):
            with self.subTest(text=text):
                compiled = self_spell_cost_reduction_handler(text)
                self.assertIsNotNone(compiled)
                ir = self.compile(text, 601_502_000 + index)
                self.assertEqual("exact", ir.status, ir.material_residuals)
                node = ir.faces[0].nodes[0]
                self.assertEqual("self-spell-cost-public-reduction-v1", node.template_id)
                self.assertEqual("all", node.active_zone)
                descriptor = node.handlers[0]
                term = descriptor["reduction"]["terms"][0]
                self.assertEqual(metric, term["metric"]["kind"])
                self.assertEqual(reduction, term["reduction"])

    def test_public_cast_cost_closure_compiles_selected_grammar(self):
        cases = (
            "Spells your opponents cast cost {2} more to cast.",
            "White spells you cast cost {W} more to cast.",
            (
                "Colorless spells you cast with mana value 7 or greater cost "
                "{1} less to cast."
            ),
            (
                "Spells you cast from anywhere other than your hand cost {2} "
                "less to cast."
            ),
            "This spell costs {1} less to cast for each attacking creature.",
            (
                "If an opponent controls seven or more lands, this spell costs "
                "{6} less to cast."
            ),
            (
                "This spell costs {3} less to cast if you've sacrificed a "
                "permanent this turn."
            ),
            (
                "Instant and sorcery spells you cast cost {1} less to cast for "
                "each oil counter on this artifact."
            ),
            (
                "This spell costs {1} less to cast for each creature in your "
                "party."
            ),
            (
                "Vivid — This spell costs {1} less to cast for each color among "
                "permanents you control."
            ),
            (
                "If your life total is less than your starting life total, "
                "this spell costs {X} less to cast, where X is the difference."
            ),
            (
                "This spell costs {X} less to cast, where X is the number of "
                "differently named lands you control."
            ),
        )
        for index, text in enumerate(cases, 1):
            with self.subTest(text=text):
                ir = self.compile(text, 601_502_100 + index)
                self.assertEqual("exact", ir.status, ir.material_residuals)
                self.assertTrue(
                    any(
                        node.event == FIXED_SPELL_COST_REDUCTION_EVENT
                        for node in ir.faces[0].nodes
                    )
                )

    def test_public_cast_cost_closure_excludes_open_metrics(self):
        promoted = self.compile('Spells you cast cost {1} less to cast for each target.', 601502299)
        self.assertEqual('exact', promoted.status, promoted.material_residuals)
        self.assertIn('casting.cost.distinct_target_generic', promoted.faces[0].nodes[0].capability_dependencies)
        excluded = (
            (
                "This spell costs {X} less to cast, where X is the total power "
                "of creature cards in your graveyard."
            ),
            "Spells you cast cost {1} less to cast for each different creature type among its targets.",
            "Spells you cast of the chosen type cost {1} less to cast for each opponent.",
            (
                "This spell costs {1} less to cast for each creature type among "
                "creatures you control. This effect can't reduce the amount of "
                "mana this spell costs by more than {5}."
            ),
        )
        for index, text in enumerate(excluded, 1):
            with self.subTest(text=text):
                ir = self.compile(text, 601_502_200 + index)
                self.assertNotEqual("exact", ir.status)
                self.assertTrue(ir.material_residuals)

    def test_self_reduction_compiler_preserves_opponent_quantification(self):
        cases = (
            (
                "This spell costs {2} less to cast if an opponent has three or more creature cards in their graveyard.",
                CastReductionQueryScope.ANY_OPPONENT,
            ),
            (
                "This spell costs {2} less to cast if an opponent controls no basic lands.",
                CastReductionQueryScope.ANY_OPPONENT,
            ),
            (
                "This spell costs {2} less to cast if your opponents control three or more creatures.",
                CastReductionQueryScope.OPPONENTS_COMBINED,
            ),
        )
        for index, (text, expected_scope) in enumerate(cases, 1):
            with self.subTest(text=text):
                compiled = self_spell_cost_reduction_handler(text)
                self.assertIsNotNone(compiled)
                assert compiled is not None
                descriptor = compiled[1]
                scope = descriptor["reduction"]["terms"][0]["metric"][
                    "queries"
                ][0]["scope"]
                self.assertEqual(expected_scope.value, scope)
                ir = self.compile(text, 601_503_000 + index)
                self.assertEqual("exact", ir.status, ir.material_residuals)

        legacy_compiled = self_spell_cost_reduction_handler(
            "This spell costs {2} less to cast if your opponents control "
            "three or more creatures."
        )
        self.assertIsNotNone(legacy_compiled)
        assert legacy_compiled is not None
        legacy = json.loads(json.dumps(legacy_compiled[1]))
        legacy["reduction"]["terms"][0]["metric"]["queries"][0][
            "scope"
        ] = CastReductionQueryScope.OPPONENT_ZONES.value
        specification = SelfSpellCostReductionHandler().validate(legacy)
        self.assertEqual(
            CastReductionQueryScope.OPPONENT_ZONES,
            specification.terms[0].metric.queries[0].scope,
        )

    def test_self_reduction_descriptor_fails_closed(self):
        compiled = self_spell_cost_reduction_handler(
            "This spell costs {2} less to cast if you control a Wizard."
        )
        self.assertIsNotNone(compiled)
        assert compiled is not None
        descriptor = dict(compiled[1])
        self.assertEqual(
            SELF_SPELL_COST_REDUCTION_HANDLER_ID,
            descriptor["handler_id"],
        )
        SelfSpellCostReductionHandler().validate(descriptor)
        malformed = (
            {**descriptor, "schema_version": True},
            {**descriptor, "event": "resolve"},
            {**descriptor, "unknown": True},
            {
                **descriptor,
                "reduction": {
                    **descriptor["reduction"],
                    "terms": [],
                },
            },
            {
                **descriptor,
                "reduction": {
                    **descriptor["reduction"],
                    "terms": [
                        {
                            **descriptor["reduction"]["terms"][0],
                            "reduction": {"GENERIC": -1},
                        }
                    ],
                },
            },
            {
                **descriptor,
                "reduction": {
                    **descriptor["reduction"],
                    "terms": [
                        {
                            **descriptor["reduction"]["terms"][0],
                            "metric": {
                                **descriptor["reduction"]["terms"][0][
                                    "metric"
                                ],
                                "queries": [
                                    {
                                        **descriptor["reduction"]["terms"][0][
                                            "metric"
                                        ]["queries"][0],
                                        "scope": "everybody",
                                    }
                                ],
                            },
                        }
                    ],
                },
            },
            {
                **descriptor,
                "reduction": {
                    **descriptor["reduction"],
                    "terms": [
                        {
                            **descriptor["reduction"]["terms"][0],
                            "metric": {
                                **descriptor["reduction"]["terms"][0][
                                    "metric"
                                ],
                                "kind": "object_count",
                                "minimum": None,
                                "queries": [
                                    {
                                        **descriptor["reduction"]["terms"][0][
                                            "metric"
                                        ]["queries"][0],
                                        "scope": (
                                            CastReductionQueryScope.ANY_OPPONENT.value
                                        ),
                                    }
                                ],
                            },
                        }
                    ],
                },
            },
        )
        for value in malformed:
            with self.subTest(value=value):
                with self.assertRaises(SemanticNodeError):
                    SelfSpellCostReductionHandler().validate(value)

    def test_fixed_spell_cost_descriptor_is_strict(self):
        compiled = static_fixed_spell_cost_reduction_handler(
            "Creature spells you cast cost {2} less to cast."
        )
        self.assertIsNotNone(compiled)
        assert compiled is not None
        descriptor = dict(compiled[1])
        spec = FixedSpellCostReductionHandler().validate(descriptor)
        self.assertEqual(2, spec.generic_reduction)
        self.assertEqual(3, descriptor["schema_version"])
        self.assertEqual(("creature",), spec.predicates_any[0].types_all)

        malformed = (
            {**descriptor, "generic_reduction": True},
            {**descriptor, "schema_version": True},
            {**descriptor, "affected_controller": "opponent"},
            {**descriptor, "unknown": True},
            {
                **descriptor,
                "modifier": {
                    **descriptor["modifier"],
                    "predicates_any": [
                        {
                            **descriptor["modifier"]["predicates_any"][0],
                            "zones": ["hand"],
                        }
                    ],
                },
            },
        )
        for value in malformed:
            with self.subTest(value=value):
                with self.assertRaises(SemanticNodeError):
                    FixedSpellCostReductionHandler().validate(value)


    def test_chosen_type_costs_lower_closed_creature_and_colored_spell_scopes(self):
        from types import SimpleNamespace
        from quorune.ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
        from quorune.cast_cost_modifiers import CHOSEN_TYPE_CAST_COST_CAPABILITY
        from quorune.semantic_runtime.chosen_type_cast_costs import ChosenTypeSpellCostModifierHandler

        handler = ChosenTypeSpellCostModifierHandler()
        cases = (
            ("Creature spells of the chosen type cost {2} less to cast.",
             "all_players", ("creature",), {"GENERIC": -2}),
            ("Spells you cast of the chosen type cost {1} less to cast.",
             "source_controller", (), {"GENERIC": -1}),
            ("Spells of the chosen type you cast cost {W}{U}{B}{R}{G} less to cast. "
             "This effect reduces only the amount of colored mana you pay.",
             "source_controller", (), {color: -1 for color in "WUBRG"}),
        )
        for index, (text, payer, types, mana) in enumerate(cases):
            with self.subTest(text=text):
                ir = self.compile(text, 601_537_001 + index)
                self.assertEqual("exact", ir.status, ir.material_residuals)
                node, = ir.faces[0].nodes
                descriptor, = node.handlers
                self.assertIn(CHOSEN_TYPE_CAST_COST_CAPABILITY, node.capability_dependencies)
                self.assertIn(CURRENT_ABILITY_FRAGMENT_COVERAGE, node.runtime_coverage)
                modifier = handler.validate(descriptor)
                self.assertEqual((payer, types, mana), (
                    modifier.affected_controller.value, modifier.predicates_any[0].types_all,
                    dict(modifier.mana_adjustment),
                ))
                self.assertEqual((), handler.lower(descriptor, SimpleNamespace(annotations={})))
                lowered, = handler.lower(descriptor, SimpleNamespace(annotations={"chosen_creature_type": "goblin"}))
                self.assertEqual(("goblin",), lowered.predicates_any[0].subtypes_all)
                with self.assertRaises(SemanticNodeError):
                    handler.lower(descriptor, SimpleNamespace(annotations={"chosen_creature_type": "artifact"}))
        for change in ({"affected_controller": "source_opponents"}, {"maximum_mana_value": 3}):
            with self.subTest(change=change), self.assertRaises(SemanticNodeError):
                handler.validate({**descriptor, "modifier": {**descriptor["modifier"], **change}})

    def test_chosen_type_costs_reject_open_qualifiers_and_missing_authority(self):
        from quorune.cast_cost_modifiers import CHOSEN_TYPE_CAST_COST_CAPABILITY
        from quorune.rules.capabilities import CapabilityRegistry

        text = "Creature spells of the chosen type cost {2} less to cast."
        invalid = (
            text.replace("{2}", "{X}"), text.replace("chosen type", "chosen color"),
            text.replace("{2}", "{R}"), text[:-1] + " if it is your turn.",
        )
        for index, clause in enumerate(invalid):
            self.assertNotEqual("exact", self.compile(clause, 601_537_010 + index).status)
        self.assertEqual("exact", self.compile(text, 601_537_016).status)
        with mock.patch("quorune.compiler.chosen_type_cast_costs.chosen_type_spell_cost_handler", return_value=None):
            self.assertNotEqual("exact", self.compile(text, 601_537_017).status)
        raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        next(row for row in raw["capabilities"] if row["id"] == CHOSEN_TYPE_CAST_COST_CAPABILITY).update(
            status="blocked", blockers=["Chosen type cost withdrawal witness"],
        )
        ir = compile_oracle_card(_record(text, 601_537_018), capability_registry=CapabilityRegistry(raw))
        self.assertNotEqual("exact", ir.status)


class FixedSpellCostReductionRuntimeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        database = Path(cls.temporary.name) / "fixed-spell-costs.sqlite3"
        build_fixture_database(
            [
                ROOT / "tests" / "fixtures" / "scryfall-exact-lists.json",
                ROOT / "tests" / "fixtures" / "bestow-cards.json",
                ROOT / "tests" / "fixtures" / "kicker-rules-cards.json",
                FIXTURE_PATH,
                SELF_REDUCTION_FIXTURE_PATH,
            ],
            database,
        )
        cls.db = CardDatabase(database)
        cls.mishra, cls.zimone = load_fixture_decks(cls.db)
        cls.capabilities = load_default_capability_registry()
        cls.prepared_rules_by_players = {}

    @classmethod
    def tearDownClass(cls):
        cls.prepared_rules_by_players.clear()
        cls.db.close()
        cls.temporary.cleanup()

    def session(self, seed: int, *, players: int = 2):
        return make_rules_fixture_session(
            self.db, self.mishra, self.zimone, seed=seed, players=players,
            prepared_rules_by_players=self.prepared_rules_by_players,
        )

    def add_card(
        self,
        session,
        *,
        name: str,
        ref: str,
        seat: str = "B",
        zone: str = "hand",
        controller: str | None = None,
        register_exact: bool = False,
    ):
        engine = session.engine
        record = self.db.lookup(name)
        card = CardInstance(
            object_id=f"fixture:{ref}",
            ref=ref,
            oracle_id=record.oracle_id,
            printed_name=record.name,
            owner=seat,
            controller=controller or seat,
            zone=zone,
            zone_timestamp=engine.state.event_sequence + 1,
            acquired_control_turn_count=-1,
            known_to=list(engine.seats) if zone != "hand" else [seat],
            revealed_to=list(engine.seats) if zone != "hand" else [],
        )
        engine.state.cards[card.object_id] = card
        engine.state.players[seat].zones[zone].append(card.object_id)
        register_generated_programs(
            self.db,
            engine.semantics,
            (record,),
            capability_registry=self.capabilities,
            capability_profile=engine.state.config.review_profile,
            promote_exact_runtime_handlers=True,
            promote_exact_effect_programs=True,
            promote_exact_trigger_programs=register_exact,
            promote_exact_capability_declarations=register_exact,
        )
        return card

    @staticmethod
    def prepare_main(session, seat: str = "B") -> None:
        prepare_fixture_main_phase(session, seat)

    @staticmethod
    def cast_action(engine, card, seat: str = "B"):
        return next(
            action
            for action in engine._priority_action_hints(seat)["actions"]
            if action.get("card") == card.ref and action.get("action") == "cast"
        )

    @classmethod
    def cost_option(cls, engine, card, option_id: str = "normal"):
        action = cls.cast_action(engine, card)
        return next(
            option
            for option in action["cost_options"]
            if option["id"] == option_id
        )

    @staticmethod
    def resolve_stack_with_passes(session) -> None:
        for _ in range(12):
            if not session.engine.state.stack:
                return
            principal = session.pending_principals()[0]
            result = session.act(principal, {"action_id": "pass"})
            if not result.ok:
                raise AssertionError(result.summary)
        raise AssertionError("Reduced spell did not resolve")

    def test_runtime_cost_reductions_stack_and_floor_generic(self):
        session = self.session(601_510_001)
        engine = session.engine
        for index in range(3):
            self.add_card(
                session,
                name="Goblin Electromancer",
                ref=f"REDUCE-{index}",
                zone="battlefield",
            )
        spell = self.add_card(session, name="Divination", ref="DIVINATION")
        engine.state.players["B"].mana_pool["U"] = 1
        self.prepare_main(session)

        option = self.cost_option(engine, spell)
        self.assertEqual(0, option["requirements"]["GENERIC"])
        self.assertEqual(1, option["requirements"]["U"])

    def test_self_reduction_offer_and_commit_share_public_query(self):
        session = self.session(601_520_001)
        engine = session.engine
        counted = self.add_card(
            session,
            name="Birds of Paradise",
            ref="COUNTED-CREATURE",
            zone="graveyard",
        )
        spell = self.add_card(
            session,
            name="Public Census Spell Fixture",
            ref="CENSUS-SPELL",
        )
        engine.state.players["B"].mana_pool.update({"C": 5, "U": 1})
        self.prepare_main(session)

        action = self.cast_action(engine, spell)
        option = next(value for value in action["cost_options"] if value["id"] == "normal")
        self.assertEqual(5, option["requirements"]["GENERIC"])
        result = session.act("pilot:B", {"action_id": action["id"]})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual("stack", spell.zone)
        self.assertEqual("graveyard", counted.zone)

    def test_public_cast_cost_vectors_counts_and_replay_share_total_cost_owner(self):
        session = self.session(601_520_011)
        engine = session.engine
        colored_source = self.add_card(
            session,
            name="Public Colored Cost Source Fixture",
            ref="COLORED-COST-SOURCE",
            zone="battlefield",
        )
        oil_source = self.add_card(
            session,
            name="Public Oil Cost Source Fixture",
            ref="OIL-COST-SOURCE",
            zone="battlefield",
        )
        oil_source.counters["oil"] = 2
        spell = self.add_card(
            session,
            name="Public White Spell Fixture",
            ref="PUBLIC-WHITE-SPELL",
        )
        engine.state.players["B"].mana_pool.update({"C": 1, "W": 1})
        self.prepare_main(session)

        stale_action = self.cast_action(engine, spell)
        option = next(
            value
            for value in stale_action["cost_options"]
            if value["id"] == "normal"
        )
        self.assertEqual(1, option["requirements"]["GENERIC"])
        self.assertEqual(1, option["requirements"]["W"])

        engine.change_control(
            colored_source.object_id,
            "A",
            reason="public colored cost applicability witness",
        )
        engine.state.players["B"].mana_pool["W"] = 2
        before_stale = authoritative_state_hash(engine.state)
        stale = session.act("pilot:B", {"action_id": stale_action["id"]})
        self.assertFalse(stale.ok)
        self.assertEqual(before_stale, authoritative_state_hash(engine.state))
        self.assertEqual("hand", spell.zone)
        self.assertEqual(2, self.cost_option(engine, spell)["requirements"]["W"])
        engine.change_control(
            colored_source.object_id,
            "B",
            reason="restore public colored cost applicability",
        )
        engine.state.players["B"].mana_pool["W"] = 1
        action = self.cast_action(engine, spell)
        session.initial_checkpoint = checkpoint_envelope(engine.state)
        session.commands.clear()
        session.decisions.clear()
        result = session.act("pilot:B", {"action_id": action["id"]})
        self.assertTrue(result.ok, result.summary)
        committed_spell = engine._resolve_object(
            "B",
            spell.ref,
            zones={"stack"},
        )
        self.assertEqual(
            "stack",
            committed_spell.zone,
            (result.summary, engine.state.pending_decision),
        )
        self.resolve_stack_with_passes(session)
        expected_hash = authoritative_state_hash(engine.state)
        with tempfile.TemporaryDirectory() as temporary:
            game_dir = Path(temporary) / "public-cast-cost-vector-replay"
            session.save(game_dir)
            replay = replay_record(game_dir, self.db, verify=True)
        self.assertTrue(replay["ok"], replay)
        self.assertEqual(expected_hash, replay["final_state_hash"])

        party_session = self.session(601_520_012)
        party_engine = party_session.engine
        party_spell = self.add_card(
            party_session,
            name="Public Party Cost Spell Fixture",
            ref="PUBLIC-PARTY-SPELL",
        )
        members = []
        for index, subtype in enumerate(
            ("Cleric", "Rogue", "Warrior", "Wizard")
        ):
            member = self.add_card(
                party_session,
                name="Birds of Paradise",
                ref=f"PARTY-{index}",
                zone="battlefield",
            )
            member.annotations["copy_overrides"] = {
                "type_line": f"Creature — {subtype}"
            }
            members.append(member)
        party_engine.state.players["B"].mana_pool.update({"C": 2, "U": 1})
        self.prepare_main(party_session)
        self.assertEqual(
            1,
            self.cost_option(party_engine, party_spell)["requirements"][
                "GENERIC"
            ],
        )
        members[-1].phased_out = True
        party_engine.permissions.invalidate_current()
        self.assertEqual(
            2,
            self.cost_option(party_engine, party_spell)["requirements"][
                "GENERIC"
            ],
        )

    def party_member(self, session, ref, roles, *, seat="B", zone="battlefield"):
        card = self.add_card(
            session, name="Birds of Paradise", ref=ref, zone=zone, seat=seat,
        )
        card.annotations["copy_overrides"] = {"type_line": f"Creature — {roles}"}
        return card

    def test_party_counts_automatically_from_zero_to_four(self):
        from common import assert_fixture_replays

        session = self.session(601_520_051, players=3)
        engine = session.engine
        spell = self.add_card(
            session, name="Public Party Cost Spell Fixture", ref="PRIVATE-PARTY-SPELL",
        )
        members = [
            self.party_member(session, f"PARTY-AUTO-{role}", role)
            for role in ("Cleric", "Rogue", "Warrior", "Wizard")
        ]
        self.party_member(session, "OTHER-WIZARD", "Wizard", seat="A")
        self.party_member(session, "UNRELATED", "Bird")
        noncreature = self.party_member(session, "KINDRED", "Warrior")
        noncreature.annotations["copy_overrides"] = {"type_line": "Kindred Artifact — Warrior"}
        hidden = self.party_member(session, "PRIVATE-ROGUE", "Rogue", zone="hand")
        engine.state.players["B"].mana_pool.update({"C": 5, "U": 1})
        self.prepare_main(session)
        for count in range(5):
            with self.subTest(count=count):
                for index, member in enumerate(members):
                    member.phased_out = index >= count
                engine.permissions.invalidate_current()
                before = authoritative_state_hash(engine.state)
                party = PartyRoles.for_player(engine, "B")
                self.assertEqual(count, party.size)
                self.assertIs(count == 4, party.full)
                from quorune.turn_priority_owner import inspection_telemetry_scope
                with inspection_telemetry_scope(engine.state):
                    option = self.cost_option(engine, spell)
                self.assertEqual(5 - count, option["requirements"]["GENERIC"])
                self.assertEqual(1, option["requirements"]["U"])
                self.assertEqual(before, authoritative_state_hash(engine.state))

        # Identical subtypes on distinct bodies do not fill different slots.
        for member in members:
            member.annotations["copy_overrides"] = {"type_line": "Creature — Cleric"}
        engine.permissions.invalidate_current()
        party = PartyRoles.for_player(engine, "B")
        self.assertEqual(1, party.size)
        self.assertFalse(party.full)
        self.assertEqual(4, self.cost_option(engine, spell)["requirements"]["GENERIC"])
        # Cast at exactly the four-member price without declaring a party.
        for member, role in zip(members, ("Cleric", "Rogue", "Warrior", "Wizard")):
            member.annotations["copy_overrides"] = {"type_line": f"Creature — {role}"}
        # A fifth eligible body cannot reduce the spell any further.
        self.party_member(session, "PARTY-EXTRA", "Cleric Rogue Warrior Wizard")
        engine.state.players["B"].mana_pool["C"] = 1
        self.prepare_main(session)
        self.assertEqual(4, PartyRoles.for_player(engine, "B").size)
        self.assertEqual(1, self.cost_option(engine, spell)["requirements"]["GENERIC"])
        observer = session.packet("pilot:C", full=True)
        self.assertIsNone(observer["decision"])
        self.assertNotIn(hidden.ref, json.dumps(observer))
        self.assertNotIn(spell.ref, json.dumps(observer))
        actions = session.packet("pilot:B", full=True)["decision"]["ctx"]["legal"]["actions"]
        action = next(
            item for item in actions
            if item.get("kind") == "cast" and item.get("card") == spell.ref
        )
        session.initial_checkpoint = checkpoint_envelope(engine.state)
        session.commands.clear()
        session.decisions.clear()
        result = session.act("pilot:B", {"action_id": action["id"], "pay": "auto"})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual("stack", engine.state.cards[spell.object_id].zone)
        self.resolve_stack_with_passes(session)
        self.assertEqual("graveyard", engine.state.cards[spell.object_id].zone)
        assert_fixture_replays(self, session, self.db, "automatic-full-party")

    def test_party_multitype_count_matches_exhaustive_assignments(self):
        from itertools import combinations, combinations_with_replacement, product

        roles = ("cleric", "rogue", "warrior", "wizard")
        # Every multiset of four subtype profiles, including empty slots for
        # smaller parties. Enumerate choices independently of the mask solver.
        profiles = [
            subset
            for n in range(len(roles) + 1)
            for subset in combinations(roles, n)
        ]
        for group in combinations_with_replacement(profiles, 4):
            choices = [(None, *profile) for profile in group]
            expected = max(
                len(set(assignment) - {None})
                for assignment in product(*choices)
            )
            candidates = tuple(
                (str(index), frozenset(profile))
                for index, profile in enumerate(group) if profile
            )
            party = PartyRoles(candidates)
            self.assertEqual(expected, party.size, group)
            self.assertEqual(expected == 4, party.full, group)
            self.assertEqual(expected, PartyRoles(candidates[::-1]).size, group)

    def test_party_candidates_require_unique_identities_and_closed_roles(self):
        flexible = ("one@0", frozenset(("wizard", "cleric")))
        self.assertEqual(1, PartyRoles((flexible,)).size)
        for candidates in (
            (flexible, flexible),
            (flexible, ("one@0", frozenset(("rogue",)))),
            (("two@0", frozenset(("bird",))),),
            (("two@0", frozenset()),),
            (("two@0", {"wizard"}),),
        ):
            with self.subTest(candidates=candidates):
                with self.assertRaises(SelfCastReductionError):
                    PartyRoles(candidates)

    def test_party_choices_are_optional_and_scoped_to_each_player(self):
        from quorune import CommanderSession

        session = self.session(601_520_052, players=3)
        engine = session.engine
        flexible = self.party_member(session, "CHOOSE-FLEX", "Cleric Wizard")
        cleric = self.party_member(session, "CHOOSE-CLERIC", "Cleric")
        warrior = self.party_member(session, "CHOOSE-WARRIOR", "Warrior")
        rogue = self.party_member(session, "CHOOSE-ROGUE", "Rogue")
        other = self.party_member(session, "CHOOSE-OTHER", "Rogue", seat="A")
        third = self.party_member(session, "CHOOSE-THIRD", "Wizard", seat="C")
        secret = self.party_member(session, "SECRET-WIZARD", "Wizard", zone="hand")
        self.prepare_main(session)
        session.initial_checkpoint = checkpoint_envelope(engine.state)
        session.commands.clear()
        session.decisions.clear()
        before = authoritative_state_hash(engine.state)
        wizard_choice = ("wizard", flexible.logical_object_id)
        cleric_choice = ("cleric", cleric.logical_object_id)
        warrior_choice = ("warrior", warrior.logical_object_id)
        rogue_choice = ("rogue", rogue.logical_object_id)
        for seat in ("A", "B", "C"):
            self.assertEqual((), PartyRoles.choose(engine, seat, ()))
        self.assertEqual(
            (other.logical_object_id,),
            PartyRoles.choose(engine, "A", (("rogue", other.logical_object_id),)),
        )
        self.assertEqual(
            (third.logical_object_id,),
            PartyRoles.choose(engine, "C", (("wizard", third.logical_object_id),)),
        )
        # Filling only one of four available slots is legal, even when that
        # choice prevents a full matching. It cannot change the automatic size.
        self.assertTrue(PartyRoles.for_player(engine, "B").full)
        self.assertEqual(
            (flexible.logical_object_id,),
            PartyRoles.choose(engine, "B", (("cleric", flexible.logical_object_id),)),
        )
        self.assertTrue(PartyRoles.for_player(engine, "B").full)
        chosen = (wizard_choice, cleric_choice, warrior_choice, rogue_choice)
        expected = tuple(
            member.logical_object_id for member in (cleric, rogue, warrior, flexible)
        )
        self.assertEqual(expected, PartyRoles.choose(engine, "B", chosen))
        self.assertEqual(expected, PartyRoles.choose(engine, "B", chosen[::-1]))
        self.assertEqual(before, authoritative_state_hash(engine.state))
        observer = session.packet("pilot:C", full=True)
        self.assertIsNone(observer["decision"])
        self.assertNotIn(secret.ref, json.dumps(observer))
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "optional-party"
            session.save(path)
            resumed = CommanderSession.load(self.db, path)
            self.assertEqual(before, authoritative_state_hash(resumed.state))
            self.assertEqual(expected, PartyRoles.choose(resumed.engine, "B", chosen))
            self.assertTrue(PartyRoles.for_player(resumed.engine, "B").full)
            # A logical ID alone does not preserve eligibility. Revalidate
            # against current characteristics, even without a zone transition.
            restored = resumed.engine
            current = restored.state.cards[flexible.object_id]
            metric = CastReductionMetric(kind=CastReductionMetricKind.PARTY_SIZE, schema_version=2)
            for phased, type_line in (
                (True, "Creature — Cleric Wizard"),
                (False, "Creature — Cleric"),
                (False, "Kindred Artifact — Wizard"),
            ):
                with self.subTest(phased=phased, type_line=type_line):
                    current.phased_out = phased
                    current.annotations["copy_overrides"] = {"type_line": type_line}
                    restored.permissions.invalidate_current()
                    before = authoritative_state_hash(restored.state)
                    self.assertEqual(wizard_choice[1], current.logical_object_id)
                    self.assertFalse(PartyRoles.for_player(restored, "B").full)
                    self.assertEqual(3, cast_reduction_multiplier(restored, "B", metric))
                    with self.assertRaises(SelfCastReductionError):
                        PartyRoles.choose(restored, "B", chosen)
                    self.assertEqual(before, authoritative_state_hash(restored.state))
            current.annotations["copy_overrides"] = {"type_line": "Creature — Wizard"}
            restored.permissions.invalidate_current()
            self.assertEqual(4, cast_reduction_multiplier(restored, "B", metric))
            self.assertEqual(expected, PartyRoles.choose(restored, "B", chosen))

    def test_party_choices_reject_ineligible_and_stale_members_atomically(self):
        session = self.session(601_520_053, players=3)
        engine = session.engine
        flexible = self.party_member(session, "INVALID-FLEX", "Cleric Wizard")
        cleric = self.party_member(session, "INVALID-CLERIC", "Cleric")
        rival = self.party_member(session, "INVALID-RIVAL", "Wizard", seat="C")
        hidden = self.party_member(session, "INVALID-HIDDEN", "Wizard", zone="hand")
        phased = self.party_member(session, "INVALID-PHASED", "Wizard")
        phased.phased_out = True
        self.prepare_main(session)
        wizard = ("wizard", flexible.logical_object_id)
        first = ("cleric", cleric.logical_object_id)
        also_cleric = ("cleric", flexible.logical_object_id)
        invalid = (
            (first, also_cleric),
            (wizard, also_cleric),
            (first, ("wizard", rival.logical_object_id)),
            (first, ("wizard", hidden.logical_object_id)),
            (first, ("wizard", phased.logical_object_id)),
            (first, ("warrior", flexible.logical_object_id)),
            (first, ("bird", flexible.logical_object_id)),
            (first, ("wizard", flexible.object_id)),
            (first, ("wizard",)),
            (first, ("wizard", None)),
            (first, ("wizard", [])),
            {"wizard": flexible.logical_object_id},
        )
        for choices in invalid:
            with self.subTest(choices=choices):
                before = authoritative_state_hash(engine.state)
                with self.assertRaisesRegex(SelfCastReductionError, "Invalid party choice"):
                    PartyRoles.choose(engine, "B", choices)
                self.assertEqual(before, authoritative_state_hash(engine.state))
        with self.assertRaises(SelfCastReductionError):
            PartyRoles.choose(engine, "missing", ())

        self.assertEqual(
            (cleric.logical_object_id, flexible.logical_object_id),
            PartyRoles.choose(engine, "B", (first, wizard)),
        )
        engine.move_card(flexible.object_id, "exile", reason="Leave the party")
        flexible = engine.move_card(
            flexible.object_id, "battlefield", controller="B", reason="Return to play",
        )
        flexible.annotations["copy_overrides"] = {"type_line": "Creature — Cleric Wizard"}
        engine.permissions.invalidate_current()
        self.assertNotEqual(wizard[1], flexible.logical_object_id)
        before = authoritative_state_hash(engine.state)
        with self.assertRaises(SelfCastReductionError):
            PartyRoles.choose(engine, "B", (first, wizard))
        self.assertEqual(before, authoritative_state_hash(engine.state))
        current = ("wizard", flexible.logical_object_id)
        self.assertEqual(
            (flexible.logical_object_id,),
            PartyRoles.choose(engine, "B", (current,)),
        )
        # The caller may already have changed control while resolving an
        # effect. A now-invalid selection must abort the whole transaction.
        before = authoritative_state_hash(engine.state)
        with self.assertRaisesRegex(SelfCastReductionError, "Invalid party choice"):
            with engine.transaction():
                engine.change_control(flexible.object_id, "A", reason="Pending transfer")
                self.assertEqual(1, PartyRoles.for_player(engine, "B").size)
                PartyRoles.choose(engine, "B", (first, current))
        self.assertEqual(before, authoritative_state_hash(engine.state))
        flexible = engine.state.cards[flexible.object_id]
        self.assertEqual("B", flexible.controller)
        self.assertEqual(2, PartyRoles.for_player(engine, "B").size)

        engine.change_control(flexible.object_id, "A", reason="Party control change")
        before = authoritative_state_hash(engine.state)
        with self.assertRaises(SelfCastReductionError):
            PartyRoles.choose(engine, "B", (current,))
        self.assertEqual(before, authoritative_state_hash(engine.state))
        self.assertEqual(
            (flexible.logical_object_id,),
            PartyRoles.choose(engine, "A", (current,)),
        )

    def test_party_size_uses_maximum_distinct_creature_assignment(self):
        session = self.session(601_520_016)
        engine = session.engine
        spell = self.add_card(
            session,
            name="Public Party Cost Spell Fixture",
            ref="PARTY-MATCHING-SPELL",
        )
        members = [
            self.add_card(
                session,
                name="Birds of Paradise",
                ref=f"PARTY-MATCHING-{index}",
                zone="battlefield",
            )
            for index in range(4)
        ]
        member_ids = {member.object_id for member in members}
        engine.state.players["B"].mana_pool.update({"C": 5, "U": 1})
        self.prepare_main(session)

        def configure(*type_lines: str) -> None:
            for index, member in enumerate(members):
                member.phased_out = index >= len(type_lines)
                if index < len(type_lines):
                    member.annotations["copy_overrides"] = {
                        "type_line": type_lines[index]
                    }
            engine.permissions.invalidate_current()

        def generic_requirement() -> int:
            return self.cost_option(engine, spell)["requirements"]["GENERIC"]

        configure("Creature — Cleric Wizard")
        self.assertEqual(4, generic_requirement())
        configure("Creature — Cleric Rogue Warrior Wizard")
        self.assertEqual(4, generic_requirement())
        configure(
            "Creature — Warrior",
            "Creature — Warrior",
            "Creature — Cleric Rogue Wizard",
        )
        self.assertEqual(3, generic_requirement())
        configure("Creature — Cleric", "Creature — Cleric Wizard")
        self.assertEqual(3, generic_requirement())
        battlefield = engine.state.players["B"].zones["battlefield"]
        other_ids = [object_id for object_id in battlefield if object_id not in member_ids]
        battlefield[:] = [
            *other_ids,
            members[1].object_id,
            members[0].object_id,
            members[2].object_id,
            members[3].object_id,
        ]
        engine.permissions.invalidate_current()
        self.assertEqual(3, generic_requirement())
        configure(
            "Creature — Cleric",
            "Creature — Rogue",
            "Creature — Warrior",
            "Creature — Wizard",
        )
        self.assertEqual(1, generic_requirement())

    def test_party_assignment_shares_offer_commit_control_and_replay(self):
        session = self.session(601_520_017)
        engine = session.engine
        spell = self.add_card(
            session,
            name="Public Party Cost Spell Fixture",
            ref="PARTY-LIFECYCLE-SPELL",
        )
        flexible = self.add_card(
            session,
            name="Birds of Paradise",
            ref="PARTY-LIFECYCLE-FLEXIBLE",
            zone="battlefield",
        )
        cleric = self.add_card(
            session,
            name="Birds of Paradise",
            ref="PARTY-LIFECYCLE-CLERIC",
            zone="battlefield",
        )
        flexible.annotations["copy_overrides"] = {
            "type_line": "Creature — Cleric Rogue Warrior Wizard"
        }
        cleric.annotations["copy_overrides"] = {
            "type_line": "Creature — Cleric"
        }
        cleric.phased_out = True
        engine.state.players["B"].mana_pool.update({"C": 5, "U": 1})
        self.prepare_main(session)
        self.assertEqual(
            4,
            self.cost_option(engine, spell)["requirements"]["GENERIC"],
        )

        spell_id = spell.object_id
        flexible_id = flexible.object_id
        cleric_id = cleric.object_id
        engine.state.players["B"].mana_pool["C"] = 3
        underpayment_before = authoritative_state_hash(engine.state)
        with self.assertRaisesRegex(GameRuleError, "payment|pay"):
            with engine.transaction():
                engine._cast(
                    "B",
                    {
                        "card": spell.ref,
                        "pay": "manual",
                        "payment": {"C": 3, "U": 1},
                    },
                )
        self.assertEqual(
            underpayment_before,
            authoritative_state_hash(engine.state),
        )
        self.assertEqual("hand", engine.state.cards[spell_id].zone)

        cleric = engine.state.cards[cleric_id]
        cleric.phased_out = False
        engine.state.players["B"].mana_pool["C"] = 5
        engine.permissions.invalidate_current()
        self.assertEqual(
            3,
            self.cost_option(engine, engine.state.cards[spell_id])[
                "requirements"
            ]["GENERIC"],
        )
        stale_action = self.cast_action(engine, engine.state.cards[spell_id])
        engine.change_control(
            cleric_id,
            "A",
            reason="Party assignment stale-offer witness",
        )
        stale_before = authoritative_state_hash(engine.state)
        stale = session.act(
            "pilot:B",
            {"action_id": stale_action["id"], "pay": "auto"},
        )
        self.assertFalse(stale.ok)
        self.assertEqual(stale_before, authoritative_state_hash(engine.state))
        self.assertEqual("hand", engine.state.cards[spell_id].zone)

        engine.change_control(
            cleric_id,
            "B",
            reason="Restore Party assignment witness",
        )
        flexible = engine.state.cards[flexible_id]
        flexible.phased_out = True
        engine.permissions.invalidate_current()
        self.assertEqual(
            4,
            self.cost_option(engine, engine.state.cards[spell_id])[
                "requirements"
            ]["GENERIC"],
        )
        flexible.phased_out = False
        engine.permissions.invalidate_current()
        self.assertEqual(
            3,
            self.cost_option(engine, engine.state.cards[spell_id])[
                "requirements"
            ]["GENERIC"],
        )

        engine.state.players["B"].mana_pool["C"] = 3
        session.state.pending_decision = None
        engine.permissions.invalidate_current()
        session.state.priority_player = "B"
        engine._grant_priority("B")
        engine.pump()
        action = next(
            action
            for action in session.packet("pilot:B", full=True)["decision"][
                "ctx"
            ]["legal"]["actions"]
            if action.get("kind") == "cast"
            and action.get("card") == engine.state.cards[spell_id].ref
        )
        session.initial_checkpoint = checkpoint_envelope(engine.state)
        session.commands.clear()
        session.decisions.clear()
        cast = session.act(
            "pilot:B",
            {"action_id": action["id"], "pay": "auto"},
        )
        self.assertTrue(cast.ok, cast.summary)
        self.assertEqual("stack", engine.state.cards[spell_id].zone)
        self.resolve_stack_with_passes(session)
        expected_hash = authoritative_state_hash(engine.state)
        with tempfile.TemporaryDirectory() as temporary:
            game_dir = Path(temporary) / "party-assignment-replay"
            session.save(game_dir)
            replay = replay_record(game_dir, self.db, verify=True)
        self.assertTrue(replay["ok"], replay)
        self.assertEqual(expected_hash, replay["final_state_hash"])

    def test_any_opponent_graveyard_threshold_is_not_combined_across_opponents(
        self,
    ):
        session = self.session(601_520_007, players=4)
        engine = session.engine
        for seat in ("A", "C", "D"):
            self.add_card(
                session,
                name="Birds of Paradise",
                ref=f"SEPARATE-GRAVEYARD-{seat}",
                seat=seat,
                zone="graveyard",
            )
        spell = self.add_card(
            session,
            name="Any Opponent Graveyard Threshold Spell Fixture",
            ref="ANY-OPPONENT-GRAVEYARD-SPELL",
        )
        engine.state.players["B"].mana_pool.update({"C": 4, "U": 1})
        self.prepare_main(session)

        action = self.cast_action(engine, spell)
        option = next(
            value for value in action["cost_options"] if value["id"] == "normal"
        )
        self.assertEqual(4, option["requirements"]["GENERIC"])
        result = session.act("pilot:B", {"action_id": action["id"]})

        self.assertTrue(result.ok, result.summary)
        self.assertEqual("stack", spell.zone)
        self.assertEqual(0, engine.state.players["B"].mana_pool.get("C", 0))

    def test_public_cost_history_uses_committed_discard_sacrifice_and_life(self):
        session = self.session(601_520_013)
        engine = session.engine
        discarded = self.add_card(
            session,
            name="Birds of Paradise",
            ref="HISTORY-DISCARD",
        )
        sacrificed = self.add_card(
            session,
            name="Birds of Paradise",
            ref="HISTORY-SACRIFICE",
            zone="battlefield",
        )
        discard_spell = self.add_card(
            session,
            name="Public Discard History Cost Spell Fixture",
            ref="DISCARD-HISTORY-SPELL",
        )
        sacrifice_spell = self.add_card(
            session,
            name="Public Sacrifice History Cost Spell Fixture",
            ref="SACRIFICE-HISTORY-SPELL",
        )
        life_spell = self.add_card(
            session,
            name="Public Life Gain Cost Spell Fixture",
            ref="LIFE-HISTORY-SPELL",
        )
        engine.move_card(
            discarded.object_id,
            "graveyard",
            transition_kind=ZoneTransitionKind.DISCARD,
            semantic_events=True,
            log=False,
        )
        engine.move_card(
            sacrificed.object_id,
            "graveyard",
            transition_kind=ZoneTransitionKind.SACRIFICE,
            semantic_events=True,
            log=False,
        )
        commit_life_changes(
            engine,
            plan_life_changes(engine, (LifeChange("B", 2),)),
        )
        engine.state.players["B"].mana_pool.update({"C": 20, "U": 3})
        self.prepare_main(session)

        self.assertEqual(
            3,
            self.cost_option(engine, discard_spell)["requirements"]["GENERIC"],
        )
        self.assertEqual(
            2,
            self.cost_option(engine, sacrifice_spell)["requirements"]["GENERIC"],
        )
        self.assertEqual(
            3,
            self.cost_option(engine, life_spell)["requirements"]["GENERIC"],
        )
        self.assertEqual(1, len(engine._current_turn_history("card_discarded")))
        self.assertEqual(
            1,
            len(engine._current_turn_history("permanent_sacrificed")),
        )
        self.assertEqual(2, engine._current_turn_history("player_gained_life")[0].amount)

        action = self.cast_action(engine, discard_spell)
        session.initial_checkpoint = checkpoint_envelope(engine.state)
        session.commands.clear()
        session.decisions.clear()
        result = session.act("pilot:B", {"action_id": action["id"]})
        self.assertTrue(result.ok, result.summary)
        self.resolve_stack_with_passes(session)
        expected_hash = authoritative_state_hash(engine.state)
        with tempfile.TemporaryDirectory() as temporary:
            game_dir = Path(temporary) / "public-cost-history-replay"
            session.save(game_dir)
            replay = replay_record(game_dir, self.db, verify=True)
        self.assertTrue(replay["ok"], replay)
        self.assertEqual(expected_hash, replay["final_state_hash"])

    def test_public_cost_quantities_use_current_characteristic_boundary(self):
        session = self.session(601_520_014, players=4)
        engine = session.engine
        first_land = self.add_card(
            session,
            name="Forest",
            ref="DISTINCT-LAND-ONE",
            zone="battlefield",
        )
        second_land = self.add_card(
            session,
            name="Forest",
            ref="DISTINCT-LAND-TWO",
            zone="battlefield",
        )
        first_land.annotations["copy_overrides"] = {"name": "First Land"}
        second_land.annotations["copy_overrides"] = {"name": "Second Land"}
        colored = self.add_card(
            session,
            name="Birds of Paradise",
            ref="COLOR-COUNT",
            zone="battlefield",
        )
        colored.annotations["copy_overrides"] = {"colors": ["G", "R"]}
        modified = self.add_card(
            session,
            name="Birds of Paradise",
            ref="MODIFIED-COUNT",
            zone="battlefield",
        )
        modified.counters["+1/+1"] = 1
        colorless_land = self.add_card(
            session,
            name="Public Colorless Land Fixture",
            ref="COLORLESS-LAND",
            seat="A",
            zone="battlefield",
        )
        engine.state.players["B"].life = 35

        land_query = CastReductionObjectQuery(
            CastReductionQueryScope.CONTROLLER_ZONE,
            ObjectQuerySpec(zones=("battlefield",), types_all=("land",)),
        )
        modified_query = CastReductionObjectQuery(
            CastReductionQueryScope.CONTROLLER_ZONE,
            ObjectQuerySpec(
                zones=("battlefield",),
                types_all=("creature",),
                state_predicate=PermanentStatePredicateSpec(modified=True),
            ),
        )
        cases = (
            (
                CastReductionMetric(
                    CastReductionMetricKind.DISTINCT_NAME_COUNT,
                    queries=(land_query,),
                    schema_version=2,
                ),
                2,
            ),
            (
                CastReductionMetric(
                    CastReductionMetricKind.PERMANENT_COLOR_COUNT,
                    schema_version=2,
                ),
                2,
            ),
            (
                CastReductionMetric(
                    CastReductionMetricKind.OBJECT_COUNT,
                    queries=(modified_query,),
                    schema_version=2,
                ),
                1,
            ),
            (
                CastReductionMetric(
                    CastReductionMetricKind.LIFE_DIFFERENCE,
                    schema_version=2,
                ),
                5,
            ),
            (
                CastReductionMetric(
                    CastReductionMetricKind.OPPONENT_COLORLESS_LAND_COUNT,
                    schema_version=2,
                ),
                1,
            ),
        )
        for metric, expected in cases:
            with self.subTest(metric=metric.kind.value):
                self.assertEqual(
                    expected,
                    cast_reduction_multiplier(engine, "B", metric),
                )

    def test_public_cast_tax_uses_caster_turn_and_current_source(self):
        session = self.session(601_520_015)
        engine = session.engine
        source = self.add_card(
            session,
            name="Public Caster Turn Tax Source Fixture",
            ref="CASTER-TURN-TAX",
            zone="battlefield",
        )
        spell = self.add_card(
            session,
            name="Public Instant Spell Fixture",
            ref="CASTER-TURN-INSTANT",
        )
        engine.state.players["B"].mana_pool.update({"C": 5, "U": 1})
        self.prepare_main(session)
        self.assertEqual(
            2,
            self.cost_option(engine, spell)["requirements"]["GENERIC"],
        )

        engine.permissions.invalidate_current()
        engine.state.pending_decision = None
        engine.state.priority_player = None
        engine.state.priority_passes = []
        engine.state.active_player = "A"
        engine._grant_priority("B")
        engine.pump()
        self.assertEqual(
            5,
            self.cost_option(engine, spell)["requirements"]["GENERIC"],
        )
        source.phased_out = True
        engine.permissions.invalidate_current()
        self.assertEqual(
            2,
            self.cost_option(engine, spell)["requirements"]["GENERIC"],
        )

    def test_any_opponent_zero_basic_land_condition_is_evaluated_per_opponent(
        self,
    ):
        session = self.session(601_520_008, players=4)
        engine = session.engine
        for seat in ("A", "C"):
            self.add_card(
                session,
                name="Forest",
                ref=f"BASIC-LAND-{seat}",
                seat=seat,
                zone="battlefield",
            )
        spell = self.add_card(
            session,
            name="Any Opponent Basic Land Absence Spell Fixture",
            ref="ANY-OPPONENT-NO-BASIC-SPELL",
        )
        engine.state.players["B"].mana_pool.update({"C": 4, "U": 1})
        self.prepare_main(session)

        action = self.cast_action(engine, spell)
        option = next(
            value for value in action["cost_options"] if value["id"] == "normal"
        )
        self.assertEqual(2, option["requirements"]["GENERIC"])
        session.initial_checkpoint = checkpoint_envelope(engine.state)
        session.commands.clear()
        session.decisions.clear()
        result = session.act("pilot:B", {"action_id": action["id"]})

        self.assertTrue(result.ok, result.summary)
        self.assertEqual("stack", spell.zone)
        self.assertEqual(2, engine.state.players["B"].mana_pool.get("C", 0))
        self.resolve_stack_with_passes(session)
        expected_hash = authoritative_state_hash(engine.state)
        with tempfile.TemporaryDirectory() as temporary:
            game_dir = Path(temporary) / "any-opponent-zero-basic-replay"
            session.save(game_dir)
            replay = replay_record(game_dir, self.db, verify=True)
        self.assertTrue(replay["ok"], replay)
        self.assertEqual(expected_hash, replay["final_state_hash"])

    def test_combined_opponents_threshold_still_aggregates_when_oracle_wording_requires_it(
        self,
    ):
        session = self.session(601_520_009, players=4)
        engine = session.engine
        for seat in ("A", "C", "D"):
            self.add_card(
                session,
                name="Birds of Paradise",
                ref=f"COMBINED-BATTLEFIELD-{seat}",
                seat=seat,
                zone="battlefield",
            )
        spell = self.add_card(
            session,
            name="Combined Opponents Threshold Spell Fixture",
            ref="COMBINED-OPPONENTS-SPELL",
        )
        engine.state.players["B"].mana_pool.update({"C": 4, "U": 1})
        self.prepare_main(session)

        action = self.cast_action(engine, spell)
        option = next(
            value for value in action["cost_options"] if value["id"] == "normal"
        )
        self.assertEqual(2, option["requirements"]["GENERIC"])
        result = session.act("pilot:B", {"action_id": action["id"]})

        self.assertTrue(result.ok, result.summary)
        self.assertEqual("stack", spell.zone)
        self.assertEqual(2, engine.state.players["B"].mana_pool.get("C", 0))

    def test_multiple_qualifying_opponents_apply_one_fixed_reduction(self):
        session = self.session(601_520_010, players=4)
        engine = session.engine
        for seat in ("A", "C"):
            for index in range(3):
                self.add_card(
                    session,
                    name="Birds of Paradise",
                    ref=f"QUALIFYING-GRAVEYARD-{seat}-{index}",
                    seat=seat,
                    zone="graveyard",
                )
        spell = self.add_card(
            session,
            name="Any Opponent Graveyard Threshold Spell Fixture",
            ref="MULTIPLE-QUALIFYING-OPPONENTS-SPELL",
        )
        engine.state.players["B"].mana_pool.update({"C": 4, "U": 1})
        self.prepare_main(session)

        action = self.cast_action(engine, spell)
        option = next(
            value for value in action["cost_options"] if value["id"] == "normal"
        )
        self.assertEqual(2, option["requirements"]["GENERIC"])
        result = session.act("pilot:B", {"action_id": action["id"]})

        self.assertTrue(result.ok, result.summary)
        self.assertEqual("stack", spell.zone)
        self.assertEqual(2, engine.state.players["B"].mana_pool.get("C", 0))

    def test_self_reduction_recomputes_current_control_and_rejects_stale_offer(self):
        session = self.session(601_520_002, players=4)
        engine = session.engine
        wizard = self.add_card(
            session,
            name="Public Wizard Fixture",
            ref="THRESHOLD-WIZARD",
            zone="battlefield",
        )
        spell = self.add_card(
            session,
            name="Public Threshold Spell Fixture",
            ref="THRESHOLD-SPELL",
        )
        engine.state.players["B"].mana_pool.update({"C": 2, "U": 1})
        self.prepare_main(session)

        action = self.cast_action(engine, spell)
        option = next(value for value in action["cost_options"] if value["id"] == "normal")
        self.assertEqual(2, option["requirements"]["GENERIC"])
        engine.change_control(
            wizard.object_id,
            "A",
            reason="self-reduction stale-offer fixture",
        )
        before = authoritative_state_hash(engine.state)
        result = session.act("pilot:B", {"action_id": action["id"]})
        self.assertFalse(result.ok)
        self.assertEqual(before, authoritative_state_hash(engine.state))
        self.assertEqual("hand", spell.zone)

    def test_self_reduction_uses_mana_value_devotion_history_and_colored_floor(self):
        session = self.session(601_520_003)
        engine = session.engine
        artifact = self.add_card(
            session,
            name="Arcane Signet",
            ref="MANA-VALUE-ARTIFACT",
            zone="battlefield",
        )
        artifact.annotations["copy_overrides"] = {
            "type_line": "Artifact",
            "mana_value": 4,
            "mana_cost": "{2}{U}{U}",
        }
        green_one = self.add_card(
            session,
            name="Birds of Paradise",
            ref="GREEN-ONE",
            zone="battlefield",
        )
        green_two = self.add_card(
            session,
            name="Birds of Paradise",
            ref="GREEN-TWO",
            zone="battlefield",
        )
        mana_value_spell = self.add_card(
            session,
            name="Public Mana Value Spell Fixture",
            ref="MANA-VALUE-SPELL",
        )
        devotion_spell = self.add_card(
            session,
            name="Public Devotion Spell Fixture",
            ref="DEVOTION-SPELL",
        )
        history_spell = self.add_card(
            session,
            name="Public History Spell Fixture",
            ref="HISTORY-SPELL",
        )
        colored_spell = self.add_card(
            session,
            name="Colored Census Spell Fixture",
            ref="COLORED-SPELL",
        )
        engine._record_turn_history("creature_died", actor="A")
        engine.state.players["B"].mana_pool.update({"C": 30, "G": 2, "U": 4})
        self.prepare_main(session)

        self.assertEqual(4, self.cost_option(engine, mana_value_spell)["requirements"]["GENERIC"])
        self.assertEqual(5, self.cost_option(engine, devotion_spell)["requirements"]["GENERIC"])
        self.assertEqual(2, self.cost_option(engine, history_spell)["requirements"]["GENERIC"])
        colored = self.cost_option(engine, colored_spell)
        self.assertEqual(0, colored["requirements"]["G"])
        self.assertEqual(3, colored["requirements"]["GENERIC"])
        self.assertEqual("B", green_one.controller)
        self.assertEqual("B", green_two.controller)

    def test_self_and_source_reductions_share_total_cost_pipeline(self):
        session = self.session(601_520_006)
        engine = session.engine
        self.add_card(
            session,
            name="Goblin Electromancer",
            ref="EXTERNAL-REDUCER",
            zone="battlefield",
        )
        self.add_card(
            session,
            name="Birds of Paradise",
            ref="SELF-COUNTED-CREATURE",
            zone="graveyard",
        )
        spell = self.add_card(
            session,
            name="Public Census Spell Fixture",
            ref="STACKED-REDUCTION-SPELL",
        )
        engine.state.players["B"].mana_pool.update({"C": 4, "U": 1})
        self.prepare_main(session)

        option = self.cost_option(engine, spell)

        self.assertEqual(4, option["requirements"]["GENERIC"])

    def test_self_reduction_is_private_multiplayer_and_replays(self):
        session = self.session(601_520_004, players=4)
        engine = session.engine
        self.add_card(
            session,
            name="Birds of Paradise",
            ref="PRIVATE-COUNTED-CREATURE",
            zone="graveyard",
        )
        spell = self.add_card(
            session,
            name="Public Census Spell Fixture",
            ref="PRIVATE-CENSUS-SPELL",
        )
        engine.state.players["B"].mana_pool.update({"C": 5, "U": 1})
        self.prepare_main(session)
        action = self.cast_action(engine, spell)
        self.assertFalse(
            any(
                row.get("card") == spell.ref
                for row in engine._priority_action_hints("A")["actions"]
            )
        )
        session.initial_checkpoint = checkpoint_envelope(engine.state)
        session.commands.clear()
        session.decisions.clear()

        result = session.act("pilot:B", {"action_id": action["id"]})
        self.assertTrue(result.ok, result.summary)
        self.resolve_stack_with_passes(session)
        expected_hash = authoritative_state_hash(engine.state)
        with tempfile.TemporaryDirectory() as temporary:
            game_dir = Path(temporary) / "self-cost-reduction-replay"
            session.save(game_dir)
            replay = replay_record(game_dir, self.db, verify=True)
        self.assertTrue(replay["ok"], replay)
        self.assertEqual(expected_hash, replay["final_state_hash"])

    def test_self_reduction_compiler_and_runtime_mutants_are_killed(self):
        record = self.db.lookup("Public Threshold Spell Fixture", fuzzy=False)
        with mock.patch(
            "quorune.compiler.runtime_templates.self_spell_cost_reduction_handler",
            return_value=None,
        ):
            ir = compile_oracle_card(
                record,
                capability_registry=self.capabilities,
                capability_profile="commander_review",
            )
        self.assertTrue(ir.material_residuals)

        session = self.session(601_520_005)
        engine = session.engine
        self.add_card(
            session,
            name="Public Wizard Fixture",
            ref="MUTANT-WIZARD",
            zone="battlefield",
        )
        spell = self.add_card(
            session,
            name="Public Threshold Spell Fixture",
            ref="MUTANT-SELF-SPELL",
        )
        engine.state.players["B"].mana_pool.update({"C": 4, "U": 1})
        self.prepare_main(session)
        self.assertEqual(2, self.cost_option(engine, spell)["requirements"]["GENERIC"])
        with mock.patch(
            "quorune.rules.casting.static_modifiers."
            "compiled_self_spell_cost_reduction_specs",
            return_value=(),
        ):
            self.assertEqual(4, self.cost_option(engine, spell)["requirements"]["GENERIC"])

    def test_reduction_applies_to_kicker_total_before_payment(self):
        session = self.session(601_510_002)
        engine = session.engine
        self.add_card(
            session,
            name="Emerald Medallion",
            ref="EMERALD",
            zone="battlefield",
        )
        spell = self.add_card(session, name="Kavu Titan", ref="KAVU")
        engine.state.players["B"].mana_pool.update({"C": 2, "G": 2})
        self.prepare_main(session)

        normal = self.cost_option(engine, spell)
        kicked = self.cost_option(engine, spell, "kicked")
        self.assertEqual(0, normal["requirements"]["GENERIC"])
        self.assertEqual(2, kicked["requirements"]["GENERIC"])
        self.assertEqual(2, kicked["requirements"]["G"])

    def test_fixed_query_reduction_applies_before_convoke_payment(self):
        session = self.session(601_510_008)
        engine = session.engine
        source = self.add_card(
            session,
            name="Goblin Electromancer",
            ref="CONVOKE-REDUCER",
            zone="battlefield",
        )
        spell = self.add_card(
            session,
            name="Chord of Calling",
            ref="CONVOKE-SPELL",
        )
        engine.state.players["B"].mana_pool["G"] = 3
        self.prepare_main(session)

        options = engine._cast_cost_options(
            "B",
            spell,
            engine.semantics.get(f"{spell.oracle_id}:spell:front"),
            response={"x": 2, "convoke_cards": [source.ref]},
            hint=False,
        )

        self.assertEqual(1, len(options))
        self.assertEqual(0, options[0]["requirements"]["GENERIC"])
        self.assertEqual(3, options[0]["requirements"]["G"])
        self.assertEqual(1, options[0]["cost_reductions"][0]["count"])
        self.assertEqual(
            source.ref,
            options[0]["convoke_payment"]["contributions"][0]["candidate"][
                "ref"
            ],
        )

    def test_aura_reducer_uses_bestow_spell_characteristics(self):
        session = self.session(601_510_003)
        engine = session.engine
        self.add_card(
            session,
            name="Transcendent Envoy",
            ref="ENVOY",
            zone="battlefield",
        )
        self.add_card(
            session,
            name="Birds of Paradise",
            ref="TARGET",
            zone="battlefield",
        )
        spell = self.add_card(session, name="Leafcrown Dryad", ref="DRYAD")
        engine.state.players["B"].mana_pool.update({"C": 3, "G": 1})
        self.prepare_main(session)

        normal = self.cost_option(engine, spell)
        bestow = self.cost_option(engine, spell, "bestow")
        self.assertEqual(1, normal["requirements"]["GENERIC"])
        self.assertEqual(2, bestow["requirements"]["GENERIC"])

    def test_colorless_reducer_uses_devoid_spell_characteristics(self):
        session = self.session(601_510_004)
        engine = session.engine
        self.add_card(
            session,
            name="Herald of Kozilek",
            ref="HERALD-SOURCE",
            zone="battlefield",
        )
        spell = self.add_card(
            session,
            name="Herald of Kozilek",
            ref="HERALD-SPELL",
        )
        engine.state.players["B"].mana_pool.update({"U": 1, "R": 1})
        self.prepare_main(session)

        option = self.cost_option(engine, spell)
        self.assertEqual(0, option["requirements"]["GENERIC"])
        self.assertEqual(1, option["requirements"]["U"])
        self.assertEqual(1, option["requirements"]["R"])

    def test_stale_reducer_program_is_ignored(self):
        session = self.session(601_510_005)
        engine = session.engine
        self.add_card(
            session,
            name="Goblin Electromancer",
            ref="STALE-SOURCE",
            zone="battlefield",
        )
        spell = self.add_card(session, name="Divination", ref="STALE-SPELL")
        engine.state.players["B"].mana_pool.update({"C": 2, "U": 1})
        self.prepare_main(session)

        with mock.patch.object(
            type(engine),
            "semantic_program_is_current_trusted",
            return_value=False,
        ):
            option = self.cost_option(engine, spell)
        self.assertEqual(2, option["requirements"]["GENERIC"])
        self.assertNotIn("cost_reductions", option)

    def test_reduced_cast_is_seat_scoped_and_replays(self):
        session = self.session(601_510_006, players=4)
        engine = session.engine
        self.add_card(
            session,
            name="Goblin Electromancer",
            ref="REPLAY-SOURCE",
            zone="battlefield",
        )
        spell = self.add_card(session, name="Divination", ref="REPLAY-SPELL")
        engine.state.players["B"].mana_pool.update({"C": 1, "U": 1})
        self.prepare_main(session)
        action = self.cast_action(engine, spell)
        self.assertEqual(
            1,
            next(
                value
                for value in action["cost_options"]
                if value["id"] == "normal"
            )["requirements"]["GENERIC"],
        )
        self.assertFalse(
            any(
                row.get("card") == spell.ref
                for row in engine._priority_action_hints("A")["actions"]
            )
        )

        session.initial_checkpoint = checkpoint_envelope(engine.state)
        session.commands.clear()
        session.decisions.clear()
        result = session.act("pilot:B", {"action_id": action["id"]})
        self.assertTrue(result.ok, result.summary)
        self.resolve_stack_with_passes(session)
        for principal in ("pilot:A", "pilot:B", "pilot:C", "pilot:D"):
            self.assertNotIn(
                spell.object_id,
                json.dumps(session.packet(principal, full=True), sort_keys=True),
            )

        expected_hash = authoritative_state_hash(engine.state)
        with tempfile.TemporaryDirectory() as temporary:
            game_dir = Path(temporary) / "fixed-spell-cost-replay"
            session.save(game_dir)
            replay = replay_record(game_dir, self.db, verify=True)
        self.assertTrue(replay["ok"], replay)
        self.assertEqual(expected_hash, replay["final_state_hash"])

    def test_compiler_and_runtime_reduction_mutants_are_killed(self):
        record = self.db.lookup("Goblin Electromancer")
        with mock.patch(
            "quorune.compiler.runtime_templates.static_fixed_spell_cost_reduction_handler",
            return_value=None,
        ):
            ir = compile_oracle_card(
                record,
                capability_registry=self.capabilities,
                capability_profile="commander_review",
            )
        self.assertTrue(ir.material_residuals)

        session = self.session(601_510_007)
        engine = session.engine
        self.add_card(
            session,
            name="Goblin Electromancer",
            ref="MUTANT-SOURCE",
            zone="battlefield",
        )
        spell = self.add_card(session, name="Divination", ref="MUTANT-SPELL")
        engine.state.players["B"].mana_pool.update({"C": 2, "U": 1})
        self.prepare_main(session)
        with mock.patch(
            "quorune.rules.casting.static_modifiers."
            "active_fixed_spell_cost_reductions",
            return_value=(),
        ):
            option = self.cost_option(engine, spell)
        self.assertEqual(2, option["requirements"]["GENERIC"])


    def _assert_chosen_cost_card_closed(self, session, card):
        from quorune.card_programs import bind_card_program_runtime
        from quorune.card_programs.adapters import compile_best_available_card_program

        profile = session.state.config.review_profile
        program = compile_best_available_card_program(
            self.db, self.db.lookup(card.printed_name), semantic_registry=session.engine.semantics,
            capability_registry=self.capabilities, capability_profile=profile,
        )
        binding = bind_card_program_runtime(program, capability_registry=self.capabilities, profile=profile)
        self.assertTrue(binding["strict_capability_ready"], binding["blockers"])
        self.assertEqual("capability_closed", binding["trust_basis"])

    def _issued_chosen_cost_actions(self, session, seat):
        before = authoritative_state_hash(session.state)
        packet = session.packet(f"pilot:{seat}", full=True)
        self.assertEqual(before, authoritative_state_hash(session.state))
        return {row["id"]: row for row in packet["decision"]["ctx"]["legal"]["actions"]}

    def _chosen_cost_checkpoint(self, session):
        session.initial_checkpoint = checkpoint_envelope(session.state)
        session.commands.clear()
        session.decisions.clear()

    def _replay_chosen_cost(self, session):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "chosen-cost"
            session.save(path)
            proof = replay_record(path, self.db, verify=True)
        self.assertTrue(proof["ok"], proof)
        self.assertEqual(authoritative_state_hash(session.state), proof["final_state_hash"])

    def _cast_chosen_type_provider(self, session, source, *, seat, choice, mana):
        engine = session.engine
        engine.state.players[seat].mana_pool["C"] = mana
        self.prepare_main(session, seat)
        self._chosen_cost_checkpoint(session)
        offer = self._issued_chosen_cost_actions(session, seat)[f"cast:{source.ref}"]
        cast = session.act(f"pilot:{seat}", {"action_id": offer["id"], "pay": "auto"})
        self.assertTrue(cast.ok, cast.summary)
        for _ in range(12):
            if session.state.pending_decision.kind == "replacement.order":
                break
            result = session.act(session.pending_principals()[0], {"action_id": "pass"})
            self.assertTrue(result.ok, result.summary)
        self.assertEqual("replacement.order", session.state.pending_decision.kind)
        options = session.packet(f"pilot:{seat}", full=True)["decision"]["ctx"]["options"]
        selected = next(option["id"] for option in options if option["id"].endswith(f":{choice}"))
        response = {"action_id": "choose", "choices": {"replacement": selected}}
        before = authoritative_state_hash(session.state)
        other = "A" if seat == "B" else "B"
        self.assertFalse(session.act(f"pilot:{other}", response).ok)
        self.assertEqual(before, authoritative_state_hash(session.state))
        accepted = session.act(f"pilot:{seat}", response)
        self.assertTrue(accepted.ok, accepted.summary)
        current = session.state.cards[source.object_id]
        self.assertEqual("battlefield", current.zone)
        self.assertEqual(choice, current.annotations["chosen_creature_type"])
        self._replay_chosen_cost(session)

    def test_actual_incubator_reduces_an_opponents_creature_and_preserves_kindred_and_face_down_costs(self):
        session = self.session(601_537_101, players=4)
        engine = session.engine
        provider = self.add_card(session, name="Urza's Incubator", ref="chosen-incubator", seat="A", register_exact=True)
        goblin = self.add_card(session, name="Skirk Marauder", ref="chosen-goblin", register_exact=True)
        kindred = self.add_card(session, name="Boggart Shenanigans", ref="kindred-goblin", register_exact=True)
        for card in (provider, goblin, kindred):
            self._assert_chosen_cost_card_closed(session, card)
        self._cast_chosen_type_provider(session, provider, seat="A", choice="goblin", mana=3)
        session.state.players["B"].mana_pool.update(C=3, R=1)
        self.prepare_main(session)
        self._chosen_cost_checkpoint(session)
        actions = self._issued_chosen_cost_actions(session, "B")
        self.assertEqual(0, actions[f"cast:{goblin.ref}"]["cost_options"][0]["requirements"]["GENERIC"])
        self.assertEqual(2, actions[f"cast:{kindred.ref}"]["cost_options"][0]["requirements"]["GENERIC"])
        morph = actions[f"cast-morph:{goblin.ref}"]
        self.assertEqual(3, morph["cost_options"][0]["requirements"]["GENERIC"])
        cast = session.act("pilot:B", {"action_id": f"cast:{goblin.ref}", "pay": "auto"})
        self.assertTrue(cast.ok, cast.summary)
        self.assertEqual(3, session.state.players["B"].mana_pool["C"])
        self.assertEqual(0, session.state.players["B"].mana_pool["R"])
        self.resolve_stack_with_passes(session)
        self.assertEqual("battlefield", session.state.cards[goblin.object_id].zone)
        self._replay_chosen_cost(session)

    def test_actual_morophon_prices_hybrid_choices_for_its_current_controller(self):
        session = self.session(601_537_102, players=4)
        engine = session.engine
        provider = self.add_card(session, name="Morophon, the Boundless", ref="chosen-morophon", register_exact=True)
        own = self.add_card(session, name="Boros Reckoner", ref="chosen-hybrid", register_exact=True)
        foreign = self.add_card(session, name="Boros Reckoner", ref="foreign-hybrid", seat="A", register_exact=True)
        for card in (provider, own):
            self._assert_chosen_cost_card_closed(session, card)
        self._cast_chosen_type_provider(session, provider, seat="B", choice="wizard", mana=7)
        session.state.players["A"].mana_pool["R"] = 1
        self.prepare_main(session, "A")
        self._chosen_cost_checkpoint(session)
        actions = self._issued_chosen_cost_actions(session, "A")
        self.assertNotIn(f"cast:{foreign.ref}", actions)
        before = authoritative_state_hash(session.state)
        denied = session.act("pilot:A", {"action_id": f"cast:{foreign.ref}", "pay": "auto"})
        self.assertFalse(denied.ok)
        self.assertEqual(before, authoritative_state_hash(session.state))

        session.state.players["B"].mana_pool["R"] = 1
        self.prepare_main(session, "B")
        self._chosen_cost_checkpoint(session)
        offer = self._issued_chosen_cost_actions(session, "B")[f"cast:{own.ref}"]
        option = next(row for row in offer["cost_options"]
                      if all(row["requirements"].get(key, 0) == amount
                             for key, amount in (("R", 1), ("W", 0), ("GENERIC", 0))))
        accepted = session.act("pilot:B", {"action_id": offer["id"], "cost_option": option["id"], "pay": "auto"})
        self.assertTrue(accepted.ok, accepted.summary)
        self.assertEqual(0, session.state.players["B"].mana_pool["R"])
        self.resolve_stack_with_passes(session)
        self.assertEqual("battlefield", session.state.cards[own.object_id].zone)
        self._replay_chosen_cost(session)

    def test_actual_morophon_prices_kindred_and_evoke_without_spilling_into_generic(self):
        for index, (name, choice, generic, method) in enumerate((
            ("Tarfire", "goblin", 0, "normal"), ("Mulldrifter", "elemental", 2, "evoke"),
        )):
            with self.subTest(name=name):
                session = self.session(601_537_103 + index)
                engine = session.engine
                provider = self.add_card(session, name="Morophon, the Boundless", ref="total-cost-provider", register_exact=True)
                spell = self.add_card(session, name=name, ref="chosen-total-cost", register_exact=True)
                shock = self.add_card(session, name="Shock", ref="ordinary-red-spell", register_exact=True)
                for card in (provider, spell):
                    self._assert_chosen_cost_card_closed(session, card)
                self._cast_chosen_type_provider(session, provider, seat="B", choice=choice, mana=7)
                session.state.players["B"].mana_pool["C"] = generic
                self.prepare_main(session)
                self._chosen_cost_checkpoint(session)
                actions = self._issued_chosen_cost_actions(session, "B")
                offer = actions[f"cast:{spell.ref}"]
                options = {row["id"]: row for row in offer["cost_options"]}
                requirements = options[method]["requirements"]
                self.assertEqual(generic, requirements["GENERIC"])
                self.assertTrue(all(requirements[color] == 0 for color in "WUBRG"))
                self.assertNotIn(f"cast:{shock.ref}", actions)
                if method == "evoke":
                    self.assertNotIn("normal", options)
                accepted = session.act("pilot:B", {
                    "action_id": offer["id"], "cost_option": method, "pay": "auto",
                    "targets": [] if method == "evoke" else ["A"],
                })
                self.assertTrue(accepted.ok, accepted.summary)
                self.assertEqual("stack", session.state.cards[spell.object_id].zone)
                self.assertEqual(0, session.state.players["B"].mana_pool.get("C", 0))
                self._replay_chosen_cost(session)
                if method == "normal":
                    self.resolve_stack_with_passes(session)
                    self.assertEqual(38, session.state.players["A"].life)
                    self._replay_chosen_cost(session)


class MinimumSpellPowerCostTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / "minimum-spell-power-cost.sqlite3"
        build_fixture_database([
            FIXTURE_PATH,
            ROOT / "tests/fixtures/creature-subset-mana-value-search-cards.json",
            ROOT / "tests/fixtures/casualty-cards.json",
            ROOT / "tests/fixtures/all-kind-counter-cards.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("Spell power pricing", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Plains", 30),
        ], [commander])

    def test_goreclaw_exact_price_and_combat_clauses_require_the_new_capability(self):
        from quorune.rules.capabilities import CapabilityRegistry

        profile = "commander_review"
        options = {"capability_registry": self.registry, "capability_profile": profile}
        record = self.db.lookup("Goreclaw, Terror of Qal Sisma", fuzzy=False)
        ir = compile_oracle_card(record, **options)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        front, = ir.faces
        price, attack = front.nodes
        self.assertEqual(record.oracle_text.splitlines(), [price.text, attack.text])
        self.assertIn(MINIMUM_SPELL_POWER_COST_CAPABILITY, price.capability_dependencies)
        self.assertTrue(attack.exact)
        self.assertEqual("creature.attacks", attack.event)
        descriptor, = price.handlers
        spec = FixedSpellCostReductionHandler().validate(descriptor)
        self.assertEqual((4, 2), (spec.minimum_spell_power, spec.generic_reduction))
        for builtin_packs in (True, False):
            program = compile_best_available_card_program(
                self.db, record, semantic_registry=SemanticRegistry(include_builtin_packs=builtin_packs), **options,
            )
            result = bind_card_program_runtime(program, capability_registry=self.registry, profile=profile)
            self.assertTrue(result["strict_capability_ready"], result["blockers"])

        line = price.text
        for text in (line.replace("power 4", "toughness 4"), line.replace("less", "more"),
                     line.replace("you cast", "opponents cast"), line.replace("power 4", "power X")):
            with self.subTest(text=text):
                result = compile_oracle_card(_record(text, 915001), **options)
                self.assertTrue(result.material_residuals)
        for fields in ({"minimum_spell_power": True}, {"minimum_spell_power": -1},
                       {"schema_version": 2}, {"mana_adjustment": {"G": -2}}, {"mana_adjustment": {"GENERIC": 2}}):
            with self.subTest(fields=fields), self.assertRaises(SemanticNodeError):
                FixedSpellCostReductionHandler().validate({
                    **descriptor, "modifier": {**descriptor["modifier"], **fields},
                })

        capability_path = ROOT / "quorune/rules/capability-registry.json"
        raw = read_capability_registry_document(capability_path)
        capability = next(row for row in raw["capabilities"] if row["id"] == MINIMUM_SPELL_POWER_COST_CAPABILITY)
        capability.update(status="blocked", blockers=["Scoped price authority withdrawal witness"])
        withdrawn = CapabilityRegistry(raw)
        withdrawn.mark_evidence_verified(self.registry.evidence_fingerprint)
        partial = compile_oracle_card(record, capability_registry=withdrawn, capability_profile=profile)
        self.assertEqual([line], [entry.text for entry in partial.material_residuals])

    def cast_offer(self, game, card, *, seat="A", face=None, prototype=False):
        self.priority(game, seat)
        actions = game.packet("pilot:" + seat, full=True)["decision"]["ctx"]["legal"]["actions"]
        prefix = "cast-prototype:" if prototype else "cast:"
        matching = [row for row in actions if row["id"].startswith(prefix + card.ref)
                    and (face is None or row.get("face") == face)]
        self.assertEqual(1, len(matching), (card.ref, face, [(row["id"], row.get("face")) for row in actions]))
        return matching[0]

    def price(self, offer):
        option, = offer["cost_options"]
        return {symbol: amount for symbol, amount in option["requirements"].items() if amount}

    def pay(self, game, offer, payment, *, x=None, accepted=True):
        command = {"action_id": offer["id"], "pay": "manual", "payment": payment}
        if x is not None:
            command["x"] = x
        before = authoritative_state_hash(game.state)
        command_count = len(game.commands)
        result = game.act("pilot:A", command)
        self.assertEqual(accepted, result.ok, result.summary)
        if not accepted:
            self.assertEqual(before, authoritative_state_hash(game.state))
            self.assertEqual(command_count, len(game.commands))

    def test_goreclaw_prices_the_announced_spell_and_replays_casts_and_combat(self):
        from quorune.rules.casting.source_placement import casting_affordability_host, prospective_cost_spell_row

        game = self.session(577_005_002)
        engine = game.engine
        for object_id in tuple(game.state.players["A"].zones["hand"]):
            engine.move_card(object_id, "library", log=False)
        goreclaw = self.add(engine, "Goreclaw, Terror of Qal Sisma")
        bears = self.add(engine, "Grizzly Bears")
        self.add(engine, "Glorious Anthem")
        for index in range(4):
            self.add(engine, "Plains", ref=f"power-price-plain-{index}")
        maro = self.add(engine, "Maro", zone="hand")
        giant = self.add(engine, "Hill Giant", zone="hand")
        beanstalk = self.add(engine, "Beanstalk Giant", zone="hand")
        golem = self.add(engine, "Boulderbranch Golem", zone="hand")
        hydra = self.add(engine, "Hungering Hydra", zone="hand")
        wurm = self.add(engine, "Craw Wurm", seat="B", zone="hand")
        self.add(engine, "Vedalken Orrery", seat="B")
        goreclaw.acquired_control_turn_count = -1
        self.assert_closed(game, goreclaw)
        game.state.config.semantic_policy = "trusted_only"
        game.state.players["B"].mana_pool.update({"C": 6, "G": 2})
        self.prepare(game, mana={"C": 17, "G": 6, "R": 1})
        self.checkpoint(game)

        self.assertEqual(5, len(game.state.players["A"].zones["hand"]))
        self.assertEqual({"G": 2}, self.price(self.cast_offer(game, maro)))
        creature = self.cast_offer(game, beanstalk, face="Beanstalk Giant")
        adventure = self.cast_offer(game, beanstalk, face="Fertile Footsteps")
        self.assertEqual({"GENERIC": 4, "G": 1}, self.price(creature))
        self.assertEqual({"GENERIC": 2, "G": 1}, self.price(adventure))
        self.assertEqual({"GENERIC": 5}, self.price(self.cast_offer(game, golem)))
        prototype = self.cast_offer(game, golem, prototype=True)
        self.assertEqual({"GENERIC": 3, "G": 1}, self.price(prototype))

        offer = self.cast_offer(game, giant)
        self.assertEqual({"GENERIC": 3, "R": 1}, self.price(offer))
        self.assertEqual((), active_fixed_spell_cost_reductions(engine, "A", giant))
        with mock.patch("quorune.rules.casting.source_placement.prospective_cost_spell_row",
                        side_effect=lambda *args, **kwargs: replace(prospective_cost_spell_row(*args, **kwargs), effective_power=4)):
            modifier, = active_fixed_spell_cost_reductions(engine, "A", giant)
            self.assertEqual(2, modifier.generic_reduction)
        self.pay(game, offer, {"C": 1, "R": 1}, accepted=False)
        self.pay(game, offer, {"C": 3, "R": 1})
        self.assertEqual({"GENERIC": 4, "G": 2}, self.price(self.cast_offer(game, wurm, seat="B")))
        self.assertIsNone(self.resolve(game))
        self.assertEqual(4, engine._numeric_stat(giant.object_id, "power"))
        self.assertEqual(4, len(game.state.players["A"].zones["hand"]))
        spell = game.state.cards[maro.object_id]
        price_host = casting_affordability_host(game.engine, spell)
        proposed = prospective_cost_spell_row(price_host, "A", spell, cast_type_line=None, face_down_method=None)
        self.assertEqual(3, proposed.effective_power)
        self.assertEqual({"GENERIC": 2, "G": 2}, self.price(self.cast_offer(game, maro)))

        hydra_offer = self.cast_offer(game, hydra)
        self.pay(game, hydra_offer, {"C": 2, "G": 1}, x=4, accepted=False)
        self.pay(game, hydra_offer, {"C": 4, "G": 1}, x=4)
        self.assertEqual(0, engine._numeric_stat(hydra.object_id, "power"))
        self.assertIsNone(self.resolve(game))
        self.assertEqual(5, engine._numeric_stat(hydra.object_id, "power"))

        self.pay(game, self.cast_offer(game, beanstalk, face="Beanstalk Giant"), {"C": 4, "G": 1})
        self.assertEqual(4, engine._numeric_stat(beanstalk.object_id, "power"))
        self.assertIsNone(self.resolve(game))
        self.pay(game, self.cast_offer(game, golem, prototype=True), {"C": 3, "G": 1})
        self.assertEqual(3, engine._numeric_stat(golem.object_id, "power"))
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.attack(game, [(goreclaw, "B")])
        self.assertIsNone(self.resolve(game))
        public_rows = game.packet("spectator", full=True)["state"]["players"]["A"]["bf"]
        display = next(row["display_v1"] for row in public_rows if row["id"] == giant.ref)
        self.assertEqual([{"operation": "add_ability", "value": "Trample", "duration": "until_end_of_turn",
                           "origin": "resolution", "source": goreclaw.printed_name, "source_ref": goreclaw.ref}],
                         display["changes"])
        bonus, = [row for row in display["stats"]["reasons"] if row.get("source_ref") == goreclaw.ref]
        self.assertEqual((1, 1), (bonus["p"], bonus["q"]))
        for card, expected in ((goreclaw, 6), (giant, 5), (bears, 3)):
            current = game.state.cards[card.object_id]
            self.assertEqual(expected, game.engine._numeric_stat(current.object_id, "power"))
            self.assertEqual(card is not bears, "trample" in game.engine._combat_keywords(current))
        self.replay(game, load=True)


if __name__ == "__main__":
    unittest.main()


class HistoricValueAndEquipTests(InheritedNativeFixture, unittest.TestCase):
    name = "Excalibur, Sword of Eden"

    @classmethod
    def setUpClass(cls):
        from quorune.deck import DeckDefinition, DeckEntry

        cls.temporary = tempfile.TemporaryDirectory()
        folder = Path(cls.temporary.name)
        fixtures = ROOT / "tests/fixtures"
        support = {
            SELF_REDUCTION_FIXTURE_PATH.name: {cls.name},
            "bound-effect-program-cards.json": {"Generic Bound Commander", "Generic Bound Plains", "Grizzly Bears"},
            "fixed-public-zone-move-cards.json": {"The One Ring"},
            "grouped-nonrepeating-cards.json": {"History of Benalia"},
            "empty-permanent-cards.json": {"Hope of Ghirapur", "Isamaru, Hound of Konda"},
            "persistent-public-copy-cards.json": {"Trial Binding Reflection"},
            "combat-damage-dealer-recipient-control-cards.json": {"Word of Seizing"},
        }
        pieces = []
        for filename, names in support.items():
            data = json.loads((fixtures / filename).read_bytes())
            data["cards"] = [row for row in data["cards"] if row["name"] in names]
            assert {row["name"] for row in data["cards"]} == names
            data["rulings"] = []
            part = folder / filename
            part.write_text(json.dumps(data), encoding="utf-8")
            pieces.append(part)
        database = folder / "historic-value-and-equip.sqlite3"
        build_fixture_database(pieces, database)
        cls.db = CardDatabase(database)
        cls.registry = load_default_capability_registry()
        commander = "Generic Bound Commander"
        cls.deck = DeckDefinition("Historic Equipment", [DeckEntry(commander, 1, "commander"),
                                  DeckEntry("Generic Bound Plains", 30)], [commander])

    def equip_offer(self, game, equipment):
        self.priority(game, "A")
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        offer, = (row for row in actions if row["id"].startswith(f"activate:{equipment.ref}:"))
        return offer

    def equip(self, game, equipment, target):
        offer = self.equip_offer(game, equipment)
        before = game.state.players["A"].mana_pool["C"]
        outcome = game.act("pilot:A", {"action_id": offer["id"], "targets": [target.ref], "pay": "auto"})
        self.assertTrue(outcome.ok, outcome.summary)
        self.assertEqual(before - 2, game.state.players["A"].mana_pool["C"])
        self.assertEqual([target.ref], game.state.stack[-1].targets)
        self.assertEqual(equipment.object_id, game.state.stack[-1].source_object_id)

    def attached_and_granted(self, game, equipment, receiver):
        self.assertEqual(receiver.object_id, game.state.cards[equipment.object_id].attached_to)
        self.assertEqual(12, game.engine._numeric_stat(receiver.object_id, "power"))
        self.assertIn("vigilance", game.engine._combat_keywords(game.state.cards[receiver.object_id]))

    def test_actual_excalibur_prices_overlapping_historic_objects_and_replays_qualified_equip(self):
        from quorune.rules.casting.static_modifiers import apply_static_reductions

        game = self.session(70060701)
        engine = game.engine
        equipment = self.add(engine, self.name, zone="hand")
        legendary = self.add(engine, "Isamaru, Hound of Konda")
        other_legend = self.add(engine, "Hope of Ghirapur")
        self.add(engine, "The One Ring")
        self.add(engine, "History of Benalia")
        regular = self.add(engine, "Grizzly Bears")
        foreign = self.add(engine, "Isamaru, Hound of Konda", seat="B", ref="foreign-legendary")
        overwrite = self.add(engine, "Trial Binding Reflection", seat="B", zone="hand")
        steal = self.add(engine, "Word of Seizing", seat="B", zone="hand")
        for card in (equipment, overwrite, steal):
            self.assert_closed(game, card)
        self.assertEqual((), self.db.lookup(self.name).keywords)
        game.state.config.semantic_policy = "trusted_only"
        game.state.players["B"].mana_pool.update({"C": 10, "U": 2, "R": 2})
        self.prepare(game, mana={"C": 7})
        self.checkpoint(game)

        offer = self.action(game, "A", equipment)
        normal, = (option for option in offer["cost_options"] if option["id"] == "normal")
        self.assertEqual(3, normal["requirements"]["GENERIC"])
        mixed = {"requirements": {"GENERIC": 4, "W": 1, "C": 1}}
        apply_static_reductions(engine, "A", equipment, mixed, program=None)
        self.assertEqual({"GENERIC": 0, "W": 1, "C": 1}, mixed["requirements"])
        self.cast_for(game, "A", equipment)
        self.assertEqual((4, 12), (game.state.players["A"].mana_pool["C"],
                                  engine._effective_card_data(game.state.cards[equipment.object_id])["mana_value"]))
        self.assertIsNone(self.resolve(game))

        action = self.equip_offer(game, equipment)
        self.assertEqual({legendary.ref, other_legend.ref}, set(action["target_schema"]["legal_refs"]))
        checkpoint = authoritative_state_hash(game.state)
        for illegal in (regular, foreign):
            denied = game.act("pilot:A", {"action_id": action["id"], "targets": [illegal.ref], "pay": "auto"})
            self.assertFalse(denied.ok)
            self.assertEqual(checkpoint, authoritative_state_hash(game.state))
        self.equip(game, equipment, legendary)
        self.assertIsNone(self.resolve(game))
        self.attached_and_granted(game, equipment, legendary)

        self.equip(game, equipment, other_legend)
        legend_change = self.replay(game, load=True)
        self.cast_for(legend_change, "B", overwrite, [other_legend.ref, regular.ref])
        self.resolve_top(legend_change)
        self.assertEqual("A", legend_change.state.cards[other_legend.object_id].controller)
        self.assertNotIn("legendary", legend_change.engine._effective_type_parts(legend_change.state.cards[other_legend.object_id])[2])
        self.assertIsNone(self.resolve(legend_change))
        self.attached_and_granted(legend_change, equipment, legendary)
        self.replay(legend_change, load=True)

        self.cast_for(game, "B", steal, [other_legend.ref], reserve={"U": 2})
        self.resolve_top(game)
        self.assertEqual("B", game.state.cards[other_legend.object_id].controller)
        self.assertIsNone(self.resolve(game))
        self.attached_and_granted(game, equipment, legendary)
        self.cast_for(game, "B", overwrite, [legendary.ref, regular.ref])
        self.resolve_top(game)
        self.assertNotIn("legendary", game.engine._effective_type_parts(game.state.cards[legendary.object_id])[2])
        self.attached_and_granted(game, equipment, legendary)
        self.replay(game, load=True)

    def test_historic_value_and_equip_require_closed_printed_scopes(self):
        from quorune.abilities import parse_activated_abilities
        from quorune.object_query_union import RECEIVER_UNION_CAPABILITY, historic_permanent_receiver_query

        text = ("This spell costs {X} less to cast, where X is the total mana value of historic permanents you control. "
                "(Artifacts, legendaries, and Sagas are historic.)")
        ir = compile_oracle_card(_record(text, 70060702), capability_registry=self.registry, capability_profile="commander_review")
        self.assertEqual("exact", ir.status, ir.material_residuals)
        node, = ir.faces[0].nodes
        self.assertEqual(text, node.text)
        self.assertIn(RECEIVER_UNION_CAPABILITY, node.capability_dependencies)
        term, = node.handlers[0]["reduction"]["terms"]
        metric = CastReductionMetric.from_dict(term["metric"])
        self.assertIs(CastReductionMetricKind.TOTAL_MANA_VALUE, metric.kind)
        self.assertEqual((CastReductionObjectQuery(CastReductionQueryScope.CONTROLLER_ZONE, historic_permanent_receiver_query()),),
                         metric.queries)
        self.assertEqual({"GENERIC": 1}, term["reduction"])
        for variant in (text.replace("you control", "you own"), text.replace("historic permanents", "historic cards in your hand")):
            changed = compile_oracle_card(_record(variant, 70060703), capability_registry=self.registry)
            self.assertTrue(changed.material_residuals, variant)

        for keywords in ((), ("Equip",)):
            equip, = parse_activated_abilities(card_name=self.name, oracle_text="Equip legendary creature {2}", keywords=keywords)
            self.assertEqual((True, {"GENERIC": 2}, ["legendary"]),
                             (equip.sorcery_speed, {key: count for key, count in equip.mana.items() if count},
                              list(equip.target_schema["supertypes_any"])))
            self.assertEqual("you", equip.target_schema["controller"])
        self.assertFalse(parse_activated_abilities(card_name=self.name, oracle_text="Equip legendary artifact {2}", keywords=("Equip",)))
