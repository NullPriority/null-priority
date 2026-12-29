"""Catalog E2E tests for public-condition spells, triggers, adventure, and Plains alt-cost cards.

Covers six exact-compiled catalog cards end-to-end through unmodified
``packet["decision"]["ctx"]["legal"]["actions"]`` -> ``game.act(...)`` flows:
- Callous Sell-Sword // Burn Together (0e7405e3-e9e6-4213-a73f-e0c01a7d6721) [C]
- Ceta Sanctuary (45c4e67c-e452-41c5-8baa-050819a1321f) [P]
- Take the Fall (279f3aa5-5807-4797-8cd1-e009984a3691) [P]
- Tallyman of Nurgle (7cc4a635-8730-4018-a8fd-b29fb5479928) [P]
- Orim's Cure (61eacaab-625b-499c-8602-f37ad5dda138) [P]
- Lashknife (98d790c0-985f-44a4-b247-0951beea7637) [P]

Each card asserts opponent hidden-information privacy with a unique sentinel,
priority/timing windows, authoritative result + ``replay(load=True)`` hash
equivalence, and negative controls with rollback ``authoritative_state_hash``
preservation.
"""

from __future__ import annotations

from dataclasses import replace
import unittest

from inherited_composition_fixture import InheritedNativeFixture
from native_database_fixture import native_database_teardown
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.model import CardInstance
from quorune.rules.capabilities import load_default_capability_registry
from quorune.turn_step_owner import TURN_STEPS
from tests.mechanic_suite_support import (
    active_card_db_path,
    assert_replay_hash_match,
    assert_rollback_unchanged,
    assert_sentinel_hidden,
    find_legal_action,
    make_unique_sentinel,
    require_catalog_card,
)


CALLOUS_SELL_SWORD = "Callous Sell-Sword // Burn Together"
CETA_SANCTUARY = "Ceta Sanctuary"
TAKE_THE_FALL = "Take the Fall"
TALLYMAN_OF_NURGLE = "Tallyman of Nurgle"
ORIMS_CURE = "Orim's Cure"
LASHKNIFE = "Lashknife"


class PublicConditionSpellsE2ETests(InheritedNativeFixture, unittest.TestCase):
    """Real catalog E2E verification for all six public-condition/alt-cost targets."""

    register_fixture_cards_on_add = True

    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(active_card_db_path())
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(
            "Public condition catalog E2E",
            [
                DeckEntry("Isamaru, Hound of Konda", 1, "commander"),
                DeckEntry("Plains", 30),
            ],
            ["Isamaru, Hound of Konda"],
        )

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def _add_hidden_sentinel(self, game, seat: str, slug: str, *, card_name: str = "Plains") -> str:
        sentinel_ref = make_unique_sentinel(slug)
        card = self.add(game.engine, card_name, seat=seat, zone="hand", ref=sentinel_ref)
        card.known_to = [seat]
        card.revealed_to = []
        return sentinel_ref

    def _assert_sentinel_private(self, game, owner: str, sentinel_ref: str) -> None:
        opponents = [f"pilot:{seat}" for seat in game.engine.seats if seat != owner]
        assert_sentinel_hidden(self, game, sentinel_ref, opponents)

    def _add_library_cards(self, game, seat: str, count: int, prefix: str) -> list[CardInstance]:
        cards: list[CardInstance] = []
        for idx in range(count):
            card = self.add(game.engine, "Plains", seat=seat, zone="library", ref=f"{prefix}-{idx}")
            card.known_to = []
            card.revealed_to = []
            cards.append(card)
        return cards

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

    def _enter_end_step(self, game, seat: str = "A") -> None:
        """Advance from postcombat_main into ``seat``'s end_step so triggers fire natively."""
        engine = game.engine
        engine.permissions.invalidate_current()
        state = engine.state
        state.pending_decision = None
        state.started = True
        state.active_player = state.last_normal_turn_player = seat
        if state.current_turn is not None:
            state.current_turn = replace(state.current_turn, player=seat)
        state.phase_index = TURN_STEPS.index(("postcombat_main", "main"))
        state.phase, state.step = "postcombat_main", "main"
        state.priority_passes = []
        engine._grant_priority(seat)
        engine.pump()
        self.checkpoint(game)
        self.until(
            game,
            lambda s: s.state.active_player == seat and s.state.step == "end_step",
        )

    def _kill_creature_with_shock(self, game, owner: str, victim_ref: str, *, tag: str) -> None:
        shock = self.add(game.engine, "Shock", seat="A", zone="hand", ref=f"shock-{tag}")
        pkt = self._grant_main_priority(game, "A", mana={"R": 1})
        action = find_legal_action(pkt, action_id=f"cast:{shock.ref}")
        self.assertIsNotNone(action, f"Shock cast action missing for {tag}")
        res = game.act("pilot:A", {"action_id": action["id"], "targets": [victim_ref], "pay": "auto"})
        self.assertTrue(res.ok, res.summary)
        self.resolve(game)
        victim_card = next(c for c in game.state.cards.values() if c.ref == victim_ref)
        self.assertEqual(victim_card.zone, "graveyard", f"{victim_ref} should have died to Shock")
        self.assertEqual(victim_card.owner, owner)

    def _stats(self, game, card: CardInstance) -> tuple[int, int]:
        return (
            game.engine._numeric_stat(card.object_id, "power"),
            game.engine._numeric_stat(card.object_id, "toughness"),
        )

    def _pass_stack_checking_opponent_window(self, game, caster: str) -> None:
        self.assertTrue(game.state.stack, "Expected spell/trigger on the stack")
        self.assertEqual(game.state.pending_decision.kind, "priority")
        # Verify at least one opponent receives a priority window before resolution.
        seen_opponent = False
        for _ in range(32):
            if not game.state.stack:
                break
            pending = game.state.pending_decision
            if pending is None or pending.kind != "priority":
                break
            principal = game.pending_principals()[0]
            if principal != f"pilot:{caster}":
                seen_opponent = True
            pkt = game.packet(principal, full=True)
            pass_act = find_legal_action(pkt, action_id="pass")
            self.assertIsNotNone(pass_act, f"Missing pass action for {principal}")
            res = game.act(principal, {"action_id": pass_act["id"]})
            self.assertTrue(res.ok, res.summary)
        self.assertTrue(seen_opponent, "Expected opponent to receive a priority window before resolution")

    # ------------------------------------------------------------------
    # 1. Callous Sell-Sword // Burn Together [C]
    # ------------------------------------------------------------------

    def test_public_condition_spells_e2e_burn_together_damage_sacrifice_and_sell_sword_counters(self) -> None:
        row = require_catalog_card(self, self.db, CALLOUS_SELL_SWORD)
        self.assertEqual(row.oracle_id, "0e7405e3-e9e6-4213-a73f-e0c01a7d6721")

        game = self.session(6171001)
        cs = self.add(game.engine, CALLOUS_SELL_SWORD, seat="A", zone="hand", ref="cs-1")
        wurm = self.add(game.engine, "Hill Giant", seat="A", zone="battlefield", ref="giant-a")
        sentinel = self._add_hidden_sentinel(game, "B", "burn-together-opp")
        life_b_before = game.state.players["B"].life

        pkt = self._grant_main_priority(game, "A", mana={"R": 1})
        burn_action = find_legal_action(pkt, action_id=f"cast:{cs.ref}:face:Burn Together")
        self.assertIsNotNone(burn_action, f"Missing Burn Together adventure action in {pkt}")

        # Negative timing check: opponent cannot cast A's sorcery adventure.
        assert_rollback_unchanged(
            self,
            game,
            lambda: game.act(
                "pilot:B",
                {"action_id": burn_action["id"], "targets": [wurm.ref, "B"], "pay": "auto"},
            ),
        )
        self._assert_sentinel_private(game, "B", sentinel)

        # Positive cast: Burn Together targets A's 3/3 Hill Giant and player B.
        res = game.act(
            "pilot:A",
            {"action_id": burn_action["id"], "targets": [wurm.ref, "B"], "pay": "auto"},
        )
        self.assertTrue(res.ok, res.summary)
        self._pass_stack_checking_opponent_window(game, "A")

        self.assertEqual(game.state.players["B"].life, life_b_before - 3)
        self.assertEqual(game.state.cards[wurm.object_id].zone, "graveyard")
        self.assertEqual(game.state.cards[cs.object_id].zone, "exile")
        self._assert_sentinel_private(game, "B", sentinel)

        # Cast Callous Sell-Sword from exile on Adventure; enters with 1 +1/+1 counter.
        pkt2 = self._grant_main_priority(game, "A", mana={"B": 1, "C": 1})
        cre_action = find_legal_action(
            pkt2,
            predicate=lambda a: a.get("card") == cs.ref and a.get("face") == "Callous Sell-Sword",
        )
        self.assertIsNotNone(cre_action, f"Missing exiled Callous Sell-Sword cast action in {pkt2}")
        res2 = game.act("pilot:A", {"action_id": cre_action["id"], "pay": "auto"})
        self.assertTrue(res2.ok, res2.summary)
        self._pass_stack_checking_opponent_window(game, "A")

        cs_live = game.state.cards[cs.object_id]
        self.assertEqual(cs_live.zone, "battlefield")
        self.assertEqual(cs_live.counters.get("+1/+1", 0), 1)
        self.assertEqual(self._stats(game, cs_live), (3, 3))
        self._assert_sentinel_private(game, "B", sentinel)
        assert_replay_hash_match(self, self, game)

    def test_public_condition_spells_e2e_burn_together_negative_controls_and_sell_sword_zero_counters(self) -> None:
        require_catalog_card(self, self.db, CALLOUS_SELL_SWORD)

        game = self.session(6171002)
        cs = self.add(game.engine, CALLOUS_SELL_SWORD, seat="A", zone="hand", ref="cs-neg")
        bear_a = self.add(game.engine, "Grizzly Bears", seat="A", zone="battlefield", ref="bear-a")
        bear_b = self.add(game.engine, "Grizzly Bears", seat="B", zone="battlefield", ref="bear-b")
        sentinel = self._add_hidden_sentinel(game, "B", "burn-together-neg")

        pkt = self._grant_main_priority(game, "A", mana={"R": 1, "B": 1, "C": 1})
        burn_action = find_legal_action(pkt, action_id=f"cast:{cs.ref}:face:Burn Together")
        self.assertIsNotNone(burn_action)

        # Negative 1: cannot target the same creature as both source and destination.
        assert_rollback_unchanged(
            self,
            game,
            lambda: game.act(
                "pilot:A",
                {"action_id": burn_action["id"], "targets": [bear_a.ref, bear_a.ref], "pay": "auto"},
            ),
        )
        # Negative 2: cannot choose an opponent's creature as the first target.
        assert_rollback_unchanged(
            self,
            game,
            lambda: game.act(
                "pilot:A",
                {"action_id": burn_action["id"], "targets": [bear_b.ref, "B"], "pay": "auto"},
            ),
        )
        self._assert_sentinel_private(game, "B", sentinel)

        # Negative 3: Callous Sell-Sword cast with 0 creatures died enters with 0 counters.
        cre_action = find_legal_action(pkt, action_id=f"cast:{cs.ref}")
        self.assertIsNotNone(cre_action)
        res = game.act("pilot:A", {"action_id": cre_action["id"], "pay": "auto"})
        self.assertTrue(res.ok, res.summary)
        self._pass_stack_checking_opponent_window(game, "A")

        cs_live = game.state.cards[cs.object_id]
        self.assertEqual(cs_live.zone, "battlefield")
        self.assertEqual(cs_live.counters.get("+1/+1", 0), 0)
        self.assertEqual(self._stats(game, cs_live), (2, 2))
        self._assert_sentinel_private(game, "B", sentinel)
        assert_replay_hash_match(self, self, game)

    # ------------------------------------------------------------------
    # 2. Ceta Sanctuary [P]
    # ------------------------------------------------------------------

    def _resolve_ceta_upkeep(self, game, *, seat: str = "A", sentinel_a: str, sentinel_b: str) -> None:
        self.enter_owner_upkeep(game)
        self.assertTrue(game.state.stack, "Expected Ceta Sanctuary trigger on the stack at upkeep")
        self._pass_stack_checking_opponent_window(game, seat)
        # Discard prompt must belong solely to A and keep hand sentinel hidden from opponents.
        for _ in range(8):
            pending = game.state.pending_decision
            if pending is None or pending.kind == "priority":
                break
            self.assertEqual(pending.actors, [seat])
            self._assert_sentinel_private(game, seat, sentinel_a)
            self._assert_sentinel_private(game, "B", sentinel_b)
            pkt = game.packet(f"pilot:{seat}", full=True)
            decision = pkt.get("decision") or {}
            ctx = decision.get("ctx") or {}
            legal_actions = decision.get("legal_actions") or (ctx.get("legal") or {}).get("actions") or ()
            discard_act = next(
                (a for a in legal_actions if isinstance(a, dict) and a.get("id") not in ("pass",)),
                None,
            )
            self.assertIsNotNone(discard_act, f"No discard action available in {decision}")
            options = [ref for ref in (ctx.get("options") or ()) if ref != sentinel_a]
            if not options:
                options = [
                    game.state.cards[oid].ref
                    for oid in game.state.players[seat].zones["hand"]
                    if game.state.cards[oid].ref != sentinel_a
                ]
            payload = {"action_id": discard_act["id"], "cards": [options[0]]}
            discard_opts = ctx.get("discard_options") or ()
            if discard_opts:
                payload["discard_mode"] = discard_opts[0]["id"]
            res = game.act(f"pilot:{seat}", payload)
            self.assertTrue(res.ok, res.summary)

    def test_public_condition_spells_e2e_ceta_sanctuary_one_color_vs_two_colors_upkeep(self) -> None:
        row = require_catalog_card(self, self.db, CETA_SANCTUARY)
        self.assertEqual(row.oracle_id, "45c4e67c-e452-41c5-8baa-050819a1321f")

        # Sub-case A: red permanent only -> draw 1, discard 1 (net hand delta 0, graveyard +1).
        game_one = self.session(6172001)
        self.add(game_one.engine, CETA_SANCTUARY, seat="A", zone="battlefield", ref="ceta-one")
        self.add(game_one.engine, "Raging Goblin", seat="A", zone="battlefield", ref="gob-a")
        self.add(game_one.engine, "Plains", seat="A", zone="hand", ref="discard-fodder-1")
        sentinel_a = self._add_hidden_sentinel(game_one, "A", "ceta-one-a")
        sentinel_b = self._add_hidden_sentinel(game_one, "B", "ceta-one-b")
        self._add_library_cards(game_one, "A", 4, "ceta-lib1")
        hand_before_1 = len(game_one.state.players["A"].zones["hand"])
        gy_before_1 = len(game_one.state.players["A"].zones["graveyard"])

        self._resolve_ceta_upkeep(game_one, sentinel_a=sentinel_a, sentinel_b=sentinel_b)
        self.assertEqual(len(game_one.state.players["A"].zones["hand"]), hand_before_1)
        self.assertEqual(len(game_one.state.players["A"].zones["graveyard"]), gy_before_1 + 1)
        self._assert_sentinel_private(game_one, "A", sentinel_a)
        self._assert_sentinel_private(game_one, "B", sentinel_b)
        assert_replay_hash_match(self, self, game_one)

        # Sub-case B: red AND green permanents -> draw 2, discard 1 (net hand delta +1, graveyard +1).
        game_two = self.session(6172002)
        self.add(game_two.engine, CETA_SANCTUARY, seat="A", zone="battlefield", ref="ceta-two")
        self.add(game_two.engine, "Raging Goblin", seat="A", zone="battlefield", ref="gob-a2")
        self.add(game_two.engine, "Grizzly Bears", seat="A", zone="battlefield", ref="bear-a2")
        self.add(game_two.engine, "Plains", seat="A", zone="hand", ref="discard-fodder-2")
        sentinel_a2 = self._add_hidden_sentinel(game_two, "A", "ceta-two-a")
        sentinel_b2 = self._add_hidden_sentinel(game_two, "B", "ceta-two-b")
        self._add_library_cards(game_two, "A", 5, "ceta-lib2")
        hand_before_2 = len(game_two.state.players["A"].zones["hand"])
        gy_before_2 = len(game_two.state.players["A"].zones["graveyard"])

        self._resolve_ceta_upkeep(game_two, sentinel_a=sentinel_a2, sentinel_b=sentinel_b2)
        self.assertEqual(len(game_two.state.players["A"].zones["hand"]), hand_before_2 + 1)
        self.assertEqual(len(game_two.state.players["A"].zones["graveyard"]), gy_before_2 + 1)
        self._assert_sentinel_private(game_two, "A", sentinel_a2)
        self._assert_sentinel_private(game_two, "B", sentinel_b2)
        assert_replay_hash_match(self, self, game_two)

    def test_public_condition_spells_e2e_ceta_sanctuary_negative_no_red_or_green(self) -> None:
        require_catalog_card(self, self.db, CETA_SANCTUARY)

        game = self.session(6172003)
        self.add(game.engine, CETA_SANCTUARY, seat="A", zone="battlefield", ref="ceta-neg")
        self.add(game.engine, "Plains", seat="A", zone="battlefield", ref="plains-only")
        sentinel_a = self._add_hidden_sentinel(game, "A", "ceta-neg-a")
        sentinel_b = self._add_hidden_sentinel(game, "B", "ceta-neg-b")
        self._add_library_cards(game, "A", 3, "ceta-lib-neg")
        hand_before = len(game.state.players["A"].zones["hand"])
        gy_before = len(game.state.players["A"].zones["graveyard"])

        self.enter_owner_upkeep(game)
        self.assertFalse(game.state.stack, "Ceta Sanctuary must not trigger without red or green permanent")
        self.assertEqual(len(game.state.players["A"].zones["hand"]), hand_before)
        self.assertEqual(len(game.state.players["A"].zones["graveyard"]), gy_before)
        assert_rollback_unchanged(
            self,
            game,
            lambda: game.act("pilot:B", {"action_id": "pass"}),
        )
        self._assert_sentinel_private(game, "A", sentinel_a)
        self._assert_sentinel_private(game, "B", sentinel_b)
        assert_replay_hash_match(self, self, game)

    # ------------------------------------------------------------------
    # 3. Take the Fall [P]
    # ------------------------------------------------------------------

    def test_public_condition_spells_e2e_take_the_fall_no_outlaw_vs_outlaw_and_draw(self) -> None:
        row = require_catalog_card(self, self.db, TAKE_THE_FALL)
        self.assertEqual(row.oracle_id, "279f3aa5-5807-4797-8cd1-e009984a3691")

        # Sub-case A: no outlaw -> -1/-0 until EOT and draw 1.
        game_no = self.session(6173001)
        ttf_no = self.add(game_no.engine, TAKE_THE_FALL, seat="A", zone="hand", ref="ttf-no")
        wurm_no = self.add(game_no.engine, "Craw Wurm", seat="B", zone="battlefield", ref="wurm-no")
        sentinel = self._add_hidden_sentinel(game_no, "B", "ttf-no-opp")
        self._add_library_cards(game_no, "A", 3, "ttf-lib-no")
        hand_before = len(game_no.state.players["A"].zones["hand"])

        pkt = self._grant_main_priority(game_no, "A", mana={"U": 1})
        act = find_legal_action(pkt, action_id=f"cast:{ttf_no.ref}")
        self.assertIsNotNone(act)
        res = game_no.act("pilot:A", {"action_id": act["id"], "targets": [wurm_no.ref], "pay": "auto"})
        self.assertTrue(res.ok, res.summary)
        self._pass_stack_checking_opponent_window(game_no, "A")

        self.assertEqual(self._stats(game_no, wurm_no), (5, 4))
        self.assertEqual(len(game_no.state.players["A"].zones["hand"]), hand_before)  # -1 cast +1 draw
        self._assert_sentinel_private(game_no, "B", sentinel)
        assert_replay_hash_match(self, self, game_no)

        # Sub-case B: controls an outlaw (Merfolk Looter, Rogue) -> -4/-0 until EOT and draw 1.
        game_out = self.session(6173002)
        ttf_out = self.add(game_out.engine, TAKE_THE_FALL, seat="A", zone="hand", ref="ttf-out")
        self.add(game_out.engine, "Merfolk Looter", seat="A", zone="battlefield", ref="rogue-a")
        wurm_out = self.add(game_out.engine, "Craw Wurm", seat="B", zone="battlefield", ref="wurm-out")
        sentinel2 = self._add_hidden_sentinel(game_out, "B", "ttf-out-opp")
        self._add_library_cards(game_out, "A", 3, "ttf-lib-out")
        hand_before_2 = len(game_out.state.players["A"].zones["hand"])

        pkt2 = self._grant_main_priority(game_out, "A", mana={"U": 1})
        act2 = find_legal_action(pkt2, action_id=f"cast:{ttf_out.ref}")
        self.assertIsNotNone(act2)
        res2 = game_out.act("pilot:A", {"action_id": act2["id"], "targets": [wurm_out.ref], "pay": "auto"})
        self.assertTrue(res2.ok, res2.summary)
        self._pass_stack_checking_opponent_window(game_out, "A")

        self.assertEqual(self._stats(game_out, wurm_out), (2, 4))
        self.assertEqual(len(game_out.state.players["A"].zones["hand"]), hand_before_2)  # -1 cast +1 draw
        self._assert_sentinel_private(game_out, "B", sentinel2)
        assert_replay_hash_match(self, self, game_out)

    def test_public_condition_spells_e2e_take_the_fall_negative_illegal_target_rollback(self) -> None:
        require_catalog_card(self, self.db, TAKE_THE_FALL)

        game = self.session(6173003)
        ttf = self.add(game.engine, TAKE_THE_FALL, seat="A", zone="hand", ref="ttf-neg")
        plains = self.add(game.engine, "Plains", seat="A", zone="battlefield", ref="plains-neg")
        sentinel = self._add_hidden_sentinel(game, "B", "ttf-neg-opp")

        pkt = self._grant_main_priority(game, "A", mana={"U": 1})
        # Illegal target: player or noncreature land cannot be targeted.
        assert_rollback_unchanged(
            self,
            game,
            lambda: game.act("pilot:A", {"action_id": f"cast:{ttf.ref}", "targets": ["B"], "pay": "auto"}),
        )
        assert_rollback_unchanged(
            self,
            game,
            lambda: game.act("pilot:A", {"action_id": f"cast:{ttf.ref}", "targets": [plains.ref], "pay": "auto"}),
        )
        self._assert_sentinel_private(game, "B", sentinel)
        assert_replay_hash_match(self, self, game)

    # ------------------------------------------------------------------
    # 4. Tallyman of Nurgle [P]
    # ------------------------------------------------------------------

    def test_public_condition_spells_e2e_tallyman_of_nurgle_one_vs_seven_died_end_step(self) -> None:
        row = require_catalog_card(self, self.db, TALLYMAN_OF_NURGLE)
        self.assertEqual(row.oracle_id, "7cc4a635-8730-4018-a8fd-b29fb5479928")

        # Sub-case A: 1 creature died this turn -> draw 1, lose 1 life at end step.
        game1 = self.session(6174001)
        self.add(game1.engine, TALLYMAN_OF_NURGLE, seat="A", zone="battlefield", ref="tal-1")
        hawk = self.add(game1.engine, "Suntail Hawk", seat="B", zone="battlefield", ref="hawk-b")
        sentinel1 = self._add_hidden_sentinel(game1, "B", "tal-1-opp")
        self._add_library_cards(game1, "A", 3, "tal-lib1")
        self._kill_creature_with_shock(game1, "B", hawk.ref, tag="one")
        hand_before_1 = len(game1.state.players["A"].zones["hand"])
        life_before_1 = game1.state.players["A"].life

        self._enter_end_step(game1, "A")
        self.assertTrue(game1.state.stack, "Expected Tallyman trigger on end step after 1 death")
        self._pass_stack_checking_opponent_window(game1, "A")
        self.assertEqual(len(game1.state.players["A"].zones["hand"]), hand_before_1 + 1)
        self.assertEqual(game1.state.players["A"].life, life_before_1 - 1)
        self._assert_sentinel_private(game1, "B", sentinel1)
        assert_replay_hash_match(self, self, game1)

        # Sub-case B: 7 creatures died this turn -> draw 7, lose 7 life at end step.
        game7 = self.session(6174002)
        self.add(game7.engine, TALLYMAN_OF_NURGLE, seat="A", zone="battlefield", ref="tal-7")
        sentinel7 = self._add_hidden_sentinel(game7, "B", "tal-7-opp")
        self._add_library_cards(game7, "A", 10, "tal-lib7")
        for idx in range(7):
            victim = self.add(game7.engine, "Suntail Hawk", seat="B", zone="battlefield", ref=f"hawk-b-{idx}")
            self._kill_creature_with_shock(game7, "B", victim.ref, tag=f"seven-{idx}")
        hand_before_7 = len(game7.state.players["A"].zones["hand"])
        life_before_7 = game7.state.players["A"].life

        self._enter_end_step(game7, "A")
        self.assertTrue(game7.state.stack, "Expected Tallyman trigger on end step after 7 deaths")
        self._pass_stack_checking_opponent_window(game7, "A")
        self.assertEqual(len(game7.state.players["A"].zones["hand"]), hand_before_7 + 7)
        self.assertEqual(game7.state.players["A"].life, life_before_7 - 7)
        self._assert_sentinel_private(game7, "B", sentinel7)
        assert_replay_hash_match(self, self, game7)

    def test_public_condition_spells_e2e_tallyman_of_nurgle_negative_no_creature_died(self) -> None:
        require_catalog_card(self, self.db, TALLYMAN_OF_NURGLE)

        game = self.session(6174003)
        self.add(game.engine, TALLYMAN_OF_NURGLE, seat="A", zone="battlefield", ref="tal-neg")
        sentinel = self._add_hidden_sentinel(game, "B", "tal-neg-opp")
        self._add_library_cards(game, "A", 3, "tal-lib-neg")
        hand_before = len(game.state.players["A"].zones["hand"])
        life_before = game.state.players["A"].life

        self._enter_end_step(game, "A")
        self.assertFalse(game.state.stack, "Tallyman must not trigger when no creature died")
        self.assertEqual(len(game.state.players["A"].zones["hand"]), hand_before)
        self.assertEqual(game.state.players["A"].life, life_before)
        assert_rollback_unchanged(
            self,
            game,
            lambda: game.act("pilot:C", {"action_id": "pass"}),
        )
        self._assert_sentinel_private(game, "B", sentinel)
        assert_replay_hash_match(self, self, game)

    # ------------------------------------------------------------------
    # 5. Orim's Cure [P]
    # ------------------------------------------------------------------

    def test_public_condition_spells_e2e_orims_cure_alt_cost_tap_and_prevent_4_damage(self) -> None:
        row = require_catalog_card(self, self.db, ORIMS_CURE)
        self.assertEqual(row.oracle_id, "61eacaab-625b-499c-8602-f37ad5dda138")

        game = self.session(6175001)
        cure = self.add(game.engine, ORIMS_CURE, seat="A", zone="hand", ref="oc-1")
        self.add(game.engine, "Plains", seat="A", zone="battlefield", ref="plains-a")
        bear = self.add(game.engine, "Grizzly Bears", seat="A", zone="battlefield", ref="bear-a")
        bolt = self.add(game.engine, "Lightning Bolt", seat="B", zone="hand", ref="bolt-b")
        shock = self.add(game.engine, "Shock", seat="B", zone="hand", ref="shock-b")
        sentinel = self._add_hidden_sentinel(game, "B", "orims-cure-opp")
        life_a_before = game.state.players["A"].life

        # Zero mana in pool: cast Orim's Cure via plain-alternative-ab1 tapping Grizzly Bears.
        pkt = self._grant_main_priority(game, "A", mana={})
        cure_action = find_legal_action(pkt, action_id=f"cast:{cure.ref}")
        self.assertIsNotNone(cure_action, "Orim's Cure alt cost should be offered with Plains + untapped creature")
        alt_opt = next((o for o in cure_action["cost_options"] if o["id"] == "plain-alternative-ab1"), None)
        self.assertIsNotNone(alt_opt, f"Missing plain-alternative-ab1 option in {cure_action}")
        self.assertIn(bear.ref, alt_opt["choice_schema"]["tap_cost_cards"]["legal_refs"])

        res = game.act(
            "pilot:A",
            {
                "action_id": cure_action["id"],
                "cost_option": "plain-alternative-ab1",
                "tap_cost_cards": [bear.ref],
                "targets": ["A"],
                "pay": "auto",
            },
        )
        self.assertTrue(res.ok, res.summary)
        self.assertTrue(game.state.cards[bear.object_id].tapped)
        self._pass_stack_checking_opponent_window(game, "A")
        self.assertEqual(game.state.cards[cure.object_id].zone, "graveyard")
        self._assert_sentinel_private(game, "B", sentinel)

        # Lightning Bolt deals 3 -> all 3 prevented (1 shield left).
        pkt_b = self._grant_main_priority(game, "B", mana={"R": 2})
        bolt_act = find_legal_action(pkt_b, action_id=f"cast:{bolt.ref}")
        self.assertIsNotNone(bolt_act)
        res_bolt = game.act("pilot:B", {"action_id": bolt_act["id"], "targets": ["A"], "pay": "auto"})
        self.assertTrue(res_bolt.ok, res_bolt.summary)
        self.resolve(game)
        self.assertEqual(game.state.players["A"].life, life_a_before)

        # Shock deals 2 -> 1 prevented, 1 damage gets through (total prevented == 4).
        pkt_b2 = self._grant_main_priority(game, "B", mana={"R": 1})
        shock_act = find_legal_action(pkt_b2, action_id=f"cast:{shock.ref}")
        self.assertIsNotNone(shock_act)
        res_shock = game.act("pilot:B", {"action_id": shock_act["id"], "targets": ["A"], "pay": "auto"})
        self.assertTrue(res_shock.ok, res_shock.summary)
        self.resolve(game)
        self.assertEqual(game.state.players["A"].life, life_a_before - 1)
        self._assert_sentinel_private(game, "B", sentinel)
        assert_replay_hash_match(self, self, game)

    def test_public_condition_spells_e2e_orims_cure_negative_no_plains_and_tapped_creature_rollback(self) -> None:
        require_catalog_card(self, self.db, ORIMS_CURE)

        # Sub-case A: no Plains (untapped creature, no mana) -> alt cost rejected, state unchanged.
        game_no_plains = self.session(6175002)
        cure = self.add(game_no_plains.engine, ORIMS_CURE, seat="A", zone="hand", ref="oc-np")
        bear = self.add(game_no_plains.engine, "Grizzly Bears", seat="A", zone="battlefield", ref="bear-np")
        sentinel = self._add_hidden_sentinel(game_no_plains, "B", "oc-np-opp")
        pkt = self._grant_main_priority(game_no_plains, "A", mana={})
        self.assertIsNone(find_legal_action(pkt, action_id=f"cast:{cure.ref}"))
        assert_rollback_unchanged(
            self,
            game_no_plains,
            lambda: game_no_plains.act(
                "pilot:A",
                {
                    "action_id": f"cast:{cure.ref}",
                    "cost_option": "plain-alternative-ab1",
                    "tap_cost_cards": [bear.ref],
                    "targets": ["A"],
                    "pay": "auto",
                },
            ),
        )
        self.assertFalse(game_no_plains.state.cards[bear.object_id].tapped)
        self._assert_sentinel_private(game_no_plains, "B", sentinel)
        assert_replay_hash_match(self, self, game_no_plains)

        # Sub-case B: Plains present, creature already tapped (no mana) -> alt cost rejected.
        game_tapped = self.session(6175003)
        cure2 = self.add(game_tapped.engine, ORIMS_CURE, seat="A", zone="hand", ref="oc-tap")
        self.add(game_tapped.engine, "Plains", seat="A", zone="battlefield", ref="plains-tap")
        bear2 = self.add(game_tapped.engine, "Grizzly Bears", seat="A", zone="battlefield", ref="bear-tap")
        bear2.tapped = True
        pkt2 = self._grant_main_priority(game_tapped, "A", mana={})
        self.assertIsNone(find_legal_action(pkt2, action_id=f"cast:{cure2.ref}"))
        assert_rollback_unchanged(
            self,
            game_tapped,
            lambda: game_tapped.act(
                "pilot:A",
                {
                    "action_id": f"cast:{cure2.ref}",
                    "cost_option": "plain-alternative-ab1",
                    "tap_cost_cards": [bear2.ref],
                    "targets": ["A"],
                    "pay": "auto",
                },
            ),
        )
        assert_replay_hash_match(self, self, game_tapped)

    # ------------------------------------------------------------------
    # 6. Lashknife [P]
    # ------------------------------------------------------------------

    def test_public_condition_spells_e2e_lashknife_alt_cost_tap_and_first_strike(self) -> None:
        row = require_catalog_card(self, self.db, LASHKNIFE)
        self.assertEqual(row.oracle_id, "98d790c0-985f-44a4-b247-0951beea7637")

        game = self.session(6176001)
        lk = self.add(game.engine, LASHKNIFE, seat="A", zone="hand", ref="lk-1")
        self.add(game.engine, "Plains", seat="A", zone="battlefield", ref="plains-lk")
        bear = self.add(game.engine, "Grizzly Bears", seat="A", zone="battlefield", ref="bear-lk")
        sentinel = self._add_hidden_sentinel(game, "B", "lashknife-opp")

        pkt = self._grant_main_priority(game, "A", mana={})
        lk_action = find_legal_action(pkt, action_id=f"cast:{lk.ref}")
        self.assertIsNotNone(lk_action, "Lashknife alt cost should be offered with Plains + untapped creature")
        alt_opt = next((o for o in lk_action["cost_options"] if o["id"] == "plain-alternative-ab1"), None)
        self.assertIsNotNone(alt_opt)
        self.assertIn(bear.ref, alt_opt["choice_schema"]["tap_cost_cards"]["legal_refs"])

        res = game.act(
            "pilot:A",
            {
                "action_id": lk_action["id"],
                "cost_option": "plain-alternative-ab1",
                "tap_cost_cards": [bear.ref],
                "targets": [bear.ref],
                "pay": "auto",
            },
        )
        self.assertTrue(res.ok, res.summary)
        self.assertTrue(game.state.cards[bear.object_id].tapped)
        self._pass_stack_checking_opponent_window(game, "A")

        lk_live = game.state.cards[lk.object_id]
        self.assertEqual(lk_live.zone, "battlefield")
        self.assertEqual(lk_live.attached_to, bear.object_id)
        keywords = {kw.casefold() for kw in game.engine._combat_keywords(game.state.cards[bear.object_id])}
        self.assertIn("first strike", keywords)
        self._assert_sentinel_private(game, "B", sentinel)
        assert_replay_hash_match(self, self, game)

    def test_public_condition_spells_e2e_lashknife_negative_no_plains_and_illegal_target_rollback(self) -> None:
        require_catalog_card(self, self.db, LASHKNIFE)

        # Sub-case A: no Plains (and no mana) -> alt cost rejected, creature stays untapped.
        game_np = self.session(6176002)
        lk = self.add(game_np.engine, LASHKNIFE, seat="A", zone="hand", ref="lk-np")
        bear = self.add(game_np.engine, "Grizzly Bears", seat="A", zone="battlefield", ref="bear-lk-np")
        sentinel = self._add_hidden_sentinel(game_np, "B", "lk-np-opp")
        pkt = self._grant_main_priority(game_np, "A", mana={})
        self.assertIsNone(find_legal_action(pkt, action_id=f"cast:{lk.ref}"))
        assert_rollback_unchanged(
            self,
            game_np,
            lambda: game_np.act(
                "pilot:A",
                {
                    "action_id": f"cast:{lk.ref}",
                    "cost_option": "plain-alternative-ab1",
                    "tap_cost_cards": [bear.ref],
                    "targets": [bear.ref],
                    "pay": "auto",
                },
            ),
        )
        self.assertFalse(game_np.state.cards[bear.object_id].tapped)
        self._assert_sentinel_private(game_np, "B", sentinel)
        assert_replay_hash_match(self, self, game_np)

        # Sub-case B: with Plains and mana, illegal non-creature targets are rejected cleanly.
        game_bad = self.session(6176003)
        lk2 = self.add(game_bad.engine, LASHKNIFE, seat="A", zone="hand", ref="lk-bad")
        plains = self.add(game_bad.engine, "Plains", seat="A", zone="battlefield", ref="plains-lk-bad")
        self.add(game_bad.engine, "Grizzly Bears", seat="A", zone="battlefield", ref="bear-lk-bad")
        self._grant_main_priority(game_bad, "A", mana={"W": 1, "C": 1})
        assert_rollback_unchanged(
            self,
            game_bad,
            lambda: game_bad.act(
                "pilot:A",
                {"action_id": f"cast:{lk2.ref}", "targets": ["B"], "pay": "auto"},
            ),
        )
        assert_rollback_unchanged(
            self,
            game_bad,
            lambda: game_bad.act(
                "pilot:A",
                {"action_id": f"cast:{lk2.ref}", "targets": [plains.ref], "pay": "auto"},
            ),
        )
        assert_replay_hash_match(self, self, game_bad)


if __name__ == "__main__":
    unittest.main()
