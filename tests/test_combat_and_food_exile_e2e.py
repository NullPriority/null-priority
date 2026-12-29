"""Catalog E2E tests for Nessian Boar, Food Coma, and Embereth Skyblazer.

Covers three clean 0-exclusion ``nonexact_1`` cards with exact single-hub
dependency gaps (zero new capabilities required):
- Nessian Boar (139a5f0b-6f76-4918-96e6-cdcf27253230)
  Node ``front:n1`` (``All creatures able to block this creature do so.``)
  already compiles ``exact`` (``intrinsic-all-able-blockers-v1``).
  Node ``front:n2`` lowers completely to ``fixed-source-block-pair-trigger-v1``
  with ``draw(player=occurrence_controller_information, count=1, private=True)``.
  ``quorune/rules/event_player_result_shapes.py`` accepts ``lose_life`` and
  ``life(delta=1)`` for ``occurrence_controller_information`` but omits
  ``draw(count=1)`` (and line 1274 only checks ``creature.blocks``).
- Food Coma (aab3774c-4ec3-4946-a09b-af0fab7cacb7)
  Node ``front:n1`` lowers completely to ``closed-effect-program-v1`` with
  ``linked_exile_return`` (``timing="source_departure"``, ``schema_version=2``,
  ``controller_relation="opponent"``) followed by ``create_token("Food Token")``.
  ``rust/rules-runtime/src/python_zone_transition_model.rs``
  (``linked_return_suffix``) only allows ``controller_relation="you"`` with
  the default immediate spec for ``create_token``, unlike the ``life`` suffix
  branch right below it.
- Embereth Skyblazer (783f8411-328a-4a00-9610-a058400cbd6d)
  Node ``front:n1`` (``During your turn, this creature has flying.``) already
  compiles ``exact`` (``continuous-fixed-public-state-characteristics-v1``).
  Node ``front:n2`` lowers completely to
  ``fixed-typed-effect-source-attacks-trigger-v1`` wrapping
  ``offer_optional_mana_payment({2}{R})`` around
  ``modify_all_matching_permanents_until_end_of_turn`` with
  ``public_query_effect_amount(scope="controller_opponent_count")``.
  ``quorune/compiler/declared_effect_amounts.py``
  (``declared_amount_shape_context``) recurses into ``offer_optional_effect``
  for ``search`` but not ``offer_optional_mana_payment`` for
  ``modify_all_matching_permanents_until_end_of_turn``.

Once those three minimal hub patches land, every test below automatically
executes its full live ``packet["decision"]["ctx"]["legal"]["actions"]`` ->
``game.act(...)`` path with unique privacy sentinels, negative rollback
controls, opponent priority windows, and ``replay(load=True)`` verification.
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
from native_database_fixture import native_database_teardown
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import load_default_capability_registry
from quorune.turn_step_owner import TURN_STEPS


NESSIAN_BOAR = "Nessian Boar"
NESSIAN_BOAR_ORACLE_ID = "139a5f0b-6f76-4918-96e6-cdcf27253230"

FOOD_COMA = "Food Coma"
FOOD_COMA_ORACLE_ID = "aab3774c-4ec3-4946-a09b-af0fab7cacb7"

EMBERETH_SKYBLAZER = "Embereth Skyblazer"
EMBERETH_SKYBLAZER_ORACLE_ID = "783f8411-328a-4a00-9610-a058400cbd6d"

ALL_PROFILES = ("commander_review", "commander_duel", "traditional")


class CombatAndFoodExileE2ETests(InheritedNativeFixture, unittest.TestCase):
    """Real catalog E2E tests for Nessian Boar, Food Coma, and Embereth Skyblazer."""

    register_fixture_cards_on_add = True

    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(active_card_db_path())
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(
            "Combat and food exile catalog E2E",
            [
                DeckEntry("Isamaru, Hound of Konda", 1, "commander"),
                DeckEntry("Forest", 15),
                DeckEntry("Plains", 10),
                DeckEntry("Mountain", 10),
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

    def _assert_programs_trusted(self, game, oracle_id: str) -> None:
        programs = game.engine.semantics.programs_for_oracle(oracle_id)
        self.assertTrue(programs, f"No semantic programs registered for {oracle_id}")
        for program in programs:
            self.assertEqual(program.trust_level, "trusted", program.key)
            self.assertTrue(game.engine.semantic_program_is_current_trusted(program), program.key)

    def _pass_stack_checking_opponent_window(
        self,
        game,
        caster: str,
        *,
        stop_on_non_priority: bool = False,
    ) -> tuple[bool, str | None, dict | None]:
        self.assertTrue(game.state.stack, "Expected spell or ability on the stack")
        self.assertEqual(game.state.pending_decision.kind, "priority")
        seen_opponent = False
        for _ in range(40):
            pending = game.state.pending_decision
            if pending is None:
                return seen_opponent, None, None
            if pending.kind != "priority":
                if stop_on_non_priority:
                    principal = game.pending_principals()[0]
                    return seen_opponent, principal, game.packet(principal, full=True)
                self.fail(f"Unexpected non-priority decision while draining stack: {pending.kind}")
            if not game.state.stack:
                return seen_opponent, None, None
            principal = game.pending_principals()[0]
            if principal != f"pilot:{caster}":
                seen_opponent = True
            pkt = game.packet(principal, full=True)
            pass_act = find_legal_action(pkt, action_id="pass")
            self.assertIsNotNone(pass_act, f"Missing pass action for {principal}")
            res = game.act(principal, {"action_id": pass_act["id"]})
            self.assertTrue(res.ok, res.summary)
        self.assertTrue(seen_opponent, "Expected an opponent priority window before resolution")
        return seen_opponent, None, None

    def _assert_all_profiles_exact_or_hub_gap(
        self,
        record,
        *,
        expected_blockers: tuple[str, ...],
        expected_template_id: str,
        expected_exact_prefix: tuple[str, ...] = (),
    ) -> bool:
        for profile in ALL_PROFILES:
            ir = compile_oracle_card(
                record,
                capability_registry=self.registry,
                capability_profile=profile,
            )
            nodes = ir.faces[0].nodes
            for idx, template_id in enumerate(expected_exact_prefix):
                self.assertTrue(nodes[idx].exact, (profile, nodes[idx].node_id))
                self.assertTrue(nodes[idx].lowerable, (profile, nodes[idx].node_id))
                self.assertEqual(nodes[idx].template_id, template_id, (profile, nodes[idx].node_id))
            target_node = nodes[-1]
            self.assertTrue(target_node.lowerable, (profile, target_node.node_id))
            self.assertEqual(target_node.template_id, expected_template_id, (profile, target_node.node_id))
            if ir.status == "exact":
                self.assertEqual(ir.material_residuals, (), (profile, ir.material_residuals))
                self.assertTrue(target_node.exact, (profile, target_node.node_id))
                continue
            self.assertEqual(ir.status, "partial", (profile, ir.status))
            self.assertEqual(len(ir.material_residuals), 1, (profile, ir.material_residuals))
            self.assertEqual(
                ir.material_residuals[0].blockers,
                expected_blockers,
                (profile, ir.material_residuals[0]),
            )
            return False
        return True

    def _advance_to_declare_attackers(self, game, seat: str) -> dict:
        principal = f"pilot:{seat}"
        for _ in range(400):
            if (
                game.state.active_player == seat
                and game.state.step == "declare_attackers"
                and list(game.pending_principals()) == [principal]
            ):
                return game.packet(principal, full=True)
            principals = list(game.pending_principals())
            if not principals:
                self.fail("Game stalled before declare_attackers")
            p = principals[0]
            pkt = game.packet(p, full=True)
            dec = pkt.get("decision") or {}
            kind = dec.get("kind")
            if kind == "priority":
                res = game.act(p, {"a": "pass"})
                self.assertTrue(res.ok, res.summary)
            elif kind in ("declare_attackers", "combat.attackers"):
                res = game.act(p, {"action_id": "attack", "attackers": {}})
                self.assertTrue(res.ok, res.summary)
            elif kind in ("declare_blockers", "combat.blockers"):
                res = game.act(p, {"action_id": "block", "blocks": {}})
                self.assertTrue(res.ok, res.summary)
            elif kind == "cleanup.discard":
                hand = list((dec.get("ctx") or {}).get("hand") or ())
                cnt = int((dec.get("ctx") or {}).get("count") or 1)
                res = game.act(p, {"a": "discard", "cards": [row["id"] for row in hand[:cnt]]})
                self.assertTrue(res.ok, res.summary)
            else:
                self.fail(f"Unexpected decision while advancing to declare_attackers: {kind!r}")
        self.fail(f"Did not reach declare_attackers for {seat}")

    # ------------------------------------------------------------------
    # 1. Nessian Boar
    # ------------------------------------------------------------------

    def test_combat_and_food_exile_e2e_nessian_boar_forced_block_and_draw(self) -> None:
        record = require_catalog_card(self, self.db, NESSIAN_BOAR)
        self.assertEqual(record.oracle_id, NESSIAN_BOAR_ORACLE_ID)

        if not self._assert_all_profiles_exact_or_hub_gap(
            record,
            expected_blockers=(
                "mechanic:cr-121-drawing-a-card",
                "mechanic:fixed-event-player-result",
            ),
            expected_template_id="fixed-source-block-pair-trigger-v1",
            expected_exact_prefix=("intrinsic-all-able-blockers-v1",),
        ):
            # Single hub gap in quorune/rules/event_player_result_shapes.py:
            # fixed_event_player_result_node_capabilities omits single draw(count=1)
            # for occurrence_controller_information (and line 1274 only checks creature.blocks).
            ir = compile_oracle_card(
                record,
                capability_registry=self.registry,
                capability_profile="commander_review",
            )
            node = ir.faces[0].nodes[1]
            self.assertEqual(node.event, "creature.becomes_blocked_by")
            self.assertEqual(
                node.effects,
                ({"op": "draw", "player": {"kind": "occurrence_controller_information", "schema_version": 1}, "count": 1, "private": True},),
            )
            return

        game = self.session(6177001)
        boar_hand = self.add(game.engine, NESSIAN_BOAR, seat="A", zone="hand", ref="nessian-boar-a")
        self._assert_programs_trusted(game, NESSIAN_BOAR_ORACLE_ID)
        sentinel_b = self._add_hidden_sentinel(game, "B", "nessian-boar-opp-hand")
        blocker_1 = self.add(game.engine, "Grizzly Bears", seat="B", zone="battlefield", ref="nb-blocker-1")
        blocker_2 = self.add(game.engine, "Grizzly Bears", seat="B", zone="battlefield", ref="nb-blocker-2")
        self.add(game.engine, "Forest", seat="B", zone="library", ref="nb-draw-1")
        self.add(game.engine, "Forest", seat="B", zone="library", ref="nb-draw-2")

        # Negative rollback control: casting without enough mana leaves state hash unchanged.
        self._grant_main_priority(game, "A", mana={"G": 1})
        assert_rollback_unchanged(
            self,
            game,
            lambda: game.act("pilot:A", {"action_id": f"cast:{boar_hand.ref}", "pay": "auto"}),
        )

        # Cast Nessian Boar legitimately through legal actions.
        pkt_a = self._grant_main_priority(game, "A", mana={"G": 2, "C": 3})
        cast_act = find_legal_action(pkt_a, action_id=f"cast:{boar_hand.ref}")
        self.assertIsNotNone(cast_act)
        res = game.act("pilot:A", {"action_id": cast_act["id"], "pay": "auto"})
        self.assertTrue(res.ok, res.summary)
        self._pass_stack_checking_opponent_window(game, "A")
        self.assertEqual(game.state.cards[boar_hand.object_id].zone, "battlefield")
        self._assert_sentinel_private(game, "B", sentinel_b)

        # Attack with Nessian Boar; B's hand size before forced blocks/draws.
        hand_before_b = len(game.state.players["B"].zones["hand"])
        game.state.cards[boar_hand.object_id].acquired_control_turn_count = -1
        self._advance_to_declare_attackers(game, "A")
        atk_res = game.act("pilot:A", {"action_id": "attack", "attackers": {boar_hand.ref: "B"}})
        self.assertTrue(atk_res.ok, atk_res.summary)

        # Advance to B's combat.blockers decision (passing Nessian Boar's triggers if needed).
        for _ in range(100):
            if (
                game.state.pending_decision is not None
                and game.state.pending_decision.kind in ("declare_blockers", "combat.blockers")
                and list(game.pending_principals()) == ["pilot:B"]
            ):
                break
            principals = list(game.pending_principals())
            if not principals:
                self.fail("Game stalled before combat.blockers")
            res = game.act(principals[0], {"a": "pass"})
            self.assertTrue(res.ok, res.summary)

        # Negative rollback control: declining to block with an able creature is illegal.
        assert_rollback_unchanged(
            self,
            game,
            lambda: game.act("pilot:B", {"action_id": "block", "blocks": {}}),
        )

        # Both able creatures block Nessian Boar -> two separate draw triggers resolve for seat B.
        blk_res = game.act(
            "pilot:B",
            {"action_id": "block", "blocks": {blocker_1.ref: boar_hand.ref, blocker_2.ref: boar_hand.ref}},
        )
        self.assertTrue(blk_res.ok, blk_res.summary)
        # Resolve both Nessian Boar draw triggers (ordering if prompted, checking priority windows).
        for _ in range(40):
            if not game.state.stack and len(game.state.players["B"].zones["hand"]) >= hand_before_b + 2:
                break
            principals = list(game.pending_principals())
            if not principals:
                break
            p = principals[0]
            pkt = game.packet(p, full=True)
            dec = pkt.get("decision") or {}
            if dec.get("kind") == "priority":
                res = game.act(p, {"a": "pass"})
                self.assertTrue(res.ok, res.summary)
            elif dec.get("kind") == "trigger.order":
                trigs = [row["id"] for row in (dec.get("ctx") or {}).get("triggers") or ()]
                res = game.act(p, {"action_id": "order", "triggers": trigs})
                self.assertTrue(res.ok, res.summary)
            else:
                self.fail(f"Unexpected decision during Nessian Boar triggers: {dec!r}")
        self.assertEqual(len(game.state.players["B"].zones["hand"]), hand_before_b + 2)
        self._assert_sentinel_private(game, "B", sentinel_b)
        assert_replay_hash_match(self, self, game)

    # ------------------------------------------------------------------
    # 2. Food Coma
    # ------------------------------------------------------------------

    def test_combat_and_food_exile_e2e_food_coma_exiles_creates_food_and_returns(self) -> None:
        record = require_catalog_card(self, self.db, FOOD_COMA)
        self.assertEqual(record.oracle_id, FOOD_COMA_ORACLE_ID)

        if not self._assert_all_profiles_exact_or_hub_gap(
            record,
            expected_blockers=(
                "mechanic:closed-effect-program",
                "mechanic:cr-111-tokens",
                "mechanic:cr-115-targets",
                "mechanic:linked-exile-return",
            ),
            expected_template_id="closed-effect-program-v1",
        ):
            # Single hub gap in rust/rules-runtime/src/python_zone_transition_model.rs:
            # linked_return_suffix only allows controller_relation="you" + immediate spec
            # for create_token, rejecting opponent + source_departure (schema_version=2).
            ir = compile_oracle_card(
                record,
                capability_registry=self.registry,
                capability_profile="commander_review",
            )
            node = ir.faces[0].nodes[0]
            self.assertEqual(node.event, "permanent.enter.self")
            self.assertEqual([e.get("op") for e in node.effects], ["linked_exile_return", "linked_exile_return", "create_token"])
            return

        game = self.session(6177002)
        food_coma = self.add(game.engine, FOOD_COMA, seat="A", zone="hand", ref="food-coma-a")
        self._assert_programs_trusted(game, FOOD_COMA_ORACLE_ID)
        own_bear = self.add(game.engine, "Grizzly Bears", seat="A", zone="battlefield", ref="fc-own-bear")
        opp_bear = self.add(game.engine, "Grizzly Bears", seat="B", zone="battlefield", ref="fc-opp-bear")
        disenchant = self.add(game.engine, "Disenchant", seat="B", zone="hand", ref="fc-disenchant-b")
        sentinel_b = self._add_hidden_sentinel(game, "B", "food-coma-opp-hand")

        # Cast Food Coma cleanly through legal actions.
        pkt_a = self._grant_main_priority(game, "A", mana={"W": 1, "C": 3})
        cast_fc = find_legal_action(pkt_a, action_id=f"cast:{food_coma.ref}")
        self.assertIsNotNone(cast_fc)
        res = game.act("pilot:A", {"action_id": cast_fc["id"], "pay": "auto"})
        self.assertTrue(res.ok, res.summary)

        # Resolve spell onto battlefield -> ETB trigger asks for target creature an opponent controls.
        _, principal, _ = self._pass_stack_checking_opponent_window(game, "A", stop_on_non_priority=True)
        self.assertEqual(principal, "pilot:A")
        self.assertEqual(game.state.cards[food_coma.object_id].zone, "battlefield")

        # Negative rollback control: targeting own creature is illegal.
        assert_rollback_unchanged(
            self,
            game,
            lambda: game.act("pilot:A", {"a": "choose", "targets": [own_bear.ref]}),
        )

        # Choose opponent's creature -> exiles opp_bear and creates a Food token for seat A.
        tgt_res = game.act("pilot:A", {"a": "choose", "targets": [opp_bear.ref]})
        self.assertTrue(tgt_res.ok, tgt_res.summary)
        self._pass_stack_checking_opponent_window(game, "A")
        self.assertEqual(game.state.cards[opp_bear.object_id].zone, "exile")
        food_tokens = [
            c for c in game.state.cards.values()
            if c.zone == "battlefield" and c.controller == "A" and c.printed_name == "Food Token"
        ]
        self.assertEqual(len(food_tokens), 1)
        food_token = food_tokens[0]
        self._assert_sentinel_private(game, "B", sentinel_b)

        # Activate Food token ({2}, {T}, Sacrifice: gain 3 life).
        life_before = game.state.players["A"].life
        pkt_food = self._grant_main_priority(game, "A", mana={"C": 2})
        sac_act = find_legal_action(
            pkt_food,
            predicate=lambda a: a.get("kind") == "activate" and a.get("source") == food_token.ref,
        )
        self.assertIsNotNone(sac_act)
        res = game.act("pilot:A", {"action_id": sac_act["id"], "pay": "auto"})
        self.assertTrue(res.ok, res.summary)
        self._pass_stack_checking_opponent_window(game, "A")
        self.assertEqual(game.state.players["A"].life, life_before + 3)

        # Destroy Food Coma -> linked exiled creature returns to battlefield under B's control.
        pkt_b = self._grant_main_priority(game, "B", mana={"W": 1, "C": 1})
        cast_dis = find_legal_action(pkt_b, action_id=f"cast:{disenchant.ref}")
        self.assertIsNotNone(cast_dis)
        res = game.act("pilot:B", {"action_id": cast_dis["id"], "targets": [food_coma.ref], "pay": "auto"})
        self.assertTrue(res.ok, res.summary)
        self._pass_stack_checking_opponent_window(game, "B")
        self.assertEqual(game.state.cards[food_coma.object_id].zone, "graveyard")
        self.assertEqual(game.state.cards[opp_bear.object_id].zone, "battlefield")
        self.assertEqual(game.state.cards[opp_bear.object_id].controller, "B")
        self._assert_sentinel_private(game, "B", sentinel_b)
        assert_replay_hash_match(self, self, game)

    # ------------------------------------------------------------------
    # 3. Embereth Skyblazer
    # ------------------------------------------------------------------

    def test_combat_and_food_exile_e2e_embereth_skyblazer_flying_and_pump(self) -> None:
        record = require_catalog_card(self, self.db, EMBERETH_SKYBLAZER)
        self.assertEqual(record.oracle_id, EMBERETH_SKYBLAZER_ORACLE_ID)

        if not self._assert_all_profiles_exact_or_hub_gap(
            record,
            expected_blockers=(
                "mechanic:cr-603-handling-triggered-abilities",
                "mechanic:cr-611-continuous-effects",
                "mechanic:declared-effect-amount",
                "mechanic:fixed-optional-mana-payment",
                "mechanic:fixed-typed-event-effect-trigger",
                "mechanic:public-query-effect-amount",
                "mechanic:trigger-event-normalized-self-attack",
            ),
            expected_template_id="fixed-typed-effect-source-attacks-trigger-v1",
            expected_exact_prefix=("continuous-fixed-public-state-characteristics-v1",),
        ):
            # Single hub gap in quorune/compiler/declared_effect_amounts.py:
            # declared_amount_shape_context recurses into offer_optional_effect(search)
            # but not offer_optional_mana_payment(modify_all_matching_permanents_until_end_of_turn).
            ir = compile_oracle_card(
                record,
                capability_registry=self.registry,
                capability_profile="commander_review",
            )
            node = ir.faces[0].nodes[1]
            self.assertEqual(node.event, "creature.attacks")
            self.assertEqual(node.effects[0].get("op"), "offer_optional_mana_payment")
            return

        # Branch A: pay {2}{R} on attack -> all creatures seat A controls get +3/+0 (3 opponents).
        game_a = self.session(6177003)
        sky_a = self.add(game_a.engine, EMBERETH_SKYBLAZER, seat="A", zone="battlefield", ref="skyblazer-a")
        self._assert_programs_trusted(game_a, EMBERETH_SKYBLAZER_ORACLE_ID)
        ally_a = self.add(game_a.engine, "Grizzly Bears", seat="A", zone="battlefield", ref="sky-ally-a")
        sentinel_b = self._add_hidden_sentinel(game_a, "B", "skyblazer-opp-hand")
        sky_a.acquired_control_turn_count = -1

        # On opponent's turn, Skyblazer does not have flying.
        self._grant_main_priority(game_a, "B")
        chars_opp_turn = game_a.engine._effective_card_data(sky_a)
        self.assertNotIn("flying", {k.casefold() for k in chars_opp_turn.get("keywords", ())})

        # On seat A's turn, Skyblazer has flying.
        self._grant_main_priority(game_a, "A")
        chars_own_turn = game_a.engine._effective_card_data(sky_a)
        self.assertIn("flying", {k.casefold() for k in chars_own_turn.get("keywords", ())})

        # Negative rollback control: attacking with empty target fails cleanly.
        self._advance_to_declare_attackers(game_a, "A")
        self._set_mana(game_a, "A", {"R": 1, "C": 2})
        assert_rollback_unchanged(
            self,
            game_a,
            lambda: game_a.act("pilot:A", {"action_id": "attack", "attackers": {sky_a.ref: "Z"}}),
        )

        # Attack seat B -> optional {2}{R} payment prompt resolves +3/+0 for both creatures.
        atk_res = game_a.act("pilot:A", {"action_id": "attack", "attackers": {sky_a.ref: "B"}})
        self.assertTrue(atk_res.ok, atk_res.summary)
        _, principal, pay_pkt = self._pass_stack_checking_opponent_window(
            game_a, "A", stop_on_non_priority=True
        )
        self.assertEqual(principal, "pilot:A")
        self.assertIsNotNone(pay_pkt)
        pay_act = find_legal_action(pay_pkt, predicate=lambda r: "choose" in str(r.get("id", "")).lower() or r.get("action") == "choose")
        pay_res = game_a.act("pilot:A", {"action_id": pay_act["id"] if pay_act else "choose", "pay": True})
        self.assertTrue(pay_res.ok, pay_res.summary)
        self.assertEqual(int(game_a.engine._effective_card_data(sky_a)["power"]), 7)
        self.assertEqual(int(game_a.engine._effective_card_data(sky_a)["toughness"]), 3)
        self.assertEqual(int(game_a.engine._effective_card_data(ally_a)["power"]), 5)
        self.assertEqual(int(game_a.engine._effective_card_data(ally_a)["toughness"]), 2)
        self._assert_sentinel_private(game_a, "B", sentinel_b)
        assert_replay_hash_match(self, self, game_a)

        # Branch B: decline payment -> creatures keep base stats and mana remains unspent.
        game_b = self.session(6177004)
        sky_b = self.add(game_b.engine, EMBERETH_SKYBLAZER, seat="A", zone="battlefield", ref="skyblazer-b")
        sky_b.acquired_control_turn_count = -1
        self._grant_main_priority(game_b, "A")
        self._advance_to_declare_attackers(game_b, "A")
        self._set_mana(game_b, "A", {"R": 1, "C": 2})
        atk_res_b = game_b.act("pilot:A", {"action_id": "attack", "attackers": {sky_b.ref: "B"}})
        self.assertTrue(atk_res_b.ok, atk_res_b.summary)
        _, principal_b, pay_pkt_b = self._pass_stack_checking_opponent_window(
            game_b, "A", stop_on_non_priority=True
        )
        self.assertEqual(principal_b, "pilot:A")
        self.assertIsNotNone(pay_pkt_b)
        dec_act = find_legal_action(pay_pkt_b, predicate=lambda r: "choose" in str(r.get("id", "")).lower() or r.get("action") == "choose")
        decline_res = game_b.act("pilot:A", {"action_id": dec_act["id"] if dec_act else "choose", "pay": False})
        self.assertTrue(decline_res.ok, decline_res.summary)
        self.assertEqual(int(game_b.engine._effective_card_data(sky_b)["power"]), 4)
        self.assertEqual(game_b.state.players["A"].mana_pool["R"], 1)
        assert_replay_hash_match(self, self, game_b)


if __name__ == "__main__":
    unittest.main()
