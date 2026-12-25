"""Direct CR 702 witnesses using the existing engine fixtures."""
import scenario_protocol_fixture as scenario
import json
from pathlib import Path
import tempfile
import unittest

from common import ROOT
from fake_runtime_support import run_afflict_blocked_and_unblocked, run_bare_vanishing
import test_extort_rules as extort
import test_fixed_counter_keyword_activations as counters
import test_vanishing_rules as vanish
from quorune.carddb import CardDatabase
from quorune.record import authoritative_state_hash, checkpoint_envelope, replay_record
from scripts.build_test_database import build_fixture_database, read_card_fixture


class CounterCosts(unittest.TestCase):
    def verify_activation(self, name, zone, quantity):
        fixture = counters.FixedCounterKeywordRuntimeTests
        fixture.setUpClass()
        self.addCleanup(fixture.tearDownClass)
        helper = fixture()
        session = helper.session(2150501, players=4)
        card, recipient, ability = helper.stage_keyword(
            session, name=name, source_zone=zone, ref="cost-witness"
        )
        session.initial_checkpoint = checkpoint_envelope(session.state)
        session.commands.clear()
        session.decisions.clear()
        command = {"action_id": f"activate:{card.ref}:{ability.ability_id}"}
        if zone == "graveyard":
            command["targets"] = [recipient.ref]
        before = authoritative_state_hash(session.state)
        self.assertFalse(session.act("pilot:C", command).ok)
        self.assertEqual(before, authoritative_state_hash(session.state))
        result = scenario.accepted_action(self, session.act, "pilot:A", command)
        if zone == "graveyard":
            self.assertEqual("exile", card.zone)
        else:
            self.assertTrue(card.tapped)
        self.assertEqual(0, recipient.counters.get("+1/+1", 0))
        helper.pass_until(session, lambda: not session.state.stack)
        self.assertEqual(quantity, recipient.counters.get("+1/+1", 0))
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "counter-cost"
            session.save(path)
            replay = replay_record(path, helper.db, verify=True)
        self.assertTrue(replay["ok"], replay)
        self.assertEqual(authoritative_state_hash(session.state), replay["final_state_hash"])

    def test_outlast(self):
        self.verify_activation("Abzan Battle Priest", "battlefield", 1)

    def test_scavenge(self):
        self.verify_activation("Deadbridge Goliath", "graveyard", 5)


class SeparateTriggers(unittest.TestCase):
    def fixture(self, cls):
        cls.setUpClass()
        self.addCleanup(cls.tearDownClass)
        helper = cls()
        folder = Path(cls.temporary.name)
        fixtures = ROOT / "tests/fixtures"
        data = read_card_fixture(fixtures / "vanishing-cards.json")
        template = next(row for row in data["cards"] if row["name"] == "Generic Repeated Vanishing")
        for name, keyword, text in (
            ("Bare Clock", "Vanishing", "Vanishing"),
            ("Double Tithe", "Extort", "Extort, extort"),
        ):
            data["cards"].append(dict(template, name=name, keywords=[keyword],
                oracle_id="fixture:" + name.lower().replace(" ", "-"), oracle_text=text))
        source = folder / "independent.json"
        source.write_text(json.dumps(data), encoding="utf-8")
        db = folder / "additional.sqlite3"
        build_fixture_database([fixtures / "bound-effect-program-cards.json", source], db)
        helper.db = CardDatabase(db)
        self.addCleanup(helper.db.close)
        return helper

    def test_bare_vanishing(self):
        run_bare_vanishing(self, vanish)

    def test_repeated_vanishing(self):
        helper = self.fixture(vanish.VanishingRuntimeTests)
        session = helper.session(2150503)
        card = helper.add(session.engine, "Generic Repeated Vanishing", zone="hand")
        action = helper.ready(session, card, {"W": 1})
        helper.checkpoint(session)
        result = scenario.accepted_action(self, session.act, "pilot:A", {"action_id": action["id"], "pay": "auto"})
        helper.resolve(session)
        while getattr(session.state.pending_decision, "kind", None) == "replacement.order":
            option = session.packet("pilot:A", full=True)["decision"]["ctx"]["options"][0]["id"]
            choice = session.act("pilot:A", {"action_id": "choose", "replacement": option})
            self.assertTrue(choice.ok, choice.summary)
            helper.resolve(session)
        self.assertEqual(5, card.counters.get("time", 0))
        helper.replay(session)
        helper.upkeep(session)
        helper.checkpoint(session)
        extort.ExtortRuntimeTests.order_triggers(helper, session)
        self.assertEqual(2, len(session.state.stack))
        helper.resolve_top(session)
        self.assertEqual(4, card.counters["time"])
        helper.resolve(session)
        self.assertEqual(3, card.counters["time"])
        helper.replay(session)

    def test_same_permanent_extort(self):
        helper = self.fixture(extort.ExtortRuntimeTests)
        session = helper.session(2150504)
        helper.add(session.engine, "Double Tithe")
        target = helper.add(session.engine, "Generic Bound Body", seat="B")
        spell = helper.add(session.engine, "Unsummon", zone="hand")
        action = helper.ready(session, spell, {"U": 1, "W": 2})
        helper.checkpoint(session)
        result = scenario.accepted_action(self, session.act, "pilot:A", {
            "action_id": action["id"], "targets": [target.ref], "pay": "auto"
        })
        helper.order_triggers(session)
        self.assertEqual(3, len(session.state.stack))
        for payment in ("W", "decline"):
            if getattr(session.state.pending_decision, "kind", None) != "semantic.choice":
                helper.resolve(session)
            self.assertEqual("semantic.choice", session.state.pending_decision.kind)
            result = scenario.accepted_action(self, session.act, "pilot:A", {"action_id": "choose", "pay": payment})
        helper.resolve(session)
        self.assertEqual([43, 39, 39, 39], [session.state.players[s].life for s in "ABCD"])
        helper.replay(session)

    def test_double_gravestorm(self):
        import test_gravestorm as storm
        cls = storm.GravestormNativeTests
        cls.setUpClass()
        self.addCleanup(cls.tearDownClass)
        helper = cls()
        root = Path(cls.temporary.name)
        source = ROOT / "tests/fixtures/gravestorm-cards.json"
        data = read_card_fixture(source)
        original = next(card for card in data["cards"] if card["name"] == "Follow the Bodies")
        data["cards"].append(dict(original, name="Two Investigations",
            oracle_id="fixture:double-gravestorm", oracle_text="Gravestorm\nGravestorm\nInvestigate."))
        fixture = root / "storm.json"
        fixture.write_text(json.dumps(data), encoding="utf-8")
        db = root / "double.sqlite3"
        build_fixture_database([root / "base.json", fixture], db)
        helper.db = CardDatabase(db)
        self.addCleanup(helper.db.close)
        session = helper.session(2150505)
        source = helper.add(session.engine, "Two Investigations", zone="hand")
        removal = helper.add(session.engine, "Shatter", zone="hand")
        artifact = helper.add(session.engine, "Sol Ring", seat="C")
        helper.assert_closed(session, source)
        helper.prepare(session, mana={"C": 3, "R": 1, "U": 1})
        helper.checkpoint(session)
        helper.cast_for(session, "A", removal, [artifact.ref], reserve={"C": 2, "U": 1})
        self.assertIsNone(helper.resolve(session))
        self.assertEqual("graveyard", artifact.zone)
        helper.cast_for(session, "A", source)
        extort.ExtortRuntimeTests.order_triggers(helper, session)
        self.assertEqual(2, helper.trigger_count(session, source))
        helper.resolve_top(session)
        self.assertEqual(1, helper.trigger_count(session, source))
        self.assertEqual(1, sum(item.kind == "spell_copy" for item in session.state.stack))
        self.assertIsNone(helper.resolve(session))
        self.assertEqual(3, len(helper.clues(session, "A")))
        helper.replay(session, load=True)

    def test_afflict_blocked_and_unblocked(self):
        run_afflict_blocked_and_unblocked(self)
