"""Native additional loyalty permissions, paid history, and exact replay."""

from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.loyalty_permission_history import planeswalker_loyalty_paid_this_turn, remaining_additional_loyalty_uses
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.loyalty_permission_programs import (
    ADDITIONAL_USE_CAPABILITY, LOYALTY_ABSENCE_CAPABILITY, additional_loyalty_effect,
)
from quorune.turn_history_model import (
    ADDITIONAL_LOYALTY_GRANTED, PLANESWALKER_LOYALTY_PAID, TurnHistory, TurnHistoryEvent,
)
from scripts.build_test_database import build_fixture_database
from test_controller_creature_keyword_absence import register_card

VEIL = "The Chain Veil"
NISSA = "Nissa, Vital Force"
TEFERI = "Teferi, Master of Time"
PROFILE = "commander_review"


class ChainVeilLoyaltyPermissionTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "chain-veil.sqlite3"
        build_fixture_database(ROOT / "tests/fixtures/chain-veil-loyalty-permissions-cards.json", path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("Veil loyalty", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Plains", 30),
        ], [commander])

    def ready(self, game, *cards, mana=None):
        game.state.config.semantic_policy = "trusted_only"
        for player in game.state.players.values():
            basics = [oid for oid in player.zones["hand"] if game.state.cards[oid].printed_name == "Plains"]
            for oid in basics[3:]:
                game.engine.move_card(oid, "library", log=False)
        for card in cards:
            self.assert_closed(game, card)
        self.prepare(game, mana=mana or {"C": 0})
        self.checkpoint(game)

    def command(self, game, source, *, delta=None, target=None):
        current = game.state.cards[source.object_id]
        abilities = game.engine._activated_abilities(current)
        ability, = [row for row in abilities if row.loyalty_delta == delta]
        command = {"action_id": f"activate:{current.ref}:{ability.ability_id}", "pay": "auto"}
        if target is not None:
            command["targets"] = [target.ref]
        return command

    def actions(self, game, actor):
        self.priority(game, actor)
        return {row["id"] for row in game.packet("pilot:" + actor, full=True)["decision"]["ctx"]["legal"]["actions"]}

    def activate(self, game, actor, command, *, expected=True):
        offered = command["action_id"] in self.actions(game, actor)
        self.assertEqual(expected, offered)
        before = authoritative_state_hash(game.state)
        result = game.act("pilot:" + actor, command)
        self.assertEqual(expected, result.ok, result.summary)
        if not expected:
            self.assertEqual(before, authoritative_state_hash(game.state))

    def remaining(self, game, actor, source):
        current = game.state.cards[source.object_id]
        return remaining_additional_loyalty_uses(game.state, actor, current.logical_object_id)

    def test_veil_compiles_both_exact_roles_and_rejects_changed_assumptions(self):
        original = self.db.lookup(VEIL, fuzzy=False)
        options = {"capability_registry": self.registry, "capability_profile": PROFILE}
        ir = compile_oracle_card(original, **options)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        report, semantics = register_card(self.db, self.registry, VEIL)
        self.assertTrue(report["strict_capability_ready"], report["blockers"])
        programs = semantics.programs_for_oracle(original.oracle_id)
        grant, = [program for program in programs if ADDITIONAL_USE_CAPABILITY in program.capability_dependencies]
        trigger, = [program for program in programs if LOYALTY_ABSENCE_CAPABILITY in program.capability_dependencies]
        self.assertIsNone(grant.target_schema)
        self.assertEqual({"GENERIC": 4}, {color: amount for color, amount in grant.cost_schema["mana"].items() if amount})
        self.assertTrue(grant.cost_schema["tap_source"])
        self.assertEqual("step.begin", trigger.event)
        for edited in (
            replace(grant, effects=(additional_loyalty_effect(player="B"),)),
            replace(trigger, effects=({"op": "lose_life", "player": "$controller", "amount": 3},)),
        ):
            result = bind_semantic_program_runtime(edited, capability_registry=self.registry, profile=PROFILE)
            self.assertFalse(result["strict"], result)

    def test_veil_omitting_the_history_condition_restores_a_material_clause(self):
        original = self.db.lookup(VEIL, fuzzy=False)
        with patch("quorune.compiler.public_trigger_conditions._loyalty_absence_binding", return_value=None):
            result = compile_oracle_card(original, capability_registry=self.registry, capability_profile=PROFILE)
        self.assertTrue(result.material_residuals)

    def test_veil_additional_uses_stack_with_oath_and_follow_later_planeswalkers(self):
        game = self.session(185010)
        veil = self.add(game.engine, VEIL, ref="first-veil")
        other_veil = self.add(game.engine, VEIL, ref="second-veil")
        self.add(game.engine, "Mirror Gallery")
        oath = self.add(game.engine, "Oath of Teferi")
        walker = self.add(game.engine, NISSA, zone="hand")
        forest = self.add(game.engine, "Forest")
        self.ready(game, veil, oath, walker, mana={"C": 11, "G": 2})
        for source in (veil, other_veil):
            self.activate(game, "A", self.command(game, source))
            self.assertIsNone(self.resolve(game))
        grants = [event for event in game.state.turn_history.events if event.kind == ADDITIONAL_LOYALTY_GRANTED]
        self.assertEqual(2, len(grants))
        self.assertEqual({"A"}, {event.actor for event in grants})
        self.assertEqual(2, len({event.target for event in grants}))
        self.cast(game, "A", walker)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(2, self.remaining(game, "A", walker))
        command = self.command(game, walker, delta=1, target=forest)
        for remaining in (2, 2, 1, 0):
            self.activate(game, "A", command)
            self.assertIsNone(self.resolve(game))
            self.assertEqual(remaining, self.remaining(game, "A", walker))
            if remaining == 1:
                game = self.replay(game, load=True)
        self.activate(game, "A", command, expected=False)
        self.assertEqual(9, game.state.cards[walker.object_id].counters["loyalty"])
        self.assertEqual(0, self.remaining(game, "B", walker))
        start = game.state.turn_sequence
        self.until(game, lambda session: session.state.turn_sequence > start)
        self.assertEqual(0, self.remaining(game, "A", walker))
        self.assertFalse(planeswalker_loyalty_paid_this_turn(game.state, "A"))
        self.replay(game, load=True)

    def test_veil_life_loss_rechecks_a_paid_loyalty_use_even_after_its_source_dies(self):
        for respond in (False, True):
            with self.subTest(respond=respond):
                game = self.session(185020 + respond)
                veil = self.add(game.engine, VEIL)
                walker = self.add(game.engine, TEFERI)
                walker.counters["loyalty"] = 3
                other_creature = self.add(game.engine, "Grizzly Bears", seat="B")
                self.ready(game, veil, walker)
                starting_life = game.state.players["A"].life
                self.until(game, lambda session: session.state.step == "end_step" and bool(session.state.stack))
                self.assertEqual(1, len(game.state.stack))
                self.assertEqual("triggered_ability", game.state.stack[-1].kind)
                game = self.replay(game, load=True)
                if respond:
                    self.activate(game, "A", self.command(game, walker, delta=-3, target=other_creature))
                    self.assertEqual("graveyard", game.state.cards[walker.object_id].zone)
                    self.assertTrue(planeswalker_loyalty_paid_this_turn(game.state, "A"))
                    self.assertFalse(planeswalker_loyalty_paid_this_turn(game.state, "B"))
                self.assertIsNone(self.resolve(game))
                self.assertEqual(starting_life if respond else starting_life - 2, game.state.players["A"].life)
                self.replay(game, load=True)

    def test_veil_grants_stay_with_each_player_across_control_transfer(self):
        game = self.session(185030)
        veil = self.add(game.engine, VEIL)
        other_veil = self.add(game.engine, VEIL, seat="B", ref="veil-b")
        self.add(game.engine, "Mirror Gallery")
        walker = self.add(game.engine, TEFERI)
        walker.counters["loyalty"] = 9
        opponent_creature = self.add(game.engine, "Grizzly Bears", seat="C", ref="first-phase")
        another_creature = self.add(game.engine, "Grizzly Bears", seat="D", ref="second-phase")
        confiscate = self.add(game.engine, "Confiscate", seat="B", zone="hand")
        self.add(game.engine, "Vedalken Orrery", seat="B")
        game.state.players["B"].mana_pool.update({"C": 8, "U": 2})
        self.ready(game, veil, other_veil, walker, mana={"C": 4})
        self.activate(game, "A", self.command(game, veil))
        self.assertIsNone(self.resolve(game))
        self.activate(game, "A", self.command(game, walker, delta=-3, target=opponent_creature))
        self.assertIsNone(self.resolve(game))
        incarnation = game.state.cards[walker.object_id].logical_object_id
        self.cast_for(game, "B", confiscate, [walker.ref], reserve={"C": 4})
        self.assertIsNone(self.resolve(game))
        self.assertEqual(incarnation, game.state.cards[walker.object_id].logical_object_id)
        second = self.command(game, walker, delta=-3, target=another_creature)
        self.activate(game, "B", second, expected=False)
        self.activate(game, "B", self.command(game, other_veil))
        self.assertIsNone(self.resolve(game))
        self.activate(game, "B", second)
        self.assertIsNone(self.resolve(game))
        self.assertEqual((1, 0), (self.remaining(game, "A", walker), self.remaining(game, "B", walker)))
        self.assertTrue(planeswalker_loyalty_paid_this_turn(game.state, "A"))
        self.assertTrue(planeswalker_loyalty_paid_this_turn(game.state, "B"))
        events = [event for event in game.state.turn_history.events if event.kind == PLANESWALKER_LOYALTY_PAID]
        self.assertEqual([("A", 0), ("B", 1)], [(e.actor, e.amount) for e in events])
        self.activate(game, "B", second, expected=False)
        self.replay(game, load=True)

    def test_veil_missing_committed_history_does_not_pass_the_witness(self):
        event = TurnHistoryEvent(
            kind=PLANESWALKER_LOYALTY_PAID, actor="A", object_incarnation="walk@2", amount=0,
        )
        state = SimpleNamespace(
            turn_sequence=3,
            turn_history=TurnHistory(turn_sequence=3, loyalty_permission_history_version=1, events=[event]),
        )

        def witness():
            self.assertTrue(planeswalker_loyalty_paid_this_turn(state, "A"))
            self.assertFalse(planeswalker_loyalty_paid_this_turn(state, "B"))

        witness()
        with patch("quorune.loyalty_permission_history.current_turn_history_events", return_value=()):
            with self.assertRaises(AssertionError):
                witness()

    def test_veil_history_version_is_absent_from_old_ordinary_loyalty_records(self):
        game = self.session(185040)
        walker = self.add(game.engine, TEFERI)
        walker.counters["loyalty"] = 6
        creature = self.add(game.engine, "Grizzly Bears", seat="B")
        game.state.turn_history = replace(game.state.turn_history, loyalty_permission_history_version=None)
        self.ready(game, walker)
        self.activate(game, "A", self.command(game, walker, delta=-3, target=creature))
        self.assertIsNone(self.resolve(game))
        self.assertIsNone(planeswalker_loyalty_paid_this_turn(game.state, "A"))
        self.assertNotIn("loyalty_permission_history_version", game.state.turn_history.to_dict())
        self.assertFalse(any(event.kind == PLANESWALKER_LOYALTY_PAID for event in game.state.turn_history.events))
        self.replay(game, load=True)
