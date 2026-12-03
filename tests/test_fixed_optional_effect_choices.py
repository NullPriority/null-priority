from __future__ import annotations

from common import fixture_card_named

import json
from pathlib import Path
import tempfile
import unittest
from unittest import mock

from common import ROOT, keep_all, load_assets, make_session
from inherited_composition_fixture import InheritedNativeFixture
from quorune.card_programs.adapters import compile_card_program
from quorune.card_programs.binding import bind_card_program_runtime
from quorune.carddb import CardDatabase, CardRecord
from quorune.compiler.optional_effect_templates import (
    FIXED_OPTIONAL_EFFECT_CAPABILITY,
    FIXED_OPTIONAL_EFFECT_MECHANIC,
    OPTIONAL_EFFECT_OPERATION,
)
from quorune.compiler.token_templates import fixed_token_creation_effect_template
from quorune.deck import DeckDefinition, DeckEntry
from quorune.model import StackItem
from quorune.oracle_ir import compile_oracle_card
from quorune.projection import StateProjector
from quorune.record import authoritative_state_hash, checkpoint_envelope, replay_record
from quorune.rules.capabilities import (
    capability_dependencies_for_node,
    load_default_capability_registry,
)
from quorune.rules.token_creation_capability_shapes import (
    fixed_token_creation_node_capabilities,
    token_creation_component_mechanics,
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
from scripts.build_test_database import build_fixture_database


TOKEN_CLAUSE = "create a 2/3 green Beast creature token"
NAMED_TOKEN_CLAUSE = TOKEN_CLAUSE + " named Vellum Surveyor"
OPTIONAL_ENTRY_TRIGGER = "When this creature enters, you may "
OPTIONAL_UPKEEP_WHOLE_HAND = (
    "At the beginning of your upkeep, you may discard your entire hand. If you do, draw that many cards."
)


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

    def test_optional_whole_hand_draw_keeps_owned_committed_result(self):
        from quorune.compiler.discard_result_templates import discard_result_draw_template

        compiled = self.compile(OPTIONAL_UPKEEP_WHOLE_HAND, type_line="Enchantment")
        self.assertEqual("exact", compiled.status, compiled.material_residuals)
        node, = compiled.faces[0].nodes
        self.assertEqual("step.begin", node.event)
        self.assertIsNone(node.target_schema)
        offer, = node.effects
        self.assertEqual((OPTIONAL_EFFECT_OPERATION, "$controller"), (offer["op"], offer["player"]))
        stock = discard_result_draw_template("Discard your hand, then draw that many cards.")[1][0]
        self.assertEqual(1, stock["schema_version"])
        self.assertEqual((stock,), tuple(offer["effects"]))
        for change in (
            OPTIONAL_UPKEEP_WHOLE_HAND.replace("your entire hand", "two cards"),
            OPTIONAL_UPKEEP_WHOLE_HAND.replace("your entire hand", "another player's hand"),
            OPTIONAL_UPKEEP_WHOLE_HAND.replace("draw that many cards", "draw that many cards plus one"),
        ):
            with self.subTest(change=change):
                altered = self.compile(change, type_line="Enchantment")
                self.assertFalse(any(candidate.exact and candidate.effects == node.effects
                                     for face in altered.faces for candidate in face.nodes))

    def test_optional_named_token_composition_authenticates_the_leaf(self):
        named = fixed_token_creation_effect_template("C" + NAMED_TOKEN_CLAUSE[1:] + ".")
        unnamed = fixed_token_creation_effect_template("C" + TOKEN_CLAUSE[1:] + ".")
        marker = "fixed-named-token"
        token_capability = "token.creation.fixed_definition"
        for template, clause in ((named, NAMED_TOKEN_CLAUSE), (unnamed, TOKEN_CLAUSE)):
            with self.subTest(template=template.template_id):
                self.assertIn(token_capability, fixed_token_creation_node_capabilities(
                    effects=(template.effect,), target_schema=None, mechanic_ids=set(template.mechanics),
                ))
                ir = self.compile(
                    OPTIONAL_ENTRY_TRIGGER + clause + ".",
                    type_line="Creature — Scout",
                )
                self.assertEqual("exact", ir.status, ir.material_residuals)
                node, = ir.faces[0].nodes
                wrapper, = node.effects
                self.assertEqual(OPTIONAL_EFFECT_OPERATION, wrapper["op"])
                self.assertEqual(template.effect, wrapper["effects"][0])
                self.assertIn(FIXED_OPTIONAL_EFFECT_CAPABILITY, node.capability_dependencies)
                self.assertIn(token_capability, node.capability_dependencies)

        mechanics = {*named.mechanics, FIXED_OPTIONAL_EFFECT_MECHANIC}
        self.assertIn(marker, token_creation_component_mechanics((named.effect,), mechanics))
        self.assertNotIn(marker, token_creation_component_mechanics((unnamed.effect,), mechanics))
        for malformed in (named.effect | {"name": ""}, named.effect | {"foreign_field": True}):
            self.assertNotIn(marker, token_creation_component_mechanics((malformed,), mechanics))

        def wrapper(effect):
            return {"op": OPTIONAL_EFFECT_OPERATION, "player": "$controller", "effects": [effect]}

        for effects, flags in (
            ((wrapper(named.effect),), mechanics - {marker}),
            ((wrapper(wrapper(named.effect)),), mechanics),
            ((wrapper(named.effect | {"name": ""}),), mechanics),
            ((wrapper(named.effect | {"foreign_field": True}),), mechanics),
        ):
            self.assertEqual((), capability_dependencies_for_node(
                effects=effects, target_schema=None, mechanic_ids=flags,
            ))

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
        raw = json.loads((ROOT / "quorune/rules/capability-registry.json").read_text(encoding="utf-8"))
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


class FixedOptionalNamedTokenNativeTests(unittest.TestCase):
    def test_optional_named_token_native_choice_retry_and_replay(self):
        commander = {
            "oracle_id": "00000000-0000-4000-8000-040000000201",
            "name": "Brindle Cartographer",
            "mana_cost": "{0}",
            "cmc": 0,
            "type_line": "Legendary Creature — Scout",
            "oracle_text": OPTIONAL_ENTRY_TRIGGER + NAMED_TOKEN_CLAUSE + ".",
            "power": "1",
            "toughness": "4",
            "layout": "normal",
            "legalities": {"commander": "legal"},
        }
        land = {
            "oracle_id": "00000000-0000-4000-8000-040000000202",
            "name": "Papercut Terrace",
            "mana_cost": "",
            "cmc": 0,
            "type_line": "Basic Land",
            "oracle_text": "",
            "layout": "normal",
            "legalities": {"commander": "legal"},
        }
        with tempfile.TemporaryDirectory() as temporary:
            folder = Path(temporary)
            fixture = folder / "synthetic.json"
            fixture.write_text(json.dumps({
                "schema_version": 1,
                "fixture_kind": "public_exact-list_card_data",
                "cards": [commander, land],
                "rulings": [],
            }), encoding="utf-8")
            database = folder / "synthetic.sqlite3"
            build_fixture_database([fixture], database)
            db = CardDatabase(database)
            try:
                self.exercise_native_choices(db, commander["name"], land["name"], folder)
            finally:
                db.close()

    def exercise_native_choices(self, db, commander, land, folder):
        registry = load_default_capability_registry()
        profile = "commander_review"
        program = compile_card_program(
            db, fixture_card_named(db, commander), capability_registry=registry,
            capability_profile=profile, trust_level="trusted",
        )
        self.assertTrue(program.trust_closure["strict_capability_ready"], program.trust_closure)
        binding = bind_card_program_runtime(program, capability_registry=registry, profile=profile)
        self.assertTrue(binding["strict_capability_ready"], binding)
        deck = DeckDefinition("Brindle witness", [DeckEntry(commander, 1, "commander"), DeckEntry(land, 30)], [commander])

        for choice in ("decline", "apply"):
            with self.subTest(choice=choice):
                session = make_session(db, deck, deck, players=2, seed=4851)
                keep_all(session)
                self.pass_to(session, lambda: session.state.phase == "precombat_main")
                source = next(card for card in session.state.cards.values()
                              if card.printed_name == commander and card.owner == "A")
                cast, = (action for action in session.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
                         if action.get("action") == "cast" and action.get("card") == source.ref)
                result = session.act("pilot:A", {"action_id": cast["id"], "pay": "auto"})
                self.assertTrue(result.ok, result.summary)
                self.pass_to(session, lambda: session.state.pending_decision.kind == "semantic.choice")
                self.assertEqual(["pilot:A"], list(session.pending_principals()))
                before = authoritative_state_hash(session.state)
                event_count = len(session.state.events)
                command = {"action_id": "choose", "choice": choice}
                self.assertFalse(session.act("pilot:B", command).ok)
                self.assertFalse(session.act("pilot:A", command | {"choice": "unknown"}).ok)
                self.assertEqual(before, authoritative_state_hash(session.state))
                self.assertEqual(event_count, len(session.state.events))
                result = session.act("pilot:A", command)
                self.assertTrue(result.ok, result.summary)
                tokens = [card for card in session.state.cards.values() if card.is_token]
                self.assertEqual(int(choice == "apply"), len(tokens))
                if tokens:
                    token, = tokens
                    self.assertEqual(("Vellum Surveyor", "A", "battlefield"), (
                        token.printed_name, token.controller, token.zone,
                    ))
                result_codes = tuple(event.code for event in session.state.events[event_count:]
                                     if event.code in {"token.create", "stack.resolve"})
                self.assertEqual(("token.create", "stack.resolve") if tokens else ("stack.resolve",), result_codes)
                record = folder / choice
                session.save(record)
                replay = replay_record(record, db, verify=True)
                self.assertTrue(replay["ok"], replay)
                self.assertEqual(authoritative_state_hash(session.state), replay["final_state_hash"])

    def pass_to(self, session, ready):
        for _ in range(24):
            if ready():
                return
            self.assertEqual("priority", session.state.pending_decision.kind)
            result = session.act(session.pending_principals()[0], {"action_id": "pass"})
            self.assertTrue(result.ok, result.summary)
        self.fail("Synthetic session did not reach the expected decision.")


class OptionalUpkeepWholeHandNativeTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        directory = Path(cls.temporary.name)
        fixture = directory / "whole-hand-upkeep-originals.json"
        cards = []
        for index, name, mana, value, colors, text, kind in (
            (2851, "Hearthglass Ledger", "{2}{U}", 3, ["U"], OPTIONAL_UPKEEP_WHOLE_HAND, "Enchantment"),
            (2852, "Silt Glass", "{1}{B}", 2, ["B"],
             "Flash\nIf a card would be put into an opponent's graveyard from anywhere, exile it instead.",
             "Enchantment"),
            (2853, "Nightwatch Plate", "{1}", 1, [], "", "Artifact"),
        ):
            cards.append({
                "oracle_id": f"00000000-0000-4000-8000-{index:012d}", "name": name, "type_line": kind,
                "mana_cost": mana, "cmc": value, "colors": colors, "color_identity": colors,
                "oracle_text": text, "layout": "normal", "released_at": "2024-01-01",
                "legalities": {"commander": "legal"},
            })
        fixture.write_text(json.dumps({"schema_version": 1, "cards": cards}), encoding="utf-8")
        database = directory / "whole-hand-upkeep.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/bound-effect-program-cards.json", fixture], database)
        cls.db = CardDatabase(database)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Hearthglass", [
            DeckEntry("Generic Bound Commander", 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], ["Generic Bound Commander"])

    def test_optional_upkeep_whole_hand_draw_replays_apply_decline_and_empty(self):
        for index, case in enumerate(("redirect", "decline", "empty")):
            with self.subTest(case=case):
                game = self.session(2851040 + index)
                provider = self.add(game.engine, "Hearthglass Ledger", seat="B")
                redirect = self.add(game.engine, "Silt Glass", seat="C")
                for seat in ("A", "B"):
                    for object_id in tuple(game.state.players[seat].zones["hand"]):
                        game.engine.move_card(object_id, "library", log=False)
                original = [self.add(game.engine, "Nightwatch Plate", zone="hand", seat="B", ref=f"hearth-discard-{index}")
                            for index in range(0 if case == "empty" else 2)]
                incoming = [self.add(game.engine, "Nightwatch Plate", zone="library", seat="B", ref=f"hearth-draw-{index}")
                            for index in range(2)]
                for card in incoming:
                    card.known_to.clear()
                    card.revealed_to.clear()
                for card in (provider, redirect):
                    self.assert_closed(game, card)
                game.state.config.semantic_policy = "trusted_only"
                self.prepare(game)
                self.checkpoint(game)

                self.until(game, lambda current: getattr(current.state.pending_decision, "kind", None) == "semantic.choice")
                self.assertEqual(("B", "upkeep"), (game.state.active_player, game.state.step))
                self.assertEqual(["B"], game.state.pending_decision.actors)
                self.assertEqual([provider.object_id], [item.source_object_id for item in game.state.stack])
                for viewer in ("pilot:A", "pilot:C", "pilot:D", "spectator"):
                    packet = game.packet(viewer, full=True)
                    self.assertIsNone(packet["decision"])
                    for card in (*original, *incoming):
                        self.assertNotIn(card.ref, json.dumps(packet))
                game = self.replay(game, load=True)
                before = authoritative_state_hash(game.state)
                other_hands = {seat: tuple(game.state.players[seat].zones["hand"]) for seat in "ACD"}
                prior_discards = len(tuple(game.engine._current_turn_history("card_discarded")))
                command = {"action_id": "choose", "choice": "decline" if case == "decline" else "apply"}
                self.assertFalse(game.act("pilot:C", command).ok)
                self.assertEqual(before, authoritative_state_hash(game.state))
                accepted = game.act("pilot:B", command)
                self.assertTrue(accepted.ok, accepted.summary)
                self.settle(game)
                self.assertEqual("upkeep", game.state.step)
                want = incoming if case == "redirect" else original
                self.assertEqual({card.object_id for card in want}, set(game.state.players["B"].zones["hand"]))
                self.assertEqual(other_hands, {seat: tuple(game.state.players[seat].zones["hand"]) for seat in "ACD"})
                discards = tuple(game.engine._current_turn_history("card_discarded"))[prior_discards:]
                self.assertEqual(["B", "B"] if case == "redirect" else [], [event.actor for event in discards])
                for card in original:
                    self.assertEqual("exile" if case == "redirect" else "hand", game.state.cards[card.object_id].zone)
                for card in incoming:
                    self.assertEqual("hand" if case == "redirect" else "library", game.state.cards[card.object_id].zone)
                    for viewer in ("pilot:A", "pilot:C", "pilot:D", "spectator"):
                        self.assertNotIn(card.ref, json.dumps(game.packet(viewer, full=True)))
                self.replay(game, load=True)


if __name__ == "__main__":
    unittest.main()
