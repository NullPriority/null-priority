"""Measure approved Commander shortcuts from native test witnesses."""

from __future__ import annotations

import argparse
import asyncio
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
from quorune.persistence import DirectoryGamePersistence
from quorune.record import authoritative_state_hash, replay_record
from quorune.runtime import GameActor
from quorune.service import GameService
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


def damage_deferred(fixture, repeats):
    game, *_ = fixture.demonstrated_deferred_damage_loop(target_life=repeats + 40)
    return game, {"repeat_count": repeats}


def damage_queued(fixture, repeats):
    game, *_ = fixture.demonstrated_deferred_damage_loop(queue_damage=True, target_life=40)
    return game, {"repeat_count": repeats}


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


def mana_triggered(fixture, repeats):
    game, _ = fixture.demonstrated_triggered_mana_cycle()
    return game, {"repeat_count": repeats}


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
    "damage-deferred": (LoopShortcutTests, damage_deferred, None),
    "damage-queued": (LoopShortcutTests, damage_queued, None),
    "mana": (SourceCounterPlacementGameplayTests, mana, "978-4762"),
    "mana-halving": (SourceCounterPlacementGameplayTests, mana_halving, None),
    "mana-triggered": (LoopShortcutTests, mana_triggered, None),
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


async def _run_actor(game, folder, selection, repeats, *, warm):
    service = GameService(game)
    persistence = DirectoryGamePersistence(folder)
    if warm:
        persistence.save(service)
    published = []
    actor = GameActor(service, persistence=persistence, publish_command_change=published.append)
    try:
        start = perf_counter()
        offer = await actor.loop_shortcut("pilot:A")
        if offer is None:
            raise RuntimeError("Witnessed loop did not produce an offer")
        key = {"id": offer["id"]}
        proposal = await actor.loop_shortcut("pilot:A", {**key, **selection})
        if proposal is None or proposal["repeat_count"] != repeats or not proposal["opponents"]:
            raise RuntimeError("Offer did not bind the requested repeats and voting seats")
        for seat in proposal["opponents"][:-1]:
            await actor.loop_shortcut(f"pilot:{seat}", {**key, "pass_repeats": repeats})
        ballot = perf_counter() - start
        command_offset = len(game.commands)
        publication_offset = len(published)
        starting_stack = len(game.state.stack)
        start = perf_counter()
        await actor.loop_shortcut(f"pilot:{proposal['opponents'][-1]}", {**key, "pass_repeats": repeats})
        result = await actor.loop_shortcut("pilot:A")
        while result is not None and result["stage"] == "executing":
            result = await actor.loop_shortcut("pilot:A")
        observed = await actor.observe("pilot:A", full=True)
        seconds = perf_counter() - start
        playback = (await actor.inspect()).get("loop_result") or {}
        if (playback.get("id") != offer["id"] or playback.get("completed") != repeats or playback.get("reason")
                or not observed.get("state") or len(published) <= publication_offset + 1):
            raise RuntimeError(f"Loop did not publish its durable, completed result: {playback!r}")
        if offer.get("deferred_abilities") and len(game.state.stack) != starting_stack + repeats * offer["deferred_abilities"]:
            raise RuntimeError("The loop changed its unresolved stack count")
        if offer.get("entry_damage") or (offer.get("deferred_abilities") and offer.get("life_loss")):
            for outcome in playback["life_playback"]:
                expected = outcome["starting_life"] + repeats * outcome["delta"]
                if game.state.players[outcome["seat"]].life != expected:
                    raise RuntimeError("Published loop damage does not match the final state")
        return offer, ballot, seconds, command_offset
    finally:
        await actor.close()


def _run_engine(game, selection, repeats, *, native):
    owner = LoopShortcut()
    start = perf_counter()
    offer = owner.view(game, "pilot:A")
    if offer is None:
        raise RuntimeError("Witnessed loop did not produce an offer")
    key = {"id": offer["id"]}
    proposal = owner.respond(game, "pilot:A", {**key, **selection})
    if proposal.repeat_count != repeats:
        raise RuntimeError("Offer did not bind the requested repeats")
    for seat in proposal.opponents:
        owner.respond(game, f"pilot:{seat}", {**key, "pass_repeats": repeats})
    ballot = perf_counter() - start
    command_offset = len(game.commands)
    start = perf_counter()
    execute = owner.execute if native else owner.execute_approved
    execute(game, proposal, {})
    seconds = perf_counter() - start
    if proposal.completed_repeats != repeats or proposal.reason is not None:
        raise RuntimeError(f"Only {proposal.completed_repeats} repeats completed. {proposal.reason}")
    return offer, ballot, seconds, command_offset

def run_case(name, repeats, budget, *, execution_path="approved", journal_mode="fixture"):
    fixture_class, build, variant = CASES[name]
    fixture_class.setUpClass()
    try:
        fixture = fixture_class()
        game, selection = build(fixture, repeats)
        # Live games have already persisted the board and demonstrated actions.
        actor_path = execution_path == "actor"
        warm_fixtures = {"recast", "counter-recharge", "draw-damage", "draw-native-tail",
                         "paid-mana-copy", "paid-mana-copy-auto-pass"}
        journal_warmed = actor_path or name in warm_fixtures
        if journal_mode != "fixture":
            journal_warmed = journal_mode == "warm"
        with TemporaryDirectory(prefix="quorune-loop-benchmark-") as folder:
            if actor_path:
                offer, ballot_seconds, elapsed, command_start = asyncio.run(
                    _run_actor(game, folder, selection, repeats, warm=journal_warmed),
                )
                record = Path(folder) / game.state.game_id
                replay_start = perf_counter()
            else:
                record = Path(folder)
                if journal_warmed:
                    game.save(record, reuse_semantic_snapshot=True, include_review=False)
                offer, ballot_seconds, elapsed, command_start = _run_engine(
                    game, selection, repeats, native=execution_path == "native",
                )
                replay_start = perf_counter()
                game.save(record)
            if name == "damage":
                fixture.assertEqual("A", game.state.winner)
            replay = replay_record(record, fixture.db, verify=True)
            fixture.assertTrue(replay["ok"], {key: value for key, value in replay.items() if key != "events"})
            fixture.assertEqual(authoritative_state_hash(game.state), replay["final_state_hash"])
        replay_seconds = perf_counter() - replay_start
        added = game.commands[command_start:]
        return {
            "case": name,
            "execution_path": execution_path,
            "spellbook_variant": variant,
            "completed_repeats": repeats,
            "casts_per_repeat": offer.get("casts_per_repeat"),
            "ballot_seconds": round(ballot_seconds, 3),
            **({"approval_to_observed_seconds": round(elapsed, 3), "replay_seconds": round(replay_seconds, 3)}
               if actor_path else
               {"execution_seconds": round(elapsed, 3), "save_and_replay_seconds": round(replay_seconds, 3)}),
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
            "within_budget": elapsed < budget,
            "replay_verified": True,
        }
    finally:
        fixture_class.tearDownClass()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", action="append", choices=tuple(CASES), help="Repeat to select several cases. Default is all cases.")
    parser.add_argument(
        "--execution-path", choices=("actor", "approved", "native"), default="approved",
        help="Measure the persisted table result, the approved executor alone, or native repeats.",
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
