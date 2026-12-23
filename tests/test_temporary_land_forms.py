"""CR 508.1, 602, 611.2a and 613.4. Real paid land forms and granted children."""

import scenario_protocol_fixture as scenario
from dataclasses import replace
import unittest

from activated_oracle_fixture import ActivatedOracleFixture
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.temporary_ability_grant import TEMPORARY_QUOTED_GRANT_CAPABILITY
from quorune.rules.temporary_land_forms import FORMS, match_form


class TemporaryLandFormTests(ActivatedOracleFixture, unittest.TestCase):
    fixture = "precons-finish-cards.json"

    def animate(self, name, price, mana, graves=0):
        game = self.session(611204615)
        land = self.add(game.engine, name)
        land.acquired_control_turn_count = -1
        for index in range(graves):
            self.add(game.engine, "Generic Bound Commander", zone="graveyard", ref=f"dead-{index}")
        if graves:
            self.add(game.engine, "Generic Bound Plains", zone="graveyard")
            self.add(game.engine, "Generic Bound Commander", seat="B", zone="graveyard", ref="other-dead")
        scenario.prepare_checkpoint(self, game, land, mana=mana)
        self.assertFalse(any(a.cost_text in ("{X}", "{0}") for a in game.engine._activated_abilities(land)))
        self.activate(game, land, price)
        game = self.replay(game, load=True)
        land = game.state.cards[land.object_id]
        self.assertTrue({"land", "creature"} <= game.engine._effective_type_parts(land)[0])
        return game, land

    def activate(self, game, land, cost, **fields):
        current = game.state.cards[land.object_id]
        ability, = (a for a in game.engine._activated_abilities(current) if a.cost_text == cost)
        action = f"activate:{current.ref}:{ability.ability_id}"
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:B", {"action_id": action, "pay": "auto", **fields}).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.play(game, action, pay="auto", **fields)
        self.resolve_top(game)

    def stats(self, game, land):
        return tuple(game.engine._numeric_stat(land.object_id, key) for key in ("power", "toughness"))

    def expire(self, game, land):
        self.until(game, lambda s: s.state.active_player == "B")
        game = self.replay(game, load=True)
        current = game.state.cards[land.object_id]
        self.assertNotIn("creature", game.engine._effective_type_parts(current)[0])
        self.assertFalse(any(a.cost_text in ("{X}", "{0}") for a in game.engine._activated_abilities(current)))

    def test_spire(self):
        from quorune.static_component_scope import GRANTED_STATIC_CHARACTERISTIC_CAPABILITY
        self.assert_shared_capability_required("0ca4e80e-c19c-4b74-b531-c5a4dc5a8ba9",
                                               GRANTED_STATIC_CHARACTERISTIC_CAPABILITY)
        game, land = self.animate("Restless Spire", "{U}{R}", {"U": 1, "R": 1})
        self.assertEqual((2, 1), self.stats(game, land))
        self.assertIn("First Strike", game.engine._effective_card_data(land)["keywords"])
        self.attack(game, [(land, "C")])
        self.assertEqual(1, self.trigger_count(game, land))
        self.replay(game, load=True)

    def test_reaches(self):
        game, land = self.animate("Lavaclaw Reaches", "{1}{B}{R}", {"C": 6, "B": 1, "R": 1})
        self.assertEqual((2, 2), self.stats(game, land))
        self.activate(game, land, "{X}", x=2)
        self.assertEqual((4, 2), self.stats(game, land))
        self.activate(game, land, "{X}", x=3)
        self.assertEqual((7, 2), self.stats(game, land))
        self.expire(game, land)

    def test_fumarole(self):
        game, land = self.animate("Wandering Fumarole", "{2}{U}{R}", {"C": 2, "U": 1, "R": 1})
        self.assertEqual((1, 4), self.stats(game, land))
        for expected in ((4, 1), (1, 4)):
            self.activate(game, land, "{0}")
            self.assertEqual(expected, self.stats(game, land))
        self.expire(game, land)

    def test_tomb(self):
        from quorune.rules.granted_land_animation import CAPABILITY
        self.assert_shared_capability_required("a34a70b8-02e5-4e8c-a9e7-b21c5a11dddf", CAPABILITY)
        game, land = self.animate("Svogthos, the Restless Tomb", "{3}{B}{G}", {"C": 3, "B": 1, "G": 1}, 2)
        self.assertEqual((2, 2), self.stats(game, land))
        self.add(game.engine, "Generic Bound Commander", zone="graveyard", ref="additional-dead")
        self.assertEqual((3, 3), self.stats(game, land))
        self.checkpoint(game)
        self.expire(game, land)

    def test_forms_require_exact_grant_and_duration(self):
        for form in FORMS:
            self.assertEqual(form, match_form(form.text))
            self.assertIsNone(match_form(form.text.replace("Until end of turn", "Until your next turn")))
            self.assertIsNone(match_form(form.text.replace(form.quote, form.quote + " Draw a card.")))
        for oracle_id in (
            "0ca4e80e-c19c-4b74-b531-c5a4dc5a8ba9", "340de307-982a-4b26-9dc0-99113dc766cd",
            "741c51f1-cfbe-4c29-ac8f-ca6bcd2652f9", "a34a70b8-02e5-4e8c-a9e7-b21c5a11dddf",
        ):
            with self.subTest(oracle_id=oracle_id):
                self.assert_shared_capability_required(oracle_id, TEMPORARY_QUOTED_GRANT_CAPABILITY)
                record = self.db.by_oracle_id(oracle_id)
                changed = replace(record, oracle_text=record.oracle_text.replace("still a land.", "still a land. Draw a card."))
                self.assertNotEqual("exact", compile_oracle_card(changed, capability_registry=self.registry).status)
