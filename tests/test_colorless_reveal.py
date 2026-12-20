"""Colorless hand payment and pending full spell regressions."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from common import ROOT
from quorune.rules.reveal_additional_cost import (
    AdditionalCostError, COLORLESS_CREATURE_REVEAL_VERSION, FixedRevealAdditionalCost,
)
from quorune.rules.casting.reveal_costs import reveal_cost_selection
from scripts.build_test_database import build_fixture_database
import test_paid_revealed_creature as paid


class ColorlessRevealTests(paid.InheritedNativeFixture, unittest.TestCase):
    fund = paid.PaidRevealedCreatureTests.fund
    offered = paid.PaidRevealedCreatureTests.offered
    reject = paid.PaidRevealedCreatureTests.reject
    reveal_cast = paid.PaidRevealedCreatureTests.reveal_cast

    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        cls.addClassCleanup(cls.temporary.cleanup)
        path = Path(cls.temporary.name) / "colorless.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/precons-finish-cards.json",
                                ROOT / "tests/fixtures/runtime-owner-alignment-cards.json",
                                ROOT / "tests/fixtures/paid-revealed-creature-cards.json",
                                ROOT / "tests/fixtures/activation-result-views-cards.json"], path)
        paid.PaidRevealedCreatureTests.use_database.__func__(cls, path)

    def test_colorless_price_is_closed(self):
        cost = FixedRevealAdditionalCost(None, COLORLESS_CREATURE_REVEAL_VERSION)
        descriptor = cost.to_descriptor()
        self.assertEqual(cost, FixedRevealAdditionalCost.from_descriptor(descriptor))
        for bad in (False, 1, None):
            with self.assertRaises(AdditionalCostError):
                FixedRevealAdditionalCost.from_descriptor(dict(descriptor, colorless=bad))

    def test_colorless_payment_candidates(self):
        game = self.session(601982)
        spell = self.add(game.engine, "Titan's Presence", zone="hand")
        valid = self.add(game.engine, "Ornithopter", zone="hand")
        colored = self.add(game.engine, "Grizzly Bears", zone="hand")
        land = self.add(game.engine, "Plains", zone="hand")
        schema = {}
        for card in (valid, colored, land):
            ok, _ = reveal_cost_selection(
                game.engine, seat="A", source=spell, cost=FixedRevealAdditionalCost(None, 3),
                response={"reveal_cards": [card.ref]}, hint=False, choice_schema=schema, cost_position=0,
            )
            self.assertEqual(card is valid, ok)

    def _cast(self, name, targeted):
        game = self.session(601983)
        spell = self.add(game.engine, name, zone="hand")
        valid = self.add(game.engine, "Ornithopter", zone="hand")
        wrong = self.add(game.engine, "Grizzly Bears", zone="hand")
        equal = self.add(game.engine, "Ornithopter", seat="B", ref="zero-equal")
        larger = self.add(game.engine, "Grizzly Bears", seat="C", ref="larger")
        valid.revealed_to = []
        self.fund(game, {"C": 8})
        self.reveal_cast(game, spell, valid, target=equal if targeted else None, wrong=wrong)
        self.assertIn(valid.ref, str(game.packet("pilot:B", full=True)))
        self.assertIsNone(self.resolve(game))
        self.assertFalse(game.state.cards[valid.object_id].revealed_to)
        self.replay(game, load=True)
        self.assertEqual("battlefield", game.state.cards[larger.object_id].zone)
        self.assertEqual("exile" if targeted else "battlefield", game.state.cards[equal.object_id].zone)

    def test_paid_exile_rejects_extra_payload(self):
        from quorune.rules.paid_revealed_creature_results import apply_paid_exile
        for payload in ({"paid_power_max": 1, "card": "target"}, {"paid_mana_below": 2}):
            effect = dict(payload, op="exile_all", reason="resolve", _runtime_source={})
            with self.assertRaisesRegex(ValueError, "Invalid paid"):
                apply_paid_exile(None, dict(effect, extra=True), "A", "resolve")
            with self.assertRaisesRegex(ValueError, "Invalid paid"):
                apply_paid_exile(None, dict(effect, **{next(iter(payload)): True}), "A", "resolve")

    def test_titans_presence_equal_power(self):
        self._cast("Titan's Presence", True)

    def test_calamity_excludes_equal_mana_value(self):
        self._cast("Calamity of the Titans", False)

    def test_paid_exile_thresholds(self):
        for name in ("Calamity of the Titans", "Titan's Presence"):
            game = self.session(601987)
            spell = self.add(game.engine, name, zone="hand")
            reveal = self.add(game.engine, "Myr Retriever", zone="hand")
            small = self.add(game.engine, "Ornithopter", seat="B")
            big = self.add(game.engine, "Grizzly Bears", seat="C")
            self.fund(game, {"C": 8})
            targeted = name == "Titan's Presence"
            self.reveal_cast(game, spell, reveal, target=big if targeted else None)
            self.assertIsNone(self.resolve(game))
            self.assertEqual("battlefield", game.state.cards[big.object_id].zone)
            self.assertEqual("battlefield" if targeted else "exile", game.state.cards[small.object_id].zone)
            self.replay(game, load=True)

    def test_paid_exile_lki_and_reentry(self):
        from quorune.rules.casting.reveal_costs import current_paid_reveal, pin_paid_reveals
        game = self.session(601988)
        spell = self.add(game.engine, "Calamity of the Titans", zone="hand")
        reveal = self.add(game.engine, "Myr Retriever", zone="hand")
        self.fund(game, {"C": 8})
        item, snapshot = self.reveal_cast(game, spell, reveal)
        card = game.state.cards[reveal.object_id]
        with paid.patch.object(game.engine, "_effective_card_data", return_value={"power": "4", "mana_value": 6}):
            pin_paid_reveals(game.engine, [card])
        saved = paid.PaidRevealedCreatureSnapshot.from_dict(item.context[paid.PAID_REVEALED_CREATURE_CONTEXT])
        self.assertEqual(6, saved.mana_value)
        card.zone_change_counter += 2
        self.assertEqual(saved, current_paid_reveal(game.engine, saved))

    def test_paid_exile_withdrawal_and_mutation(self):
        from quorune.rules.capabilities import read_capability_registry_document
        from quorune.rules.paid_revealed_creature_results import COLORLESS_EXILE
        raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        row = next(row for row in raw["capabilities"] if row["id"] == COLORLESS_EXILE)
        row.update(status="blocked", blockers=["Comparison withdrawn"])
        registry = paid.CapabilityRegistry(raw)
        declarations = paid.read_evidence_document(ROOT / "platform/capability-evidence-declarations.json")
        index = paid.build_index(registry_value=raw, declaration_source=declarations,
                                 discovered_test_ids=set(paid.discover_tests(ROOT).values()))
        registry.mark_evidence_verified(paid.validate_capability_evidence_index(index, registry=registry))
        for name in ("Calamity of the Titans", "Titan's Presence"):
            card = self.db.lookup(name)
            self.assertNotEqual("exact", paid.compile_oracle_card(card, capability_registry=registry).status)
            altered = paid.replace(card, oracle_text=card.oracle_text.replace("colorless ", ""))
            self.assertNotEqual("exact", paid.compile_oracle_card(altered, capability_registry=self.registry).status)
            with paid.patch("quorune.compiler.spell_additional_cost_nodes.paid_revealed_creature_template",
                            return_value=None):
                self.assertNotEqual("exact", paid.compile_oracle_card(card, capability_registry=self.registry).status)
