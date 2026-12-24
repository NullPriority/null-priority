"""Recovered regression cases from test_fixed_extra_turns."""
import scenario_protocol_fixture as scenario
from tests.test_fixed_extra_turns import (
    InheritedNativeFixture,
    Path,
    ROOT,
    authoritative_state_hash,
    json,
    load_default_capability_registry,
    tempfile,
    unittest,
)


class CompensatedTurnControlNativeTests(InheritedNativeFixture, unittest.TestCase):
    source_name = "Emrakul, the Promised End"

    @classmethod
    def setUpClass(cls):
        from quorune.carddb import CardDatabase
        from quorune.deck import DeckDefinition, DeckEntry
        from scripts.build_test_database import build_fixture_database

        temporary = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temporary.cleanup)
        path = Path(temporary.name) / "compensated-turn-control.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/emrakul-promised-end-cards.json"], path)
        cls.db = CardDatabase(path)
        cls.addClassCleanup(cls.db.close)
        cls.registry = load_default_capability_registry()
        commander = "Sliver Hivelord"
        cls.deck = DeckDefinition("Compensated turn control", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Plains", 30),
        ], [commander])

    @classmethod
    def tearDownClass(cls):
        pass

    def trim_initial_hands(self, game):
        for player in game.state.players.values():
            for oid in tuple(player.zones["hand"]):
                game.engine.move_card(oid, "library", log=False, semantic_events=False)

    def reject(self, game, seat, command):
        initial = authoritative_state_hash(game.state)
        result = scenario.rejected_action(self, game.act, f"pilot:{seat}", command)
        self.assertEqual(initial, authoritative_state_hash(game.state))

    def assert_private_view(self, game, seat, *, visible=(), hidden=()):
        encoded = json.dumps(game.packet(f"pilot:{seat}", full=True))
        for card in visible:
            self.assertIn(card.ref, encoded)
        for card in hidden:
            self.assertNotIn(card.ref, encoded)

    def plain_overlap(self, latest):
        from quorune.compensated_turn_control import PENDING_GRANTS
        from quorune.effect_runtime.damage_life_and_turns import _apply_control_next_turn
        from quorune.permissions import current_turn_controller
        from quorune.turn_priority_model import TURN_CONTROL_LIFETIME_VERSION_FIELD

        game = self.session(1417024)
        self.trim_initial_hands(game)
        private = self.add(game.engine, "Grizzly Bears", seat="B", zone="hand", ref="plain-overlap-secret")
        self.prepare(game, mana={})
        for controller in ("A", latest):
            target = _apply_control_next_turn(
                game.engine, {"op": "control_next_turn", "player": "B", TURN_CONTROL_LIFETIME_VERSION_FIELD: 1},
                actor=controller, operation="control_next_turn", reason="overlapping turn grants",
            )
            self.assertEqual("B", target)
        stats = game.state.players["B"].stats
        self.assertEqual(["A", latest], [row["controller"] for row in stats[PENDING_GRANTS]])
        self.assertNotIn("next_turn_controlled_by", stats)
        self.assertIsNone(current_turn_controller(game.state, "B"))
        self.assert_private_view(game, "A", hidden=(private,))
        self.checkpoint(game)
        self.until(game, lambda s: s.state.active_player == "B" and s.state.phase == "precombat_main")
        self.priority(game, "B")
        self.assertEqual("B", game.state.current_turn.player)
        self.assertFalse([turn for turn in game.state.extra_turns if turn.player == "B"])
        self.assert_private_view(game, "B", visible=(private,))
        self.assert_private_view(game, "A", hidden=(private,))
        return game, private

    def test_plain_control_preserves_earlier_grant_after_latest_controller_leaves(self):
        from quorune.permissions import current_turn_controller

        game, private = self.plain_overlap("C")
        self.assertEqual("C", current_turn_controller(game.state, "B"))
        self.assert_private_view(game, "C", visible=(private,))
        self.assert_private_view(game, "D", hidden=(private,))
        self.reject(game, "C", {"action_id": "concede", "choices": {"confirm_concede": True}})
        self.reject(game, "C", {"action_id": "request_tournament_ruling"})
        self.reject(game, "B", {"action_id": "pass"})
        game = self.replay(game, load=True)
        self.priority(game, "C")
        own = game.engine.permissions.capability_for("pilot:C")
        self.assertEqual("C", own.actor)
        result = game.act("pilot:C", {"action_id": "concede", "choices": {"confirm_concede": True}})
        self.assertTrue(result.ok, result.summary)
        self.assertFalse(game.state.players["C"].in_game)
        self.assertTrue(game.state.players["B"].in_game)
        self.assertEqual("A", current_turn_controller(game.state, "B"))
        self.assert_private_view(game, "C", hidden=(private,))
        self.assert_private_view(game, "A", visible=(private,))
        self.priority(game, "B")
        self.assertEqual("B", game.engine.permissions.capability_for("pilot:A").actor)
        self.replay(game, load=True)

    def test_self_control_supersedes_delegation_without_granting_an_extra_turn(self):
        from quorune.permissions import current_turn_controller

        game, private = self.plain_overlap("B")
        self.assertIsNone(current_turn_controller(game.state, "B"))
        self.assertIsNone(game.engine.permissions.capability_for("pilot:A"))
        own = game.engine.permissions.capability_for("pilot:B")
        self.assertIn("pass", own.allowed_actions)
        self.assertIn("concede", own.allowed_actions)
        self.reject(game, "A", {"action_id": "pass"})
        result = scenario.accepted_action(self, game.act, "pilot:B", {"action_id": "pass"})
        self.until(game, lambda s: s.state.active_player != "B")
        self.assertEqual("C", game.state.active_player)
        self.assert_private_view(game, "A", hidden=(private,))
        self.replay(game, load=True)

    def test_single_and_journal_grants_share_turn_boundaries_and_privacy(self):
        from dataclasses import replace
        from quorune.compensated_turn_control import ACTIVE_GRANTS
        from quorune.permissions import current_turn_controller
        from quorune.turn_priority_model import TURN_CONTROL_LIFETIME_VERSION_FIELD

        game, private = self.plain_overlap("C")
        state = game.state
        stats = state.players["B"].stats
        turn = state.current_turn
        for shape in ("journal", "single"):
            with self.subTest(shape=shape):
                if shape == "single":
                    stats.pop(ACTIVE_GRANTS)
                    stats["turn_controlled_by"] = "C"
                    stats[TURN_CONTROL_LIFETIME_VERSION_FIELD] = 1
                self.assertEqual("C", current_turn_controller(state, "B"))
                self.assert_private_view(game, "C", visible=(private,))
                for active, entry in (("A", turn), ("B", None), ("B", replace(turn, player="D"))):
                    state.active_player = active
                    state.current_turn = entry
                    self.assertIsNone(current_turn_controller(state, "B"))
                    self.assertIsNone(game.engine.permissions.capability_for("pilot:C"))
                state.active_player = "B"
                state.current_turn = turn
                self.assertEqual("C", current_turn_controller(state, "B"))
                state.game_over = True
                self.assertIsNone(current_turn_controller(state, "B"))
                state.game_over = False

    def test_overlapping_plain_and_compensating_grants_preserve_order_and_sources(self):
        from quorune.compensated_turn_control import (
            PENDING_GRANTS, TurnControlGrant, pending_grants_with_control,
        )

        older = TurnControlGrant("C", "public-spell")
        plain = TurnControlGrant("D")
        self.assertEqual((), pending_grants_with_control({}, plain))
        first = pending_grants_with_control({"next_turn_controlled_by": "A"}, older)
        self.assertEqual((TurnControlGrant("A"), older), first)
        stats = {PENDING_GRANTS: [grant.to_dict() for grant in first]}
        self.assertEqual((*first, plain), pending_grants_with_control(stats, plain))
        self.assertEqual([grant.to_dict() for grant in first], stats[PENDING_GRANTS])
        with self.assertRaises(ValueError):
            pending_grants_with_control(dict(stats, next_turn_controlled_by="B"), plain)
        with self.assertRaises(ValueError):
            pending_grants_with_control({PENDING_GRANTS: []}, plain)

    def test_controller_sees_in_game_only_and_keeps_independent_outside_access(self):
        from dataclasses import replace
        from quorune.projection import StateProjector
        from quorune.rules.activated_companion import ROLE_FIELD

        game, private = self.plain_overlap("C")
        view = StateProjector(self.db, game.state)
        hidden = replace(game.state.cards[private.object_id], zone="outside", known_to=[], revealed_to=[])
        self.assertTrue(view._card_visible(game.state.cards[private.object_id], "pilot:C"))
        self.assertTrue(view._card_visible(hidden, "pilot:B"))
        self.assertFalse(view._card_visible(hidden, "pilot:C"))
        self.assertFalse(view._card_visible(hidden, "pilot:A"))
        self.assertFalse(view._card_visible(hidden, "spectator"))
        for field in ("known_to", "revealed_to"):
            with self.subTest(field=field):
                disclosed = replace(hidden, owner="D", **{field: ["B"]})
                self.assertTrue(view._card_visible(disclosed, "pilot:B"))
                self.assertFalse(view._card_visible(disclosed, "pilot:C"))
                self.assertTrue(view._card_visible(replace(hidden, **{field: ["C"]}), "pilot:C"))
        game.state.players["B"].stats[ROLE_FIELD] = {
            "used": False, "object_id": hidden.object_id, "ref": hidden.ref,
            "outside_identity": hidden.logical_object_id,
        }
        self.assertTrue(view._card_visible(hidden, "spectator"))
        self.assertTrue(view._card_visible(hidden, "pilot:C"))
        self.assertFalse(view._card_visible(replace(hidden, face_down=True), "pilot:C"))

    def test_revalidation_narrows_own_priority_and_reissues_only_current_roles(self):
        from quorune.compensated_turn_control import ACTIVE_GRANTS, TurnControlGrant
        from quorune.permissions import PermissionDenied

        game, private = self.plain_overlap("B")
        manager = game.engine.permissions
        prior = manager.capability_for("pilot:B")
        game.state.players["B"].stats[ACTIVE_GRANTS].append(TurnControlGrant("D").to_dict())
        before = authoritative_state_hash(game.state)
        self.assertIsNone(manager.capability_for("pilot:B"))
        with self.assertRaises(PermissionDenied):
            manager.authorize(token=prior.token, principal="pilot:B", action="pass", payload={})
        self.assertFalse(prior.consumed)
        self.assertEqual(before, authoritative_state_hash(game.state))
        manager.reissue_pending()
        self.assertEqual(["concede"], manager.capability_for("pilot:B").allowed_actions)
        delegated = manager.capability_for("pilot:D")
        self.assertEqual("B", delegated.actor)
        self.assertIn("pass", delegated.allowed_actions)
        self.assertNotIn("concede", delegated.allowed_actions)
        self.assert_private_view(game, "D", visible=(private,))
        game.state.players["B"].stats[ACTIVE_GRANTS].pop()
        self.assertIsNone(manager.capability_for("pilot:D"))
        self.assert_private_view(game, "D", hidden=(private,))
        manager.reissue_pending()
        self.assertIn("pass", manager.capability_for("pilot:B").allowed_actions)

    def test_simultaneous_own_and_controlled_responses_survive_reissue(self):
        game, _ = self.plain_overlap("C")
        manager = game.engine.permissions
        manager.invalidate_current()
        decision = manager.issue(
            kind="semantic.choice", role="pilot", actors=["C", "B", "D"],
            allowed_actions=["choose"], simultaneous=True,
        )
        self.assertEqual(["C", "B", "D"], [cap.actor for cap in manager.pending_capabilities()])
        self.assertIsNone(manager.capability_for("pilot:B"))
        for actor, principal in (("C", "pilot:C"), ("B", "pilot:C"), ("D", "pilot:D")):
            cap = manager.capability_for(principal)
            self.assertEqual(actor, cap.actor)
            self.assertFalse(manager.decision_complete())
            command = manager.authorize(
                token=cap.token, principal=principal, action="choose", payload={"choice": actor},
            )
            manager.record_response(command)
            manager.reissue_pending()
            self.assertNotIn(actor, [pending.actor for pending in manager.pending_capabilities()])
        self.assertTrue(manager.decision_complete())
        self.assertEqual({"C": "C", "B": "B", "D": "D"},
                         {seat: row["choice"] for seat, row in decision.responses.items()})
