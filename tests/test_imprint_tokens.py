import unittest
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
import test_isochron_scepter as linked
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.rules import imprint_tokens, artifact_model_activation
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database


class ImprintTests(InheritedNativeFixture, unittest.TestCase):
    accept = linked.IsochronScepterTests.accept
    reject = linked.IsochronScepterTests.reject
    enter = linked.IsochronScepterTests.enter
    activate = linked.IsochronScepterTests.activate
    replay_scepter = linked.IsochronScepterTests.replay_scepter

    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "tokens.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/linked-instant-copy-cards.json",
                                ROOT / "tests/fixtures/precons-finish-cards.json"], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("Copy", [DeckEntry(commander, 1, "commander"), DeckEntry("Plains", 30)], [commander])

    def closed(self, name, cap, old, new):
        record = self.db.lookup(name, fuzzy=False)
        self.assert_requires_capability(record.oracle_id, cap)
        altered = replace(record, oracle_text=record.oracle_text.replace(old, new))
        self.assertNotEqual(record.oracle_text, altered.oracle_text)
        ir = compile_oracle_card(altered, capability_registry=self.registry, capability_profile="commander_review")
        self.assertNotEqual("exact", ir.status)

    def pair(self, name, model, wrong, price):
        self.closed(name, imprint_tokens.CAP, "mana value", "power")
        game = self.session(6077070 + price)
        source = self.add(game.engine, name, zone="hand", ref="maker")
        card = self.add(game.engine, model, zone="hand", ref="private-model")
        other = self.add(game.engine, wrong, zone="hand", ref="wrong-type")
        self.prepare(game, mana={"C": 4 + price})
        self.assert_closed(game, source)
        game.state.config.semantic_policy = "trusted_only"
        self.checkpoint(game)
        self.enter(game, source)
        self.assertEqual(self.resolve(game).kind, "semantic.choice")
        self.assertIsNone(game.packet("pilot:B", full=True)["decision"])
        self.reject(game, {"action_id": "choose", "cards": [other.ref]})
        self.accept(game, {"action_id": "choose", "cards": [card.ref]})
        self.priority(game, "A")
        ability, = game.engine._activated_abilities(game.state.cards[source.object_id])
        self.assertTrue(ability.linked_exile_mana_value)
        self.assertFalse(ability.chooses_activation_x)
        from quorune.abilities import ActivatedAbility
        self.assertEqual(ability, ActivatedAbility.from_dict(ability.to_dict()))
        with self.assertRaises(ValueError):
            replace(ability, linked_exile_mana_value=False)
        with self.assertRaises(ValueError):
            replace(ability, announced_x_symbols=1)
        self.reject(game, {"action_id": f"activate:{source.ref}:{ability.ability_id}", "pay": "auto", "x": 0})
        self.activate(game, source)
        self.resolve_top(game)
        self.assertEqual(game.state.cards[card.object_id].zone, "exile")
        copies = [c for c in game.state.cards.values() if c.is_token and c.zone == "battlefield"]
        self.assertEqual([game.engine._effective_card_data(c)["name"] for c in copies], [model])
        self.replay_scepter(game, f"copy-{price}")

    def test_foundry(self):
        self.pair("Soul Foundry", "Grizzly Bears", "Panharmonicon", 2)

    def test_imprint_binding_order_and_duplicates(self):
        from quorune.card_programs.adapters import compile_best_available_card_program
        game = self.session(6077083)
        for name in ("Soul Foundry", "Prototype Portal"):
            program = compile_best_available_card_program(
                self.db, self.db.lookup(name), semantic_registry=game.engine.semantics,
                capability_registry=self.registry, capability_profile="commander_review")
            first, second = program.abilities
            imprint_tokens.validate_group((first, second))
            imprint_tokens.validate_group((second, first))
            for member in (first, second):
                with self.assertRaisesRegex(ValueError, "Missing paired imprint"):
                    imprint_tokens.validate_group((member, member))

    def test_portal(self):
        self.pair("Prototype Portal", "Panharmonicon", "Grizzly Bears", 4)

    def test_survivor(self):
        name = "Tawnos, Solemn Survivor"
        self.closed(name, artifact_model_activation.CAP, "two artifact tokens", "three artifact tokens")
        game = self.session(6077078)
        source = self.add(game.engine, name)
        card = self.add(game.engine, "Grizzly Bears", zone="graveyard")
        wrong = self.add(game.engine, "Panharmonicon")
        instant = self.add(game.engine, "Lightning Bolt", zone="graveyard")
        game.engine.create_token("A", name="Treasure", quantity=2, characteristics={"type_line": "Artifact — Treasure"})
        refs = [c.ref for c in game.state.cards.values() if c.is_token and c.zone == "battlefield"]
        self.prepare(game, mana={"C": 1, "W": 1, "U": 1, "B": 1})
        self.assert_closed(game, source)
        game.state.config.semantic_policy = "trusted_only"
        self.checkpoint(game)
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        action, = [a["id"] for a in actions if a["id"].startswith(f"activate:{source.ref}:") and "ab2" in a["id"]]
        command = {"action_id": action, "pay": "auto"}
        self.reject(game, {**command, "cost_objects": [refs[0], refs[0], card.ref]})
        self.reject(game, {**command, "cost_objects": [refs[0], wrong.ref, card.ref]})
        self.reject(game, {**command, "cost_objects": [*refs, instant.ref]})
        self.accept(game, {**command, "cost_objects": [*refs, card.ref]})
        self.resolve_top(game)
        self.assertEqual(game.state.cards[card.object_id].zone, "exile")
        copy, = [c for c in game.state.cards.values() if c.zone == "battlefield" and c.is_token]
        data = game.engine._effective_card_data(copy)
        self.assertEqual(data["name"], "Grizzly Bears")
        self.assertIn("Artifact", data["type_line"])
        self.replay_scepter(game, "survivor-paid")

    def test_survivor_no_target(self):
        game = self.session(6077079)
        source = self.add(game.engine, "Tawnos, Solemn Survivor")
        self.prepare(game, mana={"C": 2})
        self.assert_closed(game, source)
        game.state.config.semantic_policy = "trusted_only"
        self.checkpoint(game)
        grave = game.state.players["A"].zones["graveyard"]
        before = len(grave)
        self.activate(game, source)
        self.resolve_top(game)
        self.assertEqual(len(game.state.players["A"].zones["graveyard"]), before + 2)
        self.replay_scepter(game, "survivor-mill")

    def test_survivor_optional_target(self):
        game = self.session(6077081)
        source = self.add(game.engine, "Tawnos, Solemn Survivor")
        wrong = self.add(game.engine, "Panharmonicon")
        game.engine.create_token("A", name="Treasure", quantity=1, characteristics={"type_line": "Artifact — Treasure"})
        token, = [c for c in game.state.cards.values() if c.is_token and c.zone == "battlefield"]
        self.prepare(game, mana={"C": 2})
        self.assert_closed(game, source)
        game.state.config.semantic_policy = "trusted_only"
        self.checkpoint(game)
        self.priority(game, "A")
        cmd = {"action_id": f"activate:{source.ref}:ab1", "pay": "auto"}
        self.reject(game, {**cmd, "targets": [wrong.ref]})
        self.accept(game, {**cmd, "targets": [token.ref]})
        self.resolve_top(game)
        self.assertEqual(len(game.state.players["A"].zones["graveyard"]), 2)
        self.assertEqual(len([c for c in game.state.cards.values() if c.is_token and c.zone == "battlefield"]), 2)
        self.replay_scepter(game, "survivor-target")

    def test_declined_imprint_is_not_zero(self):
        game = self.session(6077082)
        source = self.add(game.engine, "Prototype Portal", zone="hand")
        self.add(game.engine, "Panharmonicon", zone="hand")
        self.prepare(game, mana={"C": 8})
        self.assert_closed(game, source)
        game.state.config.semantic_policy = "trusted_only"
        self.checkpoint(game)
        self.enter(game, source)
        self.assertEqual(self.resolve(game).kind, "semantic.choice")
        self.accept(game, {"action_id": "choose", "cards": []})
        self.priority(game, "A")
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        self.assertFalse(any(row["id"].startswith(f"activate:{source.ref}:") for row in actions))
        self.reject(game, {"action_id": f"activate:{source.ref}:ab2", "pay": "auto"})
        self.replay_scepter(game, "declined-portal")

    def test_stale_exile(self):
        game = self.session(6077080)
        source = self.add(game.engine, "Soul Foundry", zone="hand")
        model = self.add(game.engine, "Grizzly Bears", zone="hand")
        removal = self.add(game.engine, "Pull from Eternity", seat="B", zone="hand")
        self.prepare(game, mana={"C": 6})
        game.state.players["B"].mana_pool.update({"W": 1})
        self.assert_closed(game, source)
        game.state.config.semantic_policy = "trusted_only"
        self.checkpoint(game)
        self.enter(game, source)
        self.assertEqual(self.resolve(game).kind, "semantic.choice")
        self.accept(game, {"action_id": "choose", "cards": [model.ref]})
        self.activate(game, source)
        self.cast(game, "B", removal, [model.ref])
        self.resolve_top(game)
        self.resolve_top(game)
        self.assertEqual(game.state.cards[model.object_id].zone, "graveyard")
        self.assertFalse(any(c.is_token for c in game.state.cards.values()))
        self.replay_scepter(game, "removed-model")
