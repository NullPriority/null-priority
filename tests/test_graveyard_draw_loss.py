import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.drawing import transaction
from quorune.errors import GameRuleError
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.graveyard_draw_loss import BODY, death_result, dependencies
from scripts.build_test_database import build_fixture_database


class GraveyardDrawLossTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        folder = Path(cls.temporary.name)
        commander = "Isamaru, Hound of Konda"
        files = []
        for name, names in (
            ("precons-wave3-cards", {"Corpse Augur"}),
            ("bound-effect-program-cards", {"Generic Bound Plains", "Murder", "Grizzly Bears"}),
            ("source-attack-alone-cards", {commander}),
        ):
            path = folder / (name + ".json")
            data = json.loads((ROOT / "tests/fixtures" / path.name).read_bytes())
            data["cards"] = [card for card in data["cards"] if card["name"] in names]
            ids = {card["oracle_id"] for card in data["cards"]}
            data["rulings"] = [r for r in data.get("rulings", []) if r["oracle_id"] in ids]
            path.write_text(json.dumps(data), encoding="utf-8")
            files.append(path)
        db = folder / "death.sqlite3"
        build_fixture_database(files, db)
        cls.db = CardDatabase(db)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Death", [DeckEntry(commander, 1, "commander"),
                                            DeckEntry("Generic Bound Plains", 30)], [commander])

    def test_shape_and_withdrawal(self):
        self.assertIsNone(death_result(BODY.replace("creature cards", "cards")))
        _, effects, schema, _ = death_result(BODY)
        self.assertTrue(dependencies(effects, schema))
        self.assertFalse(dependencies(effects[::-1], schema))
        self.assertFalse(dependencies((effects[0], dict(effects[1], player="$target.0")), schema))
        self.assert_shared_capability_required("06eb43af-637a-4f73-8071-a7036d4c8c3d",
                                        "quantity_expression.target_player_public_query")

    def test_death_target_retry_replay(self):
        for index, (seat, count) in enumerate((("A", 1), ("B", 2), ("C", 0))):
            s = self.session(34190 + index)
            source = self.add(s.engine, "Corpse Augur")
            self.assert_closed(s, source)
            kill = self.add(s.engine, "Murder", zone="hand")
            for i in range(2):
                self.add(s.engine, "Grizzly Bears", zone="graveyard", seat="B", ref=f"bear-{i}")
            self.prepare(s, mana={"C": 1, "B": 2})
            self.checkpoint(s)
            self.cast(s, "A", kill, [source.ref])
            self.assertEqual("semantic.target", self.resolve(s).kind)
            self.target(s, "A", [seat])
            hand = len(s.state.players["A"].zones["hand"])
            if count:
                original = transaction._record_draw

                def fail(*args, **kwargs):
                    original(*args, **kwargs)
                    raise GameRuleError("draw fault")

                with patch.object(transaction, "_record_draw", side_effect=fail) as fault:
                    for _ in range(8):
                        before = authoritative_state_hash(s.state)
                        result = s.act(s.pending_principals()[0], {"action_id": "pass"})
                        if not result.ok:
                            self.assertEqual(before, authoritative_state_hash(s.state))
                            break
                    fault.assert_called_once()
            s = self.replay(s, load=True)
            self.assertIsNone(self.resolve(s))
            self.assertEqual(hand + count, len(s.state.players["A"].zones["hand"]))
            self.assertEqual(40 - count, s.state.players["A"].life)
            self.assertEqual(40, s.state.players["B"].life)
            self.replay(s, load=True)
