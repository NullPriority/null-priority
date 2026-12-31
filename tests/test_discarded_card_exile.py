from __future__ import annotations
import scenario_protocol_fixture as scenario
from quorune.rules.capabilities import read_capability_registry_document

import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase, CardRecord
from quorune.deck import DeckDefinition, DeckEntry
from quorune.effect_runtime.linked_zone_movement import apply_move_if_in_zone
from quorune.errors import GameRuleError
from quorune.model import GameConfig
from quorune.oracle_ir import compile_oracle_card
from quorune.record import checkpoint_envelope
from quorune.rules.capabilities import CapabilityRegistry, DEFAULT_CAPABILITY_REGISTRY, load_default_capability_registry
from quorune.rules.discarded_card_exile import (
    DISCARD_EVENT, DISCARD_EXILE_CAPABILITY, DISCARD_EXILE_DEPENDENCIES, MADNESS_ARRIVAL,
    controller_discard_condition, discarded_card_exile_effect, discarded_card_exile_movement,
)
from quorune.session import CommanderSession
from scripts.build_test_database import build_fixture_database
from native_database_fixture import native_database_teardown
from runtime_assertion_support import assert_fixture_replay_matches_state_hash, assert_rejected_action_preserves_state_hash


SOURCE_NAME = "Generic Discard Exile Fixture"
SOURCE_ID = "3ff5b21a-01d2-4fd2-9c68-3f5ae3899072"
CLAUSE = "Whenever you discard a card, exile that card from your graveyard."
PROFILE = "commander_review"
PAIRING_FIXTURE = ROOT / "tests/fixtures/commander-pairing-cards.json"
MADNESS_FIXTURE = ROOT / "tests/fixtures/madness-cards.json"
REPLACEMENT_FIXTURE = ROOT / "tests/fixtures/committed-milled-creature-tokens-cards.json"
PLAY_FIXTURE = ROOT / "tests/fixtures/discarded-card-play-cards.json"
MADNESS_CARD = "Generic Madness Life Fixture"
OUTLET = "Generic Discard Outlet Fixture"


def source_record(text=CLAUSE):
    return CardRecord(
        oracle_id=SOURCE_ID, name=SOURCE_NAME, mana_cost="{1}{B}", mana_value=2,
        type_line="Enchantment", oracle_text=text, power=None, toughness=None,
        loyalty=None, defense=None, colors=("B",), color_identity=("B",), keywords=(),
        produced_mana=(), layout="normal", released_at="2026-01-01",
        legalities={"commander": "legal"}, faces=(), raw={},
    )


class DiscardedCardExileCompilerTests(unittest.TestCase):
    def test_arbiter_cannot_supply_reserved_discard_play_instruction(self):
        from quorune.errors import GameRuleError
        from quorune.rules.discarded_card_exile import discarded_card_play_effect
        from quorune.stack_resolution import arbiter_resolution_effects

        optional = discarded_card_play_effect()
        movement, = optional["effects"]
        for effect in (movement, optional):
            with self.subTest(op=effect["op"]):
                with self.assertRaisesRegex(GameRuleError, "requires a bound card program"):
                    arbiter_resolution_effects([effect])
        ordinary = {"op": "move_if_in_zone", "card": "P0001", "from": "graveyard", "destination": "exile"}
        self.assertEqual([ordinary], arbiter_resolution_effects([ordinary]))


    @classmethod
    def setUpClass(cls):
        cls.registry = load_default_capability_registry()

    def compile(self, text=CLAUSE, *, registry=None):
        return compile_oracle_card(
            source_record(text), capability_registry=registry or self.registry, capability_profile=PROFILE,
        )

    def test_compiles_one_exact_mandatory_nontargeted_discard_occurrence(self):
        ir = self.compile()
        self.assertEqual("exact", ir.status, ir.material_residuals)
        node, = ir.faces[0].nodes
        self.assertEqual(CLAUSE, CLAUSE[node.span.start:node.span.end])
        self.assertEqual(("battlefield", DISCARD_EVENT), (node.active_zone, node.event))
        self.assertEqual(controller_discard_condition(), node.event_condition)
        self.assertEqual((discarded_card_exile_effect(),), node.effects)
        self.assertIsNone(node.target_schema)
        self.assertLessEqual(set(DISCARD_EXILE_DEPENDENCIES), set(node.capability_dependencies))

    def test_compiler_variants_and_dependency_withdrawal_fail_closed(self):
        self.assertEqual("exact", self.compile().status)
        for text in (
            CLAUSE.replace("you discard", "an opponent discards"),
            CLAUSE.replace("exile that card", "you may exile that card"),
            CLAUSE.replace("that card", "target card"),
            CLAUSE.replace("your graveyard", "any graveyard"),
        ):
            with self.subTest(text=text):
                ir = self.compile(text)
                self.assertFalse(any(
                    DISCARD_EXILE_CAPABILITY in node.capability_dependencies
                    for node in ir.faces[0].nodes if node.exact
                ))
        from copy import deepcopy
        from quorune.rules.capabilities import read_capability_registry_document
        base = read_capability_registry_document(DEFAULT_CAPABILITY_REGISTRY)
        for capability in DISCARD_EXILE_DEPENDENCIES:
            with self.subTest(capability=capability):
                registry_data = deepcopy(base)
                row = next(row for row in registry_data["capabilities"] if row["id"] == capability)
                row["status"] = "blocked"
                row["blockers"] = ["focused discard-exile dependency withdrawal"]
                registry = CapabilityRegistry(registry_data)
                registry.mark_evidence_verified("1" * 64)
                ir = self.compile(registry=registry)
                self.assertNotEqual("exact", ir.status)
                self.assertTrue(any(capability in blocker for residual in ir.material_residuals
                                    for blocker in residual.blockers), ir.material_residuals)

    def test_linked_exile_sibling_blocks_the_unlinked_discard_result(self):
        linked = CLAUSE + "\nReturn each card exiled with this enchantment to its owner’s hand."
        ir = self.compile(linked)
        self.assertNotEqual("exact", ir.status)
        self.assertTrue(any("linked discarded-card exile" in residual.blockers for residual in ir.material_residuals))
        self.assertFalse(any(node.lowerable and node.effects for node in ir.faces[0].nodes if node.text == CLAUSE))

    def test_resolved_descriptor_rejects_changed_graveyard_or_forged_successors(self):
        effect = {
            **discarded_card_exile_effect(), "card": "test-card", "discard_destination": "exile",
            "discard_zone_change_counter": 2, "discard_owner": "A", MADNESS_ARRIVAL: None,
        }
        self.assertIsNone(discarded_card_exile_movement(effect, actor="A"))
        self.assertIsNone(discarded_card_exile_movement({**effect, MADNESS_ARRIVAL: 3}, actor="B"))
        for mutated in (
            {**effect, "from": "hand"},
            {**effect, MADNESS_ARRIVAL: True},
            {**effect, MADNESS_ARRIVAL: 4},
            {**effect, "discard_destination": "library", MADNESS_ARRIVAL: 3},
        ):
            with self.subTest(mutated=mutated), self.assertRaises(ValueError):
                discarded_card_exile_movement(mutated, actor="A")


    def test_containment_requires_the_complete_optional_discard_play_shape(self):
        from quorune.rules.discarded_card_exile import (
            DISCARD_EXILE_MECHANIC, DISCARD_PLAY_CAPABILITY, DISCARD_PLAY_VERSION,
            discarded_card_exile_node_capabilities, discarded_card_play_effect,
        )

        text = ("Whenever you discard a card, you may exile that card from your graveyard. "
                "If you do, you may play that card this turn.")
        ir = self.compile(text)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        node, = ir.faces[0].nodes
        self.assertEqual((discarded_card_play_effect(),), node.effects)
        self.assertIn(DISCARD_PLAY_CAPABILITY, node.capability_dependencies)
        wrapper = discarded_card_play_effect()
        child, = wrapper["effects"]
        for effects in ((child,), ({**wrapper, "player": "$context.owner"},),
                        ({**wrapper, "effects": [{**child, DISCARD_PLAY_VERSION: True}]},)):
            with self.subTest(effects=effects):
                self.assertEqual((), discarded_card_exile_node_capabilities(
                    effects=effects, target_schema=None, mechanics=(DISCARD_EXILE_MECHANIC,), cost_schema=None,
                ))
        data = read_capability_registry_document(DEFAULT_CAPABILITY_REGISTRY)
        row = next(row for row in data["capabilities"] if row["id"] == DISCARD_PLAY_CAPABILITY)
        row.update(status="blocked", blockers=["withdrawn scoped discard play"])
        registry = CapabilityRegistry(data)
        registry.mark_evidence_verified("1" * 64)
        self.assertNotEqual("exact", self.compile(text, registry=registry).status)


class DiscardedCardExileNativeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name)
        source = path / "discard-source.json"
        card = source_record()
        source.write_text(json.dumps({"schema_version": 1, "cards": [
            {**card.compact(), "cmc": card.mana_value}
        ]}), encoding="utf-8")
        database = path / "discard.sqlite3"
        build_fixture_database((PAIRING_FIXTURE, MADNESS_FIXTURE, REPLACEMENT_FIXTURE, PLAY_FIXTURE, source), database)
        cls.db = CardDatabase(database)
        cls.deck = DeckDefinition(
            name="Discard occurrence and Madness",
            entries=[
                DeckEntry("Thrasios, Triton Hero", board="commander"),
                DeckEntry(SOURCE_NAME),
                DeckEntry("Containment Construct"),
                DeckEntry("Forest"),
                DeckEntry("Island"),
                DeckEntry("Cremate"),
                DeckEntry(OUTLET, quantity=2),
                DeckEntry(MADNESS_CARD, quantity=5),
                DeckEntry("Rest in Peace"),
                DeckEntry("Generic Discard Cost Spell Fixture", quantity=5),
            ],
            commanders=["Thrasios, Triton Hero"],
        )

    tearDownClass = native_database_teardown()

    def session(self, seed):
        game = CommanderSession.create(
            self.db, {seat: self.deck for seat in "ABCD"},
            first_player="A", seed=seed, config=GameConfig(seed=seed, auto_pass_empty_priority=False),
        )
        while game.state.pending_decision is not None and game.state.pending_decision.kind == "mulligan.declare":
            for principal in tuple(game.pending_principals()):
                result = scenario.accepted_action(self, game.act, principal, {"action_id": "keep"})
        engine = game.engine
        engine.permissions.invalidate_current()
        game.state.pending_decision = None
        game.state.priority_player = None
        game.state.priority_passes = []
        game.state.active_player = "A"
        game.state.started = True
        game.state.phase, game.state.step = "precombat_main", "main"
        source = self.card(game, SOURCE_NAME)
        engine.move_card(source.object_id, "battlefield", log=False)
        return game, source

    def card(self, game, name, seat="A", *, zone=None):
        card = next(card for card in game.state.cards.values() if card.owner == seat and card.printed_name == name)
        if zone is not None and card.zone != zone:
            game.engine.move_card(card.object_id, zone, log=False)
        return card

    def discard(self, game, card):
        game.engine.apply_effect({"op": "discard", "card": card.ref}, actor=card.owner)

    def start_priority(self, game):
        game.engine._grant_priority("A")
        game.engine.pump()

    def pass_until(self, game, predicate, *, limit=32):
        for _ in range(limit):
            if predicate():
                return
            principals = game.pending_principals()
            self.assertTrue(principals)
            result = scenario.accepted_action(self, game.act, principals[0], {"action_id": "pass"})
        self.fail("Native discard witness did not reach its expected resolution")

    def activate_discard(self, game, paid):
        outlet = self.card(game, OUTLET, zone="battlefield")
        game.state.players["A"].mana_pool["C"] = 1
        self.start_priority(game)
        game.initial_checkpoint = checkpoint_envelope(game.state)
        game.commands.clear()
        game.decisions.clear()
        actions = game.engine._priority_action_hints("A")["actions"]
        action, = [row for row in actions if row.get("source") == outlet.ref]
        result = game.act("pilot:A", {"action_id": action["id"], "cost_cards": [paid.ref]})
        self.assertTrue(result.ok, result.summary)

    def assert_replay(self, game):
        replay = assert_fixture_replay_matches_state_hash(self, game, "discard-exile")

    def test_occurring_discard_exiles_only_its_card_without_targeting_and_replays(self):
        game, source = self.session(400_700_01)
        card = self.card(game, "Generic Discard Cost Spell Fixture", zone="hand")
        bystander = self.card(game, MADNESS_CARD, zone="graveyard")
        private = self.card(game, "Rest in Peace", seat="C", zone="hand")
        self.activate_discard(game, card)
        self.assertEqual("graveyard", card.zone)
        trigger = game.state.stack[-1]
        self.assertEqual((source.object_id, DISCARD_EVENT, []),
                         (trigger.source_object_id, trigger.context["event"], trigger.targets))
        self.assertNotIn(private.ref, json.dumps(game.packet("pilot:B", full=True)))
        self.pass_until(game, lambda: not game.state.stack)
        self.assertEqual("exile", card.zone)
        self.assertEqual("graveyard", bystander.zone)
        self.assert_replay(game)

    def test_other_seats_ordinary_moves_and_failed_discards_create_no_occurrence(self):
        game, _source = self.session(400_700_02)
        ordinary = self.card(game, "Generic Discard Cost Spell Fixture", zone="hand")
        game.engine.move_card(ordinary.object_id, "graveyard", semantic_events=True)
        with self.assertRaises(GameRuleError):
            self.discard(game, ordinary)
        opposing = self.card(game, "Generic Discard Cost Spell Fixture", seat="B", zone="hand")
        self.discard(game, opposing)
        self.assertFalse(game.state.pending_trigger_batches)
        self.assertFalse(game.state.stack)
        self.assertEqual(("graveyard", "graveyard"), (ordinary.zone, opposing.zone))
        forged = {
            **discarded_card_exile_effect(), "card": opposing.ref, "discard_destination": "graveyard",
            "discard_zone_change_counter": opposing.zone_change_counter, "discard_owner": "A", MADNESS_ARRIVAL: None,
        }
        apply_move_if_in_zone(game.engine, forged, actor="A", operation="move_if_in_zone", reason="Ownership witness")
        self.assertEqual("graveyard", opposing.zone)

    def test_two_discards_keep_separate_objects_when_trigger_source_leaves(self):
        game, source = self.session(400_700_03)
        hand = [card for card in game.state.cards.values()
                if card.owner == "A" and card.printed_name == "Generic Discard Cost Spell Fixture"][:2]
        for card in hand:
            game.engine.move_card(card.object_id, "hand", log=False)
            self.discard(game, card)
        game.engine.move_card(source.object_id, "graveyard", semantic_events=True)
        self.start_priority(game)
        decision = game.state.pending_decision
        self.assertEqual("trigger.order", decision.kind)
        items = game.state.pending_trigger_batches[0].items
        self.assertEqual({card.ref for card in hand}, {item.event_facts["card"] for item in items})
        result = game.act("pilot:A", {"action_id": "order", "triggers": [item.ref for item in items]})
        self.assertTrue(result.ok, result.summary)
        self.pass_until(game, lambda: not game.state.stack)
        self.assertEqual(["exile", "exile"], [card.zone for card in hand])
        self.assertEqual("graveyard", source.zone)

    def stale_destination(self, seed):
        game, _source = self.session(seed)
        card = self.card(game, "Generic Discard Cost Spell Fixture", zone="hand")
        self.discard(game, card)
        self.assertEqual("graveyard", card.zone)
        game.engine.move_card(card.object_id, "hand", semantic_events=True)
        game.engine.move_card(card.object_id, "graveyard", semantic_events=True)
        self.start_priority(game)
        self.pass_until(game, lambda: not game.state.stack)
        return card.zone

    def test_incarnation_check_and_runtime_omission_mutant(self):
        self.assertEqual("graveyard", self.stale_destination(400_700_04))

        def omit_incarnation(effect, *, actor):
            movement = discarded_card_exile_movement(effect, actor=actor)
            return {key: value for key, value in movement.items() if key != "expected_zone_change_counter"}

        with patch("quorune.rules.discarded_card_exile.discarded_card_exile_movement", side_effect=omit_incarnation):
            self.assertEqual("exile", self.stale_destination(400_700_05))

    def test_replacement_redirects_the_discard_but_does_not_create_a_graveyard_link(self):
        game, _source = self.session(400_700_06)
        card = self.card(game, "Generic Discard Cost Spell Fixture", zone="hand")
        replacement = self.card(game, "Rest in Peace", seat="B", zone="battlefield")
        self.discard(game, card)
        self.assertEqual("exile", card.zone)
        locked = card.zone_change_counter
        game.engine.move_card(replacement.object_id, "hand", semantic_events=True)
        game.engine.move_card(card.object_id, "graveyard", semantic_events=True)
        self.assertEqual(("graveyard", locked + 1), (card.zone, card.zone_change_counter))
        self.start_priority(game)
        self.assertEqual(DISCARD_EVENT, game.state.stack[-1].context["event"])
        self.pass_until(game, lambda: not game.state.stack)
        self.assertEqual(("graveyard", locked + 1), (card.zone, card.zone_change_counter))

    def test_madness_order_controls_exact_graveyard_successor_with_principal_rollback_and_replay(self):
        for madness_first, expected in ((True, "exile"), (False, "graveyard")):
            with self.subTest(madness_first=madness_first):
                game, source = self.session(400_700_07 + int(madness_first))
                card = self.card(game, MADNESS_CARD, zone="hand")
                self.activate_discard(game, card)
                self.assertEqual("exile", card.zone)
                self.assertEqual("trigger.order", game.state.pending_decision.kind)
                items = game.state.pending_trigger_batches[0].items
                discard, = [item.ref for item in items if item.event_facts.get(MADNESS_ARRIVAL, False) is None]
                madness, = [item.ref for item in items if item.ref != discard]
                refs = [discard, madness] if madness_first else [madness, discard]
                command = {"action_id": "order", "triggers": refs}
                assert_rejected_action_preserves_state_hash(self, game, "pilot:B", command)
                result = scenario.accepted_action(self, game.act, "pilot:A", command)
                self.pass_until(game, lambda: game.state.pending_decision.kind == "semantic.choice")
                decision = {"action_id": "choose", "choice": "decline"}
                assert_rejected_action_preserves_state_hash(self, game, "pilot:C", decision)
                result = scenario.accepted_action(self, game.act, "pilot:A", decision)
                self.assertEqual("graveyard", card.zone)
                if madness_first:
                    old_trigger, = [item for item in game.state.stack if item.source_object_id == source.object_id]
                    self.assertEqual(card.zone_change_counter, old_trigger.context[MADNESS_ARRIVAL])
                self.pass_until(game, lambda: not game.state.stack)
                self.assertEqual(expected, card.zone)
                self.assert_replay(game)

    def test_madness_cast_cannot_supply_a_discard_successor(self):
        game, source = self.session(400_700_09)
        card = self.card(game, MADNESS_CARD, zone="hand")
        game.state.players["A"].mana_pool["B"] = 1
        self.activate_discard(game, card)
        items = game.state.pending_trigger_batches[0].items
        discard, = [item.ref for item in items if item.event_facts.get(MADNESS_ARRIVAL, False) is None]
        madness, = [item.ref for item in items if item.ref != discard]
        ordered = game.act("pilot:A", {"action_id": "order", "triggers": [discard, madness]})
        self.assertTrue(ordered.ok, ordered.summary)
        self.pass_until(game, lambda: game.state.pending_decision.kind == "semantic.choice")
        cast = scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "choose", "choice": "cast"})
        old_trigger, = [item for item in game.state.stack if item.source_object_id == source.object_id]
        self.assertIsNone(old_trigger.context[MADNESS_ARRIVAL])
        self.pass_until(game, lambda: not game.state.stack)
        self.assertEqual("graveyard", card.zone)

    def construct_game(self, seed):
        game, old = self.session(seed)
        game.engine.move_card(old.object_id, "graveyard", log=False)
        source = self.card(game, "Containment Construct", zone="battlefield")
        outlet = self.card(game, OUTLET, zone="battlefield")
        return game, source, outlet

    def construct_checkpoint(self, game):
        self.start_priority(game)
        game.initial_checkpoint = checkpoint_envelope(game.state)
        game.commands.clear()
        game.decisions.clear()

    def pay_construct_discard(self, game, outlet, card):
        actions = game.engine._priority_action_hints("A")["actions"]
        action, = [row for row in actions if row.get("source") == outlet.ref]
        result = game.act("pilot:A", {"action_id": action["id"], "cost_cards": [card.ref]})
        self.assertTrue(result.ok, result.summary)

    def construct_choice(self, game):
        return game.state.pending_decision is not None and game.state.pending_decision.kind == "semantic.choice"

    def apply_construct_choice(self, game):
        self.pass_until(game, lambda: self.construct_choice(game))
        result = scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "choose", "choice": "apply"})

    def test_actual_construct_plays_one_land_at_ordinary_timing_and_expires_after_replay(self):
        game, _source, outlet = self.construct_game(40070100)
        first = self.card(game, "Forest", zone="hand")
        second = self.card(game, "Island", zone="hand")
        other = next(card for card in game.state.cards.values()
                     if card.owner == "A" and card.printed_name == OUTLET and card.object_id != outlet.object_id)
        game.engine.move_card(other.object_id, "battlefield", log=False)
        game.state.players["A"].mana_pool["C"] = 2
        self.construct_checkpoint(game)
        self.pay_construct_discard(game, outlet, first)
        self.pass_until(game, lambda: self.construct_choice(game))
        assert_rejected_action_preserves_state_hash(self, game, "pilot:B", {"action_id": "choose", "choice": "apply"})
        self.assert_replay(game)
        self.apply_construct_choice(game)
        first = game.state.cards[first.object_id]
        self.assertEqual("exile", first.zone)
        self.assertTrue(first.annotations["temporary_play_permission"]["allow_land"])
        self.assertFalse(first.annotations["temporary_play_permission"]["without_mana_cost"])
        self.assertTrue(game.state.stack)
        first_play = f"play-land:{first.ref}"
        self.assertNotIn(first_play, {r["id"] for r in game.engine._priority_action_hints("A")["actions"]})
        self.pass_until(game, lambda: not game.state.stack and game.pending_principals() == ["pilot:A"])
        self.assertIn(first_play, {r["id"] for r in game.engine._priority_action_hints("A")["actions"]})
        played = scenario.accepted_action(self, game.act, "pilot:A", {"action_id": first_play})
        self.assertEqual("battlefield", game.state.cards[first.object_id].zone)
        self.assertEqual(0, game.state.players["A"].land_plays_remaining)
        self.pay_construct_discard(game, other, second)
        self.apply_construct_choice(game)
        self.pass_until(game, lambda: not game.state.stack and game.pending_principals() == ["pilot:A"])
        second = game.state.cards[second.object_id]
        self.assertIn("temporary_play_permission", second.annotations)
        assert_rejected_action_preserves_state_hash(self, game, "pilot:A", {"action_id": f"play-land:{second.ref}"})

        turn = game.state.turn_sequence
        for _ in range(100):
            if game.state.turn_sequence != turn:
                break
            decision = game.state.pending_decision
            principal, = game.pending_principals()
            if decision.kind == "cleanup.discard":
                legal = decision.payload_by_actor[principal.removeprefix("pilot:")]
                command = {"action_id":"discard", "cards":[row["id"] for row in legal["hand"][:legal["count"]]]}
            elif decision.kind == "trigger.order":
                items = game.state.pending_trigger_batches[0].items
                command = {"action_id":"order", "triggers":[item.ref for item in items]}
            else:
                command = {
                    "priority":{"action_id":"pass"},
                    "combat.attackers":{"action_id":"attack","attackers":{}},
                    "combat.blockers":{"action_id":"block","blocks":{}},
                    "semantic.choice":{"action_id":"choose","choice":"decline"},
                }[decision.kind]
            result = scenario.accepted_action(self, game.act, principal, command)
        self.assertGreater(game.state.turn_sequence, turn)
        self.assertNotIn("temporary_play_permission", game.state.cards[second.object_id].annotations)
        self.assert_replay(game)

    def test_actual_construct_replay_skips_redirected_and_moved_away_discards(self):
        for redirected in (True, False):
            with self.subTest(redirected=redirected):
                game, source, outlet = self.construct_game(40070110 + int(redirected))
                card = self.card(game, "Forest", zone="hand")
                if redirected:
                    self.card(game, "Rest in Peace", seat="B", zone="battlefield")
                    response = None
                else:
                    response = self.card(game, "Cremate", seat="B", zone="hand")
                    game.state.players["B"].mana_pool["B"] = 1
                game.state.players["A"].mana_pool["C"] = 1
                self.construct_checkpoint(game)
                self.pay_construct_discard(game, outlet, card)
                trigger, = [item for item in game.state.stack if item.source_object_id == source.object_id]
                self.assertEqual(DISCARD_EVENT, trigger.context["event"])
                self.assertEqual("exile" if redirected else "graveyard", trigger.context["to"])
                if response is not None:
                    self.pass_until(game, lambda: game.pending_principals() == ["pilot:B"])
                    actions = game.packet("pilot:B", full=True)["decision"]["ctx"]["legal"]["actions"]
                    action, = [row for row in actions if row.get("card") == response.ref]
                    cast = game.act("pilot:B", {"action_id": action["id"], "targets": [card.ref], "pay": "auto"})
                    self.assertTrue(cast.ok, cast.summary)
                    self.pass_until(game, lambda: game.state.cards[response.object_id].zone != "stack")
                    self.assertGreater(game.state.cards[card.object_id].zone_change_counter,
                                       trigger.context["card_zone_change_counter"])
                self.pass_until(game, lambda: not game.state.stack)
                current = game.state.cards[card.object_id]
                self.assertEqual("exile", current.zone)
                self.assertNotIn("temporary_play_permission", current.annotations)
                self.assert_replay(game)

    def test_actual_construct_replays_both_madness_orders_and_uses_the_declined_successor(self):
        for madness_first in (True, False):
            with self.subTest(madness_first=madness_first):
                game, source, outlet = self.construct_game(40070120 + int(madness_first))
                card = self.card(game, MADNESS_CARD, zone="hand")
                game.state.players["A"].mana_pool["C"] = 1
                self.construct_checkpoint(game)
                self.pay_construct_discard(game, outlet, card)
                self.assertEqual("exile", game.state.cards[card.object_id].zone)
                self.assertEqual("trigger.order", game.state.pending_decision.kind)
                items = game.state.pending_trigger_batches[0].items
                construct, = [item.ref for item in items if item.event_facts.get(MADNESS_ARRIVAL, False) is None]
                madness, = [item.ref for item in items if item.ref != construct]
                refs = [construct, madness] if madness_first else [madness, construct]
                result = scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "order", "triggers": refs})
                self.pass_until(game, lambda: self.construct_choice(game))
                declined = game.act("pilot:A", {"action_id": "choose", "choice": "decline"})
                self.assertTrue(declined.ok, declined.summary)
                card = game.state.cards[card.object_id]
                self.assertEqual("graveyard", card.zone)
                if madness_first:
                    pending, = [item for item in game.state.stack if item.source_object_id == source.object_id]
                    self.assertEqual(card.zone_change_counter, pending.context[MADNESS_ARRIVAL])
                    self.apply_construct_choice(game)
                self.pass_until(game, lambda: not game.state.stack)
                card = game.state.cards[card.object_id]
                self.assertEqual("exile" if madness_first else "graveyard", card.zone)
                permission = card.annotations.get("temporary_play_permission")
                if madness_first:
                    self.assertEqual(("A", False), (permission["player"], permission["without_mana_cost"]))
                else:
                    self.assertIsNone(permission)
                self.assert_replay(game)


class MoonstoneDiscardPlayTests(InheritedNativeFixture, unittest.TestCase):
    """The optional move and subsequent permission belong to one discarded card."""

    name = "Moonstone, Harsh Mistress"
    oracle_id = "aeeb50f2-8e02-4d40-a1dd-28b1c5c85c7e"

    @classmethod
    def setUpClass(cls):
        from common import resolve_pinned_card_db
        from fixture_db_support import attach_fixture_db_deck

        attach_fixture_db_deck(cls, resolve_pinned_card_db(), "Discarded card play",
                               commander="Isamaru, Hound of Konda", land="Plains", land_count=30)

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def _scene(self, seed, *, cast=False):
        game = self.session(seed)
        game.state.config.semantic_policy = "trusted_only"
        # Start below the cleanup hand limit so a later draw cannot add a second discard.
        for seat in game.engine.active_seats:
            for oid in tuple(game.state.players[seat].zones["hand"]):
                game.engine.move_card(oid, "library", log=False)
        source = self.add(game.engine, self.name, ref="mistress", zone="hand" if cast else "battlefield")
        self.assertEqual(self.oracle_id, source.oracle_id)
        outlet = self.add(game.engine, "Noose Constrictor", ref="outlet")
        self.assert_closed(game, source)
        self.assert_closed(game, outlet)
        return game, source, outlet

    def _actions(self, game, seat="A"):
        self.priority(game, seat)
        return game.packet("pilot:" + seat, full=True)["decision"]["ctx"]["legal"]["actions"]

    def _discard(self, game, outlet, *cards, seat="A"):
        rows = self._actions(game, seat)
        action, = [row["id"] for row in rows if row["id"].startswith("activate:" + outlet.ref + ":")]
        command = {"action_id": action, "cost_cards": [card.ref for card in cards], "pay": "auto"}
        assert_rejected_action_preserves_state_hash(self, game, "pilot:D", command)
        scenario.accepted_action(self, game.act, "pilot:" + seat, command)

    def _offer(self, game):
        pending = self.resolve(game)
        self.assertIsNotNone(pending)
        self.assertEqual(("semantic.choice", ["A"]), (pending.kind, pending.actors))

    def _choose(self, game, choice):
        command = {"action_id": "choose", "choice": choice}
        assert_rejected_action_preserves_state_hash(self, game, "pilot:C", command)
        scenario.accepted_action(self, game.act, "pilot:A", command)

    def _access(self, game, card):
        current = game.state.cards[card.object_id]
        self.assertEqual("exile", current.zone)
        grant = current.annotations.get("temporary_play_permission")
        self.assertIsNotNone(grant, "Missing play permission for the committed exile")
        self.assertEqual(("A", "exile", True, True, False),
                         tuple(grant[k] for k in ("player", "zone", "allow_land", "allow_spell", "without_mana_cost")))
        self.assertEqual("until_end_of_next_turn", grant["duration"])
        return grant

    def test_original_trigger_and_flying(self):
        game, source, outlet = self._scene(868001, cast=True)
        self.add(game.engine, "Fervor")
        ground = self.add(game.engine, "Grizzly Bears", seat="B", ref="ground")
        flyer = self.add(game.engine, "Ornithopter", seat="B", ref="air")
        card = self.add(game.engine, "Island", zone="hand")
        scenario.prepare_checkpoint(self, game, source, outlet, mana={"C": 3, "B": 1})
        self.cast(game, "A", source)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("battlefield", game.state.cards[source.object_id].zone)
        self._discard(game, outlet, card)
        self.assertEqual(1, self.trigger_count(game, source))
        trigger = game.state.stack[-1]
        self.assertEqual((DISCARD_EVENT, card.ref), (trigger.context["event"], trigger.context["card"]))
        self.assertFalse(trigger.targets)
        self._offer(game)
        self._choose(game, "decline")
        self.assertIsNone(self.resolve(game))
        self.assertEqual("graveyard", game.state.cards[card.object_id].zone)
        self.attack(game, [(source, "B")])
        self.until(game, lambda g: g.state.pending_decision.kind == "combat.blockers")
        legal = game.packet("pilot:B", full=True)["decision"]["ctx"]["legal_blocks"]
        self.assertNotIn(source.ref, legal.get(ground.ref, ()))
        self.assertIn(source.ref, legal[flyer.ref])
        assert_rejected_action_preserves_state_hash(
            self, game, "pilot:B", {"action_id": "block", "blocks": {ground.ref: source.ref}},
        )
        scenario.accepted_action(self, game.act, "pilot:B", {"action_id": "block", "blocks": {flyer.ref: source.ref}})
        self.until(game, lambda g: g.state.phase == "postcombat_main")
        self.assertEqual("graveyard", game.state.cards[flyer.object_id].zone)
        self.assertEqual("battlefield", game.state.cards[source.object_id].zone)
        self.replay(game, load=True)

    def test_discard_choices_and_current_owner(self):
        game, source, _ = self._scene(868002)
        outlet = self.add(game.engine, "Zombie Infestation")
        other = self.add(game.engine, "Noose Constrictor", seat="B", ref="other-outlet")
        private = self.add(game.engine, "Mountain", seat="B", zone="hand", ref="foreign-secret")
        mill = self.add(game.engine, "Thought Scour", zone="hand")
        first = self.add(game.engine, "Forest", zone="hand", ref="first-discard")
        second = self.add(game.engine, "Island", zone="hand", ref="second-discard")
        scenario.prepare_checkpoint(self, game, source, outlet, mana={"U": 1})
        for seat in "ACD":
            self.assertNotIn(private.ref, json.dumps(game.packet("pilot:" + seat, full=True)))
        self.cast(game, "A", mill, ["A"])
        self.assertIsNone(self.resolve(game))
        self.assertEqual(0, self.trigger_count(game, source))
        self._discard(game, other, private, seat="B")
        self.assertEqual(0, self.trigger_count(game, source))
        self.assertIsNone(self.resolve(game))
        self._discard(game, outlet, first, second)
        self.assertEqual("trigger.order", game.state.pending_decision.kind)
        items = game.state.pending_trigger_batches[0].items
        self.assertEqual(2, len(items))
        by_ref = {item.event_facts["card"]: item.ref for item in items}
        self.assertEqual({first.ref, second.ref}, set(by_ref))
        command = {"action_id": "order", "triggers": [by_ref[second.ref], by_ref[first.ref]]}
        assert_rejected_action_preserves_state_hash(self, game, "pilot:B", command)
        scenario.accepted_action(self, game.act, "pilot:A", command)
        self.assertEqual(2, self.trigger_count(game, source))
        self._offer(game)
        game = self.replay(game, load=True)
        self._choose(game, "apply")
        self._offer(game)
        self._choose(game, "decline")
        self.assertIsNone(self.resolve(game))
        self._access(game, first)
        self.assertEqual("graveyard", game.state.cards[second.object_id].zone)
        self.assertEqual("graveyard", game.state.cards[private.object_id].zone)
        self.replay(game, load=True)

    def test_ordinary_spell_and_land_permissions(self):
        game, source, outlet = self._scene(868003)
        first = self.add(game.engine, "Mountain", zone="hand", ref="permission-mountain")
        second = self.add(game.engine, "Forest", zone="hand", ref="permission-forest")
        spell = self.add(game.engine, "Shock", zone="hand", ref="permission-shock")
        scenario.prepare_checkpoint(self, game, source)
        self._discard(game, outlet, spell)
        self._offer(game)
        self._choose(game, "apply")
        self.assertIsNone(self.resolve(game))
        self._access(game, spell)
        cast = {"action_id": "cast:" + spell.ref, "targets": ["C"], "pay": "auto"}
        assert_rejected_action_preserves_state_hash(self, game, "pilot:A", cast)
        self._discard(game, outlet, first)
        self._offer(game)
        self._choose(game, "apply")
        self.assertTrue(game.state.stack)
        action = {"action_id": "play-land:" + first.ref}
        assert_rejected_action_preserves_state_hash(self, game, "pilot:A", action)
        self.assertIsNone(self.resolve(game))
        self._access(game, first)
        self.assertIn(action["action_id"], {r["id"] for r in self._actions(game)})
        assert_rejected_action_preserves_state_hash(self, game, "pilot:B", action)
        scenario.accepted_action(self, game.act, "pilot:A", action)
        self.assertEqual(0, game.state.players["A"].land_plays_remaining)
        self.assertEqual("battlefield", game.state.cards[first.object_id].zone)
        self._discard(game, outlet, second)
        self._offer(game)
        self._choose(game, "apply")
        self.assertIsNone(self.resolve(game))
        self._access(game, second)
        assert_rejected_action_preserves_state_hash(self, game, "pilot:A", {"action_id": "play-land:" + second.ref})
        before = game.state.players["C"].life
        self.assertIn(cast["action_id"], {r["id"] for r in self._actions(game)})
        assert_rejected_action_preserves_state_hash(self, game, "pilot:A", {**cast, "targets": [first.ref]})
        scenario.accepted_action(self, game.act, "pilot:A", cast)
        self.assertTrue(game.state.cards[first.object_id].tapped)
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(before - 2, game.state.players["C"].life)
        self.assertEqual("graveyard", game.state.cards[spell.object_id].zone)
        self.replay(game)

    def test_next_turn_cleanup_and_extra_turn(self):
        from optional_result_followup_fixture import OptionalResultFollowupFixture

        for index, (active, extra) in enumerate((("A", False), ("B", False), ("A", True))):
            with self.subTest(active=active, extra=extra):
                game, source, outlet = self._scene(868010 + index)
                card = self.add(game.engine, "Forest", zone="hand", ref="next-land")
                if extra:
                    warp = self.add(game.engine, "Time Warp", zone="hand", ref="extra-turn")
                scenario.prepare_checkpoint(self, game, source, mana={"C": 3, "U": 2} if extra else {})
                if active == "B":
                    OptionalResultFollowupFixture.finish_turn(self, game)
                    self.until(game, lambda g: g.state.phase == "precombat_main")
                    self.assertEqual("B", game.state.active_player)
                if extra:
                    self.cast(game, "A", warp, ["A"])
                    self.assertIsNone(self.resolve(game))
                self._discard(game, outlet, card)
                self._offer(game)
                self._choose(game, "apply")
                self.assertIsNone(self.resolve(game))
                start = game.state.players["A"].turns_begun
                self.assertEqual(start + 1, self._access(game, card)["expires_at_turns_begun"])
                for _ in range(4):
                    OptionalResultFollowupFixture.finish_turn(self, game)
                    self._access(game, card)
                    if game.state.active_player == "A":
                        break
                self.assertEqual("A", game.state.active_player)
                self.assertEqual(extra, game.state.current_turn.extra)
                self.assertEqual(start + 1, game.state.players["A"].turns_begun)
                self.until(game, lambda g: g.state.phase == "precombat_main")
                self.assertIn("play-land:" + card.ref, {row["id"] for row in self._actions(game)})
                self.until(game, lambda g: g.state.step == "end_step")
                self._access(game, card)
                game = self.replay(game, load=True)
                OptionalResultFollowupFixture.finish_turn(self, game)
                current = game.state.cards[card.object_id]
                self.assertEqual("exile", current.zone)
                self.assertNotIn("temporary_play_permission", current.annotations)
                self.replay(game)

    def test_source_departure_and_exact_exile_incarnation(self):
        for index, scenario_id in enumerate(("source", "discard", "reexile")):
            with self.subTest(moved=scenario_id):
                game, source, outlet = self._scene(868020 + index)
                paid = self.add(game.engine, "Forest", zone="hand", ref="to-exile")
                bounce = self.add(game.engine, "Unsummon", seat="B", zone="hand")
                pull = self.add(game.engine, "Pull from Eternity", seat="B", zone="hand")
                cremate = self.add(game.engine, "Cremate", seat="B", zone="hand")
                self.prepare(game)
                game.state.players["B"].mana_pool.update({"U": 1, "B": 1, "W": 1})
                self.checkpoint(game)
                self._discard(game, outlet, paid)
                if scenario_id == "source":
                    self.cast(game, "B", bounce, [source.ref])
                    self.resolve_top(game)
                    self.assertEqual("hand", game.state.cards[source.object_id].zone)
                elif scenario_id == "discard":
                    old = game.state.cards[paid.object_id].logical_object_id
                    self.cast(game, "B", cremate, [paid.ref])
                    self.resolve_top(game)
                    self.cast(game, "B", pull, [paid.ref])
                    self.resolve_top(game)
                    current = game.state.cards[paid.object_id]
                    self.assertEqual("graveyard", current.zone)
                    self.assertNotEqual(old, current.logical_object_id)
                    self.assertIsNone(self.resolve(game))
                    self.assertEqual("graveyard", game.state.cards[paid.object_id].zone)
                    self.replay(game)
                    continue
                self._offer(game)
                self._choose(game, "apply")
                self.assertIsNone(self.resolve(game))
                self._access(game, paid)
                if scenario_id == "reexile":
                    old = game.state.cards[paid.object_id].logical_object_id
                    self.cast(game, "B", pull, [paid.ref])
                    self.resolve_top(game)
                    self.cast(game, "B", cremate, [paid.ref])
                    self.resolve_top(game)
                    current = game.state.cards[paid.object_id]
                    self.assertEqual("exile", current.zone)
                    self.assertNotEqual(old, current.logical_object_id)
                    self.assertNotIn("temporary_play_permission", current.annotations)
                    self.assertNotIn("play-land:" + current.ref, {row["id"] for row in self._actions(game)})
                self.replay(game, load=True)

    def test_madness_and_redirected_discard(self):
        for index, route in enumerate(("decline_first", "decline_last", "cast", "redirect")):
            with self.subTest(route=route):
                game, source, outlet = self._scene(868030 + index)
                if route == "redirect":
                    self.add(game.engine, "Rest in Peace", seat="B")
                    card = self.add(game.engine, "Island", zone="hand")
                else:
                    card = self.add(game.engine, "Basking Rootwalla", zone="hand", ref="discard-madness")
                scenario.prepare_checkpoint(self, game, source)
                self._discard(game, outlet, card)
                self.assertEqual("exile", game.state.cards[card.object_id].zone)
                if route == "redirect":
                    self.assertEqual(1, self.trigger_count(game, source))
                    self.assertIsNone(self.resolve(game))
                    self.assertNotIn("temporary_play_permission", game.state.cards[card.object_id].annotations)
                    self.replay(game)
                    continue
                self.assertEqual("trigger.order", game.state.pending_decision.kind)
                items = game.state.pending_trigger_batches[0].items
                discard, = [x.ref for x in items if x.event_facts.get(MADNESS_ARRIVAL, False) is None]
                madness, = [x.ref for x in items if x.ref != discard]
                order = [madness, discard] if route == "decline_last" else [discard, madness]
                scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "order", "triggers": order})
                self._offer(game)
                game = self.replay(game, load=True)
                self._choose(game, "cast" if route == "cast" else "decline")
                if route == "decline_first":
                    current = game.state.cards[card.object_id]
                    self.assertEqual("graveyard", current.zone)
                    trigger, = [x for x in game.state.stack if x.source_object_id == source.object_id]
                    self.assertEqual(current.zone_change_counter, trigger.context[MADNESS_ARRIVAL])
                    self._offer(game)
                    self._choose(game, "apply")
                self.assertIsNone(self.resolve(game))
                current = game.state.cards[card.object_id]
                if route == "decline_first":
                    self._access(game, card)
                else:
                    self.assertEqual("battlefield" if route == "cast" else "graveyard", current.zone)
                    self.assertNotIn("temporary_play_permission", current.annotations)
                self.replay(game, load=True)

    def test_scope_withdrawal_and_movement_omission(self):
        from dataclasses import replace

        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.impulse_access_model import ImpulseAccessDuration
        from quorune.rules.discarded_card_exile import (
            DISCARD_PLAY_DEPENDENCIES, DISCARD_PLAY_VERSION, NEXT_TURN_DISCARD_PLAY_CAPABILITY,
            discarded_card_play_effect,
        )
        from quorune.stack_resolution import arbiter_resolution_effects
        from test_controller_creature_keyword_absence import register_card

        record = self.db.lookup(self.name, fuzzy=False)
        options = {"capability_registry": self.registry, "capability_profile": PROFILE}
        ir = compile_oracle_card(record, **options)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        flying, node = ir.faces[0].nodes
        self.assertTrue(flying.lowerable and node.lowerable)
        self.assertEqual(record.oracle_text.splitlines()[1], record.oracle_text[node.span.start:node.span.end])
        self.assertEqual(("battlefield", DISCARD_EVENT, None), (node.active_zone, node.event, node.target_schema))
        self.assertEqual(controller_discard_condition(), node.event_condition)
        wrapper, = node.effects
        leaf, = wrapper["effects"]
        self.assertEqual(2, leaf[DISCARD_PLAY_VERSION])
        with self.assertRaises(GameRuleError):
            arbiter_resolution_effects([wrapper])
        ready, semantics = register_card(self.db, self.registry, self.name)
        self.assertTrue(ready["strict_capability_ready"], ready["blockers"])
        programs = semantics.programs_for_oracle(self.oracle_id)
        observed, = [p for p in programs if p.event == DISCARD_EVENT]
        self.assertTrue(bind_semantic_program_runtime(
            observed, capability_registry=self.registry, profile=PROFILE,
        )["strict"])
        for owner in (*DISCARD_PLAY_DEPENDENCIES, NEXT_TURN_DISCARD_PLAY_CAPABILITY):
            self.assertIn(owner, observed.capability_dependencies)
            reduced = [dep for dep in observed.capability_dependencies if dep != owner]
            weakened = replace(observed, capability_dependencies=reduced,
                               capability_closure=self.registry.closure(reduced, profile=PROFILE).to_dict())
            denial = bind_semantic_program_runtime(weakened, capability_registry=self.registry, profile=PROFILE)
            self.assertFalse(denial["strict"], owner)
        self.assert_shared_capability_required(self.oracle_id, NEXT_TURN_DISCARD_PLAY_CAPABILITY)
        self.assert_shared_capability_required(self.oracle_id, DISCARD_EXILE_CAPABILITY)
        for change in (
            {"effects": [wrapper, wrapper]},
            {"effects": [{**wrapper, "effects": [leaf, leaf]}]},
            {"effects": [discarded_card_play_effect()]},
            {"event": "card.discarded.batch"},
            {"event_condition": None},
            {"target_schema": {"count": 1, "zones": ["graveyard"]}},
            *({"effects": [{**wrapper, "effects": [{**leaf, **amendment}]}]} for amendment in (
                {DISCARD_PLAY_VERSION: True}, {DISCARD_PLAY_VERSION: 3}, {"from": "hand"},
                {"duration": "until_end_of_next_turn"}, {"card": "$target.0"},
            )),
        ):
            altered = replace(observed, **change)
            self.assertFalse(bind_semantic_program_runtime(altered, capability_registry=self.registry,
                                                            profile=PROFILE)["strict"], change)
        for before, after in (("you discard", "an opponent discards"), ("play", "cast"),
                              ("next turn", "next end step"), ("your graveyard", "a graveyard")):
            adjacent = replace(record, oracle_text=record.oracle_text.replace(before, after))
            self.assertNotEqual("exact", compile_oracle_card(adjacent, **options).status)

        game, source, outlet = self._scene(868040)
        card = self.add(game.engine, "Forest", zone="hand")
        scenario.prepare_checkpoint(self, game, source)
        self._discard(game, outlet, card)
        self._offer(game)
        omitted = self.replay(game, load=True)
        shortened = self.replay(game, load=True)
        with patch("quorune.impulse_access.apply_chosen_impulse_access", return_value=None) as skip:
            self._choose(omitted, "apply")
            skip.assert_called_once()
        self.assertEqual("exile", omitted.state.cards[card.object_id].zone)
        self.assertNotIn("temporary_play_permission", omitted.state.cards[card.object_id].annotations)
        with patch("quorune.rules.discarded_card_exile.discarded_card_play_duration",
                   return_value=ImpulseAccessDuration.END_OF_TURN) as altered:
            self._choose(shortened, "apply")
            self.assertTrue(altered.called)
        self.assertEqual("until_end_of_turn",
                         shortened.state.cards[card.object_id].annotations["temporary_play_permission"]["duration"])
        self._choose(game, "apply")
        self.assertIsNone(self.resolve(game))
        self._access(game, card)
        self.replay(game, load=True)
