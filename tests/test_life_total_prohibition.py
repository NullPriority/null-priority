from __future__ import annotations
import scenario_protocol_fixture as scenario
from quorune.rules.capabilities import read_capability_registry_document

"""The controller's settled life total uses the same authority as payment and damage."""

from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.life_gain_permission import ALLOW_ALL_LIFE_GAIN
from quorune.life_state import LifeStateError, available_life_for_payment, prepare_life_payment
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.semantic_runtime.life_prohibitions import collect_life_gain_permissions
from scripts.build_test_database import build_fixture_database


ORIGINAL = "Platinum Emperion"


class LifeTotalProhibitionTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def use_database(cls, path):
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Current controller life total", [
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"),
            DeckEntry("Plains", 30),
        ], ["Isamaru, Hound of Konda"])

    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        database = Path(cls.temporary.name) / "life-total-prohibition.sqlite3"
        fixtures = ROOT / "tests" / "fixtures"
        build_fixture_database([
            fixtures / "life-total-prohibition-cards.json",
            fixtures / "life-gain-prohibition-cards.json",
            fixtures / "player-life-exchange-cards.json",
            fixtures / "bound-effect-program-cards.json",
            fixtures / "current-life-effect-amount-cards.json",
            fixtures / "life-total-setting-cards.json",
            fixtures / "color-cast-land-entry-cards.json",
        ], database)
        cls.use_database(database)

    def submit(self, game, seat, command, *, valid=True):
        before = authoritative_state_hash(game.state)
        result = game.act("pilot:" + seat, command)
        self.assertEqual(valid, result.ok, result.summary)
        if not valid:
            self.assertEqual(before, authoritative_state_hash(game.state))

    def actions(self, game, seat):
        self.priority(game, seat)
        return {row["id"]: row for row in game.packet("pilot:" + seat, full=True)["decision"]["ctx"]["legal"]["actions"]}

    def test_actual_cast_keeps_damage_and_draw_but_blocks_life_until_source_departure(self):
        game = self.session(119_800_101)
        game.state.config.semantic_policy = "trusted_only"
        source = self.add(game.engine, ORIGINAL, zone="hand")
        erebos = self.add(game.engine, "Erebos, God of the Dead")
        bolt = self.add(game.engine, "Lightning Bolt", seat="B", zone="hand")
        destroy = self.add(game.engine, "Disenchant", seat="B", zone="hand")
        draw = self.add(game.engine, "Revitalize", zone="hand")
        self.add(game.engine, "Plains", ref="life-lock-white-a")
        self.add(game.engine, "Swamp", ref="life-lock-black-a")
        self.add(game.engine, "Plains", seat="B", ref="life-lock-white-b")
        self.add(game.engine, "Mountain", seat="B", ref="life-lock-red-b")
        for card in (source, erebos, bolt, destroy, draw):
            self.assert_closed(game, card)
        self.prepare(game, mana={"C": 11})
        game.state.players["B"].mana_pool["C"] = 1
        self.checkpoint(game)

        self.cast(game, "A", source)
        self.assertIsNone(self.resolve(game))
        permission = collect_life_gain_permissions(game.engine)
        self.assertFalse(permission.allows_gain("A"))
        self.assertFalse(permission.allows_loss("A"))
        self.assertTrue(permission.allows_loss("B"))
        self.assertEqual(0, available_life_for_payment(game.engine, "A"))
        zero = prepare_life_payment(game.engine, "A", 0)
        self.assertEqual(0, zero.amount)
        with self.assertRaises(LifeStateError):
            prepare_life_payment(game.engine, "A", 1)

        before = game.state.players["A"].life
        self.cast(game, "B", bolt, ["A"])
        self.assertIsNone(self.resolve(game))
        self.assertEqual(before, game.state.players["A"].life)
        self.assertTrue(any(event.code == "effect.damage" and event.details.get("target") == "A"
                            and event.details.get("amount") == 3 for event in game.state.events))

        prior_hand = set(game.state.players["A"].zones["hand"])
        self.cast(game, "A", draw)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(before, game.state.players["A"].life)
        gained, = set(game.state.players["A"].zones["hand"]) - prior_hand
        gained_ref = game.state.cards[gained].ref
        for seat in "BCD":
            self.assertNotIn(gained_ref, json.dumps(game.packet("pilot:" + seat, full=True)))

        ability, = (ability for ability in game.engine._activated_abilities(
                    game.state.cards[erebos.object_id]) if ability.life_payment > 0)
        command = {"action_id": f"activate:{erebos.ref}:{ability.ability_id}", "pay": "auto"}
        self.assertNotIn(command["action_id"], self.actions(game, "A"))
        self.submit(game, "A", command, valid=False)

        self.cast(game, "B", destroy, [source.ref])
        self.assertIsNone(self.resolve(game))
        self.assertIn(command["action_id"], self.actions(game, "A"))
        self.submit(game, "A", command)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(before - 2, game.state.players["A"].life)
        self.replay(game, load=True)

    def test_phyrexian_payment_loses_only_the_life_alternative(self):
        for black_available in (False, True):
            with self.subTest(black_available=black_available):
                game = self.session(119_800_102 + black_available)
                game.state.config.semantic_policy = "trusted_only"
                source = self.add(game.engine, ORIGINAL)
                spell = self.add(game.engine, "Vault Skirge", zone="hand")
                self.assert_closed(game, source)
                self.assert_closed(game, spell)
                mana = {"C": 1, **({"B": 1} if black_available else {})}
                scenario.prepare_checkpoint(self, game, mana=mana)
                command = {"action_id": "cast:" + spell.ref, "pay": "auto"}
                self.assertEqual(black_available, command["action_id"] in self.actions(game, "A"))
                before = game.state.players["A"].life
                self.submit(game, "A", command, valid=black_available)
                if black_available:
                    self.assertIsNone(self.resolve(game))
                self.assertEqual("battlefield" if black_available else "hand", game.state.cards[spell.object_id].zone)
                self.assertEqual(before, game.state.players["A"].life)
                self.replay(game, load=True)

    def test_opponent_gain_lock_is_directional_and_replays_without_partial_history(self):
        for offset, initial in enumerate((16, 32)):
            with self.subTest(initial=initial):
                game = self.session(119_700_701 + offset)
                game.state.config.semantic_policy = "trusted_only"
                source = self.add(game.engine, "Erebos, God of the Dead")
                conduit = self.add(game.engine, "Soul Conduit")
                hidden = self.add(game.engine, "Revitalize", seat="C", zone="hand")
                for card in (source, conduit, hidden):
                    self.assert_closed(game, card)
                # An illegal exchange must not offer B either replacement order.
                for index in range(2):
                    doubler = self.add(game.engine, "Boon Reflection", seat="B", ref=f"lock-doubler-{index}")
                    self.assert_closed(game, doubler)
                game.state.players["A"].life = initial
                game.state.players["B"].life = 24
                scenario.prepare_checkpoint(self, game, mana={"C": 6})
                start = len(game.state.turn_history.events)
                offered = next(key for key in self.actions(game, "A") if key.startswith(f"activate:{conduit.ref}:"))
                self.submit(game, "A", {"action_id": offered, "targets": ["B", "A"], "pay": "auto"})
                self.assertIsNone(self.resolve(game))
                expected = (24, 16, 40, 40) if initial == 16 else (32, 24, 40, 40)
                history = [("player_lost_life", "B", 8), ("player_gained_life", "A", 8)] if initial == 16 else []
                for session in (game, self.replay(game, load=True)):
                    self.assertEqual(expected, tuple(session.state.players[p].life for p in "ABCD"))
                    self.assertTrue(session.state.cards[conduit.object_id].tapped)
                    actual = [(row.kind, row.target, row.amount) for row in session.state.turn_history.events[start:]
                              if row.kind in {"player_gained_life", "player_lost_life"}]
                    self.assertCountEqual(history, actual)
                    for viewer in "ABD":
                        self.assertNotIn(hidden.ref, json.dumps(session.packet("pilot:" + viewer, full=True)))

    def test_payment_prepared_before_loss_lock_cannot_commit(self):
        from quorune.life_state import commit_life_payment

        game = self.session(119_800_703)
        game.state.config.semantic_policy = "trusted_only"
        source = self.add(game.engine, ORIGINAL, zone="hand")
        scenario.prepare_checkpoint(self, game, source, mana={"C": 8})
        payment = prepare_life_payment(game.engine, "A", 2)
        self.cast(game, "A", source)
        self.assertIsNone(self.resolve(game))
        before = authoritative_state_hash(game.state)
        with self.assertRaisesRegex(LifeStateError, "no longer permitted"):
            commit_life_payment(game.engine, payment)
        with self.assertRaisesRegex(LifeStateError, "cannot pay a positive"):
            prepare_life_payment(game.engine, "A", 1)
        self.assertEqual(0, prepare_life_payment(game.engine, "A", 0).amount)
        self.assertEqual(2, prepare_life_payment(game.engine, "B", 2).amount)
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.replay(game, load=True)

    def test_repeated_gain_cost_cannot_pay_only_unlocked_recipients(self):
        from quorune.errors import GameRuleError
        from quorune.semantic_choices.life_intent_commit import apply_life_gain_cost_batch_intent
        from quorune.semantic_runtime.life_gain_cost_intent import LifeGainCostBatchIntent

        game = self.session(119_700_704)
        game.state.config.semantic_policy = "trusted_only"
        source = self.add(game.engine, "Erebos, God of the Dead")
        self.assert_closed(game, source)
        self.prepare(game)
        before = authoritative_state_hash(game.state)
        intent = LifeGainCostBatchIntent("B", ("A", "A", "D"), 2, "cost")
        with self.assertRaisesRegex(GameRuleError, "prohibited recipient"):
            apply_life_gain_cost_batch_intent(game.engine, intent)
        self.assertEqual(before, authoritative_state_hash(game.state))
        paid = apply_life_gain_cost_batch_intent(game.engine, replace(intent, players=("A", "A")))
        self.assertEqual(4, paid)
        self.assertEqual((44, 40, 40, 40), tuple(game.state.players[p].life for p in "ABCD"))

    def test_exchange_rejects_stale_permission_snapshot_before_commit(self):
        from quorune.effect_runtime import life_effects
        from quorune.errors import GameRuleError
        from quorune.life_gain_permission import LifeGainPermissionSnapshot

        game = self.session(119_700_705)
        game.state.players["B"].life = 12
        self.prepare(game)
        before = authoritative_state_hash(game.state)
        # Model a lock becoming visible only to the ordinary batch preparer.
        # A per-event suppression would otherwise still debit A.
        locked = LifeGainPermissionSnapshot(("B",))
        original_prepare = life_effects.prepare_life_effect_changes

        def stale_prepare(host, changes, **kwargs):
            with patch.object(life_effects, "collect_life_gain_permissions", return_value=locked):
                return original_prepare(host, changes, **kwargs)

        with patch.object(life_effects, "prepare_life_effect_changes", side_effect=stale_prepare):
            with self.assertRaisesRegex(GameRuleError, "changed during preparation"):
                life_effects._resolve_pair(game.engine, ("A", "B"), effect={}, actor="A", reason="exchange")
        self.assertEqual(before, authoritative_state_hash(game.state))

    def test_exchange_rejects_missing_or_repriced_instructions(self):
        from quorune.effect_runtime import life_effects
        from quorune.errors import GameRuleError

        game = self.session(119_700_706)
        game.state.players["B"].life = 12
        self.prepare(game)
        before = authoritative_state_hash(game.state)
        original = life_effects.prepare_life_effect_changes

        def drop_second(host, changes, **kwargs):
            return original(host, changes[:1], **kwargs)

        def reprice(host, changes, **kwargs):
            first, second = changes
            return original(host, (first, replace(second, amount=1)), **kwargs)

        for altered in (drop_second, reprice):
            with self.subTest(alteration=altered.__name__):
                with patch.object(life_effects, "prepare_life_effect_changes", side_effect=altered):
                    with self.assertRaisesRegex(GameRuleError, "changed during preparation"):
                        life_effects._resolve_pair(
                            game.engine, ("A", "B"), effect={}, actor="A", reason="exchange",
                        )
                self.assertEqual(before, authoritative_state_hash(game.state))

    def test_native_exchange_keeps_both_totals_when_either_half_is_blocked(self):
        for initial in (17, 31):
            with self.subTest(initial=initial):
                game = self.session(119_800_110 + initial)
                game.state.config.semantic_policy = "trusted_only"
                source = self.add(game.engine, ORIGINAL)
                conduit = self.add(game.engine, "Soul Conduit")
                self.assert_closed(game, source)
                self.assert_closed(game, conduit)
                game.state.players["A"].life = initial
                game.state.players["B"].life = 24
                scenario.prepare_checkpoint(self, game, mana={"C": 6})
                offered = next(key for key in self.actions(game, "A") if key.startswith(f"activate:{conduit.ref}:"))
                self.submit(game, "A", {"action_id": offered, "targets": ["A", "B"], "pay": "auto"})
                self.assertIsNone(self.resolve(game))
                self.assertEqual((initial, 24), (game.state.players["A"].life, game.state.players["B"].life))
                self.assertTrue(game.state.cards[conduit.object_id].tapped)
                self.replay(game, load=True)

    def test_lifelink_and_actual_commander_damage_survive_the_locked_recipient(self):
        game = self.session(119_800_113)
        game.state.config.semantic_policy = "trusted_only"
        source = self.add(game.engine, ORIGINAL)
        collar = self.add(game.engine, "Basilisk Collar", seat="B")
        self.assert_closed(game, source)
        self.assert_closed(game, collar)
        commander_id = game.state.players["B"].zones["command"][0]
        commander = game.engine.move_card(commander_id, "battlefield", controller="B", log=False)
        commander.acquired_control_turn_count = -1
        scenario.prepare_checkpoint(self, game, actor="B", active="B", mana={"C": 2})
        offered = next(key for key in self.actions(game, "B") if key.startswith(f"activate:{collar.ref}:"))
        self.submit(game, "B", {"action_id": offered, "targets": [commander.ref], "pay": "auto"})
        self.assertIsNone(self.resolve(game))
        before = {seat: game.state.players[seat].life for seat in "AB"}
        self.until(game, lambda current: current.state.pending_decision.kind == "combat.attackers")
        self.submit(game, "B", {"action_id": "attack", "attackers": {commander.ref: "A"}})
        self.until(game, lambda current: current.state.phase == "postcombat_main")
        self.assertEqual(before["A"], game.state.players["A"].life)
        self.assertEqual(before["B"] + 2, game.state.players["B"].life)
        self.assertEqual(2, sum(game.state.players["A"].commander_damage_received.values()))
        self.replay(game, load=True)

    def test_control_change_retargets_the_live_permission(self):
        game = self.session(119_800_114)
        game.state.config.semantic_policy = "trusted_only"
        source = self.add(game.engine, ORIGINAL)
        control = self.add(game.engine, "Control Magic", seat="B", zone="hand")
        scenario.prepare_checkpoint(self, game, source, control, actor="B", active="B", mana={"C": 2, "U": 2})
        before = collect_life_gain_permissions(game.engine)
        self.assertFalse(before.allows_loss("A"))
        self.assertTrue(before.allows_loss("B"))
        self.cast(game, "B", control, [source.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual("B", game.state.cards[source.object_id].controller)
        game = self.replay(game, load=True)
        after = collect_life_gain_permissions(game.engine)
        self.assertTrue(after.allows_loss("A"))
        self.assertFalse(after.allows_loss("B"))
        self.assertGreater(available_life_for_payment(game.engine, "A"), 0)
        self.assertEqual(0, available_life_for_payment(game.engine, "B"))

    def test_global_life_setting_moves_other_totals_and_preserves_the_current_controller(self):
        game = self.session(119_800_115)
        game.state.config.semantic_policy = "trusted_only"
        source = self.add(game.engine, ORIGINAL)
        spell = self.add(game.engine, "Repay in Kind", zone="hand")
        self.assert_closed(game, source)
        self.assert_closed(game, spell)
        game.state.players["B"].life = 14
        scenario.prepare_checkpoint(self, game, mana={"C": 5, "B": 2})
        self.cast(game, "A", spell)
        self.assertIsNone(self.resolve(game))
        self.assertEqual((40, 14, 14, 14), tuple(game.state.players[seat].life for seat in "ABCD"))
        self.replay(game, load=True)

    def test_ordinary_land_play_omits_the_forbidden_life_alternative(self):
        game = self.session(119_800_116)
        game.state.config.semantic_policy = "trusted_only"
        source = self.add(game.engine, ORIGINAL)
        land = self.add(game.engine, "Hallowed Fountain", zone="hand")
        scenario.prepare_checkpoint(self, game, source, land)
        action = self.actions(game, "A")["play-land:" + land.ref]
        self.assertNotIn("pay_life", action.get("choice_schema", {}))
        command = {"action_id": action["id"], "pay_life": True}
        self.submit(game, "A", command, valid=False)
        self.submit(game, "A", {"action_id": action["id"]})
        arrived = game.state.cards[land.object_id]
        self.assertEqual(("battlefield", True, 40), (arrived.zone, arrived.tapped, game.state.players["A"].life))
        self.replay(game, load=True)

    def test_current_authority_and_exact_scope_are_required(self):
        from quorune.life_gain_permission import LIFE_TOTAL_PROHIBITION_CAPABILITY
        from quorune.rules.capabilities import CapabilityRegistry
        from quorune.rules.evidence import validate_capability_evidence_index
        from quorune.rules.evidence_storage import read_evidence_document
        from scripts.update_capability_evidence import build_index, discover_tests

        source = self.db.lookup(ORIGINAL)
        raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        next(row for row in raw["capabilities"] if row["id"] == LIFE_TOTAL_PROHIBITION_CAPABILITY).update(
            status="blocked", blockers=["The scoped life total prohibition has been withdrawn"])
        registry = CapabilityRegistry(raw)
        index = build_index(registry_value=raw,
            declaration_source=read_evidence_document(ROOT / "platform/capability-evidence-declarations.json"),
            discovered_test_ids=set(discover_tests(ROOT).values()))
        registry.mark_evidence_verified(validate_capability_evidence_index(index, registry=registry))
        self.assertNotEqual("exact", compile_oracle_card(
            source, capability_registry=registry, capability_profile="commander_review").status)
        self.assertNotEqual("exact", compile_oracle_card(
            replace(source, oracle_text="Your opponents' life totals can't change."),
            capability_registry=self.registry, capability_profile="commander_review").status)

    def test_removing_the_damage_permission_is_detected_by_the_native_witness(self):
        witness = self.test_actual_cast_keeps_damage_and_draw_but_blocks_life_until_source_departure
        with patch("quorune.damage.collect_life_gain_permissions", return_value=ALLOW_ALL_LIFE_GAIN):
            with self.assertRaisesRegex(AssertionError, "40 != 37"):
                witness()
