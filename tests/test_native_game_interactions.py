"""Opt-in exact V2 interaction through the host adapter and Python reference."""
from __future__ import annotations

import json
import os
from pathlib import Path
import unittest

from test_native_game_certification import NativeAdapterWitness, PythonReferenceWitness


PACK = os.environ.get("NP_NATIVE_GAME_PACK_V2")
RECEIPTS = os.environ.get("NP_NATIVE_M2_CERT_RECEIPT_DIR")
REFERENCE_DATABASE = os.environ.get("NP_NATIVE_CERT_REFERENCE_DB") or os.environ.get("MTG_CARD_DB")
TATYOVA = "Tatyova, Benthic Druid"
TALRAND = "Talrand, Sky Summoner"
TORBRAN = "Torbran, Thane of Red Fell"
PRIVATE = "Grizzly Bears"


class NativeInteraction(NativeAdapterWitness):
    def __init__(self, case, catalog, initial):
        super().__init__(case, catalog, initial)
        self.catalog = catalog

    def projected_card(self, packet, seat, name, zone):
        (card,) = [card for card in packet["state"]["players"][seat][zone] if card["n"] == name]
        return card["id"]

    def play(self, actor, action, *, source=None, target=None):
        viewer = ord(actor) - ord("A")
        packet = self.packet(viewer)
        decision = packet["decision"]
        self.case.assertIsNotNone(decision, f"No native issued decision for {actor}")
        self.case.assertEqual(actor, decision["actor"])
        offers = [row for row in decision["legal_actions"] if row["action"] == action]
        if source:
            zone = "bf" if action == "activate" else "hand"
            alias = self.projected_card(packet, actor, source, zone)
            offers = [row for row in offers if row.get("source") == alias]
        (offer,) = offers
        choices = {}
        if target:
            target_alias = self.projected_card(packet, target[0], target[1], "bf") if isinstance(target, tuple) else target
            (field,) = [
                item for item in offer["form"]["fields"]
                if any(option["value"] == target_alias for option in item.get("options", ()))
            ]
            choices[field["name"]] = [target_alias]
        response = self.response(packet, offer, choices)
        accepted = json.loads(self.game.submit(viewer, response))
        self.case.assertTrue(accepted["ok"], accepted)

    @staticmethod
    def response(packet, offer, choices):
        return json.dumps({
            "expected_revision": packet["state"]["rev"],
            "decision_id": int(packet["decision"]["id"]),
            "offer_id": int(offer["id"]),
            "choices": choices,
        }).encode()

    def public_announcement(self):
        (row,) = [row for row in self.packet()["state"]["stack"] if row["kind"] == "triggered_ability"]
        self.case.assertEqual(TATYOVA, row["n"])
        self.case.assertIsNotNone(row.get("source"))
        self.case.assertEqual(row["source"], row["trace"]["source"]["ref"])
        return row["id"]

    def check_departed_announcement(self, announced_id):
        (row,) = [row for row in self.packet()["state"]["stack"] if row["kind"] == "triggered_ability"]
        self.case.assertEqual(announced_id, row["id"])
        self.case.assertEqual(TATYOVA, row["label"])
        for field in ("n", "cid", "source"):
            self.case.assertNotIn(field, row)
        trace_source = (row.get("trace") or {}).get("source") or {}
        self.case.assertNotIn("ref", trace_source)

    def held_commander(self):
        before = self.game._snapshot()
        self.game = self.catalog.restore(before)
        packet = self.packet(0)
        self.case.assertEqual("A", packet["decision"]["actor"])
        self.case.assertIsNone(self.packet(1)["decision"])
        self.case.assertIsNone(self.packet()["decision"])
        (offer,) = [row for row in packet["decision"]["legal_actions"] if row["action"] == "choose"]
        (field, option) = next(
            (field, row) for field in offer["form"]["fields"] for row in field.get("options", ())
            if row["label"] == "Move to command zone"
        )
        request = self.response(packet, offer, {field["name"]: [option["value"]]})
        rejected = json.loads(self.game.submit(1, request))
        self.case.assertEqual({"ok": False, "code": "foreign_pilot"}, rejected)
        self.case.assertEqual(before, self.game._snapshot())
        accepted = json.loads(self.game.submit(0, request))
        self.case.assertTrue(accepted["ok"], accepted)

    def row(self, label):
        packet = self.packet()
        players = packet["state"]["players"]
        turn = packet["state"]["turn"]
        return {
            "label": label,
            "life": [players[seat]["life"] for seat in ("A", "B")],
            "battlefield": [sorted(card["n"] for card in players[seat]["bf"]) for seat in ("A", "B")],
            "hands": [players[seat]["hand_n"] for seat in ("A", "B")],
            "command": [sorted(card["n"] for card in players[seat]["cmd"]) for seat in ("A", "B")],
            "stack": [row["ctl"] for row in packet["state"]["stack"]],
            "priority": turn["priority"],
        }

    def check_private_draw(self):
        sentinel = self.projected_card(self.packet(0), "A", PRIVATE, "hand")
        public_log = json.loads(self.game.activity(None, 0, 200, False))
        self.case.assertIn("card.draw", [row["code"] for row in public_log["events"]])
        for payload in (self.packet(), self.packet(1), public_log):
            display = json.dumps(payload)
            self.case.assertNotIn(sentinel, display)
            self.case.assertNotIn(PRIVATE, display)


class ReferenceInteraction(PythonReferenceWitness):
    def __init__(self, case, database):
        from common import add_fixture_permanent, keep_all, prepare_fixture_main_phase, reset_rules_fixture_session
        from quorune import CommanderSession, GameConfig
        from quorune.deck import DeckDefinition, DeckEntry
        from quorune.turn_step_owner import TURN_STEPS

        self.case = case
        self.seats = ["A", "B"]
        decks = {
            "A": DeckDefinition("Red fixture", [
                DeckEntry(TORBRAN, 1, "commander"), DeckEntry("Mountain", 98), DeckEntry("Lightning Bolt"),
            ], [TORBRAN]),
            "B": DeckDefinition("Blue fixture", [
                DeckEntry(TALRAND, 1, "commander"), DeckEntry("Island", 98), DeckEntry("Unsummon"),
            ], [TALRAND]),
        }
        config = GameConfig(
            seed=41, starting_life=40, auto_pass_empty_priority=False,
            manual_active_main_phase=True, semantic_policy="trusted_only",
        )
        self.session = CommanderSession.create(database, decks, config=config, seed=41, first_player="A")
        keep_all(self.session)
        reset_rules_fixture_session(self.session)
        engine = self.session.engine
        for seat in self.seats:
            for object_id in tuple(self.session.state.players[seat].zones["hand"]):
                engine.move_card(object_id, "library", log=False, semantic_events=False)
        for seat, name, origin, zone in (
            ("A", TORBRAN, "command", "battlefield"),
            ("B", TALRAND, "command", "battlefield"),
            ("A", "Mountain", "library", "hand"),
            ("A", "Lightning Bolt", "library", "hand"),
            ("B", "Island", "library", "battlefield"),
            ("B", "Unsummon", "library", "hand"),
        ):
            engine.move_card(self.find(seat, name, origin).object_id, zone, log=False, semantic_events=False)
        add_fixture_permanent(engine, database, seat="A", name=TATYOVA, ref="tatyova-certification")
        private = add_fixture_permanent(engine, database, seat="A", name=PRIVATE, ref="private-certification-library")
        engine.move_card(private.object_id, "library", log=False, semantic_events=False)
        self.session.state.phase_index = TURN_STEPS.index(("precombat_main", "main"))
        prepare_fixture_main_phase(self.session, "A")

    def play(self, actor, action, *, source=None, target=None):
        principal = f"pilot:{actor}"
        packet = self.session.packet(principal, full=True)
        self.case.assertIsNotNone(packet["decision"], f"No reference issued decision for {actor}")
        offers = packet["decision"]["ctx"]["legal"]["actions"]
        if source:
            card = self.find(actor, source, "battlefield" if action == "activate" else "hand")
            (offer,) = [
                item for item in offers if item.get("action") == action
                and (item.get("source") == card.ref or item.get("card") == card.ref
                     or card.ref in item["id"].split(":"))
            ]
        else:
            (offer,) = [item for item in offers if item["id"] == action]
        command = {"action_id": offer["id"]}
        if target:
            target_reference = self.find(target[0], target[1], "battlefield").ref if isinstance(target, tuple) else target
            command.update(targets=[target_reference], pay="auto")
        response = self.session.act(principal, command)
        self.case.assertTrue(response.ok, (action, response.summary))

    def public_announcement(self):
        packet = self.session.packet("spectator", full=True)
        (row,) = [row for row in packet["state"]["stack"] if row["kind"] == "triggered_ability"]
        self.case.assertEqual(TATYOVA, row["n"])
        self.case.assertTrue(row["label"].startswith(TATYOVA))
        return row["id"], row["label"]

    def check_departed_announcement(self, previous):
        packet = self.session.packet("spectator", full=True)
        (row,) = [row for row in packet["state"]["stack"] if row["kind"] == "triggered_ability"]
        self.case.assertEqual(previous, (row["id"], row["label"]))
        self.case.assertNotIn("n", row)
        self.case.assertNotIn("cid", row)

    def held_commander(self):
        from quorune.record import authoritative_state_hash

        self.case.assertEqual("replacement.order", self.session.state.pending_decision.kind)
        self.case.assertEqual(["pilot:A"], self.session.pending_principals())
        decision = self.session.packet("pilot:A", full=True)["decision"]
        (option,) = [row for row in decision["ctx"]["options"] if not row.get("decline")]
        request = {"action_id": "choose", "replacement": option["id"]}
        before = authoritative_state_hash(self.session.state)
        self.case.assertFalse(self.session.act("pilot:B", request).ok)
        self.case.assertEqual(before, authoritative_state_hash(self.session.state))
        response = self.session.act("pilot:A", request)
        self.case.assertTrue(response.ok, response.summary)

    def row(self, label):
        state = self.session.state
        players = [state.players[seat] for seat in self.seats]
        return {
            "label": label,
            "life": [player.life for player in players],
            "battlefield": [sorted(state.cards[key].printed_name for key in player.zones["battlefield"]) for player in players],
            "hands": [len(player.zones["hand"]) for player in players],
            "command": [sorted(state.cards[key].printed_name for key in player.zones["command"]) for player in players],
            "stack": [row.controller for row in state.stack],
            "priority": state.priority_player,
        }

    def check_private_draw(self):
        sentinel = self.find("A", PRIVATE, "hand").ref
        for principal in ("spectator", "pilot:B"):
            self.case.assertNotIn(sentinel, json.dumps(self.session.packet(principal, full=True)))


def exchange(witness, bounce_commander):
    outcome = []

    def round_from(first):
        witness.play(first, "pass")
        witness.play("B" if first == "A" else "A", "pass")

    witness.play("A", "play_land", source="Mountain")
    outcome.append(witness.row("land_trigger"))
    announcement = witness.public_announcement()
    witness.play("A", "activate", source="Mountain")
    witness.play("A", "cast", source="Lightning Bolt", target="B")
    witness.play("A", "pass")
    witness.play("B", "activate", source="Island")
    witness.play("B", "cast", source="Unsummon", target=("A", TORBRAN if bounce_commander else TATYOVA))
    outcome.append(witness.row("response_trigger"))
    round_from("B")
    outcome.append(witness.row("token_resolved"))
    round_from("A")
    if bounce_commander:
        witness.held_commander()
    else:
        witness.check_departed_announcement(announcement)
    outcome.append(witness.row("unsummon_resolved"))
    round_from("A")
    outcome.append(witness.row("bolt_resolved"))
    round_from("A")
    outcome.append(witness.row("original_land_trigger_resolved"))
    witness.check_private_draw()
    return outcome


@unittest.skipUnless(PACK and RECEIPTS and REFERENCE_DATABASE, "requires verified M2 pack and native held witness")
class NativeGameInteractionTests(unittest.TestCase):
    def test_held_trigger_exchange_matches_ordinary_reference_outcomes(self):
        from quorune.carddb import CardDatabase
        from quorune.native_rules import native

        pack = Path(PACK).read_bytes()
        self.assertEqual(2, json.loads(pack)["schema_version"])
        catalog = native.NativeGameCatalog(pack)
        fixture_root = Path(RECEIPTS)
        with CardDatabase(REFERENCE_DATABASE) as db:
            for bounce_commander, label in ((True, "bounce-commander"), (False, "bounce-trigger-source")):
                with self.subTest(label=label):
                    initial = (fixture_root / f"{label}-start.json").read_bytes()
                    adapter = NativeInteraction(self, catalog, initial)
                    actual = exchange(adapter, bounce_commander)
                    reference = exchange(ReferenceInteraction(self, db), bounce_commander)
                    self.assertEqual([41, 37 if bounce_commander else 35], actual[-1]["life"])
                    self.assertEqual(reference, actual)
