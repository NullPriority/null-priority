"""Table emotes use current human seats and stay outside the Game Record."""

from contextlib import asynccontextmanager
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

from common import ROOT
from quorune import CardDatabase, CommanderSession, GameConfig, GameManager, GameService, deck_list_fingerprint
from quorune.deck import DeckDefinition, DeckEntry
from quorune.record import authoritative_state_hash, replay_record
from scripts.build_test_database import build_fixture_database
from server.account_identities import issue_linked_session
from server.account_routes import register_account_routes
from server.request_auth import COOKIE_NAME, CSRF_COOKIE_NAME, PrivateResponseHeaders
from server.spectator_admission import initialize_spectator_admission
from server.store import ServerStore
from server.table_emotes import CodexTableTalk, _TableEmotes, register_table_emote_routes


CSRF = {"X-CSRF-Token": "emote-csrf"}
UNAVAILABLE = {"available": False, "can_send": False, "emotes": []}


class _ActorProbe:
    def __init__(self):
        self.status = "active"
        self.defeated = set()
        self.observations = []
        self.dropped = []
        self.before_return = None

    async def observe(self, principal, *, cursor_key, include_lifecycle, full=False):
        self.observations.append((principal, cursor_key, include_lifecycle))
        if self.before_return is not None:
            self.before_return()
        return {
            "packet": {
                "principal": "spectator" if principal in self.defeated else principal,
                "private": "fixture-private-actor-state",
                "state": {"players": {seat: {"in": 1} for seat in "ABCD"}},
            },
            "lifecycle": {"status": self.status},
        }

    async def drop_projection_cursor(self, cursor_key):
        self.dropped.append(cursor_key)


class TableEmoteTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.store = ServerStore(self.root / "emotes.sqlite3")
        with self.store._connection(write=True) as connection:
            initialize_spectator_admission(connection)
        self.now = 100
        self.probe = _ActorProbe()
        self.manager = SimpleNamespace(get=lambda _game: self.probe)
        self.deck = DeckDefinition(
            "Emote fixture deck", [DeckEntry("Generic Bound Commander", 1, "commander"),
                                  DeckEntry("Generic Bound Plains", 99)], ["Generic Bound Commander"],
        )

    def guest(self, name="Same displayed name"):
        guest, token = self.store.create_guest(name)
        return guest["guest_id"], token

    @staticmethod
    def auth(guest):
        return {"Authorization": f"Bearer {guest[1]}"}

    @staticmethod
    def path(game):
        return f"/api/v1/games/{game}/emotes"

    def game(self, game_id, owner, *, other_seats=(), observers=(), save_record=lambda: None, record_path="fixture"):
        room, invite = self.store.create_room(owner[0], seed=19, player_count=len(other_seats) + 1, visibility="public")
        room_id = room["room_id"]
        for seat, guest in zip("BCD", other_seats, strict=False):
            self.store.join_room(guest[0], invite_code=invite, seat=seat)
        for viewer in observers:
            self.store.join_spectator(viewer[0], invite_code=invite)
        for participant in (owner, *other_seats):
            with patch("server.store.programs_ready", return_value=True):
                self.store.save_deck(participant[0], room_id, self.deck, fingerprint=deck_list_fingerprint(self.deck), preflight={})
        start = self.store.start_spec(room_id, owner[0])
        self.store.commit_started_game(
            room_id, game_id, record_path, 0, expected_roster=start.roster, save_record=save_record,
        )
        return room_id

    def app(self, *, policy=None, lifespan=None):
        app = FastAPI(lifespan=lifespan)
        app.state.runtime = SimpleNamespace(store=self.store, manager=self.manager)
        app.add_middleware(PrivateResponseHeaders)
        register_table_emote_routes(app, can_receive_live_emotes=policy, clock=lambda: self.now)
        return app

    def test_default_membership_and_exact_human_seat_are_required(self):
        host, system, codex, pilot, observer, outsider = (self.guest() for _ in range(6))
        game = "a" * 32
        room = self.game(game, host, other_seats=(system, codex, pilot), observers=(observer,))
        with self.store._connection(write=True) as connection:
            connection.execute("UPDATE guest_sessions SET is_system_account=1 WHERE guest_id=?", (system[0],))
            connection.execute(
                """INSERT INTO room_codex_seats(room_id, seat, model, reasoning_effort, ultrafast, call_limit, instructions)
                   VALUES (?, 'C', 'fixture', 'medium', 0, 1, '')""",
                (room,),
            )
        url = self.path(game)
        app = self.app()
        with TestClient(app) as client:
            self.assertEqual(401, client.get(url).status_code)
            for viewer in (system, codex, pilot, observer, outsider):
                with self.subTest(viewer=viewer[0]):
                    read = client.get(url, headers=self.auth(viewer))
                    if viewer == outsider:
                        self.assertEqual(403, read.status_code)
                    elif viewer == observer:
                        self.assertEqual(UNAVAILABLE, read.json())
                    else:
                        self.assertEqual(viewer == pilot, read.json()["can_send"])
                    expected = 201 if viewer == pilot else 403
                    self.assertEqual(expected, client.post(url, headers=self.auth(viewer), json={"preset": "hello"}).status_code)
            for bad in ({"preset": "free text"}, {"preset": "thanks", "seat": "B"}, {"preset": True}, {}):
                self.assertEqual(422, client.post(url, headers=self.auth(host), json=bad).status_code)
        with TestClient(app, cookies={COOKIE_NAME: host[1], CSRF_COOKIE_NAME: "emote-csrf"}) as client:
            self.assertEqual(403, client.post(url, json={"preset": "nice_play"}).status_code)
            sent = client.post(url, headers=CSRF, json={"preset": "nice_play"})
            self.assertEqual(201, sent.status_code, sent.text)
            self.assertEqual("private, no-store", sent.headers["cache-control"])
            self.assertEqual("A", sent.json()["emote"]["seat"])
            self.assertNotIn("fixture-private-actor-state", sent.text)
        self.assertEqual(["pilot:D", "pilot:A"], [principal for principal, _, _ in self.probe.observations])
        self.assertEqual([cursor for _, cursor, _ in self.probe.observations], self.probe.dropped)

    def test_table_talk_accepts_only_humans_and_routes_advice_to_the_addressed_bot(self):
        host, player, codex, fourth, spectator = (self.guest() for _ in range(5))
        game_id = "5" * 32
        room = self.game(game_id, host, other_seats=(player, codex, fourth), observers=(spectator,))
        with self.store._connection(write=True) as connection:
            connection.execute(
                """INSERT INTO room_codex_seats(room_id, seat, model, reasoning_effort, ultrafast, call_limit, instructions)
                   VALUES (?, 'C', 'fixture', 'medium', 0, 10, '')""",
                (room,),
            )
        app = self.app()
        notes = CodexTableTalk(clock=lambda: self.now)
        app.state.runtime.codex_lobby = SimpleNamespace(provider=object(), table_talk=notes)

        async def actor(_game_id):
            return self.probe

        app.state.runtime.actor = actor
        url = f"/api/v1/games/{game_id}/table-talk"
        message = {"target": "C", "message": "Check the two permanents before attacking."}
        with TestClient(app) as client:
            self.assertEqual(403, client.get(url, headers=self.auth(spectator)).status_code)
            self.assertEqual(403, client.post(url, headers=self.auth(spectator), json=message).status_code)
            self.assertEqual(403, client.post(url, headers=self.auth(codex), json=message).status_code)
            self.assertEqual(422, client.post(url, headers=self.auth(player), json={**message, "target": "A"}).status_code)
            self.assertEqual(422, client.post(url, headers=self.auth(player), json={**message, "message": "  "}).status_code)
            sent = client.post(url, headers=self.auth(player), json=message)
            self.assertEqual(201, sent.status_code, sent.text)
            note = sent.json()["message"]
            self.assertEqual({"id": note["id"], "from_seat": "B", "to_seat": "C", "message": message["message"]}, note)
            self.assertEqual({"targets": ["C"], "messages": [note]}, client.get(url, headers=self.auth(host)).json())
            self.assertEqual(429, client.post(url, headers=self.auth(player), json=message).status_code)
            self.assertEqual([note], notes.visible(game_id, target="C"))
            self.assertEqual([], notes.visible(game_id, target="B"))
            self.assertEqual([], notes.visible("6" * 32, target="C"))
            self.now += 601
            self.assertEqual([], notes.visible(game_id, target="C"))

    def test_chat_delivers_public_messages_and_only_notifies_explicit_codex_mentions(self):
        host, player, codex, fourth, spectator = (self.guest() for _ in range(5))
        game_id = "8" * 32
        room = self.game(game_id, host, other_seats=(player, codex, fourth), observers=(spectator,))
        self.game("9" * 32, host, other_seats=(player,))
        with self.store._connection(write=True) as connection:
            connection.execute(
                """INSERT INTO room_codex_seats(room_id, seat, model, reasoning_effort, ultrafast, call_limit, instructions)
                   VALUES (?, 'C', 'fixture', 'medium', 0, 10, '')""",
                (room,),
            )
        app = self.app()
        notes = CodexTableTalk(clock=lambda: self.now)
        app.state.runtime.codex_lobby = SimpleNamespace(provider=object(), table_talk=notes)

        async def actor(_game_id):
            return self.probe

        app.state.runtime.actor = actor
        url = f"/api/v1/games/{game_id}/chat"
        with TestClient(app, cookies={COOKIE_NAME: host[1], CSRF_COOKIE_NAME: "emote-csrf"}) as client:
            self.assertEqual(403, client.post(url, json={"message": "hello"}).status_code)
            self.assertEqual(403, client.get(url, headers=self.auth(spectator)).status_code)
            self.assertEqual(403, client.post(url, headers=self.auth(codex), json={"message": "hi"}).status_code)
            sent = []
            for text in ("hello, look at @c later", "@B ready?", "@c test message"):
                response = client.post(url, headers=CSRF, json={"message": text})
                self.assertEqual(201, response.status_code, response.text)
                self.assertEqual("private, no-store", response.headers["cache-control"])
                sent.append(response.json()["message"])
                self.now += 1
            feed = client.get(url, headers=self.auth(player)).json()
            self.assertEqual({"codex_seats": ["C"], "messages": sent}, feed)
            self.assertEqual(["", "B", "C"], [note["to_seat"] for note in sent])
            self.assertEqual([{
                **sent[-1], "message": "Seat A pinged you in the chat and said: test message",
            }], notes.visible(game_id, target="C"))
            self.assertEqual([], notes.visible(game_id, target="B"))
            self.assertEqual([], notes.visible(game_id, target="D"))
            self.assertEqual([], notes.visible(game_id))
            self.assertEqual([], client.get(f"/api/v1/games/{'9' * 32}/chat").json()["messages"])
            self.assertEqual(422, client.post(url, headers=CSRF, json={"message": "@c"}).status_code)
        self.assertEqual([cursor for _, cursor, _ in self.probe.observations], self.probe.dropped)

    def test_live_observer_cannot_send_and_delayed_observer_never_reads_the_sidecar(self):
        host, pilot, live, delayed = (self.guest() for _ in range(4))
        game = "b" * 32
        seen = []

        def policy(_runtime, game_id, guest_id, membership):
            seen.append((game_id, guest_id, membership["seat"], membership["spectator"]))
            return guest_id != delayed[0]

        self.game(game, host, other_seats=(pilot,), observers=(live, delayed))
        url = self.path(game)
        with TestClient(self.app(policy=policy)) as client:
            delayed_before = client.get(url, headers=self.auth(delayed)).json()
            send = client.post(url, headers=self.auth(host), json={"preset": "good_game"}).json()
            with patch.object(self.store, "game_row", side_effect=AssertionError("delayed viewer loaded current lifecycle")), \
                 patch.object(_TableEmotes, "list", side_effect=AssertionError("delayed viewer read the sidecar")):
                denied = client.get(url, headers=self.auth(delayed))
            self.assertEqual(UNAVAILABLE, delayed_before)
            self.assertEqual(delayed_before, denied.json())
            self.assertEqual("private, no-store", denied.headers["cache-control"])
            observer = client.get(url, headers=self.auth(live)).json()
            self.assertEqual({"available": True, "can_send": False, "emotes": [send["emote"]]}, observer)
            self.assertEqual(403, client.post(url, headers=self.auth(live), json={"preset": "thanks"}).status_code)
        self.assertIn((game, host[0], "A", False), seen)
        self.assertIn((game, delayed[0], None, True), seen)

    def test_keeper_requires_the_linked_owner_even_after_selection(self):
        owner, copy, guest = (self.guest() for _ in range(3))
        game = "e" * 32
        self.game(game, owner, other_seats=(copy, guest, self.guest()))
        url = self.path(game)
        self.store.admin_guest_id = owner[0]
        app = self.app()
        register_account_routes(app, SimpleNamespace(
            secure_cookies=False, discord_oauth=None, google_oidc=None, apple_oidc=None, email_auth=None,
        ))
        with TestClient(app) as client:
            def eligible(player):
                response = client.get("/api/v1/me", headers=self.auth(player))
                self.assertEqual(200, response.status_code)
                return response.json()["guest"].get("can_use_keeper", False)

            def equip(player, figure="keeper"):
                return client.post(url, headers=self.auth(player), json={"figure": figure}).status_code

            def visible():
                return client.get(url, headers=self.auth(guest)).json().get("figures", {})

            self.assertFalse(eligible(owner))
            self.assertEqual(403, equip(owner))  # Configured but unlinked.
            with self.store._connection(write=True) as db:
                for index, (player, _) in enumerate((owner, copy), start=1):
                    db.execute("INSERT INTO guest_discord_identities(provider_id, guest_id) VALUES (?, ?)",
                               (str(index) * 18, player))
                now = datetime.now(timezone.utc)
                owner = owner[0], issue_linked_session(db, now, owner[0], None)
                copy = copy[0], issue_linked_session(db, now, copy[0], None)
                db.execute("UPDATE guest_sessions SET display_name='Renamed' WHERE guest_id=?", (owner[0],))
            self.assertTrue(eligible(owner))
            self.assertFalse(eligible(copy))
            self.assertFalse(eligible(guest))
            self.assertEqual(201, equip(copy, "elf"))
            self.assertEqual(403, equip(copy))
            self.assertEqual(403, equip(guest))
            self.assertEqual(201, equip(owner))
            self.assertEqual({"A": "keeper", "B": "elf"}, visible())
            with self.store._connection(write=True) as db:
                db.execute("DELETE FROM guest_discord_identities WHERE guest_id=?", (owner[0],))
            self.assertFalse(eligible(owner))
            self.assertEqual({"B": "elf"}, visible())
            self.assertEqual(403, equip(owner))
            self.store.admin_guest_id = None
            self.assertEqual(403, equip(copy))

    def test_private_roster_and_public_gestures_are_seat_scoped(self):
        host, second, observer = (self.guest() for _ in range(3))
        game = "7" * 32
        self.game(game, host, other_seats=(second,), observers=(observer,))
        url = self.path(game)
        with TestClient(self.app()) as client:
            for invalid in ({"figure": "unknown"}, {"figure": "keeper", "preset": "taunt"}, {"figure": "rook", "seat": "B"}):
                self.assertEqual(422, client.post(url, headers=self.auth(host), json=invalid).status_code)
            self.assertEqual(403, client.post(url, headers=self.auth(observer), json={"figure": "ram"}).status_code)
            self.assertEqual(403, client.post(url, headers=self.auth(observer), json={"preset": "taunt"}).status_code)
            for figure in ("rook", "golem", "goblin", "elf", "hart", "moth", "drake", "ram", "owl", "lynx", "fox", "sprout", "orrery"):
                result = client.post(url, headers=self.auth(host), json={"figure": figure})
                self.assertEqual(201, result.status_code, result.text)
                self.assertEqual({"figure": figure}, result.json())
                read = client.get(url, headers=self.auth(second)).json()
                self.assertEqual({"A": figure}, read["figures"])
                self.assertEqual([], read["emotes"])
            self.assertEqual(201, client.post(url, headers=self.auth(second), json={"figure": "rook"}).status_code)
            for preset in ("hello", "nice_play", "thanks", "good_game", "taunt", "laugh", "surprise", "think", "celebrate", "challenge"):
                self.now += 4
                response = client.post(url, headers=self.auth(host), json={"preset": preset})
                self.assertEqual(201, response.status_code, response.text)
                event = response.json()["emote"]
                self.assertEqual("A", event["seat"])
                self.assertEqual(preset, event["preset"])
                feed = client.get(url, headers=self.auth(second)).json()
                self.assertEqual({"A":"orrery", "B":"rook"}, feed["figures"])
                self.assertEqual(event, feed["emotes"][-1])
                self.assertEqual(429, client.post(url, headers=self.auth(host), json={"preset": "taunt"}).status_code)
        self.assertEqual([cursor for _, cursor, _ in self.probe.observations], self.probe.dropped)

    def test_cooldown_is_atomic_and_independent_per_sender_and_game(self):
        host, pilot = (self.guest() for _ in range(2))
        game, other_game = "c" * 32, "d" * 32
        self.game(game, host, other_seats=(pilot,))
        self.game(other_game, host, other_seats=(pilot,))
        url = self.path(game)
        with TestClient(self.app()) as client:
            with ThreadPoolExecutor(max_workers=2) as pool:
                futures = [pool.submit(client.post, url, headers=self.auth(host), json={"preset": "thanks"}) for _ in range(2)]
                results = sorted((future.result() for future in futures), key=lambda result: result.status_code)
            self.assertEqual([201, 429], [result.status_code for result in results])
            self.assertEqual({"retry_after_ms": 3000}, results[1].json()["detail"])
            self.assertEqual("3", results[1].headers["retry-after"])
            self.assertEqual(201, client.post(url, headers=self.auth(pilot), json={"preset": "hello"}).status_code)
            self.assertEqual(201, client.post(self.path(other_game), headers=self.auth(host), json={"preset": "good_game"}).status_code)
            original = client.get(url, headers=self.auth(host)).json()["emotes"]
            self.assertEqual(["A", "B"], [row["seat"] for row in original])
            self.assertEqual({"id", "seat", "preset", "expires_in_ms"}, set(original[0]))
            self.assertEqual(12000, original[0]["expires_in_ms"])
            self.now += 3
            self.assertEqual(201, client.post(url, headers=self.auth(host), json={"preset": "nice_play"}).status_code)
            self.now += 12
            self.assertEqual([], client.get(url, headers=self.auth(host)).json()["emotes"])

    def test_departed_paused_or_revoked_sender_cannot_publish(self):
        host, pilot = (self.guest() for _ in range(2))
        game = "e" * 32
        self.game(game, host, other_seats=(pilot,))
        url = self.path(game)
        with TestClient(self.app()) as client:
            self.probe.defeated.add("pilot:B")
            self.assertEqual(403, client.post(url, headers=self.auth(pilot), json={"preset": "hello"}).status_code)
            self.probe.status = "paused"
            self.assertEqual(409, client.post(url, headers=self.auth(host), json={"preset": "hello"}).status_code)
            self.probe.status = "active"
            self.probe.before_return = lambda: self.store.revoke_session(pilot[1])
            self.probe.defeated.clear()
            self.assertEqual(403, client.post(url, headers=self.auth(pilot), json={"preset": "hello"}).status_code)
            self.assertEqual([], client.get(url, headers=self.auth(host)).json()["emotes"])
        self.assertEqual(3, len(self.probe.dropped))

    def test_actual_actor_preserves_record_and_pending_action_capabilities(self):
        fixture = self.root / "cards.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/bound-effect-program-cards.json"], fixture)
        with CardDatabase(fixture) as database:
            session = CommanderSession.create(database, {seat: self.deck for seat in "AB"}, first_player="A",
                                              config=GameConfig(seed=19, auto_pass_empty_priority=False))
            game = session.state.game_id
            record = self.root / "record"
            files = ("manifest.json", "checkpoint.json", "commands.jsonl", "decisions.jsonl", "events.jsonl")
            host, pilot = (self.guest() for _ in range(2))
            self.game(game, host, other_seats=(pilot,), record_path=str(record), save_record=lambda: session.save(record))
            old_bytes = {name: (record / name).read_bytes() for name in files}
            old_state = authoritative_state_hash(session.state)
            caps = tuple(cap.token for cap in session.engine.permissions.pending_capabilities())
            self.assertTrue(caps)
            saved = []
            manager = GameManager()

            @asynccontextmanager
            async def lifespan(app):
                app.state.runtime.manager = manager
                await manager.add(GameService(session), persistence=SimpleNamespace(save=saved.append))
                try:
                    yield
                finally:
                    await manager.close()

            with TestClient(self.app(lifespan=lifespan)) as client:
                accepted = client.post(self.path(game), headers=self.auth(host), json={"preset": "hello"})
                self.assertEqual(201, accepted.status_code, accepted.text)
                self.assertEqual("hello", client.get(self.path(game), headers=self.auth(pilot)).json()["emotes"][0]["preset"])
            self.assertEqual([], saved)
            self.assertEqual(caps, tuple(cap.token for cap in session.engine.permissions.pending_capabilities()))
            self.assertFalse(any(key.startswith("table-emote:") for key in session.cursors))
            self.assertEqual(old_state, authoritative_state_hash(session.state))
            self.assertEqual(old_bytes, {name: (record / name).read_bytes() for name in files})
            self.assertTrue(replay_record(record, database, verify=True)["ok"])
