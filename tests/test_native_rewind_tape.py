"""Storage boundaries for the staged native replay tape, independent of Game rules."""

from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic, sleep
import json
import unittest

from fastapi.testclient import TestClient

from server import create_app
from server.native_rewind_tape import AcceptedStep, NativeRewindTape, TapeHead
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

    def test_over_64_command_replay_is_deterministic_across_reopens(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary).resolve()
            timeline = "c" * 32
            writer = NativeRewindTape(root, timeline)
            heads = [TapeHead()]
            for index in range(96):
                step = AcceptedStep(
                    boundary={"revision": index},
                    revision=index + 1,
                    snapshot=f"{index:064x}",
                    companion=f"{index + 1000:064x}" if index % 2 == 0 else None,
                    issued=f"command-receipt-{index:03d}".encode("ascii"),
                )
                heads.append(writer.stage(heads[-1], step.encode()))

            reader_a = NativeRewindTape(root, timeline)
            reader_b = NativeRewindTape(root, timeline)
            pass_a = list(reader_a.committed(heads[-1]))
            pass_b = list(reader_b.committed(heads[-1]))
            self.assertEqual(96, len(pass_a))
            self.assertEqual(pass_a, pass_b)
            self.assertEqual(pass_a[64:], list(reader_a.committed(heads[-1], heads[64])))
            self.assertEqual(pass_a[:65], list(reader_b.committed(heads[65], heads[0])))
            for index, entry in enumerate(pass_a):
                decoded = AcceptedStep.decode(entry.receipt)
                self.assertEqual(index, entry.ordinal)
                self.assertEqual(index + 1, decoded.revision)
                self.assertEqual(f"{index:064x}", decoded.snapshot)
                self.assertEqual(f"command-receipt-{index:03d}".encode("ascii"), decoded.issued)

    def test_tail_digest_and_chain_hash_mismatches_are_denied(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary).resolve()
            tape = NativeRewindTape(root, "d" * 32)
            first = tape.stage(TapeHead(), b"first-receipt")
            second = tape.stage(first, b"second-receipt")
            third = tape.stage(second, b"third-receipt")

            wrong_head = TapeHead(
                rows=third.rows,
                extent=third.extent,
                tail_offset=third.tail_offset,
                tail_digest="f" * 64,
            )
            with self.assertRaisesRegex(ValueError, "head changed"):
                list(tape.committed(wrong_head))
            with self.assertRaisesRegex(ValueError, "head changed"):
                tape.stage(wrong_head, b"after-bad-head")

            path = root / "rewind-tape.jsonl"
            original = path.read_bytes()
            lines = original.splitlines(keepends=True)

            # Tamper the interior row's previous digest (chain break).
            bad_prev = lines[1].replace(first.tail_digest.encode("ascii"), b"e" * 64, 1)
            self.assertEqual(len(lines[1]), len(bad_prev))
            path.write_bytes(lines[0] + bad_prev + lines[2])
            with self.assertRaisesRegex(ValueError, "different scope"):
                list(tape.committed(third))

            # Tamper the final row's payload while keeping byte extent intact.
            path.write_bytes(original)
            idx = lines[2].index(b'"receipt":"') + len(b'"receipt":"')
            flipped = b"A" if lines[2][idx:idx + 1] != b"A" else b"B"
            bad_tail = lines[2][:idx] + flipped + lines[2][idx + 1:]
            self.assertEqual(len(lines[2]), len(bad_tail))
            path.write_bytes(lines[0] + lines[1] + bad_tail)
            with self.assertRaisesRegex(ValueError, "head changed"):
                list(tape.committed(third))
            with self.assertRaisesRegex(ValueError, "head changed"):
                tape.stage(third, b"after-corrupt-tail")

    def test_truncated_tape_is_rejected_on_read_and_stage(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary).resolve()
            tape = NativeRewindTape(root, "e" * 32)
            first = tape.stage(TapeHead(), b"first")
            second = tape.stage(first, b"second")
            third = tape.stage(second, b"third")
            path = root / "rewind-tape.jsonl"
            original = path.read_bytes()

            # Drop bytes inside the final row.
            path.write_bytes(original[:-10])
            with self.assertRaisesRegex(ValueError, "truncated"):
                list(tape.committed(third))
            with self.assertRaisesRegex(ValueError, "truncated"):
                tape.stage(third, b"after-mid-row-truncation")

            # Drop an entire trailing row back to the first boundary.
            path.write_bytes(original[:first.extent])
            with self.assertRaisesRegex(ValueError, "truncated"):
                list(tape.committed(third))
            with self.assertRaisesRegex(ValueError, "truncated"):
                tape.stage(third, b"after-row-truncation")

            # Preserve byte length but remove trailing newline delimiter.
            path.write_bytes(original[:-1] + b" ")
            with self.assertRaisesRegex(ValueError, "Incomplete committed"):
                list(tape.committed(third))

    def test_corrupt_receipt_rows_and_malformed_heads_are_rejected(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary).resolve()
            tape = NativeRewindTape(root, "1" * 32)
            first = tape.stage(TapeHead(), b"alpha")
            second = tape.stage(first, b"beta")
            path = root / "rewind-tape.jsonl"
            original = path.read_bytes()
            lines = original.splitlines(keepends=True)

            # Empty receipt rejection on stage.
            with self.assertRaisesRegex(ValueError, "did not return a replay receipt"):
                tape.stage(second, b"")

            # Malformed JSON row preserving length and newline.
            garbage = b"{" + b"x" * (len(lines[0]) - 2) + b"\n"
            path.write_bytes(garbage + lines[1])
            with self.assertRaises(ValueError):
                list(tape.committed(second))

            # Wrong version number in earlier row.
            wrong_version = lines[0].replace(b'"version":1', b'"version":2', 1)
            self.assertEqual(len(lines[0]), len(wrong_version))
            path.write_bytes(wrong_version + lines[1])
            with self.assertRaisesRegex(ValueError, "different scope"):
                list(tape.committed(second))

            # Wrong ordinal in earlier row.
            wrong_ordinal = lines[0].replace(b'"ordinal":0', b'"ordinal":9', 1)
            self.assertEqual(len(lines[0]), len(wrong_ordinal))
            path.write_bytes(wrong_ordinal + lines[1])
            with self.assertRaisesRegex(ValueError, "different scope"):
                list(tape.committed(second))

            # Invalid base64 payload in earlier row (same length).
            row0 = json.loads(lines[0])
            row0["receipt"] = "!" * len(row0["receipt"])
            bad_b64 = json.dumps(row0, ensure_ascii=True, separators=(",", ":")).encode("ascii") + b"\n"
            self.assertEqual(len(lines[0]), len(bad_b64))
            path.write_bytes(bad_b64 + lines[1])
            with self.assertRaises(ValueError):
                list(tape.committed(second))

            # Empty base64 receipt in earlier row (adjust head to verify _entry check).
            empty_row = json.dumps(
                {"version": 1, "timeline": "1" * 32, "ordinal": 0, "previous": "0" * 64, "receipt": ""},
                ensure_ascii=True,
                separators=(",", ":"),
            ).encode("ascii") + b"\n"
            path.write_bytes(empty_row)
            empty_head = TapeHead(rows=1, extent=len(empty_row), tail_offset=0, tail_digest="0" * 64)
            with self.assertRaisesRegex(ValueError, "Empty authoritative"):
                list(tape.committed(empty_head))

            # Ancestor ahead of head is rejected.
            path.write_bytes(original)
            with self.assertRaisesRegex(ValueError, "outside this branch"):
                list(tape.committed(first, second))

            # Malformed TapeHead invariants.
            for kwargs in (
                {"rows": -1},
                {"rows": 0, "extent": 1},
                {"rows": 1, "extent": 10, "tail_offset": 10, "tail_digest": "a" * 64},
                {"rows": 1, "extent": 10, "tail_offset": 0, "tail_digest": "not-a-digest"},
            ):
                with self.assertRaises(ValueError):
                    TapeHead(**kwargs)

            # AcceptedStep.decode rejects bad schema, revision delta, digest, and empty issued bytes.
            valid = AcceptedStep({"revision": 1}, 2, "a" * 64, None, b"ok").encode()
            self.assertEqual(2, AcceptedStep.decode(valid).revision)
            for payload in (
                json.dumps({"unexpected": True}).encode(),
                AcceptedStep({"revision": 1}, 3, "a" * 64, None, b"ok").encode(),
                AcceptedStep({"revision": 1}, 2, "bad", None, b"ok").encode(),
                json.dumps(
                    {
                        "boundary": {"revision": 1},
                        "revision": 2,
                        "snapshot": "a" * 64,
                        "companion": None,
                        "issued": "",
                        "client_receipt": None,
                    }
                ).encode(),
            ):
                with self.assertRaises(ValueError):
                    AcceptedStep.decode(payload)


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
