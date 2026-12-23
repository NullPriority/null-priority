"""Physical, prospective and committed Omen faces share one selection rule."""

import scenario_protocol_fixture as scenario
from dataclasses import replace
import json
import unittest

import optional_result_followup_fixture as actions
import test_omen_resolution as omen_fixtures
from quorune.carddb_characteristics import public_object_rules_names, public_stack_rules_names
from quorune.cast_face_offers import OMEN_CONTEXT
from quorune.entry_designations import resolve_entry_card_name
from quorune.omen import omen_characteristic_face, omen_faces, omen_stack_context
from quorune.record import authoritative_state_hash
from quorune.rules.casting.face_queries import prospective_cast_card


class OmenFaceBoundaryTests(actions.OptionalResultFollowupFixture, unittest.TestCase):
    name = omen_fixtures.OmenRuntimeTests.name
    setUpClass = classmethod(omen_fixtures.OmenRuntimeTests.setUpClass.__func__)
    shuffle_counts = omen_fixtures.OmenRuntimeTests.shuffle_counts

    def prepare(self, session, **kwargs):
        session.state.config.semantic_policy = "trusted_only"
        super().prepare(session, **kwargs)

    def test_alternative_names_are_individually_choosable_in_both_resolvers(self):
        s = self.session(721510)
        engine = s.engine
        self.assertEqual(2, s.state.cast_face_offers_version)
        before = authoritative_state_hash(s.state)
        for value, name in (
            ("charring bite", "Charring Bite"),
            ("Twinmaw Stormbrood", "Twinmaw Stormbrood"),
        ):
            with self.subTest(name=name):
                self.assertEqual(name, resolve_entry_card_name(self.db, value, nonland=True))
                self.assertEqual(
                    {value.casefold(): name},
                    engine._semantic_choice_canonical_names(
                        {"card_name": value}, effect={"op": "choose_card_name"},
                    ),
                )
                with self.assertRaises(ValueError):
                    resolve_entry_card_name(self.db, value, nonland=False, land_only=True)
        for value in (self.name, "Charring", "Unknown Omen Name"):
            self.assertEqual({}, engine._semantic_choice_canonical_names({"card_name": value}))
        self.assertEqual(before, authoritative_state_hash(s.state))
        s.state.cast_face_offers_version = 1
        self.assertEqual(
            {"charring bite": "Charring Bite"},
            engine._semantic_choice_canonical_names({"card_name": "Charring Bite"}),
        )

    def test_stale_face_is_neither_a_cast_proposal_nor_a_spell(self):
        s = self.session(721511)
        card = self.add(s.engine, self.name, zone="hand")
        record = self.db.by_oracle_id(card.oracle_id)
        normal, alternative = omen_faces(record)
        self.assertEqual(("Twinmaw Stormbrood", "Charring Bite"), (normal["name"], alternative["name"]))
        self.assertIsNone(omen_faces(self.db.lookup("Grizzly Bears")))
        before = authoritative_state_hash(s.state)
        for zone in ("hand", "library", "graveyard", "exile", "battlefield", "command"):
            stale = replace(card, zone=zone, active_face="Charring Bite")
            with self.subTest(zone=zone):
                self.assertIs(normal, omen_characteristic_face(stale, record, cast_face_version=2))
                self.assertEqual({}, omen_stack_context(record, stale, cast_face_version=2))
                self.assertIsNone(omen_characteristic_face(stale, record, cast_face_version=1))
                self.assertEqual({}, omen_stack_context(record, stale, cast_face_version=1))
        prospective = prospective_cast_card(s.engine, card, "Charring Bite")
        self.assertIs(alternative, omen_characteristic_face(prospective, record, cast_face_version=2))
        self.assertEqual({}, omen_stack_context(record, prospective, cast_face_version=2))
        self.assertEqual("hand", card.zone)
        self.assertEqual(before, authoritative_state_hash(s.state))

    def test_single_card_produces_two_exclusive_cast_views_and_restores_normal_face(self):
        s = self.session(721512)
        card = self.add(s.engine, self.name, zone="hand", ref="private-omen-choice")
        target = self.add(s.engine, "Grizzly Bears", seat="C")
        scenario.prepare_checkpoint(self, s, card, mana={"C": 7, "W": 1, "R": 1})
        hand = s.state.players["A"].zones["hand"]
        size = len(hand)
        self.assertEqual(1, hand.count(card.object_id))
        counts = self.shuffle_counts(s)
        for other in "BCD":
            self.assertNotIn(card.ref, json.dumps(s.packet("pilot:" + other, full=True)))
        offers = s.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        faces = {a["face"]: a for a in offers if a.get("card") == card.ref and a.get("face")}
        self.assertEqual({"Twinmaw Stormbrood", "Charring Bite"}, set(faces))
        self.assertNotEqual(faces["Twinmaw Stormbrood"]["id"], faces["Charring Bite"]["id"])
        wrong = {"action_id": faces["Charring Bite"]["id"], "face": "Charring Bite",
                 "targets": [], "pay": "auto"}
        before = authoritative_state_hash(s.state)
        self.assertFalse(s.act("pilot:A", wrong).ok)
        self.assertEqual(before, authoritative_state_hash(s.state))
        self.cast_face(s, card, "Charring Bite", [target.ref])
        self.assertEqual(size - 1, len(s.state.players["A"].zones["hand"]))
        item = s.state.stack[-1]
        self.assertEqual(card.object_id, item.card_object_id)
        self.assertEqual("Charring Bite", item.context[OMEN_CONTEXT]["face"])
        s = self.replay(s, load=True)
        spell = s.state.cards[card.object_id]
        record = self.db.by_oracle_id(spell.oracle_id)
        data = s.engine._effective_card_data(spell)
        self.assertEqual(("Charring Bite",), public_stack_rules_names(spell, data, record))
        self.assertEqual(("Charring Bite", 2, "{1}{R}"),
                         (data["name"], data["mana_value"], data["mana_cost"]))
        self.assertEqual("Sorcery — Omen", data["type_line"])
        self.assertNotIn("Creature", data["type_line"])
        self.assertIsNone(data["power"])
        self.assertIsNone(data["toughness"])
        self.assertEqual(counts, self.shuffle_counts(s))
        self.settle(s)
        restored = s.state.cards[card.object_id]
        self.assertEqual("library", restored.zone)
        self.assertEqual(1, s.state.players["A"].zones["library"].count(card.object_id))
        self.assertNotIn(card.object_id, s.state.players["A"].zones["graveyard"])
        self.assertEqual({**counts, "A": counts["A"] + 1}, self.shuffle_counts(s))
        data = s.engine._effective_card_data(restored)
        self.assertEqual(("Twinmaw Stormbrood", "Creature — Dragon", 6),
                         (data["name"], data["type_line"], data["mana_value"]))
        self.assertEqual((), public_object_rules_names(restored, data, record))
        self.assertEqual(([], []), (restored.known_to, restored.revealed_to))
        self.replay(s, load=True)

    def test_copied_omen_has_its_own_face_and_does_not_consume_the_original(self):
        s = self.session(721513)
        card = self.add(s.engine, self.name, zone="hand")
        target = self.add(s.engine, "Grizzly Bears", seat="C")
        other = self.add(s.engine, "Grizzly Bears", seat="D", ref="other-bear")
        copier = self.add(s.engine, "Reverberate", seat="B", zone="hand")
        self.prepare(s, mana={"C": 1, "R": 1})
        s.state.players["B"].mana_pool["R"] = 2
        self.checkpoint(s)
        counts = self.shuffle_counts(s)
        self.cast_face(s, card, "Charring Bite", [target.ref])
        self.cast(s, "B", copier, [s.state.stack[-1].ref])
        self.assertEqual("semantic.choice", self.resolve(s).kind)
        result = s.act("pilot:B", {"action_id": "choose", "targets": [other.ref]})
        self.assertTrue(result.ok, result.summary)
        s = self.replay(s, load=True)
        original, copy = s.state.stack[-2:]
        self.assertEqual(("spell", "spell_copy"), (original.kind, copy.kind))
        self.assertNotEqual(original.card_object_id, copy.card_object_id)
        self.assertEqual(("A", "B"), (original.controller, copy.controller))
        for item in (original, copy):
            current = s.state.cards[item.card_object_id]
            data = s.engine._effective_card_data(current)
            self.assertEqual("Charring Bite", item.context[OMEN_CONTEXT]["face"])
            self.assertEqual(("Charring Bite", 2, "{1}{R}"),
                             (data["name"], data["mana_value"], data["mana_cost"]))
            self.assertIsNone(data["power"])
            self.assertIsNone(data["toughness"])
            self.assertEqual("Sorcery — Omen", data["type_line"])
        self.resolve_top(s)
        self.assertEqual("stack", s.state.cards[card.object_id].zone)
        self.assertNotIn(copy.card_object_id, s.state.players["B"].zones["library"])
        self.assertEqual({**counts, "B": counts["B"] + 1}, self.shuffle_counts(s))
        self.settle(s)
        self.assertEqual({**counts, "A": counts["A"] + 1, "B": counts["B"] + 1}, self.shuffle_counts(s))
        self.assertEqual("library", s.state.cards[card.object_id].zone)
        self.replay(s, load=True)

    def test_omen_identity_is_intrinsic_even_during_normal_cast_and_after_resolution(self):
        s = self.session(721514)
        card = self.add(s.engine, self.name, zone="hand")
        scenario.prepare_checkpoint(self, s, mana={"C": 7, "W": 1, "R": 1})
        counts = self.shuffle_counts(s)
        self.cast_face(s, card, "Twinmaw Stormbrood")
        self.assertNotIn(OMEN_CONTEXT, s.state.stack[-1].context)
        for zone in ("stack", "battlefield"):
            current = s.state.cards[card.object_id]
            self.assertEqual(zone, current.zone)
            data = s.engine._effective_card_data(current)
            self.assertEqual(("Twinmaw Stormbrood", "Creature — Dragon", 6),
                             (data["name"], data["type_line"], data["mana_value"]))
            normal, alternative = omen_faces(s.engine.card_record(current))
            self.assertEqual(("Twinmaw Stormbrood", "Charring Bite"), (normal["name"], alternative["name"]))
            self.assertEqual({}, omen_stack_context(s.engine.card_record(current), current, cast_face_version=2))
            if zone == "stack":
                self.settle(s)
        self.assertEqual(counts, self.shuffle_counts(s))
        self.replay(s, load=True)

    def test_non_omen_and_ambiguous_faces_do_not_get_a_lifecycle(self):
        record = self.db.lookup(self.name)
        normal, alternative = omen_faces(record)
        adventure = replace(record, faces=(normal, {**alternative, "type_line": "Instant — Adventure"}))
        self.assertIsNone(omen_faces(adventure))
        for faces in (
            (alternative,),
            (normal, alternative, {**normal, "name": "Spare"}),
            (normal, {**alternative, "name": normal["name"]}),
            (normal, {**alternative, "type_line": "Creature — Omen"}),
            ({**normal, "type_line": "Instant — Omen"}, alternative),
        ):
            with self.subTest(faces=faces), self.assertRaises(ValueError):
                omen_faces(replace(record, faces=faces))

    def test_only_the_announced_omen_face_can_meet_a_selective_permission(self):
        from alternate_characteristic_permission import assert_exclusive_permission

        s = self.session(721516)
        card = self.add(s.engine, self.name, zone="exile")
        self.add(s.engine, "Grizzly Bears", seat="C")
        self.prepare(s, mana={"R": 1, "W": 1, "C": 7})
        assert_exclusive_permission(self, s.engine, card, (
            ({"face": "Twinmaw Stormbrood"},
             ("Twinmaw Stormbrood", "{5}{W}", "5", "4")),
            ({"face": "Charring Bite"}, ("Charring Bite", "{1}{R}", None, None)),
        ))
