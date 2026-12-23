import scenario_protocol_fixture as scenario
import json
import unittest
from copy import deepcopy
from unittest.mock import patch

import test_morph_rules as fixtures
import test_bound_effect_programs as bound
from quorune.errors import GameRuleError
from quorune.face_down_characteristics_model import reveal_face_down_results
from quorune.face_down_copy import current_face_down_copy_values
from quorune.rules.morph_actions import build_turn_face_up_offers
from quorune.turn_priority_owner import inspection_telemetry_scope


class PaidFaceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.fixture = fixtures.FixedManaMorphRuntimeTests()
        cls.fixture.setUpClass()
        cls.addClassCleanup(cls.fixture.tearDownClass)
        cls.db = cls.fixture.db

    def prepare(self, method):
        f = self.fixture
        session = f.session(282708)
        engine = session.engine
        manifested = method == "manifest"
        card = f.add_card(session, name="Riftburst Hellion", ref="HIDDEN",
                          zone="library" if manifested else "hand",
                          promote_exact_capability_declarations=True)
        if manifested:
            spell = f.add_card(session, name="Soul Summons", ref="SUMMON")
            library = engine.state.players["B"].zones["library"]
            library.remove(card.object_id)
            library.append(card.object_id)
        engine.state.players["B"].mana_pool.update(C=7, G=2, R=1, W=1)
        f.prepare_priority(session)
        session.initial_checkpoint = fixtures.checkpoint_envelope(engine.state)
        session.commands.clear()
        session.decisions.clear()
        if manifested:
            result = scenario.accepted_action(self, session.act, "pilot:B", {"action_id": "cast:" + spell.ref,
                                 "pay": "manual", "payment": {"C": 1, "W": 1}})
            f.resolve_spell_with_passes(session, spell)
        else:
            with inspection_telemetry_scope(engine.state):
                action = next(
                    value for value in engine._priority_action_hints(card.controller)["actions"]
                    if value["id"] == f"cast-{method}:{card.ref}"
                )
            result = session.act("pilot:" + card.controller, {"action_id": action["id"]})
            self.assertTrue(result.ok, result.summary)
            f.resolve_spell_with_passes(session, card)
            self.assertEqual("battlefield", card.zone)
            self.assertTrue(card.face_down)
        return session, card

    def interrupted(self, method):
        session, card = self.prepare(method)
        engine = session.engine
        self.assertTrue(build_turn_face_up_offers(engine, "B", card))
        self.assertFalse(build_turn_face_up_offers(engine, "B", deepcopy(card)))
        values = current_face_down_copy_values(engine, card)
        self.assertEqual("2", values["power"])
        self.assertEqual(method == "disguise", bool(values["keywords"]))
        self.assertNotIn(card.printed_name, json.dumps(values))
        with inspection_telemetry_scope(engine.state):
            offer = next(row for row in engine._priority_action_hints("B")["actions"]
                         if row["id"].startswith("turn-face-up:" + card.ref)
                         and row["method"] == method)
        response = {"action_id": offer["id"], "pay": "auto"}
        before = fixtures.authoritative_state_hash(engine.state)
        events = []
        log, pay = engine._log, engine._pay_for_cost

        def record(*args, **kwargs):
            if args[1:2] == ("permanent.show_" + method + "_cost",):
                events.append("show")
            return log(*args, **kwargs)

        def interrupt(*args, **kwargs):
            pay(*args, **kwargs)
            events.append("paid")
            raise GameRuleError("Interrupted after mana payment")

        with patch.object(engine, "_log", record), patch.object(engine, "_pay_for_cost", interrupt):
            self.assertFalse(session.act("pilot:B", dict(response)).ok)
        self.assertEqual(["show", "paid"], events)
        self.assertEqual(before, fixtures.authoritative_state_hash(engine.state))
        for seat in "ACD":
            self.assertNotIn(card.printed_name, json.dumps(session.packet("pilot:" + seat, full=True)))
        result = scenario.accepted_action(self, session.act, "pilot:B", response)
        self.assertFalse(engine.state.cards[card.object_id].face_down)
        bound.BoundEffectProgramRuntimeTests.replay(self, session, load=True)

    def test_disguise_interruption(self):
        self.interrupted("disguise")

    def test_manifest_interruption(self):
        self.interrupted("manifest")

    def test_owner_disclosure(self):
        session, card = self.prepare("disguise")
        with patch.object(session.engine, "_log") as log:
            with self.assertRaises(ValueError):
                reveal_face_down_results(session.engine, departing=["B", "B"])
            reveal_face_down_results(session.engine, departing=["A"])
            log.assert_not_called()
            reveal_face_down_results(session.engine, departing=["B"])
            log.assert_called_once()
            self.assertEqual(card.printed_name, log.call_args.args[3]["card"])
