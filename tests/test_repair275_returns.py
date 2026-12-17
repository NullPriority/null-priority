import json
import tempfile
import unittest
from pathlib import Path

from common import ROOT
import test_graft_rules as graft
from quorune.death_return import DeathReturnError, DeathReturnSpec
from quorune.semantic_choices.death_return import DeathReturnWithCounterHandler, SemanticChoiceError


class ReturnTests(unittest.TestCase):
    def test_closed_return(self):
        for keyword in ("persist", "undying"):
            spec = DeathReturnSpec.for_keyword(keyword)
            effect = spec.effect_descriptor()
            self.assertEqual(spec, DeathReturnSpec.from_effect(effect))
            for field, value in (("entry_counter", "charge"), ("rule_id", True)):
                with self.assertRaises(DeathReturnError):
                    DeathReturnSpec.from_effect({**effect, field: value})
        for malformed in (None, {1: None, "unknown": None}):
            with self.assertRaises(SemanticChoiceError):
                DeathReturnWithCounterHandler().prepare(malformed, None)


class SeparateGraftTests(unittest.TestCase):
    session = graft.GraftRuntimeTests.session
    add = graft.GraftRuntimeTests.add
    ready = graft.GraftRuntimeTests.ready
    checkpoint = graft.GraftRuntimeTests.checkpoint
    replay = graft.GraftRuntimeTests.replay
    choose = graft.GraftRuntimeTests.choose
    cast = graft.GraftRuntimeTests.cast
    resolve = graft.GraftRuntimeTests.resolve
    order_triggers = graft.counter_witnesses.CounterPlacementEventRuntimeTests.order_triggers

    def test_separate_moves(self):
        fixtures = ROOT / "tests/fixtures"
        rows = json.loads((fixtures / "graft-cards.json").read_text(encoding="utf-8"))["cards"]
        row = next(card for card in rows if card.get("name") == "Simic Initiate")
        row.update(name="Double Graft Witness", oracle_text="Graft 1, Graft 2")
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "double.sqlite3"
            source = path.with_suffix(".json")
            source.write_text(json.dumps({"cards": [row]}), encoding="utf-8")
            graft.build_fixture_database([fixtures / "bound-effect-program-cards.json", source], path)
            self.db = graft.CardDatabase(path)
            try:
                self.registry = graft.load_default_capability_registry()
                self.deck = graft.DeckDefinition("Graft", [
                    graft.DeckEntry("Generic Bound Commander", 1, "commander"),
                    graft.DeckEntry("Generic Bound Plains", 30)], ["Generic Bound Commander"])
                session = self.session(275058)
                engine = session.engine
                donor = self.add(engine, row["name"], zone="hand")
                recipient = self.add(engine, "Generic Bound Body", zone="hand")
                self.ready(session, donor, {"G": 3, "W": 4, "C": 8})
                self.checkpoint(session)
                self.cast(session, donor)
                self.assertEqual({"+1/+1": 3}, engine.state.cards[donor.object_id].counters)
                self.cast(session, recipient)
                self.choose(session, "decline")
                self.assertEqual({}, engine.state.cards[recipient.object_id].counters)
                self.choose(session, "move")
                self.assertEqual({"+1/+1": 2}, engine.state.cards[donor.object_id].counters)
                self.assertEqual({"+1/+1": 1}, engine.state.cards[recipient.object_id].counters)
                self.replay(session, load=True)
            finally:
                self.db.close()
