"""Player issue reports disclose only public engine identifiers and screen labels."""
import json
import tempfile
import unittest
from pathlib import Path

from pydantic import ValidationError

from server.bug_reports import PlayerBugReport, _body, enqueue_report
from server.store import ServerStore, StoreForbidden


class ReportContextTests(unittest.TestCase):
    def test_bug_report_room_lookup_is_local_and_membership_checked(self):
        with tempfile.TemporaryDirectory() as sandbox:
            store = ServerStore(Path(sandbox) / "server.sqlite3")
            member, _ = store.create_guest("Private host")
            outsider, _ = store.create_guest("Not at this table")
            room, invite = store.create_room(member["guest_id"], seed=7, visibility="invite")
            report = PlayerBugReport(
                report_id="a" * 32, room_id=room["room_id"], title="Room menu", description="The menu closed.",
                context={"section": "room", "view": "host", "display": "tabletop", "viewport": "phone",
                         "observed_at": "2026-12-15T23:03:12.123Z"},
            )
            text = _body(report, None, "dev-test")
            with self.assertRaises(StoreForbidden):
                enqueue_report(store, outsider["guest_id"], report, text)
            enqueue_report(store, member["guest_id"], report, text)
            enqueue_report(store, member["guest_id"], report, text)
            with store._connection() as db:
                row, = db.execute("SELECT id, room_id, body FROM player_bug_reports").fetchall()
            self.assertEqual((report.report_id, room["room_id"]), (row["id"], row["room_id"]))
            for private in (room["room_id"], invite, member["guest_id"], member["display_name"]):
                self.assertNotIn(private, row["body"])
            self.assertIn("room / host", row["body"])

    def test_bug_report_omits_user_text_and_unknown_context(self):
        fields = dict(report_id="b" * 32, title="Table update", description="Unexpected result")
        context = dict(section="game", view="match", viewport="desktop", display="tabletop",
                       observed_at="2026-12-15T23:03:12.123Z", turn=7, command_count=34, revision=41)
        for patch in ({"url": "private link"}, {"view": "private hand"}, {"turn": "private"}):
            with self.assertRaises(ValidationError):
                PlayerBugReport(**fields, context={**context, **patch})
        report = PlayerBugReport(**fields, context=context, game_id="d" * 32)
        body = _body(report, {"report_events": [
            {"pub": True, "id": 5, "a": "A", "c": "priority.pass", "s": "private chat", "d": {"hidden": "private"}},
            {"pub": False, "id": 6, "c": "private.card"},
        ], "phase": "combat", "state_revision": 42, "room_id": "private room", "turn_sequence": 7}, "dev-test")
        self.assertNotIn("private", body)
        self.assertNotIn(report.game_id, body)
        payload = json.loads(body.split("```json", 1)[1].split("```", 1)[0])
        self.assertEqual(payload["screen"], context)
        self.assertEqual(payload["match"]["phase"], "combat")
        self.assertEqual(payload["recent_public_actions"], [{"event": 5, "action": "priority.pass", "seat": "A"}])
