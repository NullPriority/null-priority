"""The Avatar result adds one subtype and four keywords to its controlled target."""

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
from quorune.resolution_characteristic_model import (
    AVATAR_GRANTED_KEYWORDS, AVATAR_KEYWORD_GRANT_VERSION, fixed_resolution_characteristic_instruction,
)
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database


AVATAR = "Enter the Avatar State"
COMMANDER = "Isamaru, Hound of Konda"


class EnterTheAvatarStateTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        support = {
            "bound-effect-program-cards.json": {"Generic Bound Plains", "Grizzly Bears", "Murder"},
            "source-attack-alone-cards.json": {COMMANDER},
        }
        files = [ROOT / "tests/fixtures/enter-the-avatar-state-cards.json"]
        for basename, names in support.items():
            data = json.loads((ROOT / "tests/fixtures" / basename).read_bytes())
            cards = [row for row in data["cards"] if row.get("name") in names]
            assert names == {row["name"] for row in cards}
            ids = {row["oracle_id"] for row in cards}
            data["cards"] = cards
            data["rulings"] = [row for row in data.get("rulings", ()) if row["oracle_id"] in ids]
            path = folder / basename
            path.write_text(json.dumps(data), encoding="utf-8")
            files.append(path)
        db = folder / "enter-the-avatar-state.sqlite3"
        build_fixture_database(files, db)
        cls.db = CardDatabase(db)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(AVATAR, [
            DeckEntry(COMMANDER, 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], [COMMANDER])

    def test_avatar_retains_bear_and_adds_all_four_keywords_for_the_current_turn(self):
        game = self.session(7193437)
        spell = self.add(game.engine, AVATAR, zone="hand", ref="avatar-spell")
        recipient = self.add(game.engine, "Grizzly Bears", ref="avatar-owned-recipient")
        opposing = self.add(game.engine, "Grizzly Bears", seat="B", ref="avatar-opposing-recipient")
        murder = self.add(game.engine, "Murder", seat="B", zone="hand", ref="avatar-forbidden-spell")
        self.assert_closed(game, spell)
        self.prepare(game, mana={"C": 4, "W": 1})
        game.state.players["B"].mana_pool.update({"C": 1, "B": 2})
        self.checkpoint(game)
        offer = self.action(game, "A", spell)
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:A", {"action_id": offer["id"], "targets": [opposing.ref], "pay": "auto"}).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.cast_for(game, "A", spell, [recipient.ref])
        self.settle(game)
        game = self.replay(game, load=True)
        creature = game.state.cards[recipient.object_id]
        self.assertEqual(({"creature"}, {"bear", "avatar"}), game.engine._effective_type_parts(creature)[:2])
        expected = {"flying", "first strike", "lifelink", "hexproof"}
        self.assertTrue(expected <= set(game.engine._combat_keywords(creature)))
        self.priority(game, "B")
        offered = self.action(game, "B", game.state.cards[murder.object_id])
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:B", {"action_id": offered["id"], "targets": [recipient.ref], "pay": "auto"}).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        turn = game.state.turn_sequence
        self.until(game, lambda current: current.state.turn_sequence > turn)
        creature = game.state.cards[recipient.object_id]
        self.assertEqual({"bear"}, game.engine._effective_type_parts(creature)[1])
        self.assertFalse(expected & set(game.engine._combat_keywords(creature)))
        self.replay(game, load=True)

    def test_avatar_four_keyword_descriptor_rejects_the_historical_three_keyword_wire(self):
        import _quorune_rules_native as native

        card = self.db.lookup(AVATAR, fuzzy=False)
        options = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        ir = compile_oracle_card(card, **options)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        effect, = ir.faces[0].nodes[0].effects
        spec, selection = fixed_resolution_characteristic_instruction(effect)
        self.assertEqual(("Avatar", AVATAR_GRANTED_KEYWORDS, AVATAR_KEYWORD_GRANT_VERSION, "$target.0"),
                         (spec.subtype, spec.keywords, spec.schema_version, selection))
        with self.assertRaises(ValueError):
            fixed_resolution_characteristic_instruction({**effect, "characteristics": {
                **effect["characteristics"], "schema_version": 3,
            }})
        compiler = native.TemporaryInteractionCompiler

        class WithdrawAvatar:
            def __getattr__(self, name):
                return getattr(compiler, name)

            def avatar_four_keyword_result_text(self, _):
                return False

        with patch.object(native, "TemporaryInteractionCompiler", WithdrawAvatar()):
            self.assertNotEqual("exact", compile_oracle_card(card, **options).status)
