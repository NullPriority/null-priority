"""One source-or-Zombie entry snapshots only non-Zombie creatures."""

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
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.qualified_entry_effects import zombie_entry_shrink_condition, zombie_entry_shrink_effect
from scripts.build_test_database import build_fixture_database


GHOUL = "Noxious Ghoul"
COMMANDER = "Isamaru, Hound of Konda"


class NoxiousGhoulTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        support = {
            "bound-effect-program-cards.json": {"Generic Bound Plains", "Grizzly Bears"},
            "source-attack-alone-cards.json": {COMMANDER},
            "shared-card-records.json": {"Walking Corpse"},
        }
        files = [ROOT / "tests/fixtures/noxious-ghoul-cards.json"]
        for basename, names in support.items():
            data = json.loads((ROOT / "tests/fixtures" / basename).read_bytes())
            records = data["cards"]
            if isinstance(records, dict):
                records = records.values()
            cards = [row for row in records if row.get("name") in names]
            assert names == {row["name"] for row in cards}
            ids = {row["oracle_id"] for row in cards}
            data["cards"] = cards
            data["rulings"] = [row for row in data.get("rulings", ()) if row["oracle_id"] in ids]
            path = folder / basename
            path.write_text(json.dumps(data), encoding="utf-8")
            files.append(path)
        db = folder / "noxious-ghoul.sqlite3"
        build_fixture_database(files, db)
        cls.db = CardDatabase(db)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(GHOUL, [
            DeckEntry(COMMANDER, 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], [COMMANDER])

    def test_ghoul_triggers_once_on_itself_and_on_a_different_controllers_zombie(self):
        for own_entry in (False, True):
            with self.subTest(own_entry=own_entry):
                game = self.session(2053479 + own_entry)
                ghoul = self.add(game.engine, GHOUL, zone="hand" if own_entry else "battlefield", ref="ghoul-original")
                zombie = self.add(game.engine, "Walking Corpse", seat="B",
                                  zone="battlefield" if own_entry else "hand", ref="ghoul-opponent-zombie")
                own = self.add(game.engine, "Grizzly Bears", ref="ghoul-controlled-nonzombie")
                foreign = self.add(game.engine, "Grizzly Bears", seat="B", ref="ghoul-foreign-nonzombie")
                self.assert_closed(game, ghoul)
                actor = "A" if own_entry else "B"
                payment = {"C": 3, "B": 2} if own_entry else {"C": 1, "B": 1}
                self.prepare(game, actor=actor, active=actor, mana=payment)
                self.checkpoint(game)
                self.cast_for(game, actor, ghoul if own_entry else zombie)
                self.resolve_top(game)
                self.assertEqual(1, self.trigger_count(game, ghoul))
                game = self.replay(game, load=True)
                self.settle(game)
                for creature in (own, foreign):
                    self.assertEqual((1, 1), tuple(game.engine._numeric_stat(creature.object_id, stat)
                                                   for stat in ("power", "toughness")))
                self.assertEqual((2, 2), tuple(game.engine._numeric_stat(zombie.object_id, stat)
                                               for stat in ("power", "toughness")))
                self.replay(game, load=True)

    def test_ghoul_requires_the_original_non_zombie_result_and_public_entry_shape(self):
        import _quorune_rules_native as native

        card = self.db.lookup(GHOUL, fuzzy=False)
        options = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        ir = compile_oracle_card(card, **options)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        trigger, = ir.faces[0].nodes
        self.assertEqual(("permanent.enter", zombie_entry_shrink_condition(), (zombie_entry_shrink_effect(),)),
                         (trigger.event, trigger.event_condition, trigger.effects))
        with patch.object(native, "native_source_or_zombie_entry_shrink_body", return_value=None):
            fallback = compile_oracle_card(card, **options)
            self.assertEqual("exact", fallback.status, fallback.material_residuals)
            fallback_trigger, = fallback.faces[0].nodes
            self.assertEqual("fixed-typed-effect-subtype-entry-trigger-v1", fallback_trigger.template_id)
            self.assertEqual((trigger.event, trigger.event_condition, trigger.effects),
                             (fallback_trigger.event, fallback_trigger.event_condition, fallback_trigger.effects))
