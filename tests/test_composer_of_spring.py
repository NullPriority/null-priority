"""Composer chooses the tapped private-entry domain from current enchantments."""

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
from scripts.build_test_database import build_fixture_database


COMPOSER = "Composer of Spring"
COMMANDER = "Isamaru, Hound of Konda"


class ComposerOfSpringTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        support = {
            "bound-effect-program-cards.json": {"Generic Bound Plains", "Grizzly Bears", "Disenchant"},
            "source-attack-alone-cards.json": {COMMANDER},
            "shared-card-records.json": {"Glorious Anthem"},
        }
        files = [ROOT / "tests/fixtures/composer-of-spring-cards.json"]
        for basename, names in support.items():
            data = json.loads((ROOT / "tests/fixtures" / basename).read_bytes())
            values = data["cards"]
            if isinstance(values, dict):
                values = values.values()
            cards = [row for row in values if row.get("name") in names]
            assert names == {row["name"] for row in cards}
            ids = {row["oracle_id"] for row in cards}
            data["cards"] = cards
            data["rulings"] = [row for row in data.get("rulings", ()) if row["oracle_id"] in ids]
            path = folder / basename
            path.write_text(json.dumps(data), encoding="utf-8")
            files.append(path)
        db = folder / "composer-of-spring.sqlite3"
        build_fixture_database(files, db)
        cls.db = CardDatabase(db)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(COMPOSER, [
            DeckEntry(COMMANDER, 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], [COMMANDER])

    def test_composer_uses_current_enchantments_before_an_optional_tapped_private_choice(self):
        for starting, respond in ((4, False), (5, False), (5, True)):
            with self.subTest(starting=starting, respond=respond):
                game = self.session(1383460 + starting + 2 * respond)
                source = self.add(game.engine, COMPOSER, zone="hand", ref="spring-composer")
                land = self.add(game.engine, "Generic Bound Plains", zone="hand", ref="spring-eligible-land")
                creature = self.add(game.engine, "Grizzly Bears", zone="hand", ref="spring-optional-creature")
                enchantments = [self.add(game.engine, "Glorious Anthem", ref=f"spring-enchantment-{index}")
                                for index in range(starting)]
                entrant = self.add(game.engine, "Glorious Anthem", zone="hand", ref="spring-cast-enchantment")
                response = self.add(game.engine, "Disenchant", seat="B", zone="hand", ref="spring-enchantment-response")
                self.assert_closed(game, source)
                self.prepare(game, mana={"C": 4, "G": 1, "W": 2})
                game.state.players["B"].mana_pool.update({"C": 1, "W": 1})
                self.checkpoint(game)
                self.cast_for(game, "A", source, reserve={"W": 2})
                self.resolve_top(game)
                self.assertEqual(0, self.trigger_count(game, source))
                self.cast_for(game, "A", entrant)
                self.resolve_top(game)
                self.assertEqual(1, self.trigger_count(game, source))
                if respond:
                    self.cast_for(game, "B", response, [enchantments[0].ref])
                    self.resolve_top(game)
                    self.assertEqual("graveyard", game.state.cards[enchantments[0].object_id].zone)
                decision = self.resolve(game)
                self.assertEqual(("semantic.choice", ["A"]), (decision.kind, decision.actors))
                choose, = (item for item in decision.payload_by_actor["A"]["legal_actions"] if item["id"] == "choose")
                legal = choose["choice_schema"]["legal_refs"]
                can_choose_creature = starting == 5 and not respond
                self.assertIn(land.ref, legal)
                self.assertEqual(can_choose_creature, creature.ref in legal)
                for seat in "BCD":
                    self.assertIsNone(game.packet("pilot:" + seat, full=True)["decision"])
                game = self.replay(game, load=True)
                selected = creature if can_choose_creature else land
                before = authoritative_state_hash(game.state)
                command = {"action_id": "choose", "card": selected.ref}
                self.assertFalse(game.act("pilot:B", command).ok)
                self.assertEqual(before, authoritative_state_hash(game.state))
                result = game.act("pilot:A", command)
                self.assertTrue(result.ok, result.summary)
                self.assertEqual(("battlefield", True),
                                 (game.state.cards[selected.object_id].zone, game.state.cards[selected.object_id].tapped))
                self.replay(game, load=True)

    def test_composer_requires_exact_tapped_branches_and_six_enchantments(self):
        import _quorune_rules_native as native

        record = self.db.lookup(COMPOSER, fuzzy=False)
        options = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        ir = compile_oracle_card(record, **options)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        trigger, = ir.faces[0].nodes
        effect, = trigger.effects
        self.assertEqual(6, effect["condition"]["amount"])
        self.assertTrue(effect["effects"][0]["tapped"])
        self.assertTrue(effect["otherwise_effects"][0]["tapped"])
        compiler = native.OutcomeTemplates

        class WithdrawEnchantmentChoice:
            def __getattr__(self, name):
                return getattr(compiler, name)

            def enchantment_count_hand_entry_text(self, _):
                return False

        with patch.object(native, "OutcomeTemplates", WithdrawEnchantmentChoice()):
            self.assertNotEqual("exact", compile_oracle_card(record, **options).status)
