"""Wave 5 direct witnesses for CR 301.7a/b, 303.4j, and 613.7d/e/g."""
from __future__ import annotations

import unittest

from common import keep_all, load_assets, make_session
from quorune.attachments import attach_objects, detach_object
from quorune.characteristic_evaluation import evaluate_card_characteristics
from quorune.continuous_effect_model import ContinuousEffect, ContinuousOperation, Layer
from quorune.continuous_effects import CharacteristicState, evaluate_continuous_effects
from quorune.model import CardInstance


class Wave5CardTypeAndTimestampTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db, cls.mishra, cls.zimone = load_assets()
        cls.addClassCleanup(cls.db.close)

    def _session(self, seed: int):
        game = make_session(self.db, self.mishra, self.zimone, players=4, seed=seed, auto_pass_empty=False)
        keep_all(game)
        game.engine.permissions.invalidate_current()
        game.state.pending_decision = None
        game.state.priority_player = None
        return game

    def test_cr301_7a_and_7b_vehicle_pt_gated_until_animated_then_modified(self):
        # Noncreature Vehicle on battlefield has printed P/T suppressed until it becomes a creature.
        base_vehicle = {
            "name": "Test Cruiser",
            "type_line": "Artifact — Vehicle",
            "power": "5",
            "toughness": "4",
        }
        vehicle = CardInstance("veh1", "R-veh1", "o-veh1", "Test Cruiser", "A", "A", "battlefield")
        noncreature = evaluate_card_characteristics(vehicle, base_vehicle)
        self.assertIsNone(noncreature.get("power"))
        self.assertIsNone(noncreature.get("toughness"))
        # Off the battlefield, printed numbers are visible.
        off_bf = CardInstance("veh2", "R-veh2", "o-veh2", "Test Cruiser", "A", "A", "hand")
        hand_view = evaluate_card_characteristics(off_bf, base_vehicle)
        self.assertEqual(("5", "4"), (str(hand_view.get("power")), str(hand_view.get("toughness"))))
        # Becoming a creature restores printed P/T immediately and allows layer-7c modifiers.
        animate = ContinuousEffect(
            "crew", "src:crew", Layer.TYPE, "4", 1, (ContinuousOperation("add_types", ["Creature"]),)
        )
        animated = evaluate_card_characteristics(vehicle, base_vehicle, runtime_effects=(animate,))
        self.assertEqual(("5", "4"), (str(animated.get("power")), str(animated.get("toughness"))))
        buff = ContinuousEffect(
            "buff", "src:buff", Layer.POWER_TOUGHNESS, "7c", 2,
            (ContinuousOperation("modify_power_toughness", [2, 1]),),
        )
        buffed = evaluate_card_characteristics(vehicle, base_vehicle, runtime_effects=(animate, buff))
        self.assertEqual(("7", "5"), (str(buffed.get("power")), str(buffed.get("toughness"))))
        # Layer-7b setter overrides printed values once animated.
        setter = ContinuousEffect(
            "set", "src:set", Layer.POWER_TOUGHNESS, "7b", 3,
            (ContinuousOperation("set_power_toughness", [3, 3]),),
        )
        overridden = evaluate_card_characteristics(vehicle, base_vehicle, runtime_effects=(animate, setter, buff))
        self.assertEqual(("5", "4"), (str(overridden.get("power")), str(overridden.get("toughness"))))

    def test_cr613_7d_zone_entry_allocates_strictly_increasing_timestamps(self):
        game = self._session(6130741)
        engine = game.engine
        real = next(
            c for c in engine.state.cards.values()
            if c.owner == "A" and c.is_card_object and not c.is_token and c.zone != "command"
            and "creature" in engine._type_parts(str(engine._effective_card_data(c).get("type_line") or ""))[0]
            and "land" not in engine._type_parts(str(engine._effective_card_data(c).get("type_line") or ""))[0]
        )
        stamps = []
        for zone in ("hand", "graveyard", "exile", "battlefield", "graveyard"):
            engine.move_card(real.object_id, zone, controller="A", log=False)
            stamps.append(real.zone_timestamp)
        self.assertEqual(stamps, sorted(stamps))
        self.assertEqual(len(stamps), len(set(stamps)))

    def test_cr613_7e_attachment_refreshes_timestamp_on_reattach_only(self):
        game = self._session(6130751)
        engine = game.engine
        c1_ref, = engine.create_token("A", name="Bear One", characteristics={
            "type_line": "Token Creature — Bear", "power": "2", "toughness": "2",
        })
        c2_ref, = engine.create_token("A", name="Bear Two", characteristics={
            "type_line": "Token Creature — Bear", "power": "2", "toughness": "2",
        })
        eq_ref, = engine.create_token("A", name="Blade", characteristics={
            "type_line": "Token Artifact — Equipment",
        })
        c1 = engine._resolve_object("A", c1_ref, zones={"battlefield"})
        c2 = engine._resolve_object("A", c2_ref, zones={"battlefield"})
        eq = engine._resolve_object("A", eq_ref, zones={"battlefield"})
        attach_objects(engine.state.cards, eq, c1, source_timestamp=engine._next_zone_timestamp(), players=engine.state.players)
        t1 = eq.zone_timestamp
        # Reattaching to the same object keeps the existing attachment timestamp.
        attach_objects(engine.state.cards, eq, c1, source_timestamp=engine._next_zone_timestamp(), players=engine.state.players)
        self.assertEqual(t1, eq.zone_timestamp)
        # Reattaching to a different object assigns a strictly newer timestamp.
        attach_objects(engine.state.cards, eq, c2, source_timestamp=engine._next_zone_timestamp(), players=engine.state.players)
        self.assertGreater(eq.zone_timestamp, t1)
        detach_object(engine.state.cards, eq, players=engine.state.players)
        self.assertIsNone(eq.attached_to)

    def test_cr303_4j_illegal_reattach_does_not_move_aura(self):
        from quorune.aura.runtime import prepare_aura_entry
        from quorune.aura.grammar import parse_simple_enchant_line
        from quorune.aura.model import AuraEntryOutcome

        game = self._session(3030491)
        engine = game.engine
        bear_ref, = engine.create_token("A", name="Legal Bear", characteristics={
            "type_line": "Token Creature — Bear", "power": "2", "toughness": "2",
        })
        rock_ref, = engine.create_token("A", name="Illegal Rock", characteristics={
            "type_line": "Token Artifact",
        })
        bear = engine._resolve_object("A", bear_ref, zones={"battlefield"})
        aura = CardInstance("aura-re", "R-aura-re", "o-aura-re", "Test Aura", "A", "A", "battlefield")
        engine.state.cards[aura.object_id] = aura
        engine.state.players["A"].zones["battlefield"].append(aura.object_id)
        attach_objects(engine.state.cards, aura, bear, source_timestamp=engine._next_zone_timestamp(), players=engine.state.players)
        spec = parse_simple_enchant_line("Enchant creature")
        orig_data = engine._effective_card_data
        engine._effective_card_data = lambda card, **options: (
            {"name": "Test Aura", "type_line": "Enchantment — Aura", "oracle_text": "Enchant creature"}
            if card is aura else orig_data(card, **options)
        )
        try:
            plan = prepare_aura_entry(engine, aura, spec=spec, controller="A", target_ref=rock_ref, resolving_as_spell=False)
            self.assertNotEqual(AuraEntryOutcome.ENTER_ATTACHED, plan.outcome)
            self.assertEqual(bear.object_id, aura.attached_to)
            self.assertIn(aura.object_id, bear.attachments)
        finally:
            engine._effective_card_data = orig_data
