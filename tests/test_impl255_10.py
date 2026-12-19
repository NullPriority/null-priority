"""CR 206.3 public membership against the live characteristic evaluator."""

from pathlib import Path
import tempfile
import unittest

from common import ROOT, add_fixture_permanent, make_rules_fixture_session
from quorune.carddb import CardDatabase
from quorune.compiler.original_set import OriginalSet
from quorune.deck import DeckDefinition, DeckEntry
from quorune.engine import CommanderEngine
from quorune.model import GameState
from quorune.record import authoritative_state_hash
from scripts.build_test_database import build_fixture_database


class OriginalSetEngineTests(unittest.TestCase):
    def test_effective_names_are_reread_after_copy_and_checkpoint_restore(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "membership.sqlite3"
            build_fixture_database([ROOT / "tests/fixtures/bound-effect-program-cards.json"], path)
            with CardDatabase(path) as db:
                deck = DeckDefinition(
                    "Original set membership",
                    [DeckEntry("Generic Bound Commander", 1, "commander"),
                     DeckEntry("Generic Bound Plains", 30)],
                    ["Generic Bound Commander"],
                )
                session = make_rules_fixture_session(db, deck, deck, seed=20603, players=4)
                engine = session.engine
                subjects = [
                    add_fixture_permanent(engine, db, seat=seat, name="Generic Bound Body", ref=ref)
                    for seat, ref in zip("ABCD", ("p1", "p2", "p3", "p4"))
                ]

                def snapshot(host):
                    before = authoritative_state_hash(host.state)
                    result = tuple(selector.permanent_refs(host) for selector in OriginalSet)
                    self.assertEqual(before, authoritative_state_hash(host.state))
                    return result

                self.assertEqual(((), (), ()), snapshot(engine))
                for card, name in zip(subjects, ("Aladdin", "Amulet of Kroog", "Abbey Matron", "Aladdin")):
                    card.annotations["copy_overrides"] = {"name": name}
                initial = (("p1", "p4"), ("p2",), ("p3",))
                self.assertEqual(initial, snapshot(engine))
                checkpoint = engine.state.to_dict()

                def change(host):
                    for subject, name in zip(subjects, ("Island", "Abbey Matron", "Amulet of Kroog", "Forest")):
                        current = host.state.cards[subject.object_id]
                        current.annotations["copy_overrides"] = {"name": name}
                    return snapshot(host)

                changed = change(engine)
                self.assertEqual(((), ("p3",), ("p2",)), changed)
                restored = CommanderEngine(db, GameState.from_dict(checkpoint), engine.semantics)
                self.assertEqual(initial, snapshot(restored))
                self.assertEqual(changed, change(restored))
