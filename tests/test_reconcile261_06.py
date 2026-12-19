from contextlib import contextmanager
from dataclasses import replace
from unittest import TestCase

import test_copy_objects as copies
import test_preparation as preparation
from quorune.object_query import (
    ObjectDescription, ObjectDomain, ObjectQuerySpec, object_matches_query,
)


@contextmanager
def runtime(case):
    # Reuse the production-constructor fixtures without collecting their tests again.
    case.setUpClass()
    try:
        yield case()
    finally:
        case.tearDownClass()


class EffectiveTypeTests(TestCase):
    def check_projection(self, engine, obj, kind, expected, wrong):
        row = engine._public_object_query_result(obj)
        self.assertEqual(kind, row.object_kind)
        self.assertEqual(expected, row.types)
        self.assertEqual(kind == "card", row.physical_card)
        self.assertEqual(kind == "token", row.token)
        spec = ObjectQuerySpec(zones=(obj.zone,), types_all=expected)
        self.assertTrue(object_matches_query(row, ObjectDescription(spec)))
        self.assertFalse(object_matches_query(row, replace(spec, types_all=(wrong,))))
        card = ObjectDescription(spec, ObjectDomain.CARD)
        self.assertEqual(kind == "card", object_matches_query(row, card))
        hidden = replace(row, known_to_actor=False)
        self.assertFalse(object_matches_query(hidden, ObjectDescription(spec)))
        self.assertEqual(row, engine._public_object_query_result(obj))

    def test_token_and_card_copy(self):
        with runtime(copies.CopyObjectLifecycleTests) as fixture:
            engine = fixture.make_session(70703).engine
            source = fixture.card(engine, "A", "Sol Ring")
            printed = fixture.db.lookup("Sol Ring")
            self.assertTrue(printed.has_type("Artifact"))
            self.assertFalse(printed.has_type("Art"))
            physical = sum(c.is_card_object for c in engine.state.cards.values())
            with engine.transaction():
                ref, = engine.create_token("A", name="Servo", characteristics={
                    "type_line": "Token Artifact Creature — Servo",
                    "power": "1", "toughness": "1", "colors": [], "keywords": [],
                })
            token = engine._resolve_object("A", ref)
            copy = engine.create_card_copy("A", source.ref, zone="battlefield")
            self.check_projection(engine, token, "token", ("artifact", "creature"), "servo")
            self.check_projection(engine, copy, "card_copy", ("artifact",), "creature")
            self.assertEqual(physical, sum(c.is_card_object for c in engine.state.cards.values()))

    def test_spell_copy(self):
        with runtime(copies.CopyObjectLifecycleTests) as fixture:
            engine = fixture.make_session(70701).engine
            original = fixture.put_spell_on_stack(engine, "A", "Chaos Warp", ref="S-copy-source")
            copied = fixture.copy_spell(engine, original)
            for item, kind in ((original, "card"), (copied, "spell_copy")):
                obj = engine.state.cards[item.card_object_id]
                self.check_projection(engine, obj, kind, ("instant",), "sorcery")

    def test_prepared_copy_uses_inset_type_after_replay(self):
        with runtime(preparation.PreparationRuntimeTests) as fixture:
            session = fixture.session(723_303_255)
            source = fixture.cast_prepared_creature(
                session, "Adventurous Eater", mana={"B": 1, "C": 2},
            )
            copy = fixture.prepare_copy(session, source)
            self.check_projection(session.engine, source, "card", ("creature",), "sorcery")
            self.check_projection(session.engine, copy, "card_copy", ("sorcery",), "creature")
            restored = fixture.replay(session, load=True)
            self.check_projection(
                restored.engine, restored.state.cards[copy.object_id],
                "card_copy", ("sorcery",), "creature",
            )
