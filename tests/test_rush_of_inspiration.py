"""CR 608.2c and 118.12: draw before choosing payment or discarding at random."""

from copy import deepcopy
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase, CardRecord
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.fixed_effect_payment_shapes import fixed_effect_payment_node_capabilities
from scripts.build_test_database import build_fixture_database


SOURCE = "Rush of Inspiration // Crackling Falls"
PROFILE = "commander_review"
ORACLE_TEXT = "Draw two cards. Then discard a card at random unless you pay {E}{E}."


class RushOfInspirationTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "rush-of-inspiration.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/rush-of-inspiration-cards.json"], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition(
            "Ordered energy payment",
            [DeckEntry(commander, 1, "commander"), DeckEntry("Plains", 30)],
            [commander],
        )

    def test_both_faces_close_and_decline_is_exactly_one_controller_random_discard(self):
        game = self.session(732001)
        source = self.add(game.engine, SOURCE, zone="hand")
        self.assert_closed(game, source)
        card = self.db.by_oracle_id(source.oracle_id)
        report = compile_oracle_card(card, capability_registry=self.registry, capability_profile=PROFILE)
        self.assertEqual("exact", report.status, report.material_residuals)
        front, _back = report.faces
        node, = front.nodes
        draw, choice = node.effects
        self.assertEqual(("draw", 2), (draw["op"], draw["count"]))
        self.assertEqual([], list(choice["effects"]))
        self.assertEqual(("energy", 2), (choice["payment"]["kind"], choice["payment"]["amount"]))
        self.assertIn("cost.energy.fixed_resolution_payment", node.capability_dependencies)
        self.assertIn("zone.discard.fixed_random", node.capability_dependencies)
        self.assertIn("zone.draw.library_to_hand", node.capability_dependencies)
        for change in ({"players": ["$target.0"]}, {"count": True}, {"count": 2}):
            invalid = deepcopy(choice)
            invalid["declined_effects"][0].update(change)
            self.assertEqual((), fixed_effect_payment_node_capabilities(
                effects=(invalid,), target_schema=None, mechanic_ids=node.mechanics,
            ))

    def test_nearby_variable_or_different_payer_remains_residual(self):
        card = CardRecord(
            oracle_id="00000000-0000-4000-8000-000000732003",
            name="Energy sequence boundary",
            mana_cost="{2}{U}",
            mana_value=3,
            type_line="Instant",
            oracle_text=ORACLE_TEXT,
            power=None, toughness=None, loyalty=None, defense=None,
            colors=("U",), color_identity=("U",), keywords=(), produced_mana=(),
            layout="normal", released_at="", legalities={"commander": "legal"}, faces=(), raw={},
        )
        for text in (
            ORACLE_TEXT.replace("{E}{E}", "{E}{X}"),
            ORACLE_TEXT.replace("you pay", "an opponent pays"),
            ORACLE_TEXT.replace("a card at random", "two cards at random"),
            ORACLE_TEXT + " Draw a card.",
        ):
            with self.subTest(text=text):
                report = compile_oracle_card(
                    replace(card, oracle_text=text), capability_registry=self.registry, capability_profile=PROFILE,
                )
                self.assertNotEqual("exact", report.status)

    def test_cast_draws_first_then_pays_or_randomly_discards_and_replays(self):
        for initial_energy, pay in ((2, True), (2, False), (1, False)):
            with self.subTest(initial_energy=initial_energy, pay=pay):
                game = self.session(732010 + initial_energy + 4 * pay)
                source = self.add(game.engine, SOURCE, zone="hand")
                self.prepare(game, mana={"C": 1, "U": 2})
                game.state.config.semantic_policy = "trusted_only"
                game.state.players["A"].energy = initial_energy
                self.checkpoint(game)
                self.cast(game, "A", source)
                hand_before_draw = set(game.state.players["A"].zones["hand"])
                decision = self.resolve(game)
                self.assertEqual("semantic.choice", decision.kind)
                hand_after_draw = set(game.state.players["A"].zones["hand"])
                self.assertEqual(2, len(hand_after_draw - hand_before_draw))
                self.assertEqual(initial_energy, game.state.players["A"].energy)
                for seat in "BCD":
                    self.assertIsNone(game.packet("pilot:" + seat, full=True)["decision"])
                game = self.replay(game, load=True)
                before = authoritative_state_hash(game.state)
                self.assertFalse(game.act("pilot:B", {"action_id": "choose", "pay": True}).ok)
                if initial_energy < 2:
                    self.assertFalse(game.act("pilot:A", {"action_id": "choose", "pay": True}).ok)
                self.assertEqual(before, authoritative_state_hash(game.state))
                result = game.act("pilot:A", {"action_id": "choose", "pay": pay})
                self.assertTrue(result.ok, result.summary)
                self.assertIsNone(self.resolve(game))
                player = game.state.players["A"]
                self.assertEqual(initial_energy - 2 * pay, player.energy)
                discarded = hand_after_draw - set(player.zones["hand"])
                self.assertEqual(0 if pay else 1, len(discarded))
                self.assertTrue(discarded.issubset(player.zones["graveyard"]))
                self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
                self.replay(game)

    def test_crackling_falls_play_enters_tapped(self):
        game = self.session(732021)
        source = self.add(game.engine, SOURCE, zone="hand")
        self.prepare(game)
        self.checkpoint(game)
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        offer, = (row for row in actions if row["action"] == "play_land" and row.get("card") == source.ref)
        result = game.act("pilot:A", {"action_id": offer["id"]})
        self.assertTrue(result.ok, result.summary)
        land = game.state.cards[source.object_id]
        self.assertEqual(("battlefield", "Crackling Falls", True), (land.zone, land.active_face, land.tapped))
        self.replay(game)
