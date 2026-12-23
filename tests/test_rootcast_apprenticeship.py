"""Rootcast retains independent scopes for three selections from four printed modes."""

import scenario_protocol_fixture as scenario
import json
import unittest
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.pawprint_modes import FixedRepeatableModeChoices, REPEATABLE_MODE_FIELD
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database


ROOTCAST = "Rootcast Apprenticeship"
COMMANDER = "Isamaru, Hound of Konda"


class RootcastApprenticeshipTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        support = {
            "bound-effect-program-cards.json": {"Generic Bound Plains", "Grizzly Bears"},
            "source-attack-alone-cards.json": {COMMANDER},
            "activation-result-views-cards.json": {"Sol Ring"},
        }
        files = [ROOT / "tests/fixtures/rootcast-apprenticeship-cards.json"]
        for basename, names in support.items():
            data = json.loads((ROOT / "tests/fixtures" / basename).read_bytes())
            cards = [row for row in data["cards"] if row["name"] in names]
            assert names == {row["name"] for row in cards}
            ids = {row["oracle_id"] for row in cards}
            data["cards"] = cards
            data["rulings"] = [row for row in data.get("rulings", ()) if row["oracle_id"] in ids]
            path = folder / basename
            path.write_text(json.dumps(data), encoding="utf-8")
            files.append(path)
        db = folder / "rootcast-apprenticeship.sqlite3"
        build_fixture_database(files, db)
        cls.db = CardDatabase(db)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(ROOTCAST, [
            DeckEntry(COMMANDER, 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], [COMMANDER])

    def _cast_occurrences(self, game, source, modes, targets, *, reserve=None):
        self.priority(game, "A")
        offer = self.action(game, "A", game.state.cards[source.object_id])
        option_id = "normal+repeatable_modes:" + ",".join(modes)
        option = next(row for row in offer["cost_options"] if row["id"] == option_id)
        groups = [group for mode in modes for group in option["target_schema"]["mode_schemas"][mode]["groups"]]
        self.assertEqual(3, len({group["id"] for group in groups}))
        picks = [{"group": group["id"], "ref": ref} for group, ref in zip(groups, targets, strict=True)]
        command = {"action_id": offer["id"], "cost_option": option_id, "modes": modes,
                   "targets": picks, "pay": "auto", "reserve": reserve or {}}
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:D", command).ok)
        self.assertFalse(game.act("pilot:A", {**command, "modes": modes[:2]}).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        result = game.act("pilot:A", command)
        self.assertTrue(result.ok, result.summary)
        self.assertEqual(modes, game.state.stack[-1].modes)
        self.assertEqual(targets, game.state.stack[-1].targets)

    @staticmethod
    def _squirrels(game, seat):
        return [card for card in game.state.cards.values()
                if card.zone == "battlefield" and card.is_token and card.controller == seat]

    def test_rootcast_repeats_one_mode_then_applies_other_modes_to_independent_targets(self):
        game = self.session(722041)
        repeated = self.add(game.engine, ROOTCAST, zone="hand", ref="rootcast-repeated")
        mixed = self.add(game.engine, ROOTCAST, zone="hand", ref="rootcast-mixed")
        other = self.add(game.engine, "Grizzly Bears", ref="rootcast-other-counter-target")
        artifact = self.add(game.engine, "Sol Ring", seat="B", ref="rootcast-artifact-sacrifice")
        spared = self.add(game.engine, "Sol Ring", seat="B", ref="rootcast-artifact-spared")
        scenario.prepare_checkpoint(self, game, repeated, mana={"C": 6, "G": 2})
        self._cast_occurrences(game, repeated, ["mode_3", "mode_3_repeat_2", "mode_3_repeat_3"],
                               ["A", "B", "C"], reserve={"C": 3, "G": 1})
        self.settle(game)
        self.assertEqual([1, 1, 1, 0], [len(self._squirrels(game, seat)) for seat in "ABCD"])
        own, = self._squirrels(game, "A")
        self._cast_occurrences(game, mixed, ["mode_1", "mode_2", "mode_4"], [other.ref, own.ref, "B"])
        pending = self.resolve(game)
        self.assertEqual(["B"], pending.actors)
        self.assertEqual(2, game.state.cards[other.object_id].counters.get("+1/+1"))
        self.assertEqual(0, game.state.cards[own.object_id].counters.get("+1/+1", 0))
        self.assertEqual(2, len(self._squirrels(game, "A")))
        copy, = (card for card in self._squirrels(game, "A") if card.object_id != own.object_id)
        self.assertEqual(own.printed_name, copy.printed_name)
        self.assertEqual(0, copy.counters.get("+1/+1", 0))
        game = self.replay(game, load=True)
        command = {"action_id": "choose", "cards": [artifact.ref]}
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:C", command).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        result = game.act("pilot:B", command)
        self.assertTrue(result.ok, result.summary)
        self.assertEqual("graveyard", game.state.cards[artifact.object_id].zone)
        self.assertEqual("battlefield", game.state.cards[spared.object_id].zone)
        self.replay(game, load=True)

    def test_rootcast_requires_four_printed_modes_and_keeps_the_three_mode_wire(self):
        card = self.db.lookup(ROOTCAST, fuzzy=False)
        options = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        ir = compile_oracle_card(card, **options)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        spell, = ir.faces[0].nodes
        model = FixedRepeatableModeChoices.from_dict(spell.cost[REPEATABLE_MODE_FIELD])
        self.assertEqual(2, model.schema_version)
        self.assertEqual(20, len(model.available_choices()))
        with self.assertRaises(ValueError):
            FixedRepeatableModeChoices.from_dict({**model.to_dict(), "schema_version": 1})
        legacy = FixedRepeatableModeChoices()
        self.assertEqual(10, len(legacy.available_choices()))
        changed = replace(card, oracle_text=card.oracle_text.replace("Choose three.", "Choose two."))
        self.assertNotEqual("exact", compile_oracle_card(changed, **options).status)
        with patch("quorune.compiler.pawprint_mode_templates.fixed_repeatable_mode_template", return_value=None):
            self.assertNotEqual("exact", compile_oracle_card(card, **options).status)
