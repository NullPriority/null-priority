"""Amphin binds the legal non-Salamander target and its controller."""

import json
import unittest
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.targeted_exile_token_results import NON_SALAMANDER_EXILE_TOKEN_CAPABILITY, targeted_exile_token_node_capabilities
from scripts.build_test_database import build_fixture_database


AMPHIN = "Amphin Mutineer"


class AmphinMutineerTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        support = {
            "bound-effect-program-cards.json": {"Generic Bound Plains"},
            "source-attack-alone-cards.json": {"Isamaru, Hound of Konda"},
        }
        files = [ROOT / "tests" / "fixtures" / "amphin-mutineer-cards.json"]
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
        path = folder / "amphin-mutineer.sqlite3"
        build_fixture_database(files, path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(AMPHIN, [
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], ["Isamaru, Hound of Konda"])

    def test_amphin_mutineer_ignores_salamanders_and_compensates_the_legal_targets_controller(self):
        for leaves in (False, True):
            with self.subTest(leaves=leaves):
                game = self.session(6033150 + int(leaves))
                source = self.add(game.engine, AMPHIN, zone="hand", ref="amphin-source")
                bear = self.add(game.engine, "Grizzly Bears", seat="B", ref="amphin-borrowed-target")
                game.engine.change_control(bear.object_id, "C", reason="fixture target controller")
                response = self.add(game.engine, "Unsummon", seat="C", zone="hand", ref="amphin-response")
                salamander, = game.engine.create_token("B", name="Witness Salamander", characteristics={
                    "type_line": "Token Creature — Salamander", "power": "1", "toughness": "1",
                })
                self.assert_closed(game, source)
                self.prepare(game, mana={"C": 3, "U": 1})
                game.state.players["C"].mana_pool["U"] = 1
                self.checkpoint(game)
                self.cast_for(game, "A", source)
                self.until(game, lambda current: current.state.pending_decision.kind == "semantic.target")
                before = authoritative_state_hash(game.state)
                result = game.act("pilot:A", {"action_id": "choose", "targets": [salamander]})
                self.assertFalse(result.ok)
                self.assertEqual(before, authoritative_state_hash(game.state))
                self.target(game, "A", [bear.ref])
                if leaves:
                    self.cast_for(game, "C", response, [bear.ref])
                    self.resolve_top(game)
                game = self.replay(game, load=True)
                self.resolve_top(game)
                produced = [card for card in game.state.cards.values()
                            if card.is_token and card.zone == "battlefield" and card.ref != salamander]
                self.assertEqual("hand" if leaves else "exile", game.state.cards[bear.object_id].zone)
                if leaves:
                    self.assertFalse(produced)
                else:
                    new, = produced
                    self.assertEqual(("C", "C"), (new.owner, new.controller))
                    data = game.engine._effective_card_data(new)
                    self.assertEqual(("4", "3", ("U",)), (str(data["power"]), str(data["toughness"]), tuple(data["colors"])))
                    self.assertEqual({"salamander", "warrior"}, set(game.engine._effective_type_parts(new)[1]))
                self.replay(game, load=True)

    def test_amphin_mutineer_keeps_exact_optional_filter_controller_and_token(self):
        card = self.db.lookup(AMPHIN, fuzzy=False)
        options = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        ir = compile_oracle_card(card, **options)
        self.assertEqual("exact", ir.status)
        trigger, = (node for node in ir.faces[0].nodes if NON_SALAMANDER_EXILE_TOKEN_CAPABILITY in node.capability_dependencies)
        self.assertEqual(("salamander",), tuple(trigger.target_schema["subtypes_none"]))
        for old, new in (("non-Salamander", "non-Warrior"), ("That creature's controller", "You"),
                         ("4/3 blue", "3/4 green")):
            changed = compile_oracle_card(replace(card, oracle_text=card.oracle_text.replace(old, new)), **options)
            self.assertFalse(any(NON_SALAMANDER_EXILE_TOKEN_CAPABILITY in node.capability_dependencies
                                 for face in changed.faces for node in face.nodes))
        altered = {key: value for key, value in trigger.target_schema.items() if key != "subtypes_none"}
        self.assertEqual((), targeted_exile_token_node_capabilities(trigger.effects[0], altered, trigger.mechanics))
