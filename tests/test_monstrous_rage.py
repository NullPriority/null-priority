"""Both Monstrous Rage results refer to its one announced creature."""

import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture

from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.role_token_shapes import SHARED_MONSTER_TARGET_TEMPLATE, shared_monster_target_runtime_dependencies
from scripts.build_test_database import build_fixture_database


RAGE = "Monstrous Rage"


class MonstrousRageTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        support = {
            "bound-effect-program-cards.json": {"Generic Bound Plains"},
            "source-attack-alone-cards.json": {"Isamaru, Hound of Konda"},
        }
        files = [ROOT / "tests" / "fixtures" / "monstrous-rage-cards.json"]
        for filename, names in support.items():
            document = json.loads((ROOT / "tests" / "fixtures" / filename).read_bytes())
            document["cards"] = [card for card in document["cards"] if card["name"] in names]
            assert names == {card["name"] for card in document["cards"]}
            ids = {card["oracle_id"] for card in document["cards"]}
            document["rulings"] = [row for row in document.get("rulings", ()) if row["oracle_id"] in ids]
            file = folder / filename
            file.write_text(json.dumps(document), encoding="utf-8")
            files.append(file)
        path = folder / "monstrous-rage.sqlite3"
        build_fixture_database(files, path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(RAGE, [
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"),
            DeckEntry("Generic Bound Plains", 30),
        ], ["Isamaru, Hound of Konda"])

    def test_monstrous_rage_uses_the_same_opposing_creature_for_the_modifier_and_role(self):
        for blink in (False, True):
            with self.subTest(blink=blink):
                game = self.session(311825 + int(blink))
                rage = self.add(game.engine, RAGE, zone="hand", ref="rage-card")
                creature = self.add(game.engine, "Grizzly Bears", seat="B", ref="rage-subject")
                decoy = self.add(game.engine, "Grizzly Bears", seat="C", ref="rage-untouched")
                answer = self.add(game.engine, "Cloudshift", seat="B", zone="hand", ref="rage-response")
                self.assert_closed(game, rage)
                self.prepare(game, mana={"R": 1})
                game.state.players["B"].mana_pool["W"] = 1
                self.checkpoint(game)
                self.cast_for(game, "A", rage, [creature.ref])
                self.assertEqual([creature.ref], game.state.stack[-1].targets)
                if blink:
                    previous = creature.logical_object_id
                    self.cast_for(game, "B", answer, [creature.ref])
                    self.resolve_top(game)
                    self.assertNotEqual(previous, game.state.cards[creature.object_id].logical_object_id)
                game = self.replay(game, load=True)
                self.assertIsNone(self.resolve(game))
                roles = [card for card in game.state.cards.values() if card.is_token and card.zone == "battlefield"]
                if blink:
                    self.assertEqual([], roles)
                    self.assertEqual(2, game.engine._numeric_stat(creature.object_id, "power"))
                else:
                    role, = roles
                    self.assertEqual(("A", creature.object_id), (role.controller, role.attached_to))
                    self.assertEqual((5, 3), tuple(game.engine._numeric_stat(creature.object_id, stat)
                                                  for stat in ("power", "toughness")))
                    self.assertIn("Trample", game.engine._effective_card_data(game.state.cards[creature.object_id])["keywords"])
                self.assertEqual(2, game.engine._numeric_stat(decoy.object_id, "power"))
                self.replay(game, load=True)

    def test_monstrous_rage_rejects_changed_targets_grants_and_missing_prefix(self):
        card = self.db.lookup(RAGE, fuzzy=False)
        ir = compile_oracle_card(card, capability_registry=self.registry, capability_profile="commander_review")
        self.assertEqual("exact", ir.status)
        spell, = (node for node in ir.faces[0].nodes if node.template_id == SHARED_MONSTER_TARGET_TEMPLATE)
        self.assertEqual(1, spell.target_schema["count"])
        self.assertNotIn("controller_relation", spell.target_schema)
        grant, role = spell.effects
        program = SimpleNamespace(provenance={"template_id": spell.template_id}, effects=spell.effects,
                                  event="resolve", active_zone="stack", coverage=spell.mechanics,
                                  target_schema=spell.target_schema, cost_schema=None, event_condition=None, handlers=())
        self.assertIn("token.creation.predefined_role", shared_monster_target_runtime_dependencies(program))
        for effects in ((role,), (role, grant), ({**grant, "power": 3}, role),
                        (grant, {**role, "aura_target_ref": "$target.1"})):
            program.effects = effects
            with self.assertRaises(ValueError):
                shared_monster_target_runtime_dependencies(program)
