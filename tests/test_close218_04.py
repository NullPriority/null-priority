"""November composition, turn-ending and section membership witnesses."""

import unittest

import test_ending_turn_effects as ending
import test_meld_pair as meld
import test_permanent_composition as composition
from inherited_composition_fixture import InheritedNativeFixture
from quorune.composition_face_changes import prepare_composition_transform_instruction
from quorune.errors import GameRuleError
from quorune.record import authoritative_state_hash
from quorune.rules.composition_faces import physical_card_transform_faces
from quorune.zone_transitions import ZoneTransitionOwner


class HanweirBoundaryTests(InheritedNativeFixture, unittest.TestCase):
    start = meld.MeldPairTests.start
    offers = meld.MeldPairTests.offers
    activate_meld = meld.MeldPairTests.activate_meld
    _resolved_pair = meld.MeldPairTests._resolved_pair

    @classmethod
    def setUpClass(cls):
        meld.MeldPairTests.setUpClass.__func__(cls)

    def test_front_values_and_combined_face_have_no_transform_destination(self):
        game = self.session(2180401)
        engine = game.engine
        source = self.add(engine, meld.SOURCE)
        partner = self.add(engine, meld.PARTNER)
        self.start(game, source, partner)
        for card, name, kind, value in (
            (source, meld.SOURCE, "Land", 0),
            (partner, meld.PARTNER, "Creature", 3),
        ):
            data = engine._effective_card_data(card)
            self.assertEqual((name, value), (data["name"], data["mana_value"]))
            self.assertIn(kind, data["type_line"])
            self.assertEqual("meld", engine.card_record(card).layout)
            self.assertIsNone(physical_card_transform_faces(engine, card, engine.card_record(card)))
        self.activate_meld(game, source)
        self.assertIsNone(self.resolve(game))
        game = self.replay(game, load=True)
        combined = game.state.cards[source.object_id]
        before = authoritative_state_hash(game.state)
        self.assertIsNone(prepare_composition_transform_instruction(
            game.engine, combined, expected_transform_count=combined.transform_count,
            day_night_instruction=False,
        ))
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.assertEqual(meld.RESULT, game.engine._effective_card_data(combined)["name"])

    def test_owner_orders_graveyard_and_library_but_exiler_controls_timestamps(self):
        for index, zone in enumerate(("graveyard", "library", "exile")):
            for reverse in (False, True):
                with self.subTest(zone=zone, reverse=reverse):
                    game, front, other, _, _ = self._resolved_pair(2180410 + 2 * index + reverse)
                    owner = ZoneTransitionOwner(game.engine)
                    order = [front.object_id, other.object_id]
                    if reverse:
                        order.reverse()
                    options = dict(actor="B", physical_order=order, reason="Hanweir split")
                    if zone == "library":
                        options["position"] = "bottom"
                    right, wrong = ("B", "A") if zone == "exile" else ("A", "B")
                    before = authoritative_state_hash(game.state)
                    with self.assertRaises(GameRuleError):
                        owner.depart_composition(front.object_id, zone, chooser=wrong, **options)
                    self.assertEqual(before, authoritative_state_hash(game.state))
                    owner.depart_composition(front.object_id, zone, chooser=right, **options)
                    first, second = (game.state.cards[key] for key in order)
                    self.assertEqual((zone, zone), (first.zone, second.zone))
                    if zone == "exile":
                        self.assertLess(first.zone_timestamp, second.zone_timestamp)
                    elif zone == "graveyard":
                        self.assertEqual(order, game.state.players["A"].zones[zone][-2:])
                    else:
                        self.assertEqual(order, game.state.players["A"].zones[zone][:2])
                        view = game.packet("pilot:B", full=True)["state"]
                        for ref in (front.ref, other.ref):
                            self.assertNotIn(ref, str(view))
                        event = next(e for e in reversed(game.state.events)
                                     if e.code == "composition.departure")
                        self.assertTrue({"objects", "order"}.isdisjoint(event.details))


class BuriedFaceTests(unittest.TestCase):
    register_fixture_cards_on_add = True

    @classmethod
    def setUpClass(cls):
        composition.CompositionCaptureNativeTests.setUpClass.__func__(cls)
        cls.addClassCleanup(cls.temp.cleanup)
        cls.addClassCleanup(cls.db.close)

    def test_buried_double_faces_protect_ordinary_top_and_copiable_values(self):
        from test_bound_effect_programs import BoundEffectProgramRuntimeTests as H

        game, root, _ = composition.CompositionCaptureNativeTests.physical_face_fixture(self)
        engine = game.engine
        owner = ZoneTransitionOwner(engine)
        self.assertEqual("Ornithopter", engine._effective_card_data(root)["name"])
        before = authoritative_state_hash(game.state)
        values = engine._copyable_characteristics(root)
        self.assertFalse(owner.turn_face_down(root))
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.assertEqual(values, engine._copyable_characteristics(root))
        ordinary = H.add(self, engine, "Ornithopter", ref="UNMERGED_CONTROL")
        self.assertTrue(owner.turn_face_down(ordinary))
        self.assertTrue(ordinary.face_down)


class EndStepBoundaryTests(InheritedNativeFixture, unittest.TestCase):
    time_stop_setup = ending.EndingTurnEffectTests.time_stop_setup
    assert_new_program = ending.EndingTurnEffectTests.assert_new_program
    open_time_stop_priority = ending.EndingTurnEffectTests.open_time_stop_priority
    assert_cleanup_was_next = ending.EndingTurnEffectTests.assert_cleanup_was_next
    use_database = classmethod(ending.EndingTurnEffectTests.use_database.__func__)

    @classmethod
    def setUpClass(cls):
        ending.EndingTurnEffectTests.setUpClass.__func__(cls)

    def test_time_stop_skips_the_active_monarch_draw(self):
        game, stop = self.time_stop_setup(2180440)
        game.engine.become_monarch("A", reason="end step witness")
        commander = next(c for c in game.state.cards.values()
                         if c.zone == "command" and c.is_commander and c.owner == "A")
        self.open_time_stop_priority(game)
        self.cast(game, "A", commander)
        turn = game.state.turn_sequence
        library = list(game.state.players["A"].zones["library"])
        self.cast(game, "B", stop)
        self.resolve_top(game)
        self.assertEqual("state.commander_zone", game.state.pending_decision.kind)
        self.assertIsNone(game.state.priority_player)
        self.assertFalse(game.state.stack)
        self.assertEqual("precombat_main", game.state.phase)
        game = self.replay(game, load=True)
        moved = game.act("pilot:A", {"action_id": "command", "choice": "command"})
        self.assertTrue(moved.ok, moved.summary)
        self.assert_cleanup_was_next(game, turn)
        self.assertEqual("cleanup.discard", game.state.pending_decision.kind)
        self.assertIsNone(game.state.priority_player)
        self.assertEqual("A", game.state.monarch)
        self.assertEqual(library, game.state.players["A"].zones["library"])
        self.assertEqual("exile", game.state.cards[stop.object_id].zone)
        self.replay(game, load=True)


class SectionMembershipTests(unittest.TestCase):
    def test_pinned_composition_emperor_and_draft_membership(self):
        import hashlib
        import json
        from common import ROOT
        from test_rules_corpus import RulesCorpusTests

        records = json.loads((ROOT / "rules/rule-index.json").read_bytes())["rules"]
        for section, title, count, line in (
            ("731", "Merging with Permanents", 3, 6368),
            ("809", "Emperor Variant", 7, 6743),
            ("905", "Conspiracy Draft", 6, 7117),
        ):
            with self.subTest(section=section):
                record, = (r for r in records if r["rule_id"] == section)
                self.assertEqual(title, record["heading"])
                self.assertEqual({"id": section, "title": title}, record["section"])
                members = [f"{section}.{n}" for n in range(1, count + 1)]
                RulesCorpusTests._check_pinned_parent(
                    self, section, None, members, line, len(title),
                    hashlib.sha256(title.encode("utf-8")).hexdigest(),
                )
