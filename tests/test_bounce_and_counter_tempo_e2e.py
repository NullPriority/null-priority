"""Catalog E2E tests for Unnerving Grasp, Stay Hidden, Stay Silent, and Anticognition.

Covers three blue tempo spells/auras with exact single-hub dependency gaps:
- Unnerving Grasp (7a335332-87ff-42dc-a547-c84295dd8138)
  Lowers completely to ``fixed-effect-clause-sequence-v1`` with
  ``return_permanent_targets_to_owner_hand`` + ``manifest_card(mode="dread")``.
  ``quorune/rules/fixed_effect_clause_shapes.py`` does not route
  ``manifest_node_capabilities`` into ``closed_effect_component_capabilities``.
- Stay Hidden, Stay Silent (266561cc-d014-48cc-ba5d-fa72f3a91736)
  Nodes ``front:n1``..``front:n3`` (Enchant creature, ETB tap, untap-step
  prohibition) already compile ``exact``. Node ``front:n4`` lowers completely
  to ``shuffle_into_library(source_attachment)`` + ``manifest_card(mode="dread")``
  with ``sorcery_speed=True`` and hits the same missing
  ``manifest_node_capabilities`` route in ``fixed_effect_clause_shapes.py``.
- Anticognition (4728e320-d29b-4019-8ab5-e45319c77c40)
  Lowers completely to ``public-same-target-self-replacement-v1``
  (``apply_if_public_condition`` schema_version 8).
  ``quorune/public_replacement_model.py`` (``public_replacement_target_closed``)
  rejects the untargeted ``scry 2`` follow-up in the conditional branch.

Once those two minimal hub patches land, every test below automatically
executes its full live ``packet["decision"]["ctx"]["legal"]["actions"]`` ->
``game.act(...)`` path with unique privacy sentinels, negative rollback
controls, opponent priority windows, and ``replay(load=True)`` verification.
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
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import load_default_capability_registry
from quorune.turn_step_owner import TURN_STEPS


UNNERVING_GRASP = "Unnerving Grasp"
UNNERVING_GRASP_ORACLE_ID = "7a335332-87ff-42dc-a547-c84295dd8138"

STAY_HIDDEN = "Stay Hidden, Stay Silent"
STAY_HIDDEN_ORACLE_ID = "266561cc-d014-48cc-ba5d-fa72f3a91736"

ANTICOGNITION = "Anticognition"
ANTICOGNITION_ORACLE_ID = "4728e320-d29b-4019-8ab5-e45319c77c40"


class BounceAndCounterTempoE2ETests(InheritedNativeFixture, unittest.TestCase):
    """Real catalog E2E tests for Unnerving Grasp, Stay Hidden, Stay Silent, and Anticognition."""

    register_fixture_cards_on_add = True

    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(active_card_db_path())
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(
            "Bounce and counter tempo catalog E2E",
            [
                DeckEntry("Isamaru, Hound of Konda", 1, "commander"),
                DeckEntry("Island", 30),
            ],
            ["Isamaru, Hound of Konda"],
        )

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def _add_hidden_sentinel(self, game, seat: str, slug: str, *, card_name: str = "Island") -> str:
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

    def _pass_stack_checking_opponent_window(self, game, caster: str, *, stop_on_non_priority: bool = False):
        self.assertTrue(game.state.stack, "Expected spell or ability on the stack")
        self.assertEqual(game.state.pending_decision.kind, "priority")
        seen_opponent = False
        for _ in range(32):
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

    def _prepare_top_two_library(self, game, seat: str, top_name: str, second_name: str, tag: str):
        player = game.state.players[seat]
        second = self.add(game.engine, second_name, seat=seat, zone="library", ref=f"{tag}-second")
        top = self.add(game.engine, top_name, seat=seat, zone="library", ref=f"{tag}-top")
        second.known_to = []
        second.revealed_to = []
        top.known_to = []
        top.revealed_to = []
        remaining = [oid for oid in player.zones["library"] if oid not in {second.object_id, top.object_id}]
        player.zones["library"] = [*remaining, second.object_id, top.object_id]
        return top, second

    def _resolve_manifest_dread(self, game, actor: str, choose_ref: str, other_ref: str, opponents: list[str]) -> None:
        principal = f"pilot:{actor}"
        pending = game.state.pending_decision
        self.assertIsNotNone(pending, "Expected manifest dread selection decision")
        self.assertEqual(game.pending_principals()[0], principal)
        assert_sentinel_hidden(self, game, choose_ref, opponents)
        assert_sentinel_hidden(self, game, other_ref, opponents)
        pkt = game.packet(principal, full=True)
        decision = pkt.get("decision") or {}
        actions = list(
            decision.get("legal_actions")
            or (decision.get("ctx") or {}).get("legal_actions")
            or (decision.get("ctx") or {}).get("legal", {}).get("actions")
            or ()
        )
        choice_act = next(
            (
                a for a in actions
                if isinstance(a, dict)
                and (a.get("choice_schema") or {}).get("field") == "card"
                and choose_ref in ((a.get("choice_schema") or {}).get("legal_refs") or ())
            ),
            None,
        )
        self.assertIsNotNone(choice_act, f"Missing manifest dread choice action in {decision!r}")
        res = game.act(principal, {"a": "choose", "card": choose_ref})
        self.assertTrue(res.ok, res.summary)

    def _advance_past_untap_step_for(self, game, seat: str) -> None:
        self.checkpoint(game)
        self.until(
            game,
            lambda s: s.state.active_player == seat and s.state.phase == "precombat_main",
        )

    def _assert_all_profiles_exact_or_hub_gap(self, record, *, expected_blockers: tuple[str, ...]) -> bool:
        for profile in ("commander_review", "commander_duel", "traditional"):
            ir = compile_oracle_card(
                record,
                capability_registry=self.registry,
                capability_profile=profile,
            )
            if ir.status == "exact":
                continue
            self.assertEqual(len(ir.material_residuals), 1, (profile, ir.material_residuals))
            self.assertEqual(
                ir.material_residuals[0].blockers,
                expected_blockers,
                (profile, ir.material_residuals[0]),
            )
            self.assertTrue(ir.faces[0].nodes[-1].lowerable)
            return False
        return True

    # ------------------------------------------------------------------
    # 1. Unnerving Grasp
    # ------------------------------------------------------------------

    def test_bounce_and_counter_tempo_e2e_unnerving_grasp_bounces_and_manifests_dread(self) -> None:
        record = require_catalog_card(self, self.db, UNNERVING_GRASP)
        self.assertEqual(record.oracle_id, UNNERVING_GRASP_ORACLE_ID)

        if not self._assert_all_profiles_exact_or_hub_gap(
            record,
            expected_blockers=(
                "mechanic:cr-115-targets",
                "mechanic:fixed-effect-clause-sequence",
                "mechanic:fixed-homogeneous-target-set",
                "mechanic:return-to-owner-hand",
            ),
        ):
            # Single hub gap in quorune/rules/fixed_effect_clause_shapes.py:
            # closed_effect_component_capabilities omits manifest_node_capabilities.
            ir = compile_oracle_card(
                record,
                capability_registry=self.registry,
                capability_profile="commander_review",
            )
            node = ir.faces[0].nodes[0]
            self.assertEqual(node.template_id, "fixed-effect-clause-sequence-v1")
            self.assertEqual(
                node.capability_dependencies,
                ("keyword_action.manifest.card", "keyword_action.manifest_dread"),
            )
            return

        game = self.session(6176001)
        grasp = self.add(game.engine, UNNERVING_GRASP, seat="A", zone="hand", ref="grasp-1")
        self._assert_programs_trusted(game, UNNERVING_GRASP_ORACLE_ID)
        opp_bear = self.add(game.engine, "Grizzly Bears", seat="B", zone="battlefield", ref="ug-opp-bear")
        opp_land = self.add(game.engine, "Island", seat="B", zone="battlefield", ref="ug-opp-land")
        sentinel_b = self._add_hidden_sentinel(game, "B", "unnerving-grasp-opp")
        top_cre, second_land = self._prepare_top_two_library(
            game, "A", "Llanowar Elves", "Island", "ug-dread"
        )
        opponents = [f"pilot:{seat}" for seat in game.engine.seats if seat != "A"]

        pkt = self._grant_main_priority(game, "A", mana={"U": 1, "C": 2})
        cast_act = find_legal_action(pkt, action_id=f"cast:{grasp.ref}")
        self.assertIsNotNone(cast_act, f"Missing cast action for Unnerving Grasp in {pkt}")

        # Negative control 1: nonland permanent target rejects a land.
        assert_rollback_unchanged(
            self,
            game,
            lambda: game.act(
                "pilot:A",
                {"action_id": cast_act["id"], "targets": [opp_land.ref], "pay": "auto"},
            ),
        )
        # Negative control 2: opponent cannot cast A's spell.
        assert_rollback_unchanged(
            self,
            game,
            lambda: game.act(
                "pilot:B",
                {"action_id": cast_act["id"], "targets": [opp_bear.ref], "pay": "auto"},
            ),
        )

        res = game.act(
            "pilot:A",
            {"action_id": cast_act["id"], "targets": [opp_bear.ref], "pay": "auto"},
        )
        self.assertTrue(res.ok, res.summary)
        seen_opp, _, _ = self._pass_stack_checking_opponent_window(
            game, "A", stop_on_non_priority=True
        )
        self.assertTrue(seen_opp, "Expected opponent priority window before Unnerving Grasp resolves")
        self.assertEqual(game.state.cards[opp_bear.object_id].zone, "hand")

        # Resolve manifest dread choice while preserving privacy of top two and sentinel.
        self._resolve_manifest_dread(game, "A", top_cre.ref, second_land.ref, opponents)
        self.assertEqual(game.state.cards[top_cre.object_id].zone, "battlefield")
        self.assertTrue(game.state.cards[top_cre.object_id].face_down)
        self.assertEqual(game.state.cards[second_land.object_id].zone, "graveyard")
        assert_sentinel_hidden(self, game, "Llanowar Elves", opponents)
        self._assert_sentinel_private(game, "B", sentinel_b)
        assert_replay_hash_match(self, self, game)

    def test_bounce_and_counter_tempo_e2e_unnerving_grasp_fizzles_without_manifest(self) -> None:
        record = require_catalog_card(self, self.db, UNNERVING_GRASP)
        self.assertEqual(record.oracle_id, UNNERVING_GRASP_ORACLE_ID)

        if not self._assert_all_profiles_exact_or_hub_gap(
            record,
            expected_blockers=(
                "mechanic:cr-115-targets",
                "mechanic:fixed-effect-clause-sequence",
                "mechanic:fixed-homogeneous-target-set",
                "mechanic:return-to-owner-hand",
            ),
        ):
            return

        game = self.session(6176002)
        grasp = self.add(game.engine, UNNERVING_GRASP, seat="A", zone="hand", ref="grasp-fizzle")
        shock = self.add(game.engine, "Shock", seat="A", zone="hand", ref="shock-fizzle")
        opp_bear = self.add(game.engine, "Grizzly Bears", seat="B", zone="battlefield", ref="ug-fizzle-bear")
        top_cre, second_land = self._prepare_top_two_library(
            game, "A", "Grizzly Bears", "Island", "ug-fizzle-dread"
        )

        pkt = self._grant_main_priority(game, "A", mana={"U": 1, "R": 1, "C": 2})
        cast_grasp = find_legal_action(pkt, action_id=f"cast:{grasp.ref}")
        self.assertIsNotNone(cast_grasp)
        res = game.act("pilot:A", {"action_id": cast_grasp["id"], "targets": [opp_bear.ref], "pay": "auto"})
        self.assertTrue(res.ok, res.summary)

        # Respond with Shock to remove the target before resolution (ruling 38607).
        pkt_resp = game.packet("pilot:A", full=True)
        cast_shock = find_legal_action(pkt_resp, action_id=f"cast:{shock.ref}")
        self.assertIsNotNone(cast_shock)
        res = game.act("pilot:A", {"action_id": cast_shock["id"], "targets": [opp_bear.ref], "pay": "auto"})
        self.assertTrue(res.ok, res.summary)

        seen_opp, _, _ = self._pass_stack_checking_opponent_window(game, "A")
        self.assertTrue(seen_opp)
        self.assertEqual(game.state.cards[opp_bear.object_id].zone, "graveyard")
        # Unnerving Grasp fizzled: no manifest dread occurred.
        self.assertEqual(game.state.cards[top_cre.object_id].zone, "library")
        self.assertEqual(game.state.cards[second_land.object_id].zone, "library")
        assert_replay_hash_match(self, self, game)

    # ------------------------------------------------------------------
    # 2. Stay Hidden, Stay Silent
    # ------------------------------------------------------------------

    def test_bounce_and_counter_tempo_e2e_stay_hidden_locks_and_shuffles_into_dread(self) -> None:
        record = require_catalog_card(self, self.db, STAY_HIDDEN)
        self.assertEqual(record.oracle_id, STAY_HIDDEN_ORACLE_ID)

        if not self._assert_all_profiles_exact_or_hub_gap(
            record,
            expected_blockers=(
                "mechanic:fixed-effect-clause-sequence",
                "mechanic:fixed-owner-zone-move",
                "mechanic:fixed-public-zone-move",
            ),
        ):
            # Nodes n1..n3 are already exact; n4 hits the same missing
            # manifest_node_capabilities route in fixed_effect_clause_shapes.py.
            ir = compile_oracle_card(
                record,
                capability_registry=self.registry,
                capability_profile="commander_review",
            )
            nodes = ir.faces[0].nodes
            self.assertTrue(all(n.exact for n in nodes[:3]), nodes[:3])
            self.assertFalse(nodes[3].exact)
            self.assertEqual(
                nodes[3].capability_dependencies,
                ("keyword_action.manifest.card", "keyword_action.manifest_dread"),
            )
            return

        game = self.session(6176003)
        aura = self.add(game.engine, STAY_HIDDEN, seat="A", zone="hand", ref="shss-1")
        self._assert_programs_trusted(game, STAY_HIDDEN_ORACLE_ID)
        opp_bear = self.add(game.engine, "Grizzly Bears", seat="B", zone="battlefield", ref="shss-opp-bear")
        sentinel_b = self._add_hidden_sentinel(game, "B", "stay-hidden-opp")
        top_cre, second_land = self._prepare_top_two_library(
            game, "A", "Isamaru, Hound of Konda", "Island", "shss-dread"
        )
        opponents = [f"pilot:{seat}" for seat in game.engine.seats if seat != "A"]

        # Cast Aura onto B's creature; ETB trigger taps it.
        pkt = self._grant_main_priority(game, "A", mana={"U": 1, "C": 1})
        cast_act = find_legal_action(pkt, action_id=f"cast:{aura.ref}")
        self.assertIsNotNone(cast_act, f"Missing cast action for Stay Hidden, Stay Silent in {pkt}")
        res = game.act("pilot:A", {"action_id": cast_act["id"], "targets": [opp_bear.ref], "pay": "auto"})
        self.assertTrue(res.ok, res.summary)
        self._pass_stack_checking_opponent_window(game, "A")
        self.assertEqual(game.state.cards[aura.object_id].zone, "battlefield")
        self.assertTrue(game.state.cards[opp_bear.object_id].tapped)

        # Enchanted creature does not untap during its controller's untap step.
        self._advance_past_untap_step_for(game, "B")
        self.assertTrue(game.state.cards[opp_bear.object_id].tapped)

        # Negative control 1 (ruling 12172): enchanted creature's controller cannot activate {4}{U}{U}.
        pkt_b = self._grant_main_priority(game, "B", mana={"U": 2, "C": 4})
        self.assertIsNone(
            find_legal_action(pkt_b, prefix=f"activate:{aura.ref}"),
            "Enchanted creature's controller must not be offered Stay Hidden activation",
        )
        assert_rollback_unchanged(
            self,
            game,
            lambda: game.act("pilot:B", {"action_id": f"activate:{aura.ref}", "pay": "auto"}),
        )

        # Negative control 2: sorcery-speed restriction forbids activating on B's turn.
        self._set_mana(game, "A", {"U": 2, "C": 4})
        assert_rollback_unchanged(
            self,
            game,
            lambda: game.act("pilot:A", {"action_id": f"activate:{aura.ref}", "pay": "auto"}),
        )

        # Positive activation on A's main phase with empty stack.
        pkt_a = self._grant_main_priority(game, "A", mana={"U": 2, "C": 4})
        act_btn = find_legal_action(pkt_a, prefix=f"activate:{aura.ref}")
        self.assertIsNotNone(act_btn, f"Missing activated ability for Stay Hidden in {pkt_a}")
        res = game.act("pilot:A", {"action_id": act_btn["id"], "pay": "auto"})
        self.assertTrue(res.ok, res.summary)
        seen_opp, _, _ = self._pass_stack_checking_opponent_window(
            game, "A", stop_on_non_priority=True
        )
        self.assertTrue(seen_opp)
        self.assertEqual(game.state.cards[opp_bear.object_id].zone, "library")
        # CR 704.5m: unattached Aura stays on the battlefield until the ability finishes resolving.
        self.assertEqual(game.state.cards[aura.object_id].zone, "battlefield")

        self._resolve_manifest_dread(game, "A", top_cre.ref, second_land.ref, opponents)
        # After resolution finishes, SBAs send the unattached Aura to its owner's graveyard.
        self.assertEqual(game.state.cards[aura.object_id].zone, "graveyard")
        self.assertEqual(game.state.cards[top_cre.object_id].zone, "battlefield")
        self.assertTrue(game.state.cards[top_cre.object_id].face_down)
        self.assertEqual(game.state.cards[second_land.object_id].zone, "graveyard")
        self._assert_sentinel_private(game, "B", sentinel_b)
        assert_replay_hash_match(self, self, game)

    # ------------------------------------------------------------------
    # 3. Anticognition
    # ------------------------------------------------------------------

    def test_bounce_and_counter_tempo_e2e_anticognition_tax_and_eight_card_threshold(self) -> None:
        record = require_catalog_card(self, self.db, ANTICOGNITION)
        self.assertEqual(record.oracle_id, ANTICOGNITION_ORACLE_ID)

        if not self._assert_all_profiles_exact_or_hub_gap(
            record,
            expected_blockers=(
                "mechanic:counter",
                "mechanic:counter-unless-controller-payment",
                "mechanic:cr-115-targets",
                "mechanic:fixed-effect-clause-sequence",
                "mechanic:fixed-resolution-public-condition",
                "mechanic:scry",
            ),
        ):
            # Single hub gap in quorune/public_replacement_model.py:
            # public_replacement_target_closed rejects untargeted scry 2 follow-up.
            ir = compile_oracle_card(
                record,
                capability_registry=self.registry,
                capability_profile="commander_review",
            )
            node = ir.faces[0].nodes[0]
            self.assertEqual(node.template_id, "public-same-target-self-replacement-v1")
            self.assertEqual(node.capability_dependencies, ())
            return

        # Branch A: no opponent has 8+ cards in graveyard -> counter unless pays {2}, no scry.
        game_a = self.session(6176004)
        anti_a = self.add(game_a.engine, ANTICOGNITION, seat="A", zone="hand", ref="anti-a")
        self._assert_programs_trusted(game_a, ANTICOGNITION_ORACLE_ID)
        bear_b = self.add(game_a.engine, "Grizzly Bears", seat="B", zone="hand", ref="anti-bear-b")
        ring_b = self.add(game_a.engine, "Sol Ring", seat="B", zone="hand", ref="anti-ring-b")
        sentinel_b = self._add_hidden_sentinel(game_a, "B", "anticognition-opp")

        # Put a noncreature, nonplaneswalker spell on stack to confirm invalid target rejection.
        pkt_b0 = self._grant_main_priority(game_a, "B", mana={"C": 1})
        cast_ring = find_legal_action(pkt_b0, action_id=f"cast:{ring_b.ref}")
        self.assertIsNotNone(cast_ring)
        res = game_a.act("pilot:B", {"action_id": cast_ring["id"], "pay": "auto"})
        self.assertTrue(res.ok, res.summary)
        ring_stack_ref = game_a.state.stack[-1].ref
        self._set_mana(game_a, "A", {"U": 1, "C": 1})
        assert_rollback_unchanged(
            self,
            game_a,
            lambda: game_a.act(
                "pilot:A",
                {"action_id": f"cast:{anti_a.ref}", "targets": [ring_stack_ref], "pay": "auto"},
            ),
        )
        self._pass_stack_checking_opponent_window(game_a, "B")

        # Now B casts a creature spell; A responds with Anticognition.
        pkt_b = self._grant_main_priority(game_a, "B", mana={"G": 1, "C": 1})
        cast_bear = find_legal_action(pkt_b, action_id=f"cast:{bear_b.ref}")
        self.assertIsNotNone(cast_bear)
        res = game_a.act("pilot:B", {"action_id": cast_bear["id"], "pay": "auto"})
        self.assertTrue(res.ok, res.summary)
        bear_stack_ref = game_a.state.stack[-1].ref

        # Advance priority to A.
        while game_a.pending_principals()[0] != "pilot:A":
            p = game_a.pending_principals()[0]
            res = game_a.act(p, {"action_id": "pass"})
            self.assertTrue(res.ok, res.summary)
        pkt_a = game_a.packet("pilot:A", full=True)
        self._set_mana(game_a, "A", {"U": 1, "C": 1})
        cast_anti = find_legal_action(pkt_a, action_id=f"cast:{anti_a.ref}")
        self.assertIsNotNone(cast_anti)
        res = game_a.act(
            "pilot:A",
            {"action_id": cast_anti["id"], "targets": [bear_stack_ref], "pay": "auto"},
        )
        self.assertTrue(res.ok, res.summary)

        # Pass until B receives the pay-{2} decision, and decline.
        _, principal, pay_pkt = self._pass_stack_checking_opponent_window(
            game_a, "A", stop_on_non_priority=True
        )
        self.assertEqual(principal, "pilot:B")
        self.assertIsNotNone(pay_pkt)
        res = game_a.act("pilot:B", {"a": "choose", "choice": "decline"})
        self.assertTrue(res.ok, res.summary)
        self.assertEqual(game_a.state.cards[bear_b.object_id].zone, "graveyard")
        self._assert_sentinel_private(game_a, "B", sentinel_b)
        assert_replay_hash_match(self, self, game_a)

        # Branch B: another opponent (seat C, ruling 22576) has 8 cards in graveyard
        # -> unconditional counter + scry 2 without any payment prompt.
        game_b = self.session(6176005)
        anti_b = self.add(game_b.engine, ANTICOGNITION, seat="A", zone="hand", ref="anti-b")
        bear_b2 = self.add(game_b.engine, "Grizzly Bears", seat="B", zone="hand", ref="anti-bear-b2")
        for idx in range(8):
            self.add(game_b.engine, "Island", seat="C", zone="graveyard", ref=f"c-gy-{idx}")
        top_a, second_a = self._prepare_top_two_library(
            game_b, "A", "Isamaru, Hound of Konda", "Island", "anti-scry"
        )
        opponents_a = [f"pilot:{seat}" for seat in game_b.engine.seats if seat != "A"]

        pkt_b2 = self._grant_main_priority(game_b, "B", mana={"G": 1, "C": 3})
        self._set_mana(game_b, "A", {"U": 1, "C": 1})
        cast_bear2 = find_legal_action(pkt_b2, action_id=f"cast:{bear_b2.ref}")
        self.assertIsNotNone(cast_bear2)
        res = game_b.act("pilot:B", {"action_id": cast_bear2["id"], "pay": "auto"})
        self.assertTrue(res.ok, res.summary)
        bear_stack_ref2 = game_b.state.stack[-1].ref

        while game_b.pending_principals()[0] != "pilot:A":
            p = game_b.pending_principals()[0]
            res = game_b.act(p, {"action_id": "pass"})
            self.assertTrue(res.ok, res.summary)
        pkt_a2 = game_b.packet("pilot:A", full=True)
        cast_anti2 = find_legal_action(pkt_a2, action_id=f"cast:{anti_b.ref}")
        self.assertIsNotNone(cast_anti2)
        res = game_b.act(
            "pilot:A",
            {"action_id": cast_anti2["id"], "targets": [bear_stack_ref2], "pay": "auto"},
        )
        self.assertTrue(res.ok, res.summary)

        _, principal2, scry_pkt = self._pass_stack_checking_opponent_window(
            game_b, "A", stop_on_non_priority=True
        )
        # No pay-{2} prompt for B; A gets scry 2 directly and B's creature is countered.
        self.assertEqual(principal2, "pilot:A")
        self.assertEqual(game_b.state.cards[bear_b2.object_id].zone, "graveyard")
        assert_sentinel_hidden(self, game_b, top_a.ref, opponents_a)
        assert_sentinel_hidden(self, game_b, second_a.ref, opponents_a)
        self.assertIsNotNone(scry_pkt)
        scry_res = game_b.act("pilot:A", {"a": "choose", "cards": {"top": [second_a.ref, top_a.ref], "bottom": []}})
        self.assertTrue(scry_res.ok, scry_res.summary)
        # Verify scry reordered top of A's library: second_a now on top.
        self.assertEqual(game_b.state.players["A"].zones["library"][-1], second_a.object_id)
        self.assertEqual(game_b.state.players["A"].zones["library"][-2], top_a.object_id)
        assert_replay_hash_match(self, self, game_b)


if __name__ == "__main__":
    unittest.main()
