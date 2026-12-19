from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune import token_creation as creation
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.rules.capabilities import load_default_capability_registry
from quorune.token_copy_recipes import TokenCopyExceptionSpec
from quorune.token_copy_runtime import _recipe_snapshot
from scripts.build_test_database import build_fixture_database


class TokenTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "token-eligibility.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/graveyard-target-token-copy-cards.json"], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Token eligibility", [
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 30),
        ], ["Isamaru, Hound of Konda"])

    def test_repair286_tokens_TokenTests_catalog(self):
        engine = self.session(286001).engine
        before = deepcopy(engine.state.to_dict())
        self.assertEqual([], engine.create_token("A", name="Thought Scour"))
        self.assertEqual(before, engine.state.to_dict())
        ref, = engine.create_token("B", name="Runeclaw Bear")
        card = engine._resolve_object("B", ref, zones={"battlefield"})
        self.assertEqual(self.db.lookup("Runeclaw Bear").oracle_id, card.oracle_id)
        self.assertEqual([2, 2], [engine._numeric_stat(card.object_id, stat)
                                  for stat in ("power", "toughness")])

    def test_repair286_tokens_TokenTests_color(self):
        engine = self.session(286002).engine
        colors = ["U"]
        args = dict(name="Clue", characteristics={"colors": colors, "keywords": ["Flying"]})
        plan = creation.preview_token_creation(engine, "A", quantity=1, attacking_groups=(), **args)
        ref, = engine.create_token("A", **args)
        colors.clear()
        values = engine._resolve_object("A", ref).annotations["token_characteristics"]
        self.assertEqual(["U"], values["colors"])
        self.assertEqual(["U"], plan.specs[0]["characteristics"]["colors"])
        self.assertTrue(values["activated_abilities"])
        self.assertEqual(["Flying"], values["keywords"])
        with self.assertRaises(creation.TokenCreationError):
            creation.create_tokens(engine, "A", name="Clue", characteristics={"colors": ["U", "U"]})

    def test_repair286_tokens_TokenTests_departure(self):
        engine = self.session(286003).engine
        card = self.add(engine, "Runeclaw Bear", zone="exile")
        image = creation.token_copy_snapshot(engine, card)
        engine.move_card(card.object_id, "hand", log=False)
        before = deepcopy(engine.state.to_dict())
        args = dict(name="", copy_of=card.object_id, copy_source_zone="exile")
        self.assertEqual([], engine.create_token("A", **args))
        self.assertFalse(creation.preview_token_creation(
            engine, "A", quantity=1, attacking_groups=(), **args).specs)
        self.assertEqual(before, engine.state.to_dict())
        ref, = engine.create_token("A", copy_snapshot=image, **args)
        self.assertEqual("Runeclaw Bear", engine._resolve_object("A", ref).printed_name)

    def test_repair286_tokens_TokenTests_types(self):
        engine = self.session(286004).engine
        card = self.add(engine, "Runeclaw Bear")
        image = creation.token_copy_snapshot(engine, card)
        args = dict(name="", copy_of=card.ref, copy_snapshot=image, copy_source_zone="stack")
        override = {"type_line": "Kindred Artifact — Clue"}
        with patch.object(creation, "_token_replacement_effects",
                          wraps=creation._token_replacement_effects) as effects:
            creation.preview_token_creation(engine, "A", quantity=1, attacking_groups=(),
                                            characteristics=override, **args)
            self.assertEqual({"artifact", "kindred"}, effects.call_args.args[2])
            self.assertEqual({"clue"}, effects.call_args.args[3])
        exception = TokenCopyExceptionSpec(add_card_types=("artifact",))
        for line in ("Land", "Instant", "Kindred Sorcery"):
            image["characteristics"]["type_line"] = line
            self.assertIsNone(_recipe_snapshot(engine, image, exception, spell=True))
            self.assertEqual([], engine.create_token("A", characteristics=override, **args))
