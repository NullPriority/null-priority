"""Freeze a private frontier duel in the ordinary server roster and Game Record."""
from __future__ import annotations

import asyncio
from copy import deepcopy
from dataclasses import dataclass
from uuid import uuid4

from quorune import GameConfig, deck_list_fingerprint
from quorune.deck import DeckDefinition

from . import campaign_store as saves
from .codex_seat_config import CodexSeatConfig, NAVIGATOR_DIFFICULTY
from .deck_readiness import has_integrity_blocker, programs_ready
from .practice import close_unstarted_practice_room
from .room_rules import BROWSER_REVIEW_PROFILE
from .room_table_maps import write_table_map
from .store_codex import _insert_codex_assignment
from .store_errors import StoreConflict


def frontier_duel(seed):
    return GameConfig(
        seed=seed, profile=GameConfig.commander_profile_for_count(2), starting_life=40,
        free_mulligans=0, first_player_draws_on_turn_one=False, review_profile=BROWSER_REVIEW_PROFILE,
        semantic_policy="trusted_only", auto_pass_empty_priority=True, realistic_mulligan_guard=False,
        mulligan_bottom_on_keep_version=1, manual_active_main_phase=True, trace_level="debug",
    )


@dataclass
class Checked:
    deck: DeckDefinition
    report: dict
    prepared: object


async def check(runtime, content, submitted, campaign_id):
    """Campaign eligibility is additive. Each final deck still passes ordinary room checks."""
    from .campaign_content import legal_deck

    deck = await asyncio.to_thread(legal_deck, runtime.card_db, content, deepcopy(submitted))
    report, prepared = await runtime.room_rules.review_submission(
        deck, retained_snapshots=runtime.retained_card_databases, campaign_id=campaign_id,
    )
    if has_integrity_blocker(report) or not programs_ready(report):
        raise StoreConflict("This deck needs a rules update. The campaign has not advanced.")
    return Checked(deck, report, prepared)


def _seat(db, store, owner, active, checked, now, catalog_hash):
    room, _ = store._insert_room(db, owner, seed=active["seed"], player_count=2, visibility="invite")
    human, enemy = checked
    deck_a, deck_b, bot, setup = (uuid4().hex for _ in range(4))
    db.execute("""
        INSERT INTO decks(deck_id, owner_guest_id, name, deck_list_fingerprint, definition_json,
                          preflight_json, created_at, library_removed_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
    """, (deck_a, owner, human.deck.name, deck_list_fingerprint(human.deck), saves.encode(human.deck.to_dict()),
          saves.encode(human.report), now, now))
    db.execute("UPDATE room_seats SET deck_id=?,ready=1 WHERE room_id=? AND seat='A' AND guest_id=?",
               (deck_a, room, owner))
    _insert_codex_assignment(
        db, room, "B", bot, deck_b, CodexSeatConfig.local_ai(NAVIGATOR_DIFFICULTY), enemy.deck,
        fingerprint=deck_list_fingerprint(enemy.deck), preflight=enemy.report,
        source_deck_id=None, backfill=False, now=now,
    )
    # Reuse the existing private solo boundary. Neither deck becomes a library
    # upload. No practice script recognizes this recipe or a local AI seat.
    db.execute("""
        INSERT INTO practice_setups(setup_id,owner_guest_id,name,source_deck_id,definition_json,
                                    catalog_hash,seed,first_player,opponent_recipe,created_at)
        VALUES (?,?,?,?,?,?,?,'A',?,?)
    """, (setup, owner, active["title"], deck_a, saves.encode(human.deck.to_dict()),
          catalog_hash, active["seed"], saves.RULES, now))
    db.execute("INSERT INTO practice_rooms(room_id,setup_id,owner_guest_id,opponent_guest_id) VALUES (?,?,?,?)",
               (room, setup, owner, bot))
    write_table_map(db, room, owner, active.get("environment"))
    return room, deck_a, deck_b, bot


def _retire(db, saved, now):
    if saved.result or saved.game_status not in (None, "aborted"):
        raise StoreConflict("Resume the current duel or settle its outcome first.")
    db.execute("UPDATE rooms SET status='closed' WHERE room_id=? AND status='open' AND game_id IS NULL",
               (saved.room,))
    retired = db.execute("""UPDATE campaign_encounters SET retired_at=? WHERE room_id=?
                            AND result_id IS NULL AND settled_at IS NULL AND retired_at IS NULL""",
                         (now, saved.room))
    if retired.rowcount != 1:
        raise StoreConflict("That encounter has already changed.")


def _stage(store, owner, token, current, proposed, checked, catalog_hash):
    active = proposed["active"]
    with saves.transaction(store, owner, token, current) as (db, saved, now):
        if saved.room:
            if saved.state["active"] != active:
                raise StoreConflict("Restart requires exactly the original encounter.")
            _retire(db, saved, now)
        roster = _seat(db, store, owner, active, checked, now, catalog_hash)
        room = roster[0]
        db.execute("""
            INSERT INTO campaign_encounters(room_id,campaign_id,encounter_id,rules,catalog_hash,specification,created_at)
            VALUES (?,?,?,?,?,?,?)
        """, (room, saved.campaign_id, active["id"], saves.RULES, catalog_hash, saves.encode(active), now))
        saved.room, saved.state, saved.catalog_hash = room, proposed, catalog_hash
    return roster


async def prepare(runtime, campaign_id, proposed, content):
    lock = proposed["active"]
    if lock["rules"] != content["rules"] or lock["teams"] != {"A": "A", "B": "B"}:
        raise StoreConflict("The locked chapter uses a different duel preset.")
    return await asyncio.gather(*(check(runtime, content, lock["decks"][seat], campaign_id) for seat in "AB"))


async def launch(runtime, owner, token, current, proposed, content, catalog_hash, *, checked=None):
    lock = proposed["active"]
    if checked is None:
        checked = await prepare(runtime, current.campaign_id, proposed, content)
    room, hero, rival, bot = await asyncio.to_thread(
        _stage, runtime.store, owner, token, current, proposed, checked, catalog_hash,
    )
    try:
        for key, item in zip((hero, rival), checked, strict=True):
            runtime.room_rules.remember_deck(key, item.prepared)
        spec = await asyncio.to_thread(runtime.store.start_spec, room, owner, campaign=True)
        config = frontier_duel(lock["seed"])
        if (spec.campaign_id != current.campaign_id or spec.codex_seats or spec.profile != config.profile
                or spec.seed != lock["seed"]
                or spec.roster != (("A", owner, hero, 1), ("B", bot, rival, 1))
                or any(spec.decks[s].to_dict() != item.deck.to_dict() for s, item in zip("AB", checked, strict=True))):
            raise StoreConflict("The room no longer matches the committed expedition.")
        await runtime.start_game(room, spec, config=config, first_player="A", use_reviewed_card_data=False, token=token)
    finally:
        await asyncio.to_thread(close_unstarted_practice_room, runtime.store, room)
