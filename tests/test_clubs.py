"""Private club storage and request boundary tests using a disposable database."""

from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

from fastapi import FastAPI
from fastapi.testclient import TestClient

from server import clubs
from server.club_routes import register_club_routes
from server.request_auth import COOKIE_NAME, CSRF_COOKIE_NAME, PrivateResponseHeaders
from server.store import ServerStore, token_hash


_BROWSER = {"Origin": "http://testserver", "X-CSRF-Token": "club-test-csrf"}
_NIGHT = {
    "title": "Commander night",
    "starts_at": "2034-11-03T19:30:00-05:00",
    "notes": "Bring a precon.",
}


class PrivateClubTests(unittest.TestCase):
    def setUp(self):
        self.path = Path(self.enterContext(TemporaryDirectory())) / "clubs.sqlite3"
        self.store = ServerStore(self.path)
        with self.store._connection(write=True) as connection:
            clubs.initialize_clubs(connection)
            clubs.initialize_clubs(connection)
        self.app = FastAPI()
        self.app.add_middleware(PrivateResponseHeaders)
        self.app.state.runtime = SimpleNamespace(store=self.store)
        register_club_routes(self.app)

    def player(self, name):
        user, token = self.store.create_guest(name)
        client = self.enterContext(TestClient(self.app, cookies={
            COOKIE_NAME: token, CSRF_COOKIE_NAME: _BROWSER["X-CSRF-Token"],
        }))
        return user["guest_id"], client

    def create(self, owner, name="Private club"):
        response = owner.post("/api/v1/clubs", headers=_BROWSER, json={"name": name})
        self.assertEqual(201, response.status_code, response.text)
        return response.json()["club_id"]

    def invite(self, owner, path):
        response = owner.post(path + "/invite", headers=_BROWSER)
        self.assertEqual(201, response.status_code, response.text)
        return response.json()["code"]

    def accept(self, guest, code):
        return guest.post("/api/v1/club-invites/accept", headers=_BROWSER, json={"code": code})

    def test_only_explicit_invite_acceptance_creates_durable_private_membership(self):
        _, owner = self.player("Club owner")
        guest_id, guest = self.player("Club guest")
        _, outsider = self.player("Outsider")
        anonymous = self.enterContext(TestClient(self.app))
        club_id = self.create(owner, "Library friends")
        path = "/api/v1/clubs/" + club_id
        self.assertEqual(401, anonymous.get(path).status_code)
        self.assertEqual({"clubs": []}, guest.get("/api/v1/me/clubs").json())
        self.assertEqual(404, guest.get(path).status_code)
        self.assertEqual(403, owner.post(path + "/invite", headers={"Origin": "http://testserver"}).status_code)
        self.assertEqual(403, owner.post(path + "/invite", headers={**_BROWSER, "Origin": "https://foreign.invalid"}).status_code)

        first = self.invite(owner, path)
        preview = guest.post("/api/v1/club-invites/preview", headers=_BROWSER, json={"code": first})
        self.assertEqual({"name": "Library friends"}, preview.json())
        self.assertEqual("no-store", preview.headers["Cache-Control"])
        self.assertEqual(404, guest.get(path).status_code)
        code = self.invite(owner, path)
        self.assertNotEqual(first, code)
        with self.store._connection() as connection:
            row = connection.execute("SELECT code_hash FROM private_club_invites").fetchone()
            self.assertEqual(token_hash(code), row["code_hash"])
        self.assertEqual(404, self.accept(guest, first).status_code)
        self.assertEqual({"club_id": club_id}, self.accept(owner, code).json())
        self.assertEqual({"club_id": club_id}, self.accept(guest, code).json())
        self.assertEqual(404, self.accept(outsider, code).status_code)
        self.assertEqual(404, outsider.get(path).status_code)

        reopened = ServerStore(self.path)
        self.assertEqual([{"id": club_id, "name": "Library friends", "role": "member"}],
                         clubs.list_clubs(reopened, guest_id))
        created = guest.get(path).json()["club"]
        self.assertEqual("member", created["role"])
        self.assertEqual([], created["nights"])
        self.assertNotIn("invite_expires_at", created)
        self.assertNotIn(guest_id, str(created))
        self.assertEqual(200, guest.delete(path + "/membership", headers=_BROWSER).status_code)
        self.assertEqual(404, guest.get(path).status_code)
        self.assertEqual(404, self.accept(guest, code).status_code)

    def test_role_changes_grant_only_schedule_authority_and_removal_ends_access(self):
        _, owner = self.player("Club host")
        _, guest = self.player("Club organizer")
        _, outsider = self.player("Other host")
        club_id = self.create(owner)
        path = "/api/v1/clubs/" + club_id
        code = self.invite(owner, path)
        self.assertEqual(200, self.accept(guest, code).status_code)
        member = next(row for row in owner.get(path).json()["club"]["members"] if row["role"] == "member")
        member_path = path + "/members/" + member["id"]
        self.assertEqual(403, guest.post(path + "/nights", headers=_BROWSER, json=_NIGHT).status_code)
        self.assertEqual(403, guest.put(member_path, headers=_BROWSER, json={"role": "moderator"}).status_code)
        self.assertEqual(422, owner.put(member_path, headers=_BROWSER, json={"role": "owner"}).status_code)
        self.assertEqual(422, owner.post(path + "/nights", headers=_BROWSER, json={
            **_NIGHT, "starts_at": "2034-11-03T19:30:00",
        }).status_code)
        self.assertEqual(200, owner.put(member_path, headers=_BROWSER, json={"role": "moderator"}).status_code)
        self.assertEqual("moderator", guest.get(path).json()["club"]["role"])
        self.assertEqual(403, guest.post(path + "/invite", headers=_BROWSER).status_code)
        self.assertEqual(403, guest.delete(member_path, headers=_BROWSER).status_code)

        scheduled = guest.post(path + "/nights", headers=_BROWSER, json=_NIGHT)
        self.assertEqual(201, scheduled.status_code, scheduled.text)
        night_id = scheduled.json()["night_id"]
        night_path = path + "/nights/" + night_id
        self.assertEqual("2034-11-04T00:30:00+00:00", owner.get(path).json()["club"]["nights"][0]["starts_at"])
        elsewhere = "/api/v1/clubs/" + self.create(outsider, "Other club")
        self.assertEqual(404, outsider.put(elsewhere + "/nights/" + night_id, headers=_BROWSER, json=_NIGHT).status_code)
        self.assertEqual(404, guest.get(elsewhere).status_code)
        self.assertEqual(200, guest.put(night_path, headers=_BROWSER, json={
            **_NIGHT, "title": "A later Commander night", "starts_at": "2034-11-04T22:00:00Z",
        }).status_code)
        self.assertEqual(200, guest.delete(night_path, headers=_BROWSER).status_code)
        cancelled = owner.get(path).json()["club"]["nights"][0]
        self.assertEqual("A later Commander night", cancelled["title"])
        self.assertIsNotNone(cancelled["cancelled_at"])
        self.assertEqual(409, guest.put(night_path, headers=_BROWSER, json=_NIGHT).status_code)
        self.assertEqual(200, owner.put(member_path, headers=_BROWSER, json={"role": "member"}).status_code)
        self.assertEqual(403, guest.post(path + "/nights", headers=_BROWSER, json=_NIGHT).status_code)
        self.assertEqual(200, owner.delete(member_path, headers=_BROWSER).status_code)
        self.assertEqual(404, guest.get(path).status_code)
        self.assertEqual({"clubs": []}, guest.get("/api/v1/me/clubs").json())

    def test_expired_revoked_and_system_account_invites_never_admit(self):
        _, owner = self.player("Club host")
        guest_id, guest = self.player("Club viewer")
        club_id = self.create(owner)
        path = "/api/v1/clubs/" + club_id
        expired = self.invite(owner, path)
        with self.store._connection(write=True) as connection:
            connection.execute("UPDATE private_club_invites SET expires_at=? WHERE club_id=?",
                               ("2001-01-01T00:00:00+00:00", club_id))
        self.assertEqual(404, self.accept(guest, expired).status_code)
        revoked = self.invite(owner, path)
        self.assertEqual(200, owner.delete(path + "/invite", headers=_BROWSER).status_code)
        self.assertEqual(404, self.accept(guest, revoked).status_code)
        valid = self.invite(owner, path)
        with self.store._connection(write=True) as connection:
            connection.execute("UPDATE guest_sessions SET is_system_account=1 WHERE guest_id=?", (guest_id,))
        self.assertEqual(403, self.accept(guest, valid).status_code)
        self.assertEqual(403, guest.get("/api/v1/me/clubs").status_code)
