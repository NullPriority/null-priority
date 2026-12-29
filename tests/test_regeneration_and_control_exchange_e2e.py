"""Real-engine E2E catalog-action suite for Orcish Healer regeneration abilities.

Covers Orcish Healer (9b7a0c9d-1045-4fc0-b5e3-18616106da08):
- {R}{R}, {T}: Target creature can't be regenerated this turn.
- {B}{B}{R}, {T}: Regenerate target black or green creature.
- {R}{G}{G}, {T}: Regenerate target black or green creature.

Note: Eyes Everywhere (7d0a1ae5-cd93-4789-9666-fc7bbbc6b613) and
Phyrexian Infiltrator (f444a0f8-32d8-4748-af58-51a1a8ed72b4) already have
full e2e_catalog_action coverage in tests/test_activated_control_exchange.py
and are intentionally not duplicated here.
"""

from __future__ import annotations

import unittest

from inherited_composition_fixture import InheritedNativeFixture
from mechanic_suite_support import (
    active_card_db_path,
    assert_replay_hash_match,
    assert_rollback_unchanged,
    assert_sentinel_hidden,
    make_unique_sentinel,
    require_catalog_card,
)
from quorune.card_programs import bind_card_program_runtime
from quorune.card_programs.adapters import compile_best_available_card_program
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.activated_cant_be_regenerated import has_regeneration_prohibition
from quorune.rules.capabilities import load_default_capability_registry
from quorune.semantics import SemanticRegistry
from quorune.turn_step_owner import TURN_STEPS


ORCISH_HEALER = "Orcish Healer"
ORCISH_HEALER_ORACLE_ID = "9b7a0c9d-1045-4fc0-b5e3-18616106da08"
GRIZZLY_BEARS = "Grizzly Bears"
PROFILE = "commander_review"


class OrcishHealerRegenerationE2ETests(InheritedNativeFixture, unittest.TestCase):
    register_fixture_cards_on_add = True

    @classmethod
    def setUpClass(cls) -> None:
        cls.db_path = active_card_db_path()
        cls.registry = load_default_capability_registry()
        cls.db = CardDatabase(cls.db_path)
        cls.deck = DeckDefinition(
            "Orcish Healer Regeneration E2E",
            [
                DeckEntry("Isamaru, Hound of Konda", 1, "commander"),
                DeckEntry("Mountain", 30),
            ],
            ["Isamaru, Hound of Konda"],
        )

    @classmethod
    def tearDownClass(cls) -> None:
        cls.db.close()

    def _board(
        self,
        seed: int,
        mana: dict[str, int],
        *,
        bears_seat: str = "A",
        bears_regen_shields: int = 0,
        sentinel_seat: str = "D",
        sentinel_tag: str = "hand",
    ):
        require_catalog_card(self, self.db, ORCISH_HEALER)
        require_catalog_card(self, self.db, GRIZZLY_BEARS)
        game = self.session(seed)
        healer = self.add(game.engine, ORCISH_HEALER, seat="A")
        healer.acquired_control_turn_count = -1
        healer.tapped = False
        bears = self.add(game.engine, GRIZZLY_BEARS, seat=bears_seat)
        if bears_regen_shields:
            bears.regeneration_shields = bears_regen_shields
        sentinel_ref = self._add_hidden_sentinel(game, sentinel_seat, sentinel_tag)
        game.state.config.semantic_policy = "trusted_only"
        self.assert_closed(game, healer)
        programs = game.engine.semantics.programs_for_oracle(healer.oracle_id)
        self.assertTrue(programs)
        self.assertTrue(
            all(game.engine.semantic_program_is_current_trusted(p) for p in programs)
        )
        engine = game.engine
        engine.permissions.invalidate_current()
        engine.state.pending_decision = None
        engine.state.started = True
        engine.state.active_player = "A"
        engine.state.phase = "precombat_main"
        engine.state.step = "main"
        engine.state.phase_index = TURN_STEPS.index(("precombat_main", "main"))
        engine.state.priority_passes = []
        player = engine.state.players["A"]
        for color in ("W", "U", "B", "R", "G", "C"):
            player.mana_pool[color] = 0
        player.mana_pool.update(mana)
        engine._grant_priority("A")
        engine.pump()
        return game, healer, bears, sentinel_ref

    def _add_hidden_sentinel(self, game, seat: str, tag: str) -> str:
        sentinel_ref = make_unique_sentinel("orcish-healer", tag)
        card = self.add(game.engine, "Mountain", seat=seat, zone="hand", ref=sentinel_ref)
        card.known_to = [seat]
        card.revealed_to = []
        return sentinel_ref

    def _assert_sentinel_private(self, game, owner: str, sentinel_ref: str) -> None:
        hidden_from = [f"pilot:{seat}" for seat in game.engine.seats if seat != owner]
        hidden_from.append("spectator")
        assert_sentinel_hidden(self, game, sentinel_ref, hidden_from)

    def _healer_offers(self, game, healer) -> list[dict]:
        packet = game.packet("pilot:A", full=True)
        decision = packet.get("decision") or {}
        ctx = decision.get("ctx") or {}
        legal = ctx.get("legal") or {}
        prefix = f"activate:{healer.ref}:"
        return [
            dict(entry)
            for entry in (legal.get("actions") or ())
            if isinstance(entry, dict) and str(entry.get("id") or "").startswith(prefix)
        ]

    def _pick_offer(self, game, healer, *, mana_cost: dict[str, int] | None = None, label_substr: str | None = None) -> dict:
        offers = self._healer_offers(game, healer)
        self.assertTrue(offers, "Expected Orcish Healer activated offers in legal.actions")
        for offer in offers:
            if mana_cost is not None:
                if (offer.get("cost_summary") or {}).get("m") != mana_cost:
                    continue
            if label_substr is not None:
                if label_substr.casefold() not in str(offer.get("label") or "").casefold():
                    continue
            return offer
        self.fail(f"No Orcish Healer offer matching mana={mana_cost!r} label={label_substr!r} in {offers!r}")

    def test_orcish_healer_compile_and_strict_binding_contract(self) -> None:
        record = require_catalog_card(self, self.db, ORCISH_HEALER)
        self.assertEqual(ORCISH_HEALER_ORACLE_ID, record.oracle_id)
        ir = compile_oracle_card(
            record, capability_registry=self.registry, capability_profile=PROFILE
        )
        self.assertEqual("exact", ir.status, ir.material_residuals)
        self.assertFalse(ir.material_residuals)
        self.assertEqual(3, len(ir.faces[0].nodes))
        program = compile_best_available_card_program(
            self.db,
            record,
            semantic_registry=SemanticRegistry(),
            capability_registry=self.registry,
            capability_profile=PROFILE,
        )
        binding = bind_card_program_runtime(
            program, capability_registry=self.registry, profile=PROFILE
        )
        self.assertTrue(binding["strict_capability_ready"], binding["blockers"])
        self.assertTrue(binding["compatible_ready"], binding["blockers"])
        self.assertEqual([], binding["blockers"])

    def test_orcish_healer_cant_be_regenerated_blocks_regeneration_shield_e2e(self) -> None:
        game, healer, bears, sentinel_ref = self._board(
            70113001,
            {"R": 2},
            bears_seat="B",
            bears_regen_shields=1,
            sentinel_seat="D",
            sentinel_tag="cant-regen-hand",
        )

        offer = self._pick_offer(game, healer, mana_cost={"R": 2}, label_substr="can't be regenerated")
        command = {"action_id": offer["id"], "targets": [bears.ref], "pay": "auto"}

        assert_rollback_unchanged(
            self,
            game,
            lambda: game.act("pilot:D", command),
        )
        accepted = game.act("pilot:A", command)
        self.assertTrue(accepted.ok, accepted)
        self.assertEqual([bears.ref], game.state.stack[-1].targets)
        self.assertIsNone(self.resolve(game))

        self.assertTrue(game.state.cards[healer.object_id].tapped)
        self.assertEqual(0, game.state.players["A"].mana_pool["R"])
        self.assertTrue(
            has_regeneration_prohibition(game.engine, bears),
            f"Expected active regeneration prohibition on {bears.ref}",
        )
        self._assert_sentinel_private(game, "D", sentinel_ref)
        reloaded = assert_replay_hash_match(self, self, game)
        self.assertEqual(
            authoritative_state_hash(self.replay(reloaded, load=True).state),
            authoritative_state_hash(game.state),
        )

    def test_orcish_healer_bbr_regenerate_grants_shield_and_rejects_wrong_color_e2e(self) -> None:
        game, healer, bears, sentinel_ref = self._board(
            70113002,
            {"B": 2, "R": 1},
            bears_seat="A",
            sentinel_seat="C",
            sentinel_tag="bbr-regen-hand",
        )

        offer = self._pick_offer(game, healer, mana_cost={"B": 2, "R": 1}, label_substr="Regenerate")
        legal_cmd = {"action_id": offer["id"], "targets": [bears.ref], "pay": "auto"}
        illegal_target_cmd = {"action_id": offer["id"], "targets": [healer.ref], "pay": "auto"}

        assert_rollback_unchanged(
            self,
            game,
            lambda: game.act("pilot:D", legal_cmd),
        )
        assert_rollback_unchanged(
            self,
            game,
            lambda: game.act("pilot:A", illegal_target_cmd),
        )
        accepted = game.act("pilot:A", legal_cmd)
        self.assertTrue(accepted.ok, accepted)
        self.assertEqual([bears.ref], game.state.stack[-1].targets)
        self.assertIsNone(self.resolve(game))

        self.assertTrue(game.state.cards[healer.object_id].tapped)
        self.assertEqual(0, game.state.players["A"].mana_pool["B"])
        self.assertEqual(0, game.state.players["A"].mana_pool["R"])
        self.assertEqual(1, game.state.cards[bears.object_id].regeneration_shields)
        self._assert_sentinel_private(game, "C", sentinel_ref)
        reloaded = assert_replay_hash_match(self, self, game)
        self.assertEqual(
            authoritative_state_hash(self.replay(reloaded, load=True).state),
            authoritative_state_hash(game.state),
        )

    def test_orcish_healer_rgg_regenerate_grants_shield_and_rejects_wrong_color_e2e(self) -> None:
        game, healer, bears, sentinel_ref = self._board(
            70113003,
            {"R": 1, "G": 2},
            bears_seat="A",
            sentinel_seat="B",
            sentinel_tag="rgg-regen-hand",
        )

        offer = self._pick_offer(game, healer, mana_cost={"G": 2, "R": 1}, label_substr="Regenerate")
        legal_cmd = {"action_id": offer["id"], "targets": [bears.ref], "pay": "auto"}
        illegal_target_cmd = {"action_id": offer["id"], "targets": [healer.ref], "pay": "auto"}

        assert_rollback_unchanged(
            self,
            game,
            lambda: game.act("pilot:D", legal_cmd),
        )
        assert_rollback_unchanged(
            self,
            game,
            lambda: game.act("pilot:A", illegal_target_cmd),
        )
        accepted = game.act("pilot:A", legal_cmd)
        self.assertTrue(accepted.ok, accepted)
        self.assertEqual([bears.ref], game.state.stack[-1].targets)
        self.assertIsNone(self.resolve(game))

        self.assertTrue(game.state.cards[healer.object_id].tapped)
        self.assertEqual(0, game.state.players["A"].mana_pool["R"])
        self.assertEqual(0, game.state.players["A"].mana_pool["G"])
        self.assertEqual(1, game.state.cards[bears.object_id].regeneration_shields)
        self._assert_sentinel_private(game, "B", sentinel_ref)
        reloaded = assert_replay_hash_match(self, self, game)
        self.assertEqual(
            authoritative_state_hash(self.replay(reloaded, load=True).state),
            authoritative_state_hash(game.state),
        )
