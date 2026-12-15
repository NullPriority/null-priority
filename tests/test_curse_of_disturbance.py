"""The enchanted-player declaration yields the two distinct Zombie recipients."""

import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.attachments import attach_to_player
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.attack_batches import ATTACKING_OPPONENT_TOKEN_FIELD, attacking_opponent_token_effects
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database


CURSE = "Curse of Disturbance"
COMMANDER = "Isamaru, Hound of Konda"


class CurseOfDisturbanceTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        support = {
            "bound-effect-program-cards.json": {"Generic Bound Plains", "Grizzly Bears"},
            "source-attack-alone-cards.json": {COMMANDER},
            "shared-card-records.json": {"Island", "Unsummon"},
        }
        files = [ROOT / "tests/fixtures/curse-of-disturbance-cards.json"]
        for basename, names in support.items():
            doc = json.loads((ROOT / "tests/fixtures" / basename).read_bytes())
            rows = doc["cards"]
            if isinstance(rows, dict):
                rows = [rows[name] for name in sorted(names)]
            cards = [row for row in rows if row.get("name") in names]
            assert names == {row["name"] for row in cards}
            ids = {row["oracle_id"] for row in cards}
            doc["cards"] = cards
            doc["rulings"] = [row for row in doc.get("rulings", ()) if row["oracle_id"] in ids]
            path = folder / basename
            path.write_text(json.dumps(doc), encoding="utf-8")
            files.append(path)
        db = folder / "curse-of-disturbance.sqlite3"
        build_fixture_database(files, db)
        cls.db = CardDatabase(db)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(CURSE, [
            DeckEntry(COMMANDER, 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], [COMMANDER])

    def test_disturbance_creates_one_per_current_eligible_attacking_seat(self):
        for mode in ("hostile_attack", "own_attack", "attacker_left"):
            with self.subTest(mode=mode):
                game = self.session(2723426 + len(mode))
                curse_owner = "A" if mode == "own_attack" else "C"
                curse = self.add(game.engine, CURSE, seat=curse_owner, ref="disturbance-curse")
                attach_to_player(game.state.cards, game.state.players, curse, "B", source_timestamp=curse.zone_timestamp)
                attacking = self.add(game.engine, "Grizzly Bears", ref="disturbance-attacker")
                other = self.add(game.engine, "Grizzly Bears", ref="disturbance-other-attacker")
                response = self.add(game.engine, "Unsummon", seat="B", zone="hand", ref="disturbance-bounce")
                attacking.acquired_control_turn_count = other.acquired_control_turn_count = -1
                self.assert_closed(game, curse)
                self.prepare(game)
                if mode == "attacker_left":
                    self.add(game.engine, "Island", seat="B", ref="disturbance-response-land")
                self.checkpoint(game)
                second = "D" if mode == "attacker_left" else "B"
                self.attack(game, [(attacking, "B"), (other, second)])
                self.assertEqual(1, self.trigger_count(game, curse))
                if mode == "attacker_left":
                    self.cast_for(game, "B", response, [attacking.ref])
                    self.resolve_top(game)
                    self.assertEqual("hand", game.state.cards[attacking.object_id].zone)
                game = self.replay(game, load=True)
                self.resolve_top(game)
                tokens = [card for card in game.state.cards.values() if card.zone == "battlefield" and card.is_token]
                expected = ["A", "C"] if mode == "hostile_attack" else [curse_owner]
                self.assertEqual(expected, sorted(card.controller for card in tokens))
                for card in tokens:
                    self.assertEqual("Zombie Token", card.printed_name)
                    self.assertEqual({"B"}, set(game.engine._effective_card_data(card)["colors"]))
                    self.assertEqual((2, 2), tuple(game.engine._numeric_stat(card.object_id, stat)
                                                  for stat in ("power", "toughness")))
                self.replay(game, load=True)

    def test_disturbance_uses_its_exact_zombie_body_and_keeps_the_older_gold_wire(self):
        import _quorune_rules_native as native

        card = self.db.lookup(CURSE, fuzzy=False)
        options = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        ir = compile_oracle_card(card, **options)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        trigger, = (node for node in ir.faces[0].nodes if node.kind == "triggered_ability")
        self.assertEqual(attacking_opponent_token_effects(2), trigger.effects)
        self.assertEqual(1, attacking_opponent_token_effects()[1][ATTACKING_OPPONENT_TOKEN_FIELD])
        self.assertEqual("Gold Token", attacking_opponent_token_effects()[0]["name"])
        with patch.object(native, "native_attached_zombie_body", return_value=False):
            self.assertNotEqual("exact", compile_oracle_card(card, **options).status)
