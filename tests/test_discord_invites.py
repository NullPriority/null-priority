"""Synthetic principals only. Discord transport never leaves this process."""

from pathlib import Path
from tempfile import TemporaryDirectory
from time import time
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch
from uuid import uuid4

from fastapi import FastAPI
from fastapi.testclient import TestClient

from server import discord_invite_sender as sender, discord_invites as worker
from server.account_sessions import RESTORE_HEADER, _remembered_name
from server.discord_auth import DiscordIdentity
from server.profile_social import initialize_profile_social, register_profile_social_routes
from server.request_auth import COOKIE_NAME, CSRF_COOKIE_NAME, TAB_COOKIE_PREFIX
from server.room_presence import _pending_invites, initialize_room_presence, register_room_presence_routes
from server.room_routes import register_room_routes
from server.store import ServerStore

SOCIAL = "/api/v1/me/discord-social"
MEMBERSHIP = "/api/v1/me/discord-membership"
GUILD = "345678901234567890"
PREFERENCE = "/api/v1/me/discord-invites"
INBOX = "/api/v1/me/invites/"
IDENTITY = DiscordIdentity("123456789012345678", "Player")
HEADERS = {"Origin": "http://testserver", "X-CSRF-Token": "test"}
ORIGIN = "https://lobby.example.test"


class DiscordInvitesTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict("os.environ", MTG_DISCORD_LOBBY_URL=ORIGIN,
                                    MTG_DISCORD_CHANNEL_ID="234567890123456789", MTG_DISCORD_BOT_TOKEN="fixture",
                                    MTG_DISCORD_GUILD_ID=GUILD, MTG_DISCORD_PRIVATE_THREADS="1"))
        self.lookup = self.enterContext(patch.object(
            sender, "check_membership", return_value=sender.MembershipResult("member"),
        ))
        self.real_send = worker.threads.send
        self.online = Mock(side_effect=self.deliver_private)
        self.private = Mock(side_effect=self.deliver_private)
        self.enterContext(patch.object(
            worker.threads, "send",
            side_effect=lambda event, *args: (self.online if event.online else self.private)(event, *args),
        ))
        self.store = ServerStore(Path(self.enterContext(TemporaryDirectory())) / "test.sqlite3")
        with self.store._connection(write=True) as db:
            initialize_profile_social(db)
            initialize_room_presence(db)
            initialize_room_presence(db)
        self.app = FastAPI()
        self.app.state.runtime = SimpleNamespace(store=self.store)
        register_room_presence_routes(self.app)
        register_profile_social_routes(self.app)
        register_room_routes(self.app)
        owner, token = self.store.create_guest("Private host")
        self.owner = owner["guest_id"]
        self.host = self.client(token)
        self.target = self.login()
        self.guest = self.store.authenticate(self.target.cookies[COOKIE_NAME])["guest_id"]
        self.room, self.code = self.new_room()
        self.assertEqual([], self.inbox(self.target))
        self.player = self.host.get(f"/api/v1/rooms/{self.room}/online-players").json()["players"][0]["id"]

    def new_room(self):
        room, code = self.store.create_room(self.owner, seed=1, player_count=4, visibility="invite")
        return room["room_id"], code

    def client(self, token):
        client = TestClient(self.app, headers=HEADERS, cookies={COOKIE_NAME: token, CSRF_COOKIE_NAME: "test"})
        self.addCleanup(client.close)
        return client

    def login(self, identity=IDENTITY):
        state, _ = self.store.create_discord_attempt(tab_id=uuid4().hex, link_credential=None)
        attempt = self.store.consume_discord_attempt(state)
        return self.client(self.store.discord_guest(identity, attempt=attempt))

    def inbox(self, client, key=None):
        response = client.post("/api/v1/me/presence", json={
            "available": True, "allow_private_profile": True, "target_invite_id": key,
        })
        self.assertEqual(200, response.status_code, response.text)
        return response.json()["invites"]

    def enable(self):
        response = self.target.put(PREFERENCE, json={"enabled": True})
        self.assertEqual({"enabled": True, "available": True}, response.json())

    def invite(self, room=None):
        result = self.host.post(f"/api/v1/rooms/{room or self.room}/player-invites",
                                json={"player_id": self.player, "kind": "seat"})
        self.assertEqual({"invited": True}, result.json())
        self.online.assert_not_called()
        return self.inbox(self.target)[-1]["id"]

    def dispatch(self, offset=0):
        with patch.object(worker, "time", return_value=time() + offset):
            worker.deliver_one(self.store, _pending_invites)

    def social_pair(self, *, offline=True, notices=True):
        self.enterContext(patch.dict("os.environ", MTG_DISCORD_PRIVATE_THREADS="1", MTG_DISCORD_PRESENCE="1"))
        self.present = self.enterContext(patch.object(type(self.store.discord_presence), "online", return_value=True))
        self.host = self.login(DiscordIdentity("456789012345678901", "Host"))
        self.owner = self.store.authenticate(self.host.cookies[COOKIE_NAME])["guest_id"]
        self.room, self.code = self.new_room()
        profile = self.target.get("/api/v1/me/profile/community").json()["profile"]["id"]
        self.request = f"/api/v1/profiles/{profile}/friend"
        self.picker = f"/api/v1/rooms/{self.room}/online-players?kind=seat"
        self.post = f"/api/v1/rooms/{self.room}/player-invites"
        self.target.post("/api/v1/me/presence", json={"available": False})
        self.options = {"offline_invites": offline, "friend_requests": notices}
        self.assertEqual(200, self.target.put(SOCIAL, json=self.options).status_code)
        key = self.host.put(self.request).json()["friendship"]["id"]
        self.relation = "/api/v1/me/profile/friends/" + key
        self.body = {"player_id": key, "kind": "seat"}
        return key

    def deliver_private(self, event, revalidate, reserve, remember):
        self.assertTrue(revalidate())
        self.assertTrue(reserve())
        self.assertFalse(reserve())
        self.assertTrue(revalidate())
        return sender.DeliveryResult("sent")

    def test_private_outbox_and_thread_transport_share_the_reserved_attempt(self):
        import json
        from http.client import HTTPResponse
        from unittest.mock import MagicMock

        def response(data=None, status=200):
            reply = MagicMock(spec=HTTPResponse)
            reply.__enter__.return_value = reply
            reply.status = status
            reply.getheader.return_value = None
            reply.read.return_value = json.dumps(data).encode()
            return reply

        parent = "234567890123456789"
        recipient = IDENTITY.provider_id
        channels = ["678901234567890123", "789012345678901234"]

        def exchange(thread, final):
            created = {
                "id": thread, "type": 12, "guild_id": GUILD, "parent_id": parent,
                "owner_id": "890123456789012345", "member_count": 1,
                "thread_metadata": {"invitable": False, "archived": False, "locked": False},
            }
            return [
                response({"id": parent, "type": 0, "guild_id": GUILD, "permission_overwrites": []}),
                response({"user": {"id": recipient}, "roles": []}),
                response([{"id": GUILD, "permissions": "1024"}]), response(created),
                response(status=204), response({"id": thread, "user_id": recipient}),
                response(dict(created, member_count=2)), final,
            ]

        with patch.object(worker.threads, "HTTPSConnection", autospec=True) as https:
            send_private = self.real_send
            key = self.social_pair()
            self.private.side_effect = send_private
            self.enable()
            connection = https.return_value
            connection.getresponse.side_effect = [
                *exchange(channels[0], response()), *exchange(channels[1], TimeoutError()),
            ]
            self.dispatch()
            self.assertEqual(200, self.target.put(self.relation + "/accept").status_code)
            self.assertEqual(200, self.host.post(self.post, json=self.body).status_code)
            pending, = self.inbox(self.target)
            self.dispatch(31)
            self.dispatch(95)
            self.online.assert_not_called()
            self.assertEqual(2, self.private.call_count)
            calls = [call.args for call in connection.request.call_args_list]
            self.assertEqual(16, len(calls))
            for offset, thread, fragment in (
                (0, channels[0], "friend-requests/" + key),
                (8, channels[1], "invitations/" + pending["id"]),
            ):
                self.assertEqual(
                    ("PUT", f"/api/v10/channels/{thread}/thread-members/{recipient}"),
                    calls[offset + 4][:2],
                )
                method, path, raw, _ = calls[offset + 7]
                self.assertEqual(("POST", f"/api/v10/channels/{thread}/messages"), (method, path))
                body = json.loads(raw)
                self.assertTrue(body["content"].endswith("\n" + ORIGIN + "/#/" + fragment))
                self.assertEqual({"parse": [], "users": [recipient]}, body["allowed_mentions"])
                self.assertNotIn(self.code, body["content"])
            with self.store._connection() as db:
                self.assertEqual(0, db.execute("SELECT COUNT(*) FROM discord_social_queue").fetchone()[0])
            # Keep the membership check on the same timeline as the two simulated dispatches.
            with patch.object(worker, "time", return_value=time() + 96):
                self.assertEqual(200, self.target.post(INBOX + pending["id"] + "/accept").status_code)

    def test_private_request_link_is_not_authority_and_stale_decline_cannot_unfriend(self):
        key = self.social_pair()
        self.assertEqual("sent", self.host.put(self.request).json()["friendship"]["status"])
        stranger = self.login(DiscordIdentity("567890123456789012", "Player"))
        body = {"available": False, "target_friend_id": key}
        self.assertEqual([], stranger.post("/api/v1/me/presence", json=body).json()["friends"])
        self.assertEqual(404, stranger.put(self.relation + "/accept").status_code)
        self.assertEqual(403, self.host.put(self.relation + "/accept").status_code)
        incoming, = self.target.post("/api/v1/me/presence", json=body).json()["friends"]
        self.assertEqual((key, "received"), (incoming["id"], incoming["status"]))
        self.assertNotIn(IDENTITY.provider_id, str(incoming))
        self.dispatch()
        self.dispatch(31)
        self.private.assert_called_once()
        self.assertEqual(ORIGIN + "/#/friend-requests/" + key, self.private.call_args.args[0].lobby_url)
        self.online.assert_not_called()
        self.assertEqual(200, self.target.put(self.relation + "/accept").status_code)
        self.assertEqual(404, self.target.delete(self.relation + "?expected=received").status_code)
        self.assertEqual(200, self.host.delete(self.relation + "?expected=accepted").status_code)

    def test_withdrawal_expiry_and_reissue_cancel_old_private_request(self):
        original = self.social_pair()
        self.assertEqual(200, self.host.delete(self.relation + "?expected=sent").status_code)
        self.assertEqual(404, self.target.put(self.relation + "/accept").status_code)
        another = self.host.put(self.request).json()["friendship"]["id"]
        self.assertNotEqual(another, original)
        with self.store._connection(write=True) as db:
            db.execute("UPDATE profile_friendships SET requested_at = '2000-01-01' WHERE friendship_id = ?", (another,))
        self.assertEqual(404, self.target.put("/api/v1/me/profile/friends/" + another + "/accept").status_code)
        self.assertEqual([], self.target.get("/api/v1/me/profile/community").json()["friends"])
        self.dispatch()
        self.private.assert_not_called()
        self.assertNotEqual(another, self.host.put(self.request).json()["friendship"]["id"])

    def test_offline_requires_recipient_consent_links_and_membership_at_every_step(self):
        key = self.social_pair(offline=False, notices=False)
        self.enable()
        self.assertEqual([], self.host.get(self.picker).json()["players"])
        self.assertEqual(404, self.host.post(self.post, json=self.body).status_code)
        self.assertEqual(200, self.target.put(self.relation + "/accept").status_code)
        options = {**self.options, "offline_invites": True}
        self.assertEqual([], self.host.get(self.picker).json()["players"])
        self.assertEqual(200, self.target.put(SOCIAL, json=options).status_code)
        self.assertTrue(self.host.get(SOCIAL).json()["offline_invites"])
        player, = self.host.get(self.picker).json()["players"]
        self.assertEqual({"id": key, "display_name": "Player", "friend": True,
                          "offline": True, "discord_online": True}, player)
        self.lookup.return_value = sender.MembershipResult("not_member")
        self.assertEqual(404, self.host.post(self.post, json=self.body).status_code)
        self.lookup.return_value = sender.MembershipResult("member")
        self.assertEqual(200, self.host.post(self.post, json=self.body).status_code)
        self.assertEqual(200, self.host.post(self.post, json=self.body).status_code)
        pending, = self.inbox(self.target)
        online, = self.host.get(self.picker).json()["players"]
        self.assertNotIn("offline", online)
        self.assertNotEqual(key, online["id"])
        self.dispatch()
        self.dispatch(31)
        self.private.assert_called_once()
        event = self.private.call_args.args[0]
        self.assertEqual(ORIGIN + "/#/invitations/" + pending["id"], event.lobby_url)
        self.assertFalse(event.friend_request)
        self.online.assert_not_called()
        self.lookup.return_value = sender.MembershipResult("not_member")
        self.assertEqual(404, self.target.post(INBOX + pending["id"] + "/accept").status_code)
        self.lookup.return_value = sender.MembershipResult("member")
        self.assertEqual(200, self.target.post(INBOX + pending["id"] + "/accept").status_code)
        self.assertEqual(404, self.target.post(INBOX + pending["id"] + "/accept").status_code)

    def test_unfriend_or_optout_cancels_queued_private_invite(self):
        self.social_pair(notices=False)
        self.target.put(self.relation + "/accept")
        self.host.post(self.post, json=self.body)
        pending, = self.inbox(self.target)
        self.assertEqual(200, self.target.put(SOCIAL, json={**self.options, "offline_invites": False}).status_code)
        self.assertEqual([], self.inbox(self.target))
        self.assertEqual(404, self.target.post(INBOX + pending["id"] + "/accept").status_code)
        self.target.post("/api/v1/me/presence", json={"available": False})
        self.target.put(SOCIAL, json=self.options)
        self.host.post(self.post, json=self.body)
        another, = self.inbox(self.target)
        self.target.delete(self.relation)
        self.dispatch()
        self.assertEqual(404, self.target.post(INBOX + another["id"] + "/accept").status_code)
        self.private.assert_not_called()
        self.online.assert_not_called()

    def test_private_delivery_fails_closed_on_membership_change_or_unknown_outcome(self):
        self.social_pair()
        self.lookup.return_value = sender.MembershipResult("not_member")
        self.dispatch()
        self.private.assert_not_called()
        self.host.delete(self.relation)
        self.host.put(self.request)
        self.lookup.return_value = sender.MembershipResult("member")

        def interrupted(event, revalidate, reserve, remember):
            self.assertTrue(reserve())
            raise TimeoutError

        self.private.side_effect = interrupted
        with self.assertRaises(TimeoutError):
            self.dispatch()
        self.dispatch(65)
        self.private.assert_called_once()
        self.online.assert_not_called()

    def test_offline_replacement_never_inherits_online_delivery(self):
        self.social_pair(notices=False)
        self.target.put(self.relation + "/accept")
        self.enable()
        self.inbox(self.target)
        online, = self.host.get(self.picker).json()["players"]
        self.host.post(self.post, json={"player_id": online["id"], "kind": "seat"})
        self.target.post("/api/v1/me/presence", json={"available": False})
        with self.store._connection(write=True) as db:
            self.assertEqual(1, db.execute("SELECT COUNT(*) FROM discord_invite_queue").fetchone()[0])
            db.execute("UPDATE room_player_invites SET expires_at = '2000-01-01'")
        self.assertEqual(200, self.host.post(self.post, json=self.body).status_code)
        self.dispatch()
        self.dispatch(31)
        self.private.assert_called_once()
        self.online.assert_not_called()

    def test_private_notice_drops_on_consent_change_during_verification(self):
        self.social_pair()

        def opt_out(*args):
            self.target.put(SOCIAL, json={**self.options, "friend_requests": False})
            return sender.MembershipResult("member")

        self.lookup.side_effect = opt_out
        self.dispatch()
        self.private.assert_not_called()
        self.online.assert_not_called()
        self.assertEqual(200, self.target.put(self.relation + "/accept").status_code)

    def test_unlink_cannot_restore_invitation_by_relinking(self):
        self.social_pair(notices=False)
        self.target.put(self.relation + "/accept")
        self.assertEqual(200, self.host.post(self.post, json=self.body).status_code)
        with self.store._connection(write=True) as db:
            db.execute("DELETE FROM guest_discord_identities WHERE guest_id = ?", (self.guest,))
            self.assertEqual(0, db.execute("SELECT COUNT(*) FROM room_player_invites").fetchone()[0])
        self.dispatch()
        self.private.assert_not_called()

    def test_logout_during_member_check_invalidates_invitation(self):
        self.social_pair(notices=False)
        self.target.put(self.relation + "/accept")

        def logout(*args):
            self.store.revoke_session(self.host.cookies[COOKIE_NAME])
            return sender.MembershipResult("member")

        self.lookup.side_effect = logout
        self.assertEqual(401, self.host.post(self.post, json=self.body).status_code)
        self.assertEqual([], self.inbox(self.target))

    def test_private_preferences_and_no_public_fallback(self):
        self.assertEqual(403, self.host.get(SOCIAL).status_code)
        options = {"offline_invites": False, "friend_requests": False}
        self.assertEqual(422, self.target.put(SOCIAL, json={**options, "offline_invites": 1}).status_code)
        self.assertEqual(403, self.target.put(SOCIAL, headers={"Origin": "https://elsewhere.example"}, json=options).status_code)
        with patch.dict("os.environ", MTG_DISCORD_PRIVATE_THREADS=""):
            self.assertEqual(200, self.target.put(SOCIAL, json={**options, "friend_requests": True}).status_code)
            self.assertFalse(self.target.get(SOCIAL).json()["private_notices"])
        self.social_pair(notices=False)
        self.target.put(self.relation + "/accept")
        self.enable()
        with patch.dict("os.environ", MTG_DISCORD_PRIVATE_THREADS=""):
            self.assertEqual(200, self.host.post(self.post, json=self.body).status_code)
            self.assertEqual(1, len(self.inbox(self.target)))
            self.dispatch()
        self.dispatch()
        self.online.assert_not_called()
        self.private.assert_not_called()

    def test_membership_uses_only_the_authenticated_link_and_is_private(self):
        self.assertEqual(401, self.client("").get(MEMBERSHIP).status_code)
        self.assertEqual({"status": "unlinked"}, self.host.get(MEMBERSHIP).json())
        for key in ("MTG_DISCORD_GUILD_ID", "MTG_DISCORD_BOT_TOKEN"):
            with patch.dict("os.environ", {key: ""}):
                self.assertEqual({"status": "unknown"}, self.target.get(MEMBERSHIP).json())
        self.lookup.assert_not_called()
        response = self.target.get(MEMBERSHIP, params={"user_id": self.owner, "guild_id": "other"})
        self.assertEqual({"status": "member"}, response.json())
        self.assertEqual("private, no-store", response.headers["Cache-Control"])
        self.assertEqual({"status": "member"}, self.login().get(MEMBERSHIP).json())
        self.lookup.assert_called_once_with(GUILD, IDENTITY.provider_id)
        self.online.assert_not_called()

    def test_membership_cache_never_crosses_profiles_guilds_or_link_changes(self):
        self.assertEqual({"status": "member"}, self.target.get(MEMBERSHIP).json())
        other = DiscordIdentity("456789012345678901", IDENTITY.display_name)
        switched = self.login(other)
        self.target.cookies.set(COOKIE_NAME, switched.cookies[COOKIE_NAME])
        self.lookup.return_value = sender.MembershipResult("not_member")
        self.assertEqual({"status": "not_member"}, self.target.get(MEMBERSHIP).json())
        self.lookup.assert_called_with(GUILD, other.provider_id)
        self.lookup.return_value = sender.MembershipResult("unknown")
        with patch.dict("os.environ", MTG_DISCORD_GUILD_ID="567890123456789012"):
            self.assertEqual({"status": "unknown"}, self.target.get(MEMBERSHIP).json())
        with self.store._connection(write=True) as db:
            db.execute("DELETE FROM guest_discord_identities WHERE provider_id = ?", (other.provider_id,))
        self.assertEqual({"status": "unlinked"}, self.target.get(MEMBERSHIP).json())

    def test_membership_rechecks_authentication_after_inflight_logout(self):
        def logout(*args):
            self.store.revoke_session(self.target.cookies[COOKIE_NAME])
            return sender.MembershipResult("member")

        self.lookup.side_effect = logout
        self.assertEqual(401, self.target.get(MEMBERSHIP).status_code)

    def test_membership_rechecks_link_and_rejects_parallel_lookups(self):
        def unlink(*args):
            self.assertEqual({"status": "unknown"}, self.target.get(MEMBERSHIP).json())
            with self.store._connection(write=True) as db:
                db.execute("DELETE FROM guest_discord_identities WHERE guest_id = ?", (self.guest,))
            return sender.MembershipResult("not_member")

        self.lookup.side_effect = unlink
        self.assertEqual({"status": "unknown"}, self.target.get(MEMBERSHIP).json())
        self.lookup.assert_called_once()

    def test_membership_transient_errors_and_cooldown_are_shared_with_sends(self):
        self.enable()
        self.invite()
        self.lookup.return_value = sender.MembershipResult("unknown", 12)
        self.assertEqual({"status": "unknown"}, self.target.get(MEMBERSHIP).json())
        self.dispatch(6)
        self.online.assert_not_called()
        self.online.side_effect = None
        self.online.return_value = sender.DeliveryResult("sent", 8)
        self.dispatch(13)
        self.online.assert_called_once()
        self.lookup.return_value = sender.MembershipResult("not_member")
        with patch.object(worker, "time", return_value=time() + 16):
            self.assertEqual({"status": "unknown"}, self.target.get(MEMBERSHIP).json())
        self.lookup.assert_called_once()
        with patch.object(worker, "time", return_value=time() + 22):
            self.assertEqual({"status": "not_member"}, self.target.get(MEMBERSHIP).json())
        self.lookup.return_value = sender.MembershipResult("member")
        with patch.object(worker, "time", return_value=time() + 53):
            self.assertEqual({"status": "member"}, self.target.get(MEMBERSHIP).json())

    def test_private_opt_out_requires_link_origin_csrf_and_strict_boolean(self):
        self.assertEqual({"enabled": True, "available": True}, self.target.get(PREFERENCE).json())
        self.assertEqual(200, self.target.put(PREFERENCE, json={"enabled": False}).status_code)
        self.assertEqual(403, self.host.put(PREFERENCE, json={"enabled": True}).status_code)
        for headers in ({"X-CSRF-Token": "bad"}, {"Origin": "https://foreign.example.test"}):
            self.assertEqual(403, self.target.put(PREFERENCE, headers=headers, json={"enabled": True}).status_code)
        for body in ({"enabled": 1}, {"enabled": True, "recipient_id": IDENTITY.provider_id}):
            self.assertEqual(422, self.target.put(PREFERENCE, json=body).status_code)
        self.assertEqual(403, self.target.post(f"/api/v1/rooms/{self.room}/player-invites",
                                               json={"player_id": self.player, "kind": "seat"}).status_code)
        self.invite()
        self.enable()
        self.dispatch()
        self.online.assert_not_called()

    def test_private_locator_is_not_a_credential_even_for_other_members(self):
        self.enable()
        key = self.invite()
        self.assertEqual(key, self.invite())
        self.dispatch()
        self.dispatch(31)
        self.online.assert_called_once()
        self.assertEqual(self.online.call_args.args[0], sender.InviteEvent(
            IDENTITY.provider_id, f"{ORIGIN}/#/invitations/{key}", key, self.inbox(self.target)[0]["expires_at"],
            online=True,
        ))
        path = INBOX + key
        other, token = self.store.create_guest("Visitor")
        visitor = self.client(token)
        self.assertEqual([], self.inbox(visitor))
        for name, body in (("join", {"invite_code": key, "seat": "B"}), ("watch", {"invite_code": key})):
            self.assertEqual(404, visitor.post("/api/v1/rooms/" + name, json=body).status_code)
        self.assertEqual(404, visitor.post(path + "/accept").status_code)
        self.store.join_room(other["guest_id"], invite_code=self.code, seat="B")
        for wrong in (visitor, self.host):
            self.assertEqual(404, wrong.delete(path).status_code)
            response = wrong.post(path + "/accept")
            self.assertEqual(404, response.status_code)
            self.assertNotIn(self.room, response.text)
        self.store.revoke_session(self.target.cookies[COOKIE_NAME])
        self.assertEqual(401, self.target.post(path + "/accept").status_code)
        self.target.cookies.set(COOKIE_NAME, token)
        self.assertEqual(404, self.target.post(path + "/accept").status_code)
        same_player = self.login()
        result = same_player.post(path + "/accept")
        self.assertEqual(self.room, result.json()["room"]["room_id"])
        self.assertEqual(404, same_player.post(path + "/accept").status_code)

    def test_opt_out_drops_queued_work_even_if_configuration_disappears(self):
        self.enable()
        self.invite()
        with patch.dict("os.environ", MTG_DISCORD_BOT_TOKEN=""):
            self.assertEqual({"enabled": False, "available": False},
                             self.target.put(PREFERENCE, json={"enabled": False}).json())
            self.assertEqual({"enabled": True, "available": False},
                             self.target.put(PREFERENCE, json={"enabled": True}).json())
        self.enable()
        self.dispatch()
        self.online.assert_not_called()

    def test_dismissal_and_expiry_prevent_both_delivery_and_acceptance(self):
        self.enable()
        key = self.invite()
        self.assertEqual(200, self.target.delete(INBOX + key).status_code)
        self.assertEqual(404, self.target.post(INBOX + key + "/accept").status_code)
        expired = self.invite()
        with self.store._connection(write=True) as db:
            db.execute("UPDATE room_player_invites SET expires_at = '2000-01-01T00:00:00+00:00'")
        self.assertEqual(404, self.target.post(INBOX + expired + "/accept").status_code)
        self.dispatch()
        self.online.assert_not_called()
        replacement = self.invite()
        self.assertNotEqual(expired, replacement)
        self.dispatch()
        self.assertEqual(replacement, self.online.call_args.args[0].invite_id)

    def test_revoked_sender_invalidates_delivery_and_invitation(self):
        self.enable()
        key = self.invite()
        self.store.leave_room(self.room, self.owner)
        self.dispatch()
        self.online.assert_not_called()
        self.assertEqual(404, self.target.post(INBOX + key + "/accept").status_code)

    def test_disconnected_identity_cancels_pending_delivery(self):
        self.enable()
        self.invite()
        with self.store._connection(write=True) as db:
            db.execute("DELETE FROM guest_discord_identities WHERE guest_id = ?", (self.guest,))
        self.dispatch()
        self.online.assert_not_called()

    def test_rate_limit_holds_other_invites_and_reuses_event(self):
        self.enable()
        first = self.invite()
        second = self.invite(self.new_room()[0])
        self.online.side_effect = [sender.DeliveryResult("retry", 10), sender.DeliveryResult("sent"),
                                 sender.DeliveryResult("sent")]
        for offset in (0, 5, 11, 12, 42, 90):
            self.dispatch(offset)
        self.assertEqual([first, second, first], [call.args[0].invite_id for call in self.online.call_args_list])
        self.assertEqual(self.online.call_args_list[0].args[0], self.online.call_args_list[-1].args[0])

    def test_delivery_and_prompt_beyond_first_page_still_require_exact_recipient(self):
        self.assertEqual(200, self.target.put(PREFERENCE, json={"enabled": False}).status_code)
        for index in range(20):
            guest, token = self.store.create_guest(f"Host {index}")
            room, _ = self.store.create_room(guest["guest_id"], seed=index, player_count=4, visibility="invite")
            response = self.client(token).post(f"/api/v1/rooms/{room['room_id']}/player-invites",
                                               json={"player_id": self.player, "kind": "seat"})
            self.assertEqual({"invited": True}, response.json())
        self.enable()
        self.invite()
        with self.store._connection() as db:
            key = db.execute("SELECT invite_id FROM discord_invite_queue").fetchone()[0]
        ordinary = self.inbox(self.target)
        self.assertEqual(20, len(ordinary))
        self.assertNotIn(key, [entry["id"] for entry in ordinary])
        self.dispatch()
        self.online.assert_called_once()
        self.assertEqual(key, self.online.call_args.args[0].invite_id)
        self.assertEqual(IDENTITY.provider_id, self.online.call_args.args[0].recipient_id)
        correct = self.login()
        selected = self.inbox(correct, key)
        self.assertEqual(20, len(selected))
        self.assertEqual(key, selected[0]["id"])
        _, other = self.store.create_guest(IDENTITY.display_name)
        wrong = self.client(other)
        self.assertEqual([], self.inbox(wrong, key))
        self.assertEqual(404, wrong.post(INBOX + key + "/accept").status_code)
        signed_out = self.client("")
        self.assertEqual(401, signed_out.post("/api/v1/me/presence", json={
            "available": True, "target_invite_id": key,
        }).status_code)
        self.assertEqual(401, signed_out.post(INBOX + key + "/accept").status_code)
        self.assertEqual(self.room, correct.post(INBOX + key + "/accept").json()["room"]["room_id"])
        self.assertEqual(404, self.target.post(INBOX + key + "/accept").status_code)

    def test_requested_id_cannot_restore_expired_entry_or_inject_room_code(self):
        self.enable()
        key = self.invite()
        self.assertEqual(422, self.target.post("/api/v1/me/presence", json={
            "available": True, "target_invite_id": self.code,
        }).status_code)
        with self.store._connection(write=True) as db:
            db.execute("UPDATE room_player_invites SET expires_at = '2000-01-01T00:00:00+00:00'")
        self.assertEqual([], self.inbox(self.target, key))
        self.dispatch()
        self.online.assert_not_called()
        self.assertEqual(404, self.target.post(INBOX + key + "/accept").status_code)

    def test_transient_failure_has_bounded_attempts(self):
        self.enable()
        self.invite()
        self.online.side_effect = None
        self.online.return_value = sender.DeliveryResult("retry")
        for offset in (0, 3, 8, 17, 34, 67):
            self.dispatch(offset)
        self.assertEqual(5, self.online.call_count)

    def test_social_single_field_writes_preserve_other_tab_choices_and_invites(self):
        self.social_pair()
        self.assertEqual(200, self.target.put(self.relation + "/accept").status_code)
        previous = self.target.get(SOCIAL).json()
        self.assertTrue(previous["offline_invites"])
        # Another tab disables availability while the original dialog is open.
        self.assertEqual(200, self.target.put(SOCIAL, json={"offline_invites": False}).status_code)
        muted = self.target.put(SOCIAL, json={"notifications_enabled": False})
        self.assertEqual({**previous, "offline_invites": False, "notifications_enabled": False}, muted.json())
        self.assertEqual(200, self.target.put(SOCIAL, json={"offline_invites": True}).status_code)
        self.assertEqual(200, self.host.post(self.post, json=self.body).status_code)
        invite, = self.inbox(self.target)
        changed = self.target.put(SOCIAL, json={"friend_requests": False})
        self.assertEqual({**previous, "friend_requests": False, "notifications_enabled": False}, changed.json())
        self.assertEqual(changed.json(), self.target.get(SOCIAL).json())
        self.assertEqual(200, self.target.post(INBOX + invite["id"] + "/accept").status_code)

    def test_social_single_field_updates_remain_strict_and_authenticated(self):
        before = self.target.get(SOCIAL).json()
        for invalid in ({}, {"offline_invites": None}, {"friend_requests": 0}, {"private_notices": True}):
            self.assertEqual(422, self.target.put(SOCIAL, json=invalid).status_code)
        change = {"notifications_enabled": False}
        self.assertEqual(403, self.host.put(SOCIAL, json=change).status_code)
        self.assertEqual(403, self.target.put(SOCIAL, headers={"Origin": "https://elsewhere.example"},
                                              json=change).status_code)
        self.assertEqual(before, self.target.get(SOCIAL).json())

    def test_defaults_and_global_mute_are_durable_and_do_not_revoke_the_inbox(self):
        self.assertEqual({"available": True, "enabled": True}, self.target.get(PREFERENCE).json())
        self.assertTrue(self.target.get(SOCIAL).json()["notifications_enabled"])
        self.assertTrue(self.target.get(SOCIAL).json()["friend_requests"])
        key = self.invite()
        choices = {"offline_invites": False, "friend_requests": True}
        with self.store._connection() as db:
            self.assertEqual(1, db.execute("SELECT count(*) FROM discord_invite_queue").fetchone()[0])
        with patch.dict("os.environ", MTG_DISCORD_BOT_TOKEN=""):
            self.assertEqual(422, self.target.put(SOCIAL, json={**choices, "notifications_enabled": 0}).status_code)
            self.assertEqual(200, self.target.put(SOCIAL, json={**choices, "notifications_enabled": False}).status_code)
            self.assertFalse(self.target.put(SOCIAL, json=choices).json()["notifications_enabled"])
        with self.store._connection(write=True) as db:
            initialize_room_presence(db)
            self.assertEqual(0, db.execute("SELECT count(*) FROM discord_invite_queue").fetchone()[0])
        self.assertFalse(self.target.get(SOCIAL).json()["notifications_enabled"])
        self.assertEqual(key, self.inbox(self.target)[0]["id"])
        self.dispatch()
        self.online.assert_not_called()
        self.assertEqual(200, self.target.post(INBOX + key + "/accept").status_code)

    def test_global_mute_cancels_social_delivery_without_removing_offline_access(self):
        key = self.social_pair()
        opts = {**self.options, "notifications_enabled": False}
        self.assertEqual(200, self.target.put(SOCIAL, json=opts).status_code)
        self.dispatch()
        self.private.assert_not_called()
        self.assertEqual(200, self.target.put(self.relation + "/accept").status_code)
        self.assertEqual(200, self.host.post(self.post, json=self.body).status_code)
        with self.store._connection() as db:
            self.assertEqual(0, db.execute("SELECT count(*) FROM discord_social_queue").fetchone()[0])
        self.dispatch()
        self.private.assert_not_called()
        invite, = self.inbox(self.target)
        self.assertEqual(200, self.target.post(INBOX + invite["id"] + "/accept").status_code)

    def test_disabled_threads_and_unlinked_profiles_never_post_online(self):
        with patch.dict("os.environ", MTG_DISCORD_PRIVATE_THREADS="0"):
            key = self.invite()
            self.assertEqual({"enabled": True, "available": False}, self.target.get(PREFERENCE).json())
            self.dispatch()
        self.dispatch()
        self.online.assert_not_called()
        self.assertEqual(200, self.target.post(INBOX + key + "/accept").status_code)
        self.assertEqual({"enabled": False, "available": False}, self.host.get(PREFERENCE).json())
        self.assertFalse(hasattr(sender, "send_invite"))

    def test_online_revocation_and_reservation_survive_interruptions(self):
        key = self.invite()
        def revoked(event, valid, reserve, remember):
            self.assertTrue(valid())
            self.assertEqual(200, self.target.put(PREFERENCE, json={"enabled": False}).status_code)
            self.assertFalse(valid())
            self.assertFalse(reserve())
            return sender.DeliveryResult("failed")
        self.online.side_effect = revoked
        self.dispatch()
        self.enable()
        self.online.reset_mock()
        self.invite(self.new_room()[0])
        def interrupted(event, valid, reserve, remember):
            self.assertTrue(reserve())
            raise TimeoutError
        self.online.side_effect = interrupted
        with self.assertRaises(TimeoutError):
            self.dispatch(1)
        self.dispatch(70)
        self.online.assert_called_once()
        self.assertIn(key, [row["id"] for row in self.inbox(self.target)])

    def test_two_online_invites_create_two_private_threads_then_archive_after_acceptance(self):
        import json
        from test_discord_private_threads import _response
        from server import discord_notice_lifecycle as lifecycle

        parent = "234567890123456789"
        target = IDENTITY.provider_id
        ids = [self.invite(), self.invite(self.new_room()[0])]
        tids = ["678901234567890123", "789012345678901234"]
        def channel(thread, count=2):
            return {"id": thread, "type": 12, "guild_id": GUILD, "parent_id": parent,
                    "owner_id": "890123456789012345", "member_count": count,
                    "thread_metadata": {"invitable": False, "archived": False, "locked": False}}
        def exchange(thread):
            return [
                _response({"id": parent, "type": 0, "guild_id": GUILD, "permission_overwrites": []}),
                _response({"user": {"id": target}, "roles": []}), _response([{"id": GUILD, "permissions": "1024"}]),
                _response(channel(thread, 1), 201), _response(status=204),
                _response({"id": thread, "user_id": target}), _response(channel(thread)), _response(),
            ]

        self.online.side_effect = self.real_send
        with patch.object(worker.threads, "HTTPSConnection", autospec=True) as factory:
            client = factory.return_value
            client.getresponse.side_effect = [*exchange(tids[0]), *exchange(tids[1])]
            self.dispatch()
            self.dispatch(1)
            self.dispatch(31)
            self.dispatch(65)
            calls = [c.args for c in client.request.call_args_list]
            self.assertEqual(16, len(calls))
            for n, (thread, key) in enumerate(zip(tids, ids)):
                part = calls[n * 8:n * 8 + 8]
                self.assertEqual(("POST", f"/api/v10/channels/{parent}/threads"), part[3][:2])
                self.assertEqual(("PUT", f"/api/v10/channels/{thread}/thread-members/{target}"), part[4][:2])
                self.assertEqual(("POST", f"/api/v10/channels/{thread}/messages"), part[7][:2])
                body = json.loads(part[7][2])
                self.assertEqual({"parse": [], "users": [target]}, body["allowed_mentions"])
                self.assertEqual(body["content"], f"<@{target}> You've been invited to a game\n{ORIGIN}/#/invitations/{key}")
                self.assertNotIn(self.code, body["content"])
            self.assertEqual(200, self.target.post(INBOX + ids[0] + "/accept").status_code)
            current = channel(tids[0])
            archived = dict(current, thread_metadata={**current["thread_metadata"], "archived": True})
            client.getresponse.side_effect = [_response(current), _response(archived)]
            with patch.object(lifecycle, "time", return_value=time()+70):
                self.assertTrue(lifecycle.cleanup_one(self.store, _pending_invites, worker.threads.archive))
            self.assertEqual(("PATCH", f"/api/v10/channels/{tids[0]}"), client.request.call_args.args[:2])
            self.assertEqual({"archived": True}, json.loads(client.request.call_args.args[2]))
            self.assertEqual([ids[1]], [row["id"] for row in self.inbox(self.target)])

    def test_existing_links_receive_friend_notices_without_a_settings_write(self):
        self.host = self.login(DiscordIdentity("456789012345678901", "Host"))
        public = self.target.get("/api/v1/me/profile/community").json()["profile"]["id"]
        path = f"/api/v1/profiles/{public}/friend"
        key = self.host.put(path).json()["friendship"]["id"]
        self.dispatch()
        self.private.assert_called_once()
        notice = self.private.call_args.args[0]
        self.assertTrue(notice.friend_request)
        self.assertEqual(notice.recipient_id, IDENTITY.provider_id)
        self.assertEqual(notice.lobby_url, ORIGIN + "/#/friend-requests/" + key)
        self.assertEqual(200, self.target.delete("/api/v1/me/profile/friends/" + key + "?expected=received").status_code)

    def test_legacy_online_queue_migration_preserves_user_choice_and_stops_attempted_deliveries(self):
        with self.store._connection(write=True) as db:
            db.execute("DROP TABLE discord_invite_queue")
            db.execute("DROP TABLE discord_invite_preferences")
            db.execute("""CREATE TABLE discord_invite_preferences (
                guest_id TEXT PRIMARY KEY, provider_id TEXT UNIQUE, next_post REAL DEFAULT 0)""")
            db.execute("""CREATE TABLE discord_invite_queue (
                invite_id TEXT PRIMARY KEY, guest_id TEXT, attempts INTEGER DEFAULT 0, due REAL DEFAULT 0, first_attempt REAL)""")
            db.execute("INSERT INTO discord_invite_preferences VALUES (?, ?, 0)", (self.guest, IDENTITY.provider_id))
            db.execute("INSERT INTO discord_invite_queue VALUES (?, ?, 1, 0, ?)", ("f" * 32, self.guest, time()))
            worker.initialize(db)
            self.assertEqual(1, db.execute("SELECT reserved FROM discord_invite_queue").fetchone()[0])
            self.assertEqual(1, db.execute("SELECT enabled FROM discord_invite_preferences").fetchone()[0])
            db.execute("UPDATE discord_invite_preferences SET enabled = 0")
            worker.initialize(db)
        self.assertFalse(self.target.get(PREFERENCE).json()["enabled"])

    def test_no_app_and_no_confirmed_discord_presence_refuses_picker_and_stale_id(self):
        key = self.social_pair(notices=False)
        self.target.put(self.relation + "/accept")
        self.assertEqual(key, self.host.get(self.picker).json()["players"][0]["id"])
        self.present.return_value = False
        self.assertEqual([], self.host.get(self.picker).json()["players"])
        self.assertEqual(404, self.host.post(self.post, json=self.body).status_code)
        self.assertEqual([], self.inbox(self.target))
        # A fresh in-app listing remains sufficient, with or without the Gateway.
        row, = self.host.get(self.picker).json()["players"]
        self.assertNotIn("discord_online", row)
        self.assertNotEqual(key, row["id"])
        self.assertEqual(200, self.host.post(self.post, json={**self.body, "player_id": row["id"]}).status_code)

    def test_discord_disconnect_during_membership_lookup_cannot_write_an_invite(self):
        self.social_pair(notices=False)
        self.target.put(self.relation + "/accept")
        def disconnect(*args):
            self.present.return_value = False
            return sender.MembershipResult("member")
        self.lookup.side_effect = disconnect
        self.assertEqual(404, self.host.post(self.post, json=self.body).status_code)
        self.assertEqual([], self.inbox(self.target))

    def test_presence_default_and_recipient_opt_out_survive_initialization(self):
        from server.room_presence import _presence_targets

        self.assertTrue(self.target.get(SOCIAL).json()["offline_invites"])
        self.social_pair(notices=False)
        self.target.put(self.relation + "/accept")
        self.assertIn(IDENTITY.provider_id, _presence_targets(self.store))
        with patch.dict("os.environ", MTG_DISCORD_PRESENCE=""):
            self.assertEqual([], self.host.get(self.picker).json()["players"])
            self.assertEqual(404, self.host.post(self.post, json=self.body).status_code)
            reply = self.target.put(SOCIAL, json={**self.options, "offline_invites": False})
            self.assertFalse(reply.json()["offline_invites"])
        with self.store._connection(write=True) as db:
            initialize_room_presence(db)
        self.assertNotIn(IDENTITY.provider_id, _presence_targets(self.store))
        self.assertEqual(404, self.host.post(self.post, json=self.body).status_code)
        self.assertTrue(self.target.get(SOCIAL).json()["notifications_enabled"])

    def test_presence_loss_suppresses_queued_ping_but_does_not_destroy_existing_invite(self):
        self.social_pair(notices=False)
        self.target.put(self.relation + "/accept")
        self.assertEqual(200, self.host.post(self.post, json=self.body).status_code)
        self.present.return_value = False
        self.dispatch()
        self.private.assert_not_called()
        self.assertEqual(1, len(self.inbox(self.target)))

    def notice_tab(self, remembered=None, *, active=None):
        if not hasattr(self, "notice_app"):
            from server.account_routes import register_account_routes

            self.notice_app = FastAPI()
            self.notice_app.state.runtime = self.app.state.runtime
            register_account_routes(self.notice_app, SimpleNamespace(
                secure_cookies=True, discord_oauth=None, google_oidc=None, apple_oidc=None, email_auth=None,
            ))
            register_room_presence_routes(self.notice_app)
            register_profile_social_routes(self.notice_app)
        tab = uuid4().hex
        browser = TestClient(self.notice_app, base_url=ORIGIN, follow_redirects=False, headers={
            "Origin": ORIGIN, "Sec-Fetch-Site": "same-origin", "X-Commander-Tab": tab,
        })
        self.addCleanup(browser.close)
        if remembered is not None:
            browser.cookies.set(_remembered_name(True), remembered.cookies[COOKIE_NAME], domain="lobby.example.test")
        if active is not None:
            browser.cookies.set(TAB_COOKIE_PREFIX + tab, active.cookies[COOKIE_NAME], domain="lobby.example.test")
        return browser

    def notice_me(self, browser, intent, **extra):
        headers = [(RESTORE_HEADER, intent), *extra.items()]
        return browser.get("/api/v1/me", headers=headers)

    def assert_notice_denied(self, browser, intent, **extra):
        response = self.notice_me(browser, intent, **extra)
        self.assertIn(response.status_code, (400, 401))
        self.assertNotIn(TAB_COOKIE_PREFIX + browser.headers["X-Commander-Tab"], browser.cookies)
        self.assertNotIn("set-cookie", response.headers)
        self.assertNotIn(self.guest, response.text)
        self.assertNotIn(self.room, response.text)

    def test_invitation_restore_binds_new_tab_and_still_requires_explicit_csrf_acceptance(self):
        key = self.invite()
        tab = self.notice_tab(self.target)
        token = self.target.cookies[COOKIE_NAME]
        response = self.notice_me(tab, "invitation:" + key)
        self.assertEqual(200, response.status_code)
        self.assertEqual(self.guest, response.json()["guest"]["guest_id"])
        self.assertTrue(response.json()["guest"]["discord_linked"])
        self.assertIn("no-store", response.headers["cache-control"])
        self.assertEqual(ORIGIN + "/api/v1/me", str(response.request.url))
        self.assertNotIn(token, response.text)
        self.assertNotIn(self.code, response.text)
        name = TAB_COOKIE_PREFIX + tab.headers["X-Commander-Tab"]
        self.assertEqual(token, tab.cookies[name])
        cookie, = [v for v in response.headers.get_list("set-cookie") if v.startswith(name + "=")]
        for flag in ("httponly", "secure", "samesite=strict"):
            self.assertIn(flag, cookie.lower())
        accept = INBOX + key + "/accept"
        self.assertEqual(403, tab.post(accept).status_code)
        self.assertEqual(403, tab.post(accept, headers={"X-CSRF-Token": "wrong"}).status_code)
        self.assertEqual([key], [row["id"] for row in self.inbox(self.target)])
        accepted = tab.post(accept, headers={"X-CSRF-Token": tab.cookies[CSRF_COOKIE_NAME]})
        self.assertEqual(self.room, accepted.json()["room"]["room_id"])
        self.assert_notice_denied(self.notice_tab(self.target), "invitation:" + key)

    def test_friend_restore_is_incoming_only_and_does_not_accept(self):
        key = self.social_pair()
        intent = "friend-request:" + key
        self.assert_notice_denied(self.notice_tab(self.host), intent)
        self.assert_notice_denied(self.notice_tab(self.target), "invitation:" + key)
        tab = self.notice_tab(self.target)
        response = self.notice_me(tab, intent)
        self.assertEqual(200, response.status_code)
        self.assertEqual(self.guest, response.json()["guest"]["guest_id"])
        self.assertEqual(403, tab.put(self.relation + "/accept").status_code)
        csrf = {"X-CSRF-Token": tab.cookies[CSRF_COOKIE_NAME]}
        result = tab.post("/api/v1/me/presence", headers=csrf, json={"available": False, "target_friend_id": key})
        incoming, = result.json()["friends"]
        self.assertEqual((key, "received"), (incoming["id"], incoming["status"]))
        self.assertEqual(200, tab.put(self.relation + "/accept", headers=csrf).status_code)
        self.assert_notice_denied(self.notice_tab(self.target), intent)

    def test_notice_restore_never_switches_active_account_or_uses_other_cookies(self):
        intent = "invitation:" + self.invite()
        stranger = self.login(DiscordIdentity("567890123456789012", "Visitor"))
        self.assert_notice_denied(self.notice_tab(), intent)
        self.assert_notice_denied(self.notice_tab(stranger), intent)
        legacy = self.notice_tab()
        legacy.cookies.set(COOKIE_NAME, self.target.cookies[COOKIE_NAME])
        self.assert_notice_denied(legacy, intent)
        tab = self.notice_tab(self.target, active=stranger)
        response = self.notice_me(tab, intent)
        self.assertEqual(200, response.status_code)
        other = self.store.authenticate(stranger.cookies[COOKIE_NAME])["guest_id"]
        self.assertEqual(other, response.json()["guest"]["guest_id"])
        self.assertEqual(stranger.cookies[COOKIE_NAME], tab.cookies[TAB_COOKIE_PREFIX + tab.headers["X-Commander-Tab"]])
        self.assertEqual(self.target.cookies[COOKIE_NAME], tab.cookies[_remembered_name(True)])
        self.assertEqual(self.guest, self.notice_me(self.notice_tab(self.target), "1").json()["guest"]["guest_id"])

    def test_notice_restore_rejects_ambiguous_headers_and_foreign_contexts(self):
        key = self.invite()
        intent = "invitation:" + key
        for invalid in (intent[:-1], intent + "0", "invitation:" + "g" * 32, "invitations:" + key,
                        "friend-request:" + key, intent + ", 1", "invitation:" + uuid4().hex):
            with self.subTest(value=invalid):
                self.assert_notice_denied(self.notice_tab(self.target), invalid)
        for other in (intent, "1"):
            with self.subTest(duplicate=other):
                self.assert_notice_denied(self.notice_tab(self.target), intent, **{RESTORE_HEADER: other})
        for header, value in (("Origin", "https://foreign.example.test"), ("Sec-Fetch-Site", "cross-site"),
                              ("Sec-Fetch-Site", "same-site")):
            with self.subTest(header=header, value=value):
                self.assert_notice_denied(self.notice_tab(self.target), intent, **{header: value})
        tab = self.notice_tab(self.target)
        del tab.headers["Sec-Fetch-Site"]
        self.assert_notice_denied(tab, intent)

    def test_notice_restore_honors_logout_revocation_and_expired_sessions(self):
        intent = "invitation:" + self.invite()
        tab = self.notice_tab(self.target, active=self.target)
        tab.cookies.set(CSRF_COOKIE_NAME, "csrf")
        stale = self.notice_tab(self.target)
        response = tab.post("/api/v1/auth/logout", headers={"X-CSRF-Token": "csrf"})
        self.assertEqual(200, response.status_code)
        self.assert_notice_denied(stale, intent)
        fresh = self.login()
        tab.cookies.set(_remembered_name(True), fresh.cookies[COOKIE_NAME], domain="lobby.example.test")
        self.assert_notice_denied(tab, intent)
        self.assertEqual(200, self.notice_me(self.notice_tab(fresh), intent).status_code)
        with self.store._connection(write=True) as db:
            expired = ("2000-01-01T00:00:00+00:00", self.guest)
            db.execute("UPDATE guest_sessions SET expires_at = ? WHERE guest_id = ?", expired)
            db.execute("UPDATE guest_extra_sessions SET expires_at = ? WHERE guest_id = ?", expired)
        self.assert_notice_denied(self.notice_tab(fresh), intent)

    def test_notice_restore_does_not_follow_expired_or_replaced_locators(self):
        first = self.invite()
        with self.store._connection(write=True) as db:
            db.execute("UPDATE room_player_invites SET expires_at = '2000-01-01T00:00:00+00:00'")
        self.assert_notice_denied(self.notice_tab(self.target), "invitation:" + first)
        current = self.invite()
        self.assertNotEqual(first, current)
        self.assert_notice_denied(self.notice_tab(self.target), "invitation:" + first)
        self.assertEqual(200, self.notice_me(self.notice_tab(self.target), "invitation:" + current).status_code)
        self.assertEqual(200, self.target.delete(INBOX + current).status_code)
        self.assert_notice_denied(self.notice_tab(self.target), "invitation:" + current)
        request = self.social_pair()
        with self.store._connection(write=True) as db:
            db.execute("UPDATE profile_friendships SET requested_at = '2000-01-01' WHERE friendship_id = ?", (request,))
        self.assert_notice_denied(self.notice_tab(self.target), "friend-request:" + request)

    def test_notice_restore_requires_a_link_even_for_a_real_guest_invitation(self):
        self.target.post("/api/v1/me/presence", json={"available": False})
        _, token = self.store.create_guest("Guest recipient")
        self.target = self.client(token)
        self.assertEqual([], self.inbox(self.target))
        player, = self.host.get(f"/api/v1/rooms/{self.room}/online-players").json()["players"]
        self.player = player["id"]
        key = self.invite()
        self.assert_notice_denied(self.notice_tab(self.target), "invitation:" + key)
        ordinary = self.notice_me(self.notice_tab(self.target), "1")
        self.assertTrue(ordinary.json()["restored_guest"])
        self.assertEqual([key], [row["id"] for row in self.inbox(self.target)])
