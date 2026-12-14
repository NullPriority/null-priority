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
