"""Private Archenemy kernel through the normal session, transport service and actor."""

from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from quorune import CommandEnvelope, GameManager, GameService, PROTOCOL_VERSION
from quorune.errors import GameRuleError
from quorune.schemes import SchemeEngine
from quorune.session import CommanderSession, _state_projector
from tests.test_schemes import BLANK, main, table


class SchemeOrderTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        host = table(BLANK, BLANK)
        self.addCleanup(host.card_db.close)
        # Two legal copies can have the same title. Their public handles and
        # presentation labels must still distinguish their positions.
        plan = host.schemes.plan
        zone, *other = plan.command
        first, second, *rest = zone.deck
        self.original = (first, replace(second, english_name=first.english_name), *rest)
        plan = replace(plan, command=(replace(zone, deck=self.original), *other))
        host = SchemeEngine(host.card_db, host.state, plan=plan, catalog=host._texts)
        main(host)
        host.set_scheme_in_motion("A")
        self.assertTrue(host._stabilize())
        self.session = CommanderSession(host.card_db, host, _state_projector(host.card_db, host))
        self.manager = GameManager()
        self.addAsyncCleanup(self.manager.close)
        self.actor = await self.manager.add(GameService(self.session))

    async def test_order_is_owner_scoped_and_accepted_once(self):
        owner = await self.actor.observe("pilot:A", full=True)
        decision = owner["decision"]
        self.assertEqual(("scheme.bottom", "A"), (decision["kind"], decision["actor"]))
        action, = decision["legal_actions"]
        self.assertEqual("order", action["id"])
        field, = action["form"]["fields"]
        self.assertEqual(("order", "refs", True), (field["name"], field["control"], field["ordered"]))
        self.assertEqual((2, 2), (field["minimum"], field["maximum"]))
        public = owner["schemes"]["command"][0]
        refs = [option["value"] for option in field["options"]]
        self.assertEqual(list(public["sources"]), refs)
        self.assertEqual(len(set(refs)), 2)
        labels = [option["label"] for option in field["options"]]
        self.assertEqual(len(set(labels)), 2)
        for title, label, ref in zip(public["placed"], labels, refs, strict=True):
            self.assertIn(title, label)
            self.assertNotIn(ref, label)
        self.assertNotIn("secret-", json.dumps(owner))
        for viewer in ("pilot:B", "spectator"):
            observed = await self.actor.observe(viewer, full=True)
            self.assertIsNone(observed["decision"])
            self.assertEqual(public, observed["schemes"]["command"][0])
            self.assertNotIn("secret-", json.dumps(observed))

        def envelope(command_id, **choices):
            return CommandEnvelope.from_mapping({
                "protocol_version": PROTOCOL_VERSION, "game_id": self.session.state.game_id,
                "command_id": command_id, "decision_id": decision["id"], "action_id": action["id"],
                "capability": decision["cap"], "expected_view_revision": owner["view_revision"],
                "choices": choices,
            })

        expected = list(reversed(refs))
        command = envelope("scheme-order", order=expected)
        unauthorized = await self.actor.command("pilot:B", command)
        self.assertFalse(unauthorized.ok)
        invalid = await self.actor.command("pilot:A", envelope("extra-field", order=expected, outcome=True))
        self.assertEqual("invalid_choices", invalid.code)
        self.assertFalse(self.session.commands)
        reconnect = await self.actor.observe("pilot:A", full=True, cursor_key="order-reconnect")
        self.assertEqual(decision["id"], reconnect["decision"]["id"])
        self.assertEqual(action["form"], reconnect["decision"]["legal_actions"][0]["form"])

        accepted = await self.actor.command("pilot:A", command)
        self.assertTrue(accepted.ok, accepted.summary)
        retry = await self.actor.command("pilot:A", command)
        self.assertTrue(retry.ok and retry.replayed)
        self.assertEqual(accepted.state_revision, retry.state_revision)
        conflict = await self.actor.command("pilot:A", envelope("scheme-order", order=refs))
        self.assertEqual("idempotency_conflict", conflict.code)
        self.assertEqual(len(self.session.commands), 1)
        deck = self.session.engine.schemes.plan.command[0].deck
        self.assertEqual(self.original[2:] + self.original[1::-1], deck)
        for viewer in ("pilot:A", "pilot:B", "spectator"):
            after = await self.actor.observe(viewer, full=True, cursor_key="after-" + viewer)
            zone = after["schemes"]["command"][0]
            self.assertEqual(len(self.original), zone["deck_size"])
            self.assertFalse(zone["placed"])
            self.assertFalse(zone["sources"])
            self.assertNotIn("secret-", json.dumps(after))

    async def test_private_supplement_has_no_checkpoint_codec(self):
        with TemporaryDirectory() as folder:
            with self.assertRaisesRegex(GameRuleError, "Cannot checkpoint a private scheme supplement"):
                self.session.save(folder)
            self.assertEqual([], list(Path(folder).iterdir()))
