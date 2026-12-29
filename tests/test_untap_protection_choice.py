"""Focused unit and E2E tests for noncreature-cast untap + chosen-color protection."""

from __future__ import annotations

from contextlib import ExitStack
from copy import deepcopy
from dataclasses import replace
from pathlib import Path
import json
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from common import ROOT
from native_database_fixture import finish_bound_native_database, native_database_teardown
from quorune.ability_fragments import protection_specs
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.compiler import resolution_effect_templates
from quorune.compiler.fixed_counter_trigger_nodes import fixed_counter_trigger_binding
from quorune.compiler.ir_model import SourceSpan
from quorune.compiler.source_protection_choices import (
    CAPABILITY as PROTECTION_CHOICE_CAPABILITY,
    COLORS,
    source_protection_choice_template,
)
from quorune.compiler.untap_protection_choice_templates import (
    NONCREATURE_CAST_CONDITION,
    NONCREATURE_CAST_EVENT,
    TEMPLATE,
    TRIGGER_TEMPLATE,
    UNTAP_CAPABILITY,
    is_untap_source_protection_choice_effects,
    noncreature_cast_untap_protection_choice_node,
    noncreature_cast_untap_protection_choice_result,
    noncreature_cast_untap_protection_choice_template,
    untap_source_protection_choice_capabilities,
    untap_source_protection_choice_template,
)
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules import source_protection_choice_shapes
from quorune.rules.capabilities import CapabilityRegistry, read_capability_registry_document
import scenario_protocol_fixture as scenario
from scripts.build_test_database import build_fixture_database
import test_source_keyword_choices as controls

TRIGGER_LINE = (
    "Whenever you cast a noncreature spell, untap this creature. "
    "It gains protection from the color of your choice until end of turn."
)
BODY_LINE = (
    "untap this creature. "
    "It gains protection from the color of your choice until end of turn."
)
SYNTH_SOURCE_NAME = "Test Noncreature Protection Flyer"
SYNTH_SOURCE_ORACLE_ID = "fixture:untap-protection-choice-source"


def _fixture_cards_payload() -> dict:
    return {
        "schema_version": 1,
        "cards": [
            {
                "oracle_id": SYNTH_SOURCE_ORACLE_ID,
                "name": SYNTH_SOURCE_NAME,
                "mana_cost": "{4}{W}{U}",
                "mana_value": 6,
                "type_line": "Creature \u2014 Dragon",
                "oracle_text": f"Flying\n{TRIGGER_LINE}",
                "power": "6",
                "toughness": "4",
                "colors": ["U", "W"],
                "color_identity": ["U", "W"],
                "keywords": ["Flying"],
                "produced_mana": [],
                "layout": "normal",
                "released_at": "2026-01-01",
                "legalities": {"commander": "legal", "vintage": "legal"},
                "faces": [],
            },
            {
                "oracle_id": "fixture:upc-red-blocker",
                "name": "Test Red Ground Creature",
                "mana_cost": "{1}{R}",
                "mana_value": 2,
                "type_line": "Creature \u2014 Elemental",
                "oracle_text": "Flying",
                "power": "2",
                "toughness": "2",
                "colors": ["R"],
                "color_identity": ["R"],
                "keywords": ["Flying"],
                "produced_mana": [],
                "layout": "normal",
                "released_at": "2026-01-01",
                "legalities": {"commander": "legal", "vintage": "legal"},
                "faces": [],
            },
            {
                "oracle_id": "fixture:upc-green-blocker",
                "name": "Test Green Flyer",
                "mana_cost": "{1}{G}",
                "mana_value": 2,
                "type_line": "Creature \u2014 Bird",
                "oracle_text": "Flying",
                "power": "2",
                "toughness": "2",
                "colors": ["G"],
                "color_identity": ["G"],
                "keywords": ["Flying"],
                "produced_mana": [],
                "layout": "normal",
                "released_at": "2026-01-01",
                "legalities": {"commander": "legal", "vintage": "legal"},
                "faces": [],
            },
            {
                "oracle_id": "fixture:upc-noncreature-spell",
                "name": "Test Noncreature Artifact",
                "mana_cost": "{1}",
                "mana_value": 1,
                "type_line": "Artifact",
                "oracle_text": "",
                "power": None,
                "toughness": None,
                "colors": [],
                "color_identity": [],
                "keywords": [],
                "produced_mana": [],
                "layout": "normal",
                "released_at": "2026-01-01",
                "legalities": {"commander": "legal", "vintage": "legal"},
                "faces": [],
            },
            {
                "oracle_id": "fixture:upc-mountain",
                "name": "Mountain",
                "mana_cost": "",
                "mana_value": 0,
                "type_line": "Basic Land \u2014 Mountain",
                "oracle_text": "({T}: Add {R}.)",
                "power": None,
                "toughness": None,
                "colors": [],
                "color_identity": ["R"],
                "keywords": [],
                "produced_mana": ["R"],
                "layout": "normal",
                "released_at": "2026-01-01",
                "legalities": {"commander": "legal", "vintage": "legal"},
                "faces": [],
            },
        ],
    }


def _hub_hooks() -> ExitStack:
    """Temporarily activate the two minimal hub hooks pending hub integration."""
    original_template = resolution_effect_templates.source_protection_choice_template
    original_caps = source_protection_choice_shapes.source_protection_choice_capabilities

    def patched_template(text, *, source_is_permanent, source_card_types, source_name):
        composed = untap_source_protection_choice_template(
            text,
            source_is_permanent=source_is_permanent,
            source_card_types=source_card_types,
            source_name=source_name,
        )
        if composed is not None:
            return composed
        return original_template(
            text,
            source_is_permanent=source_is_permanent,
            source_card_types=source_card_types,
            source_name=source_name,
        )

    def patched_caps(*, effects, target_schema, mechanic_ids):
        composed = untap_source_protection_choice_capabilities(
            effects=effects,
            target_schema=target_schema,
            mechanic_ids=mechanic_ids,
        )
        if composed:
            return composed
        return original_caps(
            effects=effects,
            target_schema=target_schema,
            mechanic_ids=mechanic_ids,
        )

    stack = ExitStack()
    stack.enter_context(
        patch.object(resolution_effect_templates, "source_protection_choice_template", patched_template)
    )
    stack.enter_context(
        patch.object(source_protection_choice_shapes, "source_protection_choice_capabilities", patched_caps)
    )
    return stack


class UntapProtectionChoiceUnitTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.raw_registry = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        cls.registry = CapabilityRegistry(cls.raw_registry)
        cls.known_capabilities = {row["id"] for row in cls.raw_registry["capabilities"]}

    def test_template_composes_untap_and_source_protection_choice_with_zero_new_capabilities(self):
        compiled = untap_source_protection_choice_template(
            BODY_LINE,
            source_is_permanent=True,
            source_card_types=("Creature",),
            source_name=SYNTH_SOURCE_NAME,
        )
        self.assertIsNotNone(compiled)
        template_id, effects, schema, mechanics = compiled
        self.assertEqual(TEMPLATE, template_id)
        self.assertIsNone(schema)
        self.assertEqual(2, len(effects))
        self.assertEqual({"op": "untap", "card": "$source.zone_object"}, effects[0])

        _, (expected_choice,), _, _ = source_protection_choice_template(
            "this creature gains protection from the color of your choice until end of turn.",
            source_is_permanent=True,
            source_card_types=("Creature",),
            source_name=SYNTH_SOURCE_NAME,
        )
        self.assertEqual(expected_choice, effects[1])
        self.assertTrue(is_untap_source_protection_choice_effects(effects, target_schema=None, mechanic_ids=mechanics))

        deps = untap_source_protection_choice_capabilities(
            effects=effects,
            target_schema=None,
            mechanic_ids=mechanics,
        )
        self.assertEqual(
            (
                "continuous.resolution.fixed_characteristics_until_end_of_turn",
                PROTECTION_CHOICE_CAPABILITY,
                UNTAP_CAPABILITY,
                "protection.typed.debt",
            ),
            deps,
        )
        self.assertTrue(set(deps) <= self.known_capabilities)

    def test_full_trigger_template_and_self_name_subject(self):
        compiled = noncreature_cast_untap_protection_choice_template(
            TRIGGER_LINE,
            source_is_permanent=True,
            source_card_types=("Creature",),
            source_name=SYNTH_SOURCE_NAME,
        )
        self.assertIsNotNone(compiled)
        self.assertEqual(TRIGGER_TEMPLATE, compiled[0])

        named = untap_source_protection_choice_template(
            f"Untap {SYNTH_SOURCE_NAME}. It gains protection from the color of your choice until end of turn.",
            source_is_permanent=True,
            source_card_types=("Creature",),
            source_name=SYNTH_SOURCE_NAME,
        )
        self.assertIsNotNone(named)
        self.assertEqual(compiled[1], named[1])

    def test_binding_adapter_requires_exact_noncreature_cast_condition(self):
        binding = fixed_counter_trigger_binding(TRIGGER_LINE, card_name=SYNTH_SOURCE_NAME)
        self.assertIsNotNone(binding)
        self.assertEqual(NONCREATURE_CAST_CONDITION, binding.event_condition)
        adapted = noncreature_cast_untap_protection_choice_result(binding, binding.body, source_name=SYNTH_SOURCE_NAME)
        self.assertIsNotNone(adapted)
        compiled, requires_fragment = adapted
        self.assertEqual(TEMPLATE, compiled[0])
        self.assertFalse(requires_fragment)

        bad_cond = SimpleNamespace(
            event=binding.event,
            active_zone=binding.active_zone,
            variant=binding.variant,
            body=binding.body,
            event_condition={"field": "controller", "op": "eq", "value": "$source.controller"},
        )
        self.assertIsNone(
            noncreature_cast_untap_protection_choice_result(bad_cond, bad_cond.body, source_name=SYNTH_SOURCE_NAME)
        )
        bad_variant = replace(binding, variant="instant_or_sorcery")
        self.assertIsNone(
            noncreature_cast_untap_protection_choice_result(bad_variant, bad_variant.body, source_name=SYNTH_SOURCE_NAME)
        )

    def test_node_builder_gates_on_existing_capabilities_and_fails_closed_when_demoted(self):
        residuals = []
        node = noncreature_cast_untap_protection_choice_node(
            node_id="n1",
            line=TRIGGER_LINE,
            material_line=TRIGGER_LINE,
            span=SourceSpan(start=0, end=len(TRIGGER_LINE), line=1),
            capability_registry=self.registry,
            capability_profile="commander_review",
            residuals=residuals,
            source_is_permanent=True,
            source_card_types=("Creature",),
            source_name=SYNTH_SOURCE_NAME,
        )
        self.assertIsNotNone(node)
        self.assertTrue(node.lowerable)
        self.assertEqual(NONCREATURE_CAST_EVENT, node.event)
        self.assertEqual(NONCREATURE_CAST_CONDITION, node.event_condition)
        self.assertTrue(set(node.capability_dependencies) <= self.known_capabilities)
        self.assertIn(UNTAP_CAPABILITY, node.capability_dependencies)
        self.assertIn(PROTECTION_CHOICE_CAPABILITY, node.capability_dependencies)

        for cap in (PROTECTION_CHOICE_CAPABILITY, UNTAP_CAPABILITY):
            demoted_raw = deepcopy(self.raw_registry)
            next(row for row in demoted_raw["capabilities"] if row["id"] == cap).update(
                status="blocked", blockers=["withdrawn for test"]
            )
            demoted_residuals = []
            blocked_node = noncreature_cast_untap_protection_choice_node(
                node_id="n1",
                line=TRIGGER_LINE,
                material_line=TRIGGER_LINE,
                span=SourceSpan(start=0, end=len(TRIGGER_LINE), line=1),
                capability_registry=CapabilityRegistry(demoted_raw),
                capability_profile="commander_review",
                residuals=demoted_residuals,
                source_is_permanent=True,
                source_card_types=("Creature",),
                source_name=SYNTH_SOURCE_NAME,
            )
            self.assertFalse(blocked_node.exact)
            self.assertTrue(blocked_node.residual_ids)

    def test_negative_nearby_wording_and_source_type_fail_closed(self):
        bad_bodies = (
            "Untap target creature. It gains protection from the color of your choice until end of turn.",
            "You may untap this creature. It gains protection from the color of your choice until end of turn.",
            "Untap this creature. That creature gains protection from the color of your choice until end of turn.",
            "Untap this creature. It gains protection from the color of its controller's choice until end of turn.",
            "Untap this creature. It gains protection from the card type of your choice until end of turn.",
            "Untap this creature. It gains protection from the color of your choice until your next turn.",
            "Untap this creature. It gains protection from the color of your choice.",
            "Untap this creature. It gains protection from the color of your choice until end of turn. Draw a card.",
            "Untap this creature. It gains hexproof until end of turn.",
            "Untap this creature. It gains shroud until end of turn.",
            "Untap this creature. You may have it gain protection from the color of your choice until end of turn.",
        )
        for text in bad_bodies:
            with self.subTest(body=text):
                self.assertIsNone(
                    untap_source_protection_choice_template(
                        text,
                        source_is_permanent=True,
                        source_card_types=("Creature",),
                        source_name=SYNTH_SOURCE_NAME,
                    )
                )

        bad_triggers = (
            TRIGGER_LINE.replace("a noncreature spell", "a creature spell"),
            TRIGGER_LINE.replace("Whenever you cast", "Whenever an opponent casts"),
            TRIGGER_LINE.replace("a noncreature spell", "an instant or sorcery spell"),
            TRIGGER_LINE.replace("a noncreature spell", "a historic spell"),
            TRIGGER_LINE + " Draw a card.",
        )
        for text in bad_triggers:
            with self.subTest(trigger=text):
                self.assertIsNone(
                    noncreature_cast_untap_protection_choice_template(
                        text,
                        source_is_permanent=True,
                        source_card_types=("Creature",),
                        source_name=SYNTH_SOURCE_NAME,
                    )
                )

        self.assertIsNone(
            untap_source_protection_choice_template(
                BODY_LINE, source_is_permanent=False, source_card_types=("Instant",), source_name=SYNTH_SOURCE_NAME
            )
        )
        self.assertIsNone(
            untap_source_protection_choice_template(
                BODY_LINE, source_is_permanent=True, source_card_types=("Artifact",), source_name=SYNTH_SOURCE_NAME
            )
        )

    def test_capability_shape_rejects_tampered_effects_and_missing_authority(self):
        _, effects, _, mechanics = untap_source_protection_choice_template(
            BODY_LINE, source_is_permanent=True, source_card_types=("Creature",), source_name=SYNTH_SOURCE_NAME
        )
        for case in ("untap_op", "untap_card", "untap_extra", "actor", "source", "quality", "colors", "mechanic", "schema", "count"):
            altered = list(deepcopy(effects))
            altered_mechanics = mechanics
            altered_schema = None
            if case == "untap_op":
                altered[0]["op"] = "tap"
            elif case == "untap_card":
                altered[0]["card"] = "$target.0"
            elif case == "untap_extra":
                altered[0]["extra"] = True
            elif case == "actor":
                altered[1]["player"] = "$source.controller"
            elif case == "source":
                altered[1]["then_by_choice"]["W"][0]["card"] = "$target.0"
            elif case == "quality":
                altered[1]["then_by_choice"]["W"][0]["ability_fragments"][0]["value"]["quality"] = "U"
            elif case == "colors":
                altered[1]["options"].pop()
            elif case == "mechanic":
                altered_mechanics = tuple(m for m in mechanics if m != "tap-and-untap")
            elif case == "schema":
                altered_schema = {"count": 1}
            elif case == "count":
                altered.append({"op": "untap", "card": "$source.zone_object"})
            with self.subTest(case=case):
                self.assertEqual(
                    (),
                    untap_source_protection_choice_capabilities(
                        effects=tuple(altered),
                        target_schema=altered_schema,
                        mechanic_ids=altered_mechanics,
                    ),
                )


class UntapProtectionChoiceRuntimeTests(unittest.TestCase):
    register_fixture_cards_on_add = True
    session = controls.SourceKeywordChoiceTests.session
    add = controls.SourceKeywordChoiceTests.add
    prepare = controls.SourceKeywordChoiceTests.prepare
    checkpoint = controls.SourceKeywordChoiceTests.checkpoint
    cast = controls.SourceKeywordChoiceTests.cast
    resolve = controls.SourceKeywordChoiceTests.resolve
    replay = controls.SourceKeywordChoiceTests.replay
    binding = controls.SourceKeywordChoiceTests.binding
    private_replay = controls.SourceKeywordChoiceTests.private_replay
    choose = controls.SourceKeywordChoiceTests.choose
    advance = controls.SourceKeywordChoiceTests.advance

    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        db_path = Path(cls.temporary.name) / "untap-protection-choice.sqlite3"
        cls._hub_stack = _hub_hooks()
        cls._hub_stack.__enter__()
        try:
            source_files = [
                ROOT / "tests/fixtures/bound-effect-program-cards.json",
                ROOT / "tests/fixtures/source-protection-choice-cards.json",
            ]
            synth_path = Path(cls.temporary.name) / "synth-cards.json"
            synth_path.write_text(json.dumps(_fixture_cards_payload()), encoding="utf-8")
            build_fixture_database([*source_files, synth_path], db_path)
            finish_bound_native_database(cls, db_path, deck_name="Untap protection choice fixture")
        except Exception:
            cls._hub_stack.__exit__(None, None, None)
            cls.temporary.cleanup()
            raise

    @classmethod
    def tearDownClass(cls):
        try:
            native_database_teardown().__func__(cls)
        finally:
            cls._hub_stack.__exit__(None, None, None)

    def protection(self, session, source):
        return {
            value.quality
            for value in protection_specs(
                session.engine._effective_ability_fragments(session.state.cards[source.object_id])
            )
        }

    def priority(self, session, seat):
        for _ in range(8):
            if session.state.priority_player == seat:
                return
            result = session.act(session.pending_principals()[0], {"action_id": "pass"})
            self.assertTrue(result.ok, result.summary)
        self.fail("Expected priority did not reach the selected seat")

    def test_compile_and_program_binding_require_untap_and_protection_capabilities(self):
        card = self.db.lookup(SYNTH_SOURCE_NAME, fuzzy=False)
        session = self.session(761201)
        source = self.add(session.engine, SYNTH_SOURCE_NAME)
        ir = compile_oracle_card(card, capability_registry=self.registry, capability_profile="commander_review")
        self.assertIn(ir.status, {"exact", "partial"})
        trigger_node = next(n for face in ir.faces for n in face.nodes if n.kind == "triggered_ability")
        self.assertTrue(trigger_node.lowerable)
        self.assertEqual(NONCREATURE_CAST_EVENT, trigger_node.event)
        self.assertEqual(NONCREATURE_CAST_CONDITION, trigger_node.event_condition)
        self.assertEqual(2, len(trigger_node.effects))
        self.assertEqual({"op": "untap", "card": "$source.zone_object"}, trigger_node.effects[0])
        self.assertEqual("choose_option", trigger_node.effects[1]["op"])
        self.assertEqual([c for c, _ in COLORS], [row["id"] for row in trigger_node.effects[1]["options"]])

        program, = [
            p for p in session.engine.semantics.programs_for_oracle(source.oracle_id)
            if p.event == NONCREATURE_CAST_EVENT
        ]
        for cap in (PROTECTION_CHOICE_CAPABILITY, UNTAP_CAPABILITY, "protection.typed.debt"):
            deps = tuple(v for v in program.capability_dependencies if v != cap)
            missing = replace(
                program,
                capability_dependencies=deps,
                capability_closure=self.registry.closure(deps, profile="commander_review").to_dict(),
            )
            bound = bind_semantic_program_runtime(missing, capability_registry=self.registry, profile="commander_review")
            self.assertFalse(bound["strict"])
            self.assertIn("capability:undeclared_runtime_dependency:" + cap, bound["blockers"])

    def test_noncreature_cast_untaps_requires_explicit_choice_prevents_bolt_and_expires(self):
        session = self.session(761210)
        source = self.add(session.engine, SYNTH_SOURCE_NAME)
        source.tapped = True
        spell = self.add(session.engine, "Test Noncreature Artifact", zone="hand")
        bolt = self.add(session.engine, "Lightning Bolt", seat="B", zone="hand")
        self.add(session.engine, "Mountain", seat="B")
        private = self.add(session.engine, "Generic Bound Growth", seat="C", zone="hand")
        scenario.prepare_checkpoint(self, session, actor="A", active="A", mana={"C": 1})

        self.cast(session, "A", spell)
        pending = self.resolve(session)
        self.assertIsNotNone(pending)
        self.assertEqual("semantic.choice", pending.kind)
        self.assertEqual(["pilot:A"], session.pending_principals())
        # Untap executes before the explicit color choice is requested.
        self.assertFalse(session.state.cards[source.object_id].tapped)
        self.assertEqual(set(), self.protection(session, source))

        # No silent default: wrong actor and invalid color options fail without mutating state.
        before = authoritative_state_hash(session.state)
        for seat, word in (("B", "R"), ("A", "Pink"), ("A", "WU")):
            denied = session.act("pilot:" + seat, {"action_id": "choose", "choice": word})
            self.assertFalse(denied.ok)
            self.assertEqual(before, authoritative_state_hash(session.state))

        session = self.replay(session, load=True)
        self.choose(session, "R")
        self.assertFalse(session.state.cards[source.object_id].tapped)
        self.assertEqual({"R"}, self.protection(session, source))

        # Resolve the noncreature spell itself.
        self.assertIsNone(self.resolve(session))
        self.assertEqual("battlefield", session.state.cards[spell.object_id].zone)

        # Red Lightning Bolt cannot legally target the source once protected from red.
        self.priority(session, "B")
        before_bolt = authoritative_state_hash(session.state)
        blocked_bolt = session.act(
            "pilot:B",
            {"action_id": f"cast:{bolt.ref}", "pay": "auto", "targets": [source.ref]},
        )
        self.assertFalse(blocked_bolt.ok)
        self.assertEqual(before_bolt, authoritative_state_hash(session.state))
        self.assertEqual("battlefield", session.state.cards[source.object_id].zone)
        self.assertEqual(0, session.state.cards[source.object_id].marked_damage)
        self.assertEqual("hand", session.state.cards[bolt.object_id].zone)

        # Protection expires at cleanup on the next turn; untap persists, and Bolt becomes legal again.
        turn = session.state.turn_sequence
        self.advance(
            session,
            lambda current: (
                current.state.turn_sequence > turn
                and current.state.active_player == "B"
                and current.state.priority_player == "B"
                and current.state.phase == "precombat_main"
            ),
        )
        self.assertEqual(set(), self.protection(session, source))
        self.assertFalse(session.state.cards[source.object_id].tapped)
        self.cast(session, "B", bolt, [source.ref])
        self.assertIsNone(self.resolve(session))
        self.assertEqual(3, session.state.cards[source.object_id].marked_damage)
        self.assertEqual("graveyard", session.state.cards[bolt.object_id].zone)
        self.private_replay(session, private)

    def test_bolt_fizzles_and_deals_no_damage_when_protection_chosen_in_response(self):
        session = self.session(761215)
        source = self.add(session.engine, SYNTH_SOURCE_NAME)
        source.tapped = True
        instant = self.add(session.engine, "Reach Through Mists", zone="hand")
        bolt = self.add(session.engine, "Lightning Bolt", seat="B", zone="hand")
        private = self.add(session.engine, "Generic Bound Growth", seat="C", zone="hand")
        session.state.players["B"].mana_pool["R"] = 1
        scenario.prepare_checkpoint(self, session, actor="A", active="A", mana={"U": 1})

        # B casts Lightning Bolt targeting source; A responds with an instant noncreature spell.
        self.priority(session, "B")
        self.cast(session, "B", bolt, [source.ref])
        self.priority(session, "A")
        self.cast(session, "A", instant)
        pending = self.resolve(session)
        self.assertIsNotNone(pending)
        self.assertEqual("semantic.choice", pending.kind)
        self.assertFalse(session.state.cards[source.object_id].tapped)
        session = self.replay(session, load=True)
        self.choose(session, "R")
        self.assertEqual({"R"}, self.protection(session, source))

        # Reach Through Mists resolves, then Lightning Bolt fizzles with 0 damage.
        self.assertIsNone(self.resolve(session))
        self.assertEqual("battlefield", session.state.cards[source.object_id].zone)
        self.assertEqual(0, session.state.cards[source.object_id].marked_damage)
        self.assertEqual("graveyard", session.state.cards[bolt.object_id].zone)
        self.private_replay(session, private)

    def test_chosen_red_protection_rejects_red_blocker_and_allows_green_blocker(self):
        session = self.session(761220)
        source = self.add(session.engine, SYNTH_SOURCE_NAME)
        source.tapped = True
        spell = self.add(session.engine, "Test Noncreature Artifact", zone="hand")
        red_blocker = self.add(session.engine, "Test Red Ground Creature", seat="B")
        green_blocker = self.add(session.engine, "Test Green Flyer", seat="B")
        private = self.add(session.engine, "Generic Bound Growth", seat="C", zone="hand")
        scenario.prepare_checkpoint(self, session, actor="A", active="A", mana={"C": 1})

        self.cast(session, "A", spell)
        self.assertEqual("semantic.choice", self.resolve(session).kind)
        self.choose(session, "R")
        self.assertIsNone(self.resolve(session))
        self.assertFalse(session.state.cards[source.object_id].tapped)
        self.assertEqual({"R"}, self.protection(session, source))

        self.advance(
            session,
            lambda cur: cur.state.pending_decision is not None and cur.state.pending_decision.kind == "combat.attackers",
        )
        attack = session.act("pilot:A", {"action_id": "attack", "attacks": {source.ref: "B"}})
        self.assertTrue(attack.ok, attack.summary)
        self.advance(
            session,
            lambda cur: cur.state.pending_decision is not None and cur.state.pending_decision.kind == "combat.blockers",
        )
        before = authoritative_state_hash(session.state)
        denied = session.act("pilot:B", {"action_id": "block", "blocks": {red_blocker.ref: [source.ref]}})
        self.assertFalse(denied.ok)
        self.assertEqual(before, authoritative_state_hash(session.state))
        accepted = session.act("pilot:B", {"action_id": "block", "blocks": {green_blocker.ref: [source.ref]}})
        self.assertTrue(accepted.ok, accepted.summary)
        self.private_replay(session, private)

    def test_creature_spell_and_opponent_noncreature_spell_do_not_trigger(self):
        # 1. Own creature spell does NOT trigger (source remains tapped, no choice).
        session = self.session(761230)
        source = self.add(session.engine, SYNTH_SOURCE_NAME)
        source.tapped = True
        own_creature = self.add(session.engine, "Grizzly Bears", zone="hand")
        private = self.add(session.engine, "Generic Bound Growth", seat="C", zone="hand")
        scenario.prepare_checkpoint(self, session, actor="A", active="A", mana={"G": 1, "C": 1})
        self.cast(session, "A", own_creature)
        self.assertIsNone(self.resolve(session))
        self.assertTrue(session.state.cards[source.object_id].tapped)
        self.assertEqual(set(), self.protection(session, source))
        self.assertEqual("battlefield", session.state.cards[own_creature.object_id].zone)
        self.private_replay(session, private)

        # 2. Opponent noncreature spell does NOT trigger (source remains tapped, no choice).
        session = self.session(761231)
        source = self.add(session.engine, SYNTH_SOURCE_NAME)
        source.tapped = True
        opp_noncreature = self.add(session.engine, "Test Noncreature Artifact", seat="B", zone="hand")
        self.add(session.engine, "Generic Bound Plains", seat="B")
        private = self.add(session.engine, "Generic Bound Growth", seat="C", zone="hand")
        scenario.prepare_checkpoint(self, session, actor="B", active="B")
        self.cast(session, "B", opp_noncreature)
        self.assertIsNone(self.resolve(session))
        self.assertTrue(session.state.cards[source.object_id].tapped)
        self.assertEqual(set(), self.protection(session, source))
        self.assertEqual("battlefield", session.state.cards[opp_noncreature.object_id].zone)
        self.private_replay(session, private)


if __name__ == "__main__":
    unittest.main()
