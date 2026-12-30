"""Private native checkpoint boundary tests for the next app cohort."""

from base64 import b64encode
from dataclasses import asdict
from hashlib import sha256
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic, sleep
import unittest

from fastapi.testclient import TestClient

from server import create_app
from server.request_auth import COOKIE_NAME
from quorune.native_rules import native
from tests.test_native_game_app import NATIVE_APP_INPUTS, NativeApplicationFixture

from server.native_game import (
    _redact_face_down_card,
    _sanitize_decision,
    _sanitize_observation_state,
)
from server.native_game_history import (
    SAVE_NAME,
    NativeBoundary,
    NativeCheckpointPrefix,
    NativeHistoryIndex,
    checkpoint_hashes,
    paired_checkpoint,
    policy_wire_revision,
    read_prefix,
    rewind_rows,
    scheduler_policy_revision,
)
from server.native_rewind_tape import AcceptedStep, NativeRewindTape, TapeHead


def library_setup_seed(catalog, contents, spell, basic, deck_index):
    names = {row["name"]: row["id"] for row in contents["cards"]}
    if spell not in names:
        raise ValueError(f"The approved library pack must contain {spell}")
    decks = [contents["decks"][deck_index], contents["decks"][1 - deck_index]]
    players = [{"label": seat, "commanders": [deck["commander"]], "library": [
        entry["card"] for entry in deck["main"] for _ in range(entry["quantity"])
    ]} for seat, deck in zip("AB", decks)]
    players[0]["library"].remove(names[basic])
    players[0]["library"].append(names[spell])
    for seed in range(1, 128):
        handle = catalog.create(json.dumps({
            "game_id": "native_choice_seed", "first_player": 0, "seed": seed,
            "players": players, "config": {},
        }).encode())
        hand = json.loads(handle.observe(0))["state"]["players"]["A"]["hand"]
        if {basic, spell} <= {row["n"] for row in hand}:
            return seed
    raise ValueError(f"No bounded opening seed provides both {basic} and {spell}")


def motion_setup_seeds(catalog, contents):
    names = {row["name"]: row["id"] for row in contents["cards"]}
    scenarios = {
        "bolt": (["Mountain"] * 98 + ["Lightning Bolt"], ["Island"] * 98 + ["Flying Men"],
                 {"Lightning Bolt", "Mountain"}, {"Flying Men", "Island"}),
        "raid": (["Mountain"] * 97 + ["Raging Goblin", "Raid Bombardment"], ["Island"] * 99,
                 {"Raging Goblin", "Raid Bombardment", "Mountain"}, {"Island"}),
    }
    results = {}
    for key, (first, second, needed_a, needed_b) in scenarios.items():
        players = [{"label": seat, "commanders": [contents["decks"][index]["commander"]],
                    "library": [names[name] for name in library]} for index, (seat, library) in enumerate(zip("AB", (first, second)))]
        for seed in range(1, 2049):
            trial = catalog.create(json.dumps({"game_id": f"native_motion_seed_{key}", "first_player": 0,
                "seed": seed, "players": players, "config": {}}).encode())
            hands = [{row["n"] for row in json.loads(trial.observe(index))["state"]["players"][seat]["hand"]}
                     for index, seat in enumerate("AB")]
            if needed_a <= hands[0] and needed_b <= hands[1]:
                results[key] = seed
                break
        else:
            raise ValueError(f"No verified opening seed gives the registered {key} fixture its required cards")
    return results


class NativeCheckpointHistoryTests(unittest.TestCase):
    def test_recent_rewind_pages_are_descending_and_direct_lookup_ignores_page_boundaries(self):
        prefix = tuple(NativeBoundary(index, index, 1, "A", "precombat_main", "precombat_main", "priority", "A",
                                      f"{index:064x}") for index in range(123))
        for offset, expected in ((0, range(122, 62, -1)), (60, range(62, 2, -1)), (120, range(2, -1, -1))):
            with self.subTest(offset=offset):
                self.assertEqual(list(expected), [row["command"] for row in rewind_rows(prefix, offset)])
        self.assertEqual([], rewind_rows(prefix, 180))
        self.assertEqual([prefix[17].public_row()], rewind_rows(prefix, command=17))
        self.assertEqual([], rewind_rows(prefix, command=123))

    def test_active_index_and_historical_blob_are_independent_and_bound(self):
        with TemporaryDirectory() as temporary:
            source_dir = Path(temporary).resolve() / "current"
            source = NativeCheckpointPrefix(source_dir)
            prepared = NativeCheckpointPrefix(Path(temporary).resolve() / "prepared")
            data = {"game_id": "native_fixture", "catalog": "pinned", "revision": 3,
                    "timeline": None, "local_ai": ["B"], "policy_checkpoint": "paired"}
            original = json.dumps(data).encode()
            first = source.stage(original)
            later = source.stage(json.dumps({**data, "policy_checkpoint": "different"}).encode())
            self.assertNotEqual(first, later)
            self.assertEqual(first, source.stage(original))
            boundary = NativeBoundary(3, 3, 1, "A", "precombat_main", "precombat_main", "priority", "A", first)
            prefix = read_prefix([asdict(boundary)])
            self.assertNotIn("digest", prefix[0].public_row())
            with self.assertRaisesRegex(ValueError, "out of order"):
                read_prefix([asdict(boundary), asdict(boundary)])
            source.copy_prefix(prepared, prefix)
            archived = prepared.read(boundary)
            self.assertEqual(original, archived)
            at = {"game_id": "native_fixture", "catalog": "pinned", "revision": 3, "timeline": None}
            self.assertEqual(data, paired_checkpoint(archived, **at))
            with self.assertRaisesRegex(ValueError, "different history"):
                paired_checkpoint(archived, **{**at, "timeline": "a" * 32})
            recovery = {**data}
            recovery.pop("policy_checkpoint")
            with self.assertRaisesRegex(ValueError, "missing its Local AI companion"):
                paired_checkpoint(json.dumps(recovery).encode(), **at)
            slot = source_dir / "rewind-checkpoints" / (first + ".json")
            slot.write_bytes(archived + b" ")
            with self.assertRaisesRegex(ValueError, "checkpoint seal changed"):
                source.read(boundary)
            self.assertEqual(original, prepared.read(boundary))

    def test_priority_cas_may_share_a_rust_revision_across_distinct_timelines(self):
        rust_revision = f"{7:032x}"
        self.assertEqual(rust_revision, policy_wire_revision(None, rust_revision))
        parent = policy_wire_revision("a" * 32, rust_revision)
        child = policy_wire_revision("b" * 32, rust_revision)
        self.assertNotEqual(parent, child)
        self.assertEqual(rust_revision, scheduler_policy_revision("b" * 32, child))
        with self.assertRaisesRegex(ValueError, "timeline changed"):
            scheduler_policy_revision("b" * 32, parent)

    def _stage_chain(self, directory: Path, count: int, *, timeline: str | None = None,
                     game_id: str = "native_tape_fixture", catalog: str = "pinned",
                     start_revision: int = 0) -> tuple[TapeHead, dict[int, TapeHead], dict[str, object]]:
        tape = NativeRewindTape(directory, timeline)
        head = TapeHead()
        heads_by_rev: dict[int, TapeHead] = {start_revision: head}
        last_snapshot = b""
        last_companion = b"policy-0"
        for idx in range(count):
            rev = start_revision + idx
            turn = 1 + (rev // 16)
            active = "AB"[(turn - 1) % 2]
            snapshot = f"snap-{rev + 1}".encode("ascii")
            companion = f"policy-{rev + 1}".encode("ascii")
            snap_hash, comp_hash = checkpoint_hashes(snapshot, companion)
            step = AcceptedStep(
                boundary={
                    "revision": rev,
                    "turn": turn,
                    "phase": "precombat_main",
                    "step": "precombat_main",
                    "decision": "priority",
                    "active_seat": active,
                    "seat": active,
                    "decision_id": str(rev + 1),
                },
                revision=rev + 1,
                snapshot=snap_hash,
                companion=comp_hash,
                issued=f"issued-{rev}".encode("ascii"),
                client_receipt=None,
            )
            head = tape.stage(head, step.encode())
            heads_by_rev[rev + 1] = head
            last_snapshot = snapshot
            last_companion = companion
        record: dict[str, object] = {
            "game_id": game_id,
            "catalog": catalog,
            "revision": start_revision + count,
            "timeline": timeline,
            "local_ai": ["B"],
            "snapshot": b64encode(last_snapshot).decode("ascii"),
            "policy_checkpoint": b64encode(last_companion).decode("ascii"),
            "tape_head": asdict(head),
            "history": [],
        }
        return head, heads_by_rev, record

    def test_paging_spans_multiple_pages_without_gaps_or_digest_leaks(self):
        prefix = tuple(
            NativeBoundary(index, index, 1 + index // 16, "AB"[index % 2], "precombat_main",
                           "precombat_main", "priority", "AB"[index % 2], f"{index:064x}")
            for index in range(195)
        )
        seen: list[int] = []
        for offset in (0, 60, 120, 180):
            page = rewind_rows(prefix, offset)
            self.assertTrue(all("digest" not in row for row in page))
            seen.extend(row["command"] for row in page)
        self.assertEqual(list(range(194, -1, -1)), seen)
        self.assertEqual([], rewind_rows(prefix, 240))
        for target in (0, 59, 60, 120, 194):
            self.assertEqual([prefix[target].public_row()], rewind_rows(prefix, command=target))
        self.assertEqual([], rewind_rows(prefix, command=195))
        with self.assertRaisesRegex(ValueError, "Invalid native rewind offset"):
            rewind_rows(prefix, -1)
        with self.assertRaisesRegex(ValueError, "Invalid native rewind command"):
            rewind_rows(prefix, command=-1)

    def test_over_64_command_rewind_reconstructs_and_pages_boundaries(self):
        command_count = 75
        with TemporaryDirectory() as temporary:
            root = Path(temporary).resolve()
            match_dir = root / "match"
            match_dir.mkdir()
            head, heads_by_rev, record = self._stage_chain(match_dir, command_count)
            self.assertEqual(command_count, head.rows)
            (match_dir / SAVE_NAME).write_text(json.dumps(record), encoding="utf-8")

            index = NativeHistoryIndex(root)
            candidates = index.candidates("native_tape_fixture", match_dir, record)
            self.assertEqual(command_count, len(candidates))
            boundaries = tuple(row for _, row, _ in candidates)
            self.assertEqual(list(range(command_count)), [row.command for row in boundaries])
            self.assertTrue(boundaries[0].turn_start)
            self.assertTrue(boundaries[16].turn_start)
            self.assertFalse(boundaries[17].turn_start)
            self.assertTrue(boundaries[64].turn_start)

            # Page across >64 reconstructed boundaries.
            page0 = rewind_rows(boundaries, 0)
            page1 = rewind_rows(boundaries, 60)
            self.assertEqual(list(range(74, 14, -1)), [row["command"] for row in page0])
            self.assertEqual(list(range(14, -1, -1)), [row["command"] for row in page1])
            self.assertEqual([boundaries[65].public_row()], rewind_rows(boundaries, command=65))

            # Replay committed tape tail from an ancestor >64 steps earlier.
            tape = NativeRewindTape(match_dir, None)
            ancestor = heads_by_rev[5]
            replayed = list(tape.committed(head, ancestor))
            self.assertEqual(command_count - 5, len(replayed))
            self.assertEqual(5, replayed[0].ordinal)
            self.assertEqual(command_count - 1, replayed[-1].ordinal)

            # Persisted prefix accepts >64 strictly ordered rows and rejects regression.
            raw_prefix = [asdict(row) for row in boundaries]
            self.assertEqual(command_count, len(read_prefix(raw_prefix)))
            bad_prefix = list(raw_prefix)
            bad_prefix[70] = raw_prefix[69]
            with self.assertRaisesRegex(ValueError, "out of order"):
                read_prefix(bad_prefix)

    def test_private_event_redaction_for_spectator_and_eliminated_seats(self):
        hidden_card = {
            "id": "card-secret-1",
            "n": "Morph Creature",
            "name": "Morph Creature",
            "cid": "oracle-123",
            "printing": "set-1",
            "notes": ["secret"],
            "trace": ["hidden"],
            "ctl": "A",
            "owner": "A",
            "fd": 1,
        }
        placeholder_card = {
            "id": "card-unknown-2",
            "n": "?",
            "cid": "oracle-999",
            "ctl": "A",
            "owner": "A",
            "fd": 1,
            "foretold": True,
        }
        def build_state() -> dict[str, object]:
            return {
                "players": {
                    "A": {
                        "life": 35,
                        "hand": [{"id": "h-a1", "n": "Counterspell"}],
                        "bf": [dict(hidden_card)],
                        "exile": [dict(placeholder_card)],
                    },
                    "B": {
                        "life": 0,
                        "eliminated": True,
                        "hand": [],
                        "bf": [],
                    },
                },
                "stack": [{
                    "id": "stack-fd-1",
                    "ctl": "A",
                    "fd": 1,
                    "n": "Secret Morph Spell",
                    "cid": "oracle-456",
                    "printing": "set-2",
                    "notes": ["private"],
                    "trace": ["private"],
                }],
            }

        decision = {
            "id": "42",
            "actor": "A",
            "legal_actions": [{
                "action": "choose",
                "form": {
                    "fields": [{
                        "name": "target",
                        "control": "refs",
                        "options": [
                            {"value": "card-secret-1", "label": "Morph Creature"},
                            {"value": "card-unknown-2", "label": "Secret Foretold"},
                        ],
                    }],
                },
            }],
        }

        # Spectator sees no hands, no hidden identities, no stack secret, and no decision.
        spec_state, spec_hidden, spec_cards = _sanitize_observation_state(build_state(), None)
        self.assertNotIn("hand", spec_state["players"]["A"])
        self.assertNotIn("hand", spec_state["players"]["B"])
        self.assertIn("card-secret-1", spec_hidden)
        self.assertNotIn("cid", spec_state["players"]["A"]["exile"][0])
        for hidden_key in ("n", "name", "cid", "printing", "notes", "trace"):
            self.assertNotIn(hidden_key, spec_state["players"]["A"]["bf"][0])
            self.assertNotIn(hidden_key, spec_state["stack"][0])
        self.assertEqual("Face-down spell", spec_state["stack"][0]["label"])
        self.assertEqual("?", spec_state["players"]["A"]["exile"][0]["n"])
        self.assertIsNone(_sanitize_decision(json.loads(json.dumps(decision)), None, spec_hidden, spec_cards))

        # Eliminated seat B cannot inspect active seat A's hand, face-down cards, stack secret, or decision.
        elim_state, elim_hidden, elim_cards = _sanitize_observation_state(build_state(), "B")
        self.assertNotIn("hand", elim_state["players"]["A"])
        self.assertNotIn("hand", elim_state["players"]["B"])
        self.assertEqual({"card-secret-1", "card-unknown-2"}, elim_hidden)
        self.assertNotIn("n", elim_state["players"]["A"]["bf"][0])
        self.assertNotIn("cid", elim_state["players"]["A"]["exile"][0])
        self.assertEqual("Face-down spell", elim_state["stack"][0]["label"])
        self.assertIsNone(_sanitize_decision(json.loads(json.dumps(decision)), "B", elim_hidden, elim_cards))

        # Active controller A keeps its own face-down card identity, but "?" placeholder stays redacted.
        pilot_state, pilot_hidden, pilot_cards = _sanitize_observation_state(build_state(), "A")
        self.assertIn("hand", pilot_state["players"]["A"])
        self.assertEqual("Morph Creature", pilot_state["players"]["A"]["bf"][0]["n"])
        self.assertEqual({"card-unknown-2"}, pilot_hidden)
        sanitized_decision = _sanitize_decision(json.loads(json.dumps(decision)), "A", pilot_hidden, pilot_cards)
        self.assertIsNotNone(sanitized_decision)
        labels = {opt["value"]: opt["label"]
                  for opt in sanitized_decision["legal_actions"][0]["form"]["fields"][0]["options"]}
        self.assertEqual("Morph Creature", labels["card-secret-1"])
        self.assertEqual("Foretold card", labels["card-unknown-2"])
        redacted_card, was_redacted = _redact_face_down_card(dict(placeholder_card), "A")
        self.assertTrue(was_redacted)
        self.assertEqual("?", redacted_card["n"])

    def test_cold_reopen_verifies_hashes_offsets_trailing_bytes_and_ancestry(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary).resolve()
            match_dir = root / "match"
            match_dir.mkdir()
            head, _, record = self._stage_chain(match_dir, 12)
            tape_path = match_dir / "rewind-tape.jsonl"

            # Unpublished bytes appended after head.extent simulate an interrupted write.
            original_bytes = tape_path.read_bytes()
            tape_path.write_bytes(original_bytes + b'{"incomplete":true}\n')
            cold_tape = NativeRewindTape(match_dir, None)
            self.assertEqual(12, len(list(cold_tape.committed(head))))

            # Next stage truncates the unpublished tail cleanly.
            next_head = cold_tape.stage(head, b"unpublished-tail-reset")
            self.assertEqual(13, next_head.rows)
            self.assertEqual(head.extent, next_head.tail_offset)

            # Restore clean 12-row tape to test hash and offset tamper detection.
            tape_path.write_bytes(original_bytes)
            index = NativeHistoryIndex(root)
            self.assertEqual(12, len(index.candidates("native_tape_fixture", match_dir, record)))

            # Wrong tail_digest fails cold verification.
            bad_digest_record = {**record, "tape_head": asdict(TapeHead(head.rows, head.extent, head.tail_offset, "f" * 64))}
            with self.assertRaisesRegex(ValueError, "head changed"):
                list(index.sources("native_tape_fixture", match_dir, bad_digest_record))

            # Wrong tail_offset fails cold verification.
            bad_offset_record = {**record, "tape_head": asdict(TapeHead(head.rows, head.extent, head.tail_offset + 1, head.tail_digest))}
            with self.assertRaisesRegex(ValueError, "different scope|Incomplete|head changed|Extra data"):
                list(index.sources("native_tape_fixture", match_dir, bad_offset_record))

            # Mismatched snapshot hash against committed tail fails verification.
            bad_snap_record = {**record, "snapshot": b64encode(b"wrong-snapshot").decode("ascii")}
            with self.assertRaisesRegex(ValueError, "does not verify the current saved boundary"):
                list(index.sources("native_tape_fixture", match_dir, bad_snap_record))

            # Truncated tape below head.extent fails cold verification.
            tape_path.write_bytes(original_bytes[:head.extent - 5])
            with self.assertRaisesRegex(ValueError, "truncated"):
                list(index.sources("native_tape_fixture", match_dir, record))

            # Byte flip inside committed tape fails cold verification.
            corrupted = bytearray(original_bytes)
            corrupted[10] ^= 0x01
            tape_path.write_bytes(bytes(corrupted))
            with self.assertRaises((ValueError, json.JSONDecodeError)):
                list(index.sources("native_tape_fixture", match_dir, record))

            # Ancestor record_sha256 mismatch fails cold ancestry verification.
            tape_path.write_bytes(original_bytes)
            proposal = "a" * 32
            ancestor_dir = root / ".rewinds" / "native_tape_fixture" / proposal / "original"
            ancestor_dir.mkdir(parents=True)
            ancestor_bytes = json.dumps({
                "game_id": "native_tape_fixture", "catalog": "pinned", "revision": 5, "timeline": None, "history": [],
            }).encode("utf-8")
            (ancestor_dir / SAVE_NAME).write_bytes(ancestor_bytes)
            valid_parent = {
                **record,
                "history_parent": {
                    "archive": proposal, "before_revision": 5, "record_sha256": sha256(ancestor_bytes).hexdigest(),
                },
            }
            self.assertEqual(2, len(list(index.sources("native_tape_fixture", match_dir, valid_parent))))
            (ancestor_dir / SAVE_NAME).write_bytes(ancestor_bytes + b" ")
            with self.assertRaisesRegex(ValueError, "ancestor bytes changed"):
                list(index.sources("native_tape_fixture", match_dir, valid_parent))


@unittest.skipUnless(NATIVE_APP_INPUTS, "requires the native-game extension, approved pack and its pinned card database")
class NativePrivateApplicationTests(NativeApplicationFixture, unittest.TestCase):
    def test_original_powder_crew_starts_an_ordinary_native_human_local_ai_match(self):
        self.assertEqual(["The Powder Crew"], [deck["name"] for deck in self.contents["decks"]])
        self.assertEqual(99, sum(entry["quantity"] for entry in self.contents["decks"][0]["main"]))
        with TestClient(create_app(self.settings)) as client:
            host = self.guest(client, "Powder Crew pilot")
            spectator = self.guest(client, "Powder Crew observer")
            created = client.post("/api/v1/rooms", headers=host, json={"seed": 13, "player_count": 2, "visibility": "public"})
            self.assertEqual(201, created.status_code, created.text)
            room, invite = created.json()["room"]["room_id"], created.json()["invite_code"]
            self.register_deck(client, room, host, 0)
            assigned = client.put(f"/api/v1/rooms/{room}/local-ai-seats/B", headers=host, json=self.deck(0))
            self.assertEqual(200, assigned.status_code, assigned.text)
            started = client.post(f"/api/v1/rooms/{room}/start", headers=host,
                                  json={"backend": "native", "first_player": "B"})
            self.assertEqual(200, started.status_code, started.text)
            game = started.json()["game_id"]
            self.assertTrue(game.startswith("native_"))
            watched = client.post("/api/v1/rooms/watch", headers=spectator, json={"invite_code": invite})
            self.assertEqual(200, watched.status_code, watched.text)
            held = self.wait_for_packet(client, game, host, lambda packet: packet["view_revision"] > 0 and packet["decision"] is not None)
            self.assertEqual("pilot:A", held["principal"])
            self.assertEqual("B", held["state"]["turn"]["active"])
            self.assertEqual(7, len(held["state"]["players"]["A"]["hand"]))
            self.assertNotIn("hand", held["state"]["players"]["B"])
        with TestClient(create_app(self.settings)) as client:
            reopened = self.observe(client, game, host)
            self.assertEqual(held["decision"]["id"], reopened["decision"]["id"])
            self.assertNotEqual(held["decision"]["cap"], reopened["decision"]["cap"])
            public = self.observe(client, game, spectator)
            self.assertIsNone(public["decision"])
            self.assertTrue(all("hand" not in row for row in public["state"]["players"].values()))
            accepted = self.submit(client, game, host, self.action(reopened, game, "keep", "powder-crew-original-keep"))
            self.assertTrue(accepted["ok"], accepted)

    @unittest.skipUnless(os.environ.get("NP_NATIVE_CONSTRUCTED_PACK_V5"), "requires the separately verified private Constructed City artifact")
    def test_private_registered_city_local_adapter_preserves_held_ordinary_choice(self):
        raw = Path(os.environ["NP_NATIVE_CONSTRUCTED_PACK_V5"]).read_bytes()
        pack = json.loads(raw)
        catalog = native.NativeGameCatalog(raw)
        self.assertEqual((5, "commander_review"), (catalog.schema_version(), catalog.profile()))
        rows = {row["name"]: row for row in pack["registered_decks"]}
        self.assertEqual({"City and Forests", "Islands"}, set(rows))
        setup = {"game_id": "native-private-registered-city", "seed": 361002, "first_player": 0,
                 "config": {"format": "constructed", "starting_life": 20}, "players": [
                     {"label": label, "registration_id": rows[name]["id"]}
                     for label, name in (("A", "City and Forests"), ("B", "Islands"))
                 ]}
        other = {**setup, "players": [{"label": "A", "registration_id": "unverified-registration"}, setup["players"][1]]}
        with self.assertRaises(RuntimeError):
            catalog._create_registered(json.dumps(other).encode())
        with self.assertRaises(RuntimeError):
            catalog._create_registered(json.dumps({**setup, "config": {**setup["config"], "format": "traditional"}}).encode())
        match = catalog._create_registered(json.dumps(setup).encode())

        def observe(seat=None):
            return json.loads(match.observe(seat))

        def command(packet, kind, label=None, option=None):
            decision = packet["decision"]
            action = next(row for row in decision["legal_actions"]
                          if row["action"] == kind and (label is None or row["label"] == label))
            choices = {}
            if option is not None:
                field, value = next((field, choice["value"]) for field in action["form"]["fields"]
                                    for choice in field.get("options", []) if choice["label"] == option)
                choices[field["name"]] = [value]
            return {"expected_revision": packet["state"]["rev"], "decision_id": int(decision["id"]),
                    "offer_id": int(action["id"]), "choices": choices}

        def submit(seat, request):
            result = json.loads(match.submit(seat, json.dumps(request).encode()))
            self.assertTrue(result["ok"], result)

        opening = observe()
        for label in "AB":
            row = opening["state"]["players"][label]
            self.assertEqual((20, 7, 53, []), (row["life"], row["hand_n"], row["lib_n"], row["cmd"]))
        for actor in (0, 1):
            submit(actor, command(observe(actor), "keep"))
        verified_first_main = False
        for _ in range(512):
            own = observe(0)
            turn = own["state"]["turn"]
            if turn["phase"] == "precombat_main" and turn["active"] == "A" and own["decision"]:
                if turn["number"] == 1 and not verified_first_main:
                    self.assertEqual(7, own["state"]["players"]["A"]["hand_n"])
                    verified_first_main = True
                if any(row["n"] == "City of Brass" for row in own["state"]["players"]["A"]["hand"]):
                    break
            actor = 0 if own["decision"] else 1
            pending = own if actor == 0 else observe(1)
            offers = pending["decision"]["legal_actions"]
            basic = next((offer for offer in offers if offer["action"] == "play_land"
                          and offer["label"] in {"Play Forest", "Play Island"}), None)
            if basic is not None:
                submit(actor, command(pending, "play_land", basic["label"]))
            elif pending["state"]["turn"]["step"] == "cleanup" and any(row["action"] == "choose" for row in offers):
                [field] = next(row for row in offers if row["action"] == "choose")["form"]["fields"]
                self.assertEqual(("refs", field["maximum"]), (field["control"], field["minimum"]))
                eligible = [option["value"] for option in field["options"] if option["label"] in {"Forest", "Island"}]
                count = field["minimum"]
                self.assertGreaterEqual(len(eligible), count)
                reply = command(pending, "choose")
                reply["choices"] = {field["name"]: eligible[:count]}
                submit(actor, reply)
            else:
                kind = next((kind for kind in ("pass", "attack", "block") if any(row["action"] == kind for row in offers)), None)
                self.assertIsNotNone(kind, offers)
                submit(actor, command(pending, kind))
        else:
            self.fail("The registered City setup did not reach its real play offer")
        self.assertTrue(verified_first_main)
        submit(0, command(observe(0), "play_land", "Play City of Brass"))
        take_mana = command(observe(0), "activate", "Activate City of Brass", "Produce Blue mana")
        rejected = json.loads(match.submit(1, json.dumps(take_mana).encode()))
        self.assertFalse(rejected["ok"], rejected)
        submit(0, take_mana)
        held = observe(0)
        self.assertEqual({"U": 1}, held["state"]["players"]["A"]["mana"])
        self.assertEqual(20, held["state"]["players"]["A"]["life"])
        [trigger] = held["state"]["stack"]
        self.assertEqual("triggered_ability", trigger["kind"])
        match = catalog.restore(match._snapshot())
        self.assertEqual(held["decision"], observe(0)["decision"])
        self.assertIsNone(observe(1)["decision"])
        for actor in (0, 1):
            submit(actor, command(observe(actor), "pass"))
        public = observe()
        self.assertEqual(19, public["state"]["players"]["A"]["life"])
        self.assertFalse(public["state"]["stack"])
        activity = json.loads(match.activity(None, held["state"]["event"], 100, False))
        self.assertTrue(any(row["code"] == "damage.dealt" and row["actor"] == "A" for row in activity["events"]))

    def test_native_rewind_reopens_a_paired_boundary_with_two_humans_and_two_local_ai(self):
        with TestClient(create_app(self.settings)) as client:
            a, b, observer = [self.guest(client, label) for label in ("Rewind host", "Voter", "Watcher")]
            created = client.post("/api/v1/rooms", headers=a, json={"seed": 13, "player_count": 4, "visibility": "public"})
            self.assertEqual(201, created.status_code, created.text)
            room, invite = created.json()["room"]["room_id"], created.json()["invite_code"]
            joined = client.post("/api/v1/rooms/join", headers=b, json={"invite_code": invite, "seat": "B"})
            self.assertEqual(200, joined.status_code, joined.text)
            for seat in "CD":
                assigned = client.put(f"/api/v1/rooms/{room}/local-ai-seats/{seat}", headers=a, json=self.deck(1))
                self.assertEqual(200, assigned.status_code, assigned.text)
            self.register_deck(client, room, a, 0)
            self.register_deck(client, room, b, 1)
            game = self.start(client, room, a, priority=True)
            path = f"/api/v1/games/{game}"
            watched = client.post("/api/v1/rooms/watch", headers=observer, json={"invite_code": invite})
            self.assertEqual(200, watched.status_code, watched.text)
            holds = client.get(path + "/priority-holds", headers=a).json()["policy"]
            for index, auth in enumerate((a, b)):
                opening = self.observe(client, game, auth)
                self.assertTrue(self.submit(client, game, auth, self.action(opening, game, "keep", f"rewind-{index}"))["ok"])
            boundary = self.wait_for_packet(client, game, a, lambda packet: (
                packet["view_revision"] >= 4 and packet["decision"] is not None
            ))
            stopped = client.post(path + "/stop", headers=a, json={"reason": "Retain the older paired position"})
            self.assertEqual("paused", stopped.json()["game"]["status"])
            options = client.get(path + "/rewind", headers=a)
            self.assertEqual(200, options.status_code, options.text)
            self.assertEqual(["A", "B"], [row["seat"] for row in options.json()["voters"]])
            target = next(row for row in options.json()["targets"] if 3 <= row["revision"] < boundary["view_revision"])
            requested = client.post(path + "/rewind", headers=a, json={
                "revision": boundary["view_revision"], "command": target["command"],
            })
            self.assertEqual(200, requested.status_code, requested.text)
            proposal = requested.json()["proposal"]
            self.assertEqual("pending", proposal["status"])
            self.assertNotIn("_electorate", proposal)
            vote = {"proposal_id": proposal["id"], "approve": True}
            self.assertEqual(403, client.post(path + "/rewind/vote", headers=observer, json=vote).status_code)
            voted = client.post(path + "/rewind/vote", headers=b, json=vote)
            self.assertEqual(200, voted.status_code, voted.text)
            until = monotonic() + 12
            while True:
                restored = client.get(path + "/state?full=true", headers=a).json()
                if restored["game"]["rewind"]["status"] in {"complete", "failed"} or monotonic() >= until:
                    break
                sleep(0.05)
            self.assertEqual("complete", restored["game"]["rewind"]["status"], restored["game"])
            self.assertEqual("paused", restored["game"]["status"])
            self.assertEqual(proposal["id"], restored["game"]["timeline_id"])
            self.assertEqual(target["revision"], restored["packet"]["view_revision"])
            self.assertFalse(restored["game"]["native_pilot_recovery_required"])
            stale_edit = {"steps": [], "preserve_empty": True, "policy": {
                "version": 1, "expected_revision": holds["revision"], "request_id": "7" * 32,
            }}
            self.assertEqual(409, client.put(path + "/priority-holds", headers=a, json=stale_edit).status_code)
            self.assertEqual(409, client.put(path + "/priority-holds", headers=a,
                                             json={"steps": [], "preserve_empty": True}).status_code)

        with TestClient(create_app(self.settings)) as client:
            reopened = client.get(path + "/state?full=true", headers=observer).json()
            self.assertEqual(proposal["id"], reopened["game"]["timeline_id"])
            self.assertEqual(target["revision"], reopened["packet"]["view_revision"])
            self.assertEqual("spectator", reopened["packet"]["principal"])
            self.assertTrue(all("hand" not in row for row in reopened["packet"]["state"]["players"].values()))
            resumed = client.post(path + "/resume", headers=a, json={})
            self.assertEqual("active", resumed.json()["game"]["status"])
            self.wait_for_packet(client, game, a, lambda packet: packet["view_revision"] > target["revision"])

    def open_private_duel(self, client, spell, basic, deck_index):
        if self.contents.get("schema_version", 1) < 4:
            self.skipTest("requires the separately sealed V4 private-choice pack")
        seed = library_setup_seed(self.catalog, self.contents, spell, basic, deck_index)
        a, b, observer = [self.guest(client, label) for label in ("Library pilot", "Other pilot", "Observer")]
        room = self.room(client, [a, b], seed)
        for auth, deck in ((a, self.deck(deck_index, spell, replace_basic=basic)), (b, self.deck(1 - deck_index))):
            response = client.put(f"/api/v1/rooms/{room}/deck", headers=auth, json=deck)
            self.assertEqual(200, response.status_code, response.text)
        watched = client.post("/api/v1/rooms/watch", headers=observer, json={"invite_code": self.invite})
        self.assertEqual(200, watched.status_code, watched.text)
        game = self.start(client, room, a)
        self.first_main(client, game, a, b)
        return game, a, b, observer

    def first_main(self, client, game, a, b):
        for index in range(18):
            packet = self.observe(client, game, a)
            if packet["state"]["turn"]["phase"] == "precombat_main":
                return
            for auth in (a, b):
                packet = self.observe(client, game, auth)
                if packet["decision"] and packet["state"]["turn"]["phase"] != "precombat_main":
                    kind = "keep" if packet["decision"]["kind"] == "mulligan.declare" else "pass"
                    self.assertTrue(self.submit(client, game, auth,
                        self.action(packet, game, kind, f"library-open-{index}-{packet['principal']}"))["ok"])
        self.fail("App did not reach the starting pilot's first main phase")

    def test_breeding_pool_entry_choice_pauses_before_public_arrival(self):
        if self.contents.get("schema_version", 1) < 5:
            self.skipTest("requires the verified V5 land-entry pack")
        names = {row["name"]: row["id"] for row in self.contents["cards"]}
        commander = "Tatyova, Benthic Druid"
        city = "Breeding Pool"
        a_library = [names["Forest"]] * 98 + [names[city]]
        opponent = self.contents["decks"][1]
        players = [{"label": "A", "commanders": [names[commander]], "library": a_library},
                   {"label": "B", "commanders": [opponent["commander"]], "library": [
                       item["card"] for item in opponent["main"] for _ in range(item["quantity"])
                   ]}]
        for seed in range(1, 128):
            trial = self.catalog.create(json.dumps({"game_id": "native_entry_seed", "seed": seed,
                "first_player": 0, "players": players, "config": {}}).encode())
            if city in {card["n"] for card in json.loads(trial.observe(0))["state"]["players"]["A"]["hand"]}:
                break
        else:
            self.fail("No bounded real opening presents Breeding Pool")
        for pay in (True, False):
            with self.subTest(pay=pay), TestClient(create_app(self.settings)) as client:
                a, b, observer = [self.guest(client, label) for label in ("Land pilot", "Other pilot", "Watcher")]
                room = self.room(client, [a, b], seed)
                response = client.put(f"/api/v1/rooms/{room}/deck", headers=a, json={
                    "name": "Reviewed entry fixture", "commander": commander,
                    "decklist": f"Commander:\n1 {commander}\n\nMainboard:\n98 Forest\n1 {city}",
                })
                self.assertEqual(200, response.status_code, response.text)
                watched = client.post("/api/v1/rooms/watch", headers=observer, json={"invite_code": self.invite})
                self.assertEqual(200, watched.status_code, watched.text)
                game = self.start(client, room, a)
                self.first_main(client, game, a, b)
                land = self.action(self.observe(client, game, a), game, "play_land", "breeding-announcement", prefix=f"Play {city}")
                self.assertTrue(self.submit(client, game, a, land)["ok"])
                held = self.observe(client, game, a)
                self.assertFalse(held["state"]["players"]["A"]["bf"])
                self.assertEqual(40, held["state"]["players"]["A"]["life"])
                [offer] = held["decision"]["legal_actions"]
                [field] = offer["form"]["fields"]
                self.assertEqual({"Pay 2 life", "Enter tapped"}, {option["label"] for option in field["options"]})
                label = "Pay 2 life" if pay else "Enter tapped"
                value = next(option["value"] for option in field["options"] if option["label"] == label)
                choices = {field["name"]: [value]}
                old = self.action(held, game, "choose", "breeding-old-answer", choices=choices)
                for outsider in (b, observer):
                    scoped = self.observe(client, game, outsider)
                    self.assertIsNone(scoped["decision"])
                    self.assertFalse(scoped["state"]["players"]["A"]["bf"])
                self.assertEqual("unauthorized_capability", self.submit(client, game, b, old)["code"])

            with self.subTest(pay=pay, reopens=True), TestClient(create_app(self.settings)) as client:
                reopened = self.observe(client, game, a)
                self.assertEqual(held["decision"]["id"], reopened["decision"]["id"])
                self.assertEqual("unauthorized_capability", self.submit(client, game, a, old)["code"])
                current = self.action(reopened, game, "choose", "breeding-current-answer", choices=choices)
                self.assertTrue(self.submit(client, game, a, current)["ok"])
                public = self.observe(client, game, observer)["state"]["players"]["A"]
                [permanent] = public["bf"]
                self.assertEqual((city, 0 if pay else 1), (permanent["n"], permanent["tap"]))
                self.assertEqual(38 if pay else 40, public["life"])

    def pass_private_spell(self, client, game, a, b):
        for index, auth in enumerate((a, b)):
            packet = self.observe(client, game, auth)
            self.assertTrue(self.submit(client, game, auth, self.action(packet, game, "pass", f"library-pass-{index}"))["ok"])

    def test_paid_opt_private_scry_reconnects_and_draws_the_selected_top(self):
        with TestClient(create_app(self.settings)) as client:
            game, a, b, observer = self.open_private_duel(client, "Opt", "Island", 1)
            for kind, label in (("play_land", "Play Island"), ("activate", "Activate Island"), ("cast", "Cast Opt")):
                packet = self.observe(client, game, a)
                self.assertTrue(self.submit(client, game, a, self.action(packet, game, kind, f"scry-{kind}", prefix=label))["ok"])
            self.pass_private_spell(client, game, a, b)
            pending = self.observe(client, game, a)
            decision = pending["decision"]
            self.assertEqual("scry", decision["ctx"]["operation"])
            [preview] = decision["ctx"]["preview_cards"]
            self.assertEqual("A", preview["artwork_seat"])
            self.assertEqual(preview["n"], pending["state"]["players"]["A"]["known_top"][0]["n"])
            [offer] = decision["legal_actions"]
            self.assertEqual("ordered_partition", offer["form"]["fields"][0]["control"])
            for auth in (b, observer):
                foreign = self.observe(client, game, auth)
                self.assertIsNone(foreign["decision"])
                self.assertNotIn("known_top", foreign["state"]["players"]["A"])
                activity = client.get(f"/api/v1/games/{game}/events", headers=auth)
                self.assertEqual(200, activity.status_code, activity.text)
                self.assertNotIn(preview["id"], activity.text)
            cookie = COOKIE_NAME + "=" + a["Authorization"].removeprefix("Bearer ")
            with client.websocket_connect(f"/api/v1/games/{game}/stream", headers={"cookie": cookie}) as stream:
                self.assertEqual(decision, stream.receive_json()["packet"]["decision"])
            answer = {"cards": {"top": [preview["id"]], "bottom": []}}
            old = self.action(pending, game, "choose", "old-scry-reply", choices=answer)
            self.assertEqual("unauthorized_capability", self.submit(client, game, b, old)["code"])
            stopped = client.post(f"/api/v1/games/{game}/stop", headers=a, json={"reason": "Verify private scry restart"})
            self.assertEqual("paused", stopped.json()["game"]["status"])

        with TestClient(create_app(self.settings)) as client:
            resumed = client.post(f"/api/v1/games/{game}/resume", headers=a, json={})
            self.assertEqual("active", resumed.json()["game"]["status"])
            reopened = self.observe(client, game, a)
            self.assertEqual(decision["id"], reopened["decision"]["id"])
            self.assertEqual([preview], reopened["decision"]["ctx"]["preview_cards"])
            self.assertEqual(preview["n"], reopened["state"]["players"]["A"]["known_top"][0]["n"])
            self.assertEqual("unauthorized_capability", self.submit(client, game, a, old)["code"])
            duplicate = self.action(reopened, game, "choose", "invalid-scry-partition", choices={
                "cards": {"top": [preview["id"]], "bottom": [preview["id"]]},
            })
            rejected = self.submit(client, game, a, duplicate)
            self.assertEqual("invalid_choices", rejected["code"])
            self.assertEqual(reopened["view_revision"], rejected["state_revision"])
            accepted = self.submit(client, game, a, self.action(reopened, game, "choose", "scry-top", choices=answer))
            self.assertTrue(accepted["ok"], accepted)
            final = self.observe(client, game, a)
            original_ids = {row["id"] for row in reopened["state"]["players"]["A"]["hand"]}
            drawn = [row["n"] for row in final["state"]["players"]["A"]["hand"] if row["id"] not in original_ids]
            self.assertEqual([preview["n"]], drawn)
            self.assertNotIn("hand", self.observe(client, game, observer)["state"]["players"]["A"])

    def test_real_ponder_private_order_reopens_then_offers_separate_shuffle_consent(self):
        if self.contents.get("schema_version", 1) < 5:
            self.skipTest("requires the verified V5 private-selection pack")
        with TestClient(create_app(self.settings)) as client:
            game, a, b, observer = self.open_private_duel(client, "Ponder", "Island", 1)
            for kind, label in (("play_land", "Play Island"), ("activate", "Activate Island"), ("cast", "Cast Ponder")):
                packet = self.observe(client, game, a)
                self.assertTrue(self.submit(client, game, a, self.action(packet, game, kind, f"ponder-{kind}", prefix=label))["ok"])
            self.pass_private_spell(client, game, a, b)
            held = self.observe(client, game, a)
            decision = held["decision"]
            self.assertEqual("private_selection", decision["ctx"]["operation"])
            cards = decision["ctx"]["preview_cards"]
            self.assertEqual(3, len(cards))
            [field] = decision["legal_actions"][0]["form"]["fields"]
            self.assertEqual(("selection_cards", True, 3, 3), (field["name"], field["ordered"], field["minimum"], field["maximum"]))
            wanted = [row["id"] for row in reversed(cards)]
            old = self.action(held, game, "choose", "ponder-old-scope", choices={"selection_cards": wanted})
            self.assertEqual("unauthorized_capability", self.submit(client, game, b, old)["code"])
            self.assertIsNone(self.observe(client, game, observer)["decision"])

        with TestClient(create_app(self.settings)) as client:
            current = self.observe(client, game, a)
            self.assertEqual(decision["id"], current["decision"]["id"])
            self.assertEqual(cards, current["decision"]["ctx"]["preview_cards"])
            self.assertEqual("unauthorized_capability", self.submit(client, game, a, old)["code"])
            before = {row["id"] for row in current["state"]["players"]["A"]["hand"]}
            accepted = self.submit(client, game, a, self.action(current, game, "choose", "ponder-order", choices={"selection_cards": wanted}))
            self.assertTrue(accepted["ok"], accepted)
            asking = self.observe(client, game, a)
            self.assertNotEqual(decision["id"], asking["decision"]["id"])
            self.assertNotIn("preview_cards", asking["decision"]["ctx"])
            [option_field] = asking["decision"]["legal_actions"][0]["form"]["fields"]
            decline = next(option["value"] for option in option_field["options"] if option["label"] == "Decline")
            self.assertTrue(self.submit(client, game, a, self.action(asking, game, "choose", "ponder-decline-shuffle",
                choices={option_field["name"]: [decline]}))["ok"])
            hand = self.observe(client, game, a)["state"]["players"]["A"]["hand"]
            self.assertEqual([cards[-1]["n"]], [row["n"] for row in hand if row["id"] not in before])
            other = self.observe(client, game, observer)
            self.assertNotIn("hand", other["state"]["players"]["A"])


    def test_private_basic_land_search_can_commit_a_tapped_land_or_fail_to_find(self):
        for choose in (True, False):
            with self.subTest(choose=choose), TestClient(create_app(self.settings)) as client:
                game, a, b, observer = self.open_private_duel(client, "Evolving Wilds", "Mountain", 0)
                for kind, label in (("play_land", "Play Evolving Wilds"), ("activate", "Activate Evolving Wilds")):
                    packet = self.observe(client, game, a)
                    self.assertTrue(self.submit(client, game, a,
                        self.action(packet, game, kind, f"wilds-{kind}", prefix=label))["ok"])
                self.assertIn("Evolving Wilds", [row["n"] for row in self.observe(client, game, b)["state"]["players"]["A"]["gy"]])
                self.pass_private_spell(client, game, a, b)
                pending = self.observe(client, game, a)
                decision = pending["decision"]
                self.assertEqual("semantic.search", decision["kind"])
                previews = decision["ctx"]["preview_cards"]
                self.assertTrue(previews)
                self.assertTrue(all(row["artwork_seat"] == "A" for row in previews))
                [field] = decision["legal_actions"][0]["form"]["fields"]
                self.assertEqual(("search_cards", 0, 1), (field["name"], field["minimum"], field["maximum"]))
                for auth in (b, observer):
                    foreign = self.observe(client, game, auth)
                    self.assertIsNone(foreign["decision"])
                    self.assertNotIn("known_top", foreign["state"]["players"]["A"])
                invalid = self.action(pending, game, "choose", "bad-library-alias", choices={"search_cards": ["library-unissued"]})
                self.assertEqual("invalid_choices", self.submit(client, game, a, invalid)["code"])
                first = pending["state"]["players"]["A"]["lib_n"]
                chosen = previews[0]
                order = {"search_cards": [chosen["id"]] if choose else []}
                answer = self.action(pending, game, "choose", "pick-basic-land", choices=order)
                self.assertTrue(self.submit(client, game, a, answer)["ok"])
                board = self.observe(client, game, observer)["state"]["players"]["A"]
                self.assertEqual(first - int(choose), board["lib_n"])
                self.assertEqual([chosen["n"]] if choose else [], [row["n"] for row in board["bf"]])
                if choose:
                    self.assertEqual(1, board["bf"][0]["tap"])
                public = client.get(f"/api/v1/games/{game}/events", headers=observer)
                self.assertEqual(200, public.status_code, public.text)
                self.assertNotIn(chosen["id"], public.text)
