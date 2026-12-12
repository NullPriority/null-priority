"""CR 111.2, 603.3d, and 702.16: targeted creation with intrinsic protection."""

from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.ability_fragments import canonical_ability_fragments, protection_specs
from quorune.carddb import CardDatabase, CardRecord
from quorune.compiler.token_templates import fixed_token_creation_effect_template
from quorune.deck import DeckDefinition, DeckEntry
from quorune.fixed_token_production import TYPED_TOKEN_ABILITY_CAPABILITY_ID
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database


PROFILE = "commander_review"
PROTECTION = "protection.typed.debt"
FIXTURES = ROOT / "tests" / "fixtures"


class FixedTokenColorProtectionCompilerTests(unittest.TestCase):
    def test_source_span_and_recipient_survive_token_definition_composition(self):
        text = ("When this creature enters, target opponent creates "
                "two 3/3 green Centaur creature tokens with protection from black.")
        card = CardRecord(
            oracle_id="fixture:protected-token-maker", name="Fixture Protection",
            mana_cost="{B}{B}", mana_value=2, type_line="Creature — Horror",
            oracle_text=text, power="7", toughness="7", loyalty=None, defense=None,
            colors=("B",), color_identity=("B",), keywords=(), produced_mana=(),
            layout="normal", released_at="2026-01-01", legalities={"commander": "legal"},
            faces=(), raw={},
        )
        registry = load_default_capability_registry()
        ir = compile_oracle_card(card, capability_registry=registry, capability_profile=PROFILE)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        node, = ir.faces[0].nodes
        self.assertEqual(text, node.text)
        self.assertEqual("opponent", node.target_schema["player_relation"])
        self.assertEqual(1, node.target_schema["count"])
        self.assertTrue({PROTECTION, TYPED_TOKEN_ABILITY_CAPABILITY_ID} <= set(node.capability_dependencies))
        effect, = node.effects
        self.assertEqual("$target.0", effect["target"])
        self.assertEqual(2, effect["quantity"])
        self.assertEqual("Centaur Token", effect["name"])

        invalid = replace(card, oracle_text=text.replace("from black", "from everything"))
        ir = compile_oracle_card(invalid, capability_registry=registry, capability_profile=PROFILE)
        self.assertTrue(ir.material_residuals)
        self.assertFalse(any(PROTECTION in node.capability_dependencies for node in ir.faces[0].nodes))

    def test_five_printed_colors_and_exact_intrinsic_protection_clause(self):
        prefix = "Create two 3/3 green Centaur creature tokens"
        for color in ("white", "blue", "black", "red", "green"):
            with self.subTest(color=color):
                self.assertIsNotNone(fixed_token_creation_effect_template(
                    f"{prefix} with protection from {color}.",
                ))
        for quality in ("everything", "artifacts", "blue and from black", "black this turn"):
            with self.subTest(quality=quality):
                self.assertIsNone(fixed_token_creation_effect_template(
                    f"{prefix} with protection from {quality}.",
                ))
        sibling = fixed_token_creation_effect_template(
            "Target opponent creates four 1/1 blue Faerie creature tokens with flying.",
        )
        self.assertEqual(["Flying"], sibling.effect["characteristics"]["keywords"])
        self.assertEqual("$target.0", sibling.effect["target"])


class FixedTokenColorProtectionNativeTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        cls.addClassCleanup(cls.temporary.cleanup)
        folder = Path(cls.temporary.name)
        basics = json.loads((FIXTURES / "bound-effect-program-cards.json").read_bytes())
        basics["cards"] = [card for card in basics["cards"] if card["name"] == "Generic Bound Plains"]
        basics["rulings"] = []
        basic_path = folder / "basics.json"
        basic_path.write_text(json.dumps(basics), encoding="utf-8")
        path = folder / "token-protection.sqlite3"
        build_fixture_database(
            [basic_path, FIXTURES / "targeted-player-creature-token-protection-cards.json"], path,
        )
        cls.db = CardDatabase(path)
        cls.addClassCleanup(cls.db.close)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Token protection", [
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"),
            DeckEntry("Generic Bound Plains", 30),
        ], ["Isamaru, Hound of Konda"])

    def test_hunted_horror_opponent_owns_tokens_and_black_spell_cannot_target_them(self):
        game = self.session(11100270216)
        horror = self.add(game.engine, "Hunted Horror", zone="hand")
        grasp = self.add(game.engine, "Infernal Grasp", seat="C", zone="hand")
        unprotected = self.add(game.engine, "Centaur Courser", seat="B")
        for card in (horror, grasp):
            self.assert_closed(game, card)
        self.prepare(game, mana={"B": 2})
        game.state.players["C"].mana_pool.update({"B": 1, "C": 1})
        self.checkpoint(game)

        self.cast_for(game, "A", horror)
        self.assertEqual("semantic.target", self.resolve(game).kind)
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:A", {"action_id": "choose", "targets": ["A"]}).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.target(game, "A", ["B"])
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertIn("trample", game.engine._combat_keywords(game.state.cards[horror.object_id]))

        tokens = [card for card in game.state.cards.values()
                  if card.is_token and card.zone == "battlefield"]
        self.assertEqual(2, len(tokens))
        for token in tokens:
            self.assertEqual(("B", "B", "Centaur Token"), (token.owner, token.controller, token.printed_name))
            data = game.engine._copyable_characteristics(token)
            self.assertEqual(("3", "3", "Token Creature — Centaur"),
                             (data["power"], data["toughness"], data["type_line"]))
            self.assertEqual(("G",), tuple(data["colors"]))
            fragments = canonical_ability_fragments(data["ability_fragments"])
            self.assertEqual(["B"], [spec.quality for spec in protection_specs(fragments)])

        self.priority(game, "C")
        action = self.action(game, "C", grasp)
        self.assertIn(unprotected.ref, action["target_schema"]["legal_refs"])
        for token in tokens:
            self.assertNotIn(token.ref, action["target_schema"]["legal_refs"])
        before = authoritative_state_hash(game.state)
        command = {"action_id": action["id"], "targets": [tokens[0].ref], "pay": "auto"}
        self.assertFalse(game.act("pilot:C", command).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.cast_for(game, "C", grasp, [unprotected.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual("graveyard", game.state.cards[unprotected.object_id].zone)
        self.replay(game, load=True)
