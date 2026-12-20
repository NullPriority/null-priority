"""Wave 2 direct witnesses for CR 300-309 and 610-613 conformance promotion."""
from __future__ import annotations

from dataclasses import replace
from types import SimpleNamespace
import unittest

from common import load_assets, make_session, keep_all, find_fixture_card
from quorune.aura.model import AuraEntryOutcome
from quorune.aura.runtime import prepare_face_up_attachment
from quorune.characteristic_evaluation import LiveCharacteristics
from quorune.continuous_effect_model import (
    ContinuousEffect,
    ContinuousEffectDuration,
    ContinuousEffectOrigin,
    ContinuousEffectRelation,
    ContinuousObjectIdentity,
    ContinuousOperation,
    Layer,
)
from quorune.continuous_effects import (
    CharacteristicState,
    evaluate_continuous_effects,
    order_continuous_effects,
)
from quorune.errors import GameRuleError
from quorune.model import CardInstance
from quorune.object_predicate import ObjectQuerySpec
from quorune.token_creation import _commit_equipment_token_attachment


def _eff(
    eid: str,
    layer: Layer,
    sublayer: str,
    timestamp: int,
    op: str,
    value,
    *,
    field: str | None = None,
    defining: bool = False,
    depends_on: tuple[str, ...] = (),
    applies: ObjectQuerySpec | None = None,
    origin: ContinuousEffectOrigin = ContinuousEffectOrigin.STATIC_ABILITY,
    duration: ContinuousEffectDuration = ContinuousEffectDuration.WHILE_SOURCE_PRESENT,
    locked_objects: tuple[ContinuousObjectIdentity, ...] = (),
    relation: ContinuousEffectRelation = ContinuousEffectRelation.NONE,
    related_object: ContinuousObjectIdentity | None = None,
) -> ContinuousEffect:
    operation = (
        ContinuousOperation(op, value)
        if field is None
        else ContinuousOperation(op, value, field=field)
    )
    return ContinuousEffect(
        effect_id=eid,
        source_id=f"src:{eid}",
        layer=layer,
        sublayer=sublayer,
        timestamp=timestamp,
        operations=(operation,),
        characteristic_defining=defining,
        depends_on=depends_on,
        applies=ObjectQuerySpec() if applies is None else applies,
        origin=origin,
        duration=duration,
        locked_objects=locked_objects,
        relation=relation,
        related_object=related_object,
    )


class CardTypeWave2Tests(unittest.TestCase):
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

    def test_cr307_4_sorcery_cannot_enter_battlefield_from_any_zone(self):
        game = self._session(3070401)
        engine = game.engine
        sorcery = None
        creature = None
        for card in engine.state.cards.values():
            data = engine._effective_card_data(card)
            types = engine._type_parts(str(data.get("type_line") or ""))[0]
            if sorcery is None and card.owner == "A" and "sorcery" in types and "creature" not in types:
                sorcery = card
            elif creature is None and card.owner == "B" and "creature" in types and "land" not in types:
                creature = card
        self.assertIsNotNone(sorcery)
        self.assertIsNotNone(creature)
        for zone in ("hand", "graveyard", "exile"):
            with self.subTest(zone=zone):
                engine.move_card(sorcery.object_id, zone, log=False)
                identity = sorcery.logical_object_id
                before_order = list(engine.state.players["A"].zones[zone])
                engine.move_card(sorcery.object_id, "battlefield", controller="B", log=False)
                self.assertEqual((zone, identity), (sorcery.zone, sorcery.logical_object_id))
                self.assertEqual(before_order, engine.state.players["A"].zones[zone])
                self.assertNotIn(sorcery.object_id, engine.state.players["B"].zones["battlefield"])
        engine.move_card(creature.object_id, "exile", log=False)
        old_id = creature.logical_object_id
        engine.move_card(creature.object_id, "battlefield", controller="B", log=False)
        self.assertEqual(("battlefield", "B"), (creature.zone, creature.controller))
        self.assertNotEqual(old_id, creature.logical_object_id)

    def test_cr306_5a_and_5c_loyalty_off_and_on_battlefield(self):
        off_bf = CardInstance("pw1", "R1", "o1", "Jace", "A", "A", "hand")
        pw_doc = {"type_line": "Legendary Planeswalker — Jace", "loyalty": "4"}
        LiveCharacteristics.project(off_bf, pw_doc)
        self.assertEqual("4", pw_doc["loyalty"])
        x_doc = {"type_line": "Legendary Planeswalker — Nissa", "loyalty": "X"}
        LiveCharacteristics.project(off_bf, x_doc)
        self.assertEqual("X", x_doc["loyalty"])
        non_pw_doc = {"type_line": "Creature — Human", "loyalty": "4"}
        LiveCharacteristics.project(off_bf, non_pw_doc)
        self.assertIsNone(non_pw_doc["loyalty"])

        on_bf = CardInstance("pw2", "R2", "o2", "Jace", "A", "A", "battlefield", counters={"loyalty": 5})
        self.assertEqual(5, LiveCharacteristics.battlefield(on_bf, {"planeswalker"}).loyalty)
        self.assertIsNone(LiveCharacteristics.battlefield(on_bf, {"creature"}).loyalty)
        on_bf.counters["loyalty"] = 2
        bf_doc = {"type_line": "Legendary Planeswalker — Jace", "loyalty": "5"}
        LiveCharacteristics.project(on_bf, bf_doc)
        self.assertEqual("2", bf_doc["loyalty"])
        lost_type = {"type_line": "Creature — Elk", "loyalty": "2"}
        LiveCharacteristics.project(on_bf, lost_type)
        self.assertIsNone(lost_type["loyalty"])
        self.assertEqual(2, on_bf.counters["loyalty"])
        on_bf.counters["loyalty"] = 0
        self.assertEqual(0, LiveCharacteristics.battlefield(on_bf, {"planeswalker"}).loyalty)

    def test_cr303_4h_non_attachment_enters_unattached_and_consumes_pending_target(self):
        game = self._session(3030481)
        engine = game.engine
        host_ref, = engine.create_token("A", name="Host Bear", characteristics={
            "type_line": "Token Creature — Bear", "power": "2", "toughness": "2",
        })
        host_creature = engine._resolve_object("A", host_ref, zones={"battlefield"})
        plain = None
        for card in engine.state.cards.values():
            if card.object_id == host_creature.object_id or card.owner != "A":
                continue
            types, subtypes, _ = engine._type_parts(str(engine._effective_card_data(card).get("type_line") or ""))
            if "creature" in types and not subtypes.intersection({"aura", "equipment", "fortification"}):
                plain = card
                break
        self.assertIsNotNone(plain)
        engine.move_card(plain.object_id, "graveyard", log=False)
        plain.annotations["pending_attachment_target"] = host_creature.ref
        engine.move_card(plain.object_id, "battlefield", controller="A", log=False)
        self.assertEqual("battlefield", plain.zone)
        self.assertIsNone(plain.attached_to)
        self.assertNotIn("pending_attachment_target", plain.annotations)
        self.assertNotIn(plain.object_id, host_creature.attachments)

    def test_cr301_5e_equipment_token_enters_unattached_on_missing_or_stale_target(self):
        game = self._session(3010581)
        engine = game.engine
        target_ref, = engine.create_token("A", name="Target Bear", characteristics={
            "type_line": "Token Creature — Bear", "power": "2", "toughness": "2",
        })
        equip_ref, = engine.create_token("A", name="Test Sword", characteristics={
            "type_line": "Token Artifact — Equipment",
        })
        target = engine._resolve_object("A", target_ref, zones={"battlefield"})
        equip = engine._resolve_object("A", equip_ref, zones={"battlefield"})
        # Wrong incarnation -> enters unattached, no error.
        _commit_equipment_token_attachment(engine, equip, (target.object_id, "stale:incarnation"))
        self.assertEqual("battlefield", equip.zone)
        self.assertIsNone(equip.attached_to)
        # Missing object -> enters unattached, no error.
        _commit_equipment_token_attachment(engine, equip, ("nonexistent", "missing:1"))
        self.assertEqual("battlefield", equip.zone)
        self.assertIsNone(equip.attached_to)
        # Non-creature target -> enters unattached, no error.
        rock_ref, = engine.create_token("A", name="Test Rock", characteristics={
            "type_line": "Token Artifact",
        })
        rock = engine._resolve_object("A", rock_ref, zones={"battlefield"})
        _commit_equipment_token_attachment(engine, equip, (rock.object_id, rock.logical_object_id))
        self.assertEqual("battlefield", equip.zone)
        self.assertIsNone(equip.attached_to)

    def test_cr303_4k_prepare_face_up_attachment_validates_provisional_face(self):
        from quorune.aura.grammar import parse_simple_enchant_line
        from quorune.model import CardInstance

        game = self._session(3030482)
        engine = game.engine
        creature_ref, = engine.create_token("A", name="Legal Bear", characteristics={
            "type_line": "Token Creature — Bear", "power": "2", "toughness": "2",
        })
        rock_ref, = engine.create_token("A", name="Illegal Rock", characteristics={
            "type_line": "Token Artifact",
        })
        aura = CardInstance(
            "flip-aura", "R-flip-aura", "o-flip-aura", "Flip Aura", "A", "A", "battlefield",
        )
        engine.state.cards[aura.object_id] = aura
        engine.state.players["A"].zones["battlefield"].append(aura.object_id)
        spec = parse_simple_enchant_line("Enchant creature")
        self.assertIsNotNone(spec)
        orig_compile = engine._compiled_enchant_spec
        orig_data = engine._effective_card_data
        engine._compiled_enchant_spec = lambda card: spec if card is aura else orig_compile(card)
        engine._effective_card_data = lambda card: (
            {"name": "Flip Aura", "type_line": "Enchantment — Aura", "oracle_text": "Enchant creature"}
            if card is aura else orig_data(card)
        )
        try:
            aura.face_down = True
            with self.assertRaises(GameRuleError):
                prepare_face_up_attachment(engine, aura, creature_ref)
            aura.face_down = False
            plan = prepare_face_up_attachment(engine, aura, creature_ref)
            self.assertEqual(AuraEntryOutcome.ENTER_ATTACHED, plan.outcome)
            with self.assertRaises(GameRuleError):
                prepare_face_up_attachment(engine, aura, rock_ref)
            aura.attached_to = "something"
            with self.assertRaises(GameRuleError):
                prepare_face_up_attachment(engine, aura, creature_ref)
        finally:
            engine._compiled_enchant_spec = orig_compile
            engine._effective_card_data = orig_data


class LayerSystemWave2Tests(unittest.TestCase):
    def test_cr613_1_full_layer_order_1a_through_7d(self):
        def fresh():
            return CharacteristicState("Printed", controller="p1", card_types={"Artifact"}, power=1, toughness=1)
        effects = (
            _eff("e7d", Layer.POWER_TOUGHNESS, "7d", 1, "switch_power_toughness", None),
            _eff("e7c", Layer.POWER_TOUGHNESS, "7c", 2, "modify_power_toughness", [1, 3]),
            _eff("e7b", Layer.POWER_TOUGHNESS, "7b", 3, "set_power_toughness", [2, 2]),
            _eff("e7a", Layer.POWER_TOUGHNESS, "7a", 4, "set_power_toughness", [5, 5], defining=True),
            _eff("e6", Layer.ABILITY, "6", 5, "add_ability", "Flying"),
            _eff("e5", Layer.COLOR, "5", 6, "set_colors", ["U"]),
            _eff("e4", Layer.TYPE, "4", 7, "add_types", ["Creature"]),
            _eff("e3", Layer.TEXT, "3", 8, "set_name", "Renamed"),
            _eff("e2", Layer.CONTROL, "2", 9, "set_controller", "p2"),
            _eff("e1a", Layer.COPY, "1a", 10, "copy_values", {"name": "Copied", "card_types": ["Artifact"], "colors": ["R"]}),
        )
        forward = evaluate_continuous_effects(fresh(), effects)
        backward = evaluate_continuous_effects(fresh(), tuple(reversed(effects)))
        self.assertEqual(forward, backward)
        self.assertEqual(
            ("e1a", "e2", "e3", "e4", "e5", "e6", "e7a", "e7b", "e7c", "e7d"),
            forward.applied_effects,
        )
        c = forward.characteristics
        self.assertEqual(("p2", "Renamed", ["U"], ["Flying"]), (c["controller"], c["name"], c["colors"], c["abilities"]))
        self.assertEqual((5, 3), (c["power"], c["toughness"]))
        self.assertEqual((2, 2), (forward.base_power, forward.base_toughness))
        # Copiable values stop after Layer 1 (CR 613.2c).
        self.assertEqual("Copied", c["copiable_values"]["name"])
        self.assertEqual(["R"], c["copiable_values"]["colors"])
        self.assertEqual("p1", c["copiable_values"]["controller"])

    def test_cr613_4d_double_switch_cancels(self):
        def fresh():
            return CharacteristicState("Bear", controller="p1", card_types={"Creature"}, power=1, toughness=3)
        effects = (
            _eff("plus", Layer.POWER_TOUGHNESS, "7c", 1, "modify_power_toughness", [0, 1]),
            _eff("sw1", Layer.POWER_TOUGHNESS, "7d", 2, "switch_power_toughness", None),
            _eff("sw2", Layer.POWER_TOUGHNESS, "7d", 3, "switch_power_toughness", None),
        )
        one = evaluate_continuous_effects(fresh(), effects[:2])
        self.assertEqual((4, 1), (one.characteristics["power"], one.characteristics["toughness"]))
        two = evaluate_continuous_effects(fresh(), effects)
        self.assertEqual((1, 4), (two.characteristics["power"], two.characteristics["toughness"]))

    def test_cr613_6_multilayer_effect_keeps_locked_set_after_type_change(self):
        identity = ContinuousObjectIdentity("rel", "rel@1")
        base = CharacteristicState("Relic", controller="p1", card_types={"Artifact"})
        animate_type = _eff(
            "anim:4", Layer.TYPE, "4", 1, "add_types", ["Creature"],
            origin=ContinuousEffectOrigin.RESOLUTION,
            duration=ContinuousEffectDuration.UNTIL_END_OF_TURN,
            locked_objects=(identity,),
        )
        animate_pt = _eff(
            "anim:7b", Layer.POWER_TOUGHNESS, "7b", 1, "set_power_toughness", [2, 2],
            origin=ContinuousEffectOrigin.RESOLUTION,
            duration=ContinuousEffectDuration.UNTIL_END_OF_TURN,
            locked_objects=(identity,),
        )
        result = evaluate_continuous_effects(base, (animate_type, animate_pt), context=identity.to_dict())
        self.assertEqual(("anim:4", "anim:7b"), result.applied_effects)
        self.assertEqual(["Artifact", "Creature"], result.characteristics["card_types"])
        self.assertEqual((2, 2), (result.characteristics["power"], result.characteristics["toughness"]))

    def test_cr613_7_and_613_8_timestamps_dependencies_and_cycle_fallback(self):
        # Earlier timestamp overridden by explicit dependency (613.8b).
        first = _eff("first", Layer.ABILITY, "6", 1, "add_ability", "Flying", depends_on=("second",))
        second = _eff("second", Layer.ABILITY, "6", 2, "remove_ability", "Flying")
        ordered, cycles = order_continuous_effects((first, second))
        self.assertEqual(("second", "first"), tuple(e.effect_id for e in ordered))
        self.assertEqual([], cycles)
        # Dependency cycle falls back to timestamp order (613.8b).
        c1 = _eff("c1", Layer.ABILITY, "6", 10, "add_ability", "Flying", depends_on=("c2",))
        c2 = _eff("c2", Layer.ABILITY, "6", 20, "add_ability", "Haste", depends_on=("c1",))
        cyc_ordered, cyc = order_continuous_effects((c2, c1))
        self.assertEqual(("c1", "c2"), tuple(e.effect_id for e in cyc_ordered))
        self.assertTrue(bool(cyc))
        # CR 613.7n: own static ability precedes simultaneous resolution effect.
        ident = ContinuousObjectIdentity("obj", "obj@1")
        own_static = _eff(
            "own", Layer.POWER_TOUGHNESS, "7b", 50, "set_power_toughness", [3, 3],
            origin=ContinuousEffectOrigin.STATIC_ABILITY,
            relation=ContinuousEffectRelation.SOURCE_OBJECT,
            related_object=ident,
        )
        simultaneous_res = _eff(
            "res", Layer.POWER_TOUGHNESS, "7b", 50, "set_power_toughness", [4, 5],
            origin=ContinuousEffectOrigin.RESOLUTION,
            duration=ContinuousEffectDuration.UNTIL_END_OF_TURN,
            locked_objects=(ident,),
        )
        res_order, _ = order_continuous_effects((simultaneous_res, own_static))
        self.assertEqual(("own", "res"), tuple(e.effect_id for e in res_order))
        evaluated = evaluate_continuous_effects(
            CharacteristicState("Obj", card_types={"Creature"}, power=1, toughness=1),
            (simultaneous_res, own_static),
            context=ident.to_dict(),
        )
        self.assertEqual((4, 5), (evaluated.characteristics["power"], evaluated.characteristics["toughness"]))

    def test_cr613_7f_face_down_and_face_up_refresh_zone_timestamp(self):
        from quorune.zone_object_state import (
            ZoneObjectStateError,
            turn_card_face_down,
            turn_card_face_up,
        )

        card = CardInstance("fd1", "R-fd1", "o-fd1", "Morph", "A", "A", "battlefield", zone_timestamp=10)
        with self.assertRaises(ZoneObjectStateError):
            turn_card_face_down(card, timestamp=10)
        with self.assertRaises(ZoneObjectStateError):
            turn_card_face_down(card, timestamp=9)
        turn_card_face_down(card, timestamp=11)
        self.assertTrue(card.face_down)
        self.assertEqual(11, card.zone_timestamp)
        with self.assertRaises(ZoneObjectStateError):
            turn_card_face_up(card, viewers=("A", "B"), timestamp=11)
        with self.assertRaises(ZoneObjectStateError):
            turn_card_face_up(card, viewers=("A", "B"), timestamp=10)
        turn_card_face_up(card, viewers=("A", "B"), timestamp=12)
        self.assertFalse(card.face_down)
        self.assertEqual(12, card.zone_timestamp)
        self.assertEqual(["A", "B"], card.revealed_to)
