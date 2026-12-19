"""CR 502.4 and 704.5x at the next real priority window."""

import unittest

import test_impl241_18 as boundary
import test_rules_312_1 as catalog
from quorune.engine import TURN_STEPS
from quorune.errors import StateInvariantError
from quorune.record import authoritative_state_hash
from quorune.turn_skip_model import TurnBoundary, TurnSkipSpec


class BoundaryHandoffTests(unittest.TestCase):
    register_fixture_cards_on_add = True
    setUpClass = classmethod(boundary.UntapBoundaryTests.setUpClass.__func__)
    session = boundary.UntapBoundaryTests.session
    checkpoint = boundary.UntapBoundaryTests.checkpoint
    replay = boundary.UntapBoundaryTests.replay
    reject = boundary.UntapBoundaryTests.reject
    watch = staticmethod(boundary.UntapBoundaryTests.watch)
    cross_boundary = boundary.UntapBoundaryTests.cross_boundary

    def test_skip_choice_and_draw_share_one_ordering_window(self):
        game = self.session(2473001)
        owner = game.engine.turn_steps
        first, second = (
            owner.schedule_skip("B", TurnSkipSpec(TurnBoundary.UPKEEP))
            for _ in range(2)
        )
        self.watch(game, "B", "Held", "step.begin", step="untap")
        self.watch(game, "B", "Not yet", "step.begin", step="upkeep")
        self.watch(game, "B", "Draw", "step.begin", step="draw")
        for seat in "ACD":
            self.watch(game, seat, seat, "step.begin", step="untap")
        before = len(game.state.players["B"].zones["hand"])
        self.cross_boundary(game)
        self.assertEqual("replacement.order", game.state.pending_decision.kind)
        self.assertEqual("untap", game.state.step)
        epoch = game.state.priority_epoch
        self.assertIsNone(game.state.priority_player)
        self.assertFalse(game.state.stack)
        self.assertEqual(before, len(game.state.players["B"].zones["hand"]))
        self.reject(game, "choose", "C", replacement=second.grant_id)
        self.reject(game, "choose", "B", replacement="expired")
        game = self.replay(game, load=True)
        result = game.act("pilot:B", {"action_id": "choose", "replacement": second.grant_id})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual([first], game.state.scheduled_turn_skips)
        self.assertIs(game.state.upkeep_completed, False)
        self.assertEqual("draw", game.state.step)
        self.assertEqual(before + 1, len(game.state.players["B"].zones["hand"]))
        self.assertEqual(epoch, game.state.priority_epoch)
        self.assertIsNone(game.state.priority_player)
        self.assertEqual("trigger.order", game.state.pending_decision.kind)
        self.assertFalse(game.state.stack)
        for seat in "ACD":
            self.assertIsNone(game.packet("pilot:" + seat, full=True)["decision"])
        rows = game.packet("pilot:B", full=True)["decision"]["ctx"]["triggers"]
        self.assertCountEqual(["Draw", "Held"], [row["label"] for row in rows])
        refs = {row["label"]: row["id"] for row in rows}
        order = [refs["Draw"], refs["Held"]]
        self.reject(game, "order", "B", triggers=order[:1])
        self.reject(game, "order", "D", triggers=order)
        game = self.replay(game, load=True)
        result = game.act("pilot:B", {"action_id": "order", "triggers": order})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual(["Draw", "Held", "C", "D", "A"], [item.label for item in game.state.stack])
        self.assertEqual("B", game.state.priority_player)
        self.assertEqual(epoch + 1, game.state.priority_epoch)
        self.assertFalse(game.state.pending_trigger_batches)
        self.assertTrue(any(t.active and t.label == "Not yet" for t in game.state.delayed_triggers))
        self.replay(game, load=True)

    def test_two_omissions_reach_main_without_granting_draw_priority(self):
        game = self.session(2473002)
        for step in (TurnBoundary.UPKEEP, TurnBoundary.DRAW):
            game.engine.turn_steps.schedule_skip("B", TurnSkipSpec(step))
            self.watch(game, "B", step.value, "step.begin", step=step.value)
        self.watch(game, "B", "Held", "step.begin", step="untap")
        self.watch(game, "D", "Main", "step.begin", step="main")
        before = len(game.state.players["B"].zones["hand"])
        self.cross_boundary(game)
        self.assertEqual(("precombat_main", "main"), (game.state.phase, game.state.step))
        self.assertEqual(before, len(game.state.players["B"].zones["hand"]))
        self.assertIs(game.state.upkeep_completed, False)
        self.assertEqual("B", game.state.priority_player)
        self.assertEqual(["Held", "Main"], [item.label for item in game.state.stack])
        self.assertFalse(game.state.scheduled_turn_skips)
        self.assertEqual(["untap", "main"], [
            event.step for event in game.state.events
            if event.turn_sequence == game.state.turn_sequence and event.code == "step.begin"
        ])
        self.replay(game, load=True)

    def test_additional_beginning_can_carry_untap_to_end_step(self):
        game = self.session(2473003)
        engine = game.engine
        state = game.state
        state.phase, state.step = "postcombat_main", "main"
        state.phase_index = TURN_STEPS.index((state.phase, state.step))
        state.complete_upkeep()
        engine.turn_steps.schedule_additional_beginning("A", source="extra")
        for step in (TurnBoundary.UPKEEP, TurnBoundary.DRAW):
            engine.turn_steps.schedule_skip("A", TurnSkipSpec(step))
        self.watch(game, "A", "Held", "step.begin", step="untap")
        self.watch(game, "C", "End", "step.begin", step="end_step")
        engine._grant_priority("A")
        engine.pump()
        self.checkpoint(game)
        for seat in "ABCD":
            result = game.act("pilot:" + seat, {"action_id": "pass"})
            self.assertTrue(result.ok, result.summary)
        self.assertEqual("end_step", game.state.step)
        self.assertIsNone(game.state.additional_beginning_phases)
        self.assertIs(game.state.upkeep_completed, True)
        self.assertEqual(["Held", "End"], [item.label for item in game.state.stack])
        self.assertEqual("A", game.state.priority_player)
        self.replay(game, load=True)

    def test_bad_step_or_untyped_trigger_cannot_spend_a_skip(self):
        game = self.session(2473004)
        owner = game.engine.turn_steps
        grant = owner.schedule_skip("A", TurnSkipSpec(TurnBoundary.UPKEEP))
        for index, held in ((True, ()), (-1, ()), (len(TURN_STEPS), ()), (1, ({},))):
            with self.subTest(index=index, held=held):
                game.state.phase_index = index
                before = authoritative_state_hash(game.state)
                with self.assertRaises(StateInvariantError):
                    owner.enter_step(held_triggers=held)
                self.assertEqual(before, authoritative_state_hash(game.state))
                self.assertEqual([grant], game.state.scheduled_turn_skips)

    def test_empty_draw_eliminates_controller_before_placement(self):
        game = self.session(2473007)
        for oid in tuple(game.state.players["B"].zones["library"]):
            game.engine.move_card(oid, "exile", log=False, semantic_events=False)
        game.engine.turn_steps.schedule_skip("B", TurnSkipSpec(TurnBoundary.UPKEEP))
        self.watch(game, "B", "Lost", "step.begin", step="untap")
        self.watch(game, "C", "Held", "step.begin", step="untap")
        self.watch(game, "D", "Draw", "step.begin", step="draw")
        self.cross_boundary(game)
        self.assertFalse(game.state.players["B"].in_game)
        self.assertEqual("C", game.state.priority_player)
        self.assertEqual(["Held", "Draw"], [item.label for item in game.state.stack])
        self.assertEqual(["player.eliminated", "stack.trigger", "stack.trigger"], [
            event.code for event in game.state.events if event.turn_sequence == game.state.turn_sequence
            and event.code in {"player.eliminated", "stack.trigger"}
        ])
        self.assertFalse(game.state.pending_trigger_batches)
        self.replay(game, load=True)

    def battle_under_attack(self, game, protector):
        engine = game.engine
        attacker_ref = engine.create_token("C", name="Attacker", characteristics={
            "type_line": "Token Creature", "power": "2", "toughness": "2",
        })[0]
        battle_ref = engine.create_token("A", name="Unsubtyped", characteristics={
            "type_line": "Token Battle", "defense": "3",
        })[0]
        cards = {card.ref: card for card in game.state.cards.values()}
        battle = cards[battle_ref]
        battle.battle_protector = protector
        game.state.combat.attackers[cards[attacker_ref].object_id] = battle_ref
        return battle

    def test_attacked_typeless_battle_with_no_live_protector_waits(self):
        for protector in ("B", None):
            with self.subTest(protector=protector):
                game = self.session(2473005)
                battle = self.battle_under_attack(game, protector)
                game.state.players["B"].in_game = False
                before = authoritative_state_hash(game.state)
                self.assertIsNone(game.engine._repair_battle_protectors())
                self.assertEqual(before, authoritative_state_hash(game.state))
                self.assertEqual(protector, battle.battle_protector)
                game.state.combat.attackers.clear()
                self.assertEqual("changed", game.engine._repair_battle_protectors())
                self.assertEqual("A", battle.battle_protector)
                self.assertIsNone(game.state.pending_decision)
                self.assertIsNone(game.engine._repair_battle_protectors())

    def test_attacked_typeless_battle_with_live_wrong_protector_repairs_now(self):
        game = self.session(2473006)
        battle = self.battle_under_attack(game, "B")
        self.assertEqual("changed", game.engine._repair_battle_protectors())
        self.assertEqual("A", battle.battle_protector)
        self.assertIn(battle.ref, game.state.combat.attackers.values())
        self.assertIsNone(game.engine._repair_battle_protectors())
        self.assertIsNone(game.state.pending_decision)


class SuspendedDrawTests(unittest.TestCase):
    checkpoint = boundary.UntapBoundaryTests.checkpoint
    replay = boundary.UntapBoundaryTests.replay
    reject = boundary.UntapBoundaryTests.reject
    watch = staticmethod(boundary.UntapBoundaryTests.watch)
    cross_boundary = boundary.UntapBoundaryTests.cross_boundary

    def test_dredge_prompt_keeps_pending_trigger_private_until_draw(self):
        from common import find_fixture_card, load_assets, make_rules_fixture_session

        self.db, mishra, zimone = load_assets()
        self.addCleanup(self.db.close)
        game = make_rules_fixture_session(self.db, mishra, zimone, seed=2473008, players=4)
        loam = find_fixture_card(game.engine, "B", "Life from the Loam")
        game.engine.move_card(loam.object_id, "graveyard", log=False, semantic_events=False)
        game.engine.turn_steps.schedule_skip("B", TurnSkipSpec(TurnBoundary.UPKEEP))
        self.watch(game, "B", "Held", "step.begin", step="untap")
        self.watch(game, "C", "Draw", "step.begin", step="draw")
        before = len(game.state.players["B"].zones["hand"])
        self.cross_boundary(game)
        self.assertEqual("draw.replacement", game.state.pending_decision.kind)
        self.assertEqual("draw", game.state.step)
        self.assertEqual(before, len(game.state.players["B"].zones["hand"]))
        self.assertIsNone(game.state.priority_player)
        self.assertFalse(game.state.stack)
        batch, = game.state.pending_trigger_batches
        self.assertFalse(batch.placement_started)
        self.assertEqual(2, len(batch.items))
        self.assertEqual(["Held", "Draw"], [item.label for item in batch.items])
        for seat in "ACD":
            packet = game.packet("pilot:" + seat, full=True)
            self.assertIsNone(packet["decision"])
            self.assertNotIn("hand", packet["state"]["players"]["B"])
        self.reject(game, "choose", "D", choice="draw")
        self.reject(game, "choose", "B", choice="stale")
        game = self.replay(game, load=True)
        result = game.act("pilot:B", {"action_id": "choose", "choice": "draw"})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual(before + 1, len(game.state.players["B"].zones["hand"]))
        self.assertEqual("B", game.state.priority_player)
        self.assertFalse(game.state.pending_trigger_batches)
        self.assertEqual(["Held", "Draw"], [item.label for item in game.state.stack])
        self.assertEqual(["card.draw", "stack.trigger", "stack.trigger"], [
            event.code for event in game.state.events if event.turn_sequence == game.state.turn_sequence
            and event.code in {"card.draw", "stack.trigger"}
        ])
        self.replay(game, load=True)


class PlanarOwnerTests(unittest.TestCase):
    setUpClass = classmethod(catalog.PhenomenonSetupTests.setUpClass.__func__)

    def test_opening_owner_survives_turn_and_two_simultaneous_departures(self):
        from quorune.model import GameConfig, GameState, PlayerState
        from quorune.planar import PlanarSetup
        from quorune.rules.planes import Ability, PlanarAbilitySource, PlanarRef, PlanarState
        from quorune.rules.variant_setup import prepare_planar_decks
        from quorune.variant_setup import Profile

        seats = tuple(catalog._deck(name) for name in "ABCD")
        plan = prepare_planar_decks(
            self.database, Profile.PLANECHASE, seats, die=catalog._DIE, seed=3121,
        )
        state = GameState(
            game_id="opening", config=GameConfig(format_name="planechase", seed=3121),
            players={name: PlayerState(name, name, life=20) for name in plan.turn_order},
            cards={}, deck_names={}, commander_oracle_ids={}, turn_order=list(plan.turn_order),
            current_turn=None, last_normal_turn_player=None,
        )
        for player in state.players.values():
            player.mulligan_status = "kept"
        opened = PlanarSetup.finish_opening(plan, state)
        owner, active, leaving, successor = plan.turn_order
        zone = next(z for z in opened.command if z.owner == owner)
        face, = zone.placed
        ref = PlanarRef(face.uid)
        current = PlanarState.from_opening(opened).begin_turn(active)
        expected = current.before_departure((active, leaving))
        self.assertEqual((owner, successor), expected.control.order)
        self.assertEqual(successor, expected.control.seat)
        self.assertEqual(owner, next(c.owner for c in expected.cards if c.ref == ref))
        self.assertEqual(19, sum(c.ref != ref for c in expected.cards))
        for ability in Ability:
            self.assertEqual((PlanarAbilitySource(ref, active),), current.sources(ability))
            self.assertEqual((PlanarAbilitySource(ref, successor),), expected.sources(ability))
        self.assertEqual(expected, current.before_departure((leaving, active)))
        with self.assertRaises(ValueError):
            expected.begin_turn(active)
        self.assertEqual(successor, expected.control.seat)
        self.assertEqual(owner, expected.begin_turn(owner).control.seat)
        for viewer in (None, *plan.turn_order):
            self.assertNotIn("-private-", repr(opened.view(viewer)))
        self.assertNotIn("-private-", repr(expected))
