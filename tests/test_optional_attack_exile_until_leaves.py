"""Neutral tests for optional self-attack exile of defending player's creature until source leaves."""

from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import scenario_protocol_fixture as scenario
from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from native_database_fixture import finish_bound_native_database
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.compiler import attack_event_results
from quorune.compiler.conditional_exile_templates import optional_attack_exile_until_leaves_result
from quorune.compiler.program_generation import generated_programs
from quorune.conditional_exile_model import source_conditional_bindings
from quorune.linked_exile_return_model import (
    CONDITIONAL_EXILE_CAPABILITY,
    LINKED_EXILE_RETURN_CAPABILITY,
)
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules import linked_exile_return_shapes
from quorune.rules.capabilities import load_default_capability_registry
from runtime_assertion_support import assert_rejected_action_preserves_state_hash
from scripts.build_test_database import build_fixture_database
from test_granted_skulk import record


SOURCE_NAME = "Fixture Reef Predator"
SOURCE_TEXT = (
    "Whenever this creature attacks, you may exile target creature defending player "
    "controls until this creature leaves the battlefield."
)
_ORIG_ATTACK_RESULT = attack_event_results.qualified_attack_characteristic_result
_ORIG_PAIR_CAPS = linked_exile_return_shapes._linked_exile_pair_capabilities


def _hooked_attack_result(binding, body, *, effect_template, card_name):
    found = _ORIG_ATTACK_RESULT(binding, body, effect_template=effect_template, card_name=card_name)
    if found is not None:
        return found
    return optional_attack_exile_until_leaves_result(binding, body, card_name=card_name)


def _hooked_pair_caps(effects, target_schema, mechanics):
    caps = _ORIG_PAIR_CAPS(effects, target_schema, mechanics)
    if caps and target_schema is not None and target_schema.get("controller_seat") is not None:
        return tuple(sorted({*caps, "target.revalidate_resolution"}))
    return caps


class _EmptyRulingsDb:
    def rulings(self, _record):
        return []


def _card_record(oracle_text: str = SOURCE_TEXT, *, name: str = SOURCE_NAME, type_line: str = "Creature — Fish"):
    return replace(record(oracle_text, type_line), name=name)


class OptionalAttackExileCompilerTests(unittest.TestCase):
    def setUp(self):
        self.registry = load_default_capability_registry()

    def test_exact_compile_and_strict_binding_reuse_existing_capabilities(self):
        card = _card_record()
        with (
            patch.object(attack_event_results, "qualified_attack_characteristic_result", _hooked_attack_result),
            patch.object(linked_exile_return_shapes, "_linked_exile_pair_capabilities", _hooked_pair_caps),
        ):
            ir = compile_oracle_card(card, capability_registry=self.registry, capability_profile="commander_review")
            self.assertEqual("exact", ir.status, ir.material_residuals)
            (node,) = ir.faces[0].nodes
            self.assertEqual("creature.attacks", node.event)
            self.assertEqual("$context.defending_player", node.target_schema["controller_seat"])
            self.assertNotIn("controller_relation", node.target_schema)
            self.assertEqual(["creature"], node.target_schema["types_any"])
            self.assertEqual(1, node.target_schema["count"])
            (wrapper,) = node.effects
            self.assertEqual(("offer_optional_effect", "$controller"), (wrapper["op"], wrapper["player"]))
            exile, returning = wrapper["effects"]
            self.assertEqual(("exile", "return"), (exile["phase"], returning["phase"]))
            self.assertEqual(exile["binding_id"], returning["binding_id"])
            self.assertEqual("source_departure", exile["spec"]["timing"])
            self.assertEqual("owner", exile["spec"]["controller"])

            (program,) = generated_programs(
                _EmptyRulingsDb(), card, capability_registry=self.registry, capability_profile="commander_review"
            )
            bound = bind_semantic_program_runtime(program, capability_registry=self.registry, profile="commander_review")
            self.assertTrue(bound["strict"], bound["blockers"])
            declared = set(program.capability_dependencies)
            self.assertTrue({
                CONDITIONAL_EXILE_CAPABILITY,
                LINKED_EXILE_RETURN_CAPABILITY,
                "effect.choice.optional_fixed",
                "target.revalidate_resolution",
            } <= declared)

    def test_printed_self_name_reference_is_accepted(self):
        text = (
            f"Whenever this creature attacks, you may exile target creature defending player "
            f"controls until {SOURCE_NAME} leaves the battlefield."
        )
        with (
            patch.object(attack_event_results, "qualified_attack_characteristic_result", _hooked_attack_result),
            patch.object(linked_exile_return_shapes, "_linked_exile_pair_capabilities", _hooked_pair_caps),
        ):
            ir = compile_oracle_card(
                _card_record(text), capability_registry=self.registry, capability_profile="commander_review"
            )
            self.assertEqual("exact", ir.status, ir.material_residuals)

    def test_nearby_negative_wordings_and_wrong_bindings_fail_closed(self):
        negatives = (
            "Whenever this creature attacks, you may exile target permanent defending player controls until this creature leaves the battlefield.",
            "Whenever this creature attacks, you may exile target creature defending player controls until end of turn.",
            "Whenever this creature attacks, you may exile target creature defending player controls until this creature dies.",
            "Whenever this creature attacks, you may exile target creature defending player controls until another permanent leaves the battlefield.",
            "Whenever this creature attacks, you may exile up to one target creature defending player controls until this creature leaves the battlefield.",
            "Whenever this creature attacks, you may exile target creature defending player controls until this creature leaves the battlefield. Draw a card.",
            "Whenever this creature blocks, you may exile target creature defending player controls until this creature leaves the battlefield.",
            "When this creature enters, you may exile target creature defending player controls until this creature leaves the battlefield.",
        )
        with (
            patch.object(attack_event_results, "qualified_attack_characteristic_result", _hooked_attack_result),
            patch.object(linked_exile_return_shapes, "_linked_exile_pair_capabilities", _hooked_pair_caps),
        ):
            for text in negatives:
                with self.subTest(text=text):
                    ir = compile_oracle_card(
                        _card_record(text), capability_registry=self.registry, capability_profile="commander_review"
                    )
                    self.assertNotEqual("exact", ir.status, text)


class OptionalAttackExileRuntimeTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        root = Path(cls.temporary.name)
        custom_fixture = root / "optional-attack-exile-source.json"
        custom_fixture.write_text(json.dumps({
            "schema_version": 1,
            "source": "synthetic unit test fixture",
            "fixture_kind": "synthetic_rules_fixture",
            "cards": [{
                "name": SOURCE_NAME,
                "oracle_id": "fixture:optional-attack-exile-source",
                "mana_cost": "{5}{U}{U}",
                "cmc": 7.0,
                "type_line": "Creature — Fish",
                "oracle_text": SOURCE_TEXT,
                "colors": ["U"],
                "color_identity": ["U"],
                "power": "5",
                "toughness": "5",
                "loyalty": None,
                "defense": None,
                "keywords": [],
                "produced_mana": [],
                "layout": "normal",
                "legalities": {"commander": "legal"},
                "released_at": "2020-01-01",
            }],
            "rulings": [],
        }), encoding="utf-8")
        db_path = root / "optional-attack-exile.sqlite3"
        build_fixture_database([
            ROOT / "tests/fixtures/bound-effect-program-cards.json",
            ROOT / "tests/fixtures/activation-public-state-cards.json",
            custom_fixture,
        ], db_path)
        cls._attack_patch = patch.object(
            attack_event_results, "qualified_attack_characteristic_result", _hooked_attack_result
        )
        cls._caps_patch = patch.object(
            linked_exile_return_shapes, "_linked_exile_pair_capabilities", _hooked_pair_caps
        )
        cls._attack_patch.start()
        cls._caps_patch.start()
        finish_bound_native_database(cls, db_path, deck_name="Optional attack exile")

    @classmethod
    def tearDownClass(cls):
        try:
            super().tearDownClass()
        finally:
            cls._caps_patch.stop()
            cls._attack_patch.stop()

    def _setup_attack(self, seed: int, *, borrowed_from_b: bool = False):
        game = self.session(seed)
        game.state.config.semantic_policy = "trusted_only"
        source = self.add(game.engine, SOURCE_NAME)
        source.acquired_control_turn_count = -1
        self.assert_closed(game, source)
        self.add(game.engine, "Island")
        bounce = self.add(game.engine, "Unsummon", zone="hand")
        if borrowed_from_b:
            target = self.add(game.engine, "Grizzly Bears", seat="B", ref="borrowed-creature")
            game.engine.change_control(target.object_id, "C")
            defender = "C"
            other_creature = self.add(game.engine, "Grizzly Bears", seat="D", ref="non-defender-creature")
        else:
            target = self.add(game.engine, "Grizzly Bears", seat="B", ref="defender-creature")
            defender = "B"
            other_creature = self.add(game.engine, "Grizzly Bears", seat="C", ref="non-defender-creature")
        scenario.prepare_checkpoint(self, game, source)
        self.attack(game, [(source, defender)])
        self.until(game, lambda current: getattr(current.state.pending_decision, "kind", None) == "semantic.target")
        return game, source, target, other_creature, bounce

    def _choose_target(self, game, target, *, forbidden):
        decision = game.packet("pilot:A", full=True)["decision"]
        legal = decision["ctx"]["target_schema"]["legal_refs"]
        self.assertIn(target.ref, legal)
        self.assertNotIn(forbidden.ref, legal)
        before = authoritative_state_hash(game.state)
        assert_rejected_action_preserves_state_hash(
            self, game, "pilot:A", {"action_id": "choose", "targets": [forbidden.ref]}
        )
        self.assertEqual(before, authoritative_state_hash(game.state))
        scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "choose", "targets": [target.ref]})

    def _decide(self, game, *, choice: str, reload: bool = True):
        pending = self.resolve(game)
        self.assertEqual(("semantic.choice", ["A"]), (pending.kind, pending.actors))
        assert_rejected_action_preserves_state_hash(
            self, game, "pilot:D", {"action_id": "choose", "choice": choice}
        )
        if reload:
            game = self.replay(game, load=True)
        scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "choose", "choice": choice})
        return game

    def test_decline_leaves_target_on_battlefield_and_rejects_non_defender_target(self):
        game, source, target, other, _ = self._setup_attack(61031101)
        self._choose_target(game, target, forbidden=other)
        game = self._decide(game, choice="decline", reload=True)
        self.assertEqual("battlefield", game.state.cards[target.object_id].zone)
        self.assertFalse(source_conditional_bindings(game.state.cards[source.object_id]))
        self.replay(game, load=True)

    def test_accept_exiles_and_departure_returns_borrowed_creature_under_owners_control(self):
        game, source, target, other, bounce = self._setup_attack(61031102, borrowed_from_b=True)
        self.assertEqual(("B", "C"), (target.owner, target.controller))
        self._choose_target(game, target, forbidden=other)
        game = self._decide(game, choice="apply", reload=True)
        exiled = game.state.cards[target.object_id]
        self.assertEqual("exile", exiled.zone)
        exile_incarnation = exiled.logical_object_id
        self.assertEqual(1, len(source_conditional_bindings(game.state.cards[source.object_id])))
        game = self.replay(game, load=True)
        self.cast(game, "A", bounce, [source.ref])
        self.resolve_top(game)
        self.assertEqual("hand", game.state.cards[source.object_id].zone)
        returned = game.state.cards[target.object_id]
        self.assertEqual(("battlefield", "B"), (returned.zone, returned.controller))
        self.assertNotEqual(exile_incarnation, returned.logical_object_id)
        self.assertFalse(game.state.stack)
        self.replay(game, load=True)

    def test_source_leaving_before_resolution_never_exiles_target(self):
        game, source, target, other, bounce = self._setup_attack(61031103)
        initial_changes = target.zone_change_counter
        self._choose_target(game, target, forbidden=other)
        self.cast(game, "A", bounce, [source.ref])
        self.resolve_top(game)
        self.assertEqual("hand", game.state.cards[source.object_id].zone)
        pending = self.resolve(game)
        if pending is not None:
            game = self._decide(game, choice="apply", reload=True)
        stayed = game.state.cards[target.object_id]
        self.assertEqual("battlefield", stayed.zone)
        self.assertEqual(initial_changes, stayed.zone_change_counter)
        self.assertFalse(source_conditional_bindings(game.state.cards[source.object_id]))
        self.replay(game, load=True)


if __name__ == "__main__":
    unittest.main()
