"""CR 702.37 and 702.168 share cast and reveal boundaries."""

import json
import unittest
from unittest.mock import patch

import test_bound_effect_programs as bound
import test_morph_rules as fixture
from quorune.errors import GameRuleError
from quorune.face_down_copy import current_face_down_copy_values
from quorune.impulse_access import grant_linked_normal_play
from quorune.manifest import CLOAK_MARKER
from quorune.morph import MORPH_FACE_DOWN_ANNOTATION, MORPH_METHOD_ANNOTATION
from quorune.object_predicate import ObjectQuerySpec
from quorune.record import authoritative_state_hash, checkpoint_envelope
from quorune.rules.casting.proposal import build_cast_offer
from quorune.rules.morph_actions import build_turn_face_up_offer, commit_turn_face_up
from quorune.semantic_runtime import static_cast_rules as static


_METHODS = (("disguise", "Defenestrated Phantom"), ("morph", "Lumithread Field"))


class ConcealedCastTests(unittest.TestCase):
    setUpClass = classmethod(fixture.FixedManaMorphRuntimeTests.setUpClass.__func__)
    tearDownClass = classmethod(fixture.FixedManaMorphRuntimeTests.tearDownClass.__func__)
    session = fixture.FixedManaMorphRuntimeTests.session
    add_card = fixture.FixedManaMorphRuntimeTests.add_card
    prepare_priority = staticmethod(fixture.FixedManaMorphRuntimeTests.prepare_priority)
    resolve_spell_with_passes = staticmethod(fixture.FixedManaMorphRuntimeTests.resolve_spell_with_passes)
    cast_face_down = fixture.FixedManaMorphRuntimeTests.cast_face_down
    replay = bound.BoundEffectProgramRuntimeTests.replay

    def test_exile_needs_permission_then_preserves_public_values_through_entry(self):
        for method, name in _METHODS:
            with self.subTest(method=method):
                session = self.session(2480701)
                engine = session.engine
                denied = self.add_card(session, name=name, ref="NO-GRANT", zone="exile")
                card = self.add_card(session, name=name, ref="PERMITTED", zone="exile")
                grant_linked_normal_play(engine, card=card, actor="B")
                engine.state.players["B"].mana_pool.update({"C": 3})
                self.prepare_priority(session)
                session.initial_checkpoint = checkpoint_envelope(engine.state)
                session.commands.clear()
                session.decisions.clear()
                actions = {row["id"]: row for row in engine._priority_action_hints("B")["actions"]}
                self.assertNotIn(f"cast-{method}:{denied.ref}", actions)
                self.assertEqual("zone_permission", build_cast_offer(
                    engine, "B", denied, cast_method=method,
                ).reason)
                action = actions[f"cast-{method}:{card.ref}"]
                self.assertEqual("{3}", action["cost"])
                result = session.act("pilot:B", {"action_id": action["id"], "pay": "auto"})
                self.assertTrue(result.ok, result.summary)
                self.assertEqual(0, engine.state.players["B"].mana_pool.get("C", 0))
                snapshots = []
                for zone in ("stack", "battlefield"):
                    if zone == "battlefield":
                        self.resolve_spell_with_passes(session, card)
                    self.assertEqual(zone, card.zone)
                    self.assertTrue(card.face_down)
                    values = current_face_down_copy_values(engine, card)
                    self.assertIsNotNone(values)
                    self.assertEqual(("", "", 0, "Creature", 2, 2), (
                        values["name"], values["mana_cost"], values["mana_value"],
                        values["type_line"], int(values["power"]), int(values["toughness"]),
                    ))
                    self.assertNotIn(name, json.dumps(values))
                    self.assertEqual([], card.annotations[MORPH_FACE_DOWN_ANNOTATION]["subtypes"])
                    self.assertEqual(["Ward {2}"] if method == "disguise" else [],
                                     card.annotations[MORPH_FACE_DOWN_ANNOTATION]["abilities"])
                    snapshots.append(values)
                self.assertEqual(*snapshots)
                self.replay(session)

    def test_anonymous_name_and_creature_type_control_prohibitions(self):
        for method, name in _METHODS:
            with self.subTest(method=method):
                session = self.session(2480702)
                engine = session.engine
                card = self.add_card(session, name=name, ref="CAST")
                engine.state.players["B"].mana_pool.update({"C": 10, "W": 2})
                self.prepare_priority(session)
                for named, query, blocked in (
                    (True, ObjectQuerySpec(excluded_types=("land",)), False),
                    (False, ObjectQuerySpec(types_all=("creature",)), True),
                    (False, ObjectQuerySpec(excluded_types=("creature",)), False),
                ):
                    restriction = static.StaticCastRule(
                        kind=static.StaticCastRuleKind.CAST_PROHIBITION,
                        player_scope=static.StaticCastPlayerScope.ALL_PLAYERS,
                        spell_queries=(query,), condition=static.StaticCastCondition.ALWAYS,
                        origin_zones=(), maximum_per_turn=None, chosen_name=named,
                        affects_abilities=False, required_enchant_spec=None,
                        source_ref="RULE", source_logical_object_id="rule:1",
                        source_controller="A", source_tapped=False,
                        source_chosen_name=name.casefold(), source_attached_player=None,
                    )
                    with patch.object(static, "active_static_cast_rules", return_value=(restriction,)):
                        if named:
                            self.assertEqual("static_cast_prohibition", build_cast_offer(
                                engine, "B", card,
                            ).reason)
                        offer = build_cast_offer(engine, "B", card, cast_method=method)
                        if blocked:
                            self.assertEqual("static_cast_prohibition", offer.reason)
                        else:
                            self.assertEqual("payable", offer.status, offer.reason)

    def test_malformed_or_wrong_method_cannot_pay_or_reveal(self):
        session = self.session(2480703)
        engine = session.engine
        card = self.add_card(session, name="Defenestrated Phantom", ref="HIDDEN")
        engine.state.players["B"].mana_pool.update({"C": 7, "W": 1})
        self.prepare_priority(session)
        session.initial_checkpoint = checkpoint_envelope(engine.state)
        session.commands.clear()
        session.decisions.clear()
        self.cast_face_down(session, card, method="disguise")
        incarnation = card.logical_object_id
        marker = card.annotations[MORPH_METHOD_ANNOTATION]
        mask = card.annotations[MORPH_FACE_DOWN_ANNOTATION]
        for record, key, invalid in ((marker, "schema_version", True), (mask, "mana_value", False)):
            original = record[key]
            record[key] = invalid
            try:
                self.assertIsNone(build_turn_face_up_offer(engine, "B", card))
                with self.assertRaises(GameRuleError):
                    current_face_down_copy_values(engine, card)
            finally:
                record[key] = original

        card.annotations[CLOAK_MARKER] = {"schema_version": 1}
        try:
            self.assertIsNone(build_turn_face_up_offer(engine, "B", card, method="disguise"))
            with self.assertRaises(GameRuleError):
                current_face_down_copy_values(engine, card)
        finally:
            del card.annotations[CLOAK_MARKER]

        pool = engine.state.players["B"].mana_pool
        white = pool["W"]
        pool["W"] = 0
        try:
            before = authoritative_state_hash(engine.state)
            with self.assertRaises(GameRuleError):
                commit_turn_face_up(engine, seat="B", response={"card": card.ref, "pay": "auto"})
            self.assertEqual(before, authoritative_state_hash(engine.state))
        finally:
            pool["W"] = white
        offer = build_turn_face_up_offer(engine, "B", card)
        self.assertIsNotNone(offer)
        for invalid in ({"method": "morph"}, {"x": 0}, {"x_value": 4}):
            before = authoritative_state_hash(engine.state)
            with self.assertRaises(GameRuleError):
                commit_turn_face_up(engine, seat="B", response={
                    "card": card.ref, "pay": "auto", **invalid,
                })
            self.assertEqual(before, authoritative_state_hash(engine.state))
        for seat in "ACD":
            self.assertNotIn(card.printed_name, json.dumps(session.packet(f"pilot:{seat}", full=True)))
        result = session.act("pilot:B", {"action_id": offer.action_id, "pay": "auto"})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual(incarnation, card.logical_object_id)
        self.assertFalse(card.face_down)
        self.assertFalse(engine.state.stack)
        self.assertEqual("B", engine.state.priority_player)
        self.assertEqual(0, sum(engine.state.players["B"].mana_pool.values()))
        resumed = self.replay(session, load=True)
        for seat in "ABCD":
            self.assertIn(card.printed_name, json.dumps(resumed.packet(f"pilot:{seat}", full=True)))
