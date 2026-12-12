"""CR 205.1b and 611.2a. A retaining land form survives cleanup on the same object."""

import unittest

from activated_oracle_fixture import ActivatedOracleFixture
from quorune.record import authoritative_state_hash
from quorune.resolution_characteristic_model import ColoredLandAnimationSpec


class ColoredLandAnimationTests(ActivatedOracleFixture, unittest.TestCase):
    fixture = "colored-land-animation-cards.json"

    def test_opposing_land_keeps_types_and_fixed_colors_across_cleanup_and_load(self):
        rows = (
            ("Quirion Druid", "Forest", {"G": 1}, {"G"}, {"forest"}, 2),
            ("Balduvian Frostwaker", "Snow-Covered Mountain", {"U": 1}, {"U"}, {"mountain", "elemental"}, 2),
            ("Woodwraith Corrupter", "Forest", {"C": 1, "B": 1, "G": 1}, {"B", "G"},
             {"forest", "elemental", "horror"}, 4),
        )
        for index, (name, land_name, mana, colors, subtypes, size) in enumerate(rows):
            with self.subTest(name=name):
                game = self.session(6111500 + index)
                source = self.add(game.engine, name)
                source.acquired_control_turn_count = -1
                land = self.add(game.engine, land_name, seat="C")
                wrong = self.add(game.engine, "Mountain" if index else "Grizzly Bears", seat="B")
                self.assert_closed(game, source)
                self.prepare(game, mana=mana)
                self.checkpoint(game)
                ability, = game.engine._activated_abilities(source)
                action = f"activate:{source.ref}:{ability.ability_id}"
                before = authoritative_state_hash(game.state)
                self.assertFalse(game.act("pilot:A", {"action_id": action, "targets": [wrong.ref], "pay": "auto"}).ok)
                self.assertEqual(before, authoritative_state_hash(game.state))
                self.play(game, action, targets=[land.ref], pay="auto")
                self.assertIsNone(self.resolve(game))
                self.until(game, lambda s: s.state.active_player == "B")
                game = self.replay(game, load=True)
                current = game.state.cards[land.object_id]
                self.assertEqual("C", current.controller)
                types, actual, supertypes = game.engine._effective_type_parts(current)
                self.assertTrue({"land", "creature"} <= types)
                self.assertTrue(subtypes <= actual)
                self.assertEqual(colors, set(game.engine._effective_card_data(current)["colors"]))
                self.assertEqual(size, game.engine._numeric_stat(current.object_id, "power"))
                self.assertEqual(size, game.engine._numeric_stat(current.object_id, "toughness"))
                if index == 1:
                    self.assertIn("snow", supertypes)
                    self.assertIn("flying", game.engine._combat_keywords(current))

    def test_colored_forms_reject_changed_settings_and_selectors(self):
        for form in ("blue_snow_land", "green_land", "black_green_forest"):
            spec = ColoredLandAnimationSpec(form)
            self.assertEqual(spec, ColoredLandAnimationSpec.from_dict(spec.to_dict()))
            for key, value in (("colors", ["R"]), ("retain_types", False), ("base_power", 5)):
                wire = spec.to_dict()
                wire["settings"][key] = value
                with self.assertRaises(ValueError):
                    ColoredLandAnimationSpec.from_dict(wire)
            with self.assertRaises(ValueError):
                ColoredLandAnimationSpec.from_dict({**spec.to_dict(), "land_form": "controlled_land"})
