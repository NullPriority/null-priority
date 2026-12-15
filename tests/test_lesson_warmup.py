import asyncio
from unittest import IsolatedAsyncioTestCase
from unittest.mock import Mock, patch

from server.lesson_warmup import LessonPool


class LessonPreparationTests(IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.pool = LessonPool()
        self.addAsyncCleanup(self.pool.close)

    async def test_concurrent_preloads_share_work_but_only_one_player_can_claim_it(self):
        lesson = Mock()
        lesson.matches.return_value = True
        with patch("server.lesson_warmup.prepare", return_value=lesson) as prepare:
            self.assertEqual(await asyncio.gather(*(
                self.pool.warm(None, "types", None) for _ in range(3)
            )), [True] * 3)
            prepare.assert_called_once()
            claims = await asyncio.gather(*(
                self.pool.take(None, "types", [], "A", None) for _ in range(2)
            ))
            self.assertCountEqual(claims, [lesson, None])

    async def test_first_duel_compiles_the_same_seed_and_decks_without_creating_a_room(self):
        from types import SimpleNamespace
        from quorune import GameConfig
        from server.guided_practice import DUEL, SEED, student_deck, opponent_decks
        from server.lesson_warmup import prepare
        from server.room_rules import BROWSER_REVIEW_PROFILE

        runtime = SimpleNamespace(card_db=Mock(), settings=SimpleNamespace(game_root=None))
        rules = Mock()
        with (patch("server.lesson_warmup._catalog_file_pin", return_value=("db",)),
              patch("server.lesson_warmup.current_runtime_capability_fingerprints", return_value=("rules",)),
              patch("server.lesson_warmup.CommanderSession") as session):
            prepared = prepare(runtime, "duel", lambda _, deck, guided: ({}, rules))
            expected = GameConfig(seed=SEED, profile="commander_duel", review_profile=BROWSER_REVIEW_PROFILE,
                                  semantic_policy="trusted_only", auto_pass_empty_priority=True,
                                  realistic_mulligan_guard=False, mulligan_bottom_on_keep_version=1,
                                  manual_active_main_phase=True, trace_level="debug")
            decks = (student_deck(DUEL), *opponent_decks(DUEL))
            self.assertTrue(prepared.matches(runtime, decks, "A", expected))
            self.assertFalse(prepared.matches(runtime, decks, "B", expected))
            self.assertIs(prepared.session, session.create.return_value)
            session.create.assert_called_once()
            self.assertEqual(tuple(session.create.call_args.args[1]), ("A", "B"))

    async def test_changed_configuration_falls_back_to_normal_start(self):
        lesson = Mock()
        lesson.matches.return_value = False
        with patch("server.lesson_warmup.prepare", return_value=lesson):
            await self.pool.warm(None, "copy", None)
            self.assertIsNone(await self.pool.take(None, "copy", [], "B", None))
            self.assertNotIn("copy", self.pool.entries)

    async def test_failed_preparation_can_be_retried(self):
        with patch("server.lesson_warmup.prepare", side_effect=[ValueError(), Mock()]):
            with self.assertRaises(ValueError):
                await self.pool.warm(None, "response", None)
            self.assertTrue(await self.pool.warm(None, "response", None))
