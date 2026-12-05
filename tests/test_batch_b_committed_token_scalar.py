"""Original compiler witnesses for the native scalar-owner handoff."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune import scalar_effect_amount_model as amount_model
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.public_history_query_model import TOKEN_CREATION_FACT
from quorune.query_effect_amount_model import PublicQueryAmountError
from quorune.rules.capabilities import load_default_capability_registry
from quorune.scalar_effect_amounts import resolve_scalar_effect_amount
from quorune.turn_history import committed_token_count
from scripts.build_test_database import build_fixture_database
from test_bound_effect_programs import record


class NativeScalarCompilerPortWitnesses(unittest.TestCase):
    def compile(self, text, type_line):
        return compile_oracle_card(
            record(text, type_line), capability_registry=load_default_capability_registry(),
            capability_profile="commander_review",
        )

    def test_explicit_counted_life_keeps_its_source_span_and_history_role(self):
        text = "You gain X life, where X is the number of spells you cast this turn."
        ir = self.compile(text, "Sorcery")
        self.assertEqual("exact", ir.status, ir.material_residuals)
        node, = ir.faces[0].nodes
        self.assertEqual((0, len(text)), (node.span.start, node.span.end))
        effect, = node.effects
        self.assertEqual("life", effect["op"])
        amount = amount_model.ScalarEffectAmountSpec.from_dict(effect["delta"])
        self.assertIs(amount_model.ScalarAmountOrigin.HISTORY, amount.origin)
        self.assertEqual("spells_cast", amount.history_fact)
        self.assertEqual(1, amount.coefficient)
        self.assertIsNotNone(amount.binding_id)

        adjacent = text.replace("this turn", "during your next turn")
        self.assertTrue(self.compile(adjacent, "Sorcery").material_residuals)

    def test_token_count_declines_cleanly_without_its_scalar_history_authority(self):
        text = ("At the beginning of your end step, create X 1/1 blue Bird creature tokens with flying, "
                "where X is the number of tokens you created this turn.")
        without_token_history = amount_model.HISTORY_FACTS - {TOKEN_CREATION_FACT}
        with patch.object(amount_model, "HISTORY_FACTS", without_token_history):
            ir = self.compile(text, "Creature — Artificer")
        self.assertTrue(ir.material_residuals)
        self.assertFalse(any(node.exact and node.effects for face in ir.faces for node in face.nodes))


class CommittedTokenScalarWitnesses(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        fixture = folder / "committed-token-results.json"
        cards = [
            {
                "oracle_id": "00000000-0000-4000-8000-000000901101",
                "name": "Clocktower Foreman",
                "type_line": "Creature — Artificer",
                "power": "1", "toughness": "3",
                "oracle_text": ("At the beginning of each end step, create X 1/1 blue Bird creature tokens with flying, "
                                "where X is the number of tokens you created this turn."),
            },
            {
                "oracle_id": "00000000-0000-4000-8000-000000901102",
                "name": "Rooftop Muster",
                "type_line": "Instant",
                "oracle_text": "Create two 1/1 green Scout creature tokens.",
            },
            {
                "oracle_id": "00000000-0000-4000-8000-000000901103",
                "name": "Watch Bell Dispersal",
                "type_line": "Instant",
                "oracle_text": "Exile target creature.",
            },
        ]
        defaults = {"mana_cost": "{W}", "cmc": 1, "colors": ["W"], "color_identity": ["W"],
                    "released_at": "2026-01-01", "layout": "normal", "legalities": {"commander": "legal"}}
        fixture.write_text(json.dumps({"schema_version": 1, "cards": [{**defaults, **row} for row in cards],
                                       "rulings": []}), encoding="utf-8")
        database = folder / "committed-token-results.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/bound-effect-program-cards.json", fixture], database)
        cls.db = CardDatabase(database)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Rooftop Muster", [DeckEntry("Generic Bound Commander", 1, "commander"),
            DeckEntry("Generic Bound Plains", 30)], ["Generic Bound Commander"])

    def test_counts_current_controller_creations_even_after_the_token_has_left(self):
        game = self.session(901101)
        source = self.add(game.engine, "Clocktower Foreman")
        first = self.add(game.engine, "Rooftop Muster", zone="hand", ref="rooftop-muster-own")
        opposing = self.add(game.engine, "Rooftop Muster", seat="B", zone="hand", ref="rooftop-muster-opponent")
        remove = self.add(game.engine, "Watch Bell Dispersal", zone="hand")
        self.assert_closed(game, source)
        self.prepare(game, mana={"W": 2})
        game.state.players["B"].mana_pool["W"] = 1
        turn = game.state.turn_sequence
        game.state.players["A"].stats["tokens_created_by_turn"] = {str(turn - 1): 5}
        self.checkpoint(game)

        self.cast(game, "A", first)
        self.assertIsNone(self.resolve(game))
        self.cast(game, "B", opposing)
        self.assertIsNone(self.resolve(game))
        tokens = [card for card in game.state.cards.values()
                  if card.is_token and card.zone == "battlefield" and card.owner == "A"]
        self.assertEqual(2, len(tokens))
        self.cast(game, "A", remove, [tokens[0].ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual(2, committed_token_count(game.state, "A"))
        self.assertEqual(2, committed_token_count(game.state, "B"))
        self.until(game, lambda session: session.state.phase == "ending" and session.state.step == "end_step")
        self.assertIsNone(self.resolve(game))
        self.assertEqual(4, committed_token_count(game.state, "A"))
        self.assertEqual(2, committed_token_count(game.state, "B"))
        remaining = [card for card in game.state.cards.values()
                     if card.is_token and card.zone == "battlefield" and card.owner == "A"]
        self.assertEqual(3, len(remaining))
        self.replay(game, load=True)

    def test_malformed_or_unavailable_creation_journal_cannot_supply_a_scalar(self):
        spec = amount_model.ScalarEffectAmountSpec(
            amount_model.ScalarAmountOrigin.HISTORY, history_fact=TOKEN_CREATION_FACT,
        )
        item = SimpleNamespace(controller="A", context={})
        for stats in ({"tokens_created_by_turn": []}, {"tokens_created_by_turn": {"9": True}},
                      {"tokens_created_by_turn": {"9": -1}}):
            with self.subTest(stats=stats):
                host = SimpleNamespace(state=SimpleNamespace(turn_sequence=9,
                    players={"A": SimpleNamespace(stats=stats)}))
                with self.assertRaisesRegex(PublicQueryAmountError, "token-creation history is unavailable"):
                    resolve_scalar_effect_amount(host, spec.to_dict(), item)
                self.assertEqual({}, item.context)

    def test_mutation_dropping_the_committed_creation_count_changes_end_step_tokens(self):
        from quorune.turn_history import committed_token_count as real_count

        def zero_for_resolving_owner(state, seat):
            if seat == "A" and state.step == "end_step":
                return 0
            return real_count(state, seat)

        with patch("quorune.turn_history.committed_token_count", side_effect=zero_for_resolving_owner) as changed:
            with self.assertRaisesRegex(AssertionError, "4 != 2"):
                self.test_counts_current_controller_creations_even_after_the_token_has_left()
        self.assertGreater(changed.call_count, 0)
