from types import SimpleNamespace
from unittest import TestCase

from common import keep_all, load_assets, make_session
from quorune.abilities import parse_activated_abilities
from quorune.errors import GameRuleError
from quorune.rules.activation.model import ActivationProposalError, ActivationProposalRequest
from quorune.rules.activation.proposal import _bind_activation_role
from quorune.rules.casting.proposal import AnnouncementRole


class ActivationBoundary(TestCase):
    def test_repair282_activation_ActivationBoundary_routes(self):
        def parse(text):
            return parse_activated_abilities(card_name="Workshop", oracle_text=text)

        text = ("Craft with artifact and a creature {2} ({2}, Exile this artifact, "
                "Exile an artifact and a creature from among permanents you control and/or cards "
                "in your graveyard: Return this card transformed under its owner's control. "
                "Craft only as a sorcery.)")
        routes = parse(text)
        self.assertEqual(len(routes), 4)
        self.assertTrue(all(a.sorcery_speed and a.exile_source for a in routes))
        self.assertEqual([c.card_type for c in routes[1].choices], ["artifact", "creature"])
        self.assertEqual([c.zone for c in routes[1].choices], ["battlefield", "graveyard"])
        self.assertFalse(parse(text.replace("Exile an artifact", "Exile a land")))
        counted = parse("Craft with three artifacts {3}")
        self.assertEqual(len({a.ability_id for a in counted}), 8)
        self.assertTrue(all(len(a.choices) == 3 for a in counted))
        self.assertFalse(parse("Craft with three artifacts and a creature {3}"))

    def test_repair282_activation_ActivationBoundary_roster(self):
        request = ActivationProposalRequest("B", "p1", ("battlefield",), "tap")
        source = SimpleNamespace(ref="p1", logical_object_id="old")
        active = ("A", "B", "C")
        role = AnnouncementRole.begin(request, source, "one", ("A", "C"),
                                      (("targets", False), ("targets", True)))
        role = role.answer("B", role.cursor, active, "opponent", "C")
        with self.assertRaises(ValueError):
            role.answer("C", role.cursor, active, "targets", ["A"])
        role = role.answer("B", role.cursor, active, "targets", ["A"])
        role = role.answer("C", role.cursor, active, "targets", ["B"])
        host = SimpleNamespace(active_seats=active, pending_announcement=lambda *_: (role, "one"))
        self.assertEqual(_bind_activation_role(host, request, source)[0].response()["targets"], ["A", "B"])
        for malformed in ("ABC", ("A", "B"), ("A", "B", "C", "C")):
            host.active_seats = malformed
            with self.assertRaises(ActivationProposalError):
                _bind_activation_role(host, request, source)

    def test_craft_transaction(self):
        db, mishra, zimone = load_assets()
        self.addCleanup(db.close)
        session = make_session(db, mishra, zimone, players=2, seed=1124)
        keep_all(session)
        engine = session.engine
        state = engine.state
        engine.permissions.invalidate_current()
        state.pending_decision = None
        blade = next(c for c in state.cards.values() if c.owner == "A"
                     and c.printed_name == "Tithing Blade // Consuming Sepulcher")
        engine.move_card(blade.object_id, "battlefield", controller="A", log=False)
        ref = engine.create_token("A", name="Citizen", characteristics={
            "type_line": "Token Creature — Citizen", "power": "1", "toughness": "1",
        }, reason="craft test")[0]
        state.active_player = state.priority_player = "A"
        state.phase, state.step = "precombat_main", "main"
        state.stack.clear()
        pool = state.players["A"].mana_pool
        pool.update({"C": 4, "B": 1})
        before = dict(pool)
        action = {"source": blade.ref, "ability": "craft_battlefield", "cost_cards": [ref],
                  "pay": "manual", "payment": {"C": 4, "B": 1}}
        for extra in ({"cost_objects": [blade.ref]}, {"modes": False}, {"cost_cards": [blade.ref]}):
            with self.assertRaises(GameRuleError):
                engine._activate("A", {**action, **extra})
            self.assertEqual(dict(pool), before)
            self.assertEqual(blade.zone, "battlefield")
            self.assertFalse(state.stack)
        engine._activate("A", action)
        self.assertEqual(blade.zone, "exile")
        self.assertEqual(state.stack[-1].context["craft_materials"], [])
        state.priority_player = None
        engine._prepare_stack_resolution()
        self.assertEqual((blade.zone, blade.active_face), ("battlefield", "Consuming Sepulcher"))
