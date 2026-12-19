"""Payment and public information boundaries from the November 2026 rules."""
import unittest

from common import find_fixture_card, load_assets, make_rules_fixture_session
from quorune.abilities import parse_activated_abilities
from quorune.errors import GameRuleError
from quorune.mana_provenance import ManaProvenanceError
from quorune.model import CardInstance
from quorune.rules.activation.commit import _commit_source_cost


class QueuePaymentRules(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db, cls.first, cls.second = load_assets()
        cls.addClassCleanup(cls.db.close)

    def game(self, seed):
        return make_rules_fixture_session(self.db, self.first, self.second, players=4, seed=seed)

    def test_public_balance_after_payment_and_zero(self):
        # CR 118.3a. A full packet communicates the payer's remaining colors.
        game = self.game(118031)
        payer = game.state.players["A"]
        payer.mana_pool.update(W=2, U=1, C=3)
        game.state.players["C"].mana_pool.update(G=1)

        def check(expected):
            self.assertEqual(expected, {k: v for k, v in payer.mana_pool.items() if v})
            for viewer in ("pilot:A", "pilot:B", "pilot:C", "pilot:D", "spectator"):
                players = game.packet(viewer, full=True)["state"]["players"]
                self.assertEqual(expected, players["A"]["mana"], viewer)
                self.assertEqual({"G": 1}, players["C"]["mana"], viewer)
                if viewer != "pilot:A":
                    self.assertNotIn("hand", players["A"], viewer)

        spend = game.engine._apply_mana_spend
        with self.assertRaises(ManaProvenanceError):
            spend("A", {"W": 1, "U": 2}, None)
        check({"W": 2, "U": 1, "C": 3})
        spend("A", {"W": 1, "U": 1, "C": 1}, None)
        check({"W": 1, "C": 2})
        spend("A", {"C": 0}, None)
        check({"W": 1, "C": 2})
        spend("A", {"W": 1, "C": 2}, None)
        check({})
        spend("A", {}, None)
        check({})

    def test_craft_cost_and_return_handlers_for_borrowed_source(self):
        # CR 702.167a. Test the handlers separately. This does not verify
        # dispatch from a printed ability through stack resolution.
        line = ("Craft with creature {4}{B} ({4}{B}, Exile this artifact, "
                "Exile a creature you control or a creature card from your graveyard: "
                "Return this card transformed under its owner's control. Craft only as a sorcery.)")
        record = self.db.lookup("Tithing Blade")
        abilities = parse_activated_abilities(card_name=record.name, oracle_text=line, keywords=("Craft",))
        self.assertEqual(["battlefield", "graveyard"], [a.choices[0].zone for a in abilities])
        for ability in abilities:
            zone = ability.choices[0].zone
            with self.subTest(zone=zone):
                engine = self.game(702167).engine
                source = CardInstance(
                    object_id="craft-source", ref="A-craft", oracle_id=record.oracle_id,
                    printed_name=record.name, owner="A", controller="B", zone="battlefield",
                    known_to=list(engine.seats), revealed_to=list(engine.seats),
                )
                engine.state.cards[source.object_id] = source
                engine.state.players["B"].zones["battlefield"].append(source.object_id)
                material = find_fixture_card(engine, "B", "Elvish Reclaimer")
                engine.move_card(material.object_id, zone, controller="B", log=False)
                with self.assertRaises(GameRuleError):
                    engine._pay_ability_choice_costs("B", source, ability, {"cost_cards": [source.ref]})
                self.assertEqual(("battlefield", zone), (source.zone, material.zone))
                paid = engine._pay_ability_choice_costs("B", source, ability, {"cost_cards": [material.ref]})
                self.assertEqual([material.object_id], paid)
                _commit_source_cost(engine, source, ability, {}, actor="B", source_incarnation=source.logical_object_id)
                self.assertEqual(("exile", "exile"), (source.zone, material.zone))
                exiled = source.logical_object_id
                engine.apply_effect({"op": "return_transformed", "card": source.ref}, actor="B")
                self.assertEqual(("battlefield", "Consuming Sepulcher", "A", "A"),
                                 (source.zone, source.active_face, source.owner, source.controller))
                self.assertNotEqual(exiled, source.logical_object_id)
                self.assertEqual("exile", material.zone)
