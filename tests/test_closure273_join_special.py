import scenario_protocol_fixture as scenario
import unittest
from unittest.mock import patch

import test_fixed_zone_cast_lifecycles as fixture
import test_granted_special_actions as grants
from quorune.cast_lifecycles import compile_fixed_cast_lifecycle, fixed_zone_cast_designation
from quorune.errors import GameRuleError
from quorune.model import DelayedTrigger, GameState
from quorune.record import authoritative_state_hash
from quorune.rules.staged_cast_lifecycles import (
    PlotOrigin, build_staged_cast_offer, commit_staged_cast_lifecycle,
    reveal_foretold_cards,
)
from quorune.semantic_runtime.action_permissions import GrantedKind
from quorune.zone_object_state import mark_fixed_zone_cast_designation


class StageTests(unittest.TestCase):
    _runtime = fixture.FixedZoneCastLifecycleRuntimeTests
    setUpClass = classmethod(_runtime.setUpClass.__func__)
    tearDownClass = classmethod(_runtime.tearDownClass.__func__)
    session = _runtime.session
    add_card = _runtime.add_card
    prepare_main = staticmethod(_runtime.prepare_main)
    del _runtime

    def test_main_only_and_wrong_actor(self):
        session = self.session(27301, players=3)
        engine = session.engine
        card = self.add_card(session, name="Plot Lifecycle Fixture", ref="P1")
        engine.state.players["A"].mana_pool.update({"C": 2, "R": 1})
        self.prepare_main(session)
        offer = build_staged_cast_offer(engine, "A", card)
        self.assertIsNotNone(offer)
        before = authoritative_state_hash(engine.state)
        with self.assertRaises(GameRuleError):
            commit_staged_cast_lifecycle(engine, seat="C", response=offer.to_dict())
        self.assertEqual(before, authoritative_state_hash(engine.state))
        engine.state.phase, engine.state.step = "beginning", "upkeep"
        self.assertFalse(engine.state.stack)
        self.assertIsNone(build_staged_cast_offer(engine, "A", card))
        with self.assertRaises(GameRuleError):
            commit_staged_cast_lifecycle(engine, seat="A", response=offer.to_dict())

    def test_graveyard_grant_and_expiration(self):
        session = self.session(27302, players=3)
        engine = session.engine
        card = self.add_card(session, name="Plot Lifecycle Fixture", ref="P2", zone="graveyard")
        engine.state.players["A"].mana_pool.update({"C": 2, "R": 1})
        self.prepare_main(session)
        self.assertIsNone(build_staged_cast_offer(engine, "A", card))
        grant = PlotOrigin("A", card.logical_object_id, "graveyard", engine.state.turn_sequence, "fixture")
        with patch.object(type(engine.turn_priority), "plot_origins", create=True,
                          return_value=(grant,)) as producer:
            self.prepare_main(session)
            offer = build_staged_cast_offer(engine, "A", card)
            producer.return_value = ()
            before = authoritative_state_hash(engine.state)
            with self.assertRaises(GameRuleError):
                commit_staged_cast_lifecycle(engine, seat="A", response=offer.to_dict())
            self.assertEqual(before, authoritative_state_hash(engine.state))
            producer.return_value = (grant,)
            hand = list(engine.state.players["A"].zones["hand"])
            result = session.act("pilot:A", {"action_id": offer.action_id, "pay": "auto"})
            self.assertTrue(result.ok, result.summary)
            self.assertEqual("exile", engine.state.cards[card.object_id].zone)
            self.assertEqual(hand, engine.state.players["A"].zones["hand"])
            self.assertEqual(1, sum(event.code == "card.plot" for event in engine.state.events))

    def test_effect_price_order_and_departure(self):
        session = self.session(27303, players=3)
        engine = session.engine
        self.prepare_main(session)
        cards = []
        for ref, owner, name in (("F1", "A", "Island"), ("F2", "A", "Foretell Lifecycle Fixture"),
                                 ("F3", "B", "Island")):
            card = self.add_card(session, name=name, ref=ref, zone="exile", seat=owner, register=False)
            engine.state.timestamp_sequence = card.zone_timestamp
            line = "Foretell {1}{U}"
            spec = compile_fixed_cast_lifecycle(material_line=line, oracle_line=line, line_index=0)
            mark_fixed_zone_cast_designation(card, spec=spec,
                                            turn_sequence=engine.state.turn_sequence, viewers=engine.seats)
            cards.append(card)
        self.assertFalse(any(event.code == "card.foretell" for event in engine.state.events))
        restored = GameState.from_dict(engine.state.to_dict())
        first, second = [session.projector._obj(restored.cards[c.object_id], "pilot:C") for c in cards[:2]]
        self.assertEqual(("?", "?"), (first["n"], second["n"]))
        self.assertLess(first["foretell_order"], second["foretell_order"])
        self.assertEqual("{1}{U}", first["foretell_cost"])
        self.assertNotIn("foretell_cost", second)
        self.assertIsNone(fixed_zone_cast_designation(restored, cards[0], actor="A"))
        restored.turn_sequence += 1
        self.assertIsNotNone(fixed_zone_cast_designation(restored, cards[0], actor="A"))
        self.assertIsNone(fixed_zone_cast_designation(restored, cards[0], actor="C"))
        with self.assertRaises(GameRuleError):
            reveal_foretold_cards(engine, departing=None)
        engine._eliminate_players(["A"], reason="conceded")
        reveals = [e for e in engine.state.events if e.code == "card.reveal"
                   and e.details.get("reason") == "foretell_owner_left"]
        self.assertEqual(["A"], [e.actor for e in reveals])
        self.assertEqual(["F1", "F2"], [c["ref"] for c in reveals[0].details["cards"]])
        self.assertTrue(cards[2].face_down)
        from quorune.state_based_execution import _commit_terminal

        _commit_terminal(engine, ("B",), reason="fixture")
        self.assertEqual(["B"], [e.actor for e in engine.state.events if e.code == "card.reveal"
                                 and e.details.get("reason") == "foretell_game_end"])


class DispatchTests(unittest.TestCase):
    setUp = grants.GrantedEngineTests.setUp
    advertised = grants.GrantedEngineTests.advertised

    def test_payment_through_priority(self):
        self.engine.state.players["A"].mana_pool["U"] = 2
        expected = self.advertised()
        self.engine._issue_priority("A")
        result = scenario.accepted_action(self, self.session.act, "pilot:A", {"action_id": expected["grant_id"]})
        self.assertTrue(self.grant.ignored(self.engine.state))
        self.assertEqual(0, self.engine.state.players["A"].mana_pool["U"])

    def test_stop_through_priority(self):
        from dataclasses import replace

        state = self.engine.state
        self.grant = replace(self.grant, kind=GrantedKind.STOP, generic=0, authority="wait")
        state.delayed_triggers.append(DelayedTrigger(
            "wait", "d1", "B", "Later", self.source.object_id, "step", {}, {},
            source_logical_object_id=self.source.logical_object_id,
            created_turn_sequence=state.turn_sequence, expires_turn_sequence=state.turn_sequence,
        ))
        request = {"action_id": self.advertised()["grant_id"]}
        self.engine._issue_priority("A")
        result = scenario.accepted_action(self, self.session.act, "pilot:A", request)
        self.assertFalse(next(t for t in self.engine.state.delayed_triggers if t.trigger_id == "wait").active)
        self.assertFalse(self.session.act("pilot:A", request).ok)


class DiscoveryTests(unittest.TestCase):
    setUp = grants.GrantedSpecialTests.setUp

    def test_private_vultures_discovery(self):
        from types import SimpleNamespace
        from quorune.rules.action_catalog import _granted_actions, discover_granted_specials

        self.host.turn_priority.granted_special_permissions = lambda seat: discover_granted_specials(self.host, seat)
        self.card.zone = "hand"
        self.card.owner = self.card.controller = "A"
        self.state.players["B"].zones["battlefield"].clear()
        self.state.players["A"].zones["hand"].append("obj")
        self.host.card_record = lambda card: SimpleNamespace(
            oracle_id="oracle", name=card.printed_name,
            oracle_text="You may discard Circling Vultures any time you could cast an instant.",
        )
        self.assertFalse(_granted_actions(self.host, "A"))
        self.card.printed_name = "Circling Vultures"
        self.assertEqual(1, len(_granted_actions(self.host, "A")))
        self.state.priority_player = "C"
        self.assertFalse(_granted_actions(self.host, "C"))
