import unittest
from types import SimpleNamespace

import test_aura_targeting_entry as entry
from quorune import state_based_actions as sba
from quorune.attachments import attach_objects, attach_to_player
from quorune.model import CardInstance, PlayerState
from quorune.rules.enchanted_player_graveyard_mill import _attachment_receipt
from quorune.rules.trigger_condition_values import _source_attachment_condition_actual
from quorune.state_based_execution import (
    commit_state_based_zone_and_attachment_changes, prepare_state_based_execution,
)


class AttachmentReads(unittest.TestCase):
    def test_non_aura_trigger_and_receipt(self):
        source = CardInstance("s", "S", "s", "Tool", "A", "A", "battlefield")
        target = CardInstance("t", "T", "t", "Host", "B", "B", "battlefield")
        cards = {"s": source, "t": target}
        players = {seat: PlayerState(seat, seat) for seat in "ABC"}
        state = SimpleNamespace(cards=cards, players=players)
        host = SimpleNamespace(state=state)

        def reads():
            return tuple(_source_attachment_condition_actual(host, field, {}, source)
                         for field in ("source_attachment_target_ref", "source_attached_player")
                         ) + (_attachment_receipt(state, source)["player"],)

        attach_to_player(cards, players, source, "C", source_timestamp=5)
        self.assertEqual((None, "C", "C"), reads())
        target.attachments.append("s")
        self.assertEqual((None, None, None), reads())
        self.assertEqual(["s"], target.attachments)
        target.attachments.clear()
        attach_objects(cards, source, target, players=players, source_timestamp=6)
        self.assertEqual(("T", None, None), reads())
        players["B"].attachments.append("s")
        self.assertEqual((None, None, None), reads())
        self.assertEqual((6, "t", ["s"]), (source.zone_timestamp, source.attached_to, target.attachments))


class AttachmentEngine(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        fixture = entry.AuraTargetingEntryEngineTests
        fixture.setUpClass()
        cls.addClassCleanup(fixture.tearDownClass)
        cls.cards = fixture()

    def test_retention_and_battle_detach(self):
        for kind in ("equipment", "fortification"):
            engine = self.cards.make_session().engine

            def token(name, line):
                ref, = engine.create_token("A", name=name, characteristics={
                    "type_line": "Token " + line, "power": "2", "toughness": "2"})
                return engine._resolve_object("A", ref)

            source = token("Bridge", "Artifact — " + kind.title())
            target = token("Grove", "Land Creature")
            engine.apply_effect({"op": "attach", "source": source.ref, "target": target.ref}, actor="A")
            self.assertTrue(engine._attachment_is_legal(source, subtypes={kind}))
            extra = engine.state.players["B"].attachments
            extra.append(source.object_id)
            self.assertFalse(engine._attachment_is_legal(source, subtypes={kind}))
            extra.remove(source.object_id)
            self.assertTrue(engine._attachment_is_legal(source, subtypes={kind}))

            # Project a type change alone. The stale positive verdict cannot save a battle.
            rows = (sba.PermanentSnapshot(
                source.object_id, card_types=frozenset({"artifact", "battle"}),
                subtypes=frozenset({kind}), attached_to=target.object_id,
                attachment_legal=True, defense=3,
            ), sba.PermanentSnapshot(target.object_id, card_types=frozenset({"creature", "land"}),
                                     toughness=2))
            batch = sba.evaluate_permanent_state_based_actions(rows)
            self.assertEqual((source.object_id,), batch.detach)
            if sba._quorune_rules_native is not None:
                self.assertEqual(batch, sba._native_state_based_batch(rows, ()))
            plan = prepare_state_based_execution(engine, batch)
            commit_state_based_zone_and_attachment_changes(engine, plan, batch.detach)
            self.assertIsNone(source.attached_to)
            self.assertNotIn(source.object_id, target.attachments)
