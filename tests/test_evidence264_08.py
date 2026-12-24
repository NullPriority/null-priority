"""Boundary checks on existing life, tap and combat transactions."""
import unittest
from unittest.mock import patch

import test_combat_phase_rules as combat
import test_source_name_sticker as stickers
from inherited_composition_fixture import InheritedNativeFixture
from test_life_change import replacement
from quorune import tap_state
from quorune.abilities import ActivatedAbility
from quorune.effect_runtime.life_total_setting import apply_set_life_total
from quorune.life_change import LifeChangeRequest, commit_life_change_batch, prepare_life_change_batch
from quorune.life_total_setting_model import LifeTotalValueSpec
from quorune.model import CombatState
from quorune.record import authoritative_state_hash, checkpoint_envelope, replay_record
from quorune.replacement import AddAmount
from quorune.state_based_actions import player_loss_seats


class BoundaryTests(unittest.TestCase):
    fixture = combat.CombatPhaseRuleTests
    make_session = fixture.make_session
    token = staticmethod(fixture.token)

    @classmethod
    def setUpClass(cls):
        cls.db, cls.mishra, cls.zimone = combat.load_assets()
        cls.addClassCleanup(cls.db.close)

    def test_signed_setting_batch_and_recovery_before_stabilization(self):
        engine = self.make_session(264081, players=4).engine
        players = engine.state.players
        for seat, life in zip("ABCD", (12, 28, 20, 0), strict=True):
            players[seat].life = life
        self.assertEqual(("D",), player_loss_seats(engine.state, engine.active_seats))
        effect = {
            "op": "set_life_total", "schema_version": 1, "scope": "all_active_players",
            "value": LifeTotalValueSpec("fixed", 20).to_dict(),
        }
        apply_set_life_total(engine, effect, actor="A", operation="set_life_total", reason="Equalize")
        event = engine.state.events[-1]
        self.assertEqual("effect.life", event.code)
        self.assertEqual({"A": 8, "B": -8, "C": 0, "D": 20}, event.details["deltas"])
        self.assertEqual([20] * 4, [players[s].life for s in "ABCD"])
        engine._stabilize()
        self.assertEqual(set("ABCD"), set(engine.active_seats))

        batch = prepare_life_change_batch(engine, (
            LifeChangeRequest("loss-zero", "B", -20),
            LifeChangeRequest("loss-negative", "C", -21),
            LifeChangeRequest("loss-survive", "D", -19),
        ))
        commit_life_change_batch(engine, batch)
        self.assertEqual(set("ABCD"), set(engine.active_seats))
        self.assertEqual({"B", "C"}, set(player_loss_seats(engine.state, engine.active_seats)))
        engine._stabilize()
        self.assertEqual({"A", "D"}, set(engine.active_seats))
        self.assertEqual(1, engine.state.players["D"].life)

    def test_bonus_applies_once_per_positive_source_and_never_to_zero(self):
        engine = self.make_session(264082, players=4).engine
        before = engine.state.players["B"].life
        batch = prepare_life_change_batch(engine, (
            LifeChangeRequest("first", "B", 1, source="one"),
            LifeChangeRequest("absent", "B", 0, source="two"),
            LifeChangeRequest("last", "B", 3, source="three"),
        ), effects=(replacement("bonus", AddAmount("amount", 1)),))
        self.assertIsNone(batch.pending)
        self.assertEqual(["first", "last"], [e.event_id for e in batch.requested_events])
        self.assertEqual([("one", 2), ("three", 4)], [(r.source, r.amount) for r in batch.records])
        self.assertEqual(before, engine.state.players["B"].life)
        commit_life_change_batch(engine, batch)
        self.assertEqual(before + 6, engine.state.players["B"].life)

    def test_replaced_untaps_publish_only_replacement_logs(self):
        engine = self.make_session(264083).engine
        card = self.token(engine, "A", "Delayed")
        card.tapped = True
        card.counters["stun"] = 2
        with patch.object(tap_state, "dispatch_tap_state_occurrence",
                          wraps=tap_state.dispatch_tap_state_occurrence) as publish:
            for remaining, tapped in ((1, True), (0, True), (0, False)):
                start = len(engine.state.events)
                tap_state.set_permanent_tapped(engine, card.ref, actor="A", tapped=False, reason="Ready")
                self.assertEqual((remaining, tapped), (card.counters.get("stun", 0), card.tapped))
                codes = [e.code for e in engine.state.events[start:] if e.code.startswith("permanent.untap")]
                self.assertEqual(["permanent.untap.replaced" if tapped else "permanent.untap"], codes)
                self.assertEqual(0 if tapped else 1, publish.call_count)

    def test_untap_symbol_allows_replaced_cost_only_on_tapped_source(self):
        engine = self.make_session(264084).engine
        card = self.token(engine, "A", "Hasty", haste=True)
        ability = ActivatedAbility(
            ability_id="symbol", line_index=0, oracle_line="{Q}: Draw a card.",
            cost_text="{Q}", effect_text="Draw a card.", zones=("battlefield",),
            mana={}, untap_source=True,
        )
        card.counters["stun"] = 2
        self.assertEqual(("unavailable", "untap_cost_unavailable"),
                         engine._ability_availability("A", card, ability))
        card.tapped = True
        self.assertEqual(("payable", None), engine._ability_availability("A", card, ability))

    def test_noncreature_roles_reject_atomically_before_legal_attack(self):
        game = self.make_session(264085, players=4)
        engine = game.engine
        attacker = self.token(engine, "A", "Attacker", haste=True)
        own, opposing = [
            engine.create_token(seat, name="Relic", characteristics={"type_line": "Token Artifact"})[0]
            for seat in "AB"
        ]
        self.fixture.enter_step(game, "declare_attackers")
        for assignment in ({own: "B"}, {attacker.ref: opposing}):
            before = authoritative_state_hash(game.state)
            self.assertFalse(game.act("pilot:A", {"action_id": "attack", "attackers": assignment}).ok)
            self.assertEqual(before, authoritative_state_hash(game.state))
        result = game.act("pilot:A", {"action_id": "attack", "attackers": {attacker.ref: "B"}})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual({attacker.object_id: "B"}, game.state.combat.attackers)

    def test_artifact_cannot_block_but_creature_can_and_replays(self):
        import tempfile
        from pathlib import Path

        game = self.make_session(264086, players=4)
        engine = game.engine
        attacker = self.token(engine, "A", "Attacker")
        blocker = self.token(engine, "B", "Blocker")
        relic = engine.create_token("B", name="Relic", characteristics={"type_line": "Token Artifact"})[0]
        attacker.attacking = "B"
        engine.state.combat = CombatState(
            attackers_declared=True, attackers={attacker.object_id: "B"}, defending_players=["B"],
        )
        engine._begin_blocker_decisions()
        legal = game.packet("pilot:B", full=True)["decision"]["ctx"]["legal_blocks"]
        self.assertNotIn(relic, legal)
        self.assertEqual([attacker.ref], legal[blocker.ref])
        self.assertIsNone(game.packet("pilot:C", full=True)["decision"])
        game.initial_checkpoint = checkpoint_envelope(game.state)
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:B", {"a": "block", "blk": {relic: attacker.ref}}).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        result = game.act("pilot:B", {"a": "block", "blk": {blocker.ref: attacker.ref}})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual(attacker.object_id, game.state.cards[blocker.object_id].blocking)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "blocks"
            game.save(path)
            report = replay_record(path, self.db, verify=True)
            self.assertTrue(report["ok"], report)
            self.assertEqual(1, report["commands"])


class StickerTests(InheritedNativeFixture, unittest.TestCase):
    setUpClass = classmethod(stickers.SourceNameStickerTests.setUpClass.__func__)
    make_deck = staticmethod(stickers.SourceNameStickerTests.make_deck)
    game_with_slot = stickers.SourceNameStickerTests.game_with_slot

    def test_second_word_inside_multiword_sticker_rechecks_current_length(self):
        from quorune.rules.name_stickers import NameSticker, StickerInstruction, resolve_sticker
        from quorune.errors import GameRuleError

        game = self.game_with_slot(stickers.HOT_DOG_SLOT, 74234351)
        card = self.add(game.engine, "Isamaru, Hound of Konda", ref="ordinal")
        hot = NameSticker.parse(stickers.HOT_DOG_SLOT)
        ancestral = NameSticker(hot.sheet, 0)

        def place(marker, index):
            return resolve_sticker(game.engine, StickerInstruction(
                "A", card.object_id, card.logical_object_id, marker, position=index, announcer="A",
            ))

        self.assertEqual("Isamaru, Hound Hot Dog of Konda", place(hot, 2))
        before = authoritative_state_hash(game.state)
        with self.assertRaises(GameRuleError):
            place(ancestral, 7)
        self.assertEqual(before, authoritative_state_hash(game.state))
        expected = "Isamaru, Hound Hot Ancestral Dog of Konda"
        self.assertEqual(expected, place(ancestral, 3))
        event = game.state.events[-1]
        self.assertEqual(("A", expected), (event.actor, event.details["name"]))
        self.checkpoint(game)
        game = self.replay(game, load=True)
        current = game.state.cards[card.object_id]
        self.assertEqual(expected, game.engine._effective_card_data(current)["name"])
