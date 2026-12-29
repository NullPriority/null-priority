"""Catalog E2E tests for Gleancrawler, Graceful Antelope, and Scapegoat.

Wave 11 Packet 5 (Toxic Stench dropped — already in already-delivered.json):
- Gleancrawler (bb7389fa-ab01-4ca2-bd18-03cf5b4cedf6) [C]
  Exact on ``commander_review`` (``commander_duel`` omits
  ``zone.move.current_turn_graveyard_arrivals``).
- Graceful Antelope (8dac693b-c5c5-4d80-9739-a3b95949a213) [P]
  Exact on both ``commander_review`` and ``commander_duel``.
- Scapegoat (04eb4fc0-0cc5-44f1-af5a-44579125d5c2) [C]
  1-line hub gap in ``quorune/rules/special_node_shapes.py``:
  ``any_number_target_node_capabilities`` drops ``cost_schema`` so
  ``casting.additional_cost.fixed_sacrifice`` is omitted and
  ``mechanic:cr-601-casting-spells`` remains uncovered. Once patched, the
  live E2E assertion path executes automatically through unmodified
  ``packet["decision"]["ctx"]["legal"]["actions"]`` -> ``game.act(...)``.
"""

from __future__ import annotations

from dataclasses import replace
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
from quorune.model import CombatState
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import load_default_capability_registry
from quorune.turn_step_owner import TURN_STEPS


GLEANCRAWLER = "Gleancrawler"
GLEANCRAWLER_ORACLE_ID = "bb7389fa-ab01-4ca2-bd18-03cf5b4cedf6"

GRACEFUL_ANTELOPE = "Graceful Antelope"
GRACEFUL_ANTELOPE_ORACLE_ID = "8dac693b-c5c5-4d80-9739-a3b95949a213"

SCAPEGOAT = "Scapegoat"
SCAPEGOAT_ORACLE_ID = "04eb4fc0-0cc5-44f1-af5a-44579125d5c2"


class BounceAndThresholdRemovalE2ETests(InheritedNativeFixture, unittest.TestCase):
    """Real catalog E2E tests for Gleancrawler, Graceful Antelope, and Scapegoat."""

    register_fixture_cards_on_add = True

    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(active_card_db_path())
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(
            "Wave 11 Packet 5 catalog E2E",
            [
                DeckEntry("Isamaru, Hound of Konda", 1, "commander"),
                DeckEntry("Plains", 30),
            ],
            ["Isamaru, Hound of Konda"],
        )

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def _add_hidden_sentinel(self, game, seat: str, slug: str) -> str:
        sentinel_ref = make_unique_sentinel(slug)
        card = self.add(game.engine, "Plains", seat=seat, zone="hand", ref=sentinel_ref)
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

    def _pass_stack_checking_opponent_window(self, game, caster: str) -> None:
        self.assertTrue(game.state.stack, "Expected spell or trigger on the stack")
        self.assertEqual(game.state.pending_decision.kind, "priority")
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
        self.assertTrue(seen_opponent, "Expected an opponent priority window before resolution")

    def _cast_and_resolve_single_target(
        self,
        game,
        seat: str,
        spell_name: str,
        target_ref: str,
        *,
        mana: dict[str, int],
        ref: str,
    ):
        spell = self.add(game.engine, spell_name, seat=seat, zone="hand", ref=ref)
        pkt = self._grant_main_priority(game, seat, mana=mana)
        action = find_legal_action(pkt, action_id=f"cast:{spell.ref}")
        self.assertIsNotNone(action, f"Missing cast action for {spell_name} ({spell.ref})")
        res = game.act(f"pilot:{seat}", {"action_id": action["id"], "targets": [target_ref], "pay": "auto"})
        self.assertTrue(res.ok, res.summary)
        self._pass_stack_checking_opponent_window(game, seat)
        return spell

    def _enter_end_step(self, game, seat: str = "A") -> None:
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

    def _enter_declare_attackers(self, game, seat: str = "A") -> dict:
        engine = game.engine
        engine.permissions.invalidate_current()
        state = engine.state
        state.pending_decision = None
        state.priority_player = None
        state.priority_passes = []
        state.started = True
        state.active_player = state.last_normal_turn_player = seat
        if state.current_turn is not None:
            state.current_turn = replace(state.current_turn, player=seat)
        state.phase = "combat"
        state.step = "declare_attackers"
        state.phase_index = TURN_STEPS.index(("combat", "declare_attackers"))
        state.combat = CombatState()
        engine._issue_attackers()
        return game.packet(f"pilot:{seat}", full=True)

    def _advance_to_optional_or_idle(self, game, *, max_steps: int = 32):
        for _ in range(max_steps):
            pending = game.state.pending_decision
            if pending is None:
                return None, None
            principals = list(game.pending_principals())
            if not principals:
                return None, None
            principal = principals[0]
            if pending.kind != "priority":
                return principal, game.packet(principal, full=True)
            if not game.state.stack and game.state.step == "postcombat_main":
                return None, None
            res = game.act(principal, {"a": "pass"})
            self.assertTrue(res.ok, res.summary)
        self.fail("Timed out advancing combat/trigger stack to optional decision")

    def _choose_optional_decision(self, game, principal: str, pkt: dict, *, accept: bool) -> None:
        decision = pkt.get("decision") or {}
        actions = list(
            decision.get("legal_actions")
            or (decision.get("ctx") or {}).get("legal_actions")
            or (decision.get("ctx") or {}).get("legal", {}).get("actions")
            or ()
        )
        self.assertTrue(actions, f"Expected optional decision actions in {decision!r}")
        for action in actions:
            choice_schema = action.get("choice_schema") or {}
            if choice_schema.get("field") == "choice":
                legal_values = tuple(choice_schema.get("legal_values") or ())
                target = "apply" if accept else "decline"
                self.assertIn(target, legal_values, f"Missing {target!r} in {legal_values!r}")
                res = game.act(principal, {"a": "choose", "choice": target})
                self.assertTrue(res.ok, res.summary)
                return
        self.fail(f"Could not map accept={accept} onto optional decision: {decision!r}")

    def _effective_subtypes(self, game, card) -> set[str]:
        data = game.engine._effective_card_data(card)
        type_line = str(data.get("type_line") or "")
        _, _, right = type_line.partition("—")
        return {part.strip() for part in right.split() if part.strip()}

    # ------------------------------------------------------------------
    # 1. Gleancrawler [C]
    # ------------------------------------------------------------------

    def test_bounce_and_threshold_removal_e2e_gleancrawler_end_step_returns_only_this_turn_creatures(self) -> None:
        record = require_catalog_card(self, self.db, GLEANCRAWLER)
        self.assertEqual(record.oracle_id, GLEANCRAWLER_ORACLE_ID)

        ir_review = compile_oracle_card(
            record,
            capability_registry=self.registry,
            capability_profile="commander_review",
        )
        self.assertEqual(ir_review.status, "exact", ir_review.material_residuals)
        self.assertEqual(ir_review.material_residuals, ())

        # Record honestly that commander_duel still profiles this capability separately.
        ir_duel = compile_oracle_card(
            record,
            capability_registry=self.registry,
            capability_profile="commander_duel",
        )
        if ir_duel.status != "exact":
            blockers = {b for r in ir_duel.material_residuals for b in r.blockers}
            self.assertEqual(
                blockers,
                {"capability:profile:zone.move.current_turn_graveyard_arrivals:commander_duel"},
            )

        game = self.session(6175001)
        glean = self.add(game.engine, GLEANCRAWLER, seat="A", zone="hand", ref="glean-1")
        self._assert_programs_trusted(game, GLEANCRAWLER_ORACLE_ID)

        # Positive target: creature destroyed from battlefield this turn.
        died_now = self.add(game.engine, "Grizzly Bears", seat="A", zone="battlefield", ref="bear-died-now")
        # Negative control 1: noncreature artifact destroyed from battlefield this turn.
        sol_ring = self.add(game.engine, "Sol Ring", seat="A", zone="battlefield", ref="ring-died-now")
        # Negative control 2: opponent creature destroyed from battlefield this turn.
        opp_bear = self.add(game.engine, "Grizzly Bears", seat="B", zone="battlefield", ref="opp-bear-died-now")
        # Negative control 3: creature already in A's graveyard (did NOT arrive from battlefield this turn).
        old_bear = self.add(game.engine, "Grizzly Bears", seat="A", zone="graveyard", ref="bear-old-gy")

        sentinel_b = self._add_hidden_sentinel(game, "B", "gleancrawler-opp")
        self._assert_sentinel_private(game, "B", sentinel_b)

        # Cast Gleancrawler with hybrid mana {3}{B}{B}{G}.
        pkt = self._grant_main_priority(game, "A", mana={"B": 2, "G": 1, "C": 3})
        cast_act = find_legal_action(pkt, action_id=f"cast:{glean.ref}")
        self.assertIsNotNone(cast_act, f"Missing cast action for Gleancrawler in {pkt}")

        # Negative control: opponent cannot cast A's Gleancrawler.
        assert_rollback_unchanged(
            self,
            game,
            lambda: game.act("pilot:B", {"action_id": cast_act["id"], "pay": "auto"}),
        )

        res = game.act("pilot:A", {"action_id": cast_act["id"], "pay": "auto"})
        self.assertTrue(res.ok, res.summary)
        self._pass_stack_checking_opponent_window(game, "A")
        self.assertEqual(game.state.cards[glean.object_id].zone, "battlefield")
        self.assertIn("Trample", game.engine._effective_card_data(glean)["keywords"])

        # Actually destroy the three battlefield controls via real catalog spells this turn.
        self._cast_and_resolve_single_target(game, "A", "Murder", died_now.ref, mana={"B": 2, "C": 1}, ref="m-1")
        self._cast_and_resolve_single_target(game, "A", "Disenchant", sol_ring.ref, mana={"W": 1, "C": 1}, ref="d-1")
        self._cast_and_resolve_single_target(game, "A", "Murder", opp_bear.ref, mana={"B": 2, "C": 1}, ref="m-2")

        self.assertEqual(game.state.cards[died_now.object_id].zone, "graveyard")
        self.assertEqual(game.state.cards[sol_ring.object_id].zone, "graveyard")
        self.assertEqual(game.state.cards[opp_bear.object_id].zone, "graveyard")
        self.assertEqual(game.state.cards[old_bear.object_id].zone, "graveyard")

        # Advance to A's end step; Gleancrawler triggers natively.
        self._enter_end_step(game, "A")
        self.assertTrue(game.state.stack, "Expected Gleancrawler end-step trigger on stack")
        self._assert_sentinel_private(game, "B", sentinel_b)

        # Negative control: wrong principal cannot pass priority on A's window.
        active_principal = game.pending_principals()[0]
        wrong_principal = "pilot:B" if active_principal != "pilot:B" else "pilot:C"
        assert_rollback_unchanged(
            self,
            game,
            lambda: game.act(wrong_principal, {"action_id": "pass"}),
        )

        self._pass_stack_checking_opponent_window(game, "A")

        self.assertEqual(game.state.cards[died_now.object_id].zone, "hand")
        self.assertEqual(game.state.cards[old_bear.object_id].zone, "graveyard")
        self.assertEqual(game.state.cards[sol_ring.object_id].zone, "graveyard")
        self.assertEqual(game.state.cards[opp_bear.object_id].zone, "graveyard")
        self._assert_sentinel_private(game, "B", sentinel_b)
        assert_replay_hash_match(self, self, game)

    # ------------------------------------------------------------------
    # 2. Graceful Antelope [P]
    # ------------------------------------------------------------------

    def test_bounce_and_threshold_removal_e2e_graceful_antelope_plainswalk_and_land_type_until_ltb(self) -> None:
        record = require_catalog_card(self, self.db, GRACEFUL_ANTELOPE)
        self.assertEqual(record.oracle_id, GRACEFUL_ANTELOPE_ORACLE_ID)

        for profile in ("commander_review", "commander_duel"):
            ir = compile_oracle_card(
                record,
                capability_registry=self.registry,
                capability_profile=profile,
            )
            self.assertEqual(ir.status, "exact", (profile, ir.material_residuals))
            self.assertEqual(ir.material_residuals, ())

        game = self.session(6175002)
        antelope = self.add(game.engine, GRACEFUL_ANTELOPE, seat="A", zone="hand", ref="antelope-1")
        self._assert_programs_trusted(game, GRACEFUL_ANTELOPE_ORACLE_ID)

        opp_plains = self.add(game.engine, "Plains", seat="B", zone="battlefield", ref="opp-plains")
        opp_forest = self.add(game.engine, "Forest", seat="B", zone="battlefield", ref="opp-forest")
        opp_blocker = self.add(game.engine, "Grizzly Bears", seat="B", zone="battlefield", ref="opp-blocker")
        sentinel_b = self._add_hidden_sentinel(game, "B", "antelope-opp")
        life_b_before = game.state.players["B"].life

        # Cast Graceful Antelope for {2}{W}{W}.
        pkt = self._grant_main_priority(game, "A", mana={"W": 2, "C": 2})
        cast_act = find_legal_action(pkt, action_id=f"cast:{antelope.ref}")
        self.assertIsNotNone(cast_act, f"Missing cast action for Graceful Antelope in {pkt}")
        res = game.act("pilot:A", {"action_id": cast_act["id"], "pay": "auto"})
        self.assertTrue(res.ok, res.summary)
        self._pass_stack_checking_opponent_window(game, "A")
        self.assertEqual(game.state.cards[antelope.object_id].zone, "battlefield")
        antelope.acquired_control_turn_count = -1

        # Declare attackers: attack B with Graceful Antelope.
        self._enter_declare_attackers(game, "A")
        atk_res = game.act(
            "pilot:A",
            {"a": "attack", "atk": {antelope.ref: "B"}},
        )
        self.assertTrue(atk_res.ok, atk_res.summary)

        # Advance after declaring attackers; with B controlling a Plains, Plainswalk
        # leaves B with zero legal blockers so combat proceeds unblocked straight
        # into combat_damage (and if a block decision is issued, reject blocking).
        saw_block_decision = False
        principal = None
        opt_pkt = None
        for _ in range(16):
            pending = game.state.pending_decision
            if pending is None:
                break
            ps = list(game.pending_principals())
            self.assertTrue(ps, "Expected pending principal")
            principal = ps[0]
            if game.state.step == "declare_blockers" and pending.kind == "block":
                saw_block_decision = True
                assert_rollback_unchanged(
                    self,
                    game,
                    lambda: game.act(
                        "pilot:B",
                        {"a": "block", "blk": {opp_blocker.ref: antelope.ref}},
                    ),
                )
                blk_res = game.act("pilot:B", {"a": "block", "blk": {}})
                self.assertTrue(blk_res.ok, blk_res.summary)
                continue
            if pending.kind != "priority":
                opt_pkt = game.packet(principal, full=True)
                break
            r = game.act(principal, {"a": "pass"})
            self.assertTrue(r.ok, r.summary)

        self.assertFalse(
            saw_block_decision,
            "Expected Plainswalk to leave opponent with zero legal blockers",
        )
        self.assertIsNotNone(opt_pkt, "Expected Graceful Antelope trigger decision after combat damage")
        self.assertEqual(game.state.players["B"].life, life_b_before - 1)

        if opt_pkt["decision"]["kind"] == "semantic.target":
            res = game.act(principal, {"a": "choose", "targets": [opp_forest.ref]})
            self.assertTrue(res.ok, res.summary)
            principal, opt_pkt = self._advance_to_optional_or_idle(game)
            self.assertIsNotNone(opt_pkt)

        # If still on priority with a stack trigger requiring target submission was done, accept optional choice.
        self._choose_optional_decision(game, principal, opt_pkt, accept=True)
        # Drain any remaining stack items.
        for _ in range(16):
            if not game.state.stack:
                break
            ps = list(game.pending_principals())
            if not ps:
                break
            r = game.act(ps[0], {"a": "pass"})
            self.assertTrue(r.ok, r.summary)

        self.assertEqual(self._effective_subtypes(game, opp_plains), {"Plains"})
        self.assertEqual(self._effective_subtypes(game, opp_forest), {"Plains"})
        self._assert_sentinel_private(game, "B", sentinel_b)
        assert_replay_hash_match(self, self, game)

        # Destroy Graceful Antelope via Murder; target land MUST revert to Forest.
        self._cast_and_resolve_single_target(game, "B", "Murder", antelope.ref, mana={"B": 2, "C": 1}, ref="m-antelope")
        self.assertEqual(game.state.cards[antelope.object_id].zone, "graveyard")
        self.assertEqual(self._effective_subtypes(game, opp_forest), {"Forest"})
        self._assert_sentinel_private(game, "B", sentinel_b)
        assert_replay_hash_match(self, self, game)

    def test_bounce_and_threshold_removal_e2e_graceful_antelope_decline_leaves_land_unchanged(self) -> None:
        require_catalog_card(self, self.db, GRACEFUL_ANTELOPE)

        game = self.session(6175003)
        antelope = self.add(game.engine, GRACEFUL_ANTELOPE, seat="A", zone="battlefield", ref="antelope-dec")
        antelope.acquired_control_turn_count = -1
        opp_forest = self.add(game.engine, "Forest", seat="B", zone="battlefield", ref="opp-forest-dec")
        sentinel_b = self._add_hidden_sentinel(game, "B", "antelope-decline")
        life_b_before = game.state.players["B"].life

        self._enter_declare_attackers(game, "A")
        atk_res = game.act("pilot:A", {"a": "attack", "atk": {antelope.ref: "B"}})
        self.assertTrue(atk_res.ok, atk_res.summary)

        principal, opt_pkt = self._advance_to_optional_or_idle(game)
        self.assertIsNotNone(opt_pkt)
        self.assertEqual(game.state.players["B"].life, life_b_before - 1)
        if opt_pkt["decision"]["kind"] == "semantic.target":
            res = game.act(principal, {"a": "choose", "targets": [opp_forest.ref]})
            self.assertTrue(res.ok, res.summary)
            principal, opt_pkt = self._advance_to_optional_or_idle(game)
            self.assertIsNotNone(opt_pkt)

        self._choose_optional_decision(game, principal, opt_pkt, accept=False)
        for _ in range(16):
            if not game.state.stack:
                break
            ps = list(game.pending_principals())
            if not ps:
                break
            r = game.act(ps[0], {"a": "pass"})
            self.assertTrue(r.ok, r.summary)

        self.assertEqual(self._effective_subtypes(game, opp_forest), {"Forest"})
        self._assert_sentinel_private(game, "B", sentinel_b)
        assert_replay_hash_match(self, self, game)

    # ------------------------------------------------------------------
    # 3. Scapegoat [C]
    # ------------------------------------------------------------------

    def test_bounce_and_threshold_removal_e2e_scapegoat_exact_or_single_hub_blocker(self) -> None:
        record = require_catalog_card(self, self.db, SCAPEGOAT)
        self.assertEqual(record.oracle_id, SCAPEGOAT_ORACLE_ID)

        ir = compile_oracle_card(
            record,
            capability_registry=self.registry,
            capability_profile="commander_review",
        )
        if ir.status != "exact":
            # Exact 5-line hub patch required in quorune/rules/special_node_shapes.py:
            # merge fixed_additional_cost_node_capabilities(cost_schema=cost_schema)
            # when any_number_target_node_capabilities returns non-empty deps.
            self.assertEqual(len(ir.material_residuals), 1, ir.material_residuals)
            self.assertEqual(
                ir.material_residuals[0].blockers,
                ("mechanic:cr-601-casting-spells",),
            )
            node = ir.faces[0].nodes[0]
            self.assertTrue(node.lowerable)
            self.assertNotIn("casting.additional_cost.fixed_sacrifice", node.capability_dependencies)
            self.assertIn("target.cardinality.any_number", node.capability_dependencies)
            self.assertIn("permanent.return.owner_hand", node.capability_dependencies)
            return

        # Once the consolidator applies the hub patch, run the full live E2E flow.
        game = self.session(6175004)
        sg = self.add(game.engine, SCAPEGOAT, seat="A", zone="hand", ref="sg-1")
        self._assert_programs_trusted(game, SCAPEGOAT_ORACLE_ID)
        sac = self.add(game.engine, "Grizzly Bears", seat="A", zone="battlefield", ref="sac-1")
        b1 = self.add(game.engine, "Grizzly Bears", seat="A", zone="battlefield", ref="bounce-1")
        b2 = self.add(game.engine, "Isamaru, Hound of Konda", seat="A", zone="battlefield", ref="bounce-2")
        opp = self.add(game.engine, "Grizzly Bears", seat="B", zone="battlefield", ref="opp-1")
        sentinel_b = self._add_hidden_sentinel(game, "B", "scapegoat-opp")

        pkt = self._grant_main_priority(game, "A", mana={"W": 1})
        cast_act = find_legal_action(pkt, action_id=f"cast:{sg.ref}")
        self.assertIsNotNone(cast_act, f"Missing Scapegoat cast action in {pkt}")

        # Negative control: cannot target opponent's creature.
        assert_rollback_unchanged(
            self,
            game,
            lambda: game.act(
                "pilot:A",
                {
                    "action_id": cast_act["id"],
                    "sacrifice_cards": [sac.ref],
                    "targets": [opp.ref],
                    "pay": "auto",
                },
            ),
        )
        # Negative control: opponent cannot cast A's Scapegoat.
        assert_rollback_unchanged(
            self,
            game,
            lambda: game.act(
                "pilot:B",
                {
                    "action_id": cast_act["id"],
                    "sacrifice_cards": [sac.ref],
                    "targets": [b1.ref],
                    "pay": "auto",
                },
            ),
        )

        # Positive cast: sacrifice sac-1, bounce bounce-1 and bounce-2 (any number = 2).
        res = game.act(
            "pilot:A",
            {
                "action_id": cast_act["id"],
                "sacrifice_cards": [sac.ref],
                "targets": [b1.ref, b2.ref],
                "pay": "auto",
            },
        )
        self.assertTrue(res.ok, res.summary)
        self.assertEqual(game.state.cards[sac.object_id].zone, "graveyard")
        self._assert_sentinel_private(game, "B", sentinel_b)
        self._pass_stack_checking_opponent_window(game, "A")

        self.assertEqual(game.state.cards[sg.object_id].zone, "graveyard")
        self.assertEqual(game.state.cards[sac.object_id].zone, "graveyard")
        self.assertEqual(game.state.cards[b1.object_id].zone, "hand")
        self.assertEqual(game.state.cards[b2.object_id].zone, "hand")
        self.assertEqual(game.state.cards[opp.object_id].zone, "battlefield")
        self._assert_sentinel_private(game, "B", sentinel_b)
        assert_replay_hash_match(self, self, game)


if __name__ == "__main__":
    unittest.main()
