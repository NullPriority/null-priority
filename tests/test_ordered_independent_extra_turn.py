"""Native ordered resolution with independent permanent and player targets."""
from quorune.rules.capabilities import read_capability_registry_document

from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.deck import DeckDefinition, DeckEntry
from quorune.engine import CommanderEngine
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.closed_effect_program_shapes import (
    GROUPED_DESTROY_DRAW_TURN_CAPABILITY,
    grouped_destroy_draw_turn_dependencies,
)
from quorune.rules.evidence import validate_capability_evidence_index
from quorune.rules.evidence_storage import read_evidence_document
from scripts.build_test_database import build_fixture_database
from scripts.update_capability_evidence import build_index, discover_tests


class OrderedIndependentExtraTurnTests(InheritedNativeFixture, unittest.TestCase):
    name = "Rise of the Eldrazi"

    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        database = Path(cls.temporary.name) / "ordered-independent-extra-turn.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/ordered-independent-extra-turn-cards.json"], database)
        cls.db = CardDatabase(database)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("Ordered independent targets", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Plains", 30),
        ], [commander])

    def scene(self, seed, *, target_owner="D", permanent="Grizzly Bears"):
        game = self.session(seed)
        game.state.config.semantic_policy = "trusted_only"
        source = self.add(game.engine, self.name, zone="hand", ref="native-rise-of-the-eldrazi")
        target = self.add(game.engine, permanent, seat=target_owner, ref="actual-destruction-target")
        self.assert_closed(game, source)
        self.assert_closed(game, target)
        return game, source, target

    def start(self, game, *responses):
        self.prepare(game, mana={"C": 12})
        for response, pool in responses:
            self.assert_closed(game, response)
            game.state.players[response.owner].mana_pool.update(pool)
        self.checkpoint(game)

    def receive(self, game, seat, command):
        result = game.act("pilot:" + seat, command)
        self.assertTrue(result.ok, result.summary)

    def reject(self, game, seat, command):
        before = authoritative_state_hash(game.state), len(game.commands)
        result = game.act("pilot:" + seat, command)
        self.assertFalse(result.ok, result.summary)
        self.assertEqual(before, (authoritative_state_hash(game.state), len(game.commands)))

    def cast_rise(self, game, source, target):
        self.priority(game, "A")
        offer = self.action(game, "A", source)
        first, second = offer["target_schema"]["groups"]
        self.assertEqual([target.ref], first["legal_refs"])
        self.assertEqual(set("ABCD"), set(second["legal_refs"]))
        command = {"action_id": offer["id"], "targets": [target.ref, "C"], "pay": "auto"}
        for principal in ("pilot:B", "pilot:C", "pilot:D", "spectator"):
            self.assertNotIn(offer["id"], json.dumps(game.packet(principal, full=True)))
        self.reject(game, "B", command)
        self.reject(game, "A", {**command, "targets": ["C", target.ref]})
        self.reject(game, "A", {**command, "targets": [target.ref]})
        self.receive(game, "A", command)
        self.assertEqual(0, game.state.players["A"].mana_pool.get("C", 0))
        self.assertFalse(game.state.extra_turns)
        return game.state.stack[-1].ref

    def assert_order(self, game, stack_ref, target):
        destroyed, = (
            index for index, event in enumerate(game.state.events)
            if event.code == "permanent.destroyed" and event.details.get("object") == target.ref
        )
        exiled, = (
            index for index, event in enumerate(game.state.events)
            if event.code == "stack.resolve" and event.details.get("stack") == stack_ref
            and event.details.get("destination") == "exile"
        )
        draws = [
            index for index, event in enumerate(game.state.events)
            if event.code == "card.draw" and event.actor == "C" and index < exiled
        ][-4:]
        granted, = [
            index for index, event in enumerate(game.state.events)
            if event.code == "turn.extra.scheduled" and event.actor == "A"
        ]
        self.assertEqual(4, len(draws))
        self.assertLess(destroyed, draws[0], "destruction occurs before the first draw")
        self.assertLess(draws[-1], granted)
        self.assertLess(granted, exiled)

    def advance_turn(self, game):
        prior_turn = game.state.current_turn.turn_id
        for _ in range(80):
            if game.state.current_turn.turn_id != prior_turn:
                return game.state.current_turn
            principal, = game.pending_principals()
            decision = game.state.pending_decision
            if decision.kind == "priority":
                command = {"action_id": "pass"}
            elif decision.kind == "combat.attackers":
                command = {"action_id": "attack", "attackers": {}}
            elif decision.kind == "combat.blockers":
                command = {"action_id": "block", "blockers": {}}
            else:
                self.assertEqual("cleanup.discard", decision.kind)
                context = game.packet(principal, full=True)["decision"]["ctx"]
                command = {"action_id": "discard", "cards": [row["id"] for row in context["hand"][:context["count"]]]}
            self.receive(game, principal.removeprefix("pilot:"), command)
        self.fail("The next turn did not start through normal phase progression")

    def test_actual_spell_is_uncounterable_and_resolves_in_order(self):
        game, source, target = self.scene(60823111)
        counter = self.add(game.engine, "Counterspell", seat="B", zone="hand")
        secret = self.add(game.engine, "Grizzly Bears", seat="D", zone="hand", ref="unrelated-d-secret")
        draw_cards = [
            self.add(game.engine, "Plains", seat="C", zone="library", ref=f"private-rise-draw-{index}")
            for index in range(4)
        ]
        draw_ids = [card.object_id for card in draw_cards]
        library = game.state.players["C"].zones["library"]
        self.assertEqual(draw_ids, library[-4:])
        library[-4:] = reversed(draw_ids)
        self.start(game, (counter, {"U": 2}))
        original_hands = {seat: len(game.state.players[seat].zones["hand"]) for seat in "ABCD"}
        stack_ref = self.cast_rise(game, source, target)
        self.cast_for(game, "B", counter, [stack_ref])
        self.resolve_top(game)
        self.assertEqual("graveyard", game.state.cards[counter.object_id].zone)
        self.assertEqual([stack_ref], [item.ref for item in game.state.stack])
        self.assertTrue(any(event.code == "stack.counter.failed" and event.details.get("stack") == stack_ref
                            for event in game.state.events))
        self.assertEqual("battlefield", game.state.cards[target.object_id].zone)
        self.assertFalse(game.state.extra_turns)
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("graveyard", game.state.cards[target.object_id].zone)
        self.assertEqual("exile", game.state.cards[source.object_id].zone)
        self.assert_order(game, stack_ref, target)
        want_hands = {**original_hands, "A": original_hands["A"] - 1,
                      "B": original_hands["B"] - 1, "C": original_hands["C"] + 4}
        self.assertEqual(want_hands, {seat: len(game.state.players[seat].zones["hand"]) for seat in "ABCD"})
        self.assertEqual(draw_ids, game.state.players["C"].zones["hand"][-4:])
        for principal in ("pilot:A", "pilot:B", "pilot:C", "pilot:D", "spectator"):
            projected = json.dumps(game.packet(principal, full=True))
            for card in draw_cards:
                self.assertEqual(principal == "pilot:C", card.ref in projected)
            self.assertEqual(principal == "pilot:D", secret.ref in projected)
        granted, = game.state.extra_turns
        next_turn = self.advance_turn(game)
        self.assertEqual((granted.turn_id, "A", True), (next_turn.turn_id, next_turn.player, next_turn.extra))
        next_normal = self.advance_turn(game)
        self.assertEqual(("B", False), (next_normal.player, next_normal.extra))
        self.replay(game)

    def test_actual_partial_and_full_target_failures(self):
        for case in ("permanent", "player", "both"):
            with self.subTest(case=case):
                game, source, target = self.scene(60823120 + len(case), target_owner="C" if case == "both" else "D")
                if case == "permanent":
                    blink = self.add(game.engine, "Ephemerate", seat="D", zone="hand")
                    self.start(game, (blink, {"W": 1}))
                else:
                    self.start(game)
                stack_ref = self.cast_rise(game, source, target)
                if case == "permanent":
                    old = game.state.cards[target.object_id].logical_object_id
                    self.cast_for(game, "D", blink, [target.ref])
                    self.resolve_top(game)
                    self.assertNotEqual(old, game.state.cards[target.object_id].logical_object_id)
                else:
                    self.priority(game, "C")
                    self.receive(game, "C", {"action_id": "concede", "choices": {"confirm_concede": True}})
                    self.assertFalse(game.state.players["C"].in_game)
                game = self.replay(game, load=True)
                from_event = len(game.state.events)
                self.assertIsNone(self.resolve(game))
                events = game.state.events[from_event:]
                self.assertEqual(4 if case == "permanent" else 0, sum(
                    event.code == "card.draw" and event.actor == "C" for event in events
                ))
                if case != "both":
                    self.assertEqual("battlefield" if case == "permanent" else "graveyard",
                                     game.state.cards[target.object_id].zone)
                self.assertEqual("graveyard" if case == "both" else "exile", game.state.cards[source.object_id].zone)
                self.assertEqual([] if case == "both" else ["A"], [entry.player for entry in game.state.extra_turns])
                self.assertEqual(case == "both", any(
                    event.code == "stack.counter" and event.details.get("stack") == stack_ref
                    and event.details.get("counter_kind") == "rules" for event in events
                ))
                self.replay(game)

    def test_actual_indestructible_target_preserves_the_later_instructions(self):
        game, source, target = self.scene(60823131, permanent="Darksteel Citadel")
        self.start(game)
        self.cast_rise(game, source, target)
        before = len(game.state.players["C"].zones["hand"])
        self.assertIsNone(self.resolve(game))
        self.assertEqual("battlefield", game.state.cards[target.object_id].zone)
        self.assertEqual(before + 4, len(game.state.players["C"].zones["hand"]))
        self.assertEqual(["A"], [entry.player for entry in game.state.extra_turns])
        self.assertEqual("exile", game.state.cards[source.object_id].zone)
        self.replay(game)

    def test_out_of_order_draw_mutation_is_killed(self):
        run = CommanderEngine._continue_resolution

        def draw_first(host, **arguments):
            effects = arguments["effects"]
            if tuple(effect["op"] for effect in effects) == ("destroy", "draw", "extra_turn"):
                arguments["effects"] = [effects[1], effects[0], effects[2]]
            return run(host, **arguments)

        game, source, target = self.scene(60823142)
        self.start(game)
        stack_ref = self.cast_rise(game, source, target)
        with patch.object(CommanderEngine, "_continue_resolution", new=draw_first):
            self.assertIsNone(self.resolve(game))
        with self.assertRaisesRegex(AssertionError, "destruction occurs before the first draw"):
            self.assert_order(game, stack_ref, target)

    def test_grouped_shape_and_dependency_withdrawal_fail_closed(self):
        source = self.db.lookup(self.name, fuzzy=False)
        profile = "commander_review"
        ir = compile_oracle_card(source, capability_registry=self.registry, capability_profile=profile)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        body, = (node for node in ir.faces[0].nodes
                 if GROUPED_DESTROY_DRAW_TURN_CAPABILITY in node.capability_dependencies)
        self.assertEqual(["destroy", "draw", "extra_turn"], [effect["op"] for effect in body.effects])
        self.assertFalse(grouped_destroy_draw_turn_dependencies(
            [body.effects[1], body.effects[0], body.effects[2]], body.target_schema,
        ))
        self.assertFalse(grouped_destroy_draw_turn_dependencies(
            [{**body.effects[0], "card": "$target_group.clause_1.0"}, *body.effects[1:]], body.target_schema,
        ))
        game, source_card, _ = self.scene(60823151)
        program, = (program for program in game.engine.semantics.programs_for_oracle(source_card.oracle_id)
                    if GROUPED_DESTROY_DRAW_TURN_CAPABILITY in program.capability_dependencies)
        reduced = tuple(capability for capability in program.capability_dependencies
                        if capability != GROUPED_DESTROY_DRAW_TURN_CAPABILITY)
        altered = replace(program, capability_dependencies=reduced,
                          capability_closure=self.registry.closure(reduced, profile=profile).to_dict())
        binding = bind_semantic_program_runtime(altered, capability_registry=self.registry, profile=profile)
        self.assertFalse(binding["strict"])
        self.assertIn("capability:undeclared_runtime_dependency:" + GROUPED_DESTROY_DRAW_TURN_CAPABILITY,
                      binding["blockers"])
        raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        affected, = (entry for entry in raw["capabilities"] if entry["id"] == GROUPED_DESTROY_DRAW_TURN_CAPABILITY)
        affected.update(status="blocked", blockers=["grouped resolution authority withdrawn"])
        registry = CapabilityRegistry(raw)
        declarations = read_evidence_document(ROOT / "platform/capability-evidence-declarations.json")
        index = build_index(registry_value=raw, declaration_source=declarations,
                            discovered_test_ids=set(discover_tests(ROOT).values()))
        registry.mark_evidence_verified(validate_capability_evidence_index(index, registry=registry))
        changed = compile_oracle_card(source, capability_registry=registry, capability_profile=profile)
        self.assertNotEqual("exact", changed.status)
        self.assertTrue(changed.material_residuals)
        intrinsic, = (node for node in changed.faces[0].nodes if node.kind == "static_ability")
        self.assertTrue(intrinsic.exact)
