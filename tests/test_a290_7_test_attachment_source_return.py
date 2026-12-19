from dataclasses import replace
import unittest
from quorune.attachment_source_return_model import AttachmentSourceReturnSpec, AttachmentDepartureSource, OPERATION
from test_attachment_source_return import AttachmentSourceReturnFixture


class AttachmentSourceReturnNativeTests(AttachmentSourceReturnFixture, unittest.TestCase):

    def test_bound_attachment_move_uses_first_incarnation_and_resolving_controller(self):
        from types import SimpleNamespace
        from unittest.mock import patch
        from quorune.attachment_source_return import (
            apply_attachment_source_return, attachment_source_return_context, bind_attachment_source_return,
        )
        from quorune.errors import GameRuleError
        from quorune.record import authoritative_state_hash

        engine = self.session(7121120).engine
        source = self.add(engine, "Skin Invasion", zone="battlefield", seat="B", ref="binding")
        source.active_face = "Skin Invasion"
        spec = AttachmentSourceReturnSpec("any", "immediate", True)
        captured = attachment_source_return_context(source, SimpleNamespace(effects=[spec.effect()]))
        item = SimpleNamespace(source_object_id=source.object_id,
                               context={**captured, "source_logical_object_id": source.logical_object_id})
        effect = bind_attachment_source_return(spec.effect(), item)
        engine.move_card(source.object_id, "graveyard", log=False)
        before = authoritative_state_hash(engine.state)
        original = engine.card_record
        record = original(source)
        front, back = record.faces

        def resolve(actor):
            return apply_attachment_source_return(engine, effect, actor=actor, operation=OPERATION, reason="Return")

        for kind in ("Instant", "Sorcery"):
            def read(value):
                result = original(value)
                if result is not None and result.oracle_id == record.oracle_id:
                    return replace(result, faces=(front, dict(back, type_line=kind)))
                return result

            with self.subTest(kind=kind), patch.object(engine, "card_record", side_effect=read):
                with self.assertRaises(GameRuleError):
                    resolve("absent")
                self.assertIsNone(resolve("A"))
                self.assertEqual(before, authoritative_state_hash(engine.state))

        self.assertEqual(source.ref, resolve("A"))
        self.assertEqual(("battlefield", "Skin Shedder", "B", "A", None),
                         (source.zone, source.active_face, source.owner, source.controller, source.attached_to))
        engine.move_card(source.object_id, "graveyard", log=False)
        stale = authoritative_state_hash(engine.state)
        self.assertIsNone(resolve("A"))
        self.assertEqual(stale, authoritative_state_hash(engine.state))


class AttachmentSourceReturnOwnerTests(unittest.TestCase):

    def link(self):
        return AttachmentDepartureSource('aura-id', 'Aura1', 'opaque-battlefield-incarnation', 4, 'B')

    def card(self, **changes):
        from types import SimpleNamespace
        return SimpleNamespace(**{'object_id': 'aura-id', 'ref': 'Aura1', 'owner': 'B',
            'zone': 'graveyard', 'zone_change_counter': 5, 'phased_out': False,
            'object_kind': 'card', **changes})

    def test_bound_transformed_attachment_requires_a_permanent_back_face(self):
        from types import SimpleNamespace
        from unittest.mock import Mock
        from quorune.attachment_source_return import (
            apply_attachment_source_return, attachment_source_return_context, bind_attachment_source_return,
        )

        spec = AttachmentSourceReturnSpec("any", "immediate", True)
        source = self.card(zone="battlefield", zone_change_counter=4,
                           logical_object_id=self.link().logical_object_id)
        captured = attachment_source_return_context(source, SimpleNamespace(effects=[spec.effect()]))
        item = SimpleNamespace(source_object_id=source.object_id,
                               context={**captured, "source_logical_object_id": source.logical_object_id})
        source.zone, source.zone_change_counter, source.logical_object_id = "graveyard", 5, "graveyard@5"
        effect = bind_attachment_source_return(spec.effect(), item)
        host = SimpleNamespace(active_seats=("A", "B"), state=SimpleNamespace(cards={source.object_id: source}),
                               move_card=Mock(return_value=SimpleNamespace(zone="battlefield", ref=source.ref)))
        for kind in ("Instant", "Sorcery", "Creature"):
            with self.subTest(kind=kind):
                record = SimpleNamespace(layout="modal_dfc", faces=(
                    {"name": "Binding", "type_line": "Enchantment — Aura"},
                    {"name": "Other face", "type_line": kind},
                ))
                host.card_record = Mock(return_value=record)
                result = apply_attachment_source_return(host, effect, actor="A", operation=OPERATION, reason="Return")
                if kind == "Creature":
                    self.assertEqual(source.ref, result)
                    host.move_card.assert_called_once_with(
                        source.object_id, "battlefield", controller="A", putting_player="A", enter_face="Other face",
                        reason="Return", semantic_events=True, aura_target_ref=None, replacement_selections=(),
                    )
                else:
                    self.assertIsNone(result)
                    host.move_card.assert_not_called()
                    self.assertEqual(("graveyard", 5, "graveyard@5"),
                                     (source.zone, source.zone_change_counter, source.logical_object_id))
