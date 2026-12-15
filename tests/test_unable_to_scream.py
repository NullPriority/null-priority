"""A live Aura prevents face-up effects and the ordinary special action."""

import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.semantic_runtime.face_up_admission import FACE_UP_ADMISSION_EVENT
from scripts.build_test_database import build_fixture_database


AURA = "Unable to Scream"
MORPH = "Battering Craghorn"
COMMANDER = "Isamaru, Hound of Konda"


class UnableToScreamTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        support = {
            "bound-effect-program-cards.json": {"Generic Bound Plains", "Disenchant"},
            "source-attack-alone-cards.json": {COMMANDER},
            "shared-card-records.json": {MORPH, "Break Open"},
        }
        files = [ROOT / "tests/fixtures/unable-to-scream-cards.json"]
        for basename, names in support.items():
            data = json.loads((ROOT / "tests/fixtures" / basename).read_bytes())
            rows = data["cards"]
            if isinstance(rows, dict):
                rows = [rows[name] for name in sorted(names)]
            cards = [row for row in rows if row.get("name") in names]
            assert names == {row["name"] for row in cards}
            ids = {row["oracle_id"] for row in cards}
            data["cards"] = cards
            data["rulings"] = [row for row in data.get("rulings", ()) if row["oracle_id"] in ids]
            path = folder / basename
            path.write_text(json.dumps(data), encoding="utf-8")
            files.append(path)
        db = folder / "unable-to-scream.sqlite3"
        build_fixture_database(files, db)
        cls.db = CardDatabase(db)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(AURA, [
            DeckEntry(COMMANDER, 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], [COMMANDER])

    def _actions(self, game):
        self.priority(game, "A")
        return {action["id"] for action in game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]}

    def test_unable_prevents_paid_and_forced_face_up_until_ordinary_aura_removal(self):
        game = self.session(7083462)
        morph = self.add(game.engine, MORPH, zone="hand", ref="unable-face-down-creature")
        aura = self.add(game.engine, AURA, zone="hand", ref="unable-aura")
        forced = self.add(game.engine, "Break Open", seat="B", zone="hand", ref="unable-forced-face-up")
        remove = self.add(game.engine, "Disenchant", seat="B", zone="hand", ref="unable-remove-aura")
        self.assert_closed(game, aura)
        self.assert_closed(game, morph)
        self.assert_closed(game, forced)
        self.prepare(game, mana={"C": 6, "U": 2, "R": 6})
        game.state.players["B"].mana_pool.update({"C": 2, "R": 1, "W": 1})
        self.checkpoint(game)
        face_down = f"cast-morph:{morph.ref}"
        self.assertIn(face_down, self._actions(game))
        result = game.act("pilot:A", {"action_id": face_down, "pay": "auto"})
        self.assertTrue(result.ok, result.summary)
        self.settle(game)
        current = game.state.cards[morph.object_id]
        self.assertTrue(current.face_down)
        turn_up = f"turn-face-up:{current.ref}"
        self.assertIn(turn_up, self._actions(game))

        self.cast_for(game, "A", aura, [current.ref])
        self.settle(game)
        self.assertEqual(morph.object_id, game.state.cards[aura.object_id].attached_to)
        self.assertNotIn(turn_up, self._actions(game))
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:A", {"action_id": turn_up, "pay": "auto"}).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))

        self.cast_for(game, "B", forced, [current.ref])
        self.settle(game)
        game = self.replay(game, load=True)
        self.assertTrue(game.state.cards[morph.object_id].face_down)
        self.assertNotIn(MORPH, json.dumps(game.packet("pilot:B", full=True)))
        self.cast_for(game, "B", remove, [game.state.cards[aura.object_id].ref])
        self.settle(game)
        self.assertEqual("graveyard", game.state.cards[aura.object_id].zone)
        self.assertIn(turn_up, self._actions(game))
        red_before = game.state.players["A"].mana_pool["R"]
        result = game.act("pilot:A", {"action_id": turn_up, "pay": "auto"})
        self.assertTrue(result.ok, result.summary)
        self.assertFalse(game.state.cards[morph.object_id].face_down)
        self.assertLessEqual(game.state.players["A"].mana_pool.get("R", 0), red_before - 2)
        self.replay(game, load=True)

    def test_unable_requires_the_exact_native_attached_prohibition(self):
        import _quorune_rules_native as native

        card = self.db.lookup(AURA, fuzzy=False)
        options = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        ir = compile_oracle_card(card, **options)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        rule, = (node for node in ir.faces[0].nodes if node.event == FACE_UP_ADMISSION_EVENT)
        self.assertIsNone(rule.target_schema)
        self.assertEqual(1, len(rule.handlers))
        compiler = native.AttachmentReassignment

        class WithdrawFaceUpProhibition:
            def __getattr__(self, name):
                return getattr(compiler, name)

            def attached_face_up_prohibition_text(self, _):
                return False

        with patch.object(native, "AttachmentReassignment", WithdrawFaceUpProhibition()):
            self.assertNotEqual("exact", compile_oracle_card(card, **options).status)
