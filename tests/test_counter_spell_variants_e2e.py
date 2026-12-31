"""Live E2E catalog action and contract tests for Brush Off and Counterflux.

Covers:
1. ``Brush Off`` (``873694c0-c100-4d24-a74f-1ab26442dd18``)
   - Colored self-target cost reduction ({1}{U} less when targeting an instant or sorcery spell).
   - Unreduced full cost ({2}{U}{U}) when targeting a creature spell.
2. ``Counterflux`` (``8c983da8-1436-4c06-af9c-91b72cab48c1``)
   - Normal mode: intrinsically uncounterable, counters target spell an opponent controls.
   - Overload mode ({1}{U}{U}{R}): no targets, counters each spell an opponent controls while
     leaving the caster's own spell on the stack to resolve.
"""

from __future__ import annotations

import unittest

from inherited_composition_fixture import InheritedNativeFixture
from native_database_fixture import native_database_teardown
from quorune.card_programs import compile_card_program
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import load_default_capability_registry
from quorune.semantics import SemanticRegistry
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


BRUSH_OFF = "Brush Off"
BRUSH_OFF_ORACLE_ID = "873694c0-c100-4d24-a74f-1ab26442dd18"
COUNTERFLUX = "Counterflux"
COUNTERFLUX_ORACLE_ID = "8c983da8-1436-4c06-af9c-91b72cab48c1"
HUBS = ("traditional", "commander_duel", "commander_review")


class CounterSpellVariantsE2ETests(InheritedNativeFixture, unittest.TestCase):
    """Real catalog E2E verification for Brush Off and Counterflux."""

    register_fixture_cards_on_add = True

    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(active_card_db_path())
        cls.registry = load_default_capability_registry()
        cls.semantic_registry = SemanticRegistry()
        cls.deck = DeckDefinition(
            "Counter spell variants E2E",
            [
                DeckEntry("Isamaru, Hound of Konda", 1, "commander"),
                DeckEntry("Island", 15),
                DeckEntry("Mountain", 15),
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

    def _advance_priority_to(self, game, target_seat: str, *, mana: dict[str, int] | None = None) -> dict:
        target_principal = f"pilot:{target_seat}"
        for _ in range(12):
            pending = game.pending_principals()
            if pending and pending[0] == target_principal:
                if mana is not None:
                    self._set_mana(game, target_seat, mana)
                    game.engine.permissions.invalidate_current()
                    game.engine.state.pending_decision = None
                    game.engine._grant_priority(target_seat)
                    game.engine.pump()
                return game.packet(target_principal, full=True)
            if not pending:
                break
            actor = pending[0]
            pkt = game.packet(actor, full=True)
            pass_act = find_legal_action(pkt, action_id="pass")
            self.assertIsNotNone(pass_act, f"Missing pass action for {actor}")
            res = game.act(actor, {"action_id": pass_act["id"]})
            self.assertTrue(res.ok, res.summary)
        self.fail(f"Did not reach priority for {target_principal}; pending={game.pending_principals()}")

    def _cast_onto_stack(
        self,
        game,
        seat: str,
        card,
        *,
        mana: dict[str, int],
        targets: list[str] | None = None,
        cost_option: str | None = None,
    ) -> None:
        pkt = self._advance_priority_to(game, seat, mana=mana)
        action = find_legal_action(
            pkt,
            action_id=f"cast:{card.ref}",
            predicate=None if cost_option is None else (lambda a: a.get("cost_option") == cost_option),
        )
        self.assertIsNotNone(action, f"Missing cast action for {card.ref} (cost_option={cost_option})")
        payload = {"action_id": action["id"], "pay": "auto"}
        if targets is not None:
            payload["targets"] = targets
        res = game.act(f"pilot:{seat}", payload)
        self.assertTrue(res.ok, res.summary)

    def _find_cost_option_action(self, pkt: dict, card_ref: str, cost_option: str | None = None) -> dict | None:
        actions = pkt["decision"]["ctx"]["legal"]["actions"]
        for entry in actions:
            if not isinstance(entry, dict) or entry.get("id") != f"cast:{card_ref}":
                continue
            if cost_option is None:
                return dict(entry)
            if any(
                isinstance(opt, dict) and opt.get("id") == cost_option
                for opt in (entry.get("cost_options") or ())
            ):
                return dict(entry)
        return None

    def _assert_replay_match(self, game) -> None:
        reloaded = assert_replay_hash_match(self, self, game)
        self.assertIsNotNone(reloaded)
        self.replay(game, load=True)

    def _stack_item_for(self, game, card):
        return next(
            item
            for item in game.state.stack
            if item.card_object_id == card.object_id or item.source_object_id == card.object_id
        )

    def test_csv_both_compile_exact_and_zero_new_caps(self) -> None:
        known_caps = {
            entry["id"]
            for entry in self.registry.capabilities()
            if isinstance(entry, dict) and entry.get("id")
        }
        specs = (
            (BRUSH_OFF, BRUSH_OFF_ORACLE_ID),
            (COUNTERFLUX, COUNTERFLUX_ORACLE_ID),
        )
        for name, expected_oid in specs:
            record = require_catalog_card(self, self.db, name)
            self.assertEqual(record.oracle_id, expected_oid)
            for hub in HUBS:
                ir = compile_oracle_card(
                    record,
                    capability_registry=self.registry,
                    capability_profile=hub,
                )
                self.assertEqual(ir.status, "exact", f"{name} [{hub}]: {ir.material_residuals}")
                self.assertEqual(ir.material_residuals, (), f"{name} [{hub}]")
                for face in ir.faces:
                    self.assertEqual(face.residuals, (), f"{name} [{hub}] face={face.face_id}")
                    for node in face.nodes:
                        for cap in getattr(node, "required_capabilities", ()):
                            self.assertIn(cap, known_caps, f"{name} [{hub}] introduced unknown cap {cap}")
                program = compile_card_program(
                    self.db,
                    record,
                    semantic_registry=self.semantic_registry,
                    capability_registry=self.registry,
                    capability_profile=hub,
                )
                self.assertEqual([], program.trust_closure.get("legacy_ability_ids"), (name, hub))
                for dep in program.trust_closure.get("capability_dependencies", ()):
                    self.assertIn(dep, known_caps, f"{name} [{hub}] introduced unknown cap {dep}")

    def test_csv_brush_off_colored_self_target_reduction_and_unreduced_creature(self) -> None:
        require_catalog_card(self, self.db, BRUSH_OFF)
        require_catalog_card(self, self.db, "Shock")
        require_catalog_card(self, self.db, "Grizzly Bears")

        # Session 1: Brush Off targeting instant (Shock) pays only {1}{U}.
        game1 = self.session(6172801)
        shock = self.add(game1.engine, "Shock", seat="B", zone="hand", ref="shock-b1")
        bears = self.add(game1.engine, "Grizzly Bears", seat="B", zone="hand", ref="bears-b1")
        brush = self.add(game1.engine, BRUSH_OFF, seat="A", zone="hand", ref="brush-a1")
        sentinel1 = self._add_hidden_sentinel(game1, "B", "brush-off-reduced")

        self._grant_main_priority(game1, "B", mana={"R": 1})
        self._cast_onto_stack(game1, "B", shock, mana={"R": 1}, targets=["A"])
        shock_stack = self._stack_item_for(game1, shock)

        pkt_a = self._advance_priority_to(game1, "A", mana={"C": 1, "U": 1})
        brush_act = find_legal_action(pkt_a, action_id=f"cast:{brush.ref}")
        self.assertIsNotNone(brush_act, f"Brush Off should be castable for {{1}}{{U}} targeting Shock: {pkt_a}")

        # Negative rollback: wrong actor D cannot cast A's Brush Off.
        assert_rollback_unchanged(
            self,
            game1,
            lambda: game1.act(
                "pilot:D",
                {"action_id": brush_act["id"], "targets": [shock_stack.ref], "pay": "auto"},
            ),
        )
        # Negative rollback: with only {1}{U}, cannot cast targeting a creature card/spell.
        assert_rollback_unchanged(
            self,
            game1,
            lambda: game1.act(
                "pilot:A",
                {"action_id": brush_act["id"], "targets": [bears.ref], "pay": "auto"},
            ),
        )
        self._assert_sentinel_private(game1, "B", sentinel1)

        res = game1.act(
            "pilot:A",
            {"action_id": brush_act["id"], "targets": [shock_stack.ref], "pay": "auto"},
        )
        self.assertTrue(res.ok, res.summary)
        self.resolve(game1)

        self.assertEqual(game1.state.cards[shock.object_id].zone, "graveyard")
        self.assertEqual(game1.state.players["A"].life, 40)
        self.assertEqual(game1.state.cards[brush.object_id].zone, "graveyard")
        self._assert_sentinel_private(game1, "B", sentinel1)
        self._assert_replay_match(game1)

        # Session 2: Brush Off targeting creature (Grizzly Bears) is NOT reduced, pays full {2}{U}{U}.
        game2 = self.session(6172802)
        bears2 = self.add(game2.engine, "Grizzly Bears", seat="B", zone="hand", ref="bears-b2")
        brush2 = self.add(game2.engine, BRUSH_OFF, seat="A", zone="hand", ref="brush-a2")
        sentinel2 = self._add_hidden_sentinel(game2, "B", "brush-off-full")

        self._grant_main_priority(game2, "B", mana={"C": 1, "G": 1})
        self._cast_onto_stack(game2, "B", bears2, mana={"C": 1, "G": 1})
        bears_stack = self._stack_item_for(game2, bears2)

        # Underfunded at {1}{U} when targeting a creature spell.
        pkt_under = self._advance_priority_to(game2, "A", mana={"C": 1, "U": 1})
        self.assertIsNone(
            find_legal_action(pkt_under, action_id=f"cast:{brush2.ref}"),
            "Brush Off must not be reduced to {1}{U} against a creature spell",
        )

        # Full cost {2}{U}{U} succeeds and counters Grizzly Bears.
        self._set_mana(game2, "A", {"C": 2, "U": 2})
        game2.engine.permissions.invalidate_current()
        game2.engine.state.pending_decision = None
        game2.engine._grant_priority("A")
        game2.engine.pump()
        pkt_full = game2.packet("pilot:A", full=True)
        brush2_act = find_legal_action(pkt_full, action_id=f"cast:{brush2.ref}")
        self.assertIsNotNone(brush2_act, f"Brush Off should be castable for {{2}}{{U}}{{U}}: {pkt_full}")
        res2 = game2.act(
            "pilot:A",
            {"action_id": brush2_act["id"], "targets": [bears_stack.ref], "pay": "auto"},
        )
        self.assertTrue(res2.ok, res2.summary)
        self.resolve(game2)

        self.assertEqual(game2.state.cards[bears2.object_id].zone, "graveyard")
        self.assertEqual(game2.state.cards[brush2.object_id].zone, "graveyard")
        self._assert_sentinel_private(game2, "B", sentinel2)
        self._assert_replay_match(game2)

    def test_csv_counterflux_normal_uncounterable_and_overload_sweeps_opponents(self) -> None:
        require_catalog_card(self, self.db, COUNTERFLUX)
        require_catalog_card(self, self.db, "Shock")
        require_catalog_card(self, self.db, "Grizzly Bears")
        require_catalog_card(self, self.db, "Cancel")

        # Part 1: Normal mode is intrinsically uncounterable and cannot target own spell.
        game1 = self.session(6172803)
        shock_a = self.add(game1.engine, "Shock", seat="A", zone="hand", ref="shock-a-own")
        shock_b = self.add(game1.engine, "Shock", seat="B", zone="hand", ref="shock-b-opp")
        cancel_b = self.add(game1.engine, "Cancel", seat="B", zone="hand", ref="cancel-b")
        cflux = self.add(game1.engine, COUNTERFLUX, seat="A", zone="hand", ref="cflux-a1")
        sentinel1 = self._add_hidden_sentinel(game1, "B", "counterflux-normal")

        self._grant_main_priority(game1, "A", mana={"R": 1})
        self._cast_onto_stack(game1, "A", shock_a, mana={"R": 1}, targets=["C"])
        shock_a_stack = self._stack_item_for(game1, shock_a)
        self._cast_onto_stack(game1, "B", shock_b, mana={"R": 1}, targets=["A"])
        shock_b_stack = self._stack_item_for(game1, shock_b)

        pkt_a = self._advance_priority_to(game1, "A", mana={"U": 2, "R": 1})
        normal_act = self._find_cost_option_action(pkt_a, cflux.ref)
        self.assertIsNotNone(normal_act, f"Missing normal Counterflux cast action: {pkt_a}")

        # Negative rollback: cannot target A's own spell with Counterflux.
        assert_rollback_unchanged(
            self,
            game1,
            lambda: game1.act(
                "pilot:A",
                {"action_id": normal_act["id"], "targets": [shock_a_stack.ref], "pay": "auto"},
            ),
        )

        res_cf = game1.act(
            "pilot:A",
            {"action_id": normal_act["id"], "targets": [shock_b_stack.ref], "pay": "auto"},
        )
        self.assertTrue(res_cf.ok, res_cf.summary)
        cflux_stack = self._stack_item_for(game1, cflux)

        # Opponent B casts Cancel targeting Counterflux; Counterflux cannot be countered.
        self._cast_onto_stack(
            game1, "B", cancel_b, mana={"C": 1, "U": 2}, targets=[cflux_stack.ref],
        )
        self.resolve(game1)

        self.assertEqual(game1.state.cards[cancel_b.object_id].zone, "graveyard")
        self.assertEqual(game1.state.cards[shock_b.object_id].zone, "graveyard")
        self.assertEqual(game1.state.players["A"].life, 40)
        self.assertEqual(game1.state.players["C"].life, 38)
        self._assert_sentinel_private(game1, "B", sentinel1)
        assert_replay_hash_match(self, self, game1)

        # Part 2: Overload sweeps opponents' spells and spares caster's own spell.
        game2 = self.session(6172804)
        own_shock = self.add(game2.engine, "Shock", seat="A", zone="hand", ref="shock-a-keep")
        opp_shock = self.add(game2.engine, "Shock", seat="B", zone="hand", ref="shock-b-sweep")
        opp_bears = self.add(game2.engine, "Grizzly Bears", seat="C", zone="hand", ref="bears-c-sweep")
        cflux2 = self.add(game2.engine, COUNTERFLUX, seat="A", zone="hand", ref="cflux-a2")
        sentinel2 = self._add_hidden_sentinel(game2, "C", "counterflux-overload")

        self._grant_main_priority(game2, "C", mana={"C": 1, "G": 1})
        self._cast_onto_stack(game2, "C", opp_bears, mana={"C": 1, "G": 1})
        self._cast_onto_stack(game2, "A", own_shock, mana={"R": 1}, targets=["D"])
        self._cast_onto_stack(game2, "B", opp_shock, mana={"R": 1}, targets=["A"])

        # Negative rollback: underfunded at {U}{U}{R} cannot pay Overload {1}{U}{U}{R}.
        pkt_under = self._advance_priority_to(game2, "A", mana={"U": 2, "R": 1})
        self.assertIsNone(self._find_cost_option_action(pkt_under, cflux2.ref, "overload"))

        self._set_mana(game2, "A", {"C": 1, "U": 2, "R": 1})
        game2.engine.permissions.invalidate_current()
        game2.engine.state.pending_decision = None
        game2.engine._grant_priority("A")
        game2.engine.pump()
        pkt_ov = game2.packet("pilot:A", full=True)
        ov_act = self._find_cost_option_action(pkt_ov, cflux2.ref, "overload")
        self.assertIsNotNone(ov_act, f"Missing overload Counterflux cast action: {pkt_ov}")

        # Negative rollback: wrong actor D cannot cast A's overloaded Counterflux.
        assert_rollback_unchanged(
            self,
            game2,
            lambda: game2.act("pilot:D", {"action_id": ov_act["id"], "cost_option": "overload", "pay": "auto"}),
        )

        res_ov = game2.act("pilot:A", {"action_id": ov_act["id"], "cost_option": "overload", "pay": "auto"})
        self.assertTrue(res_ov.ok, res_ov.summary)
        self.resolve(game2)

        self.assertEqual(game2.state.cards[opp_shock.object_id].zone, "graveyard")
        self.assertEqual(game2.state.cards[opp_bears.object_id].zone, "graveyard")
        self.assertEqual(game2.state.players["A"].life, 40)
        self.assertEqual(game2.state.players["D"].life, 38)
        self._assert_sentinel_private(game2, "C", sentinel2)
        assert_replay_hash_match(self, self, game2)


if __name__ == "__main__":
    unittest.main()
