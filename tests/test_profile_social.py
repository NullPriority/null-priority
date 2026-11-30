from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

from fastapi import FastAPI
from fastapi.testclient import TestClient

from server.profile_social import initialize_profile_social, register_profile_social_routes
from server.request_auth import COOKIE_NAME, CSRF_COOKIE_NAME, PrivateResponseHeaders
from server.store import ServerStore


COMMUNITY = "/api/v1/me/profile/community"
VISIBILITY = "/api/v1/me/profile/visibility"
PROFILES = "/api/v1/profiles"
CSRF = {"X-CSRF-Token": "controlled-csrf"}
PROFILE_PRIVATE = {"Cache-Control": "private, no-store"}


class MetricsFixture:
    def __init__(self):
        self.reads = []
        self.before_return = None

    def activity(self, guest_id):
        self.reads.append(guest_id)
        if self.before_return is not None:
            self.before_return(guest_id)
        return {
            "guest_id": guest_id, "room_id": "private-room", "deck_id": "private-deck", "discord_id": "private-discord",
            "analyzed_games": 3, "pending_games": 1, "unavailable_games": 0,
            "totals": {"spells_cast": 5, "stack_copies": 0, "creatures_cast": True, "hidden_metric": 99,
                       "unavailable_metric": -1},
            "progression": {"level": 2, "xp": 75, "level_start_xp": 50, "next_level_xp": 100,
                            "private_progression": "private-record"},
        }


class ProfileSocialTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.store = ServerStore(Path(temporary.name) / "social.sqlite3")
        with self.store._connection(write=True) as connection:
            initialize_profile_social(connection)
            initialize_profile_social(connection)
        self.metrics = MetricsFixture()
        self.app = FastAPI()
        self.app.state.runtime = SimpleNamespace(store=self.store, profile_metrics=self.metrics)
        self.app.add_middleware(PrivateResponseHeaders)
        register_profile_social_routes(self.app, metric_keys={
            "spells_cast", "stack_copies", "creatures_cast", "unavailable_metric",
        })

    def player(self, name):
        guest, token = self.store.create_guest(name)
        browser = TestClient(self.app, cookies={COOKIE_NAME: token, CSRF_COOKIE_NAME: CSRF["X-CSRF-Token"]})
        self.addCleanup(browser.close)
        return guest["guest_id"], browser

    def visibility(self, browser, public):
        response = browser.patch(VISIBILITY, headers=CSRF, json={"public": public})
        self.assertEqual(200, response.status_code, response.text)
        self.assertEqual(PROFILE_PRIVATE["Cache-Control"], response.headers["Cache-Control"])
        return response.json()["profile"]

    def test_discoverable_default_and_guessing_an_internal_identity(self):
        target_guest, target = self.player("Alice Arcane")
        _, viewer = self.player("Bob Blue")
        original = target.get(COMMUNITY).json()["profile"]
        self.assertTrue(original["public"])
        self.assertEqual(original["id"], viewer.get(PROFILES, params={"q": "alice"}).json()["profiles"][0]["id"])
        missing = viewer.get(f"{PROFILES}/{target_guest}")
        self.assertEqual((404, {"detail": "Public profile not found."}), (missing.status_code, missing.json()))
        self.assertEqual([], self.metrics.reads)
        public = self.visibility(target, True)
        self.assertRegex(public["id"], "^[a-f0-9]{32}$")
        self.assertNotEqual(target_guest, public["id"])
        expected = {"id": public["id"], "display_name": "Alice Arcane", "following": False}
        self.assertEqual({"profiles": [expected]}, viewer.get(PROFILES, params={"q": "ALice"}).json())
        self.assertEqual({"profiles": [{**expected, "mine": True}]}, target.get(PROFILES, params={"q": "Alice"}).json())

    def test_backfill_reopens_only_missing_preferences_and_retains_explicit_opt_out(self):
        missing_id, missing = self.player("No prior preference")
        _, hidden = self.player("Explicitly hidden")
        self.visibility(hidden, False)
        with self.store._connection(write=True) as connection:
            connection.execute("DELETE FROM profile_social WHERE guest_id = ?", (missing_id,))
            initialize_profile_social(connection)
            initialize_profile_social(connection)
        self.assertTrue(missing.get(COMMUNITY).json()["profile"]["public"])
        self.assertFalse(hidden.get(COMMUNITY).json()["profile"]["public"])
        self.assertEqual([], missing.get(PROFILES, params={"q": "Explicitly hidden"}).json()["profiles"])

    def test_directory_is_bounded_treats_wildcards_literally_and_uses_current_names(self):
        _, viewer = self.player("Viewer")
        qualified, target = self.player(r"Sweep%_\ player")
        public = self.visibility(target, True)
        for index in range(26):
            _, other = self.player(f"Sweep {index:02}")
            self.visibility(other, True)
        result = viewer.get(PROFILES, params={"q": r"sweep%_\ "}).json()["profiles"]
        self.assertEqual([public["id"]], [row["id"] for row in result])
        self.assertEqual(24, len(viewer.get(PROFILES, params={"q": "Sweep"}).json()["profiles"]))
        self.assertEqual(24, len(viewer.get(PROFILES).json()["profiles"]))
        with self.store._connection(write=True) as connection:
            connection.execute("UPDATE guest_sessions SET display_name = ? WHERE guest_id = ?", ("Renamed", qualified))
        self.assertEqual([], viewer.get(PROFILES, params={"q": r"Sweep%_"}).json()["profiles"])
        renamed = viewer.get(PROFILES, params={"q": "renamed"}).json()["profiles"]
        self.assertEqual([(public["id"], "Renamed")], [(row["id"], row["display_name"]) for row in renamed])

    def test_follow_relationship_is_viewer_private_idempotent_and_hidden_on_opt_out(self):
        _, owner = self.player("Visible owner")
        _, follower = self.player("Follower")
        _, other = self.player("Other")
        identity = self.visibility(owner, True)["id"]
        route = f"{PROFILES}/{identity}"
        follow = route + "/follow"
        for _ in range(2):
            self.assertEqual({"following": True}, follower.put(follow, headers=CSRF).json())
        self.assertEqual(409, owner.put(follow, headers=CSRF).status_code)
        self.assertTrue(follower.get(route).json()["profile"]["following"])
        self.assertFalse(other.get(route).json()["profile"]["following"])
        self.assertEqual([], owner.get(COMMUNITY).json()["following"])
        self.assertEqual([], other.get(COMMUNITY).json()["following"])
        self.assertEqual([identity], [row["id"] for row in follower.get(COMMUNITY).json()["following"]])
        self.assertEqual({"id": None, "display_name": "Visible owner", "public": False}, self.visibility(owner, False))
        before = len(self.metrics.reads)
        for browser in (owner, follower, other):
            self.assertEqual(404, browser.get(route).status_code)
            self.assertEqual(404, browser.put(follow, headers=CSRF).status_code)
            self.assertEqual(404, browser.delete(follow, headers=CSRF).status_code)
            self.assertEqual([], browser.get(PROFILES, params={"q": "Visible"}).json()["profiles"])
        self.assertEqual([], follower.get(COMMUNITY).json()["following"])
        self.assertEqual(before, len(self.metrics.reads))
        self.assertEqual(identity, self.visibility(owner, True)["id"])
        self.assertTrue(follower.get(route).json()["profile"]["following"])
        for _ in range(2):
            self.assertEqual({"following": False}, follower.delete(follow, headers=CSRF).json())
        self.assertEqual([], follower.get(COMMUNITY).json()["following"])

    def test_auth_csrf_and_strict_visibility_reject_before_storage_change(self):
        _, owner = self.player("Owner")
        _, viewer = self.player("Viewer")
        public = self.visibility(owner, True)["id"]
        route = f"{PROFILES}/{public}"
        follow = route + "/follow"
        with TestClient(self.app, cookies={CSRF_COOKIE_NAME: CSRF["X-CSRF-Token"]}) as anonymous:
            for path in (COMMUNITY, PROFILES, route):
                self.assertEqual(401, anonymous.get(path).status_code)
            self.assertEqual(401, anonymous.patch(VISIBILITY, headers=CSRF, json={"public": True}).status_code)
            self.assertEqual(401, anonymous.put(follow, headers=CSRF).status_code)
        self.assertEqual(403, owner.patch(VISIBILITY, json={"public": False}).status_code)
        self.assertEqual(403, viewer.put(follow).status_code)
        self.assertEqual(403, viewer.delete(follow).status_code)
        self.assertEqual(422, owner.patch(VISIBILITY, headers=CSRF, json={"public": 0}).status_code)
        self.assertEqual(422, owner.patch(VISIBILITY, headers=CSRF, json={"public": True, "guest_id": "other"}).status_code)
        self.assertEqual(422, viewer.get(PROFILES, params={"q": "a" * 41}).status_code)
        self.assertEqual([], viewer.get(COMMUNITY).json()["following"])
        self.assertEqual(public, owner.get(COMMUNITY).json()["profile"]["id"])

    def test_public_activity_projects_only_bounded_aggregate_fields_and_rechecks_consent(self):
        guest_id, owner = self.player("Projection owner")
        _, viewer = self.player("Projection reader")
        identity = self.visibility(owner, True)["id"]
        route = f"{PROFILES}/{identity}"
        visible = viewer.get(route)
        self.assertEqual(200, visible.status_code)
        self.assertEqual(PROFILE_PRIVATE["Cache-Control"], visible.headers["Cache-Control"])
        self.assertEqual({
            "profile": {"id": identity, "display_name": "Projection owner", "following": False},
            "activity": {"totals": {"spells_cast": 5, "stack_copies": 0}, "analyzed_games": 3, "pending_games": 1,
                         "unavailable_games": 0, "progression": {"level": 2, "xp": 75, "level_start_xp": 50,
                                                                "next_level_xp": 100}},
        }, visible.json())
        self.assertEqual([guest_id], self.metrics.reads)

        def opt_out(target):
            with self.store._connection(write=True) as connection:
                connection.execute("UPDATE profile_social SET is_public = 0 WHERE guest_id = ?", (target,))

        self.metrics.before_return = opt_out
        withdrawn = viewer.get(route)
        self.assertEqual((404, {"detail": "Public profile not found."}), (withdrawn.status_code, withdrawn.json()))
        self.assertEqual([guest_id, guest_id], self.metrics.reads)
        self.assertEqual([], viewer.get(PROFILES, params={"q": "Projection owner"}).json()["profiles"])
