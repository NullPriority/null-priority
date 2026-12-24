"""Server actor witnesses using real CardPrograms, projected capabilities and journal pages."""

import json
import unittest

from jsonschema import Draft7Validator

from common import ROOT
import test_cast_coin_owner_transform as coin
import test_closure_w218_03 as modified
import test_equipped_attack_die as dice
import test_planar_vote as vote
import test_secret_number_extremes as secret
from quorune import CommandEnvelope, GameManager, GameService, PROTOCOL_VERSION


class InteractionResultTests(unittest.IsolatedAsyncioTestCase):
    def scene(self, fixture):
        fixture.setUpClass()
        self.addCleanup(fixture.tearDownClass)
        self.fixture = fixture()
        return self.fixture

    async def serve(self, game):
        manager = GameManager()
        self.addAsyncCleanup(manager.close)
        self.actor = await manager.add(GameService(game))
        self.game = game
        self.start = game.state.event_sequence

    async def submit(self, principal, action, *, reject=False, **choices):
        packet = await self.actor.observe(principal, full=True)
        decision = packet["decision"]
        self.assertIn(action, [offer["id"] for offer in decision["legal_actions"]])
        revision = packet["view_revision"]
        command = CommandEnvelope.from_mapping({
            "protocol_version": PROTOCOL_VERSION,
            "game_id": self.game.state.game_id,
            "command_id": f"interaction-{revision}-{action}-{reject}",
            "decision_id": decision["id"],
            "action_id": action,
            "capability": decision["cap"],
            "expected_view_revision": revision,
            "choices": choices,
        })
        before = len(self.game.commands)
        receipt = await self.actor.command(principal, command)
        if reject:
            self.assertFalse(receipt.ok)
            self.assertEqual(revision, self.game.state.revision)
            self.assertEqual(before, len(self.game.commands))
            return
        self.assertTrue(receipt.ok, receipt.summary)
        self.assertFalse(receipt.replayed)
        retry = await self.actor.command(principal, command)
        self.assertTrue(retry.ok and retry.replayed)
        self.assertEqual(receipt.event_ids, retry.event_ids)
        self.assertEqual(receipt.state_revision, self.game.state.revision)
        self.assertEqual(before + 1, len(self.game.commands))
        return receipt

    async def resolve_trigger(self):
        top = self.game.state.stack[-1].ref
        for _ in range(12):
            receipt = await self.submit(self.game.pending_principals()[0], "pass")
            if not any(item.ref == top for item in self.game.state.stack):
                return receipt
            if self.game.state.pending_decision.kind != "priority":
                return receipt
        self.fail("Trigger did not resolve")

    async def outcome(self, receipt, code, kind):
        # Walk small cursor pages so this also exercises recovery independent of the live tail.
        cursor = self.start
        rows = []
        while True:
            page = await self.actor.public_events(after=cursor, limit=3)
            rows.extend(page["events"])
            if not page["has_more"]:
                break
            self.assertGreater(page["next_after"], cursor)
            cursor = page["next_after"]
        row, = [row for row in rows if row["code"] == code]
        self.assertIn(row["id"], receipt.event_ids)
        result = row["result_v1"]
        self.assertEqual((row["id"], kind, "committed", "public"),
                         (result["event_id"], result["kind"], result["stage"], result["audience"]))
        schema = json.loads((ROOT / "schemas/outcome-v1.schema.json").read_text(encoding="utf-8"))
        Draft7Validator(schema).validate(result)
        self.assertEqual(receipt.state_revision, result["revision"])
        self.assertTrue(result["group"])
        self.assertNotIn("seed", json.dumps(result))
        self.assertNotIn("details", row)
        for viewer in ("pilot:B", "spectator"):
            packet = await self.actor.observe(viewer, full=True, cursor_key=f"reconnect-{viewer}")
            live = [item for item in packet["events"] if item["id"] == row["id"]]
            if live or len(packet["events"]) < 24:
                self.assertEqual([result], [item["result_v1"] for item in live])
            else:
                self.assertLess(row["id"], packet["events"][0]["id"])
        resumed = self.fixture.replay(self.game, load=True)
        recovered = GameService(resumed).event_page("spectator", after=row["id"] - 1, limit=1)
        self.assertEqual(result, recovered["events"][0]["result_v1"])
        return result

    async def test_roll_group_can_be_recovered_past_both_page_boundaries(self):
        from quorune.rules.random_selection import RollPlan

        fixture = self.scene(dice.RetainedDiceRuntimeTests)
        game, _, _, _, _ = fixture._hammer(706100)
        engine = game.engine
        start = game.state.event_sequence
        # Exercise the production numeric sink, independently of any card
        # admission claim for this many rolls.
        values = RollPlan(20, count=225).publish(
            engine, controller="A", stack_ref=game.state.stack[-1].ref, instruction_pointer=12,
        )
        page = game.projector.event_page("spectator", newest=True, limit=100)
        found = []
        while True:
            found.extend(row["result_v1"] for row in page["events"] if row["id"] > start and row["code"] == "die.roll")
            if not page["has_more"] or page["next_before"] <= start + 1:
                break
            page = game.projector.event_page("spectator", newest=True, limit=100, before=page["next_before"])
        self.assertEqual(list(values), [row["effective"] for row in reversed(found)])
        self.assertEqual({found[-1]["event_id"]}, {row["first_event_id"] for row in found})
        self.assertEqual(1, len({row["group"] for row in found}))
        self.assertTrue(all("natural" not in row for row in found))
        tail = game.packet("pilot:B", full=True)["events"]
        self.assertEqual(24, len(tail))
        self.assertTrue(all(row["result_v1"]["first_event_id"] == found[-1]["event_id"] for row in tail))

    async def test_retained_die(self):
        fixture = self.scene(dice.RetainedDiceRuntimeTests)
        game, _, _, _, _ = fixture._hammer(706100)
        await self.serve(game)
        receipt = await self.resolve_trigger()
        if game.state.pending_decision.kind == "semantic.choice":
            packet = await self.actor.observe("pilot:A", full=True)
            option = packet["decision"]["legal_actions"][0]["choice_schema"]["legal_values"][0]
            receipt = await self.submit("pilot:A", "choose", choice=option)
        result = await self.outcome(receipt, "die.roll", "die")
        roll, = [event for event in game.state.events if event.code == "die.roll"]
        self.assertNotIn("natural", result)
        self.assertEqual((6, roll.details["result"]), (result["sides"], result["effective"]))

    async def test_modified_die_and_issued_followup(self):
        fixture = self.scene(modified.CombinedRollTests)
        game = fixture.session(894215)
        fixture.add(game.engine, "Grizzly Bears")
        shift = fixture.add(game.engine, "Night Shift of the Living Dead")
        reversal = fixture.add(game.engine, "Wyll's Reversal", zone="hand")
        bolt = fixture.add(game.engine, "Lightning Bolt", seat="B", zone="hand")
        fixture.prepare(game, mana={"C": 2, "R": 1})
        game.state.players["B"].mana_pool["R"] = 1
        fixture.checkpoint(game)
        fixture.cast_for(game, "B", bolt, ["C"])
        fixture.cast_for(game, "A", reversal, [game.state.stack[-1].ref])
        fixture.resolve(game)
        await self.serve(game)
        packet = await self.actor.observe("pilot:A", full=True)
        options = packet["decision"]["legal_actions"][0]["choice_schema"]["legal_values"]
        self.assertNotIn("die.roll", json.dumps(await self.actor.public_events(after=self.start)))
        option = next(value for value in options if value == f"{shift.ref}:die:1:+1")
        receipt = await self.submit("pilot:A", "choose", choice=option)
        result = await self.outcome(receipt, "die.roll", "die")
        self.assertEqual((20, 20, 3, 23),
                         (result["sides"], result["natural"], result["modifier"], result["effective"]))
        self.assertEqual(result["payment"], {"life_paid": 1, "delta": 1})
        followup = await self.actor.observe("pilot:A", full=True)
        self.assertNotEqual(packet["decision"]["id"], followup["decision"]["id"])
        await self.submit("pilot:A", "choose")

    async def test_win_only_coin(self):
        fixture = self.scene(coin.RalCoinAndEntryTests)
        game, _, _ = fixture.ordinary_scene(61509800)
        await self.serve(game)
        receipt = await self.resolve_trigger()
        result = await self.outcome(receipt, "coin.flip", "coin")
        flip, = fixture.flip_events(game)
        self.assertIs(flip.details["won"], result["won"])
        self.assertNotIn("face", result)
        self.assertNotIn("call", result)

    async def test_planar_tie(self):
        fixture = self.scene(vote.PathTests)
        game = fixture.session(7314801)
        fixture.start(game, "Enigma", {"C": 4, "U": 1}, ["B"])
        await self.serve(game)
        await self.submit("pilot:A", "choose", reject=True, choice="pass")
        ballots = [["A", "planeswalk"], ["B", "chaos"], ["C", "planeswalk"], ["D", "chaos"]]
        for seat, value in ballots:
            receipt = await self.submit(f"pilot:{seat}", "choose", choice=value)
            if seat != "D":
                page = await self.actor.public_events(after=self.start)
                self.assertNotIn("planar_vote.result", json.dumps(page))
        result = await self.outcome(receipt, "planar_vote.result", "public_vote")
        self.assertEqual(ballots, result["ballots"])
        self.assertEqual({"chaos": 2, "planeswalk": 2}, result["tally"])
        self.assertEqual("chaos", result["outcome"])

    async def test_private_until_reveal(self):
        fixture = self.scene(secret.SecretNumberExtremesTests)
        game, _ = fixture.begin(107120421, protected="D")
        await self.serve(game)
        large = "9007199254740993"
        await self.submit("pilot:D", "choose", number=large)
        await self.submit("pilot:B", "choose", number="0007")
        await self.submit("pilot:A", "choose", number="0")
        for viewer in ("pilot:A", "pilot:C", "spectator"):
            view = await self.actor.observe(viewer, full=True)
            self.assertNotIn(large, json.dumps(view))
        pending = await self.actor.public_events(after=self.start)
        self.assertNotIn(large, json.dumps(pending))
        self.assertNotIn(secret.REVEAL, json.dumps(pending))
        receipt = await self.submit("pilot:C", "choose", number="4")
        result = await self.outcome(receipt, secret.REVEAL, "secret_numbers")
        self.assertEqual([["A", "0"], ["B", "0007"], ["C", "4"], ["D", large]], result["choices"])
