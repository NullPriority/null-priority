"""CR 302.4c, 306.5/5a/5c/9 and 310.4a at the live characteristic boundary."""
from dataclasses import replace
import unittest
from unittest.mock import patch

from common import change_permanent_counter, find_fixture_card, keep_all, load_assets, make_session
from quorune import state_based_actions
from quorune.continuous_effect_model import (
    ContinuousEffect, ContinuousEffectDuration, ContinuousEffectOrigin,
    ContinuousObjectIdentity, ContinuousOperation, Layer,
)
from quorune.continuous_effect_state import commit_continuous_effect, expire_end_of_turn_continuous_effects
from quorune.model import CardInstance, StackItem
from quorune.object_predicate import ObjectQuerySpec
from quorune.projection import StateProjector
from quorune.record import authoritative_state_hash
from quorune.state_based_execution import (
    commit_state_based_zone_and_attachment_changes, permanent_sba_snapshots, prepare_state_based_pass,
)


class LiveCharacteristicTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db, cls.mishra, cls.zimone = load_assets()
        cls.prepared = {}

    @classmethod
    def tearDownClass(cls):
        cls.db.close()

    def setUp(self):
        session = make_session(
            self.db, self.mishra, self.zimone, players=4, seed=30204,
            prepared_rules_by_players=self.prepared,
        )
        keep_all(session)
        self.engine = session.engine
        self.engine.permissions.invalidate_current()
        self.engine.state.pending_decision = None
        self.engine.state.priority_player = None

    def token(self, type_line, **fields):
        ref, = self.engine.create_token(
            "A", name="Characteristic witness", characteristics={"type_line": type_line, **fields},
        )
        return next(card for card in self.engine.state.cards.values() if card.ref == ref)

    def test_printed_pair_is_restored_after_modifier_expires(self):
        engine = self.engine
        card = self.token("Token Creature — Elf", power="2", toughness="3")

        def stats():
            data = engine._effective_card_data(card)
            return data["power"], data["toughness"]

        self.assertEqual(("2", "3"), stats())
        effect = ContinuousEffect(
            effect_id="modifier", source_id=card.object_id, layer=Layer.POWER_TOUGHNESS,
            sublayer="7c", timestamp=engine._next_zone_timestamp(),
            operations=(ContinuousOperation("modify_power_toughness", [1, 0]),),
            origin=ContinuousEffectOrigin.RESOLUTION, duration=ContinuousEffectDuration.UNTIL_END_OF_TURN,
            applies=ObjectQuerySpec(zones=("battlefield",)),
            locked_objects=(ContinuousObjectIdentity(card.object_id, card.logical_object_id),),
        )
        commit_continuous_effect(engine.state, effect)
        self.assertEqual(("3", "3"), stats())
        self.assertEqual("2", engine._effective_card_data(card, maximum_layer=Layer.COPY)["power"])
        self.assertEqual(1, expire_end_of_turn_continuous_effects(engine.state))
        self.assertEqual(("2", "3"), stats())

    def test_loyalty_tracks_counters_without_overwriting_copiable_print(self):
        engine = self.engine
        walker = self.token("Token Planeswalker", loyalty="5")
        self.assertEqual(5, walker.counters["loyalty"])
        change_permanent_counter(engine, walker, "loyalty", -2)
        before = authoritative_state_hash(engine.state)
        self.assertEqual("3", engine._effective_card_data(walker)["loyalty"])
        self.assertEqual("5", engine._effective_card_data(walker, maximum_layer=Layer.COPY)["loyalty"])
        self.assertEqual("5", engine._effective_card_data(walker, printed_entry_characteristics=True)["loyalty"])
        self.assertEqual(3, next(row["loyalty"] for row in engine._attackable_planeswalkers("B")
                                 if row["id"] == walker.ref))
        self.assertEqual(3, next(row.loyalty for row in permanent_sba_snapshots(engine)
                                 if row.object_id == walker.object_id))
        self.assertEqual(before, authoritative_state_hash(engine.state))
        # Round-trip the serialized object, including its counters.
        restored = CardInstance.from_dict(walker.to_dict())
        self.assertEqual("3", engine._effective_card_data(restored)["loyalty"])
        engine.move_card(walker.object_id, "graveyard", semantic_events=False, log=False)
        self.assertEqual("5", engine._effective_card_data(walker)["loyalty"])

    def test_loyalty_requires_current_type_and_does_not_destroy_counters(self):
        engine = self.engine
        card = self.token("Token Planeswalker", loyalty="4")
        card.annotations["copy_overrides"] = {"type_line": "Artifact"}
        self.assertIsNone(engine._effective_card_data(card).get("loyalty"))
        self.assertEqual(4, card.counters["loyalty"])
        del card.annotations["copy_overrides"]
        self.assertEqual("4", engine._effective_card_data(card)["loyalty"])
        change_permanent_counter(engine, card, "loyalty", -1)
        engine.move_card(card.object_id, "graveyard", semantic_events=False, log=False)
        self.assertEqual("4", engine._effective_card_data(card)["loyalty"])

    def test_stolen_permanent_gaining_walker_type_without_counters_dies(self):
        engine = self.engine
        card = find_fixture_card(engine, "A", "Sol Ring")
        engine.move_card(card.object_id, "battlefield", controller="C", log=False, semantic_events=False)
        card.annotations["continuous_add_types"] = ["Planeswalker"]
        self.assertNotIn("loyalty", card.counters)
        self.assertNotIn("loyalty_initialized", card.annotations)
        self.assertEqual("0", engine._effective_card_data(card)["loyalty"])
        snapshots = permanent_sba_snapshots(engine)
        actual = state_based_actions.evaluate_state_based_actions(permanents=snapshots, objects=[])
        with patch.object(state_based_actions, "_quorune_rules_native", None):
            reference = state_based_actions.evaluate_state_based_actions(permanents=snapshots, objects=[])
        self.assertEqual(actual, reference)
        self.assertEqual((card.object_id,), actual.put_in_graveyard)
        card.counters["loyalty"] = 1
        self.assertNotIn(card.object_id, prepare_state_based_pass(engine)[0].put_in_graveyard)
        del card.counters["loyalty"]
        batch, plan = prepare_state_based_pass(engine)
        self.assertIsNone(engine.state.priority_player)
        self.assertEqual((card.object_id,), batch.put_in_graveyard)
        commit_state_based_zone_and_attachment_changes(engine, plan, batch.detach)
        self.assertEqual("graveyard", card.zone)
        for seat, player in engine.state.players.items():
            self.assertEqual(int(seat == "A"), player.zones["graveyard"].count(card.object_id))
            self.assertNotIn(card.object_id, player.zones["battlefield"])

    def test_loyalty_and_defense_are_independent_on_a_dual_type_object(self):
        engine = self.engine
        card = self.token("Token Planeswalker", loyalty="4")
        card.counters["defense"] = 2
        self.assertIsNone(engine._effective_card_data(card).get("defense"))
        card.annotations["continuous_add_types"] = ["Battle"]
        for attempt in range(2):
            with self.subTest(attempt=attempt):
                data = engine._effective_card_data(card)
                self.assertEqual(("4", "2"), (data["loyalty"], data["defense"]))
                row = next(row for row in permanent_sba_snapshots(engine) if row.object_id == card.object_id)
                self.assertEqual((4, 2), (row.loyalty, row.defense))
        del card.annotations["continuous_add_types"]
        self.assertIsNone(engine._effective_card_data(card).get("defense"))
        self.assertEqual(2, card.counters["defense"])

    def test_bestow_type_projection_is_bound_to_stack_item_and_copy_layer(self):
        engine = self.engine
        card = self.token("Token Enchantment Creature — Spirit", power="2", toughness="3")
        spell = replace(card, zone="stack", annotations={**card.annotations, "bestowed": True})
        item = StackItem(
            stack_id="stack:copy", ref="S1", kind="spell_copy", controller="A", label="Copy",
            card_object_id=spell.object_id, visibility=list(engine.seats),
            context={"cost_option": "bestow"}, targets=["recipient"],
        )
        engine.state.stack.append(item)
        before = spell.to_dict()
        current = engine._effective_card_data(spell)
        self.assertEqual(({"enchantment"}, {"aura"}, set()), engine._type_parts(current["type_line"]))
        self.assertTrue(current["oracle_text"].startswith("Enchant creature"))
        self.assertNotIn("gets +1/+1", current["oracle_text"])
        original = engine._effective_card_data(spell, maximum_layer=Layer.COPY)
        self.assertIn("creature", engine._type_parts(original["type_line"])[0])
        item.targets.clear()
        restored = engine._effective_card_data(spell)
        self.assertIn("creature", engine._type_parts(restored["type_line"])[0])
        self.assertNotIn("aura", engine._type_parts(restored["type_line"])[1])
        self.assertEqual(before, spell.to_dict())

    def test_stack_and_private_hand_read_printed_defense(self):
        engine = self.engine
        card = self.token("Token Battle", defense="6")
        change_permanent_counter(engine, card, "defense", -4)
        self.assertEqual("2", engine._effective_card_data(card)["defense"])
        self.assertEqual("6", engine._effective_card_data(card, maximum_layer=Layer.COPY)["defense"])
        self.assertEqual("6", engine._effective_card_data(card, printed_entry_characteristics=True)["defense"])
        for zone in ("stack", "hand", "graveyard"):
            with self.subTest(zone=zone):
                other = replace(card, zone=zone, counters={}, keyword_counter_timestamps={},
                                known_to=[], revealed_to=[])
                self.assertEqual("6", engine._effective_card_data(other)["defense"])
                if zone == "hand":
                    projection = StateProjector(engine.card_db, engine.state)
                    self.assertEqual(other.printed_name, projection._obj(other, "pilot:A")["n"])
                    for seat in ("B", "C", "D"):
                        hidden = projection._obj(other, f"pilot:{seat}")
                        self.assertEqual("?", hidden.get("n"))
                        self.assertFalse({"cid", "t", "ctr", "defense"}.intersection(hidden))
        self.assertEqual(2, card.counters["defense"])
