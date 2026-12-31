"""Real-engine E2E catalog-action suite for four untested free-exact m28 cards.

Target cards (all compile status=exact, 0 material residuals, 0 new capabilities):
- Inevitable Betrayal (aa5e9269-b1db-4bf0-a548-24f999f60e44)
- Angelic Favor (37162c6e-ac31-4386-9d1e-76aa66070b35)
- Ajani, Mentor of Heroes (a612bd38-069f-4bdc-9aa6-c172435e3841)
- Captain America, Liberator (26e92eb8-7a23-4e7e-be83-244bb6078606)
"""

from __future__ import annotations

import json
import unittest

from common import packet_without_decision_capability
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


INEVITABLE_BETRAYAL_ORACLE = "aa5e9269-b1db-4bf0-a548-24f999f60e44"
ANGELIC_FAVOR_ORACLE = "37162c6e-ac31-4386-9d1e-76aa66070b35"
AJANI_MENTOR_ORACLE = "a612bd38-069f-4bdc-9aa6-c172435e3841"
CAPTAIN_AMERICA_ORACLE = "26e92eb8-7a23-4e7e-be83-244bb6078606"


def _public_packet_text(game, principal: str) -> str:
    return json.dumps(packet_without_decision_capability(game.packet(principal, full=True)))


def _legal_actions(game, principal: str) -> list[dict]:
    packet = game.packet(principal, full=True)
    decision = packet.get("decision") or {}
    return list((decision.get("ctx") or {}).get("legal", {}).get("actions") or ())


class SearchTokenCountersE2ETests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db_path = active_card_db_path()
        cls.registry = load_default_capability_registry()
        cls.db = CardDatabase(cls.db_path)
        cls.deck = DeckDefinition(
            "Search Token Counters E2E",
            [DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 30)],
            ["Isamaru, Hound of Konda"],
        )

    @classmethod
    def tearDownClass(cls) -> None:
        cls.db.close()

    def _require_exact_card(self, name: str, expected_oracle_id: str):
        record = require_catalog_card(self, self.db, name)
        self.assertEqual(record.oracle_id, expected_oracle_id)
        ir = compile_oracle_card(
            record,
            capability_registry=self.registry,
            capability_profile="commander_review",
        )
        self.assertEqual(ir.status, "exact", ir.material_residuals)
        self.assertEqual(ir.material_residuals, ())
        for face in ir.faces:
            for node in face.nodes:
                self.assertTrue(node.lowerable, (name, node.node_id, node.runtime_coverage))
        return record

    def _reset_library(
        self,
        engine,
        seat: str,
        specs: tuple[tuple[str, str], ...],
        *,
        hide_from_all: bool = True,
    ):
        for oid in list(engine.state.players[seat].zones["library"]):
            engine.state.cards.pop(oid, None)
        engine.state.players[seat].zones["library"].clear()
        cards = [self.add(engine, name, seat=seat, zone="library", ref=ref) for name, ref in specs]
        if hide_from_all:
            for card in cards:
                card.known_to.clear()
                card.revealed_to.clear()
        return cards

    def _assert_card_programs_trusted(self, game, oracle_id: str) -> None:
        programs = game.engine.semantics.programs_for_oracle(oracle_id)
        self.assertTrue(programs, f"No semantic programs registered for {oracle_id}")
        for program in programs:
            self.assertEqual(program.trust_level, "trusted", program.key)
            self.assertFalse(program.requires_arbiter, program.key)
            self.assertTrue(game.engine.semantic_program_is_current_trusted(program), program.key)

    def _pass_until_non_priority_or_idle(self, game, *, max_steps: int = 30):
        for _ in range(max_steps):
            principals = list(game.pending_principals())
            if not principals:
                return None, None
            principal = principals[0]
            decision = game.packet(principal, full=True).get("decision")
            if not decision:
                return None, None
            if decision.get("kind") != "priority":
                return principal, decision
            if not game.state.stack:
                return principal, decision
            result = game.act(principal, {"a": "pass"})
            self.assertTrue(result.ok, result.summary)
        self.fail("Stack did not settle within max_steps")

    def _advance_until(self, game, predicate, *, max_steps: int = 1500) -> None:
        for _ in range(max_steps):
            if predicate(game):
                return
            principals = list(game.pending_principals())
            if not principals:
                self.fail("Game stalled with no pending principals before reaching target state")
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

    def _enter_combat_priority(self, game, seat: str = "A") -> None:
        self._advance_until(
            game,
            lambda g: g.state.active_player == seat and g.state.step == "declare_attackers",
        )
        principals = list(game.pending_principals())
        if principals:
            dec = game.packet(principals[0], full=True).get("decision") or {}
            if dec.get("kind") in ("declare_attackers", "combat.attackers"):
                res = game.act(principals[0], {"action_id": "attack", "attackers": {}})
                self.assertTrue(res.ok, res.summary)
        self._advance_until(
            game,
            lambda g: g.state.active_player == seat
            and g.state.phase == "combat"
            and list(g.pending_principals()) == [f"pilot:{seat}"]
            and (g.packet(f"pilot:{seat}", full=True).get("decision") or {}).get("kind") == "priority",
        )

    def _suspend_and_advance_to_free_cast(self, game, spell, *, target_opponent: str = "B"):
        # Advance to A's turn? Caller should already be in A's precombat_main.
        pkt_a = game.packet("pilot:A", full=True)
        cast_offer = find_legal_action(
            pkt_a,
            predicate=lambda row: row.get("action") == "cast" and row.get("card") == spell.ref,
        )
        self.assertIsNone(cast_offer, "No-mana-cost Suspend card must not be castable normally from hand")
        assert_rollback_unchanged(
            self,
            game,
            lambda: game.act("pilot:A", {"a": "cast", "card": spell.ref, "targets": [target_opponent], "auto_pay": True}),
        )

        suspend_offer = find_legal_action(
            pkt_a,
            predicate=lambda row: row.get("action") == "suspend" and row.get("card") == spell.ref,
        )
        self.assertIsNotNone(suspend_offer, f"Expected legal suspend action for {spell.ref!r}")
        suspend_res = game.act("pilot:A", {"action_id": suspend_offer["id"], "pay": "auto"})
        self.assertTrue(suspend_res.ok, suspend_res.summary)

        suspended = game.state.cards[spell.object_id]
        self.assertEqual(suspended.zone, "exile")
        self.assertEqual(suspended.counters.get("time"), 3)

        # Advance through A's next 3 upkeeps until the last time counter is removed
        # and the free cast trigger offers a decision.
        for expected_remaining in (2, 1, 0):
            start_turn = game.state.turn_sequence
            self._advance_until(
                game,
                lambda g, t=start_turn: g.state.turn_sequence > t and g.state.active_player == "A" and g.state.step == "upkeep",
            )
            principal, decision = self._pass_until_non_priority_or_idle(game)
            if expected_remaining > 0:
                self.assertEqual(game.state.cards[spell.object_id].zone, "exile")
                self.assertEqual(game.state.cards[spell.object_id].counters.get("time"), expected_remaining)
                # Ensure no free-cast choice appeared prematurely.
                self.assertFalse(
                    decision and decision.get("kind") == "semantic.choice"
                    and (decision.get("ctx") or {}).get("operation") == "search_opp_lib_onto_bf",
                    f"Premature resolution with {expected_remaining} time counters remaining",
                )
            else:
                self.assertEqual(game.state.cards[spell.object_id].counters.get("time", 0), 0)
                return principal, decision
        return None, None

    def _cast_from_suspend_decision(self, game, spell, *, target_opponent: str = "B") -> None:
        # Handle the suspend cast offer decision (either semantic.choice or cast_suspended_card / cast).
        for _ in range(15):
            principal, decision = self._pass_until_non_priority_or_idle(game)
            if decision is None or decision.get("kind") == "priority":
                if any(item.source_ref == spell.ref for item in game.state.stack):
                    return
                self.fail(f"Expected suspend free-cast decision for {spell.ref}, got {decision!r}")
            ctx = decision.get("ctx") or {}
            op = ctx.get("operation")
            if op == "search_opp_lib_onto_bf":
                return
            if decision.get("kind") == "selection.exile_cast":
                # Verify self-target is rejected with rollback hash preserved.
                assert_rollback_unchanged(
                    self,
                    game,
                    lambda: game.act(
                        principal,
                        {"action_id": "cast", "cost_option": "without_mana_cost", "targets": ["A"]},
                    ),
                )
                res = game.act(
                    principal,
                    {"action_id": "cast", "cost_option": "without_mana_cost", "targets": [target_opponent]},
                )
                self.assertTrue(res.ok, res.summary)
                return
            if decision.get("kind") in ("semantic.choice", "semantic.target", "suspend.cast") or "cast" in str(op or "").casefold():
                # Check if self-target is rejected when target_schema requires opponent.
                legal = list(decision.get("legal_actions") or ())
                if any(row.get("id") == "cast" or row.get("action") == "cast" for row in legal):
                    assert_rollback_unchanged(
                        self,
                        game,
                        lambda: game.act(principal, {"action_id": "cast", "targets": ["A"]}),
                    )
                    res = game.act(principal, {"action_id": "cast", "targets": [target_opponent]})
                    self.assertTrue(res.ok, res.summary)
                    return
                # Try generic apply/choose payload from offered legal_actions.
                accept = next(
                    (
                        row for row in legal
                        if str(row.get("choice") or row.get("value") or row.get("id") or "").casefold()
                        in ("cast", "apply", "yes", "accept")
                    ),
                    None,
                )
                if accept is not None:
                    payload = {"action_id": str(accept.get("id") or "choose")}
                    if "choice" in accept:
                        payload["choice"] = accept["choice"]
                    elif "value" in accept:
                        payload["value"] = accept["value"]
                    if accept.get("target_schema"):
                        assert_rollback_unchanged(
                            self,
                            game,
                            lambda p=dict(payload): game.act(principal, {**p, "targets": ["A"]}),
                        )
                        payload["targets"] = [target_opponent]
                    res = game.act(principal, payload)
                    self.assertTrue(res.ok, res.summary)
                    continue
                if decision.get("kind") == "semantic.target":
                    assert_rollback_unchanged(
                        self,
                        game,
                        lambda: game.act(principal, {"action_id": "choose", "targets": ["A"]}),
                    )
                    res = game.act(principal, {"action_id": "choose", "targets": [target_opponent]})
                    self.assertTrue(res.ok, res.summary)
                    return
            self.fail(f"Unexpected pending decision during suspend free-cast: {decision!r}")
        self.fail("Suspend free-cast did not complete within step bound")

    def test_search_token_counters_e2e_inevitable_betrayal_suspend_search_privacy_and_replay(self) -> None:
        self._require_exact_card("Inevitable Betrayal", INEVITABLE_BETRAYAL_ORACLE)
        game = self.session(910101)
        match_ref = make_unique_sentinel("inevitable-betrayal", "match-creature")
        nonmatch_ref = make_unique_sentinel("inevitable-betrayal", "nonmatch-artifact")
        land_ref = make_unique_sentinel("inevitable-betrayal", "hidden-land")
        hand_b_ref = make_unique_sentinel("inevitable-betrayal", "b-hand")
        spell_ref = make_unique_sentinel("inevitable-betrayal", "spell-hand")

        lib_cards = self._reset_library(
            game.engine,
            "B",
            (
                ("Grizzly Bears", match_ref),
                ("Sol Ring", nonmatch_ref),
                ("Island", land_ref),
                # Top filler so B draws safely during the 3-turn Suspend wait without decking out.
                ("Plains", "ib-filler-b-1"),
                ("Plains", "ib-filler-b-2"),
                ("Plains", "ib-filler-b-3"),
                ("Plains", "ib-filler-b-4"),
                ("Plains", "ib-filler-b-5"),
            ),
            hide_from_all=True,
        )
        target_oid = next(c.object_id for c in lib_cards if c.ref == match_ref)
        self.add(game.engine, "Divination", seat="B", zone="hand", ref=hand_b_ref)
        for idx in range(3):
            self.add(
                game.engine,
                "Island" if idx < 2 else "Command Tower",
                seat="A",
                zone="battlefield",
                ref=f"ib-land-{idx}",
            )
        spell = self.add(game.engine, "Inevitable Betrayal", seat="A", zone="hand", ref=spell_ref)
        self._assert_card_programs_trusted(game, INEVITABLE_BETRAYAL_ORACLE)

        # Negative timing control: on opponent's turn, suspend (sorcery speed) must not be offered.
        self.prepare(game, actor="A", active="B", mana={"C": 1, "U": 2})
        self.assertIsNone(
            find_legal_action(
                game.packet("pilot:A", full=True),
                predicate=lambda row: row.get("action") == "suspend" and row.get("card") == spell.ref,
            ),
            "Suspend must not be legal during opponent's turn",
        )
        assert_sentinel_hidden(self, game, spell_ref, ("pilot:B", "pilot:C", "pilot:D", "spectator"))
        assert_sentinel_hidden(self, game, hand_b_ref, ("pilot:A", "pilot:C", "pilot:D", "spectator"))
        for lib_sent in (match_ref, nonmatch_ref, land_ref):
            assert_sentinel_hidden(self, game, lib_sent, ("pilot:A", "pilot:B", "pilot:C", "pilot:D", "spectator"))

        # Move to A's precombat main phase and suspend Inevitable Betrayal.
        self._advance_until(game, lambda g: g.state.active_player == "A" and g.state.phase == "precombat_main" and g.state.step == "main")
        self._suspend_and_advance_to_free_cast(game, spell, target_opponent="B")
        lib_count_at_cast = len(game.state.players["B"].zones["library"])
        self._cast_from_suspend_decision(game, spell, target_opponent="B")

        principal, decision = self._pass_until_non_priority_or_idle(game)
        self.assertEqual(principal, "pilot:A")
        self.assertIsNotNone(decision)
        self.assertEqual(decision["kind"], "semantic.choice")
        ctx = decision["ctx"]
        self.assertEqual(ctx["operation"], "search_opp_lib_onto_bf")
        self.assertEqual(ctx["target_opponent"], "B")
        self.assertEqual(ctx["card_type"], "creature")

        choice_actions = decision["legal_actions"]
        self.assertEqual(len(choice_actions), 1)
        self.assertEqual(
            choice_actions[0]["choice_schema"],
            {"field": "selected_ref", "legal_values": [match_ref], "optional": True},
        )

        # Privacy: only A sees the eligible creature; nonmatch/land/B hand never leak.
        self.assertIn(match_ref, _public_packet_text(game, "pilot:A"))
        for hidden in (nonmatch_ref, land_ref, hand_b_ref):
            self.assertNotIn(hidden, _public_packet_text(game, "pilot:A"))
        for viewer in ("pilot:B", "pilot:C", "pilot:D", "spectator"):
            self.assertIsNone(game.packet(viewer, full=True).get("decision"))
            for hidden in (match_ref, nonmatch_ref, land_ref):
                self.assertNotIn(hidden, _public_packet_text(game, viewer))

        # Negative choice controls preserve authoritative state hash.
        events_before = len(game.state.events)
        for bad_ref in (nonmatch_ref, "sentinel-missing-ib-ref"):
            assert_rollback_unchanged(
                self,
                game,
                lambda r=bad_ref: game.act("pilot:A", {"a": "choose", "selected_ref": r}),
            )
            self.assertEqual(game.state.cards[target_oid].zone, "library")

        pick_res = game.act("pilot:A", {"a": "choose", "selected_ref": match_ref})
        self.assertTrue(pick_res.ok, pick_res.summary)

        moved = game.state.cards[target_oid]
        self.assertEqual(moved.zone, "battlefield")
        self.assertEqual(moved.controller, "A")
        self.assertEqual(moved.owner, "B")
        self.assertEqual(len(game.state.players["B"].zones["library"]), lib_count_at_cast - 1)
        self.assertTrue(any(ev.code == "library.shuffle" for ev in game.state.events[events_before:]))
        assert_replay_hash_match(self, self, game)

    def test_search_token_counters_e2e_inevitable_betrayal_fail_to_find_and_mindlock_orb(self) -> None:
        self._require_exact_card("Inevitable Betrayal", INEVITABLE_BETRAYAL_ORACLE)
        for mode, seed in (("fail_to_find", 910102), ("mindlock_orb", 910103)):
            with self.subTest(mode=mode):
                game = self.session(seed)
                match_ref = make_unique_sentinel(f"ib-{mode}", "match")
                land_ref = make_unique_sentinel(f"ib-{mode}", "land")
                self._reset_library(
                    game.engine,
                    "B",
                    (
                        ("Grizzly Bears", match_ref),
                        ("Island", land_ref),
                        ("Plains", f"ib-{mode}-f1"),
                        ("Plains", f"ib-{mode}-f2"),
                        ("Plains", f"ib-{mode}-f3"),
                        ("Plains", f"ib-{mode}-f4"),
                        ("Plains", f"ib-{mode}-f5"),
                    ),
                    hide_from_all=True,
                )
                lib_count_before = len(game.state.players["B"].zones["library"])
                if mode == "mindlock_orb":
                    self.add(game.engine, "Mindlock Orb", seat="B", zone="battlefield", ref=f"ib-orb-{seed}")
                spell = self.add(game.engine, "Inevitable Betrayal", seat="A", zone="hand", ref=f"ib-spell-{seed}")
                self.prepare(game, mana={"C": 1, "U": 2})

                self._suspend_and_advance_to_free_cast(game, spell, target_opponent="B")
                lib_count_at_cast = len(game.state.players["B"].zones["library"])
                events_before = len(game.state.events)
                self._cast_from_suspend_decision(game, spell, target_opponent="B")

                principal, decision = self._pass_until_non_priority_or_idle(game)
                if mode == "fail_to_find":
                    self.assertEqual(principal, "pilot:A")
                    self.assertEqual(decision["kind"], "semantic.choice")
                    decline_res = game.act("pilot:A", {"a": "choose", "selected_ref": None})
                    self.assertTrue(decline_res.ok, decline_res.summary)
                else:
                    self.assertEqual(decision["kind"], "priority")
                    self.assertFalse(game.state.stack)

                self.assertEqual(len(game.state.players["B"].zones["library"]), lib_count_at_cast)
                self.assertLessEqual(lib_count_at_cast, lib_count_before)
                kept = next(c for c in game.state.cards.values() if c.ref == match_ref)
                self.assertEqual(kept.zone, "library")
                self.assertTrue(any(ev.code == "library.shuffle" for ev in game.state.events[events_before:]))
                assert_replay_hash_match(self, self, game)

    def test_search_token_counters_e2e_angelic_favor_combat_alt_cost_token_and_exile(self) -> None:
        self._require_exact_card("Angelic Favor", ANGELIC_FAVOR_ORACLE)
        game = self.session(910201)
        favor_ref = make_unique_sentinel("angelic-favor", "hand-a")
        b_hand_ref = make_unique_sentinel("angelic-favor", "hand-b")
        spell = self.add(game.engine, "Angelic Favor", seat="A", zone="hand", ref=favor_ref)
        self.add(game.engine, "Unsummon", seat="B", zone="hand", ref=b_hand_ref)
        land = self.add(game.engine, "Tundra", seat="A", zone="battlefield", ref="af-tundra")
        land.tapped = True
        donor = self.add(game.engine, "Grizzly Bears", seat="A", zone="battlefield", ref="af-donor")
        donor.acquired_control_turn_count = game.state.players["A"].turns_begun
        tapped_crea = self.add(game.engine, "Savannah Lions", seat="A", zone="battlefield", ref="af-tapped")
        tapped_crea.tapped = True
        enemy_crea = self.add(game.engine, "Memnite", seat="B", zone="battlefield", ref="af-enemy")
        self._assert_card_programs_trusted(game, ANGELIC_FAVOR_ORACLE)

        # Negative timing control: outside combat (precombat_main), Angelic Favor cannot be cast.
        self.prepare(game, active="A", mana={"C": 3, "W": 1})
        assert_sentinel_hidden(self, game, favor_ref, ("pilot:B", "pilot:C", "pilot:D", "spectator"))
        assert_sentinel_hidden(self, game, b_hand_ref, ("pilot:A", "pilot:C", "pilot:D", "spectator"))
        self.assertIsNone(
            find_legal_action(
                game.packet("pilot:A", full=True),
                predicate=lambda row: row.get("action") == "cast" and row.get("card") == spell.ref,
            ),
            "Angelic Favor must not be offered outside combat",
        )
        assert_rollback_unchanged(
            self,
            game,
            lambda: game.act("pilot:A", {"a": "cast", "card": spell.ref, "auto_pay": True}),
        )

        # Advance into combat priority window.
        self._enter_combat_priority(game, "A")
        game.state.players["A"].mana_pool.clear()

        action = find_legal_action(
            game.packet("pilot:A", full=True),
            predicate=lambda row: row.get("action") == "cast" and row.get("card") == spell.ref,
        )
        self.assertIsNotNone(action, "Angelic Favor must be castable during combat via Plains + tap alt cost")
        alt_options = [row for row in action["cost_options"] if row["id"] != "normal"]
        self.assertEqual(len(alt_options), 1)
        alt_option = alt_options[0]
        choice = alt_option["choice_schema"]["tap_cost_cards"]
        self.assertEqual((choice["minimum"], choice["maximum"]), (1, 1))
        self.assertEqual(choice["legal_refs"], [donor.ref])

        command = {
            "action_id": action["id"],
            "cost_option": alt_option["id"],
            "pay": "auto",
            "tap_cost_cards": [donor.ref],
        }
        # Negative controls: wrong seat, empty tap list, tapped creature, enemy creature, land.
        assert_rollback_unchanged(self, game, lambda: game.act("pilot:B", command))
        for invalid in ([], [tapped_crea.ref], [enemy_crea.ref], [land.ref]):
            assert_rollback_unchanged(
                self,
                game,
                lambda inv=invalid: game.act("pilot:A", {**command, "tap_cost_cards": inv}),
            )

        cast_res = game.act("pilot:A", command)
        self.assertTrue(cast_res.ok, cast_res.summary)
        self.assertTrue(game.state.cards[donor.object_id].tapped)
        self.assertEqual(game.state.stack[-1].context["mana_spent_total"], 0)

        self.resolve_top(game)
        self.assertEqual(game.state.cards[spell.object_id].zone, "graveyard")
        angels = [
            c for c in game.state.cards.values()
            if c.zone == "battlefield" and c.is_token and c.controller == "A" and "Angel" in c.printed_name
        ]
        self.assertEqual(len(angels), 1)
        angel = angels[0]
        self.assertEqual(game.engine._numeric_stat(angel.object_id, "power"), 4)
        self.assertEqual(game.engine._numeric_stat(angel.object_id, "toughness"), 4)
        self.assertIn("flying", {str(k).casefold() for k in game.engine._combat_keywords(angel)})
        game = assert_replay_hash_match(self, self, game)

        # Next end step exiles the Angel token.
        self._advance_until(game, lambda g: g.state.step == "end_step")
        self._pass_until_non_priority_or_idle(game)
        self.assertNotEqual(game.state.cards[angel.object_id].zone, "battlefield")
        assert_replay_hash_match(self, self, game)

    def test_search_token_counters_e2e_angelic_favor_no_plains_and_normal_combat_cast(self) -> None:
        self._require_exact_card("Angelic Favor", ANGELIC_FAVOR_ORACLE)
        game = self.session(910202)
        spell = self.add(game.engine, "Angelic Favor", seat="A", zone="hand", ref="af-normal-spell")
        self.add(game.engine, "Plains", seat="B", zone="battlefield", ref="af-opp-plains")
        # Four non-Plains lands capable of paying {3}{W} cleanly during combat without mutating mana_pool.
        for idx in range(4):
            self.add(game.engine, "Command Tower", seat="A", zone="battlefield", ref=f"af-tower-{idx}")
        donor = self.add(game.engine, "Grizzly Bears", seat="A", zone="battlefield", ref="af-normal-donor")
        self.prepare(game, active="A")
        self._enter_combat_priority(game, "A")

        action = find_legal_action(
            game.packet("pilot:A", full=True),
            predicate=lambda row: row.get("action") == "cast" and row.get("card") == spell.ref,
        )
        self.assertIsNotNone(action)
        self.assertEqual([row["id"] for row in action["cost_options"]], ["normal"])
        assert_rollback_unchanged(
            self,
            game,
            lambda: game.act(
                "pilot:A",
                {
                    "action_id": action["id"],
                    "cost_option": "plain-alternative-ab1",
                    "tap_cost_cards": [donor.ref],
                    "pay": "auto",
                },
            ),
        )

        # Normal {3}{W} cast succeeds without tapping donor.
        res = game.act("pilot:A", {"action_id": action["id"], "cost_option": "normal", "pay": "auto"})
        self.assertTrue(res.ok, res.summary)
        self.assertEqual(game.state.stack[-1].context["mana_spent_total"], 4)
        self.assertFalse(game.state.cards[donor.object_id].tapped)
        self.resolve_top(game)
        angels = [
            c for c in game.state.cards.values()
            if c.zone == "battlefield" and c.is_token and c.controller == "A"
        ]
        self.assertEqual(len(angels), 1)
        assert_replay_hash_match(self, self, game)

    def test_search_token_counters_e2e_ajani_mentor_counters_and_sorcery_timing(self) -> None:
        self._require_exact_card("Ajani, Mentor of Heroes", AJANI_MENTOR_ORACLE)
        game = self.session(910301)
        ajani = self.add(game.engine, "Ajani, Mentor of Heroes", seat="A", zone="hand", ref="ajani-card")
        crea1 = self.add(game.engine, "Grizzly Bears", seat="A", zone="battlefield", ref="ajani-crea-1")
        crea2 = self.add(game.engine, "Savannah Lions", seat="A", zone="battlefield", ref="ajani-crea-2")
        enemy = self.add(game.engine, "Memnite", seat="B", zone="battlefield", ref="ajani-enemy")
        self._assert_card_programs_trusted(game, AJANI_MENTOR_ORACLE)

        self.prepare(game, active="A", mana={"C": 3, "G": 1, "W": 1})
        self.cast_for(game, "A", ajani)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(game.state.cards[ajani.object_id].counters.get("loyalty"), 4)

        ab1_id = f"activate:{ajani.ref}:ab1"
        ab3_id = f"activate:{ajani.ref}:ab3"
        # Ultimate (-8) must not be legally offered or accepted at loyalty 4.
        self.assertIsNone(find_legal_action(game.packet("pilot:A", full=True), action_id=ab3_id))
        assert_rollback_unchanged(self, game, lambda: game.act("pilot:A", {"action_id": ab3_id}))

        # Negative timing: opponent cannot activate Ajani, and sorcery-speed fails during opponent turn.
        assert_rollback_unchanged(
            self,
            game,
            lambda: game.act(
                "pilot:B",
                {
                    "action_id": ab1_id,
                    "targets": [crea1.ref, crea2.ref],
                    "target_counter_allocation": {crea1.ref: 2, crea2.ref: 1},
                },
            ),
        )

        # Offer +1 counter-distribution ability via unmodified packet legal actions.
        ab1_offer = find_legal_action(game.packet("pilot:A", full=True), action_id=ab1_id)
        self.assertIsNotNone(ab1_offer, f"Expected {ab1_id} in legal actions")

        # Negative allocation controls: wrong sum (2 or 4) and opponent creature target.
        for bad_targets, bad_alloc in (
            ([crea1.ref, crea2.ref], {crea1.ref: 1, crea2.ref: 1}),
            ([crea1.ref, crea2.ref], {crea1.ref: 2, crea2.ref: 2}),
            ([crea1.ref, enemy.ref], {crea1.ref: 2, enemy.ref: 1}),
        ):
            assert_rollback_unchanged(
                self,
                game,
                lambda t=bad_targets, a=bad_alloc: game.act(
                    "pilot:A",
                    {"action_id": ab1_id, "targets": t, "target_counter_allocation": a},
                ),
            )

        res = game.act(
            "pilot:A",
            {
                "action_id": ab1_id,
                "targets": [crea1.ref, crea2.ref],
                "target_counter_allocation": {crea1.ref: 2, crea2.ref: 1},
            },
        )
        self.assertTrue(res.ok, res.summary)
        self.assertEqual(game.state.cards[ajani.object_id].counters.get("loyalty"), 5)

        # While +1 is on stack, no loyalty ability may be activated (stack nonempty & once per turn).
        self.assertIsNone(find_legal_action(game.packet("pilot:A", full=True), action_id=ab1_id))
        assert_rollback_unchanged(
            self,
            game,
            lambda: game.act(
                "pilot:A",
                {
                    "action_id": ab1_id,
                    "targets": [crea1.ref],
                    "target_counter_allocation": {crea1.ref: 3},
                },
            ),
        )

        self.resolve_top(game)
        self.assertEqual(game.state.cards[crea1.object_id].counters.get("+1/+1"), 2)
        self.assertEqual(game.state.cards[crea2.object_id].counters.get("+1/+1"), 1)
        self.assertEqual(game.state.cards[enemy.object_id].counters.get("+1/+1", 0), 0)

        # After resolution on same turn, loyalty activation limit still blocks a second activation.
        self.assertIsNone(find_legal_action(game.packet("pilot:A", full=True), action_id=f"activate:{ajani.ref}:ab2"))
        assert_rollback_unchanged(self, game, lambda: game.act("pilot:A", {"action_id": f"activate:{ajani.ref}:ab2"}))
        assert_replay_hash_match(self, self, game)

    def test_search_token_counters_e2e_ajani_mentor_top4_reveal_privacy_and_ultimate(self) -> None:
        self._require_exact_card("Ajani, Mentor of Heroes", AJANI_MENTOR_ORACLE)
        game = self.session(910302)
        ajani = self.add(game.engine, "Ajani, Mentor of Heroes", seat="A", zone="battlefield", ref="ajani-top4")
        game.state.cards[ajani.object_id].counters["loyalty"] = 4

        deep_ref = make_unique_sentinel("ajani-top4", "deep")
        miss1_ref = make_unique_sentinel("ajani-top4", "land-1")
        miss2_ref = make_unique_sentinel("ajani-top4", "instant-2")
        miss3_ref = make_unique_sentinel("ajani-top4", "land-3")
        aura_ref = make_unique_sentinel("ajani-top4", "aura-match")

        # Library order bottom -> top: deep, miss1, miss2, miss3, aura.
        self._reset_library(
            game.engine,
            "A",
            (
                ("Forest", deep_ref),
                ("Plains", miss1_ref),
                ("Lightning Bolt", miss2_ref),
                ("Island", miss3_ref),
                ("Pacifism", aura_ref),
            ),
            hide_from_all=True,
        )
        self.prepare(game, active="A", mana={})
        for sent in (deep_ref, miss1_ref, miss2_ref, miss3_ref, aura_ref):
            assert_sentinel_hidden(self, game, sent, ("pilot:A", "pilot:B", "pilot:C", "pilot:D", "spectator"))

        ab2_id = f"activate:{ajani.ref}:ab2"
        self.assertIsNotNone(find_legal_action(game.packet("pilot:A", full=True), action_id=ab2_id))
        res = game.act("pilot:A", {"action_id": ab2_id})
        self.assertTrue(res.ok, res.summary)
        self.assertEqual(game.state.cards[ajani.object_id].counters.get("loyalty"), 5)

        principal, decision = self._pass_until_non_priority_or_idle(game)
        self.assertEqual(principal, "pilot:A")
        self.assertEqual(decision["kind"], "semantic.choice")
        ctx = decision["ctx"]
        self.assertEqual(ctx["operation"], "fixed_library_selection")

        # Privacy: A sees only top 4 (not deep); other viewers see none of the looked-at cards.
        pkt_a = _public_packet_text(game, "pilot:A")
        for seen in (aura_ref, miss1_ref, miss2_ref, miss3_ref):
            self.assertIn(seen, pkt_a)
        self.assertNotIn(deep_ref, pkt_a)
        for viewer in ("pilot:B", "pilot:C", "pilot:D", "spectator"):
            self.assertIsNone(game.packet(viewer, full=True).get("decision"))
            for sent in (deep_ref, miss1_ref, miss2_ref, miss3_ref, aura_ref):
                self.assertNotIn(sent, _public_packet_text(game, viewer))

        # Negative control: cannot choose non-matching instant card.
        assert_rollback_unchanged(
            self,
            game,
            lambda: game.act("pilot:A", {"action_id": "choose", "cards": [miss2_ref]}),
        )

        # Choose the matching Aura card (and bottom order if required by schema).
        choose_payload: dict[str, object] = {"action_id": "choose", "cards": [aura_ref]}
        bottom_schema = None
        for act_row in decision.get("legal_actions") or ():
            if "bottom_order" in (act_row.get("choice_schema") or {}):
                bottom_schema = act_row["choice_schema"]["bottom_order"]
        if bottom_schema is not None:
            choose_payload["bottom_order"] = [miss3_ref, miss2_ref, miss1_ref]
        pick_res = game.act("pilot:A", choose_payload)
        self.assertTrue(pick_res.ok, pick_res.summary)

        aura_card = next(c for c in game.state.cards.values() if c.ref == aura_ref)
        self.assertEqual(aura_card.zone, "hand")
        # Non-selected 3 cards remain hidden in library beneath deep_ref? No, put on bottom!
        lib_refs = [game.state.cards[oid].ref for oid in game.state.players["A"].zones["library"]]
        self.assertEqual(len(lib_refs), 4)
        self.assertEqual(lib_refs[-1], deep_ref)
        self.assertEqual(set(lib_refs[:3]), {miss1_ref, miss2_ref, miss3_ref})
        for viewer in ("pilot:B", "pilot:C", "pilot:D", "spectator"):
            for sent in (miss1_ref, miss2_ref, miss3_ref):
                self.assertNotIn(sent, _public_packet_text(game, viewer))
        assert_replay_hash_match(self, self, game)

        # Test -8 ultimate on a fresh turn once Ajani has 8 loyalty counters.
        game.state.cards[ajani.object_id].counters["loyalty"] = 8
        start_turn = game.state.turn_sequence
        self._advance_until(
            game,
            lambda g, t=start_turn: g.state.turn_sequence > t and g.state.active_player == "A" and g.state.phase == "precombat_main" and g.state.step == "main",
        )
        self.priority(game, "A")
        life_before = game.state.players["A"].life
        ab3_id = f"activate:{ajani.ref}:ab3"
        self.assertIsNotNone(find_legal_action(game.packet("pilot:A", full=True), action_id=ab3_id))
        ult_res = game.act("pilot:A", {"action_id": ab3_id})
        self.assertTrue(ult_res.ok, ult_res.summary)
        # Ajani hits 0 loyalty and leaves battlefield via SBA before/as ability resolves.
        self.assertIsNone(self.resolve(game))
        self.assertEqual(game.state.cards[ajani.object_id].zone, "graveyard")
        self.assertEqual(game.state.players["A"].life, life_before + 100)
        assert_replay_hash_match(self, self, game)

    def test_search_token_counters_e2e_captain_america_etb_search_and_decline(self) -> None:
        self._require_exact_card("Captain America, Liberator", CAPTAIN_AMERICA_ORACLE)
        for mode, seed in (("accept", 910401), ("decline", 910402)):
            with self.subTest(mode=mode):
                game = self.session(seed)
                match_ref = make_unique_sentinel(f"cap-{mode}", "boots-mv2")
                high_mv_ref = make_unique_sentinel(f"cap-{mode}", "armor-mv6")
                non_equip_ref = make_unique_sentinel(f"cap-{mode}", "sol-ring")
                self._reset_library(
                    game.engine,
                    "A",
                    (
                        ("Swiftfoot Boots", match_ref),
                        ("Argentum Armor", high_mv_ref),
                        ("Sol Ring", non_equip_ref),
                    ),
                    hide_from_all=True,
                )
                cap = self.add(game.engine, "Captain America, Liberator", seat="A", zone="hand", ref=f"cap-{mode}")
                self._assert_card_programs_trusted(game, CAPTAIN_AMERICA_ORACLE)
                self.prepare(game, active="A", mana={"C": 3, "W": 2})

                for sent in (match_ref, high_mv_ref, non_equip_ref):
                    assert_sentinel_hidden(self, game, sent, ("pilot:A", "pilot:B", "pilot:C", "pilot:D", "spectator"))

                cast_offer = find_legal_action(
                    game.packet("pilot:A", full=True),
                    predicate=lambda row: row.get("action") == "cast" and row.get("card") == cap.ref,
                )
                self.assertIsNotNone(cast_offer)
                cast_res = game.act("pilot:A", {"action_id": cast_offer["id"], "pay": "auto"})
                self.assertTrue(cast_res.ok, cast_res.summary)

                events_before = len(game.state.events)
                principal, decision = self._pass_until_non_priority_or_idle(game)
                self.assertEqual(principal, "pilot:A")
                self.assertEqual(decision["kind"], "semantic.choice")
                self.assertEqual(decision["ctx"]["operation"], "offer_optional_effect")

                if mode == "decline":
                    dec_res = game.act("pilot:A", {"action_id": "choose", "choice": "decline"})
                    self.assertTrue(dec_res.ok, dec_res.summary)
                    self.assertEqual(len(game.state.players["A"].zones["library"]), 3)
                    self.assertFalse(any(ev.code == "library.shuffle" for ev in game.state.events[events_before:]))
                    assert_replay_hash_match(self, self, game)
                    continue

                acc_res = game.act("pilot:A", {"action_id": "choose", "choice": "apply"})
                self.assertTrue(acc_res.ok, acc_res.summary)
                principal, search_dec = self._pass_until_non_priority_or_idle(game)
                self.assertEqual(principal, "pilot:A")
                self.assertEqual(search_dec["kind"], "semantic.search")

                # A searches A's own library (search_window shows A's library); legal_refs must
                # include ONLY the MV <= 3 Equipment, and opponents/spectator see none of them.
                search_ctx = search_dec.get("ctx") or {}
                search_legal = (search_ctx.get("legal_actions") or [{}])[0].get("choice_schema") or {}
                self.assertEqual(search_legal.get("legal_refs"), [match_ref])
                self.assertNotIn(high_mv_ref, search_legal.get("legal_refs") or ())
                self.assertNotIn(non_equip_ref, search_legal.get("legal_refs") or ())
                for viewer in ("pilot:B", "pilot:C", "pilot:D", "spectator"):
                    self.assertIsNone(game.packet(viewer, full=True).get("decision"))
                    for sent in (match_ref, high_mv_ref, non_equip_ref):
                        self.assertNotIn(sent, _public_packet_text(game, viewer))

                for bad_ref in (high_mv_ref, non_equip_ref):
                    assert_rollback_unchanged(
                        self,
                        game,
                        lambda r=bad_ref: game.act("pilot:A", {"action_id": "choose", "search_cards": [r]}),
                    )

                pick_res = game.act("pilot:A", {"action_id": "choose", "search_cards": [match_ref]})
                self.assertTrue(pick_res.ok, pick_res.summary)
                boots = next(c for c in game.state.cards.values() if c.ref == match_ref)
                self.assertEqual(boots.zone, "battlefield")
                self.assertEqual(boots.controller, "A")
                self.assertEqual(len(game.state.players["A"].zones["library"]), 2)
                self.assertTrue(any(ev.code == "library.shuffle" for ev in game.state.events[events_before:]))
                assert_replay_hash_match(self, self, game)

    def test_search_token_counters_e2e_captain_america_attack_soldier_tokens(self) -> None:
        self._require_exact_card("Captain America, Liberator", CAPTAIN_AMERICA_ORACLE)
        for attached_count, seed in ((2, 910403), (0, 910404)):
            with self.subTest(attached_count=attached_count):
                game = self.session(seed)
                cap = self.add(game.engine, "Captain America, Liberator", seat="A", zone="battlefield", ref=f"cap-atk-{seed}")
                cap.acquired_control_turn_count = 0
                boots = self.add(game.engine, "Swiftfoot Boots", seat="A", zone="battlefield", ref=f"cap-boots-{seed}")
                splitter = self.add(game.engine, "Bonesplitter", seat="A", zone="battlefield", ref=f"cap-split-{seed}")
                unattached = self.add(game.engine, "Goldvein Pick", seat="A", zone="battlefield", ref=f"cap-pick-{seed}")
                self.prepare(game, active="A", mana={"C": 4})

                if attached_count == 2:
                    for eq in (boots, splitter):
                        equip_ab, = (
                            ab for ab in game.engine._activated_abilities(game.state.cards[eq.object_id])
                            if ab.builtin_semantic_key == "builtin:equip"
                        )
                        equip_id = f"activate:{eq.ref}:{equip_ab.ability_id}"
                        self.assertIsNotNone(find_legal_action(game.packet("pilot:A", full=True), action_id=equip_id))
                        eq_res = game.act("pilot:A", {"action_id": equip_id, "targets": [cap.ref], "pay": "auto"})
                        self.assertTrue(eq_res.ok, eq_res.summary)
                        self.assertIsNone(self.resolve(game))
                self.assertIsNone(game.state.cards[unattached.object_id].attached_to)

                self._advance_until(game, lambda g: g.state.active_player == "A" and g.state.step == "declare_attackers")
                atk_res = self.attack(game, [(cap, "B")])
                self.assertTrue(atk_res.ok if hasattr(atk_res, "ok") else True)
                self._pass_until_non_priority_or_idle(game)

                soldiers = [
                    c for c in game.state.cards.values()
                    if c.zone == "battlefield" and c.is_token and c.controller == "A" and "Soldier" in c.printed_name
                ]
                self.assertEqual(len(soldiers), attached_count)
                for soldier in soldiers:
                    self.assertEqual(game.engine._numeric_stat(soldier.object_id, "power"), 1)
                    self.assertEqual(game.engine._numeric_stat(soldier.object_id, "toughness"), 1)
                assert_replay_hash_match(self, self, game)


if __name__ == "__main__":
    unittest.main()
