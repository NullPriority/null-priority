"""Real guest authentication, room admission, play, actor persistence and campaign recovery."""
from __future__ import annotations

from contextlib import ExitStack
from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic, sleep
from unittest import TestCase
from unittest.mock import AsyncMock, patch
from uuid import uuid4

from fastapi.testclient import TestClient

from common import DB_PATH
from quorune.protocol import PROTOCOL_VERSION
from scripts.local_ai_eval import offline
from server import ServerSettings, create_app
from server.local_ai import _local_seats
from test_campaign_state import fixture_content, siege_content


def playable_fixture():
    # Keep the small CI catalog sufficient. Only the authoring data is replaced.
    data = fixture_content()
    data["rules"] = {"id": "frontier-duel-v1", "life": 40, "free_mulligans": 0,
                     "skip_first_draw": True, "first_player": "A"}
    data["cards"]["host"].update(colors=["B", "G"], name="Yargle and Multani")
    data["cards"]["plain"].update(colors=["B"], name="Swamp")
    for key, row in data["cards"].items():
        row.setdefault("name", key)
        if row["colors"] == ["W"]:
            row["colors"] = ["B"]
    for row in data["enemies"].values():
        row.update(packages={}, environment="grove")
    for row in data["towns"].values():
        row.update(environment="grove")
    data["enemy_bases"] = dict.fromkeys(data["enemies"], data["starters"]["host"]["deck"])
    return data


URL = "/api/v1/campaign"


class BrowserCampaignTests(TestCase):
    def setUp(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        static = root / "static"
        static.mkdir()
        (static / "index.html").write_text("<title>Home</title>", encoding="utf-8")
        self.settings = ServerSettings(
            card_db=DB_PATH, database=root / "server.sqlite3", game_root=root / "games",
            static_dir=static, card_snapshot_dir=root / "snapshots", image_cache=root / "images",
        )
        self.enterContext(patch("server.app.prepare_first_duel", new_callable=AsyncMock))
        self.enterContext(patch("server.data.CardImageCache.prefetch", new_callable=AsyncMock))
        self.enterContext(patch("server.campaign_content.load_content", side_effect=lambda _: playable_fixture()))
        self.blocked = []
        self.addCleanup(self.assertFalse, self.blocked)
        for method in ("choose", "catalog"):
            tripwire = self.enterContext(patch("server.codex_pilot_provider.CodexPilotProvider." + method,
                                               side_effect=AssertionError("A campaign cannot call a provider")))
            self.addCleanup(tripwire.assert_not_called)
        self.servers = self.enterContext(ExitStack())
        self.connect()
        self.headers = self.guest("1")
        self.empty = self.client.get(URL, headers=self.headers).json()

    def connect(self, cookies=None):
        self.client = self.servers.enter_context(TestClient(create_app(self.settings)))
        # Windows creates an internal socket pair to start a new event loop.
        # Arm the network tripwire before the first request, after loop setup.
        self.servers.enter_context(offline(self.blocked))
        if cookies is not None:
            self.client.cookies.update(cookies)

    def reconnect(self):
        cookies = self.client.cookies
        self.servers.close()
        self.connect(cookies)

    def guest(self, tab):
        headers = {"X-Commander-Tab": tab * 32}
        result = self.client.post("/api/v1/guests", headers=headers, json={"display_name": "Visitor " + tab})
        self.assertEqual(201, result.status_code)
        return {**headers, "X-CSRF-Token": result.json()["csrf_token"]}

    @staticmethod
    def command(save, op, **kwargs):
        return {"revision": save["revision"], "campaign_id": save["campaign_id"], "action": {"op": op, **kwargs}}

    def change(self, save, op, expected=200, **kwargs):
        result = self.client.post(URL, json=self.command(save, op, **kwargs), headers=self.headers)
        self.assertEqual(expected, result.status_code, result.text[:430])
        self.assertIn("no-store", result.headers["cache-control"])
        return result.json()

    def wait(self, game, predicate):
        until = monotonic() + 35
        while monotonic() < until:
            response = self.client.get(f"/api/v1/games/{game}/state?full=true", headers=self.headers)
            self.assertEqual(200, response.status_code, response.text[:280])
            data = response.json()
            if predicate(data["game"]):
                return data
            sleep(.05)
        self.fail("The local pilot did not return a grant")

    def play(self, game, packet, name, **choices):
        grant = packet["decision"]
        action = next(a for a in grant["legal_actions"] if a["action"] == name)
        response = self.client.post(f"/api/v1/games/{game}/commands", headers=self.headers, json={
            "protocol_version": PROTOCOL_VERSION, "game_id": game,
            "command_id": uuid4().hex, "decision_id": grant["id"], "action_id": action["id"],
            "capability": grant["cap"], "expected_view_revision": packet["view_revision"], "choices": choices,
        })
        self.assertEqual(200, response.status_code, response.text[:150])
        self.assertTrue(response.json()["receipt"]["ok"])

    def test_direct_route_owner_csrf_revision_and_no_client_rewards(self):
        entry = self.client.get("/campaign", follow_redirects=False)
        self.assertEqual("/#/campaign", entry.headers["location"])
        self.assertEqual("new", self.empty["status"])
        self.assertNotIn("enemy_bases", self.client.get(URL + "/catalog").json())
        self.assertEqual(403, self.client.post(URL, headers={"X-Commander-Tab": "1" * 32},
                                               json=self.command(self.empty, "new", starter="host")).status_code)
        save = self.change(self.empty, "new", starter="host")
        self.assertEqual(1, save["revision"])
        self.assertEqual(60, save["state"]["gold"])
        self.change(self.empty, "new", starter="host", expected=409)
        self.change(save, "settle", outcome="win", expected=422)
        self.change(save, "commit", choice_id="boss", expected=422)
        other = self.guest("2")
        self.assertIsNone(self.client.get(URL, headers=other).json()["state"])
        self.assertEqual(409, self.client.post(URL, headers=other, json=self.command(save, "sync")).status_code)
        self.headers["X-CSRF-Token"] = other["X-CSRF-Token"]
        self.assertEqual(save, self.client.get(URL, headers=self.headers).json())
        for key in ("result_id", "seed", "token", "capability", "guest_id"):
            self.assertNotIn('"' + key + '"', json.dumps(save))

    def test_campaign_concession_settles_once_after_total_restart(self):
        first = self.change(self.empty, "new", starter="host")
        choice = first["state"]["choices"][0]
        match = self.change(first, "commit", choice_id=choice["id"])
        game = match["game_id"]
        self.assertEqual("playing", match["status"])
        self.assertNotIn("decks", match["state"]["active"])
        self.assertNotIn("seed", match["state"]["active"])
        self.change(match, "restore_starter", expected=422)
        self.change(first, "commit", choice_id=choice["id"], expected=409)
        store = self.client.app.state.runtime.store
        self.assertEqual({"B": 5}, _local_seats(store, game))
        self.assertFalse(store.game_codex_seats(game))
        view = self.wait(game, lambda g: g["pending_principals"] == ["pilot:A"])
        self.assertTrue(view["game"]["campaign"])
        self.assertNotIn("practice", view["game"])
        self.assertEqual([40, 40], sorted(p["life"] for p in view["packet"]["state"]["players"].values()))
        self.play(game, view["packet"], "keep")
        self.wait(game, lambda g: g["turn_sequence"] and g["pending_principals"] == ["pilot:A"])
        self.reconnect()
        resumed = self.change(match, "sync")
        self.assertEqual(match, resumed)
        turn = self.wait(game, lambda g: g["pending_principals"] == ["pilot:A"])
        self.play(game, turn["packet"], "concede", confirm_concede=True)
        self.wait(game, lambda g: g["status"] == "complete")
        self.reconnect()
        done = self.change(match, "sync")
        self.assertIsNone(done["game_id"])
        self.assertEqual(2, done["state"]["step"])
        self.assertEqual(80, done["state"]["gold"])
        self.assertEqual("surrender", done["state"]["last_result"]["outcome"])
        self.assertFalse(done["state"]["packs"])
        self.assertEqual(2, len(done["state"]["boss"]["doctrines"]))
        self.change(match, "sync", expected=409)
        self.assertEqual(done, self.change(done, "sync"))
        self.assertEqual(done, self.client.get(URL, headers=self.headers).json())

    def test_unauthorized_outcome_and_bad_deck_cannot_replace_an_owned_save(self):
        initial = self.change(self.empty, "new", starter="host")
        bad = deepcopy(initial["state"]["loadouts"]["Field"])
        bad["deck"]["cards"] = {"plain": 98, "gift1": 1}
        self.change(initial, "save_loadout", name="Field", expected=422, **bad)
        self.change(initial, "commit", choice_id="practice", outcome="win", expected=422)
        self.assertEqual(initial, self.client.get(URL, headers=self.headers).json())
        self.change(initial, "new", starter="host", expected=409)
        second = self.change(initial, "new", starter="host", confirm=True)
        self.assertNotEqual(initial["campaign_id"], second["campaign_id"])
        self.change(initial, "focus", focus="artifacts", expected=409)

    def test_restart_from_changed_catalog_requires_consent_and_revalidation(self):
        first = self.change(self.empty, "new", starter="host")
        runtime = self.client.app.state.runtime
        with runtime.store._connection(write=True) as db:
            db.execute("UPDATE campaign_saves SET catalog_hash='earlier' WHERE current=1")
        current = self.client.get(URL, headers=self.headers).json()
        self.assertEqual("interrupted", current["status"])
        self.assertEqual(first["state"], current["state"])
        self.change(current, "focus", focus="spells", expected=409)
        self.assertEqual(current, self.change(current, "sync"))
        after = self.change(current, "resume", restart=True)
        self.assertEqual(first["state"], after["state"])
        self.assertEqual("ready", after["status"])

    def test_failed_settlement_transaction_can_be_safely_retried(self):
        from server import campaign_state
        from server.store_errors import StoreConflict

        first = self.change(self.empty, "new", starter="host")
        selected = first["state"]["choices"][0]["id"]
        match = self.change(first, "commit", choice_id=selected)
        game = match["game_id"]
        keep = self.wait(game, lambda g: g["pending_principals"] == ["pilot:A"])
        self.play(game, keep["packet"], "keep")
        view = self.wait(game, lambda g: g["turn_sequence"] and g["pending_principals"] == ["pilot:A"])
        self.play(game, view["packet"], "concede", confirm_concede=True)
        self.wait(game, lambda g: g["status"] == "complete")
        settle = campaign_state.settle_encounter
        def interrupted(*args):
            settle(*args)
            raise StoreConflict("Interrupted after calculation")
        with patch("server.campaign_state.settle_encounter", side_effect=interrupted):
            self.change(match, "sync", expected=409)
        retained = self.client.get(URL, headers=self.headers).json()
        self.assertEqual(1, retained["state"]["step"])
        self.assertEqual(60, retained["state"]["gold"])
        self.reconnect()
        done = self.change(retained, "resume", restart=True)
        self.assertIsNone(done["game_id"])
        self.assertEqual(2, done["state"]["step"])
        self.assertEqual(80, done["state"]["gold"])
        self.assertEqual(done, self.change(done, "sync"))
        with self.client.app.state.runtime.store._connection() as db:
            self.assertEqual(1, db.execute("SELECT count(*) FROM campaign_encounters").fetchone()[0])

    def test_recheck_missing_pinned_catalog_before_retiring_exact_encounter(self):
        first = self.change(self.empty, "new", starter="host")
        active = self.change(first, "commit", choice_id="practice")
        with self.client.app.state.runtime.store._connection(write=True) as db:
            db.execute("UPDATE campaign_saves SET catalog_hash='old-review' WHERE current=1")
        self.reconnect()
        runtime = self.client.app.state.runtime
        game_id = active["game_id"]
        old = runtime.store.game_row(game_id)
        # A retained version can still be opened. A user cannot force a new
        # deal merely by requesting restart against a more recent catalog.
        self.assertEqual("playing", self.change(active, "resume", restart=True)["status"])
        self.assertEqual(old["game_id"], self.change(active, "sync")["game_id"])
        self.reconnect()
        runtime = self.client.app.state.runtime
        unavailable = "0" * 64
        def lost_snapshot(_):
            return runtime._retained_card_database(unavailable)
        with patch.object(runtime, "_database_for_game", side_effect=lost_snapshot):
            stuck = self.change(active, "sync")
            self.assertEqual("interrupted", stuck["status"])
            self.assertIn("catalog", stuck["issue"])
            with patch("server.campaign_match.prepare", side_effect=ValueError("Unavailable card")):
                self.change(active, "resume", restart=True, expected=409)
            self.assertEqual("active", runtime.store.game_row(game_id)["status"])
            # A different storage error is not permission to discard the old record.
            with patch.object(runtime, "_database_for_game", side_effect=ValueError("Malformed manifest")):
                self.change(active, "resume", restart=True, expected=409)
            self.assertEqual("active", runtime.store.game_row(game_id)["status"])
            recovered = self.change(active, "resume", restart=True)
        self.assertNotEqual(game_id, recovered["game_id"])
        self.assertEqual("aborted", runtime.store.game_row(game_id)["status"])
        self.assertEqual(active["state"], recovered["state"])
        with runtime.store._connection() as db:
            specs = db.execute("SELECT specification FROM campaign_encounters ORDER BY rowid").fetchall()
            self.assertEqual(2, len(specs))
            self.assertEqual(specs[0][0], specs[1][0])

    def test_resume_cannot_advance_a_newer_encounter_while_waiting(self):
        from dataclasses import replace
        from server import campaign_store as saves
        from server.campaign_service import CampaignService
        current = saves.Save("chapter", 7, {"active": {"id": "one"}}, "version", "catalog",
                             "room", "game", "paused", rules=saves.RULES)
        runtime = self.client.app.state.runtime
        service = CampaignService(runtime)
        for different in (replace(current, revision=8), replace(current, campaign_id="other"),
                          replace(current, room="other"), replace(current, game="other")):
            with (patch.object(service, "_match_status", return_value="Technical pause"),
                  patch.object(service, "_retire", new_callable=AsyncMock) as retire,
                  patch("server.campaign_service.saves.read", return_value=different),
                  patch("server.campaign_match.prepare", return_value=[])):
                with self.assertRaises(saves.StoreConflict):
                    self.client.portal.call(service._reconcile, current, "owner", "token",
                                            {"op": "resume", "restart": True}, {}, "catalog")
                retire.assert_not_awaited()
        with (patch.object(service, "_match_status", return_value="Technical pause"),
              patch.object(service, "_retire", new_callable=AsyncMock) as retire,
              patch("server.campaign_match.prepare", return_value=[]),
              patch("server.campaign_match.launch", new_callable=AsyncMock) as launch,
              patch("server.campaign_service.saves.read", side_effect=[current, replace(current, revision=8)])):
            with self.assertRaises(saves.StoreConflict):
                self.client.portal.call(service._reconcile, current, "owner", "token",
                                        {"op": "resume", "restart": True}, {}, "catalog")
            retire.assert_awaited_once()
            launch.assert_not_awaited()

    def test_rejected_siege_does_not_commit_an_unrequested_ally_or_deck(self):
        from server import campaign_store as saves
        from server.campaign_service import CampaignService

        runtime = self.client.app.state.runtime
        service = CampaignService(runtime)
        offered = {"starter": "ally", "campaign_id": "campaign", "selected": "Siege",
                   "loadouts": {"Field": {"deck": {"name": "Full"}}}}
        def propose(state, *_):
            state.update(deepcopy(offered))
        current = saves.Save("campaign", 5, {"starter": "original"}, "version", "catalog")
        request = {"op": "recruit", "starter": "ally", "loadout": "Siege"}
        with (patch("server.campaign_state.apply_action", side_effect=propose),
              patch("server.campaign_state.recruited_siege", return_value={"name": "Adapted"}),
              patch("server.campaign_match.check", side_effect=[None, ValueError("No program")]) as check,
              patch("server.campaign_service._store_progress") as store):
            with self.assertRaisesRegex(saves.StoreConflict, "No ally was recruited"):
                self.client.portal.call(service._change, current, "owner", "token", request, {}, "catalog")
            self.assertEqual(["Full", "Adapted"], [c.args[2]["name"] for c in check.await_args_list])
            store.assert_not_called()
        self.assertEqual({"starter": "original"}, current.state)

    def test_mentor_and_second_alliance_survive_reconnect_and_review_failures(self):
        from server import campaign_state as chapter
        from server.campaign_service import CampaignService
        from server.store_errors import StoreConflict

        # Use a disposable guest save at the fifth milestone. All requests, revisions
        # and persistence use the ordinary authenticated campaign route.
        content = siege_content()
        content["rules"] = playable_fixture()["rules"]
        create = chapter.new_campaign

        def late_save(*args):
            state = create(*args)
            for i in range(5):
                lock = chapter.commit_encounter(state, content, state["choices"][0]["id"])
                chapter.settle_encounter(state, content, lock["id"], f"lost-{i}", "loss")
            return state

        self.enterContext(patch.object(CampaignService, "load", return_value=(content, {}, "catalog")))
        check = self.enterContext(patch("server.campaign_match.check", new_callable=AsyncMock))
        with patch.object(chapter, "new_campaign", side_effect=late_save):
            original = self.change(self.empty, "new", starter="host")
        self.assertEqual(["guide", "warden"], original["state"]["mentor_choices"])
        self.assertEqual(content["version"], original["state"]["content_version"])
        check.reset_mock()
        self.change(original, "mentor", starter="outsider", expected=422)
        self.change(original, "mentor", starter="guide", collection={}, expected=422)
        check.assert_not_awaited()
        check.side_effect = StoreConflict("The kit needs review.")
        self.change(original, "mentor", starter="guide", expected=409)
        self.assertEqual(original, self.client.get(URL, headers=self.headers).json())
        check.side_effect = None
        check.reset_mock()
        mentor = self.change(original, "mentor", starter="guide")
        check.assert_awaited_once()
        self.assertEqual(content["starters"]["guide"]["deck"], check.await_args.args[2])
        self.assertEqual(("guide", []), (mentor["state"]["mentor"], mentor["state"]["mentor_choices"]))
        self.assertEqual(original["revision"] + 1, mentor["revision"])
        self.change(original, "mentor", starter="warden", expected=409)
        self.change(mentor, "mentor", starter="warden", expected=422)
        self.assertEqual(mentor, self.change(mentor, "lead", starter="guide"))

        check.reset_mock()
        first = self.change(mentor, "recruit", starter="tides", loadout="Siege")
        builds = first["state"]["loadouts"]
        self.assertEqual([builds[s]["deck"] for s in ("Field", "Siege")],
                         [call.args[2] for call in check.await_args_list])
        self.assertEqual(["forge"], first["state"]["alliance_choices"])
        self.change(first, "recruit", starter="forge", loadout="Siege", expected=422)
        back = self.change(first, "lead", starter="guide")
        self.assertEqual(mentor["state"]["loadouts"], back["state"]["loadouts"])
        self.assertTrue(back["state"]["bridges"]["forge"]["available"])

        for failures in ([StoreConflict("Field rejected")], [None, StoreConflict("Siege rejected")]):
            check.side_effect = failures
            self.change(back, "recruit", starter="forge", loadout="Siege", expected=409)
            self.assertEqual(back, self.client.get(URL, headers=self.headers).json())
        check.reset_mock()
        check.side_effect = [None, StoreConflict("Optional Siege rejected")]
        second = self.change(back, "recruit", starter="forge", loadout="Field")
        self.assertEqual(2, check.await_count)
        self.assertEqual(["tides", "forge"], second["state"]["recruits"])
        self.assertFalse(second["state"]["bridges"]["forge"]["available"])
        self.assertEqual(first["state"]["bridges"]["tides"], second["state"]["bridges"]["tides"])
        self.assertEqual(second["state"]["loadouts"]["Field"], second["state"]["loadouts"]["Siege"])
        self.assertEqual(original["state"]["gold"], second["state"]["gold"])
        self.assertNotIn("other_leaders", second["state"])
        self.reconnect()
        self.assertEqual(second, self.client.get(URL, headers=self.headers).json())
        self.change(back, "recruit", starter="forge", expected=409)
        check.side_effect = None
        for previous in (first, original, mentor, second):
            second = self.change(second, "lead", starter=previous["state"]["starter"])
            for field in ("selected", "loadouts"):
                self.assertEqual(previous["state"][field], second["state"][field])

    def test_failed_launch_preserves_frozen_spec_and_resumes_once(self):
        first = self.change(self.empty, "new", starter="host")
        runtime = self.client.app.state.runtime
        from server.store_errors import StoreConflict
        with patch.object(runtime, "start_game", side_effect=StoreConflict("Interrupted")):
            self.change(first, "commit", choice_id="practice", expected=409)
        locked = self.client.get(URL, headers=self.headers).json()
        self.assertIsNone(locked["game_id"])
        self.assertEqual("committed", locked["status"])
        self.assertEqual(first["state"]["choices"], locked["state"]["choices"])
        self.reconnect()
        resumed = self.change(locked, "resume")
        self.assertEqual("playing", resumed["status"])
        with self.client.app.state.runtime.store._connection() as db:
            records = db.execute("SELECT specification,retired_at FROM campaign_encounters ORDER BY rowid").fetchall()
            self.assertEqual(2, len(records))
            self.assertEqual(records[0]["specification"], records[1]["specification"])
            self.assertIsNotNone(records[0]["retired_at"])
            self.assertIsNone(records[1]["retired_at"])
        self.assertEqual(locked["state"]["gold"], resumed["state"]["gold"])
