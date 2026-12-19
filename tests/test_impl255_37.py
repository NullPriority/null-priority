"""CR 118.7. A reduced optional payment is still a declaration by the caster."""

import json
from pathlib import Path
import tempfile
import unittest

from common import ROOT
import test_kicked_entry_triggers as entry
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.record import authoritative_state_hash, replay_record
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database, read_card_fixture


class ReducedKickerPaymentTests(unittest.TestCase):
    # Share the existing four-seat setup and record verification without
    # inheriting or rediscovering unrelated test methods.
    session = entry.KickedEntryActionTests.session
    add = entry.KickedEntryActionTests.add
    ready = entry.KickedEntryActionTests.ready
    checkpoint = entry.KickedEntryActionTests.checkpoint
    advance_to = entry.KickedEntryActionTests.advance_to
    replay = entry.KickedEntryActionTests.replay

    @classmethod
    def setUpClass(cls):
        temporary = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temporary.cleanup)
        path = Path(temporary.name)
        fixture = path / "kicker-reduction.json"
        common = {
            "mana_cost": "{1}", "cmc": 1.0, "layout": "normal",
            "colors": [], "color_identity": [], "legalities": {"commander": "legal"},
        }
        powers = read_card_fixture(ROOT / "tests/fixtures/power-up-cards.json")
        free_power, = [row for row in powers["cards"] if row["name"] == "Generic Zero Price Power Up"]
        fixture.write_text(json.dumps({"schema_version": 1, "cards": [
            free_power,
            {
                **common, "oracle_id": "fixture:reduced-kicker-creature",
                "name": "Kicker Payment Witness", "type_line": "Creature — Construct",
                "power": "1", "toughness": "1", "keywords": ["Kicker"],
                "oracle_text": "Kicker {1}\nWhen this creature enters, if it was kicked, you gain 10 life.",
            },
            {
                **common, "oracle_id": "fixture:reduce-kicker-price",
                "name": "Creature Reduction Witness", "type_line": "Artifact",
                "keywords": [], "oracle_text": "Creature spells you cast cost {2} less to cast.",
            },
        ], "rulings": []}), encoding="utf-8")
        database = path / "payment.sqlite3"
        build_fixture_database([
            ROOT / "tests/fixtures/fixed-resolution-payment-cards.json", fixture,
        ], database)
        cls.db = CardDatabase(database)
        cls.addClassCleanup(cls.db.close)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Reduced kicker", [
            DeckEntry("Generic Payment Commander", 1, "commander"),
            DeckEntry("Generic Payment Plains", 30),
        ], ["Generic Payment Commander"])

    def prepare(self, controller, mana):
        game = self.session(1180700)
        self.add(game.engine, "Creature Reduction Witness", ref="DISCOUNT",
                 zone="battlefield", seat=controller)
        card = self.add(game.engine, "Kicker Payment Witness", ref="KICK")
        action = self.ready(game, card, {"C": mana})
        self.checkpoint(game)
        self.assertCountEqual(["normal", "kicked"], [row["id"] for row in action["cost_options"]])
        prices = {row["id"]: row["requirements"] for row in action["cost_options"]}
        return game, card.object_id, action["id"], prices

    def check_payment(self, game, object_id, action_id, choice, spent):
        kicked = choice == "kicked"
        pool = dict(game.state.players["A"].mana_pool)
        result = game.act("pilot:A", {
            "action_id": action_id, "cost_option": choice, "pay": "auto",
        })
        self.assertTrue(result.ok, result.summary)
        spell, = game.state.stack
        self.assertEqual(spent, spell.context["mana_spent_total"])
        pool["C"] -= spent
        self.assertEqual(pool, dict(game.state.players["A"].mana_pool))
        self.assertIs(kicked, game.state.cards[object_id].annotations.get("kicker_paid", False))
        self.assertEqual(40, game.state.players["A"].life)
        self.advance_to(game, lambda s: s.state.cards[object_id].zone == "battlefield")
        self.assertNotIn("kicker_paid", game.state.cards[object_id].annotations)
        self.assertEqual(40, game.state.players["A"].life)
        if kicked:
            trigger, = game.state.stack
            self.assertEqual("kicked", trigger.context["cast_option"])
            self.advance_to(game, lambda s: not s.state.stack)
        else:
            self.assertEqual([], game.state.stack)
        self.assertEqual(50 if kicked else 40, game.state.players["A"].life)
        for other in "BCD":
            self.assertEqual(40, game.state.players[other].life)
        self.replay(game)

    def test_only_accepted_kicker_triggers_when_both_prices_are_zero(self):
        for choice in ("normal", "kicked"):
            with self.subTest(choice=choice):
                game, oid, action, prices = self.prepare("A", 0)
                for price in prices.values():
                    self.assertEqual(0, price["GENERIC"])
                    self.assertFalse(any(price.values()))
                self.check_payment(game, oid, action, choice, 0)

    def test_invalid_free_declaration_cannot_mark_the_normal_spell(self):
        game, oid, action, _ = self.prepare("A", 0)
        before = authoritative_state_hash(game.state)
        for actor, option in (("pilot:B", "kicked"), ("pilot:A", "kicked-twice")):
            result = game.act(actor, {"action_id": action, "cost_option": option, "pay": "auto"})
            self.assertFalse(result.ok)
            self.assertEqual(before, authoritative_state_hash(game.state))
            self.assertNotIn("kicker_paid", game.state.cards[oid].annotations)
            self.assertFalse(game.state.stack)
        self.check_payment(game, oid, action, "normal", 0)

    def test_opponent_reducer_preserves_both_original_prices_and_trigger(self):
        game, oid, action, prices = self.prepare("B", 2)
        self.assertEqual(1, prices["normal"]["GENERIC"])
        self.assertEqual(2, prices["kicked"]["GENERIC"])
        self.check_payment(game, oid, action, "kicked", 2)

    def test_replay_rejects_switching_between_equally_free_declarations(self):
        game, oid, action, _ = self.prepare("A", 0)
        result = game.act("pilot:A", {"action_id": action, "cost_option": "kicked", "pay": "auto"})
        self.assertTrue(result.ok, result.summary)
        self.assertIs(True, game.state.cards[oid].annotations["kicker_paid"])
        self.assertEqual(0, game.state.stack[-1].context["mana_spent_total"])
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "free-kicker"
            game.save(path)
            self.assertTrue(replay_record(path, self.db, verify=True)["ok"])
            commands = path / "commands.jsonl"
            command, = [json.loads(line) for line in commands.read_text(encoding="utf-8").splitlines()]
            self.assertEqual("kicked", command["payload"]["cost_option"])
            command["payload"]["cost_option"] = "normal"
            commands.write_text(json.dumps(command) + "\n", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, f"Replay diverged after command {command['sequence']}"):
                replay_record(path, self.db, verify=True)

    def test_malformed_free_power_up_choices_do_not_commit_usage(self):
        game = self.session(1180701)
        card = self.add(game.engine, "Generic Zero Price Power Up", ref="POWER")
        hidden = self.add(game.engine, "Kicker Payment Witness", ref="HIDDEN-KICKER")
        cast = self.ready(game, card, {"C": 5, "G": 1})
        self.checkpoint(game)
        result = game.act("pilot:A", {"action_id": cast["id"], "pay": "auto"})
        self.assertTrue(result.ok, result.summary)
        self.advance_to(game, lambda s: s.state.cards[card.object_id].zone == "battlefield")
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        activate, = [row for row in actions if row["id"].startswith("activate:" + card.ref + ":")]
        option, = activate["cost_options"]
        self.assertFalse(any(option["requirements"].values()))
        before = authoritative_state_hash(game.state)
        command = {"action_id": activate["id"], "pay": "auto"}
        for invalid in (False, 0, "", [], {}):
            with self.subTest(invalid=invalid):
                result = game.act("pilot:A", {**command, "cost_option": invalid})
                self.assertFalse(result.ok)
                self.assertEqual(before, authoritative_state_hash(game.state))
                self.assertFalse(game.state.stack)
        result = game.act("pilot:A", {**command, "cost_option": option["id"]})
        self.assertTrue(result.ok, result.summary)
        self.advance_to(game, lambda s: not s.state.stack)
        self.assertEqual(1, game.state.cards[card.object_id].counters["+1/+1"])
        for seat in "BCD":
            self.assertNotIn(hidden.ref, json.dumps(game.packet("pilot:" + seat, full=True)))
        self.replay(game)
