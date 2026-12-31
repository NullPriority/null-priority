"""Real-engine E2E catalog-action suite for commander background and flashback cards.

Target cards (all three compile ``status=exact`` with ``0`` material residuals in
both ``commander_duel`` and ``commander_review``, and ``status=partial`` with ``1``
profile-blocked residual in ``traditional``):
- Imoen, Mystic Trickster (280e05c5-7ab4-45bf-aa15-e594cec49ef3)
  * ``front:n1``: Ward {2} (``trigger.keyword.ward.fixed_generic``)
  * ``front:n2``: Beginning of end step, if you have the initiative, draw a card;
    draw another card if you've completed a dungeon.
  * ``front:n3``: Choose a Background (``format.commander.pairing.choose_background``)
- Ellie, Brick Master (299ff264-c6db-4b48-88fb-ca006cb84f88)
  * ``front:n1``: Distract the Horde — whenever a player attacks one of your
    opponents, that attacking player creates a tapped 1/1 black Fungus Zombie
    creature token named Cordyceps Infected that's attacking that opponent.
  * ``front:n2``: Partner—Survivors (``format.commander.pairing.tagged``)
- Visions of Dominance (14290772-ca17-4a55-86b2-7a638929b12d)
  * ``front:n1``: Put a +1/+1 counter on target creature, then double the number
    of +1/+1 counters on it.
  * ``front:n2``: Flashback {8}{G}{G} reduced by greatest mana value of a
    commander you own on the battlefield or in the command zone
    (``casting.flashback.owned_commander_reduction``).
"""

from __future__ import annotations

import unittest

from common import keep_all, make_session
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
from quorune.turn_step_owner import TURN_STEPS


IMOEN_NAME = "Imoen, Mystic Trickster"
IMOEN_ORACLE_ID = "280e05c5-7ab4-45bf-aa15-e594cec49ef3"
ELLIE_NAME = "Ellie, Brick Master"
ELLIE_ORACLE_ID = "299ff264-c6db-4b48-88fb-ca006cb84f88"
VISIONS_NAME = "Visions of Dominance"
VISIONS_ORACLE_ID = "14290772-ca17-4a55-86b2-7a638929b12d"


class CommanderBackgroundAndFlashbackE2ETests(InheritedNativeFixture, unittest.TestCase):
    register_fixture_cards_on_add = True

    @classmethod
    def setUpClass(cls) -> None:
        cls.db_path = active_card_db_path()
        cls.registry = load_default_capability_registry()
        cls.db = CardDatabase(cls.db_path)
        cls.deck = DeckDefinition(
            "Commander Background and Flashback E2E",
            [
                DeckEntry("Isamaru, Hound of Konda", 1, "commander"),
                DeckEntry("Plains", 30),
            ],
            ["Isamaru, Hound of Konda"],
        )
        cls.kardur_deck = DeckDefinition(
            "Commander MV4 Flashback E2E",
            [
                DeckEntry("Kardur, Doomscourge", 1, "commander"),
                DeckEntry("Mountain", 15),
                DeckEntry("Swamp", 15),
            ],
            ["Kardur, Doomscourge"],
        )
        cls.prepared_rules_by_players: dict[int, object] = {}

    @classmethod
    def tearDownClass(cls) -> None:
        cls.prepared_rules_by_players.clear()
        cls.db.close()

    def _compile(self, name: str, expected_oracle_id: str, profile: str = "commander_review"):
        record = require_catalog_card(self, self.db, name)
        self.assertEqual(record.oracle_id, expected_oracle_id)
        ir = compile_oracle_card(
            record,
            capability_registry=self.registry,
            capability_profile=profile,
        )
        return record, ir

    def _multiplayer_session(self, seed: int, *, players: int = 3, deck: DeckDefinition | None = None):
        chosen_deck = deck or self.deck
        game = make_session(
            self.db,
            chosen_deck,
            chosen_deck,
            players=players,
            seed=seed,
            auto_pass_empty=False,
            prepared_rules_by_players=self.prepared_rules_by_players,
        )
        keep_all(game)
        self.assertIs(game.engine.card_db, self.db)
        return game

    def _set_mana(self, game, seat: str, mana: dict[str, int]) -> None:
        player = game.engine.state.players[seat]
        for color in ("W", "U", "B", "R", "G", "C"):
            player.mana_pool[color] = 0
        player.mana_pool.update(mana)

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
            self._set_mana(game, seat, mana)
        engine._grant_priority(seat)
        engine.pump()
        return game.packet(f"pilot:{seat}", full=True)

    def _grant_combat_attack_step(self, game, seat: str) -> dict:
        self._grant_main_priority(game, seat)
        for _ in range(40):
            principals = list(game.pending_principals())
            if not principals:
                self.fail("Game stalled while advancing to declare_attackers")
            principal = principals[0]
            packet = game.packet(principal, full=True)
            decision = packet.get("decision") or {}
            kind = decision.get("kind")
            if kind in ("declare_attackers", "combat.attackers"):
                return packet
            if kind == "priority":
                res = game.act(principal, {"a": "pass"})
                self.assertTrue(res.ok, res.summary)
            else:
                self.fail(f"Unexpected decision while advancing to declare_attackers: {kind!r} ({decision!r})")
        self.fail("Did not reach declare_attackers within max_steps")

    def _add_hidden_sentinel(self, game, seat: str, slug: str, tag: str) -> str:
        sentinel_ref = make_unique_sentinel(slug, tag)
        card = self.add(game.engine, "Plains", seat=seat, zone="hand", ref=sentinel_ref)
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

    def _cast_legal_action(
        self,
        game,
        seat: str,
        card_ref: str,
        *,
        targets: list[str] | None = None,
        action_predicate=None,
    ) -> dict:
        packet = game.packet(f"pilot:{seat}", full=True)
        action = find_legal_action(
            packet,
            predicate=lambda row: (
                row.get("action") == "cast"
                and row.get("card") == card_ref
                and (action_predicate is None or action_predicate(row))
            ),
        )
        self.assertIsNotNone(action, f"Expected legal cast action for {card_ref!r} on seat {seat!r}")
        payload = {"action_id": action["id"], "pay": "auto"}
        if targets is not None:
            payload["targets"] = targets
        res = game.act(f"pilot:{seat}", payload)
        self.assertTrue(res.ok, f"Cast failed for {card_ref!r}: {res.summary}")
        return action

    def _resolve_stack_handling_prompts(self, game, *, pay_ward: bool = False, max_steps: int = 80) -> None:
        for _ in range(max_steps):
            if not game.state.stack and not game.pending_principals():
                return
            principals = list(game.pending_principals())
            if not principals:
                return
            principal = principals[0]
            packet = game.packet(principal, full=True)
            decision = packet.get("decision") or {}
            kind = decision.get("kind")
            if kind == "priority":
                if not game.state.stack:
                    return
                res = game.act(principal, {"a": "pass"})
                self.assertTrue(res.ok, res.summary)
            elif kind == "semantic.search":
                ctx = decision.get("ctx") or {}
                actions = list(decision.get("legal_actions") or (ctx.get("legal") or {}).get("actions") or ())
                if not actions:
                    self.fail(f"No legal actions for semantic.search: {decision!r}")
                action = actions[0]
                res = game.act(principal, {"action_id": action["id"], "search_cards": []})
                self.assertTrue(res.ok, res.summary)
            elif kind == "semantic.choice":
                ctx = decision.get("ctx") or {}
                actions = list(decision.get("legal_actions") or (ctx.get("legal") or {}).get("actions") or ())
                if not actions:
                    self.fail(f"No legal actions for semantic.choice: {decision!r}")
                action = actions[0]
                payload: dict[str, object] = {"action_id": action["id"]}
                schema = action.get("choice_schema") or {}
                if schema.get("field") == "pay":
                    legal_vals = list(schema.get("legal_values") or (False,))
                    payload["pay"] = (True if (pay_ward and True in legal_vals) else legal_vals[0])
                elif schema.get("field") and schema.get("legal_values"):
                    payload[schema["field"]] = schema["legal_values"][0]
                res = game.act(principal, payload)
                self.assertTrue(res.ok, res.summary)
            elif kind in ("choice", "may", "payment", "ward", "pay_or_counter", "trigger.optional"):
                actions = list(((decision.get("ctx") or {}).get("legal") or {}).get("actions") or ())
                if not actions:
                    self.fail(f"No legal actions for decision {kind!r}: {decision!r}")
                chosen = actions[0]
                if not pay_ward:
                    decline = next(
                        (a for a in actions if any(k in str(a.get("id", "")).lower() or k in str(a.get("label", "")).lower() for k in ("decline", "no", "skip", "cancel", "counter", "refuse"))),
                        None,
                    )
                    if decline is not None:
                        chosen = decline
                res = game.act(principal, {"action_id": chosen["id"]})
                self.assertTrue(res.ok, res.summary)
            else:
                self.fail(f"Unexpected decision while resolving stack: {kind!r} ({decision!r})")
        self.fail("Stack did not finish resolving within max_steps")

    def _advance_to_end_step_and_resolve(self, game, seat: str, *, max_steps: int = 400) -> bool:
        saw_end_step = False
        start_turn = getattr(game.state, "turn_number", None)
        for _ in range(max_steps):
            if game.state.active_player == seat and game.state.step == "end":
                saw_end_step = True
            if game.state.active_player != seat:
                return True
            if start_turn is not None and getattr(game.state, "turn_number", start_turn) > start_turn:
                return True
            if saw_end_step and game.state.step == "cleanup":
                return True
            principals = list(game.pending_principals())
            if not principals:
                self.fail("Game stalled while advancing to end step")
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
            elif kind == "semantic.search":
                ctx = decision.get("ctx") or {}
                actions = list(decision.get("legal_actions") or (ctx.get("legal") or {}).get("actions") or ())
                if not actions:
                    self.fail(f"No legal actions for semantic.search: {decision!r}")
                action = actions[0]
                res = game.act(principal, {"action_id": action["id"], "search_cards": []})
                self.assertTrue(res.ok, res.summary)
            elif kind == "semantic.choice":
                ctx = decision.get("ctx") or {}
                actions = list(decision.get("legal_actions") or (ctx.get("legal") or {}).get("actions") or ())
                if not actions:
                    self.fail(f"No legal actions for semantic.choice: {decision!r}")
                action = actions[0]
                payload: dict[str, object] = {"action_id": action["id"]}
                schema = action.get("choice_schema") or {}
                if schema.get("field") and schema.get("legal_values"):
                    payload[schema["field"]] = schema["legal_values"][0]
                res = game.act(principal, payload)
                self.assertTrue(res.ok, res.summary)
            elif kind in ("choice", "may", "room", "dungeon", "dungeon.room"):
                actions = list(((decision.get("ctx") or {}).get("legal") or {}).get("actions") or ())
                if not actions:
                    self.fail(f"No legal actions for {kind!r}: {decision!r}")
                res = game.act(principal, {"action_id": actions[0]["id"]})
                self.assertTrue(res.ok, res.summary)
            else:
                self.fail(f"Unexpected decision while advancing: {kind!r} ({decision!r})")
        self.fail(
            f"Did not complete end step within max_steps "
            f"(active={game.state.active_player!r}, phase={game.state.phase!r}, step={game.state.step!r}, "
            f"stack={len(game.state.stack)}, pending={list(game.pending_principals())!r})"
        )

    def test_commander_background_and_flashback_e2e_compile_profiles(self) -> None:
        cases = (
            (
                IMOEN_NAME,
                IMOEN_ORACLE_ID,
                "capability:profile:format.commander.pairing.choose_background:traditional",
            ),
            (
                ELLIE_NAME,
                ELLIE_ORACLE_ID,
                "capability:profile:format.commander.pairing.tagged:traditional",
            ),
            (
                VISIONS_NAME,
                VISIONS_ORACLE_ID,
                "capability:profile:casting.flashback.owned_commander_reduction:traditional",
            ),
        )
        for name, oracle_id, expected_blocker in cases:
            with self.subTest(card=name):
                for profile in ("commander_duel", "commander_review"):
                    _, ir = self._compile(name, oracle_id, profile=profile)
                    self.assertEqual(ir.status, "exact", f"{name} in {profile}: {ir.material_residuals}")
                    self.assertEqual(len(ir.material_residuals), 0)
                    for face in ir.faces:
                        for node in face.nodes:
                            self.assertTrue(node.exact, f"{name} {node.node_id} not exact in {profile}")
                            self.assertTrue(node.lowerable, f"{name} {node.node_id} not lowerable in {profile}")

                _, trad_ir = self._compile(name, oracle_id, profile="traditional")
                self.assertEqual(trad_ir.status, "partial")
                self.assertEqual(len(trad_ir.material_residuals), 1)
                self.assertIn(expected_blocker, trad_ir.material_residuals[0].blockers)

    def test_commander_background_and_flashback_e2e_imoen_ward_and_timing(self) -> None:
        require_catalog_card(self, self.db, IMOEN_NAME)
        require_catalog_card(self, self.db, "Shock")

        game = self.session(930101)
        imoen_ref = make_unique_sentinel("imoen", "a-hand")
        b_sentinel = self._add_hidden_sentinel(game, "B", "imoen", "b-hand")
        shock_ref = make_unique_sentinel("imoen", "b-shock")
        imoen = self.add(game.engine, IMOEN_NAME, seat="A", zone="hand", ref=imoen_ref)
        shock = self.add(game.engine, "Shock", seat="B", zone="hand", ref=shock_ref)

        # Negative timing control: creature without flash cannot be cast on B's turn.
        self._grant_main_priority(game, "B", mana={"C": 2, "U": 1})
        self.assertIsNone(
            find_legal_action(
                game.packet("pilot:A", full=True),
                predicate=lambda row: row.get("action") == "cast" and row.get("card") == imoen_ref,
            )
        )
        assert_rollback_unchanged(
            self,
            game,
            lambda: game.act("pilot:A", {"a": "cast", "card": imoen_ref, "auto_pay": True}),
        )
        self._assert_sentinel_private(game, "A", imoen_ref)
        self._assert_sentinel_private(game, "B", b_sentinel)

        # Cast Imoen on A's main phase via unmodified legal action.
        self._grant_main_priority(game, "A", mana={"C": 2, "U": 1})
        self._cast_legal_action(game, "A", imoen_ref)
        self._resolve_stack_handling_prompts(game)
        self.assertEqual(game.state.cards[imoen.object_id].zone, "battlefield")
        self.assertEqual(game.state.cards[imoen.object_id].controller, "A")

        # Opponent casts Shock targeting Imoen with only {R} (cannot pay Ward {2}).
        self._grant_main_priority(game, "B", mana={"R": 1})
        self._cast_legal_action(game, "B", shock_ref, targets=[imoen_ref])
        self._resolve_stack_handling_prompts(game, pay_ward=False)

        # Ward {2} countered Shock: Shock is in graveyard, Imoen survives with 0 damage.
        self.assertEqual(game.state.cards[shock.object_id].zone, "graveyard")
        self.assertEqual(game.state.cards[imoen.object_id].zone, "battlefield")
        self.assertEqual(game.state.cards[imoen.object_id].marked_damage, 0)
        self._assert_sentinel_private(game, "B", b_sentinel)
        self._assert_replay_hash(game)

    def test_commander_background_and_flashback_e2e_imoen_end_step_initiative_draw(self) -> None:
        require_catalog_card(self, self.db, IMOEN_NAME)
        require_catalog_card(self, self.db, "White Plume Adventurer")

        # Negative control: without the initiative, Imoen does not draw at end step.
        game_no_init = self.session(930102)
        b_sentinel = self._add_hidden_sentinel(game_no_init, "B", "imoen-no-init", "b-hand")
        imoen_no_init = self.add(game_no_init.engine, IMOEN_NAME, seat="A", zone="hand", ref="imoen-no-init")
        for idx in range(3):
            filler = self.add(game_no_init.engine, "Plains", seat="A", zone="library", ref=f"imoen-ni-lib-{idx}")
            filler.known_to = []
            filler.revealed_to = []
        self._grant_main_priority(game_no_init, "A", mana={"C": 2, "U": 1})
        self._cast_legal_action(game_no_init, "A", imoen_no_init.ref)
        self._resolve_stack_handling_prompts(game_no_init)
        hand_before_no_init = len(game_no_init.state.players["A"].zones["hand"])
        lib_before_no_init = len(game_no_init.state.players["A"].zones["library"])
        gy_before_no_init = len(game_no_init.state.players["A"].zones["graveyard"])
        self._advance_to_end_step_and_resolve(game_no_init, "A")
        self.assertEqual(len(game_no_init.state.players["A"].zones["hand"]), hand_before_no_init)
        self.assertEqual(len(game_no_init.state.players["A"].zones["library"]), lib_before_no_init)
        self.assertEqual(len(game_no_init.state.players["A"].zones["graveyard"]), gy_before_no_init)
        self._assert_sentinel_private(game_no_init, "B", b_sentinel)

        # Positive control: take the initiative with real printed White Plume Adventurer,
        # then verify Imoen draws a card at the beginning of A's end step.
        game = self.session(930103)
        b_sentinel_pos = self._add_hidden_sentinel(game, "B", "imoen-init", "b-hand")
        imoen_ref = make_unique_sentinel("imoen-init", "a-hand")
        wpa_ref = make_unique_sentinel("imoen-init", "a-wpa")
        self.add(game.engine, IMOEN_NAME, seat="A", zone="hand", ref=imoen_ref)
        self.add(game.engine, "White Plume Adventurer", seat="A", zone="hand", ref=wpa_ref)
        for idx in range(4):
            filler = self.add(game.engine, "Island", seat="A", zone="library", ref=f"imoen-init-lib-{idx}")
            filler.known_to = []
            filler.revealed_to = []

        self._grant_main_priority(game, "A", mana={"C": 4, "U": 1, "W": 1})
        self._cast_legal_action(game, "A", imoen_ref)
        self._resolve_stack_handling_prompts(game)
        self._grant_main_priority(game, "A", mana={"C": 2, "W": 1})
        self._cast_legal_action(game, "A", wpa_ref)
        self._resolve_stack_handling_prompts(game)
        self.assertEqual(game.state.initiative, "A")

        # Starting hand is 7 cards after casting both spells: end-step draw brings it
        # from 7 to 8 (library -1), then cleanup discards 1 down to 7 (graveyard +1).
        hand_before = len(game.state.players["A"].zones["hand"])
        lib_before = len(game.state.players["A"].zones["library"])
        gy_before = len(game.state.players["A"].zones["graveyard"])
        self._advance_to_end_step_and_resolve(game, "A")
        self.assertEqual(len(game.state.players["A"].zones["library"]), lib_before - 1)
        if hand_before >= 7:
            self.assertEqual(len(game.state.players["A"].zones["hand"]), 7)
            self.assertEqual(len(game.state.players["A"].zones["graveyard"]), gy_before + (hand_before + 1 - 7))
        else:
            self.assertEqual(len(game.state.players["A"].zones["hand"]), hand_before + 1)
        self._assert_sentinel_private(game, "B", b_sentinel_pos)
        self._assert_replay_hash(game)

    def test_commander_background_and_flashback_e2e_ellie_attacks_opponent_spawns_token(self) -> None:
        require_catalog_card(self, self.db, ELLIE_NAME)
        require_catalog_card(self, self.db, "Isamaru, Hound of Konda")

        game = self._multiplayer_session(930104, players=3)
        c_sentinel = self._add_hidden_sentinel(game, "C", "ellie", "c-hand")
        ellie_ref = make_unique_sentinel("ellie", "a-hand")
        attacker_ref = make_unique_sentinel("ellie", "b-attacker")
        ellie = self.add(game.engine, ELLIE_NAME, seat="A", zone="hand", ref=ellie_ref)
        attacker = self.add(game.engine, "Isamaru, Hound of Konda", seat="B", zone="battlefield", ref=attacker_ref)
        attacker.acquired_control_turn_count = -1

        # Negative rollback control: illegal cast by A on B's turn.
        self._grant_main_priority(game, "B", mana={"C": 1, "R": 1})
        assert_rollback_unchanged(
            self,
            game,
            lambda: game.act("pilot:A", {"a": "cast", "card": ellie_ref, "auto_pay": True}),
        )

        # Cast Ellie on A's turn through unmodified legal action.
        self._grant_main_priority(game, "A", mana={"C": 1, "R": 1})
        self._cast_legal_action(game, "A", ellie_ref)
        self._resolve_stack_handling_prompts(game)
        self.assertEqual(game.state.cards[ellie.object_id].zone, "battlefield")

        # Negative control: B attacks A (Ellie's controller, NOT an opponent of A) -> no token.
        self._grant_combat_attack_step(game, "B")
        res_attack_a = game.act("pilot:B", {"action_id": "attack", "attackers": {attacker_ref: "A"}})
        self.assertTrue(res_attack_a.ok, res_attack_a.summary)
        self._resolve_stack_handling_prompts(game)
        tokens_after_a = [
            c for c in game.state.cards.values()
            if c.zone == "battlefield" and getattr(c, "is_token", False) and c.printed_name == "Cordyceps Infected"
        ]
        self.assertEqual(len(tokens_after_a), 0)

        # Positive control: B attacks C (one of A's opponents) -> Distract the Horde spawns
        # a tapped 1/1 black Fungus Zombie token named Cordyceps Infected controlled by B attacking C.
        attacker.tapped = False
        self._grant_combat_attack_step(game, "B")
        res_attack_c = game.act("pilot:B", {"action_id": "attack", "attackers": {attacker_ref: "C"}})
        self.assertTrue(res_attack_c.ok, res_attack_c.summary)
        self._resolve_stack_handling_prompts(game)

        tokens = [
            c for c in game.state.cards.values()
            if c.zone == "battlefield" and getattr(c, "is_token", False) and c.printed_name == "Cordyceps Infected"
        ]
        self.assertEqual(len(tokens), 1, f"Expected 1 Cordyceps Infected token, got {tokens!r}")
        tok = tokens[0]
        self.assertEqual(tok.controller, "B")
        self.assertTrue(tok.tapped)
        self._assert_sentinel_private(game, "C", c_sentinel)
        self._assert_replay_hash(game)

    def test_commander_background_and_flashback_e2e_visions_of_dominance_and_flashback(self) -> None:
        require_catalog_card(self, self.db, VISIONS_NAME)
        require_catalog_card(self, self.db, "Grizzly Bears")
        require_catalog_card(self, self.db, "Kardur, Doomscourge")

        # Use Kardur, Doomscourge (mana value 4) as A's commander so Flashback {8}{G}{G}
        # is reduced to {4}{G}{G} by the real engine cost-reduction rule.
        game = self._multiplayer_session(930105, players=2, deck=self.kardur_deck)
        b_sentinel = self._add_hidden_sentinel(game, "B", "visions", "b-hand")
        visions_ref = make_unique_sentinel("visions", "a-hand")
        bear_ref = make_unique_sentinel("visions", "a-bear")
        visions = self.add(game.engine, VISIONS_NAME, seat="A", zone="hand", ref=visions_ref)
        bear = self.add(game.engine, "Grizzly Bears", seat="A", zone="battlefield", ref=bear_ref)

        # Visions is private while still in A's hand.
        self._assert_sentinel_private(game, "A", visions_ref)
        self._assert_sentinel_private(game, "B", b_sentinel)

        # First cast from hand for {2}{G}: 0 counters -> +1 -> doubled = 2 counters.
        self._grant_main_priority(game, "A", mana={"C": 2, "G": 1})
        self._cast_legal_action(game, "A", visions_ref, targets=[bear_ref])
        self._resolve_stack_handling_prompts(game)
        self.assertEqual(game.state.cards[bear.object_id].counters.get("+1/+1", 0), 2)
        self.assertEqual(game.state.cards[visions.object_id].zone, "graveyard")
        self._assert_sentinel_private(game, "B", b_sentinel)

        # Negative rollback control: insufficient mana ({3}{G}{G}) for reduced flashback ({4}{G}{G}).
        self._grant_main_priority(game, "A", mana={"C": 3, "G": 2})
        self.assertIsNone(
            find_legal_action(
                game.packet("pilot:A", full=True),
                predicate=lambda row: row.get("action") == "cast" and row.get("card") == visions_ref,
            )
        )
        assert_rollback_unchanged(
            self,
            game,
            lambda: game.act(
                "pilot:A",
                {"a": "cast", "card": visions_ref, "targets": [bear_ref], "auto_pay": True},
            ),
        )

        # Positive flashback cast from graveyard with exactly {4}{G}{G} ({8}{G}{G} minus Kardur MV 4):
        # 2 counters -> +1 (3) -> doubled = 6 counters; spell is exiled instead of going to graveyard.
        self.assertEqual(game.state.cards[visions.object_id].zone, "graveyard")
        self._grant_main_priority(game, "A", mana={"C": 4, "G": 2})
        self._cast_legal_action(game, "A", visions_ref, targets=[bear_ref])
        self._resolve_stack_handling_prompts(game)
        self.assertEqual(game.state.cards[bear.object_id].counters.get("+1/+1", 0), 6)
        self.assertEqual(game.state.cards[visions.object_id].zone, "exile")
        self._assert_sentinel_private(game, "B", b_sentinel)
        self._assert_replay_hash(game)


if __name__ == "__main__":
    unittest.main()
