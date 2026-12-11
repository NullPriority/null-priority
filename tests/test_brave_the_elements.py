"""Brave the Elements freezes its actual controlled white creature recipients."""

import json
import unittest
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.ability_fragments import ProtectionSpec, canonical_ability_fragments
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.source_protection_choice_shapes import (
    WHITE_CREATURE_PROTECTION_CAPABILITY, WHITE_CREATURE_PROTECTION_FIELD, source_protection_choice_capabilities,
)
from scripts.build_test_database import build_fixture_database


BRAVE = "Brave the Elements"


class BraveTheElementsTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        support = {
            "bound-effect-program-cards.json": {"Generic Bound Plains"},
            "source-attack-alone-cards.json": {"Isamaru, Hound of Konda"},
        }
        files = [ROOT / "tests" / "fixtures" / "brave-the-elements-cards.json"]
        for filename, names in support.items():
            document = json.loads((ROOT / "tests" / "fixtures" / filename).read_bytes())
            cards = [card for card in document["cards"] if card["name"] in names]
            assert names == {card["name"] for card in cards}
            ids = {card["oracle_id"] for card in cards}
            document["cards"] = cards
            document["rulings"] = [row for row in document.get("rulings", ()) if row["oracle_id"] in ids]
            file = folder / filename
            file.write_text(json.dumps(document), encoding="utf-8")
            files.append(file)
        path = folder / "brave-the-elements.sqlite3"
        build_fixture_database(files, path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(BRAVE, [
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], ["Isamaru, Hound of Konda"])

    def _protection_colors(self, game, original):
        current = game.state.cards[original.object_id]
        data = game.engine._effective_card_data(current)
        return {fragment.quality for fragment in canonical_ability_fragments(data.get("ability_fragments", ()))
                if isinstance(fragment, ProtectionSpec)}

    def test_brave_the_elements_uses_resolution_color_and_only_original_white_recipients(self):
        game = self.session(702160)
        source = self.add(game.engine, BRAVE, zone="hand", ref="brave-source")
        receiver = self.add(game.engine, "Savannah Lions", ref="brave-recipient")
        later = self.add(game.engine, "Savannah Lions", zone="hand", ref="brave-later")
        opposing = self.add(game.engine, "Savannah Lions", seat="B", ref="brave-opposing-white")
        nonwhite = self.add(game.engine, "Grizzly Bears", ref="brave-nonwhite")
        response = self.add(game.engine, "Shock", seat="B", zone="hand", ref="brave-red-targeter")
        self.assert_closed(game, source)
        self.prepare(game, mana={"W": 2})
        game.state.players["B"].mana_pool["R"] = 1
        self.checkpoint(game)
        self.cast_for(game, "A", source, reserve={"W": 1})
        decision = self.resolve(game)
        self.assertEqual(("semantic.choice", ["A"]), (decision.kind, decision.actors))
        self.assertFalse(self._protection_colors(game, receiver))
        before = authoritative_state_hash(game.state)
        result = game.act("pilot:B", {"action_id": "choose", "choice": "R"})
        self.assertFalse(result.ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        game = self.replay(game, load=True)
        result = game.act("pilot:A", {"action_id": "choose", "choice": "R"})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual({"R"}, self._protection_colors(game, receiver))
        self.assertFalse(self._protection_colors(game, opposing))
        self.assertFalse(self._protection_colors(game, nonwhite))

        self.cast_for(game, "A", later)
        self.priority(game, "B")
        before = authoritative_state_hash(game.state)
        offer = self.action(game, "B", game.state.cards[response.object_id])
        result = game.act("pilot:B", {"action_id": offer["id"], "targets": [receiver.ref], "pay": "auto"})
        self.assertFalse(result.ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.resolve_top(game)
        self.assertEqual("battlefield", game.state.cards[later.object_id].zone)
        self.assertFalse(self._protection_colors(game, later))
        self.assertEqual({"R"}, self._protection_colors(game, receiver))
        game = self.replay(game, load=True)
        turn = game.state.turn_sequence
        self.until(game, lambda current: current.state.turn_sequence > turn)
        self.assertFalse(self._protection_colors(game, receiver))
        self.replay(game, load=True)

    def test_brave_the_elements_rejects_color_and_recipient_mutations(self):
        card = self.db.lookup(BRAVE, fuzzy=False)
        options = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        ir = compile_oracle_card(card, **options)
        self.assertEqual("exact", ir.status)
        spell, = ir.faces[0].nodes
        self.assertIn(WHITE_CREATURE_PROTECTION_CAPABILITY, spell.capability_dependencies)
        for old, new in (("White creatures", "All creatures"), ("you control", "an opponent controls"),
                         ("the chosen color", "all colors")):
            changed = compile_oracle_card(replace(card, oracle_text=card.oracle_text.replace(old, new)), **options)
            self.assertFalse(any(WHITE_CREATURE_PROTECTION_CAPABILITY in node.capability_dependencies
                                 for face in changed.faces for node in face.nodes))
        effect, = spell.effects
        branches = dict(effect["then_by_choice"])
        branches["R"] = [{**branches["R"][0], WHITE_CREATURE_PROTECTION_FIELD: "G"}]
        self.assertEqual((), source_protection_choice_capabilities(
            effects=({**effect, "then_by_choice": branches},), target_schema=None, mechanic_ids=spell.mechanics,
        ))
