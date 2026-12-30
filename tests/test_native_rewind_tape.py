"""Storage boundaries for the staged native replay tape, independent of Game rules."""

from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic, sleep
import json
import unittest

from fastapi.testclient import TestClient

from server import create_app
from server.native_rewind_tape import NativeRewindTape, TapeHead
from tests.test_native_game_app import NATIVE_APP_INPUTS, NativeApplicationFixture


class NativeRewindTapeTests(unittest.TestCase):
    def test_full_accepted_prefix_survives_past_the_old_rewind_window(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary).resolve()
            tape = NativeRewindTape(root, None)
            heads = [TapeHead()]
            for index in range(123):
                heads.append(tape.stage(heads[-1], f"opaque accepted receipt {index}".encode()))
            self.assertEqual(list(range(123)), [row.ordinal for row in tape.committed(heads[-1])])
            self.assertEqual(list(range(61, 83)), [row.ordinal for row in tape.committed(heads[83], heads[61])])
            self.assertEqual([], list(tape.committed(heads[77], heads[77])))

    def test_unpublished_suffix_is_invisible_and_retry_cannot_overwrite_the_committed_head(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary).resolve()
            tape = NativeRewindTape(root, "a" * 32)
            first = tape.stage(TapeHead(), b"accepted")
            orphan = tape.stage(first, b"unpublished candidate")
            self.assertEqual([b"accepted"], [row.receipt for row in tape.committed(first)])
            retried = tape.stage(first, b"authorized retry")
            self.assertEqual([b"accepted", b"authorized retry"], [row.receipt for row in tape.committed(retried)])
            with self.assertRaises(ValueError):
                list(tape.committed(orphan))
            with self.assertRaisesRegex(ValueError, "scope"):
                list(NativeRewindTape(root, "b" * 32).committed(retried))

    def test_an_earlier_tampered_row_fails_before_a_target_can_be_published(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary).resolve()
            tape = NativeRewindTape(root, None)
            first = tape.stage(TapeHead(), b"accepted")
            final = tape.stage(first, b"later")
            path = root / "rewind-tape.jsonl"
            original = path.read_bytes()
            # Change one byte inside the first payload while leaving its extent intact.
            corrupted = original.replace(b"YWNjZXB0ZWQ=", b"YWNjZXB0ZWE=", 1)
            self.assertNotEqual(original, corrupted)
            path.write_bytes(corrupted)
            with self.assertRaisesRegex(ValueError, "different scope"):
                list(tape.committed(final))


@unittest.skipUnless(NATIVE_APP_INPUTS, "requires an approved native extension, review pack and card database")
class NativeRewindTapeApplicationTests(NativeApplicationFixture, unittest.TestCase):
    def _vote_for(self, client, game, host, other, target, revision):
        route = f"/api/v1/games/{game}/rewind"
        agreed = client.post(route, headers=host, json={"revision": revision, "command": target["command"]})
        self.assertEqual(200, agreed.status_code, agreed.text)
        return route, agreed.json()["proposal"]["id"]

    def _approve(self, client, route, proposal, other):
        approved = client.post(route + "/vote", headers=other, json={"proposal_id": proposal, "approve": True})
        self.assertEqual(200, approved.status_code, approved.text)

    def _settled(self, client, game, host):
        until = monotonic() + 20
        while True:
            current = client.get(f"/api/v1/games/{game}/state?full=true", headers=host)
            self.assertEqual(200, current.status_code, current.text)
            if current.json()["game"]["rewind"]["status"] in {"complete", "failed"}:
                return current.json()
            if monotonic() >= until:
                self.fail("The native rewind vote did not settle")
            sleep(.05)

    def test_native_tape_rewinds_beyond_the_recent_boundary_window(self):
        with TestClient(create_app(self.settings)) as client:
            a, b = [self.guest(client, label) for label in ("Older native host", "Other voter")]
            room = self.room(client, [a, b], 19)
            game = self.start(client, room, a)
            for index, auth in enumerate((a, b)):
                opening = self.observe(client, game, auth)
                self.assertTrue(self.submit(client, game, auth, self.action(opening, game, "keep", f"keep-{index}"))["ok"])
            for index in range(74):
                for auth in (a, b):
                    packet = self.observe(client, game, auth)
                    if packet["decision"] is not None:
                        break
                else:
                    self.fail("The live room has no authorized actor")
                offers = packet["decision"]["legal_actions"]
                land = next((offer for offer in offers if offer["action"] == "play_land"), None)
                if land is not None:
                    answer = self.action(packet, game, "play_land", f"history-{index}", prefix=land["label"])
                elif packet["state"]["turn"]["step"] == "cleanup" and any(offer["action"] == "choose" for offer in offers):
                    choose = next(offer for offer in offers if offer["action"] == "choose")
                    [field] = choose["form"]["fields"]
                    self.assertEqual(("refs", field["maximum"]), (field["control"], field["minimum"]))
                    values = [option["value"] for option in field["options"][:field["minimum"]]]
                    self.assertEqual(field["minimum"], len(values))
                    answer = self.action(packet, game, "choose", f"history-{index}", choices={field["name"]: values})
                else:
                    action = next((offer["action"] for offer in offers if offer["action"] in {"pass", "attack", "block"}), None)
                    self.assertIsNotNone(action, offers)
                    answer = self.action(packet, game, action, f"history-{index}")
                self.assertTrue(self.submit(client, game, auth, answer)["ok"])
            live = self.observe(client, game, a)
            stopped = client.post(f"/api/v1/games/{game}/stop", headers=a, json={"reason": "Verify old tape boundary"})
            self.assertEqual("paused", stopped.json()["game"]["status"])
            older = client.get(f"/api/v1/games/{game}/rewind?offset=60", headers=a).json()["targets"]
            target = next(row for row in older if row["revision"] == 1)
            self.assertGreater(live["view_revision"] - target["revision"], 64)
            route, proposal = self._vote_for(client, game, a, b, target, live["view_revision"])
            self._approve(client, route, proposal, b)
            restored = self._settled(client, game, a)
            self.assertEqual("complete", restored["game"]["rewind"]["status"])
            self.assertEqual(1, restored["packet"]["view_revision"])
            self.assertEqual(proposal, restored["game"]["timeline_id"])

    def test_later_corrupt_receipt_leaves_the_earlier_requested_paired_save_uninstalled(self):
        with TestClient(create_app(self.settings)) as client:
            a, b = [self.guest(client, label) for label in ("Native host", "Other voter")]
            created = client.post("/api/v1/rooms", headers=a, json={"seed": 13, "player_count": 4, "visibility": "public"})
            self.assertEqual(201, created.status_code, created.text)
            room = created.json()["room"]["room_id"]
            joined = client.post("/api/v1/rooms/join", headers=b, json={"invite_code": created.json()["invite_code"], "seat": "B"})
            self.assertEqual(200, joined.status_code, joined.text)
            for seat in "CD":
                assigned = client.put(f"/api/v1/rooms/{room}/local-ai-seats/{seat}", headers=a, json=self.deck(1))
                self.assertEqual(200, assigned.status_code, assigned.text)
            self.register_deck(client, room, a, 0)
            self.register_deck(client, room, b, 1)
            game = self.start(client, room, a, priority=True)
            for index, auth in enumerate((a, b)):
                opening = self.observe(client, game, auth)
                self.assertTrue(self.submit(client, game, auth, self.action(opening, game, "keep", f"paired-{index}"))["ok"])
            live = self.wait_for_packet(client, game, a, lambda packet: packet["view_revision"] >= 4 and packet["decision"] is not None)
            stopped = client.post(f"/api/v1/games/{game}/stop", headers=a, json={"reason": "Verify corrupted future tape"})
            self.assertEqual("paused", stopped.json()["game"]["status"])
            rows = client.get(f"/api/v1/games/{game}/rewind", headers=a).json()["targets"]
            target = next(row for row in rows if row["revision"] == 1)
            route, proposal = self._vote_for(client, game, a, b, target, live["view_revision"])
            directory = self.settings.game_root / ".native-games" / game
            save = directory / "native-match.json"
            earlier = save.read_bytes()
            self.assertTrue(json.loads(earlier)["policy_checkpoint"])
            tape = directory / "rewind-tape.jsonl"
            raw = tape.read_bytes().splitlines(keepends=True)
            self.assertGreaterEqual(len(raw), 4)
            index = raw[2].index(b'"receipt":"') + len(b'"receipt":"')
            replacement = b"A" if raw[2][index:index + 1] != b"A" else b"B"
            raw[2] = raw[2][:index] + replacement + raw[2][index + 1:]
            tape.write_bytes(b"".join(raw))
            self._approve(client, route, proposal, b)
            restored = self._settled(client, game, a)
            self.assertEqual("failed", restored["game"]["rewind"]["status"])
            self.assertEqual("paused", restored["game"]["status"])
            self.assertNotRegex(json.dumps(restored), r"JSONDecodeError|Expecting value|rewind-tape\.jsonl")
            self.assertEqual(live["view_revision"], restored["packet"]["view_revision"])
            self.assertFalse(restored["game"]["native_pilot_recovery_required"])
            self.assertEqual(earlier, save.read_bytes())
