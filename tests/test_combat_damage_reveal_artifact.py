"""Tests for combat-damage optional public reveal of artifact to hand and rest to graveyard."""

from __future__ import annotations

from dataclasses import replace
import json
import os
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import scenario_protocol_fixture as scenario
from common import packet_without_decision_capability, resolve_pinned_card_db
from inherited_composition_fixture import InheritedNativeFixture
from native_database_fixture import native_database_teardown
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase
from quorune.compiler.variable_library_selection_templates import (
    combat_damage_creature_land_selection_template,
)
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.variable_library_selection_shapes import (
    combat_damage_creature_land_runtime_dependencies,
    is_closed_variable_library_selection_program,
)
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_choices.variable_library_selection import VariableLibrarySelectionHandler
from quorune.variable_library_selection_model import (
    COMBAT_DAMAGE_CREATURE_LAND_VERSION,
    COMBAT_DAMAGE_REVEAL_ARTIFACT_VERSION,
    VARIABLE_LIBRARY_SELECTION_CAPABILITY,
    VARIABLE_LIBRARY_SELECTION_MECHANIC,
    combat_damage_creature_land_selection_effect,
    combat_damage_reveal_artifact_effect,
    combat_damage_subtype_entry_effect,
    fixed_selection_for_resolved_count,
    validate_variable_library_selection,
    variable_library_selection_payload_dependencies,
)
from test_controller_creature_keyword_absence import register_card

TARGET_ORACLE_ID = "e0a95a8e-5867-481b-9e85-e2d5386362b8"
PROFILE = "commander_review"
EXACT_BODY = (
    "you may reveal that many cards from the top of your library. "
    "Put an artifact card revealed this way into your hand and the rest into your graveyard."
)
EXACT_TEMPLATE_ID = "combat-damage-optional-reveal-artifact-hand-graveyard-v1"
EXPECTED_CAPS = (
    VARIABLE_LIBRARY_SELECTION_CAPABILITY,
    "library.select.fixed_controller",
    "quantity_expression.scalar_effect_amount",
)


def _active_card_db_path() -> Path:
    env = os.environ.get("MTG_CARD_DB")
    if env:
        return Path(env)
    return resolve_pinned_card_db()


def _combat_damage_binding():
    return SimpleNamespace(
        event=SimpleNamespace(value="damage.dealt.self"),
        active_zone="battlefield",
        event_condition={
            "all": [
                {"field": "target_kind", "op": "eq", "value": "player"},
                {"field": "combat", "op": "truthy", "value": True},
                {"field": "source_logical_object_id", "op": "eq", "value": "$source.logical_object_id"},
            ],
        },
    )


class CombatDamageRevealArtifactUnitTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db_path = _active_card_db_path()
        cls.registry = load_default_capability_registry()
        cls.db = CardDatabase(cls.db_path)
        cls.addClassCleanup(cls.db.close)

    def test_template_compiles_exact_wording_and_preserves_existing_variants(self) -> None:
        binding = _combat_damage_binding()
        compiled = combat_damage_creature_land_selection_template(binding, EXACT_BODY)
        self.assertIsNotNone(compiled)
        template_id, effects, target_schema, mechanics = compiled
        self.assertEqual(template_id, EXACT_TEMPLATE_ID)
        self.assertIsNone(target_schema)
        self.assertIn(VARIABLE_LIBRARY_SELECTION_MECHANIC, mechanics)
        self.assertEqual(effects, (combat_damage_reveal_artifact_effect(),))
        self.assertEqual(variable_library_selection_payload_dependencies(effects[0]), EXPECTED_CAPS)
        for cap in EXPECTED_CAPS:
            self.assertIsNotNone(self.registry.capability(cap), f"missing existing cap {cap}")

        # Case and whitespace normalization
        spaced = "  You  may reveal that many cards from the top of your library.\nPut an artifact card revealed this way into your hand and the rest into your graveyard.  "
        self.assertEqual(combat_damage_creature_land_selection_template(binding, spaced), compiled)

        # Existing creature/land variant stays untouched
        cl_body = (
            "reveal that many cards from the top of your library. "
            "you may put a creature card and/or a land card from among them onto the battlefield. "
            "put the rest on the bottom in a random order."
        )
        cl = combat_damage_creature_land_selection_template(binding, cl_body)
        self.assertIsNotNone(cl)
        self.assertEqual(cl[0], "combat-damage-revealed-creature-land-v1")
        self.assertEqual(cl[1], (combat_damage_creature_land_selection_effect(),))
        self.assertEqual(cl[1][0]["schema_version"], COMBAT_DAMAGE_CREATURE_LAND_VERSION)

        # Existing subtype entry variant stays untouched
        sub_body = (
            "reveal that many cards from the top of your library. "
            "put any number of goblin creature cards from among them onto the battlefield "
            "and the rest on the bottom of your library in a random order."
        )
        sub = combat_damage_creature_land_selection_template(binding, sub_body)
        self.assertIsNotNone(sub)
        self.assertEqual(sub[0], "combat-damage-revealed-subtype-creatures-v1")
        self.assertEqual(sub[1], (combat_damage_subtype_entry_effect("goblin"),))

    def test_negative_nearby_wordings_and_wrong_bindings_fail_closed(self) -> None:
        binding = _combat_damage_binding()
        bad_bodies = (
            "",
            "Reveal that many cards from the top of your library. Put an artifact card revealed this way into your hand and the rest into your graveyard.",
            "You may look at that many cards from the top of your library. Put an artifact card revealed this way into your hand and the rest into your graveyard.",
            "You may reveal that many cards from the top of your library. Put up to one artifact card revealed this way into your hand and the rest into your graveyard.",
            "You may reveal that many cards from the top of your library. Put a creature card revealed this way into your hand and the rest into your graveyard.",
            "You may reveal that many cards from the top of your library. Put an artifact card revealed this way onto the battlefield and the rest into your graveyard.",
            "You may reveal that many cards from the top of your library. Put an artifact card revealed this way into your hand and the rest on the bottom of your library in a random order.",
            "You may reveal that many cards from the top of your library. Put two artifact cards revealed this way into your hand and the rest into your graveyard.",
            "You may reveal that many cards from the top of your library. Put an artifact card revealed this way into your hand and the rest into your graveyard, then draw a card.",
            "You may reveal X cards from the top of your library. Put an artifact card revealed this way into your hand and the rest into your graveyard.",
        )
        for bad in bad_bodies:
            with self.subTest(bad=bad):
                self.assertIsNone(combat_damage_creature_land_selection_template(binding, bad))

        # Wrong active zone or wrong event condition fails closed
        bad_zone = SimpleNamespace(
            event=binding.event, active_zone="graveyard", event_condition=binding.event_condition,
        )
        self.assertIsNone(combat_damage_creature_land_selection_template(bad_zone, EXACT_BODY))
        bad_event = SimpleNamespace(
            event=SimpleNamespace(value="permanent.enter"), active_zone="battlefield", event_condition=None,
        )
        self.assertIsNone(combat_damage_creature_land_selection_template(bad_event, EXACT_BODY))

    def test_model_and_program_shape_invariants_fail_closed(self) -> None:
        unresolved = combat_damage_reveal_artifact_effect()
        validate_variable_library_selection(unresolved, resolved=False)
        with self.assertRaises(ValueError):
            fixed_selection_for_resolved_count(unresolved)

        self.assertIsNone(fixed_selection_for_resolved_count(combat_damage_reveal_artifact_effect(0, player="A")))
        fixed = fixed_selection_for_resolved_count(combat_damage_reveal_artifact_effect(4, player="A"))
        self.assertEqual(fixed["op"], "fixed_library_selection")
        self.assertNotIn("schema_version", fixed)
        self.assertEqual(fixed["look_count"], 4)
        self.assertEqual(fixed["player"], "A")
        self.assertTrue(fixed["public_reveal"])
        self.assertTrue(fixed["selected_reveal"])
        self.assertEqual(fixed["selection_policy"], "up_to_matching")
        self.assertEqual((fixed["minimum"], fixed["maximum"]), (1, 1))
        self.assertEqual(fixed["remainder_destination"], "graveyard")
        self.assertEqual(fixed["remainder_order"], "chosen")

        for bad in (
            {**unresolved, "player": "A"},
            {**unresolved, "public_reveal": False},
            {**unresolved, "selected_reveal": False},
            {**unresolved, "minimum": 0},
            {**unresolved, "maximum": 2},
            {**unresolved, "remainder_destination": "library_bottom"},
            {**unresolved, "remainder_order": "random"},
            {**unresolved, "schema_version": True},
            {**unresolved, "extra": 1},
            {**combat_damage_reveal_artifact_effect(-1, player="A")},
            {**combat_damage_reveal_artifact_effect(True, player="A")},
            {**combat_damage_reveal_artifact_effect(2, player="$controller")},
        ):
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    validate_variable_library_selection(bad, resolved=(bad.get("look_count") == 2 and bad.get("player") == "$controller"))

        binding = _combat_damage_binding()
        base_program = SimpleNamespace(
            event=binding.event.value,
            active_zone="battlefield",
            event_condition=binding.event_condition,
            target_schema=None,
            cost_schema=None,
            handlers=(),
            effects=(unresolved,),
            coverage=(VARIABLE_LIBRARY_SELECTION_MECHANIC,),
            capability_dependencies=EXPECTED_CAPS,
        )
        self.assertEqual(combat_damage_creature_land_runtime_dependencies(base_program), EXPECTED_CAPS)
        self.assertTrue(is_closed_variable_library_selection_program(base_program))
        for bad_program in (
            replace_ns(base_program, active_zone="hand"),
            replace_ns(base_program, event_condition=None),
            replace_ns(base_program, target_schema={"count": 1}),
            replace_ns(base_program, effects=(combat_damage_reveal_artifact_effect(2, player="$controller"),)),
            replace_ns(base_program, effects=(combat_damage_reveal_artifact_effect(player="A"),)),
        ):
            with self.subTest(bad_program=bad_program):
                with self.assertRaises(ValueError):
                    combat_damage_creature_land_runtime_dependencies(bad_program)

    def test_handler_offer_decline_accept_zero_and_empty_library(self) -> None:
        handler = VariableLibrarySelectionHandler()

        class FakeQuery:
            def __init__(self, refs):
                self._refs = tuple(refs)

            def library_refs(self, player, *, top_first=True):
                assert top_first
                return self._refs

        def ctx(refs):
            return SimpleNamespace(
                actor="A",
                stack_controller="A",
                stack_ref="stack-1",
                query=FakeQuery(refs),
            )

        # look_count == 0: auto-continue with no reveal and no choice
        zero_prep = handler.prepare(combat_damage_reveal_artifact_effect(0, player="A"), ctx(("c1", "c2")))
        self.assertIsNone(zero_prep.request)
        self.assertEqual(zero_prep.preparation_intents, ())
        self.assertEqual(zero_prep.auto_continue.prepend_effects, ())

        # Empty library: auto-continue with no reveal and no choice
        empty_prep = handler.prepare(combat_damage_reveal_artifact_effect(3, player="A"), ctx(()))
        self.assertIsNone(empty_prep.request)
        self.assertEqual(empty_prep.preparation_intents, ())
        self.assertEqual(empty_prep.auto_continue.prepend_effects, ())

        # Library smaller than N: offers exact available count with NO leaked card refs
        short_prep = handler.prepare(combat_damage_reveal_artifact_effect(4, player="A"), ctx(("secret-1", "secret-2")))
        self.assertIsNotNone(short_prep.request)
        self.assertEqual(short_prep.preparation_intents, ())
        self.assertIn("2", short_prep.request.prompt)
        payload = json.dumps(short_prep.request.payload())
        self.assertNotIn("secret-1", payload)
        self.assertNotIn("secret-2", payload)

        # Decline -> empty completion (no reveal, no mill)
        cont = SimpleNamespace(
            effect=short_prep.continuation_effect,
            semantic_frame=SimpleNamespace(controller="A"),
        )
        declined = handler.complete(cont, {"reveal": "no"}, FakeQuery(("secret-1", "secret-2")))
        self.assertEqual(declined.intents, ())
        self.assertEqual(declined.prepend_effects, ())

        # Accept -> prepends exact fixed_library_selection effect
        accepted = handler.complete(cont, {"reveal": "yes"}, FakeQuery(("secret-1", "secret-2")))
        self.assertEqual(len(accepted.prepend_effects), 1)
        self.assertEqual(dict(accepted.prepend_effects[0])["op"], "fixed_library_selection")
        self.assertEqual(dict(accepted.prepend_effects[0])["look_count"], 4)

        # Malformed responses rejected
        for bad_resp in ({"reveal": "maybe"}, {}, {"reveal": "yes", "cards": ["secret-1"]}):
            with self.subTest(bad_resp=bad_resp):
                with self.assertRaises(SemanticChoiceError):
                    handler.complete(cont, bad_resp, FakeQuery(("secret-1", "secret-2")))

        # Wrong actor rejected
        bad_cont = SimpleNamespace(
            effect=short_prep.continuation_effect,
            semantic_frame=SimpleNamespace(controller="B"),
        )
        with self.assertRaises(SemanticChoiceError):
            handler.complete(bad_cont, {"reveal": "yes"}, FakeQuery(("secret-1", "secret-2")))

    def test_oracle_card_compiles_closed_and_reverts_on_patch(self) -> None:
        try:
            card = self.db.by_oracle_id(TARGET_ORACLE_ID)
        except KeyError:
            self.skipTest(f"Card {TARGET_ORACLE_ID} not present in {self.db_path.name}")
        ir = compile_oracle_card(card, capability_registry=self.registry, capability_profile=PROFILE)
        self.assertEqual(ir.material_residuals, ())
        result, registry = register_card(self.db, self.registry, card.name)
        self.assertTrue(result["strict_capability_ready"], result)
        program, = (
            p for p in registry.programs_for_oracle(card.oracle_id)
            if any(
                e.get("op") == "variable_library_selection"
                and e.get("schema_version") == COMBAT_DAMAGE_REVEAL_ARTIFACT_VERSION
                for e in p.effects
            )
        )
        self.assertEqual(combat_damage_creature_land_runtime_dependencies(program), EXPECTED_CAPS)
        bound = bind_semantic_program_runtime(
            replace(program, event_condition=None), capability_registry=self.registry, profile=PROFILE,
        )
        self.assertFalse(bound["strict"], bound)
        with patch(
            "quorune.compiler.variable_library_selection_templates.combat_damage_creature_land_selection_template",
            return_value=None,
        ):
            reverted = compile_oracle_card(card, capability_registry=self.registry, capability_profile=PROFILE)
        self.assertEqual(len(reverted.material_residuals), 1)
        self.assertIn("reveal that many cards", reverted.material_residuals[0].text)


def replace_ns(ns: SimpleNamespace, **kwargs) -> SimpleNamespace:
    return SimpleNamespace(**{**vars(ns), **kwargs})


class CombatDamageRevealArtifactEngineTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        from quorune.deck import DeckDefinition, DeckEntry

        cls.db_path = _active_card_db_path()
        cls.registry = load_default_capability_registry()
        cls.db = CardDatabase(cls.db_path)
        cls.deck = DeckDefinition(
            "Combat reveal artifact",
            [DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 30)],
            ["Isamaru, Hound of Konda"],
        )

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def _send(self, game, seat, command, *, accepted=True):
        before = authoritative_state_hash(game.state)
        commands = len(game.commands)
        result = game.act("pilot:" + seat, command)
        self.assertEqual(accepted, result.ok, result.summary)
        if not accepted:
            self.assertEqual(before, authoritative_state_hash(game.state))
            self.assertEqual(commands, len(game.commands))

    def _require_target_card_name(self) -> str:
        try:
            return self.db.by_oracle_id(TARGET_ORACLE_ID).name
        except KeyError:
            self.skipTest(f"Card {TARGET_ORACLE_ID} not present in {self.db_path.name}")

    def _scene(self, seed, library_names, *, short=False, artifact_mv=3):
        source_name = self._require_target_card_name()
        game = self.session(seed)
        engine = game.engine
        source = self.add(engine, source_name, ref="reveal-art-src")
        source.acquired_control_turn_count = -1
        self.assert_closed(game, source)
        if artifact_mv == 3:
            self.add(engine, "Commander's Sphere", ref="reveal-art-boost")
        elif artifact_mv == 1:
            self.add(engine, "Sol Ring", ref="reveal-art-boost")
        if short:
            for oid in tuple(game.state.players["A"].zones["library"]):
                engine.move_card(oid, "graveyard", reason="Prepare short library", log=False)
        cards = [
            self.add(engine, name, zone="library", ref=f"reveal-art-row-{i}")
            for i, name in reversed(tuple(enumerate(library_names)))
        ]
        for card in cards:
            card.known_to.clear()
            card.revealed_to.clear()
        scenario.prepare_checkpoint(self, game)
        self.attack(game, [(source, "B")])
        self.until(game, lambda current: self.trigger_count(current, source) == 1)
        expected_damage = 1 + artifact_mv
        self.assertEqual(40 - expected_damage, game.state.players["B"].life)
        self.assertEqual(expected_damage, game.state.stack[-1].context["amount"])
        return game, source, tuple(reversed(cards)), expected_damage

    def _assert_hidden(self, game, refs):
        for principal in ("pilot:A", "pilot:B", "spectator"):
            packet = json.dumps(packet_without_decision_capability(game.packet(principal, full=True)))
            for ref in refs:
                self.assertNotIn(ref, packet)

    def test_decline_reveals_nothing_and_mills_nothing_with_replay(self) -> None:
        names = ("Sol Ring", "Grizzly Bears", "Plains", "Forest", "Mountain")
        game, _, cards, damage = self._scene(80501001, names)
        self.assertEqual(4, damage)
        decision = self.resolve(game)
        self.assertEqual("semantic.choice", decision.kind)
        self.assertEqual(["pilot:A"], list(game.pending_principals()))
        # Before choice: zero library cards leaked to any principal
        self._assert_hidden(game, [c.ref for c in cards])
        game = self.replay(game, load=True)
        # Wrong seat and malformed payload rejected with rollback hash preserved
        self._send(game, "B", {"action_id": "choose", "reveal": "no"}, accepted=False)
        self._send(game, "A", {"action_id": "choose", "reveal": "maybe"}, accepted=False)
        before_decline_lib = tuple(game.state.players["A"].zones["library"])
        before_decline_gy = tuple(game.state.players["A"].zones["graveyard"])
        before_decline_hand = tuple(game.state.players["A"].zones["hand"])
        self._send(game, "A", {"action_id": "choose", "reveal": "no"})
        self.settle(game)
        self.assertEqual(before_decline_lib, tuple(game.state.players["A"].zones["library"]))
        self.assertEqual(before_decline_gy, tuple(game.state.players["A"].zones["graveyard"]))
        self.assertEqual(before_decline_hand, tuple(game.state.players["A"].zones["hand"]))
        for c in cards:
            self.assertEqual([], game.state.cards[c.object_id].known_to)
            self.assertEqual([], game.state.cards[c.object_id].revealed_to)
        self._assert_hidden(game, [c.ref for c in cards])
        self.replay(game, load=True)

    def test_accept_picks_one_artifact_mills_rest_and_preserves_privacy(self) -> None:
        names = ("Sol Ring", "Grizzly Bears", "Arcane Signet", "Forest", "Mountain")
        game, _, cards, damage = self._scene(80501002, names)
        ring, bear, signet, forest, outside = cards
        self.assertEqual(4, damage)
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        self._assert_hidden(game, [c.ref for c in cards])
        self._send(game, "A", {"action_id": "choose", "reveal": "yes"})
        decision = game.state.pending_decision
        self.assertIsNotNone(decision)
        self.assertEqual("semantic.choice", decision.kind)
        # Revealed prefix visible to all seats; 5th card stays hidden from all seats!
        for principal in ("pilot:A", "pilot:B", "spectator"):
            packet = json.dumps(packet_without_decision_capability(game.packet(principal, full=True)))
            for revealed_name in names[:4]:
                self.assertIn(revealed_name, packet)
            self.assertNotIn(outside.ref, packet)
            self.assertNotIn("Mountain", packet)
        for revealed in cards[:4]:
            self.assertEqual(sorted(game.state.players), game.state.cards[revealed.object_id].revealed_to)
        self.assertEqual([], game.state.cards[outside.object_id].known_to)
        self.assertEqual([], game.state.cards[outside.object_id].revealed_to)

        game = self.replay(game, load=True)
        # Invalid selections fail closed with exact rollback hash
        for bad in (
            {"hand": [], "graveyard": [ring.ref, bear.ref, signet.ref, forest.ref]},
            {"hand": [bear.ref], "graveyard": [ring.ref, signet.ref, forest.ref]},
            {"hand": [ring.ref, signet.ref], "graveyard": [bear.ref, forest.ref]},
            {"hand": [outside.ref], "graveyard": [ring.ref, bear.ref, signet.ref]},
        ):
            self._send(game, "A", {"action_id": "choose", "cards": bad}, accepted=False)
        self._send(
            game, "B",
            {"action_id": "choose", "cards": {"hand": [ring.ref], "graveyard": [bear.ref, signet.ref, forest.ref]}},
            accepted=False,
        )
        # Valid choice: 1 artifact -> hand, remaining 3 -> graveyard
        self._send(
            game, "A",
            {"action_id": "choose", "cards": {"hand": [signet.ref], "graveyard": [ring.ref, bear.ref, forest.ref]}},
        )
        self.settle(game)
        self.assertEqual("hand", game.state.cards[signet.object_id].zone)
        for milled in (ring, bear, forest):
            self.assertEqual("graveyard", game.state.cards[milled.object_id].zone)
        self.assertEqual("library", game.state.cards[outside.object_id].zone)
        self.assertEqual(outside.object_id, game.state.players["A"].zones["library"][-1])
        self.assertEqual([], game.state.cards[outside.object_id].known_to)
        self.replay(game, load=True)

    def test_accept_zero_artifacts_mills_all_revealed(self) -> None:
        names = ("Grizzly Bears", "Plains", "Forest", "Swamp", "Mountain")
        game, _, cards, _ = self._scene(80501003, names)
        outside = cards[4]
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        self._send(game, "A", {"action_id": "choose", "reveal": "yes"})
        self.assertEqual("semantic.choice", game.state.pending_decision.kind)
        # Cannot put any non-artifact into hand
        self._send(
            game, "A",
            {"action_id": "choose", "cards": {"hand": [cards[0].ref], "graveyard": [c.ref for c in cards[1:4]]}},
            accepted=False,
        )
        self._send(
            game, "A",
            {"action_id": "choose", "cards": {"hand": [], "graveyard": [c.ref for c in cards[:4]]}},
        )
        self.settle(game)
        for c in cards[:4]:
            self.assertEqual("graveyard", game.state.cards[c.object_id].zone)
        self.assertEqual("library", game.state.cards[outside.object_id].zone)
        self.assertEqual([], game.state.cards[outside.object_id].known_to)
        self.replay(game, load=True)

    def test_accept_library_smaller_than_damage_reveals_all(self) -> None:
        names = ("Sol Ring", "Grizzly Bears")
        game, _, cards, damage = self._scene(80501004, names, short=True)
        self.assertEqual(4, damage)
        ring, bear = cards
        decision = self.resolve(game)
        self.assertEqual("semantic.choice", decision.kind)
        self.assertIn("Reveal the top 2 card(s)", json.dumps(game.packet("pilot:A", full=True)["decision"]))
        self._send(game, "A", {"action_id": "choose", "reveal": "yes"})
        self.assertEqual("semantic.choice", game.state.pending_decision.kind)
        self._send(
            game, "A",
            {"action_id": "choose", "cards": {"hand": [ring.ref], "graveyard": [bear.ref]}},
        )
        self.settle(game)
        self.assertEqual("hand", game.state.cards[ring.object_id].zone)
        self.assertEqual("graveyard", game.state.cards[bear.object_id].zone)
        self.assertEqual([], game.state.players["A"].zones["library"])
        self.replay(game, load=True)


if __name__ == "__main__":
    unittest.main()
