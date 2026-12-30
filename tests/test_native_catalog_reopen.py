"""Real native app continuity when new rooms select a different verified pack."""

from dataclasses import replace
import json
import os
from pathlib import Path
import unittest

from fastapi.testclient import TestClient

from server import create_app
from tests.test_native_game_app import NATIVE_APP_INPUTS, NativeApplicationFixture


@unittest.skipUnless(NATIVE_APP_INPUTS and os.environ.get("NP_NATIVE_NEXT_CERT_PACK"),
                     "requires exact old and new approved native packs")
class NativeCatalogReopenTests(NativeApplicationFixture, unittest.TestCase):
    def test_original_archive_resumes_old_match_when_new_room_uses_new_catalog(self):
        next_pack = Path(os.environ["NP_NATIVE_NEXT_CERT_PACK"])
        with TestClient(create_app(self.settings)) as client:
            host = self.guest(client, "Original pack pilot")
            room, _ = self.local_room(client, host)
            old = self.start(client, room, host, priority=True)
            path = f"/api/v1/games/{old}"
            first = self.observe(client, old, host)
            self.assertTrue(self.submit(client, old, host, self.action(first, old, "keep", "archive-keep"))["ok"])
            original = self.wait_for_packet(client, old, host, lambda packet: (
                packet["view_revision"] >= 4 and packet["decision"] is not None
            ))
            stopped = client.post(path + "/stop", headers=host, json={"reason": "Archive compatibility"})
            self.assertEqual("paused", stopped.json()["game"]["status"])
            old_disk = self.settings.game_root / ".native-games" / old / "native-match.json"
            old_catalog = json.loads(old_disk.read_bytes())["catalog"]

        with TestClient(create_app(replace(self.settings, native_game_pack=next_pack))) as client:
            resumed = client.post(path + "/resume", headers=host, json={})
            self.assertEqual("active", resumed.json()["game"]["status"])
            reopened = client.get(path + "/state?full=true", headers=host).json()
            self.assertFalse(reopened["game"]["native_pilot_recovery_required"])
            self.assertEqual(original["decision"]["id"], reopened["packet"]["decision"]["id"])
            self.assertNotEqual(original["decision"]["cap"], reopened["packet"]["decision"]["cap"])
            self.assertEqual(old_catalog, json.loads(old_disk.read_bytes())["catalog"])

            a, b = [self.guest(client, name) for name in ("New pack host", "New pack pilot")]
            room = self.room(client, [a, b], 13)
            new = self.start(client, room, a)
            new_disk = self.settings.game_root / ".native-games" / new / "native-match.json"
            self.assertNotEqual(old_catalog, json.loads(new_disk.read_bytes())["catalog"])

        with TestClient(create_app(replace(self.settings, native_game_pack=None))) as client:
            disabled = client.get(path + "/state?full=true", headers=host)
            self.assertEqual(503, disabled.status_code, disabled.text)
