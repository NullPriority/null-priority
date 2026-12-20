from __future__ import annotations
from quorune.rules.capabilities import read_capability_registry_document

from pathlib import Path
import tempfile
import unittest
from unittest import mock

from common import keep_all, load_assets, make_session
from quorune.carddb import CardRecord
from quorune.compiler.optional_effect_templates import (
    FIXED_OPTIONAL_EFFECT_CAPABILITY,
    FIXED_OPTIONAL_EFFECT_MECHANIC,
    OPTIONAL_EFFECT_OPERATION,
)
from quorune.model import StackItem
from quorune.oracle_ir import compile_oracle_card
from quorune.projection import StateProjector
from quorune.record import checkpoint_envelope, replay_record
from quorune.rules.capabilities import (
    capability_dependencies_for_node,
    load_default_capability_registry,
)
from quorune.semantic_choices import (
    SemanticChoiceContext,
    SemanticChoiceContinuation,
    SemanticChoiceError,
    SemanticChoiceFrame,
    SnapshotSemanticChoiceQuery,
)
from quorune.semantic_choices.optional_effect import OptionalEffectHandler
from quorune.semantics import SemanticProgram


def optional_record(
    text: str,
    *,
    type_line: str = "Instant",
) -> CardRecord:
    return CardRecord(
        oracle_id="fixture:fixed-optional-effect-choice",
        name="Optional Effect Witness",
        mana_cost="{2}{U}",
        mana_value=3.0,
        type_line=type_line,
        oracle_text=text,
        power="2" if "Creature" in type_line else None,
        toughness="2" if "Creature" in type_line else None,
        loyalty=None,
        defense=None,
        colors=("U",),
        color_identity=("U",),
        keywords=(),
        produced_mana=(),
        layout="normal",
        released_at="2026-01-01",
        legalities={"commander": "legal"},
        faces=(),
        raw={},
    )


def choice_query() -> SnapshotSemanticChoiceQuery:
    return SnapshotSemanticChoiceQuery(
        seat_order=("A", "B", "C", "D"),
        active_order=("A", "B", "C", "D"),
    )


def choice_context(*, actor: str = "A") -> SemanticChoiceContext:
    return SemanticChoiceContext(
        actor=actor,
        stack_ref="S-optional-effect",
        stack_controller=actor,
        stack_label="Optional effect witness",
        source_ref="source-optional-effect",
        card_ref=None,
        semantic_program_id="test:optional-effect",
        semantic_program_version=1,
        query=choice_query(),
    )


def choice_continuation(effect) -> SemanticChoiceContinuation:
    return SemanticChoiceContinuation(
        handler_id="choice.effect.optional-fixed.v1",
        handler_version=1,
        stack_ref="S-optional-effect",
        effect=effect,
        remaining=(),
        destination=None,
        note="Optional effect witness",
        semantic_frame=SemanticChoiceFrame(
            semantic_program_id="test:optional-effect",
            semantic_program_version=1,
            stack_object="S-optional-effect",
            instruction_pointer=0,
            controller="A",
        ),
    )


class FixedOptionalEffectCompilerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.capabilities = load_default_capability_registry()

    def compile(self, text: str, *, type_line: str = "Instant"):
        return compile_oracle_card(
            optional_record(text, type_line=type_line),
            capability_registry=self.capabilities,
            capability_profile="commander_review",
        )

    def test_optional_have_clause_preserves_target_and_source_result(self):
        for text, operation in (
            ("Whenever you cast an enchantment spell, you may have target creature get -2/-2 until end of turn.", "modify_stats_until_end_of_turn"),
            ("Whenever a player casts a Kithkin spell, you may have target player lose 1 life.", "lose_life"),
            ("Whenever a Dinosaur you control enters, you may have this creature deal 1 damage to each creature.", "damage_fixed_set"),
        ):
            with self.subTest(text=text):
                ir = self.compile(text, type_line="Creature — Wizard")
                self.assertEqual("exact", ir.status, ir.material_residuals)
                node = ir.faces[0].nodes[0]
                self.assertEqual(OPTIONAL_EFFECT_OPERATION, node.effects[0]["op"])
                self.assertEqual(operation, node.effects[0]["effects"][0]["op"])
                self.assertIn(FIXED_OPTIONAL_EFFECT_CAPABILITY, node.capability_dependencies)

    def test_optional_have_omission_dependency_and_open_result_fail_closed(self):
        import json
        from common import ROOT
        from quorune.rules.capabilities import CapabilityRegistry
        from quorune.compiler import optional_effect_templates

        text = "Whenever you cast an enchantment spell, you may have target creature get -2/-2 until end of turn."
        with mock.patch.object(optional_effect_templates, "_OPTIONAL_HAVE_RESULT") as parser:
            parser.fullmatch.return_value = None
            self.assertNotEqual("exact", self.compile(text, type_line="Creature — Wizard").status)
        raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        cap = next(row for row in raw["capabilities"] if row["id"] == FIXED_OPTIONAL_EFFECT_CAPABILITY)
        cap.update(status="blocked", blockers=["withdrawn optional-result owner"])
        registry = CapabilityRegistry(raw)
        registry.mark_evidence_verified("0" * 64)
        self.assertNotEqual("exact", compile_oracle_card(optional_record(text, type_line="Creature — Wizard"),
            capability_registry=registry, capability_profile="commander_review").status)
        for body in (
            "you may have target creature get -X/-X until end of turn.",
            "you may have target creature get -2/-2 until end of turn. If you do, draw a card.",
            "you may have the chosen creature get -2/-2 until end of turn.",
            "you may have it deal 1 damage to target player.",
        ):
            with self.subTest(body=body):
                self.assertNotEqual("exact", self.compile("Whenever you cast an enchantment spell, " + body,
                    type_line="Creature — Wizard").status)

    def test_spell_trigger_and_activation_share_optional_effect_lowering(self):
        fixtures = (
            (
                "You may destroy target artifact.",
                "Instant",
                "spell_ability",
                "destroy",
            ),
            (
                "When this creature enters, you may return target creature "
                "to its owner's hand.",
                "Creature — Wizard",
                "triggered_ability",
                "bounce",
            ),
            (
                "{2}, {T}: You may create a Treasure token.",
                "Artifact",
                "activated_ability",
                "create_token",
            ),
            (
                "Whenever you cast a noncreature spell, you may gain 2 life.",
                "Creature — Wizard",
                "triggered_ability",
                "life",
            ),
        )
        for text, type_line, kind, nested_operation in fixtures:
            with self.subTest(text=text):
                ir = self.compile(text, type_line=type_line)
                self.assertEqual("exact", ir.status, ir.material_residuals)
                node = ir.faces[0].nodes[0]
                self.assertEqual(kind, node.kind)
                self.assertEqual(OPTIONAL_EFFECT_OPERATION, node.effects[0]["op"])
                self.assertEqual("$controller", node.effects[0]["player"])
                self.assertEqual(
                    nested_operation,
                    node.effects[0]["effects"][0]["op"],
                )
                self.assertIn(
                    FIXED_OPTIONAL_EFFECT_CAPABILITY,
                    node.capability_dependencies,
                )
                self.assertIn(FIXED_OPTIONAL_EFFECT_MECHANIC, node.mechanics)

    def test_optional_clause_preserves_mandatory_sequence_sibling(self):
        fixtures = (
            (
                "When this creature enters, you may destroy target artifact. "
                "Draw a card.",
                "Creature — Wizard",
                0,
                "destroy",
                (OPTIONAL_EFFECT_OPERATION, "draw"),
            ),
            (
                "Destroy target creature. You may gain 3 life.",
                "Instant",
                1,
                "life",
                ("destroy", OPTIONAL_EFFECT_OPERATION),
            ),
        )
        for (
            text,
            type_line,
            optional_index,
            nested_operation,
            operations,
        ) in fixtures:
            with self.subTest(text=text):
                ir = self.compile(text, type_line=type_line)

                self.assertEqual("exact", ir.status, ir.material_residuals)
                node = ir.faces[0].nodes[0]
                self.assertEqual(
                    operations,
                    tuple(effect["op"] for effect in node.effects),
                )
                self.assertEqual(
                    nested_operation,
                    node.effects[optional_index]["effects"][0]["op"],
                )
                self.assertIn(
                    "resolution.effect_sequence.fixed_clauses",
                    node.capability_dependencies,
                )

    def test_existing_optional_counter_identity_is_preserved(self):
        ir = self.compile(
            "Whenever you cast a noncreature spell, you may put a +1/+1 "
            "counter on this creature.",
            type_line="Creature — Wizard",
        )

        self.assertEqual("exact", ir.status, ir.material_residuals)
        node = ir.faces[0].nodes[0]
        self.assertEqual("offer_optional_counter_placement", node.effects[0]["op"])
        self.assertNotIn(FIXED_OPTIONAL_EFFECT_CAPABILITY, node.capability_dependencies)

    def test_existing_atomic_owner_variants_are_explicit_positive_witnesses(self):
        fixtures = (
            (
                "At the beginning of your upkeep, you may draw a card.",
                "Creature — Fixture",
                OPTIONAL_EFFECT_OPERATION,
                "draw",
            ),
            (
                "Whenever this creature deals combat damage to a player, you may "
                "draw a card.",
                "Creature — Fixture",
                OPTIONAL_EFFECT_OPERATION,
                "draw",
            ),
            (
                "You may put a +1/+1 counter on target creature.",
                "Instant",
                OPTIONAL_EFFECT_OPERATION,
                "place_counters",
            ),
            (
                "You may remove all counters from target permanent.",
                "Instant",
                OPTIONAL_EFFECT_OPERATION,
                "remove_all_counters",
            ),
            (
                "You may remove a +1/+1 counter from target creature.",
                "Instant",
                OPTIONAL_EFFECT_OPERATION,
                "remove_counters",
            ),
            (
                "You may put a +1/+1 counter on each creature you control.",
                "Sorcery",
                OPTIONAL_EFFECT_OPERATION,
                "place_counters_on_set",
            ),
            (
                "You may put a +1/+1 counter on each of up to two target creatures.",
                "Instant",
                OPTIONAL_EFFECT_OPERATION,
                "place_counters_on_targets",
            ),
            (
                "You may support 2.",
                "Sorcery",
                OPTIONAL_EFFECT_OPERATION,
                "place_counters_on_targets",
            ),
            (
                "You may surveil 2.",
                "Instant",
                OPTIONAL_EFFECT_OPERATION,
                "surveil",
            ),
            (
                "You may put a +1/+1 counter and a flying counter on target "
                "creature.",
                "Instant",
                OPTIONAL_EFFECT_OPERATION,
                "place_counter_batch",
            ),
            (
                "You may tap target creature.",
                "Instant",
                OPTIONAL_EFFECT_OPERATION,
                "tap",
            ),
            (
                "You may untap target creature.",
                "Instant",
                OPTIONAL_EFFECT_OPERATION,
                "untap",
            ),
            (
                "You may counter target spell.",
                "Instant",
                OPTIONAL_EFFECT_OPERATION,
                "counter_stack_target",
            ),
            (
                "You may mill three cards.",
                "Sorcery",
                OPTIONAL_EFFECT_OPERATION,
                "mill",
            ),
            (
                "You may destroy target creature.",
                "Instant",
                OPTIONAL_EFFECT_OPERATION,
                "destroy",
            ),
            (
                "You may return target creature to its owner's hand.",
                "Instant",
                OPTIONAL_EFFECT_OPERATION,
                "bounce",
            ),
            (
                "You may return target tapped creature an opponent controls "
                "to its owner's hand.",
                "Instant",
                OPTIONAL_EFFECT_OPERATION,
                "bounce",
            ),
            (
                "You may return target Goblin card from your graveyard to "
                "your hand.",
                "Sorcery",
                OPTIONAL_EFFECT_OPERATION,
                "return_graveyard_card_to_owner_hand",
            ),
            (
                "You may exile target creature.",
                "Instant",
                OPTIONAL_EFFECT_OPERATION,
                "exile_permanent",
            ),
        )
        for text, type_line, outer_operation, nested_operation in fixtures:
            with self.subTest(text=text):
                ir = self.compile(text, type_line=type_line)
                self.assertEqual("exact", ir.status, ir.material_residuals)
                node = ir.faces[0].nodes[0]
                self.assertEqual(outer_operation, node.effects[0]["op"])
                if nested_operation is None:
                    self.assertNotIn(
                        FIXED_OPTIONAL_EFFECT_CAPABILITY,
                        node.capability_dependencies,
                    )
                else:
                    self.assertEqual(
                        nested_operation,
                        node.effects[0]["effects"][0]["op"],
                    )
                    self.assertIn(
                        FIXED_OPTIONAL_EFFECT_CAPABILITY,
                        node.capability_dependencies,
                    )

    def test_optional_effect_exclusions_remain_material(self):
        fixtures = (
            "You may pay {X}. If you do, draw a card.",
            "You may choose target creature.",
            "You may have the chosen creature gain flying until end of turn.",
            "You may destroy target artifact if you control a Wizard.",
            "You may destroy target artifact and you may draw a card.",
            "You may destroy target artifact. If you do, draw a card.",
        )
        for text in fixtures:
            with self.subTest(text=text):
                ir = self.compile(text)
                self.assertNotEqual("exact", ir.status)
                self.assertTrue(ir.material_residuals)

    def test_whole_card_fixed_payment_uses_payment_not_optional_effect_owner(self):
        from quorune.compiler.optional_payment_templates import FIXED_OPTIONAL_MANA_PAYMENT_CAPABILITY, OPTIONAL_MANA_PAYMENT_OPERATION
        ir=self.compile('You may pay {1}. If you do, draw a card.')
        self.assertEqual('exact',ir.status,ir.material_residuals)
        node=ir.faces[0].nodes[0]
        self.assertEqual(OPTIONAL_MANA_PAYMENT_OPERATION,node.effects[0]['op'])
        self.assertIn(FIXED_OPTIONAL_MANA_PAYMENT_CAPABILITY,node.capability_dependencies)
        self.assertNotIn(FIXED_OPTIONAL_EFFECT_CAPABILITY,node.capability_dependencies)

    def test_optional_effect_shape_and_handler_mutants_fail_closed(self):
        text = "You may destroy target artifact."
        ir = self.compile(text)
        node = ir.faces[0].nodes[0]
        expected = set(node.capability_dependencies)
        self.assertIn(FIXED_OPTIONAL_EFFECT_CAPABILITY, expected)

        wrapper = dict(node.effects[0])
        nested = dict(wrapper["effects"][0])
        mutants = (
            ({**wrapper, "player": "$source.controller"}, node.target_schema),
            ({**wrapper, "unexpected": True}, node.target_schema),
            ({**wrapper, "effects": []}, node.target_schema),
            ({**wrapper, "effects": [{"op": "unknown"}]}, node.target_schema),
            (
                {
                    **wrapper,
                    "effects": [
                        {
                            "op": OPTIONAL_EFFECT_OPERATION,
                            "player": "$controller",
                            "effects": [nested],
                        }
                    ],
                },
                node.target_schema,
            ),
            (wrapper, None),
        )
        for effect, schema in mutants:
            with self.subTest(effect=effect, schema=schema):
                self.assertFalse(
                    capability_dependencies_for_node(
                        effects=(effect,),
                        target_schema=schema,
                        mechanic_ids=node.mechanics,
                    )
                )
        self.assertFalse(
            capability_dependencies_for_node(
                effects=node.effects,
                target_schema=node.target_schema,
                mechanic_ids=tuple(
                    mechanic
                    for mechanic in node.mechanics
                    if mechanic != FIXED_OPTIONAL_EFFECT_MECHANIC
                ),
            )
        )

        with mock.patch(
            "quorune.oracle_ir.fixed_optional_effect_template",
            return_value=None,
        ):
            mutant = self.compile(text)
        self.assertNotEqual("exact", mutant.status)

        handler = OptionalEffectHandler()
        malformed = {
            "op": OPTIONAL_EFFECT_OPERATION,
            "player": "A",
            "effects": [{"op": "unknown"}],
        }
        with self.assertRaisesRegex(
            SemanticChoiceError,
            "not represented",
        ):
            handler.prepare(malformed, choice_context())


class FixedOptionalEffectChoiceTests(unittest.TestCase):
    def setUp(self) -> None:
        self.handler = OptionalEffectHandler()
        self.effect = {
            "op": OPTIONAL_EFFECT_OPERATION,
            "player": "A",
            "effects": [
                {
                    "op": "draw",
                    "player": "A",
                    "count": 1,
                    "private": True,
                }
            ],
        }

    def test_optional_choice_apply_and_decline_resume_exact_effect(self):
        prepared = self.handler.prepare(self.effect, choice_context())

        self.assertEqual(
            ("apply", "decline"),
            prepared.request.choice.legal_values,
        )
        applied = self.handler.complete(
            choice_continuation(self.effect),
            {"choice": "apply"},
            choice_query(),
        )
        declined = self.handler.complete(
            choice_continuation(self.effect),
            {"choice": "decline"},
            choice_query(),
        )
        self.assertEqual("draw", applied.prepend_effects[0]["op"])
        self.assertFalse(declined.prepend_effects)

    def test_optional_effect_handler_rejects_wrong_chooser_and_nested_choice(self):
        with self.assertRaisesRegex(SemanticChoiceError, "active controller"):
            self.handler.prepare(self.effect, choice_context(actor="B"))
        with self.assertRaisesRegex(SemanticChoiceError, "cannot nest"):
            self.handler.prepare(
                {
                    **self.effect,
                    "effects": [
                        {
                            "op": OPTIONAL_EFFECT_OPERATION,
                            "player": "A",
                            "effects": self.effect["effects"],
                        }
                    ],
                },
                choice_context(),
            )
        with self.assertRaisesRegex(SemanticChoiceError, "fields are malformed"):
            self.handler.prepare(
                {**self.effect, "unexpected": True},
                choice_context(),
            )


class FixedOptionalEffectIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db, cls.mishra, cls.zimone = load_assets()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.db.close()

    def test_optional_effect_choice_is_controller_scoped_atomic_private_and_replays(
        self,
    ):
        session = make_session(
            self.db,
            self.mishra,
            self.zimone,
            players=4,
            seed=13601,
            auto_pass_empty=False,
        )
        keep_all(session)
        engine = session.engine
        engine.permissions.invalidate_current()
        engine.state.pending_decision = None
        engine.state.priority_player = None
        program = SemanticProgram(
            key="test:fixed-optional-effect-replay",
            label="Fixed optional effect replay witness",
            effects=[
                {
                    "op": OPTIONAL_EFFECT_OPERATION,
                    "player": "$controller",
                    "effects": [
                        {
                            "op": "draw",
                            "player": "$controller",
                            "count": 1,
                            "private": True,
                        }
                    ],
                }
            ],
            trust_level="provisional",
        )
        engine.semantics.put(program)
        item = StackItem(
            stack_id="fixed-optional-effect-replay",
            ref="S-fixed-optional-effect-replay",
            kind="triggered_ability",
            controller="B",
            label=program.label,
            semantic_key=program.key,
            visibility=["A", "B", "C", "D"],
        )
        engine.state.stack.append(item)
        before = len(engine.state.players["B"].zones["hand"])

        engine._begin_resolve_item(
            item,
            program.effects,
            None,
            note="fixed optional effect replay",
        )

        self.assertEqual("semantic.choice", engine.state.pending_decision.kind)
        self.assertEqual(before, len(engine.state.players["B"].zones["hand"]))
        projector = StateProjector(self.db, engine.state)
        self.assertIsNotNone(projector._decision("pilot:B"))
        for seat in ("A", "C", "D"):
            with self.subTest(seat=seat):
                self.assertIsNone(projector._decision(f"pilot:{seat}"))
        session.initial_checkpoint = checkpoint_envelope(engine.state)
        session.commands.clear()
        session.decisions.clear()

        result = session.act(
            "pilot:B",
            {
                "action_id": "choose",
                "choice": "apply",
                "reason": "Apply the represented optional effect.",
            },
        )

        self.assertTrue(result.ok, result.summary)
        self.assertEqual(
            before + 1,
            len(engine.state.players["B"].zones["hand"]),
        )
        with tempfile.TemporaryDirectory() as temporary:
            record_dir = Path(temporary) / "fixed-optional-effect-replay"
            session.save(record_dir)
            replay = replay_record(record_dir, self.db, verify=True)
        self.assertTrue(replay["ok"], replay)


class OptionalSourceAnimationAndDamageNativeTests(unittest.TestCase):
    def test_optional_become_and_source_it_deal_seven_cards_and_replay(self):
        from dataclasses import replace
        import json
        from common import ROOT
        from inherited_composition_fixture import InheritedNativeFixture
        from quorune.carddb import CardDatabase
        from quorune.card_programs.adapters import compile_best_available_card_program
        from quorune.card_programs.binding import bind_card_program_runtime
        from quorune.compiler.binding_optional_results import binding_aware_optional_result
        from quorune.deck import DeckDefinition, DeckEntry
        from quorune.oracle_ir import compile_oracle_card
        from quorune.semantics import SemanticRegistry
        from scripts.build_test_database import build_fixture_database

        fixture_cards = [
            {"oracle_id": "de3ed52e-7cc2-49ea-96d9-4254aac46168", "name": "Angel's Tomb", "mana_cost": "{3}", "cmc": 3.0, "type_line": "Artifact", "oracle_text": "Whenever a creature you control enters, you may have this artifact become a 3/3 white Angel artifact creature with flying until end of turn.", "power": None, "toughness": None, "loyalty": None, "defense": None, "colors": [], "color_identity": [], "keywords": [], "produced_mana": [], "layout": "normal", "legalities": {"commander": "legal"}, "released_at": "2025-01-24"},
            {"oracle_id": "cc261487-060f-47e6-ac5e-a204254058b3", "name": "Riddleform", "mana_cost": "{1}{U}", "cmc": 2.0, "type_line": "Enchantment", "oracle_text": "Whenever you cast a noncreature spell, you may have this enchantment become a 3/3 Sphinx creature with flying in addition to its other types until end of turn.\n{2}{U}: Scry 1. (Look at the top card of your library. You may put that card on the bottom.)", "power": None, "toughness": None, "loyalty": None, "defense": None, "colors": ["U"], "color_identity": ["U"], "keywords": ["Scry"], "produced_mana": [], "layout": "normal", "legalities": {"commander": "legal"}, "released_at": "2020-08-13"},
            {"oracle_id": "c92f1d40-0441-4ede-9363-78821ff15f88", "name": "Skirk Commando", "mana_cost": "{1}{R}{R}", "cmc": 3.0, "type_line": "Creature — Goblin", "oracle_text": "Whenever this creature deals combat damage to a player, you may have it deal 2 damage to target creature that player controls.\nMorph {2}{R} (You may cast this card face down as a 2/2 creature for {3}. Turn it face up any time for its morph cost.)", "power": "2", "toughness": "1", "loyalty": None, "defense": None, "colors": ["R"], "color_identity": ["R"], "keywords": ["Morph"], "produced_mana": [], "layout": "normal", "legalities": {"commander": "legal"}, "released_at": "2010-06-18"},
            {"oracle_id": "1a02cb6d-965a-4eeb-b126-8e153d4832a2", "name": "Snapping Thragg", "mana_cost": "{4}{R}", "cmc": 5.0, "type_line": "Creature — Beast", "oracle_text": "Whenever this creature deals combat damage to a player, you may have it deal 3 damage to target creature that player controls.\nMorph {4}{R}{R} (You may cast this card face down as a 2/2 creature for {3}. Turn it face up any time for its morph cost.)", "power": "3", "toughness": "3", "loyalty": None, "defense": None, "colors": ["R"], "color_identity": ["R"], "keywords": ["Morph"], "produced_mana": [], "layout": "normal", "legalities": {"commander": "legal"}, "released_at": "2002-10-07"},
            {"oracle_id": "35553c2a-0150-49e4-81da-f356c6a17253", "name": "Sanguine Statuette", "mana_cost": "{1}{R}", "cmc": 2.0, "type_line": "Artifact", "oracle_text": 'When this artifact enters, create a Blood token. (It\'s an artifact with "{1}, {T}, Discard a card, Sacrifice this token: Draw a card.")\nWhenever you sacrifice a Blood token, you may have this artifact become a 3/3 Vampire artifact creature with haste until end of turn.', "power": None, "toughness": None, "loyalty": None, "defense": None, "colors": ["R"], "color_identity": ["R"], "keywords": [], "produced_mana": [], "layout": "normal", "legalities": {"commander": "legal"}, "released_at": "2021-11-19"},
            {"oracle_id": "575f032a-6ae8-4f4f-ab0b-983e7c76ad7f", "name": "Glint Hawk Idol", "mana_cost": "{2}", "cmc": 2.0, "type_line": "Artifact", "oracle_text": "Whenever another artifact you control enters, you may have this artifact become a 2/2 Bird artifact creature with flying until end of turn.\n{W}: This artifact becomes a 2/2 Bird artifact creature with flying until end of turn.", "power": None, "toughness": None, "loyalty": None, "defense": None, "colors": [], "color_identity": ["W"], "keywords": [], "produced_mana": [], "layout": "normal", "legalities": {"commander": "legal"}, "released_at": "2015-05-22"},
            {"oracle_id": "73f6619c-9d92-434e-9f06-52e0ff15cb5e", "name": "Reptilian Reflection", "mana_cost": "{2}{R}", "cmc": 3.0, "type_line": "Enchantment", "oracle_text": "Whenever you cycle a card, you may have this enchantment become a 5/4 Dinosaur creature with trample and haste in addition to its other types until end of turn.", "power": None, "toughness": None, "loyalty": None, "defense": None, "colors": ["R"], "color_identity": ["R"], "keywords": [], "produced_mana": [], "layout": "normal", "legalities": {"commander": "legal"}, "released_at": "2022-12-02"},
            {"oracle_id": "ce690da4-6d22-4013-aef3-596d331813e4", "name": "Karplusan Wolverine", "mana_cost": "{R}", "cmc": 1.0, "type_line": "Snow Creature — Wolverine Beast", "oracle_text": "Whenever this creature becomes blocked, you may have it deal 1 damage to any target.", "power": "1", "toughness": "1", "loyalty": None, "defense": None, "colors": ["R"], "color_identity": ["R"], "keywords": [], "produced_mana": [], "layout": "normal", "legalities": {"commander": "legal"}, "released_at": "2006-07-21"},
        ]

        class _Harness(InheritedNativeFixture, unittest.TestCase):
            pass

        with tempfile.TemporaryDirectory() as tmp:
            fixture = Path(tmp) / "wave4_optional.json"
            fixture.write_text(json.dumps({
                "schema_version": 1, "source": "Pinned Wave 4 optional source witness", "cards": fixture_cards,
            }), encoding="utf-8")
            db_path = Path(tmp) / "wave4_optional.sqlite3"
            build_fixture_database([ROOT / "tests/fixtures/bound-effect-program-cards.json", fixture], db_path)
            db = CardDatabase(db_path)
            try:
                registry = load_default_capability_registry()
                sem = SemanticRegistry()
                options = {"capability_registry": registry, "capability_profile": "commander_review"}
                for row in fixture_cards:
                    name = row["name"]
                    with self.subTest(card=name):
                        rec = db.lookup(name, fuzzy=False)
                        ir = compile_oracle_card(rec, **options)
                        self.assertEqual("exact", ir.status, ir.material_residuals)
                        prog = compile_best_available_card_program(db, rec, semantic_registry=sem, **options)
                        bound = bind_card_program_runtime(prog, capability_registry=registry, profile="commander_review")
                        self.assertTrue(bound["strict_capability_ready"], bound)
                        self.assertEqual("capability_closed", bound["trust_basis"])
                # Negative: non-source allow_source_it_deal=False must NOT rewrite "have it deal".
                seen = []
                self.assertIsNone(binding_aware_optional_result(
                    "you may have it deal 2 damage to target creature.",
                    allow_source_it_deal=False,
                    compile_child=lambda text: (seen.append(text) or None, False),
                ))
                self.assertFalse(any("this creature" in s for s in seen))
                # Negative: altered oracle texts fail closed.
                tomb_bad = replace(db.lookup("Angel's Tomb", fuzzy=False), oracle_text=db.lookup("Angel's Tomb", fuzzy=False).oracle_text.replace("3/3", "X/X"))
                self.assertNotEqual("exact", compile_oracle_card(tomb_bad, **options).status)

                h = _Harness("runTest")
                h.db = db
                h.registry = registry
                h.deck = DeckDefinition("Wave 4 optional witness", [
                    DeckEntry("Generic Bound Commander", 1, "commander"),
                    DeckEntry("Generic Bound Plains", 30),
                ], ["Generic Bound Commander"])

                # 1. Angel's Tomb: accept animates, decline keeps artifact-only.
                for accept in (True, False):
                    with self.subTest(angels_tomb_accept=accept):
                        game = h.session(94828400 + int(accept))
                        tomb = h.add(game.engine, "Angel's Tomb", ref="tomb-a")
                        creature = h.add(game.engine, "Generic Bound Body", zone="hand", ref="body-a")
                        h.assert_closed(game, tomb)
                        h.prepare(game, mana={"W": 1})
                        h.checkpoint(game)
                        res = game.act("pilot:A", {"action_id": f"cast:{creature.ref}", "pay": "auto"})
                        self.assertTrue(res.ok, res.summary)
                        pending = h.resolve(game)
                        self.assertEqual(("semantic.choice", ["A"]), (pending.kind, pending.actors))
                        game = h.replay(game, load=True)
                        res = game.act("pilot:A", {"action_id": "choose", "choice": "apply" if accept else "decline"})
                        self.assertTrue(res.ok, res.summary)
                        self.assertIsNone(h.resolve(game))
                        types, _, _ = game.engine._type_parts(game.engine._effective_card_data(game.state.cards[tomb.object_id])["type_line"])
                        self.assertEqual(accept, "creature" in types)
                        h.replay(game, load=True)

                # 2. Riddleform: noncreature spell triggers optional animation.
                game = h.session(94828410)
                riddle = h.add(game.engine, "Riddleform", ref="riddle-a")
                body = h.add(game.engine, "Generic Bound Body", ref="riddle-target")
                spell = h.add(game.engine, "Generic Bound Growth", zone="hand", ref="riddle-spell")
                h.assert_closed(game, riddle)
                h.prepare(game, mana={"G": 1})
                h.checkpoint(game)
                res = game.act("pilot:A", {"action_id": f"cast:{spell.ref}", "targets": [body.ref], "pay": "auto"})
                self.assertTrue(res.ok, res.summary)
                pending = h.resolve(game)
                self.assertEqual(("semantic.choice", ["A"]), (pending.kind, pending.actors))
                game = h.replay(game, load=True)
                res = game.act("pilot:A", {"action_id": "choose", "choice": "apply"})
                self.assertTrue(res.ok, res.summary)
                self.assertIsNone(h.resolve(game))
                eff = game.engine._effective_card_data(game.state.cards[riddle.object_id])
                self.assertIn("creature", game.engine._type_parts(eff["type_line"])[0])
                self.assertIn("Flying", eff["keywords"])
                h.replay(game, load=True)

                # 3. Skirk Commando: combat damage to B triggers optional 2 damage to B's creature.
                for accept in (True, False):
                    with self.subTest(skirk_accept=accept):
                        game = h.session(94828420 + int(accept))
                        skirk = h.add(game.engine, "Skirk Commando", ref="skirk-a")
                        skirk.acquired_control_turn_count = -1
                        victim = h.add(game.engine, "Generic Bound Body", seat="B", ref="victim-b")
                        h.assert_closed(game, skirk)
                        h.prepare(game)
                        h.checkpoint(game)
                        h.attack(game, [(skirk, "B")])
                        h.until(game, lambda current: h.trigger_count(current, skirk) > 0)
                        pending = game.state.pending_decision
                        self.assertEqual(("semantic.target", ["A"]), (pending.kind, pending.actors))
                        res = game.act("pilot:A", {"action_id": "choose", "targets": [victim.ref]})
                        self.assertTrue(res.ok, res.summary)
                        pending = h.resolve(game)
                        self.assertEqual(("semantic.choice", ["A"]), (pending.kind, pending.actors))
                        game = h.replay(game, load=True)
                        res = game.act("pilot:A", {"action_id": "choose", "choice": "apply" if accept else "decline"})
                        self.assertTrue(res.ok, res.summary)
                        self.assertIsNone(h.resolve(game))
                        current = game.state.cards[victim.object_id]
                        self.assertEqual(2 if accept else 0, current.marked_damage)
                        h.replay(game, load=True)
            finally:
                db.close()


if __name__ == "__main__":
    unittest.main()
