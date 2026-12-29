"""Real-engine E2E catalog-action suite for begin-combat random-opponent forced attack.

Primary card:
- Raving Dead (30e5d70e-6547-483a-a4ab-4c2eed296543)
  * Deathtouch
  * At the beginning of combat on your turn, choose an opponent at random.
    This creature attacks that player this combat if able.
  * Whenever this creature deals combat damage to a player, that player loses
    half their life, rounded down.

Reuses existing trusted capabilities with zero new capabilities:
- ``trigger.begin_combat.ruhan_random_opponent_must_attack``
- ``life.loss.half_current_player``
"""

from __future__ import annotations

from copy import deepcopy
import unittest

from inherited_composition_fixture import InheritedNativeFixture
from mechanic_suite_support import (
    active_card_db_path,
    assert_replay_hash_match,
    assert_rollback_unchanged,
    assert_sentinel_hidden,
    find_legal_action,
    make_unique_sentinel,
    require_catalog_card,
)
from quorune.carddb import CardDatabase
from quorune.card_programs import compile_card_program
from quorune.declaration_requirement_runtime import typed_attacker_requirements
from quorune.deck import DeckDefinition, DeckEntry
from quorune.errors import GameRuleError
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import (
    CapabilityRegistry,
    load_default_capability_registry,
    read_capability_registry_document,
)
from quorune.semantic_runtime.static_control_04_runtime import (
    RUHAN_CAPABILITY,
    RUHAN_EVENT,
    RUHAN_OP,
    RUHAN_STATS_KEY,
    choose_ruhan_opponent_at_random,
)
from quorune.turn_step_owner import TURN_STEPS
from common import ROOT


RAVING_DEAD_NAME = "Raving Dead"
RAVING_DEAD_ORACLE_ID = "30e5d70e-6547-483a-a4ab-4c2eed296543"
BEGIN_COMBAT_TEMPLATE = "begin-combat-random-opponent-must-attack-v1"
HALF_LIFE_CAPABILITY = "life.loss.half_current_player"


class BeginCombatRandomOpponentAttackE2ETests(InheritedNativeFixture, unittest.TestCase):
    register_fixture_cards_on_add = True

    @classmethod
    def setUpClass(cls) -> None:
        cls.db_path = active_card_db_path()
        cls.registry = load_default_capability_registry()
        cls.db = CardDatabase(cls.db_path)
        cls.deck = DeckDefinition(
            "Begin Combat Random Opponent Attack E2E",
            [
                DeckEntry("Isamaru, Hound of Konda", 1, "commander"),
                DeckEntry("Swamp", 30),
            ],
            ["Isamaru, Hound of Konda"],
        )

    @classmethod
    def tearDownClass(cls) -> None:
        cls.db.close()

    def _grant_main_priority(self, game, seat: str, *, mana: dict[str, int] | None = None) -> dict:
        engine = game.engine
        engine.permissions.invalidate_current()
        engine.state.pending_decision = None
        engine.state.started = True
        engine.state.active_player = seat
        engine.state.phase = "precombat_main"
        engine.state.step = "main"
        engine.state.phase_index = TURN_STEPS.index(("precombat_main", "main"))
        engine.state.priority_passes = []
        if mana is not None:
            player = engine.state.players[seat]
            for color in ("W", "U", "B", "R", "G", "C"):
                player.mana_pool[color] = 0
            player.mana_pool.update(mana)
        engine._grant_priority(seat)
        engine.pump()
        return game.packet(f"pilot:{seat}", full=True)

    def _add_hidden_sentinel(self, game, seat: str, slug: str, tag: str) -> str:
        sentinel_ref = make_unique_sentinel(slug, tag)
        card = self.add(game.engine, "Swamp", seat=seat, zone="hand", ref=sentinel_ref)
        card.known_to = [seat]
        card.revealed_to = []
        return sentinel_ref

    def _assert_sentinel_private(self, game, owner: str, sentinel_ref: str) -> None:
        opponents = [f"pilot:{seat}" for seat in game.engine.seats if seat != owner]
        assert_sentinel_hidden(self, game, sentinel_ref, (*opponents, "spectator"))

    def _assert_replay_hash(self, game) -> None:
        reloaded = assert_replay_hash_match(self, self, game)
        self.assertEqual(
            authoritative_state_hash(self.replay(reloaded, load=True).state),
            authoritative_state_hash(game.state),
        )

    def _cast_from_hand_legal_action(self, game, seat: str, card_ref: str):
        packet = game.packet(f"pilot:{seat}", full=True)
        action = find_legal_action(
            packet,
            predicate=lambda row: row.get("action") == "cast" and row.get("card") == card_ref,
        )
        self.assertIsNotNone(action, f"Expected legal cast action for {card_ref!r}")
        res = game.act(f"pilot:{seat}", {"action_id": action["id"], "pay": "auto"})
        self.assertTrue(res.ok, res.summary)
        return action

    def _resolve_stack(self, game, *, max_steps: int = 40) -> None:
        for _ in range(max_steps):
            if not game.state.stack:
                return
            principals = list(game.pending_principals())
            self.assertTrue(principals, "Stack non-empty with no pending principals")
            res = game.act(principals[0], {"a": "pass"})
            self.assertTrue(res.ok, res.summary)
        self.fail("Stack did not empty within max_steps")

    def _advance_until(self, game, predicate, *, max_steps: int = 400) -> None:
        for _ in range(max_steps):
            if predicate(game):
                return
            principals = list(game.pending_principals())
            self.assertTrue(principals, "Game stalled with no pending principals")
            principal = principals[0]
            packet = game.packet(principal, full=True)
            decision = packet.get("decision") or {}
            kind = decision.get("kind")
            if kind == "priority":
                res = game.act(principal, {"a": "pass"})
                self.assertTrue(res.ok, res.summary)
            elif kind == "cleanup.discard":
                ctx = decision.get("ctx") or {}
                hand = list(ctx.get("hand") or ())
                count = int(ctx.get("count") or 1)
                res = game.act(principal, {"a": "discard", "cards": [row["id"] for row in hand[:count]]})
                self.assertTrue(res.ok, res.summary)
            elif kind in ("declare_attackers", "combat.attackers"):
                res = game.act(principal, {"action_id": "attack", "attackers": {}})
                self.assertTrue(res.ok, res.summary)
            elif kind in ("declare_blockers", "combat.blockers"):
                res = game.act(principal, {"action_id": "block", "blocks": {}})
                self.assertTrue(res.ok, res.summary)
            else:
                self.fail(f"Unexpected decision while advancing: {kind!r} ({decision!r})")
        self.fail("Did not reach target state within max_steps")

    def test_raving_dead_compiles_exact_all_profiles_and_fails_closed(self) -> None:
        record = require_catalog_card(self, self.db, RAVING_DEAD_NAME)
        self.assertEqual(record.oracle_id, RAVING_DEAD_ORACLE_ID)

        for profile in ("traditional", "commander_duel", "commander_review"):
            with self.subTest(profile=profile):
                ir = compile_oracle_card(
                    record,
                    capability_registry=self.registry,
                    capability_profile=profile,
                )
                self.assertEqual(ir.status, "exact", ir.material_residuals)
                self.assertEqual(ir.material_residuals, ())
                nodes = {node.node_id: node for node in ir.faces[0].nodes}
                self.assertTrue(nodes["front:n1"].lowerable)
                self.assertTrue(nodes["front:n2"].exact)
                self.assertTrue(nodes["front:n2"].lowerable)
                self.assertEqual(nodes["front:n2"].event, "step.begin")
                self.assertEqual(nodes["front:n2"].template_id, BEGIN_COMBAT_TEMPLATE)
                self.assertEqual(nodes["front:n2"].effects[0]["op"], RUHAN_OP)
                self.assertIn(RUHAN_CAPABILITY, nodes["front:n2"].capability_dependencies)
                self.assertTrue(nodes["front:n3"].exact)
                self.assertIn(HALF_LIFE_CAPABILITY, nodes["front:n3"].capability_dependencies)

        program = compile_card_program(
            self.db,
            record,
            capability_registry=self.registry,
            capability_profile="commander_review",
            trust_level="trusted",
        )
        self.assertEqual(program.residuals, ())
        self.assertTrue(program.trust_closure["trusted"])
        self.assertEqual(program.trust_closure["blockers"], [])

        # Altered wording must fail closed (never silently accepted).
        for mutated in (
            record.oracle_text.replace("This creature attacks", "This creature may attack"),
            record.oracle_text.replace("that player this combat if able", "that player or a planeswalker they control this combat if able"),
            record.oracle_text.replace("choose an opponent at random", "choose target opponent"),
            record.oracle_text.replace("this combat if able.", "this combat if able. Draw a card."),
        ):
            with self.subTest(mutated=mutated):
                mutated_record = deepcopy(record)
                object.__setattr__(mutated_record, "oracle_text", mutated)
                ir = compile_oracle_card(
                    mutated_record,
                    capability_registry=self.registry,
                    capability_profile="commander_review",
                )
                self.assertNotEqual(ir.status, "exact")

        # Capability withdrawal must fail closed.
        raw_registry = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        changed = deepcopy(raw_registry)
        next(row for row in changed["capabilities"] if row["id"] == RUHAN_CAPABILITY).update(
            status="blocked",
            blockers=["withdrawn for negative test"],
        )
        withdrawn_ir = compile_oracle_card(
            record,
            capability_registry=CapabilityRegistry(changed),
            capability_profile="commander_review",
        )
        self.assertNotEqual(withdrawn_ir.status, "exact")

    def test_raving_dead_cast_timing_privacy_and_summoning_sickness(self) -> None:
        require_catalog_card(self, self.db, RAVING_DEAD_NAME)
        game = self.session(922801)
        rd_ref = make_unique_sentinel("raving-dead", "a-hand")
        b_sentinel = self._add_hidden_sentinel(game, "B", "raving-dead", "b-hand")
        raving_dead = self.add(game.engine, RAVING_DEAD_NAME, seat="A", zone="hand", ref=rd_ref)

        # Negative timing control: creature without flash cannot be cast on B's turn.
        self._grant_main_priority(game, "B", mana={"C": 4, "B": 1})
        self.assertIsNone(
            find_legal_action(
                game.packet("pilot:A", full=True),
                predicate=lambda row: row.get("action") == "cast" and row.get("card") == rd_ref,
            )
        )
        assert_rollback_unchanged(
            self,
            game,
            lambda: game.act("pilot:A", {"a": "cast", "card": rd_ref, "auto_pay": True}),
        )
        self._assert_sentinel_private(game, "A", rd_ref)
        self._assert_sentinel_private(game, "B", b_sentinel)

        # Cast real printed Raving Dead via legal["actions"] on A's main phase.
        self._grant_main_priority(game, "A", mana={"C": 4, "B": 1})
        self._cast_from_hand_legal_action(game, "A", rd_ref)
        self._resolve_stack(game)
        self.assertEqual(game.state.cards[raving_dead.object_id].zone, "battlefield")
        self.assertEqual(game.state.cards[raving_dead.object_id].controller, "A")

        # Advance to beginning_combat on the same turn it entered: trigger fires,
        # chooses an opponent, but summoning sickness waives forced attack so
        # combat skips straight past declare_attackers without forcing an attack.
        cast_turn = game.state.turn_sequence
        self._advance_until(
            game,
            lambda g: g.state.phase == "combat" and g.state.step == "beginning_combat" and bool(g.state.stack),
        )
        self._resolve_stack(game)
        riders = game.state.players["A"].stats.get(RUHAN_STATS_KEY) or []
        self.assertEqual(len(riders), 1)
        self.assertIn(riders[0]["chosen_opponent"], ("B", "C", "D"))
        self.assertNotEqual(riders[0]["chosen_opponent"], "A")

        # On the same turn (no haste), no declare_attackers decision is issued for
        # the summoning-sick creature; combat reaches postcombat_main untapped.
        self._advance_until(
            game,
            lambda g: (
                g.state.turn_sequence == cast_turn
                and g.state.phase == "postcombat_main"
                and g.state.step == "main"
            ),
            max_steps=80,
        )
        self.assertFalse(game.state.cards[raving_dead.object_id].tapped)
        self.assertIsNone(game.state.cards[raving_dead.object_id].attacking)
        self._assert_sentinel_private(game, "B", b_sentinel)
        self._assert_replay_hash(game)

    def test_raving_dead_live_begin_combat_forced_attack_and_half_life(self) -> None:
        require_catalog_card(self, self.db, RAVING_DEAD_NAME)
        game = self.session(922802)
        rd_ref = make_unique_sentinel("raving-dead", "combat")
        b_sentinel = self._add_hidden_sentinel(game, "B", "raving-dead", "priv-b")
        raving_dead = self.add(game.engine, RAVING_DEAD_NAME, seat="A", zone="hand", ref=rd_ref)

        # Cast Raving Dead through unmodified legal actions.
        self._grant_main_priority(game, "A", mana={"C": 4, "B": 1})
        self._cast_from_hand_legal_action(game, "A", rd_ref)
        self._resolve_stack(game)
        self.assertEqual(game.state.cards[raving_dead.object_id].zone, "battlefield")

        # Advance cleanly to A's next precombat main phase so summoning sickness clears naturally.
        start_turn = game.state.turn_sequence
        self._advance_until(
            game,
            lambda g: (
                g.state.turn_sequence > start_turn
                and g.state.active_player == "A"
                and g.state.phase == "precombat_main"
                and g.state.step == "main"
            ),
            max_steps=800,
        )

        # Official ruling check: opponent at 17 life takes 2 combat damage -> 15,
        # then loses floor(15 / 2) = 7 life -> ends at 8 life.
        for opp in ("B", "C", "D"):
            game.state.players[opp].life = 17

        # Advance to beginning_combat and verify the live step.begin trigger queues.
        self._advance_until(
            game,
            lambda g: g.state.phase == "combat" and g.state.step == "beginning_combat" and bool(g.state.stack),
        )
        trigger_names = [item.label for item in game.state.stack]
        self.assertTrue(any(RAVING_DEAD_NAME in label for label in trigger_names), trigger_names)
        event_cursor = len(game.state.events)
        self._resolve_stack(game)

        new_events = [ev for ev in game.state.events[event_cursor:] if ev.code == RUHAN_EVENT]
        self.assertEqual(len(new_events), 1)
        chosen = new_events[0].details["chosen_opponent"]
        self.assertIn(chosen, ("B", "C", "D"))
        self.assertNotEqual(chosen, "A")
        self.assertIn(RAVING_DEAD_NAME, new_events[0].summary)

        riders = game.state.players["A"].stats[RUHAN_STATS_KEY]
        self.assertEqual(riders[-1]["chosen_opponent"], chosen)
        self.assertEqual(riders[-1]["source_logical_object_id"], raving_dead.logical_object_id)

        # Advance to declare_attackers and verify the forced-attack requirement.
        self._advance_until(
            game,
            lambda g: (g.packet("pilot:A", full=True).get("decision") or {}).get("kind")
            in ("declare_attackers", "combat.attackers"),
        )
        decision = game.packet("pilot:A", full=True).get("decision") or {}
        reqs = ((decision.get("ctx") or {}).get("declaration_constraints") or {}).get("requirements") or []
        self.assertTrue(
            any(
                row.get("kind") == "choose_option"
                and row.get("variable") == rd_ref
                and row.get("option") == chosen
                for row in reqs
            ),
            reqs,
        )

        # Negative rollback controls: skipping attack or attacking a different opponent is rejected.
        wrong_opp = next(seat for seat in ("B", "C", "D") if seat != chosen)
        assert_rollback_unchanged(
            self,
            game,
            lambda: game.act("pilot:A", {"action_id": "attack", "attackers": {}}),
        )
        assert_rollback_unchanged(
            self,
            game,
            lambda: game.act("pilot:A", {"action_id": "attack", "attackers": {rd_ref: wrong_opp}}),
        )

        # Positive forced attack against the chosen opponent.
        res = game.act("pilot:A", {"action_id": "attack", "attackers": {rd_ref: chosen}})
        self.assertTrue(res.ok, res.summary)

        # Let blockers be declined, combat damage deal, and half-life trigger resolve.
        self._advance_until(
            game,
            lambda g: g.state.phase == "postcombat_main" and g.state.step == "main",
            max_steps=120,
        )
        self.assertEqual(game.state.players[chosen].life, 8)
        for opp in ("B", "C", "D"):
            if opp != chosen:
                self.assertEqual(game.state.players[opp].life, 17)

        self._assert_sentinel_private(game, "B", b_sentinel)
        self._assert_replay_hash(game)

    def test_random_opponent_selection_variation_identity_and_departure(self) -> None:
        require_catalog_card(self, self.db, RAVING_DEAD_NAME)
        picked: set[str] = set()
        for seed in range(922810, 922840):
            game = self.session(seed)
            choice = choose_ruhan_opponent_at_random(
                game.engine,
                "A",
                source_object_id="obj_rd_sample",
                turn_sequence=2,
                combat_index=1,
            )
            self.assertIn(choice, ("B", "C", "D"))
            picked.add(choice)
        self.assertGreater(len(picked), 1, "Expected seed variation across random opponent choices")

        # Verify CR 400.7 logical_object_id mismatch, stale turn, and departed opponent suppression.
        game = self.session(922850)
        rd_card = self.add(game.engine, RAVING_DEAD_NAME, seat="A", zone="battlefield", ref="rd-check")
        game.state.phase = "combat"
        game.state.turn_sequence = 3
        game.state.players["A"].stats[RUHAN_STATS_KEY] = [
            {
                "source_object_id": rd_card.object_id,
                "source_logical_object_id": "stale-logical-id",
                "source_ref": rd_card.ref,
                "controller": "A",
                "chosen_opponent": "B",
                "must_attack_player_only": True,
                "turn_sequence": 3,
                "combat_index": 1,
                "active": True,
                "ended_reason": None,
            }
        ]
        self.assertEqual(
            typed_attacker_requirements(
                game.engine, rd_card, active_seats=game.engine.active_seats, error_type=GameRuleError
            ),
            [],
        )

        # Matching logical ID emits requirement while opponent is active, then drops on departure.
        game.state.players["A"].stats[RUHAN_STATS_KEY][0]["source_logical_object_id"] = rd_card.logical_object_id
        reqs = typed_attacker_requirements(
            game.engine, rd_card, active_seats=game.engine.active_seats, error_type=GameRuleError
        )
        self.assertEqual(len(reqs), 1)
        self.assertEqual(reqs[0].option, "B")

        # Stale turn suppresses requirement.
        game.state.turn_sequence = 4
        self.assertEqual(
            typed_attacker_requirements(
                game.engine, rd_card, active_seats=game.engine.active_seats, error_type=GameRuleError
            ),
            [],
        )
        game.state.turn_sequence = 3

        # Departed opponent suppresses requirement.
        game.state.players["B"].in_game = False
        self.assertEqual(
            typed_attacker_requirements(
                game.engine, rd_card, active_seats=game.engine.active_seats, error_type=GameRuleError
            ),
            [],
        )


if __name__ == "__main__":
    unittest.main()
