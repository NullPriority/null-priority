"""Measure approved Commander shortcuts from native test witnesses."""

from __future__ import annotations

import argparse
import json
from math import isfinite
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from time import perf_counter
from traceback import print_exc

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]

from quorune.loop_shortcut import LoopShortcut
from quorune.record import authoritative_state_hash, replay_record
from test_commander_deck_card_support import CommanderDeckCardTests
from test_loop_shortcut import LoopShortcutTests, demonstrated_counter_token_cycle
from test_source_counter_placement_activations import SourceCounterPlacementGameplayTests


def damage(fixture, repeats):
    share, remaining = divmod(repeats, 3)
    life = {seat: share + (index < remaining) for index, seat in enumerate("BCD")}
    # The witness itself demonstrates two damage iterations against B.
    life["B"] += 2
    game, *_ = fixture.demonstrated_loop(life=life)
    return game, {"targets": list("BCD")}


def mana(fixture, repeats, replacement=("Vizier of Remedies", "A")):
    game, druid = fixture.scene(618116, replacements=(replacement,))
    for _ in range(2):
        result = game.act("pilot:A", {"action_id": f"activate:{druid.ref}:ab2", "pay": "auto"})
        fixture.assertTrue(result.ok, result.summary)
        while game.state.stack:
            principal, = game.pending_principals()
            result = game.act(principal, {"action_id": "pass"})
            fixture.assertTrue(result.ok, result.summary)
        result = game.act("pilot:A", {"action_id": f"activate:{druid.ref}:ab1", "pay": "auto"})
        fixture.assertTrue(result.ok, result.summary)
    return game, {"repeat_count": repeats}


def mana_halving(fixture, repeats):
    return mana(fixture, repeats, replacement=("Vorinclex, Monstrous Raider", "B"))


def extra_turn_copy(fixture, repeats):
    game, _ = fixture.demonstrated_extra_turn_copy(available_repeats=repeats)
    return game, {"repeat_count": repeats}


def known_top_turn(fixture, repeats, *, return_source="Archaeomancer", turn_source="Time Warp"):
    game, *cards = fixture.known_top_turn_scene(return_source=return_source, turn_source=turn_source)
    for _ in range(2):
        fixture.play_known_top_turn(game, *cards)
    return game, {"repeat_count": repeats}


def known_top_turn_salvager(fixture, repeats):
    return known_top_turn(fixture, repeats, return_source="Salvager of Secrets")


def known_top_turn_self(fixture, repeats):
    return known_top_turn(fixture, repeats, turn_source="Temporal Manipulation")


def paid_mana_copy(fixture, repeats):
    game, *_ = fixture.demonstrated_paid_mana_copy()
    return game, {"repeat_count": repeats}


def paid_mana_copy_auto_pass(fixture, repeats):
    game, *_ = fixture.demonstrated_paid_mana_copy(auto_pass=True)
    return game, {"repeat_count": repeats}


def bounce_recast(fixture, repeats):
    game, *_ = fixture.demonstrated_bounce_recast()
    return game, {"repeat_count": repeats}


def blink(fixture, repeats):
    game, *_ = fixture.demonstrated_blink_mana_loop()
    return game, {"repeat_count": repeats}


def blink_ping(fixture, repeats):
    game, *_ = fixture.demonstrated_blink_mana_loop(entry_ping=True)
    return game, {"repeat_count": repeats}


def recast(fixture, repeats):
    game, *_ = fixture.demonstrated_recast_loop()
    return game, {"repeat_count": repeats}


def life(fixture, repeats):
    game = fixture.demonstrated_life_loop(target_life=2 * repeats + 40)
    return game, {"repeat_count": repeats}


def life_auto_pass(fixture, repeats):
    game = fixture.demonstrated_life_loop(target_life=2 * repeats + 40, auto_pass=True)
    return game, {"repeat_count": repeats}


def counter_recharge(fixture, repeats):
    game, *_ = fixture.demonstrated_counter_recharge(target_life=repeats + 40)
    return game, {"repeat_count": repeats}


def draw_damage(fixture, repeats):
    game, *_ = fixture.demonstrated_draw_damage(extra_cards=repeats, target_life=repeats + 40)
    return game, {"repeat_count": repeats}


def draw_native_tail(fixture, repeats):
    game, *_ = fixture.demonstrated_draw_damage(
        extra_cards=repeats, target_life=repeats + 40, unproved_draw_after=repeats * 9 // 10,
    )
    return game, {"repeat_count": repeats}


def token_spell_copy(fixture, repeats):
    game, _, _ = fixture.demonstrated_token_spell_copy()
    return game, {"repeat_count": repeats}


def token_spell_copy_follow_source(fixture, repeats):
    game, _, _ = fixture.demonstrated_token_spell_copy(follow_source=True)
    return game, {"repeat_count": repeats}


def tokens(fixture, repeats):
    game, *_ = fixture.demonstrated_token_loop()
    return game, {"repeat_count": repeats}


def tokens_ping(fixture, repeats):
    game, *_ = fixture.demonstrated_token_loop(entry_ping=True)
    return game, {"repeat_count": repeats}


def counter_tokens(fixture, repeats):
    game, *_ = demonstrated_counter_token_cycle(fixture)
    return game, {"repeat_count": repeats}


def combat(fixture, repeats):
    game, _ = fixture.extra_combat_witness()
    return game, {"repeat_count": repeats}


def sacrifice(fixture, repeats):
    game, *_ = fixture.demonstrated_sacrifice_tokens(auto_pass=True, auto_mana=True)
    return game, {"repeat_count": repeats}


def linked_spell(fixture, repeats):
    game, *_ = fixture.demonstrated_linked_spell(auto_pass=True, alternating=True)
    return game, {"repeat_count": repeats}


def mill(fixture, repeats):
    game = fixture.session(5019923)
    ascension = fixture.add(game.engine, "Bloodchief Ascension")
    ascension.counters["quest"] = 3
    mindcrank = fixture.add(game.engine, "Mindcrank")
    seed = fixture.add(game.engine, "Shock", zone="hand")
    for card in (ascension, mindcrank, seed):
        fixture.assert_closed(game, card)
    fixture.prepare(game, mana={"R": 1})
    game.state.config.auto_pass_empty_priority = True
    target = game.state.players["B"]
    target.life = 1000
    # Stock enough cards for the requested mill stress test after the witness.
    types = ("Forest", "Runeclaw Bear", "Shock")
    for index in range(max(0, 2 * repeats + 6 - len(target.zones["library"]))):
        fixture.add(game.engine, types[index % len(types)], seat="B", zone="library", ref=f"mill-benchmark-{index}")
    fixture.checkpoint(game)
    fixture.demonstrate_mill_actions(game, seed)
    return game, {"repeat_count": repeats}


CASES = {
    "damage": (LoopShortcutTests, damage, None),
    "mana": (SourceCounterPlacementGameplayTests, mana, "978-4762"),
    "mana-halving": (SourceCounterPlacementGameplayTests, mana_halving, None),
    "extra-turn-copy": (CommanderDeckCardTests, extra_turn_copy, None),
    "paid-mana-copy": (CommanderDeckCardTests, paid_mana_copy, "4131-4235"),
    "paid-mana-copy-auto-pass": (CommanderDeckCardTests, paid_mana_copy_auto_pass, "4131-4235"),
    "bounce-recast": (CommanderDeckCardTests, bounce_recast, "513-3682"),
    "blink": (LoopShortcutTests, blink, "1409-3821"),
    "blink-ping": (LoopShortcutTests, blink_ping, None),
    "recast": (LoopShortcutTests, recast, "2577-4050"),
    "life": (LoopShortcutTests, life, "690-3966"),
    "life-auto-pass": (LoopShortcutTests, life_auto_pass, "690-3966"),
    "token-spell-copy": (CommanderDeckCardTests, token_spell_copy, "147-1235"),
    "token-spell-copy-follow-source": (CommanderDeckCardTests, token_spell_copy_follow_source, "147-1235"),
    "tokens": (LoopShortcutTests, tokens, "618-2905"),
    "tokens-ping": (LoopShortcutTests, tokens_ping, None),
    "counter-tokens": (CommanderDeckCardTests, counter_tokens, "2850-4186"),
    "draw-damage": (CommanderDeckCardTests, draw_damage, "1089-2353"),
    "draw-native-tail": (CommanderDeckCardTests, draw_native_tail, "1089-2353"),
    "counter-recharge": (CommanderDeckCardTests, counter_recharge, "1274-3693"),
    "combat": (CommanderDeckCardTests, combat, "2011-3732"),
    "sacrifice": (CommanderDeckCardTests, sacrifice, "3000-4871"),
    "linked-spell": (CommanderDeckCardTests, linked_spell, "4821-5261"),
    "mill": (CommanderDeckCardTests, mill, "936-1290"),
    "known-top-turn": (CommanderDeckCardTests, known_top_turn, "1987-2493-4423-4872"),
    "known-top-turn-salvager": (CommanderDeckCardTests, known_top_turn_salvager, "1309-1987-4423-4872"),
    "known-top-turn-self": (CommanderDeckCardTests, known_top_turn_self, "1987-2104-2493-4423"),
}


def run_case(name, repeats, budget, *, execution_path="approved", journal_mode="fixture"):
    fixture_class, build, variant = CASES[name]
    fixture_class.setUpClass()
    try:
        fixture = fixture_class()
        game, selection = build(fixture, repeats)
        # This fixture benchmarks the steady-state native journal. An active
        # table has already saved ordinary commands before proposing the loop.
        journal_warmed = name in {"recast", "counter-recharge", "draw-damage", "draw-native-tail", "paid-mana-copy", "paid-mana-copy-auto-pass"}
        if journal_mode != "fixture":
            journal_warmed = journal_mode == "warm"
        if journal_warmed:
            with TemporaryDirectory(prefix="quorune-loop-warmup-") as folder:
                game.save(folder, reuse_semantic_snapshot=True, include_review=False)
        owner = LoopShortcut()
        start = perf_counter()
        offer = owner.view(game, "pilot:A")
        if offer is None:
            raise RuntimeError(f"{name} did not offer a witnessed shortcut")
        key = {"id": offer["id"]}
        proposal = owner.respond(game, "pilot:A", {**key, **selection})
        fixture.assertEqual(repeats, proposal.repeat_count)
        for seat in proposal.opponents:
            owner.respond(game, f"pilot:{seat}", {**key, "pass_repeats": repeats})
        ballot_seconds = perf_counter() - start
        command_start = len(game.commands)
        start = perf_counter()
        execute = owner.execute if execution_path == "native" else owner.execute_approved
        execute(game, proposal, {})
        execution = perf_counter() - start
        fixture.assertEqual(repeats, proposal.completed_repeats, proposal.reason)
        fixture.assertIsNone(proposal.reason)
        if name == "damage":
            fixture.assertEqual("A", game.state.winner)
        added = game.commands[command_start:]
        start = perf_counter()
        with TemporaryDirectory(prefix="quorune-loop-benchmark-") as folder:
            game.save(folder)
            replay = replay_record(folder, fixture.db, verify=True)
            fixture.assertTrue(replay["ok"], {key: value for key, value in replay.items() if key != "events"})
            fixture.assertEqual(authoritative_state_hash(game.state), replay["final_state_hash"])
        return {
            "case": name,
            "execution_path": execution_path,
            "spellbook_variant": variant,
            "completed_repeats": proposal.completed_repeats,
            "casts_per_repeat": offer.get("casts_per_repeat"),
            "ballot_seconds": round(ballot_seconds, 3),
            "execution_seconds": round(execution, 3),
            "save_and_replay_seconds": round(perf_counter() - start, 3),
            "command_rows": len(added),
            "journal_warmed": journal_warmed,
            "witnessed_trigger_passes": sum(
                row.get("shortcut_priority", {}).get("v") == 12 for row in added
            ),
            "witnessed_announcement_passes": sum(
                row.get("shortcut_priority", {}).get("v") == 11 for row in added
            ),
            "witnessed_pass_rounds": sum(
                row.get("shortcut_priority", {}).get("v") == 10 for row in added
            ),
            "compact_versions": [row["payload"]["version"] for row in added if row["action"] == "loop_shortcut"],
            "budget_seconds": budget,
            "within_budget": execution <= budget,
            "replay_verified": True,
        }
    finally:
        fixture_class.tearDownClass()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", action="append", choices=tuple(CASES), help="Repeat to select several cases. Default is all cases.")
    parser.add_argument(
        "--execution-path", choices=("approved", "native"), default="approved",
        help="Measure production shortcut dispatch or bypass compact executors and replay native commands.",
    )
    parser.add_argument(
        "--journal-mode", choices=("fixture", "warm", "cold"), default="fixture",
        help="Use the fixture default or explicitly benchmark with or without an earlier persisted record.",
    )
    parser.add_argument("--repeats", type=int, default=100)
    parser.add_argument("--budget-seconds", type=float, default=30)
    options = parser.parse_args()
    if not 3 <= options.repeats <= 200 or not isfinite(options.budget_seconds) or options.budget_seconds <= 0:
        parser.error("Choose 3–200 repeats and a finite positive time budget.")
    failed = False
    for name in options.case or CASES:
        try:
            result = run_case(
                name, options.repeats, options.budget_seconds, execution_path=options.execution_path,
                journal_mode=options.journal_mode,
            )
        except Exception:
            print_exc()
            failed = True
        else:
            print(json.dumps(result), flush=True)
            failed |= not result["within_budget"]
    return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())
