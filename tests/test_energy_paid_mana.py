"""Explicit resource costs and fixed mana outputs under CR 605.1a and 605.3b."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.abilities import parse_activated_abilities
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.fixed_mana_abilities import (
    FixedActivatedManaAbilitySpec, FixedManaAbilityError, compile_fixed_activated_mana_ability,
)
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database


class EnergyPaidManaTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        database = Path(cls.temporary.name) / "energy-mana.sqlite3"
        fixtures = ROOT / "tests/fixtures"
        build_fixture_database([fixtures / "bound-effect-program-cards.json",
                                fixtures / "selected-discard-mana.json",
                                fixtures / "energy-paid-mana-cards.json"], database)
        cls.db = CardDatabase(database)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Energy mana", [
            DeckEntry("Generic Bound Commander", 1, "commander"),
            DeckEntry("Generic Bound Plains", 30),
        ], ["Generic Bound Commander"])

    def test_one_energy_only_and_canonical_codec(self):
        def lower(line):
            ability, = parse_activated_abilities(card_name="Mana Fixture", oracle_text=line)
            return compile_fixed_activated_mana_ability(ability)

        text = "{T}, Pay {E}: Add one mana of any color."
        spec = lower(text)
        self.assertEqual(1, spec.energy_payment)
        self.assertEqual(spec, FixedActivatedManaAbilitySpec.from_dict(spec.to_dict()))
        self.assertEqual(1, spec.to_activated_ability().energy_payment)
        self.assertNotIn("energy_payment", lower("{T}: Add {G}.").to_dict())
        for patch in ({"energy_payment": True}, {"energy_payment": 0}, {"energy_payment": 2},
                      {"tap_source": False}, {"life_payment": 1}, {"modes": spec.to_dict()["modes"][:1]}):
            with self.assertRaises(FixedManaAbilityError):
                FixedActivatedManaAbilitySpec.from_dict({**spec.to_dict(), **patch})
        for other in (text.replace("{E}", "{E}{E}"), text.replace("color", "type"),
                      text.replace("{T}, ", ""), text + " Draw a card."):
            self.assertIsNone(lower(other), other)

    def reject(self, game, actor, command):
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:" + actor, command).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))

    def test_selected_discard_requires_own_card_and_the_full_price_before_mana(self):
        # CR 602.2b, 605.3b. No automatic payment may spend a hidden hand card.
        for seed, (name, initial, produced, tapped, zone) in enumerate((
            ("Skirge Familiar", 0, 1, False, "battlefield"),
            ("Bog Witch", 1, 3, True, "battlefield"),
            ("Overeager Apprentice", 0, 3, False, "graveyard"),
        ), 894140):
            with self.subTest(name=name):
                game = self.session(seed)
                source = self.add(game.engine, name)
                source.acquired_control_turn_count = -1
                own = self.add(game.engine, "Grizzly Bears", zone="hand")
                foreign = self.add(game.engine, "Frost Lynx", zone="hand", seat="B")
                self.assert_closed(game, source)
                self.prepare(game, mana={"B": initial})
                self.checkpoint(game)
                self.assertFalse(any(row.ref == source.ref for row in game.engine.available_mana_sources("A")))
                offers = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
                offer, = [row for row in offers if row["id"].startswith("activate:" + source.ref + ":")]
                command = {"action_id": offer["id"], "pay": "auto", "cost_cards": [own.ref]}
                self.reject(game, "B", command)
                for invalid in ([], [foreign.ref], [source.ref], [own.ref, own.ref]):
                    self.reject(game, "A", {**command, "cost_cards": invalid})
                result = game.act("pilot:A", command)
                self.assertTrue(result.ok, result.summary)
                self.assertEqual([], game.state.stack)
                self.assertEqual(produced, game.state.players["A"].mana_pool["B"])
                self.assertEqual("graveyard", game.state.cards[own.object_id].zone)
                self.assertEqual("hand", game.state.cards[foreign.object_id].zone)
                current = game.state.cards[source.object_id]
                self.assertEqual((zone, tapped), (current.zone, current.tapped))
                self.replay(game, load=True)

    def test_three_energy_produces_exactly_three_mana_in_any_color_combination(self):
        game = self.session(894130)
        source = self.add(game.engine, "Conversion Apparatus")
        game.state.players["A"].energy = 3
        self.assert_closed(game, source)
        self.prepare(game)
        self.checkpoint(game)
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        offer, = (row for row in actions if row.get("source") == source.ref
                  and "mana_output" in row.get("choice_schema", {}))
        options = offer["choice_schema"]["mana_output"]["options"]
        self.assertEqual(35, len(options))
        self.assertTrue(all(set(row["value"]) <= set("WUBRG") and sum(row["value"].values()) == 3
                            for row in options))
        command = {"action_id": offer["id"], "mana_output": {"R": 2, "U": 1}}
        self.reject(game, "B", command)
        self.reject(game, "A", {**command, "mana_output": {"G": 1}})
        self.reject(game, "A", {**command, "mana_output": {"C": 3}})
        result = game.act("pilot:A", command)
        self.assertTrue(result.ok, result.summary)
        self.assertEqual(0, game.state.players["A"].energy)
        self.assertEqual(command["mana_output"], {k: v for k, v in game.state.players["A"].mana_pool.items() if v})
        self.assertTrue(game.state.cards[source.object_id].tapped)
        self.assertEqual([], game.state.stack)
        self.replay(game, load=True)

    def test_pinned_energy_sources_require_explicit_payment_and_resolve_immediately(self):
        for i, name in enumerate(("Solar Transformer", "Servant of the Conduit", "Aether Hub")):
            with self.subTest(name=name):
                game = self.session(894115 + i)
                source = self.add(game.engine, name)
                source.acquired_control_turn_count = -1
                sibling = self.add(game.engine, "Servant of the Conduit", ref="energy-sibling")
                sibling.acquired_control_turn_count = -1
                game.state.players["A"].energy = 1
                game.state.players["B"].energy = 2
                self.prepare(game)
                self.assert_closed(game, source)
                self.checkpoint(game)
                modes = [mode for item in game.engine.available_mana_sources("A") if item.ref == source.ref
                         for mode in item.modes]
                self.assertEqual([] if i == 1 else [{"C": 1}],
                                 [{k: v for k, v in mode.bundle.items() if v} for mode in modes])
                actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
                offer, = (row for row in actions if row.get("source") == source.ref
                          and "mana_output" in row.get("choice_schema", {}))
                second, = (row for row in actions if row.get("source") == sibling.ref
                           and "mana_output" in row.get("choice_schema", {}))
                self.assertEqual({frozenset({(color, 1)}) for color in "WUBRG"},
                                 {frozenset(option["value"].items())
                                  for option in offer["choice_schema"]["mana_output"]["options"]})
                output = {"WUB"[i]: 1}
                command = {"action_id": offer["id"], "mana_output": output}
                self.reject(game, "B", command)
                self.reject(game, "A", {**command, "mana_output": {"C": 1}})
                self.reject(game, "A", {**command, "mana_output": {"G": 2}})
                result = game.act("pilot:A", command)
                self.assertTrue(result.ok, result.summary)
                self.assertFalse(game.state.stack)
                self.assertTrue(game.state.cards[source.object_id].tapped)
                self.assertEqual(0, game.state.players["A"].energy)
                self.assertEqual(2, game.state.players["B"].energy)
                self.assertEqual(output, {k: v for k, v in game.state.players["A"].mana_pool.items() if v})
                self.reject(game, "A", {**command, "action_id": second["id"]})
                self.assertFalse(game.state.cards[sibling.object_id].tapped)
                self.replay(game, load=True)
