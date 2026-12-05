from pathlib import Path
import tempfile
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
import test_hand_entry_followup as hand_entry
from quorune.carddb import CardDatabase
from quorune.cast_lifecycles import FixedCastLifecycleError, FixedCastLifecycleKind, FixedCastLifecycleSpec
from quorune.compiled_cast_lifecycles import compiled_fixed_cast_lifecycle_spec
from quorune.deck import DeckDefinition, DeckEntry
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database


class HybridWarpTests(InheritedNativeFixture, unittest.TestCase):
    advance = hand_entry.AnticausalVestigeNativeTests.advance

    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        fixtures = ROOT / "tests" / "fixtures"
        path = Path(cls.temporary.name) / "hybrid-warp.sqlite3"
        build_fixture_database(
            [fixtures / "bound-effect-program-cards.json", fixtures / "pinnacle-emissary-cards.json"],
            path,
        )
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(
            "Hybrid Warp",
            [DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Generic Bound Plains", 30)],
            ["Isamaru, Hound of Konda"],
        )

    def test_each_printed_color_grants_the_same_later_normal_cast_and_replays(self):
        for index, color in enumerate(("U", "R")):
            with self.subTest(color=color):
                game = self.session(71102500 + index)
                game.state.config.semantic_policy = "trusted_only"
                source = self.add(game.engine, "Pinnacle Emissary", zone="hand")
                artifact = self.add(game.engine, "Sol Ring", zone="hand")
                island = self.add(game.engine, "Island")
                mountain = self.add(game.engine, "Mountain")
                wastes = self.add(game.engine, "Wastes")
                self.assert_closed(game, source)
                self.prepare(game)
                self.checkpoint(game)

                spec = compiled_fixed_cast_lifecycle_spec(game.engine, source, FixedCastLifecycleKind.WARP)
                self.assertIsNotNone(spec)
                with self.assertRaises(FixedCastLifecycleError):
                    FixedCastLifecycleSpec.from_dict({**spec.to_dict(), "cost_text": "{U/G}"})
                cast = self.action(game, "A", source)
                choices = {option["id"]: option["requirements"] for option in cast["cost_options"]}
                self.assertEqual({"normal", "warp:U", "warp:R"}, choices.keys())
                for option_color in ("U", "R"):
                    self.assertEqual(
                        {option_color: 1},
                        {symbol: amount for symbol, amount in choices[f"warp:{option_color}"].items() if amount},
                    )
                command = {"action_id": cast["id"], "cost_option": "warp:G", "pay": "auto"}
                unchanged = authoritative_state_hash(game.state)
                self.assertFalse(game.act("pilot:A", command).ok)
                self.assertEqual(unchanged, authoritative_state_hash(game.state))
                result = game.act("pilot:A", {**command, "cost_option": f"warp:{color}"})
                self.assertTrue(result.ok, result.summary)
                self.assertEqual(color == "U", game.state.cards[island.object_id].tapped)
                self.assertEqual(color == "R", game.state.cards[mountain.object_id].tapped)
                self.assertFalse(game.state.cards[wastes.object_id].tapped)
                self.resolve(game)
                self.assertEqual("battlefield", game.state.cards[source.object_id].zone)

                self.cast(game, "A", artifact)
                self.resolve(game)
                drone, = (card for card in game.state.cards.values() if card.is_token)
                self.assertEqual(("A", "battlefield"), (drone.controller, drone.zone))
                characteristics = game.engine._effective_card_data(drone)
                types, subtypes, _ = game.engine._type_parts(characteristics["type_line"])
                self.assertEqual(({"artifact", "creature"}, {"drone"}), (set(types), set(subtypes)))
                self.assertIn("flying", game.engine._combat_keywords(drone))
                self.assertEqual((1, 1), tuple(game.engine._numeric_stat(drone.object_id, stat)
                                               for stat in ("power", "toughness")))

                warp_turn = game.state.turn_sequence
                self.advance(game, lambda session: session.state.cards[source.object_id].zone == "exile")
                self.assertEqual(warp_turn, game.state.turn_sequence)
                permission = game.state.cards[source.object_id].annotations["temporary_play_permission"]
                self.assertEqual(warp_turn + 1, permission["not_before_turn_sequence"])
                self.assertFalse(permission["without_mana_cost"])
                self.advance(game, lambda session: session.state.turn_sequence > warp_turn
                             and session.state.active_player == "A" and session.state.phase == "precombat_main")
                self.priority(game, "A")
                ready = self.action(game, "A", game.state.cards[source.object_id])
                self.assertEqual({"normal"}, {option["id"] for option in ready["cost_options"]})
                self.cast(game, "A", source)
                self.resolve(game)
                returned = game.state.cards[source.object_id]
                self.assertEqual("battlefield", returned.zone)
                self.assertNotIn("temporary_play_permission", returned.annotations)
                self.assertFalse(any(trigger.active and trigger.source_object_id == source.object_id
                                     for trigger in game.state.delayed_triggers))
                self.replay(game, load=True)
