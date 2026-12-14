"""Precompute built-in positions without opening rooms or storing player data."""
from __future__ import annotations

import asyncio
from collections import OrderedDict
from dataclasses import asdict, dataclass
from typing import Any

from quorune import CommanderSession, GameConfig
from quorune.rules.evidence import _capability_validation_snapshot
from .lesson_checkpoints import fork_lesson
from .lesson_positions import position
from .guided_practice import DUEL, SEED, opponent_decks, student_deck
from .room_rules import BROWSER_REVIEW_PROFILE, _catalog_file_pin, _deck_review_hash
from .community_games import current_runtime_capability_fingerprints


@dataclass
class PreparedLesson:
    session: CommanderSession
    reviews: tuple
    decks: tuple[str, ...]
    first: str
    config: dict[str, Any]
    catalog_pin: tuple
    rules: tuple

    def matches(self, runtime, decks, first, config):
        return (self.first == first and self.config == asdict(config)
                and self.catalog_pin is not None and self.catalog_pin == _catalog_file_pin(runtime.card_db)
                and self.decks == tuple(map(_deck_review_hash, decks))
                and self.rules == current_runtime_capability_fingerprints())


def prepare(runtime, topic, review):
    if topic == "duel":
        seed, first, pair = SEED, "A", (student_deck(DUEL), *opponent_decks(DUEL))
    else:
        seed, first, pair = position(topic)
    pin = _catalog_file_pin(runtime.card_db)
    if not pin:
        return None
    decks = dict(zip("AB", pair, strict=True))
    config = GameConfig(seed=seed, profile="commander_duel", review_profile=BROWSER_REVIEW_PROFILE,
                        semantic_policy="trusted_only", auto_pass_empty_priority=True,
                        realistic_mulligan_guard=False, mulligan_bottom_on_keep_version=1,
                        manual_active_main_phase=True, trace_level="debug")
    with _capability_validation_snapshot():
        reviews = tuple(review(runtime, deck, True) for deck in pair)
        submitted = tuple(row[1] for row in reviews)
        compiled = CommanderSession.prepare_rules(runtime.card_db, decks, review_profile=BROWSER_REVIEW_PROFILE,
                                                   submitted_decks=submitted if all(submitted) else None)
        session = CommanderSession.create(runtime.card_db, decks, first_player=first, config=config,
                                            prepared_rules=compiled)
        session = fork_lesson(session, topic, runtime.settings.game_root)
        session.engine.semantics.card_programs()
        return PreparedLesson(session, reviews, tuple(map(_deck_review_hash, pair)), first, asdict(config),
                              pin, current_runtime_capability_fingerprints())


class LessonPool:
    """Single-use sessions. A claimed session can never go to a second player."""
    def __init__(self):
        self.entries = OrderedDict()
        self.slots = asyncio.Semaphore(1)
        self.active = set()

    async def _warm(self, runtime, topic, review):
        async with self.slots:
            return await asyncio.to_thread(prepare, runtime, topic, review)

    async def warm(self, runtime, topic, review):
        task = self.entries.get(topic)
        if task is None:
            if len(self.entries) >= 3:
                idle = next((k for k,t in self.entries.items() if t.done()), None)
                if idle is None:
                    return False
                self.entries.pop(idle)
            task = asyncio.create_task(self._warm(runtime, topic, review))
            self.entries[topic] = task
            self.active.add(task)
            task.add_done_callback(self.active.discard)
        try:
            return await asyncio.shield(task) is not None
        except Exception:
            if self.entries.get(topic) is task:
                self.entries.pop(topic)
            raise

    async def take(self, runtime, topic, decks, first, config):
        task = self.entries.pop(topic, None)
        if task is None:
            return None
        try:
            prepared = await asyncio.shield(task)
            if prepared and await asyncio.to_thread(prepared.matches, runtime, decks, first, config):
                return prepared
        except Exception:
            # The actual start still performs the normal full validation.
            return None
        return None

    async def close(self):
        await asyncio.gather(*self.active, return_exceptions=True)
        self.entries.clear()
