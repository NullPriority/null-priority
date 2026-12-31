"""Real-engine E2E catalog-action suite for Wave 11 Packet 1 (end-step life & control).

Target cards (both compile ``status=exact`` with 0 material residuals across
``commander_review``, ``commander_duel``, and ``traditional``):
- Gollum, Obsessed Stalker (95d59a06-5144-4da3-8a9c-846b087975b9)
  * ``front:n1`` (Skulk): exact, lowerable=True, tested live in combat below.
  * ``front:n2`` (end-step life loss equal to life gained this turn per opponent
    dealt combat damage this game by a creature named Gollum, Obsessed Stalker):
    exact, lowerable=True, reusing ``trigger.effect.fixed_event``,
    ``trigger.placement.apnap``, and ``life.change.effect``.
- Witch Hunt (e86bd38f-7804-449d-af29-21e96a56ab30)
  * ``front:n1`` (Players can't gain life.): exact, lowerable=True, tested live
    with Revitalize below (CR 119.7, ruling 73495).
  * ``front:n2`` (upkeep: deals 4 damage to controller): exact, lowerable=True,
    tested live across upkeep transition below.
  * ``front:n3`` (end-step: target opponent chosen at random gains control of
    this enchantment): exact, lowerable=True, tested live across end step below.
"""

from __future__ import annotations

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
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.end_step_combat_name_life_loss import (
    DEPENDENCIES as END_STEP_COMBAT_NAME_LIFE_LOSS_DEPS,
    STATS_KEY as COMBAT_DAMAGE_SOURCE_NAMES_KEY,
)
from quorune.turn_step_owner import TURN_STEPS


GOLLUM_NAME = "Gollum, Obsessed Stalker"
GOLLUM_ORACLE_ID = "95d59a06-5144-4da3-8a9c-846b087975b9"
WITCH_HUNT_NAME = "Witch Hunt"
WITCH_HUNT_ORACLE_ID = "e86bd38f-7804-449d-af29-21e96a56ab30"


class EndStepLifeAndControlE2ETests(InheritedNativeFixture, unittest.TestCase):
    register_fixture_cards_on_add = True

    @classmethod
    def setUpClass(cls) -> None:
        cls.db_path = active_card_db_path()
        cls.registry = load_default_capability_registry()
        cls.db = CardDatabase(cls.db_path)
        cls.deck = DeckDefinition(
            "End Step Life and Control E2E",
            [
                DeckEntry("Isamaru, Hound of Konda", 1, "commander"),
                DeckEntry("Plains", 30),
            ],
            ["Isamaru, Hound of Konda"],
        )

    @classmethod
    def tearDownClass(cls) -> None:
        cls.db.close()

    def _compile(self, name: str, expected_oracle_id: str):
        record = require_catalog_card(self, self.db, name)
        self.assertEqual(record.oracle_id, expected_oracle_id)
        ir = compile_oracle_card(
            record,
            capability_registry=self.registry,
            capability_profile="commander_review",
        )
        return record, ir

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

    def _advance_until(self, game, predicate, *, max_steps: int = 800) -> None:
        for _ in range(max_steps):
            if predicate(game):
                return
            principals = list(game.pending_principals())
            if not principals:
                self.fail("Game stalled with no pending principals")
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
                cards = [row["id"] for row in hand[:count]]
                res = game.act(principal, {"a": "discard", "cards": cards})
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

    def _resolve_stack(self, game, *, max_steps: int = 40) -> None:
        for _ in range(max_steps):
            if not game.state.stack:
                return
            principals = list(game.pending_principals())
            if not principals:
                self.fail("Stack non-empty with no pending principals")
            res = game.act(principals[0], {"a": "pass"})
            self.assertTrue(res.ok, res.summary)
        self.fail("Stack did not empty within max_steps")

    def _add_hidden_sentinel(self, game, seat: str, slug: str, tag: str) -> str:
        sentinel_ref = make_unique_sentinel(slug, tag)
        card = self.add(game.engine, "Plains", seat=seat, zone="hand", ref=sentinel_ref)
        card.known_to = [seat]
        card.revealed_to = []
        return sentinel_ref

    def _assert_replay_hash(self, game) -> None:
        reloaded = assert_replay_hash_match(self, self, game)
        self.assertEqual(
            authoritative_state_hash(self.replay(reloaded, load=True).state),
            authoritative_state_hash(game.state),
        )

    def _assert_sentinel_private(self, game, owner: str, sentinel_ref: str) -> None:
        opponents = [f"pilot:{seat}" for seat in game.engine.seats if seat != owner]
        assert_sentinel_hidden(self, game, sentinel_ref, (*opponents, "spectator"))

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

    def test_end_step_life_and_control_e2e_witch_hunt_compile_and_cast_privacy_timing(self) -> None:
        _, ir = self._compile(WITCH_HUNT_NAME, WITCH_HUNT_ORACLE_ID)
        self.assertEqual(ir.status, "exact")
        self.assertEqual(len(ir.material_residuals), 0)
        nodes = {node.node_id: node for node in ir.faces[0].nodes}
        self.assertTrue(nodes["front:n1"].exact)
        self.assertTrue(nodes["front:n1"].lowerable)
        self.assertIn("life.gain.prohibition.static", nodes["front:n1"].capability_dependencies)
        self.assertTrue(nodes["front:n2"].exact)
        self.assertTrue(nodes["front:n2"].lowerable)
        self.assertTrue(nodes["front:n3"].exact)
        self.assertTrue(nodes["front:n3"].lowerable)

        game = self.session(921101)
        wh_ref = make_unique_sentinel("witch-hunt", "a-hand")
        b_sentinel = self._add_hidden_sentinel(game, "B", "witch-hunt", "b-hand")
        witch_hunt = self.add(game.engine, WITCH_HUNT_NAME, seat="A", zone="hand", ref=wh_ref)

        # Negative timing control: enchantment without flash cannot be cast on B's turn.
        pkt_b_turn = self._grant_main_priority(game, "B", mana={"C": 4, "R": 1})
        self.assertIsNone(
            find_legal_action(
                game.packet("pilot:A", full=True),
                predicate=lambda row: row.get("action") == "cast" and row.get("card") == wh_ref,
            )
        )
        self.assertIsNotNone(pkt_b_turn.get("decision"))
        assert_rollback_unchanged(
            self,
            game,
            lambda: game.act(
                "pilot:A",
                {"a": "cast", "card": wh_ref, "auto_pay": True},
            ),
        )
        self._assert_sentinel_private(game, "A", wh_ref)
        self._assert_sentinel_private(game, "B", b_sentinel)

        # Cast Witch Hunt on A's main phase through unmodified legal actions.
        self._grant_main_priority(game, "A", mana={"C": 4, "R": 1})
        self._cast_from_hand_legal_action(game, "A", wh_ref)
        self._resolve_stack(game)
        self.assertEqual(game.state.cards[witch_hunt.object_id].zone, "battlefield")
        self.assertEqual(game.state.cards[witch_hunt.object_id].controller, "A")
        self._assert_sentinel_private(game, "B", b_sentinel)

        self._assert_replay_hash(game)

    def test_end_step_life_and_control_e2e_witch_hunt_cant_gain_life_and_upkeep_damage(self) -> None:
        self._compile(WITCH_HUNT_NAME, WITCH_HUNT_ORACLE_ID)
        require_catalog_card(self, self.db, "Revitalize")

        game = self.session(921102)
        b_sentinel = self._add_hidden_sentinel(game, "B", "witch-hunt-life", "b-hand")
        rev_before_ref = make_unique_sentinel("witch-hunt", "rev-before")
        rev_after_ref = make_unique_sentinel("witch-hunt", "rev-after")
        wh_ref = make_unique_sentinel("witch-hunt", "wh-hand")
        rev_before = self.add(game.engine, "Revitalize", seat="A", zone="hand", ref=rev_before_ref)
        rev_after = self.add(game.engine, "Revitalize", seat="A", zone="hand", ref=rev_after_ref)
        witch_hunt = self.add(game.engine, WITCH_HUNT_NAME, seat="A", zone="hand", ref=wh_ref)
        for idx in range(3):
            filler = self.add(game.engine, "Plains", seat="A", zone="library", ref=f"wh-lib-{idx}")
            filler.known_to = []
            filler.revealed_to = []

        # Positive control before Witch Hunt enters: Revitalize gains 3 life and draws 1 card.
        self._grant_main_priority(game, "A", mana={"C": 1, "W": 1})
        life_start = game.state.players["A"].life
        hand_before = len(game.state.players["A"].zones["hand"])
        self._cast_from_hand_legal_action(game, "A", rev_before_ref)
        self._resolve_stack(game)
        self.assertEqual(game.state.players["A"].life, life_start + 3)
        self.assertEqual(len(game.state.players["A"].zones["hand"]), hand_before)
        self.assertEqual(game.state.cards[rev_before.object_id].zone, "graveyard")

        # Cast Witch Hunt onto the battlefield via unmodified legal action.
        self._grant_main_priority(game, "A", mana={"C": 4, "R": 1})
        self._cast_from_hand_legal_action(game, "A", wh_ref)
        self._resolve_stack(game)
        self.assertEqual(game.state.cards[witch_hunt.object_id].zone, "battlefield")
        self._assert_sentinel_private(game, "B", b_sentinel)

        # Ruling 73495: Revitalize still resolves and draws a card, but life gain is blocked.
        self._grant_main_priority(game, "A", mana={"C": 1, "W": 1})
        life_with_wh = game.state.players["A"].life
        hand_with_wh = len(game.state.players["A"].zones["hand"])
        self._cast_from_hand_legal_action(game, "A", rev_after_ref)
        self._resolve_stack(game)
        self.assertEqual(game.state.players["A"].life, life_with_wh)
        self.assertEqual(len(game.state.players["A"].zones["hand"]), hand_with_wh)
        self.assertEqual(game.state.cards[rev_after.object_id].zone, "graveyard")

        # Advance to A's next upkeep; front:n2 deals 4 damage to controller A.
        initial_turn = game.state.turn_sequence
        self._advance_until(
            game,
            lambda g: (
                g.state.turn_sequence > initial_turn
                and g.state.active_player == "A"
                and g.state.step == "upkeep"
            ),
        )
        # Ensure upkeep trigger is placed on stack and resolve it.
        self._advance_until(
            game,
            lambda g: bool(g.state.stack) or g.state.players["A"].life == life_with_wh - 4,
            max_steps=30,
        )
        self._resolve_stack(game)
        self.assertEqual(game.state.players["A"].life, life_with_wh - 4)
        self._assert_sentinel_private(game, "B", b_sentinel)

        # Advance to A's end step; front:n3 chooses a random opponent and transfers control.
        wh_turn = game.state.turn_sequence
        self._advance_until(
            game,
            lambda g: (
                g.state.turn_sequence == wh_turn
                and g.state.active_player == "A"
                and g.state.step == "end_step"
                and (
                    any(item.source_object_id == witch_hunt.object_id for item in g.state.stack)
                    or g.state.cards[witch_hunt.object_id].controller != "A"
                )
            ),
            max_steps=80,
        )
        end_items = [item for item in game.state.stack if item.source_object_id == witch_hunt.object_id]
        if end_items:
            end_item = end_items[0]
            self.assertEqual(len(end_item.targets), 1)
            chosen_opp = end_item.targets[0]
            self.assertIn(chosen_opp, {"B", "C", "D"})
            self._resolve_stack(game)
            self.assertEqual(game.state.cards[witch_hunt.object_id].controller, chosen_opp)
        else:
            chosen_opp = game.state.cards[witch_hunt.object_id].controller
            self.assertIn(chosen_opp, {"B", "C", "D"})
        self._assert_sentinel_private(game, "B", b_sentinel)

        self._assert_replay_hash(game)

    def test_end_step_life_and_control_e2e_gollum_compile_cast_skulk_and_combat_damage(self) -> None:
        record, ir = self._compile(GOLLUM_NAME, GOLLUM_ORACLE_ID)
        require_catalog_card(self, self.db, "Grizzly Bears")
        require_catalog_card(self, self.db, "Llanowar Elves")
        require_catalog_card(self, self.db, "Revitalize")
        for profile in ("commander_review", "commander_duel", "traditional"):
            profile_ir = compile_oracle_card(
                record,
                capability_registry=self.registry,
                capability_profile=profile,
            )
            self.assertEqual(profile_ir.status, "exact", profile)
            self.assertEqual(len(profile_ir.material_residuals), 0, profile)
        self.assertEqual(ir.status, "exact")
        self.assertEqual(len(ir.material_residuals), 0)
        nodes = {node.node_id: node for node in ir.faces[0].nodes}
        self.assertTrue(nodes["front:n1"].exact)
        self.assertTrue(nodes["front:n1"].lowerable)
        self.assertIn("combat.block.skulk", nodes["front:n1"].capability_dependencies)
        self.assertTrue(nodes["front:n2"].exact)
        self.assertTrue(nodes["front:n2"].lowerable)
        for dep in END_STEP_COMBAT_NAME_LIFE_LOSS_DEPS:
            self.assertIn(dep, nodes["front:n2"].capability_dependencies)

        game = self.session(921103)
        gollum_ref = make_unique_sentinel("gollum", "a-hand")
        rev_ref = make_unique_sentinel("gollum", "a-revitalize")
        b_sentinel = self._add_hidden_sentinel(game, "B", "gollum", "b-hand")
        gollum = self.add(game.engine, GOLLUM_NAME, seat="A", zone="hand", ref=gollum_ref)
        revitalize = self.add(game.engine, "Revitalize", seat="A", zone="hand", ref=rev_ref)
        bear = self.add(game.engine, "Grizzly Bears", seat="B", zone="battlefield", ref="b-grizzly-2-2")
        bear.acquired_control_turn_count = -1
        # Give B a 1/1 as well so combat.blockers opens and exposes real legal_blocks for both.
        elf = self.add(game.engine, "Llanowar Elves", seat="B", zone="battlefield", ref="b-llanowar-1-1")
        elf.acquired_control_turn_count = -1
        for idx in range(2):
            filler = self.add(game.engine, "Plains", seat="A", zone="library", ref=f"gollum-lib-{idx}")
            filler.known_to = []
            filler.revealed_to = []

        # Negative timing control: creature without flash cannot be cast on B's turn.
        self._grant_main_priority(game, "B", mana={"C": 1, "B": 1})
        self.assertIsNone(
            find_legal_action(
                game.packet("pilot:A", full=True),
                predicate=lambda row: row.get("action") == "cast" and row.get("card") == gollum_ref,
            )
        )
        assert_rollback_unchanged(
            self,
            game,
            lambda: game.act("pilot:A", {"a": "cast", "card": gollum_ref, "auto_pay": True}),
        )
        self._assert_sentinel_private(game, "A", gollum_ref)
        self._assert_sentinel_private(game, "B", b_sentinel)

        # Cast Gollum on A's main phase via unmodified legal action.
        self._grant_main_priority(game, "A", mana={"C": 1, "B": 1})
        self._cast_from_hand_legal_action(game, "A", gollum_ref)
        self._resolve_stack(game)
        self.assertEqual(game.state.cards[gollum.object_id].zone, "battlefield")
        self.assertEqual(game.state.cards[gollum.object_id].controller, "A")
        self._assert_sentinel_private(game, "B", b_sentinel)

        # Clear summoning sickness for the attack step.
        gollum_live = game.state.cards[gollum.object_id]
        gollum_live.acquired_control_turn_count = -1
        b_life_before = game.state.players["B"].life
        c_life_before = game.state.players["C"].life
        d_life_before = game.state.players["D"].life

        self._advance_until(
            game,
            lambda g: (
                g.state.active_player == "A"
                and g.state.step == "declare_attackers"
                and list(g.pending_principals()) == ["pilot:A"]
            ),
        )
        atk_res = game.act(
            "pilot:A",
            {"action_id": "attack", "attackers": {gollum_live.ref: "B"}},
        )
        self.assertTrue(atk_res.ok, atk_res.summary)

        # Wait for B's combat.blockers decision window.
        self._advance_until(
            game,
            lambda g: (
                g.state.pending_decision is not None
                and g.state.pending_decision.kind == "combat.blockers"
                and list(g.pending_principals()) == ["pilot:B"]
            ),
        )
        pkt_b = game.packet("pilot:B", full=True)
        legal_blocks = (pkt_b.get("decision") or {}).get("ctx", {}).get("legal_blocks") or {}
        # Skulk negative control: 2/2 Grizzly Bears CANNOT legally block 1/1 Gollum,
        # while 1/1 Llanowar Elves CAN legally block 1/1 Gollum.
        self.assertNotIn(gollum_live.ref, legal_blocks.get(bear.ref, ()))
        self.assertIn(gollum_live.ref, legal_blocks.get(elf.ref, ()))
        block_action = find_legal_action(pkt_b, action_id="block") or find_legal_action(
            pkt_b, predicate=lambda row: row.get("action") == "block" or "block" in str(row.get("id") or "")
        )
        block_action_id = block_action["id"] if block_action is not None else "block"
        assert_rollback_unchanged(
            self,
            game,
            lambda: game.act(
                "pilot:B",
                {"action_id": block_action_id, "blocks": {bear.ref: gollum_live.ref}},
            ),
        )
        # Declare no blockers so Gollum deals 1 combat damage to B.
        blk_res = game.act("pilot:B", {"action_id": block_action_id, "blocks": {}})
        self.assertTrue(blk_res.ok, blk_res.summary)
        self._advance_until(
            game,
            lambda g: g.state.step != "combat_damage" and g.state.players["B"].life == b_life_before - 1,
            max_steps=40,
        )
        self.assertEqual(game.state.players["B"].life, b_life_before - 1)
        self.assertIn(
            GOLLUM_NAME,
            game.state.players["B"].stats.get(COMBAT_DAMAGE_SOURCE_NAMES_KEY, ()),
        )
        self.assertNotIn(
            GOLLUM_NAME,
            game.state.players["C"].stats.get(COMBAT_DAMAGE_SOURCE_NAMES_KEY, ()),
        )
        self.assertNotIn(
            GOLLUM_NAME,
            game.state.players["D"].stats.get(COMBAT_DAMAGE_SOURCE_NAMES_KEY, ()),
        )
        self._assert_sentinel_private(game, "B", b_sentinel)

        # Gain 3 life via unmodified legal action (Revitalize) before A's end step.
        self._advance_until(
            game,
            lambda g: g.state.active_player == "A" and g.state.phase == "postcombat_main",
            max_steps=40,
        )
        a_life_before_rev = game.state.players["A"].life
        game.state.players["A"].mana_pool.update({"C": 1, "W": 1})
        game.engine.permissions.invalidate_current()
        game.engine._grant_priority("A")
        game.engine.pump()
        self._cast_from_hand_legal_action(game, "A", rev_ref)
        self._resolve_stack(game)
        self.assertEqual(game.state.cards[revitalize.object_id].zone, "graveyard")
        self.assertEqual(game.state.players["A"].life, a_life_before_rev + 3)

        # Advance to A's end step; front:n2 resolves and ONLY B loses 3 life.
        damage_turn = game.state.turn_sequence
        self._advance_until(
            game,
            lambda g: (
                g.state.turn_sequence == damage_turn
                and g.state.active_player == "A"
                and g.state.step == "end_step"
                and (
                    any(item.source_object_id == gollum.object_id for item in g.state.stack)
                    or g.state.players["B"].life == b_life_before - 4
                )
            ),
            max_steps=80,
        )
        self._resolve_stack(game)
        self.assertEqual(game.state.players["B"].life, b_life_before - 4)
        self.assertEqual(game.state.players["C"].life, c_life_before)
        self.assertEqual(game.state.players["D"].life, d_life_before)
        self._assert_sentinel_private(game, "B", b_sentinel)

        self._assert_replay_hash(game)

    def test_end_step_life_and_control_e2e_gollum_skulk_equal_power_can_block(self) -> None:
        self._compile(GOLLUM_NAME, GOLLUM_ORACLE_ID)
        require_catalog_card(self, self.db, "Llanowar Elves")
        require_catalog_card(self, self.db, "Revitalize")

        game = self.session(921104)
        gollum_ref = make_unique_sentinel("gollum-eq", "a-bf")
        rev_ref = make_unique_sentinel("gollum-eq", "a-revitalize")
        b_sentinel = self._add_hidden_sentinel(game, "B", "gollum-eq", "b-hand")
        gollum = self.add(game.engine, GOLLUM_NAME, seat="A", zone="battlefield", ref=gollum_ref)
        gollum.acquired_control_turn_count = -1
        self.add(game.engine, "Revitalize", seat="A", zone="hand", ref=rev_ref)
        elf = self.add(game.engine, "Llanowar Elves", seat="B", zone="battlefield", ref="b-llanowar-1-1")
        elf.acquired_control_turn_count = -1
        for idx in range(2):
            filler = self.add(game.engine, "Plains", seat="A", zone="library", ref=f"gollum-eq-lib-{idx}")
            filler.known_to = []
            filler.revealed_to = []

        self._grant_main_priority(game, "A")
        b_life_before = game.state.players["B"].life
        self._advance_until(
            game,
            lambda g: (
                g.state.active_player == "A"
                and g.state.step == "declare_attackers"
                and list(g.pending_principals()) == ["pilot:A"]
            ),
        )
        atk_res = game.act(
            "pilot:A",
            {"action_id": "attack", "attackers": {gollum.ref: "B"}},
        )
        self.assertTrue(atk_res.ok, atk_res.summary)

        self._advance_until(
            game,
            lambda g: (
                g.state.pending_decision is not None
                and g.state.pending_decision.kind == "combat.blockers"
                and list(g.pending_principals()) == ["pilot:B"]
            ),
        )
        pkt_b = game.packet("pilot:B", full=True)
        legal_blocks = (pkt_b.get("decision") or {}).get("ctx", {}).get("legal_blocks") or {}
        # Equal power (1/1 vs 1/1) IS legal to block a Skulk creature.
        self.assertIn(gollum.ref, legal_blocks.get(elf.ref, ()))
        block_action = find_legal_action(pkt_b, action_id="block") or find_legal_action(
            pkt_b, predicate=lambda row: row.get("action") == "block" or "block" in str(row.get("id") or "")
        )
        block_action_id = block_action["id"] if block_action is not None else "block"
        blk_res = game.act(
            "pilot:B",
            {"action_id": block_action_id, "blocks": {elf.ref: gollum.ref}},
        )
        self.assertTrue(blk_res.ok, blk_res.summary)
        self._advance_until(
            game,
            lambda g: g.state.phase == "postcombat_main",
            max_steps=40,
        )
        # Blocked Gollum dealt no combat damage to B and was not attributed.
        self.assertEqual(game.state.players["B"].life, b_life_before)
        self.assertNotIn(
            GOLLUM_NAME,
            game.state.players["B"].stats.get(COMBAT_DAMAGE_SOURCE_NAMES_KEY, ()),
        )

        # Even after A gains 3 life with Revitalize, blocked B loses 0 life at A's end step.
        a_life_before_rev = game.state.players["A"].life
        game.state.players["A"].mana_pool.update({"C": 1, "W": 1})
        game.engine.permissions.invalidate_current()
        game.engine._grant_priority("A")
        game.engine.pump()
        self._cast_from_hand_legal_action(game, "A", rev_ref)
        self._resolve_stack(game)
        self.assertEqual(game.state.players["A"].life, a_life_before_rev + 3)

        block_turn = game.state.turn_sequence
        self._advance_until(
            game,
            lambda g: (
                g.state.turn_sequence == block_turn
                and g.state.active_player == "A"
                and g.state.step == "end_step"
            ),
            max_steps=80,
        )
        self._resolve_stack(game)
        self.assertEqual(game.state.players["B"].life, b_life_before)
        self._assert_sentinel_private(game, "B", b_sentinel)

        self._assert_replay_hash(game)

    def test_end_step_life_and_control_e2e_gollum_cross_turn_new_incarnation_and_zero_gain(self) -> None:
        self._compile(GOLLUM_NAME, GOLLUM_ORACLE_ID)
        require_catalog_card(self, self.db, "Revitalize")

        game = self.session(921105)
        first_ref = make_unique_sentinel("gollum-xt", "a-first")
        second_ref = make_unique_sentinel("gollum-xt", "a-second")
        rev_ref = make_unique_sentinel("gollum-xt", "a-revitalize")
        b_sentinel = self._add_hidden_sentinel(game, "B", "gollum-xt", "b-hand")
        first = self.add(game.engine, GOLLUM_NAME, seat="A", zone="battlefield", ref=first_ref)
        first.acquired_control_turn_count = -1
        for idx in range(4):
            filler = self.add(game.engine, "Plains", seat="A", zone="library", ref=f"gollum-xt-lib-{idx}")
            filler.known_to = []
            filler.revealed_to = []

        # Turn 1: first Gollum deals 1 combat damage to B.
        self._grant_main_priority(game, "A")
        first_turn = game.state.turn_sequence
        b_life_start = game.state.players["B"].life
        c_life_start = game.state.players["C"].life
        d_life_start = game.state.players["D"].life
        self._advance_until(
            game,
            lambda g: (
                g.state.active_player == "A"
                and g.state.step == "declare_attackers"
                and list(g.pending_principals()) == ["pilot:A"]
            ),
        )
        atk_res = game.act("pilot:A", {"action_id": "attack", "attackers": {first.ref: "B"}})
        self.assertTrue(atk_res.ok, atk_res.summary)
        self._advance_until(
            game,
            lambda g: g.state.players["B"].life == b_life_start - 1 and g.state.phase == "postcombat_main",
            max_steps=60,
        )
        self.assertIn(
            GOLLUM_NAME,
            game.state.players["B"].stats.get(COMBAT_DAMAGE_SOURCE_NAMES_KEY, ()),
        )

        # With 0 life gained this turn, A's end step causes 0 additional life loss.
        self._advance_until(
            game,
            lambda g: g.state.turn_sequence == first_turn and g.state.step == "end_step",
            max_steps=60,
        )
        self._resolve_stack(game)
        self.assertEqual(game.state.players["B"].life, b_life_start - 1)

        # Remove the first Gollum and advance to A's next turn with a brand-new Gollum incarnation.
        self._advance_until(
            game,
            lambda g: g.state.turn_sequence > first_turn and g.state.active_player == "A" and g.state.phase == "precombat_main",
            max_steps=400,
        )
        game.engine.move_card(first.object_id, "graveyard", reason="test_new_incarnation")
        second = self.add(game.engine, GOLLUM_NAME, seat="A", zone="hand", ref=second_ref)
        self.add(game.engine, "Revitalize", seat="A", zone="hand", ref=rev_ref)
        self.assertNotEqual(first.logical_object_id, second.logical_object_id)

        # Cast the new Gollum and Revitalize via unmodified legal actions.
        self._grant_main_priority(game, "A", mana={"C": 2, "B": 1, "W": 1})
        self._cast_from_hand_legal_action(game, "A", second_ref)
        self._resolve_stack(game)
        self._cast_from_hand_legal_action(game, "A", rev_ref)
        self._resolve_stack(game)

        # On A's end step, game-long combat damage attribution from turn 1 still applies!
        later_turn = game.state.turn_sequence
        self._advance_until(
            game,
            lambda g: (
                g.state.turn_sequence == later_turn
                and g.state.active_player == "A"
                and g.state.step == "end_step"
                and (
                    any(item.source_object_id == second.object_id for item in g.state.stack)
                    or g.state.players["B"].life == b_life_start - 4
                )
            ),
            max_steps=80,
        )
        self._resolve_stack(game)
        self.assertEqual(game.state.players["B"].life, b_life_start - 4)
        self.assertEqual(game.state.players["C"].life, c_life_start)
        self.assertEqual(game.state.players["D"].life, d_life_start)
        self._assert_sentinel_private(game, "B", b_sentinel)

        self._assert_replay_hash(game)


if __name__ == "__main__":
    unittest.main()
