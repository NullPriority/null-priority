"""Committed opponent deaths exile the victim without conditioning subtype counters."""
from quorune.rules.capabilities import read_capability_registry_document

from copy import deepcopy
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.event_card_return import OPPONENT_DEATH_EXILE_COUNTER_CAPABILITY
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.evidence import validate_capability_evidence_index
from quorune.rules.evidence_storage import read_evidence_document
from scripts.build_test_database import build_fixture_database
from scripts.update_capability_evidence import build_index, discover_tests


class OpponentDeathExileCountersTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / "opponent-death-exile-counters.sqlite3"
        fixtures = ROOT / "tests/fixtures"
        build_fixture_database([
            fixtures / "bound-effect-program-cards.json",
            fixtures / "opponent-death-exile-counter-cards.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Opposing death and counters", [
            DeckEntry("Generic Bound Commander", 1, "commander"),
            DeckEntry("Generic Bound Plains", 30),
        ], ["Generic Bound Commander"])

    def test_patron_exiles_the_original_death_and_still_counters_after_a_token_dies(self):
        game = self.session(60368060)
        source = self.add(game.engine, "Patron of the Vein", zone="hand")
        vampire = self.add(game.engine, "Vampire Nighthawk")
        other = self.add(game.engine, "Grizzly Bears", ref="nonvampire")
        victim = self.add(game.engine, "Grizzly Bears", seat="B", ref="original-victim")
        create = self.add(game.engine, "Raise the Alarm", seat="B", zone="hand")
        destroy = self.add(game.engine, "Murder", zone="hand")
        self.assert_closed(game, source)
        self.prepare(game, mana={"C": 5, "B": 4})
        game.state.players["B"].mana_pool.update({"C": 1, "W": 1})
        self.checkpoint(game)
        self.cast_for(game, "A", source)
        self.target(game, "A", [victim.ref])
        self.resolve_top(game)
        self.assertEqual("graveyard", game.state.cards[victim.object_id].zone)
        self.assertEqual(1, self.trigger_count(game, source))
        game = self.replay(game, load=True)
        self.resolve_top(game)
        self.assertEqual("exile", game.state.cards[victim.object_id].zone)
        self.assertEqual([1, 1, 0], [
            game.state.cards[card.object_id].counters.get("+1/+1", 0) for card in (source, vampire, other)
        ])

        self.cast_for(game, "B", create)
        self.resolve_top(game)
        token = next(card for card in game.state.cards.values() if card.is_token and card.controller == "B")
        self.cast_for(game, "A", destroy, [token.ref])
        self.resolve_top(game)
        self.assertEqual(1, self.trigger_count(game, source))
        game = self.replay(game, load=True)
        self.resolve_top(game)
        self.assertEqual([2, 2, 0], [
            game.state.cards[card.object_id].counters.get("+1/+1", 0) for card in (source, vampire, other)
        ])
        self.assertFalse(any(card.is_token and card.zone == "exile" for card in game.state.cards.values()))
        self.replay(game, load=True)

    def test_patron_death_exile_dependencies_fail_closed(self):
        raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        owner = next(row for row in raw["capabilities"] if row["id"] == OPPONENT_DEATH_EXILE_COUNTER_CAPABILITY)
        for capability in (owner["id"], *owner["dependencies"]):
            with self.subTest(capability=capability):
                changed = deepcopy(raw)
                next(row for row in changed["capabilities"] if row["id"] == capability).update(
                    status="blocked", blockers=["withheld death-exile capability"],
                )
                registry = CapabilityRegistry(changed)
                index = build_index(
                    registry_value=changed,
                    declaration_source=read_evidence_document(ROOT / "platform/capability-evidence-declarations.json"),
                    discovered_test_ids=set(discover_tests(ROOT).values()),
                )
                registry.mark_evidence_verified(validate_capability_evidence_index(index, registry=registry))
                ir = compile_oracle_card(self.db.lookup("Patron of the Vein"), capability_registry=registry,
                                         capability_profile="commander_review")
                blockers = [item for residual in ir.material_residuals for item in residual.blockers]
                self.assertTrue(any("status:" + capability + ":blocked" in item for item in blockers), blockers)

    def test_patron_skipped_death_exile_mutant_is_killed(self):
        witness = type(self)("test_patron_exiles_the_original_death_and_still_counters_after_a_token_dies")
        result = unittest.TestResult()
        with patch("quorune.effect_runtime.linked_zone_movement.apply_death_source_exile", return_value=()):
            witness.run(result)
        self.assertEqual([], result.errors)
        self.assertEqual(1, len(result.failures))
