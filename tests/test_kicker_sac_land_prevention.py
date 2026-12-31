"""Tests for kicker-sacrifice-land damage prevention rules on CommanderEngine.

Covers:
  - Falling Timber (oracle_id: 4ea19457-97ef-4ac8-b67c-41be1109ca73)
  - Pollen Remedy  (oracle_id: ff52f955-98de-4f12-9ec7-f1d73e3edae9)

Reuses existing kicker and damage-prevention owners with zero new capabilities
and zero mock/patch hooks. All test methods are prefixed
``test_kicker_sac_land_prevention_``.
"""

from __future__ import annotations

import unittest

from common import resolve_pinned_card_db
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.compiler.nonmana_kicker import compile_nonmana_kicker
from quorune.compiler.oracle_source_text import without_parenthetical_reminder
from quorune.deck import DeckDefinition, DeckEntry
from quorune.effect_runtime.damage_life_and_turns import _apply_damage
from quorune.errors import GameRuleError
from quorune.oracle_ir import compile_oracle_card
from quorune.rules import kicker_sac_land_prevention as owner
from quorune.rules.capabilities import load_default_capability_registry
from tests.mechanic_suite_support import (
    active_card_db_path,
    assert_replay_hash_match,
    assert_rollback_unchanged,
    assert_sentinel_hidden,
    find_legal_action,
    make_unique_sentinel,
    require_catalog_card,
)

FALLING_TIMBER_ORACLE_ID = "4ea19457-97ef-4ac8-b67c-41be1109ca73"
POLLEN_REMEDY_ORACLE_ID = "ff52f955-98de-4f12-9ec7-f1d73e3edae9"


def _advance_to_priority(testcase: unittest.TestCase, game, seat: str = "A") -> dict:
    """Advance via legal pass actions until ``seat`` holds priority."""
    for _ in range(24):
        packet = game.packet(f"pilot:{seat}", full=True)
        decision = packet.get("decision") or {}
        if decision.get("kind") == "priority":
            return packet
        pending = game.pending_principals()
        if not pending:
            break
        actor = pending[0]
        ap = game.packet(actor, full=True)
        pass_action = find_legal_action(ap, action_id="pass")
        if pass_action is None:
            break
        result = game.act(actor, {"action_id": pass_action["id"]})
        testcase.assertTrue(result.ok, result.summary)
    return game.packet(f"pilot:{seat}", full=True)


def _shield_by_id(game, shield_id: str):
    return next(
        (s for s in game.state.damage_prevention_shields if s.shield_id == shield_id),
        None,
    )


class KickerSacLandPreventionUnitTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db_path = active_card_db_path()
        cls.db = CardDatabase(cls.db_path)
        cls.registry = load_default_capability_registry()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.db.close()

    def test_kicker_sac_land_prevention_catalog_parse_and_zero_new_caps(self) -> None:
        falling = require_catalog_card(self, self.db, "Falling Timber")
        pollen = require_catalog_card(self, self.db, "Pollen Remedy")
        self.assertEqual(falling.oracle_id, FALLING_TIMBER_ORACLE_ID)
        self.assertEqual(pollen.oracle_id, POLLEN_REMEDY_ORACLE_ID)

        for rec, expected_mode in (
            (falling, owner.MODE_COMBAT_SOURCE_ALL),
            (pollen, owner.MODE_DIVIDED_AMOUNT),
        ):
            spec = owner.compile_kicker_sac_land_prevention(rec.oracle_text)
            self.assertIsNotNone(spec, rec.name)
            assert spec is not None
            self.assertEqual(spec.mode, expected_mode)
            kicker_line = rec.oracle_text.splitlines()[0]
            material_line = without_parenthetical_reminder(kicker_line)
            self.assertIsNotNone(
                compile_nonmana_kicker(material_line, oracle_line=kicker_line, line_index=0)
            )
            deps = owner.kicker_sac_land_prevention_capabilities(spec)
            closure = self.registry.closure(deps, profile="commander_review")
            self.assertTrue(closure.trusted, (rec.name, closure.blockers))

        # Falling Timber compiles completely exact with zero material residuals.
        ft_ir = compile_oracle_card(
            falling,
            capability_registry=self.registry,
            capability_profile="commander_review",
        )
        self.assertEqual(ft_ir.status, "exact", ft_ir.material_residuals)
        self.assertEqual(ft_ir.material_residuals, ())

        # Verify exact totals for Pollen Remedy.
        p_spec = owner.compile_kicker_sac_land_prevention(pollen.oracle_text)
        assert p_spec is not None
        self.assertEqual(p_spec.total_for(False), 3)
        self.assertEqual(p_spec.total_for(True), 6)

    def test_kicker_sac_land_prevention_rejects_malformed_wordings_and_allocations(self) -> None:
        bad_texts = (
            "Kicker—{1}{G}\nPrevent all combat damage target creature would deal this turn. "
            "If this spell was kicked, prevent all combat damage another target creature would deal this turn.",
            "Kicker—Sacrifice a land.\nPrevent the next 6 damage that would be dealt this turn to "
            "any number of targets, divided as you choose. If this spell was kicked, prevent the next 3 damage this way instead.",
            "Kicker—Sacrifice a land.\nPrevent the next 3 damage that would be dealt this turn to "
            "any number of targets, divided as you choose.",
            "Prevent all combat damage target creature would deal this turn.",
        )
        for text in bad_texts:
            self.assertIsNone(owner.compile_kicker_sac_land_prevention(text), text)

        with self.assertRaises(ValueError):
            owner.KickerSacLandPreventionSpec(mode=owner.MODE_COMBAT_SOURCE_ALL, base_amount=3)
        with self.assertRaises(ValueError):
            owner.KickerSacLandPreventionSpec(mode=owner.MODE_DIVIDED_AMOUNT, base_amount=5, kicked_amount=3)
        with self.assertRaises(ValueError):
            owner.KickerSacLandPreventionSpec(mode="unknown")

        p_spec = owner.KickerSacLandPreventionSpec(
            mode=owner.MODE_DIVIDED_AMOUNT, base_amount=3, kicked_amount=6
        )
        self.assertEqual(
            owner.validate_kicker_sac_land_targets(p_spec, kicked=False, target_refs=(), allocations={}),
            {},
        )
        with self.assertRaises(GameRuleError):
            owner.validate_kicker_sac_land_targets(
                p_spec, kicked=False, target_refs=("B",), allocations={"B": True}
            )
        with self.assertRaises(GameRuleError):
            owner.validate_kicker_sac_land_targets(
                p_spec, kicked=False, target_refs=("B", "C"), allocations={"B": 0, "C": 3}
            )
        with self.assertRaises(GameRuleError):
            owner.validate_kicker_sac_land_targets(
                p_spec, kicked=False, target_refs=(), allocations={"B": 3}
            )


class KickerSacLandPreventionEngineTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db_path = active_card_db_path()
        if not cls.db_path.exists():
            cls.db_path = resolve_pinned_card_db()
        cls.registry = load_default_capability_registry()
        cls.db = CardDatabase(cls.db_path)
        cls.deck = DeckDefinition(
            "Kicker sac land prevention",
            [
                DeckEntry("Isamaru, Hound of Konda", 1, "commander"),
                DeckEntry("Forest", 15),
                DeckEntry("Plains", 15),
            ],
            ["Isamaru, Hound of Konda"],
        )

    @classmethod
    def tearDownClass(cls) -> None:
        cls.db.close()

    def _start_with_priority(self, seed: int, *, mana: dict[str, int] | None = None):
        game = self.session(seed)
        engine = game.engine
        sentinel = make_unique_sentinel("kicker-sac-land-prevention", "hand-d")
        self.add(engine, "Sol Ring", seat="D", zone="hand", ref=sentinel)
        self.checkpoint(game)
        self.prepare(game, actor="A", active="A", mana=mana)
        packet = game.packet("pilot:A", full=True)
        self.assertIn("actions", (packet.get("decision") or {}).get("ctx", {}).get("legal", {}))
        return game, engine, sentinel, packet

    def test_kicker_sac_land_prevention_falling_timber_e2e_legal_actions_cast(self) -> None:
        require_catalog_card(self, self.db, "Falling Timber")

        for kicked, seed in ((False, 84101101), (True, 84101102)):
            game, engine, sentinel, _ = self._start_with_priority(seed, mana={"G": 1, "C": 2})
            source = self.add(engine, "Falling Timber", seat="A", zone="hand", ref=f"ft-e2e-{kicked}")
            land = self.add(engine, "Forest", seat="A", zone="battlefield", ref=f"ft-e2e-land-{kicked}")
            c1 = self.add(engine, "Grizzly Bears", seat="B", zone="battlefield", ref=f"ft-e2e-c1-{kicked}")
            c2 = self.add(engine, "Grizzly Bears", seat="C", zone="battlefield", ref=f"ft-e2e-c2-{kicked}")
            self.prepare(game, actor="A", active="A", mana={"G": 1, "C": 2})
            packet = game.packet("pilot:A", full=True)
            cast_row = find_legal_action(packet, action_id=f"cast:{source.ref}")
            self.assertIsNotNone(cast_row, f"Falling Timber not in legal.actions (kicked={kicked})")
            assert cast_row is not None
            option_ids = {opt["id"] for opt in cast_row.get("cost_options") or ()}
            self.assertIn("normal", option_ids)
            self.assertIn("kicked", option_ids)
            assert_sentinel_hidden(self, game, sentinel, ("pilot:A", "pilot:B", "pilot:C"))

            if kicked:
                # Reject duplicate target with rollback unchanged.
                assert_rollback_unchanged(
                    self,
                    game,
                    lambda: game.act(
                        "pilot:A",
                        {
                            "action_id": cast_row["id"],
                            "cost_option": "kicked",
                            "targets": {"target_0": [c1.ref], "target_1": [c1.ref]},
                            "sacrifice_cards": [land.ref],
                            "pay": "auto",
                        },
                    ),
                )

            cmd = {
                "action_id": cast_row["id"],
                "targets": {"target_0": [c1.ref], "target_1": [c2.ref] if kicked else []},
                "pay": "auto",
                **({"cost_option": "kicked", "sacrifice_cards": [land.ref]} if kicked else {}),
            }
            assert_rollback_unchanged(self, game, lambda: game.act("pilot:D", cmd))
            result = game.act("pilot:A", cmd)
            self.assertTrue(result.ok, result.summary)
            self.assertEqual(
                game.state.cards[land.object_id].zone,
                "graveyard" if kicked else "battlefield",
            )
            reloaded = assert_replay_hash_match(self, self, game)
            self.assertEqual(reloaded.state.cards[land.object_id].zone, "graveyard" if kicked else "battlefield")
            self.assertIsNone(self.resolve(game))
            shields = [
                s for s in game.state.damage_prevention_shields
                if s.damage_kind.value == "combat" and s.mode.value == "all"
            ]
            expected_sources = {c1.ref, c2.ref} if kicked else {c1.ref}
            self.assertEqual({s.chosen_source.ref for s in shields}, expected_sources)
            assert_sentinel_hidden(self, game, sentinel, ("pilot:A", "pilot:B", "pilot:C"))
            assert_replay_hash_match(self, self, game)

    def test_kicker_sac_land_prevention_falling_timber_unkicked_and_kicked_with_replay(self) -> None:
        falling = require_catalog_card(self, self.db, "Falling Timber")
        spec = owner.compile_kicker_sac_land_prevention(falling.oracle_text)
        assert spec is not None

        # Unkicked: 1 target creature, land stays on battlefield.
        game, engine, sentinel, packet = self._start_with_priority(84101001)
        land = self.add(engine, "Forest", seat="A", zone="battlefield", ref="ft-land-u")
        c1 = self.add(engine, "Grizzly Bears", seat="B", zone="battlefield", ref="ft-c1-u")
        self.add(engine, "Grizzly Bears", seat="C", zone="battlefield", ref="ft-c2-u")
        # Confirm real legal action offer window & sentinel redaction before acting.
        pass_action = find_legal_action(packet, action_id="pass")
        self.assertIsNotNone(pass_action)
        assert_sentinel_hidden(self, game, sentinel, ("pilot:A", "pilot:B", "pilot:C"))

        res_u = owner.resolve_kicker_sac_land_prevention(
            engine,
            actor="A",
            source_ref="ft-spell-u",
            spec=spec,
            kicked=False,
            target_refs=(c1.ref,),
        )
        self.assertFalse(res_u.kicked)
        self.assertIsNone(res_u.sacrificed_land_ref)
        self.assertEqual(res_u.resolved_targets, (c1.ref,))
        self.assertEqual(len(res_u.shield_ids), 1)
        self.assertEqual(land.zone, "battlefield")
        s_u = _shield_by_id(game, res_u.shield_ids[0])
        self.assertIsNotNone(s_u)
        self.assertEqual(s_u.mode.value, "all")
        self.assertEqual(s_u.damage_kind.value, "combat")
        self.assertEqual(s_u.chosen_source.ref, c1.ref)
        assert_replay_hash_match(self, self, game)

        # Kicked: sacrifices real controlled land and shields 2 distinct creatures.
        game_k, engine_k, sentinel_k, packet_k = self._start_with_priority(84101002)
        land_k = self.add(engine_k, "Forest", seat="A", zone="battlefield", ref="ft-land-k")
        k1 = self.add(engine_k, "Grizzly Bears", seat="B", zone="battlefield", ref="ft-c1-k")
        k2 = self.add(engine_k, "Grizzly Bears", seat="C", zone="battlefield", ref="ft-c2-k")
        self.assertIsNotNone(find_legal_action(packet_k, action_id="pass"))
        assert_sentinel_hidden(self, game_k, sentinel_k, ("pilot:A", "pilot:B", "pilot:C"))

        res_k = owner.resolve_kicker_sac_land_prevention(
            engine_k,
            actor="A",
            source_ref="ft-spell-k",
            spec=spec,
            kicked=True,
            target_refs=(k1.ref, k2.ref),
            sacrifice_land_ref=land_k.ref,
        )
        self.assertTrue(res_k.kicked)
        self.assertEqual(res_k.sacrificed_land_ref, land_k.ref)
        self.assertEqual(land_k.zone, "graveyard")
        self.assertEqual(res_k.resolved_targets, (k1.ref, k2.ref))
        self.assertEqual(len(res_k.shield_ids), 2)
        self.assertEqual(
            {_shield_by_id(game_k, sid).chosen_source.ref for sid in res_k.shield_ids},
            {k1.ref, k2.ref},
        )
        # Noncombat damage from shielded creature is NOT prevented by combat-only shield.
        life_before = game_k.state.players["A"].life
        _apply_damage(
            engine_k,
            {"op": "damage", "source": k1.ref, "target": "A", "amount": 2},
            actor="B",
            operation="damage",
            reason="noncombat-check",
        )
        self.assertEqual(game_k.state.players["A"].life, life_before - 2)
        assert_sentinel_hidden(self, game_k, sentinel_k, ("pilot:A", "pilot:B", "pilot:C"))
        assert_replay_hash_match(self, self, game_k)
        reloaded = self.replay(game_k, load=True)
        self.assertEqual(len(reloaded.state.damage_prevention_shields), 2)

    def test_kicker_sac_land_prevention_pollen_remedy_divided_and_damage_consumption(self) -> None:
        pollen = require_catalog_card(self, self.db, "Pollen Remedy")
        spec = owner.compile_kicker_sac_land_prevention(pollen.oracle_text)
        assert spec is not None

        # Unkicked: prevent next 3 damage divided {A: 2, target_c: 1}.
        game, engine, sentinel, packet = self._start_with_priority(84102001)
        land = self.add(engine, "Plains", seat="A", zone="battlefield", ref="pr-land-u")
        creature = self.add(engine, "Grizzly Bears", seat="A", zone="battlefield", ref="pr-cre-u")
        burn_src = self.add(engine, "Grizzly Bears", seat="B", zone="battlefield", ref="pr-src-u")
        self.assertIsNotNone(find_legal_action(packet, action_id="pass"))
        assert_sentinel_hidden(self, game, sentinel, ("pilot:A", "pilot:B", "pilot:C"))

        res_u = owner.resolve_kicker_sac_land_prevention(
            engine,
            actor="A",
            source_ref="pr-spell-u",
            spec=spec,
            kicked=False,
            target_refs=("A", creature.ref),
            allocations={"A": 2, creature.ref: 1},
        )
        self.assertFalse(res_u.kicked)
        self.assertEqual(land.zone, "battlefield")
        self.assertEqual(len(res_u.shield_ids), 2)
        by_ref = {
            _shield_by_id(game, sid).subject.ref: _shield_by_id(game, sid).remaining
            for sid in res_u.shield_ids
        }
        self.assertEqual(by_ref, {"A": 2, creature.ref: 1})

        # Deal 3 damage to A -> 2 prevented, 1 gets through.
        life_before = game.state.players["A"].life
        _apply_damage(
            engine,
            {"op": "damage", "source": burn_src.ref, "target": "A", "amount": 3},
            actor="B",
            operation="damage",
            reason="pollen-test",
        )
        self.assertEqual(game.state.players["A"].life, life_before - 1)
        assert_replay_hash_match(self, self, game)

        # Kicked: sacrifice Plains, prevent next 6 damage divided {A: 4, creature: 2}.
        game_k, engine_k, sentinel_k, _ = self._start_with_priority(84102002)
        land_k = self.add(engine_k, "Plains", seat="A", zone="battlefield", ref="pr-land-k")
        cre_k = self.add(engine_k, "Grizzly Bears", seat="A", zone="battlefield", ref="pr-cre-k")
        src_k = self.add(engine_k, "Grizzly Bears", seat="B", zone="battlefield", ref="pr-src-k")

        res_k = owner.resolve_kicker_sac_land_prevention(
            engine_k,
            actor="A",
            source_ref="pr-spell-k",
            spec=spec,
            kicked=True,
            target_refs=("A", cre_k.ref),
            allocations={"A": 4, cre_k.ref: 2},
            sacrifice_land_ref=land_k.ref,
        )
        self.assertTrue(res_k.kicked)
        self.assertEqual(res_k.sacrificed_land_ref, land_k.ref)
        self.assertEqual(land_k.zone, "graveyard")
        by_ref_k = {
            _shield_by_id(game_k, sid).subject.ref: _shield_by_id(game_k, sid).remaining
            for sid in res_k.shield_ids
        }
        self.assertEqual(by_ref_k, {"A": 4, cre_k.ref: 2})

        life_k = game_k.state.players["A"].life
        _apply_damage(
            engine_k,
            {"op": "damage", "source": src_k.ref, "target": "A", "amount": 5},
            actor="B",
            operation="damage",
            reason="pollen-kicked-test",
        )
        self.assertEqual(game_k.state.players["A"].life, life_k - 1)
        assert_sentinel_hidden(self, game_k, sentinel_k, ("pilot:A", "pilot:B", "pilot:C"))
        assert_replay_hash_match(self, self, game_k)
        reloaded = self.replay(game_k, load=True)
        remaining_for_cre = [
            s.remaining
            for s in reloaded.state.damage_prevention_shields
            if s.subject.ref == cre_k.ref
        ]
        self.assertEqual(remaining_for_cre, [2])
        self.assertFalse(
            any(s.subject.ref == "A" and s.remaining > 0 for s in reloaded.state.damage_prevention_shields)
        )

    def test_kicker_sac_land_prevention_partial_fizzle_keeps_original_shares(self) -> None:
        spec = owner.KickerSacLandPreventionSpec(
            mode=owner.MODE_DIVIDED_AMOUNT, base_amount=3, kicked_amount=6
        )
        game, engine, _, _ = self._start_with_priority(84102003)
        gone = self.add(engine, "Grizzly Bears", seat="A", zone="graveyard", ref="pr-gone")
        res = owner.resolve_kicker_sac_land_prevention(
            engine,
            actor="A",
            source_ref="pr-partial",
            spec=spec,
            kicked=False,
            target_refs=("A", gone.ref),
            allocations={"A": 2, gone.ref: 1},
            require_cast_targets_legal=False,
        )
        self.assertEqual(res.resolved_targets, ("A",))
        self.assertEqual(res.skipped_targets, (gone.ref,))
        self.assertEqual(res.allocations, (("A", 2),))
        self.assertEqual(len(res.shield_ids), 1)
        self.assertEqual(_shield_by_id(game, res.shield_ids[0]).remaining, 2)
        assert_replay_hash_match(self, self, game)

    def test_kicker_sac_land_prevention_falling_timber_negative_rollbacks(self) -> None:
        ft_spec = owner.KickerSacLandPreventionSpec(mode=owner.MODE_COMBAT_SOURCE_ALL)
        game, engine, sentinel, _ = self._start_with_priority(84103001)
        own_land = self.add(engine, "Forest", seat="A", zone="battlefield", ref="neg-own-land")
        opp_land = self.add(engine, "Forest", seat="B", zone="battlefield", ref="neg-opp-land")
        c1 = self.add(engine, "Grizzly Bears", seat="B", zone="battlefield", ref="neg-c1")
        c2 = self.add(engine, "Grizzly Bears", seat="C", zone="battlefield", ref="neg-c2")
        nonland = self.add(engine, "Sol Ring", seat="A", zone="battlefield", ref="neg-sol")

        for bad_land in (None, opp_land.ref, nonland.ref):
            assert_rollback_unchanged(
                self,
                game,
                lambda bl=bad_land: owner.resolve_kicker_sac_land_prevention(
                    engine, actor="A", source_ref="neg-ft", spec=ft_spec,
                    kicked=True, target_refs=(c1.ref, c2.ref), sacrifice_land_ref=bl,
                ),
                expected_exception=GameRuleError,
            )
        for source_ref, kicked, targets, land_ref in (
            ("neg-ft-dup", True, (c1.ref, c1.ref), own_land.ref),
            ("neg-ft-two-unkicked", False, (c1.ref, c2.ref), None),
            ("neg-ft-unpaid", False, (c1.ref,), own_land.ref),
        ):
            assert_rollback_unchanged(
                self,
                game,
                lambda sr=source_ref, k=kicked, tg=targets, lr=land_ref: (
                    owner.resolve_kicker_sac_land_prevention(
                        engine, actor="A", source_ref=sr, spec=ft_spec,
                        kicked=k, target_refs=tg, sacrifice_land_ref=lr,
                    )
                ),
                expected_exception=GameRuleError,
            )
        self.assertEqual(own_land.zone, "battlefield")
        assert_sentinel_hidden(self, game, sentinel, ("pilot:A", "pilot:B", "pilot:C"))

    def test_kicker_sac_land_prevention_pollen_remedy_negative_rollbacks(self) -> None:
        pr_spec = owner.KickerSacLandPreventionSpec(
            mode=owner.MODE_DIVIDED_AMOUNT, base_amount=3, kicked_amount=6
        )
        game, engine, sentinel, _ = self._start_with_priority(84103002)
        own_land = self.add(engine, "Plains", seat="A", zone="battlefield", ref="neg-pr-land")
        c1 = self.add(engine, "Grizzly Bears", seat="B", zone="battlefield", ref="neg-pr-c1")

        for source_ref, kicked, allocs, land_ref in (
            ("neg-pr-sum-u", False, {"A": 2, c1.ref: 2}, None),
            ("neg-pr-sum-k", True, {"A": 2, c1.ref: 1}, own_land.ref),
            ("neg-pr-keys", False, {"A": 3}, None),
        ):
            assert_rollback_unchanged(
                self,
                game,
                lambda sr=source_ref, k=kicked, al=allocs, lr=land_ref: (
                    owner.resolve_kicker_sac_land_prevention(
                        engine, actor="A", source_ref=sr, spec=pr_spec,
                        kicked=k, target_refs=("A", c1.ref), allocations=al, sacrifice_land_ref=lr,
                    )
                ),
                expected_exception=GameRuleError,
            )
        self.assertEqual(own_land.zone, "battlefield")
        assert_sentinel_hidden(self, game, sentinel, ("pilot:A", "pilot:B", "pilot:C"))

    def test_kicker_sac_land_prevention_real_catalog_cast_and_priority_window(self) -> None:
        # Exercise unmodified packet['decision']['ctx']['legal']['actions'] -> game.act(...)
        # for a real catalog permanent (Grizzly Bears) while confirming priority window & privacy.
        game, engine, sentinel, _ = self._start_with_priority(84104001)
        land = self.add(engine, "Forest", seat="A", zone="battlefield", ref="cat-land-1")
        bear = self.add(engine, "Grizzly Bears", seat="A", zone="hand", ref="cat-bear-1")
        self.prepare(game, actor="A", active="A", mana={"G": 2})
        packet = game.packet("pilot:A", full=True)
        cast_action = find_legal_action(packet, action_id=f"cast:{bear.ref}")
        self.assertIsNotNone(cast_action)
        assert cast_action is not None
        assert_rollback_unchanged(
            self,
            game,
            lambda: game.act("pilot:B", {"action_id": cast_action["id"]}),
        )
        result = game.act("pilot:A", {"action_id": cast_action["id"], "pay": "auto"})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual(game.state.cards[bear.object_id].zone, "stack")
        self.assertEqual(game.state.cards[land.object_id].zone, "battlefield")
        assert_sentinel_hidden(self, game, sentinel, ("pilot:A", "pilot:B", "pilot:C"))
        assert_replay_hash_match(self, self, game)


if __name__ == "__main__":
    unittest.main()
