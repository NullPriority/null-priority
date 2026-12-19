"""CR 613.10 companion write-time timestamps, ordering, cleanup expiry, and replay tests (Rules B1-w8)."""
from __future__ import annotations

from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.ability_fragments import ProtectionQualityKind, ProtectionSpec, StaticComponentSpec, ability_fragment_to_dict
from quorune.all_player_turn_rule_model import AllPlayerTurnRule, ResolvedAllPlayerTurnRule
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.effect_runtime.state_and_permissions import _apply_scoped_turn_color_spell_protection
from quorune.qualified_hexproof import TURN_COLOR_SPELL_PROTECTION_OPERATION, TURN_PLAYER_COLOR_HEXPROOF
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.semantic_runtime.player_target_protection import (
    PLAYER_TARGET_PROTECTION_HANDLER_ID,
    PROTECTION_FROM_EVERYTHING_UNTIL_NEXT_TURN_KEY,
    PROTECTION_FROM_EVERYTHING_UNTIL_NEXT_TURN_TIMESTAMP,
    TURN_PLAYER_COLOR_HEXPROOF_TIMESTAMPS,
    PlayerContinuousEffectKind,
    evaluate_player_continuous_effects,
)
from quorune.semantics import SemanticProgram
from quorune.turn_match_outcome_model import ResolvedTurnMatchOutcomeProtection
from scripts.build_test_database import build_fixture_database


def _static_player_hexproof_program(key: str, keyword: str = "shroud") -> SemanticProgram:
    return SemanticProgram(
        key=key,
        label=f"Static player {keyword} ({key})",
        oracle_id=f"oid:{key}",
        ability_id=f"ab:{key}",
        active_zone="battlefield",
        event="characteristics.evaluate",
        trust_level="trusted",
        provenance={
            "authored_by": "test_rules_b1w8_613_10_done",
            "review_status": "approved",
            "source_oracle_hash": "0" * 64,
            "source_rulings_hash": "0" * 64,
        },
        tests=["tests.test_rules_b1w8_613_10_done"],
        handlers=[
            {
                "handler_id": PLAYER_TARGET_PROTECTION_HANDLER_ID,
                "schema_version": 1,
                "event": "characteristics.evaluate",
                "keyword": keyword,
            },
        ],
    )


def _unit_host(cards, players, *, semantics=None, fragments_by_id=None, continuous_effects=(), active_player="A"):
    by_id = {card.object_id: card for card in cards}
    fragments = fragments_by_id or {}
    return SimpleNamespace(
        state=SimpleNamespace(
            cards=by_id,
            players=players,
            continuous_effects=list(continuous_effects),
            active_player=active_player,
        ),
        semantics=semantics or {},
        _effective_ability_fragments=lambda card: fragments.get(card.object_id, ()),
        semantic_program_is_current_trusted=lambda _program: True,
    )


class Cr613_10CompanionTimestampUnitTests(unittest.TestCase):
    def test_companion_timestamps_order_stat_effects_among_static_and_journal_effects(self):
        static_early = SimpleNamespace(object_id="C1", controller="A", phased_out=False, zone_timestamp=5, annotations=())
        static_late = SimpleNamespace(object_id="C2", controller="A", phased_out=False, zone_timestamp=35, annotations=())
        prog_early = _static_player_hexproof_program("sem:early", "shroud")
        prog_late = _static_player_hexproof_program("sem:late", "hexproof")
        journal_mid = ResolvedAllPlayerTurnRule("PR1", "S1", 20, AllPlayerTurnRule.NO_LIFE_LOSS, player=None)
        journal_after = ResolvedTurnMatchOutcomeProtection("OP1", "S2", 40, "A")

        player_a = SimpleNamespace(
            zones={"battlefield": [static_late.object_id, static_early.object_id]},
            stats={
                TURN_PLAYER_COLOR_HEXPROOF: ["U", "R"],
                TURN_PLAYER_COLOR_HEXPROOF_TIMESTAMPS: {"U": 12, "R": 28},
                PROTECTION_FROM_EVERYTHING_UNTIL_NEXT_TURN_KEY: True,
                PROTECTION_FROM_EVERYTHING_UNTIL_NEXT_TURN_TIMESTAMP: 25,
            },
        )
        host = _unit_host(
            [static_early, static_late],
            {"A": player_a},
            semantics={"sem:early": prog_early, "sem:late": prog_late},
            fragments_by_id={
                static_early.object_id: (StaticComponentSpec("sem:early"),),
                static_late.object_id: (StaticComponentSpec("sem:late"),),
            },
            continuous_effects=[journal_after, journal_mid],
        )

        snapshot = evaluate_player_continuous_effects(host, "A")
        self.assertEqual(
            [
                (5, PlayerContinuousEffectKind.TARGET_KEYWORD, "shroud"),
                (12, PlayerContinuousEffectKind.TARGET_KEYWORD, "hexproof from blue"),
                (20, PlayerContinuousEffectKind.TURN_RULE, AllPlayerTurnRule.NO_LIFE_LOSS),
                (
                    25,
                    PlayerContinuousEffectKind.PROTECTION_FRAGMENT,
                    ability_fragment_to_dict(ProtectionSpec(ProtectionQualityKind.EVERYTHING)),
                ),
                (28, PlayerContinuousEffectKind.TARGET_KEYWORD, "hexproof from red"),
                (35, PlayerContinuousEffectKind.TARGET_KEYWORD, "hexproof"),
                (40, PlayerContinuousEffectKind.MATCH_OUTCOME_PROTECTION, journal_after.to_dict()),
            ],
            [(entry.timestamp, entry.kind, entry.payload) for entry in snapshot.entries],
        )
        self.assertEqual(
            frozenset({"shroud", "hexproof from blue", "hexproof from red", "hexproof"}),
            snapshot.target_keywords,
        )
        self.assertTrue(snapshot.has_match_outcome_protection)

    def test_missing_or_malformed_companion_timestamps_default_to_zero(self):
        for bad_ts in (None, -1, True, "12", []):
            player_a = SimpleNamespace(
                zones={"battlefield": []},
                stats={
                    TURN_PLAYER_COLOR_HEXPROOF: ["U", "B"],
                    TURN_PLAYER_COLOR_HEXPROOF_TIMESTAMPS: {"U": bad_ts} if not isinstance(bad_ts, list) else bad_ts,
                    PROTECTION_FROM_EVERYTHING_UNTIL_NEXT_TURN_KEY: True,
                    PROTECTION_FROM_EVERYTHING_UNTIL_NEXT_TURN_TIMESTAMP: bad_ts,
                },
            )
            snapshot = evaluate_player_continuous_effects(_unit_host([], {"A": player_a}), "A")
            self.assertEqual([0, 0, 0], [entry.timestamp for entry in snapshot.entries])


class Cr613_10CompanionTimestampLiveTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        fixtures = ROOT / "tests/fixtures"
        database = Path(cls.temporary.name) / "b1w8-613-10.sqlite3"
        build_fixture_database(
            [
                fixtures / "bound-effect-program-cards.json",
                fixtures / "veil-color-spell-protection-cards.json",
                fixtures / "next-personal-turn-protection-cards.json",
            ],
            database,
        )
        cls.db = CardDatabase(database)
        cls.registry = load_default_capability_registry()
        commander = "Generic Bound Commander"
        cls.deck = DeckDefinition(
            "CR 613.10 B1-w8 live fixture",
            [DeckEntry(commander, 1, "commander"), DeckEntry("Generic Bound Plains", 30)],
            [commander],
        )

    @classmethod
    def tearDownClass(cls):
        cls.db.close()
        cls.temporary.cleanup()

    def _ready_veil(self, game, *cards):
        game.state.config.semantic_policy = "trusted_only"
        for card in cards:
            self.assert_closed(game, card)
        game.state.players["B"].mana_pool.update({"B": 1, "C": 3, "R": 1, "U": 6, "W": 1})
        self.prepare(game, mana={"C": 5, "U": 2, "G": 3, "R": 2, "W": 3})
        self.checkpoint(game)

    def test_veil_companion_timestamps_order_against_static_and_journal_replay_and_expire(self):
        game = self.session(61310801)
        veil = self.add(game.engine, "Veil of Summer", zone="hand", ref="B1W8-VEIL")
        bolt = self.add(game.engine, "Lightning Bolt", zone="hand", ref="B1W8-BOLT")
        counter = self.add(game.engine, "Counterspell", seat="B", zone="hand", ref="B1W8-COUNTER")
        static_card = self.add(game.engine, "Grizzly Bears", ref="B1W8-STATIC")
        static_prog = _static_player_hexproof_program("sem:b1w8:static-shroud", "shroud")
        game.engine.semantics.put(static_prog)
        original_effective = game.engine._effective_ability_fragments
        original_trusted = game.engine.semantic_program_is_current_trusted
        game.engine._effective_ability_fragments = (
            lambda card, *args, **kwargs: (StaticComponentSpec(static_prog.key),)
            if card.object_id == static_card.object_id
            else original_effective(card, *args, **kwargs)
        )
        game.engine.semantic_program_is_current_trusted = (
            lambda program: True if program.key == static_prog.key else original_trusted(program)
        )
        for object_id in tuple(game.state.players["A"].zones["hand"]):
            if object_id not in {veil.object_id, bolt.object_id}:
                game.engine.move_card(object_id, "library")
        self._ready_veil(game, veil, bolt, counter)
        static_ts = static_card.zone_timestamp
        turn = game.state.turn_sequence

        self.cast(game, "A", bolt, ["D"])
        bolt_ref = next(item for item in game.state.stack if item.card_object_id == bolt.object_id).ref
        self.cast(game, "B", counter, [bolt_ref])
        self.cast(game, "A", veil)
        self.resolve_top(game)

        stats = game.state.players["A"].stats
        self.assertEqual(["U", "B"], stats[TURN_PLAYER_COLOR_HEXPROOF])
        ts_map = stats[TURN_PLAYER_COLOR_HEXPROOF_TIMESTAMPS]
        self.assertEqual({"U", "B"}, set(ts_map))
        self.assertTrue(all(type(v) is int and v > static_ts for v in ts_map.values()))
        self.assertEqual(ts_map["U"], ts_map["B"])

        later_ts = game.engine._next_zone_timestamp()
        later_rule = ResolvedAllPlayerTurnRule("PR-LATE", "SRC-LATE", later_ts, AllPlayerTurnRule.HEXPROOF, player="A")
        game.state.continuous_effects.append(later_rule)
        self.checkpoint(game)

        before_hash = authoritative_state_hash(game.state)
        before_snap = evaluate_player_continuous_effects(game.engine, "A")
        relevant = [
            (entry.timestamp, entry.kind, entry.payload)
            for entry in before_snap.entries
            if entry.source_id in {static_card.object_id, "player:A", "SRC-LATE"}
        ]
        self.assertEqual(
            [
                (static_ts, PlayerContinuousEffectKind.TARGET_KEYWORD, "shroud"),
                (ts_map["B"], PlayerContinuousEffectKind.TARGET_KEYWORD, "hexproof from black"),
                (ts_map["U"], PlayerContinuousEffectKind.TARGET_KEYWORD, "hexproof from blue"),
                (later_ts, PlayerContinuousEffectKind.TURN_RULE, AllPlayerTurnRule.HEXPROOF),
            ],
            relevant,
        )

        # Replay preserves companion timestamps, state hash, and snapshot identically.
        replayed = self.replay(game, load=True)
        replayed.engine.semantics.put(static_prog)
        replayed_orig_eff = replayed.engine._effective_ability_fragments
        replayed_orig_trusted = replayed.engine.semantic_program_is_current_trusted
        replayed.engine._effective_ability_fragments = (
            lambda card, *args, **kwargs: (StaticComponentSpec(static_prog.key),)
            if card.object_id == static_card.object_id
            else replayed_orig_eff(card, *args, **kwargs)
        )
        replayed.engine.semantic_program_is_current_trusted = (
            lambda program: True if program.key == static_prog.key else replayed_orig_trusted(program)
        )
        self.assertEqual(before_hash, authoritative_state_hash(replayed.state))
        self.assertEqual(ts_map, replayed.state.players["A"].stats[TURN_PLAYER_COLOR_HEXPROOF_TIMESTAMPS])
        self.assertEqual(before_snap, evaluate_player_continuous_effects(replayed.engine, "A"))

        # Resolve remaining stack and advance past cleanup; both keys must expire.
        self.assertIsNone(self.resolve(game))
        self.until(game, lambda session: session.state.turn_sequence > turn)
        self.assertNotIn(TURN_PLAYER_COLOR_HEXPROOF, game.state.players["A"].stats)
        self.assertNotIn(TURN_PLAYER_COLOR_HEXPROOF_TIMESTAMPS, game.state.players["A"].stats)
        after_snap = evaluate_player_continuous_effects(game.engine, "A")
        self.assertFalse(any(entry.effect_id.startswith(f"stat:A:{TURN_PLAYER_COLOR_HEXPROOF}:") for entry in after_snap.entries))

    def test_second_color_hexproof_write_preserves_existing_color_timestamp(self):
        game = self.session(61310802)
        veil = self.add(game.engine, "Veil of Summer", zone="hand", ref="B1W8-VEIL-1")
        bolt = self.add(game.engine, "Lightning Bolt", zone="hand", ref="B1W8-BOLT-1")
        counter = self.add(game.engine, "Counterspell", seat="B", zone="hand", ref="B1W8-COUNTER-1")
        self._ready_veil(game, veil, bolt, counter)

        self.cast(game, "A", bolt, ["D"])
        bolt_ref = next(item for item in game.state.stack if item.card_object_id == bolt.object_id).ref
        self.cast(game, "B", counter, [bolt_ref])
        self.cast(game, "A", veil)
        self.resolve_top(game)

        first_map = dict(game.state.players["A"].stats[TURN_PLAYER_COLOR_HEXPROOF_TIMESTAMPS])
        self.assertEqual(["U", "B"], game.state.players["A"].stats[TURN_PLAYER_COLOR_HEXPROOF])
        self.assertEqual({"U", "B"}, set(first_map))

        # Simulate a second resolving spell granting distinct canonical colors ("W", "G").
        bolt_item = next(item for item in game.state.stack if item.card_object_id == bolt.object_id)
        bolt_item.context["currently_resolving"] = True
        try:
            _apply_scoped_turn_color_spell_protection(
                game.engine,
                {
                    "op": TURN_COLOR_SPELL_PROTECTION_OPERATION,
                    "schema_version": 2,
                    "player": "A",
                    "colors": ["W", "G"],
                    "_runtime_source": {
                        "stack_ref": bolt_item.ref,
                        "object_id": bolt.object_id,
                        "logical_object_id": bolt.logical_object_id,
                        "card_ref": bolt.ref,
                    },
                },
                actor="A",
                reason="test_second_grant",
            )
        finally:
            bolt_item.context.pop("currently_resolving", None)

        updated_stats = game.state.players["A"].stats
        self.assertEqual(["W", "U", "B", "G"], updated_stats[TURN_PLAYER_COLOR_HEXPROOF])
        updated_map = updated_stats[TURN_PLAYER_COLOR_HEXPROOF_TIMESTAMPS]
        self.assertEqual(first_map["U"], updated_map["U"])
        self.assertEqual(first_map["B"], updated_map["B"])
        self.assertGreater(updated_map["W"], first_map["U"])
        self.assertEqual(updated_map["W"], updated_map["G"])

    def test_protection_from_everything_companion_timestamp_orders_replays_and_expires_next_turn(self):
        game = self.session(61310803)
        tp = self.add(game.engine, "Teferi's Protection", zone="hand", ref="B1W8-TP")
        static_card = self.add(game.engine, "Grizzly Bears", ref="B1W8-TP-STATIC")
        game.state.config.semantic_policy = "trusted_only"
        self.assert_closed(game, tp)
        for seat in ("A", "B", "C", "D"):
            while len(game.state.players[seat].zones["hand"]) > 5:
                card_id = game.state.players[seat].zones["hand"][0]
                if card_id == tp.object_id:
                    card_id = game.state.players[seat].zones["hand"][1]
                game.engine.move_card(card_id, "library")
        self.prepare(game, mana={"C": 2, "W": 1})
        self.checkpoint(game)

        static_ts = static_card.zone_timestamp
        turn = game.state.turn_sequence

        self.cast(game, "A", tp)
        self.assertIsNone(self.resolve(game))

        stats = game.state.players["A"].stats
        self.assertIs(True, stats[PROTECTION_FROM_EVERYTHING_UNTIL_NEXT_TURN_KEY])
        prot_ts = stats[PROTECTION_FROM_EVERYTHING_UNTIL_NEXT_TURN_TIMESTAMP]
        self.assertIs(type(prot_ts), int)
        self.assertGreater(prot_ts, static_ts)

        later_ts = game.engine._next_zone_timestamp()
        later_op = ResolvedTurnMatchOutcomeProtection("OP-LATE", "SRC-OP", later_ts, "A")
        game.state.continuous_effects.append(later_op)
        self.checkpoint(game)

        before_hash = authoritative_state_hash(game.state)
        before_snap = evaluate_player_continuous_effects(game.engine, "A")
        prot_entry = next(
            entry for entry in before_snap.entries
            if entry.effect_id == f"stat:A:{PROTECTION_FROM_EVERYTHING_UNTIL_NEXT_TURN_KEY}"
        )
        op_entry = next(entry for entry in before_snap.entries if entry.effect_id == "OP-LATE")
        self.assertEqual(prot_ts, prot_entry.timestamp)
        self.assertLess(prot_entry.timestamp, op_entry.timestamp)

        replayed = self.replay(game, load=True)
        self.assertEqual(before_hash, authoritative_state_hash(replayed.state))
        self.assertEqual(prot_ts, replayed.state.players["A"].stats[PROTECTION_FROM_EVERYTHING_UNTIL_NEXT_TURN_TIMESTAMP])
        self.assertEqual(before_snap, evaluate_player_continuous_effects(replayed.engine, "A"))

        # Stays active during opponent B's intervening turn.
        self.until(game, lambda session: session.state.turn_sequence > turn and session.state.active_player == "B")
        self.assertIs(True, game.state.players["A"].stats[PROTECTION_FROM_EVERYTHING_UNTIL_NEXT_TURN_KEY])
        self.assertEqual(prot_ts, game.state.players["A"].stats[PROTECTION_FROM_EVERYTHING_UNTIL_NEXT_TURN_TIMESTAMP])

        # Expires completely (both flag and companion timestamp) at player A's next turn.
        self.until(game, lambda session: session.state.turn_sequence > turn and session.state.active_player == "A")
        self.assertNotIn(PROTECTION_FROM_EVERYTHING_UNTIL_NEXT_TURN_KEY, game.state.players["A"].stats)
        self.assertNotIn(PROTECTION_FROM_EVERYTHING_UNTIL_NEXT_TURN_TIMESTAMP, game.state.players["A"].stats)
        after_snap = evaluate_player_continuous_effects(game.engine, "A")
        self.assertFalse(
            any(
                entry.effect_id == f"stat:A:{PROTECTION_FROM_EVERYTHING_UNTIL_NEXT_TURN_KEY}"
                for entry in after_snap.entries
            )
        )


if __name__ == "__main__":
    unittest.main()
