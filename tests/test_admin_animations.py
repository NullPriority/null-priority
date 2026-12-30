"""Animation review is a private catalog, not a live game or a source of actions."""

import json
import unittest

from tests import test_server_app as fixture


ROUTE = "/api/v1/admin/animations/"
SCENES = ROUTE + "scenes"
NOTES = ROUTE + "notes"
NOTE = {"scene_id": "engine/raid-bombardment/step1", "revision": 0, "view": "spectator",
        "map": "tide", "text": "The first impact should land before the second."}


class AnimationReviewTests(unittest.TestCase):
    setUp = fixture.ServerApplicationTests.setUp
    tearDown = fixture.ServerApplicationTests.tearDown
    restart_client = fixture.ServerApplicationTests.restart_client
    guest = fixture.ServerApplicationTests.guest
    auth = staticmethod(fixture.ServerApplicationTests.auth)

    def admin(self, label):
        token, _ = self.guest(label)
        store = self.client.app.state.runtime.store
        owner = store.authenticate(token)["guest_id"]
        with store._connection(write=True) as db:
            db.execute("""INSERT OR IGNORE INTO access_roles VALUES
                       ('review-team','Review team','["admin.manage_roles","account.read"]')""")
            db.execute("INSERT INTO access_grants(guest_id,role_id) VALUES (?,'review-team')", (owner,))
        return self.auth(token)

    def test_animation_review_requires_global_access_on_every_request(self):
        guest, _ = self.guest("Visitor")
        for path in (SCENES, NOTES):
            self.assertEqual(self.client.get(path, headers=self.auth(guest)).status_code, 403)
        admin = self.admin("Review admin")
        self.assertEqual(self.client.put(NOTES, json=NOTE).status_code, 403)
        self.assertEqual(self.client.put(NOTES, headers=self.auth(guest), json=NOTE).status_code, 403)
        self.assertEqual(self.client.get(NOTES, headers=admin).json(), {"notes": []})
        with self.client.app.state.runtime.store._connection(write=True) as db:
            db.execute("UPDATE access_roles SET permissions_json='[\"account.read\"]' WHERE role_id='review-team'")
        self.assertEqual(self.client.put(NOTES, headers=admin, json=NOTE).status_code, 403)
        self.assertEqual(self.client.get(SCENES, headers=admin).status_code, 403)

    def test_private_examples_use_only_public_observations_without_creating_rooms(self):
        headers = self.admin("Animation reviewer")
        reply = self.client.get(SCENES, headers=headers)
        self.assertEqual(reply.status_code, 200)
        self.assertIn("no-store", reply.headers["cache-control"])
        data = reply.json()
        self.assertEqual(data["version"], 1)
        self.assertTrue({"beast-within", "end-the-festivities", "raid-bombardment"} <= {c["id"] for c in data["cases"]})
        self.assertTrue(data["cards"])
        for scene in data["cases"]:
            for name, pair in scene["variants"].items():
                with self.subTest(scene=scene["id"], variant=name):
                    before, after = pair["before"], pair["after"]
                    self.assertEqual(after["baseViewHash"], before["viewHash"])
                    self.assertGreater(after["viewRevision"], before["viewRevision"])
                    for frame in (before, after):
                        self.assertEqual(frame["principal"], "spectator")
                        self.assertIsNone(frame["decision"])
                        self.assertTrue(all(e["pub"] is True for e in frame["events"]))
                        for visible in frame["state"]["players"].values():
                            self.assertNotIn("hand", visible)
                            self.assertNotIn("known_hand", visible)
                        self.assertNotIn('"cap":', json.dumps(frame))
        with self.client.app.state.runtime.store._connection() as db:
            self.assertEqual(db.execute("SELECT count(*) FROM rooms").fetchone()[0], 0)

    def test_notes_are_shared_durable_and_protected_against_stale_updates_after_clear(self):
        author, peer = self.admin("Author"), self.admin("Peer")
        save = self.client.put(NOTES, headers=author, json=NOTE)
        self.assertEqual(save.status_code, 200)
        self.assertIn("no-store", save.headers["cache-control"])
        self.assertEqual(save.json()["revision"], 1)
        self.restart_client()
        self.assertEqual(self.client.get(NOTES, headers=peer).json()["notes"], [save.json()])
        self.assertEqual(self.client.put(NOTES, headers=peer, json=NOTE).status_code, 409)
        for patch in (dict(revision=True), dict(scene_id=""), dict(text="x" * 4001), dict(extra="x")):
            with self.subTest(field=next(iter(patch))):
                self.assertEqual(self.client.put(NOTES, headers=author, json={**NOTE, **patch}).status_code, 422)
        other = {**NOTE, "scene_id": "engine/raid-bombardment/step2"}
        self.assertEqual(self.client.put(NOTES, headers=peer, json=other).status_code, 200)
        clear = self.client.put(NOTES, headers=author, json={**NOTE, "text": "", "revision": 1})
        self.assertEqual(clear.json()["revision"], 2)
        self.assertEqual(self.client.put(NOTES, headers=peer, json=NOTE).status_code, 409)
        fresh = self.client.get(NOTES, headers=peer).json()["notes"]
        self.assertEqual([r["text"] for r in fresh], ["", other["text"]])
